"""The journal of a conversion: written so that a power cut never leaves half of it, read so that a broken one stops nobody
(design 4.6; TC-MS-22)."""

from __future__ import annotations

import ast
import json
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import cuts

from caramos_convert import cut, journal
from caramos_convert.journal import Journal, Move
from caramos_convert.mint_upgrade import MintUpgrade

IDENT = "0f2c1d6e-6a0b-4d5e-9a57-0d3c8f3f9b11"
MOVE = Move("/etc/apt/sources.list.d/lotus.list", "before-caramos/apt/lotus.list", "own")
UPGRADE = MintUpgrade("xia", "deb http://packages.linuxmint.com zena main\n", ("cinnamon",), before="0").record()
# As the plan has it (plan-phase-3.md, Task 4a).
FORM = {"schema": 1, "id": IDENT, "stage": "mint", "edition": "cinnamon", "names": ["caramos-desktop-cinnamon", "vlc"],
        "starts": 2, "upgrade": UPGRADE,
        "moves": [{"from": "/etc/apt/sources.list.d/lotus.list", "to": "before-caramos/apt/lotus.list", "kind": "own"}],
        "left_out": {"hw-probe": "why"}, "accounts": {"1000": "lan"}}


def example() -> Journal:
    return Journal(id=IDENT, stage="mint", edition="cinnamon", names=["caramos-desktop-cinnamon", "vlc"], starts=2,
                   upgrade=UPGRADE, moves=[MOVE], left_out={"hw-probe": "why"}, accounts={1000: "lan"})


class JournalCase(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-journal-")))
        self.path = self.root / "var/lib/caramos/converting"

    def broken(self, content: str | bytes) -> Journal:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(content if isinstance(content, bytes) else content.encode())
        found = journal.read(self.root)
        self.assertIsNotNone(found)
        return found


class JournalTests(JournalCase):
    def test_form(self) -> None:
        journal.write(self.root, example())
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), FORM)
        self.assertEqual(journal.read(self.root), example())

    def test_one_of_1_0_0(self) -> None:
        """It knows no accounts, and all the rest of it counts: only it has the old places of the files that moved aside."""
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({name: value for name, value in FORM.items() if name != "accounts"}), encoding="utf-8")
        old = example()
        old.accounts = {}
        self.assertEqual(old, journal.read(self.root))

    def test_exists_only_while_converting(self) -> None:
        """support.sh, the prerm and the runner ask whether the file is there, and nothing else."""
        self.assertIsNone(journal.read(self.root))
        journal.write(self.root, example())
        self.assertTrue(self.path.is_file())
        self.assertEqual(os.listdir(self.path.parent), ["converting"])
        # What a cut in the middle of a write leaves.
        journal.temporary(self.path).write_text("{", encoding="utf-8")
        journal.remove(self.root)
        self.assertEqual(os.listdir(self.path.parent), [])
        journal.remove(self.root)
        self.assertIsNone(journal.read(self.root))

    def test_modes(self) -> None:
        """The runner of every account reads this folder, whatever umask the service has."""
        previous = os.umask(0o077)
        try:
            journal.write(self.root, example())
        finally:
            os.umask(previous)
        self.assertEqual([oct(path.stat().st_mode & 0o777) for path in (self.path.parent, self.path)], ["0o755", "0o644"])

    def test_synced_before_renamed(self) -> None:
        journal.write(self.root, example())
        events: list[tuple[str, ...]] = []
        fsync, replace = os.fsync, os.replace

        def synced(descriptor: int) -> None:
            events.append(("fsync", os.path.basename(os.readlink(f"/proc/self/fd/{descriptor}"))))
            fsync(descriptor)

        def renamed(old: Path, new: Path) -> None:
            events.append(("rename", Path(old).name, Path(new).name))
            self.assertEqual(json.loads(Path(old).read_text(encoding="utf-8"))["stage"], "caramos")
            replace(old, new)

        changed = example()
        changed.stage = "caramos"
        with unittest.mock.patch("os.fsync", synced), unittest.mock.patch("os.replace", renamed):
            journal.write(self.root, changed)
        part = journal.temporary(self.path).name
        self.assertEqual(events, [("fsync", part), ("rename", part, "converting"), ("fsync", "caramos")])

    def test_new_folder_is_synced_too(self) -> None:
        with unittest.mock.patch("os.fsync", wraps=os.fsync) as fsync:
            journal.write(self.root, example())
        # The file, its folder, and the folder in which that one is new.
        self.assertEqual(fsync.call_count, 3)

    def test_broken_journal_is_stage_caramos(self) -> None:
        """The packages may be half there: "no journal" would leave the computer like that. install.stage_caramos makes a
        new one of it, which it tells by the missing names."""
        whole = json.dumps(FORM)
        for content in ("", "{", whole[:-20], "[]", "null", b"\xff\xfe", "[" * 200_000, *(
                json.dumps(FORM | change) for change in (
                    {"schema": 2}, {"id": ""}, {"id": 5}, {"stage": "look"}, {"edition": "mate"}, {"names": []},
                    {"names": "vlc"}, {"names": [1]}, {"starts": "2"}, {"starts": True}, {"upgrade": []}, {"moves": None},
                    {"upgrade": None}, {"upgrade": {"codename": "xia"}}, {"upgrade": UPGRADE | {"new": 1}},
                    {"moves": [{"from": "/etc/x", "kind": "own"}]}, {"moves": [{"from": "x", "to": "y", "kind": "other"}]},
                    {"moves": [FORM["moves"][0] | {"to": "../../etc/passwd"}]}, {"moves": [FORM["moves"][0] | {"from": "x"}]},
                    {"moves": [FORM["moves"][0] | {"from": 5}]}, {"moves": [FORM["moves"][0] | {"kind": "other"}]},
                    {"moves": [FORM["moves"][0] | {"kind": []}]}, {"moves": 5}, {"moves": ["x"]},
                    {"left_out": None}, {"left_out": ["hw-probe"]}, {"left_out": {"hw-probe": 5}},
                    {"accounts": None}, {"accounts": {"x": "lan"}}, {"accounts": {"1000": 5}},
                ))):
            with self.subTest(content=content[:300]):
                found = self.broken(content)
                self.assertEqual((found.stage, found.names, found.moves), ("caramos", [], []))
                found.starts += 1
                journal.write(self.root, found)
                self.assertEqual(journal.read(self.root).names, [])

    def test_broken_journal_keeps_its_starts(self) -> None:
        """Three starts without success, and the login comes (Task 4b): also with a journal that nobody can read."""
        self.assertEqual(self.broken(json.dumps(FORM | {"moves": None})).starts, 2)
        found = self.broken("{")
        for start in (1, 2, 3):
            found.starts += 1
            journal.write(self.root, found)
            found = journal.read(self.root)
            self.assertEqual(found.starts, start)

    def test_folder_in_its_place(self) -> None:
        self.path.mkdir(parents=True)
        self.assertEqual(journal.read(self.root).stage, "caramos")


