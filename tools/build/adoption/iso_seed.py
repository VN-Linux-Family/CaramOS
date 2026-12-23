#!/usr/bin/env python3
"""iso-seed: the small part of a released ISO that migrations read or CaramOS wrote ("seed"), and what CaramOS put
into an image without any list knowing it (docs/caramos-1.7-packages/plan-phase-2b.md, Task 6; README.md here).

  iso_seed.py add --iso FILE --release V --edition E          a seed from a local ISO, into the pack
  iso_seed.py fetch --release V --edition E [--base-url URL]  the same through HTTP ranges, without a download
  iso_seed.py unlisted --iso FILE --mint FILE                 files of a CaramOS image that nobody lists (exit 1)

The ISO is read in place: xorriso finds the squashfs, unsquashfs reads it at its offset. No root is needed.
Nothing here runs on users' machines.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import posixpath
import re
import stat
import subprocess
import sys
import tempfile
import urllib.parse
from bisect import bisect_left
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
for folder in (HERE.parent, HERE.parents[1] / "qa"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))  # python3 -I leaves the script's own directory out of sys.path

import file_owners  # noqa: E402
from adoption import http_range, seed_pack  # noqa: E402
from adoption.seed_pack import SeedError  # noqa: E402

REPO = HERE.parents[2]
PACK = HERE / "iso-seeds.tar.xz"
IGNORED = HERE / "ignored-paths.txt"
TAKEOVER = REPO / "docs/caramos-1.7-packages/research/takeover-paths.txt"
LEFTOVERS = REPO / "packages/caramos-desktop/data/leftovers"
MIGRATIONS = "caramos_ota_update"  # the package that holds the migrations and the modules they share
HISTORY = f"packages/caramos-ota/usr/lib/python3/dist-packages/{MIGRATIONS}"

# Taken whole.
SEED_DIRS = (
    *(f"/etc/{name}" for name in (
        "dconf", "skel", "xdg", "apt/sources.list.d", "apt/keyrings", "X11/Xsession.d", "default", "profile.d",
        "lightdm", "firefox", "systemd", "linuxmint", "caramos-app-center",
    )),
    *(f"/usr/local/{name}" for name in ("bin", "sbin", "libexec", "share/applications", "share/dbus-1")),
    *(f"/usr/share/{name}" for name in (
        "glib-2.0/schemas", "applications", "nemo/actions", "cinnamon-background-properties",
        "xfce4/panel/plugins",
    )),
    "/var/lib/lightdm/.config",
    "/usr/share/mint-artwork/xfce",  # what /etc/xdg/xdg-xfce links to: Mint's defaults of an Xfce session
    # The applets whose code a migration patches.
    *(f"/usr/share/cinnamon/applets/{name}" for name in (
        "Cinnamenu@json", "calendar@cinnamon.org", "grouped-window-list@cinnamon.org", "systray@cinnamon.org",
    )),
)
SEED_FILES = (
    "/usr/bin/caramos-theme-apply", "/var/lib/caramos-ota/migrations.json", "/var/lib/caramos-ota/state.json",
    # What migrations look for by a path that they put together from parts, where literal_paths() does not see it. The
    # replay (Task 7) found each of them: the migration left its work out.
    "/usr/share/icons/Bibata-Modern-Classic/cursors/left_ptr",  # 20261215130000
    "/usr/share/dbus-1/services/org.flameshot.Flameshot.service",  # 20261215220000
    *(f"/usr/lib/systemd/system/{unit}" for unit in (  # 20261010120100, 20261119100200, 20261215150000
        "cups-browsed.service", "earlyoom.service", "fwupd-refresh.timer", "kerneloops.service", "ModemManager.service",
    )),
)
# Where dpkg overwrites whatever is there: never taken whole, only a path below that somebody named. After the first
# line, large folders that nobody asks for: Mint's own catalogs, which the 1.7 packages leave as Mint ships them; the
# weather applet but for its po/, which is all the replay needs (its code has its author's key for a weather service in
# it, and four of its icons may not be passed on); and 72 MB of wallpapers of an extension that the packages leave.
BULK = tuple(f"/usr/share/{name}" for name in (
    "icons", "themes", "fonts", "backgrounds", "plymouth", "ubiquity-slideshow",
    "linuxmint/locale",
    *(f"cinnamon/applets/weather@mockturtl/{name}" for name in ("3.0", "3.8", "icons", "arrow-icons")),
    "cinnamon/extensions/cinnamon-dynamic-wallpaper@TobiZog/5.4/res/images",
))
# Never read out of an image, neither the path nor anything below it, whoever names it.
DENIED = (
    "/etc/passwd", "/etc/passwd-", "/etc/group", "/etc/group-", "/etc/shadow", "/etc/shadow-", "/etc/gshadow",
    "/etc/gshadow-", "/etc/machine-id", "/var/lib/dbus/machine-id", "/etc/ssh",
    "/etc/NetworkManager/system-connections", "/etc/veyon/keys",
)
ADMINDIR = "/var/lib/dpkg"
# Written when a package is configured, for every Python file; never anybody's own content.
BYTE_CODE = "/__pycache__/"

LLS_LINE = re.compile(
    r"^(?P<kind>\S)\S{9}\s+\S+\s+(?P<size>\d+,\s*\d+|\d+)\s+(?P<time>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (?P<path>.*)$"
)
# In ignored-paths.txt: how the reason begins for what a hook of the ISO build downloads.
FETCHED = "fetched:"
# How CaramOS names what it adds to a folder of somebody else.
CARAMOS_NAME = re.compile(r"caramos|fcitx-lotus", re.IGNORECASE)

MAX_LINK_HOPS = 40  # as the kernel's limit for one lookup
MAX_FILE = 512 << 20  # the largest file ever expected is an AppImage; a sparse file can claim any size
STDERR_LINES = 6

SOURCEFORGE = "https://downloads.sourceforge.net/project/caramos"
RANGE_IMAGE = "caramos-iso-range"
IMAGE_SECONDS = 5400  # the most for one image: the survey read 46 MB of 1.0.1 in 13 minutes


class Entry(NamedTuple):
    kind: str  # f, d, l, or the mode letter of anything else
    size: str
    time: str
    target: str | None


# --- which paths ------------------------------------------------------------------------------------------------


def is_below(path: str, folders: Iterable[str]) -> bool:
    return any(path == folder or path.startswith(folder + "/") for folder in folders)


def denied(path: str) -> bool:
    return is_below(path, DENIED)


def _absolute(text: str) -> str | None:
    """The plain form of a string that names an absolute path, or None."""
    if not text.startswith("/") or not text.isprintable() or ".." in text.split("/"):
        return None
    path = posixpath.normpath("/" + text.lstrip("/"))
    return path if path != "/" else None


def _text(node: ast.AST, names: dict[str, str]) -> str | None:
    """The string or path an expression stands for: a literal, a name with one, Path(...), a / b."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.Name):
        return names.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        parts = [_text(node.left, names), _text(node.right, names)]
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id.endswith("Path"):
        parts = [_text(argument, names) for argument in node.args]
    else:
        return None
    return posixpath.join(*parts) if parts and None not in parts else None


