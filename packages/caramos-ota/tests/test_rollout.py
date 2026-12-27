"""The rollout of a release (caramos_ota.rollout): does this computer take it now, or does it wait, and why? Every rule
of the module's docstring, the 14 days without an answer, the file that remembers them, and random computers over
months: a release that was stopped never goes in, and no computer stays behind for good.

Never the real site: a made-up answer, or tests/fake_landing.py on 127.0.0.1. Never this computer's id or network card:
the made-up ones of data/rollout_macs.json."""

from __future__ import annotations

import contextlib
import functools
import io
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock

import fake_landing
from caramos_ota import logging_utils, machine, release_packages, rollout, stats
from caramos_ota.rollout import HANDOVER, PACKAGES, SELF_UPDATE, Decision, GateError
from fake_landing import FakeLanding

PACKAGE = Path(__file__).resolve().parents[1]
MADE_UP = json.loads((PACKAGE / "tests/data/rollout_macs.json").read_text(encoding="utf-8"))
NOWHERE = "http://127.0.0.1:9/api/rollout"      # set so that the gate asks; only made-up answers are used with it

R = "1.7.0.2"
VERSION = "1.7.0.2-0caramos1"
NOW = int(datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc).timestamp())
DAY = 86400
ASKERS = (SELF_UPDATE, PACKAGES, HANDOVER)
WAIT, UNREACHABLE = (False, "rollout"), (False, "rollout-unreachable")
GO = (True, "")


class Gate(unittest.TestCase):
    """A computer with a state file of its own, made-up answers and a clock that is given in days."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "var/lib/caramos-ota/rollout.json"
        environment = mock.patch.dict(os.environ, {rollout.URL_ENV: NOWHERE, rollout.BUCKET_ENV: ""})
        environment.start()
        self.addCleanup(environment.stop)
        self.said: list[str] = []
        self.warned: list[str] = []
        for name, into in (("log_info", (self.said,)), ("log_warn", (self.said, self.warned))):
            patcher = mock.patch.object(rollout, name, lambda line, into=into: [lines.append(line) for lines in into])
            patcher.start()
            self.addCleanup(patcher.stop)

    @property
    def corrupt(self) -> Path:
        return self.path.with_name("rollout.json.corrupt")

    def state(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def write(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text, encoding="utf-8")

    def fresh(self) -> None:
        """A computer that never asked."""

        shutil.rmtree(self.path.parent, ignore_errors=True)

    def decide(self, asker: str, percent: int | None | Exception, version: str = VERSION, *, day: float = 0,
               group: int | Exception = 50, manual: bool = False) -> Decision:
        """The gate's decision that many days after NOW, for a computer in that group."""

        def answer(_release: str) -> int | None:
            if isinstance(percent, Exception):
                raise percent
            return percent

        def bucket() -> int:
            if isinstance(group, Exception):
                raise group
            return group

        self.said.clear()
        self.warned.clear()
        return rollout.decide(version, asker=asker, manual=manual, answer=answer, bucket=bucket, state_file=self.path,
                              now=NOW + round(day * DAY))

    def expect(self, expected: tuple[bool, str], *arguments, release: str = R, warns: bool = False, **more) -> Decision:
        """decide(), whose answer and line in the log must be the expected ones."""

        decision = self.decide(*arguments, **more)
        self.assertEqual(expected, (decision.go, decision.reason), decision.why)
        end = "goes" if decision.go else f"waits ({decision.reason})"
        self.assertEqual(f"Rollout {release}: {end}: {decision.why}", self.said[-1])
        self.assertTrue(decision.why)
        self.assertEqual(warns, self.said[-1] in self.warned, self.said)
        return decision


# Which computers go first ------------------------------------------------------------------------------------------


class BucketTests(Gate):
    ID = MADE_UP["machine_id"]

    def test_the_same_machine_keeps_its_bucket(self) -> None:
        self.assertEqual(1, len({rollout.bucket(self.ID, MADE_UP["macs"][4]) for _ in range(1000)}))

    def test_golden_buckets(self) -> None:
        """The formula never changes: with another one, every computer would change its place in a running rollout."""

        self.assertEqual({"01": 1, "02": 66, "05": 95}, {
            end: rollout.bucket(self.ID, f"52:54:00:4a:00:{end}") for end in ("01", "02", "05")})
        self.assertEqual([1, 66], [rollout.bucket(self.ID, mac) for mac in MADE_UP["clones"]])

    def test_buckets_are_even(self) -> None:
        r = random.Random(20261222)
        count: Counter[int] = Counter()
        for _ in range(10_000):
            m = "%032x" % r.getrandbits(128)
            a = ":".join("%02x" % r.getrandbits(8) for _ in range(6))
            count[rollout.bucket(m, a)] += 1
        self.assertEqual(set(range(100)), set(count))
        self.assertGreaterEqual(min(count.values()), 60)
        self.assertLessEqual(max(count.values()), 140)
        self.assertLess(sum((n - 100) ** 2 / 100 for n in count.values()), 134.64, "chi-square, 99 degrees, 1%")

    def test_twenty_clones_get_fifteen_buckets_or_more(self) -> None:
        self.assertEqual(20, len(set(MADE_UP["macs"])))
        self.assertGreaterEqual(len({rollout.bucket(self.ID, mac) for mac in MADE_UP["macs"]}), 15)

    def test_it_reads_this_computers_id_and_card(self) -> None:
        with mock.patch.object(stats, "machine_id", return_value=self.ID), \
                mock.patch.object(machine, "permanent_mac", return_value="52:54:00:4a:00:02"):
            self.assertEqual(66, rollout.bucket())

    def test_nothing_to_tell_it_by_is_an_error(self) -> None:
        with self.assertRaises(GateError):
            rollout.bucket("", "")
        self.assertIn(rollout.bucket(self.ID, ""), range(100))
        self.assertIn(rollout.bucket("", MADE_UP["macs"][0]), range(100))

    def test_the_forced_bucket(self) -> None:
        with mock.patch.dict(os.environ, {rollout.BUCKET_ENV: "50"}):
            self.assertEqual(50, rollout.bucket())
        for wrong in ("x", "100", "-1", "5.0", " 5", "٥"):
            with self.subTest(wrong), mock.patch.dict(os.environ, {rollout.BUCKET_ENV: wrong}), \
                    self.assertRaises(GateError):
                rollout.bucket()


class ReleaseTests(unittest.TestCase):
    def test_the_release_of_a_version(self) -> None:
        for version, release in (("1.7.0.2-0caramos1", "1.7.0.2"), ("1.7.0~test5-0caramos1", "1.7.0~test5"),
                                 ("1.7.0-0caramos1", "1.7.0"), ("1.7.0.2", "1.7.0.2"), ("1.7.0~test5", "1.7.0~test5")):
            self.assertEqual(release, rollout.release_of(version))

    def test_a_version_that_cannot_be_read(self) -> None:
        for version in ("", "(none)", "1", "1.7.0.2.1", "1:1.7.0-1", "1.7.0~beta1", "1.7.0\n", "1.7.0/../x", "١.٧"):
            with self.subTest(version), self.assertRaises(GateError):
                rollout.release_of(version)


# The question ------------------------------------------------------------------------------------------------------


