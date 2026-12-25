#!/usr/bin/env python3
"""releases: every released caramos-ota in the history of HEAD (docs/caramos-1.7-packages/plan-phase-2b.md, Task 7).

  releases.py            the list
  releases.py --write    the same into releases.json

Both name, on the standard error, the releases that are tagged and not in the history of HEAD: main's come into a
branch by merges.

A version is one of packages/caramos-ota/debian/changelog, written without the usual "-0caramos1"; a rebuild keeps its
number (1.5.2-0caramos4). Its commit is that of its ota-* or v* tag. Without a tag it is the commit that first set the
version, and, when the migrations changed under the same number, the last commit that kept it as well: nobody knows
which of the two was uploaded. An untagged version that HEAD itself has is no release yet but the branch's own tree,
which the replay runs anyway.

From 1.7.0 on caramos-desktop can be built again alone, when Launchpad failed. Its tag, ota-<release>-<number>, is on a
later commit with the same caramos-ota: that is no release of caramos-ota, and the earlier tag counts. As the first
tag of a version it is right only for caramos-ota built again (1.7.0-0caramos2) after its release's own tag.

CaramOS 2.x (Ubuntu resolute) has its own numbers in the same changelog, on a branch beside that of 1.x (noble). Its
caramos-ota never runs on a computer of 1.x, so none of its versions is in the list, tagged or not, whichever branch
merges the other. And an untagged version that releases.json names already stays as it is there: a branch from before a
release that is merged after it brings more commits with the old number, and nobody uploaded those.

Nothing here runs on users' machines.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RELEASES = HERE / "releases.json"
LISTED = RELEASES.relative_to(REPO)
PACKAGE = "packages/caramos-ota"
CHANGELOG = f"{PACKAGE}/debian/changelog"
MIGRATIONS = f"{PACKAGE}/usr/lib/python3/dist-packages/caramos_ota_update/migrations"
FIRST_LINE = re.compile(r"^caramos-ota \((?P<version>[^)]+)\)(?: (?P<suite>[\w-]+))?")
NEWER_SUITES = ("resolute",)  # CaramOS 2.x
# Where caramos-ota has its number besides the changelog (tools/prepare-release.py writes them).
TOOL_VERSION = ("usr/lib/python3/dist-packages/caramos_ota/constants.py", re.compile(r'(?m)^TOOL_VERSION = ".*"$'))
PRODUCT_VERSION = ("usr/lib/python3/dist-packages/caramos_ota/release_metadata.py",
                   re.compile(r'(?m)^PRODUCT_VERSION = ".*"$'))
VERSION = re.compile(r"^(?P<numbers>\d+(?:\.\d+)*)(?:-0caramos(?P<revision>\d+))?$")
RELEASE_TAG = re.compile(r"^(?:ota-|v)\d")
REBUILD_TAG = re.compile(r"^ota-(?P<release>\d+(?:\.\d+)*)-[1-9]\d*$")


class Release(NamedTuple):
    version: str
    commit: str


def _git(repo: Path, *arguments: str, stdin: bytes = b"") -> bytes:
    result = subprocess.run(["git", "-C", str(repo), *arguments], input=stdin, capture_output=True)
    if result.returncode:
        raise RuntimeError(f"git {arguments[0]}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def version_key(version: str) -> tuple[tuple[int, ...], int]:
    """The order of CaramOS's versions, as dpkg has it for them."""
    match = VERSION.fullmatch(version)
    if not match:
        raise ValueError(f"not a version of caramos-ota: {version!r}")
    return tuple(int(number) for number in match["numbers"].split(".")), int(match["revision"] or 1)


def product_version(version: str) -> str:
    """The CaramOS version of a release: without the number of the rebuild."""
    return version.split("-")[0]


def _blobs(repo: Path, names: list[str]) -> list[str | None]:
    """The object behind each <commit>:<path>, None where there is none."""
    lines = _git(repo, "cat-file", "--batch-check", stdin="".join(f"{name}\n" for name in names).encode()).splitlines()
    return [None if line.endswith(b" missing") else line.split(b" ")[0].decode() for line in lines]


def changelog_of_1x(text: str) -> str:
    """The changelog from its newest entry on that is not one of CaramOS 2.x."""
    while (match := FIRST_LINE.match(text)) and match["suite"] in NEWER_SUITES:
        _, found, rest = text.partition("\ncaramos-ota (")
        if not found:
            raise ValueError(f"{CHANGELOG}: no entry of CaramOS 1.x")
        text = found.lstrip("\n") + rest
    return text


