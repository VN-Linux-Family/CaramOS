"""ppa.py: what a PPA really offers to a computer (docs/caramos-1.7-packages/plan-phase-4a-release.md, Task 3).

Every answer of Launchpad here is written down by hand, in the shape that api.launchpad.net and ppa.launchpadcontent.net
gave on 23/12/2026 for xfce4-caramos-plugin on the main PPA (the people's links left out). No test reaches a server of others.
"""

from __future__ import annotations

import contextlib
import gzip
import io
import json
import socket
import threading
import time
import unittest
from unittest import mock

import ppa

OWNER = "https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu"
WEB = "https://launchpad.net/~vietnamlinuxfamily/+archive/ubuntu"
INDEX = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/{ppa}/ubuntu/dists/noble/main/binary-amd64/Packages.gz"
PLUGIN = "xfce4-caramos-plugin"
DESKTOP_BINARIES = frozenset({
    "caramos-branding", "caramos-desktop-cinnamon", "caramos-desktop-xfce",
    "caramos-settings-cinnamon", "caramos-settings-common", "caramos-settings-xfce",
})
SHA = "0123456789abcdef0123456789abcdef01234567"


def sources_url(source: str, archive: str = ppa.MAIN) -> str:
    return f"{OWNER}/{archive}?ws.op=getPublishedSources&source_name={source}&exact_match=true&ws.size=300"


def entry_link(number: int, archive: str = ppa.MAIN) -> str:
    return f"{OWNER}/{archive}/+sourcepub/{number}"


def source_entry(version: str, status: str, number: int, source: str = PLUGIN, archive: str = ppa.MAIN) -> dict:
    return {
        "self_link": entry_link(number, archive),
        "resource_type_link": "https://api.launchpad.net/1.0/#source_package_publishing_history",
        "display_name": f"{source} {version} in noble",
        "status": status,
        "distro_series_link": "https://api.launchpad.net/1.0/ubuntu/noble",
        "pocket": "Release",
        "source_package_name": source,
        "source_package_version": version,
    }


def build_entry(state: str, number: int, arch: str = "amd64", archive: str = ppa.MAIN) -> dict:
    return {
        "title": f"{arch} build",
        "arch_tag": arch,
        "buildstate": state,
        "web_link": f"{WEB}/{archive}/+build/{number}",
        "self_link": f"{OWNER}/{archive}/+build/{number}",
    }


def page(entries: list, next_link: str | None = None, total: int | None = None) -> bytes:
    body: dict = {"start": 0, "entries": entries}
    if total is not None:
        body["total_size"] = total
    if next_link is not None:
        body["next_collection_link"] = next_link
    return json.dumps(body).encode()


def stanza(package: str, version: str, source: str | None = None, arch: str = "amd64") -> str:
    lines = [f"Package: {package}", f"Architecture: {arch}", f"Version: {version}"]
    if source:
        lines.insert(1, f"Source: {source}")
    lines += ["Priority: optional", "Description: a package", " with a second line"]
    return "\n".join(lines) + "\n"


def packages_gz(*stanzas: str) -> bytes:
    return gzip.compress("\n".join(stanzas).encode())


class Launchpad:
    """Recorded answers by address. An address without one is a mistake of the test, not "no answer"."""

    def __init__(self, answers: dict[str, bytes | Exception]):
        self.answers = dict(answers)
        self.asked: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        if url not in self.answers:
            raise AssertionError(f"no recorded answer for {url}")
        answer = self.answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer


def plugin_world(state: str = "Successfully built", status: str = "Published", offered: str = "2.20.0") -> Launchpad:
    """The plugin case of 22/12, with the parts that a test changes."""

    return Launchpad({
        sources_url(PLUGIN): page([
            source_entry("2.20.0", status, 19246880),
            source_entry("2.0.0", "Superseded", 19045240),
            source_entry("1.1.1", "Superseded", 19044000),
        ], total=3),
        entry_link(19246880) + "?ws.op=getBuilds": page([build_entry(state, 34744325)], total=1),
        INDEX.format(ppa=ppa.MAIN): packages_gz(
            stanza("caramos-ota", "1.5.4.12-0caramos1", arch="all"),
            stanza(PLUGIN, offered),
        ),
    })


