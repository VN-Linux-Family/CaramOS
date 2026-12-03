"""CaramOS Xfce: when the panel finds no panels in its settings, it takes CaramOS's layout, not Xfce's bar and dock.

A school lab (3/12) found two computers showing Xfce's own layout, a bar at the top and a small dock at the bottom
with three blank launchers, which the teacher called "the Debian look". Nobody chose it: when xfce4-panel 4.18 finds
no /panels in its settings at start, its helper (/usr/lib/x86_64-linux-gnu/xfce4/panel/migrate) loads the first
xfce4/panel/default.xml of XDG_CONFIG_DIRS without asking, and the result stays in the account's own settings.
CaramOS had no default.xml, so Xfce's own came (/etc/xdg/xfce4/panel/default.xml). Reproduced in a 1.5.2 VM with an
xfconfd that did not see /etc/xdg/caramos-xfce (why the lab's did not is still open).

/etc/xdg/caramos-xfce/xfce4/panel/default.xml becomes a link to CaramOS's panel defaults
(../xfconf/xfce-perchannel-xml/xfce4-panel.xml: the same format), so that fallback is CaramOS's layout and follows
the changes later migrations make to the defaults. The ISO has the same link (config/includes.chroot.xfce).
Settings > "Restore CaramOS Look" (caramos-restore-look, from caramos-ota) brings the layout back to an account that
has Xfce's already.
"""

from __future__ import annotations

import os
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Xfce: a panel without settings takes CaramOS's layout"

PANEL_DEFAULTS = Path("/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml")
DEFAULT_CONFIG = Path("/etc/xdg/caramos-xfce/xfce4/panel/default.xml")
LINK_TARGET = "../xfconf/xfce-perchannel-xml/xfce4-panel.xml"


def link_default_config(context: MigrationContext, path: Path | None = None, defaults: Path | None = None) -> None:
    path = DEFAULT_CONFIG if path is None else path
    defaults = PANEL_DEFAULTS if defaults is None else defaults
    if path.is_symlink() and os.readlink(path) == LINK_TARGET:
        context.log(f"{path} is CaramOS's panel layout already")
        return
    if path.exists() or path.is_symlink():
        context.log(f"{path} is someone else's; left alone")
        return
    if not defaults.is_file():
        context.log(f"{defaults} is missing (not CaramOS Xfce); no default config")
        return
    context.log(f"link {path} to CaramOS's panel layout ({LINK_TARGET})")
    if context.dry_run:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(LINK_TARGET)


def run(context: MigrationContext) -> None:
    link_default_config(context)