class AskTests(Gate):
    def ask(self, address: str, release: str = R, **more) -> tuple[int | None, str]:
        """The percentage and the one line in the log."""

        self.said.clear()
        with mock.patch.dict(os.environ, {rollout.URL_ENV: address}):
            percent = rollout.ask(release, **more)
        self.assertEqual(1, len(self.said), self.said)
        return percent, self.said[0]

    def test_ask_reads_the_percentage(self) -> None:
        with FakeLanding({R: 5, "1.7.0~test5": 0}) as landing:
            self.assertEqual((5, "Rollout 1.7.0.2: 5%"), self.ask(landing.rollout_url))
            self.assertEqual((0, "Rollout 1.7.0~test5: 0%"), self.ask(landing.rollout_url, "1.7.0~test5"))
            self.assertEqual((100, "Rollout 1.7.0.3: 100%"), self.ask(landing.rollout_url, "1.7.0.3"))

    def test_no_usable_answer(self) -> None:
        causes = {"html": "not JSON", "error": "HTTP 500", "not-found": "HTTP 404", "missing": "not the expected form",
                  "wrong-type": "not the expected form", "other-release": "another release", "redirect": "HTTP 302",
                  "big": "too long", "slow": "no reply", "silent": "no reply", "unavailable": "HTTP 503",
                  "broken": "not JSON"}
        self.assertEqual(set(fake_landing.MODES) - {"ok"}, set(causes))
        with FakeLanding({R: 5}) as landing:
            for mode, cause in causes.items():
                seconds = 1 if cause == "no reply" else 60
                with self.subTest(mode), mock.patch.object(rollout, "TIMEOUT_SECONDS", seconds), \
                        mock.patch.object(rollout, "TOTAL_SECONDS", seconds):
                    landing.mode = mode
                    self.assertEqual((None, f"Rollout 1.7.0.2: no usable answer ({cause})"),
                                     self.ask(landing.rollout_url))
            self.assertFalse([request.path for request in landing.requests if "moved" in request.path])
            gone = landing.rollout_url
        for address in (gone, "no address", "http://"):
            with self.subTest(address):
                self.assertEqual((None, "Rollout 1.7.0.2: no usable answer (no reply)"), self.ask(address))

    def body(self, body: bytes, status: int = 200) -> tuple[int | None, str]:
        """What ask() makes of an answer with this body."""

        class Response(io.BytesIO):
            pass

        response = Response(body)
        response.status = status
        return self.ask(NOWHERE, opener=lambda _request, timeout: response)

    def test_bodies_that_cannot_be_used(self) -> None:
        def answer(**fields) -> bytes:
            return json.dumps({"schema": 1, "release": R, "percent": 5, **fields}).encode()

        self.assertEqual(5, self.body(answer())[0])
        self.assertEqual(5, self.body(answer(more="fields are ignored"))[0])
        for body in (b"", b"[" * 4000, b"\xff", b'"\xff"', answer()[:-1]):
            with self.subTest(body[:20]):
                self.assertEqual((None, "Rollout 1.7.0.2: no usable answer (not JSON)"), self.body(body))
        for body in (b"[]", b"5", b"null", b"{}", answer(percent=True), answer(percent=5.0), answer(percent=-1),
                     answer(percent=101), answer(percent=float("nan")), answer(percent=None), answer(percent="5"),
                     answer(percent=[5]), answer(schema=2), answer(schema=True), answer(schema=None),
                     answer(release=None), b'{"schema": 1, "percent": 5}'):
            with self.subTest(body):
                self.assertEqual((None, "Rollout 1.7.0.2: no usable answer (not the expected form)"), self.body(body))
        self.assertEqual((None, "Rollout 1.7.0.2: no usable answer (another release)"),
                         self.body(answer(release="1.7.0.1")))
        self.assertEqual((None, "Rollout 1.7.0.2: no usable answer (HTTP 206)"), self.body(answer(), status=206))
        room = 4096 - len(answer(note=""))
        self.assertEqual(5, self.body(answer(note="x" * room))[0])
        self.assertEqual((None, "Rollout 1.7.0.2: no usable answer (too long)"),
                         self.body(answer(note="x" * (room + 1))))

    def test_an_error_nobody_thought_of(self) -> None:
        for error in (RecursionError(), MemoryError(), KeyError("x"), TimeoutError()):
            with self.subTest(repr(error)):
                self.assertEqual((None, "Rollout 1.7.0.2: no usable answer (no reply)"),
                                 self.ask(NOWHERE, opener=mock.Mock(side_effect=error)))
        with mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("can't start new thread")):
            self.assertIsNone(self.ask(NOWHERE)[0])

    def gives_up(self, address: str, **more) -> None:
        began = time.monotonic()
        self.assertEqual((None, "Rollout 1.7.0.2: no usable answer (no reply)"), self.ask(address, **more))
        self.assertLess(time.monotonic() - began, 15)

    def test_a_slow_answer_is_given_up(self) -> None:
        with FakeLanding({R: 5}) as landing, mock.patch.object(rollout, "TIMEOUT_SECONDS", 1), \
                mock.patch.object(rollout, "TOTAL_SECONDS", 1):
            for mode in ("slow", "silent"):
                with self.subTest(mode):
                    landing.mode = mode
                    self.gives_up(landing.rollout_url)

    def test_the_whole_request_has_an_end(self) -> None:
        """A byte now and then never reaches the time without one, and a name server is not under it at all."""

        end, threads = threading.Event(), []
        self.addCleanup(end.set)

        def opener(_request: Any, timeout: float) -> None:
            threads.append(threading.current_thread())
            end.wait(60)

        with mock.patch.object(rollout, "TOTAL_SECONDS", 0.1):
            self.gives_up(NOWHERE, opener=opener)
        self.assertTrue(threads[0].daemon, "caramos-ota would not end before its request does")

    def test_a_body_without_an_end_is_not_read_to_the_end(self) -> None:
        read = []

        class Endless(contextlib.nullcontext):
            status = 200

            def __enter__(self) -> Endless:
                return self

            def read(self, size: int = -1) -> bytes:
                read.append(size)
                return b"x" * size if size >= 0 else b""

        self.assertEqual((None, "Rollout 1.7.0.2: no usable answer (too long)"),
                         self.ask(NOWHERE, opener=lambda _request, timeout: Endless()))
        self.assertEqual([rollout.MAX_BYTES + 1], read)

    def test_the_request_says_nothing_about_the_computer(self) -> None:
        with FakeLanding({R: 5}) as landing, mock.patch.dict(os.environ, {rollout.URL_ENV: landing.rollout_url}), \
                mock.patch.object(stats, "machine_id", return_value=MADE_UP["machine_id"]), \
                mock.patch.object(machine, "permanent_mac", return_value=MADE_UP["macs"][0]):
            for asker in ASKERS:
                self.assertTrue(rollout.decide(VERSION, asker=asker, state_file=self.path).go, "bucket 1 at 5%")
        self.assertEqual(3, len(landing.requests))
        for path, headers in landing.requests:
            self.assertEqual("/api/rollout?release=1.7.0.2", path)
            self.assertEqual({"host": landing.url.removeprefix("http://"), "user-agent": "caramos-ota",
                              "accept": "application/json", "accept-encoding": "identity", "connection": "close"},
                             headers)

    def test_the_address(self) -> None:
        with mock.patch.dict(os.environ):
            del os.environ[rollout.URL_ENV]
            self.assertEqual("https://caramos.vietnamlinuxfamily.net/api/rollout", rollout.address())
        self.assertEqual("https://caramos.vietnamlinuxfamily.net/api/rollout", rollout.URL)

    def test_not_connected_goes(self) -> None:
        answer = mock.Mock(side_effect=AssertionError("asked"))
        with mock.patch.dict(os.environ, {rollout.URL_ENV: ""}), mock.patch.object(rollout, "URL", ""):
            self.assertEqual("", rollout.address())
            for asker in ASKERS:
                decision = rollout.decide(VERSION, asker=asker, answer=answer, state_file=self.path)
                self.assertTrue(decision.go)
                self.assertTrue(self.said[-1].startswith("Rollout 1.7.0.2: goes: "), self.said)
            rollout.up_to_date(state_file=self.path)
        self.assertFalse(self.path.parent.exists())

    def test_the_variable_replaces_the_address(self) -> None:
        with mock.patch.object(rollout, "URL", "https://site.example/api/rollout"):
            self.assertEqual(NOWHERE, rollout.address())
            with mock.patch.dict(os.environ):
                del os.environ[rollout.URL_ENV]
                self.assertEqual("https://site.example/api/rollout", rollout.address())

    def test_a_release_is_connected(self) -> None:
        """Without an address, or with a number that the gate cannot read, every decision is "go", also for a stopped
        release. From 1.7.0 on such a caramos-ota must not be built."""

        def needs_an_address(version: str) -> bool:
            return subprocess.run(["dpkg", "--compare-versions", version, "ge", "1.7.0-0caramos1"]).returncode == 0

        def release_of_the_list(version: str) -> str:
            """A test build has the list of the release that it tries, with the numbers raised (stamp_test_build.py)."""
            return rollout.release_of(version).partition("~test")[0]

        self.assertEqual([False, False, False, True, True], [needs_an_address(version) for version in (
            "1.5.4.12-0caramos1", "1.7.0~test0-0caramos1", "1.7.0~test5-0caramos1", "1.7.0-0caramos1",
            "1.7.0.1-0caramos1")])
        self.assertEqual(["1.7.0.1", "1.7.0.1", "2.0.0"], [release_of_the_list(version) for version in (
            "1.7.0.1-0caramos2", "1.7.0.1~test1-0caramos1", "2.0.0~test12-0caramos1")])
        with (PACKAGE / "debian/changelog").open(encoding="utf-8") as changelog:
            version = re.fullmatch(r"caramos-ota \((.+)\) .*\n", changelog.readline())[1]
        if needs_an_address(version):
            self.assertTrue(rollout.URL, f"caramos-ota {version} asks nobody about a rollout: rollout.URL is empty")
            # Its package list was written for this release (prepare-release.py), not left from the one before; this
            # runs in Launchpad's build too, so a caramos-ota with an old list cannot be built (review R2).
            self.assertEqual(release_packages.load().release, release_of_the_list(version),
                             f"caramos-ota {version} carries the package list of another release: make prepare-release")


