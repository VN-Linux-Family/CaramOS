"""What a login starts of CaramOS while the desktop is being drawn. xfce4-session starts every entry of
/etc/xdg/autostart at once: it does not know X-GNOME-Autostart-Delay, which cinnamon-session keeps. So the entries that
can wait go through caramos-autostart-later, and caramos-lab-login starts Python only where there is a computer lab."""

from __future__ import annotations

import configparser
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
AUTOSTART = ROOT / "etc/xdg/autostart"
LATER = ROOT / "usr/share/caramos-ota/login/caramos-autostart-later"
LAB_LOGIN = ROOT / "usr/share/caramos-ota/lab/caramos-lab-login"


def entry(name: str) -> configparser.SectionProxy:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read(AUTOSTART / name, encoding="utf-8")
    return parser["Desktop Entry"]


class LoginCase(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.started = self.folder / "started"
        self.program = self.folder / "program"
        self.program.write_text(f'#!/bin/sh\nprintf "%s|" "$@" >> "{self.started}"\nexit 7\n', encoding="utf-8")
        self.program.chmod(0o755)

    def what_started(self) -> str | None:
        return self.started.read_text(encoding="utf-8") if self.started.exists() else None


class LaterTests(LoginCase):
    def run_later(self, desktop: str, seconds: str = "1") -> tuple[int, float]:
        begin = time.monotonic()
        done = subprocess.run([LATER, seconds, self.program, "--autostart", "two words"], timeout=30,
                              env={"PATH": "/usr/bin:/bin", "XDG_CURRENT_DESKTOP": desktop})
        return done.returncode, time.monotonic() - begin

    def test_xfce_waits_then_starts_the_program_as_it_was_asked(self) -> None:
        status, seconds = self.run_later("XFCE")
        self.assertEqual("--autostart|two words|", self.what_started())
        self.assertEqual(7, status)
        self.assertGreaterEqual(seconds, 1)

    def test_cinnamon_has_waited_already(self) -> None:
        status, seconds = self.run_later("X-Cinnamon", "20")
        self.assertEqual("--autostart|two words|", self.what_started())
        self.assertEqual(7, status)
        self.assertLess(seconds, 10)

    def test_nothing_starts_after_the_session_ended(self) -> None:
        # The shell stands for xfce4-session: it starts the entry and is gone before the time is up. The time is up when
        # this test says so: the entry's `sleep` is a stand-in.
        waits, up = self.folder / "waits", self.folder / "up"
        (self.folder / "bin").mkdir()
        sleep = self.folder / "bin/sleep"
        sleep.write_text(f'#!/bin/sh\n: > "{waits}"\nuntil [ -e "{up}" ]; do /usr/bin/sleep 0.02; done\n', encoding="utf-8")
        sleep.chmod(0o755)
        self.addCleanup(up.touch)
        with subprocess.Popen(["sh", "-c", '"$0" 1 "$1" & until [ -e "$2" ]; do /usr/bin/sleep 0.02; done; exit 0',
                               str(LATER), str(self.program), str(waits)], stdout=subprocess.PIPE,
                              env={"PATH": f"{sleep.parent}:/usr/bin:/bin", "XDG_CURRENT_DESKTOP": "XFCE"}) as session:
            self.assertEqual(0, session.wait(60))
            self.assertIsNone(self.what_started())
            up.touch()
            session.stdout.read()  # ends when the entry has ended too
        self.assertIsNone(self.what_started())

    def test_the_entries_wait_as_long_on_xfce_as_on_cinnamon(self) -> None:
        for name, program in (("caramos-ota-notifier.desktop", "/usr/bin/caramos-ota-notifier --autostart"),
                              ("caramos-driver-check.desktop", "/usr/bin/caramos-driver-check --autostart")):
            with self.subTest(name=name):
                item = entry(name)
                self.assertEqual(f"/{LATER.relative_to(ROOT)} {item['X-GNOME-Autostart-Delay']} {program}", item["Exec"])
                if shutil.which("desktop-file-validate"):
                    subprocess.run(["desktop-file-validate", str(AUTOSTART / name)], check=True)
        self.assertTrue(LATER.stat().st_mode & 0o111)
        self.assertIn("usr/share/caramos-ota/login usr/share/caramos-ota/\n",
                      (ROOT / "debian/install").read_text(encoding="utf-8"))


class LabTests(LoginCase):
    def login(self, **environ: str) -> None:
        """caramos-lab-login of this computer: its state and its program lie in the test's folder."""
        script = self.folder / "caramos-lab-login"
        text = LAB_LOGIN.read_text(encoding="utf-8")
        for real, here in (("/var/lib/caramos-ota/lab/state.json", self.folder / "state.json"),
                           ("/usr/bin/caramos-lab", self.program)):
            self.assertIn(real, text)
            text = text.replace(real, str(here))
        script.write_text(text, encoding="utf-8")
        done = subprocess.run(["sh", script], env={"PATH": "/usr/bin:/bin", "HOME": str(self.folder / "home"), **environ},
                              capture_output=True, text=True, timeout=30)
        self.assertEqual("", done.stderr)

    def test_a_computer_outside_a_lab_starts_nothing(self) -> None:
        self.login()
        self.assertIsNone(self.what_started())

    def test_a_computer_of_a_lab(self) -> None:
        (self.folder / "state.json").write_text('{"role": "student"}', encoding="utf-8")
        self.login()
        self.assertEqual("--session|", self.what_started())

    def test_an_account_that_gets_its_settings_back(self) -> None:
        """The computer left the lab: awake.restore() finds what the account had in its own state folder."""
        for environ, folder in (({}, "home/.local/state"), ({"XDG_STATE_HOME": str(self.folder / "state")}, "state")):
            with self.subTest(folder=folder):
                self.started.unlink(missing_ok=True)
                kept = self.folder / folder / "caramos-lab/desktop-settings.json"
                kept.parent.mkdir(parents=True)
                kept.write_text("{}", encoding="utf-8")
                self.login(**environ)
                self.assertEqual("--session|", self.what_started())
                kept.unlink()

    def test_it_looks_where_the_program_looks(self) -> None:
        import sys

        sys.path.insert(0, str(ROOT / "usr/share/caramos-ota/lab"))
        write, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            from caramos_lab import awake, system
        finally:
            sys.dont_write_bytecode = write
            sys.path.remove(str(ROOT / "usr/share/caramos-ota/lab"))
        text = LAB_LOGIN.read_text(encoding="utf-8")
        self.assertIn(str(system.STATE_FILE), text)
        self.assertIn(awake.STATE_NAME, text)
        self.assertEqual(f"/{LAB_LOGIN.relative_to(ROOT)}", entry("caramos-lab-session.desktop")["Exec"])
        self.assertTrue(os.access(LAB_LOGIN, os.X_OK))


if __name__ == "__main__":
    unittest.main()
