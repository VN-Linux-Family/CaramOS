#!/usr/bin/env python3
"""The 5% row of a handover release, made before anything of it is uploaded (docs/caramos-1.7-packages/
plan-phase-4a-release.md, Task 5; design 4.10; TC-ROL-18).

A handover release is the one whose number is HANDOVER_RELEASE in the handover migration of caramos-ota (design 4.5).
Before any of its packages goes to the main PPA, upload.py and release.py call ensure_row: the site's row for that
release must say 5%, or be made at 5% now. A release without a row is open to every computer, so an upload that cannot
make sure of the row stops before its dput.

The contract with the landing (server/rollout.js of the landing's repository):

    POST /api/rollout   Authorization: Bearer <token>   {"schema": 1, "release": "1.7.0.2", "percent": 5}
    201 {"schema": 1, "release": ..., "percent": 5}      the row was made
    409 {"schema": 1, "release": ..., "percent": <now>}  there is one, and it was left as it is
    401  wrong token          400  anything else, also a percent other than 5

The token can only make a 5% row for a release that has none: it cannot change, raise, stop or delete one. The person
who uploads keeps it in ~/.config/caramos-release/rollout-token, mode 600; it is never printed, logged or put on a
command line.

Once a handover release is out, no row is made: it had one before its first upload, and a new one would narrow a
release that is open to all. What is sent then, a rebuild (-0caramos2) or a single package, only asks GET, stops at 0,
and goes on at any other number. Out means that the main PPA has ever had caramos-ota of this release, also one that is
superseded or deleted now. upload.py asks Launchpad each time, and stops when it does not answer. The Debian revision of
the package does not say it: when the first run stopped at the row, -0caramos2 is the first upload. Nor does GET, which
answers 100 for a release without a row.

CARAMOS_RELEASE_LANDING may name a made-up site for tests, only as http://127.0.0.1:<port>. No redirect is followed.
Standard library only; run with python3 -I.
"""

from __future__ import annotations

import ast
import http.client
import json
import os
import re
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

LANDING = "https://caramos.vietnamlinuxfamily.net"
ROLLOUT = "/api/rollout"
LOCAL_LANDING = re.compile(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}")
ENVIRONMENT = "CARAMOS_RELEASE_LANDING"
TOKEN_FILE = Path.home() / ".config/caramos-release/rollout-token"
PERCENT = 5
TIMEOUT = 10        # seconds for one request
MAX_BYTES = 4096    # of an answer
WAIT = 60           # seconds after a 201 until GET has to say 5
POLL = 5            # seconds between two GETs then
USER_AGENT = "caramos-release-upload/1"
MIGRATIONS = "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/migrations"
NAME = "HANDOVER_RELEASE"
# As caramos-ota reads it (caramos_ota/rollout.py RELEASE) and as the landing takes it.
RELEASE = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3}){1,3}(~test[0-9]{1,4})?")
TOKEN = re.compile(r"[\x21-\x7e]{1,512}")  # printable, no blank: it goes into a header


class RowError(Exception):
    """No upload of this release now; the text says why, and never holds the token."""


# ---- Which release is a handover ------------------------------------------------------------------------------------

def _constant(path: Path) -> tuple[bool, object]:
    """(whether the file sets HANDOVER_RELEASE at its top level, the value), read with ast and never run."""

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise RowError(f"{path}: cannot be read ({error})") from error
    if NAME not in text:
        return False, None
    try:
        module = ast.parse(text, filename=str(path))
    except (SyntaxError, ValueError) as error:
        raise RowError(f"{path} names {NAME} and cannot be parsed: {error}") from error
    found, value = False, None
    for node in module.body:
        if isinstance(node, ast.Assign):
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            names = [node.target.id]
        else:
            continue
        if NAME in names:
            found = True
            value = node.value.value if isinstance(node.value, ast.Constant) else node.value
    return found, value


