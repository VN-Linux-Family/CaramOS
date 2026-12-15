"""The apps' island of the Cinnamon taskbar keeps the room it needs when many apps are open (ticket H-1269: "khi mở
nhiều app thì 3 đảo bên dưới mất cân đối rõ").

CaramOS puts the window list in the middle zone of the panel (migration 20260803120000), and the theme paints the
apps' island on it. Cinnamon keeps whatever sits in the middle zone exactly in the middle of the screen: once the
apps no longer fit between the two side islands at equal distance (on a 1280 px screen with a long date in the clock,
from about seven open apps on), Cinnamon squeezes the middle instead of moving it. The window list's buttons accept
any width, so they overlapped each other, and the island stuck to the right island while a wide empty stretch stayed
on the left (js/ui/panel.js, Panel._calcBoxSizes).

Cinnamon's panel layout gets a marked block: when the middle no longer fits in the middle with a gap of 8 px to each
side island, it keeps its full width and moves towards the smaller side island, 8 px away from the larger one, as the
centred taskbar of Windows 11 does. Only when even that has no room left does it narrow, down to the room between
the two side islands. The panel's other cases (vertical panels, an empty middle zone, the Control Center's Taskbar:
Left) stay as Cinnamon does them.

The block goes before a line of the file that is checked first; a file whose lines changed is left as it is. A
Cinnamon update puts the original file back: caramos_ota_update.cinnamon_patches makes the change again after each
one (debian/triggers). Cinnamon reads the file when it starts, so the change shows from the next login.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Keep the apps' island of the taskbar whole when many apps are open"

PANEL_JS = Path("/usr/share/cinnamon/js/ui/panel.js")
START = "// CARAMOS_TASKBAR_ROOM_START"
END = "// CARAMOS_TASKBAR_ROOM_END"
ANCHOR = "            if (totalCenteredNaturalWidth < allocWidth) {\n"
BLOCK = f"""            {START} (ticket H-1269): Cinnamon squeezed the middle to keep it exactly centred, and
            // the window list's buttons then overlapped while the panel had room. The middle keeps its width and
            // moves towards the smaller side, a gap away from the larger one; it narrows only when there is no room.
            let caramosGap = Math.round(8 * global.ui_scale);
            let caramosRoom = allocWidth - leftNaturalWidth - rightNaturalWidth - 2 * caramosGap;
            if (!vertical && centerNaturalWidth + 2 * (sideNaturalWidth + caramosGap) > allocWidth &&
                centerMinWidth < caramosRoom) {{
                let caramosMiddle = Math.min(centerNaturalWidth, caramosRoom);
                if (leftNaturalWidth > rightNaturalWidth) {{
                    leftWidth = leftNaturalWidth + caramosGap;
                    rightWidth = allocWidth - leftWidth - caramosMiddle;
                }} else {{
                    rightWidth = rightNaturalWidth + caramosGap;
                    leftWidth = allocWidth - rightWidth - caramosMiddle;
                }}
            }} else
            {END}
"""


def patched(source: str) -> str:
    """panel.js with the block; the same text when it is there already, "" when the line it goes before is not there
    exactly once."""

    if source.count(START) == 1 and source.count(END) == 1:
        return source
    if START in source or END in source or source.count(ANCHOR) != 1:
        return ""
    return source.replace(ANCHOR, BLOCK + ANCHOR, 1)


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


def restore(context: MigrationContext, path: Path = PANEL_JS) -> None:
    """Puts the block into Cinnamon's panel layout, when the file is the one it knows."""

    if path.is_symlink() or not path.is_file():
        context.log(f"no Cinnamon panel at {path}; nothing to change")
        return
    source = path.read_text(encoding="utf-8")
    new = patched(source)
    if not new:
        context.log(f"warning: {path} is not as expected; the taskbar stays as it is")
        return
    if new == source:
        context.log("the apps' island of the taskbar keeps its room already")
        return
    context.log(f"keep the apps' island of the taskbar whole: {path}")
    if not context.dry_run:
        _write(path, new)


def run(context: MigrationContext) -> None:
    restore(context)
