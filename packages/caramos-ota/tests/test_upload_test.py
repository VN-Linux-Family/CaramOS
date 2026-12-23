"""`make upload-test N=<n>` sends caramos-ota test builds to the test PPA only (round-5 review B1, owner 21/12).

caramos-ota is on every machine and updates itself from the main PPA every day, so a test build there would reach
almost every machine within a day. upload-test builds HEAD as <1.7 version>~test<n>-0caramos1 in a copy and uploads it
to ppa:vietnamlinuxfamily/caram-os-test, written out in the recipe, once that PPA exists.

RecipeTests run the real recipe of a copy of the Makefile in a small git repository made for each test (the recipe
builds `git archive HEAD`). The PATH starts with stand-ins for dpkg-buildpackage, python3, debsign, dput and gpg,
followed only by the real tools the recipe needs: nothing is built, signed or uploaded, and Launchpad is never asked.
The python3 stand-in runs the real tools/build/stamp_test_build.py, which stamps the version (one implementation for
every branch build), and answers for the PPA check itself. The stand-in dpkg-buildpackage writes a .changes from the
copy's changelog; RealSourceBuildTests runs the real dpkg-buildpackage -S on a minimal package instead. The PPA
check's own tests talk to a server on 127.0.0.1. Launchpad's builder has no git, so there these tests skip.
"""

from __future__ import annotations

import contextlib
import http.server
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

PACKAGE_DIR = Path(__file__).resolve().parents[1]
MAKEFILE = PACKAGE_DIR / "Makefile"
HELPER = PACKAGE_DIR / "tools" / "test-ppa-exists.py"
# The one stamping implementation of the repository (tools/build/README.md); upload-test runs it on its copy.
STAMP = PACKAGE_DIR.parents[1] / "tools" / "build" / "stamp_test_build.py"
TEST_PPA = "ppa:vietnamlinuxfamily/caram-os-test"
MAIN_PPA = "ppa:vietnamlinuxfamily/caram-os"
TEST_PPA_API = "https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu/caram-os-test"
MISSING_MESSAGE = "Error: ppa:vietnamlinuxfamily/caram-os-test does not exist yet: the owner creates it first"
NO_ANSWER_MESSAGE = "Error: Launchpad did not answer about ppa:vietnamlinuxfamily/caram-os-test: try again later"
USAGE = "Usage: make upload-test N=<n>"

OTA_CHANGELOG = (
    "caramos-ota (1.5.4.12-0caramos1) noble; urgency=medium\n\n  * Test.\n\n"
    " -- Test <test@example.invalid>  Mon, 21 Dec 2026 10:00:00 +0000\n"
)


def desktop_changelog(version: str) -> str:
    return (
        f"caramos-desktop ({version}) noble; urgency=medium\n\n  * Test.\n\n"
        " -- Test <test@example.invalid>  Mon, 21 Dec 2026 10:00:00 +0000\n"
    )


# The only real tools on the PATH of RecipeTests, after the stand-ins (head: the Makefile reads the latest tag).
REAL_TOOLS = ("bash", "git", "tar", "mktemp", "rm", "sed", "head")
NO_TOOLS = "make or git is not installed (Launchpad's builder has no git)"
HAVE_TOOLS = bool(shutil.which("make")) and all(shutil.which(tool) for tool in REAL_TOOLS)

