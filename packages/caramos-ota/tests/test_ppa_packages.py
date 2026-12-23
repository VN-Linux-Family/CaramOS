"""The daily check upgrades every installed package whose newer candidate comes from the CaramOS PPA (design 4.1.3):
the names come from the PPA's own lists, the candidate must be the PPA's, nothing absent is installed, held and
unfinished packages stay, and a failure never fails the check. It goes no further than the versions the release lists,
asks the rollout gate first, and refuses a transaction that would bring in more or remove a package the list does not
name. Every apt call is injected; what `apt-get -s` prints is real output (data/apt-simulate-2.8.3.txt)."""

from __future__ import annotations

import contextlib
import inspect
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import caramos_ota
from caramos_ota import apt, auto_update, cli, own_apps, release_packages, rollout
from caramos_ota.diskspace import MIB, Shortage
from caramos_ota.own_apps import Simulation, Upgrade
from caramos_ota.rollout import Decision
from fake_landing import FakeLanding

MAIN_LIST = "ppa.launchpadcontent.net_vietnamlinuxfamily_caram-os_ubuntu_dists_noble_main_binary-amd64_Packages"
TEST_LIST = ("ppa.launchpadcontent.net_vietnamlinuxfamily_caram-os-test_ubuntu_dists_noble_main_binary-amd64_"
             "Packages.lz4")
UBUNTU_LIST = "archive.ubuntu.com_ubuntu_dists_noble_main_binary-amd64_Packages"

MAIN_PPA = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu noble/main amd64 Packages"
TEST_PPA = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu noble/main amd64 Packages"
UBUNTU = "http://archive.ubuntu.com/ubuntu noble-updates/main amd64 Packages"

# The installed version of caramos-ota.
ENGINE = "1.7.0.1-0caramos1"
# caramos-desktop of the same release, built again: caramos-ota stays at ENGINE.
REBUILT = "1.7.0.1-0caramos2"
SIMULATIONS = Path(__file__).with_name("data") / "apt-simulate-2.8.3.txt"


def policy_text(package: str, installed: str, candidate: str, table: list[tuple[str, list[str]]]) -> str:
    """apt-cache policy output as apt 2.7 prints it (LC_ALL=C.UTF-8)."""

    lines = [f"{package}:", f"  Installed: {installed}", f"  Candidate: {candidate}", "  Version table:"]
    for version, sources in table:
        marker = " *** " if version == installed else "     "
        lines.append(f"{marker}{version} 500")
        lines.extend(f"        500 {source}" for source in sources)
        if version == installed:
            lines.append("        100 /var/lib/dpkg/status")
    return "\n".join(lines) + "\n"


def newer(left: str, right: str) -> bool:
    """dpkg's order for the numbers in these tests: 1.7.0.1-0caramos2 < 1.7.0.1+ (a limit) < 1.7.0.2-0caramos1."""

    def key(version: str) -> tuple[tuple[int, ...], bool, int]:
        number, _, revision = version.partition("-0caramos")
        return tuple(int(part) for part in number.removesuffix("+").split(".")), number.endswith("+"), int(revision or 0)

    return key(left) > key(right)


def find_upgrades(names: set[str], status: dict[str, tuple[str, str]], candidates: dict[str, str],
                  holds: set[str] | None = None, listed: dict[str, str] | None = None) -> list[Upgrade]:
    """listed: the versions the release allows; every offered one when not given."""

    return own_apps.upgradable_own_apps(status=lambda name: status.get(name, ("", "")),
                                        candidate=lambda name: candidates.get(name),
                                        newer=newer, held=lambda: holds or set(), names=lambda: names,
                                        allowed=(candidates if listed is None else listed).get)


def find(names: set[str], status: dict[str, tuple[str, str]], candidates: dict[str, str],
         holds: set[str] | None = None) -> list[str]:
    return [upgrade.name for upgrade in find_upgrades(names, status, candidates, holds)]


def release(versions: dict[str, str], may_remove: dict[str, str] | None = None,
            with_this_release: tuple[str, ...] = ()) -> release_packages.ReleasePackages:
    return release_packages.parse({"schema": 1, "release": "1.7.0", "with_this_release": list(with_this_release),
                                   "packages": versions,
                                   "may_remove": may_remove or {}})


def simulation_of(case: str) -> tuple[int, str, str]:
    """(exit code, stdout, stderr) of one case of data/apt-simulate-2.8.3.txt."""

    text = SIMULATIONS.read_text(encoding="utf-8")
    found = re.search(rf"^## {re.escape(case)}\n\$ [^\n]*\n(.*?)^## stderr\n(.*?)^## exit (\d+)$", text,
                      re.MULTILINE | re.DOTALL)
    assert found, f"{case} is not in {SIMULATIONS}"
    return int(found.group(3)), found.group(1), found.group(2)


class Machine:
    """One run of update_installed_own_apps with every command and the gate's decision faked; what it called, in order.

    Without other instructions: the gate says go, the release lists every offered version, the simulation brings what
    it is asked for, and apt-get installs it."""

    def __init__(self, upgrades: dict[str, str], *, packages: release_packages.ReleasePackages | None = None,
                 decision: Decision = Decision(True), simulate: object = None, install: object = None,
                 auto: set[str] = frozenset(), ppa: dict[str, str] | None = None) -> None:
        self.upgrades = [Upgrade(name, "0.0.1", offered) for name, offered in upgrades.items()]
        self.load = lambda: release(upgrades) if packages is None else packages
        self.decide = mock.create_autospec(rollout.decide, return_value=decision)
        self.pulled_in = simulate or (lambda names: ({}, set()))
        self.installs = install or (lambda names: True)
        self.auto_marks = set(auto)
        self.ppa = {**upgrades, **(ppa or {})}
        self.calls: list[tuple[object, ...]] = []
        self.options: list[tuple[str, ...]] = []
        self.logged: list[tuple[str, str]] = []

    def simulate(self, specs: list[str]) -> Simulation:
        """What was asked for, and what self.pulled_in adds: ({name: version}, {removed}), or None when apt refuses."""

        self.calls.append(("simulate", *specs))
        more = self.pulled_in([spec.split("=")[0] for spec in specs])
        if more is None:
            return Simulation(False, {}, frozenset())
        return Simulation(True, {**dict(spec.split("=", 1) for spec in specs), **more[0]}, frozenset(more[1]))

    def install(self, specs: list[str], *, no_remove: bool, options: tuple[str, ...]) -> bool:
        self.options.append(tuple(options))
        self.calls.append(("install", *specs) if no_remove else ("install, may remove", *specs))
        return self.installs([spec.split("=")[0] for spec in specs])

    def auto(self, names: list[str]) -> set[str]:
        self.calls.append(("auto", *names))
        return self.auto_marks

    def mark_auto(self, names: list[str]) -> None:
        self.calls.append(("mark", *names))

    def update(self, **replaced: object) -> list[str]:
        options = {"install": self.install, "find": lambda allowed: self.upgrades, "is_root": lambda: True,
                   "auto": self.auto, "mark_auto": self.mark_auto, "simulate": self.simulate,
                   "ppa": lambda names: {name: self.ppa[name] for name in names if name in self.ppa},
                   "engine": lambda: ENGINE, "went_in": lambda _name, _version: False,
                   "conditions": lambda: None, **replaced}
        with mock.patch.object(rollout, "decide", self.decide), \
                mock.patch.object(release_packages, "load", self.load), \
                mock.patch.object(own_apps, "version_gt", newer), \
                mock.patch.object(own_apps, "log_info", side_effect=lambda text: self.logged.append(("info", text))), \
                mock.patch.object(own_apps, "log_warn", side_effect=lambda text: self.logged.append(("warn", text))), \
                mock.patch.object(own_apps, "log_error",
                                  side_effect=lambda text: self.logged.append(("error", text))):
            return own_apps.update_installed_own_apps(**options)

    def lines(self, level: str) -> list[str]:
        return [text for found, text in self.logged if found == level]

    def ran(self, *kinds: str) -> list[tuple[object, ...]]:
        return [call for call in self.calls if call[0] in kinds]


