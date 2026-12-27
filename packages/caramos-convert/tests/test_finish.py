"""The last stage: the checks that say whether it really is CaramOS, and the end of the package in its order (design 4.6;
TC-CONV-01)."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import signal
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

import cuts
from computer import COMMON, FILES, INSTALLED, LEDGER, LOTUS_KEY, LOTUS_SOURCE, OTA, PARTS, PPA_SOURCE, RELEASE
from engines import CONVERTED, DEPENDS, DESKTOP, FLAG, IDENTITY, SEEDED, START, WAY_BACK, EngineComputer, lock_held
from harness import FakeRoot, require_tools
from fakepkg import make_deb

from caramos_convert import cli, engine, finish, install, journal, locks

FOUR = {path: name for name, files in FILES.items() for path in files}


class Host(finish.Host):
    """Writes down when it was called, among the calls of the programs."""

    def __init__(self, computer: EngineComputer) -> None:
        self.computer, self.message = computer, {}

    def note(self, word: str) -> None:
        root = self.computer.root
        with open(self.computer.base / "calls", "a", encoding="utf-8") as file:
            file.write(json.dumps({"command": ["host", word], "journal": (root / journal.JOURNAL).exists(),
                                   "mark": (root / finish.MARK).exists()}) + "\n")

    def load(self) -> None:
        self.note("load")

    def let_go(self) -> None:
        self.note("let go")

    def show(self, message: dict) -> None:
        self.note("show")
        self.message = message


class FinishCase(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-finish-")))
        self.number = 0

    def computer(self, **how: object) -> EngineComputer:
        """One on which the packages are there, right before this stage."""
        self.number += 1
        computer = EngineComputer(self.tmp / str(self.number), **how)
        self.assertEqual(self.convert(computer), "converted")
        found = journal.read(computer.root)
        found.stage = journal.FINISH_STAGE
        journal.write(computer.root, found)
        computer.forget()
        return computer

    def convert(self, computer: EngineComputer) -> str:
        with unittest.mock.patch.dict(os.environ, computer.environment):
            found = install.begin(computer.view, [DESKTOP, "vlc"], "cinnamon", computer.root)
            return install.stage_caramos(computer.view, found, computer.root, computer.bar)

    def finish(self, computer: EngineComputer, *, boot: bool = False) -> tuple[str, Host]:
        host = Host(computer)
        with unittest.mock.patch.dict(os.environ, computer.environment):
            return finish.run(journal.read(computer.root), computer.root, boot=boot, host=host), host

    def assert_half(self, computer: EngineComputer, *names: str) -> None:
        """The journal stays, for an install that puts it right, and the log says what is missing."""
        with self.assertLogs("caramos_convert", "ERROR") as logged:
            code, host = self.finish(computer)
        self.assertEqual((code, host.message), ("half", {}))
        for name in names:
            self.assertIn(name, logged.output[-1])
        self.assertEqual(computer.journal()["stage"], "caramos")
        self.assertIn("caramos-convert", computer.states())
        for path in ("/run/caramos-convert/converted", WAY_BACK):
            self.assertIsNone(computer.read(path))
        self.assertEqual(computer.story(), [])


class CheckTests(FinishCase):
    def test_whole(self) -> None:
        computer = self.computer()
        code, host = self.finish(computer)
        self.assertEqual(code, "converted")
        self.assertEqual((host.message["type"], host.message["ok"], host.message["code"]), ("result", True, "converted"))
        self.assertIsNone(computer.journal())
        self.assertNotIn("caramos-convert", computer.states())

    def test_seed_is_checked(self) -> None:
        """Without the seeded ledger the next update would run the migrations of 1.x over the packages."""
        for path, text in ((LEDGER, None), (LEDGER, "{}"), (LEDGER, "[]"), (LEDGER, "{"), (LEDGER, '{"seeded": true}'),
                           (RELEASE, None)):
            with self.subTest(path=path, text=text):
                computer = self.computer()
                (computer.root / path.lstrip("/")).unlink()
                if text is not None:
                    computer.write(path, text)
                self.assert_half(computer, path)

    def test_four_files_are_checked(self) -> None:
        for path in FOUR:
            for text in (None, "other bytes\n"):
                with self.subTest(path=path, text=text):
                    computer = self.computer()
                    (computer.root / path.lstrip("/")).unlink()
                    if text is not None:
                        computer.write(path, text)
                    self.assert_half(computer, path)

    def test_packages_newer_than_our_copies(self) -> None:
        """What counts is the package: this one's copies were made earlier."""
        computer = self.computer()
        newer = {path: f"newer {text}" for files in FILES.values() for path, text in files.items()}
        for path, text in newer.items():
            computer.write(path, text)
        computer.plan(files={OTA: newer} | {"caramos-branding": IDENTITY})
        self.assertEqual(self.finish(computer)[0], "converted")

    def test_the_real_dpkg_names_the_files(self) -> None:
        """How `dpkg --verify` says it: for a configuration file and another one, changed and gone."""
        require_tools("fakeroot")
        root = FakeRoot(self.tmp / "fake")
        self.addCleanup(root.close)
        debs = [make_deb(self.tmp, name, files, conffiles="".join(f"{path}\n" for path in files if path.startswith("/etc")))
                for name, files in FILES.items()]
        root.install(*debs)
        self.assertEqual(finish.changed_files(root.base), [])
        root.write("/usr/lib/other", "x")
        for path in FOUR:
            with self.subTest(path=path):
                place = root.base / path.lstrip("/")
                text = place.read_text()
                place.unlink()
                self.assertEqual(finish.changed_files(root.base), [path])
                place.write_text("other bytes\n")
                self.assertEqual(finish.changed_files(root.base), [path])
                place.write_text(text)
        self.assertEqual(finish.changed_files(root.base), [])

    def test_packages_are_checked(self) -> None:
        """The desktop package and everything below it, also what is not CaramOS's."""
        for name in (DESKTOP, COMMON, "caramos-branding", "cinnamon"):
            for state in ("install ok unpacked", "deinstall ok config-files", None):
                with self.subTest(name=name, state=state):
                    computer = self.computer()
                    states = {**dict.fromkeys(["mint-info-cinnamon", "caramos-convert", *CONVERTED, "cinnamon"], INSTALLED),
                              name: state}
                    computer.packages({key: value for key, value in states.items() if value}, DEPENDS)
                    self.assert_half(computer, name)

    def test_half_there_whoever_it_is_from(self) -> None:
        """Nothing needs vlc, and `apt-get check` is happy with a package that waits for its configuration."""
        for name in ("vlc", "gimp"):
            for state in ("install ok half-configured", "install ok triggers-pending", "install reinstreq half-installed"):
                with self.subTest(name=name, state=state):
                    computer = self.computer()
                    states = dict.fromkeys(["mint-info-cinnamon", "caramos-convert", *CONVERTED, "cinnamon"], INSTALLED)
                    computer.packages(states | {name: state}, DEPENDS)
                    if "triggers-pending" in state:
                        status = computer.read("/var/lib/dpkg/status")
                        computer.write("/var/lib/dpkg/status", status.replace(state, f"{state}\nTriggers-Pending: /usr/x"))
                    self.assert_half(computer, f"{name} is {'reinstreq' if 'reinstreq' in state else state.split()[2]}")

    def test_app_that_was_left_out(self) -> None:
        """It is not there, which is all right, and the result names it."""
        computer = self.computer()
        found = journal.read(computer.root)
        found.names, found.left_out = [DESKTOP], {"vlc": "why"}
        journal.write(computer.root, found)
        states = dict.fromkeys(["mint-info-cinnamon", "caramos-convert", *CONVERTED, "cinnamon"], INSTALLED)
        for state in (None, "deinstall ok config-files"):
            computer.packages({key: value for key, value in (states | {"vlc": state}).items() if value}, DEPENDS)
            twin = computer.copy()
            code, host = self.finish(twin)
            self.assertEqual((code, host.message["ok"], host.message["left_out"]), ("converted", True, ["vlc"]))
            self.assertIsNone(twin.journal())
            # The file that stays names it too: a start of the computer that finishes a conversion shows no page.
            self.assertEqual(host.message["way_back"], twin.read(WAY_BACK))
            self.assertEqual(twin.read(WAY_BACK).count("\n    sudo apt install vlc\n"), 2)
            shutil.rmtree(twin.base)

    def test_app_that_the_text_cannot_name(self) -> None:
        """The conversion is over all the same, with the text that says how to go back."""
        computer = self.computer()
        found = journal.read(computer.root)
        found.names, found.left_out = [DESKTOP], {"vlc": "why"}
        journal.write(computer.root, found)
        real = journal.replace_file

        def full(path: Path, text: str, folder: int | None = 0o755) -> None:
            if "sudo apt install vlc" in text:
                journal.temporary(path).write_text(text[:100], encoding="utf-8")
                raise OSError(28, "No space left on device")
            real(path, text, folder=folder)

        with unittest.mock.patch.object(journal, "replace_file", full):
            code, host = self.finish(computer)
        text = computer.read(WAY_BACK)
        self.assertEqual((code, host.message["left_out"], host.message["way_back"]), ("converted", ["vlc"], text))
        self.assertNotIn("sudo apt install", text)
        self.assertIn("sudo apt purge 'caramos-*'", text)
        self.assertEqual([path.name for path in (computer.root / WAY_BACK[1:]).parent.glob("*CACH*")], ["CACH-QUAY-LAI.txt"])

    def test_a_held_package_is_whole(self) -> None:
        computer = self.computer()
        states = dict.fromkeys(["mint-info-cinnamon", "caramos-convert", *CONVERTED, "cinnamon"], INSTALLED)
        computer.packages(states | {"cinnamon": "hold ok installed"}, DEPENDS)
        self.assertEqual(self.finish(computer)[0], "converted")

    def test_provided_packages(self) -> None:
        """`Depends: mail-transport-agent`, which no package has as its name."""
        computer = self.computer()
        states = dict.fromkeys(["mint-info-cinnamon", "caramos-convert", *CONVERTED, "cinnamon", "postfix"], INSTALLED)
        # Nothing needs vlc, so what it needs itself does not count.
        needs = DEPENDS | {"vlc": "gimp", OTA: "nothing | mail-transport-agent (>= 1), python3:any", "postfix": "libfoo"}
        provides = {"postfix": "mail-transport-agent (= 2), python3"}
        computer.packages(states, needs, provides)
        self.assert_half(computer, "libfoo")
        computer.packages(states | {"libfoo": INSTALLED}, needs, provides)
        self.assertEqual(self.finish(computer)[0], "converted")

    def test_apt_check(self) -> None:
        computer = self.computer()
        computer.plan(unmet=True)
        self.assert_half(computer, "apt-get check")

    def test_identity_is_checked(self) -> None:
        """/etc/os-release is a link, and caramos-branding makes the file behind it one too, into /etc."""
        computer = self.computer()
        computer.write("/usr/lib/os-release", "ID=linuxmint\nID_LIKE=caramos\n")
        self.assert_half(computer, "os-release")
        for target in ("../../etc/caramos/identity/os-release", "/etc/caramos/identity/os-release"):
            computer = self.computer()
            computer.write("/etc/caramos/identity/os-release", 'NAME="CaramOS"\nID=caramos\n')
            link = computer.root / "usr/lib/os-release"
            link.unlink()
            link.symlink_to(target)
            self.assertEqual(self.finish(computer)[0], "converted")

    def test_everything_that_is_wrong_is_named(self) -> None:
        computer = self.computer()
        for path in (LEDGER, LOTUS_KEY, PPA_SOURCE):
            (computer.root / path.lstrip("/")).unlink()
        self.assert_half(computer, LEDGER, LOTUS_KEY, PPA_SOURCE)


