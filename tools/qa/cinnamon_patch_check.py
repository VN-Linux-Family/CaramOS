#!/usr/bin/env python3
"""Check CaramOS's patches to Cinnamon's, Nemo's and mintreport's files against Mint's newest packages (CIN-01).

The packages caramos-settings-cinnamon (cinnamon-common, cinnamon-screensaver, nemo-data) and caramos-settings-common
(mintreport) patch files of these Mint packages with the patch files in packages/caramos-desktop/patches, again after
each update of them, and use Mint's file as it is when a patch no longer fits (design 4.4). Until every 1.x machine is handed over to the
packages, caramos-ota's caramos_ota_update.cinnamon_patches makes the same changes on those machines with its own
functions, and skips a change whose lines are no longer in Mint's new file. This check downloads the newest of these
packages of a Mint dist, for Mint 27 with those of its own programs (MINT_27), unpacks them, applies every patch file
to their files exactly as the packages do, and runs
caramos-ota's function for each of the eight files restore() changes, so CI shows a change that no longer fits, or a
patch and a function that no longer give the same file, before users' machines lose it.

The packages are only taken from a signed index (mint_archive.py). The dist's Release is checked against its detached
Release.gpg with gpgv and Mint's repository key committed in keys/linuxmint-archive.gpg (keys/README.md says how that
key was checked; Mint publishes no InRelease), each Packages.gz against the SHA256 and size in Release, and each .deb
against the SHA256 in Packages.

A patch that fits can still do nothing: Cinnamon 6.8 has a second input method, made in place of the patched one. So
patches/callers.tsv says for the patches of Cinnamon what calls the code that they change, and the check looks for it in
the same packages (patch_callers.py).

The dist names the Ubuntu series whose patches are checked (caramos_ota/series.py): those of patches/ with those of
series/<codename>/patches/. caramos-ota's changes are only compared for the series that has 1.x machines.

In the middle of an upgrade the new Mint's files meet our packages of the series before, and stay with them when the
upgrade is cut there or was made without our update source. So the packages of every older series are checked on the same
files as well: a patch of theirs that fits must do its work there. One that does not fit leaves Mint's file in use, and
is no problem.

    PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages \\
        python3 tools/qa/cinnamon_patch_check.py [--mirror http://packages.linuxmint.com] [--dist zena]

It also runs as `python3 -I tools/qa/cinnamon_patch_check.py` from a checkout: it then takes mint_archive from its own
folder and caramos-ota from the checkout it lies in.

It prints "Release signed by <fingerprint>", one line "not checked here: <name>" per patch of a package that is not
Mint's (NOT_MINTS: Xfce's, from Ubuntu), then "12 patched files apply to cinnamon-common <v>, cinnamon-screensaver
<v>, nemo-data <v>, mintreport <v>; 8 equal caramos-ota's changes" and exits 0. Otherwise it prints one line per problem and exits 1:

    <name>: <path>                                          the patch does not apply (each file of its group is named)
    <name>: caramos-ota's change does not apply: <path>     1.x machines would lose the change
    <name>: the patch and caramos-ota's change differ: <path>
    <name>: <path>: <what the callers.tsv says> is wanted, not <what is there>
    with <series>'s packages: <the same line>               for a computer in the middle of the upgrade

It exits 2, with one "error: ..." line, when the packages cannot be fetched or are not the signed ones: a failed or
broken download (each download is tried twice), a bad or missing signature, or one by a revoked or expired key
("Release: bad signature (signer <key id>: <gpgv status>)", "Release: no signature"), or a hash that differs. Any other
error is a bug, and it exits 2 as well, with its traceback: among them a patch folder that is missing or empty, a patch
that no .patches line of the packages names, one of a package that no table here has, a file of FUNCTIONS without a patch, and a file of Mint's that is not
UTF-8. Exit 2 turns the daily run red without opening an issue; exit 1 opens one.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import os
import re
import subprocess
import sys
import tempfile
import time  # noqa: F401 - mint_archive.fetch() sleeps and downloads through these; the tests patch them from here
import traceback
import urllib.request  # noqa: F401
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[1]
PATCHES = REPOSITORY / "packages/caramos-desktop/patches"
CHECKOUT_OTA = REPOSITORY / "packages/caramos-ota/usr/lib/python3/dist-packages"


def _exit_red(kind: type[BaseException], value: BaseException, tb: object) -> None:
    """sys.excepthook when run as a script: a crash turns the daily run red (exit 2), never into an issue (exit 1)."""

    traceback.print_exception(kind, value, tb)  # type: ignore[arg-type]
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(2)


if __name__ == "__main__":
    sys.excepthook = _exit_red  # set before the imports below, so that a crash while importing exits 2 too
    # python3 -I puts neither PYTHONPATH nor the script's folder on sys.path, and a CaramOS machine has a caramos-ota of
    # its own in dist-packages: the checkout's is the one to compare, as PYTHONPATH gives it in a plain run.
    for _folder in (CHECKOUT_OTA, HERE):
        if _folder.is_dir() and str(_folder) not in sys.path:
            sys.path.insert(0, str(_folder))

import mint_archive  # noqa: E402
import patch_callers  # noqa: E402
from caramos_ota_update import cinnamon_patches  # noqa: E402
from caramos_ota import series as series_table  # noqa: E402
from mint_archive import BROKEN_DOWNLOAD, COMPONENTS, MINT_KEYRING, ReleaseError, gpgv, release_hashes  # noqa: E402, F401

PACKAGES = ("cinnamon-common", "cinnamon-screensaver", "nemo-data", "mintreport")  # in every dist
# The programs that only Mint 27 has and that CaramOS patches (series/resolute/). mintsysadm makes the accounts: without
# its patch the form asks for no password.
MINT_27 = ("captain", "cinnamon", "clockenstein-calendar", "clockenstein-clocks", "clockenstein-daemon", "mintsysadm",
           "superlight", "unfold", "velocitty", "xepub")
# Of Ubuntu's archive: the packages of Xfce, and programs of the Xfce edition whose menu entries get their Vietnamese name.
NOT_MINTS = ("libgarcon-common", "mugshot", "pavucontrol", "thunar-volman", "udisks2", "xfce4-docklike-plugin",
             "xfce4-panel", "xfce4-terminal", "xfce4-whiskermenu-plugin", "xfdashboard")
# Patches that came with the packages, after 1.x: caramos-ota has no function for them, so only the patch is checked.
PACKAGES_ONLY = ("shown-password", "lock-screen-password")
# Patches of files that Cinnamon no longer has in Mint 27; the packages for resolute still name them, for the middle of an
# upgrade. The Account details are a program of mintsysadm's there, with a patch of their own (account-password).
GONE_IN_27 = ("shown-password",)
USER_AGENT = "cinnamon-patch-check/1"
# The options the packages call patch with (B-PATCHCMD, plan-phase-2b.md Task 13), on a temporary copy. With
# --forward a file that already has the patch is refused (exit 1); --fuzz=0: a patch applies exactly or not at all.
PATCH_COMMAND = ("patch", "--batch", "--forward", "--fuzz=0", "--silent", "--reject-file=-")
SERIES = re.compile(r"^(\d+)\.(\d+)$")


class Line(NamedTuple):
    """One line of a debian/<binary>.d/<NN>-<area>.patches file: <name> <target path> <owner> [local:.distrib]."""

    name: str
    path: str  # the target, without its first /
    owner: str  # the package whose file it is
    local: bool  # a migration diverted the file, it did not change it in place


class Patch(NamedTuple):
    name: str  # the folder under patches/; the files of one name are applied together or not at all
    path: str  # the target, relative to the root of the package, as the patch's own "---" line names it
    owner: str  # the package whose file it is, as the .patches line says
    files: dict[str, Path]  # series (major.minor of the owner's version) -> patch file


def layers(folder: Path, series: str | None) -> list[Path]:
    """Where the source has this folder of its own: outside series/, and in the folder of the series
    (packages/caramos-desktop/series/README.md)."""

    return [folder] + ([folder.parent / "series" / series / folder.name] if series else [])


def load_lines(debian: Path, series: str | None = None) -> list[Line]:
    """The .patches lines of every package of the source folder with this debian/. A file of the series takes the place
    of the one with the same name."""

    lines = []
    found = {file.relative_to(layer): file for layer in layers(debian, series) for file in layer.glob("*.d/*.patches")}
    for _, file in sorted(found.items()):
        for text in file.read_text(encoding="utf-8").splitlines():
            columns = text.split()
            if not columns or columns[0].startswith("#"):
                continue
            if len(columns) not in (3, 4) or not columns[1].startswith("/"):
                raise ValueError(f"{file}: <name> <target path> <owner> [local:.distrib] is wanted, not {text!r}")
            lines.append(Line(columns[0], columns[1].lstrip("/"), columns[2], len(columns) == 4))
    return lines


def _target(patch: Path) -> str:
    """The path of the patch's only "---" line, without its "a/"."""

    targets = {line[4:].split("\t")[0].rstrip("\n") for line in patch.read_text(encoding="utf-8").splitlines()
               if line.startswith("--- ")}
    if len(targets) != 1 or not next(iter(targets)).startswith("a/"):
        raise ValueError(f"{patch}: one target \"--- a/<path>\" is wanted, not {sorted(targets)}")
    path = next(iter(targets))[2:]
    if path.startswith("/") or ".." in Path(path).parts:
        raise ValueError(f"{patch}: {path} does not stay inside the package")
    return path


