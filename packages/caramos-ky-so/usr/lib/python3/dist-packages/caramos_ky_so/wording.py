"""The sentences the checking window shows for a file and each signature, in plain words (no GTK here, so the tests
can read them). Every row is (title, text, problem)."""

from __future__ import annotations

import datetime as dt
from typing import Optional

from .i18n import _, ngettext
from .verify import UNREADABLE_OUTSIDE_FORM, Changes, FileReport, Revocation, SignatureReport


def _when(moment: Optional[dt.datetime]) -> str:
    if moment is None:
        return ""
    if moment.tzinfo is not None:
        moment = moment.astimezone()
    return _("%(time)s on %(date)s") % {"time": moment.strftime("%H:%M"), "date": moment.strftime("%d/%m/%Y")}


def _day(moment: Optional[dt.datetime]) -> str:
    return moment.strftime("%d/%m/%Y") if moment else ""


def covered_by(report: FileReport, sig: SignatureReport) -> Optional[SignatureReport]:
    """The later signature, intact and trusted, that covers the whole file, if any. Changes made after this signature
    are then part of what that later signer signed (in Vietnamese offices, a clerk often adds the document number and
    date after the director signs, then the organisation signs)."""

    return next((other for other in report.signatures if other.index > sig.index and not other.error
                 and other.intact and other.trusted and other.covers_whole_file), None)


def settled(report: FileReport, sig: SignatureReport) -> bool:
    return covered_by(report, sig) is not None


def is_good(sig: SignatureReport, is_settled: bool = False) -> bool:
    return (not sig.error and sig.intact and sig.trusted and (sig.changes != Changes.OTHER or is_settled)
            and sig.revocation != Revocation.REVOKED and sig.cert_valid_at_signing is not False)


def title(sig: SignatureReport) -> str:
    if sig.is_document_timestamp:
        return _("Document timestamp %d") % sig.index
    if sig.signer_name:
        return _("Signature %(n)d: %(name)s") % {"n": sig.index, "name": sig.signer_name}
    return _("Signature %d") % sig.index


def verdict(sig: SignatureReport, is_settled: bool = False, cover: Optional[SignatureReport] = None) -> str:
    if sig.error:
        return _("This signature could not be read.")
    if sig.rewritten:
        return _("This copy was saved again after signing (for example compressed), so it is no longer the file that "
                 "was signed. To check it, ask the sender for the original.")
    if not sig.intact:
        return _("The signed content was changed after signing.")
    if sig.changes == Changes.OTHER and not is_settled:
        return _("The file was changed after signing in a way that may hide what was signed.")
    if sig.revocation == Revocation.REVOKED:
        return _("The certificate was revoked.")
    if not sig.trusted:
        return _("Intact, but the certificate does not lead to a Vietnamese root this computer knows.")
    if sig.cert_valid_at_signing is False:
        return _("Intact, but the certificate was not valid when the document was signed.")
    if sig.changes == Changes.OTHER and cover is not None:
        return _("Intact, and the certificate leads to a Vietnamese root. The changes made afterwards are covered "
                 "by signature %(n)d (%(name)s).") % {"n": cover.index, "name": cover.signer_name or "?"}
    return _("Intact, and the certificate leads to a Vietnamese root.")


def summary(report: FileReport) -> str:
    count = len(report.signatures)
    good = sum(1 for sig in report.signatures if is_good(sig, settled(report, sig)))
    head = ngettext("The file has %d digital signature.", "The file has %d digital signatures.", count) % count
    if good == count:
        tail = _("It is intact and leads to a Vietnamese root.") if count == 1 else \
            _("All of them are intact and lead to Vietnamese roots.")
    else:
        bad = count - good
        tail = ngettext("%d of them needs a closer look.", "%d of them need a closer look.", bad) % bad
    return f"{head} {tail}"


def disclaimer() -> str:
    """Under every result: what the check is and is not."""

    return _("This check is for your reference only: it does not replace an official validation and has no legal "
             "value. The Vietnamese roots it uses come with this app for checking documents only.")


