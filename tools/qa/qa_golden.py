#!/usr/bin/env python3
"""qa-golden: capture a machine's state and compare two captures (docs/caramos-1.7-packages/qa.md 3.1).

`capture NAME --out DIR` runs as root inside a test VM. It records the packages, hashes of the system files
CaramOS touches, the identity files, the enabled services, the boot entries and, for every account, the dconf
database, every xfconf channel, the desktop config files and the per-user stamp, under DIR/NAME/. Every list is
sorted, so two captures of an unchanged machine are byte-identical except meta.json. Secrets are never read:
no shadow files, machine-id, ssh host keys or NetworkManager connections. DIR/NAME/ appears only once the capture is
whole; until then it is DIR/.NAME.partial/, which the next capture of that name removes.

`diff A B [--allow FILE]` compares two captures. Each difference has a kind (the file stem: `packages`, `files`,
`dconf:<user>`, ...) and a key (a package, a path, a dconf key). What a capture could not read (`!error ...`) is a
difference of the kind `not-captured`, even when it is the same on both sides: nothing was compared there. A
difference is allowed when a rule of the allow file matches "kind:key"; every other one is an error (exit 1). A capture
of another format (meta.json, "format") than this script's is refused (exit 2): the same state is written differently.

Nothing here runs on users' machines.
"""

from __future__ import annotations

import argparse
import difflib
import fnmatch
import hashlib
import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

Runner = Callable[[list[str], str | None], str]

# Raise this whenever the same machine state is written in another way: `diff` compares only captures of this format,
# because the differences between two formats are the tool's, and an older one hides some of the machine's. 1 (no
# "format" in meta.json): xfconf values without their type, no folders, fewer trees, unreadable folders left out, pids
# and times in some `!error` lines. 2: 22/12/2026.
CAPTURE_FORMAT = 2

# Accounts of people, as Debian allots them (adduser.conf FIRST_UID..LAST_UID).
FIRST_UID = 1000
LAST_UID = 59999

# Screenshots differ when more than this fraction of pixels changed (qa.md 3.1: 0.5 %).
SHOT_THRESHOLD = 0.005
# A screenshot named <width>x<height>.png must be that many pixels: the name alone does not set the screen's mode.
SHOT_NAME_RE = re.compile(r"(\d+)x(\d+)\.png")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# qa.md 3.1: record every file and folder in /etc except these, and in the trees below. tests/test_qa_golden.py checks
# that the trees cover every path the 1.7 packages take over (research/takeover-paths.txt).
ETC_EXCLUDED = ("/etc/shadow", "/etc/shadow-", "/etc/gshadow", "/etc/gshadow-", "/etc/machine-id")
ETC_EXCLUDED_GLOBS = ("/etc/ssh/ssh_host_*",)
ETC_EXCLUDED_TREES = ("/etc/NetworkManager/system-connections",)
SYSTEM_TREES = (
    "/etc",
    "/usr/local",
    "/usr/bin/caramos*",
    "/usr/bin/mint-remove-application*",
    "/usr/lib/caramos",
    "/usr/lib/linuxmint",
    "/usr/lib/systemd/system/caramos-live-english.service",  # not caramos-ota's own units, which come with it
    "/usr/lib/ubiquity/target-config",
    "/usr/share/applications",
    "/usr/share/backgrounds/CaramOS",
    "/usr/share/backgrounds/caramos",
    "/usr/share/caramos*",
    "/usr/share/cinnamon",
    "/usr/share/cinnamon2d",
    "/usr/share/cinnamon-background-properties",
    "/usr/share/distro-info",
    "/usr/share/fonts/truetype/be-vietnam-pro",
    "/usr/share/glib-2.0/schemas/*.override",
    "/usr/share/gnome-background-properties",
    "/usr/share/gvfs/remote-volume-monitors",
    "/usr/share/icons/Bibata-Modern-Classic",
    # Only the names CaramOS writes: every app puts its icons here, and a rule for those would cover the logos too.
    "/usr/share/icons/hicolor/*/*/caramos*",
    "/usr/share/icons/hicolor/*/*/linuxmint-logo-ring-symbolic*",
    "/usr/share/icons/hicolor/*/*/mintubiquity*",
    "/usr/share/icons/hicolor/*/*/start-here*",
    "/usr/share/linuxmint",
    "/usr/share/nemo/actions",
    "/usr/share/package-data-downloads*",
    "/usr/share/pixmaps",
    "/usr/share/plymouth/themes",
    "/usr/share/themes/CaramOS-Light",
    "/usr/share/themes/Cinnamon-Delight",
    "/usr/share/ubiquity-slideshow",
    "/usr/share/xfce4/helpers",
    "/usr/share/xfce4/panel/plugins",
    "/boot/grub/themes/caramos",
    # The greeter account's GTK CSS (migrations 20261210190000, 20261213200100, 20261215100100); not the rest of
    # /var/lib/lightdm, which holds the greeter's X cookie and changes at every boot.
    "/var/lib/lightdm/.config/gtk-3.0",
)
# The icon themes the ISO build fetches, about 55,000 files and links together: a line per folder with a digest of its
# entries, not a line per entry. A change shows as a difference of the folder it is in.
DIGESTED_TREES = (
    "/usr/share/icons/Cinnamon-Delight-Icons",
    "/usr/share/icons/Tela-circle",
    "/usr/share/icons/Tela-circle-dark",
    "/usr/share/icons/Tela-circle-light",
)
# Entries of a digested tree with a line of their own, left out of their folder's digest: a rule that allows one of them
# then allows nothing else, and a rule for the folder does not cover them.
OWN_LINE = (
    "icon-theme.cache",  # made on the machine (gtk-update-icon-cache), so it differs between two installs
    # The names CaramOS writes.
    "caramos*",
    "fcitx-lotus*",
    "linuxmint-logo-ring-symbolic*",
    "start-here*",
)
IDENTITY_FILES = (
    "/etc/os-release",
    "/usr/lib/os-release",
    "/etc/lsb-release",
    "/etc/linuxmint/info",
    "/etc/caramos-release",
    "/etc/issue",
    "/etc/issue.net",
    "/etc/default/grub",
    "/etc/default/grub.d/*",
)
GRUB_CFG = "/boot/grub/grub.cfg"
UUID = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.IGNORECASE)
USER_TREES = (
    "~/.config/mimeapps.list",
    "~/.config/autostart",
    "~/.config/fcitx5/profile",
    "~/.config/cinnamon/spices",
    "~/.config/xfce4/panel",
)
USER_STAMP = "~/.local/state/caramos/user-steps"
XFCONF_QUERY = "/usr/bin/xfconf-query"
XFCONF_LIST_ERROR = "!channels.txt"  # cannot clash with a channel file: "!" is not in xfconf channel names
# Every property of a channel (add the channel and the first property, "/"). xfconf-query prints no types, and hides
# arrays behind `<<UNSUPPORTED>>`; xfconfd's own D-Bus answer has both, and systemd's busctl prints it as JSON.
XFCONF_PROPERTIES = [
    "busctl", "--user", "--json=short", "call",
    "org.xfce.Xfconf", "/org/xfce/Xfconf", "org.xfce.Xfconf", "GetAllProperties", "ss",
]
# D-Bus type -> xfconf's name for it (`xfconf-query -t`). Another type keeps its D-Bus signature.
XFCONF_TYPES = {"s": "string", "b": "bool", "i": "int", "u": "uint", "x": "int64", "t": "uint64", "d": "double"}

