"""changed-packages.sh: which small packages a run of pr-checks.yml builds. A real git repository in a temporary folder
plays the pull request's merge commit; nothing is built."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / ".github/scripts/changed-packages.sh"
APP_CENTER = "caramos-app-center"
EVERYTHING = [APP_CENTER, "caramos-business", "caramos-gtk-trim", "caramos-ky-so", "xfce4-caramos-plugin",
              "xfce4-panel", "xfce4-settings", "xfce4-taskmanager", "xfdesktop4"]


class ChangedPackagesTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="changed-packages-")
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name)
        self.git("init", "-q", "-b", "base")
        self.commit("README.md")

    def git(self, *command: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false",
                        *command], cwd=self.repo, check=True, capture_output=True)

    def commit(self, *names: str) -> None:
        for name in names:
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("changed\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "c")

    def merge_of(self, *names: str) -> None:
        """HEAD becomes the merge of a pull request that changes `names` into a base that has moved on."""
        self.git("checkout", "-q", "-b", "change")
        self.commit(*names)
        self.git("checkout", "-q", "base")
        self.commit("packages/caramos-ky-so/moved-on-in-the-base")
        self.git("merge", "-q", "--no-ff", "-m", "m", "change")

    def run_script(self, event: str) -> tuple[list[str], str, str]:
        summary = self.repo / ".git/summary"
        done = subprocess.run([str(SCRIPT)], cwd=self.repo, check=True, capture_output=True, text=True,
                              env=dict(os.environ, GITHUB_EVENT_NAME=event, GITHUB_STEP_SUMMARY=str(summary)))
        return json.loads(done.stdout), done.stderr, summary.read_text(encoding="utf-8") if summary.exists() else ""

    def test_a_pull_request_that_touches_none_gets_the_app_center_and_says_what_is_left_out(self) -> None:
        self.merge_of("packages/caramos-ota/x", "packages/caramos-business-other/x")
        packages, said, summary = self.run_script("pull_request")
        self.assertEqual([APP_CENTER], packages)
        for name in EVERYTHING[1:]:
            self.assertIn(name, said)
            self.assertIn(name, summary)

    def test_a_pull_request_gets_the_packages_it_changes(self) -> None:
        self.merge_of("packages/caramos-business/a/b", "packages/xfce4-caramos-plugin/src/c.c")
        self.assertEqual([APP_CENTER, "caramos-business", "xfce4-caramos-plugin"], self.run_script("pull_request")[0])

    def test_a_change_of_the_checks_themselves_builds_everything(self) -> None:
        for name in (".github/workflows/pr-checks.yml", ".github/scripts/changed-packages.sh"):
            with self.subTest(name=name):
                self.setUp()
                self.merge_of(name)
                self.assertEqual(EVERYTHING, self.run_script("pull_request")[0])

    def test_a_push_and_a_run_by_hand_build_everything(self) -> None:
        self.merge_of("docs/x.md")
        for event in ("push", "workflow_dispatch"):
            with self.subTest(event=event):
                self.assertEqual((EVERYTHING, "", ""), self.run_script(event))

    def test_a_git_error_builds_everything(self) -> None:
        # One commit only, as in a checkout without fetch-depth 2: there is no HEAD^1.
        self.assertEqual(EVERYTHING, self.run_script("pull_request")[0])


if __name__ == "__main__":
    unittest.main()
