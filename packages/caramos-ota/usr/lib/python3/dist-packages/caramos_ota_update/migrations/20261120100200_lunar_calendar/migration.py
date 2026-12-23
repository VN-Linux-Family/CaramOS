"""Lunar dates in the calendar of the Cinnamon panel (ticket H-1178: "thêm phần Âm lịch vào lịch mặc định").

Cinnamon's calendar applet (calendar@cinnamon.org, in Linux Mint's cinnamon-common) gets:
- the lunar day under each day of the month, centred, smaller and lighter, as calendars that show lunar dates put it;
  "1/10" on the first day of a lunar month, and the first and the fifteenth (mùng 1, rằm) in orange, where Vietnamese
  wall calendars have red;
- today's lunar date under today's date at the top ("Âm lịch: 12 tháng 10 năm Bính Ngọ"), and in the clock's
  tooltip; in English when the session is not in Vietnamese. In Vietnamese, today's date at the top reads the
  Vietnamese way too ("20 tháng 11 năm 2026"; Cinnamon's own is "Tháng 11 20, 2026").

The dates come out of a table in the applet (LUNAR_JS) that has the lunar years 1800-2199, so nothing is downloaded and
the calendar works offline; a day outside it shows no lunar day. The changes are marked blocks after lines of the
applet that are checked first; an applet whose lines changed is left as it is. A Cinnamon update puts the original
files back: caramos_ota_update.cinnamon_patches makes the changes again after each one (debian/triggers). They show
when Cinnamon loads the applet again: at the next login.

The calculation was written anew for 1.7.0 from the astronomy; the source of the old calculation was not recorded. A
calendar.js that still has the blocks of an earlier release gets today's in their place, when the rest of the file is
Cinnamon's own (dpkg's record says so). One that somebody edited stays as it is.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Show lunar dates in Cinnamon's calendar"

CALENDAR_DIR = Path("/usr/share/cinnamon/applets/calendar@cinnamon.org")
START = "// CARAMOS_LUNAR_START"
END = "// CARAMOS_LUNAR_END"
DPKG_INFO = Path("/var/lib/dpkg/info")
OWNER = "cinnamon-common"
# The blocks that earlier releases put into calendar.js, by the SHA-256 of their lines from each start mark to its end
# mark, all of them together. caramos-desktop's patches/lunar/6.6/calendar.js.1x-blocks has the same three.
OLDER_BLOCKS = frozenset((
    "633f4fd1eaba2f3515245d300cb859aad0f05ae14e03d8657db2885df258ab5f",  # 1.5.0 to 1.5.4.12: mùng 1 and rằm in red
    "532bfb8dbccb993aab19c8ae8f68c1d8bec6315cb6f78fe7ca982a3fe3f44055",  # the same, orange since 20261220120000
    "22af2fd72d0b5da888a64a9abd25e263a9f191e5657e4975fc364f2b546640e1",  # 1.6.0
))

LUNAR_JS = r"""// CaramOS: the Vietnamese lunar calendar (ticket H-1178), for the lunar years 1800-2199.
// Copyright (C) 2026 Vietnam Linux Family, GPL-3.0-or-later. The dates come out of a table with one number for each
// lunar year. tools/lunar/lunar_table.py in CaramOS's source computes it from the astronomy, writes it here, and
// describes its format.
const CARAMOS_LUNAR_FIRST_YEAR = 1800;
const CARAMOS_LUNAR_YEARS = [
    // BEGIN TABLE (written by tools/lunar/lunar_table.py --write)
    0x4ad518, 0x2b582b, 0x1b5021, 0x36a496, 0x3b2429,  // 1800
    0x3a49de, 0x1a4c30, 0x149c25, 0x295d5a, 0x256c2c,  // 1805
    0x2d6822, 0x5b50d8, 0x1d502b, 0x1d241f, 0x5a4c94,  // 1810
    0x2a4c27, 0x54ad9c, 0x14b42e, 0x25b423, 0x2da919,  // 1815
    0x36a82c, 0x2e9021, 0x6d24d6, 0x352429, 0x6a55de,  // 1820
    0x2a5830, 0x14b825, 0x2ab55a, 0x2b542d, 0x36a822,  // 1825
    0x769118, 0x3a902b, 0x752a60, 0x352832, 0x2a5827,  // 1830
    0x54d99c, 0x15682f, 0x2b5423, 0x5b4919, 0x1d482c,  // 1835
    0x3a9421, 0x5928d6, 0x192c28, 0x2a6ddd, 0x2ab430,  // 1840
    0x15a825, 0x2d655a, 0x2ea42d, 0x2d4823, 0x6c9517,  // 1845
    0x2c942a, 0x692e1f, 0x295432, 0x2ab426, 0x55b1dc,  // 1850
    0x16d02f, 0x36a424, 0x764959, 0x3a482c, 0x349421,  // 1855
    0x6934d6, 0x295828, 0x4ada1d, 0x2b6830, 0x1b5026,  // 1860
    0x3aa55a, 0x3d242d, 0x3a4823, 0x349918, 0x14ac29,  // 1865
    0x295e9e, 0x256c31, 0x2d6827, 0x5b519c, 0x1d902f,  // 1870
    0x1d2424, 0x5a4d59, 0x2a4c2b, 0x14ac20, 0x296cd5,  // 1875
    0x2ab428, 0x55a9dd, 0x36a830, 0x2e9026, 0x6d255b,  // 1880
    0x35242d, 0x2a5422, 0x54b517, 0x14d82a, 0x2ab41e,  // 1885
    0x56a894, 0x16c827, 0x36959c, 0x3a942e, 0x352824,  // 1890
    0x2a5959, 0x2a5c2b, 0x155820, 0x2ad4d5, 0x2b5428,  // 1895
    0x5b4a1e, 0x1d4831, 0x1a9426, 0x592d5b, 0x192c2e,  // 1900
    0x326c22, 0x556918, 0x15a82b, 0x2da420, 0x5d4895,  // 1905
    0x2d4828, 0x6c959d, 0x2c9430, 0x292c24, 0x52ad59,  // 1910
    0x0ab42c, 0x15b421, 0x2da4d6, 0x36a429, 0x7649df,  // 1915
    0x3a4832, 0x349426, 0x69359b, 0x29582e, 0x0ad823,  // 1920
    0x56d517, 0x1b502b, 0x3aa420, 0x7a4896, 0x3a4828,  // 1925
    0x34999d, 0x14ac2f, 0x295c24, 0x535959, 0x0d682c,  // 1930
    0x1b5421, 0x5b24d7, 0x1d2429, 0x5a4e1e, 0x2a5431,  // 1935
    0x14ac26, 0x296d9a, 0x2ab42d, 0x15a823, 0x6d5518,  // 1940
    0x2e902b, 0x2d2420, 0x6a5495, 0x2a5428, 0x54b5dc,  // 1945
    0x15582f, 0x2ad424, 0x56a95a, 0x17482c, 0x369421,  // 1950
    0x7528d7, 0x39282a, 0x325a1e, 0x2a5c30, 0x155826,  // 1955
    0x2ad59b, 0x2b642d, 0x1b4823, 0x3a9518, 0x1c942b,  // 1960
    0x192c1f, 0x325cd4, 0x126c27, 0x156ddc, 0x15ac2e,  // 1965
    0x2da424, 0x5d495a, 0x2d482d, 0x2c9421, 0x692d16,  // 1970
    0x293429, 0x52ae1e, 0x0ab430, 0x16b425, 0x2da99b,  // 1975
    0x36a42e, 0x364823, 0x749518, 0x34942b, 0x295420,  // 1980
    0x52b494, 0x12d827, 0x16d5dc, 0x1b542f, 0x3b2424,  // 1985
    0x7a495a, 0x3a482d, 0x349822, 0x2958d6, 0x295c28,  // 1990
    0x555a1e, 0x15a831, 0x2d5425, 0x5b255b, 0x1d242e,  // 1995
    0x1a4c23, 0x54ad17, 0x14ac2a, 0x296c1f, 0x556895,  // 2000
    0x15a827, 0x2d95dc, 0x2e942f, 0x352425, 0x6a5559,  // 2005
    0x2a542c, 0x14b421, 0x2ab516, 0x2ad428, 0x56aa5e,  // 2010
    0x174831, 0x369426, 0x75299b, 0x39282e, 0x325823,  // 2015
    0x64b918, 0x15582a, 0x2ad41f, 0x56c895, 0x1b4828,  // 2020
    0x3a959c, 0x1c942f, 0x192c24, 0x325d59, 0x12ac2b,  // 2025
    0x156c20, 0x2b68d6, 0x2da829, 0x5d4ade, 0x2e4831,  // 2030
    0x2c9426, 0x692d9b, 0x29342d, 0x12b422, 0x256d57,  // 2035
    0x16b42a, 0x2ea81f, 0x6d4895, 0x364828, 0x7495dd,  // 2040
    0x34942f, 0x295424, 0x52b559, 0x12d82c, 0x1ad420,  // 2045
    0x36a8d6, 0x3b2829, 0x3a4a1f, 0x3a4c30, 0x349826,  // 2050
    0x29599b, 0x296c2d, 0x156822, 0x2b5517, 0x2d542a,  // 2055
    0x1d2820, 0x3a4cd4, 0x2a4c27, 0x54addc, 0x14ac2f,  // 2060
    0x2a6c23, 0x556959, 0x15a82c, 0x2d9421, 0x5d2916,  // 2065
    0x352829, 0x6a561e, 0x325431, 0x24b425, 0x2ab59a,  // 2070
    0x2ad42d, 0x16a823, 0x369517, 0x3a942a, 0x352820,  // 2075
    0x7454d5, 0x325827, 0x6559dc, 0x15582f, 0x2ad424,  // 2080
    0x5ad159, 0x1b502c, 0x3a9421, 0x3a2917, 0x1a2c28,  // 2085
    0x525e1d, 0x12ac30, 0x256c25, 0x2b699a, 0x2da82d,  // 2090
    0x1d5023, 0x5c9518, 0x2d142a, 0x2a2c1f, 0x54ac94,  // 2095
    0x12b427, 0x25addc, 0x16d42f, 0x36a825, 0x6d515b,  // 2100
    0x36882d, 0x351422, 0x6a3517, 0x2a542a, 0x52b65e,  // 2105
    0x135831, 0x2ad426, 0x36a99c, 0x3b282e, 0x3a8824,  // 2110
    0x751919, 0x35282c, 0x2a5820, 0x54d8d5, 0x156828,  // 2115
    0x2b55dd, 0x2d942f, 0x1d4825, 0x3a955a, 0x2a942d,  // 2120
    0x152c21, 0x2a5d16, 0x2aac29, 0x556adf, 0x15a831,  // 2125
    0x2da426, 0x6d499c, 0x35482f, 0x2c5423, 0x692d58,  // 2130
    0x25342b, 0x2ab420, 0x55a895, 0x16c828, 0x36a5dd,  // 2135
    0x3aa430, 0x364825, 0x74555a, 0x34982d, 0x255822,  // 2140
    0x4ab516, 0x2b5829, 0x1b501f, 0x36a454, 0x3aa426,  // 2145
    0x3a499c, 0x1a2c2e, 0x149c23, 0x255d57, 0x256c2a,  // 2150
    0x2b6820, 0x5b50d6, 0x1d5028, 0x5d25dd, 0x2d2430,  // 2155
    0x2a4c25, 0x54ad99, 0x14b42c, 0x25b421, 0x4da917,  // 2160
    0x36a829, 0x6e929f, 0x369032, 0x352427, 0x6a559b,  // 2165
    0x2a582e, 0x14b823, 0x2ab558, 0x2ad42a, 0x16a820,  // 2170
    0x7694d5, 0x3a9029, 0x7529dd, 0x352830, 0x2a5825,  // 2175
    0x54d99a, 0x15682c, 0x2b5421, 0x5b2917, 0x1d482a,  // 2180
    0x3a941e, 0x592894, 0x192c26, 0x2a5d9b, 0x2aac2d,  // 2185
    0x156823, 0x2d5558, 0x2ea42b, 0x2d4820, 0x6c94d5,  // 2190
    0x2c9428, 0x692ddd, 0x29342f, 0x0ab424, 0x55ad99,  // 2195
    // END TABLE
];
function caramosMonthLength(year, month) {
    if (month === 2)
        return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0 ? 29 : 28;
    return month === 4 || month === 6 || month === 9 || month === 11 ? 30 : 31;
}
// The lunar date {day, month, year, leap} of a Gregorian one (months count from 1; a leap month has the number of the
// month before it); null for no such day or one outside the table.
function caramosLunar(day, month, year) {
    if (!Number.isInteger(year) || !Number.isInteger(month) || !Number.isInteger(day))
        return null;
    let index = year - CARAMOS_LUNAR_FIRST_YEAR;
    if (index < 0 || index > CARAMOS_LUNAR_YEARS.length || month < 1 || month > 12
        || day < 1 || day > caramosMonthLength(year, month))
        return null;
    // Days from 1 January of the year in which the lunar year began.
    let days = day - 1;
    for (let m = 1; m < month; m++)
        days += caramosMonthLength(year, m);
    if (index === CARAMOS_LUNAR_YEARS.length || days < (CARAMOS_LUNAR_YEARS[index] & 63)) {
        index--;
        year--;
        days += caramosMonthLength(year, 2) === 29 ? 366 : 365;
    }
    if (index < 0)
        return null;
    const entry = CARAMOS_LUNAR_YEARS[index];
    days -= entry & 63;
    const leapMonth = entry >> 6 & 15;
    for (let place = 0; place < (leapMonth > 0 ? 13 : 12); place++) {
        const length = 29 + (entry >> (10 + place) & 1);
        // From the leap month on, the number is one behind the place.
        if (days < length)
            return { day: days + 1, month: leapMonth > 0 && place >= leapMonth ? place : place + 1, year: year,
                     leap: leapMonth > 0 && place === leapMonth };
        days -= length;
    }
    return null;
}
// The year's name in the cycle of sixty years, such as "Bính Ngọ" for 2026; the year 4 is Giáp Tý.
function caramosLunarYearName(year) {
    const can = ['Giáp', 'Ất', 'Bính', 'Đinh', 'Mậu', 'Kỷ', 'Canh', 'Tân', 'Nhâm', 'Quý'];
    const chi = ['Tý', 'Sửu', 'Dần', 'Mão', 'Thìn', 'Tỵ', 'Ngọ', 'Mùi', 'Thân', 'Dậu', 'Tuất', 'Hợi'];
    const place = ((year - 4) % 60 + 60) % 60;
    return `${can[place % 10]} ${chi[place % 12]}`;
}
// The lunar date of `date` in words: "Âm lịch: mùng 5 tháng Giêng năm Bính Ngọ" when `language` (the first of
// GLib.get_language_names()) is Vietnamese, else "Lunar calendar: day 5 of month 1, Bính Ngọ year"; '' outside the table.
function caramosLunarText(date, language) {
    const lunar = caramosLunar(date.getDate(), date.getMonth() + 1, date.getFullYear());
    if (!lunar)
        return '';
    const year = caramosLunarYearName(lunar.year);
    if (String(language || '').startsWith('vi')) {
        const day = lunar.day <= 10 ? `mùng ${lunar.day}` : String(lunar.day);
        const month = lunar.month === 1 ? 'Giêng' : lunar.month === 12 ? 'Chạp' : String(lunar.month);
        return `Âm lịch: ${day} tháng ${month}${lunar.leap ? ' nhuận' : ''} năm ${year}`;
    }
    return `Lunar calendar: day ${lunar.day} of month ${lunar.month}${lunar.leap ? ' (leap)' : ''}, ${year} year`;
}
// A date the Vietnamese way, "20 tháng 11 năm 2026": Cinnamon's own short date reads "Tháng 11 20, 2026".
function caramosVietnameseDate(date) {
    return `${date.getDate()} tháng ${date.getMonth() + 1} năm ${date.getFullYear()}`;
}
// The lunar day in a cell of the month grid: smaller than the day of the month, and not bold on weekends.
const CARAMOS_LUNAR_DAY_STYLE = 'font-size: 0.72em; font-weight: normal;';"""

# (file, the line that the block goes after, the block)
PATCHES = (
    ("calendar.js", "const MSECS_IN_DAY = 24 * 60 * 60 * 1000;\n",
     f"\n{START} (ticket H-1178): the Vietnamese lunar calendar, for the month grid and the applet.\n{LUNAR_JS}\n{END}\n"),
    ("calendar.js", "            group.add_actor(dot_box);\n",
     f"""            {START} (ticket H-1178): the lunar day under the day of the month, centred, smaller and lighter,
            // as calendars with lunar dates show it; "1/10" on the first day of a lunar month.
            // A day outside the table (1800-2199) has none.
            let caramosLunarDay = caramosLunar(iter.getDate(), iter.getMonth() + 1, iter.getFullYear()) || {{ day: '' }};
            let caramosLunarLabel = new St.Label({{
                text: caramosLunarDay.day === 1 ? `1/${{caramosLunarDay.month}}` : String(caramosLunarDay.day),
                style: CARAMOS_LUNAR_DAY_STYLE,
                x_align: Clutter.ActorAlign.CENTER,
            }});
            let caramosDay = new St.BoxLayout({{ vertical: true }});
            caramosDay.add_actor(new St.Label({{ text: iter.getDate().toString(), x_align: Clutter.ActorAlign.CENTER }}));
            caramosDay.add_actor(caramosLunarLabel);
            button.set_child(caramosDay);
            button.style = 'height: 2.75em;';
            dot_box.style = 'margin-top: 2.35em;';
            if ((caramosLunarDay.day === 1 || caramosLunarDay.day === 15) && iter.getMonth() == this._selectedDate.getMonth()) {{
                // Mùng 1 and rằm in CaramOS orange (owner 20/12; wall calendars mark them red); white under the pointer, like the day.
                let caramosRed = () => caramosLunarLabel.style = CARAMOS_LUNAR_DAY_STYLE + (button.hover ? '' : ' color: #e8930c;');
                button.connect('notify::hover', caramosRed);
                caramosRed();
            }} else {{
                caramosLunarLabel.opacity = 150;
            }}
            {END}
