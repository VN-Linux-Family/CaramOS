"""The "CaramOS" folder of the Start Menu (owner 13/12: "ở bên sidebar của startmenu nên có 1 folder là CaramOS chứa
tất cả ứng dụng này"). A merged XDG menu in /etc/xdg/menus/applications-merged/ adds it to Cinnamenu and to the Xfce
Whisker menu; both reload by themselves when the file comes with an update. These tests keep every launcher CaramOS
writes in it, so an app added later cannot be forgotten."""

from __future__ import annotations

import configparser
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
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
# CaramOS's launchers that stay out of the folder, in their usual group only: Phòng máy is in Giáo dục (owner, 15/12).
OUTSIDE = {"caramos-lab.desktop"}
# Launchers named in the folder that come with a later version (none: CaramOS Looks ships in caramos-ota since 1.6.0).
NOT_YET_SHIPPED: set[str] = set()
# caramos-ota's source package alone (Launchpad builds it from its tarball) has none of the other folders above.
WHOLE_REPOSITORY = (REPO / "packages/caramos-business").is_dir()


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
                if name in OUTSIDE:
                    self.assertFalse(name in names or in_category, f"{name} belongs in its own group only")
                    continue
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

    def test_phong_may_is_in_giao_duc_only(self) -> None:
        """Phòng máy is a school app: the owner wants it in Giáo dục, not in the CaramOS folder (15/12)."""

        self.assertNotIn("caramos-lab.desktop", included()[0])
        entry = desktop_entry(ROOT / "usr/share/applications/caramos-lab.desktop")
        self.assertIn("Education", entry["Categories"].split(";"))
        self.assertNotIn("X-CaramOS", entry["Categories"].split(";"))

    def test_three_groups_get_clearer_vietnamese_names(self) -> None:
        """Bổ trợ, Tùy thích and Quản lý (Mint's words) read oddly next to the new look's menus: caramos.menu's
        <DirectoryDir> finds caramos-ota's copies of those groups' .directory files first, named Phụ kiện, Cài đặt and
        Quản trị, on both editions, without replacing another package's file. Xfce's own files have no Vietnamese at
        all (Ubuntu moves it to language packs): every group of xfce-applications.menu gets its name; Mint's "Âm thanh và
        Ảnh động" is Video mistranslated: Âm thanh và video on both editions (15/12)."""

        renamed = ROOT / "usr/share/caramos-ota/desktop-directories"
        want = {"cinnamon-utility.directory": "Phụ kiện", "cinnamon-settings.directory": "Cài đặt",
                "cinnamon-settings-system.directory": "Quản trị", "cinnamon-audio-video.directory": "Âm thanh và video",
                "cinnamon-science.directory": "Khoa học",  # Cinnamon's has no Vietnamese: "Science" after LibreOffice
                "xfce-accessories.directory": "Phụ kiện",
                "xfce-settings.directory": "Cài đặt", "xfce-development.directory": "Lập trình",
                "xfce-education.directory": "Giáo dục", "xfce-games.directory": "Trò chơi",
                "xfce-graphics.directory": "Đồ họa", "xfce-multimedia.directory": "Âm thanh và video",
                "xfce-network.directory": "Mạng", "xfce-office.directory": "Văn phòng", "xfce-other.directory": "Khác",
                "xfce-science.directory": "Khoa học", "xfce-screensavers.directory": "Bảo vệ màn hình",
                "xfce-system.directory": "Hệ thống"}
        self.assertEqual(set(want), {p.name for p in renamed.glob("*.directory")})
        for name, vi in want.items():
            with self.subTest(directory=name):
                entry = desktop_entry(renamed / name)
                self.assertEqual(vi, entry["Name[vi]"])
                self.assertEqual("Directory", entry["Type"])
        dirs = [element.text.strip() for element in ElementTree.parse(MENU).getroot().findall("DirectoryDir")]
        self.assertEqual(["/usr/share/caramos-ota/desktop-directories"], dirs)

        probe = subprocess.run([sys.executable, "-c", "import gi; gi.require_version('GMenu', '3.0')"],
                               capture_output=True)
        if probe.returncode != 0:
            self.skipTest("GMenu 3.0 (gir1.2-gmenu-3.0) is not installed")
        script = textwrap.dedent("""\
            import gi
            gi.require_version("GMenu", "3.0")
            from gi.repository import GMenu
            tree = GMenu.Tree.new("applications.menu", GMenu.TreeFlags.NONE)
            tree.load_sync()
            names = []
            items = tree.get_root_directory().iter()
            while (kind := items.next()) != GMenu.TreeItemType.INVALID:
                if kind == GMenu.TreeItemType.DIRECTORY:
                    names.append(items.get_directory().get_menu_id() + "=" + items.get_directory().get_name())
            print("|".join(sorted(names)))
            """)
        groups = (("Accessories", "cinnamon-utility.directory", "Utility"),
                  ("Preferences", "cinnamon-settings.directory", "Settings"),
                  ("Administration", "cinnamon-settings-system.directory", "System"))
        with tempfile.TemporaryDirectory() as tmp:
            config, data, bin_dir = Path(tmp) / "config", Path(tmp) / "data", Path(tmp) / "bin"
            (config / "menus/applications-merged").mkdir(parents=True)
            # The edition's menu as Cinnamon's: its directories read before the merged files, its groups after them.
            (config / "menus/applications-merged/caramos.menu").write_text(
                MENU.read_text(encoding="utf-8").replace("/usr/share/caramos-ota/desktop-directories", str(renamed)),
                encoding="utf-8")
            (config / "menus/applications.menu").write_text(
                '<!DOCTYPE Menu PUBLIC "-//freedesktop//DTD Menu 1.0//EN"\n'
                ' "http://www.freedesktop.org/standards/menu-spec/1.0/menu.dtd">\n'
                "<Menu><Name>Applications</Name><DefaultAppDirs/><DefaultDirectoryDirs/><DefaultMergeDirs/>"
                + "".join(f"<Menu><Name>{n}</Name><Directory>{d}</Directory><Include><Category>{c}</Category>"
                          "</Include></Menu>" for n, d, c in groups) + "</Menu>\n", encoding="utf-8")
            (data / "applications").mkdir(parents=True)
            (data / "desktop-directories").mkdir()
            bin_dir.mkdir()
            (bin_dir / "true-app").write_text("#!/bin/sh\n", encoding="utf-8")
            (bin_dir / "true-app").chmod(0o755)
            for n, d, c in groups:
                (data / "desktop-directories" / d).write_text(
                    f"[Desktop Entry]\nType=Directory\nName={n}\nName[vi]=Mint {n}\n", encoding="utf-8")
                (data / f"applications/{c}.desktop").write_text(
                    f"[Desktop Entry]\nType=Application\nName={c}\nExec=true-app\nCategories={c};\n",
                    encoding="utf-8")
            environ = dict(os.environ, XDG_CONFIG_DIRS=str(config), XDG_DATA_DIRS=str(data),
                           XDG_CONFIG_HOME=str(Path(tmp) / "home-config"), XDG_DATA_HOME=str(Path(tmp) / "home-data"),
                           XDG_MENU_PREFIX="", LANG="vi_VN.UTF-8", LANGUAGE="vi", LC_ALL="",
                           PATH=f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}")
            result = subprocess.run([sys.executable, "-c", script], env=environ, capture_output=True, text=True,
                                    timeout=60)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual("Accessories=Phụ kiện|Administration=Quản trị|Preferences=Cài đặt", result.stdout.strip())

    def test_later_apps_can_join_by_category(self) -> None:
        _names, categories = included()
        self.assertEqual({"X-CaramOS"}, categories)
        self.assertIn("caramos-customize.desktop", included()[0])

    def test_caramos_looks_is_in_the_folder_on_both_editions(self) -> None:
        """CaramOS Looks (caramos-customize.desktop, from caramos-looks): in the folder by its file name, shown in the
        menu, and on Cinnamon (Cinnamenu) and Xfce (Whisker)."""

        self.assertIn("caramos-customize.desktop", included()[0])
        entry = desktop_entry(ROOT / "usr/share/applications/caramos-customize.desktop")
        self.assertEqual("Application", entry["Type"])
        self.assertTrue(visible(entry))
        self.assertEqual("CaramOS Looks", entry["Name"])
        desktops = entry["OnlyShowIn"].split(";")
        self.assertIn("X-Cinnamon", desktops)
        self.assertIn("XFCE", desktops)

    def test_a_menu_library_puts_caramos_looks_in_the_folder(self) -> None:
        """GNOME's menu library (Cinnamenu's) reads the folder through <DefaultMergeDirs/> of each edition's menu, with
        the session's XDG_MENU_PREFIX (cinnamon-, xfce-) and XDG_CURRENT_DESKTOP, as both editions' menus do (Whisker
        reads the same files through garcon). The menu file here is a minimal stand-in for theirs."""

        probe = subprocess.run([sys.executable, "-c", "import gi; gi.require_version('GMenu', '3.0')"],
                               capture_output=True)
        if probe.returncode != 0:
            self.skipTest("GMenu 3.0 (gir1.2-gmenu-3.0) is not installed")
        script = textwrap.dedent("""\
            import gi
            gi.require_version("GMenu", "3.0")
            from gi.repository import GMenu
            tree = GMenu.Tree.new("applications.menu", GMenu.TreeFlags.NONE)
            tree.load_sync()
            found = []
            items = tree.get_root_directory().iter()
            while (kind := items.next()) != GMenu.TreeItemType.INVALID:
                if kind == GMenu.TreeItemType.DIRECTORY:
                    folder = items.get_directory()
                    entries = folder.iter()
                    while (inner := entries.next()) != GMenu.TreeItemType.INVALID:
                        if inner == GMenu.TreeItemType.ENTRY:
                            found.append(folder.get_menu_id() + "/" + entries.get_entry().get_desktop_file_id())
            print(" ".join(found))
            """)
        for desktop, prefix in (("X-Cinnamon", "cinnamon-"), ("XFCE", "xfce-")):
            with self.subTest(desktop=desktop), tempfile.TemporaryDirectory() as tmp:
                config, data, bin_dir = Path(tmp) / "config", Path(tmp) / "data", Path(tmp) / "bin"
                (config / "menus/applications-merged").mkdir(parents=True)
                shutil.copy(MENU, config / "menus/applications-merged")
                (config / f"menus/{prefix}applications.menu").write_text(
                    '<!DOCTYPE Menu PUBLIC "-//freedesktop//DTD Menu 1.0//EN"\n'
                    ' "http://www.freedesktop.org/standards/menu-spec/1.0/menu.dtd">\n'
                    "<Menu><Name>Applications</Name>"
                    "<DefaultAppDirs/><DefaultDirectoryDirs/><DefaultMergeDirs/></Menu>\n",
                    encoding="utf-8")
                (data / "applications").mkdir(parents=True)
                (data / "desktop-directories").mkdir()
                shutil.copy(ROOT / "usr/share/applications/caramos-customize.desktop", data / "applications")
                shutil.copy(DIRECTORY, data / "desktop-directories")
                bin_dir.mkdir()  # GLib leaves out a launcher whose command is not installed
                (bin_dir / "caramos-customize").write_text("#!/bin/sh\n", encoding="utf-8")
                (bin_dir / "caramos-customize").chmod(0o755)
                environ = dict(os.environ, XDG_CONFIG_DIRS=str(config), XDG_DATA_DIRS=str(data),
                               XDG_CONFIG_HOME=str(Path(tmp) / "home-config"),
                               XDG_DATA_HOME=str(Path(tmp) / "home-data"),
                               XDG_CURRENT_DESKTOP=desktop, XDG_MENU_PREFIX=prefix,
                               PATH=f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}")
                result = subprocess.run([sys.executable, "-c", script], env=environ, capture_output=True, text=True,
                                        timeout=60)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertIn("CaramOS/caramos-customize.desktop", result.stdout.split())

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