# A failed command's error keeps its whole stderr, on one line and at most this long.
ERROR_REASON_MAX = 300
# The lines that the private D-Bus session of a user command adds to its stderr come from dbus-daemon and from the
# xfconfd it starts. The prefix holds a pid, so it is shortened to the program's name.
BUS_PREFIX = re.compile(r"dbus-daemon\[\d+\]: ")
# Parts of a dbus-daemon line that change from run to run: the session's uid and pid, and the pid of the client that
# asked for a service.
BUS_VOLATILE = (
    (re.compile(r"^\[session uid=\d+ pid=\d+\]"), "[session]"),
    (re.compile(r"(\(uid=\d+) pid=\d+(?= comm=)"), r"\1"),
)
# How GLib starts a line it logs, for any program: "(<program>:<pid>): <domain>-WARNING **: 16:39:22.396: ", with "** "
# in front when there is no domain, and no program for a message ("Gtk-Message: 16:39:22.396: "). Only this prefix
# is changed (the pid and the time go); the message after it stays as it is.
GLIB_PREFIX = re.compile(
    r"(?P<stars>\*\* )?(?:\((?P<program>[^()]*):\d+\): )?"
    r"(?P<level>(?:\S+-)?"
    r"(?:(?:ERROR|CRITICAL|WARNING)(?: \(recursed\))? \*\*|(?:Message|INFO|DEBUG)(?: \(recursed\))?): )"
    r"(?:\d\d:\d\d:\d\d\.\d{3}: )?"
)
# Bus messages of every run that went well (seen on the Xfce 1.5.4 VM), after normalising. They would push the
# command's own reason past ERROR_REASON_MAX and say nothing about the failure, so they are dropped. Every other
# bus line is kept, after the command's own lines: when the bus itself fails, it holds the reason.
BUS_BENIGN = re.compile(
    r"dbus-daemon: \[session\] (Activating service name=|Successfully activated service )"
    r"|xfconfd: xfconfd-WARNING \*\*: Name org\.xfce\.Xfconf lost on the message dbus, exiting\."
)

DPKG_QUERY = ["dpkg-query", "-W", "-f", "${Package} ${Version} ${Status}\n"]
ENABLED_UNITS = ["systemctl", "list-unit-files", "--state=enabled", "--no-legend", "--no-pager"]
ENABLED_USER_UNITS = ["systemctl", "--global", "list-unit-files", "--state=enabled", "--no-legend", "--no-pager"]


class CommandError(RuntimeError):
    """A command could not run or exited with an error."""


class CaptureError(ValueError):
    """A folder is not a whole capture, or two captures are of different formats."""


@dataclass(frozen=True)
class Difference:
    kind: str
    key: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class AllowRule:
    pattern: str
    reason: str


# --- running commands -------------------------------------------------------------------------------------------


