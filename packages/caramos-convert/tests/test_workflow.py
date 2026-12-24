"""How the tests of a whole conversion are run: the paths of .github/workflows/convert-cuts.yml, which decide whether all
the cuts run, and what `make test` builds and leaves (plan-phase-3 Task 9, its review I1, M5, M7)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
TOP = PACKAGE_DIR.parents[1]
WORKFLOW = TOP / ".github/workflows/convert-cuts.yml"
OTA = TOP / "packages/caramos-ota"
OTA_PYTHON = OTA / "usr/lib/python3/dist-packages"
DESKTOP = TOP / "packages/caramos-desktop"
DESKTOP_TESTS = DESKTOP / "tests"
# The test files of whole conversions, and what they read beside the .deb files.
WHOLE = ("whole", "test_whole", "test_cuts", "ota_standin")
# Files that no cut depends on: a pull request that changes only these does not start four runners.
HARMLESS = ("packages/caramos-convert/README.md", "packages/caramos-ota/README.md", "packages/caramos-ota/debian/copyright",
            "packages/caramos-desktop/debian/copyright", "packages/caramos-convert/debian/caramos-convert.lintian-overrides",
            "packages/caramos-desktop/tests/test_defaults.py", "packages/caramos-ota/usr/bin/caramos-ota",
            "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/welcome.py", "packages/caramos-ota/MIGRATIONS.md")
# Those of the files in the folders of the packages that no cut depends on, in words of the filter.
NOT_READ = re.compile(r".*\.md|.*/debian/copyright(\.d/.*)?|.*\.lintian-overrides|packages/caramos-desktop/tests/test_[^/]*\.py")


def filters(event: str) -> list[str]:
    """The `paths` of `on.<event>` in the workflow, in their order. No YAML library: Ubuntu's runner may lack one."""
    text = WORKFLOW.read_text(encoding="utf-8")
    block = re.search(rf"^  {event}:\n(?P<body>(?:    .*\n)+)", text, re.MULTILINE)
    if not block:
        raise AssertionError(f"{WORKFLOW.name} has no {event}")
    paths = re.search(r"^    paths:\n(?P<items>(?:      [-#].*\n)+)", block["body"], re.MULTILINE)
    if not paths:
        raise AssertionError(f"{event} of {WORKFLOW.name} has no paths")
    return [line.strip()[2:].strip().strip("'\"") for line in paths["items"].splitlines() if line.strip().startswith("- ")]


def pattern(glob: str) -> re.Pattern[str]:
    """GitHub's filter pattern: `**` any characters, `*` and `?` none of them a slash."""
    parts = re.split(r"(\*\*/?|\*|\?)", glob)
    words = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.compile("".join(words.get(part, re.escape(part)) for part in parts))


def matched(path: str, rules: list[str]) -> bool:
    """As GitHub decides it: the last pattern that fits counts, and a `!` one leaves the path out."""
    found = False
    for rule in rules:
        negative = rule.startswith("!")
        if pattern(rule.removeprefix("!")).fullmatch(path):
            found = not negative
    return found


def tracked(*folders: Path) -> list[str]:
    shown = subprocess.run(["git", "-C", str(TOP), "ls-files", "-z", "--", *map(str, folders)], capture_output=True,
                           check=True)
    return [name for name in shown.stdout.decode().split("\0") if name]


def loaded(code: str, *path: Path) -> list[str]:
    """The files of this repository that Python loads for `code`."""
    program = f"""
import json, sys
sys.path[:0] = {[str(folder) for folder in path]!r}
{code}
print(json.dumps(sorted({{getattr(module, "__file__", None) or "" for module in list(sys.modules.values())}})))
"""
    shown = subprocess.run([sys.executable, "-I", "-B", "-c", program], capture_output=True, text=True, check=True,
                           cwd=PACKAGE_DIR / "tests")
    top = f"{TOP}/"
    return [name.removeprefix(top) for name in json.loads(shown.stdout.splitlines()[-1]) if name.startswith(top)]


