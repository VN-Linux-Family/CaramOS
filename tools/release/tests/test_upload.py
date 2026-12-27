"""upload.py: every check before an upload that a program can make (docs/caramos-1.7-packages/plan-phase-4a-release.md,
Task 4).

Each test starts from a world in which everything is right and changes one thing, which must give exactly one
refusal. The repository is a small real git repository in a temporary folder; Launchpad, GitHub, the commands of
checks 5 and 6, the clock and the terminal are fakes. No test reaches a server.
"""

from __future__ import annotations

import contextlib
import dataclasses
import gzip
import io
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import ppa
import rollout_row
import upload

TOP = Path(__file__).resolve().parents[3]
API = "https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu/"
WEB = "https://launchpad.net/~vietnamlinuxfamily/+archive/ubuntu/"
LIST = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"
OTA_LIB = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/"
DESKTOP_BINARIES = ("caramos-branding", "caramos-desktop-cinnamon", "caramos-desktop-xfce",
                    "caramos-settings-cinnamon", "caramos-settings-common", "caramos-settings-xfce")
VEYON_BINARIES = ("libveyon-core", "veyon-master", "veyon-service")
FCITX5_BINARIES = ("fcitx5", "fcitx5-data")
COMMITTED = "2026-12-23T08:00:00+00:00"
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
PATCH_TITLE = "Bản vá Cinnamon không còn áp được lên Cinnamon mới của Mint"

FCITX5_MAKEFILE = """\
SHELL := /usr/bin/env bash

PACKAGE := fcitx5
PPA ?= ppa:vietnamlinuxfamily/caram-os
GPG_KEY ?= someone@example.invalid
UBUNTU_VERSION := 5.1.7-1build3
VERSION := 5.1.7-1build3+caramos2
PATCHES := caramos-tray-icon-without-focus.patch \\
\tcaramos-xsettings-ungrab-at-once.patch
BUILD := build

.PHONY: help print-version source upload

help:
\t@echo help

print-version:
\t@printf '%s %s\\n' '$(PACKAGE)' '$(VERSION)'

source:
\tmkdir -p $(BUILD)
\techo build the source of $(VERSION) with $(PATCHES)

upload:
\tdput '$(PPA)' $(BUILD)/$(PACKAGE)_$(VERSION)_source.changes
"""

VEYON_MAKEFILE = """\
PACKAGE := veyon
VERSION := 4.7.5+repack1-1ubuntu5+caramos1

print-version:
\t@printf '%s %s\\n' '$(PACKAGE)' '$(VERSION)'

source:
\techo source
"""


def changelog(source: str, version: str, distribution: str = "noble") -> str:
    return (f"{source} ({version}) {distribution}; urgency=medium\n\n  * A change.\n\n"
            " -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  Wed, 23 Dec 2026 08:00:00 +0000\n")


def control(source: str, *binaries: str) -> str:
    return f"Source: {source}\n\n" + "\n".join(f"Package: {name}\nArchitecture: all\n" for name in binaries)


def git(repo: Path, *args: str) -> str:
    environment = dict(os.environ, GIT_AUTHOR_DATE=COMMITTED, GIT_COMMITTER_DATE=COMMITTED,
                       GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
                       GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid",
                       GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True,
                          env=environment).stdout.strip()


TEMPLATES: dict[str, Path] = {}


def setUpModule() -> None:
    TEMPLATES["folder"] = Path(tempfile.mkdtemp(prefix="caramos-upload-templates-"))


def tearDownModule() -> None:
    shutil.rmtree(TEMPLATES.pop("folder"), ignore_errors=True)
    TEMPLATES.clear()


def make_repo(folder: Path, ota: str) -> Path:
    """A copy of the repository of that caramos-ota version; each is made once (a copy is far quicker than git)."""

    if ota not in TEMPLATES:
        TEMPLATES[ota] = _make_repo(TEMPLATES["folder"] / ota, ota)
    repo = folder / "repo"
    shutil.copytree(TEMPLATES[ota], repo, symlinks=True)
    return repo


def _make_repo(folder: Path, ota: str) -> Path:
    files = {
        "packages/caramos-ota/debian/changelog": changelog("caramos-ota", ota),
        "packages/caramos-ota/debian/control": control("caramos-ota", "caramos-ota"),
        LIST: json.dumps({"schema": 1, "release": "1.7.0", "may_remove": {},
                          "with_this_release": list(DESKTOP_BINARIES), "packages": {
            "caramos-ky-so": "0.1.1", "fcitx5": "5.1.7-1build3+caramos2", "fcitx5-data": "5.1.7-1build3+caramos2",
            "libveyon-core": "4.11.7+repack1-0caramos1", "veyon-master": "4.11.7+repack1-0caramos1",
            "veyon-service": "4.11.7+repack1-0caramos1"}}, indent=2) + "\n",
        OTA_LIB + "constants.py": "VERSION = 1\n",
        OTA_LIB + "release_metadata.py": "RELEASE = '1.7.0'\n",
        OTA_LIB + "release_history.py": "HISTORY = []\n",
        f"{rollout_row.MIGRATIONS}/20261201090000_a_step/migration.py": "def run(context):\n    pass\n",
        "packages/caramos-ota/payload/step.sh": "echo step\n",
        "packages/caramos-ota/README.md": "caramos-ota\n",
        "packages/caramos-desktop/debian/changelog": changelog("caramos-desktop", "1.7.0-0caramos1"),
        "packages/caramos-desktop/debian/control": control("caramos-desktop", *DESKTOP_BINARIES),
        "packages/caramos-desktop/payload/file": "desktop\n",
        "packages/caramos-artwork/debian/changelog": changelog("caramos-artwork", "0.1"),
        "packages/caramos-artwork/debian/control": control("caramos-artwork", "caramos-artwork"),
        "packages/caramos-ky-so/debian/changelog": changelog("caramos-ky-so", "0.1.1"),
        "packages/caramos-ky-so/debian/control": control("caramos-ky-so", "caramos-ky-so"),
        "packages/caramos-ky-so/payload/ky.py": "print('ky')\n",
        "packages/caramos-ky-so/README.md": "ky so\n",
        "packages/caramos-ky-so/tests/test_ky.py": "pass\n",
        "packages/fcitx5/Makefile": FCITX5_MAKEFILE,
        "packages/fcitx5/changelog-entry.txt": "  * The tray.\n",
        "packages/fcitx5/caramos-tray-icon-without-focus.patch": "patch 1\n",
        "packages/veyon/Makefile": VEYON_MAKEFILE,
        "packages/veyon/patches/one.patch": "patch\n",
        "packages/veyon/4.11/debian/changelog": changelog("veyon", "4.11.7+repack1-0caramos1"),
        "packages/veyon/4.11/debian/control": control("veyon", *VEYON_BINARIES),
        "packages/veyon/4.11/Makefile": "VERSION := 4.11.7\nsource:\n\techo source\n",
        "tools/unconfirmed_copyright.py": "raise SystemExit(0)\n",
        "tools/unconfirmed_accepted.tsv": "# who decided\n",
    }
    repo = folder / "repo"
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(repo, "init", "-q", "-b", "caramos-1.7-packages")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "first")
    return repo


def change(repo: Path, files: dict[str, str | None], message: str = "change") -> str:
    for name, text in files.items():
        path = repo / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def stanza(package: str, version: str, source: str) -> str:
    return f"Package: {package}\nSource: {source}\nArchitecture: all\nVersion: {version}\n"


class Launchpad:
    """Both PPAs, built from what a test puts on them: sources, their builds, the index and the .changes."""

    def __init__(self, binaries: dict[str, tuple[str, ...]], others: tuple[str, ...] = ("unrelated",)):
        self.binaries = binaries
        self.others = others  # packages in both indexes that no test speaks of
        self.entries: dict[tuple[str, str], list[dict]] = {}
        self.asked: list[str] = []
        self.dead = False
        self.number = 1000

    def put(self, archive: str, source: str, version: str, *, status: str = "Published",
            build: str = "Successfully built", commit: str | None = None, offered: bool = True,
            series: str = "noble") -> None:
        self.number += 1
        self.entries.setdefault((archive, source), []).insert(0, {
            "number": self.number, "version": version, "status": status, "build": build, "commit": commit,
            "series": series,
            "offered": offered and status == "Published" and build == "Successfully built"})

    def _index(self, archive: str, series: str) -> bytes:
        stanzas = []
        for (where, source), entries in self.entries.items():
            if where != archive:
                continue
            for entry in entries:
                if entry["offered"] and entry["series"] == series:
                    stanzas += [stanza(name, entry["version"], source) for name in self.binaries[source]]
        stanzas += [stanza(name, "1.0", name) for name in self.others]
        return gzip.compress("\n".join(stanzas).encode())

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        if self.dead:
            raise ppa.PpaError(f"{url}: no answer after 2 tries (HTTP 503)")
        for archive in (ppa.MAIN, ppa.TEST):
            for series in ppa.BY_UBUNTU.values():
                if url == ppa.index_url(archive, series):
                    return self._index(archive, series.ubuntu)
            prefix = API + archive
            match = re.fullmatch(re.escape(prefix) + r"\?ws\.op=getPublishedSources&source_name=([^&]+)"
                                 r"&exact_match=true&ws\.size=300", url)
            if match:
                entries = self.entries.get((archive, match[1]), [])
                return json.dumps({"total_size": len(entries), "entries": [{
                    "self_link": f"{prefix}/+sourcepub/{entry['number']}", "status": entry["status"],
                    "source_package_name": match[1], "source_package_version": entry["version"],
                    "distro_series_link": f"https://api.launchpad.net/1.0/ubuntu/{entry['series']}",
                } for entry in entries]}).encode()
            for (where, source), entries in self.entries.items():
                for entry in entries:
                    link = f"{prefix}/+sourcepub/{entry['number']}"
                    if where != archive:
                        continue
                    if url == link + "?ws.op=getBuilds":
                        return json.dumps({"entries": [{
                            "arch_tag": "amd64", "buildstate": entry["build"],
                            "web_link": f"{WEB}{archive}/+build/{entry['number']}"}]}).encode()
                    if url == link + "?ws.op=changesFileUrl":
                        return json.dumps(f"https://launchpad.net/~vietnamlinuxfamily/+archive/ubuntu/{archive}"
                                          f"/+files/{source}_{entry['version']}_source.changes").encode()
                    if url == (f"https://launchpad.net/~vietnamlinuxfamily/+archive/ubuntu/{archive}/+files/"
                               f"{source}_{entry['version']}_source.changes"):
                        lines = f"\n  * Commit: {entry['commit']}" if entry["commit"] else ""
                        return (f"Format: 1.8\nSource: {source}\nVersion: {entry['version']}\nChanges:\n"
                                f" {source} ({entry['version']}) noble; urgency=medium\n .\n   * A change.{lines}\n"
                                ).encode()
        raise AssertionError(f"no recorded answer for {url}")


class GitHub:
    """GitHub's answers by path; counts how often each path is asked."""

    def __init__(self):
        self.answers: dict[str, object] = {}
        self.asked: list[str] = []
        self.dead = False

    def __call__(self, path: str) -> object:
        self.asked.append(path)
        if self.dead:
            raise upload.NoAnswer(f"{path}: no answer after 2 tries (HTTP 502)")
        if path not in self.answers:
            raise AssertionError(f"no recorded answer for {path}")
        return self.answers[path]


PUSH, PULL_REQUEST = 501, 502  # the check suites of this commit: its push run, and that of its pull request


def check_run(name: str, conclusion: str | None = "success", number: int = 1, status: str = "completed",
              suite: int = PUSH) -> dict:
    return {"id": number, "name": name, "status": status, "conclusion": conclusion, "check_suite": {"id": suite},
            "html_url": f"https://github.com/VN-Linux-Family/CaramOS/runs/{number}"}


