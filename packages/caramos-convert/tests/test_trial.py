"""The copy of the computer that a rehearsal converts (design 4.6; TC-CONV-18 to TC-CONV-20).

RealTests put a real overlay over the computer that they run on and write as root in the copy. They need a machine that
nobody works on: they run only with CARAMOS_CONVERT_TRIAL=1 and as root, which the job of this package on GitHub has.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

import cuts
import machines  # noqa: F401 (puts src/ on the path)

from caramos_convert import trial
from caramos_convert.trial import Mount

SRC = Path(trial.__file__).resolve().parents[1]
REAL = os.environ.get("CARAMOS_CONVERT_TRIAL") == "1" and os.geteuid() == 0
MOUNTINFO = r"""
22 1 8:2 / / rw,relatime shared:1 - ext4 /dev/sda2 rw
23 22 0:20 / /proc rw - proc proc rw
24 22 8:1 / /boot/efi rw - vfat /dev/sda1 rw
25 22 8:3 / /home rw - ext4 /dev/sda3 rw
26 25 0:40 / /home/an rw - ecryptfs /home/.ecryptfs/an/.Private rw
27 22 0:41 / /run rw - tmpfs tmpfs rw
28 22 8:4 / /mnt/data rw - ext4 /dev/sdb1 rw
29 22 0:50 / /mnt/nas rw - cifs //nas/x rw
30 22 8:5 / /var/lib rw - xfs /dev/sda5 rw
31 30 0:60 / /var/lib/docker/overlay2/x/merged rw - overlay overlay rw
32 22 8:6 / /srv/a\040b rw - ext4 /dev/sda6 rw
33 22 8:7 / /srv/a:b rw - ext4 /dev/sda7 rw
34 22 7:1 / /snap/x/1 ro - squashfs /dev/loop1 ro
35 25 0:70 / /home/binh rw - fuse.gocryptfs x rw
"""


class MountTests(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.mounts = trial.mounts(MOUNTINFO.strip())

    def places(self, *homes: str) -> list[str]:
        return [str(mount.place) for mount in trial.wanted(self.mounts, map(Path, homes))]

    def test_the_system_and_the_homes(self) -> None:
        self.assertEqual(["/", "/home", "/home/an", "/var/lib", "/srv/a b"], self.places("/home/an", "/home/binh"))

    def test_a_home_on_a_disk_of_its_own(self) -> None:
        self.assertNotIn("/mnt/data", self.places("/home/an"))
        self.assertIn("/mnt/data", self.places("/mnt/data/an"))
        self.assertNotIn("/mnt/nas", self.places("/mnt/nas/an"))

    def test_the_last_mount_at_a_place_counts(self) -> None:
        self.assertEqual([Mount(Path("/home"), "tmpfs")],
                         trial.mounts("1 0 8:1 / /home rw - ext4 a rw\n2 1 0:9 / /home rw shared:2 - tmpfs b rw"))

    def test_what_holds_a_path(self) -> None:
        self.assertEqual(Path("/home/an"), trial.holds(self.mounts, Path("/home/an/.config")).place)
        self.assertEqual(Path("/home"), trial.holds(self.mounts, Path("/home/ann")).place)


class CleanTests(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-trial-")))

    def test_the_folder_goes_and_what_a_link_shows_stays(self) -> None:
        outside = self.root / "home/an"
        outside.mkdir(parents=True)
        (outside / "thesis.odt").write_text("years", encoding="utf-8")
        folder = trial.make_folder(self.root)
        self.assertEqual(0o700, folder.stat().st_mode & 0o7777)
        (folder / "0/upper").mkdir(parents=True)
        (folder / "0/upper/home").symlink_to(self.root / "home")
        self.assertTrue(trial.clean(self.root))
        self.assertFalse(folder.exists())
        self.assertEqual("years", (outside / "thesis.odt").read_text(encoding="utf-8"))
        self.assertTrue(trial.clean(self.root))

    def test_a_link_in_its_place_is_not_followed(self) -> None:
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "a").touch()
        (self.root / trial.FOLDER).parent.mkdir(parents=True)
        (self.root / trial.FOLDER).symlink_to(outside)
        self.assertTrue(trial.clean(self.root))
        self.assertTrue((outside / "a").exists())
        self.assertFalse(os.path.lexists(self.root / trial.FOLDER))

    def test_nothing_goes_while_the_copy_stands(self) -> None:
        folder = trial.make_folder(self.root)
        with unittest.mock.patch.object(trial, "_stands", return_value=True):
            self.assertFalse(trial.clean(self.root, 0.2))
        self.assertTrue(folder.exists())


# What a process does in a namespace of its own, and then waits to be killed.
INSIDE = """\
import json, os, subprocess, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from caramos_convert import changes, trial
copy = trial.build(Path(sys.argv[2]), [Path(home) for home in sys.argv[4:]])
done = subprocess.run(copy.command("sh", "-c", sys.argv[3]), env=trial.ENVIRONMENT, capture_output=True, text=True)
found = {str(change.path): change.kind for change in copy.changes() if change.is_one()}
print(json.dumps({"out": done.stdout, "err": done.stderr, "code": done.returncode, "changes": found, "calls": trial.calls(copy.root),
                  "reaches": [copy.reaches(Path(home)) for home in sys.argv[4:]]}), flush=True)
