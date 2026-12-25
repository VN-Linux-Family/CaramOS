# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Vietnam Linux Family
"""The astronomy of lunar_table.py against worked examples and published times."""

import datetime
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import lunar_table as gen
import second_opinion

MINUTE = 1 / 1440


def jd(year, month, day, hour=0, minute=0, second=0):
    """Julian Day of a Gregorian date and time (no time scale implied)."""
    ordinal = datetime.date(year, month, day).toordinal()
    return ordinal + 1721424.5 + (hour * 3600 + minute * 60 + second) / 86400


class WorkedExamples(unittest.TestCase):
    """Numbers printed in Meeus, Astronomical Algorithms, 2nd edition."""

    def test_new_moon_example_49a(self):
        self.assertAlmostEqual(gen.new_moon_tt(-283), 2443192.65118, places=5)

    def test_sun_longitude_example_25b(self):
        expected = 199 + 54 / 60 + 21.818 / 3600
        got = gen.sun_apparent_longitude(jd(1992, 10, 13))
        self.assertLess(abs(got - expected) * 3600, 0.1)

    def test_moon_longitude_example_47a(self):
        got = second_opinion.moon_longitude(jd(1992, 4, 12))
        self.assertAlmostEqual(got, 133.162655, places=5)


class PublishedTimes(unittest.TestCase):
    def test_equinoxes_and_solstices_in_dynamical_time(self):
        """Meeus, table 27.E."""
        for longitude, when in (
            (0, jd(1996, 3, 20, 8, 4, 7)),
            (90, jd(1996, 6, 21, 2, 24, 46)),
            (180, jd(1996, 9, 22, 18, 1, 8)),
            (270, jd(1996, 12, 21, 14, 6, 56)),
            (0, jd(2000, 3, 20, 7, 36, 19)),
            (90, jd(2000, 6, 21, 1, 48, 46)),
            (180, jd(2000, 9, 22, 17, 28, 40)),
            (270, jd(2000, 12, 21, 13, 38, 30)),
        ):
            got = gen.sun_reaches_tt(longitude, when + 3)
            self.assertLess(abs(got - when) * 86400, 30, (longitude, when))

    def test_new_moons_in_universal_time(self):
        """Almanac times, which are rounded to the minute."""
        moons = [m.ut for m in gen.all_new_moons()]
        for when in (
            jd(2000, 2, 5, 13, 3),
            jd(2005, 2, 8, 22, 28),
            jd(2007, 2, 17, 16, 14),
            jd(2025, 1, 29, 12, 36),
            jd(2026, 2, 17, 12, 1),
            jd(2027, 2, 6, 15, 56),
        ):
            nearest = min(moons, key=lambda t: abs(t - when))
            self.assertLess(abs(nearest - when), MINUTE, when)

    def test_delta_t(self):
        """Observed values, in seconds; the polynomials follow them closely."""
        for year, seconds, tolerance in (
            (1800, 13.7, 0.5), (1850, 7.1, 0.5), (1900, -2.7, 0.5),
            (1950, 29.1, 0.5), (1975, 45.5, 0.5), (2000, 63.8, 0.5),
            (2010, 66.1, 1.0),
        ):
            self.assertLess(abs(gen.delta_t(year) - seconds), tolerance, year)

    def test_delta_t_has_no_jumps(self):
        for year in (1860, 1900, 1920, 1941, 1961, 1986, 2005, 2050, 2150):
            step = gen.delta_t(year + 1e-6) - gen.delta_t(year - 1e-6)
            self.assertLess(abs(step), 1.0, year)


class SecondOpinion(unittest.TestCase):
    def test_every_new_moon_agrees_with_the_lunar_theory(self):
        """Chapter 49 against the positions of chapters 47 and 25."""
        worst = 0
        for moon in gen.all_new_moons():
            other = second_opinion.new_moon_tt_near(moon.tt)
            worst = max(worst, abs(other - moon.tt) * 86400)
        self.assertLess(worst, 60)


if __name__ == "__main__":
    unittest.main()
