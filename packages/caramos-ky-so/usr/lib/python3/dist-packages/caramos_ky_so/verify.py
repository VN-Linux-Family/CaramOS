"""Read and check the signatures of a PDF file with pyHanko, against the bundled Vietnamese roots.

check_file() turns pyHanko's statuses into plain facts the window can say in a sentence each: who signed, which CA
issued the certificate, the time the signer's computer claimed, the timestamp (time and authority) if any, whether
the signed part is unchanged and what was added after it, whether the certificate leads to a Vietnamese root and was
valid when the document was signed. Nothing is fetched unless online=True (the "Kiểm tra thu hồi" button), which also
asks the issuers whether the certificates were revoked."""

from __future__ import annotations

import datetime as dt
import enum
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from . import certs, use_vendored

use_vendored()
from asn1crypto import tsp, x509  # noqa: E402
from pyhanko.pdf_utils.reader import PdfFileReader  # noqa: E402
from pyhanko.sign.diff_analysis import ModificationLevel, SuspiciousModification  # noqa: E402
from pyhanko.sign.validation import validate_pdf_signature, validate_pdf_timestamp  # noqa: E402
from pyhanko.sign.validation.settings import KeyUsageConstraints  # noqa: E402
from pyhanko.sign.validation.status import SignatureCoverageLevel  # noqa: E402
from pyhanko_certvalidator import ValidationContext  # noqa: E402

LOG = logging.getLogger(__name__)
# Vietnamese certificates carry digitalSignature, nonRepudiation or both; either is fine for a document signature.
KEY_USAGE = KeyUsageConstraints(key_usage={"digital_signature", "non_repudiation"}, match_all_key_usages=False)
# SHA-1 still appears in older chains (Ban Cơ yếu G1, MIC root): accepted, then reported as an old algorithm.
WEAK_HASHES = {"md2", "md5"}


# SignatureReport.error for a signature dictionary found outside the form that pyHanko cannot read; wording.py turns it
# into a sentence. A file with a /ByteRange is never reported as having no signatures.
UNREADABLE_OUTSIDE_FORM = "unreadable-outside-form"


class Changes(enum.Enum):
    NONE = "none"                # nothing after this signature
    SIGNATURES = "signatures"    # later signatures or form filling: normal for a document signed by several people
    VALIDATION_DATA = "validation_data"  # only data for long-term validation
    ANNOTATIONS = "annotations"  # comments or highlights added
    OTHER = "other"              # other changes after signing: the signed part may not be what is shown
    UNKNOWN = "unknown"


class Revocation(enum.Enum):
    NOT_CHECKED = "not_checked"
    GOOD = "good"
    REVOKED = "revoked"
    UNKNOWN = "unknown"


@dataclass
class SignatureReport:
    index: int
    field_name: str = ""
    is_document_timestamp: bool = False
    signer_name: str = ""
    signer_org: str = ""
    issuer_name: str = ""
    claimed_time: Optional[dt.datetime] = None
    timestamp_time: Optional[dt.datetime] = None
    timestamp_authority: str = ""
    timestamp_ok: Optional[bool] = None
    intact: bool = False
    changes: Changes = Changes.UNKNOWN
    covers_whole_file: bool = False
    trusted: bool = False
    trust_root: str = ""
    cert_not_before: Optional[dt.datetime] = None
    cert_not_after: Optional[dt.datetime] = None
    cert_valid_at_signing: Optional[bool] = None
    signing_moment: Optional[dt.datetime] = None
    old_algorithm: bool = False
    rewritten: bool = False  # the file was saved again after signing: the signed range no longer fits it
    revocation: Revocation = Revocation.NOT_CHECKED
    error: str = ""
    details: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class FileReport:
    path: Path
    signatures: list[SignatureReport] = field(default_factory=list)
    error: str = ""
    encrypted: bool = False


def _name_part(name: x509.Name, key: str) -> str:
    try:
        value = name.native.get(key)
    except Exception:  # an unusual name encoding
        return ""
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value)
    return str(value or "")