class PpaPackageNamesTests(unittest.TestCase):
    def test_the_glob_matches_both_ppas_only(self) -> None:
        import fnmatch
        self.assertTrue(fnmatch.fnmatch(MAIN_LIST, own_apps.PPA_LIST_GLOB))
        self.assertTrue(fnmatch.fnmatch(TEST_LIST, own_apps.PPA_LIST_GLOB))
        self.assertFalse(fnmatch.fnmatch(UBUNTU_LIST, own_apps.PPA_LIST_GLOB))
        self.assertFalse(fnmatch.fnmatch(MAIN_LIST.replace("_Packages", "_InRelease").replace(
            "_main_binary-amd64", ""), own_apps.PPA_LIST_GLOB))

    def test_names_from_both_ppas(self) -> None:
        texts = {
            MAIN_LIST: "Package: caramos-business\nVersion: 0.4.1\n\nPackage: xfdesktop4\nVersion: 4.18.1\n",
            TEST_LIST: "Package: caramos-desktop-cinnamon\nVersion: 1.7.0~test1\n\npackage: caramos-business\n",
            UBUNTU_LIST: "Package: firefox\nVersion: 1\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            lists = Path(tmp)
            for name in texts:
                (lists / name).write_text("ignored: read() gives the text", encoding="utf-8")
            read = mock.Mock(side_effect=lambda path: texts[path.name])
            names = own_apps.ppa_package_names(lists_dir=lists, read=read)
        self.assertEqual({"caramos-business", "xfdesktop4", "caramos-desktop-cinnamon"}, names)
        self.assertEqual({MAIN_LIST, TEST_LIST}, {call.args[0].name for call in read.call_args_list},
                         "Ubuntu's lists are never read")

    def test_no_lists_no_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(set(), own_apps.ppa_package_names(lists_dir=Path(tmp), read=mock.Mock()))

    def test_the_lists_folder_is_the_one_of_the_moment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(own_apps, "APT_LISTS_DIR", Path(tmp)):
            (Path(tmp) / MAIN_LIST).touch()
            self.assertEqual({"caramos-business"},
                             own_apps.ppa_package_names(read=lambda path: "Package: caramos-business\n"))

    def test_a_name_that_is_not_a_package_name_is_dropped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / MAIN_LIST).touch()
            names = own_apps.ppa_package_names(
                lists_dir=Path(tmp), read=lambda path: "Package: --purge\n\nPackage: Bad Name\n\nPackage: ok-1.0+x\n")
        self.assertEqual({"ok-1.0+x"}, names)

    def test_read_list_uses_apt_helper(self) -> None:
        result = mock.Mock(returncode=0, stdout="Package: a\n")
        with mock.patch.object(own_apps, "run_command", return_value=result) as run:
            self.assertEqual("Package: a\n", own_apps.read_list(Path("/var/lib/apt/lists/x_Packages.lz4")))
        self.assertEqual(["/usr/lib/apt/apt-helper", "cat-file", "/var/lib/apt/lists/x_Packages.lz4"],
                         run.call_args.args[0])

    def test_a_list_that_cannot_be_read_is_an_error(self) -> None:
        with mock.patch.object(own_apps, "run_command", return_value=mock.Mock(returncode=100, stdout="Package: a")):
            with self.assertRaisesRegex(OSError, "x_Packages.lz4"):
                own_apps.read_list(Path("/var/lib/apt/lists/x_Packages.lz4"))


class CandidateFromPpaTests(unittest.TestCase):
    def candidate(self, text: str) -> str | None:
        return own_apps.candidate_from_ppa("caramos-business", policy=lambda package: text)

    def test_candidate_must_come_from_ppa(self) -> None:
        self.assertIsNone(self.candidate(policy_text("caramos-business", "0.3.1", "0.4.0",
                                                     [("0.4.0", [UBUNTU]), ("0.3.1", [MAIN_PPA])])),
                          "Ubuntu's candidate is left to Ubuntu's updates")
        self.assertEqual("0.4.0", self.candidate(policy_text("caramos-business", "0.3.1", "0.4.0",
                                                             [("0.4.0", [MAIN_PPA]), ("0.3.1", [])])))
        self.assertEqual("0.4.0", self.candidate(policy_text("caramos-business", "0.3.1", "0.4.0",
                                                             [("0.4.0", [TEST_PPA]), ("0.3.1", [])])),
                         "the test PPA of the test VMs counts too")
        self.assertEqual("0.4.0", self.candidate(policy_text("caramos-business", "0.3.1", "0.4.0",
                                                             [("0.4.0", [UBUNTU, MAIN_PPA]), ("0.3.1", [])])),
                         "the PPA as the second source of the candidate")
        self.assertIsNone(self.candidate(policy_text("caramos-business", "0.3.1", "0.4.0",
                                                     [("0.4.0", [UBUNTU]), ("0.3.1", [MAIN_PPA]),
                                                      ("0.2.0", [MAIN_PPA])])),
                          "the PPA only under other, older versions")

    def test_a_mint_pin_beats_a_newer_ppa_version(self) -> None:
        # Mint's upstream source is pinned at 700 (design 4.1.2): its version is the candidate although the PPA has
        # a higher one, so the PPA does not supply the candidate and nothing is upgraded from it.
        text = ("xfdesktop4:\n  Installed: 4.18.1-1build3\n  Candidate: 4.18.1-2mint1\n  Version table:\n"
                "     4.18.1-2mint1 700\n        700 http://packages.linuxmint.com zena/upstream amd64 Packages\n"
                "     4.18.1-2build3+caramos1 500\n        500 " + MAIN_PPA + "\n"
                " *** 4.18.1-1build3 500\n        500 " + UBUNTU + "\n        100 /var/lib/dpkg/status\n")
        self.assertIsNone(own_apps.candidate_from_ppa("xfdesktop4", policy=lambda package: text))

    def test_the_installed_candidate_and_no_candidate(self) -> None:
        self.assertEqual("0.3.1", self.candidate(policy_text("caramos-business", "0.3.1", "0.3.1",
                                                             [("0.3.1", [MAIN_PPA])])),
                         "the candidate even when it is the installed one: version_gt decides")
        self.assertIsNone(self.candidate("caramos-business:\n  Installed: (none)\n  Candidate: (none)\n"
                                         "  Version table:\n"))
        self.assertIsNone(self.candidate(""), "apt-cache failed: nothing")
        self.assertIsNone(self.candidate("N: Unable to locate package caramos-business\n"))

    def test_the_policy_runs_in_english(self) -> None:
        text = policy_text("caramos-business", "0.3.1", "0.4.0", [("0.4.0", [MAIN_PPA])])
        with mock.patch.object(own_apps, "run_command", return_value=mock.Mock(returncode=0, stdout=text)) as run:
            self.assertEqual(text, own_apps.apt_policy("caramos-business"))
        self.assertEqual(["apt-cache", "policy", "caramos-business"], run.call_args.args[0])
        self.assertEqual("C.UTF-8", run.call_args.kwargs["env"]["LC_ALL"])
        self.assertNotIn("LANGUAGE", run.call_args.kwargs["env"])


    def test_a_policy_that_cannot_be_read_is_an_error(self) -> None:
        cut = "caramos-business:\n  Installed: 0.3.1\n  Candidate: 0.4.0\n"
        for code, stdout in ((100, ""), (100, cut), (0, ""), (0, "caramos-business:\n")):
            with self.subTest(code=code, stdout=stdout), \
                    mock.patch.object(own_apps, "run_command",
                                      return_value=mock.Mock(returncode=code, stdout=stdout)), \
                    self.assertRaisesRegex(OSError, "caramos-business"):
                own_apps.apt_policy("caramos-business")


