"""The notes of the version that runs: a new installation and a computer that was updated in the night are never offered that
version, so its notes could be read nowhere in the Update Center (27 December 2026)."""

from __future__ import annotations

import unittest
from unittest import mock

from caramos_ota import manifest
from caramos_ota_notifier import app, state
from test_notifier_controller import FakeStack, FakeWindow

HISTORY = (("2.0.1", "Mới hơn", "Newer", ("Chưa có ở đây.",), ("Not here yet.",)),
           ("2.0.0", "Nền mới", "A new base", ("Một.", "Hai."), ("One.", "Two.")),
           ("1.7.0.3", "Cũ", "Old", ("Trước đó.",), ("Before.",)))


class Stack(FakeStack):
    def get_visible_child_name(self) -> str | None:
        return self.visible


class WhatsNewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(mock.patch.object(manifest, "RELEASE_HISTORY", HISTORY))

    def controller(self, version: str = "2.0.0", **more):
        self.stack = Stack()
        for name, value in (("build_update_window", mock.Mock(return_value=(FakeWindow(), self.stack))),
                            ("build_no_update_page", mock.Mock(side_effect=lambda *_a, **_k: object())),
                            ("build_whats_new_page", mock.Mock(side_effect=lambda *_a, **_k: object()))):
            self.enterContext(mock.patch.object(app, name, value))
        self.enterContext(mock.patch.object(app.way_back, "words", return_value=None))
        self.enterContext(mock.patch.object(app.auto_update_ui, "held_release", return_value=""))
        self.enterContext(mock.patch.object(app.UpdateWindowController, "auto_update_switch", return_value=None))
        self.enterContext(mock.patch.object(app.UpdateWindowController, "_ask_for_offer"))
        self.status = {"current_version": version}
        return app.UpdateWindowController(mock.Mock(), mock.Mock(), None, self.status, **more)

    def test_only_the_version_that_runs_in_the_language_of_the_person(self) -> None:
        for vietnamese, wanted in ((True, ("Nền mới", "Một.\nHai.")), (False, ("A new base", "One.\nTwo."))):
            with mock.patch.object(state, "prefers_vietnamese", return_value=vietnamese), \
                    mock.patch.object(state, "localized", lambda entry, key, vi=vietnamese: entry[key if vi else f"{key}_en"]):
                self.assertEqual([wanted], state.running_version_rows("2.0.0"))
        for version in ("2.0.2", "1.7.0", "", "Unknown", "2.0 beta"):
            self.assertEqual([], state.running_version_rows(version), version)

    def test_no_dpkg_for_the_button(self) -> None:
        """The page is built in GTK's thread: 90 times dpkg held the window up on an old computer."""
        with mock.patch.object(manifest, "version_lt", side_effect=AssertionError("started dpkg")):
            self.assertEqual(1, len(state.running_version_rows("2.0.0")))

    def test_no_button_without_notes(self) -> None:
        self.controller("2.0.2")
        self.assertNotIn("on_whats_new", app.build_no_update_page.call_args.kwargs)

    def test_the_button_and_the_way_back(self) -> None:
        self.controller()
        app.build_no_update_page.call_args.kwargs["on_whats_new"]()
        self.assertEqual("whats-new", self.stack.get_visible_child_name())
        version, rows = app.build_whats_new_page.call_args.args
        self.assertEqual(("2.0.0", 1), (version, len(rows)))
        app.build_whats_new_page.call_args.kwargs["on_back"]()
        self.assertEqual("no-update", self.stack.get_visible_child_name())

    def test_an_invitation_that_comes_while_the_notes_are_read(self) -> None:
        """It waits on the page behind them: it neither takes the notes away nor gets lost."""
        controller = self.controller()
        controller.show_whats_new(self.status)
        controller.on_offer(self.status, "computer")
        self.assertEqual("whats-new", self.stack.get_visible_child_name())
        self.assertIn("on_upgrade", app.build_no_update_page.call_args.kwargs)
        self.assertIn("on_whats_new", app.build_no_update_page.call_args.kwargs)

    def test_opened_by_another_program(self) -> None:
        """The page after the way up to CaramOS 2 opens the notes alone: Close, and no page to go back to."""
        controller = self.controller(whats_new=True)
        app.build_no_update_page.assert_not_called()
        self.assertEqual({"on_close": controller.close}, app.build_whats_new_page.call_args.kwargs)

    def test_the_option(self) -> None:
        """Without notes the Update Center opens as usual, also when one is open already."""
        gtk = (mock.Mock(), mock.Mock(), mock.Mock())
        for version, alone in (("2.0.0", True), ("2.0.2", False)):
            with self.subTest(version=version), mock.patch.object(app, "has_display", return_value=True), \
                    mock.patch.object(app, "read_no_update_status", return_value={"current_version": version}), \
                    mock.patch.object(app, "import_gtk", return_value=gtk), \
                    mock.patch.object(app, "moved_by_mint", return_value=False), \
                    mock.patch.object(app, "waits_for_the_upgrade", return_value=False), \
                    mock.patch.object(app, "UpdateWindowController") as window, mock.patch.object(app, "open_window"), \
                    mock.patch.object(app.one_window, "raise_open_window", return_value=True) as raised:
                self.assertEqual(0, app.main(["--whats-new"]))
                self.assertEqual((alone, not alone), (window.called, raised.called))
                if alone:
                    self.assertTrue(window.call_args.kwargs["whats_new"])


if __name__ == "__main__":
    unittest.main()
