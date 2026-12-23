#!/usr/bin/env python3
"""Pictures of every page of the window, for the pull request (plan-phase-3.md, Task 3).

    python3 tests/render_window.py --out DIR [--sizes 1280x800,1920x1080]

Each screen size and theme gets an Xvfb and a process of its own. Every page is drawn in Vietnamese and in English,
centred on a grey screen: DIR/<size>-<lang>-<theme>-<page>.png. Needs Xvfb, GTK 3 and its icons. The theme is GTK's own
(Adwaita), not Mint's.
"""

from __future__ import annotations

import argparse
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"

OFFER = {"type": "offer", "edition": "cinnamon", "release": "22.3", "upgrade_first": False,
         "download_bytes": 852_000_000, "disk_bytes": 2_930_000_000, "adds": [], "removes": [], "skipped": [],
         "input_methods": [], "problems": [], "timeshift": "ready"}
PAGES: list[tuple[str, list[dict], str | None]] = [
    ("looking", [{"type": "looking"}], None),
    ("wait", [{"type": "wait"}], None),
    ("offer", [OFFER], None),
    ("offer-22.1", [{**OFFER, "release": "22.1", "upgrade_first": True, "download_bytes": 2_310_000_000,
                     "disk_bytes": 6_120_000_000, "removes": ["synaptic", "gdebi"], "timeshift": "off",
                     "input_methods": ["Bamboo (IBus)", "Unikey (Fcitx 5)"],
                     "problems": [{"code": "battery", "detail": "34", "stops": False},
                                  {"code": "foreign-source", "detail": "https://download.example.org/apt",
                                   "stops": False}]}], None),
    ("offer-problems", [{**OFFER, "timeshift": "missing",
                         "problems": [{"code": "held", "detail": "firefox thunderbird", "stops": True},
                                      {"code": "source-line", "detail": "/etc/apt/sources.list:12", "stops": True},
                                      {"code": "disk", "detail": "/ 4200000000 1700000000", "stops": True}]}], None),
    ("progress", [OFFER, {"type": "progress", "stage": "caramos", "done": 612, "total": 1000}], "start"),
    ("rehearse", [OFFER, {"type": "progress", "stage": "rehearse", "done": 412, "total": 1000}], "start"),
    ("ask", [OFFER, {"type": "ask", "code": "snapshot-failed"}], "start"),
    ("converted", [{"type": "result", "ok": True, "code": "converted", "detail": "", "way_back": "x"}], None),
    ("converted-saved", [{"type": "result", "ok": True, "code": "converted", "detail": "", "way_back": "x"}],
     "save-way-back"),
    ("converted-left-out", [{"type": "result", "ok": True, "code": "converted", "detail": "", "way_back": "x",
                             "left_out": ["hw-probe", "fastfetch"]}], None),
    ("later", [{"type": "result", "ok": True, "code": "converted", "detail": "", "way_back": "x"}], "restart-later"),
    ("fetch-failed", [{"type": "result", "ok": False, "code": "fetch-failed", "detail": "", "way_back": ""}], None),
    ("rehearsal", [{"type": "result", "ok": False, "code": "rehearsal", "way_back": "",
                    "detail": "package caramos-artwork\nplace lan /home/lan/Documents/thesis.odt"}], None),
    ("half", [{"type": "result", "ok": False, "code": "half", "way_back": "",
               "detail": "Unpacking caramos-artwork (1.7.0) ...\ndpkg: error processing archive caramos-artwork\n"
                         "E: Sub-process /usr/bin/dpkg returned an error code (1)"}], None),
    ("half-stuck", [{"type": "result", "ok": False, "code": "half", "detail": "", "way_back": "",
                     "by_itself": False}], None),
    ("undone", [{"type": "result", "ok": False, "code": "undone", "detail": "fcitx5\nplank", "way_back": ""}], None),
    ("stopped", [{"type": "result", "ok": False, "code": "stopped", "detail": "", "way_back": ""}], None),
    ("stopped-changed", [{"type": "result", "ok": False, "code": "stopped", "changed": True, "way_back": "",
                          "detail": "disk: / 4200000000 1700000000\n+ caramos-extra\nremoves: gdebi"}], "details"),
    ("refused", [{"type": "result", "ok": False, "code": "lmde", "way_back": "",
                  "detail": "Máy này chạy LMDE, bản Linux Mint dựa trên Debian, nên không chuyển thẳng sang CaramOS "
                            "được. Bạn có thể tải file ISO ở caramos.vietnamlinuxfamily.net để cài mới.\n"
                            "This computer runs LMDE, the Debian edition of Linux Mint, so it cannot be converted "
                            "directly. The ISO at caramos.vietnamlinuxfamily.net installs CaramOS anew."}], None),
]


