"""`make upload` and `make upload-test` of every package: one line, one program (plan-phase-4a-release.md, Task 15).

A test build that reaches the main PPA is on almost every machine within a day and cannot be taken back, so these tests
run the real recipes: the Makefiles of this repository in a small git repository of their own, the real upload.py, the
real stamp and the real dpkg-buildpackage. dput, debsign and gpg are stand-ins, first in the PATH, that write down what
they get. The stand-in for python3 starts upload.py in a process where Launchpad and GitHub are test_upload.py's fakes:
nothing is signed or sent, and no server is asked.
"""

from __future__ import annotations

import os
import pickle
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ppa

from tests import test_upload as base

TOP = base.TOP
KEY = "someone@example.invalid"
MAIN_PPA, TEST_PPA = "ppa:vietnamlinuxfamily/caram-os", "ppa:vietnamlinuxfamily/caram-os-test"
PACKAGES = ("broadcom-sta", "caramos-artwork", "caramos-business", "caramos-canon-capt-libs", "caramos-desktop",
            "caramos-gtk-trim", "caramos-ky-so", "caramos-ota", "evdi", "fastfetch", "fcitx5", "fcitx5-lotus", "opensc", "printer-driver-captdriver", "veyon", "veyon/4.11", "xfce4-caramos-plugin",
            "xfce4-docklike-plugin", "xfce4-panel", "xfce4-settings", "xfce4-taskmanager", "xfdesktop4")
COPIED = (".gitignore", "tools/release/ppa.py", "tools/release/upload.py", "packages/series.mk",
          "packages/ubuntu-source.mk",
          *(f"packages/{folder}/Makefile" for folder in PACKAGES))

# dput is given the .changes in a folder that is gone afterwards: keep what lies beside it.
STAND_IN = """#!/bin/bash
name=${0##*/}
printf '%s\\n' "$name $*" >> "$NOTES/calls"
printf '%s' "${GPG_TTY-unset}" > "$NOTES/$name.gpg-tty"
if [[ $name == dput ]]; then
  folder=$(dirname "${@: -1}")
  cp "$folder"/*_source.changes "$folder"/*.tar.* "$NOTES/"
fi
"""
PYTHON3 = """#!/bin/bash
if [[ "${2-}" == */tools/release/upload.py ]]; then
  [[ "$1" == -I ]] || exit 99
  exec '%(python)s' -I '%(driver)s' "${@:2}"
fi
exec '%(python)s' "$@"
"""
DRIVER = """\
import pickle, sys
from pathlib import Path
program = Path(sys.argv[1])
sys.path[:0] = [str(program.parent), %(tools)r]
import ppa, upload
from tests import test_upload
assert Path(upload.__file__) == program, upload.__file__
launchpad, github = pickle.loads(Path(%(state)r).read_bytes())
ppa.fetch, upload._github_get = launchpad, github
real = upload.real_world
def world(top):
    made = real(top)
    made.now = lambda: test_upload.NOW
    return made
upload.real_world = world
sys.exit(upload.main(sys.argv[2:]))
"""
# A `make source` that writes another source or version than the changelog says.
ANOTHER_BUILD = """#!/bin/bash
printf 'dpkg-buildpackage\\n' >> "$NOTES/calls"
printf 'Format: 1.8\\nSource: %s\\nVersion: %s\\nDistribution: noble\\n' > ../x_1_source.changes
"""
RULES = "#!/usr/bin/make -f\n%:\n\t@true\n"
TESTKIT = "#!/bin/bash\nif [[ $1 == build-source ]]; then dpkg-buildpackage -S -us -uc -d; fi\n"
TOOLS = ("make", "git", "tar", "dpkg-buildpackage", "dpkg-parsechangelog")


TEMPLATE: dict[str, Path] = {}


def setUpModule() -> None:
    TEMPLATE["folder"] = Path(tempfile.mkdtemp(prefix="caramos-recipes-"))


def tearDownModule() -> None:
    shutil.rmtree(TEMPLATE["folder"], ignore_errors=True)
    TEMPLATE.clear()


def minimal_control(source: str, binaries: tuple[str, ...]) -> str:
    return (f"Source: {source}\nSection: admin\nPriority: optional\nMaintainer: Test <test@example.invalid>\n"
            "Standards-Version: 4.6.2\nRules-Requires-Root: no\n"
            + "".join(f"\nPackage: {name}\nArchitecture: all\nDescription: test\n test\n" for name in binaries))