def desktop_world(offered: dict[str, str], version: str = "1.7.0-0caramos1") -> Launchpad:
    return Launchpad({
        sources_url("caramos-desktop"): page([source_entry(version, "Published", 500, "caramos-desktop")]),
        entry_link(500) + "?ws.op=getBuilds": page([build_entry("Successfully built", 600)]),
        INDEX.format(ppa=ppa.MAIN): packages_gz(*(
            stanza(name, number, "caramos-desktop", "all") for name, number in sorted(offered.items())
        )),
    })


class Constants(unittest.TestCase):
    def test_names(self):
        self.assertEqual(ppa.MAIN, "caram-os")
        self.assertEqual(ppa.TEST, "caram-os-test")
        self.assertEqual(ppa.TARGET, {
            "caram-os": "ppa:vietnamlinuxfamily/caram-os",
            "caram-os-test": "ppa:vietnamlinuxfamily/caram-os-test",
        })
        self.assertEqual([state.name for state in ppa.State], ["ABSENT", "WAITING", "FAILED", "PUBLISHED"])

    def test_another_ppa_is_refused(self):
        with self.assertRaises(ValueError):
            ppa.sources("caram-os-other", PLUGIN, Launchpad({}))


class Look(unittest.TestCase):
    def look(self, world: Launchpad, version: str = "2.20.0", binaries=frozenset({PLUGIN}), source: str = PLUGIN):
        return ppa.look(ppa.MAIN, source, version, frozenset(binaries), world)

    def test_published_source_without_a_binary_waits(self):
        # 22/12: the source Published at 13:57 UTC; at 17:39 UTC its only build still "Needs building", machines
        # offered 2.0.0.
        state, text = self.look(plugin_world(state="Needs building", offered="2.0.0"))
        self.assertIs(state, ppa.State.WAITING)
        self.assertIn("Needs building", text)
        self.assertIn(f"{WEB}/caram-os/+build/34744325", text)

    def test_pending_source_waits(self):
        state, text = self.look(plugin_world(status="Pending"))
        self.assertIs(state, ppa.State.WAITING)
        self.assertIn("Pending", text)

    def test_no_build_yet_waits(self):
        world = plugin_world()
        world.answers[entry_link(19246880) + "?ws.op=getBuilds"] = page([], total=0)
        state, text = self.look(world)
        self.assertIs(state, ppa.State.WAITING)
        self.assertIn("no build", text)

    def test_built_but_not_in_the_index_waits(self):
        state, text = self.look(plugin_world(offered="2.0.0"))
        self.assertIs(state, ppa.State.WAITING)
        self.assertIn("2.0.0", text)
        world = plugin_world()
        world.answers[INDEX.format(ppa=ppa.MAIN)] = packages_gz(stanza("caramos-ota", "1.5.4.12-0caramos1", arch="all"))
        state, text = self.look(world)
        self.assertIs(state, ppa.State.WAITING)
        self.assertIn(PLUGIN, text)

    def test_part_of_the_binaries_waits(self):
        new, old = "1.7.0-0caramos1", "1.7.0~test4-0caramos1"
        half = {name: (new if index % 2 else old) for index, name in enumerate(sorted(DESKTOP_BINARIES))}
        state, text = self.look(desktop_world(half), new, DESKTOP_BINARIES, "caramos-desktop")
        self.assertIs(state, ppa.State.WAITING)
        self.assertIn(old, text)
        some = {name: new for name in sorted(DESKTOP_BINARIES)[:4]}
        state, text = self.look(desktop_world(some), new, DESKTOP_BINARIES, "caramos-desktop")
        self.assertIs(state, ppa.State.WAITING)
        self.assertIn(sorted(DESKTOP_BINARIES)[4], text)
        # Every binary asked for is there, but the source has one more at another version.
        more = {name: new for name in DESKTOP_BINARIES} | {"caramos-desktop-old": old}
        state, text = self.look(desktop_world(more), new, DESKTOP_BINARIES, "caramos-desktop")
        self.assertIs(state, ppa.State.WAITING)
        self.assertIn("caramos-desktop-old", text)

    def test_failed_build(self):
        for failed in ("Failed to build", "Failed to upload", "Chroot problem", "Cancelled build"):
            with self.subTest(failed):
                state, text = self.look(plugin_world(state=failed, offered="2.0.0"))
                self.assertIs(state, ppa.State.FAILED)
                self.assertIn(failed, text)
                self.assertIn(f"{WEB}/caram-os/+build/34744325", text)
        # One architecture built, another failed: failed, also while the source is still Pending.
        world = plugin_world(status="Pending")
        world.answers[entry_link(19246880) + "?ws.op=getBuilds"] = page([
            build_entry("Successfully built", 1), build_entry("Failed to build", 2, "i386"),
        ])
        state, text = self.look(world)
        self.assertIs(state, ppa.State.FAILED)
        self.assertIn(f"{WEB}/caram-os/+build/2", text)

    def test_superseded_and_deleted_fail(self):
        for gone in ("Superseded", "Deleted", "Obsolete"):
            with self.subTest(gone):
                state, text = self.look(plugin_world(status=gone))
                self.assertIs(state, ppa.State.FAILED)
                self.assertIn("taken off this PPA: this number is used up", text)
                self.assertIn(gone, text)

    def test_a_published_entry_beside_a_superseded_one_counts(self):
        # Launchpad supersedes the old record when it publishes the same version again (an override, a copy).
        world = plugin_world()
        world.answers[sources_url(PLUGIN)] = page([
            source_entry("2.20.0", "Superseded", 19246001), source_entry("2.20.0", "Published", 19246880),
        ])
        self.assertIs(self.look(world)[0], ppa.State.PUBLISHED)

    def test_absent(self):
        state, text = self.look(plugin_world(), version="2.21.0")
        self.assertIs(state, ppa.State.ABSENT)
        self.assertIn("2.21.0", text)
        world = Launchpad({sources_url(PLUGIN): page([], total=0)})
        self.assertIs(self.look(world)[0], ppa.State.ABSENT)

    def test_published(self):
        state, text = self.look(plugin_world())
        self.assertIs(state, ppa.State.PUBLISHED)
        self.assertIn("2.20.0", text)
        every = {name: "1.7.0-0caramos1" for name in DESKTOP_BINARIES}
        state, _ = self.look(desktop_world(every), "1.7.0-0caramos1", DESKTOP_BINARIES, "caramos-desktop")
        self.assertIs(state, ppa.State.PUBLISHED)

    def test_without_names_any_binary_of_the_source(self):
        # The command line knows no binary names: a binary of this source at this version, and none at another.
        self.assertIs(self.look(plugin_world(), binaries=())[0], ppa.State.PUBLISHED)
        self.assertIs(self.look(plugin_world(offered="2.0.0"), binaries=())[0], ppa.State.WAITING)

    def test_test_ppa_addresses(self):
        world = Launchpad({
            sources_url("caramos-ota", ppa.TEST): page([
                source_entry("1.7.0~test5-0caramos1", "Published", 7, "caramos-ota", ppa.TEST),
            ]),
            entry_link(7, ppa.TEST) + "?ws.op=getBuilds": page([build_entry("Successfully built", 8, "amd64", ppa.TEST)]),
            INDEX.format(ppa=ppa.TEST): packages_gz(stanza("caramos-ota", "1.7.0~test5-0caramos1", arch="all")),
        })
        state, _ = ppa.look(ppa.TEST, "caramos-ota", "1.7.0~test5-0caramos1", frozenset({"caramos-ota"}), world)
        self.assertIs(state, ppa.State.PUBLISHED)


