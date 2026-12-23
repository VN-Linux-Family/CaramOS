"""Migration 20261120100200_lunar_calendar: lunar dates in Cinnamon's calendar applet (ticket H-1178)."""

from __future__ import annotations

import csv
import datetime
import hashlib
import importlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import cinnamon_patches
from caramos_ota_update.context import MigrationContext

ROOT = Path(__file__).parents[1]
migration = importlib.import_module("caramos_ota_update.migrations.20261120100200_lunar_calendar.migration")

# The lines of Cinnamon 6.6.4's calendar@cinnamon.org that the blocks go after, with their neighbours.
CALENDAR_JS = """const St = imports.gi.St;
const Clutter = imports.gi.Clutter;

const MSECS_IN_DAY = 24 * 60 * 60 * 1000;
const WEEKDATE_HEADER_WIDTH_DIGITS = 3;

class Calendar {
    _update(forceReload) {
        let iter = new Date();
        while (true) {
            let group = new Cinnamon.Stack();
            let button = new St.Button({ label: iter.getDate().toString() });
            group.add_actor(button);

            let dot_box = new Cinnamon.GenericContainer({ style_class: "calendar-day-event-dot-box" });
            group.add_actor(dot_box);

            let iterStr = iter.toUTCString();
        }
    }
}
"""
APPLET_JS = """const GLib = imports.gi.GLib;
const Calendar = require('./calendar');

class CinnamonCalendarApplet extends Applet.TextApplet {
    constructor() {
            this._date = new St.Label({ style_class: "calendar-today-date-label" });
            this.go_home_button.add_actor(this._date);

            this._calendar = new Calendar.Calendar(this.settings, this.events_manager);
    }

    _updateClockAndDate() {
        let dateFormattedTooltip = this.clock.get_clock_for_format(DATE_FORMAT_FULL).capitalize();
        this._day.set_text(dayFormatted);
        this._date.set_text(dateFormattedShort);
        this.set_applet_tooltip(dateFormattedTooltip);
    }
}
"""

# (Gregorian date, lunar day, month, year, leap): Tết, leap months, Mid-Autumn, and the years when Vietnam's
# calendar (UTC+7) and China's (UTC+8) disagree.
KNOWN_DATES = (
    ((17, 2, 2026), (1, 1, 2026, False)),     # Tết Bính Ngọ
    ((16, 2, 2026), (29, 12, 2025, False)),   # giao thừa: no 30th in tháng Chạp of Ất Tỵ
    ((29, 1, 2025), (1, 1, 2025, False)),
    ((10, 2, 2024), (1, 1, 2024, False)),
    ((22, 1, 2023), (1, 1, 2023, False)),
    ((22, 3, 2023), (1, 2, 2023, True)),      # tháng 2 nhuận
    ((25, 7, 2025), (1, 6, 2025, True)),      # tháng 6 nhuận
    ((23, 5, 2020), (1, 4, 2020, True)),      # tháng 4 nhuận
    ((25, 9, 2026), (15, 8, 2026, False)),    # Trung thu
    ((17, 2, 2007), (1, 1, 2007, False)),     # China: 18 February
    ((21, 1, 1985), (1, 1, 1985, False)),     # China: 20 February
    ((6, 2, 2027), (1, 1, 2027, False)),
    ((20, 11, 2026), (12, 10, 2026, False)),
)


def lunar_months() -> list[list]:
    """(first Gregorian day, lunar year, month, 1 for a leap month, days) of every lunar month 1900-2199."""
    with (ROOT / "tests/data/lunar-months.tsv").open(encoding="utf-8") as file:
        rows = csv.reader((line for line in file if not line.startswith("#")), delimiter="\t")
        return [[first, *map(int, numbers)] for first, *numbers in rows]