def literal_paths(source: str) -> set[str]:
    """Every absolute path that Python code writes as a string, or joins from strings and module constants."""
    module = ast.parse(source)
    names: dict[str, str] = {}
    for statement in module.body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target = statement.targets[0]
            value = _text(statement.value, names)
            if isinstance(target, ast.Name) and value is not None:
                names[target.id] = value
    texts = {_text(node, names) for node in ast.walk(module)}
    return {path for text in texts if text is not None and (path := _absolute(text)) is not None}


def history_tree(repo: Path, out: Path) -> Path:
    """Every version of every migration in the history of HEAD, each in a file of its own: more than all the released
    trees hold, and needs no list of releases."""
    if _run(["git", "-C", str(repo), "rev-parse", "--is-shallow-repository"], repo).strip() != "false":
        raise SeedError(f"{repo}: a shallow clone, without the migrations of older releases (git fetch --unshallow)")
    objects = _run(["git", "-C", str(repo), "rev-list", "--objects", "HEAD", "--", HISTORY], repo).splitlines()
    versions = {line.split(" ", 1)[0] for line in objects if line.endswith(".py")}
    for version in sorted(versions):
        file = out / MIGRATIONS / f"{version}.py"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(_run(["git", "-C", str(repo), "cat-file", "blob", version], repo), encoding="utf-8")
    return out


