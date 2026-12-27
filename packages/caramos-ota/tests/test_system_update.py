"""Tests for caramos_ota.system_update: one run of the background system updates, with a fake command runner."""

import fcntl
import contextlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from caramos_ota import auto_update  # noqa: E402
from caramos_ota import dkms_trial, handover_download, old_kernel, own_apps, release_packages, system_update_apt  # noqa: E402
from caramos_ota import system_update as su  # noqa: E402
from caramos_ota.system_update_plan import Pkg, Plan  # noqa: E402
from host_files import engine_of_this_series as setUpModule  # noqa: E402,F401

SECURITY = ("noble-security",)
UPDATES = ("noble-updates",)
KERNEL = "6.14.0-37-generic"
KERNEL_MEMBERS = ("linux-image-generic-hwe-24.04", "linux-modules-6.14.0-37-generic",
                  "linux-headers-6.14.0-37-generic")
NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
BUSY = "E: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 4242 (apt-get)"


def pkg(name, origins=UPDATES, *, removes=(), ppa=False, needs_held=()):
    return Pkg(name, "1", "2", origins, False, False, False, removes, ppa, needs_held)


class FakeRunner:
    """Stands for run_command: records every command, answers (0, "") unless a rule says otherwise.

    on(needles, *replies): a command that has all the needles as arguments gets the replies in turn (the last one
    stays). The first rule that matches answers.
    """

    def __init__(self):
        self.calls = []
        self.rules = []

    def on(self, needles, *replies):
        self.rules.append([tuple(needles), list(replies)])

    def __call__(self, command_line, **_kwargs):
        self.calls.append(list(command_line))
        for needles, replies in self.rules:
            if all(needle in command_line for needle in needles):
                return replies.pop(0) if len(replies) > 1 else replies[0]
        return 0, ""

    def with_arg(self, word):
        return [call for call in self.calls if word in call]

    def installs(self):
        """The package names of each apt-get install."""

        return [call[call.index("-y") + 1:] for call in self.calls if "install" in call and "apt-get" in call]


