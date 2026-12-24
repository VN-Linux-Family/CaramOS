#!/usr/bin/env python3
"""Compose the maintainer scripts of the caramos-desktop packages from one small file per area.

  tools/maintscripts.py payload BINARY...   copy payload/<binary>/ into debian/<binary>/ (after dh_install)
  tools/maintscripts.py compose BINARY...   write the scripts and what goes with them (after dh_installdeb)

debian/rules runs both, in the package folder. An area is one task's share of a package: the files
debian/<binary>.d/<NN>-<area>.<kind>, read in the byte order of their names. README.md, "How content gets into a
package", says what each kind is for. A package with a wrong line is not built: exit status 2, and on stderr every
mistake as `<file>:<line>: <reason>`, with what to write instead.

The maintainer scripts hold everything they need, because a preinst runs before its own package is unpacked: the files
of lib/ whose functions they use, without comment lines and blank lines, then the calls for the declared lines, the
fragments of the areas, each in a subshell of its own, and what debhelper put there.

Of debian/<binary>.d/, payload/<binary>/ and patches/ the files of the series being built count too (tools/series.py).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves the script's own folder out

import series  # noqa: E402

# The Linux Mint editions each package may be installed on (caramos_edition_guard). A new binary package needs a line.
EDITIONS: dict[str, str] = {
    "caramos-desktop-cinnamon": "Cinnamon",
    "caramos-settings-cinnamon": "Cinnamon",
    "caramos-desktop-xfce": "Xfce",
    "caramos-settings-xfce": "Xfce",
    "caramos-settings-common": "Cinnamon Xfce",
    "caramos-branding": "Cinnamon Xfce",
}
# The package that ships the tables of data/.
ADOPTION_PACKAGE = "caramos-settings-common"
ADOPTION_DIR = "usr/share/caramos/adoption"
CHECKSUMS = "data/known-checksums.tsv"
OLD_DEFAULTS = "data/old-defaults.json"
OWN_FILES = "data/own-files.tsv"
LEFTOVERS = "data/leftovers"
PATCHES_DIR = "usr/share/caramos/patches"
DCONF_DB = "/etc/dconf/db/"

SCRIPTS = ("preinst", "postinst", "prerm", "postrm")
# The kinds that name a file of another package, with their columns.
COLUMNS = {
    "hide": "<target path> <owner> [while:<path>] [local:.distrib]",
    "replace": "<target path> <owner> <path of the own file> [local:.distrib]",
    "patches": "<name> <target path> <owner> [local:.distrib]",
    "originals": "<target path> <owner>",
    "line-back": "<target path>TAB<the line now>TAB<the line to write>",
}
KINDS = (*COLUMNS, "depends", "recommends", "triggers", "lintian-overrides", *SCRIPTS)
LOCAL_COLUMN = "local:.distrib"
WHILE_COLUMN = "while:"

AREA = r"[0-9]{2}-[a-z0-9-]+"
AREA_FILE_RE = re.compile(rf"{AREA}\.(?P<kind>[a-z0-9-]+)")
# No blank, quote, $, glob or other character that the shell, dpkg-divert or a trigger file reads in its own way.
PATH_RE = re.compile(r"(?:/[A-Za-z0-9@%+=:,._~-]+)+")
PACKAGE = r"[a-z0-9][a-z0-9+.-]+"
OWNER_RE = re.compile(rf"{PACKAGE}(?:\|{PACKAGE})*")
GROUP_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
SERIES_RE = re.compile(r"[0-9]+\.[0-9]+")
RELATION = (
    rf"{PACKAGE}(?::[a-z0-9-]+)?(?:\s*\((?:<<|<=|=|>=|>>)\s*[^\s()]+\))?(?:\s*\[[^]]+\])?(?:\s*<[^<>]+>)*"
)
RELATION_RE = re.compile(rf"{RELATION}(?:\s*\|\s*{RELATION})*")
TRIGGER_RE = re.compile(r"(?:interest|activate)(?:-await|-noawait)?\s+\S+")
LEFTOVER_RE = re.compile(r"(?P<path>/\S.*?)  # *(?P<reason>\S.*)")
# When a path of data/leftovers/ may go (its README): a line "# when: <word>" holds until the next one. The
# handover in caramos-ota knows the same words (caramos_ota_update/leftovers.py).
CONDITIONS = ("always", "cinnamon", "no-cinnamon", "xfce", "unnamed")
CONDITION_RE = re.compile(r"#\s*when\s*:")
CONDITION_LINE_RE = re.compile(r"# when: (?P<word>\S+)")
LIST_LINE = "# list:"
SHA256_RE = re.compile(r"[0-9a-f]{64}")
# How the name of a list of older forms ends (lib/patches.sh, caramos_patches_unblock).
BLOCKS = ".1x-blocks"
# The version of a release out of the one in debian/changelog: 1.7.0 of 1.7.0~test3-0caramos1.
RELEASE_RE = re.compile(r"\S+ \((?P<release>[^()\s~-]+)[^()\s]*\) ")
SHELL_ERROR_RE = re.compile(r": (?:line )?(?P<line>[0-9]+): (?P<message>.*)")
# What lintian looks for (its check maintainer-scripts/diversion).
LOCAL_DIVERSION_RE = re.compile(r"\bdpkg-divert\s[^\n]*--local\b")

# A library function: where a file of lib/ defines one, and where a script names one.
DEFINITION_RE = re.compile(r"^\s*(caramos_[a-z0-9_]+)\s*\(\)", re.MULTILINE)
NAME_RE = re.compile(r"\bcaramos_[a-z0-9_]+\b")
# The same as the command of a line: caramos_ota in a path and caramos_x= are no calls.
CALL_RE = re.compile(
    r"(?:^|[;&|(){}!`]|\b(?:if|then|elif|else|while|until|do)\s)\s*(caramos_[a-z0-9_]+)(?![\w=./-]|\s*\(\))"
)
# What a fragment may call; the tool writes the calls of all others, from the file named here.
FRAGMENT_FUNCTIONS = (
    "caramos_log",
    "caramos_real",
    "caramos_copy",
    "caramos_settle",
    "caramos_md5",
    "caramos_sha256",
    "caramos_recorded_md5",
    "caramos_put_back",
    "caramos_line_back",
    "caramos_boot_writable",
    "caramos_boot_menu",
    "caramos_boot_initrd",
    "caramos_login_text",
    "caramos_divert_old",
    "caramos_people",
    "caramos_adopt_shipped",
)
DECLARED_FUNCTIONS = {
    "caramos_hide": "write the line in <area>.hide",
    "caramos_replace": "write the line in <area>.replace",
    "caramos_patches_apply": "write the line in <area>.patches",
    "caramos_patches_release": "write the line in <area>.patches",
    "caramos_patched_changed": "every package has it already",
    "caramos_patched_withdraw": "every package has it already",
    "caramos_adopt_preinst": "ship the file at its old path under /etc, nothing more",
    "caramos_adopt_postinst": "ship the file at its old path under /etc, nothing more",
    "caramos_adopt_postrm": "ship the file at its old path under /etc, nothing more",
    "caramos_edition_guard": "every package has it already",
}


class MaintscriptError(ValueError):
    """The mistakes in the files of a package, one `<file>:<line>: <reason>` per line."""


@dataclass(frozen=True)
class Place:
    """A line of a file, as a message names it."""

    file: str
    line: int = 1

    def __str__(self) -> str:
        return f"{self.file}:{self.line}"


@dataclass(frozen=True)
class Original:
    """One line of an .originals file."""

    target: str
    owner: str
    place: Place


@dataclass(frozen=True)
class LineBack:
    """One line of a .line-back file."""

    target: str
    now: str
    to_write: str
    place: Place


@dataclass(frozen=True)
class Diversion:
    """One line of a .hide, .replace or .patches file."""

    kind: str
    target: str
    owner: str
    local: bool
    place: Place
    group: str = ""  # patches: the lines with the same name are applied together or not at all
    own_file: str = ""  # replace
    instead: str = ""  # hide: only while this file, of the program that does the work instead, is there

    @property
    def hide(self) -> str:
        """The command of a .hide line."""
        hide = f"caramos_hide {_words(self.target, self.owner, self.local_argument)}"
        if not self.instead:
            return hide
        show = f"caramos_undivert {_words(self.target, self.ours)}"
        return f'if [ -e "$DPKG_ROOT{self.instead}" ]; then {hide}; else {show}; fi'

    @property
    def suffix(self) -> str:
        """Where the owner's file goes: <target><suffix>. An old local diversion keeps its name, so no file moves."""
        return ".real" if self.kind == "patches" and not self.local else ".distrib"

    @property
    def local_argument(self) -> str:
        return "local" if self.local else ""

    @property
    def ours(self) -> str:
        """What of this package is at the target: a patched file, a link to the own file, or nothing. The scripts tell
        a person's file from it."""
        return "patched" if self.kind == "patches" else self.own_file

    @property
    def undivert_arguments(self) -> str:
        return _words(self.target, self.suffix, self.owner, self.local_argument, self.ours)


