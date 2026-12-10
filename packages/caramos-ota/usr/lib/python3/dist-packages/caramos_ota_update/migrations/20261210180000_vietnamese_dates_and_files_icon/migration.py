"""Dates the Vietnamese way, and the Files icon on the desktop called "Tệp tin".

The dates come with the package and show from the next login. Vietnamese catalogs that hold only the changed messages
(po/cinnamon-desktop, po/cinnamon) give Cinnamon's taskbar clock "Thứ năm 17:33, 10 tháng 12", its tooltip "Thứ năm,
ngày 10 tháng 12 năm 2026" and the lock screen "Thứ năm, 10 tháng 12", instead of Mint's "10 Tháng 12" and the
English order "Tháng 12 10". The Xfce Control Center's clock says "10 tháng 12" too (caramos_xfce_cc.clock).

This migration does the Files icon. CaramOS puts a Files (Nemo) launcher on every new account's Desktop from
/etc/skel/Desktop/nemo.desktop, a copy of an older nemo.desktop without Name[vi] and Comment[vi]: Vietnamese sessions
showed "Files" under the icon, on both editions. The ISO's copy now has both lines. This adds them to
/etc/skel/Desktop/nemo.desktop and to the copy on each desktop user's Desktop, only where the file is still, byte for
byte, the one CaramOS shipped (OLD_SHA256): a launcher someone changed or replaced stays as it is.

The copy of a user with a session open changes at their next login, before the desktop starts, from any update
(LOGIN_ACTIONS). On Xfce a launcher runs only while its checksum in the GIO metadata matches the file, and at login
caramos-trust-desktop-launchers stores the new one because the file then matches /etc/skel/Desktop. Changed under an
open Xfce desktop, the icon would ask "Untrusted application launcher" until then.
"""

from __future__ import annotations

import hashlib
import os
import pwd
import tempfile
from pathlib import Path

from caramos_ota_update import deferred
from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Give the Files icon on the desktop its Vietnamese name"
MIGRATION = Path(__file__).resolve().parent.name
LOGIN_STEP = "files-icon-name"

NAME = "nemo.desktop"
SKEL_DESKTOP = Path("/etc/skel/Desktop")
PASSWD_HOME_ROOT = Path("/home")
# /etc/skel/Desktop/nemo.desktop as CaramOS shipped it up to 1.5.4.
OLD_SHA256 = "ac51300154e0ac9607ff61b6572f2c9a5ecfdf962d65f837fb29fc3b0e15391c"
# Each Vietnamese line goes before the Chinese one of the same key, as in the ISO's copy.
LINES = (("Name[zh_CN]=文件\n", "Name[vi]=Tệp tin\n"),
         ("Comment[zh_CN]=访问和组织文件\n", "Comment[vi]=Truy cập và sắp xếp các tập tin\n"))


def with_vietnamese(text: str) -> str:
    for before, line in LINES:
        text = text.replace(before, line + before, 1)
    return text


def _desktop_users() -> list[pwd.struct_passwd]:
    users = []
    for info in pwd.getpwall():
        if not 1000 <= info.pw_uid < 60000 or info.pw_shell.endswith(("nologin", "false")):
            continue
        home = Path(info.pw_dir)
        if PASSWD_HOME_ROOT not in home.parents or not home.is_dir():
            continue
        users.append(info)
    return sorted(users, key=lambda info: info.pw_uid)


def desktop_dir(home: Path) -> Path:
    """The user's Desktop folder: XDG_DESKTOP_DIR when set to a folder in the home, else ~/Desktop."""

    try:
        lines = (home / ".config/user-dirs.dirs").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        lines = []
    for line in lines:
        key, _sep, value = line.strip().partition("=")
        if key != "XDG_DESKTOP_DIR":
            continue
        value = value.strip().strip('"')
        if value.startswith("$HOME/") and len(value) > len("$HOME/"):
            return home / value[len("$HOME/"):]
    return home / "Desktop"


def _safe_user_dir(directory: Path, home: Path, uid: int) -> bool:
    if directory.is_symlink() or not directory.is_dir():
        return False
    resolved = directory.resolve()
    return home.resolve() in resolved.parents and resolved.stat().st_uid == uid


def name_files(context, path: Path, uid: int | None) -> bool:
    """Add the Vietnamese lines to path when it is CaramOS's launcher as shipped (owned by uid when given); context
    is a MigrationContext, or the deferred.Session of a login."""

    try:
        # O_NOFOLLOW: this may run as root in a folder the user owns.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return False
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        data = handle.read()
    if (uid is not None and info.st_uid != uid) or hashlib.sha256(data).hexdigest() != OLD_SHA256:
        done = all(line + before in data.decode("utf-8", "replace") for before, line in LINES)
        context.log(f"keep {path}: " + ("it has its Vietnamese name" if done else "not the launcher CaramOS shipped"))
        return False
    context.log(f"Files icon in Vietnamese: {path}")
    if getattr(context, "dry_run", False):
        return True
    # A new file renamed over the old one: nothing the user put in their folder can redirect this write.
    fd, staging = tempfile.mkstemp(prefix=f".{NAME}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(with_vietnamese(data.decode("utf-8")))
            os.fchmod(handle.fileno(), info.st_mode & 0o7777)
            if os.geteuid() == 0:
                os.fchown(handle.fileno(), info.st_uid, info.st_gid)
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise
    return True


def run(context: MigrationContext) -> None:
    name_files(context, SKEL_DESKTOP / NAME, None)
    for info in _desktop_users():
        if deferred.logged_in(info.pw_uid):
            deferred.queue_for_login(context, MIGRATION, LOGIN_STEP, info.pw_name, info.pw_uid)
            continue
        home = Path(info.pw_dir)
        directory = desktop_dir(home)
        if not _safe_user_dir(directory, home, info.pw_uid):
            context.log(f"skip {info.pw_name}: no usable Desktop folder at {directory}")
            continue
        name_files(context, directory / NAME, info.pw_uid)


# The next login ---------------------------------------------------------------------------------------------------

def name_files_at_login(session: deferred.Session) -> None:
    directory = desktop_dir(session.home)
    if not _safe_user_dir(directory, session.home, session.uid):
        session.log(f"no usable Desktop folder at {directory}")
        return
    name_files(session, directory / NAME, session.uid)


LOGIN_ACTIONS = {LOGIN_STEP: name_files_at_login}
