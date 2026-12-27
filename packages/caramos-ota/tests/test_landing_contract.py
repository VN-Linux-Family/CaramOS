"""The check of a CaramOS site against the contract (landing_contract.py), run on the made-up site: that one keeps the
contract, so what the rollout tests see is what the real site must do; and the check sees every way it breaks."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import fake_landing
import landing_contract
from caramos_ota import auto_update, rollout, stats
from fake_landing import FakeLanding

HERE = Path(__file__).resolve().parent
ROW = ("1.7.0.2", 5)


class Contract(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.object(landing_contract, "SECONDS", 30)    # a busy build machine breaks no rule
        patcher.start()
        self.addCleanup(patcher.stop)


class ContractTests(Contract):
    def test_the_fake_landing_keeps_the_contract(self) -> None:
        with FakeLanding(dict([ROW])) as landing:
            self.assertEqual([], landing_contract.problems(landing.url, ROW, reports=True))
            self.assertEqual(list(landing_contract.CODES), [report["wait"] for report in landing.reports if "wait" in report])
            self.assertEqual([more for _, more in landing_contract.FIELDS],
                             [{name: report[name] for name in ("series", "up", "upgrade") if name in report}
                              for report in landing.reports if "wait" not in report])

    def test_the_check_sees_a_broken_offer(self) -> None:
        with FakeLanding(dict([ROW])) as landing:
            for offer in ({"percent": 101}, {"look": 1}, {"volunteers": None}, {"to": "3"}, {"schema": 2}):
                with self.subTest(offer):
                    landing.offer = offer
                    self.assertEqual(["the offer of CaramOS 2: not the expected form"],
                                     landing_contract.problems(landing.url, ROW, reports=False))

    def test_the_check_sees_a_broken_landing(self) -> None:
        with mock.patch.object(landing_contract, "SECONDS", 0.3), FakeLanding(dict([ROW])) as landing:
            for mode in fake_landing.MODES[1:]:
                with self.subTest(mode):
                    landing.mode = mode
                    self.assertNotEqual([], landing_contract.problems(landing.url, ROW, reports=False))

    def test_the_check_names_the_rule(self) -> None:
        with FakeLanding({ROW[0]: 6}) as landing:
            self.assertEqual(['the release 1.7.0.2: "percent" is 6, not 5'],
                             landing_contract.problems(landing.url, ROW, reports=False))
            landing.mode = "redirect"
            self.assertIn("the release 1.7.0.2: status 302, a redirect, which caramos-ota does not follow",
                          landing_contract.problems(landing.url, ROW, reports=False))
            landing.mode = "missing"
            self.assertIn('a release without a row: no "percent"',
                          landing_contract.problems(landing.url, ROW, reports=False))

    def test_a_site_that_is_not_there(self) -> None:
        with FakeLanding() as landing:
            gone = landing.url
        self.assertEqual(1, len(landing_contract.problems(gone, ROW, reports=True)))

    def test_a_proxy_in_the_environment_is_not_asked(self) -> None:
        """A builder may have one, for the packages it fetches: 127.0.0.1 means another computer there."""

        proxies = {name: "http://127.0.0.1:9" for name in ("http_proxy", "HTTP_PROXY", "all_proxy")}
        for given, meanwhile in (({}, "127.0.0.1"), ({"no_proxy": "example.org"}, "example.org,127.0.0.1"),
                                 ({"NO_PROXY": "example.org"}, "example.org,127.0.0.1")):
            with self.subTest(given), mock.patch.dict(os.environ, {**proxies, **given}):
                for name in {"no_proxy", "NO_PROXY"} - set(given):
                    os.environ.pop(name, None)
                before = dict(os.environ)
                with FakeLanding(dict([ROW])) as landing:
                    self.assertEqual(meanwhile, os.environ["no_proxy"])
                    self.assertEqual([], landing_contract.problems(landing.url, ROW, reports=False))
                self.assertEqual(before, dict(os.environ))

    def test_no_reports_to_the_real_site(self) -> None:
        with mock.patch.object(landing_contract, "_fetch", side_effect=AssertionError("a request")):
            for url in ("https://caramos.vietnamlinuxfamily.net", "https://CaramOS.VietnamLinuxFamily.net./x",
                        "https://www.caramos.vietnamlinuxfamily.net:443/"):
                with self.subTest(url), self.assertRaises(ValueError):
                    landing_contract.problems(url, ROW, reports=True)
            with redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit) as end:
                landing_contract.main(["https://caramos.vietnamlinuxfamily.net", "1.7.0.2", "5", "--reports"])
            self.assertEqual(2, end.exception.code)
            self.assertIn("no reports to caramos.vietnamlinuxfamily.net", said.getvalue())

    def test_reports_to_another_address_need_a_second_word(self) -> None:
        """A preview may write into the database of the real site: someone has to look first."""

        preview = "https://a-preview.example"
        with mock.patch.object(landing_contract, "_fetch", side_effect=AssertionError("a request")):
            for url in (preview, "http://localhost:8787", "https://127.0.0.1.example", "http://127.0.0.2"):
                with self.subTest(url), self.assertRaisesRegex(ValueError, "database"):
                    landing_contract.problems(url, ROW, reports=True)
            with self.assertRaisesRegex(ValueError, "no reports to caramos.vietnamlinuxfamily.net"):
                landing_contract.problems("https://" + landing_contract.REAL_SITE, ROW, reports=True, own_database=True)
            with redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit) as end:
                landing_contract.main([preview, "1.7.0.2", "5", "--reports"])
            self.assertEqual(2, end.exception.code)
            self.assertIn("--own-database", said.getvalue())

        with mock.patch.object(landing_contract, "_fetch", return_value=(204, {}, b"")) as fetch, \
                redirect_stdout(io.StringIO()):
            landing_contract.main([preview, "1.7.0.2", "5"])
            self.assertNotIn("/api/active", str(fetch.call_args_list))
            landing_contract.main([preview, "1.7.0.2", "5", "--reports", "--own-database"])
            self.assertEqual(len(landing_contract.CODES) + len(landing_contract.FIELDS),
                             str(fetch.call_args_list).count("/api/active"))

    def test_the_help_says_to_look_at_the_database_first(self) -> None:
        with redirect_stdout(io.StringIO()) as said, self.assertRaises(SystemExit):
            landing_contract.main(["--help"])
        words = " ".join(said.getvalue().split())
        self.assertIn("check first which database this address writes to", words)
        self.assertIn("check first which database", " ".join(landing_contract.__doc__.split()))

    def test_as_a_program(self) -> None:
        with FakeLanding(dict([ROW])) as landing, redirect_stdout(io.StringIO()) as said:
            self.assertEqual(0, landing_contract.main([landing.url, "1.7.0.2", "5", "--reports"]))
            self.assertIn("The site keeps the contract.", said.getvalue())
            self.assertIn("statistics page", said.getvalue())
            self.assertEqual(1, landing_contract.main([landing.url, "1.7.0.2", "25"]))
            self.assertIn('"percent" is 5, not 25', said.getvalue())

    def test_the_check_and_the_engine_agree(self) -> None:
        """The check and the made-up site stand alone (the author of the real one runs them), so they repeat these."""

        self.assertEqual((auto_update.ROLLOUT, auto_update.ROLLOUT_UNREACHABLE, auto_update.NOT_PUBLISHED,
                          auto_update.NOT_DOWNLOADED, auto_update.PPA_DISABLED, auto_update.HELD,
                          auto_update.BOOT_FAT, auto_update.HALF_INSTALLED, stats.UP_BYHAND),
                         landing_contract.CODES)
        self.assertEqual(stats.ACCEPTED, landing_contract.ACCEPTED)
        self.assertEqual(rollout.MAX_BYTES, landing_contract.MAX_BYTES)
        self.assertEqual(landing_contract.NO_ROW, rollout.release_of(landing_contract.NO_ROW))
        for release in landing_contract.BAD_RELEASES:
            with self.subTest(release):
                self.assertIsNone(fake_landing.RELEASE.fullmatch(release))
                self.assertIsNone(rollout.RELEASE.fullmatch(release))


class ProgramTests(Contract):
    """fake_landing.py as it runs on a test VM."""

    def test_the_site_of_a_test_vm(self) -> None:
        with tempfile.TemporaryDirectory() as folder, fake_landing.no_proxy():
            rows, log, out = (Path(folder) / name for name in ("rows.json", "reports.jsonl", "out"))
            rows.write_text('{"mode": "ok", "rows": {"1.7.0~test5": 5}}', encoding="utf-8")
            with out.open("wb") as handle:
                site = subprocess.Popen(
                    [sys.executable, "-I", str(HERE / "fake_landing.py"), "--port", "0", "--rows", str(rows),
                     "--log", str(log)], stdout=handle)
            try:
                url = self.address(out)
                self.assertEqual([], landing_contract.problems(url, ("1.7.0~test5", 5), reports=False))
                self.assertFalse(log.exists(), "the log holds reports, nothing else")
                rows.write_text('{"mode": "ok", "rows": {"1.7.0~test5": 25}}', encoding="utf-8")
                self.assertEqual([], landing_contract.problems(url, ("1.7.0~test5", 25), reports=False))
                for broken in ('{"mode": "html"}', "half a fi", '{"rows": []}', "[]"):
                    with self.subTest(broken):
                        rows.write_text(broken, encoding="utf-8")
                        self.assertIn("the release 1.7.0~test5: ",
                                      landing_contract.problems(url, ("1.7.0~test5", 25), reports=False)[0])
                report = {"id": "00", "wait": "rollout"}
                urllib.request.urlopen(urllib.request.Request(
                    url + "/api/active", data=json.dumps(report).encode(), method="POST"), timeout=30).close()
                self.assertEqual([report], [json.loads(line) for line in log.read_text().splitlines()])
                self.assertIn('/api/rollout?release=1.7.0~test5 {"', out.read_text(encoding="utf-8"))
            finally:
                site.terminate()
                site.wait(30)

    def address(self, out: Path) -> str:
        """The first line that the program prints."""

        end = time.monotonic() + 30
        while "\n" not in out.read_text(encoding="utf-8"):
            self.assertLess(time.monotonic(), end, "the made-up site did not start")
            time.sleep(0.05)
        url = out.read_text(encoding="utf-8").splitlines()[0]
        self.assertRegex(url, r"^http://127\.0\.0\.1:[0-9]+$")
        return url


if __name__ == "__main__":
    unittest.main()
