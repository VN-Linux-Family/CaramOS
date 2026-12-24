"""CaramOS's first-login welcome: Driver Check and the look chooser in one window, then the App Center (caramos_ota.welcome;
spec docs/superpowers/specs/2026-12-20-first-login-welcome-design.md)."""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import look_chooser, welcome

PACKAGE = Path(__file__).resolve().parents[1]
WELCOME = PACKAGE / "usr/lib/python3/dist-packages/caramos_ota/welcome.py"
WINDOW = PACKAGE / "usr/share/caramos-ota/driver-check/caramos_driver_check/ui/window.py"


def source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def function(path: Path, name: str) -> str:
    tree = ast.parse(source(path))
    node = next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == name)
    return ast.unparse(node)


class StepTests(unittest.TestCase):
    def test_steps_table(self) -> None:
        """The spec's table: a step shows only when it has something to do, the App Center only after one."""
        cases = (
            # driver due, look wanted, apps follow -> steps
            ((True, True, True), ["machine", "look", "apps"]),  # new account, installed, and the live USB
            ((False, True, False), ["look"]),  # an account invited by the 1.6.0 update: today's chooser
            ((False, True, True), ["look", "apps"]),  # the restart after a driver install in step 1
            ((True, False, True), ["machine", "apps"]),  # a lab computer with a look for every account
            ((True, True, False), ["machine", "look"]),  # the App Center's first run not enabled or done
            ((False, False, True), []),  # nothing due: no window, the App Center opens as before
            ((False, False, False), []),
        )
        for (driver, look, apps), want in cases:
            with self.subTest(driver=driver, look=look, apps=apps):
                self.assertEqual(want, welcome.steps(driver_due=driver, look_wanted=look, apps_follow=apps))


class AppsFollowTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.home, self.flag, self.binary, self.cmdline = root / "home", root / "flag", root / "app", root / "cmdline"
        self.home.mkdir()
        for f in (self.flag, self.binary):
            f.touch()
        self.cmdline.write_text("quiet splash\n", encoding="utf-8")

    def follows(self, uid: int = 1000) -> bool:
        return welcome.apps_follow(self.home, flag=self.flag, binary=self.binary, uid=uid, cmdline=self.cmdline)

    def test_apps_follow_mirrors_app_center(self) -> None:
        self.assertTrue(self.follows())
        self.assertFalse(self.follows(uid=999))  # casper's live user only on the live USB
        self.cmdline.write_text("boot=casper quiet\n", encoding="utf-8")
        self.assertTrue(self.follows(uid=999))
        welcome.mark_apps_done(self.home)  # the same file as the App Center's Để sau
        self.assertTrue((self.home / ".config/caramos-app-center/first-run-done").exists())
        self.assertFalse(self.follows())
        (self.home / ".config/caramos-app-center/first-run-done").unlink()
        self.flag.unlink()
        self.assertFalse(self.follows())  # an OTA-updated computer: no picker at first login
        self.flag.touch()
        self.binary.unlink()
        self.assertFalse(self.follows())  # no App Center installed


class DriverCheckDueTests(unittest.TestCase):
    def test_due_until_the_first_check_is_saved(self) -> None:
        with tempfile.TemporaryDirectory() as temp, \
                mock.patch.object(welcome, "DRIVER_CHECK", str(PACKAGE / "usr/share/caramos-ota/driver-check")):
            env = {"XDG_CONFIG_HOME": temp, "HOME": temp}
            self.assertTrue(welcome.driver_check_due(env))
            state = Path(temp) / "caramos-driver-check/state.json"
            state.parent.mkdir()
            state.write_text('{"first_check_done": true, "seen": []}', encoding="utf-8")
            self.assertFalse(welcome.driver_check_due(env))


