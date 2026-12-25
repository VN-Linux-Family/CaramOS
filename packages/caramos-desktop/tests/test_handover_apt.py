"""The handover from the migrations to the packages against the real apt and dpkg: a CaramOS 1.5.4 computer, CaramOS's
real packages, a repository on 127.0.0.1, and a power cut at every place (design 4.5; plan-phase-4b, Task 13; the
computer: handover_root.py). The step lies in a registry of the test only: no caramos-ota has it before 1.7.0 is out.

Needs the built packages: $CARAMOS_DESKTOP_DEBS and $CARAMOS_OTA_DEB (`make test` gives both); skipped without them,
failed in CI. `make test` runs one case, test_a_1_5_4_computer for Cinnamon; CARAMOS_SWEEPS=all runs them all
(.github/workflows/handover.yml), and CARAMOS_CUTS=every cuts at every command of the scripts and every fifth rename of
dpkg as well, by hand.
"""

from __future__ import annotations

import importlib
import multiprocessing
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import fakepkg
import handover_root
import harness
import workflow_paths
from apt_root import OTA, OTA_SOURCE, Engine, Repo, version
from handover_root import (ARCHIVES, ARTWORK, BEGUN, BRANDING, CINNAMON, CINNAMON_NEWER, COMMON, DISTRIB, EDITIONS,
                           FROM, LATER, PLUGIN, RECORD, STATE, STEP, STEP_CUTS, TRIM, TYPING, Cut, Day, HandoverRoot,
                           Ran, World, day_run, differences, meta, parts, places, prepare, record, settings, start, system,
                           update, version_of)

ALL_SWEEPS = os.environ.get("CARAMOS_SWEEPS") == "all"
EVERY_CUT = os.environ.get("CARAMOS_CUTS") == "every"
sweep = unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
TOP = workflow_paths.TOP
WORKFLOW = TOP / ".github/workflows/handover.yml"

NIGHT = Day(network=False)      # a start without a network
AT_HOME = Day(sessions=("lan",), enabled=False)  # somebody presses "Cập nhật ngay"; automatic updates are off
NIGHT_AT_HOME = Day(network=False, enabled=False)
CONFFILE_QUESTION = "What would you like to do about it"
KEPT = "adopt: kept user file"
MENU = "xfce4-whiskermenu-plugin"      # the Start menu's plugin of Xfce, Ubuntu's own package

DIST = ".dpkg-dist"
WORLD: World | None = None


def world() -> World:
    global WORLD
    if WORLD is None:
        WORLD = World()
    return WORLD


def tearDownModule() -> None:
    if WORLD is not None:
        WORLD.close()


def manually() -> int:
    return update(manual=True)


def removed_by_the_step(text: str) -> set[str]:
    return set(re.findall(r"leftovers: removed (/\S.*)$", text, re.MULTILINE))


def problems_of(root: HandoverRoot, *, without_meta: bool = False) -> list[str]:
    """What is wrong with a computer that says it was handed over; [] for a healthy one."""

    edition, found = root.edition, []
    states, wanted = root.states(), [*parts(edition), *([] if without_meta else [meta(edition)])]
    if not root.done:
        found.append("no marker")
    if root.there(BEGUN):
        found.append("the record of the begun handover is still there")
    found += [f"{name} is {states.get(name)}" for name in wanted
              if states.get(name) != ("ii", version_of(name))]
    found += [f"{name} is {state}" for name, state in states.items() if state[0] not in ("ii", "hi", "rc")]
    if audit := root.command("dpkg", "--audit").stdout:
        found.append(f"dpkg --audit: {audit}")
    check = root.command("apt-get", "check", check=False)
    if check.returncode != 0:
        found.append(f"apt-get check: {check.stdout}{check.stderr}")
    found += root.failures()
    automatic = set(root.command("apt-mark", "showauto").stdout.split())
    # As on the ISO: caramos-artwork alone. The panel's plugin was there before, and keeps the mark that it had.
    if (marked := automatic & {*wanted} - {PLUGIN}) != {ARTWORK}:
        found.append(f"marked as automatic: {sorted(marked)}")
    unneeded = root.command("apt-get", "-s", "autoremove").stdout
    found += [f"autoremove would take {name}" for name in wanted if f"Remv {name} " in unneeded]
    for folder, _folders, names in os.walk(root.path("etc")):
        found += [f"left in /etc: {Path(folder, name).relative_to(root.base)}" for name in names
                  if name.endswith((".caramos-adopt", ".dpkg-new", ".dpkg-tmp", ".caramos-put-back"))]
    return found


def typing(root: HandoverRoot) -> list[str]:
    """The files of the input method that a login would not find under their own names."""

    return [path for path in TYPING if not root.path(path).is_file()]


