"""The daily look at what stands in the way of the next CaramOS (caramos_ota.upgrade_look), on made-up computers."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from caramos_ota import stats, upgrade_look, upgrade_offer
from computer_1x import caramos_ota_of_1x
from fake_landing import FakeLanding

GIB = 1024 ** 3
NOW = datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc)
MOUNTS = ("21 1 8:2 / / rw,relatime shared:1 - ext4 /dev/sda2 rw\n"
          "22 21 0:20 / /sys/fs/cgroup rw - cgroup2 cgroup2 rw\n")
PACKAGES = {"caramos-settings-common": "install ok installed", "caramos-desktop-cinnamon": "install ok installed",
            "old": "deinstall ok config-files"}


def setUpModule() -> None:  # noqa: N802 - unittest's name
    """What the caramos-ota of CaramOS 1.x does: the one of 2.x has no upgrade to look at."""
    unittest.enterModuleContext(caramos_ota_of_1x())


class Computer(unittest.TestCase):
    """A CaramOS 1.7 with nothing in the way; a test changes one thing."""

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.packages, self.mounts = dict(PACKAGES), MOUNTS
        self.free = {"": 100 * GIB}
        self.devices: dict[str, int] = {}
        self.write("proc/cmdline", "BOOT_IMAGE=/boot/vmlinuz root=UUID=x ro quiet splash\n")
        self.write("etc/apt/sources.list.d/official-package-repositories.list",
                   "deb http://packages.linuxmint.com zena main\ndeb http://archive.ubuntu.com/ubuntu noble main\n")
        self.write("usr/lib/os-release", "UBUNTU_CODENAME=noble\n")
        self.enterContext(mock.patch.object(upgrade_look, "_room", self.room))
        self.enterContext(mock.patch.object(upgrade_look, "log_info"))
        self.enterContext(mock.patch.object(upgrade_offer, "log_info"))

    def write(self, path: str, text: str = "") -> Path:
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def room(self, folder: Path) -> tuple[int, int]:
        """The file system of the longest folder in self.free."""

        inside = "" if folder == self.root else str(folder.relative_to(self.root))
        name = max((name for name in self.free if f"{inside}/".startswith(f"{name}/") or not name), key=len)
        return hash(name), self.free[name]

    def look(self) -> list[str]:
        self.write("var/lib/dpkg/status", "\n\n".join(f"Package: {name}\nStatus: {status}\nInstalled-Size: 1024"
                                                      for name, status in self.packages.items()) + "\n")
        self.write("proc/self/mountinfo", self.mounts)
        return upgrade_look.look(self.root)


class LookTests(Computer):
    def test_nothing_in_the_way(self) -> None:
        self.assertEqual([], self.look())

    def test_the_handover(self) -> None:
        self.write("var/lib/caramos-ota/handover-begun", "{}")
        self.assertEqual(["handover"], self.look())
        (self.root / "var/lib/caramos-ota/handover-begun").unlink()
        self.packages = {"caramos-ota": "install ok installed", "mint-info-xfce": "install ok installed"}
        self.assertEqual(["handover"], self.look(), "a 1.x that still lives by migrations")

    def test_the_edition(self) -> None:
        self.packages["caramos-desktop-xfce"] = "install ok installed"
        self.assertEqual(["edition"], self.look())
        self.packages["caramos-settings-xfce"] = "install ok installed"
        self.assertEqual([], self.look())

    def test_the_kernels_command_line(self) -> None:
        self.write("etc/default/grub", '#GRUB_CMDLINE_LINUX="systemd.unified_cgroup_hierarchy=0"\n')
        self.assertEqual([], self.look())
        self.write("etc/default/grub.d/x.cfg", 'GRUB_CMDLINE_LINUX="quiet systemd.unified_cgroup_hierarchy=0"\n')
        self.assertEqual(["cgroup1"], self.look())

    def test_the_groups_that_are_mounted(self) -> None:
        self.mounts = MOUNTS.replace("cgroup2", "tmpfs")
        self.assertEqual(["cgroup1"], self.look())

    def test_boot_on_fat(self) -> None:
        self.mounts += "23 21 8:1 / /boot rw - vfat /dev/sda1 rw\n"
        self.assertEqual(["file-system"], self.look())

    def test_a_usb_stick(self) -> None:
        self.mounts = self.mounts.replace("ext4", "overlay")
        self.assertEqual(["live"], self.look())

    def test_labs(self) -> None:
        """A lab with Veyon 4.11 goes one computer at a time (caramos-upgrade's veyon-lab and veyon-pupil are notes): neither
        the teacher's computer nor a pupil's sends anything. Epoptes is not in the new release."""
        for state, codes in (({"role": "student", "backend": "veyon"}, []), ({"role": "teacher", "backend": "veyon"}, []),
                             ({"role": "teacher", "backend": "epoptes"}, ["epoptes-lab"]),
                             ({"role": "student", "backend": "epoptes"}, ["epoptes-lab"])):
            with self.subTest(state=state):
                self.write("var/lib/caramos-ota/lab/state.json", json.dumps(state))
                self.assertEqual(codes, self.look())

    def test_a_lab_that_was_set_up_by_hand(self) -> None:
        key = self.write("etc/veyon/keys/public/room/key")
        self.assertEqual([], self.look(), "a pupil's computer")
        key.unlink()
        self.write("etc/veyon/keys/private/room/key")
        self.assertEqual([], self.look(), "the teacher's computer")

    def test_the_old_veyon(self) -> None:
        """App Center's "Veyon 4.7 (bản cũ)" stops, on a pupil's computer as well: the new release cannot install it."""
        pin = self.write("etc/apt/preferences.d/caramos-veyon-4-7.pref", "Package: veyon-service\n")
        self.assertEqual([], self.look(), "Veyon itself is gone")
        self.packages["veyon-service"] = "install ok installed"
        for state in ({"role": "student", "backend": "veyon"}, {"role": "teacher", "backend": "veyon"}):
            self.write("var/lib/caramos-ota/lab/state.json", json.dumps(state))
            self.assertEqual(["veyon-old"], self.look(), state)
        pin.unlink()
        self.assertEqual([], self.look())

    def test_a_home_of_somebody_else(self) -> None:
        self.write("etc/passwd", "root:x:0:0::/root:/bin/bash\nan:x:1000:1000::/home/an:/bin/bash\n"
                                 "gone:x:1001:1001::/home/gone:/bin/bash\n")
        (self.root / "home/an").mkdir(parents=True)
        with mock.patch.object(upgrade_look.os, "statvfs", return_value=mock.Mock(f_flag=0)):
            real = Path.stat
            for owner, codes in ((1000, []), (1005, ["home"])):
                def stat(path: Path, *, follow_symlinks: bool = True, owner: int = owner):
                    found = real(path, follow_symlinks=follow_symlinks)
                    return os.stat_result((*found[:4], owner, *found[5:])) if path.name == "an" else found
                with self.subTest(owner=owner), mock.patch.object(Path, "stat", stat):
                    self.assertEqual(codes, self.look())

    def test_a_home_on_a_server_is_not_asked(self) -> None:
        self.write("etc/passwd", "an:x:1000:1000::/home/an:/bin/bash\n")
        self.mounts += "30 21 0:50 / /home rw - nfs4 server:/home rw\n"
        self.write("home/an/x")
        with mock.patch.object(upgrade_look.os.path, "lexists", side_effect=AssertionError("asked")):
            self.assertEqual([], self.look())

    def test_the_partition_of_uefi(self) -> None:
        (self.root / "sys/firmware/efi").mkdir(parents=True)
        line = "24 21 8:1 / /boot/efi rw - vfat /dev/sda1 rw\n"
        for mounts, free, codes in (("", GIB, ["efi"]), (line, GIB, []), (line, 1024, ["efi"]),
                                    (line.replace("rw", "ro"), GIB, ["efi"])):
            with self.subTest(mounts=mounts, free=free):
                self.mounts, self.free["boot/efi"] = MOUNTS + mounts, free
                self.assertEqual(codes, self.look())

    def test_a_package_that_is_half_installed(self) -> None:
        self.packages["x"] = "install ok half-configured"
        self.assertEqual(["dpkg-broken"], self.look())
        del self.packages["x"]
        self.write("var/lib/dpkg/updates/0001")
        self.assertEqual(["dpkg-broken"], self.look())

    def test_the_graphics_card(self) -> None:
        self.packages["nvidia-driver-470"] = "install ok installed"
        self.assertEqual([], self.look(), "no such card: the package does nothing")
        self.write("sys/bus/pci/devices/0/vendor", "0x10de\n")
        self.assertEqual(["nvidia470"], self.look())
        self.write("proc/driver/nvidia/version", "NVRM version: NVIDIA UNIX x86_64 Kernel Module  550.120  Fri\n")
        self.assertEqual([], self.look(), "the one that is loaded counts")

    def test_a_driver_that_no_package_brought(self) -> None:
        (self.root / "var/lib/dkms/8821cu/5.4/source").mkdir(parents=True)
        self.assertEqual(["dkms"], self.look())
        self.write("var/lib/dpkg/info/8821cu-dkms.list", "/usr/src/8821cu-5.4/dkms.conf\n")
        self.assertEqual([], self.look())

    def test_room(self) -> None:
        self.free[""] = 5 * GIB
        self.assertEqual(["disk"], self.look())
        self.free = {"": 100 * GIB, "boot": 100 * 1024 ** 2}
        self.assertEqual(["boot"], self.look())
        self.free["boot"] = 2 * GIB
        self.assertEqual([], self.look())

    def test_a_held_package(self) -> None:
        self.packages["x"] = "hold ok installed"
        self.assertEqual(["held"], self.look())

    def test_sources_of_the_new_release(self) -> None:
        self.write("etc/apt/sources.list.d/a.sources", "Enabled: no\nTypes: deb\nURIs: http://archive.ubuntu.com/ubuntu\n"
                                                       "Suites: resolute\n")
        self.write("etc/apt/sources.list.d/vendor.list", "deb https://example.com/apt resolute main\n")
        self.assertEqual([], self.look(), "one that is off, and a vendor who is there already")
        self.write("etc/apt/sources.list.d/a.sources", "Types: deb\nURIs: http://archive.ubuntu.com/ubuntu\nSuites: resolute\n")
        self.assertEqual(["mixed"], self.look())

    def test_a_question_that_fails_is_no_hindrance(self) -> None:
        self.write("etc/timeshift/timeshift.json", "not JSON")
        self.free[""] = 5 * GIB
        self.assertEqual([], self.look())

    def test_only_codes_the_site_takes(self) -> None:
        """No name, path or number of the computer: each is a word of the table in the module's docstring."""

        for code in ("handover", "veyon-old", "nvidia470", "mixed", "epoptes-lab"):
            self.assertIn(f"\n    {code}", (upgrade_look.__doc__ or "").replace(", epoptes-lab", "\n    epoptes-lab"))


class DailyTests(Computer):
    """The whole way: a day's count, the question to a made-up site, and what the next count says."""

    def setUp(self) -> None:
        super().setUp()
        self.landing = self.enterContext(FakeLanding())
        self.enterContext(mock.patch.dict(os.environ, {
            "CARAMOS_OTA_STATS_URL": self.landing.stats_url, upgrade_offer.URL_ENV: self.landing.offer_url}))
        self.file = self.root / "var/lib/caramos-ota/upgrade-look.json"
        self.enterContext(mock.patch.multiple(stats, SETTINGS_FILE=self.root / "stats.conf",
                                              LAST_FILE=self.root / "stats.json"))
        self.write("etc/machine-id", "0" * 32)
        self.look()    # writes dpkg's database

    def day(self, days: int = 0) -> dict | None:
        """What `caramos-ota --check` does about the count, on that day: the report."""

        now, before = NOW + timedelta(days=days), len(self.landing.reports)
        with mock.patch.object(stats, "log_info"):
            sent = stats.daily("1.7.0.3", "cinnamon", now=now, machine=self.root / "etc/machine-id", live=lambda: False,
                               root=self.root, update_state=self.root / "none", rollout_file=self.root / "none",
                               mac=lambda: "", look=self.file)
        if sent == stats.SENT:
            upgrade_look.after_count(now=now, root=self.root, file=self.file)
        return self.landing.reports[-1] if len(self.landing.reports) > before else None

    def offers_asked(self) -> int:
        return sum(request.path.startswith("/api/upgrade-offer") for request in self.landing.requests)

    def test_nothing_as_long_as_the_site_says_nothing(self) -> None:
        with mock.patch.object(upgrade_look, "look") as look:
            for day in range(3):
                self.assertEqual({"id", "version", "edition", "setting", "series"}, set(self.day(day)))
        look.assert_not_called()
        self.assertFalse(self.file.exists())

    def test_the_look_goes_with_the_next_count(self) -> None:
        self.landing.offer = {"look": True}
        self.assertNotIn("up", self.day(0))
        self.assertEqual([], self.day(1)["up"])
        self.write("var/lib/caramos-ota/handover-begun", "")
        self.packages["x"] = "hold ok installed"
        self.look()
        with mock.patch.object(stats, "version_to_count", return_value="1.7.0.3"):
            self.assertEqual([], self.day(2)["up"], "what yesterday's look found")
            self.assertEqual(["handover", "held"], self.day(3)["up"])

    def test_it_stops_when_the_site_does(self) -> None:
        self.landing.offer = {"look": True}
        self.day(0)
        self.landing.offer = {}
        self.assertIn("up", self.day(1), "the site wanted it yesterday")
        self.assertFalse(self.file.exists())
        self.assertNotIn("up", self.day(2))

    def test_an_old_look_says_nothing(self) -> None:
        self.landing.offer = {"look": True}
        self.day(0)
        self.assertNotIn("up", self.day(2), "the computer was off for a day")

    def test_an_answer_that_cannot_be_used_closes_it(self) -> None:
        self.landing.offer = {"look": True}
        self.day(0)
        for day, mode in enumerate(("unavailable", "broken", "wrong-type", "other-release", "redirect", "html"), 1):
            with self.subTest(mode):
                self.landing.mode = mode
                self.day(day)
                self.assertFalse(self.file.exists())

    def test_with_the_count_off_nothing_goes_out(self) -> None:
        self.landing.offer = {"look": True}
        stats.set_enabled(False)
        with mock.patch.object(upgrade_look, "look") as look:
            self.assertIsNone(self.day(0))
        look.assert_not_called()
        self.assertEqual([], self.landing.requests)

    def test_the_real_call_order(self) -> None:
        """stats._count: the question after the count, and only after one that went out."""

        for ended, asked in ((stats.SENT, 1), (stats.ALREADY, 0), (stats.OFF, 0), (stats.FAILED, 0), (stats.LIVE, 0)):
            with self.subTest(ended), mock.patch.object(stats, "daily", return_value=ended), \
                    mock.patch.object(upgrade_look, "after_count") as after, mock.patch.object(stats, "log_info"):
                stats._count("1.7.0.3")   # noqa: SLF001
                self.assertEqual(asked, after.call_count)

    def test_the_question_names_nothing_of_the_computer(self) -> None:
        self.day(0)
        [request] = [one for one in self.landing.requests if one.path.startswith("/api/upgrade-offer")]
        self.assertEqual("/api/upgrade-offer?to=2", request.path)
        self.assertEqual({"host", "user-agent", "accept", "accept-encoding", "connection"}, set(request.headers))
        self.assertEqual("caramos-ota", request.headers["user-agent"])

    def test_how_an_upgrade_ended(self) -> None:
        for told, days, sent in ({"code": "returned"}, 3, "went-back"), ({"code": "damaged"}, 3, "damaged"), \
                ({"code": "damaged"}, 31, None), ({"code": "/home/an"}, 1, None), ({"code": 5}, 1, None):
            with self.subTest(told=told, days=days):
                self.write("var/lib/caramos/upgraded.json",
                           json.dumps({**told, "detail": "secret", "time": int((NOW - timedelta(days=days)).timestamp())}))
                self.assertEqual(sent, stats.about_the_upgrade(self.root, NOW, self.file).get("upgrade"))


if __name__ == "__main__":
    unittest.main()
