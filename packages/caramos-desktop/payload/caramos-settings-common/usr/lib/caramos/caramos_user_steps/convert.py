"""The conversion mode (design 4.3): once for an account of a Linux Mint machine that becomes CaramOS.

1. Save the person's desktop settings into ~/.local/share/caramos/before-caramos/: `dconf.ini` (their own values only,
   for `dconf load /`), `dconf-user` (dconf's database as it is: dconf says nothing about a part it cannot read),
   `xfconf/` (Xfce's channel files), `spices/` (Cinnamon's applet settings), `panel/` (Xfce's panel items),
   `input-method/` (input_method.py) and `info.json`. A part that the account does not have is not there. The copy is
   written next to its place, synced and renamed, so `before-caramos/` is always a finished one. Folders 0700, files
   0600. An account that never logged in has nothing to save and gets no copy.
2. Reset what CaramOS ships a default for, so that the default applies, and remove the two folders. What CaramOS says
   nothing about stays. Without a finished copy this part never starts, nor when something is in a folder that the
   account cannot write in, or was locked with chattr: a conversion that cannot be finished changes nothing.
3. Lotus takes the place of the person's own input method, unless they type another language (input_method.py).

Whose copy it is, the id of accounts.json tells, never a time. A finished copy with this id is kept as it is: a second
run, after a first one that was cut, finds settings that are half reset. A copy of an earlier conversion moves aside.
Between two tries the person works in the account and may set something, which the next try resets. So each try saves
again; what is in none of this conversion's copies yet is kept as `before-caramos.<id>` (`.1`, `.2` when that name is
taken) before anything is reset. That is at most one more copy for each try after the first, and the tries end (main.py).
The new copy is compared before it is synced: on a slow disk the sync takes the time that the resets need.

Links: ~/.config may be a link to another folder of the home (dotfiles). When it leads out of the home, the account is
not converted: its settings may belong to another system too, and nothing outside the home is ever changed. The copy
itself is never written through a link. Links inside the saved folders are saved, and removed, as links.

A home kept from an earlier CaramOS can show a look of CaramOS Looks; since 1.6.0 every new account has one. Such an
account is saved, but nothing is reset: its panel, its theme and the stylesheet that Looks' extension loads belong
together, and a reset would take away only the first two. The steps bring it up to date from the next login on. Like
them, the conversion never writes in ~/.config/caramos/look. Only the runner does, after it: the mark of a new account,
which asks for a look (first_look.py).
"""

from __future__ import annotations

import errno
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

from . import first_look, input_method
from .session import LOOK_ACTIVE, USER_ONLY_PROFILE, XFCONF_FOLDER, Session
from .stamp import ID_RE, locked, read_regular, remove, state_folder, sync_folder, sync_tree, write_new

SAVED = "before-caramos"
SAVED_IN = (".local", "share", "caramos")
DUMP, DATABASE, INFO = "dconf.ini", "dconf-user", "info.json"
DCONF_DATABASE = Path("dconf/user")
# An account that has Linux Mint's look back (restore.py): /etc/X11/Xsession.d/62caramos-xfce-defaults looks for it.
MINT_LOOK = Path(".config/caramos/mint-look")
SPICES = Path("cinnamon/spices")
PANEL = Path("xfce4/panel")
# What shows a look of CaramOS Looks: the extension that loads its stylesheet, on Xfce one of the two themes it writes.
LOOK_EXTENSION = "caramos-look@caramos"
LOOK_THEMES = ("caramos-look-a", "caramos-look-b")

# Mint's welcome window stays away while this file is there. /etc/skel gives it to a new account.
NO_MINT_WELCOME = Path(".linuxmint/mintwelcome/norun.flag")
# CaramOS's applets sit on panel 1. Where that panel is, or whether it is there at all, stands in keys that CaramOS leaves
# at Cinnamon's own defaults: a person's values would put the new panel at the top, hide it, or leave no panel to show.
APPLETS = "/org/cinnamon/enabled-applets"
PANEL_KEYS = ("/org/cinnamon/panels-enabled", "/org/cinnamon/panels-autohide", "/org/cinnamon/panel-zone-text-sizes")

SCHEMAS = Path("usr/share/glib-2.0/schemas")
KEYFILES = "/etc/dconf/db/local.d"
CHANNEL_DEFAULTS = Path("usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml")
PACKAGES = ("caramos-settings-common", "caramos-settings-cinnamon", "caramos-settings-xfce", "caramos-branding")
# Below the config home: what the conversion saves and then resets or removes; with them the xfconf channels that
# DefaultKeys names, in XFCONF_FOLDER. caramos-convert ships this module and looks at the same places in every home
# before the person says yes (its homes.py; test_same_table_as_the_runner there).
REMOVED = (DCONF_DATABASE, SPICES, PANEL)
# A settings file is a few kilobytes. A bigger one than this fails the save: it is never saved cut short.
MAX_FILE_BYTES = 64 * 1024 * 1024

