"""~/.xsession-errors gives its middle back when it is too big (soak of 1.7.0: 842 MB in eight hours)."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "usr/lib/caramos-ota/session-log-limit"
UNITS = ROOT / "usr/lib/systemd/user"
MB = 1024 * 1024
FAULT = b"(cinnamon:2314): Gjs-CRITICAL **: Object .St_BoxLayout has been already disposed\n"


class SessionLogLimitTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-session-log-")
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.log = self.home / ".xsession-errors"

    def run_it(self) -> str:
        done = subprocess.run([str(PROGRAM)], env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"}, text=True,
                              capture_output=True, timeout=60)
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        return done.stdout

    def fill(self, path: Path, megabytes: int) -> None:
        with path.open("wb") as file:
            file.write(b"first line of the session\n")
            piece = FAULT * (MB // len(FAULT))
            for _ in range(megabytes):
                file.write(piece)
            file.write(b"last line of the session\n")

    def taken(self) -> int:
        return self.log.stat().st_blocks * 512

    def test_a_big_log_gives_its_middle_back_and_says_what_filled_it(self) -> None:
        self.fill(self.log, 60)
        size = self.log.stat().st_size
        said = self.run_it()
        self.assertLess(self.taken(), 10 * MB)
        self.assertEqual(size, self.log.stat().st_size, "the length stays, for the programs that write on")
        content = self.log.read_bytes()
        self.assertTrue(content.startswith(b"first line of the session\n"))
        self.assertTrue(content.endswith(FAULT + b"last line of the session\n"))
        self.assertEqual(1, len(said.splitlines()))
        self.assertIn("MB from its middle were removed", said)
        self.assertIn(FAULT.decode().strip(), said)
        self.assertIn(f"\n[CaramOS] {said}".encode(), content)

    def test_the_line_in_the_journal_is_a_warning(self) -> None:
        # The Feedback app reads the journal from warnings up.
        self.assertIn("\nSyslogLevel=warning\n", (UNITS / "caramos-session-log-limit.service").read_text())

    def test_programs_that_hold_the_log_open_write_on(self) -> None:
        self.fill(self.log, 60)
        with self.log.open("ab", buffering=0) as appends, self.log.open("r+b", buffering=0) as writes:
            writes.seek(0, os.SEEK_END)
            self.run_it()
            writes.write(b"without append\n")
            appends.write(b"with append\n")
        self.assertTrue(self.log.read_bytes().endswith(b"last line of the session\nwithout append\nwith append\n"))

    def test_the_second_run_does_nothing_until_the_log_has_grown_again(self) -> None:
        self.fill(self.log, 60)
        self.run_it()
        before = self.log.read_bytes()
        self.assertEqual("", self.run_it())
        self.assertEqual(before, self.log.read_bytes())
        with self.log.open("ab") as file:
            file.write(FAULT * (60 * MB // len(FAULT)))
        self.assertIn("were removed", self.run_it())
        self.assertLess(self.taken(), 10 * MB)

    def test_the_log_of_the_session_before_is_looked_at_too(self) -> None:
        old = self.home / ".xsession-errors.old"
        self.fill(old, 60)
        self.assertIn(".xsession-errors.old took", self.run_it())
        self.assertLess(old.stat().st_blocks * 512, 10 * MB)

    def test_a_usual_log_no_log_and_what_is_no_file_are_left_alone(self) -> None:
        self.assertEqual("", self.run_it())
        self.fill(self.log, 3)
        before = self.log.read_bytes()
        self.assertEqual("", self.run_it())
        self.assertEqual(before, self.log.read_bytes())
        big = self.home / "a picture"
        self.log.rename(big)
        self.fill(big, 60)
        before = big.read_bytes()   # not its blocks: ext4 settles their number a while after the writing
        self.log.symlink_to(big)
        self.assertEqual("", self.run_it())
        self.assertTrue(before == big.read_bytes(), "a link is not followed")
        self.log.unlink()
        os.mkfifo(self.log)
        self.assertEqual("", self.run_it())

    def test_every_session_gets_the_timer(self) -> None:
        timer = (UNITS / "caramos-session-log-limit.timer").read_text(encoding="utf-8")
        service = (UNITS / "caramos-session-log-limit.service").read_text(encoding="utf-8")
        self.assertIn("OnUnitActiveSec=1h\n", timer)
        self.assertIn("WantedBy=timers.target\n", timer, "dh_installsystemduser enables it for every user")
        self.assertIn("ExecStart=/usr/lib/caramos-ota/session-log-limit\n", service)
        install = (ROOT / "debian/install").read_text(encoding="utf-8").splitlines()
        for line in ("usr/lib/caramos-ota/session-log-limit usr/lib/caramos-ota/",
                     "usr/lib/systemd/user/caramos-session-log-limit.service usr/lib/systemd/user/",
                     "usr/lib/systemd/user/caramos-session-log-limit.timer usr/lib/systemd/user/"):
            self.assertIn(line, install)
        self.assertTrue(os.access(PROGRAM, os.X_OK))


if __name__ == "__main__":
    unittest.main()