def _is_patch(file: Path) -> bool:
    """A patch to check: not one of the diffs to older forms, <file name>.1x-<id>.patch, which are the package's way
    back to Mint's file."""

    return file.name.endswith(".patch") and ".1x-" not in file.name and file.is_file()


def load_patches(folder: Path, series: str | None = None) -> list[Patch]:
    """Every patch of folder (<name>/<series>/<file name>.patch), one Patch per target, by name, then path. A folder
    that holds none, a name folder without a series folder and a series folder without a patch are refused: a check
    that looked at nothing must never pass. The owner of each target comes from the .patches lines of debian/ next to
    folder, which the packages apply the patches by; a patch that no line names is refused as well. With a series its own
    folder counts too, and a patch that only the lines of the other series name is left out."""

    names = [entry for layer in layers(folder, series) if layer.is_dir()
             for entry in sorted(layer.iterdir()) if entry.is_dir()]
    if not any(entry.parent == folder for entry in names):
        raise ValueError(f"{folder}: no patch file")
    for name_folder in names:
        series_folders = sorted(entry for entry in name_folder.iterdir() if entry.is_dir())
        if not series_folders:
            raise ValueError(f"{name_folder}: no series folder")
        for series_folder in series_folders:
            if not any(_is_patch(file) for file in series_folder.iterdir()):
                raise ValueError(f"{series_folder}: no patch file")

    found: dict[tuple[str, str], dict[str, Path]] = {}
    for file in (file for layer in layers(folder, series) for file in sorted(layer.glob("*/*/*.patch"))):
        if not _is_patch(file):
            continue
        version = file.parent.name
        if not SERIES.match(version):
            raise ValueError(f"{file}: {version} is no series (major.minor)")
        name, target = file.parent.parent.name, _target(file)
        if file.name != f"{Path(target).name}.patch":  # machines pick the file by the target's name
            raise ValueError(f"{file}: the patch of {target} must be named {Path(target).name}.patch")
        files = found.setdefault((name, target), {})
        if version in files and files[version].is_relative_to(file.parents[2]):
            raise ValueError(f"{file}: a second patch for the same target in series {version}")
        files[version] = file
    owners = {(line.name, line.path): line.owner for line in load_lines(folder.parent / "debian", series)}
    elsewhere = {(line.name, line.path) for line in load_lines(folder.parent / "debian")} if series else set()
    patches = []
    for (name, path), files in sorted(found.items()):
        package = owners.get((name, path))
        if package is None and (name, path) in elsewhere:
            continue
        if package is None:
            raise ValueError(f"{folder / name}: no .patches line names {path}, so no package applies its patch")
        patches.append(Patch(name, path, package, files))
    return patches


