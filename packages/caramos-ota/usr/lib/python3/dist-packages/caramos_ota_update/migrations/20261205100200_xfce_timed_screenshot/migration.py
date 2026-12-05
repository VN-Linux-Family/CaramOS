"""CaramOS Xfce: Ctrl+Print takes the whole screen 5 seconds later, with a tick each second and a shutter sound
(ticket H-1250): `caramos-print-screen --delay 5` (this package).

On Xfce an open menu (the Start menu, the Control Center, an application's menu) holds the keyboard, so Print Screen
cannot reach its shortcut and nothing is taken. Ctrl+Print, pressed before the menu is opened, leaves time to open
it; the sounds say when the picture is taken, because the menu hides the notification. "Screenshot in 5 seconds" in
the menu (caramos-timed-screenshot.desktop, this package) does the same on both editions.

- CaramOS's default shortcuts (the ISO's xfce4-keyboard-shortcuts.xml) get it in commands/default, which an account
  copies at its first login.
- Each user with shortcuts of their own gets /commands/custom/<Primary>Print through xfconf-query as each user, through
  the xfconfd of their session when they are logged in (as migration 20261120100000): Xfce takes it at once.
A user who has Ctrl+Print for something else keeps it.
"""

from __future__ import annotations

import importlib
from pathlib import Path

from caramos_ota_update.context import MigrationContext
from caramos_ota_update.desktop import XFCE, current_desktop

DESCRIPTION = "Xfce: Ctrl+Print takes the screen 5 seconds later, with sounds"

screenshot = importlib.import_module("caramos_ota_update.migrations.20261112100000_screenshot_shortcuts.migration")
clipboard = importlib.import_module("caramos_ota_update.migrations.20261120100000_clipboard_history.migration")
accelerator = screenshot.accelerator

COMMAND = "caramos-print-screen --delay 5"
KEY = "<Primary>Print"
XFCE_SHORTCUTS = clipboard.XFCE_SHORTCUTS
XFCE_PROPERTY = f'<property name="&lt;Primary&gt;Print" type="string" value="{COMMAND}"/>'
PRINT = '<property name="Print" type="string" value="caramos-print-screen"/>'


def xfce_defaults_updated(text: str) -> str:
    """CaramOS's Xfce shortcuts with Ctrl+Print in commands/default, after Print when it is there; "" when Ctrl+Print
    is there already or the file is not as expected."""

    default = clipboard._commands_default(text)
    if default is None:
        return ""
    if any(accelerator(item.get("name", "")) == accelerator(KEY) for item in default):
        return ""
    lines = text.splitlines(keepends=True)
    opened = next((index for index, line in enumerate(lines) if '<property name="commands"' in line), None)
    if opened is None:
        return ""
    start = next((index for index in range(opened, len(lines)) if '<property name="default"' in lines[index]), None)
    if start is None:
        return ""
    end = next((index for index in range(start + 1, len(lines)) if lines[index].strip() == "</property>"), None)
    if end is None or end == start + 1:
        return ""
    after = next((index for index in range(start + 1, end) if lines[index].strip() == PRINT), end - 1)
    model = lines[after]
    indent = model[:len(model) - len(model.lstrip())]
    new = "".join(lines[:after + 1] + [f"{indent}{XFCE_PROPERTY}\n"] + lines[after + 1:])
    check = clipboard._commands_default(new)
    if check is None or not any(item.get("name") == KEY and item.get("value") == COMMAND for item in check):
        return ""
    return new


def xfce_plan(properties: dict[str, str]) -> str:
    """What to do for a user with these shortcuts: "set", or why not."""

    custom = {name: value for name, value in properties.items() if name.startswith("/commands/custom/")}
    if not custom:
        return "no shortcuts of their own yet: the defaults apply at their first login"
    if COMMAND in custom.values():
        return "already has the timed screenshot"
    for name in properties:
        parts = name.split("/")
        if len(parts) >= 4 and parts[1] in ("commands", "xfwm4") and parts[2] == "custom":
            if accelerator(parts[3]) == accelerator(KEY):
                return f"{KEY} does something else: leave it"
    return "set"


def xfce_user(context: MigrationContext, username: str, uid: int,
              runtime_root: Path = clipboard.RUNTIME_ROOT) -> None:
    runtime = runtime_root / str(uid)
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "XDG_CONFIG_DIRS": clipboard.XFCE_CONFIG_DIRS}
    prefix = ["runuser", "-u", username, "--"]
    if clipboard._logged_in(uid, runtime_root):
        env.update(XDG_RUNTIME_DIR=str(runtime), DBUS_SESSION_BUS_ADDRESS=f"unix:path={runtime}/bus")
    else:
        prefix += ["dbus-run-session", "--"]
    listed = context.run_command([*prefix, *clipboard.XFCE_QUERY, "-l", "-v"], allow_fail=True, env=env)
    if listed is None:
        return
    plan = xfce_plan(clipboard.xfce_properties(listed.stdout)) if listed.returncode == 0 \
        else "no keyboard shortcuts channel"
    if plan != "set":
        context.log(f"Xfce shortcuts of {username}: {plan}")
        return
    result = context.run_command([*prefix, *clipboard.XFCE_QUERY, "-p", f"/commands/custom/{KEY}", "-n", "-t",
                                  "string", "-s", COMMAND], allow_fail=True, env=env)
    if result is not None and result.returncode != 0:
        context.log(f"warning: could not set {KEY} for {username}: {result.stderr.strip()}")
    else:
        context.log(f"{KEY} takes a timed screenshot for {username}")


def xfce_defaults(context: MigrationContext, path: Path = XFCE_SHORTCUTS) -> None:
    try:
        new = xfce_defaults_updated(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        context.log(f"no {path}")
        return
    except (OSError, UnicodeDecodeError):
        new = ""
    if new:
        context.write_file_if_changed(path, new)
    else:
        context.log(f"{path} has Ctrl+Print already, or is not as expected; left alone")


def run(context: MigrationContext, desktop: str | None = None) -> None:
    desktop = current_desktop() if desktop is None else desktop
    if desktop != XFCE:
        context.log(f"desktop {desktop}: the timed screenshot is in the menu; no shortcut to add")
        return
    xfce_defaults(context)
    if context.dry_run:
        context.log(f"give {KEY} to {COMMAND} for every Xfce user")
        return
    for username, uid, _home in clipboard._desktop_users():
        xfce_user(context, username, uid)
