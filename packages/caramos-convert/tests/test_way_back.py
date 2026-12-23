"""way_back.py and data/cach-quay-lai.txt: how a person goes back to Linux Mint (design 4.6; TC-CONV-16)."""

from __future__ import annotations

import re
import shlex
import unittest
from pathlib import Path

from caramos_convert import way_back
from caramos_convert.timeshift import COMMENT

PACKAGES = Path(__file__).resolve().parents[2]
# Our commands that the text names before their task has put them into a package. Task 8 empties it.
STILL_TO_COME = {"caramos-restore-mint-look": "Task 8"}
# Every other command the text may name: on every Mint 22.x.
OTHERS = {"sudo", "apt", "mv", "cp", "rm", "mkdir", "dconf", "timeshift"}
# Where the packages of this repository keep the programs a person runs.
OUR_PROGRAMS = ("caramos-desktop/payload/*/usr/bin/*", "caramos-desktop/payload/*/usr/sbin/*", "caramos-ota/usr/bin/*",
                "caramos-ota/usr/sbin/*")
OWN = [
    ("/var/lib/caramos/before-caramos/apt/fcitx5-lotus.list", "/etc/apt/sources.list.d/fcitx5-lotus.list"),
    ("/var/lib/caramos/before-caramos/apt/lotus của tôi.sources", "/etc/apt/sources.list.d/lotus của tôi.sources"),
    ("/var/lib/caramos/before-caramos/apt/it's.gpg", "/etc/apt/keyrings/it's.gpg"),
]
OPERATORS = {"&&", "||", ";", "|", "&"}
VIETNAMESE_LETTER_RE = re.compile("[ăâđêôơưàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ]", re.IGNORECASE)


def halves(text: str) -> tuple[str, str]:
    """The Vietnamese text, then the English one."""
    vietnamese, separator, english = text.partition(way_back.ENGLISH_HEADING)
    assert separator, "no English part"
    return vietnamese, separator + english


def command_lines(text: str) -> list[str]:
    """The lines a person types: they stand apart, four spaces in."""
    return [line.strip() for line in text.splitlines() if line.startswith("    ")]


def programs(line: str) -> list[str]:
    """The program that each command of a line starts, past `sudo`."""
    lexer = shlex.shlex(line, posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    names, start = [], True
    for word in lexer:
        if word in OPERATORS:
            start = True
        elif start:
            names.append(word)
            start = word == "sudo"
    return names


class WayBackTest(unittest.TestCase):
    def test_text_names_real_commands(self) -> None:
        ours = {path.name for pattern in OUR_PROGRAMS for path in PACKAGES.glob(pattern)}
        self.assertEqual(ours & set(STILL_TO_COME), set(), "a program is there now: take it out of STILL_TO_COME")
        for own in ([], OWN):
            text = way_back.text(own)
            named = {name for line in command_lines(text) for name in programs(line)}
            self.assertIn("caramos-restore-mint-look", named)
            for name in named:
                with self.subTest(own=bool(own), name=name):
                    if name.startswith("caramos-"):
                        self.assertIn(name, ours | set(STILL_TO_COME))
                    else:
                        self.assertIn(name, OTHERS)

    def test_own_files_line_by_line(self) -> None:
        text = way_back.text(OWN)
        for half in halves(text):
            moves = [shlex.split(line) for line in command_lines(half) if line.startswith("sudo mv ")]
            self.assertEqual(moves, [["sudo", "mv", source, target] for source, target in OWN])
            # Put back before the lists are read again, after CaramOS's packages are gone.
            lines = command_lines(half)
            first_move = lines.index(next(line for line in lines if line.startswith("sudo mv ")))
            self.assertLess(lines.index("sudo apt purge 'caramos-*'"), first_move)
            self.assertLess(first_move, lines.index("sudo apt update"))
        without = way_back.text([])
        self.assertNotIn("sudo mv", without)
        self.assertNotIn(" mv ", without.replace("    ", " "))
        # Only the moves go, and nothing of the template is left in the text.
        self.assertEqual([line for line in command_lines(text) if not line.startswith("sudo mv ")],
                         command_lines(without))
        for result in (text, without):
            self.assertNotIn("@", result)
        # The step itself goes too, in both languages: its words are in no line of the text without moves.
        for half, half_without in zip(halves(text), halves(without)):
            words = set(half.splitlines()) - set(half_without.splitlines())
            self.assertTrue({line for line in words if not line.startswith("    sudo mv ")}, words)

    def test_both_languages_have_the_same_commands(self) -> None:
        for own in ([], OWN[:1], OWN):
            vietnamese, english = halves(way_back.text(own))
            self.assertEqual(command_lines(vietnamese), command_lines(english))
            self.assertRegex(vietnamese, VIETNAMESE_LETTER_RE)
            # The Timeshift copy's name is the one Vietnamese the English text has.
            prose = "\n".join(line for line in english.splitlines() if not line.startswith("    "))
            self.assertIn(COMMENT, prose)
            prose = prose.replace(COMMENT, "")
            self.assertNotRegex(prose, VIETNAMESE_LETTER_RE)

    def test_ways_in_order(self) -> None:
        for half in halves(way_back.text(OWN)):
            lines = command_lines(half)
            look = lines.index("caramos-restore-mint-look")
            self.assertLess(look, lines.index("sudo timeshift --restore"))
            self.assertLess(lines.index("sudo timeshift --restore"), lines.index("sudo apt purge 'caramos-*'"))
            # The commands for somebody whose home still has CaramOS's settings come last.
            self.assertEqual(lines.index("dconf load / < ~/.local/share/caramos/before-caramos/dconf.ini"),
                             lines.index("sudo apt update") + 1)
            self.assertIn("rm -f ~/.config/environment.d/90-fcitx5-lotus.conf ~/.config/caramos/input-method", lines)
            self.assertIn(f'"{COMMENT}"', half)

    def test_first_keep_a_copy_elsewhere(self) -> None:
        """A Timeshift copy that is put back takes /var/lib/caramos away, and this file with it."""
        for half in halves(way_back.text([])):
            first = half.strip().split("\n\n")[1]
            self.assertIn("/var/lib/caramos", first)
            self.assertIn("Timeshift", first)

    def test_never_names_an_old_mint_list(self) -> None:
        text = way_back.text(OWN)
        for word in ("apt-mint", "official-package-repositories", "official-source-repositories", "wilma", "xia",
                     "zara", "caramos-ppa"):
            self.assertNotIn(word, text)

    def test_text_is_the_shipped_file(self) -> None:
        shipped = (PACKAGES / "caramos-convert/data/cach-quay-lai.txt").read_text(encoding="utf-8")
        self.assertTrue(way_back.text([]).startswith(shipped.split("\n", 1)[0]))
        self.assertTrue(way_back.text([]).endswith("\n"))


if __name__ == "__main__":
    unittest.main()
