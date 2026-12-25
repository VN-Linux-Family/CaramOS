"""Mint 27's own programs in Vietnamese: series/resolute/po/ and the patches vietnamese-*."""

from __future__ import annotations

import gettext
import io
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from fakepkg import PACKAGE_DIR, SERIES
from harness import debs
from realfiles import PRISTINE_27, apply_patch

PO = PACKAGE_DIR / "series/resolute/po"
PROGRAMS = ("clockenstein", "superlight", "unfold", "velocitty", "xepub")  # the others: test_vietnamese_words.py
LANGPACK = "usr/share/locale-langpack/vi/LC_MESSAGES"
# %d, %s, %(name)s, {text}, and %% as it is.
PLACE_RE = re.compile(r"%(?:\(\w+\))?[ds%]|\{\w+\}")
NAMES = [item for item in PRISTINE_27 if (item.patch or "").startswith("vietnamese-") and item.package != "udisks2"]
TERMINAL = "Trình dòng lệnh"  # the terminal's one name in 2.0, as 1.7.0 calls it
# Words a review settled: the program, the English and the Vietnamese.
SETTLED = (
    ("unfold", "Show", "Hiện"),  # the checkbox beside a password, not "open and look"
    ("unfold", "%d file already exists", "%d tệp đã có sẵn"),
    ("clockenstein", "Online", "Đã kết nối"),  # a working account, not "connecting"
    ("clockenstein", "Could not contact Online Accounts: %s", "Không liên lạc được với Tài khoản trực tuyến: %s"),
    ("clockenstein", "Starts in %d minute", "Còn %d phút nữa là bắt đầu"),
    ("clockenstein", "Sync range", "Khoảng đồng bộ"),
    ("superlight", "Installation", "Cài cho"),
    ("superlight", "Show in File Manager", "Mở trong Tệp tin"),
    ("superlight", "Swap", "Bộ nhớ swap"),
    ("superlight", "Health", "Tình trạng pin"),
    ("velocitty", "Terminal", TERMINAL),
    ("velocitty", "New Terminal Opens", "Mở trình dòng lệnh mới"),
    ("velocitty", "Opens when the terminal launches", "Mở cùng lúc với trình dòng lệnh"),
    ("velocitty", "Whole Word", "Nguyên từ"),
    ("xepub", "Whole words only", "Chỉ tìm nguyên từ"),
    ("xepub", "Highlight color", "Màu đánh dấu"),
    ("xepub", "Open external link?", "Mở liên kết bên ngoài?"),
)


def catalog(program: str) -> gettext.GNUTranslations:
    made = subprocess.run(["msgfmt", "-c", "-o", "-", str(PO / program / "vi.po")], capture_output=True, check=True)
    return gettext.GNUTranslations(io.BytesIO(made.stdout))


class CatalogTests(unittest.TestCase):
    def test_every_text_has_its_places(self) -> None:
        """A lost %s is an error in the program, in Vietnamese only."""
        for program in PROGRAMS:
            texts = {key: text for key, text in catalog(program)._catalog.items() if key != ""}
            self.assertGreater(len(texts), 80)
            for key, text in texts.items():
                english = key[0] if isinstance(key, tuple) else key
                with self.subTest(program=program, text=english):
                    self.assertTrue(text.strip())
                    self.assertEqual(sorted(PLACE_RE.findall(text)), sorted(PLACE_RE.findall(english)))
                    self.assertEqual(text.count("\n"), english.count("\n"))

    def test_the_settled_words(self) -> None:
        for program, english, vietnamese in SETTLED:
            with self.subTest(program=program, text=english):
                self.assertEqual(catalog(program).gettext(english), vietnamese)

    def test_the_terminal_has_one_name(self) -> None:
        """The menu, the window title and the texts around them call it the same."""
        for program in PROGRAMS:
            for key, text in catalog(program)._catalog.items():
                english = key[0] if isinstance(key, tuple) else key
                if key == "" or ";" in text:  # search words may say terminal
                    continue
                with self.subTest(program=program, text=english):
                    self.assertNotRegex(text, r"(?i)\bterminal\b")

    def test_the_menu_says_what_the_window_says(self) -> None:
        self.assertEqual(len(NAMES), 22)
        for item in NAMES:
            before = item.file.read_text("utf-8")
            after = apply_patch(item.patch_file, before.encode()).decode().splitlines()
            had = [line for line in before.splitlines() if "[vi]=" in line]
            added = [line for line in after if "[vi]=" in line and line not in had
                     and line.split("=")[0] not in {one.split("=")[0] for one in had}]
            # nothing but Vietnamese changed, and the window class that the taskbar of Xfce looks for (test_mint_27_cures)
            self.assertEqual([line for line in after if "[vi]=" not in line and not line.startswith("StartupWMClass=")],
                             [line for line in before.splitlines() if "[vi]=" not in line
                              and not line.startswith("StartupWMClass=")])
            english = [line for line in before.splitlines() if re.match(r"(Name|GenericName|Comment|Keywords)=", line)
                       and line.split("=")[0] + "[vi]" not in {one.split("=")[0] for one in had}]
            self.assertEqual([line.split("[")[0] for line in added], [line.split("=")[0] for line in english], item.path)
            if not (PO / item.package.split("-")[0]).is_dir():  # no catalog of ours: the program has its own
                continue
            words = catalog(item.package.split("-")[0])
            for one, ours in zip(english, added):
                if one.startswith("Keywords=") and words.gettext(one[9:]) == one[9:]:  # Ubuntu's own, not the program's
                    continue
                with self.subTest(path=item.path, line=one):
                    self.assertEqual(ours.split("=", 1)[1], words.gettext(one.split("=", 1)[1]))


class PackageTests(unittest.TestCase):
    def test_the_package_has_them_for_mint_27_only(self) -> None:
        [common] = [deb for deb in debs() if deb.name.startswith("caramos-settings-common_")]
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(["dpkg-deb", "-x", str(common), folder], check=True)
            found = sorted(path.stem for path in Path(folder, LANGPACK).glob("*.mo"))
        every = sorted(path.name for path in PO.iterdir())
        self.assertEqual(found, every if SERIES == "resolute" else [])


if __name__ == "__main__":
    unittest.main()