Run = Callable[..., subprocess.CompletedProcess]


class ConversionError(RuntimeError):
    """The conversion stops here; the next login tries it again."""


@dataclass(frozen=True)
class DefaultKeys:
    dconf: list[str]
    channels: list[str]


def convert(session: Session, accounts_id: str, *, root: Path = Path("/"), deadline: float | None = None) -> bool:
    """Save, then apply. After `deadline` (time.monotonic) nothing new is started. Returns whether the account has
    CaramOS's new defaults now; False when it keeps the desktop of an earlier CaramOS."""

    def check_time() -> None:
        if deadline is not None and time.monotonic() >= deadline:
            raise ConversionError("no time left, the rest follows at the next login")

    places = (DCONF_DATABASE, XFCONF_FOLDER, SPICES, PANEL)
    if (not any(os.path.lexists(session.config_home / path) for path in places)
            and not input_method.has_settings(session)):
        session.log("convert: the account has no settings yet, it starts with the new ones")
        input_method.check(session)
        _forget_mint_look(session)
        _no_mint_welcome(session)
        input_method.take_over(session)
        return True
    _check_places(session)
    keys = None if shows_a_look(session) else default_keys(root, run=session.run)
    if keys is not None:
        _check_removable(session, keys.channels)
    input_method.check(session)
    _save(session, accounts_id, root, check_time)
    if keys is not None:
        _apply(session, keys, root, check_time)
    else:
        session.log("convert: the desktop shows a look of CaramOS Looks, its settings stay")
    _forget_mint_look(session)
    _no_mint_welcome(session)
    input_method.take_over(session)
    return keys is not None


def places(session: Session) -> list[Path]:
    """Every place that a conversion of this account can write in, as it is now: files, and folders that count with all
    that is below them. caramos-convert tries the conversion on a copy of the computer first, and a path outside of these
    that changed there keeps the real one from starting. So a new place that the conversion writes in belongs here too.
    A link on the way is followed as the conversion follows it; a link that it removes counts as itself."""
    config = session.config_home
    folders = [config / DCONF_DATABASE.parent, config / XFCONF_FOLDER]
    entries = [config / SPICES, config / PANEL, session.home.joinpath(*SAVED_IN), session.home / MINT_LOOK,
               session.home / NO_MINT_WELCOME, state_folder(session.home, session.environ), *input_method.places(session),
               *first_look.places(session)]
    return ([Path(os.path.realpath(folder)) for folder in folders]
            + [Path(os.path.realpath(entry.parent), entry.name) for entry in entries])


def _forget_mint_look(session: Session) -> None:
    (session.home / MINT_LOOK).unlink(missing_ok=True)


def _no_mint_welcome(session: Session) -> None:
    """It greets with "Linux Mint" and CaramOS's number, over CaramOS's own welcome. Not worth a failed conversion."""
    try:
        if not os.path.lexists(session.home / NO_MINT_WELCOME):
            input_method.write(session.home / NO_MINT_WELCOME, b"")
    except OSError as error:
        session.log(f"convert: Linux Mint's welcome window may show: {error}")


def shows_a_look(session: Session) -> bool:
    """active.json alone does not say so: it stays when the person set the desktop back on Linux Mint, or when the look
    is that of the other desktop. With "restore" it stands for CaramOS's own look before 1.6.0, the defaults."""
    try:
        look = json.loads(read_regular(session.config_home / LOOK_ACTIVE, MAX_FILE_BYTES))
    except (OSError, ValueError):
        return False
    if not isinstance(look, dict) or not isinstance(look.get("modules"), dict) or look.get("restore") is True:
        return False
    if session.desktop == "xfce":
        return session.xfconf_read("xsettings", "/Net/ThemeName") in [["string", name] for name in LOOK_THEMES]
    return f"'{LOOK_EXTENSION}'" in session.dconf_read("/org/cinnamon/enabled-extensions")


# --- what CaramOS ships --------------------------------------------------------------------------------------------


def default_keys(root: Path = Path("/"), *, run: Run | None = None) -> DefaultKeys:
    """The dconf paths and the xfconf channels that the installed CaramOS packages have a default for, and the keys that
    belong to one of these (PANEL_KEYS)."""
    run = run or _run
    paths: dict[str, str] = {}
    for line in _output(run, ["gsettings", "list-schemas", "--print-paths"]).splitlines():
        schema, _, path = line.partition(" ")
        paths[schema] = path.strip()
    keys: set[str] = set()
    for override in sorted((root / SCHEMAS).glob("zz_caramos*.gschema.override")):
        for group, key, _ in _entries(_text(override)):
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
            keys.update(_path(group, key) for group, key, _ in _entries(_text(keyfile)))
    if APPLETS in keys:
        keys.update(PANEL_KEYS)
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


