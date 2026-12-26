"""A computer that Linux Mint's own tool (mintupgrade) has moved to Mint 27, or begun to: this caramos-ota is made for the
Ubuntu base before (noble) and leaves it alone, counts it with the word up-byhand, and says so."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import auto_update, cli, release, stats, system_update, upgrade_look, upgrade_offer
from caramos_ota.constants import EXIT_ERROR, EXIT_OK
from caramos_ota_notifier import app, ui
from caramos_ota_update import cli as runner_cli
from caramos_ota_update.identity import write_identity

NOBLE = 'NAME="Linux Mint"\nVERSION_ID="22.3"\nUBUNTU_CODENAME=noble\n'
RESOLUTE = 'NAME="Linux Mint"\nVERSION_ID="27"\nUBUNTU_CODENAME=resolute\n'
OURS = 'NAME="CaramOS"\nUBUNTU_CODENAME=noble\n'
OS_RELEASE = "usr/lib/os-release"
ORIGINAL = "usr/lib/os-release.distrib"
STARTED = "var/lib/linuxmint/mintupgrade-adrien.started"


def setUpModule() -> None:  # noqa: N802 - unittest's name
    """The caramos-ota of these computers is one of 1.x, also when the number of this one is of 2.x."""

    for name, value in (("TOOL_VERSION", "1.7.0.2-0caramos1"), ("OWN_SOURCE", Path("/nonexistent"))):
        unittest.enterModuleContext(mock.patch.object(release, name, value))


class Rooted(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def computer(self, **files: str) -> Path:
        root = Path(tempfile.mkdtemp(dir=self.root))
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, encoding="utf-8")
        return root


class DetectionTests(Rooted):
    def test_which_computers(self) -> None:
        for what, files, moved in (
            ("CaramOS 1.x", {OS_RELEASE: OURS}, False),
            ("CaramOS from packages", {OS_RELEASE: OURS, ORIGINAL: NOBLE}, False),
            ("from packages, moved: only the original says so", {OS_RELEASE: OURS, ORIGINAL: RESOLUTE}, True),
            ("1.x, moved: Mint's new file lies at the path itself", {OS_RELEASE: RESOLUTE}, True),
            ("begun: the package sources say Mint 27", {OS_RELEASE: OURS, STARTED: ""}, True),
            # Linux Mint 21.3 went to 22 this way, before somebody made CaramOS of it.
            ("an earlier upgrade of Mint", {OS_RELEASE: OURS, STARTED.replace("adrien", "wilma"): ""}, False),
            ("no file at all", {}, False),
        ):
            with self.subTest(what):
                self.assertIs(moved, release.moved_by_mint(self.computer(**files)))

    def test_the_caramos_ota_of_2_0_is_at_home_on_mint_27(self) -> None:
        """Also where Mint's tool brought the computer there: from then on it updates, and gets its right name."""

        files = {OS_RELEASE: OURS, ORIGINAL: RESOLUTE, STARTED: "", "etc/apt/sources.list": "deb http://x resolute main\n"}
        built = self.computer(noble="Types: deb\nSuites: noble\n", resolute="Types: deb\nSuites: resolute\n")
        for what, version, source, moved in (
            ("released for 1.x", "1.7.0.2-0caramos1", built / "noble", True),
            ("released for 2.0", "2.0.0-0caramos1", built / "resolute", False),
            ("run from the source tree", "2.0.0-0caramos1", built / "none", False),
            ("a trial build for resolute, before the number is raised", "1.7.0.2-0caramos1", built / "resolute", False),
        ):
            with self.subTest(what), mock.patch.object(release, "TOOL_VERSION", version), \
                    mock.patch.object(release, "OWN_SOURCE", source):
                root = self.computer(**files)
                self.assertIs(moved, release.moved_by_mint(root))
                self.assertFalse(release.upgrade_unfinished(root))
                self.assertFalse(release.between_two_bases(root))
                self.assertIs(moved, not write_identity("2.0.0", root=root, edition="Cinnamon"))
                self.assertIs(moved, not (root / "etc/caramos-release").exists())

    def test_caramos_own_upgrade_is_not_mints(self) -> None:
        journal, program = "var/lib/caramos/upgrading", "usr/bin/caramos-upgrade"
        for what, files, under_way in (("no journal", {program: ""}, False), ("a left-over", {journal: "{}"}, False),
                                       ("under way", {journal: "{}", program: ""}, True)):
            with self.subTest(what):
                root = self.computer(**{OS_RELEASE: OURS, ORIGINAL: RESOLUTE}, **files)
                self.assertEqual((under_way, not under_way), (release.upgrading(root), release.moved_by_mint(root)))

    def test_the_caramos_ota_of_2_x_is_at_home_on_27(self) -> None:
        with mock.patch.object(release, "TOOL_VERSION", "2.0.0-0caramos1"):
            self.assertFalse(release.moved_by_mint(self.computer(**{OS_RELEASE: RESOLUTE, STARTED: ""})))

    def test_this_caramos_ota_accepts_a_caramos_of_both_series(self) -> None:
        for codename, accepted in (("noble", True), ("resolute", True), ("plucky", False)):
            root = self.computer(**{"etc/caramos-release": f"NAME=CaramOS\nVERSION=2.0.0\nCODENAME={codename}\n"
                                                           f"UBUNTU_CODENAME={codename}\nCHANNEL=stable\n"})
            with self.subTest(codename), mock.patch.object(release, "RELEASE_FILE", root / "etc/caramos-release"), \
                    mock.patch.object(release, "log_error"), mock.patch.object(release, "log_info"), \
                    contextlib.redirect_stdout(io.StringIO()):
                if accepted:
                    self.assertEqual(codename, release.detect_caramos().codename)
                else:
                    self.assertRaises(SystemExit, release.detect_caramos)

    def test_between_the_two(self) -> None:
        """Mint's tool changes the package sources before it looks at the disk and downloads, and never puts them back:
        each package that apt installs then is one of Mint 27 on the system before it."""

        sources, ubuntu = "etc/apt/sources.list", "etc/apt/sources.list.d/ubuntu.sources"
        new, old = "deb http://archive.ubuntu.com/ubuntu resolute main\n", "deb http://archive.ubuntu.com/ubuntu noble main\n"
        both = {OS_RELEASE: OURS, STARTED: ""}
        for what, files, between in (
            ("CaramOS 1.x", {OS_RELEASE: OURS, sources: old}, False),
            ("given up", {**both, sources: new}, True),
            ("given up, .list", {**both, sources: "", "etc/apt/sources.list.d/official-package-repositories.list": new}, True),
            ("given up, .sources", {**both, ubuntu: "Types: deb\nSuites: resolute\n"}, True),
            ("the sources were put back", {**both, sources: old}, False),
            ("moved whole: its updates go on", {**both, OS_RELEASE: OURS, ORIGINAL: RESOLUTE, sources: new}, False),
            ("no sources at all", both, False),
        ):
            with self.subTest(what):
                self.assertIs(between, release.between_two_bases(self.computer(**files)))

    def test_whether_the_upgrade_only_began(self) -> None:
        for what, files, unfinished in (("CaramOS 1.x", {OS_RELEASE: OURS}, False),
                                        ("begun", {OS_RELEASE: OURS, ORIGINAL: NOBLE, STARTED: ""}, True),
                                        ("moved whole", {OS_RELEASE: OURS, ORIGINAL: RESOLUTE, STARTED: ""}, False)):
            with self.subTest(what):
                self.assertIs(unfinished, release.upgrade_unfinished(self.computer(**files)))

    def test_a_file_that_cannot_be_read_is_no_answer(self) -> None:
        root = self.computer()
        (root / OS_RELEASE).parent.mkdir(parents=True)
        (root / OS_RELEASE).write_bytes(b"\xff\xfe=\n")
        self.assertFalse(release.moved_by_mint(root))


