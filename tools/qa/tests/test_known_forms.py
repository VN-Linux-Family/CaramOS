"""Every form of a patched file that CaramOS 1.x left on machines can go back to its owner's bytes (design 4.4).

tools/build/adoption/forms/index.tsv lists the forms that the replay of the old releases found. The packages patch a
file that migrations changed in place only when one of these gives what dpkg recorded: today's patch, or a diff
<file name>.1x-<id>.patch next to it, taken back; or the file without its marked lines, when their checksum is in
<file name>.1x-blocks. A machine with a form that has none of them keeps it until the owner's next update, so this test
turns red when a later replay finds one, and says what to add.
"""

from __future__ import annotations

import unittest
from collections.abc import Collection, Iterable
from pathlib import Path, PurePosixPath

from cinnamon_patch_check import PACKAGES_ONLY, PATCHES, REPOSITORY, Line, load_lines

FORMS = REPOSITORY / "tools/build/adoption/forms"
NO_ORIGINAL, CHECKSUM_ONLY = "no original here", "checksum only"


def rows(index: Path) -> list[list[str]]:
    lines = index.read_text(encoding="utf-8").splitlines()
    return [line.split("\t") for line in lines if line and not line.startswith("#")]


def forms_today() -> dict[str, set[str]]:
    """Target -> the sha256 of the owner's file with today's patch. test_patch_files.py checks these checksums."""
    today: dict[str, set[str]] = {}
    for index in (PATCHES.parent / "tests/data").glob("mint-*/index.tsv"):
        for path, _package, _version, _md5, patch, sha256 in rows(index):
            if patch != "-":
                today.setdefault(path, set()).add(sha256)
    return today


def forms_by_blocks() -> set[tuple[str, str]]:
    """(target, sha256) of the forms that the package knows by their marked lines. tools/build/tests/test_lunar_forms.py
    makes them, and sees that the package gives the owner's file back."""
    index = PATCHES.parent / "tests/data/forms-1.x/index.tsv"
    return {(path, sha256) for path, sha256, _where, diff in rows(index) if diff.endswith(".1x-blocks")}


def without_a_diff(forms: Iterable[list[str]], lines: Iterable[Line], today: dict[str, set[str]],
                   by_blocks: Collection[tuple[str, str]] = ()) -> list[str]:
    """One message for each form of a file patched in place that nothing here takes back to its owner's file."""
    names = {f"/{line.path}": line.name for line in lines if not line.local}
    problems = []
    for path, _owner, sha256, releases, diff in forms:
        name = names.get(path)
        if name is None or sha256 in today.get(path, set()):
            continue
        what = f"{path}: form {sha256[:8]} of {releases}"
        file_name = f"{PurePosixPath(path).name}.1x-{sha256[:8]}.patch"
        if diff == CHECKSUM_ONLY:
            if (path, sha256) not in by_blocks:
                problems.append(f"{what}: put the checksum of its marked lines into patches/{name}/<series>/"
                                f"{PurePosixPath(path).name}.1x-blocks and a row into tests/data/forms-1.x/index.tsv")
        elif diff == NO_ORIGINAL:
            problems.append(f"{what}: the owner's file of that version is missing, so there is no diff to copy")
        elif not any((PATCHES / name).glob(f"*/{file_name}")):
            problems.append(f"{what}: copy forms/{diff} to patches/{name}/<series>/{file_name}")
    return problems


class KnownFormsTest(unittest.TestCase):
    def test_every_known_form_has_a_diff(self) -> None:
        forms, lines, today = rows(FORMS / "index.tsv"), load_lines(PATCHES.parent / "debian"), forms_today()
        # It looked at something: each file patched in place has a form in the replay, but those that 1.x never changed.
        patched = {f"/{line.path}" for line in lines if not line.local and line.name not in PACKAGES_ONLY}
        self.assertEqual(patched - {row[0] for row in forms}, set())
        self.assertEqual(without_a_diff(forms, lines, today, forms_by_blocks()), [])

    def test_a_missing_form_is_named(self) -> None:
        tray = "usr/share/cinnamon/applets/systray@cinnamon.org/applet.js"
        known = "a0b92d13050773962a2eb1ab5a6a94fe72d708464d4431dfab01f04121635261"
        new, releases = "0123456789abcdef" * 4, "iso:1.2.0-cinnamon,ota:1.2.1"
        forms = [
            [f"/{tray}", "cinnamon-common", known, "iso:1.5.4-cinnamon", "x/a0b92d13.patch"],
            [f"/{tray}", "cinnamon-common", new, releases, "x/01234567.patch"],
        ]
        line = Line("tray-order", tray, "cinnamon-common", False)
        self.assertEqual(
            without_a_diff(forms, [line], {}),
            [f"/{tray}: form 01234567 of {releases}: copy forms/x/01234567.patch to "
             "patches/tray-order/<series>/applet.js.1x-01234567.patch"],
        )
        # Without the owner's file there is nothing to copy; today's form needs nothing, nor does a file that a
        # migration diverted: its original is at .distrib.
        forms[1][4] = NO_ORIGINAL
        [message] = without_a_diff(forms, [line], {})
        self.assertIn("form 01234567", message)
        self.assertIn("the owner's file of that version is missing", message)
        self.assertEqual(without_a_diff(forms, [line], {f"/{tray}": {new}}), [])
        self.assertEqual(without_a_diff(forms, [line._replace(local=True)], {}), [])
        # One whose text nobody keeps is known by its marked lines, or named.
        forms[1][4] = CHECKSUM_ONLY
        self.assertEqual(without_a_diff(forms, [line], {}, {(f"/{tray}", new)}), [])
        [message] = without_a_diff(forms, [line], {}, {(f"/{tray}", known)})
        self.assertIn("form 01234567", message)
        self.assertIn("patches/tray-order/<series>/applet.js.1x-blocks", message)


if __name__ == "__main__":
    unittest.main()