def run_command(cmd: list[str], user: str | None) -> str:
    """Run cmd as root, or as user in a private D-Bus session (so xfconf-query works without a login)."""
    full = cmd if user is None else ["runuser", "-u", user, "--", "dbus-run-session", "--", *cmd]
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
    if user is not None:
        try:
            env["HOME"] = pwd.getpwnam(user).pw_dir
        except KeyError as error:
            raise CommandError(f"no such user: {user}") from error
    try:
        result = subprocess.run(full, capture_output=True, text=True, env=env, check=False)
    except OSError as error:
        raise CommandError(f"{cmd[0]}: {error.strerror}") from error
    if result.returncode != 0:
        raise CommandError(f"{cmd[0]} exited {result.returncode}: {error_reason(result.stderr)}")
    return result.stdout


def _normalise_error_line(line: str) -> tuple[str, bool]:
    """The line without the pids and times that change from run to run, and whether the D-Bus session wrote it."""
    bus = BUS_PREFIX.match(line)
    if bus:
        text = line[bus.end():]
        for pattern, replacement in BUS_VOLATILE:
            text = pattern.sub(replacement, text)
        return f"dbus-daemon: {text}", True
    glib = GLIB_PREFIX.match(line)
    if not glib:
        return line, False
    program = f"{glib['program']}: " if glib["program"] is not None else ""
    return f"{glib['stars'] or ''}{program}{glib['level']}{line[glib.end():]}", glib["program"] == "xfconfd"


def error_reason(stderr: str) -> str:
    """A command's stderr as one line, joined by " | " and capped: the command's own lines first, then the bus
    lines that are not BUS_BENIGN. When nothing else is left, every bus line, so the reason is never empty."""
    own: list[str] = []
    bus: list[str] = []
    benign: list[str] = []
    for line in (line.strip() for line in stderr.splitlines()):
        if not line:
            continue
        normalised, from_bus = _normalise_error_line(line)
        if not from_bus:
            own.append(normalised)
        else:
            (benign if BUS_BENIGN.match(normalised) else bus).append(normalised)
    reason = " | ".join(own + bus or benign) or "(no message)"
    return reason if len(reason) <= ERROR_REASON_MAX else reason[: ERROR_REASON_MAX - 1] + "…"


def _output(run: Runner, cmd: list[str], user: str | None = None) -> str:
    """The command's output, or one `!error` line, so a missing tool shows up in the diff instead of aborting."""
    try:
        return run(cmd, user)
    except CommandError as error:
        return f"!error {error}\n"


# --- capture ----------------------------------------------------------------------------------------------------


def _inside(root: Path, path: str) -> Path:
    """Map an absolute path of the captured system to a path under root."""
    return root / path.lstrip("/")


def _expand(root: Path, pattern: str, unreadable: Callable[[Path, OSError], None]) -> list[Path]:
    """Paths under root matching an absolute glob pattern of the captured system, sorted. A folder that cannot be
    searched goes to unreadable (Path.glob would skip it silently)."""
    found = [root]
    for part in Path(pattern.lstrip("/")).parts:
        wildcard = any(char in part for char in "*?[")
        below = []
        for folder in found:
            try:
                if wildcard:
                    below += [folder / name for name in os.listdir(folder) if fnmatch.fnmatchcase(name, part)]
                else:
                    os.lstat(folder / part)
                    below.append(folder / part)
            except (FileNotFoundError, NotADirectoryError):
                continue
            except OSError as error:
                unreadable(folder, error)
        found = below
    return sorted(found)


def _read_ids(path: Path) -> dict[int, str]:
    """uid or gid -> name from a passwd or group file of the captured system."""
    names: dict[int, str] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return names
    for line in lines:
        fields = line.split(":")
        if len(fields) >= 3 and fields[2].isdigit():
            names.setdefault(int(fields[2]), fields[0])
    return names


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
    except OSError as error:
        return f"!error {error.strerror}"
    return digest.hexdigest()


# What `files.tsv` says of an entry that is neither a file nor a link.
_KINDS = {
    stat.S_IFDIR: "dir",
    stat.S_IFIFO: "fifo",
    stat.S_IFSOCK: "socket",
    stat.S_IFCHR: "character device",
    stat.S_IFBLK: "block device",
}