def _words(*arguments: str) -> str:
    return " ".join(shlex.quote(argument) for argument in arguments)


def _origins(places: Iterable[Place]) -> list[str]:
    """Comment lines that say which lines of the source the next command comes from: `# <file>:<line>, <line>...`."""
    return [
        f"# {file}:{', '.join(str(place.line) for place in lines)}"
        for file, lines in groupby(places, key=lambda place: place.file)
    ]


def _calls(calls: Iterable[tuple[Place, str]]) -> list[str]:
    """The commands, each group from one file below the comment that names its lines."""
    lines = []
    for _, group in groupby(calls, key=lambda call: call[0].file):
        places, commands = zip(*group)
        lines += [*_origins(places), *commands]
    return lines


def _on(events: str, commands: Iterable[str]) -> list[str]:
    """The commands, run only for these events (`install|upgrade`)."""
    commands = list(commands)
    if not commands:
        return []
    return ['case "$1" in', f"    {events})", *(f"        {command}" for command in commands), "        ;;", "esac"]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _lines(text: str) -> Iterator[tuple[int, str]]:
    """(number, line) of each line that is neither blank nor a comment. Lines end where the shell ends them:
    splitlines() would also cut at a form feed or U+2028."""
    for number, line in enumerate(text.split("\n"), start=1):
        if line.strip() and not line.startswith("#"):
            yield number, line


def _text(package_dir: Path, path: Path) -> str:
    """The content of a file of the source; MaintscriptError when there is nothing to read."""
    file = path.relative_to(package_dir).as_posix()
    if path.is_dir():
        raise MaintscriptError(f"{Place(file)}: this is a folder: write one file per area and kind")
    if not path.exists():
        raise MaintscriptError(f"{Place(file)}: the file is missing")
    data = path.read_bytes()
    try:
        return data.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError as error:
        line = data.count(b"\n", 0, error.start) + 1
        raise MaintscriptError(
            f"{Place(file, line)}: save the file as UTF-8, the byte {data[error.start]:#04x} is none"
        ) from None


def _area_files(package_dir: Path, folder: str) -> list[Path]:
    """The files of a folder with one file per area, in the byte order of their names; not README, nor what an editor
    hides there."""
    found = series.entries(package_dir, folder)
    names = (name for name in found if name != "README" and not name.startswith("."))
    return [found[name] for name in sorted(names, key=os.fsencode)]