class UpgradablePpaPackagesTests(unittest.TestCase):
    def test_an_installed_ppa_package_with_a_newer_candidate(self) -> None:
        self.assertEqual(["caramos-settings-common", "fcitx5"],
                         find({"fcitx5", "caramos-settings-common", "veyon"},
                              {"fcitx5": ("ii", "5.1.7"), "caramos-settings-common": ("ii", "1.7.0"),
                               "veyon": ("ii", "4.11.5")},
                              {"fcitx5": "5.1.8", "caramos-settings-common": "1.7.1", "veyon": "4.11.5"}),
                         "sorted; veyon is up to date")

    def test_absent_package_never_installed(self) -> None:
        self.assertEqual([], find({"caramos-business"}, {"caramos-business": ("un", "")}, {"caramos-business": "0.4"}))
        self.assertEqual([], find({"caramos-business"}, {}, {"caramos-business": "0.4"}))

    def test_unfinished_package_skipped(self) -> None:
        """Half-installed is unfinished.py's: only a reinstall finishes it."""

        for state in ("iH", "iHR", "iUR", "hi", "rc", "rH"):
            with self.subTest(state=state):
                self.assertEqual([], find({"caramos-ky-so"}, {"caramos-ky-so": (state, "1.0")},
                                          {"caramos-ky-so": "2.0"}))

    def test_a_package_whose_script_fails_takes_the_fixed_version(self) -> None:
        """A release repairs its own script that failed: unpacked or half-configured, newer and listed → in the set."""

        for state in ("iU", "iF"):
            with self.subTest(state=state):
                self.assertEqual(["fcitx5-lotus"], find({"fcitx5-lotus"}, {"fcitx5-lotus": (state, "3.5.6")},
                                                        {"fcitx5-lotus": "3.5.7"}))
                self.assertEqual([], find_upgrades({"fcitx5-lotus"}, {"fcitx5-lotus": (state, "3.5.6")},
                                                   {"fcitx5-lotus": "3.5.7"}, listed={"fcitx5-lotus": "3.5.6"}))

    def test_held_package_skipped(self) -> None:
        self.assertEqual(["caramos-ky-so"],
                         find({"caramos-business", "caramos-ky-so"},
                              {"caramos-business": ("ii", "0.3.1"), "caramos-ky-so": ("ii", "0.1.0")},
                              {"caramos-business": "0.4.0", "caramos-ky-so": "0.2.0"}, holds={"caramos-business"}))

    def test_ota_and_app_center_excluded(self) -> None:
        self.assertEqual(frozenset({"caramos-ota", "caramos-app-center"}), own_apps.EXCLUDED)
        self.assertEqual([], find({"caramos-ota", "caramos-app-center"},
                                  {"caramos-ota": ("ii", "1.5.4"), "caramos-app-center": ("ii", "1.4.3")},
                                  {"caramos-ota": "1.7.0", "caramos-app-center": "1.5.0"}))

    def test_not_newer_skipped(self) -> None:
        self.assertEqual([], find({"caramos-business", "caramos-ky-so", "opensc"},
                                  {"caramos-business": ("ii", "0.4.0"), "caramos-ky-so": ("ii", "0.2.0"),
                                   "opensc": ("ii", "0.25.0")},
                                  {"caramos-business": "0.3.1", "caramos-ky-so": "0.2.0", "opensc": None}),
                         "older, the same, or no candidate from the PPA")

    def test_not_in_the_ppa_lists_never_looked_at(self) -> None:
        status = mock.Mock(return_value=("ii", "1.0"))
        own_apps.upgradable_own_apps(status=status, candidate=lambda name: "2.0", newer=newer, held=set,
                                     names=lambda: set(), allowed=lambda name: "2.0")
        status.assert_not_called()

    def test_a_package_goes_up_to_the_listed_version_only(self) -> None:
        business = {"caramos-business"}, {"caramos-business": ("ii", "0.4.2")}, {"caramos-business": "0.4.3"}
        with mock.patch.object(own_apps, "log_info") as log_info:
            self.assertEqual([], find_upgrades(*business, listed={"caramos-business": "0.4.2"}))
        log_info.assert_called_once_with("caramos-business 0.4.3 is on the PPA, but this caramos-ota does not list it: "
                                         "not updated (0.4.2)")
        with mock.patch.object(own_apps, "log_info") as log_info:
            found = find_upgrades(*business, listed={"caramos-business": "0.4.3"})
        self.assertEqual([Upgrade("caramos-business", "0.4.2", "0.4.3")], found)
        self.assertEqual("caramos-business=0.4.3", found[0].spec)
        log_info.assert_not_called()

    def test_an_unlisted_package_stays(self) -> None:
        with mock.patch.object(own_apps, "log_info") as log_info:
            found = find_upgrades({"opensc", "veyon"}, {"opensc": ("ii", "0.25"), "veyon": ("ii", "4.11.7")},
                                  {"opensc": "0.26", "veyon": "4.11.8"}, listed={"veyon": "4.11.8"})
        self.assertEqual(["veyon"], [upgrade.name for upgrade in found])
        self.assertIn("opensc 0.26 is on the PPA", log_info.call_args.args[0])

    def test_an_older_offer_than_the_list_is_taken(self) -> None:
        # Launchpad has not published the listed version yet: what is there is on the way to it.
        self.assertEqual([Upgrade("caramos-business", "0.4.1", "0.4.2")],
                         find_upgrades({"caramos-business"}, {"caramos-business": ("ii", "0.4.1")},
                                       {"caramos-business": "0.4.2"}, listed={"caramos-business": "0.4.3"}))

    def test_an_unlisted_version_of_a_held_package_does_not_ask_for_the_holds(self) -> None:
        held = mock.Mock(return_value=set())
        own_apps.upgradable_own_apps(status=lambda name: ("ii", "1.0"), candidate=lambda name: "2.0", newer=newer,
                                     held=held, names=lambda: {"opensc"}, allowed=lambda name: None)
        held.assert_not_called()