class PublishedAt(unittest.TestCase):
    def test_since_when(self):
        world = plugin_world()
        entry = dict(source_entry("2.20.0", "Published", 19246880), date_published="2026-12-22T13:57:12.345678+00:00")
        world.answers[sources_url(PLUGIN)] = page([entry, source_entry("2.0.0", "Superseded", 1)])
        since = ppa.published_at(ppa.MAIN, PLUGIN, "2.20.0", world)
        self.assertEqual(since.isoformat(timespec="minutes"), "2026-12-22T13:57+00:00")
        self.assertIsNone(ppa.published_at(ppa.MAIN, PLUGIN, "2.0.0", world), "no date in the answer")
        self.assertIsNone(ppa.published_at(ppa.MAIN, PLUGIN, "9.9", world), "no such version")
        for odd in (7, "yesterday", "2026-12-22T13:57:12"):  # not a date, or one without a time zone
            world.answers[sources_url(PLUGIN)] = page([dict(entry, date_published=odd)])
            with self.subTest(odd), self.assertRaises(ppa.PpaError):
                ppa.published_at(ppa.MAIN, PLUGIN, "2.20.0", world)


class Pages(unittest.TestCase):
    def test_every_page_is_read(self):
        second = sources_url(PLUGIN) + "&ws.start=1"
        world = plugin_world()
        world.answers[sources_url(PLUGIN)] = page([source_entry("2.0.0", "Superseded", 19045240)], second, total=2)
        world.answers[second] = page([source_entry("2.20.0", "Published", 19246880)], total=2)
        builds = entry_link(19246880) + "?ws.op=getBuilds"
        world.answers[builds] = page([build_entry("Successfully built", 1)], builds + "&ws.start=1", total=2)
        world.answers[builds + "&ws.start=1"] = page([build_entry("Needs building", 2, "arm64")], total=2)
        entries = ppa.sources(ppa.MAIN, PLUGIN, world)
        self.assertEqual([(entry.version, entry.status) for entry in entries], [("2.0.0", "Superseded"), ("2.20.0", "Published")])
        self.assertEqual(entries[1].link, entry_link(19246880))
        state, text = ppa.look(ppa.MAIN, PLUGIN, "2.20.0", frozenset({PLUGIN}), world)
        self.assertIs(state, ppa.State.WAITING)
        self.assertIn("arm64", text)

    def test_a_page_short_of_its_total_is_no_answer(self):
        world = Launchpad({sources_url(PLUGIN): page([source_entry("2.20.0", "Published", 1)], total=2)})
        with self.assertRaises(ppa.PpaError):
            ppa.sources(ppa.MAIN, PLUGIN, world)

    def test_endless_pages(self):
        class Endless:
            def __init__(self):
                self.calls = 0

            def __call__(self, url):
                self.calls += 1
                return page([source_entry(f"0.{self.calls}", "Superseded", self.calls)], f"{sources_url(PLUGIN)}&ws.start={self.calls}")

        endless = Endless()
        with self.assertRaises(ppa.PpaError):
            ppa.sources(ppa.MAIN, PLUGIN, endless)
        self.assertLessEqual(endless.calls, 200)
        # A link back to a page already read.
        first = sources_url(PLUGIN)
        loop = Launchpad({first: page([], first + "&ws.start=0"), first + "&ws.start=0": page([], first)})
        with self.assertRaises(ppa.PpaError):
            ppa.sources(ppa.MAIN, PLUGIN, loop)
        self.assertEqual(len(loop.asked), 2)  # stopped at once, not at the page limit


