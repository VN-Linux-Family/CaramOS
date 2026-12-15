"""Migration 20261215220000: the Bluetooth applet's wrapper waits up to 10 s for a late adapter (Xfce's wrapper is
replaced, Cinnamon's already is this one), and Flameshot's D-Bus service starts it without Qt's OpenGL integration."""

from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MIGRATION_ID = "20261215220000_bluetooth_waits_flameshot_dbus"
FOLDER = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations" / MIGRATION_ID
migration = importlib.import_module(f"caramos_ota_update.migrations.{MIGRATION_ID}.migration")
xfce = importlib.import_module("caramos_ota_update.migrations.20261119100200_lighten_xfce_session.migration")
cinnamon = importlib.import_module("caramos_ota_update.migrations.20261215210000_lighten_cinnamon_session.migration")

# /usr/share/dbus-1/services/org.flameshot.Flameshot.service of flameshot 12.1.0-2build2.
SERVICE = "[D-BUS Service]\nName=org.flameshot.Flameshot\nExec=/usr/bin/flameshot\n"


class WrapperTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.sysfs = self.root / "sys-bluetooth"
        self.sysfs.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.mark = self.root / "started"
        self.sleeps = self.root / "sleeps"
        applet = self.bin / "blueman-applet"
        applet.write_text(f'#!/bin/sh\necho "$@" > {self.mark}\n', encoding="utf-8")
        applet.chmod(0o755)

    def tearDown(self) -> None:
        shutil.rmtree(self.root)

    def start(self, adapter_after: int | None = None) -> int:
        """Run the wrapper against the fake sysfs; `sleep` counts its calls and, after `adapter_after` of them, makes
        hci0 appear."""

        appear = "" if adapter_after is None else (
            f'[ "$(wc -l < {self.sleeps})" -ge {adapter_after} ] && mkdir -p {self.sysfs}/hci0\n')
        sleep = self.bin / "sleep"
        sleep.write_text(f"#!/bin/sh\necho \"$1\" >> {self.sleeps}\n{appear}exit 0\n", encoding="utf-8")
        sleep.chmod(0o755)
        script = self.root / "wrapper.sh"
        script.write_text(migration.BLUEMAN_WRAPPER_SCRIPT.replace("/sys/class/bluetooth", str(self.sysfs)),
                          encoding="utf-8")
        path = f"{self.bin}:/usr/bin:/bin"  # wc, mkdir
        return subprocess.run(["/bin/sh", str(script), "--x"], env={"PATH": path}, timeout=20).returncode

    def slept(self) -> list[str]:
        return self.sleeps.read_text(encoding="utf-8").split() if self.sleeps.exists() else []

    def test_no_adapter_gives_up_after_ten_seconds(self) -> None:
        self.assertEqual(0, self.start())
        self.assertFalse(self.mark.exists())
        self.assertEqual(["1"] * migration.WAIT_SECONDS, self.slept())
        self.assertEqual(10, migration.WAIT_SECONDS)

    def test_an_adapter_at_login_starts_at_once(self) -> None:
        (self.sysfs / "hci0").mkdir()
        self.assertEqual(0, self.start())
        self.assertEqual("--x\n", self.mark.read_text(encoding="utf-8"))
        self.assertEqual([], self.slept())

    def test_an_adapter_a_few_seconds_late_still_gets_the_applet(self) -> None:
        self.assertEqual(0, self.start(adapter_after=3))
        self.assertEqual("--x\n", self.mark.read_text(encoding="utf-8"))
        self.assertEqual(["1"] * 3, self.slept())

    def test_cinnamon_writes_the_same_wrapper(self) -> None:
        self.assertEqual(migration.BLUEMAN_WRAPPER_SCRIPT, cinnamon.BLUEMAN_WRAPPER_SCRIPT)
        self.assertEqual(migration.BLUEMAN_WRAPPER, cinnamon.BLUEMAN_WRAPPER)


class MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.wrapper = self.root / "usr/local/libexec/caramos-blueman-applet"
        self.wrapper.parent.mkdir(parents=True)
        self.system = self.root / "usr/share/dbus-1/services"
        self.system.mkdir(parents=True)
        self.local = self.root / "usr/local/share/dbus-1/services"
        self.context = mock.Mock(dry_run=False)

    def tearDown(self) -> None:
        shutil.rmtree(self.root)

    def run_migration(self) -> None:
        migration.run(self.context, self.wrapper, self.system, self.local)

    def logged(self) -> str:
        return "\n".join(str(call.args[0]) for call in self.context.log.call_args_list)

    def test_both_editions_at_any_time(self) -> None:
        manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("desktops", manifest)
        self.assertEqual("anytime", manifest["unattended"])
        self.assertEqual(len(manifest["release_notes_vi"]), len(manifest["release_notes_en"]))

    def test_xfces_wrapper_is_replaced(self) -> None:
        self.wrapper.write_text(xfce.BLUEMAN_WRAPPER_SCRIPT, encoding="utf-8")
        self.wrapper.chmod(0o755)
        self.run_migration()
        self.assertEqual(migration.BLUEMAN_WRAPPER_SCRIPT, self.wrapper.read_text(encoding="utf-8"))
        self.assertEqual(0o755, self.wrapper.stat().st_mode & 0o777)
        self.run_migration()
        self.assertIn(f"file unchanged: {self.wrapper}", self.logged())

    def test_other_wrappers_are_left_alone(self) -> None:
        self.run_migration()
        self.assertFalse(self.wrapper.exists())
        self.assertIn(f"no {self.wrapper}", self.logged())
        own = "#!/bin/sh\nexec blueman-applet\n"
        self.wrapper.write_text(own, encoding="utf-8")
        self.run_migration()
        self.assertEqual(own, self.wrapper.read_text(encoding="utf-8"))

    def test_flameshot_service_without_opengl(self) -> None:
        (self.system / "org.flameshot.Flameshot.service").write_text(SERVICE, encoding="utf-8")
        self.run_migration()
        text = (self.local / "org.flameshot.Flameshot.service").read_text(encoding="utf-8")
        self.assertEqual(migration.FLAMESHOT_SERVICE_TEXT, text)
        lines = text.splitlines()
        self.assertEqual("[D-BUS Service]", lines[0])
        self.assertIn("Name=org.flameshot.Flameshot", lines)
        self.assertIn("Exec=/usr/bin/env QT_XCB_GL_INTEGRATION=none /usr/bin/flameshot", lines)
        # The same environment as the login entry had (20261010120100).
        self.assertIn("QT_XCB_GL_INTEGRATION=none /usr/bin/flameshot", xfce.lighten.FLAMESHOT_EXEC_WITHOUT_GL)
        self.assertEqual(SERVICE, (self.system / "org.flameshot.Flameshot.service").read_text(encoding="utf-8"))

    def test_no_flameshot_no_service(self) -> None:
        self.run_migration()
        self.assertFalse(self.local.exists())
        (self.system / "org.flameshot.Flameshot.service").write_text(SERVICE.replace("/usr/bin/flameshot",
                                                                                     "/opt/flameshot"), "utf-8")
        self.run_migration()
        self.assertFalse(self.local.exists())

    def test_dry_run_writes_nothing(self) -> None:
        self.wrapper.write_text(xfce.BLUEMAN_WRAPPER_SCRIPT, encoding="utf-8")
        (self.system / "org.flameshot.Flameshot.service").write_text(SERVICE, encoding="utf-8")
        self.context = mock.Mock(dry_run=True)
        self.run_migration()
        self.assertEqual(xfce.BLUEMAN_WRAPPER_SCRIPT, self.wrapper.read_text(encoding="utf-8"))
        self.assertFalse(self.local.exists())

    def test_the_real_system_paths(self) -> None:
        self.assertEqual(Path("/usr/local/libexec/caramos-blueman-applet"), migration.BLUEMAN_WRAPPER)
        self.assertEqual(Path("/usr/local/share/dbus-1/services"), migration.LOCAL_SERVICES)


if __name__ == "__main__":
    unittest.main()
