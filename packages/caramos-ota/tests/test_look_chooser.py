"""CaramOS Looks' "Bạn quen dùng máy nào?" comes before Driver Check's first-login window (caramos_ota.look_chooser)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import look_chooser

from tests.test_driver_check_printers import LBP2900, FakeScanner, app, machine, notify, user_state

PACKAGE = Path(__file__).resolve().parents[1]


class LookChooserTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.runtime, self.proc, self.home = root / "run", root / "proc", root / "home"
        for d in (self.runtime, self.proc / "4242", self.proc / "77", self.home):
            d.mkdir(parents=True)
        (self.proc / "4242" / "cmdline").write_bytes(b"/usr/bin/python3\0/usr/bin/caramos-customize\0--first-run\0")
        (self.proc / "77" / "cmdline").write_bytes(b"/usr/bin/bash\0")

    def chooser(self, pid: str | None) -> None:
        f = self.runtime / look_chooser.OPEN_FILE
        if pid is None:
            f.unlink(missing_ok=True)
        else:
            f.write_text(pid, encoding="utf-8")

    def wait(self, open_for: float, *, mark: bool = False, desktop: str = "X-Cinnamon") -> float:
        now = [0.0]

        def sleep(seconds: float) -> None:
            now[0] += seconds
            if now[0] >= open_for:
                self.chooser(None)

        if mark:
            (self.home / look_chooser.MARK).parent.mkdir(parents=True, exist_ok=True)
            (self.home / look_chooser.MARK).touch()
        look_chooser.wait(home=self.home, runtime_dir=self.runtime, proc=self.proc, desktop=desktop, sleep=sleep,
                          clock=lambda: now[0])
        return now[0]

    def test_open_only_while_its_process_runs(self) -> None:
        self.assertFalse(look_chooser.is_open(self.runtime, self.proc))
        self.chooser("4242")
        self.assertTrue(look_chooser.is_open(self.runtime, self.proc))
        for left_behind in ("77", "999", "not a pid"):  # the process ended, or its number went to another one
            self.chooser(left_behind)
            self.assertFalse(look_chooser.is_open(self.runtime, self.proc), left_behind)

    def test_waits_until_the_chooser_closes_and_never_for_ever(self) -> None:
        self.chooser("4242")
        self.assertEqual(5, self.wait(5))
        self.assertEqual(0, self.wait(5))  # nothing open: no wait
        self.chooser("4242")
        self.assertEqual(look_chooser.WAIT, self.wait(10**6))
        self.chooser(None)
        self.assertEqual(look_chooser.START_WAIT, self.wait(10**6, mark=True))  # a mark but no chooser comes

    def test_first_check_waits_without_mark(self) -> None:
        """A lab computer with a look for every account has no Looks mark, but CaramOS's welcome may still come
        (Driver Check's step): the first check waits START_WAIT for it all the same."""
        self.chooser(None)
        now = [0.0]

        def sleep(seconds: float) -> None:
            now[0] += seconds

        look_chooser.wait(home=self.home, runtime_dir=self.runtime, proc=self.proc, desktop="XFCE", sleep=sleep,
                          clock=lambda: now[0], need_mark=False)
        self.assertEqual(look_chooser.START_WAIT, now[0])
        self.assertEqual(0, self.wait(10**6))  # without need_mark=False: no mark, no wait

    def test_on_both_editions_only(self) -> None:
        for desktop, waited in (("X-Cinnamon", 5), ("XFCE", 5), ("GNOME", 0), ("", 0)):
            with self.subTest(desktop=desktop):
                self.chooser("4242")
                self.assertEqual(waited, self.wait(5, desktop=desktop))

    def test_the_same_files_as_the_chooser_and_its_autostart_entry(self) -> None:
        engine = (PACKAGE / "usr/share/caramos-ota/customize/engine.py").read_text(encoding="utf-8")
        self.assertIn('"first-run"', engine)
        self.assertIn('CONF = HOME / ".config/caramos/look"', engine)
        self.assertIn(f'/ "{look_chooser.OPEN_FILE}"', engine)
        self.assertTrue((PACKAGE / "etc/skel" / look_chooser.MARK).is_file())
        entry = (PACKAGE / "etc/xdg/autostart/caramos-customize-first-run.desktop").read_text(encoding="utf-8")
        self.assertIn("\nOnlyShowIn=" + "".join(f"{d};" for d in look_chooser.DESKTOPS) + "\n", entry)


class DriverCheckFirstLoginTests(unittest.TestCase):
    """The first check waits for CaramOS's welcome (spec 2026-12-20-first-login-welcome-design.md). The welcome's step
    1 is Driver Check and saves its state: then the autostart stays quiet. No welcome, or it saved nothing (it crashed,
    another desktop): Driver Check's own window, as before."""

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "caramos-driver-check/state.json"

    def first_check(self, snapshot, *, welcome_saves: bool = False):
        def wait(**_kw) -> None:
            if welcome_saves:
                user_state.save(self.path, user_state.UserState(first_check_done=True))

        with mock.patch.object(app, "make_scanner", return_value=FakeScanner(snapshot)), \
                mock.patch.object(user_state, "state_path", return_value=self.path), \
                mock.patch.object(app, "open_window", return_value=0) as window, \
                mock.patch.object(notify, "show", return_value=0), \
                mock.patch.object(look_chooser, "wait", side_effect=wait) as waited:
            self.assertEqual(0, app.autostart())
        return waited, window

    def test_first_check_opens_window_when_not_saved(self) -> None:
        for snapshot in (machine(), machine(LBP2900)):  # nothing missing, and a missing driver
            waited, window = self.first_check(snapshot)
            waited.assert_called_once_with(need_mark=False)
            window.assert_called_once()
            self.assertTrue(user_state.load(self.path).first_check_done)
            self.path.unlink()

    def test_first_check_quiet_when_welcome_saved(self) -> None:
        waited, window = self.first_check(machine(LBP2900), welcome_saves=True)
        waited.assert_called_once_with(need_mark=False)
        window.assert_not_called()

    def test_later_logins_do_not_wait(self) -> None:
        user_state.save(self.path, user_state.UserState(first_check_done=True))
        waited, _window = self.first_check(machine())
        waited.assert_not_called()


if __name__ == "__main__":
    unittest.main()
