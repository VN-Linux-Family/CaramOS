"""Migration 20261130120100_lotus_server_without_reload: the Lotus boot helper turns a new user's server on without
`systemctl enable`'s reload of systemd (12.8 s of every live USB boot on a slow computer, 2026-11-30)."""

from __future__ import annotations

import importlib
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update.context import MigrationContext

migration = importlib.import_module(
    "caramos_ota_update.migrations.20261130120100_lotus_server_without_reload.migration")
lighten = importlib.import_module(
    "caramos_ota_update.migrations.20261010120100_lighten_desktop_session.migration")


class Context(MigrationContext):
    def __init__(self, dry_run: bool = False) -> None:
        super().__init__(dry_run=dry_run)
        self.logs: list[str] = []

    def log(self, message: str) -> None:
        self.logs.append(message)


class RunTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.helper = Path(directory.name) / "caramos-fcitx5-lotus-system-enable"
        patcher = mock.patch.object(migration, "LOTUS_SYSTEM_HELPER", self.helper)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_helper_of_1_3_gets_the_new_script(self) -> None:
        self.helper.write_text(lighten.LOTUS_SYSTEM_HELPER_SCRIPT, encoding="utf-8")
        os.chmod(self.helper, 0o755)
        migration.run(Context())
        self.assertEqual(migration.LOTUS_SYSTEM_HELPER_SCRIPT, self.helper.read_text(encoding="utf-8"))
        self.assertEqual(0o755, stat.S_IMODE(self.helper.stat().st_mode))

    def test_twice_changes_nothing(self) -> None:
        self.helper.write_text(lighten.LOTUS_SYSTEM_HELPER_SCRIPT, encoding="utf-8")
        migration.run(Context())
        context = Context()
        migration.run(context)
        self.assertIn("unchanged", context.logs[-1])

    def test_no_helper_no_file(self) -> None:
        migration.run(Context())
        self.assertFalse(self.helper.exists())

    def test_a_dry_run_writes_nothing(self) -> None:
        self.helper.write_text(lighten.LOTUS_SYSTEM_HELPER_SCRIPT, encoding="utf-8")
        migration.run(Context(dry_run=True))
        self.assertEqual(lighten.LOTUS_SYSTEM_HELPER_SCRIPT, self.helper.read_text(encoding="utf-8"))


@unittest.skipUnless(shutil.which("sh"), "no sh")
class ScriptTests(unittest.TestCase):
    """The script itself, with a fake systemctl, passwd and home folders."""

    def run_script(self, enabled: set[str]) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bin").mkdir()
            log = root / "calls"
            enabled_list = " ".join(f"fcitx5-lotus-server@{user}.service" for user in enabled)
            (root / "bin" / "systemctl").write_text(
                "#!/bin/sh\n"
                f'echo "$*" >> "{log}"\n'
                'if [ "$1" = is-enabled ]; then\n'
                f'  for unit in {enabled_list}; do [ "$3" = "$unit" ] && exit 0; done\n'
                "  exit 1\n"
                "fi\n"
                "exit 0\n", encoding="utf-8")
            os.chmod(root / "bin" / "systemctl", 0o755)
            template = root / "fcitx5-lotus-server@.service"
            template.write_text("[Unit]\n", encoding="utf-8")
            for user in ("caram", "oldie"):
                (root / "home" / user).mkdir(parents=True)
            passwd = root / "passwd"
            passwd.write_text(
                "root:x:0:0:root:/root:/bin/bash\n"
                f"caram:x:1000:1000::{root}/home/caram:/bin/bash\n"
                f"oldie:x:1001:1001::{root}/home/oldie:/bin/bash\n"
                f"svc:x:1002:1002::{root}/home/oldie:/usr/sbin/nologin\n", encoding="utf-8")
            script = (migration.LOTUS_SYSTEM_HELPER_SCRIPT
                      .replace("/lib/systemd/system/fcitx5-lotus-server@.service", str(template))
                      .replace("/etc/passwd", str(passwd))
                      .replace("/home/*) ;;", f"{root}/home/*) ;;"))
            (root / "helper").write_text(script, encoding="utf-8")
            env = dict(os.environ, PATH=f"{root / 'bin'}:/usr/bin:/bin")
            subprocess.run(["sh", str(root / "helper")], env=env, check=True)
            return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def test_a_new_user_is_enabled_without_a_reload_and_started(self) -> None:
        calls = self.run_script(enabled={"oldie"})
        self.assertIn("enable --no-reload fcitx5-lotus-server@caram.service", calls)
        self.assertIn("start --no-block fcitx5-lotus-server@caram.service", calls)
        self.assertFalse([call for call in calls if call.startswith("enable") and "--no-reload" not in call],
                         "a plain `systemctl enable` reloads systemd")
        self.assertFalse([call for call in calls if "oldie" in call and not call.startswith("is-enabled")],
                         "an enabled user's server starts with multi-user.target")
        self.assertFalse([call for call in calls if "svc" in call], "no server for an account without a shell")

    def test_the_script_parses(self) -> None:
        subprocess.run(["sh", "-n"], input=migration.LOTUS_SYSTEM_HELPER_SCRIPT, text=True, check=True)


if __name__ == "__main__":
    unittest.main()