class _FileTable:
    """Collects `path<TAB>content<TAB>mode<TAB>owner:group` lines. The content is a file's sha256, `-> target` for a
    link, `dir` for a folder (`dir <sha256> of <n> entries` in a digested tree), another word for the other types, and
    `!error <reason>` for a file or a folder that cannot be read."""

    def __init__(self, root: Path, base: Path, prefix: str) -> None:
        self.base = base
        self.prefix = prefix
        self.users = _read_ids(root / "etc/passwd")
        self.groups = _read_ids(root / "etc/group")
        self.lines: dict[str, str] = {}

    def name(self, path: Path) -> str:
        relative = path.relative_to(self.base).as_posix()
        return self.prefix + relative if relative != "." else self.prefix.rstrip("/")

    def _fields(self, path: Path, content: str | None = None) -> str:
        """`content<TAB>mode<TAB>owner:group` of path; content is read from it unless it is given."""
        info = path.lstat()
        if content is None and stat.S_ISLNK(info.st_mode):
            content = "-> " + _escape(os.readlink(path))
        elif content is None and stat.S_ISREG(info.st_mode):
            content = _sha256(path)
        elif content is None:
            content = _KINDS.get(stat.S_IFMT(info.st_mode), "unknown type")
        owner = f"{self.users.get(info.st_uid, info.st_uid)}:{self.groups.get(info.st_gid, info.st_gid)}"
        return f"{content}\t{stat.S_IMODE(info.st_mode):04o}\t{owner}"

    def add(self, path: Path, content: str | None = None) -> None:
        self.lines[self.name(path)] = self._fields(path, content)

    def add_unreadable(self, folder: Path, error: OSError) -> None:
        """A folder whose entries are missing from the capture, because it cannot be listed."""
        self.add(folder, f"!error {error.strerror}")

    def add_tree(self, top: Path, skip: Callable[[str], bool] = lambda name: False, digest: bool = False) -> None:
        """top and everything below it. Of a folder that skip() names, only its own line. With digest, a folder's
        line stands for its entries: only their digest is kept."""
        if top.is_symlink() or not top.is_dir():
            if top.exists() or top.is_symlink():
                self.add(top)
            return
        # os.walk does not yield a folder it cannot list: that folder keeps the line add_unreadable gives it.
        for directory, dirnames, filenames in os.walk(
            top, onerror=lambda error: self.add_unreadable(Path(error.filename), error)
        ):
            here = Path(directory)
            links = [name for name in dirnames if (here / name).is_symlink()]
            entries = [name for name in sorted(links + filenames) if not skip(self.name(here / name))]
            if digest:
                self._add_digest(here, entries)
            else:
                self.add(here)
                for name in entries:
                    self.add(here / name)
            for name in dirnames:
                if name not in links and skip(self.name(here / name)):
                    self.add(here / name)
            dirnames[:] = [name for name in dirnames if not skip(self.name(here / name))]

    def _add_digest(self, folder: Path, entries: list[str]) -> None:
        """folder's line with a digest of its entries, and a line for each OWN_LINE or unreadable one."""
        summed = hashlib.sha256()
        count = 0
        for name in entries:
            fields = self._fields(folder / name)
            if fields.startswith("!error") or any(fnmatch.fnmatchcase(name, own) for own in OWN_LINE):
                self.lines[self.name(folder / name)] = fields
                continue
            summed.update(f"{_escape(name)}\t{fields}\n".encode(errors="surrogateescape"))
            count += 1
        self.add(folder, f"dir {summed.hexdigest()} of {count} entries")

    def text(self) -> str:
        return "".join(f"{_escape(name)}\t{self.lines[name]}\n" for name in sorted(self.lines))


def _etc_excluded(name: str) -> bool:
    if name in ETC_EXCLUDED or any(fnmatch.fnmatchcase(name, glob) for glob in ETC_EXCLUDED_GLOBS):
        return True
    return any(name == tree or name.startswith(tree + "/") for tree in ETC_EXCLUDED_TREES)


def _sorted_lines(text: str) -> str:
    # No dedup: dpkg-query prints a Multi-Arch: same package once per architecture, with the same line.
    lines = sorted(line.rstrip() for line in text.splitlines() if line.strip())
    return "".join(line + "\n" for line in lines)


def _normalise_columns(text: str) -> str:
    """systemctl pads its columns to the longest name: keep one space between fields."""
    return _sorted_lines("\n".join(" ".join(line.split()) for line in text.splitlines()))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _capture_packages(run: Runner, dest: Path) -> None:
    _write(dest / "packages.txt", _sorted_lines(_output(run, DPKG_QUERY)))
    _write(dest / "manual.txt", _sorted_lines(_output(run, ["apt-mark", "showmanual"])))
    _write(dest / "hold.txt", _sorted_lines(_output(run, ["apt-mark", "showhold"])))
    _write(dest / "diversions.txt", _sorted_lines(_output(run, ["dpkg-divert", "--list"])))


def _capture_system_files(root: Path, dest: Path) -> None:
    table = _FileTable(root, root, "/")
    for pattern in SYSTEM_TREES:
        for top in _expand(root, pattern, table.add_unreadable):
            table.add_tree(top, _etc_excluded)
    for pattern in DIGESTED_TREES:
        for top in _expand(root, pattern, table.add_unreadable):
            table.add_tree(top, digest=True)
    _write(dest / "files.tsv", table.text())


def _capture_identity(root: Path, dest: Path) -> None:
    def unreadable(folder: Path, error: OSError) -> None:
        _write(dest / "identity" / folder.relative_to(root), f"!error {error.strerror}\n")

    for pattern in IDENTITY_FILES:
        for path in _expand(root, pattern, unreadable):
            target = dest / "identity" / path.relative_to(root)
            if path.is_symlink():
                _write(target, f"-> {os.readlink(path)}\n")
            elif path.is_file():
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError as error:
                    unreadable(path, error)
                    continue
                _write(target, text)


def _capture_services(run: Runner, dest: Path) -> None:
    _write(dest / "services.txt", _normalise_columns(_output(run, ENABLED_UNITS)))
    _write(dest / "user-units.txt", _normalise_columns(_output(run, ENABLED_USER_UNITS)))


def _grub_menu(root: Path) -> str:
    """The entries of grub.cfg. Each file system UUID, which is every machine's own, becomes `<uuid1>`, `<uuid2>` in the
    order of the menu, so entries that start the same system still do in the capture."""
    try:
        lines = _inside(root, GRUB_CFG).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as error:
        return f"!error {error.strerror}\n"
    menu = "".join(line.strip() + "\n" for line in lines if re.match(r"\s*(menuentry|submenu)\b", line))
    names: dict[str, str] = {}
    return UUID.sub(lambda match: names.setdefault(match[0].lower(), f"<uuid{len(names) + 1}>"), menu)


