"""The Vietnamese roots and CA certificates bundled for document checks (usr/share/caramos-ky-so/certs).

They are read only here, for pyHanko's validation of PDF signatures. They never go into the system's TLS trust
store, so they cannot make a browser or apt trust a website. tools/fetch-certs.py rebuilds them from rootca.gov.vn
(NEAC) and dichvucong.ca.gov.vn (Ban Cơ yếu Chính phủ); sources.json records each file's URL and SHA-256."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import data_dir, use_vendored

use_vendored()
from asn1crypto import pem as asn1_pem  # noqa: E402
from asn1crypto import x509  # noqa: E402

PEM_BLOCK = re.compile(rb"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", re.S)


@dataclass(frozen=True)
class Root:
    certificate: x509.Certificate
    sha256: str
    name_vi: str
    name_en: str


def read_pem_file(path: Path) -> list[x509.Certificate]:
    certs = []
    for block in PEM_BLOCK.findall(path.read_bytes()):
        _type, _headers, der = asn1_pem.unarmor(block)
        certs.append(x509.Certificate.load(der))
    return certs


def fingerprint(cert: x509.Certificate) -> str:
    return hashlib.sha256(cert.dump()).hexdigest().upper()


@lru_cache(maxsize=1)
def tsa_roots(folder: Path | None = None) -> tuple[x509.Certificate, ...]:
    """The roots of the international timestamp servers the app uses (DigiCert, Sectigo), in certs/tsa-roots. They
    are used for timestamps only, never to trust a signer: a signer is trusted only through the Vietnamese roots.
    Ban Cơ yếu's own timestamp server already chains to its G2 root."""

    folder = folder or data_dir() / "certs"
    found = []
    for path in sorted((folder / "tsa-roots").glob("*.pem")):
        found += read_pem_file(path)
    return tuple(found)


@lru_cache(maxsize=1)
def roots(folder: Path | None = None) -> tuple[Root, ...]:
    folder = folder or data_dir() / "certs"
    names = {}
    sources = folder / "sources.json"
    if sources.is_file():
        for entry in json.loads(sources.read_text(encoding="utf-8")).get("roots", []):
            names[entry["sha256"].upper()] = (entry["name_vi"], entry["name_en"])
    found = []
    for path in sorted((folder / "roots").glob("*.pem")):
        for cert in read_pem_file(path):
            fp = fingerprint(cert)
            name_vi, name_en = names.get(fp, (cert.subject.human_friendly, cert.subject.human_friendly))
            found.append(Root(cert, fp, name_vi, name_en))
    return tuple(found)


@lru_cache(maxsize=1)
def intermediates(folder: Path | None = None) -> tuple[x509.Certificate, ...]:
    folder = folder or data_dir() / "certs"
    found = {}
    for path in sorted((folder / "intermediates").glob("*.pem")):
        for cert in read_pem_file(path):
            found[fingerprint(cert)] = cert
    return tuple(found.values())


def root_name(cert: x509.Certificate, vietnamese: bool = True) -> str | None:
    """The friendly name of a bundled root, or None for any other certificate."""

    fp = fingerprint(cert)
    for root in roots():
        if root.sha256 == fp:
            return root.name_vi if vietnamese else root.name_en
    return None
