"""`make upload-test` uploads caramos-desktop test builds to the main PPA, and only while that is safe (PKG-08, qa 2.7).

Owner decision 20/12: no test PPA yet. Test builds of caramos-desktop go to ppa:vietnamlinuxfamily/caram-os while no
released caramos-desktop (a version without ~test) is there, so no machine has one to upgrade. The recipe refuses any
other source, and tools/released-on-ppa.py refuses, before signing, once a released version is there or when
Launchpad does not answer.

The Makefile checks run `make -n`: make prints the recipe without running it. RecipeRunTests runs the recipe for real
with a PATH that holds stand-ins for dpkg-buildpackage, python3, debsign and dput and only the real tools the recipe
needs, so nothing is built, signed or uploaded. The python3 stand-in runs the real tools/build/stamp_test_build.py, the
one stamping implementation of every branch build, and answers for the PPA check itself. The helper's tests replace
urlopen: no test uses the network.
"""

from __future__ import annotations

import contextlib
import http.client
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

PACKAGE_DIR = Path(__file__).resolve().parents[1]
HELPER = PACKAGE_DIR / "tools" / "released-on-ppa.py"
STAMP = PACKAGE_DIR.parents[1] / "tools" / "build" / "stamp_test_build.py"
STAMP_CALL = f"python3 -I '{STAMP}' --tree \"$tree\" --n "
MAIN_PPA = "ppa:vietnamlinuxfamily/caram-os"
TEST_PPA_NAME = "caram-os-test"
QUERY = (
    "https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu/caram-os"
    "?ws.op=getPublishedSources&source_name=caramos-desktop&exact_match=true"
)
NO_MAKE = "make is not installed"
# The only real tools on the PATH of RecipeRunTests: debsign and dput can never be the real ones.
REAL_TOOLS = ("bash", "git", "tar", "mktemp", "rm", "sed", "cat", "tty")