def _capture_boot(run: Runner, root: Path, dest: Path) -> None:
    # Boot order and menu order matter, so these sections keep the order the tools print.
    sections = {
        "efibootmgr -v": _output(run, ["efibootmgr", "-v"]),
        "os-prober": _output(run, ["os-prober"]),
        "grub.cfg menuentry": _grub_menu(root),
    }
    text = ""
    for title, body in sections.items():
        text += f"## {title}\n" + "".join(line.rstrip() + "\n" for line in body.splitlines() if line.strip())
    _write(dest / "boot.txt", text)


def _parse_dconf(text: str) -> dict[str, dict[str, str]]:
    sections: dict[str, dict[str, str]] = {}
    current: dict[str, str] | None = None
    for line in text.splitlines():
        if line.startswith("[") and line.rstrip().endswith("]"):
            current = sections.setdefault(line.strip()[1:-1], {})
        elif current is not None and "=" in line:
            key, value = line.split("=", 1)
            current[key] = value
    return sections


def _sorted_dconf(text: str) -> str:
    if text.startswith("!error"):
        return text
    sections = _parse_dconf(text)
    blocks = []
    for name in sorted(sections):
        keys = sections[name]
        blocks.append(f"[{name}]\n" + "".join(f"{key}={keys[key]}\n" for key in sorted(keys)))
    return "\n".join(blocks)


def _capture_xfconf(run: Runner, root: Path, out: Path, user: str) -> None:
    """Every xfconf channel of user. Nothing on a system without xfconf-query (Cinnamon); a failed listing there
    is written to `!channels.txt`, so a broken capture cannot pass for an empty one."""
    if not (_inside(root, XFCONF_QUERY).exists() or _inside(root, XFCONF_QUERY).is_symlink()):
        return
    try:
        listing = run(["xfconf-query", "-l"], user)
    except CommandError as error:
        _write(out / "xfconf" / XFCONF_LIST_ERROR, f"!error {error}\n")
        return
    for channel in sorted({line.strip() for line in listing.splitlines()[1:] if line.strip()}):
        text = _output(run, [*XFCONF_PROPERTIES, channel, "/"], user)
        _write(out / "xfconf" / f"{channel.replace('/', '_')}.txt", _xfconf_properties(text))


def _xfconf_properties(text: str) -> str:
    """`property<TAB>value` lines, sorted, from busctl's JSON answer to GetAllProperties; one `!error` line when the
    call failed or answered something else."""
    if text.startswith("!error"):
        return text
    try:
        answer = json.loads(text)
        if answer["type"] != "a{sv}":
            raise ValueError(f"type {answer['type']}")
        rows = [f"{prop}\t{_xfconf_value(value)}\n" for prop, value in answer["data"][0].items()]
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        return f"!error busctl printed no property list: {type(error).__name__}: {error}\n"
    return "".join(sorted(rows))


def _xfconf_value(variant: dict[str, Any]) -> str:
    """`int 32`, `string "a b"`, or `[int 1, int 100, string "3"]` for an array, its items in order.

    The value is JSON in ASCII, so it stays on one line and no string can be taken for another value or for two items.
    An array is one value: a reorder, an added item or a removed one is one difference on its property, and an allow
    rule on the property covers it.
    """
    kind, data = variant["type"], variant["data"]
    if kind == "av":
        return "[" + ", ".join(_xfconf_value(item) for item in data) + "]"
    return f"{XFCONF_TYPES.get(kind, kind)} {json.dumps(data)}"


def _read_stamp(root: Path, home: str) -> str:
    path = _inside(root, home) / USER_STAMP.removeprefix("~/")
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return "absent\n"
    except OSError as error:
        return f"!error {error.strerror}\n"


def _capture_user(run: Runner, root: Path, dest: Path, user: str, home: str) -> None:
    out = dest / "users" / user
    _write(out / "dconf.ini", _sorted_dconf(_output(run, ["dconf", "dump", "/"], user)))
    _capture_xfconf(run, root, out, user)
    home_dir = _inside(root, home)
    table = _FileTable(root, home_dir, "~/")
    for tree in USER_TREES:
        table.add_tree(home_dir / tree.removeprefix("~/"))
    _write(out / "files.tsv", table.text())
    _write(out / "stamp.txt", _read_stamp(root, home))


def list_users(root: Path) -> dict[str, str]:
    """name -> home of every account with uid FIRST_UID..LAST_UID whose home exists."""
    users: dict[str, str] = {}
    try:
        lines = (root / "etc/passwd").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return users
    for line in lines:
        fields = line.split(":")
        if len(fields) < 6 or not fields[2].isdigit():
            continue
        if FIRST_UID <= int(fields[2]) <= LAST_UID and _inside(root, fields[5]).is_dir():
            users.setdefault(fields[0], fields[5])
    return users


