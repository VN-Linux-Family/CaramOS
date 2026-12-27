"""reminder.py: what a login says, to whom, and how often. Nobody is root here, as at a login."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from caramos_upgrade import endings, journal, reminder, wayback
from caramos_upgrade.view import WORK

DAY = 86400


class ReminderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-reminder-")))
        self.homes = [self.root / "home" / name for name in ("lan", "minh")]
        for home in self.homes:
            home.mkdir(parents=True)
        self.copy = self.root / wayback.FOLDER
        self.shown: list[dict] = []
        self.status = 0

    def login(self, home: Path | None = None) -> list[dict]:
        def show(page: dict, **_: object) -> int:
            self.shown.append(page)
            return self.status

        self.shown.clear()
        base, window = mock.Mock(show=show), mock.Mock()
        with mock.patch.dict("sys.modules", {"caramos_convert.window": base, "caramos_upgrade.window": window}), \
                mock.patch("caramos_convert.window", base, create=True), mock.patch("caramos_upgrade.window", window, create=True):
            reminder.run(self.root, home or self.homes[0])
        return self.shown

    def test_nothing_to_say(self) -> None:
        self.assertEqual(self.login(), [])
        for text in ("", "{", "[]", '{"code": 3, "time": 1}', '{"code": "upgraded"}'):
            path = self.root / endings.RESULT
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            self.assertEqual(self.login(), [], text)

    def test_a_result_comes_once_for_each_account(self) -> None:
        self.copy.mkdir(parents=True)
        way = endings.way(wayback.Way("copy", made=int(time.time())))
        told = endings.result("upgraded", way=way)
        endings.keep(self.root, told)
        [page] = self.login()
        self.assertEqual((page["code"], page["way"]), ("upgraded", way))
        # Three minutes later the notes of the first network come to it.
        endings.keep(self.root, {**told, "notes": ["waiting 3"]})
        self.assertEqual(self.login(), [])
        self.assertEqual(len(self.login(self.homes[1])), 1)
        endings.keep(self.root, {**told, "code": "returned"})
        self.assertEqual([page["code"] for page in self.login()], ["returned"])

    def test_a_window_that_did_not_open(self) -> None:
        endings.keep(self.root, endings.result("upgraded"))
        self.status = 1
        self.login()
        self.status = 0
        self.assertEqual(len(self.login()), 1)

    def test_no_button_for_a_way_back_that_is_gone(self) -> None:
        now = int(time.time())
        for made, there in ((now - 31 * DAY, True), (now, False)):
            if there:
                self.copy.mkdir(parents=True)
            endings.keep(self.root, endings.result("upgraded", way=endings.way(wayback.Way("copy", made=made))))
            page, _ = reminder.needed(self.root, self.homes[0])
            self.assertEqual(page["way"], {"kind": "none"})
            if there:
                self.copy.rmdir()

    def test_an_old_result(self) -> None:
        endings.keep(self.root, {**endings.result("upgraded"), "time": int(time.time()) - 31 * DAY})
        self.assertEqual(self.login(), [])

    def test_armed_at_every_login(self) -> None:
        (self.root / "system-update").symlink_to(WORK)
        for _ in range(2):
            [page] = self.login()
            self.assertEqual((page["code"], page["later"]), ("armed", True))

    def test_how_long_it_takes(self) -> None:
        """The page at the login says the time that the page before it has said, and only while the computer is armed."""
        endings.keep(self.root, endings.result("armed", minutes=85))
        self.assertEqual(self.login(), [])
        (self.root / "system-update").symlink_to(WORK)
        self.assertEqual([page["minutes"] for page in self.login()], [85])
        endings.keep(self.root, endings.result("upgraded", minutes=85))
        self.assertEqual([page["minutes"] for page in self.login()], [0])

    def test_a_preparation_that_was_cut(self) -> None:
        """Not while it goes on, and then once."""
        endings.keep(self.root, endings.result("gone"))
        for status, codes in ((0, []), (3, ["gone"]), (3, [])):
            with mock.patch.object(reminder.subprocess, "run", return_value=mock.Mock(returncode=status)) as run:
                self.assertEqual([page["code"] for page in self.login()], codes)
            self.assertIn("is-active", run.call_args.args[0])

    def test_half_at_every_login(self) -> None:
        journal.write(self.root, journal.Journal(journal.OFFLINE, "cinnamon", ["x"], [], {}, starts=3))
        self.copy.mkdir(parents=True)
        way = endings.way(wayback.Way("copy", made=int(time.time())))
        endings.keep(self.root, endings.result("half", "apt\nE: x", by_itself=False, way=way))
        for _ in range(2):
            [page] = self.login()
            self.assertEqual((page["code"], page["by_itself"], page["way"]), ("half", False, way))
        # A result of another time does not speak of this.
        endings.keep(self.root, endings.result("stopped"))
        self.assertEqual([page["code"] for page in self.login()], ["half"])
        journal.remove(self.root)
        endings.keep(self.root, endings.result("half"))
        self.assertEqual(self.login(), [], "it is finished")

    def test_everybody_can_read_it(self) -> None:
        endings.keep(self.root, endings.result("upgraded"))
        self.assertEqual((self.root / endings.RESULT).stat().st_mode & 0o777, 0o644)
        self.assertNotIn("names", json.loads((self.root / endings.RESULT).read_text()))


if __name__ == "__main__":
    unittest.main()
