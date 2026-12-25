#!/usr/bin/env python3
"""What a CaramOS PPA really offers to a computer: the source, its builds and the index, not the source's status alone.

    ppa.py main|test SOURCE VERSION [SERIES]      the state of that upload; exit 0 PUBLISHED, 1 any other state,
                                                  2 no answer
    ppa.py offers main|test PACKAGE [SERIES]      the version that machines are offered now, or "nothing"; exit 0,
                                                  2 no answer

SERIES: the Ubuntu series of the machines that are asked for, noble unless it is given (caramos_ota/series.py).

On 22/12/2026 xfce4-caramos-plugin 2.20.0 was "Published" as a source at 13:57 UTC, while its only build was still
"Needs building" hours later and machines were offered 2.0.0. "Published" here means what design 4.9 and TC-REL-02 say:
a machine can install it. The source is Published, every build succeeded, and the PPA's `Packages` offers every binary
at that version and no binary of this source at another one.

Only anonymous, read-only GETs to Launchpad (api.launchpad.net, launchpad.net, launchpadlibrarian.net,
ppa.launchpadcontent.net), https only, also after a redirect. The answers are untrusted: sizes, types, names, versions
and links are checked, and an answer that does not fit is `PpaError`, never a state: no answer is never "not there".

Other programs of tools/release import this module after putting their own folder first in sys.path (`python3 -I`
leaves it out). The tests replace `fetch` by recorded answers (tests/test_ppa.py). Standard library only.
"""

from __future__ import annotations

import enum
import http.client
import importlib.util
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

MAIN = "caram-os"
TEST = "caram-os-test"
TARGET = {MAIN: "ppa:vietnamlinuxfamily/caram-os", TEST: "ppa:vietnamlinuxfamily/caram-os-test"}
ON_COMMAND_LINE = {"main": MAIN, "test": TEST}

API = "https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu/"
WEB = "https://launchpad.net/~vietnamlinuxfamily/+archive/ubuntu/"
INDEX = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/{ppa}/ubuntu/dists/{suite}/main/binary-amd64/Packages.gz"
HOSTS = frozenset({"api.launchpad.net", "launchpad.net", "launchpadlibrarian.net", "ppa.launchpadcontent.net"})
USER_AGENT = "caramos-release-ppa/1"
TIMEOUT = 30  # seconds for one request, the whole answer included
MAX_BYTES = 20 * 1024 * 1024
TRIES = 2
PAUSE = 5  # seconds between the two tries
MAX_REDIRECTS = 5
PAGE_SIZE = 300  # Launchpad's largest; every page is read anyway
MAX_PAGES = 50  # far more than any source of these PPAs will have; an endless chain of pages is no answer
ARCHITECTURES = ("amd64", "all")

LIVE = ("Published", "Pending")  # in this order: a Published entry of a version wins over a Pending one
GONE = ("Superseded", "Deleted", "Obsolete")
BUILT = "Successfully built"
BUILD_FAILED = frozenset({"Failed to build", "Failed to upload", "Chroot problem", "Cancelled build"})
COMMIT_LINE = re.compile(r"^[ \t]*\*[ \t]+Commit:[ \t]*(.*?)[ \t]*$", re.MULTILINE)
COMMIT = re.compile(r"[0-9a-f]{40}")
SERIES_LINK = re.compile(r"https://api\.launchpad\.net/1\.0/ubuntu/[a-z]+")
SOURCE_FIELD = re.compile(r"([^ ()]+)(?: \(([^ ()]+)\))?")


class PpaError(Exception):
    """No usable answer. Callers print it and exit 2: no answer never means "not there"."""


class NotFound(PpaError):
    """The server answered that it has no such file (HTTP 404)."""


Fetch = Callable[[str], bytes]


class Entry(NamedTuple):
    version: str
    status: str
    link: str  # the entry on api.launchpad.net (…/+sourcepub/<n>)
    series: str = ""  # the Ubuntu series it is for; "" when Launchpad did not say


State = enum.Enum("State", "ABSENT WAITING FAILED PUBLISHED")


# ---- What ppa-packages.py already has --------------------------------------------------------------------------