STAND_IN = """#!/bin/bash
printf '%s\\n' "${0##*/} $*" >> "$STAND_IN_LOG"
"""
# Writes ../caramos-ota_<changelog version>_source.changes; STAND_IN_VERSION and STAND_IN_SOURCE change its fields.
DPKG_BUILDPACKAGE = (
    STAND_IN
    + """version=$(sed -n '1s/^[^ ]* (\\(.*\\)).*/\\1/p' debian/changelog)
printf 'Format: 1.8\\nSource: %s\\nVersion: %s\\nDistribution: noble\\n' "${STAND_IN_SOURCE:-caramos-ota}" \\
  "${STAND_IN_VERSION:-$version}" > "../caramos-ota_${version}_source.changes"
"""
)
# The stamping tool is run for real; any other python3 command is the PPA check, which answers STAND_IN_HELPER_EXIT.
PYTHON3 = (
    STAND_IN
    + """if [[ "${2:-}" == */tools/build/stamp_test_build.py ]]; then exec "$REAL_PYTHON3" "$@"; fi
exit "${STAND_IN_HELPER_EXIT:-0}"
"""
)
GPG = STAND_IN + "exit 1\n"


def clean_env() -> dict[str, str]:
    # A `make` above this one passes its flags and level down; these runs must not inherit them.
    return {
        name: value
        for name, value in os.environ.items()
        if name not in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES", "PPA", "N")
    }


def git(repo: Path, *args: str) -> None:
    env = dict(clean_env(), HOME=str(repo / "no-home"), GIT_CONFIG_NOSYSTEM="1", LC_ALL="C.UTF-8")
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True, text=True, env=env,
    )


class Fixture:
    """A git repository with packages/caramos-ota (the real Makefile) and packages/caramos-desktop/debian/changelog."""

    def __init__(self, folder: Path, desktop_version: str | None = "1.7.0-0caramos1",
                 ota_debian: dict[str, str] | None = None) -> None:
        self.repo = folder / "repo"
        self.ota = self.repo / "packages" / "caramos-ota"
        (self.ota / "debian").mkdir(parents=True)
        (self.ota / "tools").mkdir()
        shutil.copy(MAKEFILE, self.ota / "Makefile")
        if HELPER.exists():
            shutil.copy(HELPER, self.ota / "tools" / HELPER.name)
        (self.repo / "tools" / "build").mkdir(parents=True)
        shutil.copy(STAMP, self.repo / "tools" / "build" / STAMP.name)
        self.stamp = self.repo / "tools" / "build" / STAMP.name
        for name, text in (ota_debian or {"changelog": OTA_CHANGELOG}).items():
            path = self.ota / "debian" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            if name == "rules":
                path.chmod(0o755)
        if desktop_version is not None:
            desktop = self.repo / "packages" / "caramos-desktop" / "debian"
            desktop.mkdir(parents=True)
            (desktop / "changelog").write_text(desktop_changelog(desktop_version))
        git(self.repo, "init", "-q")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "fixture")
        self.changelog = (self.ota / "debian" / "changelog").read_text()