class NoAnswer(unittest.TestCase):
    """No answer is never a state: not ABSENT, not WAITING."""

    def assertNoState(self, world, version="2.20.0"):
        with self.assertRaises(ppa.PpaError):
            ppa.look(ppa.MAIN, PLUGIN, version, frozenset({PLUGIN}), world)

    def test_no_answer_is_no_state(self):
        bad_pages = {
            "html": b"<!DOCTYPE html><html><body>Launchpad is down for maintenance</body></html>",
            "cut": page([source_entry("2.20.0", "Published", 19246880)])[:-30],
            "not an object": b"[]",
            "entries not a list": json.dumps({"entries": {}}).encode(),
            "entry not an object": page(["2.20.0"]),
            "version a number": page([dict(source_entry("2.20.0", "Published", 1), source_package_version=2.2)]),
            "bad version": page([source_entry("2.20.0 ", "Published", 1)]),
            "status unknown": page([source_entry("2.20.0", "Shipped", 1)]),
            "status missing": page([{k: v for k, v in source_entry("2.20.0", "Published", 1).items() if k != "status"}]),
            "another source": page([source_entry("2.20.0", "Published", 1, source="xfce4-caramos-plugin-extra")]),
            "entry of another PPA": page([source_entry("2.20.0", "Published", 1, archive=ppa.TEST)]),
            "entry on another host": page([dict(source_entry("2.20.0", "Published", 1), self_link="https://example.org/+sourcepub/1")]),
            "page link on another host": page([], "https://example.org/caram-os?ws.start=75"),
            "page link not a string": page([], 75),
            "total not a number": page([], total="3"),
        }
        for name, body in bad_pages.items():
            with self.subTest(name):
                world = plugin_world()
                world.answers[sources_url(PLUGIN)] = body
                self.assertNoState(world)
        bad_builds = {
            "html": b"<html></html>",
            "state a number": page([dict(build_entry("Needs building", 1), buildstate=3)]),
            "page of a build on another host": page([dict(build_entry("Failed to build", 1), web_link="https://example.org/1")]),
        }
        for name, body in bad_builds.items():
            with self.subTest(f"builds: {name}"):
                world = plugin_world()
                world.answers[entry_link(19246880) + "?ws.op=getBuilds"] = body
                self.assertNoState(world)
        good_stanza = stanza(PLUGIN, "2.20.0")
        bad_indexes = {
            "html": b"<html><body>Not found</body></html>",
            "cut gzip": packages_gz(good_stanza)[:-12],
            "cut text": good_stanza.encode()[:-5],
            "bad version": packages_gz(stanza(PLUGIN, "2.20.0 or so")),
            "bad source": packages_gz(stanza(PLUGIN, "2.20.0", "Xfce plugin")),
            "html with a newline": b"<html><body>Not found</body></html>\n",
            "a line that is not a field": packages_gz(good_stanza.replace("Priority: optional", "<p>Priority optional</p>")),
            "a stanza without a name": packages_gz("Version: 1.0\nArchitecture: all\n"),
            "not utf-8": gzip.compress(good_stanza.encode() + b"\nPackage: \xff\n"),
        }
        for name, body in bad_indexes.items():
            with self.subTest(f"index: {name}"):
                world = plugin_world()
                world.answers[INDEX.format(ppa=ppa.MAIN)] = body
                self.assertNoState(world)
        with self.subTest("the fetch itself"):
            world = plugin_world()
            world.answers[sources_url(PLUGIN)] = ppa.PpaError("HTTP 503")
            self.assertNoState(world)


