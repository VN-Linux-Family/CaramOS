#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Vietnam Linux Family
"""Make the table of the Vietnamese lunar calendar for the lunar years 1800-2199.

    lunar_table.py              print the table
    lunar_table.py --uncertain  list the events close to midnight
    lunar_table.py --write      put the table into every copy of the reader, and
                                the list of months into the tests of each package
    lunar_table.py --check      exit 1 with the names of the files that differ
                                from what --write would give

The rules of the calendar:
  * Days are civil days at UTC+7, in all years.
  * A month begins on the day of the new moon.
  * The month that holds the winter solstice is month 11.
  * When 13 months begin from one month 11 up to the next, the first of them
    without a major solar term (the Sun at a multiple of 30 degrees) is a leap
    month and takes the number of the month before it.

The astronomy comes from Jean Meeus, "Astronomical Algorithms", 2nd edition:
chapter 49 for the new moons, chapters 22 and 25 and appendix III (the main
terms of the planetary theory VSOP87) for the Sun. Delta T, the difference
between the uniform time of the theories and the time of the rotating Earth,
comes from the polynomials of Fred Espenak and Jean Meeus.

The table: one number for each year. From the lowest bit:
  bits 0-5    days from 1 January to the first day of the lunar year
  bits 6-9    number of the leap month, 0 when the year has none
  bits 10-22  one bit for each month in the order in which they come (a leap
              month has its own place): 1 for 30 days, 0 for 29. In a year of
              12 months bit 22 is 0.
A leap month with the number n is always the month at place n, counted from 0,
since n months come before it.
"""

import argparse
import bisect
import collections
import datetime
import functools
import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OTA = "packages/caramos-ota"
DESKTOP = "packages/caramos-desktop"
PLUGIN = "packages/xfce4-caramos-plugin"
# Each file that holds the table, and what stands before the numbers and before a
# comment in it. The patch holds the JavaScript of the migration as added lines.
READERS = {
    OTA + "/usr/share/caramos-ota/xfce/control-center/caramos_xfce_cc/lunar.py":
        ("    ", "#"),
    OTA + "/usr/lib/python3/dist-packages/caramos_ota_update/migrations"
          "/20261120100200_lunar_calendar/migration.py": ("    ", "//"),
    DESKTOP + "/patches/lunar/6.6/calendar.js.patch": ("+    ", "//"),
    PLUGIN + "/src/control-center/cc-lunar-table.c": ("    ", "//"),
}
# The same list of months for the tests of each package: a package is built and
# tested without the rest of the repository.
MONTHS = (
    OTA + "/tests/data/lunar-months.tsv",
    DESKTOP + "/tests/data/lunar-months.tsv",
    PLUGIN + "/tests/fixtures/lunar-months.tsv",
)
MONTHS_FROM = datetime.date(1900, 1, 1)

FIRST_YEAR = 1800
LAST_YEAR = 2199
UTC_OFFSET = 7 / 24          # days
UNCERTAIN_MINUTES = 5

J2000 = 2451545.0            # Julian Day of 2000 January 1.5
ORDINAL_OFFSET = 1721424.5   # Julian Day minus datetime ordinal, at midnight

# An uncertain day on which a person has decided against the calculation goes
# here: (kind, calculated day) -> days to add. Example:
#     ("new moon", datetime.date(2100, 1, 1)): -1,
# Both are closer to midnight than the calculation is exact, and the printed
# calendars of those years, made for UTC+8, have the next day.
DECISIONS = {
    ("new moon", datetime.date(1944, 6, 20)): 1,
    ("new moon", datetime.date(1967, 7, 7)): 1,
}

# kind: "new moon" or "major term"; longitude: of the Sun, for a term;
# tt, ut: Julian Day in Terrestrial and Universal Time;
# day: datetime ordinal of the civil day at UTC+7.
Event = collections.namedtuple("Event", "kind longitude tt ut day")


# --- Time ------------------------------------------------------------------

def polynomial(x, *coefficients):
    """Value at x; the constant term comes first."""
    value = 0.0
    for c in reversed(coefficients):
        value = value * x + c
    return value


