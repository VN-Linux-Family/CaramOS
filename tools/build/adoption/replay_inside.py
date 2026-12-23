#!/usr/bin/env python3
"""replay-inside: one replay, inside its container (docs/caramos-1.7-packages/plan-phase-2b.md, Task 7; README.md).

It makes the container look like the machine that a seed was taken from, runs each release's own migrations on it in
turn, and writes what CaramOS had written after each one, as JSON on the standard output. What the migrations print
goes to the standard error. It replaces the system it runs in: only for the container of replay.py. The class Replay
works on any root and changes nothing outside it, so the tests can use a folder.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import hashlib
import importlib
import json
import os
import pwd
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import traceback
import xml.etree.ElementTree as ElementTree
from collections.abc import Collection, Iterable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adoption import iso_seed, observe, seed_pack  # noqa: E402

INSIDE = Path("/replay/tools/build/adoption")  # where the Dockerfile puts this file
WATCHED = ("etc", "usr", "boot/grub", "var/lib/lightdm")
MODULES = "usr/lib/python3/dist-packages"
LEDGER = "var/lib/caramos-ota/migrations.json"
RELEASE_FILE = "etc/caramos-release"
THEME_ENTRY = "etc/xdg/autostart/caramos-theme.desktop"
ACCOUNT, GREETER, GREETER_HOME = "qa", "lightdm", "var/lib/lightdm"
SHORTCUTS = "xfce4-keyboard-shortcuts"
# What stands in a log line for the time at which it was written.
TIME = re.compile(r"^\d{4}-\d\d-\d\dT[0-9:.]+(?:Z|[+-]\d\d:\d\d) ")
# How the runner says that a migration is not for this computer.
NOT_HERE = re.compile(r"^Skipping migration \S+: (?P<why>.*)$")
# A line of the program's own: what a migration did to the watched files and to the account.
NOTHING = "changed nothing"
# What a row for NOTHING may need when the migration did not print a word and ran no command (it is never printed).
SILENT = "said nothing"
# The reason, in the list of explained lines, for one that only says what was done. It needs a change.
DONE = "done"
# What debian/rules builds and a tree from git does not have: the catalogs of caramos-ota's own programs.
BUILT = ("usr/share/locale",)
# Who wrote something, where it was no migration: the package's own script before them, which makes CaramOS's changes to
# Cinnamon again; the update itself after them, which writes the release's name into the identity files.
POSTINST = "the postinst"
AFTER_THE_MIGRATIONS = "the end of the update"
# In the place of a migration's id, when an update refuses to begin, as it does on a machine.
WHOLE_UPDATE = "the whole update"
FAILED, OTHER_EDITION = "failed: ", "other edition"
# In `changed[path].by`, for a file that a migration made from a stand-in: its checksum would be nobody's. (A file that
# a migration took away has None.)
MADE_FROM_A_STAND_IN = "stand-in"
# A path in a line: from a slash at its start or after a space, to the next space, without the marks that end a phrase.
PATH_IN_A_LINE = re.compile(r"(?:^|\s)(/[^\s]+?)[:;,.]*(?=\s|$)")
# What another CaramOS package, which updates by itself and is not replayed, had changed on machines when a migration
# came that reads it: migration -> the file, its line in the older ISOs, its line then.
BESIDE = {
    "20261218100000_app_center_desktop_icon": (  # the App Center since 1.4.0 (13/12/2026)
        "/usr/share/applications/caramos-app-center.desktop", "Icon=caramos-logo", "Icon=caramos-app-center"),
}
# What the upgrade of a package brings that a migration asks apt for, apt-get being a stub, where the migration looks for
# the file and does the rest of its work only then: migration -> a file of the older package, the new file.
BROUGHT = {
    "20261124100000_show_desktop_button": (  # xfce4-caramos-plugin 1.1.0; 1.4.0 and 1.5.0 Xfce have an older one
        "/usr/share/xfce4/panel/plugins/caramos-control-center.desktop",
        "/usr/share/xfce4/panel/plugins/caramos-show-desktop.desktop"),
}
# Docker's own mounts, which nobody can replace, and none of which a migration writes.
MOUNTED = ("/etc/hostname", "/etc/hosts", "/etc/resolv.conf")
# What a migration starts and the container must not do or does not have. Each call succeeds, and goes into the log: to
# the container's own standard error, because most migrations keep that of the command.
STUBS = {
    "/usr/bin": ("apt", "apt-get", "apt-mark", "gtk-update-icon-cache", "loginctl", "systemctl"),
    "/usr/sbin": ("update-grub", "update-initramfs"),
}
STUB = '#!/bin/sh\n{ echo "stub: ${0##*/} $*" > /proc/1/fd/2; } 2> /dev/null\nexit 0\n'

# made_again() runs this: <folder of the modules> <migration> <name of the file>, the file on the standard input.
MAKE_AGAIN = """
import importlib, sys
sys.path.insert(0, sys.argv[1])
migration = importlib.import_module(f"caramos_ota_update.migrations.{sys.argv[2]}.migration")
made = migration.patched(sys.argv[3], sys.stdin.buffer.read().decode())
sys.stdout.buffer.write(made.encode())
"""


class Row(NamedTuple):
    """An explained line: in the replay of which seeds, of which migration, which line, and why it is right. The first
    three with * for any characters. `needs`: a line that the same migration must have said in the same update, also one
    that needs no explanation itself (`run: ...`), or the row does not hold; "" for none. A row for `changed nothing`
    always has one: the line that says why nothing changed, or SILENT."""

    seeds: str
    who: str
    line: str
    reason: str
    needs: str = ""


class Tree(NamedTuple):
    """A release to run: `folder` holds its packages/caramos-ota."""

    release: str
    commit: str | None
    folder: Path


# --- what changed -------------------------------------------------------------------------------------------------


class Watch:
    """Which files below some folders of a system changed since the last look. Found by looking at every one: first at
    its size, time and inode, then at its checksum."""

    def __init__(self, root: Path, folders: Collection[str] = WATCHED,
                 leave: Collection[str] = ("__pycache__",)) -> None:
        self.root, self.folders, self.leave = root, folders, leave
        self.seen: dict[str, tuple[tuple[int, ...] | None, str]] = {}
        self.changed()

    def changed(self) -> dict[str, str | None]:
        """Path -> checksum of each file and link that is new or has another content now; None for one that is gone."""
        before, now = self.seen, {}
        # After every migration, over some 14,000 files: text and scandir(), because a Path for each took half the time
        # of a replay.
        root = f"{self.root}".rstrip("/")
        # The kernel's clock for files goes in steps of up to 10 ms, so a file changed just now may change again and look
        # the same: its signs are not believed at the next look.
        settled = time.time_ns() - 20_000_000
        folders = [f"{root}/{top}" for top in self.folders]
        while folders:
            try:
                entries = list(os.scandir(folders.pop()))
            except OSError:  # not there, or no folder any more
                continue
            for entry in entries:
                if entry.is_dir():
                    if entry.name in self.leave:
                        continue
                    if not entry.is_symlink():
                        folders.append(entry.path)
                        continue
                info = entry.stat(follow_symlinks=False)
                if not (stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)):
                    continue
                signs = (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
                path = entry.path[len(root):]
                known = before.get(path)
                now[path] = known if known and known[0] == signs else (
                    signs if info.st_ctime_ns < settled else None, observe.checksum(Path(entry.path)))
        self.seen = now
        found: dict[str, str | None] = {path: None for path in before if path not in now}
        found |= {path: seen[1] for path, seen in now.items() if path not in before or before[path][1] != seen[1]}
        return dict(sorted(found.items()))


# --- what is said -------------------------------------------------------------------------------------------------


@contextlib.contextmanager
def heard() -> Iterator[list[str]]:
    """Every line that this process and the commands it starts print meanwhile, on either output, without the times.
    They go into the log as well."""
    lines: list[str] = []
    with tempfile.TemporaryFile() as file:
        sys.stdout.flush()
        sys.stderr.flush()
        kept = os.dup(1), os.dup(2)
        os.dup2(file.fileno(), 1)
        os.dup2(file.fileno(), 2)
        try:
            with open(os.dup(file.fileno()), "w", encoding="utf-8", errors="replace", buffering=1) as both, \
                    contextlib.redirect_stdout(both), contextlib.redirect_stderr(both):
                yield lines
        finally:
            for number, before in enumerate(kept, 1):
                os.dup2(before, number)
                os.close(before)
            file.seek(0)
            text = file.read()
            sys.stderr.flush()
            os.write(2, text)
            said = [TIME.sub("", line) for line in text.decode("utf-8", "replace").splitlines() if line.strip()]
            lines[:0] = said


def run_postinst(script: Path) -> list[str]:
    """Run a release's postinst as dpkg does, and hear it out."""
    with heard() as said:
        result = subprocess.run(["sh", str(script), "configure", ""], check=False, stdin=subprocess.DEVNULL)
        if result.returncode:
            said.append(f"exit {result.returncode}")
    return said


