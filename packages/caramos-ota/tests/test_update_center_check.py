"""The Update Center, opened by hand, asks the CaramOS PPA before it says CaramOS is up to date.

Up to 1.5.0 it only read the updater already installed. CaramOS 1.3.3 computers whose daily check kept failing were
told "CaramOS is up to date, latest version 1.3.3" while 1.5.0 was out (2026-11). Now the window runs the daily
check first (pkexec, no password), shows what it found, or says it could not check and why; a failed daily check
runs again an hour later.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import os
import re
import stat
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from caramos_ota import ppa_source
from caramos_ota.constants import EXIT_APT, EXIT_APT_BUSY, EXIT_LOCK
from caramos_ota_notifier import app, problem, ui
from caramos_ota_notifier.constants import APT_BUSY, BUSY, CANCELLED, CHECK_HELPER, CHECKED, FAILED, OFFLINE
from host_files import engine_of_this_series as setUpModule  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / CHECK_HELPER.lstrip("/")
POLICY = ROOT / "usr/share/polkit-1/actions/net.vietnamlinuxfamily.caramos-ota.policy"
CHECK_SERVICE = ROOT / "lib/systemd/system/caramos-ota-check.service"
INSTALL = ROOT / "debian/install"

UNREACHABLE_OUTPUT = """[✓] Repository: ppa:vietnamlinuxfamily/caram-os
[✓] Updating package index...
Error: Could not reach the CaramOS update server (ppa.launchpadcontent.net).
Check the internet connection; on a company network, that address must be allowed.
"""


class FakeStack:
    def __init__(self) -> None:
        self.children = {}
        self.visible = None

    def add_named(self, child, name: str) -> None:
        self.children[name] = child

    def set_visible_child_name(self, name: str) -> None:
        self.visible = name

    def get_visible_child_name(self):
        return self.visible

    def get_child_by_name(self, name: str):
        return self.children.get(name)

    def remove(self, child) -> None:
        self.children = {name: page for name, page in self.children.items() if page is not child}


class FakePage:
    def __init__(self, name: str) -> None:
        self.name = name


class FakeThread:
    started: list = []

    def __init__(self, *, target, daemon: bool) -> None:
        self.target = target

    def start(self) -> None:
        FakeThread.started.append(self.target)


class FakeGLib:
    PRIORITY_LOW = 300

    def __init__(self) -> None:
        self.idle = []

    def idle_add(self, callback, *args, priority=None) -> int:
        self.idle.append((callback, args))
        return 1

    def timeout_add(self, _interval, callback) -> int:
        return 2

    def MainLoop(self):   # noqa: N802 - GLib's name
        self.loop = mock.Mock()
        return self.loop


FULL = "[✓] Updating package index...\nError: The drive is full."


class CheckOutcomeTests(unittest.TestCase):
    def test_a_full_drive_is_told_as_that(self) -> None:
        self.assertEqual("disk-full", app.check_outcome(EXIT_APT, FULL))
        # A program that ended because it could not write a file.
        self.assertEqual("disk-full", app.check_outcome(1, "OSError: [Errno 28] No space left on device"))
        # Python's words for it, when it wants a temporary file (lab, 25/12/2026): errno 2, not 28.
        self.assertEqual("disk-full", app.check_outcome(1, "FileNotFoundError: [Errno 2] No usable temporary directory "
                                                           "found in ['/tmp', '/var/tmp', '/usr/tmp', '/']"))
        # The same words on a failing disk that Linux made read-only: the Trash is not the reason, the log says so first.
        self.assertEqual(FAILED, app.check_outcome(1, "[WARN] No log: /var/log/caramos-ota/x.log cannot be written (Read-only "
                                                      "file system)\nFileNotFoundError: [Errno 2] No usable temporary "
                                                      "directory found in ['/tmp', '/var/tmp', '/usr/tmp', '/']"))
        # caramos-ota measured the drive as full: a read-only file system elsewhere (a snap's squashfs, a USB stick) in
        # the output does not hide that (rev-last-1703, S4 8).
        self.assertEqual("disk-full", app.check_outcome(EXIT_APT, "W: /snap/core22/x: Read-only file system\n" + FULL))
        # A full /boot, in what a package's script says: emptying the Trash does not help there.
        self.assertEqual(FAILED, app.check_outcome(EXIT_APT, "cp: error writing '/boot/initrd.img-6.8.0-90-generic': "
                                                             "No space left on device\nError: Failed to update"))
        # apt cannot save the PPA's list either, and says so as a failed download.
        self.assertEqual("disk-full", app.check_outcome(EXIT_APT, UNREACHABLE_OUTPUT + "\n" + FULL))
        text = " ".join(ui.check_failed_texts("disk-full", can_ask_for_help=True))
        self.assertIn("drive is full", text)
        self.assertIn("Try again", text)
        self.assertNotIn("error", text)

    def test_exit_codes_and_output_tell_what_happened(self) -> None:
        self.assertEqual(CHECKED, app.check_outcome(0, "No CaramOS OTA updates are available."))
        self.assertEqual(CANCELLED, app.check_outcome(126, ""))
        self.assertEqual(CANCELLED, app.check_outcome(127, ""))
        self.assertEqual(BUSY, app.check_outcome(EXIT_LOCK, "Another caramos-ota is running"))
        # Ticket H-1272: Mint's Update Manager held APT's lock; up to 1.5.4.10 the check said it met an error.
        self.assertEqual(APT_BUSY, app.check_outcome(EXIT_APT_BUSY, "Error: Another program is installing"))
        self.assertEqual(APT_BUSY, app.upgrade_outcome(EXIT_APT_BUSY))
        self.assertEqual(BUSY, app.upgrade_outcome(EXIT_LOCK))
        self.assertEqual("Waiting for another program that is installing software…",
                         app.stage_for_line("Waiting for another program that is installing software..."))
        self.assertEqual(OFFLINE, app.check_outcome(EXIT_APT, UNREACHABLE_OUTPUT))
        # What an older updater prints, from apt-get, after the check installed nothing new.
        self.assertEqual(OFFLINE, app.check_outcome(EXIT_APT, "E: Failed to fetch https://ppa.launchpadcontent.net/"
                                                    "vietnamlinuxfamily/caram-os/ubuntu/dists/noble/InRelease  "
                                                    "Temporary failure resolving 'ppa.launchpadcontent.net'"))
        self.assertEqual(FAILED, app.check_outcome(EXIT_APT, "Error: Failed to update caramos-ota before checking"))

    def test_run_check_uses_the_helper_through_pkexec_with_no_arguments(self) -> None:
        process = mock.Mock(returncode=0)
        process.communicate.return_value = ("No CaramOS OTA updates are available.\n", None)
        with mock.patch.object(app, "engine_version", return_value="1"), \
                mock.patch.object(app.subprocess, "Popen", return_value=process) as popen:
            self.assertEqual((CHECKED, "No CaramOS OTA updates are available."), app.run_check())
        self.assertEqual(["pkexec", CHECK_HELPER], popen.call_args.args[0])

    def looked_at(self, versions: list[str], seconds: list[float]) -> tuple[mock.Mock, mock.Mock]:
        """run_check() with a check that ends after the looks: the version of caramos-ota before it and at each look, and
        the clock at its start and at each look."""

        process, slow = mock.Mock(returncode=0), mock.Mock()
        waits = [subprocess.TimeoutExpired(["pkexec"], app.INSTALL_LOOK_SECONDS)] * (len(seconds) - 1)
        process.communicate.side_effect = [*waits, ("All done.\n", None)]
        with mock.patch.object(app.subprocess, "Popen", return_value=process), \
                mock.patch.object(app, "engine_version", side_effect=versions), \
                mock.patch.object(app, "now", side_effect=seconds):
            self.assertEqual((CHECKED, "All done."), app.run_check(slow))
        process.kill.assert_not_called()   # root's process: stopping it halfway could leave a package half installed
        return process, slow

    def test_a_check_that_takes_long_is_waited_for(self) -> None:
        """It goes on as root, whatever this window does (R12): say so once, then find its end."""

        process, slow = self.looked_at(["1", "1"], [0, 5, app.CHECK_TIMEOUT_SECONDS])
        slow.assert_called_once_with()
        self.assertEqual([mock.call(timeout=app.INSTALL_LOOK_SECONDS)] * 2 + [mock.call(timeout=None)],
                         process.communicate.mock_calls)

    def test_a_check_that_installs_says_so_once(self) -> None:
        """26/12/2026: "a few seconds" stood there for four minutes while the packages of the desktop went in. The helper
        gives its output only at the end, so the installed version is asked."""

        process, slow = self.looked_at(["2.0.0~test3", "2.0.0~test3", "2.0.0~test4"], [0, 5, 10])
        slow.assert_called_once_with()
        self.assertEqual(mock.call(timeout=None), process.communicate.mock_calls[-1])
        _process, slow = self.looked_at(["1", "1", "1"], [0, 5, 10])
        slow.assert_not_called()

    def test_no_check_on_a_live_usb_or_a_frozen_system_drive(self) -> None:
        auto = app.system_auto_update
        with mock.patch.object(auto, "live_session", return_value=False), \
                mock.patch.object(auto, "overlay_root", return_value=False):
            self.assertTrue(app.check_first())
        with mock.patch.object(auto, "live_session", return_value=True), \
                mock.patch.object(auto, "overlay_root", return_value=False):
            self.assertFalse(app.check_first())
        with mock.patch.object(auto, "live_session", return_value=False), \
                mock.patch.object(auto, "overlay_root", return_value=True):
            self.assertFalse(app.check_first())


class SourceIsOffTests(unittest.TestCase):
    def test_a_source_that_only_root_can_read_is_not_off(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            files = Path(folder, "sources.list.d")
            files.mkdir()
            source = files / "caramos-ppa.sources"
            source.write_text("Types: deb\n", encoding="utf-8")
            with mock.patch("caramos_ota.repo.SOURCES_DIR", files), \
                    mock.patch("caramos_ota.repo.SOURCES_LIST", Path(folder, "sources.list")), \
                    mock.patch("caramos_ota.handover.source_state", return_value="missing"), \
                    mock.patch("os.access", side_effect=lambda path, _mode: Path(path) != source) as access:
                self.assertFalse(app.auto_update_ui.source_is_off())
                access.side_effect = None
                self.assertTrue(app.auto_update_ui.source_is_off())


class CheckingControllerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.stack = FakeStack()
        self.window = mock.Mock()
        self.glib = FakeGLib()
        FakeThread.started = []
        patches = [
            mock.patch.object(app, "build_update_window", return_value=(self.window, self.stack)),
            mock.patch.object(app, "build_update_page", side_effect=lambda *a, **k: FakePage("info")),
            mock.patch.object(app, "build_progress_page",
                              side_effect=lambda *a, **k: (FakePage("progress"), mock.Mock(), mock.Mock(), mock.Mock())),
            mock.patch.object(app, "build_no_update_page", side_effect=lambda *a, **k: FakePage("no-update")),
            mock.patch.object(app, "build_checking_page", side_effect=lambda *a, **k: FakePage("checking")),
            mock.patch.object(app, "build_still_installing_page",
                              side_effect=lambda *a, **k: FakePage("still-installing")),
            mock.patch.object(app, "build_busy_page", side_effect=lambda *a, **k: FakePage("busy")),
            mock.patch.object(app, "build_check_failed_page", side_effect=self.failed_page),
            mock.patch.object(app.threading, "Thread", FakeThread),
            mock.patch.object(app.system_auto_update, "apt_busy", return_value=False),
            mock.patch.object(app.auto_update_ui, "enabled", return_value=True),
            mock.patch.object(app.auto_update_ui, "waiting_reason", return_value=""),
            mock.patch.object(app.auto_update_ui, "source_is_off", return_value=False, create=True),
            mock.patch.object(app, "build_source_off_page", side_effect=lambda *a, **k: FakePage("source-off"),
                              create=True),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.failed_calls = []

    def failed_page(self, outcome, detail, on_close, on_help=None, on_retry=None):
        self.failed_calls.append((outcome, detail, on_help, on_retry))
        return FakePage("check-failed")

    def controller(self):
        controller = app.UpdateWindowController(mock.Mock(), self.glib, None, {"current_version": "1.3.3"}, check=True)
        controller.show()
        return controller

    def test_opened_by_hand_it_checks_before_saying_anything(self) -> None:
        controller = self.controller()
        self.assertEqual("checking", self.stack.visible)
        self.assertEqual([controller._do_check], FakeThread.started)
        self.assertNotIn("no-update", self.stack.children)

    def test_the_check_runs_in_its_thread_and_reports_on_the_gtk_thread(self) -> None:
        controller = self.controller()
        with mock.patch.object(app, "run_check", return_value=(CHECKED, "")), \
                mock.patch.object(app, "engine_version", side_effect=["1.5.1-0caramos1", "1.5.1-0caramos1"]):
            controller._do_check()
        self.assertEqual([(controller.on_check_done, (CHECKED, "", False))], self.glib.idle)

    def test_a_long_check_says_it_is_still_installing_and_then_how_it_ended(self) -> None:
        controller = self.controller()

        def run_check(on_slow):
            on_slow()
            return CHECKED, ""

        with mock.patch.object(app, "run_check", side_effect=run_check), \
                mock.patch.object(app, "engine_version", return_value="1.7.0.1-0caramos1"):
            controller._do_check()
        (slow, nothing), (done, result) = self.glib.idle
        self.assertFalse(slow(*nothing))
        self.assertEqual("still-installing", self.stack.visible)
        self.assertTrue(controller.checking)
        with mock.patch.object(app, "resolve_available_update_now", return_value=(None, {})):
            done(*result)
        self.assertEqual("no-update", self.stack.visible)

    def test_an_old_answer_is_asked_for_anew(self) -> None:
        """The window stood open for days and said "up to date" when it was opened again from the menu."""

        clock = mock.Mock(return_value=1000.0)
        with mock.patch.object(app, "now", clock):
            controller = self.controller()
            controller.look_again()   # checking still: nothing starts beside it
            self.assertEqual(1, FakeThread.started.count(controller._do_check))
            with mock.patch.object(app, "resolve_available_update_now", return_value=(None, {})):
                controller.on_check_done(CHECKED, "")
            self.assertEqual("no-update", self.stack.visible)
            clock.return_value += app.OLD_ANSWER_SECONDS - 1
            controller.look_again()
            self.assertEqual("no-update", self.stack.visible)
            clock.return_value += 1
            with mock.patch.object(app, "check_first", return_value=False):   # a live USB, a frozen system drive
                controller.look_again()
            self.assertEqual("no-update", self.stack.visible)
            with mock.patch.object(app, "check_first", return_value=True):
                controller.look_again()
        self.assertEqual("checking", self.stack.visible)
        self.assertEqual(2, FakeThread.started.count(controller._do_check))

    def test_another_update_is_waited_for(self) -> None:
        """The window opened again, or by a second person, while the check of the first one goes on as root: it says so,
        and finds the end by itself."""

        controller = self.controller()
        lock = iter((True, True, False, False))
        with mock.patch.object(app, "run_check", side_effect=[(BUSY, ""), (BUSY, ""), (CHECKED, "")]) as run_check, \
                mock.patch.object(app.time, "sleep") as sleep, \
                mock.patch.object(app.system_auto_update, "ota_busy", side_effect=lambda: next(lock)), \
                mock.patch.object(app, "engine_version", side_effect=["1.7.0-0caramos1", "1.7.0.1-0caramos1"]):
            controller._do_check()
        self.assertEqual(3, run_check.call_count, "only when the lock was free")
        self.assertEqual([mock.call(app.BUSY_SECONDS)] * 4, sleep.mock_calls)
        (busy, nothing), (done, result) = self.glib.idle
        self.assertFalse(busy(*nothing))
        self.assertEqual("busy", self.stack.visible)
        self.assertTrue(controller.checking)
        self.assertEqual((CHECKED, "", True), result, "the other one may have brought a newer updater")
        self.assertEqual(controller.on_check_done, done)

    def test_the_daily_system_update_is_named_while_the_check_waits_for_it(self) -> None:
        """Ubuntu's fixes were being installed: the window said "Checking for updates…, a few seconds" for three minutes."""

        controller = self.controller()
        with mock.patch.object(app, "run_check", return_value=(CHECKED, "")), \
                mock.patch.object(app.system_auto_update, "apt_busy", return_value=True), \
                mock.patch.object(app, "engine_version", return_value="1.7.0.4-0caramos1"):
            controller._do_check()
        (busy, nothing), (done, _result) = self.glib.idle
        self.assertFalse(busy(*nothing))
        self.assertEqual("busy", self.stack.visible)
        self.assertEqual(controller.on_check_done, done)

    def test_nothing_new_after_the_check_says_up_to_date(self) -> None:
        controller = self.controller()
        with mock.patch.object(app, "resolve_available_update_now", return_value=(None, {"current_version": "1.5.1"})):
            controller.on_check_done(CHECKED, "No CaramOS OTA updates are available.")
        self.assertEqual("no-update", self.stack.visible)
        self.assertFalse(controller.checking)

    def test_a_held_caramos_ota_is_not_up_to_date(self) -> None:
        """Somebody held caramos-ota (a school lab before its exams) and a newer one is there: the window says so."""

        for waits, held in ((("1.7.0.2", "held"), "1.7.0.2"), (("1.7.0.2", "rollout"), ""), (None, "")):
            with self.subTest(waits=waits):
                controller = self.controller()
                with mock.patch.object(app, "resolve_available_update_now", return_value=(None, {})), \
                        mock.patch.object(app.auto_update_ui.rollout, "waiting", return_value=waits):
                    controller.on_check_done(CHECKED, "")
                self.assertEqual("no-update", self.stack.visible)
                self.assertEqual(held, app.build_no_update_page.call_args.kwargs["held"])

    def test_the_words_of_a_held_caramos_ota(self) -> None:
        title, text = ui.held_texts("1.7.0.2")
        self.assertEqual("CaramOS 1.7.0.2 cannot install yet", title)
        self.assertIn("caramos-ota is locked to its current version", text)
        self.assertEqual("sudo apt-mark unhold caramos-ota", ui.unhold_command("caramos-ota"))

    def test_a_source_that_is_off_is_never_up_to_date(self) -> None:
        # Switched off (Enabled: no), apt answers well and finds nothing; without the file the check ends with 4.
        for outcome, output in ((CHECKED, "No CaramOS OTA updates are available."),
                                (FAILED, "Error: CaramOS repository not found.")):
            with self.subTest(outcome=outcome):
                controller = self.controller()
                with mock.patch.object(app, "resolve_available_update_now", return_value=(None, {})), \
                        mock.patch.object(app.auto_update_ui, "source_is_off", return_value=True, create=True):
                    controller.on_check_done(outcome, output)
                self.assertEqual("source-off", self.stack.visible)
                self.assertEqual([], self.failed_calls)

    def test_the_source_that_is_on_again_is_asked_at_once(self) -> None:
        """The heading stayed "Could not check for updates" over the words that the source is on again."""
        for outcome, page in ((ppa_source.CHECKING, "checking"), (ppa_source.LATER, "checking"), (CANCELLED, "source-off")):
            with self.subTest(outcome=outcome):
                controller, finish = self.controller(), mock.Mock()
                with mock.patch.object(app, "resolve_available_update_now", return_value=(None, {})), \
                        mock.patch.object(app.auto_update_ui, "source_is_off", return_value=True, create=True):
                    controller.on_check_done(CHECKED, "")
                turn_on = app.build_source_off_page.call_args.args[1]
                with mock.patch.object(controller, "enable_source", side_effect=lambda done: done(outcome)):
                    turn_on(finish)
                self.assertEqual(page, self.stack.visible)
                self.assertEqual([mock.call(CANCELLED)] if page == "source-off" else [], finish.mock_calls)

    def test_a_full_drive_offers_try_again_and_no_help(self) -> None:
        controller = self.controller()
        with mock.patch.object(app.problem, "help_available", return_value=True):
            controller.on_check_done(app.check_outcome(EXIT_APT, FULL), FULL)
        outcome, _detail, on_help, on_retry = self.failed_calls[-1]
        self.assertEqual("disk-full", outcome)
        self.assertIsNone(on_help)
        self.assertEqual(controller.start_check, on_retry)

    def test_an_update_found_by_the_check_is_offered(self) -> None:
        controller = self.controller()
        update = {"release": "1.5.1", "packages": [{"name": "x"}]}
        with mock.patch.object(app, "resolve_available_update_now", return_value=(update, {})):
            controller.on_check_done(CHECKED, "")
        self.assertEqual("info", self.stack.visible)
        self.assertIn("progress", self.stack.children)
        self.assertIs(update, controller.update_info)
        self.assertIsNotNone(controller.progress_bar)

    def test_a_newer_updater_opens_the_window_again_with_its_code(self) -> None:
        controller = self.controller()
        with mock.patch.object(app.os, "execv") as execv:
            with mock.patch.object(app, "resolve_available_update_now", return_value=(None, {})):
                controller.on_check_done(CHECKED, "", engine_updated=True)
        execv.assert_called_once_with(app.NOTIFIER, [app.NOTIFIER, "--after-check"])

    def test_could_not_reach_the_server_says_so_with_try_again_and_help(self) -> None:
        controller = self.controller()
        with mock.patch.object(app.problem, "help_available", return_value=True):
            controller.on_check_done(OFFLINE, UNREACHABLE_OUTPUT)
        self.assertEqual("check-failed", self.stack.visible)
        outcome, detail, on_help, on_retry = self.failed_calls[-1]
        self.assertEqual((OFFLINE, UNREACHABLE_OUTPUT), (outcome, detail))
        self.assertIsNotNone(on_help)
        self.assertEqual(controller.start_check, on_retry)
        self.assertNotIn("no-update", self.stack.children)

    def test_try_again_checks_again_in_the_same_window(self) -> None:
        controller = self.controller()
        controller.on_check_done(APT_BUSY, "")
        controller.start_check()
        self.assertEqual("checking", self.stack.visible)
        self.assertEqual(2, len(FakeThread.started))

    def test_another_program_installing_offers_try_again_and_no_help(self) -> None:
        controller = self.controller()
        with mock.patch.object(app.problem, "help_available", return_value=True):
            controller.on_check_done(APT_BUSY, "Error: Another program is installing or updating software.")
        self.assertEqual("check-failed", self.stack.visible)
        outcome, _detail, on_help, on_retry = self.failed_calls[-1]
        self.assertEqual(APT_BUSY, outcome)
        self.assertIsNone(on_help)   # nothing went wrong: no log to VNLF
        self.assertEqual(controller.start_check, on_retry)

    def test_the_window_can_be_closed_while_it_checks(self) -> None:
        controller = app.UpdateWindowController(mock.Mock(), self.glib, None, {}, check=True)
        self.assertFalse(controller.close())
        self.glib.loop.quit.assert_called_once()

    def test_ask_for_help_sends_the_check_log(self) -> None:
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": home}), \
                mock.patch.object(problem.subprocess, "Popen") as popen:
            self.assertTrue(problem.ask_for_help(UNREACHABLE_OUTPUT, None, checking=True))
            log = Path(home, "caramos-ota", "update-failure.log").read_text(encoding="utf-8")
        self.assertIn("checking for updates failed", log)
        self.assertIn("== Output of caramos-ota --check ==", log)
        self.assertIn("Could not reach the CaramOS update server", log)
        command = popen.call_args.args[0]
        self.assertEqual("The Update Center could not check for updates.", command[command.index("--message") + 1])