def leftover_paths() -> set[str]:
    return {path.rstrip("/") for file in LEFTOVERS.glob("*.txt") for path in file_owners.read_paths(file)}


def seed_paths(trees: list[Path]) -> list[str]:
    """What a seed takes from an image. `/a/b` is the file or link of that name; of a folder, only that it is there.
    `/a/b/` is the folder with everything below it, and nothing when it is no folder.

    `trees`: folders that hold released caramos-ota code. Every path its migrations name is taken, so that a replay
    does not skip a migration because the seed lacks a file."""
    listed = {path for path in file_owners.read_paths(TAKEOVER) if not is_below(path, BULK)}
    leftovers = leftover_paths()
    named = {*SEED_FILES, *listed, *leftovers}
    for tree in trees:
        for file in tree.rglob(f"{MIGRATIONS}/**/*.py"):
            named |= literal_paths(file.read_text(encoding="utf-8"))
    whole = {*SEED_DIRS, *listed, *(path for path in leftovers if not is_below(path, BULK))}
    return sorted(
        path for path in {*named, *(f"{folder}/" for folder in whole)} if not denied(path.rstrip("/"))
    )


# --- reading an image -------------------------------------------------------------------------------------------


def _run(cmd: list[str], subject: object) -> str:
    """The stdout of a tool; SeedError with the subject and the end of its stderr when it fails."""
    environment = {**os.environ, "LC_ALL": "C.UTF-8"}
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment, text=True,
                            encoding="utf-8", errors="surrogateescape")
    if result.returncode:
        reason = " | ".join([line.strip() for line in result.stderr.splitlines() if line.strip()][-STDERR_LINES:])
        raise SeedError(f"{subject}: {cmd[0]} exited {result.returncode}: {reason}")
    return result.stdout


def squashfs_offset(image: Path) -> int:
    """The byte at which the squashfs begins in the ISO."""
    if not image.is_file():
        raise SeedError(f"{image}: no such file")
    report = _run(["xorriso", "-no_rc", "-report_about", "SORRY", "-indev", str(image),
                   "-find", file_owners.SQUASHFS_IN_ISO, "-exec", "report_lba"], image)
    extents = re.findall(r"^File data lba:\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,", report, re.MULTILINE)
    if not extents:
        raise SeedError(f"{image}: no {file_owners.SQUASHFS_IN_ISO}")
    start = end = int(extents[0][1])
    for _, first, blocks in extents:  # a file over 4 GiB is recorded in pieces
        if int(first) != end:
            raise SeedError(f"{image}: {file_owners.SQUASHFS_IN_ISO} is not in one piece")
        end += int(blocks)
    return start * 2048


def read_listing(image: Path) -> dict[str, Entry]:
    """Path -> Entry for everything in the image's root file system."""
    text = _run(["unsquashfs", "-full-precision", "-UTC", "-lls", "-d", "", "-offset", str(squashfs_offset(image)),
                 str(image)], image)
    listing = {}
    for line in text.split("\n"):
        if not (match := LLS_LINE.match(line)):
            continue
        path, target = match["path"], None
        if match["kind"] == "l":
            path, _, target = path.partition(" -> ")
        kind = file_owners.KIND_BY_MODE.get(match["kind"], match["kind"])
        listing[path or "/"] = Entry(kind, match["size"], match["time"], target)
    if len(listing) < 2:
        raise SeedError(f"{image}: its squashfs lists nothing")
    return listing


def _follow(path: str, listing: dict[str, Entry]) -> tuple[str | None, list[str]]:
    """Where a path leads in the image, None when nowhere, and the links on the way; without the /lib -> usr/lib
    kind, which every system has."""
    links: list[str] = []
    current, rest, hops = "", [part for part in path.split("/") if part], 0
    while rest:
        candidate, rest = f"{current}/{rest[0]}", rest[1:]
        entry = listing.get(candidate)
        if entry is None or hops > MAX_LINK_HOPS:
            return None, links
        if entry.kind != "l":
            current = candidate
            continue
        hops += 1
        if candidate not in links and candidate not in file_owners.MERGED_USR:
            links.append(candidate)
        target = posixpath.normpath(posixpath.join(current or "/", entry.target or ""))
        current, rest = "", [*(part for part in target.split("/") if part), *rest]
    return current or "/", links


