"""What the two coverage tests share (test_coverage_2c.py and test_coverage_2d.py): the tables of the plans, the lists
they are compared with, the built packages, and the lists of accepted golden differences.

Row syntax of a table: `{a,b}` stands for either (nested and empty alternatives too), `*` for anything within one folder
level, `[1-5]` for one character of the range, `/**` at the end for a folder and everything below it. A task that ends
in `+` marks a path that research/takeover-paths.txt lacks.
"""

from __future__ import annotations

import fnmatch
import hashlib
import io
import re
import subprocess
import sys
import tarfile
from collections.abc import Iterable, Iterator
from pathlib import Path
from types import ModuleType

from fakepkg import SERIES

PACKAGE_DIR = Path(__file__).resolve().parents[1]
REPO = PACKAGE_DIR.parents[1]
DOCS = REPO / "docs/caramos-1.7-packages"
TAKEOVER = DOCS / "research/takeover-paths.txt"
LEFTOVERS = PACKAGE_DIR / "data/leftovers"
CHECKSUMS = PACKAGE_DIR / "data/known-checksums.tsv"
QA_TOOLS = REPO / "tools/qa"

# The paths of takeover-paths.txt that are 2d's (Cinnamon and Xfce); the rest are 2c's (both editions). The same text as
# `AREA` in plan-phase-2d.md: test_coverage_2d.py compares them.
AREA_2D = (
    r"^/etc/(X11/Xsession\.d/61|dconf/db/local\.d/(01|02|03|90)|skel/\.(config/(autostart|cinnamon)|local/share/locale)"
    r"|xdg/(autostart/caramos-theme|caramos-xfce|xdg-cinnamon|xfce4))|^/usr/(bin/caramos-theme-apply"
    r"|lib/linuxmint/mintreport|local/share/applications/thunar|share/(cinnamon|gnome-background-properties|gvfs"
    r"|linuxmint/mintreport|nemo/actions/change-background|xfce4))"
)
ISO_1_5_4 = {"iso:1.5.4-cinnamon", "iso:1.5.4-xfce"}
# The old side of the golden comparison: the last ISOs before 1.7.0.
OLD_ISOS = ISO_1_5_4 | {"iso:1.6.0-cinnamon", "iso:1.6.0-xfce"}


def expand(pattern: str) -> list[str]:
    """Every text that a pattern with {a,b} stands for, nested braces too; `/**` stays as it is."""
    start = pattern.find("{")
    if start < 0:
        return [pattern]
    depth, parts, begin = 0, [], start + 1
    for at in range(start, len(pattern)):
        char = pattern[at]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                parts.append(pattern[begin:at])
                end = at
                break
        elif char == "," and depth == 1:
            parts.append(pattern[begin:at])
            begin = at + 1
    else:
        raise ValueError(f"unbalanced braces in {pattern}")
    head, tail = pattern[:start], pattern[end + 1:]
    return [text for part in parts for text in expand(head + part + tail)]


def folder_of(text: str) -> str:
    """A pattern's text without its `/**`."""
    return text.removesuffix("/**")


def matcher(pattern: str) -> re.Pattern[str]:
    """The pattern as a regular expression on whole paths: braces, `*` within one folder level, `[1-5]`, `/**` at the
    end for the folder and everything below it."""
    texts = []
    for text in expand(pattern):
        escaped = re.escape(folder_of(text)).replace(r"\*", "[^/]*")
        escaped = re.sub(r"\\\[(\w)\\-(\w)\\\]", r"[\1-\2]", escaped)
        texts.append(escaped + ("(/.*)?" if text.endswith("/**") else ""))
    return re.compile("(?:" + "|".join(texts) + ")")


