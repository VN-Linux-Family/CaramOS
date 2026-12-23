"""The pack of seeds: one tar.xz with index.json (`<release>-<edition>` -> Seed) and blobs/<sha256>.

The same seeds give the same bytes, in whatever order and whenever they were added: names sorted, no times, no owners.
A content is stored once, however many seeds hold it. Large files, pictures and programs keep their checksum only:
a migration asks whether they are there, and never reads them. So does every file for which licences.tsv names no
licence, because the pack lies in a public repository, and every content that checksum-only.tsv names.

Needs only the standard library, and nothing else of this folder, so that the replay can use it inside its container.
"""

from __future__ import annotations

import fcntl
import fnmatch
import hashlib
import io
import json
import lzma
import os
import re
import tarfile
import tempfile
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import NamedTuple

INDEX = "index.json"
BLOBS = "blobs/"
LICENCES = Path(__file__).with_name("licences.tsv")
CHECKSUM_ONLY = Path(__file__).with_name("checksum-only.tsv")
MAX_CONTENT = 1 << 20
WITHOUT_CONTENT = (".png", ".jpg", ".jpeg", ".svg", ".gif", ".ico", ".gresource")
ELF = b"\x7fELF"
EMPTY = hashlib.sha256(b"").hexdigest()
# What unpack() writes where the pack has no content: this and the sha256 of the original, one line.
STAND_IN = "caramos-seed-stand-in "


@dataclass(frozen=True)
class Seed:
    """What one image held. `files`: path -> sha256, mode (octal text), dpkg's owner and recorded md5, None when no
    package owns the file, and text, whether a migration could want to read it (is_text). `links`: path -> target.
    `dirs`: folders to create although no file of them is here."""

    release: str
    edition: str
    iso_bytes: int
    source: str
    fetched_bytes: int
    files: dict[str, dict[str, str | bool | None]]
    links: dict[str, str]
    dirs: list[str]
    packages: dict[str, str]

    @property
    def key(self) -> str:
        return f"{self.release}-{self.edition}"


class SeedError(RuntimeError):
    """An image, a tool or the pack did not give what a seed needs."""


class Added(NamedTuple):
    """What a person has to look at after add(). `unknown`: the packages, and the files of no package, whose content
    stays out only because licences.tsv has no row for them. `by_pattern`: the files whose content came in by a row with
    a * and by no other, which nobody may have looked at; True when no other seed has this content at this path.
    `lacking`: seed -> files whose content stayed out when it was added and may come in now, because licences.tsv or
    another seed changed. The pack does not have them, so those seeds have to be extracted again."""

    unknown: list[str]
    by_pattern: dict[str, bool]
    lacking: dict[str, list[str]]


class ChecksumOnly(NamedTuple):
    """A content that the repository keeps only the checksum of. `release` and `migration`: what makes it again out of
    the file that dpkg records, both "" when no released migration makes it at once."""

    path: str
    sha256: str
    release: str
    migration: str


def as_json(seed: Seed) -> dict[str, object]:
    return asdict(seed)


def read_licences(file: Path) -> dict[str, str]:
    """licences.tsv: package, or path with * for any characters -> licence; "-" for a path that stays out."""
    licences = {}
    for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        what, *columns = line.split("\t")
        is_path = what.startswith("/")
        if len(columns) != 1 + is_path or not all(column.strip() for column in columns) or (
                columns[0] == "-" and not is_path):
            raise ValueError(f"{file.name}, line {number}: not <package>TAB<licence>, nor "
                             f"<path>TAB<licence or ->TAB<whose>: {line}")
        if what in licences:
            raise ValueError(f"{file.name}, line {number}: {what} a second time")
        licences[what] = columns[0]
    return licences


def read_checksum_only(file: Path) -> dict[str, ChecksumOnly]:
    """checksum-only.tsv: sha256 -> its row."""
    found = {}
    for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        columns = line.split("\t")
        source = ["", ""] if columns[2:3] == ["-"] else "".join(columns[2:3]).split(" ")
        if len(columns) != 4 or not columns[0].startswith("/") or not re.fullmatch(r"[0-9a-f]{64}", columns[1]) \
                or len(source) != 2 or not columns[3].strip() or columns[1] in found:
            raise ValueError(f"{file.name}, line {number}: not <path>TAB<sha256>TAB<release> <migration>, or -, "
                             f"TAB<reason>, or a checksum a second time: {line}")
        found[columns[1]] = ChecksumOnly(columns[0], columns[1], *source)
    return found