def _select(listing: dict[str, Entry], paths: Iterable[str]) -> tuple[set[str], set[str]]:
    """The files and links to read, and the folders that are there, for paths as seed_paths() gives them."""
    names = sorted(listing)
    wanted: set[str] = set()
    folders: set[str] = set()
    for path in paths:
        name = path.rstrip("/") or "/"
        real, links = _follow(name, listing)
        wanted.update(links)
        if real is None:
            continue
        found = [real]
        if path.endswith("/"):
            if real != name or listing[real].kind != "d":
                continue
            prefix = path if real == "/" else f"{real}/"
            for index in range(bisect_left(names, prefix), len(names)):
                if not names[index].startswith(prefix):
                    break
                if not is_below(names[index], BULK) and BYTE_CODE not in f"{names[index]}/":
                    found.append(names[index])
        for each in found:
            kind = listing[each].kind
            if kind == "d":
                folders.add(each)
            elif kind in ("f", "l"):
                wanted.add(each)
    return {path for path in wanted if not denied(path)}, {path for path in folders if not denied(path)} - {"/"}


def _check(image: Path, name: str, is_file: bool, size: int) -> None:
    if not is_file:
        raise SeedError(f"{image}: neither a file nor a link: {name}")
    if size > MAX_FILE:
        raise SeedError(f"{image}: {name} has {size} bytes, more than {MAX_FILE}")


def _unpack(image: Path, out: Path, listing: dict[str, Entry], names: list[str]) -> None:
    """Read these files and links out of the image. The only place that does: a denied path stops it here, and it is
    given names of files alone, no folder and no pattern, so unsquashfs can bring nothing that was not asked for."""
    if refused := [name for name in names if denied(name)]:
        raise ValueError(f"denied: {', '.join(refused)}")
    for name in names:  # before the disk fills
        _check(image, name, listing[name].kind in ("f", "l"), int(listing[name].size))
    with tempfile.TemporaryDirectory(prefix="iso-seed-") as work:
        listed = Path(work, "names")
        listed.write_text("".join(f"{name[1:]}\n" for name in names), encoding="utf-8", errors="surrogateescape")
        _run(["unsquashfs", "-quiet", "-no-progress", "-no-xattrs", "-no-wildcards", "-match", "-force",
              "-d", str(out), "-offset", str(squashfs_offset(image)), "-extract-file", str(listed), str(image)], image)
    unpacked = {
        f"/{path.relative_to(out)}" for path in out.rglob("*") if path.is_symlink() or not path.is_dir()
    }
    if unpacked != set(names):
        raise SeedError(f"{image}: asked for {len(names)} files, got others: {sorted(unpacked ^ set(names))[:5]}")
    for name in names:  # and on what came: a name with a newline can write a false line into the listing
        info = (out / name[1:]).lstat()
        _check(image, name, stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode), info.st_size)


def extract(image: Path, out: Path, paths: list[str]) -> None:
    """Read `paths` (as seed_paths() gives them) and dpkg's records out of the image, into an empty folder."""
    if out.exists() and any(out.iterdir()):
        raise SeedError(f"{out} is not empty")
    listing = read_listing(image)
    wanted, folders = _select(listing, paths)
    wanted |= {
        path for path in listing
        if path in (f"{ADMINDIR}/status", f"{ADMINDIR}/diversions")
        or (path.startswith(f"{ADMINDIR}/info/") and path.endswith((".list", ".md5sums")))
    }
    for folder in folders:
        (out / folder[1:]).mkdir(parents=True, exist_ok=True)
    _unpack(image, out, listing, sorted(wanted))
    # The modes of files are recorded, those of folders are not: one mode, whatever the umask and the image say, that
    # lets every folder be filled and deleted.
    for folder in [out, *(path for path in out.rglob("*") if path.is_dir() and not path.is_symlink())]:
        folder.chmod(0o755)


# --- reading an image over HTTP ---------------------------------------------------------------------------------


