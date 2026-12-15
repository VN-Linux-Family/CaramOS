"""CaramOS: Linux Mint's Software Manager leaves the menu; the App Center is the one place to get apps.

Both editions listed two stores in the menu: the App Center and Mint's Software Manager (mintinstall). Searching
"Software" or "Phần mềm" showed both, and the Software Manager also offers Remove for packages CaramOS needs, such
as fcitx5, which takes the Vietnamese input method with it (ticket H-1273). The App Center locks those packages
(its protected.json) and installs the same apps.

The menu entry is hidden by a copy of /usr/share/applications/mintinstall.desktop in /usr/local/share/applications,
which comes before /usr/share in XDG_DATA_DIRS, with NoDisplay=true, as migrations 20261213170000_hide_mint_update
and 20261215120000_start_menu_keeps_typing do. The mintinstall package stays installed and is not changed: the
`mintinstall` command still opens it, and so do the things that run it directly (Mint's Welcome Screen, double-clicking
a .flatpakref file through mintinstall-fp-handler). The copy is made again on every run, so it follows the package's
file after an update. mintinstall-kde.desktop shows only in KDE and is left alone.

Whisker and the Xfce Settings Manager drop the entry at once. Cinnamon's menu drops it from the next login: it does
not watch /usr/local/share/applications when that folder did not exist as it started (seen on the 1.5.4 test VM).
Safe at any time (unattended "anytime").
"""

from __future__ import annotations

import importlib
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Linux Mint's Software Manager leaves the menu (the App Center installs apps)"

ENTRY = "mintinstall.desktop"
APPLICATIONS = Path("/usr/share/applications")
LOCAL_APPLICATIONS = Path("/usr/local/share/applications")  # before /usr/share in XDG_DATA_DIRS

lighten = importlib.import_module("caramos_ota_update.migrations.20261010120100_lighten_desktop_session.migration")
typing = importlib.import_module("caramos_ota_update.migrations.20261215120000_start_menu_keeps_typing.migration")


def run(context: MigrationContext, applications: Path = APPLICATIONS,
        local_applications: Path = LOCAL_APPLICATIONS) -> None:
    original = applications / ENTRY
    try:
        text = original.read_text(encoding="utf-8")
    except FileNotFoundError:
        context.log(f"no {original}; nothing to hide")
        return
    except (OSError, UnicodeDecodeError) as exc:
        context.log(f"warning: {original} could not be read ({exc}); left in the menu")
        return
    hidden = typing.without_display(text, original)
    if not hidden:
        context.log(f"{original} is not as expected; left in the menu")
        return
    lighten._write(context, local_applications / ENTRY, hidden)
    context.log("Software Manager: out of the menu; the mintinstall command still opens it")
