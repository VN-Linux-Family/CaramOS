"""caramos-restore-mint-look: Linux Mint's look back for one account (plan-phase-3 Task 8; design 4.3; TC-RUN-12,
TC-CONV-14, TC-CONV-17).

Each test has a home as Linux Mint left it, logs it in so that it is converted, asks for Mint's look with the command
and logs in again. RestoreCase logs in as LoginCase does, with the two snippets that look at a request (62 and 69) in
their places. The sweep answers the commands in this process, as the one of the conversion does. RealToolsTests runs
dconf, GSettings and xfconf themselves in a D-Bus session whose whole environment is the test's.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import sysconfig
import unittest
from pathlib import Path
from unittest import mock

import test_user_steps_convert
from harness import require_tools
from test_user_steps import COMMON, ID, LIBRARY, OTHER_ID, PACKAGE_DIR, UID, USER
from test_user_steps_convert import CUSTOM, OWN, SCHEMAS, SHIPPED, tree
from test_user_steps_input_method import (
    CARAMOS,
    ENGINES,
    ENTRIES,
    IBUS,
    LOCALE,
    LOGIN,
    LOGIN_PROGRAM,
    MINTS_PROFILE,
    SHELLS,
    SNIPPETS,
    SOURCES,
    STARTED,
    XINPUTRC,
    LoginCase,
    fcitx5_profile,
)

from caramos_user_steps import input_method
from caramos_user_steps import main as main_module
from caramos_user_steps import restore as restore_module

OTA = PACKAGE_DIR.parent / "caramos-ota"
COMMAND = COMMON / "usr/bin/caramos-restore-mint-look"
XFCE_SNIPPET = SNIPPETS + "62caramos-xfce-defaults"
FIRST_SNIPPET = SNIPPETS + "69caramos-restore-input-method"
REQUEST = ".local/state/caramos/restore-mint-look"
MINT_LOOK = ".config/caramos/mint-look"
JOURNAL = "var/lib/caramos/converting"
CHANNELS = ".config/xfce4/xfconf/xfce-perchannel-xml/"
COMPILER = f"usr/lib/{sysconfig.get_config_var('MULTIARCH')}/glib-2.0/glib-compile-schemas"

NO_COPY = "Tài khoản này không có cài đặt Mint nào được cất lại."
BOTH_BACK = "Bạn đăng xuất rồi đăng nhập lại, giao diện Mint và bộ gõ cũ sẽ trở lại."
LOOK_BACK = "Bạn đăng xuất rồi đăng nhập lại, giao diện Mint sẽ trở lại."

# What Mint's own overrides say, as `gsettings list-recursively` prints it.
MINTS = """org.cinnamon enabled-applets ['panel1:left:0:menu@cinnamon.org:0', 'mint']
org.cinnamon next-applet-id 30
org.cinnamon panel-zone-text-sizes '[]'
org.cinnamon panels-autohide ['1:false']
org.cinnamon panels-enabled ['1:0:bottom']
org.cinnamon.desktop.interface gtk-theme 'Mint-Y-Aqua'
org.cinnamon.desktop.interface icon-theme 'Mint-Y-Sand'
org.cinnamon.sounds login-enabled true
"""
MINTS_DEFAULTS = {
    "/org/cinnamon/enabled-applets": "['panel1:left:0:menu@cinnamon.org:0', 'mint']",
    "/org/cinnamon/panel-zone-text-sizes": "'[]'",
    "/org/cinnamon/panels-autohide": "['1:false']",
    "/org/cinnamon/panels-enabled": "['1:0:bottom']",
    "/org/cinnamon/desktop/interface/gtk-theme": "'Mint-Y-Aqua'",
    "/org/cinnamon/desktop/interface/icon-theme": "'Mint-Y-Sand'",
    "/org/cinnamon/sounds/login-enabled": "true",
}
FAKE_GSETTINGS = """#!/bin/sh
case $* in
  "list-schemas --print-paths") cat "$FAKE_SCHEMAS" ;;
  "list-recursively "*)
    [ "$GSETTINGS_BACKEND" = memory ] && [ -e "$GSETTINGS_SCHEMA_DIR/gschemas.compiled" ] || exit 1
    grep "^$2 " "$FAKE_MINT" ;;
  *) exit 1 ;;
esac
"""
FAKE_COMPILER = """#!/bin/sh
ls "$1" >"$COMPILED"
: >"$1/gschemas.compiled"
"""


# Who has the lines for IBus in ~/.profile: im-config finds them set and keeps its hands off.
FROM_PROFILE = {name: value for name, value in IBUS.items() if name != "CLUTTER_IM_MODULE"}


def contents(folder: Path, *without: str) -> dict[str, tuple]:
    """Every entry of a folder with its kind and content. Not its rights: what comes back is the person's alone."""
    return {name: (kind, content) for name, (kind, _, content) in tree(folder).items()
            if not any(name == left or name.startswith(left + "/") for left in without)}


class RestoreCase(LoginCase):
    # What stays in a home beside what it had on Mint. The computer is still CaramOS, so Mint's welcome stays away.
    LEFT = (".local", ".config/caramos", ".config/dconf", ".linuxmint")

    def setUp(self) -> None:
        super().setUp()
        self.system_copy(COMMON / FIRST_SNIPPET, FIRST_SNIPPET)
        self.system_copy(PACKAGE_DIR / "payload/caramos-settings-xfce" / XFCE_SNIPPET, XFCE_SNIPPET)
        login = LOGIN.replace("for snippet in ", "for snippet in 62caramos-xfce-defaults 69caramos-restore-input-method ")
        self.login_script.write_text(login, encoding="utf-8")
        self.program(self.bin / "gsettings", FAKE_GSETTINGS)
        self.program(self.bin / "gdbus", "#!/bin/sh\nexit 1\n")
        self.program(self.root / COMPILER, FAKE_COMPILER)
        # Vietnamese need not be installed where this runs; the real one complains then.
        self.program(self.bin / "locale", LOCALE)
        # A run that is killed leaves its temporary folder.
        self.temporary = self.tmp / "temporary"
        self.temporary.mkdir()
        patch = mock.patch("tempfile.tempdir", str(self.temporary))
        patch.start()
        self.addCleanup(patch.stop)
        self.environ |= {"FAKE_MINT": str(self.tmp / "mint"), "COMPILED": str(self.tmp / "compiled"),
                         "LANG": "vi_VN.UTF-8", "TMPDIR": str(self.temporary)}
        (self.tmp / "mint").write_text(MINTS, encoding="utf-8")

    # --- the command -------------------------------------------------------------------------------------------------

    def ask(self, *arguments: str, answer: str = "", **environ: str) -> subprocess.CompletedProcess:
        """The command, as the person runs it in a terminal; the programs it looks for are those of the test's root."""
        code = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); from caramos_user_steps.restore "
                "import command; sys.exit(command(sys.argv[3:], root=Path(sys.argv[2])))")
        return subprocess.run([sys.executable, "-IB", "-c", code, str(LIBRARY), str(self.root), *arguments],
                              env={**self.environ, **environ}, input=answer, capture_output=True, text=True, timeout=60)

    def ask_for_mints_look(self) -> str:
        result = self.ask("--yes")
        self.assertEqual((0, ""), (result.returncode, result.stderr))
        return result.stdout

    @property
    def request(self) -> Path:
        return self.home / REQUEST

    def request_words(self) -> list[str]:
        return self.request.read_text(encoding="utf-8").split()

    # --- the home ----------------------------------------------------------------------------------------------------

    @property
    def now(self) -> Path:
        """Where the settings of just before the restore are."""
        return self.copies / "before-mint-look"

    def put(self, relative: str) -> Path:
        return self.system_file(relative, "")

    def first_day(self) -> tuple:
        """What a session on Linux Mint was: its variables, the daemons that started, the login entries."""
        journal = self.put(JOURNAL)
        try:
            session = self.display_manager_login()
            return session, self.daemons(), self.login_entries()
        finally:
            journal.unlink()

    def bamboo_by_itself(self) -> None:
        """An engine in IBus's own list, and no file that names IBus: im-config takes it by itself."""
        self.mint_account()
        self.engines("xkb:us::eng", "Bamboo")

    def restored(self) -> dict[str, tuple]:
        """Convert, ask and log in once more. Returns the home as it was on Mint."""
        before = contents(self.home, *self.LEFT)
        self.login()
        self.assertNotEqual(before, contents(self.home, *self.LEFT))
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done()
        return before

    def assert_done(self, word: str = "own") -> None:
        """`word`: "caramos" for who had no input method on Mint, as mint_account() without an engine."""
        self.assertFalse(self.request.exists(), self.log_lines()[-6:])
        self.assertTrue((self.home / MINT_LOOK).is_file())
        self.assertEqual(word + "\n", self.word())

    def lines(self, *words: str) -> list[str]:
        return [line for line in self.log_lines() if all(word in line for word in words)]