def _cn(cert: Optional[x509.Certificate]) -> str:
    if cert is None:
        return ""
    return _name_part(cert.subject, "common_name") or cert.subject.human_friendly


def _validity(cert: x509.Certificate) -> tuple[dt.datetime, dt.datetime]:
    validity = cert["tbs_certificate"]["validity"]
    return validity["not_before"].native, validity["not_after"].native


def _timestamp_time(embedded) -> Optional[dt.datetime]:
    """The time in the signature's timestamp token, read before validation (to validate the certificate then)."""

    try:
        signed_data = embedded.attached_timestamp_data
        if signed_data is None:
            return None
        content = signed_data["encap_content_info"]["content"].parsed
        if isinstance(content, tsp.TSTInfo):
            return content["gen_time"].native
    except Exception:
        LOG.debug("cannot read the timestamp token", exc_info=True)
    return None


def _changes(status) -> Changes:
    diff = getattr(status, "diff_result", None)
    if isinstance(diff, SuspiciousModification):
        return Changes.OTHER
    if status.coverage == SignatureCoverageLevel.ENTIRE_FILE:
        return Changes.NONE
    level = status.modification_level
    if level is None:
        return Changes.UNKNOWN
    return {
        ModificationLevel.NONE: Changes.NONE,
        ModificationLevel.LTA_UPDATES: Changes.VALIDATION_DATA,
        ModificationLevel.FORM_FILLING: Changes.SIGNATURES,
        ModificationLevel.ANNOTATIONS: Changes.ANNOTATIONS,
    }.get(level, Changes.OTHER)


def _uses_sha1(status) -> bool:
    if (getattr(status, "md_algorithm", "") or "").lower() == "sha1":
        return True
    path = getattr(status, "validation_path", None)
    if path is None:
        return False
    try:
        for cert in path.iter_certs(include_root=False):
            if cert.hash_algo == "sha1":
                return True
    except Exception:
        return False
    return False


def _context(trust_roots, other_certs, moment, online: bool) -> ValidationContext:
    return ValidationContext(
        trust_roots=list(trust_roots),
        other_certs=list(other_certs),
        moment=moment,
        allow_fetching=online,
        revocation_mode="soft-fail",
        weak_hash_algos=WEAK_HASHES,
    )


