"""Vietnamese dates the Vietnamese way, and the Files icon on the desktop called "Tệp tin" (migration
20261210180000_vietnamese_dates_and_files_icon).

Mint's Vietnamese catalogs left Cinnamon's lock screen in the English order, "Thứ năm, Tháng 12 10", and glibc's vi_VN
names the month "Tháng 12", with a capital in the middle of the line. po/cinnamon-desktop and po/cinnamon hold only the
changed formats (gettext looks in vi_VN before vi, message by message)."""

from __future__ import annotations

import hashlib
import importlib
import locale
import os
import pwd
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

import iso_1x

ROOT = Path(__file__).resolve().parents[1]
SKEL_FILES = iso_1x.COMMON / "etc/skel/Desktop/nemo.desktop"
MIGRATION_ID = "20261210180000_vietnamese_dates_and_files_icon"
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")
# 10 December 2026, a Thursday, 17:33:05.
WHEN = time.struct_time((2026, 12, 10, 17, 33, 5, 3, 344, 0))
CONVERSION = re.compile(r"%-?[A-Za-z]")


def messages(domain: str) -> dict[str, str]:
    text = (ROOT / "po" / domain / "vi_VN.po").read_text(encoding="utf-8")
    found, msgid = {}, None
    for line in text.splitlines():
        if line.startswith("msgid "):
            msgid = line[7:-1]
        elif line.startswith("msgstr ") and msgid:
            found[msgid] = line[8:-1]
    return found


class CatalogTests(unittest.TestCase):
    def test_the_month_by_its_number(self) -> None:
        for domain in ("cinnamon-desktop", "cinnamon"):
            for msgid, msgstr in messages(domain).items():
                if "%B" not in msgid:   # not a date
                    continue
                self.assertNotIn("%B", msgstr, msgid)
                self.assertIn("tháng %-m", msgstr, msgid)
                # Every other part of the format stays: the time, the year, AM/PM.
                self.assertEqual(sorted(set(CONVERSION.findall(msgid)) - {"%B", "%-e"}),
                                 sorted(set(CONVERSION.findall(msgstr)) - {"%-m", "%-e"}), msgid)

    def test_the_button_that_restarts_all_the_same(self) -> None:
        """Mint's says "Bỏ qua hoặc tiếp tục": "ignore or continue"."""

        self.assertEqual("Bỏ qua và tiếp tục", messages("cinnamon")["Ignore and continue"])

    def test_what_people_read(self) -> None:
        cases = {
            ("cinnamon-desktop", "%A, %B %-e"): "Thursday, 10 tháng 12",  # the lock screen
            ("cinnamon-desktop", "%A %B %-e, %R"): "Thursday 17:33, 10 tháng 12",  # the taskbar clock
            ("cinnamon-desktop", "%A %B %-e, %-l:%M %p"): "Thursday 10 tháng 12, 5:33 PM",
            ("cinnamon", "%A, %B %-e, %Y"): "Thursday, ngày 10 tháng 12 năm 2026",  # the clock's tooltip
            ("cinnamon", "%B %-e, %Y"): "10 tháng 12 năm 2026",  # the date at the top of the calendar
        }
        before = locale.setlocale(locale.LC_TIME)
        locale.setlocale(locale.LC_TIME, "C.UTF-8")  # English day names, whatever the test runs in
        self.addCleanup(locale.setlocale, locale.LC_TIME, before)
        for (domain, msgid), expected in cases.items():
            self.assertEqual(expected, time.strftime(messages(domain)[msgid], WHEN), msgid)

    def test_the_formats_mint_translates(self) -> None:
        # The messages of Cinnamon 6.6 and cinnamon-desktop 6.6 with a date (Mint's catalogs, checked on 1.5.4).
        self.assertEqual({"%A, %B %-e", "%A %B %-e, %R", "%A %B %-e, %R:%S", "%A %B %-e, %-l:%M %p",
                          "%A %B %-e, %-l:%M:%S %p"}, set(messages("cinnamon-desktop")))
        self.assertEqual({"%A, %B %-e, %Y", "%B %-e, %Y"}, {msgid for msgid in messages("cinnamon") if "%B" in msgid})


class FilesIconTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.new = SKEL_FILES.read_text(encoding="utf-8")
        self.old = "".join(line for line in self.new.splitlines(keepends=True)
                           if not line.startswith(("Name[vi]=Tệp tin", "Comment[vi]=Truy cập")))
        self.skel = self.root / "etc/skel/Desktop"
        self.home_root = self.root / "home"
        self.users = []
        for name in ("an", "binh"):
            home = self.home_root / name
            home.mkdir(parents=True)
            self.users.append(pwd.struct_passwd((name, "x", os.getuid(), os.getgid(), name, str(home), "/bin/bash")))
        self.logged_in: set[str] = set()
        self.queued: list[tuple[str, str]] = []
        for name, value in {"SKEL_DESKTOP": self.skel, "PASSWD_HOME_ROOT": self.home_root,
                            "_desktop_users": lambda: self.users}.items():
            patcher = mock.patch.object(migration, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, value in {
            "logged_in": lambda uid: any(u.pw_uid == uid and u.pw_name in self.logged_in for u in self.users),
            "queue_for_login": lambda context, mig, action, user, uid: self.queued.append((mig, action, user)),
        }.items():
            patcher = mock.patch.object(migration.deferred, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def launcher(self, folder: Path, text: str) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "nemo.desktop"
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
        return path

    def test_the_iso_copy_is_the_shipped_one_with_two_lines(self) -> None:
        self.assertEqual(migration.OLD_SHA256, hashlib.sha256(self.old.encode()).hexdigest())
        self.assertEqual(self.new, migration.with_vietnamese(self.old))
        self.assertIn("\nName[vi]=Tệp tin\nName[zh_CN]=文件\n", self.new)
        self.assertEqual(1, self.new.count("Name[vi]=Tệp tin"))  # in [Desktop Entry], not in an action

    def test_skel_and_each_desktop(self) -> None:
        skel = self.launcher(self.skel, self.old)
        an = self.launcher(self.home_root / "an/Desktop", self.old)
        (self.home_root / "binh/.config").mkdir()
        (self.home_root / "binh/.config/user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Màn hình nền"\n')
        binh = self.launcher(self.home_root / "binh/Màn hình nền", self.old)
        migration.run(MigrationContext())
        for path in (skel, an, binh):
            self.assertEqual(self.new, path.read_text(encoding="utf-8"), path)
            self.assertEqual(0o755, path.stat().st_mode & 0o777, path)
        self.assertEqual([], list(an.parent.glob(".nemo.desktop.*")))
        self.assertEqual([], self.queued)

    def test_a_launcher_changed_or_linked_stays(self) -> None:
        changed = self.launcher(self.home_root / "an/Desktop", self.old.replace("Exec=nemo %U", "Exec=nemo -w %U"))
        target = self.launcher(self.root / "elsewhere", self.old)
        (self.home_root / "binh/Desktop").mkdir()
        (self.home_root / "binh/Desktop/nemo.desktop").symlink_to(target)
        migration.run(MigrationContext())
        self.assertIn("Exec=nemo -w %U", changed.read_text(encoding="utf-8"))
        self.assertNotIn("Tệp tin", changed.read_text(encoding="utf-8"))
        self.assertEqual(self.old, target.read_text(encoding="utf-8"))

    def test_a_second_run_keeps_what_the_first_did(self) -> None:
        an = self.launcher(self.home_root / "an/Desktop", self.old)
        migration.run(MigrationContext())
        context = MigrationContext()
        with mock.patch.object(context, "log") as log:
            migration.run(context)
        self.assertEqual(self.new, an.read_text(encoding="utf-8"))
        self.assertIn(mock.call(f"keep {an}: it has its Vietnamese name"), log.call_args_list)

    def test_a_dry_run_changes_nothing(self) -> None:
        an = self.launcher(self.home_root / "an/Desktop", self.old)
        migration.run(MigrationContext(dry_run=True))
        self.assertEqual(self.old, an.read_text(encoding="utf-8"))

    def test_an_open_session_waits_for_the_next_login(self) -> None:
        """On Xfce a launcher runs only while its stored checksum matches: the copy changes at the next login, and
        caramos-trust-desktop-launchers then stores the new checksum (the file matches /etc/skel)."""
        self.logged_in.add("an")
        binh = self.users[1]  # the test runs as one user: binh gets another uid to be told apart from an
        self.users[1] = pwd.struct_passwd((*binh[:2], binh.pw_uid + 1, *binh[3:]))
        an = self.launcher(self.home_root / "an/Desktop", self.old)
        migration.run(MigrationContext())
        self.assertEqual(self.old, an.read_text(encoding="utf-8"))
        self.assertEqual([(MIGRATION_ID, migration.LOGIN_STEP, "an")], self.queued)
        self.assertIs(migration.name_files_at_login, migration.LOGIN_ACTIONS[migration.LOGIN_STEP])
        session = migration.deferred.Session("an", os.getuid(), self.home_root / "an", "xfce")
        migration.name_files_at_login(session)
        self.assertEqual(self.new, an.read_text(encoding="utf-8"))

    def test_runs_on_both_editions(self) -> None:
        manifest = (Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8")
        self.assertNotIn('"desktops"', manifest)
        self.assertIn('"unattended": "anytime"', manifest)


if __name__ == "__main__":
    unittest.main()
