"""CaramOS's own apps on the PPA update with CaramOS (caramos_ota/own_apps.py): only those installed, only to a newer
version, never one that is held or half-installed, and a failure never stops the check. Since 1.7.0 (design 4.1.3) the
list is every package the CaramOS PPA carries; these tests keep the apps of the old fixed list covered."""

from __future__ import annotations

import os
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import cli, own_apps, rollout
from host_files import keep_host_files_out
from test_ppa_packages import Machine

setUpModule = keep_host_files_out   # noqa: N816 - the engine never reads the host's /etc/caramos-release

# The packages of the old fixed list (OWN_APPS up to 1.6.x), as the PPA's lists name them.
FORMER_OWN_APPS = ("caramos-business", "caramos-ky-so", "xfce4-caramos-plugin", "xfdesktop4", "xfdesktop4-data")
PPA_NAMES = {*FORMER_OWN_APPS, "caramos-ota", "caramos-app-center"}


def finder(status: dict[str, tuple[str, str]], candidates: dict[str, str], holds: set[str] | None = None,
           held_calls: list[int] | None = None):
    def held() -> set[str]:
        if held_calls is not None:
            held_calls.append(1)
        return holds or set()

    def newer(left: str, right: str) -> bool:
        return tuple(int(part) for part in left.split(".")) > tuple(int(part) for part in right.split("."))

    return lambda: [upgrade.name for upgrade in own_apps.upgradable_own_apps(
        status=lambda name: status.get(name, ("", "")), candidate=candidates.get, newer=newer, held=held,
        names=lambda: PPA_NAMES, allowed=candidates.get)]