def extract_remote(iso: http_range.File, out: Path, paths: list[str], seconds: float) -> int:
    """extract() for the ISO that http_range.find() found, in the container of range/, which ends by itself after so many
    seconds. Returns the bytes fetched, with the one that find() asked for."""
    if out.exists() and any(out.iterdir()):
        raise SeedError(f"{out} is not empty")
    out.mkdir(parents=True, exist_ok=True)
    _run(["docker", "build", "--quiet", "--tag", RANGE_IMAGE, str(HERE / "range")], RANGE_IMAGE)
    local = urllib.parse.urlsplit(iso.address).hostname in ("127.0.0.1", "localhost")
    with tempfile.TemporaryDirectory(prefix="iso-seed-") as work:
        Path(work, "paths").write_text("".join(f"{path}\n" for path in paths), encoding="utf-8")
        Path(work, "iso.json").write_text(json.dumps(iso._asdict()), encoding="utf-8")
        report = _run([
            "docker", "run", "--rm", "--init", "--network", "host" if local else "bridge", "--memory", "2g",
            "--label", f"{RANGE_IMAGE}={os.getpid()}",
            # For nbdfuse to mount; Docker's AppArmor profile refuses every mount.
            "--device", "/dev/fuse", "--cap-add", "SYS_ADMIN", "--security-opt", "apparmor=unconfined",
            "--volume", f"{HERE.parents[1]}:/tools:ro", "--volume", f"{work}:/work:ro",
            "--volume", f"{out.resolve()}:/out", RANGE_IMAGE,
            "timeout", "--kill-after=10", f"{seconds:.0f}",
            "/tools/build/adoption/range/extract.sh", str(os.getuid()), str(os.getgid()),
        ], iso.address)
    return 1 + int(report.split()[-1])


# --- describing what was read -----------------------------------------------------------------------------------


def on_disk(path: str) -> str:
    """The path as it lies on disk: dpkg still says /lib/x for some files of /usr/lib/x."""
    return f"/usr{path}" if is_below(path, file_owners.MERGED_USR) else path


def _packages(admindir: Path) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    """From dpkg's status: installed package -> version, and (package, conffile) -> md5."""
    versions, conffiles = {}, {}
    for stanza in (admindir / "status").read_text(encoding="utf-8", errors="surrogateescape").split("\n\n"):
        fields = dict(re.findall(r"^(Package|Status|Version): (.*)$", stanza, re.MULTILINE))
        if fields.get("Status", "").endswith(" installed"):
            versions[fields["Package"]] = fields["Version"]
        for path, md5 in re.findall(r"^ (/.+) ([0-9a-f]{32})(?: [a-z-]+)*$", stanza, re.MULTILINE):
            conffiles[fields["Package"], path] = md5
    return versions, conffiles


def installed(tree: Path) -> dict[str, str]:
    """Package -> version, by dpkg's records in a folder that extract() filled."""
    return _packages(tree / ADMINDIR[1:])[0]


def _md5sums(file: Path) -> dict[str, str]:
    """Path as dpkg writes it -> md5, from info/<package>.md5sums."""
    if not file.is_file():
        return {}
    lines = (line.split("  ", 1) for line in file.read_text(encoding="utf-8", errors="surrogateescape").splitlines())
    return {f"/{line[1]}": line[0] for line in lines if len(line) == 2}


def _owners(admindir: Path, files: Iterable[str]) -> dict[str, list[tuple[str, str | None]]]:
    """For each file that a package put there: the packages, each with the md5 dpkg records. A diverted file counts at
    the name it was moved to."""
    wanted = set(files)
    _, conffiles = _packages(admindir)
    diversions = {
        on_disk(path): (on_disk(moved), package)
        for path, (moved, package) in file_owners.dpkg_diversions(admindir).items()
    }
    owners: dict[str, list[tuple[str, str | None]]] = {}
    for listed in sorted((admindir / "info").glob("*.list")):
        package = listed.stem.split(":")[0]  # libfoo:amd64.list, of a package that several architectures share
        sums = None
        for recorded in listed.read_text(encoding="utf-8", errors="surrogateescape").splitlines():
            path = on_disk(recorded)
            moved, diverter = diversions.get(path, (path, package))
            path = path if diverter == package else moved
            if path not in wanted:
                continue
            if sums is None:
                sums = _md5sums(listed.with_suffix(".md5sums"))
            owners.setdefault(path, []).append((package, conffiles.get((package, recorded)) or sums.get(recorded)))
    return owners


