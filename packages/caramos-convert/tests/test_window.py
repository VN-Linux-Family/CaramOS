"""The window that asks first, under Xvfb (plan-phase-3.md, Task 3; TC-CONV-01, 13).

Most tests drive the window's controller in this process and press its real buttons. Those about the pipe and about
files that are gone run the window as the engine does: `python3 -I window`, one JSON line each way."""

from __future__ import annotations

import json
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

PACKAGE = Path(__file__).resolve().parents[1]
SRC = PACKAGE / "src"
sys.path.insert(0, str(SRC))

import cuts  # noqa: E402
from computer import OTA  # noqa: E402
from engines import START, EngineComputer  # noqa: E402

from caramos_convert import cli, texts  # noqa: E402

OFFER = {"type": "offer", "edition": "cinnamon", "release": "22.3", "upgrade_first": False,
         "download_bytes": 850_000_000, "disk_bytes": 2_900_000_000, "adds": ["caramos-desktop-cinnamon"],
         "removes": [], "skipped": [], "input_methods": [], "problems": [], "timeshift": "ready"}
CONVERTED = {"type": "result", "ok": True, "code": "converted", "detail": "", "way_back": "Cách quay lại\nsudo x\n"}
VI = {"LANG": "vi_VN.UTF-8", "HOME": "/nonexistent"}
EN = {"LANG": "en_US.UTF-8", "HOME": "/nonexistent"}

XVFB: subprocess.Popen | None = None
window = Gtk = GLib = None