# The table ---------------------------------------------------------------------------------------------------------


def each_asker(test: Callable[[Any, str], None]) -> Callable[[Any], None]:
    """The test for each of the three who ask, on a computer that never asked."""

    @functools.wraps(test)
    def run(self: Any) -> None:
        for asker in ASKERS:
            with self.subTest(asker):
                self.fresh()
                test(self, asker)

    return run


class TableTests(Gate):
    """One test per row, for each of the three who ask."""

    @each_asker
    def test_row_1(self, asker: str) -> None:
        with mock.patch.dict(os.environ, {rollout.URL_ENV: ""}), mock.patch.object(rollout, "URL", ""):
            self.expect(GO, asker, AssertionError("asked"))
            self.expect(GO, asker, AssertionError("asked"), "no version", release="no version")
        self.assertFalse(self.path.parent.exists())

    @each_asker
    def test_row_2(self, asker: str) -> None:
        decision = self.expect(GO, asker, 100, group=GateError("x"))
        self.assertIn("100%", decision.why)
        self.assertIn("this computer's group is not looked at", decision.why)
        self.write("garbage")
        self.expect(GO, asker, 100, group=GateError("x"))
        self.assertEqual("garbage", self.corrupt.read_text(encoding="utf-8"))
        self.assertEqual(100, self.state()["releases"][R]["percent"])

    @each_asker
    def test_row_3(self, asker: str) -> None:
        for manual in (False, True):
            self.expect(WAIT, asker, 0, group=0, manual=manual)
            self.write("garbage")
            self.expect(WAIT, asker, 0, group=GateError("x"), manual=manual)
            self.assertEqual(0, self.state()["releases"][R]["percent"])

    @each_asker
    def test_row_4(self, asker: str) -> None:
        self.expect(WAIT, asker, 0)
        for manual in (False, True):
            self.expect(WAIT, asker, None, day=1, group=0, manual=manual)
            self.expect(WAIT, asker, None, day=100, group=GateError("x"), manual=manual)

    @each_asker
    def test_row_5(self, asker: str) -> None:
        self.expect(GO, asker, None, manual=True)
        self.expect(GO, asker, 5, manual=True, group=GateError("x"))
        self.expect(GO, asker, None, manual=True, day=20)
        self.assertNotIn("let_through", self.state()["releases"][R])
        self.write("garbage")
        self.expect(GO, asker, 5, manual=True)

    @each_asker
    def test_row_6(self, asker: str) -> None:
        def broken(asker: str, cause: str, *arguments, **more) -> None:
            expected = GO if asker == SELF_UPDATE else UNREACHABLE
            self.assertIn(cause, self.expect(expected, asker, *arguments, warns=True, **more).why)

        for manual in (False, True):
            broken(asker, "not a CaramOS version", AssertionError("asked"), "no version", release="no version",
                   manual=manual)
        for percent in (5, None):
            for text in ("garbage", '{"schema": 1, "releases": {"1.7.0.2": {"percent": "5"}}}'):
                self.write(text)
                broken(asker, "rollout.json is damaged", percent, group=0)
            self.fresh()
            if asker != SELF_UPDATE or percent is None:     # else the answer itself decides: test_a_full_disk
                with mock.patch.object(rollout.tempfile, "mkstemp", side_effect=OSError(28, "No space left")):
                    broken(asker, "rollout.json cannot be written", percent, group=0)
        broken(asker, "RuntimeError", RuntimeError("52:54:00:4a:00:01"), group=0)

    @each_asker
    def test_row_7(self, asker: str) -> None:
        self.expect(GO, asker, 100)
        self.expect(GO, asker, None, day=60, group=GateError("x"))

    @each_asker
    def test_row_8(self, asker: str) -> None:
        self.expect(UNREACHABLE, asker, None)
        self.expect(GO, asker, None, day=14, group=GateError("x"))
        self.assertEqual(asker == SELF_UPDATE, self.state()["releases"][R].get("let_through", False))
        self.expect(GO, asker, None, day=15)

    @each_asker
    def test_row_9(self, asker: str) -> None:
        for day in (0, 1, 13.9):
            self.assertIn("no usable answer", self.expect(UNREACHABLE, asker, None, day=day, group=0).why)

    @each_asker
    def test_row_10(self, asker: str) -> None:
        expected = GO if asker == SELF_UPDATE else UNREACHABLE
        for percent in (5, None):
            for error, cause in ((GateError("no id and no card"), "no id and no card"), (KeyError("x"), "KeyError")):
                self.assertIn(cause, self.expect(expected, asker, percent, group=error, warns=True).why)

    @each_asker
    def test_row_11(self, asker: str) -> None:
        self.assertIn("5%", self.expect(GO, asker, 5, group=4).why)
        self.assertIn("5%", self.expect(GO, asker, None, day=1, group=4).why)

    @each_asker
    def test_row_12(self, asker: str) -> None:
        self.assertIn("5%", self.expect(WAIT, asker, 5, group=5).why)
        self.assertIn("5%", self.expect(WAIT, asker, None, day=1, group=5).why)
        self.expect(WAIT, asker, 99, group=99)


