"""CaramOS's own apps on the PPA update with CaramOS (caramos_ota/own_apps.py): only those installed, only to a newer
version, never one that is held or half-installed, and a failure never stops the check."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from caramos_ota import cli, own_apps


def finder(status: dict[str, tuple[str, str]], candidates: dict[str, str], holds: set[str] | None = None,
           held_calls: list[int] | None = None):
    def held() -> set[str]:
        if held_calls is not None:
            held_calls.append(1)
        return holds or set()

    def newer(left: str, right: str) -> bool:
        return tuple(int(part) for part in left.split(".")) > tuple(int(part) for part in right.split("."))

    return lambda: own_apps.upgradable_own_apps(status=lambda name: status.get(name, ("", "")),
                                                candidate=lambda name: candidates.get(name, ""),
                                                newer=newer, held=held)


class OwnAppsTests(unittest.TestCase):
    def test_the_list(self) -> None:
        self.assertEqual(("caramos-business", "caramos-ky-so", "xfce4-caramos-plugin", "xfdesktop4", "xfdesktop4-data"),
                         own_apps.OWN_APPS)
        self.assertNotIn("caramos-ota", own_apps.OWN_APPS, "the self-update installs it")
        self.assertNotIn("caramos-app-center", own_apps.OWN_APPS, "it comes from its GitHub Release")

    def test_only_installed_apps_with_a_newer_version(self) -> None:
        find = finder({"caramos-business": ("ii", "0.3.1"), "caramos-ky-so": ("ii", "0.1.0")},
                      {"caramos-business": "0.4.0", "caramos-ky-so": "0.1.0", "xfce4-caramos-plugin": "1.1.0"})
        self.assertEqual(["caramos-business"], find())

    def test_nothing_is_installed_that_was_not(self) -> None:
        self.assertEqual([], finder({}, {name: "9.9.9" for name in own_apps.OWN_APPS})())

    def test_an_older_or_missing_candidate_does_nothing(self) -> None:
        find = finder({"caramos-business": ("ii", "0.4.0"), "caramos-ky-so": ("ii", "0.1.0")},
                      {"caramos-business": "0.3.1", "caramos-ky-so": "(none)"})
        self.assertEqual([], find())

    def test_held_and_half_installed_apps_stay(self) -> None:
        calls: list[int] = []
        find = finder({"caramos-business": ("hi", "0.3.1"), "caramos-ky-so": ("iU", "0.1.0"),
                       "xfce4-caramos-plugin": ("ii", "1.0.0")},
                      {"caramos-business": "0.4.0", "caramos-ky-so": "0.2.0", "xfce4-caramos-plugin": "1.1.0"},
                      holds={"xfce4-caramos-plugin"}, held_calls=calls)
        self.assertEqual([], find())
        self.assertEqual([1], calls, "apt-mark is asked once, and only when something could be updated")

    def test_xfdesktop_follows_the_ppa_rebuild_on_xfce_only(self) -> None:
        # Xfce: Ubuntu's 4.18.1-1build3 installed, the PPA has the CaramOS rebuild of both packages.
        installed = {"xfdesktop4": ("ii", "4.18.1-1build3"), "xfdesktop4-data": ("ii", "4.18.1-1build3")}
        rebuild = {"xfdesktop4": "4.18.1-1build3+caramos1", "xfdesktop4-data": "4.18.1-1build3+caramos1"}

        def find(status: dict[str, tuple[str, str]], candidates: dict[str, str]) -> list[str]:
            return own_apps.upgradable_own_apps(
                status=lambda name: status.get(name, ("", "")), candidate=lambda name: candidates.get(name, ""),
                newer=lambda left, right: left != right and left.startswith(right + "+caramos"), held=set)

        self.assertEqual(["xfdesktop4", "xfdesktop4-data"], find(installed, rebuild),
                         "both together: xfdesktop4 depends on xfdesktop4-data of the same version")
        self.assertEqual([], find({}, rebuild), "Cinnamon has no xfdesktop4: nothing is installed")
        self.assertEqual([], find(installed, {"xfdesktop4": "4.18.1-1build3", "xfdesktop4-data": "4.18.1-1build3"}),
                         "nothing until the PPA has the rebuild")

    def test_xfdesktop_goes_to_apt_in_one_command(self) -> None:
        install = mock.Mock(return_value=True)
        own_apps.update_installed_own_apps(install=install, find=lambda: ["xfdesktop4", "xfdesktop4-data"],
                                           is_root=lambda: True)
        install.assert_called_once_with(["xfdesktop4", "xfdesktop4-data"])

    def test_update_installs_what_it_found(self) -> None:
        install = mock.Mock(return_value=True)
        updated = own_apps.update_installed_own_apps(install=install, find=lambda: ["caramos-business"],
                                                     is_root=lambda: True)
        self.assertEqual(["caramos-business"], updated)
        install.assert_called_once_with(["caramos-business"])

    def test_a_failure_never_stops_the_check(self) -> None:
        self.assertEqual([], own_apps.update_installed_own_apps(install=lambda packages: False,
                                                                find=lambda: ["caramos-business"],
                                                                is_root=lambda: True))

        def broken() -> list[str]:
            raise OSError("apt-cache is missing")

        self.assertEqual([], own_apps.update_installed_own_apps(install=mock.Mock(), find=broken,
                                                                is_root=lambda: True))

    def test_not_root_does_nothing(self) -> None:
        install, find = mock.Mock(), mock.Mock()
        self.assertEqual([], own_apps.update_installed_own_apps(install=install, find=find, is_root=lambda: False))
        find.assert_not_called()
        install.assert_not_called()

    def test_the_self_update_leaves_them_to_the_new_engine(self) -> None:
        order: list[str] = []
        with mock.patch.object(cli, "installed_version", side_effect=["1.5.3.1-0caramos1", "1.5.4-0caramos1"]), \
                mock.patch.object(cli, "finish_interrupted_dpkg"), \
                mock.patch.object(cli, "repairable_packages", return_value=[]), \
                mock.patch.object(cli, "install_packages", side_effect=lambda packages: order.append("ota") or True), \
                mock.patch.object(cli, "update_installed_app_center", side_effect=lambda: order.append("app-center")), \
                mock.patch.object(cli, "update_installed_own_apps", side_effect=lambda: order.append("own")), \
                mock.patch.object(cli.os, "execv", side_effect=lambda *args: order.append("re-exec")), \
                mock.patch("sys.stdout"):
            cli.self_update_ota_if_needed(skip_self_update=False, reexec_args=["caramos-ota", "--check"])
        self.assertEqual(["ota", "app-center", "re-exec"], order)

    def run_main(self, argv: list[str]) -> list[str]:
        order: list[str] = []
        with mock.patch.object(cli, "require_root"), mock.patch.object(cli, "init_log"), \
                mock.patch.object(cli, "acquire_lock"), mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli, "load_state", return_value={}), mock.patch.object(cli, "save_state"), \
                mock.patch.object(cli, "detect_caramos", return_value=SimpleNamespace(version="1.5.4")), \
                mock.patch.object(cli, "banner"), mock.patch.object(cli.stats, "run_from_check"), \
                mock.patch.object(cli, "verify_repo"), mock.patch.object(cli, "apt_update"), \
                mock.patch.object(cli, "self_update_ota_if_needed",
                                  side_effect=lambda **kwargs: order.append("self-update")), \
                mock.patch.object(cli, "update_installed_own_apps", side_effect=lambda: order.append("own")), \
                mock.patch.object(cli.zalo_update, "resume_in_background"), \
                mock.patch.object(cli, "detect_updates", return_value=(None, [])), mock.patch("builtins.print"):
            cli.main(argv)
        return order

    def test_the_check_runs_it_after_the_self_update(self) -> None:
        self.assertEqual(["self-update", "own"], self.run_main(["--check"]))

    def test_the_engine_a_self_update_restarted_runs_it(self) -> None:
        # What 1.5.3.1 runs after installing 1.5.4: the first check that brings 1.5.4 updates the apps too.
        self.assertEqual(["self-update", "own"], self.run_main(["--check", "--skip-self-update"]))

    def test_the_update_runs_it_too(self) -> None:
        self.assertEqual(["self-update", "own"], self.run_main(["--upgrade", "--yes", "--skip-self-update"]))

if __name__ == "__main__":
    unittest.main()
