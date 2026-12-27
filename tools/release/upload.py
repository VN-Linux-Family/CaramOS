#!/usr/bin/env python3
"""The one way a CaramOS package goes to a PPA: every check a program can make, then build, sign, send
(plan-phase-4a-release.md, Tasks 4 and 15). `make upload` and `make upload-test` of every package run it.

    upload.py FOLDER --ppa main|test [--n N] [--series S] [--key KEY] [--check-only] [--known-patch-issue NUMBER]
              [--main-takes S]

FOLDER is the package's folder below packages/ (`caramos-ota`, `veyon/4.11`). Exit 0: sent, every check passed (with
--check-only), or the package is already on the test PPA as it is; 1: refused, with every reason, or a step failed, or
the site did not confirm the 5% row of a handover release (also when it does not answer); 2: no answer from Launchpad or
GitHub, or the program broke; 130: Ctrl-C. The main PPA always asks to type the version, after the checks and before
anything is built. --series is the Ubuntu series of the computers it is for (two_series.py: which versions go to
which), the folder's own unless it is given: that of its changelog, or of `SERIES_DEFAULT :=` in its Makefile.
`make upload-test SERIES=resolute` in a package's folder says it too. The main PPA takes a package for a newer series
than the first one only with --main-takes and the name of that series (MAIN_TAKES=resolute for make): until a release of
2.x is to go out, nothing of it belongs there (check 1).

What is sent is HEAD, exported with `git archive` into a new folder below ~/.cache/caramos-release/ (Docker cannot see
every /tmp), which is removed at the end. In that copy only, a test build of the two stamped packages gets its number
(tools/build/stamp_test_build.py), and every build for the test PPA one line `* Commit: <sha>` in its newest changelog
entry, from which check 9 later knows what was tested. Then `make source`, one .changes with the right source and
version, `Urgency: high` in it, debsign, the 5% row when the release is a handover (main PPA, rollout_row.py), and dput
with the system's /etc/dput.cf only: a [ppa] stanza in a person's own ~/.dput.cf could send "ppa:" elsewhere.

What is checked is the commit HEAD of the repository this file is in, never the working tree: the job is read from
git, and the commands of checks 5 and 6 run in a tree exported with `git archive`. `--n N` is needed for the two
stamped packages, caramos-ota and caramos-desktop, on the test PPA (their version is `<base>~test<N>-0caramos1`) and
refused for every other upload. The checks, T: test PPA, M: main PPA (the table of the plan, Task 4):

   1  T M  the series: caramos-ota and caramos-desktop 1.x go to noble's computers only, 2.x to resolute's; M nothing
           at all for resolute without --main-takes resolute; and
           the version: no ~ on M (only opensc and captdriver may carry the one of their upstream number, never a
           ~test); a stamped T is ~test<N> of this run, N from 1 without a leading zero; the first changelog entry is
           not UNRELEASED
   2  T M  the version is higher than every version of this source that this PPA has had for the series, whatever its
           status, and is none that it has had for another. A warning when noble's number of a package is above
           resolute's: a computer that is upgraded would keep noble's build
   3  T M  HEAD is on GitHub: T on caramos-1.7-packages or main, for resolute also on caramos-2.0; M what the release's
           tag points to
   4  T M  every required check run on HEAD ended with success (the last run of a name counts); T: also every
           path-filtered one that ever ran on it. The runs of a pull request do not count: they checked its merge.
           M for resolute: the suites and the package builds on Ubuntu 26.04 as well (NEWER_CHECKS); and instead of the
           ISO builds of GitHub the release's tag names two ISOs built from HEAD (home_iso.py)
   5    M  tools/unconfirmed_copyright.py exits 0 in the exported tree
   6  T M  caramos-artwork: tools/vendor.py check vendor exits 0 in the exported tree
   7  T M  caramos-desktop needs caramos-artwork of this tree PUBLISHED; caramos-ota needs caramos-desktop of its
           release (T: the same ~test<N>) PUBLISHED, on the same PPA
   8  T M  caramos-desktop and caramos-ota: every package of the list is PUBLISHED at its version; M: the list is
           that of this release
   9    M  the test PPA has this source PUBLISHED, and its tested commit has the same source as HEAD
  10  T    an unstamped package already on the test PPA at this version: "already there" when unchanged, else refused
  11  T M  caramos-desktop: the daily check of the Cinnamon patches is green, younger than 24 hours and newer than
           HEAD, and no issue of it is open; from caramos-2.0 the run of that branch, which has Mint 27;
           --known-patch-issue is the one way round, for an issue typed by its number
  12    M  a rebuild (-0caramos2 and up) of caramos-desktop or caramos-ota: the folder is that of the release's tag but
           for debian/changelog, TOOL_VERSION in caramos-ota's constants.py, and caramos-desktop's adoption tables.
           Machines take it without a new number

GitHub is read without a login (60 requests an hour), so every address is asked once per run. Run with python3 -I;
standard library only. The tests replace World: tests/test_upload.py.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves this folder out

import home_pair  # noqa: E402
import ppa  # noqa: E402
import rollout_row  # noqa: E402
import two_series  # noqa: E402
from sent import JUST_SENT, Refused, SentFile, like_ctrl_c, only_one_run  # noqa: E402

TOP = Path(__file__).resolve().parents[2]
REPOSITORY = "VN-Linux-Family/CaramOS"
GITHUB = f"https://api.github.com/repos/{REPOSITORY}/"
USER_AGENT = "caramos-release-upload/1"
TIMEOUT = 30
MAX_BYTES = 20 * 1024 * 1024
TRIES = 2
PAUSE = 5
PER_PAGE = 100
MAX_PAGES = 30
COMMAND_TIMEOUT = 1800  # seconds for checks 5 and 6

CACHE = Path.home() / ".cache/caramos-release"
DPUT_CONFIG = "/etc/dput.cf"
# What make, debsign and dput get of the person's environment, and nothing else: `make upload-test N=3 VERSION=9` hands
# its variables on (MAKEFLAGS and the environment), and there they win over those of the package's own Makefile.
ENVIRONMENT = frozenset({
    "PATH", "HOME", "USER", "LOGNAME", "TERM", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "LC_MESSAGES",
    "GNUPGHOME", "XDG_RUNTIME_DIR", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS",
    "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY",
    "http_proxy", "https_proxy", "no_proxy", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY"})

# Where this program and what it loads lie: ppa.py loads caramos-ota's tools/ppa-packages.py, and that the last two.
OWN_FOLDERS = ("tools/release", "packages/caramos-ota/tools",
               "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_packages.py",
               "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/series.py")
STAMPED = ("caramos-ota", "caramos-desktop")
# The two sources whose upstream number has a ~ (0.25.0~rc1-..., 0.2.1~git...): the only ~ on the main PPA.
UPSTREAM_TILDE = ("opensc", "printer-driver-captdriver")
OTA_CHANGELOG = "packages/caramos-ota/debian/changelog"
DESKTOP_CHANGELOG = "packages/caramos-desktop/debian/changelog"
PACKAGE_LIST = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"
OTA_CONSTANTS = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/constants.py"
# What tools/build/adoption/adoption_tables.py --write makes in caramos-desktop. The tables of a release come into main
# right after its tag, and without them `tools/qa tests` is red on every commit after it: a rebuild has to have them.
# They are nobody's work by hand: `tools/qa tests` and `tables` (check 4) prove them.
TABLES = frozenset(f"packages/caramos-desktop/data/{name}"
                   for name in ("adoption-inputs.json", "known-checksums.tsv", "old-defaults.json"))
TEST_BRANCHES = ("caramos-1.7-packages", "main")
# 2.x is made on a branch of its own (`branch` in caramos_ota/series.py) until it comes into main. What is there goes to
# the computers of resolute only: noble's packages on that branch are those of 1.x with changes that no release of 1.x has.
MAIN_BRANCH = ppa.OLDEST.branch

# The check runs that must be green, by the names GitHub gives them (test_required_names_are_in_the_workflows reads
# the workflows). PR_CHECKS: every job of pr-checks.yml, the matrix included. A pull request has no check for a small
# package that it does not change (.github/scripts/changed-packages.sh); a push and a run by hand have them all, and the
# run of a pull request does not count here.
PR_CHECKS = (
    "caramos-ota tests + .deb (as root, like the ISO build)",
    "caramos-ota and caramos-desktop source packages, built like Launchpad + lintian",
    "caramos-desktop packages in a fake root, without root (1/2)",
    "caramos-desktop packages in a fake root, without root (2/2)",
    "caramos-app-center tests",
    "caramos-business tests",
    "caramos-gtk-trim tests",
    "caramos-ky-so tests",
    "xfce4-caramos-plugin tests",
    "xfce4-panel tests",
    "xfce4-settings tests",
    "xfce4-taskmanager tests",
    "xfdesktop4 tests",
    "caramos-convert .deb, and in a fake root without root",
    "caramos-upgrade .deb, and its tests against a made-up computer",
    "tools/qa tests",
    "Build scripts syntax, and which small packages to build",
)
# For the main PPA, where GitHub builds the ISOs of that series; where it does not, the release's tag has to name a pair
# that was built on our own machine from this commit (check 4, home_iso.py).
ISO_BUILDS = ("Build ISO cinnamon (dev)", "Build ISO xfce (dev)")
# The workflows that run only when a commit touches their paths: file -> the name of its one job.
PATH_FILTERED = {
    "desktop-piuparts.yml": "caramos-desktop dependencies and piuparts install/purge (Cinnamon, Xfce)",
    "apt-repair.yml": "real apt after a power cut, all cases",
    "artwork.yml": "caramos-artwork source package, built like Launchpad + lintian, and its tests",
    "adoption-tables.yml": "tables",
    "diversion-sweeps.yml": "dpkg cut short at every command, all sweeps",
    "handover.yml": "the handover against the real apt and dpkg, all cases",
}
# What a release for a newer series needs besides all of those, which look at noble: the same suites on that Ubuntu, and
# each of its packages built as Launchpad builds it.
NEWER_CHECKS = {
    "resolute.yml": (
        "resolute, caramos-ota",
        "resolute, tools",
        "resolute, caramos-desktop 1/2",
        "resolute, caramos-desktop 2/2",
        "resolute, caramos-convert",
        "resolute, caramos-business, caramos-ky-so",
        "resolute, caramos-ota .deb",
    ),
    "resolute-builds.yml": tuple(f"{package} for resolute, built like Launchpad + lintian" for package in (
        "fcitx5", "fcitx5-lotus", "opensc", "caramos-ky-so", "xfdesktop4", "xfce4-docklike-plugin", "xfce4-caramos-plugin",
        "veyon/4.11", "fastfetch", "printer-driver-captdriver", "caramos-gtk-trim", "caramos-business", "caramos-artwork",
        "broadcom-sta", "evdi", "caramos-canon-capt-libs", "xfce4-settings", "xfce4-taskmanager", "xfce4-panel")),
}
# The workflows with `workflow_dispatch`, which `gh workflow run` can start.
BY_HAND = frozenset({"pr-checks.yml", "build.yml", *PATH_FILTERED, *NEWER_CHECKS})
WORKFLOW_OF = {**{name: "pr-checks.yml" for name in PR_CHECKS}, **{name: "build.yml" for name in ISO_BUILDS},
               **{name: file for file, name in PATH_FILTERED.items()},
               **{name: file for file, names in NEWER_CHECKS.items() for name in names}}
GOOD_CONCLUSIONS = ("success", "neutral", "skipped", "cancelled")  # anything else that ended is a failure

PATCH_WORKFLOW = "cinnamon-patches.yml"
PATCH_ISSUE_TITLE = "Bản vá Cinnamon không còn áp được lên Cinnamon mới của Mint"
PATCH_MAX_AGE = timedelta(hours=24)

N_RE = re.compile(r"[1-9][0-9]*")
REVISION_RE = re.compile(r"^(?P<release>.+)-0caramos(?P<k>[1-9][0-9]*)$")
ENTRY_RE = re.compile(r"(?P<source>[a-z0-9][a-z0-9+.-]*) \((?P<version>[^()\s]+)\) (?P<distributions>[^;]+);")


# ---- What the program talks to ---------------------------------------------------------------------------------

class NoAnswer(Exception):
    """GitHub gave no usable answer: exit 2, never "not there"."""


class GitFailed(Exception):
    """A git command ended with an error."""


class NotConfirmed(Exception):
    """The number was not typed, or there is no terminal: exit 1."""


@dataclass
class World:
    """Everything the checks ask outside the repository's files; every function is replaced in the tests."""

    launchpad: ppa.Fetch
    github: Callable[[str], object]  # GET of GITHUB + path; None for 404 and 422 (not there)
    git: Callable[..., str]           # git in the repository; GitFailed on an error
    run: Callable[[list[str], Path], tuple[int, str]]
    now: Callable[[], datetime]
    ask: Callable[[str], str | None]  # None without a terminal
    # (command, folder, environment) -> exit code, in the person's terminal: make, debsign, dput
    do: Callable[[list[str], Path, dict[str, str]], int] | None = None
    answers: dict = field(default_factory=dict, repr=False)  # each address once per run
    main_takes: str = ""   # --main-takes: the newer series that the person lets onto the main PPA
    home_pair: bool = False   # release.py tag has looked into the two ISOs that this tag will name


