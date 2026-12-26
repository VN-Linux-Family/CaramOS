"""Tests for the SYSTEM_UPDATES setting, caramos-auto-update-helper system on|off, caramos-ota CLI flags, and the
Update Center's "Install system fixes automatically" switch."""

from __future__ import annotations

import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "usr/lib/python3/dist-packages"
for _entry in (DIST, ROOT):
    if _entry.is_dir() and str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

from caramos_ota import auto_update as system_auto_update  # noqa: E402
from caramos_ota import cli, system_update  # noqa: E402
from caramos_ota_notifier import app, auto_update as notifier, ui  # noqa: E402


class SettingTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.conf = self.root / "etc" / "caramos-ota" / "auto-update.conf"
        self.logs: list[str] = []
        self.enterContext(mock.patch.object(system_auto_update, "SETTINGS_FILE", self.conf))
        self.enterContext(mock.patch.object(system_update, "log_info", side_effect=self.logs.append))
        self.enterContext(mock.patch.object(system_auto_update, "log_info", side_effect=self.logs.append, create=True))


class SettingStorageTests(SettingTestCase):
    def test_switch_file_is_dropped_and_default_is_on(self) -> None:
        self.assertFalse(hasattr(system_update, "SWITCH_FILE"))
        self.assertTrue(system_update.is_enabled())
        self.assertTrue(system_auto_update.is_enabled())

    def test_absent_key_in_existing_file_means_yes(self) -> None:
        self.conf.parent.mkdir(parents=True, exist_ok=True)
        self.conf.write_text("# comment\nAUTO_UPDATE=no\n", encoding="utf-8")
        self.assertFalse(system_auto_update.is_enabled())
        self.assertTrue(system_update.is_enabled())

    def test_set_enabled_writes_system_updates_and_preserves_auto_update(self) -> None:
        self.conf.parent.mkdir(parents=True, exist_ok=True)
        self.conf.write_text("# Managed by CaramOS\nAUTO_UPDATE=no\n", encoding="utf-8")

        system_update.set_enabled(False)
        self.assertFalse(system_update.is_enabled())
        self.assertFalse(system_auto_update.is_enabled())
        text = self.conf.read_text(encoding="utf-8")
        self.assertIn("AUTO_UPDATE=no", text)
        self.assertIn("SYSTEM_UPDATES=no", text)
        self.assertEqual(0o644, stat.S_IMODE(self.conf.stat().st_mode))

        # Changing AUTO_UPDATE keeps SYSTEM_UPDATES intact.
        system_auto_update.change_setting(True, "tester")
        self.assertTrue(system_auto_update.is_enabled())
        self.assertFalse(system_update.is_enabled())

        # Turning SYSTEM_UPDATES back on updates the line in place.
        system_update.set_enabled(True)
        self.assertTrue(system_update.is_enabled())
        self.assertTrue(system_auto_update.is_enabled())
        lines = [line for line in self.conf.read_text(encoding="utf-8").splitlines() if line.startswith("SYSTEM_UPDATES=")]
        self.assertEqual(["SYSTEM_UPDATES=yes"], lines)

    def test_parsing_accepts_whitespace_quotes_and_comments(self) -> None:
        self.conf.parent.mkdir(parents=True, exist_ok=True)
        self.conf.write_text('  SYSTEM_UPDATES = "no" \n', encoding="utf-8")
        self.assertFalse(system_update.is_enabled())
        self.conf.write_text("SYSTEM_UPDATES=yes # enabled\n", encoding="utf-8")
        self.assertTrue(system_update.is_enabled())

    def test_skip_reason_names_the_settings_file_when_off(self) -> None:
        system_update.set_enabled(False)
        reason = system_update.skip_reason()
        self.assertIsNotNone(reason)
        self.assertIn("off", reason)
        self.assertIn(str(self.conf), reason)


