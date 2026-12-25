#!/usr/bin/env python3
"""adoption-tables: the two tables that decide on a 1.x machine whether a file or a setting is an old default of
CaramOS's, which may be replaced, or the person's own work, which stays (docs/caramos-1.7-packages/plan-phase-2b.md,
Task 8; README.md here).

  adoption_tables.py --write [--jobs N]   replay every seed of the pack, and write the tables and the forms
  adoption_tables.py --check [--jobs N]   the same into a temporary folder; exit 1 with a diff when a committed file differs
  adoption_tables.py --check-inputs       no Docker, seconds: exit 1 naming each migration, release or pack that is new
                                          or changed since the tables were written

It writes packages/caramos-desktop/data/known-checksums.tsv (S3), data/old-defaults.json (S4), data/adoption-inputs.json,
tools/build/adoption/forms/ and releases.json, which it brings up to date from git before the replay. Nothing in them
comes from an installed machine: only from the seeds of released ISOs and from the released migrations run over them.
Exit status: 0; 1 when a file differs or the replay found a path or a line that nobody explained; 2 when something did
not work.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for folder in (HERE.parent, HERE.parents[1] / "qa"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))  # python3 -I leaves the script's own directory out of sys.path

import file_owners  # noqa: E402
from adoption import iso_seed, observe, releases, replay, replay_inside, seed_pack  # noqa: E402

REPO = HERE.parents[2]
DATA = Path("packages/caramos-desktop/data")
CHECKSUMS = DATA / "known-checksums.tsv"
OLD_DEFAULTS = DATA / "old-defaults.json"
INPUTS = DATA / "adoption-inputs.json"
FORMS = Path("tools/build/adoption/forms")
RELEASES = Path("tools/build/adoption/releases.json")
HOLDERS = HERE / "holders.tsv"
ORIGINALS = HERE / "originals.tsv"
OTA = Path("packages/caramos-ota")
MIGRATIONS = OTA / "usr/lib/python3/dist-packages/caramos_ota_update/migrations"
DESKTOP = Path("packages/caramos-desktop")
GRUB_DEFAULTS = "/etc/default/grub"
PICTURES = (".png", ".jpg", ".jpeg", ".svg", ".gif", ".ico")
# What the desktop makes in an account from the defaults at a login, as the replay does (replay_inside.log_in): the
# applets' settings files, and Xfce's shortcuts. Such a value is CaramOS's only when Mint's own image does not have it
# for the same key, or a migration set it.
# (An account's `files` and `ini` never are: nothing but a migration makes one of them after the ISO.)
MADE_AT_LOGIN = (("spices",), ("xfconf", replay_inside.SHORTCUTS))
PARTS = ("dconf", "xfconf", "spices", "ini", "files")
# (File of an account, sha256) that CaramOS wrote once and that a switch in a settings window writes byte for byte:
# no old default, because following it would undo the person's choice. A copy of a package's file needs no entry here
# (Known.is_a_persons).
MADE_BY_A_CLICK = {
    # CopyQ's entry of the ISOs of 1.0.x. 20261014120000 switched it off in the accounts, and "Autostart" in CopyQ's own
    # preferences switches that one on again with these bytes (tried with CopyQ 7.1.0; from nothing it writes others).
    (".config/autostart/copyq.desktop", "6ea4bec2704ab3bf9acfbc3b58b836634ced2df69c1d810e3d9f63b0b8ca33e3"),
}
NO_ORIGINAL = "no original here"
CHECKSUM_ONLY = "checksum only"
CHECKSUMS_HEADER = """\
# Every content that CaramOS is known to have written to a file outside a package: ISOs and migrations before 1.7.0.
# <target path> TAB <sha256 of the content, or of a symlink's target text> TAB <sources: iso:<release>-<edition>, ota:<release>>
# Sorted by path, then checksum. Written by tools/build/adoption/, never by hand. It says "CaramOS wrote this", never
# "this may be deleted": see leftovers/README.
# ota:<version>+ is the caramos-ota of the branch the table was written on, after the release <version>.
"""
INDEX_HEADER = """\
# Every form of another package's file that the replay found (tools/build/adoption/adoption_tables.py; README.md here).
# <target path> TAB <owner> TAB <sha256 of the form> TAB <sources> TAB <the diff from the owner's file, or one of these>
# "no original here": the pack of seeds has no copy of the file that dpkg records for that owner, so there is no diff.
# "checksum only": nothing in this repository keeps the text of this form (../checksum-only.tsv).
"""


class TableError(RuntimeError):
    """A replay holds something that no table may take in, or that the generator cannot decide about."""


# --- reading the replays --------------------------------------------------------------------------------------------


def _results(observations: Iterable[Path]) -> list[dict[str, Any]]:
    return [json.loads(Path(each).read_text(encoding="utf-8")) for each in sorted(observations)]


def _is_mint(seed: seed_pack.Seed) -> bool:
    return seed.release.startswith("mint")


def branch_label(repo: Path = REPO) -> str:
    """How the sources name the caramos-ota of this checkout: the newest version of 1.x in its changelog, and a +."""
    first = releases.changelog_of_1x((repo / OTA / "debian/changelog").read_text(encoding="utf-8")).partition("\n")[0]
    found = re.match(r"^\S+ \(([^)]+)\)", first)
    if not found:
        raise TableError(f"{OTA}/debian/changelog: no version in its first line")
    return f"{releases.product_version(found[1])}+"


def _source(seed: seed_pack.Seed, state: dict[str, Any], branch: str) -> str:
    if not state["release"]:
        return f"iso:{seed.key}"
    return f"ota:{branch if state['release'] == replay.BRANCH else state['release']}"


def _source_key(source: str) -> tuple[Any, ...]:
    kind, _, name = source.partition(":")
    numbers = tuple(int(each) for each in re.findall(r"\d+", name.split("-")[0]))
    return kind != "iso", numbers, name.endswith("+"), name


def _covered(path: str, folders: Collection[str]) -> bool:
    return any(path == each.rstrip("/") or path.startswith(each.rstrip("/") + "/") for each in folders)


def _contents(seed: seed_pack.Seed, state: dict[str, Any], leftovers: Collection[str]) -> Iterator[tuple[str, str]]:
    """(path, sha256) of every content of a state that a table may take in: what the listed files held then, and what a
    migration of that update wrote there and the next one replaced. Not what a migration took away, nor what it made
    from a stand-in, whose checksum would be nobody's."""
    yield from state["system"].items()
    for path, changed in state["changed"].items():
        if changed["as"] in ("takeover", "form") or _covered(path, leftovers):
            for content in changed["by"].values():
                if content not in (None, replay_inside.MADE_FROM_A_STAND_IN):
                    yield path, content


