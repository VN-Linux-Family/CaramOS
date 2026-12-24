"""The rehearsal before every conversion (design 4.6; TC-CONV-18 to TC-CONV-20).

Around the engine it is a stand-in that says what it found (engines.py). What it does is tested on a folder: the stages of
the real engine, with the stand-ins for apt and dpkg or with the real ones, on a plain copy of a computer in a folder. The
overlays and namespaces that keep a real copy apart are in test_trial.py.
"""

from __future__ import annotations

import errno
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from collections.abc import Callable, Iterator
from pathlib import Path

import cuts
from aptrepo import PPA, Machine
from computer import ACCOUNT, INSTALLED, LOCALE, MENU
from engines import DESKTOP, START, EngineComputer
from fakepkg import make_deb
from harness import PATH
from test_engine import RETRY, SNAPSHOT, EngineCase

from caramos_convert import checks, cli, cut, engine, homes, locks, rehearse, texts, trial
from caramos_convert.changes import ADDED, CHANGED, REMOVED, Change
from caramos_convert.view import View

# The second account. The first one is whoever runs the tests, with any uid.
BINH = ACCOUNT + 1

PACKAGES = rehearse._packages


# -- in the engine -----------------------------------------------------------------------------------------------------
class EngineTests(EngineCase):
    def test_always_before_the_journal(self) -> None:
        """Row 67 of the plan: no answer, no word of the command line and no variable leaves it out."""
        ways = {
            "window": {},
            "window, with a snapshot": {"window": {"offer": [SNAPSHOT]}},
            "window, with words of somebody's own": {"window": {"offer": [START | {"rehearsal": False, "rehearse": "no"}]}},
        }
        for name, how in ways.items():
            with self.subTest(way=name):
                computer = self.computer(**how)
                self.assertEqual(computer.run(environment={"CARAMOS_CONVERT_REHEARSAL": "0", "CARAMOS_CONVERT_TRIAL": "0"}), 0)
                self.assert_rehearsed_first(computer)
        with self.subTest(way="the stored yes of a terminal"):
            computer = self.computer()
            self.answer(computer, rehearsal=False)
            self.assertEqual(computer.run(), 0)
            self.assert_rehearsed_first(computer)

    def assert_rehearsed_first(self, computer: EngineComputer) -> None:
        note = computer.note("rehearse")
        self.assertEqual((note["journal"], note["inhibited"], note["there"]), (False, False, True))
        story = computer.story()
        self.assertEqual(story.count("rehearse"), 1)
        self.assertLess(story.index("rehearse"), story.index("install"))
        self.assert_converted(computer)

    def test_no_word_of_the_command_line_leaves_it_out(self) -> None:
        with (open(os.devnull, "w", encoding="utf-8") as nowhere, unittest.mock.patch("sys.stderr", nowhere),
              self.assertRaises(SystemExit)):
            cli.main(["--yes", "--no-rehearsal"], root=self.tmp)
        for path in Path(rehearse.__file__).parent.glob("*.py"):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if "environ" in line:
                    self.assertNotRegex(line, "(?i)rehears|trial", f"{path.name}:{number}")

    def test_the_snapshot_comes_after_it(self) -> None:
        computer = self.computer({"offer": [SNAPSHOT]})
        computer.with_timeshift()
        self.assertEqual(computer.run(), 0)
        story = computer.story()
        self.assertLess(story.index("rehearse"), story.index("timeshift --create"))
        self.assertLess(story.index("timeshift --create"), story.index("install"))

    def test_nothing_changes_when_it_fails(self) -> None:
        computer = self.computer({"offer": [SNAPSHOT], "result:rehearsal": ["close"]})
        computer.with_timeshift()
        computer.plan(rehearsal=[["package vlc", "account lan it is outside"]])
        before = computer.tree()
        self.assertEqual(computer.run(), cli.NOT_FINISHED)
        result = computer.result()
        self.assertEqual((result["ok"], result["code"], result["detail"]), (False, "rehearsal", "package vlc\naccount lan it is outside"))
        after = {name: entry for name, entry in computer.tree().items() if not name.startswith(("run", "var/log"))}
        self.assertEqual(after, before)
        self.assertIsNone(computer.journal())
        self.assertNotIn("timeshift --create", computer.story())
        self.assertFalse(os.path.lexists(computer.root / trial.FOLDER))

    def test_real_run_follows_by_itself(self) -> None:
        """Nobody is asked again, and the window may be closed by then."""
        for window in ({"offer": [START]}, {"offer": [START], "progress:rehearse": ["close"]}):
            with self.subTest(window=window):
                computer = self.computer(window)
                computer.plan(rehearsal_takes=0.3)
                self.assertEqual(computer.run(), 0)
                self.assertEqual(computer.story().count("window offer"), 1)
                self.assert_converted(computer)
                self.assertIn("rehearsal: from the copy", computer.output())

    def test_check_again_after_it_is_settled(self) -> None:
        """TC-CONV-19: the button of the page looks, and rehearses from the beginning."""
        computer = self.computer({"offer": [START], "result:rehearsal": [RETRY]})
        computer.plan(rehearsal=[["package vlc"]])
        self.assertEqual(computer.run(), 0)
        self.assertEqual([word for word in computer.story() if word in ("rehearse", "install", "window offer")],
                         ["window offer", "rehearse", "rehearse", "install"])
        self.assert_converted(computer)

    def test_offer_changed_meanwhile(self) -> None:
        """Between the end of the rehearsal and the journal: the person is asked anew, and it is all rehearsed anew."""
        computer = self.computer({"offer": [START, START]})
        run, runs = rehearse.run, []

        def changed(*args: object, **how: object) -> dict | None:
            runs.append(run(*args, **how))
            computer.plan(recommends={DESKTOP: ["vlc", "copyq"]})
            return runs[-1]

        with unittest.mock.patch.object(rehearse, "run", changed):
            self.assertEqual(computer.run(), 0)
        self.assertEqual([word for word in computer.story() if word in ("window offer", "rehearse", "install")],
                         ["window offer", "rehearse", "window offer", "rehearse", "install"])

    def test_something_was_installed_meanwhile(self) -> None:
        """What lies under an overlay may not change, so a failure then says nothing."""
        computer = self.computer()
        computer.plan(rehearsal=[["package vlc"]])
        listen = rehearse._listen

        def meanwhile(*args: object) -> list[str]:
            found = listen(*args)
            if found:
                computer.packages(dict.fromkeys(computer.states(), INSTALLED) | {"mine": INSTALLED})
            return found

        with unittest.mock.patch.object(rehearse, "_listen", meanwhile):
            self.assertEqual(computer.run(), 0)
        self.assertEqual(computer.story().count("rehearse"), 2)

    def install_of_somebody_else(self, computer: EngineComputer, seconds: float, *, writes: bool) -> None:
        """Another dpkg at work from now on. It writes its status only at its end, and lets go of the lock then."""
        program = ("import fcntl, os, sys, time\nlock = open(sys.argv[1], 'a')\nfcntl.lockf(lock, fcntl.LOCK_EX)\n"
                   "print(flush=True)\ntime.sleep(float(sys.argv[3]))\n"
                   "if sys.argv[4] == 'True': os.utime(sys.argv[2])\n")
        other = subprocess.Popen([sys.executable, "-c", program, computer.root / locks.DPKG_LOCK,
                                  computer.root / "var/lib/dpkg/status", str(seconds), str(writes)], stdout=subprocess.PIPE)
        other.stdout.readline()

    def test_an_install_begins_after_the_last_look(self) -> None:
        """dpkg's status says nothing of it yet. The conversion waits for its end, sees another computer, and tries anew."""
        computer = self.computer()
        inhibit, begun = engine.Engine._inhibit, []

        def meanwhile(*args: object) -> None:
            inhibit(*args)
            begun.append(args)
            if len(begun) == 1:
                self.install_of_somebody_else(computer, 1, writes=True)

        with (unittest.mock.patch.object(engine.Engine, "_inhibit", meanwhile),
              unittest.mock.patch.object(engine, "LOCK_SECONDS", 0.1)):
            self.assertEqual(computer.run(), 0)
        self.assert_twice(computer)
        self.assertEqual(computer.story().count("window wait"), 1)
        self.assert_converted(computer)

    def test_an_install_that_goes_on_after_a_failure(self) -> None:
        """What was half there may be the reason, so no package is blamed, and the next try waits for its end."""
        computer = self.computer()
        computer.plan(rehearsal=[["package vlc"]])
        listen = rehearse._listen

        def meanwhile(*args: object) -> list[str]:
            found = listen(*args)
            if found:
                self.install_of_somebody_else(computer, 1, writes=False)
            return found

        with (unittest.mock.patch.object(rehearse, "_listen", meanwhile),
              unittest.mock.patch.object(engine, "LOCK_SECONDS", 0.1)):
            self.assertEqual(computer.run(), 0)
        self.assert_twice(computer)
        self.assertEqual(computer.story().count("window wait"), 1)

    def changes_of_somebody_else(self) -> dict[str, Callable[[EngineComputer], object]]:
        return {
            "a package": lambda computer: computer.packages(dict.fromkeys(computer.states(), INSTALLED) | {"mine": INSTALLED}),
            "an account": lambda computer: computer.write("/etc/passwd", computer.read("/etc/passwd") + "binh:x:1009:1009::/home/binh:/bin/sh\n"),
            "a source": lambda computer: computer.write("/etc/apt/sources.list.d/mine.list", "deb http://mine.example noble main\n"),
            "a line of sources.list": lambda computer: computer.write("/etc/apt/sources.list", "deb http://mine.example noble main\n"),
        }

    def test_changed_while_a_good_one_ran(self) -> None:
        """A good end says nothing either about a computer that is another one by now."""
        for name, change in self.changes_of_somebody_else().items():
            with self.subTest(what=name):
                computer = self.computer()
                listen, runs = rehearse._listen, []

                def meanwhile(*args: object) -> list[str]:
                    runs.append(listen(*args))
                    if len(runs) == 1:
                        change(computer)
                    return runs[-1]

                with unittest.mock.patch.object(rehearse, "_listen", meanwhile):
                    self.assertEqual(computer.run(), 0)
                self.assert_twice(computer)

    def test_changed_after_a_good_one(self) -> None:
        """Such as during the Timeshift copy, which comes between the rehearsal and the journal."""
        for name, change in self.changes_of_somebody_else().items():
            with self.subTest(what=name):
                computer = self.computer({"offer": [SNAPSHOT]})
                computer.with_timeshift()
                create = engine.timeshift.create

                def meanwhile(*args: object) -> None:
                    create(*args)
                    change(computer)

                with unittest.mock.patch.object(engine.timeshift, "create", meanwhile):
                    self.assertEqual(computer.run(), 0)
                self.assert_twice(computer)
                self.assertEqual(computer.story().count("timeshift --create"), 1)

    def assert_twice(self, computer: EngineComputer) -> None:
        self.assertEqual([word for word in computer.story() if word in ("window offer", "rehearse", "install")],
                         ["window offer", "rehearse", "rehearse", "install"])

    def test_changed_every_time(self) -> None:
        """Whether the rehearsals end well or not: after some rounds it stops, and never goes on without a good one."""
        for ends in ("well", "badly"):
            with self.subTest(ends=ends):
                computer = self.computer({"offer": [START], "result:rehearsal": ["close"]})
                before = computer.read("/etc/apt/sources.list.d/official-package-repositories.list")
                listen, runs = rehearse._listen, []

                def meanwhile(*args: object) -> list[str]:
                    runs.append(listen(*args))
                    computer.write("/etc/apt/sources.list.d/mine.list", f"deb http://mine.example noble main{len(runs)}\n")
                    return ["package vlc"] if ends == "badly" else runs[-1]

                with unittest.mock.patch.object(rehearse, "_listen", meanwhile):
                    self.assertEqual(computer.run(), cli.NOT_FINISHED)
                self.assertEqual(computer.story().count("rehearse"), engine.ROUNDS)
                self.assertNotIn("install", computer.story())
                self.assertIsNone(computer.journal())
                self.assertEqual((computer.result()["code"], computer.result()["detail"]), ("rehearsal", "changed"))
                self.assertEqual(before, computer.read("/etc/apt/sources.list.d/official-package-repositories.list"))

    def test_the_disk_gets_full(self) -> None:
        """The person's programs write on it too. It ends long before the last byte, and gives everything back."""
        computer = self.computer({"offer": [START], "result:rehearsal": ["close"]})
        computer.plan(rehearsal_takes=60)
        with unittest.mock.patch.object(rehearse, "_free", lambda _: rehearse.LEAST_FREE - 1):
            started = time.monotonic()
            self.assertEqual(computer.run(), cli.NOT_FINISHED)
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual(computer.result()["detail"], "room")
        self.assertFalse(os.path.lexists(computer.root / trial.FOLDER))
        self.assertLess(rehearse.LEAST_FREE, checks.SPARE)

    def test_the_person_stops(self) -> None:
        for stage in ("fetch", "rehearse"):
            with self.subTest(stage=stage):
                computer = self.computer({"offer": [START], f"progress:{stage}": [{"answer": "stop"}]})
                computer.plan(**{"fetch": {"slow_fetch": 20}, "rehearse": {"rehearsal_takes": 20}}[stage])
                before = computer.tree()
                started = time.monotonic()
                self.assertEqual(computer.run(), cli.NOT_FINISHED)
                self.assertLess(time.monotonic() - started, 15)
                self.assertEqual(computer.result()["code"], "stopped")
                self.assertEqual({name: entry for name, entry in computer.tree().items()
                                  if not name.startswith(("run", "var/log"))}, before)
                self.assertFalse(os.path.lexists(computer.root / trial.FOLDER))

    def test_the_computer_shuts_down(self) -> None:
        computer = self.computer()
        computer.plan(rehearsal_takes=20)
        child = computer.start()
        computer.until(lambda: "rehearse" in computer.story())
        os.kill(child, signal.SIGTERM)
        self.assertEqual(computer.wait(child), cli.NOT_FINISHED)
        self.assertFalse(os.path.lexists(computer.root / trial.FOLDER))
        self.assertIsNone(computer.journal())

    def test_cut_rehearsal_leaves_nothing(self) -> None:
        """The power goes at every point of it. The next start of the engine cleans up before it looks."""
        computer = self.computer()
        before = computer.tree()
        with unittest.mock.patch.object(rehearse.trial, "clean", side_effect=rehearse.trial.clean):
            points = 0
            while computer.cut(f"rehearsal:{points + 1}"):
                points += 1
                self.assertIsNone(computer.journal())
                if points > 1:
                    self.assertTrue((computer.root / trial.FOLDER).exists(), points)
                self.assertEqual({name: entry for name, entry in computer.tree().items()
                                  if not name.startswith(("run", "var/log"))}, before)
                computer.window({"offer": [{"answer": "later"}]})
                computer.forget()
                self.assertEqual(computer.run(), cli.NOT_FINISHED)
                # Gone when the person reads the offer, and not only because "later" takes the whole cache away.
                self.assertFalse(computer.note("window offer")["rehearsal"], points)
                self.assertFalse(os.path.lexists(computer.root / trial.FOLDER), points)
                computer.window({"offer": [START]})
        self.assertGreaterEqual(points, 5)
        self.assert_converted(computer)

    def test_it_ends_without_a_word(self) -> None:
        for program, words in ((["sh", "-c", "echo mount: no >&2; exit 1"], "copy mount: no"), (["/nonexistent"], "copy ")):
            with self.subTest(program=program):
                computer = self.computer({"offer": [START], "result": ["close"]})
                computer.rehearsal = lambda program=program: program
                self.assertEqual(computer.run(), cli.NOT_FINISHED)
                self.assertTrue(computer.result()["detail"].startswith(words), computer.result())
                self.assertIsNone(computer.journal())

    def test_it_is_silent_for_too_long(self) -> None:
        computer = self.computer({"offer": [START], "result": ["close"]})
        computer.plan(rehearsal_takes=60)
        with unittest.mock.patch.object(rehearse, "SILENT_SECONDS", 1):
            self.assertEqual(computer.run(), cli.NOT_FINISHED)
        self.assertIn("step nothing has happened", computer.result()["detail"])