def is_applied(line: str, changed: Collection[str], root: Path = Path("/")) -> bool:
    """Whether a line needs no explanation: the name of a command that is run, whose own words and failure are lines
    too; or one that ends with the path of a file that really changed."""
    if line.startswith("run: "):
        return True
    ends = (line[start.start(1):] for start in re.finditer(r"(?:^|\s)(/)", line))
    return any(os.path.realpath(end).startswith(f"{root}".rstrip("/") + "/")
               and "/" + os.path.relpath(os.path.realpath(end), root) in changed for end in ends)


def covers(pattern: str, text: str) -> bool:
    return re.fullmatch(".*".join(re.escape(part) for part in pattern.split("*")), text) is not None


def named_paths(line: str) -> list[str]:
    """The paths that a line names."""
    return PATH_IN_A_LINE.findall(line)


def holds(row: Row, line: str, heard: Collection[str], changed: Collection[str], did_something: bool) -> bool:
    """Whether a row that covers a line holds in this update. A row stands only for what it cites: the line it `needs`
    must have been said (a line is no reason for itself), and a `done` row needs a change, of the path its line names
    (or of something below it) when it names one."""
    if row.needs and not any(covers(row.needs, each) for each in heard if each != line):
        return False
    if row.reason != DONE:
        return True
    paths = named_paths(line)
    if not paths:
        return did_something
    return any(each == path or each.startswith(path.rstrip("/") + "/") for path in paths for each in changed)