"""),
    ("applet.js", "            this.go_home_button.add_actor(this._date);\n",
     f"""            {START} (ticket H-1178): today's lunar date, under today's date and lighter.
            this._caramosLunar = new St.Label({{ style_class: "calendar-today-date-label",
                                                 style: "font-size: 1em; font-weight: normal; padding-top: 0.2em;" }});
            this._caramosLunar.opacity = 200;
            this.go_home_button.add_actor(this._caramosLunar);
            {END}
"""),
    ("applet.js", "        this._date.set_text(dateFormattedShort);\n",
     f"""        {START} (ticket H-1178): today's lunar date, at the top of the calendar and in the tooltip; in
        // Vietnamese, today's date in the Vietnamese order above it.
        let caramosLanguage = GLib.get_language_names()[0];
        let caramosLunarToday = Calendar.caramosLunarText(new Date(), caramosLanguage);
        if (String(caramosLanguage).startsWith('vi')) this._date.set_text(Calendar.caramosVietnameseDate(new Date()));
        if (this._caramosLunar) this._caramosLunar.set_text(caramosLunarToday);
        dateFormattedTooltip += "\\n" + caramosLunarToday;
        {END}
"""),
)


def patched(name: str, source: str) -> str:
    """The applet file with its lunar blocks; the same text when they are there already, "" when its lines are not
    the ones the blocks go after."""

    patches = [(anchor, block) for file, anchor, block in PATCHES if file == name]
    if source.count(START) == len(patches) and source.count(END) == len(patches):
        return source
    if START in source or END in source:
        return ""
    if any(source.count(anchor) != 1 for anchor, _block in patches):
        return ""
    for anchor, block in patches:
        source = source.replace(anchor, anchor + block, 1)
    return source


def without_blocks(source: str) -> tuple[str, str]:
    """The text without the lines from each start mark to its end mark, and those lines. An empty line right before a
    block goes with it: patched() put it there."""

    rest: list[str] = []
    blocks: list[str] = []
    inside = False
    for line in source.splitlines(keepends=True):
        if START in line:
            inside = True
            if rest and rest[-1] == "\n":
                rest.pop()
        (blocks if inside else rest).append(line)
        if END in line:
            inside = False
    return "".join(rest), "".join(blocks)


def _recorded_md5(path: Path, info: Path) -> str | None:
    """What dpkg says the package's own file has; None when it does not say."""

    try:
        lines = (info / f"{OWNER}.md5sums").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    return next((md5 for md5, _, name in (line.partition("  ") for line in lines) if f"/{name}" == str(path)), None)


