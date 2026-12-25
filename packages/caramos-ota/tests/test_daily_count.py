"""The daily count of CaramOS computers in use (caramos_ota.stats): once a day the daily check sends an id that changes
every day, the version, the edition, where the computer is used (home, a Computer Lab or CaramOS Business, with a
group id that changes every day) and why a newer version waits, nothing else; off with /etc/caramos-ota/stats.conf
STATS=no or `caramos-ota --stats off`. Never the real address in these tests: a fake sender, or a server on 127.0.0.1;
and never this computer's network cards: a made-up address."""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import auto_update, cli, machine, stats, trial
from host_files import keep_host_files_out

setUpModule = keep_host_files_out   # noqa: N816 - the engine never reads the host's /etc/caramos-release

MACHINE = "0123456789abcdef0123456789abcdef"
MAC = "52:54:00:00:00:01"
ICT = timezone(timedelta(hours=7))


class Sender:
    """Answers like the site would, and keeps what it was given."""

    def __init__(self, status: int = 204, error: Exception | None = None) -> None:
        self.status = status
        self.error = error
        self.calls: list[tuple[str, dict, float]] = []

    def __call__(self, address: str, data: bytes, timeout: float) -> int:
        self.calls.append((address, json.loads(data), timeout))
        if self.error is not None:
            raise self.error
        return self.status


class Folder(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.settings = self.root / "etc/caramos-ota/stats.conf"
        self.last = self.root / "var/lib/caramos-ota/stats.json"
        self.machine = self.root / "etc/machine-id"
        self.machine.parent.mkdir(parents=True)
        self.machine.write_text(MACHINE + "\n", encoding="ascii")
        patcher = mock.patch.dict(os.environ, {"CARAMOS_OTA_STATS_URL": ""})
        patcher.start()
        self.addCleanup(patcher.stop)

    def daily(self, sender: Sender, now: datetime, edition: str = "cinnamon", live: bool = False,
              mac=lambda: MAC, version: str = "1.5.2") -> str:
        with mock.patch.object(stats, "log_info") as self.log:
            return stats.daily(version, edition, now=now, sender=sender, settings=self.settings, last=self.last,
                               machine=self.machine, live=lambda: live, root=self.root,
                               update_state=self.root / "var/lib/caramos-ota/state.json",
                               rollout_file=self.root / "var/lib/caramos-ota/rollout.json", mac=mac)

    def last_try(self, **entry) -> None:
        """state.json with the last automatic try, as auto_update.record writes it."""

        path = self.root / "var/lib/caramos-ota/state.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schema": 2, "auto_update": {"at": "2026-12-04T12:30:00+07:00", **entry}}),
                        encoding="utf-8")