class RunTestCase(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.power = root / "power_supply"
        self.power.mkdir()
        self.state_file = root / "system-update.json"
        self.notice = root / "reboot-required-notice"
        self.settings = root / "auto-update.conf"
        self.runner = FakeRunner()
        self.snapshot = su.Snapshot([], set(), KERNEL)
        self.now = NOW
        self.logs = []
        self.lock = root / "lock"
        self.enterContext(patch.object(auto_update, "SETTINGS_FILE", self.settings))
        self.enterContext(patch.object(auto_update, "LOCK_FILE", self.lock))
        for name, value in (("STATE_FILE", self.state_file), ("NOTICE_FILE", self.notice),
                            ("POWER_SUPPLY", self.power), ("run_command", self.runner),
                            ("read_cache", lambda: self.snapshot), ("_now", lambda: self.now)):
            self.enterContext(patch.object(su, name, value))
        for level in ("info", "warn", "error"):
            self.enterContext(patch.object(su, f"log_{level}", lambda message, level=level: self.logs.append(
                f"{level}: {message}")))
        # Launchpad builds without python3-apt; shortage() asks it for the folder of the archives.
        self.archives = root / "archives"     # not the computer's own: empty_apt_cache() looks into it
        self.archives.mkdir()
        self.prepared = root / "handover.json"    # handover_download.STATE: not there unless a test writes it
        self.enterContext(patch.object(su, "HANDOVER_PREPARED", self.prepared))
        self.enterContext(patch.object(handover_download, "STATE", self.prepared))
        config = SimpleNamespace(find_dir=lambda _name: f"{self.archives}/")
        self.enterContext(patch.dict(sys.modules, {"apt_pkg": SimpleNamespace(config=config),
                                                   "apt": SimpleNamespace(Cache=lambda: None)}))
        # Neither the packages nor the DKMS modules of the computer that runs the tests (KernelWaitsTests has its own).
        self.enterContext(patch.object(su, "reckon", return_value=None))
        self.enterContext(patch.object(dkms_trial, "failing", return_value=[]))
        self.enterContext(patch.object(dkms_trial, "sweep"))
        self.enterContext(patch.object(old_kernel, "ROOT", root))
        self.enterContext(patch.object(su.shutil, "which", lambda name: f"/usr/bin/{name}"))
        # No handover to the CaramOS packages has begun (HandoverCleanupTests asks the real one).
        self.begun = patch.object(auto_update, "handover_begun", return_value=False)
        self.begun.start()
        self.addCleanup(self.begun.stop)

    def state(self):
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def write_state(self, **values):
        self.state_file.write_text(json.dumps(values), encoding="utf-8")

    def packages(self, *packages, auto=()):
        self.snapshot = su.Snapshot(list(packages), set(auto), KERNEL)

    def supply(self, name, kind, online=None):
        folder = self.power / name
        folder.mkdir()
        (folder / "type").write_text(f"{kind}\n", encoding="utf-8")
        if online is not None:
            (folder / "online").write_text(f"{online}\n", encoding="utf-8")

    def logged(self, text):
        return any(text in line for line in self.logs)


class SwitchTests(RunTestCase):
    def test_on_by_default(self):
        self.assertTrue(su.is_enabled())

    def test_off_and_on_again(self):
        su.set_enabled(False)
        self.assertTrue(self.settings.exists())
        self.assertIn("SYSTEM_UPDATES=no", self.settings.read_text(encoding="utf-8"))
        self.assertFalse(su.is_enabled())
        su.set_enabled(True)
        self.assertIn("SYSTEM_UPDATES=yes", self.settings.read_text(encoding="utf-8"))
        self.assertTrue(su.is_enabled())

    def test_turning_on_twice_is_fine(self):
        su.set_enabled(True)
        self.assertTrue(su.is_enabled())

    def test_run_with_the_switch_off_does_nothing(self):
        su.set_enabled(False)
        self.packages(pkg("a", SECURITY))
        self.assertEqual(su.run(), 0)
        self.assertEqual(self.runner.calls, [])
        self.assertTrue(self.logged("off"))
        self.assertFalse(self.state_file.exists())


class PowerTests(RunTestCase):
    def test_battery_only_is_not_ac(self):
        self.supply("BAT0", "Battery")
        self.supply("AC", "Mains", online=0)
        self.assertFalse(su.on_ac_power())

    def test_any_mains_online_is_ac(self):
        self.supply("AC", "Mains", online=0)
        self.supply("ADP1", "Mains", online=1)
        self.assertTrue(su.on_ac_power())

    def test_no_mains_supply_is_a_desktop(self):
        self.supply("BAT0", "Battery")
        self.assertTrue(su.on_ac_power())

    def test_no_power_supply_at_all_is_a_desktop(self):
        self.assertTrue(su.on_ac_power())
        self.assertTrue(su.on_ac_power(self.power / "missing"))

    def test_run_on_battery_does_nothing(self):
        self.supply("AC", "Mains", online=0)
        self.packages(pkg("a", SECURITY))
        self.assertEqual(su.run(), 0)
        self.assertEqual(self.runner.calls, [])
        self.assertTrue(self.logged("battery"))

    def test_run_on_ac_goes_on(self):
        self.supply("AC", "Mains", online=1)
        self.packages(pkg("a", SECURITY))
        self.assertEqual(su.run(), 0)
        self.assertEqual(self.runner.installs(), [["a"]])


class MeteredTests(RunTestCase):
    NMCLI = ("GENERAL.DEVICE:eth0\nGENERAL.METERED:no\n\nGENERAL.DEVICE:wlan0\nGENERAL.METERED:yes (guessed)\n\n"
             "GENERAL.DEVICE:lo\nGENERAL.METERED:unknown\n")

    def default_route(self, device):
        self.runner.on(("ip",), (0, f"default via 10.0.0.1 dev {device} proto dhcp metric 600\n"))

    def test_default_route_on_a_metered_device(self):
        self.runner.on(("nmcli",), (0, self.NMCLI))
        self.default_route("wlan0")
        self.assertTrue(su.metered())

    def test_another_device_metered_does_not_count(self):
        self.runner.on(("nmcli",), (0, self.NMCLI))
        self.default_route("eth0")
        self.assertFalse(su.metered())

    def test_nmcli_fails(self):
        self.runner.on(("nmcli",), (1, "nmcli: command not found"))
        self.default_route("wlan0")
        self.assertFalse(su.metered())

    def test_no_default_route(self):
        self.runner.on(("nmcli",), (0, self.NMCLI))
        self.assertFalse(su.metered())

    def test_run_on_a_metered_connection_does_nothing(self):
        self.runner.on(("nmcli",), (0, self.NMCLI))
        self.default_route("wlan0")
        self.packages(pkg("a", SECURITY))
        self.assertEqual(su.run(), 0)
        self.assertEqual(self.runner.with_arg("apt-get"), [])
        self.assertTrue(self.logged("metered"))


class PhaseTests(RunTestCase):
    def setUp(self):
        super().setUp()
        self.packages(pkg("sec1", SECURITY), pkg("rest1", UPDATES))

    def test_first_run_is_security(self):
        self.assertEqual(su.run(), 0)
        self.assertEqual(self.runner.installs(), [["sec1"]])
        self.assertEqual(self.state()["last_phase"], "security")
        self.assertEqual(self.state()["last_run"], NOW.isoformat(timespec="seconds"))

    def test_after_rest_comes_security(self):
        self.write_state(last_phase="rest")
        su.run()
        self.assertEqual(self.runner.installs(), [["sec1"]])
        self.assertEqual(self.state()["last_phase"], "security")

    def test_after_security_comes_rest(self):
        self.write_state(last_phase="security")
        su.run()
        self.assertEqual(self.runner.installs(), [["rest1"]])
        self.assertEqual(self.state()["last_phase"], "rest")

    def test_phase_with_nothing_falls_back_to_the_other(self):
        self.packages(pkg("rest1", UPDATES))
        self.write_state(last_phase="rest")   # security is next, and has nothing
        su.run()
        self.assertEqual(self.runner.installs(), [["rest1"]])
        self.assertEqual(self.state()["last_phase"], "rest")

    def test_nothing_in_either_phase(self):
        self.packages()
        self.write_state(last_phase="rest")
        self.assertEqual(su.run(), 0)
        self.assertEqual(self.runner.installs(), [])
        self.assertEqual(self.state()["last_phase"], "rest")
        self.assertEqual(self.state()["last_run"], NOW.isoformat(timespec="seconds"))

    def test_steps_in_order(self):
        su.run()
        firsts = [call[0] for call in self.runner.calls]
        # The metered check (nmcli) comes first; the first apt-get call refreshes the lists.
        self.assertEqual(next(call for call in self.runner.calls if call[0] == "apt-get")[-1], "update")
        self.assertLess(firsts.index("dpkg"), firsts.index("systemd-inhibit"))

    def test_only_the_install_is_inhibited(self):
        su.run()
        install = self.runner.with_arg("install")[0]
        self.assertEqual(install[:5], list(su.INHIBIT))
        self.assertIn("--what=shutdown:sleep", install)
        self.assertEqual(install[5], "apt-get")
        self.assertNotIn("systemd-inhibit", [call[0] for call in self.runner.calls if "update" in call])

    def test_apt_get_has_the_lock_timeout_and_the_dpkg_options(self):
        su.run()
        update = self.runner.with_arg("update")[0]
        self.assertIn("DPkg::Lock::Timeout=600", update)
        self.assertIn("Dpkg::Options::=--force-confold", update)


class SkippedLogTests(RunTestCase):
    """Why a package waits, for whoever reads the log of a help request."""

    def skipped(self, *packages):
        self.packages(*packages)
        self.assertEqual(su.run(), 0)
        return [line for line in self.logs if "System update skipped" in line]

    def test_an_upgrade_that_waits_for_the_caramos_ppa_names_the_package(self):
        self.assertEqual(
            self.skipped(pkg("a", SECURITY),
                         pkg("openssl", SECURITY, removes=("(needs opensc from the CaramOS PPA)",))),
            ["info: System update skipped: openssl [security] (would-remove: needs opensc from the CaramOS PPA)"])

    def test_the_other_reasons_are_named_too(self):
        self.write_state(last_phase="security")
        self.assertEqual(
            self.skipped(pkg("foo", removes=("old-lib", "old-tool")), pkg("bar", removes=("(broken dependencies)",)),
                         pkg("fcitx5", ppa=True), pkg("nvidia-driver-580", removes=("x",)), pkg("a")),
            ["info: System update skipped: bar (would-remove: broken dependencies), fcitx5 (caramos-ppa), "
             "foo (would-remove: removes old-lib, old-tool), nvidia-driver-580 (protected)"])

    def test_an_upgrade_that_needs_a_held_package_names_it(self):
        self.assertEqual(
            self.skipped(pkg("a", SECURITY), pkg("curl", SECURITY, needs_held=("libcurl4t64",)),
                         pkg("tools", SECURITY, needs_held=("libcurl4t64", "libssl3t64"))),
            ["info: System update skipped: curl [security] (needs-held: libcurl4t64), "
             "tools [security] (needs-held: libcurl4t64, libssl3t64)"])

    def test_only_the_member_that_waits_has_a_detail_in_the_kernel_group(self):
        lines = self.skipped(pkg(KERNEL_MEMBERS[0], SECURITY, removes=("(needs opensc from the CaramOS PPA)",)),
                             pkg(KERNEL_MEMBERS[1], SECURITY), pkg(KERNEL_MEMBERS[2]), pkg("a", SECURITY))
        self.assertEqual(lines, [
            "info: System update skipped: linux-headers-6.14.0-37-generic (group-blocked), "
            "linux-image-generic-hwe-24.04 [security] (would-remove: needs opensc from the CaramOS PPA), "
            "linux-modules-6.14.0-37-generic [security] (group-blocked)"])


class AptUpdateErrorTests(RunTestCase):
    def test_a_failed_source_does_not_stop_the_run(self):
        self.packages(pkg("a", SECURITY))
        self.runner.on(("apt-get", "update"), (100, "E: Release file for https://ppa.example/InRelease is not valid yet"))
        self.assertEqual(su.run(), 0)
        self.assertTrue(self.runner.with_arg("install"))


AUDIT = "The following packages are in a mess due to serious problems during installation: foo\n"


class DpkgRepairTests(RunTestCase):
    """What a killed dpkg left, before the plan. apt's simulation and the list of the PPA are given here; the real ones
    are in caramos-desktop's test_apt_repair.py."""

    REPAIR = [*su.INHIBIT, *su.APT_GET, *su.REPAIR_OPTIONS, "--fix-broken", "install", "--no-remove", "-y"]

    def setUp(self):
        super().setUp()
        self.packages(pkg("a", SECURITY))
        self.simulated = []
        self.answer = own_apps.Simulation(True, {"foo": "2"}, frozenset())
        self.ppa = {}
        listed = release_packages.ReleasePackages(frozenset({"caramos-branding"}), {"fcitx5": "2"}, {}, "1.7.0")
        for name, value in (("simulate", self.simulate), ("ppa_package_names", lambda: set(self.ppa)),
                            ("ppa_candidates", lambda names: {n: self.ppa[n] for n in names if n in self.ppa}),
                            ("installed_engine", lambda: "1.7.0-0caramos1")):
            self.enterContext(patch.object(own_apps, name, value))
        self.enterContext(patch.object(release_packages, "load", lambda: listed))

    def simulate(self, specs, **options):
        self.simulated.append((specs, options))
        return self.answer

    def audits(self, *outputs):
        self.runner.on(("dpkg", "--audit"), *[(0, output) for output in outputs])

    def broken(self):
        self.runner.on(("check",), (100, "E: Unmet dependencies. Try 'apt --fix-broken install' with no packages"))

    def repairs(self):
        return [call for call in self.runner.calls if "--fix-broken" in call]

    def assert_waits(self, reason):
        """Refused: nothing is installed, not the plan either (apt would bring the refused packages along), one line
        in the log says why, and the run has not failed."""

        self.logs.clear()
        self.assertEqual(su.run(), 0)
        self.assertEqual([], self.runner.installs())
        lines = [line for line in self.logs if "System update waits" in line]
        self.assertEqual(1, len(lines), self.logs)
        self.assertIn(reason, lines[0])
        self.assertEqual([], [line for line in self.logs if line.startswith("error")])
        self.assertEqual(0, self.state()["failures"])
        self.assertNotIn("last_phase", self.state())

    def test_half_configured_dpkg_is_repaired_before_the_install(self):
        self.audits("The following packages are only half configured: foo\n", "")
        self.assertEqual(su.run(), 0)
        names = [call[0] for call in self.runner.calls]
        self.assertNotIn("apt-get", names[:names.index("nmcli")] if "nmcli" in names else [])
        self.assertLess(self.runner.calls.index(["dpkg", *su.DPKG_CONFIGURE[1:]]), names.index("systemd-inhibit"))

    def test_clean_dpkg_is_left_alone(self):
        su.run()
        self.assertEqual(self.runner.with_arg("--configure"), [])
        self.assertEqual([], self.simulated)

    def test_a_package_that_never_configures_stops_the_run(self):
        # Its postinst always fails: apt has nothing to install for it.
        self.answer = own_apps.Simulation(True, {}, frozenset())
        self.audits(AUDIT)
        self.runner.on(("--configure",), (1, "dpkg: error"))
        self.assertEqual(su.run(), 1)
        self.assertEqual(self.runner.installs(), [])
        self.assertEqual(self.state()["failures"], 1)
        self.assertTrue(self.logged("error: "))

    def test_a_kernel_without_its_driver_is_finished_and_the_run_goes_on(self):
        """Stuck since an earlier version took the kernel: dpkg is asked again once old_kernel has prepared it."""

        self.audits(AUDIT, "")
        self.runner.on(("--configure",), (1, "dpkg: error"), (0, ""))
        with patch.object(old_kernel, "free", return_value=True), \
                patch.object(old_kernel, "waiting_for", return_value=["evdi/1.14"]):
            self.assertEqual(su.run(), 0)
        self.assertEqual(2, len(self.runner.with_arg("--configure")))
        self.assertEqual([["a"]], self.runner.installs())
        self.assertEqual("dkms-does-not-build: evdi/1.14", self.state()["waits"])

    def test_no_old_kernel_is_kept_on_a_computer_that_mint_moved(self):
        """Its kernels are those of Mint 27: this caramos-ota pins none there. A pin from before still goes."""

        self.audits(AUDIT, "")
        self.runner.on(("--configure",), (1, "dpkg: error"))
        with patch.object(su, "moved_by_mint", return_value=True), \
                patch.object(old_kernel, "free", return_value=True) as free, \
                patch.object(old_kernel, "look_again") as look:
            self.assertEqual(su.run(), 0)
        free.assert_not_called()
        self.assertEqual(1, len(self.runner.with_arg("--configure")))
        look.assert_called()

    def test_a_kernel_finished_by_hand_is_looked_at_on_every_run_but_on_mint_27(self):
        for moved in (False, True):
            with self.subTest(moved=moved), patch.object(su, "moved_by_mint", return_value=moved), \
                    patch.object(old_kernel, "hold", return_value=False) as hold:
                self.assertEqual(su.run(), 0)
                self.assertEqual(not moved, hold.called)

    def test_a_fault_in_old_kernel_leaves_the_run_as_it_was(self):
        with patch.object(old_kernel, "look_again", side_effect=ValueError("x")):
            self.assertEqual(su.run(), 0)
        self.assertEqual([["a"]], self.runner.installs())
        self.assertTrue(self.logged("old_kernel.look_again failed"))

    def test_a_package_that_a_killed_dpkg_left_half_installed_is_put_right_before_the_plan(self):
        # dpkg --configure -a ends well and leaves it; apt then refuses every install, those of CaramOS too.
        self.audits("network-manager must be reinstalled\n")
        self.broken()
        self.assertEqual(su.run(), 0)
        self.assertEqual([self.REPAIR], self.repairs())
        self.assertLess(self.runner.calls.index(["dpkg", *su.DPKG_CONFIGURE[1:]]),
                        self.runner.calls.index(self.REPAIR))
        self.assertEqual(self.runner.installs()[-1], ["a"])
        self.assertEqual(2, len(self.runner.with_arg("--no-remove")))

    def test_the_repair_runs_though_dpkg_configure_failed(self):
        """A package unpacked new whose library is still old or half installed: dpkg cannot configure it before the
        repair, which is the way out of it."""

        for check in (100, 0):   # 0 when apt has an archive for the half-installed library: it plans that first
            with self.subTest(check=check):
                self.runner.calls.clear()
                self.runner.rules.clear()
                self.audits(AUDIT, AUDIT, "")
                self.runner.on(("--configure",), (1, "dpkg: dependency problems prevent configuration of user"))
                self.runner.on(("check",), (check, ""))
                self.assertEqual(su.run(), 0)
                self.assertEqual([self.REPAIR], self.repairs())
                self.assertEqual(self.runner.installs()[-1], ["a"])

    def test_the_run_stops_when_the_repair_did_not_help_dpkg(self):
        self.audits(AUDIT)
        self.runner.on(("--configure",), (1, "dpkg: error"))
        self.assertEqual(su.run(), 1)
        self.assertEqual([self.REPAIR], self.repairs())
        self.assertEqual(1, len(self.runner.with_arg("install")))

    def test_a_half_installed_package_that_nothing_needs(self):
        # dpkg --configure -a and apt-get check both end well.
        self.audits("foo must be reinstalled\n")
        self.assertEqual(su.run(), 0)
        self.assertEqual([self.REPAIR], self.repairs())

    def test_two_versions_side_by_side_are_put_right_though_dpkg_says_nothing(self):
        # The daily check has run dpkg --configure -a before this run.
        self.broken()
        self.assertEqual(su.run(), 0)
        self.assertEqual([self.REPAIR], self.repairs())
        self.assertEqual(self.runner.installs()[-1], ["a"])

    def test_apt_is_not_asked_to_repair_what_is_whole(self):
        self.audits("half configured\n", "")
        self.assertEqual(su.run(), 0)
        self.assertEqual([], self.repairs())
        self.assertEqual([], self.simulated)

    def test_a_repair_with_nothing_to_install_does_not_run(self):
        # dpkg --audit also names packages that lack a file of its database, for ever.
        self.answer = own_apps.Simulation(True, {}, frozenset())
        self.audits("missing the md5sums control file\n")
        self.assertEqual(su.run(), 0)
        self.assertEqual([], self.repairs())
        self.assertEqual(self.runner.installs(), [["a"]])

    def test_a_repair_that_apt_cannot_do_leaves_the_run_as_it_was(self):
        self.answer = own_apps.Simulation(False, {}, frozenset(), "E: foreign needs to be reinstalled")
        self.audits("foreign must be reinstalled\n")
        self.broken()
        self.assertEqual(su.run(), 0)
        self.assertTrue(self.logged("foreign needs to be reinstalled"))
        self.assertEqual([], self.repairs())
        self.assertEqual(self.runner.installs(), [["a"]])

    def test_a_repair_that_fails_is_logged(self):
        self.broken()
        self.runner.on(("--fix-broken",), (100, "E: Sub-process /usr/bin/dpkg returned an error code (1)"))
        self.assertEqual(su.run(), 0)
        self.assertTrue(self.logged("--fix-broken install failed"))

    def test_what_is_simulated_is_what_runs(self):
        self.broken()
        su.run()
        self.assertEqual([([], {"fix_broken": True, "options": ("--no-install-recommends",)})], self.simulated)
        self.assertIn("--no-install-recommends", self.REPAIR)
        for option in (*own_apps.KEEP_UNNEEDED, *own_apps.DO_NOT_WAIT):
            self.assertIn(option, self.REPAIR)
        # apt takes the last of two: this one does not wait for dpkg's lock.
        self.assertGreater(self.REPAIR.index("DPkg::Lock::Timeout=0"), self.REPAIR.index("DPkg::Lock::Timeout=600"))

    def test_another_program_began_after_the_simulation(self):
        self.broken()
        self.runner.on(("--fix-broken",), (100, BUSY))
        self.assertEqual(su.run(), su.EXIT_RETRY)

    def test_the_repair_never_goes_above_the_release_of_the_installed_caramos_ota(self):
        """The archive has the next release already, whose turn has not come or which was stopped."""

        self.broken()
        for name, version, reason in (("caramos-branding", "1.7.0.1-0caramos1", "lists 1.7.0+"),
                                      ("fcitx5", "3", "lists 2"), ("veyon", "1", "does not list"),
                                      ("caramos-ota", "1.7.0.1-0caramos1", "it would bring in caramos-ota")):
            with self.subTest(name=name):
                self.ppa = {name: version}
                self.answer = own_apps.Simulation(True, {"foo": "2", name: version}, frozenset())
                self.assert_waits(reason)

    def test_a_refusal_after_dpkg_configure_failed_is_no_failure_either(self):
        self.audits(AUDIT)
        self.runner.on(("--configure",), (1, "dpkg: dependency problems"))
        self.ppa = {"fcitx5": "3"}
        self.answer = own_apps.Simulation(True, {"fcitx5": "3"}, frozenset())
        self.assert_waits("lists 2")

    def test_caramos_packages_of_the_installed_release_are_repaired(self):
        self.broken()
        self.ppa = {"caramos-branding": "1.7.0-0caramos2", "fcitx5": "2"}
        self.answer = own_apps.Simulation(True, dict(self.ppa), frozenset())
        self.assertEqual(su.run(), 0)
        self.assertEqual([self.REPAIR], self.repairs())

    def test_the_repair_removes_nothing(self):
        self.broken()
        self.answer = own_apps.Simulation(True, {}, frozenset({"by-hand"}))
        self.assert_waits("it would remove by-hand")

    def test_a_list_that_cannot_be_read_lets_nothing_in(self):
        self.broken()
        with patch.object(own_apps, "ppa_package_names", side_effect=OSError("could not read the APT list")):
            self.assert_waits("could not read the APT list")

    def test_without_a_list_of_the_ppa_ubuntus_packages_are_repaired(self):
        self.broken()
        with patch.object(own_apps, "ppa_candidates", side_effect=OSError("no package list")):
            self.assertEqual(su.run(), 0)
        self.assertEqual([self.REPAIR], self.repairs())


class AutoMarkTests(RunTestCase):
    def test_auto_marks_are_restored_after_the_install(self):
        self.packages(pkg("lib1", SECURITY), pkg("app1", SECURITY), auto={"lib1", "other"})
        su.run()
        marks = [call for call in self.runner.calls if call[:2] == ["apt-mark", "auto"]]
        self.assertEqual(marks, [["apt-mark", "auto", "lib1"]])
        self.assertGreater(self.runner.calls.index(marks[0]), self.runner.calls.index(
            next(call for call in self.runner.calls if "install" in call)))

    def test_nothing_auto_no_apt_mark(self):
        self.packages(pkg("app1", SECURITY), auto={"other"})
        su.run()
        self.assertEqual(self.runner.with_arg("apt-mark"), [])

    def test_failed_install_restores_nothing(self):
        self.packages(pkg("lib1", SECURITY), auto={"lib1"})
        self.runner.on(("install",), (1, "E: broken"))
        self.assertEqual(su.run(), 1)
        self.assertEqual(self.runner.with_arg("apt-mark"), [])


class HalvingTests(RunTestCase):
    NAMES = ("pkg-a", "pkg-b", "pkg-c", "pkg-d")

    def setUp(self):
        super().setUp()
        self.packages(*(pkg(name) for name in self.NAMES), auto=self.NAMES)
        self.write_state(last_phase="security")

    def test_exit_100_retries_in_two_halves(self):
        self.runner.on(self.NAMES + ("install",), (100, "E: Unable to correct problems"))
        self.assertEqual(su.run(), 0)
        self.assertEqual(self.runner.installs(), [list(self.NAMES), ["pkg-a", "pkg-b"], ["pkg-c", "pkg-d"]])
        self.assertEqual(self.state()["failures"], 0)

    def test_the_half_that_fails_is_logged(self):
        self.runner.on(self.NAMES + ("install",), (100, "E: conflict"))
        self.runner.on(("pkg-c", "install"), (100, "E: conflict"))
        self.assertEqual(su.run(), 1)
        self.assertTrue(self.logged("error: System update: this part failed (exit code 100): pkg-c, pkg-d"))
        self.assertFalse(self.logged("pkg-a, pkg-b"))
        self.assertEqual(self.state()["failures"], 1)
        # Only what installed goes back to auto.
        self.assertEqual(self.runner.with_arg("apt-mark"), [["apt-mark", "auto", "pkg-a", "pkg-b"]])

    def test_each_half_is_tried_once(self):
        self.runner.on(("install",), (100, "E: conflict"))
        self.assertEqual(su.run(), 1)
        self.assertEqual(len(self.runner.installs()), 3)

    def test_another_exit_code_is_not_split(self):
        self.runner.on(("install",), (1, "E: something else"))
        self.assertEqual(su.run(), 1)
        self.assertEqual(len(self.runner.installs()), 1)

    def test_one_package_cannot_be_split(self):
        self.packages(pkg("pkg-a"))
        self.runner.on(("install",), (100, "E: conflict"))
        self.assertEqual(su.run(), 1)
        self.assertEqual(len(self.runner.installs()), 1)

    def test_the_kernel_group_is_never_split(self):
        names = ["pkg-a", "pkg-b", "pkg-c", *KERNEL_MEMBERS]
        self.assertEqual(su.split_for_retry(names), [["pkg-a", "pkg-b"], ["pkg-c"], list(KERNEL_MEMBERS)])
        self.assertEqual(su.split_for_retry(list(KERNEL_MEMBERS)), [list(KERNEL_MEMBERS)])

    def test_failures_go_back_to_zero_after_a_good_run(self):
        self.write_state(last_phase="security", failures=3)
        self.assertEqual(su.run(), 0)
        self.assertEqual(self.state()["failures"], 0)


class CleanupTests(RunTestCase):
    def cleanup_calls(self):
        return self.runner.with_arg("autoremove"), self.runner.with_arg("--unused")

    def test_never_cleaned_runs_the_cleanup(self):
        self.assertEqual(su.run(), 0)
        autoremove, flatpak = self.cleanup_calls()
        self.assertEqual(len(autoremove), 1)
        self.assertEqual(autoremove[0][-2:], ["autoremove", "-y"])
        self.assertIn("Dpkg::Options::=--force-confdef", autoremove[0])
        self.assertEqual(flatpak, [["flatpak", "uninstall", "--unused", "-y", "--noninteractive"]])
        self.assertEqual(self.state()["last_cleanup"], NOW.isoformat(timespec="seconds"))

    def test_cleaned_a_day_ago_waits(self):
        self.write_state(last_cleanup=(NOW - timedelta(days=1)).isoformat())
        su.run()
        self.assertEqual(self.cleanup_calls(), ([], []))
        self.assertEqual(self.state()["last_cleanup"], (NOW - timedelta(days=1)).isoformat())

    def test_cleaned_eight_days_ago_runs(self):
        self.write_state(last_cleanup=(NOW - timedelta(days=8)).isoformat())
        su.run()
        self.assertEqual(len(self.cleanup_calls()[0]), 1)

    def test_without_flatpak(self):
        with patch.object(su.shutil, "which", lambda name: None):
            su.run()
        autoremove, flatpak = self.cleanup_calls()
        self.assertEqual((len(autoremove), flatpak), (1, []))

    def test_failed_autoremove_is_tried_again_next_run(self):
        self.runner.on(("autoremove",), (1, "E: nope"))
        self.assertEqual(su.run(), 0)
        self.assertNotIn("last_cleanup", self.state())
        self.assertEqual(self.cleanup_calls()[1], [])

    def test_no_cleanup_after_a_failed_install(self):
        self.packages(pkg("a", SECURITY))
        self.runner.on(("install",), (1, "E: broken"))
        su.run()
        self.assertEqual(self.cleanup_calls(), ([], []))

    def test_busy_cleanup_waits_without_failing(self):
        self.runner.on(("autoremove",), (100, BUSY))
        self.assertEqual(su.run(), 0)
        self.assertNotIn("last_cleanup", self.state())


class HandoverCleanupTests(RunTestCase):
    """A cut before apt unpacked caramos-desktop-<edition> leaves the other packages of the handover marked as
    automatically installed with nothing that needs them: autoremove would take CaramOS away (vm-cin1, finding 1)."""

    def setUp(self):
        super().setUp()
        self.begun.stop()       # the real one
        from caramos_ota import handover

        self.handover = handover
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(handover, "BEGUN", folder / "handover-begun"))
        self.enterContext(patch.object(handover.seed, "runs_on_packages", return_value=False))
        # Without the record, handover.begun() asks dpkg: none of the packages is there.
        self.enterContext(patch.object(handover, "_states", return_value={}))
        # What it does: test_boot_update.HandoverMarkTests.
        self.keep = self.enterContext(patch.object(auto_update, "keep_handover_packages"))
        # What it does: test_handover_download (the kernels autoremove names, nothing else).
        self.kernels = self.enterContext(patch.object(handover_download, "_remove_old_kernels", return_value=False))

    def calls(self):
        return self.runner.with_arg("autoremove"), self.runner.with_arg("--unused")

    def test_no_autoremove_while_the_handover_has_begun(self):
        self.handover.begin("1.7.0", asked=["caramos-desktop-cinnamon=1.7.0-0caramos1"], reinstall=[],
                            without_meta=False)
        self.assertEqual(su.run(), 0)
        autoremove, flatpak = self.calls()
        self.assertEqual([], autoremove)
        self.assertEqual(1, len(flatpak))            # harmless: it goes on
        self.assertNotIn("last_cleanup", self.state())   # the cleanup comes once the handover has ended
        self.assertTrue(self.logged("no apt-get autoremove while the handover"))
        # The marks again: the start may have found apt busy, and a person's own autoremove takes unmarked packages.
        self.keep.assert_called_once_with()
        # The old kernels go all the same: the system update goes on installing new ones, and a handover that never
        # ends would fill a small /boot (review of #455, M5).
        self.kernels.assert_called_once_with(who="System update")
        # The next day the record is still there: still none.
        self.now = NOW + timedelta(days=1)
        su.run()
        self.assertEqual([], self.calls()[0])

    def test_a_shutdown_while_the_kernels_go(self):
        """finishing_before_stopping raises SystemExit once apt-get is done; this update finishes and saves its state."""
        self.handover.begin("1.7.0", asked=["caramos-desktop-cinnamon=1.7.0-0caramos1"], reinstall=[],
                            without_meta=False)
        self.kernels.side_effect = SystemExit(143)
        self.assertEqual(su.run(), 0)
        self.assertEqual(1, len(self.calls()[1]))
        self.assertIn("last_run", self.state())

    def test_after_the_handover_the_cleanup_comes_at_once(self):
        self.handover.begin("1.7.0", asked=["caramos-desktop-cinnamon=1.7.0-0caramos1"], reinstall=[],
                            without_meta=False)
        su.run()
        self.handover.finished()
        self.now = NOW + timedelta(days=1)
        su.run()
        self.assertEqual(1, len(self.calls()[0]))
        self.assertEqual(self.state()["last_cleanup"], self.now.isoformat(timespec="seconds"))

    def test_without_a_handover_nothing_changes(self):
        su.run()
        self.assertEqual(1, len(self.calls()[0]))
        self.assertFalse(self.logged("no apt-get autoremove"))
        self.keep.assert_not_called()
        self.kernels.assert_not_called()   # autoremove takes them

    def test_old_kernels_that_cannot_go_stop_nothing(self):
        self.handover.begin("1.7.0", asked=["caramos-desktop-cinnamon=1.7.0-0caramos1"], reinstall=[],
                            without_meta=False)
        self.kernels.side_effect = OSError("no apt-get")
        self.assertEqual(su.run(), 0)
        self.assertEqual(1, len(self.calls()[1]))   # the Flatpak part goes on
        self.assertTrue(self.logged("the old kernels"))


