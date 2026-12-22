"""CaramOS Xfce: every new window opens in the middle of the screen.

xfwm4 places a new window that sets no position itself (dialogs open over their parent anyway) in one of two ways:
centred (CaramOS's placement_mode "center"), or "smartly", where it covers the fewest other windows, which on an empty
desktop is the top left corner. Which one depends on the window's size: xfwm4 4.18 centres a window smaller than
placement_ratio percent of the screen's free area and places larger ones smartly, and centres every window when the
ratio is 100 or more (src/placement.c, clientInitPosition). With Mint's ratio 20, Mousepad, Thunar, the App Center
and CaramOS Looks all went to the top left corner. The xfwm4 channel's /general/placement_ratio becomes 100:
- in CaramOS's system default (/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfwm4.xml, which the Xfce
  session reads before Xfce's own), for accounts that never had it;
- for each account where it is still 20 with the windows centred: that is the old default, not a choice. Another
  ratio, or windows placed under the mouse, stays.
A logged-in user gets it at once, through the xfconfd of the session: xfwm4 follows the change, so the next window
opens in the middle. That runs before the system default is rewritten. A session's xfconfd may read the new default
file at once and answer 100 while the running xfwm4 still holds 20 (seen on caramxfce1.5.4c): it never hears of a
change, and setting the same value again sends none. Another user goes through a D-Bus session of its own, as
migration 20261126200100 does, after the default: only an account with 20 in its own settings still needs it.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Xfce: new windows open in the middle of the screen"

DEFAULTS = Path("/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfwm4.xml")
USER_SETTINGS = Path(".config/xfce4/xfconf/xfce-perchannel-xml/xfwm4.xml")
RATIO = "/general/placement_ratio"
MODE = "/general/placement_mode"
OLD = "20"
NEW = "100"
CENTRED = "center"
_RATIO = re.compile(r'<property name="placement_ratio" type="int" value="([^"]*)"\s*/>')

clipboard = importlib.import_module("caramos_ota_update.migrations.20261120100000_clipboard_history.migration")


def defaults_updated(text: str) -> str:
    """CaramOS's xfwm4 defaults with the ratio 100; "" when there is nothing to change (another ratio, or not the
    layout CaramOS ships: someone else's file)."""

    match = _RATIO.search(text)
    if match is None or match.group(1) != OLD:
        return ""
    return text[:match.start(1)] + NEW + text[match.end(1):]


def xfce_defaults(context: MigrationContext, path: Path = DEFAULTS) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        context.log(f"{path} is missing: Xfce's own defaults stay")
        return
    except (OSError, UnicodeDecodeError) as exc:
        context.log(f"warning: {path} could not be read ({exc}); left alone")
        return
    new = defaults_updated(text)
    if new:
        context.write_file_if_changed(path, new)
    else:
        context.log(f"{path}: windows already centred, or placed another way; kept")


def xfce_user(context: MigrationContext, username: str, uid: int, home: Path,
              runtime_root: Path = clipboard.RUNTIME_ROOT) -> None:
    logged_in = clipboard._logged_in(uid, runtime_root)
    if not logged_in and not (home / USER_SETTINGS).is_file():
        context.log(f"windows of {username}: the system default, in the middle")
        return
    runtime = runtime_root / str(uid)
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "XDG_CONFIG_DIRS": clipboard.XFCE_CONFIG_DIRS}
    prefix = ["runuser", "-u", username, "--"]
    if logged_in:
        env.update(XDG_RUNTIME_DIR=str(runtime), DBUS_SESSION_BUS_ADDRESS=f"unix:path={runtime}/bus")
    else:
        prefix += ["dbus-run-session", "--"]

    def read(prop: str) -> str:
        result = context.run_command([*prefix, "xfconf-query", "-c", "xfwm4", "-p", prop], allow_fail=True, env=env)
        return result.stdout.strip() if result is not None and result.returncode == 0 else ""

    ratio = read(RATIO)
    if ratio != OLD:
        context.log(f"windows of {username}: " + (f"ratio {ratio}, kept" if ratio
                                                   else "the system default, in the middle"))
        return
    mode = read(MODE)
    if mode != CENTRED:
        context.log(f"windows of {username}: placed '{mode or 'unknown'}', kept")
        return
    result = context.run_command([*prefix, "xfconf-query", "-c", "xfwm4", "-p", RATIO, "-n", "-t", "int", "-s", NEW],
                                 allow_fail=True, env=env)
    if result is None or result.returncode != 0:
        context.log(f"warning: small windows of {username} still open in the corner: "
                    f"{result.stderr.strip() if result is not None else 'not run'}")
    else:
        context.log(f"windows of {username}: in the middle" + (" from now on" if logged_in else ""))


def run(context: MigrationContext) -> None:
    if context.dry_run:
        xfce_defaults(context)
        context.log("centre the new windows of every Xfce user still at the old placement ratio 20")
        return
    users = clipboard._desktop_users()
    logged_in = [user for user in users if clipboard._logged_in(user[1])]
    for username, uid, home in logged_in:  # while their xfconfd still sees 20: a real change, which xfwm4 hears
        xfce_user(context, username, uid, home)
    xfce_defaults(context)
    for username, uid, home in users:
        if (username, uid, home) not in logged_in:
            xfce_user(context, username, uid, home)
