"""caramos-ota asks the rollout gate before it updates itself (caramos_ota.cli). When the gate says wait it stays as it
is and the check goes on; when the gate is broken in any way, caramos-ota updates itself all the same, because its next
version is what can bring the fix. Only "wait" holds the update.

Never the real site, apt or dpkg: made-up answers, tests/fake_landing.py on 127.0.0.1, and a made-up APT that has one
version of caramos-ota at a time, as the CaramOS PPA."""

from __future__ import annotations

import contextlib
import functools
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import apt, auto_update, cli, own_apps, rollout, stats, stopping
from caramos_ota.constants import EXIT_APT, EXIT_APT_BUSY
from fake_landing import FakeLanding
from host_files import keep_host_files_out

setUpModule = keep_host_files_out   # noqa: N816 - the engine never reads the host's /etc/caramos-release

PACKAGE = Path(__file__).resolve().parents[1]
LIBRARY = PACKAGE / "usr/lib/python3/dist-packages"
NOWHERE = "http://127.0.0.1:9/api/rollout"      # nothing answers there: no usable answer

OLD, NEW, NEXT = "1.7.0.1-0caramos1", "1.7.0.2-0caramos1", "1.7.0.3-0caramos1"
RELEASE = "1.7.0.2"
GO, WAIT = rollout.Decision(True), rollout.Decision(False, "rollout")
DAY = 86400
RESTART = ["caramos-ota", "--check", "--skip-self-update"]


