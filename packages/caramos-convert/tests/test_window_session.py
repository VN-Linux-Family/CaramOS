"""What the window does with the desktop around it: the programs behind its buttons, and its place on the screen.

Both were wrong on the first real computers (plan-phase-3.md, Task 11). The engine starts the window in a scope of the
system, outside the person's session, and polkit then asks a program of the window for a password that nobody can type:
"Khởi động lại" did nothing. And Captain puts its last page over a window that opened before it."""

from __future__ import annotations

import os
import unittest
from unittest import mock

import test_window as base
from caramos_convert import window
from test_window import CONVERTED, OFFER, VI

setUpModule, tearDownModule = base.setUpModule, base.tearDownModule


class Programs(base.WindowCase):
    def started(self, press: str, *messages: dict, manager: bool = True, engine: bool = True) -> list[list[str]]:
        """The commands that the button starts, with the user manager of the person there or not."""
        runtime = self.tmp / "run"
        (runtime / "systemd").mkdir(parents=True)
        if manager:
            (runtime / "systemd/private").touch()
        with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(runtime)}), \
                mock.patch.object(base.window.subprocess, "Popen") as popen, \
                mock.patch.object(base.window.GLib, "child_watch_add"):
            controller = base.window.Controller(env=VI, send=lambda _answer: None, home=self.home)
            self.addCleanup(controller.window.destroy)
            for message in messages:
                controller.handle(message)
            if not engine:
                controller.end_of_pipe()
            controller.press(press)
        return [call.args[0] for call in popen.call_args_list]

    def check(self, commands: list[list[str]], program: list[str]) -> None:
        self.assertEqual(len(commands), 1)
        command = commands[0]
        self.assertEqual(command[:3], ["systemd-run", "--user", "--scope"])
        self.assertEqual(command[-len(program):], program)

    def test_restart_belongs_to_the_person(self) -> None:
        self.check(self.started("restart", CONVERTED), list(window.RESTART))

    def test_timeshift_belongs_to_the_person(self) -> None:
        self.check(self.started("timeshift", {**OFFER, "timeshift": "off"}), ["timeshift-launcher"])

    def test_new_engine_belongs_to_the_person(self) -> None:
        failed = {"type": "result", "ok": False, "code": "half", "detail": "", "way_back": ""}
        self.check(self.started("retry", failed, engine=False), ["/usr/bin/caramos-convert", "--window"])

    def test_without_a_user_manager(self) -> None:
        self.assertEqual(self.started("restart", CONVERTED, manager=False), [list(window.RESTART)])