class EndTests(FinishCase):
    def test_flag_for_dconf(self) -> None:
        computer = self.computer()
        self.finish(computer)
        self.assertIsNotNone(computer.read(FLAG))
        computer = self.computer()
        computer.write(FLAG, "dconf update\n")
        self.finish(computer)
        self.assertEqual(computer.read(FLAG), "dconf update\n")

    def test_the_app_center_is_asked_for_on_the_road_to_caramos_2(self) -> None:
        for release, asked in (("22.3", False), ("27", True)):
            computer = self.computer()
            with unittest.mock.patch.object(finish.support, "release", lambda _, release=release: (release, "")):
                self.assertEqual(self.finish(computer)[0], "converted")
            self.assertEqual((computer.root / finish.APP_CENTER).exists(), asked, release)

    def test_no_dconf_update(self) -> None:
        """It ends the session of Cinnamon that is running. Nor does any text of ours have the words."""
        for boot in (False, True):
            computer = self.computer()
            program = computer.base / "bin/dconf"
            program.write_text(f"#!/bin/sh\ntouch '{computer.base}/dconf'\n", encoding="utf-8")
            program.chmod(0o755)
            self.finish(computer, boot=boot)
            self.assertFalse((computer.base / "dconf").exists())
        for path in Path(finish.__file__).parent.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r'"dconf"', path.name)

    def test_way_back_names_own_files_only(self) -> None:
        """Never the PPA, nor a file that went away before it could move. The text for the window is the one on the disk."""
        computer = self.computer()
        found = journal.read(computer.root)
        found.moves.append(journal.Move(f"{PARTS}/gone.list", "before-caramos/apt/gone.list", "own"))
        journal.write(computer.root, found)
        _, host = self.finish(computer)
        text = computer.read(WAY_BACK)
        self.assertEqual(host.message["way_back"], text)
        aside = "/var/lib/caramos/before-caramos/apt"
        moves = [line.strip() for line in text.splitlines() if line.strip().startswith("sudo mv ")]
        self.assertEqual(sorted(set(moves)), sorted([f"sudo mv {aside}/lotus.list {PARTS}/lotus.list",
                                                     f"sudo mv {aside}/fcitx5-lotus.gpg {LOTUS_KEY}"]))
        self.assertNotIn("caram-os.list", text)
        path = computer.root / WAY_BACK.lstrip("/")
        self.assertEqual([oct(place.stat().st_mode & 0o7777) for place in (path, path.parent, path.parent.parent)],
                         ["0o644", "0o711", "0o755"])

    def test_way_back_of_a_plain_mint(self) -> None:
        computer = self.computer(person=False)
        self.finish(computer)
        text = computer.read(WAY_BACK)
        self.assertNotIn("sudo mv", text)
        path = computer.root / WAY_BACK.lstrip("/")
        self.assertEqual([oct(place.stat().st_mode & 0o7777) for place in (path, path.parent)], ["0o644", "0o711"])

    def test_order_of_the_end(self) -> None:
        for boot, words in ((False, ["host load", "purge", "host let go", "host show", "update"]),
                            (True, ["purge", "host let go", "systemctl --no-block reboot"])):
            with self.subTest(boot=boot):
                computer = self.computer()
                self.assertEqual(self.finish(computer, boot=boot)[0], "converted")
                story = [word for word in computer.story() if not word.startswith("plymouth")]
                self.assertEqual(story, words)
                for note in computer.notes():
                    if not note.get("question"):
                        # A new window takes half a minute on a slow computer. A cut there has to find the journal.
                        before = note["command"] == ["host", "load"]
                        self.assertEqual((note["mark"], note["journal"]), (not before, before), note["command"])

    def test_a_login_after_the_end_is_told(self) -> None:
        """Somebody was cut off from the terminal, and `caramos-convert --status` has gone with the package."""
        for boot in (False, True):
            with self.subTest(boot=boot):
                computer = self.computer()
                self.finish(computer, boot=boot)
                note = computer.root / "run/motd.d/50-caramos-convert"
                if boot:    # it restarts by itself
                    self.assertFalse(note.exists())
                    continue
                self.assertEqual(0o644, note.stat().st_mode & 0o777)
                vi, en = note.read_text(encoding="utf-8").splitlines()
                self.assertIn("chuyển xong", vi)
                self.assertIn("has been converted", en)

    def test_mark_is_there_before_the_journal_goes(self) -> None:
        """The runner converts the accounts when one of the two is missing at the wrong moment."""
        computer = self.computer()
        seen = []
        first = journal.remove
        with unittest.mock.patch.object(finish.journal_file, "remove", side_effect=lambda root: (
                seen.append((root / finish.MARK).exists()), seen.append((root / WAY_BACK[1:]).exists()),
                seen.append((root / FLAG[1:]).exists()), first(root))):
            self.finish(computer)
        self.assertEqual(seen, [True, True, True])

    def test_downloads_go_before_the_journal(self) -> None:
        """More than a gigabyte from 22.1. After a cut at the purge nothing of ours would ever come back to them, so they go
        while the journal is still there, and the next start would see to them."""
        computer = self.computer()
        archives = computer.root / finish.CACHE / "archives"
        # The engine's fetch, which this computer did not need, and Mint's data for the way from 22.1.
        for path in ("archives/vlc_1_all.deb", "archives/partial/fcitx5_1_all.deb",
                     "mint-upgrade-info/mint-upgrade-info_1.3.0_all.deb"):
            (archives.parent / path).parent.mkdir(parents=True, exist_ok=True)
            (archives.parent / path).write_bytes(b"!<arch>\n")
        seen = []
        first = journal.remove
        with unittest.mock.patch.object(finish.journal_file, "remove", side_effect=lambda root: (
                seen.append((sorted(archives.parent.rglob("*.deb")), archives.is_dir())), first(root))):
            self.assertEqual(self.finish(computer)[0], "converted")
        # The folders stay until the purge, for the checks of another try.
        self.assertEqual(seen, [([], True)])

    def another_program(self, computer: EngineComputer) -> None:
        """Hold dpkg's lock for a moment, then write down whether the journal is there. In a process of its own: the lock is
        one of a process."""
        child = os.fork()
        if child == 0:
            with lock_held(computer.root / locks.DPKG_LOCK, lambda file: fcntl.lockf(file, fcntl.LOCK_EX)):
                (computer.base / "held").touch()
                time.sleep(0.6)
                (computer.base / "free").write_text(str((computer.root / journal.JOURNAL).exists()), encoding="utf-8")
            os._exit(0)
        self.addCleanup(os.waitpid, child, 0)
        while not (computer.base / "held").exists():
            time.sleep(0.01)

    def test_waits_for_the_lock_with_the_journal(self) -> None:
        """Another program can have it for minutes. A cut meanwhile would leave the package for ever without the journal."""
        computer = self.computer()
        self.another_program(computer)
        self.assertEqual(self.finish(computer)[0], "converted")
        self.assertEqual((computer.base / "free").read_text(encoding="utf-8"), "True")
        self.assertNotIn("caramos-convert", computer.states())

    def test_lock_that_nobody_lets_go(self) -> None:
        """The next try has the journal and only this stage to do."""
        computer = self.computer()
        with self.assertLogs("caramos_convert", "ERROR"), unittest.mock.patch.object(
                locks, "wait_for_dpkg", side_effect=TimeoutError("somebody else")):
            self.assertEqual(self.finish(computer)[0], "half")
        self.assertIsNotNone(computer.journal())
        self.assertEqual(computer.story(), [])
        self.assertEqual(self.finish(computer)[0], "converted")

    def test_purge_waits_for_the_lock(self) -> None:
        """Somebody was faster."""
        computer = self.computer()
        remove = journal.remove
        with unittest.mock.patch.object(finish.journal_file, "remove", side_effect=lambda root: (
                remove(root), self.another_program(computer))):
            self.assertEqual(self.finish(computer)[0], "converted")
        self.assertEqual((computer.base / "free").read_text(encoding="utf-8"), "False")
        self.assertNotIn("caramos-convert", computer.states())

    def test_a_failure_after_the_journal_stops_nothing(self) -> None:
        """It is CaramOS by then. What fails is in the log."""
        computer = self.computer()
        computer.plan(purge=1)
        host = Host(computer)
        with (
            unittest.mock.patch.dict(os.environ, computer.environment), self.assertLogs("caramos_convert", "ERROR"),
            unittest.mock.patch.object(host, "load", side_effect=OSError("no window")),
            unittest.mock.patch.object(host, "let_go", side_effect=RuntimeError("no logind")),
        ):
            code = finish.run(journal.read(computer.root), computer.root, boot=False, host=host)
        self.assertEqual(code, "converted")
        self.assertEqual(host.message["code"], "converted")
        self.assertEqual(computer.story(), ["purge", "host show", "update"])

    def test_failed_purge_still_restarts(self) -> None:
        computer = self.computer()
        computer.plan(purge=1)
        self.assertEqual(self.finish(computer, boot=True)[0], "converted")
        self.assertEqual(computer.story()[-1], "systemctl --no-block reboot")
        self.assertIsNone(computer.journal())

    def test_restart_right_after_the_result(self) -> None:
        """The person presses "Khởi động lại" at once: the engine ends in the middle of the update, which takes 30 s here."""
        computer = EngineComputer(self.tmp / "computer", window={"offer": [START]})
        computer.plan(slow_update=30)
        child = computer.start()
        computer.until(lambda: "update" in computer.story())
        self.assertIn("window result:converted", computer.story())
        self.assertFalse(computer.note("window result:converted")["inhibited"])
        start = time.monotonic()
        os.kill(child, signal.SIGTERM)
        self.assertEqual(computer.wait(child), 0)
        self.assertLess(time.monotonic() - start, 20)
        self.assertEqual(computer.result()["code"], "converted")

    def test_shutdown_between_journal_and_purge(self) -> None:
        """Nobody would remove the package any more, so it still goes."""
        computer = EngineComputer(self.tmp / "computer", window={"offer": [START]})
        first = finish.locks.dpkg

        def dpkg(root: Path, args: list[str], **how: object) -> object:
            if "--purge" in args:
                os.kill(os.getpid(), signal.SIGTERM)
            return first(root, args, **how)

        with unittest.mock.patch.object(finish.locks, "dpkg", dpkg):
            self.assertEqual(computer.run(), 0)
        self.assertNotIn("caramos-convert", computer.states())
        self.assertIn("window result:converted", computer.story())
        self.assertNotIn("update", computer.story())

    def test_cut_at_every_point_of_the_end(self) -> None:
        """Until the journal goes the next start does it all again; after that nothing of ours comes back."""
        for point, unfinished in (("flag", True), ("way-back", True), ("converted-mark", True), ("journal-removed", True),
                                  ("before-purge", False), ("before-result", False)):
            with self.subTest(point=point):
                computer = EngineComputer(self.tmp / point, window={"offer": [START]})
                self.assertTrue(computer.cut(point))
                self.assertEqual(computer.journal() is not None, unfinished)
                self.assertEqual(computer.states()[DESKTOP], "installed")
                # Nothing finishes after the journal: what was downloaded is gone before it.
                self.assertEqual(list((computer.root / finish.CACHE).rglob("*.deb")) == [],
                                 point not in ("flag", "way-back", "converted-mark"), point)
                computer.forget()
                self.assertEqual(computer.run("--boot"), 0)
                self.assertIsNone(computer.journal())
                self.assertEqual("systemctl --no-block reboot" in computer.story(), unfinished)
                self.assertIsNotNone(computer.read(WAY_BACK))

    def test_state_is_what_the_others_read(self) -> None:
        self.assertEqual((str(finish.MARK), str(finish.WAY_BACK)), ("run/caramos-convert/converted", WAY_BACK[1:]))
        self.assertEqual(cli.WAY_BACK, WAY_BACK)
        self.assertEqual(SEEDED, json.dumps(json.loads(SEEDED)))
        self.assertIn(LOTUS_SOURCE, FOUR)
        self.assertIsNotNone(engine)


if __name__ == "__main__":
    unittest.main()