def _series_key(series: str) -> tuple[int, ...]:
    """A series as numbers, so that 6.10 sorts above 6.8 (load_patches() lets only major.minor through)."""

    return tuple(int(part) for part in series.split("."))


def candidates(files: dict[str, Path], version: str) -> list[Path]:
    """The patch files in the order the packages try them for an owner of this version: its own series (major.minor
    without the epoch), then the older ones, newest first. Newer series are never tried."""

    match = re.match(r"^(?:\d+:)?(\d+)\.(\d+)", version)
    if match is None:
        return []
    own = (int(match.group(1)), int(match.group(2)))
    older = [series for series in files if _series_key(series) <= own]
    return [files[series] for series in sorted(older, key=_series_key, reverse=True)]


def pick(files: dict[str, Path], version: str) -> Path | None:
    """The patch file the packages try first for an owner of this version, or None when no series is that old."""

    tried = candidates(files, version)
    return tried[0] if tried else None


def apply(patch: Path, text: str) -> str | None:
    """text with the patch applied as the packages apply it, or None when it does not apply. patch writes its output
    even when it fails (an empty file for a refused one): only its exit status counts."""

    with tempfile.TemporaryDirectory(prefix="cinnamon-patch-") as folder:
        source, result = Path(folder, "source"), Path(folder, "result")
        source.write_bytes(text.encode("utf-8"))
        done = subprocess.run(
            [*PATCH_COMMAND, f"--output={result}", str(source), str(patch)],
            capture_output=True, text=True, env=dict(os.environ, LC_ALL="C"), check=False,
        )
        if done.returncode not in (0, 1):
            raise RuntimeError(f"{patch}: patch exits {done.returncode}: {(done.stderr or done.stdout).strip()}")
        return result.read_bytes().decode("utf-8") if done.returncode == 0 else None


