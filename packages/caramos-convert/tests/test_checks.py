"""What speaks against a conversion, and what does not (design 4.6; TC-CONV-06, 09, 12). Every check looks at a computer
in a folder; NetworkManager is a stand-in, and so is the size of the disks."""

from __future__ import annotations

import fcntl
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from aptrepo import APT_3, FOREIGN, LOTUS, MINT, OFFICIAL, PPA, UBUNTU, Machine

from caramos_convert import checks, rehearse, texts
from caramos_convert.checks import MIB, Problem, busy, run_checks
from caramos_convert.view import Simulation

META = "caramos-desktop-cinnamon"


class CheckCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-checks-")
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.machine = Machine(self.tmp).with_caramos()
        self.free(10**12)

    def free(self, room: int, boot: int = 10**12) -> None:
        """The bytes free on the one disk of this computer, and on its /boot. Never those of the computer that tests."""
        disk = mock.patch.object(checks, "_file_system", lambda path: (2, boot) if path.name == "boot" else (1, room))
        disk.start()
        self.addCleanup(disk.stop)

    def problems(self, edition: str = "cinnamon") -> list[Problem]:
        self.machine.publish()
        return run_checks(self.machine.view(), edition, self.machine.root)

    def found(self, edition: str = "cinnamon") -> list[tuple[str, str]]:
        """Code and detail of each problem; whether it stops is the table's."""
        problems = self.problems(edition)
        for problem in problems:
            self.assertEqual(problem.stops, problem.code not in ("foreign-source", "battery", "metered"), problem)
        return [(problem.code, problem.detail) for problem in problems]


class SourceTests(CheckCase):
    def test_nothing_against_a_plain_mint(self) -> None:
        self.assertEqual(self.found(), [])

    def test_the_view_and_the_folder_are_one(self) -> None:
        with self.assertRaises(ValueError):
            run_checks(self.machine.view(), "cinnamon", Path("/"))

    def test_dead_foreign_source(self) -> None:
        """Review Focus 4: somebody's old PPA answers no more. Its name is said, and everything goes on."""
        self.machine.source("old.list", f"deb {FOREIGN} stable main\n")
        self.machine.source("ppa.list", "deb https://ppa.launchpadcontent.net/somebody/tool/ubuntu noble main\n")
        self.assertEqual(sorted(self.found()), [("foreign-source", FOREIGN),
                                                ("foreign-source", "https://ppa.launchpadcontent.net/somebody/tool/ubuntu")])

    def test_dead_own_source_stops(self) -> None:
        """Ours, Mint's and Ubuntu's, also a mirror that the person chose. Not once more in the words of apt, which only
        misses the packages that come from there."""
        mirror = "https://mirror.example.org/linuxmint"
        self.machine.server_gone(LOTUS)
        self.machine.server_gone(MINT)
        self.machine.repositories.clear()
        self.machine.source(OFFICIAL, f"deb {mirror} zena main\ndeb [trusted=yes] {UBUNTU} noble main\n")
        self.machine.source("more.list", f"deb {MINT} zena main\ndeb http://vn.archive.ubuntu.com/ubuntu noble main\n")
        self.assertEqual(sorted(self.found()), sorted(("source", address) for address in (
            mirror, LOTUS, MINT, "http://vn.archive.ubuntu.com/ubuntu")))

    def test_old_lists_do_not_hide_a_dead_source(self) -> None:
        self.assertEqual(self.found(), [])
        self.machine.server_gone(PPA)
        self.machine.repositories.clear()
        self.assertEqual(self.found(), [("source", PPA)])

    def test_offline(self) -> None:
        """One sentence, not one for each source."""
        self.machine.repositories.clear()
        self.machine.net.rename(self.tmp / "away")
        self.machine.net.mkdir()
        self.assertEqual(self.found(), [("offline", "")])

    def test_wrong_clock(self) -> None:
        """It looks like no network, but no cable helps."""
        self.machine.publish()
        for release in self.machine.net.rglob("Release"):
            release.write_text(release.read_text(encoding="utf-8").replace("22 Dec 2026", "22 Dec 2099"), encoding="utf-8")
        self.machine.repositories.clear()
        self.assertEqual(self.found(), [("offline", "clock")])

    def test_source_lines(self) -> None:
        self.machine.write("/etc/apt/sources.list", f"deb {LOTUS} noble main\n\ndeb {PPA} noble main\n")
        self.machine.source("lotus.list", f"deb {LOTUS} noble main\n")
        self.assertEqual(self.found(), [("source-line", "/etc/apt/sources.list:1"), ("source-line", "/etc/apt/sources.list:3")])