def rows(sig: SignatureReport, is_settled: bool = False) -> list[tuple[str, str, bool]]:
    if sig.error:
        if sig.error == UNREADABLE_OUTSIDE_FORM:
            return [(_("Problem"), _("The file contains a digital signature that is not stored the standard way, so "
                                     "it could not be checked."), True)]
        return [(_("Problem"), sig.error, True)]
    items: list[tuple[str, str, bool]] = []
    if sig.is_document_timestamp:
        items.append((_("Timestamp"), _("Added by %(tsa)s at %(when)s.") % {
            "tsa": sig.timestamp_authority or _("an unknown server"), "when": _when(sig.timestamp_time)},
            not sig.timestamp_ok))
    else:
        signer = sig.signer_name + (f", {sig.signer_org}" if sig.signer_org else "")
        items.append((_("Signed by"), signer, False))
        validity = ""
        if sig.cert_not_before and sig.cert_not_after:
            validity = " " + _("Valid from %(start)s to %(end)s.") % {
                "start": _day(sig.cert_not_before), "end": _day(sig.cert_not_after)}
        items.append((_("Certificate"), _("Issued by %s.") % (sig.issuer_name or _("an unknown issuer"))
                      + validity + " " + _("The certificate is the electronic record of whose signature it is."),
                      False))
        if sig.timestamp_time is not None and sig.timestamp_ok:
            when = _("%(when)s, according to the timestamp of %(tsa)s.") % {
                "when": _when(sig.timestamp_time), "tsa": sig.timestamp_authority or _("an unknown server")}
            items.append((_("Signing time"), when, False))
        elif sig.timestamp_time is not None:
            # An unchecked timestamp's time is worth no more than the signer's own clock.
            when = _("%(when)s, according to a timestamp that could not be checked (said to be from %(tsa)s).") % {
                "when": _when(sig.timestamp_time), "tsa": sig.timestamp_authority or _("an unknown server")}
            items.append((_("Signing time"), when, True))
        if sig.timestamp_time is not None:
            items.append((_("Timestamp"), _("Present and checked.") if sig.timestamp_ok else
                          _("Present, but it could not be checked."), not sig.timestamp_ok))
        else:
            claimed = _when(sig.claimed_time)
            items.append((_("Signing time"), (_("%s, according to the signer's own computer clock.") % claimed)
                          if claimed else _("Not stated."), False))
            items.append((_("Timestamp"), _("No timestamp. A timestamp is a trusted server's record of when the "
                                            "document was signed; without one, some checkers say there is not "
                                            "enough information."), False))
    if sig.rewritten:
        items.append((_("Content"), _("The signed range lies outside this file: it was rewritten after signing."), True))
    elif not sig.intact:
        items.append((_("Content"), _("The signed part was changed: the signature no longer matches it."), True))
    else:
        after = {
            Changes.NONE: _("Nothing changed after signing."),
            Changes.SIGNATURES: _("Signatures or form entries were added afterwards. That is normal when several "
                                  "people sign."),
            Changes.VALIDATION_DATA: _("Only data for long-term checking was added afterwards."),
            Changes.ANNOTATIONS: _("Comments or highlights were added afterwards."),
            Changes.OTHER: _("Other changes were made afterwards, then a later signature covered them (for "
                             "example a clerk adding the document number and date before the organisation "
                             "signs).") if is_settled else
            _("Other changes were made afterwards. What you see may not be what was signed."),
            Changes.UNKNOWN: _("Changes after signing could not be analysed."),
        }[sig.changes]
        items.append((_("Content"), _("The signed part is intact.") + " " + after,
                      sig.changes == Changes.OTHER and not is_settled))
        items.append((_("Coverage"), _("The signature covers the whole file.") if sig.covers_whole_file else
                      _("The signature covers the file as it was when signed, not what was added later."), False))
    if not sig.is_document_timestamp:
        if sig.trusted:
            items.append((_("Trust"), _("The certificate leads to %s.") % sig.trust_root, False))
        else:
            items.append((_("Trust"), _("The certificate does not lead to a Vietnamese root this computer knows, "
                                        "or it is not valid for signing."), True))
        if sig.cert_valid_at_signing is True:
            items.append((_("Validity when signed"), _("The certificate was valid when the document was signed."),
                          False))
        elif sig.cert_valid_at_signing is False:
            items.append((_("Validity when signed"), _("The certificate was not valid when the document was "
                                                        "signed."), True))
        if sig.old_algorithm:
            items.append((_("Algorithm"), _("The certificate chain uses the old SHA-1 algorithm."), True))
        revocation = {
            Revocation.NOT_CHECKED: (_("Not checked yet. Use Check revocation below (needs the internet)."), False),
            Revocation.GOOD: (_("The issuer confirms the certificate was not revoked."), False),
            Revocation.REVOKED: (_("The certificate was revoked."), True),
            Revocation.UNKNOWN: (_("No clear answer from the issuer: it could not be reached, or it no longer "
                                   "answers for a certificate that has expired."), False),
        }[sig.revocation]
        items.append((_("Revocation"), *revocation))
    return items
