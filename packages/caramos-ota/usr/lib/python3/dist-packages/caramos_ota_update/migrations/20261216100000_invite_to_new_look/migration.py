"""Accounts from before 1.6.0 still on CaramOS's old look are invited, once, to try the new CaramOS look.

Since 1.6.0 a new account starts on the new CaramOS look ("Bạn quen dùng máy nào?" puts it on at the first login). An
account made before keeps the look it has: this only leaves CaramOS Looks' first-run mark in it, saying "invite"
(engine.INVITE). At the next login the chooser (caramos-customize --first-run, from its autostart entry) opens as
"CaramOS có giao diện mới" with the look in use picked; nothing changes unless the person picks another card.

Not invited: an account on a look of its own (Windows, macOS, Unity, an edited look, or the new CaramOS look already:
look.user_has_custom_look), one that has a mark already, and every account of a computer with one look for all of
them (CaramOS Looks' Mọi tài khoản, /etc/caramos/look/system.json: a computer lab keeps the look its admin set).

Once only, also when the migration runs again (an update cut off before the ledger records it): the chooser deletes
the mark when it closes, so a second mark would ask again someone who already answered. Next to the mark goes
"invited" (STAMP), which CaramOS Looks never touches; an account that has it is not invited again.

Root writes in the person's home, so every folder on the way is opened without following a link, and the mark is
created only where none is, owned by the person. It is a file, read at the next login: a person logged in during the
update sees nothing until then, and an automatic update may do it.
"""

from __future__ import annotations

import importlib
import os
from pathlib import Path

from caramos_ota_update import look
from caramos_ota_update.context import MigrationContext
from caramos_ota_update.desktop import CINNAMON, XFCE, current_desktop

DESCRIPTION = "Invite accounts on the old CaramOS look to try the new one at their next login"

CHOOSER = Path("/usr/share/caramos-ota/customize/firstrun.py")
SYSTEM_LOOK = Path("/etc/caramos/look/system.json")
FOLDERS = (".config", "caramos", "look")
MARK = "first-run"
INVITE = "invite\n"
STAMP = "invited"  # stays after the chooser took the mark away: the invitation is never given twice


def leave_mark(home: Path, uid: int, gid: int) -> bool:
    """Write the invitation into home/.config/caramos/look/first-run as the account's -> whether it was written (not
    when the mark is there already, nor when the account was invited before: STAMP). Never follows a link; a folder or
    file it makes is the account's."""

    fds = [os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)]
    try:
        for name in FOLDERS:
            try:
                os.mkdir(name, 0o755 if name != ".config" else 0o700, dir_fd=fds[-1])
                made = True
            except FileExistsError:
                made = False
            fds.append(os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fds[-1]))
            if made:
                os.fchown(fds[-1], uid, gid)
        try:
            stamp = os.open(STAMP, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=fds[-1])
        except FileExistsError:
            return False
        try:
            os.fchown(stamp, uid, gid)
        finally:
            os.close(stamp)
        try:
            fd = os.open(MARK, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=fds[-1])
        except FileExistsError:
            return False
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            os.fchown(file.fileno(), uid, gid)
            file.write(INVITE)
        return True
    finally:
        for fd in fds:
            os.close(fd)


def run(context: MigrationContext, desktop: str | None = None) -> None:
    desktop = current_desktop() if desktop is None else desktop
    if desktop not in (CINNAMON, XFCE):
        context.log("not a CaramOS edition with CaramOS Looks; nobody to invite")
        return
    if not CHOOSER.exists():
        context.log(f"warning: {CHOOSER} is missing; nobody to invite")
        return
    if SYSTEM_LOOK.exists():
        context.log("one look for every account (Mọi tài khoản); nobody is invited")
        return
    help_applet = importlib.import_module("caramos_ota_update.migrations.20261012180000_add_help_applet.migration")
    for username, uid, home in help_applet._desktop_users():
        if look.user_has_custom_look(home):
            context.log(f"{username} has a look of their own; not invited")
            continue
        if context.dry_run:
            context.log(f"invite {username} to the new CaramOS look at their next login")
            continue
        try:
            gid = os.stat(home).st_gid
            written = leave_mark(home, uid, gid)
        except OSError as error:
            context.log(f"warning: could not invite {username}: {error}")
            continue
        context.log(f"{username} invited to the new CaramOS look" if written else
                    f"{username} was invited before, or has CaramOS Looks' first-run mark already; left as it is")