class PackageTests(CheckCase):
    def test_removal_stops(self) -> None:
        self.machine.repositories[PPA].add("caramos-branding", "1.7.0", depends="caramos-settings-common (= 1.7.0)",
                                           fields="Conflicts: mine, gdebi\n")
        self.machine.installed("mine")
        self.machine.installed("gdebi")
        self.assertEqual(self.found(), [("removes", "gdebi mine")])
        view = self.machine.view()
        view.allowed_removals = ("gdebi",)
        self.assertEqual(run_checks(view, "cinnamon", self.machine.root), [Problem("removes", "mine", True)])

    @unittest.skipIf(APT_3, "apt 3 finds no way with --ignore-hold here either: its own reasons are shown, not the names")
    def test_held_package_named(self) -> None:
        """apt itself says only "you have held broken packages". One that nobody has to change is no problem."""
        self.machine.repositories[LOTUS].add("fcitx5-lotus", "2", depends="fcitx5 (>= 1), dconf-cli (>= 1)")
        self.machine.installed("fcitx5", "0.5", status="hold ok installed")
        self.machine.installed("dconf-cli", "0.5", status="hold ok installed")
        self.machine.installed("cinnamon", "0.5", status="hold ok installed")
        codes = self.found()
        self.assertEqual([(code, set(detail.split(" "))) for code, detail in codes], [("held", {"fcitx5", "dconf-cli"})])
        self.machine.installed("fcitx5", "1", status="hold ok installed")
        self.machine.installed("dconf-cli", "1", status="hold ok installed")
        self.assertEqual(self.found(), [])

    def test_broken_package_named_not_repaired(self) -> None:
        """Every state in which `dpkg --audit` names a package. Nothing calls `dpkg --configure`."""
        view = self.machine.view()
        for state, fields in (("half-configured", ""), ("unpacked", ""), ("triggers-awaited", "Triggers-Awaited: cinnamon\n"),
                              ("triggers-pending", "Triggers-Pending: x\n"), ("half-installed", "")):
            with self.subTest(state=state):
                self.machine.installed("broken", status=f"install ok {state}", fields=fields)
                self.assertEqual(checks._broken(view.root, view.states(), ""), "broken")
                audit = subprocess.run(["dpkg", f"--admindir={self.machine.root}/var/lib/dpkg", "--audit"], capture_output=True,
                                       text=True, check=True).stdout
                self.assertIn("\n broken ", audit)
        view.work.mkdir()
        before = self.machine.snapshot()
        self.assertEqual(self.found(), [("dpkg-broken", "broken")])
        self.assertEqual(self.machine.snapshot(), before)
        self.machine.installed("broken", status="install reinstreq installed")
        self.assertEqual(checks._broken(view.root, view.states(), ""), "broken")

    def test_missing_dependency_is_broken(self) -> None:
        """Somebody used `dpkg --force-depends`. apt does nothing before `apt --fix-broken install`."""
        self.machine.installed("needy", depends="nothere")
        self.machine.installed("half", status="install ok unpacked")
        self.assertEqual(self.found(), [("dpkg-broken", "half needy")])

    def test_no_checksums_is_not_broken(self) -> None:
        """`dpkg --audit` prints such a package too, but no command would ever let this person go on."""
        self.machine.installed("tool")
        (self.machine.root / "var/lib/dpkg/info/tool.md5sums").unlink()
        self.assertEqual(self.found(), [])

    def test_interrupted_dpkg(self) -> None:
        """Cut at the very end: every package is whole, and yet apt installs nothing before `dpkg --configure -a`."""
        self.machine.write("/var/lib/dpkg/updates/tmp.i", "")
        self.assertEqual(self.found(), [])
        for number, name in enumerate(("cinnamon", "mint-meta-cinnamon", "cinnamon")):
            self.machine.write(f"/var/lib/dpkg/updates/000{number}", (
                f"Package: {name}\nStatus: install ok installed\nMaintainer: x <x@example.org>\nArchitecture: all\n"
                "Version: 1\nDescription: x\n"))
        self.assertEqual(self.found(), [("dpkg-broken", "cinnamon mint-meta-cinnamon")])
        for path in (self.machine.root / "var/lib/dpkg/updates").iterdir():
            path.write_text("", encoding="utf-8")
        self.assertEqual(self.found(), [("dpkg-broken", "dpkg")])

    def test_unreadable_database(self) -> None:
        self.machine.write("/var/lib/dpkg/status", "Package: x\nnonsense\n")
        found = self.found()
        self.assertEqual([code for code, _ in found], ["dpkg-broken"])
        self.assertIn("nonsense", found[0][1])

    def test_no_meta(self) -> None:
        """mint-meta is missing. When it can come, it comes with the others; when a program would go for it, not."""
        self.machine.installed("mint-meta-cinnamon", status="deinstall ok config-files")
        self.assertEqual(self.found(), [])
        self.machine.repositories[MINT].add("mint-meta-cinnamon", "2", depends="cinnamon", fields="Conflicts: mine\n")
        self.machine.installed("mine")
        self.assertEqual(self.found(), [("no-meta", "mint-meta-cinnamon")])
        self.machine.repositories[MINT].stanzas.clear()
        self.assertEqual(self.found(), [("no-meta", "mint-meta-cinnamon")])

    def test_mint_meta_may_take_away_what_mints_upgrade_does(self) -> None:
        """For Task 5, as with every other removal."""
        self.machine.installed("mint-meta-cinnamon", status="deinstall ok config-files")
        self.machine.repositories[MINT].add("mint-meta-cinnamon", "2", depends="cinnamon", fields="Conflicts: gdebi\n")
        self.machine.installed("gdebi")
        self.assertEqual(self.found(), [("no-meta", "mint-meta-cinnamon")])
        view = self.machine.view()
        view.allowed_removals = ("gdebi",)
        self.assertEqual(run_checks(view, "cinnamon"), [])

    def test_missing_mint_meta_is_not_blamed_for_the_rest(self) -> None:
        self.machine.installed("mint-meta-cinnamon", status="deinstall ok config-files")
        self.machine.repositories[PPA].add("caramos-branding", "1.7.0", depends="caramos-settings-common (= 1.7.0)",
                                           fields="Conflicts: mine\n")
        self.machine.installed("mine")
        self.assertEqual(self.found(), [("removes", "mine")])

    def test_solver(self) -> None:
        self.machine.repositories[LOTUS].add("fcitx5-lotus", "2", depends="fcitx5 (>= 9)")
        found = self.found()
        self.assertEqual([code for code, _ in found], ["solver"])
        # apt 2 of Ubuntu 24.04, and apt 3 of 26.04.
        self.assertRegex(found[0][1], r" fcitx5-lotus : Depends: fcitx5 \(>= 9\) but 1 is to be installed"
                                      r"|fcitx5-lotus:amd64=2 Depends fcitx5 \(>= 9\)")

    def test_a_release_that_is_halfway_out(self) -> None:
        """Nothing is wrong with the computer, so it is no `solver`; apt's words stay under Details."""
        self.machine.release_halfway_out()
        for edition in ("cinnamon", "xfce"):
            with self.subTest(edition=edition):
                [(code, words)] = self.found(edition)
                self.assertEqual(code, "not-out-yet")
                self.assertIn("caramos-ota (>= 1.7.0.1~)", words)
                self.assertEqual(texts.problem_details(code, words), words)
        self.machine.repositories[PPA].add("caramos-ota", "1.7.0.1-0caramos1")
        self.assertEqual(self.found(), [])

    def test_a_release_that_is_halfway_out_and_an_older_mint(self) -> None:
        self.machine.with_older_mint("22.1")
        self.machine.release_halfway_out()
        offer, _ = checks.look(self.machine.view(), "cinnamon", "22.1", "xia", timeshift="ready")
        self.assertEqual([problem.code for problem in offer.problems], ["not-out-yet"])

    def test_a_pin_is_no_release_that_comes_out(self) -> None:
        """Every package is there, and this computer is told not to take one: waiting would never end."""
        self.machine.write("/etc/apt/preferences.d/mine", "Package: caramos-ota\nPin: version *\nPin-Priority: -1\n")
        [(code, words)] = self.found()
        self.assertEqual(code, "solver")
        self.assertIn("caramos-ota", words)

    def test_what_the_person_has_to_do_is_said_too(self) -> None:
        self.machine.release_halfway_out()
        self.machine.installed("broken", status="install ok unpacked")
        self.assertIn("dpkg-broken", [code for code, _ in self.found()])

    def test_everything_at_once(self) -> None:
        self.machine.source("old.list", f"deb {FOREIGN} stable main\n")
        self.machine.write("/etc/apt/sources.list", f"deb {LOTUS} noble main\n")
        self.machine.installed("broken", status="install ok unpacked")
        self.machine.installed("mine")
        self.machine.repositories[PPA].add("caramos-branding", "1.7.0", depends="caramos-settings-common (= 1.7.0)",
                                           fields="Conflicts: mine\n")
        self.machine.write("/run/live/x", "")
        self.assertEqual([code for code, _ in self.found()],
                         ["live", "source-line", "dpkg-broken", "foreign-source", "removes"])