def delta_t(year):
    """Terrestrial minus Universal Time in seconds (Espenak and Meeus)."""
    if year < 1860:
        return polynomial(year - 1800, 13.72, -0.332447, 0.0068612, 0.0041116,
                          -0.00037436, 0.0000121272, -0.0000001699,
                          0.000000000875)
    if year < 1900:
        return polynomial(year - 1860, 7.62, 0.5737, -0.251754, 0.01680668,
                          -0.0004473624, 1 / 233174)
    if year < 1920:
        return polynomial(year - 1900, -2.79, 1.494119, -0.0598939, 0.0061966,
                          -0.000197)
    if year < 1941:
        return polynomial(year - 1920, 21.20, 0.84493, -0.076100, 0.0020936)
    if year < 1961:
        return polynomial(year - 1950, 29.07, 0.407, -1 / 233, 1 / 2547)
    if year < 1986:
        return polynomial(year - 1975, 45.45, 1.067, -1 / 260, -1 / 718)
    if year < 2005:
        return polynomial(year - 2000, 63.86, 0.3345, -0.060374, 0.0017275,
                          0.000651814, 0.00002373599)
    if year < 2050:
        return polynomial(year - 2000, 62.92, 0.32217, 0.005589)
    parabola = -20 + 32 * ((year - 1820) / 100) ** 2
    if year < 2150:
        return parabola - 0.5628 * (2150 - year)
    return parabola


def local_day(jd_ut):
    """Ordinal of the civil day at UTC+7."""
    return math.floor(jd_ut + UTC_OFFSET - ORDINAL_OFFSET)


def make_event(kind, longitude, tt):
    year = 2000 + (tt - J2000) / 365.2425
    ut = tt - delta_t(year) / 86400
    return Event(kind, longitude, tt, ut, local_day(ut))


# --- New moons (chapter 49) --------------------------------------------------

# Size in days; multiples of the Sun's anomaly, the Moon's anomaly and the
# Moon's argument of latitude. A term with the Sun's anomaly n times is
# multiplied by the eccentricity factor to the power n.
NEW_MOON_TERMS = (
    (-0.40720, 0, 1, 0), (0.17241, 1, 0, 0), (0.01608, 0, 2, 0),
    (0.01039, 0, 0, 2), (0.00739, -1, 1, 0), (-0.00514, 1, 1, 0),
    (0.00208, 2, 0, 0), (-0.00111, 0, 1, -2), (-0.00057, 0, 1, 2),
    (0.00056, 1, 2, 0), (-0.00042, 0, 3, 0), (0.00042, 1, 0, 2),
    (0.00038, 1, 0, -2), (-0.00024, -1, 2, 0), (-0.00007, 2, 1, 0),
    (0.00004, 0, 2, -2), (0.00004, 3, 0, 0), (0.00003, 1, 1, -2),
    (0.00003, 0, 2, 2), (-0.00003, 1, 1, 2), (0.00003, -1, 1, 2),
    (-0.00002, -1, 1, -2), (-0.00002, 1, 3, 0), (0.00002, 0, 4, 0),
)

# Planetary arguments: size in days, angle and its motion per lunation in
# degrees. The first one also has a small quadratic part, added below.
PLANET_TERMS = (
    (0.000325, 299.77, 0.107408), (0.000165, 251.88, 0.016321),
    (0.000164, 251.83, 26.651886), (0.000126, 349.42, 36.412478),
    (0.000110, 84.66, 18.206239), (0.000062, 141.74, 53.303771),
    (0.000060, 207.14, 2.453732), (0.000056, 154.84, 7.306860),
    (0.000047, 34.52, 27.261239), (0.000042, 207.19, 0.121824),
    (0.000040, 291.34, 1.844379), (0.000037, 161.72, 24.198154),
    (0.000035, 239.56, 25.513099), (0.000023, 331.55, 3.592518),
)