class Computer(unittest.TestCase):
    """A computer with caramos-ota OLD, a PPA that offers NEW, and a rollout state file of its own. What the
    self-update does is in self.done, in order."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.state_file = self.folder / "rollout.json"
        self.installed, self.offered = OLD, NEW
        self.done: list = []
        self.repairs: list[str] = []           # repairable_packages()
        self.unfinished: list[str] = []        # broken_packages()
        self.apt_works = True
        self.apt_busy = False
        self.engine_state = "ii"               # ${db:Status-Abbrev} of caramos-ota
        self.held: set[str] = set()
        self.auto: set[str] = set()            # apt-mark showauto
        self.alone_works = False               # apt.install_alone
        self.configured = ""
        self.before_install = lambda: None     # what another program does while apt-get waits for dpkg's lock
        for target, name, new in (
                (rollout, "URL", ""),          # a test that asks names its fake site in the environment
                (rollout, "STATE_FILE", self.state_file),
                (cli, "installed_version", lambda _name: self.installed),
                (cli, "candidate_version", lambda _name: self.offered),
                (cli, "install_packages", self.install),
                (cli, "package_status", lambda _name: (self.engine_state, self.installed)),
                (cli, "held_packages", lambda: self.held),
                (cli, "install_alone", self.install_alone),
                (cli, "auto_installed", lambda names: self.auto & set(names)),
                (cli, "mark_auto", lambda names: self.done.append(("mark auto", *names))),
                (cli, "is_installed", lambda _name, version="": self.installed == version),
                (cli, "repairable_packages", lambda: self.repairs),
                (cli, "broken_packages", lambda: self.unfinished),
                (cli, "finish_interrupted_dpkg", lambda: self.done.append("finish dpkg") or True),
                (apt, "repair_dpkg", lambda: self.done.append("repair dpkg") or True),
                (cli, "update_installed_app_center", lambda: self.done.append("App Center")),
                (cli.auto_update, "apt_busy", lambda *_locks: self.apt_busy),
                (cli.os, "execv", lambda _path, arguments: self.done.append(("restart", arguments)))):
            self.patch(mock.patch.object(target, name, new))
        self.patch(mock.patch.dict(os.environ, {rollout.URL_ENV: "", rollout.BUCKET_ENV: "50",
                                                apt.CONFIGURED_ENV: ""}))

    def patch(self, patcher):
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def install(self, packages: list[str], **options: bool) -> bool:
        """apt-get install: caramos-ota=X works while the PPA has X; without a version, whatever it has. The options
        (no_remove, reinstall) are in self.options."""

        self.done.append(packages)
        self.options = options
        self.before_install()
        for package in packages:
            name, _, version = package.partition("=")
            if name == "caramos-ota":
                if not self.apt_works or version not in ("", self.offered):
                    return False
                self.installed = version or self.offered or self.installed
        return self.apt_works

    def install_alone(self, name: str, version: str) -> bool:
        self.done.append(("alone", name, version))
        if self.alone_works:
            self.installed = version
        return self.alone_works

    def decide(self, *answers) -> mock.Mock:
        """rollout.decide gives these, one after the other; an exception is raised."""

        return self.patch(mock.patch.object(rollout, "decide", side_effect=list(answers)))

    def update(self, **options: bool) -> int | None:
        """The self-update of one check: the exit code when it ends the check, else None. self.configured: whether
        dpkg --configure -a has run in this check already."""

        self.done.clear()
        os.environ[apt.CONFIGURED_ENV] = self.configured
        self.out, self.err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            try:
                cli.self_update_ota_if_needed(skip_self_update=False, reexec_args=RESTART, **options)
            except SystemExit as exit_:
                return exit_.code
        return None

    @property
    def commands(self) -> list[list[str]]:
        return [step for step in self.done if isinstance(step, list)]

    @property
    def restarted(self) -> bool:
        return ("restart", RESTART) in self.done

    def assert_updated(self) -> None:
        self.assertEqual([[f"caramos-ota={NEW}"]], self.commands)
        self.assertEqual(NEW, self.installed)
        self.assertTrue(self.restarted)

    def state(self) -> dict:
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def at_day(self, day: float) -> None:
        self.patch(mock.patch.object(rollout, "time", SimpleNamespace(time=lambda: 1766394000 + day * DAY)))


class SelfUpdateTests(Computer):
    def test_nothing_newer_asks_nobody(self) -> None:
        for installed in (NEW, NEXT):    # NEXT: the release was taken off the PPA, or installed by hand
            with self.subTest(installed=installed):
                rollout.remember_wait(RELEASE, "rollout")
                self.state_file.write_text(json.dumps({**self.state(), "self_update_unanswered_since": 1}))
                self.installed = installed
                decide = self.decide()
                self.assertIsNone(self.update())
                decide.assert_not_called()
                self.assertEqual(["caramos-ota"], self.commands[0])
                self.assertEqual({"schema": 1, "releases": {}}, self.state())

    def test_an_unknown_candidate_changes_nothing(self) -> None:
        rollout.remember_wait(RELEASE, "rollout")
        before = self.state_file.read_bytes()
        decide = self.decide()
        for offered in ("", "(none)"):
            with self.subTest(offered=offered):
                self.offered = offered
                self.assertIsNone(self.update())
                self.assertEqual([["caramos-ota"]], self.commands)
                self.assertEqual(before, self.state_file.read_bytes())
        decide.assert_not_called()

    def test_go_installs_exactly_the_version_that_was_decided(self) -> None:
        rollout.remember_wait(RELEASE, "rollout")
        decide = self.decide(GO)
        with mock.patch.object(rollout, "up_to_date", side_effect=lambda: self.done.append("up to date")):
            self.assertIsNone(self.update())
        decide.assert_called_once_with(NEW, asker="self-update", manual=False)
        self.assertEqual(["finish dpkg", [f"caramos-ota={NEW}"], "App Center", "up to date", ("restart", RESTART)],
                         self.done)
        self.assertIsNone(rollout.waiting())

    def test_the_repairs_go_in_with_the_engine(self) -> None:
        self.repairs = ["fcitx5-lotus"]
        self.decide(GO)
        self.assertIsNone(self.update())
        self.assertEqual([[f"caramos-ota={NEW}", "fcitx5-lotus"]], self.commands)

    def test_not_connected_it_updates_as_before(self) -> None:
        """Without an address nobody is asked and nothing is written."""

        with mock.patch.object(rollout, "ask", side_effect=AssertionError("asked")):
            self.assertIsNone(self.update())
        self.assert_updated()
        self.assertFalse(self.state_file.exists())

    def test_a_failed_install_keeps_the_count(self) -> None:
        os.environ[rollout.URL_ENV] = NOWHERE
        for day in (0, 7):
            self.at_day(day)
            self.assertIsNone(self.update())
            self.assertEqual([], self.commands)
            self.assertEqual((RELEASE, "rollout-unreachable"), rollout.waiting())
        since = self.state()["self_update_unanswered_since"]
        self.apt_works = False
        for day in (14, 15, 16):
            self.at_day(day)
            self.assertEqual(EXIT_APT, self.update())
            self.assertEqual([[f"caramos-ota={NEW}"]], self.commands)
            self.assertEqual(since, self.state()["self_update_unanswered_since"])
            self.assertIsNone(rollout.waiting(), "it does not wait for its turn any more")
        self.at_day(17)
        self.offered = NEXT
        self.assertEqual(EXIT_APT, self.update())
        self.assertEqual([[f"caramos-ota={NEXT}"]], self.commands)
        self.apt_works = True
        self.assertIsNone(self.update())
        self.assertTrue(self.restarted)
        self.assertNotIn("self_update_unanswered_since", self.state())

    def test_a_failed_install_of_the_engine_is_in_the_daily_count(self) -> None:
        """caramos-ota's own install fails (its preinst, say): the daily count says "failed" while that version is newer
        than this computer's, as for a failed automatic update; not once a later try put it in (task 10b-7)."""

        no_try = self.folder / "state.json"
        self.apt_works = False
        self.decide(GO, GO)
        self.assertEqual(EXIT_APT, self.update())
        self.assertEqual("failed", stats.waiting("1.7.0.1", no_try, self.state_file))
        self.assertIsNone(rollout.waiting(), "it does not wait for its turn")
        self.assertIsNone(stats.waiting(RELEASE, no_try, self.state_file), "the version itself is in")
        self.apt_works = True
        self.assertIsNone(self.update())
        self.assertIsNone(stats.waiting("1.7.0.1", no_try, self.state_file))
        self.assertNotIn("failed", self.state())

    def test_installed_though_another_package_is_unfinished(self) -> None:
        """apt-get fails for the other package, but caramos-ota is in: up to date, and the restart as ever."""

        self.unfinished = ["nvidia-dkms-470"]
        self.before_install = lambda: setattr(self, "installed", NEW)
        self.apt_works = False
        self.decide(GO)
        with mock.patch.object(rollout, "up_to_date") as up_to_date:
            self.assertIsNone(self.update())
        up_to_date.assert_called_once_with()
        self.assertTrue(self.restarted)
        self.assertIn("nvidia-dkms-470", self.out.getvalue())


