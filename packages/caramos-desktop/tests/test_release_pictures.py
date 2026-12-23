"""No release while the source of a picture is neither confirmed nor accepted (TC-PKG-14; plan-phase-2c.md, Task 4):
following the release steps of docs/release-process.md cannot get past tools/unconfirmed_copyright.py.

A release is public in two ways, the ISO and the PPA. The tool runs as the first command of caramos-ota's
`check-release` (step 3 of the list, before the pull request; `make release` and `make docker-release` of the
repository run it too), in build.yml before the ISO of a tag is built or uploaded (step 7), in `make source` of
caramos-desktop unless the version is a ~test one, and in `make source` of caramos-ota, which ships the same five
wallpapers, unless the version has a ~ (step 8; for a hotfix the only stop besides check-release).

The list itself is checked here too: every `make` command in a code block of the document is a target of the Makefile
it names, so that a person who copies a line never runs a command that is gone (plan-phase-4a-release.md, Task 8).

The make tests run in a copy of the files they need, taken from the working tree (in CI that is the commit). Where
they need a picture that stops, they take the entries out of the copy's tools/unconfirmed_accepted.tsv; where they need
none without a source, they write a licence into the copy's stanzas as well.
"""

from __future__ import annotations

import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_pictures import NOT_CONFIRMED, TAKEN, UNCONFIRMED, default_copyright, without_entries

PACKAGE_DIR = Path(__file__).resolve().parents[1]
TOP = PACKAGE_DIR.parents[1]
TOOL = "tools/unconfirmed_copyright.py"
ACCEPTED = "tools/unconfirmed_accepted.tsv"
RELEASE_PROCESS = TOP / "docs/release-process.md"
BUILD = TOP / ".github/workflows/build.yml"
# What the make targets of the test read: the tool, its list, every copyright file it reads, and the two Makefiles with
# what they run.
COPIED = (TOOL, ACCEPTED, "packages/caramos-ota/Makefile", "packages/caramos-ota/debian/changelog",
          "packages/caramos-desktop", *default_copyright())
RELEASE = "9.9.9"
STEP_RE = re.compile(r"^(\d+)\. ")
# The heading of the list of steps, and of the section that phase 3 adds on top of the 150 lines.
STEPS_HEADING = "\n## Các bước"
ON_TOP = "\n## caramos-convert"
MAX_LINES = 150
TARGET_RE = re.compile(r"^([^\s:=#][^:=#]*?)\s*::?(?!=)", re.MULTILINE)


def code_blocks(text: str) -> list[tuple[int, str]]:
    """(line number of the opening fence, content) of each fenced block."""
    lines = text.splitlines()
    blocks, inside, start = [], False, 0
    for number, line in enumerate(lines):
        if line.strip().startswith("```"):
            if inside:
                blocks.append((start, "\n".join(lines[start + 1:number])))
            inside, start = not inside, number
    return blocks


def make_commands(block: str) -> list[list[str]]:
    """The words of every `make` command of a block, comments left out, one command per element."""
    commands = []
    for line in block.splitlines():
        words: list[str] = []
        for word in [*shlex.split(line, comments=True), "&&"]:
            if word in ("&&", "||", ";", "|"):
                if words and words[0] == "make":
                    commands.append(words[1:])
                words = []
            else:
                words.append(word)
    return commands


def targets(makefile: Path) -> set[str]:
    found = set()
    for match in TARGET_RE.finditer(makefile.read_text(encoding="utf-8")):
        found.update(word for word in match[1].split() if "$" not in word and "%" not in word)
    return found


VARIABLE_RE = re.compile(r"^([A-Z][A-Z0-9_]*)=")
INLINE_VARIABLE_RE = re.compile(r"`([A-Z][A-Z0-9_]*)=[^`]*`")
# Variables written inline beside a step, not in a code block (the root Makefile reads them).
INLINE_VARIABLES = ("ANY_HOUR", "KNOWN_PATCH_ISSUE", "ISO")


