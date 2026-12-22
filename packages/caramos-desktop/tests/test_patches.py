"""lib/patches.sh: CaramOS's changes to files of other packages, as patches on diverted files that a trigger applies again
after every update of the owner (TC-MS-08, 09, 10). Real dpkg calls in a fake root; uninterrupted, killed before each
command that changes a file, and with each such command failing.

The owner stands for cinnamon-common: a.js has the patch big-icons; b.js and c.js are the group clock, in which c.js
calls a function that the patch adds to b.js. The desktop must never have the patched c.js next to a b.js without it.

`make test` runs one sweep. CARAMOS_SWEEPS=all runs them all (diversion-sweeps.yml): set it after a change of
lib/patches.sh or lib/divert.sh.
"""

from __future__ import annotations

import difflib
import hashlib
import os
import shutil
import subprocess
import unittest
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest import mock

import fakepkg
import realfiles
from fakepkg import LIB, Content, composed_deb, failpoints, make_deb
from harness import KILLED, FakeRoot
from test_divert import PURGE, DivertCase, copy_of, dpkg_divert, failing_points, frozen_points, snapshot

ALL_SWEEPS = os.environ.get("CARAMOS_SWEEPS") == "all"
OWNER = "cinnamon-common"
JS = "/usr/share/cinnamon/js"
A, B, C = f"{JS}/a.js", f"{JS}/b.js", f"{JS}/c.js"
TARGETS = (A, B, C)
LINES = f"big-icons {A} {OWNER}\nclock {B} {OWNER}\nclock {C} {OWNER}\n"
CONFIGURE = ("--configure", "-a")
# What the patches change, and what they make of it.
SIZE, BIG = "let size = 16;\n", "let size = 24;\n"
FUNCTION = "function clockText() { return 'lunar'; }\n"
OLD_FUNCTION = "function clockText() { return 'red'; }\n"  # an older form on 1.x machines
CALL, PATCHED_CALL = "label.text = date;\n", "label.text = clockText();\n"
NEW_TOP = "// 6.6.9\n"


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


def owner_files(*, top: str = "", edits: dict[str, int] | None = None, mode: int = 0o644) -> dict[str, Content]:
    edits = edits or {}
    return {f"{JS}/{name}.js": (owner_text(name, top=top, edit=edits.get(name)), mode) for name in "abc"}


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


