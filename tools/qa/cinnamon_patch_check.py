#!/usr/bin/env python3
"""Check every CaramOS change to Cinnamon's and Nemo's own files against Mint's newest packages (CIN-01).

caramos-ota changes files of the Mint packages cinnamon-common and nemo-data, and
caramos_ota_update.cinnamon_patches makes those changes again after each Mint update. A change whose lines are no
longer in Mint's new file is skipped silently on users' machines. This check downloads the newest cinnamon-common
and nemo-data of a Mint dist, unpacks them and runs every change on their files, in the order
cinnamon_patches.restore() runs them, so CI shows such a change before users do.

The packages are only taken from a signed index. The dist's Release is checked against its detached Release.gpg with
gpgv and Mint's repository key committed in keys/linuxmint-archive.gpg (keys/README.md says how that key was checked;
Mint publishes no InRelease), each Packages.gz against the SHA256 and size in Release, and each .deb against the
SHA256 in Packages.

    PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages \\
        python3 tools/qa/cinnamon_patch_check.py [--mirror http://packages.linuxmint.com] [--dist zena]

It prints "Release signed by <fingerprint>", then "<n> changes apply to cinnamon-common <v>, nemo-data <v>" and exits
0, or one line "<name>: <path>" per change that does not apply and exits 1. It exits 2, with one "error: ..." line,
when the packages cannot be fetched or are not the signed ones: a failed or broken download (each download is tried
twice), a bad or missing signature, or one by a revoked or expired key ("Release: bad signature (signer <key id>:
<gpgv status>)", "Release: no signature"), or a hash that differs. Exit 2 turns the daily run red without opening an
issue; exit 1 opens one.

In phase 2 of 1.7.0 the changes move into the caramos-settings-cinnamon package as patch files (design 4.4), and
this check switches to them.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import http.client
import importlib
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import zlib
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
MINT_KEYRING = Path(__file__).parent / "keys/linuxmint-archive.gpg"
# What a broken download raises: a network error, a connection closed early (IncompleteRead), a truncated or corrupt
# gzip stream. Each exits 2 like a failed download, never 1 (an issue claiming a change no longer applies).
BROKEN_DOWNLOAD = (OSError, EOFError, zlib.error, http.client.HTTPException)


# gpgv status lines that make a signature worthless, as apt's gpgv method counts them. EXPKEYSIG and REVKEYSIG come
# with VALIDSIG and exit 0, so a VALIDSIG alone is not enough.
REFUSED_STATUS = ("BADSIG", "ERRSIG", "EXPSIG", "EXPKEYSIG", "REVKEYSIG", "NO_PUBKEY")


class ReleaseError(Exception):
    """The dist's Release is not signed by the keyring, or a Packages.gz is not the one Release lists."""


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
    except BROKEN_DOWNLOAD:  # URLError, a timeout, a dropped connection, IncompleteRead: one more try, then it goes up
        time.sleep(RETRY_PAUSE)
        return _read(request)


def _read(request: urllib.request.Request) -> bytes:
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return response.read()


def gpgv(release: bytes, signature: bytes, keyring: Path) -> str:
    """The fingerprint of the key in keyring that signed release (signature: its detached Release.gpg).

    It passes only when gpgv exits 0 with GOODSIG and VALIDSIG and none of REFUSED_STATUS: gpgv also exits 0, with
    VALIDSIG, for a key that is revoked or expired. Otherwise it raises ReleaseError naming each refused status and
    its key id, or "no signature". gpgv reads only keyring: it runs in an empty GNUPGHOME of its own."""

    with tempfile.TemporaryDirectory(prefix="gpgv-") as home:
        signed, detached = Path(home, "Release"), Path(home, "Release.gpg")
        signed.write_bytes(release)
        detached.write_bytes(signature)
        result = subprocess.run(
            ["gpgv", "--status-fd", "1", "--keyring", str(keyring.resolve()), str(detached), str(signed)],
            env=dict(os.environ, GNUPGHOME=home, LC_ALL="C"),
            capture_output=True,
            text=True,
            check=False,
        )
    status = [line.split()[1:] for line in result.stdout.splitlines() if line.startswith("[GNUPG:] ")]
    status = [fields for fields in status if fields]
    refused: dict[str, list[str]] = {}  # key id -> the refused statuses gpgv gave for it
    for fields in status:
        if fields[0] in REFUSED_STATUS:
            refused.setdefault(fields[1] if len(fields) > 1 else "?", []).append(fields[0])
    if refused:
        signers = "; ".join(f"{key}: {', '.join(dict.fromkeys(names))}" for key, names in refused.items())
        raise ReleaseError(f"Release: bad signature (signer {signers})")
    valid = [fields[1] for fields in status if fields[0] == "VALIDSIG" and len(fields) > 1]
    if result.returncode == 0 and valid and any(fields[0] == "GOODSIG" for fields in status):
        return valid[0]
    raise ReleaseError("Release: no signature")