def _check_signature(index, embedded, trust_roots, other_certs, online: bool, vietnamese: bool,
                     ts_roots=None) -> SignatureReport:
    report = SignatureReport(index=index, field_name=embedded.field_name or "")
    report.is_document_timestamp = str(embedded.sig_object_type) == "/DocTimeStamp"
    ts_time = _timestamp_time(embedded)
    claimed = embedded.self_reported_timestamp
    report.claimed_time = claimed
    moment = ts_time or claimed
    if moment is not None and moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt.timezone.utc)
    report.signing_moment = moment
    # A timestamp is checked at its own time: a TSA certificate that has expired since then is fine. Always offline,
    # like trust below: fetched revocation data for a TSA (a stale CRL) turned real Ban Cơ yếu timestamps into "could
    # not be checked" once the online check was on (seen in the VM, 28/11/2026). The online check only adds revocation.
    ts_moment = ts_time.replace(tzinfo=dt.timezone.utc) if ts_time is not None and ts_time.tzinfo is None else ts_time
    ts_context = _context(ts_roots if ts_roots is not None else trust_roots, other_certs, ts_moment, False)

    if report.is_document_timestamp:
        status = validate_pdf_timestamp(embedded, validation_context=ts_context)
        report.timestamp_time = status.timestamp
        report.timestamp_authority = _cn(status.signing_cert)
        report.timestamp_ok = status.valid and status.intact and status.trusted
        report.signer_name = report.timestamp_authority
        report.issuer_name = _name_part(status.signing_cert.issuer, "common_name") if status.signing_cert else ""
    else:
        # Trust and integrity always come from the offline check; the online one below only adds revocation.
        context = _context(trust_roots, other_certs, moment, False)
        status = validate_pdf_signature(embedded, signer_validation_context=context,
                                        ts_validation_context=ts_context, key_usage_settings=KEY_USAGE)
        cert = status.signing_cert
        report.signer_name = _cn(cert)
        report.signer_org = _name_part(cert.subject, "organization_name") if cert else ""
        report.issuer_name = _name_part(cert.issuer, "common_name") if cert else ""
        ts = status.timestamp_validity
        if ts is not None:
            report.timestamp_time = ts.timestamp
            report.timestamp_authority = _cn(ts.signing_cert)
            report.timestamp_ok = ts.valid and ts.intact and ts.trusted
        if online and status.trusted:
            report.revocation = _revocation(embedded, trust_roots, other_certs, moment)

    cert = status.signing_cert
    report.intact = bool(status.intact and status.valid)
    report.covers_whole_file = status.coverage == SignatureCoverageLevel.ENTIRE_FILE
    report.changes = _changes(status)
    report.trusted = bool(status.trusted)
    path = getattr(status, "validation_path", None)
    if path is not None:
        anchor = path.trust_anchor.certificate if hasattr(path.trust_anchor, "certificate") else None
        if anchor is not None:
            report.trust_root = certs.root_name(anchor, vietnamese) or _cn(anchor)
    if cert is not None:
        report.cert_not_before, report.cert_not_after = _validity(cert)
        if moment is not None:
            report.cert_valid_at_signing = report.cert_not_before <= moment <= report.cert_not_after
    report.old_algorithm = _uses_sha1(status)
    report.details = [
        ("Field", report.field_name),
        ("Digest", str(getattr(status, "md_algorithm", "") or "")),
        ("Coverage", str(status.coverage.name if status.coverage else "")),
        ("Modification level", str(getattr(status.modification_level, "name", ""))),
        ("pyHanko", status.summary()),
    ]
    if cert is not None:
        report.details += [
            ("Certificate serial", f"{cert.serial_number:X}"),
            ("Certificate SHA-256", certs.fingerprint(cert)),
            ("Subject", cert.subject.human_friendly),
            ("Issuer", cert.issuer.human_friendly),
        ]
    return report


def _revocation(embedded, trust_roots, other_certs, moment) -> Revocation:
    """Ask the issuers (OCSP or CRL, fetched now) whether the certificate was revoked. Revocation is permanent, so an
    answer given today may stand for the signing time (retroactive_revinfo). No usable answer is UNKNOWN: the server
    did not answer, or no longer answers for an expired certificate. It never changes the offline trust result."""

    context = ValidationContext(trust_roots=list(trust_roots), other_certs=list(other_certs), moment=moment,
                                allow_fetching=True, revocation_mode="require", retroactive_revinfo=True,
                                weak_hash_algos=WEAK_HASHES)
    try:
        status = validate_pdf_signature(embedded, signer_validation_context=context, key_usage_settings=KEY_USAGE,
                                        skip_diff=True)
    except Exception:
        LOG.debug("revocation check failed", exc_info=True)
        return Revocation.UNKNOWN
    if status.revoked:
        return Revocation.REVOKED
    return Revocation.GOOD if status.trusted else Revocation.UNKNOWN


def _signatures_outside_form(reader) -> tuple[list, int]:
    """Signature widgets on the pages that the AcroForm does not list. Some generators write no /AcroForm at all
    (rootca.gov.vn's PDF of Luật Giao dịch điện tử 2023): pyHanko then lists no signatures, though poppler does.
    Returns the signatures pyHanko can read and the number of signature fields it cannot."""

    from pyhanko.sign.validation.pdf_embedded import EmbeddedPdfSignature

    found, broken, seen = [], 0, set()
    try:
        count = int(reader.root["/Pages"]["/Count"])
    except Exception:
        return found, broken
    for page_ix in range(count):
        try:
            page = reader.find_page_for_modification(page_ix)[0].get_object()
            annots = page.get("/Annots")
            annots = list(annots.get_object()) if annots is not None else []
        except Exception:
            continue
        for ref in annots:
            try:
                field = ref.get_object()
                if "/V" not in field and "/Parent" in field:
                    field = field["/Parent"].get_object()
                if field.get("/FT") != "/Sig" or "/V" not in field:
                    continue
                value = field.raw_get("/V")
                ident = (getattr(value, "idnum", None), getattr(value, "generation", None))
                if ident != (None, None) and ident in seen:
                    continue
                seen.add(ident)
                name = str(field.get("/T") or f"Signature{len(found) + broken + 1}")
                found.append(EmbeddedPdfSignature(reader, field, name))
            except Exception:
                LOG.debug("a signature field outside the form could not be read", exc_info=True)
                broken += 1
    return found, broken


