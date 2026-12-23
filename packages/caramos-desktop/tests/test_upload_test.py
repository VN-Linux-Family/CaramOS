"""`make upload-test` uploads caramos-desktop test builds to the test PPA only (PKG-08, PKG-13, qa 2.7).

Test builds of caramos-desktop go to ppa:vietnamlinuxfamily/caram-os-test, as caramos-ota's do (plan-phase-2e.md
Task 5; until then they went to the main PPA, owner decision 20/12, when there was no test PPA). The PPA is written out
in the recipe: neither PPA= on the command line nor in the environment changes it. The recipe refuses any other source,
and before signing caramos-ota's tools/test-ppa-exists.py must find the test PPA on Launchpad: a PPA that does not exist
or a Launchpad that does not answer stops it.

The Makefile checks run `make -n`: make prints the recipe without running it. RecipeRunTests runs the recipe for real
with a PATH that holds stand-ins for dpkg-buildpackage, python3, debsign and dput and only the real tools the recipe
needs, so nothing is built, signed or uploaded, and no key is read. The python3 stand-in runs the real
tools/build/stamp_test_build.py, the one stamping implementation of every branch build, and answers for the PPA check
itself: no test uses the network. caramos-ota's tests/test_upload_test.py tests test-ppa-exists.py.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
TOP = PACKAGE_DIR.parents[1]
PPA_CHECK = TOP / "packages" / "caramos-ota" / "tools" / "test-ppa-exists.py"
STAMP = TOP / "tools" / "build" / "stamp_test_build.py"
STAMP_CALL = f"python3 -I '{STAMP}' --tree \"$tree\" --n "
TEST_PPA = "ppa:vietnamlinuxfamily/caram-os-test"
# The main PPA first: test builds must never reach it.
OTHER_PPAS = ("ppa:vietnamlinuxfamily/caram-os", "ppa:example/other")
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

    def assert_test_ppa_only(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stderr)
        uploads = command_arguments(result.stdout, "dput")
        self.assertEqual(len(uploads), 1, result.stdout)
        # dput -c <config> <host> <changes>: the host is the PPA. Only the system's config: a [ppa] stanza in the
        # person's own ~/.dput.cf would decide where "ppa:..." goes.
        self.assertEqual(uploads[0][:3], ["-c", "/etc/dput.cf", TEST_PPA], uploads[0])
        self.assertEqual(len(uploads[0]), 4, uploads[0])

    def test_refuses_without_n(self) -> None:
        self.assert_refused()

    def test_refuses_n_not_a_positive_integer(self) -> None:
        for value in ("", "0", "abc", "a", "-1", "1a", "1 2", "01"):
            with self.subTest(N=value):
                self.assert_refused(f"N={value}")

    def test_uploads_to_the_test_ppa(self) -> None:
        result = make_dry_run("N=1")
        self.assert_test_ppa_only(result)
        # The version is stamped by the tool, with the N of the command line.
        self.assertIn(STAMP_CALL + "'1'", result.stdout)

    def test_ppa_variable_is_ignored(self) -> None:
        for other in OTHER_PPAS:
            with self.subTest(PPA=other):
                env = dict(os.environ, PPA=other)
                self.assert_test_ppa_only(make_dry_run("N=1", env=env))
                self.assert_test_ppa_only(make_dry_run("N=1", f"PPA={other}", env=env))

    def test_checks_come_before_signing(self) -> None:
        output = make_dry_run("N=1").stdout
        sign = line_index(output, "debsign")
        self.assertLess(sign, line_index(output, "dput"))
        self.assertLess(line_index(output, STAMP_CALL), line_index(output, "dpkg-buildpackage -S"))
        self.assertLess(line_index(output, "*'~test1-0caramos1'"), sign)
        self.assertLess(line_index(output, "!= caramos-desktop ]]"), sign)
        self.assertLess(line_index(output, f"python3 -I '{PPA_CHECK}'"), sign)
        self.assertNotIn("released-on-ppa", output)

    def test_source_name_is_written_out(self) -> None:
        # PACKAGE set on the command line changes the archived folder, not the source the recipe accepts.
        output = make_dry_run("N=1", "PACKAGE=caramos-ota").stdout
        self.assertIn('[[ "$source" != caramos-desktop ]]', output)
        self.assertEqual(command_arguments(output, "dput")[0][2], TEST_PPA)

    def test_help_says_uncommitted_changes_are_left_out(self) -> None:
        result = subprocess.run(["make", "--no-print-directory", "-C", str(PACKAGE_DIR), "help"],
                                capture_output=True, text=True, check=True)
        text = " ".join(result.stdout.split("make upload-test", 1)[1].split("make clean", 1)[0].split())
        self.assertIn("uncommitted changes are left out", text)
        self.assertIn(TEST_PPA, text)
        self.assertNotIn("main PPA", text)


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
                   stdin: int = subprocess.DEVNULL, extra_env: dict[str, str] | None = None,
                   make_args: tuple[str, ...] = ()) -> tuple[int, str, list[str]]:
        """The recipe with N=3; version: what the .changes file says instead of the stamped version; helper_exit: the
        answer of the PPA check."""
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
            [shutil.which("make"), "--no-print-directory", "-s", "-C", str(PACKAGE_DIR), "upload-test", "N=3", *make_args],
            stdin=stdin,
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return result.returncode, result.stderr, calls

    def assert_uploaded_to_the_test_ppa(self, code: int, stderr: str, calls: list[str]) -> None:
        self.assertEqual(code, 0, stderr)
        self.assertEqual([call.split()[0] for call in calls],
                         ["python3", "dpkg-buildpackage", "python3", "debsign", "dput"])
        self.assertRegex(calls[0], rf"^python3 -I {re.escape(str(STAMP))} --tree /\S+ --n 3$")
        self.assertEqual(calls[2], f"python3 -I {PPA_CHECK}")
        base = re.escape(changelog_base())
        # The dput stand-in records its arguments: the system's config, the test PPA, this N's .changes, nothing else.
        self.assertRegex(
            calls[4],
            rf"^dput -c /etc/dput\.cf {re.escape(TEST_PPA)} \.\./caramos-desktop_{base}~test3-0caramos1_source\.changes$",
        )

    def test_goes_to_the_test_ppa_only(self) -> None:
        # The main PPA, the one place a test build must never reach, in the environment and on the command line. Two
        # real runs keep the test short; UploadTestTests.test_ppa_variable_is_ignored tries more values with `make -n`.
        main_ppa = OTHER_PPAS[0]
        for env, args in (({"PPA": main_ppa}, ()), (None, (f"PPA={main_ppa}",))):
            with self.subTest(env=env, args=args):
                self.log.unlink(missing_ok=True)
                self.assert_uploaded_to_the_test_ppa(*self.run_recipe(extra_env=env, make_args=args))

    def test_no_answer_from_launchpad_refuses(self) -> None:
        # test-ppa-exists.py: 1 = the test PPA does not exist, 2 = no answer; anything but 0 refuses (fail closed).
        for helper_exit, reason in ((1, "does not exist yet"), (2, "did not answer"), (3, "did not answer")):
            with self.subTest(helper_exit=helper_exit):
                self.log.unlink(missing_ok=True)
                code, stderr, calls = self.run_recipe(helper_exit=helper_exit)
                self.assertNotEqual(code, 0)
                self.assertIn(reason, stderr)
                self.assertIn(TEST_PPA, stderr)
                self.assertEqual([call.split()[0] for call in calls], ["python3", "dpkg-buildpackage", "python3"])
                self.assertEqual(calls[2], f"python3 -I {PPA_CHECK}")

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
        self.assertIn("is the source caramos-ota, not caramos-desktop", stderr)
        self.assertEqual([call.split()[0] for call in calls], ["python3", "dpkg-buildpackage"])


if __name__ == "__main__":
    unittest.main()
