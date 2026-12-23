"""The stage `caramos`: the files that move aside, accounts.json, the packages, and the way back when they do not come
(design 4.6; TC-CONV-09, TC-CONV-15, TC-MS-22). Most tests run against the stand-in of computer.py; those at the end
against the real apt and dpkg."""

from __future__ import annotations

import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import uuid
from pathlib import Path

import cuts
from aptrepo import LOTUS, PPA, Machine, workshop
from computer import (BRINGS, COMMON, FILES, INSTALLED, LEDGER, LOTUS_KEY, NAMES, OTA, PARTS, PERSONS, PPA_SOURCE, RELEASE,
                      REMOVED, Computer)
from fakepkg import make_deb
from harness import PATH, require_tools

from caramos_convert import accounts, cut, install, journal, locks
from caramos_convert.view import OUR_FILES, ViewError

STATE = "/var/lib/caramos"
ASIDE = f"{STATE}/before-caramos"
OFFICIAL = [f"{PARTS}/official-package-repositories.list", f"{PARTS}/official-source-repositories.list"]
HALF_THERE = {OTA: "install ok half-configured", COMMON: "install ok unpacked"}


class InstallCase(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-install-")))
        self.number = 0
        # accounts.json has the id in it.
        self.enterContext(unittest.mock.patch("uuid.uuid4", return_value=uuid.UUID(int=7, version=4)))

    def computer(self, **how: object) -> Computer:
        self.number += 1
        return Computer(self.tmp / str(self.number), **how)

    def assert_converted(self, computer: Computer) -> None:
        self.assertEqual({name: computer.states().get(name) for name in [*NAMES, *BRINGS]},
                         dict.fromkeys([*NAMES, *BRINGS], "installed"))
        for path, text in (FILES[OTA] | FILES[COMMON]).items():
            self.assertEqual(computer.read(path), text)
        self.assertEqual((computer.read(LEDGER), computer.read(RELEASE)), ("seeded", "1.7.0"))


class BeginTests(InstallCase):
    def moves(self, computer: Computer, upgrade: dict | None = None) -> dict[str, str]:
        made = install.begin(computer.view, NAMES, "cinnamon", computer.root, upgrade)
        self.assertEqual(journal.read(computer.root), made)
        self.assertEqual((made.names, made.edition, made.starts, made.upgrade), (NAMES, "cinnamon", 0, upgrade))
        self.assertEqual(made.stage, "mint" if upgrade else "caramos")
        return {move.source: move.kind for move in made.moves}

    def test_the_whole_list(self) -> None:
        computer = self.computer()
        before = computer.tree()
        self.assertEqual(self.moves(computer), {
            f"{PARTS}/caram-os.list": "caramos", f"{PARTS}/lotus.list": "own", LOTUS_KEY: "own"})
        after = computer.tree()
        self.assertEqual(after.keys() - before.keys(), {"var/lib/caramos", "var/lib/caramos/converting"})
        self.assertEqual({name: after[name] for name in before}, before)

    def test_plain_mint_has_nothing_to_move(self) -> None:
        self.assertEqual(self.moves(self.computer(person=False)), {})

    def test_mints_own_lists(self) -> None:
        """Only with an upgrade, and those that are there: the second one is of a person who wants the source code."""
        computer = self.computer(person=False)
        self.assertEqual(self.moves(computer, {"codename": "xia"}), {OFFICIAL[0]: "mint"})
        computer.write(OFFICIAL[1], "deb-src http://packages.linuxmint.com xia main\n")
        self.assertEqual(self.moves(computer, {"codename": "xia"}), dict.fromkeys(OFFICIAL, "mint"))

    def test_leftovers_of_caramos_ota(self) -> None:
        for installed in ({}, {OTA: REMOVED}):
            computer = self.computer(person=False, installed=installed)
            computer.write(RELEASE, "1.5.4.12")
            computer.write(LEDGER, "{}")
            self.assertEqual(self.moves(computer), {RELEASE: "state", LEDGER: "state"})

    def test_ledger_of_an_installed_caramos_ota_stays(self) -> None:
        """Whole, or in the middle of its install: they are its own by then."""
        for state in (INSTALLED, "install ok unpacked", "install reinstreq half-installed", "install ok half-configured"):
            computer = self.computer(person=False, installed={OTA: state})
            computer.write(RELEASE, "1.7.0")
            computer.write(LEDGER, "seeded")
            self.assertEqual(self.moves(computer), {})

    def test_files_of_a_package_that_is_unpacked_stay(self) -> None:
        """For a journal that is made anew: one package can be there without the other."""
        for there, gone in ((OTA, COMMON), (COMMON, OTA)):
            computer = self.computer(person=False, installed={there: "install ok unpacked", gone: REMOVED})
            for path, text in (FILES[OTA] | FILES[COMMON]).items():
                computer.write(path, text)
            self.assertEqual(self.moves(computer).keys(), set(FILES[gone]))

    def test_each_of_the_four_files_has_its_package(self) -> None:
        self.assertEqual({path: str(name) for path, name in install.OWNERS.items()},
                         {Path(path): name for name, files in FILES.items() for path in files})
        self.assertEqual(set(install.OWNERS), set(OUR_FILES))

    def test_file_that_cannot_move_stops(self) -> None:
        """The checks have said so already; the person changed a source since."""
        computer = self.computer(person=False)
        computer.write(f"{PARTS}/mixed.list", f"deb https://example.org/deb x main\ndeb {LOTUS} noble main\n")
        before = computer.tree()
        with self.assertRaisesRegex(ViewError, f"^{PARTS}/mixed.list:2$"):
            install.begin(computer.view, NAMES, "cinnamon", computer.root)
        self.assertEqual(computer.tree(), before)


class StageTests(InstallCase):
    def test_order(self) -> None:
        """The journal, the files, accounts.json, apt, the marks."""
        def look(computer: Computer) -> tuple[bool, int, bool, int]:
            there = [computer.read(path) is not None for path in PERSONS]
            return (journal.read(computer.root) is not None, sum(there),
                    computer.read(f"{STATE}/accounts.json") is not None, len(computer.calls()))

        for where, expected in (("journal", (False, 3, False, 0)), ("source-moved", (True, 3, False, 0)),
                                ("source-moved:3", (True, 1, False, 0)), ("accounts", (True, 0, False, 0)),
                                ("before-apt", (True, 0, True, 0)), ("marked-manual", (True, 1, True, 1))):
            with self.subTest(cut=where):
                computer = self.computer()
                self.assertTrue(cuts.killed(where, computer.convert))
                self.assertEqual(look(computer), expected)
        computer = self.computer()
        self.assertEqual(computer.convert(), "converted")
        self.assert_converted(computer)
        apt, mark = computer.calls()
        self.assertEqual((apt["stage"], apt["accounts"], apt["there"]), ("caramos", True, []))
        self.assertEqual((mark["command"][0], mark["accounts"]), ("apt-mark", True))
        self.assertEqual(journal.read(computer.root).stage, "caramos")

    def test_the_command(self) -> None:
        computer = self.computer()
        computer.convert()
        apt = computer.calls()[0]
        descriptor = apt["options"]["APT::Status-Fd"]
        self.assertEqual(apt["command"], [*computer.view.install_command(NAMES), "--no-remove", "-o",
                                          f"APT::Status-Fd={descriptor}"])
        self.assertEqual(apt["environment"], {"DEBIAN_FRONTEND": "noninteractive", "NEEDRESTART_SUSPEND": "1",
                                              "LC_ALL": "C.UTF-8"})
        self.assertEqual(computer.progress, [(0, 100), (50, 100), (97, 100), (100, 100)])

    def test_bar_that_fails(self) -> None:
        """The window went away. apt would stop in the middle without a reader at its pipe."""
        computer = self.computer()
        with unittest.mock.patch.object(computer, "bar", side_effect=BrokenPipeError) as bar:
            self.assertEqual(computer.convert(), "converted")
        bar.assert_called_once()
        self.assert_converted(computer)

    def test_leftover_release_file(self) -> None:
        """Review Focus 3: with it the new ledger is not seeded, and every later update refuses."""
        computer = self.computer(person=False, installed={OTA: REMOVED})
        computer.write(RELEASE, "1.5.4.12")
        self.assertEqual(computer.convert(), "converted")
        self.assert_converted(computer)
        self.assertEqual(computer.read(f"{ASIDE}/caramos/caramos-release"), "1.5.4.12")

    def test_repeat_leaves_the_new_sources(self) -> None:
        """The power goes out when caramos-ota and caramos-settings-common are there and the others are not."""
        computer = self.computer(fail=1, leaves={OTA: INSTALLED, COMMON: INSTALLED})
        self.assertTrue(cuts.killed("after-apt", computer.convert))
        new = {name: content for name, content in computer.tree().items() if f"/{name}" in FILES[OTA] | FILES[COMMON]}
        self.assertEqual(len(new), 4)
        self.assertEqual(computer.convert(), "converted")
        self.assert_converted(computer)
        after = computer.tree()
        self.assertEqual({name: after[name] for name in new}, new)
        self.assertEqual(computer.read(f"{ASIDE}/apt/fcitx5-lotus.gpg"), PERSONS[LOTUS_KEY])

    def test_file_that_dpkg_does_not_bring_back(self) -> None:
        """dpkg remembers the source file of a removed caramos-ota, and takes its empty place for the person's wish."""
        computer = self.computer(installed={OTA: REMOVED})
        computer.write(PPA_SOURCE, "of 1.5\n")
        self.assertEqual(computer.convert(), "converted")
        self.assert_converted(computer)
        self.assertEqual(computer.read(f"{ASIDE}/caramos/caramos-ppa.sources"), "of 1.5\n")
        again = computer.calls()[1]
        self.assertEqual(again["names"], ["install", OTA])
        self.assertEqual(again["command"][-5:], [OTA, "--no-remove", "--reinstall", "-o",
                                                 "DPkg::Options::=--force-confmiss"])

    def test_file_that_never_comes_is_half(self) -> None:
        computer = self.computer()
        computer.plan(files={OTA: FILES[OTA], COMMON: {LOTUS_KEY: "key of Lotus\n"}})
        self.assertEqual(computer.convert(), "half")
        self.assertIsNotNone(journal.read(computer.root))

    def test_marked_manual(self) -> None:
        """Whoever removes the desktop package later keeps the settings: apt's autoremove would take them away."""
        for edition in ("cinnamon", "xfce"):
            computer = self.computer()
            computer.convert(edition)
            self.assertEqual(computer.calls()[-1]["command"], [
                "apt-mark", "-c", str(computer.view.work / "apt.conf"), "manual", "caramos-settings-common",
                f"caramos-settings-{edition}", "caramos-branding", "caramos-ota"])
        computer = self.computer(mark=100)
        self.assertEqual(computer.convert(), "half")
        self.assertIsNotNone(journal.read(computer.root))


class FailureTests(InstallCase):
    def test_second_try_after_a_repair(self) -> None:
        computer = self.computer(fail=1, leaves=HALF_THERE | {"vlc": "install reinstreq half-installed"})
        self.assertEqual(computer.convert(), "converted")
        self.assert_converted(computer)
        calls = computer.calls()
        self.assertEqual([call["command"][0] for call in calls],
                         ["apt-get", "dpkg", "apt-get", "apt-get", "apt-get", "apt-mark"])
        self.assertEqual(calls[1]["command"], ["dpkg", f"--root={computer.root}", "--force-confdef", "--force-confold",
                                               "--configure", "-a"])
        self.assertEqual(calls[2]["command"], [*computer.view.install_command([]), "--no-remove", "--fix-broken"])
        self.assertEqual(calls[3]["command"], [*computer.view.install_command(["vlc"]), "--no-remove", "--reinstall"])
        self.assertEqual(calls[4]["names"], ["install", *NAMES])

    def test_sources_back_after_refusal(self) -> None:
        """Review Focus 4: nothing of CaramOS came, so the computer is what it was, to the byte."""
        computer = self.computer(fail=9, installed={OTA: REMOVED})
        for path in (RELEASE, LEDGER, PPA_SOURCE):
            computer.write(path, "of 1.5\n")
        before = computer.tree()
        self.assertEqual(computer.convert(), "undone")
        self.assertEqual(len([call for call in computer.calls() if call["names"] == ["install", *NAMES]]), 2)
        self.assertEqual(computer.tree(), before)

    def test_undo_takes_our_lock_file_too(self) -> None:
        """The engine holds the lock around all of this."""
        computer = self.computer(fail=9)
        before = computer.tree()
        with locks.ota(computer.root):
            self.assertEqual(computer.convert(), "undone")
        self.assertEqual(computer.tree(), before)

    def test_undo_after_the_point_upgrade_keeps_zena(self) -> None:
        """A 22.3 with the list of the older release would get no more updates, and nobody would be told."""
        computer = self.computer(fail=9)
        zena = computer.read(OFFICIAL[0])
        for path in OFFICIAL:
            computer.write(path, "deb http://packages.linuxmint.com xia main\n")
        made = install.begin(computer.view, NAMES, "cinnamon", computer.root, {"codename": "xia"})
        install.sources.move(computer.root, made, {"mint"})
        computer.write(OFFICIAL[0], zena)
        self.assertEqual(computer.convert(), "upgraded-only")
        self.assertEqual(computer.calls()[0]["stage"], "caramos")
        self.assertEqual({path: computer.read(path) for path in PERSONS}, PERSONS)
        self.assertEqual([computer.read(path) for path in OFFICIAL], [zena, None])
        self.assertEqual(sorted(path.name for path in (computer.root / "var/lib/caramos").rglob("*")),
                         ["apt-mint", "before-caramos", *(Path(path).name for path in OFFICIAL)])

    def test_upgraded_only_without_a_list_of_mint(self) -> None:
        """The person has Mint's repository in a file of another name. "Nothing changed" would be wrong all the same."""
        computer = self.computer(fail=9)
        os.rename(computer.root / OFFICIAL[0][1:], computer.root / PARTS[1:] / "mint.list")
        install.begin(computer.view, NAMES, "cinnamon", computer.root, {"codename": "xia"})
        self.assertEqual(computer.convert(), "upgraded-only")

    def test_second_failure_with_packages_keeps_journal(self) -> None:
        for name in (OTA, COMMON, "caramos-branding"):
            computer = self.computer(fail=9, leaves={name: "install ok unpacked"}, stuck=True)
            self.assertEqual(computer.convert(), "half")
            self.assertEqual(journal.read(computer.root).moves[0].kind, "caramos")
            self.assertIsNotNone(computer.read(f"{STATE}/accounts.json"))
            self.assertIsNone(computer.read(f"{PARTS}/lotus.list"))
            computer.plan(fail=0, stuck=False)
            self.assertEqual(computer.convert(), "converted")
            self.assert_converted(computer)

    def test_package_that_was_there_before_is_no_half(self) -> None:
        """A Mint can have the App Center by itself, or CaramOS Doanh nghiệp."""
        there = {"caramos-convert": INSTALLED, "caramos-app-center": INSTALLED, "caramos-business": INSTALLED,
                 "caramos-ky-so": INSTALLED, OTA: REMOVED}
        self.assertEqual(self.computer(fail=9, installed=there).convert(), "undone")

    def test_dpkg_that_cannot_be_read_is_half(self) -> None:
        computer = self.computer(fail=9)
        with unittest.mock.patch.object(install, "repair"):
            made = install.begin(computer.view, NAMES, "cinnamon", computer.root)
            computer.write("/var/lib/dpkg/status", "what?\n")
            with unittest.mock.patch.dict(os.environ, computer.environment), \
                 unittest.mock.patch.object(install, "_apt", return_value=False):
                self.assertEqual(install.stage_caramos(computer.view, made, computer.root, computer.bar), "half")
        self.assertIsNotNone(journal.read(computer.root))

    def test_full_disk(self) -> None:
        """No package was even tried: the files go back and the person hears that nothing changed."""
        for module, name in ((install.sources, "move"), (accounts, "write")):
            computer = self.computer()
            before = computer.tree()
            with unittest.mock.patch.object(module, name, side_effect=OSError(28, "No space left on device")):
                self.assertEqual(computer.convert(), "undone")
            self.assertEqual(computer.tree(), before)
            self.assertEqual([call for call in computer.calls() if call["names"] == ["install", *NAMES]], [])

    def test_full_disk_after_the_packages(self) -> None:
        computer = self.computer()
        with unittest.mock.patch.object(install, "_mark", side_effect=OSError(28, "No space left on device")):
            self.assertEqual(computer.convert(), "half")
        self.assertIsNotNone(journal.read(computer.root))
        self.assert_converted(computer)

    def test_undo_that_fails_is_half(self) -> None:
        """The journal stays, so the next start tries the whole stage again."""
        computer = self.computer(fail=9)
        with unittest.mock.patch.object(install.sources, "put_back", side_effect=OSError(5, "Input/output error")):
            self.assertEqual(computer.convert(), "half")
        self.assertEqual(computer.convert(), "undone")
        self.assertEqual({path: computer.read(path) for path in PERSONS}, PERSONS)

    def test_repair_says_whether_all_is_well(self) -> None:
        for states, stuck, well in (({}, False, True), ({"vlc": REMOVED}, False, True),
                                    ({"vlc": "install ok unpacked"}, False, True),
                                    ({"vlc": "install ok unpacked"}, True, False),
                                    ({"vlc": "install ok triggers-pending"}, True, False)):
            computer = self.computer(installed=states, stuck=stuck)
            with unittest.mock.patch.dict(os.environ, computer.environment):
                self.assertEqual(install.repair(computer.view, computer.root), well, states)
        computer.packages({"cinnamon": INSTALLED})
        computer.plan(unmet=True)
        with unittest.mock.patch.dict(os.environ, computer.environment):
            self.assertFalse(install.repair(computer.view, computer.root))


class BrokenJournalTests(InstallCase):
    """journal.read() gives one without names. The packages may be half there, so the conversion goes on."""

    def broken(self, **how: object) -> Computer:
        computer = self.computer(**how)
        computer.write(f"{STATE}/converting", '{"schema": 1, "starts": 2, "names": ')
        self.enterContext(unittest.mock.patch.object(install, "packages", return_value=(NAMES, [])))
        return computer

    def test_goes_on_from_the_packages_that_are_there(self) -> None:
        computer = self.broken(installed={OTA: "install ok unpacked", COMMON: REMOVED})
        for path, text in FILES[OTA].items():
            computer.write(path, text)
        found = journal.read(computer.root)
        found.starts = 2
        with unittest.mock.patch.dict(os.environ, computer.environment):
            self.assertEqual(install.stage_caramos(computer.view, found, computer.root, computer.bar), "converted")
        self.assert_converted(computer)
        self.assertEqual(journal.read(computer.root), found)
        self.assertEqual((found.edition, found.names, found.starts), ("cinnamon", NAMES, 2))
        self.assertEqual({move.source for move in found.moves}, set(PERSONS))
        self.assertEqual(install.packages.call_args.args, (computer.view, "cinnamon"))
        # The packages that are half there first: apt would answer every question about others with their names.
        self.assertEqual(computer.calls()[0]["command"][0], "dpkg")

    def test_edition_that_nobody_knows(self) -> None:
        """/etc/linuxmint/info can be CaramOS's by then, so only Mint's package tells."""
        computer = self.broken()
        computer.packages({"mint-info-mate": INSTALLED, "mint-info-xfce": REMOVED})
        before = computer.read(f"{STATE}/converting")
        self.assertEqual(computer.convert(), "half")
        self.assertEqual(computer.read(f"{STATE}/converting"), before)
        self.assertEqual({path: computer.read(path) for path in PERSONS}, PERSONS)

    def test_apt_that_cannot_answer(self) -> None:
        computer = self.broken()
        install.packages.side_effect = ViewError("E: no")
        self.assertEqual(computer.convert(), "half")
        self.assertTrue((computer.root / "var/lib/caramos/converting").exists())


class EveryCutTests(InstallCase):
    """The power goes out at each of the points, each time the stage comes past it. The next start does the stage again,
    and the computer is then as it is without a cut."""

    def check(self, **how: object) -> set[str]:
        def computer() -> Computer:
            made = self.computer(**how)
            for path in (RELEASE, LEDGER, PPA_SOURCE) if OTA in how.get("installed", {}) else ():
                made.write(path, "of 1.5\n")
            return made

        whole = computer()
        cut.start_counting()
        result = whole.convert()
        points = dict(cut.passed)
        outcome = whole.outcome()
        for name, times in points.items():
            for number in range(1, times + 1):
                with self.subTest(cut=f"{name}:{number}"):
                    again = computer()
                    self.assertTrue(cuts.killed(f"{name}:{number}", again.convert))
                    self.assertEqual(again.convert(), result)
                    self.assertEqual(again.outcome(), outcome)
        return set(points)

    def test_all_goes_well(self) -> None:
        self.assertEqual(self.check(), {"journal", "source-moved", "accounts", "before-apt", "after-apt", "marked-manual"})

    def test_first_install_fails(self) -> None:
        self.assertIn("before-repair", self.check(fail=1, leaves=HALF_THERE))

    def test_every_install_fails(self) -> None:
        self.assertIn("put-back", self.check(fail=99, installed={OTA: REMOVED}))

    def test_removed_caramos_ota(self) -> None:
        self.assertIn("before-reinstall", self.check(installed={OTA: REMOVED}))


@functools.cache
def real_package(name: str, version: str, depends: str = "", postinst: str = "") -> Path:
    """One with the files of CaramOS's own that count here."""
    files = {path: f"{text}of {version}\n" for path, text in FILES.get(name, {}).items()}
    scripts = {"postinst": f"#!/bin/sh\nset -e\n{postinst}"} if postinst else {}
    return make_deb(workshop() / "files", name, files, version=version, depends=depends, **scripts)


class RealProgramsTests(unittest.TestCase):
    """One conversion with the real apt and dpkg, of a Mint that had CaramOS 1.x once: caramos-ota was removed and not
    purged, and left its ledger. Each test looks at another part of what came out."""

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("fakeroot", "apt-get", "apt-mark")
        cuts.quiet(cls.addClassCleanup)
        cls.tmp = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="caramos-convert-real-")))
        cls.machine = machine = Machine(cls.tmp).with_caramos()
        cls.root = machine.root
        machine.installed("mint-info-cinnamon")
        machine.write("/etc/passwd", "lan:x:1000:1000:Lan:/home/lan:/bin/bash\n")
        (cls.root / "home/lan").mkdir(parents=True)
        cls.programs()
        helper = Path(__file__).resolve().parents[2] / "caramos-ota/usr/lib/caramos-ota/caramos-package-helper"
        seed = f'{sys.executable} -IB {helper} seed --root "$DPKG_ROOT"\n'
        ppa = machine.repositories[PPA]
        ppa.add(OTA, "1.7.0", recommends="earlyoom", deb=real_package(OTA, "1.7.0"))
        ppa.add(COMMON, "1.7.0", depends="caramos-ota (>= 1.7.0~), dconf-cli",
                deb=real_package(COMMON, "1.7.0", "caramos-ota (>= 1.7.0~), dconf-cli", seed))
        ppa.publish()
        cls.dpkg("--install", str(real_package(OTA, "1.5.4.12")))
        cls.dpkg("--remove", OTA)
        assert cls.states()[OTA] == "config-files"
        # As caramos-ota 1.x writes it: no `seeded`.
        cls.ledger = '{"schema": 1, "applied_migrations": [{"id": "20261120100500", "applied_at": "x", "source": "ota"}]}\n'
        machine.write(LEDGER, cls.ledger)
        machine.write(RELEASE, "CARAMOS_VERSION=1.5.4.12\n")
        for path, text in PERSONS.items():
            machine.write(path, text)
        cls.view = machine.view()
        cls.view.prepare(release="22.3")
        cls.view.update()
        cls.names = ["caramos-desktop-cinnamon", "vlc"]
        cls.view.fetch(cls.names, lambda done, whole: None)
        shutil.rmtree(machine.net)
        cls.bar: list[int] = []
        made = install.begin(cls.view, cls.names, "cinnamon", cls.root)
        cls.result = install.stage_caramos(cls.view, made, cls.root, lambda done, whole: cls.bar.append(done))
        cls.after = cls.states()
        cls.marks = (cls.root / "var/lib/apt/extended_states").read_text(encoding="utf-8")

    @classmethod
    def programs(cls) -> None:
        """dpkg asks for root. On some computers a process may open a million files, and fakeroot looks at each."""
        folder = cls.tmp / "bin"
        folder.mkdir()
        for name, options in (("apt-get", ""), ("dpkg", "--force-not-root --force-script-chrootless --path-include='*'")):
            program = folder / name
            program.write_text(f'#!/bin/sh\nulimit -n 1024\nexec fakeroot /usr/bin/{name} {options} "$@"\n', encoding="utf-8")
            program.chmod(0o755)
        cls.enterClassContext(unittest.mock.patch.dict(os.environ, {"PATH": f"{folder}:{PATH}", "TMPDIR": str(cls.tmp)}))

    @classmethod
    def dpkg(cls, *args: str) -> None:
        subprocess.run(["dpkg", f"--root={cls.root}", *args], check=True, capture_output=True)

    @classmethod
    def states(cls) -> dict[str, str]:
        return {name: state for name, (_, state) in cls.machine.view().states().items()}

    def test_converted(self) -> None:
        self.assertEqual(self.result, "converted")
        self.assertEqual(set(self.after.values()), {"installed"})
        self.assertLessEqual({*self.names, *BRINGS, "fcitx5-lotus"}, set(self.after))
        self.assertEqual((self.bar, self.bar[-1]), (sorted(self.bar), 100))
        self.assertGreater(len(set(self.bar)), 5)

    def test_source_of_a_removed_caramos_ota_comes_back(self) -> None:
        for path, text in (FILES[OTA] | FILES[COMMON]).items():
            self.assertEqual((self.root / path[1:]).read_text(encoding="utf-8"), f"{text}of 1.7.0\n")
        aside = self.root / ASIDE[1:]
        self.assertEqual((aside / "caramos/caramos-ppa.sources").read_text(encoding="utf-8"), "the PPA\nof 1.5.4.12\n")
        self.assertEqual((aside / "apt/lotus.list").read_text(encoding="utf-8"), PERSONS[f"{PARTS}/lotus.list"])
        # Beside them is caramos-ppa.sources.dpkg-dist, which apt never reads and a purge of caramos-ota takes away.
        self.assertEqual(sorted(path.name for path in (self.root / PARTS[1:]).iterdir() if path.suffix != ".dpkg-dist"),
                         ["caramos-ppa.sources", "fcitx5-lotus.list", "official-package-repositories.list"])

    def test_leftover_ledger(self) -> None:
        """Review Focus 3. Without the move the postinst says "ledger exists, nothing to do"."""
        ledger = json.loads((self.root / LEDGER[1:]).read_text(encoding="utf-8"))
        self.assertEqual(ledger["seeded"]["by"], COMMON)
        self.assertTrue((self.root / RELEASE[1:]).is_file())
        self.assertEqual((self.root / f"{ASIDE[1:]}/caramos/migrations.json").read_text(encoding="utf-8"), self.ledger)

    def test_marks(self) -> None:
        automatic = {stanza.split("\n")[0].partition(": ")[2] for stanza in self.marks.split("\n\n")
                     if "Auto-Installed: 1" in stanza}
        self.assertEqual(automatic, {"dconf-cli", "fcitx5", "fcitx5-lotus"})

    def test_repair(self) -> None:
        """A package that stopped in the middle of its unpacking, one that misses what it depends on, and one that waits
        for its configuration, which dpkg had not written into its status before the power went out."""
        self.machine.installed("vlc", status="install reinstreq half-installed")
        self.dpkg("--force-depends", "--purge", "dconf-cli")
        self.assertNotEqual(self.view.check(), "")
        self.machine.write("/var/lib/dpkg/updates/0000", (
            "Package: caramos-branding\nStatus: install ok unpacked\nMaintainer: x <x@example.org>\nArchitecture: all\n"
            "Version: 1.7.0\nDepends: caramos-settings-common (= 1.7.0)\nDescription: x\n"))
        self.assertTrue(install.repair(self.view, self.root))
        self.assertEqual({name: self.states()[name] for name in ("vlc", "caramos-branding", "dconf-cli")},
                         dict.fromkeys(("vlc", "caramos-branding", "dconf-cli"), "installed"))


if __name__ == "__main__":
    unittest.main()