class BeforeConversionTests(unittest.TestCase):
    """A login between the conversion of a Linux Mint computer and its restart (plan-phase-3.md, Task 11): the desktop is
    still the person's own, and the welcome of CaramOS comes once, after the restart."""

    def test_journal_and_mark(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertFalse(look_chooser.before_conversion(root))
            for path in ("var/lib/caramos/converting", "run/caramos-convert/converted"):
                with self.subTest(path=path):
                    (root / path).parent.mkdir(parents=True)
                    (root / path).touch()
                    self.assertTrue(look_chooser.before_conversion(root))
                    (root / path).unlink()

    def test_nothing_shows_and_nothing_is_used_up(self) -> None:
        sys.path.insert(0, str(PACKAGE / "usr/share/caramos-ota/driver-check"))
        self.addCleanup(sys.path.remove, str(PACKAGE / "usr/share/caramos-ota/driver-check"))
        from caramos_driver_check import app

        for waits in (True, False):
            with self.subTest(waits=waits), mock.patch.object(look_chooser, "before_conversion", lambda: waits), \
                    mock.patch.object(welcome, "plan", return_value=[]) as plan, \
                    mock.patch.object(app, "make_scanner", side_effect=InterruptedError) as scanner:
                self.assertEqual(welcome.main(["caramos-customize", "--first-run"]), 0)
                if waits:
                    self.assertEqual(app.autostart(), 0)
                else:
                    self.assertRaises(InterruptedError, app.autostart)
                self.assertEqual((plan.called, scanner.called), (not waits, not waits))
                # A device that was plugged in just now is news in any session.
                self.assertRaises(InterruptedError, app.autostart, hotplug=True)


class WindowRuleTests(unittest.TestCase):
    """Rules of the window that need a display to run: read from the source, as caramos-ota's other GTK tests do."""

    def test_pid_file_written_before_gtk(self) -> None:
        """The App Center (8 s) and Driver Check (12 s) look for the pid file: it is there before GTK loads, even on
        a slow first login."""
        main = function(WELCOME, "main")
        self.assertIn("OPEN_MARK.write_text(str(os.getpid())", main)
        self.assertLess(main.index("OPEN_MARK.write_text"), main.index("run_window("))
        self.assertNotIn("import gi", source(WELCOME).split("def run_window")[0])

    def test_command_hands_first_run_to_the_welcome(self) -> None:
        command = source(PACKAGE / "usr/bin/caramos-customize")
        self.assertIn('if "--first-run" in sys.argv[1:]:', command)
        self.assertLess(command.index("welcome.main(sys.argv)"), command.index("from customize import App"))

    def test_close_saves_driver_state_first(self) -> None:
        close = function(WELCOME, "_on_close_request")
        self.assertIn("self._save_then", close)  # the quick check runs first when it is not in yet
        leave = function(WELCOME, "_leave")
        self.assertIn("mark_apps_done()", leave)
        self.assertIn("self.chooser.forget()", leave)
        self.assertIn("OPEN_MARK.unlink(missing_ok=True)", leave)

    def test_close_marks_app_center_done(self) -> None:
        """The close button ends the welcome and what follows; Tiếp theo on the last step lets the App Center open."""
        leave = function(WELCOME, "_leave")
        self.assertIn("if not by_next:", leave)

    def test_next_disabled_while_installing(self) -> None:
        sync = function(WELCOME, "_sync")
        self.assertIn("self.pane.busy", sync)
        self.assertIn("self.saved", sync)
        self.assertIn("self.chooser.closing", sync)

    def test_main_window_wraps_pane(self) -> None:
        main_window = function(WINDOW, "MainWindow")
        self.assertIn("CheckPane(scanner)", main_window)
        pane = function(WINDOW, "CheckPane")
        self.assertIn("on_close=None if self.embedded", pane)
        self.assertIn("actions.open_app('caramos-driver-check')", pane)  # ast.unparse quotes


@unittest.skipUnless(shutil.which("gtk4-broadwayd"), "needs gtk4-broadwayd for a headless GTK display")
class RealPartsTest(unittest.TestCase):
    def test_welcome_builds_with_real_parts(self) -> None:
        """The welcome with Driver Check's demo scanner and the Looks chooser shipped in this package, on a headless
        GTK display, in a throwaway home: both steps build, Tiếp theo moves on, nothing is applied."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = root / "run"
            run.mkdir(mode=0o700)
            home = root / "home"
            (home / ".config/caramos/look").mkdir(parents=True)
            (home / ".config/caramos/look/first-run").touch()
            (home / ".config/caramos/look/active.json").write_text(
                '{"schema": 1, "preset": "caramos-classic", "restore": true}', encoding="utf-8")
            env = dict(os.environ, HOME=str(home), XDG_RUNTIME_DIR=str(run), XDG_CONFIG_HOME=str(home / ".config"),
                       GDK_BACKEND="broadway", BROADWAY_DISPLAY=":93", GSK_RENDERER="cairo",
                       XDG_CURRENT_DESKTOP="X-Cinnamon", CARAMOS_DRIVER_CHECK_DEMO="ok",
                       PYTHONPATH=str(PACKAGE / "usr/lib/python3/dist-packages"))
            daemon = subprocess.Popen(["gtk4-broadwayd", ":93"], env=env, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
            try:
                out = subprocess.run([sys.executable, "-c", (
                    "import sys; from caramos_ota import welcome\n"
                    f"welcome.DRIVER_CHECK = {str(PACKAGE / 'usr/share/caramos-ota/driver-check')!r}\n"
                    f"welcome.LOOKS = {str(PACKAGE / 'usr/share/caramos-ota/customize')!r}\n"
                    "sys.exit(welcome.self_test())")], env=env, capture_output=True, text=True, timeout=90)
            finally:
                daemon.terminate()
                daemon.wait()
            self.assertEqual(0, out.returncode, out.stderr[-2000:])
            self.assertIn("steps machine look", out.stdout)
            self.assertIn("page look", out.stdout)
            self.assertTrue((home / ".config/caramos-driver-check/state.json").exists())


if __name__ == "__main__":
    unittest.main()