def handover_release(tree: Path) -> str | None:
    """HANDOVER_RELEASE of the one migration.py of caramos-ota that sets it at its top level; None when none does."""

    found = []
    paths = sorted((Path(tree) / MIGRATIONS).glob("*/migration.py"))
    if not paths:  # the folder has moved: no release would ever be a handover again
        raise RowError(f"no migration.py below {MIGRATIONS}: nobody can say whether this is a handover release")
    for path in paths:
        sets, value = _constant(path)
        if sets:
            found.append((path, value))
    if not found:
        return None
    if len(found) > 1:
        raise RowError(f"{NAME} is set in {len(found)} migrations, one is allowed: "
                       + ", ".join(str(path.relative_to(tree)) for path, _ in found))
    path, value = found[0]
    if not isinstance(value, str) or not RELEASE.fullmatch(value):
        shown = repr(value) if isinstance(value, (str, int, float)) else "an expression"
        raise RowError(f"{path.relative_to(tree)}: {NAME} is no release number ({shown})")
    return value


# ---- The site -------------------------------------------------------------------------------------------------------

def landing_from_environment() -> str:
    """LANDING, or the made-up site that CARAMOS_RELEASE_LANDING names on 127.0.0.1."""

    given = os.environ.get(ENVIRONMENT)
    if given is None:
        return LANDING
    if not LOCAL_LANDING.fullmatch(given):
        raise RowError(f"{ENVIRONMENT} may only name http://127.0.0.1:<port>, a made-up site for tests")
    return given


def read_token(path: Path) -> str:
    """The token, from a regular file of this user that nobody else may read. The errors never show its content."""

    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError as error:
        raise RowError(f"there is no {path}: the token of the 5% row (mode 600) is needed for this release") from error
    except OSError as error:
        raise RowError(f"{path} cannot be opened: {error.strerror}") from error
    with os.fdopen(descriptor, "rb") as handle:
        facts = os.fstat(handle.fileno())
        if not stat.S_ISREG(facts.st_mode):
            raise RowError(f"{path} is not a regular file")
        if facts.st_uid != os.geteuid():
            raise RowError(f"{path} belongs to another user")
        if facts.st_mode & 0o077:
            raise RowError(f"{path} can be read by others (mode {stat.S_IMODE(facts.st_mode):o}): "
                           f"chmod 600 it, and get a new token if somebody else may have read it")
        data = handle.read(MAX_BYTES + 1)
    try:
        token = data.decode("ascii").strip()
    except UnicodeDecodeError:
        token = None
    if not token:
        raise RowError(f"{path} is empty" if not data.strip() else f"{path} does not hold a token")
    if len(data) > MAX_BYTES or not TOKEN.fullmatch(token):
        raise RowError(f"{path} does not hold a token: one line of printable characters without blanks")
    return token


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        raise RowError(f"the site answered {code} with a redirect, which is not followed")