class SimulateTests(unittest.TestCase):
    def simulated(self, case: str) -> Simulation:
        code, stdout, stderr = simulation_of(case)
        result = mock.Mock(returncode=code, stdout=stdout, stderr=stderr)
        with mock.patch.object(own_apps, "run_command", return_value=result), \
                mock.patch.object(own_apps, "log_info") as log_info:
            simulation = own_apps.simulate(["x=1"])
        self.log = [call.args[0] for call in log_info.call_args_list]
        return simulation

    def test_simulation_is_read(self) -> None:
        fcitx5 = "5.1.7-1build3+caramos2"
        gcc, libc = "14.2.0-4ubuntu2~24.04.2", "2.39-0ubuntu8.13"
        desktop = "1.7.0.1-0caramos1"
        for case, installs, removes in (
                ("ppa-upgrade", dict.fromkeys(("fcitx5", "fcitx5-data", "fcitx5-modules", "libfcitx5config6",
                                               "libfcitx5core7", "libfcitx5utils2"), fcitx5), set()),
                ("new-dependency", {"python3-smbc": "1.0.25.1-1build4", "caramos-business": "0.4.3"}, set()),
                ("engine-pulled-in", {"caramos-ota": "1.7.0.2-0caramos1", "fastfetch": "2.72.0-0caramos1"}, set()),
                ("named-removal", {"xfce4-caramos-plugin": "2.1.0"}, {"old-plugin"}),
                ("purge", {"xfce4-caramos-plugin": "2.1.0"}, {"old-plugin"}),
                ("both-architectures", {"libveyon": "1:4.11.8-0caramos1"}, set()),
                ("new-i386-package", {"gcc-14-base": gcc, "libgcc-s1": gcc, "libstdc++6": gcc, "libc6": libc,
                                      "libc-bin": libc, "libunistring5": "1.1-2build1.1",
                                      "libidn2-0": "2.3.7-2build1.1", "libpcsclite1": "2.0.3-1build1"}, set()),
                ("no-label", {"nolabel-app": "2.0"}, set()),
                ("strange-label", {"hostile-app": "2.0"}, set()),
                ("nothing-to-do", {}, set()),
                # apt takes one out to put its new version in: "0 to remove", and --no-remove lets it.
                ("conflicting-pair", {"caramos-dock": "2", "caramos-panel": "2"}, set()),
                ("other-architecture-goes", {"caramos-ink": "2"}, {"caramos-ink"}),
                ("fix-broken", {"caramos-desktop-xfce": desktop, "caramos-settings-common": desktop}, set())):
            with self.subTest(case=case):
                self.assertEqual(Simulation(True, installs, frozenset(removes)), self.simulated(case))
                self.assertEqual([], self.log)

    def test_what_apt_refuses_is_not_ok_and_the_log_has_its_words(self) -> None:
        for case, words in (("version-gone", "E: Version '5.1.7-1build3+caramos1' for 'fcitx5' was not found"),
                            ("held-dependency", "fcitx5 : Depends: libfcitx5core7 (= 5.1.7-1build3+caramos2) but "
                                                "5.1.7-1build3 is to be installed"),
                            ("held-package-asked", "E: Held packages were changed"),
                            ("unmet-dependencies", "caramos-settings-common : Depends: caramos-branding "
                                                   "(= 1.7.0-0caramos1)")):
            with self.subTest(case=case):
                simulation = self.simulated(case)
                self.assertEqual((False, {}, frozenset()), (simulation.ok, simulation.installs, simulation.removes))
                self.assertEqual(1, len(self.log), "one line")
                self.assertIn(words, self.log[0])
                self.assertNotIn("\n", self.log[0])
                self.assertIn(words, simulation.words, "the same words for the caller (plan 4b Task 1)")
                self.assertTrue(self.log[0].endswith(simulation.words))

    def test_the_native_version_counts_when_the_architectures_differ(self) -> None:
        for lines in (["Inst opensc [1] (3 P:1/n [amd64])", "Inst opensc:i386 [1] (2 U:1/n [i386])"],
                      ["Inst opensc:i386 [1] (2 U:1/n [i386])", "Inst opensc [1] (3 P:1/n [amd64])"]):
            with self.subTest(lines=lines), \
                    mock.patch.object(own_apps, "run_command",
                                      return_value=mock.Mock(returncode=0, stdout="\n".join(lines), stderr="")):
                self.assertEqual({"opensc": "3"}, own_apps.simulate(["opensc=3"]).installs)

    def test_only_a_later_install_of_the_same_package_undoes_a_removal(self) -> None:
        put_in, taken_out = "Inst opensc [1] (2 P:1/n [amd64])", "Remv opensc [1]"
        for lines, removes in (([taken_out, put_in], set()), (["Purg opensc [1]", put_in], set()),
                               ([put_in, taken_out], {"opensc"}),
                               ([taken_out, "Inst opensc:i386 (2 P:1/n [i386])"], {"opensc"})):
            with self.subTest(lines=lines), \
                    mock.patch.object(own_apps, "run_command",
                                      return_value=mock.Mock(returncode=0, stdout="\n".join(lines), stderr="")):
                self.assertEqual(frozenset(removes), own_apps.simulate(["opensc=2"]).removes)

    def test_a_line_it_cannot_read_is_a_refusal(self) -> None:
        # Another apt with another form: what it would do is not known, so nothing runs.
        for line in ("Inst caramos-ota", "Inst caramos-ota 1.7.0 => 1.7.0.2", "Remv", "Inst (1.0 x)"):
            with self.subTest(line=line), mock.patch.object(own_apps, "log_warn") as log_warn, \
                    mock.patch.object(own_apps, "run_command",
                                      return_value=mock.Mock(returncode=0, stdout=f"Inst fcitx5 (1 x)\n{line}\n",
                                                             stderr="")):
                self.assertEqual(Simulation(False, {}, frozenset(), f"apt-get printed a line that cannot be read: {line}"),
                                 own_apps.simulate(["fcitx5=1"]))
                self.assertIn(line, log_warn.call_args.args[0])

    def test_the_command(self) -> None:
        with mock.patch.object(own_apps, "run_command",
                               return_value=mock.Mock(returncode=0, stdout="", stderr="")) as run:
            own_apps.simulate(["fcitx5=5.1.8", "opensc=0.26"])
        self.assertEqual(["apt-get", "-s", "install", "--yes", "-o", "APT::Get::AutomaticRemove=false", "--",
                          "fcitx5=5.1.8", "opensc=0.26"], run.call_args.args[0],
                         "no --no-remove: with it, apt does not say what it would remove")
        self.assertEqual("C.UTF-8", run.call_args.kwargs["env"]["LC_ALL"])
        self.assertTrue(run.call_args.kwargs["capture"])
        self.assertTrue(run.call_args.kwargs["allow_fail"])


