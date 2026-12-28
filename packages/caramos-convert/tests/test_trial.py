"""The copy of the computer that a rehearsal converts (design 4.6; TC-CONV-18 to TC-CONV-20).

RealTests put a real overlay over the computer that they run on and write as root in the copy. They need a machine that
nobody works on: they run only with CARAMOS_CONVERT_TRIAL=1, which the job of this package on GitHub sets. With it nothing
is left out: where the machine cannot do it, they fail.

None of them changes a setting of the kernel, also not when the copy would let it: another program may live on it.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from collections.abc import Callable
from pathlib import Path

import cuts
import machines  # noqa: F401 (puts src/ on the path)

from caramos_convert import trial
from caramos_convert.trial import Mount

SRC = Path(trial.__file__).resolve().parents[1]
REAL = os.environ.get("CARAMOS_CONVERT_TRIAL") == "1"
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


class BuildTests(unittest.TestCase):
    """build() up to the first mount that fails, with stand-ins for what only root may do."""

    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-build-")))
        self.fails = ""
        self.mounted: list[tuple[str, ...]] = []
        self.done: list[tuple] = []

    def mount(self, *arguments: str) -> None:
        self.mounted.append(arguments)
        if self.fails and arguments[:2] == ("-t", "overlay") and arguments[-1].endswith(f"/copy{self.fails}"):
            raise trial.TrialError("mount says no")

    def build(self, *all_mounts: Mount, homes: tuple[str, ...] = ()) -> trial.Copy:
        def note(name: str) -> Callable[..., None]:
            return lambda *what: self.done.append((name, *what, len(self.mounted)))

        with (unittest.mock.patch.object(trial, "_mounted", lambda: list(all_mounts)),
              unittest.mock.patch.object(trial, "_mount", self.mount), unittest.mock.patch.object(os, "chown"),
              unittest.mock.patch.object(trial, "_read_only", note("read-only")),
              unittest.mock.patch.object(trial, "_own_folders", note("own")),
              unittest.mock.patch.object(trial, "_stand_ins", note("stand-ins"))):
            return trial.build(self.folder, map(Path, homes))

    def overlays(self) -> dict[str, str]:
        return {arguments[-1].partition("/copy")[2] or "/": arguments[3] for arguments in self.mounted if arguments[1] == "overlay"}

    def test_a_file_system_of_the_system_takes_no_overlay(self) -> None:
        """Without it the packages would write into an empty folder, and all would seem to be well."""
        self.fails = "/var"
        with self.assertRaisesRegex(trial.TrialError, "^/var: mount says no$"):
            self.build(Mount(Path("/"), "ext4"), Mount(Path("/var"), "ext4"))
        self.assertEqual([], self.done)

    def test_a_home_of_its_own_takes_no_overlay(self) -> None:
        self.fails = "/mnt"
        copy = self.build(Mount(Path("/"), "ext4"), Mount(Path("/mnt"), "ext4"), homes=("/mnt/an",))
        self.assertEqual([Path("/")], [layer.place for layer in copy.layers])

    def test_a_kind_that_nobody_knows(self) -> None:
        for place in ("/", "/usr", "/var", "/boot", "/var/lib"):
            with self.subTest(place=place), self.assertRaisesRegex(trial.TrialError, f"^{place} is .* vfat"):
                self.build(*{"/": Mount(Path("/"), "ext4"), place: Mount(Path(place), "vfat")}.values())
        self.assertEqual([], self.mounted)

    def test_one_that_only_lies_in_the_system(self) -> None:
        """Of another program, which keeps it there for itself."""
        copy = self.build(Mount(Path("/"), "ext4"), Mount(Path("/var/lib/lxcfs"), "fuse.lxcfs"), Mount(Path("/srv"), "nfs4"))
        self.assertEqual([Path("/")], [layer.place for layer in copy.layers])

    def test_a_file_over_a_file(self) -> None:
        copy = self.build(Mount(Path("/"), "ext4"), Mount(Path("/etc/passwd"), "tmpfs"))
        self.assertEqual([Path("/")], [layer.place for layer in copy.layers])

    def test_an_open_encrypted_home_is_kept_in_memory(self) -> None:
        self.build(Mount(Path("/"), "ext4"), Mount(Path("/home"), "ecryptfs"))
        for place, inside in (("/", False), ("/home", True)):
            for part in ("upperdir", "workdir"):
                self.assertEqual(inside, f"{part}={self.folder}/memory/" in self.overlays()[place], (place, part))
        self.assertIn(("-t", "tmpfs", "-o", "mode=700", "tmpfs", f"{self.folder}/memory"), self.mounted)

    def test_the_real_side_is_locked_before_anything_is_written(self) -> None:
        self.build(Mount(Path("/"), "ext4"), Mount(Path("/var"), "ext4"))
        # The two tmpfs and the two overlays.
        self.assertEqual([("read-only", Path("/"), True, 4), ("read-only", self.folder / "stage", False, 4)], self.done[:2])
        self.assertEqual(["own", "stand-ins"], [what[0] for what in self.done[2:]])

    def test_what_it_asks_of_the_kernel(self) -> None:
        """RealTests show what these do. Here is that none of them goes by accident."""
        for words in (("--propagation", "slave"), ("--pdeathsig", "KILL"), ("--kill-child=KILL",), ("--net",), ("--ipc",), ("--uts",), ("--pid",)):
            self.assertIn(" ".join(words), " ".join(trial.APART))
        for words in ("--mount", "--propagation slave", "--pid", "--kill-child=KILL"):
            self.assertIn(words, " ".join(trial.INTO))
        for name in ("sys_admin", "sys_module", "sys_rawio", "sys_boot", "sys_time", "mknod", "dac_read_search"):
            self.assertIn(name, trial.FORBIDDEN)
        for name in ("proc/sys", "proc/sysrq-trigger", "proc/acpi"):
            self.assertIn(name, trial.READ_ONLY)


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


# What a process does in a namespace of its own, and then waits to be killed. `before` and `after` are Python, around the
# making of the copy.
POLICY = Path("/", trial.POLICY)
INSIDE = """\
import json, os, subprocess, sys
from pathlib import Path
how = json.loads(sys.argv[1])
sys.path.insert(0, how["src"])
from caramos_convert import changes, trial
more = {}
exec(how["before"])
copy = trial.build(Path(how["folder"]), [Path(home) for home in how["homes"]])
exec(how["after"])
done = subprocess.run(copy.command("sh", "-c", how["script"]), env=trial.ENVIRONMENT, capture_output=True, text=True)
found = {str(change.path): change.kind for change in copy.changes() if change.is_one()}
print(json.dumps({"out": done.stdout, "err": done.stderr, "code": done.returncode, "changes": found, "calls": trial.calls(copy.root),
                  "reaches": [copy.reaches(Path(home)) for home in how["homes"]], "more": more}), flush=True)