def new_moon_tt(lunation):
    """Time of a new moon; lunation 0 is the one of 2000 January 6."""
    t = lunation / 1236.85   # Julian centuries from 2000
    time = (2451550.09766 + 29.530588861 * lunation
            + polynomial(t, 0, 0, 0.00015437, -0.000000150, 0.00000000073))
    sun = (2.5534 + 29.10535670 * lunation
           + polynomial(t, 0, 0, -0.0000014, -0.00000011))
    moon = (201.5643 + 385.81693528 * lunation
            + polynomial(t, 0, 0, 0.0107582, 0.00001238, -0.000000058))
    latitude = (160.7108 + 390.67050284 * lunation
                + polynomial(t, 0, 0, -0.0016118, -0.00000227, 0.000000011))
    node = (124.7746 - 1.56375588 * lunation
            + polynomial(t, 0, 0, 0.0020672, 0.00000215))
    eccentricity = polynomial(t, 1, -0.002516, -0.0000074)

    time -= 0.00017 * math.sin(math.radians(node))
    for size, by_sun, by_moon, by_latitude in NEW_MOON_TERMS:
        angle = by_sun * sun + by_moon * moon + by_latitude * latitude
        time += (size * eccentricity ** abs(by_sun)
                 * math.sin(math.radians(angle)))
    for place, (size, angle, motion) in enumerate(PLANET_TERMS):
        angle += motion * lunation
        if place == 0:
            angle -= 0.009173 * t * t
        time += size * math.sin(math.radians(angle))
    return time


# --- The Sun (chapters 22 and 25, appendix III) ------------------------------

# Heliocentric longitude of the Earth, VSOP87. One group for each power of the
# time in Julian millennia; terms are size (1e-8 radian), phase, frequency.
EARTH_LONGITUDE = (
    ((175347046, 0, 0), (3341656, 4.6692568, 6283.07585),
     (34894, 4.6261, 12566.1517), (3497, 2.7441, 5753.3849),
     (3418, 2.8289, 3.5231), (3136, 3.6277, 77713.7715),
     (2676, 4.4181, 7860.4194), (2343, 6.1352, 3930.2097),
     (1324, 0.7425, 11506.7698), (1273, 2.0371, 529.691),
     (1199, 1.1096, 1577.3435), (990, 5.233, 5884.927), (902, 2.045, 26.298),
     (857, 3.508, 398.149), (780, 1.179, 5223.694), (753, 2.533, 5507.553),
     (505, 4.583, 18849.228), (492, 4.205, 775.523), (357, 2.920, 0.067),
     (317, 5.849, 11790.629), (284, 1.899, 796.298), (271, 0.315, 10977.079),
     (243, 0.345, 5486.778), (206, 4.806, 2544.314), (205, 1.869, 5573.143),
     (202, 2.458, 6069.777), (156, 0.833, 213.299), (132, 3.411, 2942.463),
     (126, 1.083, 20.775), (115, 0.645, 0.980), (103, 0.636, 4694.003),
     (102, 0.976, 15720.839), (102, 4.267, 7.114), (99, 6.21, 2146.17),
     (98, 0.68, 155.42), (86, 5.98, 161000.69), (85, 1.30, 6275.96),
     (85, 3.67, 71430.70), (80, 1.81, 17260.15), (79, 3.04, 12036.46),
     (75, 1.76, 5088.63), (74, 3.50, 3154.69), (74, 4.68, 801.82),
     (70, 0.83, 9437.76), (62, 3.98, 8827.39), (61, 1.82, 7084.90),
     (57, 2.78, 6286.60), (56, 4.39, 14143.50), (56, 3.47, 6279.55),
     (52, 0.19, 12139.55), (52, 1.33, 1748.02), (51, 0.28, 5856.48),
     (49, 0.49, 1194.45), (41, 5.37, 8429.24), (41, 2.40, 19651.05),
     (39, 6.17, 10447.39), (37, 6.04, 10213.29), (37, 2.57, 1059.38),
     (36, 1.71, 2352.87), (36, 1.78, 6812.77), (33, 0.59, 17789.85),
     (30, 0.44, 83996.85), (30, 2.74, 1349.87), (25, 3.16, 4690.48)),
    ((628331966747, 0, 0), (206059, 2.678235, 6283.07585),
     (4303, 2.6351, 12566.1517), (425, 1.590, 3.523), (119, 5.796, 26.298),
     (109, 2.966, 1577.344), (93, 2.59, 18849.23), (72, 1.14, 529.69),
     (68, 1.87, 398.15), (67, 4.41, 5507.55), (59, 2.89, 5223.69),
     (56, 2.17, 155.42), (45, 0.40, 796.30), (36, 0.47, 775.52),
     (29, 2.65, 7.11), (21, 5.34, 0.98), (19, 1.85, 5486.78),
     (19, 4.97, 213.30), (17, 2.99, 6275.96), (16, 0.03, 2544.31),
     (16, 1.43, 2146.17), (15, 1.21, 10977.08), (12, 2.83, 1748.02),
     (12, 3.26, 5088.63), (12, 5.27, 1194.45), (12, 2.08, 4694.00),
     (11, 0.77, 553.57), (10, 1.30, 6286.60), (10, 4.24, 1349.87),
     (9, 2.70, 242.73), (9, 5.64, 951.72), (8, 5.30, 2352.87),
     (6, 2.65, 9437.76), (6, 4.67, 4690.48)),
    ((52919, 0, 0), (8720, 1.0721, 6283.0758), (309, 0.867, 12566.152),
     (27, 0.05, 3.52), (16, 5.19, 26.30), (16, 3.68, 155.42),
     (10, 0.76, 18849.23), (9, 2.06, 77713.77), (7, 0.83, 775.52),
     (5, 4.66, 1577.34), (4, 1.03, 7.11), (4, 3.44, 5573.14),
     (3, 5.14, 796.30), (3, 6.05, 5507.55), (3, 1.19, 242.73),
     (3, 6.12, 529.69), (3, 0.31, 398.15), (3, 2.28, 553.57),
     (2, 4.38, 5223.69), (2, 3.75, 0.98)),
    ((289, 5.844, 6283.076), (35, 0, 0), (17, 5.49, 12566.15),
     (3, 5.20, 155.42), (1, 4.72, 3.52), (1, 5.30, 18849.23),
     (1, 5.97, 242.73)),
    ((114, 3.142, 0), (8, 4.13, 6283.08), (1, 3.84, 12566.15)),
    ((1, 3.14, 0),),
)

