"""A converted account starts as the first account of an ISO does (plan-phase-3 Task 11b; first_look.py).

The runner gives an account that it converted to CaramOS's new defaults CaramOS Looks' mark of a new account, with the
bytes of /etc/skel. 97caramos-user-steps then sources caramos-ota's 97caramos-look-first-login once more, which puts
CaramOS's look on before the desktop starts; `caramos-customize --first-run` asks a few seconds later. Here caramos-ota's
real snippet runs, with a stand-in for its engine that writes down what it was asked and makes the record of a look, as
the real one does.
"""

from __future__ import annotations

import os
import shutil
import stat
import unittest
from pathlib import Path
from unittest import mock

from test_user_steps import ID, UID, USER
import test_user_steps_convert
from test_user_steps_convert import ConvertCase
from test_user_steps_input_method import SNIPPETS, LoginCase
from test_user_steps_restore import RestoreCase

from caramos_user_steps import first_look

OTA = Path(__file__).resolve().parents[2] / "caramos-ota"
LOOK_SNIPPET = SNIPPETS + "97caramos-look-first-login"
MARK = ".config/caramos/look/first-run"
ACTIVE = ".config/caramos/look/active.json"
SKEL_TEXT = (OTA / "etc/skel" / MARK).read_text(encoding="utf-8")
ASKED = "first look: the account is asked as a new one"
# caramos-ota's engine, in short: `first-login` puts the look on when the mark of a new account is there and no look is.
ENGINE = """import json, os, sys
from pathlib import Path
conf = Path.home() / ".config/caramos/look"
with open(os.environ["ENGINE_CALLS"], "a", encoding="utf-8") as calls:
    calls.write(" ".join(sys.argv[1:]) + " " + os.environ.get("XDG_CURRENT_DESKTOP", "") + "\\n")
if sys.argv[1:] == ["first-login"] and (conf / "first-run").exists() and not (conf / "active.json").exists():
    (conf / "active.json").write_text(json.dumps({"preset": "caramos-dark", "modules": {}}), encoding="utf-8")
    (conf / "first-look").write_text("caramos-dark", encoding="utf-8")
"""