class RebootNoticeTests(RunTestCase):
    def kernel_group(self, origins):
        return [pkg(name, origins) for name in KERNEL_MEMBERS]

    def test_kernel_group_installed_writes_the_release(self):
        self.packages(*self.kernel_group(SECURITY), pkg("a", SECURITY))
        self.assertEqual(su.run(), 0)
        self.assertEqual(self.notice.read_text(encoding="utf-8"), f"{KERNEL}\n")

    def test_the_old_kernel_is_looked_at_before_the_plan_and_after_a_new_kernel(self):
        """The driver builds for the one that just came: the restart that the notice asks for has to start it."""

        self.packages(*self.kernel_group(SECURITY), pkg("a", SECURITY))
        with patch.object(old_kernel, "look_again") as look:
            su.run()
            self.assertEqual(2, look.call_count)
            self.packages(pkg("a", SECURITY))
            su.run()
        self.assertEqual(3, look.call_count)

    def test_no_kernel_no_notice(self):
        self.packages(pkg("a", SECURITY))
        su.run()
        self.assertFalse(self.notice.exists())

    def test_failed_kernel_install_writes_nothing(self):
        self.packages(*self.kernel_group(SECURITY))
        self.runner.on(("install",), (1, "E: broken"))
        su.run()
        self.assertFalse(self.notice.exists())

    def test_kernel_group_that_failed_in_the_retry_writes_nothing(self):
        self.packages(*self.kernel_group(SECURITY), pkg("a", SECURITY))
        self.runner.on(("install", "a", KERNEL_MEMBERS[0]), (100, "E: conflict"))
        self.runner.on(("install", KERNEL_MEMBERS[0]), (100, "E: conflict"))
        su.run()
        self.assertFalse(self.notice.exists())

    def test_kernel_group_in_the_other_phase_waits(self):
        self.packages(*self.kernel_group(UPDATES), pkg("a", SECURITY))
        su.run()   # first run: security, without the kernel group
        self.assertFalse(self.notice.exists())
        self.assertEqual(self.runner.installs(), [["a"]])

    def test_nothing_reboots(self):
        self.packages(*self.kernel_group(SECURITY))
        su.run()
        self.assertEqual([call for call in self.runner.calls if call[0] in ("reboot", "shutdown", "systemctl")], [])


