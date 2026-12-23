"""The files that move aside before the packages come, and back when they do not (design 4.6; TC-CONV-15, TC-MS-22). A
cut is a SIGKILL right before a write (caramos_convert.cut)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import BinaryIO

import cuts
from harness import PATH, require_tools

from caramos_convert import sources
from caramos_convert.journal import Journal, Move
from caramos_convert.view import CARAMOS, OWN

LISTS = Path("/etc/apt/sources.list.d")
KEY = Path("/etc/apt/keyrings/fcitx5-lotus.gpg")
LEDGER = Path("/var/lib/caramos-ota/migrations.json")
ALL = {OWN, CARAMOS, sources.MINT, sources.STATE}
STATE = "var/lib/caramos"
ASIDE = f"{STATE}/before-caramos"

def other_file_system(folder: Path) -> str:
    """A folder for temporary files that is on another file system than `folder`: a computer with a /var of its own."""
    for name in ("/dev/shm", "/tmp", "/var/tmp", os.path.expanduser("~")):
        if os.path.isdir(name) and os.access(name, os.W_OK) and os.stat(name).st_dev != folder.stat().st_dev:
            return name
    if os.environ.get("CI"):
        raise AssertionError("no second file system for the tests of two")
    raise unittest.SkipTest("no second file system here")


class SourcesCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-sources-")))
        (self.root / STATE).mkdir(parents=True)
        (self.root / STATE).chmod(0o755)

    def two_file_systems(self) -> None:
        """/var/lib/caramos on another one than /etc."""
        where = self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-var-", dir=other_file_system(self.root)))
        (self.root / STATE).rmdir()
        (self.root / STATE).symlink_to(where)

    def write(self, path: Path, content: str | bytes = "x\n", mode: int = 0o644) -> Path:
        target = self.root / path.relative_to("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode())
        target.chmod(mode)
        os.utime(target, ns=(1_700_000_000_123_456_789, 1_600_000_000_987_654_321))
        return target

    def journal(self, *items: tuple[Path, str]) -> Journal:
        return Journal(id="x", stage="caramos", edition="cinnamon", names=["x"], moves=sources.plan(self.root, list(items)))

    def person(self) -> Journal:
        """Two files of the person's, whose text is no UTF-8; one holds a password."""
        self.write(LISTS / "lotus.list", b"deb https://user:secret@fcitx5-lotus.pages.dev/apt/noble noble main # \xe9\n", 0o600)
        self.write(KEY, bytes(range(256)) * 5, 0o640)
        return self.journal((LISTS / "lotus.list", OWN), (KEY, OWN))

    def on_disk(self, move: Move) -> tuple[Path, Path]:
        return self.root / move.source.lstrip("/"), sources.place(self.root, move)

    def content(self) -> dict[str, tuple[str, int, bytes | str]]:
        """Also what is behind the link of two_file_systems()."""
        found = cuts.tree(self.root)
        behind = cuts.tree((self.root / STATE).resolve()) if (self.root / STATE).is_symlink() else {}
        return found | {f"{STATE}/{name}": value for name, value in behind.items()}


