"""A made-up CaramOS site for tests: it gives the rollout percentage of a release as the real one must ("HTTP contract
with the landing" in docs/caramos-1.7-packages/plan-phase-4a-engine.md), or in one of the ways a site breaks, and keeps
the reports of the daily count. It listens on 127.0.0.1 only.

In a test:
    with FakeLanding({"1.7.0.2": 5}) as landing:
        ...                    # CARAMOS_OTA_ROLLOUT_URL=landing.rollout_url, CARAMOS_OTA_STATS_URL=landing.stats_url
        landing.rows["1.7.0.2"] = 25
        landing.mode = "error"

The offer of CaramOS 2 (CARAMOS_OTA_OFFER_URL=landing.offer_url) is closed until a test sets `landing.offer`, such as
{"look": True, "volunteers": False, "percent": 5}. The modes hold for it too, and "unavailable" (503) and "broken" (half
of the JSON) besides; on a test VM it is "offer" in rows.json.

The upload command of a handover release makes the 5% row with a POST (tools/release/rollout_row.py, the contract of
plan-phase-4a-release.md Task 5): set `landing.token`; `landing.created` lists the releases whose row it made, and
`landing.lag` is how many GETs after that still miss the new row. The mode holds for the POST as for the GET.

On a test VM (qa-rollout-sim and qa-report-sniff of qa.md), as a program of one file:
    python3 -I fake_landing.py --port 8017 --rows rows.json --log reports.jsonl
rows.json is {"mode": "ok", "rows": {"1.7.0~test5": 5}}. It is read again at each request, so a test changes the
percentage by changing the file; while it cannot be read, the site answers 500. Each report is one line of the log.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import parse_qs, urlsplit

ROLLOUT = "/api/rollout"
ACTIVE = "/api/active"
OFFER = "/api/upgrade-offer"
NO_OFFER = {"look": False, "volunteers": False, "percent": 0}     # the site without a row, or with a closed one
MOVED = "/moved"             # where the mode "redirect" sends: a client that follows it gets a good answer there
RELEASE = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3}){1,3}(~test[0-9]{1,4})?")
ERROR_PAGE = b"<!DOCTYPE html>\n<html><body><h1>Something went wrong</h1></body></html>\n"

# How the site answers about a release. The reports of the daily count are taken in every mode, so that a test sees
# what a computer reports while it cannot get an answer.
MODES = (
    "ok",
    "html",             # 200 with an error page
    "error",            # 500
    "not-found",        # 404 with a page: a site without the address
    "missing",          # JSON without the percentage
    "wrong-type",       # "percent": "5"
    "other-release",    # the answer for another release
    "redirect",
    "big",              # 5 MB
    "slow",             # a byte every 2 seconds
    "silent",           # takes the request and never answers
    "unavailable",      # 503: the site without its database
    "broken",           # half of the JSON
)
UPLOAD_PERCENT = 5    # the only row a POST may make
BIG_BYTES = 5 * 1000 * 1000
SLOW_SECONDS = 2


@contextlib.contextmanager
def no_proxy() -> Iterator[None]:
    """Requests to 127.0.0.1 go there, whatever proxy the environment names: a computer that builds packages may have
    one. urllib reads the variable at each request."""

    before = os.environ.get("no_proxy")
    given = before or os.environ.get("NO_PROXY")
    os.environ["no_proxy"] = f"{given},127.0.0.1" if given else "127.0.0.1"
    try:
        yield
    finally:
        if before is None:
            os.environ.pop("no_proxy", None)
        else:
            os.environ["no_proxy"] = before


class Request(NamedTuple):
    """A request as it arrived; the names of the headers in lower case."""

    path: str
    headers: dict[str, str]


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, landing: Any) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.landing = landing
        self.closing = threading.Event()

    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exc_info()[1], ConnectionError):    # a client that gave up is what some modes are for
            super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def do_GET(self) -> None:    # noqa: N802 - http.server's name
        self._note()
        address = urlsplit(self.path)
        if address.path not in (ROLLOUT, MOVED, OFFER):
            return self._send(404, ERROR_PAGE, "text/html")
        release = parse_qs(address.query).get("release", [""])[0]
        to = parse_qs(address.query).get("to", [""])[0]
        mode, rows = self.server.landing.now()
        offer = address.path == OFFER or address.path == MOVED and to
        if address.path == MOVED:
            mode = "ok"
        percent = rows.get(release, 100)
        good = {"schema": 1, "release": release, "percent": percent}
        if offer:
            good = {"schema": 1, "to": to, **NO_OFFER, **self.server.landing.offer}
        if mode == "silent":
            self.server.closing.wait()
        elif mode == "not-found":
            self._send(404, ERROR_PAGE, "text/html")
        elif mode == "html":
            self._send(200, ERROR_PAGE, "text/html")
        elif mode == "redirect":
            self._send(302, b"", location=f"{MOVED}?{address.query}")
        elif mode not in MODES or mode == "error":
            self._send(500, ERROR_PAGE, "text/html")
        elif mode == "unavailable":
            self._send(503, ERROR_PAGE, "text/html")
        elif mode == "broken":
            self._send(200, json.dumps(good).encode("utf-8")[:20])
        elif offer and to != "2" or not offer and not RELEASE.fullmatch(release):
            self._send(400, b'{"error": "release"}')
        elif mode == "missing":
            self._json({name: value for name, value in good.items() if name != "percent"})
        elif mode == "wrong-type":
            self._json({**good, "percent": str(good["percent"])})
        elif mode == "other-release":
            self._json({**good, "to": "3"} if offer else
                       {**good, "release": "1.0.1" if release != "1.0.1" else "1.0.2"})
        elif mode == "big":
            self._json({**good, "note": "x" * BIG_BYTES})
        else:
            self._json(good, slowly=mode == "slow")

    def do_POST(self) -> None:    # noqa: N802 - http.server's name
        self._note()
        data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if urlsplit(self.path).path == ROLLOUT and hasattr(self.server.landing, "create"):
            return self._create(data)
        if urlsplit(self.path).path != ACTIVE:
            return self._send(404, ERROR_PAGE, "text/html")
        try:
            report = json.loads(data)
        except ValueError:
            return self._send(400, b"")
        self.server.landing.report(report)
        self._send(204, b"")

    def _create(self, data: bytes) -> None:
        """POST /api/rollout as server/rollout.js of the landing answers it: the token first, then the body."""

        mode, _ = self.server.landing.now()
        if mode == "silent":
            self.server.closing.wait()
        elif mode == "not-found":
            self._send(404, ERROR_PAGE, "text/html")
        elif mode == "html":
            self._send(200, ERROR_PAGE, "text/html")
        elif mode == "redirect":
            self._send(307, b"", location=MOVED)
        elif mode == "ok":
            status, answer = self.server.landing.create(self.headers.get("Authorization", ""), data)
            self._send(status, json.dumps(answer).encode("utf-8"))
        else:
            self._send(500, ERROR_PAGE, "text/html")

    def _note(self) -> None:
        self.server.landing.note(
            Request(self.path, {name.lower(): value for name, value in self.headers.items()}))

    def _json(self, answer: dict, slowly: bool = False) -> None:
        self._send(200, json.dumps(answer).encode("utf-8"), slowly=slowly)

    def _send(self, status: int, body: bytes, kind: str = "application/json", *, location: str = "",
              slowly: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        if location:
            self.send_header("Location", location)
        self.end_headers()
        if not slowly:
            self.wfile.write(body)
            return
        for byte in body:
            if self.server.closing.wait(SLOW_SECONDS):
                return
            self.wfile.write(bytes((byte,)))
            self.wfile.flush()

    def log_message(self, *_args: Any) -> None:
        pass


class FakeLanding:
    """The site in a test: `rows` and `mode` may change at any time, `requests` and `reports` are what it got."""

    def __init__(self, rows: dict[str, int] | None = None, mode: str = "ok") -> None:
        self.rows = dict(rows or {})
        self.mode = mode
        self.offer: dict[str, Any] = {}
        self.requests: list[Request] = []
        self.reports: list[Any] = []
        self.token: str | None = None      # the one POST /api/rollout takes; None: every POST is 401
        self.created: list[str] = []       # the releases whose row a POST made, in order
        self.lag = 0                       # GETs after a POST that still miss the new row
        self._late: dict[str, int] = {}
        self._lock = threading.Lock()

    def now(self) -> tuple[str, dict[str, int]]:
        return self.mode, self.rows

    def note(self, request: Request) -> None:
        self.requests.append(request)
        address = urlsplit(request.path)
        release = parse_qs(address.query).get("release", [""])[0]
        with self._lock:
            if address.path == ROLLOUT and release in self._late:
                if self._late[release] == 0:
                    self.rows[release] = UPLOAD_PERCENT
                    del self._late[release]
                else:
                    self._late[release] -= 1

    def create(self, authorization: str, data: bytes) -> tuple[int, dict]:
        """(status, answer) of a POST /api/rollout."""

        if not self.token or authorization != f"Bearer {self.token}":
            return 401, {"error": "unauthorized"}
        try:
            value = json.loads(data)
        except ValueError:
            return 400, {"error": "bad json"}
        if (not isinstance(value, dict) or sorted(value) != ["percent", "release", "schema"] or value["schema"] != 1
                or not isinstance(value["release"], str) or not RELEASE.fullmatch(value["release"])
                or type(value["percent"]) is not int or value["percent"] != UPLOAD_PERCENT):
            return 400, {"error": "bad request"}
        release = value["release"]
        with self._lock:
            if release in self.rows or release in self._late:
                return 409, {"schema": 1, "release": release, "percent": self.rows.get(release, UPLOAD_PERCENT)}
            self.created.append(release)
            if self.lag:
                self._late[release] = self.lag
            else:
                self.rows[release] = UPLOAD_PERCENT
        return 201, {"schema": 1, "release": release, "percent": UPLOAD_PERCENT}

    def report(self, report: Any) -> None:
        self.reports.append(report)

    def __enter__(self) -> FakeLanding:
        self._direct = no_proxy()
        self._direct.__enter__()
        self._server = _Server(0, self)
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self.rollout_url = self.url + ROLLOUT
        self.stats_url = self.url + ACTIVE
        self.offer_url = self.url + OFFER
        self._thread = threading.Thread(target=self._server.serve_forever, args=(0.02,), daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self._server.closing.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()
        self._direct.__exit__(None, None, None)


class LandingOfFiles:
    """The site on a test VM: the mode and the rows are read from a file at each request, the reports go to a log. The
    requests themselves are only printed (to the journal, when it runs as a service)."""

    def __init__(self, rows_file: Path, log_file: Path) -> None:
        self.rows_file = rows_file
        self.log_file = log_file

    @property
    def offer(self) -> dict[str, Any]:
        try:
            offer = json.loads(self.rows_file.read_text(encoding="utf-8")).get("offer", {})
        except (OSError, ValueError, AttributeError):
            return {}
        return offer if isinstance(offer, dict) else {}

    def now(self) -> tuple[str, dict[str, int]]:
        try:
            data = json.loads(self.rows_file.read_text(encoding="utf-8"))
            mode, rows = data.get("mode", "ok"), data.get("rows", {})
        except (OSError, ValueError, AttributeError):
            return "error", {}
        return (mode, rows) if isinstance(rows, dict) else ("error", {})

    def note(self, request: Request) -> None:
        print(request.path, json.dumps(request.headers), flush=True)

    def report(self, report: Any) -> None:
        with self.log_file.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(report, ensure_ascii=False) + "\n")


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="A made-up CaramOS site for a test VM, on 127.0.0.1 only.")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--rows", type=Path, required=True, metavar="FILE", help='{"mode": "ok", "rows": {...}, "offer": {...}}')
    parser.add_argument("--log", type=Path, required=True, metavar="FILE", help="each report is added as one line")
    options = parser.parse_args(arguments)
    server = _Server(options.port, LandingOfFiles(options.rows, options.log))
    print(f"http://127.0.0.1:{server.server_address[1]}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
