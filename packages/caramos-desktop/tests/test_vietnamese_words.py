"""The programs of Mint 27 and Ubuntu 26.04 of which Mint or Xfce has only a part in Vietnamese: every text that CaramOS
added is still there, the menu finds them, and Mint's own wins where it has one (test_vietnamese.py has the programs that
CaramOS translated as a whole)."""

from __future__ import annotations

import hashlib
import json
import re
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from fakepkg import PACKAGE_DIR
from realfiles import PRISTINE_27, apply_patch
from test_vietnamese import PLACE_RE, PO, PROGRAMS, catalog

MINTSYSADM = PACKAGE_DIR / "tests/data/words/mintsysadm.txt"
# How many texts each catalog has. One less is a text that people see in English again.
TEXTS = {
    "captain": 2, "catfish": 132, "celluloid": 208, "cinnamon": 185, "cinnamon-control-center": 3,
    "cinnamon-settings-daemon": 3, "fcitx5": 176, "fcitx5-configtool": 97, "garcon": 7, "libxfce4ui": 143,
    "light-locker-settings": 24, "mintreport": 2, "mintsysadm": 193, "mugshot": 39, "nemo": 55, "pavucontrol": 85,
    "thingy": 40, "thunar-archive-plugin": 1, "thunar-volman": 38, "udisks2": 67, "xfce4-appfinder": 33, "xfce4-dict": 18,
    "xfce4-notifyd": 121, "xfce4-power-manager": 97, "xfce4-pulseaudio-plugin": 1, "xfce4-screenshooter": 46, "xfce4-session": 41,
    "xfce4-settings": 534, "xfce4-terminal": 292, "xfdesktop": 263,
}
# The same word in both languages.
SAME = re.compile(r"""[\W\d]*                                                  # a number, a sign
    | [^ ]*%[^ ]*(\ (kbps|kHz|mm|Hz|ms|px))? | \(%i,\ %i\) | ISO\ %d | %\.\*s\ %u%s  # a measure
    | (Celluloid|Edge|LTS|Secure\ Boot|WPA3|XCB|Webcam|Video|Menu|Album:|CPU|DPI|RGB|BGR|2x|(32|64)-bit|ISO8601|_Internet)
    | [_&]?OK | Alt | Control | Shift | Tab | Home | Page\ (Up|Down) | Print\ Screen
    | AAC | (E-)?AC-3 | DTS(-HD)? | MPEG | PCM | TrueHD | ms | W | ASCII\ Del | Unicode | XTerm | Tango | Catfish | Mugshot
    | <(b|small)>[%\d][^A-Za-z<]*(s\ %s|f%%\ \((%0\.2f|-&\#8734;)\ dB\)|0%\ \(0\ dB\))</(b|small)>(\n%s|\n%0\.0f%%)?
    | SOCKET[ _]ID | TYPE\ \[PARAMETER\]""", re.VERBOSE)
# A menu: the letters that words from elsewhere underline in it (the program's own Vietnamese, caramos-ota's), and ours.
MENUS = (
    ("xfce4-terminal", "gms", ("_Open File Manager Here", "_Undo Close Tab", "Close T_ab", "Close Other Ta_bs", "Close _Window")),
    ("xfce4-terminal", "cdt", ("Copy as _HTML", "Paste _Selection", "Select _All", "Copy _Input To All Tabs...",
                            "Pr_eferences...")),
    ("xfce4-terminal", "nms", ("Show _Toolbar", "Zoom _In", "Zoom _Out", "_Normal Size")),
    ("xfce4-terminal", "tu", ("Set Title Co_lor...", "_Find...", "Find Ne_xt", "Find Pre_vious", "Sa_ve Contents...",
                              "_Clear Scrollback and Reset", "_Read-Only", "Scroll on _Output")),
    ("catfish", "", ("Show _sidebar", "Show _hidden files", "Search file _contents", "_Match results exactly",
                     "_Refresh search index...", "_Preferences", "_About")),
)
# What a person types in Start, and the entry that must come up.
SEARCHES = (
    ("người dùng", "mintsysadm.desktop"), ("nguoi dung", "mintsysadm.desktop"),
    ("tài khoản", "mintsysadm.desktop"), ("tai khoan", "mintsysadm.desktop"),
    ("theo dõi", "org.x.superlight.desktop"), ("theo doi", "org.x.superlight.desktop"),
    ("lịch", "org.x.clockenstein.Calendar.desktop"), ("lich", "org.x.clockenstein.Calendar.desktop"),
    ("nén", "org.x.unfold.desktop"), ("nen", "org.x.unfold.desktop"),
)
PATCHES = [item for item in PRISTINE_27 if item.patch in ("captain-buttons", "mintsysadm-menu")]


