"""A Linux Mint 22, 22.1 or 22.2 goes to 22.3 first (design 4.6; TC-CONV-03): the plan against the real apt and Mint's own
data, the stage against the stand-ins of engines.py with a cut at every point, and once with the real apt and dpkg."""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import unittest
import unittest.mock
from collections.abc import Callable
from pathlib import Path

import cuts
import machines
from aptrepo import MINT, OFFICIAL, OLD_MINT, OLDER, UBUNTU, UPGRADE_INFO, Machine, upgrade_data, workshop
from computer import OTA
from engines import CONVERTED, DESKTOP, OlderMint
from fakepkg import make_deb
from test_install import RealCase

from caramos_convert import checks, install, journal, mint_upgrade, support
from caramos_convert.checks import Problem
from caramos_convert.journal import temporary
from caramos_convert.mint_upgrade import MintUpgrade, MintUpgradeError
from caramos_convert.view import View, ViewError

TARGET = ("22.3", "zena")
ADDITIONS = ("xapp-ora-thumbnailer", "power-profiles-daemon", "mint-backgrounds-wallpapers", "captain", "fingwit")
LIST = f"/etc/apt/sources.list.d/{OFFICIAL}"
ASIDE = f"/var/lib/caramos/before-caramos/apt-mint/{OFFICIAL}"


class PlanCase(unittest.TestCase):
    release = "22.1"

    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-mint-")
        self.addCleanup(folder.cleanup)
        self.enterContext(unittest.mock.patch.object(checks, "_file_system", lambda _: (1, 10**12)))
        self.machine = Machine(Path(folder.name)).with_caramos().with_older_mint(self.release)
        self.view = self.machine.view()
        self.mint, self.ubuntu = self.machine.repositories[MINT], self.machine.repositories[UBUNTU]

    def plan(self, codename: str = "") -> MintUpgrade:
        self.machine.publish()
        mint_upgrade.use(self.view, None)
        self.view.prepare(release=self.release)
        self.view.update()
        return mint_upgrade.plan(self.view, codename or support.release(self.machine.root)[1])

    def look(self) -> tuple[checks.Offer, list[str]]:
        self.machine.publish()
        return checks.look(self.view, "cinnamon", *support.release(self.machine.root), timeshift="off")

    def problems(self) -> list[tuple[str, str]]:
        return [(problem.code, problem.detail) for problem in self.look()[0].problems]


class DataTests(PlanCase):
    """What Mint's package says."""

    def data(self, sources: str, target: str = "zena") -> None:
        for repository in (self.machine.repositories[OLD_MINT], self.mint):
            repository.add("mint-upgrade-info", "1.3.0", deb=upgrade_data(sources, target))

    def test_data_leads_to_zena(self) -> None:
        """The files of 1.3.0 as Mint has them, whose folders `xia` and `zara` are links."""
        text = (UPGRADE_INFO / OFFICIAL).read_text(encoding="utf-8")
        self.data(text)
        for codename in ("wilma", "xia", "zara"):
            # apt does not trust the servers of this list here, so it has none of the additions.
            with unittest.mock.patch.object(mint_upgrade, "_bearable", lambda _view, _upgrades, names, _may_go: names):
                made = self.plan(codename)
            self.assertEqual((made.codename, made.additions, made.sources), (codename, ADDITIONS, text))
        self.assertIn("deb http://packages.linuxmint.com zena main upstream import backport", text)
        self.assertEqual((self.view.sources / OFFICIAL).read_text(encoding="utf-8"), text)

    def test_nothing_is_installed(self) -> None:
        self.view.prepare(release="22.1")
        before = self.machine.snapshot()
        self.plan()
        self.assertEqual(self.machine.snapshot(), before)

    def test_older_data_stops(self) -> None:
        """1.2.9 leads to 22.2: the mirror of this computer has no 22.3 yet, and there are others. Everything else is said
        with it."""
        self.data("deb http://packages.linuxmint.com zara main\n", target="zara")
        with self.assertRaises(MintUpgradeError) as error:
            self.plan()
        self.assertEqual(error.exception.code, "mint-mirror")
        self.machine.write("/sys/class/power_supply/BAT0/type", "Battery")
        self.machine.write("/sys/class/power_supply/BAT0/status", "Discharging")
        self.machine.write("/sys/class/power_supply/BAT0/capacity", "9")
        offer, names = self.look()
        self.assertEqual(offer.problems, (Problem("mint-mirror", "", True), Problem("battery", "9", False)))
        self.assertEqual((names, offer.upgrade_first), ([], True))

    def test_release_that_the_data_does_not_know(self) -> None:
        """The data of the time before that release, such as 1.2.9 on a 22.2."""
        with self.assertRaises(MintUpgradeError) as error:
            self.plan("zoe")
        self.assertEqual(error.exception.code, "mint-mirror")

    def test_data_of_a_newer_mint(self) -> None:
        """No other mirror helps there."""
        self.data("deb http://packages.linuxmint.com zoe main\n", target="zoe")
        self.assertEqual(self.problems(), [("mint-target", "")])

    def test_packages_that_are_behind(self) -> None:
        """The data is new, and the packages on the servers of Mint's new list are not, which no choice of a mirror
        changes. The upgrade would end where it began."""
        for name in OLDER:
            del self.mint.stanzas[name, OLDER[name][1]]
        self.assertEqual(self.problems(), [("mint-target", "")])

    def test_no_data(self) -> None:
        for repository in (self.machine.repositories[OLD_MINT], self.mint):
            del repository.stanzas["mint-upgrade-info", "1.3.0"]
        (code, words), = self.problems()
        self.assertEqual(code, "solver")
        self.assertIn("mint-upgrade-info", words)

    def test_lists_of_both_releases_stay(self) -> None:
        """So the next look asks the servers only for what is new."""
        self.plan()
        names = {path.name for path in (self.view.work / "lists").glob("*_Packages")}
        for codename in ("xia", "zena"):
            self.assertIn(f"packages.linuxmint.com_dists_{codename}_main_binary-amd64_Packages", names)

    def test_new_plan_when_the_lists_are_aside(self) -> None:
        """Only the journal knew it, and that one cannot be read."""
        self.machine.publish()
        self.view.release = "22.1"
        place, aside = self.machine.root / LIST[1:], self.machine.root / ASIDE[1:]
        old = place.read_text(encoding="utf-8")
        aside.parent.mkdir(parents=True)
        place.rename(aside)
        made = journal.Journal("", "caramos", "", [], starts=2)
        with unittest.mock.patch.object(install, "repair"):
            mint_upgrade.again(self.view, made, self.machine.root)
        self.assertEqual(place.read_text(encoding="utf-8"), old)
        self.assertEqual((made.stage, made.edition, made.names[0], made.upgrade["codename"], made.starts),
                         ("mint", "cinnamon", DESKTOP, "xia", 2))
        self.assertEqual(made.upgrade["before"], "")
        self.assertIn(journal.Move(LIST, f"{ASIDE[len('/var/lib/caramos/'):]}.2", "mint"), made.moves)

    def test_no_new_journal_is_an_error(self) -> None:
        self.machine.publish()
        self.view.release = "22.1"
        made = journal.Journal("", "caramos", "", [])
        with (unittest.mock.patch.object(install, "repair"),
              unittest.mock.patch.object(install, "begin", side_effect=OSError(28, "No space left on device")),
              self.assertRaises(ViewError)):
            mint_upgrade.again(self.view, made, self.machine.root)
        self.assertEqual((made.names, journal.read(self.machine.root)), ([], None))

    def test_nothing_of_a_plan_that_failed_stays(self) -> None:
        """Half a plan in the view would pass for a whole one."""
        for name in ("_ask_apt", "_fingerprint"):
            with self.subTest(name=name), unittest.mock.patch.object(mint_upgrade, name, side_effect=ViewError("no")):
                self.assertEqual(self.problems(), [("solver", "no")])
                self.assertEqual((self.view.upgrade, self.view.allowed_removals), (None, ()))

    def test_second_file_with_mints_repository(self) -> None:
        """Mint's upgrade changes only its own list. The log says which file still has the old release."""
        self.machine.source("copy.list", f"deb [trusted=yes] {MINT} xia main\n")
        self.machine.source("off.list", f"#deb {MINT} xia main\n")
        with self.assertLogs("caramos_convert", "WARNING") as log:
            self.assertEqual(self.problems(), [])
        said = [line for line in log.output if "xia" in line]
        self.assertEqual(len(said), 1, log.output)
        self.assertIn("copy.list", said[0])

    def test_no_network(self) -> None:
        shutil.rmtree(self.machine.net)
        self.assertEqual(checks.look(self.view, "cinnamon", "22.1", "xia", timeshift="off")[0].problems,
                         (Problem("offline", "", True),))

    def test_mints_server_is_gone(self) -> None:
        self.look()
        self.machine.server_gone(MINT)
        self.assertEqual([(problem.code, problem.detail) for problem in
                          checks.look(self.view, "cinnamon", "22.1", "xia", timeshift="off")[0].problems], [("source", MINT)])

    def test_old_mirror_that_is_gone(self) -> None:
        """The new list has other servers, and Mint's data came from a second source."""
        self.machine.source(OFFICIAL, "deb http://mirror.example.org/linuxmint xia main\n")
        self.machine.source("more.list", f"deb [trusted=yes] {MINT} xia main\ndeb [trusted=yes] {UBUNTU} noble main\n")
        offer, names = self.look()
        self.assertEqual((offer.problems, names[0]), ((), DESKTOP))