def read_originals(file: Path) -> dict[str, str]:
    """originals.tsv: sha256 -> md5 of a package's file that may not be passed on, both read in an ISO."""
    found = {}
    for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        if not (columns := re.fullmatch(r"/[^\t]+\t([0-9a-f]{64})\t([0-9a-f]{32})\t[^\t]*\S", line)):
            raise ValueError(f"{file.name}, line {number}: not <path>TAB<sha256>TAB<md5>TAB<reason>: {line}")
        found[columns[1]] = columns[2]
    return found


class Known:
    """What the generator knows about contents: their bytes, where the pack, a replay or a release has them."""

    def __init__(self, seeds: Mapping[str, seed_pack.Seed], blobs: Mapping[str, bytes] | None,
                 trees: Mapping[str, bytes] | None) -> None:
        self.seeds, self.blobs, self.trees = seeds, blobs or {}, trees or {}
        self.checksum_only = seed_pack.read_checksum_only(seed_pack.CHECKSUM_ONLY)
        self.originals = read_originals(ORIGINALS)
        self.indexed = {entry["sha256"] for seed in seeds.values() for entry in seed.files.values()}
        # A link's content is its target text (S3); a link in a release's tree is a blob of that text already.
        self.indexed |= {hashlib.sha256(os.fsencode(target)).hexdigest() for seed in seeds.values()
                         for target in seed.links.values()}
        self.mint_links = {(path, hashlib.sha256(os.fsencode(target)).hexdigest()) for seed in seeds.values()
                           if _is_mint(seed) for path, target in seed.links.items()}
        # Content of a file of a package that is not CaramOS's -> the md5 that dpkg records for it.
        self.packaged: dict[str, set[str]] = {}
        for seed in seeds.values():
            for entry in seed.files.values():
                if entry["owner"] and entry["recorded_md5"] and "caramos" not in entry["owner"]:
                    self.packaged.setdefault(entry["sha256"], set()).add(entry["recorded_md5"])
        self.stand_ins = {hashlib.sha256(f"{seed_pack.STAND_IN}{entry['sha256']}\n".encode()).hexdigest()
                          for seed in seeds.values() for entry in seed.files.values()}

    def text(self, sha: str, result: dict[str, Any], path: str) -> bytes | None:
        if sha in self.blobs:
            return self.blobs[sha]
        if sha in self.trees:
            return self.trees[sha]
        text = result["texts"].get(path, {}).get(sha)
        return None if text is None else text.encode("utf-8", "surrogateescape")

    def refuse_stand_in(self, path: str, sha: str) -> None:
        if sha in self.stand_ins:
            raise TableError(f"{path}: {sha} is the checksum of a stand-in of the pack, not of a content")

    def is_original(self, seed: seed_pack.Seed, path: str, sha: str, result: dict[str, Any]) -> bool:
        """Whether a content is the one that dpkg records for the package that owns the path, or a link the one that
        Mint's image has there: dpkg records no content of a link."""
        if (path, sha) in self.mint_links:
            return True
        entry = seed.files.get(path) or {}
        if not entry.get("owner") or not entry.get("recorded_md5") or sha in self.checksum_only:
            return False
        text = self.text(sha, result, path)
        if text is not None:
            return hashlib.md5(text, usedforsecurity=False).hexdigest() == entry["recorded_md5"]
        if sha in self.originals:
            return self.originals[sha] == entry["recorded_md5"]
        # A picture of Mint's, which the pack keeps no copy of: Mint's own image has it under the same record.
        for other in self.seeds.values():
            found = other.files.get(path) or {}
            if _is_mint(other) and other.edition == seed.edition and found.get("sha256") == sha \
                    and found.get("recorded_md5") == entry["recorded_md5"]:
                return True
        raise TableError(f"{path}: cannot tell whether {sha} is what dpkg records for {entry['owner']}: no copy of it "
                         "in the pack, in a replay or in a release, and Mint's image does not have it")

    def is_a_persons(self, path: str, sha: str) -> bool:
        """Whether a person's click makes this file of an account byte for byte: MADE_BY_A_CLICK, or a copy of a file that
        a package of Mint's or of somebody else brought, wherever that lies, as "Add to desktop" makes one of a launcher."""
        if (path, sha) in MADE_BY_A_CLICK:
            return True
        if sha not in self.packaged or sha in self.checksum_only:
            return False
        content = self.blobs.get(sha, self.trees.get(sha))
        if content is None and sha not in self.originals:
            raise TableError(f"~/{path}: cannot tell whether {sha} is a package's own file: no copy of it in the pack or in "
                             f"a release, and no row in {ORIGINALS.name}")
        md5 = self.originals[sha] if content is None else hashlib.md5(content, usedforsecurity=False).hexdigest()
        return md5 in self.packaged[sha]

    def refuse_unknown_picture(self, path: str, sha: str) -> None:
        if path.lower().endswith(PICTURES) and sha not in self.indexed and sha not in self.trees:
            raise TableError(f"{path}: the picture {sha} is in no seed's index and in no release")