def patched(item) -> bytes:
    return apply_patch(item.patch_file, item.file.read_bytes())


def texts(program: str) -> dict[str, list[str]]:
    """The English texts of a catalog without their context, and their Vietnamese ones."""
    found: dict[str, list[str]] = {}
    for key, text in catalog(program)._catalog.items():
        if key != "":
            found.setdefault(key[0] if isinstance(key, tuple) else key, []).append(text)
    return found


class MintsysadmTests(unittest.TestCase):
    """The program where people make accounts."""

    def test_no_text_has_lost_its_vietnamese(self) -> None:
        rows = [line.split("\t") for line in MINTSYSADM.read_text("utf-8").splitlines() if not line.startswith("#")]
        every = {json.loads(f'"{text}"'): owner for owner, text in rows}
        self.assertEqual(len(every), 218)
        ours = texts("mintsysadm")
        lost = sorted(text for text, owner in every.items() if owner == "ours" and text not in ours)
        self.assertEqual(lost, [], "English again")
        # Mint's own Vietnamese is read first, so one of ours for the same text would never be seen.
        self.assertEqual(sorted(text for text, owner in every.items() if owner == "mint" and text in ours), [])

    def test_the_form_of_a_new_account(self) -> None:
        """Its words are the same in the menu, the window and the messages."""
        ours = texts("mintsysadm")
        for english, vietnamese in (("Users", "Người dùng"), ("Username", "Tên đăng nhập"), ("Full Name", "Họ và tên"),
                                    ("Administrator", "Quản trị viên"), ("Account details", "Thông tin tài khoản")):
            self.assertEqual(ours[english], [vietnamese])


