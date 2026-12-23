"""No account is touched before the restart that ends a conversion (plan-phase-3 Task 7; design 4.3; TC-RUN-11).

/var/lib/caramos/converting is the conversion's journal, there until it is finished; /run/caramos-convert/converted is
the mark that goes with the restart. While one of them is there the runner waits, its snippet starts nothing, the login
program of Fcitx changes nothing, and the person types with the input method they had.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from test_user_steps import COMMON, ID, OTHER_ID, UID, USER, RunnerCase
from test_user_steps_convert import ConvertCase, tree
from test_user_steps_input_method import CARAMOS, IBUS, LOGIN_PROGRAM, MINTS_PROFILE, SHELLS, XINPUTRC, LoginCase

from caramos_user_steps import accounts as accounts_module

JOURNAL, MARK = "var/lib/caramos/converting", "run/caramos-convert/converted"
WAITING = "user-steps: waiting: the conversion is not finished, or the computer was not restarted yet"


class ConvertingCase(ConvertCase):
    def put(self, relative: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        return path


class RunnerTests(ConvertingCase):
    def assert_untouched(self, before: dict) -> None:
        """Nothing in the home but the runner's own log and lock, and nothing was asked of dconf."""
        state = ".local/state/caramos"
        after = {name: entry for name, entry in tree(self.home).items()
                 if name not in (".", ".local", ".local/state", state, f"{state}/user-steps.log",
                                 f"{state}/user-steps.lock")}
        self.assertEqual({name: entry for name, entry in before.items() if name != "."}, after)
        self.assertEqual([], RunnerCase.fake_calls(self))
        self.assertIn(WAITING, self.log_lines())

    def test_waits_while_converting(self) -> None:
        self.mint_account()
        self.home_file(".xinputrc", "run_im ibus\n")
        before = tree(self.home)
        journal = self.put(JOURNAL)
        self.login()
        self.assert_untouched(before)
        # The conversion makes the mark, then removes its journal.
        mark = self.put(MARK)
        self.login()
        journal.unlink()
        self.login()
        self.assert_untouched(before)
        self.assertIsNone(self.stamp())
        mark.unlink()
        self.login()
        self.assertIn("user-steps: converted", self.log_lines())
        self.assert_converted()

    def test_wait_beats_a_stamp(self) -> None:
        # An account of an earlier CaramOS in a kept /home, with new steps: they wait for the restart too.
        self.add_step(9)
        self.write_stamp(f"cinnamon 3\nxfce 4\naccounts {OTHER_ID}\n")
        for relative in (JOURNAL, MARK):
            for accounts in ("converted", "handover", None, "broken"):
                with self.subTest(relative=relative, accounts=accounts):
                    path = self.put(relative)
                    file = self.root / "var/lib/caramos/accounts.json"
                    if accounts is None:
                        file.unlink()
                    elif accounts == "broken":
                        file.write_text("{", encoding="utf-8")
                    else:
                        self.write_accounts(system=accounts, listed={str(UID): {"user": USER, "mode": accounts}})
                    self.login()
                    self.assertEqual(f"cinnamon 3\nxfce 4\naccounts {OTHER_ID}\n", self.stamp())
                    self.assertEqual([], self.ran())
                    self.assertEqual(WAITING, self.log_lines()[-2])
                    path.unlink()

    def test_the_journal_is_looked_for_first(self) -> None:
        # The conversion makes the mark and then removes the journal. A look at the mark first, and then at the journal,
        # could find neither.
        self.put(JOURNAL)
        looked = []

        def lexists(path: Path) -> bool:
            found = os.path.exists(path)
            looked.append(str(Path(path).relative_to(self.root)))
            if looked == [JOURNAL]:
                self.put(MARK)
                (self.root / JOURNAL).unlink()
            return found

        with mock.patch.object(accounts_module.os.path, "lexists", lexists):
            self.assertTrue(accounts_module.converting(self.root))
            self.assertTrue(accounts_module.converting(self.root))
        self.assertEqual([JOURNAL, JOURNAL, MARK], looked)


class EveryIdTests(ConvertingCase):
    """The stamp keeps the id of every accounts.json: two systems on one /home convert an account once each."""

    def test_two_systems_with_one_home(self) -> None:
        self.mint_account()
        listed = {str(UID): {"user": USER, "mode": "converted"}}
        for number, (ident, converted) in enumerate(((ID, True), (OTHER_ID, True), (ID, False), (OTHER_ID, False))):
            with self.subTest(number=number):
                self.write_accounts(system="converted", listed=listed, ident=ident)
                self.dconf_values(user={"/org/cinnamon/enabled-applets": "['mine']"})
                self.login()
                self.assertEqual({} if converted else {"/org/cinnamon/enabled-applets": "['mine']"}, self.user_dconf())
        self.assertEqual(f"cinnamon 3\nxfce 4\naccounts {ID}\naccounts {OTHER_ID}\n", self.stamp())

    def test_an_old_home_on_a_converted_system(self) -> None:
        # Rule 5: a network account, which accounts.json cannot list.
        self.mint_account()
        self.handover_done()
        os.utime(self.home / ".config/dconf/user", (86400, 86400))
        self.write_accounts(system="converted")
        for first, second in ((ID, OTHER_ID), (OTHER_ID, ID)):
            self.write_stamp(f"xfce 4\naccounts {first}\naccounts {second}\n")
            self.login()
            self.assertNotIn("user-steps: converted", self.log_lines())
        self.write_stamp(f"xfce 4\naccounts {OTHER_ID}\n")
        os.utime(self.home / ".config/dconf/user", (86400, 86400))
        self.login()
        self.assertIn("user-steps: converted", self.log_lines())