class HeldTests(Computer):
    """`apt-mark hold caramos-ota` is somebody's choice (a school lab frozen for its exams): caramos-ota stays, and the
    check goes on, so that the other packages of the PPA still update. The check used to end here with an error,
    every hour."""

    def test_it_waits_and_the_check_goes_on(self) -> None:
        # The last one: apt-mark showhold failed and named nothing.
        for held, state in (({"caramos-ota"}, "hi"), ({"caramos-ota"}, "ii"), (set(), "hi")):
            with self.subTest(held=held, state=state):
                self.held, self.engine_state = held, state
                self.decide(GO)
                self.assertIsNone(self.update())
                self.assertEqual(["finish dpkg", "App Center"], self.done)
                self.assertEqual((RELEASE, "held"), rollout.waiting())
                said = self.out.getvalue() + self.err.getvalue()
                self.assertEqual(1, said.count("on hold"), said)
                self.assertIn("sudo apt-mark unhold caramos-ota", said)
                self.assertNotIn("in stages", said)
                self.assertNotIn("up to date", said)

    def test_also_when_the_next_version_would_repair_the_others(self) -> None:
        self.held = {"caramos-ota"}
        self.decide(GO)
        with mock.patch.object(cli, "repair_unfinished", return_value=(True, {"caramos-settings-common": NEW})):
            self.assertIsNone(self.update(repair=True))
        self.assertEqual([], self.commands)
        self.assertIn("Warning: Not completely installed, and only the caramos-ota that is held back repairs them: "
                      "caramos-settings-common\n", self.out.getvalue())

    def test_its_turn_has_not_come_either(self) -> None:
        self.held = {"caramos-ota"}
        self.decide(WAIT)
        self.assertIsNone(self.update())
        self.assertEqual((RELEASE, "rollout"), rollout.waiting())

    def test_the_hold_ends(self) -> None:
        self.held = {"caramos-ota"}
        self.decide(GO, GO)
        self.assertIsNone(self.update())
        self.held = set()
        self.assertIsNone(self.update())
        self.assert_updated()
        self.assertIsNone(rollout.waiting())

    def test_nothing_newer(self) -> None:
        self.held, self.offered = {"caramos-ota"}, OLD
        self.assertIsNone(self.update())
        self.assertNotIn("hold", self.out.getvalue())
        self.assertIsNone(rollout.waiting())


class WaitTests(Computer):
    def test_wait_installs_nothing_and_the_check_goes_on(self) -> None:
        with FakeLanding({RELEASE: 5}) as landing:
            os.environ[rollout.URL_ENV] = landing.rollout_url
            self.assertIsNone(self.update())
            self.assertEqual(["finish dpkg", "App Center"], self.done)
            self.assertEqual((RELEASE, "rollout"), rollout.waiting())
            self.assertIn("CaramOS 1.7.0.2 is not installed yet. This version is being sent out to "
                          "computers in stages.", self.out.getvalue())
            self.assertNotIn("up to date", self.out.getvalue())

            landing.rows[RELEASE] = 0          # stopped
            self.assertIsNone(self.update())
            self.assertEqual([], self.commands)

            landing.rows[RELEASE] = 51         # this computer's group is 50
            self.assertIsNone(self.update())
            self.assert_updated()
            self.assertIsNone(rollout.waiting())

    def test_wait_still_repairs(self) -> None:
        """Installing caramos-ota also finished what dpkg had left unfinished; a computer that waits needs that too."""

        for repairs, unfinished, expected in (
                (["fcitx5-lotus"], ["fcitx5-lotus"], ["finish dpkg", ["fcitx5-lotus"], "App Center"]),
                ([], ["nvidia-dkms-470"], ["finish dpkg", "repair dpkg", "App Center"])):
            for self.apt_works in (True, False):
                with self.subTest(repairs=repairs, unfinished=unfinished, apt_works=self.apt_works):
                    self.repairs, self.unfinished = repairs, unfinished
                    self.decide(WAIT)
                    self.assertIsNone(self.update(), "a repair that fails does not end the check")
                    self.assertEqual(expected, self.done)
                    self.assertEqual(not self.apt_works and bool(repairs), "fcitx5-lotus" in self.err.getvalue())
                    self.assertEqual((RELEASE, "rollout"), rollout.waiting())

    def test_a_shutdown_while_it_waits(self) -> None:
        """dpkg may be at work here too: a shutdown lets it finish, then the check stops."""

        self.unfinished = ["nvidia-dkms-470"]
        self.decide(WAIT)
        with mock.patch.object(apt, "repair_dpkg", lambda: os.kill(os.getpid(), signal.SIGTERM)):
            self.assertEqual(stopping.EXIT_STOPPED, self.update())
        self.assertEqual(["finish dpkg", "App Center"], self.done)
        self.assertEqual((RELEASE, "rollout"), rollout.waiting())

    def test_a_hold_keeps_the_failed_try(self) -> None:
        """Yesterday's automatic update to 1.7.0.1 failed and 1.7.0.2 is not for this computer yet: the failure stays
        noted, or the broken update would run again every day, each time with an error on the screen."""

        update = {"release": "1.7.0.1", "migration_ids": ["x"]}
        entry = {"at": "2026-12-21T10:00:00+07:00", "outcome": "failed", "reason": "", "release": "1.7.0.1",
                 "update": auto_update.update_key(update)}
        path = self.folder / "state.json"
        path.write_text(json.dumps({"schema": 2, "auto_update": entry}), encoding="utf-8")
        before = path.read_bytes()
        self.decide(WAIT)
        with mock.patch("caramos_ota.state.STATE_FILE", path):
            self.assertIsNone(self.update())
        self.assertEqual(before, path.read_bytes())
        with mock.patch.object(auto_update, "live_session", return_value=False), \
                mock.patch.object(auto_update, "overlay_root", return_value=False):
            reason, _detail = auto_update.skip_reason(update, None, json.loads(path.read_text()))
        self.assertEqual("failed-before", reason)
        self.assertEqual("failed", stats.waiting("1.7.0", path, self.state_file))

    def test_the_status_names_what_it_waits_for(self) -> None:
        def status() -> str:
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(cli.auto_update, "status_lines", return_value=[]), \
                    mock.patch.object(cli.stats, "status_lines", return_value=[]):
                cli.do_status(SimpleNamespace(version="1.7.0.1"), {})
            return out.getvalue()

        self.assertNotIn("Next version", status())
        rollout.remember_wait(RELEASE, "rollout-unreachable")
        self.assertIn("\nNext version:         1.7.0.2 waits (rollout-unreachable)\n"
                      "                      Your computer could not reach the CaramOS site", status())


