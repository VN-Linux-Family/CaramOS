"""checks.py: every code, on a made-up computer with the real apt. Only the sizes of the disks and the network are
stand-ins."""

from __future__ import annotations

import fcntl
import gzip
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos17 import FOREIGN, MINT, NEW_BASE, NEW_LOTUS, PPA, UBUNTU, Caramos17, Repository

from caramos_convert.checks import MIB
from caramos_convert.view import Simulation, ViewError
from caramos_upgrade import checks, computer, finding, finish, kernel, packages, rehearse, room, sources

GIB = 1024 * MIB


class CheckCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-checks-")))
        self.machine = Caramos17(self.tmp)
        self.disks(10**12)
        self.enterContext(mock.patch.object(rehearse, "UNTRIED", ()))
        # The battery and the network of the computer that tests are no matter here.
        self.enterContext(mock.patch.object(checks.convert_checks, "metered", return_value=False))
        self.enterContext(mock.patch.object(checks.convert_checks, "_battery", return_value=None))

    def disks(self, room: int, boot: int | None = None) -> None:
        """The free bytes of the one disk, and of a /boot of its own."""
        self.enterContext(mock.patch.object(checks.convert_checks, "_file_system", lambda path: (
            (2, boot) if boot is not None and path.name == "boot" else (1, room))))

    def examine(self) -> checks.Found:
        self.machine.publish()
        return checks.examine(self.machine.view(), self.machine.edition)

    def found(self) -> list[tuple[str, str]]:
        result = self.examine()
        for problem in result.problems:
            self.assertEqual(problem.stops, problem.code not in finding.NOTES, problem)
        self.assertEqual(result.stops, any(problem.stops for problem in result.problems))
        return [(problem.code, problem.detail) for problem in result.problems]


class PlainTests(CheckCase):
    def test_nothing_against_a_plain_computer(self) -> None:
        result = self.examine()
        self.assertEqual(result.problems, [])
        self.assertIn("mint-meta-cinnamon", result.simulation.upgrades)
        self.assertIn("caramos-desktop-cinnamon", result.simulation.upgrades)
        self.assertIn(kernel.META, result.simulation.installs)
        self.assertNotIn("linux-generic", result.simulation.installs)
        self.assertEqual(result.simulation.removals, ())
        self.assertGreater(result.simulation.download_bytes, 0)

    def test_nobody_asks_the_script_of_caramos_convert(self) -> None:
        """This package does not have support.sh: every question to it was a line with an error in the terminal and in the log."""
        with mock.patch("caramos_convert.support.ask", side_effect=AssertionError("asked support.sh")):
            self.assertEqual(self.examine().problems, [])

    def test_xfce(self) -> None:
        machine = Caramos17(self.tmp / "xfce", "xfce")
        self.assertEqual(checks.examine(machine.view(), "xfce").problems, [])


