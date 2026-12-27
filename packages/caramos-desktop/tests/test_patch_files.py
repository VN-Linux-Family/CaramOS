"""The patch files of patches/ on the real files of Mint 22.3 (design 4.4).

Each one gives the bytes caramos-ota's function gives today (tests/data/mint-22.3/index.tsv holds the checksums), and
each older form found on a 1.x machine goes back to the bytes dpkg records for Mint's package.
tools/qa/tests/test_patches_match_functions.py compares the patches with the functions themselves: this package's tests
do not have caramos-ota's code.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import realfiles
from realfiles import FORMS, MINT, MINT_27, PATCHES, PRISTINE, PRISTINE_27, MintFile, apply_patch, form_bytes, run_patch

PATCHED = [item for item in PRISTINE if item.patch is not None]
APPLETS = "/usr/share/cinnamon/applets"
CALENDAR = f"{APPLETS}/calendar@cinnamon.org/calendar.js"
# "<file name>.patch", or "<file name>.1x-<first 8 of the form's sha256>.patch".
PATCH_NAME_RE = re.compile(r"(?P<target>.+?)(?:\.1x-(?P<form>[0-9a-f]{8}))?\.patch")


# The older forms that a diff next to the patch makes; the others are known by a checksum.
WITH_TEXT = [form for form in FORMS if form.text_is_kept]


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


class Cinnamon68Test(unittest.TestCase):
    """The patches for Mint 27's Cinnamon, which the packages of 1.x carry."""

    def test_each_fits_mints_new_file(self) -> None:
        self.assertEqual({item.file for item in PRISTINE_27}, {path for path in MINT_27.rglob("*") if path.is_file()})
        for item in PRISTINE_27:
            with self.subTest(path=item.path):
                self.assertEqual(item.patch_file.parent.name, "6.8")
                self.assertEqual(md5(item.file.read_bytes()), item.md5)
                self.assertEqual(sha256(patched(item)), item.patched_sha256)

    def test_a_name_has_one_only_where_that_of_6_6_does_not_fit(self) -> None:
        fits: dict[str, bool] = {}
        for item in PRISTINE_27:
            old = PATCHES / item.patch / "6.6" / item.patch_file.name
            fits[item.patch] = fits.get(item.patch, True) and apply_patch(old, item.file.read_bytes()) is not None
        self.assertEqual(fits, {"lunar": False, "running-dot": False, "taskbar-room": False})


class PatchFilesTest(unittest.TestCase):
    def test_each_patch_gives_the_known_result(self) -> None:
        self.assertEqual(len(PATCHED), 12)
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
        known = {item.patch_file for item in (*PATCHED, *PRISTINE_27)} | {form.diff for form in FORMS}
        on_disk = {path for item in PATCHED for path in (PATCHES / item.patch).rglob("*") if path.is_file()}
        self.assertEqual(on_disk, known)

    def test_python_targets_still_parse(self) -> None:
        targets = [item for item in PATCHED if item.path.endswith(".py")]
        self.assertEqual({Path(item.path).name for item in targets}, {"cs_backgrounds.py", "app.py", "cs_user.py", "passwordEntry.py"})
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

    def test_a_taskbar_icon_fits_its_button_at_any_scale(self) -> None:
        """St.Icon multiplies its size by the scale itself, Clutter's heights are pixels of the screen. With the scale in
        both, an icon at 200 % was 128 pixels in a button of 80: the classic layout lost its top and bottom."""
        app_group = patched(mint_file(f"{APPLETS}/grouped-window-list@cinnamon.org/appGroup.js")).decode()
        self.assertIn("this.iconSize = this.state.isHorizontal ? 32 : iconSize;", app_group)
        self.assertIn("this.actor.height = 40 * global.ui_scale;", app_group)

    def test_one_line_patches_ignore_their_neighbours(self) -> None:
        """The three patches without context replace single lines (three in app.py), wherever Mint moves them."""
        without_context = [item for item in PATCHED if not re.search(r"^ ", item.patch_file.read_text("utf-8"), re.M)]
        self.assertEqual({item.patch for item in without_context}, {"nemo-menu-spaces", "mintreport-look"})
        self.assertEqual(len(without_context), 3)
        for item in without_context:
            with self.subTest(path=item.path):
                before, after = item.file.read_bytes().splitlines(True), patched(item).splitlines(True)
                numbers = [index for index, (old, new) in enumerate(zip(before, after)) if old != new]
                self.assertEqual(len(numbers), 3 if item.path.endswith("/app.py") else 1)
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
        for form in WITH_TEXT:
            with self.subTest(diff=form.diff.name):
                self.assertEqual(sha256(form_bytes(form)), form.sha256)
                self.assertEqual(PATCH_NAME_RE.fullmatch(form.diff.name)["form"], form.sha256[:8])
                self.assertEqual(form.diff.parent, mint_file(form.path).patch_file.parent)
                self.assertNotEqual(form.sha256, mint_file(form.path).patched_sha256)

    def test_forms_go_back(self) -> None:
        """Reversed, a form's own diff and a patch give the bytes dpkg records: what is diverted is Mint's file."""
        for form in WITH_TEXT:
            with self.subTest(diff=form.diff.name):
                self.assertEqual(md5(apply_patch(form.diff, form_bytes(form), reverse=True)), mint_file(form.path).md5)
        for item in PATCHED:
            with self.subTest(patch=item.patch, path=item.path):
                self.assertEqual(md5(apply_patch(item.patch_file, patched(item), reverse=True)), item.md5)


    def test_forms_known_by_a_checksum(self) -> None:
        """Of the older calendars nobody keeps the text, only one checksum each: the package's list has one for each
        form of the index. tools/build/tests/test_lunar_forms.py makes the forms and compares the checksums."""
        forms = [form for form in FORMS if form not in WITH_TEXT]
        self.assertEqual({(form.path, form.diff) for form in forms},
                         {(CALENDAR, PATCHES / "lunar/6.6/calendar.js.1x-blocks")})
        listed = [line.split()[0] for line in forms[0].diff.read_text("utf-8").splitlines() if not line.startswith("#")]
        self.assertEqual(len(set(listed)), len(listed))
        self.assertEqual(len(listed), len(forms))
        for checksum in listed:
            self.assertRegex(checksum, r"^[0-9a-f]{64}$")
        self.assertNotIn(realfiles.STAND_IN_SHA256, listed)