class Case(unittest.TestCase):
    """A repository, a world in which every check passes, and helpers to change one thing."""

    folder = "caramos-desktop"
    archive = ppa.TEST
    n: str | None = "3"
    ota = "1.6.0-0caramos1"

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caramos-upload-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = make_repo(self.tmp, self.ota)
        self.launchpad = Launchpad({
            "caramos-ota": ("caramos-ota",), "caramos-desktop": DESKTOP_BINARIES,
            "caramos-artwork": ("caramos-artwork",), "caramos-ky-so": ("caramos-ky-so",),
            "fcitx5": FCITX5_BINARIES, "veyon": VEYON_BINARIES,
        })
        self.github = GitHub()
        self.ran: list[tuple[tuple[str, ...], Path]] = []
        self.exits: dict[str, int] = {}
        self.answer: str | None = None
        self.questions: list[str] = []
        self.cache = self.tmp / "cache"
        self.did: list[tuple[list[str], Path, dict[str, str]]] = []  # what builds, signs and sends
        self.world = upload.World(
            launchpad=self.launchpad, github=self.github, git=self._git, run=self._run,
            now=lambda: NOW, ask=self._ask, do=self._do)
        lp = self.launchpad
        # The main PPA as machines have it today.
        lp.put(ppa.MAIN, "caramos-ota", "1.6.0-0caramos1")
        lp.put(ppa.MAIN, "caramos-ky-so", "0.1.1")
        lp.put(ppa.MAIN, "fcitx5", "5.1.7-1build3+caramos2")
        lp.put(ppa.MAIN, "veyon", "4.11.7+repack1-0caramos1")
        self.head = git(self.repo, "rev-parse", "HEAD")
        self.set_up_world()

    # ---- the fakes ----

    def _git(self, *args: str) -> str:
        result = subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise upload.GitFailed(f"git {' '.join(args)}: {result.stderr.strip()}")
        return result.stdout

    def _run(self, command: list[str], cwd: Path) -> tuple[int, str]:
        self.ran.append((tuple(command), Path(cwd)))
        for word, code in self.exits.items():
            if any(word in part for part in command):
                return code, f"{word} said no"
        return 0, ""

    def _do(self, command: list[str], cwd: Path, environment: dict[str, str]) -> int:
        self.did.append((command, Path(cwd), environment))
        return 0

    def _ask(self, question: str) -> str | None:
        self.questions.append(question)
        return self.answer

    # ---- the world in which everything is right ----

    def required(self) -> list[str]:
        names = list(upload.PR_CHECKS)
        if self.archive == ppa.MAIN:
            names += list(upload.ISO_BUILDS) + list(upload.PATH_FILTERED.values())
        return names

    def set_check_runs(self, runs: list[dict], sha: str | None = None) -> None:
        sha = sha or self.head
        for page in range(1, 4):
            chunk = runs[(page - 1) * 100:page * 100]
            self.github.answers[f"commits/{sha}/check-runs?filter=all&per_page=100&page={page}"] = {
                "total_count": len(runs), "check_runs": chunk}
        self.github.answers[f"actions/runs?head_sha={sha}&per_page=100&page=1"] = {
            "total_count": 2, "workflow_runs": [{"id": 1, "check_suite_id": PUSH, "event": "push"},
                                                {"id": 2, "check_suite_id": PULL_REQUEST, "event": "pull_request"}]}

    def set_up_world(self) -> None:
        gh, lp = self.github, self.launchpad
        self.head = git(self.repo, "rev-parse", "HEAD")
        gh.answers[f"compare/caramos-1.7-packages...{self.head}"] = {"status": "identical"}
        gh.answers[f"compare/caramos-2.0...{self.head}"] = {"status": "diverged"}
        gh.answers[f"compare/main...{self.head}"] = {"status": "diverged"}
        self.set_check_runs([check_run(name, number=index + 1) for index, name in enumerate(self.required())])
        gh.answers["actions/workflows/cinnamon-patches.yml/runs?status=completed&per_page=100&page=1"] = {
            "total_count": 1, "workflow_runs": [{
                "id": 7, "conclusion": "success", "run_started_at": "2026-12-23T09:00:00Z",
                "html_url": "https://github.com/VN-Linux-Family/CaramOS/actions/runs/7"}]}
        gh.answers["issues?state=open&per_page=100&page=1"] = [
            {"number": 12, "title": "Another issue", "html_url": "https://github.com/x/12"}]
        if self.archive == ppa.MAIN:
            gh.answers["git/ref/tags/v1.7.0"] = {"object": {"type": "commit", "sha": self.head}}
            gh.answers["git/ref/tags/ota-1.7.0"] = None
            lp.put(ppa.MAIN, "caramos-artwork", "0.1")
            if self.folder == "caramos-ota":
                lp.put(ppa.MAIN, "caramos-desktop", "1.7.0-0caramos1")
            lp.put(ppa.TEST, "caramos-desktop", "1.7.0~test3-0caramos1", commit=self.head)
            lp.put(ppa.TEST, "caramos-ota", "1.7.0~test2-0caramos1", commit=self.head)
            lp.put(ppa.TEST, "caramos-ota", "1.7.0~test3-0caramos1", commit=self.head)
            lp.put(ppa.TEST, "caramos-ky-so", "0.1.2", commit=self.head)
        else:
            lp.put(ppa.TEST, "caramos-artwork", "0.1", commit=self.head)
            lp.put(ppa.TEST, "caramos-desktop", "1.7.0~test2-0caramos1", commit=self.head)
            if self.folder == "caramos-ota":
                lp.put(ppa.TEST, "caramos-desktop", "1.7.0~test3-0caramos1", commit=self.head)

    def break_the_list(self, *changes: dict) -> None:
        """Each change of ppa_packages.json (a value None takes the key out) is refused by check 8."""

        for change_ in changes:
            with self.subTest(change=change_):
                self.setUp()
                data = {**json.loads((self.repo / LIST).read_text()), **change_}
                change(self.repo, {LIST: json.dumps({key: value for key, value in data.items() if value is not None})})
                self.set_up_world()
                self.assert_one(8, "ppa_packages.json")

    # ---- running ----

    def job(self) -> upload.Job:
        return upload.read_job(self.repo, self.folder, self.archive, self.n, launchpad=self.launchpad)

    def refusals(self, **options) -> list[upload.Refusal]:
        self.world.answers.clear()  # a test changes the fakes between two runs
        with contextlib.redirect_stdout(io.StringIO()) as out:
            result = upload.refusals(self.job(), self.world, **options)
        self.printed = out.getvalue()
        return result

    def assert_good(self, **options) -> None:
        result = self.refusals(**options)
        self.assertEqual(result, [], self.printed)

    def assert_one(self, check: int, *words: str, **options) -> upload.Refusal:
        result = self.refusals(**options)
        self.assertEqual([refusal.check for refusal in result], [check], result)
        for word in words:
            self.assertIn(word, result[0].text)
        return result[0]

    def assert_no_answer(self, *words: str) -> None:
        self.world.answers.clear()
        code, out = self.main("--check-only")
        self.assertEqual(code, 2, out)
        for word in ("no answer", *words):
            self.assertIn(word, out)

    def main(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = upload.main([self.folder, "--ppa", "main" if self.archive == ppa.MAIN else "test",
                                *(["--n", self.n] if self.n is not None else []), *args],
                               world=self.world, top=self.repo, cache=self.cache)
        return code, out.getvalue()


class TestPpaDesktop(Case):
    def test_all_good(self):
        job = self.job()
        self.assertEqual(job.version, "1.7.0~test3-0caramos1")
        self.assertEqual(job.source, "caramos-desktop")
        self.assertEqual(job.binaries, frozenset(DESKTOP_BINARIES))
        self.assertEqual(job.commit, self.head)
        self.assert_good()
        self.assertEqual(self.main("--check-only"), (0, self.main("--check-only")[1]))

    def test_read_from_head_not_the_working_tree(self):
        (self.repo / "packages/caramos-desktop/debian/changelog").write_text(
            changelog("caramos-desktop", "9.9.9-0caramos1"))
        self.assertEqual(self.job().version, "1.7.0~test3-0caramos1")

    def test_the_number(self):
        for n in (None, "", "0", "01", "x", "-1", "3 "):
            with self.subTest(n=n):
                self.n = n
                self.assert_one(1, "--n")

    def test_unreleased(self):
        change(self.repo, {"packages/caramos-desktop/debian/changelog":
                           changelog("caramos-desktop", "1.7.0-0caramos1", "UNRELEASED")})
        self.set_up_world()
        self.assert_one(1, "UNRELEASED")

    def test_version_not_higher(self):
        for version, status in (("1.7.0~test3-0caramos1", "Published"), ("1.7.0~test4-0caramos1", "Deleted"),
                                ("1.7.0~test30-0caramos1", "Superseded")):
            with self.subTest(version=version, status=status):
                self.setUp()
                self.launchpad.put(ppa.TEST, "caramos-desktop", version, status=status)
                self.assert_one(2, version)

    def test_a_higher_version_for_another_series(self):
        """CaramOS 2 is on the same PPA for Ubuntu 26.04: 2.0.0~test1 refused every trial of 1.x."""

        self.launchpad.put(ppa.TEST, "caramos-desktop", "2.0.0~test1-0caramos1", series="resolute", offered=False)
        self.assert_good()
        self.launchpad.put(ppa.TEST, "caramos-desktop", "1.7.0~test30-0caramos1", series="noble", offered=False)
        self.assert_one(2, "1.7.0~test30-0caramos1")

    def test_a_number_is_taken_once_whatever_its_series(self):
        version = self.job().version
        self.launchpad.put(ppa.TEST, "caramos-desktop", version, series="resolute", offered=False)
        self.assert_one(2, version)

    def test_not_on_the_branch(self):
        self.github.answers[f"compare/caramos-1.7-packages...{self.head}"] = {"status": "ahead"}
        self.assert_one(3, "caramos-1.7-packages", "main")
        self.github.answers[f"compare/main...{self.head}"] = {"status": "behind"}
        self.assert_good()
        self.github.answers[f"compare/main...{self.head}"] = None  # GitHub does not know the commit
        self.assert_one(3)

    def test_a_commit_that_github_does_not_know(self):
        self.github.answers[f"compare/caramos-1.7-packages...{self.head}"] = None
        self.github.answers[f"compare/main...{self.head}"] = None
        self.github.answers[f"commits/{self.head}/check-runs?filter=all&per_page=100&page=1"] = None
        code, out = self.main("--check-only")
        self.assertEqual(code, 1, out)
        self.assertIn("check 3:", out)
        self.assertIn("check 4: GitHub does not know HEAD", out)

    def test_red_missing_or_running_check(self):
        names = self.required()
        runs = [check_run(name, number=index + 1) for index, name in enumerate(names) if name != "tools/qa tests"]
        self.set_check_runs(runs)
        refusal = self.assert_one(4, "tools/qa tests", "gh workflow run pr-checks.yml")
        self.assertIn("--ref caramos-1.7-packages", refusal.text)
        for conclusion, status in (("cancelled", "completed"), ("skipped", "completed"), ("failure", "completed"),
                                   (None, "in_progress")):
            with self.subTest(conclusion=conclusion):
                self.set_check_runs(runs + [check_run("tools/qa tests", conclusion, 500, status)])
                self.assert_one(4, "tools/qa tests")
        # Failed, then run again with success: the last one counts.
        self.set_check_runs(runs + [check_run("tools/qa tests", "failure", 500),
                                    check_run("tools/qa tests", "success", 501)])
        self.assert_good()
        self.set_check_runs(runs + [check_run("tools/qa tests", "success", 501),
                                    check_run("tools/qa tests", "failure", 502)])
        self.assert_one(4, "tools/qa tests")

    def test_a_failed_path_filtered_job_refuses_the_test_ppa(self):
        runs = [check_run(name, number=index + 1) for index, name in enumerate(self.required())]
        self.set_check_runs(runs + [check_run(upload.PATH_FILTERED["apt-repair.yml"], "failure", 900)])
        self.assert_one(4, "real apt after a power cut")

    def test_a_path_filtered_job_that_is_not_done_refuses_the_test_ppa(self):
        """Started again, cancelled or skipped after a red run, or still in its first run: nobody knows that it is
        green. Only a job that never ran on this commit is let through."""

        name = upload.PATH_FILTERED["apt-repair.yml"]
        runs = [check_run(required, number=index + 1) for index, required in enumerate(self.required())]
        red = check_run(name, "failure", 900)
        for label, after in (("running again", [red, check_run(name, None, 901, "in_progress")]),
                             ("cancelled after red", [red, check_run(name, "cancelled", 901)]),
                             ("skipped after red", [red, check_run(name, "skipped", 901)]),
                             ("the first run still goes", [check_run(name, None, 901, "queued")])):
            with self.subTest(label):
                self.set_check_runs(runs + after)
                self.assert_one(4, name, "gh workflow run apt-repair.yml")
        self.set_check_runs(runs + [red, check_run(name, "success", 901)])
        self.assert_good()

    def test_the_checks_of_a_pull_request_are_not_checks_of_this_commit(self):
        """They ran on its merge with the base, and there a small package that it does not change has no job at all."""

        names = self.required()
        self.set_check_runs([check_run(name, number=index + 1, suite=PULL_REQUEST)
                             for index, name in enumerate(names)])
        refusal = self.assert_one(4, "gh workflow run pr-checks.yml")
        for name in names:
            self.assertEqual(refusal.text.count(f"  {name}: only checked as part of a pull request"), 1, refusal.text)
        # A later run of the pull request hides nothing, red or green.
        push = [check_run(name, number=index + 1) for index, name in enumerate(names)]
        self.set_check_runs(push[:-1] + [check_run(names[-1], "failure", 500),
                                         check_run(names[-1], "success", 501, suite=PULL_REQUEST)])
        self.assert_one(4, names[-1], "failure")
        self.set_check_runs(push + [check_run(names[-1], "failure", 501, suite=PULL_REQUEST),
                                    check_run(upload.PATH_FILTERED["apt-repair.yml"], "failure", 502,
                                              suite=PULL_REQUEST)])
        self.assert_good()

    def test_a_check_run_that_belongs_to_no_known_run_is_no_answer(self):
        names = self.required()
        runs = [check_run(name, number=index + 1) for index, name in enumerate(names)]
        address = f"actions/runs?head_sha={self.head}&per_page=100&page=1"
        no_suite = {key: value for key, value in runs[0].items() if key != "check_suite"}
        for label, first in (("no suite", no_suite), ("a suite without an id", dict(runs[0], check_suite={})),
                             ("a suite of no run", dict(runs[0], check_suite={"id": 999}))):
            with self.subTest(label):
                self.set_check_runs([first, *runs[1:]])
                self.assert_no_answer(names[0] if "of no run" in label else "check-runs")
        for label, answer in (("not there", None), ("a run without an event", {
                "total_count": 1, "workflow_runs": [{"id": 1, "check_suite_id": PUSH}]})):
            with self.subTest(label):
                self.set_check_runs(runs)
                self.github.answers[address] = answer
                self.assert_no_answer("actions/runs")
        self.set_check_runs(runs + [{**no_suite, "name": "another app", "id": 900}])
        self.assert_no_answer("check-runs")
        # A check of another program, which no list here names, has no workflow run: at most a warning.
        self.set_check_runs(runs + [dict(check_run("another app", "failure", 900), check_suite={"id": 999})])
        self.assert_good()
        self.assertIn("another app", self.printed)

    def test_a_short_list_is_no_answer(self):
        """GitHub counts more entries than it gave: the missing ones may be the red ones."""

        checks = f"commits/{self.head}/check-runs?filter=all&per_page=100&page=1"
        patches = "actions/workflows/cinnamon-patches.yml/runs?status=completed&per_page=100&page=1"
        for address in (checks, f"actions/runs?head_sha={self.head}&per_page=100&page=1", patches):
            for total in (60, None, "11", True):
                with self.subTest(address=address, total=total):
                    good = self.github.answers[address]
                    self.github.answers[address] = dict(good, total_count=total)
                    self.assert_no_answer("total_count")
                    self.github.answers[address] = good
        self.assert_good()

    def test_an_issue_list_that_is_not_there_is_no_answer(self):
        self.github.answers["issues?state=open&per_page=100&page=1"] = None
        self.assert_no_answer("issues")

    def test_an_alert_is_a_warning(self):
        runs = [check_run(name, number=index + 1) for index, name in enumerate(self.required())]
        self.set_check_runs(runs + [check_run("rebuild alerts", "failure", 900),
                                    check_run("Build ISO xfce (release)", "failure", 901)])
        self.assert_good()
        self.assertIn("rebuild alerts", self.printed)
        self.assertIn("Build ISO xfce (release)", self.printed)

    def test_every_page_of_checks(self):
        names = self.required()
        filler = [check_run(f"other {index}", number=1000 + index) for index in range(150)]
        runs = filler + [check_run(name, number=index + 1) for index, name in enumerate(names)]
        self.set_check_runs(runs)
        self.assert_good()
        self.assertIn(f"commits/{self.head}/check-runs?filter=all&per_page=100&page=2", self.github.asked)
        # A last name on the second page only, red there: seen.
        self.set_check_runs(filler + [check_run(name, number=index + 1) for index, name in enumerate(names)][:-1]
                            + [check_run(names[-1], "failure", 5000)])
        self.assert_one(4, names[-1])

    def test_github_is_asked_once(self):
        self.github.answers[f"compare/caramos-1.7-packages...{self.head}"] = {"status": "ahead"}
        self.github.answers[f"compare/main...{self.head}"] = {"status": "behind"}
        code, out = self.main("--check-only")
        self.assertEqual(code, 0, out)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(upload.refusals(self.job(), self.world), [])  # the same run asks nothing again
        self.assertEqual(len(self.github.asked), len(set(self.github.asked)), self.github.asked)
        self.assertEqual(len(self.launchpad.asked), len(set(self.launchpad.asked)), self.launchpad.asked)

    def test_desktop_before_artwork(self):
        for state in ("absent", "waiting", "failed"):
            with self.subTest(state=state):
                self.setUp()
                self.launchpad.entries[(ppa.TEST, "caramos-artwork")] = []
                if state == "waiting":
                    self.launchpad.put(ppa.TEST, "caramos-artwork", "0.1", build="Needs building")
                elif state == "failed":
                    self.launchpad.put(ppa.TEST, "caramos-artwork", "0.1", build="Failed to build")
                if state != "absent":
                    self.launchpad.put(ppa.MAIN, "caramos-artwork", "0.1")  # check 8 is content
                    self.assert_one(7, "caramos-artwork", state.upper())
                else:
                    refusals = self.refusals()
                    self.assertIn(7, [refusal.check for refusal in refusals])

    def test_a_listed_package_is_not_there(self):
        self.launchpad.entries[(ppa.MAIN, "caramos-ky-so")] = []
        self.assert_one(8, "caramos-ky-so")
        # On the test PPA at a higher version: good for a test upload.
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2")
        self.assert_good()

    def test_the_list_as_the_stamp_writes_it(self):
        # The tree has caramos-ky-so 0.1.2, the list 0.1.1: the stamp raises it, so 0.1.2 must be somewhere.
        change(self.repo, {"packages/caramos-ky-so/debian/changelog": changelog("caramos-ky-so", "0.1.2")})
        self.set_up_world()
        self.assert_one(8, "caramos-ky-so", "0.1.2")
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2")
        self.assert_good()

    def test_patch_check(self):
        runs = "actions/workflows/cinnamon-patches.yml/runs?status=completed&per_page=100&page=1"
        good = self.github.answers[runs]["workflow_runs"][0]
        for name, run, now in (("red", dict(good, conclusion="failure"), NOW),
                               ("25 hours old", good, NOW + timedelta(hours=22)),
                               ("older than the commit", dict(good, run_started_at="2026-12-23T07:59:00Z"), NOW)):
            with self.subTest(name=name):
                self.github.answers[runs] = {"total_count": 1, "workflow_runs": [run]}
                self.world = upload.World(launchpad=self.launchpad, github=self.github, git=self._git,
                                          run=self._run, now=lambda now=now: now, ask=self._ask)
                self.assert_one(11, "gh workflow run cinnamon-patches.yml")
        # 23 hours and 59 minutes: still good.
        self.github.answers[runs] = {"total_count": 1, "workflow_runs": [good]}
        self.world = upload.World(launchpad=self.launchpad, github=self.github, git=self._git, run=self._run,
                                  now=lambda: NOW + timedelta(hours=20, minutes=59), ask=self._ask)
        self.assert_good()
        self.github.answers[runs] = {"total_count": 0, "workflow_runs": []}
        self.world = upload.World(launchpad=self.launchpad, github=self.github, git=self._git,
                                  run=self._run, now=lambda: NOW, ask=self._ask)
        self.assert_one(11, "gh workflow run cinnamon-patches.yml")

    def test_patch_issue_open(self):
        runs = "actions/workflows/cinnamon-patches.yml/runs?status=completed&per_page=100&page=1"
        self.github.answers[runs]["workflow_runs"][0]["conclusion"] = "failure"
        self.github.answers["issues?state=open&per_page=100&page=1"].append(
            {"number": 42, "title": PATCH_TITLE, "html_url": "https://github.com/VN-Linux-Family/CaramOS/issues/42"})
        self.github.answers["issues/42"] = {"number": 42, "title": PATCH_TITLE, "state": "open",
                                            "html_url": "https://github.com/VN-Linux-Family/CaramOS/issues/42"}
        refusals = self.refusals()
        self.assertEqual([refusal.check for refusal in refusals], [11, 11])
        self.assertIn("#42", " ".join(refusal.text for refusal in refusals))
        # `make upload-test` of the package cannot hand it on, so the text has the whole command.
        self.assertIn("python3 -I tools/release/upload.py caramos-desktop --ppa test --n 3 --key KEY "
                      "--known-patch-issue 42", refusals[1].text)
        self.assertEqual(self.questions, [])
        # The way round: the issue's number typed.
        self.answer = "42"
        self.assert_good(known_patch_issue="42")
        self.assertIn(PATCH_TITLE, self.printed)
        self.assertEqual(len(self.questions), 1)
        # Another number typed; no terminal.
        for answer in ("41", None):
            with self.subTest(answer=answer):
                self.answer = answer
                self.assert_one(11, known_patch_issue="42")
        # The run must still be of the last 24 hours, also on that day.
        self.answer = "42"
        self.github.answers[runs]["workflow_runs"][0]["run_started_at"] = "2026-12-22T11:00:00Z"
        self.assert_one(11, "24 hours", known_patch_issue="42")

    def test_what_is_confirmed_is_true(self):
        """The person who types the number reads what the newest run says, and whether it saw this commit."""

        runs = "actions/workflows/cinnamon-patches.yml/runs?status=completed&per_page=100&page=1"
        issue = {"number": 42, "title": PATCH_TITLE, "state": "open",
                 "html_url": "https://github.com/VN-Linux-Family/CaramOS/issues/42"}
        self.github.answers["issues?state=open&per_page=100&page=1"].append(issue)
        self.github.answers["issues/42"] = issue
        run = self.github.answers[runs]["workflow_runs"][0]
        self.answer = "42"
        nobody, unknown = "nobody has tried the patches of this commit", "not known to apply"
        for conclusion, began, said, unsaid in (
                ("failure", "2026-12-23T09:00:00Z", [unknown], [nobody]),
                ("failure", "2026-12-23T07:00:00Z", [unknown, nobody], []),
                ("success", "2026-12-23T07:00:00Z", [nobody], [unknown]),
                ("success", "2026-12-23T09:00:00Z", [], [unknown, nobody])):
            with self.subTest(conclusion=conclusion, began=began):
                run.update(conclusion=conclusion, run_started_at=began)
                self.assert_good(known_patch_issue="42")
                for words in [conclusion, *said]:
                    self.assertIn(words, self.printed)
                for words in unsaid:
                    self.assertNotIn(words, self.printed)
        # A run that did not try the patches says nothing, and no typed number stands in for it.
        self.questions.clear()
        for conclusion in ("cancelled", "startup_failure", "timed_out", None):
            with self.subTest(conclusion=conclusion):
                run.update(conclusion=conclusion)
                self.assert_one(11, str(conclusion), "gh workflow run cinnamon-patches.yml", known_patch_issue="42")
        self.assertEqual(self.questions, [])

    def test_a_patch_run_from_the_future_is_no_answer(self):
        runs = "actions/workflows/cinnamon-patches.yml/runs?status=completed&per_page=100&page=1"
        self.github.answers[runs]["workflow_runs"][0]["run_started_at"] = "2026-12-23T12:00:01Z"
        self.assert_no_answer("later than now")

    def test_a_known_issue_that_is_not_the_open_one(self):
        self.github.answers["issues/43"] = {"number": 43, "title": "Something else", "state": "open",
                                            "html_url": "https://github.com/VN-Linux-Family/CaramOS/issues/43"}
        self.answer = "43"
        self.assert_one(11, "43", known_patch_issue="43")

    def test_no_answer_is_exit_2(self):
        for which in ("launchpad", "github"):
            with self.subTest(which=which):
                self.setUp()
                getattr(self, which).dead = True
                code, out = self.main("--check-only")
                self.assertEqual(code, 2, out)
                self.assertIn("no answer", out)

    def test_all_reasons_at_once(self):
        change(self.repo, {"packages/caramos-desktop/debian/changelog":
                           changelog("caramos-desktop", "1.7.0-0caramos1", "UNRELEASED")})
        self.set_up_world()
        self.github.answers[f"compare/caramos-1.7-packages...{self.head}"] = {"status": "ahead"}
        self.set_check_runs([])
        self.launchpad.entries[(ppa.TEST, "caramos-artwork")] = []
        self.launchpad.entries[(ppa.MAIN, "caramos-ky-so")] = []
        self.launchpad.put(ppa.TEST, "caramos-desktop", "1.7.0~test9-0caramos1")
        self.github.answers["actions/workflows/cinnamon-patches.yml/runs?status=completed&per_page=100&page=1"] = {
            "total_count": 0, "workflow_runs": []}
        checks = sorted({refusal.check for refusal in self.refusals()})
        self.assertEqual(checks, [1, 2, 3, 4, 7, 8, 11])
        code, out = self.main("--check-only")
        self.assertEqual(code, 1)
        for number in (1, 2, 3, 4, 7, 8, 11):
            self.assertIn(f"check {number}:", out)


class TestPpaOta(Case):
    folder = "caramos-ota"

    def test_all_good(self):
        self.assertEqual(self.job().version, "1.7.0~test3-0caramos1")
        self.assert_good()

    def test_ota_before_desktop(self):
        for state in ("absent", "waiting", "another n"):
            with self.subTest(state=state):
                self.setUp()
                self.launchpad.entries[(ppa.TEST, "caramos-desktop")] = []
                if state == "waiting":
                    self.launchpad.put(ppa.TEST, "caramos-desktop", "1.7.0~test3-0caramos1", build="Building")
                elif state == "another n":
                    self.launchpad.put(ppa.TEST, "caramos-desktop", "1.7.0~test2-0caramos1")
                self.assert_one(7, "caramos-desktop 1.7.0~test3-0caramos1")

    def test_n_for_a_single_package_is_refused(self):
        self.folder, self.n = "caramos-ky-so", "3"
        self.assert_one(1, "--n")

    def test_the_list_must_be_a_list(self):
        self.break_the_list({"release": None}, {"schema": 2}, {"packages": {}})


class TestPpaSingle(Case):
    folder = "caramos-ky-so"
    n = None

    def setUp(self) -> None:
        super().setUp()
        change(self.repo, {"packages/caramos-ky-so/debian/changelog": changelog("caramos-ky-so", "0.1.2")})
        self.set_up_world()

    def test_all_good(self):
        job = self.job()
        self.assertEqual((job.source, job.version, job.n), ("caramos-ky-so", "0.1.2", None))
        self.assert_good()
        self.assertNotIn(11, [refusal.check for refusal in self.refusals()])

    def test_same_number_other_content(self):
        tested = self.head
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2", commit=tested)
        # Unchanged: already there, nothing to send, exit 0.
        self.assert_good()
        self.assertIsNotNone(upload.already_there(self.job(), self.world))
        code, out = self.main()
        self.assertEqual(code, 0, out)
        self.assertIn("already there", out)
        # Changed: a new number.
        change(self.repo, {"packages/caramos-ky-so/payload/ky.py": "print('changed')\n"})
        self.set_up_world()
        self.launchpad.entries[(ppa.TEST, "caramos-ky-so")] = []
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2", commit=tested)
        self.assertIsNone(upload.already_there(self.job(), self.world))
        self.assert_one(10, "new number", "payload/ky.py")

    def test_already_there_does_not_hide_a_test_number(self):
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2", commit=self.head)
        self.n = "3"
        code, out = self.main("--check-only")
        self.assertEqual(code, 1, out)
        self.assertIn("check 1: --n 3", out)

    def test_an_empty_n_is_no_n(self):
        """`make upload` of a single package hands over --n '$(N)' with N empty (Task 15)."""

        self.n = ""
        self.assertIsNone(self.job().n)
        self.assert_good()

    def test_already_there_without_a_commit_line(self):
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2", commit=None)
        self.assertIsNone(upload.already_there(self.job(), self.world))
        self.assert_one(10, "Commit:")

    def test_a_tested_commit_that_is_not_in_this_clone(self):
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2", commit="f" * 40)
        self.assert_one(10, f"git fetch origin {'f' * 40}")

    def test_a_folder_without_a_changelog(self):
        self.folder = "fcitx5"
        job = self.job()
        self.assertEqual((job.source, job.version), ("fcitx5", "5.1.7-1build3+caramos2"))
        self.assertEqual(job.binaries, frozenset(FCITX5_BINARIES))
        self.assert_good()


class TestPpaArtwork(Case):
    folder = "caramos-artwork"
    n = None

    def setUp(self) -> None:
        super().setUp()
        self.launchpad.entries[(ppa.TEST, "caramos-artwork")] = []

    def test_all_good(self):
        self.assert_good()
        self.assertTrue(any("vendor.py" in " ".join(command) and cwd.name == "caramos-artwork"
                            for command, cwd in self.ran), self.ran)

    def test_artwork_changed_without_a_number(self):
        self.exits["vendor.py"] = 1
        self.assert_one(6, "vendor.py check vendor")


class TestMain(Case):
    archive = ppa.MAIN
    folder = "caramos-ota"
    n = None
    ota = "1.7.0-0caramos1"

    def test_all_good(self):
        self.assertEqual(self.job().version, "1.7.0-0caramos1")
        self.assert_good()
        self.assertTrue(any("unconfirmed_copyright.py" in " ".join(command) for command, _ in self.ran))
        code, out = self.main("--check-only")
        self.assertEqual(code, 0, out)

    def test_a_tilde_never_goes_to_main(self):
        change(self.repo, {"packages/caramos-ota/debian/changelog": changelog("caramos-ota", "1.7.0~rc1-0caramos1")})
        self.set_up_world()
        self.assertIn(1, [refusal.check for refusal in self.refusals()])

    def test_a_tilde_of_a_single_package(self):
        """Only opensc and captdriver may carry one, and only the one that comes from upstream."""

        for name, version, good in (
                ("caramos-ky-so", "0.1.2~test1", False), ("caramos-ky-so", "0.1.3~rc1", False),
                ("caramos-ky-so", "0.1.3~rc1-0caramos1", False),
                ("opensc", "0.25.0~rc1-1ubuntu0.2+caramos1", True),
                ("opensc", "0.25.0~rc1-1ubuntu0.2+caramos2~1", False),
                ("opensc", "0.25.0~test1-1", False),
                ("printer-driver-captdriver", "0.2.1~git20260813.f2d2da8-0caramos1", True),
                ("printer-driver-captdriver", "0.2.1~git20260813.f2d2da8", False)):
            with self.subTest(name=name, version=version):
                self.setUp()
                self.folder = name
                self.launchpad.binaries[name] = (name,)
                change(self.repo, {f"packages/{name}/debian/changelog": changelog(name, version),
                                   f"packages/{name}/debian/control": control(name, name)})
                self.set_up_world()
                self.launchpad.entries[(ppa.TEST, name)] = []
                self.launchpad.put(ppa.TEST, name, version, commit=self.head)
                if good:
                    self.assert_good()
                else:
                    self.assert_one(1, version)

    def test_n_is_refused_for_main(self):
        self.n = "3"
        self.assertIn(1, [refusal.check for refusal in self.refusals()])

    def test_version_not_higher(self):
        for version, status in (("1.7.0-0caramos1", "Published"), ("1.7.0.1-0caramos1", "Published"),
                                ("1.7.0-0caramos1", "Deleted")):
            with self.subTest(version=version, status=status):
                self.setUp()
                self.launchpad.put(ppa.MAIN, "caramos-ota", version, status=status)
                self.assertIn(2, [refusal.check for refusal in self.refusals()])
        # Higher than the published one, but equal to a deleted one: refused.
        self.setUp()
        self.launchpad.put(ppa.MAIN, "caramos-ota", "1.7.0-0caramos1", status="Deleted")
        self.launchpad.put(ppa.MAIN, "caramos-ota", "1.6.0.1-0caramos1")
        refusal = [refusal for refusal in self.refusals() if refusal.check == 2]
        self.assertEqual(len(refusal), 1)
        self.assertIn("Deleted", refusal[0].text)

    def test_not_the_tag(self):
        self.github.answers["git/ref/tags/v1.7.0"] = None
        self.assert_one(3, "v1.7.0", "ota-1.7.0")
        self.github.answers["git/ref/tags/v1.7.0"] = {"object": {"type": "commit", "sha": "a" * 40}}
        self.assert_one(3, "a" * 40)
        # An annotated tag is followed to its commit.
        self.github.answers["git/ref/tags/v1.7.0"] = {"object": {"type": "tag", "sha": "b" * 40}}
        self.github.answers[f"git/tags/{'b' * 40}"] = {"object": {"type": "commit", "sha": self.head}}
        self.assert_good()
        # ota-<release> for a hotfix.
        self.github.answers["git/ref/tags/v1.7.0"] = None
        self.github.answers["git/ref/tags/ota-1.7.0"] = {"object": {"type": "commit", "sha": self.head}}
        self.assert_good()

    def test_a_rebuild_needs_its_own_tag(self):
        self.folder = "caramos-desktop"
        change(self.repo, {"packages/caramos-desktop/debian/changelog":
                           changelog("caramos-desktop", "1.7.0-0caramos2")})
        self.set_up_world()
        self.launchpad.entries[(ppa.TEST, "caramos-desktop")] = []
        self.launchpad.put(ppa.TEST, "caramos-desktop", "1.7.0~test4-0caramos1", commit=self.head)
        self.github.answers["git/ref/tags/ota-1.7.0-2"] = None
        # The old release's tag on this commit is not enough.
        self.assert_one(3, "ota-1.7.0-2")
        self.github.answers["git/ref/tags/ota-1.7.0-2"] = {"object": {"type": "commit", "sha": self.head}}
        self.assert_good()

    def rebuild(self, folder: str, files: dict[str, str]) -> None:
        """packages/<folder> built again as -0caramos2 on a commit after v1.7.0, with these other changes."""
        self.folder = folder
        release = self.head
        path = f"packages/{folder}/debian/changelog"
        change(self.repo, {path: changelog(folder, "1.7.0-0caramos2") + (self.repo / path).read_text(), **files})
        self.set_up_world()
        self.github.answers["git/ref/tags/v1.7.0"] = {"object": {"type": "commit", "sha": release}}
        self.github.answers["git/ref/tags/ota-1.7.0-2"] = {"object": {"type": "commit", "sha": self.head}}
        self.launchpad.put(ppa.TEST, folder, "1.7.0~test4-0caramos1", commit=self.head)

    def test_a_rebuild_changes_nothing_but_its_changelog(self):
        self.rebuild("caramos-desktop", {})
        self.assert_good()
        self.setUp()
        self.rebuild("caramos-desktop", {"packages/caramos-desktop/payload/file": "another\n",
                                         "packages/caramos-desktop/README.md": "words\n"})
        self.assert_one(12, "payload/file", "README.md", "v1.7.0", "1.7.0.1")
        # caramos-ota's number is in constants.py too, and nothing else of that file may change.
        self.setUp()
        change(self.repo, {OTA_LIB + "constants.py": 'TOOL_VERSION = "1.7.0-0caramos1"\nTIMEOUT = 1\n'})
        self.set_up_world()
        self.rebuild("caramos-ota", {OTA_LIB + "constants.py": 'TOOL_VERSION = "1.7.0-0caramos2"\nTIMEOUT = 1\n'})
        self.assert_good()
        self.setUp()
        change(self.repo, {OTA_LIB + "constants.py": 'TOOL_VERSION = "1.7.0-0caramos1"\nTIMEOUT = 1\n'})
        self.set_up_world()
        self.rebuild("caramos-ota", {OTA_LIB + "constants.py": 'TOOL_VERSION = "1.7.0-0caramos2"\nTIMEOUT = 9\n'})
        self.assert_one(12, "constants.py")

    def test_a_rebuild_after_the_tables_of_its_release(self):
        """The adoption tables of a release come into main right after its tag, and without them `tools/qa tests` is red
        on every later commit, a rebuild's too (check 4). They are the one difference that a rebuild may have."""

        data = "packages/caramos-desktop/data/"
        tables = {data + name: "x\n" for name in ("adoption-inputs.json", "known-checksums.tsv", "old-defaults.json")}
        self.rebuild("caramos-desktop", tables)
        self.assert_good()
        for name in ("own-files.tsv", "leftovers/20-boot.txt", "leftovers/old-defaults.json"):
            with self.subTest(name):
                self.setUp()
                self.rebuild("caramos-desktop", {**tables, data + name: "x\n"})
                self.assertNotIn("known-checksums.tsv", self.assert_one(12, data + name, "v1.7.0", "1.7.0.1").text)
        self.setUp()
        self.rebuild("caramos-ota", {"packages/caramos-ota/data/old-defaults.json": "x\n"})
        self.assert_one(12, "packages/caramos-ota/data/old-defaults.json")

    def test_a_rebuild_whose_release_is_not_known(self):
        self.rebuild("caramos-desktop", {})
        self.github.answers["git/ref/tags/v1.7.0"] = None
        self.assert_one(12, "v1.7.0", "no tag")
        self.github.answers["git/ref/tags/v1.7.0"] = {"object": {"type": "commit", "sha": "a" * 40}}
        self.assert_one(12, "git fetch origin")
        self.github.answers["git/ref/tags/ota-1.7.0"] = {"object": {"type": "commit", "sha": "b" * 40}}
        self.assert_one(12, "two tags")

    def test_red_run_two_commits_ago(self):
        before = self.head
        runs_before = [check_run(name, number=index + 1) for index, name in enumerate(self.required())]
        runs_before[-1] = check_run(upload.PATH_FILTERED["apt-repair.yml"], "failure", 77)
        change(self.repo, {"docs/notes.md": "x\n"})
        change(self.repo, {"packages/caramos-ota/payload/other.sh": "x\n"})
        self.set_up_world()
        self.set_check_runs(runs_before, before)
        runs = [check_run(name, number=index + 1) for index, name in enumerate(self.required())
                if name != upload.PATH_FILTERED["apt-repair.yml"]]
        self.set_check_runs(runs)
        refusal = self.assert_one(4, "real apt after a power cut", "gh workflow run apt-repair.yml")
        self.assertIn("--ref main", refusal.text)

    def test_a_path_filtered_workflow_that_cannot_be_started_by_hand(self):
        runs = [check_run(name, number=index + 1) for index, name in enumerate(self.required())
                if name != upload.PATH_FILTERED["artwork.yml"]]
        self.set_check_runs(runs)
        self.assert_one(4, "gh workflow run artwork.yml")
        with mock.patch.object(upload, "BY_HAND", frozenset()):
            refusal = self.assert_one(4, "artwork.yml cannot be started by hand")
        self.assertNotIn("gh workflow run artwork.yml", refusal.text)

    def test_the_iso_builds(self):
        runs = [check_run(name, number=index + 1) for index, name in enumerate(self.required())
                if name != "Build ISO xfce (dev)"]
        self.set_check_runs(runs + [check_run("Build ISO xfce (release)", "success", 900)])
        self.assert_one(4, "Build ISO xfce (dev)", "gh workflow run build.yml")

    def test_unconfirmed_picture(self):
        self.exits["unconfirmed_copyright.py"] = 1
        self.assert_one(5, "unconfirmed_copyright.py")
        cwd = next(cwd for command, cwd in self.ran if "unconfirmed" in " ".join(command))
        self.assertNotEqual(cwd, self.repo)

    def test_the_copyright_tool_runs_in_the_exported_tree(self):
        # With its list of accepted pictures, both as they are committed.
        (self.repo / "tools/unconfirmed_copyright.py").write_text("raise SystemExit(1)\n")  # not committed
        (self.repo / "tools/unconfirmed_accepted.tsv").write_text("a\tb\n")  # nor this
        seen: list[str] = []

        def run(command, cwd):
            if "unconfirmed" in " ".join(command):
                seen.extend((Path(cwd) / "tools" / name).read_text()
                            for name in ("unconfirmed_copyright.py", "unconfirmed_accepted.tsv"))
            return 0, ""
        self.world = upload.World(launchpad=self.launchpad, github=self.github, git=self._git, run=run,
                                  now=lambda: NOW, ask=self._ask)
        self.assert_good()
        self.assertEqual(seen, ["raise SystemExit(0)\n", "# who decided\n"])

    def test_ota_needs_the_desktop_of_its_release(self):
        self.launchpad.entries[(ppa.MAIN, "caramos-desktop")] = []
        self.launchpad.put(ppa.MAIN, "caramos-desktop", "1.6.9-0caramos1")
        self.assert_one(7, "caramos-desktop 1.7.0-0caramos1")

    def test_a_listed_package_is_not_there(self):
        self.launchpad.entries[(ppa.MAIN, "caramos-ky-so")] = []
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.1")
        self.assert_one(8, "caramos-ky-so")
        # A higher version on the main PPA is not the listed one either.
        self.launchpad.put(ppa.MAIN, "caramos-ky-so", "0.1.3")
        self.assert_one(8, "caramos-ky-so", "0.1.3")

    def test_the_list_is_that_of_this_release(self):
        self.break_the_list({"release": "1.6.0"}, {"release": "1.7.0.1"}, {"release": None}, {"packages": {}},
                            {"packages": None})

    def test_a_folder_whose_binaries_nobody_names(self):
        """A source that the main PPA never had, in a folder without debian/: with no names, one binary of several
        would be enough for "published"."""

        self.folder = "newcomer"
        self.launchpad.binaries["newcomer"] = ("newcomer", "newcomer-data")
        change(self.repo, {"packages/newcomer/Makefile": VEYON_MAKEFILE.replace("PACKAGE := veyon",
                                                                                "PACKAGE := newcomer")})
        self.set_up_world()
        self.launchpad.put(ppa.TEST, "newcomer", "4.7.5+repack1-1ubuntu5+caramos1", commit=self.head)
        self.assertEqual(self.job().binaries, frozenset())
        self.assert_one(9, "newcomer", "names no binary")

    def test_not_through_the_test_ppa(self):
        self.launchpad.entries[(ppa.TEST, "caramos-ota")] = []
        self.assert_one(9, "caramos-ota")
        # Only a lower test number than the highest one is published: the highest counts.
        self.launchpad.put(ppa.TEST, "caramos-ota", "1.7.0~test2-0caramos1", commit=self.head)
        self.launchpad.put(ppa.TEST, "caramos-ota", "1.7.0~test3-0caramos1", commit=self.head, build="Building")
        self.assert_one(9, "1.7.0~test3-0caramos1")

    def test_source_differs_from_the_tested_one(self):
        tested = self.head
        for name in ("packages/caramos-ota/payload/step.sh", OTA_LIB + "constants.py",
                     OTA_LIB + "release_metadata.py", OTA_LIB + "release_history.py", LIST,
                     "packages/caramos-ota/debian/changelog", "packages/caramos-ota/README.md"):
            with self.subTest(name=name):
                self.setUp()
                tested = self.head
                text = (self.repo / name).read_text() + "\n"
                change(self.repo, {name: text})
                self.set_up_world()
                for entry in self.launchpad.entries[(ppa.TEST, "caramos-ota")]:
                    entry["commit"] = tested
                self.assert_one(9, name.removeprefix("packages/caramos-ota/"))
        # The desktop's own changelog for caramos-desktop.
        self.setUp()
        self.use_desktop()
        tested = self.head
        change(self.repo, {"packages/caramos-desktop/debian/changelog":
                           changelog("caramos-desktop", "1.7.0-0caramos1") + "\n"})
        self.set_up_world()
        for entry in self.launchpad.entries[(ppa.TEST, "caramos-desktop")]:
            entry["commit"] = tested
        self.assert_one(9, "debian/changelog")
        # Another commit with the same content (after the merge into main) is fine.
        self.setUp()
        tested = self.head
        change(self.repo, {"docs/notes.md": "x\n"})
        self.set_up_world()
        for entry in self.launchpad.entries[(ppa.TEST, "caramos-ota")]:
            entry["commit"] = tested
        self.assert_good()

    def test_no_commit_line_is_not_tested(self):
        for entry in self.launchpad.entries[(ppa.TEST, "caramos-ota")]:
            entry["commit"] = None
        self.assert_one(9, "Commit:")

    def test_a_single_package_whose_readme_changed(self):
        self.folder = "caramos-ky-so"
        tested = change(self.repo, {"packages/caramos-ky-so/debian/changelog": changelog("caramos-ky-so", "0.1.2")})
        change(self.repo, {"packages/caramos-ky-so/README.md": "new words\n",
                           "packages/caramos-ky-so/tests/test_ky.py": "pass  # more\n"})
        self.set_up_world()
        self.launchpad.entries[(ppa.TEST, "caramos-ky-so")] = []
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2", commit=tested)
        self.assert_good()
        change(self.repo, {"packages/caramos-ky-so/payload/ky.py": "print('other')\n"})
        self.set_up_world()
        self.launchpad.entries[(ppa.TEST, "caramos-ky-so")] = []
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2", commit=tested)
        self.assert_one(9, "payload/ky.py")

    def use_desktop(self) -> None:
        self.folder = "caramos-desktop"
        self.launchpad.entries[(ppa.MAIN, "caramos-desktop")] = []

    def test_main_patch_check_for_desktop(self):
        self.use_desktop()
        runs = "actions/workflows/cinnamon-patches.yml/runs?status=completed&per_page=100&page=1"
        self.github.answers[runs]["workflow_runs"][0]["conclusion"] = "failure"
        self.assert_one(11)


# ---- building, signing, sending --------------------------------------------------------------------------------

KEY = "someone@example.invalid"
BULLETS = """\
caramos-ky-so (0.1.2) noble; urgency=medium

  * The first change.
  * The second one, whose text goes on
    in a second line:
    - and has a point of its own.

 -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  Wed, 23 Dec 2026 08:00:00 +0000

"""


STAMP_FILES = ("tools/build/stamp_test_build.py", "packages/caramos-ota/tools/ppa-packages.py",
               OTA_LIB + "release_packages.py", OTA_LIB + "series.py")


def with_the_stamp(repo: Path) -> dict[str, str]:
    """What a stamped build needs in the repository: the real stamp, and a list that the engine's own rules accept."""

    files = {name: (TOP / name).read_text(encoding="utf-8") for name in STAMP_FILES}
    packages = json.loads((repo / LIST).read_text(encoding="utf-8"))["packages"]
    files[LIST] = json.dumps({"schema": 1, "release": "1.7.0", "with_this_release": sorted(DESKTOP_BINARIES),
                              "may_remove": {}, "packages": packages})
    return files


class Sending:
    """build and send with stand-ins: `make source` writes the .changes that dpkg-buildpackage would write from the
    changelog of the exported copy, the stamp of the copy is the real program, debsign and dput only take notes."""

    def setUp(self) -> None:
        super().setUp()
        self.codes: dict[str, int] = {}          # the exit code of make, debsign or dput
        self.fields: dict[str, str] = {}         # another Source or Version in the .changes
        self.how_many = 1                        # .changes files
        self.sent: list[str] = []                # the text of each .changes that dput was given
        self.copy: dict[str, str] = {}           # files of the copy when `make source` ran

    def _do(self, command: list[str], cwd: Path, environment: dict[str, str]) -> int:
        super()._do(command, cwd, environment)
        program = command[0]
        if program == "python3":
            return subprocess.run(command, cwd=cwd, env=environment, capture_output=True, check=False).returncode
        if program == "make":
            folder = Path(command[command.index("-C") + 1])
            path = folder / "debian/changelog"
            if path.exists():
                text, out = path.read_text(), folder.parent
            else:
                words = subprocess.run(["make", "-s", "--no-print-directory", "-C", str(folder), "print-version"],
                                       capture_output=True, text=True, check=True).stdout.split()
                text = (f"{words[0]} ({words[1]}) noble; urgency=medium\n\n"
                        f"{(folder / 'changelog-entry.txt').read_text()}\n -- A <a@example.invalid>  now\n")
                out = folder / "build"
                out.mkdir()
            tree = folder.parents[len(Path(self.folder).parts)]
            self.copy = {"changelog": text, "list": (tree / LIST).read_text(),
                         "bytecode": " ".join(str(path) for path in tree.rglob("__pycache__"))}
            if self.codes.get("make"):
                return self.codes["make"]
            entry = text.split("\n -- ")[0]
            source, version, series = re.match(r"(\S+) \((\S+)\) (\S+);", entry).groups()
            urgency = self.fields.get("Urgency", "Urgency: medium\n")
            for number in range(self.how_many):
                changes = out / f"{source}_{version}{'.' * number}_source.changes"
                changes.write_text(f"Format: 1.8\nSource: {self.fields.get('Source', source)}\n"
                                   f"Version: {self.fields.get('Version', version)}\n"
                                   f"Distribution: {self.fields.get('Distribution', series)}\n{urgency}Changes:\n"
                                   + "".join(f" {line or '.'}\n" for line in entry.splitlines()))
            return 0
        if program == "dput":
            self.sent.append(Path(command[-1]).read_text())
        return self.codes.get(program, 0)

    def programs(self) -> list[str]:
        return [command[0] for command, _, _ in self.did]

    def send_it(self, *args: str) -> str:
        code, out = self.main("--key", KEY, *args)
        self.assertEqual(code, 0, out)
        self.assert_nothing_left()
        return out

    def assert_stopped(self, programs: list[str], *words: str) -> str:
        code, out = self.main("--key", KEY)
        self.assertEqual(code, 1, out)
        self.assertEqual(self.programs(), programs, out)
        for word in words:
            self.assertIn(word, out)
        self.assert_nothing_left()
        self.assertEqual(self.sent_lines(), [])
        return out

    def sent_lines(self) -> list[str]:
        file = self.cache / "sent"
        return file.read_text().splitlines() if file.exists() else []

    def assert_nothing_left(self) -> None:
        left = [path.name for path in self.cache.iterdir() if path.is_dir()] if self.cache.exists() else []
        self.assertEqual(left, [])
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")


class SendStamped(Sending, Case):
    """caramos-desktop to the test PPA."""

    def setUp(self) -> None:
        super().setUp()
        change(self.repo, with_the_stamp(self.repo))
        self.set_up_world()

    def test_all_good_is_sent(self):
        before = (self.repo / "packages/caramos-desktop/debian/changelog").read_bytes()
        out = self.send_it()
        self.assertEqual(self.programs(), ["python3", "make", "debsign", "dput"])
        stamp, make, debsign, dput = [command for command, _, _ in self.did]
        tree = Path(make[make.index("-C") + 1]).parents[1]
        self.assertTrue(tree.is_relative_to(self.cache), tree)
        self.assertEqual(stamp, ["python3", "-I", "-B", str(tree / "tools/build/stamp_test_build.py"), "--tree",
                                 str(tree), "--n", "3"])
        self.assertEqual(make, ["make", "--no-print-directory", "-C", str(tree / "packages/caramos-desktop"), "source"])
        changes = str(tree / "packages/caramos-desktop_1.7.0~test3-0caramos1_source.changes")
        self.assertEqual(debsign, ["debsign", f"-k{KEY}", changes])
        self.assertEqual(dput, ["dput", "-c", "/etc/dput.cf", "ppa:vietnamlinuxfamily/caram-os-test", changes])
        self.assertEqual(self.questions, [])
        self.assertIn("caramos-desktop 1.7.0~test3-0caramos1", out)
        self.assertEqual((self.repo / "packages/caramos-desktop/debian/changelog").read_bytes(), before)
        # What ppa.tested_commit reads back from Launchpad, once.
        self.assertEqual(ppa.COMMIT_LINE.findall(self.sent[0]), [self.head])
        # Launchpad starts an urgent build at once and lets the others wait for hours; the changelog says what it said.
        self.assertEqual(re.findall(r"^Urgency:.*$", self.sent[0], re.MULTILINE), ["Urgency: high"])
        self.assertIn("urgency=medium", self.copy["changelog"].splitlines()[0])
        # release.py reads this line: it does not send again what Launchpad does not show yet.
        self.assertEqual((self.cache / "sent").read_text(), "ppa:vietnamlinuxfamily/caram-os-test caramos-desktop "
                         "1.7.0~test3-0caramos1 2026-12-23T12:00:00+00:00\n")

    def test_the_list_of_the_copy_is_the_one_that_was_checked(self):
        # The stamp raises the list to what the commit's own packages say, in the copy only.
        change(self.repo, {"packages/caramos-ky-so/debian/changelog": changelog("caramos-ky-so", "0.1.2")})
        self.set_up_world()
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2")
        self.send_it()
        self.assertEqual(json.loads(self.copy["list"])["packages"]["caramos-ky-so"], "0.1.2")
        self.assertEqual(self.copy["bytecode"], "")
        self.assertEqual(json.loads((self.repo / LIST).read_text())["packages"]["caramos-ky-so"], "0.1.1")

    def test_a_refusal_builds_nothing(self):
        self.launchpad.put(ppa.TEST, "caramos-desktop", "1.7.0~test3-0caramos1")
        self.assert_stopped([], "check 2")
        self.assertFalse(self.cache.exists())

    def test_check_only_builds_nothing(self):
        code, out = self.main("--check-only")
        self.assertEqual((code, self.did), (0, []), out)
        self.assertFalse(self.cache.exists())

    def test_without_a_key_nothing_is_built(self):
        for args in ((), ("--key", "")):
            code, out = self.main(*args)
            self.assertEqual((code, self.did), (1, []), out)
            self.assertIn("--key", out)

    def test_a_stamp_that_fails(self):
        change(self.repo, {"tools/build/stamp_test_build.py": "raise SystemExit(2)\n"})
        self.set_up_world()
        self.assert_stopped(["python3"], "stamp")

    def test_what_is_not_committed(self):
        path = self.repo / "packages/caramos-desktop/debian/changelog"
        before = path.read_text()
        path.write_text(before.replace("A change.", "Not committed."))
        code, out = self.main("--key", KEY)
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"left out.*packages/caramos-desktop/debian/changelog")
        self.assertNotIn("Not committed.", self.copy["changelog"])

    def test_the_commit_of_the_job_not_of_the_moment(self):
        # release.py builds minutes after it read the job, sends hours later, and removes the folder itself.
        job, head = self.job(), self.head
        newer = changelog("caramos-desktop", "1.7.1-0caramos1")
        change(self.repo, {"packages/caramos-desktop/debian/changelog": newer})
        work = self.tmp / "work"
        work.mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            changes = upload.build(job, self.world, work, key=KEY)
        self.assertTrue(changes.is_relative_to(work))
        self.assertEqual(changes.name, "caramos-desktop_1.7.0~test3-0caramos1_source.changes")
        self.assertEqual(ppa.COMMIT_LINE.findall(changes.read_text()), [head])
        self.assertEqual(self.programs(), ["python3", "make", "debsign"])
        self.assertEqual(self.questions, [])
        self.codes["dput"] = 1
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(upload.Refused, "dput"):
            upload.send(job, changes, self.world)
        self.assertTrue(changes.exists())

    def test_the_environment_of_the_build(self):
        """What `make upload-test N=3 VERSION=9 PPA=x` hands on would win over the variables of a package's Makefile."""
        given = {"MAKEFLAGS": " -- N=3 VERSION=9", "MAKELEVEL": "1", "VERSION": "9", "PPA": "ppa:example/other",
                 "DEB_BUILD_OPTIONS": "nocheck", "DOCKER_HOST": "unix:///run/docker.sock", "GPG_TTY": "not a tty"}
        with mock.patch.dict(os.environ, given):
            self.send_it()
            for _, _, environment in self.did:
                self.assertEqual(set(environment) & set(given), {"DOCKER_HOST"})
                self.assertEqual(environment["PATH"], os.environ["PATH"])
        with mock.patch.dict(os.environ, GPG_TTY="/dev/pts/999"):
            self.assertEqual(upload.command_environment()["GPG_TTY"], "/dev/pts/999")