class DiskTests(CheckCase):
    """The view itself takes 320 MB on a real Mint."""

    def test_full_disk_is_named_before_anything_is_written(self) -> None:
        """Filled to the last byte by the view, it would be worse than before, and apt would blame a server or itself."""
        self.free(100 * MIB)
        self.assertEqual(self.found(), [("disk", f"/ {1024 * MIB} {100 * MIB}")])
        self.assertEqual(self.machine.requests(), [])
        self.assertFalse(self.machine.view().work.exists())
        # What can be seen without writing is said all the same.
        self.machine.installed("broken", status="install ok unpacked")
        self.machine.write("/run/live/x", "")
        self.assertEqual([code for code, _ in self.found()], ["live", "dpkg-broken", "disk"])
        self.assertFalse(self.machine.view().work.exists())

    def test_full_boot_hides_nothing(self) -> None:
        """Old kernels fill it. The view is not there, so everything else is said too."""
        self.free(10**12, boot=0)
        self.machine.source("old.list", f"deb {FOREIGN} stable main\n")
        self.assertEqual(self.found(), [("foreign-source", FOREIGN), ("disk", f"/boot {32 * MIB} 0")])

    def test_room_for_what_comes(self) -> None:
        self.free(1024 * MIB)
        [(code, detail)] = self.found()
        folder, needed, free = detail.split()
        self.assertEqual((code, folder, int(free)), ("disk", "/", 1024 * MIB))
        # The desktop 20 MiB, fcitx5 10, vlc, copyq, earlyoom and dconf-cli 2 each: test_view has the exact sum. The copy
        # of the rehearsal has the same once, and the databases that are written anew.
        self.assertAlmostEqual(int(needed), 1024 * MIB + 38 * MIB + rehearse.STATE_BYTES, delta=MIB)

    def test_what_the_copy_takes(self) -> None:
        self.machine.write("/boot/initrd.img-6.8.0-51-generic", b"x" * MIB)
        (self.machine.root / "boot/initrd.img").symlink_to("initrd.img-6.8.0-51-generic")
        view = self.machine.view()
        view.prepare(release="22.3")
        view.update()
        self.assertEqual(rehearse.room(view, Simulation(installs=("vlc", "fcitx5"))),
                         (2048 + 10240) * 1024 + MIB + rehearse.STATE_BYTES)
        self.assertEqual(rehearse.room(view, Simulation()), 0)

    def test_what_programs_for_i386_take(self) -> None:
        """Wine and Steam: apt names them `wine32:i386`."""
        ubuntu = self.machine.repositories[UBUNTU]
        ubuntu.add("wine32", kib=2048)
        ubuntu.stanzas["wine32", "1"] = ubuntu.stanzas["wine32", "1"].replace("Architecture: all", "Architecture: i386")
        self.machine.write("/etc/apt/apt.conf.d/98i386", 'APT::Architectures { "amd64"; "i386"; };\n')
        self.machine.publish()
        view = self.machine.view()
        view.prepare(release="22.3")
        view.update()
        self.assertEqual(rehearse.room(view, Simulation(installs=("wine32:i386",))), 2048 * 1024 + rehearse.STATE_BYTES)


