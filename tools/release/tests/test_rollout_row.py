"""rollout_row.py and its place in upload.py and release.py: a handover release gets its 5% row before anything of it is
uploaded (docs/caramos-1.7-packages/plan-phase-4a-release.md, Task 5; TC-ROL-18).

The site is caramos-ota's tests/fake_landing.py on 127.0.0.1; the token is a made-up one in a temporary file. No test
reaches the real site or reads anybody's token.
"""

from __future__ import annotations

import contextlib
import dataclasses
import importlib.util
import io
import itertools
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ppa
import release
import rollout_row
import upload

from tests import test_release
from tests import test_upload as base

TOP = base.TOP
setUpModule, tearDownModule = base.setUpModule, base.tearDownModule
TOKEN = "made-up-token-0123456789abcdefghijklmnopqrstuvwxyz"
KEY = "0123456789ABCDEF"
STEP = "20270105100000_hand_over_to_packages"
MIGRATION = f"{rollout_row.MIGRATIONS}/{STEP}/migration.py"


def _fake_landing():
    name = "caramos_ota_tests_fake_landing"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, TOP / "packages/caramos-ota/tests/fake_landing.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


FakeLanding = _fake_landing().FakeLanding


def step_text(release_number: str) -> str:
    return f'"""The handover."""\n\nHANDOVER_RELEASE = "{release_number}"\n\n\ndef run(context):\n    pass\n'


@contextlib.contextmanager
def site(rows: dict[str, int] | None = None, *, token: str | None = TOKEN, token_file: Path | None = None):
    """The made-up site, named by CARAMOS_RELEASE_LANDING, and the token file that upload.py reads. The proxy that is
    set answers nobody: a site on 127.0.0.1 is asked without it."""

    with FakeLanding(rows) as landing, \
            mock.patch.dict(os.environ, {rollout_row.ENVIRONMENT: landing.url, "no_proxy": "",
                                         "http_proxy": "http://127.0.0.1:9"}), \
            mock.patch.object(rollout_row, "TIMEOUT", 0.5), mock.patch.object(rollout_row, "POLL", 0.01):
        landing.token = token
        if token_file is not None:
            with mock.patch.object(rollout_row, "TOKEN_FILE", token_file):
                yield landing
        else:
            yield landing


def posts(landing) -> list:
    return [request for request in landing.requests if request.path == rollout_row.ROLLOUT]


