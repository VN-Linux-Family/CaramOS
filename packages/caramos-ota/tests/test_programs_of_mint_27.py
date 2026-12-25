"""Where CaramOS Looks and the Control Center name a program of Linux Mint 22 that Mint 27 has another one for."""

from __future__ import annotations

import ast
import re
import tempfile
import unittest
from pathlib import Path

SHARE = Path(__file__).resolve().parents[1] / "usr/share/caramos-ota"
# caramos-desktop beside this package, in the repository; the source package has only caramos-ota.
DESKTOP = Path(__file__).resolve().parents[2] / "caramos-desktop"
MINT27 = DESKTOP / "tests/data/mint-27"
MENU = DESKTOP / "series/resolute/vendor/spices/patches/Cinnamenu@json/20-programs-of-mint-27.patch"
CALENDARS = ["org.gnome.Calendar.desktop", "org.x.clockenstein.Calendar.desktop"]


def constant(name: str) -> tuple[str, ...]:
    tree = ast.parse((SHARE / "customize/engine.py").read_text(encoding="utf-8"))
    return next(ast.literal_eval(node.value) for node in tree.body
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == name)


class ProgramsOfMint27Tests(unittest.TestCase):
    def test_the_pins_of_the_launcher(self) -> None:
        """The first one that the computer has is pinned: on Mint 22 the pins are what they were."""
        pins = [pin.split("|") for pin in constant("LAUNCHER_PINS")]
        self.assertIn(CALENDARS, pins)
        [screenshot] = [pin for pin in pins if "org.gnome.Screenshot.desktop" in pin]
        self.assertEqual((screenshot[0], screenshot[-1]), ("org.gnome.Screenshot.desktop", "cinnamon-screenshot.desktop"))

    def test_the_pins_of_windows_11(self) -> None:
        text = (SHARE / "customize/winstart.js").read_text(encoding="utf-8")
        pins = re.findall(r"'([^']+\.desktop)'", text.partition("const PINS = [")[2].partition("];")[0])
        self.assertEqual([pin.split("|")[0] for pin in constant("WIN11_PINS")], pins)
        self.assertEqual(pins[pins.index(CALENDARS[0]):][:2], CALENDARS)

    def test_the_screenshot_of_the_control_center(self) -> None:
        text = (SHARE / "applets/caramos-control-center@caramos/applet.js").read_text(encoding="utf-8")
        line = re.sub(r"\s+", " ", text.partition("        screenshot: ")[2].partition(",\n")[0])
        # What Super+Shift+S runs comes first (caramos-settings-common, which also knows Flameshot from Flathub).
        self.assertEqual(line, "commandExists('caramos-screenshot-area') ? 'caramos-screenshot-area' : "
                               "commandExists('flameshot') ? 'flameshot gui' : commandExists('gnome-screenshot') ? "
                               "'gnome-screenshot -i' : 'cinnamon-screenshot --interactive'")

    def test_an_account_from_1x_gets_the_new_programs(self) -> None:
        """Each program of 22.3 that Mint 27 dropped (tools/build/dropped-packages.tsv) has its successor, and the pins kept
        from before the first look (orig) go through the same table, as "CaramOS cổ điển" gives them back."""
        newer = constant("NEWER_PROGRAMS")
        for old in ("org.gnome.Terminal.desktop", "org.gnome.Calendar.desktop", "org.gnome.SystemMonitor.desktop",
                    "org.gnome.Screenshot.desktop", "org.gnome.FileRoller.desktop"):
            self.assertIn(old, newer)
        text = (SHARE / "customize/engine.py").read_text(encoding="utf-8")
        self.assertIn('look["pins"] = own_programs(pins) or own_programs(orig["pins"]) or orig["pins"]', text)

    @unittest.skipUnless(MINT27.is_dir(), "caramos-desktop is not in the source package")
    def test_mint_27_has_each_new_program(self) -> None:
        """The successors are programs that Mint 27 really has (caramos-desktop's copy of its files)."""
        for new in constant("NEWER_PROGRAMS").values():
            self.assertTrue(list(MINT27.glob(f"*/usr/share/applications/{new}")), new)

    def test_a_dock_of_xfce_gets_the_new_programs(self) -> None:
        """What the account had in its dock on 1.x is not simply gone: the Calendar's place has the new one."""
        tree = ast.parse((SHARE / "customize/engine.py").read_text(encoding="utf-8"))
        wanted = [node for node in tree.body
                  if isinstance(node, ast.FunctionDef) and node.name in ("own_programs", "xfce_pins")
                  or isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in ("XFCE_PINS", "NEWER_PROGRAMS")]
        with tempfile.TemporaryDirectory() as folder:
            names = {"APP_DIRS": (Path(folder),)}
            exec(compile(ast.Module(wanted, []), "engine.py", "exec"), names)  # noqa: S102 - our own file
            pins = ["org.gnome.Calendar.desktop", "org.gnome.Terminal.desktop", "firefox.desktop"]
            for name in ("firefox.desktop", "xfce4-terminal.desktop", "org.x.clockenstein.Calendar.desktop"):
                (Path(folder) / name).touch()
            self.assertEqual(names["xfce_pins"](pins),
                             ["org.x.clockenstein.Calendar.desktop", "xfce4-terminal.desktop", "firefox.desktop"])
            (Path(folder) / "org.gnome.Calendar.desktop").touch()     # CaramOS 1.x
            self.assertEqual(names["xfce_pins"](pins)[0], "org.gnome.Calendar.desktop")

    @unittest.skipUnless(MENU.is_file(), "caramos-desktop is not in the source package")
    def test_the_words_typed_in_start_find_the_programs_of_mint_27(self) -> None:
        """What people type ("đổi mật khẩu", "máy chiếu") finds Mint 27's own page for it, in CaramOS Looks' menus and in
        the Start menu of CaramOS 2.x (the resolute patch of Cinnamenu's copy of the same table)."""
        successors = {"cinnamon-settings-users.desktop": "mintsysadm-settings-user.desktop",
                      "cinnamon-display-panel.desktop": "cinnamon-settings-display.desktop"}
        rows = dict(re.findall(r"^    '([^']+\.desktop)': '([^']*)',", (SHARE / "customize/caramosSearch.js").read_text(
            encoding="utf-8"), re.M))
        menu = MENU.read_text(encoding="utf-8")
        for old, new in successors.items():
            self.assertEqual(rows.get(new), rows[old], new)
            self.assertIn(f"+    '{new}': '{rows[old]}',", menu)


if __name__ == "__main__":
    unittest.main()
