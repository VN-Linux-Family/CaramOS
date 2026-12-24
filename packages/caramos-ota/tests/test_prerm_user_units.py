"""caramos-ota's prerm stops the user units of the sessions that are open, at a removal (vm-cin1, finding 3).

After `apt purge` with a session open, caramos-ota-notices.timer of that session ran on and its service failed with
203/EXEC until the logout: the prerm stopped the system timers only. caramos-sound-level.service, which a login starts
as well and whose Restart= has no end, would try its program again and again. The block runs here with a made-up
`systemctl` on PATH, which writes down what it is asked and answers as the real one does; `timeout` is the real one.
"""

from __future__ import annotations

import re
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRERM = ROOT / "debian/prerm"
USER_UNITS = ROOT / "usr/lib/systemd/user"
FIRST = "        # The user units that a login starts, in each session that is open:"

# What `systemctl --no-legend --plain list-units --state=active 'user@*.service'` prints with two sessions open.
TWO_SESSIONS = (
    "user@1000.service loaded active running User Manager for UID 1000\n"
    "user@1001.service loaded active running User Manager for UID 1001\n"
)

FAKE_SYSTEMCTL = """#!/bin/sh
printf '%s\\n' "$*" >> "$CALLS"
case "$*" in
    *list-units*) cat "$UNITS"; exit "${LIST_STATUS:-0}" ;;
esac
case "$*" in
    *"--machine=$HANGS@"*) sleep 60 ;;
    *"--machine=$FAILS@"*) echo "Failed to connect to bus: No such file or directory" >&2; exit 1 ;;
esac
exit 0
"""


def block() -> str:
    """The prerm lines from the comment that starts the block to the `fi` that ends it."""
    lines = PRERM.read_text(encoding="utf-8").splitlines()
    start = next(index for index, line in enumerate(lines) if line.startswith(FIRST))
    end = next(index for index in range(start + 1, len(lines)) if lines[index] == "        fi")
    return "set -e\n" + "\n".join(lines[start:end + 1]) + "\n"


class PrermUserUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="caramos-prerm-user-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        bin_folder = self.folder / "bin"
        bin_folder.mkdir()
        fake = bin_folder / "systemctl"
        fake.write_text(FAKE_SYSTEMCTL, encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.calls = self.folder / "calls"
        self.units = self.folder / "units"
        self.units.write_text(TWO_SESSIONS, encoding="utf-8")
        self.env = {"PATH": f"{bin_folder}:/usr/bin:/bin", "CALLS": str(self.calls), "UNITS": str(self.units),
                    "HANGS": "", "FAILS": ""}

    def run_block(self, action: str = "remove", **more: str) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(["sh", "-c", block(), "sh", action], env={**self.env, **more}, capture_output=True,
                                text=True, check=False, timeout=120)
        self.assertEqual(0, result.returncode, result.stderr)
        return result

    def stops(self) -> list[str]:
        lines = self.calls.read_text(encoding="utf-8").splitlines() if self.calls.exists() else []
        return [line for line in lines if " stop " in f" {line} "]

    def test_every_unit_that_a_login_starts_is_named(self) -> None:
        # The other services have no [Install] section: a timer, a path or a program starts them, and they end.
        units = [path for path in USER_UNITS.iterdir() if path.is_file()]
        started = sorted(path.name for path in units if "[Install]" in path.read_text(encoding="utf-8").splitlines())
        self.assertLessEqual({path.name for path in units if path.suffix in (".timer", ".path")}, set(started))
        self.assertEqual(["caramos-sound-level.service"], [name for name in started if name.endswith(".service")])
        self.assertEqual(6, len(started))
        self.run_block()
        self.assertEqual(2, len(self.stops()))
        for line in self.stops():
            self.assertEqual(started, sorted(line.partition(" stop ")[2].split()))
        # What the others have that go on trying: a new one needs a look here.
        restarting = [path.name for path in units if "\nRestart=" in path.read_text(encoding="utf-8")]
        self.assertEqual(["caramos-sound-level.service"], restarting)

    def test_each_open_session_without_waiting(self) -> None:
        self.run_block()
        stops = self.stops()
        self.assertEqual(2, len(stops))
        for uid, line in zip((1000, 1001), stops):
            self.assertTrue(line.startswith(f"--quiet --user --machine={uid}@ --no-block stop "), line)

    def test_nobody_logged_in_or_no_systemd(self) -> None:
        self.units.write_text("", encoding="utf-8")
        self.run_block()
        self.assertEqual([], self.stops())
        # No systemd running: systemctl fails and prints nothing.
        self.run_block(LIST_STATUS="1")
        self.assertEqual([], self.stops())
        # No systemctl at all.
        result = subprocess.run(["/bin/sh", "-c", block(), "sh", "remove"], env={**self.env, "PATH": "/nonexistent"},
                                capture_output=True, text=True, check=False)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_manager_that_fails_or_does_not_answer(self) -> None:
        # The first one refuses, the second does not answer: the removal goes on, after ten seconds at most.
        started = time.monotonic()
        self.run_block(FAILS="1000", HANGS="1001")
        self.assertLess(time.monotonic() - started, 30)
        self.assertEqual(2, len(self.stops()))

    def test_not_in_a_root_of_its_own(self) -> None:
        # piuparts and the tests install into a folder (DPKG_ROOT): the sessions of this computer are not its own.
        self.run_block(DPKG_ROOT=str(self.folder))
        self.assertFalse(self.calls.exists())

    def test_only_at_a_removal(self) -> None:
        # An upgrade keeps the files, and the timers go on: the block is in the branch of remove and deconfigure, as
        # the stop of the system timers. `deconfigure` keeps them too, and only a login starts user units again.
        self.run_block("deconfigure")
        self.assertFalse(self.calls.exists())
        before = PRERM.read_text(encoding="utf-8").split(FIRST)[0].splitlines()
        labels = [line for line in before if re.fullmatch(r"    [a-z|-]+\)", line)]
        self.assertEqual("    remove|deconfigure)", labels[-1])
        self.assertNotIn("esac", "\n".join(before[before.index(labels[-1]):]))


if __name__ == "__main__":
    unittest.main()
