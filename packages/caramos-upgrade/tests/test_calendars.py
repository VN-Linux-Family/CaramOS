"""Somebody's appointments stay in sight: the calendar that has them is not exchanged for an empty one."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos17 import MINT, UBUNTU, Caramos17

from caramos_upgrade import calendars, computer

SHARE, CONFIG = ".local/share/evolution/calendar", ".config"
EMPTY = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n"
MEETING = EMPTY.replace("END:VCALENDAR", "BEGIN:VEVENT\r\nSUMMARY:Họp phụ huynh\r\nEND:VEVENT\r\nEND:VCALENDAR")


class CalendarsTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write("etc/passwd", "root:x:0:0::/root:/bin/sh\nlan:x:1000:1000::/home/lan:/bin/bash\nminh:x:1001:1001::/home/minh:/bin/bash\n")
        (self.root / "home/lan").mkdir(parents=True)

    def write(self, name: str, text: str) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_who_has_appointments(self) -> None:
        source = "[Data Source]\nDisplayName=x\n[Calendar]\nBackendName={}\n"
        for name, text, wanted in (
                (f"{SHARE}/system/calendar.ics", EMPTY, False),
                (f"{SHARE}/system/calendar.ics", MEETING, True),
                (f"{SHARE}/0a1b/calendar.ics", MEETING.replace("VEVENT", "VTODO"), True),
                (f"{CONFIG}/goa-1.0/accounts.conf", "[Account x]\nProvider=google\nCalendarEnabled=false\n", False),
                (f"{CONFIG}/goa-1.0/accounts.conf", "[Account x]\nProvider=google\nCalendarEnabled=true\n", True),
                (f"{CONFIG}/evolution/sources/system-calendar.source", source.format("local"), False),
                (f"{CONFIG}/evolution/sources/birthdays.source", source.format("contacts"), False),
                (f"{CONFIG}/evolution/sources/0a1b.source", source.format("webcal"), True),
                (f"{CONFIG}/evolution/sources/mail.source", "[Mail Account]\nBackendName=imapx\n", False),
                ("Access-Your-Private-Data.desktop", "", True)):
            with self.subTest(name=name, wanted=wanted):
                path = self.write(f"home/minh/{name}", text)
                self.assertEqual(calendars.in_use(self.root), wanted)
                path.unlink()

    def test_an_account_of_a_domain(self) -> None:
        """The server of an office or a school knows it, and this computer's own list does not: only its home is here."""
        with mock.patch.object(computer, "_owner", lambda folder: 0 if folder.name == "SCHOOL" else 70000):
            for home in ("home/minh@school.edu", "home/SCHOOL/minh"):
                with self.subTest(home):
                    path = self.write(f"{home}/{SHARE}/system/calendar.ics", EMPTY)
                    self.assertFalse(calendars.in_use(self.root))
                    path.write_text(MEETING, encoding="utf-8")
                    self.assertTrue(calendars.in_use(self.root))
                    path.unlink()

    def test_what_an_account_can_put_there(self) -> None:
        """Root reads it: neither a link to somebody else's file nor a pipe that nobody writes into."""
        place = self.write(f"home/lan/{SHARE}/system/calendar.ics", "")
        place.unlink()
        place.symlink_to(self.write("srv/other.ics", MEETING))
        self.assertFalse(calendars.in_use(self.root))
        place.unlink()
        os.mkfifo(place)
        self.assertFalse(calendars.in_use(self.root))

    def test_a_file_without_an_end(self) -> None:
        """An account can make it in a second, and the look at the whole computer reads it."""
        read = []

        class File(io.FileIO):
            def read(self, size: int = -1) -> bytes:
                read.append(size)
                return super().read(size)

        self.enterContext(mock.patch.object(calendars, "MOST", 4096))
        for name, wanted in ((f"{SHARE}/system/calendar.ics", True), (f"{CONFIG}/goa-1.0/accounts.conf", False),
                             (f"{CONFIG}/evolution/sources/0a1b.source", False)):
            with self.subTest(name=name), mock.patch.object(calendars, "open", lambda file, mode: File(file, "r"), create=True):
                path = self.write(f"home/lan/{name}", EMPTY)
                os.truncate(path, 1 << 18)
                self.assertEqual(calendars.in_use(self.root), wanted, "nobody knows what else is in it: the calendar stays")
                path.unlink()
        self.assertEqual(read, [4096] * 3)


class WantedTests(unittest.TestCase):
    def wanted(self, text: str, *, here: bool = True) -> tuple[list[str], tuple[str, ...]]:
        with tempfile.TemporaryDirectory() as folder:
            machine = Caramos17(Path(folder) / "one")
            machine.new[MINT].add("clockenstein-calendar", "27")
            machine.new[UBUNTU].add("gnome-calendar", "50")
            if here:
                machine.installed("gnome-calendar")
            machine.publish()
            machine.write("/etc/passwd", "lan:x:1000:1000::/home/lan:/bin/bash\n")
            machine.write(f"/home/lan/{SHARE}/system/calendar.ics", text)
            task = machine.task()
            return [name for name in task.names if "calendar" in name], tuple(task.before.removals)

    def test_the_calendar_with_appointments_stays(self) -> None:
        self.assertEqual(self.wanted(MEETING), (["gnome-calendar"], ()))

    def test_without_appointments_the_new_one_comes(self) -> None:
        self.assertEqual(self.wanted(EMPTY), (["clockenstein-calendar", "gnome-calendar-"], ("gnome-calendar",)))

    def test_a_computer_without_the_old_one(self) -> None:
        self.assertEqual(self.wanted(MEETING, here=False), (["clockenstein-calendar"], ()))


if __name__ == "__main__":
    unittest.main()