class ChoiceTests(PlanCase):
    """Which packages come and go."""

    def test_filter_is_mints(self) -> None:
        self.machine.with_older_mint(romeo=True)
        self.view = self.machine.view()
        for name in ("nemo", "sticky", "linux-headers-mint", "linux-kernel-generic", "bcmwl-kernel-source", "vlc"):
            self.machine.installed(name)
        self.mint.add("nemo", "2")
        self.mint.add("sticky", "2", component="romeo")
        self.mint.add("linux-headers-mint", "2", fields="Source: linux-kernel (6.14)\n")
        self.mint.add("linux-kernel-generic", "2")
        self.mint.add("bcmwl-kernel-source", "2", fields="Source: bcmwl\n")
        self.mint.add("not-here", "2")
        self.ubuntu.add("vlc", "2")
        self.assertEqual(sorted(self.plan().upgrades), sorted([*OLDER, "nemo"]))

    def test_filter_needs_mints_packages(self) -> None:
        """What Mint's new package needs of Ubuntu comes with it, and has no name of its own in the plan."""
        self.machine.installed("libreoffice")
        self.ubuntu.add("libreoffice", "2")
        self.ubuntu.add("libnew")
        self.mint.add("cinnamon", "6.6.9+zena", depends="libnew, libreoffice (>= 2)")
        made = self.plan()
        self.assertEqual(sorted(made.upgrades), sorted(OLDER))
        simulation = self.view.simulate(made.names)
        self.assertIn("libnew", simulation.installs)
        self.assertIn("libreoffice", simulation.upgrades)

    def test_held_package_of_mint(self) -> None:
        """One that makes the release stops, by its name. Every other one stays as it is."""
        self.machine.installed("nemo", status="hold ok installed")
        self.mint.add("nemo", "2")
        made = self.plan()
        self.assertNotIn("nemo", made.upgrades)
        self.assertEqual(self.problems(), [])
        for name, (before, _) in OLDER.items():
            before = before or machines.BASE_FILES["22.1"]
            with self.subTest(name=name):
                self.machine.installed(name, before, status="hold ok installed")
                self.assertEqual(self.problems(), [("held", name)])
                self.machine.installed(name, before)

    def test_removals_only_mints(self) -> None:
        for name in ("synaptic", "gdebi", "person"):
            self.machine.installed(name)
        self.machine.installed("apturl", status="deinstall ok config-files")
        offer, names = self.look()
        self.assertEqual((offer.problems, offer.removes), ((), ("gdebi", "synaptic")))
        self.assertEqual(self.view.upgrade.removals, ("synaptic", "gdebi"))
        # One of the person that the new Cinnamon does not bear is still a reason to stop.
        self.mint.add("cinnamon", "6.6.9+zena", fields="Conflicts: person\n")
        self.assertEqual(self.problems(), [("removes", "person")])

    def test_removal_that_a_program_needs(self) -> None:
        """Mint's program would take the person's one along, without a word."""
        self.machine.installed("gdebi-core")
        self.machine.installed("gdebi", depends="gdebi-core")
        self.machine.installed("synaptic")
        self.machine.installed("person", depends="synaptic | gdebi")
        self.assertEqual(self.plan().removals, ("synaptic",))
        self.machine.installed("person", depends="gdebi-core")
        self.assertEqual(self.plan().removals, ("synaptic", "gdebi"))

    def test_held_removal_stays(self) -> None:
        self.machine.installed("synaptic", status="hold ok installed")
        self.assertEqual(self.plan().removals, ())
        self.assertEqual(self.problems(), [])

    def test_older_part_of_a_new_package(self) -> None:
        """libcscreensaver0 of 22: the new cinnamon-screensaver breaks it. It is on no list of Mint's, and Mint's upgrade
        takes it away. Another program that a package of Mint's breaks is the person's."""
        for name in ("cinnamon-screensaver", "libcscreensaver0"):
            self.machine.installed(name, "6.2", fields="Source: cinnamon-screensaver\n")
        self.machine.installed("old-lock", fields="Source: person\n")
        self.mint.add("cinnamon-screensaver", "6.6", fields="Breaks: libcscreensaver0 (<< 6.6)\n")
        offer, _ = self.look()
        self.assertEqual((offer.problems, offer.removes), ((), ("libcscreensaver0",)))
        self.assertEqual((self.view.upgrade.replaced, self.view.upgrade.removals), (("libcscreensaver0",), ()))
        self.assertEqual(self.view.allowed_removals, ("libcscreensaver0",))
        self.mint.add("cinnamon-screensaver", "6.6", fields="Breaks: libcscreensaver0 (<< 6.6), old-lock\n")
        self.assertEqual(self.problems(), [("removes", "old-lock")])

    def test_addition_that_a_program_does_not_bear(self) -> None:
        """Ubuntu's power-profiles-daemon conflicts with tlp, which many people have on a laptop. It is an extra of Mint's
        and no reason to take tlp away, or to refuse this computer."""
        self.mint.add("power-profiles-daemon", fields="Conflicts: laptop-mode-tools, tlp\n")
        self.assertEqual(self.plan().additions, ADDITIONS)
        self.machine.installed("tlp")
        with self.assertLogs("caramos_convert", "WARNING") as log:
            offer, names = self.look()
            self.assertEqual((offer.problems, offer.removes, names[0]), ((), (), DESKTOP))
        self.assertEqual(self.view.upgrade.additions, tuple(name for name in ADDITIONS if name != "power-profiles-daemon"))
        self.assertNotIn("power-profiles-daemon", offer.adds)
        self.assertIn("power-profiles-daemon", "".join(log.output))

    def test_addition_that_cannot_come(self) -> None:
        self.mint.add("fingwit", depends="nothere")
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.view.upgrade.additions, ADDITIONS[:-1])

    def test_addition_in_place_of_what_goes_anyway(self) -> None:
        """Of Mint's list. And what the upgrades themselves take away is no fault of an addition: that is a reason to stop,
        and the plan is whole."""
        self.machine.installed("gdebi")
        self.machine.installed("person")
        self.mint.add("captain", fields="Conflicts: gdebi\n")
        self.assertEqual((self.plan().additions, self.plan().removals), (ADDITIONS, ("gdebi",)))
        self.mint.add("cinnamon", "6.6.9+zena", fields="Conflicts: person\n")
        self.assertEqual(self.problems(), [("removes", "gdebi person")])
        self.assertEqual(self.view.upgrade.additions, ADDITIONS)

    def test_offer_has_both(self) -> None:
        """Mint's upgrade and CaramOS, in the offer and in one question to apt."""
        self.machine.installed("gdebi")
        with unittest.mock.patch.object(View, "simulate", autospec=True, side_effect=View.simulate) as simulate:
            offer, names = self.look()
        self.assertEqual((offer.release, offer.upgrade_first, offer.problems), ("22.1", True, ()))
        # Not one question for each name: what Mint's upgrade takes away is no reason to leave a name out.
        self.assertEqual(len([call for call in simulate.call_args_list if DESKTOP in call.args[1]]), 1)
        self.assertLessEqual({DESKTOP, "fcitx5-lotus", "vlc", *ADDITIONS}, set(offer.adds))
        self.assertEqual(names, [DESKTOP, "vlc", "copyq", "earlyoom"])
        self.assertEqual(sorted(self.view.ahead), sorted([*OLDER, *ADDITIONS, "gdebi-"]))
        alone = self.view.simulate(names)
        self.assertGreater(offer.download_bytes, alone.download_bytes)
        # With the desktop package of Mint missing there is one question more.
        self.machine.installed("mint-meta-cinnamon", status="deinstall ok config-files")
        self.assertEqual(self.problems(), [])
        # A 22.3 has nothing ahead, also with a view that was one of an older release.
        machines.mint(self.machine.root)
        self.look()
        self.assertEqual((self.view.ahead, self.view.allowed_removals, self.view.upgrade), ([], (), None))

    def test_plan_survives_the_journal(self) -> None:
        self.machine.installed("gdebi")
        made = self.plan()
        self.assertEqual(MintUpgrade.of(json.loads(json.dumps(made.record()))), made)
        self.assertEqual(made.record(), json.loads(json.dumps(made.record())))

    def test_broken_computer(self) -> None:
        """apt finds no upgrade for it. What is broken is said, and nothing twice."""
        self.machine.installed("half", depends="nothere")
        self.assertEqual(self.problems(), [("dpkg-broken", "half")])

    def test_error_of_the_list_is_told(self) -> None:
        with unittest.mock.patch.object(mint_upgrade, "LISTING", "import sys; sys.exit('Traceback\\nE: no way')"):
            self.assertEqual(self.problems(), [("solver", "E: no way")])