class SendSingle(Sending, TestPpaSingle):
    """caramos-ky-so to the test PPA."""

    def test_all_good_is_sent(self):
        self.send_it()
        self.assertEqual(self.programs(), ["make", "debsign", "dput"])
        self.assertEqual(ppa.COMMIT_LINE.findall(self.sent[0]), [self.head])

    def test_an_empty_n_is_none(self):
        # `make upload-test` without N hands on --n ''.
        self.n = ""
        self.send_it()
        self.n = "3"
        self.assertIn("--n 3", self.main("--key", KEY)[1])

    def test_already_there_is_not_sent_again(self):
        self.launchpad.put(ppa.TEST, "caramos-ky-so", "0.1.2", commit=self.head)
        code, out = self.main("--key", KEY)
        self.assertEqual((code, self.did), (0, []), out)

    def test_another_changes_file_is_not_signed(self):
        for name, fields, how_many, word in (
                ("version", {"Version": "0.1.3"}, 1, "0.1.3"), ("source", {"Source": "caramos-ota"}, 1, "caramos-ota"),
                ("series", {"Distribution": "resolute"}, 1, "0.1.2 resolute, not caramos-ky-so 0.1.2 noble"),
                ("none", {}, 0, "no *_source.changes"), ("two", {}, 2, "2 *_source.changes")):
            with self.subTest(name):
                self.did.clear()
                self.fields, self.how_many = fields, how_many
                self.assert_stopped(["make"], word)

    def test_the_urgency_that_launchpad_reads(self):
        for given in ("Urgency: low\n", "Urgency: high\n", "urgency: medium\n"):
            with self.subTest(given):
                self.sent.clear()
                shutil.rmtree(self.cache, ignore_errors=True)  # else: this number was sent a moment ago
                self.fields = {"Urgency": given}
                self.send_it()
                self.assertEqual(re.findall(r"^urgency:.*$", self.sent[0], re.MULTILINE | re.IGNORECASE), ["Urgency: high"])
        for given in ("", "Urgency: low\nUrgency: high\n"):
            with self.subTest(given):
                self.did.clear()
                shutil.rmtree(self.cache, ignore_errors=True)
                self.fields = {"Urgency": given}
                self.assert_stopped(["make"], "Urgency")

    def test_a_build_that_loses_the_mark_is_not_signed(self):
        with mock.patch.object(upload, "mark"):
            self.assert_stopped(["make"], "Commit:")

    def test_a_step_that_fails(self):
        for program, programs in (("make", ["make"]), ("debsign", ["make", "debsign"]),
                                  ("dput", ["make", "debsign", "dput"])):
            with self.subTest(program):
                self.did.clear()
                self.codes = {program: 1}
                self.assert_stopped(programs, program)

    def test_a_broken_program_leaves_nothing(self):
        for error, code in ((RuntimeError("broken"), 2), (KeyboardInterrupt(), 130)):
            with self.subTest(code=code), mock.patch.object(upload, "mark", side_effect=error):
                self.assertEqual(self.main("--key", KEY)[0], code)
                self.assertEqual(self.did, [])
                self.assert_nothing_left()


