"""The patch files of patches/ on the real files of Mint 22.3 (design 4.4).

Each one gives the bytes caramos-ota's function gives today (tests/data/mint-22.3/index.tsv holds the checksums), and
each older form found on a 1.x machine goes back to the bytes dpkg records for Mint's package.
tools/qa/tests/test_patches_match_functions.py compares the patches with the functions themselves: this package's tests
do not have caramos-ota's code.
"""

from __future__ import annotations

import ast
import hashlib
import re
import tempfile
import unittest
from pathlib import Path

import realfiles
from realfiles import FORMS, MINT, PATCHES, PRISTINE, MintFile, apply_patch, form_bytes, run_patch

PATCHED = [item for item in PRISTINE if item.patch is not None]
APPLETS = "/usr/share/cinnamon/applets"
# "<file name>.patch", or "<file name>.1x-<first 8 of the form's sha256>.patch".
PATCH_NAME_RE = re.compile(r"(?P<target>.+?)(?:\.1x-(?P<form>[0-9a-f]{8}))?\.patch")


def md5(content: bytes) -> str:
    return hashlib.md5(content).hexdigest()


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def patched(item: MintFile) -> bytes:
    """Mint's file with its patch."""
    content = apply_patch(item.patch_file, item.file.read_bytes())
    if content is None:
        raise AssertionError(f"{item.patch_file} does not apply to {item.file}")
    return content


def labels(patch: Path) -> list[tuple[str, str]]:
    """The two file names of each ---/+++ pair of a patch file."""
    lines = patch.read_text(encoding="utf-8").splitlines()
    return [
        (old.removeprefix("--- "), new.removeprefix("+++ "))
        for old, new in zip(lines, lines[1:])
        if old.startswith("--- ") and new.startswith("+++ ")
    ]


def mint_file(path: str) -> MintFile:
    return next(item for item in PRISTINE if item.path == path)


class MintFilesTest(unittest.TestCase):
    def test_data_is_mints(self) -> None:
        """Every file is the one dpkg installed: its md5 is the one of the package's md5sums."""
        for item in PRISTINE:
            with self.subTest(path=item.path):
                self.assertEqual(md5(item.file.read_bytes()), item.md5)

    def test_every_file_is_in_the_index(self) -> None:
        on_disk = {path for path in MINT.rglob("*") if path.is_file()}
        self.assertEqual(on_disk, {item.file for item in PRISTINE} | {MINT / "index.tsv"})