# -- in the copy -------------------------------------------------------------------------------------------------------
class FolderCopy:
    """What trial.Copy is, of a computer in a folder: a second folder, with nothing between a command and this machine."""

    def __init__(self, real: Path, root: Path, environment: dict[str, str], wrapper: tuple[str, ...] = ()) -> None:
        self.real, self.root, self.inside, self.environment, self.wrapper = real, root, root, environment, wrapper

    def command(self, *command: str) -> list[str]:
        return [*self.wrapper, *command]

    def reaches(self, home: Path) -> bool:
        return home not in self.out_of_reach

    out_of_reach: tuple[Path, ...] = ()

    def changes(self, below: Path = Path("/")) -> Iterator[Change]:
        names = {path.relative_to(side).as_posix() for side in (self.real, self.root) for path in side.rglob("*")}
        for name in sorted(names):
            old, new = self.real / name, self.root / name
            there = [os.path.lexists(path) for path in (old, new)]
            folder = (new if there[1] else old).is_dir()
            change = Change(Path("/") / name, CHANGED if all(there) else REMOVED if there[0] else ADDED, folder, old, new)
            # A layer that is not there has no changes.
            if any(change.path.is_relative_to(home) for home in self.out_of_reach):
                continue
            if change.is_one() and change.path.is_relative_to(below):
                yield change


