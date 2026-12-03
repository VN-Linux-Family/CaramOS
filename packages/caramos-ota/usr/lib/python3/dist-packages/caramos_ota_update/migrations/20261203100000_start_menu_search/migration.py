"""The Start Menu finds what people type, at once: CaramOS's own search in Cinnamenu.

Cinnamenu searched in a way that gave wrong results and slowed typing (owner, 2/12; measured in a 1.5.2 VM):
- đ was not taken for d, so "cai dat" put Bàn phím first and Cài đặt Hệ thống after it;
- any run of the typed letters in any order matched ("nhac" found Lịch and Thiết bị cuối, "word" found Mạng);
- two words were averaged, one of them enough ("cai dat" also showed the emoji "calendar", "couple with heart");
- at each key it went through about 1900 emoji with a new regular expression for each (15 to 55 ms a key in the
  VM, several times more on a school's old computer), and started a search of the home folder from the first two
  letters;
- an app that is not installed ("zalo", "chrome") or a Windows program ("word") found nothing.

caramosSearch.js, next to Cinnamenu's own files, is the new search (it says how it matches and ranks: words from
their start, Vietnamese without its marks, the name first, then the English name, keywords, the command and the
description; apps opened lately first among equals). This copies it into each version folder of Cinnamenu and
changes Cinnamenu's code in a few places to use it:
- applet.js: apps come from caramosSearch.searchApps; below them, "Cài thêm từ App Center" lists up to three apps the
  App Center offers that match and are not installed, or that stand in for the Windows program typed (the
  community's alternatives the App Center uses for Windows installers); emoji show only after "e " (Cinnamenu's
  prefix); the home folder is searched from the third letter, once typing pauses (300 ms);
- utils.js: searchStr (files, places, bookmarks, emoji) matches the same way, and đ folds to d.

The 1.3.x ISOs have the Cinnamenu of 2025-11-30, the later ones that of 2026-10-30 (version 5.7); both have the lines
this changes. A folder without them (another Cinnamenu) is left as it is. Cinnamenu is reloaded in logged-in users'
sessions the way 20261105120100_search_menu_while_composing does it (not during an automatic update).
"""

from __future__ import annotations

import importlib
import re
import shutil
from pathlib import Path
from typing import NamedTuple

from caramos_ota_update.context import MigrationContext

composing = importlib.import_module("caramos_ota_update.migrations.20261105120100_search_menu_while_composing.migration")

DESCRIPTION = "The Start Menu search ranks apps by their names, folds đ, and suggests apps from the App Center"

SYSTEMD_RUNTIME = Path("/run/systemd/system")
CINNAMENU = Path("/usr/share/cinnamon/applets/Cinnamenu@json")
MODULE = Path(__file__).resolve().with_name("caramosSearch.js")
MODULE_NAME = "caramosSearch.js"
MARKER = "// CaramOS: the Start Menu search (caramosSearch.js"


# NamedTuple, not @dataclass: the runner loads migrations without registering them in sys.modules.
class Change(NamedTuple):
    """old (a regular expression when pattern) becomes new, once; a required one missing leaves the folder alone."""

    old: str
    new: str
    required: bool = True
    pattern: bool = False


APPLET_CHANGES = (
    Change("const {_, graphemeBaseChars, searchStr} = require('./utils');\n",
           "const {_, graphemeBaseChars, searchStr} = require('./utils');\n"
           f"{MARKER}, from caramos-ota): CaramOS's ranking and the App Center's apps.\n"
           "const caramosSearch = require('./caramosSearch');\n"),
    Change("        let applicationResults = [];\n",
           "        let applicationResults = [];\n"
           "        let caramosAppCenter = {title: '', results: []};\n"),
    Change("            applicationResults = this.apps.searchApplications(pattern);\n",
           "            applicationResults = caramosSearch.searchApps(this, pattern_raw);\n"
           "            caramosAppCenter = caramosSearch.appCenterResults(this, pattern_raw, applicationResults);\n"),
    Change("                this.display.appsView.populate_add(applicationResults, _('Applications'));\n"
           "            }\n",
           "                this.display.appsView.populate_add(applicationResults, _('Applications'));\n"
           "            }\n"
           "            if (caramosAppCenter.results.length > 0) {\n"
           "                this.display.appsView.populate_add(caramosAppCenter.results, caramosAppCenter.title);\n"
           "            }\n"),
    # Only the newer Cinnamenu skips drawing results that did not change; they now include the App Center's.
    Change("            applicationResults.forEach(result => resultsStr += result.name);\n",
           "            applicationResults.forEach(result => resultsStr += result.name);\n"
           "            caramosAppCenter.results.forEach(result => resultsStr += result.name);\n", required=False),
    Change("        if (pattern.length > 2 && this.settings.enableEmojiSearch && !PREFIX_USED ||\n",
           "        // CaramOS: emoji only after \"e \"; at every key they filled the results and cost the most time.\n"
           "        if (false && this.settings.enableEmojiSearch ||\n"),
    Change(r"emojiResults\.sort\(\(a, b\) =>\s*a\.score < b\.score\);",
           "emojiResults.sort((a, b) => b.score - a.score);", required=False, pattern=True),
    Change("        Meta.later_add(Meta.LaterType.IDLE, () => {\n"
           "            if (!(pattern.length > 1 && this.settings.searchHomeFolder && !PREFIX_USED ||\n",
           "        // CaramOS: from the third letter, once typing pauses, so the keys do not wait for the disk.\n"
           "        GLib.timeout_add(GLib.PRIORITY_DEFAULT, 300, () => {\n"
           "            if (!(pattern.length > 2 && this.settings.searchHomeFolder && !PREFIX_USED ||\n"),
)