def _without_older_blocks(source: str, info: Path) -> str:
    """calendar.js without the blocks of an earlier release; the same text when it has none or today's; "" when it is
    neither Cinnamon's own file otherwise nor as any release of CaramOS made it: somebody edited it."""

    rest, blocks = without_blocks(source)
    if not blocks or blocks == without_blocks(patched("calendar.js", rest))[1]:
        return source
    if hashlib.sha256(blocks.encode()).hexdigest() not in OLDER_BLOCKS:
        return ""
    # dpkg names the file where the package puts it, also when a test uses another folder.
    original = _recorded_md5(CALENDAR_DIR / "calendar.js", info)
    return rest if hashlib.md5(rest.encode(), usedforsecurity=False).hexdigest() == original else ""


def _write(path: Path, content: str) -> None:
    fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())  # an empty file after a power cut would be left alone from then on
        os.chmod(staging, path.stat().st_mode & 0o777)
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def restore(context: MigrationContext, directory: Path = CALENDAR_DIR, info: Path = DPKG_INFO) -> None:
    """Puts the lunar blocks into both files of the applet, or into neither; blocks of an earlier release become today's
    (`info`: dpkg's folder that records what the packages' own files have)."""

    files = {name: directory / name for name in ("calendar.js", "applet.js")}
    if any(path.is_symlink() or not path.is_file() for path in files.values()):
        context.log(f"no Cinnamon calendar applet in {directory}; nothing to change")
        return
    old = {name: path.read_text(encoding="utf-8") for name, path in files.items()}
    base = {**old, "calendar.js": _without_older_blocks(old["calendar.js"], info)}
    if not base["calendar.js"]:
        context.log(f"warning: {files['calendar.js']} is not as CaramOS made it; its lunar calendar stays as it is")
        return
    new = {name: patched(name, source) for name, source in base.items()}
    if not all(new.values()):
        context.log(f"warning: the calendar applet in {directory} is not as expected; it stays as it is")
        return
    changed = [name for name in files if new[name] != old[name]]
    if not changed:
        context.log("the calendar shows lunar dates already")
        return
    if base == old:
        context.log(f"show lunar dates in the calendar: {', '.join(changed)}")
    else:
        context.log(f"put the new lunar calendar into {files['calendar.js']}")
    if context.dry_run:
        return
    for name in changed:
        _write(files[name], new[name])


def run(context: MigrationContext) -> None:
    restore(context)
