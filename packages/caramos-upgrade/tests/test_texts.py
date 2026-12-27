"""texts.py: every code in both languages, whole, with nothing left unfilled."""

from __future__ import annotations

import re
import unittest
from pathlib import Path
from string import Formatter

from caramos_upgrade import computer, finding, texts
from caramos_upgrade.finding import Finding

SOURCE = Path(texts.__file__).parent
DETAILS = {"disk": "/ 2000000000 1000000000", "boot": "400000000 100000000", "foreign-pkg": "https://a.example.org x y",
           "no-way": "drive 0 0", "file-system": "/var zfs", "battery": "20", "nvidia470": "470", "encrypted-home": "lan minh",
           "efi": "20971520 1000000", "postgresql": "16 main", "mysql-setting": "/etc/mysql/conf.d/a.cnf:4 expire_logs_days", "mariadb-setting": "/etc/mysql/my.cnf:4 max_tmp_tables",
           "home": "lan:foreign-owner:/home/lan/ minh:locked:/home/minh/.config/dconf/user"}
VIETNAMESE = re.compile("[ăâđêôơưàáảãạèéẻẽẹìíỉĩịòóỏõọùúủũụỳýỷỹỵấầẩẫậắằẳẵặếềểễệốồổỗộớờởỡợứừửữự]")