class ReplacedVersionTests(Computer):
    """The PPA keeps one version of caramos-ota. While apt-get waits for dpkg's lock, the program that holds it (Mint's
    Update Manager) may fetch the lists again, and the version that was decided is gone from them. Without a version in
    the command, as up to 1.6, apt-get took whatever was there."""

    def replaced_by(self, *versions: str) -> None:
        following = iter(versions)
        self.before_install = lambda: setattr(self, "offered", next(following, self.offered))

    def test_the_version_in_its_place_is_decided_and_installed(self) -> None:
        self.replaced_by(NEXT)
        decide = self.decide(GO, GO)
        self.assertIsNone(self.update())
        self.assertEqual([NEW, NEXT], [call.args[0] for call in decide.call_args_list])
        self.assertEqual([[f"caramos-ota={NEW}"], [f"caramos-ota={NEXT}"]], self.commands)
        self.assertEqual(NEXT, self.installed)
        self.assertEqual(1, self.done.count("App Center"))
        self.assertTrue(self.restarted)

    def test_the_version_in_its_place_may_have_to_wait(self) -> None:
        self.replaced_by(NEXT)
        self.decide(GO, WAIT)
        self.assertIsNone(self.update())
        self.assertEqual([[f"caramos-ota={NEW}"]], self.commands)
        self.assertEqual(("1.7.0.3", "rollout"), rollout.waiting())
        self.assertFalse(self.restarted)

    def test_taken_off_the_ppa(self) -> None:
        self.replaced_by(OLD)
        self.decide(GO)
        self.assertIsNone(self.update())
        self.assertEqual([[f"caramos-ota={NEW}"], ["caramos-ota"]], self.commands)
        self.assertEqual(OLD, self.installed)

    def test_the_other_program_installed_it(self) -> None:
        """The Update Manager took caramos-ota along: this program still runs the old one and has to start again."""

        def update_manager() -> None:
            self.offered = self.installed = NEXT

        self.before_install = update_manager
        self.decide(GO)
        self.assertIsNone(self.update())
        self.assertEqual([[f"caramos-ota={NEW}"], ["caramos-ota"]], self.commands)
        self.assertTrue(self.restarted)
        self.assertIn(f"{OLD} → {NEXT}", self.out.getvalue())

    def test_nothing_in_its_place(self) -> None:
        for offered in ("", "(none)"):
            with self.subTest(offered=offered):
                self.offered = NEW
                self.replaced_by(offered)
                self.decide(GO)
                self.assertEqual(EXIT_APT, self.update())
                self.assertEqual(1, len(self.commands))

    def test_it_looks_twice_at_most(self) -> None:
        self.replaced_by(NEXT, "1.7.0.4-0caramos1")
        self.decide(GO, GO)
        self.assertEqual(EXIT_APT, self.update())
        self.assertEqual(2, len(self.commands))

    def test_a_lock_that_is_still_held_is_not_tried_again(self) -> None:
        self.replaced_by(NEXT)
        self.apt_busy = True
        self.decide(GO)
        self.assertEqual(EXIT_APT_BUSY, self.update())
        self.assertEqual(1, len(self.commands))

    def test_a_shutdown_comes_before_the_second_look(self) -> None:
        self.replaced_by(NEXT)
        replaced = self.before_install
        self.before_install = lambda: (replaced(), os.kill(os.getpid(), signal.SIGTERM))
        self.decide(GO)
        self.assertEqual(stopping.EXIT_STOPPED, self.update())
        self.assertEqual(1, len(self.commands))


