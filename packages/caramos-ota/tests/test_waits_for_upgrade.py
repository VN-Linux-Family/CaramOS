"""While caramos-upgrade is taking the computer to CaramOS 2 nothing else changes its packages: each change after the
trial run would call the upgrade off. When it was given up, everything goes on."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import auto_update, cli, release, stats, system_update
from caramos_ota.constants import EXIT_ERROR, EXIT_OK
from caramos_ota_notifier import app, ui
from computer_1x import caramos_ota_of_1x

JOURNAL, PROGRAM = "var/lib/caramos/upgrading", "usr/bin/caramos-upgrade"


def setUpModule() -> None:  # noqa: N802 - unittest's name
    """What the caramos-ota of CaramOS 1.x does: the one of 2.x has no upgrade to look at."""
    unittest.enterModuleContext(caramos_ota_of_1x())


class WentOn(Exception):
    pass


class WaitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        real = release.waits_for_the_upgrade
        for module in (cli, system_update, app):
            self.enterContext(mock.patch.object(module, "waits_for_the_upgrade", lambda: real(self.root)))
            self.enterContext(mock.patch.object(module, "moved_by_mint", return_value=False))
        self.enterContext(mock.patch.object(system_update, "between_two_bases", return_value=False))

    def arm(self) -> None:
        for path in (JOURNAL, PROGRAM):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).touch()
        (self.root / JOURNAL).chmod(0)    # nobody but root may read it

    def run_cli(self, *argv: str) -> tuple[int | str, str, int]:
        said = io.StringIO()
        with contextlib.ExitStack() as stack:
            for name in ("require_root", "init_log", "acquire_lock", "log_info", "log_warn"):
                stack.enter_context(mock.patch.object(cli, name))
            stack.enter_context(mock.patch.object(cli, "load_state", return_value={}))
            stack.enter_context(mock.patch.object(cli, "detect_caramos", return_value=SimpleNamespace(version="1.7.0.3")))
            for name in ("repair_unfinished", "verify_repo", "self_update_ota_if_needed", "update_own_apps"):
                stack.enter_context(mock.patch.object(cli, name, side_effect=WentOn))
            for name in ("run", "boot_run"):
                stack.enter_context(mock.patch.object(auto_update, name, side_effect=WentOn))
            count = stack.enter_context(mock.patch.object(stats, "run_from_check"))
            stack.enter_context(contextlib.redirect_stdout(said))
            try:
                return cli.main(list(argv)), said.getvalue(), count.call_count
            except WentOn:
                return "went on", said.getvalue(), count.call_count

    def test_every_way_to_an_update(self) -> None:
        """The check also brings caramos-ota, the packages of the PPA and App Center: with it they all wait."""

        for argv, code, words in ((["--check"], EXIT_OK, True), (["--upgrade", "--yes"], EXIT_ERROR, True),
                                  ([], EXIT_ERROR, True), (["--upgrade", "--yes", "--unattended", "--offline"], EXIT_ERROR, True),
                                  (["--auto-upgrade"], EXIT_OK, False), (["--boot-update"], EXIT_OK, False)):
            with self.subTest(argv):
                self.assertEqual("went on", self.run_cli(*argv)[0])
                self.arm()
                ended, said, counted = self.run_cli(*argv)
                self.assertEqual(code, ended)
                self.assertEqual(words, ui.upgrading_texts()[1] in said)
                self.assertEqual(int(argv == ["--check"]), counted, "it stays in the daily count")
                (self.root / JOURNAL).unlink()    # caramos-upgrade --disarm
                self.assertEqual("went on", self.run_cli(*argv)[0])

    def test_the_update_of_the_next_start_is_kept(self) -> None:
        self.arm()
        with mock.patch.object(auto_update, "clear_boot_flag") as clear:
            self.run_cli("--boot-update")
        clear.assert_not_called()

    def test_a_journal_that_was_left_behind_stops_nothing(self) -> None:
        """caramos-upgrade takes its journal away when it is removed. Should it not, updates must not stop for ever."""

        self.arm()
        (self.root / PROGRAM).unlink()
        self.assertEqual("went on", self.run_cli("--check")[0])

    def test_the_caramos_ota_of_2_x_does_its_part(self) -> None:
        """caramos-upgrade runs its check before the journal ends."""

        self.arm()
        with mock.patch.object(release, "TOOL_VERSION", "2.0.0-0caramos1"):
            self.assertEqual("went on", self.run_cli("--check")[0])

    def test_system_updates(self) -> None:
        with mock.patch.object(system_update, "is_enabled", return_value=True), \
                mock.patch.object(system_update, "on_ac_power", return_value=True), \
                mock.patch.object(system_update, "metered", return_value=False):
            self.assertIsNone(system_update.skip_reason())
            self.arm()
            self.assertIn("next CaramOS", system_update.skip_reason())

    def test_a_system_update_that_had_begun_stops_before_it_installs(self) -> None:
        def prepare() -> None:
            self.arm()    # a click while apt-get update runs

        with mock.patch.object(system_update, "load_state", return_value={}), \
                mock.patch.object(system_update, "save_state"), mock.patch.object(system_update, "_sweep"), \
                mock.patch.object(system_update, "prepare", side_effect=prepare), \
                mock.patch.object(system_update, "log_info"), \
                mock.patch.object(system_update, "read_cache", side_effect=WentOn) as cache:
            self.assertEqual(EXIT_OK, system_update._update())   # noqa: SLF001
        cache.assert_not_called()

    def test_the_window(self) -> None:
        for argv, opens in (([], True), (["--autostart"], False)):
            with self.subTest(argv), mock.patch.object(app, "has_display", return_value=True), \
                    mock.patch.object(app, "import_gtk", return_value=(mock.Mock(), object(), mock.Mock())), \
                    mock.patch.object(app, "one_window", **{"raise_open_window.return_value": False}), \
                    mock.patch.object(app, "resolve_available_update_now", side_effect=WentOn), \
                    mock.patch.object(app, "UpdateWindowController") as controller:
                self.arm()
                self.assertEqual(0, app.main(argv))
                self.assertEqual(opens, controller.called)
                if opens:
                    self.assertTrue(controller.call_args.kwargs["upgrading"])


if __name__ == "__main__":
    unittest.main()