def _caramos_results(observations: Iterable[Path], seeds: Mapping[str, seed_pack.Seed]) -> Iterator[
        tuple[dict[str, Any], seed_pack.Seed]]:
    for result in _results(observations):
        if result["seed"] not in seeds:
            raise TableError(f"a replay of {result['seed']}, which the pack does not have")
        if not _is_mint(seeds[result["seed"]]):
            yield result, seeds[result["seed"]]


# --- S3 ---------------------------------------------------------------------------------------------------------


def checksum_rows(observations: Iterable[Path], seeds: Mapping[str, seed_pack.Seed], known: Known, *,
                  branch: str, leftovers: Collection[str] = ()) -> dict[tuple[str, str], set[str]]:
    """(path, sha256) -> sources, of every content CaramOS wrote that dpkg does not record."""
    rows: dict[tuple[str, str], set[str]] = {}
    for result, seed in _caramos_results(observations, seeds):
        for state in result["states"]:
            source = _source(seed, state, branch)
            for path, sha in _contents(seed, state, leftovers):
                known.refuse_stand_in(path, sha)
                if known.is_original(seed, path, sha, result):
                    continue
                known.refuse_unknown_picture(path, sha)
                rows.setdefault((path, sha), set()).add(source)
    return rows


def checksums_text(rows: Mapping[tuple[str, str], Collection[str]]) -> str:
    lines = [f"{path}\t{sha}\t{','.join(sorted(sources, key=_source_key))}\n" for (path, sha), sources in sorted(
        rows.items(), key=lambda item: (item[0][0].encode(), item[0][1]))]
    return CHECKSUMS_HEADER + "".join(lines)


# --- S4 ---------------------------------------------------------------------------------------------------------


def _leaves(value: Mapping[str, Any], keys: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], list[Any]]]:
    for name, below in value.items():
        if isinstance(below, Mapping):
            yield from _leaves(below, (*keys, name))
        else:
            yield (*keys, name), below


def _leaf(value: Mapping[str, Any], keys: tuple[str, ...]) -> list[Any]:
    for name in keys:
        value = value.get(name, {}) if isinstance(value, Mapping) else {}
    return value if isinstance(value, list) else []


def _put(into: dict[str, Any], keys: tuple[str, ...], value: Any) -> None:
    for name in keys[:-1]:
        into = into.setdefault(name, {})
    into.setdefault(keys[-1], [])
    if value not in into[keys[-1]]:
        into[keys[-1]].append(value)


def _mint_settings(seeds: Mapping[str, seed_pack.Seed], results: list[dict[str, Any]]) -> dict[str, Any]:
    """Every value that Mint's images have, in their accounts or their systems, of both editions together. S4 names no
    edition, and one edition's CaramOS has settings that only the other's Mint shows to be Mint's own: Mint's Xfce image
    has no Nemo and no Cinnamon."""
    looks = {seeds[result["seed"]].edition: result for result in results if _is_mint(seeds[result["seed"]])}
    for edition in ("cinnamon", "xfce"):
        if edition not in looks:
            raise TableError(f"no replay of a Mint seed of the {edition} edition: without it Mint's own defaults would "
                             "count as CaramOS's")
    return observe.merged(*(state["settings"][part] for result in results if _is_mint(seeds[result["seed"]])
                            for state in result["states"] for part in ("account", "system")))


