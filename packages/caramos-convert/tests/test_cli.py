"""caramos-convert in a terminal, its exit codes, a second start and the reminder (plan-phase-3.md, Task 3; TC-CONV-13).

The engine's look is a stand-in that returns an offer; `systemctl` and `pkexec` are stand-ins on PATH. The stand-in
`systemctl start` plays the engine: it notes what answer.json said and whether the lock was free, and writes the
result into status.json."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from caramos_convert import cli  # noqa: E402

OFFER = {"type": "offer", "edition": "cinnamon", "release": "22.3", "upgrade_first": False,
         "download_bytes": 850_000_000, "disk_bytes": 2_900_000_000, "adds": ["caramos-desktop-cinnamon", "fcitx5"],
         "removes": [], "skipped": [], "input_methods": [], "problems": [], "timeshift": "missing"}
CONVERTED = {"type": "result", "ok": True, "code": "converted", "detail": "", "way_back": "Cách quay lại\n"}
HALF = {"type": "result", "ok": False, "code": "half", "detail": "E: dpkg was interrupted", "way_back": ""}
VI = {"LANG": "vi_VN.UTF-8"}
LOCK_WAIT = getattr(cli, "LOCK_WAIT", 0)


class CliCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="cli-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / "root"
        self.root.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.calls = self.tmp / "calls"
        self.calls.touch()
        lock = self.root / cli.LOCK
        self.stub("systemctl", f"""
            echo "systemctl $*" >> {self.calls}
            case "$1" in
              is-active) state=$(cat {self.tmp}/unit-state 2>/dev/null || echo inactive); echo "$state"
                         [ "$state" = active ] && exit 0; exit 3 ;;
              stop) [ -e {self.tmp}/holder.pid ] && kill "$(cat {self.tmp}/holder.pid)"; exit 0 ;;
              start)
                cp {self.root}/{cli.ANSWER} {self.tmp}/answer-seen 2>/dev/null || true
                if flock -n {lock} true; then echo free > {self.tmp}/lock-seen; else echo held > {self.tmp}/lock-seen; fi
                [ -e {self.tmp}/engine-result ] && cp {self.tmp}/engine-result {self.root}/{cli.STATUS}
                exit 0 ;;
            esac
        """)
        self.stub("pkexec", f"""echo "pkexec $*" >> {self.calls}; exit 7""")
        patcher = mock.patch.dict(os.environ, {"PATH": f"{self.bin}:{os.environ['PATH']}"})
        patcher.start()
        self.addCleanup(patcher.stop)
        # A lock held by somebody else is waited for (M5); the tests that hold it for good need not wait so long.
        waiting = mock.patch.object(cli, "LOCK_WAIT", 0.2)
        waiting.start()
        self.addCleanup(waiting.stop)
        self.looked = 0

    def stub(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + textwrap.dedent(body), encoding="utf-8")
        path.chmod(0o755)

    def engine_says(self, message: dict) -> None:
        (self.tmp / "engine-result").write_text(cli.status_text("finish", message), encoding="utf-8")

    def look(self, offer: dict):
        def look(root: Path) -> dict:
            self.looked += 1
            self.assertEqual(root, self.root)
            status = cli.read_status(root)
            self.assertEqual(list(status)[:1], ["stage"])
            self.assertEqual(status["stage"], "look")
            return dict(offer)
        return look

    def run_cli(self, argv: list[str], offer: dict | None = OFFER, *, answers: str = "", env: dict | None = None,
                euid: int = 0) -> tuple[int, str]:
        out = io.StringIO()
        code = cli.main(argv, root=self.root, look=self.look(offer) if offer is not None else None, euid=euid,
                        env={**VI, **(env or {})}, stdin=io.StringIO(answers), stdout=out)
        return code, out.getvalue()

    def calls_text(self) -> str:
        return self.calls.read_text(encoding="utf-8")

    def hold_lock(self) -> subprocess.Popen:
        (self.root / cli.RUN).mkdir(parents=True, exist_ok=True)
        holder = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""\
            import fcntl, os, sys, time
            fd = os.open({str(self.root / cli.LOCK)!r}, os.O_RDWR | os.O_CREAT, 0o644)
            fcntl.flock(fd, fcntl.LOCK_EX)
            open({str(self.tmp / 'holder.pid')!r}, "w").write(str(os.getpid()))
            print("held", flush=True)
            time.sleep(120)
            """)], stdout=subprocess.PIPE)
        self.assertEqual(holder.stdout.readline(), b"held\n")
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        return holder

    def status(self, stage: str, message: dict) -> None:
        cli.write_status(self.root, stage, message)


