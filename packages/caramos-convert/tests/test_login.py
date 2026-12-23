"""The login of one account in the copy (design 4.6; TC-CONV-18, TC-CONV-19): what counts as converted, and as back.

The runner is the one of caramos-settings-common, with a home, a root and the stand-ins for dconf and xfconf of its own
tests. Only the way into it is replaced: user-steps itself has no other root than /.
"""

from __future__ import annotations

import json
import os
import pwd
import unittest
import unittest.mock
from pathlib import Path

import machines  # noqa: F401 (puts src/ on the path)
import test_user_steps_convert as desktop
from test_user_steps import LIBRARY, UID, USER

from caramos_user_steps import main as runner

from caramos_convert import login


class LoginCase(desktop.ConvertCase):
    def setUp(self) -> None:
        super().setUp()
        entry = pwd.struct_passwd((USER, "x", UID, UID, "", str(self.home), "/bin/sh"))
        self.environ["XDG_CURRENT_DESKTOP"] = "X-Cinnamon"
        self.account = login.Login(entry, "cinnamon", self.environ, self.root, str(LIBRARY))
        self.enterContext(unittest.mock.patch.dict(os.environ, self.environ))
        self.account._user_steps = lambda word: runner.main([word], root=self.root, environ=self.environ)


class ConvertTests(LoginCase):
    def test_an_account_of_mint(self) -> None:
        self.mint_account()
        self.assertEqual("", self.account.convert_it())
        self.assert_converted()

    def test_an_account_that_never_logged_in(self) -> None:
        self.assertEqual("", self.account.convert_it())
        self.assertFalse(self.saved.exists())

    def test_the_first_try_has_no_time(self) -> None:
        self.mint_account()
        self.environ["FAKE_LOCKED"] = "xsettings"
        tries = []

        def user_steps(word: str) -> None:
            tries.append(word)
            self.environ["FAKE_LOCKED"] = "xsettings" if len(tries) < 3 else ""
            runner.main([word], root=self.root, environ=self.environ)

        self.account._user_steps = user_steps
        self.assertEqual("", self.account.convert_it())
        self.assertEqual(3, len(tries))

    def test_an_account_that_cannot_be_converted(self) -> None:
        self.mint_account()
        outside = self.tmp / "outside"
        outside.mkdir()
        panel = self.home / ".config/xfce4"
        os.rename(panel, outside / "xfce4")
        panel.symlink_to(outside / "xfce4")
        self.assertIn("is outside the home folder", self.account.convert_it())
        self.assertIsNotNone(self.stamp())

    def test_a_copy_that_lacks_something(self) -> None:
        self.mint_account()

        def user_steps(word: str) -> None:
            runner.main([word], root=self.root, environ=self.environ)
            for path in (self.saved / "xfconf").glob("displays.xml"):
                path.unlink()

        self.account._user_steps = user_steps
        self.assertEqual("not in the saved copy: displays.xml", self.account.convert_it())

    def test_a_copy_that_lacks_a_value(self) -> None:
        self.mint_account()

        def user_steps(word: str) -> None:
            runner.main([word], root=self.root, environ=self.environ)
            dump = self.saved / "dconf.ini"
            dump.write_text("\n".join(dump.read_text(encoding="utf-8").splitlines()[:-1]), encoding="utf-8")

        self.account._user_steps = user_steps
        self.assertRegex(self.account.convert_it(), r"^\d+ of its settings are not in the saved copy$")

    def test_a_runner_that_does_nothing(self) -> None:
        self.mint_account()
        self.account._user_steps = lambda word: None
        self.assertEqual("the runner did not work, and said nothing", self.account.convert_it())

    def test_the_places_are_those_of_the_runner(self) -> None:
        self.assertIn(str(self.home / ".config/dconf"), self.account.places())
        self.assertFalse([place for place in self.account.places() if "Documents" in place])

    def test_the_way_back_has_places_of_its_own(self) -> None:
        """It puts aside what CaramOS Looks has written, which no conversion touches."""
        css = self.home / ".config/gtk-3.0/gtk.css"
        css.parent.mkdir(parents=True, exist_ok=True)
        css.write_text("/* caramos-look-preview */\n", encoding="utf-8")
        self.assertNotIn(str(css), self.account.places())
        self.assertIn(str(css), self.account.places("back"))
        self.assertLessEqual(set(self.account.places()), set(self.account.places("back")))
        said = []
        with (unittest.mock.patch.object(login, "become"), unittest.mock.patch.object(login, "environment"),
              unittest.mock.patch.object(login, "Login", return_value=self.account),
              unittest.mock.patch.object(login, "print", lambda text, **_: said.append(json.loads(text)), create=True)):
            for what in ("convert", "back"):
                login.main([what, "1000", "cinnamon"])
        self.assertNotIn(str(css), said[0]["places"])
        self.assertIn(str(css), said[1]["places"])