def make_template(folder: Path) -> Path:
    """test_upload.py's repository with this repository's Makefiles and programs, and three packages that build."""

    repo = base._make_repo(folder, "1.7.0-0caramos1")
    files = {name: (TOP / name).read_text(encoding="utf-8") for name in COPIED} | base.with_the_stamp(repo)
    files["packages/caramos-ota/tools/caramos-ota-testkit.sh"] = TESTKIT
    files["packages/caramos-artwork/tools/vendor.py"] = "raise SystemExit(0)\n"
    for name, binaries in (("caramos-artwork", ("caramos-artwork",)), ("caramos-desktop", base.DESKTOP_BINARIES),
                           ("caramos-ota", ("caramos-ota",))):
        files[f"packages/{name}/debian/control"] = minimal_control(name, binaries)
        files[f"packages/{name}/debian/source/format"] = "3.0 (native)\n"
        files[f"packages/{name}/debian/rules"] = RULES
        files[f"packages/{name}/payload/file"] = "committed\n"
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if text.startswith("#!"):
            path.chmod(0o755)
    base.git(repo, "add", "-A")
    base.git(repo, "commit", "-q", "-m", "recipes")
    return repo


def clean_environment() -> dict[str, str]:
    """Without what a `make` above this one passes down."""

    return {name: value for name, value in os.environ.items()
            if name not in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES", "PPA", "N", "GPG_KEY", "GPG_TTY")}


class EveryPackage(unittest.TestCase):
    def makefiles(self) -> dict[str, str]:
        listed = subprocess.run(["git", "-C", str(TOP), "ls-files", "packages"], capture_output=True, text=True,
                                check=True).stdout.splitlines()
        texts = {name.removeprefix("packages/").removesuffix("/Makefile"): (TOP / name).read_text(encoding="utf-8")
                 for name in listed if name.endswith("/Makefile") and (TOP / name).is_file()}
        return {folder: text for folder, text in texts.items() if re.search(r"^upload[a-z-]*:", text, re.MULTILINE)}

    def test_every_upload_goes_through_the_tool(self):
        makefiles = self.makefiles()
        self.assertEqual(sorted(makefiles), sorted(PACKAGES))
        for folder, text in makefiles.items():
            with self.subTest(folder):
                self.assertNotIn("ppa:", text)
                self.assertNotRegex(text, r"(?m)^PPA\b|\$\(PPA\)")
                self.assertNotRegex(text, r"(?m)^release:")
                for line in text.splitlines():
                    if re.search(r"\b(dput|debsign)\b", line) and not line.startswith("#"):
                        self.assertIn("apt-get install", line)  # caramos-ota's setup-gpg

    @unittest.skipUnless(shutil.which("make"), "make is not installed")
    def test_the_one_line(self):
        for folder in PACKAGES:
            for target, rest in (("upload", "--ppa main"), ("upload-test", "--ppa test --n '3'")):
                with self.subTest(folder=folder, target=target):
                    result = subprocess.run(
                        ["make", "-n", "--no-print-directory", "-C", str(TOP / "packages" / folder), target, "N=3",
                         f"GPG_KEY={KEY}", f"PPA={MAIN_PPA}", "PACKAGE=another"],
                        capture_output=True, text=True, env=clean_environment(), check=False)
                    self.assertEqual(result.stdout, f"python3 -I '{TOP}/tools/release/upload.py' {folder} {rest} "
                                                    f"--key '{KEY}'\n", result.stderr)

    def test_nothing_else_uploads(self):
        """No other program, script or workflow of the repository runs dput or debsign."""

        runs = r"""(^|[;&|(])[[:space:]]*[@-]?(dput|debsign)[[:space:]]|["'](dput|debsign)["']"""
        listed = subprocess.run(["git", "-C", str(TOP), "grep", "-nE", runs, "--", "*.sh", "*.py", "*.yml",
                                 "*Makefile*", "*/tools/*", ":!tools/release", ":!*/tests/*"], capture_output=True,
                                text=True, check=False)
        self.assertEqual((listed.stdout, listed.returncode), ("", 1), listed.stderr)


@unittest.skipUnless(all(shutil.which(tool) for tool in TOOLS), "make, git or dpkg-dev is not installed")
class Recipe(base.Case):
    """One package's recipe, run by make."""

    def copy(self, folder: Path, _ota: str) -> Path:
        if "repo" not in TEMPLATE:
            TEMPLATE["repo"] = make_template(TEMPLATE["folder"])
        shutil.copytree(TEMPLATE["repo"], folder / "repo", symlinks=True)
        return folder / "repo"

    def setUp(self) -> None:
        with mock.patch.object(base, "make_repo", self.copy):
            super().setUp()
        self.notes, self.home, self.bin = self.tmp / "notes", self.tmp / "home", self.tmp / "bin"
        for folder in (self.notes, self.home, self.bin):
            folder.mkdir()
        driver, self.state = self.tmp / "driver.py", self.tmp / "state"
        driver.write_text(DRIVER % {"tools": str(TOP / "tools/release"), "state": str(self.state)})
        for name in ("dput", "debsign", "gpg"):
            self.stand_in(name, STAND_IN.replace("$NOTES", str(self.notes)))
        self.stand_in("python3", PYTHON3 % {"python": sys.executable, "driver": driver})
        self.path = f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        for name in ("dput", "debsign", "gpg", "python3"):
            self.assertEqual(shutil.which(name, path=self.path), str(self.bin / name))

    def stand_in(self, name: str, text: str) -> None:
        (self.bin / name).write_text(text)
        (self.bin / name).chmod(0o755)

    def run_make(self, target: str, *args: str, folder: str | None = None, typed: str | None = None,
                 environment: dict[str, str] | None = None) -> tuple[int, str]:
        """`typed`: what the person types in a terminal; None: there is no terminal."""

        self.state.write_bytes(pickle.dumps((self.launchpad, self.github)))
        for path in self.notes.iterdir():
            path.unlink()
        stdin, leader = subprocess.DEVNULL, None
        if typed is not None:
            leader, stdin = os.openpty()
            self.terminal = os.ttyname(stdin)
            os.write(leader, typed.encode() + b"\n")
        try:
            result = subprocess.run(
                ["make", "--no-print-directory", "-C", str(self.repo / "packages" / (folder or self.folder)), target,
                 f"GPG_KEY={KEY}", *args],
                stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
                env={**clean_environment(), "PATH": self.path, "HOME": str(self.home), **(environment or {})})
        finally:
            if leader is not None:
                os.close(leader)
                os.close(stdin)
        cache = self.home / ".cache/caramos-release"
        self.assertEqual([path.name for path in cache.glob("*") if path.is_dir()], [], result.stdout)
        return result.returncode, result.stdout

    def calls(self) -> list[str]:
        path = self.notes / "calls"
        return path.read_text().splitlines() if path.exists() else []

    def assert_sent(self, code: int, out: str, where: str, changes: str) -> str:
        """Signed and sent once, there and nowhere else; the text of the .changes."""

        self.assertEqual(code, 0, out)
        calls = self.calls()
        self.assertEqual([call.split()[0] for call in calls], ["debsign", "dput"], out)
        self.assertRegex(calls[0], rf"^debsign -k{re.escape(KEY)} /\S+/{re.escape(changes)}$")
        self.assertRegex(calls[1], rf"^dput -c /etc/dput\.cf {re.escape(where)} /\S+/{re.escape(changes)}$")
        return (self.notes / changes).read_text()

    def assert_refused(self, code: int, out: str, *words: str) -> None:
        self.assertNotEqual(code, 0, out)
        self.assertEqual([call for call in self.calls() if call.split()[0] in ("debsign", "dput", "gpg")], [], out)
        for word in words:
            self.assertIn(word, out)


class DesktopToTheTestPpa(Recipe):
    changes = "caramos-desktop_1.7.0~test3-0caramos1_source.changes"

    def test_a_real_source_package(self):
        # What is not committed stays at home; a person's own [ppa] stanza decides nothing.
        (self.repo / "packages/caramos-desktop/payload/file").write_text("not committed\n")
        (self.home / ".dput.cf").write_text("[ppa]\nfqdn = example.invalid\n")
        text = self.assert_sent(*self.run_make("upload-test", "N=3"), TEST_PPA, self.changes)
        self.assertEqual(ppa.COMMIT_LINE.findall(text), [self.head])
        self.assertIn("Test build from caramos-1.7-packages", text)
        with tarfile.open(next(self.notes.glob("*.tar.*"))) as tar:
            names = {name.split("/", 1)[-1]: name for name in tar.getnames()}
            self.assertEqual(tar.extractfile(names["payload/file"]).read(), b"committed\n")
        self.assertEqual(base.git(self.repo, "status", "--porcelain", "--untracked-files=no").split(),
                         ["M", "packages/caramos-desktop/payload/file"])

    def test_the_ppa_is_not_a_variable(self):
        self.assert_sent(*self.run_make("upload-test", "N=3", f"PPA={MAIN_PPA}",
                                        environment={"PPA": MAIN_PPA, "VERSION": "9"}), TEST_PPA, self.changes)

    def test_a_wrong_n(self):
        for args in ((), ("N=",), ("N=0",), ("N=01",), ("N=x",), ("N=1 2",)):
            with self.subTest(args=args):
                self.assert_refused(*self.run_make("upload-test", *args), "check 1:", "--n")

    def test_no_answer_from_launchpad(self):
        self.launchpad.dead = True
        self.assert_refused(*self.run_make("upload-test", "N=3"), "no answer")

    def test_another_build_is_not_signed(self):
        for source, version in (("caramos-desktop", "1.7.0-0caramos1"), ("caramos-desktop", "1.7.0~test31-0caramos1"),
                                ("caramos-ota", "1.7.0~test3-0caramos1")):
            with self.subTest(source=source, version=version):
                self.stand_in("dpkg-buildpackage", ANOTHER_BUILD.replace("$NOTES", str(self.notes)) % (source, version))
                self.assert_refused(*self.run_make("upload-test", "N=3"), f"{source} {version} noble, not", "not signed")
                self.assertEqual(self.calls(), ["dpkg-buildpackage"])

    def test_debsign_knows_the_terminal(self):
        # gpg asks for the passphrase on $GPG_TTY; without it: "Inappropriate ioctl for device".
        self.assert_sent(*self.run_make("upload-test", "N=3", typed=""), TEST_PPA, self.changes)
        self.assertEqual((self.notes / "debsign.gpg-tty").read_text(), self.terminal)
        (self.home / ".cache/caramos-release/sent").unlink()  # else: this number was sent a moment ago
        self.assert_sent(*self.run_make("upload-test", "N=3"), TEST_PPA, self.changes)
        self.assertEqual((self.notes / "debsign.gpg-tty").read_text(), "unset")


class OtaToTheTestPpa(Recipe):
    folder = "caramos-ota"

    def test_it_is_sent(self):
        text = self.assert_sent(*self.run_make("upload-test", "N=3"), TEST_PPA,
                                "caramos-ota_1.7.0~test3-0caramos1_source.changes")
        self.assertEqual(ppa.COMMIT_LINE.findall(text), [self.head])

    def test_a_wrong_n(self):
        for args in ((), ("N=0",)):
            with self.subTest(args=args):
                self.assert_refused(*self.run_make("upload-test", *args), "check 1:", "--n")


class ArtworkToTheTestPpa(Recipe):
    folder = "caramos-artwork"
    n = None
    changes = "caramos-artwork_0.1_source.changes"

    def test_it_is_sent_with_its_own_number(self):
        self.launchpad.entries[(ppa.TEST, "caramos-artwork")] = []
        text = self.assert_sent(*self.run_make("upload-test"), TEST_PPA, self.changes)
        self.assertEqual(ppa.COMMIT_LINE.findall(text), [self.head])


class ArtworkToTheMainPpa(Recipe):
    archive = ppa.MAIN
    folder = "caramos-artwork"
    n = None
    changes = "caramos-artwork_0.1_source.changes"

    def setUp(self) -> None:
        super().setUp()
        self.launchpad.entries[(ppa.MAIN, "caramos-artwork")] = []
        self.launchpad.put(ppa.TEST, "caramos-artwork", "0.1", commit=self.head)

    def test_it_is_sent_when_the_number_is_typed(self):
        text = self.assert_sent(*self.run_make("upload", typed="0.1"), MAIN_PPA, self.changes)
        self.assertNotIn("Commit:", text)

    def test_nobody_typed_it(self):
        for typed in (None, "0.2", ""):
            with self.subTest(typed=typed):
                self.assert_refused(*self.run_make("upload", typed=typed), "not confirmed", "0.1")

    def test_a_test_version_never_goes_there(self):
        base.change(self.repo, {"packages/caramos-artwork/debian/changelog":
                                base.changelog("caramos-artwork", "0.2~test1")})
        self.set_up_world()
        self.assert_refused(*self.run_make("upload", typed="0.2~test1"), "check 1:", "test build")


if __name__ == "__main__":
    unittest.main()
