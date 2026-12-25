"""A power cut at every point of a whole conversion (plan-phase-3 Task 9; TC-CONV-09, Review Focus 1 and 5), on the
computers of whole.py.

Three sweeps. CARAMOS_CONVERT_CUT ends the engine before each of its own writes (caramos_convert/cut.py). QA_KILL_AT ends
dpkg, and the engine with it, before each counted command of the maintainer scripts (fakepkg.failpoints), and
QA_KILL_RENAME in the middle of dpkg's own work, where it renames a file, in each of its calls. After each cut
the network is gone, somebody logs in, and the computer starts until the engine is through with it. What it is then is
compared with the same computer without a cut.

`make test` cuts once at every name of cut.POINTS, at a few commands of the scripts, and once in the largest call of each
kind of dpkg. $CARAMOS_SWEEPS=all (`make test-cuts`, convert-cuts.yml) cuts at every point of every scenario, each time the
engine comes to it, at every command, at every renamed file of every call of dpkg that configures or purges, and at some
of the thousands of each call that unpacks.
$CARAMOS_SWEEPS_PART=2/4 makes the second of four equal parts of them, so that four computers can share the work.
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import multiprocessing
import os
import re
import shutil
import signal
import subprocess
import sys
import traceback
import types
import unittest
import unittest.mock
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cuts
from aptrepo import UBUNTU
from fakepkg import make_deb
from harness import pool_workers
from test_whole import CARAMOS, PERSONS_LOTUS
from whole import CACHE, CONVERT, FLAG, MARK, STARTED, Whole, differences, fresh_folder, ours, processes

from caramos_convert import cut, engine, finish, locks

ALL = os.environ.get("CARAMOS_SWEEPS") == "all"
# Which part of the cuts, of how many.
PART, PARTS = (int(number) for number in (os.environ.get("CARAMOS_SWEEPS_PART") or "1/1").split("/"))
KILLED = -signal.SIGKILL
# More than there are: a run that only counts.
NEVER = 10**6
# How the runner may answer while the packages can be half there, or before the restart: with None nothing of it is there.
WAITS = ("wait", None)
TEMPLATE, UNCUT = "template", "uncut"
# Seconds one cut may take with all its starts, many times what it takes on GitHub's runners. A cut that hangs is named,
# with where it hung, instead of holding its part until the job's limit ends it without a word (a part of the first
# run on GitHub, 23/12).
TRY_LIMIT = 900


# -- the computers ------------------------------------------------------------------------------------------------------
def smooth(base: Path) -> Whole:
    computer = Whole(base)
    computer.write(*PERSONS_LOTUS)
    return computer


def older(base: Path) -> Whole:
    """Mint's own upgrade first."""
    computer = Whole(base, edition="xfce", release="22.1")
    computer.write(*PERSONS_LOTUS)
    return computer


def fails_once(base: Path) -> Whole:
    """A package of Ubuntu's whose script fails the first time: apt ends in the middle, with CaramOS's packages half
    there, and the repair brings the rest."""
    computer = smooth(base)
    script = '#!/bin/sh\nif [ "$1" = configure ] && ! [ -e "$QA_COMPUTER/failed" ]; then : > "$QA_COMPUTER/failed"; exit 1; fi\n'
    folder = base / "made"
    folder.mkdir()
    deb = make_deb(folder, "fcitx5", {"/usr/share/qa/fcitx5": "fcitx5 1\n"}, postinst=script)
    computer.machine.repositories[UBUNTU].add("fcitx5", deb=deb)
    computer.machine.publish()
    return computer


def broken_app(base: Path) -> Whole:
    """An app that CaramOS recommends, whose script always fails. After two tries of everything together the engine takes
    it out again, because the list of what this conversion brings (install.TO_COME, in the private cache) names it, and
    converts without it (journal.left_out). A cut on that way finds the list after the restart."""
    computer = smooth(base)
    script = '#!/bin/sh\nif [ "$1" = configure ]; then echo "flameshot cannot start" >&2; exit 1; fi\n'
    folder = base / "made"
    folder.mkdir()
    deb = make_deb(folder, "flameshot", {"/usr/share/qa/flameshot": "flameshot 1\n"}, postinst=script)
    computer.machine.repositories[UBUNTU].add("flameshot", deb=deb)
    computer.machine.publish()
    return computer


