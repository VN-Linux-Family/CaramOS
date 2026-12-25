"""Turn the CaramOS update source on again (plan 4b Task 9): the Update Center's button on the page of `ppa-disabled`,
run as root by usr/share/caramos-ota/source/caramos-enable-source-helper through pkexec.

enable(root) looks at the files apt reads, /etc/apt/sources.list and sources.list.d/*.list and *.sources:
1. When apt already reads an enabled source of the CaramOS PPA → NOTHING.
2. Else one entry that is switched off comes on → ENABLED. In a deb822 file, `Enabled: no` (any of apt's words for no)
   becomes `Enabled: yes` in a stanza of type deb whose only address is the PPA's. In a one-line file, `#deb <the
   PPA> ...` becomes `deb <the PPA> ...`. The address is compared as a whole, up to the next `/`, space or end: the
   test PPA's (caram-os-test) begins with it and stays as it is, except on a trial version, whose source the test PPA
   is (handover.source_state() has the same rule). Only an
   entry that can work comes on: with the suite and the components of the package's own source, a key (Signed-By)
   that is there, and amd64 among its architectures when it names some. Every other byte of the file stays; deb-src,
   other archives and a stanza that names another archive besides the PPA are left alone. The file keeps its mode and
   owner. One entry only, the package's own file first, then deb822 files, then one-line files: two enabled entries of
   one archive with different Signed-By stop apt for every archive.
3. Else the package's own source, the copy SHIPPED that debian/rules makes of etc/apt/sources.list.d/caramos-ppa.sources,
   is written at TARGET (a file renamed *.disabled, which apt does not read, stays beside it) → WRITTEN. A link there
   is replaced, never followed. A file there is replaced only when it names no other archive than the PPA (switched
   off in a way step 2 does not undo: commented out, deb-src only, empty); one that names another archive stays, and
   so does a link to such a file: apt would no longer read that archive.

apt judges every change of 2 and 3 before anything is written (apt_accepts): one entry that apt cannot read, or two that
contradict each other, stop apt for every archive, and nobody notices a broken entry while it is switched off. What apt
refuses is skipped and the next possibility tried; when none passes, SourceError, and the computer stays as it is.
Where apt refuses the files already, before the change, a change that mends them comes first; else one that apt takes
together with the files that name the PPA (another archive's broken file is no obstacle, and it is not made worse).

Nothing here reads the environment, and nothing is written through a symbolic link: a file that is a link is never
edited (apt reads it, so it counts in step 1). Each write is a new file in the same folder, renamed over the old one.
What apt says is never read, and no error names an address: the log goes with a request for help, and the address of a
private archive can hold a password.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

from . import trial
from .constants import PPA_PATTERN

HELPER = "/usr/share/caramos-ota/source/caramos-enable-source-helper"
SHIPPED = Path("usr/share/caramos-ota/source/caramos-ppa.sources")
TARGET = Path("etc/apt/sources.list.d/caramos-ppa.sources")
APT_FOLDER = Path("etc/apt")
SOURCES_LIST = APT_FOLDER / "sources.list"
SOURCES_DIR = APT_FOLDER / "sources.list.d"

ENABLED = "enabled"
WRITTEN = "written"
NOTHING = "nothing"
# The second word that HELPER prints, after enable()'s: whether the check for new versions was started.
CHECKING = "checking"
LATER = "later"

APT_GET = "/usr/bin/apt-get"
# Where apt's private copy of the sources lies, for the moment of the question: in memory, and only root writes there.
PRIVATE = Path("/run")
# The environment of the programs that the root side runs: fixed, nothing of the caller's.
COMMAND_ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}
APT_SECONDS = 30

# apt's words for false (StringToBool).
NO = frozenset({"no", "false", "without", "off", "disable", "0"})
# The PPA's address as a whole, after the scheme: the test PPA's begins with it.
ADDRESS = re.compile(re.escape(PPA_PATTERN) + r"(?=/|$)")
# On a trial version (caramos_ota.trial) the test PPA is the computer's source, and the PPA too, as in
# handover.source_state(): the button turns on what the Update Center counts.
TRIAL_ADDRESS = re.compile(re.escape(PPA_PATTERN) + r"(?:-test)?(?=/|$)")
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\]]+")
# The names apt reads in sources.list.d: it skips any other, such as "caramos-ppa (copy).sources". apt 2.8 takes a colon
# anywhere, the first place too ("a:b.list", ":x.list"), and no dot first.
READ_BY_APT = re.compile(r"[A-Za-z0-9_:-][A-Za-z0-9_.:-]*\.(?:list|sources)")
# A one-line source: deb, the options in brackets, the address; or the same commented out.
LINE = re.compile(r"^[ \t]*deb[ \t]+(?:\[(?P<options>[^\]]*)\][ \t]+)?(?P<uri>\S+)[ \t]+(?P<rest>\S.*)")
COMMENTED = re.compile(r"^[ \t]*#[# \t]*(?=deb[ \t])")
# The address of any one-line source, and the field with a deb822 source's.
ANY_LINE = re.compile(r"deb(?:-src)?[ \t]+(?:\[[^\]]*\][ \t]+)?(\S+)")
URIS = re.compile(r"uris[ \t]*:(.*)", re.IGNORECASE)
FIELD = re.compile(r"[A-Za-z][A-Za-z0-9-]*[ \t]*:(?:[ \t]|$)")
EMBEDDED_KEY = "-----BEGIN PGP PUBLIC KEY BLOCK-----"
# The PPA builds for amd64 (and all) only: an entry that apt reads for other architectures brings nothing.
ARCHITECTURE = "amd64"


class SourceError(Exception):
    """The source cannot be turned on without touching what is not ours; nothing was written."""


def ours(uri: str, address: re.Pattern[str] = ADDRESS) -> bool:
    """The address is the CaramOS PPA's, as a whole (address: TRIAL_ADDRESS on a trial version)."""

    match = SCHEME.match(uri)
    return match is not None and address.match(uri, match.end()) is not None


