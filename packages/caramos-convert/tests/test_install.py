"""The stage `caramos`: the files that move aside, accounts.json, the packages, and the way back when they do not come
(design 4.6; TC-CONV-09, TC-CONV-15, TC-MS-22). Most tests run against the stand-in of computer.py; those at the end
against the real apt and dpkg."""

from __future__ import annotations

import contextlib
import functools
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import uuid
from pathlib import Path

import cuts
from aptrepo import LOTUS, PPA, UBUNTU, Machine, workshop
from computer import (ACCOUNT, BRINGS, COMMON, FILES, INSTALLED, LEDGER, LOCALE, LOTUS_KEY, MENU, NAMES, OTA, PARTS, PERSONS,
                      PPA_KEY, PPA_SOURCE, RELEASE, REMOVED, Computer)
from fakepkg import make_deb
from harness import PATH, UNDER_FAKEROOT, require_tools

from caramos_convert import accounts, cut, install, journal, locks, view
from caramos_convert.mint_upgrade import MintUpgrade
from caramos_convert.view import OUR_FILES, Simulation, View, ViewError

STATE = "/var/lib/caramos"
ASIDE = f"{STATE}/before-caramos"
OFFICIAL = [f"{PARTS}/official-package-repositories.list", f"{PARTS}/official-source-repositories.list"]
UPGRADE = MintUpgrade("xia", "deb http://packages.linuxmint.com zena main\n").record()
HALF_THERE = {OTA: "install ok half-configured", COMMON: "install ok unpacked"}


def by_name(edition: str = "cinnamon") -> list[str]:
    """CaramOS's packages that stay when the desktop package goes one day, in the order of the command."""
    return [COMMON, f"caramos-settings-{edition}", "caramos-branding", OTA]


# What apt gets for one try of the whole install.
WHOLE = ["install", *NAMES, *by_name()]


