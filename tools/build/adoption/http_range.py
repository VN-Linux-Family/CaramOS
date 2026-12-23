#!/usr/bin/env python3
"""http_range: parts of one file on a web server, and never anything else in their place (README.md here, "Reading an
ISO on a server").

find() follows an address to the file once: where it lies, its size, and the marks (ETag, Last-Modified) by which it is
known again. read() asks that place for a part, and takes an answer only when it says that it is this part of this file.
In the container of range/ the program below stands between nbdkit and the server, so that every read goes through
read():

  http_range.py FILE.json FOLDER    serve the file on the socket FOLDER/socket until stopped

FILE.json is what find() returned. FOLDER/reads gets the number of bytes of each part that was handed on, FOLDER/reason
why a part was given up. Standard library only, and nothing from a server is run or written anywhere.
"""

from __future__ import annotations

import contextlib
import email.utils
import http.client
import http.server
import json
import os
import re
import socket
import socketserver
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))  # python3 -I leaves the script's own directory out of sys.path

from adoption.seed_pack import SeedError  # noqa: E402

ANSWER_SECONDS = 60  # for one whole answer, a part of 128 KiB mostly
PAUSE = 5  # before a part is asked for again
MOST_WAIT = 240  # the most of what a busy server asks for instead, with Retry-After
READ_SECONDS = 300  # after that long, a part that never came right is given up
MOST_REDIRECTS = 10
CONNECTIONS = {"https": http.client.HTTPSConnection, "http": http.client.HTTPConnection}


class BadAnswer(SeedError):
    """No answer, or not the part that was asked for. The next one may be right, after `wait` seconds when the server
    named a time."""

    wait: float = 0


class Changed(SeedError):
    """The server has another file at this address now."""


class File(NamedTuple):
    address: str  # after the redirects
    size: int
    etag: str  # "" when the server names none; never both
    modified: str


def _connect(address: str) -> http.client.HTTPConnection:
    try:
        parts = urllib.parse.urlsplit(address)
        return CONNECTIONS[parts.scheme](parts.hostname or "", parts.port, timeout=ANSWER_SECONDS)
    except (KeyError, ValueError, http.client.HTTPException) as error:
        raise SeedError(f"{address}: no address of a web server") from error


def _cut(waiting: socket.socket, late: threading.Event) -> None:
    late.set()
    with contextlib.suppress(OSError):
        socket.socket.shutdown(waiting, socket.SHUT_RDWR)  # wakes the read that waits for it


def _ask(connection: http.client.HTTPConnection, address: str, first: int, last: int) -> tuple[
        int, http.client.HTTPMessage, bytes]:
    """One request for the bytes first to last: the status, the headers, and what came with a 206, at most one byte
    more than was asked for. The time limit is for all of it, so an answer that trickles ends too."""
    late = threading.Event()
    parts = urllib.parse.urlsplit(address)
    clock = None
    try:
        if connection.sock is None:
            connection.connect()
        # The socket itself: with "Connection: close" the connection forgets it before the answer is read.
        clock = threading.Timer(ANSWER_SECONDS, _cut, [connection.sock, late])
        clock.daemon = True
        clock.start()
        connection.request("GET", urllib.parse.urlunsplit(("", "", parts.path or "/", parts.query, "")), headers={
            "Range": f"bytes={first}-{last}", "User-Agent": "iso-seed/1", "Accept-Encoding": "identity"})
        answer = connection.getresponse()
        data = answer.read(last - first + 2) if answer.status == 206 else b""
        if not answer.isclosed():  # there is more, and nobody wants it
            connection.close()
        if late.is_set():
            raise BadAnswer(f"{address}: no whole answer within {ANSWER_SECONDS} s")
        return answer.status, answer.headers, data
    except (OSError, ValueError, http.client.HTTPException) as error:
        connection.close()
        if late.is_set():
            raise BadAnswer(f"{address}: no whole answer within {ANSWER_SECONDS} s") from error
        raise BadAnswer(f"{address}: {type(error).__name__}: {error}") from error
    finally:
        if clock:
            clock.cancel()


def _wait(headers: http.client.HTTPMessage) -> float:
    """The seconds that Retry-After asks for, as a number or as a date, at most MOST_WAIT; 0 when it does not."""
    says = headers.get("Retry-After", "").strip()
    try:
        seconds = float(says) if says.isdecimal() else email.utils.parsedate_to_datetime(says).timestamp() - time.time()
    except (OverflowError, TypeError, ValueError):
        return 0
    return min(max(seconds, 0), MOST_WAIT)


def _one(headers: http.client.HTTPMessage, name: str, default: str) -> str:
    """What a header says. Of two that contradict each other http.client would show the first."""
    values = headers.get_all(name, [default])
    if len(values) > 1:
        raise BadAnswer(f"the answer has more than one {name}: {', '.join(values)}")
    return values[0]


