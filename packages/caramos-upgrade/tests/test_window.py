"""The window of the upgrade, under Xvfb: every page in both languages, what the buttons say to the program, and that it can be
used without a mouse and without seeing it. What it has from caramos-convert is tested there."""

from __future__ import annotations

import dataclasses
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from caramos_upgrade import finding, messages, pages, rehearse, texts
from window_messages import ARMED, COPY, NAMES, NO_WAY, NOTES, OFFER, OTHER, PAGES, TOLD, UPGRADED, report

SRC = Path(messages.__file__).resolve().parents[1]
VI, EN = {"LANG": "vi_VN.UTF-8", "HOME": "/nonexistent"}, {"LANG": "en_US.UTF-8", "HOME": "/nonexistent"}
shared = window = Gtk = Atk = Gdk = None


def setUpModule() -> None:
    """The display and the helpers of the sister's tests. Its file has the same name as this one."""
    global shared, window, Gtk, Atk, Gdk
    import importlib.util
    spec = importlib.util.spec_from_file_location("convert_test_window", SRC.parents[1] / "caramos-convert/tests/test_window.py")
    shared = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shared)
    shared.setUpModule()
    from caramos_upgrade import window as module
    from gi.repository import Atk as atk
    from gi.repository import Gdk as gdk
    window, Gtk, Atk, Gdk = module, shared.Gtk, atk, gdk


def tearDownModule() -> None:
    if shared is not None:
        shared.tearDownModule()