sys.stdin.read()
"""


@unittest.skipUnless(REAL, "writes as root on this machine: only with CARAMOS_CONVERT_TRIAL=1, where nobody works")
class RealTests(unittest.TestCase):
    """The real / of this machine under the copy."""

    @classmethod
    def setUpClass(cls) -> None:
        if os.geteuid() != 0:
            raise AssertionError("CARAMOS_CONVERT_TRIAL=1 needs root")

    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-home-", dir="/home")))
        self.document = self.home / "thesis.odt"
        self.document.write_text("years", encoding="utf-8")
        self.addCleanup(trial.clean, Path("/"))
        trial.clean(Path("/"))

    def order(self, script: str, *homes: Path, before: str = "", after: str = "") -> list[str]:
        how = {"src": str(SRC), "folder": str(trial.make_folder(Path("/"))), "script": script, "homes": [*map(str, homes)],
               "before": before, "after": after}
        return [*trial.APART, sys.executable, "-IBc", INSIDE, json.dumps(how)]

    def begin(self, script: str, *homes: Path, **around: str) -> tuple[subprocess.Popen, dict]:
        process = subprocess.Popen(self.order(script, *homes, **around), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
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

    def test_a_folder_that_moves(self) -> None:
        """redirect_dir: without it `mv` would copy the whole folder, and a rename() would fail."""
        (self.home / "one").mkdir()
        (self.home / "one/a").write_text("x", encoding="utf-8")
        process, said = self.begin(f"python3 -c \"import os; os.rename('{self.home}/one', '{self.home}/two')\" && cat {self.home}/two/a")
        self.assertEqual("x", said["out"], said["err"])
        changed = {path.removeprefix(f"{self.home}/"): kind for path, kind in said["changes"].items() if path.startswith(f"{self.home}/")}
        self.assertEqual({"one": "removed", "one/a": "removed", "two": "added"}, changed)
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
        # The value that is there already: where this fails nothing has changed. The others are only asked for.
        asked = " ".join(f"/{name}" for name in ("proc/sys/vm/swappiness", *trial.READ_ONLY[1:]))
        process, said = self.begin(
            "mount -t tmpfs x /mnt && echo mounted; mknod /tmp/a b 8 0 && echo made; "
            "same=$(cat /proc/sys/vm/swappiness); echo $same > /proc/sys/vm/swappiness && echo set; "
            f"for name in {asked}; do [ ! -e $name ] || [ ! -w $name ] || echo writable $name; done; "
            "ls /var/cache/caramos-convert; true")
        self.assertEqual("", said["out"])
        self.end(process)

    def test_the_capabilities_are_gone(self) -> None:
        process, said = self.begin("grep Cap /proc/1/status /proc/self/status")
        lines = [line.split() for line in said["out"].splitlines()]
        self.assertEqual(10, len(lines), said)
        for name, value in lines:
            held = [word for word, number in trial.FORBIDDEN.items() if int(value, 16) >> number & 1]
            self.assertEqual([], held, name)
        # It is root for everything that an install needs.
        for number in (0, 1, 3, 6, 7, 18):
            self.assertTrue(int(lines[-3][1], 16) >> number & 1, (number, lines))
        self.end(process)

    def test_no_way_to_the_real_side(self) -> None:
        """I1 of the review: /proc/1/root was the real /, and the real /dev lay in it."""
        device = self.home / "device"
        os.mknod(device, stat.S_IFBLK | 0o666, os.makedev(7, 0))
        process, said = self.begin(
            f"echo x > /proc/1/root{self.home}/escape && echo written; ls -A /proc/1/root; echo x > /proc/1/root/junk && echo written; "
            f"for pid in /proc/[0-9]*; do ls -d $pid/root{self.home} $pid/root/dev/mem 2>/dev/null; done | grep -v ^/proc/self | wc -l; "
            f"python3 -c \"open('{device}', 'rb')\" && echo opened; ischroot && echo a chroot")
        # Each process of the copy sees the home of the copy; the first one of the namespace sees nothing but the copy.
        out = said["out"].splitlines()
        self.assertNotIn("written", out)
        self.assertNotIn("opened", out)
        self.assertEqual("copy", out[0])
        self.assertEqual("a chroot", out[-1], "maintainer scripts and systemctl look for this")
        self.assertIn("PermissionError", said["err"])
        self.assertFalse((self.home / "escape").exists())
        self.end(process)

    def test_the_real_side_is_read_only_around_the_copy(self) -> None:
        """What a path that leads out of the copy would meet, in the process that makes it. The computer itself goes on."""
        after = (
            "import errno, shutil\n"
            f"for place in ('{self.home}', '/etc', '/var/cache', '/run', '/dev/shm'):\n"
            "    try:\n"
            "        open(f'{place}/escape', 'w').close()\n"
            "        more[place] = 'written'\n"
            "    except OSError as error:\n"
            "        more[place] = errno.errorcode[error.errno]\n"
            "more['mounts'] = [line for line in open('/proc/self/mountinfo') if '/caramos-convert/rehearsal' not in line\n"
            "                  and not line.split()[5].startswith('ro')]\n")
        process, said = self.begin(f"echo inside > {self.home}/inside; cat {self.home}/inside", after=after)
        mounts = said["more"].pop("mounts")
        self.assertEqual({"EROFS"}, set(said["more"].values()), said["more"])
        self.assertEqual([], mounts)
        self.assertEqual("inside\n", said["out"], said["err"])
        for place in (self.home, Path("/etc"), Path("/run"), Path("/dev/shm")):
            (place / "caramos-trial").write_text("x", encoding="utf-8")
            (place / "caramos-trial").unlink()
        self.end(process)

    def test_an_absolute_link_on_the_way_of_a_stand_in(self) -> None:
        """Somebody has moved /usr to a bigger disk: seen from outside, the path in the copy ends on the real side."""
        (self.home / "disk").mkdir()
        program = self.home / "disk/update-grub"
        program.write_text("the real one", encoding="utf-8")
        (self.home / "usr").symlink_to(self.home / "disk")
        name = f"{self.home}/usr/update-grub"
        process, said = self.begin(f"{name} -x; ls {self.home}/disk", before=f"trial.STAND_INS['{name}'] = ''")
        self.assertEqual([f"{name} -x"], said["calls"], said)
        self.assertEqual("the real one", program.read_text(encoding="utf-8"))
        self.assertEqual(["update-grub"], os.listdir(self.home / "disk"))
        self.end(process)

    def test_a_stick_that_is_unmounted_is_written(self) -> None:
        """C1 of the review: with a private copy of its mount the file system lived on, and what the person had just saved
        was still in memory when the desktop said that the stick can be pulled."""
        image = self.home / "stick.img"
        place = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-stick-", dir="/media")))
        with open(image, "wb") as file:
            file.truncate(64 << 20)
        subprocess.run(["mkfs.ext4", "-q", "-F", str(image)], check=True)
        loop = subprocess.run(["losetup", "--find", "--show", str(image)], check=True, capture_output=True, text=True).stdout.strip()
        self.addCleanup(subprocess.run, ["losetup", "--detach", loop], check=True)
        subprocess.run(["mount", loop, str(place)], check=True)
        held = Path("/sys/fs/ext4", Path(loop).name)
        try:
            process, _ = self.begin("true")
            (place / "photos").write_bytes(b"holiday" * 100_000)
            self.assertTrue(held.exists())
        finally:
            subprocess.run(["umount", str(place)], check=True)
        end = time.monotonic() + 5
        while held.exists() and time.monotonic() < end:
            time.sleep(0.05)
        self.assertFalse(held.exists(), "the copy still holds the file system")
        # What is on the stick at this moment, read without its file system.
        shown = subprocess.run(["debugfs", "-R", "cat /photos", loop], check=True, capture_output=True).stdout
        self.assertEqual(b"holiday" * 100_000, shown)
        self.end(process)

    def test_the_boot_loader_is_a_stand_in(self) -> None:
        self.assertTrue(Path("/usr/sbin/update-grub").exists(), "this machine has no update-grub")
        before = Path("/usr/sbin/update-grub").read_bytes()
        # The images of Docker have one of their own.
        policy = POLICY.read_bytes() if POLICY.exists() else None
        process, said = self.begin("update-grub -o /tmp/x; /usr/sbin/policy-rc.d; echo $?; dpkg-divert --truename /usr/sbin/update-grub")
        self.assertEqual(["101", "/usr/sbin/update-grub.caramos-convert"], said["out"].split()[-2:])
        self.assertEqual(["/usr/sbin/update-grub -o /tmp/x"], said["calls"])
        self.assertEqual(before, Path("/usr/sbin/update-grub").read_bytes())
        self.assertEqual(policy, POLICY.read_bytes() if POLICY.exists() else None)
        self.end(process)

    def test_a_profile_of_apparmor(self) -> None:
        """pgAdmin's package loads one and fails when that does not work, which it never does in the copy."""
        program = Path("/usr/sbin/apparmor_parser")
        if not program.exists():
            program.write_text("#!/bin/sh\necho Access denied. You need policy admin privileges to manage profiles. >&2\nexit 4\n", encoding="utf-8")
            program.chmod(0o755)
            self.addCleanup(program.unlink)
        process, said = self.begin("apparmor_parser -r /etc/apparmor.d/pgadmin4; echo $?")
        self.assertEqual("0", said["out"].split()[-1], said["err"])
        self.assertEqual([f"{program} -r /etc/apparmor.d/pgadmin4"], said["calls"])
        self.end(process)

    def test_reaches_a_home(self) -> None:
        subprocess.run(["mount", "-t", "ramfs", "x", str(self.home)], check=True)
        self.addCleanup(subprocess.run, ["umount", str(self.home)], check=True)
        process, said = self.begin("true", self.home, Path("/home"))
        self.assertEqual([False, True], said["reaches"])
        self.end(process)

    def test_an_encrypted_home_never_comes_to_the_disk(self) -> None:
        """A tmpfs stands for the open ecryptfs, whose module not every kernel has."""
        subprocess.run(["mount", "-t", "tmpfs", "x", str(self.home)], check=True)
        self.addCleanup(subprocess.run, ["umount", str(self.home)], check=True)
        process, said = self.begin(f"echo in-the-clear > {self.home}/secret", self.home, before="trial.ENCRYPTED = 'tmpfs'",
                                   after="more['uppers'] = {str(layer.place): str(layer.upper) for layer in copy.layers}")
        self.assertEqual("added", said["changes"][f"{self.home}/secret"])
        folder = Path("/") / trial.FOLDER
        self.assertTrue(said["more"]["uppers"][str(self.home)].startswith(f"{folder}/memory/"), said["more"])
        # Seen from the computer, that folder is empty.
        self.assertEqual([], os.listdir(folder / "memory"))
        self.assertEqual("", subprocess.run(["grep", "-rl", "in-the-clear", str(folder)], capture_output=True, text=True).stdout)
        self.end(process)

    def test_what_is_left_in_the_background_ends_with_its_command(self) -> None:
        after = "import time; copy_says = lambda script: subprocess.run(copy.command('sh', '-c', script), env=trial.ENVIRONMENT, capture_output=True, text=True).stdout\n"
        after += "started = time.monotonic(); copy_says('sleep 1000 & true'); more['seconds'] = time.monotonic() - started\n"
        after += "more['codes'] = [subprocess.run(copy.command(*what), env=trial.ENVIRONMENT, capture_output=True).returncode for what in (('sh', '-c', 'exit 7'), ('sh', '-c', 'kill -9 $$'), ('nothing-here',))]"
        process, said = self.begin("ls -d /proc/[0-9]* | wc -l", after=after)
        self.assertLess(said["more"]["seconds"], 20)
        self.assertEqual([7, 137, 127], said["more"]["codes"])
        self.assertLessEqual(int(said["out"]), 5)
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
        """Killed without a word, as by the kernel when the memory is full, while a script in the copy still works."""
        script = ("import subprocess, sys; p = subprocess.Popen(sys.argv[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE); "
                  "p.stdout.readline(); print('stands', flush=True); p.wait()")
        order = self.order("true", after="print('{}', flush=True); subprocess.run(copy.command('sleep', '1000'), env=trial.ENVIRONMENT)")
        with subprocess.Popen([sys.executable, "-c", script, *order], stdout=subprocess.PIPE, text=True) as engine:
            self.assertEqual("stands\n", engine.stdout.readline())
            engine.kill()
        end = time.monotonic() + 10
        while trial._stands(Path("/") / trial.FOLDER) and time.monotonic() < end:
            time.sleep(0.1)
        self.assertTrue(trial.clean(Path("/"), 1))


if __name__ == "__main__":
    unittest.main()