def altered(tree: Path) -> list[str]:
    """The files in a folder that extract() filled whose content is not the one that dpkg records for them."""
    files = {f"/{path.relative_to(tree)}": path for path in tree.rglob("*") if path.is_file() and not path.is_symlink()}
    return sorted(
        path for path, records in _owners(tree / ADMINDIR[1:], files).items()
        if (sums := {md5 for _, md5 in records if md5})
        and hashlib.md5(files[path].read_bytes(), usedforsecurity=False).hexdigest() not in sums
    )


def make_seed(tree: Path, paths: Iterable[str], *, release: str, edition: str, iso_bytes: int, source: str,
              fetched_bytes: int = 0) -> seed_pack.Seed:
    """The index entry for a folder that extract() filled with `paths`."""
    contents: dict[str, Path] = {}
    links: dict[str, str] = {}
    folders: set[str] = set()
    empty: set[str] = set()
    for folder, below, files in os.walk(tree):
        here = "/" + "/".join(Path(folder).relative_to(tree).parts)
        if here == ADMINDIR:
            below.clear()
            continue
        folders.add(here)
        if not below and not files:
            empty.add(here)
        for name in (*below, *files):
            path = Path(folder, name)
            if path.is_symlink():
                links[posixpath.join(here, name)] = os.readlink(path)
            elif name in files:
                contents[posixpath.join(here, name)] = path
    owners = _owners(tree / ADMINDIR[1:], contents)
    index: dict[str, dict[str, str | bool | None]] = {}
    for path, file in sorted(contents.items()):
        content = file.read_bytes()
        records = owners.get(path, [(None, None)])
        md5 = hashlib.md5(content, usedforsecurity=False).hexdigest()
        owner, recorded = next((record for record in records if record[1] == md5), records[0])
        index[path] = {
            "sha256": hashlib.sha256(content).hexdigest(), "mode": f"{stat.S_IMODE(file.stat().st_mode):04o}",
            "owner": owner, "recorded_md5": recorded, "text": seed_pack.is_text(path, content),
        }
    named = {path.rstrip("/") for path in paths}
    return seed_pack.Seed(
        release=release, edition=edition, iso_bytes=iso_bytes, source=source, fetched_bytes=fetched_bytes,
        files=index, links=dict(sorted(links.items())), dirs=sorted((named & folders | empty) - {"/", ""}),
        packages=dict(sorted(installed(tree).items())),
    )


# --- what no list knows -----------------------------------------------------------------------------------------


def read_ignored(file: Path) -> dict[str, str]:
    """ignored-paths.txt: path, or folder with a final slash -> why nobody has to take it over."""
    ignored = {}
    for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        path, _, reason = line.partition("\t")
        if not path.startswith("/") or not reason.strip():
            raise ValueError(f"{file.name}, line {number}: not <path or folder/>TAB<reason>: {line}")
        ignored[path] = reason.strip()
    return ignored


def _with_folders(path: str) -> Iterator[str]:
    """/a/b/c, /a/b/, /a/"""
    yield path
    while (path := posixpath.dirname(path)) != "/":
        yield f"{path}/"


def is_ignored(path: str, ignored: dict[str, str], *, replay: bool = False) -> bool:
    """Whether a row of read_ignored() covers the path. A row for something fetched does not cover a file in it with a
    name that CaramOS gives; and in a replay it covers nothing: nothing is fetched there, so what changed is the work of
    a migration."""
    for each in _with_folders(path):
        reason = ignored.get(each, "")
        if reason.startswith(FETCHED) and (
                replay or (each != path and CARAMOS_NAME.search(posixpath.basename(path)))):
            continue
        if reason:
            return True
    return False