# Nutation in longitude, the terms above 0.01": size in 0.0001", its change
# per century, multiples of the Moon's elongation, the Sun's anomaly, the
# Moon's anomaly, the Moon's argument of latitude and the node (table 22.A).
NUTATION_TERMS = (
    (-171996, -174.2, 0, 0, 0, 0, 1), (-13187, -1.6, -2, 0, 0, 2, 2),
    (-2274, -0.2, 0, 0, 0, 2, 2), (2062, 0.2, 0, 0, 0, 0, 2),
    (1426, -3.4, 0, 1, 0, 0, 0), (712, 0.1, 0, 0, 1, 0, 0),
    (-517, 1.2, -2, 1, 0, 2, 2), (-386, -0.4, 0, 0, 0, 2, 1),
    (-301, 0, 0, 0, 1, 2, 2), (217, -0.5, -2, -1, 0, 2, 2),
    (-158, 0, -2, 0, 1, 0, 0), (129, 0.1, -2, 0, 0, 2, 1),
    (123, 0, 0, 0, -1, 2, 2),
)


def nutation_in_longitude(jd_tt):
    """In degrees."""
    t = (jd_tt - J2000) / 36525
    arguments = (
        polynomial(t, 297.85036, 445267.111480, -0.0019142, 1 / 189474),
        polynomial(t, 357.52772, 35999.050340, -0.0001603, -1 / 300000),
        polynomial(t, 134.96298, 477198.867398, 0.0086972, 1 / 56250),
        polynomial(t, 93.27191, 483202.017538, -0.0036825, 1 / 327270),
        polynomial(t, 125.04452, -1934.136261, 0.0020708, 1 / 450000),
    )
    total = 0.0
    for size, change, *multiples in NUTATION_TERMS:
        angle = sum(n * a for n, a in zip(multiples, arguments))
        total += (size + change * t) * math.sin(math.radians(angle))
    return total / 10000 / 3600


def sun_distance(jd_tt):
    """In astronomical units, from the elliptic orbit; enough for aberration."""
    t = (jd_tt - J2000) / 36525
    e = polynomial(t, 0.016708634, -0.000042037, -0.0000001267)
    anomaly = math.radians(polynomial(t, 357.52911, 35999.05029, -0.0001537))
    centre = 2 * e * math.sin(anomaly) + 1.25 * e * e * math.sin(2 * anomaly)
    return 1.000001018 * (1 - e * e) / (1 + e * math.cos(anomaly + centre))