class BusyTests(RunTestCase):
    def test_busy_apt_update_is_exit_75(self):
        self.packages(pkg("a", SECURITY))
        self.runner.on(("update",), (100, BUSY))
        self.assertEqual(su.run(), 75)
        self.assertEqual(self.runner.installs(), [])
        self.assertFalse(self.state_file.exists())
        self.assertTrue(self.logged("busy"))

    def test_busy_install_is_exit_75_without_halving(self):
        self.packages(pkg("a", SECURITY), pkg("b", SECURITY))
        self.runner.on(("install",), (100, BUSY))
        self.assertEqual(su.run(), 75)
        self.assertEqual(len(self.runner.installs()), 1)
        self.assertFalse(self.state_file.exists())

    def test_busy_dpkg_repair_is_exit_75(self):
        self.packages(pkg("a", SECURITY))
        self.runner.on(("dpkg", "--audit"), (0, "half configured\n"))
        # The words of dpkg 1.22, then those of 1.23.
        words = [f"dpkg: error: dpkg {lock} lock was locked by {holder} process with pid 7"
                 for lock in ("frontend", "database") for holder in ("another", "/usr/bin/apt-get")]
        self.runner.on(("--configure",), *((2, each) for each in words))
        for each in words:
            with self.subTest(each):
                self.assertEqual(su.run(), 75)

    def test_a_script_that_runs_dpkg_is_an_error(self):
        """At every try, so nobody would ever hear of it if it meant "busy"."""

        self.packages(pkg("a", SECURITY))
        self.runner.on(("dpkg", "--audit"), (0, "half configured\n"))
        self.runner.on(("--configure",), (1, "Setting up outer (1) ...\ndpkg: error: dpkg frontend lock was locked by "
                                             "another process with pid 55\ndpkg: error processing package outer "
                                             "(--configure):\n"))
        self.assertEqual(su.run(), su.EXIT_ERROR)
        self.assertFalse(self.logged("busy"))

    def test_ota_lock_of_another_run_is_exit_75(self):
        """An update that somebody started, or the conversion of a Linux Mint computer, installs packages between two of
        its own steps."""
        self.packages(pkg("curl"))
        with self.lock.open("w", encoding="utf-8") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            self.assertEqual(su.run(), 75)
            self.assertFalse([call for call in self.runner.calls if {"apt-get", "dpkg"} & set(call)])
            self.assertFalse(self.state_file.exists())
            self.assertTrue(self.logged("holds the CaramOS update lock"))
        self.assertEqual(su.run(), 0)
        self.assertEqual(self.runner.installs(), [["curl"]])

    def test_the_trial_run_of_the_upgrade_is_not_disturbed(self):
        """caramos-upgrade tries the whole upgrade in about 20 minutes. A package that changes meanwhile makes it look,
        download and try anew."""
        self.packages(pkg("curl"))
        lock = Path(self.enterContext(tempfile.TemporaryDirectory())) / "caramos-upgrade.lock"
        with patch.object(su, "UPGRADE_LOCK", lock):
            with lock.open("w", encoding="utf-8") as upgrade:
                fcntl.flock(upgrade, fcntl.LOCK_EX)
                self.assertEqual(su.run(), 75)
                self.assertEqual(self.runner.installs(), [])
                self.assertTrue(self.logged("the next CaramOS is being prepared"))
            self.assertEqual(su.run(), 0)    # the file stays, the lock is gone
        self.assertEqual(self.runner.installs(), [["curl"]])

    def test_a_window_that_stays_open_does_not_keep_the_fixes_away(self):
        """The window of caramos-upgrade holds the lock for as long as it is open, which can be weeks."""
        self.packages(pkg("curl", SECURITY))
        lock = Path(self.enterContext(tempfile.TemporaryDirectory())) / "caramos-upgrade.lock"
        with patch.object(su, "UPGRADE_LOCK", lock), lock.open("w", encoding="utf-8") as upgrade:
            fcntl.flock(upgrade, fcntl.LOCK_EX)
            for hours in (0, 24, 24, 23):
                self.now += timedelta(hours=hours)
                self.assertEqual(su.run(), 75)
            self.assertEqual(self.runner.installs(), [])
            self.now += timedelta(hours=1)
            self.assertEqual(su.run(), 0)
            self.assertEqual(self.runner.installs(), [["curl"]])
            self.now += timedelta(hours=24)
            self.assertEqual(su.run(), 75, "the days are counted anew after a run")
            self.now -= timedelta(days=900)
            self.assertEqual(su.run(), 0, "a clock that was wrong does not make it wait for years")

    def test_a_run_that_is_not_due_does_not_come_back_for_the_lock(self):
        self.supply("AC", "Mains", 0)
        with self.lock.open("w", encoding="utf-8") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            self.assertEqual(su.run(), 0)

    def test_ota_lock_is_only_asked_for(self):
        """Kept, it would shut the Update Center for as long as the run takes."""

        def read_cache():
            with self.lock.open("w", encoding="utf-8") as other:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return su.Snapshot([pkg("curl")], set(), KERNEL)

        self.lock.touch()
        with patch.object(su, "read_cache", read_cache):
            self.assertEqual(su.run(), 0)
        self.assertEqual(self.runner.installs(), [["curl"]])

    def test_other_failure_is_not_75(self):
        self.packages(pkg("a", SECURITY))
        self.runner.on(("install",), (1, "E: Unable to locate package"))
        self.assertEqual(su.run(), 1)