class StageCase(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-stage-")))
        self.number = 0

    def computer(self, release: str = "22.1", **how: object) -> OlderMint:
        self.number += 1
        return OlderMint(self.tmp / str(self.number), release, **how)

    def assert_on_22_3(self, computer: OlderMint) -> None:
        self.assertEqual(support.release(computer.root), TARGET)
        self.assertEqual({name: computer.versions()[name] for name in OLDER}, {name: new for name, (_, new) in OLDER.items()})
        states = computer.states()
        self.assertEqual({states.get(name) for name in (*OLDER, *ADDITIONS)}, {"installed"})
        self.assertEqual(set(states) & {"gdebi", "libcscreensaver0"}, set())
        self.assertEqual(computer.read(LIST), computer.new_list)

    def assert_converted(self, computer: OlderMint) -> None:
        self.assert_on_22_3(computer)
        states = computer.states()
        self.assertEqual({states.get(name) for name in CONVERTED}, {"installed"})
        self.assertIsNone(computer.journal())
        self.assertNotIn("caramos-convert", states)

    def bar_of_mint(self, computer: OlderMint) -> int:
        """Where the bar was at the end of the stage."""
        messages = [note["message"] for note in computer.notes() if note.get("message", {}).get("stage") == "mint"]
        return messages[-1]["done"]

    def assert_no_caramos(self, computer: OlderMint) -> None:
        self.assertEqual(set(computer.states()) & set(CONVERTED), set())
        self.assertIsNone(computer.journal())


class StageTests(StageCase):
    """The whole way, with a yes in the window."""

    def test_every_older_release(self) -> None:
        for release in ("22", "22.1", "22.2"):
            with self.subTest(release=release):
                computer = self.computer(release)
                computer.write("/etc/default/locale", 'LANG="vi_VN"\n')
                self.assertEqual(computer.run(), 0)
                self.assert_converted(computer)
                self.assertTrue(computer.note("window offer")["message"]["upgrade_first"])
                self.assertEqual(computer.read(ASIDE), computer.old_list)
                self.assertEqual((computer.base / "grub").read_text(encoding="utf-8"),
                                 "update-grub vi_VN C.UTF-8\nadjust-grub-title vi_VN C.UTF-8\n")

    def test_order(self) -> None:
        computer = self.computer()
        self.assertEqual(computer.run(), 0)
        self.assertEqual([word for word in computer.story() if word.startswith("window")], [
            "window opens", "window ready", "window looking", "window offer", "window progress:fetch", "window progress:rehearse",
            "window progress:mint", "window progress:caramos", "window progress:finish", "window result:converted"])
        self.assertEqual([word for word in computer.story() if not word.startswith(("window", "systemd"))],
                         ["look", "look", "fetch", "fetch", "rehearse", "look", "look", "install", "install", "install", "apt-mark -c",
                          "purge", "update"])
        upgrade, removal, caramos = (computer.note("install", number) for number in range(3))
        self.assertEqual(sorted(upgrade["names"][1:]), sorted([*OLDER, *ADDITIONS]))
        self.assertEqual(removal["command"][-1], "gdebi-")
        self.assertIn(DESKTOP, caramos["names"])
        for call, may_remove in ((upgrade, True), (removal, True), (caramos, False)):
            self.assertIn("--no-download", call["options"])
            self.assertEqual("--no-remove" in call["options"], not may_remove)
            self.assertEqual((call["locked"], call["inhibited"], call["journal"]), (True, True, True))
        self.assertEqual([call["stage"] for call in (upgrade, removal, caramos)], ["mint", "mint", "caramos"])

    def test_nothing_may_go_when_nothing_has_to(self) -> None:
        computer = self.computer(installed=dict.fromkeys(("gdebi", "libcscreensaver0"), "deinstall ok config-files"))
        self.assertEqual(computer.run(), 0)
        self.assertEqual([("--no-remove" in computer.note("install", number)["options"]) for number in (0, 1)], [True, True])
        self.assertEqual(computer.story().count("install"), 2)

    def test_bar(self) -> None:
        computer = self.computer(fail=1)
        self.assertEqual(computer.run(), 0)
        seen = [note["message"] for note in computer.notes() if note.get("message", {}).get("type") == "progress"]
        done = [message["done"] for message in seen]
        self.assertEqual(done, sorted(done))
        self.assertEqual(self.bar_of_mint(computer), 76)

    def test_mirror_file_kept_aside(self) -> None:
        """With a mirror that the person has chosen, and the sources of the source code."""
        computer = self.computer()
        source = "/etc/apt/sources.list.d/official-source-repositories.list"
        mirror = "deb http://mirror.example.org/linuxmint xia main upstream\n"
        computer.write(LIST, mirror)
        computer.write(source, "deb-src http://mirror.example.org/linuxmint xia main\n")
        self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)
        self.assertEqual(computer.read(ASIDE), mirror)
        self.assertIsNone(computer.read(source))
        self.assertIn("deb-src", computer.read("/var/lib/caramos/before-caramos/apt-mint/official-source-repositories.list"))
        folder = computer.root / "var/lib/caramos/before-caramos/apt-mint"
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)

    def test_computer_without_mints_list(self) -> None:
        computer = self.computer()
        (computer.root / LIST[1:]).unlink()
        self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)

    def test_way_back_never_restores_an_old_release(self) -> None:
        computer = self.computer()
        self.assertEqual(computer.run(), 0)
        text = computer.read("/var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt")
        self.assertIn("sudo mv", text)
        for word in ("apt-mint", "official-package-repositories", "official-source-repositories", "wilma", "xia", "zara"):
            self.assertNotIn(word, text)

    def test_repeat_uses_the_plan_in_the_journal(self) -> None:
        """/etc/linuxmint/info says `zena` already, for which Mint's data has no folder."""
        for argv in (["--boot"], []):
            with self.subTest(argv=argv):
                computer = self.computer()
                self.assertTrue(computer.cut("after-upgrade"))
                self.assertEqual((support.release(computer.root), computer.journal()["stage"]), (TARGET, "mint"))
                with unittest.mock.patch.object(mint_upgrade, "plan", side_effect=AssertionError("again")):
                    self.assertEqual(computer.run(*argv), 0)
                self.assert_converted(computer)

    def test_cut_between_stages_is_plain_22_3(self) -> None:
        computer = self.computer()
        self.assertTrue(computer.cut("stage-caramos"))
        self.assert_on_22_3(computer)
        self.assertEqual(set(computer.states()) & set(CONVERTED), set())
        self.assertEqual(computer.journal()["stage"], "caramos")
        # Its own list is the new one, so the computer gets its updates whatever happens now.
        self.assertEqual(computer.run("--boot"), 0)
        self.assert_converted(computer)

    def test_mint_that_had_caramos_ota(self) -> None:
        """Its info file says `zena` from the beginning, and no upgrade changes it."""
        computer = self.computer()
        machines.caramos_1x(computer.root)
        info = computer.read("/etc/linuxmint/info")
        self.assertIn("CODENAME=zena", info)
        # The cut is there to read the journal.
        self.assertTrue(computer.cut("after-upgrade"))
        self.assertEqual(computer.journal()["upgrade"]["codename"], "xia")
        self.assertEqual(computer.run("--boot"), 0)
        self.assert_converted(computer)
        self.assertEqual(computer.read("/etc/linuxmint/info"), info)


