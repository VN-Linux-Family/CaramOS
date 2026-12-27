"""Super+Shift+S: which program takes a part of the screen, and the accounts on Xfce that have the shortcut of before."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_user_steps import UID, USER, RunnerCase

PACKAGE_DIR = Path(__file__).resolve().parents[1]
PAYLOAD = PACKAGE_DIR / "payload"
PROGRAM = PAYLOAD / "caramos-settings-common/usr/bin/caramos-screenshot-area"
STEP = PAYLOAD / "caramos-settings-common/usr/share/caramos/user-steps/0003-xfce-screenshot-area.py"
AGAIN = STEP.with_name("0004-xfce-screenshot-area-again.py")
KEYS = STEP.with_name("0006-all-flameshot-keys.py")
XFCE = PAYLOAD / ("caramos-settings-xfce/usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/"
                  "xfce4-keyboard-shortcuts.xml")


class ProgramTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="screenshot-area-")
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def started(self, *programs: str, flathub: bool = False) -> str:
        """What the shortcut starts where only these programs are."""
        base = Path(tempfile.mkdtemp(dir=self.tmp))
        (base / "bin").mkdir()
        for name in programs:
            path = base / "bin" / name
            path.write_text(f'#!/bin/sh\necho {name} "$@"\n', encoding="utf-8")
            path.chmod(0o755)
        if flathub:
            (base / "data/flatpak/app/org.flameshot.Flameshot/current").mkdir(parents=True)
        done = subprocess.run(["/bin/sh", PROGRAM], capture_output=True, text=True, check=True,
                              env={"HOME": str(base), "XDG_DATA_HOME": str(base / "data"), "PATH": str(base / "bin")})
        return done.stdout.strip()

    def test_flameshot_from_ubuntu_first(self) -> None:
        self.assertEqual(self.started("flameshot", "flatpak", "gnome-screenshot", flathub=True), "flameshot gui")

    def test_flameshot_from_flathub(self) -> None:
        self.assertEqual(self.started("flatpak", "gnome-screenshot", flathub=True),
                         "flatpak run org.flameshot.Flameshot gui")

    def test_flathub_flameshot_gets_the_settings_of_caramos_once(self) -> None:
        """The sandbox does not see /etc/xdg: Esc told "Screenshot aborted." in English there."""
        defaults = PACKAGE_DIR.parent / "caramos-ota/etc/xdg/flameshot/flameshot.ini"
        base = self.tmp / "account"
        (base / "bin").mkdir(parents=True)
        (base / "data/flatpak/app/org.flameshot.Flameshot/current").mkdir(parents=True)
        for name in ("mkdir", "cat"):
            (base / "bin" / name).symlink_to(shutil.which(name))
        flatpak = base / "bin/flatpak"
        flatpak.write_text('#!/bin/sh\necho flatpak "$@"\n', encoding="utf-8")
        flatpak.chmod(0o755)
        settings = base / ".var/app/org.flameshot.Flameshot/config/flameshot/flameshot.ini"

        def press(source: Path) -> None:
            done = subprocess.run(["/bin/sh", PROGRAM], capture_output=True, text=True, check=True,
                                  env={"HOME": str(base), "XDG_DATA_HOME": str(base / "data"), "PATH": str(base / "bin"),
                                       "CARAMOS_FLAMESHOT_DEFAULTS": str(source)})
            self.assertEqual(done.stdout.strip(), "flatpak run org.flameshot.Flameshot gui")

        press(base / "no-such-file")
        self.assertFalse(settings.exists())
        press(defaults)
        self.assertEqual(settings.read_text(encoding="utf-8"), defaults.read_text(encoding="utf-8"))
        settings.write_text("[General]\nshowAbortNotification=true\n", encoding="utf-8")
        press(defaults)  # what the person chose stays
        self.assertIn("showAbortNotification=true", settings.read_text(encoding="utf-8"))

    @unittest.skipIf(Path("/var/lib/flatpak/app/org.flameshot.Flameshot").exists(), "Flameshot from Flathub is here")
    def test_without_flameshot(self) -> None:
        self.assertEqual(self.started("flatpak", "gnome-screenshot", "xfce4-screenshooter"),
                         "gnome-screenshot --area --interactive")
        self.assertEqual(self.started("cinnamon-screenshot", "xfce4-screenshooter"), "cinnamon-screenshot -a")
        self.assertEqual(self.started("xfce4-screenshooter"), "xfce4-screenshooter --region")


class XfceAccountTests(RunnerCase):
    SHORTCUT = "&lt;Shift&gt;&lt;Super&gt;s"
    now = re.escape(f'name="{SHORTCUT}" type="string" value="{PROGRAM.name}"')

    def setUp(self) -> None:
        super().setUp()
        for step in (STEP, AGAIN):
            shutil.copy2(step, self.steps / step.name)
        table = self.root / "usr/share/caramos/adoption/old-defaults.json"
        table.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PACKAGE_DIR / "data/old-defaults.json", table)
        self.write_accounts(baseline={"cinnamon": 0, "xfce": 0},
                            listed={str(UID): {"user": USER, "mode": "handover"}})
        self.handover_done()

    def after_login(self, command: str, *, log: str = "", copied: bool = True) -> str:
        """`command`: "" for an account that has none there. `log`: a line of an earlier login."""
        shortcut = f'<property name="{self.SHORTCUT}" type="string" value="{command}"/>' if command else ""
        copy = '<property name="override" type="bool" value="true"/>' if copied else ""
        self.stamp_path.parent.mkdir(parents=True, exist_ok=True)
        (self.stamp_path.parent / "user-steps.log").write_text(log, encoding="utf-8")
        text = ('<channel name="xfce4-keyboard-shortcuts" version="1.0"><property name="commands" type="empty">'
                '<property name="custom" type="empty">'
                f'{copy}{shortcut}</property></property></channel>')
        path = self.home_file(".config/xfce4/xfconf/xfce-perchannel-xml/xfce4-keyboard-shortcuts.xml", text)
        self.stamp_path.unlink(missing_ok=True)
        self.login("xfce")
        return path.read_text(encoding="utf-8")

    def test_only_the_command_of_before_is_changed(self) -> None:
        """Xfce runs nothing for a shortcut that the account's own copy does not have, so the new command has to be there."""
        self.assertRegex(self.after_login("flameshot gui"), self.now)
        self.assertIn('value="lab-screenshot"', self.after_login("lab-screenshot"))

    def test_an_account_that_lost_it(self) -> None:
        """The first form of the step took the command away and left a line. Without the line the person did it."""
        line = "x follow: reset xfconf xfce4-keyboard-shortcuts /commands/custom/<Shift><Super>s\n"
        self.assertRegex(self.after_login("", log=line), self.now)
        self.assertNotIn(self.SHORTCUT, self.after_login(""))
        self.assertNotIn(self.SHORTCUT, self.after_login("", log=line, copied=False))
        self.assertIn('value="mine"', self.after_login("mine", log=line))

    def test_the_default_that_shows_then(self) -> None:
        text = XFCE.read_text(encoding="utf-8")
        values = re.findall(rf'name="{re.escape(self.SHORTCUT)}" type="string" value="([^"]*)"', text)
        self.assertEqual(set(values), {PROGRAM.name})