def failing_commands() -> str:
    """failing_points() of test_divert, with patch failing as on a full or read-only disk: exit status 2. (1 is patch's
    own "it does not fit", which the library answers with the owner's files, as it should.)"""
    text = failing_points()
    old = "patch() { caramos_qa_point || return 1;"
    if old not in text:
        raise AssertionError(f"failing_points() has no {old!r} any more: adapt failing_commands")
    return text.replace(old, "patch() { caramos_qa_point || return 2;")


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
        return make_deb(self.folder("debs"), name, files or owner_files(), version=version)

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
        folder = self.folder("debs")
        areas = {"20-x.patches": lines} if lines else {}
        with mock.patch.object(fakepkg, "FAILPOINTS", points):
            deb = composed_deb(folder, "ours", {}, version=version, areas=areas, patch_files=patch_files or patches())
            return failpoints(deb, folder)

    def assertPatched(self, root: FakeRoot, **owner: str) -> None:
        """Every target is the patched form of the owner's file that is diverted to .real."""
        for name in "abc":
            target = f"{JS}/{name}.js"
            real = root.read(f"{target}.real")
            self.assertEqual(real, owner.get(name, real))
            self.assertEqual(root.read(target), patched_text(name, real), target)

    def assertWhole(self, root: FakeRoot) -> None:
        self.assertEqual(whole(snapshot(root)), [])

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

    def test_mode_kept(self) -> None:
        root = self.root(self.owner_deb(files=owner_files(mode=0o755)), self.ours())
        for target in TARGETS:
            self.assertEqual(snapshot(root)[target][1], 0o755, target)
        self.ok(root.dpkg("--install", str(self.update(top=NEW_TOP, mode=0o750))))
        for target in TARGETS:
            self.assertEqual(snapshot(root)[target][1], 0o750, target)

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
        # Nothing is written, and dpkg goes on. The files of the group stay as they were: patched before the update.
        root = self.root(self.owner_deb(), self.ours())
        before = {target: root.read(target) for target in TARGETS}
        missing = fakepkg.FAILPOINTS + 'patch() { echo "patch: command not found" >&2; return 127; }\n'
        root.install(self.ours("2", points=missing))
        result = self.ok(root.dpkg("--install", str(self.update())))
        self.assertIn("patch: big-icons failed, its files stay as they are\n", result.stdout)
        self.assertIn("patch: clock failed, its files stay as they are\n", result.stdout)
        self.assertEqual({target: root.read(target) for target in TARGETS}, before)
        self.assertEqual(self.temporaries(root), [])
        self.assertEqual(root.status("ours"), "ii")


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
        result = root.install(self.ours(patch_files=patches() | RED))
        self.assertNotIn("waiting", result.stdout)
        self.assertPatched(root, **{name: owner_text(name) for name in "abc"})
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root(self.owner_deb()))
        # Purged right away, before a configure: the same.
        self.ok(purged.dpkg("--unpack", str(self.ours(patch_files=patches() | RED))))
        self.ok(purged.dpkg("--purge", "ours"))
        expected = self.machine(former())
        self.assertSame(purged, expected)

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

    def test_patch_over_foreign_diversion_changes_nothing(self) -> None:
        for name, diversion in (
            ("another package", ("--package", "other", "--rename", "--divert", f"{C}.other", "--add", C)),
            ("local, not declared", ("--local", "--rename", "--divert", f"{C}.distrib", "--add", C)),
        ):
            with self.subTest(name):
                root = self.root(self.owner_deb())
                dpkg_divert(root, *diversion)
                root.write(C, "somebody's\n")
                before, diverted = snapshot(root), root.diversions()[C]
                result = self.ok(root.dpkg("--install", str(self.ours())))
                self.assertIn(f"{C} is already diverted by", result.stdout)
                self.assertIn("patch: clock failed, its files stay as they are\n", result.stdout)
                self.assertEqual(root.diversions()[C], diverted)
                for path in (B, C, diverted[0]):
                    self.assertEqual(snapshot(root)[path], before[path], path)
                self.assertEqual(root.read(A), patched_text("a", owner_text("a")))

    def test_frozen_file(self) -> None:
        # A person made sure that c.js stays (chattr +i) after it was patched: b.js stays patched too.
        root = self.root(self.owner_deb(), self.ours())
        before = (root.read(B), root.read(C))
        root.install(self.ours("2", points=frozen_points(C)))
        result = self.ok(root.dpkg("--install", str(self.update(edits={"b": 9}))))
        self.assertIn(f"divert: {C} cannot be changed, left alone\n", result.stdout)
        self.assertEqual((root.read(B), root.read(C)), before)
        self.assertWhole(root)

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

    def test_purged_before_configure(self) -> None:
        root = self.root(self.owner_deb(), self.ours())
        self.ok(root.dpkg("--unpack", str(self.ours("2"))))
        self.assertEqual(root.status("ours"), "iU")
        self.ok(root.dpkg("--purge", "ours"))
        self.assertSame(root, self.root(self.owner_deb()))


