"""CaramOS Xfce: the Start menu, the dock and the tray run inside the panel, not in a helper process each.

Xfce's panel 4.18 runs a plugin whose .desktop file says X-XFCE-Internal=false in a separate process,
wrapper-2.0, which loads GTK and the plugin again, so that a crashing plugin does not take the panel with it.
On the 2 GB test VM (caramxfce1.5.4b, 1.5.4.9, 3 minutes after an automatic login) the four wrappers of
CaramOS's panel (Whisker menu, Docklike, the notification area, the Control Center) took 38 MiB together. With the
plugins inside the panel, the panel grew by 6 MiB and the computer used 581 to 594 MiB instead of 606 to 619
(MemTotal minus MemAvailable, three restarts each; one at 664 that caught a job running after boot left out). Opening the menu, the dock, the tray and the Control Center worked the same; the panel restarted
by itself, with every plugin, after `xfce4-panel -r` and after it was killed with SIGSEGV (xfce4-session restarts
it), and a tray icon that appeared later still went into the tray.

The panel reads its plugins only from /usr/share/xfce4/panel/plugins (PANEL_DATADIR, not $XDG_DATA_DIRS), so a
copy elsewhere is not seen. The .desktop files of whiskermenu, docklike and systray are moved aside with a local
dpkg diversion (to *.desktop.distrib, which the panel skips: it reads only *.desktop), which package updates keep,
and a copy that says X-XFCE-Internal=true takes their place. The Control Center's own file says true in
xfce4-caramos-plugin itself. A diversion someone else made is left alone, and so is a file that does not look like
Xfce's.

It takes effect when the panel starts again: at the next login.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Xfce: the Start menu, the dock and the tray run inside the panel (about 25 MB less memory)"

PLUGIN_DIR = Path("/usr/share/xfce4/panel/plugins")
PLUGINS = ("whiskermenu", "docklike", "systray")
DIVERTED_SUFFIX = ".distrib"
COMMENT = ("# CaramOS Xfce (caramos-ota): runs inside the panel instead of a wrapper-2.0 process of its own (about\n"
           "# 10 MiB each). Xfce's file is {original}, a local dpkg diversion.\n")
_INTERNAL = re.compile(r"^X-XFCE-Internal=.*$", re.MULTILINE | re.IGNORECASE)

lighten = importlib.import_module("caramos_ota_update.migrations.20261010120100_lighten_desktop_session.migration")


def in_panel(original: str, diverted: Path) -> str:
    """The plugin's .desktop file running inside the panel; "" when it does not look like an Xfce panel plugin."""

    if "[Xfce Panel]" not in original or "X-XFCE-Module=" not in original:
        return ""
    body, count = _INTERNAL.subn("X-XFCE-Internal=true", original)
    if count == 0:
        body = body.rstrip("\n") + "\nX-XFCE-Internal=true\n"
    return COMMENT.format(original=diverted) + body


def plugin_in_panel(context: MigrationContext, name: str, plugin_dir: Path = PLUGIN_DIR) -> None:
    path = plugin_dir / f"{name}.desktop"
    diverted = path.with_name(path.name + DIVERTED_SUFFIX)
    listed = context.run_command(["dpkg-divert", "--list", str(path)], allow_fail=True)
    diversion = listed.stdout.strip() if listed is not None and listed.returncode == 0 else ""
    if diversion and not (diversion.startswith("local diversion") and diversion.endswith(f" to {diverted}")):
        context.log(f"{name}: left alone: {diversion}")
        return
    source = diverted if diversion else path
    try:
        original = source.read_text(encoding="utf-8")
    except FileNotFoundError:
        context.log(f"{name}: not installed")
        return
    except (OSError, UnicodeDecodeError) as exc:
        context.log(f"warning: {name}: {source} could not be read ({exc}); left alone")
        return
    new = in_panel(original, diverted)
    if not new:
        context.log(f"{name}: {source} is not as expected; left alone")
        return
    if not diversion:
        if context.dry_run:
            context.log(f"would divert {path} to {diverted}")
        else:
            context.run_command(["dpkg-divert", "--local", "--rename", "--divert", str(diverted), "--add", str(path)])
    lighten._write(context, path, new)
    context.log(f"{name}: inside the panel from the next login")


def run(context: MigrationContext, plugin_dir: Path = PLUGIN_DIR) -> None:
    for name in PLUGINS:
        plugin_in_panel(context, name, plugin_dir)