def capture(
    name: str,
    out: Path,
    root: Path = Path("/"),
    users: list[str] | None = None,
    run: Runner = run_command,
) -> Path:
    """Capture the system under root into out/name and return that directory.

    Everything is written to out/.name.partial first, which becomes out/name at the end: a capture that is cut short
    leaves no out/name to block the next one, or to be compared as if it were whole."""
    dest = out / name
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f"{dest} already holds a capture")
    accounts = list_users(root)
    if users is not None:
        unknown = [user for user in users if user not in accounts]
        if unknown:
            raise ValueError(f"no such account with a home: {', '.join(unknown)}")
        accounts = {user: accounts[user] for user in users}
    partial = dest.with_name(f".{dest.name}.partial")
    if partial.exists():
        shutil.rmtree(partial)  # of a capture that was killed
    partial.mkdir(parents=True)
    try:
        _capture_system(run, root, partial)
        for user in sorted(accounts):
            _capture_user(run, root, partial, user, accounts[user])
        meta = {
            "name": name,
            "format": CAPTURE_FORMAT,
            "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "root": str(root),
            "users": sorted(accounts),
        }
        _write(partial / "meta.json", json.dumps(meta, indent=2) + "\n")
        partial.rename(dest)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    return dest


def _capture_system(run: Runner, root: Path, dest: Path) -> None:
    _capture_packages(run, dest)
    _capture_system_files(root, dest)
    _capture_identity(root, dest)
    _capture_services(run, dest)
    _capture_boot(run, root, dest)


# --- diff -------------------------------------------------------------------------------------------------------

Records = dict[tuple[str, str], str]


def _add(records: Records, kind: str, key: str, value: str) -> None:
    previous = records.get((kind, key))
    records[(kind, key)] = value if previous is None else previous + "\n" + value


def _first_field(records: Records, kind: str, text: str, separator: str | None = None) -> None:
    for line in text.splitlines():
        if line.strip():
            parts = line.split(separator, 1)
            _add(records, kind, parts[0], parts[1] if len(parts) > 1 else "")


def _whole_lines(records: Records, kind: str, text: str) -> None:
    for line in text.splitlines():
        if line.strip():
            _add(records, kind, line, "listed")


def _diversions(records: Records, kind: str, text: str) -> None:
    for line in text.splitlines():
        match = re.search(r"\bof (\S+)", line)
        if line.strip():
            _add(records, kind, match.group(1) if match else line, line)


def _boot(records: Records, kind: str, text: str) -> None:
    title, body = "", []
    for line in text.splitlines() + ["## "]:
        if line.startswith("## "):
            if title:
                _add(records, kind, title, "\n".join(body))
            title, body = line[3:], []
        else:
            body.append(line)


def _dconf(records: Records, kind: str, text: str) -> None:
    if text.startswith("!error"):
        _add(records, kind, "!error", text.strip())
    for section, keys in _parse_dconf(text).items():
        prefix = "/" if section == "/" else f"/{section}/"
        for key, value in keys.items():
            _add(records, kind, prefix + key, value)


def _load_file(records: Records, folder: Path, path: Path) -> None:
    relative = path.relative_to(folder).parts
    text = path.read_text(encoding="utf-8", errors="replace")
    if relative[0] == "identity":
        _add(records, "identity", "/" + "/".join(relative[1:]), text)
    elif relative[0] == "users" and len(relative) >= 3:
        user = relative[1]
        if relative[2] == "dconf.ini":
            _dconf(records, f"dconf:{user}", text)
        elif relative[2] == "xfconf":
            channel = path.stem
            if path.name == XFCONF_LIST_ERROR:
                _add(records, f"xfconf:{user}", channel, text.strip())
            elif text.startswith("!error"):
                _add(records, f"xfconf:{user}", f"/{channel}", text.strip())
            else:
                for line in text.splitlines():
                    prop, _, value = line.partition("\t")
                    _add(records, f"xfconf:{user}", f"/{channel}{prop}", value)
        elif relative[2] == "files.tsv":
            _first_field(records, f"files:{user}", text, "\t")
        elif relative[2] == "stamp.txt":
            _add(records, f"stamp:{user}", USER_STAMP, text.strip())
        else:
            _add(records, f"{path.stem}:{user}", "/".join(relative[2:]), text)
    elif len(relative) == 1 and path.name in _TOP_LEVEL:
        _TOP_LEVEL[path.name](records, path.stem, text)
    else:
        _add(records, "other", "/".join(relative), text)


_TOP_LEVEL: dict[str, Callable[[Records, str, str], None]] = {
    "packages.txt": _first_field,
    "manual.txt": _whole_lines,
    "hold.txt": _whole_lines,
    "diversions.txt": _diversions,
    "files.tsv": lambda records, kind, text: _first_field(records, kind, text, "\t"),
    "services.txt": _first_field,
    "user-units.txt": _first_field,
    "boot.txt": _boot,
}


def capture_format(folder: Path) -> int:
    """The format of a capture, from its meta.json; 1 when it names none (before 22/12/2026)."""
    try:
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CaptureError(f"{folder}: no meta.json, so it is not a whole capture") from None
    except ValueError as error:
        raise CaptureError(f"{folder / 'meta.json'}: {error}") from error
    number = meta.get("format", 1) if isinstance(meta, dict) else None
    if type(number) is not int:
        raise CaptureError(f"{folder / 'meta.json'}: no format number")
    return number


def _load(folder: Path) -> tuple[Records, dict[str, Path]]:
    """Records (kind, key) -> value of a capture, and its screenshots by name."""
    records: Records = {}
    shots: dict[str, Path] = {}
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path == folder / "meta.json":
            continue
        if path.parent == folder / "shots":
            shots[path.name] = path
        else:
            _load_file(records, folder, path)
    return records, shots