class FlameshotKeysTests(RunnerCase):
    """Flameshot 13.3 of Ubuntu 26.04 refuses a settings file with a key that it does not know, and takes no picture until the
    person has dealt with an English window. Two keys of 12.1 are such (`flameshot config --check` of 13.3 on both)."""

    FILE = ".config/flameshot/flameshot.ini"

    def setUp(self) -> None:
        super().setUp()
        shutil.copy2(KEYS, self.steps / KEYS.name)
        self.write_accounts(baseline={"cinnamon": 0, "xfce": 0}, listed={str(UID): {"user": USER, "mode": "handover"}})
        self.handover_done()

    def after_login(self, text: str) -> str:
        path = self.home_file(self.FILE, text)
        self.stamp_path.unlink(missing_ok=True)
        self.login("cinnamon")
        return path.read_text(encoding="utf-8")

    def test_the_keys_that_are_gone(self) -> None:
        self.assertEqual(
            self.after_login("[General]\ncopyAndCloseAfterUpload=false\nsavePath=/home/an/\\x1ea2nh\n\n"
                             "[Shortcuts]\nTYPE_COPY=Ctrl+C\nTYPE_SELECTIONINDICATOR=S\n"),
            "[General]\ncopyURLAfterUpload=false\nsavePath=/home/an/\\x1ea2nh\n\n[Shortcuts]\nTYPE_COPY=Ctrl+C\n")

    def test_the_new_key_wins(self) -> None:
        self.assertEqual(self.after_login("[General]\ncopyAndCloseAfterUpload=false\ncopyURLAfterUpload=true\n"),
                         "[General]\ncopyURLAfterUpload=true\n")

    def test_nothing_to_do(self) -> None:
        text = "[General]\nshowHelp=false"
        self.assertEqual(self.after_login(text), text)
        path = self.home / self.FILE
        path.unlink()
        self.stamp_path.unlink(missing_ok=True)
        self.login("cinnamon")
        self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
