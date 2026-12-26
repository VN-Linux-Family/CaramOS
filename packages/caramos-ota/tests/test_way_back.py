"""The row of the way back in the Update Center: there only as long as the copy is."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_notifier import app, ui, way_back
from gtk4_alone import gtk4
from test_notifier_controller import FakeStack, FakeWindow


class WordsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="way-back-")))

    def test_only_while_the_copy_is_there(self) -> None:
        """And in the words of caramos-upgrade."""
        copy, answers = self.tmp / "before-2.0", []

        def run(argv, **_more):
            self.assertEqual(argv[1:], ["--state"])
            if isinstance(answers[0], Exception):
                raise answers[0]
            return mock.Mock(stdout=answers[0])

        with mock.patch.object(way_back, "COPY", copy):
            self.assertIsNone(way_back.words(run))
            copy.mkdir()
            for answer, wanted in (('{"kind": "copy", "title": "Back", "until": "30 days"}', ("Back", "30 days")), ('{"kind": "none"}', None),
                                   ("", None), ("[]", None), (OSError(), None), (subprocess.TimeoutExpired("x", 5), None)):
                answers[:] = [answer]
                self.assertEqual(way_back.words(run), wanted, answer)

    def test_open(self) -> None:
        started = []
        self.assertTrue(way_back.open_window(popen=lambda argv, **_: started.append(argv)))
        self.assertEqual(started, [["/usr/bin/caramos-upgrade", "--way-back"]])

        def broken(*_args, **_more):
            raise OSError
        self.assertFalse(way_back.open_window(popen=broken))


class PageTests(unittest.TestCase):
    def controller(self, back: tuple[str, str] | None = None):
        for name, value in (("build_update_window", mock.Mock(return_value=(FakeWindow(), FakeStack()))),
                            ("build_no_update_page", mock.Mock(return_value=object()))):
            self.enterContext(mock.patch.object(app, name, value))
        self.enterContext(mock.patch.object(app.way_back, "words", return_value=back))
        self.enterContext(mock.patch.object(app.UpdateWindowController, "auto_update_switch", return_value=None))
        # Its thread would outlive the test, and ask the real site on a computer that runs CaramOS.
        self.enterContext(mock.patch.object(app.UpdateWindowController, "_ask_for_offer"))
        return app.UpdateWindowController(mock.Mock(), mock.Mock(), None, {})

    def test_the_page_is_as_before_without_a_copy(self) -> None:
        self.controller()
        self.assertNotIn("way_back", app.build_no_update_page.call_args.kwargs)

    def test_the_row_of_the_way_back(self) -> None:
        controller = self.controller(("Back", "30 days"))
        title, text, press = app.build_no_update_page.call_args.kwargs["way_back"]
        self.assertEqual((title, text), ("Back", "30 days"))
        with mock.patch.object(app.way_back, "open_window", return_value=True) as opened:
            press()
        opened.assert_called_once_with()
        self.assertTrue(controller.window.destroyed)

    def test_the_way_back_is_there_when_the_check_fails(self) -> None:
        """The network may have died with the new release: then this is the only page that comes."""
        for back, wanted in ((("Back", "30 days"), ("Back", "30 days")), (None, None)):
            with self.subTest(back=back), mock.patch.object(app, "build_check_failed_page") as page, \
                    mock.patch.object(app.problem, "help_available", return_value=False):
                controller = self.controller(back)
                controller.on_check_done(app.OFFLINE, "")
                shown = page.call_args.kwargs.get("way_back")
                self.assertEqual(shown and shown[:2], wanted)

    @unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "needs a display")
    @gtk4
    def test_the_row(self) -> None:
        pressed = []

        def texts(widget) -> list[str]:
            found = [widget.get_title(), widget.get_subtitle()] if hasattr(widget, "get_subtitle") else []
            found += [widget] if type(widget).__name__ == "Button" else []
            child = widget.get_first_child()
            while child is not None:
                found += texts(child)
                child = child.get_next_sibling()
            return found

        found = texts(ui.build_no_update_page({}, lambda: None, way_back=("Back", "30 days", lambda: pressed.append("back"))))
        self.assertLessEqual({"Back", "30 days"}, {one for one in found if isinstance(one, str)})
        [button] = [one for one in found if not isinstance(one, str) and one.get_label() == "View"]
        button.emit("clicked")
        self.assertEqual(pressed, ["back"])
        found = texts(ui.build_check_failed_page(app.OFFLINE, "", lambda: None, way_back=("Back", "30 days", lambda: None)))
        self.assertLessEqual({"Back", "30 days"}, {one for one in found if isinstance(one, str)})
        self.assertFalse([one for one in texts(ui.build_no_update_page({}, lambda: None)) if one == "Back"])


if __name__ == "__main__":
    unittest.main()