def _not_captured(before: Records, after: Records) -> list[Difference]:
    """One "not-captured" difference per record that is an `!error` on either side, whatever the other side says. Two
    captures that failed in the same way are equal, but nothing was compared."""
    differences = []
    for kind, key in sorted(before.keys() | after.keys()):
        values = before.get((kind, key)), after.get((kind, key))
        if key.startswith("!error") or any(value is not None and value.startswith("!error") for value in values):
            differences.append(Difference("not-captured", f"{kind}:{key}", *values))
    return differences


def _shot_differences(before: dict[str, Path], after: dict[str, Path]) -> list[Difference]:
    differences = []
    for name in sorted(before.keys() | after.keys()):
        if name not in after:
            differences.append(Difference("shots", name, "present", None))
        elif name not in before:
            differences.append(Difference("shots", name, None, "present"))
        elif before[name].read_bytes() != after[name].read_bytes():
            try:
                broken = [image_error(shots[name]) for shots in (before, after)]
                if any(broken):
                    differences.append(Difference("shots", name, *(error or "readable" for error in broken)))
                    continue
                ratio = image_diff_ratio(before[name], after[name])
            except ImportError:
                differences.append(Difference("shots", name, "bytes", "other bytes (PIL missing, no ratio)"))
                continue
            if ratio > SHOT_THRESHOLD:
                differences.append(Difference("shots", name, "reference", f"{ratio:.2%} of pixels differ"))
    return differences


def png_size(path: Path) -> str:
    """"<width>x<height>" of a PNG file, read from its IHDR chunk (no PIL needed), or "not a PNG"."""
    with path.open("rb") as stream:
        head = stream.read(24)
    if len(head) < 24 or head[:8] != PNG_SIGNATURE or head[12:16] != b"IHDR":
        return "not a PNG"
    return f"{int.from_bytes(head[16:20], 'big')}x{int.from_bytes(head[20:24], 'big')}"


def _shot_size_differences(before: dict[str, Path], after: dict[str, Path]) -> list[Difference]:
    """One "shot-size" difference per screenshot named <width>x<height>.png that is another size on either side;
    its values are the real sizes (None where the shot is absent)."""
    differences = []
    for name in sorted(before.keys() | after.keys()):
        match = SHOT_NAME_RE.fullmatch(name)
        if match is None:
            continue
        expected = f"{int(match[1])}x{int(match[2])}"
        sizes = [png_size(shots[name]) if name in shots else None for shots in (before, after)]
        if any(size not in (None, expected) for size in sizes):
            differences.append(Difference("shot-size", name, sizes[0], sizes[1]))
    return differences


def find_rule(difference: Difference, allow: Iterable[AllowRule]) -> AllowRule | None:
    subject = f"{difference.kind}:{difference.key}"
    return next((rule for rule in allow if fnmatch.fnmatchcase(subject, rule.pattern)), None)


ENABLED_APPLETS = "/org/cinnamon/enabled-applets"
_APPLET_RE = re.compile(r"([^:']+):([^:']+):(\d+):([^:']+):(\d+)")


def _applets_without_places(value: str) -> str:
    """enabled-applets with the position field taken out, sorted by panel, zone and position: Cinnamon counts the
    places of a zone again without gaps (`right:3` becomes `right:1`), which changes nothing on the panel. The panel,
    zone, order, uuid and instance still count. A value that is not such a list comes back as it is."""
    body = value.strip()
    if body.startswith("@as "):
        body = body[4:].strip()
    if not (body.startswith("[") and body.endswith("]")):
        return value
    items = re.findall(r"'([^']*)'", body)
    if re.sub(r"'[^']*'", "", body[1:-1]).replace(",", "").strip():
        return value
    applets = [_APPLET_RE.fullmatch(item) for item in items]
    if not all(applets):
        return value
    ordered = sorted(applets, key=lambda match: (match[1], match[2], int(match[3])))
    return "[" + ", ".join(f"{m[1]}:{m[2]}:{m[4]}:{m[5]}" for m in ordered) + "]"


def _same(kind: str, key: str, before: str | None, after: str | None) -> bool:
    """Whether two values of a record count as equal; only enabled-applets is compared without its places."""
    if before == after:
        return True
    if before is None or after is None or not (kind.startswith("dconf:") and key == ENABLED_APPLETS):
        return False
    return _applets_without_places(before) == _applets_without_places(after)


def diff(a: Path, b: Path, allow: list[AllowRule]) -> tuple[list[Difference], list[Difference]]:
    """Differences between captures a and b: (not allowed, allowed), each sorted by kind and key. CaptureError when
    one is not a whole capture or not of this script's format."""
    formats = capture_format(a), capture_format(b)
    if formats != (CAPTURE_FORMAT, CAPTURE_FORMAT):
        raise CaptureError(
            f"{a} is format {formats[0]}, {b} is format {formats[1]}: this script compares only format "
            f"{CAPTURE_FORMAT}; capture both sides with the same qa_golden.py"
        )
    before, before_shots = _load(a)
    after, after_shots = _load(b)
    differences = [
        Difference(kind, key, before.get((kind, key)), after.get((kind, key)))
        for kind, key in sorted(before.keys() | after.keys())
        if not _same(kind, key, before.get((kind, key)), after.get((kind, key)))
    ]
    differences += _not_captured(before, after)
    differences += _shot_differences(before_shots, after_shots)
    differences += _shot_size_differences(before_shots, after_shots)
    differences.sort(key=lambda item: (item.kind, item.key))
    allowed = [item for item in differences if find_rule(item, allow)]
    not_allowed = [item for item in differences if not find_rule(item, allow)]
    return not_allowed, allowed


