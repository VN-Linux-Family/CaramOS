"""Every form of a patched file that CaramOS 1.x left on machines can go back to its owner's bytes (design 4.4).

tools/build/adoption/forms/index.tsv lists the forms that the replay of the old releases found. The packages patch a
file that migrations changed in place only after today's patch, or a diff <file name>.1x-<id>.patch next to it, taken
back gives what dpkg recorded. A machine with a form that has neither keeps it until the owner's next update, so this
test turns red when a later replay finds one, and says what to copy.
"""

from __future__ import annotations

import unittest
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from cinnamon_patch_check import PATCHES, REPOSITORY, Line, load_lines

FORMS = REPOSITORY / "tools/build/adoption/forms"
NO_ORIGINAL = "no original here"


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


def without_a_diff(forms: Iterable[list[str]], lines: Iterable[Line], today: dict[str, set[str]]) -> list[str]:
    """One message for each form of a file patched in place that nothing here takes back to its owner's file."""
    names = {f"/{line.path}": line.name for line in lines if not line.local}
    problems = []
    for path, _owner, sha256, releases, diff in forms:
        name = names.get(path)
        if name is None or sha256 in today.get(path, set()):
            continue
        what = f"{path}: form {sha256[:8]} of {releases}"
        file_name = f"{PurePosixPath(path).name}.1x-{sha256[:8]}.patch"
        if diff == NO_ORIGINAL:
            problems.append(f"{what}: the owner's file of that version is missing, so there is no diff to copy")
        elif not any((PATCHES / name).glob(f"*/{file_name}")):
            problems.append(f"{what}: copy forms/{diff} to patches/{name}/<series>/{file_name}")
    return problems


class KnownFormsTest(unittest.TestCase):
    def test_every_known_form_has_a_diff(self) -> None:
        forms, lines, today = rows(FORMS / "index.tsv"), load_lines(PATCHES.parent / "debian"), forms_today()
        # It looked at something: each file patched in place has a form in the replay, or 1.x never changed it.
        self.assertEqual({f"/{line.path}" for line in lines if not line.local} - {row[0] for row in forms}, set())
        self.assertEqual(without_a_diff(forms, lines, today), [])

    def test_a_missing_form_is_named(self) -> None:
        calendar = "usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js"
        known = "a62b1b2387e8bddf83aae32309cb5ae166c778fbb0c1f27f323db32c96d32142"
        new, releases = "0123456789abcdef" * 4, "iso:1.2.0-cinnamon,ota:1.2.1"
        forms = [
            [f"/{calendar}", "cinnamon-common", known, "ota:1.5.4.12", "x/a62b1b23.patch"],
            [f"/{calendar}", "cinnamon-common", new, releases, "x/01234567.patch"],
        ]
        line = Line("lunar", calendar, "cinnamon-common", False)
        self.assertEqual(
            without_a_diff(forms, [line], {}),
            [f"/{calendar}: form 01234567 of {releases}: copy forms/x/01234567.patch to "
             "patches/lunar/<series>/calendar.js.1x-01234567.patch"],
        )
        # Without the owner's file there is nothing to copy; today's form needs nothing, nor does a file that a
        # migration diverted: its original is at .distrib.
        forms[1][4] = NO_ORIGINAL
        [message] = without_a_diff(forms, [line], {})
        self.assertIn("form 01234567", message)
        self.assertIn("the owner's file of that version is missing", message)
        self.assertEqual(without_a_diff(forms, [line], {f"/{calendar}": {new}}), [])
        self.assertEqual(without_a_diff(forms, [line._replace(local=True)], {}), [])


if __name__ == "__main__":
    unittest.main()