class KernelWaitsTests(RunTestCase):
    """A kernel that this computer could not start, or not use, is no part of the run; everything else is."""

    MIB = su.diskspace.MIB

    def kernel_run(self, *, failing=(), lacking=(), kernels=(KERNEL,)):
        self.packages(pkg("bash"), *(pkg(name) for name in KERNEL_MEMBERS))
        need = su.diskspace.Needs(1, 1, kernels)
        with patch.object(dkms_trial, "failing", return_value=list(failing)) as trial, \
                patch.object(su, "reckon", side_effect=lambda names: None if "bash" in names else need), \
                patch.object(su.diskspace, "shortages", return_value=list(lacking)):
            code = su.run()
        return code, trial

    def test_a_module_that_does_not_build_keeps_the_kernel_out(self) -> None:
        code, trial = self.kernel_run(failing=["evdi/1.14.2+dfsg"])

        self.assertEqual(0, code)
        self.assertEqual([["bash"]], self.runner.installs())
        self.assertEqual(KERNEL, trial.call_args.args[0])
        self.assertFalse(self.notice.exists())
        self.assertEqual("dkms-does-not-build: evdi/1.14.2+dfsg", self.state()["waits"])

    def test_a_driver_that_nothing_needs_any_more_goes_the_same_day(self) -> None:
        """App Center removes the app VirtualBox only: its driver stays, and the kernel would wait for the weekly cleanup."""

        self.write_state(last_cleanup=su._stamp())
        self.kernel_run(failing=["virtualbox/7.0.16"])

        self.assertTrue([call for call in self.runner.calls if "autoremove" in call])

    def test_a_kept_kernel_is_said_also_when_the_next_one_is_skipped(self) -> None:
        """An NVIDIA computer whose next kernel has no ready-made module yet, or a held one."""

        waits = "dkms-does-not-build: evdi/1.14"
        with patch.object(old_kernel, "waiting_for", return_value=["evdi/1.14"]) as kept_for:
            state = {"waits": waits}
            su._note_waits(state, su.Snapshot([], set(), None, ""))
            self.assertEqual(waits, state["waits"])
            su._note_waits(state, su.Snapshot([], set(), None, "no-room-for-kernel: /boot 9"))
            self.assertEqual("no-room-for-kernel: /boot 9", state["waits"])
            # The driver builds for the one that came: look_again() after the install takes the file away.
            with patch.object(old_kernel, "look_again", side_effect=[None, None]) as look:
                kept_for.side_effect = lambda: ["evdi/1.14"] if look.call_count < 2 else []
                self.kernel_run()
        self.assertEqual("", self.state()["waits"])

    def test_the_cleanup_leaves_the_kept_kernel(self) -> None:
        """Somebody starts the newest one once: for apt the kept one is then only the third."""

        state: dict = {}
        with patch.object(old_kernel, "kept", return_value="6.14.0-37-generic"):
            su.cleanup(state)
        self.assertIn("last_cleanup", state, "it is done: not again tomorrow")
        call = next(call for call in self.runner.calls if "autoremove" in call)
        self.assertIn(r"APT::NeverAutoRemove::=^linux-.*-6\.14\.0-37-generic$", call)

    def test_the_kernel_that_really_comes_is_tried(self) -> None:
        """A computer on Ubuntu's first list gets 6.8, whatever the HWE list offers."""

        _code, trial = self.kernel_run(kernels=("6.8.0-163-generic",))

        self.assertEqual(["6.8.0-163-generic"], [call.args[0] for call in trial.call_args_list])
        self.assertEqual("6.8.0-163-generic\n", self.notice.read_text(encoding="utf-8"))

    def test_no_room_in_boot_keeps_the_kernel_out_and_builds_nothing(self) -> None:
        code, trial = self.kernel_run(lacking=[su.diskspace.Shortage("/boot", 300 * self.MIB, 100 * self.MIB)])

        self.assertEqual(0, code)
        self.assertEqual([["bash"]], self.runner.installs())
        trial.assert_not_called()
        self.assertEqual("no-room-for-kernel: /boot 200", self.state()["waits"])

    def test_everything_builds_and_there_is_room(self) -> None:
        self.write_state(waits="dkms-does-not-build: evdi/1")
        self.kernel_run()

        self.assertEqual([sorted(["bash", *KERNEL_MEMBERS])], self.runner.installs())
        self.assertEqual("", self.state()["waits"])

    def test_a_run_of_the_other_phase_leaves_the_reason(self) -> None:
        self.write_state(last_phase="rest", waits="dkms-does-not-build: evdi/1")
        self.packages(pkg("curl", SECURITY), *(pkg(name) for name in KERNEL_MEMBERS))
        su.run()
        self.assertEqual("dkms-does-not-build: evdi/1", self.state()["waits"])

        self.packages(pkg("curl", SECURITY))
        su.run()
        self.assertEqual("", self.state()["waits"])

    def test_a_full_system_disk_installs_nothing(self) -> None:
        self.packages(pkg("bash"))
        full = su.diskspace.Shortage("/", 900 * self.MIB, 100 * self.MIB)
        with patch.object(su, "reckon", return_value=su.diskspace.Needs(1, 1)), \
                patch.object(su.diskspace, "shortages", return_value=[full]):
            code = su.run()

        self.assertNotEqual(0, code)
        self.assertEqual([], self.runner.installs())
        self.assertEqual("no-room: / 800", self.state()["waits"])

    def test_the_small_fixes_go_in_on_a_nearly_full_disk(self) -> None:
        """300 MB free, 256 of them stay: an office suite of 200 MB waits, the fixes of a few MB do not."""

        sizes = {"bash": 2, "curl": 1, "libreoffice-core": 200, "openssl": 5}
        free = 300 * self.MIB
        self.packages(*(pkg(name) for name in sizes))
        cache = {name: SimpleNamespace(installed=None, candidate=SimpleNamespace(
            source_name=name, size=0, installed_size=size * self.MIB, get_dependencies=lambda *_: []))
            for name, size in sizes.items()}
        self.enterContext(patch.dict(sys.modules, {"apt": SimpleNamespace(Cache=lambda: cache)}))

        def lacking(need, _archives, _initramfs, margin, archives_margin):
            wanted = need.installed + margin
            return [su.diskspace.Shortage("/", wanted, free)] if wanted > free else []

        with patch.object(su, "reckon", side_effect=lambda names: su.diskspace.Needs(
                0, sum(sizes[name] for name in names) * self.MIB)), \
                patch.object(su.diskspace, "shortages", side_effect=lacking):
            self.assertEqual(0, su.run())

        self.assertEqual([["bash", "curl", "openssl"]], self.runner.installs())
        # What still waits is told, with the room that all of it needs.
        self.assertEqual("no-room: / 164", self.state()["waits"])
        self.assertEqual(0, self.state()["failures"])

    def test_the_packages_of_one_source_go_in_together_or_not_at_all(self) -> None:
        def package(source, size, old=0):
            return SimpleNamespace(installed=SimpleNamespace(installed_size=old),
                                   candidate=SimpleNamespace(source_name=source, size=size, installed_size=10,
                                                             get_dependencies=lambda *_: []))

        cache = {"libssl3": package("openssl", 5), "openssl": package("openssl", 5), "bash": package("bash", 7),
                 "firefox": package("firefox", 90, old=500)}
        self.assertEqual([["bash"], ["libssl3", "openssl"], ["firefox"]],
                         system_update_apt.sources_by_size(cache, sorted(cache)))

    def test_a_small_package_that_brings_large_ones_along_is_not_the_smallest(self) -> None:
        """linux-firmware of a few KB, split into packages of 740 MB, came first, and nothing else went in any more."""

        def package(source, size, *wants):
            return SimpleNamespace(candidate=SimpleNamespace(
                source_name=source, size=size, installed_size=10, get_dependencies=lambda *_: [SimpleNamespace(
                    installed_target_versions=[], target_versions=[SimpleNamespace(package=SimpleNamespace(name=name))])
                    for name in wants]))

        cache = {"linux-firmware": package("linux-firmware", 1, "linux-firmware-amd"), "bash": package("bash", 7),
                 "libcurl4": package("curl", 2), "curl": package("curl", 2, "libcurl4")}
        need = su.diskspace.Needs(625 * self.MIB, 110 * self.MIB)
        with patch.object(system_update_apt, "needs", return_value=need) as asked:
            self.assertEqual([["bash"], ["curl", "libcurl4"], ["linux-firmware"]],
                             system_update_apt.sources_by_size(cache, sorted(cache)))
        # The library comes with the group itself: apt is asked only where something else has to come.
        asked.assert_called_once_with(cache, ["linux-firmware"])
        # apt cannot reckon one of them: only that one counts as the largest (rev-last-1703, S4 6).
        with patch.object(system_update_apt, "needs", side_effect=SystemError("E:Unable to correct problems")):
            self.assertEqual([["bash"], ["curl", "libcurl4"], ["linux-firmware"]],
                             system_update_apt.sources_by_size(cache, sorted(cache)))
        cache["bash"] = package("bash", 1000, "linux-firmware-amd")
        with patch.object(system_update_apt, "needs", side_effect=lambda _cache, group: (
                need if group == ["linux-firmware"] else (_ for _ in ()).throw(SystemError("E:broken")))):
            self.assertEqual([["curl", "libcurl4"], ["linux-firmware"], ["bash"]],
                             system_update_apt.sources_by_size(cache, sorted(cache)))

    def test_the_old_and_the_new_files_of_a_large_package_are_there_together(self) -> None:
        """A browser of 460 MB in its next version grows by nothing, and took / to 0 while dpkg unpacked it."""

        def package(old, new, delete=False):
            return SimpleNamespace(name="x", marked_install=False, marked_delete=delete, mark_install=lambda **_: None,
                                   installed=old and SimpleNamespace(installed_size=old * self.MIB),
                                   candidate=SimpleNamespace(installed_size=new * self.MIB))

        class Cache(dict):
            required_download, required_space = 5, 7
            actiongroup, clear = contextlib.nullcontext, lambda _self: None
            get_changes = lambda own: list(own.values())   # noqa: E731

        cache = Cache(browser=package(460, 470), new=package(None, 900), small=package(1, 1), gone=package(990, 990, True))
        need = system_update_apt.needs(cache, ["browser"])
        self.assertEqual(su.diskspace.Needs(5, 7, (), 460 * self.MIB), need)
        margins = []
        with patch.object(su.diskspace, "shortages",
                          side_effect=lambda *_args, margin, archives_margin: margins.append(margin) or []):
            su.shortage(need)
            su.shortage(su.diskspace.Needs(5, 7, (), 100 * self.MIB))
            su.shortage(su.diskspace.Needs(5, 7, (KERNEL,), 460 * self.MIB))
        self.assertEqual([524 * self.MIB, su.MARGIN, su.diskspace.ROOT_MARGIN], margins)

    def test_a_new_version_of_a_driver_has_the_margin_of_a_kernel(self) -> None:
        """DKMS builds it while it is installed, and the linked modules are in no Installed-Size: it went in with the
        margin of a small fix (rev-last-1703, S3 4)."""

        dkms = SimpleNamespace(target_versions=[SimpleNamespace(package=SimpleNamespace(name="dkms"))])
        libc = SimpleNamespace(target_versions=[SimpleNamespace(package=SimpleNamespace(name="libc6"))])

        def package(*dependencies):
            return SimpleNamespace(name="x", marked_install=True, marked_delete=False, mark_install=lambda **_: None,
                                   installed=None, candidate=SimpleNamespace(
                                       installed_size=self.MIB, get_dependencies=lambda *_kinds: list(dependencies)))

        class Cache(dict):
            required_download, required_space = 5, 7
            actiongroup, clear = contextlib.nullcontext, lambda _self: None
            get_changes = lambda own: list(own.values())   # noqa: E731

        self.assertTrue(system_update_apt.needs(Cache(nvidia=package(libc, dkms)), ["nvidia"]).drivers)
        self.assertFalse(system_update_apt.needs(Cache(curl=package(libc)), ["curl"]).drivers)
        margins = []
        with patch.object(su.diskspace, "shortages",
                          side_effect=lambda *_args, margin, archives_margin: margins.append(margin) or []):
            su.shortage(su.diskspace.Needs(5, 7, drivers=True))
        self.assertEqual([su.diskspace.ROOT_MARGIN], margins)

    def test_a_var_of_its_own_is_not_filled_to_the_last_byte(self) -> None:
        """The small fixes were chosen until their download filled /var, and dpkg could not write its status there."""

        def lacking(devices, download):
            return [one.path for one in su.diskspace.shortages(
                su.diskspace.Needs(download * self.MIB, 0), "/var/cache", 0, margin=0, archives_margin=su.VAR_MARGIN,
                stat=lambda path: SimpleNamespace(st_dev=devices.get(path, 1)),
                statvfs=lambda _path: SimpleNamespace(f_bavail=200, f_frsize=self.MIB))]

        own = {"/var": 2, "/var/cache": 2}
        self.assertEqual([], lacking(own, 72))
        self.assertEqual(["/var"], lacking(own, 73))
        self.assertEqual([], lacking({}, 160))   # one disk: / has its margin already

    def test_the_downloads_of_what_is_installed_make_room(self) -> None:
        """apt-get keeps what it installed: 60 MiB lay there after one run on a nearly full computer, and after a few
        fixes nothing went in any more."""

        for name in ("bash_1.0_amd64.deb", "tzdata_2%3a2026b_all.deb",          # installed in this version
                     "bash_2.0_amd64.deb", "caramos-branding_1.7.0.3_all.deb",  # for the next start, not installed yet
                     "curl_8.0_amd64.deb"):                                     # a cut left it half installed
            (self.archives / name).write_bytes(b"x" * self.MIB)
        there = ("installed\tbash_1.0_amd64\ninstalled\ttzdata_2:2026b_all\nhalf-configured\tcurl_8.0_amd64\n"
                 "installed\tcaramos-branding_1.7.0.2_all\n")
        real = self.runner

        def runner(command, **more):
            return (0, there) if command[0] == "dpkg-query" else real(command, **more)

        def lacking(_need):
            left = len(list(self.archives.glob("*.deb")))
            return [su.diskspace.Shortage("/", left * self.MIB, 3 * self.MIB)] if left > 3 else []

        self.packages(pkg("wget", SECURITY))
        with patch.object(su, "run_command", side_effect=runner), \
                patch.object(su, "reckon", return_value=su.diskspace.Needs(self.MIB, self.MIB)), \
                patch.object(su, "shortage", side_effect=lacking):
            self.assertEqual(0, su.run())
        self.assertEqual([["wget"]], self.runner.installs())
        self.assertEqual("", self.state()["waits"])
        self.assertEqual(["bash_2.0_amd64.deb", "caramos-branding_1.7.0.3_all.deb", "curl_8.0_amd64.deb"],
                         sorted(path.name for path in self.archives.glob("*.deb")))
        self.assertTrue(self.logged("2 MiB of downloads"))

    def test_what_was_installed_leaves_no_download_behind(self) -> None:
        """One run left 1.2 GB in apt's folder on a disk with 27 GB, and the upgrade to CaramOS 2 then lacked 300 MB."""

        def runner(command, **more):
            if command[0] == "dpkg-query":
                return 0, "installed\tcurl_8.0_amd64\n"
            if "install" in command and "apt-get" in command:
                for name in ("curl_8.0_amd64.deb", "caramos-branding_1.7.0.3_all.deb"):
                    (self.archives / name).write_bytes(b"x" * self.MIB)
            return real(command, **more)

        real = self.runner
        self.packages(pkg("curl", SECURITY))
        with patch.object(su, "run_command", side_effect=runner):
            self.assertEqual(0, su.run())
        self.assertEqual([["curl"]], self.runner.installs())
        self.assertEqual(["caramos-branding_1.7.0.3_all.deb"], [path.name for path in self.archives.glob("*.deb")])

    def test_the_handover_of_the_next_start_keeps_all_its_downloads(self) -> None:
        """It installs some packages again in the version that is there (a file in a form that CaramOS does not know), and the
        daily update can bring one that it needs. With one file less nothing of it installs at the start, and the next
        day the same happens again."""

        names = ("nemo_6.6.3_amd64.deb", "libxapp1_2.8_amd64.deb", "caramos-branding_1.7.0.4_all.deb")
        for name in (*names, "bash_1.0_amd64.deb"):
            (self.archives / name).write_bytes(b"x")
        handover_download._write_state(handover_download._State(handover_download.Prepared(
            "1.7.0.4", "cinnamon", ("caramos-branding=1.7.0.4",), ("nemo=6.6.3",), tuple((name, 1) for name in names), False),
            {}, ()))
        there = "".join(f"installed\t{name}_amd64\n" for name in ("nemo_6.6.3", "libxapp1_2.8", "bash_1.0"))
        with patch.object(su, "run_command", return_value=(0, there)):
            su.drop_used_archives()
        self.assertEqual(sorted(names), sorted(path.name for path in self.archives.glob("*.deb")))
        self.prepared.unlink()    # the handover is done
        with patch.object(su, "run_command", return_value=(0, there)):
            su.drop_used_archives()
        self.assertEqual([names[2]], [path.name for path in self.archives.glob("*.deb")])

    def test_no_download_goes_while_another_program_uses_apt(self) -> None:
        (self.archives / "bash_1.0_amd64.deb").write_bytes(b"x")
        with patch.object(su, "run_command", return_value=(0, "installed\tbash_1.0_amd64\n")), \
                patch.object(su.fcntl, "lockf", side_effect=BlockingIOError):
            self.assertEqual(0, su.drop_used_archives())
        self.assertTrue((self.archives / "bash_1.0_amd64.deb").exists())

    def test_the_next_run_looks_at_the_other_phase_when_nothing_fits(self) -> None:
        """Only an install wrote the phase down: on a nearly full computer each run was one of "rest" once its smallest
        package did not fit, and no security fix came any more, however small."""

        self.write_state(last_phase="security")
        self.packages(pkg("curl", SECURITY), pkg("bash"))
        need = su.diskspace.Needs(self.MIB, self.MIB)
        with patch.object(su, "reckon", return_value=need), \
                patch.object(su, "shortage", side_effect=lambda _need: [su.diskspace.Shortage("/", 2 * self.MIB, 0)]), \
                patch.object(su, "what_fits", return_value=[]):
            self.assertNotEqual(0, su.run())
            self.assertEqual("rest", self.state()["last_phase"])
            su.run()
        self.assertEqual("security", self.state()["last_phase"])

    def test_the_turn_is_written_down_when_apt_is_busy_in_the_cleanup(self) -> None:
        """The cleanup after "nothing fits" met a busy apt: the run ended without its state, and the next one looked at
        the same kind again (rev-last-1703, S4 5)."""

        self.write_state(last_phase="security")
        self.packages(pkg("curl", SECURITY), pkg("bash"))
        self.runner.on(("autoremove",), (100, "E: Could not get lock /var/lib/dpkg/lock-frontend"))
        with patch.object(su, "reckon", return_value=su.diskspace.Needs(self.MIB, self.MIB)), \
                patch.object(su, "shortage", side_effect=lambda _need: [su.diskspace.Shortage("/", 2 * self.MIB, 0)]), \
                patch.object(su, "what_fits", return_value=[]):
            su.run()
        self.assertEqual("rest", self.state()["last_phase"])
        self.assertTrue(self.runner.with_arg("autoremove"), "the cleanup was due and met the busy apt")

    def test_a_security_fix_that_waits_for_room_is_told_every_day(self) -> None:
        """A run of the other kind that fits took "no room" away, and the Update Center told of the waiting security fix
        only every other day (rev-last-1703, S3 2)."""

        self.write_state(last_phase="rest")
        self.packages(pkg("curl", SECURITY), pkg("bash"))
        too_large = [su.diskspace.Shortage("/", 2 * self.MIB, 0)]
        with patch.object(su, "reckon", side_effect=lambda names: list(names)), \
                patch.object(su, "shortage", side_effect=lambda names: too_large if "curl" in names else []), \
                patch.object(su, "what_fits", return_value=[]), patch.object(su.diskspace, "detail", return_value="/ 2"):
            su.run()
            self.assertEqual(("security", "no-room: / 2"), (self.state()["last_phase"], self.state()["waits"]))
            su.run()
            self.assertEqual([["bash"]], self.runner.installs())
            self.assertEqual(("rest", "no-room: / 2"), (self.state()["last_phase"], self.state()["waits"]))
            self.packages(pkg("bash"))     # the security fix is gone, or went in by another way
            su.run()
        self.assertEqual("", self.state()["waits"])
        self.assertNotIn("no_room", self.state())

    def test_apt_cache_is_emptied_before_a_run_says_there_is_no_room(self) -> None:
        """apt-get keeps what it fetched: each run took some room for good (rev-last-1703, S3 3)."""

        self.write_state(last_phase="rest")
        self.packages(pkg("curl", SECURITY))
        (self.archives / "curl_8_amd64.deb").write_bytes(b"x")
        room = {"free": False}

        def run(line, **options):
            if "clean" in line:
                room["free"] = True
            return self.runner(line, **options)

        too_large = [su.diskspace.Shortage("/", 2 * self.MIB, 0)]
        with patch.object(su, "run_command", side_effect=run), \
                patch.object(su, "reckon", side_effect=lambda names: list(names)), \
                patch.object(su, "shortage", side_effect=lambda _names: [] if room["free"] else too_large), \
                patch.object(su, "what_fits", return_value=[]):
            self.assertEqual(0, su.run())
            self.assertEqual([["curl"]], self.runner.installs())
            for name, change in (("while the handover has begun",
                                  patch.object(auto_update, "handover_begun", return_value=True)),
                                 ("on Mint 27", patch.object(su, "moved_by_mint", return_value=True)),
                                 ("nothing in the cache", patch.object(su.Path, "glob", return_value=iter(())))):
                with self.subTest(name), change:
                    self.runner.calls.clear()
                    self.assertFalse(su.empty_apt_cache())
                    self.assertEqual([], self.runner.with_arg("clean"))
            self.runner.on(("clean",), (100, "E: Could not get lock /var/cache/apt/archives/lock"))
            self.assertFalse(su.empty_apt_cache(), "another program holds apt: no room, as before")

    def test_a_prepared_handover_keeps_its_downloads_when_room_is_lacking(self) -> None:
        """The downloads of installed packages go first, and apt's whole cache only when that was not enough; never the
        packages of a handover that waits for the next start (handover.json), which are not installed yet."""

        for name in ("bash_1.0_amd64.deb", "caramos-branding_1.7.0.3_all.deb"):
            (self.archives / name).write_bytes(b"x" * self.MIB)
        real = self.runner
        steps = []

        def runner(command, **more):
            if command[0] == "dpkg-query":
                steps.append("drop")
                return 0, "installed\tbash_1.0_amd64\n"
            if "clean" in command:
                steps.append("clean")
            return real(command, **more)

        too_large = [su.diskspace.Shortage("/", 2 * self.MIB, 0)]
        self.prepared.write_text("{}", encoding="utf-8")
        need = su.diskspace.Needs(self.MIB, self.MIB)
        with patch.object(su, "run_command", side_effect=runner), \
                patch.object(su, "shortage", return_value=too_large), \
                patch.object(su, "reckon", return_value=need):
            self.assertEqual(too_large, su.lacking_room(["curl"], need))
            self.assertEqual(["drop"], steps)
            self.assertEqual(["caramos-branding_1.7.0.3_all.deb"], [path.name for path in self.archives.glob("*.deb")])
            self.prepared.unlink()
            steps.clear()
            su.lacking_room(["curl"], need)
        self.assertEqual(["drop", "clean"], steps, "without a prepared handover the cache goes, after the used downloads")

    def test_what_was_fetched_already_is_reckoned_anew_after_the_cache_is_emptied(self) -> None:
        """The need leaves out what lies in apt's cache. Once the cache is emptied those files have to come again: with
        the need of before, a run began that had no room for them."""

        cached = self.archives / "curl_8_amd64.deb"
        cached.write_bytes(b"x")

        def run(line, **options):
            if "clean" in line:
                cached.unlink()
            return self.runner(line, **options)

        too_large = [su.diskspace.Shortage("/", 2 * self.MIB, 0)]
        fetch = 400 * self.MIB
        with patch.object(su, "run_command", side_effect=run), \
                patch.object(su, "reckon", side_effect=lambda _names: su.diskspace.Needs(
                    0 if cached.exists() else fetch, self.MIB)) as reckon, \
                patch.object(su, "shortage", side_effect=lambda need: too_large if cached.exists() or need.download
                             else []):
            self.assertEqual(too_large, su.lacking_room(["curl"], su.reckon(["curl"])))
        self.assertFalse(cached.exists())
        self.assertEqual(2, reckon.call_count)

    def test_no_room_for_the_fixes_is_told_although_the_kernel_waits_too(self) -> None:
        """The words for a waiting kernel end with "Other fixes still install as usual"."""

        self.write_state(last_phase="rest", waits=f"{su.DKMS_FAILS}: evdi/1.14")
        self.packages(pkg("curl", SECURITY), *(pkg(name, SECURITY) for name in KERNEL_MEMBERS))
        too_large = [su.diskspace.Shortage("/", 2 * self.MIB, 0)]
        with patch.object(su, "kernel_waits_for", return_value=f"{su.DKMS_FAILS}: evdi/1.14"), \
                patch.object(su, "reckon", side_effect=lambda names: list(names)), \
                patch.object(su, "shortage", side_effect=lambda names: too_large if "curl" in names else []), \
                patch.object(su, "what_fits", return_value=[]), patch.object(su.diskspace, "detail", return_value="/ 2"):
            su.run()
        self.assertEqual("no-room: / 2", self.state()["waits"])

    def test_a_fix_of_a_megabyte_goes_in_with_300_mb_free(self) -> None:
        """/ and /boot on one drive: the room of a start image and /boot's margin were asked for on top of the margin,
        and below 367 MB nothing went in (lab, 25/12/2026)."""

        def lacking(free, start_image, kernels=(), own_boot=False):
            real = su.diskspace.shortages

            def one_drive(*args, **more):
                return real(*args, **more,
                            stat=lambda path: SimpleNamespace(st_dev=2 if own_boot and path == "/boot" else 1),
                            statvfs=lambda _path: SimpleNamespace(f_bavail=free, f_frsize=self.MIB))

            with patch.object(su.diskspace, "shortages", side_effect=one_drive), \
                    patch.object(su.diskspace, "mount_point", side_effect=lambda path, _stat: path), \
                    patch.object(su.os, "stat", return_value=SimpleNamespace(st_size=start_image * self.MIB)):
                return bool(su.shortage(su.diskspace.Needs(self.MIB, self.MIB, kernels)))

        self.assertFalse(lacking(300, 79))
        self.assertTrue(lacking(280, 79))
        # A large start image, made again by a fix, needs its files in /var/tmp and the new image beside the old one.
        # 2.5 times the image and 96 MB to spare, for every size: up to 1.7.0.3 never more than the whole image was asked
        # for, and above some 195 MB that ran out of room in the middle (rev-last-1703, S3 1).
        self.assertTrue(lacking(480, 160))
        self.assertFalse(lacking(500, 160))
        self.assertTrue(lacking(700, 250))
        self.assertFalse(lacking(725, 250))
        # An encrypted disk has a /boot of its own: / keeps its margin, whatever the size of the image.
        self.assertFalse(lacking(262, 250, own_boot=True))
        self.assertTrue(lacking(1200, 79, (KERNEL,)))

    def test_no_kernel_metapackage_goes_past_the_group(self) -> None:
        """Each of them depends on the image: as an ordinary package it would bring the kernel along."""

        for meta in ("linux-generic", "linux-generic-6.14", "linux-oem-24.04b", "linux-lowlatency-hwe-24.04"):
            with self.subTest(meta):
                self.runner.calls.clear()
                self.packages(pkg("bash"), pkg("linux-libc-dev"), pkg("linux-firmware"), pkg(meta),
                              *(pkg(name) for name in KERNEL_MEMBERS))
                with patch.object(dkms_trial, "failing", return_value=["evdi/1"]):
                    su.run()
                self.assertEqual([["bash", "linux-firmware", "linux-libc-dev"]], self.runner.installs())

    def test_a_trial_that_was_not_possible_blames_no_driver(self) -> None:
        self.packages(pkg("bash"), *(pkg(name) for name in KERNEL_MEMBERS))
        with patch.object(dkms_trial, "failing", side_effect=dkms_trial.NotTried("no headers: E: no")):
            self.assertEqual(0, su.run())
        self.assertEqual([["bash"]], self.runner.installs())
        self.assertEqual("dkms-not-tried: no headers: E: no", self.state()["waits"])

    def test_a_trial_module_that_is_broken_itself_keeps_only_the_kernel_out(self) -> None:
        self.packages(pkg("bash"), *(pkg(name) for name in KERNEL_MEMBERS))
        with patch.object(su, "_trial", side_effect=SyntaxError("bad file")):
            self.assertEqual(0, su.run())
        self.assertEqual([["bash"]], self.runner.installs())
        self.assertEqual("dkms-not-tried: bad file", self.state()["waits"])

    def test_a_shutdown_in_the_trial_installs_nothing(self) -> None:
        self.packages(pkg("bash"), *(pkg(name) for name in KERNEL_MEMBERS))
        with patch.object(dkms_trial, "failing", side_effect=su.Stopped):
            self.assertEqual(0, su.run())
        self.assertEqual([], self.runner.installs())

    def test_the_security_fixes_go_in_when_only_the_kernel_lacks_room(self) -> None:
        self.packages(pkg("bash"), *(pkg(name) for name in KERNEL_MEMBERS))
        full = su.diskspace.Shortage("/", 900 * self.MIB, 800 * self.MIB)
        with patch.object(su, "reckon", side_effect=lambda names: su.diskspace.Needs(1, len(names), (KERNEL,))), \
                patch.object(su, "shortage", side_effect=lambda need: [full] if need.installed > 3 else []):
            self.assertEqual(0, su.run())
        self.assertEqual([["bash"]], self.runner.installs())
        self.assertEqual("no-room-for-kernel: / 100", self.state()["waits"])

    def test_a_small_update_does_not_need_the_room_of_a_kernel(self) -> None:
        sizes = []
        with patch.object(su.diskspace, "shortages", side_effect=lambda *_a, margin, **_: sizes.append(margin) or []):
            su.shortage(su.diskspace.Needs(1, 1))
            su.shortage(su.diskspace.Needs(1, 1, (KERNEL,)))
        self.assertEqual([256 * self.MIB, 1024 * self.MIB], sizes)

    def test_a_reason_that_is_over_goes_when_the_kernel_is_held(self) -> None:
        self.write_state(waits="dkms-does-not-build: evdi/1")
        self.packages(*(Pkg(name, "1", "2", UPDATES, True, False, False, ()) for name in KERNEL_MEMBERS))
        su.run()
        self.assertEqual("", self.state()["waits"])