class CountTests(Folder):
    NOW = datetime(2026, 11, 25, 9, 30, tzinfo=ICT)

    def test_what_is_sent(self) -> None:
        sender = Sender()
        self.assertEqual(stats.SENT, self.daily(sender, self.NOW))
        address, data, timeout = sender.calls[0]
        self.assertEqual("https://caramos.vietnamlinuxfamily.net/api/active", address)
        expected = hashlib.sha256(f"{MACHINE}:{MAC}:2026-11-25:caramos-active".encode()).hexdigest()
        self.assertEqual({"id": expected, "version": "1.5.2", "edition": "cinnamon", "setting": "home",
                          "series": "noble"}, data)
        self.assertLessEqual(timeout, 10)
        self.assertEqual({"last_sent": "2026-11-25"}, json.loads(self.last.read_text(encoding="utf-8")))

    def test_a_trial_version_counts_under_its_own_number(self) -> None:
        file = self.root / trial.FILE
        file.parent.mkdir(parents=True)
        for text, counted in (("2.0.0~test2\n", "2.0.0~test2"), ("", "2.0.0"), ("2.0.0", "2.0.0"), ("2.0.0~test2\nx", "2.0.0")):
            with self.subTest(text):
                file.write_text(text, encoding="utf-8")
                self.last.unlink(missing_ok=True)
                sender = Sender()
                self.assertEqual(stats.SENT, self.daily(sender, self.NOW, version="2.0.0"))
                self.assertEqual(counted, sender.calls[0][1]["version"])

    def test_two_clones_send_two_ids(self) -> None:
        """A lab installed from one disk image has one machine-id: the network card tells its computers apart, on every
        day, and each keeps its id through that day."""

        ids = []
        for mac in ("52:54:00:00:00:01", "52:54:00:00:00:02", "52:54:00:00:00:01"):
            self.last.unlink(missing_ok=True)
            sender = Sender()
            with mock.patch.object(machine, "permanent_mac", return_value=mac):    # where the address comes from
                self.assertEqual(stats.SENT, self.daily(sender, self.NOW, mac=None))
            ids.append(sender.calls[0][1]["id"])
        self.assertNotEqual(ids[0], ids[1])
        self.assertEqual(ids[0], ids[2])

    def test_a_card_that_cannot_be_read_still_counts(self) -> None:
        """No card, or an error while reading it: the machine-id alone, as a computer without a card has it."""

        expected = hashlib.sha256(f"{MACHINE}::2026-11-25:caramos-active".encode()).hexdigest()
        for mac in (mock.Mock(return_value=""), mock.Mock(side_effect=RuntimeError("bug"))):
            with self.subTest(mac=mac):
                self.last.unlink(missing_ok=True)
                sender = Sender()
                self.assertEqual(stats.SENT, self.daily(sender, self.NOW, mac=mac))
                self.assertEqual(expected, sender.calls[0][1]["id"])

    def test_no_address_and_no_machine_id_in_the_report(self) -> None:
        """Nor in the log, which help requests attach, nor in the file that keeps the day."""

        broken = mock.Mock(side_effect=OSError(f"{MAC} {MACHINE}"))
        for sender, mac in ((Sender(), lambda: MAC), (Sender(status=500), lambda: MAC),
                            (Sender(error=OSError(f"{MAC} {MACHINE}")), lambda: MAC), (Sender(), broken)):
            with self.subTest(status=sender.status, error=sender.error, mac=mac):
                self.last.unlink(missing_ok=True)
                self.last_try(outcome="skipped", reason="disk", release="1.5.4.1")
                self.daily(sender, self.NOW, mac=mac)
                self.assertTrue(self.log.called)
                left = json.dumps(sender.calls[0][:2]) + repr(self.log.call_args_list)
                left += self.last.read_text(encoding="utf-8") if self.last.exists() else ""
                for text in (MACHINE, MAC, MAC.replace(":", ""), MAC.replace(":", "-")):
                    self.assertNotIn(text, left.lower())
                self.assertEqual({"id", "version", "edition", "setting", "wait", "series"}, set(sender.calls[0][1]))

    def test_a_waiting_update_says_why(self) -> None:
        """1.0.16 computers reported their old version every day (2026-12-04): the reason of the last automatic try
        goes with the count while the version it was for is still newer than this computer's."""

        for entry, wait in (
                ({"outcome": "skipped", "reason": "no-network", "release": "1.5.4.1"}, "no-network"),
                ({"outcome": "skipped", "reason": "in-use", "release": "1.5.4.1"}, "in-use"),
                ({"outcome": "skipped", "reason": "gave-up", "release": "1.5.4.1"}, "gave-up"),
                ({"outcome": "failed", "reason": "", "release": "1.5.4.1"}, "failed")):
            with self.subTest(entry=entry):
                self.last.unlink(missing_ok=True)
                self.last_try(update="1.5.4.1:x", **entry)
                sender = Sender()
                self.assertEqual(stats.SENT, self.daily(sender, self.NOW))
                self.assertEqual(wait, sender.calls[0][1].get("wait"))

    def test_no_reason_once_the_update_is_in_or_unknown(self) -> None:
        state = self.root / "var/lib/caramos-ota/state.json"
        for entry in (
                {"outcome": "skipped", "reason": "no-network", "release": "1.5.2"},     # installed since
                {"outcome": "skipped", "reason": "no-network", "release": "1.3.3"},     # an old try
                {"outcome": "done", "reason": "", "release": "1.5.4.1"},               # installed by the try
                {"outcome": "skipped", "reason": "something new", "release": "1.5.4.1"},
                {"outcome": "skipped", "reason": "no-network", "release": "1.5.4.1 beta"},
                None, "broken"):
            with self.subTest(entry=entry):
                self.last.unlink(missing_ok=True)
                if entry is None:
                    state.unlink(missing_ok=True)
                elif entry == "broken":
                    state.write_text("{not json", encoding="utf-8")
                else:
                    self.last_try(**entry)
                sender = Sender()
                self.assertEqual(stats.SENT, self.daily(sender, self.NOW))
                self.assertNotIn("wait", sender.calls[0][1])

    def held(self, text: str) -> str | None:
        """The reason a computer on 1.5.2 reports, with this in the rollout's state file."""

        path = self.root / "var/lib/caramos-ota/rollout.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.last.unlink(missing_ok=True)
        sender = Sender()
        self.assertEqual(stats.SENT, self.daily(sender, self.NOW))
        self.assertEqual(text, path.read_text(encoding="utf-8"), "only read here")
        return sender.calls[0][1].get("wait")

    def test_a_version_that_waits_its_turn(self) -> None:
        def state(release: str, reason: str) -> str:
            return json.dumps({"schema": 1, "releases": {}, "waiting": {"release": release, "reason": reason}})

        for release, reason, wait in (
                ("1.7.0.2", "rollout", "rollout"),
                ("1.7.0.2", "rollout-unreachable", "rollout-unreachable"),
                ("1.7.0~test5", "rollout", "rollout"),
                ("1.5.2", "rollout", None),          # /etc/caramos-release has reached it
                ("1.5.1", "rollout", None),
                ("1.5.2~test5", "rollout", None),
                ("next", "rollout", None),
                ("1.7.0.2", "in the user's words", None)):
            with self.subTest(release=release, reason=reason):
                self.assertEqual(wait, self.held(state(release, reason)))
        for broken in ("{not json", "[]", "", json.dumps({"schema": 1, "releases": {}, "waiting": "1.7.0.2"})):
            with self.subTest(broken=broken):
                self.assertIsNone(self.held(broken))

    def test_the_last_try_comes_before_the_turn(self) -> None:
        held = json.dumps({"schema": 1, "releases": {}, "waiting": {"release": "1.7.0.2", "reason": "rollout"}})
        self.last_try(outcome="failed", reason="", release="1.7.0.1")
        with mock.patch.dict("sys.modules", {"caramos_ota.rollout": None}):    # a broken gate does not hide it either
            self.assertEqual("failed", self.held(held))
        self.last_try(outcome="done", reason="", release="1.7.0.1")
        self.assertEqual("rollout", self.held(held))
        with mock.patch.dict("sys.modules", {"caramos_ota.rollout": None}):
            self.assertIsNone(self.held(held))

    def begun(self, text: str) -> None:
        """A handover that has begun and not ended: its record (handover.begin)."""

        path = self.root / "var/lib/caramos-ota/handover-begun"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_a_handover_that_was_cut_counts_at_the_version_before(self) -> None:
        """caramos-branding has written the new number into /etc/caramos-release, but the step has not ended (R23)."""

        self.begun(json.dumps({"schema": 1, "release": "1.5.2", "from": "1.5.1"}))
        self.last_try(outcome="failed", reason="", release="1.5.2")
        sender = Sender()
        self.assertEqual(stats.SENT, self.daily(sender, self.NOW))
        self.assertEqual(("1.5.1", "failed"), (sender.calls[0][1]["version"], sender.calls[0][1].get("wait")))

        done = self.root / "var/lib/caramos/handover-done"
        done.parent.mkdir(parents=True)
        done.write_text("", encoding="utf-8")
        self.last.unlink()
        self.assertEqual(stats.SENT, self.daily(sender, self.NOW))
        self.assertEqual("1.5.2", sender.calls[1][1]["version"], "the step has ended")

    def test_a_handover_whose_version_before_is_unknown_is_not_counted(self) -> None:
        for text in ("{", json.dumps({"schema": 1, "release": "1.5.2"}),
                     *(json.dumps({"schema": 1, "from": value}) for value in ("", "x", 7, None))):
            with self.subTest(text=text):
                self.begun(text)
                sender = Sender()
                self.assertEqual(stats.HANDING_OVER, self.daily(sender, self.NOW))
                self.assertEqual([], sender.calls)
                self.assertFalse(self.last.exists(), "the next check counts it")

    def test_a_broken_handover_module_does_not_stop_the_count(self) -> None:
        """The record alone answers then; without what it says, the number that the computer has."""

        self.last_try(outcome="failed", reason="", release="1.5.2")
        for record, expected in (("{", ("1.5.2", None)),
                                 (json.dumps({"schema": 1, "from": "1.5.1"}), ("1.5.1", "failed"))):
            with self.subTest(record=record):
                self.begun(record)
                self.last.unlink(missing_ok=True)
                sender = Sender()
                with mock.patch.dict("sys.modules", {"caramos_ota.handover": None}):
                    self.assertEqual(stats.SENT, self.daily(sender, self.NOW))
                self.assertEqual(expected, (sender.calls[0][1]["version"], sender.calls[0][1].get("wait")))

    def test_the_version_and_the_reason_in_every_state_of_a_handover(self) -> None:
        """The computer goes from 1.5.1 to 1.5.2, the release that hands over. The version (R23) and the reason (F8)
        come from two places and have to say one thing: never the new version before the step has ended, and never the
        reason of a try that was for the version before."""

        def tried(outcome: str, reason: str = "", release: str = "1.5.2") -> dict[str, str]:
            return {"outcome": outcome, "reason": reason, "release": release}

        old_failure = tried("failed", release="1.5.1")
        for state, installed, begun, done, last, expected in (
                ("waits before anything began", "1.5.1", False, False, tried("skipped", "half-installed"),
                 ("1.5.1", "half-installed")),
                ("not tried yet, the version before had failed once", "1.5.1", False, False, old_failure,
                 ("1.5.1", None)),
                ("cut before caramos-branding", "1.5.1", True, False, tried("running"), ("1.5.1", None)),
                ("cut before caramos-branding, begun by hand", "1.5.1", True, False, old_failure, ("1.5.1", None)),
                ("cut after caramos-branding", "1.5.2", True, False, tried("running"), ("1.5.1", None)),
                ("cut after caramos-branding, begun by hand", "1.5.2", True, False, old_failure, ("1.5.1", None)),
                ("failed", "1.5.2", True, False, tried("failed"), ("1.5.1", "failed")),
                ("a check repaired the packages, the last part waits for a start", "1.5.2", True, False,
                 tried("skipped", "in-use"), ("1.5.1", "in-use")),
                ("a check repaired the packages, the last part failed", "1.5.2", True, False,
                 tried("skipped", "failed-before"), ("1.5.1", "failed")),
                ("done", "1.5.2", True, True, tried("done"), ("1.5.2", None)),
                ("done, by hand after a try that failed", "1.5.2", False, True, tried("failed"), ("1.5.2", None))):
            with self.subTest(state=state):
                self.last.unlink(missing_ok=True)
                record = self.root / "var/lib/caramos-ota/handover-begun"
                record.unlink(missing_ok=True)
                if begun:
                    self.begun(json.dumps({"schema": 1, "release": "1.5.2", "from": "1.5.1"}))
                marker = self.root / "var/lib/caramos/handover-done"
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.unlink(missing_ok=True)
                if done:
                    marker.write_text("", encoding="utf-8")
                self.last_try(**last)
                sender = Sender()
                # The automatic updates ask the computer itself (/), not this folder.
                with mock.patch("caramos_ota.auto_update.handover_begun", return_value=begun and not done):
                    self.assertEqual(stats.SENT, self.daily(sender, self.NOW, version=installed))
                self.assertEqual(expected, (sender.calls[0][1]["version"], sender.calls[0][1].get("wait")))

    def test_the_reasons_are_the_automatic_updates(self) -> None:
        from caramos_ota import auto_update

        self.last_try(outcome="skipped", reason=auto_update.NO_NETWORK, release="1.5.4.1")
        self.assertEqual("no-network", stats.waiting("1.0.16", self.root / "var/lib/caramos-ota/state.json"))
        self.assertIn("no-network", auto_update.REASONS)

    def test_once_a_day_with_an_id_of_that_day(self) -> None:
        sender = Sender()
        self.daily(sender, self.NOW)
        self.assertEqual(stats.ALREADY, self.daily(sender, self.NOW + timedelta(hours=5)))
        self.assertEqual(1, len(sender.calls))
        self.assertEqual(stats.SENT, self.daily(sender, self.NOW + timedelta(days=1)))
        first, second = (call[1]["id"] for call in sender.calls)
        self.assertNotEqual(first, second, "two days of one computer cannot be linked")
        self.assertEqual(64, len(first))
        self.assertNotIn(MACHINE, json.dumps([call[1] for call in sender.calls]))

    def test_the_day_is_the_utc_day(self) -> None:
        self.assertEqual("2026-11-25", stats.today(datetime(2026, 11, 26, 6, 59, tzinfo=ICT)))
        self.assertEqual("2026-11-26", stats.today(datetime(2026, 11, 26, 7, 0, tzinfo=ICT)))

    def test_a_failure_waits_for_the_next_check(self) -> None:
        for sender in (Sender(error=OSError("no network")), Sender(error=TimeoutError()), Sender(status=500),
                       Sender(status=404)):
            with self.subTest(sender=sender.status):
                self.assertEqual(stats.FAILED, self.daily(sender, self.NOW))
                self.assertFalse(self.last.exists(), "not counted: the next check tries again")
        self.assertEqual(stats.SENT, self.daily(Sender(status=200), self.NOW))

    def test_a_site_that_does_not_know_the_fields_of_the_upgrade_still_counts(self) -> None:
        """The site refuses a whole report for one field that it does not know (400): when it is older than this
        caramos-ota, or was put back, no computer may drop out of the count."""

        class OldSite(Sender):
            def __call__(self, address: str, data: bytes, timeout: float) -> int:
                super().__call__(address, data, timeout)
                known = {"id", "version", "edition", "setting", "role", "org", "wait"}
                return 204 if set(json.loads(data)) <= known else 400

        old = OldSite()
        self.assertEqual(stats.SENT, self.daily(old, self.NOW))
        first, second = (call[1] for call in old.calls)
        self.assertEqual("noble", first.pop("series"))
        self.assertEqual(first, second, "the same report without the new fields")
        self.assertTrue(self.last.exists(), "once a day, as ever")

    def test_a_refused_report_is_sent_once_more_and_only_for_a_400(self) -> None:
        for status, times in ((400, 2), (404, 1), (413, 1), (500, 1), (503, 1)):
            with self.subTest(status):
                sender = Sender(status=status)
                self.assertEqual(stats.FAILED, self.daily(sender, self.NOW))
                self.assertEqual(times, len(sender.calls))
                self.assertFalse(self.last.exists())

    def test_when_nothing_is_sent(self) -> None:
        sender = Sender()
        self.assertEqual(stats.LIVE, self.daily(sender, self.NOW, live=True))
        self.assertEqual(stats.OTHER_DESKTOP, self.daily(sender, self.NOW, edition="other"))
        self.machine.write_text("", encoding="ascii")
        self.assertEqual(stats.NO_ID, self.daily(sender, self.NOW))
        self.assertEqual([], sender.calls)

    def test_the_setting_turns_it_off(self) -> None:
        sender = Sender()
        stats.set_enabled(False, self.settings)
        self.assertEqual(0o644, self.settings.stat().st_mode & 0o777)
        self.assertIn("STATS=no\n", self.settings.read_text(encoding="utf-8"))
        self.assertEqual(stats.OFF, self.daily(sender, self.NOW))
        self.assertEqual([], sender.calls)
        stats.set_enabled(True, self.settings)
        self.assertEqual(stats.SENT, self.daily(sender, self.NOW))
        for text, enabled in (("STATS=no\n", False), ('STATS="off"\n', False), ("# STATS=no\n", True),
                              ("STATS=maybe\n", True), ("STATS=yes\n", True)):
            with self.subTest(text=text):
                self.settings.write_text(text, encoding="utf-8")
                self.assertIs(enabled, stats.is_enabled(self.settings))

    def test_a_test_computer_can_point_it_elsewhere(self) -> None:
        with mock.patch.dict(os.environ, {"CARAMOS_OTA_STATS_URL": "http://192.168.122.1:8765/api/active"}):
            self.assertEqual("http://192.168.122.1:8765/api/active", stats.url())
        self.assertEqual(stats.URL, stats.url())


