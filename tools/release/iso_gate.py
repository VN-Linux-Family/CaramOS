#!/usr/bin/env python3
"""The first job of build.yml: may this run make ISOs, from which Linux Mint, or has the release a pair already?

    iso_gate.py            in a checkout of the commit, with the variables of GitHub Actions and GH_TOKEN

It writes to $GITHUB_OUTPUT what the next job reads:

    iso=build              build.sh makes the ISOs, with MINT_VERSION=<mint_version>
    iso=home               they were built on our own machine and the tag names them: sha256_cinnamon, sha256_xfce
    mint_version, series   of the CaramOS in this checkout (caramos_ota/series.py, the one table)

Exit 1, before anything is built or given to people, for a tag v* whose number does not fit
  - the CARAMOS_VERSION of scripts/config.sh or the changelogs of caramos-ota and caramos-desktop,
  - the series that those changelogs name,
  - the branch that this series is released from,
and for a series whose ISOs GitHub does not build, when the tag names no pair (home_pair.py). No answer from GitHub is a
no as well. Run with python3 -I; standard library only.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves this folder out

import home_pair  # noqa: E402
import ppa  # noqa: E402

TOP = Path(__file__).resolve().parents[2]
TAG = "refs/tags/"
NUMBER = re.compile(r"(?:0|[1-9][0-9]{0,2})(?:\.(?:0|[1-9][0-9]{0,2})){2,3}")
FIRST_ENTRY = re.compile(r"\S+ \((?P<version>[^()\s]+)\) (?P<series>[^;]+);")


class No(Exception):
    """This run makes nothing; the text says why."""


def gh_api(path: str) -> dict:
    """One GET as the workflow's own token (GH_TOKEN)."""

    result = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise No(f"GitHub does not answer {path}: {result.stderr.strip()[:300]}")
    try:
        answer = json.loads(result.stdout)
    except ValueError as error:
        raise No(f"GitHub's answer to {path} is not JSON") from error
    if not isinstance(answer, dict):
        raise No(f"GitHub's answer to {path} is not what was asked for")
    return answer


def number_in_config(top: Path) -> str:
    found = re.findall(r'^CARAMOS_VERSION="([^"]*)"$', (top / "scripts/config.sh").read_text(encoding="utf-8"), re.MULTILINE)
    if len(found) != 1:
        raise No("scripts/config.sh has no line, or more than one, CARAMOS_VERSION=\"...\"")
    return found[0]


def check_tree(top: Path, tag: str, version: str, series: ppa.Series) -> None:
    if (there := number_in_config(top)) != version:
        raise No(f"the tag is {tag}, but this commit has CARAMOS_VERSION={there}")
    for package in ("caramos-ota", "caramos-desktop"):
        path = f"packages/{package}/debian/changelog"
        entry = FIRST_ENTRY.match((top / path).read_text(encoding="utf-8"))
        if entry is None:
            raise No(f"{path} does not begin with an entry")
        if not re.fullmatch(re.escape(version) + r"-0caramos[1-9][0-9]*", entry["version"]):
            raise No(f"the tag is {tag}, but {path} is at {entry['version']}")
        if entry["series"] != series.ubuntu:
            raise No(f"CaramOS {version} is for {series.ubuntu} (Linux Mint {series.mint_version}), but {path} says "
                     f"{entry['series']}")


def check_branch(tag: str, commit: str, series: ppa.Series, get: Callable[[str], dict], repository: str) -> None:
    status = get(f"repos/{repository}/compare/{series.branch}...{commit}").get("status")
    if status not in ("identical", "behind"):
        raise No(f"CaramOS {series.caramos}.x is released from {series.branch}, and the commit {commit} of {tag} is not "
                 f"on it ({status})")


def pair_of(tag: str, version: str, commit: str, get: Callable[[str], dict], repository: str) -> dict[str, str] | None:
    """The pair that the tag on GitHub names. A plain tag, which has no message, names none."""

    target = get(f"repos/{repository}/git/ref/tags/{tag}").get("object")
    if not isinstance(target, dict):
        raise No(f"GitHub's answer about the tag {tag} is not what was asked for")
    if target.get("type") != "tag":
        return None
    answer = get(f"repos/{repository}/git/tags/{target.get('sha')}")
    points = answer.get("object")
    if not isinstance(points, dict) or points.get("sha") != commit or not isinstance(answer.get("message"), str):
        raise No(f"the tag {tag} on GitHub does not point to {commit}, the commit of this run")
    try:
        return home_pair.read(answer["message"], version)
    except home_pair.Unreadable as error:
        raise No(f"{tag}: {error}") from error


def decide(top: Path, ref: str, commit: str, repository: str, get: Callable[[str], dict]) -> dict[str, str]:
    """What $GITHUB_OUTPUT gets; No when nothing may be made."""

    tag = ref.removeprefix(TAG) if ref.startswith(TAG + "v") else None
    version = number_in_config(top) if tag is None else tag[1:]
    if not NUMBER.fullmatch(version):
        raise No(f"{tag or version} is no release number x.y.z or x.y.z.n")
    series = ppa._list_tool.series_table.of_release(version)
    if series is None:
        raise No(f"caramos_ota/series.py has no series for CaramOS {version}")
    out = {"iso": "build", "mint_version": series.mint_version, "series": series.ubuntu}
    if tag is not None:
        check_tree(top, tag, version, series)
        check_branch(tag, commit, series, get, repository)
        if pair := pair_of(tag, version, commit, get, repository):
            return {**out, "iso": "home", **{f"sha256_{edition}": value for edition, value in pair.items()}}
    if not series.iso_on_github:
        raise No(f"GitHub builds no ISO of CaramOS {series.caramos}.x (iso_on_github in caramos_ota/series.py): build the "
                 f"two on our own machine with MINT_VERSION={series.mint_version}"
                 + (f", and tag with make tag-release VERSION={version} HOME_ISO=<folder>, which names them" if tag else ""))
    return out


def main() -> int:
    try:
        out = decide(TOP, os.environ["GITHUB_REF"], os.environ["GITHUB_SHA"], os.environ["GITHUB_REPOSITORY"], gh_api)
    except No as error:
        print(f"::error::{error}")
        return 1
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for name, value in out.items():
            print(f"{name}={value}", file=output)
            print(f"{name}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
