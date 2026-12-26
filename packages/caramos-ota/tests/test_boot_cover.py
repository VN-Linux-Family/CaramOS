"""The boot animation from Xorg's start to the drawn desktop: usr/lib/caramos-ota/boot-cover and boot-cover-start."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).parents[1]
COVER = ROOT / "usr/lib/caramos-ota/boot-cover"
START = ROOT / "usr/lib/caramos-ota/boot-cover-start"
FRAMES = ROOT / "usr/share/caramos-ota/boot-cover.z"
CONF = ROOT / "usr/share/lightdm/lightdm.conf.d/60-caramos-boot-cover.conf"
LIVE_ONLY = ROOT / "usr/lib/systemd/system/casper-md5check.service.d/caramos-live-only.conf"


def load():
    loader = importlib.machinery.SourceFileLoader("boot_cover_test", str(COVER))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


cover = load()
DESKTOP, DOCK = "_NET_WM_WINDOW_TYPE_DESKTOP", "_NET_WM_WINDOW_TYPE_DOCK"


class CoverTests(unittest.TestCase):
    def test_the_frames_are_the_boot_screens(self):
        raw = zlib.decompress(FRAMES.read_bytes())
        frames = len(list((ROOT / "usr/share/plymouth/themes/caramos-khe").glob("throbber-*.png")))
        self.assertEqual(len(raw), frames * cover.SIZE * cover.SIZE * 4)
        self.assertEqual(raw[:3], b"\0\0\0")  # on black, as Plymouth's ground

    def test_the_desktop_is_there_with_its_window_and_on_xfce_the_taskbar(self):
        self.assertTrue(cover.desktop_ready({DESKTOP}, "Mutter (Muffin)"))
        self.assertFalse(cover.desktop_ready({DESKTOP}, "Xfwm4"))
        self.assertFalse(cover.desktop_ready({DOCK}, "Xfwm4"))
        self.assertTrue(cover.desktop_ready({DESKTOP, DOCK}, "Xfwm4"))

    def test_it_always_goes_away(self):
        none = dict(started=0, wm_since=None, bar_since=None, ready_since=None, greeter=False)
        self.assertFalse(cover.finished(10, **none))
        self.assertTrue(cover.finished(cover.LIMIT + 1, **none))
        self.assertTrue(cover.finished(1, **{**none, "greeter": True}))
        self.assertFalse(cover.finished(20, **{**none, "ready_since": 19.9}))
        self.assertTrue(cover.finished(20, **{**none, "ready_since": 19}))
        self.assertTrue(cover.finished(20, **{**none, "bar_since": 20 - cover.BAR_LIMIT - 1}))
        self.assertTrue(cover.finished(50, **{**none, "wm_since": 50 - cover.WM_LIMIT - 1}))
        self.assertLessEqual(cover.LIMIT, 60)

    def test_a_key_or_a_click_ends_it(self):
        self.assertIn("in (2, 4):  # KeyPress, ButtonPress", COVER.read_text(encoding="utf-8"))

    def test_the_frames_take_a_small_share_of_the_x_server(self):
        """cover-20: on 26.04 without a graphics card, 30 frames a second kept the login screen 4.7 s away."""
        self.assertEqual(cover.pace([]), 1 / cover.FPS)
        self.assertEqual(cover.pace([0.0005, 0.0005]), 1 / cover.FPS)  # a quick computer: 30 a second
        self.assertAlmostEqual(cover.pace([0.004, 0.006]), 0.006 / cover.SHARE)  # a slow one: fewer
        self.assertLessEqual(cover.SHARE, 0.1)

    def test_the_share_holds_on_a_very_slow_computer_and_one_slow_frame_does_not_count(self):
        """rev-cover: with a floor of a frame a second, a frame of 2 s came right after the one before (all the
        server's time), and one frame of 2 s among quick ones kept the logo at one frame a second for five frames."""
        for cost in (0.1, 0.5, 2.0):
            self.assertGreaterEqual(cover.pace([cost] * 5) * cover.SHARE, cost - 1e-9)
        self.assertAlmostEqual(cover.pace([0.004, 0.004, 2.0, 0.004, 0.004]), 0.004 / cover.SHARE)
        for first in ([0.3], [0.3, 0.004]):  # a slow first frame does not stop the logo for 6 s
            self.assertLessEqual(cover.pace(first), 1.0)
        self.assertAlmostEqual(cover.pace([0.3, 0.004, 0.004]), 0.004 / cover.SHARE)

    def test_it_waits_for_the_server_after_a_frame_and_raises_only_when_covered(self):
        run = COVER.read_text(encoding="utf-8").split("    def run(self):")[1].split("\ndef main")[0]
        self.assertEqual(run.count("XRaiseWindow"), 1)
        self.assertLess(run.index("if above and now - raised >= RAISE:"), run.index("XRaiseWindow"))
        self.assertLessEqual(cover.RAISE, 0.2)  # never later than the old raise five times a second
        # events that a round trip read already wake no select: look at Xlib's queue first
        self.assertLess(run.index("if x.XPending(self.d):  # read already"), run.index("select.select"))
        self.assertIn("kind in (19, 22, 26) and event[5] not in (self.w, self.root)", run)  # Map-, Configure-, CirculateNotify
        draw = run.index("self.draw(int(")
        self.assertLess(draw, run.index("XSync", draw))
        self.assertIn("(1 << 17) | (1 << 19)", COVER.read_text(encoding="utf-8"))  # SubstructureNotify on the root


class StartTests(unittest.TestCase):
    """LightDM gives the screen up when its script fails: whatever is missing, the script succeeds."""

    def test_lightdm_runs_it(self):
        self.assertIn("display-setup-script=/usr/lib/caramos-ota/boot-cover-start", CONF.read_text(encoding="utf-8"))
        for path in (COVER, START):
            self.assertTrue(os.access(path, os.X_OK), path)

    def run_in(self, cmdline: str, theme: str, frames: bool = True, cover_script: str = "touch {}/ran\n"):
        """Run the script with every path of it inside a temporary folder; -> (exit code, whether the cover ran)."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "cmdline").write_text(cmdline, encoding="utf-8")
            target = root / "themes" / theme / f"{theme}.plymouth"
            target.parent.mkdir(parents=True)
            target.touch()
            (root / "default.plymouth").symlink_to(target)
            if frames:
                (root / "frames.z").touch()
            program = root / "cover"
            program.write_text("#!/bin/sh\n" + cover_script.format(folder), encoding="utf-8")
            program.chmod(0o755)
            text = START.read_text(encoding="utf-8")
            for old, new in (("/usr/share/caramos-ota/boot-cover.z", "frames.z"), ("/proc/cmdline", "cmdline"),
                             ("/usr/share/plymouth/themes/default.plymouth", "default.plymouth"),
                             ("/usr/lib/caramos-ota/boot-cover", "cover")):
                self.assertIn(old, text)
                text = text.replace(old, str(root / new))
            text = text.replace("&\nexit 0", "&\nwait\nexit 0")  # the test looks at what the cover did
            done = subprocess.run(["sh", "-c", text], check=False, timeout=20)
            return done.returncode, (root / "ran").exists()

    def test_it_starts_the_cover_on_caramos_boot_screen_only(self):
        self.assertEqual(self.run_in("ro quiet splash", "caramos-khe"), (0, True))
        self.assertEqual(self.run_in("ro quiet splash", "bgrt"), (0, False))
        self.assertEqual(self.run_in("ro nosplash nomodeset", "caramos-khe"), (0, False))

    def test_it_succeeds_whatever_fails(self):
        self.assertEqual(self.run_in("quiet splash", "caramos-khe", frames=False), (0, False))
        self.assertEqual(self.run_in("quiet splash", "caramos-khe", cover_script="exit 7\n"), (0, False))


class LockedScreenTests(unittest.TestCase):
    def xset(self, sessions: str, code: int = 0) -> list[str]:
        """What the script asks of the X server that LightDM started, by the sessions that logind names on the seat:
        "c4:user:active" is session c4 of class user in state active."""
        with tempfile.TemporaryDirectory() as folder:
            answers = "".join(f'"show-session {name} -p Class --value") echo {kind} ;; '
                              f'"show-session {name} -p State --value") echo {state} ;; '
                              for name, kind, state in (word.split(":") for word in sessions.split()))
            ids = " ".join(word.split(":")[0] for word in sessions.split())
            seat = f'"show-seat seat0 -p Sessions --value") echo "{ids}" ;; '
            for name, text in (("loginctl", f'echo "$*" >>{folder}/asked; case "$*" in {seat}{answers}esac'),
                               ("xset", f'echo "$*" >>{folder}/set; exit {code}')):
                (Path(folder) / name).write_text(f"#!/bin/sh\n{text}\n", encoding="utf-8")
                (Path(folder) / name).chmod(0o755)
            text = START.read_text(encoding="utf-8").replace("/proc/cmdline", "/dev/null")  # no boot animation here
            done = subprocess.run(["sh", "-c", text], check=False, timeout=20, env={"PATH": f"{folder}:/usr/bin:/bin"})
            self.assertEqual(done.returncode, 0)
            self.assertEqual((Path(folder) / "asked").read_text(encoding="utf-8").splitlines()[0],
                             "show-seat seat0 -p Sessions --value")
            written = Path(folder) / "set"
            return written.read_text(encoding="utf-8").splitlines() if written.exists() else []

    def test_the_login_screen_of_a_locked_computer_goes_dark(self):
        for sessions in ("c4:user:active", "c3:user:closing c4:user:online"):
            self.assertEqual(self.xset(sessions), ["+dpms dpms 60 60 60"])
        self.assertEqual(self.xset("c4:user:active", code=1), ["+dpms dpms 60 60 60"])  # an X server without DPMS

    def test_not_at_the_start_of_the_computer(self):
        self.assertEqual(self.xset(""), [])

    def test_not_after_a_logout_that_left_programs_behind(self):
        """After a logout that leaves processes behind, logind lists the session that is closing for a while; nobody is logged in."""
        self.assertEqual(self.xset("c4:user:closing"), [])
        self.assertEqual(self.xset("c5:greeter:online c4:user:closing"), [])


class PackageTests(unittest.TestCase):
    def test_the_package_has_every_file(self):
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        for path in (COVER, START, FRAMES, CONF, LIVE_ONLY):
            self.assertIn(f"{path.relative_to(ROOT)} ", install)

    def test_the_check_of_the_live_usb_stays_off_an_installed_system(self):
        # It failed there at every start, and systemd wrote a red FAILED line between the logo and the desktop.
        self.assertIn("\n[Unit]\nConditionPathExists=/cdrom/md5sum.txt\n", LIVE_ONLY.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