class IdentityTests(Rooted):
    def test_the_name_of_the_system_stays_as_it_is(self) -> None:
        root = self.computer(**{OS_RELEASE: RESOLUTE, "etc/caramos-release": "old\n"})
        self.assertEqual([], write_identity("1.7.0.2", root=root, edition="Cinnamon"))
        self.assertEqual(RESOLUTE, (root / OS_RELEASE).read_text(encoding="utf-8"))
        self.assertEqual("old\n", (root / "etc/caramos-release").read_text(encoding="utf-8"))


class CountTests(Rooted):
    def test_the_count_says_up_byhand(self) -> None:
        """Whatever the last automatic try left, also when no newer version waits."""

        for files, wait in (({OS_RELEASE: OURS, ORIGINAL: RESOLUTE}, "up-byhand"), ({OS_RELEASE: OURS}, None)):
            root, sent = self.computer(**files, **{"etc/machine-id": "0" * 32}), []
            with mock.patch.object(stats, "log_info"):
                self.assertEqual(stats.SENT, stats.daily(
                    "1.7.0.1", "cinnamon", sender=lambda _url, data, _t: sent.append(json.loads(data)) or 204,
                    settings=root / "stats.conf", last=root / "stats.json", machine=root / "etc/machine-id",
                    live=lambda: False, root=root, update_state=root / "state.json",
                    rollout_file=root / "rollout.json", mac=lambda: "52:54:00:00:00:01"))
            self.assertEqual(wait, sent[0].get("wait"))
            self.assertEqual("resolute" if wait else "noble", sent[0]["series"])

    def test_it_is_counted_once(self) -> None:
        """In `wait`, and never as a hindrance besides: the site would count such a computer twice."""

        root = self.computer(**{OS_RELEASE: OURS, ORIGINAL: RESOLUTE})
        look = root / "upgrade-look.json"
        look.write_text(json.dumps({"day": stats.today(), "codes": ["disk"]}), encoding="utf-8")
        self.assertEqual({"series": "resolute"}, stats.about_the_upgrade(root, look=look))
        with mock.patch.object(upgrade_offer, "ask") as asked:
            upgrade_look.after_count(root=root, file=look)
        asked.assert_not_called()
        self.assertFalse(look.exists())


