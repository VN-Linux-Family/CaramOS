"""Xfce's window "Log out" is Vietnamese whole: Xfce 4.18 leaves "Switch User" and "Hybrid Sleep" in English."""

from __future__ import annotations

import gettext
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The other buttons of the window, as Xfce's own catalog has them (xfce4-session 4.18.3).
XFCES_OWN = ("Đăng _xuất", "Khởi động _lại", "_Tắt máy", "Tạm _dừng")


class XfceSessionWordsTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("msgfmt"), "msgfmt not installed")
    def test_the_buttons_that_xfce_leaves_in_english(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            compiled = Path(folder) / "xfce4-session.mo"
            subprocess.run(["msgfmt", "--check", "-o", str(compiled), str(ROOT / "po/xfce4-session/vi_VN.po")], check=True)
            with compiled.open("rb") as file:
                words = gettext.GNUTranslations(file)
        ours = [words.gettext(text) for text in ("Switch _User", "H_ybrid Sleep")]
        self.assertEqual(["Chuyển _người dùng", "Ngủ _kết hợp"], ours)
        keys = [text[text.index("_") + 1].lower() for text in (*XFCES_OWN, *ours)]
        self.assertEqual(len(keys), len(set(keys)), "a letter chooses one button")
        # The same words as in the Control Center.
        self.assertIn('msgstr "Chuyển người dùng…"', (ROOT / "po/caramos-control-center/vi.po").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
