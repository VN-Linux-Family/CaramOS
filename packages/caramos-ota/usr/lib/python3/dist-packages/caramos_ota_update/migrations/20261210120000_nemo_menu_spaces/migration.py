"""Right-click menus without words run together (Vietnamese).

Mint's Vietnamese for Nemo put the mnemonic's underscore where the space goes, and GTK hides the underscore: the
desktop's right-click menu read "Thay đổi hình nềnmàn hình chính" (Change Desktop Background) and the Trash's
"Làm trốngThùng Rác" (Empty Trash).

- Empty Trash comes from Nemo's catalog: po/nemo/vi_VN.po, which gettext reads before Mint's vi catalog, has it.
- Change Desktop Background is a Nemo action of the Mint package nemo-data, whose Vietnamese name is in the file
  itself (/usr/share/nemo/actions/change-background.nemo_action, Name[vi]). A second action file of the same name in
  another folder adds a second menu item instead of replacing it, so the line is changed in place: only that exact
  line; a file whose line differs is left as it is. A nemo-data update puts the original back:
  caramos_ota_update.cinnamon_patches changes it again after each one (debian/triggers).

Nemo reads its action files again when they change: the menu is right from the next time it opens.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Right-click menus without words run together"

ACTION = Path("/usr/share/nemo/actions/change-background.nemo_action")
GLUED = "Name[vi]=Thay đổi hình nền_màn hình chính\n"
SPACED = "Name[vi]=Thay đổi hình nền _màn hình chính\n"


def patched(source: str) -> str:
    """The action with the space; the same text when it has it already, "" when the line is not Mint's."""
    lines = source.splitlines(keepends=True)
    if SPACED in lines and GLUED not in lines:
        return source
    if lines.count(GLUED) != 1:
        return ""
    return "".join(SPACED if line == GLUED else line for line in lines)


def _write(path: Path, content: str) -> None:
    fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.chmod(staging, path.stat().st_mode & 0o777)
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def restore(context: MigrationContext, path: Path = ACTION) -> None:
    """Puts the space back into the desktop's "Change Desktop Background", when the file is the one it knows."""
    if path.is_symlink() or not path.is_file():
        context.log(f"no Nemo action at {path}; nothing to change")
        return
    source = path.read_text(encoding="utf-8")
    new = patched(source)
    if not new:
        context.log(f"warning: {path} is not as expected; its Vietnamese name stays as it is")
        return
    if new == source:
        context.log(f"the desktop's background item has its space already: {path}")
        return
    context.log(f"put the space back into the desktop's background item: {path}")
    if not context.dry_run:
        _write(path, new)


def run(context: MigrationContext) -> None:
    restore(context)