class Folder(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="caramos-row-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.token_file = self.tmp / "rollout-token"
        self.token_file.write_text(TOKEN + "\n")
        self.token_file.chmod(0o600)

    def tree(self, ota: str, steps: dict[str, str]) -> Path:
        tree = self.tmp / f"tree-{len(list(self.tmp.iterdir()))}"
        files = {upload.OTA_CHANGELOG: base.changelog("caramos-ota", ota),
                 **{f"{rollout_row.MIGRATIONS}/{name}/migration.py": text for name, text in steps.items()}}
        for name, text in files.items():
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            (tree / name).write_text(text)
        return tree


class HandoverRelease(Folder):
    def test_the_step_of_this_tree_is_found(self):
        """Not found, its release would go out without a row: open to every computer at once."""

        self.assertRegex(rollout_row.handover_release(TOP) or "none", r"\A1\.7(\.[0-9]+){1,2}\Z")

    def test_where_the_migrations_are(self):
        """With another folder no release would ever be a handover, and nobody would notice."""

        self.assertTrue(list((TOP / rollout_row.MIGRATIONS).glob("*/migration.py")), "the migrations have moved")
        for tree in (self.tmp / "nothing", self.tree("1.7.1-0caramos1", {})):
            with self.subTest(tree=tree.name), self.assertRaisesRegex(rollout_row.RowError, "no migration.py below"):
                rollout_row.handover_release(tree)

    def test_reading_the_constant(self):
        other = "def run(context):\n    pass\n"
        self.assertIsNone(rollout_row.handover_release(self.tree("1.7.0-0caramos1", {"20270101_x": other})))
        for text, wanted in ((step_text("1.7.1"), "1.7.1"),
                             ('HANDOVER_RELEASE: str = "1.7.1.2"\n', "1.7.1.2"),
                             ('HANDOVER_RELEASE = "1.7.1"\nraise SystemExit(9)\n', "1.7.1"),
                             ('def run(context):\n    HANDOVER_RELEASE = "1.7.1"\n', None),
                             ("# HANDOVER_RELEASE is not set here\n", None)):
            with self.subTest(text=text):
                tree = self.tree("1.7.0-0caramos1", {STEP: text, "20270101_x": other})
                self.assertEqual(rollout_row.handover_release(tree), wanted)

    def test_what_is_no_release(self):
        for text in ('HANDOVER_RELEASE = "1.7.x"\n', 'HANDOVER_RELEASE = "1.7.1-0caramos1"\n',
                     "HANDOVER_RELEASE = 171\n", 'HANDOVER_RELEASE = "1.7." + "1"\n', 'HANDOVER_RELEASE = None\n',
                     "HANDOVER_RELEASE = (\n"):
            with self.subTest(text=text), self.assertRaises(rollout_row.RowError):
                rollout_row.handover_release(self.tree("1.7.0-0caramos1", {STEP: text}))

    def test_two_handovers(self):
        tree = self.tree("1.7.1-0caramos1", {STEP: step_text("1.7.1"), "20270201_again": step_text("1.7.2")})
        with self.assertRaisesRegex(rollout_row.RowError, "2 migrations"):
            rollout_row.handover_release(tree)


class EnsureRow(Folder):
    def ensure(self, landing, release_number: str = "1.7.1", **options) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            rollout_row.ensure_row(release_number, self.token_file, landing.url, **options)

    def test_created(self):
        with site() as landing:
            self.ensure(landing)
            self.assertEqual((landing.created, landing.rows), (["1.7.1"], {"1.7.1": 5}))
            request = posts(landing)[0]
            self.assertEqual(request.headers["authorization"], f"Bearer {TOKEN}")
            self.ensure(landing)  # a second run: 409 with 5
            self.assertEqual(landing.created, ["1.7.1"])

    def test_the_row_must_be_seen(self):
        with site() as landing:
            landing.lag = 3
            self.ensure(landing)
            self.assertEqual(len([r for r in landing.requests if "release=" in r.path]), 4)
        clock = [0.0]
        with site() as landing:
            landing.lag = 10 ** 6
            with self.assertRaisesRegex(rollout_row.RowError, "does not give 5% yet"):
                self.ensure(landing, clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + 7))
            self.assertGreater(clock[0], rollout_row.WAIT - 1)

    def test_existing_row(self):
        for percent, words in ((0, "stopped"), (25, "25%"), (100, "100%")):
            with self.subTest(percent=percent), site({"1.7.1": percent}) as landing:
                with self.assertRaisesRegex(rollout_row.RowError, words):
                    self.ensure(landing)
                self.assertEqual((landing.created, landing.rows["1.7.1"]), ([], percent))

    def test_after_the_release(self):
        for rows in ({"1.7.1": 5}, {"1.7.1": 25}, {"1.7.1": 100}, {}):
            with self.subTest(rows=rows), site(dict(rows)) as landing:
                self.ensure(landing, released=True)
                self.assertEqual(([r.path for r in landing.requests], landing.created),
                                 ([f"{rollout_row.ROLLOUT}?release=1.7.1"], []), "GET only, never a POST")
                self.assertNotIn("authorization", landing.requests[0].headers, "the token stays home")
                self.assertEqual(landing.rows, rows, "no row is made any more")
        with site({"1.7.1": 0}) as landing, self.assertRaisesRegex(rollout_row.RowError, "stopped"):
            self.ensure(landing, released=True)

    def test_wrong_token(self):
        with site(token="another-token-of-the-deployment-0123456789") as landing:
            with self.assertRaisesRegex(rollout_row.RowError, "refused the token.*401"):
                self.ensure(landing)
            self.assertEqual(landing.created, [])

    def test_token_file(self):
        def missing():
            self.token_file.unlink()

        def empty():
            self.token_file.write_text("\n  \n")

        def readable():
            self.token_file.chmod(0o644)

        def link():
            target = self.tmp / "elsewhere"
            target.write_text(TOKEN)
            target.chmod(0o600)
            self.token_file.unlink()
            self.token_file.symlink_to(target)

        def two_words():
            self.token_file.write_text("one two\n")

        for change, words in ((missing, "there is no"), (empty, "empty"), (readable, "read by others"),
                              (link, "cannot be opened"), (two_words, "does not hold a token")):
            with self.subTest(change=change.__name__):
                self.setUp()
                change()
                with site() as landing:
                    with self.assertRaisesRegex(rollout_row.RowError, words):
                        self.ensure(landing)
                    with self.assertRaisesRegex(rollout_row.RowError, words):
                        self.ensure(landing, released=True)
                    self.assertEqual(landing.requests, [], "nothing is asked without a good token file")
        self.setUp()
        with mock.patch.object(os, "geteuid", return_value=os.geteuid() + 1):
            with self.assertRaisesRegex(rollout_row.RowError, "another user"):
                rollout_row.read_token(self.token_file)

    def test_the_site_breaks(self):
        for mode, released in itertools.product(("error", "silent", "html", "not-found", "redirect", "big", "missing",
                                                 "wrong-type", "other-release"), (False, True)):
            with self.subTest(mode=mode, released=released), site({"1.7.1": 5}) as landing:
                landing.mode = mode
                with self.assertRaises(rollout_row.RowError):
                    self.ensure(landing, released=released)
                self.assertNotIn(rollout_row.ROLLOUT.replace("rollout", "moved"), [r.path for r in landing.requests])
                self.assertFalse([r for r in landing.requests if r.path.startswith("/moved")], "no redirect followed")
                self.assertEqual(landing.created, [])

    def test_a_redirect_is_not_followed(self):
        # The made-up site's /moved answers well: a client that follows the redirect would go on.
        for released in (False, True):
            with self.subTest(released=released), site({"1.7.1": 5}) as landing:
                landing.mode = "redirect"
                with self.assertRaisesRegex(rollout_row.RowError, "redirect"):
                    self.ensure(landing, released=released)
                self.assertFalse([r for r in landing.requests if r.path.startswith("/moved")])

    def test_answers_outside_the_contract(self):
        good = {"schema": 1, "release": "1.7.1", "percent": 5}
        for status, answer in ((200, good), (202, good), (400, good), (201, {**good, "percent": 25}),
                               (201, {**good, "release": "1.7.2"}), (409, {**good, "schema": 2}),
                               (409, {**good, "percent": True}), (201, {"schema": [1]}), (201, {**good, "percent": "5"})):
            with self.subTest(status=status, answer=answer), site() as landing:
                landing.create = lambda authorization, data, answer=(status, answer): answer
                words = "not at 5%" if answer.get("percent") == 25 else "outside the contract"
                with self.assertRaisesRegex(rollout_row.RowError, words):
                    self.ensure(landing)

    def test_the_site_is_the_one_computers_ask(self):
        self.assertEqual(release.LANDING, rollout_row.LANDING + rollout_row.ROLLOUT)
        for name, path in (("stats.py", "/api/active"), ("rollout.py", rollout_row.ROLLOUT)):
            text = (TOP / base.OTA_LIB / name).read_text(encoding="utf-8")
            url = re.search(r'^URL = "(.*?)"', text, re.MULTILINE)[1]
            if url or name != "rollout.py":  # rollout.URL is empty until caramos-ota is connected to the site
                self.assertEqual(url, rollout_row.LANDING + path, name)

    def test_only_the_site_or_127_0_0_1(self):
        for given in ("http://127.0.0.1:8017", "http://127.0.0.1:1"):
            with self.subTest(given=given), mock.patch.dict(os.environ, {rollout_row.ENVIRONMENT: given}):
                self.assertEqual(rollout_row.landing_from_environment(), given)
        for given in ("https://example.invalid", "http://127.0.0.1", "http://127.0.0.1:80/x", "http://localhost:80",
                      "http://127.0.0.1.example.invalid:80", "http://127.0.0.10:80", ""):
            with self.subTest(given=given), mock.patch.dict(os.environ, {rollout_row.ENVIRONMENT: given}):
                with self.assertRaisesRegex(rollout_row.RowError, rollout_row.ENVIRONMENT):
                    rollout_row.landing_from_environment()
        with mock.patch.dict(os.environ):
            os.environ.pop(rollout_row.ENVIRONMENT, None)
            self.assertEqual(rollout_row.landing_from_environment(), rollout_row.LANDING)
        with self.assertRaisesRegex(rollout_row.RowError, "not the CaramOS site"):
            rollout_row.ensure_row("1.7.1", self.token_file, "https://example.invalid")
        for number in ("1.7.1~test3", "1.7.1-0caramos1", ""):
            with self.subTest(number=number), self.assertRaises(rollout_row.RowError):
                rollout_row.ensure_row(number, self.token_file, "http://127.0.0.1:9")


