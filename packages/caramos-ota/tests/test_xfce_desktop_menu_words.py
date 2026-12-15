"""The Xfce desktop's right-click menu says "New Folder..." and "New Document", as in Windows and the Tin học
textbooks, not xfdesktop's "Create Folder..." and "Create Document" (English sessions, gettext domain xfdesktop)."""

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
PO = ROOT / "po/xfdesktop/en.po"
XFDESKTOP = REPO / "packages/xfdesktop4"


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



@unittest.skipUnless(XFDESKTOP.is_dir(), "the source package has no packages/xfdesktop4")
class PatchedXfdesktopTests(unittest.TestCase):
    """packages/xfdesktop4: Ubuntu's xfdesktop4 with "New" > "Folder" in the desktop menu. The Xfce ISO installs it and
    stops when it did not get it; installed machines follow the PPA through own_apps."""

    def rebuild_version(self) -> str:
        first = (XFDESKTOP / "debian/changelog").read_text(encoding="utf-8").splitlines()[0]
        return first.split("(", 1)[1].split(")", 1)[0]

    def test_the_patch_builds_the_new_submenu(self) -> None:
        self.assertEqual("caramos-new-folder-submenu.patch\n",
                         (XFDESKTOP / "debian/patches/series").read_text(encoding="utf-8"))
        patch = (XFDESKTOP / "debian/patches/caramos-new-folder-submenu.patch").read_text(encoding="utf-8")
        for line in ('+                    mi = xfdesktop_menu_create_menu_item_with_mnemonic(_("_New"), img);',
                     '+                    mi = xfdesktop_menu_create_menu_item_with_mnemonic(_("_Folder"), img);',
                     '+msgstr "_Mới"', '+msgstr "_Thư mục"'):
            self.assertIn(line, patch)

    def test_the_xfce_iso_installs_it_and_checks_the_version(self) -> None:
        version = self.rebuild_version()
        self.assertTrue(version.startswith("4.18.1-1build3+caramos"), version)
        bootstrap = (REPO / "scripts/ota_bootstrap.sh").read_text(encoding="utf-8")
        self.assertIn("xfdesktop4:xfdesktop4:amd64 xfdesktop4:xfdesktop4-data:all", bootstrap)
        customize = (REPO / "scripts/customize.sh").read_text(encoding="utf-8")
        for script in (bootstrap, customize):
            self.assertIn("ge 4.18.1-1build3+caramos1", script)
        for package in ("xfdesktop4", "xfdesktop4-data"):
            self.assertIn(f'dpkg-query -W -f="\\${{Version}}" {package})" ge 4.18.1-1build3+caramos1', customize)


if __name__ == "__main__":
    unittest.main()