class SendOnce(Sending, TestPpaSingle):
    """The same number is not sent twice, by whichever of the two programs, and nothing signed stays behind."""

    LINE = "ppa:vietnamlinuxfamily/caram-os-test caramos-ky-so 0.1.2 2026-12-23T12:00:00+00:00"

    def setUp(self) -> None:
        super().setUp()
        self.clock = NOW
        self.world.now = lambda: self.clock
        self.at: dict[str, object] = {}  # program -> what happens when it has run
        self.lines_at_dput: list[str] = []

    def _do(self, command: list[str], cwd: Path, environment: dict[str, str]) -> int:
        code = super()._do(command, cwd, environment)
        if command[0] == "dput":
            self.lines_at_dput = self.sent_lines()
        if happens := self.at.get(command[0]):
            happens()
        return code

    def refused(self, *words: str) -> str:
        self.did.clear()
        self.world.answers.clear()
        code, out = self.main("--key", KEY)
        self.assertEqual((code, self.did), (1, []), out)
        for word in words:
            self.assertIn(word, out)
        self.assert_nothing_left()
        return out

    def test_twice_before_launchpad_shows_it(self):
        self.send_it()
        self.assertEqual(self.lines_at_dput, [self.LINE])
        self.clock += timedelta(minutes=14, seconds=59)
        self.refused("caramos-ky-so 0.1.2", "15 minutes")
        self.clock += timedelta(seconds=1)  # Launchpad never took it: the same number may go again
        self.world.answers.clear()
        self.send_it()
        self.assertEqual(len(self.sent), 2)

    def test_other_content_under_the_same_number(self):
        self.send_it()
        change(self.repo, {"packages/caramos-ky-so/payload/ky.py": "print('changed')\n"})
        self.set_up_world()
        self.refused("caramos-ky-so 0.1.2", "15 minutes")

    def test_another_number_is_not_held_up(self):
        self.send_it()
        change(self.repo, {"packages/caramos-ky-so/debian/changelog": changelog("caramos-ky-so", "0.1.3")})
        self.set_up_world()
        self.send_it()
        self.assertEqual([line.split()[2] for line in self.sent_lines()], ["0.1.2", "0.1.3"])

    def test_one_program_at_a_time(self):
        with upload.only_one_run(self.cache):  # as release.py holds it
            self.refused("another upload", str(self.cache / "lock"))
        self.at["make"] = lambda: self.assertRaises(upload.Refused, upload.only_one_run(self.cache).__enter__)
        self.send_it()
        with upload.only_one_run(self.cache):  # free again
            pass

    def test_ctrl_c_in_dput(self):
        """Nobody knows whether it arrived: the line stays, and the next run does not send."""

        def cut() -> None:
            raise KeyboardInterrupt
        self.at["dput"] = cut
        self.assertEqual(self.main("--key", KEY)[0], 130)
        self.assert_nothing_left()
        self.assertEqual(self.sent_lines(), [self.LINE])
        self.at.clear()
        self.refused("15 minutes")

    def test_a_file_that_cannot_be_written(self):
        (self.cache / "sent.new").mkdir(parents=True)
        code, out = self.main("--key", KEY)
        self.assertEqual((code, self.programs()), (2, ["make", "debsign"]), out)
        self.assertNotIn("sent caramos-ky-so", out)

    def test_a_closed_terminal_leaves_nothing_signed(self):
        for number in (signal.SIGHUP, signal.SIGTERM):
            with self.subTest(number.name):
                before = signal.getsignal(number)
                reached = []

                def end(number=number, reached=reached) -> None:
                    # Without the handler of upload.py the signal would end this test run.
                    if signal.getsignal(number) is not signal.SIG_DFL:
                        os.kill(os.getpid(), number)
                    reached.append(number)

                def remove(*args, remove=shutil.rmtree, end=end, **options) -> None:
                    end(reached=[])  # the shell and make send it once more, while the folder is removed
                    remove(*args, **options)
                self.did.clear()
                self.at["debsign"] = end
                with mock.patch.object(shutil, "rmtree", remove):
                    code, out = self.main("--key", KEY)
                self.assertEqual((code, reached, self.programs()), (130, [], ["make", "debsign"]), out)
                self.assert_nothing_left()
                self.assertEqual(self.sent_lines(), [])
                self.assertEqual(signal.getsignal(number), before)

    def test_an_ignored_signal_stays_ignored(self):  # nohup
        before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
        self.addCleanup(signal.signal, signal.SIGHUP, before)
        self.at["debsign"] = lambda: os.kill(os.getpid(), signal.SIGHUP)
        self.send_it()

    def test_launchpad_is_asked_again_before_dput(self):
        """The question, a Docker build and gpg's question can take hours."""

        def put(commit: str | None, version: str = "0.1.2") -> None:
            self.launchpad.put(ppa.TEST, "caramos-ky-so", version, commit=commit)
        for name, happens, code, word in (
                ("the same", lambda: put(self.head), 1, "already there"),
                ("other content", lambda: put("1" * 40), 1, "needs a new number"),
                ("a higher one", lambda: put(self.head, "0.1.3"), 1, "not higher"),
                ("no answer", lambda: setattr(self.launchpad, "dead", True), 2, "no answer")):
            with self.subTest(name):
                self.launchpad.entries[(ppa.TEST, "caramos-ky-so")] = []
                self.world.answers.clear()
                self.did.clear()
                self.at["debsign"] = happens
                got, out = self.main("--key", KEY)
                self.assertEqual((got, self.programs()), (code, ["make", "debsign"]), out)
                self.assertIn(word, out)
                self.assert_nothing_left()
                self.assertEqual(self.sent_lines(), [])


