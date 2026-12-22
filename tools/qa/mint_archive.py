"""Mint's package index, read only from a signed Release: what cinnamon_patch_check.py, original_copies_check.py and
rebuild_alerts.py share.

A dist's Release is checked against its detached Release.gpg with gpgv and Mint's repository key committed in
keys/linuxmint-archive.gpg (keys/README.md says how that key was checked; Mint publishes no InRelease), and each
Packages.gz against the SHA256 and size in Release. The texts are only parsed afterwards, in memory, and never run.

Standard library only, so original_copies_check.py and rebuild_alerts.py run with python3 -I.
"""

from __future__ import annotations

import gzip
import hashlib
import http.client
import os
import subprocess
import tempfile
import time
import urllib.request
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

COMPONENTS = ("main", "upstream", "import", "backport")
TIMEOUT = 60
# A failed download is tried once more after this pause (seconds): the mirror sometimes drops a connection.
RETRY_PAUSE = 5
MINT_KEYRING = Path(__file__).parent / "keys/linuxmint-archive.gpg"
# What a broken download raises: a network error, a connection closed early (IncompleteRead), a truncated or corrupt
# gzip stream. Each exits 2 like a failed download, never 1 (an issue raised on data that was never read).
BROKEN_DOWNLOAD = (OSError, EOFError, zlib.error, http.client.HTTPException)

# gpgv status lines that make a signature worthless, as apt's gpgv method counts them. EXPKEYSIG and REVKEYSIG come
# with VALIDSIG and exit 0, so a VALIDSIG alone is not enough.
REFUSED_STATUS = ("BADSIG", "ERRSIG", "EXPSIG", "EXPKEYSIG", "REVKEYSIG", "NO_PUBKEY")


class ReleaseError(Exception):
    """The dist's Release is not signed by the keyring, or a Packages.gz is not the one Release lists."""


class Dist(NamedTuple):
    signer: str  # fingerprint of the key that signed Release
    fields: dict[str, str]  # Release's own fields (Origin, Label, Suite, Codename, ...), without the hash lists
    packages: dict[str, str]  # component -> text of its binary-amd64 Packages


def fetch(url: str, user_agent: str) -> bytes:
    """The body at url. A failed or broken download is tried once more after RETRY_PAUSE, then it goes up."""

    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    try:
        return _read(request)
    except BROKEN_DOWNLOAD:  # URLError, a timeout, a dropped connection, IncompleteRead: one more try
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


def _release_fields(release: bytes) -> dict[str, str]:
    """Release's single-line fields (Origin, Label, Suite, Codename, ...); read only after its signature passed."""

    fields = {}
    for line in release.decode("utf-8").splitlines():
        if line and not line[0].isspace() and ":" in line:
            key, value = line.split(":", 1)
            if value.strip():
                fields[key] = value.strip()
    return fields


def dist(
    mirror: str,
    name: str,
    fetch: Callable[[str], bytes],
    keyring: Path = MINT_KEYRING,
    verify: Callable[[bytes, bytes, Path], str] = gpgv,
) -> Dist:
    """The signed Release of mirror's dist name and the binary-amd64 Packages of each of COMPONENTS, each
    Packages.gz checked against that Release."""

    base = f"{mirror}/dists/{name}"
    release = fetch(f"{base}/Release")
    signer, hashes = release_hashes(release, fetch(f"{base}/Release.gpg"), keyring, verify)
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
    return Dist(signer, _release_fields(release), texts)


def stanzas(text: str) -> list[dict[str, str]]:
    """The fields of each stanza of a Packages file; a continuation line is not a field and is left out."""

    found = []
    for block in text.split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if line and not line[0].isspace() and ":" in line:
                key, value = line.split(":", 1)
                fields[key] = value.strip()
        if fields:
            found.append(fields)
    return found