def _entries(text: str) -> Iterator[tuple[str, str, str]]:
    """(group, key, value) of every line `key=value` of a key file (GKeyFile): a schema override, a dconf keyfile, a
    dump."""
    group = None
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            group = line[1:-1]
        elif group is not None and "=" in line and not line.startswith("#"):
            key, _, value = line.partition("=")
            yield group, key.rstrip(), value.lstrip()


def _path(group: str, key: str) -> str:
    """The dconf path of a key in the group of a keyfile or a dump; `[/]` is the root."""
    folder = group.strip("/")
    return f"/{folder}/{key}" if folder else f"/{key}"


# --- 1. save -------------------------------------------------------------------------------------------------------


def _check_places(session: Session) -> None:
    home = Path(os.path.realpath(session.home))
    if os.stat(home).st_uid != session.uid:
        raise ConversionError(f"{session.home} does not belong to this account, its settings stay as they are")
    for relative in (*REMOVED, XFCONF_FOLDER / "channel"):
        folder = (session.config_home / relative).parent
        if not Path(os.path.realpath(folder)).is_relative_to(home):
            raise ConversionError(f"{folder} is outside the home folder, its settings stay as they are")


def _check_removable(session: Session, channels: list[str], *others: Path) -> None:
    """Whether everything that _apply removes, and dconf's database, which each reset replaces, can be: that takes the
    right to write in the folder it is in, and in every folder below it that holds something, and no lock (chattr) on
    any of it. Only asked, not tried."""
    for relative in (*REMOVED, *others, *(XFCONF_FOLDER / f"{name}.xml" for name in channels)):
        path = session.config_home / relative
        if not os.path.lexists(path):
            continue
        folders, entries = [path.parent], [path.parent, path]
        if path.is_dir() and not path.is_symlink():
            for folder, below, files in os.walk(path, onerror=_raise):
                if below or files:
                    folders.append(Path(folder))
                entries += [Path(folder, name) for name in below + files]
        for folder in folders:
            if not os.access(folder, os.W_OK | os.X_OK):
                raise ConversionError(f"{folder} cannot be written in, the account's settings stay as they are")
        for entry in entries:
            if locked(entry):
                raise ConversionError(f"{entry} is locked (chattr), the account's settings stay as they are")


def _raise(error: OSError) -> None:
    raise error


def _save(session: Session, ident: str, root: Path, check_time: Callable[[], None], *, name: str = SAVED) -> None:
    """`ident`: the id of accounts.json. restore.py saves with the id of a request, under another `name`."""
    base = _own_folder(session.home)
    saved = base / name
    # What this conversion saved in earlier tries. Empty: this is the first save.
    copies = []
    if _saved_id(saved) == ident:
        copies = [path for path in sorted(base.glob(f"{name}*")) if _saved_id(path) == ident]
    temporary = base / f".{name}.new"
    remove(temporary)
    os.mkdir(temporary, 0o700)
    try:
        config = session.config_home
        write_new(temporary / DUMP, _dump(session, root).encode("utf-8", "surrogateescape"), sync=False)
        if (config / DCONF_DATABASE).exists():
            write_new(temporary / DATABASE, _content(config / DCONF_DATABASE, follow=True), sync=False)
        _save_channels(config / XFCONF_FOLDER, temporary / "xfconf", check_time)
        for source, part in ((SPICES, "spices"), (PANEL, "panel")):
            if os.path.lexists(config / source):
                _copy(config / source, temporary / part, check_time)
        types_with = input_method.save(session, temporary, check_time)
        info = {
            "schema": 1,
            "id": ident,
            "time": datetime.now().astimezone().isoformat(timespec="seconds"),
            "version": session.run(["dpkg-query", "-W", "-f", "${Version}", PACKAGES[0]]).stdout.strip(),
            "desktop": session.desktop,
            "input_method": types_with,
        }
        write_new(temporary / INFO, (json.dumps(info, indent=1) + "\n").encode("utf-8"), sync=False)
        if any(_holds(copy, temporary) for copy in copies):
            target = None
            shutil.rmtree(temporary)
        else:
            sync_tree(temporary, check_time)
            target = _free(saved, ident) if copies else saved
            if target == saved and os.path.lexists(saved):
                _move_aside(session, saved)
            os.rename(temporary, target)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    # Also without a new copy: an earlier run may have ended between its rename and this.
    sync_folder(base)
    if target is None:
        session.log("save: the settings are saved already")
    else:
        session.log(f"save: the settings are in ~/{'/'.join(SAVED_IN)}/{target.name}")


