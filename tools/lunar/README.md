<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Copyright (C) 2026 Vietnam Linux Family -->

# Vietnamese lunar calendar, 1800-2199

CaramOS shows lunar dates in the calendar of the Cinnamon panel and in the
control center of the Xfce edition. `lunar_table.py` computes the calendar from
the astronomy and writes a table of 400 numbers, one for each lunar year, into
every file that shows these dates:

| File | Call | Outside the table |
| --- | --- | --- |
| `packages/caramos-ota/.../20261120100200_lunar_calendar/migration.py`, the JavaScript in `LUNAR_JS` | `caramosLunar(day, month, year)` | `null` |
| `packages/caramos-desktop/patches/lunar/6.6/calendar.js.patch`, the same JavaScript as added lines | the same | `null` |
| `packages/caramos-ota/.../caramos_xfce_cc/lunar.py` | `lunar_date(day, month, year)` | `None` |
| `packages/xfce4-caramos-plugin/src/control-center/cc-lunar-table.c` | `cc_lunar_table_find (year, month, day, &result)` | `false` |

Months count from 1. A leap month has the number of the month before it, with
`leap` set. A date that does not exist, such as 30 February, also gives nothing.
The table covers 25 January 1800 to the last day of the lunar year 2199.

A package is built without the rest of the repository, so each one has its own
copy, and the list of the first days of all lunar months from 1900 to 2199
(`lunar-months.tsv`) in its tests. A copy that gives another date for one day of
that list fails the tests of its own package. The tests here compare the four
copies with each other and with the generator.

CaramOS Looks takes the JavaScript out of the installed `calendar.js`: the names
`caramosLunar` and `caramosLunarText`, their arguments and their results have to
stay as they are.

The calculation was written anew from the astronomy; the source of the one that
CaramOS had before 1.7.0 was not recorded.

## How it was made

`lunar_table.py` applies the rules of the calendar to computed times:

- Days are civil days at UTC+7 in all years. The official calendars used before
  1968 followed other time zones, so they can differ from this one.
- A month begins on the day of the new moon.
- The month that holds the winter solstice is month 11.
- When there are 13 months from one month 11 up to the next, the first without
  a major solar term is the leap month.

The formulas are published ones:

- New moons: Jean Meeus, *Astronomical Algorithms*, 2nd edition, chapter 49,
  with the periodic terms and the 14 planetary arguments.
- Longitude of the Sun: the terms of VSOP87 in appendix III of that book, with
  the corrections of chapter 25 (FK5, aberration) and the main terms of the
  nutation from chapter 22.
- Delta T: the polynomials of Fred Espenak and Jean Meeus.

The coefficients were entered without the book at hand. The tests check them
against its worked examples and against a second calculation.

## How exact it is

- The worked examples of the book come out right (49.a, 25.b, 47.a), and its
  equinoxes and solstices of 1996 and 2000 are met within 7 seconds.
- `tests/second_opinion.py` finds every new moon again from the positions of the
  Moon (chapter 47) and the Sun. The 4959 results differ by 25 seconds at most,
  and by 7 seconds in the root mean square.
- For the future, the rotation of the Earth is the larger doubt. Delta T is a
  forecast, and by 2199 it may be wrong by several minutes.

An event close to midnight can therefore fall on the wrong day. This command
lists all events within 5 minutes of midnight, whether each one changes the
table, and the events that would move if Delta T stayed at its present value:

    tools/lunar/lunar_table.py --uncertain

`uncertain-days.txt` holds its output. The new moon of 7 July 1967 is the
closest case: it is computed 2 seconds before midnight, and the second
calculation puts it 5 seconds after. The calculation cannot decide this day.

When a person decides a day from a better source, the decision goes into
`DECISIONS` in `lunar_table.py`. Two days are there, 20 June 1944 and 7 July
1967: both new moons are less than 30 seconds before midnight, and the printed
calendars of those years, made for UTC+8, have the next day. Everything else
in the table is the plain result of the calculation.

## Making the table again

    tools/lunar/lunar_table.py            # print the table
    tools/lunar/lunar_table.py --write    # put it, and the lists of months, in every place
    tools/lunar/lunar_table.py --check    # exit 1 with the names of the files that differ
    python3 -m unittest discover -s tools/lunar/tests

Python 3 is enough for the generator. The tests also need a C compiler; the
JavaScript tests run with each of node, gjs and cjs that is installed. The
format of the numbers is described at the top of `lunar_table.py`.

A new table is a new content of Cinnamon's `calendar.js` on every computer.
After `--write`:

- the SHA-256 of the patched file changes: `tests/data/mint-22.3/index.tsv` of
  caramos-desktop, and the tables that `tools/build/adoption/adoption_tables.py
  --write` makes (its README);
- the blocks that the release before had become an older form: their checksum
  goes into `OLDER_BLOCKS` of the migration and into
  `patches/lunar/6.6/calendar.js.1x-blocks`. `restore()` of the migration then
  puts the new calendar into the files that have them.