class LoginTests(LoginCase):
    put = ConvertingCase.put

    def test_snippet_starts_nothing_while_converting(self) -> None:
        self.mint_account()
        for relatives in ((JOURNAL,), (JOURNAL, MARK), (MARK,)):
            for shell in SHELLS:
                with self.subTest(relatives=relatives, shell=shell):
                    paths = [self.put(relative) for relative in relatives]
                    self.display_manager_login(shell)
                    self.assertFalse(self.runs.exists())
                    self.assertFalse((self.home / ".local").exists())
                    for path in paths:
                        path.unlink()
        self.display_manager_login()
        self.assertEqual("cinnamon\n", self.runs.read_text(encoding="utf-8"))

    def test_the_snippet_looks_for_the_journal_first(self) -> None:
        for path in ("etc/X11/Xsession.d/97caramos-user-steps", "etc/profile.d/caramos-fcitx5.sh", LOGIN_PROGRAM):
            with self.subTest(path=path):
                code = re.sub(r"^\s*#.*$", "", (COMMON / path).read_text(encoding="utf-8"), flags=re.MULTILINE)
                self.assertLess(code.index("/var/lib/caramos/converting"), code.index("/run/caramos-convert/converted"))
        code = (COMMON / "etc/X11/Xsession.d/97caramos-user-steps").read_text(encoding="utf-8")
        self.assertIn('if [ ! -e "$_caramos_us_journal" ] && [ ! -e "$_caramos_us_mark" ] && ', code)

    def test_snippet_knows_every_id(self) -> None:
        self.write_accounts()
        for stamp, starts in (
            (f"cinnamon 3\naccounts {ID}\naccounts {OTHER_ID}\n", False),
            (f"cinnamon 3\naccounts {OTHER_ID}\naccounts {ID}\n", False),
            (f"cinnamon 3\naccounts {OTHER_ID}\naccounts {ID}1\naccounts 1{ID}\n", True),
        ):
            with self.subTest(stamp=stamp):
                self.runs.unlink(missing_ok=True)
                self.write_stamp(stamp)
                self.display_manager_login()
                self.assertEqual(starts, self.runs.exists())

    def test_login_program_waits_too(self) -> None:
        for relative in (JOURNAL, MARK):
            with self.subTest(relative=relative):
                path = self.put(relative)
                before = tree(self.home)
                subprocess.run([str(self.root / LOGIN_PROGRAM)], env=self.environ, check=True, timeout=60)
                self.assertEqual([], self.daemons(), "killall was called, or Fcitx started")
                self.assertEqual(before, tree(self.home))
                path.unlink()
        subprocess.run([str(self.root / LOGIN_PROGRAM)], env=self.environ, check=True, timeout=60)
        self.assertEqual(["killall ibus-daemon", "fcitx5 -d --replace"], self.daemons())

    def test_fcitx_own_login_entry_does_the_same(self) -> None:
        """Seen on Mint 22.3: cinnamon-session ran this entry and not the other one. Before the restart it stopped the IBus
        of an account that types with Bamboo; after it, the account had no defaults and Lotus was off."""
        entry = (COMMON / "etc/xdg/autostart/org.fcitx.Fcitx5.desktop").read_text(encoding="utf-8")
        line = re.search(r"^Exec=(.*)$", entry, re.MULTILINE)[1]
        words = [word.replace("/usr/libexec/", f"{self.root}/usr/libexec/") for word in shlex.split(line)]
        for relative in (JOURNAL, MARK):
            with self.subTest(relative=relative):
                path = self.put(relative)
                before = tree(self.home)
                subprocess.run(words, env=self.environ, check=True, timeout=60)
                self.assertEqual([], self.daemons())
                self.assertEqual(before, tree(self.home))
                path.unlink()
        subprocess.run(words, env=self.environ, check=True, timeout=60)
        self.assertEqual(["killall ibus-daemon", "fcitx5 -d --replace"], self.daemons())
        self.assertIn("ActiveByDefault=True", (self.home / ".config/fcitx5/config").read_text(encoding="utf-8"))
        self.assertIn("lotus", (self.home / ".config/fcitx5/profile").read_text(encoding="utf-8"))
        (self.root / LOGIN_PROGRAM).unlink()
        subprocess.run(words, env=self.environ, check=True, timeout=60)
        self.assertEqual(["fcitx5 -d --replace"], self.daemons()[2:])

    def test_own_input_method_until_the_restart(self) -> None:
        self.mint_account()
        self.home_file(".xinputrc", XINPUTRC.format("ibus"))
        self.home_file(".profile", MINTS_PROFILE)
        for relative in (JOURNAL, MARK):
            for shell in SHELLS:
                with self.subTest(relative=relative, shell=shell):
                    path = self.put(relative)
                    self.assertEqual(IBUS, self.display_manager_login(shell))
                    self.assertEqual(["ibus-daemon --daemonize --xim"], self.daemons())
                    path.unlink()
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assert_lotus()


if __name__ == "__main__":
    unittest.main()