class WayBackTests(LoginCase):
    """The restore has its own tests, with the tools that it needs. Here is when the rehearsal calls it well."""

    def setUp(self) -> None:
        super().setUp()
        self.mint_account()
        self.assertEqual("", self.account.convert_it())
        self.account._run = self.the_command
        self.brings_back = True

    def the_command(self, command: list[str]) -> unittest.mock.Mock:
        """The request, and the login after it that puts the saved copy back."""
        self.assertEqual([login.RESTORE, "--yes"], command)
        request = self.home / self.account.stamp.REQUEST
        request.parent.mkdir(parents=True, exist_ok=True)
        request.write_text("x", encoding="utf-8")
        self.account._user_steps = self.the_login
        return unittest.mock.Mock(returncode=0, stderr="")

    def the_login(self, word: str) -> None:
        if word == "cinnamon" and self.brings_back:
            (self.home / self.account.stamp.REQUEST).unlink()
            mark = self.home / self.account.convert.MINT_LOOK
            mark.parent.mkdir(parents=True, exist_ok=True)
            mark.write_text("x", encoding="utf-8")

    def test_back(self) -> None:
        dumped = self.account.convert._dumped(self.saved)
        self.account._values = lambda: dumped | {("/a", "new", "1")}
        self.assertEqual("", self.account.go_back())

    def test_some_settings_do_not_come_back(self) -> None:
        dumped = sorted(self.account.convert._dumped(self.saved))
        self.assertTrue(dumped)
        self.account._values = lambda: set(dumped[1:])
        self.assertEqual("1 of the saved settings did not come back", self.account.go_back())

    def test_the_request_is_never_done(self) -> None:
        self.brings_back = False
        self.assertTrue(self.account.go_back())

    def test_the_command_refuses(self) -> None:
        self.account._run = lambda _: unittest.mock.Mock(returncode=1, stderr="no room\n")
        self.assertEqual("no room", self.account.go_back())

    def test_nothing_was_saved(self) -> None:
        self.account._run = self.fail
        with unittest.mock.patch.object(self.account.restore, "saved_id", lambda _: None):
            self.assertEqual("", self.account.go_back())


class EnvironmentTests(unittest.TestCase):
    def test_nothing_of_the_engine_reaches_the_session(self) -> None:
        entry = pwd.struct_passwd(("an", "x", 1000, 1000, "", "/home/an", ""))
        with unittest.mock.patch.dict(os.environ, {"INVOCATION_ID": "x", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/x"}):
            values = login.environment(entry, "xfce", "/run/user/1000")
        self.assertEqual(("/home/an", "XFCE", "/bin/sh"), (values["HOME"], values["XDG_CURRENT_DESKTOP"], values["SHELL"]))
        self.assertNotIn("DBUS_SESSION_BUS_ADDRESS", values)
        self.assertNotIn("INVOCATION_ID", values)

    def test_a_program_by_itself(self) -> None:
        """rehearse.py passes its text to python: nothing of the package can be imported in there."""
        text = Path(login.__file__).read_text(encoding="utf-8")
        self.assertNotIn("from .", text)
        self.assertNotIn("import caramos_convert", text)


if __name__ == "__main__":
    unittest.main()
