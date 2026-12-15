"""The Xfce desktop's right-click menu says "New Folder..." and "New Document", as in Windows and the Tin học
textbooks, not xfdesktop's "Create Folder..." and "Create Document" (English sessions, gettext domain xfdesktop)."""

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PO = ROOT / "po/xfdesktop/en.po"


def messages(path: Path) -> dict[str, str]:
    found, msgid = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("msgid "):
            msgid = line[7:-1]
        elif line.startswith("msgstr ") and msgid:
            found[msgid] = line[8:-1]
    return found


class XfdesktopWordsTests(unittest.TestCase):
    def test_new_folder_and_new_document(self) -> None:
        # The msgids are xfdesktop 4.18's own (Mint 22's xfdesktop4 4.18.1); nothing else in the menu changes.
        self.assertEqual({"Create _Folder...": "New _Folder...", "Create _Document": "New _Document"}, messages(PO))

    def test_catalog_compiles_for_english_sessions(self) -> None:
        # Xfce installs with LANG=en_US.UTF-8 and LANGUAGE=en_US:, which has no xfdesktop catalog of its own, so
        # gettext falls back to the "en" catalog this file becomes (usr/share/locale/en/LC_MESSAGES/xfdesktop.mo).
        self.assertNotIn("#, fuzzy", PO.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["msgfmt", "--check", "-o", str(Path(tmp) / "xfdesktop.mo"), str(PO)], check=True)


if __name__ == "__main__":
    unittest.main()