def _load_list_tool():
    path = Path(__file__).resolve().parents[2] / "packages/caramos-ota/tools/ppa-packages.py"
    spec = importlib.util.spec_from_file_location("caramos_ppa_packages_tool", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_list_tool = _load_list_tool()
unpack = _list_tool.unpack
compare_versions = _list_tool.compare_versions
valid_name = _list_tool.rp.valid_name
valid_version = _list_tool.rp.valid_version
Series = _list_tool.Series
OLDEST: Series = _list_tool.OLDEST
BY_UBUNTU = _list_tool.series_table.BY_UBUNTU
is_first, may_have_nothing_yet = _list_tool.series_table.is_first, _list_tool.series_table.may_have_nothing_yet


# ---- The network -----------------------------------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None  # a 3xx stays an answer of its own: fetch decides where to go


def _headers(url: str) -> dict[str, str]:
    """Launchpad's API stands behind two caches that keep an answer for half an hour: a package was Published and Pending
    in turn (24/12/2026). no-cache gets the state of now. The index is read without it: it is at most 270 seconds old,
    and SETTLE in release.py waits for that."""

    headers = {"User-Agent": USER_AGENT}
    if urllib.parse.urlsplit(url).hostname != urllib.parse.urlsplit(INDEX).hostname:
        headers["Cache-Control"] = "no-cache"
    return headers


def _open_once(url: str) -> tuple[int, str | None, bytes]:
    """One GET: (status, Location, body). Network trouble is an OSError or http.client.HTTPException."""

    request = urllib.request.Request(url, headers=_headers(url))
    deadline = time.monotonic() + TIMEOUT
    try:
        response = urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT)
    except urllib.error.HTTPError as error:
        with error:
            return error.code, error.headers.get("Location"), b""
    with response:
        chunks, size = [], 0
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError(f"no whole answer in {TIMEOUT} seconds")
            chunk = response.read1(64 * 1024)  # what has come; read() would wait until there are 64 KiB
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_BYTES:
                raise PpaError(f"{url}: the answer is larger than {MAX_BYTES} bytes")
            chunks.append(chunk)
        return response.status, response.headers.get("Location"), b"".join(chunks)


def _check_address(url: object) -> str:
    if not isinstance(url, str):
        raise PpaError(f"not an address: {url!r}")
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError as error:
        raise PpaError(f"not an address: {url!r}") from error
    if parts.scheme != "https" or parts.hostname not in HOSTS or port is not None or "@" in parts.netloc:
        raise PpaError(f"{url}: only https to Launchpad is asked")
    return url


def fetch(url: str, *, open_once: Callable[[str], tuple[int, str | None, bytes]] = _open_once,
          sleep: Callable[[float], None] = time.sleep) -> bytes:
    """The body of a 200 answer. Two tries for network trouble and 5xx; redirects only within Launchpad."""

    first = url
    for attempt in range(TRIES):
        url, problem = first, ""
        try:
            for _ in range(MAX_REDIRECTS + 1):
                status, location, body = open_once(_check_address(url))
                if status in (301, 302, 303, 307, 308):
                    url = urllib.parse.urljoin(url, location) if isinstance(location, str) else location
                    continue
                if status == 200:
                    return body
                if status == 404:
                    raise NotFound(f"{url}: HTTP {status}")
                if status < 500 and status != 429:
                    raise PpaError(f"{url}: HTTP {status}")
                problem = f"HTTP {status}"
                break
            else:
                raise PpaError(f"{first}: more than {MAX_REDIRECTS} redirects")
        except (OSError, http.client.HTTPException, ValueError) as error:
            problem = f"{type(error).__name__}: {error}"
        if attempt + 1 < TRIES:
            sleep(PAUSE)
    raise PpaError(f"{url}: no answer after {TRIES} tries ({problem})")


# ---- Launchpad's API -------------------------------------------------------------------------------------------

def _archive(ppa: str) -> str:
    if ppa not in TARGET:
        raise ValueError(f"not a CaramOS PPA: {ppa!r}")
    return API + ppa