class ExitCodeTests(CliCase):
    def test_refused_computer(self) -> None:
        refusal = {"type": "result", "ok": False, "code": "lmde",
                   "detail": "Máy này chạy LMDE, bản Linux Mint dựa trên Debian.\nThis computer runs LMDE."}
        code, out = self.run_cli([], refusal)
        self.assertEqual(code, cli.STOPPED)
        self.assertIn("Máy này chạy LMDE, bản Linux Mint dựa trên Debian.", out)
        self.assertNotIn("This computer runs LMDE", out)
        self.assertFalse((self.root / cli.STATUS).exists())
        self.assertNotIn("start", self.calls_text())

    def test_check_on_a_computer_that_cannot_convert(self) -> None:
        offer = {**OFFER, "problems": [{"code": "held", "detail": "firefox", "stops": True},
                                       {"code": "battery", "detail": "37", "stops": False}]}
        for argv in (["--check"], ["--yes"], []):
            with self.subTest(argv=argv):
                code, out = self.run_cli(argv, offer, answers="c\n")
                self.assertEqual(code, cli.STOPPED)
                self.assertIn("sudo apt-mark unhold firefox", out)
                self.assertIn("Pin còn 37%.", out)
                self.assertNotIn("Bắt đầu chuyển", out)
                self.assertFalse((self.root / cli.ANSWER).exists())
                self.assertFalse((self.root / cli.STATUS).exists())
        self.assertNotIn("systemctl start", self.calls_text())

    def test_a_release_that_is_halfway_out(self) -> None:
        """An exit code of its own, for a script that wants to try again. Not when the person has something to do as well."""
        waits = {"code": "not-out-yet", "detail": " x : Depends: caramos-ota (>= 1.7.0.5~)", "stops": True}
        for argv in (["--check"], ["--yes"], []):
            with self.subTest(argv=argv):
                code, out = self.run_cli(argv, {**OFFER, "problems": [waits]}, answers="c\n")
                self.assertEqual(code, 6)
                self.assertIn("CaramOS đang ra bản mới, máy chưa bị thay đổi gì.", out)
                self.assertNotIn("Cần xử lý", out)
                self.assertNotIn("Xử lý những điều trên", out)
                self.assertFalse((self.root / cli.ANSWER).exists())
                code, out = self.run_cli(argv, {**OFFER, "problems": [waits, {"code": "held", "detail": "firefox", "stops": True}]})
                self.assertEqual(code, cli.STOPPED)
                self.assertIn("Cần xử lý trước khi chuyển", out)
        self.assertNotIn("systemctl start", self.calls_text())

    def test_the_units_know_every_exit_code(self) -> None:
        """systemd calls a unit failed for any other one, and the login says so."""
        for name in ("caramos-convert.service", "caramos-convert-resume.service"):
            text = (SRC.parent / "data" / name).read_text(encoding="utf-8")
            codes = next(line for line in text.splitlines() if line.startswith("SuccessExitStatus=")).partition("=")[2].split()
            self.assertEqual({int(code) for code in codes}, {cli.STOPPED, cli.NOT_FINISHED, cli.RUNNING, cli.NOT_OUT_YET}, name)

    def test_a_terminal_names_no_button(self) -> None:
        offer = {**OFFER, "problems": [{"code": "offline", "detail": "", "stops": True}]}
        out = self.run_cli(["--check"], offer)[1]
        self.assertIn("Bạn kết nối mạng rồi chạy lại sudo caramos-convert.", out)
        self.assertNotIn("bấm", out)

    def test_check_that_can_convert(self) -> None:
        cli.write_status(self.root, "fetch", {"type": "result", "ok": False, "code": "fetch-failed", "detail": ""})
        before = (self.root / cli.STATUS).read_bytes()
        code, out = self.run_cli(["--check"])
        self.assertEqual(code, cli.CONVERTED)
        self.assertIn("Máy này chuyển sang CaramOS được.", out)
        self.assertIn("Cần tải khoảng 850 MB, cần trống khoảng 2,9 GB.", out)
        self.assertEqual((self.root / cli.STATUS).read_bytes(), before)
        self.assertFalse((self.root / cli.ANSWER).exists())
        self.assertEqual(self.calls_text(), "")

    def test_result_codes(self) -> None:
        for result, expected in ((CONVERTED, cli.CONVERTED), (HALF, cli.NOT_FINISHED),
                                 ({**HALF, "code": "fetch-failed"}, cli.NOT_FINISHED),
                                 ({**HALF, "code": "held", "detail": "x"}, cli.STOPPED),
                                 ({**HALF, "code": "not-out-yet", "detail": "x"}, cli.NOT_OUT_YET)):
            with self.subTest(code=result["code"]):
                self.engine_says(result)
                self.assertEqual(self.run_cli(["--yes"])[0], expected)
                self.assertEqual(cli.main(["--status"], root=self.root, euid=1000, env=VI, stdout=io.StringIO()),
                                 expected)

    def test_later_in_a_terminal(self) -> None:
        code, out = self.run_cli([], answers="\n")
        self.assertEqual(code, cli.NOT_FINISHED)
        self.assertIn("Máy không đổi gì.", out)
        self.assertFalse((self.root / cli.ANSWER).exists())
        self.assertFalse((self.root / cli.STATUS).exists())
        self.assertNotIn("start", self.calls_text())
        code, _ = self.run_cli([], answers="")  # the end of input is no yes
        self.assertEqual(code, cli.NOT_FINISHED)

    def test_normal_user_goes_through_pkexec(self) -> None:
        for argv in ([], ["--yes"], ["--check"], ["--window"]):
            with self.subTest(argv=argv):
                self.calls.write_text("", encoding="utf-8")
                code, _ = self.run_cli(argv, None, euid=1000)
                self.assertEqual(code, 7)
                self.assertEqual(self.calls_text(), " ".join(["pkexec", cli.PROGRAM, *argv]) + "\n")
        self.calls.write_text("", encoding="utf-8")
        self.assertEqual(self.run_cli(["--status"], None, euid=1000)[0], cli.NOT_FINISHED)
        self.assertEqual(self.calls_text(), "")


