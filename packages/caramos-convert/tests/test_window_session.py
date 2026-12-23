"""What the window does with the desktop around it: the programs behind its buttons, and its place on the screen.

Both were wrong on the first real computers (plan-phase-3.md, Task 11). The engine starts the window in a scope of the
system, outside the person's session, and polkit then asks a program of the window for a password that nobody can type:
"Khởi động lại" did nothing. And Captain puts its last page over a window that opened before it."""

from __future__ import annotations

import os
import unittest
from unittest import mock

import test_window as base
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
        self.check(self.started("restart", CONVERTED), ["systemctl", "reboot"])

    def test_timeshift_belongs_to_the_person(self) -> None:
        self.check(self.started("timeshift", {**OFFER, "timeshift": "off"}), ["timeshift-launcher"])

    def test_new_engine_belongs_to_the_person(self) -> None:
        failed = {"type": "result", "ok": False, "code": "half", "detail": "", "way_back": ""}
        self.check(self.started("retry", failed, engine=False), ["/usr/bin/caramos-convert", "--window"])

    def test_without_a_user_manager(self) -> None:
        self.assertEqual(self.started("restart", CONVERTED, manager=False), [["systemctl", "reboot"]])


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
            controller.handle(CONVERTED)
            self.assertEqual(present.call_count, 1)


if __name__ == "__main__":
    unittest.main()