class FailureTests(StageCase):
    WINDOW = {"offer": [{"answer": "start", "snapshot": False}], "result": ["close"]}

    def end(self, computer: OlderMint) -> str:
        self.assertEqual(computer.run(), 4)
        return computer.result()["code"]

    def test_failure_before_any_package_puts_sources_back(self) -> None:
        computer = self.computer(window=self.WINDOW, fail=2)
        computer.write("/etc/apt/sources.list.d/official-source-repositories.list", "deb-src http://x xia main\n")
        before = computer.tree()
        self.assertEqual(self.end(computer), "undone")
        after = {name: entry for name, entry in computer.tree().items() if not name.startswith(("run", "var/log"))}
        self.assertEqual(after, before)
        self.assertEqual(support.release(computer.root), ("22.1", "xia"))
        # And the next try gets through.
        computer.window({"offer": [{"answer": "start", "snapshot": False}]})
        self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)

    def test_first_try_fails(self) -> None:
        for leaves in ({}, {"base-files": "install ok unpacked", "mint-info-cinnamon": "install ok half-configured"}):
            with self.subTest(leaves=leaves):
                computer = self.computer(fail=1, leaves=leaves)
                self.assertEqual(computer.run(), 0)
                self.assert_converted(computer)

    def test_between_two_releases_is_half(self) -> None:
        """Some packages are new and some are not. The new list stays, the next start goes on, and so does the person."""
        for argv in (["--boot"], []):
            with self.subTest(argv=argv):
                computer = self.computer(window=self.WINDOW, fail=2, leaves={"base-files": "install ok installed"})
                self.assertEqual(self.end(computer), "half")
                self.assertEqual((computer.journal()["stage"], computer.read(LIST)), ("mint", computer.new_list))
                self.assertEqual(support.release(computer.root), ("22.1", "xia"))
                self.assertEqual(computer.run(*argv), 0)
                self.assert_converted(computer)

    def test_half_there_is_half(self) -> None:
        computer = self.computer(window=self.WINDOW, fail=9, leaves={"cinnamon": "install ok unpacked"}, stuck=True)
        self.assertEqual(self.end(computer), "half")
        self.assertEqual(computer.journal()["stage"], "mint")

    def test_retry_fetches_everything_again(self) -> None:
        """Also Mint's packages, and Mint's new sources are the ones that are read."""
        computer = self.computer(window=self.WINDOW, fail=2, leaves={"base-files": "install ok installed"})
        self.assertEqual(self.end(computer), "half")
        shutil.rmtree(computer.root / "var/cache/caramos-convert")
        computer.forget()
        self.assertEqual(computer.run(), 0)
        self.assert_converted(computer)
        fetched = computer.note("fetch")["names"]
        self.assertLessEqual({"cinnamon", "fingwit", DESKTOP}, set(fetched))
        self.assertEqual([word for word in computer.story() if not word.startswith(("window", "systemd"))][:4],
                         ["look", "fetch", "fetch", "install"])

    def test_journal_that_cannot_be_read(self) -> None:
        """Not CaramOS on a Mint between two releases. With a network, which a start of the computer does not have, a new
        plan is made, also when Mint's lists were aside and the new one not there yet."""
        for where in ("before-upgrade:1", "before-upgrade:2"):
            with self.subTest(cut=where):
                computer = self.computer()
                self.assertTrue(computer.cut(where))
                self.assertEqual(computer.read(LIST), {"1": None, "2": computer.new_list}[where[-1]])
                computer.write("/var/lib/caramos/converting", "{")
                self.assertEqual((computer.run("--boot"), computer.result()["code"]), (4, "half"))
                self.assertEqual(set(computer.states()) & set(CONVERTED), set())
                self.assertEqual(computer.run(), 0)
                self.assert_converted(computer)
                self.assertEqual(self.bar_of_mint(computer), 40)

    def broken(self, where: str) -> OlderMint:
        """A 22.1 that was cut there, and whose journal cannot be read."""
        computer = self.computer(window={"offer": [{"answer": "start", "snapshot": False}], "result": ["close"]})
        self.assertTrue(computer.cut(where))
        computer.write("/var/lib/caramos/converting", "{")
        return computer

    def test_unreadable_after_the_stage(self) -> None:
        """Every package of Mint is new by then, but only the list that is aside is left to ask: the new plan finds nothing to
        bring, and the next try with a network ends the conversion."""
        for where in ("stage-caramos", "after-apt"):
            with self.subTest(cut=where):
                computer = self.broken(where)
                self.assertEqual((computer.run("--boot"), computer.result()["code"]), (4, "half"))
                self.assertEqual(computer.run(), 0)
                self.assert_converted(computer)

    def test_new_plan_that_fails(self) -> None:
        """Half a plan is none: CaramOS's packages do not come on a Mint below 22.3, whatever went wrong on the way."""
        def no(*_: object) -> dict:
            raise ViewError("E: no way")

        begin, calls = install.begin, []

        def begin_later(*args: object) -> journal.Journal:
            calls.append(args)
            if len(calls) == 1:
                raise ViewError("not now")
            return begin(*args)

        for what in ("plan", "journal"):
            for where in ("before-upgrade:1", "before-upgrade:2"):
                with self.subTest(what=what, cut=where):
                    computer = self.broken(where)
                    if what == "plan":
                        computer.mints_upgrade = no
                    with unittest.mock.patch.object(install, "begin", begin if what == "plan" else begin_later):
                        self.assertEqual((computer.run(), computer.result()["code"]), (4, "half"))
                    self.assertEqual(support.release(computer.root), ("22.1", "xia"))
                    self.assertEqual(set(computer.states()) & set(CONVERTED), set())
                    self.assertEqual((computer.journal()["names"], computer.journal()["upgrade"]), ([], None))
                    # And the next try gets through.
                    vars(computer).pop("mints_upgrade", None)
                    self.assertEqual(computer.run(), 0)
                    self.assert_converted(computer)

    def test_caramos_never_comes_below_22_3(self) -> None:
        """Whatever plan the view has: this stage does not follow it."""
        computer = self.computer()
        for upgrade in (None, MintUpgrade("xia", computer.new_list)):
            mint_upgrade.use(computer.view, upgrade)
            with self.subTest(upgrade=upgrade), unittest.mock.patch.dict(os.environ, computer.environment):
                made = journal.Journal("", "caramos", "", [])
                self.assertEqual(install.stage_caramos(computer.view, made, computer.root, lambda *_: None), "half")
                self.assert_no_caramos(computer)

    def test_plan_made_anew_does_not_promise_the_old_computer(self) -> None:
        """Nobody knows how this computer was: packages may have changed before the plan was made anew, and the list that is
        in place can be Mint's new one, which would stay on a 22.1 for good."""
        for where in ("before-upgrade:1", "before-upgrade:2"):
            with self.subTest(cut=where):
                computer = self.broken(where)
                computer.plan(fail=2)
                self.assertEqual((computer.run(), computer.result()["code"]), (4, "half"))
                self.assertEqual((computer.journal()["stage"], computer.read(LIST)), ("mint", computer.new_list))
                self.assertEqual(computer.run("--boot"), 0)
                self.assert_converted(computer)

    def test_cinnamon_that_was_removed(self) -> None:
        """On an Xfce, and not purged: dpkg keeps its old version, and no upgrade brings a new one."""
        computer = self.computer(window=self.WINDOW, installed={
            "cinnamon": "deinstall ok config-files", "xfce4-session": "install ok installed"})
        computer.plan(new={name: new for name, (_, new) in OLDER.items() if name != "cinnamon"})
        self.assertEqual((computer.run(), computer.result()["code"]), (0, "converted"))
        self.assertEqual(computer.versions()["cinnamon"], OLDER["cinnamon"][0])

    def test_info_must_change(self) -> None:
        """A person has written into the file, so the upgrade leaves it. The packages are 22.3's all the same, and this
        package can be removed again."""
        computer = self.computer(window=self.WINDOW)
        info = computer.read("/etc/linuxmint/info") + "# mine\n"
        computer.write("/etc/linuxmint/info", info)
        self.assertEqual(self.end(computer), "upgraded-only")
        self.assertEqual((computer.read("/etc/linuxmint/info"), computer.read(LIST)), (info, computer.new_list))
        self.assertEqual(computer.versions()["base-files"], machines.BASE_FILES["22.3"])
        self.assert_no_caramos(computer)

    def test_cinnamon_must_be_new(self) -> None:
        for version, code in (("6.4.14+xia", "upgraded-only"), ("6.10.1+zena", "")):
            with self.subTest(version=version):
                computer = self.computer(window=self.WINDOW)
                computer.plan(new={name: new for name, (_, new) in OLDER.items()} | {"cinnamon": version})
                if code:
                    self.assertEqual(self.end(computer), code)
                else:
                    self.assertEqual(computer.run(), 0)

    def test_caramos_that_cannot_come_after_all(self) -> None:
        """Mint's upgrade is through, and CaramOS would take something away now: a plain 22.3 with its new list."""
        computer = self.computer(window=self.WINDOW)
        first = mint_upgrade._title

        def title(root: Path) -> None:
            first(root)
            computer.plan(removes=["person"])

        with unittest.mock.patch.object(mint_upgrade, "_title", title):
            self.assertEqual(self.end(computer), "upgraded-only")
        self.assert_on_22_3(computer)
        self.assert_no_caramos(computer)
        self.assertEqual(computer.read(ASIDE), computer.old_list)
        self.assertIsNotNone(computer.read("/etc/apt/sources.list.d/lotus.list"))

    def test_removal_that_nobody_agreed_to(self) -> None:
        """By the next start apt would take something else away. Nothing goes, and this is the Mint that it was."""
        computer = self.computer()
        self.assertTrue(computer.cut("before-upgrade:2"))
        before = computer.versions()
        computer.plan(removes=["person"])
        computer.forget()
        self.assertEqual((computer.run("--boot"), computer.result()["code"]), (4, "undone"))
        self.assertNotIn("install", computer.story())
        self.assertIn("it would remove person", computer.read("/var/log/caramos-convert.log"))
        self.assertEqual((computer.versions(), computer.read(LIST)), (before, computer.old_list))

    def test_removal_that_fails_is_no_reason_to_stop(self) -> None:
        computer = self.computer()
        first = install.apt

        def apt(view: object, names: list[str], *options: str, **more: object) -> bool:
            return names != ["gdebi-"] and first(view, names, *options, **more)

        with unittest.mock.patch.object(install, "apt", apt):
            self.assertEqual(computer.run(), 0)
        self.assertEqual({computer.states().get(name) for name in [*CONVERTED, "gdebi"]}, {"installed"})

    def test_boot_menu_that_fails(self) -> None:
        for path, text in ((mint_upgrade.GRUB[0], "#!/bin/sh\nexit 1\n"), (mint_upgrade.GRUB[1], "no program")):
            with self.subTest(path=path):
                computer = self.computer()
                computer.write(str(path), text)
                self.assertEqual(computer.run(), 0)
                self.assert_converted(computer)

    def test_full_disk(self) -> None:
        """The new list cannot be written. No package has changed, so the old one comes back."""
        computer = self.computer(window=self.WINDOW)
        before = computer.tree()

        def replace(path: Path, text: str, folder: int | None) -> None:
            temporary(path).write_text(text[:20], encoding="utf-8")
            raise OSError(28, "No space left on device")

        with unittest.mock.patch.object(mint_upgrade, "replace_file", replace):
            self.assertEqual(self.end(computer), "undone")
        after = {name: entry for name, entry in computer.tree().items() if not name.startswith(("run", "var/log"))}
        self.assertEqual(after, before)


