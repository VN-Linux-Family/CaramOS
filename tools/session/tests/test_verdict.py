"""What session_check.py calls a fault, on the facts of sessions: a good one of each edition, and those with one thing
wrong. The sessions themselves need a Linux Mint root file system (README.md)."""

from __future__ import annotations

import copy
import subprocess
import tempfile
import unittest
from pathlib import Path

import cinnamon
import session_check
import xfce

SCREEN = [1366, 768]
CINNAMON = {
    "ready": True,
    "running": True,
    "first_look": True,
    "desktop": {
        "version": "6.8.7",
        "screen": SCREEN,
        "panels": [[0, 720, 1366, 48, True]],
        "applets": [
            [cinnamon.MENU, [0, 720, 48, 48, True]], [cinnamon.TASKBAR, [560, 720, 200, 48, True]],
            ["calendar@cinnamon.org", [1250, 720, 90, 48, True]],
        ],
        "input_method": ["FcitxInputMethod", True],
    },
    "windows": [
        {"id": "nemo.desktop", "windows": 0, "box": [560, 720, 48, 48, True], "dot": None},
        {"id": "xterm.desktop", "windows": 1, "box": [608, 720, 48, 48, True], "dot": [630, 765, 3, 3, True]},
    ],
    "menu": {"open": True, "box": [-48, 63, 736, 697, True], "labels": [f"program {number}" for number in range(20)]},
}
XFCE = {
    "ready": True,
    "running": True,
    "first_look": True,
    "screen": SCREEN,
    "panel": [["xfce4-panel", 0, 720, 48, 48], ["xfce4-panel", 540, 720, 240, 48]],
    "panel_with_a_window": [["xfce4-panel", 0, 720, 48, 48], ["xfce4-panel", 520, 720, 288, 48]],
    "inside": list(xfce.INSIDE),
    "wallpaper": [[190, 200, 190], [191, 200, 188]],
    "blank": [900],
    "menu": ["CaramOS launcher", 8, 160, 640, 540],
}
NOT_LAID_OUT = None


def changed(facts: dict, *path: str | int, to: object) -> dict:
    facts = copy.deepcopy(facts)
    place = facts
    for key in path[:-1]:
        place = place[key]
    place[path[-1]] = to
    return facts


class CinnamonTests(unittest.TestCase):
    def faults(self, facts: dict, log: str = "") -> list[str]:
        return session_check.verdict("cinnamon", facts, log)

    def test_a_good_session(self) -> None:
        log = ("Gjs-Message: JS LOG: [LookingGlass/error] LoginManager: Failed to connect to logind: Error\n"
               "Gjs-Message: JS LOG: [LookingGlass/error] Cinnamon Software Rendering mode enabled\n")
        self.assertEqual(self.faults(CINNAMON, log), [])

    def test_an_error_is_never_dropped_unseen(self) -> None:
        """The lock screen is a default of CaramOS's: its errors count, also one that names logind. What a container
        cannot have is no fault, and is printed."""
        error = "Gjs-Message: JS LOG: [LookingGlass/error] "
        faults = [error + "ScreenShield: TypeError: this._lock is null", error + "ScreenShield: no answer from logind",
                  error + "BackgroundManager: cinnamon-background-daemon has no such method"]
        expected = [error + "LoginManager: Failed to connect to logind: Error",
                    error + "LoginManager: Automatic unlocking from greeter will not work",
                    error + "Cinnamon Software Rendering mode enabled"]
        log = "\n".join([*faults, *expected, *expected, "cinnamon-background-daemon-Message: Starting up"])
        found = self.faults(CINNAMON, log)
        self.assertEqual([line.removeprefix("Cinnamon's log: ") for line in found], faults)
        self.assertEqual(cinnamon.expected(log), expected)

    def test_the_first_run_of_the_trial(self) -> None:
        """An error while the panel was laid out: every applet is loaded, nothing has a place."""
        facts = changed(CINNAMON, "desktop", "panels", to=[NOT_LAID_OUT])
        facts["desktop"]["applets"] = [[uuid, NOT_LAID_OUT] for uuid, _ in CINNAMON["desktop"]["applets"]]
        facts["windows"] = [dict(group, box=NOT_LAID_OUT, dot=NOT_LAID_OUT) for group in CINNAMON["windows"]]
        found = "\n".join(self.faults(facts, "JS ERROR: ReferenceError: vertical is not defined"))
        for text in ("no panel on the screen", "Start menu's button", "taskbar", "clock", "no button in the taskbar",
                     "vertical is not defined"):
            self.assertIn(text, found)

    def test_one_thing_wrong(self) -> None:
        cases = {
            "the desktop ended by itself": changed(CINNAMON, "running", to=False),
            "not ready in time": changed(CINNAMON, "ready", to=False),
            "no panel": changed(CINNAMON, "desktop", "panels", to=[]),
            "Start menu's button": changed(CINNAMON, "desktop", "applets", 0, to=["another@applet", [0, 0, 9, 9, True]]),
            "taskbar (grouped": changed(CINNAMON, "desktop", "applets", 1, 1, 4, to=False),
            "clock": changed(CINNAMON, "desktop", "applets", 2, 1, 2, to=0),
            "no button in the taskbar": changed(CINNAMON, "windows", 1, "windows", to=0),
            "has no dot": changed(CINNAMON, "windows", 1, "dot", to=None),
            "Start menu does not open": changed(CINNAMON, "menu", "labels", to=["Tìm"]),
            "hidden-password": changed(CINNAMON, "desktop", "input_method", 1, to=False),
        }
        for text, facts in cases.items():
            with self.subTest(text):
                found = self.faults(facts)
                self.assertEqual(len(found), 1, found)
                self.assertIn(text, found[0])

    def test_no_answer(self) -> None:
        found = self.faults({"ready": False, "running": True, "first_look": True, "error": "ValueError: Cinnamon does not answer"})
        self.assertEqual(len(found), 2, found)