def sun_apparent_longitude(jd_tt):
    """In degrees, for the true equinox of date."""
    tau = (jd_tt - J2000) / 365250
    series = [sum(size * math.cos(phase + frequency * tau)
                  for size, phase, frequency in group)
              for group in EARTH_LONGITUDE]
    earth = math.degrees(polynomial(tau, *series) / 1e8)
    to_fk5 = -0.09033 / 3600
    aberration = -20.4898 / 3600 / sun_distance(jd_tt)
    return (earth + 180 + to_fk5 + aberration
            + nutation_in_longitude(jd_tt)) % 360


def sun_reaches_tt(longitude, guess):
    """Time near the guess at which the Sun has the longitude (degrees)."""
    for _ in range(20):
        missing = (longitude - sun_apparent_longitude(guess) + 180) % 360 - 180
        guess += missing * 365.2422 / 360
        if abs(missing) < 1e-7:      # 0.01 seconds of time
            return guess
    raise ArithmeticError("no convergence near JD %f" % guess)


# --- All events of the range -------------------------------------------------

# Both lists run from before the solstice of the year before the first one to
# after the solstice of the last year.

@functools.lru_cache(maxsize=None)
def all_new_moons():
    first = math.floor((FIRST_YEAR - 1 - 2000) * 12.3685) + 6
    last = math.ceil((LAST_YEAR + 1 - 2000) * 12.3685) + 3
    return tuple(make_event("new moon", None, new_moon_tt(n))
                 for n in range(first, last + 1))


@functools.lru_cache(maxsize=None)
def all_major_terms():
    events = []
    for year in range(FIRST_YEAR - 1, LAST_YEAR + 2):
        equinox = J2000 + 79 + (year - 2000) * 365.2422
        for longitude in range(0, 360, 30):
            guess = equinox + longitude / 360 * 365.2422
            events.append(make_event("major term", longitude,
                                     sun_reaches_tt(longitude, guess)))
    return tuple(events)


def minutes_after_midnight(event):
    """Distance from the nearest midnight at UTC+7; negative before it."""
    local = event.ut + UTC_OFFSET - ORDINAL_OFFSET
    return (local - round(local)) * 1440


def uncertain_events():
    """New moons and major terms so close to midnight that a day may be wrong."""
    events = all_new_moons() + all_major_terms()
    return sorted((e for e in events
                   if abs(minutes_after_midnight(e)) <= UNCERTAIN_MINUTES),
                  key=lambda e: e.ut)


# --- The calendar ------------------------------------------------------------

def day_after_decision(event, decisions):
    key = (event.kind, datetime.date.fromordinal(event.day))
    return event.day + decisions.get(key, 0)


def build_months(decisions):
    """All months as (year, number, leap, first day, length), in order."""
    starts = [day_after_decision(e, decisions) for e in all_new_moons()]
    terms = all_major_terms()
    term_days = [day_after_decision(e, decisions) for e in terms]
    solstices = [day for e, day in zip(terms, term_days) if e.longitude == 270]

    def has_term(place):
        return (bisect.bisect_left(term_days, starts[place])
                < bisect.bisect_left(term_days, starts[place + 1]))

    # Places in `starts` of the months that hold a solstice.
    elevenths = [bisect.bisect_right(starts, day) - 1 for day in solstices]
    months = []
    for index, (begin, end) in enumerate(zip(elevenths, elevenths[1:])):
        leap_place = None
        if end - begin == 13:
            leap_place = next(p for p in range(begin, end) if not has_term(p))
        year = FIRST_YEAR - 1 + index
        number = 10
        for place in range(begin, end):
            leap = place == leap_place
            if not leap:
                number += 1
                if number == 13:
                    year, number = year + 1, 1
            months.append((year, number, leap, starts[place],
                           starts[place + 1] - starts[place]))
    return months


def build_table(decisions=None):
    """The number of each year; its format is at the top of this file."""
    by_year = collections.defaultdict(list)
    for month in build_months(DECISIONS if decisions is None else decisions):
        by_year[month[0]].append(month)
    table = {}
    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        months = by_year[year]
        value = months[0][3] - datetime.date(year, 1, 1).toordinal()
        for place, (_, number, leap, _, length) in enumerate(months):
            if leap:
                value |= number << 6
            if length == 30:
                value |= 1 << (10 + place)
        table[year] = value
    return table


# --- Output ------------------------------------------------------------------