def skeleton(repo: Path, release: str) -> set[str]:
    """What the build of an ISO wrote into /etc/skel, by its names in an account: the files of the overlays at the
    release's tag, and every path there that a hook names."""
    tag, found = f"v{release}", set()
    if subprocess.run(["git", "-C", str(repo), "rev-parse", "--quiet", "--verify", f"{tag}^{{commit}}"],
                      capture_output=True).returncode:
        raise TableError(f"no tag {tag}: without it nobody knows what the build of that ISO wrote into /etc/skel")
    overlays = [f"config/includes.chroot{edition}/etc/skel/" for edition in ("", ".xfce")]
    listing = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "-z", "--name-only", tag, "--", *overlays],
                             capture_output=True, check=True).stdout.decode()
    for name in filter(None, listing.split("\0")):
        found.add(name.partition("/etc/skel/")[2])
    hooks = subprocess.run(["git", "-C", str(repo), "grep", "-h", "-I", "-F", "/etc/skel/", tag, "--", "config/hooks"],
                           capture_output=True, text=True)
    if hooks.returncode > 1:  # 1: no line has it
        raise TableError(f"git grep in the hooks of {tag}: {hooks.stderr.strip()}")
    for line in hooks.stdout.splitlines():
        if not line.lstrip().startswith("#"):
            found |= set(re.findall(r"/etc/skel/([^\s\"';|&)$`]+)", line))
    return found


def old_defaults(observations: Iterable[Path], seeds: Mapping[str, seed_pack.Seed], known: Known,
                 skeletons: Mapping[str, Collection[str]]) -> dict[str, Any]:
    """S4: every value that CaramOS set, never one that is only Mint's own (_mint_settings). A system's value counts when
    Mint does not have it. So does an account's; one that Mint has too counts only when CaramOS wrote it: in dconf and
    xfconf every value of an account; what the desktop made from the defaults at a login (MADE_AT_LOGIN), when a
    migration changed it (the state before had the key with another value); a file, and the values in it, when a
    migration wrote it or the build of the ISO did (`skeletons`: seed -> the names of those files). A file that a
    person's click makes byte for byte is in no case one (Known.is_a_persons)."""
    results = _results(observations)
    values: dict[str, Any] = {part: {} for part in PARTS}
    mint: dict[str, Any] | None = None
    for result in results:
        seed = seeds[result["seed"]]
        if _is_mint(seed):
            continue
        mint = _mint_settings(seeds, results) if mint is None else mint
        written = skeletons.get(seed.key, ())
        before: dict[str, Any] | None = None
        for state in result["states"]:
            account, system = state["settings"]["account"], state["settings"]["system"]
            for keys, found in _leaves(account):
                made_at_login = any(keys[:len(start)] == start for start in MADE_AT_LOGIN)
                for value in found:
                    if keys[0] == "files":
                        known.refuse_stand_in(f"~/{keys[1]}", value)
                    earlier = _leaf(before, keys) if before is not None else []
                    if keys[0] in ("files", "ini"):
                        by_caramos = keys[1] in written or (before is not None and value not in earlier)
                    else:
                        # A key of these parts that only now appears is a file the desktop made at this login.
                        by_caramos = not made_at_login or (bool(earlier) and value not in earlier)
                    if (by_caramos or value not in _leaf(mint, keys)) and not (
                            keys[0] == "files" and known.is_a_persons(keys[1], value)):
                        _put(values, keys, value)
            for keys, found in _leaves(system):
                for value in found:
                    if value not in _leaf(mint, keys):
                        _put(values, keys, value)
            before = account
    return {"schema": 1, **{part: observe.merged(values[part]) for part in PARTS}}


def old_defaults_text(table: Mapping[str, Any]) -> str:
    parts = [f'"schema": {json.dumps(table["schema"])}'] + [
        f"{json.dumps(part)}: {json.dumps(table[part], ensure_ascii=False, indent=1, sort_keys=True)}" for part in PARTS]
    return "{" + ",\n ".join(parts) + "}\n"


def build_tables(observations: list[Path], seeds: Mapping[str, seed_pack.Seed], *,
                 blobs: Mapping[str, bytes] | None = None, trees: Mapping[str, bytes] | None = None,
                 branch: str = "branch+", leftovers: Collection[str] = (),
                 skeletons: Mapping[str, Collection[str]] | None = None) -> tuple[str, dict[str, Any]]:
    """S3 as text and S4 from the union of all states of the replays. `blobs`: the contents of the pack; `trees`: those
    of the releases' trees, both by sha256. `leftovers`: the paths of data/leftovers/. `skeletons`: seed -> what the
    build of its ISO wrote into the accounts' skeleton."""
    known = Known(seeds, blobs, trees)
    rows = checksum_rows(observations, seeds, known, branch=branch, leftovers=leftovers)
    return checksums_text(rows), old_defaults(observations, seeds, known, skeletons or {})


