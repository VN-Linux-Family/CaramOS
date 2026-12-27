"""iso_gate.py and the first job of build.yml: no ISO of a number that its commit, its branch or its Linux Mint does not
fit. GitHub is a table of answers here."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import home_pair
import iso_gate

TOP = Path(__file__).resolve().parents[3]
COMMIT, TAG_OBJECT = "c" * 40, "e" * 40
SUMS = {"cinnamon": "a" * 64, "xfce": "b" * 64}
HERE = "repos/x/y"


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.top = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-iso-gate-")))
        self.commit("1.7.0.5", "noble")

    def commit(self, number: str, series: str, *, config: str | None = None, desktop: str | None = None,
               revision: str = "-0caramos1") -> None:
        for path, text in (("scripts/config.sh", f'MINT_VERSION="${{MINT_VERSION:-22.3}}"\nCARAMOS_VERSION="{config or number}"\n'),
                           ("packages/caramos-ota/debian/changelog", f"caramos-ota ({number}{revision}) {series}; urgency=medium\n"),
                           ("packages/caramos-desktop/debian/changelog",
                            f"caramos-desktop ({desktop or number}-0caramos1) {series}; urgency=medium\n")):
            (self.top / path).parent.mkdir(parents=True, exist_ok=True)
            (self.top / path).write_text(text, encoding="utf-8")

    def github(self, tag: str, message: str | None = "CaramOS\n", on: tuple[str, ...] = ("main", "caramos-2.0"),
               points_to: str = COMMIT) -> None:
        plain = {"object": {"type": "commit", "sha": COMMIT}}
        self.answers = {
            f"{HERE}/git/ref/tags/{tag}": plain if message is None else {"object": {"type": "tag", "sha": TAG_OBJECT}},
            f"{HERE}/git/tags/{TAG_OBJECT}": {"object": {"type": "commit", "sha": points_to}, "message": message},
            **{f"{HERE}/compare/{branch}...{COMMIT}": {"status": "behind" if branch in on else "diverged"}
               for branch in ("main", "caramos-2.0")}}

    def get(self, path: str) -> dict:
        if path not in self.answers:
            raise iso_gate.No(f"GitHub does not answer {path}")
        return self.answers[path]

    def decide(self, ref: str) -> dict[str, str]:
        return iso_gate.decide(self.top, ref, COMMIT, "x/y", self.get)

    def assert_no(self, ref: str, *words: str) -> None:
        with self.assertRaises(iso_gate.No) as caught:
            self.decide(ref)
        for word in words:
            self.assertIn(word, str(caught.exception))


class OfTheOldLine(Case):
    def test_a_tag_and_a_branch(self) -> None:
        wanted = {"iso": "build", "mint_version": "22.3", "series": "noble"}
        for message in ("CaramOS 1.7.0.5\n", None):
            self.github("v1.7.0.5", message)
            self.assertEqual(wanted, self.decide("refs/tags/v1.7.0.5"))
        self.answers = {}   # a build of a branch asks nobody
        for ref in ("refs/heads/main", "refs/heads/caramos-1.7-packages", "refs/heads/v2", "refs/pull/3/merge"):
            self.assertEqual(wanted, self.decide(ref), ref)

    def test_what_does_not_fit(self) -> None:
        self.github("v1.7.0.6")
        self.assert_no("refs/tags/v1.7.0.6", "CARAMOS_VERSION=1.7.0.5")
        self.commit("1.7.0.5", "noble", desktop="1.7.0.4")
        self.github("v1.7.0.5")
        self.assert_no("refs/tags/v1.7.0.5", "caramos-desktop/debian/changelog is at 1.7.0.4-0caramos1")
        self.commit("1.7.0.5", "noble", revision="~test3-0caramos1")
        self.assert_no("refs/tags/v1.7.0.5", "is at 1.7.0.5~test3-0caramos1")
        self.commit("1.7.0.5", "noble")
        self.github("v1.7.0.5", on=("caramos-2.0",))
        self.assert_no("refs/tags/v1.7.0.5", "CaramOS 1.x is released from main", "diverged")
        for tag in ("v1.7", "v1.7.0.5-rc1", "v1.7.0.5.1", "v01.7.0", "v3.0.0", "vx"):
            self.assert_no(f"refs/tags/{tag}")

    def test_no_answer_is_a_no(self) -> None:
        self.answers = {}
        self.assert_no("refs/tags/v1.7.0.5", "does not answer")
        self.github("v1.7.0.5", points_to="d" * 40)
        self.assert_no("refs/tags/v1.7.0.5", "does not point to")


class OfTheNewLine(Case):
    def setUp(self) -> None:
        super().setUp()
        self.commit("2.0.0", "resolute")
        self.message = "CaramOS 2.0.0\n\n" + home_pair.lines("2.0.0", SUMS) + "\n"

    def test_github_builds_none_of_it(self) -> None:
        """What a tag v2.0.0 did before: an hour of building on Linux Mint 22.3, which no check had asked about."""

        for message in ("CaramOS 2.0.0\n", None):
            self.github("v2.0.0", message)
            self.assert_no("refs/tags/v2.0.0", "GitHub builds no ISO of CaramOS 2.x", "MINT_VERSION=27", "HOME_ISO=")
        self.assert_no("refs/heads/caramos-2.0", "GitHub builds no ISO of CaramOS 2.x")

    def test_a_pair_that_was_built_at_home(self) -> None:
        self.github("v2.0.0", self.message)
        self.assertEqual({"iso": "home", "mint_version": "27", "series": "resolute", "sha256_cinnamon": SUMS["cinnamon"],
                          "sha256_xfce": SUMS["xfce"]}, self.decide("refs/tags/v2.0.0"))

    def test_it_has_to_fit_as_well(self) -> None:
        self.github("v2.0.0", self.message, on=("main",))
        self.assert_no("refs/tags/v2.0.0", "CaramOS 2.x is released from caramos-2.0")
        self.github("v2.0.0", self.message.replace("2.0.0-xfce", "1.7.0-xfce"))
        self.assert_no("refs/tags/v2.0.0", "CaramOS-2.0.0-xfce-amd64.iso")
        self.commit("2.0.0", "noble")
        self.github("v2.0.0", self.message)
        self.assert_no("refs/tags/v2.0.0", "is for resolute (Linux Mint 27)", "says noble")


class Message(unittest.TestCase):
    def test_what_is_written_is_read(self) -> None:
        lines = home_pair.lines("2.0.0", SUMS)
        self.assertEqual(SUMS, home_pair.read(f"CaramOS 2.0.0\n\n{lines}\n", "2.0.0"))
        self.assertIsNone(home_pair.read("CaramOS 1.7.0\n", "1.7.0"))

    def test_anything_else_is_an_error(self) -> None:
        lines = home_pair.lines("2.0.0", SUMS)
        for text in (lines.replace("a" * 64, "a" * 63), lines + "\nmore", lines.replace("cinnamon", "mate"),
                     lines.rpartition("\n")[0], lines.replace("2.0.0", "2.0.1"), lines.partition("\n")[2],
                     lines.replace("xfce", "cinnamon")):
            with self.subTest(text), self.assertRaises(home_pair.Unreadable):
                home_pair.read(text, "2.0.0")


FAKES = r"""
gh() { printf 'gh %s\n' "$*" >> "${LOG}"; case "$*" in *' view '*) printf '%s' "${PAGE}"; printf '%s\n' "${PAGE_ERROR}" >&2; return "${PAGE_STATUS:-0}";; esac; }
aws() { printf 'aws %s\n' "$*" >> "${LOG}"; }
curl() { printf 'curl %s\n' "$*" >> "${LOG}"; [ -n "${ON_R2}" ] || return 22; while [ "$1" != -o ]; do shift; done; printf '%s' "${ON_R2}" > "$2"; }
make() { printf 'make %s\n' "$*" >> "${LOG}"; }
"""


class Workflow(unittest.TestCase):
    """build.yml's own lines, with stand-ins for the programs that reach the network."""

    def setUp(self) -> None:
        self.text = (TOP / ".github/workflows/build.yml").read_text(encoding="utf-8")
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-build-yml-")))

    def step(self, name: str, *, workflow: str | None = None, **env: str) -> tuple[int, list[str], str]:
        text = workflow or self.text
        block = re.search(rf"\n      - name: {re.escape(name)}\n((?:(?:        .*)?\n)+)", text)[1]
        script = re.search(r"        run: \|\n((?:(?:          .*)?\n)+)", block)[1]
        script = "".join(line[10:] if line.strip() else line for line in script.splitlines(True))
        log, output = self.folder / "log", self.folder / "output"
        log.write_text("")
        output.write_text("")
        done = subprocess.run(["bash", "-e", "-c", FAKES + script], cwd=self.folder, capture_output=True, text=True,
                              check=False, env={"PATH": os.environ["PATH"], "LOG": str(log), "GITHUB_OUTPUT": str(output),
                                                "GITHUB_REPOSITORY": "x/y", "GITHUB_REF_NAME": "v2.0.0", "GITHUB_RUN_ID": "5",
                                                "GITHUB_RUN_ATTEMPT": "1", "MINT_EDITION": "xfce", "CHECKSUMS": "SHA256SUMS-xfce",
                                                "ON_R2": "", "PAGE": "", "PAGE_ERROR": "", **env})
        return done.returncode, log.read_text().splitlines(), done.stdout + done.stderr + output.read_text()

    def test_nothing_begins_before_the_gate(self) -> None:
        jobs = re.findall(r"^  ([a-z]+):$", self.text.partition("\njobs:\n")[2], re.MULTILINE)
        self.assertEqual(["gate", "build"], jobs)
        gate, build = self.text.partition("\njobs:\n")[2].split("\n  build:\n")
        self.assertIn("run: python3 -I -B tools/release/iso_gate.py\n", gate)
        self.assertNotIn("continue-on-error", gate)
        self.assertNotIn("secrets.", gate)
        self.assertTrue(build.startswith("    needs: gate\n"))
        self.assertNotRegex(build, r"always\(\)|!cancelled\(\)|failure\(\)")
        self.assertIn("      MINT_VERSION: ${{ needs.gate.outputs.mint_version }}\n", build)

    def test_the_gate_says_what_the_job_reads(self) -> None:
        said = set(re.findall(r"^      (\w+): \$\{\{ steps\.gate\.outputs\.(\w+) \}\}$", self.text, re.MULTILINE))
        self.assertEqual({("iso",) * 2, ("mint_version",) * 2, ("series",) * 2, ("sha256_cinnamon",) * 2, ("sha256_xfce",) * 2}, said)
        self.assertLessEqual(set(re.findall(r"needs\.gate\.outputs\.(\w+)", self.text)), {name for name, _ in said})

    def test_a_home_pair_is_not_built_again(self) -> None:
        names = re.findall(r"\n      - name: (.*)\n((?:        .*\n)+)", self.text.partition("\n  build:\n")[2])
        built = {name for name, block in names if "needs.gate.outputs.iso == 'build'" in block}
        self.assertLessEqual({"Build CaramOS ISO", "Build the packages of the Xfce edition that change with it",
                              "Upload ISO artifact"}, built)
        self.assertFalse(built & {"Upload ISO to R2", "Upload ISO to SourceForge", "Create GitHub Release", "Generate checksums"})

    def test_the_iso_comes_from_r2_and_is_the_one_of_the_tag(self) -> None:
        name, wanted = "Take the ISO that was built on our own machine", "2" * 64
        code, asked, said = self.step(name, SHA256=wanted)
        self.assertEqual(1, code)
        self.assertIn("is not on R2 yet: python3 -I tools/release/home_iso.py r2 <folder> 2.0.0", said)
        self.assertIn("/CaramOS-2.0.0-xfce-amd64.iso?run=5-1", asked[0])
        code, _, said = self.step(name, SHA256=wanted, ON_R2="another")
        self.assertEqual(1, code)
        self.assertIn("is not the one that the tag names", said)
        import hashlib
        self.assertEqual(0, self.step(name, SHA256=hashlib.sha256(b"it").hexdigest(), ON_R2="it")[0])

    def test_the_names_of_the_checksums_on_r2(self) -> None:
        """R2 has one folder for all releases. SHA256SUMS there stays that of CaramOS 1.x."""

        other = (TOP / ".github/workflows/r2-upload.yml").read_text(encoding="utf-8")
        for number, own_name_only in (("1.7.0.5", False), ("2.0.0", True)):
            iso = f"CaramOS-{number}-xfce-amd64.iso"
            for path in self.folder.glob("CaramOS-*"):
                path.unlink()
            (self.folder / iso).write_text("x")
            keys = {"AWS_ACCESS_KEY_ID": "k", "AWS_SECRET_ACCESS_KEY": "s", "R2_ACCOUNT_ID": "a", "BUCKET": "caramos-iso",
                    "ISO": iso, "GITHUB_STEP_SUMMARY": str(self.folder / "summary")}
            for workflow, name, isos in ((None, "Upload ISO to R2", 1), (other, "Upload to R2", 1)):
                with self.subTest(number=number, name=name):
                    code, asked, said = self.step(name, workflow=workflow, **keys)
                    self.assertEqual(0, code, said)
                    sent = [re.search(r"s3://caramos-iso/(\S+)", line)[1] for line in asked]
                    self.assertEqual([iso, f"{iso}.sha256"] + ([] if own_name_only else ["SHA256SUMS-xfce"]), sent)
            sent = self.step("Upload ISO to R2", ISO_FROM="home", **keys)[1]
            self.assertFalse([line for line in sent if f"/{iso} " in line], "it was taken from there")

    def test_a_second_run_leaves_the_page(self) -> None:
        name = "Is this edition on the release page already"
        code, asked, said = self.step(name, PAGE="## Tải\n[CaramOS-2.0.0-xfce-amd64.iso](x)")
        self.assertEqual((0, True), (code, "there=yes" in said), said)
        self.assertIn("release upload v2.0.0 SHA256SUMS-xfce -R x/y --clobber", asked[-1])
        code, _, said = self.step(name, PAGE="[CaramOS-2.0.0-cinnamon-amd64.iso](x)")
        self.assertEqual((0, False), (code, "there=yes" in said), said)
        self.assertEqual(0, self.step(name, PAGE_STATUS="1", PAGE_ERROR="release not found")[0])
        self.assertNotEqual(0, self.step(name, PAGE_STATUS="1", PAGE_ERROR="HTTP 502")[0], "no answer is no page")
        self.assertIn("&& steps.page.outputs.there != 'yes'\n", self.text.partition("- name: Create GitHub Release\n")[2])

    def test_an_older_line_does_not_become_the_latest(self) -> None:
        """A 1.7.x after 2.0.0. GitHub's own rule is the release that was made last."""

        name = "Is a higher release out already"
        for tag, now, latest in (("v1.7.0.5", "v2.0.0", "false"), ("v1.7.0.5", "v1.7.0.4", "true"), ("v2.0.0", "v1.7.0.5", "true"),
                                 ("v2.0.0", "v2.0.0", "true"), ("v1.7.0.10", "v1.7.0.9", "true"), ("v2.0.0.1", "v2.0.0", "true")):
            code, _, said = self.step(name, GITHUB_REF_NAME=tag, PAGE=now)
            self.assertEqual((0, True), (code, f"latest={latest}\n" in said), (tag, now, said))
        code, _, said = self.step(name, PAGE_STATUS="1", PAGE_ERROR="HTTP 502")
        self.assertEqual((0, True), (code, "latest=true\n" in said), said)
        self.assertIn("make_latest: ${{ steps.latest.outputs.latest }}\n", self.text.partition("- name: Create GitHub Release\n")[2])

    def test_the_xfce_packages_are_those_of_the_series(self) -> None:
        name = "Build the packages of the Xfce edition that change with it"
        noble = ["xfce4-caramos-plugin", "caramos-gtk-trim", "xfce4-docklike-plugin", "xfce4-panel", "xfdesktop4"]
        self.assertEqual([f"make -C packages/{package} deb" for package in noble], self.step(name, CARAMOS_SERIES="noble")[1])
        asked = self.step(name, CARAMOS_SERIES="resolute")[1]
        self.assertTrue(all(line.endswith(" SERIES=resolute") for line in asked), asked)
        script = (TOP / "scripts/local_debs.sh").read_text(encoding="utf-8")
        wanted = re.search(r"names=\((.*)\)\n", script)[1].split() + re.search(r"names\+=\((.*)\)\n", script)[1].split()
        self.assertEqual(wanted, [line.split()[2].removeprefix("packages/") for line in asked if " deb " in line])
        for package in wanted:
            text = (TOP / f"packages/{package}/Makefile").read_text(encoding="utf-8")
            self.assertEqual("ubuntu-source.mk" in text, f"make -C packages/{package} source SERIES=resolute" in asked, package)


class ThisRepository(unittest.TestCase):
    def test_a_branch_build_of_this_commit(self) -> None:
        """Nobody is asked, and the answer is the one of the table."""

        number = iso_gate.number_in_config(TOP)
        series = iso_gate.ppa._list_tool.series_table.of_release(number)
        with tempfile.NamedTemporaryFile() as output:
            done = subprocess.run([sys.executable, "-I", "-B", str(TOP / "tools/release/iso_gate.py")], capture_output=True, text=True,
                                  check=False, env={"PATH": "/nowhere", "GITHUB_REF": "refs/heads/x", "GITHUB_SHA": COMMIT,
                                                    "GITHUB_REPOSITORY": "x/y", "GITHUB_OUTPUT": output.name})
            written = Path(output.name).read_text()
        self.assertEqual(0 if series.iso_on_github else 1, done.returncode, done.stdout + done.stderr)
        self.assertEqual(f"iso=build\nmint_version={series.mint_version}\nseries={series.ubuntu}\n" if series.iso_on_github else "",
                         written)
        self.assertEqual(not series.iso_on_github, "::error::" in done.stdout)


if __name__ == "__main__":
    unittest.main()
