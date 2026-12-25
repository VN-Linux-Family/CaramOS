"""r2_keep.py: which old ISOs may leave R2 (docs/caramos-1.7-packages/plan-phase-4a-release.md, Task 13), and the step
of build.yml and r2-upload.yml that deletes what it prints.

No test reaches a server: the program reads lists written here, and the step runs with stand-ins for aws and curl.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PROGRAM = REPO / "tools/release/r2_keep.py"
WORKFLOWS = REPO / ".github/workflows"
R2 = "https://download.caramos.vietnamlinuxfamily.net/"


def iso(number: str, edition: str = "cinnamon") -> str:
    return f"CaramOS-{number}-{edition}-amd64.iso"


def isos(*numbers: str, edition: str = "cinnamon") -> list[str]:
    return [iso(number, edition) for number in numbers]


class ProgramTests(unittest.TestCase):
    def run_program(self, on_r2: list[str], new: str, offered: str,
                    edition: str = "cinnamon") -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "-I", "-B", str(PROGRAM), edition, new, "--offered", offered],
                              input="".join(f"{name}\n" for name in on_r2), capture_output=True, text=True, check=False)

    def assert_deletes(self, expected: list[str], on_r2: list[str], new: str, offered: str,
                       edition: str = "cinnamon") -> None:
        """Whatever the order of the list. NEW and OFFERED are numbers."""
        for names in (on_r2, on_r2[::-1]):
            result = self.run_program(names, iso(new, edition), R2 + iso(offered, edition), edition)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            self.assertEqual(result.stdout.splitlines(), expected)

    def assert_refuses(self, on_r2: list[str], new: str, offered: str, says: str, status: int = 1,
                       edition: str = "cinnamon") -> None:
        result = self.run_program(on_r2, new, offered, edition)
        self.assertEqual((result.returncode, result.stdout), (status, ""), result.stderr)
        self.assertIn(says, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_the_last_two_stay(self) -> None:
        for edition in ("cinnamon", "xfce"):
            with self.subTest(edition=edition):
                self.assert_deletes(isos("1.5.4", edition=edition), isos("1.5.4", "1.6.0", "1.7.0", edition=edition),
                                    new="1.7.0", offered="1.6.0", edition=edition)
        # The site has moved on to the new one: the release before it stays all the same.
        self.assert_deletes(isos("1.5.3", "1.5.4"), isos("1.5.3", "1.5.4", "1.6.0", "1.7.0"),
                            new="1.7.0", offered="1.7.0")

    def test_the_offered_one_stays(self) -> None:
        # 1.7.0 is bad: the button is still on 1.6.0 when the ISO of 1.7.0.1 arrives.
        self.assert_deletes([], isos("1.6.0", "1.7.0", "1.7.0.1"), new="1.7.0.1", offered="1.6.0")
        self.assert_deletes(isos("1.5.4"), isos("1.5.4", "1.6.0", "1.7.0", "1.7.0.1"), new="1.7.0.1", offered="1.6.0")

    def test_no_usable_offer_deletes_nothing(self) -> None:
        on_r2 = isos("1.5.4", "1.6.0", "1.7.0") + isos("1.6.0", edition="xfce")
        for offered in (
            "",
            "https://caramos.vietnamlinuxfamily.net/",
            "https://example.org/" + iso("1.6.0"),
            "https://download.caramos.vietnamlinuxfamily.net.example.org/" + iso("1.6.0"),
            "http://download.caramos.vietnamlinuxfamily.net/" + iso("1.6.0"),
            iso("1.6.0"),
            R2,
            R2 + iso("1.6.0", "xfce"),
            R2 + iso("1.6.0") + "?from=site",
            R2 + iso("1.6.0") + "\n",
            R2 + "old/" + iso("1.6.0"),
            "https://sourceforge.net/projects/caramos/files/v1.6.0/CaramOS-1.6.0-cinnamon-amd64.iso/download",
            R2 + iso("1.6"),
            R2 + iso("1.7.0-test5"),
        ):
            with self.subTest(offered=offered):
                self.assert_refuses(on_r2, iso("1.7.0"), offered, "the site offers")
        self.assert_refuses(on_r2, iso("1.7.0"), R2 + iso("1.6.1"), "CaramOS-1.6.1-cinnamon-amd64.iso is not on R2")

    def test_1_10_is_above_1_9(self) -> None:
        self.assert_deletes(isos("1.8.0"), isos("1.8.0", "1.9.0", "1.10.0"), new="1.10.0", offered="1.10.0")
        self.assert_deletes(isos("1.9.2"), isos("1.9.2", "1.9.9", "1.9.10"), new="1.9.10", offered="1.9.10")

    def test_a_hotfix_iso(self) -> None:
        self.assert_deletes(isos("1.6.0"), isos("1.6.0", "1.7.0", "1.7.0.1"), new="1.7.0.1", offered="1.7.0.1")
        self.assert_deletes(isos("1.7.0"), isos("1.7.0", "1.7.0.9", "1.7.0.10"), new="1.7.0.10", offered="1.7.0.10")
        self.assert_deletes(isos("1.7.0"), isos("1.7.0", "1.7.0.1", "1.7.1"), new="1.7.1", offered="1.7.1")

    def test_an_old_one_put_back_stays(self) -> None:
        self.assert_deletes([], isos("1.5.4", "1.6.0", "1.7.0"), new="1.5.4", offered="1.7.0")
        self.assert_deletes(isos("1.5.3"), isos("1.5.3", "1.5.4", "1.6.0", "1.7.0"), new="1.5.4", offered="1.7.0")

    def test_the_other_edition_and_other_files_stay(self) -> None:
        others = isos("1.3.0", "1.4.0", "1.5.4", edition="xfce") + [
            "SHA256SUMS", "SHA256SUMS-xfce", "caramos-convert_1.0_all.deb", "None", "", " ",
            iso("1.4"), iso("1.4.0.1.2"), iso("1.04.0"), iso("1.4.x"), iso("v1.4.0"), iso("1.4.0", "mate"),
            iso("1.4.0") + ".part", iso("1.4.0") + " ", " " + iso("1.4.0"), "old/" + iso("1.4.0"),
            iso("1.4.0").lower(), "CaramOS-1.4.0-cinnamon-arm64.iso", iso("١.٤.٠"),
        ]
        self.assert_deletes(isos("1.5.4"), others + isos("1.5.4", "1.6.0", "1.7.0"), new="1.7.0", offered="1.7.0")

    def test_test_isos_are_not_touched(self) -> None:
        tests = isos("1.7.0-test5", "1.9.0-test0")
        self.assert_deletes(isos("1.5.4"), tests + isos("1.5.4", "1.6.0", "1.7.0"), new="1.7.0", offered="1.7.0")
        self.assert_refuses(tests + isos("1.6.0", "1.7.0"), iso("1.7.0-test5"), R2 + iso("1.6.0"), "is not on R2")

    def test_new_iso_missing(self) -> None:
        self.assert_refuses(isos("1.5.4", "1.6.0"), iso("1.7.0"), R2 + iso("1.6.0"), f"{iso('1.7.0')} is not on R2")
        self.assert_refuses(isos("1.7.0", edition="xfce") + isos("1.6.0"), iso("1.7.0", "xfce"), R2 + iso("1.6.0"),
                            "is not on R2")
        self.assert_refuses([], iso("1.7.0"), R2 + iso("1.7.0"), "is not on R2")
        self.assert_refuses(isos("1.5.4", "1.6.0"), "", R2 + iso("1.6.0"), "is not on R2")

    def test_only_the_two_editions(self) -> None:
        for edition in ("mate", "Cinnamon", ""):
            with self.subTest(edition=edition):
                self.assert_refuses(isos("1.6.0", "1.7.0", edition=edition), iso("1.7.0", edition),
                                    R2 + iso("1.7.0", edition), "usage: r2_keep.py", status=2, edition=edition)
        result = subprocess.run([sys.executable, "-I", "-B", str(PROGRAM), "cinnamon", iso("1.7.0")], text=True,
                                input=f"{iso('1.7.0')}\n", capture_output=True, check=False)
        self.assertEqual((result.returncode, result.stdout), (2, ""))


DELETION = "Delete the ISOs that R2 no longer needs"
UPLOAD = {"build.yml": "Upload ISO to R2", "r2-upload.yml": "Upload to R2"}
# Stand-ins that note what they were asked. ON_R2: the bucket's list, in the form of `--output text`.
FAKES = r"""
aws() {
  printf 'aws %s\n' "$*" >> "${LOG}"
  case "$1 $2" in
    's3api list-objects-v2') printf '%b\n' "${ON_R2}"; return "${LIST_STATUS:-0}" ;;
    's3 rm') return "${RM_STATUS:-0}" ;;
  esac
}
curl() {
  printf 'curl %s\n' "$*" >> "${LOG}"
  [ "${!#}" != "https://caramos.vietnamlinuxfamily.net/tai/${EDITION}" ] || printf '%s' "${OFFERED}"
  return "${CURL_STATUS:-0}"
}
"""


class WorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="caramos-r2-keep-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def steps(self, workflow: str) -> dict[str, str]:
        """The steps of WORKFLOW in their order: name and text."""
        text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
        found = re.findall(r"^      - name: (.*)\n((?:(?:        .*)?\n)+)", text + "\n", re.MULTILINE)
        self.assertEqual(len(found), len(dict(found)), f"{workflow}: two steps with one name")
        return dict(found)

    def script(self, workflow: str, name: str) -> str:
        run = re.search(r"^        run: \|\n((?:(?:          .*)?\n)+)", self.steps(workflow)[name], re.MULTILINE)
        self.assertIsNotNone(run, f"{workflow}: step {name!r} has no script")
        return textwrap.dedent(run[1])

    def run_step(self, workflow: str, name: str, cwd: Path = REPO,
                 **env: str) -> tuple[subprocess.CompletedProcess[str], list[str]]:
        """The step with the stand-ins; and the names it deleted, in their order."""
        log = self.folder / "log"
        log.write_text("", encoding="utf-8")
        given = {"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "LOG": str(log),
                 "RUNNER_TEMP": str(self.folder), "BUCKET": "caramos-iso", "R2_ACCOUNT_ID": "account",
                 "EDITION": "cinnamon", **env}
        result = subprocess.run(["bash", "-e", "-c", FAKES + self.script(workflow, name)], cwd=cwd, env=given,
                                capture_output=True, text=True, check=False)
        asked = log.read_text(encoding="utf-8")
        where = "--endpoint-url https://account.r2.cloudflarestorage.com "
        deleted = re.findall(rf"^aws s3 rm s3://caramos-iso/(\S+) {re.escape(where)}", asked, re.MULTILINE)
        self.assertEqual(len(deleted), asked.count("aws s3 rm"))
        return result, deleted

    def test_no_workflow_deletes_by_itself(self) -> None:
        # One command deletes from the bucket, in one step of the two files; the tests below run that step.
        taking = re.compile(r"\baws\s+(?:s3\s+(?:rm|rb|mv|sync)|s3api\s+(?:delete|put-bucket)\S*)\b.*")
        found = {path.name: commands for path in sorted(WORKFLOWS.glob("*.y*ml"))
                 if (commands := taking.findall(path.read_text(encoding="utf-8").replace("\\\n", " ")))}
        command = 'aws s3 rm "s3://${BUCKET}/${old}" --endpoint-url "${endpoint}" --only-show-errors'
        self.assertEqual(found, {"build.yml": [command], "r2-upload.yml": [command]})
        for workflow in UPLOAD:
            script = self.script(workflow, DELETION)
            self.assertIn(command, script)
            old = r'"\$\{RUNNER_TEMP\}/old\.txt"'
            self.assertRegex(script, rf"(?s)\npython3 -I tools/release/r2_keep\.py [^|]* > {old}\n"
                                     rf"while read -r old; do\n.*\ndone < {old}\n$")

    def test_the_step_deletes_what_the_program_prints(self) -> None:
        for workflow in UPLOAD:
            for edition in ("cinnamon", "xfce"):
                with self.subTest(workflow=workflow, edition=edition):
                    # Two pages of the list, as `aws --output text` writes them.
                    on_r2 = "\t".join(["SHA256SUMS", *isos("1.5.3", "1.5.4"), *isos("1.5.3", "1.5.4", edition="xfce")])
                    on_r2 += "\\n" + "\t".join(isos("1.6.0", "1.7.0") + isos("1.6.0", "1.7.0", edition="xfce"))
                    result, deleted = self.run_step(workflow, DELETION, EDITION=edition, ISO=iso("1.7.0", edition),
                                                    ON_R2=on_r2, OFFERED=R2 + iso("1.6.0", edition))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(deleted, isos("1.5.3", "1.5.4", edition=edition))
                    self.assertEqual(result.stdout, "".join(f"Deleting {name}\n" for name in deleted))

    def test_what_fails_deletes_nothing(self) -> None:
        usual = {"ISO": iso("1.7.0"), "ON_R2": "\t".join(isos("1.5.4", "1.6.0", "1.7.0")), "OFFERED": R2 + iso("1.6.0")}
        cases = {
            "the site does not answer": {"OFFERED": "", "CURL_STATUS": "28"},
            "the site's answer breaks off": {"CURL_STATUS": "28"},
            "the site offers nothing on R2": {"OFFERED": "https://sourceforge.net/projects/caramos/"},
            "the list breaks off": {"LIST_STATUS": "255"},
            "the new ISO is not there": {"ISO": iso("1.8.0")},
        }
        for workflow in UPLOAD:
            self.assertEqual(self.run_step(workflow, DELETION, **usual)[1], isos("1.5.4"))
            for name, case in cases.items():
                with self.subTest(workflow=workflow, case=name):
                    result, deleted = self.run_step(workflow, DELETION, **{**usual, **case})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(deleted, [])
                    if "LIST_STATUS" not in case:  # there aws itself says what is wrong
                        self.assertIn("r2_keep.py: nothing is deleted: ", result.stderr)
            with self.subTest(workflow=workflow, case="R2 refuses to delete"):
                result, _ = self.run_step(workflow, DELETION, **usual, RM_STATUS="1")
                self.assertNotEqual(result.returncode, 0)

    def test_the_step_comes_last(self) -> None:
        build, by_hand = self.steps("build.yml"), self.steps("r2-upload.yml")
        self.assertEqual(list(build)[-4:],
                         [UPLOAD["build.yml"], "Upload ISO to SourceForge", "Create GitHub Release", DELETION])
        self.assertEqual(list(by_hand)[-2:], [UPLOAD["r2-upload.yml"], DELETION])
        # A site that is silent for a minute stops no release; by hand the run shows it.
        self.assertIn("        continue-on-error: true\n", build[DELETION])
        self.assertNotIn("continue-on-error", by_hand[DELETION])
        # The program comes from a checkout, and a checkout empties the folder: before anything is put there.
        first = list(by_hand)[0]
        self.assertIn("uses: actions/checkout@", by_hand[first])
        self.assertIn("          sparse-checkout: tools/release\n", by_hand[first])

    def test_only_after_an_upload(self) -> None:
        # Without the secrets the ISO is on SourceForge only (a warning, not a failure): nothing is deleted from R2.
        build = self.steps("build.yml")
        self.assertIn("        id: r2\n        if: startsWith(github.ref, 'refs/tags/v')\n", build[UPLOAD["build.yml"]])
        self.assertIn("        if: steps.r2.outputs.iso != ''\n", build[DELETION])
        self.assertIn("          ISO: ${{ steps.r2.outputs.iso }}\n", build[DELETION])
        (self.folder / iso("1.7.0")).touch()
        output = self.folder / "output"
        for key, expected in (("key", f"iso={iso('1.7.0')}\n"), ("", "")):
            with self.subTest(key=key):
                output.write_text("", encoding="utf-8")
                result, deleted = self.run_step("build.yml", UPLOAD["build.yml"], cwd=self.folder,
                                                CHECKSUMS="SHA256SUMS", AWS_ACCESS_KEY_ID=key,
                                                AWS_SECRET_ACCESS_KEY="secret", GITHUB_OUTPUT=str(output))
                self.assertEqual((result.returncode, deleted), (0, []), result.stderr)
                self.assertEqual(output.read_text(encoding="utf-8"), expected)

    def test_the_step_gets_what_it_reads(self) -> None:
        for workflow in UPLOAD:
            text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
            step = self.steps(workflow)[DELETION]
            given = set(re.findall(r"^          ([A-Z0-9_]+): ", step, re.MULTILINE)) | {"RUNNER_TEMP"}
            given |= set(re.findall(r"^  ([A-Z0-9_]+): ", text, re.MULTILINE))  # for the whole workflow
            given |= set(re.findall(r'echo "([A-Z0-9_]+)=.*GITHUB_ENV', text))
            read = set(re.findall(r"\$\{([A-Z0-9_]+)\}", self.script(workflow, DELETION)))
            self.assertLessEqual(read | {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION"}, given)


if __name__ == "__main__":
    unittest.main()