class ComputerTests(CheckCase):
    def test_live(self) -> None:
        with mock.patch.object(checks.convert_checks, "_live", return_value=True):
            self.assertEqual(self.found(), [("live", "")])

    def test_file_system(self) -> None:
        with mock.patch.object(checks.convert_checks, "_not_copied", return_value=["/var zfs"]):
            self.assertEqual(self.found(), [("file-system", "/var zfs")])

    def test_cgroup1(self) -> None:
        word = "systemd.unified_cgroup_hierarchy=0"
        grub = self.machine.write("/etc/default/grub", f'# {word}\nGRUB_CMDLINE_LINUX="quiet"\n')
        self.assertEqual(self.found(), [])
        grub.write_text(f'GRUB_CMDLINE_LINUX="quiet {word}"\n', encoding="utf-8")
        self.assertEqual(self.found(), [("cgroup1", word)])
        grub.write_text('GRUB_CMDLINE_LINUX="systemd.unified_cgroup_hierarchy=1"\n', encoding="utf-8")
        self.assertEqual(self.found(), [])
        more = self.machine.write("/etc/default/grub.d/50-lab.cfg", f'GRUB_CMDLINE_LINUX="$GRUB_CMDLINE_LINUX {word}"\n')
        self.assertEqual(self.found(), [("cgroup1", word)])
        more.unlink()
        self.machine.write("/proc/cmdline", f"root=/dev/sda1 {word} quiet\n")
        self.assertEqual(self.found(), [("cgroup1", word)])

    def test_cgroup1_seen_only_by_its_effect(self) -> None:
        with mock.patch.object(checks.homes, "_mounts", return_value={"/sys/fs/cgroup": "tmpfs"}):
            self.assertEqual(computer.cgroup1(self.machine.root), "")
        with mock.patch.object(checks.homes, "_mounts", return_value={"/sys/fs/cgroup": "cgroup2"}):
            self.assertIsNone(computer.cgroup1(self.machine.root))

    def test_veyon_lab(self) -> None:
        """A lab with Veyon 4.11 goes one computer at a time: 2.0 and 1.7 work together in one room (tried on virtual machines).
        Each computer is told so and may go, the pupil's by its administrator."""
        for role in ("teacher", "student"):
            path = self.machine.write(f"/{computer.LAB}", f'{{"backend": "veyon", "role": "{role}"}}')
            self.assertEqual(computer.lab(self.machine.root), role)
        self.assertEqual(self.found(), [("veyon-pupil", "")])
        self.assertFalse(self.examine().stops, "a pupil's computer of a lab with Veyon 4.11 may go")
        path.write_text('{"backend": "veyon", "role": "teacher"}', encoding="utf-8")
        self.assertEqual(self.found(), [("veyon-lab", "")])
        self.assertFalse(self.examine().stops, "the teacher's computer of a lab with Veyon 4.11 may go")
        path.write_text('{"backend": "epoptes", "role": "teacher"}', encoding="utf-8")
        self.assertIsNone(computer.lab(self.machine.root))
        # A file that cannot be read is a pupil's computer, as for caramos-ota, which decides whether it may go: the
        # window says the pupil's words, not "Chưa tới lượt máy này".
        for text in ("[]", "{"):
            path.write_text(text, encoding="utf-8")
            self.assertEqual(computer.lab(self.machine.root), "student", text)
        self.assertEqual(self.found(), [("veyon-pupil", "")])

    def test_epoptes_after_veyon(self) -> None:
        """A teacher's computer with Epoptes that was a pupil's one with Veyon before: the old key makes no pupil of it."""
        self.machine.write(f"/{computer.LAB}", '{"backend": "epoptes", "role": "teacher"}')
        self.machine.write("/etc/veyon/keys/public/room/key", "k")
        self.assertIsNone(computer.lab(self.machine.root))
        self.assertEqual(self.found(), [("epoptes-lab", "teacher")])

    def test_veyon_by_hand(self) -> None:
        # A folder without its key counts too, as for caramos-ota.
        (self.machine.root / "etc/veyon/keys/public/room").mkdir(parents=True)
        self.assertEqual(computer.lab(self.machine.root), "student")
        self.machine.write("/etc/veyon/keys/public/room/key", "k")
        self.assertEqual(computer.lab(self.machine.root), "student")
        self.machine.write("/etc/veyon/keys/private/room/key", "k")
        self.assertEqual(computer.lab(self.machine.root), "teacher")

    def test_epoptes_lab(self) -> None:
        """The archive of the new release does not have it, and the teacher would see no computer any more."""
        path = f"/{computer.LAB}"
        for role in ("teacher", "student"):
            self.machine.write(path, f'{{"backend": "epoptes", "role": "{role}"}}')
            self.assertEqual(self.found(), [("epoptes-lab", role)])
        self.machine.write(path, '{"backend": "epoptes", "role": "visitor"}')
        self.assertEqual(self.found(), [])

    def test_epoptes_by_hand(self) -> None:
        """Its service starts with the computer. The package alone says nothing: it stays when the lab has changed to Veyon
        or the computer has left it, and its link stays when the package goes. That of the teacher brings the students' with
        it, whose service still starts on a computer that is no teacher's any more."""
        root = self.machine.root
        units, wants = root / "usr/lib/systemd/system", root / "etc/systemd/system/multi-user.target.wants"
        wants.mkdir(parents=True)
        self.machine.write("/usr/lib/systemd/system/epoptes-client.service", "[Unit]\n")
        self.assertEqual(self.found(), [])
        (wants / "epoptes-client.service").symlink_to("/usr/lib/systemd/system/epoptes-client.service")
        self.assertEqual(self.found(), [("epoptes-lab", "student")])
        self.machine.write("/usr/lib/systemd/system/epoptes.service", "[Unit]\n")
        self.assertEqual(self.found(), [], "a teacher's computer that has left the lab")
        (wants / "epoptes.service").symlink_to("/usr/lib/systemd/system/epoptes.service")
        self.assertEqual(self.found(), [("epoptes-lab", "teacher")])
        self.machine.write(f"/{computer.LAB}", '{"backend": "veyon", "role": "teacher"}')
        self.assertEqual(self.found(), [("veyon-lab", "")], "changed to Veyon in the lab program")
        (root / computer.LAB).unlink()
        for name in ("epoptes", "epoptes-client"):
            (units / f"{name}.service").unlink()
        self.assertEqual(self.found(), [], "both packages are gone, and their links are not")

    def test_the_old_veyon(self) -> None:
        """App Center's "Veyon 4.7": Ubuntu 24.04's build, held by a pin. 26.04 cannot install it, and apt would leave the
        libraries of 24.04 with it. What else is found is said as it will be once the person has taken the new one."""
        pin = self.machine.write(f"/{computer.VEYON_PIN}", "Package: veyon-service\nPin: version 4.7.5\nPin-Priority: 1001\n")
        self.assertEqual(self.found(), [], "Veyon itself is gone already")
        self.machine.installed("veyon-service", "4.7.5")
        self.machine.new[PPA].add("veyon-service", "4.11.7+caramos1")
        self.assertEqual(self.found(), [("veyon-old", "")])
        lab = self.machine.write(f"/{computer.LAB}", '{"backend": "veyon", "role": "student"}')
        self.assertEqual(self.found(), [("veyon-pupil", ""), ("veyon-old", "")])
        self.assertTrue(self.examine().stops, "Veyon 4.7 stops a pupil's computer too")
        lab.write_text('{"backend": "veyon", "role": "teacher"}', encoding="utf-8")
        result = self.examine()
        self.assertEqual([(problem.code, problem.stops) for problem in result.problems], [("veyon-lab", False), ("veyon-old", True)],
                         "Veyon 4.11 first: the old one still stops the teacher's computer")
        pin.unlink()
        result = self.examine()
        self.assertEqual([problem.code for problem in result.problems], ["veyon-lab"])
        self.assertFalse(result.stops)
        self.assertIn("veyon-service", result.simulation.upgrades)

    def test_homes(self) -> None:
        """An account that its owner could not use after the upgrade either. What only the conversion asks for is no matter."""
        finding = checks.homes.Finding
        found = [finding("lan", checks.homes.FOREIGN_OWNER, "/home/lan/"), finding("minh", checks.homes.NO_ROOM, None),
                 finding("an", checks.homes.UNSEEN, None), finding("an", checks.homes.LINK_OUT, "/home/an/.config")]
        with mock.patch.object(checks.homes, "look", return_value=found):
            self.assertEqual(self.found(), [("home", "lan:foreign-owner:/home/lan/")])

    def test_homes_of_the_computer(self) -> None:
        self.machine.write("/etc/passwd", f"lan:x:{1000 if os.getuid() != 1000 else 1001}:1000::/home/lan:/bin/bash\n")
        self.machine.write("/home/lan/.config/dconf/user", "x")
        self.assertEqual([code for code, _ in self.found()], ["home"])

    def test_modules(self) -> None:
        self.machine.write("/var/lib/dkms/card/1.0/6.8.0-90-generic/x86_64/module/card.ko.zst", "x")
        (self.machine.root / "var/lib/dkms/card/1.0/source").symlink_to("/usr/src/card-1.0")
        self.assertEqual(self.found(), [("dkms", "card/1.0")])
        self.machine.write("/var/lib/dkms/card/1.0/7.3.0-3-generic/x86_64/module/card.ko.zst", "x")
        self.machine.write("/usr/src/card-1.0/dkms.conf", "")
        self.assertEqual(self.found(), [])

    def test_a_driver_that_the_new_kernel_is_too_new_for(self) -> None:
        """Broadcom's: the package is there in the new release, and its installation would end with an error."""
        self.machine.installed("broadcom-sta-dkms", "6.30.223.271-23")
        self.machine.new[UBUNTU].add("broadcom-sta-dkms", "6.30.223.271-29ubuntu1")
        self.assertEqual(self.found(), [("dkms-kernel", "broadcom-sta-dkms")])
        self.machine.new[UBUNTU].add("broadcom-sta-dkms", "6.30.223.271-33")
        self.assertEqual(self.found(), [])

    def test_virtualbox_of_oracle(self) -> None:
        """Its modules lie among those of the kernel, and no package has them. The version for 26.04 builds them at the first
        start: the computer goes up, and the trial run does not ask for them. Without that version it stops, and names the
        program that a person knows."""
        self.machine.write("/proc/sys/kernel/osrelease", "6.8.0-90-generic\n")
        for name in ("vboxdrv", "vboxnetflt", "vboxnetadp"):
            self.machine.write(f"/usr/lib/modules/6.8.0-90-generic/misc/{name}.ko", "x")
        self.machine.installed("virtualbox-7.2", "7.2.24-175303~Ubuntu~noble")
        self.assertIn(("dkms", "virtualbox-7.2"), self.found())
        self.machine.new[UBUNTU].add("virtualbox-7.2", "7.2.24-175303~Ubuntu~resolute")
        # Removed and not purged: dpkg still has a list of it.
        self.machine.installed("virtualbox-7.0", "7.0.20-163906~Ubuntu~noble", status="deinstall ok config-files")
        result = self.examine()
        self.assertEqual(result.problems, [])
        view = self.machine.view()
        view.point_at_target()
        view.update()
        self.assertEqual(finish.Before.of(view, "cinnamon", result.simulation).modules, {})
        # 7.1 does not build for the new kernel. A later one may.
        self.machine.installed("virtualbox-7.2", status="deinstall ok config-files")
        self.machine.installed("virtualbox-7.1", "7.1.18-173720~Ubuntu~noble")
        for version, said in (("7.1.18-173720", [("dkms-kernel", "virtualbox-7.1")]), ("7.1.20-180000", [])):
            self.machine.new[UBUNTU].add("virtualbox-7.1", f"{version}~Ubuntu~resolute")
            self.assertEqual(self.found(), said)

    def test_encrypted_home(self) -> None:
        people = {1000: ("lan", "/home/lan", 1000), 1001: ("minh", "/home/minh", 1001)}
        with mock.patch.object(computer.accounts, "people_at_home", return_value=people), \
                mock.patch.object(checks.homes, "look", return_value=[]), \
                mock.patch.object(checks.homes, "closed", lambda root, user, home: user == "minh"):
            self.assertEqual(self.found(), [("encrypted-home", "minh")])

    def test_nvidia(self) -> None:
        card = self.machine.write("/sys/bus/pci/devices/0000:01:00.0/vendor", "0x10de\n")
        for name, there in (("nvidia-driver-470", True), ("nvidia-dkms-390", True), ("nvidia-driver-470-server", True),
                            ("linux-modules-nvidia-470-generic-hwe-24.04", True), ("nvidia-headless-no-dkms-470", True),
                            ("nvidia-driver-535", False), ("libnvidia-gl-470", False), ("nvidia-settings", False)):
            with self.subTest(name=name):
                states = {name: ("install", "installed")}
                self.assertEqual(computer.nvidia(self.machine.root, states) is not None, there)
                self.assertIsNone(computer.nvidia(self.machine.root, {name: ("deinstall", "config-files")}))
        self.machine.write("/proc/driver/nvidia/version",
                           "NVRM version: NVIDIA UNIX x86_64 Kernel Module  470.256.02  Thu May  2 14:37:44 UTC 2024\n")
        self.assertEqual(self.found(), [("nvidia470", "470")])
        card.write_text("0x8086\n", encoding="utf-8")
        old = {"nvidia-dkms-470": ("install", "installed")}
        self.assertEqual(computer.nvidia(self.machine.root, old), 470)
        # A package that was left over: another driver is at work, or the card is gone.
        self.machine.write("/proc/driver/nvidia/version", "NVRM version: NVIDIA UNIX x86_64 Kernel Module  580.95.05  Tue\n")
        self.assertIsNone(computer.nvidia(self.machine.root, old))
        self.machine.write("/proc/driver/nvidia/version", "")
        self.assertIsNone(computer.nvidia(self.machine.root, old))

    def test_homes_that_nobody_can_look_at(self) -> None:
        """One on a drive that is away, and one of an account that the server of a school knows."""
        me = os.getuid() or 1000
        self.machine.write("/etc/passwd", f"here:x:{me + 1}:1::/home/here:/bin/bash\naway:x:{me + 2}:1::/media/disk/away:/bin/bash\n"
                                          f"scanner:x:{me + 3}:1::/nowhere:/usr/sbin/nologin\nsystem:x:100:1::/nowhere:/bin/sh\n")
        for name in ("here", "minh@school.edu", ".hidden"):
            (self.machine.root / "home" / name).mkdir(parents=True)
            os.chown(self.machine.root / "home" / name, me, -1)
        with mock.patch.object(checks.homes, "look", return_value=[]):
            self.assertEqual(self.found(), [("unseen-home", "away minh@school.edu")])
        # /home/SCHOOL/binh, in a folder of root's.
        with mock.patch.object(computer, "_owner", lambda path: {"minh@school.edu": 0, "binh": 4000}.get(path.name, me + 1)):
            (self.machine.root / "home/minh@school.edu/binh").mkdir()
            self.assertEqual(computer.unseen_homes(self.machine.root), ["away", "binh"])

    def test_the_partition_that_uefi_starts_from(self) -> None:
        """The rehearsal has no disk, so nobody else would notice before the upgrade stops halfway."""
        root = self.machine.root
        line = "31 20 8:1 / /boot/efi {} shared:2 - {} /dev/sda1 {}\n"
        self.assertEqual(self.found(), [], "a computer with BIOS")
        (root / computer.UEFI).mkdir(parents=True)
        self.assertEqual(self.found(), [("efi", "missing")])
        good = line.format("rw,relatime", "vfat", "rw,fmask=0077,errors=remount-ro")
        for text, expected in ((good, []), (line.format("rw", "autofs", "rw") + good, []),
                               (line.format("rw", "autofs", "rw"), [("efi", "missing")]),
                               (line.format("ro,relatime", "vfat", "rw"), [("efi", "read-only")]),
                               (line.format("rw,relatime", "vfat", "ro,errors=remount-ro"), [("efi", "read-only")])):
            self.machine.write("/proc/self/mountinfo", text)
            with self.subTest(text=text), mock.patch.object(checks.convert_checks, "_not_copied", return_value=[]):
                self.assertEqual(self.found(), expected)
        for free, expected in ((20 * MIB - 1, f"{20 * MIB} {20 * MIB - 1}"), (20 * MIB, None)):
            self.machine.write("/proc/self/mountinfo", good)
            with mock.patch.object(checks.convert_checks, "_file_system", lambda path, free=free: (3, free if path.name == "efi" else 10**12)):
                self.assertEqual(computer.efi(root), expected)

    def test_nobody_knows_what_the_network_costs(self) -> None:
        with mock.patch.object(checks.convert_checks, "metered", return_value=None):
            self.assertEqual(self.found(), [("metered-unknown", "")])

    def test_battery_and_metered(self) -> None:
        with mock.patch.object(checks.convert_checks, "_battery", return_value=checks.LOW_BATTERY - 1), \
                mock.patch.object(checks.convert_checks, "metered", return_value=True):
            self.assertEqual(self.found(), [("battery", str(checks.LOW_BATTERY - 1)), ("metered", "")])


