"""The "CaramOS" folder comes first in the Start Menu (Cinnamenu), as in CaramOS Looks' own menus.

The looks of CaramOS Looks put the "CaramOS" group first (its launcher, Launchpad and Windows 11 Start:
look/menugroups.js). CaramOS's own look keeps the system's Cinnamenu, which sorts its groups by name, Preferences
and Administration last (_initAppCategories): "CaramOS" came third in Vietnamese, after Âm thanh và video and Bổ trợ.
Two changes in each Cinnamenu version folder that has both places (5.8; 4.0 is for older Cinnamons and keeps every
order a person saved, so it is left as it is):
- applet.js: the sort gets one more rule before the name, the group whose menu id is "CaramOS" (caramos.menu) first;
- categoriesview.js: Cinnamenu saves the order of the groups in each account's settings at the first open, and keeps
  a saved order that is not the default one as the person's own. A saved order that differs from the new default
  only in where the groups of MOVED are counts as the default, so accounts from before get the new order too
  (Cinnamenu saves it again); an order a person changed in other ways stays theirs. With only "CaramOS" left out, a
  computer updated from 1.5.4 kept it third (22/12/2026).

Cinnamenu is no package's: the ISO puts in the version folders of cinnamon-spices (hook 0170), and the ISO build runs
this migration as well (scripts/ota_bootstrap.sh checks that the downloaded Cinnamenu takes it). A folder without the
two places, or with the change already, is left as it is. CaramOS Looks' patched copies of Cinnamenu are made from
this folder, so they get it too. Cinnamenu is reloaded in the sessions of logged-in users, as 20261105120200 does.
"""

from __future__ import annotations

import importlib
from pathlib import Path

from caramos_ota_update.context import MigrationContext

composing = importlib.import_module("caramos_ota_update.migrations.20261105120100_search_menu_while_composing.migration")

DESCRIPTION = "The CaramOS folder comes first in the Start Menu"

SYSTEMD_RUNTIME = Path("/run/systemd/system")
CINNAMENU = Path("/usr/share/cinnamon/applets/Cinnamenu@json")
MARKER = "// CaramOS: its own folder first"
MENU_ID = "CaramOS"
# The groups are sorted by name, so these are in another place in every order saved before CaramOS renamed them:
# Accessories (Bổ trợ, now Phụ kiện) and Preferences (Tùy thích, now Cài đặt), which passed Administration.
MOVED = (MENU_ID, "Accessories", "Preferences", "Administration")
SORT = "            const prefIdA = prefCats.indexOf(a.dirId.toUpperCase());\n"
RULE = f"""            {MARKER} (caramos.menu), as in CaramOS Looks' menus.
            const caramosA = a.dirId === '{MENU_ID}', caramosB = b.dirId === '{MENU_ID}';
            if (caramosA !== caramosB) return caramosA ? -1 : 1;
"""
SAME_ORDER = "        if (this._inSameOrder(this.applet.settings.categories, newButtons.map(button => button.id))) {\n"
SAME_ORDER_NEW = f"""        {MARKER}: a saved order that differs from the default only in where that folder and the
        // groups CaramOS renamed are is still the default one, so accounts from before get it first too; an order
        // changed in other ways stays.
        const caramosMoved = {list(MOVED)!r};
        const caramosOrder = ids => ids.filter(id => !caramosMoved.includes(id));
        if (this._inSameOrder(caramosOrder(this.applet.settings.categories),
                              caramosOrder(newButtons.map(button => button.id)))) {{
"""


def patched(applet: str, categories: str) -> tuple[str, str] | None:
    """(applet.js, categoriesview.js) with the CaramOS folder first; None when either is not the known form."""

    if applet.count(SORT) != 1 or "const prefCats = ['ADMINISTRATION', 'PREFERENCES'];\n" not in applet:
        return None
    if categories.count(SAME_ORDER) != 1:
        return None
    return applet.replace(SORT, RULE + SORT), categories.replace(SAME_ORDER, SAME_ORDER_NEW)


def patch_folder(context: MigrationContext, folder: Path) -> bool:
    paths = (folder / "applet.js", folder / "categoriesview.js")
    if not all(path.is_file() and not path.is_symlink() for path in paths):
        return False
    applet, categories = (path.read_text(encoding="utf-8") for path in paths)
    if MARKER in applet or MARKER in categories:
        context.log(f"the CaramOS folder already comes first in {folder}")
        return False
    result = patched(applet, categories)
    if result is None:
        context.log(f"{folder} sorts its groups another way; leave it as it is")
        return False
    context.log(f"put the CaramOS folder first in {folder}")
    if not context.dry_run:
        composing._write(paths[1], result[1])
        composing._write(paths[0], result[0])
    return True


def run(context: MigrationContext) -> None:
    if not CINNAMENU.is_dir():
        context.log(f"{CINNAMENU} is not installed")
        return
    changed = False
    for folder in sorted(path for path in CINNAMENU.iterdir() if path.is_dir() and not path.is_symlink()):
        changed = patch_folder(context, folder) or changed
    if changed and not context.dry_run and SYSTEMD_RUNTIME.is_dir():
        composing._reload_in_sessions(context)