class InstallCase(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-install-")))
        self.number = 0
        # accounts.json has the id in it.
        self.enterContext(unittest.mock.patch("uuid.uuid4", return_value=uuid.UUID(int=7, version=4)))
        # It is for the disk of the computer that runs the tests, hundreds of times.
        self.sync = self.enterContext(unittest.mock.patch.object(View, "sync"))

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

    def test_an_account_whose_drive_is_away_later(self) -> None:
        """A power cut, and the computer goes on before its network is up: whoever was there at the beginning is in the list."""
        computer = self.computer()
        install.begin(computer.view, NAMES, "cinnamon", computer.root)
        (computer.root / "home/lan").rmdir()
        self.assertEqual("converted", computer.convert())
        listed = json.loads(computer.read(f"{STATE}/accounts.json"))["accounts"]
        self.assertEqual(["lan"], [entry["user"] for entry in listed.values()])

    def test_plain_mint_has_nothing_to_move(self) -> None:
        self.assertEqual(self.moves(self.computer(person=False)), {})

    def test_mints_own_lists(self) -> None:
        """Only with an upgrade, and those that are there: the second one is of a person who wants the source code."""
        computer = self.computer(person=False)
        self.assertEqual(self.moves(computer, UPGRADE), {OFFICIAL[0]: "mint"})
        computer.write(OFFICIAL[1], "deb-src http://packages.linuxmint.com xia main\n")
        self.assertEqual(self.moves(computer, UPGRADE), dict.fromkeys(OFFICIAL, "mint"))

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

    def test_view_is_on_the_disk_before_the_journal(self) -> None:
        """After a cut the stage goes on with the lists, the packages and the sources of the view, and nobody has synced
        them: with a journal and empty files the computer could not go on, nor back."""
        computer = self.computer()
        synced: list[dict] = []

        def sync() -> None:
            self.assertIsNone(journal.read(computer.root))
            synced.append(cuts.tree(computer.view.work))

        self.sync.side_effect = sync
        install.begin(computer.view, NAMES, "cinnamon", computer.root)
        self.assertEqual(synced, [cuts.tree(computer.view.work)])
        self.assertIn("sources.list.d/caramos-ppa.sources", synced[0])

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
        self.assertEqual(apt["command"], [*computer.view.install_command(NAMES + by_name()), "--no-remove", "-o",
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

    def test_package_that_fails_while_it_brings_its_file_back(self) -> None:
        """The file is there then, and caramos-ota is half-configured."""
        for stuck, result in ((False, "converted"), (True, "half")):
            computer = self.computer(installed={OTA: REMOVED}, again={OTA: "install ok half-configured"}, stuck=stuck)
            self.assertEqual(computer.convert(), result)
            self.assertIsNotNone(computer.read(PPA_SOURCE))
            self.assertEqual(computer.states()[OTA], "half-configured" if stuck else "installed")
            computer.plan(again={}, stuck=False)
            self.assertEqual(computer.convert(), "converted")
            self.assert_converted(computer)

    def test_file_that_never_comes_is_half(self) -> None:
        computer = self.computer()
        computer.plan(files={OTA: FILES[OTA], COMMON: {LOTUS_KEY: "key of Lotus\n"}})
        self.assertEqual(computer.convert(), "half")
        self.assertIsNotNone(journal.read(computer.root))

    def test_file_with_other_bytes(self) -> None:
        """Its package comes once more. A configuration file that a person has changed stays as it is, and the checks of the
        stage `finish` say so."""
        for path, text in ((PPA_KEY, FILES[OTA][PPA_KEY]), (PPA_SOURCE, "of a person\n")):
            computer = self.computer()
            self.assertEqual(computer.convert(), "converted")
            self.assertNotIn("--reinstall", [word for call in computer.calls() for word in call["command"]])
            computer.write(path, "of a person\n")
            self.assertEqual(computer.convert(), "converted")
            again = [call["names"] for call in computer.calls() if "--reinstall" in call["command"]]
            self.assertEqual(again, [["install", OTA]])
            self.assertEqual(computer.read(path), text)

    def test_marked_manual(self) -> None:
        """Whoever removes the desktop package later, or an app of Mint and with it mint-meta-<edition>, keeps the settings
        and the Vietnamese typing: apt's autoremove would take away what only the desktop package needs. The install itself
        has the names of the settings too, for a computer that stays half: apt marks at once what it gets by name. They are
        no business of the journal."""
        for edition in ("cinnamon", "xfce"):
            desktop = f"caramos-desktop-{edition}"
            computer = self.computer()
            computer.plan(brings=[*{desktop, *BRINGS, "fcitx5", "fcitx5-lotus", "im-config"} - {*NAMES}], depends={
                desktop: f"mint-meta-{edition}, {COMMON} (= 1), fcitx5, fcitx5-lotus (>= 1), missing | im-config:any"})
            computer.convert(edition)
            apt, mark = computer.calls()
            self.assertEqual(apt["names"], ["install", *NAMES, *by_name(edition)])
            self.assertEqual(mark["command"], ["apt-mark", "-c", str(computer.view.work / "apt.conf"), "manual",
                                               *by_name(edition), "fcitx5", "fcitx5-lotus", "im-config"])
            self.assertEqual(journal.read(computer.root).names, NAMES)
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
        self.assertRegex(calls[1]["command"].pop(1), "^--status-fd=[0-9]+$")   # what moves the bar
        self.assertEqual(calls[1]["command"], ["dpkg", f"--root={computer.root}", "--force-confdef", "--force-confold",
                                               "--configure", "-a"])
        self.assertEqual(calls[2]["command"], [*computer.view.install_command([]), "--no-remove", "--fix-broken"])
        self.assertEqual(calls[3]["command"], [*computer.view.install_command(["vlc"]), "--no-remove", "--reinstall"])
        self.assertEqual(calls[4]["names"], WHOLE)

    def test_the_bar_moves_in_the_repair_and_never_goes_back(self) -> None:
        """A first try and its repair, a second one and its repair. The first try fails at once after a cut."""
        shown: list[int] = []
        for again in (0, 1):
            install_bar, repair_bar = install.halves(lambda done, _whole: shown.append(done), again)
            for percent in (0, 100) if again else (0,):
                install_bar(percent)
            for percent in (0, 50, 100) if not again else ():
                repair_bar(percent)
        self.assertEqual(shown, [0, 0, 25, 50, 50, 100])

    def test_program_of_the_person_that_fails_after_the_install(self) -> None:
        """DPkg::Post-Invoke (etckeeper): apt installs everything and ends with an error, each time."""
        there = dict.fromkeys([*NAMES, *BRINGS, "fcitx5"], INSTALLED)
        computer = self.computer(fail=9, leaves=there)
        self.assertEqual(computer.convert(), "converted")
        self.assert_converted(computer)
        self.assertEqual([call["names"] for call in computer.calls()].count(WHOLE), 1)
        for states in ({"fcitx5": "install ok half-configured"}, {"caramos-desktop-cinnamon": REMOVED}):
            computer = self.computer(fail=9, leaves=there | states, stuck=True)
            self.assertEqual(computer.convert(), "half", states)
            self.assertIsNotNone(journal.read(computer.root))

    def test_sources_back_after_refusal(self) -> None:
        """Review Focus 4: nothing of CaramOS came, so the computer is what it was, to the byte."""
        computer = self.computer(fail=9, installed={OTA: REMOVED})
        for path in (RELEASE, LEDGER, PPA_SOURCE):
            computer.write(path, "of 1.5\n")
        before = computer.tree()
        self.assertEqual(computer.convert(), "undone")
        self.assertEqual([call["names"] for call in computer.calls()].count(WHOLE), 2)
        self.assertEqual(computer.tree(), before)

    def test_packages_of_ubuntu_stay_and_are_whole(self) -> None:
        """Nobody takes a package away again. So the way back leaves none of them half there, and the log names them, also
        those that came before the power went out."""
        def went_wrong() -> Computer:
            whole = dict.fromkeys(["earlyoom", "copyq", "fcitx5"], INSTALLED)
            return self.computer(fail=9, leaves=whole | {"vlc": "install ok unpacked"},
                                 installed={"earlyoom": INSTALLED, "copyq": REMOVED, "flameshot": REMOVED})

        def end(computer: Computer) -> list[str]:
            with self.assertLogs("caramos_convert") as log:
                self.assertEqual(computer.convert(), "undone")
            self.assertEqual({name for name, state in computer.states().items() if state != "installed"}, {"flameshot"})
            return [record.getMessage() for record in log.records if " stay" in record.getMessage()]

        self.assertEqual(end(went_wrong()), ["these packages came and stay: copyq fcitx5 vlc"])
        computer = went_wrong()
        self.assertTrue(cuts.killed("after-apt:2", computer.convert))
        self.assertEqual(end(computer), ["these packages came and stay: copyq fcitx5 vlc"])
        # Without the list, which is in the private cache, the files go back all the same.
        computer = went_wrong()
        self.assertTrue(cuts.killed("after-apt:2", computer.convert))
        (computer.view.work / install.BEFORE).unlink()
        self.assertEqual(end(computer), [])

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
        made = install.begin(computer.view, NAMES, "cinnamon", computer.root, UPGRADE)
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
        install.begin(computer.view, NAMES, "cinnamon", computer.root, UPGRADE)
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
        """A Mint can have the App Center by itself, or CaramOS Doanh nghiệp. caramos-gtk-trim and caramos-artwork stay when
        somebody removes a CaramOS and nothing else."""
        there = dict.fromkeys(["caramos-convert", "caramos-app-center", "caramos-business", "caramos-ky-so",
                               "caramos-gtk-trim", "caramos-artwork"], INSTALLED) | {OTA: REMOVED}
        computer = self.computer(fail=9, installed=there)
        before = computer.tree()
        self.assertEqual(computer.convert(), "undone")
        self.assertEqual(computer.tree(), before)

    def test_each_package_that_makes_a_caramos_is_half(self) -> None:
        """The same names as in support.sh, and the branding."""
        for name in (OTA, COMMON, "caramos-settings-cinnamon", "caramos-settings-xfce", "caramos-branding",
                     "caramos-desktop-cinnamon", "caramos-desktop-xfce"):
            computer = self.computer(fail=9, leaves={name: "install ok unpacked"}, stuck=True)
            self.assertEqual(computer.convert(), "half", name)

    def test_dpkg_that_cannot_be_read_is_half(self) -> None:
        computer = self.computer(fail=9)
        with unittest.mock.patch.object(install, "repair"):
            made = install.begin(computer.view, NAMES, "cinnamon", computer.root)
            computer.write("/var/lib/dpkg/status", "what?\n")
            with unittest.mock.patch.dict(os.environ, computer.environment), \
                 unittest.mock.patch.object(install, "apt", return_value=False):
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
            self.assertNotIn(WHOLE, [call["names"] for call in computer.calls()])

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


class LanguageTests(InstallCase):
    """The scripts of the packages write the boot menu once, and it has the language of the computer: as after an update-grub
    of an administrator, whatever language the engine itself was started in."""

    LANGUAGES = (('LANG="vi_VN"\n', "set lang=vi_VN\n"), ("# x\nLANG=en_US.UTF-8\nLC_TIME=vi_VN\n", "set lang=en_US\n"))

    def convert(self, computer: Computer) -> None:
        with unittest.mock.patch.dict(os.environ, {"LANG": "fr_FR.UTF-8", "LANGUAGE": "fr"}):
            self.assertEqual(computer.convert(), "converted")
        self.assertEqual({call["environment"]["LC_ALL"] for call in computer.calls()}, {"C.UTF-8"})

    def test_menu_of_the_computer(self) -> None:
        for locale, menu in self.LANGUAGES:
            with self.subTest(menu=menu):
                computer = self.computer()
                computer.write(LOCALE, locale)
                self.convert(computer)
                self.assertEqual(computer.read(MENU), menu)

    def test_after_a_cut(self) -> None:
        """Then apt goes on with the package, or dpkg by itself."""
        for locale, menu in self.LANGUAGES:
            for where, by in (("after-apt", "apt-get"), ("before-repair", "apt-get"), ("", "dpkg")):
                with self.subTest(menu=menu, cut=where):
                    computer = self.computer(fail=1, leaves={"caramos-branding": "install ok half-configured"})
                    computer.write(LOCALE, locale)
                    if where:
                        self.assertTrue(cuts.killed(where, computer.convert))
                        self.assertIsNone(computer.read(MENU))
                        computer.calls()
                    self.convert(computer)
                    self.assertEqual(computer.read(MENU), menu, by)

    def test_locale_that_names_no_language(self) -> None:
        """Not there, or damaged by a power cut: the menu is English, and nothing else is different."""
        for locale in (None, "", "LANG=\n", "LANG=\0\0\0\n", "LANG=vi VN; x\n", b"LANG=\xff\n"):
            with self.subTest(locale=locale):
                computer = self.computer()
                if locale is not None:
                    computer.write(LOCALE, locale)
                self.convert(computer)
                self.assertEqual(computer.read(MENU), "")


class LeftOutTests(InstallCase):
    """An app that CaramOS only recommends cannot be installed. Without it the computer is a CaramOS all the same."""

    BROKEN = "install ok half-configured"

    def assert_without(self, computer: Computer, *apps: str) -> None:
        """Converted, dpkg is clean, and the journal has each of the apps with the reason."""
        found = journal.read(computer.root)
        self.assertEqual(found.left_out, {name: f"{name} says no" for name in apps})
        self.assertFalse({*found.names} & {*apps})
        states = computer.states()
        self.assertLessEqual({states.get(name, "config-files") for name in apps}, {"config-files"})
        self.assertLessEqual(set(states.values()), {"installed", "config-files"})
        self.assertEqual({name: states.get(name) for name in [NAMES[0], *BRINGS]},
                         dict.fromkeys([NAMES[0], *BRINGS], "installed"))
        self.assertEqual((computer.read(LEDGER), computer.read(RELEASE)), ("seeded", "1.7.0"))

    def test_app_that_fails_for_good(self) -> None:
        """Whether its preinst refuses, which keeps CaramOS's packages from coming too, or its postinst fails."""
        for state in ("", self.BROKEN, "install ok unpacked", "install reinstreq half-installed"):
            with self.subTest(state=state):
                computer = self.computer()
                computer.plan(bad={"vlc": state})
                with self.assertLogs("caramos_convert") as log:
                    self.assertEqual(computer.convert(), "converted")
                self.assert_without(computer, "vlc")
                named = [record.getMessage() for record in log.records if "left out" in record.getMessage()]
                self.assertEqual(named, ["vlc is left out: vlc says no"])
                # As after a whole conversion.
                self.assertEqual(computer.calls()[-1]["command"][-5:], ["manual", *by_name()])

    def test_reason_in_one_line(self) -> None:
        for said, why in (
            ("Setting up x\ndpkg: error processing package x (--configure):\n no\ndpkg: error processing package y:\n z\nE: s", "no"),
            ("E: first\nE: second\n", "E: first"), ("dpkg: error processing archive x:\n\nE: end", "E: end"),
            ("Setting up x\nBuilding...dpkg: error processing package x (--configure):\n no\nE: end", "no"),
            ("E: https://lan:secret@example.org/x", "E: https://example.org/x"), ("", "apt does not say why"),
        ):
            self.assertEqual(install._reason(said), why)

    def test_what_passes(self) -> None:
        """The words of noble's apt 2.8 and dpkg 1.22, taken down from a disk that was really full, a lock that somebody held
        and files that were gone or empty; only the paths are shorter. And what looks like it, but is the app's own fault."""
        failed = ("dpkg: error processing package vlc (--configure):\n"
                  " installed vlc package post-installation script subprocess returned error exit status 1\n")
        end = "Errors were encountered while processing:\n vlc\nE: Sub-process /usr/bin/dpkg returned an error code (1)\n"
        waiting = "Waiting for cache lock: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 7 (python3)...\n"
        for passes, said in {
            "unpacking on a full disk": (
                "dpkg: error processing archive /archives/vlc_2_all.deb (--unpack):\n cannot copy extracted data for "
                "'./usr/bin/vlc' to '/usr/bin/vlc.dpkg-new': failed to write (No space left on device)\n"
                f"dpkg-deb: error: paste subprocess was killed by signal (Broken pipe)\n{end}"),
            "a program in the postinst": f"cp: error writing '/var/lib/vlc': No space left on device\n{failed}{end}",
            "a script that ends without a line break": f"cp: x: No space left on device{failed}{end}",
            "echo in the postinst": f"/var/lib/dpkg/info/vlc.postinst: 3: echo: echo: I/O error\n{failed}{end}",
            "dpkg's own notes": (
                "dpkg: unrecoverable fatal error, aborting:\n unable to flush /var/lib/dpkg/updates/tmp.i after padding: "
                "No space left on device\nE: Sub-process /usr/bin/dpkg returned an error code (2)\n"),
            "apt's own notes": "E: Write error - write (28: No space left on device)\nE: IO Error saving source cache\n",
            "apt waited": (f"{waiting * 2}E: Unable to acquire the dpkg frontend lock (/var/lib/dpkg/lock-frontend), is another "
                           "process using it?\n"),
            "apt waited for the other lock": (
                f"{waiting}E: Unable to lock the administration directory (/var/lib/dpkg/), is another process using it?\n"),
            "apt did not wait": "E: Could not get lock /archives/lock. It is held by process 7 (apt-get)\n",
            "dpkg does not wait": (
                "dpkg: error: dpkg database lock was locked by another process with pid 7\nNote: removing the lock file is "
                "always wrong\nE: Sub-process /usr/bin/dpkg returned an error code (2)\n"),
            "dpkg 1.23 does not wait": "dpkg: error: dpkg database lock was locked by /usr/bin/apt-get process with pid 7\n",
            "the postinst, after others": (
                f"Setting up ca (1) ...\nSetting up vlc (2) ...\ncp: error writing 'x': No space left on device\n{failed}{end}"),
            "a file is not there": "E: Unable to fetch some archives, maybe run apt-get update or try with --fix-missing?\n",
        }.items():
            with self.subTest(passes=passes):
                self.assertRegex(install._reason(said), install.PASSING)
        for stays, said in {
            "the postinst fails": failed + end,
            "after apt has got the lock": waiting + failed + end,
            "a file that is no package": (
                "dpkg-deb: error: '/archives/vlc_2_all.deb' is not a Debian format archive\ndpkg: error processing archive "
                f"/archives/vlc_2_all.deb (--unpack):\n dpkg-deb --control subprocess returned error exit status 2\n{end}"),
            "nothing is said": "",
            # Lines of programs that a script or the person has started, while apt itself holds the lock: at every try.
            "apt in the postinst": (
                "Setting up vlc (2) ...\nE: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 7 (apt-get)\n"
                f"E: Unable to acquire the dpkg frontend lock (/var/lib/dpkg/lock-frontend), is another process using it?\n{failed}{end}"),
            "dpkg in the postinst": (
                f"Setting up vlc (2) ...\ndpkg: error: dpkg frontend lock was locked by another process with pid 7\n{failed}{end}"),
            "apt after the install": (
                f"Setting up vlc (2) ...\n{failed}E: Unable to fetch some archives, maybe run apt-get update or try with "
                "--fix-missing?\nE: Problem executing scripts DPkg::Post-Invoke 'x'\n"),
            "apt before the install": (
                "E: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 7 (apt-get)\n"
                "E: Problem executing scripts DPkg::Pre-Invoke 'x'\n"),
            "echo of another package": f"Setting up ca (1) ...\nca: echo: I/O error\nSetting up vlc (2) ...\nno\n{failed}{end}",
        }.items():
            with self.subTest(stays=stays):
                self.assertNotRegex(install._reason(said), install.PASSING)

    def test_the_other_apps_come(self) -> None:
        for first in ("", self.BROKEN):
            with self.subTest(first=first), unittest.mock.patch.object(
                    sys.modules[Computer.__module__], "NAMES", [NAMES[0], "hw-probe", "vlc", "fastfetch", "copyq"]):
                computer = self.computer()
                computer.plan(bad={"hw-probe": first, "fastfetch": self.BROKEN})
                self.assertEqual(computer.convert(), "converted")
                self.assert_without(computer, "hw-probe", "fastfetch")
                self.assertEqual(journal.read(computer.root).names, [NAMES[0], "vlc", "copyq"])
                self.assertEqual([computer.states()[name] for name in ("vlc", "copyq")], ["installed"] * 2)

    def test_a_later_start_does_not_try_it_again(self) -> None:
        computer = self.computer()
        computer.plan(bad={"vlc": self.BROKEN})
        computer.convert()
        computer.calls()
        self.assertEqual(computer.convert(), "converted")
        self.assert_without(computer, "vlc")
        self.assertEqual([call["names"] for call in computer.calls() if call["command"][0] == "apt-get"],
                         [["install", NAMES[0], *by_name()]])

    def test_nothing_that_was_there_goes(self) -> None:
        """An older version of the app, or another program of the person that broke meanwhile. The same when nobody knows any
        more what was there and what came."""
        for broken, installed in (("vlc", {"vlc": "install ok unpacked"}), ("gimp", {"gimp": self.BROKEN})):
            computer = self.computer(installed=installed)
            computer.plan(bad={broken: self.BROKEN})
            self.assertEqual(computer.convert(), "half")
            self.assertIn(computer.states()[broken], ("half-configured", "unpacked"))
            self.assertFalse([call for call in computer.calls() if "--remove" in call["command"]])
            self.assertEqual(journal.read(computer.root).left_out, {})
        computer = self.computer()
        computer.plan(bad={"vlc": self.BROKEN})
        self.assertTrue(cuts.killed("after-apt:2", computer.convert))
        for name in (install.BEFORE, install.TO_COME):
            (computer.view.work / name).unlink()
        self.assertEqual(computer.convert(), "half")
        self.assertFalse([call for call in computer.calls() if "--remove" in call["command"]])

    def test_damaged_lists(self) -> None:
        """Nobody waits for the disk for ever, so after a power cut a list can be empty, too short or full of zeros. An older
        version of vlc was there and its new one breaks: it stays, whatever is left of the two lists, and also when vlc is on
        both of them."""
        damages = {"whole": lambda text: text, "empty": lambda text: "", "cut short": lambda text: text[:-3],
                   "zeros": lambda text: "\0" * len(text), "with vlc": lambda text: f"vlc\n{text}"}
        for names in ([install.BEFORE], [install.TO_COME], [install.BEFORE, install.TO_COME]):
            for label, damage in damages.items():
                with self.subTest(names=names, damage=label):
                    computer = self.computer(installed={"vlc": "install ok unpacked"})
                    computer.plan(bad={"vlc": self.BROKEN})
                    self.assertTrue(cuts.killed("before-apt", computer.convert))
                    for name in names:
                        path = computer.view.work / name
                        path.write_text(damage(path.read_text(encoding="utf-8")), encoding="utf-8")
                    self.assertEqual(computer.convert(), "half")
                    self.assertEqual(computer.states()["vlc"], "half-configured")
                    self.assertFalse([call for call in computer.calls() if "--remove" in call["command"]])

    def test_list_of_what_comes(self) -> None:
        """What was there in any state is not in it. Nothing is, when apt cannot say what would come."""
        computer = self.computer(installed={"vlc": "install ok unpacked", OTA: REMOVED})
        with unittest.mock.patch.dict(os.environ, computer.environment):
            install.begin(computer.view, NAMES, "cinnamon", computer.root)
            self.assertEqual(install._names_to_come(computer.view), {NAMES[0], *BRINGS})
            (computer.root / journal.JOURNAL).unlink()
            with unittest.mock.patch.object(View, "simulate", return_value=Simulation(error="E: no")):
                install.begin(computer.view, NAMES, "cinnamon", computer.root)
        self.assertEqual(install._names_to_come(computer.view), set())

    def test_program_from_between_two_tries(self) -> None:
        """After a cut the person has installed a kernel for which a driver cannot be built. It did not come with CaramOS, so
        it is not taken out, whether an app is broken beside it or all of them are well."""
        kernel = "linux-image-6.14.0-40-generic"
        for bad in ({"vlc": self.BROKEN}, {}):
            with self.subTest(bad=bad):
                computer = self.computer()
                computer.plan(bad=bad)
                self.assertTrue(cuts.killed("after-apt", computer.convert))
                computer.write("/var/lib/dpkg/status", computer.read("/var/lib/dpkg/status") + (
                    f"Package: {kernel}\nStatus: {self.BROKEN}\nArchitecture: all\nVersion: 1\n\n"))
                computer.plan(bad={**bad, kernel: self.BROKEN})
                computer.calls()
                with self.assertLogs("caramos_convert") as log:
                    self.assertEqual(computer.convert(), "half")
                self.assertEqual(computer.states()[kernel], "half-configured")
                self.assertFalse([call for call in computer.calls() if "--remove" in call["command"]])
                self.assertEqual(journal.read(computer.root).left_out, {})
                self.assertIn(kernel, "".join(line for line in log.output if "not taken out" in line))

    def test_reason_that_passes(self) -> None:
        """The app stays among the names, the next ones are not even tried, and once the reason is gone all of them come. One
        that failed before for a reason of its own stays out."""
        says = {"disk": "cp: error writing 'x': No space left on device\ndpkg: error processing package vlc (--configure):\n x",
                "lock": "E: Unable to acquire the dpkg frontend lock (/var/lib/dpkg/lock-frontend), is another process using it?",
                "file": "E: Unable to fetch some archives, maybe run apt-get update or try with --fix-missing?"}
        real = install.why_not
        for label, words in says.items():
            def why_not(view: View, names: list[str], *options: str, bar: object = None) -> str:
                tried.append(names)
                # Only when the apps are tried one by one.
                return install._reason(words) if names in (["vlc"], ["copyq"]) else real(view, names, *options, bar=bar)

            tried: list[list[str]] = []
            with self.subTest(label), unittest.mock.patch.object(
                    sys.modules[Computer.__module__], "NAMES", [NAMES[0], "hw-probe", "vlc", "copyq"]):
                computer = self.computer()
                computer.plan(bad={"hw-probe": ""})
                with unittest.mock.patch.object(install, "why_not", why_not):
                    self.assertEqual(computer.convert(), "half")
                self.assertIn(["vlc"], tried)
                self.assertNotIn(["copyq"], tried)
                found = journal.read(computer.root)
                self.assertEqual((found.names, found.left_out), ([NAMES[0], "vlc", "copyq"], {"hw-probe": "hw-probe says no"}))
                self.assertEqual(computer.convert(), "converted")
                self.assert_without(computer, "hw-probe")
                self.assertEqual([computer.states()[name] for name in ("vlc", "copyq")], ["installed"] * 2)

    def test_broken_by_a_full_disk(self) -> None:
        """The app itself stops in the middle. It is taken out for now, so that dpkg is clean until the next try."""
        computer = self.computer()
        computer.plan(bad={"vlc": self.BROKEN}, says={"vlc": (
            "cp: error writing '/var/lib/vlc': No space left on device\ndpkg: error processing package vlc (--configure):\n"
            " installed vlc package post-installation script subprocess returned error exit status 1")})
        self.assertEqual(computer.convert(), "half")
        found = journal.read(computer.root)
        self.assertEqual((found.names, found.left_out, computer.states()["vlc"]), (NAMES, {}, "config-files"))
        computer.plan(bad={})
        self.assertEqual(computer.convert(), "converted")
        self.assert_converted(computer)

    def test_app_that_does_not_go_is_half(self) -> None:
        """Its prerm fails too: dpkg is not clean."""
        computer = self.computer()
        computer.plan(bad={"vlc": self.BROKEN}, stays=["vlc"])
        self.assertEqual(computer.convert(), "half")
        self.assertEqual(journal.read(computer.root).names, NAMES)

    def test_package_of_caramos_is_no_app(self) -> None:
        """The panel of the Xfce edition is recommended only because it is on no other server than the PPA."""
        for name in (NAMES[0], "mint-meta-cinnamon", "xfce4-docklike-plugin", "xfce4-caramos-plugin", "caramos-gtk-trim"):
            with self.subTest(name=name), unittest.mock.patch.object(
                    sys.modules[Computer.__module__], "NAMES", [NAMES[0], "vlc"] + [name] * (name != NAMES[0])):
                computer = self.computer()
                computer.plan(bad={name: self.BROKEN}, needed=["fcitx5", *BRINGS, name])
                self.assertEqual(computer.convert(), "half")
                self.assertEqual(computer.states()[name], "half-configured")
                self.assertFalse([call for call in computer.calls() if "--remove" in call["command"]])
                self.assertEqual(journal.read(computer.root).left_out, {})

    def test_every_recommended_package_of_ours_is_known(self) -> None:
        """What packages/ builds and CaramOS's packages recommend. fastfetch is an app of somebody else, built for noble."""
        folder = Path(__file__).resolve().parents[2]
        lines = [line for path in (folder / "caramos-desktop/debian").glob("*.d/*.recommends")
                 for line in path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
        names = {re.match(r"[a-z0-9.+-]+", line)[0] for line in lines}
        self.assertLessEqual({"hw-probe", "fastfetch", "earlyoom"}, names)
        self.assertEqual({name for name in names if not install.is_app(name)},
                         {name for name in names if (folder / name).is_dir()} - {"fastfetch"})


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

    def test_list_of_what_was_there_stays_the_first(self) -> None:
        """By the time of the new journal fcitx5 has come."""
        computer = self.broken(fail=9)
        with unittest.mock.patch.dict(os.environ, computer.environment):
            (computer.root / "var/lib/caramos/converting").rename(computer.base / "broken")
            install.begin(computer.view, NAMES, "cinnamon", computer.root)
        (computer.base / "broken").replace(computer.root / "var/lib/caramos/converting")
        computer.packages({"mint-info-cinnamon": INSTALLED, "cinnamon": INSTALLED, "fcitx5": INSTALLED})
        with self.assertLogs("caramos_convert") as log:
            self.assertEqual(computer.convert(), "undone")
        self.assertEqual([line for line in log.output if " stay" in line],
                         ["INFO:caramos_convert:these packages came and stay: fcitx5"])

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

    def check(self, plan: dict | None = None, **how: object) -> set[str]:
        def computer() -> Computer:
            made = self.computer(**how)
            made.plan(**plan or {})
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

    def test_app_that_fails_for_good(self) -> None:
        for state in ("", LeftOutTests.BROKEN):
            points = self.check(plan={"bad": {"vlc": state}})
            self.assertLessEqual({"before-repair", "journal", "marked-manual"}, points)
            self.assertEqual("before-removal" in points, bool(state))


@functools.cache
def real_package(name: str, version: str, depends: str = "", **scripts: str) -> Path:
    """One with the files of CaramOS's own that count here."""
    files = {path: f"{text}of {version}\n" for path, text in FILES.get(name, {}).items()}
    files |= {f"/etc/{name}.conf": "x\n"}
    scripts = {script: f"#!/bin/sh\nset -e\n{text}" for script, text in scripts.items()}
    # A folder for each: with one for all, a test would change the package of another that differs only in its scripts.
    return make_deb(Path(tempfile.mkdtemp(dir=workshop())), name, files, version=version, depends=depends, **scripts)


class RealCase(unittest.TestCase):
    """A Mint for the real apt and dpkg, one for each class."""

    NAMES = ["caramos-desktop-cinnamon", "vlc"]

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("fakeroot", "apt-get", "apt-mark")
        cuts.quiet(cls.addClassCleanup)
        cls.tmp = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="caramos-convert-real-")))
        cls.machine = machine = Machine(cls.tmp).with_caramos()
        cls.root = machine.root
        machine.installed("mint-info-cinnamon")
        # The one who runs the tests, so that its home belongs to it (homes.py looks).
        machine.write("/etc/passwd", f"lan:x:{ACCOUNT}:{ACCOUNT}:Lan:/home/lan:/bin/bash\n")
        (cls.root / "home/lan").mkdir(parents=True)
        cls.programs()
        helper = Path(__file__).resolve().parents[2] / "caramos-ota/usr/lib/caramos-ota/caramos-package-helper"
        seed = f'{sys.executable} -IB {helper} seed --root "$DPKG_ROOT"\n'
        ppa = machine.repositories[PPA]
        ppa.add(OTA, "1.7.0", recommends="earlyoom", deb=real_package(OTA, "1.7.0"))
        ppa.add(COMMON, "1.7.0", depends="caramos-ota (>= 1.7.0~), dconf-cli",
                deb=real_package(COMMON, "1.7.0", "caramos-ota (>= 1.7.0~), dconf-cli", postinst=seed))
        ppa.publish()

    @classmethod
    def programs(cls) -> None:
        """dpkg asks for root. On some computers a process may open a million files, and fakeroot looks at each. The tests
        read what dpkg says up to the end, so that call waits for everything dpkg has started (harness.UNDER_FAKEROOT)."""
        folder = cls.tmp / "bin"
        folder.mkdir()
        for name, how, options in (("apt-get", "exec fakeroot", ""),
                                   ("dpkg", UNDER_FAKEROOT, "--force-not-root --force-script-chrootless --path-include='*'")):
            program = folder / name
            program.write_text(f'#!/bin/sh\nulimit -n 1024\n{how} /usr/bin/{name} {options} "$@"\n', encoding="utf-8")
            program.chmod(0o755)
        cls.enterClassContext(unittest.mock.patch.dict(os.environ, {"PATH": f"{folder}:{PATH}", "TMPDIR": str(cls.tmp)}))

    @classmethod
    def begin(cls) -> journal.Journal:
        """Everything is in the cache, and there is no network any more."""
        cls.view = cls.machine.view()
        cls.view.prepare(release="22.3")
        cls.view.update()
        cls.names = cls.NAMES
        cls.view.fetch(cls.names, lambda done, whole: None)
        shutil.rmtree(cls.machine.net)
        return install.begin(cls.view, cls.names, "cinnamon", cls.root)

    @classmethod
    def states(cls) -> dict[str, str]:
        return {name: state for name, (_, state) in cls.machine.view().states().items()}

    @classmethod
    def automatic(cls) -> set[str]:
        """What apt's autoremove may take away when nobody needs it."""
        marks = (cls.root / "var/lib/apt/extended_states").read_text(encoding="utf-8")
        return {stanza.split("\n")[0].partition(": ")[2] for stanza in marks.split("\n\n") if "Auto-Installed: 1" in stanza}


class RealProgramsTests(RealCase):
    """One conversion with the real apt and dpkg, of a Mint that had CaramOS 1.x once: caramos-ota was removed and not
    purged, and left its ledger. Each test looks at another part of what came out."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        machine = cls.machine
        cls.dpkg("--install", str(real_package(OTA, "1.5.4.12")))
        cls.dpkg("--remove", OTA)
        assert cls.states()[OTA] == "config-files"
        # As caramos-ota 1.x writes it: no `seeded`.
        cls.ledger = '{"schema": 1, "applied_migrations": [{"id": "20261120100500", "applied_at": "x", "source": "ota"}]}\n'
        machine.write(LEDGER, cls.ledger)
        machine.write(RELEASE, "CARAMOS_VERSION=1.5.4.12\n")
        for path, text in PERSONS.items():
            machine.write(path, text)
        cls.bar: list[int] = []
        made = cls.begin()
        cls.result = install.stage_caramos(cls.view, made, cls.root, lambda done, whole: cls.bar.append(done))
        cls.after = cls.states()
        cls.marks = cls.automatic()

    @classmethod
    def dpkg(cls, *args: str) -> None:
        subprocess.run(["dpkg", f"--root={cls.root}", *args], check=True, capture_output=True)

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
        """What is marked automatic: caramos-settings-common needs dconf-cli, and only the desktop package the typing."""
        self.assertEqual(self.marks, {"dconf-cli"})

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


class RealFailureTests(RealCase):
    """Three things that the stand-in only says of the real apt."""

    def test_refused_desktop_then_a_program_that_fails(self) -> None:
        """First only the desktop package refuses: an autoremove leaves CaramOS's other packages alone meanwhile. Then all
        goes well but for the program that the person has set for the time after every install."""
        ppa, desktop = self.machine.repositories[PPA], "caramos-desktop-cinnamon"
        depends = re.search(r"^Depends: (.*)$", ppa.stanzas[desktop, "1.7.0"], re.MULTILINE)[1]
        ppa.add(desktop, "1.7.0", depends=depends,
                deb=real_package(desktop, "1.7.0", depends, preinst='test ! -e "$DPKG_ROOT/refuse"\n'))
        ppa.publish()
        made = self.begin()
        refuse = self.machine.write("/refuse", "")
        self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "half")
        self.assertNotIn(self.states().get(desktop), ("installed", "unpacked", "half-configured"))
        self.assertEqual({name: self.states()[name] for name in by_name()}, dict.fromkeys(by_name(), "installed"))
        self.assertEqual(self.automatic(), {"dconf-cli", "fcitx5", "fcitx5-lotus"})
        refuse.unlink()
        self.machine.write("/etc/apt/apt.conf.d/98person", 'DPkg::Post-Invoke { "echo x >> $PERSON; false"; };\n')
        ran = self.tmp / "ran"
        with unittest.mock.patch.dict(os.environ, PERSON=str(ran)):
            self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "converted")
        # Once: there was no second try.
        self.assertEqual(ran.read_text(encoding="utf-8"), "x\n")
        self.assertEqual(set(self.states().values()), {"installed"})
        # The power went out right after dpkg had put a configuration file in its place. Where its checksum belongs there is
        # still the word that dpkg writes when it unpacks, and it stays there also after `dpkg --configure -a`: --verify
        # names the file for ever, and a later version of it would never be taken over.
        status = self.root / "var/lib/dpkg/status"
        for path, named in ((PPA_SOURCE, [PPA_SOURCE]), (f"/etc/{COMMON}.conf", [])):
            with self.subTest(path=path):
                text, times = re.subn(f"^ {re.escape(path)} .*$", f" {path} newconffile", status.read_text(encoding="utf-8"),
                                      flags=re.MULTILINE)
                self.assertEqual(times, 1)
                status.write_text(text, encoding="utf-8")
                self.assertEqual(install.changed_files(self.root), named)
                self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "converted")
                self.assertEqual(install.changed_files(self.root), [])
                self.assertEqual(status.read_text(encoding="utf-8").count("newconffile"), 0)


class RealNeededTests(RealCase):
    def test_what_caramos_needs_is_not_taken_out(self) -> None:
        """An app and fcitx5, which the desktop package depends on, stop in the middle. apt itself says that CaramOS cannot
        be without the second one."""
        ubuntu = self.machine.repositories[UBUNTU]
        for name in ("fcitx5", "vlc"):
            ubuntu.add(name, "2", deb=real_package(name, "2", postinst="exit 3\n"))
        ubuntu.publish()
        made = self.begin()
        with self.assertLogs("caramos_convert") as log:
            self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "half")
        states = self.states()
        self.assertEqual((states["fcitx5"], states["vlc"]), ("half-configured", "half-configured"))
        self.assertEqual((made.names, made.left_out), (self.names, {}))
        self.assertIn("CaramOS cannot be without", "\n".join(log.output))


class RealLeftOutTests(RealCase):
    """What the real apt and dpkg do about apps that cannot be installed."""

    @classmethod
    def app(cls, name: str, depends: str = "", **scripts: str) -> None:
        ubuntu = cls.machine.repositories[UBUNTU]
        ubuntu.add(name, "2", depends=depends, deb=real_package(name, "2", depends, **scripts))

    def test_without_the_apps(self) -> None:
        """One whose postinst fails, one whose preinst refuses, one that needs a package whose postinst fails, and one that is
        well."""
        # An apt that it starts itself never gets the lock, and that is no reason to try again.
        self.app("hw-probe", postinst='echo "E: Could not get lock /x. It is held by process 7 (apt-get)" >&2\nexit 3\n')
        self.app("fastfetch", preinst="exit 4\n")
        self.app("libcopyq", postinst="exit 5\n")
        self.app("copyq", "libcopyq")
        self.app("pst-utils")
        self.machine.repositories[UBUNTU].publish()
        apps = ["hw-probe", "fastfetch", "copyq", "pst-utils"]
        with unittest.mock.patch.object(type(self), "NAMES", ["caramos-desktop-cinnamon", *apps]):
            made = self.begin()
        before = {name for name, state in self.states().items() if state == "installed"}
        with self.assertLogs("caramos_convert") as log:
            self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "converted")
        states = self.states()
        self.assertLessEqual(set(states.values()), {"installed", "config-files"})
        there = {name for name, state in states.items() if state == "installed"}
        self.assertLessEqual({*before, *BRINGS, "caramos-desktop-cinnamon", "fcitx5-lotus", "pst-utils"}, there)
        self.assertFalse(there & {"hw-probe", "fastfetch", "copyq", "libcopyq"})
        self.assertEqual(self.view.check(), "")
        self.assertEqual(journal.read(self.root), made)
        self.assertEqual(made.names, ["caramos-desktop-cinnamon", "pst-utils"])
        self.assertEqual(list(made.left_out), ["hw-probe", "fastfetch", "copyq"])
        # In the words of dpkg 1.22 or of 1.23.
        self.assertRegex(made.left_out["hw-probe"],
                         "hw-probe package (post-installation|postinst maintainer) script subprocess .* exit status 3")
        self.assertRegex(made.left_out["fastfetch"],
                         "fastfetch package (pre-installation|preinst maintainer) script subprocess .* exit status 4")
        self.assertRegex(made.left_out["copyq"], "libcopyq package (post-installation|postinst maintainer) script")
        lines = [record.getMessage() for record in log.records if " is left out: " in record.getMessage()]
        self.assertEqual(lines, [f"{name} is left out: {why}" for name, why in made.left_out.items()])
        self.assertNotIn("\n", "".join(lines))
        self.assertFalse({*by_name(), "caramos-desktop-cinnamon"} & self.automatic())


class RealBusyComputerTests(RealCase):
    """What dpkg says on a computer that is so busy that apt gets no time meanwhile (GitHub, 24/12/2026)."""

    # Holds apt until dpkg has ended, and fills more than apt reads of a terminal in one go (1024 bytes).
    LATE_APT = """\
read -r _ _ _ apt _ < "/proc/$PPID/stat"
kill -STOP "$apt"
( tries=0
  while [ "$tries" -lt 600 ] && read -r _ _ state _ < "/proc/$PPID/stat" && [ "$state" != Z ]; do
      sleep 0.05; tries=$((tries + 1))
  done
  kill -CONT "$apt" ) > /dev/null 2>&1 < /dev/null &
i=0; while [ "$i" -lt 70 ]; do
    # Another program of the computer, such as needrestart's hook on GitHub, that writes there without an end of its line.
    [ "$i" != 7 ] || printf 'somebody else: '
    echo "a line of the script that is fifty letters long, $i"; i=$((i + 1))
done
exit 3
"""

    def test_the_reason_is_dpkgs(self) -> None:
        """apt gives dpkg a terminal of its own, unless it is told not to, and closes it as soon as dpkg has ended, whatever is
        still in it. The end of what dpkg says was lost then, and with it the only lines that say why. With the bar and without
        it: apt closes the descriptor of its status for dpkg, which without a terminal must never be the one that dpkg writes to."""
        ubuntu = self.machine.repositories[UBUNTU]
        ubuntu.add("vlc", "2", deb=real_package("vlc", "2", postinst=self.LATE_APT))
        ubuntu.publish()
        self.begin()
        for bar in (None, lambda percent: None):
            with self.subTest(bar=bar is not None):
                with self.assertLogs("caramos_convert") as log:
                    why = install.why_not(self.view, ["vlc"], bar=bar)
                # dpkg of Ubuntu 24.04, and of 26.04.
                self.assertIn(why, ("installed vlc package post-installation script subprocess returned error exit status 3",
                                    "old vlc package postinst maintainer script subprocess failed with exit status 3"))
                said, place = "\n".join(log.output), 0
                order = ["Setting up vlc (2) ...",
                         *(f"a line of the script that is fifty letters long, {number}" for number in range(70)),
                         "dpkg: error processing package vlc (--configure):", why, "Errors were encountered while processing:"]
                # Nothing is lost and all is in its order; what somebody else writes in between does not matter.
                for line in order:
                    found = re.compile(re.escape(line) + r"(?!\d)").search(said, place)
                    self.assertIsNotNone(found, f"not there, or not in its place: {line}\n{said}")
                    place = found.end()
                    if line.startswith("a line of the script"):
                        self.assertIsNone(found.re.search(said, place), f"twice: {line}")


class RealHookTests(RealCase):
    def test_a_hook_that_outlives_dpkg_is_waited_for(self) -> None:
        """Every RealCase calls dpkg itself and reads what it says. A status-logger of the computer that runs the tests,
        such as needrestart's on GitHub's runners, goes on after dpkg; what it starts after fakeroot has ended its server
        waits for ever, and with it the test (test_whole.HostHookTests). Here is a hook that is always late."""
        late = self.tmp / "late"
        (self.tmp / ".dpkg.cfg").write_text(
            "status-logger=exec python3 -c 'import sys, time, os; sys.stdin.buffer.read(); time.sleep(1); "
            f'os.execv("/bin/sh", ["sh", "-c", "touch {late}"])\'\n', encoding="utf-8")
        # A session of its own: whoever is left over goes with it.
        with subprocess.Popen(["dpkg", f"--root={self.root}", "--configure", "-a"], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env={**os.environ, "HOME": str(self.tmp)}, start_new_session=True) as dpkg:
            try:
                said = dpkg.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                self.fail("the call does not end")
            finally:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(dpkg.pid, signal.SIGKILL)
        self.assertEqual((dpkg.returncode, late.exists()), (0, True), said)


class RealPersonsProgramTests(RealCase):
    """Nothing of the person's is taken out, with the real apt and dpkg."""

    def test_program_from_between_two_tries(self) -> None:
        """A package of the person's stopped in the middle after the list was made. First vlc's file is missing beside it, so
        that nothing of CaramOS comes at all, then all is well but for that package."""
        made = self.begin()
        archive, = (self.view.work / "archives").glob("vlc_*.deb")
        data = archive.read_bytes()
        archive.unlink()
        kernel = real_package("linux-image-new", "6", postinst="exit 3\n")
        subprocess.run(["dpkg", f"--root={self.root}", "--install", str(kernel)], check=False, capture_output=True)
        self.assertEqual(self.states()["linux-image-new"], "half-configured")
        self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "undone")
        self.assertEqual((self.states()["linux-image-new"], made.names), ("half-configured", self.names))
        archive.write_bytes(data)
        made = install.begin(self.view, self.names, "cinnamon", self.root)
        self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "half")
        states = self.states()
        self.assertEqual((states.pop("linux-image-new"), set(states.values())), ("half-configured", {"installed"}))
        self.assertEqual((made.names, made.left_out), (self.names, {}))


