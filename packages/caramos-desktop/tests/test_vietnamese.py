"""Mint 27's own programs in Vietnamese: series/resolute/po/ and the patches vietnamese-*."""

from __future__ import annotations

import gettext
import io
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from fakepkg import PACKAGE_DIR, SERIES
from harness import debs
from realfiles import PRISTINE_27, apply_patch

PO = PACKAGE_DIR / "series/resolute/po"
PROGRAMS = ("clockenstein", "superlight", "unfold", "velocitty", "xepub")  # the others: test_vietnamese_words.py
LANGPACK = "usr/share/locale-langpack/vi/LC_MESSAGES"
# %d, %s, %(name)s, {text}, and %% as it is.
PLACE_RE = re.compile(r"%(?:\(\w+\))?[ds%]|\{\w+\}")
NAMES = [item for item in PRISTINE_27 if (item.patch or "").startswith("vietnamese-")]


def catalog(program: str) -> gettext.GNUTranslations:
    made = subprocess.run(["msgfmt", "-c", "-o", "-", str(PO / program / "vi.po")], capture_output=True, check=True)
    return gettext.GNUTranslations(io.BytesIO(made.stdout))


class CatalogTests(unittest.TestCase):
    def test_every_text_has_its_places(self) -> None:
        """A lost %s is an error in the program, in Vietnamese only."""
        for program in PROGRAMS:
            texts = {key: text for key, text in catalog(program)._catalog.items() if key != ""}
            self.assertGreater(len(texts), 80)
            for key, text in texts.items():
                english = key[0] if isinstance(key, tuple) else key
                with self.subTest(program=program, text=english):
                    self.assertTrue(text.strip())
                    self.assertEqual(sorted(PLACE_RE.findall(text)), sorted(PLACE_RE.findall(english)))
                    self.assertEqual(text.count("\n"), english.count("\n"))

    def test_the_menu_says_what_the_window_says(self) -> None:
        self.assertEqual(len(NAMES), 10)
        for item in NAMES:
            before = item.file.read_text("utf-8")
            after = apply_patch(item.patch_file, before.encode()).decode().splitlines()
            added = [line for line in after if "[vi]=" in line]
            self.assertEqual([line for line in after if "[vi]=" not in line], before.splitlines())  # nothing else changed
            english = [line for line in before.splitlines() if re.match(r"(Name|GenericName|Comment|Keywords)=", line)]
            self.assertEqual([line.split("[")[0] for line in added], [line.split("=")[0] for line in english], item.path)
            if item.package == "cinnamon-common":
                continue
            words = catalog(item.package.split("-")[0])
            for one, ours in zip(english, added):
                with self.subTest(path=item.path, line=one):
                    self.assertEqual(ours.split("=", 1)[1], words.gettext(one.split("=", 1)[1]))


class PackageTests(unittest.TestCase):
    def test_the_package_has_them_for_mint_27_only(self) -> None:
        [common] = [deb for deb in debs() if deb.name.startswith("caramos-settings-common_")]
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(["dpkg-deb", "-x", str(common), folder], check=True)
            found = sorted(path.stem for path in Path(folder, LANGPACK).glob("*.mo"))
        every = sorted(path.name for path in PO.iterdir())
        self.assertEqual(found, every if SERIES == "resolute" else [])


if __name__ == "__main__":
    unittest.main()
