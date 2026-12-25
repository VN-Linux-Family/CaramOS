"""lib/patches.sh: CaramOS's changes to files of other packages, as patches on diverted files that a trigger applies again
after every update of the owner (TC-MS-08, 09, 10). Real dpkg calls in a fake root; uninterrupted, killed before each
command that changes a file, and with each such command failing.

The owner stands for cinnamon-common: a.js has the patch big-icons; b.js and c.js are the group clock, in which c.js
calls a function that the patch adds to b.js. The desktop must never have the patched c.js next to a b.js without it.

`make test` runs three of the fourteen sweeps, and watches single calls at every moment (watching_points).
CARAMOS_SWEEPS=all runs them all (diversion-sweeps.yml): set it after a change of lib/patches.sh or lib/divert.sh.
"""

from __future__ import annotations

import difflib
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest import mock

import fakepkg
import realfiles
from fakepkg import LIB, Content, composed_deb, failpoints, make_deb
from harness import KILLED, FakeRoot, pool_workers
from test_divert import PURGE, DivertCase, copy_of, dpkg_divert, failing_points, frozen_points, snapshot

ALL_SWEEPS = os.environ.get("CARAMOS_SWEEPS") == "all"
OWNER = "cinnamon-common"
# In this folder dpkg lists the diversion of b.js before that of c.js, so its order is the wrong one for the way back.
JS = "/usr/share/cinnamon/js/ui"
A, B, C = f"{JS}/a.js", f"{JS}/b.js", f"{JS}/c.js"
TARGETS = (A, B, C)
LINES = f"big-icons {A} {OWNER}\nclock {B} {OWNER}\nclock {C} {OWNER}\n"
# The clock as a name of three files, a.js the last one.
THREE_LINES = f"clock {B} {OWNER}\nclock {C} {OWNER}\nclock {A} {OWNER}\n"
CONFIGURE = ("--configure", "-a")
# What the patches change, and what they make of it.
SIZE, BIG = "let size = 16;\n", "let size = 24;\n"
FUNCTION = "function clockText() { return 'lunar'; }\n"
OLD_FUNCTION = "function clockText() { return 'red'; }\n"  # an older form on 1.x machines
RENAMED_FUNCTION = "function lunarText() { return 'lunar'; }\n"  # what the old c.js does not find
OWN_CALL = "label.text = `${date} lunar`;\n"  # needs nothing of b.js
RECORD = "/var/lib/caramos/patches/ours"
CALL, PATCHED_CALL = "label.text = date;\n", "label.text = clockText();\n"
NEW_TOP = "// 6.6.9\n"
NEWER_TOP = "// 6.8.0\n"
MISSING_PATCH = 'patch() { echo "patch: command not found" >&2; return 127; }\n'
WORKFLOW = Path(__file__).resolve().parents[3] / ".github/workflows/diversion-sweeps.yml"


def owner_text(name: str, *, top: str = "", edit: int | None = None) -> str:
    """A file of the owner, 30 lines. `top`: a line that a new version adds at the top; `edit`: a line it changes."""
    lines = [f"// {name} line {number}\n" for number in range(1, 31)]
    lines[14] = {"a": SIZE, "b": lines[14], "c": CALL}[name]
    if edit is not None:
        lines[edit - 1] = f"// {name} line {edit}, changed upstream\n"
    return top + "".join(lines)


def patched_text(name: str, text: str, *, size: str = BIG, function: str = FUNCTION) -> str:
    if name == "a":
        return text.replace(SIZE, size)
    if name == "b":
        return text.replace("// b line 10\n", f"// b line 10\n{function}")
    return text.replace(CALL, PATCHED_CALL)


def diff(before: str, after: str) -> str:
    return "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), "a/file", "b/file"))


def patches(series: str = "6.6", *, size: str = BIG) -> dict[str, str]:
    """The patch files of both names for one series."""
    texts = {name: owner_text(name) for name in "abc"}
    return {
        f"{group}/{series}/{name}.js.patch": diff(texts[name], patched_text(name, texts[name], size=size))
        for group, name in (("big-icons", "a"), ("clock", "b"), ("clock", "c"))
    }


def three_patches() -> dict[str, str]:
    """The patch files of THREE_LINES."""
    return {f"clock/{path.partition('/')[2]}": text for path, text in patches().items()}


def next_versions() -> dict[str, dict[str, object]]:
    """What a later version of our package can do to the lines of the clock, as keywords of PatchCase.ours()."""
    big = f"big-icons {A} {OWNER}\n"
    b, c = owner_text("b"), owner_text("c")
    renamed = {"clock/6.6/b.js.patch": diff(b, patched_text("b", b, function=RENAMED_FUNCTION))}
    alone = {"clock/6.6/c.js.patch": diff(c, c.replace(CALL, OWN_CALL))}
    icons = {path: text for path, text in patches().items() if path.startswith("big-icons/")}
    moon = {path.replace("clock/", "moon/"): text for path, text in patches().items()}
    # The same lines, other patches: the callee has another function, and the caller calls that one.
    other = {
        "clock/6.6/b.js.patch": diff(b, patched_text("b", b, function=RENAMED_FUNCTION)),
        "clock/6.6/c.js.patch": diff(c, c.replace(CALL, "label.text = lunarText();\n")),
    }
    local = LINES.replace(f"{B} {OWNER}", f"{B} {OWNER} local:.distrib").replace(
        f"{C} {OWNER}", f"{C} {OWNER} local:.distrib"
    )
    return {
        "drops the name": {"lines": big, "patch_files": icons},
        "drops the callee": {"lines": f"{big}clock {C} {OWNER}\n", "patch_files": icons | alone},
        "drops the caller": {"lines": f"{big}clock {B} {OWNER}\n", "patch_files": icons | renamed},
        "changes the suffix": {"lines": local},
        "changes the name": {"lines": LINES.replace("clock", "moon"), "patch_files": moon},
        "has no patches": {"lines": ""},
        "changes the patches": {"patch_files": icons | other},
    }


def owner_files(
    *, top: str = "", edits: dict[str, int] | None = None, mode: int = 0o644, names: str = "abc"
) -> dict[str, Content]:
    edits = edits or {}
    return {f"{JS}/{name}.js": (owner_text(name, top=top, edit=edits.get(name)), mode) for name in names}


def former() -> dict[str, str]:
    """What a 1.x machine may have: a.js patched as today, b.js an older form, c.js patched as today."""
    texts = {name: owner_text(name) for name in "abc"}
    return {
        A: patched_text("a", texts["a"]),
        B: patched_text("b", texts["b"], function=OLD_FUNCTION),
        C: patched_text("c", texts["c"]),
    }


# The diff from the owner's b.js to its older form.
RED = {"clock/6.6/b.js.1x-red.patch": diff(owner_text("b"), patched_text("b", owner_text("b"), function=OLD_FUNCTION))}


# Another older form, of which only the checksum of its marked lines is kept: a block after a line, with an empty line
# before it and one in it, and a block without them.
BLOCKS = (
    "// CARAMOS_CLOCK_START: older\nfunction clockText() { return 'red'; }\n\n// CARAMOS_CLOCK_END\n",
    "    // CARAMOS_CLOCK_START\n    old();\n    // CARAMOS_CLOCK_END\n",
)
BLOCKS_SHA256 = hashlib.sha256("".join(BLOCKS).encode()).hexdigest()
LISTED = {"clock/6.6/b.js.1x-blocks": f"# the older forms of b.js\n{'0' * 64}  another\n{BLOCKS_SHA256}  the red one\n"}


def with_blocks(text: str) -> str:
    """b.js with BLOCKS, as a 1.x machine has it."""
    text = text.replace("// b line 10\n", f"// b line 10\n\n{BLOCKS[0]}")
    return text.replace("// b line 20\n", f"// b line 20\n{BLOCKS[1]}")


def failing_commands() -> str:
    """failing_points() of test_divert, with patch failing as on a full or read-only disk: exit status 2. (1 is patch's
    own "it does not fit", which the library answers with the owner's files, as it should.)"""
    text = failing_points()
    old = "patch() { caramos_qa_point || return 1;"
    if old not in text:
        raise AssertionError(f"failing_points() has no {old!r} any more: adapt failing_commands")
    return text.replace(old, "patch() { caramos_qa_point || return 2;")


def failing_from_a_command_on() -> str:
    """failing_commands(), but every command from the n-th on fails: a disk that is full stays full. Deleting works."""
    text = failing_commands()
    old = '[ "$qa_count" = "$QA_KILL_AT" ] || return 0'
    if old not in text:
        raise AssertionError(f"fakepkg.FAILPOINTS has no {old!r} any more: adapt failing_from_a_command_on")
    return text.replace(old, '[ "$qa_count" -ge "$QA_KILL_AT" ] || return 0') + 'rm() { command rm "$@"; }\n'


def watching_points(
    caller: str = C, call: str = "clockText()", callee: str = B, function: str = "function clockText"
) -> str:
    """fakepkg.FAILPOINTS, and before every command that changes a file a look at two files, the clock group's: a c.js
    that calls clockText() next to a b.js without it, at the targets or at their diverted names, is a line in the file
    caramos-qa-broken. What a sweep finds in many calls, for one order of writes, in a single one."""
    old = "caramos_qa_point() {\n"
    if old not in fakepkg.FAILPOINTS:
        raise AssertionError(f"fakepkg.FAILPOINTS has no {old!r} any more: adapt watching_points")
    return fakepkg.FAILPOINTS.replace(
        old,
        f"""{old}\
    echo look >> "$TMPDIR/caramos-qa-looks"
    for qa_name in "" .real; do
        if grep -qs '{call}' "$DPKG_ROOT{caller}$qa_name" && ! grep -qs '{function}' "$DPKG_ROOT{callee}$qa_name"
        then echo "{Path(caller).name}$qa_name calls what {Path(callee).name} lacks" >> "$TMPDIR/caramos-qa-broken"; fi
    done
""",
    )


def without_patches_sums(record: str) -> str:
    """The lines of a record without their last field, the md5 of the name's patches, which each line must have."""
    lines = record.splitlines(True)
    if not all(re.search(r" [0-9a-f]{32}\n$", line) for line in lines):
        raise AssertionError(f"a line of the record lacks the md5 of its patches:\n{record}")
    return "".join(line[:-34] + "\n" for line in lines)


def recorded_points() -> str:
    """watching_points(), and a line also for every moment in which a file of the clock is patched and the record does
    not say so."""
    old = '    echo look >> "$TMPDIR/caramos-qa-looks"\n'
    return watching_points().replace(
        old,
        f"""{old}\
    if grep -qs clockText "$DPKG_ROOT{B}" "$DPKG_ROOT{C}" && ! grep -qs '^clock patched' "$DPKG_ROOT{RECORD}"
    then echo "the record does not say that the clock is patched" >> "$TMPDIR/caramos-qa-broken"; fi
""",
    )


def frozen_too(path: str, **how: bool) -> str:
    """What frozen_points() of test_divert adds to the points of any kind: also to those with which commands fail."""
    text = frozen_points(path, **how).removeprefix(fakepkg.FAILPOINTS)
    return text.replace("caramos_qa_point;", "caramos_qa_point || return 1;")