def refuses(name: str, make: Callable[[Path], Whole], base: Path) -> Whole:
    """apt's own hook, a program of the person's, refuses every install that has this package."""
    computer = make(base)
    computer.write("/etc/apt/apt.conf.d/98refuse", f'DPkg::Pre-Install-Pkgs {{ "! grep -q /{name}_"; }};\n')
    return computer


def ota_removed(base: Path) -> Whole:
    """A CaramOS whose packages were removed and not purged: the four files do not come back by themselves."""
    computer = smooth(base)
    if computer.run() != 0:
        raise AssertionError(computer.output())
    computer.restart()
    computer.dpkg_ok("--remove", *sorted(CARAMOS[computer.edition]), "caramos-artwork")
    computer.dpkg_ok("--install", str(ours()[CONVERT]))
    computer.trusted()
    computer.forget()
    computer.window({"offer": [STARTED]})
    return computer


@dataclasses.dataclass(frozen=True)
class Scenario:
    """`before`: a cut that is there already, and the engine whose cuts are looked at is the one of the next start.
    `lost`: a file that the cut has taken."""

    make: Callable[[Path], Whole]
    code: str = "converted"
    before: str = ""
    lost: str = ""
    kills: bool = False


SCENARIOS = {
    "22.3": Scenario(smooth, kills=True),
    "22.1": Scenario(older, kills=True),
    "at the start": Scenario(smooth, before="before-apt"),
    "at the start, all but the end": Scenario(smooth, before="journal-removed"),
    # Without dpkg's log no script runs once more, and nobody but the converter itself sets the flag for dconf.
    "at the start, all but the end, no log": Scenario(smooth, before="journal-removed", lost="var/log/dpkg.log"),
    "fails once": Scenario(fails_once),
    "a broken app": Scenario(broken_app),
    "caramos-ota removed": Scenario(ota_removed),
    "refuses CaramOS": Scenario(functools.partial(refuses, "caramos-ota", smooth), "undone"),
    "refuses 22.3": Scenario(functools.partial(refuses, "mint-info-xfce", older), "undone"),
    "22.3, refuses CaramOS": Scenario(functools.partial(refuses, "caramos-ota", older), "upgraded-only"),
}


def folder_of(folder: Path, name: str) -> Path:
    """apt splits the options of a source at a space."""
    return folder / re.sub(r"[^a-z0-9.]+", "-", name.lower())


# -- one cut --------------------------------------------------------------------------------------------------------------
def prepare(folder: Path, name: str) -> dict:
    """The computer of a scenario, as it is before the engine that is cut, and the same without a cut: what its engine
    passes, and what it leaves. In a process of the pool, as everything below."""
    cuts.quiet(lambda *_: None)
    scenario, base = SCENARIOS[name], folder_of(folder, name)
    base.mkdir()
    computer = scenario.make(base / TEMPLATE)
    begin = computer.end_state()
    argv = ()
    if scenario.before:
        if computer.run(cut_at=scenario.before) != KILLED:
            raise AssertionError(f"{name}: no cut at {scenario.before}")
        computer.offline()
        next_start(computer)
        if scenario.lost:
            (computer.root / scenario.lost).unlink()
        argv = ("--boot",)
    uncut = computer.twin(base / UNCUT)
    if scenario.code != "converted":
        uncut.window({"offer": [STARTED], f"result:{scenario.code}": ["close"]})
        computer.window({"offer": [STARTED], f"result:{scenario.code}": ["close"]})
    uncut.wait(uncut.start(*argv, kill_at=NEVER, kill_rename=f"--none 1 {NEVER}"))
    # At the start there is no window, so no result.
    ended = "converted" if scenario.before and uncut.journal() is None and uncut.reboots() else "not through"
    if not scenario.before:
        ended = uncut.result()["code"]
    if ended != scenario.code:
        raise AssertionError(f"{name}: {ended}\n{uncut.output()[-3000:]}")
    found = {"computer": computer, "argv": argv, "passed": uncut.passed(), "commands": uncut.counted(),
             "renames": uncut.renames(),
             "begin": begin, "end": uncut.end_state(), "reboots": uncut.reboots()}
    shutil.rmtree(uncut.base)
    return found


def next_start(computer: Whole) -> None:
    """A start of the computer up to our unit. caramos-ota's has been there: it runs `dconf update` and takes the flag."""
    computer.restart()
    computer.forget()
    (computer.root / FLAG).unlink(missing_ok=True)