class RefusalTests(unittest.TestCase):
    PACKAGES = release({"xfce4-caramos-plugin": "2.1.0", "opensc": "0.26", "caramos-business": "0.4.3"},
                       may_remove={"old-plugin": "xfce4-caramos-plugin"},
                       with_this_release=("caramos-settings-common",))
    PPA = {"xfce4-caramos-plugin": "2.1.0", "opensc": "0.27", "caramos-settings-common": "1.7.0.2-0caramos1",
           "fastfetch": "2.72"}

    def refusal(self, installs: dict[str, str], removes: set[str] = frozenset(),
                asked: tuple[str, ...] = ("xfce4-caramos-plugin",), ppa: dict[str, str] | None = None,
                ok: bool = True) -> str:
        with mock.patch.object(own_apps, "version_gt", newer):
            return own_apps.refusal(Simulation(ok, installs, frozenset(removes)), set(asked), self.PACKAGES, ENGINE,
                                    self.PPA if ppa is None else ppa)

    def test_what_the_release_lists_may_go_in(self) -> None:
        self.assertEqual("", self.refusal({"xfce4-caramos-plugin": "2.1.0"}))
        self.assertEqual("", self.refusal({}), "it is there already")

    def test_what_apt_refuses(self) -> None:
        self.assertNotEqual("", self.refusal({}, ok=False))

    def test_the_engine_and_the_app_center_have_their_own_way_in(self) -> None:
        for name in ("caramos-ota", "caramos-app-center"):
            for ppa in (self.PPA, {**self.PPA, name: "9.9"}):
                with self.subTest(name=name, on_the_ppa=name in ppa):
                    self.assertIn(name, self.refusal({"xfce4-caramos-plugin": "2.1.0", name: "9.9"}, ppa=ppa))

    def test_what_was_asked_for_must_be_the_ppa_s(self) -> None:
        for ppa in ({}, {"xfce4-caramos-plugin": "2.2.0"}):
            with self.subTest(ppa=ppa):
                self.assertIn("xfce4-caramos-plugin 2.1.0", self.refusal({"xfce4-caramos-plugin": "2.1.0"}, ppa=ppa),
                              "the lists changed or could not be read since the upgrade was found")

    def test_a_dependency_above_the_list_is_refused(self) -> None:
        why = self.refusal({"xfce4-caramos-plugin": "2.1.0", "opensc": "0.27"})
        self.assertIn("opensc 0.27", why)
        self.assertIn("0.26", why)
        self.assertIn("caramos-settings-common 1.7.0.2-0caramos1",
                      self.refusal({"caramos-settings-common": "1.7.0.2-0caramos1"}),
                      "the packages of caramos-desktop go up to the engine's own release")
        for version in (ENGINE, REBUILT):
            self.assertEqual("", self.refusal({"caramos-settings-common": version},
                                              ppa={"caramos-settings-common": version}), version)

    def test_an_unlisted_dependency_is_refused(self) -> None:
        self.assertIn("fastfetch 2.72", self.refusal({"xfce4-caramos-plugin": "2.1.0", "fastfetch": "2.72"}))

    def test_a_new_ubuntu_dependency_is_fine(self) -> None:
        self.assertEqual("", self.refusal({"xfce4-caramos-plugin": "2.1.0", "python3-smbc": "1.0.25"}))
        for ppa in ({"xfce4-caramos-plugin": "2.1.0"}, self.PPA):
            with self.subTest(ppa=ppa):
                self.assertEqual("", self.refusal({"xfce4-caramos-plugin": "2.1.0", "opensc": "0.28"}, ppa=ppa),
                                 "Ubuntu's newer version of a package CaramOS rebuilds")

    def test_a_removal(self) -> None:
        plugin = {"xfce4-caramos-plugin": "2.1.0"}
        self.assertEqual("", self.refusal(plugin, {"old-plugin"}))
        self.assertIn("firefox", self.refusal(plugin, {"old-plugin", "firefox"}))
        self.assertIn("old-plugin", self.refusal({"opensc": "0.26"}, {"old-plugin"}, asked=("opensc",),
                                                 ppa={"opensc": "0.26"}), "named, but for another package")
        self.assertIn("old-plugin", self.refusal(plugin, {"old-plugin"}, asked=()), "nothing was asked for by name")


class PpaCandidatesTests(unittest.TestCase):
    def test_only_names_the_ppa_has_are_looked_up(self) -> None:
        policy = {"opensc": "0.27", "xfdesktop4": None}
        with mock.patch.object(own_apps, "ppa_package_names", return_value={"opensc", "xfdesktop4", "veyon"}), \
                mock.patch.object(own_apps, "candidate_from_ppa", side_effect=policy.__getitem__):
            self.assertEqual({"opensc": "0.27"}, own_apps.ppa_candidates(["libc6", "opensc", "xfdesktop4"]),
                             "libc6 is not on the PPA, xfdesktop4's candidate is Mint's")

    def test_an_answer_it_cannot_get_is_an_error(self) -> None:
        # refusal() takes a name without a candidate here for a package of Ubuntu's, which may go in at any version.
        lists = "Package: opensc\n"
        policy = policy_text("opensc", "0.26", "0.27", [("0.27", [MAIN_PPA])])
        for files, helper, cache in ((False, (0, lists), (0, policy)), (True, (100, lists), (0, policy)),
                                     (True, (0, ""), (0, policy)), (True, (0, lists), (100, policy)),
                                     (True, (0, lists), (0, ""))):
            def run(args: list[str], **kwargs: object) -> mock.Mock:
                code, stdout = helper if args[0] == own_apps.APT_HELPER else cache
                return mock.Mock(returncode=code, stdout=stdout, stderr="")

            with self.subTest(files=files, helper=helper, cache=cache), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(own_apps, "APT_LISTS_DIR", Path(tmp)), \
                    mock.patch.object(own_apps, "run_command", side_effect=run):
                if files:
                    (Path(tmp) / MAIN_LIST).touch()
                with self.assertRaises(OSError):
                    own_apps.ppa_candidates(["opensc"])


