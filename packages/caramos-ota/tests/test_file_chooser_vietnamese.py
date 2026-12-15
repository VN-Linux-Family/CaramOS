"""The Open and Save dialogs drawn by xdg-desktop-portal-gtk (Chrome, GTK 4 apps such as CaramOS Looks, Flatpak apps)
speak Vietnamese: po/xdg-desktop-portal-gtk/vi.po.

Ubuntu has no Vietnamese catalog for the portal, and GLib then leaves out GTK's translations too in that program, so
the whole dialog was English (Name, Home, Cancel, Open files read-only) while the same dialog of a GTK 3 app was
Vietnamese."""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
DOMAIN = ROOT / "po/xdg-desktop-portal-gtk"
PO = DOMAIN / "vi.po"
POT = DOMAIN / "xdg-desktop-portal-gtk.pot"
FORMAT = re.compile(r"%[sd]")


def entries(path: Path) -> dict[str, tuple[str, bool]]:
    """msgid -> (msgstr, fuzzy) of a .po/.pot file, unescaped; the header left out."""

    found: dict[str, tuple[str, bool]] = {}
    fuzzy = False
    key: str | None = None
    parts: dict[str, list[str]] = {}

    def flush() -> None:
        nonlocal fuzzy
        if "msgid" in parts:
            msgid = "".join(ast.literal_eval(p) for p in parts["msgid"])
            if msgid:
                found[msgid] = ("".join(ast.literal_eval(p) for p in parts.get("msgstr", [])), fuzzy)
        parts.clear()
        fuzzy = False

    for line in path.read_text(encoding="utf-8").splitlines() + [""]:
        if not line.strip():
            flush()
            key = None
        elif line.startswith("#,") and "fuzzy" in line:
            fuzzy = True
        elif line.startswith(("msgid ", "msgstr ")):
            key, _, value = line.partition(" ")
            parts[key] = [value]
        elif line.startswith('"') and key:
            parts[key].append(line)
    return found


class FileChooserVietnameseTests(unittest.TestCase):
    def test_every_message_of_the_template_is_translated(self) -> None:
        template, catalog = entries(POT), entries(PO)
        self.assertEqual(set(template), set(catalog))
        self.assertGreaterEqual(len(catalog), 30)
        for msgid, (msgstr, fuzzy) in catalog.items():
            with self.subTest(msgid=msgid):
                self.assertTrue(msgstr.strip())
                self.assertFalse(fuzzy)

    def test_access_keys_and_formats_are_kept(self) -> None:
        for msgid, (msgstr, _) in entries(PO).items():
            with self.subTest(msgid=msgid):
                self.assertEqual("_" in msgid, "_" in msgstr)
                self.assertEqual(FORMAT.findall(msgid), FORMAT.findall(msgstr))

    def test_the_file_chooser_words(self) -> None:
        catalog = {msgid: msgstr for msgid, (msgstr, _) in entries(PO).items()}
        self.assertEqual(catalog["_Cancel"], "_Thôi")  # as GTK's own Cancel in Ubuntu's gtk30 catalog
        self.assertEqual(catalog["_Open"], "_Mở")
        self.assertEqual(catalog["_Save"], "_Lưu")
        self.assertEqual(catalog["_Select"], "_Chọn")
        self.assertEqual(catalog["Open files read-only"], "Mở tệp ở chế độ chỉ đọc")

    def test_the_catalog_is_the_vietnamese_one_of_the_portal(self) -> None:
        text = PO.read_text(encoding="utf-8")
        self.assertIn('"Language: vi\\n"', text)
        self.assertIn('"Content-Type: text/plain; charset=UTF-8\\n"', text)
        # The package build compiles po/<domain>/<lang>.po to usr/share/locale/<lang>/LC_MESSAGES/<domain>.mo, the
        # name and place GLib looks for: textdomain "xdg-desktop-portal-gtk", language vi (no Mint catalog to change).
        self.assertEqual(PO.parent.name, "xdg-desktop-portal-gtk")
        self.assertEqual(PO.stem, "vi")

    def test_a_vietnamese_session_gets_the_words(self) -> None:
        if shutil.which("msgfmt") is None:
            self.skipTest("msgfmt not installed")
        with tempfile.TemporaryDirectory() as tmp:
            mo = Path(tmp) / "vi/LC_MESSAGES/xdg-desktop-portal-gtk.mo"
            mo.parent.mkdir(parents=True)
            subprocess.run(["msgfmt", "--check", "-o", str(mo), str(PO)], check=True)
            import gettext

            words = gettext.translation("xdg-desktop-portal-gtk", localedir=tmp, languages=["vi_VN", "vi"])
            self.assertEqual(words.gettext("Open files read-only"), "Mở tệp ở chế độ chỉ đọc")
            self.assertEqual(words.gettext("Choose an application to open the file “%s”."),
                             "Chọn ứng dụng để mở tệp “%s”.")
            # The header GLib reads to decide that the program is translated into Vietnamese.
            self.assertIn("Language: vi", words.gettext(""))
        self.assertFalse(os.path.exists(mo))


if __name__ == "__main__":
    unittest.main()
