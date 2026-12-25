"""The last way in for caramos-ota (design 4.1.3): when apt refuses every install because other packages are broken,
caramos-ota downloads its next version with apt-get download and installs the file with dpkg alone (apt.install_alone,
apt.install_file), so that the fix for those packages can still come.

Every command is faked (FakeSystem): what dpkg-query, dpkg-deb, dpkg and apt-get download say is in the test. The real
apt and dpkg run in packages/caramos-desktop/tests/test_apt_repair.py."""

from __future__ import annotations

import contextlib
import importlib.abc
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import caramos_ota
from caramos_ota import apt, auto_update, cli, rollout
from caramos_ota.constants import EXIT_APT, EXIT_APT_BUSY

OLD, NEW = "1.7.0.1-0caramos1", "1.7.0.2-0caramos1"
RESTART = ["caramos-ota", "--check", "--skip-self-update"]
OTA_DEPENDS = "apt, dpkg, python3, systemd, pkexec, kmod"


def version_key(version: str) -> list[tuple[int, str]]:
    return [(int(part), "") if part.isdigit() else (-1, part) for part in re.findall(r"\d+|[a-z~]+", version)]


def compare(left: str, operator: str, right: str) -> bool:
    a, b = version_key(left), version_key(right)
    return {"lt": a < b, "le": a <= b, "eq": a == b, "ge": a >= b, "gt": a > b}[operator]