class SettingsFileTests(Folder):
    """/etc/caramos-ota/stats.conf says in words what is sent: they are the ones of this version, also in a file that an
    earlier version wrote."""

    # SHA-256 of the file as 1.5.2 (407f2c74), 1.5.4.1 (bb6c2801) and 1.5.4.2 (8969bc09) wrote it, with yes and with no.
    WRITTEN_BEFORE = (
        ("cea45ddf7b079005191d2822a04e27fe8985b8ca5ea0c755d72bc45d2ee5ce7a",
         "6a58dc33a42613fa92ca4a7803620d56a4a56abb8be54f46bcc8c8e7cea398dc"),
        ("24c1e8171e3bfb5ae0fdc6dbffe0370249ec508587c46d99719474aba4726f80",
         "9898ce5fd818a2923feb2b327b86289454613f6619ecc4857c1daf3662bed436"),
        ("27ca869e07e3884a9e93f5d5ac67723784fe769b7c44e135f9d9a50398dee23c",
         "b48667dcf84113c95815571c504c3fc12be9fc59eac06e70d59d95b048b36ceb"),
        ("123509b51a496ec1430bfb18eb1a4bf4a122979074ca2b0c0470c5102d7e00a9",
         "f8958294bdafa8b6a3d83c718cd4daa286dd4678b56def36493d7c29c4979e3f"))

    def old_file(self, text: str, value: str) -> str:
        written = text.format(key="STATS", value=value)
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(written, encoding="utf-8")
        return written

    # Every field of the report and the words that name it: a field without words makes "Nothing else" untrue.
    FIELD_WORDS = {
        "id": "a number that changes every day",
        "version": "the CaramOS version",
        "edition": "the edition",
        "setting": "whether the computer is in a Computer Lab or in CaramOS Business",
        "role": "its role there",
        "org": "a group number that also changes every day",
        "wait": "why a newer version is not installed yet",
        "series": "the Ubuntu release that CaramOS stands on",
        "up": "in single words, what stands in its way",
        "upgrade": "how it ended"}

    def test_the_settings_text_names_every_field(self) -> None:
        """The fields are read from the code of stats.body and stats.about_the_upgrade, so that one sent only at times counts too, and from the
        fullest report there is, in case body fills one in another way."""

        in_code = set()
        code = inspect.getsource(stats.body) + inspect.getsource(stats.about_the_upgrade)
        for node in ast.walk(ast.parse(code)):
            keys = node.keys if isinstance(node, ast.Dict) else [node.slice] if isinstance(node, ast.Subscript) and \
                isinstance(node.ctx, ast.Store) else []
            in_code.update(ast.literal_eval(key) for key in keys)
        report = json.loads(stats.body(MACHINE, "2026-12-22", "1.7.0", "cinnamon", ("school", "student", "123456"),
                                       "rollout", {"series": "noble", "up": ["disk"], "upgrade": "went-back"}))
        words = " ".join(line.removeprefix("# ") for line in stats.SETTINGS_TEXT.splitlines())
        self.assertIn(" Nothing else.", words)
        self.assertIn("the address of a network card; neither can be read back from the number alone", words)
        for fields in (in_code, set(report)):
            self.assertEqual(set(self.FIELD_WORDS), fields,
                             "name a new field in stats.SETTINGS_TEXT (the text it replaces joins OLD_SETTINGS_TEXTS), "
                             "in the docstring of stats.py and in `caramos-ota --help`, then add it here")
        for field, name in self.FIELD_WORDS.items():
            with self.subTest(field=field):
                self.assertIn(name, words)

    def test_the_help_names_every_field(self) -> None:
        actions = cli.build_parser()._actions    # noqa: SLF001 - --help wraps its lines at any place
        words = " ".join(next(action.help for action in actions if "--stats" in action.option_strings).split())
        self.assertIn("nothing else", words)
        for field, name in self.FIELD_WORDS.items():
            with self.subTest(field=field):
                self.assertIn(name, words)

    def test_the_settings_text_names_every_new_code(self) -> None:
        listed = stats.SETTINGS_TEXT.replace("\n#", "").split("not installed yet: ")[1].split(" and the like")[0]
        codes = listed.split(", ")
        new = {"rollout", "rollout-unreachable", "not-published", "not-downloaded", "ppa-disabled", "held"}
        self.assertLessEqual(new, set(codes))
        self.assertLessEqual(set(codes) - new, {*auto_update.REASONS, auto_update.FAILED}, "words the count can send")

    def test_off_still_turns_it_off(self) -> None:
        for enabled in (False, True):
            stats.set_enabled(enabled, self.settings)
            self.assertIs(enabled, stats.read_setting(self.settings))

    def test_an_untouched_settings_file_gets_the_new_words(self) -> None:
        self.assertEqual(4, len(stats.OLD_SETTINGS_TEXTS))
        for text, hashes in zip(stats.OLD_SETTINGS_TEXTS, self.WRITTEN_BEFORE):
            for value, expected in zip(("yes", "no"), hashes):
                with self.subTest(sha256=expected):
                    written = self.old_file(text, value)
                    self.assertEqual(expected, hashlib.sha256(written.encode()).hexdigest())
                    self.assertTrue(stats.refresh_settings_text(self.settings))
                    self.assertEqual(stats.SETTINGS_TEXT.format(key="STATS", value=value),
                                     self.settings.read_text(encoding="utf-8"))
                    self.assertIs(value == "yes", stats.read_setting(self.settings))
                    self.assertFalse(stats.refresh_settings_text(self.settings), "once")

    def test_an_edited_settings_file_stays(self) -> None:
        self.assertFalse(stats.refresh_settings_text(self.settings))
        self.assertFalse(self.settings.exists(), "no file, none made")
        last = stats.OLD_SETTINGS_TEXTS[-1]
        for text in ("STATS=no\n", last.format(key="STATS", value="off"), last.format(key="STATS", value="no") + "\n",
                     last.format(key="STATS", value="no").replace("\n", "\r\n"), "# mine\n" + last, ""):
            with self.subTest(text=text):
                self.settings.parent.mkdir(parents=True, exist_ok=True)
                self.settings.write_bytes(text.encode())
                self.assertFalse(stats.refresh_settings_text(self.settings))
                self.assertEqual(text.encode(), self.settings.read_bytes())

    def test_the_check_renews_the_words_also_when_the_count_is_off(self) -> None:
        self.old_file(stats.OLD_SETTINGS_TEXTS[0], "no")
        with mock.patch.object(stats, "SETTINGS_FILE", self.settings), mock.patch.object(stats, "post") as post:
            stats.run_from_check("1.5.2")
        post.assert_not_called()
        self.assertEqual(stats.SETTINGS_TEXT.format(key="STATS", value="no"),
                         self.settings.read_text(encoding="utf-8"))

    def test_words_that_cannot_be_renewed_stop_neither_the_check_nor_the_count(self) -> None:
        with mock.patch.object(stats, "refresh_settings_text", side_effect=PermissionError("read-only")), \
                mock.patch.object(stats, "daily") as daily, mock.patch.object(stats, "log_info") as log:
            stats.run_from_check("1.5.2")
        daily.assert_called_once()
        self.assertIn("PermissionError", log.call_args.args[0])


