"""The patch files of caramos-desktop give the bytes caramos-ota's own changes give, on Mint 22.3's files (design 4.4).

A machine of 1.x gets the changes to Cinnamon and Nemo from cinnamon_patches.restore(), a machine on packages from the
patch files. Until the last machine is handed over the two must be the same, so this runs the real restore() on a copy
of Mint's files (packages/caramos-desktop/tests/data/mint-22.3) and compares every file. The two patches of mintreport
are not in restore(): the one-time migrations v1_0_2 (the name) and v1_0_4 (the logo) made those changes. A patch that
does more since the packages came (cinnamon_patch_check.FURTHER) has the form of 1.x next to it; that one is compared.
The patches that came after 1.x (cinnamon_patch_check.PACKAGES_ONLY) have no function in restore().
"""

from __future__ import annotations

import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from types import FunctionType
from unittest import mock

from caramos_ota_update import cinnamon_patches
from caramos_ota_update.context import MigrationContext

DESKTOP_TESTS = Path(__file__).resolve().parents[3] / "packages/caramos-desktop/tests"
sys.path.append(str(DESKTOP_TESTS))  # last, so that no name of that folder hides one of tools/qa

import cinnamon_patch_check  # noqa: E402
import realfiles  # noqa: E402

PACKAGES = ("cinnamon-common", "nemo-data")  # the packages whose files restore() changes
# The migrations restore() runs, by the names it has for them.
MIGRATIONS = tuple(value for name, value in vars(cinnamon_patches).items() if name.endswith("_MIGRATION"))


@contextlib.contextmanager
def moved_to(root: Path) -> Iterator[None]:
    """The paths of the seven migrations lead under root instead of the real system.

    They are module constants and default values of functions. Each change writes a temporary file next to its target
    first (tempfile.mkstemp), so a path missed here fails before anything is written outside root.
    """

    def inside(value: object) -> object:
        return root / value.relative_to("/") if isinstance(value, Path) and value.is_absolute() else value

    real_mkstemp = tempfile.mkstemp

    def mkstemp(*args: object, **kwargs: object) -> tuple[int, str]:
        if not Path(str(kwargs.get("dir"))).is_relative_to(root):
            raise AssertionError(f"a change writes outside the test's folder: {kwargs.get('dir')}")
        return real_mkstemp(*args, **kwargs)

    with contextlib.ExitStack() as stack:
        for name in MIGRATIONS:
            module = cinnamon_patches._migration(name)
            for attribute, value in list(vars(module).items()):
                if isinstance(value, Path) and value.is_absolute():
                    stack.enter_context(mock.patch.object(module, attribute, inside(value)))
                elif isinstance(value, FunctionType) and value.__module__ == module.__name__ and value.__defaults__:
                    defaults = tuple(inside(default) for default in value.__defaults__)
                    stack.enter_context(mock.patch.object(value, "__defaults__", defaults))
        stack.enter_context(mock.patch.object(tempfile, "mkstemp", mkstemp))
        yield


class PatchesMatchFunctionsTest(unittest.TestCase):
    """restore() run once on Mint's files; restored holds what it changed (path -> content)."""

    @classmethod
    def setUpClass(cls) -> None:
        root = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="caramos-restore-")))
        for item in realfiles.PRISTINE:
            target = root / item.path.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(item.file, target)
        with moved_to(root), contextlib.redirect_stdout(io.StringIO()) as log:
            cinnamon_patches.restore(MigrationContext(), root=root)
        cls.log = log.getvalue()
        after = {item.path: (root / item.path.lstrip("/")).read_bytes() for item in realfiles.PRISTINE}
        before = {item.path: item.file.read_bytes() for item in realfiles.PRISTINE}
        cls.restored = {path: content for path, content in after.items() if content != before[path]}

    def test_the_same_bytes(self) -> None:
        for item in realfiles.PRISTINE:
            if item.patch is None or item.package not in PACKAGES or item.patch in cinnamon_patch_check.PACKAGES_ONLY:
                continue
            with self.subTest(patch=item.patch, path=item.path):
                self.assertIn(item.path, self.restored, self.log)
                further = cinnamon_patch_check.FURTHER.get(item.path.lstrip("/"))
                file = item.patch_file.with_name(further) if further else item.patch_file
                patched = realfiles.apply_patch(file, item.file.read_bytes())
                self.assertEqual(self.restored[item.path], patched)

    def test_every_restored_file_has_a_patch(self) -> None:
        patches = {
            item.path
            for item in realfiles.PRISTINE
            if item.patch is not None and item.package in PACKAGES and item.patch not in cinnamon_patch_check.PACKAGES_ONLY
        }
        self.assertEqual(len(patches), 8)
        self.assertEqual(set(self.restored), patches, self.log)
        # A file restore() reads but this test has no copy of would be missing from restored without a word.
        self.assertEqual(set(cinnamon_patches.TARGETS), patches)


if __name__ == "__main__":
    unittest.main()