class RealOlderAppTests(RealCase):
    def test_app_that_was_there(self) -> None:
        """vlc was there in version 1, the postinst of 2 fails, and the list of what was there is empty after a cut."""
        old = real_package("vlc", "1")
        subprocess.run(["dpkg", f"--root={self.root}", "--install", str(old)], check=True, capture_output=True)
        ubuntu = self.machine.repositories[UBUNTU]
        ubuntu.add("vlc", "2", deb=real_package("vlc", "2", postinst="exit 3\n"))
        ubuntu.publish()
        made = self.begin()
        self.assertNotIn("vlc", install._names_to_come(self.view))
        self.assertIn("fcitx5", install._names_to_come(self.view))
        (self.view.work / install.BEFORE).write_text("", encoding="utf-8")
        self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "half")
        self.assertEqual((self.states()["vlc"], made.left_out), ("half-configured", {}))


class RealCutRemovalTests(RealCase):
    def test_cut_inside_the_removal(self) -> None:
        """The power goes while dpkg removes the app: its postrm kills dpkg, once."""
        mark, ubuntu = self.tmp / "once", self.machine.repositories[UBUNTU]
        ubuntu.add("vlc", "2", deb=real_package("vlc", "2", postinst="exit 3\n", postrm=(
            f'test -e "{mark}" || {{ touch "{mark}"; kill -9 $PPID; }}\n')))
        ubuntu.publish()
        made = self.begin()
        self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "half")
        self.assertTrue(mark.exists())
        self.assertEqual((self.states()["vlc"], made.names), ("half-installed", self.names))
        self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "converted")
        self.assertEqual((self.states()["vlc"], list(made.left_out), self.view.check()), ("config-files", ["vlc"], ""))