# The 14 days -------------------------------------------------------------------------------------------------------


class TimeTests(Gate):
    """A computer in group 50; days count from NOW."""

    @each_asker
    def test_a_landing_down_for_a_day_does_not_open_an_old_rollout(self, asker: str) -> None:
        for day in range(30):
            self.expect(WAIT, asker, 25, day=day)
        self.expect(WAIT, asker, None, day=30)

    @each_asker
    def test_fourteen_days_without_an_answer(self, asker: str) -> None:
        self.expect(WAIT, asker, 5, day=0)
        for day in (1, 2, 14):
            self.expect(WAIT, asker, None, day=day)
        self.expect(GO, asker, None, day=15)

        self.fresh()
        self.expect(UNREACHABLE, asker, None, day=0)
        self.expect(UNREACHABLE, asker, None, day=14 - 1 / 24)
        self.expect(GO, asker, None, day=14)

    @each_asker
    def test_an_answer_starts_the_count_again(self, asker: str) -> None:
        for day in range(13):
            self.expect(UNREACHABLE, asker, None, day=day)
        self.expect(WAIT, asker, 5, day=13)
        for day in range(14, 28):
            self.expect(WAIT, asker, None, day=day)
        self.expect(GO, asker, None, day=28)

    @each_asker
    def test_off_for_months_and_the_first_request_fails(self, asker: str) -> None:
        self.expect(WAIT, asker, 5, day=0)
        self.expect(WAIT, asker, None, day=90)
        self.expect(GO, asker, None, day=104)

    @each_asker
    def test_off_for_months_and_the_landing_answers(self, asker: str) -> None:
        self.expect(UNREACHABLE, asker, None, day=0)
        self.expect(WAIT, asker, 5, day=90)

    def test_a_stop_never_expires(self) -> None:
        self.expect(WAIT, SELF_UPDATE, 0, day=0)
        for day in range(1, 61):
            self.expect(WAIT, SELF_UPDATE, None, day=day)
            self.expect(WAIT, PACKAGES, None, day=day)
            self.expect(WAIT, HANDOVER, None, day=day)
        self.expect(GO, SELF_UPDATE, None, "1.7.0.3-0caramos1", release="1.7.0.3", day=60)
        self.expect(WAIT, SELF_UPDATE, None, day=61)

    def test_a_stop_that_is_lifted(self) -> None:
        self.expect(WAIT, SELF_UPDATE, 0, day=0)
        self.expect(WAIT, SELF_UPDATE, None, day=1)
        self.expect(GO, SELF_UPDATE, 100, day=2)
        self.expect(GO, SELF_UPDATE, None, day=3)

    @each_asker
    def test_a_clock_that_was_behind(self, asker: str) -> None:
        """A known limit: the wait looks over once the clock is right again. A stop holds."""

        self.expect(UNREACHABLE, asker, None, day=-60)
        self.expect(GO, asker, None, day=0)
        self.fresh()
        self.expect(WAIT, asker, 0, day=0)
        self.expect(WAIT, asker, None, day=-60)
        self.expect(WAIT, asker, None, day=0)

    @each_asker
    def test_a_clock_that_was_ahead(self, asker: str) -> None:
        self.expect(UNREACHABLE, asker, None, day=365)
        self.expect(UNREACHABLE, asker, None, day=0)
        self.assertNotIn(str(NOW + 365 * DAY), self.path.read_text(encoding="utf-8"))
        self.assertEqual(NOW, self.state()["releases"][R]["unanswered_since"])
        self.assertEqual(NOW if asker == SELF_UPDATE else None,
                         self.state().get("self_update_unanswered_since"))
        self.expect(UNREACHABLE, asker, None, day=13)
        self.expect(GO, asker, None, day=14)


# From release to release -------------------------------------------------------------------------------------------


Taken = tuple[int, str]     # a day and the release


def version_of(release: str) -> str:
    return f"{release}-0caramos1"


