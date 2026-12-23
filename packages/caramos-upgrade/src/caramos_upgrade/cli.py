"""caramos-upgrade: takes a CaramOS 1.x computer to CaramOS 2.x.

    caramos-upgrade --check    whether this computer can go, what would come and go, and what is in the way. Changes
                               nothing: its files are in /var/cache/caramos-upgrade, and go again at the end

Exit codes: 0 it can, 3 it cannot, 5 another program installs software, or this command runs already.
"""

from __future__ import annotations

import argparse
import fcntl
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import TextIO

from caramos_convert.checks import busy
from caramos_convert.texts import language
from caramos_convert.timeshift import READY
from caramos_convert.view import ViewError

from . import checks, support, texts
from .view import WORK, UpgradeView

CAN, CANNOT, RUNNING = 0, 3, 5
LOCK = Path("run/caramos-upgrade.lock")


def architecture() -> str:
    return subprocess.run(["dpkg", "--print-architecture"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          check=True).stdout.strip()


def check(root: Path, lang: str, out: TextIO, arch: str) -> int:
    """Look, and say what was found."""
    def say(*lines: str) -> None:
        print(*lines, sep="\n", file=out, flush=True)

    if busy(root):
        say(texts.word(lang, "busy"))
        return RUNNING
    view = UpgradeView(root, root / WORK.relative_to("/"))
    try:
        answer = support.ask(view, arch)
    except ViewError as error:
        # Without dpkg's database nobody knows what this computer is.
        say(*_listed(lang, "problems", [("dpkg-broken", str(error) + "\n")]), "", texts.word(lang, "cannot"))
        return CANNOT
    if answer.code:
        say(texts.REFUSALS[lang][answer.code])
        return CANNOT
    say(texts.word(lang, "looking"))
    try:
        found = checks.examine(view, answer.edition)
    finally:
        shutil.rmtree(view.work, ignore_errors=True)
    lines, simulation = ["", texts.word(lang, "title"), ""], found.simulation
    if simulation.upgrades and not simulation.error:
        lines += texts.plan(lang, len(simulation.installs), len(simulation.upgrades), simulation.removals,
                            simulation.download_bytes, simulation.disk_bytes, found.timeshift == READY)
        lines.append("")
    for heading, stops in (("problems", True), ("notes", False)):
        items = [(one.code, one.detail) for one in found.problems if one.stops == stops]
        lines += [*_listed(lang, heading, items), ""] if items else []
    say(*lines, texts.word(lang, "cannot" if found.stops else "can"), texts.word(lang, "unchanged"))
    return CANNOT if found.stops else CAN


def _listed(lang: str, heading: str, items: list[tuple[str, str]]) -> list[str]:
    lines = [texts.word(lang, heading)]
    for code, detail in items:
        sentence, command, words = texts.problem(lang, code, detail)
        lines += [f"- {sentence}".replace("\n", "\n    ")]
        if command:
            lines.append(f"    {command}")
        if words:
            lines += [f"    {texts.word(lang, 'details')}", *(f"    {line}" for line in words.strip().splitlines())]
    return lines


def main(argv: list[str], *, root: Path = Path("/"), env: Mapping[str, str] | None = None, stdout: TextIO | None = None,
         euid: int | None = None, arch: str | None = None) -> int:
    parser = argparse.ArgumentParser(prog="caramos-upgrade", description="Take CaramOS 1.x to CaramOS 2.x.")
    parser.add_argument("--check", action="store_true", required=True,
                        help="say whether this computer can go, and what is in the way; change nothing")
    parser.add_argument("--verbose", action="store_true", help="also print every command and what went wrong in it")
    args = parser.parse_args(argv)
    lang, out = language(os.environ if env is None else env), stdout or sys.stdout
    if (os.geteuid() if euid is None else euid) != 0:
        print(texts.word(lang, "need-root"), file=out)
        return CANNOT
    # The names of a person's sources are for the screen only: no file keeps them.
    logging.basicConfig(level=logging.INFO if args.verbose else logging.CRITICAL, format="%(message)s")
    (root / LOCK).parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(root / LOCK, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(texts.word(lang, "open-elsewhere"), file=out)
            return RUNNING
        return check(root, lang, out, arch or architecture())

