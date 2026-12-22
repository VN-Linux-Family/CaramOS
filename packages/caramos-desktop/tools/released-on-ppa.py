#!/usr/bin/env python3
"""Is a released caramos-desktop on the main PPA? `make upload-test` asks before it signs a test build.

Test builds of caramos-desktop (<v>~test<n>-0caramos1) go to the main PPA only while no released caramos-desktop
(a version without ~test) has ever been published there (owner decision 20/12): until then no machine has a
caramos-desktop package, so apt never pulls a test build onto one. After that, a test build would upgrade every
machine, and test builds need the test PPA.

Asks Launchpad's anonymous, read-only API for every caramos-desktop source on the main PPA, any status, every page.

Exit status: 0 = no released version (upload allowed), 1 = a released version exists, 2 = the query failed or its
answer did not parse (fail closed: refuse). The versions seen go to stderr.

Run with `python3 -I`; stdlib only.
"""

from __future__ import annotations

import http.client
import json
import sys
import urllib.error
import urllib.request

SOURCE = "caramos-desktop"
API = "https://api.launchpad.net/1.0/"
URL = (
    API + "~vietnamlinuxfamily/+archive/ubuntu/caram-os"
    "?ws.op=getPublishedSources&source_name=" + SOURCE + "&exact_match=true&ws.size=300"
)
TIMEOUT = 30
# A guard against a next_collection_link that never ends: far more pages than caramos-desktop will ever have.
MAX_PAGES = 50

ALLOWED, RELEASED, FAILED = 0, 1, 2


class QueryError(Exception):
    pass


def fetch(url: str) -> dict:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = response.read()
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as error:
        # HTTPException: a connection closed in the middle of the answer (IncompleteRead) is not an OSError.
        raise QueryError(f"{url}: {type(error).__name__}: {error}") from error
    try:
        page = json.loads(body)
    except (UnicodeDecodeError, ValueError) as error:
        raise QueryError(f"{url}: the answer is not JSON ({error})") from error
    if not isinstance(page, dict):
        raise QueryError(f"{url}: the answer is not a JSON object")
    return page


def published_versions(url: str = URL) -> list[str]:
    """Every source_package_version of every page, in Launchpad's order."""
    versions = []
    for _ in range(MAX_PAGES):
        page = fetch(url)
        entries = page.get("entries")
        if not isinstance(entries, list):
            raise QueryError(f"{url}: the answer has no list of entries")
        for entry in entries:
            if not isinstance(entry, dict):
                raise QueryError(f"{url}: an entry is not a JSON object: {entry!r}")
            version = entry.get("source_package_version")
            if not isinstance(version, str) or not version:
                raise QueryError(f"{url}: an entry has no source_package_version: {entry!r}")
            # exact_match=true: an entry of another source means the query is not what this script thinks.
            if entry.get("source_package_name", SOURCE) != SOURCE:
                raise QueryError(f"{url}: an entry is not of {SOURCE}: {entry!r}")
            versions.append(version)
        next_url = page.get("next_collection_link")
        if next_url is None:
            return versions
        if not isinstance(next_url, str) or not next_url.startswith(API):
            raise QueryError(f"{url}: next_collection_link is not a Launchpad API link: {next_url!r}")
        url = next_url
    raise QueryError(f"more than {MAX_PAGES} pages of answers")


def main() -> int:
    try:
        versions = published_versions()
    except QueryError as error:
        print(f"released-on-ppa: could not ask Launchpad: {error}", file=sys.stderr)
        return FAILED
    print(f"released-on-ppa: {SOURCE} on ppa:vietnamlinuxfamily/caram-os: {' '.join(versions) or '(none)'}",
          file=sys.stderr)
    released = [version for version in versions if "~test" not in version]
    if released:
        print(f"released-on-ppa: released {SOURCE} on the main PPA: {' '.join(released)}", file=sys.stderr)
        return RELEASED
    return ALLOWED


if __name__ == "__main__":
    sys.exit(main())