class TerminalYesTests(CliCase):
    def test_yes_in_a_terminal_starts_the_unit(self) -> None:
        self.engine_says(CONVERTED)
        before = set(sys.modules)
        code, out = self.run_cli([], answers="c\n")
        self.assertEqual(code, cli.CONVERTED)
        self.assertEqual(self.looked, 1)
        answer = json.loads((self.tmp / "answer-seen").read_text(encoding="utf-8"))
        self.assertEqual(answer, {"answer": "start", "snapshot": False, "offer": cli.offer_digest(OFFER)})
        self.assertEqual((self.tmp / "lock-seen").read_text(encoding="utf-8"), "free\n")
        self.assertIn("systemctl start caramos-convert.service", self.calls_text())
        self.assertFalse((self.root / cli.ANSWER).exists())
        go_on = "Mất kết nối cũng không sao, máy vẫn làm tiếp. Xem tới đâu: caramos-convert --status"
        self.assertIn(go_on, out)
        self.assertLess(out.index("Linux Mint trên máy sẽ thành CaramOS 1.7."), out.index(go_on))
        self.assertIn("Máy đã là CaramOS", out)
        self.assertIn(cli.WAY_BACK, out)
        for stage in ("engine", "install", "view", "offer", "checks"):
            self.assertNotIn(f"caramos_convert.{stage}", sys.modules.keys() - before)

    def test_answer_file_is_for_root_only(self) -> None:
        self.stub("systemctl", f"""stat -c %a {self.root}/{cli.ANSWER} > {self.tmp}/mode; exit 0""")
        self.run_cli(["--yes"])
        self.assertEqual((self.tmp / "mode").read_text(encoding="utf-8"), "600\n")
        self.assertEqual(oct((self.root / cli.RUN).stat().st_mode & 0o777), "0o755")

    def test_digest_covers_what_was_said_yes_to(self) -> None:
        digest = cli.offer_digest(OFFER)
        self.assertEqual(digest, cli.offer_digest({**OFFER, "download_bytes": 1, "problems": [{"code": "battery"}]}))
        # An account that cannot be tried any more: the person has to be told, and asked again.
        untried = [{"code": "home-untried", "detail": "minh thao", "stops": False}]
        self.assertNotEqual(digest, cli.offer_digest({**OFFER, "problems": untried}))
        self.assertEqual(digest, cli.offer_digest({**OFFER, "adds": list(reversed(OFFER["adds"]))}))
        for key, value in (("edition", "xfce"), ("release", "22.1"), ("upgrade_first", True), ("adds", ["x"]),
                           ("removes", ["gdebi"])):
            with self.subTest(key=key):
                self.assertNotEqual(digest, cli.offer_digest({**OFFER, key: value}))

    def test_yes_and_timeshift(self) -> None:
        cases = (("ready", [], "c\nc\n", True), ("ready", ["--no-snapshot"], "c\n", False),
                 ("ready", [], "k\nc\n", False), ("off", [], "c\n", False), ("missing", [], "c\n", False))
        for state, extra, answers, snapshot in cases:
            for argv in (["--yes", *extra], extra):
                with self.subTest(state=state, argv=argv):
                    self.engine_says(CONVERTED)
                    code, _ = self.run_cli(argv, {**OFFER, "timeshift": state}, answers=answers)
                    self.assertEqual(code, cli.CONVERTED)
                    answer = json.loads((self.tmp / "answer-seen").read_text(encoding="utf-8"))
                    wanted = state == "ready" and not extra if "--yes" in argv else snapshot
                    self.assertIs(answer["snapshot"], wanted)
        with self.subTest("the copy failed"):
            self.engine_says({"type": "result", "ok": False, "code": "stopped", "detail": "snapshot-failed"})
            self.assertEqual(self.run_cli(["--yes"], {**OFFER, "timeshift": "ready"})[0], cli.NOT_FINISHED)

    def test_engine_found_another_offer(self) -> None:
        (self.tmp / "engine-result").write_text(cli.status_text("ask", {**OFFER, "removes": ["x"]}), encoding="utf-8")
        code, out = self.run_cli(["--yes"])
        self.assertEqual(code, cli.NOT_FINISHED)
        self.assertIn("Máy vừa thay đổi so với lúc hỏi", out)

    def test_yes_replaces_a_unit_that_only_asks(self) -> None:
        for stage in ("look", "ask"):
            with self.subTest(stage=stage):
                self.calls.write_text("", encoding="utf-8")
                self.hold_lock()
                self.status(stage, OFFER if stage == "ask" else {"type": "looking"})
                (self.tmp / "unit-state").write_text("activating\n", encoding="utf-8")
                self.engine_says(CONVERTED)
                code, _ = self.run_cli(["--yes"])
                self.assertEqual(code, cli.CONVERTED)
                calls = self.calls_text()
                self.assertLess(calls.index("systemctl stop caramos-convert.service"),
                                calls.index("systemctl start caramos-convert.service"))
        with self.subTest("a conversion that works"):
            self.calls.write_text("", encoding="utf-8")
            self.hold_lock()
            self.status("fetch", {"type": "progress", "done": 1, "total": 9})
            code, out = self.run_cli(["--yes"])
            self.assertEqual(code, cli.RUNNING)
            self.assertNotIn("stop", self.calls_text())
            self.assertEqual(self.looked, 2)

    def test_status_line_has_its_own_stage_first(self) -> None:
        line = cli.status_text("fetch", {"type": "progress", "stage": "fetch", "done": 1, "total": 2})
        self.assertTrue(line.startswith('{"stage": "fetch"'))
        self.assertEqual(json.loads(line)["done"], 1)
        self.assertTrue(cli.status_text("ask", OFFER).startswith('{"stage": "ask", "type": "offer"'))