class MoveTests(SourcesCase):
    def check_there_and_back(self) -> None:
        journal = self.person()
        before = self.content()
        sources.move(self.root, journal, ALL)
        moved = self.content()
        for name, move in ((f"{LISTS}/lotus.list", "lotus.list"), (str(KEY), "fcitx5-lotus.gpg")):
            self.assertEqual(moved[f"{ASIDE}/apt/{move}"], before[name[1:]])
            self.assertNotIn(name[1:], moved)
        self.assertEqual([name for name in moved if name.endswith("part")], [])
        sources.put_back(self.root, journal, ALL)
        self.assertEqual(self.content(), before)

    def test_moved_and_put_back_byte_for_byte(self) -> None:
        self.check_there_and_back()

    def test_moved_and_put_back_across_file_systems(self) -> None:
        self.two_file_systems()
        self.check_there_and_back()

    def test_copy_is_never_wider_open(self) -> None:
        """Not even while it is written: the source may hold a password."""
        self.two_file_systems()
        modes = []

        def copy(source: BinaryIO, target: BinaryIO) -> None:
            modes.append(oct(os.fstat(target.fileno()).st_mode & 0o777))
            target.write(source.read())

        with unittest.mock.patch("shutil.copyfileobj", copy):
            sources.move(self.root, self.person(), ALL)
        self.assertEqual(modes, ["0o600", "0o600"])

    def test_copy_is_on_the_disk_before_the_old_one_goes(self) -> None:
        self.two_file_systems()
        self.write(KEY)
        journal = self.journal((KEY, OWN))
        events = []
        fsync, unlink = os.fsync, os.unlink

        def synced(descriptor: int) -> None:
            events.append(f"fsync {os.path.basename(os.readlink(f'/proc/self/fd/{descriptor}'))}")
            fsync(descriptor)

        def deleted(path: Path) -> None:
            events.append(f"unlink {Path(path).name}")
            unlink(path)

        with unittest.mock.patch("os.fsync", synced), unittest.mock.patch("os.unlink", deleted):
            sources.move(self.root, journal, ALL)
        last = events.index("unlink fcitx5-lotus.gpg")
        self.assertEqual(events[last - 2:last + 2],
                         ["fsync fcitx5-lotus.gpg.part", "fsync apt", "unlink fcitx5-lotus.gpg", "fsync keyrings"])

    def test_other_errors_are_not_hidden(self) -> None:
        journal = self.person()
        before = self.content()
        with (unittest.mock.patch("os.rename", side_effect=PermissionError(1, "Operation not permitted")),
              self.assertRaises(PermissionError)):
            sources.move(self.root, journal, ALL)
        self.assertEqual({name: value for name, value in self.content().items() if name in before}, before)

    def test_owner_goes_with_the_file(self) -> None:
        """To another file system the file is a copy. fakeroot stands in for root."""
        require_tools("fakeroot")
        self.two_file_systems()
        journal = self.person()
        old, new = self.on_disk(journal.moves[0])
        program = """
import os, sys
from pathlib import Path
from caramos_convert import sources
root, old, new = map(Path, sys.argv[1:])
os.chown(old, 1234, 5678)
os.chmod(old, 0o4640)
sources._copy(old, new)
state = os.stat(new)
print(state.st_uid, state.st_gid, oct(state.st_mode & 0o7777))
"""
        new.parent.mkdir(parents=True)
        command = ["sh", "-c", 'ulimit -n 1024; exec fakeroot "$@"', "sh", sys.executable, "-B", "-c", program]
        env = {"PATH": PATH, "PYTHONPATH": str(Path(sources.__file__).parents[1])}
        result = subprocess.run([*command, self.root, old, new], env=env, capture_output=True, text=True, check=False)
        self.assertEqual((result.stdout, result.stderr), ("1234 5678 0o4640\n", ""))

    def test_modes_of_the_folders(self) -> None:
        for umask in (0o077, 0):
            with self.subTest(umask=oct(umask)):
                self.write(LISTS / "lotus.list")
                self.write(LISTS / "official-package-repositories.list")
                self.write(LISTS / "caramos-ppa.sources")
                journal = self.journal((LISTS / "lotus.list", OWN), (LISTS / "caramos-ppa.sources", CARAMOS),
                                       (LISTS / "official-package-repositories.list", sources.MINT))
                previous = os.umask(umask)
                try:
                    sources.move(self.root, journal, ALL)
                finally:
                    os.umask(previous)
                aside = self.root / ASIDE
                self.assertEqual({path.name: oct(path.stat().st_mode & 0o7777) for path in (aside, *aside.iterdir())},
                                 {"before-caramos": "0o711", "apt": "0o700", "apt-mint": "0o700", "caramos": "0o700"})
                shutil.rmtree(aside)

    def test_each_kind_in_its_folder(self) -> None:
        """The way back names the files of `own` and no others, and never those of the folder apt-mint."""
        items = [(LISTS / "lotus.list", OWN), (LISTS / "official-package-repositories.list", sources.MINT),
                 (LISTS / "caramos-ppa.sources", CARAMOS), (Path("/etc/caramos-release"), sources.STATE), (LEDGER, sources.STATE)]
        for path, _ in items:
            self.write(path)
        journal = self.journal(*items)
        self.assertEqual([(move.source, move.to, move.kind) for move in journal.moves], [
            ("/etc/apt/sources.list.d/lotus.list", "before-caramos/apt/lotus.list", "own"),
            ("/etc/apt/sources.list.d/official-package-repositories.list",
             "before-caramos/apt-mint/official-package-repositories.list", "mint"),
            ("/etc/apt/sources.list.d/caramos-ppa.sources", "before-caramos/caramos/caramos-ppa.sources", "caramos"),
            ("/etc/caramos-release", "before-caramos/caramos/caramos-release", "state"),
            ("/var/lib/caramos-ota/migrations.json", "before-caramos/caramos/migrations.json", "state")])
        for kind in (sources.MINT, OWN, CARAMOS, sources.STATE):
            there = {move.source for move in journal.moves if self.on_disk(move)[0].exists()}
            sources.move(self.root, journal, {kind})
            gone = there - {move.source for move in journal.moves if self.on_disk(move)[0].exists()}
            self.assertEqual(gone, {move.source for move in journal.moves if move.kind == kind})
        sources.put_back(self.root, journal, {OWN, CARAMOS, sources.STATE})
        self.assertEqual([move.kind for move in journal.moves if self.on_disk(move)[1].exists()], ["mint"])
        self.assertEqual(sorted(os.listdir(self.root / ASIDE)), ["apt-mint"])

    def test_name_taken_gets_a_number(self) -> None:
        """An earlier conversion, or two files with one name in two folders."""
        self.write(Path(f"/{ASIDE}/apt/lotus.list"), "earlier\n")
        self.write(Path(f"/{ASIDE}/apt/lotus.list.2.part"), "earlier, and cut\n")
        for folder in ("/etc/apt/one", "/etc/apt/two"):
            self.write(Path(folder, "lotus.list"), f"{folder}\n")
        journal = self.journal((Path("/etc/apt/one/lotus.list"), OWN), (Path("/etc/apt/two/lotus.list"), OWN))
        self.assertEqual([move.to for move in journal.moves],
                         ["before-caramos/apt/lotus.list.3", "before-caramos/apt/lotus.list.4"])
        sources.move(self.root, journal, ALL)
        self.assertEqual([self.on_disk(move)[1].read_text() for move in journal.moves], ["/etc/apt/one\n", "/etc/apt/two\n"])
        self.assertEqual((self.root / ASIDE / "apt/lotus.list").read_text(), "earlier\n")

    def test_link_moves_as_a_link(self) -> None:
        """A dangling one too: dpkg would write the package's file through it."""
        for two in (False, True):
            with self.subTest(two_file_systems=two):
                if two:
                    self.two_file_systems()
                link = self.root / KEY.relative_to("/")
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to("../nowhere.gpg")
                journal = self.journal((KEY, OWN))
                sources.move(self.root, journal, ALL)
                self.assertEqual(os.readlink(self.on_disk(journal.moves[0])[1]), "../nowhere.gpg")
                sources.put_back(self.root, journal, ALL)
                self.assertEqual(os.readlink(link), "../nowhere.gpg")
                link.unlink()

    def test_file_that_went_away_meanwhile(self) -> None:
        journal = self.person()
        self.on_disk(journal.moves[0])[0].unlink()
        with self.assertLogs("caramos_convert", "WARNING") as logs:
            sources.move(self.root, journal, ALL)
        self.assertIn("/etc/apt/sources.list.d/lotus.list", "".join(logs.output))
        self.assertTrue(self.on_disk(journal.moves[1])[1].exists())

    def test_moved_only_once(self) -> None:
        """After a cut the packages may have brought their own file to the old path."""
        journal = self.person()
        sources.move(self.root, journal, ALL)
        for move in journal.moves:
            self.write(Path(move.source), "of the package\n")
        before = self.content()
        sources.move(self.root, journal, ALL)
        self.assertEqual(self.content(), before)

    def test_way_back_overwrites_nothing(self) -> None:
        journal = self.person()
        sources.move(self.root, journal, ALL)
        self.write(LISTS / "lotus.list", "new\n")
        with self.assertLogs("caramos_convert", "WARNING"):
            sources.put_back(self.root, journal, ALL)
        self.assertEqual((self.root / "etc/apt/sources.list.d/lotus.list").read_text(), "new\n")
        self.assertIn(b"secret", self.on_disk(journal.moves[0])[1].read_bytes())
        self.assertTrue((self.root / KEY.relative_to("/")).exists())


