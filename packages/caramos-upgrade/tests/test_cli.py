"""`caramos-upgrade --check`: what it prints, its exit codes, and that the computer is as before."""

from __future__ import annotations

import contextlib
import fcntl
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos17 import FOREIGN, PPA, Caramos17

from caramos_convert.view import ViewError
from caramos_upgrade import checks, cli, support


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-cli-")))
        self.machine = Caramos17(self.tmp)
        self.enterContext(mock.patch.object(checks.base, "_file_system", lambda path: (1, 10**12)))
        self.enterContext(mock.patch.object(checks.base, "_metered", return_value=False))
        self.enterContext(mock.patch.object(checks.base, "_battery", return_value=None))

    def snapshot(self) -> dict[str, tuple[int, int, str]]:
        """All of it but the lock, which every program of this kind has in /run, and the folder that held the cache."""
        return self.machine.snapshot("run", str(cli.LOCK), "var/cache")

    def check_changes_nothing(self, *more: str, **how: object) -> tuple[int, str]:
        before = self.snapshot()
        result = self.machine.check(*more, **how)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.machine.view().work.exists())
        return result

    def test_it_can(self) -> None:
        code, text = self.check_changes_nothing()
        self.assertEqual(code, cli.CAN, text)
        self.assertIn("This computer can go to CaramOS 2.\nThis was only a look; nothing has been changed.\n", text)
        self.assertRegex(text, r"\d+ .*\d+ ")
        code, text = self.check_changes_nothing(lang="vi_VN.UTF-8")
        self.assertEqual(code, cli.CAN, text)
        self.assertIn("Máy này lên CaramOS 2 được.\nĐây mới là xem thử, máy chưa đổi gì.\n", text)

    def test_it_cannot(self) -> None:
        self.machine.source("mine.list", f"deb https://who:secret@{FOREIGN.partition('://')[2]} noble main\n")
        self.machine.installed("fcitx5", status="hold ok installed")
        code, text = self.check_changes_nothing()
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("    sudo apt-mark unhold fcitx5\n", text)
        self.assertIn(FOREIGN, text)
        self.assertNotIn("secret", text)
        self.assertIn("cannot go to CaramOS 2 yet.", text)

    def test_the_ppa_of_today(self) -> None:
        shutil.rmtree(self.machine.new[PPA].folder / "dists/resolute")
        code, text = self.check_changes_nothing()
        self.assertEqual(code, cli.CANNOT)
        self.assertIn(PPA, text)

    def test_refused(self) -> None:
        """At once: nothing is asked of a server."""
        self.machine.requests()
        code, text = self.check_changes_nothing(arch="arm64")
        self.assertEqual((code, self.machine.requests()), (cli.CANNOT, []))
        self.machine.write(f"/{support.HANDOVER}", "")
        code, text = self.check_changes_nothing()
        self.assertEqual((code, self.machine.requests()), (cli.CANNOT, []))
        self.assertIn("Update Center", text)

    def test_unreadable_database(self) -> None:
        with mock.patch.object(support, "ask", side_effect=ViewError("dpkg-query: error")):
            code, text = self.check_changes_nothing()
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("dpkg-query: error", text)

    def test_not_root(self) -> None:
        code, text = self.check_changes_nothing(euid=1000)
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("sudo caramos-upgrade --check", text)

    def test_running_already(self) -> None:
        lock = self.machine.root / cli.LOCK
        lock.parent.mkdir(parents=True, exist_ok=True)
        with lock.open("w") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            self.assertEqual(self.machine.check()[0], cli.RUNNING)

    def test_another_program_installs(self) -> None:
        with mock.patch.object(cli, "busy", return_value=True):
            self.assertEqual(self.check_changes_nothing()[0], cli.RUNNING)

    def test_the_folder_goes_after_a_fault_too(self) -> None:
        with mock.patch.object(checks, "_packages", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.machine.check()
        self.assertFalse(self.machine.view().work.exists())

    def test_only_the_check_is_there(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli.main([], root=self.machine.root, euid=0)


if __name__ == "__main__":
    unittest.main()