def reads(makefile: Path, variable: str) -> bool:
    """Whether the Makefile uses the variable: $(NAME), ${NAME}, $(value NAME), $(origin NAME) or $(filter 1,$(NAME))."""
    return re.search(r"(?:\$\(|\$\{|\((?:value|origin) )" + re.escape(variable) + r"[)}]",
                     makefile.read_text(encoding="utf-8")) is not None


def reported(output: str, ending: str = NOT_CONFIRMED) -> set[str]:
    """The pictures that the tool's output calls unconfirmed (they stop a release) or, with TAKEN, accepted."""
    return {line.removesuffix(ending) for line in output.splitlines() if line.endswith(ending)}


class ReleaseStepsTests(unittest.TestCase):
    def test_check_release_comes_before_the_tag(self) -> None:
        text = RELEASE_PROCESS.read_text(encoding="utf-8")
        self.assertIn(STEPS_HEADING, text)
        part = text[text.index(STEPS_HEADING):]
        part = part[: part.index("\n## ", 1)] if "\n## " in part[1:] else part
        lines = part.splitlines()
        check = [start for start, block in code_blocks(part)
                 if "make -C packages/caramos-ota check-release" in block]
        tag = [number for number, line in enumerate(lines) if STEP_RE.match(line.strip()) and "gắn tag" in line.lower()]
        self.assertTrue(check, "no code block with check-release in the list of steps")
        self.assertTrue(tag, "no step with 'gắn tag' in the list of steps")
        self.assertLess(check[0], tag[0])

    def test_release_list_names_real_commands(self) -> None:
        text = RELEASE_PROCESS.read_text(encoding="utf-8")
        seen = set()
        for _, block in code_blocks(text):
            for words in make_commands(block):
                folder, rest = ".", []
                index = 0
                while index < len(words):
                    word = words[index]
                    if word == "-C" and index + 1 < len(words):
                        folder, index = words[index + 1], index + 2
                        continue
                    if not word.startswith("-") and "=" not in word:
                        rest.append(word)
                    index += 1
                with self.subTest(command=" ".join(["make", *words])):
                    makefile = TOP / folder / "Makefile"
                    self.assertTrue(makefile.is_file(), f"{folder} has no Makefile")
                    self.assertTrue(rest, "a make command without a target")
                    self.assertLessEqual(set(rest), targets(makefile), f"not a target of {folder}/Makefile")
                    for word in words:
                        variable = VARIABLE_RE.match(word)
                        if variable:
                            self.assertTrue(reads(makefile, variable[1]), f"{folder}/Makefile never reads {variable[1]}")
                    seen.update((folder, target) for target in rest)
        # The commands of a release are written out, not only described.
        for command in ((".", "upload-test"), (".", "tag-release"), (".", "upload-release"),
                        ("packages/caramos-ota", "prepare-release"), ("packages/caramos-ota", "check-release"),
                        ("packages/caramos-ota", "prepare-rebuild")):
            self.assertIn(command, seen)

    def test_variables_beside_the_steps_are_read(self) -> None:
        # `ANY_HOUR=1`, `KNOWN_PATCH_ISSUE=<số issue>`, `ISO=1` stand in the text, not in a code block, and go to the
        # three release commands of the root Makefile: renaming one there must not leave the list green.
        written = set(INLINE_VARIABLE_RE.findall(RELEASE_PROCESS.read_text(encoding="utf-8")))
        self.assertLessEqual(set(INLINE_VARIABLES), written)
        for variable in sorted(written):
            with self.subTest(variable=variable):
                self.assertTrue(reads(TOP / "Makefile", variable), f"the root Makefile never reads {variable}")

    def test_the_stop_reaches_the_download_and_old_machines(self) -> None:
        # Review of Task 8, I1 and I2: after an S1 fault the site's button must stop offering the ISO at once, and the 0%
        # must say that machines below 1.7.0 never hear it.
        text = RELEASE_PROCESS.read_text(encoding="utf-8")
        stop = text[text.index("\n## Dừng khẩn"):]
        stop = stop[: stop.index("\n## ", 1)]
        way_1 = stop[stop.index("**Cách 1"): stop.index("**Cách 2")]
        self.assertIn("dưới 1.7.0", way_1)
        self.assertIn("1.7.0 cũng đặt 0%", way_1)
        after = stop[stop.index("**Sau đó"):]
        self.assertIn("server/release.js", after[: after.index("\n\n")])

    def test_targets_are_read_from_the_makefile(self) -> None:
        # The reader of the test above: a recipe line, a variable and a rule with a prerequisite.
        with tempfile.TemporaryDirectory() as folder:
            makefile = Path(folder) / "Makefile"
            makefile.write_text("A := 1\nB ?= x:y\none two: three\n\techo a: b\nfour:\nfive: export X := 1\n",
                                encoding="utf-8")
            self.assertEqual(targets(makefile), {"one", "two", "four", "five"})
            makefile.write_text("a:\n\tx '$(N)' $(if $(filter 1,$(ANY)),y) ${B}\nexport R := $(value REASON)\n"
                                "c: $(origin P)\nNOT := 1\n", encoding="utf-8")
            self.assertEqual([name for name in ("N", "ANY", "B", "REASON", "P", "NOT", "AN") if reads(makefile, name)],
                             ["N", "ANY", "B", "REASON", "P"])
        self.assertEqual(make_commands("make -C x a VERSION=1 && make b  # make c\necho make d\n"
                                       "make e REASON='two words: a'\n"),
                         [["-C", "x", "a", "VERSION=1"], ["b"], ["e", "REASON=two words: a"]])

    def test_the_document_stays_short(self) -> None:
        text = RELEASE_PROCESS.read_text(encoding="utf-8")
        own = text[: text.index(ON_TOP)] if ON_TOP in text else text
        self.assertLessEqual(len(own.splitlines()), MAX_LINES)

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
    def tree(self, *, accepted: bool = True, confirmed: bool = False,
             desktop_version: str | None = None, ota_version: str | None = None) -> Path:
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
        self.assertTrue((tree / ACCEPTED).is_file())
        if confirmed or not accepted:
            without_entries(tree / ACCEPTED)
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
        tree = self.tree(accepted=False)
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

    def test_check_release_goes_on_when_accepted(self) -> None:
        tree = self.tree()
        result = self.make(tree, "packages/caramos-ota", "check-release", f"VERSION={RELEASE}",
                           f"PACKAGES_FILE={tree}/Packages")
        output = result.stdout + result.stderr
        self.assertEqual((reported(result.stdout), reported(result.stdout, TAKEN)), (set(), UNCONFIRMED), output)
        self.assertIn(f"./tools/prepare-release.py --check '{RELEASE}'", result.stdout)

    def test_check_release_goes_on_when_confirmed(self) -> None:
        tree = self.tree(confirmed=True)
        result = self.make(tree, "packages/caramos-ota", "check-release", f"VERSION={RELEASE}",
                           f"PACKAGES_FILE={tree}/Packages")
        self.assertEqual(reported(result.stdout), set(), result.stdout + result.stderr)
        self.assertIn(f"./tools/prepare-release.py --check '{RELEASE}'", result.stdout)

    def test_source_stops(self) -> None:
        tree = self.tree(accepted=False, desktop_version=f"{RELEASE}-0caramos1")
        result = self.make(tree, "packages/caramos-desktop", "source")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(reported(result.stdout), UNCONFIRMED, result.stdout + result.stderr)
        self.assertEqual(sorted((tree / "packages").glob("*.dsc")), [])

    def test_source_goes_on_when_accepted_or_confirmed(self) -> None:
        for confirmed in (False, True):
            with self.subTest(confirmed=confirmed):
                tree = self.tree(confirmed=confirmed, desktop_version=f"{RELEASE}-0caramos1")
                result = self.make(tree, "packages/caramos-desktop", "source")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(TOOL, result.stdout)
                self.assertEqual(reported(result.stdout, TAKEN), set() if confirmed else UNCONFIRMED)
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