class TextTests(unittest.TestCase):
    def test_both_languages_have_the_same(self) -> None:
        for table in (texts.WORDS, texts.REFUSALS, texts.PROBLEMS, texts.VARIANTS, texts.ENDS, texts.FOUND):
            self.assertEqual(set(table["vi"]), set(table["en"]))
            for key, vi in table["vi"].items():
                with self.subTest(key=key):
                    en = table["en"][key]
                    self.assertRegex(vi.lower(), VIETNAMESE)
                    self.assertNotRegex(en.lower(), VIETNAMESE)
                    # The Vietnamese one may leave a value out, and never has one that is not given.
                    fields = [{name for _, name, _, _ in Formatter().parse(text) if name} for text in (vi, en)]
                    self.assertEqual(*fields)

    def test_every_code_has_its_sentence(self) -> None:
        code = "".join((SOURCE / name).read_text(encoding="utf-8") for name in ("checks.py", "packages.py"))
        used = set(re.findall(r'found\.add\(\s*"([a-z0-9-]+)"', code)) | {"disk", "boot", "no-way"}
        self.assertEqual(used, set(texts.PROBLEMS["vi"]))
        self.assertLessEqual(set(finding.NOTES), used)
        code = (SOURCE / "support.py").read_text(encoding="utf-8")
        for name in texts.REFUSALS["vi"]:
            self.assertIn(f'"{name}"', code)

    def test_where_a_driver_is_taken_away(self) -> None:
        """A person knows neither the package nor the place: the page has the command."""
        for lang, known in (("vi", "driver Wi-Fi Broadcom (bcmwl-kernel-source), evdi-dkms"), ("en", "Broadcom's Wi-Fi driver (bcmwl-kernel-source), evdi-dkms")):
            sentence, command, _ = texts.problem(lang, "dkms-kernel", "bcmwl-kernel-source evdi-dkms", window=True)
            self.assertIn(known, sentence)
            self.assertEqual(command, "sudo apt remove bcmwl-kernel-source evdi-dkms")

    def test_every_problem_can_be_said(self) -> None:
        for lang in ("vi", "en"):
            for code in texts.PROBLEMS[lang]:
                for detail in {DETAILS.get(code, "one two"), *({"", "clock"} if code in ("offline", "cgroup1") else ()),
                               *({"missing", "read-only"} if code == "efi" else ())}:
                    with self.subTest(lang=lang, code=code, detail=detail):
                        sentence, command, words = texts.problem(lang, code, detail)
                        self.assertNotRegex(sentence + command, r"[{}]|  | [.,]")
                        self.assertRegex(sentence, r"[.!?]$")
                        self.assertEqual(words, detail if code in ("solver", "lists") else "")

    def test_what_it_is_and_what_to_do(self) -> None:
        """At least two sentences of ours for whatever was found: a person is never left with a mere fact."""
        for lang in ("vi", "en"):
            for table in (texts.REFUSALS, texts.PROBLEMS, texts.VARIANTS, texts.ENDS, texts.FOUND):
                for key, text in table[lang].items():
                    with self.subTest(lang=lang, key=key):
                        if (table, key) != (texts.PROBLEMS, "home"):   # a line for each account follows, with its own advice
                            self.assertGreaterEqual(len(re.findall(r"[.!?](?= |$)|\{help\}", text)), 2, text)
                        self.assertNotRegex(text, r"hãng|vendor|Linux 7\.")

    def test_no_name_of_a_program_where_the_menu_has_one(self) -> None:
        names = {"gnome-calendar": {"vi": "Lịch", "en": "Calendar", "new": True}}
        for code in ("held", "behind", "stays", "dropped", "local-pkg", "missing", "removes"):
            sentence = texts.problem("vi", code, "gnome-calendar vlc", names=names)[0]
            self.assertRegex(sentence, "Lịch.*vlc")
            self.assertNotIn("gnome-calendar", sentence)
        self.assertIn("gnome-calendar", texts.problem("vi", "held", "gnome-calendar", names=names)[1])
        self.assertIn("Lịch", texts.problem("vi", "foreign-pkg", "https://a.example.org/x gnome-calendar", names=names)[0])

    def test_places(self) -> None:
        for address, name in (("https://download.docker.com/linux/ubuntu", "download.docker.com"),
                              ("https://ppa.launchpadcontent.net/lan/tools/ubuntu", "PPA lan/tools"),
                              ("http://ppa.launchpad.net/lan/tools/ubuntu noble", "PPA lan/tools"), ("cdrom:x", "cdrom:x")):
            self.assertEqual(texts.place(address), name)
        self.assertIn("Kho download.docker.com mà", texts.problem("vi", "foreign-src", "https://download.docker.com/linux/ubuntu")[0])

    def test_in_the_window(self) -> None:
        """Nobody types a command there: a button does it."""
        for lang in ("vi", "en"):
            for code in texts.PROBLEMS[lang]:
                self.assertNotIn("caramos-upgrade", texts.problem(lang, code, DETAILS.get(code, "one two"), window=True)[0])
            for code in texts.ENDS[lang]:
                said = texts.end(lang, code, window=True)
                self.assertNotRegex(said, "[{}]|--|lệnh|command")
            for code in texts.FOUND[lang]:
                self.assertNotRegex(texts.found(lang, code, [Finding(code, "x")], window=True)[0], "[{}]|caramos-upgrade")
        self.assertIn("bấm Kiểm tra lại", texts.problem("vi", "offline", "", window=True)[0])
        self.assertIn("--even-metered", texts.end("vi", "fetch-metered"))

    def test_what_an_account_does_not_keep(self) -> None:
        sentence, lines = texts.found("vi", "account", [Finding("account", "5 settings are not what they were", "lan"),
                                                        Finding("account", "dconf: the database is damaged", "minh")])
        self.assertNotRegex(sentence, "lan|minh")
        self.assertEqual(lines, ["lan: 5 cài đặt sẽ khác đi.", "minh: chưa đọc được cài đặt (dconf: the database is damaged)."])

    def test_a_file_stands_below_its_sentence(self) -> None:
        for code in ("kept", "rewritten", "saved", "system"):
            sentence, lines = texts.found("vi", code, [Finding(code, "/etc/a"), Finding(code, "/etc/b")])
            self.assertNotIn("/etc", sentence)
            self.assertEqual(lines, ["/etc/a", "/etc/b"])

    def test_details_are_only_asked_for_when_there_are_some(self) -> None:
        for lang, word in (("vi", "chi tiết"), ("en", "details")):
            self.assertNotIn(word, texts.found(lang, "package", [Finding("package", "vlc")])[0])
            self.assertIn(word, texts.found(lang, "apt", [Finding("apt", "E: x")])[0])

    def test_losses(self) -> None:
        names = {"org.gnome.Terminal.desktop": {"vi": "Terminal", "en": "Terminal", "new": True},
                 "a.desktop": {"vi": "Máy A", "en": "A", "new": False}}
        lost = [Finding("lost-app", "org.gnome.Terminal.desktop", "lan"), Finding("lost-app", "a.desktop", "lan"),
                Finding("lost-setting", "/x", "lan")]
        said = texts.losses("vi", lost, names)
        self.assertEqual(said[0], "lan sẽ không còn: ứng dụng Máy A; 1 cài đặt mà bản mới không dùng nữa.")
        self.assertRegex(said[1], "^Terminal .*ghim lại")
        self.assertRegex(said[-1], "App Center")
        self.assertEqual(len(texts.losses("vi", lost[:1], names)), 1)

    def test_a_setting_of_mysql(self) -> None:
        detail = "/etc/mysql/conf.d/my logs.cnf:2 expire-logs-days\n/etc/mysql/my.cnf:11 default_authentication_plugin"
        for lang, lines in (("vi", ["• /etc/mysql/conf.d/my logs.cnf, dòng 2: expire-logs-days", "• /etc/mysql/my.cnf, dòng 11: default_authentication_plugin"]),
                            ("en", ["• /etc/mysql/conf.d/my logs.cnf, line 2: expire-logs-days", "• /etc/mysql/my.cnf, line 11: default_authentication_plugin"])):
            for code, name in (("mysql-setting", "MySQL 8.4 "), ("mariadb-setting", "MariaDB 11.8 ")):
                sentence, command, words = texts.problem(lang, code, detail, window=True)
                self.assertTrue(sentence.startswith(name), sentence)
                self.assertEqual(sentence.split("\n")[1:-1], lines)
                self.assertEqual((command, words), ("", ""))

    def test_a_postgresql_that_stays(self) -> None:
        for lang in ("vi", "en"):
            sentence, command, _ = texts.problem(lang, "postgresql", "16 truong", window=True)
            self.assertIn("PostgreSQL 16", sentence)
            self.assertIn("truong", sentence)
            self.assertEqual(command, "sudo pg_upgradecluster 16 truong")

    def test_drivers(self) -> None:
        self.assertIn(": v4l2loopback (0.12.7), card.", texts.problem("en", "dkms", "v4l2loopback/0.12.7 card")[0])

    def test_commands_and_words(self) -> None:
        self.assertEqual(texts.problem("en", "held", "a b")[1], "sudo apt-mark unhold a b")
        self.assertEqual(texts.problem("en", "dpkg-broken", "dpkg-query: error: x")[1:], ("", "dpkg-query: error: x"))

    def test_home(self) -> None:
        """Each account has its line, and what is asked for is this program and not caramos-convert."""
        sentence, command, _ = texts.problem("vi", "home", DETAILS["home"])
        lead, lan, minh = sentence.split("\n")
        self.assertEqual((lead[-1], lan.split(":")[0]), (":", "lan"))
        self.assertIn("minh", minh)
        self.assertIn("caramos-upgrade --check", lan)
        self.assertEqual(command, "sudo chattr -i -a /home/minh/.config/dconf/user")
        for code in computer.HOMES:
            for lang in ("vi", "en"):
                self.assertNotRegex(texts.problem(lang, "home", f"lan:{code}:/home/lan/x")[0], "Mint|convert|chuyển sang")

    def test_plan(self) -> None:
        lines = texts.plan("vi", 6, 11, ("libfoo1", "old-tool", "x:i386"), 2_000_000_000, -5, False)
        self.assertEqual(lines[0], "11 gói lên bản mới, 6 gói cài thêm, 3 gói gỡ đi.")
        self.assertIn("không chiếm thêm chỗ", lines[1])
        self.assertEqual(lines[2], "Các gói sẽ gỡ: old-tool, x:i386.")
        self.assertNotIn("Timeshift", lines[3])
        self.assertIn("Timeshift", texts.plan("vi", 1, 1, (), 1, 1, True)[-1])


if __name__ == "__main__":
    unittest.main()
