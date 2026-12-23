"""Turn the CaramOS update source on again (plan 4b Task 9): the Update Center's button on the page of `ppa-disabled`,
run as root by usr/share/caramos-ota/source/caramos-enable-source-helper through pkexec.

enable(root) looks at the files apt reads, /etc/apt/sources.list and sources.list.d/*.list and *.sources:
1. When apt already reads an enabled source of the CaramOS PPA → NOTHING.
2. Else one entry that is switched off comes on → ENABLED. In a deb822 file, `Enabled: no` (any of apt's words for no)
   becomes `Enabled: yes` in a stanza of type deb whose only address is the PPA's. In a one-line file, `#deb <the
   PPA> ...` becomes `deb <the PPA> ...`. The address is compared as a whole, up to the next `/`, space or end: the
   test PPA's (caram-os-test) begins with it and stays as it is (handover.source_state() has the same rule). Every
   other byte of the file stays; deb-src, other archives and a stanza that names another archive besides the PPA are
   left alone. The file keeps its mode and owner. One entry only, the package's own file first, then deb822 files, then
   one-line files: two enabled entries of one archive with different Signed-By stop apt for every archive.
3. Else the package's own source, the copy SHIPPED that debian/rules makes of etc/apt/sources.list.d/caramos-ppa.sources,
   is written at TARGET (a file renamed *.disabled, which apt does not read, stays beside it) → WRITTEN. A link there
   is replaced, never followed. A file there is replaced only when it names no other address than the PPA's (switched
   off in a way step 2 does not undo: commented out, deb-src only, empty); one that names another archive stays, and
   SourceError says why: when in doubt the computer stays as it is.

Nothing here reads the environment, and nothing is written through a symbolic link: a file that is a link is never
edited (apt reads it, so it counts in step 1). Each write is a new file in the same folder, renamed over the old one.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .constants import PPA_PATTERN

HELPER = "/usr/share/caramos-ota/source/caramos-enable-source-helper"
SHIPPED = Path("usr/share/caramos-ota/source/caramos-ppa.sources")
TARGET = Path("etc/apt/sources.list.d/caramos-ppa.sources")
SOURCES_LIST = Path("etc/apt/sources.list")
SOURCES_DIR = Path("etc/apt/sources.list.d")

ENABLED = "enabled"
WRITTEN = "written"
NOTHING = "nothing"

# apt's words for false (StringToBool).
NO = frozenset({"no", "false", "without", "off", "disable", "0"})
# The PPA's address as a whole, after the scheme: the test PPA's begins with it.
ADDRESS = re.compile(re.escape(PPA_PATTERN) + r"(?=/|$)")
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\]]+")
# The names apt reads in sources.list.d: it skips any other, such as "caramos-ppa (copy).sources".
READ_BY_APT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?:list|sources)")
# A one-line source: deb, the options in brackets, the address; or the same commented out.
LINE = re.compile(r"^(?P<lead>[ \t]*)deb[ \t]+(?:\[[^\]]*\][ \t]+)?(?P<uri>\S+)[ \t]+\S")
COMMENTED = re.compile(r"^[ \t]*#[# \t]*(?=deb[ \t])")


class SourceError(Exception):
    """The source cannot be turned on without touching what is not ours; nothing was written."""


def ours(uri: str) -> bool:
    """The address is the CaramOS PPA's, as a whole."""

    match = SCHEME.match(uri)
    return match is not None and ADDRESS.match(uri, match.end()) is not None


def _lines(text: str) -> list[str]:
    """The lines with their ends. Only a line feed ends one, as for apt; str.splitlines() knows more."""

    return re.findall(r"[^\n]*\n|[^\n]+", text)


def _list_line_on(line: str) -> bool:
    match = LINE.match(line)
    return match is not None and ours(match.group("uri"))


def _stanzas(lines: list[str]) -> list[list[int]]:
    """The deb822 stanzas of a file: the indexes of their lines, split at blank lines."""

    stanzas: list[list[int]] = [[]]
    for index, line in enumerate(lines):
        if not line.strip():
            if stanzas[-1]:
                stanzas.append([])
            continue
        stanzas[-1].append(index)
    return [stanza for stanza in stanzas if stanza]


def _fields(lines: list[str], stanza: list[int]) -> dict[str, tuple[str, list[int]]]:
    """field (lower case) → (value, the lines that set it); comments skipped, continuation lines joined."""

    fields: dict[str, tuple[str, list[int]]] = {}
    key = ""
    for index in stanza:
        line = lines[index].rstrip("\r\n")
        if line.startswith("#"):
            continue
        if line[:1] in (" ", "\t"):
            if key:
                value, where = fields[key]
                fields[key] = (f"{value} {line.strip()}", where)
            continue
        if ":" not in line:
            key = ""
            continue
        name, _, value = line.partition(":")
        key = name.strip().lower()
        where = fields.get(key, ("", []))[1]
        fields[key] = (value.strip(), [*where, index])
    return fields