class CutTests(CliCase):
    """A conversion that was cut: there is a journal, and no engine works."""

    def setUp(self) -> None:
        super().setUp()
        self.journal = self.root / cli.JOURNAL
        self.journal.parent.mkdir(parents=True)
        self.journal.write_text('{"starts": 1}', encoding="utf-8")

    def test_goes_on_without_a_question(self) -> None:
        for argv in ([], ["--yes"]):
            with self.subTest(argv=argv):
                self.engine_says(CONVERTED)
                code, out = self.run_cli(argv)
                self.assertEqual(code, cli.CONVERTED)
                self.assertIn("Lần chuyển trước còn dở, giờ máy làm nốt.", out)
                self.assertIn("Máy đã là CaramOS", out)
                self.assertNotIn("[c/K]", out)
                self.assertIn("systemctl start caramos-convert.service", self.calls_text())
                # The engine opens no window for an answer, and this one is a yes to no offer at all.
                answer = json.loads((self.tmp / "answer-seen").read_text(encoding="utf-8"))
                self.assertEqual((answer["answer"], answer["snapshot"]), ("start", False))
                self.assertNotEqual(answer["offer"], cli.offer_digest(OFFER))
                self.assertEqual((self.tmp / "lock-seen").read_text(encoding="utf-8"), "free\n")
        self.assertEqual(self.looked, 0)

    def test_check_and_status_say_it(self) -> None:
        cache = self.root / cli.CACHE / "archives"
        cache.mkdir(parents=True)
        self.status("ask", {**HALF, "detail": "E: from the last try"})
        code, out = self.run_cli(["--check"])
        self.assertEqual(code, cli.NOT_FINISHED)
        self.assertIn("Bạn chạy lại sudo caramos-convert, hoặc khởi động lại, máy sẽ tự làm nốt.", out)
        code, out = self.run_cli(["--status"], None, euid=1000)
        self.assertEqual(code, cli.NOT_FINISHED)
        self.assertIn("E: from the last try", out)
        self.journal.write_text('{"starts": 3}', encoding="utf-8")
        self.assertNotIn("tự làm nốt", self.run_cli(["--status"], None)[1])
        self.assertEqual(self.looked, 0)
        self.assertNotIn("start", self.calls_text())
        self.assertTrue(cache.exists())


