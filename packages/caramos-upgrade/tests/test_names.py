"""names.py: a person reads the names of the menu, not those of packages and files."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from caramos_upgrade import names


class NameTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-names-")))

    def write(self, path: str, text: str) -> str:
        file = self.root / path.lstrip("/")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        return path

    def package(self, name: str, entries: dict[str, str], architecture: str = "") -> None:
        paths = [self.write(f"/usr/share/applications/{entry}.desktop", f"[Desktop Entry]\nType=Application\n{text}\n")
                 for entry, text in entries.items()]
        self.write(f"/var/lib/dpkg/info/{name}{architecture}.list", "\n".join(["/.", "/usr", *paths]) + "\n")

    def catalogue(self, domain: str, folder: str, text: str) -> None:
        source = self.root / "x.po"
        source.write_text(f'msgid ""\nmsgstr "Content-Type: text/plain; charset=UTF-8\\n"\n\n{text}\n', encoding="utf-8")
        place = self.root / folder / "vi/LC_MESSAGES"
        place.mkdir(parents=True, exist_ok=True)
        subprocess.run(["msgfmt", "-o", str(place / f"{domain}.mo"), str(source)], check=True)

    def known(self, *words: str, edition: str = "cinnamon") -> dict[str, dict]:
        return names.known(self.root, edition, words)

    def test_a_package_has_the_name_of_its_menu_entry(self) -> None:
        self.package("baobab", {"org.gnome.baobab": "Name=Disk Usage\nName[vi]=Dung lượng đĩa"}, ":amd64")
        self.assertEqual(self.known("baobab"), {"baobab": {"vi": "Dung lượng đĩa", "en": "Disk Usage", "new": False}})

    def test_ubuntu_keeps_the_translation_elsewhere(self) -> None:
        self.catalogue("gnome-calendar", "usr/share/locale-langpack", 'msgid "Calendar"\nmsgstr "Lịch"')
        self.package("gnome-calendar", {"org.gnome.Calendar": "Name=Calendar\nX-Ubuntu-Gettext-Domain=gnome-calendar"})
        self.assertEqual(self.known("gnome-calendar")["gnome-calendar"]["vi"], "Lịch")
        self.assertEqual(self.known("org.gnome.Calendar.desktop")["org.gnome.Calendar.desktop"]["vi"], "Lịch")

    def test_a_name_that_the_catalogues_do_not_have(self) -> None:
        """Seen on two computers: "System Monitor" in the middle of a Vietnamese list, and "Thiết bị cuối" for the terminal."""
        self.package("gnome-system-monitor", {"org.gnome.SystemMonitor": "Name=System Monitor"})
        self.package("gnome-terminal", {"org.gnome.Terminal": "Name=Terminal\nName[vi]=Thiết bị cuối"})
        self.package("other-terminal", {"other": "Name=Terminal\nName[vi]=Trình dòng lệnh"})
        found = self.known("gnome-system-monitor", "gnome-terminal", "other-terminal")
        self.assertEqual([one["vi"] for one in found.values()], ["Theo dõi hệ thống", "Cửa sổ dòng lệnh", "Trình dòng lệnh"])
        self.assertEqual(found["gnome-terminal"]["en"], "Terminal")

    def test_no_translation(self) -> None:
        self.package("a", {"a": "Name=Alpha\nX-Ubuntu-Gettext-Domain=../../../etc/a"})
        self.assertEqual(self.known("a")["a"]["vi"], "Alpha")

    def test_what_nobody_sees_in_the_menu_has_no_name(self) -> None:
        self.package("hidden", {"hidden": "Name=Hidden\nNoDisplay=true"})
        self.package("other", {"other": "Name=Other\nOnlyShowIn=XFCE;"})
        self.package("damaged", {"damaged": "[[["})
        self.package("library", {})
        self.assertEqual(self.known("hidden", "other", "damaged", "library", "not-here", "../../etc/passwd"), {})
        self.assertEqual(self.known("other", edition="xfce")["other"]["en"], "Other")

    def test_what_a_person_has_pinned_has_a_name_also_when_it_is_hidden(self) -> None:
        self.package("hidden", {"hidden": "Name=Hidden\nNoDisplay=true"})
        self.assertEqual(self.known("hidden.desktop")["hidden.desktop"]["en"], "Hidden")

    def test_cinnamon_shows_what_is_for_gnome(self) -> None:
        self.package("gnome-terminal", {"org.gnome.Terminal": "Name=Terminal\nOnlyShowIn=GNOME;Unity;"})
        self.assertIn("gnome-terminal", self.known("gnome-terminal"))
        self.assertEqual(self.known("gnome-terminal", edition="xfce"), {})

    def test_the_main_entry_of_several(self) -> None:
        self.package("gnome-terminal", {"org.gnome.Terminal.Preferences": "Name=Preferences", "org.gnome.Terminal": "Name=Terminal"})
        self.assertEqual(self.known("gnome-terminal")["gnome-terminal"]["en"], "Terminal")

    def test_what_has_a_successor(self) -> None:
        """Mint brings another terminal on Cinnamon. Xfce keeps its own, and there gnome-terminal has none."""
        self.package("gnome-terminal", {"org.gnome.Terminal": "Name=Terminal"})
        self.package("gnome-calendar", {"org.gnome.Calendar": "Name=Calendar"})
        for edition, terminal in (("cinnamon", True), ("xfce", False)):
            found = self.known("gnome-terminal", "org.gnome.Terminal.desktop", "gnome-calendar", edition=edition)
            self.assertEqual([one["new"] for one in found.values()], [terminal, terminal, True])

    def test_parts_of_the_desktops(self) -> None:
        self.write("/usr/share/cinnamon/applets/weather@x/metadata.json", '{"name": "Weather"}')
        self.write("/usr/share/cinnamon/desklets/broken@x/metadata.json", "{")
        self.write("/usr/share/xfce4/panel/plugins/whiskermenu.desktop", "[Xfce Panel]\nName=Whisker Menu\n")
        self.write("/usr/share/xsessions/cinnamon2d.desktop", "[Desktop Entry]\nName=Cinnamon (Software)\n")
        found = self.known("weather@x", "broken@x", "whiskermenu", "cinnamon2d")
        self.assertEqual({word: one["en"] for word, one in found.items()},
                         {"weather@x": "Weather", "whiskermenu": "Whisker Menu", "cinnamon2d": "Cinnamon (Software)"})

    def test_a_name_makes_no_line(self) -> None:
        self.package("a", {"a": "Name=A\x1b[2J\u202eb"})
        self.assertNotRegex(self.known("a")["a"]["en"], "[\x1b\u202e]")


if __name__ == "__main__":
    unittest.main()