class Server:
    """A local server answering every POST with a status, and keeping each request."""

    def __init__(self, status: int) -> None:
        self.requests: list[tuple[str, dict, bytes]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):   # noqa: N802 - http.server API
                data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.requests.append((self.path, {k.lower(): v for k, v in self.headers.items()}, data))
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/api/active"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class HttpTests(Folder):
    def test_the_request_carries_only_the_json(self) -> None:
        server = Server(204)
        self.addCleanup(server.close)
        with mock.patch.dict(os.environ, {"CARAMOS_OTA_STATS_URL": server.url}):
            self.assertEqual(stats.SENT, self.daily(None, datetime(2026, 11, 25, 9, 0, tzinfo=ICT), edition="xfce"))
        path, headers, data = server.requests[0]
        self.assertEqual("/api/active", path)
        self.assertEqual("application/json", headers["content-type"])
        self.assertEqual("caramos-ota", headers["user-agent"])
        self.assertNotIn("cookie", headers)
        self.assertEqual(["edition", "id", "series", "setting", "version"], sorted(json.loads(data)))

    def test_an_error_status_is_a_failure(self) -> None:
        server = Server(503)
        self.addCleanup(server.close)
        with mock.patch.dict(os.environ, {"CARAMOS_OTA_STATS_URL": server.url}):
            self.assertEqual(stats.FAILED, self.daily(None, datetime(2026, 11, 25, 9, 0, tzinfo=ICT)))
        self.assertFalse(self.last.exists())