class BeforeDput(Folder):
    """row_before_dput: which upload makes a row."""

    def setUp(self) -> None:
        super().setUp()
        self.tags: dict[tuple[str, str], str] = {}

    def job(self, archive: str = ppa.MAIN, version: str = "1.7.1-0caramos1", folder: str = "caramos-ota") -> upload.Job:
        return upload.Job(folder, folder, version, frozenset({folder}), archive, None, "a" * 40)

    def world(self, *entries: tuple[str, dict]) -> upload.World:
        """A world whose main PPA has had these versions of caramos-ota: (version, what else Launchpad says). Its
        repository has the files in self.tags, {(tag, path): text}."""

        def git(*args: str) -> str:
            tag, _, path = args[1].removeprefix("refs/tags/").partition(":")
            if args[0] != "show" or (tag, path) not in self.tags:
                raise upload.GitFailed("fatal: invalid object name")
            return self.tags[tag, path]

        launchpad = base.Launchpad({"caramos-ota": ("caramos-ota",)})
        for version, facts in (("1.6.0-0caramos1", {}), *entries):
            launchpad.put(ppa.MAIN, "caramos-ota", version, **facts)
        return upload.World(launchpad=launchpad, github=None, git=git, run=None, now=None, ask=None)

    def before(self, job: upload.Job, tree: Path, *entries: tuple[str, dict]):
        with site(token_file=self.token_file) as landing, contextlib.redirect_stdout(io.StringIO()) as out:
            self.landing, self.out = landing, out
            upload.row_before_dput(job, tree, self.world(*entries))
        return landing

    def test_the_handover(self):
        tree = self.tree("1.7.1-0caramos1", {STEP: step_text("1.7.1")})
        for job in (self.job(), self.job(folder="caramos-ky-so", version="0.1.2")):
            with self.subTest(job=job.source):
                self.assertEqual(self.before(job, tree).created, ["1.7.1"])

    def test_test_uploads_make_no_row(self):
        tree = self.tree("1.7.1~test3-0caramos1", {STEP: step_text("1.7.1")})
        self.assertEqual(self.before(self.job(ppa.TEST, "1.7.1~test3-0caramos1"), tree).requests, [])
        tree = self.tree("1.7.1-0caramos1", {STEP: step_text("1.7.1")})
        self.assertEqual(self.before(self.job(ppa.TEST, "1.7.1~test3-0caramos1"), tree).requests, [])

    def test_a_hotfix_after_the_handover_makes_no_row(self):
        tree = self.tree("1.7.1.1-0caramos1", {STEP: step_text("1.7.1")})
        self.tags = {("v1.7.1", MIGRATION): step_text("1.7.1")}
        out = ("1.7.1-0caramos1", {})
        self.assertEqual(self.before(self.job(version="1.7.1.1-0caramos1"), tree, out).requests, [])
        self.assertIn("no 5% row is made: the handover release is 1.7.1, this is caramos-ota 1.7.1.1-0caramos1",
                      self.out.getvalue())

    def test_a_handover_number_that_was_lost_before_the_ppa(self):
        """1.7.1 was tagged and a fault was found before its caramos-ota was on the main PPA: nobody made its row, and a
        release without one is open to all."""

        tree = self.tree("1.7.1.1-0caramos1", {STEP: step_text("1.7.1")})
        self.tags = {("ota-1.7.1", MIGRATION): step_text("1.7.1")}
        with self.assertRaisesRegex(upload.Refused, "never on the main PPA") as refused:
            self.before(self.job(version="1.7.1.1-0caramos1"), tree)
        self.assertIn("it has to be 1.7.1.1", str(refused.exception))
        self.assertEqual(self.landing.requests, [])

    def test_a_number_that_nobody_set(self):
        """The release that brings the step says another number: it would go to every computer at once, without a row."""

        without = {("ota-1.7.0", MIGRATION): '"""Another step."""\n'}
        other = {("ota-1.7.0", MIGRATION): step_text("1.6.9")}
        for number, tags, words in (("1.7.2", {}, "a later release than this one"), ("1.7.0", {}, "no tag ota-1.7.0"),
                                    ("1.7.0", without, "no tag ota-1.7.0"), ("1.7.0", other, "no tag ota-1.7.0")):
            self.tags = tags
            tree = self.tree("1.7.1-0caramos1", {STEP: step_text(number)})
            with self.subTest(number=number, tags=tags), self.assertRaisesRegex(upload.Refused, words) as refused:
                self.before(self.job(), tree)
            self.assertIn(f"HANDOVER_RELEASE in {MIGRATION} has to be 1.7.1", str(refused.exception))
            self.assertEqual(self.landing.requests, [])

    def test_a_number_left_from_a_trial(self):
        for ota in ("1.7.1-0caramos1", "1.7.1~test3-0caramos1"):
            tree = self.tree(ota, {STEP: step_text("1.7.1~test3")})
            with self.subTest(ota=ota), self.assertRaisesRegex(upload.Refused, "HANDOVER_RELEASE is 1.7.1~test3, left"):
                self.before(self.job(), tree)
            self.assertEqual(self.landing.requests, [])
            self.assertEqual(self.before(self.job(ppa.TEST, "1.7.1~test3-0caramos1"), tree).requests, [])

    def test_a_fixed_handover_has_its_own_row(self):
        tree = self.tree("1.7.1.1-0caramos1", {STEP: step_text("1.7.1.1")})
        with site({"1.7.1": 0}, token_file=self.token_file) as landing, contextlib.redirect_stdout(io.StringIO()):
            upload.row_before_dput(self.job(version="1.7.1.1-0caramos1"), tree, self.world(("1.7.1-0caramos1", {})))
            self.assertEqual((landing.created, landing.rows), (["1.7.1.1"], {"1.7.1": 0, "1.7.1.1": 5}))

    def test_whether_the_release_is_out(self):
        """Launchpad says it: caramos-ota of the release was on the main PPA, whatever became of it. The revision of
        the package does not."""

        tree = self.tree("1.7.1-0caramos1", {STEP: step_text("1.7.1")})
        jobs = (self.job(version="1.7.1-0caramos2"), self.job(folder="caramos-ky-so", version="0.1.2"))
        out = [("1.7.1-0caramos1", {})] + [("1.7.1-0caramos1", {"status": status})
                                           for status in ("Superseded", "Deleted", "Obsolete", "Pending")]
        never = [("1.7.0-0caramos1", {}), ("1.7.1~test3-0caramos1", {}), ("1.7.1.1-0caramos1", {"status": "Deleted"})]
        for job in jobs:
            for entry, wanted in [(entry, []) for entry in out] + [(entry, ["1.7.1"]) for entry in never]:
                with self.subTest(job=job.version, entry=entry):
                    landing = self.before(job, tree, entry)
                    self.assertEqual(landing.created, wanted)
                    self.assertEqual(bool(posts(landing)), bool(wanted), "GET only once it is out")

    def test_launchpad_does_not_answer(self):
        tree = self.tree("1.7.1-0caramos1", {STEP: step_text("1.7.1")})
        for version in ("1.7.1-0caramos1", "1.7.1-0caramos2"):
            world = self.world()
            world.launchpad.dead = True
            with self.subTest(version=version), site({"1.7.1": 5}, token_file=self.token_file) as landing:
                with self.assertRaises(ppa.PpaError):
                    upload.row_before_dput(self.job(version=version), tree, world)
                self.assertEqual(landing.requests, [], "nobody guesses")

    def test_launchpad_is_asked_anew(self):
        """The answers of the checks may be hours old by now: gpg waited for a passphrase."""

        tree, world = self.tree("1.7.1-0caramos1", {STEP: step_text("1.7.1")}), self.world()
        with site(token_file=self.token_file) as landing, contextlib.redirect_stdout(io.StringIO()):
            upload.row_before_dput(self.job(), tree, world)
            world.launchpad.put(ppa.MAIN, "caramos-ota", "1.7.1-0caramos1")
            landing.rows["1.7.1"] = 25
            upload.row_before_dput(self.job(version="1.7.1-0caramos2"), tree, world)
            self.assertEqual((landing.created, landing.rows), (["1.7.1"], {"1.7.1": 25}))

    def test_a_refusal_names_the_package(self):
        tree = self.tree("1.7.1-0caramos1", {STEP: step_text("1.7.1")})
        self.token_file.unlink()
        with self.assertRaisesRegex(upload.Refused, "caramos-ota 1.7.1-0caramos1 is not sent: there is no"):
            self.before(self.job(), tree)


