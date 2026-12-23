"""The Vietnamese lunar calendar, for the clock and its calendar (ticket H-1178). The dates come out of a table with one
number for each lunar year, 1800-2199: the same table as in the calendar of the Cinnamon edition (LUNAR_JS of migration
20261120100200_lunar_calendar), so the two editions show the same dates (tests/test_xfce_lunar_clock.py). CaramOS's
tools/lunar/lunar_table.py computes it from the astronomy, writes it here, and describes its format. Nothing is
downloaded.
"""

from __future__ import annotations

import calendar
import datetime
import os
from typing import NamedTuple

CAN = ("Giáp", "Ất", "Bính", "Đinh", "Mậu", "Kỷ", "Canh", "Tân", "Nhâm", "Quý")
CHI = ("Tý", "Sửu", "Dần", "Mão", "Thìn", "Tỵ", "Ngọ", "Mùi", "Thân", "Dậu", "Tuất", "Hợi")
FIRST_YEAR = 1800
YEARS = (
    # BEGIN TABLE (written by tools/lunar/lunar_table.py --write)
    0x4ad518, 0x2b582b, 0x1b5021, 0x36a496, 0x3b2429,  # 1800
    0x3a49de, 0x1a4c30, 0x149c25, 0x295d5a, 0x256c2c,  # 1805
    0x2d6822, 0x5b50d8, 0x1d502b, 0x1d241f, 0x5a4c94,  # 1810
    0x2a4c27, 0x54ad9c, 0x14b42e, 0x25b423, 0x2da919,  # 1815
    0x36a82c, 0x2e9021, 0x6d24d6, 0x352429, 0x6a55de,  # 1820
    0x2a5830, 0x14b825, 0x2ab55a, 0x2b542d, 0x36a822,  # 1825
    0x769118, 0x3a902b, 0x752a60, 0x352832, 0x2a5827,  # 1830
    0x54d99c, 0x15682f, 0x2b5423, 0x5b4919, 0x1d482c,  # 1835
    0x3a9421, 0x5928d6, 0x192c28, 0x2a6ddd, 0x2ab430,  # 1840
    0x15a825, 0x2d655a, 0x2ea42d, 0x2d4823, 0x6c9517,  # 1845
    0x2c942a, 0x692e1f, 0x295432, 0x2ab426, 0x55b1dc,  # 1850
    0x16d02f, 0x36a424, 0x764959, 0x3a482c, 0x349421,  # 1855
    0x6934d6, 0x295828, 0x4ada1d, 0x2b6830, 0x1b5026,  # 1860
    0x3aa55a, 0x3d242d, 0x3a4823, 0x349918, 0x14ac29,  # 1865
    0x295e9e, 0x256c31, 0x2d6827, 0x5b519c, 0x1d902f,  # 1870
    0x1d2424, 0x5a4d59, 0x2a4c2b, 0x14ac20, 0x296cd5,  # 1875
    0x2ab428, 0x55a9dd, 0x36a830, 0x2e9026, 0x6d255b,  # 1880
    0x35242d, 0x2a5422, 0x54b517, 0x14d82a, 0x2ab41e,  # 1885
    0x56a894, 0x16c827, 0x36959c, 0x3a942e, 0x352824,  # 1890
    0x2a5959, 0x2a5c2b, 0x155820, 0x2ad4d5, 0x2b5428,  # 1895
    0x5b4a1e, 0x1d4831, 0x1a9426, 0x592d5b, 0x192c2e,  # 1900
    0x326c22, 0x556918, 0x15a82b, 0x2da420, 0x5d4895,  # 1905
    0x2d4828, 0x6c959d, 0x2c9430, 0x292c24, 0x52ad59,  # 1910
    0x0ab42c, 0x15b421, 0x2da4d6, 0x36a429, 0x7649df,  # 1915
    0x3a4832, 0x349426, 0x69359b, 0x29582e, 0x0ad823,  # 1920
    0x56d517, 0x1b502b, 0x3aa420, 0x7a4896, 0x3a4828,  # 1925
    0x34999d, 0x14ac2f, 0x295c24, 0x535959, 0x0d682c,  # 1930
    0x1b5421, 0x5b24d7, 0x1d2429, 0x5a4e1e, 0x2a5431,  # 1935
    0x14ac26, 0x296d9a, 0x2ab42d, 0x15a823, 0x6d5518,  # 1940
    0x2e902b, 0x2d2420, 0x6a5495, 0x2a5428, 0x54b5dc,  # 1945
    0x15582f, 0x2ad424, 0x56a95a, 0x17482c, 0x369421,  # 1950
    0x7528d7, 0x39282a, 0x325a1e, 0x2a5c30, 0x155826,  # 1955
    0x2ad59b, 0x2b642d, 0x1b4823, 0x3a9518, 0x1c942b,  # 1960
    0x192c1f, 0x325cd4, 0x126c27, 0x156ddc, 0x15ac2e,  # 1965
    0x2da424, 0x5d495a, 0x2d482d, 0x2c9421, 0x692d16,  # 1970
    0x293429, 0x52ae1e, 0x0ab430, 0x16b425, 0x2da99b,  # 1975
    0x36a42e, 0x364823, 0x749518, 0x34942b, 0x295420,  # 1980
    0x52b494, 0x12d827, 0x16d5dc, 0x1b542f, 0x3b2424,  # 1985
    0x7a495a, 0x3a482d, 0x349822, 0x2958d6, 0x295c28,  # 1990
    0x555a1e, 0x15a831, 0x2d5425, 0x5b255b, 0x1d242e,  # 1995
    0x1a4c23, 0x54ad17, 0x14ac2a, 0x296c1f, 0x556895,  # 2000
    0x15a827, 0x2d95dc, 0x2e942f, 0x352425, 0x6a5559,  # 2005
    0x2a542c, 0x14b421, 0x2ab516, 0x2ad428, 0x56aa5e,  # 2010
    0x174831, 0x369426, 0x75299b, 0x39282e, 0x325823,  # 2015
    0x64b918, 0x15582a, 0x2ad41f, 0x56c895, 0x1b4828,  # 2020
    0x3a959c, 0x1c942f, 0x192c24, 0x325d59, 0x12ac2b,  # 2025
    0x156c20, 0x2b68d6, 0x2da829, 0x5d4ade, 0x2e4831,  # 2030
    0x2c9426, 0x692d9b, 0x29342d, 0x12b422, 0x256d57,  # 2035
    0x16b42a, 0x2ea81f, 0x6d4895, 0x364828, 0x7495dd,  # 2040
    0x34942f, 0x295424, 0x52b559, 0x12d82c, 0x1ad420,  # 2045
    0x36a8d6, 0x3b2829, 0x3a4a1f, 0x3a4c30, 0x349826,  # 2050
    0x29599b, 0x296c2d, 0x156822, 0x2b5517, 0x2d542a,  # 2055
    0x1d2820, 0x3a4cd4, 0x2a4c27, 0x54addc, 0x14ac2f,  # 2060
    0x2a6c23, 0x556959, 0x15a82c, 0x2d9421, 0x5d2916,  # 2065
    0x352829, 0x6a561e, 0x325431, 0x24b425, 0x2ab59a,  # 2070
    0x2ad42d, 0x16a823, 0x369517, 0x3a942a, 0x352820,  # 2075
    0x7454d5, 0x325827, 0x6559dc, 0x15582f, 0x2ad424,  # 2080
    0x5ad159, 0x1b502c, 0x3a9421, 0x3a2917, 0x1a2c28,  # 2085
    0x525e1d, 0x12ac30, 0x256c25, 0x2b699a, 0x2da82d,  # 2090
    0x1d5023, 0x5c9518, 0x2d142a, 0x2a2c1f, 0x54ac94,  # 2095
    0x12b427, 0x25addc, 0x16d42f, 0x36a825, 0x6d515b,  # 2100
    0x36882d, 0x351422, 0x6a3517, 0x2a542a, 0x52b65e,  # 2105
    0x135831, 0x2ad426, 0x36a99c, 0x3b282e, 0x3a8824,  # 2110
    0x751919, 0x35282c, 0x2a5820, 0x54d8d5, 0x156828,  # 2115
    0x2b55dd, 0x2d942f, 0x1d4825, 0x3a955a, 0x2a942d,  # 2120
    0x152c21, 0x2a5d16, 0x2aac29, 0x556adf, 0x15a831,  # 2125
    0x2da426, 0x6d499c, 0x35482f, 0x2c5423, 0x692d58,  # 2130
    0x25342b, 0x2ab420, 0x55a895, 0x16c828, 0x36a5dd,  # 2135
    0x3aa430, 0x364825, 0x74555a, 0x34982d, 0x255822,  # 2140
    0x4ab516, 0x2b5829, 0x1b501f, 0x36a454, 0x3aa426,  # 2145
    0x3a499c, 0x1a2c2e, 0x149c23, 0x255d57, 0x256c2a,  # 2150
    0x2b6820, 0x5b50d6, 0x1d5028, 0x5d25dd, 0x2d2430,  # 2155
    0x2a4c25, 0x54ad99, 0x14b42c, 0x25b421, 0x4da917,  # 2160
    0x36a829, 0x6e929f, 0x369032, 0x352427, 0x6a559b,  # 2165
    0x2a582e, 0x14b823, 0x2ab558, 0x2ad42a, 0x16a820,  # 2170
    0x7694d5, 0x3a9029, 0x7529dd, 0x352830, 0x2a5825,  # 2175
    0x54d99a, 0x15682c, 0x2b5421, 0x5b2917, 0x1d482a,  # 2180
    0x3a941e, 0x592894, 0x192c26, 0x2a5d9b, 0x2aac2d,  # 2185
    0x156823, 0x2d5558, 0x2ea42b, 0x2d4820, 0x6c94d5,  # 2190
    0x2c9428, 0x692ddd, 0x29342f, 0x0ab424, 0x55ad99,  # 2195
    # END TABLE
)