def _part(address: str, first: int, last: int, status: int, headers: http.client.HTTPMessage, data: bytes) -> File:
    """The file that an answer is from; BadAnswer unless it is the part first to last of it, whole."""
    if status != 206:
        error = BadAnswer(f"{address}: status {status} for a range of bytes, not 206")
        error.wait = _wait(headers)
        raise error
    says = _one(headers, "Content-Range", "")
    found = re.fullmatch(rf"bytes {first}-{last}/(\d+)", says)
    if not found:
        raise BadAnswer(f"{address}: asked for the bytes {first}-{last}, the answer is {says or 'no range'}")
    if (_one(headers, "Content-Encoding", "identity") != "identity"
            or _one(headers, "Transfer-Encoding", "chunked").lower() != "chunked"):
        raise BadAnswer(f"{address}: the answer is encoded")
    length = last - first + 1
    if headers.get("Content-Length", str(length)) != str(length) or len(data) != length:
        raise BadAnswer(f"{address}: asked for {length} bytes, {headers.get('Content-Length', 'some')} were announced "
                        f"and {len(data)} read")
    return File(address, int(found[1]), headers.get("ETag", ""), headers.get("Last-Modified", ""))


def find(url: str) -> File:
    """The file that an address leads to, by asking for its first byte."""
    address = url
    for _ in range(MOST_REDIRECTS + 1):
        connection = _connect(address)
        try:
            status, headers, data = _ask(connection, address, 0, 0)
        finally:
            connection.close()
        if status not in (301, 302, 303, 307, 308):
            if status == 200:
                raise BadAnswer(f"{url}: the server does not serve ranges, every read would bring the whole file")
            file = _part(address, 0, 0, status, headers, data)
            if not file.etag and not file.modified:
                raise BadAnswer(f"{url}: neither an ETag nor a date: another file there would not show")
            return file
        target = urllib.parse.urljoin(address, headers.get("Location", ""))
        if urllib.parse.urlsplit(address).scheme == "https" != urllib.parse.urlsplit(target).scheme:
            raise SeedError(f"{url}: leads from https to {target}")
        address = target
    raise SeedError(f"{url}: more than {MOST_REDIRECTS} redirects")


def read(file: File, first: int, last: int, connection: http.client.HTTPConnection | None = None) -> bytes:
    """The bytes first to last of the file, or BadAnswer, or Changed. No redirect is followed any more. `connection`:
    one to its server that stays open for the next read."""
    ours = connection or _connect(file.address)
    try:
        status, headers, data = _ask(ours, file.address, first, last)
        if (now := _part(file.address, first, last, status, headers, data)) != file:
            raise Changed(f"{file.address}: another file is there now: {', '.join(map(str, now[1:]))} in the place of "
                          f"{', '.join(map(str, file[1:]))}")
        return data
    except SeedError:
        ours.close()
        raise
    finally:
        if connection is None:
            ours.close()


# --- in the container -------------------------------------------------------------------------------------------------


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """The file on a socket in `folder`, for curl. Each part is read whole and checked before a byte is handed on."""

    daemon_threads = True

    def __init__(self, file: File, folder: Path) -> None:
        super().__init__(str(folder / "socket"), Handler)
        self.file, self.folder, self.lock, self.over = file, folder, threading.Lock(), False

    def part(self, first: int, last: int, connection: http.client.HTTPConnection) -> bytes | None:
        """The part, asked for again while there is hope; None when it is given up."""
        started = time.monotonic()
        while not self.over:
            reused = connection.sock is not None
            try:
                data = read(self.file, first, last, connection)
            except SeedError as error:
                wait = getattr(error, "wait", 0)
                if reused and not wait and not isinstance(error, Changed):
                    continue  # the server may only have closed the connection meanwhile: at once, on a new one
                if isinstance(error, Changed) or time.monotonic() - started > READ_SECONDS:
                    with self.lock:
                        self.over = True
                        (self.folder / "reason").write_text(f"{error}\n", encoding="utf-8")
                    return None
                time.sleep(max(PAUSE, wait))
                continue
            with self.lock, (self.folder / "reads").open("a", encoding="utf-8") as reads:
                reads.write(f"{len(data)}\n")
            return data
        return None


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Server

    def setup(self) -> None:
        super().setup()
        self.upstream = _connect(self.server.file.address)

    def finish(self) -> None:
        self.upstream.close()
        super().finish()

    def do_HEAD(self) -> None:
        self.answer(200, self.server.file.size)

    def do_GET(self) -> None:
        asked = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
        size = self.server.file.size
        if not asked or int(asked[1]) >= size or int(asked[2]) < int(asked[1]):
            self.answer(416, 0)
            return
        first, last = int(asked[1]), min(int(asked[2]), size - 1)
        data = self.server.part(first, last, self.upstream)
        if data is None:
            self.answer(502, 0)
            return
        self.answer(206, len(data), f"bytes {first}-{last}/{size}")
        self.wfile.write(data)

    def answer(self, status: int, length: int, part: str = "") -> None:
        self.send_response(status)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if part:
            self.send_header("Content-Range", part)
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


def main() -> None:
    file, folder = sys.argv[1:]
    with Server(File(**json.loads(Path(file).read_text(encoding="utf-8"))), Path(folder)) as server:
        server.serve_forever()


if __name__ == "__main__":
    os.umask(0o077)
    main()