class BrokenGateTests(Computer):
    """Only "wait" holds the update."""

    GOES_AHEAD = f"Rollout: no answer about caramos-ota {NEW}, so it is installed"

    def test_a_gate_that_raises_lets_the_update_through(self) -> None:
        for error in (RuntimeError("bug"), SystemExit(3), RecursionError(), MemoryError()):
            for name in ("decide", "forget_wait", "up_to_date", "release_of", "remember_wait", "waiting"):
                with self.subTest(name=name, error=type(error).__name__):
                    self.installed = OLD
                    with mock.patch.object(rollout, name, side_effect=error):
                        self.assertIsNone(self.update())
                    self.assert_updated()
                    self.assertEqual(name in ("decide", "forget_wait", "up_to_date"),
                                     f"{name} failed ({type(error).__name__})" in self.err.getvalue())
                    self.assertEqual(name == "decide", self.GOES_AHEAD in self.err.getvalue())

    def test_an_error_is_logged_without_its_words(self) -> None:
        """They could hold the machine-id or the address of the network card, and help requests attach the log."""

        self.decide(OSError("52:54:00:00:00:01"))
        self.assertIsNone(self.update())
        self.assertIn("OSError", self.err.getvalue())
        self.assertNotIn("52:54", self.err.getvalue())

    def test_no_word_can_be_written(self) -> None:
        """stderr is a file on a full disk."""

        self.decide(RuntimeError("bug"))
        with contextlib.suppress(OSError), open("/dev/full", "w", buffering=1, encoding="utf-8") as full:
            with mock.patch.object(sys, "stderr", full):
                try:
                    said = cli.gate("decide", NEW, default="nothing")
                except OSError as error:
                    said = error
        self.assertEqual("nothing", said)    # closing the file fails once more, for the words that are still in it

    def test_a_wait_that_cannot_be_written_down_still_waits(self) -> None:
        self.decide(WAIT)
        with mock.patch.object(rollout, "release_of", side_effect=RuntimeError("bug")), \
                mock.patch.object(rollout, "remember_wait", side_effect=RuntimeError("bug")):
            self.assertIsNone(self.update())
        self.assertEqual(["finish dpkg", "App Center"], self.done)
        self.assertIn(f"CaramOS {NEW} is not installed yet.", self.out.getvalue())
        self.assertIn("remember_wait failed (RuntimeError)", self.err.getvalue())
        self.assertNotIn(self.GOES_AHEAD, self.err.getvalue())

    def test_an_answer_that_is_none_lets_the_update_through(self) -> None:
        for answer in (None, 0, "", False, "wait", (False, "rollout"), SimpleNamespace(), rollout.Decision(None)):
            with self.subTest(answer=answer):
                self.installed = OLD
                self.decide(answer)
                self.assertIsNone(self.update())
                self.assert_updated()
                self.assertIn(self.GOES_AHEAD, self.err.getvalue())

    def test_a_gate_that_hangs_lets_the_update_through(self) -> None:
        """The check has no time limit of its own: a gate that never ends would keep every later check from starting.
        Once it hangs it is not asked again: when everything in it hangs, the check waits for one question only."""

        for names in (("decide",), ("forget_wait",), ("up_to_date",), ("decide", "forget_wait", "up_to_date")):
            with self.subTest(names=names), contextlib.ExitStack() as stack:
                self.installed = OLD
                never = threading.Event()
                stack.callback(never.set)
                stack.enter_context(mock.patch.object(cli, "GATE_SECONDS", 2))  # the others answer within it
                hangs = mock.Mock(side_effect=lambda *_, **__: never.wait())
                for name in names:
                    stack.enter_context(mock.patch.object(rollout, name, hangs))
                self.assertIsNone(self.update())
                hangs.assert_called_once()
                self.assert_updated()
                self.assertIn(f"{names[0]} failed (no answer in time)", self.err.getvalue())
                for name in names[1:]:
                    self.assertIn(f"{name} was not asked (an earlier question has no answer yet)", self.err.getvalue())
            for thread in threading.enumerate():
                if thread.name == cli.GATE_THREAD:
                    thread.join()

    def test_a_slow_site_is_not_a_gate_that_hangs(self) -> None:
        """The request may take TOTAL_SECONDS, and its answer may be a stop: it must get the time."""

        self.assertGreaterEqual(cli.GATE_SECONDS, 5 * rollout.TOTAL_SECONDS)

    def test_no_thread_for_the_gate(self) -> None:
        with mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("can't start new thread")):
            self.assertIsNone(self.update())
        self.assert_updated()

    def test_a_state_folder_that_cannot_be_written(self) -> None:
        """5% and group 50 would wait; a stop does, whatever else is broken."""

        blocked = self.folder / "file"
        blocked.write_text("")
        with FakeLanding({RELEASE: 5}) as landing, \
                mock.patch.object(rollout, "STATE_FILE", blocked / "caramos-ota/rollout.json"):
            os.environ[rollout.URL_ENV] = landing.rollout_url
            self.assertIsNone(self.update())
            self.assert_updated()
            self.installed = OLD
            landing.rows[RELEASE] = 0
            self.assertIsNone(self.update())
            self.assertEqual([], self.commands)

    def test_a_full_disk_does_not_go_before_its_turn(self) -> None:
        """5% and group 50, with no room to write the answer down: caramos-ota waits, and goes when its turn comes."""

        with FakeLanding({RELEASE: 5}) as landing, \
                mock.patch.object(rollout.tempfile, "mkstemp", side_effect=OSError(28, "No space left")):
            os.environ[rollout.URL_ENV] = landing.rollout_url
            self.assertIsNone(self.update())
            self.assertEqual([], self.commands)
            landing.rows[RELEASE] = 51
            self.assertIsNone(self.update())
            self.assert_updated()


SET_NEXT = {"caramos-settings-common": "1.7.0.3-0caramos1", "caramos-desktop-cinnamon": "1.7.0.3-0caramos1",
            "libnew1": "2.0-1"}