class CommandTests(RestoreCase):
    def test_no_copy_says_so(self) -> None:
        # The command itself, from its own place in the package.
        self.assertTrue(os.access(COMMAND, os.X_OK))
        for case in ("nothing", "not finished", "a link"):
            with self.subTest(case=case):
                if case == "not finished":
                    self.home_file(".local/share/caramos/before-caramos/dconf.ini", "")
                elif case == "a link":
                    self.home_file("copy/info.json", json.dumps({"id": ID}))
                    shutil.rmtree(self.saved)
                    self.saved.symlink_to(self.home / "copy")
                before = tree(self.home)
                for arguments in ((), ("--yes",)):
                    result = subprocess.run([str(COMMAND), *arguments], env=self.environ, stdin=subprocess.DEVNULL,
                                            capture_output=True, text=True, timeout=60)
                    self.assertEqual((1, "", NO_COPY + "\n"), (result.returncode, result.stdout, result.stderr))
                self.assertEqual(before, tree(self.home))

    def test_root_is_refused(self) -> None:
        self.ibus_person()
        self.login()
        before = tree(self.home)
        with mock.patch("os.geteuid", return_value=0), mock.patch("sys.stderr") as stderr:
            for arguments in ([], ["--yes"], ["--cancel"]):
                self.assertEqual(1, restore_module.command(arguments, root=self.root, environ=self.environ))
        self.assertIn("sudo", stderr.write.call_args_list[0].args[0])
        self.assertEqual(before, tree(self.home))

    def test_asks_once(self) -> None:
        self.ibus_person()
        self.login()
        before = tree(self.home)
        for answer in ("", "\n", "k\n", "không\n", "cancel\n"):
            with self.subTest(answer=answer):
                result = self.ask(answer=answer)
                self.assertEqual((1, ""), (result.returncode, result.stderr))
                self.assertTrue(result.stdout.endswith("Chưa có gì thay đổi.\n"), result.stdout)
                self.assertEqual(before, tree(self.home))
        for answer in ("c\n", "C\n", "có\n", " y \n"):
            with self.subTest(answer=answer):
                result = self.ask(answer=answer)
                self.assertEqual((0, ""), (result.returncode, result.stderr))
                self.assertIn("Trả lại giao diện Linux Mint cho tài khoản này?", result.stdout)
                self.assertIn(BOTH_BACK + "\n", result.stdout)
                self.request.unlink()

    def test_ctrl_c_at_the_question(self) -> None:
        self.ibus_person()
        self.login()
        before = tree(self.home)
        with subprocess.Popen([str(COMMAND)], env=self.environ, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as process:
            said = ""
            while not said.endswith("để thôi: ") and (letter := process.stdout.read(1)):
                said += letter
            # Python does not see a signal that comes just before it begins to read: then once more, as a person would.
            for _ in range(6):
                process.send_signal(signal.SIGINT)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(timeout=10)  # communicate closes its input, which is an answer too
                    break
            _, errors = process.communicate(timeout=60)
        self.assertEqual((130, ""), (process.returncode, errors))
        self.assertEqual(before, tree(self.home))

    def test_only_the_request_is_written(self) -> None:
        self.ibus_person()
        self.login()
        before = tree(self.home)
        values = self.user_dconf()
        said = self.ask_for_mints_look()
        self.assertEqual(BOTH_BACK, said.splitlines()[0])
        self.assertIn("caramos-restore-mint-look --cancel", said)
        after = tree(self.home)
        self.assertEqual((stat.S_IFREG, 0o600), after.pop(REQUEST)[:2])
        self.assertEqual((before, values), (after, self.user_dconf()))
        copy, ident, tries = self.request_words()
        self.assertEqual((ID, "0"), (copy, tries))
        self.assertRegex(ident, r"^[0-9a-f-]{36}$")
        self.assertNotEqual(ID, ident)

    def test_a_waiting_request_keeps_its_id(self) -> None:
        # Its first try may have saved the settings already, and that copy is the one to keep.
        self.ibus_person()
        self.login()
        self.ask_for_mints_look()
        ident = self.request_words()[1]
        self.request.write_text(f"{ID} {ident} 2\n", encoding="utf-8")
        self.ask_for_mints_look()
        self.assertEqual([ID, ident, "0"], self.request_words())
        self.request.write_text(f"{OTHER_ID} {ident} 2\n", encoding="utf-8")
        self.ask_for_mints_look()
        self.assertNotEqual(ident, self.request_words()[1])

    def test_says_what_the_person_will_type_with(self) -> None:
        for case, person, removed, last, before in (
            ("ibus", self.ibus_person, "", BOTH_BACK, "Bộ gõ cũ cũng trở lại, và Lotus không tự chạy nữa."),
            ("ibus, which is gone", self.ibus_person, "ibus-daemon", LOOK_BACK,
             "Bộ gõ cũ không còn trên máy, nên bạn vẫn gõ bằng Lotus."),
            ("ibus by itself", self.bamboo_by_itself, "", LOOK_BACK,
             "Bộ gõ trở lại như hồi dùng Linux Mint, và Lotus không tự chạy nữa."),
            ("ibus by itself, which is gone", self.bamboo_by_itself, "ibus-daemon", LOOK_BACK,
             "Bộ gõ cũ không còn trên máy, nên bạn vẫn gõ bằng Lotus."),
            ("none, on Cinnamon", self.mint_account, "", LOOK_BACK,
             "Hồi đó tài khoản này chưa có bộ gõ, nên bạn vẫn gõ bằng Lotus."),
            ("none, on Xfce", self.mint_account, "ibus-daemon", LOOK_BACK,
             "Hồi đó tài khoản này chưa có bộ gõ, nên bạn vẫn gõ bằng Lotus."),
        ):
            with self.subTest(case=case):
                self.fresh_home()
                person()
                self.login()
                if removed:
                    (self.root / "usr/bin" / removed).unlink()
                result = self.ask(answer="c\n")
                self.assertIn(last + "\n", result.stdout)
                self.assertIn(before + "\n", result.stdout)
                self.assertEqual(last == BOTH_BACK, BOTH_BACK in result.stdout)
                if removed:
                    self.program(self.root / "usr/bin" / removed, STARTED)

    def test_cancel_changes_nothing(self) -> None:
        self.ibus_person()
        self.login()
        before, values = tree(self.home), self.user_dconf()
        self.assertIn("Không có yêu cầu nào đang chờ.", self.ask("--cancel").stdout)
        self.ask_for_mints_look()
        result = self.ask("--cancel")
        self.assertEqual((0, "Đã hủy. Bạn vẫn dùng giao diện CaramOS.\n", ""),
                         (result.returncode, result.stdout, result.stderr))
        self.assertEqual(before, tree(self.home))
        self.runs.unlink(missing_ok=True)
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assertFalse(self.runs.exists())
        self.assertEqual((before, values), (tree(self.home), self.user_dconf()))
        self.request.write_text("x", encoding="utf-8")
        self.assertIn("Đã hủy.", self.ask("--cancel").stdout)
        self.assertFalse(self.request.exists())

    def test_cancel_after_a_try_does_not_say_that_nothing_changed(self) -> None:
        self.ibus_person()
        self.login()
        self.ask_for_mints_look()
        self.request.write_text(" ".join([*self.request_words()[:2], "1"]) + "\n", encoding="utf-8")
        said = self.ask("--cancel").stdout
        self.assertFalse(self.request.exists())
        self.assertIn("một phần cài đặt có thể đã đổi", said)
        self.assertIn("before-mint-look", said)
        # A login that ended after its first run: no try is counted, and the old input method is back.
        self.ask_for_mints_look()
        main_module.main(["restore-input-method"], root=self.root, environ=self.environ)
        self.assertEqual(("0", "own\n"), (self.request_words()[2], self.word()))
        self.assertIn("một phần cài đặt có thể đã đổi", self.ask("--cancel").stdout)
        # The copy of an earlier request says nothing about this one.
        self.ask_for_mints_look()
        self.assertEqual("Đã hủy. Bạn vẫn dùng giao diện CaramOS.\n", self.ask("--cancel").stdout)

    def test_request_that_cannot_be_written(self) -> None:
        self.ibus_person()
        self.login()
        self.request.parent.chmod(0o500)
        result = self.ask("--yes")
        self.request.parent.chmod(0o700)
        self.assertEqual((1, ""), (result.returncode, result.stdout))
        self.assertIn("Chưa ghi lại được yêu cầu", result.stderr)

    def test_languages_and_arguments(self) -> None:
        self.ibus_person()
        self.login()
        texts = restore_module.TEXTS
        self.assertEqual(set(texts["vi"]), set(texts["en"]))
        # A terminal of 80 columns would cut a longer line in the middle of a word.
        self.assertEqual([], [line for text in texts.values() for said in text.values() for line in said.split("\n")
                              if len(line) > 80])
        self.assertIn("Log out and log in again", self.ask("--yes", LANG="en_US.UTF-8").stdout)
        self.assertIn(BOTH_BACK, self.ask("--yes", LANG="en_US.UTF-8", LANGUAGE="vi:en").stdout)
        self.request.unlink()
        for arguments, code in ((("--help",), 0), (("-h",), 0), (("--now",), 2), (("--yes", "--cancel"), 2)):
            with self.subTest(arguments=arguments):
                result = self.ask(*arguments)
                self.assertEqual(code, result.returncode)
                self.assertIn("caramos-restore-mint-look", result.stderr if code else result.stdout)
                self.assertFalse(self.request.exists())

    def test_name_differs_from_caramos_restore_look(self) -> None:
        # TC-PKG-11: caramos-ota's caramos-restore-look does the opposite, on Xfce.
        ours = {path.name for path in PACKAGE_DIR.glob("payload/*/usr/bin/*")}
        self.assertIn("caramos-restore-mint-look", ours)
        self.assertTrue((OTA / "usr/share/caramos-ota/xfce/caramos-restore-look").is_file())
        theirs = {line.split()[0].rsplit("/", 1)[1] for line in (OTA / "debian/install").read_text(encoding="utf-8")
                  .splitlines() if line.split()[1:] == ["usr/bin/"]}
        self.assertIn("caramos-ota", theirs)
        self.assertEqual(set(), ours & (theirs | {"caramos-restore-look"}))


class RestoreTests(RestoreCase):
    def test_everything_of_the_copy_comes_back(self) -> None:
        self.ibus_person()
        values = self.user_dconf()
        before = self.restored()
        self.assertEqual(before, contents(self.home, *self.LEFT, *(".config/autostart/" + name for name in ENTRIES)))
        # Everything was the person's own on Mint, so no default of Mint's was needed.
        self.assertEqual(values, self.user_dconf())
        self.assertIn("user-steps: this account has Linux Mint's look again", self.log_lines())

    def test_folders_that_are_gone_come_back(self) -> None:
        self.ibus_person()
        before = contents(self.home, *self.LEFT)
        self.login()
        for name in ("cinnamon", "xfce4", "autostart"):
            shutil.rmtree(self.home / ".config" / name, ignore_errors=True)
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done()
        after = contents(self.home, *self.LEFT, *(".config/autostart/" + name for name in ENTRIES))
        # Only what CaramOS had no part in is not in the copy.
        self.assertEqual(["nextcloud.desktop"], [name.rpartition("/")[2] for name in before if name not in after])
        self.assertEqual({name: entry for name, entry in before.items() if name in after}, after)

    def test_synced_before_it_takes_its_place(self) -> None:
        # A file that is renamed over another one before it is synced can be empty after a power cut, and nothing tries
        # again: the request is gone by then.
        self.ibus_person()
        self.home_file(".config/fcitx5/profile", fcitx5_profile("keyboard-us", "unikey"))
        self.login()
        self.ask_for_mints_look()
        real_fsync, real_rename = os.fsync, os.rename
        synced, not_synced, back = set(), [], set()

        def fsync(descriptor: int) -> None:
            real_fsync(descriptor)
            info = os.fstat(descriptor)
            synced.add((info.st_dev, info.st_ino))

        def rename(old, new, **kwargs) -> None:
            if str(old).endswith(".caramos-new-0"):
                for path in [Path(old), *Path(old).rglob("*")]:
                    name = str(Path(new, path.relative_to(old)).relative_to(self.home))
                    info = path.lstat()
                    # A link has nothing to sync: it is in its folder.
                    if not stat.S_ISLNK(info.st_mode) and (info.st_dev, info.st_ino) not in synced:
                        not_synced.append(name)
                    if stat.S_ISREG(info.st_mode):
                        back.add(name)
                # What is renamed over gives its number free, and a later file may get it.
                synced.clear()
            real_rename(old, new, **kwargs)

        with mock.patch("os.fsync", fsync), mock.patch("os.rename", rename):
            for argument in ("restore-input-method", "cinnamon"):
                self.assertEqual(0, main_module.main([argument], root=self.root, environ=self.environ))
        self.assert_done()
        self.assertEqual([], not_synced)
        # Nothing came back by another way: these are all the files of the copy.
        places = {"xfconf": CHANNELS, "spices": ".config/cinnamon/spices/", "panel": ".config/xfce4/panel/",
                  "input-method/fcitx5": ".config/fcitx5/", "input-method/autostart": ".config/autostart/"}
        saved = {place + str(path.relative_to(self.saved / part)) for part, place in places.items()
                 for path in (self.saved / part).rglob("*") if path.is_file() and not path.is_symlink()}
        self.assertEqual(saved | {".xinputrc"}, back)

    def test_a_key_that_was_never_changed_gets_mints_default(self) -> None:
        own = {"/org/cinnamon/desktop/interface/gtk-theme": "'Mint-Y-Red'", "/org/gnome/gedit/font": "'Mono 14'"}
        self.mint_account()
        self.dconf_values(user=own)
        self.login()
        self.dconf_values(user={**self.user_dconf(), "/org/cinnamon/enabled-applets": "['new']", "/org/new/key": "1",
                                CUSTOM + "binding": "['<Super>n']"})
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done("caramos")
        self.assertEqual({**MINTS_DEFAULTS, **own}, self.user_dconf())
        compiled = (self.tmp / "compiled").read_text(encoding="utf-8").split()
        self.assertIn("zy_other.gschema.override", compiled)
        self.assertEqual([], [name for name in compiled if name.startswith("zz_caramos")])
        self.assertEqual([], os.listdir(self.temporary))

    def test_present_settings_saved_first(self) -> None:
        self.ibus_person()
        self.login()
        self.home_file(".config/fcitx5/profile", fcitx5_profile("keyboard-us", "lotus", "mozc"))
        self.home_file(".config/autostart/ibus.desktop", "[Desktop Entry]\nExec=ibus-daemon\n")
        self.home_file(".config/cinnamon/spices/Cinnamenu@json/0.json", "{}")
        self.home_file(CHANNELS + "xsettings.xml", "<channel name='caramos'/>\n")
        self.dconf_values(user={**self.user_dconf(), "/org/cinnamon/enabled-applets": "['caramos']"})
        values = self.user_dconf()
        self.ask_for_mints_look()
        ident = self.request_words()[1]
        self.display_manager_login()
        self.assert_done()
        self.assertEqual(["before-caramos", "before-mint-look"], sorted(os.listdir(self.copies)))
        self.assertEqual(values, self.parsed_dump(self.now / "dconf.ini"))
        self.assertEqual("{}", (self.now / "spices/Cinnamenu@json/0.json").read_text(encoding="utf-8"))
        self.assertEqual("<channel name='caramos'/>\n", (self.now / "xfconf/xsettings.xml").read_text(encoding="utf-8"))
        self.assertIn("Name=mozc\n", (self.now / "input-method/fcitx5/profile").read_text(encoding="utf-8"))
        self.assertEqual(["ibus.desktop"], os.listdir(self.now / "input-method/autostart"))
        info = json.loads((self.now / "info.json").read_text(encoding="utf-8"))
        self.assertEqual((ident, "cinnamon"), (info["id"], info["desktop"]))
        self.assertEqual(0o700, stat.S_IMODE(self.now.stat().st_mode))
        self.assert_whole_copy_of_ibus_person()

    def assert_whole_copy_of_ibus_person(self) -> None:
        self.assertEqual(ID, self.info()["id"])
        self.assertEqual(XINPUTRC.format("ibus"), (self.saved / "input-method/xinputrc").read_text(encoding="utf-8"))
        self.assertEqual(["displays.xml", "xfce4-panel.xml", "xsettings.xml"], sorted(os.listdir(self.saved / "xfconf")))

    def test_what_was_not_there_goes(self) -> None:
        # Nothing but two dconf values on Mint: folders, channels and entries that came since are not in the copy.
        own = {"/org/other/key": "1", ENGINES: "['Bamboo']"}
        self.dconf_values(user=own)
        self.home_file(".config/dconf/user", "GVariant")
        self.login()
        self.home_file(".config/cinnamon/spices/Cinnamenu@json/0.json", "{}")
        self.home_file(".config/xfce4/panel/docklike-2.rc", "x")
        self.home_file(CHANNELS + "xfce4-panel.xml", "<channel/>\n")
        self.home_file(CHANNELS + "notes.txt", "not a channel")
        self.home_file(".config/fcitx5/conf/lotus.conf", "x")
        self.home_file(".config/autostart/later.desktop", "[Desktop Entry]\nExec=ibus-daemon -drx\n")
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done()
        self.assertEqual({**own, **MINTS_DEFAULTS}, self.user_dconf())
        self.assertEqual(set(ENTRIES), set(os.listdir(self.home / ".config/autostart")))
        for name in ("cinnamon/spices", "xfce4/panel", "fcitx5"):
            self.assertFalse(os.path.lexists(self.home / ".config" / name), name)
        self.assertEqual(["notes.txt"], os.listdir(self.home / CHANNELS))
        self.assertFalse(os.path.lexists(self.home / ".xinputrc"))

    def test_not_converted_again_at_the_next_login(self) -> None:
        self.ibus_person()
        stamps = []
        self.restored()
        after, values = contents(self.home, ".local"), self.user_dconf()
        stamps.append(self.stamp())
        self.assertIn(f"accounts {ID}\n", self.stamp() or "")
        for _ in range(2):
            self.runs.unlink(missing_ok=True)
            self.assertEqual(FROM_PROFILE, self.display_manager_login())
            self.assertFalse(self.runs.exists(), "an account that is up to date starts nothing")
            self.login()
            self.assertEqual((after, values), (contents(self.home, ".local"), self.user_dconf()))
            stamps.append(self.stamp())
        self.assertEqual(1, len(set(stamps)))
        self.assertEqual(["before-caramos", "before-mint-look"], sorted(os.listdir(self.copies)))

    def test_later_steps_still_run(self) -> None:
        self.mint_account()
        self.login()
        self.add_step(5)
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done("caramos")
        self.assertEqual(["0005-all-fix.py"], self.ran())
        self.assertEqual(f"cinnamon 5\nxfce 4\naccounts {ID}\n", self.stamp())

    def test_second_request_saves_again(self) -> None:
        self.ibus_person()
        self.restored()
        first = tree(self.now)
        first_id = json.loads((self.now / "info.json").read_text(encoding="utf-8"))["id"]
        self.dconf_values(user={"/org/cinnamon/enabled-applets": "['later']"})
        self.ask_for_mints_look()
        self.assertNotEqual(first_id, self.request_words()[1])
        self.display_manager_login()
        self.assert_done()
        self.assertEqual(["before-caramos", "before-mint-look", f"before-mint-look.{first_id}"],
                         sorted(os.listdir(self.copies)))
        self.assertEqual(first, tree(self.copies / f"before-mint-look.{first_id}"))
        self.assertEqual({"/org/cinnamon/enabled-applets": "['later']"}, self.parsed_dump(self.now / "dconf.ini"))
        self.assertEqual({**SHIPPED, **OWN},
                         {path: value for path, value in self.user_dconf().items() if "ibus" not in path})

    def test_converted_anew(self) -> None:
        # The system was installed anew and converted again: the account is CaramOS's like any other.
        self.ibus_person()
        self.restored()
        self.write_accounts(system="converted", listed={str(UID): {"user": USER, "mode": "converted"}}, ident=OTHER_ID)
        self.login()
        self.assertIn("user-steps: converted", self.log_lines())
        self.assertFalse(os.path.lexists(self.home / MINT_LOOK))
        self.assert_lotus()
        self.assertEqual(OTHER_ID, self.info()["id"])
        self.assertIn(f"before-caramos.{ID}", os.listdir(self.copies))

    def test_waits_while_converting(self) -> None:
        self.ibus_person()
        self.login()
        self.ask_for_mints_look()
        before = tree(self.home / ".config"), self.request_words()
        journal = self.put(JOURNAL)
        self.display_manager_login()
        self.login()
        self.assertEqual(before, (tree(self.home / ".config"), self.request_words()))
        self.assertFalse(self.now.exists())
        journal.unlink()
        self.display_manager_login()
        self.assert_done()

    def test_request_that_does_not_fit(self) -> None:
        self.ibus_person()
        self.login()
        config, values = tree(self.home / ".config"), self.user_dconf()
        for text in ("", "x\n", f"{ID} {OTHER_ID}\n", f"{ID} {OTHER_ID} x\n", f"{ID} ../../x 0\n", "\xff" * 5000,
                     f"{OTHER_ID} {ID} 0\n"):
            with self.subTest(text=text[:80]):
                self.request.write_text(text, encoding="utf-8")
                self.display_manager_login()
                self.assertFalse(self.request.exists())
                self.assertEqual((config, values), (tree(self.home / ".config"), self.user_dconf()))
                self.assertFalse(self.now.exists())
        self.assertEqual(CARAMOS, self.display_manager_login())

    def test_other_desktops(self) -> None:
        # The runner knows Cinnamon and Xfce. In another session nothing happens, and the request waits.
        self.ibus_person()
        self.login()
        self.ask_for_mints_look()
        before = tree(self.home)
        self.environ["XDG_CURRENT_DESKTOP"] = "KDE"
        self.display_manager_login()
        self.assertEqual(contents(self.home, ".local/state/caramos/user-steps.log"),
                         {name: (kind, content) for name, (kind, _, content) in before.items()
                          if not name.endswith("user-steps.log")})

    def test_desktop_from_the_name_of_the_session(self) -> None:
        # LightDM sets XDG_CURRENT_DESKTOP for Xfce only; that of Cinnamon comes later.
        self.ibus_person()
        self.login()
        self.ask_for_mints_look()
        self.home_file(".profile", MINTS_PROFILE)  # nothing but the first run brings IBus back in this login
        del self.environ["XDG_CURRENT_DESKTOP"]
        self.environ["DESKTOP_SESSION"] = "cinnamon"
        self.assertEqual(IBUS, self.display_manager_login())
        self.assert_done()


class FailureTests(RestoreCase):
    def converted_and_asked(self) -> tuple[dict, dict]:
        self.ibus_person()
        self.login()
        self.dconf_values(user={**self.user_dconf(), "/org/cinnamon/enabled-applets": "['now']"})
        self.ask_for_mints_look()
        return tree(self.home / ".config"), self.user_dconf()

    def test_three_tries(self) -> None:
        self.converted_and_asked()
        self.environ["FAKE_FAIL_IN"] = "load"
        for tries in ("1", "2"):
            self.display_manager_login()
            self.assertEqual(tries, self.request_words()[2])
            self.assertEqual(1, len(self.lines(f"(try {tries} of 3)")))
            # The input method is back already; the look follows with a later try.
            self.assertEqual("own\n", self.word())
        self.display_manager_login()
        self.assertFalse(self.request.exists())
        self.assertEqual(1, len(self.lines("gave up", "Linux Mint", "3 tries")))
        self.assertFalse((self.home / MINT_LOOK).exists())
        self.assertEqual("['now']", self.user_dconf()["/org/cinnamon/enabled-applets"])
        self.assertEqual(["before-caramos", "before-mint-look"],
                         sorted(name for name in os.listdir(self.copies) if name.count(".") == 0))
        # Asked again, with the cause gone, it works.
        del self.environ["FAKE_FAIL_IN"]
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done()
        self.assertEqual(SHIPPED["/org/cinnamon/enabled-applets"], self.user_dconf()["/org/cinnamon/enabled-applets"])

    def test_a_killed_try_counts(self) -> None:
        self.converted_and_asked()
        self.environ |= {"FAKE_KILL_IN": "load", "FAKE_KILL_AT": "1"}
        for tries in ("1", "2", "3"):
            subprocess.run([str(self.root / "usr/lib/caramos/user-steps"), "cinnamon"], env=self.environ, timeout=60)
            self.assertEqual(tries, self.request_words()[2])
        del self.environ["FAKE_KILL_IN"]
        config = tree(self.home / ".config")
        self.display_manager_login()
        self.assertFalse(self.request.exists())
        self.assertEqual(1, len(self.lines("gave up", "3 tries")))
        self.assertEqual(config, tree(self.home / ".config"))

    def test_uncounted_try_does_not_start(self) -> None:
        before = self.converted_and_asked()

        def write_request(*_: object) -> None:
            raise OSError(errno.ENOSPC, "No space left on device")

        with mock.patch.object(restore_module, "write_request", write_request):
            self.login()
        self.assertEqual("0", self.request_words()[2])
        self.assertEqual(before, (tree(self.home / ".config"), self.user_dconf()))
        self.assertFalse(self.now.exists())

    def test_no_time_left(self) -> None:
        before = self.converted_and_asked()
        with mock.patch.object(main_module, "START_STEPS_UNTIL", 0.0):
            self.login()
        self.assertEqual("0", self.request_words()[2], "through no fault of its own")
        self.assertEqual(before, (tree(self.home / ".config"), self.user_dconf()))
        self.assertEqual(1, len(self.lines("no time left", "Linux Mint")))
        # The time ends in the middle of a run.
        real = restore_module.restore

        def late(*args: object, **options: object) -> None:
            real(*args, **{**options, "deadline": 0.0})

        with mock.patch.object(restore_module, "FIRST_UNTIL", 0.0), mock.patch.object(restore_module, "restore", late):
            main_module.main(["restore-input-method"], root=self.root, environ=self.environ)
            self.login()
        self.assertEqual("1", self.request_words()[2])
        self.assertEqual(before, (tree(self.home / ".config"), self.user_dconf()))
        self.assertEqual(2, len(self.lines("the rest follows at the next login")))
        self.login()
        self.assert_done()

    def test_home_that_cannot_lock(self) -> None:
        before = self.converted_and_asked()
        with mock.patch.object(main_module.fcntl, "flock", side_effect=OSError(errno.ENOLCK, "no locks")):
            self.assertEqual(0, main_module.main(["restore-input-method"], root=self.root, environ=self.environ))
            self.login()
        self.assertEqual("1", self.request_words()[2])
        self.assertEqual(before, (tree(self.home / ".config"), self.user_dconf()))
        self.assertFalse(self.now.exists())

    def test_places_that_cannot_be_changed(self) -> None:
        # What cannot be finished does not begin.
        self.converted_and_asked()
        for name in (".config/cinnamon", ".config/xfce4/xfconf/xfce-perchannel-xml", ".config/fcitx5/conf",
                     ".config/autostart", ".config/caramos/look"):
            with self.subTest(name=name):
                folder = self.home / name
                folder.mkdir(parents=True, exist_ok=True)
                if name.endswith(("conf", "look")):
                    self.home_file(name + "/x.conf", "")
                if name == ".config/cinnamon":
                    self.home_file(name + "/spices/a/0.json", "")
                folder.chmod(0o500)
                before = tree(self.home / ".config"), self.user_dconf()
                try:
                    self.display_manager_login()
                    self.assertEqual("1", self.request_words()[2], self.log_lines()[-5:])
                    self.assertEqual(before, (tree(self.home / ".config"), self.user_dconf()))
                    self.assertFalse(self.now.exists())
                finally:
                    folder.chmod(0o700)
                    self.ask_for_mints_look()

    def test_a_home_of_somebody_else_is_left_alone(self) -> None:
        before = self.converted_and_asked()
        with mock.patch.object(main_module.os, "getuid", return_value=UID + 1):
            main_module.main(["restore-input-method"], root=self.root, environ=self.environ)
            self.login()
        self.assertEqual(before, (tree(self.home / ".config"), self.user_dconf()))
        self.assertFalse(self.now.exists())

    def test_settings_outside_the_home_stay(self) -> None:
        self.converted_and_asked()
        outside = self.tmp / "outside"
        shutil.move(self.home / ".config", outside)
        (self.home / ".config").symlink_to(outside)
        before = tree(outside), self.user_dconf()
        self.display_manager_login()
        self.assertEqual(before, (tree(outside), self.user_dconf()))

    def test_damaged_dump_changes_no_value(self) -> None:
        # The values are loaded before the ones that are not Mint's go.
        self.converted_and_asked()
        values = self.user_dconf()
        with open(self.saved / "dconf.ini", "a", encoding="utf-8") as stream:
            stream.write("\n[org/x]\nkey=invalid\n")
        self.display_manager_login()
        self.assertEqual(values, self.user_dconf())
        self.assertEqual("1", self.request_words()[2])

    def test_mints_values_that_cannot_be_told(self) -> None:
        self.converted_and_asked()
        spices = self.home_file(".config/cinnamon/spices/Cinnamenu@json/0.json", "{}")
        values = self.user_dconf()
        # A key that the person never changed, so that Mint's value is needed.
        dump = self.saved / "dconf.ini"
        dump.write_text(dump.read_text(encoding="utf-8").replace("gtk-theme='Mint-Y'\n", ""), encoding="utf-8")
        self.program(self.root / COMPILER, "#!/bin/sh\nexit 1\n")
        self.display_manager_login()
        self.assertEqual("1", self.request_words()[2])
        self.assertEqual(values, self.user_dconf())
        self.assertTrue(spices.exists())

    def test_set_between_two_tries(self) -> None:
        # The first try stopped halfway, the person went on working, and the second try would write over that.
        self.converted_and_asked()
        self.environ["FAKE_FAIL_IN"] = "load"
        self.display_manager_login()
        del self.environ["FAKE_FAIL_IN"]
        first = tree(self.now)
        ident = self.request_words()[1]
        self.home_file(".config/cinnamon/spices/Cinnamenu@json/0.json", '{"pinned": ["chosen"]}')
        self.display_manager_login()
        self.assert_done()
        self.assertEqual(first, tree(self.now))
        extra = self.copies / f"before-mint-look.{ident}"
        self.assertEqual('{"pinned": ["chosen"]}', (extra / "spices/Cinnamenu@json/0.json").read_text(encoding="utf-8"))


    def test_set_between_two_tries_without_a_first_run(self) -> None:
        self.converted_and_asked()
        self.environ["FAKE_FAIL_IN"] = "load"
        self.display_manager_login()
        del self.environ["FAKE_FAIL_IN"]
        first = tree(self.now)
        ident = self.request_words()[1]
        self.dconf_values(user={**self.user_dconf(), "/org/cinnamon/enabled-applets": "['chosen']"})
        self.login()
        self.assert_done()
        self.assertEqual(first, tree(self.now))
        extra = self.parsed_dump(self.copies / f"before-mint-look.{ident}" / "dconf.ini")
        self.assertEqual("['chosen']", extra["/org/cinnamon/enabled-applets"])


class UnfinishedConversionTests(RestoreCase):
    """The first login after the conversion of the computer was cut, and the person asks for Mint's look."""

    DONE = f"cinnamon 3\nxfce 4\naccounts {ID}\n"

    def cut_and_asked(self) -> None:
        self.environ["FAKE_FAIL_IN"] = "reset"
        self.display_manager_login()
        del self.environ["FAKE_FAIL_IN"]
        self.assertEqual(f"convert {ID} 1\n", self.stamp())
        self.assertTrue(self.saved.exists())
        self.ask_for_mints_look()

    def test_not_converted_after_the_restore(self) -> None:
        for person, word, typed in ((self.ibus_person, "own", "ibus"), (self.mint_account, "caramos", "fcitx")):
            with self.subTest(person=person.__name__):
                self.fresh_home()
                person()
                before, values = contents(self.home, *self.LEFT), self.user_dconf()
                self.cut_and_asked()
                self.assertEqual(typed, self.types_with())
                self.assert_done(word)
                self.assertEqual((self.DONE, values), (self.stamp(), self.user_dconf()))
                self.assertEqual([], self.lines("user-steps: converted"))
                for _ in range(2):
                    self.runs.unlink(missing_ok=True)
                    self.assertEqual(typed, self.types_with())
                    self.assertFalse(self.runs.exists())
                    self.login()
                    self.assert_done(word)
                    self.assertEqual((self.DONE, values), (self.stamp(), self.user_dconf()))
                if word == "own":
                    self.assertEqual(before, contents(self.home, *self.LEFT,
                                                      *(".config/autostart/" + name for name in ENTRIES)))

    def test_old_input_method_is_gone(self) -> None:
        # No conversion follows that would give the account Lotus, and ~/.profile still names IBus.
        self.ibus_person()
        self.cut_and_asked()
        (self.root / "usr/bin/ibus-daemon").unlink()
        self.environ["INSTALLED"] = "fcitx5"
        for _ in range(2):
            self.assertEqual(CARAMOS, self.display_manager_login())
            self.assert_done("caramos")
            self.assert_lotus()
            self.assertEqual("fcitx", self.types_with())

    def test_waits_while_the_request_does(self) -> None:
        self.ibus_person()
        self.cut_and_asked()
        self.environ["FAKE_FAIL_IN"] = "load"
        for tries in ("1", "2"):
            self.assertEqual("ibus", self.types_with())
            self.assertEqual((tries, f"convert {ID} 1\n"), (self.request_words()[2], self.stamp()))
        # Given up: the conversion ends what it began, and the account is not left between two desktops.
        self.assertEqual("fcitx", self.types_with())
        self.assertFalse(self.request.exists())
        self.assertEqual(self.DONE, self.stamp())
        self.assertEqual(1, len(self.lines("user-steps: converted")))
        del self.environ["FAKE_FAIL_IN"]
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done()

    def test_the_stamp_comes_before_the_end_of_the_request(self) -> None:
        self.ibus_person()
        self.cut_and_asked()
        full = OSError(errno.ENOSPC, "No space left on device")
        with mock.patch.object(main_module, "write_stamp", side_effect=full):
            self.login()
        self.assertEqual(("1", f"convert {ID} 1\n"), (self.request_words()[2], self.stamp()))
        with mock.patch.object(restore_module, "remove_request", side_effect=OSError(errno.EIO, "no")):
            self.login()
        self.assertEqual(self.DONE, self.stamp())
        self.login()
        self.assert_done()
        self.assertEqual([], self.lines("user-steps: converted"))

    def test_an_account_with_a_look_gets_every_step_since(self) -> None:
        # As one whose conversion is given up: the settings are those of an earlier CaramOS.
        self.ibus_person()
        self.home_file(".config/caramos/look/active.json", '{"modules": {"taskbar": {}}}')
        self.dconf_values(user={**self.user_dconf(), "/org/cinnamon/enabled-extensions": "['caramos-look@caramos']"})
        with mock.patch.object(input_method, "take_over", side_effect=OSError(errno.EIO, "no")):
            self.login()
        self.assertEqual(f"convert {ID} 1\n", self.stamp())
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done()
        self.assertEqual(["0003-all-fix.py"], self.ran())
        self.assertEqual(f"cinnamon 3\nxfce 0\naccounts {ID}\n", self.stamp())

    def test_another_conversion_is_not_ended(self) -> None:
        # The system was installed and converted anew since the copy was made.
        self.ibus_person()
        self.cut_and_asked()
        self.write_accounts(system="converted", listed={str(UID): {"user": USER, "mode": "converted"}}, ident=OTHER_ID)
        self.display_manager_login()
        self.assertEqual(self.DONE.replace(ID, OTHER_ID), self.stamp())
        self.assertEqual(OTHER_ID, self.info()["id"])


class LooksTests(RestoreCase):
    """What CaramOS Looks put into the home, so that nothing of it shows on Mint's desktop."""

    CONF = ".config/caramos/look/"
    APPLETS = ".local/share/cinnamon/applets/"
    MARK = "/* caramos-look-preview */"

    def looks_person(self) -> dict[str, str]:
        """After the conversion the person picked a look. Returns what Looks wrote."""
        written = {
            self.CONF + "active.json": '{"preset": "win", "modules": {}}',
            self.CONF + "pending": "x",
            self.CONF + "cinnamon.css": "x",
            self.CONF + "build/a/b.css": "x",
            self.CONF + "auto-dark.next": "1",
            self.APPLETS + "grouped-window-list@cinnamon.org/appGroup.js": "if (this.caramosTile) {}\n",
            self.APPLETS + "calendar@cinnamon.org/applet.js": "// CaramOS Looks: larger\n",
            self.APPLETS + "caramos-today@caramos/metadata.json": '{"uuid": "caramos-today@caramos"}',
            self.APPLETS + "Cinnamenu@json/5.8/settings-schema.json": '{"caramos-launcher": 1}',
            ".config/gtk-3.0/gtk.css": self.MARK + "\npanel {}\n",
            ".config/gtk-4.0/gtk.css": self.MARK + "\nwindow {}\n",
            ".config/menus/applications-merged/caramos-looks-order.menu": "<Menu/>",
            ".config/systemd/user/caramos-look-auto-dark.service": "[Service]\n",
            ".config/systemd/user/caramos-look-auto-dark.timer": "[Timer]\n",
        }
        for name, text in written.items():
            self.home_file(name, text)
        wants = self.home / ".config/systemd/user/timers.target.wants"
        wants.mkdir()
        (wants / "caramos-look-auto-dark.timer").symlink_to("../caramos-look-auto-dark.timer")
        return written

    def test_looks_files_go_into_the_copy(self) -> None:
        self.ibus_person()
        self.login()
        stay = {
            self.CONF + "system": "x",
            self.CONF + "motion.json": "{}",
            self.CONF + "motion-machine": "i915 4 32\n",
            self.APPLETS + "weather@mockturtl/applet.js": "// the person's own\n",
            self.APPLETS + "notifications@cinnamon.org/applet.js": "// the person's own copy\n",
            ".config/gtk-3.0/settings.ini": "[Settings]\n",
            ".config/systemd/user/backup.timer": "[Timer]\n",
        }
        for name, text in stay.items():
            self.home_file(name, text)
        written = self.looks_person()
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done()
        kept = self.now / "look"
        for name, text in written.items():
            with self.subTest(name=name):
                self.assertFalse(os.path.lexists(self.home / name))
                self.assertEqual(text, (kept / name).read_text(encoding="utf-8"))
        self.assertTrue((kept / ".config/systemd/user/timers.target.wants/caramos-look-auto-dark.timer").is_symlink())
        self.assertFalse(os.path.lexists(
            self.home / ".config/systemd/user/timers.target.wants/caramos-look-auto-dark.timer"))
        for folder in ("grouped-window-list@cinnamon.org", "Cinnamenu@json", "calendar@cinnamon.org"):
            self.assertFalse(os.path.lexists(self.home / self.APPLETS / folder), "an empty folder shadows Mint's applet")
        for name, text in stay.items():
            with self.subTest(name=name):
                self.assertEqual(text, (self.home / name).read_text(encoding="utf-8"))

    def test_the_places_hold_all_that_a_restore_changes(self) -> None:
        """places(): what the rehearsal of caramos-convert allows the way back to write in."""
        def paths() -> dict[Path, tuple]:
            return {path: (state.st_ino, state.st_mtime_ns) for path in self.home.rglob("*")
                    if path.is_symlink() or not path.is_dir() for state in [path.lstat()]}

        self.ibus_person()
        self.home_file(".config/fcitx5/conf/unikey.conf", "InputMethod=VNI\n")
        self.home_file("Documents/thesis.odt", "years")
        self.home_file(".config/gtk-4.0/settings.ini", "[Settings]\n")
        self.login()
        written = self.looks_person()
        self.ask_for_mints_look()
        places, before = restore_module.places(self.session()), paths()
        self.display_manager_login()
        self.assert_done()
        after = paths()
        changed = {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}
        self.assertLessEqual({self.home / name for name in (*written, ".config/fcitx5/conf/unikey.conf")}, changed)
        for path in changed:
            self.assertTrue(any(path == place or path.is_relative_to(place) for place in places), path)
        for name in ("Documents/thesis.odt", ".config/gtk-4.0/settings.ini", ".config", ".config/systemd/user"):
            self.assertFalse(any((self.home / name).is_relative_to(place) for place in places), name)

    def test_a_gtk_css_of_the_person_stays(self) -> None:
        self.ibus_person()
        self.home_file(".config/gtk-3.0/gtk.css", "* { color: red }\n")
        self.login()
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done()
        self.assertEqual("* { color: red }\n", (self.home / ".config/gtk-3.0/gtk.css").read_text(encoding="utf-8"))

    def test_a_name_that_is_taken(self) -> None:
        # The first try moved the look and stopped, and the person picked another one.
        self.ibus_person()
        self.login()
        self.looks_person()
        self.ask_for_mints_look()
        self.environ["FAKE_FAIL_IN"] = "load"
        self.display_manager_login()
        self.home_file(self.CONF + "active.json", "the second")
        self.home_file(self.APPLETS + "grouped-window-list@cinnamon.org/appGroup.js", "caramosTile 2")
        del self.environ["FAKE_FAIL_IN"]
        self.display_manager_login()
        self.assert_done()
        kept = self.now / "look"
        self.assertEqual('{"preset": "win", "modules": {}}', (kept / self.CONF / "active.json").read_text(encoding="utf-8"))
        self.assertEqual("the second", (kept / self.CONF / "active.json.1").read_text(encoding="utf-8"))
        self.assertEqual("caramosTile 2", (kept / self.APPLETS / "grouped-window-list@cinnamon.org.1/appGroup.js")
                         .read_text(encoding="utf-8"))
        self.assertFalse(os.path.lexists(self.home / self.CONF / "active.json"))

    def test_a_look_that_was_there_before_the_conversion_stays(self) -> None:
        # A home of an earlier CaramOS that went through Mint: the settings in the copy show this look and need its files.
        for desktop in ("cinnamon", "xfce"):
            with self.subTest(desktop=desktop):
                self.fresh_home()
                self.ibus_person()
                self.home_file(self.CONF + "active.json", '{"modules": {"taskbar": {}}}')
                if desktop == "xfce":
                    self.home_file(CHANNELS + "xsettings.xml", '<channel name="xsettings" version="1.0"><property name='
                                   '"Net" type="empty"><property name="ThemeName" type="string" value="caramos-look-a"/>'
                                   '</property></channel>\n')
                else:
                    self.dconf_values(user={**self.user_dconf(),
                                            "/org/cinnamon/enabled-extensions": "['caramos-look@caramos']"})
                self.home_file(self.APPLETS + "grouped-window-list@cinnamon.org/appGroup.js", "caramosTile")
                values = self.user_dconf()
                self.environ["XDG_CURRENT_DESKTOP"] = {"cinnamon": "X-Cinnamon", "xfce": "XFCE"}[desktop]
                self.login(desktop)
                self.environ["XDG_CURRENT_DESKTOP"] = {"cinnamon": "X-Cinnamon", "xfce": "XFCE"}[desktop]
                self.ask_for_mints_look()
                self.display_manager_login()
                self.assert_done()
                self.assertEqual(values, self.user_dconf())
                self.assertTrue((self.home / self.CONF / "active.json").exists())
                self.assertTrue((self.home / self.APPLETS / "grouped-window-list@cinnamon.org/appGroup.js").exists())

    def test_looks_still_marks_its_files(self) -> None:
        # What restore.py goes by, in the code of Looks itself.
        looks = OTA / "usr/share/caramos-ota/customize"
        apply = (looks / "apply.py").read_text(encoding="utf-8")
        self.assertIn(f'MARK = "{self.MARK}"', apply)
        self.assertEqual(restore_module.GTK_MARK.decode("ascii"), self.MARK)
        self.assertIn('MENU_ORDER = HOME / ".config/menus/applications-merged/caramos-looks-order.menu"',
                      (looks / "xfce.py").read_text(encoding="utf-8"))
        self.assertIn('UNITS = pathlib.Path.home() / ".config/systemd/user"',
                      (looks / "autodark.py").read_text(encoding="utf-8"))
        for name in ("GWL_USER", "CMENU_USER", "CC_USER", "TODAY_USER", "CAL_USER", "NOTIF_USER"):
            self.assertRegex(apply, rf'(?m)^{name} = HOME / "\.local/share/cinnamon/applets/')


class XfceTests(RestoreCase):
    def config_dirs(self, home: Path, *shell: str, session: str = "xfce") -> str:
        snippet = self.root / XFCE_SNIPPET
        result = subprocess.run([*shell, "-c", f". {shlex.quote(str(snippet))}; printf %s \"$XDG_CONFIG_DIRS\""],
                                env={"PATH": "/usr/bin:/bin", "HOME": str(home), "DESKTOP_SESSION": session,
                                     "XDG_CONFIG_DIRS": "/etc/xdg/xdg-xubuntu:/etc/xdg"},
                                capture_output=True, text=True, timeout=60)
        self.assertEqual((0, ""), (result.returncode, result.stderr))
        return result.stdout.replace(str(self.root), "")

    def test_xfce_defaults_off_for_this_account_only(self) -> None:
        self.mint_account()
        self.login("xfce")
        other = self.tmp / "other"
        shutil.copytree(self.home, other, symlinks=True)
        mints = "/etc/xdg/xdg-xubuntu:/etc/xdg"
        ours = "/usr/share/caramos/xfce:" + mints
        for shell in SHELLS:
            self.assertEqual(ours, self.config_dirs(self.home, *shell))
        self.ask_for_mints_look()
        for shell in SHELLS:
            # The very login that gives the look back: this snippet comes long before the runner.
            self.assertEqual(mints, self.config_dirs(self.home, *shell))
        self.environ["XDG_CURRENT_DESKTOP"] = "XFCE"
        self.display_manager_login()
        self.assert_done("caramos")
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.assertEqual(mints, self.config_dirs(self.home, *shell))
                self.assertEqual(ours, self.config_dirs(other, *shell))
                self.assertEqual(ours, self.config_dirs(self.tmp / "nobody", *shell))

    def test_whisker_favourites_and_launchers(self) -> None:
        # TC-CONV-14 on Xfce.
        self.mint_account()
        before = tree(self.home / ".config/xfce4/panel")
        channels = {name: (self.home / CHANNELS / f"{name}.xml").read_bytes()
                    for name in ("xfce4-panel", "xsettings", "displays")}
        self.login("xfce")
        self.home_file(".config/xfce4/panel/docklike-2.rc", "pinned=a\n")
        self.home_file(CHANNELS + "displays.xml", "<channel name='now'/>\n")
        self.home_file(CHANNELS + "xfce4-keyboard-shortcuts.xml", "<channel/>\n")
        self.environ["XDG_CURRENT_DESKTOP"] = "XFCE"
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done("caramos")
        self.assertEqual({name: (kind, content) for name, (kind, _, content) in before.items()},
                         contents(self.home / ".config/xfce4/panel"))
        self.assertEqual(channels, {path.stem: path.read_bytes() for path in (self.home / CHANNELS).iterdir()})

    def test_what_comes_back_has_the_rights_of_a_file_the_person_makes(self) -> None:
        # Task 10b-3: the launchers came back 0600 where they had been 0664. The copy keeps no rights (it is the
        # person's alone), so what comes back gets those of a new file of the person: their umask, as Xfce gave them.
        self.mint_account()
        self.login("xfce")
        self.environ["XDG_CURRENT_DESKTOP"] = "XFCE"
        self.ask_for_mints_look()
        before = os.umask(0o002)
        self.addCleanup(os.umask, before)
        self.display_manager_login()
        self.assert_done("caramos")
        for folder in (self.home / ".config/xfce4/panel", self.home / CHANNELS):
            rights = {name: (kind, mode) for name, (kind, mode, _) in tree(folder).items()
                      if name != "." and not stat.S_ISLNK(kind)}   # a link has no rights of its own
            self.assertTrue(rights)
            for name, (kind, mode) in rights.items():
                with self.subTest(folder=folder.name, name=name):
                    self.assertEqual(0o775 if stat.S_ISDIR(kind) else 0o664, mode)

    def test_running_xfconfd_is_stopped_first(self) -> None:
        # One of the session before keeps its values in memory and would go on giving them.
        self.mint_account()
        self.login("xfce")
        self.home_file(CHANNELS + "xsettings.xml", "<channel name='now'/>\n")
        self.environ["XDG_CURRENT_DESKTOP"] = "XFCE"
        seen = self.tmp / "seen"
        for stubborn in (False, True):
            with self.subTest(stubborn=stubborn):
                ignore = "trap '' TERM; " if stubborn else ""
                code = f"{ignore}echo ready; while :; do sleep 0.05; done"
                daemon = subprocess.Popen(["sh", "-c", code], stdout=subprocess.PIPE, text=True)
                try:
                    self.assertEqual("ready\n", daemon.stdout.readline())
                    self.program(self.bin / "gdbus", f"""#!/bin/sh
[ "$*" = "call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus --method \
org.freedesktop.DBus.GetConnectionUnixProcessID org.xfce.Xfconf" ] || exit 1
cat {shlex.quote(str(self.home / CHANNELS / "xsettings.xml"))} >{shlex.quote(str(seen))}
echo "(uint32 {daemon.pid},)"
""")
                    self.ask_for_mints_look()
                    with mock.patch.object(restore_module, "XFCONFD_WAIT", 0.5):
                        self.login("xfce")
                    self.assert_done("caramos")
                    self.assertEqual(-signal.SIGKILL if stubborn else -signal.SIGTERM, daemon.wait(timeout=10))
                    if not stubborn:
                        self.assertEqual("<channel name='now'/>\n", seen.read_text(encoding="utf-8"))
                    self.assertEqual("<channel name='xsettings'/>\n",
                                     (self.home / CHANNELS / "xsettings.xml").read_text(encoding="utf-8"))
                finally:
                    daemon.stdout.close()
                    if daemon.poll() is None:
                        daemon.kill()
                    daemon.wait()


class InputMethodTests(RestoreCase):
    def test_ibus_person_gets_ibus_back(self) -> None:
        self.ibus_person()
        first_day = self.first_day()
        self.assertEqual(FROM_PROFILE, first_day[0])
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.fresh_home()
                self.ibus_person()
                before = contents(self.home, *self.LEFT)
                self.assertEqual(CARAMOS, self.display_manager_login(shell))
                self.assert_lotus()
                subprocess.run([str(self.root / LOGIN_PROGRAM)], env=self.environ, check=True, timeout=60)
                self.ask_for_mints_look()
                for number in ("the login that restores", "the next one"):
                    self.assertEqual(FROM_PROFILE, self.display_manager_login(shell), number)
                    self.assert_done()
                    self.assertEqual(first_day[1], self.daemons(), number)
                    # On Mint nothing of CaramOS's started, so its two entries are the only ones that are gone.
                    self.assertEqual({name: line for name, line in first_day[2].items() if name not in ENTRIES},
                                     self.login_entries())
                # The login program made the folder of systemd's environment; its file is gone.
                self.assertEqual([], os.listdir(self.home / ".config/environment.d"))
                self.assertEqual(before, contents(self.home, *self.LEFT, ".config/environment.d",
                                                  *(".config/autostart/" + name for name in ENTRIES)))

    def test_fcitx5_unikey_person_gets_unikey_back(self) -> None:
        # The settings window of Fcitx writes `config`; who never opened it has none.
        config = {".config/fcitx5/config": "[Hotkey/TriggerKeys]\n0=Control+space\n"}
        profile = {".config/fcitx5/profile": fcitx5_profile("keyboard-us", "unikey", default="unikey")}
        for files in (profile, config | profile, {}):
            with self.subTest(files=list(files)):
                self.fresh_home()
                self.fcitx5_unikey_back(files)

    def fcitx5_unikey_back(self, files: dict[str, str]) -> None:
        self.mint_account()
        for name, text in files.items():
            self.home_file(name, text)
        self.home_file(".xinputrc", XINPUTRC.format("fcitx5"))
        self.home_file(".config/fcitx5/conf/unikey.conf", "InputMethod=VNI\n")
        first_day = self.first_day()
        before = contents(self.home, *self.LEFT)
        self.display_manager_login()
        self.assert_lotus()
        self.home_file(".config/fcitx5/conf/lotus.conf", "InputMethod=Telex\n")
        self.ask_for_mints_look()
        for number in ("the login that restores", "the next one"):
            self.assertEqual(first_day[0], self.display_manager_login(), number)
            self.assertEqual(first_day[1], self.daemons(), number)
            self.assert_done()
            # Fcitx's own entry is the one that starts, and it runs CaramOS's program, which would write Lotus and its
            # keys into the home. For this account it starts Fcitx as it is.
            entries = self.login_entries()
            self.assertEqual({name: line for name, line in first_day[2].items() if name != ENTRIES[0]}, entries)
            home = contents(self.home)
            Path(self.environ["DAEMONS"]).unlink(missing_ok=True)
            self.start_entry(entries[ENTRIES[1]])
            self.assertEqual(["fcitx5 -d --replace"], self.daemons())
            self.assertEqual(home, contents(self.home), number)
        hidden = ".config/autostart/" + ENTRIES[0]
        self.assertEqual(before, contents(self.home, *self.LEFT, hidden, ".config/autostart"))
        self.assertEqual([ENTRIES[0]], os.listdir(self.home / ".config/autostart"))

    def test_input_method_comes_before_im_config(self) -> None:
        # At this very login im-config reads ~/.xinputrc, before the runner's own turn. Nothing else names IBus here.
        self.ibus_person()
        self.home_file(".profile", MINTS_PROFILE)
        self.login()
        self.ask_for_mints_look()
        text = (self.root / SNIPPETS / "70im-config_launch").read_text(encoding="utf-8")
        seen = self.tmp / "seen"
        self.system_file(SNIPPETS + "70im-config_launch", f'cat "$HOME/.xinputrc" >{shlex.quote(str(seen))}\n{text}')
        self.runs.unlink(missing_ok=True)
        self.assertEqual(IBUS, self.display_manager_login())
        self.assertEqual(XINPUTRC.format("ibus"), seen.read_text(encoding="utf-8"))
        self.assertEqual(["restore-input-method", "cinnamon"], self.runs.read_text(encoding="utf-8").split())
        self.assertEqual(["ibus-daemon --daemonize --xim"], self.daemons())
        # One copy for both runs of this login.
        self.assertEqual(["before-caramos", "before-mint-look"], sorted(os.listdir(self.copies)))

    def test_login_program_does_not_run_again(self) -> None:
        self.ibus_person()
        self.restored()
        for _ in range(2):
            entries = self.login_entries()
            self.assertEqual({"ibus-daemon.desktop", "nextcloud.desktop"}, set(entries))
            hidden = (self.home / ".config/autostart" / ENTRIES[0]).read_bytes()
            self.assertEqual(input_method.HIDDEN, hidden)
            self.display_manager_login()
        self.assertFalse(self.profile.exists())

    def test_systemds_environment(self) -> None:
        # CaramOS's login program copies this file from /etc/skel. One that the person changed is the person's.
        name = ".config/environment.d/90-fcitx5-lotus.conf"
        ours = (COMMON / "etc/skel" / name).read_text(encoding="utf-8")
        for text, stays in ((ours, False), (ours + "MINE=1\n", True)):
            with self.subTest(stays=stays):
                self.fresh_home()
                self.ibus_person()
                self.login()
                self.home_file(name, text)
                self.ask_for_mints_look()
                self.display_manager_login()
                self.assert_done()
                self.assertEqual(stays, (self.home / name).exists())

    def test_an_entry_of_the_person_stays(self) -> None:
        own = "[Desktop Entry]\nExec=my-own-program\n"
        self.ibus_person()
        self.login()
        for name in ENTRIES:
            self.home_file(".config/autostart/" + name, own)
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done()
        for name in ENTRIES:
            self.assertEqual(own, (self.home / ".config/autostart" / name).read_text(encoding="utf-8"))

    def test_fcitx5_was_hidden_for_another_reason(self) -> None:
        # `keep_own` hides both entries. Who goes back to Fcitx 5 needs its own one.
        self.mint_account()
        self.home_file(".xinputrc", XINPUTRC.format("fcitx5"))
        self.home_file(".config/fcitx5/profile", fcitx5_profile("keyboard-us", "unikey"))
        self.login()
        for name in ENTRIES:
            self.program(self.home / ".config/autostart" / name, input_method.HIDDEN.decode("utf-8"))
        self.ask_for_mints_look()
        self.display_manager_login()
        self.assert_done()
        self.assertEqual([ENTRIES[0]], os.listdir(self.home / ".config/autostart"))

    def test_other_languages_kept_theirs_all_along(self) -> None:
        self.ibus_person("libpinyin")
        before = contents(self.home, *self.LEFT)
        self.assertEqual(FROM_PROFILE, self.first_day()[0])
        self.display_manager_login()
        self.assert_own()
        self.ask_for_mints_look()
        self.assertEqual(FROM_PROFILE, self.display_manager_login())
        self.assert_done()
        self.assert_own()
        self.assertEqual(before, contents(self.home, *self.LEFT, *(".config/autostart/" + name for name in ENTRIES)))

    def test_ibus_by_itself_comes_back(self) -> None:
        # im-config took IBus without being told, and does so again.
        self.bamboo_by_itself()
        self.home_file(".profile", MINTS_PROFILE)
        first_day = self.first_day()
        self.assertEqual(IBUS, first_day[0])
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.ask_for_mints_look()
        for _ in range(2):
            self.assertEqual(IBUS, self.display_manager_login())
            self.assertEqual(first_day[1], self.daemons())
            self.assert_done()
            self.assertEqual({}, self.login_entries())
            self.assertFalse(os.path.lexists(self.home / ".xinputrc"))

    def test_no_input_method_on_mint_keeps_lotus(self) -> None:
        # Linux Mint Cinnamon has IBus, with keyboard layouts and nothing that types Vietnamese; Xfce has no IBus. There
        # im-config would start CaramOS's Fcitx 5 by itself with the word `own`, with an empty profile.
        layouts = {ENGINES: "['xkb:us::eng', 'xkb:vn::vie']", SOURCES: "[('xkb', 'us'), ('ibus', 'xkb:fr::fra')]"}
        for edition, installed, more in (("cinnamon, as installed", "ibus fcitx5", {}),
                                         ("cinnamon, with layouts", "ibus fcitx5", layouts), ("xfce", "fcitx5", {})):
            with self.subTest(edition=edition):
                self.fresh_home()
                self.environ["INSTALLED"] = installed
                if "ibus" not in installed:
                    (self.root / "usr/bin/ibus-daemon").unlink()
                self.mint_account()
                self.dconf_values(user={**self.user_dconf(), **more})
                values = self.user_dconf()
                self.display_manager_login()
                self.assertEqual("none", self.info()["input_method"])
                self.ask_for_mints_look()
                for _ in range(2):
                    self.assertEqual(CARAMOS, self.display_manager_login())
                    self.assert_lotus()
                    self.assertEqual("fcitx", self.types_with())
                self.assert_done("caramos")
                self.assertEqual(values, self.user_dconf())

    def test_ibus_filled_its_list_by_itself(self) -> None:
        # Another account of the computer installed ibus-bamboo. IBus then writes it into the list of every account at the
        # first start (seen on Mint 22.3, 24/12), and Cinnamon, which switches by its own list, never reaches it.
        self.mint_account()
        engines = "['xkb:us::eng', 'Bamboo', 'Bamboo::Candy', 'Bamboo::Us', 'Bamboo::Flag']"
        self.dconf_values(user={**self.user_dconf(), ENGINES: engines, SOURCES: "[('xkb', 'us')]"})
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assertEqual("none", self.info()["input_method"])
        self.ask_for_mints_look()
        for _ in range(2):
            self.assertEqual(CARAMOS, self.display_manager_login())
            self.assert_lotus()
        self.assert_done("caramos")

    def test_a_chinese_engine_beside_cinnamons_list_stays_ibus(self) -> None:
        # The conversion leaves such an account its IBus, and so does the way back.
        self.mint_account()
        self.dconf_values(user={**self.user_dconf(), ENGINES: "['xkb:us::eng', 'libpinyin']", SOURCES: "[('xkb', 'us')]"})
        self.assertEqual(IBUS, self.display_manager_login())
        self.ask_for_mints_look()
        self.assertEqual(IBUS, self.display_manager_login())
        self.assert_done()

    def test_ibus_in_cinnamons_list_comes_back(self) -> None:
        self.mint_account()
        self.dconf_values(user={**self.user_dconf(), SOURCES: "[('xkb', 'us'), ('ibus', 'Unikey')]"})
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.ask_for_mints_look()
        self.assertEqual(IBUS, self.display_manager_login())
        self.assert_done()

    def test_ibus_by_itself_with_a_chinese_locale(self) -> None:
        # im-config has a rule for these: Fcitx 5, as soon as it is there. On Mint it was not.
        for lang, rule in (("zh_CN.UTF-8", True), ("zh_TW", True), ("ja_JP.UTF-8", False)):
            with self.subTest(lang=lang):
                self.fresh_home()
                self.bamboo_by_itself()
                self.environ["LANG"] = lang
                self.assertEqual(CARAMOS, self.display_manager_login())
                self.ask_for_mints_look()
                for _ in range(2):
                    self.assertEqual("ibus", self.types_with())
                    self.assertEqual(["ibus-daemon --daemonize --xim"], self.daemons())
                    self.assert_done()
                    self.assertEqual(rule, os.path.lexists(self.home / ".xinputrc"))

    def test_the_old_input_method_is_gone(self) -> None:
        # Fcitx 4 goes with the packages of Fcitx 5, and the person may have removed IBus since. Nothing could type then.
        for name, program in (("ibus", "ibus-daemon"), ("fcitx", "fcitx")):
            with self.subTest(name=name):
                self.fresh_home()
                self.mint_account()
                self.home_file(".xinputrc", XINPUTRC.format(name))
                self.home_file(".config/autostart/mine.desktop", f"[Desktop Entry]\nExec={program}\n")
                values = self.user_dconf()
                self.display_manager_login()
                (self.root / "usr/bin" / program).unlink(missing_ok=True)
                self.assert_lotus()
                self.ask_for_mints_look()
                self.assertEqual(CARAMOS, self.display_manager_login())
                self.assertFalse(self.request.exists())
                self.assertTrue((self.home / MINT_LOOK).exists())
                self.assertEqual(values, self.user_dconf())
                self.assert_lotus()
                self.assertEqual(2, len(self.lines("stays Lotus", "no longer installed")))
                self.assertEqual(CARAMOS, self.display_manager_login())

    def test_kept_all_along_and_gone_since(self) -> None:
        # The conversion left the account its Chinese IBus, with the word `own`, and the person removed IBus later.
        self.ibus_person("libpinyin")
        self.display_manager_login()
        self.assert_own()
        (self.root / "usr/bin/ibus-daemon").unlink()
        self.environ["INSTALLED"] = "fcitx5"
        said = self.ask(answer="c\n").stdout
        self.assertIn("nên bạn vẫn gõ bằng Lotus", said)
        for _ in range(2):
            self.assertEqual(CARAMOS, self.display_manager_login())
            self.assert_lotus()
            self.assertEqual("fcitx", self.types_with())

    def test_links_come_back_as_links(self) -> None:
        # Dotfiles kept in a folder of their own.
        self.ibus_person()
        shutil.move(self.home / ".xinputrc", self.home / "dotfiles-xinputrc")
        (self.home / ".xinputrc").symlink_to("dotfiles-xinputrc")
        self.home_file("dotfiles/fcitx5/profile", fcitx5_profile("keyboard-us", "unikey"))
        self.home_file("dotfiles/fcitx5/conf/unikey.conf", "x")
        (self.home / ".config/fcitx5").symlink_to("../dotfiles/fcitx5")
        entry = self.home / ".config/autostart/ibus-daemon.desktop"
        shutil.move(entry, self.home / "ibus.desktop")
        entry.symlink_to(self.home / "ibus.desktop")
        before = self.restored()
        self.assertEqual(before, contents(self.home, *self.LEFT, *(".config/autostart/" + name for name in ENTRIES)))
        self.assertTrue((self.home / ".config/fcitx5").is_symlink())
        self.assertEqual([], [name for name in tree(self.home) if "caramos-new" in name])

    def test_first_snippet_starts_nothing_without_a_request(self) -> None:
        self.ibus_person()
        self.login()
        for name in ("no request", "no runner"):
            with self.subTest(name=name):
                self.runs.unlink(missing_ok=True)
                if name == "no runner":
                    self.ask_for_mints_look()
                    (self.root / "usr/lib/caramos/user-steps").unlink()
                self.display_manager_login()
                self.assertFalse(self.runs.exists())

    def test_first_run_that_fails(self) -> None:
        # The login goes on, and the runner's own turn does everything.
        runner, real = self.root / "usr/lib/caramos/user-steps", self.tmp / "real-runner"
        shutil.copy2(runner, real)
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.fresh_home()
                self.ibus_person()
                self.login()
                self.ask_for_mints_look()
                now = self.user_dconf()
                self.program(runner, f'#!/bin/sh\n[ "$1" != restore-input-method ] || exit 3\n'
                                     f'exec {shlex.quote(str(real))} "$@"\n')
                self.display_manager_login(shell)
                self.assert_done()
                self.assertEqual(now, self.parsed_dump(self.now / "dconf.ini"))
                self.assertEqual(FROM_PROFILE, self.display_manager_login(shell))

    def test_a_failure_leaves_the_own_input_method(self) -> None:
        # It types another language: the word is `own` already, and Fcitx stays hidden whatever goes wrong.
        self.ibus_person("libpinyin")
        self.login()
        self.assert_own()
        self.ask_for_mints_look()
        with mock.patch.object(input_method, "_write_word", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            main_module.main(["restore-input-method"], root=self.root, environ=self.environ)
        self.assertEqual(1, len(self.lines("No space left")))
        self.assert_own()

    def test_first_run_does_nothing_else(self) -> None:
        # A step or a conversion does not fit into its 20 seconds.
        self.ibus_person()
        self.login()
        self.add_step(5)
        self.ask_for_mints_look()
        stamp, values = self.stamp(), self.user_dconf()
        self.assertEqual(0, main_module.main(["restore-input-method"], root=self.root, environ=self.environ))
        self.assertEqual((stamp, values, []), (self.stamp(), self.user_dconf(), self.ran()))
        self.assertEqual("own\n", self.word())

    def test_first_run_has_an_end(self) -> None:
        text = (COMMON / FIRST_SNIPPET).read_text(encoding="utf-8")
        self.assertIn("\n  timeout -k 5 20 /usr/lib/caramos/user-steps restore-input-method </dev/null || true\n", text)
        self.assertLess(restore_module.FIRST_UNTIL + 5, 20)


class SweepTests(RestoreCase):
    """The runner killed, and the disk full, at the writes of the login that gives Mint's look back: every fifth one here,
    every single one with CARAMOS_SWEEPS=all."""

    STEP = 1 if os.environ.get("CARAMOS_SWEEPS") == "all" else 5

    CALLS = test_user_steps_convert.SweepTests.CALLS
    WRITES = test_user_steps_convert.SweepTests.WRITES

    def setUp(self) -> None:
        super().setUp()
        for patch in (mock.patch("subprocess.run", self.answer), mock.patch("os.fsync", lambda descriptor: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def answer(self, args: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        code, out = 0, ""
        if args[0] == "gdbus":
            code = 1
        elif args[:2] == ["gsettings", "list-schemas"]:
            out = SCHEMAS
        elif args[:2] == ["gsettings", "list-recursively"]:
            out = "".join(line + "\n" for line in MINTS.splitlines() if line.startswith(args[2] + " "))
        elif args[:2] == ["dpkg-query", "-L"]:
            out = (self.tmp / "lists").read_text(encoding="utf-8")
        elif args[:2] == ["dconf", "read"]:
            out = self.user_dconf().get(args[2], "")
        elif args[:2] == ["dconf", "dump"]:
            out = "".join(f"[{path.rsplit('/', 1)[0].strip('/') or '/'}]\n{path.rsplit('/', 1)[1]}={value}\n"
                          for path, value in self.user_dconf().items())
        elif args[:2] == ["dconf", "load"]:
            file = self.tmp / "load.ini"
            file.write_text(str(kwargs["input"]), encoding="utf-8")
            self.dconf_values(user={**self.user_dconf(), **self.parsed_dump(file)})
        elif args[:2] == ["dconf", "reset"]:
            self.dconf_values(user={path: value for path, value in self.user_dconf().items()
                                    if path != args[-1] and not (args[2] == "-f" and path.startswith(args[3]))})
        return subprocess.CompletedProcess(args, code, out, "")

    def both_runs(self) -> None:
        for argument in ("restore-input-method", "cinnamon"):
            self.assertEqual(0, main_module.main([argument], root=self.root, environ=self.environ))

    def attempt(self, at: int, mode: str) -> bool:
        """One login in a child in which file call number `at` is the last (kill), or every writing one from it on
        fails (full). Whether the child got that far."""
        marker = self.tmp / "reached"
        marker.unlink(missing_ok=True)
        pid = os.fork()
        if pid == 0:
            try:
                self._patch(at, mode, marker)
                self.both_runs()
            finally:
                os._exit(0)
        os.waitpid(pid, 0)
        return marker.exists()

    def _patch(self, at: int, mode: str, marker: Path) -> None:
        count, active = [0], [False]
        real_open = os.open
        real_look = main_module._Run._give_back_mints_look

        def look(*args, **kwargs):
            active[0] = True
            try:
                return real_look(*args, **kwargs)
            finally:
                active[0] = False

        main_module._Run._give_back_mints_look = look
        for name in self.CALLS if mode == "kill" else self.WRITES:
            def wrapped(*args, _real=getattr(os, name), **kwargs):
                if active[0]:
                    count[0] += 1
                    if count[0] >= at:
                        os.close(real_open(marker, os.O_CREAT | os.O_WRONLY))
                        if mode == "kill":
                            os._exit(137)
                        raise OSError(errno.ENOSPC, "No space left on device")
                return _real(*args, **kwargs)
            setattr(os, name, wrapped)

    def test_cut_in_the_middle_runs_again(self) -> None:
        self.sweep("kill", 150)

    def test_disk_full_anywhere(self) -> None:
        self.sweep("full", 80)

    def sweep(self, mode: str, least: int) -> None:
        self.ibus_person()
        self.home_file(".config/fcitx5/profile", fcitx5_profile("keyboard-us", "unikey"))
        self.dconf_values(user={path: value for path, value in self.user_dconf().items() if "sounds" not in path})
        before = contents(self.home, *self.LEFT)
        values = {**self.user_dconf(), "/org/cinnamon/sounds/login-enabled": "true"}
        self.login()
        # What the person has now, a look of CaramOS Looks with it.
        now = {**self.user_dconf(), "/org/cinnamon/enabled-applets": "['now']", "/org/new": "1"}
        self.dconf_values(user=now)
        self.home_file(".config/cinnamon/spices/Cinnamenu@json/0.json", "now")
        self.home_file(CHANNELS + "xsettings.xml", "now")
        self.home_file(".config/caramos/look/active.json", "now")
        applet = ".local/share/cinnamon/applets/grouped-window-list@cinnamon.org"
        self.home_file(applet + "/appGroup.js", "caramosTile")
        ident = OTHER_ID
        self.request.write_text(f"{ID} {ident} 0\n", encoding="utf-8")
        config, state = contents(self.home / ".config"), self.state.read_bytes()
        pristine = self.tmp / "pristine"
        shutil.copytree(self.home, pristine, symlinks=True)
        at, unsaved, saved = 1 - self.STEP, 0, 0
        while True:
            at += self.STEP
            shutil.rmtree(self.home)
            shutil.copytree(pristine, self.home, symlinks=True)
            self.state.write_bytes(state)
            if not self.attempt(at, mode):
                break
            with self.subTest(at=at):
                if self.now.exists():
                    saved += 1
                else:
                    unsaved += 1
                    self.assertEqual((config, now), (contents(self.home / ".config"), self.user_dconf()))
                # In one of the two places at every moment.
                looks = [folder / name for folder in (self.home, self.now / "look")
                         for name in (".config/caramos/look/active.json", applet + "/appGroup.js")]
                self.assertEqual(2, sum(path.exists() for path in looks), looks)
                if mode == "full" and self.word() != "own\n":
                    # A session follows this login, and maybe no try that is better: Lotus has to start in it.
                    self.assertEqual(set(ENTRIES), set(ENTRIES) & set(self.login_entries()))
                if mode == "full":
                    self.assertEqual([], [name for name in tree(self.home) if "caramos-new" in name])
                self.both_runs()
                self.assert_done()
                self.assertEqual(values, self.user_dconf())
                self.assertEqual(before, contents(self.home, *self.LEFT, *(".config/autostart/" + n for n in ENTRIES)))
                self.assertEqual(now, self.parsed_dump(self.now / "dconf.ini"))
                self.assertEqual("now", (self.now / "spices/Cinnamenu@json/0.json").read_text(encoding="utf-8"))
                self.assertEqual("now", (self.now / "xfconf/xsettings.xml").read_text(encoding="utf-8"))
                self.assertEqual("now", (self.now / "look/.config/caramos/look/active.json").read_text(encoding="utf-8"))
                self.assertEqual(ident, json.loads((self.now / "info.json").read_text(encoding="utf-8"))["id"])
                self.assertEqual([], [name for name in tree(self.home) if "caramos-new" in name or name.endswith(".new")])
        self.assertGreater(at, least)
        self.assertTrue(saved and unsaved, (saved, unsaved))


class RealToolsTests(RestoreCase):
    session_run = test_user_steps_convert.RealToolsTests.session_run
    HELPER = test_user_steps_convert.RealToolsTests.HELPER + """
        from caramos_user_steps.restore import command
        def login(desktop):
            for argument in ("restore-input-method", desktop):
                assert main([argument], root=Path(sys.argv[2])) == 0
        """

    def setUp(self) -> None:
        super().setUp()
        self.environ["XDG_DATA_DIRS"] = "/usr/local/share:/usr/share"

    def test_saved_values_come_back(self) -> None:
        require_tools("dconf", "dbus-run-session")
        if not Path("/usr/libexec/dconf-service").exists():
            require_tools("dconf-service")
        (self.bin / "dconf").unlink()
        odd = {"/org/gnome/gedit/odd": r"'a\nb [x]=y # \'ư\''", "/org/gnome/gedit/size": "uint32 7",
               "/org/gnome/gedit/none": "@as []", "/org/lab/tuples": "[(1, 'a'), (2, 'b')]"}
        own = {path: value for path, value in {**SHIPPED, **OWN, **odd}.items()
               if path != "/org/cinnamon/desktop/interface/icon-theme"}
        values = self.tmp / "values.ini"
        values.write_text("".join(f"[{path.rsplit('/', 1)[0].strip('/') or '/'}]\n{path.rsplit('/', 1)[1]}={value}\n"
                                  for path, value in own.items()), encoding="utf-8")
        before, converted, saved, after, again = self.session_run(f"""
            dump = lambda: out("dconf", "dump", "/", env=user)
            out("dconf", "load", "/", stdin=open({str(values)!r}), env=user)
            before = dump()
            login("cinnamon")
            converted = dump()
            for key in ("/org/cinnamon/enabled-applets", "/org/new/key"):
                out("dconf", "write", key, "['now']", env=user)
            copies = Path(os.environ["HOME"], ".local/share/caramos")
            assert command(["--yes"], root=Path(sys.argv[2])) == 0
            login("cinnamon")
            after = dump()
            login("cinnamon")
            print(json.dumps([before, converted, (copies / "before-caramos/dconf.ini").read_text(), after, dump()]))
            """)
        self.assertEqual(before, saved)
        self.assertNotEqual(before, converted)
        self.assertEqual(after, again)
        for name, text in (("before", before), ("after", after)):
            (self.tmp / name).write_text(text, encoding="utf-8")
        # The dump of the first day, and of the keys that have a CaramOS default the one that the person never changed.
        self.assertEqual({**self.parsed_dump(self.tmp / "before"),
                          "/org/cinnamon/desktop/interface/icon-theme": "'Mint-Y-Sand'"},
                         self.parsed_dump(self.tmp / "after"))
        self.assertIn("['now']", (self.now / "dconf.ini").read_text(encoding="utf-8"))

    def test_untouched_key_shows_mints_default(self) -> None:
        require_tools("dconf", "gsettings", "dbus-run-session")
        compiler = Path("/", COMPILER)
        if not compiler.exists():
            require_tools("glib-compile-schemas")
        for name in ("dconf", "gsettings"):
            (self.bin / name).unlink()
        (self.root / COMPILER).unlink()
        (self.root / COMPILER).symlink_to(compiler)
        schemas = self.root / "usr/share/glib-2.0/schemas"
        for path in schemas.iterdir():
            path.unlink()
        (schemas / "org.caramos.test.gschema.xml").write_text("""<schemalist>
  <schema id="org.caramos.test" path="/org/caramos/test/">
    <key name="theme" type="s"><default>'upstream'</default></key>
    <key name="changed" type="s"><default>'upstream'</default></key>
    <key name="list" type="as"><default>[]</default></key>
    <key name="number" type="u"><default>1</default></key>
    <key name="desktop" type="s"><default>'upstream'</default></key>
    <key name="free" type="s"><default>'upstream'</default></key>
    <child name="below" schema="org.caramos.test.below"/>
  </schema>
  <schema id="org.caramos.test.below" path="/org/caramos/test/below/">
    <key name="deep" type="b"><default>true</default></key>
  </schema>
  <schema id="org.caramos.test.item"><key name="any" type="s"><default>''</default></key></schema>
</schemalist>
""", encoding="utf-8")
        (schemas / "10_mint.gschema.override").write_text(
            "[org.caramos.test]\ntheme='Mint-Y'\nnumber=5\nfree='Mint'\n[org.caramos.test:X-Cinnamon]\ndesktop='Mint'\n",
            encoding="utf-8")
        (schemas / "zz_caramos.gschema.override").write_text(
            "[org.caramos.test]\ntheme='CaramOS'\nchanged='CaramOS'\nlist=['CaramOS']\nnumber=9\n"
            "[org.caramos.test:X-Cinnamon]\ndesktop='CaramOS'\n[org.caramos.test.below]\ndeep=false\n", encoding="utf-8")
        subprocess.run([str(compiler), str(schemas)], check=True, timeout=60)
        # Cinnamon's name comes later in the login than the runner.
        del self.environ["XDG_CURRENT_DESKTOP"]
        self.environ["DESKTOP_SESSION"] = "cinnamon"
        shown, after = self.session_run("""
            keys = ("theme", "changed", "list", "number", "desktop", "free")
            get = lambda: [out("gsettings", "get", "org.caramos.test", key).strip() for key in keys]
            out("dconf", "write", "/org/caramos/test/changed", "'mine'", env=user)
            login("cinnamon")
            memory = dict(os.environ, GSETTINGS_BACKEND="memory", XDG_CURRENT_DESKTOP="X-Cinnamon")
            shown = [out("gsettings", "get", "org.caramos.test", key, env=memory).strip() for key in keys]
            assert command(["--yes"], root=Path(sys.argv[2])) == 0
            login("cinnamon")
            print(json.dumps([shown, out("dconf", "dump", "/", env=user)]))
            """, GSETTINGS_SCHEMA_DIR=str(schemas))
        self.assertEqual(["'CaramOS'", "'CaramOS'", "['CaramOS']", "uint32 9", "'CaramOS'", "'Mint'"], shown)
        (self.tmp / "after").write_text(after, encoding="utf-8")
        self.assertEqual({
            "/org/caramos/test/theme": "'Mint-Y'", "/org/caramos/test/changed": "'mine'",
            "/org/caramos/test/list": "@as []", "/org/caramos/test/number": "uint32 5",
            "/org/caramos/test/desktop": "'Mint'", "/org/caramos/test/below/deep": "true",
        }, self.parsed_dump(self.tmp / "after"))

    def test_real_xfconf(self) -> None:
        # An xfconfd that is still there from the session before holds the values of then.
        require_tools("xfconf-query", "dbus-run-session", "gdbus")
        for name in ("xfconf-query", "gdbus"):
            (self.bin / name).unlink()
        text = ('<?xml version="1.0" encoding="UTF-8"?>\n<channel name="{0}" version="1.0"><property name="a" '
                'type="empty"><property name="b" type="int" value="{1}"/></property></channel>\n')
        for name in ("xsettings", "displays"):
            self.home_file(f"{CHANNELS}{name}.xml", text.format(name, 5))
            path = self.tmp / f"xdg/xfce4/xfconf/xfce-perchannel-xml/{name}.xml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text.format(name, 77), encoding="utf-8")
        out = self.session_run("""
            import time
            read = lambda: [out("xfconf-query", "-c", name, "-p", "/a/b").strip() for name in ("xsettings", "displays")]
            login("xfce")
            converted = read()
            for name in ("xsettings", "displays"):
                out("xfconf-query", "-c", name, "-p", "/a/b", "-n", "-t", "int", "-s", "9")
            now = read()
            assert command(["--yes"], root=Path(sys.argv[2])) == 0
            login("xfce")
            at_once = read()
            time.sleep(8)
            print(json.dumps([converted, now, at_once, read()]))
            """, XDG_CONFIG_DIRS=str(self.tmp / "xdg"))
        self.assertEqual([["77", "5"], ["9", "9"], ["5", "5"], ["5", "5"]], out)


if __name__ == "__main__":
    unittest.main()