class CommandTests(unittest.TestCase):
    def run_cli(self, *argv: str, moved: bool = True) -> tuple[int | str, str, mock.Mock]:
        """How `caramos-ota ...` ended ("went on" when it went past the question), what it said, and the count."""

        class WentOn(Exception):
            pass

        said = io.StringIO()
        with contextlib.ExitStack() as stack:
            for name in ("require_root", "init_log", "acquire_lock", "log_info", "log_warn"):
                stack.enter_context(mock.patch.object(cli, name))
            stack.enter_context(mock.patch.object(cli, "moved_by_mint", return_value=moved))
            stack.enter_context(mock.patch.object(cli, "load_state", return_value={}))
            stack.enter_context(mock.patch.object(cli, "detect_caramos",
                                                  return_value=SimpleNamespace(version="1.7.0.1")))
            stack.enter_context(mock.patch.object(cli, "repair_unfinished", side_effect=WentOn))
            stack.enter_context(mock.patch.object(cli, "verify_repo", side_effect=WentOn))
            for name in ("run", "boot_run"):
                stack.enter_context(mock.patch.object(auto_update, name, side_effect=WentOn))
            count = stack.enter_context(mock.patch.object(stats, "run_from_check"))
            stack.enter_context(contextlib.redirect_stdout(said))
            try:
                return cli.main(list(argv)), said.getvalue(), count
            except WentOn:
                return "went on", said.getvalue(), count

    def test_no_check_and_no_update(self) -> None:
        for argv, code in ((["--check"], EXIT_OK), (["--upgrade", "--yes"], EXIT_ERROR), ([], EXIT_ERROR),
                           (["--dry-run"], EXIT_ERROR), (["--upgrade", "--yes", "--unattended", "--offline"], EXIT_ERROR)):
            with self.subTest(argv):
                ended, said, count = self.run_cli(*argv)
                self.assertEqual(code, ended)
                self.assertIn("Linux Mint 27", said)
                self.assertEqual(int(argv == ["--check"]), count.call_count)   # it stays in the daily count
                self.assertEqual("went on", self.run_cli(*argv, moved=False)[0])

    def test_an_upgrade_that_only_began_has_words_of_its_own(self) -> None:
        for unfinished in (True, False):
            with self.subTest(unfinished=unfinished), \
                    mock.patch.object(cli, "upgrade_unfinished", return_value=unfinished), \
                    mock.patch.object(ui, "upgrade_unfinished", return_value=unfinished):
                said = self.run_cli("--check")[1].strip()
                title, sentence = ui.moved_texts()
                self.assertEqual(sentence, said)
                # A way on in both: back to a snapshot, or a person who helps. No promise of what is not there yet.
                self.assertIn("Timeshift", said)
                self.assertIn("Feedback & Help", said)
                self.assertNotIn("CaramOS 2.0", said)
                self.assertEqual(unfinished, "Your own files are still there" not in said)
                self.assertEqual(unfinished, title != "This computer was upgraded to Linux Mint 27")

    def test_the_units_do_nothing_and_do_not_fail(self) -> None:
        for argv in (["--auto-upgrade"], ["--boot-update"]):
            with self.subTest(argv), tempfile.TemporaryDirectory() as folder, \
                    mock.patch.object(auto_update, "BOOT_FLAG", Path(folder, "boot-update-pending")) as flag:
                # Left from before Mint's tool: with it the unit of the start would run at every start, for nothing.
                flag.write_text("{}", encoding="utf-8")
                self.assertEqual(EXIT_OK, self.run_cli(*argv)[0])
                self.assertFalse(flag.exists())
                self.assertEqual("went on", self.run_cli(*argv, moved=False)[0])

    def test_the_runner_refuses(self) -> None:
        said = io.StringIO()
        with mock.patch.object(runner_cli, "moved_by_mint", return_value=True), \
                mock.patch.object(runner_cli, "init_log"), mock.patch.object(runner_cli, "acquire_lock"), \
                mock.patch.object(runner_cli, "log_error"), \
                mock.patch.object(runner_cli, "MigrationRunner") as runner, contextlib.redirect_stderr(said):
            self.assertEqual(EXIT_ERROR, runner_cli.main(["--target", "1.7.0.2"]))
        runner.assert_not_called()
        self.assertIn("Linux Mint 27", said.getvalue())