class RepairTests(Computer):
    """What a power cut broke and only caramos-ota's next version repairs (unfinished.repair's result) goes in with it,
    and such a computer does not wait for its turn in the rollout; a stop holds it."""

    def repaired(self, result: dict[str, str], **options: bool) -> int | None:
        with mock.patch.object(cli, "repair_unfinished", return_value=(True, result)) as repair:
            code = self.update(repair=True, **options)
        repair.assert_called_once_with(downloaded_only=False)
        return code

    def test_a_broken_set_does_not_wait_its_turn(self) -> None:
        self.auto = {"libnew1", "caramos-settings-common", "not-in-the-command"}
        with FakeLanding({RELEASE: 5}) as landing:
            os.environ[rollout.URL_ENV] = landing.rollout_url
            self.assertIsNone(self.repaired(SET_NEXT))
            self.assertEqual([[f"caramos-ota={NEW}", *(f"{name}={version}" for name, version in sorted(SET_NEXT.items()))]],
                             self.commands)
            self.assertEqual({"no_remove": True}, self.options)
            self.assertIn(("mark auto", "caramos-settings-common", "libnew1"), self.done)
            self.assertTrue(self.restarted)

            self.installed = OLD
            landing.rows[RELEASE] = 0          # stopped
            self.assertIsNone(self.repaired(SET_NEXT))
            self.assertEqual([], self.commands)
            self.assertFalse(self.restarted)

    def test_what_the_next_release_cannot_repair_waits_its_turn(self) -> None:
        with FakeLanding({RELEASE: 5}) as landing:
            os.environ[rollout.URL_ENV] = landing.rollout_url
            self.assertIsNone(self.repaired({}))
            self.assertEqual([], self.commands)
            self.assertEqual((RELEASE, "rollout"), rollout.waiting())

    def test_dpkg_configure_that_the_repair_ran_does_not_run_again_while_it_waits(self) -> None:
        self.unfinished = ["fcitx5"]
        for ran, expected in (("", 1), ("1", 0)):
            with self.subTest(ran=ran):
                self.configured = ran
                self.decide(WAIT)
                self.assertIsNone(self.update())
                self.assertEqual(expected, self.done.count("repair dpkg"))

    def test_without_the_repair_the_command_is_the_one_of_1_6(self) -> None:
        self.decide(GO)
        self.assertIsNone(self.update())
        self.assertEqual([[f"caramos-ota={NEW}"]], self.commands)
        self.assertEqual({}, self.options)

    def test_nothing_newer_takes_no_set_along(self) -> None:
        self.installed = NEW
        self.assertIsNone(self.repaired(SET_NEXT))
        self.assertEqual([["caramos-ota"]], self.commands)
        self.assertEqual({}, self.options)

    def test_a_half_installed_engine(self) -> None:
        """A newer one is offered: it goes in, also at 5%. The same version: apt-get install --reinstall."""

        with FakeLanding({RELEASE: 5}) as landing:
            os.environ[rollout.URL_ENV] = landing.rollout_url
            self.engine_state = "iHR"
            self.assertIsNone(self.repaired({"caramos-ota": NEW}))
            self.assertEqual([[f"caramos-ota={NEW}"]], self.commands)
            self.assertEqual({}, self.options)
        self.installed, self.engine_state = NEW, "iHR"
        self.assertIsNone(self.repaired({}))
        self.assertEqual([["caramos-ota"]], self.commands)
        self.assertEqual({"reinstall": True}, self.options)

    def test_the_last_way_in_when_apt_refuses(self) -> None:
        self.apt_works, self.alone_works = False, True
        self.decide(GO)
        self.assertIsNone(self.update())
        self.assertEqual([[f"caramos-ota={NEW}"], ("alone", "caramos-ota", NEW)],
                         [step for step in self.done if isinstance(step, (list, tuple)) and step[0] != "restart"])
        self.assertTrue(self.restarted)


class WholeCheckTests(Computer):
    def main(self, argv: list[str], *, own_apps: bool = True, record=None) -> None:
        """cli.main with the rest of a check faked. own_apps=False: update_own_apps runs (update_installed_own_apps is
        the caller's). record(name): what verify_repo and apt_update do instead."""

        with contextlib.ExitStack() as stack:
            for target, name, value in (
                    (cli, "require_root", None), (cli, "init_log", None), (cli, "acquire_lock", None),
                    (cli, "load_state", {}), (cli, "save_state", None), (cli, "verify_repo", None),
                    (cli, "apt_update", None), (cli, "finish_outside_packages", None), (cli, "update_own_apps", None),
                    (cli.zalo_update, "resume_in_background", None), (cli.stats, "run_from_check", None),
                    (cli, "detect_caramos", SimpleNamespace(version="1.7.0.1")),
                    (cli, "run_migration_update", None),
                    (cli, "detect_updates", (SimpleNamespace(release="1.7.0.1"), []))):
                if name == "update_own_apps" and not own_apps:
                    continue
                if record is not None and name in ("verify_repo", "apt_update"):
                    stack.enter_context(mock.patch.object(target, name, record(name.replace("_", " "))))
                    continue
                stack.enter_context(mock.patch.object(target, name, return_value=value))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.assertEqual(0, cli.main(argv))

    def test_the_order_of_a_check(self) -> None:
        """The repair first without network, apt-get update, then again at the start of the self-update and of the
        packages; only the first when nothing was broken. Never in a dry run."""

        for found in (True, False):
            for argv in (["--check"], ["--upgrade", "--yes"], []):
                with self.subTest(found=found, argv=argv):
                    steps: list = []
                    self.installed = OLD
                    self.before_install = lambda: steps.append("self-update")
                    self.decide(GO)
                    with mock.patch.object(cli, "repair_unfinished",
                                           side_effect=lambda downloaded_only: steps.append(("repair", downloaded_only))
                                           or (found, {})), \
                            mock.patch.object(cli, "update_installed_own_apps",
                                              side_effect=lambda **_options: steps.append("packages")), \
                            mock.patch.object(cli, "update_look_sets",
                                              side_effect=lambda **_options: steps.append("look sets")):
                        self.main(argv, own_apps=False,
                                  record=lambda name: (lambda *_a, **_k: steps.append(name)))
                    expected = [("repair", True), "verify repo", "apt update"]
                    expected += [("repair", False)] if found else []
                    expected += ["self-update"]
                    expected += [("repair", False)] if found else []
                    expected += ["packages", "look sets"]
                    self.assertEqual(expected, steps)
        with mock.patch.object(cli, "repair_unfinished", side_effect=AssertionError("repaired")):
            self.main(["--dry-run"])

    def test_a_bad_moment_holds_only_the_packages(self) -> None:
        """A metered connection, a low battery, a full disk: the repair and caramos-ota's own update go on, or neither a
        broken computer nor a broken caramos-ota would ever be mended."""

        steps: list = []
        self.before_install = lambda: steps.append("self-update")
        self.decide(GO)
        found = [own_apps.Upgrade("caramos-business", "0.4.2", "0.4.3")]
        with mock.patch.object(auto_update, "metered", return_value=True), \
                mock.patch.object(auto_update, "battery_low", return_value=True), \
                mock.patch.object(auto_update, "low_disk", return_value=["/"]), \
                mock.patch.object(cli, "repair_unfinished", side_effect=lambda downloaded_only:
                                  steps.append(("repair", downloaded_only)) or (True, {})), \
                mock.patch.object(own_apps, "log_info", steps.append), mock.patch.object(cli, "update_look_sets"), \
                mock.patch.object(cli, "update_installed_own_apps", functools.partial(
                    own_apps.update_installed_own_apps, is_root=lambda: True, find=lambda allowed: found,
                    engine=lambda: NEW, install=mock.Mock(side_effect=AssertionError("installed")))):
            self.enterContext(mock.patch.object(cli, "in_terminal", return_value=False))
            for name in ("PKEXEC_UID", "SUDO_UID"):
                os.environ.pop(name, None)
            self.main(["--check"], own_apps=False)
        self.assertEqual([("repair", True), ("repair", False), "self-update", ("repair", False),
                          "CaramOS packages wait: metered (the connection is metered)"], steps)

    def test_the_update_center_and_the_timer_ask_the_same(self) -> None:
        for argv in (["--check"], ["--upgrade", "--yes"], ["--upgrade", "--yes", "--unattended"], []):
            with self.subTest(argv=argv):
                self.done.clear()
                decide = self.decide(WAIT)
                self.main(argv)
                decide.assert_called_once_with(NEW, asker="self-update", manual=False)
                self.assertEqual([], self.commands)


