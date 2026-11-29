"""USB tokens through PKCS#11: which libraries to try, what a token reports about its PIN, and the certificates on it.

A PKCS#11 library is a vendor's .so loaded into the process, and a bad one can hang or crash it. The window
therefore never loads one itself: probe.py lists the tokens of one library in a child process with a time limit,
and worker.py signs in another child process. This module holds the shared, side-effect-free parts.

Libraries are never guessed from a "*pkcs11*.so" pattern: only OpenSC, the known vendor libraries of the tokens
sold in Vietnam (Bit4id for Ban Cơ yếu, SafeNet/Thales), the libraries registered with p11-kit (softhsm2 registers
itself there, which the tests use), and the library chosen in the settings."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

# PKCS#11 token flags (CK_TOKEN_INFO.flags).
CKF_LOGIN_REQUIRED = 0x00000004
CKF_PROTECTED_AUTHENTICATION_PATH = 0x00000100
CKF_USER_PIN_COUNT_LOW = 0x00010000
CKF_USER_PIN_FINAL_TRY = 0x00020000
CKF_USER_PIN_LOCKED = 0x00040000
CKF_USER_PIN_TO_BE_CHANGED = 0x00080000

OPENSC = (
    "/usr/lib/x86_64-linux-gnu/opensc-pkcs11.so",
    "/usr/lib/x86_64-linux-gnu/pkcs11/opensc-pkcs11.so",
)
# Vendor libraries, preferred over OpenSC for the same token: they know their own cards.
VENDOR = (
    "/usr/lib/libbit4xpki.so", "/usr/lib/x86_64-linux-gnu/libbit4xpki.so", "/usr/local/lib/libbit4xpki.so",
    "/usr/lib/libbit4ipki.so", "/usr/lib/x86_64-linux-gnu/libbit4ipki.so",
    "/usr/lib/libbit4p11.so", "/usr/lib/x86_64-linux-gnu/libbit4p11.so",
    "/usr/lib/libeTPkcs11.so", "/usr/lib/x86_64-linux-gnu/libeTPkcs11.so",
    "/usr/lib/libIDPrimePKCS11.so", "/usr/lib/x86_64-linux-gnu/libIDPrimePKCS11.so",
)
P11KIT_DIRS = ("/usr/share/p11-kit/modules", "/etc/pkcs11/modules")
# Registered with p11-kit but not tokens.
NOT_TOKENS = ("p11-kit-trust.so", "gnome-keyring-pkcs11.so", "libnssckbi.so", "p11-kit-client.so")
LIB_DIRS = ("/usr/lib/x86_64-linux-gnu/pkcs11", "/usr/lib/x86_64-linux-gnu", "/usr/lib", "/usr/local/lib")


def _p11kit_modules(dirs: Iterable[str]) -> list[str]:
    found = []
    for folder in dirs:
        base = Path(folder)
        if not base.is_dir():
            continue
        for conf in sorted(base.glob("*.module")):
            module = None
            disabled = False
            for line in conf.read_text(encoding="utf-8", errors="replace").splitlines():
                key, _, value = line.partition(":")
                key, value = key.strip().lower(), value.strip()
                if key == "module":
                    module = value
                elif key in ("disable-in", "enable-in") and "caramos-ky-so" in value.split():
                    disabled = key == "disable-in"
            if not module or disabled or os.path.basename(module) in NOT_TOKENS:
                continue
            if not os.path.isabs(module):
                module = next((str(Path(d) / module) for d in LIB_DIRS if (Path(d) / module).is_file()), module)
            found.append(module)
    return found


def candidate_modules(preferred: Optional[str] = None, *, exists=os.path.isfile,
                      p11kit_dirs: Iterable[str] = P11KIT_DIRS) -> list[str]:
    """The libraries to probe, in order: the one chosen in the settings, vendor libraries, p11-kit's, OpenSC."""

    ordered = []
    for path in ([preferred] if preferred else []) + list(VENDOR) + _p11kit_modules(p11kit_dirs) + list(OPENSC):
        if not path:
            continue
        real = os.path.realpath(path) if exists(path) else path
        if exists(path) and real not in (os.path.realpath(p) for p in ordered):
            ordered.append(path)
    return ordered


def is_opensc(module: str) -> bool:
    return "opensc-pkcs11" in os.path.basename(module)