def _json(get: Fetch, url: str) -> object:
    try:
        return json.loads(get(url).decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise PpaError(f"{url}: the answer is not JSON ({error})") from error


def _collection(get: Fetch, url: str, inside: str) -> list[dict]:
    """Every entry of every page. Page links must stay inside `inside`, every page is read once."""

    entries: list[dict] = []
    seen: set[str] = set()
    total: int | None = None
    for _ in range(MAX_PAGES):
        seen.add(url)
        page = _json(get, url)
        if not isinstance(page, dict) or not isinstance(page.get("entries"), list):
            raise PpaError(f"{url}: the answer is not a page of entries")
        for entry in page["entries"]:
            if not isinstance(entry, dict):
                raise PpaError(f"{url}: an entry is not an object: {entry!r}")
            entries.append(entry)
        if "total_size" in page:
            if type(page["total_size"]) is not int:
                raise PpaError(f"{url}: total_size is not a number: {page['total_size']!r}")
            total = page["total_size"]
        next_link = page.get("next_collection_link")
        if next_link is None:
            if total is not None and total != len(entries):
                raise PpaError(f"{url}: {len(entries)} entries read, Launchpad counts {total}")
            return entries
        if not isinstance(next_link, str) or not next_link.startswith(inside + "?"):
            raise PpaError(f"{url}: the next page is somewhere else: {next_link!r}")
        if next_link in seen:
            raise PpaError(f"{url}: the next page was read already: {next_link}")
        url = next_link
    raise PpaError(f"{url}: more than {MAX_PAGES} pages")


def _check_source(source: str, version: str | None = None) -> None:
    if not valid_name(source):
        raise ValueError(f"not a package name: {source!r}")
    if version is not None and not valid_version(version):
        raise ValueError(f"not a version: {version!r}")


def _sources_url(ppa: str, source: str) -> str:
    _check_source(source)
    return (f"{_archive(ppa)}?ws.op=getPublishedSources&source_name={urllib.parse.quote(source, safe='')}"
            f"&exact_match=true&ws.size={PAGE_SIZE}")


def published_at(ppa: str, source: str, version: str, get: Fetch = fetch) -> datetime | None:
    """When Launchpad published the entry that stands for this version; None when it gives no date, or has no entry."""

    entry = _entry_of(sources(ppa, source, get), version)
    url = _sources_url(ppa, source)
    for raw in _collection(get, url, _archive(ppa)) if entry else ():
        if raw.get("self_link") == entry.link and raw.get("date_published") is not None:
            try:
                date = datetime.fromisoformat(raw["date_published"])
            except (TypeError, ValueError) as error:
                raise PpaError(f"{url}: not a date: {raw['date_published']!r}") from error
            if date.tzinfo is None:
                raise PpaError(f"{url}: a date without a time zone: {raw['date_published']!r}")
            return date
    return None


def sources(ppa: str, source: str, get: Fetch = fetch) -> list[Entry]:
    """Every entry of `source` on that PPA, whatever its status, in Launchpad's order (newest first)."""

    archive = _archive(ppa)
    url = _sources_url(ppa, source)
    link = re.compile(re.escape(archive) + r"/\+sourcepub/[0-9]+")
    result = []
    for entry in _collection(get, url, archive):
        version, status, self_link = (entry.get(key) for key in ("source_package_version", "status", "self_link"))
        if entry.get("source_package_name") != source:
            raise PpaError(f"{url}: an entry of another source: {entry.get('source_package_name')!r}")
        if not valid_version(version):
            raise PpaError(f"{url}: an entry with the version {version!r}")
        if status not in LIVE + GONE:
            raise PpaError(f"{url}: an entry with the status {status!r}")
        if not isinstance(self_link, str) or not link.fullmatch(self_link):
            raise PpaError(f"{url}: an entry that is not on this PPA: {self_link!r}")
        series = entry.get("distro_series_link")
        if series is not None and not (isinstance(series, str) and SERIES_LINK.fullmatch(series)):
            raise PpaError(f"{url}: an entry for the series {series!r}")
        result.append(Entry(version, status, self_link, series.rpartition("/")[2] if series else ""))
    return result


def _builds(ppa: str, entry: Entry, get: Fetch) -> list[tuple[str, str, str]]:
    """(architecture, state, web page) of every build of that entry."""

    url = f"{entry.link}?ws.op=getBuilds"
    result = []
    for build in _collection(get, url, entry.link):
        arch, state, page = (build.get(key) for key in ("arch_tag", "buildstate", "web_link"))
        if not isinstance(arch, str) or not isinstance(state, str):
            raise PpaError(f"{url}: a build without an architecture or a state: {build!r}")
        if not isinstance(page, str) or not re.fullmatch(re.escape(WEB + ppa) + r"/\+build/[0-9]+", page):
            raise PpaError(f"{url}: a build whose page is not on this PPA: {page!r}")
        result.append((arch, state, page))
    return result


# ---- The index -------------------------------------------------------------------------------------------------

def index_url(ppa: str, series: Series = OLDEST) -> str:
    _archive(ppa)
    return INDEX.format(ppa=ppa, suite=series.ppa_suite)


def index(ppa: str, get: Fetch = fetch, series: Series = OLDEST) -> dict[str, tuple[str, str]]:
    """binary -> (version, source) of amd64 and all binaries in the PPA's Packages.gz for that series; the newest of a
    name. Nothing when Launchpad has no such file for a newer series: it makes one with the first package of it."""

    url = index_url(ppa, series)
    try:
        raw = get(url)
    except NotFound:
        if may_have_nothing_yet(series):
            return {}
        raise
    try:
        text = unpack(raw).decode("utf-8")
    except _list_tool.ToolError as error:
        raise PpaError(f"{url}: {error}") from error
    except UnicodeDecodeError as error:
        raise PpaError(f"{url}: the index is not text ({error})") from error
    offered: dict[str, tuple[str, str]] = {}
    for block in re.split(r"\n[ \t]*\n", text):
        fields: dict[str, str] = {}
        for line in block.splitlines():
            if not line.strip() or line[:1] in (" ", "\t"):
                continue
            key, separator, value = line.partition(":")
            if not separator or not re.fullmatch(r"[A-Za-z0-9-]+", key):
                raise PpaError(f"{url}: the index has a line that is not a field: {line[:80]!r}")
            fields.setdefault(key, value.strip())
        if not fields:
            continue
        name, version = fields.get("Package"), fields.get("Version")
        if not valid_name(name) or not valid_version(version):
            raise PpaError(f"{url}: a stanza with the package {name!r} and the version {version!r}")
        source = fields.get("Source", name)
        match = SOURCE_FIELD.fullmatch(source)
        if not match or not valid_name(match.group(1)) or (match.group(2) and not valid_version(match.group(2))):
            raise PpaError(f"{url}: {name} has the source {source!r}")
        if fields.get("Architecture") not in ARCHITECTURES:
            continue
        if name not in offered or compare_versions(version, offered[name][0]) > 0:
            offered[name] = (version, match.group(1))
    return offered


# ---- The state of one upload -----------------------------------------------------------------------------------

def _entry_of(entries: list[Entry], version: str) -> Entry | None:
    """The entry that stands for this version: Published, else Pending, else one taken off."""

    mine = [entry for entry in entries if entry.version == version]
    for status in LIVE + GONE:
        for entry in mine:
            if entry.status == status:
                return entry
    return None


def look(ppa: str, source: str, version: str, binaries: frozenset[str], get: Fetch = fetch,
         series: Series = OLDEST) -> tuple[State, str]:
    """The state of `source` `version` on that PPA for machines of `series`, and what it waits for.

    `binaries` are the names a machine must be offered at `version`. Empty (the command line knows no names): at least
    one binary of this source at `version`. In both cases no binary of this source may be offered at another version.
    """

    _check_source(source, version)
    for name in binaries:
        _check_source(name)
    _archive(ppa)
    where = TARGET[ppa]
    entry = _entry_of(sources(ppa, source, get), version)
    if entry is None:
        return State.ABSENT, f"{source} {version} is not on {where}"
    if entry.status in GONE:
        return State.FAILED, f"{source} {version} is {entry.status}: taken off this PPA: this number is used up"
    if entry.series not in ("", series.ubuntu):
        return State.FAILED, (f"{source} {version} was sent for {entry.series}, not for {series.ubuntu}: a PPA takes a "
                              "number once, whatever its series")
    builds = _builds(ppa, entry, get)
    for arch, state, page in builds:
        if state in BUILD_FAILED:
            return State.FAILED, f"the {arch} build of {source} {version}: {state}, {page}"
    if entry.status != "Published":
        return State.WAITING, f"{source} {version} is {entry.status} on {where}, not Published yet"
    if not builds:
        return State.WAITING, f"{source} {version} has no build yet"
    for arch, state, page in builds:
        if state != BUILT:
            return State.WAITING, f"the {arch} build of {source} {version}: {state}, {page}"
    offered = index(ppa, get, series)
    for name in sorted(binaries):
        if name not in offered:
            return State.WAITING, f"the index of {where} does not offer {name} yet"
        if offered[name][0] != version:
            return State.WAITING, f"the index of {where} offers {name} {offered[name][0]}, not {version} yet"
    for name, (number, of) in sorted(offered.items()):
        if of == source and number != version:
            return State.WAITING, f"the index of {where} still offers {name} {number} of {source}, not {version}"
    if not binaries and not any(of == source for _, of in offered.values()):
        return State.WAITING, f"the index of {where} offers no binary of {source} {version} yet"
    return State.PUBLISHED, f"{source} {version}: built, and machines are offered it on {where}"


def tested_commit(ppa: str, source: str, version: str, get: Fetch = fetch) -> str | None:
    """The commit of the line `* Commit: <40 hex digits>` in the .changes of that upload; None without such a line."""

    _check_source(source, version)
    entry = _entry_of(sources(ppa, source, get), version)
    if entry is None:
        raise PpaError(f"{source} {version} is not on {TARGET[ppa]}: there is no .changes file to read")
    url = f"{entry.link}?ws.op=changesFileUrl"
    changes_url = _json(get, url)
    if not isinstance(changes_url, str):
        raise PpaError(f"{url}: no address of the .changes file: {changes_url!r}")
    _check_address(changes_url)
    try:
        text = get(changes_url).decode("utf-8")
    except UnicodeDecodeError as error:
        raise PpaError(f"{changes_url}: not text ({error})") from error
    head = dict(re.findall(r"^(Source|Version): *(\S+) *$", text, re.MULTILINE))
    if head.get("Source") != source or head.get("Version") != version:
        raise PpaError(f"{changes_url}: not the .changes of {source} {version} ({head})")
    lines = COMMIT_LINE.findall(text)
    if len(lines) > 1:
        raise PpaError(f"{changes_url}: {len(lines)} lines '* Commit:'")
    if not lines:
        return None
    if not COMMIT.fullmatch(lines[0]):
        raise PpaError(f"{changes_url}: '* Commit: {lines[0][:60]}' is not a commit")
    return lines[0]


# ---- The command line ------------------------------------------------------------------------------------------

USAGE = "usage: ppa.py main|test SOURCE VERSION [SERIES] | ppa.py offers main|test PACKAGE [SERIES]"


def main(argv: list[str] | None = None, get: Fetch = fetch) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    series = BY_UBUNTU[args.pop()] if len(args) == 4 and args[-1] in BY_UBUNTU else OLDEST
    try:
        if len(args) == 3 and args[0] == "offers" and args[1] in ON_COMMAND_LINE:
            ppa, package = ON_COMMAND_LINE[args[1]], args[2]
            _check_source(package)
            offered = index(ppa, get, series).get(package)
            print(offered[0] if offered else "nothing")
            return 0
        if len(args) == 3 and args[0] in ON_COMMAND_LINE:
            state, text = look(ON_COMMAND_LINE[args[0]], args[1], args[2], frozenset(), get, series)
            print(f"{state.name}: {text}")
            return 0 if state is State.PUBLISHED else 1
        print(USAGE, file=sys.stderr)
        return 2
    except ValueError as error:
        print(f"ppa.py: {error}\n{USAGE}", file=sys.stderr)
        return 2
    except PpaError as error:
        word = args[1] if args[0] == "offers" else args[0]
        print(f"ppa.py: no answer from {TARGET[ON_COMMAND_LINE[word]]}: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # never exit 1 ("another state") because the program itself broke
        print(f"ppa.py: unexpected {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