class SourceTests(CheckCase):
    def test_our_sources_have_nothing_yet(self) -> None:
        """As the PPA is today. Not once more as packages that are missing."""
        for uri in (PPA, MINT, UBUNTU, NEW_LOTUS):
            with self.subTest(uri=uri):
                machine = Caramos17(self.tmp / uri.split("/")[2])
                shutil.rmtree(machine.new[uri].folder / "dists" / machine.new[uri].suite)
                found = checks.examine(machine.view(), "cinnamon")
                self.assertEqual([(one.code, one.detail, one.stops) for one in found.problems], [("source", uri, True)])

    def test_offline(self) -> None:
        self.machine.publish()
        self.machine.net.rename(self.tmp / "away")
        self.machine.net.mkdir()
        found = checks.examine(self.machine.view(), "cinnamon")
        self.assertEqual([(one.code, one.detail) for one in found.problems], [("offline", "")])

    def test_the_clock_is_behind(self) -> None:
        self.machine.publish()
        for path in self.machine.net.rglob("Release"):
            path.write_text(path.read_text(encoding="utf-8").replace("Dec 2026", "Dec 2199"), encoding="utf-8")
        found = checks.examine(self.machine.view(), "cinnamon")
        self.assertEqual([(one.code, one.detail) for one in found.problems], [("offline", "clock")])

    def test_apt_fails_without_naming_a_source(self) -> None:
        """Another apt has the lists: nothing was read, and that is no yes."""
        self.machine.installed("linux-generic", "6.8")
        self.machine.publish()
        view = self.machine.view()
        view._configure()
        with open(view.work / "lists/lock", "w") as lock:
            fcntl.lockf(lock, fcntl.LOCK_EX)
            [problem] = checks.examine(view, "cinnamon").problems
        self.assertEqual((problem.code, problem.stops), ("lists", True))
        self.assertIn("lock", problem.detail)

    def test_a_source_that_apt_cannot_read(self) -> None:
        """One line of the person's, and not Ubuntu's server or the packages of CaramOS."""
        for text, words in ((f"deb [trusted=yes {FOREIGN} noble main\n", "Malformed"),
                            (f"deb [signed-by=/a.gpg] {UBUNTU} noble main\n", "Conflicting values")):
            with self.subTest(words=words):
                self.machine.source("mine.list", text)
                [(code, detail)] = self.found()
                self.assertEqual(code, "lists")
                self.assertIn(words, detail)

    def test_foreign_source_is_left_out(self) -> None:
        self.machine.source("mine.list", f"deb https://who:secret@{FOREIGN.partition('://')[2]} noble main\n")
        result = self.examine()
        self.assertEqual([(one.code, one.detail) for one in result.problems], [("foreign-src", FOREIGN)])
        self.assertEqual(result.off, [FOREIGN])
        self.assertTrue(result.simulation.upgrades)
        # Not only without its lists: the download and the upgrade read the same sources.
        self.assertNotIn(FOREIGN, self.machine.view().addresses())
        self.assertIn(UBUNTU, self.machine.view().addresses())

    def test_a_source_on_a_disk_that_is_away(self) -> None:
        """With the address that the person gave it, not with ours."""
        address = f"file:{self.tmp}/disk/mine"
        self.machine.source("mine.list", f"deb [trusted=yes] {address} stable main\n")
        result = self.examine()
        self.assertEqual([(one.code, one.detail) for one in result.problems], [("foreign-src", address)])
        self.assertEqual(result.off, [address])
        self.assertNotIn(address, self.machine.view().addresses())

    def mirror(self, *suites: str) -> str:
        """Ubuntu's packages come from another server, as the person has chosen it in Mint's program."""
        self.machine.publish()
        uri, there = "https://mirror.example.vn/ubuntu", self.machine.net / "mirror.example.vn/ubuntu"
        for suite in suites:
            shutil.copytree(self.machine.net / UBUNTU.partition("://")[2] / "dists" / suite, there / "dists" / suite)
        self.machine.source("official-package-repositories.list",
                            f"deb [trusted=yes] {MINT} zena main\n\ndeb [trusted=yes] {uri} noble main\n")
        return uri

    def test_a_mirror_without_the_new_release(self) -> None:
        """Not a source of the person's that the upgrade could do without."""
        uri = self.mirror("noble")
        self.assertEqual(self.found(), [("source", uri)])

    def test_dropped_by_ubuntu_on_a_mirror(self) -> None:
        self.machine.repositories[UBUNTU].add("old-tool")
        self.machine.installed("old-tool")
        self.mirror("noble", "resolute")
        self.machine.read_own_lists()
        self.assertEqual(self.found(), [("dropped", "old-tool")])

    def test_the_old_release_in_the_address(self) -> None:
        for name, suite in (("24.04/prod", "noble"), ("xUbuntu_24.04", "stable")):
            uri = f"{FOREIGN}/{name}"
            with self.subTest(uri=uri):
                self.machine.source("mine.list", f"deb [trusted=yes] {uri} {suite} main\n")
                self.machine.repository(uri, suite)
                expected = [("old-address", uri)] if suite == "stable" else [("foreign-src", uri), ("old-address", uri)]
                self.assertEqual(self.found(), expected)

    def test_begun_by_hand(self) -> None:
        self.machine.source("other.list", f"deb [trusted=yes] {UBUNTU} resolute main\n# deb {MINT} adrien main\n")
        self.assertEqual(self.found(), [("mixed", UBUNTU)])

    def foreign(self, new: bool) -> None:
        self.machine.source("mine.list", f"deb [trusted=yes] {FOREIGN} noble main\n")
        self.machine.repository(FOREIGN, "noble").add("tool")
        if new:
            self.machine.repositories["foreign new"] = Repository(self.machine.net, FOREIGN, "resolute")
            self.machine.repositories["foreign new"].add("tool", "2")
        self.machine.installed("tool")
        self.machine.publish()
        self.machine.read_own_lists()

    def test_foreign_package(self) -> None:
        self.foreign(new=False)
        self.assertEqual(self.found(), [("foreign-src", FOREIGN), ("foreign-pkg", f"{FOREIGN} tool")])

    def test_a_package_that_its_successor_has_in_itself(self) -> None:
        """WineHQ has wine-stable in three packages for 24.04 and in one for 26.04, which says Replaces and Conflicts and no
        Provides. Nothing is lost, and the computer goes up."""
        self.foreign(new=True)
        self.machine.write("/etc/apt/apt.conf.d/98i386", 'APT::Architectures { "amd64"; "i386"; };\n')
        self.machine.write("/var/lib/dpkg/arch", "amd64\ni386\n")
        parts = ("wine-stable-amd64", "wine-stable-i386:i386")
        old = self.machine.repositories[FOREIGN]
        for name in parts:
            plain, _, kind = name.partition(":")
            old.add(plain, fields="Multi-Arch: foreign\n")
            # Repository makes packages for all architectures.
            old.stanzas[plain, "1"] = old.stanzas[plain, "1"].replace("Architecture: all\n", f"Architecture: {kind or 'amd64'}\n")
            self.machine.installed(plain, architecture=kind or "amd64", fields="Multi-Arch: foreign\n")
        self.machine.repositories[FOREIGN].add("wine-stable", depends="wine-stable-amd64, wine-stable-i386")
        self.machine.installed("wine-stable", depends="wine-stable-amd64, wine-stable-i386")
        new = self.machine.repositories["foreign new"]
        takes = "wine-stable-amd64, wine-stable-i386"
        for fields, good in ((f"Conflicts: {takes}\nReplaces: {takes}\n", True), (f"Conflicts: {takes}\n", False)):
            new.stanzas.pop(("wine-stable", "2"), None)
            new.add("wine-stable", "2", fields=fields)
            self.machine.publish()
            self.machine.read_own_lists()
            result = self.examine()
            with self.subTest(fields=fields):
                self.assertEqual(set(result.simulation.removals), set(parts))
                self.assertIn("wine-stable", result.simulation.upgrades)
                self.assertEqual([one.code for one in result.problems], [] if good else ["foreign-pkg", "removes"])

    def test_held_from_a_source_of_the_person(self) -> None:
        """Chrome that somebody keeps at its version: it stays, and the computer goes up. Only when apt finds no way with it
        does the hold have to go."""
        self.foreign(new=True)
        status = self.machine.root / "var/lib/dpkg/status"
        status.write_text(status.read_text(encoding="utf-8").replace(
            "Package: tool\nStatus: install ok installed", "Package: tool\nStatus: hold ok installed"), encoding="utf-8")
        self.assertEqual(self.found(), [("stays", "tool")])
        self.assertFalse(self.examine().stops)
        with mock.patch.object(checks.UpgradeView, "plan", return_value=checks.Simulation(error="no way")):
            self.assertEqual(self.found(), [("held", "tool")])
            # The hold is not the reason while a release comes out: that ends by itself.
            with mock.patch.object(checks.UpgradeView, "not_out_yet", return_value=["caramos-ota"]):
                self.assertEqual(self.found(), [("missing", "caramos-ota")])

    def test_broadcom_under_another_name(self) -> None:
        """Ubuntu 26.04 has Broadcom's driver in another package. With it the computer goes up, without a reason to stop. In a
        version that does not build, or in no source, it stops as before."""
        self.machine.installed("bcmwl-kernel-source", "6.30.223.271+bdcom-0ubuntu11")
        self.machine.write("/var/lib/dpkg/info/bcmwl-kernel-source.list", "/usr/src/bcmwl-6.30.223.271+bdcom/dkms.conf\n")
        folder = self.machine.root / "var/lib/dkms/bcmwl/6.30.223.271+bdcom"
        self.machine.write("/var/lib/dkms/bcmwl/6.30.223.271+bdcom/6.8.0-1-generic/x86_64/module/wl.ko.zst", "")
        (folder / "source").symlink_to("/usr/src/bcmwl-6.30.223.271+bdcom")
        self.assertIn("dkms", [code for code, _ in self.found()])
        self.machine.new[UBUNTU].add("broadcom-sta-dkms", "6.30.223.271-29ubuntu1")
        self.machine.publish()
        self.assertEqual(self.found(), [("dkms-kernel", "bcmwl-kernel-source")])
        self.machine.new[PPA].add("broadcom-sta-dkms", "6.30.223.271-33caramos1")
        self.machine.publish()
        result = self.examine()
        self.assertEqual(result.problems, [])
        self.assertIn("broadcom-sta-dkms", result.simulation.installs)
        self.assertEqual(list(result.simulation.removals), ["bcmwl-kernel-source"])

    def test_a_vendor_with_the_release_in_the_address(self) -> None:
        """pgAdmin's new address answers and has the program: it comes. When it does not answer, the old one stays as it is,
        and the person is told."""
        old = "https://ftp.postgresql.org/pub/pgadmin/pgadmin4/apt/noble"
        new = sources.MOVED[old]
        self.machine.source("pgadmin4.list", f"deb [trusted=yes] {old} pgadmin4 main\n")
        self.machine.repository(old, "pgadmin4").add("pgadmin4", "9.0")
        self.machine.installed("pgadmin4", "9.0")
        self.machine.publish()
        self.machine.read_own_lists()
        result = self.examine()
        self.assertEqual(([(one.code, one.detail) for one in result.problems], result.moved, result.off), ([("old-address", old)], {}, []))
        self.assertFalse(result.stops)
        self.machine.repositories["pgadmin new"] = Repository(self.machine.net, new, "pgadmin4")
        self.machine.repositories["pgadmin new"].add("pgadmin4", "9.1")
        self.machine.publish()
        result = self.examine()
        self.assertEqual(([(one.code, one.detail) for one in result.problems], result.moved, result.off), ([("new-address", old)], {old: new}, []))
        self.assertIn("pgadmin4", result.simulation.upgrades)

    def test_foreign_package_with_a_new_version(self) -> None:
        self.foreign(new=True)
        result = self.examine()
        self.assertEqual(result.problems, [])
        self.assertIn("tool", result.simulation.upgrades)