def _row(path: str, owner: str | None, licences: dict[str, str]) -> str | None:
    """The row that decides about a file: a path that stays out, then its package, then its own path, then a pattern."""
    found = [what for what in licences if what.startswith("/") and fnmatch.fnmatchcase(path, what)]
    for what in found:
        if licences[what] == "-":
            return what
    if owner:
        return owner if owner in licences else None
    return path if path in found else next(iter(found), None)


def licence(path: str, owner: str | None, licences: dict[str, str]) -> str | None:
    """The licence of a file's content; "-" when a row keeps it out, None when no row names one."""
    row = _row(path, owner, licences)
    return licences[row] if row else None


def is_text(path: str, content: bytes) -> bool:
    """Whether a migration could want to read it: no large file, no picture, no program."""
    return len(content) <= MAX_CONTENT and not path.endswith(WITHOUT_CONTENT) and not content.startswith(ELF)


def keeps_content(path: str, entry: dict[str, str | bool | None], content: bytes, licences: dict[str, str]) -> bool:
    return is_text(path, content) and licence(path, entry["owner"], licences) not in (None, "-")


def _inside(root: Path, path: str) -> Path:
    """Where the absolute path of a seed lies under root; ValueError for one that is not plain."""
    parts = PurePosixPath(path).parts
    if len(parts) < 2 or parts[0] != "/" or ".." in parts:
        raise ValueError(f"not an absolute path of a seed: {path!r}")
    return root.joinpath(*parts[1:])


