"""CaramOS's theme setup starts at an account's first login only, as meant.

/etc/xdg/autostart/caramos-theme.desktop comes from the ISO, not from a package, so only a migration can change it on
installed computers. It said "AutostartCondition=unless-exists .config/caramos-theme-applied". The session reads a
relative path there from the account's config folder ($XDG_CONFIG_HOME, ~/.config), so it looked for
~/.config/.config/caramos-theme-applied, which nothing writes: the entry started at every login, and
caramos-theme-apply stopped at once on its own marker, ~/.config/caramos-theme-applied. The App Center's Startup apps
page showed it as starting at each login too.

The condition becomes "unless-exists caramos-theme-applied", the marker itself, as in the ISO's file. Only that line
changes: the rest of an entry someone changed stays, and an entry without the line, or with another condition, is
left as it is. An account that never logged in has no marker, so the setup still runs at its first login.
"""

from __future__ import annotations

from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "CaramOS's theme setup starts at an account's first login only"

ENTRY = Path("/etc/xdg/autostart/caramos-theme.desktop")
OLD = "AutostartCondition=unless-exists .config/caramos-theme-applied"
NEW = "AutostartCondition=unless-exists caramos-theme-applied"


def fixed(text: str) -> str:
    """The entry with the condition that names the marker; "" when there is nothing to change."""

    lines = text.splitlines(keepends=True)
    changed = False
    for index, line in enumerate(lines):
        if line.rstrip("\r\n") == OLD:
            lines[index] = NEW + line[len(OLD):]
            changed = True
    return "".join(lines) if changed else ""


def run(context: MigrationContext) -> None:
    path = ENTRY
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        context.log(f"{path}: not on this computer; nothing to change")
        return
    except (OSError, UnicodeDecodeError) as exc:
        context.log(f"warning: {path} could not be read ({exc}); left alone")
        return
    new = fixed(text)
    if not new:
        context.log(f"{path}: no old condition; left as it is")
        return
    context.write_file_if_changed(path, new)