class PackageTests(CheckCase):
    def test_local_package(self) -> None:
        self.machine.installed("from-a-file")
        self.assertEqual(self.found(), [], "without lists of its own nobody can tell")
        self.machine.publish()
        self.machine.read_own_lists()
        self.assertEqual(self.found(), [("local-pkg", "from-a-file")])

    def test_canons_driver_is_no_file_of_the_persons(self) -> None:
        """Driver Check installed it, and what it needs of the new release comes with it: no other one is to be looked for."""
        for name in ("cndrvcups-common", "cndrvcups-capt", "from-a-file"):
            self.machine.installed(name)
        self.machine.publish()
        self.machine.read_own_lists()
        [(code, names)] = self.found()
        self.assertEqual((code, set(names.split())), ("local-pkg", {"cndrvcups-common", "cndrvcups-capt", "from-a-file"}), "no source has its libraries")
        self.machine.new[UBUNTU].add("caramos-canon-capt-libs", "1.0")
        self.assertEqual(self.found(), [("local-pkg", "from-a-file")])

    def test_dropped_by_ubuntu(self) -> None:
        """A program that the person has asked for gets no more updates. What came with something else goes without a word."""
        for name in ("old-tool", "old-helper"):
            self.machine.repositories[UBUNTU].add(name)
            self.machine.installed(name)
        self.machine.write("/var/lib/apt/extended_states", "Package: old-helper\nArchitecture: amd64\nAuto-Installed: 1\n")
        self.machine.publish()
        self.machine.read_own_lists()
        self.assertEqual(self.found(), [("dropped", "old-tool")])
        # One that goes is named once.
        self.machine.new[MINT].add("cinnamon", "28", fields="Conflicts: old-tool\n")
        self.assertEqual(self.found(), [("removes", "old-tool")])

    def test_a_database_that_is_converted(self) -> None:
        """MySQL 8.4 rewrites the data of 8.0 at its first start, MariaDB 11.8 that of 10.11, and the old one cannot read it any more.
        The person hears of it before, and nothing stops. The programs without a server have no data."""
        def one(name: str, old: str, new: str, **more: str) -> None:
            self.machine.installed(name, old, **more)
            self.machine.new[UBUNTU].add(name, new, fields="Breaks: mysql-server-8.0\nReplaces: mysql-server-8.0\n" if name == "mysql-server" else "")

        one("mysql-client", "8.0", "8.4")
        one("mariadb-client", "1:10.11", "1:11.8")
        self.assertEqual(self.found(), [])
        one("mariadb-server", "1:10.11", "1:11.8")
        self.assertEqual(self.found(), [("mariadb", "")])
        self.machine = Caramos17(self.tmp / "mysql")
        # The person has asked for `mysql-server`, which brought the server of its version.
        self.machine.repositories[UBUNTU].add("mysql-server-8.0", "8.0")
        self.machine.installed("mysql-server-8.0", "8.0")
        self.machine.write("/var/lib/apt/extended_states", "Package: mysql-server-8.0\nArchitecture: amd64\nAuto-Installed: 1\n")
        one("mysql-server", "8.0", "8.4", depends="mysql-server-8.0")
        self.machine.publish()
        self.machine.read_own_lists()
        self.assertEqual(self.found(), [("mysql", "")])
        self.assertFalse(self.examine().stops)

    def test_a_database_that_stays_with_its_old_server(self) -> None:
        """26.04 has no PostgreSQL 16. The one that is here goes on with its data and gets no more updates, until somebody moves the
        data to 18. It must not be among what a person may as well remove: the data would be cut off with it."""
        self.machine.repositories[UBUNTU].add("postgresql-16", "16.16")
        self.machine.installed("postgresql-16", "16.16")
        self.machine.installed("postgresql", "16+257", depends="postgresql-16")
        self.machine.new[UBUNTU].add("postgresql", "18+290")
        self.machine.publish()
        self.machine.read_own_lists()
        self.assertEqual(self.found(), [("dropped", "postgresql-16")], "a server without any data")
        self.machine.write("/etc/postgresql/16/main/postgresql.conf", "port = 5432\n")
        self.machine.write("/etc/postgresql/16/truong/postgresql.conf", "port = 5433\n")
        self.machine.write("/etc/postgresql/14/main/postgresql.conf", "port = 5434\n")
        self.assertEqual(self.found(), [("postgresql", "16 main"), ("postgresql", "16 truong")])
        self.assertFalse(self.examine().stops)

    def test_settings_that_the_new_mysql_refuses(self) -> None:
        """MySQL 8.4 does not start with a setting that it has not got any more, its package fails over it, and so would the
        trial run after the download. The page names every such line at once: the server itself only tells the first."""
        self.machine.repositories[UBUNTU].add("mysql-server-8.0", "8.0")
        self.machine.installed("mysql-server-8.0", "8.0")
        self.machine.write("/var/lib/apt/extended_states", "Package: mysql-server-8.0\nArchitecture: amd64\nAuto-Installed: 1\n")
        self.machine.installed("mysql-server", "8.0", depends="mysql-server-8.0")
        self.machine.new[UBUNTU].add("mysql-server", "8.4", fields="Breaks: mysql-server-8.0\nReplaces: mysql-server-8.0\n")
        self.machine.publish()
        self.machine.read_own_lists()
        main = self.machine.write("/etc/mysql/my.cnf", "!includedir /etc/mysql/conf.d/\n!includedir /etc/mysql/mysql.conf.d/\n")
        path = self.machine.write("/etc/mysql/mysql.conf.d/mysqld.cnf", "[mysqld]\n# expire_logs_days = 10\nloose_expire_logs_days=1\n"
                                  "max_connections=77\n[mysqld-8.0]\nexpire_logs_days=1\n[mysqldump]\nexpire_logs_days\n")
        self.assertEqual(self.found(), [("mysql", "")])
        path.write_text(path.read_text() + "[mysqld]\n\ndefault_authentication_plugin = mysql_native_password  # old PHP\n", encoding="utf-8")
        self.machine.write("/etc/mysql/conf.d/my logs.cnf", "[server]\nexpire-logs-days=3\nskip-character-set-client-handshake\nskip-name-resolve\n")
        self.machine.write("/etc/mysql/conf.d/other.txt", "[mysqld]\nexpire-logs-days=3\n")
        lines = "/etc/mysql/conf.d/my logs.cnf:2 expire-logs-days\n/etc/mysql/conf.d/my logs.cnf:3 skip-character-set-client-handshake\n/etc/mysql/mysql.conf.d/mysqld.cnf:11 default_authentication_plugin"
        self.assertEqual(self.found(), [("mysql", ""), ("mysql-setting", lines)])
        self.assertTrue(self.examine().stops)
        # Only what the server reads: here somebody has a file of their own instead of Ubuntu's folders. The empty lines at its
        # beginning count, for the person goes to that line.
        self.machine.write("/srv/db/own.cnf", "\n\n[mysqld]\nssl = 1\n!include /srv/db/own.cnf\n")
        main.write_text("[client]\nssl\n[mysqld]\n!include /srv/db/own.cnf\nold\n!includedir /srv/none\n", encoding="utf-8")
        self.assertEqual(self.found(), [("mysql", ""), ("mysql-setting", "/srv/db/own.cnf:4 ssl\n/etc/mysql/my.cnf:5 old")])

    def test_settings_that_the_new_mariadb_refuses(self) -> None:
        """MariaDB 11.8 does not start with them either, and its package does not even say so: a dead server after the upgrade, found
        with the packages in a container. MySQL's list is none of its business, and the other way round."""
        self.machine.installed("mariadb-server", "1:10.11")
        self.machine.new[UBUNTU].add("mariadb-server", "1:11.8")
        self.machine.publish()
        self.machine.read_own_lists()
        self.machine.write("/etc/mysql/my.cnf", "[client-server]\n!includedir /etc/mysql/conf.d/\n!includedir /etc/mysql/mariadb.conf.d/\n")
        path = self.machine.write("/etc/mysql/mariadb.conf.d/50-server.cnf", "[mysqld]\n# max_tmp_tables = 10\nloose_max_tmp_tables=1\nexpire_logs_days = 10\n"
                                  "innodb_doublewrite = ON  # as it was\nskip-innodb_doublewrite\noptimizer_switch='mrr=on'\nlarge_pages=1\nloose-innodb_doublewrite=TRUE\n"
                                  "optimizer_adjust_secondary_key_costs=10M\ninnodb_file_format=Barracuda\n[mysqld-10.11]\nmax_tmp_tables=1\n[mariadb-dump]\nold_alter_table\n")
        self.assertEqual(self.found(), [("mariadb", "")])
        self.machine.write("/etc/mysql/conf.d/cũ.cnf", "[mariadb]\nMAX_TMP_TABLES=5\nskip-old-alter-table\n[mariadbd-11.8]\ninnodb-change-buffer-max-size = 25\n")
        path.write_text(path.read_text() + "[server]\ninnodb_doublewrite = 'TRUE'\noptimizer_switch=mrr=on,engine_condition_pushdown=off\n"
                        "optimizer_adjust_secondary_key_costs=fix_card_multiplier\n", encoding="utf-8")
        lines = ["/etc/mysql/conf.d/cũ.cnf:2 MAX_TMP_TABLES", "/etc/mysql/conf.d/cũ.cnf:3 skip-old-alter-table", "/etc/mysql/conf.d/cũ.cnf:5 innodb-change-buffer-max-size",
                 *(f"/etc/mysql/mariadb.conf.d/50-server.cnf:{number} {name}" for number, name in
                   ((17, "innodb_doublewrite"), (18, "optimizer_switch"), (19, "optimizer_adjust_secondary_key_costs")))]
        self.assertEqual(self.found(), [("mariadb", ""), ("mariadb-setting", "\n".join(lines))])
        self.assertTrue(self.examine().stops)

    def test_held(self) -> None:
        self.machine.installed("fcitx5", status="hold ok installed")
        self.assertEqual(self.found(), [("held", "fcitx5"), ("behind", "fcitx5-lotus")])

    def test_held_without_a_new_version(self) -> None:
        self.machine.installed("dconf-cli", "2", status="hold ok installed")
        self.assertEqual(self.found(), [])

    def test_missing(self) -> None:
        self.machine.new[UBUNTU].stanzas.pop((kernel.META, "7.3"))
        self.assertEqual(self.found(), [("missing", kernel.META)])

    def test_the_kernel_of_1x(self) -> None:
        """Its list goes, and NVIDIA's modules come for the new one: also when the person has asked for them by name."""
        old = ("linux-generic-hwe-24.04", "linux-image-generic-hwe-24.04", "linux-modules-nvidia-580-open-generic-hwe-24.04")
        for name in old:
            self.machine.installed(name, "6.17")
            self.machine.new[UBUNTU].add(name, "7.0")
        new = f"linux-modules-nvidia-580-open-{kernel.LIST}"
        self.assertEqual(self.found(), [("missing", new)])
        self.machine.new[UBUNTU].add(new, "7.3")
        result = self.examine()
        self.assertEqual(result.problems, [])
        self.assertEqual(sorted(result.simulation.removals), sorted(old))
        self.assertLessEqual({kernel.META, new}, set(result.simulation.installs))

    def test_the_ppa_is_empty(self) -> None:
        """The first package that is uploaded for resolute makes the suite. dpkg knows our 1.7 packages, and that is no
        offer."""
        self.machine.installed("linux-generic", "6.8")
        self.machine.new[PPA].stanzas.clear()
        [(code, detail)] = self.found()
        self.assertEqual(code, "missing")
        self.assertIn("caramos-desktop-cinnamon", detail.split())

    def test_the_ppa_lacks_the_desktop(self) -> None:
        self.machine.new[PPA].stanzas.pop(("caramos-desktop-cinnamon", "2.0.0"))
        self.assertEqual(self.found(), [("missing", "caramos-desktop-cinnamon")])

    def test_the_ppa_has_the_packages_of_1_7(self) -> None:
        for name in ("caramos-desktop-cinnamon", "caramos-settings-common"):
            self.machine.new[PPA].stanzas.pop((name, "2.0.0"))
            self.machine.new[PPA].add(name, "1.7.0")
        self.assertEqual(self.found(), [("missing", "caramos-desktop-cinnamon caramos-settings-common")])

    def test_a_release_that_is_halfway_out(self) -> None:
        """caramos-desktop is on the PPA some hours before its caramos-ota: at the first release for resolute, when only this
        computer has one, and at every later one. It ends by itself, so nobody is sent to write to us."""
        ppa = self.machine.new[PPA]
        for version in ("2.0.0", "2.0.1"):
            for name in ("caramos-desktop-cinnamon", "caramos-settings-common"):
                ppa.add(name, version, depends=f"caramos-ota (>= {version}~)")
            if version == "2.0.0":
                ppa.stanzas.pop(("caramos-ota", "2.0.0"))
            with self.subTest(version=version):
                self.assertEqual(self.found(), [("missing", "caramos-ota")])
            ppa.add("caramos-ota", version)
            with self.subTest(version=version, out=True):
                self.assertEqual(self.found(), [])

    def test_a_pin_is_no_release_that_comes_out(self) -> None:
        """No waiting helps this computer, so the person is told to write to us."""
        ppa = self.machine.new[PPA]
        for name in ("caramos-desktop-cinnamon", "caramos-settings-common"):
            ppa.add(name, "2.0.0", depends="caramos-ota (>= 2.0.0~)")
        self.machine.write("/etc/apt/preferences.d/mine", "Package: caramos-ota\nPin: version 2*\nPin-Priority: -1\n")
        self.assertIn("solver", [code for code, _ in self.found()])
        self.assertNotIn("missing", [code for code, _ in self.found()])

    def test_mint_is_the_old_one(self) -> None:
        self.machine.new[MINT].stanzas.pop(("base-files", NEW_BASE))
        self.machine.new[MINT].add("base-files", "13ubuntu10mint22.3.1")
        self.assertEqual(self.found(), [("missing", "base-files")])

    def test_nothing_to_upgrade(self) -> None:
        with mock.patch.object(checks.UpgradeView, "plan", return_value=checks.Simulation()):
            self.assertEqual(self.found(), [("solver", "")])

    def test_an_addition_that_is_missing_is_no_reason(self) -> None:
        self.machine.new[MINT].stanzas.pop(("velocitty", "27"))
        self.assertEqual(self.found(), [])

    def test_solver(self) -> None:
        self.machine.new[MINT].add("mint-meta-cinnamon", "28", depends="nowhere")
        [(code, words)] = self.found()
        self.assertEqual(code, "solver")
        self.assertIn("nowhere", words)

    def test_what_apt_says_of_the_coreutils_and_sudo(self) -> None:
        """Only the real repositories bring apt to these words: the list of changes is whole all the same."""
        view = self.machine.view()
        view.point_at_target()
        view.update()
        names, _ = view.wanted("cinnamon")
        plan, real = view.plan(names), view._apt
        for words, good in (("E: Conf Broken coreutils-from-uutils:amd64\nE: Conf Broken sudo-common:amd64\n", True),
                            ("E: Conf Broken sudo-common\nE: Conf Broken cinnamon:amd64\n", False), ("", False)):
            def apt(*args: str, said: str = words) -> subprocess.CompletedProcess:
                done = real(*args)
                return subprocess.CompletedProcess(done.args, 100, done.stdout, said) if "-s" in args else done
            with self.subTest(words=words), mock.patch.object(view, "_apt", apt):
                again = view.plan(names)
                self.assertEqual((bool(again.error), again.upgrades), (not good, plan.upgrades if good else ()))

    def test_an_update_for_a_part_of_the_computers(self) -> None:
        self.machine.write("/etc/apt/apt.conf.d/98phased", 'APT::Machine-ID "0123456789abcdef0123456789abcdef";\n')
        self.machine.installed("tool")
        self.machine.new[UBUNTU].add("tool", "2", fields="Phased-Update-Percentage: 0\n")
        self.assertIn("tool", self.examine().simulation.upgrades)

    def test_nothing_in_the_cache_of_the_computers_own_apt(self) -> None:
        self.machine.installed("from-a-file")
        self.machine.publish()
        self.machine.read_own_lists()
        place = self.machine.root / "var/cache/apt"
        for path in place.glob("*.bin"):
            path.unlink()
        before = sorted(place.rglob("*"))
        self.assertEqual(self.found(), [("local-pkg", "from-a-file")])
        self.assertEqual(sorted(place.rglob("*")), before)

    def test_removes(self) -> None:
        """A package of the person's own, in the way of a new one."""
        for name in ("from-a-file", "libfrom-a-file"):
            self.machine.installed(name)
        self.machine.new[MINT].add("cinnamon", "28", fields="Conflicts: from-a-file, libfrom-a-file\n")
        self.machine.publish()
        self.machine.read_own_lists()
        [(local, _), (code, names)] = self.found()
        self.assertEqual((local, code, set(names.split())), ("local-pkg", "removes", {"from-a-file", "libfrom-a-file"}))

    def test_a_library_that_mint_has_for_one_architecture_alone(self) -> None:
        """GTK 3 of Mint 27, on a computer with Wine or Steam. The version that both have comes, and nothing stays behind."""
        view = self.machine.view()
        self.machine.write("/etc/apt/apt.conf.d/98i386", 'APT::Architectures { "amd64"; "i386"; };\n')
        self.machine.write("/var/lib/dpkg/arch", "amd64\ni386\n")
        kinds = {name: f"Source: gtk+3.0\nArchitecture: {kind}\nMulti-Arch: same\n"
                 for name, kind in (("libgtk", "amd64"), ("libgtk:i386", "i386"), ("libgail", "amd64"))}
        status = self.machine.root / "var/lib/dpkg/status"
        text = status.read_text(encoding="utf-8")
        for name, fields in kinds.items():
            text += (f"Package: {name.partition(':')[0]}\nStatus: install ok installed\nMaintainer: x <x@example.org>\nVersion: 1\n"
                     f"{fields}Description: x\n\n")
        status.write_text(text, encoding="utf-8")
        for name in ("libgtk", "libgtk:i386", "libgail"):
            for end in ("list", "md5sums"):
                self.machine.write(f"/var/lib/dpkg/info/{name if 'i386' in name else f'{name}:amd64'}.{end}", "")
        ubuntu, mint = self.machine.new[UBUNTU], self.machine.new[MINT]
        for source, version in ((ubuntu, "2"), (mint, "2+mint")):
            for name, fields in kinds.items():
                if source is ubuntu or "i386" not in name:
                    plain = name.partition(":")[0]
                    source.add(plain, version, depends=f"libgtk (= {version})" if plain == "libgail" else "")
                    # Repository makes packages for all architectures.
                    source.stanzas[f"{name} {plain}", version] = source.stanzas.pop((plain, version)).replace(
                        "Architecture: all\n", fields.partition("\n")[2])
                    source.components[f"{name} {plain}", version] = "main"
        self.machine.publish()
        result = self.examine()
        self.assertEqual([(one.code, one.detail) for one in result.problems], [])
        self.assertEqual(result.simulation.removals, ())
        names, _ = self.machine.view().wanted("cinnamon")
        self.assertEqual({name for name in names if "=" in name}, {"libgtk=2", "libgtk:i386=2", "libgail=2"})

    def test_removes_what_the_person_has_chosen(self) -> None:
        """Mint and Ubuntu have it, in a version that does not fit. What came with something else goes without a word, and so
        does what has another name now."""
        names = ("tool", "helper", "renamed", "wine32:i386", "libthing")
        for name in names:
            self.machine.installed(name.partition(":")[0], architecture="i386" if ":" in name else "all")
            self.machine.new[UBUNTU].add(name.partition(":")[0], "0.1")
        self.machine.write("/etc/apt/apt.conf.d/98i386", 'APT::Architectures { "amd64"; "i386"; };\n')
        self.machine.write("/var/lib/dpkg/arch", "amd64\ni386\n")
        self.machine.write("/var/lib/apt/extended_states", "Package: helper\nArchitecture: amd64\nAuto-Installed: 1\n\n"
                                                           "Package: tool\nArchitecture: i386\nAuto-Installed: 1\n")
        self.machine.new[UBUNTU].add("new-name", fields="Provides: renamed\nReplaces: renamed (<< 2), other\nConflicts: renamed\n")
        self.machine.new[MINT].add("cinnamon", "28", depends="new-name",
                                   fields="Conflicts: tool, helper, wine32:i386, wine32, libthing\n")
        result = self.examine()
        self.assertEqual(set(result.simulation.removals), set(names))
        self.assertEqual([(one.code, one.detail) for one in result.problems], [("removes", "tool wine32:i386")])

    def test_removes_what_came_with_the_system(self) -> None:
        """On a computer that was installed from a medium apt has no mark for any package of it."""
        for name in ("dmraid", "tool"):
            self.machine.installed(name)
            self.machine.new[UBUNTU].add(name)
        self.machine.new[MINT].add("cinnamon", "28", fields="Conflicts: dmraid, tool\n")
        self.assertEqual({word for code, names in self.found() if code == "removes" for word in names.split()}, {"dmraid", "tool"})
        for text, left in ((b"Package: base\nStatus: x\n\nPackage: dmraid\n", "tool"), (b"", "dmraid tool")):
            data = gzip.compress(text) if text else b"\x1f\x8b broken"
            self.machine.write("/var/log/installer/initial-status.gz", data)
            with self.subTest(left=left):
                self.assertEqual({word for code, names in self.found() if code == "removes" for word in names.split()}, set(left.split()))

    def test_removes_a_program_of_the_menu(self) -> None:
        """It came with the system, and people work with it: Firefox, LibreOffice."""
        self.machine.installed("firefox")
        self.machine.write("/var/lib/dpkg/info/firefox.list", "/usr/share/applications/firefox.desktop\n")
        self.machine.new[UBUNTU].add("firefox")
        self.machine.new[MINT].add("cinnamon", "28", fields="Conflicts: firefox\n")
        self.machine.write("/var/log/installer/initial-status.gz", gzip.compress(b"Package: firefox\n"))
        self.assertEqual(self.found(), [("removes", "firefox")])

    def test_what_mint_takes_away(self) -> None:
        """Its own lists are no surprise, whoever has asked for the package."""
        name = packages.mint.removals("cinnamon")[0]
        self.machine.installed(name)
        result = self.examine()
        self.assertEqual((result.problems, result.simulation.removals), ([], (name,)))

    def test_what_mint_takes_away_and_ours_brings(self) -> None:
        """CaramOS 2 recommends programs that Mint's own upgrade takes away (baobab): those stay."""
        self.machine.installed("baobab")
        self.machine.installed("gnome-calendar")
        for name in ("baobab", "gnome-calendar"):
            self.machine.new[UBUNTU].add(name, "2")
        self.machine.new[PPA].add("caramos-desktop-cinnamon", "2.0.1", recommends="flameshot, baobab (>= 1) | other",
                                  depends="mint-meta-cinnamon (>= 27), caramos-settings-cinnamon, fcitx5-lotus")
        result = self.examine()
        self.assertEqual((result.problems, result.simulation.removals), ([], ("gnome-calendar",)))

    def test_ours_and_mint_s_have_to_stay(self) -> None:
        self.machine.installed("caramos-ky-so")
        self.machine.installed("nemo")
        self.machine.installed("grub2-common")
        ours = ("caramos-ky-so", "nemo", "grub2-common")
        for name in ours:
            self.machine.new[PPA].add(name, "2")
        self.machine.write("/var/lib/apt/extended_states", "".join(
            f"Package: {name}\nArchitecture: amd64\nAuto-Installed: 1\n\n" for name in ours))
        self.machine.new[MINT].add("cinnamon", "28", fields=f"Conflicts: {', '.join(ours)}\n")
        [(code, names)] = self.found()
        self.assertEqual((code, set(names.split())), ("removes", set(ours)))

    def test_the_input_method_is_pinned(self) -> None:
        """No hold of dpkg's, and apt says nothing: fcitx5 stays, and the new Lotus with it."""
        self.machine.write("/etc/apt/preferences.d/mine", "Package: fcitx5\nPin: version 1\nPin-Priority: 1001\n")
        [(code, names)] = self.found()
        self.assertEqual((code, set(names.split())), ("behind", {"fcitx5", "fcitx5-lotus"}))

    def mint_first(self, *names: str) -> None:
        """Packages of ours that Mint has too, as Linux Mint sets apt up: its "upstream" comes before everybody else."""
        self.machine.write("/etc/apt/preferences.d/official-package-repositories.pref",
                           "Package: *\nPin: release o=linuxmint,c=upstream\nPin-Priority: 700\n")
        self.machine.source("official-package-repositories.list", f"deb [trusted=yes] {MINT} zena main upstream\n\ndeb [trusted=yes] {UBUNTU} noble main\n")
        for name in names:
            self.machine.installed(name, "4.18")
            self.machine.new[MINT].add(name, "4.20+mint27", component="upstream")
            self.machine.new[PPA].add(name, "4.20+mint27+caramos1")
        self.machine.publish()

    def test_the_desktop_of_xfce_is_ours(self) -> None:
        """The pin for it comes with the packages of the new release, too late for their own upgrade: a real computer got
        Mint's xfdesktop4, and the rehearsal called it well."""
        ours = ("xfdesktop4", "xfdesktop4-data")
        self.mint_first(*ours)
        self.assertEqual(self.found(), [])
        known = self.machine.view().known(ours)
        self.assertEqual({one.candidate for one in known.values()}, {"4.20+mint27+caramos1"})

    def test_ours_is_passed_over(self) -> None:
        """Nobody has thought of a pin for it."""
        self.mint_first("nemo")
        self.assertEqual(self.found(), [("behind", "nemo")])

    def test_newer_at_mint_than_ours(self) -> None:
        self.mint_first("nemo")
        self.machine.new[MINT].add("nemo", "4.21+mint27", component="upstream")
        self.assertEqual(self.found(), [])

    def test_the_pins_of_the_person_count(self) -> None:
        self.mint_first("xfdesktop4")
        self.machine.write("/etc/apt/preferences.d/mine", "Package: xfdesktop4\nPin: version 4.18*\nPin-Priority: 1001\n")
        self.assertEqual(self.found(), [("behind", "xfdesktop4")])

    def test_a_package_of_ours_that_is_not_there_yet(self) -> None:
        self.machine.installed("caramos-ky-so")
        for name in packages.FOR_THE_WAY:
            self.machine.installed(name)
        self.assertEqual(self.found(), [("behind", "caramos-ky-so")])

    def test_what_the_app_center_makes_here_stays(self) -> None:
        """The small packages of LINE, Tailscale and Waydroid: built on this computer, so no source has them."""
        for name in ("caramos-line", "caramos-tailscale", "caramos-waydroid"):
            self.machine.installed(name)
        result = self.examine()
        self.assertEqual(result.problems, [])
        self.assertEqual(result.simulation.removals, ())

    def test_newer_than_what_the_new_release_has(self) -> None:
        """From a source that somebody has switched off since."""
        self.machine.installed("tool", "5")
        self.machine.new[UBUNTU].add("tool", "4")
        self.machine.installed("same", "4")
        self.machine.new[UBUNTU].add("same", "4")
        self.assertEqual(self.found(), [("stays", "tool")])

    def test_a_newer_one_that_nobody_wants(self) -> None:
        """Mint has its own browser, and Ubuntu's number is higher: that is as it should be."""
        self.machine.write("/etc/apt/preferences.d/mint", "Package: *\nPin: release o=linuxmint\nPin-Priority: 750\n")
        self.machine.installed("browser", "1")
        self.machine.new[MINT].add("browser", "1")
        self.machine.new[UBUNTU].add("browser", "9")
        self.assertEqual(self.found(), [])

    def test_veyon_stays(self) -> None:
        """apt would take it away with its old libraries, because nothing needs it."""
        self.machine.installed("libold")
        self.machine.repositories[UBUNTU].add("libold")
        self.machine.publish()
        self.machine.read_own_lists()
        self.machine.installed("veyon-service", "4.7", depends="libold")
        self.machine.new[UBUNTU].add("veyon-service", "4.9", depends="libnew")
        self.machine.new[UBUNTU].add("libnew", fields="Conflicts: libold\n")
        self.machine.new[MINT].add("cinnamon", "28", depends="libnew")
        result = self.examine()
        self.assertEqual(result.problems, [])
        self.assertIn("veyon-service", result.simulation.upgrades)

    def test_veyon_would_go(self) -> None:
        self.machine.installed("veyon-service", "4.11")
        self.machine.new[MINT].add("cinnamon", "28", fields="Conflicts: veyon-service\n")
        self.assertEqual([code for code, _ in self.found()], ["removes"])

    def test_what_mint_wants_and_does_not_want(self) -> None:
        self.machine.installed("ippusbxd")
        result = self.examine()
        self.assertEqual(result.problems, [])
        self.assertEqual(result.simulation.removals, ("ippusbxd",))
        self.assertIn("os-prober", result.simulation.installs)

    def test_removes_the_boot_loader(self) -> None:
        for name in ("grub-common", "grub-efi-amd64-signed", "grub2-common"):
            self.machine.installed(name)
            self.machine.new[UBUNTU].add(name, "2")
        self.machine.new[MINT].add("cinnamon", "28", fields="Conflicts: grub-efi-amd64-signed\n")
        self.assertEqual(self.found(), [("removes", "grub-efi-amd64-signed")])

    def test_broken(self) -> None:
        self.machine.installed("half", status="install ok half-configured")
        self.assertIn(("dpkg-broken", "half"), self.found())

    def test_unreadable_database(self) -> None:
        view = self.machine.view()
        with mock.patch.object(type(view), "states", side_effect=ViewError("dpkg-query: error")):
            found = checks.examine(view, "cinnamon")
        self.assertEqual([(one.code, one.detail) for one in found.problems], [("dpkg-broken", "dpkg-query: error")])


