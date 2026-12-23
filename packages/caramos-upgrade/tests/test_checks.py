"""checks.py: every code, on a made-up computer with the real apt. Only the sizes of the disks and the network are
stand-ins."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos17 import FOREIGN, MINT, NEW_BASE, NEW_LOTUS, PPA, UBUNTU, Caramos17, Repository

from caramos_convert.checks import MIB
from caramos_convert.view import ViewError
from caramos_upgrade import checks

GIB = 1024 * MIB


class CheckCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-checks-")))
        self.machine = Caramos17(self.tmp)
        self.disks(10**12)
        # The battery and the network of the computer that tests are no matter here.
        self.enterContext(mock.patch.object(checks.base, "_metered", return_value=False))
        self.enterContext(mock.patch.object(checks.base, "_battery", return_value=None))

    def disks(self, room: int, boot: int | None = None) -> None:
        """The free bytes of the one disk, and of a /boot of its own."""
        self.enterContext(mock.patch.object(checks.base, "_file_system", lambda path: (
            (2, boot) if boot is not None and path.name == "boot" else (1, room))))

    def examine(self) -> checks.Found:
        self.machine.publish()
        return checks.examine(self.machine.view(), self.machine.edition)

    def found(self) -> list[tuple[str, str]]:
        result = self.examine()
        for problem in result.problems:
            self.assertEqual(problem.stops, problem.code not in checks.NOTES, problem)
        self.assertEqual(result.stops, any(problem.stops for problem in result.problems))
        return [(problem.code, problem.detail) for problem in result.problems]


class PlainTests(CheckCase):
    def test_nothing_against_a_plain_computer(self) -> None:
        result = self.examine()
        self.assertEqual(result.problems, [])
        self.assertIn("mint-meta-cinnamon", result.simulation.upgrades)
        self.assertIn("caramos-desktop-cinnamon", result.simulation.upgrades)
        self.assertIn("linux-generic", result.simulation.installs)
        self.assertEqual(result.simulation.removals, ())
        self.assertGreater(result.simulation.download_bytes, 0)

    def test_xfce(self) -> None:
        machine = Caramos17(self.tmp / "xfce", "xfce")
        self.assertEqual(checks.examine(machine.view(), "xfce").problems, [])


class ComputerTests(CheckCase):
    def test_live(self) -> None:
        with mock.patch.object(checks.base, "_live", return_value=True):
            self.assertEqual(self.found(), [("live", "")])

    def test_file_system(self) -> None:
        with mock.patch.object(checks.base, "_not_copied", return_value=["/var zfs"]):
            self.assertEqual(self.found(), [("file-system", "/var zfs")])

    def test_cgroup1(self) -> None:
        word = "systemd.unified_cgroup_hierarchy=0"
        grub = self.machine.write("/etc/default/grub", f'# {word}\nGRUB_CMDLINE_LINUX="quiet"\n')
        self.assertEqual(self.found(), [])
        grub.write_text(f'GRUB_CMDLINE_LINUX="quiet {word}"\n', encoding="utf-8")
        self.assertEqual(self.found(), [("cgroup1", word)])
        grub.write_text('GRUB_CMDLINE_LINUX="systemd.unified_cgroup_hierarchy=1"\n', encoding="utf-8")
        self.assertEqual(self.found(), [])
        self.machine.write("/proc/cmdline", f"root=/dev/sda1 {word} quiet\n")
        self.assertEqual(self.found(), [("cgroup1", word)])

    def test_cgroup1_seen_only_by_its_effect(self) -> None:
        with mock.patch.object(checks.homes, "_mounts", return_value={"/sys/fs/cgroup": "tmpfs"}):
            self.assertEqual(checks._cgroup1(self.machine.root), "")
        with mock.patch.object(checks.homes, "_mounts", return_value={"/sys/fs/cgroup": "cgroup2"}):
            self.assertIsNone(checks._cgroup1(self.machine.root))

    def test_veyon_lab(self) -> None:
        for role in ("teacher", "student"):
            path = self.machine.write(f"/{checks.LAB}", f'{{"backend": "veyon", "role": "{role}"}}')
            self.assertEqual(checks._lab(self.machine.root), role)
        self.assertEqual(self.found(), [("veyon-lab", "student")])
        for text in ('{"backend": "epoptes", "role": "teacher"}', "[]", "{"):
            path.write_text(text, encoding="utf-8")
            self.assertIsNone(checks._lab(self.machine.root), text)

    def test_veyon_by_hand(self) -> None:
        self.machine.write("/etc/veyon/keys/public/room/key", "k")
        self.assertEqual(checks._lab(self.machine.root), "student")
        self.machine.write("/etc/veyon/keys/private/room/key", "k")
        self.assertEqual(checks._lab(self.machine.root), "teacher")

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
        self.machine.write("/var/lib/dkms/card/1.0/7.0.0-3-generic/x86_64/module/card.ko.zst", "x")
        self.machine.write("/usr/src/card-1.0/dkms.conf", "")
        self.assertEqual(self.found(), [])

    def test_encrypted_home(self) -> None:
        people = {1000: ("lan", "/home/lan", 1000), 1001: ("minh", "/home/minh", 1001)}
        with mock.patch.object(checks.accounts, "people_at_home", return_value=people), \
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
                self.assertEqual(checks._nvidia(self.machine.root, states) is not None, there)
                self.assertIsNone(checks._nvidia(self.machine.root, {name: ("deinstall", "config-files")}))
        self.machine.write("/proc/driver/nvidia/version",
                           "NVRM version: NVIDIA UNIX x86_64 Kernel Module  470.256.02  Thu May  2 14:37:44 UTC 2024\n")
        self.assertEqual(self.found(), [("nvidia470", "470")])
        card.write_text("0x8086\n", encoding="utf-8")
        old = {"nvidia-dkms-470": ("install", "installed")}
        self.assertEqual(checks._nvidia(self.machine.root, old), 470)
        # A package that was left over: another driver is at work, or the card is gone.
        self.machine.write("/proc/driver/nvidia/version", "NVRM version: NVIDIA UNIX x86_64 Kernel Module  580.95.05  Tue\n")
        self.assertIsNone(checks._nvidia(self.machine.root, old))
        self.machine.write("/proc/driver/nvidia/version", "")
        self.assertIsNone(checks._nvidia(self.machine.root, old))

    def test_battery_and_metered(self) -> None:
        with mock.patch.object(checks.base, "_battery", return_value=checks.LOW_BATTERY - 1), \
                mock.patch.object(checks.base, "_metered", return_value=True):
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

    def test_dropped_by_ubuntu(self) -> None:
        self.machine.repositories[UBUNTU].add("old-tool")
        self.machine.installed("old-tool")
        self.machine.publish()
        self.machine.read_own_lists()
        self.assertEqual(self.found(), [])

    def test_held(self) -> None:
        self.machine.installed("fcitx5", status="hold ok installed")
        self.assertEqual(self.found(), [("held", "fcitx5"), ("behind", "fcitx5-lotus")])

    def test_held_without_a_new_version(self) -> None:
        self.machine.installed("dconf-cli", "2", status="hold ok installed")
        self.assertEqual(self.found(), [])

    def test_missing(self) -> None:
        self.machine.new[UBUNTU].stanzas.pop(("linux-generic", "7.0"))
        self.assertEqual(self.found(), [("missing", "linux-generic")])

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

    def test_removes(self) -> None:
        """A package of the person's own, in the way of a new one."""
        self.machine.installed("from-a-file")
        self.machine.new[MINT].add("cinnamon", "28", fields="Conflicts: from-a-file\n")
        self.machine.publish()
        self.machine.read_own_lists()
        self.assertEqual(self.found(), [("local-pkg", "from-a-file"), ("removes", "from-a-file")])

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

    def test_what_mint_takes_away(self) -> None:
        """Its own lists are no surprise, whoever has asked for the package."""
        name = checks.mint.removals("cinnamon")[0]
        self.machine.installed(name)
        result = self.examine()
        self.assertEqual((result.problems, result.simulation.removals), ([], (name,)))

    def test_ours_and_mint_s_have_to_stay(self) -> None:
        self.machine.installed("caramos-ky-so")
        self.machine.installed("nemo")
        for name in ("caramos-ky-so", "nemo"):
            self.machine.new[PPA].add(name, "2")
        self.machine.write("/var/lib/apt/extended_states", "".join(
            f"Package: {name}\nArchitecture: amd64\nAuto-Installed: 1\n\n" for name in ("caramos-ky-so", "nemo")))
        self.machine.new[MINT].add("cinnamon", "28", fields="Conflicts: caramos-ky-so, nemo\n")
        [(code, names)] = self.found()
        self.assertEqual((code, set(names.split())), ("removes", {"caramos-ky-so", "nemo"}))

    def test_the_input_method_is_pinned(self) -> None:
        """No hold of dpkg's, and apt says nothing: fcitx5 stays, and the new Lotus with it."""
        self.machine.write("/etc/apt/preferences.d/mine", "Package: fcitx5\nPin: version 1\nPin-Priority: 1001\n")
        [(code, names)] = self.found()
        self.assertEqual((code, set(names.split())), ("behind", {"fcitx5", "fcitx5-lotus"}))

    def test_a_package_of_ours_that_is_not_there_yet(self) -> None:
        self.machine.installed("caramos-ky-so")
        for name in checks.FOR_THE_WAY:
            self.machine.installed(name)
        self.assertEqual(self.found(), [("behind", "caramos-ky-so")])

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
        with mock.patch.object(checks, "_system_bytes", return_value=50 * GIB):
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
        with mock.patch.object(checks, "_system_bytes", return_value=50 * GIB):
            for uuid, more, codes in (("cccc", {}, ["disk"]), ("bbbb", {}, ["disk"]), ("not-here", {}, ["disk"]), ("aaaa", {}, []),
                                      ("cccc", {"btrfs_mode": "true"}, []), ("cccc", {"btrfs_mode": "false"}, ["disk"])):
                with self.subTest(uuid=uuid, more=more):
                    self.timeshift(uuid, **more)
                    self.assertEqual([code for code, _ in self.found()], codes)
            (self.machine.root / "timeshift/snapshots").mkdir(parents=True)
            self.assertEqual([code for code, _ in self.found()], ["disk"])
            self.machine.write("/timeshift/snapshots/2026-12-01_10-00-01/info.json", "{}")
            self.assertEqual(self.found(), [])

    def test_boot(self) -> None:
        self.disks(10**12, boot=300 * MIB)
        self.assertEqual(self.found(), [("boot", f"{(16 + 2 * 175) * MIB} {300 * MIB}")])
        self.machine.write("/boot/initrd.img-6.14.0-1-generic", b"x" * MIB)
        self.machine.write("/boot/vmlinuz-6.14.0-1-generic", b"x" * MIB)
        self.assertEqual(self.found(), [])

    def test_the_copy_leaves_out(self) -> None:
        root = self.tmp / "small"
        for name in ("usr/a", "home/b", "var/lib/docker/c", "var/lib/dpkg/d"):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(b"x" * MIB)
        self.assertEqual(checks._system_bytes(root) // MIB, 2)


if __name__ == "__main__":
    unittest.main()