def _rewritten_after_signing(byte_range, data: bytes) -> bool:
    """Whether the file was saved again after signing, the old signature dictionary carried over: the signed range ends
    beyond the end of the file, or its gap does not hold the signature's hex /Contents. rootca.gov.vn's PDF of Luật Giao
    dịch điện tử 2023 has /ByteRange [0 3605230 3630000 39439] in a 514 663-byte file (re-saved or compressed)."""

    try:
        a, b, c, d = (int(v) for v in byte_range)
    except (TypeError, ValueError):
        return False
    if min(a, b, c, d) < 0 or c + d > len(data) or a + b > c:
        return True
    return re.fullmatch(rb"\s*<[0-9A-Fa-f\s]*>\s*", data[a + b:c]) is None


def _has_signature_dictionary(path: Path) -> bool:
    """Whether the file holds a signature dictionary at all. Its /ByteRange cannot sit in a compressed object stream,
    because the signed byte ranges point into the file itself."""

    try:
        return b"/ByteRange" in path.read_bytes()
    except OSError:
        return False


def check_file(path: Path | str, online: bool = False, vietnamese: bool = True,
               trust_roots: Optional[Iterable[x509.Certificate]] = None,
               other_certs: Optional[Iterable[x509.Certificate]] = None) -> FileReport:
    path = Path(path)
    report = FileReport(path=path)
    roots = list(trust_roots) if trust_roots is not None else [r.certificate for r in certs.roots()]
    others = list(other_certs) if other_certs is not None else list(certs.intermediates())
    # Timestamps from DigiCert or Sectigo chain to their own roots, bundled for timestamps only; signers never get them.
    ts_roots = roots + list(certs.tsa_roots()) if trust_roots is None else roots
    try:
        handle = path.open("rb")
    except OSError as error:
        report.error = str(error)
        return report
    with handle:
        try:
            reader = PdfFileReader(handle, strict=False)
            if reader.encrypted:
                report.encrypted = True
                result = reader.decrypt("")
                if not getattr(result, "status", None) or str(getattr(result.status, "name", "")) == "FAILED":
                    report.error = "encrypted"
                    return report
            embedded = list(reader.embedded_signatures)
            broken = 0
            if not embedded:
                embedded, broken = _signatures_outside_form(reader)
        except Exception as error:  # not a PDF, or a damaged one
            LOG.debug("cannot read %s", path, exc_info=True)
            report.error = str(error) or error.__class__.__name__
            return report
        try:
            data = path.read_bytes()
        except OSError:
            data = b""
        for index, sig in enumerate(embedded, start=1):
            try:
                one = _check_signature(index, sig, roots, others, online, vietnamese, ts_roots=ts_roots)
                if not one.intact and data and _rewritten_after_signing(getattr(sig, "byte_range", None), data):
                    one.rewritten = True
                report.signatures.append(one)
            except Exception as error:
                LOG.debug("signature %s of %s", index, path, exc_info=True)
                report.signatures.append(SignatureReport(index=index, field_name=sig.field_name or "",
                                                         error=str(error) or error.__class__.__name__))
        for _ in range(broken):
            report.signatures.append(SignatureReport(index=len(report.signatures) + 1, error=UNREADABLE_OUTSIDE_FORM))
        if not report.signatures and _has_signature_dictionary(path):
            report.signatures.append(SignatureReport(index=1, error=UNREADABLE_OUTSIDE_FORM))
    return report