class ReleasesTests(Gate):
    """Launchpad keeps only the newest caramos-ota, so the computer asks about another release each time one is out."""

    def ask_about(self, expected: tuple[bool, str], asker: str, release: str, percent: int | None, day: float) -> None:
        self.expect(expected, asker, percent, version_of(release), release=release, day=day)

    def test_releases_that_come_faster_than_fourteen_days(self) -> None:
        for release, day in (("1.7.1", 0), ("1.7.2", 5), ("1.7.3", 10), ("1.7.3", 13)):
            self.ask_about(UNREACHABLE, SELF_UPDATE, release, None, day)
            if release == "1.7.3":
                self.ask_about(UNREACHABLE, PACKAGES, release, None, day)
                self.ask_about(UNREACHABLE, HANDOVER, release, None, day)
        self.ask_about(GO, SELF_UPDATE, "1.7.3", None, 14)
        rollout.up_to_date(state_file=self.path)
        self.ask_about(GO, PACKAGES, "1.7.3", None, 14)
        self.ask_about(UNREACHABLE, HANDOVER, "1.7.3", None, 14)
        self.ask_about(UNREACHABLE, HANDOVER, "1.7.3", None, 23)
        self.ask_about(GO, HANDOVER, "1.7.3", None, 24)
        self.ask_about(UNREACHABLE, SELF_UPDATE, "1.7.4", None, 16)
        self.ask_about(UNREACHABLE, SELF_UPDATE, "1.7.4", None, 29)
        self.ask_about(GO, SELF_UPDATE, "1.7.4", None, 30)

    def updates(self, releases: list[Taken], days: int) -> tuple[list[Taken], list[Taken]]:
        """The days on which caramos-ota and its packages took a release, for a computer that checks every day and never
        gets an answer. The packages of a release are on the PPA until the next one is out."""

        engine = packages = ""
        engine_days, package_days = [], []
        for day in range(days):
            newest = [release for out, release in releases if out <= day][-1]
            if engine != newest and self.decide(SELF_UPDATE, None, version_of(newest), day=day).go:
                engine = newest
                engine_days.append((day, newest))
            if engine == newest:
                rollout.up_to_date(state_file=self.path)
                if packages != engine and self.decide(PACKAGES, None, version_of(engine), day=day).go:
                    packages = engine
                    package_days.append((day, engine))
        return engine_days, package_days

    def test_a_series_of_releases_updates_the_machine(self) -> None:
        engine, packages = self.updates([(day, f"1.7.{day}") for day in range(0, 60, 3)], 60)
        self.assertEqual([(14, "1.7.12"), (29, "1.7.27"), (44, "1.7.42"), (59, "1.7.57")], engine)
        self.assertEqual(engine, packages)

    def test_the_releases_of_autumn_2026(self) -> None:
        """CaramOS's own 43 releases from 05/10 to 16/12/2026 (debian/changelog). With 14 days for each release, this
        computer would have taken none of them."""

        out = [(date(2026, month, day), release) for month, day, names in (
            (10, 5, "1.0.18 1.0.19"), (10, 6, "1.0.20"), (10, 14, "1.3.0"), (10, 17, "1.3.1"), (10, 19, "1.3.2"),
            (10, 22, "1.3.3"), (11, 5, "1.3.4"), (11, 6, "1.3.5"), (11, 7, "1.3.6"), (11, 9, "1.3.7"),
            (11, 11, "1.3.8"), (11, 12, "1.3.9"), (11, 17, "1.3.10 1.3.11"), (11, 19, "1.4.0"),
            (11, 23, "1.5.0 1.5.1"), (11, 25, "1.5.2"), (11, 27, "1.5.2.1 1.5.2.2 1.5.2.3"),
            (11, 29, "1.5.2.4 1.5.2.5"), (11, 30, "1.5.2.6 1.5.2.7"), (12, 2, "1.5.2.8 1.5.2.9 1.5.2.10"),
            (12, 3, "1.5.3.1 1.5.4 1.5.4.1"), (12, 4, "1.5.4.2 1.5.4.3"), (12, 5, "1.5.4.4"), (12, 8, "1.5.4.5"),
            (12, 11, "1.5.4.6 1.5.4.7"), (12, 13, "1.5.4.8 1.5.4.9"), (12, 15, "1.5.4.10 1.5.4.11 1.5.4.12"),
        ) for release in names.split()]
        self.assertEqual(43, len(out))
        first = out[0][0]
        engine, packages = self.updates([((day - first).days, release) for day, release in out], 90)
        self.assertEqual([(date(2026, 10, 19), "1.3.2"), (date(2026, 11, 5), "1.3.4"), (date(2026, 11, 20), "1.4.0"),
                          (date(2026, 12, 7), "1.5.4.4"), (date(2026, 12, 22), "1.5.4.12")],
                         [(first + timedelta(day), release) for day, release in engine])
        self.assertEqual(engine, packages)

    def test_a_usable_answer_starts_the_self_updates_count_again(self) -> None:
        self.ask_about(UNREACHABLE, SELF_UPDATE, R, None, 0)
        self.ask_about(WAIT, SELF_UPDATE, R, 5, 10)
        for day in range(11, 25):
            self.ask_about(WAIT, SELF_UPDATE, R, None, day)
        self.ask_about(GO, SELF_UPDATE, R, None, 25)

    def test_only_the_self_update_moves_its_count(self) -> None:
        def count() -> int | None:
            return self.state().get("self_update_unanswered_since")

        for asker in (PACKAGES, HANDOVER):
            self.decide(asker, None)
            self.assertIsNone(count())
        self.decide(SELF_UPDATE, None, day=1)
        for asker in (PACKAGES, HANDOVER):
            for percent in (None, 5, 0, 100):
                self.decide(asker, percent, day=2)
                self.assertEqual(NOW + DAY, count())
        self.decide(SELF_UPDATE, 5, day=3)
        self.assertIsNone(count())

    def test_a_stop_then_a_phased_release_then_silence(self) -> None:
        self.ask_about(WAIT, SELF_UPDATE, "1.7.1", 0, 0)
        self.ask_about(WAIT, SELF_UPDATE, "1.7.2", 5, 3)
        for day in range(4, 18):
            self.ask_about(WAIT, SELF_UPDATE, "1.7.2", None, day)
        self.ask_about(GO, SELF_UPDATE, "1.7.2", None, 18)

    def test_a_stop_then_silence_then_a_release(self) -> None:
        self.ask_about(WAIT, SELF_UPDATE, "1.7.1", 0, 0)
        for day in range(1, 20):
            self.ask_about(WAIT, SELF_UPDATE, "1.7.1", None, day)
        self.ask_about(GO, SELF_UPDATE, "1.7.2", None, 20)

    def test_a_stop_after_the_engine_went_ahead_holds_its_packages(self) -> None:
        self.ask_about(UNREACHABLE, SELF_UPDATE, R, None, 0)
        self.ask_about(GO, SELF_UPDATE, R, None, 14)
        self.ask_about(WAIT, PACKAGES, R, 0, 14)
        self.ask_about(WAIT, PACKAGES, R, None, 40)

    def test_packages_wait_after_an_error(self) -> None:
        self.write("garbage")
        self.expect(GO, SELF_UPDATE, None, warns=True)
        self.expect(UNREACHABLE, PACKAGES, None)
        self.assertNotIn("let_through", self.state()["releases"][R])
        self.fresh()
        self.expect(WAIT, PACKAGES, 5)
        self.expect(GO, SELF_UPDATE, None, group=GateError("x"), warns=True)
        self.assertNotIn("let_through", self.state()["releases"][R])
        self.expect(WAIT, PACKAGES, None)


# The file ----------------------------------------------------------------------------------------------------------


NOT_THE_FORM = (
    "", "garbage", "{", "[]", "null", "\x00" * 200, "[" * 100_000, "{}", '{"schema": 2, "releases": {}}',
    '{"schema": true, "releases": {}}', '{"schema": 1}', '{"schema": 1, "releases": []}',
    '{"schema": 1, "releases": {"1.7.0.2": 5}}',
    *(json.dumps({"schema": 1, "releases": {R: fields}}) for fields in (
        {"asked": "1766371200"}, {"asked": -1}, {"asked": 1.5}, {"percent": "5"}, {"percent": True}, {"percent": 101},
        {"percent": None}, {"unanswered_since": float("nan")}, {"unanswered_since": None}, {"let_through": 1})),
    '{"schema": 1, "releases": {}, "self_update_unanswered_since": "yesterday"}',
    '{"schema": 1, "releases": {}, "waiting": "rollout"}',
    '{"schema": 1, "releases": {}, "waiting": {"release": "1.7.0"}}',
)