def md5(text: str | bytes) -> str:
    return hashlib.md5(text.encode() if isinstance(text, str) else text).hexdigest()


def whole(files: dict[str, tuple[str, int, str]]) -> list[str]:
    """What is wrong with the desktop at this moment: a target without content, or the patched c.js next to a b.js
    without the function that it calls; and patch's own leftovers."""
    problems = []
    for target in TARGETS:
        entry = files.get(target)
        if entry is None or entry[0] != "file" or not entry[2]:
            problems.append(f"{target} is {entry}")
    b, c = (files.get(target, ("", 0, ""))[2] for target in (B, C))
    if "clockText()" in c and "function clockText" not in b:
        problems.append("c.js calls clockText(), which b.js does not have")
    problems += [f"{path} is left" for path in files if path.endswith((".rej", ".orig"))]
    return problems


class PatchCase(DivertCase):
    def owner_deb(
        self, version: str = "6.6.4+zena", files: dict[str, Content] | None = None, name: str = OWNER
    ) -> Path:
        files = files or owner_files()
        return self.deb(lambda folder: make_deb(folder, name, files, version=version), name, files, version)

    def update(self, **kwargs: object) -> Path:
        """The owner's next version; by default it adds a line at the top of each file, and the patches still fit."""
        return self.owner_deb("6.6.9+zena", owner_files(**kwargs) if kwargs else owner_files(top=NEW_TOP))  # type: ignore[arg-type]

    def ours(  # type: ignore[override]
        self,
        version: str = "1",
        *,
        lines: str = LINES,
        patch_files: dict[str, str] | None = None,
        points: str = fakepkg.FAILPOINTS,
    ) -> Path:
        areas = {"20-x.patches": lines} if lines else {}
        files = patch_files or patches()

        def make(folder: Path) -> Path:
            with mock.patch.object(fakepkg, "FAILPOINTS", points):
                return failpoints(
                    composed_deb(folder, "ours", {}, version=version, areas=areas, patch_files=files), folder
                )

        return self.deb(make, "ours", version, areas, files, points)

    def assertPatched(self, root: FakeRoot, **owner: str) -> None:
        """Every target is the patched form of the owner's file that is diverted to .real."""
        for name in "abc":
            target = f"{JS}/{name}.js"
            real = root.read(f"{target}.real")
            self.assertEqual(real, owner.get(name, real))
            self.assertEqual(root.read(target), patched_text(name, real), target)

    def assertWhole(self, root: FakeRoot) -> None:
        self.assertEqual(whole(snapshot(root)), [])

    def taken(self, root: FakeRoot, *diversion: str) -> None:
        """Somebody ended our diversion of c.js, made this one, and has a file of their own there."""
        (root.base / C.lstrip("/")).unlink()
        dpkg_divert(root, "--package", "ours", "--rename", "--remove", C)
        dpkg_divert(root, *diversion)
        root.write(C, "somebody's\n")

    def three(self, version: str = "1", *, points: str = fakepkg.FAILPOINTS) -> Path:
        return self.ours(version, lines=THREE_LINES, patch_files=three_patches(), points=points)

    def third_taken(self) -> FakeRoot:
        """A name of three patched files, of which another package has diverted the third since."""
        root = self.root(self.owner_deb(), self.three())
        self.assertPatched(root)
        (root.base / A.lstrip("/")).unlink()
        dpkg_divert(root, "--package", "ours", "--rename", "--remove", A)
        dpkg_divert(root, "--package", "other", "--rename", "--divert", f"{A}.other", "--add", A)
        root.write(A, "somebody's\n")
        return root

    def assertNeverBroken(self, root: FakeRoot) -> None:
        """Since the last look: with a package of watching_points(), no moment had a caller without its callee."""
        looks, broken = (root.base / "tmp" / name for name in ("caramos-qa-looks", "caramos-qa-broken"))
        self.assertTrue(looks.exists(), "no script had watching_points()")
        looks.unlink()
        self.assertEqual(broken.read_text(encoding="utf-8") if broken.exists() else "", "")

    def owners_updates(self, root: FakeRoot) -> Iterator[tuple[str, dict[str, str]]]:
        """Two updates of the owner, one after the other: what each call prints, and the texts of its files."""
        for version, top in (("6.6.9+zena", NEW_TOP), ("6.8.0+zena", NEWER_TOP)):
            result = self.ok(root.dpkg("--install", str(self.owner_deb(version, owner_files(top=top)))))
            yield result.stdout, {name: owner_text(name, top=top) for name in "abc"}

    def temporaries(self, root: FakeRoot) -> list[str]:
        return [path for path in snapshot(root) if ".caramos-" in path]