def release_hashes(
    release: bytes, signature: bytes, keyring: Path, verify: Callable[[bytes, bytes, Path], str] = gpgv
) -> tuple[str, dict[str, tuple[str, int]]]:
    """(signer's fingerprint, path -> (sha256, size) of Release's SHA256 field), once verify() accepts release."""

    signer = verify(release, signature, keyring)
    hashes: dict[str, tuple[str, int]] = {}
    in_sha256 = False
    for line in release.decode("utf-8").splitlines():
        if not line[:1].isspace():
            in_sha256 = line.rstrip() == "SHA256:"
            continue
        fields = line.split()
        if in_sha256 and len(fields) == 3 and fields[1].isdigit():
            hashes[fields[2]] = (fields[0].lower(), int(fields[1]))
    if not hashes:
        raise ReleaseError("Release: no SHA256 field")
    return signer, hashes


def _packages_files(
    mirror: str,
    dist: str,
    fetch: Callable[[str], bytes] = _fetch,
    keyring: Path = MINT_KEYRING,
    verify: Callable[[bytes, bytes, Path], str] = gpgv,
) -> tuple[str, dict[str, str]]:
    """(Release's signer, component -> text of its binary-amd64 Packages), each Packages.gz checked against the
    signed Release. The text is only parsed afterwards, in memory, and never run."""

    base = f"{mirror}/dists/{dist}"
    signer, hashes = release_hashes(fetch(f"{base}/Release"), fetch(f"{base}/Release.gpg"), keyring, verify)
    texts = {}
    for component in COMPONENTS:
        path = f"{component}/binary-amd64/Packages.gz"
        if path not in hashes:
            raise ReleaseError(f"{path}: not in Release")
        data = fetch(f"{base}/{path}")
        digest = hashlib.sha256(data).hexdigest()
        if (digest, len(data)) != hashes[path]:
            raise ReleaseError(f"{path}: SHA256 {digest} ({len(data)} bytes) is not the one in Release")
        texts[component] = gzip.decompress(data).decode("utf-8")
    return signer, texts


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
    parser.add_argument("--dist", default="zena")
    args = parser.parse_args(argv)
    mirror = args.mirror.rstrip("/")

    with tempfile.TemporaryDirectory(prefix="cinnamon-patch-check-") as temp:
        try:
            signer, packages_files = _packages_files(mirror, args.dist, fetch, keyring, verify)
            stanzas = {package: _latest_stanza(packages_files, package) for package in PACKAGES}
            roots = {}
            for package, stanza in stanzas.items():
                download = Path(tempfile.mkdtemp(prefix="download-", dir=temp))
                roots[package] = Path(tempfile.mkdtemp(prefix="root-", dir=temp))
                _unpack(mirror, stanza, download, roots[package], fetch)
        except (*BROKEN_DOWNLOAD, ReleaseError, LookupError, ValueError, subprocess.CalledProcessError) as exc:
            print(f"error: {str(exc) or type(exc).__name__}", file=sys.stderr)
            return 2
        failures = check(roots)

    print(f"Release signed by {signer}")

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
