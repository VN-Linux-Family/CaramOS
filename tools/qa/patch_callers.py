"""What calls the code that a patch changes: packages/caramos-desktop/patches/callers.tsv, for cinnamon_patch_check.py.

A patch file that applies proves that its lines are there, not that anything runs them. Cinnamon 6.8 kept
inputMethod.js, so the patch of the hidden password applied, and made another class for Fcitx in main.js: the change was
there and did nothing. A row of the table names a file, a regular expression with one group, and everything that the
group finds in that file. When a new Mint finds something more, something less or something else, a person has to look
whether the patch still does its work.

    <patch>  <major.minor of the owner, or newer>  <path>  <regular expression>  <all that it finds, with spaces between>

As with the patch files, the rows with the newest version that is not newer than the owner's count.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple


class Caller(NamedTuple):
    name: str  # the patch, a folder of patches/
    since: tuple[int, int]
    path: str  # of the same package, relative to its root
    pattern: re.Pattern[str]
    wanted: tuple[str, ...]


def load(table: Path) -> list[Caller]:
    callers = []
    for number, line in enumerate(table.read_text(encoding="utf-8").splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        columns = line.split("\t")
        if len(columns) != 5 or not re.fullmatch(r"\d+\.\d+", columns[1]) or not columns[2].startswith("/"):
            raise ValueError(f"{table}:{number}: <patch> <major.minor> </path> <expression> <found> is wanted")
        name, since, path, expression, wanted = columns
        pattern = re.compile(expression, re.MULTILINE)
        if pattern.groups != 1 or not wanted.split():
            raise ValueError(f"{table}:{number}: an expression with one group is wanted, and what it finds")
        major, minor = since.split(".")
        callers.append(Caller(name, (int(major), int(minor)), path[1:], pattern, tuple(sorted(wanted.split()))))
    return callers


def problems(callers: list[Caller], name: str, version: str, text: Callable[[str], str | None]) -> list[str]:
    """One line for each row of the patch `name` that is not true for an owner of this version. text() gives a file of
    the owner as it is once the patches are in, or None when it is not there."""

    number = re.match(r"^(?:\d+:)?(\d+)\.(\d+)", version)
    own = (int(number[1]), int(number[2])) if number else (0, 0)
    rows = [caller for caller in callers if caller.name == name]
    if not rows:
        return []
    newest = max((caller.since for caller in rows if caller.since <= own), default=None)
    if newest is None:
        return [f"{name}: callers.tsv has no row for {version}"]
    lines = []
    for caller in rows:
        if caller.since != newest:
            continue
        content = text(caller.path)
        found = sorted(set(caller.pattern.findall(content or "")))
        if tuple(found) != caller.wanted:
            lines.append(f"{name}: {caller.path}: {' '.join(caller.wanted)} is wanted, not {' '.join(found) or 'nothing'}")
    return lines
