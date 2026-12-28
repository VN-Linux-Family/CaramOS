"""report.py: what a person reads, in both languages, for every way in which the stages can end."""

from __future__ import annotations

import re
import unittest

from caramos_upgrade import rehearse, report, texts
from caramos_upgrade.stages import Report

NUMBERS = {"before": 5, "upgrade": 900, "finish": 60, "accounts": 10, "written": 9_000_000_000, "used": 9_100_000_000, "least": 1}


def text(lang: str, **values: object) -> str:
    return "\n".join(report.lines(lang, Report(**{"upgrades": 10, "installs": 5, "download": 2_650_000_000,
                                                  "growth": 3_000_000_000, **values})))


class ReportTests(unittest.TestCase):
    def assert_readable(self, said: str) -> None:
        self.assertNotRegex(said, r"[{}]|None|  [.,]")

    def test_well(self) -> None:
        said = text("vi", stage="rehearse", numbers=NUMBERS)
        self.assert_readable(said)
        self.assertIn("mất 16 phút, dùng tạm khoảng 9,0 GB", said)
        self.assertTrue(said.endswith("Để nâng thật: sudo caramos-upgrade --upgrade"), said)
        self.assertNotIn("Từng tài khoản", said)
        # The one step that the copy cannot show.
        self.assertRegex(said, r"chưa thử được .*\(GRUB\)")
        self.assertRegex(text("en", stage="rehearse", numbers=NUMBERS), "could not be tried: writing GRUB")

    def test_what_accounts_lose(self) -> None:
        lines = ["closed binh", "away chi", "lost-plugin lan whiskermenu", "lost-app lan a.desktop", "lost-app lan b.desktop", "lost-setting lan /x", "lost-setting lan /y",
                 "lost-look an Old Theme"]
        said = text("vi", stage="rehearse", numbers=NUMBERS, lines=lines)
        self.assertIn("- lan sẽ không còn: ứng dụng a.desktop và b.desktop; phần whiskermenu trên thanh của Xfce; 2 cài đặt mà bản mới không dùng nữa.\n", said)
        self.assertIn("- an sẽ không còn: giao diện Old Theme.\n", said)
        self.assertIn("- binh: thư mục riêng đang khóa", said)
        self.assertRegex(said, "- chi: thư mục riêng nằm trên một ổ")
        self.assertIn("Chạy thử ổn.", said)

    def test_every_code(self) -> None:
        for lang in ("vi", "en"):
            for code in texts.FOUND[lang]:
                with self.subTest(lang=lang, code=code):
                    said = text(lang, stage="rehearse", numbers=NUMBERS, lines=[f"{code} one two", f"{code} three four"])
                    self.assert_readable(said)
                    stops = code in rehearse.STOPS
                    self.assertEqual(texts.word(lang, "not-ready") in said, stops)
                    self.assertEqual(texts.word(lang, "ready") in said, not stops)
                    if code not in ("room", "changed"):
                        self.assertIn("four", said)

    def test_the_words_of_a_program(self) -> None:
        said = text("en", stage="rehearse", lines=["apt E: it broke", "package vlc", "package mpv", "account lan dconf: damaged"])
        self.assertIn("- The new software stopped installing halfway. Open Feedback & Help and send us the details.\n "
                      "   The program's own message:\n    E: it broke\n", said)
        self.assertIn("- The new version of some software does not install: vlc, mpv. Open Feedback & Help and write to us.\n", said)
        self.assertIn("    lan: the settings could not be read (dconf: damaged).\n", said)
        self.assertNotIn("The whole upgrade was tried out", said)

    def test_how_long_the_real_one_takes(self) -> None:
        """25 minutes on a computer whose rehearsal took 7: the copy does not wait for the disk (`volatile` in trial.py)."""
        for lang, sentence in (("vi", "Nâng thật sẽ lâu hơn"), ("en", "The real upgrade takes longer")):
            self.assertIn(sentence, text(lang, stage="rehearse", numbers=NUMBERS))

    def test_the_download(self) -> None:
        for lang in ("vi", "en"):
            for code in texts.ENDS[lang]:
                said = text(lang, stage="fetch", end=[code, "apt says no"])
                self.assert_readable(said)
                self.assertIn(texts.end(lang, code), said)
                self.assertEqual("apt says no" in said, code == "fetch-failed")
                self.assertTrue(said.endswith(texts.word(lang, "kept")))
            self.assertIn(texts.word(lang, "downloaded"), text(lang, stage="fetch"))

    def test_only_a_look(self) -> None:
        said = text("vi", problems=[["held", "vlc", True], ["battery", "20", False]])
        self.assertIn("Cần xử lý trước khi nâng:\n- ", said)
        self.assertIn("Bạn nên biết:\n- Pin còn 20%.", said)
        self.assertTrue(said.endswith("Máy này chưa lên CaramOS 2 được.\nĐây mới là xem thử, máy chưa đổi gì."))
        # Asked for a rehearsal, and it did not come to that.
        self.assertIn("chưa lên CaramOS 2 được", text("vi", stage="look", problems=[["held", "vlc", True]]))

    def test_an_edition_that_nobody_has_tried(self) -> None:
        """Nobody reads "can go", downloads gigabytes, and is told afterwards that there is no way yet."""
        for lang in ("vi", "en"):
            said = text(lang, problems=[["untried", "Xfce", False]])
            self.assertIn("Xfce", said)
            self.assertIn(texts.word(lang, "cannot"), said)
            self.assertNotIn(texts.word(lang, "can"), said)
            # After a rehearsal once, and not twice.
            said = text(lang, stage="rehearse", problems=[["untried", "Xfce", False]], lines=["untried Xfce"])
            self.assertEqual(said.count("Xfce"), 1, said)
            self.assertNotIn(texts.word(lang, "ready"), said)

    def test_names_of_the_menu(self) -> None:
        """What a person reads is what the menu says, before the upgrade as after a trial run."""
        given = Report(stage="rehearse", upgrades=1, removals=["gnome-calendar"], problems=[["stays", "vlc", False]],
                       lines=["lost-app lan a.desktop", "kept /etc/b"])
        self.assertEqual(report.words_of(given), ["gnome-calendar", "vlc", "a.desktop", "/etc/b"])
        names = {word: {"vi": f"Tên {word}", "en": word, "new": False} for word in ("gnome-calendar", "vlc", "a.desktop")}
        said = "\n".join(report.headed("vi", given, names=names))
        for word in names:
            self.assertIn(f"Tên {word}", said)

    def test_an_earlier_one(self) -> None:
        given = Report(stage="fetch", time=1_800_000_000)
        self.assertRegex(report.headed("vi", given)[0], r"^Lúc \d\d:\d\d \d\d/\d\d/2027$")
        self.assertRegex(report.headed("en", given)[0], r"^On 2027-\d\d-\d\d \d\d:\d\d$")

    def test_the_computer_is_another_one_since(self) -> None:
        """A report that says "ready" has to say when that is over."""
        for values, late in (({"stage": "rehearse"}, True), ({"stage": "rehearse", "lines": ["room"]}, False), ({"stage": "fetch"}, False)):
            for same in (True, False):
                said = "\n".join(report.headed("vi", Report(**values), same))
                self.assertEqual(texts.word("vi", "outdated") in said, late and not same)

    def test_nothing_of_a_name_makes_a_line(self) -> None:
        said = text("vi", stage="rehearse", lines=["closed a\x1b[2Jb"])
        self.assertIn("a\\x1b[2Jb", said)
        self.assertFalse(re.search(r"\x1b", said))


if __name__ == "__main__":
    unittest.main()
