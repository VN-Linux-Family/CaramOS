"""Make the CaramOS changes to Cinnamon's own files again after a Cinnamon update put the originals back.

CaramOS changes these files of the Mint package cinnamon-common:
- grouped-window-list@cinnamon.org/appGroup.js: 32 px icons in the 40 px dock in the middle of the panel and
  a dot under running apps (migration 20260803120000_apply_three_dock_taskbar);
- systray@cinnamon.org/applet.js: a tray hover as high as the dock (the same migration);
- cinnamon-settings/modules/cs_backgrounds.py: the "CaramOS" wallpaper collection in System Settings >
  Backgrounds (migration 20260804223346_change_default_wallpaper);
- calendar@cinnamon.org/calendar.js and applet.js: lunar dates in the calendar (migration
  20261120100200_lunar_calendar);
- js/misc/inputMethod.js: password boxes are passwords for the input method, so Lotus shows nothing in clear there
  (migration 20261123120000_hidden_password_typing);
- systray@cinnamon.org/applet.js again: the tray icons in a fixed order (migration
  20261124180000_tray_icons_keep_their_place);
- js/ui/panel.js: the apps' island in the middle of the taskbar keeps its room when many apps are open (migration
  20261215100000_taskbar_apps_keep_their_room);
- and, of the Mint package nemo-data, nemo/actions/change-background.nemo_action: the desktop menu's "Thay đổi hình
  nền màn hình chính" with its space (migration 20261210120000_nemo_menu_spaces).
An update of Cinnamon installs the original files again: after 6.6.4 -> 6.6.9 the icons in the middle grew
to 48 px and spilled out of their dock (ticket H-1046). Migration 20261018120000 makes the changes again,
and the dpkg trigger of this package (debian/triggers) runs this module after each later update:

    python3 -IB -m caramos_ota_update.cinnamon_patches

Run that way, a change is made again only when the migration that first made it is in the ledger, so a
computer that never had the CaramOS taskbar keeps Cinnamon as it is. Each change checks the code it edits
and leaves a file it does not recognise alone, so a Cinnamon that changed those lines keeps working as is.
The changes show from the next login.

Since 1.7 the package caramos-settings-cinnamon ships these seven changes as patch files, and hides Mint's originals
with dpkg-divert (design 4.4). Two makers of the same changes must never meet, so none of the seven is made here:
- when that package diverts any of the files above (TARGETS), also for a restore() without a list. This covers a
  handover cut before its done marker. Its diversions of other files do not count;
- on a machine that runs on packages (seed.runs_on_packages). There the package may be gone because the user removed
  it, and Mint's files then stay as Mint made them.
A 1.x machine that has not been handed over gets all its changes after each update, as always.

Where Cinnamon is not installed (an Xfce computer: no CINNAMON_CODE under the root), the postinst and the trigger make
only the change to Nemo's file and say nothing about Cinnamon's: three "warning: ... is not a regular file" and four "no
Cinnamon ..." lines in every update's output read like faults, and nothing is wrong behind them (M3 of the first Xfce
trial of 1.7.0). With Cinnamon installed, a missing or unknown file is still reported.
"""

from __future__ import annotations

import importlib
import os
import sys
import tempfile
from collections.abc import Collection
from pathlib import Path
from types import ModuleType

from caramos_ota.logging_utils import init_log, log_error

from .context import MigrationContext
from .identity import diverted_by
from .ledger import MigrationLedgerError, applied_ids, load_ledger
from .seed import LEDGER_PATH, runs_on_packages

# The package that ships the seven changes as patch files and diverts Mint's originals (design 4.4).
SETTINGS_CINNAMON = "caramos-settings-cinnamon"

TASKBAR_MIGRATION = "20260803120000_apply_three_dock_taskbar"
WALLPAPER_MIGRATION = "20260804223346_change_default_wallpaper"
LUNAR_MIGRATION = "20261120100200_lunar_calendar"
PASSWORD_MIGRATION = "20261123120000_hidden_password_typing"
TRAY_ORDER_MIGRATION = "20261124180000_tray_icons_keep_their_place"
NEMO_SPACES_MIGRATION = "20261210120000_nemo_menu_spaces"
TASKBAR_ROOM_MIGRATION = "20261215100000_taskbar_apps_keep_their_room"
# Cinnamon's JavaScript, which only cinnamon-common ships: dpkg takes the folder away with the package.
CINNAMON_CODE = "usr/share/cinnamon/js"
# Cinnamon's own applet.js already makes tray buttons as high as the panel, in 6.6.4 and 6.6.9 alike (the same file),
# which is all the hover change does. The CENTER lines that change looks for are not Cinnamon's: the ISO hook
# 0170-cinnamon-task17-spices writes them, so only a tray as the ISO installed it has them.
NATIVE_FULL_HEIGHT_TRAY = "            button.set_y_align(Clutter.ActorAlign.FILL);\n"
# Every file the seven changes touch, as dpkg names it. Written out, not read from the migrations: loading those here
# would let one damaged migration stop all seven changes before the OTA log is open. A test compares the two.
TARGETS: tuple[str, ...] = (
    "/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js",
    "/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js",
    "/usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py",
    "/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js",
    "/usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js",
    "/usr/share/cinnamon/js/misc/inputMethod.js",
    "/usr/share/nemo/actions/change-background.nemo_action",
    "/usr/share/cinnamon/js/ui/panel.js",
)