class PlaceTests(Folder):
    """Where the computer is used (1.5.4.1): a Computer Lab, CaramOS Business, or neither."""

    NOW = datetime(2026, 12, 4, 9, 30, tzinfo=ICT)

    def write(self, path: Path, text: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def sent(self, now: datetime | None = None) -> dict:
        sender = Sender()
        self.last.unlink(missing_ok=True)
        self.assertEqual(stats.SENT, self.daily(sender, now or self.NOW))
        return sender.calls[0][1]

    def test_a_lab_student_and_its_teacher_share_the_group_of_the_day(self) -> None:
        self.write(stats.LAB_STATE, json.dumps({"role": "student", "backend": "veyon", "room": "Phòng 1",
                                                "teacher": {"host": "10.0.0.2", "name": "GV"}, "code": "123456"}))
        student = self.sent()
        self.write(stats.LAB_STATE, json.dumps({"role": "teacher", "backend": "veyon", "room": "Phòng 1",
                                                "user": "co-lan", "code": "123456"}))
        teacher = self.sent()
        self.assertEqual(("school", "student"), (student["setting"], student["role"]))
        self.assertEqual(("school", "teacher"), (teacher["setting"], teacher["role"]))
        self.assertEqual(student["org"], teacher["org"])
        self.assertEqual(hashlib.sha256(b"school:123456:2026-12-04:caramos-org").hexdigest()[:16], teacher["org"])
        self.assertNotEqual(teacher["org"], self.sent(self.NOW + timedelta(days=1))["org"], "the next day's differs")
        for text in ("123456", "Phòng 1", "co-lan", "10.0.0.2", "GV"):
            self.assertNotIn(text, json.dumps(teacher))

    def test_business_employees_share_their_admins_group(self) -> None:
        try:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        except ImportError:
            self.skipTest("python3-cryptography is not installed (CaramOS Business brings it)")

        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        fingerprint = hashlib.sha256(public).hexdigest()[:16]
        self.write(stats.BUSINESS_ROLE, "admin\n")
        (self.root / stats.BUSINESS_ADMIN_KEY).write_bytes(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        admin = self.sent()
        self.write(stats.BUSINESS_ROLE, "employee\n")
        self.write(stats.BUSINESS_EMPLOYEE, json.dumps({"admin_name": "quan-ly", "admin_url": "http://10.0.0.9:47022",
                                                        "fingerprint": fingerprint, "machine_id": "m-1"}))
        employee = self.sent()
        self.assertEqual(("business", "admin"), (admin["setting"], admin["role"]))
        self.assertEqual(("business", "employee"), (employee["setting"], employee["role"]))
        self.assertEqual(admin["org"], employee["org"])
        self.assertNotIn(fingerprint, json.dumps(admin))
        self.assertNotIn("quan-ly", json.dumps(employee))

    def test_business_comes_before_the_lab_and_unreadable_groups_still_count(self) -> None:
        self.write(stats.LAB_STATE, json.dumps({"role": "student", "code": "123456"}))
        self.write(stats.BUSINESS_ROLE, "employee\n")
        self.write(stats.BUSINESS_EMPLOYEE, "not json")
        self.assertEqual({"setting": "business", "role": "employee"},
                         {k: v for k, v in self.sent().items() if k in ("setting", "role", "org")})
        self.write(stats.BUSINESS_ROLE, "admin\n")   # no key file
        self.assertNotIn("org", self.sent())
        self.write(stats.BUSINESS_HANDED_OVER, "{}")   # an old admin that handed over: the lab is what is left
        data = self.sent()
        self.assertEqual(("school", "student"), (data["setting"], data["role"]))
        self.write(stats.LAB_STATE, json.dumps({"role": "student", "code": "12 34"}))
        self.assertNotIn("org", self.sent())

    def test_neither_is_home_and_a_broken_reading_sends_no_setting(self) -> None:
        self.assertEqual("home", self.sent()["setting"])
        self.assertNotIn("role", self.sent())
        with mock.patch.object(stats, "place", side_effect=RuntimeError("bug")):
            self.assertNotIn("setting", self.sent())


class CliTests(unittest.TestCase):
    def test_stats_on_off_changes_the_setting_without_the_ota_lock(self) -> None:
        parser = cli.build_parser()
        self.assertEqual("stats", cli.selected_action(parser.parse_args(["--stats", "off"])))
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            parser.parse_args(["--stats", "maybe"])
        with mock.patch.object(cli, "require_root"), mock.patch.object(cli, "init_log"), \
                mock.patch.object(cli, "acquire_lock") as lock, \
                mock.patch.object(cli.stats, "change_setting") as change, mock.patch("builtins.print"):
            self.assertEqual(0, cli.main(["--stats", "off"]))
            self.assertEqual(0, cli.main(["--stats", "on"]))
        lock.assert_not_called()
        self.assertEqual([False, True], [call.args[0] for call in change.call_args_list])

    def test_the_daily_check_counts_first(self) -> None:
        order = []
        release = SimpleNamespace(version="1.5.2")
        with mock.patch.object(cli, "require_root"), mock.patch.object(cli, "init_log"), \
                mock.patch.object(cli, "acquire_lock"), mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli, "load_state", return_value={}), mock.patch.object(cli, "save_state"), \
                mock.patch.object(cli, "detect_caramos", return_value=release), mock.patch.object(cli, "banner"), \
                mock.patch.object(cli.stats, "run_from_check", side_effect=lambda v: order.append(("count", v))), \
                mock.patch.object(cli, "verify_repo", side_effect=lambda: order.append(("repo",))), \
                mock.patch.object(cli, "apt_update"), mock.patch.object(cli, "self_update_ota_if_needed"), \
                mock.patch.object(cli, "update_own_apps"), \
                mock.patch.object(cli.zalo_update, "resume_in_background"), \
                mock.patch.object(cli, "detect_updates", return_value=(None, [])), mock.patch("builtins.print"):
            self.assertEqual(0, cli.main(["--check"]))
        self.assertEqual([("count", "1.5.2"), ("repo",)], order)

    def test_counting_never_stops_the_check(self) -> None:
        with mock.patch.object(stats, "daily", side_effect=RuntimeError("bug")), \
                mock.patch.object(stats, "refresh_settings_text", return_value=False), \
                mock.patch.object(stats, "log_info") as log:
            stats.run_from_check("1.5.2")
        self.assertIn("skipped", log.call_args.args[0])

    def test_a_count_that_hangs_does_not_hold_the_check(self) -> None:
        """The check has no time limit, and the self-update comes after the count: a network card that never answers, or
        a site that sends a byte now and then, would keep this computer from every later version."""

        never = threading.Event()
        self.addCleanup(never.set)
        with mock.patch.object(stats, "daily", side_effect=lambda *_args: never.wait()), \
                mock.patch.object(stats, "refresh_settings_text", return_value=False), \
                mock.patch.object(stats, "COUNT_SECONDS", 0.1), mock.patch.object(stats, "log_info") as log:
            stats.run_from_check("1.5.2")
        self.assertIn("the check goes on", log.call_args.args[0])

    def test_status_says_whether_it_is_on(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            last = Path(folder) / "stats.json"
            last.write_text('{"last_sent": "2026-11-25"}', encoding="utf-8")
            with mock.patch.object(stats, "LAST_FILE", last), \
                    mock.patch.object(stats, "SETTINGS_FILE", Path(folder) / "stats.conf"):
                self.assertEqual(["Daily count:          on, last counted 2026-11-25"], stats.status_lines())


if __name__ == "__main__":
    unittest.main()
