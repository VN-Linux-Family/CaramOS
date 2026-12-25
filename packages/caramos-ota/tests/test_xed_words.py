"""Xed's status bar says "Văn bản thường" for a file without a language, not Mint's "Nhập thô" (first trial of 2.0)."""

from __future__ import annotations

import gettext
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class XedWordsTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("msgfmt"), "msgfmt not installed")
    def test_plain_text(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            compiled = Path(folder) / "xed.mo"
            subprocess.run(["msgfmt", "--check", "-o", str(compiled), str(ROOT / "po/xed/vi_VN.po")], check=True)
            with compiled.open("rb") as file:
                words = gettext.GNUTranslations(file)
        self.assertEqual("Văn bản thường", words.gettext("Plain Text"))


if __name__ == "__main__":
    unittest.main()
