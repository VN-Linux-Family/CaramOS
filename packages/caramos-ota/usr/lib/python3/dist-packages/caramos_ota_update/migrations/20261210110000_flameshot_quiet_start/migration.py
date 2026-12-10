"""Flameshot starts without its English greeting.

Flameshot (screenshots, started at every login by /etc/skel's autostart entry) shows "Hello, I'm here! Click icon in
the tray to take a screenshot or click with a right button to see more options." in a balloon from the tray each time
it starts, in English: its Vietnamese catalog lacks the words. It starts at every login, and again when the icon theme
changes (caramos-tray-refresh starts it again so that its flame takes the new colours; Tùy biến changes icon themes).

Flameshot reads its settings through Qt, which looks in /etc/xdg/flameshot/flameshot.ini for a setting the account's
own ~/.config/flameshot/flameshot.ini does not have. CaramOS's file there turns the greeting off for everyone; a
person who turned it on in Flameshot's settings keeps it. A file already there is someone else's and stays.
"""

from __future__ import annotations

from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Flameshot starts without its English greeting"

DEFAULTS = Path("/etc/xdg/flameshot/flameshot.ini")
DEFAULTS_INI = """# CaramOS: Flameshot starts without its English greeting (migration 20261210110000_flameshot_quiet_start).
# Each account's ~/.config/flameshot/flameshot.ini comes first.
[General]
showStartupLaunchMessage=false
"""


def run(context: MigrationContext, path: Path = DEFAULTS) -> None:
    if path.exists() or path.is_symlink():
        context.log(f"{path} is already there; left as it is")
        return
    if context.dry_run:
        context.log(f"write {path}: Flameshot starts without its greeting")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(DEFAULTS_INI, encoding="utf-8")
    path.chmod(0o644)
    context.log(f"wrote {path}: Flameshot starts without its greeting")
