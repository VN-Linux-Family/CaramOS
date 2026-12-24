"""The window in an English session: the pages Software licences and Security report say no Vietnamese sentence, and the
app has its English name. The exported reports and the handover record are Vietnamese documents and stay so."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from caramos_business import licences, reports, security

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "usr/lib/python3/dist-packages/caramos_business"
VIETNAMESE = re.compile("[à-ỹÀ-Ỹđ]")
SENTENCES = """
from caramos_business import licences, reports, security
print("|".join([licences.not_a_proof(), security.not_a_certificate(), reports.origin_words("third-party:dl.google.com"),
                reports.origin_words("local-deb"), reports.origin_words("caramos-ppa"),
                reports.origin_words("flatpak:flathub")]))
"""


class EnglishWordsTests(unittest.TestCase):
    def say(self, locale_dir: str) -> list[str]:
        env = dict(os.environ, PYTHONPATH=str(CODE.parent), PYTHONDONTWRITEBYTECODE="1", LANGUAGE="vi", LC_ALL="C.UTF-8",
                   LANG="vi_VN.UTF-8", CARAMOS_BUSINESS_LOCALEDIR=locale_dir)
        done = subprocess.run([sys.executable, "-c", SENTENCES], env=env, capture_output=True, encoding="utf-8", check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip().split("|")

    def test_an_english_window(self) -> None:
        said = self.say("/nonexistent")
        self.assertEqual([text for text in said if VIETNAMESE.search(text)], [])
        self.assertEqual(said[2:], ["a third party (dl.google.com)", "a .deb file installed by hand", "CaramOS",
                                    "Flatpak (flathub)"])

    def test_a_vietnamese_window_says_what_the_documents_say(self) -> None:
        if shutil.which("msgfmt") is None:
            self.skipTest("msgfmt (gettext) is not installed")
        with tempfile.TemporaryDirectory() as folder:
            catalogue = Path(folder, "vi/LC_MESSAGES/caramos-business.mo")
            catalogue.parent.mkdir(parents=True)
            subprocess.run(["msgfmt", "-o", str(catalogue), str(ROOT / "po/vi.po")], check=True)
            said = self.say(folder)
        self.assertEqual(said, [licences.DISCLAIMER, security.DISCLAIMER, "bên thứ ba (dl.google.com)", "tệp .deb cài tay",
                                "CaramOS", "Flatpak (flathub)"])

    def test_the_window_shows_no_line_of_the_documents(self) -> None:
        for page in sorted((CODE / "ui").glob("*.py")):
            source = page.read_text(encoding="utf-8")
            for name in ("DISCLAIMER", "origin_text"):
                self.assertNotIn(name, source, page.name)

    def test_the_app_has_its_english_name_in_english(self) -> None:
        catalogue = (ROOT / "po/caramos-business.pot").read_text(encoding="utf-8")
        self.assertEqual([line for line in catalogue.splitlines() if line.startswith(("msgid", '"')) and
                          "Doanh nghiệp" in line], [])
        for file in sorted(CODE.rglob("*.py")):
            source = file.read_text(encoding="utf-8")
            self.assertEqual(re.findall(r'_\(\s*"[^"]*Doanh nghiệp[^"]*"', source), [], file.name)


if __name__ == "__main__":
    unittest.main()