class FakeSystem:
    """dpkg's database (name → (abbreviation, version, Pre-Depends and Depends)), the PPA's files (name=version →
    Depends) and what apt-get download does. Every command is in self.commands."""

    def __init__(self) -> None:
        self.packages: dict[str, tuple[str, str, str]] = {
            "caramos-ota": ("ii", OLD, OTA_DEPENDS),
            "apt": ("ii", "2.8.3", ""), "dpkg": ("ii", "1.22.6", ""), "python3": ("ii", "3.12.3", ""),
            "systemd": ("ii", "255.4", ""), "kmod": ("ii", "31", ""),
            # Ubuntu's update of pkexec, unpacked before its library: apt refuses everything.
            "pkexec": ("iU", "124-2ubuntu1.24.04.3", "libpolkit-agent-1-0 (= 124-2ubuntu1.24.04.3)"),
            "libpolkit-agent-1-0": ("ii", "124-2ubuntu1.24.04.2", ""),
        }
        self.files = {f"caramos-ota={NEW}": OTA_DEPENDS}
        self.download_exit = 0
        self.downloaded_name: str | None = None      # another file name than apt's
        self.commands: list[list[str]] = []

    def run(self, args: list[str], *, capture: bool = False, allow_fail: bool = False,
            env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        self.commands.append(list(args))
        done = subprocess.CompletedProcess(args, 0, "", "")
        if args[:2] == ["dpkg-query", "-W"]:
            name = args[-1]
            if name not in self.packages:
                return subprocess.CompletedProcess(args, 1, "", f"dpkg-query: no packages found matching {name}")
            abbreviation, version, depends = self.packages[name]
            if args[2] == "-f=${db:Status-Abbrev}|${Version}":
                done.stdout = f"{abbreviation} |{version}"
            elif args[2] == "-f=${Pre-Depends}, ${Depends}":
                done.stdout = f", {depends}"
            else:
                raise AssertionError(args)
        elif args[:1] == ["dpkg-deb"]:
            spec = Path(args[-1]).read_text(encoding="utf-8")
            done.stdout = f", {self.files[spec]}"
        elif args[:2] == ["dpkg", "--compare-versions"]:
            done.returncode = 0 if compare(args[2], args[3], args[4]) else 1
        elif args[:2] == ["apt-get", "download"]:
            assert cwd is not None and "--allow-unauthenticated" not in args, args
            spec = args[-1]
            name, _, version = spec.partition("=")
            if spec in self.files:
                file_name = self.downloaded_name or f"{name}_{version.replace(':', '%3a')}_all.deb"
                (cwd / file_name).write_text(spec, encoding="utf-8")
            done.returncode = self.download_exit if spec in self.files else 100
        elif args[:3] == ["dpkg", "--configure", "-a"]:
            done.returncode = 1    # pkexec's library is not there
        elif args[:1] == ["dpkg"] and "--install" in args:
            assert "--force-depends" in args, args
            spec = Path(args[-1]).read_text(encoding="utf-8")
            name, _, version = spec.partition("=")
            self.packages[name] = ("ii", version, self.files[spec])
        else:
            raise AssertionError(f"unexpected command {args}")
        if done.returncode and not allow_fail:
            raise subprocess.CalledProcessError(done.returncode, args)
        return done

    @property
    def dpkg_installs(self) -> list[list[str]]:
        return [command for command in self.commands if command[:1] == ["dpkg"] and "--install" in command]

    @property
    def downloads(self) -> list[list[str]]:
        return [command for command in self.commands if command[:2] == ["apt-get", "download"]]


class Faked(unittest.TestCase):
    def setUp(self) -> None:
        self.system = FakeSystem()
        self.warnings: list[str] = []
        for target, name, value in ((apt, "run_command", self.system.run),
                                    (apt, "log_warn", self.warnings.append), (apt, "log_info", lambda _text: None)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)


class InstallFileTests(Faked):
    def test_the_file_goes_in_with_dpkg(self) -> None:
        self.assertTrue(apt.install_alone("caramos-ota", NEW))
        self.assertEqual([["apt-get", "download", "--", f"caramos-ota={NEW}"]], self.system.downloads)
        self.assertEqual(1, len(self.system.dpkg_installs))
        command = self.system.dpkg_installs[0]
        self.assertEqual(["dpkg", "--force-depends", "--force-confdef", "--force-confold", "--install"], command[:5])
        self.assertTrue(command[5].endswith(f"/caramos-ota_{NEW}_all.deb"))
        self.assertEqual(("ii", NEW), self.system.packages["caramos-ota"][:2])
        self.assertFalse(Path(command[5]).exists(), "the temporary folder is gone")

    def test_an_epoch_is_written_as_apt_writes_it(self) -> None:
        self.system.files = {"caramos-ota=1:2.0-1": OTA_DEPENDS}
        self.assertTrue(apt.install_alone("caramos-ota", "1:2.0-1"))
        self.assertTrue(self.system.dpkg_installs[0][-1].endswith("/caramos-ota_1%3a2.0-1_all.deb"))

    def test_a_missing_dependency_stops_it_before_dpkg(self) -> None:
        self.system.packages.update({"libnew": ("iU", "2", ""), "liballok": ("ii", "1", ""),
                                     "provider": ("ii", "1", "")})
        for clause in ("absent-package", "libnew", "liballok (>= 2)", "absent-package | libnew",
                       "virtual-only-provided"):
            with self.subTest(clause=clause):
                self.system.commands.clear()
                self.warnings.clear()
                self.system.files[f"caramos-ota={NEW}"] = f"{OTA_DEPENDS}, {clause}"
                self.assertFalse(apt.install_alone("caramos-ota", NEW))
                self.assertEqual([], self.system.dpkg_installs)
                self.assertEqual([f"caramos-ota {NEW} not installed with dpkg: it needs {clause}"], self.warnings)
                self.assertEqual(OLD, self.system.packages["caramos-ota"][1])

    def test_a_new_clause_that_is_met_goes_in(self) -> None:
        self.system.packages.update({"liballok": ("ii", "2", "")})
        for clause in ("liballok (>= 2)", "absent-package | liballok", "liballok:any (= 2)"):
            with self.subTest(clause=clause):
                self.system.packages["caramos-ota"] = ("ii", OLD, OTA_DEPENDS)
                self.system.files[f"caramos-ota={NEW}"] = f"{OTA_DEPENDS}, {clause}"
                self.assertTrue(apt.install_alone("caramos-ota", NEW))

    def test_a_clause_the_installed_version_has_too_goes_in_whatever_its_state(self) -> None:
        """pkexec is unpacked but not configured; the caramos-ota that runs lives with it: --force-depends."""

        self.assertEqual("iU", self.system.packages["pkexec"][0])
        self.system.files[f"caramos-ota={NEW}"] = "apt,  dpkg,python3 , systemd, pkexec, kmod"
        self.assertTrue(apt.install_alone("caramos-ota", NEW))
        self.assertEqual([], self.warnings)

    def test_a_failed_download_is_todays_error(self) -> None:
        cases = {"exit code 100 with a file there": dict(download_exit=100),
                 "only <file>.FAILED": dict(downloaded_name=f"caramos-ota_{NEW}_all.deb.FAILED"),
                 "a file of another name": dict(downloaded_name="caramos-ota_9.9_all.deb"),
                 "a version the PPA does not have": dict(files={})}
        for case, change in cases.items():
            with self.subTest(case):
                self.system.commands.clear()
                vars(self.system).update(change)
                self.assertFalse(apt.install_alone("caramos-ota", NEW))
                self.assertEqual([], self.system.dpkg_installs)
                self.assertIn(f"apt-get download caramos-ota={NEW} did not give caramos-ota_{NEW}_all.deb",
                              self.warnings[-1])
                self.system.download_exit, self.system.downloaded_name = 0, None
                self.system.files = {f"caramos-ota={NEW}": OTA_DEPENDS}

    def test_dpkg_that_fails_is_not_a_success(self) -> None:
        run = self.system.run

        def dpkg_fails(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            if args[:1] == ["dpkg"] and "--install" in args:
                self.system.commands.append(list(args))
                return subprocess.CompletedProcess(args, 1, "", "")
            return run(args, **kwargs)

        with mock.patch.object(apt, "run_command", dpkg_fails):
            self.assertFalse(apt.install_alone("caramos-ota", NEW))


class SelfUpdateTests(Faked):
    """cli.self_update_ota_if_needed when apt-get refuses the install."""

    def setUp(self) -> None:
        super().setUp()
        self.done: list = []
        self.held: set[str] = set()
        self.busy = False
        for target, name, value in (
                (rollout, "URL", ""),
                (cli, "installed_version", lambda _name: self.system.packages["caramos-ota"][1]),
                (cli, "candidate_version", lambda _name: NEW),
                (cli, "install_packages", lambda packages, **_options: self.done.append(packages) or False),
                (cli, "is_installed", lambda name, version="": self.system.packages[name][:2] == ("ii", version)),
                (cli, "package_status", lambda name: self.system.packages[name][:2]),
                (cli, "repairable_packages", list),
                (cli, "broken_packages", lambda: ["pkexec"]),
                (cli, "held_packages", lambda: self.held),
                (cli, "finish_interrupted_dpkg", lambda: True),
                (cli, "update_installed_app_center", lambda: self.done.append("App Center")),
                (auto_update, "apt_busy", lambda *_locks: self.busy),
                (cli.os, "execv", lambda _path, arguments: self.done.append(("restart", arguments)))):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.dict(os.environ, {rollout.URL_ENV: "", rollout.BUCKET_ENV: "50"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def update(self, **options: object) -> int | None:
        self.out, self.err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err), \
                mock.patch.object(cli, "log_warn", self.warnings.append):
            try:
                cli.self_update_ota_if_needed(skip_self_update=False, reexec_args=RESTART, **options)
            except SystemExit as exit_:
                return exit_.code
        return None

    def test_apt_refuses_and_caramos_ota_goes_in(self) -> None:
        self.assertIsNone(self.update())
        self.assertEqual(("ii", NEW), self.system.packages["caramos-ota"][:2])
        self.assertEqual([[f"caramos-ota={NEW}"], "App Center", ("restart", RESTART)], self.done)
        self.assertIn(f"apt refused the update, and caramos-ota {NEW} went in with dpkg alone; these packages are "
                      "broken: pkexec", self.warnings)
        self.assertIn("these packages are not fully installed: pkexec", self.out.getvalue())

    def test_it_needs_no_other_new_module(self) -> None:
        """unfinished, rollout and release_packages raise SyntaxError when they load: caramos-ota still goes in."""

        names = ("caramos_ota.unfinished", "caramos_ota.rollout", "caramos_ota.release_packages", "caramos_ota.machine")

        class Broken(importlib.abc.MetaPathFinder, importlib.abc.Loader):
            def find_spec(self, name: str, path: object = None, target: object = None) -> object:
                return importlib.util.spec_from_loader(name, self) if name in names else None

            def exec_module(self, module: object) -> None:
                raise SyntaxError("made up")

        with mock.patch.dict(sys.modules), mock.patch.object(sys, "meta_path", [Broken(), *sys.meta_path]), \
                contextlib.ExitStack() as stack:
            for name in names:
                sys.modules.pop(name, None)
                short = name.rpartition(".")[2]
                if hasattr(caramos_ota, short):
                    stack.callback(setattr, caramos_ota, short, getattr(caramos_ota, short))
                    delattr(caramos_ota, short)
            self.assertIsNone(self.update(repair=True))
            self.assertEqual([], [name for name in names if name in sys.modules])
        self.assertEqual(("ii", NEW), self.system.packages["caramos-ota"][:2])
        self.assertIn(("restart", RESTART), self.done)

    def test_not_while_apt_is_busy(self) -> None:
        self.busy = True
        self.assertEqual(EXIT_APT_BUSY, self.update())
        self.assertEqual([], self.system.downloads)
        self.assertEqual(OLD, self.system.packages["caramos-ota"][1])

    def test_not_on_wait(self) -> None:
        with mock.patch.object(rollout, "decide", return_value=rollout.Decision(False, "rollout")), \
                mock.patch.object(rollout, "remember_wait"):
            self.assertIsNone(self.update())
        self.assertEqual([], [step for step in self.done if isinstance(step, list)])
        self.assertEqual([], self.system.downloads)

    def test_a_hold_on_caramos_ota_is_kept(self) -> None:
        """Set while apt-get was at work: before that, a hold makes the check go on without caramos-ota
        (test_self_update_gate.py). apt-mark showhold can fail and name nothing: then dpkg tells."""

        for held, state in (({"caramos-ota"}, "ii"), (set(), "hi")):
            with self.subTest(held=held, state=state):
                self.held, self.done = set(), []
                self.system.packages["caramos-ota"] = ("ii", OLD, OTA_DEPENDS)

                def install(packages: list[str], held: set[str] = held, state: str = state, **_options: object) -> bool:
                    self.held = held
                    self.system.packages["caramos-ota"] = (state, OLD, OTA_DEPENDS)
                    return False

                with mock.patch.object(cli, "log_info") as info, mock.patch.object(cli, "install_packages", install):
                    self.assertEqual(EXIT_APT, self.update())
                self.assertEqual(([], []), (self.system.downloads, self.system.dpkg_installs))
                self.assertIn(mock.call("caramos-ota is on hold: it is not installed with dpkg alone"), info.mock_calls)
                self.assertIn("Failed to update caramos-ota", self.out.getvalue())
                self.assertEqual(OLD, self.system.packages["caramos-ota"][1])

    def test_a_failed_download_is_todays_error(self) -> None:
        self.system.download_exit = 100
        self.assertEqual(EXIT_APT, self.update())
        self.assertEqual([], self.system.dpkg_installs)
        self.assertIn("Failed to update caramos-ota", self.out.getvalue())

    def test_a_missing_dependency_is_todays_error(self) -> None:
        self.system.files[f"caramos-ota={NEW}"] = f"{OTA_DEPENDS}, libnew"
        self.assertEqual(EXIT_APT, self.update())
        self.assertEqual([], self.system.dpkg_installs)


class ImportTests(unittest.TestCase):
    def test_install_alone_is_in_apt_and_loads_nothing_new(self) -> None:
        """apt.py loads at the start of 1.6 already; the functions of the last way in import nothing inside."""

        source = Path(apt.__file__).read_text(encoding="utf-8")
        for function in ("install_alone", "install_file", "_alternative_met", "relation_clauses", "deb_file_name"):
            body = source.partition(f"\ndef {function}(")[2].partition("\ndef ")[0]
            self.assertTrue(body, function)
            self.assertNotRegex(body, r"\bimport\b", function)


if __name__ == "__main__":
    unittest.main()