def tsv_blocks(text: str, *headers: str) -> list[list[list[str]]]:
    """The rows after each header line `# <header>\\t...`, one list of rows for each header: four fields a row."""
    blocks: dict[str, list[list[str]]] = {header: [] for header in headers}
    current = None
    for number, line in enumerate(text.splitlines(), start=1):
        header = line[2:].partition("\t")[0] if line.startswith("# ") and "\t" in line else ""
        if header in blocks:
            current = header
        elif line and not line.startswith("#"):
            fields = line.split("\t")
            if current is None or len(fields) != 4 or not all(fields):
                raise ValueError(f"line {number}: four fields after a header, tab-separated: {line!r}")
            blocks[current].append(fields)
    return list(blocks.values())


def of_series(plan: str, rows: list[list[str]]) -> list[list[str]]:
    """The rows of a plan's table (`2c` or `2d`) for the packages under test: tests/data/coverage-<series>.tsv has those
    that differ from the table, which is noble's; `-` takes a row out."""
    path = PACKAGE_DIR / f"tests/data/coverage-{SERIES}.tsv"
    if not path.is_file():
        return rows
    own = dict(zip(("2c", "2d"), tsv_blocks(path.read_text(encoding="utf-8"), "2c", "2d")))[plan]
    paths = {row[0] for row in own}
    return [row for row in rows if row[0] not in paths] + [row for row in own if row[1] != "-"]


def takeover_paths() -> list[str]:
    """The paths of takeover-paths.txt."""
    lines = TAKEOVER.read_text(encoding="utf-8").splitlines()
    return [line.split("  #")[0].strip() for line in lines if line.startswith("/")]


def known_contents() -> Iterator[tuple[str, str, set[str]]]:
    """The table of known contents: path, sha256 (of a link: of its target), where 1.x had it (iso:<...>, ota:<...>)."""
    for line in CHECKSUMS.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            path, digest, sources = line.split("\t")
            yield path, digest, set(sources.split(","))


def known_paths() -> set[str]:
    """The paths of the table of known contents: what the ISOs before 1.7.0 have, and what caramos-ota
    wrote until today."""
    return {path for path, _, _ in known_contents()}


def known_on_1_5_4() -> set[str]:
    """The paths that a 1.5.4 ISO has, of the table of known contents."""
    return {path for path, _, sources in known_contents() if ISO_1_5_4 & sources}


def leftover_paths() -> set[str]:
    """Every file and folder (with its `/`) that data/leftovers/ lets the handover delete."""
    paths = set()
    for file in sorted(LEFTOVERS.glob("*.txt")):
        for line in file.read_text(encoding="utf-8").splitlines():
            if line.startswith("/"):
                paths.add(line.split("  #")[0].strip())
    return paths


def explained_by(table: Iterable[str], path: str) -> list[str]:
    """The patterns (row syntax) of a list of exceptions that match the path."""
    return [pattern for pattern in table if matcher(pattern).fullmatch(path)]


def rows_of_plan(plan: Path, *headers: str) -> list[list[list[str]]]:
    """The rows of the tables in a plan (its ```tsv blocks), as tsv_blocks gives them."""
    blocks = re.findall(r"```tsv\n(.*?)```", plan.read_text(encoding="utf-8"), re.S)
    # A comment there may name another tool's columns: only a header has a tab.
    lines = [line for block in blocks for line in block.splitlines() if not line.startswith("#") or "\t" in line]
    return tsv_blocks("\n".join(lines), *headers)


def hidden_by(pattern: str, records: Iterable[str]) -> list[str]:
    """The records that a rule of the golden comparison allows, matched as qa_golden.find_rule does. A record that ends
    in /** stands for a folder and everything below it."""
    def allows(record: str) -> bool:
        folder = folder_of(record)
        return fnmatch.fnmatchcase(folder, pattern) or folder != record and (
            pattern.startswith(folder + "/") or fnmatch.fnmatchcase(folder + "/x", pattern))

    return [record for record in records if allows(record)]