def packages_of(dist: str) -> tuple[str, ...]:
    """The packages of a Mint dist whose files CaramOS patches."""

    return PACKAGES + MINT_27 if dist == "adrien" else PACKAGES


def not_checked(patches: list[Patch], packages: tuple[str, ...] = PACKAGES) -> list[str]:
    """One line per patch name whose files belong to none of the packages."""

    names = dict.fromkeys(patch.name for patch in patches if patch.owner not in packages)
    return [f"not checked here: {name}" for name in names]


def require_known(patches: list[Patch], packages: tuple[str, ...]) -> None:
    """Refuse a patch of a package that is neither checked nor in NOT_MINTS: nobody would hear when it stops to fit."""

    unknown = sorted({f"{patch.name}: {patch.owner}" for patch in patches if patch.owner not in packages + NOT_MINTS})
    if unknown:
        raise ValueError(f"neither one of Mint's packages that are checked nor in NOT_MINTS: {', '.join(unknown)}")


def _migration(name: str) -> ModuleType:
    return importlib.import_module(f"caramos_ota_update.migrations.{name}.migration")


def _running_dot(text: str) -> str | None:
    return _migration(cinnamon_patches.TASKBAR_MIGRATION)._build_app_group_with_running_dot(text)


def _wallpaper_collection(text: str) -> str | None:
    try:
        return _migration(cinnamon_patches.WALLPAPER_MIGRATION)._patched_cinnamon_source(text)
    except RuntimeError:
        return None


def _known(patched: Callable[[str], str]) -> Callable[[str], str | None]:
    """A patched() of the newer migrations, which returns "" for a file it does not know, as a FUNCTIONS entry."""

    return lambda text: patched(text) or None


def _lunar(name: str) -> Callable[[str], str | None]:
    return _known(lambda text: _migration(cinnamon_patches.LUNAR_MIGRATION).patched(name, text))


def _patched_of(migration: str) -> Callable[[str], str | None]:
    return _known(lambda text: _migration(migration).patched(text))