class ConditionTests(PatchCase):
    """caramos_patches_apply behind `||`, where sh ignores `set -e` also in the subshell of a group: with each command
    failing in turn, nothing is half written, and no line says that a group was applied when it was not."""

    def run_apply(self, root: FakeRoot, number: int) -> tuple[str, bool]:
        libs = "".join(f'. "{LIB}/{name}.sh"; ' for name in ("common", "originals", "divert", "patches"))
        code = f"set -e\n{failing_commands()}{libs}\ncaramos_event=triggered\ncaramos_patches_apply || exit 9\n"
        env = root.env(kill_at=number) | {
            "DPKG_ROOT": str(root.base),
            "DPKG_ADMINDIR": str(root.admindir),
            "DPKG_MAINTSCRIPT_PACKAGE": "ours",
        }
        result = subprocess.run(["sh"], input=code, env=env, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        (root.base / "tmp" / fakepkg.COUNT_FILE).unlink(missing_ok=True)
        hit = root.base / "tmp/caramos-qa-hit"
        reached = hit.exists()
        hit.unlink(missing_ok=True)
        return result.stdout, reached

    def test_every_command_that_fails(self) -> None:
        for name, kwargs in (("update", {"top": NEW_TOP}), ("no longer fits", {"edits": {"a": 14, "b": 9}})):
            with self.subTest(name):
                start = self.root(self.owner_deb(), self.ours())
                # The owner's files change under the diversion; the trigger is what this test runs by hand.
                self.ok(start.dpkg("--unpack", "--no-triggers", str(self.update(**kwargs))))
                done = self.copy(start)
                log, _ = self.run_apply(done, 100000)
                self.assertIn("patch: applied clock" if name == "update" else "patch: skipped clock", log)
                expected = snapshot(done)
                number, reached, failures = 0, True, 0
                while reached:
                    number += 1
                    root = self.copy(start)
                    output, reached = self.run_apply(root, number)
                    with self.subTest(number=number):
                        files = snapshot(root)
                        self.assertEqual(whole(files), [])
                        self.assertEqual([path for path in files if ".caramos-" in path], [])
                        for group, targets in (("big-icons", (A,)), ("clock", (B, C))):
                            if f"patch: applied {group}" in output or f"patch: skipped {group}" in output:
                                for target in targets:
                                    self.assertEqual(files[target], expected[target], target)
                        failures += "failed" in output
                        self.run_apply(root, 100000)
                        self.assertEqual(snapshot(root), expected)
                    shutil.rmtree(root.base)
                self.assertGreater(failures, 3)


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
    problems += [f"{where}, purged: {path} is left" for path in files if path.endswith(".real") or ".caramos-" in path]
    if purged.diversions():
        problems.append(f"{where}, purged: {purged.diversions()}")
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

    def sweep(self, call: tuple[str, ...], make: Callable[[Path], FakeRoot], files: dict[str, str] | None = None) -> None:
        """`make(ours)` gives the computer before the call; OURS in the call stands for our package."""
        folder = self.folder("sweep")
        # At most four: each dpkg call under fakeroot takes memory, and the job has 4 GB.
        workers = min(4, len(os.sched_getaffinity(0)))
        problems: list[str] = []
        counts = []
        with ProcessPoolExecutor(workers) as pool:
            for failing in (False, True):
                ours = self.ours(points=failing_commands() if failing else fakepkg.FAILPOINTS, patch_files=files)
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

        self.sweep(("--install", "OURS"), make, patches() | RED)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_owners_update(self) -> None:
        self.sweep(("--install", str(self.update())), self.installed)

    def test_update_that_no_longer_fits(self) -> None:
        # The dangerous one: c.js goes back first, then b.js.
        self.sweep(("--install", str(self.update(edits={"a": 14, "b": 9}))), self.installed)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_remove(self) -> None:
        self.sweep(("--remove", "ours"), self.installed)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_purge(self) -> None:
        self.sweep(("--purge", "ours"), self.installed)


# --- the real files --------------------------------------------------------------------------------------------

# The lines that 2d will write (plan-phase-2d.md), with the file that the others call first.
REAL_LINES = {
    "cinnamon-common": [
        ("running-dot", "/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js"),
        ("wallpaper-collection", "/usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py"),
        ("lunar", "/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js"),
        ("lunar", "/usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js"),
        ("hidden-password", "/usr/share/cinnamon/js/misc/inputMethod.js"),
        ("tray-order", "/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js"),
        ("taskbar-room", "/usr/share/cinnamon/js/ui/panel.js"),
    ],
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
            for path in realfiles.PATCHES.glob("*/*/*.patch")
        }
        return self.ours(lines=lines, patch_files=files)

    def test_real_patches_on_real_files(self) -> None:
        today = {item.path: item for item in realfiles.PRISTINE if item.patch}
        forms = {form.sha256[:8]: form for form in realfiles.FORMS}

        def patched(*paths: str) -> dict[str, bytes]:
            return {path: realfiles.apply_patch(today[path].patch_file, today[path].file.read_bytes()) or b"" for path in paths}

        def form(*ids: str) -> dict[str, bytes]:
            return {forms[i].path: realfiles.form_bytes(forms[i]) for i in ids}

        window, backgrounds, calendar, applet, password, tray, panel, nemo, ui, app = today
        iso = patched(window, backgrounds, applet, password) | form("a0b92d13", "a62b1b23", "d0557a7f")
        machines: dict[str, dict[str, bytes]] = {
            "Mint 22.3": {},
            "1.5.4 ISO": iso,
            "1.5.4.12": iso | patched(panel, nemo),
            "lunar mark orange": patched(applet) | form("93872e2a"),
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
                self.assertEqual(result.stdout.count("patch: applied"), 8)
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
