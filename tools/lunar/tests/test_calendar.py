# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Vietnam Linux Family
"""The table and the four places that read it, checked against each other and known facts.

The control center of the Xfce edition has the reader in Python and in C, and the calendar of the Cinnamon panel
has it in JavaScript: in the migration of caramos-ota and in the patch of caramos-desktop. The words that they make
out of a date are tested in the packages.
"""

import calendar
import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import lunar_table as gen

sys.path.insert(0, str(gen.REPO / gen.OTA / "usr/share/caramos-ota/xfce/control-center"))

from caramos_xfce_cc import lunar

PYTHON, MIGRATION, PATCH, C = (gen.REPO / name for name in gen.READERS)

FIRST_DAY = datetime.date(1799, 1, 1)
LAST_DAY = datetime.date(2201, 12, 31)

# First day of the lunar year in Vietnam. In 2005 the new moon was on 8 February
# at 22:28 UT, so the year began on 9 February in Vietnam (and in China).
TET = {
    1968: (1, 29), 1985: (1, 21), 2000: (2, 5), 2005: (2, 9), 2007: (2, 17),
    2013: (2, 10), 2025: (1, 29), 2026: (2, 17), 2027: (2, 6), 2030: (2, 2),
}
LEAP = {  # Leap month of the year.
    1985: 2, 2004: 2, 2006: 7, 2009: 5, 2012: 4, 2014: 9, 2017: 6, 2020: 4,
    2023: 2, 2025: 6, 2033: 11,
}


def days(first, last):
    for n in range(first.toordinal(), last.toordinal() + 1):
        yield datetime.date.fromordinal(n)


def python_line(day):
    """One result in the form that dump.c and dump.js also print."""
    got = lunar.of(day)
    if got is None:
        return "%d-%d-%d none" % (day.year, day.month, day.day)
    return "%d-%d-%d %d %d %d %d" % (
        day.year, day.month, day.day, got.day, got.month, got.year, got.leap)


def months_seen_by_reader():
    """Every month as (first Gregorian day, year, month, leap, [day numbers])."""
    months = []
    for day in days(FIRST_DAY, LAST_DAY):
        got = lunar.of(day)
        if got is None:
            continue
        name = (got.year, got.month, got.leap)
        if not months or months[-1][1:4] != name:
            months.append((day,) + name + ([],))
        months[-1][4].append(got.day)
    return months


def javascript(path):
    """The lunar functions of the migration or of the patch, without what is around them."""
    text = path.read_text(encoding="utf-8")
    if path == PATCH:
        text = "".join(line[1:] for line in text.splitlines(keepends=True) if line.startswith("+"))
    functions = text[text.index("const CARAMOS_LUNAR_FIRST_YEAR"):]
    return re.split(r'"""|// CARAMOS_LUNAR_END', functions, maxsplit=1)[0].rstrip() + "\n"


class Facts(unittest.TestCase):
    def test_first_day_of_the_year(self):
        for year, (month, day) in TET.items():
            with self.subTest(year=year):
                got = lunar.lunar_date(day, month, year)
                self.assertEqual((got.day, got.month, got.year, got.leap),
                                 (1, 1, year, False))

    def test_leap_months(self):
        found = {y: m for _, y, m, leap, _ in months_seen_by_reader() if leap}
        self.assertEqual({y: found.get(y) for y in LEAP}, LEAP)
        for year in range(2004, 2027):
            self.assertEqual(found.get(year), LEAP.get(year), year)