# --- the package --------------------------------------------------------------------------------------------------


def package_files(tree: Path) -> dict[str, Path]:
    """Path on the system -> file of the tree, by its debian/install."""
    files = {}
    for line in (tree / "debian/install").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        *patterns, destination = line.split()
        for pattern in patterns:
            found = sorted(tree.glob(pattern))
            if not found and pattern not in BUILT:
                raise FileNotFoundError(f"debian/install: nothing at {pattern}")
            for source in found:
                base = f"/{destination.strip('/')}/{source.name}"
                each = [source] if source.is_symlink() or not source.is_dir() else sorted(
                    path for path in source.rglob("*") if path.is_symlink() or path.is_file())
                files.update({iso_seed.on_disk(os.path.normpath(f"{base}/{path.relative_to(source)}")): path
                              for path in each if iso_seed.BYTE_CODE not in str(path)})
    return files


def install(root: Path, files: dict[str, Path], before: Collection[str]) -> None:
    """Put a release's files in place, and take away those that only the release before it had, as dpkg does."""
    for path in before:
        if path not in files:
            (root / path[1:]).unlink(missing_ok=True)
    for path, source in files.items():
        target = root / path[1:]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)  # never written through a link
        shutil.copy(source, target, follow_symlinks=False)


# --- a login ------------------------------------------------------------------------------------------------------


def spice_file(folder: Path, instance: str | None) -> str:
    """The name of a spice's settings file: the number of its instance when it may have several, else its own."""
    metadata = folder / "metadata.json"
    parents = [metadata, folder.parent / "metadata.json"]
    about = next((json.loads(file.read_text(encoding="utf-8")) for file in parents if file.is_file()
                  and not observe.is_stand_in(file)), {})
    uuid = folder.name if "@" in folder.name else folder.parent.name
    return f"{instance if instance and str(about.get('max-instances', 1)) != '1' else uuid}.json"


def spice_settings(schema: dict[str, Any], text: bytes, old: dict[str, Any]) -> dict[str, Any]:
    """The settings file that Cinnamon makes from a schema (js/ui/settings.js): the schema with a value beside each
    default. A key that is in the old file keeps its value."""
    settings = json.loads(json.dumps(schema))
    for key, entry in settings.items():
        if isinstance(entry, dict) and {"type", "default"} <= set(entry):
            kept = old.get(key)
            entry["value"] = kept["value"] if isinstance(kept, dict) and "value" in kept else entry["default"]
    settings["__md5__"] = hashlib.md5(text, usedforsecurity=False).hexdigest()
    return settings


def enabled_spices(applets: str, *others: str) -> list[tuple[str, str | None]]:
    """(uuid, number of the instance) from the texts of enabled-applets, enabled-desklets and enabled-extensions."""
    found = []
    for value in (applets, *others):
        for entry in ast.literal_eval(value.strip().removeprefix("@as ")):
            parts = entry.removeprefix("!").split(":")  # panel1:left:0:<uuid>:<instance>, or the uuid alone
            for index, part in enumerate(parts):
                if "@" in part:
                    found.append((part, parts[index + 1] if len(parts) > index + 1 else None))
    return found


def make_spices(home: Path, folders: dict[str, Path], enabled: Iterable[tuple[str, str | None]]) -> None:
    """What Cinnamon does at a login: the settings file of each spice in use, made or brought up to its schema."""
    for uuid, instance in enabled:
        schema = observe.spice_schema(folders[uuid]) if uuid in folders else {}
        if not schema:
            continue
        file = home / ".config/cinnamon/spices" / uuid / spice_file(folders[uuid], instance)
        text = (folders[uuid] / "settings-schema.json").read_bytes()
        old = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
        if old.get("__md5__") != hashlib.md5(text, usedforsecurity=False).hexdigest():
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps(spice_settings(schema, text, old), indent=4, ensure_ascii=False))