def _our_stanza(fields: dict[str, tuple[str, list[int]]]) -> bool:
    uris = fields.get("uris", ("", []))[0].split()
    return "deb" in fields.get("types", ("", []))[0].split() and bool(uris) and all(ours(uri) for uri in uris)


def _stanza_on(fields: dict[str, tuple[str, list[int]]]) -> bool:
    return _our_stanza(fields) and fields.get("enabled", ("yes", []))[0].lower() not in NO


def _switched_on(path: Path, text: str) -> str:
    """The text with its first entry of the PPA that is switched off switched on (step 2 of the module); the same text
    when there is none."""

    lines = _lines(text)
    if path.name.endswith(".sources"):
        for stanza in _stanzas(lines):
            fields = _fields(lines, stanza)
            value, where = fields.get("enabled", ("yes", []))
            if _our_stanza(fields) and value.lower() in NO:
                for index in where:
                    # Only the value: the name, the spaces around it and the end of the line stay.
                    lines[index] = re.sub(r"^([^:]*:[ \t]*)\S+", r"\1yes", lines[index], count=1)
                break
    else:
        for index, line in enumerate(lines):
            commented = COMMENTED.match(line)
            if commented and _list_line_on(line[commented.end():]):
                lines[index] = line[commented.end():]
                break
    return "".join(lines)


def _read(path: Path) -> str | None:
    try:
        return path.read_bytes().decode("utf-8", "surrogateescape")
    except OSError:
        return None


def _files(root: Path) -> list[Path]:
    """The files apt reads: sources.list, then sources.list.d/*.list and *.sources, by name."""

    files = [root / SOURCES_LIST]
    folder = root / SOURCES_DIR
    try:
        files += sorted(path for path in folder.iterdir() if READ_BY_APT.fullmatch(path.name))
    except OSError:
        pass
    return files


def _on(path: Path, text: str) -> bool:
    if path.name.endswith(".sources"):
        lines = _lines(text)
        return any(_stanza_on(_fields(lines, stanza)) for stanza in _stanzas(lines))
    return any(_list_line_on(line) for line in _lines(text))


def _write(path: Path, data: bytes, like: os.stat_result | None = None) -> None:
    """data at path: a new file beside it, renamed over it (a link there is replaced, not followed). like: the old
    file, whose mode and owner the new one keeps; else 0644."""

    staging = path.with_name(f".{path.name}.caramos-enable")
    try:
        staging.unlink()
    except FileNotFoundError:
        pass
    descriptor = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            if like is not None:
                if (like.st_uid, like.st_gid) != (os.geteuid(), os.getegid()):
                    os.fchown(handle.fileno(), like.st_uid, like.st_gid)
                os.fchmod(handle.fileno(), like.st_mode & 0o7777)
            else:
                os.fchmod(handle.fileno(), 0o644)
            os.fsync(handle.fileno())
        os.replace(staging, path)
    except BaseException:
        try:
            staging.unlink()
        except OSError:
            pass
        raise


def _check_replaceable(target: Path) -> None:
    """SourceError unless TARGET may be written over: nothing there, a link, or a file that names no address but the
    PPA's. The other address is not in the message, which goes into the log: a private archive's can hold a password."""

    if target.is_symlink() or not os.path.lexists(target):
        return
    if not target.is_file():
        raise SourceError(f"{target} is not a file; left as it is")
    text = _read(target)
    if text is None:
        raise SourceError(f"{target} cannot be read; left as it is")
    if not all(ours(address) for address in URL.findall(text)):
        raise SourceError(f"{target} also names another archive; left as it is")


def enable(root: Path = Path("/")) -> str:
    """Turn the CaramOS PPA's source on (see the module): ENABLED, WRITTEN or NOTHING. SourceError or OSError when it
    could not; a file is then either as it was or whole."""

    texts = {path: text for path in _files(root) if path.is_file() and (text := _read(path)) is not None}
    if any(_on(path, text) for path, text in texts.items()):
        return NOTHING
    # The package's own file, then deb822 files, then one-line files; by name among themselves.
    for path in sorted(texts, key=lambda path: (path != root / TARGET, path.suffix != ".sources")):
        new = _switched_on(path, texts[path])
        if not path.is_symlink() and _on(path, new):
            _write(path, new.encode("utf-8", "surrogateescape"), path.stat())
            return ENABLED

    try:
        data = (root / SHIPPED).read_bytes()
    except OSError as error:
        raise SourceError(f"the package's copy {root / SHIPPED} cannot be read ({error.strerror})") from error
    target = root / TARGET
    _check_replaceable(target)
    folder = target.parent
    if not os.path.lexists(folder):
        folder.mkdir(parents=True, mode=0o755)
        os.chmod(folder, 0o755)
    _write(target, data)
    return WRITTEN
