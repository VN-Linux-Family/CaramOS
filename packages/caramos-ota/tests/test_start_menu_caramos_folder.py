"""The "CaramOS" folder of the Start Menu (owner 13/12: "ở bên sidebar của startmenu nên có 1 folder là CaramOS chứa
tất cả ứng dụng này"). A merged XDG menu in /etc/xdg/menus/applications-merged/ adds it to Cinnamenu and to the Xfce
Whisker menu; both reload by themselves when the file comes with an update. These tests keep every launcher CaramOS
writes in it, so an app added later cannot be forgotten."""

from __future__ import annotations

import configparser
import unittest
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
MENU = ROOT / "etc/xdg/menus/applications-merged/caramos.menu"
DIRECTORY = ROOT / "usr/share/desktop-directories/caramos.directory"

# Where the launchers of CaramOS's own apps live in this repository. The App Center is a git submodule, which a
# plain clone leaves empty.
LAUNCHER_DIRS = (
    ROOT / "usr/share/applications",
    REPO / "packages/caramos-business/usr/share/applications",
    REPO / "packages/caramos-ky-so/usr/share/applications",
    REPO / "packages/caramos-app-center/usr/share/applications",
    REPO / "config/includes.chroot/usr/share/applications",   # ubiquity.desktop: "Cài đặt CaramOS" on the live ISO
)
# Tùy biến (caramos-looks) ships later, in caramos-ota; its launcher joins the folder when it appears.
NOT_YET_SHIPPED = {"caramos-customize.desktop"}
# caramos-ota's source package alone (Launchpad builds it from its tarball) has none of the other folders above.
WHOLE_REPOSITORY = (REPO / "config/includes.chroot").is_dir()


def desktop_entry(path: Path) -> configparser.SectionProxy:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read(path, encoding="utf-8")
    return parser["Desktop Entry"]


def launchers() -> dict[str, Path]:
    return {path.name: path for folder in LAUNCHER_DIRS if folder.is_dir()
            for path in sorted(folder.glob("*.desktop"))}


def visible(entry: configparser.SectionProxy) -> bool:
    return entry.get("NoDisplay", "false").lower() != "true" and entry.get("Hidden", "false").lower() != "true"


def folder_menu() -> ElementTree.Element:
    root = ElementTree.parse(MENU).getroot()
    menus = root.findall("Menu")
    assert len(menus) == 1, "one submenu: the CaramOS folder"
    return menus[0]


def included() -> tuple[set[str], set[str]]:
    """The file names and categories the folder includes."""

    rules = folder_menu().find("Include")
    names = {element.text.strip() for element in rules.iter("Filename")}
    categories = {element.text.strip() for element in rules.iter("Category")}
    return names, categories


class CaramOSFolderTests(unittest.TestCase):
    def test_the_folder_merges_into_the_applications_menu(self) -> None:
        root = ElementTree.parse(MENU).getroot()
        self.assertEqual("Menu", root.tag)
        folder = folder_menu()
        self.assertEqual("CaramOS", folder.findtext("Name"))
        self.assertEqual("caramos.directory", folder.findtext("Directory"))
        self.assertIsNone(folder.find("OnlyUnallocated"), "the apps stay in their usual categories too")
        self.assertIsNone(folder.find("Exclude"))

    def test_every_launcher_caramos_writes_is_in_the_folder(self) -> None:
        names, categories = included()
        found = launchers()
        self.assertIn("caramos-update-center.desktop", found)
        for name, path in found.items():
            entry = desktop_entry(path)
            if entry.get("Type") != "Application" or not visible(entry):
                continue
            in_category = "X-CaramOS" in entry.get("Categories", "").split(";")
            with self.subTest(launcher=name):
                self.assertTrue(name in names or in_category, f"{name} is missing from the CaramOS folder")

    def test_every_file_name_in_the_folder_is_a_launcher_of_this_repository(self) -> None:
        """A renamed launcher would drop out of the folder without a word."""

        names, _categories = included()
        found = launchers()
        app_center = REPO / "packages/caramos-app-center/usr/share/applications"
        for name in sorted(names - NOT_YET_SHIPPED):
            if name.startswith("caramos-app-center") and not app_center.is_dir():
                continue   # the submodule is not checked out
            if name not in found and not WHOLE_REPOSITORY:
                continue   # another package's launcher, not in caramos-ota's source package
            with self.subTest(launcher=name):
                self.assertTrue(name in found, f"no launcher {name} in this repository")
                self.assertTrue(visible(desktop_entry(found[name])), f"{name} is hidden, it never shows in the folder")

    def test_later_apps_can_join_by_category(self) -> None:
        _names, categories = included()
        self.assertEqual({"X-CaramOS"}, categories)
        self.assertIn("caramos-customize.desktop", included()[0])

    def test_folder_name_and_icon(self) -> None:
        entry = desktop_entry(DIRECTORY)
        self.assertEqual("Directory", entry["Type"])
        self.assertEqual("CaramOS", entry["Name"])
        self.assertEqual("CaramOS", entry["Name[vi]"])
        self.assertTrue(entry["Comment[vi]"])
        self.assertEqual("caramos-logo", entry["Icon"])
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        self.assertIn("usr/share/pixmaps/caramos-logo.png usr/share/icons/hicolor/512x512/apps/", install)

    def test_package_installs_the_folder(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8").splitlines()
        self.assertIn("etc/xdg/menus/applications-merged/caramos.menu etc/xdg/menus/applications-merged/", install)
        self.assertIn("usr/share/desktop-directories/caramos.directory usr/share/desktop-directories/", install)

    def test_audit_tool_stays_out_of_the_menus(self) -> None:
        """CaramOS Audit is a support tool (caramos-ota-audit); users report problems through Góp ý & hỗ trợ."""

        entry = desktop_entry(ROOT / "usr/share/applications/caramos-audit.desktop")
        self.assertEqual("true", entry["NoDisplay"])
        self.assertTrue(visible(desktop_entry(ROOT / "usr/share/applications/caramos-help.desktop")))


if __name__ == "__main__":
    unittest.main()