@unittest.skipUnless(HAVE_TOOLS, NO_TOOLS)
class RecipeTests(unittest.TestCase):
    """The recipe, run for real with stand-ins: what reaches debsign and dput."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="caramos-ota-upload-test-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        stand_ins, tools = self.folder / "stand-ins", self.folder / "tools"
        stand_ins.mkdir()
        tools.mkdir()
        for name, script in (
            ("dpkg-buildpackage", DPKG_BUILDPACKAGE),
            ("python3", PYTHON3),
            ("debsign", STAND_IN),
            ("dput", STAND_IN),
            ("gpg", GPG),
        ):
            (stand_ins / name).write_text(script)
            (stand_ins / name).chmod(0o755)
        for tool in REAL_TOOLS:
            (tools / tool).symlink_to(shutil.which(tool))
        self.path = f"{stand_ins}{os.pathsep}{tools}"
        self.log = self.folder / "log"
        for tool in ("dpkg-buildpackage", "python3", "debsign", "dput", "gpg"):
            self.assertEqual(shutil.which(tool, path=self.path), str(stand_ins / tool))

    def run_recipe(self, *args: str, fixture: Fixture | None = None, dry_run: bool = False,
                   extra_env: dict[str, str] | None = None, **stand_in: str) -> tuple[subprocess.CompletedProcess[str], list[str]]:
        fixture = fixture or Fixture(self.folder / "f")
        self.fixture = fixture
        env = clean_env()
        env.update(PATH=self.path, HOME="/sbuild-nonexistent", LC_ALL="C.UTF-8", STAND_IN_LOG=str(self.log),
                   REAL_PYTHON3=sys.executable)
        env.update({f"STAND_IN_{name.upper()}": value for name, value in stand_in.items()})
        env.update(extra_env or {})
        self.log.unlink(missing_ok=True)
        command = [shutil.which("make"), "--no-print-directory", "-C", str(fixture.ota), "upload-test", *args]
        if dry_run:
            command.insert(1, "-n")
        result = subprocess.run(command, capture_output=True, text=True, env=env, check=False)
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return result, calls

    def assert_untouched(self) -> None:
        self.assertEqual((self.fixture.ota / "debian" / "changelog").read_text(), self.fixture.changelog)
        status = subprocess.run(["git", "-C", str(self.fixture.repo), "status", "--porcelain"],
                                capture_output=True, text=True, check=True, env=clean_env())
        self.assertEqual(status.stdout, "")

    def assert_refused(self, result: subprocess.CompletedProcess[str], calls: list[str],
                       called: list[str], message: str) -> None:
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(message, result.stderr)
        self.assertEqual([call.split()[0] for call in calls], called)
        self.assert_untouched()

    # --- N -----------------------------------------------------------------------------------------------------------

    def test_refuses_without_n(self) -> None:
        result, calls = self.run_recipe()
        self.assert_refused(result, calls, [], USAGE)

    def test_refuses_n_not_a_positive_integer(self) -> None:
        fixture = Fixture(self.folder / "f")
        for value in ("", "0", "abc", "a", "-1", "1a", "1 2", "01", "1~x"):
            with self.subTest(N=value):
                result, calls = self.run_recipe(f"N={value}", fixture=fixture)
                self.assert_refused(result, calls, [], USAGE)

    def test_dry_run_refuses_a_wrong_n_too(self) -> None:
        result, calls = self.run_recipe("N=0", dry_run=True)
        self.assert_refused(result, calls, [], USAGE)

    # --- the upload ---------------------------------------------------------------------------------------------------

    def test_uploads_to_the_test_ppa(self) -> None:
        result, calls = self.run_recipe("N=3")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([call.split()[0] for call in calls],
                         ["python3", "dpkg-buildpackage", "python3", "debsign", "dput"])
        self.assertRegex(calls[0], rf"^python3 -I {re.escape(str(self.fixture.stamp))} --tree /\S+ --n 3$")
        self.assertIn("caramos-ota 1.7.0~test3-0caramos1", result.stdout)
        self.assertEqual(calls[1], "dpkg-buildpackage -S -us -uc -d")
        self.assertEqual(calls[2], f"python3 -I {self.fixture.ota / 'tools' / HELPER.name}")
        changes = "../caramos-ota_1.7.0~test3-0caramos1_source.changes"
        self.assertEqual(calls[3], f"debsign -kledungb11@gmail.com {changes}")
        # Only the system's dput.cf: a [ppa] stanza in the person's own ~/.dput.cf would decide where "ppa:" goes.
        self.assertEqual(calls[4], f"dput -c /etc/dput.cf {TEST_PPA} {changes}")
        self.assertNotIn(MAIN_PPA + " ", "\n".join(calls))
        self.assert_untouched()

    def test_n_is_the_test_number(self) -> None:
        result, calls = self.run_recipe("N=12")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[-1], f"dput -c /etc/dput.cf {TEST_PPA} ../caramos-ota_1.7.0~test12-0caramos1_source.changes")

    def test_base_comes_from_the_caramos_desktop_changelog(self) -> None:
        for version in ("1.7.2-0caramos1", "1.7.2-0caramos2"):  # the second: caramos-desktop was built again
            with self.subTest(version):
                result, calls = self.run_recipe("N=1", fixture=Fixture(self.folder / version, desktop_version=version))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls[-1],
                                 f"dput -c /etc/dput.cf {TEST_PPA} ../caramos-ota_1.7.2~test1-0caramos1_source.changes")

    def test_ppa_on_the_command_line_is_ignored(self) -> None:
        fixture = Fixture(self.folder / "f")
        for args in (("PPA=" + MAIN_PPA,), ("PPA=ppa:example/other",)):
            with self.subTest(args=args):
                result, calls = self.run_recipe("N=1", *args, fixture=fixture)
                self.assertEqual(result.returncode, 0, result.stderr)
                uploads = [call for call in calls if call.startswith("dput ")]
                self.assertEqual(len(uploads), 1, calls)
                self.assertEqual(uploads[0].split()[3], TEST_PPA)

    def test_ppa_in_the_environment_is_ignored(self) -> None:
        result, calls = self.run_recipe("N=1", extra_env={"PPA": MAIN_PPA})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[-1].split()[:4], ["dput", "-c", "/etc/dput.cf", TEST_PPA])

    # --- refusals before signing --------------------------------------------------------------------------------------

    def test_refuses_when_the_test_ppa_is_missing(self) -> None:
        result, calls = self.run_recipe("N=1", helper_exit="1")
        self.assert_refused(result, calls, ["python3", "dpkg-buildpackage", "python3"], MISSING_MESSAGE)
        self.assertNotIn(NO_ANSWER_MESSAGE, result.stderr)

    def test_refuses_when_launchpad_does_not_answer(self) -> None:
        fixture = Fixture(self.folder / "f")
        for helper_exit in ("2", "3", "127"):
            with self.subTest(helper_exit=helper_exit):
                result, calls = self.run_recipe("N=1", fixture=fixture, helper_exit=helper_exit)
                self.assert_refused(result, calls, ["python3", "dpkg-buildpackage", "python3"], NO_ANSWER_MESSAGE)
                self.assertNotIn(MISSING_MESSAGE, result.stderr)

    def test_refuses_a_changes_file_without_test(self) -> None:
        result, calls = self.run_recipe("N=1", version="1.7.0-0caramos1")
        self.assert_refused(result, calls, ["python3", "dpkg-buildpackage"], "without ~test")

    def test_refuses_another_source(self) -> None:
        result, calls = self.run_recipe("N=1", source="caramos-desktop")
        self.assert_refused(result, calls, ["python3", "dpkg-buildpackage"],
                            "is the source caramos-desktop, not caramos-ota")

    def test_refuses_a_base_with_a_tilde(self) -> None:
        result, calls = self.run_recipe("N=1", fixture=Fixture(self.folder / "f", desktop_version="1.7.0~rc1-0caramos1"))
        # The stamping tool refuses (exit 2), before anything is built.
        self.assert_refused(result, calls, ["python3"], "Error: the 1.7 version 1.7.0~rc1 in packages/caramos-desktop")

    def test_refuses_an_unreadable_base(self) -> None:
        for name, version in (("missing", None), ("other-revision", "1.7.0-0ubuntu1"), ("not-a-number", "next-0caramos1")):
            with self.subTest(name=name):
                fixture = Fixture(self.folder / name, desktop_version=version)
                result, calls = self.run_recipe("N=1", fixture=fixture)
                self.assert_refused(result, calls, ["python3"],
                                    "Error: cannot read the 1.7 version from packages/caramos-desktop")


# --- the real dpkg-buildpackage -S on a minimal caramos-ota ----------------------------------------------------------

MINIMAL_DEBIAN = {
    "changelog": OTA_CHANGELOG,
    "control": (
        "Source: caramos-ota\nSection: admin\nPriority: optional\nMaintainer: Test <test@example.invalid>\n"
        "Build-Depends: debhelper-compat (= 13)\nStandards-Version: 4.6.2\nRules-Requires-Root: no\n\n"
        "Package: caramos-ota\nArchitecture: all\nDescription: test\n test\n"
    ),
    # dh_auto_clean would run the Makefile's `make clean`, whose testkit this minimal package does not have.
    "rules": "#!/usr/bin/make -f\n%:\n\tdh $@\n\noverride_dh_auto_clean:\n",
    "source/format": "3.0 (native)\n",
}


@unittest.skipUnless(HAVE_TOOLS and shutil.which("dpkg-buildpackage") and shutil.which("dh"),
                     NO_TOOLS + ", or dpkg-dev/debhelper is not installed")
class RealSourceBuildTests(unittest.TestCase):
    """The checks read a .changes that dpkg-buildpackage really wrote."""

    def test_real_source_package_reaches_the_test_ppa(self) -> None:
        folder = Path(tempfile.mkdtemp(prefix="caramos-ota-upload-test-"))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        stand_ins = folder / "stand-ins"
        stand_ins.mkdir()
        log = folder / "log"
        for name, script in (("python3", PYTHON3), ("debsign", STAND_IN), ("dput", STAND_IN), ("gpg", GPG)):
            (stand_ins / name).write_text(script)
            (stand_ins / name).chmod(0o755)
        fixture = Fixture(folder, ota_debian=MINIMAL_DEBIAN)
        env = clean_env()
        env.update(PATH=f"{stand_ins}{os.pathsep}{os.environ.get('PATH', '/usr/bin:/bin')}",
                   HOME="/sbuild-nonexistent", LC_ALL="C.UTF-8", STAND_IN_LOG=str(log), REAL_PYTHON3=sys.executable)
        result = subprocess.run(
            [shutil.which("make"), "--no-print-directory", "-C", str(fixture.ota), "upload-test", "N=2"],
            capture_output=True, text=True, env=env, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = log.read_text().splitlines()
        self.assertEqual([call.split()[0] for call in calls], ["python3", "python3", "debsign", "dput"])
        self.assertEqual(calls[-1], f"dput -c /etc/dput.cf {TEST_PPA} ../caramos-ota_1.7.0~test2-0caramos1_source.changes")
        self.assertEqual((fixture.ota / "debian" / "changelog").read_text(), OTA_CHANGELOG)


# --- tools/test-ppa-exists.py -----------------------------------------------------------------------------------------


def load_helper():
    spec = importlib.util.spec_from_file_location("test_ppa_exists", HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ARCHIVE = {
    "name": "caram-os-test",
    "reference": "~vietnamlinuxfamily/ubuntu/caram-os-test",
    "self_link": TEST_PPA_API,
}


class FakeLaunchpad(http.server.BaseHTTPRequestHandler):
    # Set by each test: path -> (status, headers, body). Paths not listed answer 404.
    answers: dict[str, tuple[int, dict[str, str], bytes]] = {}
    requested: list[str] = []
    delay = 0.0

    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        type(self).requested.append(self.path)
        if self.delay:
            time.sleep(self.delay)
        status, headers, body = self.answers.get(self.path, (404, {}, b'{"error": "Not Found"}'))
        self.send_response(status)
        for name, value in {"Content-Length": str(len(body)), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        with contextlib.suppress(ConnectionError):  # the slow-server test's client is gone by now
            self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


class TestPpaExistsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.helper = load_helper()
        FakeLaunchpad.answers = {}
        FakeLaunchpad.requested = []
        FakeLaunchpad.delay = 0.0
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeLaunchpad)
        self.server.daemon_threads = True
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        # No proxy may stand between the helper and the fake server.
        proxies = {name: value for name, value in os.environ.items() if "proxy" not in name.lower()}
        patcher = mock.patch.dict(os.environ, proxies, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def check(self, path: str = "/archive", answer: tuple[int, dict[str, str], bytes] | None = None) -> tuple[int, str]:
        if answer is not None:
            FakeLaunchpad.answers[path] = answer
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.helper.check(self.base + path)
        return code, stderr.getvalue()

    def test_the_query_is_the_test_ppa(self) -> None:
        self.assertEqual(self.helper.URL, TEST_PPA_API)
        with mock.patch.object(self.helper, "check", return_value=0) as check:
            self.assertEqual(self.helper.main(), 0)
        check.assert_called_once_with()
        self.assertEqual(self.helper.check.__defaults__, (TEST_PPA_API,))

    def test_exists(self) -> None:
        code, stderr = self.check(answer=(200, {"Content-Type": "application/json"}, json.dumps(ARCHIVE).encode()))
        self.assertEqual(code, 0, stderr)
        self.assertEqual(FakeLaunchpad.requested, ["/archive"])

    def test_missing(self) -> None:
        code, stderr = self.check(answer=(404, {}, b"Object: <Person vietnamlinuxfamily>, name: 'caram-os-test'"))
        self.assertEqual(code, 1, stderr)
        self.assertIn("does not exist", stderr)

    def test_other_statuses_are_no_answer(self) -> None:
        for status in (500, 502, 503, 401, 403, 410):
            with self.subTest(status=status):
                code, stderr = self.check(f"/s{status}", (status, {}, b"oops"))
                self.assertEqual(code, 2, stderr)

    def test_a_redirect_is_not_followed(self) -> None:
        for status in (301, 302, 303, 307):
            with self.subTest(status=status):
                FakeLaunchpad.answers["/elsewhere"] = (200, {}, json.dumps(ARCHIVE).encode())
                FakeLaunchpad.requested = []
                code, stderr = self.check(f"/r{status}", (status, {"Location": self.base + "/elsewhere"}, b""))
                self.assertEqual(code, 2, stderr)
                self.assertEqual(FakeLaunchpad.requested, [f"/r{status}"])

    def test_an_answer_that_is_not_the_test_ppa_is_no_answer(self) -> None:
        for body in (
            b"<html>Launchpad is down for maintenance</html>",
            b"\xff\xfe",
            b"[]",
            b"{}",
            json.dumps(dict(ARCHIVE, name="caram-os", reference="~vietnamlinuxfamily/ubuntu/caram-os")).encode(),
            json.dumps(dict(ARCHIVE, reference="~someone/ubuntu/caram-os-test")).encode(),
        ):
            with self.subTest(body=body):
                code, stderr = self.check("/odd", (200, {}, body))
                self.assertEqual(code, 2, stderr)

    def test_an_answer_cut_short_is_no_answer(self) -> None:
        # The connection closes in the middle of the body (http.client.IncompleteRead, not an OSError). A traceback
        # would exit 1, which the Makefile reads as "the PPA does not exist yet".
        code, stderr = self.check(answer=(200, {"Content-Length": "9999"}, b'{"name": "caram'))
        self.assertEqual(code, 2, stderr)
        self.assertRegex(stderr, r"^test-ppa-exists: .*IncompleteRead")

    def test_no_server_is_no_answer(self) -> None:
        with socket_closed_port() as port:
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = self.helper.check(f"http://127.0.0.1:{port}/archive")
        self.assertEqual(code, 2, stderr.getvalue())

    def test_a_slow_server_is_no_answer(self) -> None:
        FakeLaunchpad.delay = 1.0
        with mock.patch.object(self.helper, "TIMEOUT", 0.2):
            code, stderr = self.check(answer=(200, {}, json.dumps(ARCHIVE).encode()))
        self.assertEqual(code, 2, stderr)

    def test_main_returns_the_answer(self) -> None:
        for code in (0, 1, 2):
            with self.subTest(code=code), mock.patch.object(self.helper, "check", return_value=code):
                self.assertEqual(self.helper.main(), code)


@contextlib.contextmanager
def socket_closed_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    yield port


if __name__ == "__main__":
    unittest.main()
