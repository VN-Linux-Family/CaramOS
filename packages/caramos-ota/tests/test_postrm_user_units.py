"""caramos-ota's postrm has the user managers of the open sessions read their units again (TC-PKG-09).

The prerm stops the user units (tests/test_prerm_user_units.py), but after the removal each `systemd --user` still held
caramos-sound-level.service in its memory: when PipeWire's PulseAudio server started anew in the same session, the
service started with it and failed every five seconds until the logout. The postrm runs here with a made-up `systemctl`
on PATH, which writes down what it is asked and answers as the real one does; `timeout` is the real one. The postrm's
test for a running systemd (/run/systemd/system) is pointed at a folder of the test, so that the result does not depend
on the computer that runs it. Only `remove` runs the whole script: `purge` deletes files below DPKG_ROOT, which would be
this computer's root, so for `purge` the block alone runs.
"""

from __future__ import annotations

import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POSTRM = ROOT / "debian/postrm"
RUNNING = "/run/systemd/system"

# What `systemctl --no-legend --plain list-units --state=active 'user@*.service'` prints with two sessions open.
TWO_SESSIONS = (
    "user@1000.service loaded active running User Manager for UID 1000\n"
    "user@1001.service loaded active running User Manager for UID 1001\n"
)

FAKE_SYSTEMCTL = """#!/bin/sh
printf '%s\\n' "$*" >> "$CALLS"
case "$*" in
    *list-units*) cat "$UNITS"; exit "${LIST_STATUS:-0}" ;;
    *" reload "*)
        [ -z "$HANGS" ] || sleep 60
        [ -z "$FAILS" ] || { echo "Failed to reload user@1001.service: Unit not loaded." >&2; exit 5; }
        ;;
esac
exit 0
"""


def reload_block() -> str:
    """The postrm's `case` whose only branch is `remove|purge)`."""
    text = POSTRM.read_text(encoding="utf-8")
    parts = text.split('case "$1" in\n    remove|purge)\n')
    if len(parts) != 2:
        raise AssertionError("the postrm has no `remove|purge)` branch of its own")
    body = parts[1].split("\nesac\n")[0]
    return 'set -e\ncase "$1" in\n    remove|purge)\n' + body + "\nesac\n"


class PostrmUserUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="caramos-postrm-user-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        bin_folder = self.folder / "bin"
        bin_folder.mkdir()
        fake = bin_folder / "systemctl"
        fake.write_text(FAKE_SYSTEMCTL, encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.running = self.folder / "run-systemd-system"
        self.running.mkdir()
        self.calls = self.folder / "calls"
        self.units = self.folder / "units"
        self.units.write_text(TWO_SESSIONS, encoding="utf-8")
        self.env = {"PATH": f"{bin_folder}:/usr/bin:/bin", "CALLS": str(self.calls), "UNITS": str(self.units),
                    "HANGS": "", "FAILS": ""}

    def run_text(self, text: str, action: str, **more: str) -> subprocess.CompletedProcess[str]:
        text = text.replace(RUNNING, str(self.running))
        result = subprocess.run(["sh", "-c", text, "sh", action], env={**self.env, **more}, capture_output=True,
                                text=True, check=False, timeout=120)
        self.assertEqual(0, result.returncode, result.stderr)
        return result

    def run_postrm(self, action: str = "remove", **more: str) -> subprocess.CompletedProcess[str]:
        self.assertIn(action, ("remove", "upgrade", "disappear"), "purge deletes files of this computer")
        return self.run_text(POSTRM.read_text(encoding="utf-8"), action, **more)

    def calls_made(self) -> list[str]:
        return self.calls.read_text(encoding="utf-8").splitlines() if self.calls.exists() else []

    def reloads(self) -> list[str]:
        return [line for line in self.calls_made() if " reload " in f" {line} "]

    def test_a_removal_has_every_open_session_read_its_units_again(self) -> None:
        self.run_postrm("remove")
        self.assertEqual(["--quiet --no-block reload user@1000.service user@1001.service"], self.reloads())
        # After the system manager's own daemon-reload, which the script did before.
        calls = self.calls_made()
        self.assertLess(calls.index("daemon-reload"), calls.index(self.reloads()[0]))

    def test_a_purge_too(self) -> None:
        self.run_text(reload_block(), "purge")
        self.assertEqual(["--quiet --no-block reload user@1000.service user@1001.service"], self.reloads())

    def test_never_a_restart_and_never_the_users_own_systemctl(self) -> None:
        # A restart of user@.service would end the session; --user would ask root's own manager, which has none.
        self.run_postrm("remove")
        for line in self.calls_made():
            self.assertNotIn("restart", line)
            self.assertNotIn("--user", line)
            self.assertNotIn("--machine", line)

    def test_not_at_an_upgrade(self) -> None:
        for action in ("upgrade", "disappear"):
            self.calls.unlink(missing_ok=True)
            self.run_postrm(action)
            self.assertEqual([], self.reloads(), action)
        for action in ("upgrade", "failed-upgrade", "abort-install", "abort-upgrade", "deconfigure"):
            self.run_text(reload_block(), action)
            self.assertEqual([], self.reloads(), action)

    def test_nobody_logged_in(self) -> None:
        self.units.write_text("", encoding="utf-8")
        self.run_postrm("remove")
        self.assertEqual([], self.reloads())

    def test_systemd_not_running_or_missing(self) -> None:
        # A chroot, the ISO build, a container: no /run/systemd/system.
        self.running.rmdir()
        self.run_postrm("remove")
        self.assertFalse([line for line in self.calls_made() if "user@" in line])
        self.running.mkdir()
        # systemctl there, its manager not: the listing fails and prints nothing.
        self.units.write_text("", encoding="utf-8")
        self.run_postrm("remove", LIST_STATUS="1")
        self.assertEqual([], self.reloads())
        # No systemctl at all.
        result = subprocess.run(["/bin/sh", "-c", reload_block().replace(RUNNING, str(self.running)), "sh", "remove"],
                                env={**self.env, "PATH": "/nonexistent"}, capture_output=True, text=True, check=False)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_not_in_a_root_of_its_own(self) -> None:
        # piuparts and the tests install into a folder (DPKG_ROOT): the sessions of this computer are not its own.
        self.run_text(reload_block(), "remove", DPKG_ROOT=str(self.folder))
        self.assertFalse(self.calls.exists())

    def test_a_manager_that_refuses_or_does_not_answer(self) -> None:
        # A session that ended between the listing and the reload, or a systemd older than 255 (no reload): no error.
        self.run_postrm("remove", FAILS="1")
        self.assertEqual(1, len(self.reloads()))
        # One that does not answer holds the removal up ten seconds at most.
        started = time.monotonic()
        self.run_postrm("remove", HANGS="1")
        self.assertLess(time.monotonic() - started, 30)


if __name__ == "__main__":
    unittest.main()