def _write(path: Path, text: str, *, append: bool = False, mode: int = 0o644) -> None:
    """dh_fixperms ran before: a file written here gets its mode here, and a folder gets it from the umask."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if append and path.exists():
        before = path.read_text(encoding="utf-8")
        text = before + ("" if not before or before.endswith("\n") else "\n") + text
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)


class _Package:
    """A binary package: what its areas declare, and the tree debian/<binary>/ that it is packed from."""

    def __init__(self, package_dir: Path, binary: str, tree: Path, editions: str | None = None) -> None:
        self.package_dir = package_dir
        self.binary = binary
        self.tree = tree
        self.mistakes: list[str] = []
        self.diversions: dict[str, list[Diversion]] = {"hide": [], "replace": [], "patches": []}
        self.originals: list[Original] = []
        self.lines_back: list[LineBack] = []
        self.relations: dict[str, list[str]] = {"depends": [], "recommends": []}
        self.triggers: list[str] = []
        self.overrides: list[str] = []
        self.fragments: dict[str, list[tuple[str, str]]] = {script: [] for script in SCRIPTS}
        self.named: dict[str, Place] = {}
        self.kinds: dict[str, set[str]] = {}
        self.libraries = {path.name: self._read(path) for path in sorted((package_dir / "lib").glob("*.sh"))}
        self.functions = {name for text in self.libraries.values() for name in DEFINITION_RE.findall(text)}

        self.editions = editions or EDITIONS.get(binary, "")
        if not self.editions:
            self.mistake(
                Place("debian/control"),
                f'{binary} has no line in EDITIONS of tools/maintscripts.py: add "{binary}": "<Mint editions it may be'
                ' installed on>", such as "Cinnamon Xfce"',
            )
        self._refuse_whole_scripts()
        self._read_areas()
        self._check_shipped()
        self._check_own_files()
        self.checksums = self._read_checksums()
        self.copyright = self._read_copyright()
        if self.mistakes:
            raise MaintscriptError("\n".join(self.mistakes))

    def mistake(self, place: Place, reason: str) -> None:
        self.mistakes.append(f"{place}: {reason}")

    # --- reading ---------------------------------------------------------------------------------------------------

    def _read(self, path: Path) -> str:
        """The content of a file; "" and a mistake when it cannot be read."""
        try:
            return _text(self.package_dir, path)
        except MaintscriptError as error:
            self.mistakes.append(str(error))
            return ""

    def _refuse_whole_scripts(self) -> None:
        for script in SCRIPTS:
            # debhelper gives debian/postinst to the first package of debian/control.
            for name in (f"{self.binary}.{script}", script):
                if (self.package_dir / "debian" / name).exists():
                    self.mistake(
                        Place(f"debian/{name}"),
                        f"no whole scripts here: move the code to debian/{self.binary}.d/<NN>-<area>.{script}, without"
                        " #!, set -e and #DEBHELPER#",
                    )

    def _read_areas(self) -> None:
        complete = True
        for path in _area_files(self.package_dir, f"debian/{self.binary}.d"):
            file = path.relative_to(self.package_dir).as_posix()
            match = AREA_FILE_RE.fullmatch(path.name)
            if match is None:
                self.mistake(
                    Place(file),
                    "write the name as <NN>-<area>.<kind>, such as 20-menu.hide: two digits, then [a-z0-9-]+",
                )
            elif match["kind"] not in KINDS:
                self.mistake(Place(file), f"there is no kind {match['kind']!r}; write one of: {', '.join(KINDS)}")
            elif match["kind"] in SCRIPTS:
                self._read_fragment(file, match["kind"], self._read(path))
            else:
                mistakes = len(self.mistakes)
                for number, line in _lines(self._read(path)):
                    self._read_line(match["kind"], Place(file, number), line)
                if match["kind"] == "patches" and len(self.mistakes) > mistakes:
                    complete = False
        if complete:  # else the files of a line that could not be read would be reported as nobody's
            self._check_groups()

    def _read_line(self, kind: str, place: Place, line: str) -> None:
        if kind in self.diversions:
            self._read_diversion(kind, place, line)
        elif kind == "originals":
            columns = line.split()
            if len(columns) != 2:
                self._malformed(kind, place, line)
            elif self._names_target(place, columns[0], kind) and self._is_owner(place, columns[1]):
                self.originals.append(Original(columns[0], columns[1], place))
        elif kind == "line-back":
            columns = line.split("\t")
            if len(columns) != 3 or not columns[1]:
                self._malformed(kind, place, line)
            elif columns[1] == columns[2]:
                self.mistake(place, "the line now and the line to write are the same: take this one out")
            elif self._names_target(place, columns[0], kind):
                self.lines_back.append(LineBack(columns[0], columns[1], columns[2], place))
        elif kind in self.relations:
            relation = line.strip()
            if "," in relation:
                self.mistake(place, f"one relation per line, without a comma, not {relation!r}")
            elif RELATION_RE.fullmatch(relation) is None:
                self.mistake(place, f"write a relation: patch, patch (>= 1.2) or patch | busybox, not {relation!r}")
            else:
                self._relate(kind, relation)
        elif kind == "triggers":
            trigger = line.strip()
            if TRIGGER_RE.fullmatch(trigger) is None:
                self.mistake(place, f"write a line of deb-triggers(5): interest-noawait /usr/share/x, not {trigger!r}")
            else:
                self.triggers.append(trigger)
        else:
            self.overrides.append(line.strip())

    def _malformed(self, kind: str, place: Place, line: str) -> None:
        self.mistake(place, f"write {COLUMNS[kind]}, not {line!r}")

    def _relate(self, kind: str, relation: str) -> None:
        if relation not in self.relations[kind]:
            self.relations[kind].append(relation)

    def _read_diversion(self, kind: str, place: Place, line: str) -> None:
        columns = line.split()
        needed = 2 if kind == "hide" else 3
        instead = ""
        if kind == "hide" and len(columns) > 2 and columns[2].startswith(WHILE_COLUMN):
            instead = columns.pop(2).removeprefix(WHILE_COLUMN)
            if not self._is_path(place, instead):
                return
        local = len(columns) == needed + 1
        if len(columns) not in (needed, needed + 1):
            self._malformed(kind, place, line)
            return
        if local and columns.pop() != LOCAL_COLUMN:
            self.mistake(
                place,
                f"write {COLUMNS[kind]}, not {line!r}: the last column is for a path that a migration diverted, and is"
                f" always {LOCAL_COLUMN}",
            )
            return
        group = columns.pop(0) if kind == "patches" else ""
        target, owner = columns[:2]
        own_file = columns[2] if kind == "replace" else ""
        if kind == "patches" and "|" in owner:
            self.mistake(place, f"name one package, not {owner}: the owner's version chooses the series of the patch")
            return
        if not self._names_target(place, target, kind) or not self._is_owner(place, owner):
            return
        if target.startswith(DCONF_DB):
            # A person's file there goes to .dpkg-old, and the original to .distrib or .real: dconf compiles every file
            # of the folder, whatever its name, so their keys would still apply.
            self.mistake(
                place,
                f"{target} is under {DCONF_DB}, where dconf reads every file whatever its name: ship a keyfile of"
                " your own there instead",
            )
            return
        if kind == "replace":
            if not self._is_path(place, own_file):
                return
            if own_file == target:
                self.mistake(place, f"ship the own file at a path of its own, not at the target {target}")
                return
        if kind == "patches":
            if GROUP_RE.fullmatch(group) is None:
                self.mistake(place, f"write the name with [a-z0-9-] only, not {group!r}: it is a folder of patches/")
                return
            self._relate("depends", "patch")
        self.diversions[kind].append(Diversion(kind, target, owner, local, place, group, own_file, instead))

    def _is_path(self, place: Place, path: str) -> bool:
        if PATH_RE.fullmatch(path) and not {".", ".."} & set(path.split("/")):
            return True
        self.mistake(
            place,
            f"write an absolute path of the installed system, without $DPKG_ROOT, .., blanks, quotes or a / at its end,"
            f" not {path!r}",
        )
        return False

    def _names_target(self, place: Place, target: str, kind: str) -> bool:
        if not self._is_path(place, target):
            return False
        # A file that is hidden can have been changed by CaramOS too: then its original goes back at the hidden name.
        kinds = self.kinds.setdefault(target, set())
        both = kind not in kinds and kinds | {kind} == {"hide", "originals"}
        kinds.add(kind)
        if target in self.named and not both:
            self.mistake(
                place,
                f"{target} is named at {self.named[target]} already: a target has one line in all the files of a"
                " package (only .hide and .originals can both have it), so take one of the two out",
            )
            return False
        self.named[target] = place
        return True

    def _is_owner(self, place: Place, owner: str) -> bool:
        if OWNER_RE.fullmatch(owner):
            return True
        self.mistake(place, f"write the name of the package that ships the file, not {owner!r} (dpkg -S <target path>)")
        return False

    def _read_fragment(self, file: str, script: str, text: str) -> None:
        lines = text.rstrip("\n").split("\n")
        text = "\n".join(lines) + "\n"
        if lines[0].startswith("#!"):
            self.mistake(Place(file), "take the #! line out: a fragment is a part of the script")
            return
        for number, line in enumerate(lines, start=1):
            if "#DEBHELPER#" in line:
                self.mistake(Place(file, number), "take #DEBHELPER# out: the tool adds debhelper's part itself")
        mistakes = len(self.mistakes)
        # Alone first, so that a stray ) cannot close the subshell it goes into (_fragments).
        for before, after in (("", ""), ("(\n", ":\n)\n")):
            error = self._syntax_error(before + text + after)
            if error is None:
                continue
            number, message = error
            number = min(max(number - before.count("\n"), 1), len(lines))
            if before:  # only in the subshell: the fragment swallows the line after it
                message = f"something is open at the end of the fragment, such as a here-document (sh -n: {message})"
            self.mistake(Place(file, number), message)
            break
        else:
            # `then` is a syntax error at the start of a line, and a plain word when the line before goes on.
            if self._syntax_error(f"{text}then\n") is None:
                self.mistake(Place(file, len(lines)), "take the \\ at the end out: it joins the next line to this one")
        if len(self.mistakes) == mistakes:
            self._check_calls(file, lines)
        self.fragments[script].append((file, text))

    @staticmethod
    def _syntax_error(text: str) -> tuple[int, str] | None:
        result = subprocess.run(["sh", "-n"], input=text, capture_output=True, text=True, check=False)
        if result.returncode == 0:
            return None
        match = SHELL_ERROR_RE.search(result.stderr)
        return (int(match["line"]), match["message"]) if match else (1, result.stderr.strip())

    def _check_calls(self, file: str, lines: list[str]) -> None:
        own = set(DEFINITION_RE.findall("\n".join(lines)))
        for number, line in enumerate(lines, start=1):
            if line.lstrip().startswith("#"):
                continue
            for name in CALL_RE.findall(line):
                if name in FRAGMENT_FUNCTIONS or name in own:
                    continue
                if name in self.functions:
                    instead = DECLARED_FUNCTIONS.get(name, "write the line in <area>.hide, .replace or .patches")
                    reason = f"{name} is called by the tool, in its place among the others: {instead}"
                else:
                    reason = f"lib/ has no function {name}; a fragment may call: {', '.join(FRAGMENT_FUNCTIONS)}"
                self.mistake(Place(file, number), reason)

    def _check_groups(self) -> None:
        groups: dict[str, list[Diversion]] = {}
        for line in self.diversions["patches"]:
            groups.setdefault(line.group, []).append(line)
        for name, lines in groups.items():
            self._check_group(name, lines)

    def _check_group(self, name: str, lines: list[Diversion]) -> None:
        folder = f"patches/{name}"
        files: dict[str, Diversion] = {}
        for line in lines:
            file = line.target.rpartition("/")[2]
            if line.owner != lines[0].owner:
                self.mistake(
                    line.place,
                    f"the lines with the name {name} have one owner, {lines[0].owner} at {lines[0].place}, not"
                    f" {line.owner}: they are applied together, by the version of one package. Give this one another"
                    " name",
                )
            if file in files:
                self.mistake(
                    line.place,
                    f"{file} is also the file name of the target at {files[file].place}, and the patches of a name are"
                    " called after the file: give one of the two lines another name",
                )
            files.setdefault(file, line)
        folders = _area_files(self.package_dir, folder)
        if not folders and not (self.package_dir / folder).is_dir():
            self.mistake(
                lines[0].place,
                f"there is no folder {folder}/: put the patch at {folder}/<series>/{next(iter(files))}.patch, with the"
                " major.minor of the owner's version as <series>, such as 6.6",
            )
            return
        if not folders:
            first = next(iter(files))
            self.mistake(lines[0].place, f"{folder}/ is empty: put the patch at {folder}/<series>/{first}.patch")
        for path in folders:
            if not path.is_dir() or SERIES_RE.fullmatch(path.name) is None:
                self.mistake(
                    lines[0].place,
                    f"{folder}/{path.name} is no series: name a folder of {folder}/ after the major.minor of the"
                    " owner's version, such as 6.6",
                )
                continue
            patches = {patch.name: patch for patch in _area_files(self.package_dir, f"{folder}/{path.name}")}
            for file, line in files.items():
                if f"{file}.patch" not in patches:
                    self.mistake(
                        line.place,
                        f"there is no {folder}/{path.name}/{file}.patch: the lines with the name {name} are applied"
                        " together or not at all, so every series has a patch for each of them",
                    )
            older = "|".join(re.escape(file) for file in files)
            for patch in sorted(patches):
                if re.fullmatch(rf"(?:{older})(?:(?:\.1x-[A-Za-z0-9-]+)?\.patch|\{BLOCKS})", patch) is None:
                    self.mistake(
                        lines[0].place,
                        f"{folder}/{path.name}/{patch} belongs to no line with the name {name}: call it <file name of"
                        " the target>.patch, or for an older form <file name of the target>.1x-<id>.patch, or"
                        f" <file name of the target>{BLOCKS} for the checksums of its marked lines",
                    )
                elif patch.endswith(BLOCKS):
                    self._check_blocks(patches[patch])

    def _check_blocks(self, path: Path) -> None:
        """A list of the older forms of which only the checksum of the marked lines is kept."""
        for number, line in _lines(self._read(path)):
            if SHA256_RE.fullmatch(line.split()[0]) is None:
                self.mistake(
                    Place(path.relative_to(self.package_dir).as_posix(), number),
                    f"write <sha256, 64 lower-case digits> of the marked lines, and what it is of, not {line!r}",
                )

    def _check_shipped(self) -> None:
        for target, place in self.named.items():
            if os.path.lexists(self.tree / target.lstrip("/")):
                self.mistake(
                    place,
                    f"{self.binary} ships {target} itself, and that is a file of another package: ship the own file at"
                    " a path of its own, and name both in <area>.replace",
                )

    def _check_own_files(self) -> None:
        """An own file stays as long as the row of its .replace line, also after the line has gone. dpkg deletes the
        files that a new version no longer has when it unpacks it, and the scripts take the link away only when it is
        configured: in between, the link of a file that went together with its line would lead nowhere, and a computer
        that was off for weeks skips versions. The table says which lines there were. An own file that a script makes
        needs no row: dpkg never deletes it."""

        def ships(own_file: str) -> bool:
            return os.path.lexists(self.tree / own_file.lstrip("/"))

        tables = [path for path in series.both(self.package_dir, OWN_FILES) if path.is_file()]
        if not tables:
            if any(ships(line.own_file) for line in self.diversions["replace"]):
                self.mistake(Place(OWN_FILES), "the table is missing: write a row for every .replace line")
            return
        lines = {(line.target, line.own_file): line for line in self.diversions["replace"]}
        rows = set()
        for place, row in (
            (Place(table.relative_to(self.package_dir).as_posix(), number), row)
            for table in tables
            for number, row in _lines(self._read(table))
        ):
            columns = row.split("\t")
            if len(columns) != 4 or not columns[1].startswith("/") or not columns[2].startswith("/") or not columns[3]:
                self.mistake(
                    place,
                    f"write <package>TAB<target path>TAB<path of the own file>TAB<- or the version without the line>,"
                    f" not {row!r}",
                )
                continue
            binary, target, own_file, dropped = columns
            if binary != self.binary:
                continue
            rows.add((target, own_file))
            if (target, own_file) in lines:
                if dropped != "-":
                    self.mistake(place, f"{lines[target, own_file].place} has the line: write - in the last column")
            elif dropped == "-":
                self.mistake(
                    place,
                    f"no .replace line puts {own_file} at {target} any more: ship it in this version all the same,"
                    f" because the link leads to it until the scripts of this version have run, and write"
                    f" {self._release() or 'this version'} in the last column",
                )
            elif not ships(own_file):
                self.mistake(
                    place,
                    f"ship {own_file} as long as this row is there: {dropped} was the first version without the line,"
                    " and a computer that skipped it has the link until the scripts of this version have run. The row"
                    " goes when no computer has a version with the line any more",
                )
        for (target, own_file), line in lines.items():
            if (target, own_file) not in rows and ships(own_file):
                self.mistake(
                    line.place,
                    f"add this row to {OWN_FILES}, with tabs: {self.binary} {target} {own_file} -",
                )

    def _release(self) -> str:
        """The version of debian/changelog, without what a test build or a build for the PPA adds to it."""
        path = self.package_dir / "debian/changelog"
        match = RELEASE_RE.match(path.read_text(encoding="utf-8")) if path.is_file() else None
        return match["release"] if match else ""

    def _read_checksums(self) -> dict[str, list[str]]:
        """Target path -> every content CaramOS is known to have written there."""
        table: dict[str, list[str]] = {}
        path = self.package_dir / CHECKSUMS
        if not path.is_file():
            self.mistake(Place(CHECKSUMS), "the table is missing: without it no old file is taken over")
            return table
        for number, line in _lines(self._read(path)):
            columns = line.split("\t")
            if len(columns) < 2 or not columns[0].startswith("/") or SHA256_RE.fullmatch(columns[1]) is None:
                self.mistake(
                    Place(CHECKSUMS, number),
                    f"write <target path>TAB<sha256, 64 lower-case digits>TAB<sources>, not {line!r}",
                )
                continue
            table.setdefault(columns[0], []).append(columns[1])
        return table

    def _read_copyright(self) -> list[str]:
        """The DEP-5 stanzas of debian/copyright.d/, each file after a blank line."""
        stanzas = []
        for path in _area_files(self.package_dir, "debian/copyright.d"):
            if re.fullmatch(AREA, path.name) is None:
                place = Place(path.relative_to(self.package_dir).as_posix())
                self.mistake(place, "write the name as <NN>-<area>, such as 40-fonts, without an ending")
            else:
                stanzas.append("\n" + self._read(path).strip("\n") + "\n")
        return stanzas

    # --- composing -------------------------------------------------------------------------------------------------

    def scripts(self) -> dict[str, str]:
        """The four scripts (the table of the order: README.md, "What the scripts do")."""
        adopted = self._adopted()
        # In the order in which they are made; undone the other way round, so that no file is ever left calling another
        # one that has already gone back.
        declared = [line for kind in ("hide", "replace", "patches") for line in self.diversions[kind]]
        patches = self.diversions["patches"]
        groups = {line.group: [other.target for other in patches if other.group == line.group] for line in patches}
        undivert = [
            # The patched files, in the order in which they were patched; then those of the lines below, for a computer
            # without the record (lib/patched.sh). One whose diverted file is damaged stays, with all of its name.
            "caramos_patched_withdraw",
            *_origins(line.place for line in patches),
            *(f"caramos_patches_release {_words(group, *targets)}" for group, targets in groups.items()),
            *_origins(line.place for line in reversed(declared)),
            " ".join(["caramos_undivert_all", *(line.undivert_arguments for line in reversed(declared))]),
        ]
        flag = []
        if any(target.startswith(DCONF_DB) for target in adopted):
            # caramos-ota's service then runs `dconf update` at the next start: under it a running Cinnamon crashes.
            state = '"$DPKG_ROOT/var/lib/caramos-ota'
            flag = [f"if [ -d {state}\" ]; then echo 'dconf update' > {state}/dconf-update-pending\"; fi"]

        preinst = [
            *_on("install", [f"caramos_edition_guard {_words(self.editions)}"]),
            *_on("install|upgrade", (f"caramos_adopt_preinst {_words(path, *sums)}" for path, sums in adopted.items())),
            *self._fragments("preinst"),
            *self._debhelper_part("preinst"),
        ]
        postinst = [
            *_on("configure", (f"caramos_adopt_postinst {_words(path, self._shipped(path))}" for path in adopted)),
            # Also without a line: an older version may have had one.
            *_on(
                "configure|abort-remove",
                [
                    " ".join(["caramos_patched_changed", *(_words(line.target) for line in declared)]),
                    " ".join(["caramos_diversions_keep", *(_words(line.target) for line in declared)]),
                    *_calls((line.place, line.hide) for line in self.diversions["hide"]),
                    *_calls(
                        (
                            line.place,
                            f"caramos_replace {_words(line.target, line.owner, line.own_file, line.local_argument)}",
                        )
                        for line in self.diversions["replace"]
                    ),
                    *_calls(
                        (line.place, f"caramos_put_back {_words(line.target, line.owner, line.suffix)}")
                        for line in self.diversions["replace"]
                    ),
                ],
            ),
            *_on("triggered", _calls((line.place, line.hide) for line in self.diversions["hide"] if line.instead)),
            *_on(
                "configure",
                [
                    *_calls(
                        (
                            line.place,
                            f"caramos_put_back {_words(line.target, line.owner, '-', *self._known(line.target))}",
                        )
                        for line in self.originals
                    ),
                    # Only on the first install: a line that a person writes later is theirs.
                    *_calls(
                        (line.place, f'if [ -z "$2" ]; then {self._line_back(line)}; fi') for line in self.lines_back
                    ),
                    *flag,
                ],
            ),
            *_on(
                "configure|triggered|abort-remove|abort-deconfigure|abort-upgrade",
                [*_origins(line.place for line in patches), "caramos_patches_apply"] if patches else [],
            ),
            *self._fragments("postinst"),
            *self._debhelper_part("postinst"),
        ]
        undo = [
            *_calls(
                (line.place, f'rm -f -- "$DPKG_ROOT{line.target}.caramos-new"')
                for line in (*self.originals, *self.lines_back)
            ),
            *undivert,
        ]
        prerm = [*self._debhelper_part("prerm"), *self._fragments("prerm"), *_on("remove", undivert)]
        postrm = [
            *self._debhelper_part("postrm"),
            # Before the fragments: one takes it back when nothing is left to compile.
            *_on("remove|purge|disappear", flag),
            # Another package has taken all of its files, and dpkg ran no prerm: the fragments find the paths given back,
            # as they do on a purge after the removal.
            *_on("disappear", undo),
            *self._fragments("postrm"),
            *_on(
                "remove|purge|disappear|abort-install|abort-upgrade",
                (f"caramos_adopt_postrm {_words(path)}" for path in adopted),
            ),
            # The diversions once more: dpkg runs no prerm for a package that was never configured.
            *_on("remove|purge|abort-install", undo),
        ]
        bodies = {"preinst": preinst, "postinst": postinst, "prerm": prerm, "postrm": postrm}
        return {script: self._script(body) for script, body in bodies.items()}

    def _adopted(self) -> dict[str, list[str]]:
        """Every regular file the package ships under /etc, with the known contents and the shipped one."""
        adopted = {}
        for path in sorted((self.tree / "etc").rglob("*")):
            if path.is_file() and not path.is_symlink():
                target = "/" + path.relative_to(self.tree).as_posix()
                adopted[target] = sorted({*self._known(target), self._shipped(target)})
        return adopted

    def _shipped(self, target: str) -> str:
        """The content that the package ships there."""
        return _sha256(self.tree / target.removeprefix("/"))

    @staticmethod
    def _line_back(line: LineBack) -> str:
        return f"caramos_line_back {_words(line.target, line.now, line.to_write)}"

    def _known(self, target: str) -> list[str]:
        """The contents that CaramOS is known to have written there."""
        return self.checksums.get(target, [])

    def _fragments(self, script: str) -> list[str]:
        """Each in a subshell, so that its variables and an `exit 0` stay inside. `set -e` holds there too, so a failed
        command fails the script; the `:` is for a last line such as `[ "$1" = configure ] && x`, which is no failure
        when it is false."""
        lines = []
        for file, text in self.fragments[script]:
            lines += [f"# {file}", "(", *text.rstrip("\n").split("\n"), ":", ")"]
        return lines

    def _debhelper_part(self, script: str) -> list[str]:
        """What dh_installdeb wrote, without the `#!` and `set -e` of its own."""
        path = self.tree / "DEBIAN" / script
        if not path.is_file():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()
        if lines and lines[0].startswith("#!"):
            del lines[0]
        if "set -e" in lines:
            lines.remove("set -e")
        return lines

    def _script(self, body: list[str]) -> str:
        lines = [
            "#!/bin/sh",
            "# Made by tools/maintscripts.py of the source package caramos-desktop, from lib/ and"
            f" debian/{self.binary}.d/.",
            "set -e",
            'caramos_event="$1"',
            *self._inlined(body),
            *body,
        ]
        return "\n".join(lines) + "\n"

    def _inlined(self, body: list[str]) -> list[str]:
        """The library files with a function that the body names, and those that these need in turn."""
        contents = {name: _library_lines(text) for name, text in self.libraries.items()}
        defines = {name: set(DEFINITION_RE.findall("\n".join(lines))) for name, lines in contents.items()}
        used: list[str] = []
        waiting = [line for line in body if not line.lstrip().startswith("#")]
        while waiting:
            named = set(NAME_RE.findall("\n".join(waiting)))
            found = [name for name in contents if name not in used and defines[name] & named]
            used += found
            waiting = [line for name in found for line in contents[name]]
        return [line for name in sorted(used) for line in (f"# lib/{name}", *contents[name])]

    # --- writing ---------------------------------------------------------------------------------------------------

    def install(self) -> None:
        control = self.tree / "DEBIAN"
        scripts = self.scripts()
        for script, text in scripts.items():
            _write(control / script, text, mode=0o755)
        # dpkg fires a file trigger for the name that a file is unpacked to: the diverted one, not the target.
        triggers = [f"interest-noawait {line.target}{line.suffix}" for line in self.diversions["patches"]]
        # And when a program that does the work of a hidden one comes or goes.
        triggers += sorted({f"interest-noawait {line.instead}" for line in self.diversions["hide"] if line.instead})
        triggers += self.triggers
        if triggers:
            _write(control / "triggers", "".join(f"{line}\n" for line in triggers), append=True)
        self._install_patches()
        overrides = list(self.overrides)
        if any(LOCAL_DIVERSION_RE.search(text.replace("\\\n", " ")) for text in scripts.values()):
            overrides[:0] = [
                "# Migrations of caramos-ota before 1.7.0 made local diversions: the declared ones are taken over.",
                "package-uses-local-diversion",
            ]
        if overrides:
            path = self.tree / "usr/share/lintian/overrides" / self.binary
            _write(path, "".join(f"{line}\n" for line in overrides), append=True)
        for stanzas in self.copyright:
            _write(self.tree / "usr/share/doc" / self.binary / "copyright", stanzas, append=True)
        self._write_substvars()

    def _install_patches(self) -> None:
        lines = self.diversions["patches"]
        if not lines:
            return
        folder = self.tree / PATCHES_DIR / self.binary
        sums = {}
        for group in dict.fromkeys(line.group for line in lines):
            digest = hashlib.md5()
            for name, patch in self._patches(group).items():
                digest.update(f"{name}\0".encode() + patch.read_bytes() + b"\0")
            sums[group] = digest.hexdigest()
        # The last column tells lib/patched.sh that a name whose lines stayed has other patches now.
        manifest = "".join(
            "\t".join((line.group, line.target, line.owner, line.suffix, line.local_argument, sums[line.group])) + "\n"
            for line in lines
        )
        _write(folder / "manifest", manifest)
        for group in sums:
            for name, patch in self._patches(group).items():
                target = folder / group / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(patch, target)
                target.chmod(0o644)

    def _patches(self, group: str) -> dict[str, Path]:
        """<series>/<file name> -> the file, of every patch and list of older forms of a name."""
        files = series.tree(self.package_dir, f"patches/{group}")
        return {name: path for name, path in files.items() if name.count("/") == 1 and name.endswith((".patch", BLOCKS))}

    def _write_substvars(self) -> None:
        """Both always, empty or not: every stanza of debian/control holds them."""
        path = self.package_dir / "debian" / f"{self.binary}.substvars"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        lines = [line for line in lines if not line.startswith("caramos:")]
        lines += [f"caramos:{kind.capitalize()}={', '.join(values)}" for kind, values in self.relations.items()]
        _write(path, "".join(f"{line}\n" for line in lines))


def _library_lines(text: str) -> list[str]:
    """The lines of a library that go into a script: no comment lines, which only cost room there, and no blank ones."""
    return [line for line in text.split("\n") if line.strip() and not line.lstrip().startswith("#")]


def _leftovers(package_dir: Path) -> str:
    """The lists of data/leftovers/ in one: `# list: <NN>-<area>` before each list, then its lines `# when: <word>`
    and its paths. Other comments and blank lines stay behind. caramos-ota's handover reads it
    (caramos_ota_update/leftovers.py)."""
    mistakes, lines = [], []
    for path in _area_files(package_dir, LEFTOVERS):
        file = path.relative_to(package_dir).as_posix()
        if re.fullmatch(rf"{AREA}\.txt", path.name) is None:
            mistakes.append(f"{Place(file)}: write the name as <NN>-<area>.txt, such as 40-menu.txt")
            continue
        try:
            text = _text(package_dir, path)
        except MaintscriptError as error:
            mistakes.append(str(error))
            continue
        lines.append(f"# list: {path.name.removesuffix('.txt')}\n")
        word = ""
        for number, line in enumerate(text.split("\n"), start=1):
            if line.startswith(LIST_LINE):
                mistakes.append(f"{Place(file, number)}: the build writes the lines {LIST_LINE.strip()}, not a list")
            elif CONDITION_RE.match(line):
                match = CONDITION_LINE_RE.fullmatch(line)
                if match is None:
                    mistakes.append(f"{Place(file, number)}: write # when: <word>, one of {', '.join(CONDITIONS)}, "
                                    f"not {line!r}")
                elif match["word"] not in CONDITIONS:
                    mistakes.append(f"{Place(file, number)}: {match['word']!r} is no condition; write one of "
                                    f"{', '.join(CONDITIONS)}")
                else:
                    word = match["word"]
                    lines.append(f"{line}\n")
            elif line.strip() and not line.startswith("#"):
                if LEFTOVER_RE.fullmatch(line) is None:
                    mistakes.append(
                        f"{Place(file, number)}: write <target path>, two spaces, # and a reason, not {line!r}")
                elif not word:
                    mistakes.append(f"{Place(file, number)}: write # when: <word> before the first path, one of "
                                    f"{', '.join(CONDITIONS)} (README)")
                lines.append(f"{line}\n")
    if mistakes:
        raise MaintscriptError("\n".join(mistakes))
    return "".join(lines)


def _adoption_tables(package_dir: Path) -> dict[str, str]:
    """File name -> content of what ADOPTION_PACKAGE ships in ADOPTION_DIR."""
    tables, mistakes = {}, []
    for name, read in (
        ("known-checksums.tsv", lambda: _text(package_dir, package_dir / CHECKSUMS)),
        ("old-defaults.json", lambda: _text(package_dir, package_dir / OLD_DEFAULTS)),
        ("leftovers.txt", lambda: _leftovers(package_dir)),
    ):
        try:
            tables[name] = read()
        except MaintscriptError as error:
            mistakes.append(str(error))
    if mistakes:
        raise MaintscriptError("\n".join(mistakes))
    return tables


def compose(package_dir: Path, binary: str, tree: Path, *, editions: str | None = None) -> dict[str, str]:
    """Script name -> text, of the four maintainer scripts of a binary package.

    `tree` is debian/<binary>/ after dh_installdeb. `editions` stands in for the package's line in EDITIONS. Raises
    MaintscriptError with every mistake in the package's files.
    """
    return _Package(package_dir, binary, tree, editions).scripts()


def install(package_dir: Path, binary: str, tree: Path, *, editions: str | None = None) -> None:
    """Write the scripts, triggers, patches, lintian overrides and copyright into the tree, and the package's substvars
    into debian/<binary>.substvars. For a tree that dh_installdeb has just finished: a second run would take the
    composed scripts for debhelper's."""
    package = _Package(package_dir, binary, tree, editions)
    umask = os.umask(0o022)
    try:
        package.install()
    finally:
        os.umask(umask)