class CatalogTests(unittest.TestCase):
    def test_every_catalog_has_all_its_texts(self) -> None:
        self.assertEqual({program: len(texts(program)) for program in TEXTS}, TEXTS)

    def test_every_text_is_vietnamese_and_whole(self) -> None:
        for program in TEXTS:
            for key, vietnamese in texts(program).items():
                english = key.rpartition("\x04")[2]
                for text in vietnamese:
                    with self.subTest(program=program, text=english):
                        self.assertTrue(text.strip())
                        self.assertEqual(sorted(PLACE_RE.findall(text)), sorted(PLACE_RE.findall(english)))
                        self.assertEqual(sorted(re.findall(r"%\d", text)), sorted(re.findall(r"%\d", english)))
                        for sign in ("\n", "\\", "<", ">"):  # a \\ too many would be seen, a tag too few breaks the text
                            self.assertEqual(text.count(sign), english.count(sign), sign)
                        self.assertEqual(text.strip() == text, english.strip() == english)
                        if text == english:
                            self.assertRegex(english, re.compile(rf"\A(?:{SAME.pattern})\Z", re.VERBOSE))

    def test_no_letter_is_underlined_twice(self) -> None:
        """"_" before a letter underlines it (Alt and the letter press the button). Only where the English has one."""
        letter = re.compile(r"(?<![\w_])_(?=\w)|(?<=\w)_(?=\w)")
        for program in TEXTS:
            for key, vietnamese in texts(program).items():
                english = key.rpartition("\x04")[2]
                if len(letter.findall(english)) != 1:  # none, or names such as SOCKET_ID with two
                    continue
                for text in vietnamese:
                    with self.subTest(program=program, text=english):
                        self.assertEqual(len(letter.findall(text)), 1)

    def test_no_two_lines_of_a_menu_have_one_letter(self) -> None:
        """The second one makes the letter only move between the two, and nothing is opened."""
        for program, taken, menu in MENUS:
            words = texts(program)
            letters = [re.search(r"_(\w)", words[english][0])[1].lower() for english in menu]
            with self.subTest(program=program, letters="".join(letters)):
                self.assertEqual(len({*taken, *letters}), len(taken) + len(letters))

    def test_the_terminal_and_the_trash_have_one_name(self) -> None:
        for program in TEXTS:
            for key, vietnamese in texts(program).items():
                for text in vietnamese:
                    if ";" in text:  # search words may say terminal
                        continue
                    # The program's own name, on its web site and as a command.
                    text = text.replace("Xfce Terminal", "").replace("xfce4-terminal", "")
                    with self.subTest(program=program, text=key):
                        self.assertNotRegex(text, r"(?i)\bterminal\b|sọt rác|thư mục rác")


    def test_a_workspace_has_one_name(self) -> None:
        """Xfce's window manager and panel have their own Vietnamese, "không gian làm việc": ours says the same."""
        for program in TEXTS:
            for key, vietnamese in texts(program).items():
                for text in vietnamese:
                    with self.subTest(program=program, text=key):
                        self.assertNotRegex(text, r"(?i)vùng làm việc")

    def test_the_warnings_before_unplugging_say_do_not(self) -> None:
        """"Bạn chưa rút" tells what the person has not done yet; the warning asks not to do it."""
        found = 0
        for program in TEXTS:
            for key, vietnamese in texts(program).items():
                if re.search(r"(?i)do not (unplug|remove|disconnect)", key):
                    for text in vietnamese:
                        found += 1
                        with self.subTest(program=program, text=key):
                            self.assertIn("đừng rút", text)
        self.assertGreaterEqual(found, 3)


class MenuTests(unittest.TestCase):
    def test_start_finds_them_by_their_vietnamese_words(self) -> None:
        entries = {}
        for item in PRISTINE_27:
            if item.patch and item.path.endswith(".desktop") and "[vi]" in item.patch_file.read_text("utf-8"):
                entries.setdefault(Path(item.path).name, item)
        for word, entry in SEARCHES:
            lines = patched(entries[entry]).decode().split("\n[", 1)[0].splitlines()
            seen = [line.partition("=")[2].lower() for line in lines
                    if re.match(r"(Name|GenericName|Comment|Keywords)(\[vi\])?=", line)]
            with self.subTest(word=word):
                self.assertTrue(any(word in text for text in seen), f"{word!r} does not find {entry}")

    def test_the_search_words_are_those_of_the_catalog(self) -> None:
        [item] = [item for item in PATCHES if item.path.endswith("/mintsysadm.desktop")]
        before, after = item.file.read_text("utf-8").splitlines(), patched(item).decode().splitlines()
        added = [line for line in after if line not in before]
        self.assertEqual([line for line in after if line not in added], before)
        [english] = [line for line in before if line.startswith("Keywords=")]
        self.assertEqual(added, ["Keywords[vi]=" + catalog("mintsysadm").gettext(english.partition("=")[2])])


    def test_the_menu_and_cinnamon_call_the_screenshots_the_same(self) -> None:
        [item] = [item for item in PRISTINE_27 if item.patch == "vietnamese-screenshot"]
        before, after = item.file.read_text("utf-8").splitlines(), patched(item).decode().splitlines()
        english = [line.partition("=")[2] for line in before if re.match(r"(Name|Comment|Keywords)=", line)]
        ours = [line.partition("=")[2] for line in after if line not in before]
        self.assertEqual(ours, [catalog("cinnamon").gettext(text) for text in english])


