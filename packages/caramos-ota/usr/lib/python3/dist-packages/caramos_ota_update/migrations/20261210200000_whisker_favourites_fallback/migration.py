"""CaramOS Xfce: the Start menu (Whisker) keeps CaramOS's favourites when it starts without CaramOS's defaults.

CaramOS's menu settings are /etc/xdg/caramos-xfce/xfce4/panel/whiskermenu-1.rc, found through XDG_CONFIG_DIRS, which
CaramOS's Xfce session starts with /etc/xdg/caramos-xfce. A panel started without it (from ssh or a service, or a lab
computer whose session lost it, see migration 20261203110000) finds no such file. Whisker 2.8.3 then takes its own
favourites (xfce4-web-browser.desktop and the like), which CaramOS hides; it drops every favourite it cannot show and
saves what is left, an empty list, as the account's /plugins/plugin-N/favorites. That empty list overrides CaramOS's
for good, also once the session is right again.

Whisker looks for its plugin's rc (xfce4/panel/whiskermenu-1.rc) in each folder of XDG_CONFIG_DIRS and takes the
first, and /etc/xdg is always among them. CaramOS's favourites in /etc/xdg/xfce4/panel/whiskermenu-1.rc (the same list
as CaramOS's file) are then what a panel without /etc/xdg/caramos-xfce shows, so nothing is dropped; with it, CaramOS's
file comes first and this one is not read. Whisker is plugin 1 in CaramOS's panels and in every layout of CaramOS Looks,
which keeps CaramOS's plugin numbers; Xfce's own default panel has no Whisker. No package owns the file (Whisker's
xfce4/whiskermenu/defaults.rc is a conffile of xfce4-whiskermenu-plugin, so it is left alone). Only the favourites:
they are what Whisker saves; the rest of a menu started that way is Whisker's own until the panel starts right again.
A file someone else wrote stays as it is. An account whose favourites were emptied already gets them back with
`xfconf-query -c xfce4-panel -p /plugins/plugin-1/favorites -r`.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Xfce: CaramOS's Start menu favourites also without CaramOS's defaults"

TARGET = Path("/etc/xdg/xfce4/panel/whiskermenu-1.rc")
MARK = "# CaramOS: the Start menu's favourites"
# The favourites of CaramOS's whiskermenu-1.rc (config/includes.chroot.xfce/etc/xdg/caramos-xfce/xfce4/panel); the
# ISO ships this same file (config/includes.chroot.xfce/etc/xdg/xfce4/panel/whiskermenu-1.rc).
FAVORITES = ("firefox.desktop", "nemo.desktop", "caramos-app-center.desktop", "caramos-lab.desktop",
             "caramos-update-center.desktop", "caramos-driver-check.desktop", "xfce4-terminal.desktop",
             "xfce-settings-manager.desktop")
TEXT = (
    f"{MARK}, also for a panel started without /etc/xdg/caramos-xfce\n"
    "# (migration 20261210200000_whisker_favourites_fallback). Whisker drops the favourites it cannot show and saves\n"
    "# what is left; Xfce's own are hidden on CaramOS, so without this list the menu's favourites became empty.\n"
    f"favorites={','.join(FAVORITES)}\n"
)


def run(context: MigrationContext, target: Path = TARGET) -> None:
    folder = target.parent
    if not folder.is_dir():
        context.log(f"no {folder}: the Xfce panel is not installed")
        return
    if target.is_symlink() or folder.is_symlink():
        context.log(f"keep {target}: a link")
        return
    if target.exists():
        current = target.read_text(encoding="utf-8", errors="replace")
        if current == TEXT:
            context.log(f"{target} is already there")
            return
        if not current.startswith(MARK):
            context.log(f"keep {target}: written by someone else")
            return
    context.log(f"write {target}")
    if context.dry_run:
        return
    fd, staging = tempfile.mkstemp(prefix=".whiskermenu-1.rc.", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(TEXT)
            os.fchmod(handle.fileno(), 0o644)
        os.replace(staging, target)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise
