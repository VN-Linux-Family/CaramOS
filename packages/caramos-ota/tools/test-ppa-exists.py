#!/usr/bin/env python3
"""Does the test PPA exist? `make upload-test` asks before it signs a caramos-ota test build.

caramos-ota test builds (<1.7 version>~test<n>-0caramos1) go only to ppa:vietnamlinuxfamily/caram-os-test (round-5
review B1, owner decision 21/12), which the owner creates before the first one. Until then dput would fail after the
signature: refuse before signing.

One anonymous, read-only GET to Launchpad's API for that PPA, with a timeout. A redirect is not followed, so the
answer comes from api.launchpad.net only.

Exit status: 0 = the test PPA exists, 1 = Launchpad answers 404 (not created yet), 2 = no answer, another status, or
an answer that is not that PPA (fail closed: refuse). The reason goes to stderr.

Run with `python3 -I`; stdlib only.
"""

from __future__ import annotations

import http.client
import json
import sys
import urllib.error
import urllib.request

PPA = "ppa:vietnamlinuxfamily/caram-os-test"
URL = "https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu/caram-os-test"
NAME = "caram-os-test"
REFERENCE = "~vietnamlinuxfamily/ubuntu/caram-os-test"
TIMEOUT = 30

EXISTS, MISSING, NO_ANSWER = 0, 1, 2


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A 3xx answer stays an HTTPError: it is not followed to another place."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def say(message: str) -> None:
    print(f"test-ppa-exists: {message}", file=sys.stderr)


def check(url: str = URL) -> int:
    opener = urllib.request.build_opener(NoRedirect)
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            body = response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            say(f"{url}: 404, {PPA} does not exist")
            return MISSING
        say(f"{url}: HTTP {error.code}")
        return NO_ANSWER
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as error:
        # HTTPException: a connection closed in the middle of the answer (IncompleteRead) is not an OSError.
        say(f"{url}: {type(error).__name__}: {error}")
        return NO_ANSWER
    try:
        archive = json.loads(body)
    except (UnicodeDecodeError, ValueError) as error:
        say(f"{url}: the answer is not JSON ({error})")
        return NO_ANSWER
    if not isinstance(archive, dict) or archive.get("name") != NAME or archive.get("reference") != REFERENCE:
        say(f"{url}: the answer is not {PPA}")
        return NO_ANSWER
    say(f"{PPA} exists")
    return EXISTS


def main() -> int:
    return check()


if __name__ == "__main__":
    sys.exit(main())