def xvfb(size: str) -> tuple[subprocess.Popen, str]:
    read, write = os.pipe()
    process = subprocess.Popen(["Xvfb", "-displayfd", str(write), "-screen", "0", f"{size}x24", "-nolisten", "tcp"],
                               pass_fds=(write,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.close(write)
    number = b""
    while not number.endswith(b"\n"):
        if not select.select([read], [], [], 30)[0]:
            raise SystemExit("Xvfb did not start")
        number += os.read(read, 16)
    os.close(read)
    return process, ":" + number.decode().strip()


def render(out: Path, size: str, theme: str) -> None:
    """In a child with DISPLAY and GTK_THEME set: every page of one screen size in one theme."""
    sys.path.insert(0, str(SRC))
    from caramos_convert import window  # first: it asks for GTK 3
    from gi.repository import Gdk, GdkPixbuf, Gtk

    width, height = (int(part) for part in size.split("x"))
    home = Path(tempfile.mkdtemp(prefix="render-home-"))

    def pump(seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            time.sleep(0.01)

    for lang in ("vi", "en"):
        env = {"LANG": "vi_VN.UTF-8" if lang == "vi" else "en_US.UTF-8", "HOME": str(home)}
        for name, messages, press in PAGES:
            controller = window.Controller(env=env, send=lambda _answer: None, home=home, run=lambda _argv: None)
            for message in messages[:1]:
                controller.handle(message)
            if press == "start":
                controller.press("start")
            for message in messages[1:]:
                controller.handle(message)
            if press == "details":
                # Opened, so that the picture shows what is in it.
                for child in controller.body.get_children():
                    if isinstance(child, Gtk.Expander):
                        child.set_expanded(True)
            elif press and press != "start":
                controller.press(press)
            pump(0.2)
            allocation = controller.window.get_allocation()
            controller.window.move((width - allocation.width) // 2, (height - allocation.height) // 2)
            pump(0.2)
            gdk_window = controller.window.get_window()
            shot = Gdk.pixbuf_get_from_window(gdk_window, 0, 0, gdk_window.get_width(), gdk_window.get_height())
            screen = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, width, height)
            screen.fill(0x5f6b65ff if theme == "light" else 0x1e2320ff)
            x, y = (width - shot.get_width()) // 2, (height - shot.get_height()) // 2
            shot.copy_area(0, 0, min(shot.get_width(), width), min(shot.get_height(), height), screen,
                           max(x, 0), max(y, 0))
            screen.savev(str(out / f"{size}-{lang}-{theme}-{name}.png"), "png", [], [])
            controller.window.destroy()
            pump(0.05)
    shutil.rmtree(home, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sizes", default="1280x800,1920x1080")
    parser.add_argument("--one", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.one:
        render(args.out, *args.one)
        return 0
    servers, children = [], []
    try:
        for size in args.sizes.split(","):
            for theme, name in (("light", "Adwaita"), ("dark", "Adwaita:dark")):
                server, display = xvfb(size)
                servers.append(server)
                children.append(subprocess.Popen(
                    [sys.executable, __file__, "--out", str(args.out), "--one", size, theme],
                    env={**os.environ, "DISPLAY": display, "NO_AT_BRIDGE": "1", "GTK_THEME": name}))
        failed = [child.wait() for child in children]
    finally:
        for server in servers:
            server.terminate()
            server.wait()
    if any(failed):
        return 1
    print(f"{len(list(args.out.glob('*.png')))} pictures in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
