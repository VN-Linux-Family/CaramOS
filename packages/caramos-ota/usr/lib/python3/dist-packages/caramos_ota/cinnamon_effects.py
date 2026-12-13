"""Cinnamon's animations on computers without a graphics card driver.

Without a graphics card whose driver does OpenGL, the CPU draws every frame of the desktop itself (llvmpipe). Cinnamon
then means to turn its animations off ("software rendering mode"), but Muffin 6.6 in Linux Mint 22 takes Mesa's llvmpipe
for a graphics card (its vendor check knows "Mesa Project", today's Mesa says "Mesa"; fixed upstream in Muffin 6.8.2).
So the animations stay on, and every frame of each one costs CPU on exactly the computers that have the least of it.
Measured on 2-CPU VMs with llvmpipe: 8 minimize-and-restore rounds took Cinnamon 7.2 s of CPU with the animations and
5.6 s without (3 interleaved pairs, 13/12/2026); 10 rounds on a 4-CPU VM, 9.5 s against 5.8 s (7/12/2026).

So, before Cinnamon starts (/etc/X11/Xsession.d/96caramos-cinnamon-effects), on a computer with no Intel, AMD or NVIDIA
driver (the rule of gtk_renderer.py): the animations off, as Cinnamon would have done, with the startup animation,
which ignores that switch. Once per account: the values it had are kept, and someone who turns the animations on again
in Settings keeps them. When the computer has a graphics card driver again (the disk moved to another computer, a
driver installed), the kept values come back, unless the user changed them in between.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from caramos_ota import gtk_renderer

SCHEMA = "org.cinnamon"
# desktop-effects-workspace is Cinnamon's master switch (Main.animations_enabled): windows, menus, dialogs, workspace
# changes and the scroll fades. The startup animation has a switch of its own.
KEYS = ("desktop-effects-workspace", "startup-animation")
STATE_NAME = "cinnamon-effects-without-gpu.json"


def state_path(environ: Mapping[str, str] | None = None) -> Path:
    environ = os.environ if environ is None else environ
    base = environ.get("XDG_STATE_HOME") or str(Path(environ.get("HOME") or Path.home()) / ".local/state")
    return Path(base) / "caramos" / STATE_NAME


def decide(has_gpu: bool, state: dict | None, current: Mapping[str, bool]) -> tuple[dict[str, bool], str]:
    """What to set and what to do with the state file: ("write", "remove" or "keep").

    state is the kept file: {"before": {key: value}} once the animations were turned off here."""

    if not has_gpu:
        if state is not None:
            return {}, "keep"           # done once: what the user chose since then stays
        return {key: False for key in KEYS if current.get(key)}, "write"
    if state is None:
        return {}, "keep"
    before = state.get("before") or {}
    # Back to the kept values, only for keys still as this left them.
    changes = {key: bool(value) for key, value in before.items()
               if key in KEYS and current.get(key) is False and value}
    return changes, "remove"


def run(has_gpu: bool, path: Path, read: Callable[[str], bool], write: Callable[[str, bool], None]) -> dict[str, bool]:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            state = {}
    except FileNotFoundError:
        state = None
    except (OSError, ValueError):
        state = {}
    current = {key: read(key) for key in KEYS}
    changes, action = decide(has_gpu, state, current)
    for key, value in changes.items():
        write(key, value)
    if action == "write":
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"before": {key: current[key] for key in changes}}) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    elif action == "remove":
        path.unlink(missing_ok=True)
    return changes


def main() -> int:
    has_gpu = bool(gtk_renderer.gpu_drivers() & gtk_renderer.GPU_DRIVERS)
    path = state_path()
    if has_gpu and not path.exists():
        return 0                        # the common case: nothing to read, no GSettings
    from gi.repository import Gio

    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(SCHEMA, True) is None:
        return 0
    settings = Gio.Settings.new(SCHEMA)
    changes = run(has_gpu, path, settings.get_boolean, settings.set_boolean)
    Gio.Settings.sync()
    if changes:
        print(f"caramos-cinnamon-effects: {'graphics driver' if has_gpu else 'no graphics driver'}: {changes}",
              file=sys.stderr)
    return 0