APPLETS = "usr/share/cinnamon/applets"
# Target -> the function of caramos-ota that changes it on 1.x machines (cinnamon_patches.restore()), in the order
# restore() runs their migrations; a test compares the two. The tray's hover change of the taskbar migration has no
# entry: on Mint's file it changes nothing. This table and the comparison go when the handover reaches every machine
# (phase 4b), with cinnamon_patches itself.
FUNCTIONS: dict[str, Callable[[str], str | None]] = {
    f"{APPLETS}/grouped-window-list@cinnamon.org/appGroup.js": _running_dot,
    "usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py": _wallpaper_collection,
    f"{APPLETS}/calendar@cinnamon.org/calendar.js": _lunar("calendar.js"),
    f"{APPLETS}/calendar@cinnamon.org/applet.js": _lunar("applet.js"),
    "usr/share/cinnamon/js/misc/inputMethod.js": _patched_of(cinnamon_patches.PASSWORD_MIGRATION),
    f"{APPLETS}/systray@cinnamon.org/applet.js": _patched_of(cinnamon_patches.TRAY_ORDER_MIGRATION),
    "usr/share/nemo/actions/change-background.nemo_action": _patched_of(cinnamon_patches.NEMO_SPACES_MIGRATION),
    "usr/share/cinnamon/js/ui/panel.js": _patched_of(cinnamon_patches.TASKBAR_ROOM_MIGRATION),
}
# Files whose patch does more than caramos-ota's function since the packages came -> the diff next to the patch that gives
# the function's bytes: the size of the taskbar's icons at 200 %, and the calendar's UPower client (a crash of Cinnamon).
FURTHER = {
    f"{APPLETS}/grouped-window-list@cinnamon.org/appGroup.js": "appGroup.js.1x-413b18bf.patch",
    f"{APPLETS}/calendar@cinnamon.org/applet.js": "applet.js.1x-b5942de4.patch",
}


def _newer(left: str, right: str) -> bool:
    result = subprocess.run(["dpkg", "--compare-versions", left, "gt", right], check=False)
    if result.returncode not in (0, 1):
        raise ValueError(f"dpkg cannot compare versions {left!r} and {right!r}")
    return result.returncode == 0


def _latest_stanza(packages_files: dict[str, str], package: str) -> dict[str, str]:
    best: dict[str, str] | None = None
    for text in packages_files.values():
        for stanza in mint_archive.stanzas(text):
            if stanza.get("Package") != package or "Version" not in stanza or "Filename" not in stanza:
                continue
            if best is None or _newer(stanza["Version"], best["Version"]):
                best = stanza
    if best is None:
        raise LookupError(f"{package} is in none of the Packages files")
    return best


def latest(packages_files: dict[str, str], package: str) -> tuple[str, str]:
    """(version, Filename) of the highest version of package across the Packages texts (component -> text)."""

    stanza = _latest_stanza(packages_files, package)
    return stanza["Version"], stanza["Filename"]


def _packaged_file(root: Path, path: str) -> Path | None:
    """The regular file path of an unpacked package, or None when it is absent or reached through a symlink (its own or
    a parent folder's), which could lead out of the package."""

    file = root
    for part in Path(path).parts:
        file = file / part
        if file.is_symlink():
            return None
    return file if file.is_file() else None


def _text(file: Path | None) -> str | None:
    return None if file is None else file.read_bytes().decode("utf-8")


class Result(NamedTuple):
    lines: list[str]  # one per problem, as check() returns them
    files: int  # patched files of the packages
    applied: int  # of them, the ones whose group of patches applies
    compared: int  # files that caramos-ota changes too (FUNCTIONS)
    equal: int  # of them, the ones where the patch gives the function's bytes


def _apply_group(group: list[Patch], texts: dict[str, str | None], version: str) -> dict[str, str] | None:
    """path -> patched text for every file of the group, from the first series in which all of them apply, in the
    order of candidates(); None when there is none. A file that is not there fits no series."""

    if any(text is None for text in texts.values()):
        return None
    every_series = {series: Path(series) for patch in group for series in patch.files}
    for series in (path.name for path in candidates(every_series, version)):
        if any(series not in patch.files for patch in group):
            continue
        patched = {patch.path: apply(patch.files[series], texts[patch.path] or "") for patch in group}
        if all(text is not None for text in patched.values()):
            return patched  # type: ignore[return-value]
    return None