def _version(repo: Path, changelog: str) -> str | None:
    """The version of a changelog, by the name of its object; None when it is one of CaramOS 2.x."""
    first = _git(repo, "cat-file", "blob", changelog).decode(errors="replace").split("\n", 1)[0]
    if not (match := FIRST_LINE.match(first)):
        raise ValueError(f"{CHANGELOG} ({changelog}): no version in {first!r}")
    return None if match["suite"] in NEWER_SUITES else match["version"].removesuffix("-0caramos1")


def _tagged(repo: Path, *which: str) -> list[tuple[str, str, str]]:
    """(version, commit, tag) of the release tags that have a caramos-ota."""
    tags = [tag for tag in sorted(_git(repo, "tag", *which).decode().split()) if RELEASE_TAG.match(tag)]
    commits = [_git(repo, "rev-list", "-n1", tag).decode().strip() for tag in tags]
    changelogs = _blobs(repo, [f"{commit}:{CHANGELOG}" for commit in commits])
    return [(version, commit, tag) for changelog, commit, tag in zip(changelogs, commits, tags)
            if changelog and (version := _version(repo, changelog))]


def _is_ancestor(repo: Path, commit: str, later: str) -> bool:
    return _git(repo, "merge-base", commit, later).decode().strip() == commit


def _released_at(repo: Path, version: str, tags: list[tuple[str, str]], names: set[str]) -> str:
    """The commit of a version, from its (commit, tag)s in the order of history: the first. Every other tag has to be
    that of a rebuild of caramos-desktop, on a commit after it; otherwise nobody knows which commit was uploaded.
    `names`: every release tag in this history."""
    first, name = tags[0]
    for commit, tag in tags[1:]:
        rebuild = REBUILD_TAG.match(tag)
        if commit != first and not (rebuild and rebuild["release"] == product_version(version)
                                    and _is_ancestor(repo, first, commit)):
            raise ValueError(f"{version} is tagged twice, {name} at {first} and {tag} at {commit}")
    if rebuild := REBUILD_TAG.match(name):
        release = rebuild["release"]
        if (release != product_version(version) or version_key(version)[1] < 2
                or not names & {f"v{release}", f"ota-{release}"}):
            raise ValueError(f"{name} at {first} is the tag of a rebuild, but caramos-ota is {version} there: it needs "
                             f"the release's own tag (v{release} or ota-{release}) before it, and that release's number")
    return first


def not_merged(repo: Path, known: list[Release]) -> list[str]:
    """The tagged releases that the history of HEAD does not have, each with its tag."""
    versions = {release.version for release in known}
    return [f"{version} ({tag})" for version, _, tag in _tagged(repo, "--no-merged", "HEAD") if version not in versions]