class InFront(base.WindowCase):
    def test_question_comes_to_the_front_once(self) -> None:
        controller, _ = self.make()
        with mock.patch.object(controller.window, "present") as present:
            controller.handle({"type": "looking"})
            self.assertEqual(present.call_count, 0)
            controller.handle(OFFER)
            self.assertEqual(present.call_count, 1)
            # The person may be typing somewhere else by now.
            controller.handle({"type": "looking"})
            controller.handle(OFFER)
            controller.handle({"type": "progress", "stage": "fetch", "done": 1, "total": 100})
            self.assertEqual(present.call_count, 1)

    def test_each_result_comes_to_the_front_once(self) -> None:
        """Mint's Update Manager opened over it and hid "Khởi động lại", and once a refused rehearsal (Task 11, W13)."""
        failed = {"type": "result", "ok": False, "code": "undone", "detail": "", "way_back": ""}
        controller, _ = self.make()
        with mock.patch.object(controller.window, "present") as present:
            controller.handle({"type": "progress", "stage": "caramos", "done": 1, "total": 100})
            self.assertEqual(present.call_count, 0)
            controller.handle(failed)
            controller.handle(failed)
            self.assertEqual(present.call_count, 1)
            controller.press("retry")
            controller.handle({"type": "progress", "stage": "caramos", "done": 1, "total": 100})
            self.assertEqual(present.call_count, 1)
            controller.handle(CONVERTED)
            self.assertEqual(present.call_count, 2)
            controller.handle(CONVERTED)
            controller.press("restart-later")
            self.assertEqual(present.call_count, 2)

    def test_question_stays_on_the_screen(self) -> None:
        """The window opens small, in the middle, and grows downwards when the question comes. Cinnamon moves it up by
        itself, Xfce does not: on 1280x800 half of the buttons were below the edge (Task 11, W16)."""
        controller, _ = self.make()
        controller.handle({"type": "looking"})
        base.pump()
        window = controller.window
        monitor = window.get_display().get_monitor_at_window(window.get_window())
        area = monitor.get_workarea()
        bottom = area.y + area.height
        window.move(100, bottom - window.get_size()[1])
        base.pump()
        controller.handle(OFFER)
        base.pump()
        left, top = window.get_position()
        self.assertEqual(left, 100)
        self.assertGreaterEqual(top, area.y)
        # Where the button is on the screen: get_size() leaves the title bar out, and with it the last 47 pixels.
        start = controller.buttons["start"]
        button = start.get_allocation()
        self.assertLessEqual(start.get_window().get_origin()[2] + button.y + button.height + base.window.MARGIN, bottom)
        # Only a new size moves it: the person may have put it over the edge.
        window.move(100, bottom - 50)
        base.pump()
        self.assertEqual(window.get_position()[1], bottom - 50)

    def test_small_screens_scroll_and_keep_the_buttons(self) -> None:
        """1024x600 with a panel, and 1366x768 at a scale of 2: the text scrolls, and the title bar, the text and the
        buttons together are no higher than what the panel leaves."""
        long = {**OFFER, "release": "22.1", "upgrade_first": True, "timeshift": "off",
                "problems": [{"code": "battery", "detail": "34", "stops": False}]}
        for height in (560, 344):
            with self.subTest(height=height), mock.patch.object(
                    base.window.Controller, "_area", return_value=mock.Mock(x=0, y=40, width=1024, height=height)):
                controller, _ = self.make()
                controller.handle(long)
                base.pump()
                self.assertLessEqual(controller.outer_height(), height)
                bar = controller.scroll.get_vadjustment()
                self.assertGreater(bar.get_upper(), bar.get_page_size())
                self.assertGreater(bar.get_page_size(), 150)

    def test_the_reminder_stays_in_front_of_what_opens_after_it(self) -> None:
        """At the login Mint's welcome window opened on top of "Chưa chuyển xong", which was then only in the panel."""
        with mock.patch.object(base.window, "application") as application, \
                mock.patch.object(base.Gtk.Window, "set_keep_above") as above, \
                mock.patch.object(base.window.GLib, "timeout_add_seconds") as later:
            application.return_value.connect.side_effect = lambda _signal, activate: activate(None)
            base.window.show({"type": "result", "ok": False, "code": "half", "detail": "", "way_back": ""})
            self.assertEqual(above.call_args_list, [mock.call(True)])
            # Only until the desktop has opened its own: the person can put another window over it.
            later.call_args.args[1]()
            self.assertEqual(above.call_args_list, [mock.call(True), mock.call(False)])

    def test_opens_where_the_desktop_puts_it(self) -> None:
        """Until the desktop has placed the window, GTK says it is at 0,0. With a panel at the top that is not a place on
        the free part of the screen, and a move before the first showing takes the middle of the screen away."""
        area = mock.Mock(x=0, y=40, width=1366, height=728)
        with mock.patch.object(base.window.Controller, "_area", return_value=area), \
                mock.patch.object(base.Gtk.Window, "get_position", return_value=(0, 0)), \
                mock.patch.object(base.Gtk.Window, "move") as move:
            controller, _ = self.make()
            controller.handle({"type": "looking"})
            base.pump()
            self.assertEqual(move.call_args_list, [])


if __name__ == "__main__":
    unittest.main()