class FileTests(Gate):
    def test_what_is_written(self) -> None:
        self.decide(SELF_UPDATE, 5)
        self.decide(SELF_UPDATE, None, day=1)
        rollout.remember_wait(R, "rollout", state_file=self.path)
        self.assertEqual({"schema": 1, "self_update_unanswered_since": NOW + DAY,
                          "releases": {R: {"asked": NOW + DAY, "percent": 5, "unanswered_since": NOW + DAY}},
                          "waiting": {"release": R, "reason": "rollout"}}, self.state())
        self.assertEqual(0o644, self.path.stat().st_mode & 0o777)
        self.decide(SELF_UPDATE, None, day=15)
        self.assertIs(True, self.state()["releases"][R]["let_through"])
        self.decide(PACKAGES, 5, day=16)
        self.assertEqual({R: {"asked": NOW + 16 * DAY, "percent": 5}}, self.state()["releases"])
        self.assertEqual(["rollout.json"], [entry.name for entry in self.path.parent.iterdir()])

    def test_a_field_of_a_later_version_is_kept(self) -> None:
        self.write('{"schema": 1, "later": 1, "releases": {"1.7.0.2": {"percent": 0, "later": 2}}}')
        self.expect(WAIT, SELF_UPDATE, None)
        self.assertEqual((1, 2), (self.state()["later"], self.state()["releases"][R]["later"]))

    def test_a_broken_file_opens_the_self_update_once(self) -> None:
        for text in NOT_THE_FORM:
            with self.subTest(text[:80]):
                self.fresh()
                self.write(text)
                self.expect(GO, SELF_UPDATE, 5, warns=True)
                self.assertEqual(text, self.corrupt.read_text(encoding="utf-8"))
                self.expect(WAIT, PACKAGES, 5)
                self.expect(WAIT, SELF_UPDATE, 5)

    def test_a_broken_file_and_silence(self) -> None:
        self.write("garbage")
        self.expect(GO, SELF_UPDATE, None, warns=True)
        self.expect(UNREACHABLE, SELF_UPDATE, None, day=1)
        self.assertEqual(NOW + DAY, self.state()["self_update_unanswered_since"])
        self.expect(UNREACHABLE, SELF_UPDATE, None, day=14)
        self.expect(GO, SELF_UPDATE, None, day=15)

    def test_a_folder_in_its_place(self) -> None:
        self.path.mkdir(parents=True)
        self.expect(GO, SELF_UPDATE, 5, warns=True)
        self.expect(WAIT, SELF_UPDATE, 5)

    def test_a_file_that_cannot_be_written(self) -> None:
        self.decide(SELF_UPDATE, 5)
        self.decide(SELF_UPDATE, 0, "1.7.0.1-0caramos1")
        before = self.path.read_text(encoding="utf-8")
        for failing in ("mkstemp", "replace"):
            holder = rollout.tempfile if failing == "mkstemp" else rollout.os
            with self.subTest(failing), mock.patch.object(holder, failing, side_effect=OSError(28, "No space left")):
                self.expect(WAIT, SELF_UPDATE, 5)
                self.expect(GO, SELF_UPDATE, None, warns=True)
                self.expect(UNREACHABLE, PACKAGES, 5, warns=True)
                self.expect(GO, PACKAGES, 100)
                self.expect(WAIT, SELF_UPDATE, 0)
                self.expect(WAIT, SELF_UPDATE, None, "1.7.0.1-0caramos1", release="1.7.0.1", group=0)
                rollout.remember_wait(R, "rollout", state_file=self.path)
            self.assertEqual(before, self.path.read_text(encoding="utf-8"))
            self.assertEqual(["rollout.json"], [entry.name for entry in self.path.parent.iterdir()])

    def test_a_full_disk(self) -> None:
        """caramos-ota's own update has the site's answer in hand: only the memory of it is missing, so the computer
        waits for its turn like any other, and the log says what was not written. A file that cannot be read stays an
        error of the gate, and the packages and the handover start on a full disk only at 100%."""

        with mock.patch.object(rollout.tempfile, "mkstemp", side_effect=OSError(28, "No space left")):
            for percent, group, expected in ((1, 1, WAIT), (5, 5, WAIT), (5, 4, GO), (99, 99, WAIT), (99, 98, GO)):
                with self.subTest(percent=percent, group=group):
                    self.expect(expected, SELF_UPDATE, percent, group=group)
                    self.assertEqual(["Rollout 1.7.0.2: the answer was not written down: rollout.json cannot be written "
                                      "(OSError)"], self.warned)
                    self.expect(GO, SELF_UPDATE, percent, group=group, manual=True)
                    for asker in (PACKAGES, HANDOVER):
                        self.expect(UNREACHABLE, asker, percent, group=0, warns=True)
            self.expect(GO, SELF_UPDATE, 5, group=GateError("no group"), warns=True)
            with mock.patch.object(rollout, "log_warn", side_effect=OSError(28, "No space left")):
                self.assertFalse(self.decide(SELF_UPDATE, 5, group=50).go, "the log cannot be written either")
            self.assertFalse(self.path.exists())
            self.write("garbage")
            self.expect(GO, SELF_UPDATE, 5, warns=True)
        # The answer of now counts, not the higher one that the file still has.
        self.fresh()
        self.expect(GO, SELF_UPDATE, 100)
        with mock.patch.object(rollout.tempfile, "mkstemp", side_effect=OSError(28, "No space left")):
            self.expect(WAIT, SELF_UPDATE, 5, group=50)

    def test_a_log_that_cannot_be_written(self) -> None:
        """A full disk stops the log too: that is no error of the gate, and a stop still stops."""

        with mock.patch.object(rollout, "log_info", side_effect=OSError(28, "No space left")), \
                mock.patch.object(rollout, "log_warn", side_effect=OSError(28, "No space left")):
            self.assertFalse(self.decide(SELF_UPDATE, 0).go)
            self.assertFalse(self.decide(SELF_UPDATE, 5, day=1).go)
            self.assertIsNone(rollout.ask(R, opener=mock.Mock(side_effect=TimeoutError())))
            self.write("garbage")
            self.assertTrue(self.decide(SELF_UPDATE, 5, day=2).go)
            rollout.up_to_date(state_file=self.path)

    def test_a_stop_is_written_down_even_after_a_broken_file(self) -> None:
        for text in NOT_THE_FORM:
            with self.subTest(text[:80]):
                self.fresh()
                self.write(text)
                self.expect(WAIT, SELF_UPDATE, 0)
                self.expect(WAIT, SELF_UPDATE, None, day=1)
                self.expect(WAIT, SELF_UPDATE, None, day=30)

    def test_a_stop_is_stronger_than_any_error(self) -> None:
        """Also than a mistake in this module that nobody has seen yet."""

        for name in ("_load", "_note", "_save"):
            with self.subTest(name), mock.patch.object(rollout, name, side_effect=TypeError("a mistake")):
                for asker in ASKERS:
                    self.expect(WAIT, asker, 0, group=0)
                    self.expect(GO, asker, 100)
                    # The site's answer is enough for caramos-ota's own update, when only the memory of it fails.
                    self.expect(GO if asker == SELF_UPDATE else UNREACHABLE, asker, 5, group=0,
                                warns=asker != SELF_UPDATE or name == "_load")
                if name != "_load":
                    self.fresh()
                    self.expect(WAIT, SELF_UPDATE, 5, group=50)

    def test_an_answer_that_raises_does_not_open_a_stopped_release(self) -> None:
        self.expect(WAIT, SELF_UPDATE, 0)
        self.expect(WAIT, SELF_UPDATE, RuntimeError("x"), day=1)

    def test_raising_the_percentage(self) -> None:
        for group, at_5, at_25 in ((3, GO, GO), (10, WAIT, GO), (50, WAIT, WAIT)):
            for asker in ASKERS:
                with self.subTest(group=group, asker=asker):
                    self.fresh()
                    self.expect(at_5, asker, 5, group=group)
                    self.expect(at_25, asker, 25, group=group, day=1)

    def test_at_most_fifty_releases(self) -> None:
        self.decide(HANDOVER, 5, "1.7.0", day=0)
        for number in range(60):
            self.decide(SELF_UPDATE, 0, f"1.8.{number}", day=number / 24)
            if number == 40:
                self.decide(HANDOVER, 5, "1.7.0", day=number / 24)
        self.assertEqual({"1.7.0", *(f"1.8.{number}" for number in range(11, 60))}, set(self.state()["releases"]))

    def test_a_clock_that_was_ahead_does_not_drop_a_stop(self) -> None:
        """Fifty releases asked about "next year" are not newer than the one asked about today."""

        for number in range(50):
            self.decide(SELF_UPDATE, 5, f"1.8.{number}", day=365)
        self.expect(WAIT, SELF_UPDATE, 0)
        self.expect(WAIT, SELF_UPDATE, None, day=30)

    def test_the_wait_is_kept_and_forgotten(self) -> None:
        self.assertIsNone(rollout.waiting(state_file=self.path))
        rollout.forget_wait(state_file=self.path)
        rollout.up_to_date(state_file=self.path)
        self.assertFalse(self.path.exists(), "nothing to forget")

        self.decide(SELF_UPDATE, None)
        rollout.remember_wait(R, "rollout-unreachable", state_file=self.path)
        self.assertEqual((R, "rollout-unreachable"), rollout.waiting(state_file=self.path))
        rollout.remember_wait("1.7.0.3", "rollout", state_file=self.path)
        self.assertEqual(("1.7.0.3", "rollout"), rollout.waiting(state_file=self.path))
        rollout.forget_wait(state_file=self.path)
        self.assertIsNone(rollout.waiting(state_file=self.path))
        self.assertEqual(NOW, self.state()["self_update_unanswered_since"], "a failed install keeps the count")

        rollout.remember_wait(R, "rollout", state_file=self.path)
        rollout.up_to_date(state_file=self.path)
        self.assertEqual({"schema": 1, "releases": {R: {"asked": NOW, "unanswered_since": NOW}}}, self.state())

    def test_it_never_writes_a_file_that_it_would_call_damaged(self) -> None:
        """A caller's mistake must not cost what the computer has heard: a 0% least of all."""

        self.expect(WAIT, SELF_UPDATE, 0)
        before = self.state()
        for release, reason in ((R, None), (None, "rollout"), (R, 5)):
            rollout.remember_wait(release, reason, state_file=self.path)
            self.assertIn("rollout.json was not written", self.warned[-1])
            self.assertEqual(before, self.state())
        self.expect(WAIT, SELF_UPDATE, None, day=1)

    def test_reading_the_wait_leaves_a_broken_file_to_the_gate(self) -> None:
        """The daily count reads it before the self-update asks: the gate must still see that the file was broken."""

        self.write("garbage")
        self.assertIsNone(rollout.waiting(state_file=self.path))
        self.assertFalse(self.corrupt.exists())
        self.expect(GO, SELF_UPDATE, 5, warns=True)

    def test_none_of_them_raises(self) -> None:
        for text in NOT_THE_FORM:
            for call in (rollout.waiting, rollout.forget_wait, rollout.up_to_date,
                         lambda state_file: rollout.remember_wait(R, "rollout", state_file=state_file)):
                self.fresh()
                self.write(text)
                call(state_file=self.path)
        with mock.patch.object(rollout, "STATE_FILE", self.path.parent / "file/rollout.json"):
            (self.path.parent / "file").write_text("not a folder", encoding="utf-8")
            self.assertIsNone(rollout.waiting())
            rollout.remember_wait(R, "rollout")
            rollout.forget_wait()
            rollout.up_to_date()
            self.assertTrue(rollout.decide(VERSION, asker=SELF_UPDATE, answer=lambda _release: None).go)

    def test_nothing_secret_is_written(self) -> None:
        """Neither the file nor the log (help requests attach it) says which computer this is, or its group."""

        log = self.path.parent.parent / "ota.log"
        clone = MADE_UP["clones"][1]     # group 66
        with contextlib.redirect_stderr(io.StringIO()) as shown, \
                mock.patch.object(logging_utils, "_log_file", log), \
                mock.patch.object(rollout, "log_info", logging_utils.log_info), \
                mock.patch.object(rollout, "log_warn", logging_utils.log_warn), \
                mock.patch.object(stats, "machine_id", return_value=MADE_UP["machine_id"]), \
                mock.patch.object(machine, "permanent_mac", return_value=clone):
            files = ""
            log.parent.mkdir(parents=True)
            for asker in ASKERS:
                for percent in (100, 0, None, 5, 70, None, None):
                    for manual in (False, True):
                        for day in (0, 20):
                            rollout.decide(VERSION, asker=asker, manual=manual, answer=lambda _release: percent,
                                           state_file=self.path, now=NOW + day * DAY)
                            files += self.path.read_text(encoding="utf-8")
                self.write("garbage")
                rollout.decide(VERSION, asker=asker, answer=lambda _release: 5, state_file=self.path)
                with mock.patch.object(machine, "permanent_mac", side_effect=OSError(f"{clone} 66")):
                    rollout.decide(VERSION, asker=asker, answer=lambda _release: 5, state_file=self.path)
                with mock.patch.dict(os.environ, {rollout.BUCKET_ENV: "166"}):
                    rollout.decide(VERSION, asker=asker, answer=lambda _release: 5, state_file=self.path)
                files += self.path.read_text(encoding="utf-8")
                rollout.up_to_date(state_file=self.path)
        lines = [line.split("] ", 1)[1] for line in (log.read_text(encoding="utf-8") + shown.getvalue()).splitlines()]
        self.assertGreater(len(lines), 80)
        written = files + "\n".join(lines)
        for secret in (MADE_UP["machine_id"], clone, clone.replace(":", ""), "bucket 66", "bucket: 66"):
            self.assertNotIn(secret, written)
        self.assertNotRegex(written, r"\b1?66\b")