class RunnerTests(ConvertCase):
    def setUp(self) -> None:
        super().setUp()
        self.system_file("etc/skel/" + MARK, SKEL_TEXT)

    def assert_asked(self) -> None:
        mark = self.home / MARK
        self.assertEqual(SKEL_TEXT, mark.read_text(encoding="utf-8"))
        self.assertEqual(0o644, stat.S_IMODE(mark.stat().st_mode))
        self.assertIn(ASKED, self.log_lines())

    def assert_not_asked(self) -> None:
        self.assertFalse(os.path.lexists(self.home / MARK))
        self.assertNotIn(ASKED, self.log_lines())

    look_account = test_user_steps_convert.ConversionTests.look_account

    def fresh_home(self) -> None:
        shutil.rmtree(self.home)
        self.home.mkdir()

    def test_converted_account_is_asked(self) -> None:
        for desktop in ("cinnamon", "xfce"):
            with self.subTest(desktop=desktop):
                self.fresh_home()
                self.mint_account()
                self.login(desktop)
                self.assertIn("user-steps: converted", self.log_lines())
                self.assert_converted()
                self.assert_asked()

    def test_account_that_never_logged_in(self) -> None:
        self.login()
        self.assertIn("convert: the account has no settings yet, it starts with the new ones", self.log_lines())
        self.assert_asked()

    def test_asked_once(self) -> None:
        # The chooser takes the mark away when it closes; nothing brings it back.
        self.mint_account()
        self.login()
        (self.home / MARK).unlink()
        self.login()
        self.login("xfce")
        self.assertFalse(os.path.lexists(self.home / MARK))
        self.assertEqual(1, self.log_lines().count("user-steps: converted"))
        self.assertEqual(1, self.log_lines().count(ASKED))

    def test_not_asked(self) -> None:
        handover = {str(UID): {"user": USER, "mode": "handover"}}
        for case, prepare, desktop in (
                # A /home of an earlier CaramOS that shows a look: it keeps it, and its settings.
                ("look on the screen", lambda: self.look_account("cinnamon"), "cinnamon"),
                ("look on the screen, xfce", lambda: self.look_account("xfce"), "xfce"),
                # A record of a look that is not on the screen: CaramOS's own look of an earlier CaramOS.
                ("record of a look", lambda: self.look_account("cinnamon", restore=True), "cinnamon"),
                # caramos-ota without CaramOS Looks' mark: nobody would ask.
                ("no mark in /etc/skel", lambda: (self.mint_account(), (self.root / "etc/skel" / MARK).unlink()),
                 "cinnamon"),
                # Given up after three tries.
                ("given up", lambda: (self.mint_account(), self.write_stamp(f"convert {ID} 3\n")), "cinnamon"),
                # A conversion that fails, here at its reset.
                ("failed", lambda: (self.mint_account(), self.environ.update(FAKE_FAIL_IN="reset")), "cinnamon"),
                # A 1.x account that was handed over, and one converted for another accounts.json before.
                ("handed over", lambda: (self.mint_account(), self.write_accounts(listed=handover)), "cinnamon"),
                ("converted before", lambda: (self.mint_account(), self.write_stamp(f"cinnamon 3\nxfce 4\naccounts {ID}\n")),
                 "cinnamon")):
            with self.subTest(case):
                self.fresh_home()
                self.environ.pop("FAKE_FAIL_IN", None)
                self.system_file("etc/skel/" + MARK, SKEL_TEXT)
                self.write_accounts(system="converted", listed={str(UID): {"user": USER, "mode": "converted"}})
                prepare()
                self.login(desktop)
                said = {"record of a look": "user-steps: converted", "failed": "user-steps: conversion failed",
                        "given up": "user-steps: gave up the conversion", "handed over": "user-steps: listed as handover",
                        "look on the screen": "convert: the desktop shows a look of CaramOS Looks, its settings stay"}
                if case in said:
                    self.assertTrue(any(line.startswith(said[case]) for line in self.log_lines()), self.log_lines())
                self.assert_not_asked()

    def test_a_mark_there_already(self) -> None:
        # Its look snippet has run before the runner already; it stays as it is.
        self.mint_account()
        self.home_file(MARK, "invite\n")
        self.login()
        self.assertEqual("invite\n", (self.home / MARK).read_text(encoding="utf-8"))
        self.assertNotIn(ASKED, self.log_lines())

    def test_a_mark_that_cannot_be_written_costs_only_the_question(self) -> None:
        self.mint_account()
        self.home_file(".config/caramos/look", "a file where the folder would be")
        self.login()
        self.assertIn("user-steps: converted", self.log_lines())
        self.assert_converted()
        self.assertEqual("a file where the folder would be", (self.home / ".config/caramos/look").read_text())
        self.assertTrue(any(line.startswith("first look: the account is not asked:") for line in self.log_lines()))

    def test_a_link_is_not_written_through(self) -> None:
        self.mint_account()
        target = self.tmp / "elsewhere"
        (self.home / ".config/caramos/look").mkdir(parents=True)
        (self.home / MARK).symlink_to(target)
        self.login()
        self.assertFalse(target.exists())

    def test_a_login_that_ended_before_the_mark(self) -> None:
        # The time limit of the login, or a power cut, between the stamp and the mark: asked at the next login. What the
        # person set meanwhile stays until they pick a look: the mark is an invitation.
        self.mint_account()
        with mock.patch.object(first_look, "invite", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.login()
        self.assertFalse(os.path.lexists(self.home / MARK))
        self.assertIn(f"look {ID}\n", self.stamp_path.read_text(encoding="utf-8"))
        self.login()
        self.assertEqual("invite\n", (self.home / MARK).read_text(encoding="utf-8"))
        self.assertNotIn("look", self.stamp_path.read_text(encoding="utf-8"))
        self.assertEqual(1, self.log_lines().count("user-steps: converted"))
        (self.home / MARK).unlink()
        self.login()
        self.assertFalse(os.path.lexists(self.home / MARK))

    def test_the_way_back_ends_a_question_to_come(self) -> None:
        self.write_stamp(f"cinnamon 3\nxfce 4\naccounts {ID}\nlook {ID}\n")
        self.home_file(".config/caramos/mint-look", "")
        self.login()
        self.assertFalse(os.path.lexists(self.home / MARK))
        self.assertNotIn("look", self.stamp_path.read_text(encoding="utf-8"))

    def test_places(self) -> None:
        self.assertEqual([self.home / MARK], first_look.places(self.session()))

    def test_the_rehearsal_holds_the_mark(self) -> None:
        # caramos-convert refuses the conversion when its rehearsal changed a path that convert.places() does not name.
        self.mint_account()
        places = test_user_steps_convert.convert_module.places(self.session())
        self.login()
        self.assert_asked()
        self.assertTrue(any((self.home / MARK).is_relative_to(place) for place in places), places)


class LoginTests(LoginCase):
    """The whole login, with the snippets in their order: caramos-ota's look before the runner and once more after it."""

    def setUp(self) -> None:
        super().setUp()
        self.system_copy(OTA / LOOK_SNIPPET, LOOK_SNIPPET)
        self.system_file("etc/skel/" + MARK, SKEL_TEXT)
        self.engine_calls = self.tmp / "engine-calls"
        self.environ["ENGINE_CALLS"] = str(self.engine_calls)
        self.system_file("usr/share/caramos-ota/customize/engine.py", ENGINE)
        self.program(self.root / "usr/bin/caramos-theme-apply", '#!/bin/sh\necho theme-apply >>"$ENGINE_CALLS"\n')
        # python3 -I of the snippet: the one of the test.
        self.program(self.bin / "python3", f'#!/bin/sh\nexec {shutil.which("python3")} "$@"\n')
        self.login_script.write_text(self.login_script.read_text(encoding="utf-8").replace(
            "97caramos-user-steps", "97caramos-look-first-login 97caramos-user-steps"), encoding="utf-8")

    def engine(self) -> list[str]:
        return self.engine_calls.read_text(encoding="utf-8").splitlines() if self.engine_calls.exists() else []

    def test_first_login_after_the_conversion(self) -> None:
        for desktop, current, expected in (("cinnamon", "", ["theme-apply", "first-login X-Cinnamon"]),
                                           ("xfce", "XFCE", ["first-login XFCE"])):
            with self.subTest(desktop=desktop):
                shutil.rmtree(self.home)
                self.home.mkdir()
                self.engine_calls.unlink(missing_ok=True)
                self.mint_account()
                self.environ["DESKTOP_SESSION"] = desktop
                self.environ["XDG_CURRENT_DESKTOP"] = current
                self.display_manager_login()
                self.assertEqual(expected, self.engine())
                self.assertTrue((self.home / ACTIVE).is_file())
                self.assertEqual(SKEL_TEXT, (self.home / MARK).read_text(encoding="utf-8"))
                # The second login: converted, with a look: nothing again.
                self.engine_calls.unlink()
                self.display_manager_login()
                self.assertEqual([], self.engine())

    def test_a_question_to_come(self) -> None:
        # The stamp says that the mark is missing: the runner starts, though the account is up to date.
        self.mint_account()
        self.write_stamp(f"cinnamon 3\nxfce 4\naccounts {ID}\nlook {ID}\n")
        self.display_manager_login()
        self.assertEqual("invite\n", (self.home / MARK).read_text(encoding="utf-8"))
        self.runs.unlink()
        self.display_manager_login()
        self.assertFalse(self.runs.exists())

    def test_new_account_of_the_iso(self) -> None:
        # The look snippet before the runner does it, as on the ISO; the runner only stamps.
        self.write_accounts(system="handover")
        self.home_file(MARK, SKEL_TEXT)
        self.environ["DESKTOP_SESSION"] = "cinnamon"
        self.environ["XDG_CURRENT_DESKTOP"] = ""
        self.display_manager_login()
        self.assertEqual(["theme-apply", "first-login X-Cinnamon"], self.engine())
        self.assertIn("user-steps: new account", self.log_lines())

    def test_no_conversion_no_look(self) -> None:
        # Converted before (the stamp has the id): the runner does not start the look again.
        self.mint_account()
        self.write_stamp(f"cinnamon 3\nxfce 4\naccounts {ID}\n")
        self.display_manager_login()
        self.assertEqual([], self.engine())
        self.assertFalse(os.path.lexists(self.home / MARK))

    def test_without_caramos_ota(self) -> None:
        (self.root / LOOK_SNIPPET).unlink()
        self.login_script.write_text(self.login_script.read_text(encoding="utf-8").replace(
            "97caramos-look-first-login ", ""), encoding="utf-8")
        self.mint_account()
        self.display_manager_login()
        self.assertIn("user-steps: converted", self.log_lines())
        self.assertEqual([], self.engine())


class WayBackTests(RestoreCase):
    """caramos-restore-mint-look after the first look: Mint's look comes back, and the account is not asked again."""

    engine = LoginTests.engine

    def setUp(self) -> None:
        super().setUp()
        self.system_copy(OTA / LOOK_SNIPPET, LOOK_SNIPPET)
        self.system_file("etc/skel/" + MARK, SKEL_TEXT)
        self.engine_calls = self.tmp / "engine-calls"
        self.environ["ENGINE_CALLS"] = str(self.engine_calls)
        self.system_file("usr/share/caramos-ota/customize/engine.py", ENGINE)
        self.program(self.bin / "python3", f'#!/bin/sh\nexec {shutil.which("python3")} "$@"\n')
        self.login_script.write_text(self.login_script.read_text(encoding="utf-8").replace(
            "97caramos-user-steps", "97caramos-look-first-login 97caramos-user-steps"), encoding="utf-8")
        self.environ["DESKTOP_SESSION"] = "xfce"
        self.environ["XDG_CURRENT_DESKTOP"] = "XFCE"

    def test_way_back_before_and_after_the_question(self) -> None:
        for answered in (False, True):
            with self.subTest(answered=answered):
                shutil.rmtree(self.home)
                self.home.mkdir()
                self.mint_account()
                self.display_manager_login()
                self.assertTrue((self.home / ACTIVE).is_file())
                if answered:
                    (self.home / MARK).unlink()
                self.ask_for_mints_look()
                self.display_manager_login()
                self.assert_done("caramos")
                self.assertFalse(os.path.lexists(self.home / MARK))
                self.assertFalse(os.path.lexists(self.home / ACTIVE))
                self.assertEqual(answered, not (self.now / "look" / MARK).exists())
                self.engine_calls.unlink()
                self.display_manager_login()
                self.display_manager_login()
                self.assertEqual([], self.engine())
                self.assertFalse(os.path.lexists(self.home / MARK))
                self.assertTrue((self.home / ".config/caramos/mint-look").is_file())


if __name__ == "__main__":
    unittest.main()
