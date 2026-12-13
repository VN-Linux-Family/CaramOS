"""caramos_ota.cinnamon_effects: Cinnamon's animations off once per account on computers without a graphics driver."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import cinnamon_effects as effects

ROOT = Path(__file__).parents[1]
ON = {"desktop-effects-workspace": True, "startup-animation": True}
OFF = {"desktop-effects-workspace": False, "startup-animation": False}


class Settings:
    def __init__(self, values: dict[str, bool]) -> None:
        self.values = dict(values)
        self.writes: list[tuple[str, bool]] = []

    def read(self, key: str) -> bool:
        return self.values[key]

    def write(self, key: str, value: bool) -> None:
        self.values[key] = value
        self.writes.append((key, value))


class DecideTests(unittest.TestCase):
    def test_no_graphics_driver_turns_them_off_once(self) -> None:
        self.assertEqual((OFF, "write"), effects.decide(False, None, ON))
        self.assertEqual(({"startup-animation": False}, "write"),
                         effects.decide(False, None, {"desktop-effects-workspace": False, "startup-animation": True}))
        # Turned on again in Settings after that: it stays on.
        self.assertEqual(({}, "keep"), effects.decide(False, {"before": ON}, ON))
        self.assertEqual(({}, "keep"), effects.decide(False, {}, ON))

    def test_a_graphics_driver_brings_the_kept_values_back(self) -> None:
        self.assertEqual(({}, "keep"), effects.decide(True, None, ON))
        self.assertEqual(({}, "keep"), effects.decide(True, None, OFF), "the user's own choice")
        self.assertEqual((ON, "remove"), effects.decide(True, {"before": ON}, OFF))
        # Only what was on before, and only keys still off.
        self.assertEqual(({"desktop-effects-workspace": True}, "remove"),
                         effects.decide(True, {"before": {"desktop-effects-workspace": True}}, OFF))
        self.assertEqual(({}, "remove"), effects.decide(True, {"before": ON}, ON))
        self.assertEqual(({}, "remove"), effects.decide(True, {"before": {"other-key": True}}, OFF))


class RunTests(unittest.TestCase):
    def test_a_computer_without_then_with_a_graphics_driver(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "caramos" / effects.STATE_NAME
            settings = Settings(ON)
            self.assertEqual(OFF, effects.run(False, path, settings.read, settings.write))
            self.assertEqual({"before": ON}, json.loads(path.read_text(encoding="utf-8")))
            # The next logins change nothing, also after the user turned them on again.
            settings.values["desktop-effects-workspace"] = True
            self.assertEqual({}, effects.run(False, path, settings.read, settings.write))
            self.assertTrue(settings.values["desktop-effects-workspace"])
            # A graphics driver: what is still off comes back, and the file goes.
            self.assertEqual({"startup-animation": True}, effects.run(True, path, settings.read, settings.write))
            self.assertEqual(ON, settings.values)
            self.assertFalse(path.exists())
            self.assertEqual({}, effects.run(True, path, settings.read, settings.write))

    def test_a_broken_state_file_changes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / effects.STATE_NAME
            path.write_text("[not json", encoding="utf-8")
            settings = Settings(ON)
            self.assertEqual({}, effects.run(False, path, settings.read, settings.write))
            self.assertEqual([], settings.writes)

    def test_state_path(self) -> None:
        self.assertEqual(Path("/x/caramos") / effects.STATE_NAME, effects.state_path({"XDG_STATE_HOME": "/x"}))
        self.assertEqual(Path("/home/minh/.local/state/caramos") / effects.STATE_NAME,
                         effects.state_path({"HOME": "/home/minh"}))

    def test_main_reads_no_settings_on_a_computer_with_a_graphics_driver(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(effects.gtk_renderer, "gpu_drivers", return_value={"i915"}), \
                mock.patch.dict("os.environ", {"XDG_STATE_HOME": tmp}), \
                mock.patch.dict("sys.modules", {"gi": None, "gi.repository": None}):
            self.assertEqual(0, effects.main())


class PackagingTests(unittest.TestCase):
    def test_the_xsession_hook(self) -> None:
        hook = ROOT / "etc/X11/Xsession.d/96caramos-cinnamon-effects"
        text = hook.read_text(encoding="utf-8")
        # After 95dbus_update-activation-env, before 99x11-common_start starts Cinnamon.
        self.assertTrue("95dbus_update-activation-env" < hook.name < "99x11-common_start")
        self.assertIn("timeout 10 /usr/share/caramos-ota/login/caramos-cinnamon-effects </dev/null || true", text)
        for environ, ran in (({"DESKTOP_SESSION": "cinnamon"}, "ran"),       # what LightDM sets
                             ({"XDG_CURRENT_DESKTOP": "X-Cinnamon"}, "ran"),
                             ({"DESKTOP_SESSION": "xfce", "XDG_CURRENT_DESKTOP": "XFCE"}, ""), ({}, "")):
            with tempfile.TemporaryDirectory() as tmp:
                # Sourced with set -e, as Xsession does: the login goes on.
                fake = Path(tmp) / "hook"
                fake.write_text(text.replace("/usr/share/caramos-ota/login/caramos-cinnamon-effects",
                                             f"{tmp}/command"), encoding="utf-8")
                command = Path(tmp) / "command"
                command.write_text("#!/bin/sh\necho ran\nexit 3\n", encoding="utf-8")
                command.chmod(0o755)
                sourced = subprocess.run(["sh", "-c", 'set -e; . "$1"; echo ok', "sh", str(fake)],
                                         capture_output=True, text=True, check=False,
                                         env={"PATH": "/usr/bin:/bin", **environ})
                self.assertEqual(f"{ran}\nok".strip(), sourced.stdout.strip(), environ)
        command = ROOT / "usr/share/caramos-ota/login/caramos-cinnamon-effects"
        self.assertTrue(command.stat().st_mode & 0o111)
        self.assertIn("from caramos_ota.cinnamon_effects import main", command.read_text(encoding="utf-8"))
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        self.assertIn("etc/X11/Xsession.d/96caramos-cinnamon-effects etc/X11/Xsession.d/\n", install)
        self.assertIn("usr/share/caramos-ota/login usr/share/caramos-ota/\n", install)


if __name__ == "__main__":
    unittest.main()
