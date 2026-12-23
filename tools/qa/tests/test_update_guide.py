"""What people read when the computer cannot tell them (phase 4b, Task 17): the server notice, the two guides it leads
to, and the answers for the support team.

These files sit in docs/, which caramos-ota's source package does not have, so the test is here and not with
caramos-ota's own.
"""

from __future__ import annotations

import configparser
import datetime as dt
import json
import re
import subprocess
import textwrap
import unittest
from pathlib import Path

from caramos_ota import auto_update, notices

ROOT = Path(__file__).parents[3]
ANSWERS = ROOT / "docs/caramos-1.7-packages/notices-4b.md"
GUIDES = {"vi": ROOT / "docs/huong-dan-cap-nhat-1.7.md", "en": ROOT / "docs/guide-update-1.7.md"}
OTA = ROOT / "packages/caramos-ota"
PPA_SOURCE = OTA / "etc/apt/sources.list.d/caramos-ppa.sources"
NOW = dt.datetime(2027, 1, 15, 12, 0, tzinfo=dt.timezone.utc)

# The codes a handover can wait with (design 4.5).
CODES = {"rollout", "rollout-unreachable", "not-published", "not-downloaded", "ppa-disabled", "held", "overlayroot",
         "disk", "apt-busy", "ota-busy"}

# What the guides tell people to open, to look for and to click, as the programs call it: a word that changes there has
# to change in the guides too. The texts are msgids, with their Vietnamese in vi.po.
MENU_ENTRIES = ("caramos-update-center", "caramos-help")
TEXTS = ("Update", "Try again", "Ask for help", "CaramOS is up to date", "Could not check for updates")


def code_blocks(text: str, language: str) -> list[str]:
    """The blocks of one language ("" for none), those inside a numbered step too, without the step's indent."""
    blocks = re.findall(r"^( *)```(\w*)\n(.*?)^\1```$", text, re.MULTILINE | re.DOTALL)
    return [textwrap.dedent(body) for _, name, body in blocks if name == language]


def translations(po: Path) -> dict[str, str]:
    """msgid -> msgstr of the entries with one form."""
    found = {}
    for entry in po.read_text(encoding="utf-8").split("\n\n"):
        parts = {"msgid": "", "msgstr": ""}
        key = None
        for line in entry.splitlines():
            word, _, rest = line.partition(" ")
            if word in parts:
                key, line = word, rest
            elif not line.startswith('"'):
                key = None
            if key:
                parts[key] += json.loads(line)
        found[parts["msgid"]] = parts["msgstr"]
    return found


class NoticeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.page = ANSWERS.read_text(encoding="utf-8")
        blocks = code_blocks(self.page, "json")
        self.assertEqual(1, len(blocks), "one notice, as /api/thong-bao serves it")
        self.notice = notices.parse_notice(json.loads(blocks[0]))
        self.assertIsNotNone(self.notice, "computers skip a notice they cannot read")

    def test_it_says_what_was_agreed(self) -> None:
        self.assertEqual("info", self.notice.level)
        self.assertEqual("all", self.notice.condition)
        self.assertEqual("all", self.notice.editions)
        self.assertEqual("", self.notice.min_version)
        self.assertEqual("1.6.99", self.notice.max_version)
        self.assertEqual(("Máy của bạn chưa nhận được CaramOS mới",
                          "Có thể nguồn cập nhật của CaramOS đang tắt. Bạn làm theo hướng dẫn, chừng hai phút là "
                          "xong."),
                         self.notice.text(english=False))
        self.assertEqual(("This computer is not getting new CaramOS versions",
                          "Its CaramOS update source may be turned off. The guide takes about two minutes."),
                         self.notice.text(english=True))
        self.assertIsNotNone(self.notice.link)
        self.assertEqual("Xem hướng dẫn", self.notice.link_label(english=False))
        self.assertEqual("Open the guide", self.notice.link_label(english=True))

    def test_the_table_to_type_from_says_the_same(self) -> None:
        for value in (*self.notice.text(english=False), *self.notice.text(english=True),
                      self.notice.link_label(english=False), self.notice.link_label(english=True),
                      f"`{self.notice.max_version}`"):
            with self.subTest(value=value):
                self.assertIn(f" | {value} |", self.page)
        self.assertIn(f" | `{self.notice.link.url}`", self.page)

    def test_only_computers_before_1_7_0_get_it(self) -> None:
        def shown(version: str, edition: str) -> bool:
            return notices.applies(self.notice, notices.Computer(version, edition, False, False), NOW)

        for edition in ("cinnamon", "xfce"):
            for version in ("1.5.2", "1.5.4.12", "1.6.0", "1.6.0.3"):
                with self.subTest(version=version, edition=edition):
                    self.assertTrue(shown(version, edition))
            for version in ("1.7.0", "1.7.0.2", "2.0"):
                with self.subTest(version=version, edition=edition):
                    self.assertFalse(shown(version, edition))


class AnswerTests(unittest.TestCase):
    def test_every_code_has_an_answer_in_both_languages(self) -> None:
        self.assertLessEqual(CODES, set(auto_update.REASONS))
        parts = re.split(r"^### `([a-z-]+)`.*\n", ANSWERS.read_text(encoding="utf-8"), flags=re.MULTILINE)[1:]
        answers = dict(zip(parts[::2], parts[1::2]))
        self.assertEqual(CODES, set(answers))
        self.assertEqual(len(CODES) * 2, len(parts), "a code has one answer")
        for code, answer in answers.items():
            with self.subTest(code=code):
                self.assertRegex(answer, r"(?m)^> \S")
                self.assertRegex(answer, r"(?m)^> \*\*English\.\*\* \S")


class GuideTests(unittest.TestCase):
    def setUp(self) -> None:
        self.guides = {language: path.read_text(encoding="utf-8") for language, path in GUIDES.items()}

    def test_the_command_for_a_missing_source_writes_the_one_caramos_ships(self) -> None:
        # Another file for the same PPA names another key, and then apt refuses every update: "Conflicting values set
        # for option Signed-By".
        for language, text in self.guides.items():
            with self.subTest(language=language):
                commands = [block for block in code_blocks(text, "") if PPA_SOURCE.name in block]
                self.assertEqual(1, len(commands))
                text_part, _, writer = commands[0].strip().partition(" | ")
                self.assertEqual(f"sudo tee /{PPA_SOURCE.relative_to(OTA)}", writer)
                written = subprocess.run(["bash", "-c", text_part], check=True, capture_output=True).stdout
                self.assertEqual(PPA_SOURCE.read_bytes(), written)

    def test_both_guides_give_the_same_commands(self) -> None:
        commands = {language: code_blocks(text, "") for language, text in self.guides.items()}
        self.assertTrue(commands["vi"])
        self.assertEqual(commands["vi"], commands["en"])

    def test_the_words_are_those_on_the_screen(self) -> None:
        vietnamese = translations(OTA / "po/caramos-ota/vi.po")
        words = [(text, vietnamese.get(text)) for text in TEXTS]
        for entry in MENU_ENTRIES:
            names = configparser.ConfigParser(interpolation=None)
            names.optionxform = str
            names.read(OTA / f"usr/share/applications/{entry}.desktop", encoding="utf-8")
            words.append((names["Desktop Entry"]["Name"], names["Desktop Entry"]["Name[vi]"]))
        for english, own in words:
            with self.subTest(word=english):
                self.assertTrue(own, "no Vietnamese text")
                self.assertIn(f"**{english}**", self.guides["en"])
                self.assertIn(f"**{own}**", self.guides["vi"])

    def test_the_pictures_are_there(self) -> None:
        for language, text in self.guides.items():
            pictures = re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", text)
            self.assertTrue(pictures, language)
            for words, target in pictures:
                with self.subTest(picture=target):
                    self.assertTrue(words, "the words for people who cannot see it")
                    self.assertTrue((GUIDES[language].parent / target).is_file())


if __name__ == "__main__":
    unittest.main()
