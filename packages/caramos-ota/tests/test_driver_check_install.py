"""One-click driver installs: which driver is proposed, and what the privileged helper agrees to do."""

from __future__ import annotations

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

# Driver Check lives in /usr/share/caramos-ota/driver-check, outside dist-packages.
sys.path.insert(0, str(Path(__file__).parents[1] / "usr/share/caramos-ota/driver-check"))

from caramos_driver_check import drivers, helper  # noqa: E402
from caramos_driver_check.events import emit, parse_event  # noqa: E402
from caramos_driver_check.install import space_text  # noqa: E402

MIB = helper.MIB
GIB = 1024 * MIB

NVIDIA_SYSPATH = "/sys/devices/pci0000:00/0000:00:01.0/0000:01:00.0"
BROADCOM_SYSPATH = "/sys/devices/pci0000:00/0000:00:1c.0/0000:02:00.0"


class ChooseTests(unittest.TestCase):
    def test_the_recommended_desktop_nvidia_driver(self) -> None:
        options = {
            "nvidia-driver-570": {}, "nvidia-driver-580-open": {"recommended": True},
            "nvidia-driver-580-server": {}, "xserver-xorg-video-nouveau": {"builtin": True},
        }
        self.assertEqual("nvidia-driver-580-open", drivers.choose(options))

    def test_a_recommended_server_driver_is_replaced_by_the_newest_desktop_one(self) -> None:
        options = {"nvidia-driver-570": {}, "nvidia-driver-580": {}, "nvidia-driver-580-server": {"recommended": True}}
        self.assertEqual("nvidia-driver-580", drivers.choose(options))

    def test_ubuntus_broadcom_package_first(self) -> None:
        self.assertEqual("bcmwl-kernel-source", drivers.choose({"broadcom-sta-dkms": {}, "bcmwl-kernel-source": {}}))

    def test_drivers_ubuntu_does_not_install_by_itself_are_left_to_driver_manager(self) -> None:
        self.assertEqual("", drivers.choose({"oem-somerville-tentacool-meta": {}}))
        self.assertEqual("", drivers.choose({"intel-ipu6-dkms": {}}))

    def test_install_targets(self) -> None:
        self.assertEqual("nvidia:580-open", drivers.install_target("nvidia-driver-580-open"))
        self.assertEqual("nvidia:580", drivers.install_target("nvidia-driver-580"))
        self.assertEqual("bcmwl-kernel-source", drivers.install_target("bcmwl-kernel-source"))

    def test_cards_that_no_package_is_for(self) -> None:
        """Ubuntu 26.04 and a GeForce GT 730, a BCM4360 and an Intel card; the GTX 1050 Ti has a driver there."""
        place = "/sys/devices/pci0000:00/0000:00:01.0/0000:{}:00.0"
        cards = {"pci:v000010DEd00001287sv00001043sd00008554bc03sc00i00": place.format("01"),
                 "pci:v000010DEd00000E0Fsv00001043sd00008554bc04sc03i00": place.format("01")[:-1] + "1",
                 "pci:v000014E4d000043A0sv0000106Bsd00000117bc02sc80i00": place.format("02"),
                 "pci:v000010DEd00001C82sv00001043sd00008554bc03sc00i00": place.format("03"),
                 "pci:v00008086d000051F0sv00008086sd00000094bc02sc80i00": place.format("04")}
        def on(series: str) -> list[drivers.DriverProposal]:
            with mock.patch.object(drivers.series_table, "here", return_value=drivers.series_table.BY_UBUNTU[series]):
                return drivers.without_a_driver(cards, {place.format("03"): {"drivers": {"nvidia-driver-580": {}}}})

        # CaramOS 1.x goes on saying what it always did.
        self.assertEqual([], on("noble"))
        found = on("resolute")
        self.assertEqual([("0000:01:00.0", "NVIDIA", "", False), ("0000:02:00.0", "Broadcom", "", False)],
                         [(one.address, one.vendor, one.package, one.usable) for one in found])

    def test_proposals_from_ubuntu_drivers_output(self) -> None:
        devices = {
            NVIDIA_SYSPATH: {"modalias": "pci:v000010DEd00001F99", "vendor": "NVIDIA", "model": "TU117M",
                             "drivers": {"nvidia-driver-580-open": {"recommended": True, "free": False}}},
            BROADCOM_SYSPATH: {"vendor": "Broadcom", "drivers": {"bcmwl-kernel-source": {"free": False}}},
            "/sys/devices/pci0000:00/0000:00:1f.0": {"drivers": {"nvidia-driver-470": {}}, "manual_install": True},
            "/sys/devices/pci0000:00/0000:00:1e.0": {"drivers": {"virtualbox-guest-utils": {}}},
        }
        proposals = drivers.proposals_from(devices, installed=lambda name: name == "virtualbox-guest-utils")
        self.assertEqual(
            [("nvidia-driver-580-open", "nvidia:580-open", "0000:01:00.0", False),
             ("bcmwl-kernel-source", "bcmwl-kernel-source", "0000:02:00.0", True)],
            [(p.package, p.target, p.address, p.offline) for p in proposals],
        )
        nvidia = proposals[0]
        self.assertEqual("580", nvidia.version)
        self.assertTrue(nvidia.open_kernel_modules)

    def test_a_driver_that_cannot_work_with_the_kernel_is_reported_but_never_offered(self) -> None:
        # Kepler (GeForce GT 730): nvidia-driver-470 is the only one, and it has no modules for Linux 6.14.
        devices = {NVIDIA_SYSPATH: {"vendor": "NVIDIA", "model": "GK208B [GeForce GT 730]",
                                    "drivers": {"nvidia-driver-470": {"recommended": True},
                                                "nvidia-driver-470-server": {}}}}
        proposals = drivers.proposals_from(devices, installed=lambda name: False,
                                           usable=lambda name: not name.startswith("nvidia-driver-470"))
        self.assertEqual([("nvidia-driver-470", "0000:01:00.0", False)],
                         [(p.package, p.address, p.usable) for p in proposals])
        self.assertEqual("470", proposals[0].version)

    def test_a_usable_driver_beats_one_that_cannot_work(self) -> None:
        # Maxwell and Pascal: Ubuntu recommends 470, but 580 works and is the one offered.
        devices = {NVIDIA_SYSPATH: {"drivers": {"nvidia-driver-470": {"recommended": True},
                                                "nvidia-driver-580": {}, "nvidia-driver-580-open": {}}}}
        proposals = drivers.proposals_from(devices, installed=lambda name: False,
                                           usable=lambda name: name != "nvidia-driver-470")
        self.assertEqual([("nvidia-driver-580-open", True)], [(p.package, p.usable) for p in proposals])

    def test_without_ubuntu_drivers_there_is_nothing_to_propose(self) -> None:
        with mock.patch.dict(sys.modules, {"apt_pkg": None}):
            self.assertEqual([], drivers.find_proposals())


