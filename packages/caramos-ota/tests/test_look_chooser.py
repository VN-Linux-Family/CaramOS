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
    """The first check opens Driver Check's window; with nothing missing, after the look chooser."""

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "caramos-driver-check/state.json"

    def first_check(self, snapshot) -> mock.MagicMock:
        with mock.patch.object(app, "make_scanner", return_value=FakeScanner(snapshot)), \
                mock.patch.object(user_state, "state_path", return_value=self.path), \
                mock.patch.object(app, "open_window", return_value=0) as window, \
                mock.patch.object(notify, "show", return_value=0), \
                mock.patch.object(look_chooser, "wait") as wait:
            self.assertEqual(0, app.autostart())
        window.assert_called_once()
        return wait

    def test_nothing_missing_waits_for_the_look_chooser(self) -> None:
        self.first_check(machine()).assert_called_once_with()

    def test_a_missing_driver_shows_at_once(self) -> None:
        self.first_check(machine(LBP2900)).assert_not_called()


if __name__ == "__main__":
    unittest.main()