class ApplyTests(PatchCase):
    def test_ms08_owner_update_is_patched_again(self) -> None:
        root = self.root(self.owner_deb())
        result = root.install(self.ours())
        self.assertIn("patch: applied big-icons (6.6)\npatch: applied clock (6.6)\n", result.stdout)
        self.assertEqual(root.diversions(), {target: (f"{target}.real", "ours") for target in TARGETS})
        for target in TARGETS:
            self.assertEqual(md5(root.read(f"{target}.real")), md5(owner_files()[target][0]))
        self.assertPatched(root)
        result = self.ok(root.dpkg("--install", str(self.update())))
        self.assertIn("patch: applied big-icons (6.6)\n", result.stdout)
        self.assertPatched(root, a=owner_text("a", top=NEW_TOP))
        self.assertTrue(root.read(B).startswith(NEW_TOP))
        self.assertEqual(root.status("ours"), "ii")
        self.assertEqual(self.temporaries(root), [])

    def test_both_upgraded_in_one_run(self) -> None:
        # Ticket H-1268: Cinnamon and the CaramOS package in one apt run, in either order.
        update = self.update()
        for order in ("owner first", "ours first"):
            with self.subTest(order):
                root = self.root(self.owner_deb(), self.ours())
                new = self.ours("2")
                debs = (update, new) if order == "owner first" else (new, update)
                self.ok(root.dpkg("--install", *map(str, debs)))
                self.assertPatched(root, a=owner_text("a", top=NEW_TOP))
                self.assertEqual((root.status("ours"), root.status(OWNER)), ("ii", "ii"))

    def test_ms09_patch_does_not_fit(self) -> None:
        root = self.root(self.owner_deb(), self.ours())
        result = self.ok(root.dpkg("--install", str(self.update(edits={"a": 14}))))
        self.assertIn("patch: skipped big-icons, using upstream\n", result.stdout)
        self.assertIn("patch: applied clock (6.6)\n", result.stdout)
        self.assertEqual(root.read(A), root.read(f"{A}.real"))
        self.assertEqual(root.read(A), owner_text("a", edit=14))
        self.assertEqual(root.read(C), patched_text("c", owner_text("c")))
        self.assertEqual((root.status("ours"), root.status(OWNER)), ("ii", "ii"))

    def test_group_all_or_none(self) -> None:
        root = self.root(self.owner_deb(), self.ours())
        result = self.ok(root.dpkg("--install", str(self.update(edits={"b": 9}))))
        self.assertEqual(result.stdout.count("clock"), 1, result.stdout)
        self.assertIn("patch: skipped clock, using upstream\n", result.stdout)
        self.assertEqual(root.read(B), owner_text("b", edit=9))
        self.assertEqual(root.read(C), owner_text("c"))
        self.assertEqual(root.read(A), patched_text("a", owner_text("a")))

    def test_series_by_version(self) -> None:
        files = patches() | patches("6.10", size="let size = 32;\n")
        for version, series in (("6.8.0", "6.6"), ("6.10.1", "6.10"), ("1:6.10.1+zena", "6.10"), ("6.5.2", None)):
            with self.subTest(version=version):
                root = self.root(self.owner_deb(version))
                result = root.install(self.ours(patch_files=files))
                if series is None:
                    self.assertIn("patch: skipped big-icons, using upstream\n", result.stdout)
                    self.assertEqual(root.read(A), owner_text("a"))
                    continue
                self.assertIn(f"patch: applied big-icons ({series})\n", result.stdout)
                size = "let size = 32;\n" if series == "6.10" else BIG
                self.assertEqual(root.read(A), patched_text("a", owner_text("a"), size=size))

    def test_newest_of_the_older_series(self) -> None:
        # Two older ones: 6.8 before 6.6, and 6.10 before 6.6 and 6.8, whatever order the shell lists them in. And an
        # older major: 6.x under a 7.0, whose minor is smaller.
        sizes = {series: f"let size = {size};\n" for series, size in (("6.6", 24), ("6.8", 28), ("6.10", 32))}
        files: dict[str, str] = {}
        for series, size in sizes.items():
            files |= patches(series, size=size)
        for version, held, series in (
            ("6.9.0", ("6.6", "6.8", "6.10"), "6.8"),
            ("6.12~beta1", ("6.6", "6.8", "6.10"), "6.10"),
            ("7.0.1", ("6.6", "6.8"), "6.8"),
        ):
            with self.subTest(version=version):
                root = self.root(self.owner_deb(version))
                some = {path: text for path, text in files.items() if path.split("/")[1] in held}
                result = root.install(self.ours(patch_files=some))
                self.assertIn(f"patch: applied big-icons ({series})\n", result.stdout)
                self.assertEqual(root.read(A), patched_text("a", owner_text("a"), size=sizes[series]))

    def test_owner_leaves_one_file_out(self) -> None:
        # The other one follows its owner, and comes to c.js before b.js as always.
        for left_out, stays in (("b", "c"), ("c", "b")):
            with self.subTest(left_out=left_out):
                root = self.root(self.owner_deb(), self.ours(points=watching_points()))
                update = self.owner_deb("6.6.9+zena", owner_files(top=NEW_TOP, names=f"a{stays}"))
                result = self.ok(root.dpkg("--install", str(update)))
                self.assertNeverBroken(root)
                self.assertIn("patch: skipped clock, using upstream\n", result.stdout)
                self.assertEqual(root.read(f"{JS}/{stays}.js"), owner_text(stays, top=NEW_TOP))
                self.assertMissing(root, f"{JS}/{left_out}.js")
                self.assertEqual(root.read(A), patched_text("a", owner_text("a", top=NEW_TOP)))
                self.ok(root.dpkg("--install", str(self.owner_deb("6.8.0+zena", owner_files(top=NEWER_TOP)))))
                self.assertPatched(root, **{name: owner_text(name, top=NEWER_TOP) for name in "abc"})

    def test_order_of_the_writes(self) -> None:
        # In one call each what the sweeps show in many: at no moment a caller without its callee.
        root = self.root(self.owner_deb())
        root.install(self.ours(points=watching_points()))
        self.assertNeverBroken(root)
        for update in (self.update(), self.owner_deb("6.8.0+zena", owner_files(edits={"b": 9}))):
            self.ok(root.dpkg("--install", str(update)))
            self.assertNeverBroken(root)
        self.assertEqual(root.read(C), owner_text("c"))

    def test_mode_kept(self) -> None:
        root = self.root(self.owner_deb(files=owner_files(mode=0o755)), self.ours())
        for target in TARGETS:
            self.assertEqual(snapshot(root)[target][1], 0o755, target)
        self.ok(root.dpkg("--install", str(self.update(top=NEW_TOP, mode=0o750))))
        for target in TARGETS:
            self.assertEqual(snapshot(root)[target][1], 0o750, target)

    def test_new_mode_alone(self) -> None:
        # An update that changes only the mode, for patched files and for the owner's own.
        root = self.root(self.owner_deb(), self.ours())
        for version, mode, edits in (
            ("6.6.5", 0o755, {}),
            ("6.6.6", 0o755, {"a": 14, "b": 9}),
            ("6.6.7", 0o644, {"a": 14, "b": 9}),
        ):
            self.ok(root.dpkg("--install", str(self.owner_deb(version, owner_files(mode=mode, edits=edits)))))
            for target in TARGETS:
                self.assertEqual(snapshot(root)[target][1], mode, (version, target))
        self.assertEqual(root.read(C), owner_text("c"))

    def test_owner_ships_a_link(self) -> None:
        # c.js moves to lib/c.js, with a link at its old path: the link is what the owner ships. Then a file again.
        root = self.root(self.owner_deb(), self.ours(points=watching_points()))
        moved = owner_files(top=NEW_TOP, names="ab")
        moved |= {C: ("lib/c.js",), f"{JS}/lib/c.js": owner_text("c", top=NEW_TOP)}
        result = self.ok(root.dpkg("--install", str(self.owner_deb("6.6.9+zena", moved))))
        self.assertNeverBroken(root)
        self.assertIn("patch: skipped clock, using upstream\n", result.stdout)
        self.assertLink(root, C, "lib/c.js")
        self.assertEqual((root.read(B), root.read(C)), (owner_text("b", top=NEW_TOP), owner_text("c", top=NEW_TOP)))
        self.assertEqual(root.read(A), patched_text("a", owner_text("a", top=NEW_TOP)))
        purged = self.copy(root)
        self.ok(purged.dpkg("--purge", "ours"))
        self.assertSame(purged, self.root(self.owner_deb("6.6.9+zena", moved)))
        self.ok(root.dpkg("--install", str(self.owner_deb("6.8.0+zena", owner_files(top=NEWER_TOP)))))
        self.assertPatched(root, c=owner_text("c", top=NEWER_TOP))

    def test_link_of_a_person(self) -> None:
        # A person had put a link to their own file in the place of a.js: it stays, until the owner's next update.
        root = self.root(self.owner_deb())
        root.write("/home/lan/a.js", "a file of Lan\n")
        (root.base / A.lstrip("/")).unlink()
        (root.base / A.lstrip("/")).symlink_to("/home/lan/a.js")
        before = snapshot(root)
        result = root.install(self.ours())
        self.assertIn("patch: skipped big-icons, using upstream\n", result.stdout)
        self.assertLink(root, A, "/home/lan/a.js")
        purged = self.copy(root)
        self.ok(purged.dpkg("--purge", "ours"))
        self.assertSame(purged, before)
        self.ok(root.dpkg("--install", str(self.update())))
        self.assertPatched(root, a=owner_text("a", top=NEW_TOP))
        self.assertEqual(root.read("/home/lan/a.js"), "a file of Lan\n")

    def test_fail_at_postinst_then_configure(self) -> None:
        root = self.root(self.owner_deb())
        self.assertNotEqual(root.dpkg("--install", str(self.ours()), fail_at="postinst").returncode, 0)
        self.assertEqual(root.read(A), owner_text("a"))
        self.ok(root.dpkg(*CONFIGURE))
        self.assertPatched(root)

    def test_owner_only_unpacked(self) -> None:
        # The trigger runs before the owner is configured: dpkg's records are of the unpacked version.
        root = self.root(self.owner_deb(), self.ours())
        self.ok(root.dpkg("--unpack", str(self.update())))
        self.assertEqual(root.status(OWNER), "iU")
        self.assertPatched(root, a=owner_text("a", top=NEW_TOP))
        self.ok(root.dpkg(*CONFIGURE))
        self.assertPatched(root, a=owner_text("a", top=NEW_TOP))

    def test_owner_downgraded(self) -> None:
        root = self.root(self.update(), self.ours())
        self.ok(root.dpkg("--install", "--force-downgrade", str(self.owner_deb())))
        self.assertPatched(root, a=owner_text("a"))

    def test_two_owners_in_one_run(self) -> None:
        nemo = "/usr/share/nemo/actions/x.js"
        lines = LINES + f"menu {nemo} nemo-data\n"
        files = patches() | {"menu/6.6/x.js.patch": diff(owner_text("a"), patched_text("a", owner_text("a")))}
        root = self.root(self.owner_deb(), self.owner_deb("6.6.3", {nemo: owner_text("a")}, "nemo-data"))
        root.install(self.ours(lines=lines, patch_files=files))
        self.assertEqual(root.read(nemo), patched_text("a", owner_text("a")))
        updates = (self.update(), self.owner_deb("6.6.4", {nemo: "// new\n" + owner_text("a")}, "nemo-data"))
        result = self.ok(root.dpkg("--install", *map(str, updates)))
        self.assertIn("patch: applied menu (6.6)\n", result.stdout)
        self.assertEqual(root.read(nemo), patched_text("a", "// new\n" + owner_text("a")))
        self.assertPatched(root, a=owner_text("a", top=NEW_TOP))

    def test_owner_not_installed(self) -> None:
        root = self.root(self.ours())
        self.assertEqual([path for path in snapshot(root) if path.startswith("/usr/share/cinnamon")], [])
        self.ok(root.dpkg("--install", str(self.owner_deb())))
        self.assertPatched(root)
        result = self.ok(root.dpkg("--purge", OWNER))
        self.assertNotIn("patch:", result.stdout)
        self.assertEqual([path for path in snapshot(root) if path.startswith("/usr/share/cinnamon")], [])
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root())

    def test_dropped_patch_is_undone(self) -> None:
        root = self.root(self.owner_deb(), self.ours())
        lines = f"clock {B} {OWNER}\nclock {C} {OWNER}\n"
        self.ok(root.dpkg("--install", str(self.ours("2", lines=lines))))
        self.assertEqual(root.read(A), owner_text("a"))
        self.assertNotIn(A, root.diversions())
        self.assertMissing(root, f"{A}.real")
        self.assertEqual(root.read(C), patched_text("c", owner_text("c")))

    def test_patch_missing(self) -> None:
        # The owner's files are tried once, and dpkg goes on: the desktop is the new one, without our changes.
        root = self.root(self.owner_deb(), self.ours())
        missing = watching_points() + MISSING_PATCH
        root.install(self.ours("2", points=missing))
        self.assertNeverBroken(root)
        result = self.ok(root.dpkg("--install", str(self.update())))
        self.assertIn("patch: big-icons failed, using upstream\n", result.stdout)
        self.assertIn("patch: clock failed, using upstream\n", result.stdout)
        for name in "abc":
            self.assertEqual(root.read(f"{JS}/{name}.js"), owner_text(name, top=NEW_TOP))
        self.assertEqual(self.temporaries(root), [])
        self.assertEqual(root.status("ours"), "ii")
        self.ok(root.dpkg("--install", str(self.ours("3"))))
        self.assertPatched(root, a=owner_text("a", top=NEW_TOP))

    def test_failure_over_edited_files(self) -> None:
        # The diverted files are not the owner's, here an older form of ours: they are no better than what is there.
        root = self.root(self.owner_deb())
        for target, text in former().items():
            root.write(target, text)
        result = root.install(self.ours(patch_files=patches() | RED, points=watching_points() + MISSING_PATCH))
        self.assertIn("patch: clock failed, its files stay as they are\n", result.stdout)
        self.assertEqual({target: root.read(target) for target in TARGETS}, former())
        self.assertNeverBroken(root)