def _request(landing: str, method: str, path: str, token: str | None = None,
             body: dict | None = None) -> tuple[int, object]:
    """(status, the JSON of the answer or None). RowError when there is no usable answer."""

    url = landing + path
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    handlers: list[urllib.request.BaseHandler] = [_NoRedirect]
    if landing != LANDING:
        handlers.append(urllib.request.ProxyHandler({}))  # 127.0.0.1 is this computer, whatever proxy is set
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        response = urllib.request.build_opener(*handlers).open(request, timeout=TIMEOUT)
    except urllib.error.HTTPError as error:
        response = error
    except RowError:
        raise
    except (OSError, http.client.HTTPException, ValueError) as error:
        reason = getattr(error, "reason", None) or error
        raise RowError(f"no answer from {landing}{ROLLOUT} ({type(error).__name__}: {reason})") from None
    try:
        with response:
            deadline = time.monotonic() + TIMEOUT
            chunks, size = [], 0
            while chunk := response.read1(1024) if hasattr(response, "read1") else response.read(1024):
                size += len(chunk)
                if size > MAX_BYTES or time.monotonic() > deadline:
                    raise RowError(f"{landing}{ROLLOUT}: an answer longer than {MAX_BYTES} bytes or slower than "
                                   f"{TIMEOUT} s")
                chunks.append(chunk)
            status = response.status if hasattr(response, "status") else response.code
    except RowError:
        raise
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise RowError(f"no whole answer from {landing}{ROLLOUT} ({type(error).__name__})") from None
    try:
        return status, json.loads(b"".join(chunks).decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return status, None


def _percent(answer: object, release: str) -> int | None:
    """The percent of a well-formed answer about this release, else None."""

    if (isinstance(answer, dict) and type(answer.get("schema")) is int and answer["schema"] == 1
            and answer.get("release") == release and type(answer.get("percent")) is int
            and 0 <= answer["percent"] <= 100):
        return answer["percent"]
    return None


def _get(landing: str, release: str) -> int:
    status, answer = _request(landing, "GET", f"{ROLLOUT}?release={urllib.parse.quote(release, safe='')}")
    percent = _percent(answer, release)
    if status != 200 or percent is None:
        raise RowError(f"the site does not say at how many percent {release} is open (HTTP {status})")
    return percent


def _stopped(release: str) -> RowError:
    return RowError(f"{release} was stopped at 0% on /quan-tri. A stopped handover is fixed under a new number, whose "
                    f"HANDOVER_RELEASE is that number (design 4.5); nothing of {release} goes out")


def ensure_row(release: str, token_file: Path, landing: str = LANDING, *, released: bool = False,
               sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> None:
    """Returns when computers may be sent this release's packages; RowError(text) else.

    Not released (caramos-ota of it was never on the main PPA): the row is made at 5%, or is there at 5% from an earlier
    run; then GET must say 5 within WAIT seconds. 0 (stopped) and any other number (open to more than 5% already) stop
    it. Released: no row is made, GET only, 0 stops it, any other number lets it go."""

    if not RELEASE.fullmatch(release) or "~" in release:
        raise RowError(f"{release!r} is no release number of the main PPA")
    if landing != LANDING and not LOCAL_LANDING.fullmatch(landing):
        raise RowError(f"{landing!r} is not the CaramOS site")
    token = read_token(Path(token_file))
    if released:
        percent = _get(landing, release)
        if percent == 0:
            raise _stopped(release)
        print(f"{release} is out already, open to {percent}% of the computers ({landing}): no row is made")
        return
    status, answer = _request(landing, "POST", ROLLOUT, token, {"schema": 1, "release": release, "percent": PERCENT})
    percent = _percent(answer, release)
    if status == 401:
        raise RowError(f"the site refused the token in {token_file} (HTTP 401): it is not the one of its deployment")
    if status not in (201, 409) or percent is None:
        raise RowError(f"the site did not make the 5% row of {release} (HTTP {status}, an answer outside the "
                       f"contract)")
    if status == 201 and percent != PERCENT:
        raise RowError(f"the site made the row of {release} at {percent}%, not at {PERCENT}%")
    if status == 409:
        if percent == 0:
            raise _stopped(release)
        if percent != PERCENT:
            raise RowError(f"{release} is open to {percent}% of the computers already, not {PERCENT}%: a handover "
                           f"goes to {PERCENT}% first. Nothing of it goes out while its row says {percent}%")
        print(f"the row of {release} is there at {PERCENT}% already ({landing})")
        return
    print(f"the row of {release} was made at {PERCENT}% ({landing}/quan-tri, \"lệnh tải lên\")")
    end, last = clock() + WAIT, ""
    while True:
        try:
            now = _get(landing, release)
        except RowError as error:
            now, last = None, str(error)
        if now == PERCENT:
            return
        if now is not None:
            last = f"it says {now}%"
        if clock() >= end:
            raise RowError(f"the row of {release} was made, but after {WAIT} s the site does not give {PERCENT}% "
                           f"yet ({last}). Run the same command again")
        sleep(POLL)