def _migration(name: str) -> ModuleType:
    return importlib.import_module(f"caramos_ota_update.migrations.{name}.migration")


def _write_atomic(path: Path, content: str, mode: int) -> None:
    descriptor, staging_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    staging = Path(staging_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(content)
        staging.chmod(mode)
        os.replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)


def restore_taskbar(context: MigrationContext) -> None:
    taskbar = _migration(TASKBAR_MIGRATION)
    taskbar._install_running_dot(context)
    try:
        tray = taskbar.SYSTRAY_TARGET.read_text(encoding="utf-8")
    except OSError:
        tray = ""
    if taskbar.SYSTRAY_HOVER_MARKER not in tray and NATIVE_FULL_HEIGHT_TRAY in tray:
        context.log(f"Cinnamon already gives tray icons a full-height hover: {taskbar.SYSTRAY_TARGET}")
    else:
        taskbar._install_systray_hover(context)


def restore_wallpaper_collection_name(context: MigrationContext) -> None:
    wallpaper = _migration(WALLPAPER_MIGRATION)
    module = wallpaper.CINNAMON_BACKGROUNDS_MODULE
    if module.is_symlink() or not module.is_file():
        context.log(f"warning: {module} is not a regular file; the collection keeps its name")
        return
    source = module.read_text(encoding="utf-8")
    try:
        patched = wallpaper._patched_cinnamon_source(source)
    except RuntimeError as exc:
        context.log(f"warning: {module}: {exc}; the collection keeps its name")
        return
    if patched == source:
        context.log(f"CaramOS wallpaper collection already named in {module}")
        return
    context.log(f"name the CaramOS wallpaper collection again: {module}")
    if not context.dry_run:
        _write_atomic(module, patched, module.stat().st_mode & 0o777)


def restore(
    context: MigrationContext,
    applied: Collection[str] | None = None,
    root: Path = Path("/"),
) -> None:
    """Make the changes again; with applied, only those of the migrations in it. One that fails does not keep the others
    away: RuntimeError names it once all have been tried.

    Makes none of them when caramos-settings-cinnamon diverts any of TARGETS. `root` is only where dpkg's diversions
    are read: the changes themselves are always made to the files of TARGETS on this machine.
    """

    diverted = next((path for path in TARGETS if diverted_by(root, path) == SETTINGS_CINNAMON), None)
    if diverted is not None:
        context.log(f"{SETTINGS_CINNAMON} makes the CaramOS changes to Cinnamon ({diverted} is diverted)")
        return
    own = {TASKBAR_MIGRATION: restore_taskbar, WALLPAPER_MIGRATION: restore_wallpaper_collection_name}
    failed = []
    for name in (TASKBAR_MIGRATION, WALLPAPER_MIGRATION, LUNAR_MIGRATION, PASSWORD_MIGRATION, TRAY_ORDER_MIGRATION,
                 NEMO_SPACES_MIGRATION, TASKBAR_ROOM_MIGRATION):
        if applied is not None and name not in applied:
            continue
        try:
            (own.get(name) or _migration(name).restore)(context)
        except Exception as exc:   # noqa: BLE001 - the others do not depend on it
            context.log(f"warning: {name}: {exc}")
            failed.append(f"{name}: {exc}")
    if failed:
        raise RuntimeError("; ".join(failed))


def cinnamon_installed(root: Path = Path("/")) -> bool:
    return (root / CINNAMON_CODE).is_dir()


def main(root: Path = Path("/")) -> int:
    """Make the changes of the migrations in the ledger again, unless the packages look after Cinnamon here.

    The ledger, the handover's marker and the diversions are read under `root`; see restore() for the changes.
    """

    if os.geteuid() != 0:
        print("caramos_ota_update.cinnamon_patches must run as root", file=sys.stderr)
        return 2
    init_log()
    try:
        ledger = load_ledger(root / LEDGER_PATH)
    except MigrationLedgerError as exc:
        log_error(f"Cinnamon changes not restored: {exc}")
        return 1
    cinnamon = cinnamon_installed(root)
    if ledger is None:
        if cinnamon:
            print("no CaramOS migration ledger: Cinnamon stays as it is")
        return 0
    if runs_on_packages(ledger, root):
        if cinnamon:
            print("this machine runs on the CaramOS packages: they look after Cinnamon")
        return 0
    applied = applied_ids(ledger)
    if not cinnamon:
        applied = {name for name in applied if name == NEMO_SPACES_MIGRATION}
    try:
        restore(MigrationContext(), applied, root)
    except Exception as exc:  # the package manager must finish the Cinnamon update regardless
        log_error(f"Cinnamon changes not restored: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