BROKEN = {
    "missing": None,
    "a syntax error": "def broken(:\n",
    "empty": "",
    "raises": "raise RuntimeError('made up')\n",
    "ends the program": "raise SystemExit(3)\n",
    "hangs": "import time\ntime.sleep(3600)\n",
}
# A computer whose new modules are broken: a whole `caramos-ota --check` with a made-up APT.
CHECK = r'''
import importlib.abc, importlib.machinery, importlib.util, json, sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

names, text, folder, seconds = json.loads(sys.argv[1])


class NotConnected(importlib.machinery.SourceFileLoader):
    def exec_module(self, module):
        super().exec_module(module)
        module.URL = ""             # no test asks the real site


class Broken(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, name, path=None, target=None):
        if name in names:
            if text is None:
                raise ModuleNotFoundError(name)
            return importlib.util.spec_from_loader(name, self)
        if name == "caramos_ota.rollout":
            file = str(Path(path[0], "rollout.py"))
            return importlib.util.spec_from_file_location(name, file, loader=NotConnected(name, file))

    def exec_module(self, module):
        exec(compile(text, module.__name__, "exec"), module.__dict__)


sys.meta_path.insert(0, Broken())
from caramos_ota import constants
constants.STATE_DIR = Path(folder)

from caramos_ota import auto_update, cli, stats

loaded = []


def installed(_name):
    loaded.append([name for name in sys.modules if name.startswith("caramos")])
    return next(versions)


cli.GATE_SECONDS = stats.COUNT_SECONDS = seconds
versions = iter(["1.7.0.1-0caramos1", "1.7.0.2-0caramos1"])
commands, reports, restarts = [], [], []
release = SimpleNamespace(version="1.7.0.1")
for target, name, new in (
        (cli, "require_root", lambda: None), (cli, "init_log", lambda: None), (cli, "acquire_lock", lambda: None),
        (cli, "load_state", dict), (cli, "save_state", lambda _state: None), (cli, "detect_caramos", lambda: release),
        (cli, "verify_repo", lambda: None), (cli, "apt_update", lambda: None),
        (cli, "installed_version", installed),
        (cli, "candidate_version", lambda _name: "1.7.0.2-0caramos1"),
        (cli, "install_packages", lambda packages: commands.append(packages) or True),
        (cli, "finish_interrupted_dpkg", lambda: True), (cli, "repairable_packages", list),
        (cli, "update_installed_app_center", lambda: None),
        (cli.os, "execv", lambda _path, arguments: restarts.append(arguments)),
        (cli, "finish_outside_packages", lambda: None), (cli, "update_installed_own_apps", lambda **_options: None),
        (cli, "update_look_sets", lambda **_options: None),
        (auto_update, "keep_desktop_packages", lambda: None),   # after the restart, by the new caramos-ota
        (cli.zalo_update, "resume_in_background", lambda: None), (cli, "detect_updates", lambda *_: (None, [])),
        (auto_update, "SETTINGS_FILE", Path(folder, "none")), (auto_update, "live_session", lambda: False),
        (stats, "SETTINGS_FILE", Path(folder, "none")), (stats, "LAST_FILE", Path(folder, "stats.json")),
        (stats, "UPDATE_STATE", Path(folder, "state.json")), (stats, "machine_id", lambda _path=None: "0" * 32),
        (stats, "place", lambda _root=None: ("home", None, None)),
        # The caramos-ota of this computer's series, as its package is (host_files.engine_of_this_series).
        (cli, "moved_by_mint", lambda: False), (stats, "moved_by_mint", lambda _root: False),
        (stats, "post", lambda _url, data, _timeout: reports.append(json.loads(data)) or 204)):
    assert hasattr(target, name), name
    setattr(target, name, new)
with mock.patch("caramos_ota_update.desktop.current_desktop", return_value="cinnamon"):
    assert cli.main(["--check"]) == 0
cli.do_status(release, {})
sys.stdout.flush()
print(json.dumps([commands, len(restarts), len(reports), loaded[-1]]), file=sys.__stderr__)
'''


