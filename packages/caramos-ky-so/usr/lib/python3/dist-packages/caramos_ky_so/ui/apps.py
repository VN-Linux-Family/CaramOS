"""The two applications: python3 -m caramos_ky_so.ui.apps check|sign [FILE...].

Each has its own application id, so the checker and the signer can be open at the same time; opening files in a
running instance adds them to it (Nemo's "Kiểm tra chữ ký số" and "Ký số file PDF" actions)."""

from __future__ import annotations

import contextlib
import logging
import sys
from pathlib import Path

import gi

# cairo and no OpenGL in memory where memory counts, as CaramOS's other GTK 4 programs (caramos-ota's gtk_renderer.py,
# gl_off.py and session_env.py). GTK reads both when it opens the display, at the import of Gtk below; the programs
# these windows start get the session's renderer back.
try:
    from caramos_ota import gtk_renderer
except ImportError:  # not on CaramOS
    gtk_renderer = None
try:
    from caramos_ota import gl_off, session_env
except ImportError:  # not on CaramOS, or a caramos-ota older than gl_off.py and session_env.py
    gl_off = session_env = None
if session_env is not None:
    session_env.remember()
if gtk_renderer is not None:
    gtk_renderer.apply()
with gl_off.while_gtk_opens() if gl_off is not None else contextlib.nullcontext():
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from .. import use_vendored  # noqa: E402

use_vendored()
# pyHanko logs every failed path search, which is a normal outcome here ("unknown issuer").
logging.getLogger("pyhanko").setLevel(logging.CRITICAL)
logging.getLogger("pyhanko_certvalidator").setLevel(logging.CRITICAL)

APP_IDS = {"check": "net.vietnamlinuxfamily.caramos.KiemTraChuKy", "sign": "net.vietnamlinuxfamily.caramos.KyPdf"}
# The Icon= of each app's .desktop file (usr/share/applications/<app id>.desktop).
ICONS = {"check": "security-high", "sign": "application-certificate"}


class App(Adw.Application):
    def __init__(self, mode: str):
        super().__init__(application_id=APP_IDS[mode], flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.mode = mode
        self.window = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        from .common import load_css

        load_css()

    def make_window(self, files: list[Path]):
        if self.mode == "check":
            from .check_window import CheckWindow

            window = CheckWindow(self)
            if files:
                window.open_path(files[0])
            return window
        from .sign_window import SignWindow

        return SignWindow(self, files)

    def do_activate(self) -> None:
        if self.window is None:
            self.window = self.make_window([])
        self.window.present()

    def do_open(self, files, _n_files, _hint) -> None:
        paths = [Path(f.get_path()) for f in files if f.get_path()]
        if self.window is None:
            self.window = self.make_window(paths)
        elif self.mode == "check" and paths:
            self.window.open_path(paths[0])
        elif paths:
            self.window.add_files(paths)
        self.window.present()


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in APP_IDS:
        print("usage: python3 -m caramos_ky_so.ui.apps check|sign [FILE...]", file=sys.stderr)
        return 2
    mode = argv[1]
    # Taskbars find a window's icon by its WM_CLASS, which GTK takes from the program name (here "apps.py"), or by
    # the icon the window carries. Name the program after its .desktop file and give every window that icon.
    GLib.set_prgname(APP_IDS[mode])
    Gtk.Window.set_default_icon_name(ICONS[mode])
    return App(mode).run([argv[0], *argv[2:]])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
