"""The words of the window and the text form (plan-phase-3.md, Task 3): every code in both languages, nothing left
unfilled, none of the words the project does not use."""

from __future__ import annotations

import re
import sys
import unicodedata
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from caramos_convert import texts  # noqa: E402

# The plan's table of every code (Task 3), by kind. The refusals bring their words from support.sh.
CODES = {
    "problem": ("live", "dpkg-broken", "held", "removes", "no-meta", "source-line", "offline", "source", "disk",
                "solver", "not-out-yet", "mint-target", "mint-mirror", "file-system", "foreign-source", "battery", "metered", "home",
                "home-unseen", "home-untried", "home-none", "wayland"),
    "result": ("converted", "stopped", "fetch-failed", "undone", "half", "upgraded-only", "internal", "rehearsal"),
    "refusal": ("arch", "caramos", "caramos-ota", "not-mint", "lmde", "mint-old", "mint-27", "mint-new", "mate",
                "edition"),
}
# What `detail` holds for each problem (Task 2's report), to fill the sentences.
DETAILS = {
    "dpkg-broken": "libfoo bar", "held": "firefox", "removes": "mint-meta-cinnamon", "no-meta": "mint-meta-xfce",
    "source-line": "/etc/apt/sources.list:7", "source": "https://ppa.launchpadcontent.net/x/y/ubuntu",
    "foreign-source": "https://example.org/apt", "disk": "/var 3000000000 1200000000", "solver": "E: broken\nmore",
    "file-system": "/boot vfat", "battery": "37", "home": "lan:locked:/home/lan/.config/dconf/user minh:no-room:", "home-unseen": "lan minh",
    "home-untried": "lan minh", "wayland": "lan minh", "home-none": "closed:lan drive:minh",
}
# The same codes with another kind of detail.
VARIANTS = (("offline", "clock"), ("dpkg-broken", "dpkg"),
            ("dpkg-broken", "dpkg-query: error: parsing file '/var/lib/dpkg/status' near line 7:\n duplicate value"))
# Exact Vietnamese words of the plan.
EXACT = {
    ("word", "busy"): "Máy đang cài phần mềm khác, chờ xong rồi làm tiếp.",
    ("word", "offer-title"): "Chuyển máy này sang CaramOS",
    ("word", "offer-lead"): "Linux Mint trên máy sẽ thành {name}. Bạn không phải cài lại máy.",
    ("word", "snapshot"): "Tạo bản sao lưu bằng Timeshift trước khi đổi",
    # M1 of the review: in the words of way 3 of data/cach-quay-lai.txt (Task 6), not "phải cài lại".
    ("word", "no-timeshift"): "Máy chưa bật sao lưu Timeshift. Không có bản sao lưu thì bạn vẫn đưa được cả máy về "
                              "Linux Mint, kèm giao diện và bộ gõ cũ. Riêng bộ gõ fcitx5 và vài gói khác do CaramOS "
                              "dựng lại thì vẫn ở trên máy cho tới khi Mint có bản mới hơn.",
    ("word", "open-timeshift"): "Mở Timeshift",
    ("word", "later"): "Để sau",
    ("word", "start"): "Bắt đầu",
    ("word", "close"): "Đóng",
    ("word", "check"): "Kiểm tra lại",
    ("word", "ask-title"): "Chưa tạo được bản sao lưu.",
    ("word", "continue"): "Làm tiếp không cần bản sao lưu",
    ("word", "stop"): "Dừng lại",
    ("word", "converted-body"): "Bạn lưu việc đang làm rồi khởi động lại để bắt đầu dùng. Mỗi tài khoản nhận giao diện "
                                "mới ở lần đăng nhập đầu tiên sau đó.",
    ("word", "restart"): "Khởi động lại",
    ("word", "restart-later"): "Để lát nữa",
    ("word", "save-way-back"): "Lưu cách quay lại",
    ("word", "later-restart-first"): "Bạn nhớ khởi động lại trước đã nhé. Chỉ đăng xuất rồi đăng nhập lại thì chưa "
                                     "có giao diện CaramOS.",
    ("word", "half-body"): "Máy vẫn dùng được. Bạn bấm Thử lại, hoặc khởi động lại, máy sẽ tự làm nốt.",
    ("word", "retry"): "Thử lại",
    ("word", "progress-close"): "Bạn đóng cửa sổ này cũng được, máy vẫn làm tiếp. Xong thì cửa sổ mở lại.",
    ("word", "working"): "Máy đang chuyển sang CaramOS. Xong thì màn hình sẽ báo.",
    ("word", "open-elsewhere"): "Chương trình này đang mở ở chỗ khác rồi. Bạn làm tiếp ở đó nhé.",
    ("word", "terminal-go-on"): "Mất kết nối cũng không sao, máy vẫn làm tiếp. Xem tới đâu: {command}\n"
        "Khi nào máy không còn lệnh này nữa là đã chuyển xong, bạn khởi động lại máy nhé.",
    ("word", "later-note"): "Chọn “Để sau” thì máy không đổi gì. Muốn bỏ hẳn gói này: {command}",
    ("problem", "mint-target"): "Mint đã có bản mới hơn 22.3, CaramOS 1.7 chưa chuyển được máy lên bản đó.",
    ("problem", "mint-mirror"): "Kho phần mềm mà máy đang dùng chưa có Linux Mint 22.3. Bạn mở Nguồn phần mềm, chọn kho "
                                "khác rồi {again}.",
}
FORBIDDEN = ("vui lòng", "đỉnh", "!")
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")