def stage_of(computer: Whole) -> str:
    journal = computer.journal()
    if journal:
        return journal["stage"]
    return "finish" if (computer.root / MARK).exists() else "none"


def as_before(before: dict, after: dict) -> list[str]:
    """What is different, apart from caramos-ota's lock file. The engine makes it before its first journal, so after a cut
    between the two it stays, with our word in it. Nothing reads it there, and the next conversion takes it away."""
    files = after["files"]
    lock, parent = str(locks.OTA_LOCK), str(locks.OTA_LOCK.parent)
    if lock not in before["files"] and files.get(lock, ("", b""))[1] == locks.MADE:
        added = {lock, parent} - set(before["files"])
        after = after | {"files": {name: entry for name, entry in files.items() if name not in added}}
    return differences(before, after)


class TooLong(Exception):
    """With what ran at that moment (whole.processes)."""


def try_cut(folder: Path, name: str, given: dict, where: str | int) -> dict:
    """Cut there, and go on until the computer is through: what was wrong, in words. At most TRY_LIMIT seconds."""
    base = (folder_of(folder, name) / re.sub("[ :]", "-", str(where))).resolve()

    def too_long(*_: object) -> None:
        # Here, where nothing has been ended yet.
        raise TooLong("what runs:\n" + "\n".join(processes(base, os.getpid())))

    previous = signal.signal(signal.SIGALRM, too_long)
    signal.alarm(TRY_LIMIT)
    try:
        return _try_cut(folder, name, given, where)
    except TooLong:
        hung = traceback.format_exc()
        # The engine, a fork in a process group of its own, and what it started.
        with contextlib.suppress(OSError, ValueError):
            os.killpg(int((base / "engine").read_text(encoding="ascii")), signal.SIGKILL)
        Whole.end_leftovers(types.SimpleNamespace(base=base))
        return {"scenario": name, "where": where, "killed": False, "stage": "?",
                "wrong": [f"end: not through after {TRY_LIMIT} s:\n{hung}"]}
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def _try_cut(folder: Path, name: str, given: dict, where: str | int) -> dict:
    cuts.quiet(lambda *_: None)
    scenario, wrong = SCENARIOS[name], []
    computer = given["computer"].twin(folder_of(folder, name) / re.sub("[ :]", "-", str(where)))
    how = {"kill_at": where} if isinstance(where, int) else {"kill_rename" if where.startswith("--") else "cut_at": where}
    code = computer.wait(computer.start(*given["argv"], **how))
    found = {"scenario": name, "where": where, "killed": code == KILLED, "stage": stage_of(computer), "wrong": wrong}
    if code != KILLED:
        wrong.append(f"the engine was not killed: {code}")
        return found
    computer.offline()
    if computer.journal() is not None:
        outcome, end, restarts = scenario.code, given["end"], int(scenario.code == "converted")
    elif (computer.root / MARK).exists():
        # Nothing would finish the rest, and nothing has to: this is CaramOS, maybe with our own package.
        outcome, end, restarts = "converted", given["end"], 0
    else:
        # Before the first journal it is the computer that it was.
        outcome, end, restarts = "", given["begin"], 0
    logins, made = [computer.login()["action"]], 0
    for _ in range(engine.STARTS):
        computer.restart()
        if computer.journal() is None:
            break
        next_start(computer)
        computer.run("--boot")
        made += computer.reboots()
        if computer.journal() is not None or (computer.root / MARK).exists():
            logins.append(computer.login()["action"])
    if set(logins) - set(WAITS) or computer.stamp.exists():
        wrong.append(f"login: {logins} before the conversion was over")
    if computer.journal() is not None:
        wrong.append(f"end: not through after {engine.STARTS} starts: {computer.output()[-3000:]}")
        return found
    if made != restarts:
        wrong.append(f"end: {made} restarts by us, not {restarts}")
    if outcome == "converted":
        # Also after a cut right before the purge, which nothing of ours would come back to.
        downloads = sorted(path.name for path in (computer.root / CACHE).rglob("*.deb"))
        if downloads:
            wrong.append(f"end: the downloads stay: {' '.join(downloads[:5])}")
        if not restarts:
            # Whoever calls dpkg next: it takes what it had written into updates/ before the cut into its status. The
            # package itself may stay after a cut before or in its own purge, half-installed then (the brief allows it to
            # stay); purged, the rest compares.
            done = computer.dpkg(*(("--purge", CONVERT) if CONVERT in computer.states() else ("--configure", "-a")))
            if done.returncode:
                wrong.append(f"end: dpkg afterwards: {done.stderr}")
        wrong += [f"end: {line}" for line in finish.what_is_missing(computer.edition, computer.root)]
    compare = differences if outcome else as_before
    wrong += [f"end: {line}" for line in compare(end, computer.end_state())]
    actions = [computer.login()["action"] for _ in range(2)]
    if actions != (["convert", "run"] if outcome == "converted" else [None, None]):
        wrong.append(f"login: {actions} afterwards")
    if not wrong:
        shutil.rmtree(computer.base)
    return found