class FormerFormTests(PatchCase):
    """Files that CaramOS 1.x changed in place, before the packages came."""

    def machine(self, forms: dict[str, str]) -> FakeRoot:
        root = self.root(self.owner_deb())
        for target, text in forms.items():
            root.write(target, text)
        return root

    def test_known_1x_form_is_undone_first(self) -> None:
        root = self.machine(former())
        purged = self.copy(root)
        result = root.install(self.ours(patch_files=patches() | RED, points=watching_points()))
        self.assertNeverBroken(root)
        self.assertNotIn("waiting", result.stdout)
        self.assertPatched(root, **{name: owner_text(name) for name in "abc"})
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root(self.owner_deb()))
        # Purged right away, before a configure: the same.
        self.ok(purged.dpkg("--unpack", str(self.ours(patch_files=patches() | RED))))
        self.ok(purged.dpkg("--purge", "ours"))
        expected = self.machine(former())
        self.assertSame(purged, expected)

    def test_a_form_known_by_its_checksum_is_undone_first(self) -> None:
        # The owner's file has two empty lines one after the other, and one at its end: they stay.
        text = owner_text("b").replace("// b line 5\n", "// b line 5\n\n\n") + "\n"
        root = self.root(self.owner_deb(files=owner_files() | {B: (text, 0o644)}))
        for target, content in (former() | {B: with_blocks(text)}).items():
            root.write(target, content)
        purged = self.copy(root)
        result = root.install(self.ours(patch_files=patches() | LISTED, points=watching_points()))
        self.assertNeverBroken(root)
        self.assertNotIn("waiting", result.stdout)
        self.assertPatched(root, a=owner_text("a"), b=text, c=owner_text("c"))
        self.assertEqual(self.temporaries(root), [])
        self.ok(purged.dpkg("--unpack", str(self.ours(patch_files=patches() | LISTED))))
        self.ok(purged.dpkg("--purge", "ours"))
        self.assertEqual(purged.read(B), with_blocks(text))

    def test_an_edited_form_known_by_its_checksum_waits(self) -> None:
        whole = with_blocks(owner_text("b"))
        listed = patches() | LISTED
        cases = {
            "a line outside the blocks": (whole.replace("// b line 3\n", "// b line 3, by hand\n"), listed),
            "a line in a block": (whole.replace("old();", "mine();"), listed),
            "a block that does not end": (whole.replace(BLOCKS[1], BLOCKS[1].rpartition("    //")[0]), listed),
            "no block": (owner_text("b").replace("// b line 3\n", "// b line 3, by hand\n"), listed),
            "a checksum of nobody's": (whole, patches() | {"clock/6.6/b.js.1x-blocks": f"{'0' * 64}  another\n"}),
        }
        for name, (text, patch_files) in cases.items():
            with self.subTest(name):
                root = self.machine(former() | {B: text})
                result = root.install(self.ours(patch_files=patch_files))
                self.assertIn(f"patch: waiting for clock, {B} was edited before\n", result.stdout)
                self.assertEqual((root.read(B), root.read(C)), (text, former()[C]))
                self.assertEqual(self.temporaries(root), [])

    def test_unknown_form_waits(self) -> None:
        # One line of b.js edited by hand: in an older form of CaramOS's, or in the owner's file, where the patch would
        # still fit.
        for name, forms in (("older form", former()), ("owner's file", {})):
            with self.subTest(name):
                forms[B] = forms.get(B, owner_text("b")).replace("// b line 3\n", "// b line 3, by hand\n")
                root = self.machine(forms)
                before = (root.read(B), root.read(C))
                result = root.install(self.ours(patch_files=patches() | RED))
                self.assertIn(f"patch: waiting for clock, {B} was edited before\n", result.stdout)
                self.assertNotIn("clock (", result.stdout)
                self.assertNotIn("skipped clock", result.stdout)
                self.assertEqual((root.read(B), root.read(C)), before)
                self.assertEqual(root.read(A), patched_text("a", owner_text("a")))
                self.assertEqual(root.read(f"{A}.real"), owner_text("a"))
                self.ok(root.dpkg("--install", str(self.update())))
                self.assertPatched(root, b=owner_text("b", top=NEW_TOP))

    def test_damaged_diverted_file(self) -> None:
        for name, cut in (("emptied", 0), ("cut to 100 bytes", 100)):
            with self.subTest(name):
                root = self.root(self.owner_deb(), self.ours())
                real = root.base / f"{B}.real".lstrip("/")
                real.write_bytes(real.read_bytes()[:cut])
                before = (root.read(B), root.read(C))
                purged = self.copy(root)
                result = root.install(self.ours("2"))
                self.assertIn(f"patch: waiting for clock, {B}.real is damaged\n", result.stdout)
                self.assertEqual((root.read(B), root.read(C)), before)
                result = self.ok(purged.dpkg("--purge", "ours"))
                self.assertIn(f"{B}.real is damaged", result.stdout)
                self.assertEqual((purged.read(B), purged.read(C)), before)
                self.assertMissing(purged, *(f"{target}.real" for target in TARGETS))
                self.assertEqual(purged.diversions(), {})
                # The owner's next update heals both.
                for healed in (root, purged):
                    self.ok(healed.dpkg("--install", str(self.update())))
                    self.assertWhole(healed)
                self.assertPatched(root, b=owner_text("b", top=NEW_TOP))
                self.assertEqual(purged.read(C), owner_text("c", top=NEW_TOP))

    def test_patch_over_local_diversion(self) -> None:
        # A migration diverted c.js locally and put its own patched copy at the path.
        root = self.root(self.owner_deb())
        dpkg_divert(root, "--local", "--rename", "--divert", f"{C}.distrib", "--add", C)
        root.write(C, "an old copy\n")
        lines = f"big-icons {A} {OWNER}\nclock {B} {OWNER}\nclock {C} {OWNER} local:.distrib\n"
        result = root.install(self.ours(lines=lines))
        self.assertIn(f"divert: took over the local diversion of {C}\n", result.stdout)
        self.assertEqual(root.diversions()[C], (f"{C}.distrib", "ours"))
        self.assertEqual(root.read(f"{C}.distrib"), owner_text("c"))
        self.assertEqual(root.read(C), patched_text("c", owner_text("c")))
        result = self.ok(root.dpkg("--install", str(self.update())))
        self.assertIn("patch: applied clock (6.6)\n", result.stdout)
        self.assertEqual(root.read(C), patched_text("c", owner_text("c", top=NEW_TOP)))
        self.ok(root.dpkg("--purge", "ours"))
        self.assertEqual(root.read(C), owner_text("c", top=NEW_TOP))

    FOREIGN = (
        ("another package", ("--package", "other", "--rename", "--divert", f"{C}.other", "--add", C)),
        ("local, not declared", ("--local", "--rename", "--divert", f"{C}.distrib", "--add", C)),
    )

    def assertFollowsItsOwner(self, root: FakeRoot, held: dict[str, tuple[str, str]], theirs: str) -> None:
        """b.js has no diversion and is the owner's after each of two updates, `held` is every diversion but that of
        a.js, and c.js is still what `theirs` says."""
        expected = {A: (f"{A}.real", "ours")} | held
        self.assertEqual(root.diversions(), expected)
        for _, texts in self.owners_updates(root):
            self.assertEqual(root.diversions(), expected)
            self.assertEqual(root.read(B), texts["b"])
            self.assertEqual(root.read(C), theirs)
            self.assertEqual(root.read(held[C][0]), texts["c"])
            self.assertEqual(root.read(A), patched_text("a", texts["a"]))
        self.assertMissing(root, f"{B}.real")

    def test_patch_over_foreign_diversion_changes_nothing(self) -> None:
        for name, diversion in self.FOREIGN:
            with self.subTest(name):
                root = self.root(self.owner_deb())
                dpkg_divert(root, *diversion)
                root.write(C, "somebody's\n")
                before, diverted = snapshot(root), root.diversions()
                result = self.ok(root.dpkg("--install", str(self.ours())))
                self.assertIn(f"{C} is already diverted by", result.stdout)
                self.assertIn("patch: clock failed, its files stay as they are\n", result.stdout)
                after = snapshot(root)
                for path in (B, C, diverted[C][0]):
                    self.assertEqual(after[path], before[path], path)
                self.assertFollowsItsOwner(root, diverted, "somebody's\n")

    def test_diverted_by_somebody_since(self) -> None:
        # Somebody took c.js after it was patched: b.js goes back to its owner, whether the clock was applied or not.
        for name, diversion in self.FOREIGN:
            for state, edits in (("applied", {}), ("skipped", {"b": 9})):
                with self.subTest(name, state=state):
                    root = self.root(self.owner_deb(files=owner_files(edits=edits)), self.ours())
                    self.taken(root, *diversion)
                    diverted = {C: root.diversions()[C]}
                    result = self.ok(root.dpkg("--install", str(self.ours("2", points=watching_points()))))
                    self.assertNeverBroken(root)
                    self.assertIn(f"{C} is already diverted by", result.stdout)
                    end = "using upstream" if state == "applied" else "its files stay as they are"
                    self.assertIn(f"patch: clock failed, {end}\n", result.stdout)
                    self.assertFollowsItsOwner(root, diverted, "somebody's\n")

    def test_diverted_by_somebody_and_two_go_back(self) -> None:
        # A name of three files, of which somebody took the third: c.js goes back to its owner before b.js.
        root = self.third_taken()
        result = root.install(self.three("2", points=watching_points()))
        self.assertNeverBroken(root)
        self.assertIn("patch: clock failed, using upstream\n", result.stdout)
        self.assertEqual(root.diversions(), {A: (f"{A}.other", "other")})
        self.assertEqual((root.read(B), root.read(C)), (owner_text("b"), owner_text("c")))

    def test_diverted_by_somebody_and_the_caller_is_damaged(self) -> None:
        # The same three files, but c.js has nothing to go back to: b.js stays with it.
        root = self.third_taken()
        root.write(f"{C}.real", "")
        before = (root.read(B), root.read(C))
        result = root.install(self.three("2"))
        self.assertIn(f"patch: waiting for clock, {C}.real is damaged\n", result.stdout)
        self.assertEqual((root.read(B), root.read(C)), before)
        self.ok(root.dpkg("--install", str(self.update())))
        self.assertEqual(root.diversions(), {A: (f"{A}.other", "other")})
        self.assertEqual((root.read(B), root.read(C)), (owner_text("b", top=NEW_TOP), owner_text("c", top=NEW_TOP)))

    def test_diverted_by_somebody_and_damaged(self) -> None:
        # There is nothing to give back until the owner's next update.
        root = self.root(self.owner_deb(), self.ours())
        self.taken(root, *self.FOREIGN[0][1])
        diverted = {C: root.diversions()[C]}
        root.write(f"{B}.real", "")
        before = root.read(B)
        result = self.ok(root.dpkg("--install", str(self.ours("2"))))
        self.assertIn(f"patch: waiting for clock, {B}.real is damaged\n", result.stdout)
        self.assertEqual(root.read(B), before)
        self.ok(root.dpkg("--install", str(self.owner_deb("6.6.5+zena"))))
        self.assertFollowsItsOwner(root, diverted, "somebody's\n")

    def test_frozen_file(self) -> None:
        # A person made sure that c.js stays (chattr +i) after it was patched: b.js stays patched too, for as long.
        root = self.root(self.owner_deb(), self.ours())
        before, diversions = (root.read(B), root.read(C)), root.diversions()
        root.install(self.ours("2", points=frozen_points(C)))
        for output, texts in self.owners_updates(root):
            self.assertIn(f"divert: {C} cannot be changed, left alone\n", output)
            self.assertIn("patch: clock failed, its files stay as they are\n", output)
            self.assertEqual((root.read(B), root.read(C)), before)
            self.assertEqual(root.diversions(), diversions)
            self.assertEqual(root.read(A), patched_text("a", texts["a"]))
        root.install(self.ours("3"))
        self.assertPatched(root, **{name: owner_text(name, top=NEWER_TOP) for name in "abc"})

    def test_frozen_before_it_was_patched(self) -> None:
        # Frozen before our package came, or while the owner's files were used. b.js follows its owner. (dpkg itself
        # can change the frozen c.js here, as only our commands refuse.)
        frozen = frozen_points(C)
        for name, first in (("before the install", None), ("while skipped", self.ours())):
            with self.subTest(name):
                files = owner_files(edits={"b": 9} if first else {})
                root = self.root(self.owner_deb(files=files), *([first] if first else []))
                before = snapshot(root)
                result = self.ok(root.dpkg("--install", str(self.ours("2", points=frozen))))
                self.assertIn(f"divert: {C} cannot be changed, left alone\n", result.stdout)
                self.assertIn("patch: clock failed, its files stay as they are\n", result.stdout)
                after = snapshot(root)
                self.assertEqual([after[path] for path in (B, C)], [before[path] for path in (B, C)])
                expected = {A: (f"{A}.real", "ours")} | ({C: (f"{C}.real", "ours")} if first else {})
                self.assertEqual(root.diversions(), expected)
                self.assertMissing(root, f"{B}.real")
                for _, texts in self.owners_updates(root):
                    self.assertEqual(root.diversions(), expected)
                    self.assertEqual(root.read(B), texts["b"])
                    self.assertEqual(root.read(C), files[C][0] if first else texts["c"])
                    self.assertEqual(root.read(A), patched_text("a", texts["a"]))
                root.install(self.ours("3"))
                self.assertPatched(root, **{name: owner_text(name, top=NEWER_TOP) for name in "abc"})

    def test_folder_at_a_target(self) -> None:
        # A person's folder is no file to patch. No copy of it is made, also not by a second run.
        root = self.root(self.owner_deb())
        (root.base / C.lstrip("/")).unlink()
        root.write(f"{C}/notes.txt", "a file of Lan\n")
        before = snapshot(root)
        ours = self.ours()
        for _ in range(2):
            result = self.ok(root.dpkg("--install", str(ours)))
            self.assertIn(f"divert: {C} cannot be changed, left alone\n", result.stdout)
            self.assertIn("patch: clock failed, its files stay as they are\n", result.stdout)
            self.assertEqual(root.diversions(), {A: (f"{A}.real", "ours")})
            after = snapshot(root)
            self.assertEqual({path for path in after if path.startswith((B, C))}, {B, C, f"{C}/notes.txt"})
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, before)

    def test_folder_at_a_diverted_name(self) -> None:
        # Nothing that could take the place of a file: no copy of it is made, and b.js stays with its caller.
        root = self.root(self.owner_deb(), self.ours())
        real = root.base / f"{C}.real".lstrip("/")
        real.unlink()
        real.mkdir()
        before = snapshot(root)
        result = root.install(self.ours("2"))
        self.assertIn("patch: clock failed, its files stay as they are\n", result.stdout)
        self.assertEqual(self.temporaries(root), [])
        self.assertEqual({path: snapshot(root)[path] for path in TARGETS}, {path: before[path] for path in TARGETS})
        real.rmdir()
        root.install(self.ours("3"))
        self.assertPatched(root, **{name: owner_text(name) for name in "abc"})

    def test_folder_since(self) -> None:
        # The folder came in the place of the patched c.js: it calls nothing, so b.js goes back to its owner.
        root = self.root(self.owner_deb(), self.ours())
        (root.base / C.lstrip("/")).unlink()
        root.write(f"{C}/notes.txt", "a file of Lan\n")
        expected = {target: (f"{target}.real", "ours") for target in (A, C)}
        root.install(self.ours("2"))
        self.assertEqual(root.diversions(), expected)
        for _, texts in self.owners_updates(root):
            self.assertEqual(root.diversions(), expected)
            self.assertEqual(root.read(B), texts["b"])
        shutil.rmtree(root.base / C.lstrip("/"))
        root.install(self.ours("3"))
        self.assertPatched(root, c=owner_text("c", top=NEWER_TOP))

    def test_stale_real_file(self) -> None:
        root = self.root(self.owner_deb())
        root.write(f"{A}.real", "from long ago\n")
        root.install(self.ours())
        self.assertPatched(root)
        self.assertEqual(root.read(f"{A}.real.dpkg-old"), "from long ago\n")