def every_text(lang: str) -> list[str]:
    """Each text of a language as a person reads it, with sample values filled in."""
    offer = {"input_methods": ["Bamboo (IBus)", "Unikey (Fcitx 5)"], "upgrade_first": True,
             "removes": ["synaptic", "gdebi"], "download_bytes": 850_000_000, "disk_bytes": 2_900_000_000,
             "problems": [{"code": code, "detail": DETAILS.get(code, ""), "stops": True} for code in CODES["problem"]]}
    found = [texts.word(lang, key, command="x", who="w", path="/p", reason="r", stage="s", percent="1", names="n", it="i", packages="p",
                        download="d", space="s", size="z", release="22.1", name="n")
             for key in texts.WORDS[lang]]
    found += texts.changes(lang, "offline\nheld: firefox\n+ a\n- b\nremoves: c")
    found.append(texts.no_timeshift(lang, {"upgrade_first": True, "release": "22.1"}))
    found += [texts.flat(line) for line in texts.offer_lines(lang, offer)]
    for item in texts.offer_problems(lang, offer):
        for sentence, command, _ in item:
            found += [sentence, command]
    found += [part for code in CODES["result"] for part in texts.result(lang, code, "x")]
    found += [part for terminal in (True, False) for by_itself in (True, False)
              for part in texts.result(lang, "half", "x", by_itself=by_itself, terminal=terminal)]
    found += [texts.problem(lang, code, detail, terminal=terminal)[0] for terminal in (True, False)
              for code, detail in [*((code, DETAILS.get(code, "")) for code in CODES["problem"]), *VARIANTS]]
    found += [texts.stage(lang, name) for name in texts.STAGES]
    return found