class CacheTests(CliCase):
    """The lists that a look brings do not stay when nothing comes of it."""

    STOPS = {**OFFER, "problems": [{"code": "held", "detail": "firefox", "stops": True}]}
    REFUSED = {"type": "result", "ok": False, "code": "lmde", "detail": "a\nb"}

    def left(self, argv: list[str], offer: dict, answers: str = "") -> set[str]:
        cache = self.root / cli.CACHE
        shutil.rmtree(cache, ignore_errors=True)
        for folder in ("lists", "archives"):
            (cache / folder).mkdir(parents=True)
            (cache / folder / "file").touch()
        for name in ("pkgcache.bin", "result.json"):
            (cache / name).touch()
        self.run_cli(argv, offer, answers=answers)
        return {path.name for path in cache.iterdir()}

    def test_what_stays(self) -> None:
        self.assertEqual(self.left([], OFFER, "k\n"), {"result.json"})
        self.assertEqual(self.left([], self.REFUSED), {"result.json"})
        # What an earlier try downloaded is still good for the next one.
        self.assertEqual(self.left(["--check"], OFFER), {"result.json", "archives"})
        self.assertEqual(self.left(["--yes"], self.STOPS), {"result.json", "archives"})
        self.assertEqual(self.left(["--yes"], OFFER), {"result.json", "archives", "lists", "pkgcache.bin"})

    def test_ctrl_c_at_the_question_is_no(self) -> None:
        with mock.patch.object(cli.Terminal, "yes", side_effect=KeyboardInterrupt):
            self.assertEqual(self.left([], OFFER), {"result.json"})
            code, out = self.run_cli([])
        self.assertEqual(code, cli.NOT_FINISHED)
        self.assertTrue(out.endswith("Máy không đổi gì.\n"))
        self.assertFalse((self.root / cli.STATUS).exists())

    def test_ctrl_c_later_leaves_the_unit(self) -> None:
        with mock.patch.object(cli, "_start_unit", side_effect=KeyboardInterrupt):
            code, out = self.run_cli(["--yes"])
        self.assertEqual(code, cli.NOT_FINISHED)
        self.assertNotIn("stop", self.calls_text())
        self.assertFalse(out.endswith("Máy không đổi gì.\n"))


class SecondStartTests(CliCase):
    def test_second_start_reads_once_and_ends(self) -> None:
        self.hold_lock()
        cases = (("fetch", {"type": "progress", "done": 3, "total": 10},
                  "Máy đang chuyển sang CaramOS. Xong thì màn hình sẽ báo.\nĐang tải phần mềm.\n"),
                 ("caramos", {"type": "progress", "done": 3, "total": 10},
                  "Máy đang chuyển sang CaramOS. Xong thì màn hình sẽ báo.\nĐang cài CaramOS.\n"),
                 ("ask", OFFER, "Chương trình này đang mở ở chỗ khác rồi. Bạn làm tiếp ở đó nhé.\n"),
                 ("look", {"type": "looking"}, "Chương trình này đang mở ở chỗ khác rồi. Bạn làm tiếp ở đó nhé.\n"))
        for stage, message, words in cases:
            for argv in ([], ["--window"], ["--check"]):
                with self.subTest(stage=stage, argv=argv):
                    self.status(stage, message)
                    code, out = self.run_cli(argv)
                    self.assertEqual(code, cli.RUNNING)
                    self.assertEqual(out, words)
        self.assertEqual(self.looked, 0)
        self.assertNotIn("start", self.calls_text())
        self.assertNotIn("restart", self.calls_text())

    def test_window_starts_the_unit_for_who_asked(self) -> None:
        code, _ = self.run_cli(["--window"], None, env={"PKEXEC_UID": "1000"})
        self.assertEqual(code, cli.CONVERTED)
        self.assertEqual(self.calls_text(), "systemctl --no-block restart caramos-convert.service\n")
        self.assertEqual((self.root / cli.ASKED_BY).read_text(encoding="utf-8"), "1000\n")
        self.run_cli(["--window"], None, env={"PKEXEC_UID": "0"})
        self.assertFalse((self.root / cli.ASKED_BY).exists())

    def test_other_accounts_read_how_far_it_is_and_nothing_more(self) -> None:
        self.status("ask", OFFER)
        cli._restore(self.root, (self.root / cli.STATUS).read_text(encoding="utf-8"))
        modes = [oct((self.root / name).stat().st_mode & 0o777) for name in (cli.STATUS, cli.STAGE)]
        self.assertEqual(modes, ["0o600", "0o644"])
        self.assertEqual(json.loads((self.root / cli.STAGE).read_text(encoding="utf-8")), {"stage": "ask", "type": "offer"})
        self.assertEqual(cli.read_status(self.root)["removes"], OFFER["removes"])
        self.status("fetch", {"type": "progress", "done": 3, "total": 10, "detail": "a package"})
        real = Path.read_text

        def as_another_account(path: Path, *args: object, **more: object) -> str:
            if path == self.root / cli.STATUS:
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **more)

        self.hold_lock()
        out = io.StringIO()
        with mock.patch.object(Path, "read_text", as_another_account):
            self.assertEqual(cli.read_status(self.root), {"stage": "fetch", "type": "progress", "done": 3, "total": 10})
            code = cli.main(["--status"], root=self.root, euid=1000, env=VI, stdout=out)
        self.assertEqual((code, "30%" in out.getvalue()), (cli.RUNNING, True))
        cli._restore(self.root, None)
        self.assertEqual([(self.root / name).exists() for name in (cli.STATUS, cli.STAGE)], [False, False])

    def test_the_lock_is_roots_alone(self) -> None:
        lock, real = self.root / cli.LOCK, os.open
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.touch(0o644)

        def refused(path: object, *args: object, **more: object) -> int:
            if path == lock:
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **more)

        held = cli.take_lock(self.root)
        self.assertEqual(lock.stat().st_mode & 0o777, 0o600)
        with mock.patch.object(cli.os, "open", refused):
            self.assertTrue(cli.lock_is_held(self.root))
            os.close(held)
            self.assertFalse(cli.lock_is_held(self.root))

    def test_status_while_it_works(self) -> None:
        self.hold_lock()
        self.status("fetch", {"type": "progress", "done": 3, "total": 10})
        out = io.StringIO()
        self.assertEqual(cli.main(["--status"], root=self.root, euid=1000, env=VI, stdout=out), cli.RUNNING)
        self.assertIn("Đang tải phần mềm.", out.getvalue())
        self.assertIn("30%", out.getvalue())


