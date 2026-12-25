#!/usr/bin/env python3
"""Pictures of every page of the window (tests/window_messages.py), as tests/render_window.py of caramos-convert makes them.

    python3 tests/render_window.py --out DIR [--sizes 1280x800,1920x1080] [--scales 1,2] [--themes light,dark] [--pages offer,armed]

DIR/<size>-<lang>-<theme>-<page>.png, `<size>@2x` at a scale of 2. Each size, scale and theme has an Xvfb and a process of its own.
The pictures show the whole screen. The theme is GTK's own (Adwaita), not Mint's. PYTHONPATH as for the tests (Makefile)."""

from __future__ import annotations

import argparse
import importlib.util
import itertools
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SISTER = HERE.parents[1] / "caramos-convert/tests/render_window.py"
THEMES = {"light": ("Adwaita", "#5f6b65"), "dark": ("Adwaita:dark", "#1e2320")}


def render(out: Path, size: str, theme: str, scale: str, wanted: str) -> None:
    from caramos_upgrade import window  # first: it asks for GTK 3
    from caramos_upgrade.window import Gtk
    from gi.repository import Gdk
    from window_messages import PAGES

    home = Path(tempfile.mkdtemp(prefix="render-home-"))

    def pump(seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            time.sleep(0.01)

    width, height = (int(part) // int(scale) for part in size.split("x"))
    ground = Gtk.Window(type=Gtk.WindowType.POPUP)
    css = Gtk.CssProvider()
    css.load_from_data(f"window {{ background: {THEMES[theme][1]}; }}".encode())
    ground.get_style_context().add_provider(css, 900)
    ground.set_default_size(width, height)
    ground.show()
    for lang, (name, given, press) in itertools.product(("vi", "en"), PAGES):
        if wanted and name not in wanted.split(","):
            continue
        env = {"LANG": "vi_VN.UTF-8" if lang == "vi" else "en_US.UTF-8", "HOME": str(home)}
        one = window.Controller(env=env, send=lambda _answer: None, home=home, run=lambda _argv: None)
        for number, message in enumerate(given):
            one.handle(message)
            if press and number == 0:
                one.press(press)
        pump(0.15)
        area = one.window.get_allocation()
        one.window.move((width - area.width) // 2, max(0, (height - area.height) // 2))
        pump(0.15)
        root = Gdk.get_default_root_window()
        picture = Gdk.pixbuf_get_from_window(root, 0, 0, root.get_width(), root.get_height())
        label = size if scale == "1" else f"{size}@{scale}x"
        picture.savev(str(out / f"{label}-{lang}-{theme}-{name}.png"), "png", [], [])
        bar = one.scroll.get_vadjustment()
        if bar.get_upper() > bar.get_page_size():
            print(f"scrolls: {label} {lang} {name}: {bar.get_upper():.0f} in {bar.get_page_size():.0f}")
        one.window.destroy()
        pump(0.03)
    shutil.rmtree(home, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sizes", default="1280x800,1920x1080")
    parser.add_argument("--scales", default="1")
    parser.add_argument("--themes", default="light,dark")
    parser.add_argument("--pages", default="")
    parser.add_argument("--one", nargs=3, help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.one:
        render(args.out, *args.one, args.pages)
        return 0
    spec = importlib.util.spec_from_file_location("sister", SISTER)
    sister = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sister)
    servers, children = [], []
    try:
        for size, scale, theme in itertools.product(args.sizes.split(","), args.scales.split(","), args.themes.split(",")):
            server, display = sister.xvfb(size)
            servers.append(server)
            children.append(subprocess.Popen(
                [sys.executable, __file__, "--out", str(args.out), "--pages", args.pages, "--one", size, theme, scale],
                env={**os.environ, "DISPLAY": display, "NO_AT_BRIDGE": "1", "GTK_THEME": THEMES[theme][0], "GDK_SCALE": scale}))
        failed = [child.wait() for child in children]
    finally:
        for server in servers:
            server.terminate()
            server.wait()
    return int(any(failed))


if __name__ == "__main__":
    sys.exit(main())