# --- forms ------------------------------------------------------------------------------------------------------


def form_name(path: str, sha: str) -> str:
    """Where the diff of a form lies below forms/."""
    return f"{path.lstrip('/').replace('/', '__')}/{sha[:8]}.patch"


def _diff(path: str, original: bytes, form: bytes) -> str:
    """A unified diff from the owner's file to the form, as `diff -u` writes it: `patch -R` on the form gives the owner's
    file back, also where a file does not end with a newline."""
    with tempfile.TemporaryDirectory(prefix="form-") as folder:
        old, new = Path(folder, "old"), Path(folder, "new")
        old.write_bytes(original)
        new.write_bytes(form)
        result = subprocess.run(["diff", "-u", "--label", f"a{path}", "--label", f"b{path}", str(old), str(new)],
                                capture_output=True, env={"LC_ALL": "C", "PATH": os.environ.get("PATH", "/usr/bin")})
    if result.returncode != 1:
        raise TableError(f"diff of {path}: exit {result.returncode}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout.decode("utf-8", "surrogateescape")


def read_holders(file: Path) -> dict[str, tuple[str, str]]:
    """holders.tsv: package -> (copyright, source)."""
    holders = {}
    for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip() and not line.startswith("#"):
            columns = line.split("\t")
            if len(columns) != 3 or not all(column.strip() for column in columns) or columns[0] in holders:
                raise TableError(f"{file.name}, line {number}: not <package>TAB<copyright>TAB<source>, or a package a "
                                 f"second time: {line}")
            holders[columns[0]] = (columns[1], columns[2])
    return holders


def build_forms(observations: list[Path], seeds: Mapping[str, seed_pack.Seed], *,
                blobs: Mapping[str, bytes] | None = None, trees: Mapping[str, bytes] | None = None,
                branch: str = "branch+", leftovers: Collection[str] = ()) -> dict[str, str]:
    """File below forms/ -> its text: every form of another package's file, as a diff from the file that dpkg records,
    when the pack holds that file; index.tsv; README.md, with whose files they are and under which licence."""
    known = Known(seeds, blobs, trees)
    licences = seed_pack.read_licences(seed_pack.LICENCES)
    forms: dict[tuple[str, str], dict[str, Any]] = {}
    for result, seed in _caramos_results(observations, seeds):
        for state in result["states"]:
            for path, sha in _contents(seed, state, leftovers):
                entry = seed.files.get(path) or {}
                if not entry.get("owner") or known.is_original(seed, path, sha, result):
                    continue
                form = forms.setdefault((path, sha), {"owners": set(), "sources": set(), "md5": set(), "text": None})
                form["owners"].add(entry["owner"])
                form["md5"].add(entry["recorded_md5"])
                form["sources"].add(_source(seed, state, branch))
                form["text"] = form["text"] or known.text(sha, result, path)
    files, index, owners = {}, [], {}
    for (path, sha), form in sorted(forms.items(), key=lambda item: (item[0][0].encode(), item[0][1])):
        owner = "|".join(sorted(form["owners"]))
        originals = sorted((key, other.files[path]["sha256"]) for key, other in seeds.items() if path in other.files
                           and other.files[path]["sha256"] in known.blobs and hashlib.md5(
                               known.blobs[other.files[path]["sha256"]], usedforsecurity=False).hexdigest() in form["md5"])
        name = CHECKSUM_ONLY if sha in known.checksum_only else NO_ORIGINAL
        if originals and name != CHECKSUM_ONLY:
            licence = seed_pack.licence(path, sorted(form["owners"])[0], licences)
            if licence in (None, "-"):
                raise TableError(f"{path}: the pack holds the file of {owner}, but licences.tsv names no licence")
            if form["text"] is None:
                raise TableError(f"{path}: the pack holds the file of {owner}, but no copy of the form {sha}")
            name = form_name(path, sha)
            files[name] = _diff(path, known.blobs[originals[0][1]], form["text"])
            owners.setdefault(owner, (licence, set()))[1].add(path)
        sources = ",".join(sorted(form["sources"], key=_source_key))
        index.append(f"{path}\t{owner}\t{sha}\t{sources}\t{name}\n")
    files["index.tsv"] = INDEX_HEADER + "".join(index)
    files["README.md"] = _forms_readme(owners)
    return files


def _forms_readme(owners: Mapping[str, tuple[str, set[str]]]) -> str:
    holders = read_holders(HOLDERS)
    if missing := sorted({name for owner in owners for name in owner.split("|")} - set(holders)):
        raise TableError(f"{HOLDERS.name} does not say whose the files are of {', '.join(missing)}")
    lines = [
        "# forms: older forms of other packages' files\n",
        "\n",
        "Written by `../adoption_tables.py --write`, never by hand. Each `<target path with / as __>/<first 8 digits of",
        " the sha256>.patch`\nis a diff from the file that dpkg records for its package to a form of it that CaramOS 1.x",
        " wrote on machines\n(an ISO or a migration; `index.tsv` has its sources). `patch -R` on that form gives the",
        " package's file back.\n2d copies the ones its patches need as `<file name>.1x-<id>.patch`.\n",
        "\n",
        "**Whose files they are.** Each diff holds lines of the package's own file, which the pack of seeds keeps",
        " under the\nlicence that `../licences.tsv` names for that package. The copyright below is that of",
        " `../holders.tsv`, taken from the\npackage's own copyright file. A diff is written only where the pack holds that",
        " file; for every other form `index.tsv`\nsays `no original here`. It says `checksum only` where nothing in this",
        " repository keeps the text of a form\n(`../checksum-only.tsv`).\n",
        "\n",
        "| Package | Copyright | Licence | Source | Files |\n",
        "|---|---|---|---|---|\n",
    ]
    for owner, (licence, paths) in sorted(owners.items()):
        copyright, source = (" / ".join(dict.fromkeys(holders[name][column] for name in owner.split("|")))
                             for column in (0, 1))
        lines.append(f"| {owner} | {copyright} | {licence} | {source} | {', '.join(f'`{path}`' for path in sorted(paths))} |\n")
    return "".join(lines)


# --- inputs -----------------------------------------------------------------------------------------------------


def migration_sums(folder: Path) -> dict[str, str]:
    """Migration id -> sha256 over the files of its folder, byte code left out."""
    sums = {}
    for migration in sorted(each for each in folder.iterdir() if each.is_dir() and each.name != "__pycache__"):
        files = sorted(each for each in migration.rglob("*") if each.is_file() and "__pycache__" not in each.parts)
        listing = "".join(f"{file.relative_to(migration).as_posix()}\0{hashlib.sha256(file.read_bytes()).hexdigest()}\n"
                          for file in files)
        sums[migration.name] = hashlib.sha256(listing.encode()).hexdigest()
    return sums


def inputs(repo: Path, pack: Path, known: list[releases.Release]) -> dict[str, Any]:
    seeds = seed_pack.load(pack)
    return {
        "schema": 1,
        "seeds_sha256": hashlib.sha256(pack.read_bytes()).hexdigest(),
        "seeds": [{"release": seed.release, "edition": seed.edition, "iso_bytes": seed.iso_bytes, "source": seed.source}
                  for _, seed in sorted(seeds.items())],
        "branch": branch_label(repo),
        "releases": [release._asdict() for release in known],
        "migrations": migration_sums(repo / MIGRATIONS),
    }


def inputs_text(value: Mapping[str, Any]) -> str:
    lines = [f'"schema": {value["schema"]}', f'"seeds_sha256": {json.dumps(value["seeds_sha256"])}',
             '"seeds": [\n  ' + ",\n  ".join(json.dumps(seed) for seed in value["seeds"]) + "]",
             f'"branch": {json.dumps(value["branch"])}',
             '"releases": [\n  ' + ",\n  ".join(json.dumps(each) for each in value["releases"]) + "]",
             '"migrations": {\n  ' + ",\n  ".join(f"{json.dumps(name)}: {json.dumps(sha)}"
                                                 for name, sha in value["migrations"].items()) + "}"]
    return "{" + ",\n ".join(lines) + "}\n"


def stale_inputs(written: Mapping[str, Any], now: Mapping[str, Any]) -> list[str]:
    """What is new or changed since the tables were written, one line each."""
    found = []
    if written.get("seeds_sha256") != now["seeds_sha256"]:
        found.append(f"the pack of seeds changed: {iso_seed.PACK.name}")
    if written.get("branch") != now["branch"]:
        found.append(f"new number of caramos-ota: {now['branch']}, the tables have {written.get('branch')}")
    old, new = written.get("migrations", {}), now["migrations"]
    found += [f"new migration: {name}" for name in new if name not in old]
    found += [f"changed migration: {name}" for name in new if name in old and old[name] != new[name]]
    found += [f"migration gone: {name}" for name in old if name not in new]
    before, after = {}, {}  # version -> its commits: an untagged one can have two
    for commits, listed in ((before, written.get("releases", [])), (after, now["releases"])):
        for each in listed:
            commits.setdefault(each["version"], []).append(each["commit"])
    found += [f"new release: {version}" for version in after if version not in before]
    found += [f"changed release: {version}" for version in after if version in before and before[version] != after[version]]
    found += [f"release gone: {version}" for version in before if version not in after]
    return found


# --- leftovers ----------------------------------------------------------------------------------------------------


def read_leftovers(folder: Path) -> list[str]:
    return [path for file in sorted(folder.glob("*.txt")) for path in file_owners.read_paths(file)]


def declared_paths(package: Path) -> set[str]:
    """Every absolute path that a line of debian/*.d/ names, also behind $DPKG_ROOT in a script fragment."""
    found = set()
    pattern = re.compile(r"(?:^|[\s\"'=:(]|\$\{?DPKG_ROOT\}?)(/[^\s\"';|&)$`]+)")
    for file in sorted((package / "debian").glob("*.d/*")):
        if file.is_file():
            for line in file.read_text(encoding="utf-8").splitlines():
                if not line.lstrip().startswith("#"):
                    found |= {path.rstrip("/") for path in pattern.findall(line)}
    return found


def shipped_paths(package: Path) -> dict[str, set[str]]:
    """Binary -> the target paths it ships (payload/<binary>/)."""
    shipped = {}
    for folder in sorted((package / "payload").glob("*")):
        if folder.is_dir():
            shipped[folder.name] = {f"/{path.relative_to(folder).as_posix()}" for path in folder.rglob("*")
                                    if path.is_file() or path.is_symlink()}
    return shipped


def leftover_mistakes(leftovers: Iterable[str], table: Collection[str], *, declared: Collection[str],
                      installed: Collection[str], shipped: Mapping[str, Collection[str]],
                      editions: Mapping[str, str]) -> list[str]:
    """Why a path of data/leftovers/ is not safe to delete, one line each. A path without a row is a gap of the
    generator, to be closed there: never a reason to take the path out of its list."""
    both = {binary for binary, which in editions.items() if len(which.split()) > 1}
    mistakes = []
    for path in leftovers:
        bare = path.rstrip("/")
        if not path.endswith("/") and path not in table:
            mistakes.append(f"{path}: no row in {CHECKSUMS.name}; the generator misses this content")
        if bare == GRUB_DEFAULTS:
            mistakes.append(f"{path}: the boot settings of the machine, which must stay")
        if bare in declared:
            mistakes.append(f"{path}: named in debian/*.d/")
        if bare in installed:
            mistakes.append(f"{path}: caramos-ota ships it")
        for binary in sorted(both):
            if bare in shipped.get(binary, ()):
                mistakes.append(f"{path}: {binary} ships it, and both editions install that")
    return mistakes


def committed_leftover_mistakes(repo: Path = REPO) -> list[str]:
    sys.path.insert(0, str(repo / DESKTOP / "tools"))
    try:
        import maintscripts
    finally:
        sys.path.remove(str(repo / DESKTOP / "tools"))
    table = {line.split("\t")[0] for line in (repo / CHECKSUMS).read_text(encoding="utf-8").splitlines()
             if line and not line.startswith("#")}
    return leftover_mistakes(
        read_leftovers(repo / DATA / "leftovers"), table, declared=declared_paths(repo / DESKTOP),
        installed=set(replay_inside.package_files(repo / OTA)), shipped=shipped_paths(repo / DESKTOP),
        editions=maintscripts.EDITIONS)


# --- the command --------------------------------------------------------------------------------------------------


def release_contents(repo: Path, commits: Iterable[str]) -> dict[str, bytes]:
    """sha256 -> content of every file of packages/caramos-ota in these commits."""
    blobs: set[str] = set()
    for commit in commits:
        listing = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "-z", commit, "--", str(OTA)],
                                 capture_output=True, check=True).stdout.decode()
        blobs |= {entry.split()[2] for entry in filter(None, listing.split("\0")) if entry.split()[1] == "blob"}
    if not blobs:
        return {}
    answer = subprocess.run(["git", "-C", str(repo), "cat-file", "--batch"], input="".join(
        f"{blob}\n" for blob in sorted(blobs)).encode(), capture_output=True, check=True).stdout
    contents, position = {}, 0
    for _ in sorted(blobs):  # <blob> blob <size>\n<content>\n
        end = answer.index(b"\n", position)
        size = int(answer[position:end].split()[2])
        content = answer[end + 1:end + 1 + size]
        contents[hashlib.sha256(content).hexdigest()] = content
        position = end + 1 + size + 1
    return contents