def table_lines(table, before="    ", comment="#"):
    """Five years to a line, with the first of them in a comment."""
    for year in range(FIRST_YEAR, LAST_YEAR + 1, 5):
        numbers = " ".join("0x%06x," % table[y] for y in range(year, year + 5))
        yield "%s%s  %s %d\n" % (before, numbers, comment, year)


def with_table(text, table, before, comment):
    """The text of a reader with the lines between its two marks replaced."""
    lines = text.splitlines(keepends=True)
    marks = [i for i, line in enumerate(lines)
             if "BEGIN TABLE" in line or "END TABLE" in line]
    if len(marks) != 2:
        raise ValueError("BEGIN TABLE and END TABLE have to be there once")
    lines[marks[0] + 1:marks[1]] = table_lines(table, before, comment)
    return "".join(lines)


def months_text():
    """Every lunar month from 1900 to the end of the table, for the tests."""
    lines = [
        "# The first day of each lunar month, %d-%d.\n"
        % (MONTHS_FROM.year, LAST_YEAR),
        "# Written by tools/lunar/lunar_table.py --write, never by hand.\n",
        "# <Gregorian day> TAB <lunar year> TAB <month> TAB <1 for a leap month>"
        " TAB <days>\n",
    ]
    for year, number, leap, first, length in build_months(DECISIONS):
        day = datetime.date.fromordinal(first)
        if day >= MONTHS_FROM and year <= LAST_YEAR:
            lines.append("%s\t%d\t%d\t%d\t%d\n"
                         % (day, year, number, leap, length))
    return "".join(lines)


def generated(repo=REPO):
    """Path of each file with the table or the months -> what it has to hold."""
    table = build_table()
    files = {name: with_table((repo / name).read_text(encoding="utf-8"),
                              table, before, comment)
             for name, (before, comment) in READERS.items()}
    files.update(dict.fromkeys(MONTHS, months_text()))
    return files


def differing(repo=REPO):
    """The files that --write would change."""
    return [name for name, text in generated(repo).items()
            if not (repo / name).is_file()
            or (repo / name).read_text(encoding="utf-8") != text]


def write(repo=REPO):
    for name, text in generated(repo).items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")


def changes_table(event):
    """Whether the other side of midnight would give another table."""
    shift = -1 if minutes_after_midnight(event) >= 0 else 1
    key = (event.kind, datetime.date.fromordinal(event.day))
    return build_table({**DECISIONS, key: shift}) != build_table()


def effect(event):
    if (event.kind, datetime.date.fromordinal(event.day)) in DECISIONS:
        return "decided: see DECISIONS"
    return "changes the table" if changes_table(event) else "no effect"


def describe(event):
    local = event.ut + UTC_OFFSET - ORDINAL_OFFSET
    seconds = round((local - math.floor(local)) * 86400)
    when = (datetime.datetime.fromordinal(math.floor(local))
            + datetime.timedelta(seconds=seconds))
    name = event.kind
    if event.longitude is not None:
        name += " %d" % event.longitude
    return "%s  %-14s  %+5.1f min  %s" % (
        when, name, minutes_after_midnight(event), effect(event))


def print_uncertain():
    print("Within %d minutes of midnight at UTC+7 (times are UTC+7):"
          % UNCERTAIN_MINUTES)
    for event in uncertain_events():
        print(describe(event))

    print("\nOn another day if Delta T stays at 69 seconds after 2026:")
    for event in sorted(all_new_moons() + all_major_terms(),
                        key=lambda e: e.ut):
        if event.day <= datetime.date(2026, 12, 31).toordinal():
            continue
        if local_day(event.tt - 69 / 86400) != event.day:
            print(describe(event))


def main():
    parser = argparse.ArgumentParser(
        description="Vietnamese lunar calendar table, %d-%d"
        % (FIRST_YEAR, LAST_YEAR))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--uncertain", action="store_true",
                       help="list the events close to midnight")
    group.add_argument("--write", action="store_true",
                       help="put the table into every copy of the reader")
    group.add_argument("--check", action="store_true",
                       help="name the files that differ, and exit 1")
    options = parser.parse_args()

    if options.uncertain:
        print_uncertain()
    elif options.write:
        write()
    elif options.check:
        names = differing()
        for name in names:
            print("%s: run tools/lunar/lunar_table.py --write" % name)
        return 1 if names else 0
    else:
        print("".join(table_lines(build_table())), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
