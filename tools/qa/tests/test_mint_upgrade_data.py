"""The daily comparison of Mint's upgrade data (.github/workflows/mint-upgrade-data.yml).

GitHub runs a schedule only from the default branch. A tree with caramos-upgrade's tool runs its own tree: caramos-2.0,
and main since it carries caramos-upgrade for noble (CaramOS 1.7.0.4), whose package takes main's table. A main without
the package would check out caramos-2.0 and run that branch's tool, and do nothing, green, when the branch or the tool is
not there (MainTests). This test holds on every side, so a merge that keeps the wrong file is red.

No test reaches the network: the steps run with stand-ins for git and for the tool.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
WORKFLOW = REPO / ".github/workflows/mint-upgrade-data.yml"
TOOL = "packages/caramos-upgrade/tools/mint_data.py"
ON_THE_2_0_LINE = (REPO / TOOL).is_file()
BRANCH_STEP = "Is there a caramos-2.0"
CHECKOUT_STEP = "Checkout caramos-2.0"
COMPARE_STEP = "Compare the table with the mintupgrade that Mint offers today"
# A stand-in for git that notes what it was asked and answers with LS_REMOTE_STATUS.
FAKE_GIT = r"""
git() {
  printf 'git %s\n' "$*" >> "${LOG}"
  return "${LS_REMOTE_STATUS:-0}"
}
"""


def text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def steps() -> dict[str, str]:
    """The steps in their order: name and text."""
    found = re.findall(r"^      - name: (.*)\n((?:(?:        .*)?\n)+)", text() + "\n", re.MULTILINE)
    return dict(found)


def script(step: str) -> str:
    run = re.search(r"^        run: \|\n((?:(?:          .*)?\n)+)", step, re.MULTILINE)
    if run is None:
        raise AssertionError("the step has no script")
    return textwrap.dedent(run[1])


class BothLinesTests(unittest.TestCase):
    def test_every_day_with_a_read_only_token(self) -> None:
        workflow = text()
        self.assertRegex(workflow, r"\non:\n  schedule:\n    - cron: \"10 1 \* \* \*\"")
        self.assertIn("\npermissions:\n  contents: read\n\njobs:\n", workflow)
        self.assertNotIn("secrets.", workflow)
        self.assertNotRegex(workflow, r":\s*write\b")
        self.assertIn("    timeout-minutes: ", workflow)


@unittest.skipIf(ON_THE_2_0_LINE, "the tree has caramos-upgrade's tool: its file runs its own tree")
class MainTests(unittest.TestCase):
    """A main without caramos-upgrade: the copy that runs caramos-2.0's tool."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="caramos-mint-data-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def run_step(self, name: str, cwd: Path, **env: str) -> tuple[subprocess.CompletedProcess[str], str, str]:
        """The step's script with the stand-in for git; and what it asked, and what it wrote for the next steps."""
        log, output = self.folder / "log", self.folder / "output"
        log.write_text("", encoding="utf-8")
        output.write_text("", encoding="utf-8")
        given = {"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "LOG": str(log),
                 "GITHUB_OUTPUT": str(output), "REPOSITORY": "https://github.com/VN-Linux-Family/CaramOS",
                 "TOOL": TOOL, **env}
        result = subprocess.run(["bash", "-e", "-c", FAKE_GIT + script(steps()[name])], cwd=cwd, env=given,
                                capture_output=True, text=True, check=False)
        return result, log.read_text(encoding="utf-8"), output.read_text(encoding="utf-8")

    def test_the_steps(self) -> None:
        self.assertEqual(list(steps()), [BRANCH_STEP, CHECKOUT_STEP, COMPARE_STEP])
        branch, checkout, compare = steps().values()
        self.assertIn("        id: branch\n", branch)
        self.assertIn("          REPOSITORY: ${{ github.server_url }}/${{ github.repository }}\n", branch)
        for step in (checkout, compare):
            self.assertIn("        if: steps.branch.outputs.found == 'yes'\n", step)
        self.assertIn("        uses: actions/checkout@", checkout)
        self.assertIn("          ref: caramos-2.0\n          persist-credentials: false\n", checkout)
        self.assertIn(f"          TOOL: {TOOL}\n", compare)
        self.assertIn('python3 -I "${TOOL}" check\n', script(compare))

    def test_the_branch_is_looked_for(self) -> None:
        for status, found, red in (("0", "found=yes\n", False), ("2", "", False), ("128", "", True), ("1", "", True)):
            with self.subTest(status=status):
                result, asked, output = self.run_step(BRANCH_STEP, self.folder, LS_REMOTE_STATUS=status)
                self.assertEqual(asked, "git ls-remote --exit-code --heads https://github.com/VN-Linux-Family/CaramOS "
                                        "caramos-2.0\n")
                self.assertEqual(output, found)
                self.assertEqual(result.returncode != 0, red, result.stdout + result.stderr)
                if status == "2":
                    self.assertIn("::notice::There is no branch caramos-2.0", result.stdout)

    def test_the_tool_decides(self) -> None:
        # Without the tool: green, a notice. With it: its exit status is the run's (0 same, 1 differs, 2 unreadable).
        result, _, _ = self.run_step(COMPARE_STEP, self.folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"::notice::caramos-2.0 has no {TOOL}", result.stdout)
        tool = self.folder / TOOL
        tool.parent.mkdir(parents=True)
        for status in (0, 1, 2):
            with self.subTest(status=status):
                tool.write_text(f"import sys\nprint('asked:', sys.argv[1:], sys.flags.isolated)\nsys.exit({status})\n",
                                encoding="utf-8")
                result, _, _ = self.run_step(COMPARE_STEP, self.folder)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertEqual(result.stdout, "asked: ['check'] 1\n")


@unittest.skipUnless(ON_THE_2_0_LINE, "the tree has no caramos-upgrade: its copy checks out caramos-2.0")
class TwoZeroTests(unittest.TestCase):
    """caramos-2.0, and main with caramos-upgrade: the file runs the tree it lives in."""

    def test_its_own_tree(self) -> None:
        workflow = text()
        self.assertNotRegex(workflow, r"\n\s*ref:", "keep caramos-2.0's own file of this name when it takes main in")
        self.assertIn(f"python3 -I {TOOL} check", workflow)


if __name__ == "__main__":
    unittest.main()