class ReminderTests(CliCase):
    def test_reminder_leaves_without_a_journal(self) -> None:
        home = self.tmp / "home"
        home.mkdir()
        script = textwrap.dedent(f"""\
            import sys, time
            sys.path.insert(0, {str(SRC)!r})
            from pathlib import Path
            from caramos_convert import cli
            start = time.monotonic()
            code = cli.main(["--reminder"], root=Path({str(self.root)!r}), env={{"HOME": {str(home)!r}}})
            print(code, "gi" in sys.modules, round(time.monotonic() - start))
            """)
        done = subprocess.run([sys.executable, "-I", "-c", script], capture_output=True, text=True, timeout=60,
                              env={"PATH": os.environ["PATH"]})
        self.assertEqual(done.stdout, "0 False 0\n", done.stderr)
        self.assertEqual(list(home.iterdir()), [])

    def test_what_the_reminder_shows(self) -> None:
        home = self.tmp / "home"
        home.mkdir()
        self.assertIsNone(cli.reminder_needed(self.root, home))
        journal = self.root / cli.JOURNAL
        journal.parent.mkdir(parents=True)
        journal.write_text("{}", encoding="utf-8")
        kind, page, _ = cli.reminder_needed(self.root, home)
        self.assertEqual((kind, page["code"]), ("retry", "half"))
        self.assertEqual(cli.reminder_needed(self.root, home), cli.reminder_needed(self.root, home))
        for starts, by_itself in ((0, True), (2, True), (3, False), (4, False), ("x", True)):
            with self.subTest(starts=starts):
                journal.write_text(json.dumps({"starts": starts}), encoding="utf-8")
                self.assertIs(cli.reminder_needed(self.root, home)[1]["by_itself"], by_itself)
        with self.subTest("an engine works: its own window is there"):
            self.hold_lock()
            self.assertIsNone(cli.reminder_needed(self.root, home))

    def test_a_result_is_shown_once(self) -> None:
        home = self.tmp / "home"
        result = self.root / cli.RESULT
        result.parent.mkdir(parents=True)
        result.write_text(json.dumps({"ok": False, "code": "upgraded-only", "detail": ""}), encoding="utf-8")
        kind, page, key = cli.reminder_needed(self.root, home)
        self.assertEqual((kind, page["type"], page["code"]), ("result", "result", "upgraded-only"))
        cli.mark_seen(home, key)
        self.assertIsNone(cli.reminder_needed(self.root, home))
        result.write_text(json.dumps({"ok": False, "code": "undone", "detail": ""}), encoding="utf-8")
        self.assertEqual(cli.reminder_needed(self.root, home)[1]["code"], "undone")
        result.write_text("not json", encoding="utf-8")
        self.assertIsNone(cli.reminder_needed(self.root, home))