class XfceTests(unittest.TestCase):
    def faults(self, facts: dict, log: str = "") -> list[str]:
        return session_check.verdict("xfce", facts, log)

    def test_a_good_session(self) -> None:
        self.assertEqual(self.faults(XFCE), [])

    def test_one_thing_wrong(self) -> None:
        cases = {
            "no panel": changed(XFCE, "panel", to=[]),
            "libdocklike.so does not run inside": changed(XFCE, "inside", 1, to="x"),
            "no button in the taskbar": changed(XFCE, "panel_with_a_window", to=XFCE["panel"]),
            "Start menu does not open": changed(XFCE, "menu", to=None),
            "libcaramos-launcher.so does not run inside": changed(XFCE, "inside", 0, to="libwhiskermenu.so"),
            "did not set CaramOS's look": changed(XFCE, "first_look", to=False),
            "the wallpaper is not": changed(XFCE, "wallpaper", 0, to=[]),
            "the wallpaper": changed(XFCE, "wallpaper", 1, to=[30, 60, 40]),
            "goes dark after [600]": changed(XFCE, "blank", to=[600]),
        }
        for text, facts in cases.items():
            with self.subTest(text):
                found = self.faults(facts)
                self.assertEqual(len(found), 1, found)
                self.assertIn(text, found[0])

    def test_the_windows_of_xwininfo(self) -> None:
        tree = ('        0xc0001d "xfce4-panel": ("xfce4-panel" "Xfce4-panel")  292x48+0+0  +537+720\n'
                '        0xc00004 (has no name): ()  1x1+-1+-1  +-1+-1\n'
                '        0xc00003 "xfce4-panel": ("xfce4-panel" "Xfce4-panel")  10x10+0+0  +0+720\n'
                '        0x1000063 "Desktop": ("xfdesktop" "Xfdesktop")  1366x768+0+0  +0+0\n')
        self.assertEqual(xfce.windows(tree, "Xfce4-panel"), [["xfce4-panel", 537, 720, 292, 48]])
        self.assertEqual(xfce.windows(tree, "Xfce4-panel", lambda window: window != "0xc0001d"), [])


class PackagesTests(unittest.TestCase):
    def test_the_last_folder_counts(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            old, new = Path(folder, "old"), Path(folder, "new")
            for place, names in ((old, ("a_9_all.deb", "b_1_all.deb")), (new, ("a_1_all.deb",))):
                place.mkdir()
                for name in names:
                    (place / name).touch()
            self.assertEqual(set(session_check.chosen([old, new])), {new / "a_1_all.deb", old / "b_1_all.deb"})
            with self.assertRaisesRegex(session_check.CheckError, "no .deb"):
                session_check.chosen([Path(folder)])

    def test_the_stand_in_runs_the_program(self) -> None:
        tool = session_check.HERE / "bwrap-stand-in.sh"
        done = subprocess.run(
            [tool, "--ro-bind", "/usr", "/usr", "--unshare-all", "--clearenv", "--setenv", "NAME", "a b", "--dev", "/dev",
             "--chdir", "/", "--", "sh", "-c", 'echo "$NAME $PWD $1"', "sh", "--dev"],
            capture_output=True, text=True, check=False)
        self.assertEqual((done.returncode, done.stdout), (0, "a b / --dev\n"), done.stderr)


if __name__ == "__main__":
    unittest.main()