sys.stdin.read()
"""


@unittest.skipUnless(REAL, "needs root on a machine that nobody works on: CARAMOS_CONVERT_TRIAL=1")
class RealTests(unittest.TestCase):
    """The real / of this machine under the copy."""

    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-home-", dir="/home")))
        self.document = self.home / "thesis.odt"
        self.document.write_text("years", encoding="utf-8")
        self.addCleanup(trial.clean, Path("/"))
        trial.clean(Path("/"))

    def begin(self, script: str, *homes: Path) -> tuple[subprocess.Popen, dict]:
        folder = trial.make_folder(Path("/"))
        command = [*trial.APART, sys.executable, "-IBc", INSIDE, str(SRC), str(folder), script, *map(str, homes)]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(process.wait)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.kill)
        line = process.stdout.readline()
        self.assertTrue(line, "the copy was not made, see above")
        return process, json.loads(line)

    def end(self, process: subprocess.Popen) -> None:
        process.stdin.close()
        self.assertEqual(0, process.wait(20))
        self.assertTrue(trial.clean(Path("/")))
        self.assertFalse((Path("/") / trial.FOLDER).exists())

    def test_what_is_written_stays_in_the_copy(self) -> None:
        process, said = self.begin(f"echo lost > {self.document}; rm /etc/hostname; echo new > /etc/caramos-trial; id -u")
        self.assertEqual(("0\n", 0), (said["out"], said["code"]), said["err"])
        self.assertEqual({str(self.document): "changed", "/etc/hostname": "removed", "/etc/caramos-trial": "added"},
                         {path: said["changes"].get(path) for path in (str(self.document), "/etc/hostname", "/etc/caramos-trial")})
        self.assertEqual("years", self.document.read_text(encoding="utf-8"))
        self.assertTrue(Path("/etc/hostname").exists())
        self.assertFalse(Path("/etc/caramos-trial").exists())
        self.end(process)

    def test_network_is_off(self) -> None:
        # Nor the sockets of the host, which need no network: the system bus, and one that has a name and no file.
        with socket.socket(socket.AF_UNIX) as server:
            server.bind("\0caramos-convert-trial")
            server.listen()
            process, said = self.begin(
                "cat /proc/net/dev | grep -v '|' | cut -d: -f1; ls /run /dev; ls -d /run/systemd/system /run/dbus; "
                "python3 -c \"import socket; socket.socket(socket.AF_UNIX).connect('\\0caramos-convert-trial')\"")
        self.assertEqual(["lo"], said["out"].split()[:1])
        for name in ("systemd", "dbus", "sda", "loop0", "mem", "kmsg"):
            self.assertNotIn(name, said["out"].split())
        self.assertIn("ConnectionRefusedError", said["err"])
        self.end(process)

    def test_root_of_the_copy_does_not_reach_the_kernel(self) -> None:
        process, said = self.begin(
            "mount -t tmpfs x /mnt && echo mounted; mknod /tmp/a b 8 0 && echo made; echo 1 > /proc/sys/vm/swappiness && echo set; "
            "ls /var/cache/caramos-convert; true")
        self.assertEqual("", said["out"])
        self.end(process)

    def test_the_boot_loader_is_a_stand_in(self) -> None:
        self.assertTrue(Path("/usr/sbin/update-grub").exists(), "this machine has no update-grub")
        before = Path("/usr/sbin/update-grub").read_bytes()
        process, said = self.begin("update-grub -o /tmp/x; /usr/sbin/policy-rc.d; echo $?")
        self.assertEqual("101", said["out"].split()[-1])
        self.assertEqual(["/usr/sbin/update-grub -o /tmp/x"], said["calls"])
        self.assertEqual(before, Path("/usr/sbin/update-grub").read_bytes())
        self.end(process)

    def test_reaches_a_home(self) -> None:
        subprocess.run(["mount", "-t", "ramfs", "x", str(self.home)], check=True)
        self.addCleanup(subprocess.run, ["umount", str(self.home)], check=True)
        process, said = self.begin("true", self.home, Path("/home"))
        self.assertEqual([False, True], said["reaches"])
        self.end(process)

    def test_clean_keeps_the_real_side(self) -> None:
        """While the copy stands nothing is deleted; once it is killed, only the copy goes."""
        process, _ = self.begin(f"echo lost > {self.document}")
        self.assertFalse(trial.clean(Path("/"), 0.5))
        self.assertTrue((Path("/") / trial.FOLDER).exists())
        os.kill(process.pid, signal.SIGKILL)
        process.wait(20)
        self.assertTrue(trial.clean(Path("/")))
        self.assertFalse((Path("/") / trial.FOLDER).exists())
        self.assertEqual("years", self.document.read_text(encoding="utf-8"))

    def test_the_namespace_ends_with_the_engine(self) -> None:
        """Killed without a word, as by the kernel when the memory is full."""
        script = ("import subprocess, sys; p = subprocess.Popen(sys.argv[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE); "
                  "p.stdout.readline(); print('stands', flush=True); p.wait()")
        folder = trial.make_folder(Path("/"))
        command = [*trial.APART, sys.executable, "-IBc", INSIDE, str(SRC), str(folder), "sleep 1000 & true"]
        with subprocess.Popen([sys.executable, "-c", script, *command], stdout=subprocess.PIPE, text=True) as engine:
            self.assertEqual("stands\n", engine.stdout.readline())
            engine.kill()
        end = time.monotonic() + 10
        while trial._stands(folder) and time.monotonic() < end:
            time.sleep(0.1)
        self.assertTrue(trial.clean(Path("/"), 1))


if __name__ == "__main__":
    unittest.main()