class ComputerTests(unittest.TestCase):
    """The checks that look at nothing but files."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-computer-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, path: str, text: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def test_live(self) -> None:
        disk = "/dev/sda2 / ext4 rw 0 0\n"
        stick = "/dev/sdb1 /cdrom iso9660 ro 0 0\n"
        self.assertFalse(checks._live(self.root))
        for mounts, live in ((disk, False), (disk + stick, False), ("/cow / overlay rw 0 0\n", True),
                             ("x\n/cow / aufs rw 0 0\n", True)):
            self.write("proc/mounts", mounts)
            self.assertEqual(checks._live(self.root), live, mounts)
        (self.root / "cdrom/casper").mkdir(parents=True)
        self.write("proc/mounts", disk)
        self.assertFalse(checks._live(self.root))
        self.write("proc/mounts", disk + stick)
        self.assertTrue(checks._live(self.root))
        self.write("proc/mounts", disk)
        (self.root / "run/live").mkdir(parents=True)
        self.assertTrue(checks._live(self.root))

    def disks(self, systems: dict[str, tuple[int, int]]) -> Callable[[Path], tuple[int, int]]:
        """Folder -> number of its file system, free bytes; every other folder is on that of /."""
        return lambda path: systems.get(f"/{path.relative_to(self.root)}", systems["/."])

    def test_room_counts_the_copy(self) -> None:
        """The copy is below /var and goes again before the real one begins: the greater of the two counts."""
        boot = {"/boot": (9, 10**12)}
        with mock.patch.object(checks, "_file_system", self.disks({"/.": (1, 10**12), "/var": (2, 1500 * MIB)} | boot)):
            much, little = Simulation(download_bytes=100 * MIB, disk_bytes=900 * MIB), Simulation(download_bytes=100 * MIB)
            self.assertEqual(checks._too_full(self.root, much, 376 * MIB), [])
            self.assertEqual(checks._too_full(self.root, much, 377 * MIB), [("/var", 1501 * MIB, 1500 * MIB)])
        one = {"/.": (1, 2100 * MIB)} | boot
        with mock.patch.object(checks, "_file_system", self.disks(one)):
            self.assertEqual(checks._too_full(self.root, much, 900 * MIB), [])
            self.assertEqual(checks._too_full(self.root, little, 1000 * MIB), [("/", 2124 * MIB, 2100 * MIB)])

    def full(self, systems: dict[str, tuple[int, int]], download: int, disk: int) -> list[tuple[str, int, int]]:
        with mock.patch.object(checks, "_file_system", self.disks(systems)):
            return checks._too_full(self.root, Simulation(download_bytes=download, disk_bytes=disk))

    def test_disk_on_one_and_on_three_file_systems(self) -> None:
        download, disk = 850 * MIB, 2000 * MIB
        boot = {"/boot": (9, 10**12)}
        one = download + disk + 1024 * MIB
        self.assertEqual(self.full({"/.": (1, one)} | boot, download, disk), [])
        self.assertEqual(self.full({"/.": (1, one - 1)} | boot, download, disk), [("/", one, one - 1)])
        enough = {"/.": (1, 1024 * MIB), "/var": (2, download + 1024 * MIB), "/usr": (3, disk + 1024 * MIB)} | boot
        self.assertEqual(self.full(enough, download, disk), [])
        for folder, (device, free) in list(enough.items())[:3]:
            name = folder.removesuffix(".")
            self.assertEqual(self.full(enough | {folder: (device, free - 1)}, download, disk), [(name, free, free - 1)])
        # /usr is on the disk of /, /var is not.
        two = {"/.": (1, disk + 1024 * MIB - 1), "/var": (2, 0)} | boot
        self.assertEqual(self.full(two, download, disk),
                         [("/", disk + 1024 * MIB, disk + 1024 * MIB - 1), ("/var", download + 1024 * MIB, 0)])
        # More room afterwards is no room for the way there.
        self.assertEqual(self.full({"/.": (1, 1024 * MIB)} | boot, 0, -disk), [])
        self.assertEqual(self.full({"/.": (1, 1024 * MIB - 1)} | boot, 0, -disk), [("/", 1024 * MIB, 1024 * MIB - 1)])

    def test_boot_needs_room_for_initrd(self) -> None:
        for name, size in (("initrd.img-6.8.0-31-generic", 3000), ("initrd.img-6.14.0-37-generic", 5000), ("vmlinuz-6", 9000)):
            self.write(f"boot/{name}", "x" * size)
        need = 32 * MIB + 5000
        self.assertEqual(self.full({"/.": (1, 10**12), "/boot": (2, need)}, 0, 0), [])
        self.assertEqual(self.full({"/.": (1, 10**12), "/boot": (2, need - 1)}, 0, 0), [("/boot", need, need - 1)])
        # Without a partition of its own it needs its part of the one disk.
        self.assertEqual(self.full({"/.": (1, 1024 * MIB)}, 0, 0), [("/", 1024 * MIB + need, 1024 * MIB)])

    def mounted(self, **kinds: str) -> None:
        """What /proc/self/mountinfo says of this computer: `boot="vfat"`; `_` in a name is a /, and `_` alone the root."""
        self.write("proc/self/mountinfo", "".join(
            f"{number} 1 8:{number} / /{name.strip('_').replace('_', '/')} rw,relatime shared:1 - {kind} /dev/sda{number} rw\n"
            for number, (name, kind) in enumerate(kinds.items(), 20)))

    def test_file_system_that_cannot_be_copied(self) -> None:
        """The rehearsal's own rule (trial.py), before the yes and not after the whole download."""
        machine = Machine(self.root / "computer").with_caramos()
        self.root = machine.root
        # Nobody has to look at a computer that says nothing about its disks.
        self.assertEqual(checks._not_copied(self.root), [])
        cases = [({"_": "ext4", "boot": "vfat", "boot_efi": "vfat"}, ["/boot vfat"]),
                 ({"_": "ext4", "boot": "ext4", "boot_efi": "vfat", "proc": "proc", "media_lan_USB": "vfat"}, []),
                 ({"_": "btrfs", "home": "ntfs3", "srv": "nfs4", "var_lib_docker_overlay2": "overlay"}, []),
                 # One line for each file system, whatever lies in it.
                 ({"_": "ext4", "var": "ntfs3", "boot": "vfat"}, ["/boot vfat", "/var ntfs3"])]
        for kinds, found in cases:
            with self.subTest(kinds=kinds):
                self.mounted(**kinds)
                self.assertEqual(checks._not_copied(self.root), found)
        self.mounted(_="ext4", boot="vfat")
        with mock.patch.object(checks, "_too_full", return_value=[]):
            problems = run_checks(machine.view(), "cinnamon")
            self.assertEqual(problems, [Problem("file-system", "/boot vfat", True)])
            # A stick that a system runs from has a / of its own kind, and one sentence is enough.
            self.mounted(_="overlay")
            self.write("proc/mounts", "/cow / overlay rw 0 0\n")
            self.assertEqual([problem.code for problem in run_checks(machine.view(), "cinnamon")], ["live"])

    def test_real_file_system(self) -> None:
        device, free = checks._file_system(self.root / "var/not/there/yet")
        self.assertEqual(device, self.root.stat().st_dev)
        self.assertGreater(free, 0)

    def supply(self, name: str, **files: str) -> None:
        for file, text in files.items():
            self.write(f"sys/class/power_supply/{name}/{file}", f"{text}\n")

    def test_battery(self) -> None:
        self.assertIsNone(checks._battery(self.root))
        self.supply("hidpp_battery_0", type="Battery", scope="Device", status="Discharging", capacity="5")
        self.assertIsNone(checks._battery(self.root))
        self.supply("BAT0", type="Battery", status="Discharging", capacity="37")
        self.supply("AC", type="Mains", online="0")
        self.assertEqual(checks._battery(self.root), 37)
        self.supply("BAT1", type="Battery", scope="System", status="Unknown", capacity="80")
        self.assertEqual(checks._battery(self.root), 58)
        self.supply("AC", type="Mains", online="1")
        self.assertIsNone(checks._battery(self.root))
        # Some computers do not say anything about the cable.
        self.supply("AC", type="Mains", online="0")
        self.supply("BAT0", status="Charging")
        self.assertIsNone(checks._battery(self.root))

    def test_metered(self) -> None:
        program = self.root / "bin/busctl"
        with mock.patch.dict("os.environ", {"PATH": f"{program.parent}:/usr/bin:/bin"}):
            self.write("bin/busctl", "#!/bin/sh\necho 'u 1'\n")
            program.chmod(0o755)
            # No bus in this folder: the one of the computer that runs the test is never asked.
            self.assertFalse(checks._metered(self.root))
            self.write("run/dbus/system_bus_socket", "")
            for answer, metered in (("u 1", True), ("u 3", True), ("u 0", None), ("u 2", False), ("u 4", False), ("", None)):
                self.write("bin/busctl", f"#!/bin/sh\necho \"$*\" > '{self.root}/asked'\necho '{answer}'\n")
                # caramos-upgrade tells the person when nobody knows.
                self.assertEqual((checks.metered(self.root), checks._metered(self.root)), (metered, bool(metered)), answer)
            self.assertEqual((self.root / "asked").read_text(encoding="utf-8"),
                             f"--address=unix:path={self.root}/run/dbus/system_bus_socket --timeout=5 get-property"
                             " org.freedesktop.NetworkManager /org/freedesktop/NetworkManager org.freedesktop.NetworkManager"
                             " Metered\n")
            self.write("bin/busctl", "#!/bin/sh\nexit 1\n")
            self.assertFalse(checks._metered(self.root))

    def test_warnings_reach_the_list(self) -> None:
        machine = Machine(self.root / "computer").with_caramos()
        with (mock.patch.object(checks, "_battery", return_value=49), mock.patch.object(checks, "_metered", return_value=True),
              mock.patch.object(checks, "_too_full", return_value=[("/boot", 20, 10)])):
            self.assertEqual(run_checks(machine.view(), "cinnamon"), [
                Problem("disk", "/boot 20 10", True), Problem("battery", "49", False), Problem("metered", "", False)])
        with mock.patch.object(checks, "_battery", return_value=50), mock.patch.object(checks, "_too_full", return_value=[]):
            self.assertEqual(run_checks(machine.view(), "cinnamon"), [])

    def test_busy(self) -> None:
        self.assertFalse(busy(self.root))
        for name in ("lock", "lock-frontend"):
            self.write(f"var/lib/dpkg/{name}", "")
            self.assertFalse(busy(self.root))
            program = ("import fcntl, sys\nfile = open(sys.argv[1], 'w')\nfcntl.lockf(file, fcntl.LOCK_EX)\n"
                       "print(flush=True)\ninput()")
            path = self.root / "var/lib/dpkg" / name
            with subprocess.Popen([sys.executable, "-c", program, path], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True) as other:
                other.stdout.readline()
                self.assertTrue(busy(self.root))
                other.communicate("\n")
            self.assertFalse(busy(self.root))
        # Asking for it does not take it, and does not let go what this process holds.
        with open(self.root / "var/lib/dpkg/lock", "w", encoding="utf-8") as file:
            fcntl.lockf(file, fcntl.LOCK_EX)
            self.assertFalse(busy(self.root))


if __name__ == "__main__":
    unittest.main()