class HelperTests(SettingTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.enterContext(mock.patch("os.geteuid", return_value=0))
        self.enterContext(mock.patch("caramos_ota.logging_utils.init_log"))
        self.enterContext(mock.patch.object(system_auto_update, "init_log", create=True))

    def test_helper_system_off_and_on(self) -> None:
        self.assertEqual(0, system_auto_update.helper_main(["system", "off"]))
        self.assertFalse(system_update.is_enabled())
        self.assertTrue(system_auto_update.is_enabled())

        self.assertEqual(0, system_auto_update.helper_main(["system", "on"]))
        self.assertTrue(system_update.is_enabled())
        self.assertTrue(system_auto_update.is_enabled())

    def test_helper_caramos_off_and_on_keeps_system_setting(self) -> None:
        self.assertEqual(0, system_auto_update.helper_main(["system", "off"]))
        self.assertEqual(0, system_auto_update.helper_main(["off"]))
        self.assertFalse(system_auto_update.is_enabled())
        self.assertFalse(system_update.is_enabled())

        self.assertEqual(0, system_auto_update.helper_main(["on"]))
        self.assertTrue(system_auto_update.is_enabled())
        self.assertFalse(system_update.is_enabled())

    def test_helper_rejects_bad_arguments(self) -> None:
        for bad in ([], ["system"], ["system", "maybe"], ["other", "on"], ["on", "extra"]):
            with self.subTest(argv=bad), redirect_stderr(io.StringIO()):
                self.assertNotEqual(0, system_auto_update.helper_main(bad))
        self.assertFalse(self.conf.exists())


class CliTests(SettingTestCase):
    def test_cli_system_updates_off_and_on_without_ota_lock(self) -> None:
        with mock.patch("os.geteuid", return_value=0), \
                mock.patch.object(cli, "init_log") as init_log, \
                mock.patch.object(cli, "acquire_lock") as acquire_lock, \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(0, cli.main(["--system-updates", "off"]))
            self.assertFalse(system_update.is_enabled())
            self.assertEqual(0, cli.main(["--system-updates", "on"]))
            self.assertTrue(system_update.is_enabled())
        self.assertEqual(2, init_log.call_count)
        acquire_lock.assert_not_called()
        self.assertIn("off", out.getvalue())
        self.assertIn("on", out.getvalue())

    def test_cli_system_update_runs_one_background_pass(self) -> None:
        with mock.patch("os.geteuid", return_value=0), \
                mock.patch.object(cli, "init_log") as init_log, \
                mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli, "acquire_lock") as acquire_lock, \
                mock.patch.object(cli.system_update, "run", return_value=75) as run:
            self.assertEqual(75, cli.main(["--system-update"]))
        init_log.assert_called_once_with()
        acquire_lock.assert_not_called()
        run.assert_called_once_with()

    def test_cli_actions_are_mutually_exclusive(self) -> None:
        for argv in (["--system-update", "--check"], ["--system-updates", "off", "--auto-update", "off"],
                     ["--system-update", "--system-updates", "on"]):
            with self.subTest(argv=argv), redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    cli.main(argv)
                self.assertEqual(cli.EXIT_ERROR, raised.exception.code)

    def test_cli_requires_root(self) -> None:
        for argv in (["--system-updates", "off"], ["--system-update"]):
            with self.subTest(argv=argv), mock.patch("os.geteuid", return_value=1000), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    cli.main(argv)
                self.assertNotEqual(0, raised.exception.code)


class FakeSwitch:
    def __init__(self, *, active: bool, valign=None) -> None:
        self.active = active
        self.state = active
        self.valign = valign
        self.sensitive = True
        self.accessible = None
        self.callbacks = {}

    def update_property(self, props, values) -> None:
        self.accessible = (props, values)

    def connect(self, signal_name: str, callback) -> None:
        self.callbacks[signal_name] = callback

    def set_active(self, active: bool) -> None:
        self.active = active

    def set_state(self, state: bool) -> None:
        self.state = state

    def set_sensitive(self, sensitive: bool) -> None:
        self.sensitive = sensitive


class FakeActionRow:
    def __init__(self, *, title: str, subtitle: str, subtitle_lines: int = 0) -> None:
        self.title = title
        self.subtitle = subtitle
        self.subtitle_lines = subtitle_lines
        self.suffixes = []
        self.activatable = None

    def add_suffix(self, widget) -> None:
        self.suffixes.append(widget)

    def set_activatable_widget(self, widget) -> None:
        self.activatable = widget