def payload(package_dir: Path, binary: str, tree: Path) -> None:
    """Copy payload/<binary>/ into the tree, files with their modes and links as links; for caramos-settings-common also
    the tables of data/."""
    umask = os.umask(0o022)
    try:
        for name, path in series.tree(package_dir, f"payload/{binary}").items():
            target = tree / name
            if path.is_dir() and not path.is_symlink():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.unlink(missing_ok=True)
            shutil.copy2(path, target, follow_symlinks=False)
        if binary == ADOPTION_PACKAGE:
            for name, text in _adoption_tables(package_dir).items():
                _write(tree / ADOPTION_DIR / name, text)
    finally:
        os.umask(umask)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("command", choices=("payload", "compose"))
    parser.add_argument("binaries", nargs="+", metavar="BINARY")
    arguments = parser.parse_args(argv)
    package_dir = Path.cwd()
    step = payload if arguments.command == "payload" else install
    try:
        series.own_folder(package_dir)
    except series.SeriesError as error:
        print(error, file=sys.stderr)
        return 2
    mistakes = series.folders_of_no_package(package_dir)
    for binary in arguments.binaries:
        try:
            step(package_dir, binary, package_dir / "debian" / binary)
        except MaintscriptError as error:
            mistakes += str(error).split("\n")
    # A mistake in a file of all packages, such as data/known-checksums.tsv, is one mistake.
    for mistake in dict.fromkeys(mistakes):
        print(mistake, file=sys.stderr)
    return 2 if mistakes else 0


if __name__ == "__main__":
    sys.exit(main())
