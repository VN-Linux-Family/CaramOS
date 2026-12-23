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
import os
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
    """The made-up site, named by CARAMOS_RELEASE_LANDING, and the token file that upload.py reads."""

    with FakeLanding(rows) as landing, \
            mock.patch.dict(os.environ, {rollout_row.ENVIRONMENT: landing.url}), \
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
    def test_1_7_0_makes_no_row(self):
        self.assertIsNone(rollout_row.handover_release(TOP), "1.7.0 has no handover")

    def test_reading_the_constant(self):
        other = "def run(context):\n    pass\n"
        self.assertIsNone(rollout_row.handover_release(self.tree("1.7.0-0caramos1", {"20270101_x": other})))
        self.assertIsNone(rollout_row.handover_release(self.tmp / "nothing"))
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

    def test_a_rebuild_during_a_rollout(self):
        for rows in ({"1.7.1": 5}, {"1.7.1": 25}, {"1.7.1": 100}, {}):
            with self.subTest(rows=rows), site(dict(rows)) as landing:
                self.ensure(landing, rebuild=True)
                self.assertEqual(([r.path for r in landing.requests], landing.created),
                                 ([f"{rollout_row.ROLLOUT}?release=1.7.1"], []), "GET only, never a POST")
                self.assertNotIn("authorization", landing.requests[0].headers, "the token stays home")
                self.assertEqual(landing.rows, rows, "a rebuild never makes a row")
        with site({"1.7.1": 0}) as landing, self.assertRaisesRegex(rollout_row.RowError, "stopped"):
            self.ensure(landing, rebuild=True)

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
                        self.ensure(landing, rebuild=True)
                    self.assertEqual(landing.requests, [], "nothing is asked without a good token file")

    def test_the_site_breaks(self):
        for mode in ("error", "silent", "html", "not-found", "redirect", "big"):
            with self.subTest(mode=mode), site() as landing:
                landing.mode = mode
                with self.assertRaises(rollout_row.RowError):
                    self.ensure(landing)
                self.assertNotIn(rollout_row.ROLLOUT.replace("rollout", "moved"), [r.path for r in landing.requests])
                self.assertFalse([r for r in landing.requests if r.path.startswith("/moved")], "no redirect followed")
                self.assertEqual(landing.created, [])

    def test_a_redirect_is_not_followed(self):
        # The made-up site's /moved answers well: a client that follows the redirect would go on.
        for rebuild in (False, True):
            with self.subTest(rebuild=rebuild), site({"1.7.1": 5}) as landing:
                landing.mode = "redirect"
                with self.assertRaisesRegex(rollout_row.RowError, "redirect"):
                    self.ensure(landing, rebuild=rebuild)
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

    def job(self, archive: str = ppa.MAIN, version: str = "1.7.1-0caramos1", folder: str = "caramos-ota") -> upload.Job:
        return upload.Job(folder, folder, version, frozenset({folder}), archive, None, "a" * 40)

    def before(self, job: upload.Job, tree: Path) -> str:
        with site(token_file=self.token_file) as landing, contextlib.redirect_stdout(io.StringIO()):
            self.landing = landing
            upload.row_before_dput(job, tree)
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
        self.assertEqual(self.before(self.job(version="1.7.1.1-0caramos1"), tree).requests, [])

    def test_a_fixed_handover_has_its_own_row(self):
        tree = self.tree("1.7.1.1-0caramos1", {STEP: step_text("1.7.1.1")})
        with site({"1.7.1": 0}, token_file=self.token_file) as landing, contextlib.redirect_stdout(io.StringIO()):
            upload.row_before_dput(self.job(version="1.7.1.1-0caramos1"), tree)
            self.assertEqual((landing.created, landing.rows), (["1.7.1.1"], {"1.7.1": 0, "1.7.1.1": 5}))

    def test_a_rebuild_asks_only(self):
        tree = self.tree("1.7.1-0caramos1", {STEP: step_text("1.7.1")})
        landing = self.before(self.job(version="1.7.1-0caramos2"), tree)
        self.assertEqual((landing.created, [r.path for r in landing.requests]),
                         ([], [f"{rollout_row.ROLLOUT}?release=1.7.1"]))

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

    def setUp(self) -> None:
        super().setUp()
        base.change(self.repo, {"packages/caramos-ky-so/debian/changelog": base.changelog("caramos-ky-so", self.ky_so),
                                MIGRATION: step_text("1.7.0")})
        self.launchpad.entries[(ppa.TEST, "caramos-ky-so")] = []
        self.set_up_world()
        self.launchpad.put(ppa.TEST, "caramos-ky-so", self.ky_so, commit=self.head)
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

    def test_check_only_makes_no_row(self):
        with site(token_file=self.token_file) as landing:
            code, out = self.main("--check-only")
        self.assertEqual((code, landing.requests), (0, []), out)


class Rebuild(Upload):
    """caramos-ky-so built again while its handover release is out."""

    ky_so = "0.1.2-0caramos2"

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