class UpdateTests(unittest.TestCase):
    def test_one_install_and_auto_marks_restored(self) -> None:
        machine = Machine({"xfdesktop4": "4.19", "xfdesktop4-data": "4.19"},
                          auto={"xfdesktop4-data", "not-in-the-set"})
        self.assertEqual(["xfdesktop4", "xfdesktop4-data"], machine.update())
        self.assertEqual([("auto", "xfdesktop4", "xfdesktop4-data"),
                          ("simulate", "xfdesktop4=4.19", "xfdesktop4-data=4.19"),
                          ("install", "xfdesktop4=4.19", "xfdesktop4-data=4.19"),
                          ("mark", "xfdesktop4-data")], machine.calls)
        self.assertEqual(["Updating CaramOS packages: xfdesktop4 0.0.1 → 4.19, xfdesktop4-data 0.0.1 → 4.19"],
                         machine.lines("info"))

    def test_no_auto_package_no_mark(self) -> None:
        machine = Machine({"caramos-business": "0.4.3"})
        machine.update()
        self.assertEqual([], machine.ran("mark"))

    def test_a_failed_install_still_restores_the_marks(self) -> None:
        machine = Machine({"fcitx5": "5.1.8", "libfcitx5core7": "5.1.8"}, install=lambda names: False,
                          auto={"libfcitx5core7"})
        self.assertEqual([], machine.update())
        self.assertEqual([("mark", "libfcitx5core7")], machine.ran("mark"))

    def test_nothing_to_upgrade_asks_nobody(self) -> None:
        machine = Machine({})
        self.assertEqual([], machine.update())
        machine.decide.assert_not_called()
        self.assertEqual([], machine.calls)
        self.assertEqual([], machine.logged)

    def test_the_gate_holds_the_packages(self) -> None:
        for reason in ("rollout", "rollout-unreachable"):
            with self.subTest(reason=reason):
                machine = Machine({"caramos-business": "0.4.3"},
                                  decision=Decision(False, reason, "the release goes to 5% of the computers"))
                self.assertEqual([], machine.update())
                self.assertEqual([], machine.calls)
                self.assertEqual([("info", f"CaramOS packages wait: {reason} (the release goes to 5% of the "
                                           "computers)")], machine.logged)

    def test_a_broken_gate_holds_the_packages(self) -> None:
        """Asked with cli.gate's time limit: the import of rollout inside it, and a gate that ends the program or hangs
        holds the packages as one that raises."""

        release = threading.Event()

        def hangs(*_args: object, **_kwargs: object) -> None:
            release.wait(30)

        def not_imported(module: object) -> contextlib.AbstractContextManager:
            """`from . import rollout` takes the package's attribute before sys.modules."""

            stack = contextlib.ExitStack()
            stack.enter_context(mock.patch.dict(sys.modules, {"caramos_ota.rollout": module}))
            if module is None:
                stack.callback(setattr, caramos_ota, "rollout", rollout)
                delattr(caramos_ota, "rollout")
            return stack

        for name, module, effect in (("it raises", rollout, RuntimeError("the gate broke")),
                                     ("it cannot be imported", None, None),
                                     ("it ends the program", rollout, SystemExit(3)),
                                     ("it hangs", rollout, hangs)):
            with self.subTest(name), not_imported(module), \
                    mock.patch.object(cli, "GATE_SECONDS", 0.2), mock.patch.object(cli, "log_warn") as warned:
                machine = Machine({"caramos-business": "0.4.3"})
                machine.decide.side_effect = effect
                self.assertEqual([], machine.update())
                self.assertEqual([], machine.calls)
                self.assertEqual(["CaramOS packages not updated: the rollout gate did not answer"],
                                 machine.lines("error"))
                self.assertIn("Rollout: decide failed", warned.call_args.args[0])
            release.set()
            release = threading.Event()
            for thread in threading.enumerate():
                if thread.name == cli.GATE_THREAD:
                    thread.join(30)

    def test_a_module_that_ends_the_program_ends_only_this_step(self) -> None:
        machine = Machine({"caramos-business": "0.4.3"})
        machine.load = mock.Mock(side_effect=SystemExit(3))
        self.assertEqual([], machine.update())
        self.assertEqual(["CaramOS packages not updated: SystemExit"], machine.lines("error"))

    def test_a_script_that_failed_waits_for_the_gate_too(self) -> None:
        machine = Machine({"fcitx5-lotus": "3.5.7"}, decision=Decision(False, "rollout", "5%"))
        self.assertEqual([], machine.update())
        self.assertEqual([], machine.calls)

    def test_what_went_in_is_read_from_dpkg(self) -> None:
        """apt-get ends with 100 as soon as any package on the computer is unconfigured; dpkg says what went in."""

        for installed, expected in (({"fcitx5": "5.1.8", "libfcitx5core7": "5.1.8"}, ["fcitx5", "libfcitx5core7"]),
                                    ({"fcitx5": "5.1.8"}, ["fcitx5"])):
            with self.subTest(installed=installed):
                machine = Machine({"fcitx5": "5.1.8", "libfcitx5core7": "5.1.8"},
                                  install=lambda names: False)
                self.assertEqual(expected,
                                 machine.update(went_in=lambda name, version: installed.get(name) == version))

    def test_the_gate_is_asked_about_the_installed_engine(self) -> None:
        # The package's version: PRODUCT_VERSION of a test build is the branch's.
        machine = Machine({"caramos-business": "0.4.3"})
        machine.update(engine=lambda: "1.7.0~test5-0caramos1")
        machine.decide.assert_called_once_with("1.7.0~test5-0caramos1", asker="packages")
        with mock.patch.object(own_apps, "installed_version", return_value="1.7.0~test5-0caramos1") as installed:
            self.assertEqual("1.7.0~test5-0caramos1", own_apps.installed_engine())
        installed.assert_called_once_with("caramos-ota")

    def test_the_list_is_the_release_s_and_the_engine_s(self) -> None:
        packages = release({"opensc": "0.26"}, with_this_release=("caramos-branding",))
        machine = Machine({}, packages=packages)
        find = mock.Mock(return_value=[])
        machine.update(find=find)
        allowed = find.call_args.kwargs["allowed"]
        self.assertEqual(["0.26", "1.7.0.1+", None],
                         [allowed(name) for name in ("opensc", "caramos-branding", "veyon")])

    SET = ("caramos-branding", "caramos-desktop-xfce", "caramos-settings-common", "caramos-settings-xfce")

    def machine_with_the_set(self, offered: str) -> Machine:
        """A machine at ENGINE, whose list names the packages of caramos-desktop, and the PPA with them at `offered`."""

        return Machine(dict.fromkeys(self.SET, offered), packages=release({}, with_this_release=self.SET))

    def check(self, machine: Machine, installed: str) -> list[str]:
        """One daily check with the real search, from a PPA list to the refusal."""

        def find(allowed: Callable[[str], str | None]) -> list[Upgrade]:
            return own_apps.upgradable_own_apps(
                status=lambda name: ("ii ", installed), candidate=machine.ppa.get, newer=newer, held=set,
                names=lambda: set(machine.ppa), allowed=allowed)

        return machine.update(find=find)

    def test_a_rebuild_of_the_set_goes_in(self) -> None:
        """caramos-desktop is built again after Launchpad failed: -0caramos2 of the release that is installed goes in
        at the next check, and caramos-ota, still at -0caramos1, need not change (review R3)."""

        machine = self.machine_with_the_set(REBUILT)
        self.assertEqual(sorted(self.SET), self.check(machine, installed="1.7.0-0caramos1"),
                         "the check that brought caramos-ota")
        self.assertEqual([("install", *(f"{name}={REBUILT}" for name in sorted(self.SET)))],
                         machine.ran("install", "install, may remove"), "in one transaction")
        machine = self.machine_with_the_set(REBUILT)
        self.assertEqual(sorted(self.SET), self.check(machine, installed=ENGINE), "a machine that has the first build")
        self.assertEqual([], self.check(self.machine_with_the_set(REBUILT), installed=REBUILT))

    def test_the_next_release_of_the_set_waits(self) -> None:
        """Until caramos-ota had its turn, and so does a rebuild of the next release."""

        for offered in ("1.7.0.2-0caramos1", "1.7.0.2-0caramos2"):
            with self.subTest(offered):
                machine = self.machine_with_the_set(offered)
                self.assertEqual([], self.check(machine, installed=ENGINE))
                self.assertEqual([], machine.calls)
                self.assertEqual(len(self.SET), len([line for line in machine.lines("info") if offered in line]))

    def test_a_broken_list_updates_nothing(self) -> None:
        load, find = release_packages.load, mock.Mock()
        machine = Machine({"caramos-business": "0.4.3"})
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "ppa_packages.json"
            broken.write_text("{", encoding="utf-8")
            machine.load = lambda: load(broken)
            self.assertEqual([], machine.update(find=find))
        find.assert_not_called()
        machine.decide.assert_not_called()
        self.assertEqual([], machine.calls)
        self.assertEqual(1, len(machine.logged))
        self.assertIn("ppa_packages.json", machine.lines("error")[0])

    def test_the_engine_is_never_pulled_in(self) -> None:
        # TC-ROL-13: a package of the PPA that needs a newer caramos-ota waits until caramos-ota had its turn.
        machine = Machine({"caramos-business": "0.4.3", "fastfetch": "2.72"}, simulate=lambda names: (
            {"caramos-ota": "1.7.0.2-0caramos1"} if "fastfetch" in names else {}, set()))
        self.assertEqual(["caramos-business"], machine.update())
        self.assertEqual([("simulate", "caramos-business=0.4.3", "fastfetch=2.72"),
                          ("simulate", "caramos-business=0.4.3"), ("install", "caramos-business=0.4.3"),
                          ("simulate", "fastfetch=2.72")], machine.ran("simulate", "install", "install, may remove"))
        self.assertIn("fastfetch", machine.lines("error")[0])
        self.assertIn("caramos-ota 1.7.0.2-0caramos1", machine.lines("error")[0])

    def test_a_dependency_above_the_list_is_refused(self) -> None:
        machine = Machine({"caramos-business": "0.4.3"}, ppa={"opensc": "0.27"},
                          packages=release({"caramos-business": "0.4.3", "opensc": "0.26"}),
                          simulate=lambda names: ({"opensc": "0.27"}, set()))
        self.assertEqual([], machine.update())
        self.assertEqual([], machine.ran("install", "install, may remove"))

    def test_a_new_ubuntu_dependency_is_fine(self) -> None:
        machine = Machine({"caramos-business": "0.4.3"}, simulate=lambda names: ({"python3-smbc": "1.0.25"}, set()))
        self.assertEqual(["caramos-business"], machine.update())
        self.assertEqual([("install", "caramos-business=0.4.3")], machine.ran("install", "install, may remove"))

    PLUGIN = release({"xfce4-caramos-plugin": "2.1.0", "opensc": "0.26"},
                     may_remove={"old-plugin": "xfce4-caramos-plugin"})

    def test_a_named_removal_is_allowed(self) -> None:
        machine = Machine({"opensc": "0.26", "xfce4-caramos-plugin": "2.1.0"}, packages=self.PLUGIN,
                          simulate=lambda names: ({}, {"old-plugin"}))
        self.assertEqual(["opensc", "xfce4-caramos-plugin"], machine.update())
        self.assertEqual([("install, may remove", "opensc=0.26", "xfce4-caramos-plugin=2.1.0")],
                         machine.ran("install", "install, may remove"))
        self.assertTrue(any("old-plugin" in line for line in machine.lines("info")), "the log says what goes")
        self.assertIn("DPkg::Lock::Timeout=0", machine.options[0],
                      "apt-get works out its transaction after the wait for dpkg's lock, and nothing would stop it "
                      "from removing what another program put in meanwhile")

    def test_a_ppa_that_cannot_be_read_updates_nothing(self) -> None:
        machine = Machine({"caramos-business": "0.4.3", "opensc": "0.26"})
        self.assertEqual([], machine.update(ppa=mock.Mock(side_effect=OSError("could not read the list"))))
        self.assertEqual([], machine.ran("install", "install, may remove"))
        self.assertIn("could not read the list", machine.lines("error")[0])

    def test_an_unnamed_removal_is_refused(self) -> None:
        machine = Machine({"xfce4-caramos-plugin": "2.1.0"}, packages=self.PLUGIN,
                          simulate=lambda names: ({}, {"old-plugin", "firefox"}))
        self.assertEqual([], machine.update())
        self.assertEqual([], machine.ran("install", "install, may remove"))
        self.assertIn("firefox", machine.lines("error")[0])

    def test_a_named_removal_for_another_package_is_refused(self) -> None:
        machine = Machine({"opensc": "0.26", "veyon": "4.12", "xfce4-caramos-plugin": "2.1.0"},
                          packages=release({**self.PLUGIN.versions, "veyon": "4.12"}, dict(self.PLUGIN.may_remove)),
                          simulate=lambda names: ({}, {"old-plugin"}) if len(names) == 1 else None)
        self.assertEqual(["xfce4-caramos-plugin"], machine.update(), "each alone: only the plugin may remove it")
        self.assertEqual([("install, may remove", "xfce4-caramos-plugin=2.1.0")],
                         machine.ran("install", "install, may remove"))

    def test_failure_never_raises(self) -> None:
        def broken(allowed: object) -> list[Upgrade]:
            raise OSError("apt-helper is missing")

        machine = Machine({})
        self.assertEqual([], machine.update(find=broken))
        self.assertEqual(1, len(machine.logged))
        self.assertIn("apt-helper is missing", machine.lines("error")[0])

    def test_a_failing_auto_query_installs_nothing(self) -> None:
        def auto(names: list[str]) -> set[str]:
            raise OSError("apt-mark is missing")

        machine = Machine({"caramos-business": "0.4.3"})
        self.assertEqual([], machine.update(auto=auto))
        self.assertEqual([], machine.ran("install", "install, may remove"))

    def test_a_failing_mark_still_reports_the_upgrade(self) -> None:
        def mark_auto(names: list[str]) -> None:
            raise OSError("apt-mark is missing")

        self.assertEqual(["fcitx5"], Machine({"fcitx5": "5.1.8"}, auto={"fcitx5"}).update(mark_auto=mark_auto))

    def test_the_command_never_removes_what_was_not_simulated(self) -> None:
        self.assertIs(apt.install_packages,
                      inspect.signature(own_apps.update_installed_own_apps).parameters["install"].default)
        with mock.patch.object(apt, "run_command") as run:
            Machine({"fcitx5": "5.1.8", "libfcitx5core7": "5.1.8"}).update(install=apt.install_packages)
        self.assertEqual([mock.call(apt.apt_get("install", "--yes", "--no-remove", "-o",
                                                "APT::Get::AutomaticRemove=false", "--", "fcitx5=5.1.8",
                                                "libfcitx5core7=5.1.8"), env=mock.ANY)], run.call_args_list,
                         "it waits for dpkg's lock as every install does")

    def test_the_self_update_command_is_unchanged(self) -> None:
        with mock.patch.object(apt, "run_command") as run:
            self.assertTrue(apt.install_packages(["caramos-ota", "fcitx5-lotus"]))
        self.assertEqual(apt.apt_get("install", "--yes", "--", "caramos-ota", "fcitx5-lotus"), run.call_args.args[0])
        self.assertNotIn("--no-remove", run.call_args.args[0])

    def test_one_bad_package_does_not_stop_the_others(self) -> None:
        upgrades = {"caramos-business": "0.4.3", "veyon-service": "4.12", "xfdesktop4": "4.19",
                    "xfdesktop4-data": "4.19"}
        alone = [("install", f"{name}={version}") for name, version in upgrades.items()]
        together = ("install", *(f"{name}={version}" for name, version in upgrades.items()))
        failing = Machine(upgrades, install=lambda names: "veyon-service" not in names)
        refusing = Machine(upgrades, simulate=lambda names: None if "veyon-service" in names else ({}, set()))
        for machine, expected in ((failing, [together, *alone]), (refusing, [alone[0], *alone[2:]])):
            with self.subTest(expected=len(expected)):
                self.assertEqual(["caramos-business", "xfdesktop4", "xfdesktop4-data"], machine.update())
                self.assertEqual(expected, machine.ran("install", "install, may remove"),
                                 "xfdesktop4 and xfdesktop4-data go together first; one by one only after a failure")
                self.assertEqual(5, len(machine.ran("simulate")), "each one alone is simulated too")
                self.assertEqual(1, len(machine.lines("error")))
                self.assertIn("veyon-service", machine.lines("error")[0], "the log names the one that still fails")

    def test_a_set_that_raises_is_tried_one_by_one(self) -> None:
        def install(names: list[str]) -> bool:
            if len(names) > 1:
                raise OSError("no memory for apt-get")
            return True

        machine = Machine({"fastfetch": "2.72", "opensc": "0.26"}, install=install)
        self.assertEqual(["fastfetch", "opensc"], machine.update())
        self.assertIn("no memory for apt-get", machine.lines("warn")[0])
        self.assertEqual([], machine.lines("error"))

    def test_an_error_without_words_is_no_success(self) -> None:
        for upgrades in ({"opensc": "0.26"}, {"fastfetch": "2.72", "opensc": "0.26"}):
            with self.subTest(upgrades=len(upgrades)):
                machine = Machine(upgrades, install=mock.Mock(side_effect=OSError()))
                self.assertEqual([], machine.update())
                self.assertIn("OSError", machine.lines("error")[0])

    def test_a_single_package_is_not_tried_twice(self) -> None:
        machine = Machine({"caramos-business": "0.4.3"}, install=lambda names: False)
        self.assertEqual([], machine.update())
        self.assertEqual(1, len(machine.ran("simulate")))
        self.assertEqual(1, len(machine.ran("install")))
        self.assertEqual(1, len(machine.lines("error")))

    def test_auto_marks_restored_after_the_fallback(self) -> None:
        machine = Machine({"fcitx5": "5.1.8", "libfcitx5core7": "5.1.8"}, auto={"libfcitx5core7", "fcitx5"},
                          install=lambda names: names == ["libfcitx5core7"])
        self.assertEqual(["libfcitx5core7"], machine.update())
        self.assertEqual([("mark", "fcitx5", "libfcitx5core7")], machine.ran("mark"))
        self.assertEqual("mark", machine.calls[-1][0], "marks after every try")

    def test_a_retry_that_raises_never_raises(self) -> None:
        def install(names: list[str]) -> bool:
            if names == ["fastfetch"]:
                raise OSError("apt-get vanished")
            return len(names) == 1

        machine = Machine({"fastfetch": "2.72", "opensc": "0.26"}, install=install, auto={"opensc"})
        self.assertEqual(["opensc"], machine.update())
        self.assertEqual([("mark", "opensc")], machine.ran("mark"))
        self.assertIn("apt-get vanished", machine.lines("error")[0])

    def test_the_engine_starts_without_the_list_and_the_gate(self) -> None:
        code = ("import sys, caramos_ota.cli\n"
                "print([name for name in ('rollout', 'release_packages') if 'caramos_ota.' + name in sys.modules])")
        folder = Path(own_apps.__file__).parents[1]
        found = subprocess.run([sys.executable, "-B", "-c", code], cwd=folder, capture_output=True, text=True,
                               check=True)
        self.assertEqual("[]\n", found.stdout)

    def test_the_apt_mark_commands(self) -> None:
        result = mock.Mock(returncode=0, stdout="xfdesktop4-data\n")
        with mock.patch.object(own_apps, "run_command", return_value=result) as run:
            self.assertEqual({"xfdesktop4-data"}, own_apps.auto_installed(["xfdesktop4", "xfdesktop4-data"]))
            self.assertEqual(["apt-mark", "showauto", "xfdesktop4", "xfdesktop4-data"], run.call_args.args[0])
            own_apps.mark_auto(["xfdesktop4-data"])
            self.assertEqual(["apt-mark", "auto", "xfdesktop4-data"], run.call_args.args[0])

    def test_a_failing_showauto_is_an_error(self) -> None:
        with mock.patch.object(own_apps, "run_command", return_value=mock.Mock(returncode=1, stdout="")):
            with self.assertRaises(OSError):
                own_apps.auto_installed(["fcitx5"])