def _member(archive: tarfile.TarFile, name: str, content: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(content)
    archive.addfile(info, io.BytesIO(content))


def _write(pack: Path, seeds: dict[str, Seed], blobs: dict[str, bytes]) -> None:
    """Replace the pack. Only the holder of its lock comes here, so another temporary file is that of a killed one."""
    for path in pack.parent.iterdir():
        if path.name.startswith(f".{pack.name}."):
            path.unlink()
    index = json.dumps({key: as_json(seed) for key, seed in seeds.items()}, sort_keys=True, separators=(",", ":"))
    descriptor, name = tempfile.mkstemp(prefix=f".{pack.name}.", dir=pack.parent)
    try:
        with os.fdopen(descriptor, "wb") as raw:
            with lzma.open(raw, "wb", preset=9) as packed:
                with tarfile.open(fileobj=packed, mode="w", format=tarfile.USTAR_FORMAT) as archive:
                    _member(archive, INDEX, index.encode())
                    for checksum in sorted(blobs):
                        _member(archive, BLOBS + checksum, blobs[checksum])
            raw.flush()
            os.fsync(raw.fileno())
        os.chmod(name, 0o644)
        os.replace(name, pack)
    except BaseException:
        os.unlink(name)
        raise


@contextmanager
def _whole(pack: Path) -> Iterator[None]:
    """What Python's modules say of a pack that is cut short or damaged, as an error that names it."""
    try:
        yield
    except (EOFError, lzma.LZMAError, tarfile.TarError, json.JSONDecodeError) as error:
        raise SeedError(f"{pack}: cut short, or no pack of seeds: {error or type(error).__name__}") from error


def _index(pack: Path, archive: tarfile.TarFile) -> dict[str, Seed]:
    first = archive.next()  # written first, so the contents need not be read
    if first is None or first.name != INDEX:
        raise SeedError(f"{pack}: does not begin with {INDEX}")
    return {key: Seed(**fields) for key, fields in json.load(archive.extractfile(first)).items()}


def _read(pack: Path) -> tuple[dict[str, Seed], dict[str, bytes]]:
    """The index and the contents, from one open file: a writer may put another pack in its place meanwhile."""
    # Not tarfile's stream mode "r|xz": when a pack is cut between two members, that takes the cut for the end.
    with _whole(pack), pack.open("rb") as raw, lzma.open(raw) as packed, \
            tarfile.open(fileobj=packed, mode="r:") as archive:
        seeds = _index(pack, archive)
        members = iter(archive.next, None)  # those after the index
        blobs = {member.name.removeprefix(BLOBS): archive.extractfile(member).read() for member in members}
        packed.read()  # to the end of the xz stream: EOFError when the last bytes of the pack are not there
        return seeds, blobs


def load(pack: Path) -> dict[str, Seed]:
    with _whole(pack), tarfile.open(pack, "r|xz") as archive:
        return _index(pack, archive)


@contextmanager
def _alone(pack: Path) -> Iterator[None]:
    """One writer at a time, across processes. The lock is on the pack's folder, so no lock file is left behind."""
    folder = os.open(pack.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX)
        yield
    finally:
        os.close(folder)


def add(pack: Path, seed: Seed, tree: Path) -> Added:
    """Put a seed into the pack, in the place of an older one with its key. `tree`: the folder it was extracted to.
    Several processes may add at the same time: each waits for the one before it."""
    licences = read_licences(LICENCES)
    new, unknown = {}, set()
    for path in (*seed.files, *seed.links, *seed.dirs):
        _inside(tree, path)
    for path, entry in seed.files.items():
        content = _inside(tree, path).read_bytes()
        if hashlib.sha256(content).hexdigest() != entry["sha256"]:
            raise ValueError(f"{path} is not the file the seed was made from")
        if keeps_content(path, entry, content, licences):
            new[entry["sha256"]] = content
        elif is_text(path, content) and licence(path, entry["owner"], licences) is None:
            unknown.add(entry["owner"] or path)
    with _alone(pack):  # from the read to the rename, or the seeds of others are lost
        seeds, blobs = _read(pack) if pack.exists() else ({}, {})
        seeds[seed.key] = seed
        blobs |= new
        # Bytes that stay out at one path stay out at every other one. Not the empty file's: it is nobody's work.
        barred = {
            entry["sha256"] for each in seeds.values() for path, entry in each.files.items()
            if licence(path, entry["owner"], licences) == "-"
        } - {EMPTY} | set(read_checksum_only(CHECKSUM_ONLY))
        # What only a replaced seed held goes, so that the pack does not depend on its history.
        needed = {
            entry["sha256"] for each in seeds.values() for path, entry in each.files.items()
            if entry["sha256"] in blobs and keeps_content(path, entry, blobs[entry["sha256"]], licences)
        } - barred
        _write(pack, seeds, {checksum: blobs[checksum] for checksum in needed})
    others = [each for key, each in seeds.items() if key != seed.key]
    by_pattern = {
        path: all(path not in each.files or each.files[path]["sha256"] != entry["sha256"] for each in others)
        for path, entry in sorted(seed.files.items())
        if entry["sha256"] in needed and keeps_content(path, entry, blobs[entry["sha256"]], licences)
        and "*" in _row(path, entry["owner"], licences)
    }
    lacking = {
        key: paths for key, each in sorted(seeds.items()) if (paths := sorted(
            path for path, entry in each.files.items()
            if entry["text"] and entry["sha256"] not in needed | barred
            and licence(path, entry["owner"], licences) not in (None, "-")
        ))
    }
    return Added(sorted(unknown), by_pattern, lacking)


def is_program(file: Path) -> bool:
    """An executable file that is no stand-in of another seed."""
    if not file.is_file() or not file.stat().st_mode & 0o111:
        return False
    with file.open("rb") as start:
        return start.read(len(STAND_IN)) != STAND_IN.encode()


def unpack(pack: Path, key: str, out: Path, *, leave: Collection[str] = ()) -> list[str]:
    """Write a seed below `out`, which may already hold a system. Returns the files the pack has only a checksum of.
    For each it writes a stand-in, the line `caramos-seed-stand-in <sha256>`; never an empty file, because some real
    files are empty. A program that is there already stays, so that a container keeps its own; so do the paths in
    `leave`, which Docker mounts into it and nobody can replace."""
    seeds, blobs = _read(pack)
    seed = seeds[key]
    without_content = []
    for path in seed.dirs:
        _inside(out, path).mkdir(parents=True, exist_ok=True)
    for path, entry in sorted(seed.files.items()):
        if path in leave:
            continue
        target = _inside(out, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        content = blobs.get(entry["sha256"])
        if content is None:
            without_content.append(path)
            if is_program(target):
                continue
            content = f"{STAND_IN}{entry['sha256']}\n".encode()
        target.unlink(missing_ok=True)  # never written through a link
        target.write_bytes(content)
        target.chmod(int(entry["mode"], 8))
    for path, destination in seed.links.items():
        target = _inside(out, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        target.symlink_to(destination)
    return without_content