class SendWithoutDebian(Sending, Case):
    """fcitx5: Ubuntu's source and patches, no debian/ in the folder."""

    folder = "fcitx5"
    n = None

    def test_all_good_is_sent(self):
        self.send_it()
        changes = self.did[-1][0][-1]
        self.assertIn("/packages/fcitx5/build/fcitx5_5.1.7-1build3+caramos2_source.changes", changes)
        self.assertEqual(ppa.COMMIT_LINE.findall(self.sent[0]), [self.head])


class SendToMain(Sending, Case):
    archive = ppa.MAIN
    folder = "caramos-ky-so"
    n = None
    ota = "1.7.0-0caramos1"

    def setUp(self) -> None:
        super().setUp()
        change(self.repo, {"packages/caramos-ky-so/debian/changelog": changelog("caramos-ky-so", "0.1.2")})
        self.launchpad.entries[(ppa.TEST, "caramos-ky-so")] = []
        self.set_up_world()

    def test_all_good_is_sent(self):
        self.answer = "0.1.2"
        self.send_it()
        self.assertEqual(self.programs(), ["make", "debsign", "dput"])
        self.assertEqual(self.did[-1][0][:4], ["dput", "-c", "/etc/dput.cf", "ppa:vietnamlinuxfamily/caram-os"])
        self.assertEqual(len(self.questions), 1)
        self.assertIn("0.1.2", self.questions[0])
        self.assertNotIn("Commit:", self.sent[0])
        self.assertEqual(re.findall(r"^Urgency:.*$", self.sent[0], re.MULTILINE), ["Urgency: high"])

    def test_a_commit_line_never_goes_there(self):
        self.answer = "0.1.2"
        path = "packages/caramos-ky-so/debian/changelog"
        text = changelog("caramos-ky-so", "0.1.2").replace("A change.", f"A change.\n  * Commit: {self.head}")
        change(self.repo, {path: text})
        self.launchpad.entries[(ppa.TEST, "caramos-ky-so")] = []
        self.set_up_world()
        self.assertIn("* Commit: ", (self.repo / path).read_text())
        self.assert_stopped(["make"], "'* Commit:'", "main PPA none", "not signed")

    def test_the_question_holds_the_lock(self):
        def ask(question: str) -> str:
            self.assertRaises(upload.Refused, upload.only_one_run(self.cache).__enter__)
            return "0.1.2"
        self.world.ask = ask
        self.send_it()

    def test_twice_asks_nothing(self):
        self.answer = "0.1.2"
        self.send_it()
        self.questions.clear()
        code, out = self.main("--key", KEY)
        self.assertEqual((code, self.questions, len(self.sent)), (1, [], 1), out)

    def test_main_needs_the_number_typed(self):
        for answer in (None, "", "y", "0.1.1", "0.1.2 now"):
            with self.subTest(answer=answer):
                self.answer = answer
                self.assert_stopped([], "0.1.2")

    def test_a_changed_program_sends_nothing(self):
        """The checks run from the working tree: a forgotten change in them would go unnoticed (review of Task 4)."""

        self.answer = "0.1.2"
        committed = ("tools/release/upload.py", "packages/caramos-ota/tools/ppa-packages.py",
                     OTA_LIB + "release_packages.py", OTA_LIB + "series.py")  # what ppa-packages.py loads
        change(self.repo, {name: "# a check\n" for name in (*committed, "tools/release/README.md")})
        self.set_up_world()
        for name in (*committed, "tools/release/new.py"):
            with self.subTest(name=name):
                path = self.repo / name
                before = path.read_text() if path.exists() else None
                path.write_text("# another check\n")
                code, out = self.main("--key", KEY)
                self.assertEqual((code, self.questions, self.did), (1, [], []), out)
                self.assertIn(name, out)
                code, out = self.main("--check-only")
                self.assertEqual(code, 0, out)
                self.assertIn("warning: ", out)
                self.assertIn(name, out)
                path.unlink() if before is None else path.write_text(before)
        self.send_it()

    def test_without_a_key_it_asks_nothing(self):
        self.answer = "0.1.2"
        for args in ((), ("--key", "")):
            with self.subTest(args=args):
                code, out = self.main(*args)
                self.assertEqual((code, self.questions, self.did), (1, [], []), out)
                self.assertIn("no key to sign with", out)

    def test_a_refusal_asks_nothing(self):
        self.answer = "0.1.2"
        self.github.answers["git/ref/tags/v1.7.0"] = None
        self.assert_stopped([], "check 3")
        self.assertEqual(self.questions, [])
        code, out = self.main("--check-only")
        self.assertEqual((code, self.questions), (1, []), out)