class CaptainTests(unittest.TestCase):
    def test_the_two_buttons_can_be_translated(self) -> None:
        """"Cancel" and "Close" have Vietnamese, and GTK looks for it only with translatable="yes"."""
        buttons = [item for item in PATCHES if item.patch == "captain-buttons"]
        self.assertEqual(sorted(Path(item.path).name for item in buttons), ["apt_url.ui", "deb_package.ui"])
        for item in buttons:
            labels = {}
            for one, tree in (("before", item.file.read_bytes()), ("after", patched(item))):
                labels[one] = [found.text for found in ElementTree.fromstring(tree).iter("property")
                               if found.get("name") == "label" and found.get("translatable") != "yes" and found.text]
            with self.subTest(path=item.path):
                [button] = [text for text in labels["before"] if text not in labels["after"]]
                self.assertIn(button, texts("captain"))
                self.assertEqual([text for text in labels["after"] if re.search("[A-Za-z]{3}", text)], [])


class PatchTests(unittest.TestCase):
    def test_each_patch_gives_the_known_result(self) -> None:
        self.assertEqual(len(PATCHES), 3)
        for item in PATCHES:
            with self.subTest(path=item.path):
                self.assertEqual(hashlib.sha256(patched(item)).hexdigest(), item.patched_sha256)


class DiskQuestionTests(unittest.TestCase):
    def test_the_password_question_of_a_disk_is_vietnamese_and_asks_the_same_people(self) -> None:
        [item] = [item for item in PRISTINE_27 if item.patch == "vietnamese-udisks"]
        lang = "{http://www.w3.org/XML/1998/namespace}lang"
        before, after = ElementTree.fromstring(item.file.read_bytes()), ElementTree.fromstring(patched(item))
        asked = {}
        for action in after.findall("action"):
            for message in action.findall("message"):
                if message.get(lang) == "vi":
                    asked[action.get("id").removeprefix("org.freedesktop.udisks2.")] = message.text
                    action.remove(message)
        self.assertEqual(ElementTree.canonicalize(ElementTree.tostring(before), strip_text=True),
                         ElementTree.canonicalize(ElementTree.tostring(after), strip_text=True))
        mount, unlock = "Bạn nhập mật khẩu để mở ổ đĩa này", "Bạn nhập mật khẩu để mở khóa ổ đĩa đã mã hóa này"
        self.assertEqual(asked, {
            **{f"filesystem-mount{who}": mount for who in ("", "-system", "-other-seat", "-other-user")},
            **{f"encrypted-unlock{who}": unlock for who in ("", "-system", "-other-seat", "-crypttab")}})


    def test_the_question_that_udisksd_asks_is_vietnamese_too(self) -> None:
        """udisksd sends its own heading with the drive's name (polkit.message, domain udisks2), and polkit shows it in
        place of the policy's: Ubuntu has no Vietnamese for it."""
        for english, vietnamese in texts("udisks2").items():
            with self.subTest(text=english):
                self.assertEqual(vietnamese[0].count("$(drive)"), english.count("$(drive)"))
                self.assertTrue(vietnamese[0].startswith("Bạn nhập mật khẩu để "))
        self.assertEqual(texts("udisks2")["Authentication is required to mount $(drive)"], ["Bạn nhập mật khẩu để mở $(drive)"])
        self.assertEqual(texts("udisks2")["Authentication is required to unlock the encrypted device $(drive)"],
                         ["Bạn nhập mật khẩu để mở khóa ổ đĩa mã hóa $(drive)"])


class FolderTests(unittest.TestCase):
    def test_every_folder_is_in_a_list(self) -> None:
        self.assertEqual(sorted(path.name for path in PO.iterdir()), sorted({*TEXTS, *PROGRAMS}))


if __name__ == "__main__":
    unittest.main()
