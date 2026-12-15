#!/usr/bin/env python3
"""Writes tests/fixtures/<name>.json from the pure functions of the Python Control Center.

The C unit tests read these files and must produce the same answers as the Python code (the reference). Run it again
after the Python code changes; the fixtures are committed.

    python3 tests/tools/make-fixtures.py --python-root ../caramos-ota/usr/share/caramos-ota/xfce/control-center all
    python3 tests/tools/make-fixtures.py --python-root ... NAME

Only functions that need no GTK are called: `gi` is blocked, so an import of it fails loudly instead of loading it.
"""

import argparse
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