class RemovalTests(PatchCase):
    def assertOwners(self, root: FakeRoot, *, text: dict[str, str] | None = None) -> None:
        self.assertEqual(root.diversions(), {})
        for name in "abc":
            target = f"{JS}/{name}.js"
            self.assertEqual(root.read(target), (text or {}).get(name, owner_text(name)))
            self.assertMissing(root, f"{target}.real")

    def test_ms10_remove_and_purge(self) -> None:
        root = self.root(self.owner_deb(), self.ours())
        self.ok(root.dpkg("--remove", "ours"))
        self.assertOwners(root)
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root(self.owner_deb()))

    def test_removed_while_a_patch_was_skipped(self) -> None:
        root = self.root(self.owner_deb(), self.ours())
        update = self.update(edits={"a": 14})
        self.ok(root.dpkg("--install", str(update)))
        self.ok(root.dpkg("--remove", "ours"))
        self.assertOwners(root, text={"a": owner_text("a", edit=14)})
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root(update))

    def test_purged_with_a_damaged_file_and_one_of_somebody(self) -> None:
        # b.js stays patched, as its diverted file is damaged. What somebody else diverted since is not ours to delete.
        root = self.root(self.owner_deb(), self.ours())
        self.taken(root, "--package", "other", "--rename", "--divert", f"{C}.other", "--add", C)
        root.write(f"{B}.real", "")
        patched = root.read(B)
        result = self.ok(root.dpkg("--purge", "ours"))
        self.assertIn(f"patch: waiting for clock, {B}.real is damaged\n", result.stdout)
        self.assertEqual((root.read(B), root.read(C)), (patched, "somebody's\n"))
        self.assertEqual(root.read(f"{C}.other"), owner_text("c"))
        self.assertEqual(root.diversions(), {C: (f"{C}.other", "other")})

    def assertStayedPatched(self, root: FakeRoot, before: tuple[str, str]) -> None:
        """Our package is gone; b.js and c.js are as before it went, and a.js is its owner's."""
        self.assertNeverBroken(root)
        self.assertEqual((root.read(B), root.read(C)), before)
        self.assertEqual(root.read(A), owner_text("a"))
        self.assertEqual(root.diversions(), {})
        self.assertMissing(root, *(f"{target}.real" for target in TARGETS))

    def test_removed_while_a_file_is_frozen(self) -> None:
        # A person froze one of two patched files: the other one stays patched as well, also after the removal.
        for path in (B, C):
            for call in ("--remove", "--purge"):
                with self.subTest(path, call=call):
                    root = self.root(self.owner_deb(), self.ours())
                    before = (root.read(B), root.read(C))
                    root.install(self.ours("2", points=watching_points() + frozen_too(path)))
                    result = self.ok(root.dpkg(call, "ours"))
                    self.assertStayedPatched(root, before)
                    self.assertEqual(result.stdout.count("patch:"), 1, result.stdout)
                    self.assertIn(f"patch: clock stays patched, {path} cannot be changed\n", result.stdout)
        # Unlocked: the owner's next update brings both.
        self.ok(root.dpkg("--install", str(self.update())))
        self.assertEqual((root.read(B), root.read(C)), (owner_text("b", top=NEW_TOP), owner_text("c", top=NEW_TOP)))

    def test_removed_while_a_file_of_the_owner_is_frozen(self) -> None:
        # c.js was not patched when it was frozen, so nothing is held back.
        root = self.root(self.owner_deb(files=owner_files(edits={"b": 9})), self.ours())
        root.install(self.ours("2", points=frozen_points(C)))
        result = self.ok(root.dpkg("--purge", "ours"))
        self.assertNotIn("patch:", result.stdout)
        self.assertSame(root, self.root(self.owner_deb(files=owner_files(edits={"b": 9}))))

    def test_removed_while_a_diverted_file_is_missing(self) -> None:
        # Somebody deleted it. There is nothing to give back for it, so the other one stays with it.
        for path in (B, C):
            with self.subTest(path):
                root = self.root(self.owner_deb(), self.ours(points=watching_points()))
                before = (root.read(B), root.read(C))
                (root.base / f"{path}.real".lstrip("/")).unlink()
                result = self.ok(root.dpkg("--purge", "ours"))
                self.assertStayedPatched(root, before)
                self.assertIn(f"patch: waiting for clock, {path}.real is damaged\n", result.stdout)

    def test_removed_with_a_folder_at_a_diverted_name(self) -> None:
        # Nothing to give back for it either.
        for path in (B, C):
            with self.subTest(path):
                root = self.root(self.owner_deb(), self.ours(points=watching_points()))
                before = (root.read(B), root.read(C))
                (root.base / f"{path}.real".lstrip("/")).unlink()
                root.write(f"{path}.real/notes.txt", "a file of Lan\n")
                result = self.ok(root.dpkg("--purge", "ours"))
                self.assertIn(f"patch: clock stays patched, {path}.real is a folder\n", result.stdout)
                self.assertEqual(root.read(f"{path}.real/notes.txt"), "a file of Lan\n")
                shutil.rmtree(root.base / f"{path}.real".lstrip("/"))
                self.assertStayedPatched(root, before)

    def test_removed_while_a_diverted_file_is_frozen(self) -> None:
        # The target gets a copy of it, and it stays where it is.
        for path in (B, C):
            for call in ("--remove", "--purge"):
                with self.subTest(path, call=call):
                    root = self.root(self.owner_deb(), self.ours())
                    root.install(self.ours("2", points=watching_points() + frozen_too(f"{path}.real")))
                    self.assertPatched(root)
                    result = self.ok(root.dpkg(call, "ours"))
                    self.assertNeverBroken(root)
                    self.assertIn(f"divert: {path}.real cannot be changed, left alone\n", result.stdout)
                    self.assertNotIn("patch:", result.stdout)
                    (root.base / f"{path}.real".lstrip("/")).unlink()
                    self.assertSame(root, self.root(self.owner_deb()))

    def test_removed_while_a_damaged_diverted_file_is_frozen(self) -> None:
        # Nothing whole can go back, and nobody can delete the rest of it: the group stays patched, and dpkg goes on.
        # The same when it is the other one that is frozen: its original must not come back alone.
        for path, frozen in ((B, B), (C, C), (B, C), (C, B)):
            with self.subTest(path, frozen=frozen):
                root = self.root(self.owner_deb(), self.ours())
                before = (root.read(B), root.read(C))
                root.install(self.ours("2", points=watching_points() + frozen_too(f"{frozen}.real")))
                self.assertPatched(root)
                root.write(f"{path}.real", "")
                original = root.read(f"{frozen}.real")
                result = self.ok(root.dpkg("--purge", "ours"))
                self.assertIn(f"patch: waiting for clock, {path}.real is damaged\n", result.stdout)
                self.assertEqual(root.read(f"{frozen}.real"), original)
                (root.base / f"{frozen}.real".lstrip("/")).unlink()
                self.assertStayedPatched(root, before)

    def test_removed_with_a_frozen_file_and_a_damaged_one(self) -> None:
        # The diverted file next to the locked one goes, whatever is in it: this package made that name.
        for text in ("", "cut o"):
            with self.subTest(text):
                root = self.root(self.owner_deb(), self.ours())
                before = (root.read(B), root.read(C))
                root.install(self.ours("2", points=watching_points() + frozen_too(C)))
                root.write(f"{C}.real", text)
                self.ok(root.dpkg("--purge", "ours"))
                self.assertStayedPatched(root, before)

    def test_backup_of_a_person_next_to_a_frozen_file(self) -> None:
        # Lan kept Mint's c.js as c.js.real, edited c.js and locked it, all before our package came. The package never
        # diverts that file, so nothing at that name is ours: neither Mint's content nor another one.
        for text in (owner_text("c"), "Lan's own\n"):
            with self.subTest(text[:9]):
                root = self.root(self.owner_deb())
                root.write(C, "edited by Lan\n")
                root.write(f"{C}.real", text)
                before = snapshot(root)
                root.install(self.ours(points=frozen_points(C)))
                self.assertEqual(set(root.diversions()), {A})
                self.ok(root.dpkg("--purge", "ours"))
                self.assertSame(root, before)

    def test_removal_goes_on_after_a_cut(self) -> None:
        # c.js has gone back to its owner, but its diversion is still there: the original is not missing.
        root = self.root(self.owner_deb(), self.ours())
        (root.base / f"{C}.real".lstrip("/")).rename(root.base / C.lstrip("/"))
        result = self.ok(root.dpkg("--purge", "ours"))
        self.assertNotIn("patch:", result.stdout)
        self.assertSame(root, self.root(self.owner_deb()))

    def test_purged_before_configure(self) -> None:
        root = self.root(self.owner_deb(), self.ours())
        self.ok(root.dpkg("--unpack", str(self.ours("2"))))
        self.assertEqual(root.status("ours"), "iU")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root(self.owner_deb()))