def real_deb(name: str, version: str, files: dict[str, str] | None = None, *, depends: str = "", fields: str = "") -> Path:
    """`fields`: more lines of its control file."""
    files = files or {f"/usr/share/qa/{name}": f"{name} {version}\n"}
    return make_deb(Path(tempfile.mkdtemp(dir=workshop())), name, files, version=version,
                    depends="\n".join(filter(None, (depends or "dpkg", fields))))


class RealCaseOf22(RealCase):
    """Linux Mint 22 with what has to go there. All servers are gone when the first package changes."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        machine = cls.machine.with_older_mint("22")
        cls.info, system = machines.texts("22.3")
        old_info = (cls.root / "etc/linuxmint/info").read_bytes()
        conffile = f"Conffiles:\n /etc/linuxmint/info {hashlib.md5(old_info).hexdigest()}\n"
        machine.installed("mint-info-cinnamon", OLDER["mint-info-cinnamon"][0], fields=conffile)
        # dpkg believes the line above only of a package that has the file.
        machine.write("/var/lib/dpkg/info/mint-info-cinnamon.list", "/.\n/etc\n/etc/linuxmint\n/etc/linuxmint/info\n")
        machine.installed("dpkg", "1.22")
        for name in ("synaptic", "gdebi", "linux-kernel-generic", "linux-generic", "person"):
            machine.installed(name)
        machine.installed("libcscreensaver0", "6.2", fields="Source: cinnamon-screensaver\n")
        machine.installed("cinnamon-screensaver", "6.2", depends="libcscreensaver0")
        mint, ubuntu = machine.repositories[MINT], machine.repositories[UBUNTU]
        ubuntu.add("helper")
        ubuntu.add("linux-generic", "2")
        mint.add("linux-kernel-generic", "2")
        for name, files, depends, fields in (
            ("base-files", {"/usr/lib/os-release": system}, "", ""),
            ("mint-info-cinnamon", {"/etc/linuxmint/info": cls.info}, "", ""),
            # vlc is one that CaramOS brings.
            ("cinnamon", None, "helper | vlc", ""),
            ("cinnamon-screensaver", None, "", "Breaks: libcscreensaver0 (<< 6.6)"),
        ):
            version = OLDER[name][1] if name in OLDER else "6.6"
            depends = depends or "dpkg"
            mint.add(name, version, depends=depends, fields=f"{fields}\n" if fields else "",
                     deb=real_deb(name, version, files, depends=depends, fields=fields))
        machine.publish()
        cls.old_list = (cls.root / LIST[1:]).read_text(encoding="utf-8")
        cls.view = machine.view()
        with unittest.mock.patch.object(checks, "_file_system", lambda _: (1, 10**12)):
            cls.offer, cls.names = checks.look(cls.view, "cinnamon", *support.release(cls.root), timeshift="off")
        mint_upgrade.fetch(cls.view, cls.names, lambda *_: None)
        shutil.rmtree(machine.net)
        cls.journal = install.begin(cls.view, cls.names, "cinnamon", cls.root, cls.view.upgrade.record())

    @classmethod
    def go_up(cls) -> list[int]:
        """The stage from the journal, as after a start of the computer. What the bar showed."""
        bar: list[int] = []
        cls.journal = journal.read(cls.root)
        mint_upgrade.run(MintUpgrade.of(cls.journal.upgrade), cls.view, cls.journal, cls.root, lambda done, _: bar.append(done))
        return bar

    @classmethod
    def versions(cls) -> dict[str, str]:
        return cls.machine.view().versions()


class RealProgramsTests(RealCaseOf22):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.bar = cls.go_up()
        cls.on_22_3 = cls.versions()
        cls.caramos_before = {name for name in cls.states() if name.startswith("caramos-")}
        cls.result = install.stage_caramos(cls.view, cls.journal, cls.root, lambda *_: None)

    def test_fetch_covers_both_stages(self) -> None:
        """There is no server any more. `helper` comes with Mint's upgrade alone, not when vlc comes with it."""
        self.assertEqual((self.offer.problems, self.caramos_before, self.result), ((), set(), "converted"))
        self.assertIn("helper", self.on_22_3)
        self.assertNotIn("helper", self.offer.adds)
        states = self.states()
        self.assertEqual({states.get(name) for name in (*OLDER, *ADDITIONS, *self.names, OTA)}, {"installed"})
        self.assertEqual((self.bar[-1], self.bar), (100, sorted(self.bar)))

    def test_release(self) -> None:
        self.assertEqual({name: self.on_22_3[name] for name in OLDER}, {name: new for name, (_, new) in OLDER.items()})
        self.assertEqual((self.root / "etc/linuxmint/info").read_text(encoding="utf-8"), self.info)
        self.assertEqual((self.root / LIST[1:]).read_text(encoding="utf-8"), self.view_list())
        self.assertEqual((self.root / ASIDE[1:]).read_text(encoding="utf-8"), self.old_list)

    def view_list(self) -> str:
        return MintUpgrade.of(self.journal.upgrade).sources

    def test_kernel_untouched(self) -> None:
        self.assertEqual((self.on_22_3["linux-kernel-generic"], self.on_22_3["linux-generic"]), ("1", "1"))

    def test_only_what_the_offer_named_is_gone(self) -> None:
        self.assertEqual(self.offer.removes, ("gdebi", "libcscreensaver0", "synaptic"))
        self.assertEqual(set(self.offer.removes) & set(self.on_22_3), set())
        self.assertIn("person", self.on_22_3)