class Fetch(unittest.TestCase):
    """fetch(): the one way to the network, with fake connections."""

    class Connection:
        def __init__(self, answers):
            self.answers = list(answers)
            self.asked: list[str] = []

        def __call__(self, url):
            self.asked.append(url)
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

    def fetch(self, url, *answers):
        connection = self.Connection(answers)
        return ppa.fetch(url, open_once=connection, sleep=lambda seconds: None), connection

    def test_good_answer(self):
        body, connection = self.fetch(sources_url(PLUGIN), (200, None, b"{}"))
        self.assertEqual(body, b"{}")
        self.assertEqual(connection.asked, [sources_url(PLUGIN)])

    def test_two_tries(self):
        body, connection = self.fetch(sources_url(PLUGIN), (503, None, b""), (200, None, b"{}"))
        self.assertEqual(body, b"{}")
        self.assertEqual(len(connection.asked), 2)
        body, _ = self.fetch(sources_url(PLUGIN), OSError("timed out"), (200, None, b"{}"))
        self.assertEqual(body, b"{}")
        for first, second in (((500, None, b""), (500, None, b"")), (OSError("reset"), OSError("reset"))):
            with self.subTest(first), self.assertRaises(ppa.PpaError):
                self.fetch(sources_url(PLUGIN), first, second)

    def test_a_missing_page_is_not_tried_twice(self):
        with self.assertRaises(ppa.PpaError):
            self.fetch(sources_url(PLUGIN), (404, None, b"Object: None"))

    def test_redirects(self):
        changes = f"{WEB}/caram-os/+files/{PLUGIN}_2.20.0_source.changes"
        librarian = f"https://launchpadlibrarian.net/890694941/{PLUGIN}_2.20.0_source.changes"
        body, connection = self.fetch(changes, (303, librarian, b""), (200, None, b"Format: 1.8\n"))
        self.assertEqual(body, b"Format: 1.8\n")
        self.assertEqual(connection.asked, [changes, librarian])
        for elsewhere in ("https://example.org/x", "http://launchpadlibrarian.net/1/x", "https://launchpadlibrarian.net.example.org/x",
                          "https://user@launchpadlibrarian.net/1/x", "https://launchpadlibrarian.net:8443/1/x", None):
            with self.subTest(elsewhere), self.assertRaises(ppa.PpaError):
                self.fetch(changes, (302, elsewhere, b""))
        with self.assertRaises(ppa.PpaError):
            self.fetch(changes, *([(302, changes, b"")] * 12))

    def test_only_launchpad(self):
        for url in ("http://api.launchpad.net/1.0/", "https://example.org/", "file:///etc/passwd", "https://api.launchpad.net.example.org/"):
            with self.subTest(url), self.assertRaises(ppa.PpaError):
                self.fetch(url, (200, None, b"{}"))

    def test_limits(self):
        self.assertEqual(ppa.MAX_BYTES, 20 * 1024 * 1024)
        self.assertEqual(ppa.TIMEOUT, 30)