class EventTests(unittest.TestCase):
    def test_space_events_reach_the_window(self) -> None:
        event = parse_event('{"event": "space", "path": "/boot", "need": 300, "free": 100}')
        self.assertEqual({"event": "space", "path": "/boot", "need": 300, "free": 100}, event)

    def test_round_trip_and_garbage(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            emit("progress", percent=140)
            emit("done", ok=True, restart=True, packages=["bcmwl-kernel-source"], error="")
        lines = out.getvalue().splitlines()
        self.assertEqual({"event": "progress", "percent": 100}, parse_event(lines[0]))
        self.assertTrue(parse_event(lines[1])["restart"])
        self.assertIsNone(parse_event("Error executing command as another user: Not authorized"))
        self.assertIsNone(parse_event('{"event": "rm -rf"}'))
        self.assertIsNone(parse_event('{"event": "progress", "percent": "x"}'))


class FakeDetect:
    """The parts of UbuntuDrivers.detect the helper uses."""

    def __init__(self, packages: dict[str, dict], desktop: dict[tuple[str, bool], list[str]] | None = None) -> None:
        self.packages = packages
        self.desktop = desktop or {}
        self.hooks: list[str] = []

    def system_driver_packages(self, cache, include_oem=True):
        assert include_oem is False
        return self.packages

    def get_desktop_package_list(self, cache, include_oem=True, driver_string="", include_dkms=False):
        return self.desktop.get((driver_string, include_dkms), [])

    def nvidia_desktop_pre_installation_hook(self, packages):
        self.hooks.append("pre")

    def nvidia_desktop_post_installation_hook(self):
        self.hooks.append("post")


class FakeCache(dict):
    """apt_pkg.Cache: cache[name].current_ver is set for installed packages."""

    def __init__(self, installed=()):
        super().__init__({name: mock.Mock(current_ver=object()) for name in installed})

    def __missing__(self, name):
        return mock.Mock(current_ver=None)


class HelperArgumentTests(unittest.TestCase):
    def test_accepted_targets(self) -> None:
        self.assertEqual(("install", ["nvidia:580-open", "bcmwl-kernel-source"]),
                         helper.parse_args(["install", "nvidia:580-open", "bcmwl-kernel-source"]))
        # Canon's printer driver: the printers plugged in, and network printers.
        self.assertEqual(("install", ["canon-capt", "canon-capt-net:LBP6300@192.168.1.50"]),
                         helper.parse_args(["install", "canon-capt", "canon-capt-net:LBP6300@192.168.1.50"]))
        self.assertEqual(("setup", ["canon-capt"]), helper.parse_args(["setup", "canon-capt"]))
        self.assertEqual(("remove", ["canon-capt"]), helper.parse_args(["remove", "canon-capt"]))

    def test_refused_arguments(self) -> None:
        for argv in (
            [], ["install"], ["remove", "bcmwl-kernel-source"], ["install", "bcmwl; rm -rf /"],
            ["install", "-o", "APT::Get::Assume-Yes"], ["install", "nvidia:../../x"], ["install", "a", "a"],
            ["install", "a1", "a2", "a3", "a4", "a5"], ["install", "Bcmwl"],
            ["setup"], ["setup", "canon-capt", "canon-capt"], ["remove", "nvidia:580"], ["purge", "canon-capt"],
            ["install", "canon-capt", "bcmwl-kernel-source"],   # Canon's driver installs on its own
            ["install", "canon-capt-net:LBP9999@192.168.1.50"], ["install", "canon-capt-net:LBP6300@127.0.0.1"],
            ["install", "canon-capt-net:LBP6300@192.168.1.256"], ["install", "canon-capt-net:LBP6300@192.168.1.5;id"],
            ["install", "canon-capt-net:LBP6300@192.168.001.050"], ["install", "canon-capt-net:../x@192.168.1.5"],
        ):
            with self.subTest(argv=argv), self.assertRaises(helper.UsageError):
                helper.parse_args(argv)

    def test_apt_progress(self) -> None:
        self.assertEqual(0.25, helper.apt_progress("dlstatus:1:50.0:Retrieving file 1 of 2"))
        self.assertEqual(0.75, helper.apt_progress("pmstatus:bcmwl-kernel-source:50.0:Installing"))
        self.assertIsNone(helper.apt_progress("Setting up dkms (3.0.11)"))

    def test_dpkg_keeps_its_pty_while_status_lines_share_stdout(self) -> None:
        # Both together closed dpkg's stdout, so maintainer scripts failed at their first echo (H-1110).
        self.assertIn("APT::Status-Fd=1", helper.APT)
        self.assertFalse(any(option.lower().startswith("dpkg::use-pty") for option in helper.APT))

    def test_stream_cleans_pty_line_ends_and_redrawn_lines(self) -> None:
        lines: list[str] = []
        code = helper._stream(["sh", "-c", r"printf 'Unpacking x ...\r\n(Reading 5%%\r(Reading 100%%)\r\nend\n'"],
                              lines.append)
        self.assertEqual((0, ["Unpacking x ...", "(Reading 100%)", "end"]), (code, lines))

    def test_objtool_warnings_are_counted_not_shown(self) -> None:
        output = ["pmstatus:linux-modules-nvidia-580-7.0.0-42-generic:60.0:Configuring",
                  "nvidia.o: warning: objtool: _nv000123rm+0x1a: 'naked' return found",
                  "nvidia-modeset.o: warning: objtool: _nv002345kms+0x9: 'naked' return found",
                  "Setting up linux-modules-nvidia-580-7.0.0-42-generic (7.0.0-42.42~24.04.1) ...", ""]

        def fake_stream(args, on_line):
            for line in output:
                on_line(line)
            return 0

        out = io.StringIO()
        with mock.patch.object(helper, "_stream", side_effect=fake_stream), redirect_stdout(out):
            self.assertEqual(0, helper.run_apt(["install"], 25, 95))
        events = [json.loads(line) for line in out.getvalue().splitlines()]
        # pmstatus 60% is 0.8 of the whole APT run (downloads come first), so 25 + 0.8 * 70.
        self.assertEqual([{"event": "progress", "percent": 81},
                          {"event": "log", "line": "Setting up linux-modules-nvidia-580-7.0.0-42-generic "
                                                   "(7.0.0-42.42~24.04.1) ..."},
                          {"event": "log", "line": "(2 objtool warnings from linking the NVIDIA kernel modules "
                                                   "are not shown)"}], events)


class HelperPlanTests(unittest.TestCase):
    def test_nvidia_goes_through_the_desktop_package_list(self) -> None:
        detect = FakeDetect({"nvidia-driver-580-open": {}},
                            {("nvidia:580-open", False): ["nvidia-driver-580-open", "linux-modules-nvidia-580-open-generic-hwe-24.04"]})
        # With the kernel of those modules, so that APT brings its headers too (see kernel_for_modules()).
        self.assertEqual(["nvidia-driver-580-open", "linux-modules-nvidia-580-open-generic-hwe-24.04",
                          "linux-generic-hwe-24.04"], helper.plan(["nvidia:580-open"], FakeCache(), detect))

    def test_nvidia_falls_back_to_dkms_without_signed_modules(self) -> None:
        detect = FakeDetect({"nvidia-driver-580": {}},
                            {("nvidia:580", True): ["nvidia-driver-580", "nvidia-dkms-580"]})
        self.assertEqual(["nvidia-driver-580", "nvidia-dkms-580"], helper.plan(["nvidia:580"], FakeCache(), detect))

    def test_targets_that_are_not_drivers_for_this_computer_are_refused(self) -> None:
        detect = FakeDetect({"bcmwl-kernel-source": {}, "intel-ipu6-dkms": {}})
        for target in ("nvidia:580", "firefox", "intel-ipu6-dkms"):
            with self.subTest(target=target), self.assertRaises(helper.Refused):
                helper.plan([target], FakeCache(), detect)

    def test_installed_packages_are_skipped(self) -> None:
        detect = FakeDetect({"bcmwl-kernel-source": {}})
        self.assertEqual([], helper.plan(["bcmwl-kernel-source"], FakeCache(installed=["bcmwl-kernel-source"]), detect))
        self.assertEqual(["bcmwl-kernel-source"], helper.plan(["bcmwl-kernel-source"], FakeCache(), detect))


class FakeDisks:
    """os.stat and os.statvfs for a few mounted file systems: {mount point: (device, free bytes)}."""

    def __init__(self, mounts: dict[str, tuple[int, int]]) -> None:
        self.mounts = mounts

    def _mount(self, path: str) -> str:
        return max((mount for mount in self.mounts if path == mount or path.startswith(mount.rstrip("/") + "/")),
                   key=len)

    def stat(self, path: str):
        if path.startswith("/missing"):
            raise FileNotFoundError(path)
        return mock.Mock(st_dev=self.mounts[self._mount(path)][0])

    def statvfs(self, path: str):
        return mock.Mock(f_bavail=self.mounts[self._mount(path)][1] // 4096, f_frsize=4096)


class HelperSpaceTests(unittest.TestCase):
    ARCHIVES = "/var/cache/apt/archives"
    # The NVIDIA 580 install on a CaramOS 1.3.4 that was not updated: kernel 7.0 comes with it (H-1110).
    NVIDIA = helper.Needs(download=985 * MIB, installed=2537 * MIB, kernels=("7.0.0-42-generic",))

    def check(self, disks: FakeDisks, need: helper.Needs, initramfs: int = 85 * MIB):
        return helper.shortages(need, self.ARCHIVES, initramfs, stat=disks.stat, statvfs=disks.statvfs)

    def test_enough_room(self) -> None:
        self.assertEqual([], self.check(FakeDisks({"/": (1, 28 * GIB)}), self.NVIDIA))

    def test_needs_add_up_on_one_file_system(self) -> None:
        # Download, unpacked files, margin, and in /boot one new kernel plus the rebuilt running initramfs.
        boot = (85 + 64) * MIB + 85 * MIB + helper.BOOT_MARGIN
        need = 985 * MIB + 2537 * MIB + helper.ROOT_MARGIN + boot
        self.assertEqual([helper.Shortage("/", need, 3 * GIB)], self.check(FakeDisks({"/": (1, 3 * GIB)}), self.NVIDIA))
        self.assertEqual([], self.check(FakeDisks({"/": (1, need)}), self.NVIDIA))

    def test_a_separate_boot_partition_is_checked_on_its_own(self) -> None:
        disks = FakeDisks({"/": (1, 28 * GIB), "/boot": (2, 200 * MIB)})
        boot = (85 + 64) * MIB + 85 * MIB + helper.BOOT_MARGIN
        self.assertEqual([helper.Shortage("/boot", boot, 200 * MIB)], self.check(disks, self.NVIDIA))
        # Without a new kernel, only the running kernel's initramfs is rebuilt there.
        self.assertEqual([], self.check(disks, helper.Needs(500 * MIB, 1200 * MIB)))

    def test_the_archive_cache_on_its_own_file_system(self) -> None:
        disks = FakeDisks({"/": (1, 28 * GIB), "/var": (3, 500 * MIB)})
        self.assertEqual([helper.Shortage("/var", 985 * MIB, 500 * MIB)], self.check(disks, self.NVIDIA))

    def test_removals_do_not_make_room(self) -> None:
        need = helper.Needs(download=0, installed=-800 * MIB)
        self.assertEqual([helper.Shortage("/", helper.ROOT_MARGIN + 85 * MIB + helper.BOOT_MARGIN, 100 * MIB)],
                         self.check(FakeDisks({"/": (1, 100 * MIB)}), need))

    def test_paths_that_do_not_exist_are_skipped(self) -> None:
        disks = FakeDisks({"/": (1, 28 * GIB)})
        found = helper.shortages(self.NVIDIA, "/missing/archives", 85 * MIB, stat=disks.stat, statvfs=disks.statvfs)
        self.assertEqual([], found)

    def test_mount_point(self) -> None:
        disks = FakeDisks({"/": (1, 0), "/boot": (2, 0), "/boot/efi": (3, 0)})
        self.assertEqual("/", helper.mount_point("/var/cache/apt/archives", disks.stat))
        self.assertEqual("/boot", helper.mount_point("/boot/grub", disks.stat))
        self.assertEqual("/boot/efi", helper.mount_point("/boot/efi/EFI", disks.stat))
        self.assertEqual("/", helper.mount_point("/", disks.stat))

    def test_check_space_lets_the_install_go_on_when_it_cannot_tell(self) -> None:
        fake_apt_pkg = mock.Mock()
        fake_apt_pkg.config.find_dir.return_value = self.ARCHIVES
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"apt_pkg": fake_apt_pkg}), \
                mock.patch.object(helper, "needs", side_effect=SystemError("E:Unable to correct problems")), \
                redirect_stdout(out):
            self.assertEqual([], helper.check_space(FakeCache(), ["nvidia-driver-580"]))
        self.assertIn("Could not check the free space", out.getvalue())

    def test_check_space_reports_what_it_measured(self) -> None:
        fake_apt_pkg = mock.Mock()
        fake_apt_pkg.config.find_dir.return_value = self.ARCHIVES
        lacking = [helper.Shortage("/", 4 * GIB, GIB)]
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"apt_pkg": fake_apt_pkg}), \
                mock.patch.object(helper, "needs", return_value=self.NVIDIA), \
                mock.patch.object(helper, "shortages", return_value=lacking) as shortages, \
                redirect_stdout(out):
            self.assertEqual(lacking, helper.check_space(FakeCache(), ["nvidia-driver-580"]))
        self.assertEqual((self.NVIDIA, self.ARCHIVES), shortages.call_args.args[:2])
        self.assertIn("Space needed: 985 MiB to download, 2537 MiB once installed, new kernels: 7.0.0-42-generic",
                      out.getvalue())