UTILS_CHANGES = (
    Change("const searchStr = (q, str, noFuzzySearch = false, noSubStringSearch = false) => {\n",
           "// CaramOS: searchStr matches the way the Start Menu's apps do (caramosSearch.js, from caramos-ota).\n"
           "let caramosSearchModule = null;\n"
           "const searchStr = (q, str, noFuzzySearch = false, noSubStringSearch = false) =>\n"
           "    (caramosSearchModule = caramosSearchModule || require('./caramosSearch'))\n"
           "        .textScore(q, str, noFuzzySearch, noSubStringSearch);\n"
           "\n"
           "const cinnamenuSearchStr = (q, str, noFuzzySearch = false, noSubStringSearch = false) => {\n"),
    Change("s.normalize('NFKD').replace(/[\\u0300-\\u036F\\u1AB0-\\u1AFF\\u1DC0-\\u1DFF]/g, \"\");\n",
           "s.normalize('NFKD').replace(/[\\u0300-\\u036F\\u1AB0-\\u1AFF\\u1DC0-\\u1DFF]/g, \"\")\n"
           "                .replace(/đ/g, 'd').replace(/Đ/g, 'D'); // CaramOS: đ is d without its stroke\n"),
)


def apply_changes(text: str, changes: tuple[Change, ...]) -> str | None:
    for change in changes:
        if change.pattern:
            matches = list(re.finditer(change.old, text))
            if len(matches) != 1:
                if change.required:
                    return None
                continue
            text = text[:matches[0].start()] + change.new + text[matches[0].end():]
            continue
        count = text.count(change.old)
        if count != 1:
            if change.required:
                return None
            continue
        text = text.replace(change.old, change.new, 1)
    return text


def patched(applet: str, utils: str) -> tuple[str, str] | None:
    """Both files with the changes; None when either does not have the lines they go into."""

    new_applet = apply_changes(applet, APPLET_CHANGES)
    new_utils = apply_changes(utils, UTILS_CHANGES)
    if new_applet is None or new_utils is None or "const GLib = imports.gi.GLib;" not in applet:
        return None
    return new_applet, new_utils


def patch_folder(context: MigrationContext, folder: Path) -> bool:
    applet_path, utils_path = folder / "applet.js", folder / "utils.js"
    if not (applet_path.is_file() and utils_path.is_file()) or applet_path.is_symlink() or utils_path.is_symlink():
        return False
    applet = applet_path.read_text(encoding="utf-8")
    utils = utils_path.read_text(encoding="utf-8")
    if MARKER in applet:
        context.log(f"{folder} already searches the CaramOS way; refresh {MODULE_NAME}")
        if not context.dry_run:
            _copy_module(folder)
        return False
    result = patched(applet, utils)
    if result is None:
        context.log(f"{folder} is another Cinnamenu version; leave it as it is")
        return False
    context.log(f"make the Start Menu of {folder} search the CaramOS way")
    if not context.dry_run:
        # The module first, then utils.js, which needs it, then applet.js.
        _copy_module(folder)
        composing._write(utils_path, result[1])
        composing._write(applet_path, result[0])
    return True


def _copy_module(folder: Path) -> None:
    target = folder / MODULE_NAME
    staging = folder / f".{MODULE_NAME}.new"
    shutil.copyfile(MODULE, staging)
    staging.chmod(0o644)
    staging.replace(target)


def run(context: MigrationContext) -> None:
    if not CINNAMENU.is_dir():
        context.log(f"{CINNAMENU} is not installed")
        return
    changed = False
    for folder in sorted(path for path in CINNAMENU.iterdir() if path.is_dir() and not path.is_symlink()):
        changed = patch_folder(context, folder) or changed
    if changed and not context.dry_run and SYSTEMD_RUNTIME.is_dir():
        composing._reload_in_sessions(context)