class ConditionTests(unittest.TestCase):
    """A check that nobody started downloads nothing on a metered connection, on a low battery or a full disk."""

    WAITS = ((auto_update.METERED, {"metered": True}), (auto_update.BATTERY, {"battery_low": True}),
             (auto_update.DISK, {"low_disk": [Shortage("/", 1536 * MIB, 512 * MIB)]}))

    def update(self, machine: Machine, found: dict[str, object], **options: object) -> list[str]:
        with contextlib.ExitStack() as stack:
            for name, fine in (("metered", False), ("battery_low", False), ("low_disk", [])):
                stack.enter_context(mock.patch.object(auto_update, name, return_value=found.get(name, fine)))
            return machine.update(conditions=auto_update.conditions, **options)

    def test_each_makes_the_packages_wait_until_the_next_check(self) -> None:
        for reason, found in self.WAITS:
            with self.subTest(reason=reason):
                machine = Machine({"caramos-business": "0.4.3"})
                self.assertEqual([], self.update(machine, found))
                self.assertEqual([], machine.calls)
                machine.decide.assert_not_called()
                self.assertEqual(1, len(machine.logged), machine.logged)
                self.assertRegex(machine.lines("info")[0], rf"^CaramOS packages wait: {reason} \(.+\)$")
                self.assertEqual(["caramos-business"], self.update(machine, {}))

    def test_somebody_who_started_it_does_not_wait(self) -> None:
        for reason, found in self.WAITS:
            with self.subTest(reason=reason):
                machine = Machine({"caramos-business": "0.4.3"})
                self.assertEqual(["caramos-business"], self.update(machine, found, by_hand=True))

    def test_nothing_to_upgrade_is_no_wait(self) -> None:
        conditions = mock.Mock(return_value=(auto_update.METERED, "x"))
        machine = Machine({})
        self.assertEqual([], machine.update(conditions=conditions))
        conditions.assert_not_called()
        self.assertEqual([], machine.logged)

    def test_the_conditions_of_the_automatic_update_are_the_default(self) -> None:
        with mock.patch.object(auto_update, "conditions", return_value=(auto_update.METERED, "made up")):
            default = inspect.signature(own_apps.update_installed_own_apps).parameters["conditions"].default
            self.assertEqual((auto_update.METERED, "made up"), default())