class SpaceTextTests(unittest.TestCase):
    def size(self, value: int) -> str:
        return f"{value / 10**9:.1f} GB"

    def test_the_system_disk(self) -> None:
        text = space_text([{"event": "space", "path": "/", "need": 4_100_000_000, "free": 1_200_000_000}], self.size)
        self.assertIn("about 4.1 GB of free space on the system disk, which has only 1.2 GB free", text)
        self.assertIn("Trash", text)

    def test_boot_and_other_file_systems(self) -> None:
        text = space_text([{"path": "/boot", "need": 300_000_000, "free": 100_000_000},
                           {"path": "/var", "need": 1_000_000_000, "free": 0}], self.size)
        self.assertIn("in /boot, which has only 0.1 GB free", text)
        self.assertIn("apt autoremove", text)
        self.assertIn("on /var, which has only 0.0 GB free", text)

    def test_odd_fields_do_not_break_it(self) -> None:
        self.assertIn("system disk", space_text([{"path": None, "need": None, "free": -5}], self.size))


class HelperInstallTests(unittest.TestCase):
    def run_install(self, targets, *, online, detect, apt_codes=(0, 0), media_found=True, add_media=True,
                    lacking=()):
        calls: list[list[str]] = []
        codes = list(apt_codes)

        def fake_apt(args, start, end):
            calls.append(["apt-get", *args])
            return codes.pop(0)

        def fake_stream(args, on_line):
            calls.append(list(args))
            return 0

        out = io.StringIO()
        with mock.patch.object(helper, "online", return_value=online), \
                mock.patch.object(helper, "run_apt", side_effect=fake_apt), \
                mock.patch.object(helper, "_stream", side_effect=fake_stream), \
                mock.patch.object(helper, "_detect", return_value=(None, detect, FakeCache())), \
                mock.patch.object(helper, "check_space", return_value=list(lacking)), \
                mock.patch.object(helper.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}" if add_media else None), \
                mock.patch.object(helper, "MEDIA_INFO", mock.Mock(exists=lambda: media_found)), \
                mock.patch.object(helper, "reload_broadcom", return_value=True), \
                mock.patch.object(helper.subprocess, "run") as run, \
                redirect_stdout(out):
            result = helper.install(targets)
        events = [json.loads(line) for line in out.getvalue().splitlines()]
        return result, calls, events, run

    def test_online_nvidia_install(self) -> None:
        detect = FakeDetect({"nvidia-driver-580-open": {}}, {("nvidia:580-open", False): ["nvidia-driver-580-open"]})
        (ok, restart, packages, error), calls, events, _run = self.run_install(["nvidia:580-open"], online=True,
                                                                              detect=detect)
        self.assertEqual((True, True, ["nvidia-driver-580-open"], ""), (ok, restart, packages, error))
        self.assertEqual(["apt-get", "update"], calls[0])
        self.assertEqual(["apt-get", "install", "-y", "-o", "DPkg::options::=--force-confnew", "--",
                          "nvidia-driver-580-open"], calls[1])
        self.assertEqual(["pre", "post"], detect.hooks)
        self.assertIn({"event": "stage", "stage": "install"}, events)

    def test_offline_broadcom_installs_from_the_usb_stick(self) -> None:
        detect = FakeDetect({"bcmwl-kernel-source": {}})
        (ok, restart, packages, error), calls, _events, run = self.run_install(
            ["bcmwl-kernel-source"], online=False, detect=detect, apt_codes=(0,))
        self.assertEqual((True, False, ["bcmwl-kernel-source"], ""), (ok, restart, packages, error))
        self.assertEqual(["mintdrivers-add-live-media"], calls[0])
        self.assertEqual("install", calls[1][1])
        self.assertEqual(["mintdrivers-remove-live-media"], run.call_args.args[0])

    def test_offline_without_the_usb_stick(self) -> None:
        detect = FakeDetect({"bcmwl-kernel-source": {}})
        (ok, _restart, _packages, error), _calls, _events, run = self.run_install(
            ["bcmwl-kernel-source"], online=False, detect=detect, media_found=False)
        self.assertEqual((False, "no-media"), (ok, error))
        self.assertEqual(["mintdrivers-remove-live-media"], run.call_args.args[0])

    def test_offline_nvidia_needs_internet(self) -> None:
        detect = FakeDetect({"nvidia-driver-580": {}})
        (ok, _restart, _packages, error), calls, _events, _run = self.run_install(["nvidia:580"], online=False,
                                                                                 detect=detect)
        self.assertEqual((False, "offline"), (ok, error))
        self.assertEqual([], calls)

    def test_too_little_space_installs_nothing(self) -> None:
        detect = FakeDetect({"nvidia-driver-580": {}},
                            {("nvidia:580", False): ["nvidia-driver-580", "linux-modules-nvidia-580-generic-hwe-24.04"]})
        (ok, restart, packages, error), calls, events, _run = self.run_install(
            ["nvidia:580"], online=True, detect=detect, apt_codes=(0,), lacking=[helper.Shortage("/", 4 * GIB, GIB)])
        self.assertEqual((False, False, [], "space"), (ok, restart, packages, error))
        self.assertEqual([["apt-get", "update"]], calls)
        self.assertEqual([], detect.hooks)
        self.assertIn({"event": "space", "path": "/", "need": 4 * GIB, "free": GIB}, events)
        self.assertNotIn({"event": "stage", "stage": "install"}, events)

    def test_apt_failure(self) -> None:
        detect = FakeDetect({"bcmwl-kernel-source": {}})
        (ok, _restart, _packages, error), _calls, _events, _run = self.run_install(
            ["bcmwl-kernel-source"], online=True, detect=detect, apt_codes=(0, 100))
        self.assertEqual((False, "apt"), (ok, error))

    def failed_install(self, states, apt_codes=(0, 100, 0), goes_too=(), planned=("broadcom-sta-common", "broadcom-sta-dkms")):
        """Broadcom's driver does not install. states: dpkg's packages before it and after it, in turn. planned: what
        APT said beforehand that the install brings."""

        rows = ["".join(f"{name} {state}\n" for name, state in one.items()) for one in states]
        with mock.patch.object(helper, "_dpkg_states", side_effect=rows), \
                mock.patch.object(helper, "_would_install", return_value=set(planned)), \
                mock.patch.object(helper, "_would_go", side_effect=lambda names: {*names, *goes_too}):
            return self.run_install(["broadcom-sta-dkms"], online=True, detect=FakeDetect({"broadcom-sta-dkms": {}}),
                                    apt_codes=apt_codes)

    BEFORE = {"dkms": "ii", "old-driver": "rc"}
    BROKEN = {**BEFORE, "broadcom-sta-common": "ii", "broadcom-sta-dkms": "iF"}

    def test_a_driver_that_does_not_build_is_taken_back(self) -> None:
        """dpkg would fail at every later install, and the driver has put the open one's modules on a blacklist."""

        (ok, _restart, _packages, error), calls, _events, _run = self.failed_install([self.BEFORE, self.BROKEN])
        self.assertEqual((False, "apt"), (ok, error))
        self.assertEqual(["apt-get", "purge", "-y", "--", "broadcom-sta-common", "broadcom-sta-dkms"], calls[-1])

    def test_a_configuration_that_was_kept_before_stays(self) -> None:
        """dpkg's "rc": the driver had been removed, not purged. A purge would take the file that was kept."""

        both = ["broadcom-sta-common", "broadcom-sta-dkms"]
        for kept, ends in ((both[:1], [["remove", *both], ["purge", both[1]]]), (both, [["remove", *both]])):
            before = {**self.BEFORE, **dict.fromkeys(kept, "rc")}
            with self.subTest(kept):
                _result, calls, _events, _run = self.failed_install([before, self.BROKEN], apt_codes=(0, 100, 0, 0))
                self.assertEqual([["apt-get", verb, "-y", "--", *names] for verb, *names in ends], calls[2:])

    def test_what_another_program_installed_meanwhile_stays(self) -> None:
        """apt in a terminal, the App Center or the system update installed while this install waited for dpkg's lock."""

        after = {**self.BROKEN, "vlc": "ii", "libvlc5": "ii"}
        _result, calls, _events, _run = self.failed_install([self.BEFORE, after])
        self.assertEqual(["apt-get", "purge", "-y", "--", "broadcom-sta-common", "broadcom-sta-dkms"], calls[-1])

    def test_an_install_that_gave_up_waiting_for_the_lock_takes_nothing_back(self) -> None:
        """apt-get ends with 100 after DPkg::Lock::Timeout while another program is in the middle of its own install."""

        other = {**self.BEFORE, "linux-image-7.0.0-56-generic": "iF", "linux-modules-7.0.0-56-generic": "iU"}
        _result, calls, _events, _run = self.failed_install([self.BEFORE, other])
        self.assertEqual("install", calls[-1][1])

    def test_nothing_is_taken_back_when_apt_could_not_say_what_comes(self) -> None:
        _result, calls, _events, _run = self.failed_install([self.BEFORE, self.BROKEN], planned=())
        self.assertEqual("install", calls[-1][1])

    def test_what_the_install_brings_is_asked_of_apt(self) -> None:
        said = ("NOTE: This is only a simulation!\n"
                "Inst dkms [3.0.11-1ubuntu13] (3.0.11-1ubuntu14 Ubuntu:24.04/noble-updates [all])\n"
                "Inst broadcom-sta-dkms (6.30.223.271-23ubuntu1 Ubuntu:24.04/noble [all])\n"
                "Inst libfoo1:amd64 (1.0 Ubuntu:24.04/noble [amd64])\n"
                "Conf broadcom-sta-dkms (6.30.223.271-23ubuntu1 Ubuntu:24.04/noble [all])\n")
        for code, found in ((0, {"broadcom-sta-dkms", "libfoo1"}), (100, set())):
            with self.subTest(code), mock.patch.object(helper.subprocess, "run",
                                                       return_value=mock.Mock(returncode=code, stdout=said)) as run:
                self.assertEqual(found, helper._would_install(["broadcom-sta-dkms"]))
                self.assertEqual(["apt-get", "-s", "install", "-y", "--", "broadcom-sta-dkms"], run.call_args.args[0])

    def test_an_install_that_broke_nothing_new_takes_nothing_back(self) -> None:
        for after in (self.BEFORE, {**self.BEFORE, "broadcom-sta-common": "ii"}, {**self.BEFORE, "dkms": "iF"},
                      {**self.BEFORE, "broadcom-sta-common": "rc", "broadcom-sta-dkms": "rc"}):
            with self.subTest(after):
                _result, calls, _events, _run = self.failed_install([self.BEFORE, after])
                self.assertEqual("install", calls[-1][1])

    def test_nothing_else_goes_with_what_is_taken_back(self) -> None:
        """The kernel's metapackage, half upgraded: without it no kernel update comes any more."""

        _result, calls, events, _run = self.failed_install([self.BEFORE, self.BROKEN],
                                                           goes_too=["linux-generic-hwe-24.04"])
        self.assertEqual("install", calls[-1][1])
        self.assertIn("linux-generic-hwe-24.04", events[-1]["line"])

    def test_taking_back_that_fails_is_told(self) -> None:
        (ok, _restart, _packages, error), _calls, events, _run = self.failed_install(
            [self.BEFORE, self.BROKEN], apt_codes=(0, 100, 100))
        self.assertEqual((False, "apt"), (ok, error))
        self.assertIn("could not be removed again", events[-1]["line"])

    def test_a_driver_that_dkms_only_skipped_is_not_installed_either(self) -> None:
        """With old_kernel's switch dkms ignores a driver that does not build, and apt ends with 0."""

        whole = {**self.BEFORE, "broadcom-sta-dkms": "ii"}
        for unbuilt, ends in ((["broadcom-sta/6.30"], (False, "apt")), ([], (True, ""))):
            with self.subTest(unbuilt), mock.patch.object(helper, "_unbuilt", side_effect=[set(), set(unbuilt)]):
                (ok, _restart, _packages, error), calls, _events, _run = self.failed_install([self.BEFORE, whole],
                                                                                             apt_codes=(0, 0, 0))
                self.assertEqual(ends, (ok, error))
                self.assertEqual("install" if ok else "purge", calls[-1][1])

    MODULES = "linux-modules-nvidia-580-open-generic-hwe-24.04"

    def nvidia_install(self, *, failing=(), kernels=("7.0.0-56-generic",), kept="", headers=True):
        """NVIDIA's driver with ready-made modules, those of a kernel that is not here yet."""

        detect = FakeDetect({"nvidia-driver-580-open": {}},
                            {("nvidia:580-open", False): ["nvidia-driver-580-open", self.MODULES]})
        trial = mock.patch.object(helper.dkms_trial, "failing",
                                  **({"side_effect": failing} if isinstance(failing, Exception)
                                     else {"return_value": list(failing)}))
        known = mock.patch.object(helper, "_known", return_value=headers)
        with trial as tried, known, mock.patch.object(helper, "needs", return_value=helper.Needs(1, 1, kernels)), \
                mock.patch.object(helper.old_kernel, "kept", return_value=kept), \
                mock.patch.object(helper.os, "uname", return_value=mock.Mock(release="6.14.0-37-generic")):
            result, calls, events, _run = self.run_install(["nvidia:580-open"], online=True, detect=detect)
        return result, calls[-1], events, tried

    WITH_KERNEL = ["nvidia-driver-580-open", MODULES, "linux-generic-hwe-24.04"]
    BUILT_HERE = ["nvidia-driver-580-open", "nvidia-dkms-580-open", "linux-headers-6.14.0-37-generic"]

    def test_nvidia_brings_no_kernel_in_that_another_driver_does_not_build_for(self) -> None:
        for why in (["evdi/1.14.2"], helper.dkms_trial.NotTried("no headers")):
            with self.subTest(why):
                result, install, _events, tried = self.nvidia_install(failing=why)
                self.assertEqual("7.0.0-56-generic", tried.call_args.args[0])
                self.assertEqual(self.BUILT_HERE, install[install.index("--") + 1:])
                self.assertEqual((True, True, self.BUILT_HERE, ""), result)

    def test_nvidia_with_the_kernel_when_every_driver_builds(self) -> None:
        for kernels in (("7.0.0-56-generic",), ()):
            result, install, _events, tried = self.nvidia_install(kernels=kernels)
            self.assertEqual(self.WITH_KERNEL, install[install.index("--") + 1:])
            self.assertEqual(len(kernels), tried.call_count)

    def test_nvidia_on_a_kernel_that_is_kept_for_a_driver(self) -> None:
        """The ready-made modules are those of the newer kernel, which is there and does not start."""

        _result, install, _events, tried = self.nvidia_install(kernels=(), kept="6.14.0-37-generic")
        self.assertEqual(self.BUILT_HERE, install[install.index("--") + 1:])
        tried.assert_not_called()

    def test_nvidia_that_can_only_come_with_the_kernel(self) -> None:
        result, last, events, _tried = self.nvidia_install(failing=["evdi/1.14.2"], headers=False)
        self.assertEqual((False, False, [], "kernel"), result)
        self.assertEqual("update", last[1])
        self.assertTrue(any("evdi/1.14.2" in event.get("line", "") for event in events))

    def test_main_needs_root(self) -> None:
        with mock.patch.object(helper.os, "geteuid", return_value=1000), redirect_stdout(io.StringIO()), \
                mock.patch("sys.stderr", new=io.StringIO()):
            self.assertEqual(helper.EXIT_USAGE, helper.main(["install", "bcmwl-kernel-source"]))


if __name__ == "__main__":
    unittest.main()