def address_of(root: Path) -> re.Pattern[str]:
    """The addresses that count as the CaramOS source on the computer under root."""

    return TRIAL_ADDRESS if trial.number(root) else ADDRESS


def _lines(text: str) -> list[str]:
    """The lines with their ends. Only a line feed ends one, as for apt; str.splitlines() knows more."""

    return re.findall(r"[^\n]*\n|[^\n]+", text)


def _list_line_on(line: str, address: re.Pattern[str]) -> bool:
    match = LINE.match(line)
    return match is not None and ours(match.group("uri"), address)


def _stanzas(lines: list[str]) -> list[list[int]]:
    """The deb822 stanzas of a file: the indexes of their lines, split at empty lines. A line with only a space does
    not end a stanza for apt (2.8.4)."""

    stanzas: list[list[int]] = [[]]
    for index, line in enumerate(lines):
        if not line.rstrip("\r\n"):
            if stanzas[-1]:
                stanzas.append([])
            continue
        stanzas[-1].append(index)
    return [stanza for stanza in stanzas if stanza]


Fields = dict[str, tuple[str, list[int]]]


def _fields(lines: list[str], stanza: list[int]) -> Fields:
    """field (lower case) → (value, the lines that it stands on); comments skipped, continuation lines joined. A field
    set twice has its last value, as for apt, and the lines of both."""

    fields: Fields = {}
    key = ""
    for index in stanza:
        line = lines[index].rstrip("\r\n")
        if line.startswith("#"):
            continue
        if line[:1] in (" ", "\t"):
            if key and line.strip():
                value, where = fields[key]
                fields[key] = (f"{value} {line.strip()}".strip(), [*where, index])
            continue
        if ":" not in line:
            key = ""
            continue
        name, _, value = line.partition(":")
        key = name.strip().lower()
        where = fields.get(key, ("", []))[1]
        fields[key] = (value.strip(), [*where, index])
    return fields


def _words(fields: Fields, name: str) -> list[str]:
    return fields.get(name, ("", []))[0].split()


def _architectures(fields: Fields, name: str) -> list[str]:
    """apt takes commas in these two fields too (`Architectures: i386,amd64`), other than in Suites."""

    return fields.get(name, ("", []))[0].replace(",", " ").split()


def _enabled(fields: Fields) -> bool:
    return fields.get("enabled", ("yes", []))[0].lower() not in NO


def _stanza_on(fields: Fields, address: re.Pattern[str]) -> bool:
    """apt reads the PPA from this stanza, whatever other address it names."""

    return "deb" in _words(fields, "types") and any(ours(uri, address) for uri in _words(fields, "uris")) and \
        _enabled(fields)