class LookCase(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-rehearse-")))
        self.told: list[dict] = []

    def tell(self, **message: object) -> None:
        self.told.append(message)


class LookTests(LookCase):
    """The whole of it, with the stand-ins for apt and dpkg in the copy. The login needs the installed runner, so it is one
    too: `logins` maps an account to what it writes in the copy, and what it says."""

    def setUp(self) -> None:
        super().setUp()
        self.computer = EngineComputer(self.tmp / "one")
        self.computer.write("/etc/passwd", self.computer.read("/etc/passwd") + f"binh:x:{BINH}:{BINH}::/home/binh:/bin/bash\n")
        self.computer.write("/home/binh/Documents/thesis.odt", "years")
        self.computer.write("/etc/mine.conf", "mine")
        self.logins: dict[str, tuple[dict[str, str | None], dict]] = {}
        self.called: list[tuple[str, str]] = []
        self.does_too: Callable[[Path], object] = lambda _: None
        self.out_of_reach: tuple[Path, ...] = ()
        self.not_in_the_copy = ""
        self.untried: list[str] = []
        # The mounts as the copy has them, when they are not those of the computer.
        self.packages_see = ""

    def files(self) -> dict[str, dict[str, str]]:
        return json.loads((self.computer.base / "plan").read_text(encoding="utf-8"))["files"]

    def packages(self, copy: FolderCopy, *how: object) -> dict:
        """The stand-in for dpkg keeps no lists of files, and the real one asks for them."""
        mounts = copy.root / "proc/self/mountinfo"
        if self.packages_see:
            before = mounts.read_text(encoding="utf-8")
            mounts.write_text(self.packages_see, encoding="utf-8")
        said = PACKAGES(copy, *how)
        if self.packages_see:
            mounts.write_text(before, encoding="utf-8")
        self.does_too(copy.root)
        info = copy.root / "var/lib/dpkg/info"
        info.mkdir(exist_ok=True)
        for name in View(copy.root).states():
            paths = "".join(f"{path}\n" for path in self.files().get(name, {}))
            (info / f"{name}.list").write_text(paths, encoding="utf-8")
        return said

    def login(self, copy: FolderCopy, what: str, person: rehearse.Person, _: str) -> dict:
        self.called.append((what, person.name))
        written, said = self.logins.get(f"{what} {person.name}", ({}, {}))
        for path, text in written.items():
            target = copy.root / path.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.unlink() if text is None else target.write_text(text, encoding="utf-8")
        return {"places": [f"{person.home}/.config/dconf"], "why": ""} | said

    def look(self) -> list[str]:
        twin = self.computer.copy()
        copy = FolderCopy(self.computer.root, twin.root, twin.environment)
        copy.out_of_reach = self.out_of_reach
        if self.not_in_the_copy:
            shutil.rmtree(copy.root / self.not_in_the_copy)
        spec = {"names": [DESKTOP, "vlc"], "edition": "cinnamon", "upgrade": None, "untried": self.untried}
        everybody = rehearse.people(self.computer.root)
        with (unittest.mock.patch.object(rehearse, "_login", self.login), unittest.mock.patch.object(rehearse, "_packages", self.packages),
              unittest.mock.patch.dict(os.environ, self.computer.environment)):
            found = rehearse.look(copy, spec, everybody, self.tell)
        shutil.rmtree(twin.base)
        return found

    def test_all_is_well(self) -> None:
        self.logins["convert binh"] = {"/home/binh/.config/dconf/user": "new"}, {}
        before = self.computer.tree()
        self.assertEqual([], self.look())
        self.assertEqual(before, self.computer.tree())
        self.assertEqual([("convert", "lan"), ("back", "lan"), ("convert", "binh"), ("back", "binh")], self.called)
        done = [message["done"] for message in self.told if "done" in message]
        self.assertEqual((sorted(done), 100), (done, done[-1]))
        self.assertTrue(any(rehearse.COPY_STANDS < number < rehearse.PACKAGES_THERE for number in done), done)

    def test_the_language_of_the_computer(self) -> None:
        """The scripts of the packages have it in the copy too, or the rehearsal would try something else."""
        menus = []
        self.does_too = lambda root: menus.append((root / MENU[1:]).read_text(encoding="utf-8"))
        for locale in ('LANG="vi_VN"\n', "LANG=en_US.UTF-8\n"):
            self.computer.write(LOCALE, locale)
            self.assertEqual([], self.look())
        self.assertEqual(["set lang=vi_VN\n", "set lang=en_US\n"], menus)

    def test_a_failing_package_is_named(self) -> None:
        self.computer.plan(fail=5, leaves={"caramos-branding": "install ok half-configured"}, stuck=True)
        self.assertEqual(["package caramos-branding"], self.look())
        self.assertEqual([], self.called)

    def test_an_app_that_cannot_be_installed_is_no_failure(self) -> None:
        """Decision 48: the computer becomes CaramOS without it too, and its last page names it."""
        self.computer.plan(bad={"vlc": "install ok half-configured"})
        with self.assertLogs("caramos_convert", "INFO"):
            self.assertEqual([], self.look())
        self.assertTrue(any("vlc is left out" in message.get("log", "") for message in self.told), self.told)

    def test_an_install_that_only_ends(self) -> None:
        self.computer.plan(fail=5)
        [line] = self.look()
        self.assertTrue(line.startswith("step undone "), line)

    def test_the_disk_is_full(self) -> None:
        """It is no fault of the package that was the one to notice."""
        self.computer.plan(bad={"vlc": "install ok half-configured"}, says={"vlc": (
            "Setting up vlc (1) ...\ncp: error writing 'x': No space left on device\n"
            "dpkg: error processing package vlc (--configure):\n x")})
        self.assertEqual(["room"], self.look())

    def test_second_account_fails(self) -> None:
        """The first one works. Both are tried, and the one that does not is named."""
        self.logins["convert binh"] = {}, {"why": "conversion failed (try 3 of 3): ConversionError: x is outside"}
        self.assertEqual(["account binh conversion failed (try 3 of 3): ConversionError: x is outside"], self.look())
        self.assertNotIn(("back", "binh"), self.called)

    def test_a_way_back_that_fails(self) -> None:
        self.logins["back lan"] = {}, {"why": "3 of the saved settings did not come back"}
        self.assertEqual(["way-back lan 3 of the saved settings did not come back"], self.look())

    def test_document_touched(self) -> None:
        self.logins["convert binh"] = {"/home/binh/Documents/thesis.odt": "", "/home/binh/.config/dconf/user": "x"}, {}
        self.assertEqual(["place binh /home/binh/Documents/thesis.odt"], self.look())
        self.logins["convert binh"] = {"/home/binh/Documents/thesis.odt": None}, {}
        self.assertEqual(["place binh /home/binh/Documents/thesis.odt"], self.look())
        self.assertEqual("years", self.computer.read("/home/binh/Documents/thesis.odt"))

    def test_document_touched_by_a_package(self) -> None:
        self.computer.plan(files=self.files() | {"vlc": {"/home/lan/note.txt": "from a package"}})
        self.assertEqual(["place lan /home/lan/note.txt"], self.look())

    def test_unowned_system_file_lost(self) -> None:
        """What a maintainer script does behind the back of dpkg."""
        self.does_too = lambda root: (root / "etc/mine.conf").unlink()
        self.assertEqual(["system /etc/mine.conf"], self.look())
        self.does_too = lambda root: (root / "etc/mine.conf").write_text("not mine", encoding="utf-8")
        self.assertEqual(["system /etc/mine.conf"], self.look())
        self.assertEqual("mine", self.computer.read("/etc/mine.conf"))

    def test_a_closed_home_is_no_failure(self) -> None:
        """Row 68: the owner of an encrypted home is not logged in."""
        self.untried = ["binh"]
        self.computer.write("/home/binh/Access-Your-Private-Data.desktop", "x")
        (self.computer.root / "home/binh/.ecryptfs").symlink_to("/home/.ecryptfs/binh/.ecryptfs")
        with self.assertLogs("caramos_convert", "WARNING") as logs:
            self.assertEqual([], self.look())
        self.assertIn("the account binh could not be tried: nobody but its owner", "\n".join(logs.output))
        self.assertEqual([("convert", "lan"), ("back", "lan")], self.called)

    def test_an_open_encrypted_home_is_tried(self) -> None:
        """ecryptfs-setup-private leaves its two names in the open home too, and both are plain folders where only
        ~/Private is encrypted. Its owner is the person in front of the computer."""
        home = self.computer.root / "home/binh"
        ways = {
            "only ~/Private": lambda: [(home / name).mkdir() for name in (".ecryptfs", ".Private", "Private")],
            "the whole home": lambda: [(home / name).symlink_to(f"/home/.ecryptfs/binh/{name}") for name in (".ecryptfs", ".Private")],
        }
        for name, make in ways.items():
            with self.subTest(home=name):
                self.called.clear()
                made = make()
                self.computer.write("/proc/self/mounts", "/home/.ecryptfs/binh/.Private /home/binh ecryptfs rw 0 0\n"
                                    if name == "the whole home" else "")
                self.assertEqual([], self.look())
                self.assertIn(("convert", "binh"), self.called)
                self.assertTrue(made)
                for path in [home / name for name in (".ecryptfs", ".Private", "Private")]:
                    if path.is_symlink():
                        path.unlink()
                    elif path.exists():
                        path.rmdir()

    def test_a_home_that_is_not_in_the_copy(self) -> None:
        self.out_of_reach = (Path("/home/binh"),)
        self.untried = ["binh"]
        self.assertEqual([], self.look())
        self.assertEqual([("convert", "lan"), ("back", "lan")], self.called)

    def test_an_account_that_nobody_was_told_about(self) -> None:
        """It could be tried when the person said yes, and now it cannot, such as an encrypted home whose owner has logged
        out: the conversion never goes on by itself then."""
        self.out_of_reach = (Path("/home/binh"),)
        self.assertEqual(["untried binh"], self.look())
        for lang in ("vi", "en"):
            self.assertIn("binh", texts.rehearsal(lang, "untried binh"))
            self.assertNotEqual("untried binh", texts.rehearsal(lang, "untried binh").partition(" ")[0])

    def test_nobody_is_tried(self) -> None:
        """Whatever the person was told: a trial of nobody is none."""
        self.out_of_reach = (Path("/home/binh"), Path("/home/lan"))
        self.untried = ["binh", "lan"]
        self.assertEqual(["untried lan", "untried binh"], self.look())

    def test_a_home_that_cannot_be_read(self) -> None:
        home = self.computer.root / "home/binh"
        self.addCleanup(home.chmod, 0o755)
        refused = PermissionError(errno.EACCES, "no")
        reads = homes._open

        def read(path: str, **how: object) -> int:
            if path == str(home):
                raise refused
            return reads(path, **how)

        self.untried = ["binh"]
        with unittest.mock.patch.object(homes, "_open", read):
            self.assertEqual([], self.look())
        self.assertEqual([("convert", "lan"), ("back", "lan")], self.called)

    def test_a_package_writes_in_a_closed_home(self) -> None:
        """Nobody has named a place there, so everything counts."""
        self.untried = ["binh"]
        self.computer.write("/home/binh/Access-Your-Private-Data.desktop", "x")
        (self.computer.root / "home/binh/.ecryptfs").symlink_to("/home/.ecryptfs/binh/.ecryptfs")
        self.computer.plan(files=self.files() | {"vlc": {"/home/binh/.config/dconf/user": "from a package"}})
        [line] = {line.rpartition("/")[0] for line in self.look()} - {"place binh /home/binh/.config", "place binh /home/binh"}
        self.assertEqual("place binh /home/binh/.config/dconf", line)

    def test_a_login_reaches_what_the_family_shares(self) -> None:
        """What an account may write outside of its own home, also in one that was looked at before."""
        self.computer.write("/srv/family/photos.txt", "years")
        self.computer.write("/home/lan/Documents/a.odt", "years")
        self.logins["convert binh"] = {"/srv/family/photos.txt": None, "/home/lan/Documents/a.odt": "lost"}, {}
        self.assertEqual(["system /srv/family/photos.txt", "place lan /home/lan/Documents/a.odt"], self.look())

    def test_a_name_that_is_no_utf_8(self) -> None:
        """Its sentence has to reach the window: the engine ended there, and the window closed without a word."""
        self.computer.write("/srv/anh\udce9.txt", "years")
        self.computer.write("/home/lan/Documents/anh\udce9.txt", "years")
        self.logins["convert binh"] = {"/srv/anh\udce9.txt": None, "/home/lan/Documents/anh\udce9.txt": None}, {}
        self.assertEqual(["system /srv/anh\\xe9.txt", "place lan /home/lan/Documents/anh\\xe9.txt"], self.look())

    def test_the_way_back_touches_a_document(self) -> None:
        self.logins["back binh"] = {"/home/binh/Documents/thesis.odt": None}, {}
        self.assertEqual(["place binh /home/binh/Documents/thesis.odt"], self.look())

    def test_the_way_back_names_places_too(self) -> None:
        self.computer.write("/home/binh/.config/gtk-3.0/gtk.css", "a look")
        self.logins["back binh"] = {"/home/binh/.config/gtk-3.0/gtk.css": None}, {"places": ["/home/binh/.config/gtk-3.0/gtk.css"]}
        self.assertEqual([], self.look())

    def test_an_account_is_missing_in_the_list(self) -> None:
        def forget(root: Path) -> None:
            path = root / "var/lib/caramos/accounts.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            del data["accounts"][str(BINH)]
            path.write_text(json.dumps(data), encoding="utf-8")

        self.does_too = forget
        self.assertEqual(["step accounts.json does not have every account"], self.look())

    def test_a_home_below_a_drive_that_the_copy_does_not_have(self) -> None:
        """Such as /nethome/binh on a network drive: the copy has an empty /nethome, so its list has nobody there. The
        computer's own list will: it is no reason to refuse the whole computer."""
        self.computer.write("/etc/passwd", self.computer.read("/etc/passwd").replace("/home/binh", "/nethome/binh"))
        self.computer.write("/nethome/binh/Documents/thesis.odt", "years")
        self.out_of_reach = (Path("/nethome/binh"),)
        self.not_in_the_copy = "nethome/binh"
        self.untried = ["binh"]
        self.assertEqual([], self.look())
        self.assertEqual([("convert", "lan"), ("back", "lan")], self.called)

    def test_a_home_whose_drive_is_not_mounted(self) -> None:
        """/etc/fstab knows the drive, and its server was off when the computer started: the person was told that binh
        cannot be tried, so nobody logs in as binh in the copy, where there is no such folder."""
        self.computer.write("/etc/passwd", self.computer.read("/etc/passwd").replace("/home/binh", "/nethome/binh"))
        self.computer.write("/etc/fstab", "server:/x /nethome nfs nofail 0 0\n")
        self.computer.write("/proc/self/mountinfo", "20 1 8:1 / / rw - ext4 /dev/sda1 rw\n")
        self.untried = ["binh"]
        self.assertEqual([], self.look())
        self.assertEqual([("convert", "lan"), ("back", "lan")], self.called)
        self.untried = []
        self.assertEqual(["untried binh"], self.look())

    def test_an_account_without_a_home_on_a_drive_that_the_copy_does_not_have(self) -> None:
        """The drive is mounted and has no such folder, so the computer's own list has nobody there. In the copy it is not
        mounted, and /etc/fstab says that it could be."""
        self.computer.write("/etc/passwd", self.computer.read("/etc/passwd").replace("/home/binh", "/nethome/binh"))
        self.computer.write("/etc/fstab", "server:/x /nethome nfs nofail 0 0\n")
        self.computer.write("/proc/self/mountinfo", "20 1 8:1 / / rw - ext4 /dev/sda1 rw\n21 20 0:5 / /nethome rw - nfs4 server:/x rw\n")
        self.out_of_reach = (Path("/nethome/binh"),)
        self.packages_see = "20 1 8:1 / / rw - overlay overlay rw\n"
        self.assertEqual([], self.look())
        self.assertEqual([("convert", "lan"), ("back", "lan")], self.called)

    def test_the_list_of_accounts_cannot_be_read(self) -> None:
        """Also when no home is in reach, so that nobody has to be in it."""
        self.untried = ["binh", "lan"]
        for reach in ((), (Path("/home/binh"), Path("/home/lan"))):
            for text in (None, "garbage", "{}"):
                with self.subTest(reach=reach, text=text):
                    self.out_of_reach = reach
                    path = "var/lib/caramos/accounts.json"
                    self.does_too = lambda root, text=text: (root / path).unlink() if text is None else (root / path).write_text(text)
                    self.assertIn("step accounts.json cannot be read", self.look())

    def test_dpkg_finds_something_wrong(self) -> None:
        with unittest.mock.patch.object(rehearse, "_audit", lambda root: ["old"] if root == self.computer.root else ["old", "new"]):
            self.assertEqual(["step dpkg --audit: new"], self.look())

    def test_people(self) -> None:
        self.computer.write("/etc/passwd", "root:x:0:0::/root:/bin/sh\nlan:x:1000:1000:Lan:/home/lan:/bin/bash\n"
                                           "an:x:1002:1002::/home/link:/bin/bash\ngone:x:1003:1003::/home/gone:/bin/sh\n")
        (self.computer.root / "srv/an").mkdir(parents=True)
        (self.computer.root / "home/link").symlink_to("../srv/an")
        self.assertEqual([("lan", Path("/home/lan")), ("an", Path("/srv/an"))],
                         [(person.name, person.home) for person in rehearse.people(self.computer.root)])


class SuperviseTests(LookCase):
    """The process around the copy. Whatever keeps it from a verdict is a reason not to begin."""

    def supervise(self, error: Exception | None = None, where: str = "build") -> list[str]:
        copy = unittest.mock.Mock(layers=[])
        with (unittest.mock.patch.object(rehearse, "people", return_value=[]),
              unittest.mock.patch.object(trial, "build", side_effect=error if where == "build" else None, return_value=copy),
              unittest.mock.patch.object(rehearse, "look", side_effect=error if where == "look" else None, return_value=["found"])):
            return rehearse.supervise({"folder": "/x"}, self.tell)

    def test_the_verdict_goes_on(self) -> None:
        self.assertEqual(["found"], self.supervise())

    def test_no_copy(self) -> None:
        self.assertEqual(["copy /var: mount says no"], self.supervise(trial.TrialError("/var: mount says no")))
        self.assertEqual(["copy /var: mount says no"], self.supervise(trial.TrialError("/var: mount says no"), "look"))

    def test_any_other_error(self) -> None:
        for where in ("build", "look"):
            with self.subTest(where=where):
                self.assertEqual(["copy ValueError: strange"], self.supervise(ValueError("strange"), where))
                self.assertEqual(["room"], self.supervise(OSError(errno.ENOSPC, "full"), where))


class RealPackageTests(LookCase):
    """apt and dpkg themselves, with a package whose postinst fails."""

    def test_nothing_changes_when_it_fails(self) -> None:
        machine = Machine(self.tmp / "one").with_caramos()
        machine.write("/etc/passwd", "root:x:0:0::/root:/bin/sh\n")
        deb = make_deb(self.tmp, "caramos-branding", {"/usr/share/qa/branding": "x\n"}, version="1.7.0",
                       depends="caramos-settings-common (= 1.7.0)", postinst="#!/bin/sh\necho it says no >&2\nexit 3\n")
        machine.repositories[PPA].add("caramos-branding", "1.7.0", deb=deb)
        machine.publish()
        view = machine.view()
        view.prepare(release="22.3")
        view.update()
        names = [DESKTOP, "vlc"]
        view.fetch(["caramos-settings-common", "caramos-settings-cinnamon", "caramos-branding", "caramos-ota", *names], lambda *_: None)
        before = machine.snapshot()
        shutil.copytree(self.tmp / "one", self.tmp / "two", symlinks=True)
        settings = self.tmp / "two/root/etc/apt/apt.conf.d/99test"
        settings.write_text(settings.read_text(encoding="utf-8").replace(str(self.tmp / "one"), str(self.tmp / "two")), encoding="utf-8")
        copy = FolderCopy(machine.root, self.tmp / "two/root", {"PATH": PATH, "TMPDIR": str(self.tmp), "LC_ALL": "C.UTF-8"}, ("fakeroot",))
        self.assertEqual(["package caramos-branding"], rehearse.look(copy, {"names": names, "edition": "cinnamon", "upgrade": None, "untried": []}, [], self.tell))
        self.assertEqual(before, machine.snapshot())
        self.assertTrue(any("it says no" in message.get("log", "") for message in self.told))

    def test_what_dpkg_finds_wrong(self) -> None:
        machine = Machine(self.tmp / "one")
        info = machine.root / "var/lib/dpkg/info"
        machine.installed("no-checksums")
        (info / "no-checksums.list").write_text("/.\n", encoding="utf-8")
        (info / "no-checksums.md5sums").unlink(missing_ok=True)
        self.assertEqual([], rehearse._audit(machine.root))
        machine.installed("half", status="install ok half-configured")
        (info / "half.list").write_text("/.\n", encoding="utf-8")
        self.assertEqual(["half"], [line.split()[0] for line in rehearse._audit(machine.root)])


if __name__ == "__main__":
    unittest.main()