class EditionTests(CheckCase):
    def test_an_edition_that_nobody_has_tried(self) -> None:
        """The person hears it before the download. It does not stop: a rehearsal is the only way to have it tried."""
        with mock.patch.object(rehearse, "UNTRIED", ("cinnamon",)):
            self.assertEqual(self.found(), [("untried", "Cinnamon")])
        with mock.patch.object(rehearse, "UNTRIED", ("xfce",)):
            self.assertEqual(self.found(), [])


class HookTests(CheckCase):
    def test_no_program_of_the_computer_runs(self) -> None:
        """What /etc/apt/apt.conf.d wants to be started around an install, an upgrade or a new list: a look is none."""
        mark = self.tmp / "ran"
        names = ("AptCli::Hooks::Install", "AptCli::Hooks::Upgrade", "AptCli::Hooks::Search", "APT::Install::Pre-Invoke",
                 "APT::Update::Pre-Invoke", "APT::Update::Post-Invoke", "APT::Update::Post-Invoke-Success", "DPkg::Pre-Invoke",
                 "DPkg::Post-Invoke", "DPkg::Pre-Install-Pkgs")
        self.machine.write("/etc/apt/apt.conf.d/50hooks", "".join(f'{name} {{ "echo {name} >> {mark}"; }};\n' for name in names))
        self.assertEqual(self.found(), [])
        view = self.machine.view()
        view.files(view.wanted("cinnamon")[0])
        self.assertFalse(mark.exists(), mark.read_text(encoding="utf-8") if mark.exists() else "")