class OwnAppsTests(unittest.TestCase):
    def test_the_fixed_list_is_gone(self) -> None:
        self.assertFalse(hasattr(own_apps, "OWN_APPS"), "design 4.1.3: every package of the PPA, no fixed list")

    def test_every_former_own_app_is_still_upgraded(self) -> None:
        find = finder({name: ("ii", "1.0.0") for name in FORMER_OWN_APPS},
                      {name: "1.1.0" for name in [*FORMER_OWN_APPS, "caramos-ota", "caramos-app-center"]})
        self.assertEqual(sorted(FORMER_OWN_APPS), find())

    def test_only_installed_apps_with_a_newer_version(self) -> None:
        find = finder({"caramos-business": ("ii", "0.3.1"), "caramos-ky-so": ("ii", "0.1.0")},
                      {"caramos-business": "0.4.0", "caramos-ky-so": "0.1.0", "xfce4-caramos-plugin": "1.1.0"})
        self.assertEqual(["caramos-business"], find())

    def test_nothing_is_installed_that_was_not(self) -> None:
        self.assertEqual([], finder({}, {name: "9.9.9" for name in PPA_NAMES})())

    def test_an_older_or_missing_candidate_does_nothing(self) -> None:
        find = finder({"caramos-business": ("ii", "0.4.0"), "caramos-ky-so": ("ii", "0.1.0")},
                      {"caramos-business": "0.3.1", "caramos-ky-so": None})
        self.assertEqual([], find())

    def test_held_and_half_installed_apps_stay(self) -> None:
        calls: list[int] = []
        find = finder({"caramos-business": ("hi", "0.3.1"), "caramos-ky-so": ("iHR", "0.1.0"),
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
            return [upgrade.name for upgrade in own_apps.upgradable_own_apps(
                status=lambda name: status.get(name, ("", "")), candidate=candidates.get,
                newer=lambda left, right: left != right and left.startswith(right + "+caramos"), held=set,
                names=lambda: PPA_NAMES, allowed=candidates.get)]

        self.assertEqual(["xfdesktop4", "xfdesktop4-data"], find(installed, rebuild),
                         "both together: xfdesktop4 depends on xfdesktop4-data of the same version")
        self.assertEqual([], find({}, rebuild), "Cinnamon has no xfdesktop4: nothing is installed")
        self.assertEqual([], find(installed, {"xfdesktop4": "4.18.1-1build3", "xfdesktop4-data": "4.18.1-1build3"}),
                         "nothing until the PPA has the rebuild")

    def test_xfdesktop_goes_to_apt_in_one_command(self) -> None:
        machine = Machine({"xfdesktop4": "4.19", "xfdesktop4-data": "4.19"})
        machine.update()
        self.assertEqual([("install", "xfdesktop4=4.19", "xfdesktop4-data=4.19")], machine.ran("install"))

    def test_update_installs_what_it_found(self) -> None:
        machine = Machine({"caramos-business": "0.4.3"})
        self.assertEqual(["caramos-business"], machine.update())
        self.assertEqual([("install", "caramos-business=0.4.3")], machine.ran("install"))

    def test_a_failure_never_stops_the_check(self) -> None:
        self.assertEqual([], Machine({"caramos-business": "0.4.3"}, install=lambda names: False).update())

        def broken(allowed: object) -> list[own_apps.Upgrade]:
            raise OSError("apt-cache is missing")

        self.assertEqual([], Machine({}).update(find=broken))

    def test_not_root_does_nothing(self) -> None:
        machine, find = Machine({"caramos-business": "0.4.3"}), mock.Mock()
        self.assertEqual([], machine.update(is_root=lambda: False, find=find))
        find.assert_not_called()
        machine.decide.assert_not_called()
        self.assertEqual([], machine.calls)

    def test_the_self_update_leaves_them_to_the_new_engine(self) -> None:
        order: list[str] = []
        with mock.patch.object(rollout, "URL", ""), \
                mock.patch.object(cli, "installed_version", side_effect=["1.5.3.1-0caramos1", "1.5.4-0caramos1"]), \
                mock.patch.object(cli, "candidate_version", return_value="1.5.4-0caramos1"), \
                mock.patch.object(cli, "finish_interrupted_dpkg"), \
                mock.patch.object(cli, "repairable_packages", return_value=[]), \
                mock.patch.object(cli, "install_packages", side_effect=lambda packages: order.append("ota") or True), \
                mock.patch.object(cli, "update_installed_app_center", side_effect=lambda: order.append("app-center")), \
                mock.patch.object(cli, "update_installed_own_apps", side_effect=lambda **_options: order.append("own")), \
                mock.patch.object(cli.os, "execv", side_effect=lambda *args: order.append("re-exec")), \
                mock.patch("sys.stdout"):
            cli.self_update_ota_if_needed(skip_self_update=False, reexec_args=["caramos-ota", "--check"])
        self.assertEqual(["ota", "app-center", "re-exec"], order)

    def run_main(self, argv: list[str], own: Callable[..., None] | None = None) -> list[str]:
        order: list[str] = []
        with mock.patch.object(cli, "require_root"), mock.patch.object(cli, "init_log"), \
                mock.patch.object(cli, "acquire_lock"), mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli, "load_state", return_value={}), mock.patch.object(cli, "save_state"), \
                mock.patch.object(cli, "detect_caramos", return_value=SimpleNamespace(version="1.5.4")), \
                mock.patch.object(cli, "banner"), mock.patch.object(cli.stats, "run_from_check"), \
                mock.patch.object(cli, "verify_repo"), mock.patch.object(cli, "apt_update"), \
                mock.patch.object(cli, "self_update_ota_if_needed",
                                  side_effect=lambda **kwargs: order.append("self-update")), \
                mock.patch.object(cli, "update_installed_own_apps", side_effect=own or (lambda **_options: order.append("own"))), \
                mock.patch.object(cli.zalo_update, "resume_in_background"), \
                mock.patch.object(cli, "detect_updates", return_value=(None, [])), mock.patch("builtins.print"):
            cli.main(argv)
        return order

    def test_the_check_runs_it_after_the_self_update(self) -> None:
        self.assertEqual(["self-update", "own"], self.run_main(["--check"]))

    def test_the_engine_a_self_update_restarted_runs_it(self) -> None:
        # What 1.5.3.1 runs after installing 1.5.4: the first check that brings 1.5.4 updates the apps too.
        self.assertEqual(["self-update", "own"], self.run_main(["--check", "--skip-self-update"]))

    def test_the_check_marks_the_desktops_packages(self) -> None:
        with mock.patch.object(cli.auto_update, "keep_desktop_packages") as keep:
            self.run_main(["--check"])
        keep.assert_called_once_with()

    def test_who_started_the_run(self) -> None:
        """Only a run that nobody started waits for a better moment (auto_update.conditions): the timer's check and the
        automatic update. The Update Center checks through pkexec and updates with --upgrade --yes, a terminal has
        sudo; the restart after a self-update keeps the environment."""

        for argv, environment, by_hand in (
                (["--check"], {}, False), (["--check", "--skip-self-update"], {}, False),
                (["--check"], {"PKEXEC_UID": "1000"}, True), (["--check", "--skip-self-update"], {"PKEXEC_UID": "1000"}, True),
                (["--check"], {"SUDO_UID": "1000"}, True), (["--upgrade", "--yes"], {}, True), ([], {}, True),
                (["--upgrade", "--yes", "--unattended"], {}, False),
                (["--upgrade", "--yes", "--unattended"], {"SUDO_UID": "1000"}, False)):
            with self.subTest(argv=argv, environment=environment), mock.patch.dict(os.environ, environment):
                self.enterContext(mock.patch.object(cli, "in_terminal", return_value=False))
                for name in {"PKEXEC_UID", "SUDO_UID"} - set(environment):
                    os.environ.pop(name, None)
                seen: list[dict[str, object]] = []
                self.run_main(argv, own=lambda **options: seen.append(options))
                self.assertEqual([by_hand], [options["by_hand"] for options in seen])

    def test_the_agent_of_a_company_and_a_root_shell_ask_too(self) -> None:
        """The administrator of a company clicked Update: caramos-business's agent has neither variable (M5 of the review
        of #475). The daily check runs in its own service, without a terminal."""

        agent = "0::/system.slice/caramos-business-agent.service\n"
        timer = "0::/system.slice/caramos-ota-check.service\n"
        for group, terminal, by_hand in ((agent, False, True), (timer, False, False), (None, False, False),
                                         ("0::/user.slice/user-0.slice/session-1.scope\n", True, True)):
            with self.subTest(group=group, terminal=terminal), mock.patch.dict(os.environ), \
                    tempfile.TemporaryDirectory() as folder, \
                    mock.patch.object(cli, "OWN_CGROUP", Path(folder, "cgroup")), \
                    mock.patch.object(cli.sys, "stdin", mock.Mock(isatty=lambda terminal=terminal: terminal)):
                for name in ("PKEXEC_UID", "SUDO_UID"):
                    os.environ.pop(name, None)
                if group is not None:
                    cli.OWN_CGROUP.write_text(group, encoding="utf-8")
                self.assertEqual(by_hand, cli.started_by_hand(cli.build_parser().parse_args(["--check"])))

    def test_the_update_runs_it_too(self) -> None:
        self.assertEqual(["self-update", "own"], self.run_main(["--upgrade", "--yes", "--skip-self-update"]))

if __name__ == "__main__":
    unittest.main()