class MainTests(unittest.TestCase):
    def run_main(self, argv, *, local_update=None, can_check=True, open_already=False):
        with mock.patch.object(app, "has_display", return_value=True), \
                mock.patch.object(app.one_window, "raise_open_window", return_value=open_already) as self.raised, \
                mock.patch.object(app.one_window, "answer_for") as self.answers, \
                mock.patch.object(app, "import_gtk", return_value=(mock.Mock(), object(), mock.Mock())), \
                mock.patch.object(app, "read_available_update", return_value=None), \
                mock.patch.object(app, "read_no_update_status", return_value={}), \
                mock.patch.object(app, "resolve_available_update_now", return_value=(local_update, {})), \
                mock.patch.object(app, "check_first", return_value=can_check), \
                mock.patch.object(app.auto_update_ui, "at_login", return_value=None), \
                mock.patch.object(app, "UpdateWindowController") as controller:
            app.main(argv)
        return controller

    def test_opened_by_hand_it_checks(self) -> None:
        controller = self.run_main([])
        self.assertTrue(controller.call_args.kwargs["check"])

    def test_a_change_already_installed_is_shown_at_once(self) -> None:
        update = {"release": "1.5.1", "packages": [{"name": "x"}]}
        controller = self.run_main([], local_update=update)
        self.assertIs(update, controller.call_args.args[2])

    def test_no_second_check_after_the_window_opened_itself_again(self) -> None:
        controller = self.run_main(["--after-check"])
        self.assertFalse(controller.call_args.kwargs["check"])

    def test_no_check_where_an_update_cannot_stay(self) -> None:
        controller = self.run_main([], can_check=False)
        self.assertFalse(controller.call_args.kwargs["check"])

    def test_opened_again_it_raises_the_window_that_is_open(self) -> None:
        """A second window opened beside the first, and one of them then waited for the other's check."""
        self.run_main([], open_already=True).assert_not_called()
        controller = self.run_main([])
        self.answers.assert_called_once_with(controller.return_value.window, controller.return_value.look_again)
        # Start raises an open window itself: the program hears only that its window is the active one.
        window, look_again = controller.return_value.window, controller.return_value.look_again
        name, changed = window.connect.call_args.args
        self.assertEqual("notify::is-active", name)
        for active in (False, True):
            changed(mock.Mock(**{"is_active.return_value": active}), None)
            self.assertEqual(int(active), look_again.call_count)
        # What was asked for by name has its own page; the window that opened itself again is the open one.
        for argv in (["--after-check"], ["--show-auto-update"]):
            with mock.patch.object(app.auto_update_ui.auto_update, "read_result", return_value=None):
                self.run_main(argv, open_already=True).assert_called_once()
            self.raised.assert_not_called()

    def test_autostart_never_checks(self) -> None:
        controller = self.run_main(["--autostart"])
        controller.assert_not_called()