def _head_contents(repo: Path) -> dict[str, bytes]:
    """sha256 -> content of the files of packages/caramos-ota as they lie in the checkout."""
    contents = {}
    for file in (repo / OTA).rglob("*"):
        if file.is_file() and not file.is_symlink() and "__pycache__" not in file.parts:
            content = file.read_bytes()
            contents[hashlib.sha256(content).hexdigest()] = content
    return contents


def generate(*, jobs: int = 1, repo: Path = REPO, pack: Path = iso_seed.PACK) -> dict[str, str] | list[str]:
    """Repository path -> text of every file the tables consist of; or what the replay found that nobody explained."""
    known_releases = releases.from_git(repo)
    with tempfile.TemporaryDirectory(prefix="adoption-tables-") as folder:
        found = []
        with _printed_to(found):
            status = replay.replay([], None, Path(folder), pack=pack, jobs=jobs, repo=repo, known=known_releases)
        if status:
            return found
        observations = sorted(Path(folder).glob("*.json"))
        seeds, blobs = seed_pack._read(pack)  # noqa: SLF001 (the contents, not only the index)
        trees = release_contents(repo, sorted({each.commit for each in known_releases})) | _head_contents(repo)
        leftovers = read_leftovers(repo / DATA / "leftovers")
        options = {"blobs": blobs, "trees": trees, "branch": branch_label(repo), "leftovers": leftovers}
        skeletons = {key: skeleton(repo, seeds[key].release) for key in
                     {json.loads(each.read_text(encoding="utf-8"))["seed"] for each in observations}
                     if not _is_mint(seeds[key])}
        checksums, defaults = build_tables(observations, seeds, skeletons=skeletons, **options)
        forms = build_forms(observations, seeds, **options)
    files = {str(CHECKSUMS): checksums, str(OLD_DEFAULTS): old_defaults_text(defaults),
             str(INPUTS): inputs_text(inputs(repo, pack, known_releases)),
             str(RELEASES): releases.as_text(known_releases)}
    files |= {str(FORMS / name): text for name, text in forms.items()}
    return files