class CutTests(SourcesCase):
    def places(self) -> list[Path]:
        return [self.root / "etc", (self.root / STATE).resolve() / "before-caramos"]

    def restore(self, saved: Path) -> None:
        for number, place in enumerate(self.places()):
            shutil.rmtree(place, ignore_errors=True)
            if (saved / str(number)).exists():
                shutil.copytree(saved / str(number), place, symlinks=True)

    def sweep(self, what: str, points: str, after: str) -> int:
        """Cut `what` at every write, and run `after` then; the number of kills."""
        journal = self.person()
        if what == "put_back":
            sources.move(self.root, journal, ALL)
        with tempfile.TemporaryDirectory(prefix="caramos-convert-saved-") as saved:
            for number, place in enumerate(self.places()):
                if place.exists():
                    shutil.copytree(place, Path(saved, str(number)), symlinks=True)
            getattr(sources, after)(self.root, journal, ALL)
            end = self.content()
            for number in range(1, 100):
                self.restore(Path(saved))
                if not cuts.killed(f"{points}:{number}", getattr(sources, what), self.root, journal, ALL):
                    self.restore(Path("/nonexistent"))
                    return number - 1
                with self.subTest(what=what, after=after, cut=number):
                    for move in journal.moves:
                        self.check_one_file(move)
                    getattr(sources, after)(self.root, journal, ALL)
                    self.assertEqual(self.content(), end)
        raise AssertionError("it never ended by itself")

    def check_one_file(self, move: Move) -> None:
        """After a cut the file is at one of its two places, or whole in the copy, and nowhere wider open than it was."""
        old, new = self.on_disk(move)
        parts = [path for place in (old, new) for path in place.parent.glob(f"{place.name}*part")]
        self.assertNotEqual((old.exists(), new.exists()), (True, True))
        self.assertLessEqual(len(parts), 1)
        self.assertTrue(old.exists() or new.exists() or parts)
        allowed = 0o600 if old.name == "lotus.list" else 0o640
        for path in (old, new, *parts):
            if path.exists():
                self.assertEqual(path.stat().st_mode & 0o777 & ~allowed, 0, path)

    def test_cut_between_journal_and_move(self) -> None:
        """The journal has the file, and the file is still at its old place: the next run moves it."""
        self.assertEqual(self.sweep("move", "source-moved", after="move"), 2)

    def test_cut_between_journal_and_move_across_file_systems(self) -> None:
        """Copied, synced, the old one deleted, renamed: a cut after each of the four, for both files."""
        self.two_file_systems()
        self.assertEqual(self.sweep("move", "source-moved", after="move"), 8)

    def test_cut_way_back(self) -> None:
        """The journal is still there then: the next start begins the stage once more, or the undo goes on."""
        for after in ("move", "put_back"):
            self.assertEqual(self.sweep("put_back", "put-back", after=after), 3)
        self.two_file_systems()
        for after in ("move", "put_back"):
            self.assertEqual(self.sweep("put_back", "put-back", after=after), 9)


if __name__ == "__main__":
    unittest.main()