def _holds(copy: Path, new: Path) -> bool:
    """Whether every setting in `new` is in `copy` too, with the same value. After a cut there are only fewer, and the
    profile of Fcitx 5 may have Lotus in it already. The database file is not compared: each reset changes it, and what
    dconf can read of it is in the dump."""
    try:
        if not _dumped(new) <= _dumped(copy):
            return False
        return all(_same(copy / name, new / name) for name in os.listdir(new) if name not in (DUMP, DATABASE, INFO))
    except OSError:
        # A copy that cannot be read, or that lacks a part, holds nothing for certain.
        return False


def _dumped(copy: Path) -> set[tuple[str, str, str]]:
    return set(_entries(_content(copy / DUMP, follow=False).decode("utf-8", "surrogateescape")))


def _same(old: Path, new: Path) -> bool:
    """Whether `new`, with all that is below it, is at `old` too. More may be there."""
    if not os.path.lexists(old):
        return False
    kind = stat.S_IFMT(os.lstat(new).st_mode)
    if stat.S_IFMT(os.lstat(old).st_mode) != kind:
        return False
    if kind == stat.S_IFLNK:
        return os.readlink(old) == os.readlink(new)
    if kind == stat.S_IFDIR:
        return all(_same(old / name, new / name) for name in os.listdir(new))
    before, after = _content(old, follow=False), _content(new, follow=False)
    return before == after or (new.name == input_method.PROFILE and input_method.is_taken_over(before, after))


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
    """The id in info.json of a copy; None when there is no copy, or none that says which one it is. A disk or a server
    that does not give the file is an error, which ends this try: a finished copy must not pass for a foreign one."""
    if saved.is_symlink():
        return None
    try:
        info = json.loads(read_regular(saved / INFO, 1 << 16, follow=False))
    except ValueError:
        return None
    except OSError as error:
        # Not there, a link or a socket; without a number: read_regular's, for a folder or a FIFO.
        if error.errno in (None, errno.ENOENT, errno.ENOTDIR, errno.ELOOP, errno.ENXIO):
            return None
        raise
    ident = info.get("id") if isinstance(info, dict) else None
    return ident if isinstance(ident, str) and ID_RE.match(ident) else None


def _move_aside(session: Session, saved: Path) -> None:
    free = _free(saved, _saved_id(saved) or "old")
    os.rename(saved, free)
    session.log(f"save: the older copy is now {free.name}")


def _free(saved: Path, suffix: str) -> Path:
    """`<name of saved>.<suffix>` next to `saved`, with .1, .2 when that name is taken."""
    name = f"{saved.name}.{suffix}"
    free, number = saved.with_name(name), 0
    while os.path.lexists(free):
        number += 1
        free = saved.with_name(f"{name}.{number}")
    return free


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
            write_new(target / name, _content(source / name, follow=True), sync=False)


def _copy(source: Path, target: Path, check_time: Callable[[], None], *, private: bool = True) -> None:
    """Copy a file or a folder with all it holds; a link as a link. A socket or a FIFO holds nothing to save. private:
    the copy is the person's alone (0600, 0700); else, as on the way back, it gets the rights of a new file of the
    person (their umask), which the copy does not keep."""
    check_time()
    mode = os.lstat(source).st_mode
    if stat.S_ISLNK(mode):
        os.symlink(os.readlink(source), target)
    elif stat.S_ISDIR(mode):
        os.mkdir(target, 0o700 if private else 0o777)
        for name in sorted(os.listdir(source)):
            _copy(source / name, target / name, check_time, private=private)
    elif stat.S_ISREG(mode):
        write_new(target, _content(source, follow=False), 0o600 if private else 0o666 & ~_umask(), sync=False)


def _umask() -> int:
    mask = os.umask(0o077)
    os.umask(mask)
    return mask


def _content(path: Path, *, follow: bool) -> bytes:
    data = read_regular(path, MAX_FILE_BYTES + 1, follow=follow)
    if len(data) > MAX_FILE_BYTES:
        raise ConversionError(f"{path} is too big to save")
    return data


# --- 2. apply ------------------------------------------------------------------------------------------------------


def _apply(session: Session, keys: DefaultKeys, root: Path, check_time: Callable[[], None]) -> None:
    refused = []
    # Only what the account holds now: resetting any other key changes nothing and costs a process.
    held = {_path(group, key) for group, key, _ in _entries(_dump(session, root))}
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
        try:
            file.unlink(missing_ok=True)
        except OSError:
            refused.append(channel)
            continue
        sync_folder(file.parent)
    if refused:
        # Before the folders: they go once, in the run that finishes, and not again after each further try.
        raise ConversionError(f"{len(refused)} resets were refused: {' '.join(refused)}")
    for folder in (SPICES, PANEL):
        path = session.config_home / folder
        if os.path.lexists(path):
            remove(path)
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