def load_qa_golden() -> ModuleType:
    """tools/qa/qa_golden.py, which reads the lists of accepted differences."""
    sys.path.insert(0, str(QA_TOOLS))
    try:
        import qa_golden
    finally:
        sys.path.remove(str(QA_TOOLS))
    return qa_golden


def golden_patterns(*lists: Path) -> list[str]:
    """The rules of the lists, read by the tool that uses them."""
    qa_golden = load_qa_golden()
    return [rule.pattern for path in lists for rule in qa_golden.load_allow(path)]


def golden_rule_fault(pattern: str, kinds: tuple[str, ...], kept: Iterable[str]) -> str:
    """What is wrong with a rule, or nothing: it has none of the kinds, it matches one of the `kept` records (which are
    the same on the old and the new ISO, or which a person sees), or it can never match."""
    if not pattern.startswith(kinds):
        return "not a kind of tools/qa/README.md, section 5, that this list uses"
    if hidden := hidden_by(pattern, kept):
        return f"a rule wide enough to hide a loss: {hidden}"
    if pattern.startswith("files:"):
        qa_golden = load_qa_golden()
        key = pattern.removeprefix("files:").removeprefix("*:")
        def below(trees: Iterable[str]) -> bool:
            return any(fnmatch.fnmatchcase(key, tree + end) for tree in trees for end in ("", "/*"))

        if below(qa_golden.DIGESTED_TREES):
            # One record a folder there, and one for each file that has a line of its own.
            name = key.rpartition("/")[2]
            captured = "." not in name or any(fnmatch.fnmatchcase(name, own) for own in qa_golden.OWN_LINE)
        else:
            captured = below(qa_golden.USER_TREES if key.startswith("~") else qa_golden.SYSTEM_TREES)
        if not captured:
            return "qa_golden.py does not capture this path: the rule can never match"
    return ""


class Deb:
    """The members of a built .deb and its maintainer scripts, read without unpacking it."""

    def __init__(self, deb: Path) -> None:
        data = subprocess.run(["dpkg-deb", "--fsys-tarfile", str(deb)], capture_output=True, check=True).stdout
        control = subprocess.run(["dpkg-deb", "--ctrl-tarfile", str(deb)], capture_output=True, check=True).stdout
        self.tar = tarfile.open(fileobj=io.BytesIO(data))
        self.members = {"/" + member.name.removeprefix("./").rstrip("/"): member for member in self.tar.getmembers()}
        self.members.pop("/", None)
        with tarfile.open(fileobj=io.BytesIO(control)) as scripts:
            self.scripts = {member.name.removeprefix("./"): scripts.extractfile(member).read().decode()
                            for member in scripts.getmembers() if member.isfile()}

    def has(self, path: str) -> bool:
        return path in self.members

    def has_below(self, path: str) -> bool:
        return any(name == path or name.startswith(path + "/") for name in self.members)

    def read(self, path: str) -> str:
        return self.tar.extractfile(self.members[path]).read().decode()

    def files(self) -> list[str]:
        """Its files and links, not its folders."""
        return sorted(name for name, member in self.members.items() if not member.isdir())

    def digest(self, path: str) -> str:
        """The sha256 of a file, or of a link's target, as the table of known contents has it."""
        member = self.members[path]
        data = member.linkname.encode() if member.issym() else self.tar.extractfile(member).read()
        return hashlib.sha256(data).hexdigest()


def unchanged_records(debs: Iterable[Deb], ota: Deb) -> set[str]:
    """The files that are the same on the old and the new ISO, as records of the golden comparison: caramos-ota's, and
    those a package ships with a content of the old ISO. When one is missing, the comparison has to say so. What only an
    update wrote on older machines (the wallpapers in backgrounds/caramos) is new to the ISO."""
    known = {(path, digest) for path, digest, sources in known_contents() if OLD_ISOS & sources}
    return ({f"files:{path}" for path in ota.files()}
            | {f"files:{path}" for deb in debs for path in deb.files() if (path, deb.digest(path)) in known})
