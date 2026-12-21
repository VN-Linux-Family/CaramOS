"""The daily check upgrades every installed package whose newer candidate comes from the CaramOS PPA (design 4.1.3):
the names come from the PPA's own lists, the candidate must be the PPA's, nothing absent is installed, held and
unfinished packages stay, and a failure never fails the check. Every apt call is injected."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import own_apps

MAIN_LIST = "ppa.launchpadcontent.net_vietnamlinuxfamily_caram-os_ubuntu_dists_noble_main_binary-amd64_Packages"
TEST_LIST = ("ppa.launchpadcontent.net_vietnamlinuxfamily_caram-os-test_ubuntu_dists_noble_main_binary-amd64_"
             "Packages.lz4")
UBUNTU_LIST = "archive.ubuntu.com_ubuntu_dists_noble_main_binary-amd64_Packages"

MAIN_PPA = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu noble/main amd64 Packages"
TEST_PPA = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu noble/main amd64 Packages"
UBUNTU = "http://archive.ubuntu.com/ubuntu noble-updates/main amd64 Packages"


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
    return tuple(int(part) for part in left.split(".")) > tuple(int(part) for part in right.split("."))


def find(names: set[str], status: dict[str, tuple[str, str]], candidates: dict[str, str],
         holds: set[str] | None = None) -> list[str]:
    return own_apps.upgradable_own_apps(status=lambda name: status.get(name, ("", "")),
                                        candidate=lambda name: candidates.get(name),
                                        newer=newer, held=lambda: holds or set(), names=lambda: names)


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

    def test_the_installed_candidate_and_no_candidate(self) -> None:
        self.assertEqual("0.3.1", self.candidate(policy_text("caramos-business", "0.3.1", "0.3.1",
                                                             [("0.3.1", [MAIN_PPA])])),
                         "the candidate even when it is the installed one: version_gt decides")
        self.assertIsNone(self.candidate("caramos-business:\n  Installed: (none)\n  Candidate: (none)\n"
                                         "  Version table:\n"))
        self.assertIsNone(self.candidate(""), "apt-cache failed: nothing")
        self.assertIsNone(self.candidate("N: Unable to locate package caramos-business\n"))

    def test_the_policy_runs_in_english(self) -> None:
        result = mock.Mock(returncode=0, stdout="")
        with mock.patch.object(own_apps, "run_command", return_value=result) as run:
            own_apps.apt_policy("caramos-business")
        self.assertEqual(["apt-cache", "policy", "caramos-business"], run.call_args.args[0])
        self.assertEqual("C.UTF-8", run.call_args.kwargs["env"]["LC_ALL"])
        self.assertNotIn("LANGUAGE", run.call_args.kwargs["env"])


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
        for state in ("iU", "iF", "iH", "hi", "rc"):
            with self.subTest(state=state):
                self.assertEqual([], find({"caramos-ky-so"}, {"caramos-ky-so": (state, "1.0")},
                                          {"caramos-ky-so": "2.0"}))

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
                                     names=lambda: set())
        status.assert_not_called()


class UpdateTests(unittest.TestCase):
    def test_one_install_and_auto_marks_restored(self) -> None:
        order: list[str] = []
        install = mock.Mock(side_effect=lambda packages: order.append("install") or True)
        mark_auto = mock.Mock(side_effect=lambda names: order.append("mark"))
        auto = mock.Mock(side_effect=lambda names: order.append("auto") or {"xfdesktop4-data", "not-in-the-set"})
        updated = own_apps.update_installed_own_apps(install=install, find=lambda: ["xfdesktop4", "xfdesktop4-data"],
                                                     is_root=lambda: True, auto=auto, mark_auto=mark_auto)
        self.assertEqual(["xfdesktop4", "xfdesktop4-data"], updated)
        install.assert_called_once_with(["xfdesktop4", "xfdesktop4-data"])
        auto.assert_called_once_with(["xfdesktop4", "xfdesktop4-data"])
        mark_auto.assert_called_once_with(["xfdesktop4-data"])
        self.assertEqual(["auto", "install", "mark"], order)

    def test_no_auto_package_no_mark(self) -> None:
        mark_auto = mock.Mock()
        own_apps.update_installed_own_apps(install=lambda packages: True, find=lambda: ["caramos-business"],
                                           is_root=lambda: True, auto=lambda names: set(), mark_auto=mark_auto)
        mark_auto.assert_not_called()

    def test_a_failed_install_still_restores_the_marks(self) -> None:
        mark_auto = mock.Mock()
        self.assertEqual([], own_apps.update_installed_own_apps(
            install=lambda packages: False, find=lambda: ["fcitx5", "libfcitx5core7"], is_root=lambda: True,
            auto=lambda names: {"libfcitx5core7"}, mark_auto=mark_auto))
        mark_auto.assert_called_once_with(["libfcitx5core7"])

    def test_nothing_to_do_asks_nothing(self) -> None:
        install, auto, mark_auto = mock.Mock(), mock.Mock(), mock.Mock()
        self.assertEqual([], own_apps.update_installed_own_apps(install=install, find=list, is_root=lambda: True,
                                                                auto=auto, mark_auto=mark_auto))
        for call in (install, auto, mark_auto):
            call.assert_not_called()

    def test_failure_never_raises(self) -> None:
        def broken() -> list[str]:
            raise OSError("apt-helper is missing")

        with mock.patch.object(own_apps, "log_error") as log_error:
            self.assertEqual([], own_apps.update_installed_own_apps(install=mock.Mock(), find=broken,
                                                                    is_root=lambda: True, auto=mock.Mock(),
                                                                    mark_auto=mock.Mock()))
        log_error.assert_called_once()
        self.assertIn("apt-helper is missing", log_error.call_args.args[0])

    def test_a_failing_auto_query_installs_nothing(self) -> None:
        install = mock.Mock()

        def auto(names: list[str]) -> set[str]:
            raise OSError("apt-mark is missing")

        self.assertEqual([], own_apps.update_installed_own_apps(install=install, find=lambda: ["caramos-business"],
                                                                is_root=lambda: True, auto=auto,
                                                                mark_auto=mock.Mock()))
        install.assert_not_called()

    def test_a_failing_mark_still_reports_the_upgrade(self) -> None:
        def mark_auto(names: list[str]) -> None:
            raise OSError("apt-mark is missing")

        self.assertEqual(["fcitx5"], own_apps.update_installed_own_apps(
            install=lambda packages: True, find=lambda: ["fcitx5"], is_root=lambda: True,
            auto=lambda names: {"fcitx5"}, mark_auto=mark_auto))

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


if __name__ == "__main__":
    unittest.main()