def make_shortcuts(home: Path, root: Path) -> None:
    """What Xfce does at an account's first login: the default shortcuts become the account's own (/commands/default ->
    /commands/custom, and the window manager's), and later changes of the defaults do not reach it any more."""
    file = home / ".config" / observe.CHANNELS / f"{SHORTCUTS}.xml"
    defaults = observe.channel_defaults(root).get(SHORTCUTS, {})
    if file.exists() or not defaults:
        return
    values = {"/commands/custom/override": ["bool", "true"], "/xfwm4/custom/override": ["bool", "true"]}
    values |= {name.replace("/default/", "/custom/", 1): value for name, value in defaults.items()
               if name.startswith(("/commands/default/", "/xfwm4/default/"))}
    channel = ElementTree.Element("channel", name=SHORTCUTS, version="1.0")
    nodes = {"": channel}
    for name, (kind, value) in sorted(values.items()):  # /a before /a/b, which goes into it
        parts = name.split("/")[1:]
        for depth in range(1, len(parts) + 1):
            path = "/".join(parts[:depth])
            if path not in nodes:
                nodes[path] = ElementTree.SubElement(nodes["/".join(parts[:depth - 1])], "property",
                                                     name=parts[depth - 1], type="empty")
        nodes[path].attrib |= {"type": kind, "value": value}
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('<?xml version="1.0" encoding="UTF-8"?>\n\n' + ElementTree.tostring(channel, "unicode") + "\n",
                    encoding="utf-8")


# --- a release ----------------------------------------------------------------------------------------------------


class Ran(NamedTuple):
    """What a release did. `migrations`: id -> whether it changed something, None when it is for the other edition.
    `lines`: who -> what it said and is_applied() does not know; the postinst's too. `wrote`: path -> migration ->
    checksum after it, None when it took the file away, MADE_FROM_A_STAND_IN when it made it from a stand-in. `texts`:
    path -> checksum -> content, of files that a package owns. `heard`: who -> every line it said, for the rows that
    need one."""

    migrations: dict[str, bool | None]
    lines: dict[str, list[str]]
    wrote: dict[str, dict[str, str | None]]
    texts: dict[str, dict[str, str]]
    heard: dict[str, list[str]]


