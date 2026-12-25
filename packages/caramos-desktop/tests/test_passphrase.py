"""The words of the question for the passphrase of an encrypted disk (25 December 2026); its pictures: test_boot.py.

It was "Please unlock disk vda3_crypt", in English on every computer. The hook changes the copies in the initramfs only."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
PAYLOAD = PACKAGE_DIR / "payload/caramos-branding"
HOOK = PAYLOAD / "usr/share/initramfs-tools/hooks/caramos-passphrase"
# The lines of cryptsetup 2.8 (Ubuntu 26.04) that the hook looks for, as they stand there; 2.7 of 24.04 has the same.
FUNCTIONS = """run_keyscript() {
    if [ "$keyscriptarg" = "none" ]; then
        keyscript="/lib/cryptsetup/askpass"
        keyscriptarg="Please unlock disk $CRYPTTAB_NAME: "
    fi
    echo "$keyscriptarg"
}
"""
SCRIPT = """        if [ $rv -ne 0 ]; then
            cryptsetup_message "ERROR: $CRYPTTAB_NAME: cryptsetup failed, bad password or options?"
        fi
"""
# What Plymouth's hook writes: Ubuntu in front of DejaVu Sans.
LATIN = "<prefer><family>Noto Sans</family><family>Ubuntu</family><family>DejaVu Sans</family></prefer>\n"


class Passphrase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-passphrase-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.functions = self.root / "usr/lib/cryptsetup/functions"
        self.script = self.root / "scripts/local-top/cryptroot"
        self.latin = self.root / "etc/fonts/conf.d/60-latin.conf"
        self.font = self.root / "installed/BeVietnamPro-Regular.ttf"
        for path, text in ((self.functions, FUNCTIONS), (self.script, SCRIPT), (self.root / "cryptroot/crypttab", "vda3_crypt UUID=1 none luks\n"),
                           (self.latin, LATIN), (self.font, "font")):
            path.parent.mkdir(parents=True)
            path.write_text(text, encoding="utf-8")

    def build(self, lang: str) -> None:
        (self.root / "locale").write_text(f'LANG="{lang}"\n', encoding="utf-8")
        result = subprocess.run(["sh", str(HOOK)], capture_output=True, text=True, check=False,
                                env={**os.environ, "DESTDIR": str(self.root), "CARAMOS_LOCALE": str(self.root / "locale"),
                                     "CARAMOS_FONT": str(self.font)})
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def said(self, splash: bool) -> list[str]:
        """What the changed scripts say at the start: the question, then the answer to a wrong passphrase."""
        tools = (f'plymouth() {{ [ "$1" != --ping ] || return {0 if splash else 1}; {"echo splash: $2" if splash else "return 1"}; }}\n'
                 'cryptsetup_message() { echo "console: $1"; }\nCRYPTTAB_NAME=vda3_crypt keyscriptarg=none rv=1\n')
        text = self.functions.read_text(encoding="utf-8") + tools + "run_keyscript\n" + self.script.read_text(encoding="utf-8")
        result = subprocess.run(["sh", "-c", text], capture_output=True, text=True, check=True)
        self.assertEqual(result.stderr, "")
        return result.stdout.splitlines()

    def test_the_question_is_in_the_language_of_the_computer(self) -> None:
        for lang, question, wrong in (("vi_VN.UTF-8", "Nhập mật khẩu để mở khóa ổ đĩa", "Mật khẩu chưa đúng. Bạn nhập lại nhé."),
                                      ("en_US.UTF-8", "Enter the passphrase to unlock this computer's disk",
                                       "That passphrase is not right. Please try again.")):
            with self.subTest(lang=lang):
                self.functions.write_text(FUNCTIONS, encoding="utf-8")
                self.script.write_text(SCRIPT, encoding="utf-8")
                self.build(lang)
                self.assertEqual(self.said(splash=True), [question, f"splash: --text={wrong}"])
                # The console has no letters for Vietnamese: there the words stay cryptsetup's.
                self.assertEqual(self.said(splash=False), ["Please unlock disk vda3_crypt: ",
                                                           "console: ERROR: vda3_crypt: cryptsetup failed, bad password or options?"])

    def test_the_letters_come_along(self) -> None:
        """Ubuntu's font, the only one that Plymouth takes along, has no "ẩ", "ể" and "ở": people saw empty boxes."""
        copied = self.root / "usr/share/fonts/truetype/be-vietnam-pro/BeVietnamPro-Regular.ttf"
        self.build("en_US.UTF-8")
        self.assertFalse(copied.exists())
        self.assertEqual(self.latin.read_text(encoding="utf-8"), LATIN)
        self.build("vi_VN.UTF-8")
        self.assertTrue(copied.is_file())
        self.assertIn("<family>Be Vietnam Pro</family><family>Ubuntu</family>", self.latin.read_text(encoding="utf-8"))

    def test_without_the_font_the_question_is_english(self) -> None:
        self.font.unlink()
        self.build("vi_VN.UTF-8")
        self.assertEqual(self.said(splash=True)[0], "Enter the passphrase to unlock this computer's disk")

    def test_two_disks_are_told_apart(self) -> None:
        (self.root / "cryptroot/crypttab").write_text("vda3_crypt UUID=1 none luks\nhome_crypt UUID=2 none luks\n", encoding="utf-8")
        self.build("vi_VN.UTF-8")
        self.assertEqual(self.said(splash=True)[0], "Nhập mật khẩu để mở khóa ổ đĩa vda3_crypt")

    def test_another_cryptsetup_or_none_changes_nothing(self) -> None:
        self.functions.write_text("run_keyscript() { :; }\n", encoding="utf-8")
        self.script.write_text("true\n", encoding="utf-8")
        self.build("vi_VN.UTF-8")
        self.assertEqual(self.functions.read_text(encoding="utf-8") + self.script.read_text(encoding="utf-8"), "run_keyscript() { :; }\ntrue\n")
        shutil.rmtree(self.root / "usr")
        self.build("vi_VN.UTF-8")

    def test_it_runs_after_the_files_are_there(self) -> None:
        self.assertTrue(os.access(HOOK, os.X_OK))
        self.assertEqual(subprocess.run([str(HOOK), "prereqs"], capture_output=True, text=True, check=True).stdout, "cryptroot plymouth\n")


if __name__ == "__main__":
    unittest.main()