class LunarAlgorithmTests(unittest.TestCase):
    def js(self, expression: str) -> object:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        script = migration.LUNAR_JS + f"\nprocess.stdout.write(JSON.stringify({expression}));\n"
        return json.loads(subprocess.run([node, "-e", script], check=True, capture_output=True, text=True).stdout)

    def test_known_dates(self) -> None:
        dates = [list(date) for date, _lunar in KNOWN_DATES]
        found = self.js(f"{json.dumps(dates)}.map(([d, m, y]) => caramosLunar(d, m, y))")
        for (date, (day, month, year, leap)), lunar in zip(KNOWN_DATES, found):
            with self.subTest(date=date):
                self.assertEqual({"day": day, "month": month, "year": year, "leap": leap}, lunar)

    def test_every_day_of_the_list(self) -> None:
        # Every day of the lunar months 1900-2199, against the list that tools/lunar wrote together with the table. The
        # Xfce edition's two copies (Python, C) and the patch of caramos-settings-cinnamon are held to the same list.
        months = lunar_months()
        found = self.js(f"""(() => {{
            const wrong = [];
            for (const [first, year, month, leap, length] of {json.dumps(months)}) {{
                for (let day = 1; day <= length; day++) {{
                    const date = new Date(Date.parse(first + 'T00:00:00Z') + (day - 1) * 86400000);
                    const l = caramosLunar(date.getUTCDate(), date.getUTCMonth() + 1, date.getUTCFullYear());
                    if (!l || l.day !== day || l.month !== month || l.year !== year || l.leap !== (leap === 1))
                        wrong.push([first, day, l]);
                }}
            }}
            return wrong.slice(0, 5);
        }})()""")
        self.assertEqual([], found)

    def test_the_list_leaves_no_day_out(self) -> None:
        months = lunar_months()
        self.assertEqual(3712, len(months))
        for (first, *_, length), (after, *_rest) in zip(months, months[1:]):
            self.assertIn(length, (29, 30))
            self.assertEqual(datetime.date.fromisoformat(first) + datetime.timedelta(days=length),
                             datetime.date.fromisoformat(after))

    def test_outside_the_table(self) -> None:
        # A person can page the calendar past it: no lunar date and no words, and nothing is thrown.
        self.assertEqual({"day": 1, "month": 1, "year": 1800, "leap": False}, self.js("caramosLunar(25, 1, 1800)"))
        outside = "[[24, 1, 1800], [31, 12, 1799], [1, 1, 1], [1, 1, 2201], [31, 12, 275760], [29, 2, 2023], [0, 1, 2026]," \
                  " [1, 13, 2026], [1, 1, NaN]]"
        self.assertEqual([None] * 9, self.js(f"{outside}.map(([d, m, y]) => caramosLunar(d, m, y))"))
        self.assertEqual(["", ""], self.js("[caramosLunarText(new Date(2300, 0, 1), 'vi'),"
                                           " caramosLunarText(new Date(1700, 0, 1), 'C')]"))

    def test_the_cell_of_a_day(self) -> None:
        # The block that draws a cell, run with stand-ins for Cinnamon's widgets.
        cell = next(block for name, _anchor, block in migration.PATCHES if "caramosLunarLabel" in block)
        found = self.js("""(() => {
            const Clutter = { ActorAlign: { CENTER: 2 } };
            const St = { Label: function (options) { Object.assign(this, options); },
                         BoxLayout: function () { this.children = []; this.add_actor = a => this.children.push(a); } };
            const draw = (iter, hover) => {
                const button = { hover: hover, set_child(child) { this.child = child; }, connect() {} };
                const dot_box = {};
                (function () { %s }).call({ _selectedDate: iter });
                const [day, lunar] = button.child.children;
                return [day.text, lunar.text, lunar.style, lunar.opacity === undefined ? 255 : lunar.opacity];
            };
            return [new Date(2026, 10, 9), new Date(2026, 10, 20), new Date(2026, 10, 23), new Date(2300, 0, 1),
                    new Date(1600, 0, 1)].map(date => draw(date, false));
        })()""" % cell)
        plain, orange = "font-size: 0.72em; font-weight: normal;", "font-size: 0.72em; font-weight: normal; color: #e8930c;"
        self.assertEqual([["9", "1/10", orange, 255], ["20", "12", plain, 150], ["23", "15", orange, 255],
                          ["1", "", plain, 150], ["1", "", plain, 150]], found)

    def test_year_names(self) -> None:
        self.assertEqual(["Bính Ngọ", "Ất Tỵ", "Giáp Thìn", "Canh Tý", "Đinh Mùi", "Giáp Tý", "Quý Hợi"],
                         self.js("[2026, 2025, 2024, 2020, 2027, 4, 3].map(caramosLunarYearName)"))

    def test_vietnamese_date(self) -> None:
        self.assertEqual(["20 tháng 11 năm 2026", "1 tháng 1 năm 2027"],
                         self.js("[new Date(2026, 10, 20), new Date(2027, 0, 1)].map(caramosVietnameseDate)"))

    def test_words(self) -> None:
        cases = {
            "new Date(2026, 1, 21), 'vi_VN.UTF-8'": "Âm lịch: mùng 5 tháng Giêng năm Bính Ngọ",
            "new Date(2026, 10, 20), 'vi_VN.UTF-8'": "Âm lịch: 12 tháng 10 năm Bính Ngọ",
            "new Date(2026, 1, 16), 'vi'": "Âm lịch: 29 tháng Chạp năm Ất Tỵ",
            "new Date(2025, 6, 25), 'vi_VN'": "Âm lịch: mùng 1 tháng 6 nhuận năm Ất Tỵ",
            "new Date(2026, 10, 20), 'en_US.UTF-8'": "Lunar calendar: day 12 of month 10, Bính Ngọ year",
            "new Date(2025, 6, 25), 'C'": "Lunar calendar: day 1 of month 6 (leap), Ất Tỵ year",
        }
        for arguments, expected in cases.items():
            with self.subTest(arguments):
                self.assertEqual(expected, self.js(f"caramosLunarText({arguments})"))