def setUpModule() -> None:
    """Always a display of our own: a test never opens windows on the screen of whoever runs it."""
    global XVFB, window, Gtk, GLib
    program = shutil.which("Xvfb")
    if program is None:
        if os.environ.get("GITHUB_ACTIONS"):
            raise AssertionError("Xvfb is missing: the window must be tested here")
        raise unittest.SkipTest("Xvfb is not installed")
    read, write = os.pipe()
    XVFB = subprocess.Popen([program, "-displayfd", str(write), "-screen", "0", "1366x768x24", "-nolisten", "tcp"],
                            pass_fds=(write,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.close(write)
    number = b""
    while not number.endswith(b"\n"):
        ready, _, _ = select.select([read], [], [], 30)
        if not ready:
            raise AssertionError("Xvfb did not start")
        number += os.read(read, 16)
    os.close(read)
    os.environ["DISPLAY"] = ":" + number.decode().strip()
    os.environ.setdefault("NO_AT_BRIDGE", "1")
    from caramos_convert import window as module
    from gi.repository import GLib as glib
    from gi.repository import Gtk as gtk
    window, Gtk, GLib = module, gtk, glib


def tearDownModule() -> None:
    if XVFB is not None:
        XVFB.terminate()
        XVFB.wait()


def pump(seconds: float = 0.05) -> None:
    end = time.monotonic() + seconds
    while True:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        if time.monotonic() >= end:
            return
        time.sleep(0.01)


def words(widget) -> list[str]:
    """Every text a person can read in a widget: labels and buttons."""
    found = []
    if isinstance(widget, Gtk.Label):
        found.append(widget.get_text())
    elif isinstance(widget, Gtk.Button) and widget.get_label():
        found.append(widget.get_label())
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            found += words(child)
    return found


class WindowCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="window-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.ran: list[list[str]] = []

    def make(self, env=VI, **extra):
        sent: list[dict] = []
        controller = window.Controller(env=env, send=sent.append, home=self.home, run=self.ran.append, **extra)
        self.addCleanup(controller.window.destroy)
        pump()
        return controller, sent

    def shown(self, controller) -> str:
        return "\n".join(words(controller.window.get_child()) + words(controller.header)
                         + [controller.header.get_title()])

    def spawn(self, program: Path, env: dict | None = None) -> subprocess.Popen:
        process = subprocess.Popen([sys.executable, "-I", str(program)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, env={**os.environ, **VI, **(env or {})}, cwd="/")
        self.addCleanup(lambda: (process.kill(), process.wait(), process.stdout.close(), process.stderr.close(),
                                 process.stdin.close() if not process.stdin.closed else None))
        return process

    def read_line(self, process: subprocess.Popen, timeout: float = 30) -> dict:
        ready, _, _ = select.select([process.stdout], [], [], timeout)
        self.assertTrue(ready, "no line from the window")
        return json.loads(process.stdout.readline())

    def tell(self, process: subprocess.Popen, message: dict) -> None:
        process.stdin.write((json.dumps(message) + "\n").encode())
        process.stdin.flush()

    def wait_for_page(self, process: subprocess.Popen, page: str, timeout: float = 30) -> None:
        """The window logs each page on stderr when CARAMOS_CONVERT_WINDOW_LOG is set."""
        end, seen = time.monotonic() + timeout, b""
        while time.monotonic() < end:
            ready, _, _ = select.select([process.stderr], [], [], 0.5)
            if ready:
                chunk = os.read(process.stderr.fileno(), 65536)
                seen += chunk
                if f"page {page}\n".encode() in seen:
                    return
                if not chunk:
                    break
        self.fail(f"no page {page}: {seen.decode(errors='replace')}")


class PipeTests(WindowCase):
    def test_ready_then_start_and_later_lines(self) -> None:
        process = self.spawn(SRC / "window")
        self.assertEqual(self.read_line(process), {"type": "ready"})

        controller, sent = self.make()
        controller.handle(OFFER)
        controller.press("start")
        self.assertEqual(sent, [{"answer": "start", "snapshot": True}])
        controller, sent = self.make()
        controller.handle(OFFER)
        controller.buttons["snapshot"].set_active(False)
        controller.press("start")
        self.assertEqual(sent, [{"answer": "start", "snapshot": False}])
        controller, sent = self.make()
        controller.handle({**OFFER, "timeshift": "off"})
        controller.press("start")
        self.assertEqual(sent, [{"answer": "start", "snapshot": False}])
        controller, sent = self.make()
        controller.handle(OFFER)
        controller.press("later")
        self.assertEqual(sent, [{"answer": "later"}])
        self.assertTrue(controller.closed)

    def test_close_before_start_is_later(self) -> None:
        for message in ({"type": "looking"}, {"type": "wait"}, OFFER):
            with self.subTest(message=message["type"]):
                controller, sent = self.make()
                controller.handle(message)
                controller.window.close()
                pump()
                self.assertEqual(sent, [{"answer": "later"}])
                self.assertTrue(controller.closed)

    def test_close_during_work_sends_nothing(self) -> None:
        controller, sent = self.make()
        controller.handle(OFFER)
        controller.press("start")
        self.assertTrue(controller.inhibited)
        controller.handle({"type": "progress", "stage": "caramos", "done": 5, "total": 10})
        self.assertIn("Bạn đóng cửa sổ này cũng được, máy vẫn làm tiếp. Xong thì cửa sổ mở lại.", self.shown(controller))
        self.assertIn("Đang cài CaramOS", self.shown(controller))
        self.assertAlmostEqual(controller.bar.get_fraction(), 0.5)
        controller.window.close()
        pump()
        self.assertEqual(sent, [{"answer": "start", "snapshot": True}])
        self.assertTrue(controller.closed)
        self.assertFalse(controller.inhibited)

    def test_stop_while_nothing_has_changed(self) -> None:
        """At the download and the rehearsal. The bar moves twice a second there, and a click must not get lost in that."""
        controller, sent = self.make()
        controller.handle(OFFER)
        controller.press("start")
        for stage in ("fetch", "rehearse"):
            controller.handle({"type": "progress", "stage": stage, "done": 1, "total": 100})
            self.assertIn("stop", controller.buttons, stage)
        self.assertIn("Đang chạy thử trên một bản sao, máy của bạn chưa bị đổi gì", self.shown(controller))
        button = controller.buttons["stop"]
        controller.handle({"type": "progress", "stage": "rehearse", "done": 40, "total": 100})
        self.assertIs(controller.buttons["stop"], button)
        self.assertAlmostEqual(controller.bar.get_fraction(), 0.4)
        controller.press("stop")
        self.assertEqual(sent, [{"answer": "start", "snapshot": True}, {"answer": "stop"}])
        controller.handle({"type": "progress", "stage": "rehearse", "done": 41, "total": 100})
        self.assertFalse(controller.buttons["stop"].get_sensitive())
        self.assertEqual(controller.page, "progress")
        controller.handle({"type": "result", "ok": False, "code": "stopped", "detail": "", "way_back": ""})
        self.assertEqual(controller.page, "failed")

    def test_no_stop_once_the_computer_changes(self) -> None:
        controller, _ = self.make()
        controller.handle(OFFER)
        controller.press("start")
        for stage in ("snapshot", "mint", "caramos", "finish"):
            controller.handle({"type": "progress", "stage": stage, "done": 80, "total": 100})
            self.assertNotIn("stop", controller.buttons, stage)

    def test_a_rehearsal_that_failed(self) -> None:
        """TC-CONV-19: what it was about, and the button that looks again."""
        controller, sent = self.make()
        controller.handle({"type": "result", "ok": False, "code": "rehearsal", "detail": "package vlc\naccount an x", "way_back": ""})
        shown = self.shown(controller)
        self.assertIn("vlc", shown)
        self.assertEqual("Kiểm tra lại", controller.buttons["retry"].get_label())
        controller.press("retry")
        self.assertEqual(sent, [{"answer": "retry"}])

    def test_inhibitor_until_the_result(self) -> None:
        controller, _ = self.make()
        controller.handle(OFFER)
        self.assertFalse(controller.inhibited)
        controller.press("start")
        self.assertTrue(controller.inhibited)
        controller.handle(CONVERTED)
        self.assertFalse(controller.inhibited)

    def test_stopping_problem_has_no_start(self) -> None:
        offer = {**OFFER, "problems": [{"code": "held", "detail": "firefox", "stops": True},
                                       {"code": "metered", "detail": "", "stops": False}]}
        controller, sent = self.make()
        controller.handle(offer)
        self.assertEqual(set(controller.buttons), {"check", "close"})
        shown = self.shown(controller)
        self.assertIn("sudo apt-mark unhold firefox", shown)
        self.assertIn("Kiểm tra lại", shown)
        self.assertNotIn("Bắt đầu", shown)
        self.assertNotIn("Tạo bản sao lưu bằng Timeshift trước khi đổi", shown)
        self.assertNotIn("Để sau", shown)
        self.assertIn("Muốn bỏ hẳn gói này: sudo apt purge caramos-convert", shown)
        controller.press("check")
        self.assertEqual(sent, [{"answer": "check"}])
        self.assertEqual(controller.page, "looking")
        controller.handle(offer)
        controller.press("close")
        self.assertEqual(sent[-1], {"answer": "later"})
        with self.subTest("a problem that does not stop"):
            controller, _ = self.make()
            controller.handle({**OFFER, "problems": [{"code": "battery", "detail": "20", "stops": False}]})
            self.assertIn("start", controller.buttons)
            self.assertIn("Pin còn 20%.", self.shown(controller))

    def test_names_are_text_not_markup(self) -> None:
        name = "<b>evil</b>&amp;"
        offer = {**OFFER, "upgrade_first": True, "removes": [name], "input_methods": [name],
                 "problems": [{"code": "held", "detail": name, "stops": True}]}
        controller, _ = self.make()
        controller.handle(offer)
        shown = self.shown(controller)
        self.assertIn(f"Bản nâng cấp này gỡ: {name}.", shown)
        self.assertIn(f"máy đang có {name}.", shown)
        self.assertIn(f"sudo apt-mark unhold {name}", shown)
        controller.handle({**CONVERTED, "ok": False, "code": "half", "detail": name})
        controller.handle({**CONVERTED, "ok": False, "code": "lmde", "detail": f"{name}\n{name}"})
        self.assertIn(name, self.shown(controller))

    def test_works_after_files_are_gone(self) -> None:
        copy = self.tmp / "lib"
        shutil.copytree(SRC / "caramos_convert", copy / "caramos_convert",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(SRC / "window", copy / "window")
        process = self.spawn(copy / "window", {"CARAMOS_CONVERT_WINDOW_LOG": "1", "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(self.read_line(process), {"type": "ready"})
        self.tell(process, OFFER)
        self.wait_for_page(process, "offer")
        shutil.rmtree(copy)
        self.tell(process, {"type": "progress", "stage": "finish", "done": 9, "total": 10})
        self.wait_for_page(process, "progress")
        self.tell(process, CONVERTED)
        self.wait_for_page(process, "converted")
        self.assertIsNone(process.poll())

    def test_result_stays_when_the_engine_ends(self) -> None:
        process = self.spawn(SRC / "window", {"CARAMOS_CONVERT_WINDOW_LOG": "1"})
        self.assertEqual(self.read_line(process), {"type": "ready"})
        self.tell(process, CONVERTED)
        self.wait_for_page(process, "converted")
        process.stdin.close()
        time.sleep(1.5)
        self.assertIsNone(process.poll())
        controller, _ = self.make()
        controller.handle({**CONVERTED, "ok": False, "code": "half"})
        controller.end_of_pipe()
        self.assertFalse(controller.closed)

    def test_end_of_pipe_while_asking_closes(self) -> None:
        process = self.spawn(SRC / "window")
        self.assertEqual(self.read_line(process), {"type": "ready"})
        self.tell(process, OFFER)
        process.stdin.close()
        self.assertEqual(process.wait(timeout=30), 0)
        self.assertEqual(process.stdout.read(), b"")
        for message in (OFFER, {"type": "progress", "stage": "fetch", "done": 1, "total": 3}):
            controller, sent = self.make()
            controller.handle(message)
            controller.end_of_pipe()
            self.assertTrue(controller.closed)
            self.assertEqual(sent, [])

    def test_lines_that_are_no_message_are_ignored(self) -> None:
        for line in (b"not json", b"[1]", b'{"type": "boom"}', b'{"type": "progress", "done": "1", "total": 2}',
                     b'{"type": "offer", "x": "' + b"a" * (64 * 1024) + b'"}'):
            self.assertIsNone(window.parse(line))
        self.assertEqual(window.parse(b'{"type": "wait"}'), {"type": "wait"})
        read, write = os.pipe()
        lines, ended = [], []
        reader = window.LineReader(read, lines.append, lambda: ended.append(True))
        os.write(write, b'{"type": "wait"}\n')
        for _ in range(7):  # more than a pipe holds: the reader empties it between the writes
            pump(0.05)
            os.write(write, b"x" * 10000)
        pump(0.2)
        os.write(write, b'tail\n{"type": "looking"}\n')
        os.close(write)
        pump(0.3)
        os.close(read)
        self.assertEqual(lines, [b'{"type": "wait"}', b'{"type": "looking"}'])
        self.assertEqual(ended, [True])
        self.assertEqual(reader.source, 0)


class PageTests(WindowCase):
    def test_language_follows_lang_and_switches(self) -> None:
        controller, _ = self.make(EN)
        controller.handle(OFFER)
        shown = self.shown(controller)
        self.assertIn("Turn this computer into CaramOS", shown)
        self.assertIn("Convert to CaramOS", shown)
        self.assertNotIn("Bắt đầu", shown)
        controller.lang_buttons["vi"].set_active(True)
        pump()
        shown = self.shown(controller)
        self.assertIn("Chuyển máy này sang CaramOS", shown)
        self.assertIn("Chuyển sang CaramOS", shown)
        for english in ("Start", "Later", "Make a Timeshift backup first", "Download:"):
            self.assertNotIn(english, shown)
        self.assertIn("English", shown)
        controller, _ = self.make({"LANG": "vi_VN.UTF-8", "LC_ALL": "C.UTF-8"})
        self.assertEqual(controller.lang, "en")

    def test_switch_keeps_the_choices(self) -> None:
        controller, sent = self.make()
        controller.handle(OFFER)
        controller.buttons["snapshot"].set_active(False)
        controller.lang_buttons["en"].set_active(True)
        pump()
        self.assertFalse(controller.buttons["snapshot"].get_active())
        controller.press("start")
        self.assertEqual(sent, [{"answer": "start", "snapshot": False}])

    def test_icons_follow_the_text_and_leave_no_hole(self) -> None:
        def images(widget) -> list:
            found = [widget] if isinstance(widget, Gtk.Image) else []
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    found += images(child)
            return found

        controller, _ = self.make()
        for name in window.ICONS:
            self.assertIsNotNone(controller.icons[(name, 48)], name)
        controller.handle(CONVERTED)
        self.assertEqual(len(images(controller.body)), 1)
        controller.icons = {}
        controller.render()
        self.assertEqual(images(controller.body), [])

    def test_way_back_is_saved(self) -> None:
        taken = self.home / "Cách quay lại Linux Mint.txt"
        taken.write_text("mine\n", encoding="utf-8")
        controller, _ = self.make()
        controller.handle(CONVERTED)
        controller.press("save-way-back")
        saved = self.home / "Cách quay lại Linux Mint (2).txt"
        self.assertEqual(saved.read_text(encoding="utf-8"), CONVERTED["way_back"])
        self.assertEqual(taken.read_text(encoding="utf-8"), "mine\n")
        self.assertIn(f"Đã lưu vào {saved}.", self.shown(controller))
        controller.press("save-way-back")
        self.assertTrue((self.home / "Cách quay lại Linux Mint (3).txt").exists())
        with self.subTest("a file that appears between the look and the write"):
            with mock.patch.object(window, "free_name", side_effect=[taken, self.home / "new.txt"]):
                self.assertEqual(window.save_way_back(self.home, "vi", "x"), self.home / "new.txt")
            self.assertEqual(taken.read_text(encoding="utf-8"), "mine\n")
        controller, _ = self.make()
        controller.handle({**CONVERTED, "way_back": ""})
        self.assertNotIn("save-way-back", controller.buttons)

    def test_later_says_restart_first(self) -> None:
        controller, _ = self.make()
        controller.handle(CONVERTED)
        self.assertIn("Máy đã là CaramOS", self.shown(controller))
        controller.press("restart-later")
        self.assertIn("Bạn nhớ khởi động lại trước đã nhé. Chỉ đăng xuất rồi đăng nhập lại thì chưa có giao diện "
                      "CaramOS.", self.shown(controller))
        controller.lang_buttons["en"].set_active(True)
        self.assertIn("Please restart first.", self.shown(controller))
        self.assertFalse(controller.closed)
        self.assertEqual(self.ran, [])
        controller.press("restart")
        self.assertEqual(self.ran, [list(window.RESTART)])
        controller.press("close")
        self.assertTrue(controller.closed)

    def test_input_method_row(self) -> None:
        for methods, expected in (([], None), (["Bamboo (IBus)"], "Bộ gõ: máy đang có Bamboo (IBus)."),
                                  (["Bamboo (IBus)", "Unikey (Fcitx 5)"],
                                   "Bộ gõ: máy đang có Bamboo (IBus) và Unikey (Fcitx 5).")):
            with self.subTest(methods=methods):
                controller, _ = self.make()
                controller.handle({**OFFER, "input_methods": methods})
                shown = self.shown(controller)
                if expected is None:
                    self.assertNotIn("Bộ gõ:", shown)
                else:
                    self.assertIn(expected, shown)
                    self.assertIn("Lotus", shown)

    def test_timeshift_rows(self) -> None:
        controller, _ = self.make()
        controller.handle({**OFFER, "timeshift": "off"})
        self.assertIn("timeshift", controller.buttons)
        self.assertIn("Máy chưa bật sao lưu Timeshift.", self.shown(controller))
        controller.handle({**OFFER, "timeshift": "missing"})
        self.assertNotIn("timeshift", controller.buttons)
        self.assertIn("Máy chưa bật sao lưu Timeshift.", self.shown(controller))

    def test_upgrade_first(self) -> None:
        controller, _ = self.make()
        controller.handle({**OFFER, "upgrade_first": True, "removes": ["synaptic", "gdebi"]})
        shown = self.shown(controller)
        self.assertIn("Máy sẽ lên Linux Mint 22.3 trước, đúng các bước nâng cấp của Mint.", shown)
        self.assertIn("Bản nâng cấp này gỡ: synaptic, gdebi.", shown)
        self.assertLess(shown.index("Bản nâng cấp này gỡ"), shown.index("Cần tải"))

    def test_question_after_a_failed_copy(self) -> None:
        for button, answer in (("continue", "continue"), ("stop", "stop")):
            controller, sent = self.make()
            controller.handle(OFFER)
            controller.press("start")
            controller.handle({"type": "ask", "code": "snapshot-failed"})
            self.assertIn("Chưa tạo được bản sao lưu.", self.shown(controller))
            controller.press(button)
            self.assertEqual(sent[-1], {"answer": answer})
            self.assertEqual(controller.page, "progress")

    def test_failures(self) -> None:
        log = "\n".join(f"line {number}" for number in range(100))
        controller, sent = self.make()
        controller.handle({"type": "result", "ok": False, "code": "half", "detail": log, "way_back": ""})
        shown = self.shown(controller)
        self.assertIn("Chưa chuyển xong", shown)
        self.assertIn("Máy vẫn dùng được. Bạn bấm Thử lại, hoặc khởi động lại, máy sẽ tự làm nốt.", shown)
        self.assertIn("Chi tiết", shown)
        self.assertIn("line 60\n", shown)
        self.assertNotIn("line 59\n", shown)
        controller.press("retry")
        self.assertEqual(sent, [{"answer": "retry"}])
        self.assertEqual(controller.page, "progress")
        self.assertTrue(controller.inhibited)
        for code, title in (("fetch-failed", "Chưa tải đủ, máy vẫn là Linux Mint như cũ."),
                            ("internal", "Chương trình gặp lỗi, máy vẫn là Linux Mint như cũ."),
                            ("upgraded-only", "Máy đã lên Linux Mint 22.3 nhưng chưa chuyển sang CaramOS.")):
            with self.subTest(code=code):
                controller, _ = self.make()
                controller.handle({"type": "result", "ok": False, "code": code, "detail": "", "way_back": ""})
                self.assertIn(title, self.shown(controller))
                self.assertIn("retry", controller.buttons)
        controller, _ = self.make()
        controller.handle({"type": "result", "ok": False, "code": "internal", "detail": "", "way_back": ""})
        self.assertIn("/var/log/caramos-convert.log", self.shown(controller))

    def test_a_release_that_is_halfway_out(self) -> None:
        """Nothing to fix and nothing broken, before the yes and after it: only a time to come back."""
        sentence = "CaramOS đang ra bản mới, máy chưa bị thay đổi gì."
        waits = {"code": "not-out-yet", "detail": "E: apt", "stops": True}
        controller, sent = self.make()
        controller.handle({**OFFER, "problems": [waits]})
        shown = self.shown(controller)
        self.assertIn("Chưa chuyển được lúc này", shown)
        self.assertIn(sentence, shown)
        self.assertNotIn("Cần xử lý trước khi chuyển", shown)
        self.assertNotIn("start", controller.buttons)
        controller.press("check")
        self.assertEqual(sent, [{"answer": "check"}])
        controller, _ = self.make()
        controller.handle({**OFFER, "problems": [waits, {"code": "held", "detail": "vlc", "stops": True}]})
        self.assertIn("Cần xử lý trước khi chuyển", self.shown(controller))
        controller, _ = self.make()
        with mock.patch.object(controller, "_status", wraps=controller._status) as status:
            controller.handle({"type": "result", "ok": False, "code": "not-out-yet", "detail": "E: apt", "way_back": ""})
        self.assertEqual(status.call_args.args[0], "dialog-information-symbolic")
        self.assertIn(sentence, self.shown(controller))
        self.assertIn("retry", controller.buttons)

    def test_no_retry_that_nobody_hears(self) -> None:
        """The engine ends after `stopped`; a refusal stays one."""
        for code, detail in (("stopped", ""), ("lmde", "Máy này chạy LMDE.\nThis computer runs LMDE.")):
            with self.subTest(code=code):
                controller, sent = self.make()
                controller.handle({"type": "result", "ok": False, "code": code, "detail": detail, "way_back": ""})
                self.assertEqual(set(controller.buttons), {"close"})
                controller.press("close")
                self.assertEqual((sent, controller.closed), ([], True))
        controller, _ = self.make(on_retry=lambda: None)
        controller.handle({"type": "result", "ok": False, "code": "stopped", "detail": "", "way_back": ""})
        self.assertIn("retry", controller.buttons)

    def test_half_that_no_start_finishes(self) -> None:
        half = {"type": "result", "ok": False, "code": "half", "detail": "", "way_back": ""}
        controller, _ = self.make()
        controller.handle(half)
        self.assertEqual(set(controller.buttons), {"retry", "restart"})
        controller, _ = self.make()
        controller.handle({**half, "by_itself": False})
        self.assertEqual(set(controller.buttons), {"retry"})
        self.assertNotIn("tự làm nốt", self.shown(controller))

    def test_reminder_retry_hands_over(self) -> None:
        asked = []
        controller, sent = self.make(on_retry=lambda: asked.append(True))
        controller.handle({"type": "result", "ok": False, "code": "half", "detail": "", "way_back": ""})
        controller.press("retry")
        self.assertEqual((asked, sent, controller.closed), ([True], [], True))

    def test_fits_768_at_125_percent(self) -> None:
        settings = Gtk.Settings.get_default()
        before = settings.get_property("gtk-xft-dpi")
        settings.set_property("gtk-xft-dpi", 120 * 1024)
        self.addCleanup(settings.set_property, "gtk-xft-dpi", before)
        offer = {**OFFER, "upgrade_first": True, "removes": ["synaptic", "gdebi", "apturl", "caribou"],
                 "input_methods": ["Bamboo (IBus)", "Unikey (Fcitx 5)"], "timeshift": "off",
                 "problems": [{"code": "battery", "detail": "20", "stops": False},
                              {"code": "foreign-source", "detail": "https://example.org/apt", "stops": False},
                              {"code": "metered", "detail": "", "stops": False}]}
        controller, _ = self.make()
        controller.handle(offer)
        pump(0.3)
        self.assertLessEqual(controller.window.get_allocated_height(), 768)
        self.assertLessEqual(controller.window.get_allocated_width(), 700)
        with self.subTest("more problems than fit: they scroll, the buttons stay"):
            controller.handle({**offer, "problems": [
                {"code": "source-line", "detail": f"/etc/apt/sources.list:{line}", "stops": True} for line in range(30)]})
            pump(0.3)
            self.assertLessEqual(controller.window.get_allocated_height(), 768)
            self.assertLessEqual(controller.outer_height(), 768)
            button = controller.buttons["check"]
            _, y = button.translate_coordinates(controller.window, 0, button.get_allocated_height())
            self.assertLessEqual(y, controller.window.get_allocated_height())



class FixRoundTests(WindowCase):
    """The review of Task 3 (task-3-review.md): I1, I2, M1, M4, M6 and M7."""

    def test_apps_that_were_left_out(self) -> None:
        """One sentence on the page of a computer that is CaramOS, and the command on a line of its own below it: no other
        button, nothing that looks like an error. No line of the command ends inside the name of a package."""
        ten = ["flameshot", "copyq", "copyq-plugins", "ddcutil", "fonts-crosextra-carlito", "pst-utils", "hw-probe", "xclip",
               "fastfetch", "systemd-zram-generator"]
        for apps in ([], ["hw-probe", "fastfetch"], ten):
            controller, _ = self.make()
            controller.handle({**CONVERTED, "left_out": apps})
            self.assertEqual(controller.page, "converted")
            self.assertEqual(set(controller.buttons), {"restart", "restart-later", "save-way-back"})
            sentence, command = texts.left_out(controller.lang, {"left_out": apps})
            shown = self.shown(controller)
            self.assertEqual("sudo apt install" in shown, bool(apps))
            self.assertIn(f"{sentence}\n{command}" if apps else "", shown)
            if apps:
                pump(0.2)
                box = next(child for child in controller.body.get_children() if command in words(child))
                layout = box.get_children()[1].get_layout()
                lines = [layout.get_line_readonly(number) for number in range(layout.get_line_count())]
                parts = [command[line.start_index:line.start_index + line.length].strip() for line in lines]
                self.assertEqual((" ".join(parts), len(parts) > 1), (command, apps is ten))

    def test_timeshift_ending_changes_only_the_offer(self) -> None:
        """I1: "Mở Timeshift" looks again when Timeshift ends, and only while the offer is the open question."""
        def open_and_end(controller) -> None:
            with mock.patch.object(window, "TIMESHIFT", (sys.executable, "-c", "import time; time.sleep(0.3)")):
                controller.press("timeshift")
            return None

        controller, sent = self.make()
        controller.handle({**OFFER, "timeshift": "off"})
        open_and_end(controller)
        pump(1.5)
        self.assertEqual(sent, [{"answer": "check"}])
        self.assertEqual(controller.page, "looking")
        with self.subTest("Timeshift ends during the work"):
            controller, sent = self.make()
            controller.handle({**OFFER, "timeshift": "off"})
            open_and_end(controller)
            controller.press("start")
            controller.handle({"type": "progress", "stage": "caramos", "done": 5, "total": 10})
            pump(1.5)
            self.assertEqual(sent, [{"answer": "start", "snapshot": False}])
            self.assertEqual(controller.page, "progress")
            self.assertNotIn("later", controller.buttons)
        with self.subTest("Timeshift ends after the result"):
            controller, sent = self.make()
            controller.handle({**OFFER, "timeshift": "off"})
            open_and_end(controller)
            controller.press("start")
            controller.handle(CONVERTED)
            pump(1.5)
            self.assertEqual(sent, [{"answer": "start", "snapshot": False}])
            self.assertEqual(controller.page, "converted")
            self.assertEqual(set(controller.buttons), {"restart", "restart-later", "save-way-back"})

    def test_retry_after_the_engine_has_gone(self) -> None:
        """I2: with the engine gone, "Thử lại" hands over to the menu entry, as the reminder does, and shows no work
        that nobody does."""
        for code in ("half", "fetch-failed", "internal"):
            with self.subTest(code=code):
                self.ran.clear()
                controller, sent = self.make()
                controller.handle({"type": "result", "ok": False, "code": code, "detail": "", "way_back": ""})
                controller.end_of_pipe()
                self.assertFalse(controller.closed)
                controller.press("retry")
                self.assertEqual(sent, [])
                self.assertEqual(self.ran, [list(window.RETRY)])
                self.assertTrue(controller.closed)
                self.assertFalse(controller.inhibited)
                self.assertNotEqual(controller.page, "progress")
        self.assertEqual(list(window.RETRY), ["/usr/bin/caramos-convert", "--window"])

        with self.subTest("the answer cannot be written"):
            self.ran.clear()

            def broken(_answer: dict) -> None:
                raise BrokenPipeError(32, "Broken pipe")

            controller = window.Controller(env=VI, send=broken, home=self.home, run=self.ran.append)
            self.addCleanup(controller.window.destroy)
            controller.handle({"type": "result", "ok": False, "code": "fetch-failed", "detail": "", "way_back": ""})
            controller.press("retry")
            self.assertEqual(self.ran, [list(window.RETRY)])
            self.assertTrue(controller.closed)
            self.assertFalse(controller.inhibited)
            self.assertNotEqual(controller.page, "progress")

        with self.subTest("the real program, after its engine has gone"):
            process = self.spawn(SRC / "window", {"CARAMOS_CONVERT_WINDOW_LOG": "1"})
            self.assertEqual(self.read_line(process), {"type": "ready"})
            self.tell(process, {"type": "result", "ok": False, "code": "half", "detail": "", "way_back": ""})
            self.wait_for_page(process, "half")
            process.stdin.close()
            time.sleep(1.0)
            self.assertIsNone(process.poll())

    def test_no_timeshift_says_what_comes_back(self) -> None:
        """M1: in the words of way 3 of the way back (Task 6), what somebody without a copy can and cannot get back."""
        controller, _ = self.make()
        controller.handle({**OFFER, "timeshift": "off"})
        shown = self.shown(controller)
        self.assertNotIn("thì phải cài lại", shown)
        self.assertIn("vẫn đưa được cả máy về Linux Mint", shown)
        self.assertIn("vài gói khác do CaramOS dựng lại", shown)
        self.assertNotIn("Linux Mint 22.3, không về lại", shown)
        controller.handle({**OFFER, "timeshift": "missing", "upgrade_first": True, "release": "22.1"})
        self.assertIn("Máy cũng ở lại Linux Mint 22.3, không về lại Linux Mint 22.1 được.", self.shown(controller))

    def test_offer_shows_that_it_scrolls(self) -> None:
        """M4: a scroll bar that can be seen, and the problems that stop above everything else."""
        controller, _ = self.make()
        self.assertFalse(controller.scroll.get_overlay_scrolling())
        controller.handle({**OFFER, "problems": [{"code": "held", "detail": "firefox", "stops": True},
                                                 {"code": "battery", "detail": "20", "stops": False}]})
        shown = self.shown(controller)
        self.assertLess(shown.index("Cần xử lý trước khi chuyển"), shown.index("Vẫn giữ nguyên:"))
        self.assertLess(shown.index("Vẫn giữ nguyên:"), shown.index("Bạn nên biết"))

    def test_many_accounts_scroll_in_their_own_list(self) -> None:
        """Task 15, M7: up to three accounts their lines stand in the page; with more, the lines scroll in a list of
        their own, so that the command and its button stay near the lead."""
        def offer(count: int) -> dict:
            detail = texts.home_detail([(f"user{number}", code, f"/home/user{number}/.config/dconf/user")
                                        for number in range(count) for code in ("locked", "unreadable")])
            return {**OFFER, "problems": [{"code": "home", "detail": detail, "stops": True}]}

        def inner(widget) -> list:
            found = []
            if isinstance(widget, Gtk.ScrolledWindow) and widget is not controller.scroll:
                found.append(widget)
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    found += inner(child)
            return found

        controller, _ = self.make()
        controller.handle(offer(3))
        self.assertEqual(inner(controller.window.get_child()), [])
        self.assertIn("user2: tệp /home/user2/.config/dconf/user đang bị khóa.", self.shown(controller))
        controller.handle(offer(10))
        lists = inner(controller.window.get_child())
        self.assertEqual(len(lists), 1)
        shown = "\n".join(words(lists[0]))
        self.assertIn("user0: tệp", shown)
        self.assertIn("user9: tệp", shown)
        pump(0.2)
        self.assertLess(lists[0].get_allocated_height(), 20 * 10)
        self.assertGreaterEqual(lists[0].get_allocated_height(), window.ACCOUNT_LINES_HEIGHT)

    def test_changed_offer_reads_as_words(self) -> None:
        """M6: a `stopped` because the computer changed after the yes is said in words, never as raw lines."""
        detail = "disk: /var 4200000000 1700000000\n+ caramos-extra\n- fcitx5\nremoves: gdebi"
        controller, _ = self.make()
        controller.handle({"type": "result", "ok": False, "code": "stopped", "detail": detail, "way_back": "",
                           "changed": True})
        shown = self.shown(controller)
        self.assertIn("Máy vừa thay đổi so với lúc bạn đồng ý, nên chưa bắt đầu.", shown)
        self.assertIn("Ổ chứa /var chỉ còn trống 1,7 GB, mà cần ít nhất 4,2 GB.", shown)
        self.assertIn("caramos-extra", shown)
        self.assertIn("Bạn dọn bớt rồi mở lại Chuyển sang CaramOS trong menu.", shown)
        self.assertNotIn("Kiểm tra lại", shown)
        for raw in ("disk:", "+ caramos", "- fcitx5", "removes:", "4200000000"):
            self.assertNotIn(raw, shown)

    def test_way_back_on_a_full_disk_leaves_no_file(self) -> None:
        """M7: a write that fails takes its empty file away again, and the next try gets the same name."""
        real = os.fdopen

        def full(fd, *args, **kwargs):
            stream = real(fd, *args, **kwargs)
            stream.write = mock.Mock(side_effect=OSError(28, "No space left on device"))
            return stream

        controller, _ = self.make()
        controller.handle(CONVERTED)
        with mock.patch.object(window.os, "fdopen", side_effect=full):
            controller.press("save-way-back")
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertIn("Chưa lưu được: No space left on device", self.shown(controller))
        controller.press("save-way-back")
        self.assertEqual([path.name for path in self.home.iterdir()], ["Cách quay lại Linux Mint.txt"])


class TogetherTests(WindowCase):
    """The real engine of Task 4b on the computer of engines.py, and this window: what the engine sent, or what it left
    for the reminder, read by `window.parse` and shown by the controller as the program would."""

    def setUp(self) -> None:
        super().setUp()
        cuts.quiet(self.addCleanup)
        self.number = 0

    def computer(self, rules: dict, **how: object) -> EngineComputer:
        self.number += 1
        return EngineComputer(self.tmp / f"computer-{self.number}", window=rules, **how)

    def sent_to_the_window(self, computer: EngineComputer) -> dict:
        """The last result that the engine wrote into the pipe, as the window reads its line."""
        message = window.parse(json.dumps(computer.results()[-1], ensure_ascii=False).encode())
        self.assertIsNotNone(message)
        return message

    def left_for_the_reminder(self, computer: EngineComputer) -> tuple[str, dict]:
        need = cli.reminder_needed(computer.root, self.home)
        self.assertIsNotNone(need)
        return need[0], need[1]

    def test_changed_offer_reaches_its_sentence(self) -> None:
        """The person said yes and logged out; a package was held during the download. The engine stops with the
        difference and `changed`; at the next login the page says why in words."""
        computer = self.computer({"offer": [START], "progress:fetch": ["close"]}, at_home="at first")
        computer.plan(meanwhile={"vlc": "hold ok config-files"})
        self.assertEqual(computer.run(), 4)
        message = window.parse((computer.root / cli.RESULT).read_bytes())
        self.assertEqual((message["code"], message["detail"], message["changed"]), ("stopped", "- vlc", True))
        kind, page = self.left_for_the_reminder(computer)
        self.assertEqual((kind, page), ("result", message))
        controller, _ = self.make(on_retry=lambda: None)
        controller.handle(page)
        shown = self.shown(controller)
        self.assertIn(texts.word("vi", "new-offer-window"), shown)
        self.assertIn(texts.word("vi", "change-drop", name="vlc"), shown)
        self.assertNotIn("- vlc", shown)

    def test_half_in_the_window_finishes_by_itself(self) -> None:
        """A `half` of a live conversation: the next start of the computer still tries, so "Khởi động lại" is there."""
        computer = self.computer({"offer": [START], "result": ["close"]}, fail=99, leaves={OTA: "install ok unpacked"},
                                 stuck=True)
        self.assertEqual(computer.run(), 4)
        message = self.sent_to_the_window(computer)
        self.assertEqual(message["code"], "half")
        controller, _ = self.make()
        controller.handle(message)
        self.assertIn(texts.word("vi", "half-body"), self.shown(controller))
        self.assertEqual(set(controller.buttons), {"retry", "restart"})

    def test_reminder_after_starts_that_did_not_finish(self) -> None:
        """One start of the computer that did not get through: the reminder says that the next one tries again. After
        the third, it says that none does, offers no restart, and "Thử lại" hands over to the menu entry."""
        computer = self.computer({"offer": [START]}, fail=99, leaves={OTA: "install ok unpacked"}, stuck=True)
        self.assertTrue(computer.cut("after-apt"))
        computer.at_home = False
        self.assertEqual(computer.run("--boot"), 4)
        kind, page = self.left_for_the_reminder(computer)
        self.assertEqual(kind, "retry")
        controller, _ = self.make(on_retry=lambda: None)
        controller.handle(page)
        self.assertIn(texts.word("vi", "half-body"), self.shown(controller))
        self.assertEqual(set(controller.buttons), {"retry", "restart"})
        for _ in (2, 3):
            self.assertEqual(computer.run("--boot"), 4)
        kind, page = self.left_for_the_reminder(computer)
        asked = []
        controller, sent = self.make(on_retry=lambda: asked.append(True))
        controller.handle(page)
        shown = self.shown(controller)
        self.assertIn(texts.word("vi", "half-stuck"), shown)
        self.assertNotIn(texts.word("vi", "half-body"), shown)
        self.assertEqual(set(controller.buttons), {"retry"})
        controller.press("retry")
        self.assertEqual((asked, sent, controller.closed), ([True], [], True))

    def test_retry_when_the_engine_has_gone(self) -> None:
        """The download failed, the engine ended with the pipe; "Thử lại" on that page starts the menu entry, which
        restarts the unit (test_together.MenuTests), and shows no work that nobody does."""
        computer = self.computer({"offer": [START], "result": ["close"]})
        computer.plan(fetch=1)
        self.assertEqual(computer.run(), 4)
        message = self.sent_to_the_window(computer)
        self.assertEqual(message["code"], "fetch-failed")
        controller, sent = self.make()
        controller.handle(message)
        self.assertIn(texts.result("vi", "fetch-failed")[0], self.shown(controller))
        controller.end_of_pipe()
        controller.press("retry")
        self.assertEqual((sent, self.ran, controller.closed), ([], [[cli.PROGRAM, "--window"]], True))
        self.assertNotEqual(controller.page, "progress")

    def test_reminder_shows_a_result_once(self) -> None:
        """A result that nobody saw: `caramos-convert --reminder` shows it at the next login, and then no more."""
        computer = self.computer({"offer": [START], "progress:fetch": ["close"]}, at_home="at first")
        computer.plan(fetch=1)
        self.assertEqual(computer.run(), 4)
        shown, started = [], []

        def show(page: dict, *, on_retry) -> int:
            """window.show without its main loop: the same controller, and a press of "Thử lại"."""
            controller, _ = self.make(on_retry=on_retry)
            controller.handle(page)
            shown.append(self.shown(controller))
            controller.press("retry")
            return 0

        with (mock.patch.object(window, "show", show),
              mock.patch.object(cli.subprocess, "Popen", lambda command, **_: started.append(command))):
            self.assertEqual(cli.remind(root=computer.root, home=self.home), 0)
            self.assertEqual(cli.remind(root=computer.root, home=self.home), cli.CONVERTED)
        self.assertEqual(len(shown), 1)
        for words in texts.result("vi", "fetch-failed"):
            self.assertIn(words, shown[0])
        self.assertEqual(started, [[cli.PROGRAM, "--window"]])


if __name__ == "__main__":
    unittest.main()