def renames(call: str, count: int) -> list[int]:
    """Which of the files that dpkg renames in a call (`--unpack 2`)."""
    if not ALL:
        return [count // 2 + 1]
    if not call.startswith("--unpack "):
        return list(range(1, count + 1))
    return sorted(number for number in {*range(1, 100, 9), *range(100, count + 1, max(1, count // 40))} if number <= count)


def calls(renamed: dict[str, int]) -> dict[str, int]:
    """The calls of dpkg whose renames are cut: all of them, or without $CARAMOS_SWEEPS the largest of each kind."""
    if ALL:
        return renamed
    largest: dict[str, str] = {}
    for call, count in renamed.items():
        kind = call.partition(" ")[0]
        if count > renamed.get(largest.get(kind, ""), -1):
            largest[kind] = call
    return {call: renamed[call] for call in largest.values()}


def chosen(prepared: dict[str, dict]) -> list[tuple[str, str | int]]:
    """Which cuts are made. Without $CARAMOS_SWEEPS each name once, in the first scenario that comes to it, and of the
    commands the first and the last of each scenario and two between."""
    found: list[tuple[str, str | int]] = []
    names = set()
    for name, given in prepared.items():
        for point, times in given["passed"].items():
            if ALL:
                found += [(name, f"{point}:{number}") for number in range(1, times + 1)]
            elif point not in names:
                found.append((name, f"{point}:1"))
            names.add(point)
        count = given["commands"]
        if SCENARIOS[name].kills:
            some = range(1, count + 1) if ALL else sorted({1, count // 3, count * 2 // 3, count})
            found += [(name, number) for number in some]
            for call, renamed in calls(given["renames"]).items():
                found += [(name, f"{call} {number}") for number in renames(call, renamed)]
    return found


class CutTests(unittest.TestCase):
    """The cuts are made once, side by side, and each test looks at one side of them."""

    @classmethod
    def setUpClass(cls) -> None:
        # Made here, for the processes of the pool too.
        ours()
        cls.folder = fresh_folder(cls.addClassCleanup, "caramos-convert-cuts-")
        with ProcessPoolExecutor(pool_workers(), mp_context=multiprocessing.get_context("fork")) as pool:
            started = {name: pool.submit(prepare, cls.folder, name) for name in SCENARIOS}
            cls.prepared = {name: future.result() for name, future in started.items()}
            cls.chosen = chosen(cls.prepared)
            tries = [pool.submit(try_cut, cls.folder, name, cls.prepared[name], where)
                     for name, where in cls.chosen[PART - 1::PARTS]]
            cls.found = [future.result() for future in tries]
        print(f"{len(cls.found)} of {len(cls.chosen)} cuts")
        for name, given in cls.prepared.items():
            print(f"{name}: {given['commands']} commands, renamed {given['renames']}, {dict(given['passed'])}")

    def assert_nothing_wrong(self, side: str) -> None:
        for found in self.found:
            wrong = [line for line in found["wrong"] if line.startswith(side)]
            with self.subTest(scenario=found["scenario"], where=found["where"]):
                self.assertEqual(wrong, [], "\n".join(wrong))

    def test_every_cut_cuts(self) -> None:
        """Without this a sweep could go by without a single cut: every name of cut.POINTS, and a command of the scripts in
        each of the three stages."""
        self.assertEqual([(found["scenario"], found["where"]) for found in self.found if not found["killed"]], [])
        self.assertEqual(len(self.found), len(self.chosen[PART - 1::PARTS]))
        places = [where for _, where in self.chosen if isinstance(where, str)]
        self.assertEqual({where.partition(":")[0] for where in places if not where.startswith("--")}, set(cut.POINTS))
        self.assertEqual({where.partition(" ")[0] for where in places if where.startswith("--")},
                         {"--unpack", "--configure", "--purge"})
        if PARTS == 1:
            self.assertEqual({found["stage"] for found in self.found if isinstance(found["where"], int)},
                             {"mint", "caramos", "finish"})
        # Each call of dpkg counts its own renames: from 22.1 it configures three times, and unpacks twice.
        renamed = self.prepared["22.1"]["renames"]
        self.assertGreater(sum(call.startswith("--configure ") for call in renamed), 1, renamed)
        if ALL:
            cut_calls = {(name, where.rpartition(" ")[0]) for name, where in self.chosen
                         if isinstance(where, str) and where.startswith("--")}
            self.assertEqual(cut_calls, {(name, call) for name, given in self.prepared.items() if SCENARIOS[name].kills
                                         for call, count in given["renames"].items() if count})

    def test_every_cut_finishes_offline(self) -> None:
        """TC-CONV-09, Review Focus 5: files and dpkg's status as without a cut, and exactly one restart by us, or none when
        the journal had gone already."""
        self.assert_nothing_wrong("end: ")

    def test_login_at_every_cut(self) -> None:
        """Review Focus 1: the account waits, without a stamp, until the journal and the mark in /run are gone. Then it is
        converted once."""
        self.assert_nothing_wrong("login: ")


class LimitTests(unittest.TestCase):
    def test_a_cut_that_hangs_is_named(self) -> None:
        """With the whole way to the call that waits, and what runs of the computer: here a program that somebody started
        and left, which holds the pipe that the call reads."""
        folder = fresh_folder(self.addCleanup, "caramos-convert-cuts-")
        base = (folder_of(folder, "22.3") / "journal-1").resolve()

        def hangs(*_: object) -> dict:
            subprocess.run(["sh", "-c", "sleep 30 &"], env=os.environ | {"QA_COMPUTER": str(base)}, capture_output=True,
                           check=False)
            return {}

        with unittest.mock.patch.object(sys.modules[__name__], "_try_cut", hangs), \
                unittest.mock.patch.object(sys.modules[__name__], "TRY_LIMIT", 1):
            found = try_cut(folder, "22.3", {}, "journal:1")
        self.assertEqual((found["scenario"], found["where"], found["killed"]), ("22.3", "journal:1", False))
        words, = found["wrong"]
        self.assertIn("not through after 1 s", words)
        for where in ("in try_cut", "in hangs", "in communicate"):
            self.assertIn(where, words)
        held = re.search(r"^ *\d+ S \S+ sleep 30, pipes 1=(pipe:\[\d+\]) 2=pipe:\[\d+\]$", words, re.MULTILINE)
        self.assertIsNotNone(held, words)
        # The other end, at the one who waits.
        self.assertRegex(words, rf"(?m)^{os.getpid()} .* \d+={re.escape(held[1])}")
        self.assertEqual(processes(base), [])


class NothingUnpackedTests(unittest.TestCase):
    def test_cut_before_the_first_unpack_is_mint(self) -> None:
        """The cache is lost with the power, so nothing can come any more: the engine undoes the rest, and the whole
        computer is as it was."""
        cuts.quiet(self.addCleanup)
        folder = fresh_folder(self.addCleanup, "caramos-convert-cuts-")
        start = smooth(folder / TEMPLATE)
        before = start.end_state()
        for where in ("journal:1", "source-moved:1", "accounts:1", "before-apt:1"):
            with self.subTest(where=where):
                computer = start.twin(folder / where.replace(":", "-"))
                self.assertEqual(computer.run(cut_at=where), KILLED)
                computer.offline()
                for deb in (computer.root / CACHE).rglob("*.deb"):
                    deb.unlink()
                computer.restart()
                computer.run("--boot")
                self.assertIsNone(computer.journal())
                self.assertEqual(computer.reboots(), 0)
                compare = as_before if where == "journal:1" else differences
                self.assertEqual(compare(before, computer.end_state()), [])
                self.assertEqual(computer.states()[CONVERT], "ii")


if __name__ == "__main__":
    unittest.main()