class FixRoundTests(CliCase):
    """The review of Task 3 (task-3-review.md): I3, M1, M3, M5 and M6."""

    def answers(self, answers: str, state: str = "ready") -> tuple[int, str, dict | None]:
        (self.tmp / "answer-seen").unlink(missing_ok=True)
        self.engine_says(CONVERTED)
        code, out = self.run_cli([], {**OFFER, "timeshift": state}, answers=answers)
        seen = self.tmp / "answer-seen"
        return code, out, json.loads(seen.read_text(encoding="utf-8")) if seen.exists() else None

    def test_answers_that_are_not_understood_are_asked_again(self) -> None:
        """I3: a yes as people type it is a yes, a no is a no, and anything else is asked again."""
        again = "Bạn gõ c (có) hoặc k (không) rồi nhấn Enter."
        decomposed = "co\u0301"
        for answers, snapshot in (("co\nok\n", True), ("c\ny\n", True), ("yes\nCÓ\n", True),
                                  (f"{decomposed}\nc\n", True), ("\nc\n", True), ("khong\nc\n", False),
                                  ("không\nc\n", False), ("k\nc\n", False), ("n\nc\n", False), ("NO\nc\n", False)):
            with self.subTest(answers=answers):
                code, out, answer = self.answers(answers)
                self.assertEqual(code, cli.CONVERTED)
                self.assertIs(answer["snapshot"], snapshot)
                self.assertNotIn(again, out)
        with self.subTest("asked again until it is clear"):
            code, out, answer = self.answers("xyz\ncó lẽ\nc\nhmm\nc\n")
            self.assertEqual(code, cli.CONVERTED)
            self.assertIs(answer["snapshot"], True)
            self.assertEqual(out.count(again), 3)
            self.assertEqual(out.count("[C/k]"), 3)
            self.assertEqual(out.count("[c/K]"), 2)
        for answers in ("khong\n", "không\n", "k\n", "n\n", "no\n", "\n", "chắc vậy\n", "chắc vậy\n\n", ""):
            with self.subTest(start=answers):
                self.calls.write_text("", encoding="utf-8")
                code, out, answer = self.answers(answers, "missing")
                self.assertEqual(code, cli.NOT_FINISHED)
                self.assertIsNone(answer)
                self.assertNotIn("systemctl start", self.calls_text())
                self.assertIn("Máy không đổi gì.", out)
        with self.subTest("English"):
            code, out = self.run_cli([], {**OFFER, "timeshift": "missing"}, answers="maybe\nno\n",
                                     env={"LANG": "en_US.UTF-8"})
            self.assertEqual(code, cli.NOT_FINISHED)
            self.assertIn("Please type y (yes) or n (no), then press Enter.", out)

    def test_no_timeshift_says_what_comes_back(self) -> None:
        """M1: the terminal says the same as the window."""
        out = self.run_cli(["--check"], {**OFFER, "upgrade_first": True, "release": "22.1"})[1]
        self.assertNotIn("thì phải cài lại", out)
        self.assertIn("Không có bản sao lưu thì bạn vẫn đưa được cả máy về Linux Mint", out)
        self.assertIn("Máy cũng ở lại Linux Mint 22.3, không về lại Linux Mint 22.1 được.", out)

    def test_reminder_notes_after_showing(self) -> None:
        """M3: a result counts as seen once the window has shown it; a home that cannot be written stops nothing."""
        home = self.tmp / "home"
        home.mkdir()
        result = self.root / cli.RESULT
        result.parent.mkdir(parents=True)
        result.write_text(json.dumps({"ok": False, "code": "undone", "detail": ""}), encoding="utf-8")
        shown = []
        fake = mock.Mock()
        fake.show.side_effect = lambda page, **_: (shown.append(cli.reminder_needed(self.root, home) is not None), 0)[1]
        with mock.patch.dict(sys.modules, {"caramos_convert.window": fake}), \
                mock.patch("caramos_convert.window", fake, create=True):
            self.assertEqual(cli.remind(root=self.root, home=home), 0)
            self.assertEqual(shown, [True])
            self.assertIsNone(cli.reminder_needed(self.root, home))
            with self.subTest("the window could not open"):
                result.write_text(json.dumps({"ok": False, "code": "internal", "detail": ""}), encoding="utf-8")
                fake.show.side_effect = RuntimeError("no display")
                with self.assertRaises(RuntimeError):
                    cli.remind(root=self.root, home=home)
                self.assertIsNotNone(cli.reminder_needed(self.root, home))
            with self.subTest("a home that cannot be written"):
                fake.show.side_effect = None
                fake.show.return_value = 0
                with mock.patch.object(cli, "mark_seen", side_effect=PermissionError(13, "Permission denied")):
                    self.assertEqual(cli.remind(root=self.root, home=home), 0)
                self.assertEqual(fake.show.call_count, 3)

    def test_a_lock_held_for_a_moment_is_waited_for(self) -> None:
        """M5: `lock_is_held` of somebody else takes the lock for a moment; that is no conversion that runs."""
        (self.root / cli.RUN).mkdir(parents=True, exist_ok=True)
        holder = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""\
            import fcntl, os, time
            fd = os.open({str(self.root / cli.LOCK)!r}, os.O_RDWR | os.O_CREAT, 0o644)
            fcntl.flock(fd, fcntl.LOCK_EX)
            print("held", flush=True)
            time.sleep(0.5)
            """)], stdout=subprocess.PIPE)
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait)
        self.assertEqual(holder.stdout.readline(), b"held\n")
        with mock.patch.object(cli, "LOCK_WAIT", LOCK_WAIT):
            code, out = self.run_cli(["--check"])
        self.assertEqual(code, cli.CONVERTED)
        self.assertIn("Máy này chuyển sang CaramOS được.", out)
        self.assertEqual(self.looked, 1)

    def test_changed_offer_reads_as_words(self) -> None:
        """M6: the engine stops a yes whose offer has changed; the terminal says so in words, not in raw lines."""
        self.engine_says({"type": "result", "ok": False, "code": "stopped", "changed": True, "way_back": "",
                          "detail": "disk: / 4200000000 1700000000\n+ caramos-extra\nheld: firefox"})
        code, out = self.run_cli(["--yes"])
        self.assertEqual(code, cli.NOT_FINISHED)
        self.assertIn("Máy vừa thay đổi so với lúc hỏi, nên chưa bắt đầu. Bạn chạy lại sudo caramos-convert để xem lại.",
                      out)
        self.assertIn("Ổ chứa / chỉ còn trống 1,7 GB, mà cần ít nhất 4,2 GB.", out)
        self.assertIn("sudo apt-mark unhold firefox", out)
        self.assertNotIn("bấm", out)
        for raw in ("disk:", "4200000000", "+ caramos-extra", "held:"):
            self.assertNotIn(raw, out)
        with self.subTest("a stop for another reason stays as it was"):
            self.engine_says({"type": "result", "ok": False, "code": "stopped", "detail": "E: no device", "way_back": ""})
            out = self.run_cli(["--yes"])[1]
            self.assertIn("Máy vẫn là Linux Mint như cũ.", out)
            self.assertNotIn("Máy vừa thay đổi", out)


class EntryTests(unittest.TestCase):
    """The menu entry, the login entry and the polkit action point at this program."""

    @staticmethod
    def entry(name: str) -> dict[str, str]:
        values = {}
        for line in (SRC.parent / "data" / name).read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep:
                values[key] = value
        return values

    def test_menu_entry_has_the_names_of_the_prerm(self) -> None:
        menu = self.entry("caramos-convert.desktop")
        prerm = (SRC.parent / "debian/prerm").read_text(encoding="utf-8")
        self.assertEqual((menu["Name"], menu["Name[vi]"]), ("Convert to CaramOS", "Chuyển sang CaramOS"))
        self.assertIn(f"“{menu['Name']}”", prerm)
        self.assertIn(f"“{menu['Name[vi]']}”", prerm)
        self.assertEqual(menu["Exec"], "caramos-convert --window")

    def test_login_entry_reminds(self) -> None:
        login = self.entry("caramos-convert-autostart.desktop")
        self.assertEqual(login["Exec"], "caramos-convert --reminder")
        self.assertEqual(login["NoDisplay"], "true")

    def test_policy_is_for_the_program(self) -> None:
        import xml.etree.ElementTree as ElementTree
        policy = ElementTree.parse(SRC.parent / "data/com.caramos.convert.policy").getroot()
        annotations = {item.get("key"): item.text for item in policy.iter("annotate")}
        self.assertEqual(annotations["org.freedesktop.policykit.exec.path"], cli.PROGRAM)
        self.assertEqual(policy.find("action/defaults/allow_active").text, "auth_admin_keep")

    def test_entries_are_valid(self) -> None:
        validate = shutil.which("desktop-file-validate")
        if validate is None:
            self.skipTest("desktop-file-validate is not installed")
        for name in ("caramos-convert.desktop", "caramos-convert-autostart.desktop"):
            done = subprocess.run([validate, str(SRC.parent / "data" / name)], capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stdout), (0, ""), name)

    def test_program_starts_with_isolated_python(self) -> None:
        for name in ("caramos-convert", "window"):
            first = (SRC / name).read_text(encoding="utf-8").splitlines()[0]
            self.assertEqual(first, "#!/usr/bin/python3 -I")

if __name__ == "__main__":
    unittest.main()