class TextTests(unittest.TestCase):
    def test_each_failure_says_what_to_do(self) -> None:
        title, text = ui.check_failed_texts(OFFLINE, can_ask_for_help=True)
        self.assertEqual("Could not check for updates", title)
        self.assertIn("could not reach the CaramOS update server", text)
        self.assertIn("Try again", text)
        self.assertIn("company network", text)
        title, text = ui.check_failed_texts(APT_BUSY, can_ask_for_help=False)
        self.assertEqual("Another program is installing software", title)
        self.assertIn("Try again", text)
        self.assertNotIn("error", text)
        title, text = ui.result_texts(APT_BUSY, None, can_ask_for_help=False)
        self.assertEqual("Another program is installing software", title)
        self.assertIn("Try again", text)
        self.assertIn("administrator", ui.check_failed_texts(CANCELLED, can_ask_for_help=False)[1])
        self.assertIn("Ask for help", ui.check_failed_texts(FAILED, can_ask_for_help=True)[1])
        self.assertNotIn("Ask for help", ui.check_failed_texts(FAILED, can_ask_for_help=False)[1])
        # Never "up to date" when it could not check.
        for outcome in (OFFLINE, APT_BUSY, CANCELLED, FAILED):
            self.assertNotIn("up to date", " ".join(ui.check_failed_texts(outcome, can_ask_for_help=True)))