class Replay:
    """A machine that starts as a seed and is updated release by release. `kept`: the container's own programs."""

    def __init__(self, root: Path, seed: seed_pack.Seed, *, takeover: Collection[str], leftovers: Collection[str],
                 ignored: dict[str, str], explained: Iterable[Iterable[str]], account: observe.Account,
                 kept: dict[str, str] | None = None) -> None:
        self.root, self.seed, self.account = root, seed, account
        self.takeover, self.leftovers, self.ignored, self.kept = takeover, leftovers, ignored, kept or {}
        self.explained = [Row(*row) for row in explained]
        self.cinnamon = seed.packages.get("cinnamon", "")
        self.installed: Collection[str] = ()
        self.version = self._version()
        self.texts: dict[str, dict[str, str]] = {}
        self.states: list[dict[str, Any]] = []
        self.stand_ins = {str(path) for path in (root / each[1:] for each in seed.files)
                          if path.is_file() and observe.is_stand_in(path)}
        self.watch = Watch(root)
        # Not what programs leave behind in a home, as asking dconf for a value already does.
        self.home = Watch(root, [str(account.home.relative_to(root))], (".cache", ".dbus"))

    def _version(self) -> str:
        """The CaramOS version the machine says it has; an image from before /etc/caramos-release has the release's."""
        file = self.root / RELEASE_FILE
        found = re.search(r'^VERSION="?([^"\n]+)', file.read_text(encoding="utf-8"), re.MULTILINE) \
            if file.is_file() else None
        return found[1] if found else self.seed.release

    def _as_account(self, command: list[str], account: observe.Account) -> str:
        """The stdout of a command in a session of the account, on this edition's desktop."""
        environment = {
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "HOME": str(account.home),
            "XDG_CURRENT_DESKTOP": "XFCE" if self.seed.edition == "xfce" else "X-Cinnamon",
        }
        prefix = ["runuser", "-u", account.user, "--"] if account.user else []
        result = subprocess.run([*prefix, "dbus-run-session", "--", *command], env=environment, text=True, cwd="/",
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=sys.stderr)
        if result.returncode:
            raise RuntimeError(f"{' '.join(command)}: exit {result.returncode}")
        return result.stdout

    def log_in(self, account: observe.Account) -> None:
        """What a login on this edition's desktop writes into the account, as far as CaramOS's values are in it: the
        theme script, once, and the files that the desktop makes from its defaults."""
        entry, script = self.root / THEME_ENTRY, self.root / "usr/bin/caramos-theme-apply"
        if entry.is_file() and script.is_file():
            only = re.search(r"^OnlyShowIn=(.*)$", entry.read_text(encoding="utf-8"), re.MULTILINE)
            here = "XFCE" if self.seed.edition == "xfce" else "X-Cinnamon"
            if not only or here in only[1].split(";"):
                self._as_account([str(script)], account)
        if self.seed.edition == "xfce":
            make_shortcuts(account.home, self.root)
        elif self.cinnamon:
            values = [self._as_account(["gsettings", "get", "org.cinnamon", f"enabled-{kind}"], account)
                      for kind in observe.SPICE_KINDS]
            make_spices(account.home, observe.spice_folders(self.cinnamon, self.root), enabled_spices(*values))
        give(account.home, account.user)

    def _settings(self) -> observe.Settings:
        """Of the account, together with one that is made at this moment: it has the skeleton and the theme script as
        they are now. And of the system."""
        with tempfile.TemporaryDirectory(prefix="new-account-") as folder:
            os.chmod(folder, 0o755)
            new = observe.Account(Path(folder, "home"), self.account.user)
            skeleton = self.root / "etc/skel"
            shutil.copytree(skeleton, new.home, symlinks=True) if skeleton.is_dir() else new.home.mkdir()
            give(new.home, new.user)
            self.log_in(new)
            return observe.settings_state([self.account, new], self.cinnamon, root=self.root,
                                          every_key=self.seed.release.startswith("mint"))

    def record(self, release: str, commit: str | None = None, ran: Ran | None = None) -> None:
        """Add the state of the machine as it is now."""
        listed = self._listed()
        changed, unlisted = {}, []
        migrations, lines = self._judged(ran) if ran else ({}, {})
        for path, by in sorted(ran.wrote.items() if ran else ()):
            reason = self._reason(path, listed)
            changed[path] = {"as": reason, "by": by}
            if reason == "unlisted":
                unlisted.append(path)
        self.states.append({
            "release": release, "commit": commit, "migrations": migrations, "lines": lines, "changed": changed,
            "unlisted": unlisted, "settings": self._settings()._asdict(),
            "system": observe.system_state(self.takeover, self.leftovers, root=self.root, kept=self.kept),
        })
        for path, texts in (ran.texts if ran else {}).items():
            self.texts.setdefault(path, {}).update(texts)

    def _judged(self, ran: Ran) -> tuple[dict[str, str], dict[str, dict[str, str | None]]]:
        """Each migration's outcome, and who -> line -> the reason that the list has for it, None without one."""
        lines: dict[str, dict[str, str | None]] = {}
        for who, said in ran.lines.items():
            changed = {path for path, by in ran.wrote.items() if who in by}
            did_something = bool(ran.migrations[who]) if who in ran.migrations else bool(changed)
            for line in said:
                reasons = [row.reason for row in self.explained if covers(row.seeds, self.seed.key)
                           and covers(row.who, who) and covers(row.line, line)
                           and holds(row, line, ran.heard.get(who, ()), changed, did_something)]
                lines.setdefault(who, {})[line] = reasons[0] if reasons else None
        outcomes = {}
        for name, changed in ran.migrations.items():
            failed = [line for line in ran.lines.get(name, ()) if line.startswith(FAILED)]
            left_out = [line for line, reason in lines.get(name, {}).items() if reason != DONE]
            outcomes[name] = failed[0] if failed else f"skipped: {' | '.join(left_out)}" if left_out else \
                "ok" if changed is not None else OTHER_EDITION
        return outcomes, lines

    def _listed(self) -> set[str]:
        """The paths of takeover-paths.txt, by their own names and where the links of their folders lead."""
        listed = {path.rstrip("/") for path in self.takeover}
        for path in list(listed):
            folder = os.path.realpath(self.root / path[1:].rpartition("/")[0])
            listed.add(f"/{os.path.relpath(folder, self.root)}/{path.rpartition('/')[2]}")
        return listed

    def _owner(self, path: str) -> str | None:
        return self.seed.files.get(path, {}).get("owner")

    def _reason(self, path: str, listed: set[str]) -> str:
        """Why somebody knows about a path that a release changed."""
        if path in listed:
            return "takeover"
        if path in self.installed:
            return "package"
        if self._owner(path):
            return "form"
        return "ignored" if iso_seed.is_ignored(path, self.ignored, replay=True) else "unlisted"

    def update(self, tree: Tree) -> None:
        """Install a release and run its migrations."""
        files = package_files(tree.folder)
        install(self.root, files, self.installed)
        self.installed = files
        for migration, (path, old, new) in BESIDE.items():
            if any(f"/{migration}/" in each for each in files) and (self.root / path[1:]).is_file():
                lines = (self.root / path[1:]).read_text(encoding="utf-8").split("\n")
                (self.root / path[1:]).write_text("\n".join(new if line == old else line for line in lines))
        for migration, (older, brought) in BROUGHT.items():
            if any(f"/{migration}/" in each for each in files) and (self.root / older[1:]).is_file():
                (self.root / brought[1:]).touch()
        compile_schemas(self.root)
        self.watch.changed()  # all of this is no migration's work, nor what the last login wrote
        self.home.changed()
        ran = self._in_a_child(tree)
        self.watch.changed()
        self.home.changed()
        self.version = self._version()
        self.record(tree.release, tree.commit, ran)

    def _in_a_child(self, tree: Tree) -> Ran:
        """Run the migrations in a process of their own: every release brings modules of the same names."""
        reading, writing = os.pipe()
        sys.stdout.flush()
        sys.stderr.flush()
        child = os.fork()
        if child == 0:
            status = 1
            try:
                os.close(reading)
                os.dup2(2, 1)
                ran = self._migrate(tree)
                sys.stdout.flush()
                with os.fdopen(writing, "w", encoding="utf-8") as answer:
                    json.dump(ran, answer)
                status = 0
            except BaseException:
                traceback.print_exc()
            finally:
                sys.stderr.flush()
                os._exit(status)
        os.close(writing)
        with os.fdopen(reading, encoding="utf-8") as answer:
            text = answer.read()
        if os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]):
            raise RuntimeError(f"{tree.release}: its update stopped, see the log")
        return Ran(*json.loads(text))

    def _migrate(self, tree: Tree) -> Ran:
        """The release's own MigrationRunner, with a look at the system after each migration. A migration that fails
        does not stop the others here. As on a machine, the next release tries it again."""
        sys.path.insert(0, str(self.root / MODULES))
        importlib.invalidate_caches()
        for name in [name for name in sys.modules if name.partition(".")[0].startswith("caramos_ota")]:
            del sys.modules[name]
        os.environ.update(PYTHONDONTWRITEBYTECODE="1", LC_ALL="C.UTF-8", HOME="/root")
        sys.dont_write_bytecode = True
        from caramos_ota_update import runner as engine
        from caramos_ota_update.context import MigrationContext

        ran, read, failures, not_here = Ran({}, {}, {}, {}, {}), [], [], []
        run_one, run, log_info = engine.MigrationRunner._run_one, subprocess.run, engine.log_info

        def look(who: str) -> tuple[set[str], list[str]]:
            """What changed since the last look: the files, and those of them that were made from a stand-in."""
            changed, made = self.watch.changed(), []
            for path, content in changed.items():
                file = self.root / path[1:]
                if content and observe.made_from_a_stand_in(file):
                    made.append(path)
                    ran.wrote.setdefault(path, {})[who] = MADE_FROM_A_STAND_IN
                    continue
                ran.wrote.setdefault(path, {})[who] = content
                if content and self._owner(path) and not file.is_symlink() and not observe.is_stand_in(file):
                    text = file.read_bytes().decode("utf-8", "surrogateescape")
                    ran.texts.setdefault(path, {})[content] = text
            return {*changed, *self.home.changed()}, made

        def opened(event: str, arguments: tuple[Any, ...]) -> None:
            if event == "open" and str(arguments[0]) in self.stand_ins and not arguments[2] & os.O_ACCMODE:
                read.append(f"/{Path(arguments[0]).relative_to(self.root)}")

        def run_and_note(*arguments: Any, **options: Any) -> subprocess.CompletedProcess:
            result = run(*arguments, **options)
            if result.returncode:
                command = result.args if isinstance(result.args, str) else shlex.join(map(str, result.args))
                failures.append(f"exit {result.returncode}: {command}")
            return result

        def log_and_note(message: str) -> None:
            if found := NOT_HERE.match(message):
                not_here.append(found["why"])
            log_info(message)

        def keep(who: str, said: list[str], changed: Collection[str]) -> None:
            ran.heard[who] = [SILENT] if said == [NOTHING] else list(dict.fromkeys(said))
            lines = [line for line in dict.fromkeys(said) if not is_applied(line, changed, self.root)]
            if lines:
                ran.lines[who] = lines

        def observed(runner: Any, migration: Any) -> None:
            name = getattr(migration, "migration_id", None) or migration.name
            self.stand_ins = {path for path in self.stand_ins
                              if Path(path).is_file() and observe.is_stand_in(Path(path))}
            for notes in (read, failures, not_here):
                notes.clear()
            failed = None
            with heard() as said:
                try:
                    run_one(runner, migration)
                except Exception as error:
                    failed = error
            opened_here = list(read)  # and not what the look opens
            changed, made = look(name)
            if not_here and self.seed.edition not in getattr(migration, "desktops", ()):
                ran.migrations[name] = None
                return
            said += [*not_here, *failures]
            said += [f"read a stand-in: {path}" for path in dict.fromkeys([*opened_here, *made])]
            waits = type(failed).__name__ == "MigrationPending"  # "not yet": the runner goes on by itself
            if failed:
                message = str(failed).removeprefix(f"migration {name} failed: ")
                said = [line for line in said if f"failed: {message}" not in line]  # the runner has said it already
                said.append(f"waits: {message}" if waits else f"{FAILED}{message}")
            elif not changed:
                said.append(NOTHING)
            ran.migrations[name] = bool(changed)
            keep(name, said, changed)
            if waits:
                raise failed

        postinst = tree.folder / "debian/postinst"
        if self.root == Path("/") and postinst.is_file():  # it knows no other root
            said = run_postinst(postinst)
            changed, made = look(POSTINST)
            keep(POSTINST, [*said, *(f"read a stand-in: {path}" for path in made)], changed)
        engine.MigrationRunner._run_one, engine.log_info, subprocess.run = observed, log_and_note, run_and_note
        sys.addaudithook(opened)
        try:
            target = importlib.import_module("caramos_ota.release_metadata").PRODUCT_VERSION
        except ModuleNotFoundError:  # before 1.0.16
            target = tree.release
        try:
            engine.MigrationRunner(context=MigrationContext()).run(current_version=self.version, target_version=target)
        except Exception as error:
            if type(error).__name__ != "MigrationsPending":
                ran.migrations[WHOLE_UPDATE] = False
                ran.lines[WHOLE_UPDATE] = [f"{FAILED}{error}"]
        look(AFTER_THE_MIGRATIONS)
        self._forget([name for name, lines in ran.lines.items() if any(line.startswith(FAILED) for line in lines)])
        return ran

    def _forget(self, failed: list[str]) -> None:
        file = self.root / LEDGER
        if failed and file.is_file():
            ledger = json.loads(file.read_text(encoding="utf-8"))
            ledger["applied_migrations"] = [
                entry for entry in ledger["applied_migrations"] if entry["id"] not in failed]
            file.write_text(json.dumps(ledger, indent=2))

    def run(self, trees: Iterable[Tree]) -> dict[str, Any]:
        """The state after the seed and after each release, and the texts of other packages' files that changed."""
        self.log_in(self.account)
        self.record("")
        for tree in trees:
            print(f"=== {tree.release}", file=sys.stderr, flush=True)
            self.log_in(self.account)
            self.update(tree)
        return {"schema": 1, "seed": self.seed.key, "states": self.states, "texts": dict(sorted(self.texts.items()))}