class Upload(base.Sending, base.Case):
    """upload.py with a handover release 1.7.0 in its repository: caramos-ky-so 0.1.2 to the main PPA."""

    archive = ppa.MAIN
    folder = "caramos-ky-so"
    n = None
    ota = "1.7.0-0caramos1"
    ky_so = "0.1.2"
    out: tuple[str, ...] = ()  # the builds of caramos-ota 1.7.0 that the main PPA has had

    def setUp(self) -> None:
        super().setUp()
        base.change(self.repo, {"packages/caramos-ky-so/debian/changelog": base.changelog("caramos-ky-so", self.ky_so),
                                MIGRATION: step_text("1.7.0")})
        self.launchpad.entries[(ppa.TEST, "caramos-ky-so")] = []
        self.set_up_world()
        self.launchpad.put(ppa.TEST, "caramos-ky-so", self.ky_so, commit=self.head)
        for version in self.out:
            self.launchpad.put(ppa.MAIN, "caramos-ota", version)
        self.answer = self.ky_so
        self.token_file = self.tmp / "rollout-token"
        self.token_file.write_text(TOKEN + "\n")
        self.token_file.chmod(0o600)
        self.at_dput: list[list[str]] = []

    def _do(self, command: list[str], cwd: Path, environment: dict[str, str]) -> int:
        if command[0] == "dput":
            self.at_dput.append(list(self.landing.created))
        return super()._do(command, cwd, environment)

    def run_with(self, rows: dict[str, int] | None = None, **options) -> tuple[int, str]:
        (self.cache / "sent").unlink(missing_ok=True)  # each run as if the last dput were long ago
        with site(rows, token_file=self.token_file, **options) as landing:
            self.landing = landing
            self.did.clear()
            code, out = self.main("--key", KEY)
        return code, out

    def assert_not_sent(self, code: int, out: str, *words: str) -> None:
        self.assertEqual((code, self.programs(), self.sent), (1, ["make", "debsign"], []), out)
        self.assertIn("is not sent", out)
        for word in words:
            self.assertIn(word, out)
        self.assert_nothing_left()

    def test_error_then_silence_then_created(self):
        """TC-ROL-18: twice nothing is sent and the reason is printed; the third time the row comes before dput."""

        for mode, words in (("error", "HTTP 500"), ("silent", "no answer")):
            with self.subTest(mode=mode):
                with site(token_file=self.token_file) as landing:
                    landing.mode = mode
                    self.landing = landing
                    self.did.clear()
                    code, out = self.main("--key", KEY)
                self.assert_not_sent(code, out, words)
        code, out = self.run_with()
        self.assertEqual(code, 0, out)
        self.assertEqual((self.programs(), self.at_dput), (["make", "debsign", "dput"], [["1.7.0"]]))
        self.assertEqual(self.landing.rows, {"1.7.0": 5})
        self.assertEqual(len(self.sent), 1)

    def test_existing_row(self):
        code, out = self.run_with({"1.7.0": 5})
        self.assertEqual((code, len(self.sent), self.landing.created), (0, 1, []), out)
        for percent, words in ((0, "stopped"), (25, "25%"), (100, "100%")):
            with self.subTest(percent=percent):
                self.sent.clear()
                code, out = self.run_with({"1.7.0": percent})
                self.assert_not_sent(code, out, words)
                self.assertEqual(self.landing.rows, {"1.7.0": percent})

    def test_wrong_token(self):
        code, out = self.run_with(token="the-token-of-the-deployment-0123456789")
        self.assert_not_sent(code, out, "401")

    def test_token_file(self):
        for how in ("missing", "empty", "644"):
            with self.subTest(how=how):
                self.token_file.write_text(TOKEN)
                self.token_file.chmod(0o600)
                if how == "missing":
                    self.token_file.unlink()
                elif how == "empty":
                    self.token_file.write_text("")
                else:
                    self.token_file.chmod(0o644)
                code, out = self.run_with()
                self.assert_not_sent(code, out, str(self.token_file))
                self.assertEqual(self.landing.requests, [])

    def test_the_token_is_never_shown(self):
        outputs = []
        for rows, token in (({}, TOKEN), ({}, "another-token-of-the-deployment-0123"), ({"1.7.0": 0}, TOKEN),
                            ({"1.7.0": 5}, TOKEN)):
            code, out = self.run_with(rows, token=token)
            outputs.append(out)
            for command, _, environment in self.did:
                self.assertNotIn(TOKEN, " ".join(command))
                self.assertNotIn(TOKEN, " ".join(f"{name}={value}" for name, value in environment.items()))
        self.assertTrue(outputs[0] and self.sent)
        for out in outputs:
            self.assertNotIn(TOKEN, out)
            self.assertNotIn(TOKEN[:12], out)
        for text in (TOKEN + " x", "é" + TOKEN):
            self.token_file.write_text(text)
            with self.assertRaises(rollout_row.RowError) as caught:
                rollout_row.read_token(self.token_file)
            self.assertNotIn(TOKEN[:12], str(caught.exception))
        with site(token="another-token-of-the-deployment-0123") as landing:
            self.token_file.write_text(TOKEN)
            with self.assertRaises(rollout_row.RowError) as caught, contextlib.redirect_stdout(io.StringIO()):
                rollout_row.ensure_row("1.7.0", self.token_file, landing.url)
            self.assertNotIn(TOKEN[:12], str(caught.exception))
            self.assertNotIn(TOKEN[:12], repr(caught.exception.__cause__) + repr(caught.exception.__context__))

    def test_launchpad_falls_silent_before_the_row(self):
        def dead(*_):
            self.launchpad.dead = True
        with mock.patch.object(upload, "_still_free", dead):
            code, out = self.run_with({"1.7.0": 5})
        self.assertEqual((code, self.programs()), (2, ["make", "debsign"]), out)
        self.assertEqual((self.sent, self.landing.requests), ([], []))
        self.assertIn("no answer", out)
        self.assert_nothing_left()

    def test_check_only_makes_no_row(self):
        with site(token_file=self.token_file) as landing:
            code, out = self.main("--check-only")
        self.assertEqual((code, landing.requests), (0, []), out)