class RealPassingTests(RealCase):
    def test_file_that_is_empty_after_a_cut(self) -> None:
        """And no network at this start. The app is well, and comes when its file is there again."""
        made = self.begin()
        archive, = (self.view.work / "archives").glob("vlc_*.deb")
        data = archive.read_bytes()
        archive.write_bytes(b"")
        self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "half")
        self.assertEqual(journal.read(self.root), made)
        self.assertEqual((made.names, made.left_out, self.states().get("vlc")), (self.names, {}, None))
        archive.write_bytes(data)
        self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "converted")
        self.assertEqual((self.states()["vlc"], made.left_out), ("installed", {}))


class RealLockTests(RealCase):
    """Somebody else has dpkg's lock and keeps it. The ten minutes are one second here."""

    HOLDER = ("import fcntl, sys, time\nfile = open(sys.argv[1], 'w')\nfcntl.lockf(file, fcntl.LOCK_EX)\n"
              "print('held', flush=True)\ntime.sleep(300)\n")

    def waits(self, made: journal.Journal, point: str, time: int) -> tuple[str, int]:
        """The stage, with the lock taken when it comes to this point for the so-and-so-many-th time: its result, and how
        often somebody waited in vain."""
        come, real = [], cut.point

        def at(name: str, root: Path) -> None:
            come.append(name)
            if name == point and come.count(name) == time:
                holder = subprocess.Popen([sys.executable, "-c", self.HOLDER, str(self.root / locks.DPKG_LOCK)],
                                          stdout=subprocess.PIPE)
                holders.append(holder)
                self.assertEqual(holder.stdout.readline(), b"held\n")
            real(name, root)

        holders: list[subprocess.Popen] = []
        try:
            with (unittest.mock.patch.object(cut, "point", at), self.assertLogs("caramos_convert") as log,
                  unittest.mock.patch.object(view, "CONFIG", view.CONFIG.replace('Timeout "600"', 'Timeout "1"')),
                  unittest.mock.patch.object(locks.dpkg, "__defaults__", (1,))):
                result = install.stage_caramos(self.view, made, self.root, lambda done, whole: None)
            self.assertTrue(holders, come)
        finally:
            for holder in holders:
                holder.kill()
                holder.communicate()
        return result, sum(bool(locks.HELD.search(record.getMessage())) for record in log.records)

    def test_the_waits_do_not_add_up(self) -> None:
        """At a start of the computer nobody can log in meanwhile. When the app is tried by itself, when the repair begins,
        and from the first moment on; and the app is not left out for that."""
        ubuntu = self.machine.repositories[UBUNTU]
        ubuntu.add("vlc", "2", deb=real_package("vlc", "2", postinst='test ! -e "$DPKG_ROOT/refuse"\n'))
        ubuntu.publish()
        refuse = self.machine.write("/refuse", "")
        made = self.begin()
        self.assertEqual(self.waits(made, "before-apt", 1), ("undone", 1))
        made = install.begin(self.view, self.names, "cinnamon", self.root)
        self.assertEqual(self.waits(made, "before-apt", 3), ("half", 1))
        self.assertEqual((made.names, made.left_out), (self.names, {}))
        # Once for the repair, and once for the next install, which begins ten minutes later.
        self.assertEqual(self.waits(made, "before-repair", 1), ("half", 2))
        self.assertEqual((made.names, made.left_out), (self.names, {}))
        refuse.unlink()
        self.assertEqual(install.stage_caramos(self.view, made, self.root, lambda done, whole: None), "converted")
        self.assertEqual(self.states()["vlc"], "installed")


if __name__ == "__main__":
    unittest.main()
