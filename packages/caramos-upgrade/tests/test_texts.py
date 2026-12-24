"""texts.py: every code in both languages, whole, with nothing left unfilled."""

from __future__ import annotations

import re
import unittest
from pathlib import Path
from string import Formatter

from caramos_upgrade import computer, finding, texts

SOURCE = Path(texts.__file__).parent
DETAILS = {"disk": "/ 2000000000 1000000000", "boot": "400000000 100000000", "foreign-pkg": "https://a.example.org x y",
           "file-system": "/var zfs", "battery": "20", "nvidia470": "470", "encrypted-home": "lan minh",
           "efi": "20971520 1000000",
           "home": "lan:foreign-owner:/home/lan/ minh:locked:/home/minh/.config/dconf/user"}
VIETNAMESE = re.compile("[ăâđêôơưàáảãạèéẻẽẹìíỉĩịòóỏõọùúủũụỳýỷỹỵ]")


class TextTests(unittest.TestCase):
    def test_both_languages_have_the_same(self) -> None:
        for table in (texts.WORDS, texts.REFUSALS, texts.PROBLEMS, texts.VARIANTS):
            self.assertEqual(set(table["vi"]), set(table["en"]))
            for key, vi in table["vi"].items():
                with self.subTest(key=key):
                    en = table["en"][key]
                    self.assertRegex(vi.lower(), VIETNAMESE)
                    self.assertNotRegex(en.lower(), VIETNAMESE)
                    # The Vietnamese one may leave a value out, and never has one that is not given.
                    fields = [{name for _, name, _, _ in Formatter().parse(text) if name} for text in (vi, en)]
                    self.assertEqual(*fields)

    def test_every_code_has_its_sentence(self) -> None:
        code = "".join((SOURCE / name).read_text(encoding="utf-8") for name in ("checks.py", "packages.py"))
        used = set(re.findall(r'found\.add\(\s*"([a-z0-9-]+)"', code)) | {"disk", "boot"}
        self.assertEqual(used, set(texts.PROBLEMS["vi"]))
        self.assertLessEqual(set(finding.NOTES), used)
        code = (SOURCE / "support.py").read_text(encoding="utf-8")
        for name in texts.REFUSALS["vi"]:
            self.assertIn(f'"{name}"', code)

    def test_every_problem_can_be_said(self) -> None:
        for lang in ("vi", "en"):
            for code in texts.PROBLEMS[lang]:
                for detail in {DETAILS.get(code, "one two"), *({"", "clock"} if code in ("offline", "cgroup1") else ()),
                               *({"missing", "read-only"} if code == "efi" else ())}:
                    with self.subTest(lang=lang, code=code, detail=detail):
                        sentence, command, words = texts.problem(lang, code, detail)
                        self.assertNotRegex(sentence + command, r"[{}]|  | [.,]")
                        self.assertRegex(sentence, r"[.!?]$")
                        self.assertEqual(words, detail if code in ("solver", "lists") else "")

    def test_drivers(self) -> None:
        self.assertIn(": v4l2loopback (0.12.7), card.", texts.problem("en", "dkms", "v4l2loopback/0.12.7 card")[0])

    def test_commands_and_words(self) -> None:
        self.assertEqual(texts.problem("en", "held", "a b")[1], "sudo apt-mark unhold a b")
        self.assertEqual(texts.problem("en", "dpkg-broken", "dpkg-query: error: x")[1:], ("", "dpkg-query: error: x"))

    def test_home(self) -> None:
        """Each account has its line, and what is asked for is this program and not caramos-convert."""
        sentence, command, _ = texts.problem("vi", "home", DETAILS["home"])
        lead, lan, minh = sentence.split("\n")
        self.assertEqual((lead[-1], lan.split(":")[0]), (":", "lan"))
        self.assertIn("minh", minh)
        self.assertIn("caramos-upgrade --check", lan)
        self.assertEqual(command, "sudo chattr -i -a /home/minh/.config/dconf/user")
        for code in computer.HOMES:
            for lang in ("vi", "en"):
                self.assertNotRegex(texts.problem(lang, "home", f"lan:{code}:/home/lan/x")[0], "Mint|convert|chuyển sang")

    def test_plan(self) -> None:
        lines = texts.plan("vi", 6, 11, ("libfoo1", "old-tool", "x:i386"), 2_000_000_000, -5, False)
        self.assertEqual(lines[0], "11 gói lên bản mới, 6 gói cài thêm, 3 gói gỡ đi.")
        self.assertIn("không chiếm thêm chỗ", lines[1])
        self.assertEqual(lines[2], "Các gói sẽ gỡ: old-tool, x:i386.")
        self.assertNotIn("Timeshift", lines[3])
        self.assertIn("Timeshift", texts.plan("vi", 1, 1, (), 1, 1, True)[-1])


if __name__ == "__main__":
    unittest.main()