class _printed_to:
    """Collect what the replay prints on the standard output: the paths and lines nobody explained."""

    def __init__(self, lines: list[str]) -> None:
        self.lines = lines

    def __enter__(self) -> None:
        self.before, sys.stdout = sys.stdout, self

    def write(self, text: str) -> None:
        self.lines += [line for line in text.splitlines() if line]
        self.before.write(text)

    def flush(self) -> None:
        self.before.flush()

    def __exit__(self, *exception: object) -> None:
        sys.stdout = self.before


def committed(repo: Path = REPO) -> dict[str, str]:
    """The same files as they are in the checkout."""
    files = {}
    for name in (CHECKSUMS, OLD_DEFAULTS, INPUTS, RELEASES):
        if (repo / name).is_file():
            files[str(name)] = (repo / name).read_text(encoding="utf-8")
    for file in sorted((repo / FORMS).rglob("*")) if (repo / FORMS).is_dir() else ():
        if file.is_file():
            files[str(file.relative_to(repo))] = file.read_text(encoding="utf-8", errors="surrogateescape")
    return files


def differences(generated: Mapping[str, str], present: Mapping[str, str], *, limit: int = 200) -> list[str]:
    """A unified diff of each file that differs, and the names of files that are missing or left over."""
    import difflib

    lines = []
    for name in sorted(set(generated) | set(present)):
        if name not in present:
            lines.append(f"missing: {name}")
        elif name not in generated:
            lines.append(f"left over: {name}")
        if generated.get(name) != present.get(name):
            diff = list(difflib.unified_diff(present.get(name, "").splitlines(), generated.get(name, "").splitlines(),
                                             f"committed/{name}", f"generated/{name}", lineterm="", n=1))
            lines += diff[:limit] + ([f"... {len(diff) - limit} more lines"] if len(diff) > limit else [])
    return lines


