#!/usr/bin/env python3
"""Check every CaramOS change to Cinnamon's and Nemo's own files against Mint's newest packages (CIN-01).

caramos-ota changes files of the Mint packages cinnamon-common and nemo-data, and
caramos_ota_update.cinnamon_patches makes those changes again after each Mint update. A change whose lines are no
longer in Mint's new file is skipped silently on users' machines. This check downloads the newest cinnamon-common
and nemo-data of a Mint dist, unpacks them and runs every change on their files, in the order
cinnamon_patches.restore() runs them, so CI shows such a change before users do.

    PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages \\
        python3 tools/qa/cinnamon_patch_check.py [--mirror http://packages.linuxmint.com] [--dist zena]

It prints "<n> changes apply to cinnamon-common <v>, nemo-data <v>" and exits 0, or one line "<name>: <path>" per
change that does not apply and exits 1. It exits 2 when the packages cannot be fetched.

In phase 2 of 1.7.0 the changes move into the caramos-settings-cinnamon package as patch files (design 4.4), and
this check switches to them.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

from caramos_ota_update import cinnamon_patches

COMPONENTS = ("main", "upstream", "import", "backport")
PACKAGES = ("cinnamon-common", "nemo-data")
USER_AGENT = "cinnamon-patch-check/1"
TIMEOUT = 60
# A failed download is tried once more after this pause (seconds): the mirror sometimes drops a connection.
RETRY_PAUSE = 5


class Change(NamedTuple):
    name: str
    package: str
    path: str
    apply: Callable[[str], str | None]
    migration: str  # the migration whose code apply() runs, as cinnamon_patches names it


def _migration(name: str) -> ModuleType:
    return importlib.import_module(f"caramos_ota_update.migrations.{name}.migration")


def _running_dot(text: str) -> str | None:
    return _migration(cinnamon_patches.TASKBAR_MIGRATION)._build_app_group_with_running_dot(text)


def _tray_hover(text: str) -> str | None:
    patched = _migration(cinnamon_patches.TASKBAR_MIGRATION)._build_systray_hover(text)
    if patched is None and cinnamon_patches.NATIVE_FULL_HEIGHT_TRAY in text:
        return text  # restore_taskbar() leaves a tray Cinnamon already makes full height as it is
    return patched


def _wallpaper_collection(text: str) -> str | None:
    try:
        return _migration(cinnamon_patches.WALLPAPER_MIGRATION)._patched_cinnamon_source(text)
    except RuntimeError:
        return None


def _known(patched: Callable[[str], str]) -> Callable[[str], str | None]:
    """A patched() of the newer migrations, which returns "" for a file it does not know, as a Change.apply."""

    return lambda text: patched(text) or None


def _lunar(name: str) -> Callable[[str], str | None]:
    return _known(lambda text: _migration(cinnamon_patches.LUNAR_MIGRATION).patched(name, text))


def _patched_of(migration: str) -> Callable[[str], str | None]:
    return _known(lambda text: _migration(migration).patched(text))


APPLETS = "usr/share/cinnamon/applets"
TASKBAR = cinnamon_patches.TASKBAR_MIGRATION
# In the order cinnamon_patches.restore() runs the migrations; tests/test_cinnamon_patch_check.py checks that.
CHANGES: tuple[Change, ...] = (
    Change(
        "running-dot",
        "cinnamon-common",
        f"{APPLETS}/grouped-window-list@cinnamon.org/appGroup.js",
        _running_dot,
        TASKBAR,
    ),
    Change("tray-hover", "cinnamon-common", f"{APPLETS}/systray@cinnamon.org/applet.js", _tray_hover, TASKBAR),
    Change(
        "wallpaper-collection",
        "cinnamon-common",
        "usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py",
        _wallpaper_collection,
        cinnamon_patches.WALLPAPER_MIGRATION,
    ),
    Change(
        "lunar-calendar",
        "cinnamon-common",
        f"{APPLETS}/calendar@cinnamon.org/calendar.js",
        _lunar("calendar.js"),
        cinnamon_patches.LUNAR_MIGRATION,
    ),
    Change(
        "lunar-applet",
        "cinnamon-common",
        f"{APPLETS}/calendar@cinnamon.org/applet.js",
        _lunar("applet.js"),
        cinnamon_patches.LUNAR_MIGRATION,
    ),
    Change(
        "hidden-password",
        "cinnamon-common",
        "usr/share/cinnamon/js/misc/inputMethod.js",
        _patched_of(cinnamon_patches.PASSWORD_MIGRATION),
        cinnamon_patches.PASSWORD_MIGRATION,
    ),
    Change(
        "tray-order",
        "cinnamon-common",
        f"{APPLETS}/systray@cinnamon.org/applet.js",
        _patched_of(cinnamon_patches.TRAY_ORDER_MIGRATION),
        cinnamon_patches.TRAY_ORDER_MIGRATION,
    ),
    Change(
        "nemo-menu-spaces",
        "nemo-data",
        "usr/share/nemo/actions/change-background.nemo_action",
        _patched_of(cinnamon_patches.NEMO_SPACES_MIGRATION),
        cinnamon_patches.NEMO_SPACES_MIGRATION,
    ),
    Change(
        "taskbar-room",
        "cinnamon-common",
        "usr/share/cinnamon/js/ui/panel.js",
        _patched_of(cinnamon_patches.TASKBAR_ROOM_MIGRATION),
        cinnamon_patches.TASKBAR_ROOM_MIGRATION,
    ),
)


def _stanzas(text: str) -> list[dict[str, str]]:
    """The fields of each stanza of a Packages file; a continuation line is not a field and is left out."""

    stanzas = []
    for block in text.split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if line and not line[0].isspace() and ":" in line:
                key, value = line.split(":", 1)
                fields[key] = value.strip()
        if fields:
            stanzas.append(fields)
    return stanzas


def _newer(left: str, right: str) -> bool:
    result = subprocess.run(["dpkg", "--compare-versions", left, "gt", right], check=False)
    if result.returncode not in (0, 1):
        raise ValueError(f"dpkg cannot compare versions {left!r} and {right!r}")
    return result.returncode == 0


def _latest_stanza(packages_files: dict[str, str], package: str) -> dict[str, str]:
    best: dict[str, str] | None = None
    for text in packages_files.values():
        for stanza in _stanzas(text):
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


def check(roots: dict[str, Path]) -> list[str]:
    """One line "<name>: <path>" per change that does not apply to the unpacked packages (package -> root)."""

    failures = []
    texts: dict[tuple[str, str], str] = {}
    for change in CHANGES:
        key = (change.package, change.path)
        if key not in texts:
            file = roots[change.package] / change.path if change.package in roots else None
            if file is None or file.is_symlink() or not file.is_file():
                failures.append(f"{change.name}: {change.path}")
                continue
            texts[key] = file.read_text(encoding="utf-8")
        patched = change.apply(texts[key])
        if patched is None:
            failures.append(f"{change.name}: {change.path}")
            continue
        texts[key] = patched  # the next change to the same file works on this one's result, as on a machine
    return failures


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        return _read(request)
    except OSError:  # URLError, a timeout, a dropped connection: one more try, then the error goes up
        time.sleep(RETRY_PAUSE)
        return _read(request)


def _read(request: urllib.request.Request) -> bytes:
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return response.read()


def _packages_files(mirror: str, dist: str) -> dict[str, str]:
    # Packages.gz comes over plain http and its InRelease signature is not checked: out of scope for this check.
    # The text is only parsed here, in memory, and never run.
    return {
        component: gzip.decompress(_fetch(f"{mirror}/dists/{dist}/{component}/binary-amd64/Packages.gz")).decode(
            "utf-8"
        )
        for component in COMPONENTS
    }


def _unpack(mirror: str, stanza: dict[str, str], download: Path, root: Path) -> None:
    """Download the package into the empty directory download, check it against its stanza's SHA256 and unpack
    it into the empty directory root. Only text files are read from it afterwards."""

    deb = download / "package.deb"
    deb.write_bytes(_fetch(f"{mirror}/{stanza['Filename']}"))
    digest = hashlib.sha256(deb.read_bytes()).hexdigest()
    if digest != stanza.get("SHA256", "").lower():
        raise ValueError(f"{stanza['Filename']}: SHA256 {digest} is not the one in Packages")
    subprocess.run(["dpkg-deb", "-x", str(deb), str(root)], check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mirror", default="http://packages.linuxmint.com")
    parser.add_argument("--dist", default="zena")
    args = parser.parse_args(argv)
    mirror = args.mirror.rstrip("/")

    with tempfile.TemporaryDirectory(prefix="cinnamon-patch-check-") as temp:
        try:
            packages_files = _packages_files(mirror, args.dist)
            stanzas = {package: _latest_stanza(packages_files, package) for package in PACKAGES}
            roots = {}
            for package, stanza in stanzas.items():
                download = Path(tempfile.mkdtemp(prefix="download-", dir=temp))
                roots[package] = Path(tempfile.mkdtemp(prefix="root-", dir=temp))
                _unpack(mirror, stanza, download, roots[package])
        except (OSError, LookupError, ValueError, subprocess.CalledProcessError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        failures = check(roots)

    versions = ", ".join(f"{package} {stanza['Version']}" for package, stanza in stanzas.items())
    if failures:
        for line in failures:
            print(line)
        print(f"{len(failures)} of {len(CHANGES)} changes do not apply to {versions}")
        return 1
    print(f"{len(CHANGES)} changes apply to {versions}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