class PageTextTests(unittest.TestCase):
    """What can be said without a screen."""

    def test_both_languages_have_the_same(self) -> None:
        for table in (pages.WORDS, pages.STAGE_WORDS):
            self.assertEqual(set(table["vi"]), set(table["en"]))
            for key in table["vi"]:
                fields = [set(re.findall(r"{(\w+)}", table[lang][key])) for lang in ("vi", "en")]
                self.assertEqual(*fields, key)
        for text in [*pages.WORDS["vi"].values(), *pages.WORDS["en"].values()]:
            self.assertNotRegex(text, r"hãng|Linux 7|migration")

    def test_every_finding_of_the_trial_run_is_said(self) -> None:
        for code in (*rehearse.STOPS, *rehearse.NOTES):
            line = f"{code} lan x" if code in finding.OF_AN_ACCOUNT or code.startswith("lost-") else f"{code} x"
            for lang in ("vi", "en"):
                found, notes = pages.trial(lang, {"lines": [line]})
                self.assertEqual((bool(found), bool(notes)), (code in rehearse.STOPS, code in rehearse.NOTES), code)

    def test_a_source_is_named_once(self) -> None:
        address = "https://download.docker.com/linux/ubuntu"
        offer = messages.offer(report(problems=[["foreign-src", address, False]]), NAMES, COPY, [address])
        self.assertEqual(pages.offer_problems("vi", offer), ([], []))
        self.assertEqual("".join(text for line in pages.offer_lines("vi", offer) for text, _ in line).count("download.docker.com"), 1)

    def test_an_edition_that_nobody_has_tried_stops(self) -> None:
        stopping, _ = pages.offer_problems("vi", messages.offer(report(problems=[["untried", "Xfce", False]]), NAMES, COPY))
        self.assertIn("Xfce", stopping[0][0])

    def test_no_room_for_the_way_back(self) -> None:
        for way, words in ((NO_WAY, "cần 9,0 GB"), (None, "bật Timeshift")):
            [(sentence, _, details)], _ = pages.offer_problems("vi", messages.offer(report(), NAMES, way))
            self.assertIn(words, sentence)
            self.assertEqual(details, "")

    def test_how_long(self) -> None:
        """Real ones took 25 minutes after 421 seconds in the copy, and 33 after 781."""
        for seconds, minutes in ((421, 25), (781, 50), (60, 15), (0, 0)):
            self.assertEqual(messages.minutes(report(numbers={"upgrade": seconds})), minutes)

    def test_a_report_as_it_is(self) -> None:
        """So the engine sends it: the fields of the Report, and below `report` after a trial run."""
        address = "https://download.docker.com/linux/ubuntu"
        given = report(problems=[["foreign-src", address, False]], off=[address], lines=["package vlc"], numbers={"upgrade": 421})
        with mock.patch.object(messages, "known", return_value=NAMES):
            offer = messages.understood({"type": "offer", "code": "", "can": True, **dataclasses.asdict(given)})
            self.assertEqual({key: offer[key] for key in ("download_bytes", "leaves", "replaced", "off")},
                             {**{key: OFFER[key] for key in ("download_bytes", "leaves", "replaced")}, "off": [address]})
            self.assertEqual(offer["way"]["kind"], "unknown")
            said = "".join(text for line in pages.offer_lines("vi", offer) for text, _ in line)
            # Nobody knows yet whether a copy can be made: no days are promised, and it is said what happens without one.
            self.assertNotIn("30 ngày", said)
            self.assertIn("Không cất được thì máy dừng lại và không nâng", said)
            failed = messages.understood({**messages.result("rehearsal"), "report": dataclasses.asdict(given)})
        self.assertIn("VLC", pages.result("vi", failed).found[0][0])
        self.assertEqual(failed["minutes"], 25)

    def test_every_end_of_the_engine_has_a_page(self) -> None:
        """The codes of endings.py. An unknown one is an error of the program."""
        for code in ("armed", "disarmed", "half", "lost-files", "changed", "damaged", "weak", "interrupted", "other-update", "closed", "no-way-back",
                     "snapshot-failed", "problems", "stopped", "busy", "upgraded", *pages.REFUSALS, *texts.ENDS["vi"]):
            for lang in ("vi", "en"):
                self.assertNotEqual(pages.result(lang, messages.result(code)).title, pages.word(lang, "internal-title"), code)

    def test_what_holds_a_cut_upgrade_up(self) -> None:
        for lang, words in (("vi", "vlc và mpv được cài sau"), ("en", "because of vlc and mpv")):
            found = pages.result(lang, messages.result("half", by_itself=False, way={"kind": "copy"}, blocked=["vlc", "mpv"])).found
            self.assertIn(words, found[0][0])
            self.assertEqual(found[0][1], "sudo dpkg --remove vlc mpv")
            self.assertEqual(pages.result(lang, messages.result("half", by_itself=False, blocked=[])).found, [])
            for way, actions in (({"kind": "copy"}, ("back", "close")), ({"kind": "none"}, ("close",))):
                page = pages.result(lang, messages.result("lost-files", way=way))
                self.assertEqual(page.actions, actions)
                self.assertNotRegex(page.body, "Mất mạng|network")

    def test_until_when(self) -> None:
        self.assertEqual(UPGRADED["way"]["until"], COPY.made + 30 * 86400)
        self.assertFalse(messages.upgraded(TOLD)["way"].get("until"))

    def test_no_app_that_is_not_in_the_menu(self) -> None:
        """Mint's Update Manager is not in the menu of CaramOS since 1.5.4 (release_history.py of caramos-ota)."""
        for lang in ("vi", "en"):
            said = " ".join(line for line, _, _ in pages._different(lang, {"notes": ["waiting 12"]}))
            self.assertNotRegex(said, r"Trình quản lý cập nhật|Update Manager")
            self.assertIn("12", said)

    def test_back_on_1_7_the_folder_of_the_newer_settings(self) -> None:
        """back.py notes when it put the settings and the data of services of CaramOS 2 aside; they go 30 days later."""
        moment = time.mktime((2027, 1, 10, 12, 0, 0, 0, 0, -1))
        for lang, until in (("vi", "9/2/2027"), ("en", "2027-02-09")):
            said = pages.result(lang, {"type": "result", "ok": True, "code": "returned", "notes": [f"after-2.0 {moment:.0f}"]}).notes
            self.assertEqual(len(said), 1)
            self.assertIn("/var/lib/caramos-upgrade/after-2.0", said[0][0])
            self.assertIn(until, said[0][0])
        self.assertEqual(pages.result("vi", {"type": "result", "ok": True, "code": "returned", "notes": []}).notes, [])

    def test_the_files_that_were_put_aside(self) -> None:
        notes = [f"saved /etc/{name}" for name in "abcdef"]
        [(said, _, _)] = pages.result("vi", {**TOLD, "off": [], "replaced": [], "notes": notes}).notes
        self.assertIn("/etc/a, /etc/b, /etc/c, /etc/d và 2 file khác", said)
        self.assertIn("/var/backups/caramos-1.7", said)

    def test_notes_of_the_first_start(self) -> None:
        said = [line for line, _, _ in pages.result("vi", {**TOLD, "off": [], "replaced": [], "notes": ["grub-disk", "waiting 12", "ota x",
                                                                                                       "ours y", "kept /etc/a"]}).notes]
        self.assertEqual(len(said), 4)
        self.assertIn("12 bản cập nhật", said[1])