def read_by_the_cuts() -> set[str]:
    """Every file of this repository that the tests of a whole conversion read, directly or through the packages that
    they build: the packages of caramos-convert and caramos-desktop, what of caramos-ota the stand-in takes and runs, the
    modules of the tests and of the tools that build and stamp."""
    found = {name for name in tracked(PACKAGE_DIR, DESKTOP) if not NOT_READ.fullmatch(name)}
    found |= set(loaded("".join(f"import {name}\n" for name in WHOLE), PACKAGE_DIR / "src", DESKTOP_TESTS,
                        PACKAGE_DIR / "tests"))
    sys.path.insert(0, str(PACKAGE_DIR / "tests"))
    try:
        from ota_standin import NEEDED
    finally:
        sys.path.pop(0)
    found |= {f"packages/caramos-ota/{name}" for name in NEEDED}
    found |= {name for name in tracked(OTA / "debian") if not NOT_READ.fullmatch(name)}
    # The helper that the packages' scripts run, with the caramos-ota that it imports, and the migrations that it seeds.
    helper = (OTA / "usr/lib/caramos-ota/caramos-package-helper").read_text(encoding="utf-8")
    imports = "".join(f"import {name}\n" for name in re.findall(r"^\s+from (caramos_ota\w*(?:\.\w+)*) import", helper,
                                                                re.MULTILINE))
    found |= set(loaded(imports, OTA_PYTHON))
    found |= {name for name in tracked(OTA_PYTHON / "caramos_ota_update/migrations") if not NOT_READ.fullmatch(name)}
    # The stamp of `make test-debs`, and the list of the PPA that it carries into caramos-ota.
    found |= set(loaded("import stamp_test_build as stamp\nsys.modules['ppa tool'] = stamp._load('ppa tool', "
                        "stamp.PPA_PACKAGES_TOOL)", TOP / "tools/build"))
    found |= {"tools/build/stamp_test_build.py", "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json",
              "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/series.py",
              ".github/workflows/convert-cuts.yml"}
    return found


class PathsTests(unittest.TestCase):
    """A change that can break a cut runs all of them; one that cannot, does not (review of Task 9, I1)."""

    def setUp(self) -> None:
        try:
            tracked(PACKAGE_DIR)
        except (OSError, subprocess.CalledProcessError) as error:
            if os.environ.get("CI"):
                raise
            self.skipTest(f"not a git checkout: {error}")
        self.rules = filters("pull_request")

    def test_push_and_pull_request_have_the_same(self) -> None:
        self.assertEqual(filters("push"), self.rules)

    def test_everything_that_the_cuts_read(self) -> None:
        found = read_by_the_cuts()
        # Without these the list above would have missed the build of the packages or the stand-in.
        for name in ("packages/caramos-desktop/tools/maintscripts.py", "packages/caramos-desktop/tests/fakepkg.py",
                     "packages/caramos-desktop/tests/harness.py", "packages/caramos-desktop/Makefile",
                     "packages/caramos-desktop/payload/caramos-settings-common/etc/apt/sources.list.d/fcitx5-lotus.list",
                     "packages/caramos-ota/usr/lib/caramos-ota/caramos-package-helper",
                     "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/seed.py",
                     "tools/build/stamp_test_build.py", "packages/caramos-ota/tools/ppa-packages.py"):
            self.assertIn(name, found)
        self.assertEqual(sorted(name for name in found if not matched(name, self.rules)), [])

    def test_not_what_cannot_break_a_cut(self) -> None:
        for name in HARMLESS:
            with self.subTest(name=name):
                self.assertTrue((TOP / name).is_file(), name)
                self.assertFalse(matched(name, self.rules), name)

    def test_the_patterns(self) -> None:
        rules = ["a/**", "!**/*.md", "a/b/x.md"]
        for path, expected in (("a/b/c.py", True), ("a/c.md", False), ("a/b/x.md", True), ("b/c.py", False),
                               ("a/b/c/d.md", False)):
            with self.subTest(path=path):
                self.assertEqual(matched(path, rules), expected)
        self.assertTrue(matched("x/tests/test_a.py", ["**/test_*.py"]))
        self.assertFalse(matched("x/tests/sub/a.py", ["x/tests/*.py"]))


class MakeTests(unittest.TestCase):
    def variable(self, name: str, *folder: Path) -> str:
        """The value of a variable of this Makefile, as make expands it."""
        shown = subprocess.run(["make", "-s", "-C", str(folder[0] if folder else PACKAGE_DIR), "--no-print-directory",
                                "--eval", f"show-it: ; @echo '$({name})'", "show-it"], capture_output=True, text=True,
                               check=True)
        return shown.stdout.strip()

    def test_the_dist_of_caramos_desktop_stays(self) -> None:
        """A developer's own .deb files there are not deleted (review of Task 9, M7)."""
        debs = self.variable("DESKTOP_DEBS")
        self.assertTrue(debs.startswith(f"{PACKAGE_DIR}/build/"), debs)
        made = subprocess.run(["make", "-s", "-n", "-C", str(DESKTOP), "--no-print-directory", "test-debs",
                               f"TEST_DEBS_DIR={debs}"], capture_output=True, text=True, check=True).stdout
        self.assertIn(f"'{debs}'", made)
        self.assertNotRegex(made, r"(?m)\bdist\b(?!-)")

    def test_a_file_that_hangs_is_named(self) -> None:
        """The runner ends it well before the 20 minutes of the job (review of Task 9, M5)."""
        self.assertLessEqual(int(self.variable("TEST_FILE_TIMEOUT")), 900)
        text = (PACKAGE_DIR / "Makefile").read_text(encoding="utf-8")
        self.assertIn("run_tests.py' --file-timeout $(TEST_FILE_TIMEOUT)", text)


if __name__ == "__main__":
    unittest.main()