class DriverUpgradeTests(RunTestCase):
    """A new version of a package whose driver DKMS builds here: one that does not build leaves dpkg broken."""

    def driver_run(self, *, failing=(), skips=False, kernel=()):
        self.packages(pkg("bash"), pkg("evdi-dkms"), pkg("libevdi1"), *(pkg(name) for name in kernel))
        if skips:
            (old_kernel.ROOT / "etc/dkms").mkdir(parents=True)
            (old_kernel.ROOT / old_kernel.SKIP).write_text("")
        trial = {"side_effect": failing} if isinstance(failing, Exception) else {"return_value": list(failing)}
        with patch.object(dkms_trial, "AUTOINSTALLER", self.settings.parent), \
                patch.dict(sys.modules, {"apt": SimpleNamespace(Cache=dict)}), \
                patch.object(su, "builds_drivers", lambda _cache, names: [n for n in names if n == "evdi-dkms"]), \
                patch.object(su, "without", lambda _cache, names, out: [n for n in names if "evdi" not in n]), \
                patch.object(old_kernel, "_newest", return_value=KERNEL), \
                patch.object(su.os, "uname", return_value=SimpleNamespace(release="6.8.0-1-generic")), \
                patch.object(dkms_trial, "failing_packages", **trial) as tried:
            self.assertEqual(0, su.run())
        return tried

    def test_one_that_does_not_build_waits_with_what_brings_it(self) -> None:
        tried = self.driver_run(failing=["evdi-dkms"])
        self.assertEqual([["bash"]], self.runner.installs())
        self.assertEqual((["evdi-dkms"], ["6.8.0-1-generic", KERNEL]), tried.call_args.args[:2])
        self.assertTrue(self.logged("evdi-dkms (dkms-does-not-build"), self.logs)

    def test_one_that_could_not_be_tried_waits(self) -> None:
        self.driver_run(failing=dkms_trial.NotTried("no headers"))
        self.assertEqual([["bash"]], self.runner.installs())

    def test_one_that_builds_goes_in(self) -> None:
        self.driver_run()
        self.assertEqual([["bash", "evdi-dkms", "libevdi1"]], self.runner.installs())

    def test_a_kernel_that_dkms_skips_anyway_is_not_asked(self) -> None:
        """The newest kernel waits for a better driver already: this may be it."""

        self.assertEqual(["6.8.0-1-generic"], self.driver_run(skips=True).call_args.args[1])

    def test_never_in_one_run_with_a_new_kernel(self) -> None:
        """The kernel was tried with the version that is here."""

        tried = self.driver_run(kernel=KERNEL_MEMBERS)
        tried.assert_not_called()
        self.assertEqual([sorted(["bash", *KERNEL_MEMBERS])], self.runner.installs())

    def test_a_fault_in_the_check_stops_no_update(self) -> None:
        with patch.object(dkms_trial, "AUTOINSTALLER", self.settings.parent), \
                patch.object(su, "builds_drivers", side_effect=RuntimeError("x")):
            self.packages(pkg("bash"))
            self.assertEqual(0, su.run())
        self.assertEqual([["bash"]], self.runner.installs())