class CalendarClientTest(unittest.TestCase):
    """The calendar applet's watch over the computer waking up. Cinnamon makes its UPower client with `new`, which leaves
    it without its connection: libupower-glib 1.90 crashed Cinnamon when the client was freed, as the applet went off the
    bar (24/12; `gjs` alone does the same)."""

    def run_js(self, client: str) -> str:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        applet = patched(mint_file(f"{APPLETS}/calendar@cinnamon.org/applet.js")).decode("utf-8")
        begin = applet.index("// https://bugzilla.gnome.org/show_bug.cgi?id=655129")
        lines = applet[begin:applet.index("// Change the format string if the mouse is over the calender")]
        script = f"""
            const Lang = {{ bind: (self, f) => f.bind(self) }};
            const said = [];
            class Client {{
                constructor() {{ said.push('new Client()'); }}
                static new() {{ return {client}; }}
                connect(signal) {{ if (signal === 'notify-resume') throw new Error('no such signal'); said.push(signal); }}
            }}
            Client.whole = () => Object.create(Client.prototype);
            const UPowerGlib = {{ Client }};
            (function () {{ {lines} }}).call({{ _updateClockAndDate() {{}} }});
            process.stdout.write(said.join(' '));
        """
        done = subprocess.run([node, "-"], input=script, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_the_client_has_its_connection(self) -> None:
        self.assertEqual(self.run_js("Client.whole()"), "notify::resume")

    def test_without_upower_the_calendar_still_loads(self) -> None:
        """UPowerGlib.Client.new() gives null when UPower does not answer."""
        self.assertEqual(self.run_js("null"), "")


class LunarCalendarTest(unittest.TestCase):
    """The calculation that the patch of calendar.js adds, one of four copies that tools/lunar/lunar_table.py writes."""

    def js(self, expression: str) -> object:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        added = [line[1:] for line in mint_file(CALENDAR).patch_file.read_text("utf-8").splitlines()
                 if line.startswith("+") and not line.startswith("+++")]
        end = next(index for index, line in enumerate(added) if "CARAMOS_LUNAR_END" in line)
        script = "\n".join(added[:end]) + f"\nprocess.stdout.write(JSON.stringify({expression}));\n"
        return json.loads(subprocess.run([node, "-"], input=script, check=True, capture_output=True, text=True).stdout)

    def test_every_day_of_the_list(self) -> None:
        """Every day of the lunar months 1900-2199. caramos-ota and xfce4-caramos-plugin hold their copies to the same
        list."""
        lines = (MINT.parent / "lunar-months.tsv").read_text(encoding="utf-8").splitlines()
        months = [line.split("\t") for line in lines if not line.startswith("#")]
        self.assertEqual(len(months), 3712)
        found = self.js(f"""(() => {{
            const wrong = [];
            for (const [first, year, month, leap, length] of {json.dumps(months)}) {{
                for (let day = 1; day <= Number(length); day++) {{
                    const date = new Date(Date.parse(first + 'T00:00:00Z') + (day - 1) * 86400000);
                    const l = caramosLunar(date.getUTCDate(), date.getUTCMonth() + 1, date.getUTCFullYear());
                    if (!l || [l.year, l.month, l.leap ? 1 : 0, l.day].join() !== [year, month, leap, day].join())
                        wrong.push([first, day, l]);
                }}
            }}
            return wrong.slice(0, 5);
        }})()""")
        self.assertEqual(found, [])

    def test_words(self) -> None:
        self.assertEqual(
            self.js("[new Date(2026, 1, 21), new Date(2025, 6, 25), new Date(2300, 0, 1)]"
                    ".flatMap(date => ['vi_VN', 'C'].map(language => caramosLunarText(date, language)))"),
            ["Âm lịch: mùng 5 tháng Giêng năm Bính Ngọ", "Lunar calendar: day 5 of month 1, Bính Ngọ year",
             "Âm lịch: mùng 1 tháng 6 nhuận năm Ất Tỵ", "Lunar calendar: day 1 of month 6 (leap), Ất Tỵ year", "", ""])


class ApplyPatchTest(unittest.TestCase):
    def test_a_broken_patch_file_is_an_error(self) -> None:
        """Only "does not apply" is None; a patch file that patch cannot read must not look like that."""
        with self.assertRaises(realfiles.PatchError):
            apply_patch(MINT / "index.tsv", b"text\n")


if __name__ == "__main__":
    unittest.main()