class Mark(unittest.TestCase):
    SHA = "0123456789abcdef0123456789abcdef01234567"

    def marked(self, name: str, text: str) -> str:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "packages/x" / name
            path.parent.mkdir(parents=True)
            path.write_text(text, encoding="utf-8")
            upload.mark(Path(folder), "x", self.SHA)
            return path.read_text(encoding="utf-8")

    def test_the_mark(self):
        line = f"  * Commit: {self.SHA}\n"
        older = changelog("caramos-ky-so", "0.1.1")
        point = "    - and has a point of its own.\n"
        self.assertEqual(self.marked("debian/changelog", BULLETS + older),
                         (BULLETS + older).replace(point, point + line))
        stamped = changelog("caramos-ota", "1.7.0~test3-0caramos1") + "\n"
        self.assertEqual(self.marked("debian/changelog", stamped + BULLETS),
                         stamped.replace("  * A change.\n", "  * A change.\n" + line) + BULLETS)
        for text in ("  * The tray.\n    - more\n", "  * The tray.\n    - more", "  * The tray.\n    - more\n\n"):
            self.assertEqual(self.marked("changelog-entry.txt", text), "  * The tray.\n    - more\n" + line)

    def test_a_source_of_its_own_for_another_series(self):
        for noble in ("debian/changelog", "changelog-entry.txt"):
            with self.subTest(noble), tempfile.TemporaryDirectory() as folder:
                there = Path(folder) / "packages/x" / noble
                own = Path(folder) / "packages/x/series/resolute/changelog-entry.txt"
                for path in (there, own):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(BULLETS, encoding="utf-8")
                upload.mark(Path(folder), "x", self.SHA, ppa.BY_UBUNTU["resolute"])
                self.assertEqual((BULLETS, True), (there.read_text(encoding="utf-8"),
                                                   self.SHA in own.read_text(encoding="utf-8")))

    def test_a_second_mark_is_refused(self):
        # ppa.py refuses a .changes with two such lines, so nobody could say what was tested.
        old = f"  * Commit: {'a' * 40}\n"
        for name, text in (("debian/changelog", BULLETS.replace("  * The second", old + "  * The second")),
                           ("changelog-entry.txt", old)):
            with self.subTest(name), self.assertRaisesRegex(upload.Refused, "Commit:"):
                self.marked(name, text)
        # One in an older entry says nothing about this one.
        self.assertIn(self.SHA, self.marked("debian/changelog", BULLETS + BULLETS.replace("  * The first", old)))

    def test_nothing_to_mark(self):
        for name, text in (("Makefile", "x:\n"), ("debian/changelog", "x (1) noble; urgency=medium\n\n  * A.\n")):
            with self.subTest(name), self.assertRaises(upload.Refused):
                self.marked(name, text)