class OldKernelNoticeTests(RunTestCase):
    """Since when the computer waits for a new kernel, for the notice after some months."""

    def note(self, waits, *, packages=()):
        state = self.kept
        su._note_waits(state, su.Snapshot(list(packages), set(), None, waits))
        return state.get("kernel_since")

    def test_the_day_stands_while_the_kernel_waits_for_whatever_reason(self) -> None:
        self.kept = {}
        first = self.note("dkms-does-not-build: evdi/1")
        self.assertEqual(NOW.isoformat(timespec="seconds"), first)
        self.now += timedelta(days=40)
        kernel = [pkg(KERNEL_MEMBERS[0])]
        for waits in ("no-room-for-kernel: /boot 9", "dkms-not-tried: x", None, "dkms-does-not-build: evdi/2"):
            self.assertEqual(first, self.note(waits, packages=kernel), waits)
        self.assertIsNone(self.note(""))
        self.assertEqual(self.now.isoformat(timespec="seconds"), self.note("dkms-no-prebuilt: NVIDIA 470"))

    def test_an_nvidia_driver_without_ready_made_modules_is_named(self) -> None:
        self.packages(pkg("bash"), Pkg("nvidia-dkms-470", "1", "1", UPDATES, False, True, False, ()),
                      *(pkg(name) for name in KERNEL_MEMBERS))
        self.assertEqual(0, su.run())
        self.assertEqual([["bash"]], self.runner.installs())
        self.assertEqual("dkms-no-prebuilt: NVIDIA 470", self.state()["waits"])
        self.packages(pkg("curl", SECURITY), *self.snapshot.packages)
        su.run()   # the other phase does not come to the kernel
        self.assertEqual("dkms-no-prebuilt: NVIDIA 470", self.state()["waits"])


