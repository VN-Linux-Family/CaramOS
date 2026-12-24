"""The words that only one series changes in other programs (series/README.md, "Words")."""

from __future__ import annotations

import gettext
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = ROOT / "series/resolute/po"


def compiled(suite: str) -> dict[str, dict]:
    """The catalogs that the package of a series gets from its own folder: their path, and what is in them."""
    with tempfile.TemporaryDirectory(prefix="caramos-words-") as folder:
        subprocess.run(["./tools/series-translations.sh", f"series/{suite}", folder], cwd=ROOT, check=True)
        found = {}
        for path in sorted(Path(folder).rglob("*")):
            if path.is_file():
                with path.open("rb") as file:
                    found[str(path.relative_to(folder))] = gettext.GNUTranslations(file)._catalog
        return found


def messages(text: Path) -> dict:
    out = subprocess.run(["msgfmt", "--check", "--output-file=-", str(text)], capture_output=True, check=True).stdout
    with tempfile.TemporaryFile() as file:
        file.write(out)
        file.seek(0)
        return {key: word for key, word in gettext.GNUTranslations(file)._catalog.items() if key}


class SeriesWordsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.built = compiled("resolute")

    def catalog(self, domain: str) -> dict:
        return self.built[f"usr/share/locale/vi_VN/LC_MESSAGES/{domain}.mo"]

    def test_noble_gets_nothing(self) -> None:
        self.assertEqual({}, compiled("noble"))

    def test_the_words_people_see_most(self) -> None:
        nemo = {"Cu_t": "Cắ_t", "_Copy": "Sao _chép", "P_in": "_Ghim", "Unp_in": "Bỏ _ghim",
                "Move to _Trash": "Chuyển vào Thùng _rác"}
        self.assertEqual(nemo, {key: self.catalog("nemo").get(key) for key in nemo})
        self.assertEqual("_Cài đặt", self.catalog("captain")["_Install"])
        self.assertEqual("Vừa màn hình", self.catalog("xfdesktop")["Scaled"])
        self.assertEqual("Đăng _xuất…", self.catalog("xfce4-panel")["Log _Out..."])
        self.assertEqual("Thu _nhỏ", self.catalog("cinnamon")["Mi_nimize"])

    def test_the_words_of_every_series_stay(self) -> None:
        # The package has one file per domain: without the joining, the words of po/ would be gone on resolute.
        joined = 0
        for path in sorted(WORDS.glob("*/*.po")):
            common = ROOT / "po" / path.parent.name / path.name
            if common.is_file():
                joined += 1
                own, both = messages(path), self.catalog(path.parent.name)
                for key, word in messages(common).items():
                    self.assertEqual(own.get(key, word), both.get(key), key)
        self.assertEqual(2, joined)

    def test_only_words_that_differ_from_the_english(self) -> None:
        paths = sorted(WORDS.glob("*/*.po"))
        self.assertEqual({f"usr/share/locale/vi_VN/LC_MESSAGES/{path.parent.name}.mo" for path in paths},
                         set(self.built))
        for path in paths:
            for key, word in messages(path).items():
                english = (key[0] if isinstance(key, tuple) else key).rpartition("\x04")[2]
                with self.subTest(path.parent.name, text=english):
                    self.assertNotIn(word, ("", english))
                    self.assertEqual("_" in english, "_" in word, "the underlined letter")
                    self.assertEqual(english.count("%"), word.count("%"))
                    self.assertEqual(word.strip() == word, english.strip() == english)


if __name__ == "__main__":
    unittest.main()
