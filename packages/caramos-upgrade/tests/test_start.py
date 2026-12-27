"""offline.py, after.py and at-start: the starts of a computer that is upgraded, one after the other."""

from __future__ import annotations

import errno
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import whole
from caramos17 import KERNEL, UBUNTU
from fakepkg import make_deb
from startup import LOGIN, RESTART, Computer

from caramos_upgrade import after, arm, endings, finish, journal, offline
from caramos_upgrade.view import WORK


class StartTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-start-")))
        self.computer = Computer(self.tmp / "one").whole()

    def scripted(self, postinst: str) -> None:
        self.computer.installed("app")
        self.computer.new[UBUNTU].add("app", "2", deb=make_deb(self.tmp, "app", version="2", postinst=f"#!/bin/sh\n{postinst}\n"))
        self.computer.publish()

    def test_everything(self) -> None:
        self.computer.write("/var/lib/AccountsService/users/lan", "[User]\nSession=cinnamon\nSystemAccount=false\n")
        self.computer.armed()
        self.assertEqual(self.computer.boot(), RESTART)
        self.assertFalse((self.computer.root / "system-update").is_symlink())
        self.assertEqual(self.computer.journal().stage, journal.FINISH, self.computer.output())
        said = [line for line in self.computer.calls("plymouth display-message") if "%" in line]
        self.assertIn("(0%), đừng tắt máy.", said[0])
        self.assertIn("(99%)", said[-1])
        self.assertTrue(self.computer.calls("grub-editenv"))
        # The line of systemd-fsckd goes, once and before ours comes.
        lines = self.computer.calls("plymouth")
        [hidden] = [at for at, line in enumerate(lines) if line.startswith(f"plymouth hide-message --text={offline.CHECK}")]
        self.assertLess(hidden, next(at for at, line in enumerate(lines) if "display-message" in line))
        self.assertEqual(self.computer.boot(), LOGIN)
        self.assertIsNone(self.computer.journal())
        self.assertTrue(self.computer.is_new())
        told = self.computer.told()
        self.assertEqual((told["code"], told["ok"], told["notes"]), ("upgraded", True, []))
        with mock.patch.dict("os.environ", self.computer.environment()):
            self.assertEqual(finish.look(self.computer.view(), finish.Before(edition="cinnamon")), [])
        self.assertFalse((self.computer.root / offline.SERVICES).exists())
        self.assertEqual(self.computer.boot(), LOGIN)

    def keeping(self, *names: str) -> None:
        self.computer.armed()
        made = self.computer.journal()
        made.saved = list(names)
        journal.write(self.computer.root, made)

    def test_the_files_of_the_person_are_put_aside(self) -> None:
        """What the upgrade writes anew lies in the folder as it was, and the login names it. One that stayed is not named."""
        for name in ("/etc/mine.conf", "/etc/same.conf"):
            self.computer.write(name, "mine")
        self.scripted("echo new > $DPKG_ROOT/etc/mine.conf")
        self.keeping("/etc/mine.conf", "/etc/same.conf", "/etc/gone-by-then")
        self.computer.until_login()
        self.assertEqual(self.computer.told()["notes"], ["saved /etc/mine.conf"])
        self.assertEqual(self.computer.read("/etc/mine.conf"), "new\n")
        self.assertEqual(self.computer.read("/var/backups/caramos-1.7/etc/mine.conf"), "mine")

    def test_a_file_that_cannot_be_put_aside(self) -> None:
        self.computer.write("/var/backups", "no folder")
        self.computer.write("/etc/mine.conf", "mine")
        self.keeping("/etc/mine.conf")
        self.assertEqual(self.computer.boot(), RESTART)
        self.assertEqual((self.computer.told()["code"], self.computer.journal()), ("internal", None))
        self.assertEqual(self.computer.boot(), LOGIN)
        self.assertFalse(self.computer.is_new())

    def test_no_room_to_put_them_aside(self) -> None:
        """The person reads of the full disk, and not that the program has an error."""
        self.computer.write("/etc/mine.conf", "mine")
        self.keeping("/etc/mine.conf")
        start = offline.Start(self.computer.root, offline=True)
        with mock.patch.dict("os.environ", self.computer.around()), mock.patch.object(start, "_speaks_against", return_value=None), \
                mock.patch.object(offline.aside, "keep", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            self.assertEqual(start.run(), offline.RESTART)
        self.assertEqual((self.computer.told()["code"], self.computer.journal()), ("room", None))
        self.assertFalse(self.computer.is_new())

    def test_no_service_starts_meanwhile(self) -> None:
        self.scripted("cp $DPKG_ROOT/usr/sbin/policy-rc.d $DPKG_ROOT/etc/seen")
        self.computer.armed().until_login()
        self.assertEqual(self.computer.read("/etc/seen"), offline.NO_SERVICE)
        self.assertFalse((self.computer.root / offline.SERVICES).exists())

    def test_a_policy_of_the_person(self) -> None:
        path = self.computer.write("/usr/sbin/policy-rc.d", "#!/bin/sh\nexit 0\n", 0o755)
        self.computer.armed().until_login()
        self.assertEqual(path.read_text(encoding="utf-8"), "#!/bin/sh\nexit 0\n")

    # -- it does not begin
    def test_it_does_not_begin(self) -> None:
        def install() -> None:
            self.computer.installed("game")

        def damage() -> None:
            path = next((self.computer.view().archives).glob("*.deb"))
            path.write_bytes(bytes(path.stat().st_size))

        def drain() -> None:
            for name, text in (("type", "Battery"), ("status", "Discharging"), ("capacity", "12")):
                self.computer.write(f"/sys/class/power_supply/BAT0/{name}", text)

        def fill() -> None:
            made = self.computer.journal()
            made.growth = 10 ** 18
            journal.write(self.computer.root, made)

        for code, happens in (("changed", install), ("damaged", damage), ("weak", drain), ("room", fill)):
            with self.subTest(code=code):
                computer, self.computer = self.computer, self.computer.twin(self.tmp / code).armed()
                before = self.computer.read("/var/lib/dpkg/status")
                happens()
                self.assertEqual(self.computer.boot(), RESTART)
                self.assertEqual(self.computer.told()["code"], code, self.computer.output())
                self.assertEqual((self.computer.journal(), arm.is_armed(self.computer.root)), (None, False))
                self.assertFalse((self.computer.root / "var/lib/caramos-upgrade/before-2.0").exists())
                self.assertEqual(self.computer.boot(), LOGIN)
                self.assertFalse(self.computer.is_new())
                if code != "changed":
                    self.assertEqual(self.computer.read("/var/lib/dpkg/status"), before)
                self.computer = computer

    def test_the_power_goes_before_the_first_package(self) -> None:
        self.computer.armed()
        (self.computer.root / "system-update").unlink()
        self.assertEqual(self.computer.boot(), LOGIN)
        self.assertEqual((self.computer.told()["code"], self.computer.journal()), ("interrupted", None))

    def test_another_start_leaves_an_armed_one_alone(self) -> None:
        """The recovery entry of GRUB goes past system-update.target."""
        self.computer.armed()
        with self.subTest("resume"):
            self.assertEqual(offline.Start(self.computer.root, offline=False).run(), offline.LOGIN)
        self.assertTrue(arm.is_armed(self.computer.root))
        self.assertEqual(self.computer.journal().stage, journal.ARM)

    # -- it does not come through
    def test_a_script_that_never_works(self) -> None:
        """Three starts, then the question. Nobody answers, so the login comes, and it comes at each start from then on."""
        self.scripted("exit 3")
        self.computer.armed()
        self.assertEqual([self.computer.boot() for _ in range(4)], [RESTART, RESTART, LOGIN, LOGIN], self.computer.output())
        told = self.computer.told()
        self.assertEqual((told["code"], told["ok"]), ("half", False))
        self.assertIn("app", told["detail"])
        self.assertEqual(len([line for line in self.computer.calls("plymouth watch-keystroke") if "--keys=12" in line]), 2)
        self.assertIn("CaramOS 2", self.computer.read("/run/issue.d/caramos-upgrade.issue"))
        self.assertEqual(self.computer.journal().starts, offline.STARTS)

    def test_a_program_that_came_after_the_cut(self) -> None:
        """Somebody logs in between and installs a program that needs what the upgrade cannot leave: the next login names it. A
        package that was there before is never named, for nobody should be told to take that away."""
        for there_before in (False, True):
            with self.subTest(there_before=there_before):
                self.computer = Computer(self.tmp / f"before-{there_before}").whole()
                self.scripted("exit 3")
                if there_before:
                    self.computer.installed("tool")
                self.computer.armed()
                self.assertEqual([self.computer.boot() for _ in range(3)], [RESTART, RESTART, LOGIN], self.computer.output())
                self.assertEqual(self.computer.told()["blocked"], [])
                if there_before:
                    self.computer.forget("tool")
                self.computer.installed("tool", depends="nowhere")
                (self.computer.root.parent / "key").write_text("1", encoding="utf-8")
                self.assertEqual([self.computer.boot() for _ in range(3)], [RESTART, RESTART, LOGIN], self.computer.output())
                told = self.computer.told()
                self.assertIn("it would take away tool", told["detail"])
                self.assertEqual((told["by_itself"], told["blocked"]), (False, [] if there_before else ["tool"]))

    def test_going_on_after_the_question(self) -> None:
        self.scripted("[ -e $DPKG_ROOT/etc/cured ]")
        self.computer.armed()
        for _ in range(3):
            self.computer.boot()
        self.computer.write("/etc/cured", "")
        self.computer.press("1")
        self.assertEqual([self.computer.boot(), self.computer.boot()], [RESTART, LOGIN], self.computer.output())
        self.assertEqual(self.computer.told()["code"], "upgraded")

    def test_going_back_after_the_question(self) -> None:
        self.scripted("exit 3")
        self.computer.armed()
        for _ in range(3):
            self.computer.boot()
        self.computer.press("2")
        self.assertEqual(self.computer.boot(), RESTART)
        self.assertTrue((self.computer.root / "var/lib/caramos-upgrade/restore").exists())
        self.assertEqual(self.computer.journal().stage, journal.BACK)
        # The restore did not do it: the packages are left alone, and the question comes once more.
        status = self.computer.read("/var/lib/dpkg/status")
        self.assertEqual(self.computer.boot(), LOGIN)
        self.assertEqual(self.computer.read("/var/lib/dpkg/status"), status)

    def test_without_a_way_back(self) -> None:
        self.scripted("exit 3")
        self.computer.armed()
        (self.computer.root / "var/lib/caramos-upgrade/before-2.0").rmdir()
        for _ in range(3):
            self.computer.boot()
        self.assertTrue(self.computer.calls("plymouth watch-keystroke --keys=1"))
        self.assertFalse(self.computer.calls("plymouth watch-keystroke --keys=12"))

    def test_a_journal_that_cannot_be_read(self) -> None:
        for text in ("", "{", "[]", '{"schema": 1}', json.dumps({"schema": 9, "stage": "offline"})):
            with self.subTest(text=text):
                self.computer.write(f"/{journal.JOURNAL}", text)
                (self.computer.root / "var/lib/caramos-upgrade/before-2.0").mkdir(parents=True, exist_ok=True)
                self.assertEqual(self.computer.boot(), LOGIN)
                self.assertIn("--keys=2", self.computer.calls("plymouth watch-keystroke")[-1])

    def test_a_file_that_is_gone(self) -> None:
        """No try without it can end well, so only the way back is offered. Another file that nobody needs any more is none."""
        self.scripted("exit 3")
        self.computer.armed()
        for _ in range(3):
            self.computer.boot()
        archives = self.computer.view().archives
        for name, asked in (("caramos-ota_*", "--keys=12"), ("app_*", "--keys=2")):
            [file] = archives.glob(name)
            file.unlink()
            before = len(self.computer.calls("plymouth watch-keystroke"))
            self.assertEqual(self.computer.boot(), LOGIN)
            questions = self.computer.calls("plymouth watch-keystroke")[before:]
            self.assertTrue(questions and all(f"{asked} " in f"{line} " for line in questions), questions)
            # Switching it on once more would not help then: the words on the text consoles say what does.
            self.assertEqual("--go-on" in self.computer.read("/run/issue.d/caramos-upgrade.issue"), asked == "--keys=2")

    def test_the_number_goes_on_after_a_cut(self) -> None:
        """From 0 again it would look as if everything were done once more."""
        self.scripted("[ -e $DPKG_ROOT/etc/once ] || { : > $DPKG_ROOT/etc/once; exit 3; }")
        self.computer.armed()
        self.computer.boot(cut_at="before-repair")
        before = len(self.computer.calls("plymouth display-message"))
        self.assertEqual(self.computer.boot(), RESTART, self.computer.output())
        shown = [int(match[1]) for line in self.computer.calls("plymouth display-message")[before:] if (match := re.search(r"\((\d+)%\)", line))]
        self.assertGreater(shown[0], 20)
        self.assertEqual(shown, sorted(shown))
        self.assertLessEqual(shown[-1], 99)

    def test_the_number_never_falls(self) -> None:
        """45 before the cut and 9 after it, seen on a machine: before it the number counts what is unpacked, after it what is whole.
        Only a try that failed at its last look leaves 99, and the whole next one would stand there."""
        self.scripted("[ -e $DPKG_ROOT/etc/once ] || { : > $DPKG_ROOT/etc/once; exit 3; }")
        self.computer.armed()
        self.computer.boot(cut_at="before-repair")
        shown = self.computer.root / WORK.relative_to("/") / offline.SHOWN
        self.assertTrue(shown.exists())
        for before, first in (("99", 90), ("", None)):
            with self.subTest(before):
                shown.write_text(before)
                calls = len(self.computer.calls("plymouth display-message"))
                self.computer.boot(cut_at="before-repair")
                said = [int(match[1]) for line in self.computer.calls("plymouth display-message")[calls:] if (match := re.search(r"\((\d+)%\)", line))]
                self.assertEqual(said[0], first) if first else self.assertLessEqual(said[0], 90)
        for before, first in (("45", 45), ("99", 90), ("", 0), ("-3", 0)):
            shown.write_text(before)
            self.assertEqual(offline.Start(self.computer.root, offline=False)._shown(), first, before)

    def test_the_status_is_written_anew(self) -> None:
        """`dpkg --configure -a` writes the file anew each time, also when it has nothing to do."""
        self.computer.armed()
        status = self.computer.root / "var/lib/dpkg/status"
        text = status.read_text(encoding="utf-8")
        status.unlink()
        status.write_text("\n\n".join(reversed(text.strip("\n").split("\n\n"))) + "\n\n", encoding="utf-8")
        self.assertEqual(self.computer.boot(), RESTART, self.computer.output())
        self.assertTrue(self.computer.is_new())

    def test_the_first_start_is_not_well(self) -> None:
        """What was whole before the restart is not any more: the packages are worked on again, and not without an end."""
        self.computer.armed().boot()
        initrd = self.computer.root / f"boot/initrd.img-{KERNEL}"
        initrd.unlink()
        self.assertEqual(self.computer.boot(), RESTART)
        self.assertTrue(initrd.exists())
        self.assertEqual(self.computer.boot(), LOGIN)
        self.assertEqual(self.computer.told()["code"], "upgraded")

    def test_never_round_and_round(self) -> None:
        """Whatever the first start of CaramOS 2 finds, each time anew."""
        self.computer.armed().boot()
        manager = self.computer.root / "usr/sbin/lightdm"
        manager.unlink()
        self.assertLessEqual(self.computer.until_login(), 4)
        self.assertEqual(self.computer.told()["code"], "half")
        self.assertIn("login", self.computer.told()["detail"])

    # -- at-start
    def test_the_update_of_another_program(self) -> None:
        (self.computer.root / "system-update").symlink_to("/var/lib/PackageKit")
        self.assertEqual(self.computer.boot(), LOGIN)
        self.assertTrue((self.computer.root / "system-update").is_symlink())
        self.assertEqual(self.computer.calls("systemctl"), [])

    def test_a_link_that_stays(self) -> None:
        """A disk that is read only: the login comes, and at each start again."""
        self.computer.armed()
        self.computer.program("rm", "#!/bin/sh\nexit 1\n")
        self.assertEqual(self.computer.boot(), LOGIN)
        self.assertIn("systemctl --no-block isolate graphical.target", self.computer.calls())
        self.assertFalse(self.computer.is_new())

    def test_python_is_half_there(self) -> None:
        """Another version is there, or dpkg can bring it in order, or neither: then the text and the login."""
        python = self.computer.root / "usr/bin/python3"
        target = python.readlink()
        self.computer.armed()
        python.unlink()
        python.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        python.chmod(0o755)
        self.assertEqual(self.computer.boot(), RESTART)
        self.assertEqual(self.computer.boot(), LOGIN)
        self.assertIn("dpkg --configure -a", self.computer.read("/run/issue.d/caramos-upgrade.issue"))
        self.assertEqual(self.computer.journal().stage, journal.ARM)
        (self.computer.root / "usr/bin/python3.12").symlink_to(target)
        self.assertEqual(self.computer.boot(), LOGIN)
        self.assertEqual(self.computer.told()["code"], "interrupted")

    def test_apt_goes_first_with_the_files_that_are_here(self) -> None:
        """No Python works, and there is no network: apt must not want what only the lists of the whole release have."""
        self.computer.armed()
        self.computer.boot(cut_at="before-apt")
        work = self.computer.view().work
        self.assertTrue((work / "here/Packages").exists(), self.computer.output())
        python = self.computer.root / "usr/bin/python3"
        python.unlink()
        python.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        python.chmod(0o755)
        for name in ("apt-get", "dpkg"):
            # A script of a package can read what it is given: the names of the other torn packages are not for it.
            self.computer.program(name, f'#!/bin/sh\necho "{name} $*" >> "$QA_COMPUTER/calls"\ncat > /dev/null\n')
        # Python itself was cut in two: apt would leave it alone (test_steps.py, ..._is_unpacked_once_more).
        for file in ("python3_1%3a3.14_all.deb", "rsync_3_all.deb"):
            (work / "archives" / file).touch()
        self.computer.program("dpkg-query", "#!/bin/sh\necho 'ok fcitx5_5.1.19_all.deb'\necho 'reinstreq python3_1:3.14_all.deb'\necho 'reinstreq gone_1_all.deb'\necho 'reinstreq rsync_3_all.deb'\n")
        self.computer.boot()
        self.assertEqual([call for call in self.computer.calls("dpkg") if "--unpack" in call],
                         [f"dpkg --force-confdef --force-confold --unpack {work}/archives/{file}" for file in ("python3_1%3a3.14_all.deb", "rsync_3_all.deb")] * 2)
        self.assertEqual(self.computer.calls("apt-get"), [f"apt-get -c {work}/apt.conf -c {work}/here.conf -f install --no-download --no-remove -y"])

    # -- the first start, and with a network
    def test_what_is_told(self) -> None:
        self.computer.installed("grub-pc")
        self.computer.write("/var/cache/debconf/grub-pc", "")
        self.computer.write("/var/lib/AccountsService/users/lan", "[User]\nXSession=mate\nLanguage=vi\n")
        (self.computer.root.parent / "kernel").write_text("6.17.0-9-generic", encoding="utf-8")
        self.computer.armed().until_login()
        told = self.computer.told()
        self.assertEqual(told["notes"][-3:], ["kernel 6.17.0-9-generic", "grub-disk", "session lan"], self.computer.output())
        self.assertTrue(told["grub_failed"])
        self.assertEqual(self.computer.read("/var/lib/AccountsService/users/lan"),
                         "[User]\nSession=cinnamon\nXSession=cinnamon\nLanguage=vi\n")

    def test_with_a_network(self) -> None:
        self.computer.armed().until_login()
        self.assertTrue(self.computer.view().archives.exists())
        ours, others = self.computer.new[next(uri for uri in self.computer.new if "vietnamlinuxfamily" in uri)], self.computer.new[UBUNTU]
        ours.add("caramos-ota", "2.0.0.1")
        others.add("fcitx5", "5.1.20")
        self.computer.publish()
        (self.computer.root.parent / "ota").write_text("[✓] a line\nError: it says no\nwhat it expected\n", encoding="utf-8")
        self.assertEqual(self.computer.online(), after.DONE, self.computer.output())
        self.assertEqual(self.computer.view().versions()["caramos-ota"], "2.0.0.1", self.computer.output())
        self.assertEqual(self.computer.view().versions()["fcitx5"], "5.1.19")
        self.assertEqual(self.computer.told()["notes"], ["waiting 1", "ota Error: it says no"], self.computer.output())
        self.assertFalse(self.computer.view().work.exists())
        self.assertFalse((self.computer.root / after.TO_DO).exists())

    def apt_check(self) -> int:
        view = self.computer.view()
        view._configure()
        return view._run(["apt-get", "check"]).returncode

    def test_a_list_that_lost_its_end(self) -> None:
        """The power went before the disk had the new lists. apt itself never fetches a list again whose source is the same."""
        self.computer.armed().until_login()
        to_do = self.computer.read(f"/{after.TO_DO}")
        self.assertEqual(self.computer.online(), after.DONE, self.computer.output())
        for path in (self.computer.root / "var/lib/apt/lists").glob("*_Packages"):
            path.write_bytes(path.read_bytes() + b"\nPackage: cut\nVersion: 1\nArchitecture: all\nDepends: half (>= ")
        self.assertNotEqual(self.apt_check(), 0)
        self.computer.write(f"/{after.TO_DO}", to_do)
        self.assertEqual(self.computer.online(), after.DONE, self.computer.output())
        self.assertNotIn("lists", self.computer.told()["notes"])
        self.assertIn("the lists of apt are damaged", self.computer.output())
        self.assertEqual(self.apt_check(), 0)

    def test_without_a_network(self) -> None:
        self.computer.armed().until_login()
        whole.Whole.offline(type("Of", (), {"base": self.computer.root.parent, "machine": self.computer})())
        self.assertEqual(self.computer.online(), after.LATER, self.computer.output())
        self.computer.write(f"/{after.TO_DO}", json.dumps({"tries": after.TRIES}))
        self.assertEqual(self.computer.online(), after.DONE)
        self.assertEqual(self.computer.told()["notes"], ["lists"])


class WordsTests(unittest.TestCase):
    def test_the_boot_screen_can_show_them(self) -> None:
        """Plymouth shows a letter with a hook above as a box. The text consoles have a font of their own."""
        for lang, words in endings.BOOT.items():
            for key, text in words.items():
                if not key.startswith("issue"):
                    self.assertNotRegex(text, "[ảẳẩẻểỉỏổởủửỷẢẲẨẺỂỈỎỔỞỦỬỶ]", (lang, key))

    def test_both_languages(self) -> None:
        for table in (endings.WORDS, endings.ENDS, endings.BOOT):
            self.assertEqual(table["vi"].keys(), table["en"].keys())


if __name__ == "__main__":
    unittest.main()
