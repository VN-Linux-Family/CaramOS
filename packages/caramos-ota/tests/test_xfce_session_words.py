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
XFCES_OWN = ("Đăng _xuất", "Khởi động _lại", "_Tắt máy")


class XfceSessionWordsTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("msgfmt"), "msgfmt not installed")
    def test_the_buttons_that_xfce_leaves_in_english(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            compiled = Path(folder) / "xfce4-session.mo"
            subprocess.run(["msgfmt", "--check", "-o", str(compiled), str(ROOT / "po/xfce4-session/vi_VN.po")], check=True)
            with compiled.open("rb") as file:
                words = gettext.GNUTranslations(file)
        ours = [words.gettext(text) for text in ("Switch _User", "H_ybrid Sleep", "_Suspend", "_Hibernate")]
        self.assertEqual(["Chuyển _người dùng", "Ngủ _kết hợp", "N_gủ", "Ngủ _đông"], ours)
        keys = [text[text.index("_") + 1].lower() for text in (*XFCES_OWN, *ours)]
        self.assertEqual(len(keys), len(set(keys)), "a letter chooses one button")
        # xfce4-session 4.20 (Ubuntu 26.04) asks for "Sus_pend"; Xfce's own catalog says "Tạm dừng" there, and in the
        # window that tells it failed and the settings page of what starts by itself.
        self.assertEqual("N_gủ", words.gettext("Sus_pend"))
        for text in ("Failed to suspend session", "Failed to hybrid sleep session", "on suspend", "on hybrid sleep"):
            self.assertIn("ngủ", words.gettext(text))
        # The same words as in the Control Center.
        self.assertIn('msgstr "Chuyển người dùng…"', (ROOT / "po/caramos-control-center/vi.po").read_text(encoding="utf-8"))
        # Suspend is one word, "Ngủ", in the Control Center and in Xfce's window (Cinnamon's question:
        # test_series_words); "Ngủ đông" is only hibernate (first trial of 2.0: "Ngủ đông" beside "Ngưng").
        text = (ROOT / "po/caramos-control-center/vi.po").read_text(encoding="utf-8")
        self.assertIn('msgid "Suspend"\nmsgstr "Ngủ"\n', text)
        self.assertIn('msgid "Hibernate"\nmsgstr "Ngủ đông"\n', text)


if __name__ == "__main__":
    unittest.main()
