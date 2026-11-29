"""Where the timestamp comes from (dấu thời gian: a trusted server's record of when the document was signed).

Certificates of Ban Cơ yếu Chính phủ get Ban Cơ yếu's own server (Công văn 689/BCY-CTSBMTT: http://tsa.ca.gov.vn),
whose timestamps chain to its G2 root. Other certificates get a well-known international service, because NEAC lists
no public address for the licensed Vietnamese TSAs. A server set in the settings comes first. Without any answer the
file is signed without a timestamp, after the user agrees (checkers may then say "Không đủ thông tin").

NĐ 23/2025 Điều 32 khoản 1: where the signing time must be verified, the recipient checks a timestamp from a
licensed timestamp service. The window therefore says when it used an international service, and where to enter the
signature provider's own timestamp server; it makes no claim about any service's licence."""

from __future__ import annotations

import asyncio
from typing import Iterable, Optional

from . import use_vendored

VGCA_TSA = "http://tsa.ca.gov.vn"
PUBLIC_TSAS = ("http://timestamp.digicert.com", "http://timestamp.sectigo.com")
TIMEOUT = 8


INTERNATIONAL = {"timestamp.digicert.com": "DigiCert", "timestamp.sectigo.com": "Sectigo"}


def international_name(url: Optional[str]) -> Optional[str]:
    """DigiCert or Sectigo for their servers, else None (Ban Cơ yếu's, a server set by the user, or no timestamp)."""

    if not url:
        return None
    from urllib.parse import urlsplit

    return INTERNATIONAL.get((urlsplit(url).hostname or "").lower())


def is_vgca(issuer_org: str) -> bool:
    folded = issuer_org.lower()
    return "ban cơ yếu" in folded or "ban co yeu" in folded


def candidates(issuer_org: str, custom: Optional[str] = None) -> list[str]:
    urls = [custom] if custom else []
    urls += [VGCA_TSA] if is_vgca(issuer_org) else []
    urls += list(PUBLIC_TSAS)
    seen, ordered = set(), []
    for url in urls:
        if url and url not in seen:
            seen.add(url)
            ordered.append(url)
    return ordered


def answers(url: str, timeout: int = TIMEOUT) -> bool:
    """Whether the server returns a valid timestamp for a dummy hash."""

    use_vendored()
    from pyhanko.sign.timestamps import HTTPTimeStamper

    try:
        asyncio.run(HTTPTimeStamper(url, timeout=timeout).async_dummy_response("sha256"))
        return True
    except Exception:
        return False


def first_working(urls: Iterable[str], check=answers) -> Optional[str]:
    for url in urls:
        if check(url):
            return url
    return None