def compare(roots: dict[str, Path], versions: dict[str, str], patches: list[Patch],
            callers: list[patch_callers.Caller] | None = None, *, functions: bool = True,
            packages: tuple[str, ...] = PACKAGES, gone: tuple[str, ...] = ()) -> Result:
    """Every patch of the packages on their unpacked files (package -> root), with the owner's version
    (package -> version) choosing the series; what calls it (patch_callers.py), and, unless functions is false,
    caramos-ota's function on the same file. A patch in gone counts only while one of its files is there."""

    lines: list[str] = []
    files = applied = compared = equal = 0
    groups: dict[str, list[Patch]] = {}
    for patch in patches:
        if patch.owner in packages:
            groups.setdefault(patch.name, []).append(patch)
    for name, group in groups.items():
        package = group[0].owner
        texts: dict[str, str | None] = {}
        for patch in group:
            if patch.owner != package:
                raise ValueError(f"{name}: one group, files of two packages")
            file = _packaged_file(roots[package], patch.path) if package in roots else None
            texts[patch.path] = _text(file)
        if name in gone and all(text is None for text in texts.values()):
            continue
        patched = _apply_group(group, texts, versions.get(package, ""))
        files += len(group)
        if patched is None:
            lines += [f"{name}: {patch.path}" for patch in group]
        else:
            applied += len(group)
            lines += patch_callers.problems(callers or [], name, versions[package], lambda path: patched.get(path)
                                            or _text(_packaged_file(roots[package], path)))
        for patch in group:
            function = FUNCTIONS.get(patch.path) if functions else None
            if function is None:
                continue
            compared += 1
            text = texts[patch.path]
            changed = None if text is None else function(text)
            if text is not None and patched is not None and patch.path in FURTHER:
                older = [file.with_name(FURTHER[patch.path]) for file in patch.files.values()]
                patched[patch.path] = apply(next(file for file in older if file.is_file()), text) or ""
            if changed is None:
                lines.append(f"{name}: caramos-ota's change does not apply: {patch.path}")
            elif patched is not None and changed != patched[patch.path]:
                lines.append(f"{name}: the patch and caramos-ota's change differ: {patch.path}")
            elif patched is not None:
                equal += 1
    return Result(lines, files, applied, compared, equal)


def halfway(roots: dict[str, Path], versions: dict[str, str], patches: list[Patch],
            callers: list[patch_callers.Caller]) -> list[str]:
    """The problems of the patches of an older series on these files: those that go in and do not do their work. One that
    does not go in leaves the owner's file (lib/patches.sh)."""

    left_out = {f"{patch.name}: {patch.path}" for patch in patches}
    return [line for line in compare(roots, versions, patches, callers, functions=False).lines if line not in left_out]


def _require_functions(patches: list[Patch]) -> None:
    """Refuse patches that leave a file of FUNCTIONS without a patch: its caramos-ota change would go unchecked."""

    missing = sorted(set(FUNCTIONS) - {patch.path for patch in patches})
    if missing:
        raise ValueError(f"no patch file for caramos-ota's change of {', '.join(missing)}")


def patches_to_check(folder: Path, series: str | None = None) -> list[Patch]:
    """load_patches(folder), refused (ValueError) when a file of FUNCTIONS has no patch in it."""

    patches = load_patches(folder, series)
    _require_functions(patches)
    return patches


def callers_to_check(folder: Path, patches: list[Patch]) -> list[patch_callers.Caller]:
    """folder/callers.tsv, refused (ValueError) when a patch of a program of Cinnamon's has no row in it. A
    .desktop file is a menu entry, not a program: nothing calls it."""

    callers = patch_callers.load(folder / "callers.tsv")
    programs = {patch.name for patch in patches
                if patch.owner == "cinnamon-common" and not patch.path.endswith(".desktop")}
    missing = sorted(programs - {caller.name for caller in callers})
    if missing:
        raise ValueError(f"{folder / 'callers.tsv'}: no row says what calls {', '.join(missing)}")
    return callers


def check(roots: dict[str, Path], versions: dict[str, str], patches: list[Patch] | None = None) -> list[str]:
    """One line per problem (see the module's text) of the patches, PATCHES by default, on the unpacked packages."""

    if patches is None:
        patches = load_patches(PATCHES)
    _require_functions(patches)
    return compare(roots, versions, patches, patch_callers.load(PATCHES / "callers.tsv")).lines


def _fetch(url: str) -> bytes:
    return mint_archive.fetch(url, USER_AGENT)


