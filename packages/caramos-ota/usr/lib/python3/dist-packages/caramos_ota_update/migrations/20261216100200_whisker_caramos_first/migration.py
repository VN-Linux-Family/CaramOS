"""CaramOS Xfce: the "CaramOS" folder comes first in the Start menu (Whisker), as in CaramOS Looks' menus.

Whisker 2.8 sorts its groups by name, so "CaramOS" came after Accessories (Bổ trợ). With /sort-categories off, it keeps
the order of the menu's <Layout> instead. caramos-ota's /etc/xdg/caramos-xfce/menus/applications-merged/
caramos-order.menu gives that order for CaramOS's Xfce session only (its XDG_CONFIG_DIRS starts with
/etc/xdg/caramos-xfce): "CaramOS" first, Settings last, Xfce's own top entries where xfce-applications.menu puts them,
the same <Layout> as CaramOS Looks' launcher (customize/xfce.py MENU_ORDER_XML). The ISO's Whisker settings,
/etc/xdg/caramos-xfce/xfce4/panel/whiskermenu-1.rc, have sort-categories=false since 1.6.0; this migration adds that
line to the file of computers installed before. Whisker reads the file as its defaults when the panel starts, so an
account that turned sorting by name on or off itself keeps its choice (xfconf). The menu changes at the next login.
A file with its own sort-categories line, a link, or no file at all is left as it is.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Xfce: the CaramOS folder first in the Start menu"

TARGET = Path("/etc/xdg/caramos-xfce/xfce4/panel/whiskermenu-1.rc")
MARK = "# CaramOS: the groups in the menu's own order"
TEXT = (
    f"{MARK} (caramos-order.menu: the CaramOS folder first), not by name\n"
    "# (migration 20261216100200_whisker_caramos_first).\n"
    "sort-categories=false\n"
)


def run(context: MigrationContext, target: Path = TARGET) -> None:
    folder = target.parent
    if not target.is_file() or target.is_symlink() or folder.is_symlink():
        context.log(f"no {target} of CaramOS's own: not the Xfce edition, or someone else's file; nothing to do")
        return
    current = target.read_text(encoding="utf-8", errors="replace")
    if any(line.strip().startswith("sort-categories") for line in current.splitlines()):
        context.log(f"{target} already says how to sort the groups")
        return
    context.log(f"put the CaramOS folder first in {target}")
    if context.dry_run:
        return
    fd, staging = tempfile.mkstemp(prefix=".whiskermenu-1.rc.", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(current + ("" if current.endswith("\n") or not current else "\n") + TEXT)
            os.fchmod(handle.fileno(), 0o644)
        os.replace(staging, target)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise
