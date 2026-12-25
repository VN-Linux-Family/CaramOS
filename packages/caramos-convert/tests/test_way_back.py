"""way_back.py and data/cach-quay-lai.txt: how a person goes back to Linux Mint (design 4.6; TC-CONV-16)."""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

from caramos_convert import way_back
from caramos_convert.timeshift import COMMENT

PACKAGES = Path(__file__).resolve().parents[2]
# Our commands that the text names before their task has put them into a package.
STILL_TO_COME: dict[str, str] = {}
# Every other command the text may name: on every Mint 22.x.
OTHERS = {"sudo", "apt", "mv", "cp", "ls", "cd", "mkdir", "less", "dconf", "timeshift", "setfont", "systemctl"}
# Where the packages of this repository keep the programs a person runs.
OUR_PROGRAMS = ("caramos-desktop/payload/*/usr/bin/*", "caramos-desktop/payload/*/usr/sbin/*", "caramos-ota/usr/bin/*",
                "caramos-ota/usr/sbin/*")
OWN = [
    ("/var/lib/caramos/before-caramos/apt/fcitx5-lotus.list", "/etc/apt/sources.list.d/fcitx5-lotus.list"),
    ("/var/lib/caramos/before-caramos/apt/lotus của tôi.sources", "/etc/apt/sources.list.d/lotus của tôi.sources"),
    ("/var/lib/caramos/before-caramos/apt/it's.gpg", "/etc/apt/keyrings/it's.gpg"),
]
# The first command of the last part: every later one needs what it does.
GUARD = "cd ~/.local/share/caramos/before-caramos && mkdir -p ~/caramos-settings && ls"
# dconf on a database that is a text file: enough to see what the text's order of commands leaves.
DCONF = """#!/bin/sh
db=$HOME/.config/dconf/user
case "$*" in
  "reset -f /") : > "$db" ;;
  "load /") cat >> "$db" ;;
  *) echo "unexpected: $*" >&2; exit 2 ;;
esac
"""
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

    def test_apps_that_were_left_out(self) -> None:
        """A sentence near the beginning, with the command for them. The rest of the text is the one without them."""
        command = "sudo apt install hw-probe fastfetch"
        without, text = halves(way_back.text(OWN)), way_back.text(OWN, ["hw-probe", "fastfetch"])
        self.assertNotIn("@", text)
        for half, plain, sentence in zip(halves(text), without, (
                "Lúc chuyển sang CaramOS, máy chưa cài được hw-probe và fastfetch. Lúc nào cần thì bạn mở Terminal rồi gõ:",
                "During the switch to CaramOS, hw-probe and fastfetch could not be installed. To add what is missing, open a "
                "terminal and run:")):
            block = f"{sentence}\n\n    {command}\n\n"
            self.assertEqual(half.count(block), 1)
            self.assertEqual(half.replace(block, ""), plain)
            self.assertEqual(command_lines(half)[0], command)
            self.assertLess(half.index(block), half.index("\n1. "))
        self.assertNotIn("sudo apt install", "".join(without))

    def test_ways_in_order(self) -> None:
        for half in halves(way_back.text(OWN)):
            lines = command_lines(half)
            look = lines.index("caramos-restore-mint-look")
            self.assertLess(look, lines.index("sudo timeshift --restore"))
            self.assertLess(lines.index("sudo timeshift --restore"), lines.index("sudo apt purge 'caramos-*'"))
            # The commands for somebody whose home still has CaramOS's settings come last, after a restart.
            self.assertLess(lines.index("sudo apt update"), lines.index("systemctl reboot"))
            self.assertLess(lines.index("systemctl reboot"), lines.index(GUARD))
            self.assertLess(lines.index(GUARD), lines.index("dconf load / < dconf.ini"))
            self.assertEqual(lines[-1], "systemctl reboot")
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


