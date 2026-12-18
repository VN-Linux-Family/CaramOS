"""The App Center's own icon on its Desktop launcher.

20261009120000_add_app_center_launcher copied the App Center's launcher to the Desktop and to /etc/skel/Desktop once,
and leaves a launcher that is there alone. Launchers copied while the App Center's icon was CaramOS's logo kept
Icon=caramos-logo: the Desktop showed the old star, the menu and the taskbar the App Center's icon (a test computer
installed from 1.5.4, /etc/skel of a 1.5.4.11 computer, 18/12). Their Icon line becomes the one of the system's launcher; nothing
else in them changes, so a name the person gave stays. Only regular files that start the App Center and still have
that old icon; a link is not followed, a folder that is a link, outside the home or someone else's is skipped.
"""

from __future__ import annotations

import importlib
import os
import tempfile
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Give old Desktop launchers of the App Center its own icon"

_LAUNCHER = importlib.import_module(
    "caramos_ota_update.migrations.20261009120000_add_app_center_launcher.migration")
LAUNCHER_NAME = _LAUNCHER.LAUNCHER_NAME
SYSTEM_LAUNCHER = _LAUNCHER.SYSTEM_LAUNCHER
SKEL_DESKTOP = _LAUNCHER.SKEL_DESKTOP
OLD_ICON = "Icon=caramos-logo"
EXEC = "Exec=/usr/bin/caramos-app-center"


def _desktop_users():
    return _LAUNCHER._desktop_users()


def _icon_line(text: str) -> str | None:
    return next((line for line in text.splitlines() if line.startswith("Icon=")), None)


def _refresh(context: MigrationContext, target: Path, icon: str, owner: tuple[int, int] | None) -> bool:
    if target.is_symlink() or not target.is_file():
        return False
    text = target.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    if OLD_ICON not in lines or not any(line.startswith(EXEC) for line in lines):
        return False
    context.log(f"App Center icon on {target}")
    if context.dry_run:
        return True
    new = "\n".join(icon if line == OLD_ICON else line for line in lines) + ("\n" if text.endswith("\n") else "")
    # As 20261009120000: a new file in the same folder renamed over the name, never a write through a link.
    fd, staging = tempfile.mkstemp(prefix=f".{LAUNCHER_NAME}.", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(new)
            os.fchmod(handle.fileno(), 0o755)
            if owner is not None:
                os.fchown(handle.fileno(), *owner)
        os.replace(staging, target)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise
    return True


def run(context: MigrationContext) -> None:
    if not SYSTEM_LAUNCHER.is_file():
        context.log(f"{SYSTEM_LAUNCHER} is missing; nothing to do")
        return
    icon = _icon_line(SYSTEM_LAUNCHER.read_text(encoding="utf-8"))
    if not icon or icon == OLD_ICON:
        context.log("the system's launcher has no other icon; nothing to do")
        return
    if SKEL_DESKTOP.is_dir() and not SKEL_DESKTOP.is_symlink():
        _refresh(context, SKEL_DESKTOP / LAUNCHER_NAME, icon, None)
    for info in _desktop_users():
        home = Path(info.pw_dir)
        directory = _LAUNCHER.desktop_dir(home)
        if not _LAUNCHER._safe_user_dir(directory, home, info.pw_uid):
            continue
        target = directory / LAUNCHER_NAME
        if target.is_file() and not target.is_symlink() and target.stat().st_uid != info.pw_uid:
            context.log(f"skip {target}: not {info.pw_name}'s")
            continue
        _refresh(context, target, icon, (info.pw_uid, info.pw_gid))