class Rebuild(Upload):
    """caramos-ky-so built again while its handover release is out."""

    ky_so = "0.1.2-0caramos2"
    out = ("1.7.0-0caramos1",)

    def test_a_rebuild_during_a_rollout(self):
        for rows in ({"1.7.0": 5}, {"1.7.0": 25}, {"1.7.0": 100}, {}):  # {}: the row deleted after 100%
            with self.subTest(rows=rows):
                self.sent.clear()
                code, out = self.run_with(dict(rows))
                self.assertEqual((code, len(self.sent)), (0, 1), out)
                self.assertEqual([r.path for r in self.landing.requests], [f"{rollout_row.ROLLOUT}?release=1.7.0"])
                self.assertEqual((self.landing.created, self.landing.rows), ([], rows))
        self.sent.clear()
        code, out = self.run_with({"1.7.0": 0})
        self.assert_not_sent(code, out, "stopped")

    # The cases of a first upload do not hold for a rebuild.
    test_error_then_silence_then_created = test_existing_row = test_wrong_token = None
    test_the_token_is_never_shown = None


class Chain(test_release.Case):
    """release.py with a handover release: the row comes before the first dput of the chain, and every dput asks."""

    def setUp(self) -> None:
        super().setUp()
        base.change(self.repo, {MIGRATION: step_text("1.7.0")})
        self.fresh_world()
        self.token_file = self.tmp / "rollout-token"
        self.token_file.write_text(TOKEN)
        self.token_file.chmod(0o600)

    def test_the_row_comes_before_the_first_dput(self):
        self.add_plugin()
        seen: list[tuple[str, list[str]]] = []
        send = self._send
        self._send = lambda job, changes, world: (seen.append((job.source, list(self.landing_.created))),
                                                  send(job, changes, world))[1]
        with site(token_file=self.token_file) as landing:
            self.landing_ = landing
            code, out = self.upload()
        self.assertEqual(code, 0, out)
        self.assertEqual(seen, [(PLUGIN, ["1.7.0"]), ("caramos-artwork", ["1.7.0"]), ("caramos-desktop", ["1.7.0"]),
                                ("caramos-ota", ["1.7.0"])])
        self.assertEqual(len(posts(landing)), 4, "asked before every dput")

    def rebuild_both(self) -> None:
        """v1.7.0 is tagged and its adoption tables are in main, so caramos-ota and caramos-desktop go up together."""

        released = self.head
        base.git(self.repo, "tag", "v1.7.0")
        paths = {folder: f"packages/{folder}/debian/changelog" for folder in ("caramos-ota", "caramos-desktop")}
        base.change(self.repo, {**{path: base.changelog(folder, "1.7.0-0caramos2") + (self.repo / path).read_text()
                                   for folder, path in paths.items()}, **test_release.Tag.TABLES})
        self.fresh_world()
        self.github.answers["git/ref/tags/v1.7.0"] = {"object": {"type": "commit", "sha": released}}
        self.github.answers["git/ref/tags/ota-1.7.0-2"] = {"object": {"type": "commit", "sha": self.head}}
        self.launchpad.put(ppa.MAIN, "caramos-artwork", "0.1")

    def test_a_rebuild_that_is_the_first_upload_gets_the_row(self):
        self.rebuild_both()  # nothing of 1.7.0 was ever sent: the first run stopped at the row
        with site(token_file=self.token_file) as landing:
            code, out = self.upload()
        self.assertEqual((code, landing.created, landing.rows), (0, ["1.7.0"], {"1.7.0": 5}), out)

    def test_a_rebuild_before_caramos_ota_was_ever_out(self):
        self.rebuild_both()
        self.launchpad.put(ppa.MAIN, "caramos-desktop", "1.7.0-0caramos1", build="Failed to build")
        with site({"1.7.0": 100}, token_file=self.token_file):
            code, out = self.upload()
        self.assertEqual((code, self.sent), (1, []), out)
        self.assertIn("100%", out)

    def test_a_single_package_with_a_revision_of_its_own(self):
        dock = "xfce4-docklike-plugin"
        base.change(self.repo, {f"packages/{dock}/debian/changelog": base.changelog(dock, "0.4.2-0caramos3"),
                                f"packages/{dock}/debian/control": base.control(dock, dock)})
        self.launchpad.binaries[dock] = (dock,)
        self.fresh_world()
        self.launchpad.put(ppa.MAIN, dock, "0.4.2-0caramos2")
        self.launchpad.put(ppa.TEST, dock, "0.4.2-0caramos3", commit=self.head)
        rows = []
        send = self._send
        self._send = lambda job, changes, world: (rows.append((job.source, dict(landing.rows))),
                                                  send(job, changes, world))[1]
        with site(token_file=self.token_file) as landing:
            code, out = self.upload()
        self.assertEqual((code, rows[0]), (0, (dock, {"1.7.0": 5})), out)

    def test_a_row_stopped_on_the_way(self):
        def stop_after_desktop(job, changes, world):
            send(job, changes, world)
            if job.source == "caramos-desktop":
                self.landing_.rows["1.7.0"] = 0
        send, self._send = self._send, stop_after_desktop
        with site(token_file=self.token_file) as landing:
            self.landing_ = landing
            code, out = self.upload()
        self.assertEqual(code, 1, out)
        self.assertEqual(self.sources(), ["caramos-artwork", "caramos-desktop"])
        self.assertIn("stopped", out)

    def test_without_the_row_nothing_goes(self):
        self.token_file.unlink()
        with site(token_file=self.token_file):
            code, out = self.upload()
        self.assertEqual((code, self.sent), (1, []), out)
        self.assertIn("rollout-token", out)


PLUGIN = test_release.PLUGIN


class ChainChecksItsProgram(test_release.Case):
    """M5 of Task 15's report: release.py calls build and send itself, so it asks what upload.main asks."""

    def test_a_changed_program_asks_nothing(self):
        base.change(self.repo, {"tools/release/upload.py": "# a check\n"})
        self.fresh_world()
        (self.repo / "tools/release/upload.py").write_text("# another check\n")
        for args in ((), ("--check-only",)):
            with self.subTest(args=args):
                code, out = self.upload(*args)
                self.assertIn("tools/release/upload.py", out)
                if args:
                    self.assertIn("warning: ", out)
                else:
                    self.assertEqual((code, self.questions, self.built, self.sent), (1, [], [], []), out)
        code, out = self.run_release("tag", "1.7.0")
        self.assertEqual((code, self.questions, self.pushed), (1, [], []), out)
        self.assertIn("tools/release/upload.py", out)


if __name__ == "__main__":
    unittest.main()