class RealCutTests(RealCaseOf22):
    def test_cut_beside_an_older_part(self) -> None:
        """The power went out when the new cinnamon-screensaver was unpacked and libcscreensaver0 still there, which cannot
        stay beside it: only a repair that may take that one away gets out of this."""
        archive, = (self.view.work / "archives").glob("cinnamon-screensaver_*.deb")
        subprocess.run(["dpkg", f"--root={self.root}", "--force-breaks", "--unpack", str(archive)], check=True,
                       capture_output=True)
        subprocess.run(["dpkg", f"--root={self.root}", "--force-breaks", "--unpack",
                        str(next((self.view.work / "archives").glob("base-files_*.deb")))], check=True, capture_output=True)
        self.assertEqual(self.states()["cinnamon-screensaver"], "unpacked")
        self.assertIn("libcscreensaver0", self.versions())
        self.go_up()
        self.assertEqual(self.journal.stage, "caramos")
        self.assertEqual(set(self.states().values()), {"installed"})
        self.assertNotIn("libcscreensaver0", self.versions())
        # The power went out before dpkg had noted the checksum of the new info file. It never does so later, takes the file
        # for one that the person has changed, and would keep it at every later upgrade. In its status stands the checksum of
        # the older file then, or `newconffile` when there was none.
        status = self.root / "var/lib/dpkg/status"
        noted = status.read_text(encoding="utf-8")
        for word in ("newconffile", hashlib.md5(b"the info file of 22.0").hexdigest()):
            with self.subTest(word=word):
                text, times = re.subn("^ /etc/linuxmint/info .*$", f" /etc/linuxmint/info {word}", noted, flags=re.MULTILINE)
                self.assertEqual(times, 1)
                status.write_text(text, encoding="utf-8")
                self.assertEqual(self.view.without_checksum(["mint-info-cinnamon"]), ["mint-info-cinnamon"])
                self.go_up()
                self.assertEqual(self.view.without_checksum([]), [])
                self.assertNotIn(word, status.read_text(encoding="utf-8"))
                self.assertEqual((self.root / "etc/linuxmint/info").read_text(encoding="utf-8"), self.info)
        # A person's own file is not such a one.
        (self.root / "etc/linuxmint/info").write_text(f"{self.info}# mine\n", encoding="utf-8")
        self.assertEqual(self.view.without_checksum(["mint-info-cinnamon"]), [])