class PatchFilesTest(unittest.TestCase):
    def test_each_patch_gives_the_known_result(self) -> None:
        self.assertEqual(len(PATCHED), 10)
        for item in PATCHED:
            with self.subTest(patch=item.patch, path=item.path):
                self.assertEqual(sha256(patched(item)), item.patched_sha256)

    def test_a_patched_file_is_refused(self) -> None:
        """patch exits 1 on a file that has the patch already and leaves it as it is, never takes the patch out."""
        for item in PATCHED:
            with self.subTest(patch=item.patch, path=item.path), tempfile.TemporaryDirectory() as folder:
                content, source = patched(item), Path(folder, "source")
                source.write_bytes(content)
                self.assertFalse(run_patch(item.patch_file, source, Path(folder, "result")))
                self.assertEqual(source.read_bytes(), content)
                self.assertIsNone(apply_patch(item.patch_file, content))

    def test_one_target_per_file(self) -> None:
        targets: dict[str, str] = {}
        for patch in sorted(PATCHES.rglob("*.patch")):
            name = patch.relative_to(PATCHES).parts[0]
            with self.subTest(patch=str(patch.relative_to(PATCHES))):
                self.assertEqual(len(labels(patch)), 1)
                old, new = labels(patch)[0]
                self.assertTrue(old.startswith("a/") and new.startswith("b/"), (old, new))
                path = old.removeprefix("a")
                self.assertEqual(new.removeprefix("b"), path)
                self.assertEqual(PATCH_NAME_RE.fullmatch(patch.name)["target"], Path(path).name)
                self.assertEqual(targets.setdefault(path, name), name, "two patches change this file")
        for item in PATCHED:
            with self.subTest(path=item.path):
                self.assertEqual(targets.get(item.path), item.patch)

    def test_every_patch_file_is_in_an_index(self) -> None:
        """A file under a name of the index that neither index lists would ship without a test."""
        known = {item.patch_file for item in PATCHED} | {form.diff for form in FORMS}
        on_disk = {path for item in PATCHED for path in (PATCHES / item.patch).rglob("*") if path.is_file()}
        self.assertEqual(on_disk, known)

    def test_python_targets_still_parse(self) -> None:
        targets = [item for item in PATCHED if item.path.endswith(".py")]
        self.assertEqual({Path(item.path).name for item in targets}, {"cs_backgrounds.py", "app.py"})
        for item in targets:
            with self.subTest(path=item.path):
                ast.parse(patched(item), item.path)

    def test_lines_that_looks_reads(self) -> None:
        """CaramOS Looks copies these files for an account and stops when these lines are not in them."""
        app_group = patched(mint_file(f"{APPLETS}/grouped-window-list@cinnamon.org/appGroup.js")).decode()
        self.assertIn("this.iconSize = this.state.isHorizontal ? 32", app_group)
        self.assertIn("this.actor.height = 40 * global.ui_scale;", app_group)
        calendar = patched(mint_file(f"{APPLETS}/calendar@cinnamon.org/calendar.js")).decode()
        self.assertIn("// CARAMOS_LUNAR_START", calendar)

    def test_one_line_patches_ignore_their_neighbours(self) -> None:
        """The three patches without context replace single lines (two in app.py), wherever Mint moves them."""
        without_context = [item for item in PATCHED if not re.search(r"^ ", item.patch_file.read_text("utf-8"), re.M)]
        self.assertEqual({item.patch for item in without_context}, {"nemo-menu-spaces", "mintreport-look"})
        self.assertEqual(len(without_context), 3)
        for item in without_context:
            with self.subTest(path=item.path):
                before, after = item.file.read_bytes().splitlines(True), patched(item).splitlines(True)
                numbers = [index for index, (old, new) in enumerate(zip(before, after)) if old != new]
                self.assertEqual(len(numbers), 2 if item.path.endswith("/app.py") else 1)
                for lines in (before, after):
                    for number in reversed(numbers):
                        lines[number - 1] = b"another line above\n"
                        lines[number + 1] = b"another line below\n"
                        lines.insert(number - 1, b"one more line\n")  # so the second line moves further than the first
                self.assertEqual(apply_patch(item.patch_file, b"".join(before)), b"".join(after))


class FormsTest(unittest.TestCase):
    def test_forms_are_reproduced(self) -> None:
        # The forms known when the patches were written; a later replay of the older ISOs can only add some.
        self.assertLessEqual({"a0b92d13", "a62b1b23", "93872e2a", "d0557a7f"}, {form.sha256[:8] for form in FORMS})
        for form in FORMS:
            with self.subTest(diff=form.diff.name):
                self.assertEqual(sha256(form_bytes(form)), form.sha256)
                self.assertEqual(PATCH_NAME_RE.fullmatch(form.diff.name)["form"], form.sha256[:8])
                self.assertEqual(form.diff.parent, mint_file(form.path).patch_file.parent)
                self.assertNotEqual(form.sha256, mint_file(form.path).patched_sha256)

    def test_forms_go_back(self) -> None:
        """Reversed, a form's own diff and a patch give the bytes dpkg records: what is diverted is Mint's file."""
        for form in FORMS:
            with self.subTest(diff=form.diff.name):
                self.assertEqual(md5(apply_patch(form.diff, form_bytes(form), reverse=True)), mint_file(form.path).md5)
        for item in PATCHED:
            with self.subTest(patch=item.patch, path=item.path):
                self.assertEqual(md5(apply_patch(item.patch_file, patched(item), reverse=True)), item.md5)


class ApplyPatchTest(unittest.TestCase):
    def test_a_broken_patch_file_is_an_error(self) -> None:
        """Only "does not apply" is None; a patch file that patch cannot read must not look like that."""
        with self.assertRaises(realfiles.PatchError):
            apply_patch(MINT / "index.tsv", b"text\n")


if __name__ == "__main__":
    unittest.main()