# ---- source_lines and source_changed ---------------------------------------------------------------------------

class SourceLines(unittest.TestCase):
    def test_what_counts(self):
        lines = upload.source_lines(FCITX5_MAKEFILE)
        text = "\n".join(lines)
        self.assertIn("VERSION := 5.1.7-1build3+caramos2", text)
        self.assertIn("UBUNTU_VERSION := 5.1.7-1build3", text)
        self.assertIn("\tcaramos-xsettings-ungrab-at-once.patch", text)
        self.assertIn("source:", text)
        self.assertIn("echo build the source", text)
        self.assertNotIn("dput", text)
        self.assertNotIn("PPA", text)
        self.assertNotIn("print-version", text)

    def test_rules_that_source_needs(self):
        text = ("ORIG := $(BUILD)/x.orig.tar.xz\nDOWNLOAD := up.tar\nTREE := t\nUPSTREAM_SHA256 := abc\n"
                "SHA256_DSC := def\nORIG_VERSION := 1\nOTHER := 2\n"
                "$(DOWNLOAD):\n\tcurl $@\n$(ORIG): $(DOWNLOAD)\n\trepack $<\n"
                "tree: $(ORIG) | fetch\n\tunpack\nfetch:\n\tget\nsource: tree\n\tdpkg-source\n"
                "deb: tree\n\tdpkg-buildpackage\nupload:\n\tdput\n")
        joined = "\n".join(upload.source_lines(text))
        for expected in ("curl", "repack", "unpack", "get", "dpkg-source", "UPSTREAM_SHA256", "SHA256_DSC",
                         "ORIG_VERSION", "ORIG :="):
            self.assertIn(expected, joined)
        for unexpected in ("OTHER", "dpkg-buildpackage", "dput", "TREE", "DOWNLOAD :="):
            self.assertNotIn(unexpected, joined)