class FakePreferencesGroup:
    def __init__(self) -> None:
        self.rows = []

    def add(self, row) -> None:
        self.rows.append(row)


class UpdateCenterSwitchTests(unittest.TestCase):
    def test_texts(self) -> None:
        self.assertEqual(
            (
                "Install system fixes automatically",
                "Security and bug fixes for Ubuntu, Firefox and the kernel, installed in the background while the "
                "computer is plugged in.",
            ),
            ui.system_update_texts(),
        )

    def test_what_waits_is_said_in_words(self) -> None:
        said = ui.system_waits_text("dkms-does-not-build: evdi/1.14.2+dfsg, virtualbox/7.0.16")
        self.assertIn(": evdi, virtualbox.", said)
        self.assertIn(": NVIDIA 470.", ui.system_waits_text("dkms-no-prebuilt: NVIDIA 470"))
        self.assertNotIn("E: no", ui.system_waits_text("dkms-not-tried: no headers: E: no"))
        self.assertIn("have been tried", ui.system_waits_text("dkms-not-tried: no headers: E: no"))
        self.assertIn("/boot", ui.system_waits_text("no-room-for-kernel: /boot 120"))
        only_kernel = ui.system_waits_text("no-room-for-kernel: / 1084")
        self.assertIn("The new kernel needs about 1200 MB ", only_kernel)
        self.assertIn("Other fixes still install", only_kernel)
        self.assertIn(" 850 MB ", ui.system_waits_text("no-room: / 740"))
        for nothing in ("", "held", "no-room: ", "dkms-does-not-build", "no-room: / x"):
            self.assertEqual("", ui.system_waits_text(nothing), nothing)

    def test_what_waits_stands_under_the_switches(self) -> None:
        texts = []
        gtk = mock.MagicMock()
        for enabled in (True, False):
            model = ui.AutoUpdateSwitch(True, lambda wanted, finish: None, system_enabled=enabled,
                                        system_waits="dkms-does-not-build: evdi/1")
            with mock.patch.object(ui, "_escape", side_effect=lambda text: text), \
                    mock.patch.object(ui, "_label", side_effect=lambda _gtk, text, *_classes: texts.append(text)):
                ui._auto_update_list(gtk, mock.MagicMock(), model)
        self.assertEqual([ui.system_waits_text("dkms-does-not-build: evdi/1")], texts)

    def test_notifier_change_system_goes_through_pkexec(self) -> None:
        with mock.patch.object(notifier.subprocess, "run") as run, \
                mock.patch.object(notifier.system_update, "is_enabled", return_value=False):
            self.assertFalse(notifier.change_system(False))
        self.assertEqual(["pkexec", system_auto_update.HELPER, "system", "off"], run.call_args.args[0])

        with mock.patch.object(notifier.subprocess, "run") as run, \
                mock.patch.object(notifier.system_update, "is_enabled", return_value=True):
            self.assertTrue(notifier.change_system(True))
        self.assertEqual(["pkexec", system_auto_update.HELPER, "system", "on"], run.call_args.args[0])

        with mock.patch.object(notifier.subprocess, "run", side_effect=subprocess.TimeoutExpired("pkexec", 300)), \
                mock.patch.object(notifier.system_update, "is_enabled", return_value=True):
            self.assertTrue(notifier.change_system(False))

    def test_second_switch_row_sits_right_under_automatic_updates_and_toggles(self) -> None:
        fake_gtk = SimpleNamespace(
            Switch=FakeSwitch,
            Align=SimpleNamespace(CENTER="center"),
            AccessibleProperty=SimpleNamespace(LABEL="label"),
        )
        fake_adw = SimpleNamespace(ActionRow=FakeActionRow, PreferencesGroup=FakePreferencesGroup)
        toggled = []
        model = ui.AutoUpdateSwitch(
            enabled=True,
            on_toggle=lambda wanted, finish: toggled.append(("caramos", wanted, finish)),
            system_enabled=True,
            on_system_toggle=lambda wanted, finish: toggled.append(("system", wanted, finish)),
        )
        with mock.patch.object(ui, "_escape", side_effect=lambda text: text):
            group = ui._auto_update_list(fake_gtk, fake_adw, model)

        self.assertEqual(2, len(group.rows))
        self.assertEqual("Automatic updates", group.rows[0].title)
        self.assertEqual("Install system fixes automatically", group.rows[1].title)

        sys_switch = group.rows[1].suffixes[0]
        self.assertTrue(sys_switch.active)
        self.assertTrue(sys_switch.callbacks["state-set"](sys_switch, False))
        self.assertFalse(sys_switch.sensitive)
        kind, wanted, finish = toggled[-1]
        self.assertEqual(("system", False), (kind, wanted))

        # Password cancelled: actual remains True, switch snaps back.
        self.assertFalse(finish(True))
        self.assertTrue(sys_switch.sensitive)
        self.assertTrue(sys_switch.active)
        self.assertTrue(model.system_enabled)

        # Password accepted: actual becomes False.
        self.assertTrue(sys_switch.callbacks["state-set"](sys_switch, False))
        _kind, _wanted, finish = toggled[-1]
        self.assertFalse(finish(False))
        self.assertFalse(sys_switch.active)
        self.assertFalse(model.system_enabled)

    def test_controller_passes_both_switches_to_every_page_and_toggles_in_a_thread(self) -> None:
        stack = SimpleNamespace(
            children={},
            visible=None,
            add_named=lambda child, name: None,
            set_visible_child_name=lambda name: None,
            get_child_by_name=lambda name: None,
            remove=lambda child: None,
        )
        with mock.patch.object(app, "build_update_window", return_value=(mock.Mock(), stack)), \
                mock.patch.object(app, "build_update_page", return_value="info") as update_page, \
                mock.patch.object(app, "build_progress_page", return_value=("progress", mock.Mock(), mock.Mock(), mock.Mock())), \
                mock.patch.object(app, "build_no_update_page", return_value="no-update") as no_update_page, \
                mock.patch.object(app, "build_auto_updated_page", return_value="auto-updated") as auto_updated_page, \
                mock.patch.object(app.auto_update_ui, "enabled", return_value=True), \
                mock.patch.object(app.auto_update_ui, "system_enabled", return_value=False), \
                mock.patch.object(app.auto_update_ui, "waiting_reason", return_value=""), \
                mock.patch.object(app.UpdateWindowController, "_ask_for_offer") as ask_for_offer:
            # The page without an update asks about the invitation in a thread of its own. Unpatched, that thread read
            # this computer and asked the site, and was still at it when the test ended: under load the interpreter
            # then crashed on its way out (status 139 after "OK"), now and then.
            c1 = app.UpdateWindowController(mock.Mock(), mock.Mock(), None, {"current_version": "1.5.4"})
            sw1 = no_update_page.call_args.kwargs["auto_update"]
            self.assertEqual((True, False, c1.toggle_system_update), (sw1.enabled, sw1.system_enabled, sw1.on_system_toggle))

            c2 = app.UpdateWindowController(mock.Mock(), mock.Mock(), {"release": "1.5.5"}, {"current_version": "1.5.4"})
            sw2 = update_page.call_args.kwargs["auto_update"]
            self.assertEqual((True, False, c2.toggle_system_update), (sw2.enabled, sw2.system_enabled, sw2.on_system_toggle))

            c3 = app.UpdateWindowController(mock.Mock(), mock.Mock(), None, {}, auto_result={"outcome": "done"})
            sw3 = auto_updated_page.call_args.kwargs["auto_update"]
            self.assertEqual((True, False, c3.toggle_system_update), (sw3.enabled, sw3.system_enabled, sw3.on_system_toggle))

            finished = []
            with mock.patch.object(app.threading, "Thread") as thread, \
                    mock.patch.object(app.auto_update_ui, "change_system", return_value=True) as change_system:
                c1.toggle_system_update(True, finished.append)
                thread.call_args.kwargs["target"]()
            change_system.assert_called_once_with(True)
            c1.GLib.idle_add.assert_called_once_with(finished.append, True)
        ask_for_offer.assert_called_once()   # c1 showed the page without an update


if __name__ == "__main__":
    unittest.main()
