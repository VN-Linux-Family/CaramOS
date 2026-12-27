"""A version of CaramOS without a migration, on a computer that runs on packages: the daily check itself
installs it. With automatic updates on, the users are told as after every automatic update; with them off, the packages
of caramos-desktop wait until somebody clicks Update. The real caramos_ota.cli, own_apps, state and result here; apt,
the gate and the files under /etc are made up."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import auto_update, cli, manifest, notices, stats
from caramos_ota import release as ota_release
from caramos_ota import state as ota_state
from caramos_ota.constants import EXIT_APT, EXIT_APT_BUSY, EXIT_OK, EXIT_PENDING
from caramos_ota.models import ReleaseInfo
from caramos_ota.rollout import Decision
from caramos_ota_notifier import auto_update as notifier
from caramos_ota_notifier import ui as notifier_ui
from caramos_ota_notifier.constants import CANCELLED, FAILED, PENDING
from caramos_ota_update import ledger, registry, seed
from computer_1x import on_noble as setUpModule  # noqa: F401
from test_ppa_packages import ENGINE, Machine, release

OLD, NEW = "1.7.0", "1.7.0.1"
SET = ("caramos-branding", "caramos-desktop-cinnamon", "caramos-settings-cinnamon", "caramos-settings-common")
DESKTOP = {name: ENGINE for name in SET}
SMALL = {"fcitx5": "5.1.8"}
LIST = release(SMALL, with_this_release=SET)
MIGRATION = "20270101100000_something"
DONE_LONG_AGO = "20260101100000_done_long_ago"


def specs(packages: dict[str, str]) -> tuple[str, ...]:
    return tuple(f"{name}={version}" for name, version in packages.items())


class WaitingSetTests(unittest.TestCase):
    """own_apps with desktop_waits."""

    def update(self, machine: Machine, state: str = "ii ", **options: object) -> list[str]:
        return machine.update(status=lambda _name: (state, OLD), desktop_waits=True, **options)

    def test_the_small_packages_go_in_without_the_set(self) -> None:
        machine = Machine({**DESKTOP, **SMALL}, packages=LIST)
        self.assertEqual(["fcitx5"], self.update(machine))
        self.assertEqual([("install", *specs(SMALL))], machine.ran("install"))
        self.assertIn("wait until somebody clicks Update", machine.lines("info")[0])

    def test_the_set_alone_installs_nothing_and_asks_only_the_gate(self) -> None:
        """The gate says what a click on Update would meet: the login does not offer an update that only waits."""

        stopped = Decision(False, auto_update.ROLLOUT, "the release is stopped (0%)")
        for decision, decide, turn in ((Decision(True), None, ""), (stopped, None, auto_update.ROLLOUT),
                                       (Decision(True), lambda _release: None, auto_update.ROLLOUT_UNREACHABLE)):
            with self.subTest(turn=turn):
                machine, held = Machine(DESKTOP, packages=LIST, decision=decision), {}
                options = {"decide": decide} if decide else {}
                self.assertEqual([], self.update(machine, held=held, **options))
                self.assertEqual([], machine.calls)
                self.assertEqual(turn, held["turn"])
                if decide is None:
                    machine.decide.assert_called_once()
        machine = Machine({**DESKTOP, **SMALL}, packages=LIST)
        self.update(machine)
        machine.decide.assert_called_once()   # once for the set and the small packages

    def test_a_small_package_does_not_bring_the_set_along(self) -> None:
        machine = Machine({**DESKTOP, **SMALL}, packages=LIST,
                          simulate=lambda _names: ({"caramos-settings-common": ENGINE}, set()))
        self.assertEqual([], self.update(machine))
        self.assertEqual([], machine.ran("install", "install, may remove"))

    def test_a_set_that_dpkg_has_not_finished_is_repaired(self) -> None:
        for state in ("iU ", "iF "):
            with self.subTest(state=state):
                self.assertEqual(sorted(SET), sorted(self.update(Machine(DESKTOP, packages=LIST), state)))

    def test_what_was_tried_and_failed_is_named(self) -> None:
        for installs, expected in ((lambda _names: False, sorted(SET)), (lambda _names: True, [])):
            left_out: list[str] = []
            Machine({**DESKTOP, **SMALL}, packages=LIST, install=installs).update(left_out=left_out)
            self.assertEqual(expected, left_out, "only of the set")
        left_out = []
        Machine(DESKTOP, packages=LIST, decision=Decision(False, auto_update.ROLLOUT)).update(left_out=left_out)
        self.assertEqual([], left_out, "the gate's wait is no failure")

    def test_why_the_set_was_not_tried_is_said(self) -> None:
        stopped = Decision(False, auto_update.ROLLOUT, "the release is stopped (0%)")

        def find_fails(allowed: object) -> list[object]:
            raise OSError("apt cache")

        for machine, options, expected in (
                (Machine(DESKTOP, packages=LIST, decision=stopped), {}, {"reason": auto_update.ROLLOUT}),
                (Machine(DESKTOP, packages=LIST), {"decide": lambda _release: None},
                 {"reason": auto_update.ROLLOUT_UNREACHABLE}),
                (Machine(DESKTOP, packages=LIST), {"conditions": lambda: (auto_update.METERED, "")},
                 {"reason": auto_update.METERED}),
                (Machine(DESKTOP, packages=LIST), {"desktop_waits": True, "status": lambda _name: ("ii ", OLD)},
                 {"reason": "", "turn": ""})):
            with self.subTest(expected=expected):
                held: dict[str, object] = {}
                machine.update(held=held, **options)
                self.assertEqual({"names": sorted(SET), "detail": "", **expected}, held)
        held = {}
        Machine(DESKTOP, packages=LIST).update(held=held, find=find_fails)
        self.assertEqual({"names": [], "error": "apt cache"}, held, "before it is known, the set may be there")
        for upgrades in (SMALL, DESKTOP):
            with self.subTest(upgrades=upgrades):
                held = {}
                Machine(upgrades, packages=LIST, decision=stopped if upgrades is SMALL else Decision(True)).update(
                    held=held)
                self.assertEqual({}, held, "the set was not to come, or went in")


class OnPackagesTests(unittest.TestCase):
    """cli.on_packages, which the check now asks: a module of the runner that is broken in any way means "no"."""

    def test_a_broken_seed_is_no(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)
        for how in (SystemExit(3), RuntimeError("x"), lambda *_a, **_k: release.wait(60)):
            with self.subTest(how=how), mock.patch.object(seed, "runs_on_packages", side_effect=how), \
                    mock.patch.object(cli, "GATE_SECONDS", 0.2), mock.patch.object(cli, "log_warn"):
                started = time.monotonic()
                self.assertFalse(cli.on_packages())
                self.assertLess(time.monotonic() - started, 30)
        with mock.patch.object(seed, "runs_on_packages", return_value=True), mock.patch.object(cli, "log_warn"):
            self.assertFalse(cli.on_packages(), "while the one that hangs still runs, at once")
        release.set()
        for thread in threading.enumerate():
            if thread.name == cli.ON_PACKAGES_THREAD:
                thread.join(30)
        with mock.patch.object(seed, "runs_on_packages", return_value=True):
            self.assertTrue(cli.on_packages())


class PackagesOnlyTests(unittest.TestCase):
    """`caramos-ota --check` and `--upgrade` on a computer from the 1.7.0 ISO whose caramos-ota is the new one already."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.migration(DONE_LONG_AGO)
        # What caramos-settings-common's seed leaves on a computer from the ISO.
        (self.tmp / "migrations.json").write_text(json.dumps({
            "schema": 1, "applied_migrations": [{"id": DONE_LONG_AGO, "applied_at": "x"}],
            "seeded": {"at": "x", "by": "x", "version": OLD}}), encoding="utf-8")
        self.version = OLD
        self.packages = True
        self.works = True
        self.decision = Decision(True)
        self.waits: tuple[str, str] | None = None
        self.reboot: str | None = None
        self.offered = {**DESKTOP, **SMALL}
        self.installed: list[str] = []
        discover = lambda: registry.discover_migrations(self.tmp / "migrations")   # noqa: E731
        for target, name, options in (
                (ota_state, "STATE_DIR", {"new": self.tmp}), (ota_state, "STATE_FILE", {"new": self.tmp / "state.json"}),
                (ledger, "MIGRATION_LEDGER_FILE", {"new": self.tmp / "migrations.json"}),
                (auto_update, "SETTINGS_FILE", {"new": self.tmp / "auto-update.conf"}),
                (auto_update, "RESULT_FILE", {"new": self.tmp / "result.json"}),
                (auto_update, "reboot_marker", {"side_effect": lambda: self.reboot}),
                (auto_update, "apt_busy", {"return_value": False}),
                (auto_update, "live_session", {"return_value": False}),
                (auto_update, "overlay_root", {"return_value": False}),
                (manifest, "discover_migrations", {"side_effect": discover}),
                (manifest, "PRODUCT_VERSION", {"new": NEW}), (cli, "PRODUCT_VERSION", {"new": NEW}),
                (seed, "runs_on_packages", {"side_effect": lambda *_a, **_k: self.packages}),
                (notices, "release_version", {"side_effect": lambda _path: self.version}),
                *((module, "detect_caramos", {"side_effect": lambda: ReleaseInfo(
                    name="CaramOS", version=self.version, codename="noble", channel="stable")})
                  for module in (cli, ota_release)),
                (cli, "update_installed_own_apps", {"side_effect": self.own_apps}),
                (cli, "in_terminal", {"return_value": False}), (cli, "from_the_agent", {"return_value": False}),
                (cli, "repair_unfinished", {"return_value": (False, {})}),
                (cli, "run_migration_update", {}), (cli, "moved_by_mint", {"return_value": False}),
                *((cli, name, {}) for name in ("require_root", "init_log", "acquire_lock", "banner", "verify_repo",
                                               "apt_update", "note_missing_source", "self_update_ota_if_needed",
                                               "finish_outside_packages", "update_look_sets")),
                (cli.zalo_update, "resume_in_background", {}), (cli.stats, "run_from_check", {})):
            patcher = mock.patch.object(target, name, **options)
            patcher.start()
            self.addCleanup(patcher.stop)
        environment = mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "cinnamon"})
        environment.start()
        self.addCleanup(environment.stop)
        for name in ("PKEXEC_UID", "SUDO_UID"):
            os.environ.pop(name, None)

    def own_apps(self, **options: object) -> list[str]:
        """own_apps' own step over the made-up computer; caramos-branding's script writes the version."""

        def install(names: list[str]) -> bool:
            if not self.works and set(names) & set(SET):
                return False
            for name in names:
                self.installed.append(name)
                self.offered.pop(name)
            if "caramos-branding" in names:
                self.version = NEW
            return True

        machine = Machine(self.offered, packages=LIST, install=install, decision=self.decision)
        return machine.update(status=lambda _name: ("ii ", OLD), conditions=lambda: self.waits, **options)

    def switch(self, enabled: bool) -> None:
        auto_update.set_enabled(enabled, self.tmp / "auto-update.conf")

    def run_ota(self, *argv: str) -> int:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            try:
                code = cli.main(list(argv))
            except SystemExit as stopped:
                code = stopped.code
        self.output = output.getvalue()
        return code

    def migration(self, migration_id: str = MIGRATION) -> None:
        folder = self.tmp / "migrations" / migration_id
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text(json.dumps({"schema": 2, "codename": "noble", "unattended": "anytime"}),
                                              encoding="utf-8")
        (folder / "migration.py").write_text(f"DESCRIPTION = {migration_id!r}\n\n\ndef run(context):\n    pass\n",
                                             encoding="utf-8")

    def offer(self) -> str | None:
        update = ota_state.load_state()["available_update"]
        return update["release"] if update else None

    # The switch on --------------------------------------------------------------------------------

    def test_on_the_users_are_told_once(self) -> None:
        self.assertEqual(EXIT_OK, self.run_ota("--check"))
        result = auto_update.read_result()
        self.assertEqual((auto_update.DONE, OLD, NEW, False),
                         tuple(result[key] for key in ("outcome", "from_version", "to_version", "restart")))
        title, _body, _button = notifier.notification_texts(result)
        self.assertIn(NEW, title)
        self.assertEqual(notifier.DONE_NOTIFICATION, notifier.pending(result, notifier.read_state(ota_state.STATE_FILE),
                                                                     {}, at_login=False))
        last = ota_state.load_state()[auto_update.STATUS_KEY]
        self.assertEqual((auto_update.DONE, NEW, False), (last["outcome"], last["release"], last["failed"]))
        self.assertIsNone(self.offer(), "what went in is not offered again")
        self.run_ota("--check")
        self.assertEqual(result["id"], auto_update.read_result()["id"])

    def test_on_a_restart_is_told(self) -> None:
        with mock.patch.object(cli, "update_look_sets", side_effect=lambda **_k: setattr(self, "reboot", "linux")):
            self.run_ota("--check")
        self.assertTrue(auto_update.read_result()["restart"])

    def test_on_small_packages_alone_say_nothing(self) -> None:
        self.version, self.offered = NEW, dict(SMALL)
        self.run_ota("--check")
        self.assertEqual(["fcitx5"], self.installed)
        self.assertIsNone(auto_update.read_result())

    def test_on_a_rebuild_of_the_same_version_says_nothing(self) -> None:
        self.version = NEW
        self.run_ota("--check")
        self.assertEqual({*SET, "fcitx5"}, set(self.installed))
        self.assertIsNone(auto_update.read_result())

    def test_on_with_a_migration_left_the_automatic_update_tells(self) -> None:
        self.migration()
        self.run_ota("--check")
        self.assertEqual(NEW, self.version)
        self.assertEqual(NEW, self.offer())
        self.assertIsNone(auto_update.read_result(), "its own result comes when it has run")

    def test_on_a_wait_of_the_gate_or_the_moment_stays_as_it_was(self) -> None:
        for decision, waits in ((Decision(False, auto_update.ROLLOUT), None),
                                (Decision(True), (auto_update.METERED, "x"))):
            with self.subTest(waits=waits):
                self.decision, self.waits = decision, waits
                self.run_ota("--check")
                self.assertEqual([], self.installed)
                self.assertEqual(NEW, self.offer())
                self.assertIsNone(auto_update.read_result())

    # The switch off -------------------------------------------------------------------------------

    def test_off_the_set_waits_and_is_offered(self) -> None:
        self.switch(False)
        for window in (False, True):    # the timer's check, then one that opening the Update Center starts
            with self.subTest(window=window), mock.patch.dict(os.environ, {"PKEXEC_UID": "1000"} if window else {}):
                self.assertEqual(EXIT_OK, self.run_ota("--check"))
                self.assertEqual((["fcitx5"], OLD, NEW), (self.installed, self.version, self.offer()))
                self.assertIsNone(auto_update.read_result())
        update = ota_state.load_state()["available_update"]
        self.assertEqual(notifier.LOGIN_WINDOW, notifier.login_choice(update, ota_state.load_state()))
        self.assertIsNone(stats._last_try(OLD, ota_state.STATE_FILE), "the daily count says no reason, as before")

    def test_off_update_installs_it(self) -> None:
        self.switch(False)
        self.run_ota("--check")
        os.environ["PKEXEC_UID"] = "1000"
        self.assertEqual(EXIT_OK, self.run_ota("--upgrade", "--yes", "--knows-pending"))
        self.assertEqual((NEW, None), (self.version, self.offer()))
        self.assertIn(f"CaramOS is now on version {NEW}.", self.output)
        cli.run_migration_update.assert_not_called()
        self.assertIsNone(auto_update.read_result(), "the window itself says it")

    def test_off_a_newer_version_takes_the_place_of_the_one_that_waited(self) -> None:
        self.switch(False)
        self.run_ota("--check")
        newer = f"{NEW[:-1]}2"
        with mock.patch.object(manifest, "PRODUCT_VERSION", newer), mock.patch.object(cli, "PRODUCT_VERSION", newer):
            self.run_ota("--check")
        update = ota_state.load_state()["available_update"]
        self.assertEqual((OLD, newer), (update["from_version"], update["release"]))
        self.assertEqual(OLD, self.version)

    def test_off_what_an_update_accepted_does_not_wait_again(self) -> None:
        # The computer's version is this caramos-ota's already: the Update Center has nothing to offer.
        self.switch(False)
        self.version = NEW
        self.run_ota("--check")
        self.assertLessEqual(set(SET), set(self.installed))
        self.assertIsNone(auto_update.read_result())

    def test_off_an_administrators_own_check_installs(self) -> None:
        self.switch(False)
        for environment, patched in (({"SUDO_UID": "1000"}, None), ({}, "in_terminal"), ({}, "from_the_agent"),
                                     ({"PKEXEC_UID": "1000"}, "in_terminal")):
            with self.subTest(environment=environment, patched=patched), contextlib.ExitStack() as stack:
                self.version, self.offered = OLD, dict(DESKTOP)
                stack.enter_context(mock.patch.dict(os.environ, environment))
                if patched:
                    stack.enter_context(mock.patch.object(cli, patched, return_value=True))
                self.run_ota("--check")
                self.assertEqual(NEW, self.version)
                self.assertIsNone(auto_update.read_result())

    def test_off_a_set_cut_between_two_of_its_packages_does_not_wait(self) -> None:
        """All six are `ii`, but the repair at the start found them broken: a newer version may be its cure."""

        self.switch(False)
        with mock.patch.object(cli, "repair_unfinished", return_value=(True, {})):
            self.run_ota("--check")
        self.assertEqual(NEW, self.version)

    def login(self) -> str:
        state = ota_state.load_state()
        return notifier.login_choice(state["available_update"], state)

    def a_day_later(self) -> None:
        """The next daily check comes a day after the last record of a wait (notifier._turn_record_stands)."""

        state = ota_state.load_state()
        state[auto_update.STATUS_KEY]["at"] = "2026-01-01T09:00:00+07:00"
        ota_state.save_state(state)

    def test_off_an_update_at_a_stop_says_what_is_true_and_the_login_waits(self) -> None:
        """Automatic updates off, the release stopped (0 %) or its gate without an answer: a click on Update installs
        nothing; the page says so and that the Update Center tells when it comes. The login opens nothing for it
        while it waits, the window and each check record that anew, and once the gate says go it is offered."""

        self.switch(False)
        stopped = Decision(False, auto_update.ROLLOUT, "the release is stopped (0%)")
        for decision, reason in ((stopped, auto_update.ROLLOUT), (None, auto_update.ROLLOUT_UNREACHABLE)):
            with self.subTest(reason=reason):
                self.decision = decision
                self.assertEqual(EXIT_OK, self.run_ota("--check"))
                self.assertEqual(notifier.LOGIN_SILENT, self.login(), "the timer's check found the stop")
                self.a_day_later()   # the Update records the wait itself
                with mock.patch.dict(os.environ, {"PKEXEC_UID": "1000"}):
                    self.assertEqual(EXIT_PENDING, self.run_ota("--upgrade", "--yes", "--knows-pending"))
                self.assertEqual((OLD, [], NEW), (self.version, self.installed, self.offer()))
                state = ota_state.load_state()
                self.assertEqual((reason, ""), auto_update.pending_wait(state))
                self.assertTrue(auto_update.whole_update_waits(state), "nothing of the update went in")
                self.assertEqual(notifier.LOGIN_SILENT, self.login(), "not again at every login")
                self.assertNotIn("Part of this update is not installed yet", self.output)
                self.assertIn(notifier_ui.until_a_click_text(reason).split("\n")[0], self.output)
                # The page after Update: the title is not "part of it", the text no promise of "by itself".
                title, text = notifier_ui.result_texts(PENDING, None, can_ask_for_help=False, reason=reason,
                                                       until_a_click=True)
                self.assertEqual(notifier_ui.result_texts(CANCELLED, None, can_ask_for_help=False)[0], title)
                self.assertEqual(notifier_ui.until_a_click_text(reason), text)
                for words in ("Part of this update", "by itself", "automatically"):
                    self.assertNotIn(words, title + text)
                self.assertIn("nothing was installed", text)
                self.assertIn("click Update", text)
                # The next daily check, the release still stopped: still nothing at the login.
                self.a_day_later()
                self.run_ota("--check")
                self.assertEqual(notifier.LOGIN_SILENT, self.login())
        # The stop is lifted: the next daily check finds the gate open, and the login offers the update.
        self.decision = Decision(True)
        self.a_day_later()
        self.run_ota("--check")
        self.assertEqual((OLD, NEW), (self.version, self.offer()))
        self.assertEqual(notifier.LOGIN_WINDOW, self.login())
        with mock.patch.dict(os.environ, {"PKEXEC_UID": "1000"}):
            self.assertEqual(EXIT_OK, self.run_ota("--upgrade", "--yes", "--knows-pending"))
        self.assertEqual(NEW, self.version)

    def test_on_an_update_at_a_stop_keeps_its_words(self) -> None:
        """With automatic updates on the update does install by itself once the stop is lifted."""

        self.switch(True)
        self.decision = Decision(False, auto_update.ROLLOUT, "the release is stopped (0%)")
        self.assertEqual(EXIT_PENDING, self.run_ota("--upgrade", "--yes", "--knows-pending"))
        self.assertIn("Part of this update is not installed yet", self.output)
        self.assertIn(cli.why_it_waits(auto_update.ROLLOUT), self.output)
        title, _text = notifier_ui.result_texts(PENDING, None, can_ask_for_help=False, reason=auto_update.ROLLOUT)
        self.assertEqual(notifier_ui.result_texts(PENDING, None, can_ask_for_help=False)[0], title)

    def test_an_update_that_waits_does_the_rest_of_an_update(self) -> None:
        """Zalo's resume and last_check, which the update after the packages does, as the runner's wait did (m5)."""

        self.decision = Decision(False, auto_update.ROLLOUT, "the release is stopped (0%)")
        self.assertEqual(EXIT_PENDING, self.run_ota("--upgrade", "--yes", "--knows-pending"))
        cli.zalo_update.resume_in_background.assert_called_once_with()
        self.assertIn("last_check", ota_state.load_state())

    def test_off_a_wait_of_a_migration_is_not_nothing(self) -> None:
        """A transaction of the runner that waits has run steps: the words of a whole update do not fit it."""

        state = {"transactions": [{"status": "pending", "planned_migrations": [MIGRATION], "completed_migrations": [],
                                   "pending": [{"id": MIGRATION, "reason": auto_update.ROLLOUT}]}]}
        self.assertFalse(auto_update.whole_update_waits(state))
        self.assertFalse(auto_update.whole_update_waits({}))

    def test_off_a_computer_that_does_not_run_on_packages_is_as_before(self) -> None:
        """One of 1.x has none of them; one whose handover has begun ends it by itself."""

        self.switch(False)
        self.packages = False
        self.run_ota("--check")
        self.assertLessEqual(set(SET), set(self.installed))

    # An update that fails -------------------------------------------------------------------------

    def test_an_update_whose_packages_fail_is_no_success(self) -> None:
        self.works = False
        for unattended in ([], ["--unattended"]):
            with self.subTest(unattended=unattended):
                self.assertEqual(EXIT_APT, self.run_ota("--upgrade", "--yes", *unattended))
                self.assertEqual(OLD, self.version)
                cli.run_migration_update.assert_not_called()
        with mock.patch.object(auto_update, "apt_busy", return_value=True):
            self.assertEqual(EXIT_APT_BUSY, self.run_ota("--upgrade", "--yes"))

    def test_a_check_whose_packages_fail_goes_on(self) -> None:
        self.works = False
        self.assertEqual(EXIT_OK, self.run_ota("--check"))
        self.assertEqual(NEW, self.offer())
        self.assertIsNone(auto_update.read_result())

    def test_an_update_whose_set_waits_keeps_the_version(self) -> None:
        """The gate stops the release (0 %), or does not answer, or the moment is not right: nothing changed."""

        self.switch(True)
        stopped = Decision(False, auto_update.ROLLOUT, "the release is stopped (0%)")
        automatic, by_hand = ("--upgrade", "--yes", "--unattended"), ("--upgrade", "--yes", "--knows-pending")
        for decision, waits, reason, runs in ((stopped, None, auto_update.ROLLOUT, (automatic, by_hand)),
                                              (None, None, auto_update.ROLLOUT_UNREACHABLE, (automatic, by_hand)),
                                              # Somebody who clicks Update does not wait for the moment.
                                              (Decision(True), (auto_update.METERED, ""), auto_update.METERED,
                                               (automatic,))):
            for argv in runs:
                with self.subTest(reason=reason, argv=argv):
                    self.decision, self.waits = decision, waits
                    self.assertEqual(EXIT_PENDING, self.run_ota(*argv))
                    self.assertEqual((OLD, []), (self.version, self.installed))
                    cli.run_migration_update.assert_not_called()
                    self.assertNotIn("Update complete", self.output)
                    state = ota_state.load_state()
                    self.assertEqual((reason, ""), auto_update.pending_wait(state))
                    self.assertEqual(NEW, self.offer(), "offered again")
                    self.assertIsNone(auto_update.read_result(), "nobody is told")
        # The window's page says it waits, in words that exist, and not that it failed.
        title, text = notifier_ui.result_texts(PENDING, None, can_ask_for_help=False, reason=auto_update.ROLLOUT)
        self.assertNotEqual(notifier_ui.result_texts(FAILED, None, can_ask_for_help=False)[0], title)
        self.assertIn(cli.why_it_waits(auto_update.ROLLOUT).split(".")[0], text)
        self.decision, self.waits = Decision(True), None
        self.assertEqual(EXIT_OK, self.run_ota("--upgrade", "--yes", "--knows-pending"))
        self.assertEqual(NEW, self.version)

    def test_an_update_of_an_old_window_that_waits_ends_without_a_failure(self) -> None:
        self.decision = Decision(False, auto_update.ROLLOUT, "the release is stopped (0%)")
        self.assertEqual(EXIT_OK, self.run_ota("--upgrade", "--yes"))
        self.assertEqual(OLD, self.version)
        cli.run_migration_update.assert_not_called()

    def test_an_update_whose_step_breaks_before_the_install_fails(self) -> None:
        original = self.own_apps

        def breaks(**options: object) -> list[str]:
            def find(allowed: object) -> list[object]:
                raise OSError("apt cache")
            return original(find=find, **options)

        with mock.patch.object(cli, "update_installed_own_apps", side_effect=breaks):
            self.assertEqual(EXIT_APT, self.run_ota("--upgrade", "--yes"))
            self.assertEqual(OLD, self.version)
            cli.run_migration_update.assert_not_called()
            self.assertEqual(EXIT_OK, self.run_ota("--check"), "a check goes on")

    def test_a_release_file_that_reads_otherwise_is_no_update(self) -> None:
        """Two VERSION lines, or quotes: notices and detect_caramos read it differently. Nothing went in."""

        self.version, self.offered = NEW, {}
        with mock.patch.object(notices, "release_version", return_value=OLD):
            self.assertEqual(EXIT_OK, self.run_ota("--upgrade", "--yes", "--knows-pending"))
        self.assertNotIn("Update complete", self.output)
        self.assertIn("No CaramOS OTA updates are available.", self.output)

    def test_a_begun_handover_goes_on_after_packages_that_fail(self) -> None:
        self.works = self.packages = False
        self.assertEqual(EXIT_OK, self.run_ota("--upgrade", "--yes"))
        cli.run_migration_update.assert_called_once()


if __name__ == "__main__":
    unittest.main()
