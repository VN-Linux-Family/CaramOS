"""Open and Save dialogs fit the screen on the Xfce edition.

GTK 3's file dialog (Firefox, Chrome, and the portal's dialog that GTK 4 and Flatpak apps show) opens at the size saved
in org.gtk.Settings.FileChooser window-size, and at GTK's own size while that is (-1, -1). With CaramOS's font that
size is 1096x822: taller than a 768 or 800 px screen, so Save and Cancel sat under the screen's edge, and xfwm4 does
not shrink a window to the screen as Cinnamon does. The package's gschema override
(60_caramos-ota.gschema.override) gives Xfce sessions 880x560.

GTK saves the dialog's size as the account's own each time a dialog closes, so an account that opened one before has
the tall size as its own, and the new default would not reach it. An own size taller than TALL is reset: such a
dialog does not fit a 1366x768 screen under the panel. A smaller size of its own stays, and so does an account
without one. An app that was already running when the package came keeps the old default until it starts again, and
would save the tall size once more at its next dialog: for a user who is logged in, the reset waits for their next
login, before the desktop starts (deferred.queue_for_login, LOGIN_ACTIONS), whichever way the update came. Accounts
that are not logged in change at once.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path
from typing import Callable

from caramos_ota_update import deferred
from caramos_ota_update.context import MigrationContext
from caramos_ota_update.desktop import XFCE, current_desktop

DESCRIPTION = "Open and Save dialogs fit the screen on the Xfce edition"

MIGRATION = "20261211140000_xfce_file_dialogs_fit"
STEP = "file-dialog-size"
SCHEMA = "org.gtk.Settings.FileChooser"
KEY = "window-size"
DCONF_KEY = "/org/gtk/settings/file-chooser/window-size"
TALL = 680
_SIZE = re.compile(r"^\(\s*(-?\d+)\s*,\s*(-?\d+)\s*\)$")


def own_height(value: str) -> int | None:
    """The height in an account's own window-size, as dconf prints it ("(1096, 822)"); None for no value or another
    text."""

    match = _SIZE.match(value.strip())
    return int(match.group(2)) if match else None


def reset_if_tall(read: Callable[[], str | None], reset: Callable[[], tuple[bool, str]], log: Callable[[str], None],
                  username: str) -> bool:
    """Reset the account's own size when it is taller than TALL. read() gives dconf's text (None when it failed);
    reset() gives (whether it worked, the error)."""

    value = (read() or "").strip()
    height = own_height(value)
    if height is None or height <= TALL:
        log(f"file dialogs of {username}: " + (f"{value} of their own; left as it is" if value
                                               else "the system's default"))
        return False
    ok, error = reset()
    if ok:
        log(f"file dialogs of {username}: {value} did not fit the screen; the new default applies")
    else:
        log(f"warning: could not reset the file dialog size for {username}: {error.strip()[:200]}")
    return ok


def file_dialog_user(context: MigrationContext, username: str, uid: int, home: Path) -> None:
    """An account that is not logged in: at once, through runuser."""

    help_applet = importlib.import_module("caramos_ota_update.migrations.20261012180000_add_help_applet.migration")
    env = help_applet._user_environment(username, uid, home)

    def read() -> str | None:
        own = context.run_command(["runuser", "-u", username, "--", "dconf", "read", DCONF_KEY], allow_fail=True,
                                  env=env)
        return own.stdout if own is not None and own.returncode == 0 else None

    def reset() -> tuple[bool, str]:
        result = help_applet._gsettings(username, env, ["reset", SCHEMA, KEY])
        return result.returncode == 0, result.stderr

    reset_if_tall(read, reset, context.log, username)


def file_dialog_at_login(session: deferred.Session) -> None:
    """A user who was logged in during the update: at their next login, before any app starts."""

    if session.desktop != XFCE:
        return

    def read() -> str | None:
        own = session.run(["dconf", "read", DCONF_KEY])
        return own.stdout if own.returncode == 0 else None

    def reset() -> tuple[bool, str]:
        result = session.gsettings("reset", SCHEMA, KEY)
        return result.returncode == 0, result.stderr

    reset_if_tall(read, reset, session.log, session.username)


def run(context: MigrationContext, desktop: str | None = None) -> None:
    desktop = current_desktop() if desktop is None else desktop
    if desktop != XFCE:
        context.log("not the Xfce edition; Cinnamon fits dialogs to the screen itself")
        return
    help_applet = importlib.import_module("caramos_ota_update.migrations.20261012180000_add_help_applet.migration")
    for username, uid, home in help_applet._desktop_users():
        if deferred.logged_in(uid):
            deferred.queue_for_login(context, MIGRATION, STEP, username, uid)
        elif context.dry_run:
            context.log(f"file dialogs of {username}: reset an own size taller than {TALL} px")
        else:
            file_dialog_user(context, username, uid, home)
    context.log("Open and Save dialogs open at 880x560 on Xfce unless an account has a size of its own that fits")


LOGIN_ACTIONS = {STEP: file_dialog_at_login}