class EveryCutTests(StageCase):
    """The power goes out at each point from the journal to CaramOS's own stage, each time the engine comes past it. The next
    start of the computer goes on, and so does a person who opens the package again; it ends as it does without a cut."""

    STAGE = ("journal", "source-moved", "before-upgrade", "after-upgrade", "before-repair", "after-removals", "stage-caramos",
             "put-back")

    def outcome(self, computer: OlderMint) -> dict:
        """What is the same in every run: not the log, and not the id of the conversion."""
        left_out = ("run", "var/log", "var/lib/caramos/accounts.json", "var/lib/caramos/converting")
        found = {name: entry for name, entry in computer.outcome().items() if not name.startswith(left_out)}
        return found | {"journal": (computer.journal() or {}).get("stage")}

    def check(self, code: int, result: str, change: Callable[[OlderMint], None] = lambda _: None, **how: object
              ) -> dict[str, int]:
        """The points at which it was cut, and how often each."""
        def new() -> OlderMint:
            computer = self.computer(window={"offer": [{"answer": "start", "snapshot": False}], "result": ["close"]}, **how)
            change(computer)
            return computer

        whole = new()
        self.assertEqual(whole.run(), code)
        self.assertEqual(whole.result()["code"], result)
        outcome, passed, names = self.outcome(whole), {}, list(self.STAGE)
        for number in range(1, 100):
            cut = [(name, new()) for name in names]
            ended = self.together([(computer, [], f"{name}:{number}") for name, computer in cut])
            names, later = [], []
            for (name, computer), status in zip(cut, ended, strict=True):
                stage = (computer.journal() or {}).get("stage")
                # Not before the first journal is there, and not in CaramOS's stage, which has its own test for this.
                if status != -signal.SIGKILL or stage == "caramos" and name != "stage-caramos":
                    continue
                names.append(name)
                passed[name] = number
                if stage is not None:
                    later += [(name, computer.copy(), ["--boot"]), (name, computer, [])]
            ended = self.together([(computer, argv, "") for _, computer, argv in later])
            for (name, computer, argv), status in zip(later, ended, strict=True):
                with self.subTest(cut=f"{name}:{number}", argv=argv):
                    self.assertEqual(status, code)
                    self.assertEqual(self.outcome(computer), outcome)
            if not names:
                break
        return passed

    def together(self, engines: list[tuple[OlderMint, list[str], str]]) -> list[int]:
        """How each of them ends that begins with these words and is cut there: four at a time, or this takes minutes."""
        ended = []
        for some in itertools.batched(engines, 4):
            children = [(computer, computer.start(*argv, cut_at=where)) for computer, argv, where in some]
            ended += [computer.wait(child, 120) for computer, child in children]
        return ended

    def test_all_goes_well(self) -> None:
        self.assertEqual(self.check(0, "converted"), {"journal": 2, "source-moved": 1, "before-upgrade": 2, "after-upgrade": 2,
                                                      "after-removals": 1, "stage-caramos": 1})

    def test_first_try_fails(self) -> None:
        passed = self.check(0, "converted", fail=1, leaves={"base-files": "install ok unpacked"})
        self.assertGreaterEqual(passed["before-repair"], 2)

    def test_nothing_gets_through(self) -> None:
        self.assertIn("put-back", self.check(4, "undone", fail=99))

    def test_packages_are_new_and_the_release_is_not(self) -> None:
        def write(computer: OlderMint) -> None:
            computer.write("/etc/linuxmint/info", computer.read("/etc/linuxmint/info") + "# mine\n")

        self.assertIn("put-back", self.check(4, "upgraded-only", write))


if __name__ == "__main__":
    unittest.main()
