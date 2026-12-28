#!/usr/bin/env python3
"""Pictures of every page of the window, for the pull request (plan-phase-3.md, Task 3).

    python3 tests/render_window.py --out DIR [--sizes 1280x800,1920x1080] [--scales 1,2] [--pages offer,offer-accounts]

Each screen size and theme gets an Xvfb and a process of its own. Every page is drawn in Vietnamese and in English,
centred on a grey screen: DIR/<size>-<lang>-<theme>-<page>.png; at a scale above 1 (GDK_SCALE) the size gets `@<scale>x`. Needs Xvfb, GTK 3 and its icons. The theme is GTK's own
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
    # Task 15: a stop that names two accounts, and a home that nobody can read now.
    ("offer-accounts", [{**OFFER, "problems": [
        {"code": "home", "stops": True,
         "detail": "lan:locked:/home/lan/.config/dconf/user minh:not-writable:/home/minh/.config/cinnamon/spices/"},
        {"code": "home-unseen", "detail": "thao", "stops": False}]}], None),
    # Task 15, M7: ten accounts in a school lab; their lines scroll in a list of their own.
    ("offer-accounts-10", [{**OFFER, "problems": [
        {"code": "home", "stops": True,
         "detail": " ".join([f"hs{number:02}:locked:/home/hs{number:02}/.config/dconf/user" for number in range(1, 9)]
                            + ["hs09:not-writable:/home/hs09/.config/cinnamon/spices/",
                               "hs10:locked:/home/hs10/.config/cinnamon/spices/:*",
                               "hs03:link-out:/home/hs03/.config"])},
        {"code": "home-unseen", "detail": "thao", "stops": False}]}], None),
    # Accounts that the rehearsal cannot try: some of them, and all (review of 1.0.1, I1).
    ("offer-untried", [{**OFFER, "problems": [
        {"code": "home-untried", "detail": "minh thao", "stops": False}]}], None),
    ("offer-nobody", [{**OFFER, "problems": [
        {"code": "home-none", "detail": "drive:lan drive:minh", "stops": True}]}], None),
    # A release that is halfway out: before the yes, and after it.
    ("offer-not-out-yet", [{**OFFER, "problems": [
        {"code": "not-out-yet", "detail": "caramos-ota", "stops": True}]}], None),
    ("not-out-yet", [{"type": "result", "ok": False, "code": "not-out-yet", "detail": "caramos-ota", "way_back": ""}], None),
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
                            "được. Bạn có thể tải tệp ISO ở caramos.vietnamlinuxfamily.net để cài mới.\n"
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


def render(out: Path, size: str, theme: str, scale: str = "1", pages: str = "") -> None:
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
            if pages and name not in pages.split(","):
                continue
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
            # Logical pixels: at a scale above 1 the screen is smaller by that much.
            wide, high = width // int(scale), height // int(scale)
            controller.window.move((wide - allocation.width) // 2, (high - allocation.height) // 2)
            pump(0.2)
            gdk_window = controller.window.get_window()
            shot = Gdk.pixbuf_get_from_window(gdk_window, 0, 0, gdk_window.get_width(), gdk_window.get_height())
            screen = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, width, height)
            screen.fill(0x5f6b65ff if theme == "light" else 0x1e2320ff)
            x, y = (width - shot.get_width()) // 2, (height - shot.get_height()) // 2
            shot.copy_area(0, 0, min(shot.get_width(), width), min(shot.get_height(), height), screen,
                           max(x, 0), max(y, 0))
            if scale != "1":
                # At a scale above 1 a window gives only part of itself: the whole screen, as the person sees it.
                pump(0.3)
                root = Gdk.get_default_root_window()
                screen = Gdk.pixbuf_get_from_window(root, 0, 0, root.get_width(), root.get_height())
            label = size if scale == "1" else f"{size}@{scale}x"
            screen.savev(str(out / f"{label}-{lang}-{theme}-{name}.png"), "png", [], [])
            controller.window.destroy()
            pump(0.05)
    shutil.rmtree(home, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sizes", default="1280x800,1920x1080")
    parser.add_argument("--scales", default="1")
    parser.add_argument("--pages", default="")
    parser.add_argument("--one", nargs=3, help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.one:
        render(args.out, *args.one, pages=args.pages)
        return 0
    servers, children = [], []
    try:
        for size in args.sizes.split(","):
            for scale in args.scales.split(","):
                for theme, name in (("light", "Adwaita"), ("dark", "Adwaita:dark")):
                    server, display = xvfb(size)
                    servers.append(server)
                    children.append(subprocess.Popen(
                        [sys.executable, __file__, "--out", str(args.out), "--pages", args.pages, "--one", size, theme,
                         scale],
                        env={**os.environ, "DISPLAY": display, "NO_AT_BRIDGE": "1", "GTK_THEME": name,
                             "GDK_SCALE": scale}))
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