class RealGateTests(unittest.TestCase):
    """The same run with the real gate (caramos_ota.rollout), which asks a made-up CaramOS site on 127.0.0.1."""

    BUSINESS = {"caramos-business": "0.4.3"}

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name) / "rollout.json"
        self.landing = FakeLanding()
        self.landing.__enter__()
        self.addCleanup(self.landing.__exit__)
        for patcher in (mock.patch.dict(os.environ, {rollout.URL_ENV: self.landing.rollout_url,
                                                     rollout.BUCKET_ENV: "50"}),
                        mock.patch.object(rollout, "STATE_FILE", self.state),
                        mock.patch.object(rollout, "log_info"), mock.patch.object(rollout, "log_warn")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_machine(self, upgrades: dict[str, str] = BUSINESS, engine: str = ENGINE) -> Machine:
        machine = Machine(upgrades)
        machine.decide = rollout.decide
        self.updated = machine.update(engine=lambda: engine)
        return machine

    def waits(self, reason: str) -> str:
        """Nothing was simulated or installed; the line of the log that says why."""

        machine = self.run_machine()
        self.assertEqual([], self.updated)
        self.assertEqual([], machine.calls)
        self.assertEqual(1, len(machine.logged), machine.logged)
        line = machine.lines("info")[0]
        self.assertRegex(line, rf"^CaramOS packages wait: {reason} \(.+\)$")
        return line

    def asked(self) -> list[str]:
        return [request.path for request in self.landing.requests]

    def test_go(self) -> None:
        for percent in (51, 100):
            with self.subTest(percent=percent):
                self.landing.rows["1.7.0.1"] = percent
                machine = self.run_machine()
                self.assertEqual(["caramos-business"], self.updated)
                self.assertEqual([("install", "caramos-business=0.4.3")], machine.ran("install"))
        self.assertEqual(["/api/rollout?release=1.7.0.1"] * 2, self.asked(), "one question a run, about the release")

    def test_a_test_build_asks_about_itself(self) -> None:
        self.landing.rows["1.7.0~test5"] = 0
        self.run_machine(engine="1.7.0~test5-0caramos1")
        self.assertEqual([], self.updated)
        self.assertEqual(["/api/rollout?release=1.7.0~test5"], self.asked())

    def test_wait_until_its_turn_comes(self) -> None:
        self.landing.rows["1.7.0.1"] = 5
        self.assertIn("5%", self.waits("rollout"))
        self.landing.rows["1.7.0.1"] = 0
        self.waits("rollout")
        self.landing.rows["1.7.0.1"] = 100
        self.run_machine()
        self.assertEqual(["caramos-business"], self.updated)

    def test_a_site_that_does_not_answer(self) -> None:
        self.landing.mode = "error"
        self.waits("rollout-unreachable")

    def test_an_error_of_the_gate(self) -> None:
        # The self-update goes on such an error, the packages wait (TC-ROL-11); at 100% nothing on the computer counts.
        def broken_file() -> object:
            self.state.write_text("garbage", encoding="utf-8")
            return mock.patch.dict(os.environ)

        for name, broken in (("the state file", broken_file),
                             ("the group", lambda: mock.patch.dict(os.environ, {rollout.BUCKET_ENV: "x"}))):
            with self.subTest(name):
                self.landing.rows["1.7.0.1"] = 60
                with broken():
                    self.waits("rollout-unreachable")
                self.landing.rows["1.7.0.1"] = 100
                with broken():
                    self.run_machine()
                self.assertEqual(["caramos-business"], self.updated)

    def test_nothing_to_upgrade_asks_nobody(self) -> None:
        self.run_machine({})
        self.assertEqual([], self.asked())
        self.assertFalse(self.state.exists())


if __name__ == "__main__":
    unittest.main()