def write(files: Mapping[str, str], repo: Path = REPO) -> None:
    """Put the generated files in place; forms that are no longer found go."""
    for name in committed(repo):
        if name.startswith(f"{FORMS}/") and name not in files:
            (repo / name).unlink()
    for folder in sorted((repo / FORMS).glob("*"), reverse=True) if (repo / FORMS).is_dir() else ():
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    for name, text in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", errors="surrogateescape")


def check_inputs(repo: Path = REPO, pack: Path = iso_seed.PACK) -> list[str]:
    written = json.loads((repo / INPUTS).read_text(encoding="utf-8")) if (repo / INPUTS).is_file() else {}
    # Only the tags that HEAD has: a release on main turns no other pull request red.
    return stale_inputs(written, inputs(repo, pack, releases.from_git(repo)))


def _stopped_by(number: int, frame: object) -> None:
    raise SystemExit(128 + number)


def main(argv: list[str] | None = None) -> int:
    import signal

    parser = argparse.ArgumentParser(prog="adoption-tables", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--write", action="store_true")
    action.add_argument("--check", action="store_true")
    action.add_argument("--check-inputs", action="store_true")
    parser.add_argument("--jobs", type=int, default=1, metavar="N", help="replays at a time")
    args = parser.parse_args(argv)
    before = {number: signal.signal(number, _stopped_by) for number in (signal.SIGINT, signal.SIGTERM)}
    try:
        if args.check_inputs:
            stale = check_inputs(REPO, iso_seed.PACK)
            for line in stale:
                print(f"{line}: run tools/build/adoption/adoption_tables.py --write")
            return 1 if stale else 0
        files = generate(jobs=args.jobs, repo=REPO, pack=iso_seed.PACK)
        if isinstance(files, list):
            print("adoption-tables: the replay found what nobody explained; nothing was written", file=sys.stderr)
            return 1
        if args.write:
            write(files, REPO)
            print(f"adoption-tables: wrote {len(files)} files", file=sys.stderr)
            return 0
        found = differences(files, committed(REPO))
        for line in found:
            print(line)
        if found:
            print("adoption-tables: the committed tables are not what the replay gives; run --write", file=sys.stderr)
        return 1 if found else 0
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"adoption-tables: {error}", file=sys.stderr)
        return 2
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


if __name__ == "__main__":
    sys.exit(main())
