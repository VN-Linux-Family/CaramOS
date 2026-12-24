#!/usr/bin/env python3
"""translations.py: the .mo files of series/<codename>/po/<program>/<language>.po (debian/build.d/60-vietnamese).

  translations.py OUT      OUT is the package's tree

They go into locale-langpack, where Ubuntu's language packs are: no file of Mint's is ever at the same path, and a program
looks there only when /usr/share/locale has nothing for the language. So Mint's own translation counts from the day it comes.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_DIR / "tools"))

import series  # noqa: E402

FOLDER = "usr/share/locale-langpack"


def build(out: Path) -> None:
    own = series.own_folder(PACKAGE_DIR)
    for po in sorted(own.glob("po/*/*.po")) if own else []:
        target = out / FOLDER / po.stem / "LC_MESSAGES" / f"{po.parent.name}.mo"
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["msgfmt", "-c", "-o", str(target), str(po)], check=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: translations.py OUT")
    build(Path(sys.argv[1]))