def unlisted(caramos: Path, mint: Path) -> list[str]:
    """The files of a CaramOS image that no package owns, that Mint's image of the edition lacks or has with another
    size or time, and that neither takeover-paths.txt nor ignored-paths.txt names. A folder in takeover-paths.txt says
    nothing about the files in it; one in ignored-paths.txt does (is_ignored)."""
    ignored = read_ignored(IGNORED)
    here, there = read_listing(caramos), read_listing(mint)
    listed = set()
    for path in file_owners.read_paths(TAKEOVER):  # by its own name, and where its folder's links lead
        folder, _ = _follow(posixpath.dirname(path), here)
        listed |= {path, posixpath.join(folder or "/", posixpath.basename(path))}
    with tempfile.TemporaryDirectory(prefix="iso-seed-") as work:
        lists = [path for path in here if path.startswith(f"{ADMINDIR}/info/") and path.endswith(".list")]
        _unpack(caramos, Path(work, "root"), here, lists)
        owned = {on_disk(path) for path in file_owners.dpkg_owners(Path(work, "root", ADMINDIR[1:]))}
    return sorted(
        path for path, entry in here.items()
        if entry.kind != "d" and entry != there.get(path) and path not in owned and BYTE_CODE not in path
        and path not in listed and not is_ignored(path, ignored)
    )


# --- command line -----------------------------------------------------------------------------------------------


def _store(pack: Path, tree: Path, paths: list[str], **about: object) -> str:
    seed = make_seed(tree, paths, **about)
    added = seed_pack.add(pack, seed, tree)
    report = (f"{seed.key}: {len(seed.files)} files, {len(seed.links)} links, {len(seed.packages)} packages; "
              f"{pack.name} has {pack.stat().st_size} bytes")
    rows = seed_pack.LICENCES.name
    if added.unknown:
        report += f"\nchecksums only, no row in {rows}: {' '.join(added.unknown)}"
    if added.by_pattern:
        report += (f"\nonly a pattern of {rows} names these {len(added.by_pattern)} files, "
                   f"{sum(added.by_pattern.values())} of them in no other seed; look at those:")
        for path, is_new in sorted(added.by_pattern.items(), key=lambda each: (not each[1], each[0])):
            report += f"\n  {'new' if is_new else '   '}  {path}"
    if added.lacking:
        report += f"\n{rows} allows a content now that these seeds lack; add them again:"
        for key, missing in added.lacking.items():
            report += f"\n  {key}: {' '.join(missing)}"
    return report


def _command(args: argparse.Namespace) -> int:
    if args.command == "extract":
        extract(args.iso, args.out, args.paths.read_text(encoding="utf-8").splitlines())
        return 0
    if args.command == "unlisted":
        found = unlisted(args.iso, args.mint)
        sys.stdout.write("".join(f"{path}\n" for path in found))
        return 1 if found else 0
    with tempfile.TemporaryDirectory(prefix="iso-seed-") as work:
        tree = Path(work, "tree")
        paths = seed_paths([history_tree(REPO, Path(work, "history"))])
        about: dict[str, object] = {"release": args.release, "edition": args.edition}
        if args.command == "add":
            extract(args.iso, tree, paths)
            about |= {"iso_bytes": args.iso.stat().st_size, "source": "local"}
        else:
            url = f"{args.base_url}/v{args.release}/CaramOS-{args.release}-{args.edition}-amd64.iso"
            iso = http_range.find(url)
            about |= {"iso_bytes": iso.size, "source": url,
                      "fetched_bytes": extract_remote(iso, tree, paths, IMAGE_SECONDS)}
        print(_store(args.pack, tree, paths, **about))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="iso-seed", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="put the seed of a local ISO into the pack")
    add.add_argument("--iso", type=Path, required=True)
    fetch = commands.add_parser("fetch", help="put the seed of an ISO on a server into the pack")
    fetch.add_argument("--base-url", default=SOURCEFORGE)
    for command in (add, fetch):
        command.add_argument("--release", required=True, help="1.5.4, or mint22.3 for an original")
        command.add_argument("--edition", required=True, choices=("cinnamon", "xfce"))
        command.add_argument("--pack", type=Path, default=PACK)
    listing = commands.add_parser("unlisted", help="files of a CaramOS image that no list names")
    listing.add_argument("--iso", type=Path, required=True)
    listing.add_argument("--mint", type=Path, required=True, help="Mint's image of the same edition")
    inside = commands.add_parser("extract", help="what range/extract.sh runs in its container")
    inside.add_argument("--iso", type=Path, required=True)
    inside.add_argument("--paths", type=Path, required=True)
    inside.add_argument("--out", type=Path, required=True)
    try:
        return _command(parser.parse_args(argv))
    except (OSError, ValueError, SeedError) as error:
        print(f"iso-seed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
