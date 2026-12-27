"""The words that only one series changes in other programs (series/README.md, "Words")."""

from __future__ import annotations

import gettext
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = ROOT / "series/resolute/po"
APPEND = ROOT / "series/resolute/append"


def compiled(suite: str) -> dict[str, dict]:
    """The catalogs that the package of a series gets from its own folder: their path, and what is in them."""
    with tempfile.TemporaryDirectory(prefix="caramos-words-") as folder:
        subprocess.run(["./tools/series-translations.sh", f"series/{suite}", folder], cwd=ROOT, check=True)
        found = {}
        for path in sorted(Path(folder).rglob("*")):
            if path.is_file():
                with path.open("rb") as file:
                    found[str(path.relative_to(folder))] = gettext.GNUTranslations(file)._catalog
        return found


def messages(text: Path) -> dict:
    out = subprocess.run(["msgfmt", "--check", "--output-file=-", str(text)], capture_output=True, check=True).stdout
    with tempfile.TemporaryFile() as file:
        file.write(out)
        file.seek(0)
        return {key: word for key, word in gettext.GNUTranslations(file)._catalog.items() if key}


class SeriesWordsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.built = compiled("resolute")

    def catalog(self, domain: str) -> dict:
        return self.built[f"usr/share/locale/vi_VN/LC_MESSAGES/{domain}.mo"]

    def test_noble_gets_nothing(self) -> None:
        self.assertEqual({}, compiled("noble"))

    def test_the_words_people_see_most(self) -> None:
        nemo = {"Cu_t": "Cắ_t", "_Copy": "Sao _chép", "P_in": "_Ghim", "Unp_in": "Bỏ _ghim",
                "Move to _Trash": "Chuyển vào Thùng _rác"}
        self.assertEqual(nemo, {key: self.catalog("nemo").get(key) for key in nemo})
        self.assertEqual("Máy tính", self.catalog("nemo")["My Computer"])
        self.assertLess(len(self.catalog("cinnamon")["Keep these display settings?"]), 30)   # the window's own limit
        self.assertEqual("_Cài đặt", self.catalog("captain")["_Install"])
        self.assertEqual("Đăng _xuất…", self.catalog("xfce4-panel")["Log _Out..."])
        self.assertEqual("Thu _nhỏ", self.catalog("cinnamon")["Mi_nimize"])
        self.assertEqual("Khóa màn hình", self.catalog("cinnamon")["Lock Screen"])   # Mint's: "Khoá Màn hình"
        self.assertEqual("Trình dòng lệnh", self.catalog("xfce4-terminal")["Terminal"])
        self.assertEqual("Tìm ứng dụng", self.catalog("xfce4-appfinder")["Application Finder"])
        self.assertEqual("Không tạo được tệp nén", self.catalog("thunar-archive-plugin")["Failed to create archive"])
        self.assertEqual("Quét tài liệu", self.catalog("simple-scan")["Document Scanner"])
        self.assertEqual("Màn hình chưa rõ tên", self.catalog("muffin")["Unknown Display"])
        self.assertEqual("Bỏ qua và tiếp tục", self.catalog("cinnamon")["Ignore and continue"])
        # Mint's catalog has this one without "with user sharing enabled", so "Share this folder" showed it in English.
        samba = ("Samba needs to be installed with user sharing enabled, appropriate firewall rules need to be added and your user "
                 "account needs to join the 'sambashare' group.")
        self.assertIn("cần cài Samba", self.catalog("nemo-extensions")[samba])
        # The question for the password on Xfce: Ubuntu's language pack has "Một ứng dụng là cố gắng thực hiện...".
        asked = self.catalog("polkit-gnome-1")["An application is attempting to perform an action that requires privileges. "
                                               "Authentication is required to perform this action."]
        self.assertTrue(asked.startswith("Một ứng dụng cần quyền quản trị"), asked)
        # Cinnamon's question before a shutdown says what the Control Center says, "Ngủ"; Mint's "Ngưng" stood beside
        # "Ngủ đông". After a wrong password, the words of Xfce's window, not Mint's "Xin lỗi, điều đó không hiệu quả…".
        self.assertEqual(("Ngủ", "Ngủ đông"), (self.catalog("cinnamon")["Suspend"], self.catalog("cinnamon")["Hibernate"]))
        self.assertEqual(self.catalog("polkit-gnome-1")["Your authentication attempt was unsuccessful. Please try again."],
                         self.catalog("cinnamon")["Sorry, that didn't work. Please try again."])

    def test_the_password_of_an_administrator_is_not_roots(self) -> None:
        """The window for the password on Xfce says "the super user" where the only administrator is another account, and
        asks for the password of that account below ("Mật khẩu cho" and its name)."""
        asked = self.catalog("polkit-gnome-1")["An application is attempting to perform an action that requires privileges. "
                                               "Authentication as the super user is required to perform this action."]
        self.assertIn("tài khoản quản trị", asked)
        self.assertNotIn("root", asked)

    def test_a_flatpak_apps_wish_is_asked_in_vietnamese(self) -> None:
        """Seen in English: "Allow Flameshot to Take Screenshots?", with Deny and Allow."""
        portal = self.catalog("xdg-desktop-portal")
        self.assertEqual("Cho Flameshot chụp màn hình?", portal["Allow %s to Take Screenshots?"] % "Flameshot")
        self.assertEqual(("Từ chối", "Cho phép"), (portal["Deny"], portal["Allow"]))
        # The English sends people to "the privacy settings", a page that neither edition has.
        for english, word in portal.items():
            self.assertNotRegex(word, "quyền riêng tư|cài đặt ứng dụng", english)
        self.assertIn("nhớ câu trả lời", portal["This permission can be changed at any time from the privacy settings"])
        self.assertIn("sẽ hỏi lại", portal["The ‘run in background’ permission can be changed at any time from the app settings"])

    def test_the_folders_of_a_new_account(self) -> None:
        folders = self.catalog("xdg-user-dirs")
        self.assertEqual({"Videos": "Video", "Public": "Công khai"}, {key: folders[key] for key in folders if key})

    def test_suspend_is_ngu_in_the_settings_and_at_login(self) -> None:
        """One word for one thing: the settings pages and the login screen say "Ngủ" for suspend, like the menus."""

        self.assertEqual("Cho máy ngủ khi không dùng trong", self.catalog("cinnamon")["Suspend when inactive for"])
        self.assertEqual("Ngủ", self.catalog("xfce4-power-manager")["Suspend"])
        self.assertEqual("Ngủ", self.catalog("slick-greeter")["Suspend"])
        for domain in ("cinnamon", "xfce4-power-manager", "slick-greeter"):
            for key, word in self.catalog(domain).items():
                with self.subTest(domain, text=key):
                    self.assertNotIn("ngưng khi", word.lower())
                    self.assertNotIn("tạm dừng", word.lower())

    def test_the_words_of_every_series_stay(self) -> None:
        # The package has one file per domain: without the joining, the words of po/ would be gone on resolute.
        joined = 0
        for path in sorted(WORDS.glob("*/*.po")):
            common = ROOT / "po" / path.parent.name / path.name
            if common.is_file():
                joined += 1
                own, both = messages(path), self.catalog(path.parent.name)
                for key, word in messages(common).items():
                    self.assertEqual(own.get(key, word), both.get(key), key)
        self.assertEqual(2, joined)

    def test_only_words_that_differ_from_the_english(self) -> None:
        paths = sorted(WORDS.glob("*/*.po"))
        self.assertEqual({f"usr/share/locale/vi_VN/LC_MESSAGES/{path.parent.name}.mo" for path in paths},
                         set(self.built))
        for path in paths:
            for key, word in messages(path).items():
                english = (key[0] if isinstance(key, tuple) else key).rpartition("\x04")[2]
                with self.subTest(path.parent.name, text=english):
                    self.assertNotIn(word, ("", english))
                    self.assertEqual("_" in english, "_" in word, "the underlined letter")
                    self.assertEqual(english.count("%"), word.count("%"))
                    self.assertEqual(word.strip() == word, english.strip() == english)

    def test_the_names_at_login_are_the_newer_series_alone(self) -> None:
        """The six entries are shared with 1.x, whose package must not change with them."""

        added = sorted(path for path in APPEND.rglob("*") if path.is_file())
        self.assertEqual(6, len(added))
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        for path in added:
            name = str(path.relative_to(APPEND))
            with self.subTest(name):
                shared, lines = (ROOT / name).read_text(encoding="utf-8"), path.read_text(encoding="utf-8")
                self.assertIn(f"\n{name} etc/xdg/autostart/\n", install)
                self.assertNotIn("[vi]", shared)
                self.assertEqual(["Name[vi]", "Comment[vi]"], [line.split("=")[0] for line in lines.splitlines()])
                # The lines go to the end: a line break before them, and no second group that would take them.
                self.assertTrue(shared.endswith("\n") and lines.endswith("\n"))
                self.assertEqual(1, sum(line.startswith("[") for line in shared.splitlines()))


if __name__ == "__main__":
    unittest.main()