class LunarDate(NamedTuple):
    day: int
    month: int
    year: int
    leap: bool  # a leap month has the number of the month before it


def lunar_date(day: int, month: int, year: int) -> LunarDate | None:
    """The lunar date of a Gregorian day; None for no such day or one outside the table."""

    try:
        date = datetime.date(year, month, day)
    except (TypeError, ValueError, OverflowError):
        return None
    index = year - FIRST_YEAR
    if not 0 <= index <= len(YEARS):
        return None
    # Days from 1 January of the year in which the lunar year began.
    days = date.toordinal() - datetime.date(year, 1, 1).toordinal()
    if index == len(YEARS) or days < YEARS[index] & 63:
        index -= 1
        year -= 1
        days += 366 if calendar.isleap(year) else 365
    if index < 0:
        return None
    entry = YEARS[index]
    days -= entry & 63
    leap_month = entry >> 6 & 15
    for place in range(13 if leap_month else 12):
        length = 29 + (entry >> (10 + place) & 1)
        if days < length:
            # From the leap month on, the number is one behind the place.
            number = place if leap_month and place >= leap_month else place + 1
            return LunarDate(days + 1, number, year, leap_month > 0 and place == leap_month)
        days -= length
    return None


def of(date: datetime.date) -> LunarDate | None:
    return lunar_date(date.day, date.month, date.year)