def from_git(repo: Path) -> list[Release]:
    """Every release in the history of HEAD, in version order; two entries of one version in the order of history."""
    if _git(repo, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise RuntimeError(f"{repo}: a shallow clone, without the older releases (git fetch --unshallow --tags)")
    commits = _git(repo, "rev-list", "--topo-order", "--reverse", "HEAD").decode().split()
    changelogs = _blobs(repo, [f"{commit}:{CHANGELOG}" for commit in commits])
    migrations = _blobs(repo, [f"{commit}:{MIGRATIONS}" for commit in commits])
    names = {blob: _version(repo, blob) for blob in {blob for blob in changelogs if blob}}
    history: dict[str, list[tuple[str, str | None]]] = {}
    for commit, changelog, tree in zip(commits, changelogs, migrations):
        if changelog and names[changelog]:
            history.setdefault(names[changelog], []).append((commit, tree))
    position = {commit: number for number, commit in enumerate(commits)}
    tags: dict[str, list[tuple[str, str]]] = {}
    for version, commit, tag in sorted(_tagged(repo, "--merged", "HEAD"), key=lambda entry: position[entry[1]]):
        tags.setdefault(version, []).append((commit, tag))
    names = {tag for named in tags.values() for _, tag in named}
    tagged = {version: _released_at(repo, version, named, names) for version, named in tags.items()}
    listed: dict[str, list[str]] = {}
    for release in read(repo / LISTED) if (repo / LISTED).is_file() else ():
        listed.setdefault(release.version, []).append(release.commit)
    head = _git(repo, "cat-file", "blob", changelogs[-1]).decode(errors="replace") if changelogs[-1] else ""
    own = match["version"].removesuffix("-0caramos1") if (match := FIRST_LINE.match(changelog_of_1x(head))) else None
    found = []
    for version in sorted(history, key=version_key):
        kept = history[version]
        if version in tagged:
            found.append(Release(version, tagged[version]))
        elif version == own:
            continue
        elif version in listed and set(listed[version]) <= {commit for commit, _ in kept}:
            found += [Release(version, commit) for commit in listed[version]]
        else:
            found.append(Release(version, kept[0][0]))
            if kept[-1][1] != kept[0][1]:
                found.append(Release(version, kept[-1][0]))
    return found


def read(file: Path = RELEASES) -> list[Release]:
    return [Release(**entry) for entry in json.loads(file.read_text(encoding="utf-8"))]


def as_text(releases: list[Release]) -> str:
    return "[\n" + ",\n".join(f"  {json.dumps(release._asdict())}" for release in releases) + "\n]\n"


def _contents(repo: Path, blobs: list[str]) -> dict[str, bytes]:
    answer = _git(repo, "cat-file", "--batch", stdin="".join(f"{blob}\n" for blob in blobs).encode())
    contents, position = {}, 0
    for blob in blobs:  # <blob> blob <size>\n<content>\n
        end = answer.index(b"\n", position)
        size = int(answer[position:end].split(b" ")[2])
        contents[blob] = answer[end + 1:end + 1 + size]
        position = end + 1 + size + 1
    return contents


def export(repo: Path, commit: str, out: Path, store: Path) -> None:
    """Write packages/caramos-ota of a commit into the folder `out`. The contents lie once in `store`, on the same file
    system, and every tree links to them: sixty releases are little more than one."""
    entries = []
    try:
        _git(repo, "cat-file", "-e", f"{commit}^{{commit}}")
    except RuntimeError:
        raise RuntimeError(f"{repo}: commit {commit} is not in this clone (git fetch --unshallow --tags)") from None
    for line in _git(repo, "ls-tree", "-r", "-z", commit, "--", PACKAGE).decode().split("\0"):
        if line:
            about, name = line.split("\t", 1)
            mode, _, blob = about.split(" ")
            entries.append((store / f"{blob}-{mode}", blob, mode, out / Path(name).relative_to(PACKAGE)))
    if not entries:
        raise RuntimeError(f"{commit}: no {PACKAGE}")
    store.mkdir(parents=True, exist_ok=True)
    contents = _contents(repo, sorted({blob for kept, blob, _, _ in entries if not os.path.lexists(kept)}))
    for kept, blob, mode, target in entries:
        if not os.path.lexists(kept):
            if mode == "120000":
                kept.symlink_to(contents[blob].decode())
            else:
                kept.write_bytes(contents[blob])
                kept.chmod(0o755 if mode == "100755" else 0o644)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(kept, target, follow_symlinks=False)


def export_working_tree(repo: Path, out: Path) -> None:
    """Write packages/caramos-ota into the folder `out` as it lies in the checkout, changes that are in no commit
    included; not what git ignores. A tree with a number of CaramOS 2.x gets the one of the 1.x that it has merged: it is
    run on computers of 1.x, and what it writes there names the number."""
    names = _git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", PACKAGE).decode()
    for name in filter(None, names.split("\0")):
        source, target = repo / name, out / Path(name).relative_to(PACKAGE)
        if os.path.lexists(source):  # not one that is deleted and still in the index
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(source, target, follow_symlinks=False)
    changelog = out / "debian/changelog"
    text = changelog.read_text(encoding="utf-8")
    if (older := changelog_of_1x(text)) != text:
        changelog.write_text(older, encoding="utf-8")
        version = FIRST_LINE.match(older)["version"]
        for (name, line), number in ((TOOL_VERSION, version), (PRODUCT_VERSION, product_version(version))):
            file = out / name
            said = line.pattern.removeprefix("(?m)^").split(" = ")[0]
            now, times = line.subn(f'{said} = "{number}"', file.read_text(encoding="utf-8"))
            if times != 1:
                raise RuntimeError(f"{file.name}: not one line {said}")
            file.write_text(now, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="releases", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help=f"write {RELEASES.name}")
    args = parser.parse_args(argv)
    try:
        known = from_git(REPO)
        missing = not_merged(REPO, known)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"releases: {error}", file=sys.stderr)
        return 2
    if missing:
        print(f"releases: not in the history of HEAD, so not in the list: {', '.join(missing)}", file=sys.stderr)
    if args.write:
        RELEASES.write_text(as_text(known), encoding="utf-8")
    else:
        sys.stdout.write(as_text(known))
    return 0


if __name__ == "__main__":
    sys.exit(main())