def _packages_files(
    mirror: str,
    dist: str,
    fetch: Callable[[str], bytes] = _fetch,
    keyring: Path = MINT_KEYRING,
    verify: Callable[[bytes, bytes, Path], str] = gpgv,
) -> tuple[str, dict[str, str]]:
    """(Release's signer, component -> text of its binary-amd64 Packages), each Packages.gz checked against the
    signed Release (mint_archive.dist())."""

    signed = mint_archive.dist(mirror, dist, fetch, keyring, verify)
    return signed.signer, signed.packages


def _unpack(
    mirror: str, stanza: dict[str, str], download: Path, root: Path, fetch: Callable[[str], bytes] = _fetch
) -> None:
    """Download the package into the empty directory download, check it against its stanza's SHA256 and unpack
    it into the empty directory root. Only text files are read from it afterwards."""

    deb = download / "package.deb"
    deb.write_bytes(fetch(f"{mirror}/{stanza['Filename']}"))
    digest = hashlib.sha256(deb.read_bytes()).hexdigest()
    if digest != stanza.get("SHA256", "").lower():
        raise ValueError(f"{stanza['Filename']}: SHA256 {digest} is not the one in Packages")
    subprocess.run(["dpkg-deb", "-x", str(deb), str(root)], check=True)


def main(
    argv: list[str] | None = None,
    fetch: Callable[[str], bytes] = _fetch,
    keyring: Path = MINT_KEYRING,
    verify: Callable[[bytes, bytes, Path], str] = gpgv,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mirror", default="http://packages.linuxmint.com")
    parser.add_argument("--dist", default="zena", choices=[series.mint for series in series_table.ALL])
    args = parser.parse_args(argv)
    mirror = args.mirror.rstrip("/")
    series = next(series for series in series_table.ALL if series.mint == args.dist)

    # A broken, missing or empty patch folder is a bug of the checkout: a traceback naming it, exit 2, no download.
    packages = packages_of(args.dist)
    patches = patches_to_check(PATCHES, series.ubuntu)
    require_known(patches, packages)
    callers = callers_to_check(PATCHES, patches)
    older = {row.ubuntu: load_patches(PATCHES, row.ubuntu) for row in series_table.ALL[:series_table.ALL.index(series)]}
    with tempfile.TemporaryDirectory(prefix="cinnamon-patch-check-") as temp:
        try:
            signer, packages_files = _packages_files(mirror, args.dist, fetch, keyring, verify)
            stanzas = {package: _latest_stanza(packages_files, package) for package in packages}
            roots = {}
            for package, stanza in stanzas.items():
                download = Path(tempfile.mkdtemp(prefix="download-", dir=temp))
                roots[package] = Path(tempfile.mkdtemp(prefix="root-", dir=temp))
                _unpack(mirror, stanza, download, roots[package], fetch)
        except (*BROKEN_DOWNLOAD, ReleaseError, LookupError, ValueError, subprocess.CalledProcessError) as exc:
            print(f"error: {str(exc) or type(exc).__name__}", file=sys.stderr)
            return 2
        found = {package: stanza["Version"] for package, stanza in stanzas.items()}
        result = compare(roots, found, patches, callers, functions=series.migrations, packages=packages,
                         gone=GONE_IN_27 if args.dist == "adrien" else ())
        for name, theirs in older.items():
            result.lines.extend(f"with {name}'s packages: {line}" for line in halfway(roots, found, theirs, callers))
    if result.files == 0:  # a check of nothing would pass every day
        raise RuntimeError(f"no patch of {', '.join(packages)} in {PATCHES}")

    print(f"Release signed by {signer}")
    for line in not_checked(patches, packages):
        print(line)

    versions = ", ".join(f"{package} {stanza['Version']}" for package, stanza in stanzas.items())
    if result.lines:
        for line in result.lines:
            print(line)
        print(
            f"{result.files - result.applied} of {result.files} patched files do not apply to {versions}; "
            f"{result.equal} of {result.compared} equal caramos-ota's changes"
        )
        return 1
    print(f"{result.files} patched files apply to {versions}; {result.equal} equal caramos-ota's changes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())  # an exception exits 2 through _exit_red