class PlanArgumentTests(unittest.TestCase):
    def test_the_install_command_is_the_one_of_system_update_apt(self):
        from caramos_ota.system_update_apt import command
        with patch.object(su, "run_command", FakeRunner()) as runner, patch.object(su, "log_warn"):
            su._install(["x", "y"])
        self.assertEqual(runner.calls, [[*su.INHIBIT, *command(Plan(install=["x", "y"]))]])


class UnitFileTests(unittest.TestCase):
    """The unit that runs it."""

    UNIT = Path(__file__).resolve().parents[1] / "lib/systemd/system/caramos-ota-system-update.service"

    TIMER = UNIT.with_suffix(".timer")

    def values(self, key, unit=UNIT):
        lines = unit.read_text(encoding="utf-8").splitlines()
        return [line.split("=", 1)[1].strip() for line in lines if line.startswith(f"{key}=")]

    def test_a_restart_in_the_middle_of_network_managers_upgrade_does_not_wait_for_itself(self):
        # The preinst of network-manager stops NetworkManager-wait-online.service. After the target of that service,
        # systemd keeps its stop back until this unit has ended, and this unit waits for the preinst: 15 minutes of
        # logo, then SIGKILL, and dpkg with a broken network-manager and everything unpacked before it. (Units before
        # sysinit.target or basic.target, which plymouth's preinst stops, are kept back all the same.)
        for key in ("After", "Requires", "BindsTo", "PartOf"):
            self.assertNotIn("network-online.target", " ".join(self.values(key)).split(), key)

    def test_the_shutdown_goes_on_beside_it(self):
        # Many maintainer scripts call `invoke-rc.d dbus force-reload` (bluez, network-manager, avahi-daemon, ...) and
        # wait for it. Ubuntu's dbus.service is no part of the shutdown and comes after sysinit.target and basic.target:
        # with systemd's default dependencies those two would stop only after this unit, which waits for the script.
        self.assertEqual(["no"], self.values("DefaultDependencies"))
        self.assertEqual(["boot.mount boot-efi.mount"], self.values("After"))
        # What the default dependencies did besides: the shutdown asks it to stop, and ends after it.
        self.assertEqual(["shutdown.target"], self.values("Conflicts"))
        self.assertEqual(["shutdown.target"], self.values("Before"))

    def test_the_shutdown_goes_on_beside_its_timer_too(self):
        # systemd orders a timer before the service that it starts, always. At a shutdown the timer therefore stops only
        # after the service; with the default dependencies sysinit.target would wait for the timer, and so for dpkg.
        self.assertEqual(["no"], self.values("DefaultDependencies", self.TIMER))
        self.assertEqual([], self.values("After", self.TIMER))
        self.assertEqual(["shutdown.target emergency.service emergency.target"], self.values("Conflicts", self.TIMER))
        self.assertEqual(["shutdown.target"], self.values("Before", self.TIMER))
        self.assertEqual([], self.values("OnCalendar", self.TIMER), "a clock that is not set yet would start it")

    def test_the_drives_that_dpkg_writes_to_stay_until_it_has_ended(self):
        # Without the default dependencies nothing else keeps a /boot or /var of its own mounted meanwhile.
        paths = " ".join(self.values("RequiresMountsFor")).split()
        for path in ("/usr", "/var/cache/apt/archives", "/var/lib/dpkg", "/var/log"):
            self.assertIn(path, paths)
        # An EFI partition that is broken, or `noauto`, would keep the update from ever starting if it were required.
        self.assertFalse([path for path in paths if path.startswith("/boot")])
        self.assertIn("boot-efi.mount", " ".join(self.values("After")).split())

    def test_it_still_waits_for_the_network_when_it_starts(self):
        self.assertEqual(["-/usr/bin/systemctl start network-online.target"], self.values("ExecStartPre"))
        self.assertEqual([], self.values("Wants"), "a start that nothing waits for")
        # The wait counts as the start of the unit, which systemd ends after 90 seconds by default, as a failure.
        self.assertEqual(["5min"], self.values("TimeoutStartSec"))


if __name__ == "__main__":
    unittest.main()