def summary(folder: Path) -> str:
    """How much a capture holds: one without accounts or screenshots compares as clean there."""
    records, shots = _load(folder)
    accounts = {kind.partition(":")[2] for kind, _ in records if ":" in kind}
    counts = ((len(records), "record"), (len(accounts), "account"), (len(shots), "screenshot"))
    return ", ".join(f"{count} {name}{'' if count == 1 else 's'}" for count, name in counts)


def load_allow(path: Path) -> list[AllowRule]:
    """Rules `<fnmatch pattern on "kind:key">  # <reason>`, one per line; `#` lines and blank lines are skipped."""
    rules = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(r"\s*(\S.*?)\s+#\s*(.*?)\s*", line)
        if not match or not match.group(2):
            raise ValueError(f"{path}:{number}: a rule needs a reason: <pattern>  # <reason>")
        rules.append(AllowRule(match.group(1), match.group(2)))
    return rules


def _pixels(path: Path) -> Any:
    """The whole image, decoded. Needs PIL."""
    from PIL import Image

    with Image.open(path) as image:
        return image.convert("RGBA")


def image_error(path: Path) -> str | None:
    """Why PIL cannot decode the image, or None when it can. Needs PIL."""
    try:
        _pixels(path)
    except ImportError:
        raise
    except Exception as error:  # OSError, SyntaxError, ValueError, zlib.error, struct.error...: PIL names no base class
        reason = str(error).replace(str(path), path.name)
        return f"cannot be read: {type(error).__name__}: {reason}"
    return None


def image_diff_ratio(a: Path, b: Path) -> float:
    """Fraction of pixels that differ between two images (1.0 when the sizes differ). Needs PIL."""
    from PIL import ImageChops

    left, right = _pixels(a), _pixels(b)
    if left.size != right.size:
        return 1.0
    channels = ImageChops.difference(left, right).split()
    changed = channels[0]
    for channel in channels[1:]:
        changed = ImageChops.lighter(changed, channel)
    histogram = changed.point(lambda value: 255 if value else 0).histogram()
    return histogram[255] / (left.size[0] * left.size[1])


# --- command line -----------------------------------------------------------------------------------------------


def _show(value: str | None) -> str:
    if value is None:
        return "(absent)"
    return value.replace("\n", "\n            ") if value else "(empty)"


def _print_differences(title: str, differences: list[Difference], allow: list[AllowRule]) -> None:
    print(f"{title} ({len(differences)}):")
    for item in differences:
        rule = find_rule(item, allow)
        note = f"  # {rule.reason}" if rule else ""
        print(f"  {item.kind}  {item.key}{note}")
        if item.before and item.after and "\n" in item.before + item.after:
            lines = difflib.unified_diff(item.before.splitlines(), item.after.splitlines(), lineterm="", n=1)
            for line in list(lines)[2:]:
                print(f"    {line}")
            continue
        print(f"    before: {_show(item.before)}")
        print(f"    after:  {_show(item.after)}")


def _main_capture(args: argparse.Namespace) -> int:
    root = Path(args.root)
    if root == Path("/") and os.geteuid() != 0:
        print("qa-golden capture: run as root", file=sys.stderr)
        return 2
    users = None if args.users is None else [user for user in args.users.split(",") if user]
    try:
        dest = capture(args.name, Path(args.out), root=root, users=users)
    except (FileExistsError, ValueError) as error:
        print(f"qa-golden capture: {error}", file=sys.stderr)
        return 2
    print(dest)
    return 0


def _main_diff(args: argparse.Namespace) -> int:
    for path in (args.a, args.b):
        if not Path(path).is_dir():
            print(f"qa-golden diff: {path} is not a capture directory", file=sys.stderr)
            return 2
    try:
        allow = load_allow(Path(args.allow)) if args.allow else []
    except (OSError, ValueError) as error:
        print(f"qa-golden diff: bad allow file: {error}", file=sys.stderr)
        return 2
    try:
        not_allowed, allowed = diff(Path(args.a), Path(args.b), allow)
    except CaptureError as error:
        print(f"qa-golden diff: {error}", file=sys.stderr)
        return 2
    for path in (args.a, args.b):
        print(f"{path}: {summary(Path(path))}")
    _print_differences("Not allowed", not_allowed, allow)
    _print_differences("Allowed", allowed, allow)
    return 1 if not_allowed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qa-golden", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    capture_parser = commands.add_parser("capture", help="capture this machine's state (as root)")
    capture_parser.add_argument("name")
    capture_parser.add_argument("--out", required=True, help="directory that receives NAME/")
    capture_parser.add_argument("--root", default="/", help="root of the system to read files from")
    capture_parser.add_argument("--users", help="comma-separated accounts (default: every uid 1000-59999 with a home)")
    diff_parser = commands.add_parser("diff", help="compare two captures")
    diff_parser.add_argument("a")
    diff_parser.add_argument("b")
    diff_parser.add_argument("--allow", help="allow file: <pattern on kind:key>  # <reason>")
    args = parser.parse_args(argv)
    return _main_capture(args) if args.command == "capture" else _main_diff(args)


if __name__ == "__main__":
    sys.exit(main())