class Process:
    """What the runner of the window gives back for a command that runs."""
    pid = 4242


class WindowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ran: list[list[str]] = []
        self.sent: list[dict] = []
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-window-")))

    def make(self, *given: dict, env: dict = VI, press: str = "", **more: object):
        one = window.Controller(env=env, send=self.sent.append, home=self.home, run=self.ran.append, **more)
        self.addCleanup(one.window.destroy)
        for message in given:
            one.handle(json.loads(json.dumps(message)))
            if press and message is given[0] and len(given) > 1:
                one.press(press)
        if press and len(given) == 1:
            one.press(press)
        shared.pump()
        return one

    def shown(self, one) -> str:
        return "\n".join(shared.words(one.window.get_child()))

    def test_every_page(self) -> None:
        for name, given, press in PAGES:
            seen = {}
            for lang, env in (("vi", VI), ("en", EN)):
                with self.subTest(page=name, lang=lang):
                    one = self.make(*given, env=env, press=press)
                    seen[lang] = self.shown(one)
                    # Only under "Chi tiết" the packages have their own names.
                    text = "\n".join(line for line in seen[lang].splitlines() if not line.startswith("baobab, "))
                    self.assertNotRegex(text, r"[{}]|None|  [.,]|\.desktop|gnome-calendar|lost-|caramos-upgrade ")
                    self.assertTrue(one.titles[0].is_focus(), "the page begins at its title")
                    self.assertTrue(one.buttons or one.page == "progress")
                    one.window.destroy()
            self.assertNotEqual(seen["vi"], seen["en"])

    def test_the_offer(self) -> None:
        one = self.make(OFFER)
        said = self.shown(one)
        for words in ("Có gì mới", "Lịch, Terminal, Trình quản lý kho nén và Trình theo dõi hệ thống", "Sẽ không còn: Bộ phân tích sức chứa đĩa",
                      "2,3 GB", "nửa tiếng", "30 ngày", "Để sau"):
            self.assertIn(words, said)
        one.press("start")
        self.assertEqual((self.sent, one.page), ([{"answer": "start"}], "progress"))
        self.assertIn("stop", one.buttons)

    def test_another_program_installs_something_in_the_middle(self) -> None:
        """That can take an hour, and nobody has to wait for it."""
        one = self.make(OFFER, messages.progress("wait", 72, 100), press="start")
        self.assertIn("Máy đang cài phần mềm khác", self.shown(one))
        self.assertIn("stop", one.buttons)

    def test_with_something_in_the_way(self) -> None:
        one = self.make(messages.offer(report(problems=[["held", "vlc", True]]), NAMES, COPY))
        self.assertNotIn("start", one.buttons)
        self.assertNotIn("Thời gian", self.shown(one))
        one.press("check")
        self.assertEqual(self.sent, [{"answer": "check"}])

    def test_later_changes_nothing(self) -> None:
        one = self.make(OFFER, press="later")
        self.assertEqual((self.sent, self.ran, one.closed), ([{"answer": "later"}], [], True))

    def test_nobody_goes_on_without_a_way_back(self) -> None:
        self.assertNotIn("start", self.make(messages.offer(report(), NAMES, None)).buttons)
        one = self.make(OFFER, {"type": "ask", "code": "snapshot-failed"}, press="start")
        self.assertNotIn("continue", one.buttons)
        self.assertIn("Chưa cất được bản sao", self.shown(one))

    def test_asked_once_more(self) -> None:
        """More would go than was agreed to. Whoever closes the window then says no."""
        one = self.make(OFFER, {**OFFER, "code": "other-offer"}, press="start")
        shown = self.shown(one)
        self.assertLess(0, shown.index("vừa khác đi so với lúc nãy"))
        self.assertLess(shown.index("vừa khác đi so với lúc nãy"), shown.index("Có gì mới"))
        one.window.close()
        shared.pump()
        self.assertEqual(self.sent[-1], {"answer": "later"})

    def test_what_is_different_is_said(self) -> None:
        shown = self.shown(self.make(OFFER, OTHER, press="start"))
        self.assertIn("Giờ sẽ gỡ thêm: VLC và 1 gói khác. Giờ sẽ tắt thêm kho: download.docker.com.", shown)
        self.assertNotIn("vừa khác đi", shown)
        many = pages.different("vi", {"removals": ["a", "b", "c", "d", "e", "f", "libx"]})
        self.assertEqual(many, ["Giờ sẽ gỡ thêm: a, b, c, d và 3 gói khác."])

    def test_how_many_packages_the_trial_has_done(self) -> None:
        def step(done: int, packages: tuple[int, ...] = ()) -> dict:
            return {**messages.progress("rehearse", done, 100), **({"packages": list(packages)} if packages else {})}

        one = self.make(OFFER, step(36), press="start")
        self.assertNotIn("giải nén", self.shown(one))
        one.handle(step(37, (12, 3, 741)))
        self.assertIn("Đã giải nén 12 và cài xong 3 trong số 741 gói.", self.shown(one))
        one.handle(step(37, (13, 3, 741)))
        self.assertIn("Đã giải nén 13 ", self.shown(one))
        self.assertEqual(self.shown(one).count("giải nén"), 1)
        one.handle(step(60))
        self.assertFalse(one.count.get_visible())

    def test_nothing_comes(self) -> None:
        """The bar stands still in a large file too: only words tell that the network is gone. They go when it is back."""
        one = self.make(OFFER, messages.progress("fetch", 5, 100), press="start")
        self.assertNotIn("xem lại mạng", self.shown(one))
        one.handle({**messages.progress("fetch", 5, 100), "still": True})
        self.assertIn("có mạng là máy tự tải tiếp", self.shown(one))
        one.handle(messages.progress("fetch", 6, 100))
        self.assertFalse(one.count.get_visible())

    def test_all_of_it_once_more(self) -> None:
        """Another trial run of twenty minutes, and nobody was told why."""
        one = self.make(OFFER, messages.progress("rehearse", 70, 100), press="start")
        for stage in ("look", "fetch", "rehearse"):
            one.handle({**messages.progress(stage, 72, 100), "again": True})
            self.assertIn("chạy thử lại từ đầu", self.shown(one))
        one.handle({**messages.progress("rehearse", 72, 100), "again": True, "packages": [12, 3, 741]})
        shown = self.shown(one)
        self.assertIn("chạy thử lại từ đầu", shown)
        self.assertIn("Đã giải nén 12 ", shown)

    def test_nobody_counts_the_tries(self) -> None:
        """The person saw one cut and one restart, and the page spoke of three tries."""
        for lang in ("vi", "en"):
            for way in ({"kind": "copy"}, {"kind": "none"}):
                self.assertNotRegex(pages.result(lang, {"code": "half", "by_itself": False, "way": way}).body, "(?i)ba lần|three")

    def test_a_long_wait_is_explained(self) -> None:
        """Nine minutes of "Đang xem máy này…" on an old hard disk, without another word."""
        with mock.patch.object(window, "LONG_SECONDS", 0.2):
            for given in ([messages.looking()], [OFFER, messages.progress("rehearse", 35, 100)]):
                one = self.make(*given, press="start" if len(given) > 1 else "")
                self.assertFalse(one.long.get_visible())
                shared.pump(0.4)
                self.assertTrue(one.long.get_visible())
                self.assertIn("khoảng mười phút", one.long.get_text())
            one.handle({**messages.progress("rehearse", 36, 100), "packages": [1, 0, 741]})
            self.assertFalse(one.long.get_visible())

    def test_no_trial_no_word_about_one(self) -> None:
        for code in ("problems", "dpkg-broken"):
            [given] = [given for name, given, _ in PAGES if name == code]
            shown = self.shown(self.make(*given))
            self.assertNotIn("Chạy thử thấy", shown)
            self.assertIn("Cần xử lý trước khi nâng", shown)

    def test_a_network_that_costs(self) -> None:
        self.make(messages.offer(report(problems=[["metered", "", False]]), NAMES, COPY), press="start")
        self.assertEqual(self.sent, [{"answer": "start", "metered": True}])

    def test_restart(self) -> None:
        one = self.make(ARMED, press="restart-upgrade")
        self.assertEqual((self.sent, self.ran), ([{"answer": "restart"}], []))
        self.assertIn("25 phút", self.shown(one))
        one = self.make(ARMED)
        one.end_of_pipe()
        one.press("restart-upgrade")
        self.assertEqual(self.ran, [list(window.base.RESTART)])

    def test_the_program_dies(self) -> None:
        """Before a result, at whatever page: the person reads what became of the computer, and can go on."""
        for given, press in (([messages.looking()], ""), ([OFFER], ""), ([OFFER, messages.progress("rehearse", 41, 100)], "start")):
            with mock.patch.object(window, "armed", return_value=False):
                one = self.make(*given, press=press)
                one.end_of_pipe()
            shared.pump()
            self.assertFalse(one.closed)
            self.assertIn("Chương trình dừng giữa chừng", self.shown(one))
            self.assertIn("chưa đổi gì", self.shown(one))
            self.ran.clear()
            one.press("retry")
            self.assertEqual(self.ran, [["/usr/bin/caramos-upgrade", "--window"]])
        with mock.patch.object(window, "armed", return_value=True):
            one = self.make(OFFER, messages.progress("arm", 73, 100), press="start")
            one.end_of_pipe()
        shared.pump()
        self.assertIn("Lần khởi động tới, máy sẽ lên CaramOS 2", self.shown(one))
        self.assertIn("disarm", one.buttons)

    def test_the_reminder_that_it_is_armed(self) -> None:
        one = self.make({**messages.result("armed"), "later": True}, on_retry=lambda: None)
        self.assertEqual((one.page, set(one.buttons)), ("later", {"restart-upgrade", "close", "disarm"}))
        one.press("disarm")
        self.assertEqual(self.ran, [["/usr/bin/caramos-upgrade", "--disarm"]])

    def test_a_disk_that_was_filled_meanwhile(self) -> None:
        shown = self.shown(self.make(messages.result("room", detail="/ 9000000000 4000000000\n/boot 400000000 100000000")))
        for words in ("chưa đổi gì", "9,0 GB", "/boot"):
            self.assertIn(words, shown)

    def test_restart_later(self) -> None:
        """Any start upgrades now. Whoever puts it off has to know that, and can still call it off."""
        one = self.make(ARMED, press="restart-later")
        self.assertIn("Tắt máy rồi bật lại thì máy cũng nâng", self.shown(one))
        self.assertIn("disarm", one.buttons)
        self.assertEqual(self.ran, [])

    def test_call_it_off(self) -> None:
        one = self.make(ARMED, press="disarm")
        self.assertEqual((self.sent, one.page), ([{"answer": "disarm"}], "progress"))
        one.handle(messages.result("disarmed"))
        self.assertIn("Khởi động lại thì máy cũng không nâng nữa", self.shown(one))

    def test_call_it_off_when_the_program_has_ended(self) -> None:
        """The command asks for a password, which the person may not give, or fails. The window stays until it has ended,
        and the link of the next start says what has become of it."""
        for still_armed, words, page in ((False, "Khởi động lại thì máy cũng không nâng nữa", "disarmed"),
                                         (True, "Chưa hủy được. Lần khởi động tới, máy vẫn sẽ nâng", "later")):
            with self.subTest(still_armed=still_armed):
                self.ran.clear()
                one = self.make(ARMED)
                one.end_of_pipe()
                one.run = lambda argv: self.ran.append(argv) or Process()
                with mock.patch.object(window.GLib, "child_watch_add") as watch:
                    one.press("disarm")
                self.assertEqual((self.sent, self.ran, one.closed), ([], [["/usr/bin/caramos-upgrade", "--disarm"]], False))
                self.assertIn("Đợi một chút", self.shown(one))
                with mock.patch.object(window, "armed", return_value=still_armed):
                    watch.call_args.args[-1](Process.pid, 0 if not still_armed else 126 << 8)
                shared.pump()
                self.assertFalse(one.closed)
                self.assertIn(words, self.shown(one))
                self.assertEqual(one.page, page)
                if still_armed:
                    self.assertIn("disarm", one.buttons)

    def test_closing_a_computer_that_is_armed(self) -> None:
        """Any start upgrades, also one by somebody else. Whoever closes the window reads that once."""
        one = self.make(ARMED)
        one.window.close()
        shared.pump()
        self.assertFalse(one.closed)
        self.assertEqual(one.page, "later")
        self.assertIn("Tắt máy rồi bật lại thì máy cũng nâng", self.shown(one))
        one.window.close()
        shared.pump()
        self.assertEqual((one.closed, self.sent), (True, []))

    def test_try_again(self) -> None:
        one = self.make(messages.failed(report(lines=["room"]), NAMES))
        one.press("retry")
        self.assertEqual((self.sent, one.page, one.started), ([{"answer": "retry"}], "looking", False))
        one = self.make(messages.failed(report(lines=["room"]), NAMES))
        one.end_of_pipe()
        one.press("retry")
        self.assertEqual(self.ran, [["/usr/bin/caramos-upgrade", "--window"]])

    def test_the_way_back(self) -> None:
        """Asked once more, and the safe answer leaves everything."""
        one = self.make(UPGRADED, press="back")
        self.assertEqual((self.ran, one.page), ([], "back"))
        one.press("back-stay")
        self.assertEqual((self.ran, one.page), ([], "upgraded"))
        one.press("back")
        one.lang_buttons["en"].set_active(True)   # the question stays when the language changes
        self.assertIn("Go back to CaramOS 1.7?", self.shown(one))
        one.press("back-go")
        self.assertEqual(self.ran, [["/usr/bin/caramos-upgrade", "--go-back"]])

    def test_the_notes_of_the_new_version(self) -> None:
        """Nobody who came up from 1.7 was ever offered 2.0's notes. The button is there only when there are some."""
        with mock.patch.object(window, "has_notes", return_value=False):
            self.assertNotIn("news", self.make(UPGRADED).buttons)
        with mock.patch.object(window, "has_notes", return_value=True):
            one = self.make(UPGRADED, press="news")
            self.assertEqual((self.ran, one.page), ([["/usr/bin/caramos-ota-notifier", "--whats-new"]], "upgraded"))
            self.assertLessEqual({"use", "news", "back"}, set(one.buttons))
            self.assertNotIn("news", self.make(ARMED).buttons)

    def test_an_update_center_without_that_page(self) -> None:
        for state in (None, mock.Mock(running_version_rows=lambda _version: []), mock.Mock(running_version_rows=lambda _version: [("a", "b")])):
            with mock.patch.dict(sys.modules, {"caramos_ota": mock.Mock(), "caramos_ota.release_metadata": mock.Mock(PRODUCT_VERSION="2.0.0"),
                                               "caramos_ota_notifier": mock.Mock(), "caramos_ota_notifier.state": state}):
                self.assertEqual(state is not None and bool(state.running_version_rows("")), window.has_notes())

    def test_the_way_back_that_does_not_begin(self) -> None:
        """No password, or an error: the person reads it, and the question stays."""
        one = self.make(UPGRADED, press="back")
        one.run = lambda argv: Process()
        with mock.patch.object(window.GLib, "child_watch_add") as watch:
            one.press("back-go")
        self.assertFalse(one.closed)
        watch.call_args.args[-1](Process.pid, 127 << 8)
        shared.pump()
        self.assertEqual(one.page, "back")
        self.assertIn("Chưa về được, máy vẫn là CaramOS 2", self.shown(one))
        self.assertIn("back-go", one.buttons)
        one.run = lambda argv: Process()
        with mock.patch.object(window.GLib, "child_watch_add") as watch:
            one.press("back-go")
        watch.call_args.args[-1](Process.pid, 0)
        self.assertTrue(one.closed)

    def test_the_stop_was_heard(self) -> None:
        one = self.make({"type": "progress", "stage": "rehearse", "done": 60, "total": 100})
        one.press("stop")
        self.assertEqual(one.buttons["stop"].get_label(), "Đang dừng…")
        one.handle({"type": "progress", "stage": "rehearse", "done": 61, "total": 100})
        self.assertEqual((one.buttons["stop"].get_label(), one.buttons["stop"].get_sensitive()), ("Đang dừng…", False))
        one.lang_buttons["en"].set_active(True)
        self.assertEqual(one.buttons["stop"].get_label(), "Stopping…")

    def test_the_way_back_from_the_middle(self) -> None:
        """The computer has never reached CaramOS 2, so no word says that it has."""
        one = self.make(messages.result("half", by_itself=False, way={"kind": "copy"}), press="back")
        for lang, stay, failed in (("vi", "Để sau", "vẫn đang nâng dở"), ("en", "Not now", "still unfinished")):
            one.lang_buttons[lang].set_active(True)
            self.assertEqual(one.buttons["back-stay"].get_label(), stay)
            one._go_back_ended(127 << 8)
            self.assertIn(failed, self.shown(one))
            one.note = ""
        one.press("back-stay")
        self.assertEqual(one.page, "half")

    def test_the_question_alone(self) -> None:
        """From the Update Center: no other page is behind it."""
        one = self.make(messages.result("ask-back"))
        self.assertIn("Về lại CaramOS 1.7?", self.shown(one))
        one.lang_buttons["en"].set_active(True)
        self.assertIn("Go back to CaramOS 1.7?", self.shown(one))
        one.run = lambda argv: self.ran.append(argv) or Process()
        with mock.patch.object(window.GLib, "child_watch_add") as watch:
            one.press("back-go")
            self.assertIn("One moment", self.shown(one))
            watch.call_args.args[-1](Process.pid, 126 << 8)
        self.assertIn("back-go", one.buttons)
        self.assertEqual(self.ran, [["/usr/bin/caramos-upgrade", "--go-back"]])
        one.press("back-stay")
        self.assertTrue(one.closed)

    def test_no_way_back_no_button(self) -> None:
        self.assertNotIn("back", self.make({**UPGRADED, "way": {"kind": "none"}}).buttons)
        self.assertIn("back", self.make(messages.result("half", by_itself=False, way={"kind": "timeshift"})).buttons)

    def test_without_a_mouse(self) -> None:
        """Tab comes to every button, and on none of the pages the window opens at one."""
        for name, given, press in PAGES:
            one = self.make(*given, press=press)
            wanted, met = set(one.buttons.values()), set()
            self.assertNotIsInstance(one.window.get_focus(), Gtk.Button, name)
            for _ in range(40):
                one.window.child_focus(Gtk.DirectionType.TAB_FORWARD)
                met.add(one.window.get_focus())
            self.assertLessEqual({button for button in wanted if button.get_sensitive()}, met, name)
            one.window.destroy()

    def test_no_page_scrolls_without_need(self) -> None:
        """The screen of the tests has 768 lines."""
        for name, given, press in PAGES:
            for env in (VI, EN):
                one = self.make(*given, env=env, press=press)
                shared.pump(0.1)
                bar = one.scroll.get_vadjustment()
                full = one.outer_height() >= 700
                self.assertTrue(full or bar.get_upper() <= bar.get_page_size(), (name, env["LANG"], bar.get_upper(), bar.get_page_size()))
                one.window.destroy()

    def test_details_open(self) -> None:
        one = self.make(messages.result("fetch-failed", detail="E: a\nE: b\nE: c"))
        before = one.outer_height()
        [details] = [child for child in one.body.get_children() if isinstance(child, Gtk.Expander)]
        details.set_expanded(True)
        shared.pump(0.4)
        self.assertGreater(one.outer_height(), before + 20)

    def test_for_a_screen_reader(self) -> None:
        one = self.make(OFFER)
        accessible = one.window.get_accessible()
        self.assertEqual((accessible.get_role(), accessible.get_description()), (Atk.Role.DIALOG, "Lên CaramOS 2"))
        self.assertEqual(one.titles[0].get_accessible().get_role(), Atk.Role.HEADING)
        for button in (*one.buttons.values(), *one.lang_buttons.values()):
            self.assertTrue(button.get_accessible().get_name())
        one.press("start")
        self.assertEqual(one.bar.get_accessible().get_name(), "Đã xong tới đâu")

    def test_a_moving_bar_leaves_the_keyboard_alone(self) -> None:
        one = self.make(OFFER, messages.progress("fetch", 1, 9), press="start")
        one.buttons["stop"].grab_focus()
        one.handle(messages.progress("fetch", 2, 9))
        self.assertTrue(one.buttons["stop"].is_focus())

    def test_notes_after_a_good_trial_run(self) -> None:
        said = self.shown(self.make(messages.armed(report(lines=NOTES), NAMES, COPY)))
        for words in ("Bạn nên biết", "/etc/samba/smb.conf", "lan sẽ không còn: ứng dụng Bộ phân tích", "Lịch có ứng dụng mới thay", "minh: thư mục riêng"):
            self.assertIn(words, said)

    def test_as_a_program(self) -> None:
        """Without a computer below it: ready, the offer, a yes, the end; and one page alone."""
        with tempfile.TemporaryFile() as errors:
            process = subprocess.Popen([sys.executable, "-I", str(SRC / "window")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=errors, env={**os.environ, **VI}, cwd="/")
            self.assertEqual(json.loads(process.stdout.readline()), {"type": "ready"})
            process.stdin.write((json.dumps(OFFER) + "\n").encode())
            process.stdin.close()   # the program is gone before a result: the window stays and says so
            time.sleep(1)
            self.assertIsNone(process.poll())
            process.kill()
            process.wait(30)
            process.stdout.close()
            alone = subprocess.Popen([sys.executable, "-I", str(SRC / "window"), "--page"], stdin=subprocess.PIPE, stderr=errors,
                                     env={**os.environ, **VI, "CARAMOS_CONVERT_WINDOW_LOG": "1"}, cwd="/")
            alone.stdin.write((json.dumps(UPGRADED) + "\n").encode())
            alone.stdin.close()
            end = time.monotonic() + 30
            seen = b""
            while b"page upgraded" not in seen and time.monotonic() < end:
                time.sleep(0.1)
                errors.seek(0)
                seen = errors.read()
            alone.kill()
            alone.wait()
            self.assertIn(b"page upgraded", seen)


if __name__ == "__main__":
    unittest.main()