class OneRequest(unittest.TestCase):
    """_open_once against a server on this computer: what the other tests replace."""

    def ask(self, *pieces: bytes, pause: float = 0) -> tuple[int, str | None, bytes]:
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)

        def answer() -> None:
            with contextlib.suppress(OSError):
                connection, _ = server.accept()
                with connection:
                    self.asked = connection.recv(4096)
                    for piece in pieces:
                        connection.sendall(piece)
                        time.sleep(pause)

        thread = threading.Thread(target=answer, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        return ppa._open_once(f"http://127.0.0.1:{server.getsockname()[1]}/")

    def test_an_answer(self):
        body = b"x" * 200_000
        self.assertEqual((200, None, body), self.ask(b"HTTP/1.0 200 OK\r\n\r\n", body[:70_000], body[70_000:]))
        self.assertEqual((404, None, b""), self.ask(b"HTTP/1.0 404 Not Found\r\n\r\nno"))
        self.assertEqual((302, "/there", b""), self.ask(b"HTTP/1.0 302 Found\r\nLocation: /there\r\n\r\n"))

    def test_no_old_answer_out_of_a_cache(self):
        self.ask(b"HTTP/1.0 200 OK\r\n\r\n")
        self.assertIn(b"\r\nCache-Control: no-cache\r\n", self.asked)
        self.assertEqual(ppa._headers(ppa._sources_url(ppa.TEST, "caramos-ota"))["Cache-Control"], "no-cache")
        self.assertNotIn("Cache-Control", ppa._headers(INDEX.format(ppa=ppa.TEST)), "SETTLE waits for the index")

    def test_an_answer_that_trickles_ends_in_time(self):
        # Each piece comes well inside the socket's own time limit: only the limit for the whole answer ends this.
        start = time.monotonic()
        with mock.patch.object(ppa, "TIMEOUT", 0.5), self.assertRaisesRegex(TimeoutError, "no whole answer"):
            self.ask(b"HTTP/1.0 200 OK\r\n\r\n", *[b"x"] * 100, pause=0.1)
        self.assertLess(time.monotonic() - start, 8)

    def test_an_answer_that_is_too_large(self):
        with mock.patch.object(ppa, "MAX_BYTES", 1000), self.assertRaisesRegex(ppa.PpaError, "larger than 1000"):
            self.ask(b"HTTP/1.0 200 OK\r\n\r\n", b"x" * 1001)


class Index(unittest.TestCase):
    def test_index(self):
        world = Launchpad({INDEX.format(ppa=ppa.MAIN): packages_gz(
            stanza("caramos-ota", "1.5.4.12-0caramos1", arch="all"),
            stanza("fcitx5", "5.1.7-1build3+caramos2", "fcitx5"),
            stanza("libfcitx5core7", "5.1.7-1build3+caramos2", "fcitx5 (5.1.7-1build3+caramos1)"),
            stanza(PLUGIN, "2.0.0"),
            stanza(PLUGIN, "1.1.1"),
            stanza("only-on-arm", "1.0", arch="arm64"),
        )})
        self.assertEqual(ppa.index(ppa.MAIN, world), {
            "caramos-ota": ("1.5.4.12-0caramos1", "caramos-ota"),
            "fcitx5": ("5.1.7-1build3+caramos2", "fcitx5"),
            "libfcitx5core7": ("5.1.7-1build3+caramos2", "fcitx5"),
            PLUGIN: ("2.0.0", PLUGIN),
        })

    def test_an_empty_ppa(self):
        self.assertEqual(ppa.index(ppa.TEST, Launchpad({INDEX.format(ppa=ppa.TEST): gzip.compress(b"")})), {})

    def test_reuses_the_list_tool(self):
        # unpack and compare_versions come from packages/caramos-ota/tools/ppa-packages.py, not a second copy.
        self.assertTrue(ppa.unpack.__code__.co_filename.endswith("ppa-packages.py"))
        self.assertTrue(ppa.compare_versions.__code__.co_filename.endswith("ppa-packages.py"))


class TestedCommit(unittest.TestCase):
    CHANGES = f"{WEB}/caram-os-test/+files/caramos-ota_1.7.0~test5-0caramos1_source.changes"

    def world(self, changes: bytes | Exception, link: object = None) -> Launchpad:
        return Launchpad({
            sources_url("caramos-ota", ppa.TEST): page([
                source_entry("1.7.0~test5-0caramos1", "Published", 7, "caramos-ota", ppa.TEST),
                source_entry("1.7.0~test4-0caramos1", "Superseded", 6, "caramos-ota", ppa.TEST),
            ]),
            entry_link(7, ppa.TEST) + "?ws.op=changesFileUrl": json.dumps(self.CHANGES if link is None else link).encode(),
            self.CHANGES: changes,
        })

    def changes(self, *lines: str, version: str = "1.7.0~test5-0caramos1") -> bytes:
        text = [
            "Format: 1.8", "Source: caramos-ota", "Architecture: source", f"Version: {version}", "Distribution: noble",
            "Changes:", f" caramos-ota ({version}) noble; urgency=medium", " .",
            "   * Test build 5 of 1.7.0 from caramos-1.7-packages.", *lines,
            "Files:", " 0123 1234 admin optional caramos-ota.dsc",
        ]
        return ("\n".join(text) + "\n").encode()

    def commit_of(self, world: Launchpad, version: str = "1.7.0~test5-0caramos1"):
        return ppa.tested_commit(ppa.TEST, "caramos-ota", version, world)

    def test_tested_commit(self):
        self.assertEqual(self.commit_of(self.world(self.changes(f"   * Commit: {SHA}"))), SHA)
        self.assertEqual(self.commit_of(self.world(self.changes(f" * Commit: {SHA}  "))), SHA)
        self.assertIsNone(self.commit_of(self.world(self.changes())))
        self.assertIsNone(self.commit_of(self.world(self.changes(f"   * Built from the commit {SHA}."))))
        with self.assertRaises(ppa.PpaError):
            self.commit_of(self.world(self.changes(f"   * Commit: {SHA}", f"   * Commit: {'f' * 40}")))

    def test_what_is_not_a_commit(self):
        cases = {
            "short": self.changes("   * Commit: 0123456"),
            "upper case": self.changes(f"   * Commit: {SHA.upper()}"),
            "another version": self.changes(f"   * Commit: {SHA}", version="1.7.0~test4-0caramos1"),
            "not text": self.changes(f"   * Commit: {SHA}") + b"\xff\xfe",
        }
        for name, body in cases.items():
            with self.subTest(name), self.assertRaises(ppa.PpaError):
                self.commit_of(self.world(body))
        for link in ("https://example.org/x.changes", 7, False):
            with self.subTest(link), self.assertRaises(ppa.PpaError):
                self.commit_of(self.world(self.changes(), link=link))
        world = self.world(self.changes())
        world.answers[entry_link(7, ppa.TEST) + "?ws.op=changesFileUrl"] = b"null"
        with self.assertRaises(ppa.PpaError):
            self.commit_of(world)
        with self.assertRaises(ppa.PpaError):
            self.commit_of(self.world(self.changes()), version="1.7.0~test9-0caramos1")


class CommandLine(unittest.TestCase):
    def run_main(self, argv, world):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = ppa.main(argv, world)
        return status, out.getvalue(), err.getvalue()

    def test_state(self):
        status, out, _ = self.run_main(["main", PLUGIN, "2.20.0"], plugin_world())
        self.assertEqual((status, out.split(":")[0]), (0, "PUBLISHED"))
        status, out, _ = self.run_main(["main", PLUGIN, "2.20.0"], plugin_world(state="Needs building", offered="2.0.0"))
        self.assertEqual((status, out.split(":")[0]), (1, "WAITING"))
        status, out, _ = self.run_main(["main", PLUGIN, "2.21.0"], plugin_world())
        self.assertEqual((status, out.split(":")[0]), (1, "ABSENT"))
        status, out, _ = self.run_main(["main", PLUGIN, "2.20.0"], plugin_world(status="Deleted"))
        self.assertEqual((status, out.split(":")[0]), (1, "FAILED"))
        world = plugin_world()
        world.answers[sources_url(PLUGIN)] = b"<html></html>"
        status, out, err = self.run_main(["main", PLUGIN, "2.20.0"], world)
        self.assertEqual((status, out), (2, ""))
        self.assertIn("ppa:", err)
        # The program itself breaks: still "no answer", never exit 1 ("another state").
        world.answers[sources_url(PLUGIN)] = RuntimeError("a mistake of the program")
        status, out, err = self.run_main(["main", PLUGIN, "2.20.0"], world)
        self.assertEqual((status, out), (2, ""))
        self.assertIn("RuntimeError", err)

    def test_offers(self):
        status, out, _ = self.run_main(["offers", "main", PLUGIN], plugin_world(offered="2.0.0"))
        self.assertEqual((status, out), (0, "2.0.0\n"))
        status, out, _ = self.run_main(["offers", "main", "caramos-desktop"], plugin_world())
        self.assertEqual((status, out), (0, "nothing\n"))
        world = Launchpad({INDEX.format(ppa=ppa.MAIN): ppa.PpaError("HTTP 503")})
        status, out, _ = self.run_main(["offers", "main", PLUGIN], world)
        self.assertEqual((status, out), (2, ""))

    def test_bad_arguments(self):
        for argv in ([], ["main"], ["main", PLUGIN], ["other", PLUGIN, "1.0"], ["main", "Bad Name", "1.0"],
                     ["main", PLUGIN, "1.0 "], ["offers", "other", PLUGIN], ["offers", "main", "a b"], ["main", PLUGIN, "1", "2"]):
            with self.subTest(argv):
                status, out, _ = self.run_main(argv, Launchpad({}))
                self.assertEqual((status, out), (2, ""))


if __name__ == "__main__":
    unittest.main()
