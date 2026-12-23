"""No release while the source of a picture is not confirmed (TC-PKG-14; plan-phase-2c.md, Task 4): following the
release steps of docs/release-process.md cannot get past tools/unconfirmed_copyright.py.

A release is public in two ways, the ISO and the PPA. The tool runs as the first command of caramos-ota's
`check-release` (step 3 of 1.7.x, before the pull request; `make release` and `make docker-release` of the repository
run it too), in build.yml before the ISO of a tag is built or uploaded (step 8), in `make source` of
caramos-desktop unless the version is a ~test one, and in `make source` of caramos-ota, which ships the same five
wallpapers, unless the version has a ~ (step 9; for a hotfix the only stop besides check-release).

The make tests run in a copy of the files they need, taken from the working tree (in CI that is the commit), and
write a licence into the copy's entries where they need one: they stay as they are on the day the sources are
confirmed.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_pictures import UNCONFIRMED, default_copyright

PACKAGE_DIR = Path(__file__).resolve().parents[1]
TOP = PACKAGE_DIR.parents[1]
TOOL = "tools/unconfirmed_copyright.py"
RELEASE_PROCESS = TOP / "docs/release-process.md"
BUILD = TOP / ".github/workflows/build.yml"
# What the make targets of the test read: the tool, every copyright file it reads, and the two Makefiles with what
# they run.
COPIED = (TOOL, "packages/caramos-ota/Makefile", "packages/caramos-ota/debian/changelog", "packages/caramos-desktop",
          *default_copyright())
RELEASE = "9.9.9"
STEP_RE = re.compile(r"^(\d+)\. ")


def reported(output: str) -> set[str]:
    return {line.removesuffix(": source not confirmed") for line in output.splitlines()
            if line.endswith(": source not confirmed")}


class ReleaseStepsTests(unittest.TestCase):
    def test_check_release_comes_before_the_tag(self) -> None:
        text = RELEASE_PROCESS.read_text(encoding="utf-8")
        part = text[text.index("\n## 1.7.x"):]
        part = part[: part.index("\n## ", 1)] if "\n## " in part[1:] else part
        lines = part.splitlines()
        blocks, inside, start = [], False, 0
        for number, line in enumerate(lines):
            if line.strip().startswith("```"):
                if inside:
                    blocks.append((start, "\n".join(lines[start:number])))
                inside, start = not inside, number
        check = [start for start, block in blocks if "make -C packages/caramos-ota check-release" in block]
        tag = [number for number, line in enumerate(lines) if STEP_RE.match(line.strip()) and "gắn tag" in line]
        self.assertTrue(check, "no code block with check-release in the 1.7.x part")
        self.assertTrue(tag, "no step with 'gắn tag' in the 1.7.x part")
        self.assertLess(check[0], tag[0])

    def test_tag_build_is_stopped(self) -> None:
        text = BUILD.read_text(encoding="utf-8")
        # Only the last step, which deletes old ISOs from R2 once the release is out, may fail without stopping it.
        last = text.index("\n      - name: Delete the ISOs that R2 no longer needs\n")
        self.assertNotIn("continue-on-error", text[:last])
        self.assertEqual(text.count("continue-on-error"), 1)
        self.assertNotRegex(text[last + 1:], r"\n      - ", "a step after the last one")
        steps = re.split(r"\n(?=      - (?:name|uses): )", text[text.index("\n    steps:"):])[1:]
        names = [re.match(r"      - (?:name|uses): (.*)", step)[1] for step in steps]
        # Comment lines above a step belong to the text of the one before: only the step's own lines count.
        steps = ["\n".join(line for line in step.splitlines() if not line.lstrip().startswith("#")) for step in steps]
        ours = [index for index, step in enumerate(steps) if TOOL in step]
        self.assertEqual(len(ours), 1, names)
        step = steps[ours[0]]
        self.assertRegex(step, r"\n        if: startsWith\(github\.ref, 'refs/tags/v'\)\n")
        run = step[step.index("run:"):]
        self.assertIn(f"python3 -I {TOOL}", run)
        self.assertNotRegex(run, r"\|\||; *true|set \+e")
        build = names.index("Build CaramOS ISO")
        later = [index for index, name in enumerate(names) if re.search(r"Build|Upload|Release|Checksum", name)]
        self.assertTrue(later and build in later)
        self.assertLess(ours[0], min(later), names)


class MakeTests(unittest.TestCase):
    def tree(self, *, confirmed: bool = False, desktop_version: str | None = None,
             ota_version: str | None = None) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-release-pictures-")
        self.addCleanup(tmp.cleanup)
        tree = Path(tmp.name)
        listed = subprocess.run(["git", "-C", str(TOP), "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                                 "--", *COPIED], capture_output=True, check=True).stdout.decode().split("\0")
        for name in filter(None, listed):
            source, target = TOP / name, tree / name
            if not source.exists() and not source.is_symlink():
                continue  # deleted in the working tree
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target, follow_symlinks=False)
        self.assertTrue((tree / TOOL).is_file())
        if confirmed:
            for name in default_copyright(tree):
                path = tree / name
                text = path.read_text(encoding="utf-8")
                path.write_text(re.sub(r"^(License|Copyright): unconfirmed$", r"\1: GPL-3+", text,
                                       flags=re.MULTILINE), encoding="utf-8")
        # check-release ends with ppa-packages.py --check: it reads this index, never the PPA.
        (tree / "Packages").write_text("Package: fcitx5\nVersion: 1.0\nArchitecture: amd64\n", encoding="utf-8")
        for package, version in (("caramos-desktop", desktop_version), ("caramos-ota", ota_version)):
            if version:
                changelog = tree / f"packages/{package}/debian/changelog"
                entry = (f"{package} ({version}) noble; urgency=medium\n\n  * Release.\n\n"
                         " -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  Mon, 21 Dec 2026 10:00:00 +0700\n\n")
                changelog.write_text(entry + changelog.read_text(encoding="utf-8"), encoding="utf-8")
        return tree

    def make(self, tree: Path, folder: str, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["make", "--no-print-directory", "-C", str(tree / folder), *args], capture_output=True,
                              text=True, check=False, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8",
                                                           "HOME": str(tree)})

    def test_check_release_stops_first(self) -> None:
        tree = self.tree()
        for args in ([f"VERSION={RELEASE}"], []):
            with self.subTest(args=args):
                result = self.make(tree, "packages/caramos-ota", "check-release", *args,
                                   f"PACKAGES_FILE={tree}/Packages")
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                self.assertEqual(reported(result.stdout), UNCONFIRMED, output)
                # Before it looks at any version: neither the usage nor the next command.
                self.assertNotIn("Usage", output)
                self.assertNotIn("prepare-release.py", output)

    def test_check_release_goes_on_when_confirmed(self) -> None:
        tree = self.tree(confirmed=True)
        result = self.make(tree, "packages/caramos-ota", "check-release", f"VERSION={RELEASE}",
                           f"PACKAGES_FILE={tree}/Packages")
        self.assertEqual(reported(result.stdout), set(), result.stdout + result.stderr)
        self.assertIn(f"./tools/prepare-release.py --check '{RELEASE}'", result.stdout)

    def test_source_stops(self) -> None:
        tree = self.tree(desktop_version=f"{RELEASE}-0caramos1")
        result = self.make(tree, "packages/caramos-desktop", "source")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(reported(result.stdout), UNCONFIRMED, result.stdout + result.stderr)
        self.assertEqual(sorted((tree / "packages").glob("*.dsc")), [])

    def test_source_goes_on_when_confirmed(self) -> None:
        tree = self.tree(confirmed=True, desktop_version=f"{RELEASE}-0caramos1")
        result = self.make(tree, "packages/caramos-desktop", "source")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(TOOL, result.stdout)
        self.assertEqual([path.name for path in (tree / "packages").glob("*.dsc")],
                         [f"caramos-desktop_{RELEASE}-0caramos1.dsc"])

    def test_test_versions_do_not_run_it(self) -> None:
        test = self.make(self.tree(desktop_version=f"{RELEASE}~test1-0caramos1"), "packages/caramos-desktop", "-n",
                         "source")
        self.assertEqual(test.returncode, 0, test.stdout + test.stderr)
        self.assertNotIn(TOOL, test.stdout)
        self.assertIn("dpkg-buildpackage -S", test.stdout)
        release = self.make(self.tree(desktop_version=f"{RELEASE}-0caramos1"), "packages/caramos-desktop", "-n",
                            "source")
        self.assertIn(TOOL, release.stdout)

    def test_caramos_ota_source(self) -> None:
        # caramos-ota ships the same five wallpapers: its upload (step 9, also for a hotfix, which no tag build
        # checks) stops too, unless the version is a test one (a ~ in it). The check comes before the build.
        for version, runs in ((f"{RELEASE}-0caramos1", True), (f"{RELEASE}.1-0caramos1", True),
                              (f"{RELEASE}~test1-0caramos1", False), (f"{RELEASE}~rc1-0caramos1", False)):
            with self.subTest(version=version):
                result = self.make(self.tree(ota_version=version), "packages/caramos-ota", "-n", "source")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                lines = result.stdout.splitlines()
                build = [index for index, line in enumerate(lines) if "caramos-ota-testkit.sh build-source" in line]
                check = [index for index, line in enumerate(lines) if TOOL in line]
                self.assertEqual(len(build), 1, result.stdout)
                self.assertEqual(bool(check), runs, result.stdout)
                if runs:
                    self.assertLess(check[0], build[0])
                    self.assertTrue(lines[check[0]].startswith("python3 -I "), lines[check[0]])


if __name__ == "__main__":
    unittest.main()
