"""The words CopyQ itself draws in the Super+V list, in Vietnamese on a Vietnamese computer (after 1.6.0: "Type to
search"). CopyQ 7.1 has no Vietnamese: CaramOS gives it a small catalog of its own, in Qt's format, through
COPYQ_TRANSLATION_PREFIX, which CopyQ reads at its start. Which language: CopyQ asks Qt, as every Qt program."""

from __future__ import annotations

import os
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "po/copyq/vi.po"
STEP = "etc/X11/Xsession.d/86caramos-clipboard-words"
TESTKIT = ROOT / "tools/caramos-ota-testkit.sh"


def elf_hash(text: str) -> int:
    value = 0
    for byte in text.encode("utf-8"):
        value = (value << 4) + byte
        high = value & 0xF0000000
        if high:
            value ^= high >> 24
        value &= ~high & 0xFFFFFFFF
    return value or 1


def qt_messages(data: bytes) -> dict[tuple[str, str], str]:
    """{(context, source): translation} of a .qm file, found as QTranslator finds them: by the hash of the source."""

    assert data[:16] == bytes.fromhex("3cb86418caef9c95cd211cbf60a1bddd"), "not a .qm file"
    at, sections = 16, {}
    while at < len(data):
        tag, size = struct.unpack_from(">BI", data, at)
        sections[tag] = data[at + 5:at + 5 + size]
        at += 5 + size
    hashes, body, found = sections[0x42], sections[0x69], {}
    for index in range(0, len(hashes), 8):
        wanted, at = struct.unpack_from(">II", hashes, index)
        parts = {}
        while body[at] != 1:   # the end of a message
            tag = body[at]
            if tag == 5:   # the hash again
                at += 5
                continue
            size, = struct.unpack_from(">I", body, at + 1)
            parts[tag] = body[at + 5:at + 5 + size]
            at += 5 + size
        source, context = (parts[tag].rstrip(b"\0").decode("utf-8") for tag in (6, 7))
        assert elf_hash(source) == wanted, source
        found[context, source] = parts[3].decode("utf-16-be")
    return found


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("msgfmt"):
            raise unittest.SkipTest("gettext is not installed")
        with tempfile.TemporaryDirectory() as folder:
            built = Path(folder) / "copyq_vi.qm"
            subprocess.run(["msgfmt", "--check", "--qt", f"--output-file={built}", str(CATALOG)], check=True,
                           stderr=subprocess.DEVNULL)
            cls.messages = qt_messages(built.read_bytes())

    def test_the_search_line(self) -> None:
        self.assertEqual("Gõ để tìm", self.messages["TrayMenu", "Type to search"])
        self.assertEqual("Bấm phím / để tìm", self.messages["TrayMenu", "Press '/' to search"])

    def test_what_stands_for_an_item(self) -> None:
        """Pictures, text of several lines...: CopyQ's textLabelForData() (src/common/common.cpp), every one of them."""

        self.assertEqual({"%1 (%n lines)", "<IMAGE>", "<DATA>", "<ITEMS>", "<EMPTY>", "<HIDDEN>"},
                         {source for context, source in self.messages if context == "QObject"})

    def test_the_numbers_stay(self) -> None:
        for (_context, source), text in self.messages.items():
            self.assertEqual(sorted(re.findall(r"%[1n]", source)), sorted(re.findall(r"%[1n]", text)), source)

    def test_the_tab_of_the_history_keeps_its_name(self) -> None:
        """CopyQ translates "&clipboard", the tab that keeps the history: under another name it would be empty."""

        self.assertNotIn("&clipboard", {source for _context, source in self.messages})


class SessionTests(unittest.TestCase):
    def prefix(self, **environ: str) -> str:
        script = f'. "{ROOT / STEP}"; sh -c \'printf %s "$COPYQ_TRANSLATION_PREFIX"\''
        return subprocess.run(["sh", "-eu", "-c", script], check=True, text=True, stdout=subprocess.PIPE,
                              env={"PATH": os.environ["PATH"], **environ}).stdout

    def test_the_whole_session_has_the_folder(self) -> None:
        """CopyQ starts by itself at login, from Super+V and from the start menu: all of them get it."""

        self.assertEqual("/usr/share/caramos-ota/copyq/translations", self.prefix())
        self.assertEqual("/home/me/copyq", self.prefix(COPYQ_TRANSLATION_PREFIX="/home/me/copyq"))

    def test_the_build_puts_the_catalog_there(self) -> None:
        folder = self.prefix().lstrip("/")
        testkit = TESTKIT.read_text(encoding="utf-8")
        self.assertIn(f'{folder}/copyq_${{lang}}.qm', testkit)
        self.assertIn("msgfmt --check --qt", testkit)

    def test_shipped(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8").splitlines()
        self.assertTrue(f"{STEP} etc/X11/Xsession.d/" in install, "the session's step")
        self.assertTrue("usr/share/caramos-ota/copyq usr/share/caramos-ota/" in install, "the catalog's folder")
        # Not in CopyQ's own folder: a later CopyQ brings a copyq_vi.qm, and dpkg would refuse it.
        self.assertFalse([line for line in install if "share/copyq" in line])


if __name__ == "__main__":
    unittest.main()
