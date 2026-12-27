"""The two locks of a conversion: caramos-ota's, which keeps its updates away for the whole time, and dpkg's, which only
apt waits for by itself (design 4.6; D-LOCK)."""

from __future__ import annotations

import errno
import fcntl
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
import warnings
from contextlib import redirect_stdout
from pathlib import Path

import cuts
import machines
from harness import PATH

if str(machines.CARAMOS_OTA) not in sys.path:
    sys.path.insert(0, str(machines.CARAMOS_OTA))

from caramos_ota import auto_update, privilege, system_update  # noqa: E402 (caramos-ota of this checkout)
from caramos_ota.constants import EXIT_LOCK, EXIT_OK, LOCK_FILE  # noqa: E402

from caramos_convert import locks  # noqa: E402

FOLDER = "var/lib/caramos-ota"
FRONTEND = "var/lib/dpkg/lock-frontend"
# Another program that installs something: holds the lock and says so, for as long as argv says.
HOLDER = """
import fcntl, sys, time
with open(sys.argv[1], "w") as file:
    fcntl.lockf(file, fcntl.LOCK_EX)
    print(flush=True)
    time.sleep(float(sys.argv[2]))
"""


class LocksCase(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-locks-")))
        self.root = self.tmp / "root"
        (self.root / "var/lib/dpkg").mkdir(parents=True)


class OtaLockTests(LocksCase):
    def setUp(self) -> None:
        super().setUp()
        self.enterContext(warnings.catch_warnings())
        warnings.simplefilter("ignore", ResourceWarning)  # caramos-ota leaves with the lock file open
        self.lock = self.root / LOCK_FILE.relative_to("/")
        for module, name, value in ((privilege, "STATE_DIR", self.lock.parent), (privilege, "LOCK_FILE", self.lock),
                                    (auto_update, "LOCK_FILE", self.lock)):
            self.enterContext(unittest.mock.patch.object(module, name, value))
        self.enterContext(unittest.mock.patch.object(privilege, "log_error"))
        self.enterContext(unittest.mock.patch.object(privilege, "log_info"))

    def check_gets_away(self) -> bool:
        """Whether a check of caramos-ota leaves because of the lock."""
        try:
            with redirect_stdout(io.StringIO()):
                descriptor = privilege.acquire_lock()
        except SystemExit as error:
            self.assertEqual(error.code, EXIT_LOCK)
            return True
        self.addCleanup(setattr, privilege, "_lock_handle", None)
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        return False

    def test_ota_lock_keeps_a_check_away(self) -> None:
        with locks.ota(self.root):
            self.assertTrue(self.check_gets_away())
        self.assertFalse(self.check_gets_away())

    def test_system_update_stays_away(self) -> None:
        """Its timer fires at once when caramos-ota comes to a computer that has been on for 20 minutes."""
        with (unittest.mock.patch.object(system_update, "run_command") as command,
              unittest.mock.patch.object(system_update, "skip_reason", return_value=None),
              unittest.mock.patch.object(system_update, "_update", return_value=EXIT_OK) as update,
              unittest.mock.patch.object(system_update, "log_info")):
            with locks.ota(self.root):
                self.assertEqual(system_update.run(), system_update.EXIT_RETRY)
            command.assert_not_called()
            update.assert_not_called()
            self.assertEqual(system_update.run(), EXIT_OK)

    def test_waits_for_an_update_that_runs(self) -> None:
        self.lock.parent.mkdir(parents=True)
        with self.lock.open("w", encoding="utf-8") as update:
            fcntl.flock(update, fcntl.LOCK_EX)
            started = time.monotonic()
            with self.assertRaisesRegex(TimeoutError, "/var/lib/caramos-ota/lock"), locks.ota(self.root, timeout=1):
                self.fail("two have the lock")
            self.assertGreaterEqual(time.monotonic() - started, 1)
        with locks.ota(self.root, timeout=0):
            pass

    def test_link_in_its_place_is_refused(self) -> None:
        """caramos-ota does not go through a link when it asks for the lock, so one that is held through it keeps no
        system update away."""
        self.lock.parent.mkdir(parents=True)
        for target in ("other", "nothing"):
            self.lock.unlink(missing_ok=True)
            self.lock.symlink_to(self.tmp / target)
            (self.tmp / "other").touch()
            with self.assertRaises(OSError) as raised, locks.ota(self.root, timeout=0):
                self.assertTrue(auto_update.ota_busy(self.lock))
            self.assertEqual(raised.exception.errno, errno.ELOOP)
        self.assertFalse((self.tmp / "nothing").exists())

    def test_folder_as_caramos_ota_makes_it(self) -> None:
        previous = os.umask(0o077)
        try:
            with locks.ota(self.root):
                pass
        finally:
            os.umask(previous)
        self.assertEqual([oct(path.stat().st_mode & 0o777) for path in (self.lock.parent, self.lock)], ["0o755", "0o644"])

    def test_nobody_inherits_it(self) -> None:
        """A server that a package starts would keep the Update Center shut until the computer goes off."""
        with locks.ota(self.root):
            server = subprocess.Popen(["sleep", "30"], close_fds=False)
        try:
            self.assertFalse(self.check_gets_away())
        finally:
            server.kill()
            server.wait()

    def test_undo_removes_the_lock_folder(self) -> None:
        """The computer is a plain Mint again. Also when an earlier run made the folder, before the power went out."""
        with locks.ota(self.root):
            pass
        with locks.ota(self.root):
            locks.remove_ota(self.root)
            self.assertFalse(self.lock.parent.exists())
        locks.remove_ota(self.root)

    def test_undo_leaves_what_was_there(self) -> None:
        """A caramos-ota that was removed and not purged leaves its folder."""
        self.lock.parent.mkdir(parents=True)
        ledger = self.lock.parent / "migrations.json"
        ledger.write_text("{}\n", encoding="utf-8")
        with locks.ota(self.root):
            locks.remove_ota(self.root)
        self.assertEqual(os.listdir(self.lock.parent), ["migrations.json"])
        ledger.unlink()
        self.lock.touch()
        with locks.ota(self.root):
            locks.remove_ota(self.root)
        self.assertEqual(os.listdir(self.lock.parent), ["lock"])


class DpkgLockTests(LocksCase):
    def setUp(self) -> None:
        super().setUp()
        self.record = self.tmp / "record"
        self.program("""\
echo "$DPKG_FRONTEND_LOCKED|$DEBIAN_FRONTEND|$NEEDRESTART_SUSPEND|$LC_ALL|$*" >> "$RECORD"
echo out
echo err >&2
exit 3
""")
        path = {"PATH": f"{self.tmp}/bin:{PATH}", "RECORD": str(self.record), "LANG": "vi_VN.UTF-8"}
        self.enterContext(unittest.mock.patch.dict(os.environ, path))

    def program(self, text: str) -> None:
        """A stand-in for dpkg."""
        path = self.tmp / "bin/dpkg"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!/bin/sh\n{text}", encoding="utf-8")
        path.chmod(0o755)

    def hold(self, seconds: float) -> None:
        other = subprocess.Popen([sys.executable, "-c", HOLDER, self.root / FRONTEND, str(seconds)],
                                 stdout=subprocess.PIPE, text=True)
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        self.addCleanup(other.stdout.close)
        other.stdout.readline()

    def test_dpkg_waits_for_the_lock(self) -> None:
        self.hold(1)
        started = time.monotonic()
        result = locks.dpkg(self.root, ["--configure", "-a"])
        self.assertGreater(time.monotonic() - started, 0.8)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (3, "out\n", "err\n"))
        self.assertEqual(self.record.read_text(encoding="utf-8"),
                         f"1|noninteractive|1|C.UTF-8|--root={self.root} --force-confdef --force-confold --configure -a\n")

    def test_dpkg_gives_up(self) -> None:
        """With dpkg's own exit status for a lock that is taken, and without a dpkg that would go on alone."""
        self.hold(30)
        result = locks.dpkg(self.root, ["--configure", "-a"], timeout=1)
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("lock-frontend", result.stderr)
        # install.py knows by these words that it need not wait for the lock again.
        self.assertRegex(result.stderr, locks.HELD)
        self.assertFalse(self.record.exists())

    def test_the_bar_of_dpkg(self) -> None:
        """apt has no part in it, so dpkg itself says which package is done. One can come twice."""
        self.program("""\
for word in "a: half-configured" "a: installed" "b:amd64: installed" "b:amd64: triggers-pending" "b:amd64: installed" "c: installed"; do
    echo "status: $word" >&"${1#--status-fd=}"
done
""")
        shown: list[int] = []
        locks.dpkg(self.root, ["--configure", "-a"], bar=shown.append, packages=4)
        self.assertEqual(shown, [0, 25, 50, 50, 50, 75, 100])

    def test_lock_is_held_while_dpkg_runs(self) -> None:
        self.program(f"""\
{sys.executable} -c 'import fcntl, sys
try:
    fcntl.lockf(open(sys.argv[1], "w"), fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    print("held", end="")' "${{1#--root=}}/{FRONTEND}"
""")
        self.assertEqual(locks.dpkg(self.root, ["--audit"]).stdout, "held")
        with open(self.root / FRONTEND, "w", encoding="utf-8") as after:
            fcntl.lockf(after, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_server_of_a_package_keeps_nobody_waiting(self) -> None:
        """It has the output of dpkg open for as long as it runs."""
        self.program('sleep 30 &\necho $! > "$RECORD"\n')
        started = time.monotonic()
        locks.dpkg(self.root, ["--configure", "-a"])
        self.assertLess(time.monotonic() - started, 10)
        os.kill(int(self.record.read_text(encoding="utf-8")), 9)

    def test_words_do_not_need_the_disk(self) -> None:
        """With files on a full disk nobody would hear that it is full."""
        self.program("readlink /proc/self/fd/1\nreadlink /proc/$$/fd/2\n")
        said = locks.dpkg(self.root, ["--configure", "-a"]).stdout
        self.assertRegex(said, r"^/memfd:out \(deleted\)\n/memfd:err \(deleted\)\n$")

    def test_log_has_every_word_and_no_password(self) -> None:
        self.program("echo https://lan:secret@example.org/deb\necho 'dpkg: error' >&2\nexit $CODE\n")
        for code, level in (("0", "INFO"), ("1", "ERROR")):
            with unittest.mock.patch.dict(os.environ, CODE=code), self.assertLogs("caramos_convert") as log:
                locks.dpkg(self.root, ["--configure", "-a"])
            self.assertEqual([record.levelname for record in log.records], [level])
            self.assertRegex(log.output[0], rf"--configure -a: {code}\nhttps://example.org/deb\ndpkg: error$")

    def test_real_computer_has_no_root_option(self) -> None:
        with unittest.mock.patch.object(locks, "run") as run, unittest.mock.patch.object(locks, "frontend"):
            locks.dpkg(Path("/"), ["--audit"])
        self.assertEqual(run.call_args.args[0], ["dpkg", "--force-confdef", "--force-confold", "--audit"])


if __name__ == "__main__":
    unittest.main()