class CutTests(JournalCase):
    NAMES = ("journal", "source-moved", "source-moved", "accounts")

    def passed(self, where: str, root: Path | None = None) -> tuple[bool, list[str]]:
        """Whether a process that comes to NAMES was killed, and the points that it came past."""
        record = self.root / "record"
        record.write_text("", encoding="utf-8")

        def walk() -> None:
            for name in self.NAMES:
                cut.point(name, root or self.root)
                with record.open("a", encoding="utf-8") as file:
                    file.write(f"{name}\n")

        return cuts.killed(where, walk), record.read_text(encoding="utf-8").split()

    def test_kills_at_its_name_and_number(self) -> None:
        for where, number in (("journal", 0), ("source-moved", 1), ("source-moved:1", 1), ("source-moved:2", 2),
                              ("accounts", 3)):
            with self.subTest(cut=where):
                self.assertEqual(self.passed(where), (True, list(self.NAMES[:number])))
        for where in ("", "source-moved:3", "before-apt"):
            self.assertEqual(self.passed(where), (False, list(self.NAMES)))

    def test_never_on_a_real_computer(self) -> None:
        for root in ("/", "//", "/usr/.."):
            self.assertFalse(self.passed("journal", Path(root))[0])

    def test_every_point_is_named(self) -> None:
        with self.assertRaisesRegex(ValueError, "nosuch"):
            cut.point("nosuch", self.root)
        called, written = set(), set()
        for path in sorted(Path(cut.__file__).parent.glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and ast.unparse(node.func) == "cut.point":
                    called.update(arg.value for arg in node.args if isinstance(arg, ast.Constant))
                elif isinstance(node, ast.Constant) and path.name != "cut.py":
                    written.add(node.value)
        self.assertEqual((called - set(cut.POINTS), set(cut.POINTS) - written), (set(), set()))
        self.assertEqual(len(cut.POINTS), len(set(cut.POINTS)))


if __name__ == "__main__":
    unittest.main()