class Job(NamedTuple):
    folder: str              # below packages/
    source: str
    version: str             # for a stamped test build <base>~test<N>-0caramos1
    binaries: frozenset[str]
    ppa: str                 # ppa.MAIN or ppa.TEST
    n: str | None            # --n as typed
    commit: str              # HEAD
    series: ppa.Series = ppa.OLDEST   # the computers it is for
    own: bool = True         # the series that the changelog names: built as it is in git


class Refusal(NamedTuple):
    check: int
    text: str


def _github_get(path: str, *, base: str = GITHUB, sleep: Callable[[float], None] = time.sleep) -> object:
    """One anonymous GET of the CaramOS repository's API (or another one's, `base`); None for 404. No redirect is
    followed."""

    url = base + path
    problem = ""
    for attempt in range(TRIES):
        request = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": USER_AGENT})
        try:
            opener = urllib.request.build_opener(_NoRedirect)
            with opener.open(request, timeout=TIMEOUT) as response:
                deadline = time.monotonic() + TIMEOUT
                chunks, size = [], 0
                while chunk := response.read1(64 * 1024):
                    size += len(chunk)
                    if size > MAX_BYTES or time.monotonic() > deadline:
                        raise NoAnswer(f"{url}: an answer larger than {MAX_BYTES} bytes or slower than {TIMEOUT} s")
                    chunks.append(chunk)
            try:
                return json.loads(b"".join(chunks).decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as error:
                raise NoAnswer(f"{url}: the answer is not JSON ({error})") from error
        except urllib.error.HTTPError as error:
            with error:
                if error.code in (404, 422):  # 422: "No commit found for SHA"
                    return None
                if error.code in (403, 429) and error.headers.get("X-RateLimit-Remaining") == "0":
                    reset = error.headers.get("X-RateLimit-Reset", "")
                    when = datetime.fromtimestamp(int(reset), timezone.utc).isoformat() if reset.isdigit() else "later"
                    raise NoAnswer(f"GitHub allows 60 requests an hour without a login; try again after {when}") \
                        from error
                if error.code < 500:
                    raise NoAnswer(f"{url}: HTTP {error.code}") from error
                problem = f"HTTP {error.code}"
        except (OSError, http.client.HTTPException, ValueError) as error:
            problem = f"{type(error).__name__}: {error}"
        if attempt + 1 < TRIES:
            sleep(PAUSE)
    raise NoAnswer(f"{url}: no answer after {TRIES} tries ({problem})")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        raise NoAnswer(f"{req.full_url}: a redirect to {newurl}, not followed")


def _git_process(top: Path, *args: str) -> subprocess.CompletedProcess:
    """Every git call of this program. Neither git's environment (GIT_DIR) nor a replacement object (`git replace`)
    may put other content under the commit id that was checked."""

    environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    environment["GIT_NO_REPLACE_OBJECTS"] = "1"
    return subprocess.run(["git", "-C", str(top), *args], capture_output=True, text=True, check=False,
                          env=environment)


def _git_in(top: Path) -> Callable[..., str]:
    def run_git(*args: str) -> str:
        try:
            result = _git_process(top, *args)
        except OSError as error:
            raise GitFailed(f"git {' '.join(args)}: {error}") from error
        if result.returncode != 0:
            raise GitFailed(f"git {' '.join(args)}: {result.stderr.strip()[:300]}")
        return result.stdout
    return run_git


def _run_command(command: list[str], cwd: Path) -> tuple[int, str]:
    try:
        result = subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                timeout=COMMAND_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        return 127, f"{type(error).__name__}: {error}"
    return result.returncode, result.stdout


def _do_command(command: list[str], cwd: Path, environment: dict[str, str]) -> int:
    """Its output goes to the person as it comes, and gpg may ask for the passphrase: no time limit."""

    sys.stdout.flush()
    try:
        return subprocess.run(command, cwd=cwd, env=environment, check=False).returncode
    except OSError as error:
        print(f"{command[0]}: {error}", file=sys.stderr)
        return 127


def _ask_terminal(question: str) -> str | None:
    if not sys.stdin.isatty():
        return None
    try:
        return input(question)
    except EOFError:
        return None


def real_world(top: Path) -> World:
    return World(launchpad=ppa.fetch, github=_github_get, git=_git_in(top), run=_run_command,
                 now=lambda: datetime.now(timezone.utc), ask=_ask_terminal, do=_do_command)


def _github(world: World, path: str) -> object:
    key = ("github", path)
    if key not in world.answers:
        world.answers[key] = world.github(path)
    return world.answers[key]


def _launchpad(world: World) -> ppa.Fetch:
    def get(url: str) -> bytes:
        key = ("launchpad", url)
        if key not in world.answers:
            world.answers[key] = world.launchpad(url)
        return world.answers[key]
    return get


def test_branches(series: ppa.Series) -> tuple[str, ...]:
    """The branches on GitHub from which a package for `series` goes to the test PPA."""

    return TEST_BRANCHES if ppa.is_first(series) else (series.branch, *TEST_BRANCHES)


def not_for_main(archive: str, series: ppa.Series, word: str) -> str | None:
    """Why the main PPA does not take a package for `series`, or None. `word`: what --main-takes says."""

    if archive != ppa.MAIN or ppa.is_first(series) or word == series.ubuntu:
        return None
    return (f"the main PPA takes nothing for {series.ubuntu} (CaramOS {series.caramos}.x) without a word of its own: every "
            f"computer of {series.caramos}.x gets it. When {series.caramos}.x is to be released: MAIN_TAKES={series.ubuntu} "
            f"after the make command (--main-takes {series.ubuntu})")


def told_to_make(environment: Mapping[str, str], name: str) -> str | None:
    """SERIES or MAIN_TAKES as `make upload-test SERIES=resolute` was told them. The Makefiles of the packages do not hand
    them on, and without the series noble's package would be sent. Only what make was told: a variable of that name in the
    environment is another program's."""

    words = environment.get("MAKEFLAGS", "").split()
    return next((word.partition("=")[2] for word in reversed(words) if word.startswith(name + "=")), None)


def tag_message(world: World, tag: str) -> str | None:
    """What an annotated tag on GitHub says; None when it is not there or has no message of its own."""

    answer = _github(world, f"git/ref/tags/{urllib.parse.quote(tag, safe='')}")
    target = answer.get("object") if isinstance(answer, dict) else None
    if not isinstance(target, dict) or target.get("type") != "tag":
        return None
    answer = _github(world, f"git/tags/{target.get('sha')}")
    if not isinstance(answer, dict) or not isinstance(answer.get("message"), str):
        raise NoAnswer(f"git/tags/{target.get('sha')}: no message")
    return answer["message"]


def _pages(world: World, path: str, key: str | None = None) -> list[dict] | None:
    """Every entry of a GitHub list, 100 a page, every page. `key`: the list inside an object (check_runs), whose
    total_count must be what was read. None when GitHub does not know the thing (404 or 422 on the first page)."""

    entries: list[dict] = []
    separator = "&" if "?" in path else "?"
    for number in range(1, MAX_PAGES + 1):
        answer = _github(world, f"{path}{separator}per_page={PER_PAGE}&page={number}")
        if answer is None and number == 1:
            return None
        total = None
        if key is not None:
            if not isinstance(answer, dict) or not isinstance(answer.get(key), list):
                raise NoAnswer(f"{path}: the answer has no list {key!r}")
            total = _total_count(path, answer)
            answer = answer[key]
        if not isinstance(answer, list) or not all(isinstance(entry, dict) for entry in answer):
            raise NoAnswer(f"{path}: the answer is not a list of objects")
        entries += answer
        if len(answer) < PER_PAGE or (total is not None and len(entries) >= total):
            if total is not None and len(entries) != total:
                raise NoAnswer(f"{path}: {len(entries)} entries read, GitHub's total_count is {total}")
            return entries
    raise NoAnswer(f"{path}: more than {MAX_PAGES} pages")


def _total_count(path: str, answer: dict) -> int:
    total = answer.get("total_count")
    if type(total) is not int:
        raise NoAnswer(f"{path}: total_count is not a number: {total!r}")
    return total


def confirm(world: World, facts: str, number: str) -> None:
    """Print the facts and ask to type `number`. Anything else, or no terminal, is NotConfirmed (exit 1)."""

    print(facts)
    answer = world.ask(f"Type {number} to go on, anything else stops: ")
    if answer is None:
        raise NotConfirmed(f"no terminal to type {number} in")
    if answer.strip() != number:
        raise NotConfirmed(f"{answer.strip()!r} is not {number}")


# ---- The job ---------------------------------------------------------------------------------------------------

def _git_show(top: Path, commit: str, path: str) -> str | None:
    result = _git_process(top, "show", f"{commit}:{path}")
    return result.stdout if result.returncode == 0 else None


def _first_entry(text: str | None, label: str) -> re.Match:
    match = ENTRY_RE.match(text or "")
    if not match or not ppa.valid_version(match["version"]):
        raise Refused(f"{label} does not start with a changelog entry")
    return match


def _real_version(text: str, label: str) -> str:
    """The version of the first entry that is not a test build."""

    for match in ENTRY_RE.finditer(text):
        if match.start() == 0 or text[match.start() - 1] == "\n":
            if "~test" not in match["version"]:
                return match["version"]
    raise Refused(f"{label} has no entry that is not a test build")


def _export(top: Path, commit: str, paths: list[str], into: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="caramos-upload-archive-") as folder:
        archive = Path(folder) / "tree.tar"
        result = _git_process(top, "archive", "--format=tar", "-o", str(archive), commit, "--", *paths)
        if result.returncode != 0:
            raise Refused(f"git archive {commit} {' '.join(paths)}: {result.stderr.strip()[:300]}")
        _untar(archive, into)


def _untar(archive: Path, into: Path) -> None:
    """Unpack an archive that `git archive` made of this repository (tar is much quicker than tarfile)."""

    result = subprocess.run(["tar", "-x", "--no-same-owner", "-f", str(archive), "-C", str(into)],
                            capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise Refused(f"cannot unpack the exported tree: {result.stderr.strip()[:300]}")


def read_job(top: Path, folder: str, ppa_name: str, n: str | None, *, series: str | None = None,
             launchpad: ppa.Fetch = ppa.fetch) -> Job:
    """The upload of packages/<folder> at HEAD, never the working tree, for the computers of `series` (its own when none
    is named, see two_series.of_folder). Refused when it cannot be read.

    A folder without debian/changelog (fcitx5, opensc, veyon) says its source and version with `make print-version`
    (run in an export of the folder and of packages/*.mk); its binaries are those the main PPA's index names for that
    source, or those of BINARIES (ppa-packages.py) where no index has it yet. An empty `n` is none: a Makefile hands
    over --n '$(N)' whether N is set or not."""

    top = Path(top)
    n = n or None  # `make upload-test` without N hands on --n ''
    if ppa_name not in ppa.TARGET:
        raise ValueError(f"not a CaramOS PPA: {ppa_name!r}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*(/[a-z0-9][a-z0-9+.~-]*)?", folder):
        raise Refused(f"{folder!r} is not a package folder below packages/")
    result = _git_process(top, "rev-parse", "--verify", "HEAD^{commit}")
    commit = result.stdout.strip()
    if result.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise Refused(f"{top} has no commit HEAD")
    if f"packages/{folder}" in ppa._list_tool._submodules(top):
        raise Refused(f"packages/{folder} is a submodule: it is released from its own repository")
    base = f"packages/{folder}"
    changelog = _git_show(top, commit, f"{base}/debian/changelog")
    makefile = _git_show(top, commit, f"{base}/Makefile")
    ours = two_series.of_folder(changelog, makefile)
    target = two_series.named(series) if series else ours
    if target != ours and ppa.is_first(target):
        raise Refused(f"{base} is made for {ours.ubuntu}, not for {target.ubuntu}")

    def made() -> ppa._list_tool.Folder:
        with tempfile.TemporaryDirectory(prefix="caramos-upload-folder-") as tree:
            _export(top, commit, [base, *two_series.shared_makefiles(top, commit, _git_process)], Path(tree))
            if target != ours and not ppa._list_tool.knows_series(Path(tree) / base, Path(tree)):
                raise Refused(f"packages/{folder} is built for {ours.ubuntu} only: its Makefile does not read "
                              "packages/series.mk")
            try:
                return ppa._list_tool._made_folder(Path(tree), Path(tree) / base, target)
            except ppa._list_tool.ToolError as error:
                raise Refused(str(error)) from error

    if changelog is not None:
        entry = _first_entry(changelog, f"{base}/debian/changelog")
        source, version = entry["source"], entry["version"]
        control = _git_show(top, commit, f"{base}/debian/control") or ""
        binaries = frozenset(re.findall(r"^Package:[ \t]*(\S+)[ \t]*$", control, re.MULTILINE))
        if not binaries or not all(ppa.valid_name(name) for name in binaries):
            raise Refused(f"{base}/debian/control names no binary package")
        if target != ours:
            version = version + target.version_suffix if folder in STAMPED else made().version
    else:
        if makefile is None:
            raise Refused(f"{base} has neither debian/changelog nor a Makefile at HEAD")
        source, version = made()[1:3]
        archives = (ppa.MAIN, ppa.TEST) if ppa.may_have_nothing_yet(target) else (ppa.MAIN,)
        binaries = next((names for archive in archives if (
            names := frozenset(name for name, (_, of) in ppa.index(archive, launchpad, target).items()
                               if of == source))), frozenset(ppa._list_tool.BINARIES.get(source, ())))
    if source in ppa._list_tool.NOT_ON_THE_PPA:
        raise Refused(f"{source} is never on a PPA: it is given to people as a file")
    if why := ppa._list_tool.WAITING.get(source):
        raise Refused(f"{source} goes to no PPA yet: {why} (WAITING in packages/caramos-ota/tools/ppa-packages.py)")
    if folder in STAMPED and ppa_name == ppa.TEST and n is not None and N_RE.fullmatch(n):
        desktop = _git_show(top, commit, DESKTOP_CHANGELOG)
        real = _real_version(desktop or "", DESKTOP_CHANGELOG)
        match = REVISION_RE.match(real)
        if not match or "~" in match["release"]:
            raise Refused(f"{DESKTOP_CHANGELOG}: cannot read the release number from {real}")
        version = f"{match['release']}~test{n}-0caramos1" + ("" if target == ours else target.version_suffix)
    return Job(folder, source, version, binaries, ppa_name, n, commit, target, target == ours)


# ---- source_changed ----------------------------------------------------------------------------------------------

def _logical_lines(text: str) -> list[list[str]]:
    """The Makefile's lines, a line that ends with a backslash together with the lines it continues to."""

    groups: list[list[str]] = []
    current: list[str] = []
    for line in text.splitlines():
        current.append(line)
        if not line.endswith("\\"):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


ASSIGNMENT_RE = re.compile(r"^(?:override\s+|export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(?::::?=|:=|\?=|\+=|!=|=)")
RULE_RE = re.compile(r"^([^\t#=:][^=:]*?)\s*::?(?!=)(.*)$")


def _counts(name: str) -> bool:
    return (name in ("VERSION", "PATCHES") or name.startswith(("UBUNTU_", "UPSTREAM_", "ORIG"))
            or "SHA256" in name)


INCLUDE_RE = re.compile(r"^-?s?include\s")


def source_lines(text: str) -> list[str]:
    """The lines of a Makefile that make the source: its includes (another file may hold the recipe); the assignments of
    VERSION, PATCHES, UBUNTU_*, UPSTREAM_*, ORIG* and of names with SHA256 in them, continuation lines included; and the
    rule `source` with every rule of this file that it needs, their recipes included. Another `upload` or a new
    `print-version` changes nothing here."""

    includes = [line.strip() for line in text.splitlines() if INCLUDE_RE.match(line)]
    assignments: list[str] = []
    rules: dict[str, tuple[list[str], list[str]]] = {}  # target -> (lines, prerequisites)
    order: list[str] = []
    groups = _logical_lines(text)
    index = 0
    while index < len(groups):
        group = groups[index]
        index += 1
        first = group[0]
        assignment = ASSIGNMENT_RE.match(first)
        if assignment:
            if _counts(assignment[1]):
                assignments += group
            continue
        rule = RULE_RE.match(first)
        if not rule or first.startswith((".PHONY", "\t")):
            continue
        lines = list(group)
        while index < len(groups) and (groups[index][0].startswith("\t") or not groups[index][0].strip()):
            if groups[index][0].strip():
                lines += groups[index]
            index += 1
        joined = " ".join(part.rstrip("\\") for part in group)
        targets_part, _, prerequisites = RULE_RE.match(joined).group(1, 0, 2)
        needs = [word for word in prerequisites.split(";")[0].split() if word != "|"]
        for target in targets_part.split():
            if target not in rules:
                rules[target] = (lines, needs)
                order.append(target)
    wanted: list[str] = []
    queue = ["source"] if "source" in rules else []
    while queue:
        target = queue.pop(0)
        if target in wanted or target not in rules:
            continue
        wanted.append(target)
        queue += rules[target][1]
    kept: list[str] = []
    seen_blocks: list[int] = []
    for target in order:
        if target in wanted and id(rules[target][0]) not in seen_blocks:
            seen_blocks.append(id(rules[target][0]))
            kept += rules[target][0]
    return includes + assignments + kept


def _second_packages(world: World, folder: str, commits: tuple[str, ...]) -> set[str]:
    """The subfolders of packages/<folder> that are packages of their own (a debian/changelog), at either commit."""

    found: set[str] = set()
    for commit in commits:
        listing = world.git("ls-tree", "-r", "--name-only", commit, "--", f"packages/{folder}/")
        for path in listing.splitlines():
            parts = path.split("/")
            # packages/<folder...>/<sub>/debian/changelog
            depth = len(f"packages/{folder}".split("/"))
            if len(parts) == depth + 3 and parts[-2:] == ["debian", "changelog"]:
                found.add("/".join(parts[:depth + 1]) + "/")
    return found


# A Makefile of a package that includes a file of packages/ that more packages share (series.mk, ubuntu-source.mk).
SHARED_INCLUDE_RE = re.compile(r"^-?s?include\s+\S*?packages/([A-Za-z0-9_.-]+\.mk)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class Refactor:
    """A change of the recipes, from `start` (excluded) to `end` (included), that is known by its content to leave the
    source of `series` as it was for `proven`: a file of theirs that went from what it was at `start` to what it was at
    `end` does not count. One that changed again after `end` counts, and needs a proof of its own. The source of the folders in `renumber` did
    change in the range, under numbers that are out already: each needs at least the number beside it."""

    start: str
    end: str
    series: str
    proven: tuple[str, ...]
    renumber: tuple[tuple[str, str], ...]
    proof: str


# The packages built for noble and resolute from one source (branch caramos-2.0-rebuilds). The proof, from its review
# and its fix round: `make source` for noble at both
# ends gives the same .dsc, byte for byte (fcitx5 and opensc: but for the date of the changelog entry, which is the
# moment of `make source`). The four in `renumber` had debian/control, debian/rules or a Makefile inside the source
# changed; each needs the next number above what v1.7.0 ships, or above a later 1.7.0.x that has taken that one.
REFACTORS = (
    Refactor(start="3a4588e8145e2de8e383bd88a1dcb5acc178145a", end="18f0c4f3c6d13bf56d5687c9f0b97b1435015936",
             series="noble",
             proven=("caramos-gtk-trim", "fastfetch", "fcitx5", "opensc", "printer-driver-captdriver", "veyon/4.11",
                     "xfce4-docklike-plugin", "xfdesktop4"),
             renumber=(("caramos-artwork", "0.2.1"), ("caramos-business", "0.4.4"), ("caramos-ky-so", "0.1.2"),
                       ("xfce4-caramos-plugin", "2.22.1")),
             proof="noble's .dsc made at both ends is the same"),
    # 1.7.0 made docklike's download try again, in the same Makefile: another start, so a proof of its own (24/12/2026).
    Refactor(start="762649a01b423de82cf0e17858980e9a62ae4990", end="19c22d4d2dd9fd259718c3b0f651002aeb0e94aa",
             series="noble", proven=("xfce4-docklike-plugin",), renumber=(),
             proof="noble's .dsc made at both ends is the same"),
    # xfce4-panel got a recipe for resolute of its own (series/resolute), and noble's part of the Makefile moved into an
    # `else` (25/12/2026).
    Refactor(start="413fbbe560ddeeffe67f7658cc835bc13fd3e7cb", end="6da5afb8430aa843032c39cdbb4b3dd9fd773a44",
             series="noble", proven=("xfce4-panel",), renumber=(),
             proof="noble's .dsc made at both ends is the same"),
)


def _make_lines(text: str | None) -> list[str] | None:
    """A makefile without its comments and empty lines; None when it is not there."""

    if text is None:
        return None
    return [line.rstrip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def _show(world: World, commit: str, path: str) -> str | None:
    try:
        return world.git("show", f"{commit}:{path}")
    except GitFailed:
        return None


def _shared_makefiles(world: World, folder: str, commit: str) -> set[str]:
    """The packages/*.mk that packages/<folder>/Makefile includes at that commit, also through one another."""

    found: set[str] = set()
    queue = [f"packages/{folder}/Makefile"]
    while queue:
        for name in SHARED_INCLUDE_RE.findall(_show(world, commit, queue.pop()) or ""):
            path = f"packages/{name}"
            if path not in found:
                found.add(path)
                queue.append(path)
    return found


def _is_ancestor(world: World, older: str, newer: str) -> bool:
    """False also when either commit is not in this clone: then a Refactor does not apply (fail closed)."""

    try:
        world.git("merge-base", "--is-ancestor", older, newer)
    except GitFailed:
        return False
    return True


def _content(world: World, commit: str, path: str) -> list[str] | None:
    """What counts of a file at that commit: of a package's Makefile the lines that make the source, of a shared .mk the
    lines that are no comment, of any other file all of it. None when it is not there."""

    text = _show(world, commit, path)
    if text is not None and path.endswith("/Makefile"):
        return source_lines(text)
    return _make_lines(text) if re.fullmatch(r"packages/[^/]+\.mk", path) else text and [text]


def _proven(world: World, folder: str, path: str, a: str, b: str, series: str) -> bool:
    """Whether the change of this file between a and b is the one of a Refactor: at a it is what it was at the start, at
    b what it was at the end. The commits' order says nothing: the releases of 1.x (v1.7.0 and its hotfixes) lie
    beside the branch of 2.0 that has the range, and 2.0 merges them."""

    return any(refactor.series == series and folder in refactor.proven and _is_ancestor(world, refactor.end, b)
               and _content(world, a, path) == _content(world, refactor.start, path)
               and _content(world, b, path) == _content(world, refactor.end, path) for refactor in REFACTORS)


def number_needed(world: World, folder: str, head: str) -> tuple[str, Refactor] | None:
    """The number that packages/<folder> needs at least, by a Refactor in head's history; None when none asks."""

    for refactor in REFACTORS:
        needed = dict(refactor.renumber).get(folder)
        if needed and _is_ancestor(world, refactor.end, head):
            return needed, refactor
    return None


def source_changed(world: World, folder: str, a: str, b: str, series: str = "noble") -> list[str]:
    """The files of packages/<folder> that differ between commits a and b and can change what machines of `series`
    get. Files below series/<other>/ belong to another series' source; a shared packages/*.mk that the Makefile includes
    counts for it. What a Refactor proves is left out."""

    return [path for path in _source_changed(world, folder, a, b, series)
            if not _proven(world, folder, path, a, b, series)]


def _source_changed(world: World, folder: str, a: str, b: str, series: str) -> list[str]:
    base = f"packages/{folder}"
    names = [line for line in world.git("diff", "--name-only", "--no-renames", a, b, "--", base + "/").splitlines()
             if line]
    others = _second_packages(world, folder, (a, b))
    changed = []
    for path in names:
        inside = path[len(base) + 1:]
        if any(path.startswith(other) for other in others):
            continue
        if re.fullmatch(r"README[^/]*\.md", inside) or inside.startswith("tests/"):  # a README further down may ship
            continue
        parts = inside.split("/")
        if parts[0] == "series" and len(parts) > 2 and parts[1] != series:
            continue
        if inside == "Makefile":
            try:
                before = world.git("show", f"{a}:{path}")
                after = world.git("show", f"{b}:{path}")
            except GitFailed:
                changed.append(path)  # it came or went
                continue
            if source_lines(before) == source_lines(after):
                continue
        changed.append(path)
    for path in sorted(_shared_makefiles(world, folder, a) | _shared_makefiles(world, folder, b)):
        if _make_lines(_show(world, a, path)) != _make_lines(_show(world, b, path)):
            changed.append(path)
    return changed


def _next_hotfix(release: str) -> str:
    """1.7.0 -> 1.7.0.1, 1.7.0.1 -> 1.7.0.2"""

    numbers = release.split(".")
    return ".".join(numbers + ["1"] if len(numbers) < 4 else [*numbers[:-1], str(int(numbers[-1]) + 1)])


def _tail(output: str, lines: int = 40) -> str:
    return "\n".join(output.strip().splitlines()[-lines:])


# ---- The checks --------------------------------------------------------------------------------------------------

class _Checks:
    """One run of every check of one job; every answer is kept in world.answers."""

    def __init__(self, job: Job, world: World, stack: contextlib.ExitStack, known_patch_issue: str | None):
        self.job, self.world, self.stack = job, world, stack
        self.known_patch_issue = known_patch_issue
        self.get = _launchpad(world)
        self.main = job.ppa == ppa.MAIN
        self.stamped = job.folder in STAMPED
        self.where = ppa.TARGET[job.ppa]
        self.refusals: list[Refusal] = []
        self.warnings: list[str] = []
        self._tree: Path | None = None
        self.branch = job.series.branch if self.main else test_branches(job.series)[0]
        self.newer = not ppa.is_first(job.series)

    def refuse(self, check: int, text: str) -> None:
        self.refusals.append(Refusal(check, text))

    def show(self, path: str) -> str | None:
        try:
            return self.world.git("show", f"{self.job.commit}:{path}")
        except GitFailed:
            return None

    def tree(self) -> Path:
        """The whole repository at HEAD, exported once."""

        if self._tree is None:
            folder = Path(self.stack.enter_context(tempfile.TemporaryDirectory(prefix="caramos-upload-tree-")))
            archive = folder / "tree.tar"
            self.world.git("archive", "--format=tar", "-o", str(archive), self.job.commit)
            tree = folder / "tree"
            tree.mkdir()
            _untar(archive, tree)
            archive.unlink()
            self._tree = tree
        return self._tree

    def in_clone(self, commit: str) -> bool:
        try:
            self.world.git("cat-file", "-e", f"{commit}^{{commit}}")
        except GitFailed:
            return False
        return True

    # ---- 1 ----
    def check_version(self) -> None:
        job = self.job
        if self.stamped and not self.main:
            if job.n is None:
                self.refuse(1, f"{job.source} goes to the test PPA with --n N, the test number of this run")
            elif not N_RE.fullmatch(job.n):
                self.refuse(1, f"--n {job.n!r}: a whole number from 1 up, without a leading zero")
            elif not re.fullmatch(r".+~test" + re.escape(job.n) + r"-0caramos1"
                                  + ("" if job.own else re.escape(job.series.version_suffix)), job.version):
                self.refuse(1, f"{job.version} is not ~test{job.n} of this run")
        elif job.n is not None:
            why = ("the main PPA takes no test number" if self.main
                   else f"{job.source} goes to the test PPA with its own number")
            self.refuse(1, f"--n {job.n}: {why}")
        if self.main and "~test" in job.version:
            self.refuse(1, f"{job.version} is a test build: it never goes to the main PPA")
        elif self.main and "~" in (job.version.rpartition("-")[2] if job.source in UPSTREAM_TILDE else job.version):
            self.refuse(1, f"{job.version} has a ~: no such number of {job.source} goes to the main PPA (only the "
                           f"upstream number of {' and '.join(UPSTREAM_TILDE)} may have one)")
        if early := not_for_main(job.ppa, job.series, self.world.main_takes):
            self.refuse(1, early)
        trial = f"packages/caramos-ota/series/{job.series.ubuntu}/TRIAL"
        if self.stamped and self.main and self.show(trial) is not None:
            self.refuse(1, f"{trial} is still there: the computers with the trial version would stay on the test PPA. Delete it, "
                           "then make upload-test with the next number and this command again")
        if self.stamped and self.main and (wrong := two_series.wrong_release(job.version, job.series)):
            self.refuse(1, wrong)
        paths = [f"packages/{job.folder}/debian/changelog"]
        if self.stamped and not self.main and DESKTOP_CHANGELOG not in paths:
            paths.append(DESKTOP_CHANGELOG)  # it gives the stamped number
        for path in paths:
            match = ENTRY_RE.match(self.show(path) or "")  # a folder without debian/ has no such mark
            if match and "UNRELEASED" in match["distributions"].split():
                self.refuse(1, f"{path}: the first entry is UNRELEASED; the release gives it its number")

    # ---- 2 and 10 ----
    def look(self, archive: str, source: str, version: str, binaries: frozenset[str]) -> tuple[ppa.State, str]:
        return ppa.look(archive, source, version, binaries, self.get, self.job.series)

    def entries(self, archive: str, source: str) -> list[ppa.Entry]:
        return ppa.sources(archive, source, self.get)

    def check_higher(self) -> None:
        job = self.job
        entries = self.entries(job.ppa, job.source)
        if not self.main and not self.stamped and any(entry.version == job.version for entry in entries):
            return  # check 10 answers for this number
        # CaramOS 2 is on the same PPAs for another Ubuntu series, with higher numbers. A number itself is taken once
        # per PPA, whatever its series.
        higher = [entry for entry in entries if entry.version == job.version or (
            entry.series in ("", job.series.ubuntu) and ppa.compare_versions(entry.version, job.version) >= 0)]
        if higher:
            listed = ", ".join(f"{entry.version} ({entry.status})" for entry in higher)
            self.refuse(2, f"{job.source} {job.version} is not higher than what {self.where} has had: {listed}. "
                           "Launchpad never takes a number twice, also after a deletion")

    def warn_of_a_lower_one(self) -> None:
        """apt compares nothing but the numbers: a computer that goes from one series to the next keeps the older one's
        build of a package while that has the higher number. caramos-ota and caramos-desktop are 1.x and 2.x."""

        job = self.job
        if self.stamped:
            return
        numbers = {job.series.ubuntu: job.version}
        for entry in self.entries(job.ppa, job.source):
            if entry.status in ppa.LIVE and entry.series in ppa.BY_UBUNTU and (
                    entry.series not in numbers or ppa.compare_versions(entry.version, numbers[entry.series]) > 0):
                numbers[entry.series] = entry.version
        there = [name for name in ppa.BY_UBUNTU if name in numbers]   # from the oldest to the newest
        for older, newer in zip(there, there[1:]):
            if ppa.compare_versions(numbers[older], numbers[newer]) > 0:
                self.warnings.append(
                    f"check 2: {job.source} {numbers[older]} for {older} is higher than {numbers[newer]} for {newer} on "
                    f"{self.where}: a computer that goes from {older} to {newer} keeps the build for {older}. Send this "
                    f"package for {newer} with a higher number, too")

    def already(self) -> tuple[str | None, str | None]:
        """Check 10: (the "already there" text, a refusal text)."""

        job = self.job
        if self.main or self.stamped:
            return None, None
        if not any(entry.version == job.version for entry in self.entries(job.ppa, job.source)):
            return None, None
        state, text = self.look(job.ppa, job.source, job.version, job.binaries)
        if state is ppa.State.FAILED:
            return None, f"{text}: give {job.source} a new number"
        tested = ppa.tested_commit(job.ppa, job.source, job.version, self.get)
        reason = self.differs(tested, check_folder_only=False)
        if reason:
            return None, f"{job.source} {job.version} is on {self.where} already, built from other content: " \
                         f"{reason}. It needs a new number"
        return f"{job.source} {job.version} is already there on {self.where} ({state.name}: {text}); " \
               "nothing to send", None

    def differs(self, tested: str | None, *, check_folder_only: bool) -> str | None:
        """Why the source at `tested` is not the source at HEAD, or None."""

        job = self.job
        if tested is None:
            return "its .changes has no line '* Commit:', so nobody knows what was tested (fail closed)"
        if not self.in_clone(tested):
            return f"the tested commit {tested} is not in this clone: git fetch origin {tested}"
        if check_folder_only:
            names = [line for line in self.world.git("diff", "--name-only", "--no-renames", tested, job.commit, "--",
                                                     f"packages/{job.folder}/").splitlines() if line]
        else:
            names = source_changed(self.world, job.folder, tested, job.commit, series=job.series.ubuntu)
        if names:
            return f"tested at {tested}, these files differ at HEAD: {', '.join(names)}"
        return None

    # ---- 3 ----
    def tag_commit(self, tag: str) -> str | None:
        answer = _github(self.world, f"git/ref/tags/{urllib.parse.quote(tag, safe='')}")
        for _ in range(3):
            if answer is None:
                return None
            if not isinstance(answer, dict) or not isinstance(answer.get("object"), dict):
                raise NoAnswer(f"git/ref/tags/{tag}: not a reference: {answer!r}"[:300])
            target = answer["object"]
            sha = target.get("sha")
            if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
                raise NoAnswer(f"git/ref/tags/{tag}: no commit id")
            if target.get("type") == "commit":
                return sha
            if target.get("type") != "tag":
                return None
            answer = _github(self.world, f"git/tags/{sha}")
        raise NoAnswer(f"git/ref/tags/{tag}: a tag of a tag of a tag")

    def release_and_tags(self) -> tuple[str | None, list[str]]:
        ota = _first_entry(self.show(OTA_CHANGELOG), OTA_CHANGELOG)["version"]
        match = REVISION_RE.match(ota)
        if not match or "~" in match["release"]:
            return None, []
        release, k = match["release"], int(match["k"])
        desktop = self.show(DESKTOP_CHANGELOG)
        if desktop is not None:
            other = REVISION_RE.match(_first_entry(desktop, DESKTOP_CHANGELOG)["version"])
            if other:
                k = max(k, int(other["k"]))
        if k >= 2:
            return release, [f"ota-{release}-{k}"]
        return release, [f"v{release}", f"ota-{release}"]

    def check_on_github(self) -> None:
        job = self.job
        if not self.main:
            branches = test_branches(job.series)
            for branch in branches:
                answer = _github(self.world, f"compare/{branch}...{job.commit}")
                if answer is not None and not isinstance(answer, dict):
                    raise NoAnswer(f"compare/{branch}...{job.commit}: not a comparison")
                if answer is not None and answer.get("status") in ("identical", "behind"):
                    self.branch = branch
                    return
            self.refuse(3, f"HEAD {job.commit} is on neither {' nor '.join(branches)} on GitHub: push it "
                           "through a pull request first")
            return
        try:
            release, tags = self.release_and_tags()
        except Refused as error:
            self.refuse(3, str(error))
            return
        if release is None:
            self.refuse(3, f"{OTA_CHANGELOG}: no release number in its version")
            return
        seen = []
        for tag in tags:
            commit = self.tag_commit(tag)
            if commit == job.commit:
                return
            seen.append(f"{tag} -> {commit}" if commit else f"{tag}: no such tag")
        self.refuse(3, f"HEAD {job.commit} is not what the release's tag on GitHub points to ({'; '.join(seen)}). "
                       "The tag comes first, and the upload is made from its commit")

    # ---- 4 ----
    def suite_events(self) -> dict[int, str]:
        """Check suite -> what started its workflow run on HEAD (push, workflow_dispatch, pull_request)."""

        path = f"actions/runs?head_sha={self.job.commit}"
        events: dict[int, str] = {}
        runs = _pages(self.world, path, "workflow_runs")
        if runs is None:
            raise NoAnswer(f"{path}: not there, although the commit is")
        for run in runs:
            suite, event = run.get("check_suite_id"), run.get("event")
            if type(suite) is not int or not isinstance(event, str):
                raise NoAnswer(f"{path}: a workflow run without a check suite or an event")
            events[suite] = event
        return events

    def check_runs(self) -> None:
        job = self.job
        runs = _pages(self.world, f"commits/{job.commit}/check-runs?filter=all", "check_runs")
        if runs is None:
            self.refuse(4, f"GitHub does not know HEAD {job.commit}, so it has no check runs: push it through a "
                           "pull request first")
            return
        events = self.suite_events()
        last: dict[str, dict] = {}
        of_a_pull_request: set[str] = set()
        for run in runs:
            name, number, suite = run.get("name"), run.get("id"), run.get("check_suite")
            suite = suite.get("id") if isinstance(suite, dict) else None
            if not isinstance(name, str) or type(number) is not int or type(suite) is not int:
                raise NoAnswer(f"commits/{job.commit}/check-runs: a check run without a name, an id or a check suite")
            if suite not in events and name in WORKFLOW_OF:
                raise NoAnswer(f"commits/{job.commit}/check-runs: {name} belongs to no workflow run that GitHub lists")
            if events.get(suite) == "pull_request":
                of_a_pull_request.add(name)
                continue
            if name not in last or number > last[name]["id"]:
                last[name] = run
        required = list(PR_CHECKS)
        if self.main:
            required += (list(ISO_BUILDS) if job.series.iso_on_github else []) + list(PATH_FILTERED.values())
            if self.newer:
                required += [name for names in NEWER_CHECKS.values() for name in names]
            if not job.series.iso_on_github:
                self.check_home_pair()
        else:  # one that never ran on HEAD is let through; one that did has to be green, not running again or skipped
            required += [name for name in PATH_FILTERED.values() if name in last]
        problems = []
        for name in required:
            run = last.get(name)
            if run is None and name in of_a_pull_request:
                problems.append((name, "only checked as part of a pull request, which is its merge with the base and "
                                       "not this commit"))
            elif run is None:
                problems.append((name, "no run on this commit"))
            elif run.get("status") != "completed":
                problems.append((name, f"still {run.get('status')}"))
            elif run.get("conclusion") != "success":
                problems.append((name, f"{run.get('conclusion')}, {run.get('html_url')}"))
        for name, run in sorted(last.items()):
            if name in required or run.get("status") != "completed" or run.get("conclusion") in GOOD_CONCLUSIONS:
                continue
            self.warnings.append(f"check 4: {name}: {run.get('conclusion')}, {run.get('html_url')} "
                                 "(not a required check)")
        if not problems:
            return
        lines = [f"  {name}: {why}" for name, why in problems]
        commands = []
        for file in dict.fromkeys(WORKFLOW_OF[name] for name, _ in problems):
            if file in BY_HAND:
                commands.append(f"  gh workflow run {file} -R {REPOSITORY} --ref {self.branch}")
            else:
                commands.append(f"  .github/workflows/{file} cannot be started by hand: a commit on {self.branch} "
                                "that touches its paths starts it")
        self.refuse(4, f"check runs on HEAD {job.commit} that are not green:\n" + "\n".join(lines)
                    + "\nStart them on HEAD, wait, and run this again. They run on the tip of "
                    f"{self.branch}: when HEAD is not the tip, upload from the tip.\n" + "\n".join(commands))

    def check_home_pair(self) -> None:
        """In place of the ISO builds of GitHub: this release's tag names two ISOs that were built from its commit."""

        if self.world.home_pair:
            return
        release, tags = self.release_and_tags()
        problem = "no tag of this release points to HEAD"
        for tag in tags:
            if self.tag_commit(tag) != self.job.commit:
                continue
            try:
                if home_pair.read(tag_message(self.world, tag) or "", release):
                    return
                problem = f"the tag {tag} names no ISOs"
            except home_pair.Unreadable as error:
                problem = f"{tag}: {error}"
        self.refuse(4, f"GitHub builds no ISO of CaramOS {self.job.series.caramos}.x, so nothing shows that this commit makes "
                       f"one: {problem}. make tag-release with HOME_ISO=<folder of the two ISOs> looks into them and names them")

    # ---- 5 and 6 ----
    def check_commands(self) -> None:
        job = self.job
        if self.main:
            code, output = self.world.run(["python3", "-I", "tools/unconfirmed_copyright.py"], self.tree())
            if code != 0:
                self.refuse(5, f"tools/unconfirmed_copyright.py exits {code}: the source of a picture in the "
                               f"release is neither confirmed nor accepted, or the check has an error\n{_tail(output)}")
        if job.source == "caramos-artwork":
            folder = self.tree() / "packages" / job.folder
            code, output = self.world.run(["python3", "-I", "tools/vendor.py", "check", "vendor"], folder)
            if code != 0:
                self.refuse(6, f"caramos-artwork: tools/vendor.py check vendor exits {code}: its content changed "
                               f"without a new number in debian/content-history\n{_tail(output)}")

    # ---- 7 ----
    def binaries_of(self, folder: str) -> frozenset[str]:
        control = self.show(f"packages/{folder}/debian/control") or ""
        return frozenset(re.findall(r"^Package:[ \t]*(\S+)[ \t]*$", control, re.MULTILINE))

    def needs_published(self, source: str, version: str, folder: str) -> None:
        state, text = self.look(self.job.ppa, source, version, self.binaries_of(folder))
        if state is not ppa.State.PUBLISHED:
            self.refuse(7, f"{self.job.source} needs {source} {version} PUBLISHED on {self.where} first, "
                           f"so that no machine gets it without what it depends on: {state.name}: {text}")

    def check_order(self) -> None:
        job = self.job
        if job.source == "caramos-desktop":
            artwork = self.show("packages/caramos-artwork/debian/changelog")
            if artwork is None:
                self.refuse(7, "packages/caramos-artwork/debian/changelog is not in HEAD")
                return
            there = ppa._list_tool.in_series(self.tree(), ppa._list_tool._debian_folder(
                self.tree(), self.tree() / "packages/caramos-artwork"), job.series)
            if there is None:
                self.refuse(7, f"packages/caramos-artwork is not built for {job.series.ubuntu}")
                return
            self.needs_published("caramos-artwork", there.version, "caramos-artwork")
        elif job.source == "caramos-ota":
            if self.main:
                desktop = _first_entry(self.show(DESKTOP_CHANGELOG), DESKTOP_CHANGELOG)["version"]
                mine, theirs = REVISION_RE.match(job.version), REVISION_RE.match(desktop)
                if not mine or not theirs or mine["release"] != theirs["release"]:
                    self.refuse(7, f"caramos-ota {job.version} and caramos-desktop {desktop} are not of one "
                                   "release number")
                    return
            else:
                desktop = job.version  # the same ~test<N>
            self.needs_published("caramos-desktop", desktop, "caramos-desktop")

    # ---- 8 ----
    def listed(self) -> dict[str, str]:
        text = self.show(PACKAGE_LIST)
        try:
            listed = ppa._list_tool.rp.parse(json.loads(text or ""))
        except (ValueError, RecursionError, ppa._list_tool.rp.ReleasePackagesError) as error:
            raise Refused(f"{PACKAGE_LIST} at HEAD: {error}") from error
        packages = dict(listed.versions)
        if not packages:
            raise Refused(f"{PACKAGE_LIST} at HEAD names no package")
        if self.main and listed.release != (release := self.release_and_tags()[0]):
            raise Refused(f"{PACKAGE_LIST} at HEAD is the list of release {listed.release}, and caramos-ota's "
                          f"changelog is at {release or 'no release number'}")
        if self.main:
            return packages
        tool = ppa._list_tool
        try:
            return tool.list_of_a_test_build(listed.release, packages, self.tree(), self.job.series)
        except tool.ToolError as error:
            raise Refused(f"the list as the stamp writes it: {error}") from error

    def check_list(self) -> None:
        job = self.job
        if job.source not in STAMPED:
            return
        try:
            packages = self.listed()
        except Refused as error:
            self.refuse(8, str(error))
            return
        main = ppa.index(ppa.MAIN, self.get, job.series)
        test = ppa.index(ppa.TEST, self.get, job.series) if not self.main else {}
        missing = []
        for name, version in sorted(packages.items()):
            offered = main.get(name, (None,))[0]
            if self.main:
                if offered != version:
                    missing.append(f"{name} {version} (the main PPA offers {offered or 'nothing'})")
                continue
            if any(number is not None and ppa.compare_versions(number, version) >= 0
                   for number in (offered, test.get(name, (None,))[0])):
                continue
            missing.append(f"{name} {version} (main: {offered or 'nothing'}, test: "
                           f"{test.get(name, (None,))[0] or 'nothing'})")
        if missing:
            where = "the main PPA" if self.main else "the main or the test PPA"
            self.refuse(8, f"the release's list names packages that machines are not offered on {where} yet; "
                           "they go up first: " + "; ".join(missing))

    # ---- 9 ----
    def check_tested(self) -> None:
        job = self.job
        if not self.main:
            return
        if not job.binaries:
            self.refuse(9, f"the main PPA's index names no binary of {job.source}, and packages/{job.folder} names "
                           "none itself: nobody can say whether all of them were built and tested")
            return
        if self.stamped:
            match = REVISION_RE.match(job.version)
            if not match:
                self.refuse(9, f"{job.version}: no release number to look for on the test PPA")
                return
            pattern = re.compile(re.escape(match["release"]) + r"~test([1-9][0-9]*)-0caramos1")
            numbers = [(int(found[1]), entry.version) for entry in self.entries(ppa.TEST, job.source)
                       if (found := pattern.fullmatch(entry.version))]
            if not numbers:
                self.refuse(9, f"{job.source} {match['release']} was never on {ppa.TARGET[ppa.TEST]}: "
                               "every upload goes through the test PPA first")
                return
            tested_version = max(numbers)[1]
        else:
            tested_version = job.version
        state, text = self.look(ppa.TEST, job.source, tested_version, job.binaries)
        if state is not ppa.State.PUBLISHED:
            self.refuse(9, f"{job.source} {tested_version} is not PUBLISHED on {ppa.TARGET[ppa.TEST]}, so it was "
                           f"not tested: {state.name}: {text}")
            return
        tested = ppa.tested_commit(ppa.TEST, job.source, tested_version, self.get)
        reason = self.differs(tested, check_folder_only=self.stamped)
        if reason:
            self.refuse(9, f"{job.source}: what goes to the main PPA is not what was tested as {tested_version}: "
                           f"{reason}")

    # ---- 11 ----
    def check_patches(self) -> None:
        job = self.job
        if job.source != "caramos-desktop":
            return
        # A run tries the patches of its own branch: main's says nothing of those on caramos-2.0, nor of Mint 27, and the
        # other way round.
        others = [series.branch for series in ppa.BY_UBUNTU.values() if series.branch != MAIN_BRANCH]
        newer = self.branch in others
        command = f"gh workflow run {PATCH_WORKFLOW} -R {REPOSITORY} --ref {self.branch if newer else MAIN_BRANCH}"
        answer = _github(self.world, f"actions/workflows/{PATCH_WORKFLOW}/runs?status=completed&per_page=100&page=1")
        runs = answer.get("workflow_runs") if isinstance(answer, dict) else None
        if not isinstance(runs, list) or not all(isinstance(run, dict) for run in runs):
            raise NoAnswer(f"the runs of {PATCH_WORKFLOW}: not a list")
        if len(runs) != min(_total_count(PATCH_WORKFLOW, answer), PER_PAGE):  # the newest page is enough, but whole
            raise NoAnswer(f"the runs of {PATCH_WORKFLOW}: {len(runs)} read, total_count is {answer['total_count']}")
        runs = [run for run in runs if (run.get("head_branch") == self.branch if newer else run.get("head_branch") not in others)]
        newest = max(runs, key=lambda run: (str(run.get("run_started_at")), run.get("id") or 0), default=None)
        now = self.world.now()
        committed = datetime.fromisoformat(self.world.git("show", "-s", "--format=%cI", job.commit).strip())
        problems = []
        started = None
        if newest is None:
            problems.append(f"{PATCH_WORKFLOW} has no finished run" + (f" on {self.branch}" if newer else ""))
        else:
            try:
                started = datetime.fromisoformat(str(newest.get("run_started_at")).replace("Z", "+00:00"))
            except ValueError as error:
                raise NoAnswer(f"the newest run of {PATCH_WORKFLOW}: no start time") from error
            if started > now:
                raise NoAnswer(f"the newest run of {PATCH_WORKFLOW} began {started.isoformat()}, later than now "
                               f"({now.isoformat()}): is this computer's clock right?")
            if now - started > PATCH_MAX_AGE:
                problems.append(f"its newest finished run began {started.isoformat()}, more than 24 hours ago")
        known = self.known_patch_issue
        # A typed issue stands in for a red run, not for one that was stopped before it tried the patches.
        if newest is not None and newest.get("conclusion") not in (("success",) if known is None
                                                                   else ("success", "failure")):
            problems.append(f"its newest finished run is {newest.get('conclusion')}: {newest.get('html_url')}")
        if known is None:
            if started is not None and started <= committed:
                problems.append(f"its newest finished run began {started.isoformat()}, before HEAD was committed "
                                f"({committed.isoformat()})")
        if problems:
            self.refuse(11, f"the Cinnamon patches against Mint's newest Cinnamon (CIN-01): {'; '.join(problems)}. "
                            f"Start a run: {command}")
        issues = _pages(self.world, "issues?state=open")
        if issues is None:
            raise NoAnswer("issues?state=open: this repository always has a list of issues")
        open_issues = [issue for issue in issues
                       if issue.get("title") == PATCH_ISSUE_TITLE and "pull_request" not in issue]
        if known is None:
            for issue in open_issues:
                number = issue.get("number")
                alone = (f"python3 -I tools/release/upload.py {job.folder} --ppa {'main' if self.main else 'test'}"
                         f"{f' --n {job.n}' if job.n else ''} --key KEY --known-patch-issue {number}")
                self.refuse(11, f"issue #{number} '{PATCH_ISSUE_TITLE}' is open: {issue.get('html_url')}. Fix the "
                                f"patches, or, on the day a fix has to go out: KNOWN_PATCH_ISSUE={number} after the make "
                                "command of the whole chain, at the top of the repository; for this package alone, whose "
                                f"make command does not know it: {alone}")
            return
        others = [issue for issue in open_issues if str(issue.get("number")) != known]
        for issue in others:
            self.refuse(11, f"issue #{issue.get('number')} '{PATCH_ISSUE_TITLE}' is open too: {issue.get('html_url')}")
        if not re.fullmatch(r"[1-9][0-9]*", known):
            self.refuse(11, f"--known-patch-issue {known!r} is not an issue number")
            return
        issue = _github(self.world, f"issues/{known}")
        if not isinstance(issue, dict) or issue.get("title") != PATCH_ISSUE_TITLE or issue.get("state") != "open":
            self.refuse(11, f"--known-patch-issue {known}: not an open issue '{PATCH_ISSUE_TITLE}'")
            return
        if problems:
            return
        if self.refusals:
            self.refuse(11, f"--known-patch-issue {known} is asked only when every other check passes")
            return
        facts = (f"Issue #{known}: {issue.get('title')}\n{issue.get('html_url')}\n"
                 f"The newest finished run of {PATCH_WORKFLOW} began {started.isoformat()}, conclusion: "
                 f"{newest.get('conclusion')}.\n")
        if newest.get("conclusion") != "success":
            facts += "CaramOS's patches are not known to apply to Mint's newest Cinnamon.\n"
        if started <= committed:
            facts += (f"That run began before HEAD was committed ({committed.isoformat()}): nobody has tried the "
                      "patches of this commit.\n")
        facts += f"{job.source} {job.version} goes to {self.where} although this issue is open."
        try:
            confirm(self.world, facts, known)
        except NotConfirmed as error:
            self.refuse(11, f"--known-patch-issue {known} not confirmed: {error}")

    # ---- 12 ----
    def check_rebuild(self) -> None:
        job = self.job
        match = REVISION_RE.match(job.version)
        if not self.main or not self.stamped or not match or int(match["k"]) < 2:
            return
        release = match["release"]
        tags = {tag: commit for tag in (f"v{release}", f"ota-{release}") if (commit := self.tag_commit(tag))}
        if len(set(tags.values())) != 1:
            why = "no tag" if not tags else "two tags on two commits"
            self.refuse(12, f"{job.version} is a rebuild, but release {release} has {why} (v{release}, ota-{release}) "
                            "on GitHub: nobody can say what it may not differ from")
            return
        tag, commit = next(iter(tags.items()))
        if not self.in_clone(commit):
            self.refuse(12, f"the commit {commit} of {tag} is not in this clone: git fetch origin {commit}")
            return
        base = f"packages/{job.folder}/"
        names = self.world.git("diff", "--name-only", "--no-renames", commit, job.commit, "--", base).splitlines()
        other = [name for name in names if name != base + "debian/changelog" and name not in TABLES
                 and not (name == OTA_CONSTANTS and self.only_the_number(commit))]
        if other:
            self.refuse(12, f"{job.source} {job.version} is a rebuild, which machines of {release} take without a new "
                            f"number, but these files differ from {tag}: {', '.join(other)}. A change is a "
                            f"release of its own, such as {_next_hotfix(release)}")

    def only_the_number(self, commit: str) -> bool:
        """constants.py differs from that of `commit` in TOOL_VERSION only."""

        texts = []
        for at in (commit, self.job.commit):
            try:
                texts.append(re.sub(r'^TOOL_VERSION = "[^"]*"$', "", self.world.git("show", f"{at}:{OTA_CONSTANTS}"),
                                    flags=re.MULTILINE))
            except GitFailed:
                return False
        return texts[0] == texts[1]

    def run(self) -> None:
        self.check_version()
        _, refusal = self.already()
        if refusal:
            self.refuse(10, refusal)
        self.check_higher()
        self.warn_of_a_lower_one()
        self.check_on_github()
        self.check_runs()
        self.check_commands()
        self.check_order()
        self.check_list()
        self.check_tested()
        self.check_rebuild()
        self.check_patches()  # last: it may ask to type a number
        self.refusals.sort(key=lambda refusal: refusal.check)


def refusals(job: Job, world: World, *, known_patch_issue: str | None = None) -> list[Refusal]:
    """Every reason not to upload this job, in the order of the checks; warnings are printed and refuse nothing."""

    with contextlib.ExitStack() as stack:
        checks = _Checks(job, world, stack, known_patch_issue)
        checks.run()
    for warning in checks.warnings:
        print(f"warning: {warning}")
    return checks.refusals


def already_there(job: Job, world: World) -> str | None:
    """Check 10: the text "already there" when an unstamped package is on the test PPA at this version, unchanged.
    None with a test number, which no such package takes: check 1 says so."""

    if job.n is not None:
        return None
    with contextlib.ExitStack() as stack:
        text, _ = _Checks(job, world, stack, None).already()
    return text


# ---- Building and sending -----------------------------------------------------------------------------------------

def command_environment() -> dict[str, str]:
    """ENVIRONMENT, and GPG_TTY, the terminal in which gpg asks for the passphrase, when there is one."""

    environment = {name: value for name, value in os.environ.items() if name in ENVIRONMENT}
    terminal = os.environ.get("GPG_TTY", "")
    if not terminal.startswith("/"):  # `GPG_TTY=$(tty)` without a terminal is "not a tty"
        try:
            terminal = os.ttyname(0)
        except OSError:
            terminal = ""
    if terminal:
        environment["GPG_TTY"] = terminal
    return environment


def _step(world: World, command: list[str], cwd: Path, what: str) -> None:
    code = world.do(command, cwd, command_environment())
    if code != 0:
        raise Refused(f"{what} failed: {command[0]} ended with exit code {code}")


def mark(tree: Path, folder: str, sha: str, series: ppa.Series = ppa.OLDEST) -> None:
    """Say in the exported copy which commit a test build is made from: `  * Commit: <sha>` after the last bullet of the
    newest entry of debian/changelog, or at the end of changelog-entry.txt (fcitx5, opensc, veyon: no debian/). A
    package that is made of another source for `series` has its entry in series/<name>/changelog-entry.txt."""

    base = Path(tree) / "packages" / folder
    path, line = base / "debian/changelog", f"  * Commit: {sha}"
    own = base / f"series/{series.ubuntu}/changelog-entry.txt"
    if path.is_file() and not own.is_file():
        lines = path.read_text(encoding="utf-8").split("\n")
        end = next((number for number, text in enumerate(lines) if text.startswith(" -- ")), None)
        if end is None:
            raise Refused(f"packages/{folder}/debian/changelog: its first entry has no ' -- ' line")
        entry, rest = lines[:end], [""] + lines[end:]
    else:
        path, rest = own if own.is_file() else base / "changelog-entry.txt", [""]
        if not path.is_file():
            raise Refused(f"packages/{folder} has neither debian/changelog nor changelog-entry.txt: nowhere to say "
                          "which commit was built")
        entry = path.read_text(encoding="utf-8").split("\n")
    if ppa.COMMIT_LINE.search("\n".join(entry)):
        raise Refused(f"packages/{folder}/{path.relative_to(base)}: the newest entry has a line '* Commit:' already; "
                      "only the copy of a test build gets one")
    while entry and not entry[-1].strip():
        entry.pop()
    path.write_text("\n".join([*entry, line, *rest]), encoding="utf-8")


def _the_changes_file(job: Job, packages: Path) -> Path:
    """The one .changes that `make source` wrote, when it is the job's."""

    found = sorted(packages.rglob("*_source.changes"))
    if len(found) != 1:
        raise Refused(f"make source of {job.folder} left {len(found) or 'no'} *_source.changes: "
                      f"{', '.join(path.name for path in found) or 'nothing to send'}")
    text = found[0].read_text(encoding="utf-8")
    fields = dict(re.findall(r"^(Source|Version|Distribution): *(\S+) *$", text, re.MULTILINE))
    made, wanted = ([of.get(name) for name in ("Source", "Version", "Distribution")] for of in (
        fields, {"Source": job.source, "Version": job.version, "Distribution": job.series.ppa_suite}))
    if made != wanted:
        raise Refused(f"{found[0].name} is {' '.join(map(str, made))}, not {' '.join(wanted)}: not signed")
    commits = ppa.COMMIT_LINE.findall(text)
    if commits != ([job.commit] if job.ppa == ppa.TEST else []):
        raise Refused(f"{found[0].name}: the lines '* Commit:' are {commits}; a build for the test PPA names the "
                      f"commit {job.commit} once, one for the main PPA none: not signed")
    return found[0]


def urgent(changes: Path) -> None:
    """`Urgency: high` in the .changes, where Launchpad reads it. Its builders have more work than they can do, and the
    urgency decides who waits: on 23/12/2026 a build of "high" began within a minute, those of "medium" (what our
    changelogs say) after 12 and 19 hours. The source package and its changelog stay as they are."""

    text, times = re.subn(r"(?mi)^Urgency:.*$", "Urgency: high", changes.read_text(encoding="utf-8"))
    if times != 1:
        raise Refused(f"{changes.name} has {times or 'no'} lines 'Urgency:': not signed")
    changes.write_text(text, encoding="utf-8")


def build(job: Job, world: World, work: Path, *, key: str | None) -> Path:
    """The signed .changes of job.commit. Everything it writes is below `work`, an empty folder, and stays there: the
    caller sends it, perhaps hours later, and removes the folder. It asks no question of its own."""

    if not key:
        raise Refused("no key to sign with: --key (the Makefiles give GPG_KEY)")
    archive, tree = Path(work) / "tree.tar", Path(work) / "tree"
    world.git("archive", "--format=tar", "-o", str(archive), job.commit)
    tree.mkdir()
    _untar(archive, tree)
    archive.unlink()
    if job.ppa == ppa.TEST:
        if job.folder in STAMPED:
            # The whole repository is there: the list goes up to the numbers of all its packages, as check 8 read it.
            # -B: its bytecode would lie in caramos-ota's folder, and go into the source package.
            _step(world, ["python3", "-I", "-B", str(tree / "tools/build/stamp_test_build.py"), "--tree", str(tree),
                          "--n", str(job.n), *([] if job.own else ["--series", job.series.ubuntu])], tree,
                  "the stamp of the test number")
        mark(tree, job.folder, job.commit, job.series)
    packages = tree / "packages"
    _step(world, ["make", "--no-print-directory", "-C", str(packages / job.folder), "source",
                  *([] if job.own else ppa._list_tool.make_arguments(job.series))], tree,
          f"the source package of {job.source} {job.version}")
    changes = _the_changes_file(job, packages)
    urgent(changes)
    _step(world, ["debsign", f"-k{key}", str(changes)], changes.parent, f"the signature on {changes.name}")
    return changes


def send(job: Job, changes: Path, world: World) -> None:
    """dput to the job's PPA; Refused when it did not go through."""

    if early := not_for_main(job.ppa, job.series, world.main_takes):   # whoever calls this, and whatever was checked
        raise Refused(early)
    _step(world, ["dput", "-c", DPUT_CONFIG, ppa.TARGET[job.ppa], str(changes)], Path(changes).parent,
          f"the upload of {job.source} {job.version} to {ppa.TARGET[job.ppa]}")


def row_before_dput(job: Job, tree: Path, world: World) -> None:
    """Task 5: before a package of a handover release goes to the main PPA, its 5% row is there (rollout_row.py).
    Every time, whatever the folder: the row may have been stopped since the last dput. `tree` is job.commit's.
    ppa.PpaError when Launchpad does not say whether the release is out already: nobody guesses, nothing is sent."""

    if job.ppa != ppa.MAIN:
        return

    def show(tag: str, path: str) -> str | None:
        try:
            return world.git("show", f"refs/tags/{tag}:{path}")
        except GitFailed:
            return None

    try:
        ota = _first_entry((Path(tree) / OTA_CHANGELOG).read_text(encoding="utf-8"), OTA_CHANGELOG)["version"]
        match = REVISION_RE.match(ota)
        release = match["release"] if match else ota.rpartition("-")[0] or ota
        # Refused: a constant that nobody set to the number of this release (rollout_row.check_number).
        handover = rollout_row.check_number(tree, release, show)
        if handover is None:
            return
        # The release is out once the main PPA has had its caramos-ota, whatever became of it since. Until then the row
        # is made, or is at 5%. The revision of this package says nothing: -0caramos1 may never have been sent.
        had = ppa.sources(ppa.MAIN, "caramos-ota", _launchpad(dataclasses.replace(world, answers={})))
        released = any((found := REVISION_RE.match(entry.version)) and found["release"] == handover for entry in had)
        if handover != release:  # a hotfix after the handover
            if not released:  # tagged, and lost before the PPA: nobody made its row, and without one it is open to all
                raise rollout_row.RowError(f"HANDOVER_RELEASE is {handover}, whose caramos-ota was never on the main "
                                           f"PPA: this is the release that hands over, so it has to be {release}")
            print(f"no 5% row is made: the handover release is {handover}, this is caramos-ota {ota}")
            return
        rollout_row.ensure_row(handover, rollout_row.TOKEN_FILE, rollout_row.landing_from_environment(),
                               released=released)
    except (rollout_row.RowError, OSError) as error:
        raise Refused(f"{job.source} {job.version} is not sent: {error}") from None


def _not_twice(job: Job, sent: SentFile, now: datetime) -> None:
    when = sent.when(job)
    if when and now - when < JUST_SENT:
        minutes = JUST_SENT // timedelta(minutes=1)
        raise Refused(f"{job.source} {job.version} went to {ppa.TARGET[job.ppa]} at {when.isoformat()}, or was stopped "
                      f"while it did, less than {minutes} minutes ago, and Launchpad shows an upload only some minutes "
                      f"later. It is not sent twice. Is it there: {_look_command(job)}. When it is not, try again "
                      f"{minutes} minutes after that time")


def _still_free(job: Job, world: World) -> None:
    """Checks 2 and 10 once more, with new answers: since the first time a person has read a question, Docker has built
    and gpg has asked, which can take hours."""

    with contextlib.ExitStack() as stack:
        checks = _Checks(job, dataclasses.replace(world, answers={}), stack, None)
        there, refusal = checks.already()
        checks.check_higher()
    reasons = [text for text in (there, refusal, *(found.text for found in checks.refusals)) if text]
    if reasons:
        raise Refused(f"Launchpad has changed since the checks: {'; '.join(reasons)}")


def _look_command(job: Job) -> str:
    return (f"python3 -I tools/release/ppa.py {'main' if job.ppa == ppa.MAIN else 'test'} "
            f"{job.source} {job.version}{'' if ppa.is_first(job.series) else ' ' + job.series.ubuntu}")


def program_as_committed(world: World, *, sends: bool) -> None:
    """The job is read from HEAD, but this program and its two helpers run from the working tree: a forgotten change to
    a check would go unnoticed. Refused before anything is sent; with --check-only a warning."""

    changed = [line[3:] for line in world.git("status", "--porcelain", "--untracked-files=all", "--",
                                              *OWN_FOLDERS).splitlines()]
    if not changed:
        return
    text = f"the checks themselves differ from HEAD: {', '.join(changed)}"
    if sends:
        raise Refused(f"{text}. Commit or undo that first")
    print(f"warning: {text}")


def _say_what_is_left_out(job: Job, world: World) -> None:
    changed = [line[3:] for line in world.git("status", "--porcelain", "--", f"packages/{job.folder}").splitlines()]
    if changed:
        more = f" and {len(changed) - 5} more" if len(changed) > 5 else ""
        print(f"warning: left out, because commit {job.commit} does not have it: {', '.join(changed[:5])}{more}")


def build_and_send(job: Job, world: World, key: str | None, cache: Path) -> None:
    if not key:
        raise Refused("no key to sign with: --key (the Makefiles give GPG_KEY)")
    where = ppa.TARGET[job.ppa]
    with like_ctrl_c(), only_one_run(cache):
        sent = SentFile(cache / "sent")
        _not_twice(job, sent, world.now())
        if job.ppa == ppa.MAIN:
            confirm(world, f"{job.source} {job.version} goes to {where}: every computer that has the package, or is "
                           f"told to install it, gets it within a day, and Launchpad never takes the number back.\n"
                           f"Built from commit {job.commit}; every check passed.", job.version)
        work = Path(tempfile.mkdtemp(prefix=f"{job.source}-", dir=cache))
        try:
            print(f"building {job.source} {job.version} from commit {job.commit}")
            changes = build(job, world, work, key=key)
            _still_free(job, world)
            row_before_dput(job, work / "tree", world)  # a handover release: its 5% row first
            # The line comes first: after a Ctrl-C in the middle of a dput nobody knows whether it arrived.
            sent.add(job, world.now())
            try:
                send(job, changes, world)
            except Refused:
                sent.remove(job)
                raise
        finally:
            shutil.rmtree(work, ignore_errors=True)
            if work.exists():  # a container that was cut leaves files of root
                print(f"warning: {work} could not be removed: delete it by hand", file=sys.stderr)
    print(f"sent {job.source} {job.version} to {where}. Launchpad builds it now; when computers can install it:\n"
          f"  {_look_command(job)}")


# ---- The command line ----------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None, *, world: World | None = None, top: Path = TOP, cache: Path = CACHE) -> int:
    parser = argparse.ArgumentParser(prog="upload.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", help="the package's folder below packages/, e.g. caramos-ota or veyon/4.11")
    parser.add_argument("--ppa", required=True, choices=sorted(ppa.ON_COMMAND_LINE))
    parser.add_argument("--n", help="the test number: caramos-ota and caramos-desktop on the test PPA only")
    parser.add_argument("--series", choices=sorted(ppa.BY_UBUNTU), help="the Ubuntu series of the computers it is for")
    parser.add_argument("--main-takes", choices=[name for name, row in ppa.BY_UBUNTU.items() if not ppa.is_first(row)],
                        default="", help="the main PPA takes packages for this newer series: 2.x is to be released")
    parser.add_argument("--key", help="the key debsign signs with; needed unless --check-only")
    parser.add_argument("--check-only", action="store_true", help="the checks only; nothing is built or sent")
    parser.add_argument("--known-patch-issue", metavar="NUMBER",
                        help="caramos-desktop: go on although this issue of the Cinnamon patches is open")
    args = parser.parse_args(argv)
    world = dataclasses.replace(world or real_world(top), main_takes=args.main_takes
                                or told_to_make(os.environ, "MAIN_TAKES") or "")
    archive = ppa.ON_COMMAND_LINE[args.ppa]
    try:
        series = args.series or told_to_make(os.environ, "SERIES") or None
        if series and series not in ppa.BY_UBUNTU:
            raise Refused(f"SERIES={series}: CaramOS is built for {' and '.join(ppa.BY_UBUNTU)}")
        job = read_job(top, args.folder, archive, args.n, series=series, launchpad=_launchpad(world))
        program_as_committed(world, sends=not args.check_only)
        text = already_there(job, world)
        if text:
            print(text)
            return 0
        _say_what_is_left_out(job, world)
        found = refusals(job, world, known_patch_issue=args.known_patch_issue)
        if found:
            print(f"{job.source} {job.version} does not go to {ppa.TARGET[archive]}:")
            for refusal in found:
                print(f"check {refusal.check}: {refusal.text}")
            return 1
        if args.check_only:
            print(f"{job.source} {job.version} for {ppa.TARGET[archive]}: every check passed (HEAD {job.commit})")
            return 0
        build_and_send(job, world, args.key, cache)
        return 0
    except NotConfirmed as error:
        print(f"upload.py: not confirmed: {error}. Nothing was built or sent", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("upload.py: stopped by Ctrl-C, or because the terminal was closed", file=sys.stderr)
        return 130
    except Refused as error:
        print(f"upload.py: refused: {error}", file=sys.stderr)
        return 1
    except (ppa.PpaError, NoAnswer) as error:
        print(f"upload.py: no answer: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # a broken program never says "go on"
        print(f"upload.py: unexpected {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