class StartTests(unittest.TestCase):
    """caramos-ota must be able to install its next version whatever state its other files are in. A module that came
    after 1.6 has never met a computer, so the engine starts, and updates itself, also when it is broken."""

    # The modules of 1.6 that load before the self-update: the start of cli.py, and `notices` in the daily count.
    OF_1_6 = {"caramos_ota", *(f"caramos_ota.{name}" for name in (
                  "app_center", "apt", "auto_update", "cli", "constants", "diskspace", "errors", "logging_utils",
                  "look_sets", "manifest", "models", "notices", "own_apps", "package_scripts", "privilege", "release",
                  "release_metadata", "repo", "state", "stats", "stopping", "system_update", "system_update_apt",
                  "system_update_plan")),
              "caramos_ota_update", *(f"caramos_ota_update.{name}" for name in (
                  "context", "desktop", "ledger", "registry", "runner", "state", "version_metadata", "zalo_update"))}
    # The newer ones that the engine uses, broken one by one below. They are here from the start, also
    # while one does not exist yet.
    IN_A_THREAD = ("caramos_ota.rollout", "caramos_ota.machine", "caramos_ota.unfinished",
                   # The daily count asks whether a handover has begun (stats.version_to_count).
                   "caramos_ota.handover", "caramos_ota.ppa_source", "caramos_ota_update.seed",
                   # The number of a trial version, for the count.
                   "caramos_ota.trial",
                   # After the count, and only when the site asks: what stands in the way of the next CaramOS.
                   "caramos_ota.upgrade_look", "caramos_ota.upgrade_offer")
    AFTER_THE_START = ("caramos_ota.release_packages",)
    IN_THE_RUNNER = ("caramos_ota.release_history", "caramos_ota_update.pending")
    NEW = (*IN_A_THREAD, *AFTER_THE_START, *IN_THE_RUNNER)
    # The one newer module that the start cannot do without: a table, by which the engine knows whether this is a
    # CaramOS at all. Its only code that runs then, here(), has an answer for any computer (test_series.py).
    NEEDED = {"caramos_ota.series"}

    def check(self, names: tuple[str, ...], how: str = "missing") -> list:
        """What a whole check did in a fresh Python where these modules are broken: the install commands, the restarts,
        the reports of the daily count, and the modules that were loaded when the new caramos-ota was in."""

        seconds = 0.3 if how == "hangs" else 30      # nothing else is given up, on a busy computer either
        with tempfile.TemporaryDirectory() as folder:
            environment = {**os.environ, "PYTHONPATH": str(LIBRARY), "PYTHONDONTWRITEBYTECODE": "1",
                           rollout.URL_ENV: "", rollout.BUCKET_ENV: "", "CARAMOS_OTA_OFFER_URL": NOWHERE}
            result = subprocess.run([sys.executable, "-c", CHECK, json.dumps([names, BROKEN[how], folder, seconds])],
                                    env=environment, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("CaramOS OTA Status", result.stdout)
        return json.loads(result.stderr.splitlines()[-1])

    def test_the_engine_starts_without_its_new_modules(self) -> None:
        for names in (*((name,) for name in self.NEW), self.NEW):
            with self.subTest(names=names):
                self.assertEqual([[["caramos-ota=1.7.0.2-0caramos1"]], 1, 1], self.check(names, "a syntax error")[:3])

    def test_however_they_are_broken(self) -> None:
        """A module that hangs costs the daily count, never the self-update."""

        for how in ("missing", "empty", "raises", "ends the program", "hangs"):
            # release_history is data that loads at the start: nothing could stop it if it hung, but it has no code.
            both = self.IN_THE_RUNNER if how != "hangs" else ("caramos_ota_update.pending",)
            for names in (*((name,) for name in self.IN_A_THREAD), both):
                with self.subTest(how=how, names=names):
                    commands, restarts, _reports, _loaded = self.check(names, how)
                    self.assertEqual(([["caramos-ota=1.7.0.2-0caramos1"]], 1), (commands, restarts))

    def test_every_module_that_loads_before_the_self_update_is_known(self) -> None:
        """Also what the gate and the install load on the way. Not seen: what the functions that CHECK replaces import
        inside, and what an install that fails needs."""

        loaded = set(self.check(())[3])
        self.assertEqual(set(), loaded - self.OF_1_6 - self.NEEDED - set(self.NEW),
                         "a new module loads before caramos-ota can update itself. When it is broken, its fix cannot "
                         "come: import it where it is used and guard that, then add it to NEW, which breaks it here")
        self.assertEqual(set(), (self.OF_1_6 | self.NEEDED) - loaded,
                         "no longer loaded before the self-update: take it off the list")


if __name__ == "__main__":
    unittest.main()