# Random computers --------------------------------------------------------------------------------------------------


# With a site that is silent for good: 13 days for the packages alone (caramos-ota had gone ahead because of an error),
# and then a release, whose 14 days are for both.
LONGEST_BEHIND = 28


class Computer:
    """A random computer over some months: days off, holidays, installs that fail, a clock that jumps, a state file that
    breaks, a full disk; and a site that answers, or not, with percentages that rise, fall and stop a release. It calls
    the gate as cli.py and own_apps.py do: the self-update asks about the newest caramos-ota, the packages about the
    installed one, the handover about one release.

    ask() judges each decision by what this computer lived through (`heard`, `silent_since`), not by the state file."""

    def __init__(self, seed: int, folder: Path) -> None:
        self.r = random.Random(seed)
        self.path = folder / f"{seed}.json"
        self.group = self.r.randrange(100)
        self.site = self.r.choice(("silent", "flaky", "outages", "good"))
        self.off = self.r.choice((0, 0, 0.15, 0.5, 0.85))        # days switched off
        self.fails = self.r.choice((0, 0.1, 0.5))                # installs that fail
        self.trouble = self.r.choice((0, 0, 0.03))               # days with a new clock, a broken file, a full disk
        self.pace = self.r.choice((2, 5, 9, 30))                 # days from one release to the next
        self.time = 0                                            # real time, in seconds
        self.clock = 0                                           # what the computer's clock is off by
        self.site_up = True
        self.calm = self.full = self.handed_over = False
        self.rows: dict[str, int] = {}
        self.out: list[str] = []
        self.engine = self.packages = ""
        self.lose_the_file(broken=False)
        self.release()
        self.handover = self.out[0]

    def lose_the_file(self, broken: bool) -> None:
        self.broken = broken
        self.heard: dict[str, int] = {}                          # release: the last usable answer
        self.silent_since: dict[tuple[str, str], int] = {}       # (who, about what): the clock at the first silence
        self.let_through: set[str] = set()                       # caramos-ota went ahead with it after 14 days

    def release(self) -> None:
        self.out.append(f"1.7.{len(self.out)}")
        self.rows[self.out[-1]] = self.r.choice((5, 5, 25, 100, 0))

    def mkstemp(self, *arguments, **options) -> tuple[int, str]:
        if self.full:
            raise OSError(28, "No space left on device")
        return MKSTEMP(*arguments, **options)

    # What happens around it.

    def world(self) -> None:
        r = self.r
        if r.random() < 1 / self.pace:
            self.release()
        self.full = False
        if self.calm:
            self.rows = dict.fromkeys(self.rows, 100)
            return
        for release in self.rows:
            if r.random() < 0.1:
                self.rows[release] = r.choice((0, 0, 5, 25, 60, 100))
        if self.site == "outages" and r.random() < 0.06:
            self.site_up = not self.site_up
        if r.random() < 0.01:
            self.time += 20 * DAY                                # a school's holidays
        if r.random() < self.trouble:
            self.clock = r.choice((0, 0, r.randint(-400 * DAY, 400 * DAY), self.clock - r.randint(0, 3 * DAY)))
        if r.random() < self.trouble:
            self.damage()
        self.full = r.random() < self.trouble

    def damage(self) -> None:
        if not self.path.exists():
            return
        text = self.path.read_text(encoding="utf-8")
        broken = self.r.choice((None, "", "garbage", text[:len(text) // 2], text.replace('"asked": ', '"asked": -')))
        self.lose_the_file(broken=broken is not None)
        if broken is None:
            self.path.unlink()
        else:
            self.path.write_text(broken, encoding="utf-8")

    def answer(self, release: str) -> int | None:
        if self.site == "silent":
            return None
        chance = 1.0 if self.calm else {"flaky": 0.3, "outages": float(self.site_up), "good": 0.97}[self.site]
        return self.rows[release] if self.r.random() < chance else None

    # What it does.

    def ask(self, asker: str, release: str) -> bool:
        said, now = self.answer(release), self.time + self.clock
        own = (asker, "" if asker == SELF_UPDATE else release)
        of_release = ((PACKAGES, release), (HANDOVER, release))  # whoever asks starts this count, or ends it
        if self.full:                                            # nothing of today is remembered
            before = dict(self.heard), dict(self.silent_since), set(self.let_through)
        silent = self.silent_since
        for key, since in silent.items():
            silent[key] = min(since, now)                        # the clock was set back
        if said is None:
            for key in {own, *of_release} if not self.broken else ():
                silent.setdefault(key, now)
        else:
            self.heard[release] = said
            self.let_through.discard(release)
            for key in {own, *of_release}:
                silent.pop(key, None)
        last = self.heard.get(release)

        if last == 0:
            right = False                                        # a stop, whatever else is true
        elif said == 100:
            right = True
        elif self.full and not self.broken and asker == SELF_UPDATE and said is not None:
            right = self.group < said                            # the answer is in hand, though it is not written down
        elif self.broken or self.full:
            right = asker == SELF_UPDATE
            if said is not None and not self.full:
                del self.heard[release]                          # the next check starts with a fresh file
        elif said is None and last != 100 and now - silent[own] >= 14 * DAY:
            right = True
            if asker == SELF_UPDATE:
                self.let_through.add(release)
        else:
            right = last is not None and (last == 100 or self.group < last) or (
                asker == PACKAGES and release in self.let_through)

        decision = rollout.decide(version_of(release), asker=asker, answer=lambda _release: said,
                                  bucket=lambda: self.group, state_file=self.path, now=NOW + now)
        self.broken = False
        if self.full:
            self.heard, self.silent_since, self.let_through = before
        assert decision.go == right, (asker, release, said, last, now, silent, decision)
        return decision.go

    def installs(self) -> bool:
        return self.calm or self.r.random() >= self.fails

    def check(self) -> None:
        newest = self.out[-1]
        if self.engine != newest:
            if self.ask(SELF_UPDATE, newest):
                rollout.forget_wait(state_file=self.path)
                if self.installs():
                    self.engine = newest
            else:
                rollout.remember_wait(newest, "rollout", state_file=self.path)
        if self.engine == newest:
            rollout.up_to_date(state_file=self.path)
            self.broken = False                                  # moved aside: the next one to ask finds none
            if not self.full:
                self.silent_since.pop((SELF_UPDATE, ""), None)
        if self.engine and self.packages != self.engine and self.ask(PACKAGES, self.engine):
            if self.engine == newest and self.installs():        # the PPA has only the newest packages
                self.packages = self.engine
        if self.engine and not self.handed_over:
            self.handed_over = self.ask(HANDOVER, self.handover) and self.installs()

    def live(self, days: int, *, calm: bool = False) -> int:
        """That many days. The most days in a row at whose end something was old, though its release was not stopped."""

        self.calm = calm
        behind = most = 0
        for _day in range(days):
            self.world()
            if calm or self.r.random() >= self.off:
                self.check()
            if self.engine == self.packages == self.out[-1]:
                behind = 0
            elif self.heard.get(self.out[-1]) != 0:
                behind += 1
            most = max(most, behind)
            self.time += DAY if calm else self.r.randint(DAY // 2, DAY * 3 // 2)
        return most


MKSTEMP = tempfile.mkstemp


class RandomComputersTests(unittest.TestCase):
    COMPUTERS = range(20, 30)       # ten that together meet every rule but 1, 5 and 10

    def test_no_stop_is_broken_and_nobody_stays_behind(self) -> None:
        """Computer.ask judges every decision. After some months the trouble ends: the computer is on every day, and the
        site answers, or stays silent for good while releases go on. From then on it is never behind for long."""

        reasons: Counter[tuple[bool, str]] = Counter()
        real = rollout.decide

        def decide(*arguments, **more) -> Decision:
            decision = real(*arguments, **more)
            reasons[decision.go, re.sub(r"[0-9]+%.*|\(.*", "", decision.why)] += 1
            return decision

        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {rollout.URL_ENV: NOWHERE}), \
                mock.patch.object(rollout, "log_info", len), mock.patch.object(rollout, "log_warn", len), \
                mock.patch.object(rollout.os, "fsync", id), mock.patch.object(rollout, "decide", decide):
            for seed in self.COMPUTERS:
                computer = Computer(seed, Path(folder))
                with self.subTest(seed=seed), mock.patch.object(rollout.tempfile, "mkstemp", computer.mkstemp):
                    computer.live(80)
                    computer.pace = min(computer.pace, 5)
                    self.assertLessEqual(computer.live(30, calm=True), LONGEST_BEHIND)
        self.assertEqual(13, len(reasons), reasons)


if __name__ == "__main__":
    unittest.main()