class LastPartTest(unittest.TestCase):
    """The last part of the text, run in a home as a person types it: line by line, also after an error."""

    COPY = ".local/share/caramos/before-caramos"
    # What an account has after the conversion, and what it set since.
    NOW = {
        ".config/dconf/user": "theme=caramos\nenabled-applets=caramos\n",
        ".config/cinnamon/spices/menu/1.json": "caramos",
        ".config/cinnamon/spices/new/1.json": "caramos",
        ".config/xfce4/panel/launcher-9/a.desktop": "caramos",
        ".config/xfce4/xfconf/xfce-perchannel-xml/xfwm4.xml": "caramos",
        ".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml": "caramos",
        ".config/environment.d/90-fcitx5-lotus.conf": "caramos",
        ".config/caramos/input-method": "caramos\n",
        ".config/fcitx5/profile": "the person's words for Lotus",
        ".config/autostart/mine.desktop": "mine",
        ".xinputrc": "caramos",
        "Documents/letter.odt": "a letter",
    }
    OLD = {
        "info.json": "{}",
        "dconf.ini": "theme=mint\n",
        "spices/menu/1.json": "mint",
        "panel/launcher-1/b.desktop": "mint",
        "xfconf/xsettings.xml": "mint",
        "input-method/xinputrc": "run_im ibus\n",
        "input-method/fcitx5/profile": "unikey",
        "input-method/autostart/ibus.desktop": "ibus-daemon",
    }

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-way-back-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "bin").mkdir()
        (self.folder / "bin/dconf").write_text(DCONF, encoding="utf-8")
        (self.folder / "bin/dconf").chmod(0o755)

    def home(self, name: str, files: dict[str, str]) -> Path:
        for path, content in files.items():
            file = self.folder / name / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")
        return self.folder / name

    def copy(self, *left_out: str) -> dict[str, str]:
        return {f"{self.COPY}/{name}": content for name, content in self.OLD.items() if not name.startswith(left_out)}

    def type(self, home: Path) -> str:
        lines = command_lines(halves(way_back.text([]))[0])
        lines = lines[lines.index(GUARD):]
        self.assertEqual(lines.pop(), "systemctl reboot")
        result = subprocess.run(["bash", "--noprofile", "--norc"], input="\n".join(lines) + "\n", text=True, cwd=home,
                                env={"HOME": str(home), "PATH": f"{self.folder / 'bin'}:{os.environ['PATH']}",
                                     "LC_ALL": "C.UTF-8"}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        # The one error that the text tells the person to pass over.
        for line in result.stdout.splitlines():
            if line.startswith(("cp:", "mv:", "bash:", "ls:", "mkdir:")):
                self.assertIn("No such file or directory", line)
        return result.stdout

    @staticmethod
    def files(home: Path) -> dict[str, str]:
        return {str(path.relative_to(home)): path.read_text(encoding="utf-8")
                for path in sorted(home.rglob("*")) if path.is_file()}

    def assert_nothing_lost(self, before: dict[str, str], home: Path) -> None:
        left = list(self.files(home).values())
        for path, content in before.items():
            self.assertIn(content, left, path)

    def test_old_settings_are_back(self) -> None:
        home = self.home("all", {**self.NOW, **self.copy()})
        before = self.files(home)
        self.type(home)
        after = self.files(home)
        expected = {
            # Only what the copy holds: no key, no channel and no applet of CaramOS stays beside it.
            ".config/dconf/user": "theme=mint\n",
            ".config/cinnamon/spices/menu/1.json": "mint",
            ".config/xfce4/panel/launcher-1/b.desktop": "mint",
            ".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml": "mint",
            ".xinputrc": "run_im ibus\n",
            ".config/fcitx5/profile": "unikey",
            ".config/autostart/ibus.desktop": "ibus-daemon",
            ".config/autostart/mine.desktop": "mine",
            "Documents/letter.odt": "a letter",
        }
        self.assertEqual({path: content for path, content in after.items()
                          if not path.startswith((self.COPY, "caramos-settings/"))}, expected)
        self.assertEqual({path: after[path] for path in after if path.startswith(self.COPY)}, self.copy())
        self.assert_nothing_lost(before, home)
        self.assertEqual(after["caramos-settings/user"], self.NOW[".config/dconf/user"])
        self.assertEqual(after["caramos-settings/fcitx5/profile"], self.NOW[".config/fcitx5/profile"])

    def test_twice(self) -> None:
        """Somebody who starts again from the top gets the same, and the first folder with the settings stays."""
        home = self.home("twice", {**self.NOW, **self.copy()})
        before = self.files(home)
        self.type(home)
        once = self.files(home)
        self.type(home)
        twice = self.files(home)
        self.assertEqual({path: content for path, content in twice.items() if not path.startswith("caramos-settings/")},
                         {path: content for path, content in once.items() if not path.startswith("caramos-settings/")})
        self.assert_nothing_lost(before, home)

    def test_without_a_copy_nothing_changes(self) -> None:
        """An account that was never converted, with an input method of its own: also when the person goes on typing."""
        home = self.home("none", self.NOW)
        output = self.type(home)
        self.assertIn("No such file or directory", output.splitlines()[0])
        self.assertEqual(self.files(home), self.NOW)

    def test_parts_that_the_copy_lacks(self) -> None:
        """What the person did not have on Mint goes, and is kept beside."""
        home = self.home("some", {**self.NOW, **self.copy("input-method", "spices", "panel", "xfconf")})
        before = self.files(home)
        self.type(home)
        after = self.files(home)
        self.assertEqual({path for path in after if not path.startswith((self.COPY, "caramos-settings/"))},
                         {".config/dconf/user", ".config/autostart/mine.desktop", "Documents/letter.odt"})
        self.assert_nothing_lost(before, home)

    def test_nothing_is_removed(self) -> None:
        for line in command_lines(way_back.text(OWN)):
            self.assertNotIn("rm", programs(line))
            if "dconf reset" in line:
                self.assertTrue(line.startswith("cp ") and line.endswith("&& ls dconf.ini && dconf reset -f /"), line)
            if line.startswith("mv "):
                self.assertTrue(line.startswith("mv --backup=numbered -t ~/caramos-settings "), line)


class DeadDesktopTest(unittest.TestCase):
    def test_both_ways_name_it(self) -> None:
        """Without a desktop way 1 cannot be done: ways 2 and 3 say so, and send the person to the last part."""
        for half, words in zip(halves(way_back.text([])), (("màn hình chính không lên", "phần cuối của tệp này"),
                                                           ("desktop will not start", "last part of this file"))):
            second = half[half.index("\n2. "):half.index("\n3. ")]
            third = half[half.index("\n3. "):half.index(GUARD)]
            for way in (second, third):
                for word in (*words, "Ctrl+Alt+F3"):
                    self.assertIn(word, way)

    def test_restore_on_the_text_screen(self) -> None:
        for half in halves(way_back.text([])):
            way = half[half.index("\n2. "):half.index("\n3. ")]
            # ENTER is refused at this question, and only there.
            self.assertIn('"Continue with restore? (y/n)"', way)
            # The person's own copy of this text is made before the restore takes the file away.
            self.assertLess(way.index("cp /var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt ~/"),
                            way.index("sudo timeshift --restore"))
            # That homes can go back in time too stands before the step that does it.
            self.assertLess(way.index("USB"), way.index("- "))


if __name__ == "__main__":
    unittest.main()
