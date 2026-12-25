"""WPS Office's scripts stopped at a Desktop folder name with spaces, such as the Vietnamese "Màn hình nền": WPS stayed
half-configured after installing, and every later apt-get run failed on it (ticket H-1252). Each OTA check repairs the
scripts and finishes the package, as App Center 0.7.2 does before its installs."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import apt, cli, package_scripts
from host_files import keep_host_files_out

setUpModule = keep_host_files_out   # noqa: N816 - the engine never reads the host's /etc/caramos-release

# The lines of wps-office 12.1.2.25882 that fail: prerm lines 303-308 (postinst 808-813 are the same).
WPS_LINES = r"""			export $(sed 's|$HOME|'"${FILENAME}"'|g' ${FILENAME}/.config/user-dirs.dirs | grep XDG_DESKTOP_DIR | grep -v '^#')
			XDG_DESKTOP_DIR=${XDG_DESKTOP_DIR#\"*}
			XDG_DESKTOP_DIR=${XDG_DESKTOP_DIR%*\"}
			export $(sed 's|$HOME|'"${FILENAME}"'|g' ${FILENAME}/.config/user-dirs.dirs | grep XDG_TEMPLATES_DIR | grep -v '^#')
			XDG_TEMPLATES_DIR=${XDG_TEMPLATES_DIR#\"*}
			XDG_TEMPLATES_DIR=${XDG_TEMPLATES_DIR%*\"}
"""
QUOTED_LINES = r"""			export "$(sed 's|$HOME|'"${FILENAME}"'|g' ${FILENAME}/.config/user-dirs.dirs | grep XDG_DESKTOP_DIR | grep -v '^#')"
			XDG_DESKTOP_DIR=${XDG_DESKTOP_DIR#\"*}
			XDG_DESKTOP_DIR=${XDG_DESKTOP_DIR%*\"}
			export "$(sed 's|$HOME|'"${FILENAME}"'|g' ${FILENAME}/.config/user-dirs.dirs | grep XDG_TEMPLATES_DIR | grep -v '^#')"
			XDG_TEMPLATES_DIR=${XDG_TEMPLATES_DIR#\"*}
			XDG_TEMPLATES_DIR=${XDG_TEMPLATES_DIR%*\"}
"""


def wps_script(lines: str) -> str:
    return f"""#!/bin/bash
set -e
# 中文注释 as in the WPS scripts
for FILENAME in "$HOMES"/*; do
		if true; then
{lines}		fi
	echo "desktop=${{XDG_DESKTOP_DIR}}"
	echo "templates=${{XDG_TEMPLATES_DIR}}"
done
"""


class RepairedTests(unittest.TestCase):
    def test_quotes_the_user_folder_lookups(self) -> None:
        self.assertEqual(QUOTED_LINES, package_scripts.repaired(WPS_LINES))

    def test_leaves_other_text_and_repaired_text_as_they_are(self) -> None:
        self.assertEqual(QUOTED_LINES, package_scripts.repaired(QUOTED_LINES))
        commented = "#" + WPS_LINES.splitlines()[0].lstrip() + "\n"
        for text in ("export PATH=/usr/bin\n", "export $(cat /etc/default/locale)\n", commented):
            self.assertEqual(text, package_scripts.repaired(text))


@unittest.skipUnless(shutil.which("bash"), "needs bash")
class ScriptRunTests(unittest.TestCase):
    """The lines as WPS runs them, for an account with Vietnamese folder names."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.homes = self.folder / "home"
        config = self.homes / "caram/.config"
        config.mkdir(parents=True)
        (config / "user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Màn hình nền"\n'
                                               'XDG_TEMPLATES_DIR="$HOME/Mẫu"\n', encoding="utf-8")

    def run_script(self, text: str) -> subprocess.CompletedProcess[str]:
        script = self.folder / "script"
        script.write_text(text, encoding="utf-8")
        return subprocess.run(["bash", str(script)], capture_output=True, text=True,
                              env={**os.environ, "HOMES": str(self.homes), "LC_ALL": "C.UTF-8"})

    def test_the_wps_lines_stop_the_script(self) -> None:
        result = self.run_script(wps_script(WPS_LINES))
        self.assertEqual(1, result.returncode)
        self.assertIn("`hình': not a valid identifier", result.stderr)

    def test_the_repaired_lines_read_the_whole_folder_name(self) -> None:
        result = self.run_script(package_scripts.repaired(wps_script(WPS_LINES)))
        self.assertEqual(0, result.returncode, result.stderr)
        home = self.homes / "caram"
        self.assertEqual(f"desktop={home}/Màn hình nền\ntemplates={home}/Mẫu\n", result.stdout)


class RepairTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.info = Path(folder.name)
        patcher = mock.patch.object(package_scripts, "INFO_DIR", self.info)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, name: str, text: str, mode: int = 0o755) -> Path:
        path = self.info / name
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)
        return path

    def test_repairs_the_wps_scripts_dpkg_keeps(self) -> None:
        postinst = self.write("wps-office.postinst", wps_script(WPS_LINES))
        prerm = self.write("wps-office.prerm", wps_script(WPS_LINES), 0o700)
        other = self.write("other.postinst", wps_script(WPS_LINES))
        target = self.write("target", wps_script(WPS_LINES))
        (self.info / "wps-office.postrm").symlink_to(target)
        self.assertEqual([postinst, prerm], package_scripts.repair())
        self.assertEqual(package_scripts.repaired(wps_script(WPS_LINES)), prerm.read_text(encoding="utf-8"))
        self.assertEqual((0o755, 0o700), (postinst.stat().st_mode & 0o7777, prerm.stat().st_mode & 0o7777))
        self.assertEqual(wps_script(WPS_LINES), other.read_text(encoding="utf-8"))
        self.assertEqual(wps_script(WPS_LINES), target.read_text(encoding="utf-8"))
        self.assertEqual([], package_scripts.repair())

    def mend(self, status: str, configure_code: int = 0) -> tuple[bool, list[list[str]]]:
        commands: list[list[str]] = []

        def run(args, **_kwargs):
            commands.append(list(args))
            return subprocess.CompletedProcess(args, configure_code, "", "")

        with mock.patch.object(apt, "package_status", return_value=(status, "12.1.2.25882.AK.preread.sw")), \
                mock.patch.object(apt, "run_command", side_effect=run), mock.patch.object(apt, "log_info"), \
                mock.patch.object(apt, "log_warn"), mock.patch("builtins.print"):
            return apt.mend_package_scripts(), commands

    def test_a_half_configured_wps_is_repaired_and_finished(self) -> None:
        self.write("wps-office.postinst", wps_script(WPS_LINES))
        ok, commands = self.mend("iF")
        self.assertTrue(ok)
        self.assertEqual([["dpkg", "--configure", "--force-confdef", "--force-confold", "wps-office"]], commands)
        self.assertEqual(package_scripts.repaired(wps_script(WPS_LINES)),
                         (self.info / "wps-office.postinst").read_text(encoding="utf-8"))

    def test_an_installed_or_absent_wps_is_left_alone(self) -> None:
        self.write("wps-office.postinst", wps_script(WPS_LINES))
        for status in ("ii", "rc", ""):
            self.assertEqual((True, []), self.mend(status), status)

    def test_a_wps_dpkg_cannot_finish_is_said(self) -> None:
        ok, commands = self.mend("iF", configure_code=1)
        self.assertFalse(ok)
        self.assertEqual(1, len(commands))


class CheckFlowTests(unittest.TestCase):
    """The step runs in the engine the self-update installed, like update_own_apps, and in --repair first."""

    def run_main(self, argv: list[str]) -> list[str]:
        order: list[str] = []
        with mock.patch.object(cli, "require_root"), mock.patch.object(cli, "init_log"), \
                mock.patch.object(cli, "acquire_lock"), mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli, "load_state", return_value={}), mock.patch.object(cli, "save_state"), \
                mock.patch.object(cli, "detect_caramos", return_value=SimpleNamespace(version="1.5.4.3")), \
                mock.patch.object(cli, "banner"), mock.patch.object(cli.stats, "run_from_check"), \
                mock.patch.object(cli, "verify_repo"), mock.patch.object(cli, "apt_update"), \
                mock.patch.object(cli, "self_update_ota_if_needed",
                                  side_effect=lambda **kwargs: order.append("self-update")), \
                mock.patch.object(cli, "mend_package_scripts", side_effect=lambda: order.append("mend") or True), \
                mock.patch.object(cli, "update_installed_own_apps", side_effect=lambda **_options: order.append("own")), \
                mock.patch.object(cli, "update_look_sets", side_effect=lambda **_options: order.append("looks")), \
                mock.patch.object(cli.zalo_update, "resume_in_background"), \
                mock.patch.object(cli, "detect_updates", return_value=(None, [])), mock.patch("builtins.print"):
            cli.main(argv)
        return order

    def test_the_check_mends_after_the_self_update(self) -> None:
        self.assertEqual(["self-update", "mend", "own", "looks"], self.run_main(["--check"]))
        self.assertEqual(["self-update", "mend", "own", "looks"], self.run_main(["--check", "--skip-self-update"]))

    def test_the_update_mends_too(self) -> None:
        self.assertEqual(["self-update", "mend", "own", "looks"],
                         self.run_main(["--upgrade", "--yes", "--skip-self-update"]))

    def test_the_repair_mends_before_dpkg_configure(self) -> None:
        order: list[str] = []
        with mock.patch.object(cli, "mend_package_scripts", side_effect=lambda: order.append("mend") or True), \
                mock.patch.object(cli, "repair_dpkg", side_effect=lambda: order.append("dpkg") or True), \
                mock.patch.object(cli, "repair_apt", side_effect=lambda: order.append("apt") or True), \
                mock.patch.object(cli, "print_repair_result"), mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli, "current_log_file", return_value=None), mock.patch("builtins.print"):
            cli.do_repair()
        self.assertEqual(["mend", "dpkg", "apt"], order)


if __name__ == "__main__":
    unittest.main()