class PatchTests(unittest.TestCase):
    def test_calendar(self) -> None:
        new = migration.patched("calendar.js", CALENDAR_JS)
        self.assertEqual(2, new.count(migration.START))
        functions = new.index("function caramosLunar(")
        self.assertLess(new.index("const MSECS_IN_DAY"), functions)
        self.assertLess(functions, new.index("class Calendar"))
        # The day's button shows the day of the month with the lunar day under it.
        cell = new.index("button.set_child(caramosDay);")
        self.assertLess(new.index("group.add_actor(dot_box);"), cell)
        self.assertLess(cell, new.index("let iterStr"))
        self.assertEqual(new, migration.patched("calendar.js", new))

    def test_applet(self) -> None:
        new = migration.patched("applet.js", APPLET_JS)
        self.assertEqual(2, new.count(migration.START))
        self.assertLess(new.index("this.go_home_button.add_actor(this._caramosLunar);"),
                        new.index("this._calendar = new Calendar.Calendar"))
        self.assertLess(new.index('dateFormattedTooltip += "\\n" + caramosLunarToday;'),
                        new.index("this.set_applet_tooltip(dateFormattedTooltip);"))
        self.assertLess(new.index("this._date.set_text(dateFormattedShort);"),
                        new.index("this._date.set_text(Calendar.caramosVietnameseDate(new Date()));"))
        self.assertEqual(new, migration.patched("applet.js", new))

    def test_valid_javascript(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        for name, source in (("calendar.js", CALENDAR_JS), ("applet.js", APPLET_JS)):
            with self.subTest(name):
                code = migration.patched(name, source).replace("imports.gi.", "({}).").replace("require(", "(")
                subprocess.run([node, "--check", "-"], input=code, text=True, check=True, capture_output=True)

    def test_other_cinnamon_code_stays(self) -> None:
        changed = CALENDAR_JS.replace("            group.add_actor(dot_box);\n", "            group.add(dot_box);\n")
        self.assertEqual("", migration.patched("calendar.js", changed))
        half = migration.patched("calendar.js", CALENDAR_JS).replace(migration.END, "", 1)
        self.assertEqual("", migration.patched("calendar.js", half))


class RestoreTests(unittest.TestCase):
    def applet(self, calendar: str = CALENDAR_JS, applet: str = APPLET_JS) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        directory = Path(tmp.name)
        (directory / "calendar.js").write_text(calendar, encoding="utf-8")
        (directory / "applet.js").write_text(applet, encoding="utf-8")
        for name in ("calendar.js", "applet.js"):
            (directory / name).chmod(0o644)
        return directory

    def test_both_files(self) -> None:
        directory = self.applet()
        with mock.patch.object(MigrationContext, "log"):
            migration.restore(MigrationContext(), directory)
        self.assertIn(migration.START, (directory / "calendar.js").read_text(encoding="utf-8"))
        self.assertIn(migration.START, (directory / "applet.js").read_text(encoding="utf-8"))
        self.assertEqual(0o644, (directory / "applet.js").stat().st_mode & 0o777)

    def test_both_or_neither(self) -> None:
        # The applet calls the calendar's function: one file alone would break it.
        directory = self.applet(applet=APPLET_JS.replace("this._date.set_text(dateFormattedShort);", "x();"))
        logged: list[str] = []
        with mock.patch.object(MigrationContext, "log", side_effect=logged.append):
            migration.restore(MigrationContext(), directory)
        self.assertEqual(CALENDAR_JS, (directory / "calendar.js").read_text(encoding="utf-8"))
        self.assertTrue(any(line.startswith("warning:") for line in logged), logged)

    # --- a block that an earlier release put in ---

    def older(self, calendar: str = CALENDAR_JS, edit=lambda text: text) -> tuple[Path, Path, str]:
        """An applet folder whose calendar.js has another calculation and another cell of ours, dpkg's folder that
        records `calendar`, and what calendar.js holds. The blocks are made up: tools/build/tests checks the real
        checksums."""
        blocks = {f"const MSECS_IN_DAY = 24 * 60 * 60 * 1000;\n":
                  f"\n{migration.START}: older\nfunction caramosLunar() {{ return 'lịch cũ'; }}\n{migration.END}\n",
                  "            group.add_actor(dot_box);\n":
                  f"            {migration.START}: older\n\n            old();\n            {migration.END}\n"}
        text = calendar
        for anchor, block in blocks.items():
            text = text.replace(anchor, anchor + block)
        known = "".join(block.lstrip("\n") for block in blocks.values())
        patcher = mock.patch.object(migration, "OLDER_BLOCKS", {hashlib.sha256(known.encode()).hexdigest()})
        patcher.start()
        self.addCleanup(patcher.stop)
        text = edit(text)
        directory = self.applet(text, migration.patched("applet.js", APPLET_JS))
        info = directory / "info"
        info.mkdir()
        md5 = hashlib.md5(calendar.encode(), usedforsecurity=False).hexdigest()
        (info / "cinnamon-common.md5sums").write_text(
            f"0123456789abcdef0123456789abcdef  usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js\n"
            f"{md5}  usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js\n", encoding="utf-8")
        return directory, info, text

    def restored(self, directory: Path, info: Path, **options: bool) -> tuple[str, list[str]]:
        logged: list[str] = []
        with mock.patch.object(MigrationContext, "log", side_effect=logged.append):
            migration.restore(MigrationContext(**options), directory, info)
        return (directory / "calendar.js").read_text(encoding="utf-8"), logged

    def test_an_older_block_becomes_the_new_one(self) -> None:
        directory, info, _text = self.older()
        applet = (directory / "applet.js").read_text(encoding="utf-8")
        new, logged = self.restored(directory, info)
        self.assertEqual(migration.patched("calendar.js", CALENDAR_JS), new)
        self.assertEqual(applet, (directory / "applet.js").read_text(encoding="utf-8"))
        self.assertEqual(0o644, (directory / "calendar.js").stat().st_mode & 0o777)
        self.assertEqual([f"put the new lunar calendar into {directory / 'calendar.js'}"], logged)
        self.assertEqual((new, ["the calendar shows lunar dates already"]), self.restored(directory, info))

    def test_dry_run_of_the_older_block(self) -> None:
        directory, info, text = self.older()
        self.assertEqual(text, self.restored(directory, info, dry_run=True)[0])

    def test_a_calendar_that_a_person_edited_stays(self) -> None:
        edits = {"outside the blocks": lambda text: text.replace("WIDTH_DIGITS = 3", "WIDTH_DIGITS = 4"),
                 "in a block": lambda text: text.replace("old();", "mine();"),
                 "between the blocks and their marks": lambda text: text.replace(migration.END, "", 1),
                 "an empty line more": lambda text: text.replace("class Calendar {", "\nclass Calendar {")}
        for name, edit in edits.items():
            with self.subTest(name):
                directory, info, text = self.older(edit=edit)
                stays, logged = self.restored(directory, info)
                self.assertEqual(text, stays)
                self.assertEqual(1, len(logged), logged)
                self.assertTrue(logged[0].startswith("warning:"), logged)

    def test_without_dpkgs_record_the_older_block_stays(self) -> None:
        # Nobody can say then whether the rest of the file is Cinnamon's own.
        directory, info, text = self.older()
        (info / "cinnamon-common.md5sums").unlink()
        stays, logged = self.restored(directory, info)
        self.assertEqual(text, stays)
        self.assertTrue(logged[0].startswith("warning:"), logged)

    def test_both_or_neither_with_an_older_block(self) -> None:
        directory, info, text = self.older()
        (directory / "applet.js").write_text("another applet\n", encoding="utf-8")
        stays, logged = self.restored(directory, info)
        self.assertEqual(text, stays)
        self.assertEqual(1, len(logged), logged)
        self.assertTrue(logged[0].startswith("warning: the calendar applet in"), logged)

    def test_a_write_that_is_cut_leaves_the_file_whole(self) -> None:
        directory, info, text = self.older()
        before = sorted(path.name for path in directory.iterdir())
        with mock.patch.object(migration.os, "replace", side_effect=OSError("cut")), self.assertRaises(OSError):
            self.restored(directory, info)
        self.assertEqual(text, (directory / "calendar.js").read_text(encoding="utf-8"))
        self.assertEqual(before, sorted(path.name for path in directory.iterdir()))
        self.assertEqual(migration.patched("calendar.js", CALENDAR_JS), self.restored(directory, info)[0])

    def test_the_content_is_on_the_disk_before_the_name_moves(self) -> None:
        directory, info, _text = self.older()
        calls = mock.Mock()
        calls.fsync.side_effect = os.fsync
        calls.replace.side_effect = os.replace
        with mock.patch.object(migration.os, "fsync", calls.fsync), \
                mock.patch.object(migration.os, "replace", calls.replace):
            self.restored(directory, info)
        self.assertEqual(["fsync", "replace"], [call[0] for call in calls.mock_calls])

    def test_the_known_older_blocks(self) -> None:
        # Three forms were on computers before 1.7.0 (tools/build/tests/test_lunar_forms.py makes them from the git
        # history); today's block is not one of them.
        self.assertEqual(3, len(migration.OLDER_BLOCKS))
        _rest, blocks = migration.without_blocks(migration.patched("calendar.js", CALENDAR_JS))
        self.assertNotIn(hashlib.sha256(blocks.encode()).hexdigest(), migration.OLDER_BLOCKS)

    def test_dry_run(self) -> None:
        directory = self.applet()
        with mock.patch.object(MigrationContext, "log"):
            migration.restore(MigrationContext(dry_run=True), directory)
        self.assertEqual(CALENDAR_JS, (directory / "calendar.js").read_text(encoding="utf-8"))

    def test_without_the_applet(self) -> None:
        logged: list[str] = []
        with mock.patch.object(MigrationContext, "log", side_effect=logged.append):
            migration.restore(MigrationContext(), Path("/nonexistent/calendar@cinnamon.org"))
        self.assertIn("nothing to change", logged[0])

    def test_after_a_cinnamon_update(self) -> None:
        with mock.patch.object(cinnamon_patches, "restore_taskbar"), \
                mock.patch.object(cinnamon_patches, "restore_wallpaper_collection_name"), \
                mock.patch.object(migration, "restore") as restore:
            cinnamon_patches.restore(MigrationContext(), {"20261120100200_lunar_calendar"})
            restore.assert_called_once()
            restore.reset_mock()
            cinnamon_patches.restore(MigrationContext(), set())
            restore.assert_not_called()
        triggers = (ROOT / "debian/triggers").read_text(encoding="utf-8")
        self.assertIn("interest-noawait /usr/share/cinnamon/applets/calendar@cinnamon.org\n", triggers)

    def test_manifest(self) -> None:
        manifest = json.loads((Path(migration.__file__).parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["cinnamon"], manifest["desktops"])
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))


if __name__ == "__main__":
    unittest.main()
