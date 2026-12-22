"""The conversion mode (design 4.3): once for an account of a Linux Mint machine that becomes CaramOS.

1. Save the person's desktop settings into ~/.local/share/caramos/before-caramos/: `dconf.ini` (their own values only,
   for `dconf load /`), `xfconf/` (Xfce's channel files), `spices/` (Cinnamon's applet settings), `panel/` (Xfce's panel
   items) and `info.json`. A part that the account does not have is not there. The copy is written next to its place,
   synced and renamed, so `before-caramos/` is always a finished one. Folders 0700, files 0600. An account that
   never logged in has nothing to save and gets no copy.
2. Reset what CaramOS ships a default for, so that the default applies, and remove the two folders. What CaramOS says
   nothing about stays. Without a finished copy this part never starts.

Whose copy it is, the id of accounts.json tells, never a time. A finished copy with this id is kept as it is: a second
run, after a first one that was cut, finds settings that are half reset. A copy of an earlier conversion moves aside.

Links: ~/.config may be a link to another folder of the home (dotfiles). When it leads out of the home, the account is
not converted: its settings may belong to another system too, and nothing outside the home is ever changed. The copy
itself is never written through a link. Links inside the saved folders are saved, and removed, as links.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .session import USER_ONLY_PROFILE, XFCONF_FOLDER, Session
from .stamp import ID_RE, read_regular, sync_folder, write_file

SAVED = "before-caramos"
SAVED_IN = (".local", "share", "caramos")
DCONF_DATABASE = Path("dconf/user")
SPICES = Path("cinnamon/spices")
PANEL = Path("xfce4/panel")

SCHEMAS = Path("usr/share/glib-2.0/schemas")
KEYFILES = "/etc/dconf/db/local.d"
CHANNEL_DEFAULTS = Path("usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml")
PACKAGES = ("caramos-settings-common", "caramos-settings-cinnamon", "caramos-settings-xfce", "caramos-branding")
# A settings file is a few kilobytes. A bigger one than this fails the save: it is never saved cut short.
MAX_FILE_BYTES = 64 * 1024 * 1024

Run = Callable[..., subprocess.CompletedProcess]


class ConversionError(RuntimeError):
    """The conversion stops here; the next login tries it again."""


@dataclass(frozen=True)
class DefaultKeys:
    dconf: list[str]
    channels: list[str]


def convert(session: Session, accounts_id: str, *, root: Path = Path("/"), deadline: float | None = None) -> None:
    """Save, then apply. After `deadline` (time.monotonic) nothing new is started."""

    def check_time() -> None:
        if deadline is not None and time.monotonic() >= deadline:
            raise ConversionError("no time left, the rest follows at the next login")

    if not any(os.path.lexists(session.config_home / path) for path in (DCONF_DATABASE, XFCONF_FOLDER, SPICES, PANEL)):
        session.log("convert: the account has no settings yet, it starts with the new ones")
        return
    _check_places(session)
    keys = default_keys(root, run=session.run)
    _save(session, accounts_id, root, check_time)
    _apply(session, keys, root, check_time)


# --- what CaramOS ships --------------------------------------------------------------------------------------------


def default_keys(root: Path = Path("/"), *, run: Run | None = None) -> DefaultKeys:
    """The dconf paths and the xfconf channels that the installed CaramOS packages have a default for."""
    run = run or _run
    paths: dict[str, str] = {}
    for line in _output(run, ["gsettings", "list-schemas", "--print-paths"]).splitlines():
        schema, _, path = line.partition(" ")
        paths[schema] = path.strip()
    keys: set[str] = set()
    for override in sorted((root / SCHEMAS).glob("zz_caramos*.gschema.override")):
        for group, key in _keys(_text(override)):
            # "[schema:DESKTOP]": the default of one desktop. A schema that is not installed has no path.
            path = paths.get(group.split(":")[0])
            if path:
                keys.add(path + key)
    # Exit status 1 is normal: a machine has the package of one edition, not of both.
    listed = run(["dpkg-query", "-L", *PACKAGES]).stdout.splitlines()
    if not keys or not listed:
        raise ConversionError("cannot tell what CaramOS sets a default for")
    for name in listed:
        keyfile = root / name.lstrip("/")
        # Only the files of the folder itself: locks/ below it holds paths, not values.
        if os.path.dirname(name) == KEYFILES and keyfile.is_file():
            keys.update(_path(group, key) for group, key in _keys(_text(keyfile)))
    channels = sorted(path.stem for path in (root / CHANNEL_DEFAULTS).glob("*.xml"))
    return DefaultKeys(sorted(keys), channels)


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15, check=False)


def _output(run: Run, args: list[str], **kwargs) -> str:
    result = run(args, **kwargs)
    if result.returncode != 0:
        raise ConversionError(f"{args[0]} {args[1]} exited with {result.returncode}")
    return result.stdout


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="surrogateescape")


def _keys(text: str) -> Iterator[tuple[str, str]]:
    """(group, key) of every line `key=value` of a key file (GKeyFile): a schema override, a dconf keyfile, a dump."""
    group = None
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            group = line[1:-1]
        elif group is not None and "=" in line and not line.startswith("#"):
            yield group, line.split("=", 1)[0].rstrip()


def _path(group: str, key: str) -> str:
    """The dconf path of a key in the group of a keyfile or a dump; `[/]` is the root."""
    folder = group.strip("/")
    return f"/{folder}/{key}" if folder else f"/{key}"


# --- 1. save -------------------------------------------------------------------------------------------------------


def _check_places(session: Session) -> None:
    home = Path(os.path.realpath(session.home))
    for relative in (DCONF_DATABASE, SPICES, PANEL, XFCONF_FOLDER / "channel"):
        folder = (session.config_home / relative).parent
        if not Path(os.path.realpath(folder)).is_relative_to(home):
            raise ConversionError(f"{folder} is outside the home folder, its settings stay as they are")


def _save(session: Session, accounts_id: str, root: Path, check_time: Callable[[], None]) -> None:
    base = _own_folder(session.home)
    saved = base / SAVED
    if _saved_id(saved) == accounts_id:
        # An earlier run may have ended between the rename and this.
        sync_folder(base)
        session.log("convert: the settings are saved already")
        return
    temporary = base / f".{SAVED}.new"
    _remove(temporary)
    os.mkdir(temporary, 0o700)
    try:
        write_file(temporary / "dconf.ini", _dump(session, root).encode("utf-8", "surrogateescape"))
        config = session.config_home
        _save_channels(config / XFCONF_FOLDER, temporary / "xfconf", check_time)
        for source, name in ((SPICES, "spices"), (PANEL, "panel")):
            if os.path.lexists(config / source):
                _copy(config / source, temporary / name, check_time)
        info = {
            "schema": 1,
            "id": accounts_id,
            "time": datetime.now().astimezone().isoformat(timespec="seconds"),
            "version": session.run(["dpkg-query", "-W", "-f", "${Version}", PACKAGES[0]]).stdout.strip(),
            "desktop": session.desktop,
        }
        # The last one: write_file syncs the folder too, with everything made in it before.
        write_file(temporary / "info.json", (json.dumps(info, indent=1) + "\n").encode("utf-8"))
        if os.path.lexists(saved):
            _move_aside(session, saved)
        os.rename(temporary, saved)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    sync_folder(base)
    session.log(f"convert: saved the settings in ~/{'/'.join(SAVED_IN)}/{SAVED}")


def _own_folder(home: Path) -> Path:
    """The folder the copies are in, made when it is missing; every part of its path a real folder, not a link."""
    folder = home
    for name in SAVED_IN:
        folder = folder / name
        try:
            os.mkdir(folder, 0o700)
        except FileExistsError:
            if not stat.S_ISDIR(os.lstat(folder).st_mode):
                raise ConversionError(f"{folder} is a link or a file, the settings cannot be saved there") from None
        else:
            sync_folder(folder.parent)
    return folder


def _saved_id(saved: Path) -> str | None:
    """The id in info.json of a copy; None when there is no copy, or none that says which one it is."""
    if saved.is_symlink():
        return None
    try:
        info = json.loads(read_regular(saved / "info.json", 1 << 16, follow=False))
    except (OSError, ValueError):
        return None
    ident = info.get("id") if isinstance(info, dict) else None
    return ident if isinstance(ident, str) and ID_RE.match(ident) else None


def _move_aside(session: Session, saved: Path) -> None:
    name = f"{SAVED}.{_saved_id(saved) or 'old'}"
    free, number = name, 0
    while os.path.lexists(saved.with_name(free)):
        number += 1
        free = f"{name}.{number}"
    os.rename(saved, saved.with_name(free))
    session.log(f"convert: the copy of an earlier conversion is now {free}")


def _dump(session: Session, root: Path) -> str:
    """The account's own values, as `dconf load /` reads them. A plain dump would hold the system's defaults too."""
    # dconf exits 0 and prints nothing when it cannot read the database: that must not pass for an empty one.
    try:
        head = read_regular(session.config_home / DCONF_DATABASE, 8)
    except FileNotFoundError:
        head = b""
    if head and head != b"GVariant":
        raise ConversionError("dconf's database is damaged")
    return _dconf(session, root, "dump", "/")


def _dconf(session: Session, root: Path, *args: str) -> str:
    """`dconf` on the account's own database and nothing else: the one that is saved is the one that is reset, and an
    administrator's lock does not keep Mint's value in it."""
    environ = dict(session.environ, DCONF_PROFILE=str(root / USER_ONLY_PROFILE))
    return _output(session.run, ["dconf", *args], env=environ, encoding="utf-8", errors="surrogateescape")


def _save_channels(source: Path, target: Path, check_time: Callable[[], None]) -> None:
    try:
        names = sorted(name for name in os.listdir(source) if name.endswith(".xml"))
    except FileNotFoundError:
        return
    os.mkdir(target, 0o700)
    for name in names:
        check_time()
        # A channel file that is a link is saved with its content: xfconfd may write through it.
        if (source / name).exists():
            write_file(target / name, _content(source / name, follow=True))


def _copy(source: Path, target: Path, check_time: Callable[[], None]) -> None:
    """Copy a file or a folder with all it holds; a link as a link. A socket or a FIFO holds nothing to save."""
    check_time()
    mode = os.lstat(source).st_mode
    if stat.S_ISLNK(mode):
        os.symlink(os.readlink(source), target)
    elif stat.S_ISDIR(mode):
        os.mkdir(target, 0o700)
        for name in sorted(os.listdir(source)):
            _copy(source / name, target / name, check_time)
        sync_folder(target)
    elif stat.S_ISREG(mode):
        write_file(target, _content(source, follow=False))


def _content(path: Path, *, follow: bool) -> bytes:
    data = read_regular(path, MAX_FILE_BYTES + 1, follow=follow)
    if len(data) > MAX_FILE_BYTES:
        raise ConversionError(f"{path} is too big to save")
    return data


# --- 2. apply ------------------------------------------------------------------------------------------------------


def _apply(session: Session, keys: DefaultKeys, root: Path, check_time: Callable[[], None]) -> None:
    refused = []
    # Only what the account holds now: resetting any other key changes nothing and costs a process.
    held = {_path(group, key) for group, key in _keys(_dump(session, root))}
    resets = _resets(held, set(keys.dconf))
    for path in resets:
        check_time()
        try:
            _dconf(session, root, "reset", *(["-f", path] if path.endswith("/") else [path]))
        except ConversionError:
            refused.append(path)
    channels = 0
    for channel in keys.channels:
        file = session.config_home / XFCONF_FOLDER / f"{channel}.xml"
        if not os.path.lexists(file):
            continue
        check_time()
        channels += 1
        try:
            # A running xfconfd holds the values in memory. Without xfconf-query (Cinnamon) there is none.
            _output(session.run, ["xfconf-query", "-c", channel, "-p", "/", "-r", "-R"])
        except FileNotFoundError:
            pass
        except ConversionError:
            refused.append(channel)
            continue
        # xfconfd does this too, at once or seconds later: a power cut before that would bring Mint's values back.
        file.unlink(missing_ok=True)
        sync_folder(file.parent)
    if refused:
        # Before the folders: they go once, in the run that finishes, and not again after each further try.
        raise ConversionError(f"{len(refused)} resets were refused: {' '.join(refused)}")
    for folder in (SPICES, PANEL):
        path = session.config_home / folder
        if os.path.lexists(path):
            _remove(path)
            sync_folder(path.parent)
    session.log(f"convert: reset {len(held & set(keys.dconf))} dconf keys in {len(resets)} calls, {channels} channels")


def _resets(held: set[str], shipped: set[str]) -> list[str]:
    """The fewest resets that mean "every shipped key the account holds": a folder (with its slash) when the account
    holds only shipped keys below it, else the single keys. Never the root."""
    mixed = {folder for path in held - shipped for folder in _folders(path)}
    whole: dict[str, list[str]] = {}
    for path in held & shipped:
        folder = next((folder for folder in _folders(path) if folder not in mixed), path)
        whole.setdefault(folder, []).append(path)
    return sorted(folder if len(paths) > 1 else paths[0] for folder, paths in whole.items())


def _folders(path: str) -> list[str]:
    """/a/b/c → /a/, /a/b/"""
    parts = path.split("/")[1:-1]
    return ["/" + "/".join(parts[:count]) + "/" for count in range(1, len(parts) + 1)]


def _remove(path: Path) -> None:
    """A folder with all it holds, a file, or a link itself; nothing when there is nothing."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)