class CleanupTests(unittest.TestCase):
    def test_system_updates_go_on_without_autoremove(self) -> None:
        """Mint's tool took caramos-desktop-<edition> away: autoremove would take what only that package needed."""

        for moved in (True, False):
            with self.subTest(moved=moved), mock.patch.object(system_update, "moved_by_mint", return_value=moved), \
                    mock.patch.object(auto_update, "handover_begun", return_value=False), \
                    mock.patch.object(auto_update, "keep_handover_packages") as keep, \
                    mock.patch("caramos_ota.handover_download._remove_old_kernels") as kernels, \
                    mock.patch.object(system_update, "_step", return_value=(0, "")) as step, \
                    mock.patch.object(system_update.shutil, "which", return_value=None), \
                    mock.patch.object(system_update, "log_info"):
                system_update.cleanup({})
                self.assertEqual((not moved, moved), (step.called, kernels.called))
                keep.assert_not_called()


class SystemUpdateTests(unittest.TestCase):
    def test_nothing_of_mint_27_is_installed_by_itself(self) -> None:
        for between in (True, False):
            with self.subTest(between=between), \
                    mock.patch.object(system_update, "between_two_bases", return_value=between), \
                    mock.patch.object(system_update, "is_enabled", return_value=True), \
                    mock.patch.object(system_update, "on_ac_power", return_value=True), \
                    mock.patch.object(system_update, "metered", return_value=False):
                reason = system_update.skip_reason()
                self.assertIn("Mint 27", reason) if between else self.assertIsNone(reason)


class WindowTests(unittest.TestCase):
    def run_app(self, *argv: str) -> mock.Mock:
        with mock.patch.object(app, "has_display", return_value=True), \
                mock.patch.object(app.one_window, "raise_open_window", return_value=False), \
                mock.patch.object(app.one_window, "answer_for"), \
                mock.patch.object(app, "import_gtk", return_value=(mock.Mock(), object(), mock.Mock())), \
                mock.patch.object(app, "moved_by_mint", return_value=True), \
                mock.patch.object(app.reboot_notice, "at_login"), \
                mock.patch.object(app, "resolve_available_update_now") as resolve, \
                mock.patch.object(app, "UpdateWindowController") as controller:
            self.assertEqual(0, app.main(list(argv)))
        resolve.assert_not_called()
        return controller

    def test_the_window_says_so_and_offers_nothing(self) -> None:
        self.assertTrue(self.run_app().call_args.kwargs["moved"])

    def test_nothing_opens_at_login(self) -> None:
        self.run_app("--autostart").assert_not_called()

    def test_its_page(self) -> None:
        for help_there in (True, False):
            with self.subTest(help_there=help_there), \
                    mock.patch.object(app, "build_update_window", return_value=(mock.Mock(), mock.Mock())), \
                    mock.patch.object(app.problem, "help_available", return_value=help_there), \
                    mock.patch.object(app, "build_moved_page") as page:
                controller = app.UpdateWindowController(mock.Mock(), mock.Mock(), None, None, moved=True)
            page.assert_called_once_with(controller.close, controller.help_after_mint if help_there else None)
            self.assertFalse(controller.checking)

    def test_its_button_asks_for_help_with_what_happened(self) -> None:
        with mock.patch.object(app, "build_update_window", return_value=(mock.Mock(), mock.Mock())), \
                mock.patch.object(app, "build_moved_page"), tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(app.problem, "failure_log_path", return_value=Path(folder, "log")), \
                mock.patch.object(app.problem.subprocess, "Popen") as started:
            app.UpdateWindowController(mock.Mock(), mock.Mock(), None, None, moved=True).help_after_mint()
            title, sentence = ui.moved_texts()
            command = started.call_args.args[0]
            self.assertEqual(title, command[command.index("--message") + 1])
            self.assertIn(sentence, Path(folder, "log").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