class CodeTests(unittest.TestCase):
    def test_every_code_in_both_languages(self) -> None:
        for lang in texts.LANGUAGES:
            for code in CODES["problem"]:
                with self.subTest(lang=lang, code=code):
                    self.assertIn(code, texts.PROBLEMS[lang])
            for code in CODES["result"]:
                with self.subTest(lang=lang, code=code):
                    self.assertIn(code, texts.RESULT_WORDS[lang])
                    self.assertTrue(texts.result(lang, code)[0])
            for name in texts.STAGES:
                self.assertIn(name, texts.STAGE_WORDS[lang])

    def test_lists_are_the_plans(self) -> None:
        self.assertEqual(set(texts.STOPPING) | set(texts.NOT_STOPPING), set(CODES["problem"]))
        self.assertEqual(set(texts.RESULTS), set(CODES["result"]))
        self.assertEqual(set(texts.REFUSALS), set(CODES["refusal"]))
        self.assertEqual(set(texts.PROBLEMS["vi"]), set(texts.PROBLEMS["en"]))
        self.assertEqual(set(texts.WORDS["vi"]), set(texts.WORDS["en"]))

    def test_refusals_are_not_repeated(self) -> None:
        """support.sh says them once; the result page shows its line for the language."""
        for code in CODES["refusal"]:
            self.assertNotIn(code, texts.PROBLEMS["vi"])
            self.assertNotIn(code, texts.RESULT_WORDS["vi"])
        detail = "Máy này chạy LMDE.\nThis computer runs LMDE."
        self.assertEqual(texts.result("vi", "lmde", detail)[1], "Máy này chạy LMDE.")
        self.assertEqual(texts.result("en", "lmde", detail)[1], "This computer runs LMDE.")

    def test_exact_words_of_the_plan(self) -> None:
        for (kind, key), words in EXACT.items():
            with self.subTest(key=key):
                found = texts.WORDS["vi"][key] if kind == "word" else texts.PROBLEMS["vi"][key]
                self.assertEqual(found, words)
        results = {"stopped": "Máy vẫn là Linux Mint như cũ.",
                   "fetch-failed": "Chưa tải đủ, máy vẫn là Linux Mint như cũ. Phần đã tải được giữ lại.",
                   "undone": "Chưa chuyển được, máy vẫn là Linux Mint. Các nguồn phần mềm của bạn đã trở về chỗ cũ. Vài phần mềm "
                             "vừa cài thêm có thể vẫn còn trên máy, bạn xem tên ở phần Chi tiết.",
                   "upgraded-only": "Máy đã lên Linux Mint 22.3 nhưng chưa chuyển sang CaramOS.",
                   "converted": "Máy đã là CaramOS", "half": "Chưa chuyển xong"}
        for code, words in results.items():
            self.assertEqual(" ".join(part for part in texts.RESULT_WORDS["vi"][code] if part), words)
        self.assertEqual(texts.result("vi", "internal"),
                         ("Chương trình gặp lỗi, máy vẫn là Linux Mint như cũ.", "Nhật ký nằm ở /var/log/caramos-convert.log."))

    def test_offer_lines(self) -> None:
        offer = {"download_bytes": 850_000_000, "disk_bytes": 2_900_000_000}
        lines = [texts.flat(line) for line in texts.offer_lines("vi", offer)]
        self.assertEqual(lines, [
            "Vẫn giữ nguyên: tài liệu, ảnh và mọi thứ trong thư mục của bạn; các ứng dụng đang có, kể cả Flatpak; "
            "kho phần mềm bạn tự thêm.",
            "Sẽ đổi: giao diện của mọi tài khoản trên máy (thanh tác vụ, menu, hình nền, phím tắt), bộ gõ tiếng Việt, "
            "và cách máy nhận bản cập nhật. Cài đặt giao diện cũ được cất lại, sau này lấy ra được.",
            "Cần tải khoảng 850 MB, cần trống khoảng 2,9 GB. Xong thì máy cần khởi động lại.",
            "Chạy thử trước: tải xong, máy làm thử cả việc chuyển trên một bản sao, với mọi tài khoản. Ổn thì máy tự "
            "chuyển thật, không hỏi lại. Chưa ổn thì máy dừng ở đó và vẫn là Linux Mint như cũ.",
        ])
        stops = {"problems": [{"code": "removes", "detail": "vlc", "stops": True}]}
        self.assertEqual(len(texts.offer_lines("vi", offer | stops)), 3)
        upgrade = [texts.flat(line) for line in texts.offer_lines(
            "vi", {**offer, "upgrade_first": True, "removes": ["synaptic", "gdebi"]})]
        self.assertEqual(upgrade[2:4], [
            "Máy sẽ lên Linux Mint 22.3 trước, đúng các bước nâng cấp của Mint. Máy chủ tải phần mềm trở về mặc định "
            "của Mint.",
            "Bản nâng cấp này gỡ: synaptic, gdebi.",
        ])
        self.assertTrue(upgrade[4].startswith("Cần tải"))

    def test_what_a_rehearsal_found(self) -> None:
        detail = "package vlc\naccount an it is outside\nsystem /etc/my file"
        self.assertEqual(texts.result("vi", "rehearsal", detail), (
            "Chạy thử chưa ổn, máy vẫn là Linux Mint như cũ.",
            "Phần mềm vlc cài không xong. Tài khoản an chưa đổi được giao diện và bộ gõ. Việc chuyển sẽ làm mất hoặc đổi "
            "/etc/my file, một tệp không thuộc phần mềm nào. Xử lý xong, bạn bấm Kiểm tra lại."))
        self.assertIn("run sudo caramos-convert again", texts.result("en", "rehearsal", detail, terminal=True)[1])
        many = "\n".join(f"place an /home/an/{number}" for number in range(9))
        self.assertIn("Còn 6 điều nữa", texts.result("vi", "rehearsal", many)[1])
        self.assertEqual(texts.result_details("rehearsal", many), many)
        for lang in texts.LANGUAGES:
            for kind in ("package", "account", "way-back", "place", "system", "copy", "room", "changed", "step"):
                self.assertNotIn("{", texts.rehearsal(lang, f"{kind} a b c"))
        self.assertEqual(set(texts.REHEARSAL["vi"]), set(texts.REHEARSAL["en"]))

    def test_input_method_line(self) -> None:
        offer = {"download_bytes": 1, "disk_bytes": 1}
        none = [texts.flat(line) for line in texts.offer_lines("vi", offer)]
        self.assertFalse(any(line.startswith("Bộ gõ") for line in none))
        one = texts.flat(texts.offer_lines("vi", {**offer, "input_methods": ["Bamboo (IBus)"]})[2])
        self.assertEqual(one, "Bộ gõ: máy đang có Bamboo (IBus). Sau khi chuyển, các tài khoản gõ tiếng Việt bằng "
                              "Lotus thay cho nó. Tài khoản nào còn gõ tiếng khác, như tiếng Trung, thì vẫn giữ bộ gõ "
                              "cũ. Bamboo (IBus) vẫn nằm trong máy, và khi bạn lấy lại giao diện Mint thì bộ gõ cũ "
                              "cũng trở lại.")
        two = texts.flat(texts.offer_lines("vi", {**offer, "input_methods": ["Bamboo (IBus)", "Unikey (Fcitx 5)"]})[2])
        self.assertIn("máy đang có Bamboo (IBus) và Unikey (Fcitx 5).", two)
        self.assertIn("bằng Lotus thay cho chúng.", two)
        # Task 7: who types another language keeps the own input method.
        for lang, words in (("vi", "mọi tài khoản"), ("en", "every account")):
            line = texts.flat(texts.offer_lines(lang, {**offer, "input_methods": ["Bamboo (IBus)"]})[2])
            self.assertNotIn(words, line.lower())

    def test_sizes(self) -> None:
        self.assertEqual(texts.size("vi", 850_000_000), "khoảng 850 MB")
        self.assertEqual(texts.size("vi", 2_940_000_000), "khoảng 2,9 GB")
        self.assertEqual(texts.size("en", 2_940_000_000), "about 2.9 GB")
        self.assertEqual(texts.size("vi", 43_400_000), "khoảng 43 MB")
        self.assertEqual(texts.size("en", 10), "under 1 MB")

    def test_problem_details(self) -> None:
        self.assertEqual(texts.problem("vi", "held", "firefox thunderbird"),
                         ("Mấy phần mềm này đang bị giữ ở bản hiện tại, nên chưa đổi được: firefox, thunderbird.",
                          "sudo apt-mark unhold firefox thunderbird"))
        self.assertIn("Dòng 7 của /etc/apt/sources.list", texts.problem("vi", "source-line", "/etc/apt/sources.list:7")[0])
        self.assertEqual(texts.problem("vi", "disk", "/var 3000000000 1200000000")[0],
                         "Ổ chứa /var chỉ còn trống 1,2 GB, mà cần ít nhất 3,0 GB. Bạn dọn bớt rồi bấm Kiểm tra lại.")
        self.assertEqual(texts.problem("vi", "dpkg-broken", "a b")[1],
                         "sudo dpkg --configure -a && sudo apt --fix-broken install")

    def test_a_file_system_that_cannot_be_copied(self) -> None:
        """It names the folder and its kind, and says that the computer is as it was."""
        self.assertEqual(texts.problem("vi", "file-system", "/boot vfat"), (
            "Thư mục {0} đang nằm trên phân vùng {1}, CaramOS chưa chuyển được máy như vậy. Máy vẫn nguyên như cũ, chưa có "
            "gì bị đổi. Bạn chuyển {0} sang phân vùng ext4 rồi bấm Kiểm tra lại.".format("/boot", "vfat"), ""))
        for words in ("/boot", "vfat", "Nothing has been changed"):
            self.assertIn(words, texts.problem("en", "file-system", "/boot vfat")[0])

    def test_details_of_another_kind(self) -> None:
        """What Task 2's checks send beside names: `clock`, the word `dpkg`, and dpkg's own words."""
        clock, command = texts.problem("vi", "offline", "clock")
        self.assertIn("Ngày giờ trên máy", clock)
        self.assertNotIn("mạng", clock)
        self.assertEqual(command, "")
        self.assertIn("chưa vào được mạng", texts.problem("vi", "offline", "")[0])
        unnamed, command = texts.problem("vi", "dpkg-broken", "dpkg")
        self.assertNotIn(":", unnamed)
        self.assertTrue(command)
        words = VARIANTS[2][1]
        unreadable, command = texts.problem("vi", "dpkg-broken", words)
        self.assertNotIn("parsing", unreadable)
        self.assertEqual(command, "")
        self.assertEqual(texts.offer_problems("vi", {"problems": [
            {"code": "dpkg-broken", "detail": words, "stops": True},
            {"code": "dpkg-broken", "detail": "libfoo:i386 bar", "stops": True},
            {"code": "solver", "detail": "E: x", "stops": True}]})[0][0][2], words)
        self.assertEqual(texts.problem_details("dpkg-broken", "libfoo:i386 bar"), "")
        self.assertEqual(texts.result_details("solver", "E: x"), "E: x")

    def test_a_release_that_is_halfway_out_asks_for_nothing(self) -> None:
        offer = {"problems": [{"code": "not-out-yet", "detail": "E: x", "stops": True},
                              {"code": "battery", "detail": "37", "stops": False}]}
        self.assertTrue(texts.only_waits(offer))
        self.assertFalse(texts.only_waits({"problems": []}))
        self.assertFalse(texts.only_waits({"problems": [*offer["problems"], {"code": "held", "detail": "a", "stops": True}]}))
        for lang, words in (("vi", ("máy chưa bị thay đổi gì", "khoảng một giờ", "Sang hôm sau", "caramos.vietnamlinuxfamily.net")),
                            ("en", ("nothing on this computer has changed", "an hour", "tomorrow", "caramos.vietnamlinuxfamily.net"))):
            sentence, command = texts.problem(lang, "not-out-yet", "E: x")
            for word in words:
                self.assertIn(word, sentence)
            self.assertEqual(command, "")
            self.assertEqual(texts.result(lang, "not-out-yet", "E: x")[1], sentence)
            self.assertEqual(texts.result_details("not-out-yet", "E: x"), "E: x")

    def test_a_terminal_has_no_buttons(self) -> None:
        for code, detail in (("offline", ""), ("source", "https://x"), ("disk", "/ 2 1"), ("dpkg-broken", "a"),
                             ("source-line", "/a:1"), ("file-system", "/boot vfat")):
            with self.subTest(code=code):
                self.assertIn("bấm Kiểm tra lại", texts.problem("vi", code, detail)[0])
                sentence = texts.problem("vi", code, detail, terminal=True)[0]
                self.assertNotIn("bấm", sentence)
                self.assertIn("chạy lại sudo caramos-convert", sentence)
        for by_itself in (True, False):
            self.assertIn("bấm Thử lại", texts.result("vi", "half", by_itself=by_itself)[1])
            self.assertNotIn("bấm", texts.result("vi", "half", by_itself=by_itself, terminal=True)[1])

    def test_a_full_disk_says_so(self) -> None:
        """Who presses "Thử lại" without making room comes back to the same page: only "Chi tiết" had the reason."""
        detail = "Unpacking caramos-artwork ...\ndpkg: error: failed to write (No space left on device)\nE: Sub-process"
        self.assertEqual(texts.result("vi", "half", detail), (
            "Chưa chuyển xong",
            "Ổ đĩa hết chỗ giữa chừng nên việc chuyển phải dừng lại. Bạn xóa bớt tệp không cần, đổ thùng rác, rồi bấm Thử lại. "
            "Máy vẫn dùng được. Có chỗ rồi thì khởi động lại, máy cũng tự làm nốt."))
        stuck = texts.result("vi", "half", detail, by_itself=False)[1]
        self.assertIn("Ổ đĩa hết chỗ", stuck)
        self.assertNotIn("tự làm nốt", stuck)
        self.assertNotIn("nối mạng", stuck)
        for lang, full, again in (("vi", "Ổ đĩa hết chỗ", "sudo caramos-convert"), ("en", "The disk filled up", "sudo caramos-convert")):
            for code in ("half", "undone", "upgraded-only", "fetch-failed"):
                with self.subTest(lang=lang, code=code):
                    self.assertTrue(texts.result(lang, code, detail)[1].startswith(full))
                    self.assertNotIn(full, texts.result(lang, code, "E: Sub-process")[1])
                    self.assertIn(again, texts.result(lang, code, detail, terminal=True)[1])
        # apt's own words before a download, and the start that gave up: it has no detail, so it names both reasons.
        self.assertIn("Ổ đĩa hết chỗ", texts.result("vi", "fetch-failed", "E: You don't have enough free space in /var/")[1])
        self.assertIn("xem ổ đĩa còn chỗ không", texts.result("vi", "half", by_itself=False)[1])
        # What stays of a computer that is Mint again is said too.
        self.assertIn("đã trở về chỗ cũ", texts.result("vi", "undone", detail)[1])

    def test_sizes_that_nobody_worked_out(self) -> None:
        """With 500 MB free nothing is read, and the page said "Cần tải dưới 1 MB, cần trống dưới 1 MB" below the 1.2 GB
        that it asks for."""
        full = {"download_bytes": 0, "disk_bytes": 0, "problems": [{"code": "disk", "detail": "/ 1200000000 521000000", "stops": True}]}
        for lang, word in (("vi", "Cần tải"), ("en", "Download:")):
            self.assertFalse([line for line in texts.offer_lines(lang, full) if texts.flat(line).startswith(word)])
            known = {**full, "disk_bytes": 2_000_000_000}
            self.assertTrue([line for line in texts.offer_lines(lang, known) if texts.flat(line).startswith(word)])

    def test_details_have_no_word_of_the_program(self) -> None:
        self.assertEqual(texts.result_details("rehearsal", "room"), "")
        self.assertEqual(texts.result_details("rehearsal", "room\npackage vlc E: no"), "package vlc E: no")

    def test_half_that_no_start_finishes(self) -> None:
        self.assertIn("máy sẽ tự làm nốt", texts.result("vi", "half")[1])
        self.assertNotIn("tự làm nốt", texts.result("vi", "half", by_itself=False)[1])


    def test_changed_offer(self) -> None:
        """M6 of the review: the difference that the engine sends after a yes, in words."""
        detail = "offline\nheld: firefox\n+ caramos-extra\n- fcitx5\nremoves: gdebi\nsomething new"
        for lang in texts.LANGUAGES:
            for terminal in (True, False):
                with self.subTest(lang=lang, terminal=terminal):
                    title, body = texts.result(lang, "stopped", detail, changed=True, terminal=terminal)
                    self.assertEqual(title, texts.RESULT_WORDS[lang]["stopped"][0])
                    self.assertEqual(body, texts.word(lang, "new-offer" if terminal else "new-offer-window"))
                    lines = texts.result_details("stopped", detail, lang=lang, changed=True, terminal=terminal)
                    again = "" if terminal else "again-open"
                    self.assertIn(texts.problem(lang, "offline", "", terminal=terminal, again=again)[0], lines)
                    self.assertNotIn(texts.word(lang, "again"), lines)
                    self.assertIn("sudo apt-mark unhold firefox", lines)
                    self.assertIn(texts.problem(lang, "removes", "gdebi", terminal=terminal, again=again)[0], lines)
                    self.assertIn("something new", lines)
                    for raw in ("held:", "+ caramos", "- fcitx5", "removes:"):
                        self.assertNotIn(raw, lines)
        self.assertEqual(texts.result("vi", "stopped", "E: x"), ("Máy vẫn là Linux Mint như cũ.", ""))
        self.assertEqual(texts.result_details("stopped", "E: x"), "E: x")

    def test_no_timeshift_names_what_stays(self) -> None:
        """M1 of the review: a computer below 22.3 also stays on 22.3."""
        self.assertEqual(texts.no_timeshift("vi", {"release": "22.3"}), texts.word("vi", "no-timeshift"))
        self.assertEqual(texts.no_timeshift("vi", {"upgrade_first": True, "release": "22.1"}),
                         texts.word("vi", "no-timeshift") + " Máy cũng ở lại Linux Mint 22.3, không về lại Linux Mint "
                                                            "22.1 được.")
        self.assertIn("cannot return to 22.0", texts.no_timeshift("en", {"upgrade_first": True, "release": "22.0"}))

    def test_apps_that_were_left_out(self) -> None:
        for message in ({}, {"left_out": []}, {"left_out": None}):
            self.assertEqual(texts.left_out("vi", message), ("", ""))
        message = {"left_out": ["hw-probe", "fastfetch"]}
        command = "sudo apt install hw-probe fastfetch"
        self.assertEqual(texts.left_out("vi", message), (
            "Riêng hw-probe và fastfetch chưa cài được, lúc nào cần thì bạn mở terminal và chạy:", command))
        self.assertEqual(texts.left_out("en", message), (
            "Everything is in place except hw-probe and fastfetch. To add what is missing later, open a terminal and run:",
            command))

    def test_terminal_answers(self) -> None:
        """I3 of the review: the same words are a yes or a no in both languages."""
        self.assertEqual(texts.answer("Có"), True)
        self.assertEqual(texts.answer(" co\u0301 "), True)
        for word in ("có", "co", "c", "y", "yes", "ok", "OK"):
            self.assertIs(texts.answer(word), True, word)
        for word in ("không", "khong", "k", "n", "no", "KHÔNG"):
            self.assertIs(texts.answer(word), False, word)
        for word in ("", "x", "cos", "nope", "có lẽ"):
            self.assertIsNone(texts.answer(word), word)