class _Repository(unittest.TestCase):
    """A repository of its own for each test, and git in it as upload.World asks."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caramos-upload-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = make_repo(self.tmp, "1.6.0-0caramos1")
        self.before = git(self.repo, "rev-parse", "HEAD")

        def run_git(*args: str) -> str:
            result = subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True)
            if result.returncode:
                raise upload.GitFailed(result.stderr)
            return result.stdout
        self.world = upload.World(launchpad=None, github=None, git=run_git, run=None, now=None, ask=None)


class SourceChanged(_Repository):
    def changed(self, folder: str, files: dict[str, str | None]) -> list[str]:
        after = change(self.repo, files)
        return upload.source_changed(self.world, folder, self.before, after)

    def test_a_changed_recipe_needs_no_number(self):
        upload_line = FCITX5_MAKEFILE.replace("\tdput '$(PPA)'", "\tpython3 -I ../../tools/release/upload.py fcitx5")
        self.assertEqual(self.changed("fcitx5", {"packages/fcitx5/Makefile": upload_line}), [])

    def test_a_changed_patch_list_does(self):
        cases = {
            "PATCHES' second line": FCITX5_MAKEFILE.replace("\tcaramos-xsettings-ungrab-at-once.patch",
                                                            "\tcaramos-xsettings-ungrab-later.patch"),
            "a line inside source": FCITX5_MAKEFILE.replace("echo build the source", "echo make the source"),
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                self.setUp()
                self.assertEqual(self.changed("fcitx5", {"packages/fcitx5/Makefile": text}),
                                 ["packages/fcitx5/Makefile"])
        self.setUp()
        self.assertEqual(self.changed("fcitx5", {"packages/fcitx5/caramos-tray-icon-without-focus.patch": "2\n"}),
                         ["packages/fcitx5/caramos-tray-icon-without-focus.patch"])

    def test_veyon_does_not_count_4_11(self):
        self.assertEqual(self.changed("veyon", {"packages/veyon/4.11/debian/changelog":
                                                changelog("veyon", "4.11.8+repack1-0caramos1")}), [])
        self.setUp()
        self.assertEqual(self.changed("veyon/4.11", {"packages/veyon/4.11/debian/changelog":
                                                     changelog("veyon", "4.11.8+repack1-0caramos1")}),
                         ["packages/veyon/4.11/debian/changelog"])
        self.setUp()
        self.assertEqual(self.changed("veyon", {"packages/veyon/patches/one.patch": "other\n"}),
                         ["packages/veyon/patches/one.patch"])

    def test_readme_and_tests_do_not_count(self):
        self.assertEqual(self.changed("caramos-ky-so", {"packages/caramos-ky-so/README.md": "x\n",
                                                        "packages/caramos-ky-so/README.vi.md": "x\n",
                                                        "packages/caramos-ky-so/tests/test_ky.py": "x\n"}), [])

    def test_a_readme_deeper_in_the_package_counts(self):
        """Machines may get it, and a vendored crate builds its README.md into its documentation."""

        name = "packages/caramos-ky-so/usr/share/caramos/README.md"
        self.assertEqual(self.changed("caramos-ky-so", {name: "x\n"}), [name])

    def test_a_makefile_that_comes_or_goes(self):
        self.assertEqual(self.changed("caramos-ky-so", {"packages/caramos-ky-so/Makefile": "source:\n\techo\n"}),
                         ["packages/caramos-ky-so/Makefile"])


SHARED_RECIPE = "# The recipe that more packages share.\nsource:\n\techo the shared recipe of $(VERSION)\n"
SHARED_MAKEFILE = "PACKAGE := {0}\nVERSION := 1-1caramos1\nTOP := $(abspath $(CURDIR)/../..)\n" \
                  "include $(TOP)/packages/series.mk\ninclude $(TOP)/packages/ubuntu-source.mk\n"


class SharedMakefilesAndSeries(_Repository):
    """packages/*.mk count for every package whose Makefile includes them (I-3 of rebuilds-review.md); a file below
    series/<s>/ counts for that series only."""

    def setUp(self) -> None:
        super().setUp()
        self.before = change(self.repo, {
            "packages/series.mk": "SERIES ?= noble\nprint-version:\n\t@printf '%s %s\\n' '$(PACKAGE)' '$(VERSION)'\n",
            "packages/ubuntu-source.mk": SHARED_RECIPE,
            "packages/fcitx5/Makefile": SHARED_MAKEFILE.format("fcitx5"),
            "packages/opensc/Makefile": SHARED_MAKEFILE.format("opensc"),
            "packages/xfdesktop4/Makefile": "PACKAGE := xfdesktop4\ninclude ../series.mk\nsource:\n\techo\n"})

    def test_a_change_of_the_shared_recipe_counts_for_each_that_includes_it(self):
        after = change(self.repo, {"packages/ubuntu-source.mk": SHARED_RECIPE.replace("echo", "echo -n")})
        for folder in ("fcitx5", "opensc"):
            self.assertEqual(upload.source_changed(self.world, folder, self.before, after),
                             ["packages/ubuntu-source.mk"], folder)
        self.assertEqual(upload.source_changed(self.world, "caramos-ky-so", self.before, after), [])

    def test_through_another_shared_file(self):
        after = change(self.repo, {"packages/series.mk": "include $(TOP)/packages/stamp.mk\n",
                                   "packages/stamp.mk": "STAMP := 1\n"})
        self.assertEqual(upload.source_changed(self.world, "fcitx5", self.before, after),
                         ["packages/series.mk", "packages/stamp.mk"])
        later = change(self.repo, {"packages/stamp.mk": "STAMP := 2\n"})
        self.assertEqual(upload.source_changed(self.world, "fcitx5", after, later), ["packages/stamp.mk"])

    def test_a_comment_of_the_shared_file_does_not_count(self):
        after = change(self.repo, {"packages/ubuntu-source.mk": "# Said otherwise.\n\n" + SHARED_RECIPE})
        self.assertEqual(upload.source_changed(self.world, "fcitx5", self.before, after), [])

    def test_a_shared_file_that_a_makefile_begins_to_include(self):
        text = SHARED_MAKEFILE.format("fcitx5") + "include $(TOP)/packages/other.mk\n"
        self.assertEqual(upload.source_changed(self.world, "fcitx5", self.before,
                                               change(self.repo, {"packages/fcitx5/Makefile": text})),
                         ["packages/fcitx5/Makefile"])

    def test_a_file_of_another_series(self):
        after = change(self.repo, {"packages/opensc/series/resolute/patches/one.patch": "x\n",
                                   "packages/opensc/series/resolute/recipe.mk": "VERSION := 2-1caramos1\n"})
        self.assertEqual(upload.source_changed(self.world, "opensc", self.before, after), [])
        self.assertEqual(upload.source_changed(self.world, "opensc", self.before, after, "resolute"),
                         ["packages/opensc/series/resolute/patches/one.patch",
                          "packages/opensc/series/resolute/recipe.mk"])
        noble = change(self.repo, {"packages/opensc/series/noble/recipe.mk": "VERSION := 1-1caramos2\n"})
        self.assertEqual(upload.source_changed(self.world, "opensc", after, noble),
                         ["packages/opensc/series/noble/recipe.mk"])
        self.assertEqual(upload.source_changed(self.world, "opensc", after, noble, "resolute"), [])


class RecordedRefactor(_Repository):
    """upload.REFACTORS: a range proven by content does not count for its folders, until they change again."""

    def setUp(self) -> None:
        super().setUp()
        self.start = change(self.repo, {"packages/fcitx5/caramos-tray-icon-without-focus.patch": "patch 0\n"})
        self.end = change(self.repo, {"packages/fcitx5/Makefile": FCITX5_MAKEFILE + "include x.mk\n",
                                      "packages/caramos-ky-so/payload/ky.py": "print('ky 2')\n"})
        self.refactor = upload.Refactor(start=self.start, end=self.end, series="noble", proven=("fcitx5",),
                                        renumber=(("caramos-ky-so", "0.1.2"),), proof="the same .dsc")
        patcher = mock.patch.object(upload, "REFACTORS", (self.refactor,))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_range_does_not_count(self):
        head = change(self.repo, {"packages/fcitx5/README.md": "x\n"})
        self.assertEqual(upload.source_changed(self.world, "fcitx5", self.start, head), [])
        self.assertEqual(upload.source_changed(self.world, "fcitx5", self.before, head),
                         ["packages/fcitx5/caramos-tray-icon-without-focus.patch"], "what came before the range")
        self.assertEqual(upload.source_changed(self.world, "fcitx5", self.start, head, "resolute"),
                         ["packages/fcitx5/Makefile"], "proven for noble only")
        self.assertEqual(upload.source_changed(self.world, "caramos-ky-so", self.start, head),
                         ["packages/caramos-ky-so/payload/ky.py"], "not proven")

    def test_a_change_after_the_range_counts(self):
        head = change(self.repo, {"packages/fcitx5/caramos-tray-icon-without-focus.patch": "patch 2\n"})
        self.assertEqual(upload.source_changed(self.world, "fcitx5", self.start, head),
                         ["packages/fcitx5/caramos-tray-icon-without-focus.patch"])
        head = change(self.repo, {"packages/fcitx5/Makefile": FCITX5_MAKEFILE + "include x.mk\ninclude y.mk\n"})
        self.assertIn("packages/fcitx5/Makefile", upload.source_changed(self.world, "fcitx5", self.start, head))

    def test_a_release_beside_the_branch(self):
        """1.7.0 and its hotfixes come from another line than the branch of 2.0, which merges them: their tag is no
        ancestor of the range. What they changed is in both and does not count."""

        git(self.repo, "checkout", "-q", "-b", "line-1x", self.start)
        released = change(self.repo, {"packages/fcitx5/caramos-tray-icon-without-focus.patch": "patch 1.x\n"})
        git(self.repo, "checkout", "-q", "-b", "line-2x", self.end)
        git(self.repo, "merge", "-q", "--no-edit", "line-1x")
        head = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(upload.source_changed(self.world, "fcitx5", released, head), [])
        git(self.repo, "checkout", "-q", "line-1x")
        other = change(self.repo, {"packages/fcitx5/Makefile": FCITX5_MAKEFILE + "include z.mk\n"})
        self.assertEqual(upload.source_changed(self.world, "fcitx5", other, head), ["packages/fcitx5/Makefile"],
                         "a release whose recipe is not the one of the range's start")

    def test_a_range_that_is_not_in_the_history(self):
        git(self.repo, "checkout", "-q", "-b", "other", self.start)
        other = change(self.repo, {"packages/fcitx5/Makefile": FCITX5_MAKEFILE + "include y.mk\n"})
        self.assertEqual(upload.source_changed(self.world, "fcitx5", self.start, other), ["packages/fcitx5/Makefile"])
        self.refactor = dataclasses.replace(self.refactor, end="f" * 40)
        with mock.patch.object(upload, "REFACTORS", (self.refactor,)):
            self.assertEqual(upload.source_changed(self.world, "fcitx5", self.start, self.end),
                             ["packages/fcitx5/Makefile"], "an end that is not in this clone: fail closed")

    def test_the_number_it_asks_for(self):
        self.assertEqual(upload.number_needed(self.world, "caramos-ky-so", self.end), ("0.1.2", self.refactor))
        self.assertIsNone(upload.number_needed(self.world, "caramos-ky-so", self.start))
        self.assertIsNone(upload.number_needed(self.world, "fcitx5", self.end))


class LocalGitSettings(unittest.TestCase):
    """The commit's own content is read, whatever git's environment and replacement objects on this computer say."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caramos-upload-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = make_repo(self.tmp, "1.6.0-0caramos1")
        self.head = git(self.repo, "rev-parse", "HEAD")

    def read(self) -> tuple[object, ...]:
        path = "packages/caramos-ky-so/debian/changelog"
        out = self.tmp / "out"
        out.mkdir()
        upload._export(self.repo, "HEAD", [path], out)
        exported = (out / path).read_text()
        shutil.rmtree(out)
        job = upload.read_job(self.repo, "caramos-ky-so", ppa.TEST, None)
        return job.version, job.commit, exported, upload._git_in(self.repo)("show", f"{self.head}:{path}")

    def test_a_replaced_file(self):
        before = self.read()
        path = "packages/caramos-ky-so/debian/changelog"
        other = self.tmp / "other"
        other.write_text(changelog("caramos-ky-so", "9.9.9"))
        git(self.repo, "replace", git(self.repo, "rev-parse", f"HEAD:{path}"),
            git(self.repo, "hash-object", "-w", str(other)))
        self.assertIn("9.9.9", git(self.repo, "show", f"HEAD:{path}"))  # what plain git says now
        self.assertEqual(self.read(), before)

    def test_another_repository_in_the_environment(self):
        before = self.read()
        (self.tmp / "second").mkdir()
        other = make_repo(self.tmp / "second", "1.6.0-0caramos1")
        change(other, {"packages/caramos-ky-so/debian/changelog": changelog("caramos-ky-so", "9.9.9")})
        with mock.patch.dict(os.environ, {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other)}):
            self.assertEqual(self.read(), before)


# ---- this repository --------------------------------------------------------------------------------------------

def jobs_of(path: Path) -> list[str]:
    """The check run names of a workflow's jobs: `name:` or the key, with the values of its matrix and both sides of
    an `a && 'x' || 'y'` expression. A matrix that changed-packages.sh writes is read from it, as on a push."""

    text = path.read_text(encoding="utf-8")
    written = "${{ fromJSON(needs.scripts.outputs.packages) }}"
    if written in text:
        packages = json.loads(subprocess.run([TOP / ".github/scripts/changed-packages.sh"], check=True, text=True,
                                             stdout=subprocess.PIPE, env={"PATH": os.environ["PATH"],
                                                                          "GITHUB_EVENT_NAME": "push"}).stdout)
        text = text.replace(written, f"[{', '.join(packages)}]")
    body = text.split("\njobs:\n", 1)[1]
    names: list[str] = []
    for block in re.split(r"\n(?=  [A-Za-z0-9_-]+:\s*$)", "\n" + body, flags=re.MULTILINE):
        key = re.match(r"\n?  ([A-Za-z0-9_-]+):\s*$", block, re.MULTILINE)
        if not key:
            continue
        name = re.search(r"^    name:\s*(.+?)\s*$", block, re.MULTILINE)
        name = name[1] if name else key[1]
        matrix = dict(re.findall(r"^        ([A-Za-z0-9_-]+):\s*\[(.*?)\]\s*$", block, re.MULTILINE))
        variants = [name]
        for variable, values in matrix.items():
            variants = [variant.replace("${{ matrix.%s }}" % variable, value.strip())
                        for variant in variants for value in values.split(",")]
        expanded = []
        for variant in variants:
            match = re.search(r"\$\{\{[^}]*&& '([^']*)' \|\| '([^']*)' \}\}", variant)
            if match:
                expanded += [variant.replace(match[0], match[1]), variant.replace(match[0], match[2])]
            else:
                expanded.append(variant)
        for variant in expanded:
            if "${{" in variant:
                raise AssertionError(f"{path.name}: cannot read the job name {variant!r}")
        names += expanded
    return names


class ThisRepository(unittest.TestCase):
    def test_required_names_are_in_the_workflows(self):
        workflows = TOP / ".github/workflows"
        self.assertEqual(sorted(upload.PR_CHECKS), sorted(jobs_of(workflows / "pr-checks.yml")))
        iso = jobs_of(workflows / "build.yml")
        for name in upload.ISO_BUILDS:
            self.assertIn(name, iso)
        self.assertIn("Build ISO xfce (release)", iso)
        for file, name in upload.PATH_FILTERED.items():
            if (workflows / file).exists():
                self.assertEqual(jobs_of(workflows / file), [name], file)
        self.assertEqual(set(upload.PATH_FILTERED), {"desktop-piuparts.yml", "apt-repair.yml", "artwork.yml",
                                                     "adoption-tables.yml", "diversion-sweeps.yml", "handover.yml"})
        for file in set(upload.PATH_FILTERED) | {"pr-checks.yml", "build.yml"}:
            path = workflows / file
            if path.exists():
                by_hand = re.search(r"^  workflow_dispatch:", path.read_text(encoding="utf-8"), re.MULTILINE)
                self.assertEqual(file in upload.BY_HAND, bool(by_hand), file)

    def test_the_tables_are_those_that_the_tool_writes(self):
        text = (TOP / "tools/build/adoption/adoption_tables.py").read_text(encoding="utf-8")
        folder = re.search(r'^DATA = Path\("([^"]+)"\)$', text, re.MULTILINE)[1]
        names = re.findall(r'^\w+ = DATA / "([^"]+)"$', text, re.MULTILINE)
        self.assertEqual(upload.TABLES, {f"{folder}/{name}" for name in names})
        for name in upload.TABLES:
            self.assertTrue((TOP / name).is_file(), name)

    def test_the_packages_with_a_tilde_from_upstream(self):
        with_a_tilde = {folder.source for folder in ppa._list_tool.package_folders(TOP) if "~" in folder.version}
        self.assertEqual(with_a_tilde, set(upload.UPSTREAM_TILDE))

    def test_the_patch_issue_title(self):
        text = (TOP / ".github/workflows/cinnamon-patches.yml").read_text(encoding="utf-8")
        self.assertIn(f'title="{upload.PATCH_ISSUE_TITLE}"', text)

    def test_recipes_of_this_repository(self):
        makefiles = sorted(path for path in (TOP / "packages").glob("**/Makefile")
                           if re.search(r"^source:", path.read_text(encoding="utf-8"), re.MULTILINE)
                           and "/build/" not in str(path))
        self.assertGreaterEqual(len(makefiles), 10)
        for path in makefiles:
            with self.subTest(makefile=str(path.relative_to(TOP))):
                text = path.read_text(encoding="utf-8")
                lines = upload.source_lines(text)
                self.assertTrue(any(re.match(r"source:", line) for line in lines), lines)
                other = re.sub(r"^upload:.*?(?=^\S|\Z)",
                               "upload:\n\tpython3 -I '$(TOP)/tools/release/upload.py' x --ppa main\n\n",
                               text, flags=re.MULTILINE | re.DOTALL)
                if "\nupload:" in text:
                    self.assertNotEqual(other, text)
                other += "\nprint-version:\n\t@printf '%s %s\\n' '$(PACKAGE)' '$(VERSION)'\n"
                self.assertEqual(upload.source_lines(other), lines)


if __name__ == "__main__":
    unittest.main()