class NextVersionTests(PatchCase):
    """A later version of our package with other lines, or an older one: the files of the version before go back in the
    order that /var/lib/caramos/patches/ours holds, before anything of the new one is written."""

    def setUp(self) -> None:
        super().setUp()
        self.first = self.ours("1", points=watching_points())
        self.start = self.root(self.owner_deb(), self.first)

    def patched(self) -> FakeRoot:
        """Both names patched, by version 1."""
        return self.copy(self.start)

    def next(self, change: str, version: str = "2", points: str = "") -> Path:
        points = watching_points() + points
        return self.ours(version, points=points, **next_versions()[change])  # type: ignore[arg-type]

    def test_never_a_caller_without_its_callee(self) -> None:
        self.assertPatched(self.start)
        for change in next_versions():
            with self.subTest(change):
                root, ours = self.patched(), self.next(change)
                result = root.install(ours)
                self.assertNeverBroken(root)
                self.assertNotIn("waiting", result.stdout)
                self.assertNotIn("divert:", result.stdout)
                self.assertSame(root, self.root(self.owner_deb(), ours))
                # And back: a downgrade.
                self.ok(root.dpkg("--install", str(self.first)))
                self.assertNeverBroken(root)
                self.assertSame(root, self.start)

    def test_downgrade_that_splits_a_name(self) -> None:
        # The newer version had the three files in one name, the older one has a.js in another.
        root = self.root(self.owner_deb(), self.three("2"))
        self.ok(root.dpkg("--install", str(self.first)))
        self.assertNeverBroken(root)
        self.assertSame(root, self.start)

    def test_removed_before_the_new_version_is_configured(self) -> None:
        # The new scripts know nothing of the clock, and the manifest that did is gone.
        root = self.patched()
        self.ok(root.dpkg("--unpack", str(self.next("drops the name"))))
        self.ok(root.dpkg("--purge", "ours"))
        self.assertNeverBroken(root)
        self.assertSame(root, self.root(self.owner_deb()))

    def test_without_a_record_as_before(self) -> None:
        # The first version that has no record, a file that somebody deleted, or one that is not whole: the files go
        # back all the same, in dpkg's order. At a removal the scripts know the lines themselves.
        ours = self.next("drops the name")
        updated, removed = self.root(self.owner_deb(), ours), self.root(self.owner_deb())
        whole_record = self.start.read(RECORD)
        b, c = (re.search(rf"^clock patched {re.escape(target)} \.real [0-9a-f]{{32}}\n", whole_record, re.M)[0]
                for target in (B, C))
        self.assertIn(b + c, whole_record)
        for name, text in (
            ("gone", None),
            ("empty", ""),
            ("half", whole_record[: len(whole_record) // 2]),
            ("edited", whole_record.replace("clock", "moon")),
            ("in another order", whole_record.replace(b + c, c + b)),
            ("another file", "clock patched\n"),
        ):
            with self.subTest(name):
                root = self.patched()
                if text is None:
                    shutil.rmtree(root.base / "var/lib/caramos")
                else:
                    root.write(RECORD, text)
                gone = self.copy(root)
                root.install(ours)
                self.assertSame(root, updated)
                self.ok(gone.dpkg("--purge", "ours"))
                self.assertNeverBroken(gone)
                self.assertSame(gone, removed)

    def test_a_file_that_the_disk_does_not_change(self) -> None:
        # c.js cannot go back, and no person wanted that: the script fails, and b.js does not go back alone either. The
        # next version finishes it, on a disk that works again.
        broken = frozen_too(C, broken=True)
        same, dropped, changed = (
            self.ours("2", points=watching_points() + broken),
            *(self.next(change, points=broken) for change in ("drops the name", "changes the name")),
        )
        purge = ("--purge", "ours")
        for name, change, before_it, call in (
            ("dropped", "drops the name", (), ("--install", str(dropped))),
            ("changed", "changes the name", (), ("--install", str(changed))),
            ("removed", None, ("--install", str(same)), purge),
            ("removed before version 2 is configured", None, ("--unpack", str(dropped)), purge),
        ):
            with self.subTest(name):
                root = self.patched()
                before = (root.read(B), root.read(C))
                if before_it:
                    self.ok(root.dpkg(*before_it))
                self.assertNotEqual(root.dpkg(*call).returncode, 0)
                self.assertNeverBroken(root)
                self.assertEqual((root.read(B), root.read(C)), before)
                ours = self.next(change, "3") if change else self.ours("3", points=watching_points())
                root.install(ours)
                self.assertNeverBroken(root)
                self.assertSame(root, self.root(self.owner_deb(), ours))

    def test_recorded_before_anything_is_patched(self) -> None:
        # From the first patched file to the last, whatever is cut: the next run has to know.
        root = self.root(self.owner_deb(files=owner_files(edits={"b": 9})), self.ours(points=recorded_points()))
        self.ok(root.dpkg("--install", str(self.owner_deb("6.6.9+zena"))))
        self.assertPatched(root)
        self.assertNeverBroken(root)
        # And back: until the last one is its owner's again.
        self.ok(root.dpkg("--install", str(self.owner_deb("6.8.0+zena", owner_files(edits={"b": 9})))))
        self.assertRecord(root, f"big-icons patched {A} .real", *(f"clock upstream {path} .real" for path in (B, C)))
        self.assertNeverBroken(root)

    def test_what_the_record_says(self) -> None:
        root = self.patched()
        clock = [f"clock patched {target} .real" for target in (B, C)]
        icons = f"big-icons patched {A} .real"
        self.assertRecord(root, icons, *clock)
        inode = (root.base / RECORD.lstrip("/")).stat().st_ino
        self.ok(root.dpkg("--install", str(self.update())))
        self.assertEqual((root.base / RECORD.lstrip("/")).stat().st_ino, inode, "written without a change")
        self.ok(root.dpkg("--install", str(self.owner_deb("6.8.0+zena", owner_files(edits={"b": 9})))))
        self.assertRecord(root, icons, *(line.replace("patched", "upstream") for line in clock))
        self.ok(root.dpkg("--install", str(self.owner_deb("6.9.0+zena"))))
        self.assertRecord(root, icons, *clock)
        for path, mode in ((RECORD, 0o644), (RECORD.rpartition("/")[0], 0o755), ("/var/lib/caramos", 0o755)):
            self.assertEqual((root.base / path.lstrip("/")).stat().st_mode & 0o7777, mode, path)
        self.ok(root.dpkg("--remove", "ours"))
        self.assertMissing(root, "/var/lib/caramos")

    def test_a_name_that_went_back_leaves_the_record(self) -> None:
        # Left there, it would go back once more at every later configure, with whatever is ours at its paths by then.
        root = self.patched()
        root.install(self.next("drops the name"))
        self.assertRecord(root, f"big-icons patched {A} .real")

    def assertRecord(self, root: FakeRoot, *lines: str) -> None:
        """The record holds these lines, each with the md5 of its name's patches at the end."""
        sum_, _, text = root.read(RECORD).partition("\n")
        self.assertEqual(sum_, md5(text))
        self.assertEqual(without_patches_sums(text), "".join(f"{line}\n" for line in lines))

    def test_another_package_has_its_own_record(self) -> None:
        # caramos-settings-cinnamon and caramos-settings-common can both have patches.
        root = self.patched()
        root.write("/var/lib/caramos/patches/other", "of another package\n")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertMissing(root, RECORD)
        self.assertEqual(root.read("/var/lib/caramos/patches/other"), "of another package\n")

    def test_a_damaged_file_when_the_name_is_dropped(self) -> None:
        # Like a removal: both stay patched, without a diversion, and the owner's next update brings both.
        ours, update = self.next("drops the name"), self.update()
        updated = self.root(update, ours)
        for path in (B, C):
            with self.subTest(path):
                root = self.patched()
                before = (root.read(B), root.read(C))
                root.write(f"{path}.real", "")
                result = root.install(ours)
                self.assertNeverBroken(root)
                self.assertIn(f"patch: waiting for clock, {path}.real is damaged\n", result.stdout)
                self.assertEqual((root.read(B), root.read(C)), before)
                self.assertEqual(root.diversions(), {A: (f"{A}.real", "ours")})
                self.assertMissing(root, f"{B}.real", f"{C}.real")
                self.ok(root.dpkg("--install", str(update)))
                self.assertSame(root, updated)

    def test_a_damaged_file_of_a_name_that_changes(self) -> None:
        # The new version wants one of the two: it gets it when the owner's next update has made both whole.
        before, diversions, update = snapshot(self.start), self.start.diversions(), self.update()
        kept = (B, C, RECORD)
        for change in ("drops the callee", "drops the caller", "changes the name"):
            ours = self.next(change)
            updated = self.root(update, ours)
            for path in (B, C):
                with self.subTest(change, path=path):
                    root = self.patched()
                    root.write(f"{path}.real", "")
                    result = root.install(ours)
                    self.assertIn(f"patch: waiting for clock, {path}.real is damaged\n", result.stdout)
                    self.assertNotIn("applied clock", result.stdout)
                    self.assertNotIn("applied moon", result.stdout)
                    after = snapshot(root)
                    self.assertEqual({name: after[name] for name in kept}, {name: before[name] for name in kept})
                    self.assertEqual(root.diversions(), diversions)
                    self.ok(root.dpkg("--install", str(update)))
                    self.assertNeverBroken(root)
                    self.assertSame(root, updated)

    def test_a_frozen_file_of_a_name_that_changes(self) -> None:
        ours = self.next("drops the callee", "3")
        updated = self.root(self.owner_deb("6.8.0+zena", owner_files(top=NEWER_TOP)), ours)
        for path in (B, C):
            with self.subTest(path):
                root = self.patched()
                before, diversions = (root.read(B), root.read(C)), root.diversions()
                result = root.install(self.next("drops the callee", points=frozen_too(path)))
                self.assertIn(f"patch: clock stays patched, {path} cannot be changed\n", result.stdout)
                for _, texts in self.owners_updates(root):
                    self.assertEqual((root.read(B), root.read(C)), before)
                    self.assertEqual(root.diversions(), diversions)
                    self.assertEqual(root.read(A), patched_text("a", texts["a"]))
                self.assertNeverBroken(root)
                root.install(ours)  # unlocked
                self.assertNeverBroken(root)
                self.assertSame(root, updated)

    def test_a_held_file_is_neither_hidden_nor_replaced(self) -> None:
        # The new version wants the path for something else, and gets it when it is configured after the owner's update.
        root = self.patched()
        before = (root.read(B), root.read(C))
        root.write(f"{B}.real", "")
        areas = {"20-x.hide": f"{C} {OWNER}\n", "20-x.replace": f"{B} {OWNER} /usr/lib/ours/b.js\n"}
        own = {"/usr/lib/ours/b.js": "own\n"}
        new = [composed_deb(self.folder("debs"), "ours", own, version=version, areas=areas) for version in ("2", "3")]
        result = root.install(new[0])
        self.assertIn(f"patch: waiting for clock, {B}.real is damaged\n", result.stdout)
        self.assertEqual((root.read(B), root.read(C)), before)
        self.ok(root.dpkg("--install", str(self.update())))
        self.assertEqual((root.read(B), root.read(C)), before)
        root.install(new[1])
        self.assertSame(root, self.root(self.update(), new[1]))

    def test_an_old_name_that_cannot_go_back_now(self) -> None:
        # The first try fails (the disk is full); the script fails, and the next run goes on from there.
        root = self.patched()
        full = 'mv() { if [ -e "$TMPDIR/full" ]; then return 1; fi; command mv "$@"; }\n'
        ours = self.next("drops the callee", points=full)
        root.write("/tmp/full", "")
        result = root.dpkg("--install", str(ours))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("patch: clock failed, its files stay as they are\n", result.stdout)
        self.assertWhole(root)
        (root.base / "tmp/full").unlink()
        self.ok(root.dpkg("--configure", "-a"))
        self.assertSame(root, self.root(self.owner_deb(), ours))

    def test_damaged_while_skipped(self) -> None:
        # The clock did not fit, so what is at the targets is the owner's: a damaged diverted file holds nothing up.
        owner = self.owner_deb(files=owner_files(edits={"b": 9}))
        for change in ("changes the name", "drops the callee"):
            with self.subTest(change):
                root, ours = self.root(owner, self.first), self.next(change)
                root.write(f"{C}.real", "")
                result = root.install(ours)
                self.assertNotIn("patch: waiting", result.stdout)
                self.assertNeverBroken(root)
                self.assertSame(root, self.root(owner, ours))

    def test_frozen_while_skipped(self) -> None:
        # The clock did not fit when a person froze c.js: it is an old file of its owner's and calls nothing. So b.js
        # follows its owner; next to a c.js that was frozen while it was patched, b.js stays (test_frozen_file).
        # The same when a failure brought the owner's files, and when the update of b.js is damaged.
        for path, other in ((B, C), (C, B)):
            for how in ("skipped", "failed", "damaged"):
                with self.subTest(path, how=how):
                    skipped = owner_files() if how == "failed" else owner_files(edits={"b": 9})
                    points = MISSING_PATCH if how == "failed" else ""
                    ours = self.ours("1", points=frozen_points("/nowhere") + points)
                    root = self.root(self.owner_deb(files=skipped), ours)
                    self.ok(root.dpkg("--unpack", "--no-triggers", str(self.update())))
                    if how == "damaged":
                        root.write(f"{other}.real", "")
                    result = root.install(self.ours("3", points=frozen_points(path)))
                    self.assertNotIn("patch: waiting", result.stdout)
                    self.assertEqual(root.read(path), skipped[path][0])
                    expected = skipped if how == "damaged" else owner_files(top=NEW_TOP)
                    self.assertEqual(root.read(other), expected[other][0])
                    diverted = {A: (f"{A}.real", "ours"), path: (f"{path}.real", "ours")}
                    self.assertEqual(root.diversions(), diverted)


class ConditionTests(PatchCase):
    """caramos_patches_apply behind `||`, where sh ignores `set -e` also in the subshell of a group: with each command
    failing in turn, alone or with all that follow it, nothing is half written, and the line says what was done."""

    def run_apply(self, root: FakeRoot, number: int, points: str, output: Path | None = None) -> tuple[str, bool]:
        """With an `output` the call stands alone, as in a composed script, and prints there."""
        libs = "".join(f'. "{LIB}/{name}.sh"; ' for name in ("common", "divert", "patched", "patches"))
        call = "caramos_patches_apply" if output else "caramos_patches_apply || exit 9"
        code = f"set -e\n{points}{libs}\ncaramos_event=triggered\n{call}\n"
        env = root.env(kill_at=number) | {
            "DPKG_ROOT": str(root.base),
            "DPKG_ADMINDIR": str(root.admindir),
            "DPKG_MAINTSCRIPT_PACKAGE": "ours",
        }
        with open(output or os.devnull, "w", encoding="utf-8") as full:
            result = subprocess.run(
                ["sh"],
                input=code,
                env=env,
                stdout=full if output else subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 0, f"{result.stdout}{result.stderr}")
        (root.base / "tmp" / fakepkg.COUNT_FILE).unlink(missing_ok=True)
        hit = root.base / "tmp/caramos-qa-hit"
        reached = hit.exists()
        hit.unlink(missing_ok=True)
        return result.stdout or "", reached

    def updated(self, **kwargs: object) -> FakeRoot:
        """The owner's files have changed under the diversions; the trigger is what these tests run by hand."""
        root = self.root(self.owner_deb(), self.ours())
        self.ok(root.dpkg("--unpack", "--no-triggers", str(self.update(**kwargs))))
        return root

    def sweep(self, start: FakeRoot, points: str, *, group: str | None = "clock") -> tuple[int, int]:
        """Each command failing in turn. `group` is patched or skipped in the end, None when `patch` is missing.
        Returns how often a name ended with the owner's files, and how often with its old ones."""
        whole_points = failing_commands() + (MISSING_PATCH if group is None else "")
        done = self.copy(start)
        self.run_apply(done, 100000, whole_points)
        expected = snapshot(done)
        before = snapshot(start)
        upstream = stayed = number = 0
        reached = True
        while reached:
            number += 1
            root = self.copy(start)
            output, reached = self.run_apply(root, number, points)
            with self.subTest(number=number):
                files = snapshot(root)
                self.assertEqual(whole(files), [])
                self.assertEqual([path for path in files if ".caramos-" in path], [])
                for name, targets in (("big-icons", (A,)), ("clock", (B, C))):
                    lines = [line for line in output.splitlines() if line.startswith(f"patch: {name} failed")]
                    self.assertLessEqual(len(lines), 1, output)
                    for target in targets:
                        if not lines:
                            self.assertEqual(files[target], expected[target], target)
                        elif lines[0].endswith("using upstream"):
                            self.assertEqual(files[target], before[f"{target}.real"], target)
                    upstream += any(line.endswith("using upstream") for line in lines)
                    stayed += any(line.endswith("its files stay as they are") for line in lines)
                self.run_apply(root, 100000, whole_points)
                self.assertEqual(snapshot(root), expected)
            shutil.rmtree(root.base)
        return upstream, stayed

    def test_every_command_that_fails(self) -> None:
        for name, kwargs in (("update", {"top": NEW_TOP}), ("no longer fits", {"edits": {"a": 14, "b": 9}})):
            with self.subTest(name):
                upstream, stayed = self.sweep(self.updated(**kwargs), failing_commands())
                # A failure that is gone at the second look: the owner's files are what is left.
                self.assertGreater(upstream, 3)
                self.assertEqual(stayed, 0)

    def test_everything_fails_from_a_command_on(self) -> None:
        for name, kwargs in (("update", {"top": NEW_TOP}), ("no longer fits", {"edits": {"a": 14, "b": 9}})):
            with self.subTest(name):
                _, stayed = self.sweep(self.updated(**kwargs), failing_from_a_command_on())
                self.assertGreater(stayed, 3)

    def test_the_second_try_fails(self) -> None:
        # `patch` is missing, and each command of the way back to the owner's files fails in turn.
        upstream, stayed = self.sweep(self.updated(top=NEW_TOP), failing_commands() + MISSING_PATCH, group=None)
        self.assertGreater(upstream, 3)
        self.assertGreater(stayed, 3)

    def test_original_is_never_lost(self) -> None:
        # The owner's file is not at the diverted name of today when everything fails: a removal was cut and it is at
        # the target already, or an older version of ours used another name.
        for name, points in (("cut removal", "cp() { return 1; }\n"), ("other name", "mv() { return 1; }\n")):
            with self.subTest(name):
                root = self.updated(top=NEW_TOP)
                for target in (B, C):
                    real = root.base / f"{target}.real".lstrip("/")
                    if name == "cut removal":
                        real.rename(root.base / target.lstrip("/"))
                    else:
                        dpkg_divert(root, "--package", "ours", "--no-rename", "--remove", target)
                        real.rename(real.with_name(real.name.replace(".real", ".distrib")))
                        diversion = ("--package", "ours", "--no-rename", "--divert", f"{target}.distrib")
                        dpkg_divert(root, *diversion, "--add", target)
                before = snapshot(root)
                output, _ = self.run_apply(root, 100000, fakepkg.FAILPOINTS + points)
                self.assertIn("patch: clock failed, its files stay as they are\n", output)
                after = snapshot(root)
                self.assertEqual({path: after.get(path) for path in (B, C)}, {path: before[path] for path in (B, C)})
                self.run_apply(root, 100000, fakepkg.FAILPOINTS)
                self.assertPatched(root, b=owner_text("b", top=NEW_TOP), c=owner_text("c", top=NEW_TOP))

    def test_empty_file_without_a_record(self) -> None:
        # dpkg has no md5 for b.js, and a power cut emptied its diverted file: it does not go over the working one.
        root = self.updated(top=NEW_TOP)
        sums = root.admindir / f"info/{OWNER}.md5sums"
        kept = [line for line in sums.read_text(encoding="utf-8").splitlines(True) if not line.endswith(f"{B[1:]}\n")]
        sums.write_text("".join(kept), encoding="utf-8")
        root.write(f"{B}.real", "")
        before = (root.read(B), root.read(C))
        output, _ = self.run_apply(root, 100000, fakepkg.FAILPOINTS + MISSING_PATCH)
        self.assertIn("patch: clock failed, its files stay as they are\n", output)
        self.assertEqual((root.read(B), root.read(C)), before)

    def test_no_line_can_be_written(self) -> None:
        # The output goes to a file on a full disk: every way that a name can end, and the lines of lib/divert.sh.
        full = Path("/dev/full")
        for name, start, points in (
            ("applied", self.updated(top=NEW_TOP), ""),
            ("skipped", self.updated(edits={"a": 14, "b": 9}), ""),
            ("failed", self.updated(top=NEW_TOP), MISSING_PATCH),
            ("left alone", self.updated(top=NEW_TOP), frozen_points(C).removeprefix(fakepkg.FAILPOINTS)),
        ):
            with self.subTest(name):
                expected = self.copy(start)
                self.run_apply(expected, 100000, fakepkg.FAILPOINTS + points)
                self.run_apply(start, 100000, fakepkg.FAILPOINTS + points, full)
                self.assertSame(start, expected)


# --- cut anywhere ------------------------------------------------------------------------------------------------


def cut_and_go_on(start: Path, call: tuple[str, ...], number: int, base: Path, failing: bool, end: dict) -> list:
    """Cut the call at the n-th command; then, each from its own copy, a straight purge, and `--configure -a` with the
    call once more. Returns [reached, problems]."""
    root = copy_of(start, base)
    result = root.dpkg(*call, kill_at=number)
    reached = result.returncode == KILLED
    if failing:
        hit = root.base / "tmp/caramos-qa-hit"
        reached = hit.exists()
        hit.unlink(missing_ok=True)
    where = f"{'failed' if failing else 'killed'} at {number}"
    problems = [f"{where}: {problem}" for problem in whole(snapshot(root))]
    if not failing and not reached and result.returncode != 0:
        problems.append(f"{where}: exit status {result.returncode}: {result.stdout}{result.stderr}")
    purged = copy_of(base, base.with_name(f"{base.name}-purged"))
    done = purged.dpkg(*PURGE)
    files = snapshot(purged)
    if done.returncode != 0:
        problems.append(f"{where}, purged: exit status {done.returncode}: {done.stdout}{done.stderr}")
    problems += [f"{where}, purged: {problem}" for problem in whole(files)]
    left = [path for path in files if path.endswith(".real") or ".caramos-" in path or path.startswith(f"{RECORD}")]
    problems += [f"{where}, purged: {path} is left" for path in left]
    if ours := [path for path, (_, by) in purged.diversions().items() if by == "ours"]:
        problems.append(f"{where}, purged: {ours} still diverted")
    shutil.rmtree(purged.base)
    for again in (CONFIGURE, call):
        done = root.dpkg(*again)
        if done.returncode != 0:
            problems.append(f"{where}, then {again}: exit status {done.returncode}: {done.stdout}{done.stderr}")
    files = snapshot(root)
    if (files, root.diversions()) != (end["files"], end["diversions"]):
        wrong = sorted(path for path in files.keys() | end["files"].keys() if files.get(path) != end["files"].get(path))
        problems.append(f"{where}, repaired: not as without the cut: {wrong}, {root.diversions()}")
    shutil.rmtree(root.base)
    return [reached, problems]


class KilledAnywhereTests(PatchCase):
    """Every script killed before each command that changes a file, and each such command failing as on a full or
    read-only disk. After each cut and after a straight purge from there every target has content, and the patched c.js
    never stands next to a b.js without the function it calls; `--configure -a` and the call again end as without it."""

    def sweep(
        self,
        call: tuple[str, ...],
        make: Callable[[Path], FakeRoot],
        *args: str,
        points: str = "",
        kinds: tuple[bool, ...] = (False, True),
        **ours_kwargs: object,
    ) -> None:
        """`make(ours)` gives the computer before the call; OURS in the call stands for our package. `points` comes
        after the failure points of its scripts; `kinds` is False for the kills and True for the failing commands; the
        rest is for ours()."""
        folder = self.folder("sweep")
        # At most four: each dpkg call under fakeroot takes memory, and the job has 4 GB.
        workers = pool_workers(4)
        problems: list[str] = []
        counts = []
        with ProcessPoolExecutor(workers) as pool:
            for failing in kinds:
                own_points = (failing_commands() if failing else fakepkg.FAILPOINTS) + points
                ours = self.ours(*args, points=own_points, **ours_kwargs)  # type: ignore[arg-type]
                start = make(ours)
                cut_call = tuple(str(ours) if part == "OURS" else part for part in call)
                end = self.copy(start)
                for again in (cut_call, CONFIGURE, cut_call):
                    self.ok(end.dpkg(*again))
                expected = {"files": snapshot(end), "diversions": end.diversions()}
                results: list[list] = []
                while not results or results[-1][0]:
                    numbers = range(len(results) + 1, len(results) + workers + 1)
                    jobs = [(start.base, cut_call, n, folder / f"{failing}{n}", failing, expected) for n in numbers]
                    results += pool.map(cut_and_go_on, *zip(*jobs))
                reached = [result for result in results if result[0]]
                self.assertGreater(len(reached), 0)
                counts.append(len(reached))
                for _, found in results:
                    problems += found
        shutil.rmtree(folder)
        self.assertEqual(problems[:20], [], f"{len(problems)} problems; points {counts}")

    def installed(self, ours: Path) -> FakeRoot:
        return self.root(self.owner_deb(), ours)

    def test_install_on_mint(self) -> None:
        # From the owner's files to the patched ones: b.js first, then c.js, which calls it.
        self.sweep(("--install", "OURS"), lambda ours: self.root(self.owner_deb()))

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_install_over_edited_files(self) -> None:
        def make(ours: Path) -> FakeRoot:
            root = self.root(self.owner_deb())
            for target, text in former().items():
                root.write(target, text)
            return root

        self.sweep(("--install", "OURS"), make, patch_files=patches() | RED)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_install_over_a_form_known_by_its_checksum(self) -> None:
        def make(ours: Path) -> FakeRoot:
            root = self.root(self.owner_deb())
            for target, text in (former() | {B: with_blocks(owner_text("b"))}).items():
                root.write(target, text)
            return root

        self.sweep(("--install", "OURS"), make, patch_files=patches() | LISTED)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_owners_update(self) -> None:
        self.sweep(("--install", str(self.update())), self.installed)

    def test_update_that_no_longer_fits(self) -> None:
        # The dangerous one: c.js goes back first, then b.js.
        self.sweep(("--install", str(self.update(edits={"a": 14, "b": 9}))), self.installed)

    def test_the_others_go_back_when_one_is_taken(self) -> None:
        # caramos_patches_leave, with a name of three files: c.js, then b.js.
        three = {"lines": THREE_LINES, "patch_files": three_patches()}
        self.sweep(("--install", "OURS"), lambda ours: self.third_taken(), "2", **three)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_the_owners_files_after_a_failure(self) -> None:
        # caramos_patches_retreat: `patch` is missing.
        self.sweep(("--install", "OURS"), lambda ours: self.installed(self.ours()), "2", points=MISSING_PATCH)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_remove_with_a_frozen_file(self) -> None:
        def make(ours: Path) -> FakeRoot:
            root = self.installed(self.ours())
            root.install(ours)
            return root

        self.sweep(("--remove", "ours"), make, "2", points=frozen_too(C))

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_remove_with_a_damaged_file(self) -> None:
        # The damaged one keeps its diversion to the end: a run that goes on after a cut has to see it. (After a command
        # that fails dpkg takes the removal back, and that repairs the file with the patch: another end than here.)
        def make(ours: Path) -> FakeRoot:
            root = self.installed(ours)
            root.write(f"{C}.real", "")
            return root

        self.sweep(("--remove", "ours"), make, kinds=(False,))

    def next_version(self, change: str) -> None:
        kwargs = next_versions()[change]
        self.sweep(("--install", "OURS"), lambda ours: self.installed(self.ours()), "2", **kwargs)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_next_version_drops_the_name(self) -> None:
        self.next_version("drops the name")

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_next_version_drops_the_callee(self) -> None:
        self.next_version("drops the callee")

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_next_version_drops_the_caller(self) -> None:
        self.next_version("drops the caller")

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_downgrade_that_splits_a_name(self) -> None:
        self.sweep(("--install", "OURS"), lambda ours: self.root(self.owner_deb(), self.three("2")), "1")

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_remove(self) -> None:
        self.sweep(("--remove", "ours"), self.installed)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_purge(self) -> None:
        self.sweep(("--purge", "ours"), self.installed)


class WorkflowTests(unittest.TestCase):
    """The last step of diversion-sweeps.yml, with a python3 that only prints what unittest would."""

    def test_step_fails_when_a_sweep_is_skipped(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        step = text.split("        run: |\n")[-1]
        self.assertIn("test_divert.KilledAnywhereTests test_patches.KilledAnywhereTests", step)
        self.assertIn("        shell: bash\n", text)  # which GitHub runs with pipefail
        script = textwrap.dedent(step)
        for last, status, ends in (("OK", 0, 0), ("OK (skipped=1)", 0, 1), ("FAILED (failures=1)", 1, 1), ("", 0, 1)):
            with self.subTest(last), tempfile.TemporaryDirectory() as folder:
                python = Path(folder, "python3")
                python.write_text(f"#!/bin/sh\necho 'Ran 26 tests in 1.0s' >&2\necho '{last}' >&2\nexit {status}\n")
                python.chmod(0o755)
                env = {"PATH": f"{folder}:{os.environ['PATH']}", "RUNNER_TEMP": folder}
                command = ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script]
                result = subprocess.run(command, env=env, cwd=folder, capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, ends, result.stdout + result.stderr)


# --- the real files --------------------------------------------------------------------------------------------

# The lines of debian/caramos-settings-cinnamon.d/20-code.patches and of debian/caramos-settings-common.d/
# 60-mintreport.patches. test_cinnamon_real_files.py and test_mintreport_look.py test the packages themselves.
REAL_LINES = {
    "cinnamon-common": [
        ("running-dot", "/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js"),
        ("wallpaper-collection", "/usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py"),
        ("lunar", "/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js"),
        ("lunar", "/usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js"),
        ("hidden-password", "/usr/share/cinnamon/js/misc/inputMethod.js"),
        ("tray-order", "/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js"),
        ("taskbar-room", "/usr/share/cinnamon/js/ui/panel.js"),
        ("shown-password", "/usr/share/cinnamon/cinnamon-settings/modules/cs_user.py"),
    ],
    "cinnamon-screensaver": [("lock-screen-password", "/usr/share/cinnamon-screensaver/passwordEntry.py")],
    "nemo-data": [("nemo-menu-spaces", "/usr/share/nemo/actions/change-background.nemo_action")],
    "mintreport": [
        ("mintreport-look", "/usr/lib/linuxmint/mintreport/app.py"),
        ("mintreport-look", "/usr/share/linuxmint/mintreport/mintreport.ui"),
    ],
}


class RealFilesTests(PatchCase):
    """The patches of 2d on Mint 22.3's own files, and on the forms that 1.x machines have (tests/data)."""

    def owners(self) -> list[Path]:
        debs = []
        for package in REAL_LINES:
            items = [item for item in realfiles.PRISTINE if item.package == package]
            files: dict[str, Content] = {item.path: item.file.read_bytes() for item in items}
            debs.append(make_deb(self.folder("debs"), package, files, version=items[0].version))
        return debs

    def ours_real(self) -> Path:
        lines = "".join(f"{name} {path} {package}\n" for package, rows in REAL_LINES.items() for name, path in rows)
        files = {
            path.relative_to(realfiles.PATCHES).as_posix(): path.read_text(encoding="utf-8")
            for pattern in ("*.patch", "*.1x-blocks")
            for path in realfiles.PATCHES.glob(f"*/*/{pattern}")
        }
        # Nobody keeps the older calendars of 1.x, so the machines below have one that the tests made.
        files["lunar/6.6/calendar.js.1x-blocks"] += f"{realfiles.STAND_IN_SHA256}  a stand-in\n"
        return self.ours(lines=lines, patch_files=files)

    def test_real_patches_on_real_files(self) -> None:
        today = {item.path: item for item in realfiles.PRISTINE if item.patch}
        forms = {form.sha256[:8]: form for form in realfiles.FORMS}

        def patched(*paths: str) -> dict[str, bytes]:
            return {path: realfiles.apply_patch(today[path].patch_file, today[path].file.read_bytes()) or b"" for path in paths}

        def form(*ids: str) -> dict[str, bytes]:
            return {forms[i].path: realfiles.form_bytes(forms[i]) for i in ids}

        window, backgrounds, calendar, applet, password, tray, panel, _account, _lock_screen, nemo, ui, app = today
        older_calendar = {calendar: realfiles.with_blocks(today[calendar].file.read_bytes())}
        iso = patched(window, backgrounds, applet, password) | form("a0b92d13", "d0557a7f") | older_calendar
        machines: dict[str, dict[str, bytes]] = {
            "Mint 22.3": {},
            "1.5.4 ISO": iso,
            "1.5.4.12": iso | patched(panel, nemo),
            "only the calendar": patched(applet) | older_calendar,
            "every file as today": patched(*today),
        }
        ours = self.ours_real()
        for machine, contents in machines.items():
            with self.subTest(machine):
                root = self.root(*self.owners())
                for path, content in contents.items():
                    root.write(path, content)
                purged = self.copy(root)
                result = root.install(ours)
                self.assertNotIn("waiting", result.stdout)
                self.assertNotIn("skipped", result.stdout)
                self.assertEqual(result.stdout.count("patch: applied"), 10)
                for path, item in today.items():
                    data = (root.base / path.lstrip("/")).read_bytes()
                    self.assertEqual(hashlib.sha256(data).hexdigest(), item.patched_sha256, path)
                    real = (root.base / f"{path}.real".lstrip("/")).read_bytes()
                    self.assertEqual(md5(real), item.md5, path)
                purged.install(ours)
                self.ok(purged.dpkg("--purge", "ours"))
                for path, item in today.items():
                    self.assertEqual((purged.base / path.lstrip("/")).read_bytes(), item.file.read_bytes(), path)


if __name__ == "__main__":
    unittest.main()
