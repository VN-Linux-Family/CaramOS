"""Does a CaramOS site answer as caramos-ota needs it to? Checks a site against "HTTP contract with the landing" in
docs/caramos-1.7-packages/plan-phase-4a-engine.md. For the author of the site too: one file, only Python's own modules.

    python3 landing_contract.py BASE_URL RELEASE PERCENT [--reports]
    python3 landing_contract.py https://a-preview.example 1.7.0.2 5 --reports

RELEASE must have a row with PERCENT there. It prints one line for each broken rule and ends with status 1, or says
that the site keeps the contract. --reports also sends one daily report per code of 1.7. Each counts as one computer, so
it is refused for the site that counts the real ones. A site takes a code it does not know as well and stores it as
"other": whether each code is stored under its own name shows only on the statistics page.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import quote, urlsplit

REAL_SITE = "caramos.vietnamlinuxfamily.net"
MAX_BYTES = 4096
SECONDS = 3                                   # the whole answer, by the contract
NO_ROW = "999.999.999.999~test9999"           # nobody makes a row for this one
BAD_RELEASES = ("", "1", "x", "1.7.0.2.1", "1.7.0.2-0caramos1", "1.7.0~beta1")
CODES = ("rollout", "rollout-unreachable", "not-published", "not-downloaded", "ppa-disabled", "held")
ACCEPTED = (200, 201, 202, 204)
ONLY_THE_PAGE = ("Look at the statistics page for each of these codes: a site that does not know one takes it too and "
                 "stores it as \"other\". " + ", ".join(CODES))


class NoAnswer(Exception):
    """Nothing, or not all of it, within the time."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any) -> None:
        return None


@functools.cache
def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_NoRedirect)


def _fetch(url: str, data: bytes | None = None) -> tuple[int, Any, bytes]:
    """(status, headers, up to MAX_BYTES + 1 bytes of the body) as the site gave them, redirects included."""

    headers = {"User-Agent": "caramos-ota", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    opener = _opener()
    end = time.monotonic() + SECONDS
    try:
        try:
            response = opener.open(urllib.request.Request(url, data=data, headers=headers), timeout=SECONDS)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body = b""
            while len(body) <= MAX_BYTES:
                if time.monotonic() > end:
                    raise NoAnswer
                part = response.read1(MAX_BYTES + 1 - len(body))
                if not part:
                    break
                body += part
            return response.status, response.headers, body
    except (OSError, http.client.HTTPException) as error:
        raise NoAnswer from error


def _answer(base: str, release: str, percent: int, what: str) -> list[str]:
    """What is wrong with the answer for a release that must be at percent."""

    status, headers, body = _fetch(f"{base}/api/rollout?release={quote(release)}")
    if 300 <= status < 400:
        return [f"{what}: status {status}, a redirect, which caramos-ota does not follow"]
    if status != 200:
        return [f"{what}: status {status}, not 200"]
    wrong = []
    if "no-store" not in (headers.get("Cache-Control") or "").lower():
        wrong.append(f"{what}: no Cache-Control: no-store")
    if len(body) > MAX_BYTES:
        return [*wrong, f"{what}: more than {MAX_BYTES} bytes"]
    try:
        said = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        return [*wrong, f"{what}: not JSON"]
    if not isinstance(said, dict):
        return [*wrong, f"{what}: JSON, but not an object"]
    for name, right in (("schema", 1), ("release", release), ("percent", percent)):
        if name not in said:
            wrong.append(f"{what}: no \"{name}\"")
        elif type(said[name]) is not type(right) or said[name] != right:
            wrong.append(f"{what}: \"{name}\" is {json.dumps(said[name])[:80]}, not {json.dumps(right)}")
    return wrong


def problems(base_url: str, row: tuple[str, int], *, reports: bool) -> list[str]:
    """One line per broken rule; row is a release that the site has, with its percentage. ValueError for reports to the
    real site."""

    base = base_url.rstrip("/")
    host = (urlsplit(base).hostname or "").rstrip(".").lower()
    if reports and (host == REAL_SITE or host.endswith("." + REAL_SITE)):
        raise ValueError(f"no reports to {REAL_SITE}: they would count as computers in use")
    wrong: list[str] = []
    try:
        what = f"the release {row[0]}"
        wrong += _answer(base, *row, what)
        what = "a release without a row"
        wrong += _answer(base, NO_ROW, 100, what)
        for release in BAD_RELEASES:
            what = f"the bad release \"{release}\""
            status = _fetch(f"{base}/api/rollout?release={quote(release)}")[0]
            if status != 400:
                wrong.append(f"{what}: status {status}, not 400")
        for code in CODES if reports else ():
            what = f"a report with the code {code}"
            # An id like a computer's, the same each time, so that a second run on that day counts nothing more.
            made_up = hashlib.sha256(f"landing contract check:{code}".encode()).hexdigest()
            report = {"id": made_up, "version": "1.7.0", "edition": "cinnamon", "wait": code, "setting": "home"}
            status = _fetch(f"{base}/api/active", json.dumps(report).encode())[0]
            if status not in ACCEPTED:
                wrong.append(f"{what}: status {status}; the site must take it (204)")
    except NoAnswer:    # each of the others would take as long
        wrong.append(f"{what}: no whole answer within {SECONDS} seconds; the rest was not tried")
    return wrong


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a CaramOS site against what caramos-ota needs of it.")
    parser.add_argument("base_url", metavar="BASE_URL", help="https://a-preview.example")
    parser.add_argument("release", metavar="RELEASE", help="a release that has a row there, for example 1.7.0.2")
    parser.add_argument("percent", metavar="PERCENT", type=int, help="the percentage of that row")
    parser.add_argument("--reports", action="store_true", help=f"also send one report per code (never to {REAL_SITE})")
    options = parser.parse_args(arguments)
    try:
        wrong = problems(options.base_url, (options.release, options.percent), reports=options.reports)
    except ValueError as error:
        parser.error(str(error))
    for line in wrong:
        print(line)
    if options.reports:
        print(ONLY_THE_PAGE)
    if not wrong:
        print("The site keeps the contract.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