def year_name(year: int) -> str:
    """The year's name in the cycle of sixty years, such as "Bính Ngọ" for 2026; the year 4 is Giáp Tý."""

    return f"{CAN[(year - 4) % 10]} {CHI[(year - 4) % 12]}"


def is_vietnamese(language: str | None) -> bool:
    """language: the first of GLib.get_language_names(), as the Cinnamon calendar decides."""

    return str(language or "").startswith("vi")


def time_language(env: dict[str, str] | None = None) -> str:
    """The language dates are written in: LC_TIME's (LC_ALL before it, LANG after), which glibc's weekday and month
    names follow, not the interface's. CaramOS Xfce installed in Vietnam has an English interface and Vietnamese
    dates, and the clock wrote them the American way: "Thứ năm 19:34, 10 Tháng 12". Cinnamon decides the same way."""

    env = os.environ if env is None else env
    for key in ("LC_ALL", "LC_TIME", "LANG"):
        if env.get(key):
            return env[key]
    return "C"


def lunar_text(date: datetime.date, language: str | None) -> str:
    """"Âm lịch: mùng 5 tháng Giêng năm Bính Ngọ" in Vietnamese, else "Lunar calendar: day 5 of month 1, Bính Ngọ
    year", as on Cinnamon. "" for a day outside the table."""

    lunar = of(date)
    if lunar is None:
        return ""
    year = year_name(lunar.year)
    if is_vietnamese(language):
        day = f"mùng {lunar.day}" if lunar.day <= 10 else str(lunar.day)
        month = "Giêng" if lunar.month == 1 else "Chạp" if lunar.month == 12 else str(lunar.month)
        return f"Âm lịch: {day} tháng {month}{' nhuận' if lunar.leap else ''} năm {year}"
    return f"Lunar calendar: day {lunar.day} of month {lunar.month}{' (leap)' if lunar.leap else ''}, {year} year"


def vietnamese_day_and_month(date: datetime.date) -> str:
    """"10 tháng 12", for the clock on the taskbar."""

    return f"{date.day} tháng {date.month}"


def vietnamese_date(date: datetime.date) -> str:
    """"20 tháng 11 năm 2026": the date the Vietnamese way (glibc's vi_VN writes the month "Tháng 11")."""

    return f"{date.day} tháng {date.month} năm {date.year}"


def cell_text(lunar: LunarDate | None) -> str:
    """The lunar day in the month grid: "1/10" on the first day of a lunar month, as on Cinnamon; nothing for a day
    outside the table."""

    if lunar is None:
        return ""
    return f"1/{lunar.month}" if lunar.day == 1 else str(lunar.day)


def marked(lunar: LunarDate | None) -> bool:
    """Mùng 1 and rằm, which Vietnamese wall calendars mark in red."""

    return lunar is not None and lunar.day in (1, 15)
