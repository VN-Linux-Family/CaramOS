"""caramos_ota.session_env: the programs CaramOS's GTK 4 windows start get the session's GSK_RENDERER back once the
first window shows; the windows themselves keep the renderer GTK read first."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import gl_off, session_env

LIB = Path(__file__).resolve().parents[1] / "usr/lib/python3/dist-packages"


class SessionEnvTests(unittest.TestCase):
    def setUp(self) -> None:
        session_env.forget()
        self.addCleanup(session_env.forget)

    def test_unset_in_the_session_is_unset_again(self) -> None:
        environ: dict[str, str] = {}
        session_env.remember(environ)
        environ["GSK_RENDERER"] = "cairo"            # gtk_renderer.apply()
        self.assertTrue(session_env.changed(environ))
        self.assertTrue(session_env.give_back(environ))
        self.assertEqual({}, environ)
        self.assertFalse(session_env.give_back(environ))

    def test_the_session_s_own_value_comes_back(self) -> None:
        environ = {"GSK_RENDERER": "ngl"}             # the user's ~/.profile; apply() keeps it, so nothing to do
        session_env.remember(environ)
        self.assertFalse(session_env.changed(environ))
        environ = {"GSK_RENDERER": "cairo"}
        self.assertTrue(session_env.give_back(environ))
        self.assertEqual({"GSK_RENDERER": "ngl"}, environ)

    def test_only_the_first_value_is_remembered(self) -> None:
        session_env.remember({})
        session_env.remember({"GSK_RENDERER": "cairo"})   # import_gtk() again, after apply()
        environ = {"GSK_RENDERER": "cairo"}
        session_env.give_back(environ)
        self.assertEqual({}, environ)

    def test_nothing_without_remember(self) -> None:
        environ = {"GSK_RENDERER": "cairo"}
        self.assertFalse(session_env.changed(environ))
        self.assertFalse(session_env.give_back(environ))
        self.assertEqual({"GSK_RENDERER": "cairo"}, environ)
        with mock.patch.dict(os.environ, {"GSK_RENDERER": "cairo"}):
            session_env.give_back_when_shown()        # no Gtk import, no hook

    def test_gl_off_asks_for_it_back_after_gtk_opened(self) -> None:
        with mock.patch.object(session_env, "give_back_when_shown") as give_back:
            with gl_off.while_gtk_opens({"GSK_RENDERER": "cairo"}):
                pass
            give_back.assert_not_called()             # a test's own environment: not the program's
            with mock.patch.dict(os.environ, {"GSK_RENDERER": "cairo"}), gl_off.while_gtk_opens():
                give_back.assert_not_called()
            give_back.assert_called_once()
            with mock.patch.dict(os.environ, {"GSK_RENDERER": "ngl"}), gl_off.while_gtk_opens():
                pass
            self.assertEqual(2, give_back.call_count)
            with self.assertRaises(ImportError), mock.patch.dict(os.environ, {"GSK_RENDERER": "cairo"}), \
                    gl_off.while_gtk_opens():
                raise ImportError("no GTK")
            self.assertEqual(2, give_back.call_count)


GTK_CHECK = textwrap.dedent("""
    import os
    os.environ.pop("GSK_RENDERER", None)
    from caramos_ota import gl_off, session_env
    session_env.remember()
    os.environ["GSK_RENDERER"] = "cairo"                 # gtk_renderer.apply()
    with gl_off.while_gtk_opens():
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import GLib, Gtk
    assert os.environ["GSK_RENDERER"] == "cairo"         # until a window shows
    first = Gtk.Window()
    first.present()
    context = GLib.MainContext.default()
    while not first.get_mapped():
        context.iteration(True)
    assert "GSK_RENDERER" not in os.environ, os.environ.get("GSK_RENDERER")
    second = Gtk.Window()
    second.present()
    while not second.get_mapped():
        context.iteration(True)
    print(type(first.get_renderer()).__name__, type(second.get_renderer()).__name__)
""")


class GtkTests(unittest.TestCase):
    """Real GTK windows, on GTK's broadway backend in a private display (never the desktop's)."""

    def test_windows_keep_cairo_and_the_session_gets_its_value_back(self) -> None:
        broadwayd = shutil.which("gtk4-broadwayd")
        if broadwayd is None:
            self.skipTest("gtk4-broadwayd is not installed")
        display = f":{230 + os.getpid() % 100}"
        with tempfile.TemporaryDirectory() as runtime:
            server = subprocess.Popen([broadwayd, display], env=dict(os.environ, XDG_RUNTIME_DIR=runtime),
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.addCleanup(server.wait, 10)
            self.addCleanup(server.terminate)
            socket = Path(runtime) / f"broadway{int(display[1:]) + 1}.socket"
            for _ in range(300):
                if socket.exists():
                    break
                time.sleep(0.1)
            environ = {key: value for key, value in os.environ.items()
                       if key not in ("DISPLAY", "WAYLAND_DISPLAY", "GSK_RENDERER", "GDK_DEBUG")}
            environ.update(GDK_BACKEND="broadway", BROADWAY_DISPLAY=display, XDG_RUNTIME_DIR=runtime,
                           PYTHONPATH=str(LIB), PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run([sys.executable, "-c", GTK_CHECK], env=environ, capture_output=True, text=True,
                                    timeout=60)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("CairoRenderer CairoRenderer", result.stdout.strip().split("\n")[-1])


if __name__ == "__main__":
    unittest.main()
