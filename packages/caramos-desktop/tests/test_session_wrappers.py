"""The calendar reminders' wrapper ends with its session (M6 of the first Xfce trial of 1.7.0).

/usr/libexec/caramos/caramos-evolution-alarm-notify waits, a minute at a time, until the account has something to be
reminded of. In the trial it outlived every logout, one more with every login, and `deluser` refused the account. The
trial proposed `kill -0 "$PPID"`; that fails where the starter does not stay: a launcher that forks twice leaves the
wrapper without its parent at once, and the reminders would never start. The wrapper asks logind instead.

Here it runs as an autostart entry starts it, in four ways: a parent that stays (xfce4-session), `setsid`, a parent
replaced by exec, and a parent that ends at once. loginctl and sleep are stand-ins in front of PATH.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

PAYLOAD = Path(__file__).resolve().parents[1] / "payload/caramos-settings-common"
WRAPPER = PAYLOAD / "usr/libexec/caramos/caramos-evolution-alarm-notify"
# The 1.x file (/usr/local/libexec/caramos-evolution-alarm-notify of the 1.5.4 and 1.6.0 ISOs, data/known-checksums.tsv).
OLD_SHA256 = "7a5cfa1fac0b510be8791be1afe322ce89d07890cc80da4456cd97248fa35e07"
STARTS = {
    "parent stays": "{wrapper}",
    "setsid": "setsid {wrapper}",
    "parent replaced by exec": "{wrapper} & exec /bin/sleep 30",
    "parent ends at once": "{wrapper} &",
}


class WrapperTests(unittest.TestCase):
    def setUp(self) -> None:
        if shutil.which("evolution"):
            self.skipTest("Evolution is installed here: the wrapper would start the daemon at once")
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-wrapper-")))
        stubs = self.tmp / "bin"
        stubs.mkdir()
        self.state = self.tmp / "state"
        self.state.write_text("active\n", encoding="utf-8")
        self.pid = self.tmp / "pid"
        # loginctl: the State of the session in the file, or logind's words for a session that is gone.
        (stubs / "loginctl").write_text(
            f'#!/bin/sh\n[ "$1 $2" = "show-session 5" ] || exit 9\nread -r state < {self.state}\n'
            'if [ "$state" = gone ]; then echo "Failed to get session path: No session \'5\' known." >&2; exit 1; fi\n'
            'echo "$state"\n', encoding="utf-8")
        # sleep: a twentieth of a second, and the wrapper's pid written down.
        (stubs / "sleep").write_text(f'#!/bin/sh\n[ "$1" = 60 ] && echo "$PPID" > {self.pid}\nexec /bin/sleep 0.05\n',
                                     encoding="utf-8")
        for stub in stubs.iterdir():
            stub.chmod(0o755)
        self.env = {"PATH": f"{stubs}:/usr/bin:/bin", "HOME": str(self.tmp / "home"), "XDG_SESSION_ID": "5"}
        self.started: list[subprocess.Popen] = []
        self.wrappers: list[int] = []
        self.addCleanup(self.end_all)

    def written_down(self) -> int:
        """The pid in the file, or 0. Read once: at every round the stub empties the file before it writes the number."""
        text = self.pid.read_text(encoding="utf-8").strip() if self.pid.exists() else ""
        return int(text or 0)

    def end_all(self) -> None:
        """Every wrapper started, also those that a failed test left waiting."""
        if waiting := self.written_down():
            self.wrappers.append(waiting)
        for pid in self.wrappers:
            try:
                os.kill(pid, 9)
            except ProcessLookupError:
                pass
        for process in self.started:
            process.kill()
            process.wait()

    def start(self, how: str, env: dict[str, str] | None = None) -> int:
        """The wrapper's pid, once it waits."""
        command = STARTS[how].format(wrapper=WRAPPER)
        self.started.append(subprocess.Popen(["sh", "-c", f"exec {command}" if how == "parent stays" else command],
                                             env=env or self.env, stdin=subprocess.DEVNULL))
        for _ in range(200):
            if waiting := self.written_down():
                self.wrappers.append(waiting)
                return waiting
            time.sleep(0.02)
        self.fail("the wrapper never waited")

    def running(self, pid: int, seconds: float) -> bool:
        """Whether the process is still there after these seconds (a zombie counts as ended)."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
            except (FileNotFoundError, ProcessLookupError):  # it ended between open and read
                return False
            if state == "Z":
                return False
            time.sleep(0.05)
        return True

    def test_it_waits_while_the_session_runs_and_ends_after_it(self) -> None:
        for how in STARTS:
            for end in ("closing", "gone"):
                with self.subTest(how=how, end=end):
                    self.state.write_text("active\n", encoding="utf-8")
                    self.pid.unlink(missing_ok=True)
                    pid = self.start(how)
                    self.assertTrue(self.running(pid, 0.5), "it ended while the session runs")
                    self.state.write_text(f"{end}\n", encoding="utf-8")
                    self.assertFalse(self.running(pid, 2), "it outlived the session")

    def test_without_a_session_of_logind_it_waits_as_before(self) -> None:
        env = {name: value for name, value in self.env.items() if name != "XDG_SESSION_ID"}
        self.state.write_text("closing\n", encoding="utf-8")
        pid = self.start("parent ends at once", env)
        self.assertTrue(self.running(pid, 0.5))

    def test_reminders_still_start(self) -> None:
        """With an event in a local calendar it goes on to Evolution's daemon, as before."""
        calendar = self.tmp / "home/.local/share/evolution/calendar/system/calendar.ics"
        calendar.parent.mkdir(parents=True)
        calendar.write_text("BEGIN:VEVENT\nEND:VEVENT\n", encoding="utf-8")
        result = subprocess.run(["sh", str(WRAPPER)], env=self.env, capture_output=True, text=True, timeout=10,
                                check=False)
        self.assertIn("evolution-alarm-notify", result.stderr)  # exec of the daemon, not installed here
        self.assertFalse(self.pid.exists(), "it waited")

    def test_otherwise_the_file_of_1x(self) -> None:
        text = WRAPPER.read_text(encoding="utf-8")
        text, functions = re.subn(r"\n# Nothing ends this wait.*?^}\n", "", text, flags=re.MULTILINE | re.DOTALL)
        text, checks = re.subn(r"\n    if session_ended; then\n        exit 0\n    fi", "", text)
        self.assertEqual((functions, checks), (1, 1))
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), OLD_SHA256)
        self.assertTrue(os.access(WRAPPER, os.X_OK))


if __name__ == "__main__":
    unittest.main()