class Case(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        if fakepkg.SERIES != "noble":
            self.skipTest("the handover is of CaramOS 1.x alone: 2.x never begins one (caramos_ota/series.py)")
        self.world = world()

    def computer(self, edition: str = "cinnamon", **how: object) -> HandoverRoot:
        root = self.world.computer(edition, **how)
        self.addCleanup(root.remove)
        return root

    def assert_ended(self, ran: Ran, value: object = 0) -> None:
        self.assertEqual((0, value), (ran.code, ran.value), ran.end)

    def assert_handed_over(self, root: HandoverRoot, ran: Ran, *, without_meta: bool = False) -> None:
        self.assert_ended(ran)
        self.assertEqual([], problems_of(root, without_meta=without_meta), ran.end)
        self.assertNotIn(CONFFILE_QUESTION, ran.text)

    def handed_over(self, edition: str, change: Callable[[HandoverRoot], object], *, release: str = FROM,
                    without_meta: bool = False) -> tuple[HandoverRoot, Ran]:
        """A computer that somebody changed, handed over in the daytime."""

        root = self.computer(edition, release=release)
        change(root)
        ran = root.run(update, Day())
        self.assert_handed_over(root, ran, without_meta=without_meta)
        return root, ran

    def assert_waits(self, root: HandoverRoot, ran: Ran, reason: str, before: dict[str, object]) -> None:
        """The step waits for this reason and nothing of the computer has changed."""

        self.assertIn(f"Waiting: {STEP}: {reason}", ran.text, ran.end)
        self.assertFalse(root.done)
        after = system(root)
        self.assertEqual("", differences({**before, "state": 0}, {**after, "state": 0}), ran.end)


class ComputerTests(Case):
    def test_a_1_5_4_computer(self) -> None:
        """Both editions, at a start without a network after a day that prepared it (TC-HO-21, TC-HO-25)."""

        for edition in EDITIONS if ALL_SWEEPS else EDITIONS[:1]:
            with self.subTest(edition=edition):
                self.at_a_start(edition, FROM)

    @sweep
    def test_a_1_6_0_computer(self) -> None:
        for edition in EDITIONS:
            with self.subTest(edition=edition):
                self.at_a_start(edition, LATER)

    def at_a_start(self, edition: str, release: str) -> None:
        root = self.computer(edition, release=release, prepared=True)
        self.assertEqual([], typing(root))
        before = system(root)
        ran = root.run(start, NIGHT)
        self.assert_handed_over(root, ran)
        self.assertNotIn(KEPT, ran.text)
        after = system(root)
        # The ISO has everything that the packages need: nothing else came, and nothing went.
        new = {name: number for name, number in after["packages"].items() if before["packages"].get(name) != number}
        self.assertEqual({*parts(edition), meta(edition)}, set(new))
        self.assertEqual(set(), before["packages"].keys() - after["packages"].keys())

        was, now = before["files"], after["files"]
        gone = {f"/{path}" for path, what in was.items() if path.startswith("etc/") and path not in now
                and what[0] != "folder"}
        # What a package keeps out of use (20-boot.hide: Mint's name for GRUB) is there, at the name of its diversion.
        hidden = {path for path in gone if f"{path}{DISTRIB}".lstrip("/") in now
                  and root.command("dpkg-divert", "--listpackage", path).stdout.strip() in parts(edition)}
        self.assertEqual(set(), gone - removed_by_the_step(ran.text) - hidden)
        self.assertEqual([], [path for path in now if path.endswith((".dpkg-dist", ".dpkg-old"))])
        self.assertEqual([], typing(root))
        self.assertIn(f"{COMMON}: /{TYPING[0]}", root.command("dpkg", "-S", f"/{TYPING[0]}").stdout)
        self.assertIn("dconf update", root.ran)
        self.assertIn("glib-compile-schemas /usr/share/glib-2.0/schemas", root.ran)
        self.assertEqual([], after["state"])      # what the preparation and the record left

        again = root.run(start, NIGHT)
        self.assert_handed_over(root, again)
        self.assertNotIn("Running: apt-get", again.text)
        self.assertEqual("", differences(after, system(root)))

    @sweep
    def test_a_day_and_a_person(self) -> None:
        """In the daytime with nobody logged in, and by a person who presses "Cập nhật ngay" with automatic updates
        off: the same computer in the end, after the next start. And as most computers get it: the automatic update
        prepares it while somebody works, and the next start installs."""

        for edition in EDITIONS:
            at_night = self.computer(edition, prepared=True)
            self.assert_handed_over(at_night, at_night.run(start, NIGHT))
            wanted = system(at_night)
            with self.subTest(edition=edition, who="the automatic update"):
                root = self.computer(edition)
                before = system(root)
                self.assert_ended(ran := root.run(day_run, Day(sessions=("lan",))))
                self.assertEqual("", differences({**before, "state": 0}, {**system(root), "state": 0}), ran.end)
                self.assertTrue(root.there(f"{STATE}/boot-update-pending"), ran.end)
                self.assert_handed_over(root, root.run(start, NIGHT))
                self.assertFalse(root.there(f"{STATE}/boot-update-pending"))
                self.assertEqual("", differences(wanted, system(root)))
            for label, work, day in (("nobody", update, Day()), ("a person", manually, AT_HOME)):
                with self.subTest(edition=edition, who=label):
                    root = self.computer(edition)
                    ran = root.run(work, day)
                    self.assert_handed_over(root, ran)
                    self.assertNotIn(KEPT, ran.text)
                    self.assert_handed_over(root, root.run(start, NIGHT))
                    self.assertEqual("", differences(wanted, system(root)))


# A cut at every place ------------------------------------------------------------------------------------------------

# How the handover begins, what the computer is before that, and the start after the cut: at a start after a day that
# prepared it, or by a person, who downloads everything in the same run.
MODES = {"at a start": (start, NIGHT, True, NIGHT), "by a person": (manually, AT_HOME, False, NIGHT_AT_HOME)}
WANTED: dict[str, dict[str, object]] = {}


def cut_and_start(edition: str, mode: str, cut: Cut) -> tuple[list[str], dict[str, str]]:
    """The handover, cut there, and one start without a network: what is wrong then, and the states of the packages
    after the cut. In a process of the pool."""

    work, day, prepared, after = MODES[mode]
    root = world().computer(edition, prepared=prepared, points=True)
    try:
        if prepared:
            ran = root.run(prepare)      # the packages with failure points
            if ran.value["ready"] is not True:
                return [f"not prepared: {ran.end}"], {}
        ran = root.run(work, day, cut=cut)
        if ran.code != -9:
            return [f"was not cut: {ran.end}"], {}
        states = {name: state for name, (state, _version) in root.states().items()}
        found = []
        ended = root.done
        if not ended and not all(list(root.path(ARCHIVES).glob(f"{name}_*.deb")) for name in parts(edition)):
            found.append("apt's files are gone")   # Docker's apt settings would delete them after every dpkg
        ran = root.run(start, after)
        found += [f"after its repair a login would not find {path}" for path in root.missing_at_login]
        found += [f"after its repair autoremove would take {name}" for name in root.autoremove]
        if (ran.code, ran.value) != (0, 0):
            found.append(f"the start ended with {ran.code}, {ran.value}")
        if ended:
            # Everything is in; only the ledger does not say so. That comes with a network, by itself or by a person.
            root.run(*((day_run, Day()) if after.enabled else (manually, AT_HOME)))
            ran = root.run(start, after)
        found += problems_of(root)
        if CONFFILE_QUESTION in ran.text:
            found.append("dpkg asked about a file")
        if lines := differences(WANTED[mode], system(root)):
            found.append(lines)
        if found:
            found.append(ran.end)
        return found, states
    finally:
        root.remove()


@sweep
class CutTests(Case):
    def sweep(self, edition: str, mode: str, cuts: list[Cut]) -> dict[str, dict[str, str]]:
        """Every cut in a process of its own: label -> the states of the packages after it."""

        context = multiprocessing.get_context("fork")
        with ProcessPoolExecutor(harness.pool_workers(), mp_context=context) as pool:
            running = {cut.label: pool.submit(cut_and_start, edition, mode, cut) for cut in cuts}
            results = {label: future.result() for label, future in running.items()}
        self.assertEqual(len(cuts), len(results))
        for label, (found, _states) in results.items():
            with self.subTest(edition=edition, mode=mode, cut=label):
                self.assertEqual([], found[:1], "\n".join(found)[:6000])
        return {label: states for label, (_found, states) in results.items()}

    def cuts(self, edition: str, mode: str) -> list[Cut]:
        """A run without a cut gives the places, and what every computer has to look like in the end."""

        work, day, prepared, _after = MODES[mode]
        root = self.computer(edition, prepared=prepared, points=True)
        if prepared:
            self.assertIs(True, root.run(prepare).value["ready"])
        ran = root.run(work, day, cut=RECORD)
        self.assert_handed_over(root, ran)
        found = [*places(record(root), edition, every=EVERY_CUT), *STEP_CUTS]
        self.assert_handed_over(root, root.run(start, NIGHT))
        WANTED[mode] = system(root)
        return found

    def test_a_cut_at_every_place_ends_in_one_start_without_network(self) -> None:
        """TC-HO-13, on both editions, at a start and in a run of a person with automatic updates off."""

        for edition in EDITIONS:
            for mode in MODES:
                cuts = self.cuts(edition, mode)
                states = self.sweep(edition, mode, cuts)
                # The places are what their names say: each package was half-installed, unpacked and half-configured.
                for name in parts(edition):
                    seen = {after.get(name, "") for after in states.values()}
                    self.assertIn("iHR", seen, name)
                    self.assertIn("iU", seen, name)
                    if name not in (ARTWORK, PLUGIN, TRIM):      # they have no scripts
                        self.assertIn("iF", seen, name)
                self.assertIn(("ii", "ii", "ii", "iU"), {tuple(after.get(name) for name in (
                    COMMON, BRANDING, settings(edition), meta(edition))) for after in states.values()})

    def test_a_cut_and_a_bad_morning(self) -> None:
        """TC-HO-32: the power went in the unpack of the package after caramos-settings-common, and the next start
        cannot end the handover. Whatever is wrong, a login types Vietnamese; and once that is over, the computer is
        as without the cut."""

        cut, after_common = self.cut_after_common()

        def files_gone(root: HandoverRoot) -> None:
            for deb in root.path(ARCHIVES).glob("*.deb"):
                deb.unlink()

        def nothing(_root: HandoverRoot) -> None:
            pass

        # what is wrong -> (what happened before, the start, its day, the states of caramos-settings-common and of the
        # half-installed package after it, what ends the handover when that is over). Every start is a try, except on a
        # battery that is nearly empty; after the third the next check goes on, not a start.
        left = ["iU", "iHR"]
        mornings = {
            "battery at 5%": (nothing, start, Day(network=False, battery=5), left, start),
            "no room": (nothing, start, Day(network=False, free=0, full="8"), left, day_run),
            "three starts used up": (nothing, lambda: start(tries=3), NIGHT, ["ii", "ii"], day_run),
            "apt's files deleted": (files_gone, start, NIGHT, ["ii", "iHR"], day_run),
        }
        for label, (before, work, day, wanted_states, after) in mornings.items():
            with self.subTest(morning=label):
                root = self.cut_computer(cut)
                states = root.states()
                self.assertEqual(("iHR", "iU"), (states[after_common][0], states[COMMON][0]))
                self.assertNotEqual([], typing(root), "the cut took no file of the input method away")
                before(root)
                for again in (work, start):     # and a second such start
                    ran = root.run(again, day)
                    self.assert_ended(ran)
                    self.assertEqual([], root.missing_at_login, ran.end)
                    self.assertEqual([], root.autoremove, ran.end)
                    self.assertEqual([], typing(root), ran.end)
                    self.assertFalse(root.done, ran.end)
                    states = root.states()
                    self.assertEqual(wanted_states, [states[name][0] for name in (COMMON, after_common)], ran.end)

                ran = root.run(after, NIGHT if after is start else Day())
                self.assert_handed_over(root, ran)
                self.assertEqual("", differences(WANTED["at a start"], system(root)), ran.end)

    def cut_after_common(self) -> tuple[Cut, str]:
        """A cut in the unpack of the package after caramos-settings-common (which one that is, apt decides), and that
        package. The computer without a cut is in WANTED."""

        cuts = self.cuts("cinnamon", "at a start")
        label = "after the files of "
        order = [cut.label.removeprefix(label) for cut in cuts if cut.label.startswith(label)]
        after_common = order[order.index(COMMON) + 1]
        return next(cut for cut in cuts if cut.label.startswith(f"in the unpack of {after_common}")), after_common

    def cut_computer(self, cut: Cut) -> HandoverRoot:
        root = self.computer(prepared=True, points=True)
        self.assertIs(True, root.run(prepare).value["ready"])
        self.assertEqual(-9, root.run(start, NIGHT, cut=cut).code)
        return root

    def test_a_start_that_needs_no_network(self) -> None:
        """TC-HO-32: with the battery at 30%, after a failed try, with automatic updates off, and with another step
        waiting that needs a network, the next start ends the handover by itself."""

        def another_step(root: HandoverRoot) -> None:
            root.migrations = self.world.two_steps

        def nothing(_root: HandoverRoot) -> None:
            pass

        cut, _after_common = self.cut_after_common()
        for label, (before, work, day) in {
                "battery at 30%": (nothing, start, Day(network=False, battery=30)),
                "a failure before": (nothing, lambda: start(failed=True), NIGHT),
                "updates off": (nothing, start, NIGHT_AT_HOME),
                "another step": (another_step, start, NIGHT)}.items():
            with self.subTest(morning=label):
                root = self.cut_computer(cut)
                before(root)
                ran = root.run(work, day)
                self.assert_handed_over(root, ran)
                self.assertEqual([], root.missing_at_login, ran.end)
                wanted, after = WANTED["at a start"], system(root)
                if label == "another step":
                    self.assertEqual(wanted["ledger"], after["ledger"])
                    self.assertIn("no network", ran.text)
                    ran = root.run(start, Day())
                    self.assert_ended(ran)
                    wanted, after = {**wanted, "ledger": [*wanted["ledger"], handover_root.OTHER_STEP]}, system(root)
                self.assertEqual("", differences(wanted, after), ran.end)

    def test_a_second_cut(self) -> None:
        """The power goes again while the next start repairs what the first cut left. The start after that leaves the
        repair out, as the one before never ended, and the step finishes the handover."""

        cut, _after_common = self.cut_after_common()
        root = self.cut_computer(cut)
        self.assert_handed_over(root, root.run(start, NIGHT, cut=RECORD))
        seen = set()
        for call, (_words, renames) in enumerate(record(root).calls, 1):
            for at in sorted({1, len(renames) // 2, len(renames)} - {0}):
                with self.subTest(call=call, rename=at):
                    root = self.cut_computer(cut)
                    self.assertEqual(-9, root.run(start, NIGHT, cut=Cut.dpkg("", call, at)).code)
                    in_the_repair = root.there(f"{STATE}/boot-repair-begun")
                    seen.add(in_the_repair)
                    ran = root.run(start, NIGHT)
                    self.assert_handed_over(root, ran)
                    self.assertEqual([], root.missing_at_login, ran.end)
                    self.assertEqual([], root.autoremove, ran.end)
                    self.assertEqual(in_the_repair, "the repair of an earlier start never ended" in ran.text, ran.end)
                    # The note of that repair goes with the handover's record.
                    self.assertEqual("", differences(WANTED["at a start"], system(root)), ran.end)
        self.assertIn(True, seen)

    def test_a_second_cut_before_dpkg_notes_a_file(self) -> None:
        """The power goes right after dpkg has laid the package's version of a configuration file next to the old one, and
        before it has noted that. The package's file takes the old one's place all the same (lib/adopt.sh). The sweep
        above meets this instant only when the number of renames happens to lead there."""

        cut, _after_common = self.cut_after_common()
        root = self.cut_computer(cut)
        self.assert_handed_over(root, root.run(start, NIGHT, cut=RECORD))
        renames = record(root).calls[0][1]
        at, beside = next((number + 1, to) for number, (_from, to) in enumerate(renames, 1) if to.endswith(DIST))
        root = self.cut_computer(cut)
        self.assertEqual(-9, root.run(start, NIGHT, cut=Cut.dpkg("", 1, at)).code)
        self.assertTrue(root.there(beside))
        ran = root.run(start, NIGHT)
        self.assert_handed_over(root, ran)
        self.assertEqual([], root.missing_at_login, ran.end)
        self.assertFalse(root.there(beside), ran.end)
        self.assertEqual("", differences(WANTED["at a start"], system(root)), ran.end)

    def test_a_file_that_the_repair_needs(self) -> None:
        """The power goes in the unpack of caramos-settings-common, and the file of a package is damaged on the disk
        (apt looks at its size alone) or gone. The start ends with everything the login needs, and without a marker;
        the next check fetches the file again. The same with the panel's plugin of Xfce, which the install does not
        name: caramos-settings-xfce breaks the old one."""

        for edition, unpacked, name in (("cinnamon", COMMON, COMMON), ("cinnamon", COMMON, BRANDING),
                                        ("xfce", PLUGIN, PLUGIN)):
            cuts = self.cuts(edition, "at a start")
            cut = next(cut for cut in cuts if cut.label.startswith(f"in the unpack of {unpacked}"))
            for damaged in (True, False):
                with self.subTest(file=name, damaged=damaged):
                    root = self.computer(edition, prepared=True, points=True)
                    self.assertIs(True, root.run(prepare).value["ready"])
                    self.assertEqual(-9, root.run(start, NIGHT, cut=cut).code)
                    deb = next(root.path(ARCHIVES).glob(f"{name}_*.deb"))
                    if damaged:
                        content = deb.read_bytes()
                        deb.write_bytes(content[:len(content) // 2].ljust(len(content), b"\0"))
                    else:
                        deb.unlink()
                    ran = root.run(start, NIGHT)
                    self.assertEqual(0, ran.code, ran.end)
                    if not damaged:
                        self.assertIn(f"Waiting: {STEP}: not-downloaded", ran.text, ran.end)
                    self.assertEqual([], typing(root), ran.end)
                    self.assertFalse(root.done, ran.end)
                    ran = root.run(day_run, Day())
                    self.assert_handed_over(root, ran)
                    self.assertEqual("", differences(WANTED["at a start"], system(root)), ran.end)

    def test_a_plugin_that_apt_took_away(self) -> None:
        """The power goes in the unpack of the panel's plugin of Xfce, its file is damaged, and somebody installs an
        app before the next check: apt takes the half-installed plugin away. Nothing needs it, but it was there: the
        handover does not end without it. A start has no file of it, so it waits, and the next check brings it."""

        cut = next(cut for cut in self.cuts("xfce", "at a start") if cut.label.startswith(f"in the unpack of {PLUGIN}"))
        root = self.computer("xfce", prepared=True, points=True)
        self.assertIs(True, root.run(prepare).value["ready"])
        self.assertEqual(-9, root.run(start, NIGHT, cut=cut).code)
        deb = next(root.path(ARCHIVES).glob(f"{PLUGIN}_*.deb"))
        content = deb.read_bytes()
        deb.write_bytes(content[:len(content) // 2].ljust(len(content), b"\0"))
        self.assert_ended(root.run(start, NIGHT))
        before = root.states().get(PLUGIN)
        done = root.apt_get("install", "--reinstall", "gnome-calendar", check=False)
        self.assertIsNone(root.states().get(PLUGIN), f"{before}: apt did not take it away: {done.stdout}{done.stderr}")
        deb.unlink(missing_ok=True)
        ran = root.run(start, NIGHT)
        self.assert_ended(ran)
        self.assertIn(f"Waiting: {STEP}: not-downloaded", ran.text, ran.end)
        self.assertFalse(root.done, ran.end)
        self.assertEqual([], typing(root), ran.end)
        self.assert_handed_over(root, root.run(day_run, Day()))

    def test_a_package_that_the_install_does_not_name(self) -> None:
        """Somebody removed the Start menu's plugin of Xfce. caramos-settings-xfce needs it, so the handover brings it
        back, and mint-meta-xfce with it (design 4.5). The drive is full at its unpack, and dpkg goes on with the
        others: apt refuses every install from then on, also by the names of the set. The next start ends the
        handover; without the plugin's file it waits, and the next check ends it."""

        for there in (True, False):
            with self.subTest(file=there):
                root = self.computer("xfce")
                root.apt_get("remove", MENU)
                self.assertIs(True, root.run(prepare).value["ready"])
                self.assertEqual(-9, root.run(start, NIGHT, cut=Cut.step("", "handover_step", "_install")).code)
                debs = {path.name.partition("_")[0]: path for path in root.path(ARCHIVES).glob("*.deb")}
                menu = debs.pop(MENU)
                root.command("dpkg", "--unpack", "--auto-deconfigure", *map(str, debs.values()))
                refused = root.apt_get("install", "gnome-calendar", check=False)
                self.assertIn("Unmet dependencies", refused.stderr)
                if not there:
                    menu.unlink()
                    ran = root.run(start, NIGHT)
                    self.assert_ended(ran)
                    self.assertIn(f"Waiting: {STEP}: not-downloaded", ran.text, ran.end)
                    self.assertEqual([], typing(root), ran.end)
                    self.assertFalse(root.done, ran.end)
                ran = root.run(start, NIGHT) if there else root.run(day_run, Day())
                self.assert_handed_over(root, ran)
                self.assertEqual("ii", root.states()[MENU][0])


# Cinnamon's own package, installed again ------------------------------------------------------------------------------

APPLET = "usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js"
# An old default of CaramOS 1.x that would beat the one of the packages: it goes with the leftovers of Cinnamon.
OLD_DEFAULT = "etc/dconf/db/local.d/01-caramos-task17-panel"


@sweep
class ReinstallTests(Case):
    """Somebody edited an applet of Cinnamon that CaramOS patches: the handover installs cinnamon-common again, after
    its own packages, which have triggers on that file."""

    def edited(self) -> HandoverRoot:
        root = self.computer(points=True)
        root.path(APPLET).write_text(root.read(APPLET) + "// my own line\n", encoding="utf-8")
        ran = root.run(prepare)
        self.assertEqual([True, ""], [ran.value["ready"], ran.value["error"]], ran.end)
        self.assertTrue(list(root.path(ARCHIVES).glob(f"{CINNAMON}_*.deb")))
        return root

    def whole(self) -> tuple[dict[str, object], dict[str, tuple[Cut, str, str]]]:
        """The computer without a cut; and the cuts in the reinstall, each with the states in which it leaves
        cinnamon-common and caramos-settings-cinnamon."""

        root = self.edited()
        self.assert_handed_over(root, root.run(start, NIGHT, cut=RECORD))
        self.assertNotIn("// my own line", root.read(APPLET))
        self.assertFalse(root.there(OLD_DEFAULT))
        done = record(root)
        call = next(number for number, (words, _renames) in enumerate(done.calls, 1) if f"/{CINNAMON}_" in words)
        files = [number for number, (_from, to) in enumerate(done.calls[call - 1][1], 1)
                 if not to.startswith("/var/lib/dpkg/")]
        self.assertEqual((settings("cinnamon"), "postinst"), done.points[-1])      # its trigger comes last
        cuts = {"the first file": (Cut.dpkg("", call, files[0]), "iHR", "it"),
                "the middle": (Cut.dpkg("", call, files[len(files) // 2]), "iHR", "it"),
                "the last file": (Cut.dpkg("", call, files[-1]), "iHR", "it"),
                "before the configuration": (Cut.dpkg("", call + 1, 1), "iU", "it"),
                "the trigger's script": (Cut.script("", len(done.points)), "ii", "iF")}
        return system(root), cuts

    def test_cinnamon_itself_is_cut(self) -> None:
        """The power goes while cinnamon-common is installed again. The next start finishes it from apt's files; a
        half-installed one without its file is a wait without a marker, which the next check with a network ends."""

        wanted, cuts = self.whole()
        for label, (cut, cinnamon, ours) in cuts.items():
            for file_there in (True, False) if cinnamon == "iHR" else (True,):
                with self.subTest(cut=label, file_there=file_there):
                    root = self.edited()
                    self.assertEqual(-9, root.run(start, NIGHT, cut=cut).code)
                    states = root.states()
                    self.assertEqual((cinnamon, ours), (states[CINNAMON][0], states[settings("cinnamon")][0]))
                    if not file_there:
                        self.forget_the_file(root)
                        ran = root.run(start, NIGHT)
                        self.assertEqual(0, ran.code, ran.end)
                        self.assertIn(f"Waiting: {STEP}: not-downloaded", ran.text)
                        self.assertFalse(root.done, ran.end)
                        self.assertEqual([], typing(root), ran.end)
                    ran = root.run(start, NIGHT) if file_there else root.run(day_run, Day())
                    self.assert_handed_over(root, ran)
                    self.assertEqual("", differences(wanted, system(root)), ran.end)

    def forget_the_file(self, root: HandoverRoot) -> None:
        next(root.path(ARCHIVES).glob(f"{CINNAMON}_*.deb")).unlink()

    def half_installed(self, mint: Repo) -> HandoverRoot:
        """cinnamon-common is half-installed, apt has no file of it, and Linux Mint offers something else since."""

        root = self.edited()
        self.assertEqual(-9, root.run(start, NIGHT, cut=self.whole()[1]["the middle"][0]).code)
        self.assertEqual("iHR", root.states()[CINNAMON][0])
        self.forget_the_file(root)
        root.sources(self.world.points, mint)
        root.apt_get("update")
        return root

    def test_a_newer_cinnamon_since(self) -> None:
        """Linux Mint offers a newer version of the half-installed cinnamon-common only: that one goes in."""

        root = self.half_installed(self.world.mint_newer)
        ran = root.run(update, Day())
        self.assert_handed_over(root, ran)
        self.assertEqual(("ii", CINNAMON_NEWER), root.states()[CINNAMON])
        self.assertFalse(root.there(OLD_DEFAULT), ran.end)
        self.assertNotIn("// my own line", root.read(APPLET))

    def test_no_cinnamon_since(self) -> None:
        """Nothing that apt knows can finish cinnamon-common: a wait without a marker, a login that types Vietnamese,
        and caramos-ota's own next version still goes in, with the fix. apt refuses everybody's installs until
        the package is offered again."""

        root = self.half_installed(self.world.mint_without)
        for work, day in ((update, Day()), (start, NIGHT)):
            ran = root.run(work, day)
            self.assertEqual(0, ran.code, ran.end)
            self.assertIn(f"Waiting: {STEP}: not-downloaded", ran.text)
            self.assertFalse(root.done)
            self.assertEqual([], typing(root), ran.end)
        refused = root.apt_get("install", "gnome-calendar", "bulky", check=False)
        self.assertNotEqual(0, refused.returncode)
        self.assertIn(f"The package {CINNAMON} needs to be reinstalled, but I can't find an archive for it.",
                      refused.stderr)

        root.sources(self.world.next_ota, self.world.mint_without)
        root.apt_get("update")
        _codes, text = Engine(root, root.bin / "check.log").check()
        self.assertEqual(("ii", version(2, 2)), root.states()[OTA], text)

        root.sources(self.world.next_ota, self.world.mint["cinnamon"])
        root.apt_get("update")
        ran = root.run(update, Day())
        self.assertTrue(root.done, ran.end)
        self.assertTrue(root.whole(), ran.end)
        self.assertEqual("ii", root.states()[CINNAMON][0])

    def test_no_room_for_cinnamon(self) -> None:
        """The drive fills up in the reinstall: dpkg takes cinnamon-common back, and caramos-settings-cinnamon waits for
        its trigger. In the end every package is configured and the old defaults of 1.x are gone; only the applets of
        Cinnamon are as before, and the patches that they do not fit wait for its next update."""

        wanted, _cuts = self.whole()
        root = self.edited()
        ran = root.run(start, Day(network=False, full="2048", full_for=f"/{CINNAMON}_"))
        self.assertIn("File too large", ran.text)
        self.assertIn("The reinstall left packages unfinished", ran.text)
        self.assert_handed_over(root, ran)
        self.assertFalse(root.there(OLD_DEFAULT), ran.end)
        mint = re.compile(r"files: (usr/share/cinnamon/|var/lib/caramos/patches/caramos-settings-cinnamon: )")
        self.assertEqual("", "\n".join(line for line in differences(wanted, system(root)).splitlines()
                                       if not mint.match(line)))


# /boot ---------------------------------------------------------------------------------------------------------------


@sweep
class BootTests(Case):
    """caramos-branding has files in /boot, the theme of the boot menu, where 1.x wrote them."""

    def test_a_read_only_boot(self) -> None:
        """H18: it waits, and nothing has changed, at a start and in the daytime."""

        for work, day, prepared in ((start, NIGHT, True), (update, Day(), False)):
            root = self.computer(prepared=prepared)
            unlock = self.lock_boot(root)
            before = system(root)
            self.assert_waits(root, root.run(work, day), "disk", before)
            unlock()
            self.assert_handed_over(root, root.run(work, day))

    def test_a_boot_that_becomes_read_only(self) -> None:
        """After the last look at it: caramos-branding stays away, and the metapackage is unpacked without it. The next
        starts say why, its file gone is one more reason, and a login types Vietnamese. These were the three tries of a
        start: the next check with a /boot that can be written ends it."""

        plain = self.computer(prepared=True)
        self.assert_handed_over(plain, plain.run(start, NIGHT))
        root = self.computer(prepared=True)
        unlock = self.lock_boot(root)
        ran = root.run(start, Day(network=False, boot_looks_writable=True))
        states = root.states()
        self.assertEqual((None, "iU"), (states.get(BRANDING), states[meta("cinnamon")][0]), ran.end)
        self.assertFalse(root.done)
        ran = root.run(start, NIGHT)
        self.assertIn(f"Waiting: {STEP}: disk", ran.text, ran.end)
        self.assertFalse(root.done)
        self.assertEqual([], typing(root))
        unlock()
        deb = next(root.path(ARCHIVES).glob(f"{BRANDING}_*.deb"))
        deb.unlink()
        ran = root.run(start, NIGHT)
        self.assertIn(f"Waiting: {STEP}: not-downloaded", ran.text, ran.end)
        ran = root.run(day_run, Day())
        self.assert_handed_over(root, ran)
        self.assertEqual("", differences(system(plain), system(root)), ran.end)

    def lock_boot(self, root: HandoverRoot) -> Callable[[], None]:
        if os.geteuid() == 0:
            self.skipTest("root writes to every folder")
        boot = root.path("boot")
        boot.chmod(0o555)
        return lambda: boot.chmod(0o755)

    def test_a_boot_on_fat(self) -> None:
        """An EFI partition that somebody mounts at /boot. dpkg can replace no file there, so the handover does not
        begin, says why, is no failed update, and apt works as before."""

        for work, how, prepared in ((start, {"network": False}, True), (update, {}, False)):
            root = self.computer(prepared=prepared)
            before = system(root)
            ran = root.run(work, Day(no_links=True, **how))
            self.assertIn(f"Waiting: {STEP}: boot-fat", ran.text, ran.end)
            self.assertEqual([], root.failures(), ran.end)
            self.assertEqual("", differences({**before, "state": 0}, {**system(root), "state": 0}), ran.end)
            root.apt_get("check")

    def test_dpkg_on_fat(self) -> None:
        """Why: what dpkg does there with the package that the handover brings."""

        root = self.computer(prepared=True)
        debs = [str(next(root.path(ARCHIVES).glob(f"{name}_*.deb"))) for name in parts("cinnamon")]
        files = " ".join(str(path) for path in root.path("boot").rglob("*") if path.is_file())
        result = root.command("dpkg", "--unpack", *debs, check=False, QA_NO_LINKS=files)
        self.assertIn("unable to make backup link", result.stderr)
        self.assertNotIn(BRANDING, [name for name, (state, _version) in root.states().items() if state == "iU"])


# What a person did to the computer -----------------------------------------------------------------------------------


@sweep
class PersonTests(Case):
    def test_an_edited_file(self) -> None:
        """TC-HO-16: a file of CaramOS under /etc that somebody edited stays, the package's version next to it."""

        edited = ("etc/profile.d/caramos-fcitx5.sh", "etc/dconf/profile/user",
                  "etc/xdg/xdg-cinnamon/autostart/print-applet.desktop")
        plain, _ran = self.handed_over("cinnamon", lambda _root: None)

        def edit(root: HandoverRoot) -> None:
            for path in edited:
                root.path(path).write_text(root.read(path) + "# my own line\n", encoding="utf-8")

        root, ran = self.handed_over("cinnamon", edit)
        for path in edited:
            with self.subTest(path=path):
                self.assertTrue(root.read(path).endswith("# my own line\n"))
                self.assertEqual(plain.read(path), root.read(f"{path}.dpkg-dist"))
                self.assertIn(f"{KEPT} /{path}", ran.text)
        self.assertEqual(len(edited), ran.text.count(KEPT), ran.end)

    def test_a_hold(self) -> None:
        """H1. A package that the set needs is gone and locked, or locked at a version that is too old: the handover
        waits and names it. fcitx5 locked at an older version is in nobody's way, and stays there."""

        for name, gone in ((MENU, True), (PLUGIN, False)):
            with self.subTest(held=name):
                root = self.computer("xfce")
                if gone:
                    root.apt_get("remove", name)
                root.command("apt-mark", "hold", name)
                before = system(root)
                ran = root.run(update, Day())
                self.assert_waits(root, ran, "held", before)
                self.assertIn(f"held, {name}", ran.text)

        for edition in EDITIONS:
            with self.subTest(edition=edition):
                root, _ran = self.handed_over(edition, lambda root: root.command("apt-mark", "hold", "fcitx5"))
                self.assertEqual(("hi", handover_root.seeds()[f"{FROM}-{edition}"].packages["fcitx5"]),
                                 root.states()["fcitx5"])

    def test_a_plugin_that_is_not_released(self) -> None:
        """The PPA does not have the panel's plugin that caramos-settings-xfce needs. apt would remove the older one:
        the handover refuses that, and nothing has changed. When it is there the handover brings it along."""

        root = self.computer("xfce")
        root.sources(self.world.without_plugin, self.world.mint["xfce"])
        root.apt_get("update")
        before = system(root)
        ran = root.run(update, Day())
        self.assertIn(f"it would remove {PLUGIN}", ran.text)
        self.assertFalse(root.done)
        self.assertEqual("", differences({**before, "state": 0}, {**system(root), "state": 0}), ran.end)

        root.sources(self.world.ppa, self.world.mint["xfce"])
        root.apt_get("update")
        self.assert_handed_over(root, root.run(update, Day()))

    def test_removed_apps(self) -> None:
        """H4, TC-HO-15. Removing bulky takes mint-meta-cinnamon along: then the computer goes without the
        metapackage, which would bring it back. The calendar belongs to no metapackage: it stays away, and the set is
        whole."""

        root, ran = self.handed_over("cinnamon", lambda root: root.apt_get("remove", "bulky"), without_meta=True)
        states = root.states()
        for name in ("bulky", "mint-meta-cinnamon", meta("cinnamon")):
            self.assertNotIn(name, states)
        self.assertIn("bulky", ran.text)
        again = root.run(start, NIGHT)
        self.assert_handed_over(root, again, without_meta=True)

        for edition in EDITIONS:
            with self.subTest(edition=edition):
                root, _ran = self.handed_over(edition, lambda root: root.apt_get("remove", "gnome-calendar"))
                self.assertNotIn("gnome-calendar", root.states())

    def test_a_module_that_the_oldest_isos_never_had(self) -> None:
        """The ISOs before 10/10/2026 had no fcitx5-frontend-gtk2 (TC-HO-21). Such a computer gets the metapackage all
        the same, and the module does not come. Where it is, it stays, also through `apt autoremove`."""

        module = "fcitx5-frontend-gtk2"
        for edition in EDITIONS:
            with self.subTest(edition=edition):
                root, ran = self.handed_over(edition, lambda root: root.apt_get("remove", module))
                self.assertNotIn(module, root.states())
                self.assertNotIn("would bring back", ran.text)

                root, _ran = self.handed_over(edition, lambda _root: None)
                root.command("apt-mark", "auto", module)
                root.apt_get("autoremove")
                self.assertIn(module, root.states())
                self.assertIn(meta(edition), root.states())

    def test_a_file_that_somebody_diverted(self) -> None:
        """A path of CaramOS 1.x to which somebody diverted another file stays, and the log names both, on a computer
        whose commands answer in Vietnamese."""

        old = "/etc/dconf/db/local.d/01-caramos-task17-panel"
        root, ran = self.handed_over("cinnamon", lambda root: root.command(
            "dpkg-divert", "--local", "--no-rename", "--divert", old, "--add", "/usr/share/doc/caramos-test"))
        self.assertTrue(root.there(old))
        self.assertIn(f"left as it is: local diversion of /usr/share/doc/caramos-test to {old}", ran.text)

    def test_no_room_for_the_marks(self) -> None:
        """apt-mark finds the drive full and says so in Vietnamese: the handover waits for room, and the next start
        ends it."""

        root = self.computer(prepared=True)
        ran = root.run(start, Day(network=False, no_space=True))
        self.assertIn(f"Waiting: {STEP}: disk", ran.text)
        self.assertFalse(root.done)
        self.assert_handed_over(root, root.run(start, NIGHT))


# Other computers -----------------------------------------------------------------------------------------------------

PLUGINS = "/usr/share/xfce4/panel/plugins"
MONITOR = "/usr/share/gvfs/remote-volume-monitors/goa.monitor"


@sweep
class OtherComputerTests(Case):
    def test_three_states_of_the_panel(self) -> None:
        """An Xfce computer without a diversion, with those of 1.6.0's migrations, and as the 1.6.0 ISO has it (without
        the dock's): the same files and the same diversions in the end."""

        in_panel = importlib.import_module(
            "caramos_ota_update.migrations.20261214100000_xfce_plugins_in_panel.migration").in_panel

        def plugins(root: HandoverRoot, *names: str) -> None:
            for name in names:
                path = f"{PLUGINS}/{name}.desktop"
                text = root.read(path)
                root.divert(path)
                root.path(path).write_text(in_panel(text, Path(path + DISTRIB)), encoding="utf-8")

        def nothing(root: HandoverRoot) -> None:
            root.command("dpkg-divert", "--local", "--rename", "--remove", MONITOR)
            self.assertEqual([], root.diversions())

        states = {"no diversion": nothing,
                  "the migrations": lambda root: plugins(root, "whiskermenu", "docklike", "systray"),
                  "the 1.6.0 ISO": lambda root: plugins(root, "whiskermenu", "systray")}
        found = {label: system(self.handed_over("xfce", change)[0]) for label, change in states.items()}
        for label in list(states)[1:]:
            with self.subTest(label):
                self.assertEqual("", differences(found["no diversion"], found[label]))
        diverted = [line for line in found["no diversion"]["diversions"] if PLUGINS in line or MONITOR in line]
        self.assertEqual(4, len(diverted), diverted)

    def test_two_desktops(self) -> None:
        """TC-HO-26: Cinnamon with Xfce added gets the packages of Cinnamon, and Xfce's old files stay. A computer with
        mint-info-xfce alone is one with Xfce, whatever EDITION says."""

        old = "etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"

        def add_xfce(root: HandoverRoot) -> None:
            debs = [*self.world.standins("xfce", ("xfce4-panel", MENU)),
                    *(self.world.packages.empty(name, "4.18") for name in ("xfce4-session", "mint-info-xfce"))]
            root.command("dpkg", "--install", *map(str, debs))
            shutil.copytree(handover_root.iso("xfce") / "etc/xdg/caramos-xfce", root.path("etc/xdg/caramos-xfce"),
                            symlinks=True, dirs_exist_ok=True)

        root, _ran = self.handed_over("cinnamon", add_xfce)
        self.assertNotIn(settings("xfce"), root.states())
        self.assertNotIn(meta("xfce"), root.states())
        self.assertTrue(root.path(old).is_file())

        def says_cinnamon(root: HandoverRoot) -> None:
            info = root.path("etc/linuxmint/info")
            info.write_text(info.read_text(encoding="utf-8").replace('EDITION="Xfce"', 'EDITION="Cinnamon"'),
                            encoding="utf-8")

        root, _ran = self.handed_over("xfce", says_cinnamon)
        self.assertNotIn(settings("cinnamon"), root.states())
        self.assertFalse(root.there(old))

    def test_a_computer_of_another_edition(self) -> None:
        """TC-HO-26: MATE. Nothing is installed or diverted, and the log says why."""

        root = self.computer()
        info = root.path("etc/linuxmint/info")
        info.write_text(info.read_text(encoding="utf-8").replace("Cinnamon", "MATE"), encoding="utf-8")
        before = system(root)
        ran = root.run(update, Day())
        self.assertIn('EDITION="MATE"', ran.text)
        self.assertNotIn(ran.value, (0, None))
        after = system(root)
        self.assertEqual("", differences({**before, "ledger": 0, "state": 0}, {**after, "ledger": 0, "state": 0}))

    def test_a_folder_that_was_there(self) -> None:
        """TC-HO-29: the folders of the Cinnamon sessions' login entries, made by a migration of 1.6.0."""

        folders = [f"etc/xdg/xdg-{session}/autostart" for session in ("cinnamon", "cinnamon2d")]
        entries = ("blueman.desktop", "cinnamon-killer-daemon.desktop")
        lighter = importlib.import_module(
            "caramos_ota_update.migrations.20261215210000_lighten_cinnamon_session.migration")
        killer = fakepkg.PACKAGE_DIR / "payload" / settings("cinnamon") / folders[0] / entries[1]   # unchanged since

        def of_1_6(root: HandoverRoot) -> None:
            for folder in folders:
                root.path(folder).mkdir(parents=True, exist_ok=True)
                blueman = lighter.blueman_override(root.read("etc/xdg/autostart/blueman.desktop"))
                root.path(folder, entries[0]).write_text(blueman, encoding="utf-8")
                shutil.copy(killer, root.path(folder, entries[1]))

        root, ran = self.handed_over("cinnamon", of_1_6)
        self.assertNotIn(KEPT, ran.text)
        for folder in folders:
            with self.subTest(folder=folder):
                path = root.path(folder)
                self.assertTrue(path.is_dir() and not path.is_symlink())
                names = sorted(file.name for file in path.iterdir())
                self.assertLessEqual({*entries, "print-applet.desktop"}, set(names))
                for name in names:
                    self.assertEqual(f"{settings('cinnamon')}: /{folder}/{name}\n",
                                     root.command("dpkg", "-S", f"/{folder}/{name}").stdout)
        self.assertEqual(*(sorted((file.name, file.read_bytes()) for file in root.path(folder).iterdir())
                           for folder in folders))

    def test_the_lotus_source(self) -> None:
        """TC-HO-28: one source of Lotus, and it and its key are the package's."""

        for edition in EDITIONS:
            with self.subTest(edition=edition):
                root, _ran = self.handed_over(edition, lambda _root: None)
                folder = root.path("etc/apt/sources.list.d")
                sources = [path.name for path in folder.iterdir() if "lotus" in path.read_text(encoding="utf-8")]
                self.assertEqual(["fcitx5-lotus.list"], sources)
                text = root.read("etc/apt/sources.list.d/fcitx5-lotus.list")
                key = re.search(r"signed-by=(/[^\s\]]+)", text)[1]
                for path in ("/etc/apt/sources.list.d/fcitx5-lotus.list", key):
                    self.assertTrue(root.path(path).stat().st_size)
                    self.assertEqual(f"{COMMON}: {path}\n", root.command("dpkg", "-S", path).stdout)


# The workflow --------------------------------------------------------------------------------------------------------


class WorkflowTests(unittest.TestCase):
    """The last step of handover.yml, with a python3 that only prints what unittest would."""

    def test_the_step_fails_when_a_case_is_skipped(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        step = text.split("        run: |\n")[-1]
        self.assertIn("python3 -B -m unittest -v test_handover_apt 2>&1", step)
        self.assertIn("          CARAMOS_SWEEPS: all\n", text)
        self.assertIn("        shell: bash\n", text)  # which GitHub runs with pipefail
        line = "test_a_case (test_handover_apt.CutTests.test_a_case) ... "
        for lines, status, ends in ((("ok", "OK"), 0, 0),
                                    (("skipped 'CARAMOS_SWEEPS=all'", "OK (skipped=1)"), 0, 1),
                                    (("FAIL", "FAILED (failures=1)"), 1, 1),
                                    (("",), 0, 1)):
            with self.subTest(lines), tempfile.TemporaryDirectory() as folder:
                Path(folder, "output").write_text(line + "\n".join(lines) + "\n", encoding="utf-8")
                python = Path(folder, "python3")
                python.write_text(f"#!/bin/sh\ncat {folder}/output >&2\nexit {status}\n", encoding="utf-8")
                python.chmod(0o755)
                environment = {"PATH": f"{folder}:{os.environ['PATH']}", "RUNNER_TEMP": folder}
                command = ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", textwrap.dedent(step)]
                result = subprocess.run(command, env=environment, cwd=folder, capture_output=True, text=True,
                                        check=False)
                self.assertEqual(ends, result.returncode, result.stdout + result.stderr)

    def read_by_the_cases(self) -> set[str]:
        """Every file of the repository that decides what the cases say: the modules of the tests and of caramos-ota
        that they load, and everything of which the packages are made."""

        ota = "packages/caramos-ota"
        python = OTA_SOURCE / "usr/lib/python3/dist-packages"
        helper = OTA_SOURCE / "usr/lib/caramos-ota/caramos-package-helper"      # the postinst scripts run it
        step = [python / f"{name}.py" for name in (
            "caramos_ota_update/handover_step", "caramos_ota_update/cli", "caramos_ota/cli", "caramos_ota/auto_update",
            "caramos_ota/unfinished", "caramos_ota/handover_download")]
        found = workflow_paths.imported([Path(__file__), OTA_SOURCE / "tests/fake_landing.py", helper, *step],
                                        [Path(__file__).parent, TOP / "tools/build/adoption", python])
        # What debian/install of caramos-ota names is in the package that the test's computer unpacks.
        installed = {line.split()[0] for line in (OTA_SOURCE / "debian/install").read_text(
            encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")}
        found |= {name for name in workflow_paths.tracked(ota) if name.startswith(f"{ota}/debian/") or any(
            name == f"{ota}/{path}" or name.startswith(f"{ota}/{path.rstrip('/')}/") for path in installed)}
        found |= {name for name in workflow_paths.tracked("packages/caramos-desktop")
                  if not name.startswith("packages/caramos-desktop/tests/test_")}
        found |= {".github/workflows/handover.yml", "tools/build/adoption/iso-seeds.tar.xz",
                  f"packages/{PLUGIN}/debian/changelog", f"packages/{TRIM}/data/91caramos-trim",
                  # `make test-debs`: the stamp of the packages, and the list of the PPA that it writes.
                  "tools/build/stamp_test_build.py", f"{ota}/tools/ppa-packages.py"}
        return {name for name in found if not workflow_paths.NOT_READ.fullmatch(name)}

    def test_the_workflow_runs_for_everything_that_the_cases_read(self) -> None:
        """For a pull request and after its merge. The list is computed: a new import names itself."""

        try:
            found = self.read_by_the_cases()
        except (OSError, subprocess.CalledProcessError) as error:
            if os.environ.get("CI"):
                raise
            self.skipTest(f"not a git checkout: {error}")
        ota = "packages/caramos-ota/usr/lib/python3/dist-packages"
        for name in (f"{ota}/caramos_ota_update/desktop.py", f"{ota}/caramos_ota/manifest.py",
                     f"{ota}/caramos_ota/apt.py", f"{ota}/caramos_ota_update/leftovers.py",
                     f"{ota}/caramos_ota_update/seed.py", f"{ota}/caramos_ota/ppa_packages.json",
                     "packages/caramos-ota/usr/lib/caramos-ota/caramos-package-helper",
                     "packages/caramos-ota/tests/fake_landing.py", "packages/caramos-desktop/tests/apt_root.py",
                     "packages/caramos-desktop/tests/realfiles.py", "packages/caramos-desktop/tools/maintscripts.py",
                     "packages/caramos-desktop/data/own-files.tsv", "tools/build/adoption/seed_pack.py"):
            self.assertIn(name, found, "the computed list has lost a part")
        rules = workflow_paths.filters(WORKFLOW, "pull_request")
        self.assertEqual(rules, workflow_paths.filters(WORKFLOW, "push"))
        self.assertEqual([], sorted(name for name in found if not workflow_paths.matched(name, rules)))

    def test_the_workflow_does_not_run_for_the_rest(self) -> None:
        rules = workflow_paths.filters(WORKFLOW, "pull_request")
        for name in ("packages/caramos-desktop/tests/test_defaults.py", "packages/caramos-desktop/README.md",
                     "packages/caramos-ota/MIGRATIONS.md", "packages/caramos-ota/tests/test_stats.py",
                     "packages/caramos-ota/debian/copyright", "docs/caramos-1.7-packages/design.md"):
            with self.subTest(name=name):
                self.assertFalse(workflow_paths.matched(name, rules))

    def test_the_patterns_are_those_of_github(self) -> None:
        rules = ["a/**", "!**/*.md", "a/b/x.md"]
        for path, expected in (("a/b/c.py", True), ("a/c.md", False), ("a/b/x.md", True), ("b/c.py", False)):
            with self.subTest(path=path):
                self.assertEqual(expected, workflow_paths.matched(path, rules))
        self.assertFalse(workflow_paths.matched("x/tests/sub/a.py", ["x/tests/*.py"]))


if __name__ == "__main__":
    unittest.main()