class HelperTests(unittest.TestCase):
    def load_helper(self, ota_command: str):
        loader = importlib.machinery.SourceFileLoader("caramos_ota_check_helper", str(HELPER))
        spec = importlib.util.spec_from_loader("caramos_ota_check_helper", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        module.OTA_COMMAND = ota_command
        return module

    def fake_ota(self, folder: str, script: str) -> str:
        path = Path(folder, "caramos-ota")
        path.write_text("#!/bin/sh\n" + script, encoding="utf-8")
        path.chmod(0o755)
        return str(path)

    def test_it_runs_the_check_and_passes_on_its_output_and_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            helper = self.load_helper(self.fake_ota(folder, 'echo "args: $*"; echo "to stderr" >&2; exit 5\n'))
            with redirect_stdout(io.StringIO()) as out:
                code = helper.main([])
        self.assertEqual(5, code)
        self.assertEqual("args: --check\nto stderr\n", out.getvalue())

    def test_it_takes_no_arguments(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            helper = self.load_helper(self.fake_ota(folder, "touch \"$0.ran\"\n"))
            with mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(2, helper.main(["--upgrade", "--yes"]))
            self.assertFalse(Path(folder, "caramos-ota.ran").exists())

    def test_nothing_reaches_a_closed_window_until_the_check_has_finished(self) -> None:
        # The check's own output goes to a file in memory, never to the pipe of the window: apt-get and dpkg writing to a
        # pipe nobody reads would be killed halfway.
        source = HELPER.read_text(encoding="utf-8")
        self.assertIn("stdout=output", source)
        self.assertIn("memfd_create", source)

    def test_the_helper_needs_no_room_on_the_drive(self) -> None:
        """On a full drive it ended before the check began, and the window could not name the reason."""

        with tempfile.TemporaryDirectory() as folder:
            helper = self.load_helper(self.fake_ota(folder, 'echo "Error: The drive is full."; exit 5\n'))
            full = FileNotFoundError(2, "No usable temporary directory found in ['/tmp', '/var/tmp', '/usr/tmp', '/']")
            with mock.patch.object(tempfile, "_get_default_tempdir", side_effect=full), \
                    mock.patch.object(tempfile, "tempdir", None), \
                    redirect_stdout(io.StringIO()) as out:
                self.assertEqual(5, helper.main([]))
        self.assertEqual("Error: The drive is full.\n", out.getvalue())

    def test_the_helper_is_executable_and_installed(self) -> None:
        self.assertTrue(HELPER.stat().st_mode & stat.S_IXUSR)
        self.assertEqual("#!/usr/bin/python3 -I", HELPER.read_text(encoding="utf-8").splitlines()[0])
        self.assertIn("usr/share/caramos-ota/check usr/share/caramos-ota/", INSTALL.read_text(encoding="utf-8").splitlines())


class PolicyAndUnitTests(unittest.TestCase):
    def test_checking_needs_no_password_for_the_person_at_the_computer_only(self) -> None:
        actions = {action.get("id"): action for action in ET.parse(POLICY).getroot().iter("action")}
        action = actions["net.vietnamlinuxfamily.caramos-ota.check"]
        defaults = {child.tag: child.text for child in action.find("defaults")}
        self.assertEqual({"allow_any": "no", "allow_inactive": "no", "allow_active": "yes"}, defaults)
        annotations = {item.get("key"): item.text for item in action.iter("annotate")}
        self.assertEqual(CHECK_HELPER, annotations["org.freedesktop.policykit.exec.path"])
        # Installing the update still needs an administrator.
        upgrade = {child.tag: child.text for child in actions["net.vietnamlinuxfamily.caramos-ota.upgrade"].find("defaults")}
        self.assertEqual("auth_admin", upgrade["allow_active"])

    def test_a_failed_daily_check_runs_again_an_hour_later(self) -> None:
        service = CHECK_SERVICE.read_text(encoding="utf-8")
        self.assertRegex(service, re.compile(r"^Type=oneshot$", re.M))
        self.assertRegex(service, re.compile(r"^Restart=on-failure$", re.M))
        self.assertRegex(service, re.compile(r"^RestartSec=1h$", re.M))
        self.assertRegex(service, re.compile(r"^RestartPreventExitStatus=2 3$", re.M))
        self.assertRegex(service, re.compile(r"^OnSuccess=caramos-ota-auto-update.service$", re.M))


if __name__ == "__main__":
    unittest.main()
