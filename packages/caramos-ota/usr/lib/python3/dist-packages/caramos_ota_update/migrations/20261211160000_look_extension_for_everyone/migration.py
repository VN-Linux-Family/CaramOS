"""CaramOS Looks' Cinnamon extension on for every account: CaramOS's own Start logo turns a little on hover.

The extension (caramos-look@caramos, from the package into /usr/share/cinnamon/extensions) loads the stylesheet of a
look from CaramOS Looks and turns the khế of the Start button when the pointer comes to it or it is clicked. CaramOS Looks
switches it on for an account the first time it applies a look, and so does "Bạn quen dùng máy nào?" at a new
account's first login. Accounts from before 1.6.0 that never open CaramOS Looks would keep a still logo, so this switches
it on for them too (design 7.9: "Bật cho mọi người bằng một migration"). Without a look it does nothing else: no
stylesheet to load, and its repair of broken bars needs a look in use (engine.repair).

Only Cinnamon has the extension. It is added to the account's enabled-extensions, after the ones there. A user who is
logged in gets it at their next login, before Cinnamon starts (deferred.queue_for_login, LOGIN_ACTIONS), not in the
middle of their session; other accounts change at once.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path
from typing import Callable

from caramos_ota_update import deferred
from caramos_ota_update.context import MigrationContext
from caramos_ota_update.desktop import CINNAMON, current_desktop

DESCRIPTION = "CaramOS Looks' Cinnamon extension on for every account"

MIGRATION = "20261211160000_look_extension_for_everyone"
STEP = "look-extension"
SCHEMA = "org.cinnamon"
KEY = "enabled-extensions"
UUID = "caramos-look@caramos"
EXTENSION = Path("/usr/share/cinnamon/extensions") / UUID / "metadata.json"
_NAME = re.compile(r"'((?:[^'\\]|\\.)*)'")


def enabled(value: str) -> list[str] | None:
    """The extensions in gsettings' text for enabled-extensions ("['a@b', 'c@d']", "@as []"); None for another
    text."""

    value = value.strip()
    if value in ("@as []", "[]"):
        return []
    if not (value.startswith("[") and value.endswith("]")):
        return None
    return _NAME.findall(value)


def with_ours(names: list[str]) -> str:
    """gsettings' text for `names` with the extension after them."""

    return "[" + ", ".join(f"'{name}'" for name in [*names, UUID]) + "]"


def switch_on(read: Callable[[], str | None], write: Callable[[str], tuple[bool, str]], log: Callable[[str], None],
              username: str) -> bool:
    """Add the extension to the account's enabled-extensions unless it is there. read() gives gsettings' text (None
    when it failed); write(value) gives (whether it worked, the error)."""

    names = enabled(read() or "")
    if names is None:
        log(f"warning: could not read the Cinnamon extensions of {username}; left as they are")
        return False
    if UUID in names:
        log(f"CaramOS Looks' extension is already on for {username}")
        return False
    ok, error = write(with_ours(names))
    if ok:
        log(f"CaramOS Looks' extension on for {username}")
    else:
        log(f"warning: could not switch CaramOS Looks' extension on for {username}: {error.strip()[:200]}")
    return ok


def extension_user(username: str, uid: int, home: Path, log: Callable[[str], None]) -> None:
    """An account that is not logged in: at once, through runuser."""

    help_applet = importlib.import_module("caramos_ota_update.migrations.20261012180000_add_help_applet.migration")
    env = help_applet._user_environment(username, uid, home)

    def read() -> str | None:
        result = help_applet._gsettings(username, env, ["get", SCHEMA, KEY])
        return result.stdout if result.returncode == 0 else None

    def write(value: str) -> tuple[bool, str]:
        result = help_applet._gsettings(username, env, ["set", SCHEMA, KEY, value])
        return result.returncode == 0, result.stderr

    switch_on(read, write, log, username)


def extension_at_login(session: deferred.Session) -> None:
    """A user who was logged in during the update: at their next login, before Cinnamon starts."""

    if session.desktop != CINNAMON or not EXTENSION.exists():
        return

    def read() -> str | None:
        result = session.gsettings("get", SCHEMA, KEY)
        return result.stdout if result.returncode == 0 else None

    def write(value: str) -> tuple[bool, str]:
        result = session.gsettings("set", SCHEMA, KEY, value)
        return result.returncode == 0, result.stderr

    switch_on(read, write, session.log, session.username)


def run(context: MigrationContext, desktop: str | None = None) -> None:
    desktop = current_desktop() if desktop is None else desktop
    if desktop != CINNAMON:
        context.log("not the Cinnamon edition; the extension is Cinnamon's")
        return
    if not EXTENSION.exists():
        context.log(f"warning: {EXTENSION} is missing; nothing to switch on")
        return
    help_applet = importlib.import_module("caramos_ota_update.migrations.20261012180000_add_help_applet.migration")
    for username, uid, home in help_applet._desktop_users():
        if deferred.logged_in(uid):
            deferred.queue_for_login(context, MIGRATION, STEP, username, uid)
        elif context.dry_run:
            context.log(f"CaramOS Looks' extension: switch it on for {username}")
        else:
            extension_user(username, uid, home, context.log)
    context.log("CaramOS's Start logo turns on hover for every account (CaramOS Looks' extension)")


LOGIN_ACTIONS = {STEP: extension_at_login}