class Structure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.months = months_seen_by_reader()

    def test_months_have_29_or_30_days_counted_without_gaps(self):
        for first, year, month, leap, numbers in self.months:
            self.assertIn(len(numbers), (29, 30))
            self.assertEqual(numbers, list(range(1, len(numbers) + 1)), first)

    def test_years_have_12_or_13_months_in_order(self):
        self.assertEqual({m[1] for m in self.months}, set(range(1800, 2200)))
        for year in range(1800, 2200):
            names = [(m[2], m[3]) for m in self.months if m[1] == year]
            plain = [month for month, leap in names if not leap]
            self.assertEqual(plain, list(range(1, 13)), year)
            for place, (month, leap) in enumerate(names):
                if leap:
                    self.assertEqual(names[place - 1], (month, False), year)
            self.assertIn(len(names), (12, 13))

    def test_covered_days_are_one_unbroken_run(self):
        covered = [d for d in days(FIRST_DAY, LAST_DAY) if lunar.of(d)]
        self.assertEqual(len(covered), (covered[-1] - covered[0]).days + 1)
        self.assertEqual(covered[0], self.months[0][0])
        self.assertEqual(len(covered), sum(len(m[4]) for m in self.months))

    def test_month_11_holds_the_solstice(self):
        count = 0
        for term in gen.all_major_terms():
            if term.longitude != 270:
                continue
            day = datetime.date.fromordinal(term.day)
            got = lunar.of(day)
            if got is not None:
                count += 1
                self.assertEqual((got.month, got.leap), (11, False), day)
        self.assertEqual(count, 400)

    def test_months_begin_on_the_day_of_the_new_moon(self):
        starts = [m[0].toordinal() for m in self.months]
        moved = {day.toordinal(): shift
                 for (kind, day), shift in gen.DECISIONS.items()
                 if kind == "new moon"}
        moons = [m.day + moved.get(m.day, 0) for m in gen.all_new_moons()
                 if starts[0] <= m.day <= starts[-1]]
        self.assertEqual(starts, moons)

    def test_only_days_too_close_to_call_are_decided_by_hand(self):
        events = {(e.kind, datetime.date.fromordinal(e.day)): e
                  for e in gen.all_new_moons() + gen.all_major_terms()}
        for key, shift in gen.DECISIONS.items():
            with self.subTest(event=key):
                minutes = gen.minutes_after_midnight(events[key])
                self.assertLess(abs(minutes), 0.5)
                self.assertEqual(shift, -1 if minutes >= 0 else 1)

    def test_leap_months_have_no_major_term(self):
        terms = {t.day for t in gen.all_major_terms()}
        for first, year, month, leap, numbers in self.months:
            if leap:
                start = first.toordinal()
                self.assertFalse(terms & set(range(start, start + len(numbers))), first)

    def test_no_month_comes_twice(self):
        self.assertEqual(len({m[1:4] for m in self.months}), len(self.months))


class OutsideTheTable(unittest.TestCase):
    def test_nothing_for_impossible_or_far_dates(self):
        for year, month, day in ((2023, 2, 29), (1900, 2, 29), (2000, 0, 1), (2000, 13, 1),
                                 (2000, 4, 31), (2000, 1, 0), (0, 1, 1), (-5, 1, 1),
                                 (1799, 12, 31), (2201, 1, 1), (99999, 1, 1)):
            self.assertIsNone(lunar.lunar_date(day, month, year), (year, month, day))

    def test_edges(self):
        self.assertIsNone(lunar.lunar_date(24, 1, 1800))
        self.assertEqual(tuple(lunar.lunar_date(25, 1, 1800)), (1, 1, 1800, False))
        self.assertEqual(tuple(lunar.lunar_date(16, 1, 2200))[1:], (12, 2199, False))
        self.assertIsNone(lunar.lunar_date(15, 2, 2200))