class LanguageTests(unittest.TestCase):
    def test_first_variable_that_is_set(self) -> None:
        cases = [({}, "en"), ({"LANG": "vi_VN.UTF-8"}, "vi"), ({"LANG": "en_US.UTF-8"}, "en"),
                 ({"LANG": "vi_VN.UTF-8", "LC_MESSAGES": "en_GB.UTF-8"}, "en"),
                 ({"LANG": "en_US.UTF-8", "LC_ALL": "vi_VN.UTF-8"}, "vi"),
                 ({"LANG": "vi_VN.UTF-8", "LC_ALL": ""}, "vi"), ({"LANG": "C.UTF-8"}, "en")]
        for env, lang in cases:
            with self.subTest(env=env):
                self.assertEqual(texts.language(env), lang)


class WordingTests(unittest.TestCase):
    def test_no_forbidden_words_no_emoji_nothing_unfilled(self) -> None:
        for lang in texts.LANGUAGES:
            for text in every_text(lang):
                with self.subTest(lang=lang, text=text):
                    lowered = text.lower()
                    for bad in FORBIDDEN:
                        self.assertNotIn(bad, lowered)
                    self.assertIsNone(EMOJI.search(text))
                    self.assertNotRegex(text, r"[{}]")

    def test_vietnamese_is_composed(self) -> None:
        """NFC, so that no letter shows up as two pieces."""
        for text in every_text("vi"):
            self.assertEqual(unicodedata.normalize("NFC", text), text)


if __name__ == "__main__":
    unittest.main()