def pin_state(flags: int) -> Optional[str]:
    """What the token says about its user PIN: 'locked', 'final_try', 'count_low' or None."""

    if flags & CKF_USER_PIN_LOCKED:
        return "locked"
    if flags & CKF_USER_PIN_FINAL_TRY:
        return "final_try"
    if flags & CKF_USER_PIN_COUNT_LOW:
        return "count_low"
    return None


def has_pin_pad(flags: int) -> bool:
    return bool(flags & CKF_PROTECTED_AUTHENTICATION_PATH)


@dataclass
class CertInfo:
    der_b64: str
    key_id: str            # CKA_ID in hex: the private key with the same id signs
    label: str
    subject_cn: str = ""
    subject_org: str = ""
    issuer_cn: str = ""
    not_before: str = ""   # ISO dates
    not_after: str = ""
    expired: bool = False
    not_yet_valid: bool = False
    signing: bool = True   # key usage allows digitalSignature or nonRepudiation (or says nothing)
    key_type: str = ""
    is_ca: bool = False    # a CA certificate of the chain, which many tokens carry next to the user's own


@dataclass
class TokenInfo:
    module: str
    slot: int
    label: str
    serial: str
    manufacturer: str
    model: str
    flags: int
    certs: list[CertInfo] = field(default_factory=list)

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.serial.strip(), self.label.strip(), self.manufacturer.strip())


def describe_certificate(der: bytes, now=None) -> dict:
    """The facts the window shows about a certificate on a token."""

    import datetime as dt

    from cryptography import x509
    from cryptography.x509.oid import NameOID

    cert = x509.load_der_x509_certificate(der)
    now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)

    def attr(name, oid):
        values = name.get_attributes_for_oid(oid)
        return str(values[0].value) if values else ""

    signing = True
    try:
        usage = cert.extensions.get_extension_for_class(x509.KeyUsage).value
        signing = usage.digital_signature or usage.content_commitment
    except x509.ExtensionNotFound:
        pass
    try:
        is_ca = bool(cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
    except x509.ExtensionNotFound:
        is_ca = False
    from cryptography.hazmat.primitives.asymmetric import ec, rsa

    key = cert.public_key()
    key_type = "rsa" if isinstance(key, rsa.RSAPublicKey) else "ec" if isinstance(key, ec.EllipticCurvePublicKey) else "other"
    return {
        "subject_cn": attr(cert.subject, NameOID.COMMON_NAME),
        "subject_org": attr(cert.subject, NameOID.ORGANIZATION_NAME),
        "issuer_cn": attr(cert.issuer, NameOID.COMMON_NAME),
        "not_before": cert.not_valid_before.date().isoformat(),
        "not_after": cert.not_valid_after.date().isoformat(),
        "expired": cert.not_valid_after < now,
        "not_yet_valid": cert.not_valid_before > now,
        "signing": signing,
        "key_type": key_type,
        "is_ca": is_ca,
    }


def unreadable_slots(results: Iterable[dict]) -> int:
    """How many slots with a card in them the libraries could not read (the probe's "skipped" entries): a token is
    plugged in, but its layout is one the library does not know (CKR_TOKEN_NOT_RECOGNIZED, e.g. a Feitian ePass2003
    in Feitian's own layout under OpenSC 0.25) or it needs its maker's library."""

    return sum(len(result.get("skipped", [])) for result in results)


def merge_tokens(results: Iterable[dict]) -> list[TokenInfo]:
    """One entry per token from the probe results of several libraries. A token seen through both OpenSC and its
    vendor's library keeps the vendor's, unless only OpenSC lists certificates for it."""

    chosen: dict[tuple, TokenInfo] = {}
    for result in results:
        for slot in result.get("slots", []):
            token = TokenInfo(
                module=result["module"], slot=slot["slot"], label=slot.get("label", ""),
                serial=slot.get("serial", ""), manufacturer=slot.get("manufacturer", ""),
                model=slot.get("model", ""), flags=int(slot.get("flags", 0)),
                certs=[CertInfo(**cert) for cert in slot.get("certs", [])],
            )
            previous = chosen.get(token.key)
            if previous is None:
                chosen[token.key] = token
                continue
            better = (not token.certs, is_opensc(token.module)) < (not previous.certs, is_opensc(previous.module))
            if better:
                chosen[token.key] = token
    return list(chosen.values())