class Generator(unittest.TestCase):
    def test_every_copy_is_what_the_generator_writes(self):
        """The table in the four readers, and the months in the tests of the three packages. A copy that differs:
        tools/lunar/lunar_table.py --write"""
        self.assertEqual(sorted(gen.build_table()), list(range(1800, 2200)))
        self.assertEqual(gen.differing(), [])

    def test_a_changed_number_is_found(self):
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder)
            for name in (*gen.READERS, *gen.MONTHS):
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(gen.REPO / name, copy / name)
            self.assertEqual(gen.differing(copy), [])
            for name, old, new in ((next(iter(gen.READERS)), "0x4ad518", "0x4ad519"),
                                   (gen.MONTHS[0], "\t30\n", "\t29\n")):
                text = (copy / name).read_text(encoding="utf-8")
                self.assertIn(old, text)
                (copy / name).write_text(text.replace(old, new, 1), encoding="utf-8")
                self.assertEqual(gen.differing(copy), [name])
                gen.write(copy)
                self.assertEqual((copy / name).read_text(encoding="utf-8"), text)

    def test_uncertain_days_is_what_the_generator_prints(self):
        out = subprocess.run([sys.executable, os.path.join(ROOT, "lunar_table.py"), "--uncertain"],
                             check=True, capture_output=True, text=True).stdout
        self.assertEqual(Path(ROOT, "uncertain-days.txt").read_text(encoding="utf-8"), out)

    def test_uncertain_events_are_those_within_5_minutes_of_midnight(self):
        events = gen.all_new_moons() + gen.all_major_terms()
        expected = set()
        for event in events:
            local = event.ut + 0.5 + 7 / 24
            if abs(local - round(local)) * 1440 <= 5:
                expected.add(event)
        self.assertTrue(expected)
        self.assertEqual(set(gen.uncertain_events()), expected)

    def test_a_decision_moves_the_day(self):
        moon = next(m for m in gen.all_new_moons()
                    if m.day == datetime.date(2026, 2, 17).toordinal())
        moved = gen.build_table({("new moon", datetime.date(2026, 2, 17)): 1})
        self.assertEqual(moon.day, datetime.date(2026, 2, 17).toordinal())
        self.assertEqual(moved[2026] & 63, (gen.build_table()[2026] & 63) + 1)


class SameInEveryPlace(unittest.TestCase):
    """C and JavaScript print each day of the range; Python must say the same."""

    @classmethod
    def setUpClass(cls):
        cls.expected = [python_line(d) for d in days(FIRST_DAY, LAST_DAY)]
        # Impossible dates must be refused alike.
        for y in (1900, 2000, 2023, 2024):
            for m, d in ((0, 1), (13, 1), (2, 0), (2, 29), (2, 30), (4, 31), (1, 32)):
                valid = 1 <= m <= 12 and 1 <= d <= calendar.monthrange(y, m)[1]
                cls.expected.append(python_line(datetime.date(y, m, d)) if valid
                                    else "%d-%d-%d none" % (y, m, d))

    def compare(self, command):
        out = subprocess.run(command, check=True, capture_output=True, text=True)
        self.assertEqual(out.stderr, "")
        lines = out.stdout.splitlines()
        self.assertEqual(len(lines), len(self.expected))
        for got, want in zip(lines, self.expected):
            self.assertEqual(got, want)

    def test_c(self):
        with tempfile.TemporaryDirectory() as folder:
            program = os.path.join(folder, "dump")
            subprocess.run(
                ["cc", "-std=c99", "-pedantic", "-Wall", "-Wextra", "-Werror",
                 "-fsanitize=undefined,address", "-I", str(C.parent), "-o", program,
                 os.path.join(HERE, "dump.c"), str(C)],
                check=True)
            self.compare([program])

    def compare_javascript(self, engine):
        with tempfile.TemporaryDirectory() as folder:
            program = os.path.join(folder, "dump.js")
            Path(program).write_text(javascript(MIGRATION) + Path(HERE, "dump.js").read_text(encoding="utf-8"),
                                     encoding="utf-8")
            self.compare([engine, program])

    def test_the_patch_has_the_functions_of_the_migration(self):
        self.assertEqual(javascript(PATCH), javascript(MIGRATION))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_node(self):
        self.compare_javascript("node")

    @unittest.skipUnless(shutil.which("gjs"), "gjs is not installed")
    def test_gjs(self):
        """gjs is the engine that CJS was forked from."""
        self.compare_javascript("gjs")

    @unittest.skipUnless(shutil.which("cjs"), "cjs is not installed")
    def test_cjs(self):
        self.compare_javascript("cjs")


if __name__ == "__main__":
    unittest.main()
