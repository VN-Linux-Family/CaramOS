"""The first setup: the page "Employee machine" was a choice, so it has a way back to the first question (lab-20): the
arrow at the top left and Alt+Left. Needs a display (Xvfb in CI); skipped without one."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[1]


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "needs a display")
class BackTests(unittest.TestCase):
    def setUp(self) -> None:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gtk

        from caramos_business.ui import employee

        Adw.init()
        self.Gtk, self.employee = Gtk, employee
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for patch in (mock.patch.object(employee, "AGENT_STATE", Path(temp.name)),
                      mock.patch.object(employee, "ENROLL_ON_BOOT", Path(temp.name) / "none"),
                      mock.patch.object(employee.EmployeeView, "pairing_page", lambda _view: Gtk.Label(label="code"))):
            patch.start()
            self.addCleanup(patch.stop)

    def buttons(self, widget) -> list:
        found, child = [], widget.get_first_child()
        while child is not None:
            if not child.get_visible():  # libadwaita's own back button of the header bar, hidden on a first page
                child = child.get_next_sibling()
                continue
            if isinstance(child, self.Gtk.Button) and child.get_icon_name() == "go-previous-symbolic":
                found.append(child)
            found += self.buttons(child)
            child = child.get_next_sibling()
        return found

    def test_chosen_in_the_first_setup(self) -> None:
        went_back = []
        view = self.employee.EmployeeView(object(), back=lambda: went_back.append(True))
        arrows = self.buttons(view)
        self.assertEqual(len(arrows), 1)
        arrows[0].emit("clicked")
        self.assertEqual(went_back, [True])
        controllers = [view.observe_controllers().get_item(i) for i in range(view.observe_controllers().get_n_items())]
        shortcuts = [c.get_item(i) for c in controllers if isinstance(c, self.Gtk.ShortcutController)
                     for i in range(c.get_n_items())]
        self.assertEqual([s.get_trigger().to_string() for s in shortcuts], ["<Alt>Left"])

    def test_no_way_back_when_the_machine_is_an_employee_s(self) -> None:
        self.assertEqual(self.buttons(self.employee.EmployeeView(object())), [])


class ChoiceTests(unittest.TestCase):
    def test_the_first_question_gives_the_way_back(self) -> None:
        source = (ROOT / "usr/lib/python3/dist-packages/caramos_business/ui/window.py").read_text(encoding="utf-8")
        self.assertIn("EmployeeView(self.window, back=self.window.show_page)", source)


if __name__ == "__main__":
    unittest.main()
