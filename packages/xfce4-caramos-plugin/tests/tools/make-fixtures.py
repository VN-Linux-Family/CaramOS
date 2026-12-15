#!/usr/bin/env python3
"""Writes tests/fixtures/<name>.json from the pure functions of the Python Control Center.

The C unit tests read these files and must produce the same answers as the Python code (the reference). Run it again
after the Python code changes; the fixtures are committed.

    python3 tests/tools/make-fixtures.py --python-root ../caramos-ota/usr/share/caramos-ota/xfce/control-center all
    python3 tests/tools/make-fixtures.py --python-root ... NAME

Only functions that need no GTK are called: `gi` is blocked, so an import of it fails loudly instead of loading it.
"""

import argparse
import datetime
import gzip
import json
import sys
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

# name -> function() returning a JSON-able value. Later steps add one function per fixture here.
FIXTURES = {}


def fixture(name):
    def register(function):
        FIXTURES[name] = function
        return function
    return register


@fixture("lunar")
def lunar_fixture():
    """Every day 1900-01-01 .. 2100-12-31 goes to lunar.csv.gz (`yyyy-mm-dd,ld,lm,ly,leap`, about 73000 lines, too many
    for JSON); the rest (year names, texts of the first 400 days of 2026) is the returned lunar.json."""
    from caramos_xfce_cc import lunar

    lines = []
    day = datetime.date(1900, 1, 1)
    while day <= datetime.date(2100, 12, 31):
        found = lunar.of(day)
        lines.append(f"{day.isoformat()},{found.day},{found.month},{found.year},{int(found.leap)}")
        day += datetime.timedelta(days=1)
    path = FIXTURES_DIR / "lunar.csv.gz"
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    # mtime 0: the same bytes every run, so a re-run shows no diff.
    with open(path, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9) as out:
        out.write(("\n".join(lines) + "\n").encode())
    print(f"wrote {path}")
    texts = []
    day = datetime.date(2026, 1, 1)
    for _ in range(400):
        found = lunar.of(day)
        texts.append({
            "date": day.isoformat(),
            "lunar_text": {"vi": lunar.lunar_text(day, "vi_VN.UTF-8"), "en": lunar.lunar_text(day, "en_US.UTF-8")},
            "cell_text": lunar.cell_text(found),
            "marked": lunar.marked(found),
            "vietnamese_date": lunar.vietnamese_date(day),
            "vietnamese_day_and_month": lunar.vietnamese_day_and_month(day),
        })
        day += datetime.timedelta(days=1)
    return {
        "year_names": {str(year): lunar.year_name(year) for year in range(1900, 2101)},
        "texts": texts,
    }


@fixture("month")
def month_fixture():
    """days(y, m, first) of every month 2020-2030 for Sunday and Monday, and a few shifted() results."""
    from caramos_xfce_cc import month

    grids = []
    for year in range(2020, 2031):
        for number in range(1, 13):
            for first in (month.SUNDAY, month.MONDAY):
                grids.append({"year": year, "month": number, "first": first,
                              "days": [[d.year, d.month, d.day] for d in month.days(year, number, first)]})
    shifts = [{"year": y, "month": m, "by": by, "result": list(month.shifted(y, m, by))}
              for y, m in ((2026, 1), (2026, 12), (2027, 6)) for by in (-25, -13, -12, -1, 0, 1, 13, 24)]
    keywords = ["first_weekday=1\nweek-1stday=19971130\n", "first_weekday=2\nweek-1stday=19971130\n",
                "first_weekday=2\nweek-1stday=19971201\n", "first_weekday=7\nweek-1stday=19971201\n",
                "first_weekday=1\nweek-1stday=19971202\n", "first_weekday=0\nweek-1stday=19971130\n",
                "first_weekday=8\nweek-1stday=19971130\n", "first_weekday=x\nweek-1stday=19971130\n",
                "week-1stday=19971130\n", "first_weekday=1\n", ""]
    return {"grids": grids, "shifts": shifts,
            "week_start": [{"keywords": k, "result": month.week_start(k)} for k in keywords]}


def setup_imports(python_root):
    sys.modules["gi"] = None  # `import gi` raises ImportError: no GTK in the fixtures
    sys.path.insert(0, str(Path(python_root).resolve()))


def write(name, data):
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIXTURES_DIR / f"{name}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--python-root", required=True, help="the control-center folder that holds caramos_xfce_cc")
    parser.add_argument("name", nargs="?", default="all", help="a fixture name, or `all` (the default)")
    args = parser.parse_args(argv)
    setup_imports(args.python_root)
    if args.name == "all":
        names = sorted(FIXTURES)
    elif args.name in FIXTURES:
        names = [args.name]
    else:
        parser.error(f"unknown fixture {args.name!r}; known: {', '.join(sorted(FIXTURES)) or 'none yet'}")
    for name in names:
        write(name, FIXTURES[name]())
    if not names:
        print("no fixtures defined yet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