def make_dry_run(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    run_env = dict(os.environ if env is None else env)
    # A `make test` above this one passes its flags and level down; the dry run must not inherit them.
    for name in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES"):
        run_env.pop(name, None)
    return subprocess.run(
        ["make", "-n", "--no-print-directory", "-C", str(PACKAGE_DIR), "upload-test", *args],
        capture_output=True,
        text=True,
        env=run_env,
        check=False,
    )


def command_arguments(output: str, command: str) -> list[list[str]]:
    """The arguments of every `command` in the printed recipe."""
    found = []
    for line in output.splitlines():
        if command not in line:
            continue
        words = shlex.split(line.rstrip("\\"))
        if command in words:
            found.append(words[words.index(command) + 1 :])
    return found


def line_index(output: str, text: str) -> int:
    for index, line in enumerate(output.splitlines()):
        if text in line:
            return index
    raise AssertionError(f"no line has {text!r}:\n{output}")


@unittest.skipUnless(shutil.which("make"), NO_MAKE)
class UploadTestTests(unittest.TestCase):
    def assert_refused(self, *args: str) -> None:
        result = make_dry_run(*args)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("N=", result.stderr)
        self.assertNotIn("dput", result.stdout)

    def assert_main_ppa_only(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stderr)
        uploads = command_arguments(result.stdout, "dput")
        self.assertEqual(len(uploads), 1, result.stdout)
        # dput -c <config> <host> <changes>: the host is the PPA. Only the system's config: a [ppa] stanza in the
        # person's own ~/.dput.cf would decide where "ppa:..." goes.
        self.assertEqual(uploads[0][:3], ["-c", "/etc/dput.cf", MAIN_PPA], uploads[0])
        self.assertEqual(len(uploads[0]), 4, uploads[0])
        self.assertNotIn(TEST_PPA_NAME, result.stdout)

    def test_refuses_without_n(self) -> None:
        self.assert_refused()

    def test_refuses_n_not_a_positive_integer(self) -> None:
        for value in ("", "0", "abc", "a", "-1", "1a", "1 2", "01"):
            with self.subTest(N=value):
                self.assert_refused(f"N={value}")

    def test_uploads_to_main_ppa(self) -> None:
        result = make_dry_run("N=1")
        self.assert_main_ppa_only(result)
        # The version is stamped by the tool, with the N of the command line.
        self.assertIn(STAMP_CALL + "'1'", result.stdout)

    def test_ppa_variable_is_ignored(self) -> None:
        env = dict(os.environ, PPA="ppa:vietnamlinuxfamily/" + TEST_PPA_NAME)
        self.assert_main_ppa_only(make_dry_run("N=1", env=env))
        self.assert_main_ppa_only(make_dry_run("N=1", "PPA=ppa:example/other", env=env))

    def test_checks_come_before_signing(self) -> None:
        output = make_dry_run("N=1").stdout
        sign = line_index(output, "debsign")
        self.assertLess(sign, line_index(output, "dput"))
        self.assertLess(line_index(output, STAMP_CALL), line_index(output, "dpkg-buildpackage -S"))
        self.assertLess(line_index(output, "*'~test1-0caramos1'"), sign)
        self.assertLess(line_index(output, "!= caramos-desktop ]]"), sign)
        self.assertLess(line_index(output, f"python3 -I '{HELPER}'"), sign)
        self.assertIn(f"if ! python3 -I '{HELPER}'; then", output)

    def test_source_name_is_written_out(self) -> None:
        # PACKAGE set on the command line changes the archived folder, not the source the recipe accepts.
        output = make_dry_run("N=1", "PACKAGE=caramos-ota").stdout
        self.assertIn('[[ "$source" != caramos-desktop ]]', output)
        self.assertEqual(command_arguments(output, "dput")[0][2], MAIN_PPA)

    def test_help_says_uncommitted_changes_are_left_out(self) -> None:
        result = subprocess.run(["make", "--no-print-directory", "-C", str(PACKAGE_DIR), "help"],
                                capture_output=True, text=True, check=True)
        text = " ".join(result.stdout.split("make upload-test", 1)[1].split("make clean", 1)[0].split())
        self.assertIn("uncommitted changes are left out", text)


STAND_IN = """#!/bin/bash
printf '%s\\n' "${0##*/} $*" >> "$STAND_IN_LOG"
"""
DEBSIGN = STAND_IN + """printf '%s' "${GPG_TTY-unset}" > "$STAND_IN_LOG.gpg-tty"
"""
DPKG_BUILDPACKAGE = (
    STAND_IN
    + """version=${STAND_IN_VERSION:-$(sed -n '1s/^[^ ]* (\\(.*\\)).*/\\1/p' debian/changelog)}
printf 'Source: %s\\nVersion: %s\\n' "$STAND_IN_SOURCE" "$version" > "../caramos-desktop_${version}_source.changes"
"""
)
# The stamping tool is run for real; any other python3 command is the PPA check, which answers STAND_IN_HELPER_EXIT.
PYTHON3 = (
    STAND_IN
    + """if [[ "${2:-}" == */tools/build/stamp_test_build.py ]]; then exec "$REAL_PYTHON3" "$@"; fi
exit "$STAND_IN_HELPER_EXIT"
"""
)


def changelog_base() -> str:
    """<v> of the newest <v>-0caramos1 entry of this package's changelog."""
    text = (PACKAGE_DIR / "debian" / "changelog").read_text(encoding="utf-8")
    return re.search(r"^caramos-desktop \((\d+(?:\.\d+)+)-0caramos1\)", text, re.MULTILINE)[1]


@unittest.skipUnless(shutil.which("make") and all(shutil.which(tool) for tool in REAL_TOOLS), NO_MAKE)
class RecipeRunTests(unittest.TestCase):
    """The recipe, run for real with stand-ins: what reaches debsign and dput."""

    def setUp(self) -> None:
        folder = Path(tempfile.mkdtemp(prefix="upload-test-"))
        self.addCleanup(shutil.rmtree, folder)
        stand_ins, tools = folder / "stand-ins", folder / "tools"
        stand_ins.mkdir()
        tools.mkdir()
        for name, script in (
            ("dpkg-buildpackage", DPKG_BUILDPACKAGE),
            ("python3", PYTHON3),
            ("debsign", DEBSIGN),
            ("dput", STAND_IN),
        ):
            (stand_ins / name).write_text(script)
            (stand_ins / name).chmod(0o755)
        for tool in REAL_TOOLS:
            (tools / tool).symlink_to(shutil.which(tool))
        self.path = f"{stand_ins}:{tools}"
        self.log = folder / "log"
        for tool in ("dput", "debsign", "python3", "dpkg-buildpackage"):
            self.assertEqual(shutil.which(tool, path=self.path), str(stand_ins / tool))

    def run_recipe(self, source: str = "caramos-desktop", helper_exit: int = 0, version: str = "",
                   stdin: int = subprocess.DEVNULL,
                   extra_env: dict[str, str] | None = None) -> tuple[int, str, list[str]]:
        """The recipe with N=3; version: what the .changes file says instead of the stamped version."""
        env = {
            name: value
            for name, value in os.environ.items()
            if name not in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES", "GPG_TTY")
        }
        env.update(
            PATH=self.path,
            STAND_IN_LOG=str(self.log),
            STAND_IN_SOURCE=source,
            STAND_IN_HELPER_EXIT=str(helper_exit),
            STAND_IN_VERSION=version,
            REAL_PYTHON3=sys.executable,
            **(extra_env or {}),
        )
        result = subprocess.run(
            [shutil.which("make"), "--no-print-directory", "-s", "-C", str(PACKAGE_DIR), "upload-test", "N=3"],
            stdin=stdin,
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return result.returncode, result.stderr, calls

    def test_uploads_when_the_helper_allows(self) -> None:
        code, stderr, calls = self.run_recipe()
        self.assertEqual(code, 0, stderr)
        self.assertEqual([call.split()[0] for call in calls],
                         ["python3", "dpkg-buildpackage", "python3", "debsign", "dput"])
        self.assertRegex(calls[0], rf"^python3 -I {re.escape(str(STAMP))} --tree /\S+ --n 3$")
        self.assertEqual(calls[2], f"python3 -I {HELPER}")
        base = re.escape(changelog_base())
        self.assertRegex(
            calls[4],
            rf"^dput -c /etc/dput\.cf ppa:vietnamlinuxfamily/caram-os \.\./caramos-desktop_{base}~test3-0caramos1_",
        )

    def test_refuses_when_released_or_unknown(self) -> None:
        for helper_exit in (1, 2):
            with self.subTest(helper_exit=helper_exit):
                self.log.unlink(missing_ok=True)
                code, stderr, calls = self.run_recipe(helper_exit=helper_exit)
                self.assertNotEqual(code, 0)
                self.assertIn("test PPA", stderr)
                self.assertEqual([call.split()[0] for call in calls], ["python3", "dpkg-buildpackage", "python3"])

    def test_refuses_another_test_number(self) -> None:
        # The .changes must be the build this N asked for, not any test build, nor N as the start of a longer number.
        for version in ("1.7.0-0caramos1", "1.7.0~test1-0caramos1", "1.7.0~test31-0caramos1", "1.7.0~test3-0caramos2"):
            with self.subTest(version=version):
                self.log.unlink(missing_ok=True)
                code, stderr, calls = self.run_recipe(version=version)
                self.assertNotEqual(code, 0, calls)
                self.assertIn(f"is version {version}, not ~test3-0caramos1", stderr)
                self.assertEqual([call.split()[0] for call in calls], ["python3", "dpkg-buildpackage"])

    def gpg_tty(self) -> str:
        return Path(f"{self.log}.gpg-tty").read_text()

    def test_debsign_knows_the_terminal(self) -> None:
        # gpg asks for the passphrase on $GPG_TTY; without it a locked key fails with "Inappropriate ioctl for device".
        leader, terminal = os.openpty()
        self.addCleanup(os.close, leader)
        self.addCleanup(os.close, terminal)
        code, stderr, _calls = self.run_recipe(stdin=terminal)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(self.gpg_tty(), os.ttyname(terminal))
        # The person's own GPG_TTY wins, and without a terminal there is none (not tty's "not a tty").
        self.run_recipe(stdin=terminal, extra_env={"GPG_TTY": "/dev/pts/999"})
        self.assertEqual(self.gpg_tty(), "/dev/pts/999")
        self.run_recipe()
        self.assertEqual(self.gpg_tty(), "")

    def test_refuses_another_source(self) -> None:
        code, stderr, calls = self.run_recipe(source="caramos-ota")
        self.assertNotEqual(code, 0)
        self.assertIn("only caramos-desktop", stderr)
        self.assertEqual([call.split()[0] for call in calls], ["python3", "dpkg-buildpackage"])


# --- tools/released-on-ppa.py -----------------------------------------------------------------------------------


def load_helper():
    spec = importlib.util.spec_from_file_location("released_on_ppa", HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self) -> bytes:
        return self.body


def entry(version: str) -> dict:
    return {"source_package_name": "caramos-desktop", "source_package_version": version, "status": "Published"}


def page(*versions: str, next_link: str | None = None) -> bytes:
    answer: dict = {"start": 0, "total_size": len(versions), "entries": [entry(v) for v in versions]}
    if next_link is not None:
        answer["next_collection_link"] = next_link
    return json.dumps(answer).encode()


class ReleasedOnPpaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.helper = load_helper()
        self.requested: list[str] = []

    def run_helper(self, answers: dict[str, object] | object) -> tuple[int, str]:
        """answers: the answer to every URL, or one answer (bytes or an exception) for the first URL."""

        def urlopen(request, timeout=None):
            url = request.full_url
            self.requested.append(url)
            answer = answers.get(url, answers.get(None)) if isinstance(answers, dict) else answers
            if isinstance(answer, BaseException):
                raise answer
            if answer is None:
                raise AssertionError(f"unexpected URL {url}")
            return FakeResponse(answer)

        stderr = io.StringIO()
        with mock.patch.object(self.helper.urllib.request, "urlopen", urlopen), contextlib.redirect_stderr(stderr):
            code = self.helper.main()
        return code, stderr.getvalue()

    def test_query(self) -> None:
        self.run_helper(page())
        self.assertEqual(len(self.requested), 1)
        self.assertTrue(self.requested[0].startswith(QUERY + "&"), self.requested[0])
        self.assertIn("ws.size=300", self.requested[0])
        self.assertNotIn("status", self.requested[0])

    def test_nothing_published_is_allowed(self) -> None:
        code, stderr = self.run_helper(page())
        self.assertEqual(code, 0, stderr)
        self.assertIn("(none)", stderr)

    def test_only_test_versions_are_allowed(self) -> None:
        code, stderr = self.run_helper(page("1.7.0~test2-0caramos1", "1.7.0~test1-0caramos1"))
        self.assertEqual(code, 0, stderr)
        self.assertIn("1.7.0~test2-0caramos1 1.7.0~test1-0caramos1", stderr)

    def test_a_released_version_is_refused(self) -> None:
        code, stderr = self.run_helper(page("1.7.0~test1-0caramos1", "1.7.0-0caramos1"))
        self.assertEqual(code, 1, stderr)
        self.assertIn("released caramos-desktop on the main PPA: 1.7.0-0caramos1", stderr)

    def test_a_failed_query_is_refused(self) -> None:
        url = QUERY + "&ws.size=300"
        for error in (
            urllib.error.HTTPError(url, 503, "Service Unavailable", {}, None),
            urllib.error.HTTPError(url, 404, "Not Found", {}, None),
            urllib.error.URLError("Name or service not known"),
            TimeoutError("timed out"),
            http.client.RemoteDisconnected("Remote end closed connection without response"),
            http.client.BadStatusLine("x"),
        ):
            with self.subTest(error=error):
                code, stderr = self.run_helper(error)
                self.assertEqual(code, 2, stderr)
                self.assertIn("could not ask Launchpad", stderr)

    def test_an_answer_cut_short_is_refused(self) -> None:
        # The connection closes in the middle of the body: read() raises, not urlopen().
        response = FakeResponse(b"")
        response.read = mock.Mock(side_effect=http.client.IncompleteRead(b'{"entries"', 100))
        stderr = io.StringIO()
        with mock.patch.object(self.helper.urllib.request, "urlopen", return_value=response), \
                contextlib.redirect_stderr(stderr):
            self.assertEqual(self.helper.main(), 2)
        self.assertRegex(stderr.getvalue(), r"^released-on-ppa: could not ask Launchpad: .*IncompleteRead")

    def test_an_answer_that_does_not_parse_is_refused(self) -> None:
        for body in (
            b"<html>502 Bad Gateway</html>",
            b"\xff\xfe",
            b"[]",
            b'{"total_size": 0}',
            b'{"entries": {}}',
            b'{"entries": ["1.7.0-0caramos1"]}',
            b'{"entries": [{"status": "Published"}]}',
            b'{"entries": [{"source_package_version": 170}]}',
            json.dumps({"entries": [dict(entry("1.0"), source_package_name="caramos-ota")]}).encode(),
            page("1.7.0~test1-0caramos1", next_link="https://example.com/next"),
            page("1.7.0~test1-0caramos1", next_link=""),
        ):
            with self.subTest(body=body):
                code, stderr = self.run_helper(body)
                self.assertEqual(code, 2, stderr)

    def test_every_page_is_read(self) -> None:
        second = QUERY + "&ws.size=300&memo=300&ws.start=300"
        third = QUERY + "&ws.size=300&memo=600&ws.start=600"
        code, stderr = self.run_helper(
            {
                None: page("1.7.0~test3-0caramos1", next_link=second),
                second: page("1.7.0~test2-0caramos1", next_link=third),
                third: page("1.7.0-0caramos1"),
            }
        )
        self.assertEqual(code, 1, stderr)
        self.assertEqual(self.requested[1:], [second, third])
        self.assertIn("1.7.0~test3-0caramos1 1.7.0~test2-0caramos1 1.7.0-0caramos1", stderr)

    def test_pages_without_a_released_version_are_allowed(self) -> None:
        second = QUERY + "&ws.size=300&memo=300&ws.start=300"
        code, stderr = self.run_helper(
            {None: page("1.7.0~test2-0caramos1", next_link=second), second: page("1.7.0~test1-0caramos1")}
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(len(self.requested), 2)

    def test_endless_pages_are_refused(self) -> None:
        loop = QUERY + "&ws.size=300&memo=300&ws.start=300"
        code, stderr = self.run_helper({None: page("1.7.0~test1-0caramos1", next_link=loop)})
        self.assertEqual(code, 2, stderr)
        self.assertEqual(len(self.requested), self.helper.MAX_PAGES)


if __name__ == "__main__":
    unittest.main()
