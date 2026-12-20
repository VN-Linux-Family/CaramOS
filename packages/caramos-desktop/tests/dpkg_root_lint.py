"""Lint: every system path in a maintainer script goes through $DPKG_ROOT (design 4.2, A6).

Usage: python3 dpkg_root_lint.py packages/caramos-desktop/debian
Prints `file:line: path` for each absolute path that is not written as $DPKG_ROOT/... or ${DPKG_ROOT}/..., and exits 1
when there is one. The fake-root harness (harness.py) runs the scripts outside a chroot, so a bare /etc/... there
would touch the real system.

A heuristic, not a shell parser. Known limits: a single-quoted '$DPKG_ROOT/...' passes; a dpkg tool name inside a
string makes the rest of that command pass; heredoc bodies are checked like commands; a path built on another
variable ($x/etc) is not checked; /lib64, /run and /tmp are not checked.
"""

from __future__ import annotations

import bisect
import re
import sys
from pathlib import Path

TOP_DIRS = ("etc", "usr", "var", "lib", "boot", "opt", "srv", "home", "root")
# An absolute path starts a shell word, or the part of one after `=` or `:` (--divert=/usr/x, PATH=/usr/bin:/bin).
WORD_START = " \t'\"`=:(;|&<>{,"
PATH_RE = re.compile(r"/(?:%s)(?![\w.+-])[^\s'\"`;|&<>(){},]*" % "|".join(TOP_DIRS))
# The quote after a variable: "$DPKG_ROOT"/etc/a is rooted, and a path built on any variable is not absolute.
QUOTED_VARIABLE_RE = re.compile(r"(?:\$\w+|\$\{[^}]*\})\"$")
# These tools read DPKG_ROOT themselves, so their arguments are paths on the target system, written without it.
# Each one's man page (dpkg 1.22.6, Ubuntu 24.04) has DPKG_ROOT in its ENVIRONMENT section, so all five are kept:
#   dpkg-divert and dpkg-statoverride (since dpkg 1.19.2), dpkg-trigger (since 1.21.0), dpkg-maintscript-helper,
#   update-alternatives ("used as the filesystem root directory" when --root/--instdir are not given).
DPKG_TOOLS = ("dpkg-divert", "dpkg-statoverride", "dpkg-trigger", "dpkg-maintscript-helper", "update-alternatives")
TOOL_RE = re.compile(r"(?<![\w./-])(?:%s)(?![\w.-])" % "|".join(map(re.escape, DPKG_TOOLS)))
# A tool's arguments end with its command: at a separator, a closing $( ) or backquote, or the end of the line.
COMMAND_END_RE = re.compile(r"[;&|)`]")
SCRIPT_SUFFIXES = ("preinst", "postinst", "prerm", "postrm", "config")


def strip_comment(line: str) -> str:
    """The line without its shell comment (a # at the start of a word, outside quotes)."""
    quote = ""
    escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
        elif char == "\\" and quote != "'":
            escaped = True
        elif quote:
            if char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
        elif char == "#" and (index == 0 or line[index - 1].isspace()):
            return line[:index]
    return line


def logical_lines(script: str) -> list[tuple[str, list[int], list[int]]]:
    """Commands joined over backslash-newlines: (text, offsets where a physical line starts, their line numbers)."""
    joined: list[tuple[str, list[int], list[int]]] = []
    text, offsets, numbers = "", [], []
    for number, line in enumerate(script.splitlines(), start=1):
        if number == 1 and line.startswith("#!"):
            continue
        line = strip_comment(line)
        offsets.append(len(text))
        numbers.append(number)
        if line.endswith("\\"):
            text += line[:-1] + " "
            continue
        joined.append((text + line, offsets, numbers))
        text, offsets, numbers = "", [], []
    if offsets:
        joined.append((text, offsets, numbers))
    return joined


def tool_arguments(text: str) -> list[tuple[int, int]]:
    """The spans of `text` that are arguments of a tool in DPKG_TOOLS."""
    spans = []
    for match in TOOL_RE.finditer(text):
        end = COMMAND_END_RE.search(text, match.end())
        spans.append((match.end(), end.start() if end else len(text)))
    return spans


def is_rooted_or_relative(before: str) -> bool:
    """Whether a /etc... found after `before` is not an absolute path: it continues a word or a variable."""
    if not before:
        return False
    if before[-1] == '"':
        return QUOTED_VARIABLE_RE.search(before) is not None
    return before[-1] not in WORD_START


def find_unrooted_paths(script: str) -> list[tuple[int, str]]:
    """(line number, path) for each absolute system path that does not go through $DPKG_ROOT."""
    found: list[tuple[int, str]] = []
    for text, offsets, numbers in logical_lines(script):
        ignored = tool_arguments(text)
        for match in PATH_RE.finditer(text):
            if is_rooted_or_relative(text[: match.start()]):
                continue
            if any(start <= match.start() < end for start, end in ignored):
                continue
            found.append((numbers[bisect.bisect_right(offsets, match.start()) - 1], match.group()))
    return found


def maintainer_scripts(debian: Path) -> list[Path]:
    """debian/<package>.postinst and the others (and debian/postinst..., which debhelper gives the first package)."""
    return sorted(
        path for path in debian.iterdir() if path.is_file() and path.name.rpartition(".")[2] in SCRIPT_SUFFIXES
    )


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not Path(argv[1]).is_dir():
        print(f"usage: {argv[0]} DEBIAN_DIR", file=sys.stderr)
        return 2
    status = 0
    for script in maintainer_scripts(Path(argv[1])):
        for number, path in find_unrooted_paths(script.read_text(encoding="utf-8")):
            print(f"{script}:{number}: {path}")
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv))