class _Shipped:
    """The package's own source: its bytes, and whether another entry gives the same packages (works())."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.address = address_of(root)
        try:
            self.data = (root / SHIPPED).read_bytes()
        except OSError as error:
            raise SourceError(f"the package's copy {root / SHIPPED} cannot be read ({error.strerror})") from error
        lines = _lines(self.data.decode("utf-8", "surrogateescape"))
        fields = _fields(lines, next(iter(_stanzas(lines)), []))
        self.suites = set(_words(fields, "suites"))
        self.components = set(_words(fields, "components"))

    def works(self, suites: list[str], components: list[str], signed_by: str,
              architectures: Sequence[str] = (), removed: Sequence[str] = ()) -> bool:
        """An entry with these can bring the updates. Else it would come on, bring nothing, and the next click would
        say that all is well. architectures: what the entry names (none: all of the computer's); removed: what it
        takes away from them."""

        return set(suites) == self.suites and self.components <= set(components) and self._key(signed_by) and \
            (not architectures or ARCHITECTURE in architectures) and ARCHITECTURE not in removed

    def _key(self, signed_by: str) -> bool:
        if EMBEDDED_KEY in signed_by:
            return True
        names = [name for name in re.split(r"[\s,]+", signed_by) if name]
        return bool(names) and all(name.startswith("/") and (self.root / name.lstrip("/")).is_file()
                                   for name in names)


def _line_works(line: str, shipped: _Shipped) -> bool:
    """A one-line source (not commented out) of the PPA that can work."""

    match = LINE.match(line)
    if match is None or not ours(match.group("uri"), shipped.address):
        return False
    signed_by, architectures, removed = "", [], []
    for option in (match.group("options") or "").split():
        name, _, value = option.partition("=")
        if name.lower() == "signed-by":
            signed_by = value.strip("\"'")
        elif name.lower() == "arch":
            architectures = value.split(",")
        elif name.lower() == "arch-":
            removed = value.split(",")
    suite, *components = match.group("rest").split("#")[0].split() or [""]
    return shipped.works([suite], components, signed_by, architectures, removed)


def _switched_on(path: Path, text: str, shipped: _Shipped) -> Iterator[str]:
    """The text with one entry of the PPA that is switched off switched on (step 2 of the module), for each such entry
    in turn."""

    lines = _lines(text)
    if path.name.endswith(".sources"):
        for stanza in _stanzas(lines):
            fields = _fields(lines, stanza)
            uris = _words(fields, "uris")
            if "deb" not in _words(fields, "types") or not uris or \
                    not all(ours(uri, shipped.address) for uri in uris) or _enabled(fields) or \
                    not shipped.works(_words(fields, "suites"), _words(fields, "components"),
                                      fields.get("signed-by", ("", []))[0], _architectures(fields, "architectures"),
                                      _architectures(fields, "architectures-remove")):
                continue
            new = list(lines)
            for index in fields["enabled"][1]:
                # Only the value: the name, the spaces around it and the end of the line stay.
                new[index] = re.sub(r"^([^:\s][^:]*:[ \t]*|[ \t]+)[^\s:]\S*", r"\1yes", lines[index], count=1)
            yield "".join(new)
    else:
        for index, line in enumerate(lines):
            commented = COMMENTED.match(line)
            if commented and _line_works(line[commented.end():], shipped):
                yield "".join([*lines[:index], line[commented.end():], *lines[index + 1:]])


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


def _on(path: Path, text: str, address: re.Pattern[str] = ADDRESS) -> bool:
    if path.name.endswith(".sources"):
        lines = _lines(text)
        return any(_stanza_on(_fields(lines, stanza), address) for stanza in _stanzas(lines))
    return any(_list_line_on(line, address) for line in _lines(text))


def _write(path: Path, data: bytes, like: os.stat_result | None = None) -> None:
    """data at path: a new file beside it, renamed over it (a link there is replaced, not followed). like: the old
    file, whose mode and owner the new one keeps; else 0644. The new file has a name of its own (two helpers at once),
    which begins with a dot: apt skips it, should a power cut leave it there."""

    descriptor, staging = tempfile.mkstemp(prefix=".caramos-enable-source-", dir=path.parent)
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
            os.unlink(staging)
        except OSError:
            pass
        raise


def _names_another(text: str, address: re.Pattern[str] = ADDRESS) -> bool:
    """The text names an archive that is not the PPA: in a URIs field, in a one-line source, commented out or not, or
    with any address outside the comments."""

    reading = False   # inside a URIs field
    for line in _lines(text):
        commented = line.lstrip(" \t").startswith("#")
        bare = line.lstrip("# \t").rstrip()
        if not bare:
            reading = reading and commented
            continue
        field, one_line = URIS.match(bare), ANY_LINE.match(bare)
        if field is not None:
            reading, words = True, field.group(1).split()
        elif reading and FIELD.match(bare) is None:
            words = bare.split()
        else:
            reading, words = False, [one_line.group(1)] if one_line is not None else []
        if not commented:
            words += URL.findall(line)
        if any(":" in word and not ours(word, address) for word in words):
            return True
    return False


def _check_replaceable(target: Path, address: re.Pattern[str] = ADDRESS) -> None:
    """SourceError unless TARGET may be written over: nothing there, or a file or a link to one that names no archive
    but the PPA; a link to anything else. The other address is not in the message (see the module)."""

    if not os.path.lexists(target):
        return
    if target.is_symlink():
        # Only read through: a link to a file that names another archive would take that archive away from apt.
        if target.is_file() and (text := _read(target)) is not None and _names_another(text, address):
            raise SourceError(f"{target} is a link to a file that also names another archive; left as it is")
        return
    if not target.is_file():
        raise SourceError(f"{target} is not a file; left as it is")
    text = _read(target)
    if text is None:
        raise SourceError(f"{target} cannot be read; left as it is")
    if _names_another(text, address):
        raise SourceError(f"{target} also names another archive; left as it is")


def apt_accepts(files: Mapping[str, bytes]) -> bool:
    """Whether the real apt can read these sources (path below /etc/apt → bytes), asked with a private copy: a folder
    that only root can read, as an address can hold a password. apt's words go nowhere. SourceError when it gave no
    answer. As a function of the module, so that the tests can put another in its place."""

    try:
        with tempfile.TemporaryDirectory(prefix="caramos-enable-source-", dir=PRIVATE) as folder:
            main, parts = Path(folder, SOURCES_LIST.name), Path(folder, SOURCES_DIR.name)
            parts.mkdir(mode=0o700)
            main.write_bytes(b"")
            for name, data in files.items():
                Path(folder, name).write_bytes(data)
            code = subprocess.run([APT_GET, "-o", f"Dir::Etc::sourcelist={main}", "-o",
                                   f"Dir::Etc::sourceparts={parts}", "indextargets"], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=COMMAND_ENV,
                                  timeout=APT_SECONDS, check=False).returncode
    except subprocess.TimeoutExpired as error:
        raise SourceError(f"apt did not say within {APT_SECONDS} seconds whether it can read the sources") from error
    except OSError as error:
        raise SourceError(f"apt could not be asked whether it can read the sources ({error.strerror})") from error
    if code not in (0, 100):
        raise SourceError(f"apt did not say whether it can read the sources (exit code {code})")
    return code == 0


def _texts(root: Path) -> dict[Path, str]:
    return {path: text for path in _files(root) if path.is_file() and (text := _read(path)) is not None}


def _bytes(root: Path, texts: Mapping[Path, str]) -> dict[str, bytes]:
    """The files as apt_accepts() takes them."""

    return {str(path.relative_to(root / APT_FOLDER)): text.encode("utf-8", "surrogateescape")
            for path, text in texts.items()}


def apt_reads(root: Path = Path("/")) -> bool:
    """apt can read the sources as they are now; SourceError when it gave no answer."""

    return apt_accepts(_bytes(root, _texts(root)))


def enable(root: Path = Path("/")) -> str:
    """Turn the CaramOS PPA's source on (see the module): ENABLED, WRITTEN or NOTHING. SourceError or OSError when it
    could not; a file is then either as it was or whole."""

    texts = _texts(root)
    address = address_of(root)
    if any(_on(path, text, address) for path, text in texts.items()):
        return NOTHING
    shipped, target = _Shipped(root), root / TARGET

    # The package's own file, then deb822 files, then one-line files, by name among themselves; then the shipped copy.
    changes: list[tuple[Path, bytes, str]] = []
    for path in sorted(texts, key=lambda path: (path != target, path.suffix != ".sources")):
        if not path.is_symlink():
            changes += [(path, new.encode("utf-8", "surrogateescape"), ENABLED)
                        for new in _switched_on(path, texts[path], shipped) if _on(path, new, address)]
    refusal = SourceError("apt would not be able to read its sources any more; nothing was changed")
    try:
        _check_replaceable(target, address)
        changes.append((target, shipped.data, WRITTEN))
    except SourceError as error:
        refusal = error

    files = _bytes(root, texts)
    chosen = _first_accepted(root, files, changes)
    if chosen is None and changes and not apt_accepts(files):
        # apt refuses the files already, and no change mends them: another archive's file is broken. It keeps nobody
        # from the CaramOS source, which has to agree only with the files that name the PPA.
        chosen = _first_accepted(root, {name: data for name, data in files.items() if PPA_PATTERN.encode() in data},
                                 changes)
    if chosen is None:
        raise refusal
    path, data, result = chosen
    if result == ENABLED:
        _write(path, data, path.stat())
        return ENABLED
    folder = target.parent
    if not os.path.lexists(folder):
        folder.mkdir(parents=True, mode=0o755)
        os.chmod(folder, 0o755)
    _write(target, data)
    return WRITTEN


def _first_accepted(root: Path, files: Mapping[str, bytes],
                    changes: list[tuple[Path, bytes, str]]) -> tuple[Path, bytes, str] | None:
    """The first change that apt accepts together with files."""

    for change in changes:
        path, data, _result = change
        if apt_accepts({**files, str(path.relative_to(root / APT_FOLDER)): data}):
            return change
    return None