class RoomTests(CheckCase):
    def test_too_full_for_the_lists(self) -> None:
        self.disks(10 * MIB)
        self.machine.requests()
        self.assertEqual([code for code, _ in self.found()], ["disk"])
        self.assertEqual(self.machine.requests(), [])

    def test_room_for_the_copy(self) -> None:
        """Without Timeshift the copy of the system has to fit; with it Timeshift sees to its own."""
        self.disks(40 * GIB)
        with mock.patch.object(room, "system_bytes", return_value=50 * GIB):
            [(code, detail)] = self.found()
            self.assertEqual((code, detail.split()[0], detail.split()[2]), ("disk", "/", str(40 * GIB)))
            self.assertGreater(int(detail.split()[1]), 50 * GIB)
            self.timeshift("aaaa")
            self.assertEqual(self.found(), [])

    def timeshift(self, uuid: str, **more: str) -> None:
        """Set up for the disk `uuid`: aaaa is sdb1, bbbb is sda2, and cccc is the system, in an encrypted dm-0 on sda2."""
        machine = self.machine
        machine.write("/usr/bin/timeshift", "")
        machine.write("/etc/timeshift/timeshift.json", json.dumps({"backup_device_uuid": uuid, **more}))
        machine.write("/proc/self/mountinfo", "20 1 252:0 / / rw,relatime shared:1 - ext4 /dev/mapper/mint-root rw\n")
        links = {"disk/by-uuid/aaaa": "../../sdb1", "disk/by-uuid/bbbb": "../../sda2", "disk/by-uuid/cccc": "../../dm-0",
                 "mapper/mint-root": "../dm-0"}
        for name, target in links.items():
            machine.write(f"/dev/{os.path.basename(target)}", "")
            link = machine.root / "dev" / name
            link.parent.mkdir(parents=True, exist_ok=True)
            if not link.is_symlink():
                link.symlink_to(target)
        (machine.root / "sys/class/block/dm-0/slaves/sda2").mkdir(parents=True, exist_ok=True)

    def test_timeshift_on_the_disk_of_the_system(self) -> None:
        self.disks(40 * GIB)
        with mock.patch.object(room, "system_bytes", return_value=50 * GIB), \
                mock.patch.object(room, "_used", return_value=50 * GIB):
            for uuid, more, codes in (("cccc", {}, ["disk"]), ("bbbb", {}, ["disk"]), ("not-here", {}, ["disk"]), ("aaaa", {}, []),
                                      ("cccc", {"btrfs_mode": "true"}, ["disk"]), ("cccc", {"btrfs_mode": "false"}, ["disk"])):
                with self.subTest(uuid=uuid, more=more):
                    self.timeshift(uuid, **more)
                    self.assertEqual([code for code, _ in self.found()], codes)
            (self.machine.root / "timeshift/snapshots").mkdir(parents=True)
            self.assertEqual([code for code, _ in self.found()], ["disk"])
            self.machine.write("/timeshift/snapshots/2026-12-01_10-00-01/info.json", "{}")
            self.assertEqual(self.found(), [])

    def test_a_copy_that_was_cut(self) -> None:
        """The next one goes on with it, so what it has is not asked for once more."""
        root = self.machine.root
        self.machine.write("/usr/share/big", "")
        (root / "usr/share/big").write_bytes(b"x" * 2 * MIB)
        whole = room.copy_bytes(root, False, Simulation())
        self.machine.write("/var/lib/caramos-upgrade/before-2.0.new/root/usr/share/big", "")
        (root / "var/lib/caramos-upgrade/before-2.0.new/root/usr/share/big").write_bytes(b"x" * 2 * MIB)
        self.assertLess(room.copy_bytes(root, False, Simulation()), whole - 2 * MIB + 2**16)

    def test_the_first_copy_of_timeshift(self) -> None:
        """It takes more than ours: Flatpak and snap programs, and all that the upgrade has downloaded."""
        root = self.machine.root
        self.timeshift("cccc")
        size = room.system_bytes(root)
        for name in ("var/lib/flatpak/a", "var/lib/snapd/b", "var/cache/caramos-upgrade/archives/c.deb", "var/lib/docker/d", "home/e"):
            self.machine.write(f"/{name}", "")
            (root / name).write_bytes(b"x" * MIB)
        plan = Simulation(download_bytes=5 * MIB)
        self.assertLess(room.copy_bytes(root, False, plan) - size, MIB)
        self.assertEqual((room.copy_bytes(root, True, plan) - size) // MIB, 3 + 5)

    def test_the_next_copy_of_timeshift(self) -> None:
        """It takes only what is new, and the files that were downloaded are that each time."""
        root, plan = self.machine.root, Simulation(download_bytes=5 * MIB)
        self.machine.write("/timeshift/snapshots/2026-12-01_10-00-01/info.json", "{}")
        # A snapshot of btrfs keeps the old files that the upgrade replaces: they need their room beside the new ones.
        for uuid, more, size in (("cccc", {}, 5 * MIB), ("aaaa", {}, 0), ("cccc", {"btrfs_mode": "true"}, 7 * MIB)):
            with self.subTest(uuid=uuid, more=more), mock.patch.object(room, "system_bytes", return_value=7 * MIB):
                self.timeshift(uuid, **more)
                self.assertEqual(room.copy_bytes(root, True, plan), size)

    def test_nobody_knows_how_much_room_the_copy_takes(self) -> None:
        self.machine.program("du", "#!/bin/sh\nexit 1\n")
        with mock.patch.dict("os.environ", {"PATH": f"{self.tmp}/bin:{os.environ['PATH']}"}):
            self.assertEqual(self.found(), [("unmeasured", "")])

    def test_what_needs_room(self) -> None:
        plan = Simulation(download_bytes=3 * GIB, disk_bytes=2 * GIB)
        # The last two are the kernel and the initrd of the way back.
        boot = (30 + 2 * 175 * 12 // 10 + 30 + 175) * MIB
        every = {"root": 1, "usr": 2, "var": 3, "boot": 4}
        for rehearsal, copy, var in ((5 * GIB, 0, 8 * GIB), (GIB, 7 * GIB, 10 * GIB)):
            for free, expected in ((0, [("/", room.SPARE, 0), ("/usr", 2 * GIB, 0), ("/var", var, 0), ("/boot", boot, 0)]),
                                   (10**12, [])):
                with self.subTest(copy=copy, free=free), mock.patch.object(
                        checks.convert_checks, "_file_system", lambda path, free=free: (every[path.name], free)):
                    self.assertEqual(room.too_full(self.machine.root, plan, rehearsal, copy), expected)
        # On one disk: the greater of the two, and not their sum.
        self.disks(0)
        self.assertEqual(room.too_full(self.machine.root, plan, 20 * GIB, 0), [("/", room.SPARE + 23 * GIB, 0)])
        self.assertEqual(room.too_full(self.machine.root, plan, GIB, 7 * GIB), [("/", room.SPARE + 12 * GIB + boot, 0)])

    def test_boot_when_the_way_back_is_made(self) -> None:
        """The room is looked at once more after that. Its kernel and initrd are there by then."""
        plan, big = Simulation(), {"root": 1, "usr": 1, "var": 1, "boot": 4}
        with mock.patch.object(checks.convert_checks, "_file_system", lambda path: (big[path.name], 10**12 if big[path.name] == 1 else 0)):
            [(_, before, _)] = room.too_full(self.machine.root, plan, 0, 0)
            self.machine.write("/boot/caramos-before/initrd.img", "")
            [(_, after, _)] = room.too_full(self.machine.root, plan, 0, 0)
        self.assertEqual(before - after, (30 + 175) * MIB)

    def test_more_than_the_packages_say(self) -> None:
        """A whole upgrade took 8.4 GB on a real computer where its packages say 7.6 GB."""
        with mock.patch.object(room.rehearse, "room", return_value=7587792813), \
                mock.patch.object(room, "too_full", return_value=[]) as asked:
            self.found()
        self.assertGreater(asked.call_args.args[2], 8417841152)

    def test_boot(self) -> None:
        self.disks(10**12, boot=210 * MIB)
        self.assertEqual(self.found(), [("boot", f"{655 * MIB} {210 * MIB}")])
        # That of the virtual machine: at the worst moment its /boot had 216 MB more than before.
        with open(self.machine.write("/boot/initrd.img-6.14.0-1-generic", b""), "wb") as file:
            file.truncate(82546605)
        [(code, detail)] = self.found()
        self.assertEqual(code, "boot")
        self.assertGreater(int(detail.split()[0]), 216_000_000)
        self.disks(10**12, boot=350 * MIB)
        self.assertEqual(self.found(), [])

    def test_the_copy_leaves_out(self) -> None:
        root = self.tmp / "small"
        for name in ("usr/a", "home/b", "var/lib/docker/c", "var/lib/dpkg/d"):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(b"x" * MIB)
        self.assertEqual(room.system_bytes(root) // MIB, 2)


if __name__ == "__main__":
    unittest.main()