def replay(root: Path, pack: Path, plan: dict[str, Any], folder: Path, *, account: observe.Account,
           kept: dict[str, str] | None = None) -> dict[str, Any]:
    """Run a plan of replay.py on a machine that has the seed already; the trees lie in `folder`."""
    machine = Replay(root, seed_pack.load(pack)[plan["seed"]], takeover=plan["takeover"], leftovers=plan["leftovers"],
                     ignored=plan["ignored"], explained=plan["explained"], account=account, kept=kept)
    return machine.run(Tree(each["release"], each["commit"], folder / each["folder"]) for each in plan["trees"])


def made_again(tree: Path, migration: str, name: str, original: bytes) -> bytes:
    """What patched(<name>, <text>) of a migration makes of a file. `tree`: the packages/caramos-ota of its release."""
    command = [sys.executable, "-IB", "-c", MAKE_AGAIN, str(tree / MODULES), migration, name]
    result = subprocess.run(command, input=original, capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError(f"{migration} does not make {name}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def make_again(root: Path, pack: Path, plan: dict[str, Any], folder: Path) -> None:
    """Put the contents that the repository keeps only a checksum of in the place of their stand-ins (plan.again)."""
    if not plan["again"]:
        return
    seeds, blobs = seed_pack._read(pack)  # noqa: SLF001 (the contents, not only the index)
    by_md5 = {hashlib.md5(content, usedforsecurity=False).hexdigest(): content for content in blobs.values()}
    for each in plan["again"]:
        path = each["path"]
        original = by_md5.get(seeds[plan["seed"]].files[path]["recorded_md5"])
        if original is None:
            raise RuntimeError(f"{path}: the pack has no copy of the file that dpkg records")
        content = made_again(folder / each["commit"], each["migration"], Path(path).name, original)
        if hashlib.sha256(content).hexdigest() != each["sha256"]:
            raise RuntimeError(f"{path}: {each['migration']} of {each['release']} does not make {each['sha256']}")
        (root / path[1:]).write_bytes(content)  # over the stand-in, which has the file's mode


def give(folder: Path, user: str | None) -> None:
    """Make a folder and everything in it the user's own."""
    if user:
        entry = pwd.getpwnam(user)
        for path in (folder, *folder.rglob("*")):
            os.lchown(path, entry.pw_uid, entry.pw_gid)


def compile_schemas(root: Path) -> None:
    """What libglib2.0's dpkg trigger does. A schema that is only a stand-in does not stop the others."""
    if (root / observe.SCHEMAS).is_dir():
        subprocess.run(["glib-compile-schemas", str(root / observe.SCHEMAS)], check=False, stdout=sys.stderr)


# --- the container ------------------------------------------------------------------------------------------------


def clear(root: Path, folders: Iterable[str], paths: Iterable[str]) -> None:
    """Take away what the container's own packages have where a seed speaks for the whole folder, or for the path. Not a
    program: the container needs its own."""
    for name in {*folders, *(path.rstrip("/") for path in paths)}:
        path = root / name[1:]
        if name in MOUNTED:
            continue
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif not seed_pack.is_program(path):
            path.unlink(missing_ok=True)


def write_dpkg_records(root: Path, seed: seed_pack.Seed) -> None:
    """dpkg's status as the image had it, which package owns the files of the seed, and the md5 it recorded of each."""
    admin = root / iso_seed.ADMINDIR[1:]
    (admin / "status").write_text("".join(
        f"Package: {name}\nStatus: install ok installed\nMaintainer: seed\nArchitecture: amd64\n"
        f"Version: {version}\nDescription: {name} of {seed.key}\n\n" for name, version in seed.packages.items()))
    shutil.rmtree(admin / "info", ignore_errors=True)
    (admin / "info").mkdir()
    (admin / "info/format").write_text("1\n")
    owned: dict[str, list[str]] = {name: [] for name in seed.packages}
    for path, entry in seed.files.items():
        if entry["owner"] in owned:
            owned[entry["owner"]].append(path)
    for name, paths in owned.items():
        (admin / "info" / f"{name}.list").write_text("".join(f"{path}\n" for path in ["/.", *paths]))
        sums = [f"{md5}  {path[1:]}\n" for path in paths if (md5 := seed.files[path]["recorded_md5"])]
        (admin / "info" / f"{name}.md5sums").write_text("".join(sums))


def prepare(root: Path, pack: Path, key: str, takeover: Collection[str], leftovers: Collection[str]) -> dict[str, str]:
    """Turn the container into the machine of a seed. Returns the programs that stay the container's own."""
    clear(root, iso_seed.SEED_DIRS, (*takeover, *leftovers))
    without_content = seed_pack.unpack(pack, key, root, leave=MOUNTED)
    kept = {path: observe.checksum(root / path[1:]) for path in without_content
            if not observe.is_stand_in(root / path[1:])}
    write_dpkg_records(root, seed_pack.load(pack)[key])
    # The compiled forms are the image's own, where the pack has them.
    schemas = root / observe.SCHEMAS
    for compiled, command in ((schemas / "gschemas.compiled", ["glib-compile-schemas", str(schemas)]),
                              (root / observe.DCONF_DATABASES / "local", ["dconf", "update"])):
        if compiled.parent.is_dir() and (not compiled.is_file() or observe.is_stand_in(compiled)):
            compiled.unlink(missing_ok=True)
            subprocess.run(command, check=False, stdout=sys.stderr)
    for folder, names in STUBS.items():
        for name in names:
            stub = root / folder[1:] / name
            stub.unlink(missing_ok=True)
            stub.write_text(STUB)
            stub.chmod(0o755)
    subprocess.run(["userdel", "--remove", "ubuntu"], check=False, stderr=subprocess.DEVNULL)  # of the base image
    subprocess.run(["useradd", "--create-home", "--uid", "1000", "--shell", "/bin/bash", ACCOUNT], check=True)
    subprocess.run(["useradd", "--system", "--home-dir", f"/{GREETER_HOME}", "--shell", "/bin/false", GREETER],
                   check=True)
    (root / GREETER_HOME).mkdir(parents=True, exist_ok=True)
    give(root / GREETER_HOME, GREETER)
    return kept


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="replay-inside", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True, help="the JSON that replay.py writes, beside the trees")
    args = parser.parse_args(argv)
    if not Path("/.dockerenv").exists() or Path(__file__).resolve().parent != INSIDE:
        parser.error("this replaces the system it runs in; replay.py starts it in a container")
    answer = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)  # whatever else is printed goes to the log
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    root = Path("/")
    kept = prepare(root, args.pack, plan["seed"], plan["takeover"], plan["leftovers"])
    make_again(root, args.pack, plan, args.plan.parent)
    account = observe.Account(root / "home" / ACCOUNT, ACCOUNT)
    result = replay(root, args.pack, plan, args.plan.parent, account=account, kept=kept)
    with answer:
        json.dump(result, answer, separators=(",", ":"), sort_keys=True)
        answer.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
