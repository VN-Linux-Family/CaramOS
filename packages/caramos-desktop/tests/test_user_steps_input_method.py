"""The input method of a converted account (plan-phase-3 Task 7; design 4.3; TC-CONV-17).

LoginCase logs an account in the way LightDM does: /etc/profile.d, ~/.profile, ~/.xprofile and the snippets of
Xsession.d one after the other in one shell, then the session behind im-launch. The snippets are CaramOS's own and those
of Ubuntu's im-config (tests/data/im-config, unchanged), the runner is the real one, and all of their absolute paths
point into the test's root. Instead of the input methods, D-Bus and dpkg there are stubs that write down what they were
asked. What a program can type with is then in the seven variables of the session and in the list of started daemons.
"""

from __future__ import annotations

import errno
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from harness import require_tools
from test_input_method import written_by_1x
from test_user_steps import COMMON, ID, LIBRARY, UID
from test_user_steps_convert import ConvertCase, tree

from caramos_user_steps import input_method
from caramos_user_steps import main as main_module
from caramos_user_steps import session as session_module

IM_CONFIG = Path(__file__).resolve().parent / "data/im-config"
PROFILE_D = "etc/profile.d/caramos-fcitx5.sh"
SNIPPETS = "etc/X11/Xsession.d/"
LOGIN_PROGRAM = "usr/libexec/caramos/caramos-fcitx5-lotus-enable"
ENTRIES = ("caramos-fcitx5-lotus-enable.desktop", "org.fcitx.Fcitx5.desktop")
OURS = (PROFILE_D, SNIPPETS + "97caramos-user-steps", SNIPPETS + "98caramos-input-method", LOGIN_PROGRAM,
        *("etc/xdg/autostart/" + name for name in ENTRIES))
NAMES = ("GTK_IM_MODULE", "QT_IM_MODULE", "XMODIFIERS", "INPUT_METHOD", "SDL_IM_MODULE", "GLFW_IM_MODULE",
         "CLUTTER_IM_MODULE")
CARAMOS = dict(zip(NAMES, ("fcitx", "fcitx", "@im=fcitx", "fcitx", "fcitx", "ibus", "fcitx")))
# What im-config sets for IBus; the others stay unset.
IBUS = {"GTK_IM_MODULE": "ibus", "QT_IM_MODULE": "ibus", "XMODIFIERS": "@im=ibus", "CLUTTER_IM_MODULE": "ibus"}
# Xsession of Debian runs under -e, that of Linux Mint is bash without it.
SHELLS = (("sh", "-e"), ("bash",), ("bash", "-e"))
ENGINES = "/desktop/ibus/general/preload-engines"
SOURCES = "/org/cinnamon/desktop/input-sources/sources"

# 95dbus_update-activation-env of Ubuntu's dbus-x11, in short.
TELL_DBUS = "dbus-update-activation-environment --systemd --all\n"
LOGIN = """set -- one "two words"
if [ -r "$ROOT/etc/profile.d/caramos-fcitx5.sh" ]; then . "$ROOT/etc/profile.d/caramos-fcitx5.sh"; fi
if [ -f "$HOME/.profile" ]; then . "$HOME/.profile"; fi
if [ -f "$HOME/.xprofile" ]; then . "$HOME/.xprofile"; fi
STARTUP=$SESSION
for snippet in 70im-config_launch 95dbus_update-activation-env 97caramos-user-steps 98caramos-input-method; do
  . "$ROOT/etc/X11/Xsession.d/$snippet"
done
printf '%s|%s|%s|%s\\n' "$#" "$1" "$2" "$STARTUP" >"$OUT"
set | grep '^_caramos_' >>"$OUT" || :
exec $STARTUP
"""
STUBS = {
    "dbus-update-activation-environment": """#!/bin/sh
printf '%s\\n' "$*" >>"$DBUS_CALLS"
for name; do
  case $name in
    --all) env ;;
    --*) ;;
    *=*) printf '%s\\n' "$name" ;;
    *) env | grep "^$name=" ;;
  esac
done >>"$ACTIVATION"
""",
    # im-config asks which input methods are installed, and reads the sixth line of the answer.
    "dpkg-query": """#!/bin/sh
case $1 in
  -W) printf 1.7.0-0caramos1 ;;
  -L) cat "$FAKE_LISTS"; exit 1 ;;
  -l)
    eval "last=\\${$#}"
    case " $INSTALLED " in *" $last "*) printf '\n\n\n\n\nii  %s 1 all text\n' "$last" ;; *) exit 1 ;; esac ;;
  *) exit 2 ;;
esac
""",
    "pgrep": "#!/bin/sh\nexit 1\n",
    # The login program's second look waits 20 s first: here it never comes, but where a test asks for it.
    "sleep": "#!/bin/sh\nexit 1\n",
}
# im-config asks it for the language; that of the test need not be installed.
LOCALE = "#!/bin/sh\necho \"LC_CTYPE=${LC_ALL:-${LC_CTYPE:-$LANG}}\"\n"
STARTED = "#!/bin/sh\nprintf '%s\\n' \"${0##*/} $*\" >>\"$DAEMONS\"\n"

XINPUTRC = "# im-config(8) generated on Mon, 07 Dec 2026 10:11:12 +0700\nrun_im {}\n# im-config signature: 0123  -\n"
MINTS_PROFILE = '# ~/.profile\nif [ -d "$HOME/bin" ] ; then\n    PATH="$HOME/bin:$PATH"\nfi\n'
IBUS_LINES = MINTS_PROFILE + "export GTK_IM_MODULE=ibus\nexport XMODIFIERS=@im=ibus\nexport QT_IM_MODULE=ibus\n"
IBUS_ENTRY = "[Desktop Entry]\nType=Application\nName=IBus\nExec=ibus-daemon -drx\n"


def fcitx5_profile(*names: str, default: str = "", order: str = "Default") -> str:
    """A profile as Fcitx 5 writes it."""
    items = "".join(f"[Groups/0/Items/{number}]\n# Name\nName={name}\n# Layout\nLayout=\n\n"
                    for number, name in enumerate(names))
    return (f"[Groups/0]\n# Group Name\nName=Default\n# Layout\nDefault Layout=us\n# Default Input Method\n"
            f"DefaultIM={default or names[-1]}\n\n{items}[GroupOrder]\n0={order}\n\n")


class LoginCase(ConvertCase):
    def setUp(self) -> None:
        require_tools("bash", "gettext.sh", "locale")
        super().setUp()
        for path in OURS:
            self.system_copy(COMMON / path, path)
        for path in sorted(path for path in IM_CONFIG.rglob("*") if path.is_file()):
            self.system_copy(path, str(path.relative_to(IM_CONFIG)))
        shutil.copytree(COMMON / "etc/skel", self.root / "etc/skel", dirs_exist_ok=True)
        self.system_file(SNIPPETS + "95dbus_update-activation-env", TELL_DBUS)
        for name, text in {**STUBS, **{name: STARTED for name in ("ibus-daemon", "ibus", "fcitx5", "killall", "logger")}}.items():
            self.program(self.bin / name, text)
        for name in ("ibus-daemon", "fcitx5"):
            self.program(self.root / "usr/bin" / name, STARTED)
        code = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
                "from caramos_user_steps.main import main; sys.exit(main(sys.argv[3:], root=Path(sys.argv[2])))")
        self.runs = self.tmp / "runs"
        self.program(self.root / "usr/lib/caramos/user-steps",
                     f'#!/bin/sh\necho "$*" >>{shlex.quote(str(self.runs))}\nexec {shlex.quote(sys.executable)} -IB -c '
                     f'{shlex.quote(code)} {shlex.quote(str(LIBRARY))} {shlex.quote(str(self.root))} "$@"\n')
        self.session_script = self.program(self.tmp / "session", '#!/bin/sh\nenv >"$SESSION_ENV"\n')
        self.login_script = self.tmp / "login"
        self.login_script.write_text(LOGIN, encoding="utf-8")
        for name in ("session-env", "activation", "daemons", "dbus-calls", "out"):
            self.environ[name.upper().replace("-", "_")] = str(self.tmp / name)
        self.environ |= {"ROOT": str(self.root), "SESSION": str(self.session_script), "INSTALLED": "ibus fcitx5",
                         "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent", "XDG_CURRENT_DESKTOP": "X-Cinnamon",
                         "XDG_SESSION_TYPE": "x11"}

    def system_copy(self, source: Path, relative: str) -> None:
        """A file of the system with its absolute paths in the test's root."""
        text = self.in_root(source.read_text(encoding="utf-8"))
        self.system_file(relative, text).chmod(source.stat().st_mode & 0o755)

    def in_root(self, text: str) -> str:
        return re.sub(r"(?<![\w.}/-])/(etc|usr|var|run)/", rf"{self.root}/\1/", text)

    @staticmethod
    def program(path: Path, text: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
        return path

    def display_manager_login(self, shell: tuple[str, ...] = SHELLS[0]) -> dict[str, str]:
        """One login. Returns the input method variables of the session, and checks that D-Bus was told the same."""
        for name in ("SESSION_ENV", "ACTIVATION", "DAEMONS", "DBUS_CALLS", "OUT"):
            Path(self.environ[name]).unlink(missing_ok=True)
        result = subprocess.run([*shell, str(self.login_script)], env=self.environ, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=120)
        self.assertEqual((0, ""), (result.returncode, result.stderr))
        # Arguments and the session's command as before (im-launch once), and no variable of ours left.
        self.assertEqual(f"2|one|two words|{self.root}/usr/bin/im-launch {self.session_script}\n",
                         Path(self.environ["OUT"]).read_text(encoding="utf-8"))
        session, told = self.variables("SESSION_ENV"), self.variables("ACTIVATION")
        self.assertEqual(session, {name: value for name, value in told.items() if value})
        return session

    def variables(self, file: str) -> dict[str, str]:
        lines = [line.partition("=") for line in Path(self.environ[file]).read_text(encoding="utf-8").splitlines()]
        return {name: value for name, _, value in lines if name in NAMES}

    def daemons(self) -> list[str]:
        path = Path(self.environ["DAEMONS"])
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def dbus_calls(self) -> list[str]:
        return Path(self.environ["DBUS_CALLS"]).read_text(encoding="utf-8").splitlines()

    def login_entries(self) -> dict[str, str]:
        """The Exec line of every login entry that a session starts. The person's entry replaces the system's."""
        found = {}
        for folder in (self.root / "etc/xdg/autostart", self.home / ".config/autostart"):
            for path in sorted(folder.glob("*.desktop")):
                text = path.read_text(encoding="utf-8")
                exec_line = re.search(r"^Exec=(.*)$", text, re.MULTILINE)
                found[path.name] = "" if "Hidden=true" in text or exec_line is None else exec_line[1]
        return {name: line for name, line in found.items() if line}

    def start_entry(self, line: str) -> None:
        """What the session does with the Exec line of a login entry."""
        subprocess.run(shlex.split(line), env=self.environ, stdin=subprocess.DEVNULL, capture_output=True, check=True,
                       timeout=60)

    def login_program(self) -> None:
        """The program of CaramOS's login entry."""
        subprocess.run([str(self.root / LOGIN_PROGRAM)], env=self.environ, stdin=subprocess.DEVNULL,
                       capture_output=True, check=True, timeout=60)

    def types_with(self, shell: tuple[str, ...] = SHELLS[0]) -> str:
        """A login with its entries. Returns the input method that programs ask, "fcitx" or "ibus". It has to run, and
        Fcitx has to have Lotus.
        An entry of the person for IBus counts as started before CaramOS's, which stops it."""
        asked = self.display_manager_login(shell).get("GTK_IM_MODULE", "")
        entries = self.login_entries()
        started = self.daemons() + [line for line in entries.values() if line.startswith("ibus-daemon")]
        for name in [name for name in ENTRIES if name in entries][:1]:
            Path(self.environ["DAEMONS"]).unlink(missing_ok=True)
            self.start_entry(entries[name])
            started += self.daemons()
        running = set()
        for command in started:
            if command == "killall ibus-daemon":
                running.discard("ibus")
            elif command.startswith(("ibus-daemon", "fcitx5")):
                running.add("ibus" if command.startswith("ibus") else "fcitx")
        self.assertIn(asked.removesuffix("5"), running, "programs ask an input method that does not run")
        if asked != "ibus":
            self.assertIn("Name=lotus\n", self.profile.read_text(encoding="utf-8"))
        return asked.removesuffix("5")

    def lock(self, name: str) -> None:
        (self.home / name).mkdir(parents=True, exist_ok=True)
        (self.home / name).chmod(0o500)

    def lead_out(self, name: str) -> None:
        elsewhere = self.tmp / "elsewhere"
        shutil.rmtree(elsewhere, ignore_errors=True)
        (self.home / name).mkdir(parents=True, exist_ok=True)
        (self.home / name).rename(elsewhere)
        (self.home / name).symlink_to(elsewhere)

    def fresh_home(self) -> None:
        for folder in (self.home, *self.home.rglob("*")):
            if folder.is_dir() and not folder.is_symlink():
                folder.chmod(0o700)
        shutil.rmtree(self.home)
        self.home.mkdir()
        self.state.unlink(missing_ok=True)

    def ibus_person(self, *engines: str) -> None:
        """Who followed one of the many instructions for ibus-unikey or ibus-bamboo on Linux Mint."""
        self.mint_account()
        self.home_file(".xinputrc", XINPUTRC.format("ibus"))
        self.home_file(".profile", IBUS_LINES)
        self.home_file(".config/autostart/ibus-daemon.desktop", IBUS_ENTRY)
        self.home_file(".config/autostart/nextcloud.desktop", "[Desktop Entry]\nExec=nextcloud --background\n")
        self.engines(*engines or ("xkb:us::eng", "Bamboo"))

    def engines(self, *engines: str) -> None:
        self.dconf_values(user={**self.user_dconf(), ENGINES: str(list(engines))})

    def word(self) -> str | None:
        path = self.home / ".config/caramos/input-method"
        return path.read_text(encoding="utf-8") if path.exists() else None

    @property
    def xinputrc(self) -> str:
        return (self.home / ".xinputrc").read_text(encoding="utf-8")

    @property
    def profile(self) -> Path:
        return self.home / ".config/fcitx5/profile"

    def assert_lotus(self) -> None:
        """Nothing is left that keeps Lotus from working."""
        self.assertEqual("caramos\n", self.word())
        self.assertEqual((COMMON / "etc/skel/.xinputrc").read_text(encoding="utf-8"), self.xinputrc)
        entries = self.login_entries()
        self.assertEqual(set(ENTRIES), {name for name, line in entries.items() if re.search("ibus|fcitx", line)})
        self.assertNotIn("ibus-daemon", " ".join(self.daemons()))

    def assert_own(self) -> None:
        self.assertEqual("own\n", self.word())
        self.assertEqual(set(), set(ENTRIES) & set(self.login_entries()))


class TakeOverTests(LoginCase):
    def test_the_profile_file_sets_these(self) -> None:
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assertEqual(1, len(self.dbus_calls()), "a new account: nothing to tell")

    def test_ibus_person(self) -> None:
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.fresh_home()
                self.ibus_person()
                before = (self.home / ".profile").stat()
                self.assertEqual(CARAMOS, self.display_manager_login(shell))
                self.assert_lotus()
                self.assertIn(f"accounts {ID}\n", self.stamp() or "")
                self.assertEqual({"nextcloud.desktop", *ENTRIES}, set(self.login_entries()))
                self.assertEqual(IBUS_LINES, (self.home / ".profile").read_text(encoding="utf-8"))
                self.assertEqual(before.st_mtime_ns, (self.home / ".profile").stat().st_mtime_ns)
                self.runs.unlink()
                self.assertEqual(CARAMOS, self.display_manager_login(shell), "the second login")
                self.assert_lotus()
                self.assertFalse(self.runs.exists())

    def test_ibus_only_in_auto_mode(self) -> None:
        # Mint's own default with ibus installed: no file of the person says anything.
        self.mint_account()
        self.engines("BambooUs", "Unikey", "m17n:vi:telex", "m17n:vi:tcvn", "xkb:fr::fra")
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assert_lotus()
        self.assertEqual("none", self.info()["input_method"])

    def test_fcitx5_unikey_person(self) -> None:
        self.mint_account()
        self.home_file(".xinputrc", XINPUTRC.format("fcitx5"))
        self.home_file(".config/fcitx5/profile", fcitx5_profile("keyboard-us", "unikey", "pinyin", default="unikey"))
        self.profile.chmod(0o600)
        self.display_manager_login()
        self.assertEqual(fcitx5_profile("keyboard-us", "lotus", "pinyin", default="lotus"),
                         self.profile.read_text(encoding="utf-8"))
        self.assertEqual(0o600, self.profile.stat().st_mode & 0o777)
        self.assert_lotus()

    def test_lotus_person_keeps_the_profile(self) -> None:
        self.mint_account()
        text = fcitx5_profile("keyboard-us", "lotus", "unikey", default="unikey")
        self.home_file(".config/fcitx5/profile", text)
        entry = self.home_file(".config/autostart/org.fcitx.Fcitx5.desktop", "[Desktop Entry]\nExec=fcitx5 -d\n")
        self.display_manager_login()
        self.assertEqual(text, self.profile.read_text(encoding="utf-8"))
        self.assertEqual("[Desktop Entry]\nExec=fcitx5 -d\n", entry.read_text(encoding="utf-8"))
        self.assert_lotus()

    def test_without_a_profile_the_login_program_gives_one(self) -> None:
        self.ibus_person()
        self.display_manager_login()
        self.assertFalse(self.profile.exists())
        subprocess.run([str(self.root / LOGIN_PROGRAM)], env=self.environ, check=True, timeout=60)
        self.assertEqual((COMMON / "etc/skel/.config/fcitx5/profile").read_bytes(), self.profile.read_bytes())
        self.assertEqual(["killall ibus-daemon", "fcitx5 -d --replace"], self.daemons())

    def test_account_that_never_logged_in(self) -> None:
        self.home_file(".profile", IBUS_LINES)
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assert_lotus()
        self.assertFalse(self.copies.exists())

    def test_profile_edited_later_wins(self) -> None:
        self.ibus_person()
        self.display_manager_login()
        word = (self.home / ".config/caramos/input-method").stat().st_mtime
        for name in (".profile", ".xprofile"):
            for later, expected in ((-1, CARAMOS), (1, {**CARAMOS, "GTK_IM_MODULE": "xim"})):
                for shell in SHELLS:
                    with self.subTest(name=name, later=later, shell=shell):
                        path = self.home_file(name, "export GTK_IM_MODULE=xim\n", when=word + later)
                        self.assertEqual(expected, self.display_manager_login(shell))
                        path.unlink()

    def test_clock_behind_the_persons_files(self) -> None:
        self.ibus_person()
        ahead = self.home.stat().st_mtime + 86400
        os.utime(self.home / ".profile", (ahead, ahead))
        self.assertEqual(CARAMOS, self.display_manager_login())

    def test_activation_environment_is_told(self) -> None:
        # D-Bus and systemd start programs too, with the variables they were given before this snippet.
        self.ibus_person()
        self.display_manager_login()
        calls = self.dbus_calls()
        self.assertEqual("--systemd --all", calls[0])
        self.assertEqual(["--systemd", *(f"{name}={value}" for name, value in CARAMOS.items())], calls[1].split())
        self.home_file(".profile", MINTS_PROFILE, when=0)
        self.display_manager_login()
        self.assertEqual(["--systemd --all"], self.dbus_calls(), "nothing changed, so there is nothing to tell")

    def test_without_im_config(self) -> None:
        # Its snippet is a file of another package.
        (self.root / SNIPPETS / "70im-config_launch").write_text("", encoding="utf-8")
        self.login_script.write_text(LOGIN.replace("STARTUP=$SESSION", 'STARTUP="$ROOT/usr/bin/im-launch $SESSION"'))
        self.ibus_person()
        self.assertEqual(CARAMOS, self.display_manager_login())

    def test_cut_in_take_over_runs_again(self) -> None:
        # Every write and every removal of take_over is once the last thing the run does.
        self.ibus_person()
        self.home_file(".config/fcitx5/profile", fcitx5_profile("keyboard-us", "unikey", "pinyin"))
        shutil.copytree(self.home, self.tmp / "before", symlinks=True)
        values = self.state.read_bytes()
        self.login()
        expected = {name: entry for name, entry in tree(self.home).items() if not name.startswith(".local")}
        self.assertIn(".config/caramos/input-method", expected)
        real_write, real_unlink = input_method.write_file, Path.unlink
        cuts, at = 0, 0
        while cuts == at:
            at += 1
            shutil.rmtree(self.home)
            shutil.copytree(self.tmp / "before", self.home, symlinks=True)
            self.state.write_bytes(values)
            count = [0]

            def cut(real, *args, **kwargs):
                count[0] += 1
                if count[0] >= at:
                    raise KeyboardInterrupt
                return real(*args, **kwargs)

            real_take_over = input_method.take_over

            def take_over(session) -> None:
                with (mock.patch.object(input_method, "write_file", lambda *a, **k: cut(real_write, *a, **k)),
                      mock.patch.object(Path, "unlink", lambda *a, **k: cut(real_unlink, *a, **k))):
                    real_take_over(session)

            with mock.patch.object(input_method, "take_over", take_over):
                try:
                    self.login()
                except KeyboardInterrupt:
                    cuts += 1
            with self.subTest(at=at):
                self.login()
                left = {name: entry for name, entry in tree(self.home).items() if not name.startswith(".local")}
                self.assertEqual(expected, left)
                self.assertEqual(["before-caramos"], os.listdir(self.copies))
                self.assertEqual("ibus", self.info()["input_method"])
        # The profile, the entry, ~/.xinputrc and the word.
        self.assertEqual(4, cuts)


    def test_cut_run_ends_as_it_began(self) -> None:
        # Fcitx 5 was chosen, and an engine for Chinese is left in the settings of IBus. ~/.xinputrc, which said so, is
        # replaced already when the second run looks.
        self.mint_account()
        self.home_file(".xinputrc", XINPUTRC.format("fcitx5"))
        self.engines("libpinyin")
        with mock.patch.object(input_method, "_write_word", side_effect=OSError("cut")):
            self.login()
        self.assertEqual((None, (COMMON / "etc/skel/.xinputrc").read_text(encoding="utf-8")), (self.word(), self.xinputrc))
        self.assertEqual(f"convert {ID} 1\n", self.stamp())
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assert_lotus()


class OwnInputMethodTests(LoginCase):
    """Who types another language keeps what they type it with."""

    def test_chinese_with_ibus(self) -> None:
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.fresh_home()
                self.ibus_person("xkb:us::eng", "Bamboo", "libpinyin")
                self.home_file(".profile", MINTS_PROFILE)
                self.home_file(".config/environment.d/90-fcitx5-lotus.conf",
                               (COMMON / "etc/skel/.config/environment.d/90-fcitx5-lotus.conf").read_text())
                for login in ("the one that converts", "the next one"):
                    self.assertEqual(IBUS, self.display_manager_login(shell), login)
                    self.assertEqual(["ibus-daemon --daemonize --xim"], self.daemons(), login)
                    self.assert_own()
                self.assertEqual(["--systemd --all"], self.dbus_calls(), "the next login has nothing to tell")
                self.assert_converted_look()
                self.assertEqual(XINPUTRC.format("ibus"), self.xinputrc)
                self.assertIn("ibus-daemon.desktop", self.login_entries())
                self.assertFalse((self.home / ".config/environment.d/90-fcitx5-lotus.conf").exists())
                self.assertEqual("ibus", self.info()["input_method"])

    def assert_converted_look(self) -> None:
        self.assertIn(f"accounts {ID}\n", self.stamp() or "")
        self.assertNotIn("/org/cinnamon/enabled-applets", self.user_dconf())

    def test_lines_of_the_person_stay_in_this_login(self) -> None:
        self.ibus_person("Bamboo", "hangul")
        lines = {name: IBUS[name] for name in ("GTK_IM_MODULE", "QT_IM_MODULE", "XMODIFIERS")}
        for login in ("the one that converts", "the next one"):
            self.assertEqual(lines, self.display_manager_login(), login)
            self.assert_own()

    def test_japanese_in_cinnamons_list(self) -> None:
        # Nothing in a file, only an entry in Cinnamon's keyboard settings.
        self.mint_account()
        self.dconf_values(user={**self.user_dconf(), SOURCES: "[('xkb', 'us'), ('ibus', 'mozc-jp')]"})
        self.assertEqual(IBUS, self.display_manager_login())
        self.assert_own()
        self.assertFalse((self.home / ".xinputrc").exists())

    def test_chinese_locale_and_nothing_chosen(self) -> None:
        # im-config prefers Fcitx 5 for these languages as soon as it is installed; on Mint it took IBus.
        self.program(self.bin / "locale", LOCALE)
        for environ, xinputrc in (({"LANG": "zh_CN.UTF-8"}, True),
                                  ({"LANG": "zh_CN.UTF-8", "LC_ALL": "C.UTF-8"}, False),
                                  ({"LANG": "ja_JP.UTF-8"}, False)):
            with self.subTest(environ=environ), mock.patch.dict(self.environ, environ):
                self.fresh_home()
                self.mint_account()
                self.engines("libpinyin")
                for login in ("the one that converts", "the next one"):
                    self.assertEqual("ibus", self.types_with(), login)
                    self.assert_own()
                self.assertEqual(xinputrc, (self.home / ".xinputrc").exists())
                self.assertEqual("none", self.info()["input_method"])
        # Not by a login: Python replaces an LC_CTYPE that is not installed, as it may be where this runs.
        self.fresh_home()
        self.mint_account()
        session = self.session()
        rules = self.root / "etc/default/im-config"
        for environ, text, expected in (
            ({"LANG": "en_US.UTF-8", "LC_CTYPE": "zh_TW"}, None, True),
            ({"LC_CTYPE": "ko_KR", "LANG": "zh_CN"}, None, False),
            ({}, None, False), ({"LANG": "zh_CN"}, "IM_CONFIG_DEFAULT_MODE=auto\n", False), ({}, "", False),
            ({"LANG": "zh_CN"}, "IM_CONFIG_PREFERRED_RULE=zh_CN,ibus\n", False),
        ):
            with self.subTest(environ=environ, text=text):
                if text is not None:
                    rules.write_text(text, encoding="utf-8")
                session.environ = environ
                self.assertEqual(expected, input_method._im_config_would_change(session))
        self.system_copy(IM_CONFIG / "etc/default/im-config", "etc/default/im-config")
        # A file of the person's stays, and so does its answer.
        with mock.patch.dict(self.environ, {"LANG": "zh_CN.UTF-8"}):
            self.fresh_home()
            self.ibus_person("libpinyin")
            self.display_manager_login()
            self.assertEqual(XINPUTRC.format("ibus"), self.xinputrc)
            self.fresh_home()
            self.mint_account()
            self.engines("libpinyin")
            self.home_file(".xinputrc", XINPUTRC.format("auto"))
            self.display_manager_login()
            self.assertEqual(XINPUTRC.format("auto"), self.xinputrc)

    def test_layouts_in_cinnamons_list_are_no_language(self) -> None:
        self.mint_account()
        self.dconf_values(user={**self.user_dconf(), SOURCES: "[('xkb', 'us'), ('xkb', 'ru'), ('ibus', 'Unikey')]"})
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assert_lotus()

    def test_an_input_method_made_for_another_language(self) -> None:
        for name, keeps in (("uim", True), ("hime", True), ("fcitx", False), ("xim", False)):
            with self.subTest(name=name):
                self.fresh_home()
                self.mint_account()
                self.home_file(".xprofile", f"export GTK_IM_MODULE={name}\nexport QT_IM_MODULE={name}\n")
                variables = self.display_manager_login()
                self.assertEqual("own\n" if keeps else "caramos\n", self.word())
                self.assertEqual(name if keeps else "fcitx", variables["GTK_IM_MODULE"])
                self.assertEqual("other", self.info()["input_method"])

    def test_chinese_with_ibus_and_a_line_for_xim(self) -> None:
        self.mint_account()
        self.engines("libpinyin")
        self.home_file(".profile", "export GTK_IM_MODULE=xim\n")
        self.assertEqual("xim", self.display_manager_login()["GTK_IM_MODULE"])
        self.assert_own()

    def test_chinese_with_fcitx5(self) -> None:
        # Fcitx 5 has both: Lotus is added, and the key that switched to Chinese still does.
        self.mint_account()
        self.home_file(".config/fcitx5/profile", fcitx5_profile("keyboard-us", "pinyin"))
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assert_lotus()
        text = self.profile.read_text(encoding="utf-8")
        self.assertIn("DefaultIM=pinyin\n", text)
        self.assertEqual(["keyboard-us", "pinyin", "lotus"], re.findall(r"^Name=([a-z-]+)$", text, re.MULTILINE))

    def test_an_entry_of_the_person_is_not_replaced(self) -> None:
        self.ibus_person("libpinyin")
        entry = self.home_file(".config/autostart/org.fcitx.Fcitx5.desktop", "[Desktop Entry]\nExec=fcitx5 --mine\n")
        self.display_manager_login()
        self.assertEqual("[Desktop Entry]\nExec=fcitx5 --mine\n", entry.read_text(encoding="utf-8"))
        self.assertEqual("own\n", self.word())

    def test_account_that_is_not_converted_types_as_before(self) -> None:
        self.ibus_person()
        self.home_file(".profile", MINTS_PROFILE)
        self.environ["FAKE_FAIL_IN"] = "dump"
        for login in range(4):
            with self.subTest(login=login):
                self.assertEqual(IBUS, self.display_manager_login())
                self.assertEqual(["ibus-daemon --daemonize --xim"], self.daemons())
                self.assert_own()
                self.assertFalse(self.saved.exists())
        self.assertIn(f"accounts {ID}\n", self.stamp() or "", "given up")
        # A later conversion that works takes over, and the entries of ours that were turned off are on again.
        del self.environ["FAKE_FAIL_IN"]
        self.stamp_path.unlink()
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assert_lotus()

    def test_not_converted_has_one_input_method_that_works(self) -> None:
        # CaramOS's login entry stops IBus and starts Fcitx unless `own` hides it. So either the word says who types,
        # or programs ask Fcitx anyway.
        def home_of_1x() -> None:
            shutil.copytree(COMMON / "etc/skel", self.home, dirs_exist_ok=True)
            self.environ["FAKE_FAIL_IN"] = "dump"

        def variables_of_fcitx() -> None:
            # They win over what im-config was told, on Linux Mint too.
            self.home_file(".profile", IBUS_LINES.replace("ibus", "fcitx5"))
            self.environ["FAKE_FAIL_IN"] = "dump"

        def no_dconf() -> None:
            self.home_file(".xinputrc", XINPUTRC.format("xim"))
            self.environ["FAKE_FAIL_IN"] = "read"

        homes = {
            "the login entries cannot be written": (lambda: self.lock(".config/autostart"), "fcitx"),
            "the login entries are elsewhere": (lambda: self.lead_out(".config/autostart"), "fcitx"),
            "the same without a line in ~/.profile":
                (lambda: (self.lock(".config/autostart"), self.home_file(".profile", MINTS_PROFILE)), "fcitx"),
            "a home of CaramOS 1.x": (home_of_1x, "fcitx"),
            "lines for Fcitx 5 in ~/.profile": (variables_of_fcitx, "fcitx"),
            "dconf does not answer": (no_dconf, "fcitx"),
            "no profile of Fcitx 5, and no place for one": (lambda: self.lock(".config/fcitx5"), "ibus"),
        }
        for name, (change, expected) in homes.items():
            with self.subTest(name):
                self.fresh_home()
                self.ibus_person()
                self.environ.pop("FAKE_FAIL_IN", None)
                change()
                asked = [self.types_with(shell) for shell in (*SHELLS, *SHELLS[:2])]
                self.assertEqual([expected] * 5, asked)
                self.assertIn(f"accounts {ID}\n", self.stamp() or "", "given up")
                self.assertFalse(self.saved.exists())
        self.fresh_home()

    def test_third_try_cut_anywhere(self) -> None:
        # The tries before it failed, or were cut too and left no word. Afterwards nobody tries again.
        real_write, real_unlink, real_take_over = input_method.write_file, Path.unlink, input_method.take_over
        for earlier, lines in ((None, IBUS_LINES), ("own", IBUS_LINES), ("own", MINTS_PROFILE)):
            cuts, at = 0, 0
            while cuts == at:
                at += 1
                self.fresh_home()
                self.ibus_person()
                self.home_file(".profile", lines)
                if lines == IBUS_LINES:
                    self.home_file(".config/fcitx5/profile", fcitx5_profile("keyboard-us", "unikey"))
                if earlier:
                    input_method.not_converted(self.session())
                    self.assert_own()
                self.write_stamp(f"convert {ID} 2\n")
                count = [0]

                def cut(real, *args, **kwargs):
                    count[0] += 1
                    if count[0] >= at:
                        raise KeyboardInterrupt
                    return real(*args, **kwargs)

                def take_over(session) -> None:
                    with (mock.patch.object(input_method, "write_file", lambda *a, **k: cut(real_write, *a, **k)),
                          mock.patch.object(Path, "unlink", lambda *a, **k: cut(real_unlink, *a, **k))):
                        real_take_over(session)

                with mock.patch.object(input_method, "take_over", take_over):
                    try:
                        self.login()
                    except KeyboardInterrupt:
                        cuts += 1
                for login in range(2):
                    with self.subTest(earlier=earlier, lines=lines, at=at, login=login):
                        self.types_with()
            # The profile, ~/.xinputrc, the entry for IBus, the two hidden ones, the word.
            self.assertEqual((lines == IBUS_LINES) + 1 + 1 + (2 if earlier else 0) + 1, cuts)

    def test_the_files_answer_before_dconf(self) -> None:
        # The time of the runner may be over: a dconf that hangs would take the rest.
        self.ibus_person()
        with mock.patch.object(session_module.Session, "dconf_read", side_effect=AssertionError("asked")):
            input_method.not_converted(self.session())
        self.assert_own()

    def test_every_way_that_ends_without_a_conversion(self) -> None:
        no_lock = mock.patch("fcntl.flock", side_effect=OSError(errno.ENOLCK, "No locks available"))
        no_time = mock.patch.object(main_module, "START_STEPS_UNTIL", 0)
        nothing = mock.patch.dict(self.environ)
        for name, patch, stamp in (("no lock", no_lock, None), ("no time", no_time, None),
                                   ("given up", nothing, f"convert {ID} 3\n")):
            with self.subTest(name):
                self.fresh_home()
                self.ibus_person()
                if stamp:
                    self.write_stamp(stamp)
                with patch:
                    self.login()
                self.assertFalse(self.copies.exists())
                self.assert_own()

    def test_a_home_of_somebody_else_is_left_alone(self) -> None:
        self.ibus_person()
        before = tree(self.home / ".config")
        said: list[str] = []
        session = self.session(said)
        session.uid = UID + 1
        for change in (input_method.check, input_method.not_converted):
            with self.assertRaisesRegex(RuntimeError, "does not belong to this account"):
                change(session)
        self.assertEqual(before, tree(self.home / ".config"))

    def test_not_converted_without_an_input_method_gets_lotus(self) -> None:
        self.environ["FAKE_FAIL_IN"] = "dump"
        self.mint_account()
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assertIsNone(self.word())
        self.assertFalse((self.home / ".xinputrc").exists())


class SaveTests(LoginCase):
    """What is saved, and the word in info.json."""

    @property
    def kept(self) -> Path:
        return self.saved / "input-method"

    def test_own_files_are_in_the_copy(self) -> None:
        self.ibus_person()
        profile = fcitx5_profile("keyboard-us", "unikey")
        self.home_file(".config/fcitx5/profile", profile)
        self.home_file(".config/fcitx5/conf/unikey.conf", "InputMethod=Telex\n")
        self.login()
        files = {str(path.relative_to(self.kept)): path.read_text(encoding="utf-8")
                 for path in self.kept.rglob("*") if path.is_file()}
        self.assertEqual({"xinputrc": XINPUTRC.format("ibus"), "autostart/ibus-daemon.desktop": IBUS_ENTRY,
                          "fcitx5/profile": profile, "fcitx5/conf/unikey.conf": "InputMethod=Telex\n"}, files)
        for path in [self.kept, *self.kept.rglob("*")]:
            self.assertEqual(0o700 if path.is_dir() else 0o600, path.stat().st_mode & 0o777, path)

    def test_links_are_saved_as_links(self) -> None:
        # Settings kept in a folder of their own (dotfiles). What a link leads to is never written.
        self.mint_account()
        texts = {"xinputrc": XINPUTRC.format("ibus"), "profile": fcitx5_profile("keyboard-us", "bamboo")}
        for name, text in texts.items():
            self.home_file(f"dotfiles/{name}", text)
        (self.home / ".xinputrc").symlink_to("dotfiles/xinputrc")
        self.profile.parent.mkdir()
        self.profile.symlink_to("../../dotfiles/profile")
        self.login()
        self.assertEqual("dotfiles/xinputrc", os.readlink(self.kept / "xinputrc"))
        self.assertEqual("../../dotfiles/profile", os.readlink(self.kept / "fcitx5/profile"))
        for name, text in texts.items():
            self.assertEqual(text, (self.home / "dotfiles" / name).read_text(encoding="utf-8"))
        self.assertIn("Name=lotus\n", self.profile.read_text(encoding="utf-8"))
        self.assert_lotus()

    def test_skel_files_are_not_theirs(self) -> None:
        # A /home that comes from an earlier CaramOS.
        self.mint_account()
        shutil.copytree(COMMON / "etc/skel", self.home, dirs_exist_ok=True)
        self.login()
        self.assertFalse(os.path.lexists(self.kept))
        self.assertEqual("fcitx5", self.info()["input_method"])
        self.assertEqual((COMMON / "etc/skel/.config/fcitx5/profile").read_bytes(), self.profile.read_bytes())
        self.assert_lotus()

    def test_the_word_in_info(self) -> None:
        pinyin = {".config/fcitx5/profile": fcitx5_profile("keyboard-us", "pinyin")}
        cases = (
            ("none", {}),
            ("none", {".xinputrc": XINPUTRC.format("auto")}),
            ("none", {".xinputrc": "run_im default\n", ".profile": "# export GTK_IM_MODULE=ibus\n"}),
            ("none", {".xinputrc": "run_im none\n", ".config/fcitx5/profile": fcitx5_profile("keyboard-us")}),
            ("ibus", {".xinputrc": XINPUTRC.format("ibus"), ".profile": "export GTK_IM_MODULE=fcitx5\n"}),
            ("ibus", {".xinputrc": "run_im fcitx5\nrun_im ibus\n"}),
            ("ibus", {".profile": "export GTK_IM_MODULE=ibus\n", **pinyin}),
            ("ibus", {".profile": "GTK_IM_MODULE=uim\nGTK_IM_MODULE='ibus'; export GTK_IM_MODULE\n"}),
            ("fcitx5", {".profile": "GTK_IM_MODULE=ibus\n", ".xprofile": "export GTK_IM_MODULE=fcitx5\n"}),
            ("fcitx5", {".profile": "export GTK_IM_MODULE=fcitx\n", ".config/fcitx5/config": ""}),
            ("other", {".profile": "export GTK_IM_MODULE=fcitx\n"}),
            ("other", {".xinputrc": XINPUTRC.format("fcitx")}),
            ("fcitx5", pinyin),
            ("fcitx5", {".xinputrc": "run_im auto\n", **pinyin}),
            ("other", {".xinputrc": XINPUTRC.format("xim")}),
        )
        for expected, files in cases:
            with self.subTest(expected=expected, files=files):
                self.fresh_home()
                self.mint_account()
                for name, text in files.items():
                    self.home_file(name, text)
                folder = self.tmp / "folder"
                folder.mkdir()
                self.assertEqual(expected, input_method.save(self.session(), folder))
                shutil.rmtree(folder)
        self.login()
        self.assertEqual("other", self.info()["input_method"])

    def test_login_entries(self) -> None:
        cases = {
            "ibus-daemon -drx": True,
            "/usr/bin/ibus-daemon --xim -d": True,
            "env GTK_IM_MODULE=ibus ibus-daemon -d": True,
            "ibus start": True,
            "fcitx": True,
            'sh -c "sleep 5 && ibus-daemon -drx"': True,
            "bash -c 'sleep 3; ibus-daemon --panel \"a b\"'": True,
            "ibus-setup": False,
            "fcitx5 -d": False,
            "gedit ibus-daemon": False,
            'sh -c "gedit ibus"': False,
            'broken "quote': False,
            "": False,
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                self.assertEqual(expected, input_method._starts_another(["[Desktop Entry]", f"Exec={line}"]))
        self.assertFalse(input_method._starts_another(["Exec=ibus-daemon", "Hidden=true"]))
        self.assertFalse(input_method._starts_another(["Exec=gedit", "[Desktop Action x]", "Exec=ibus-daemon"]))

    def test_account_with_only_xinputrc_has_a_copy(self) -> None:
        for name in (".xinputrc", ".config/fcitx5/conf/unikey.conf", ".config/autostart/ibus.desktop"):
            with self.subTest(name=name):
                self.fresh_home()
                text = IBUS_ENTRY if name.endswith(".desktop") else XINPUTRC.format("ibus")
                self.home_file(name, text)
                self.login()
                kept = [path for path in self.kept.rglob("*") if path.is_file()]
                self.assertEqual([text], [path.read_text(encoding="utf-8") for path in kept])
                self.assert_lotus()

    def test_places_that_cannot_be_changed(self) -> None:
        # Outside the home, or not to be written in: nothing is reset, and nothing is written there.
        elsewhere = self.tmp / "elsewhere"
        for name in (".config/fcitx5", ".config/autostart", ".config/caramos", "a new .config/fcitx5"):
            for locked in (False, True):
                with self.subTest(name=name, locked=locked):
                    self.fresh_home()
                    self.ibus_person()
                    if name.startswith("a new "):
                        # The login program would find no place for the profile with Lotus.
                        name = name.removeprefix("a new ")
                    else:
                        self.home_file(".config/fcitx5/profile", fcitx5_profile("keyboard-us", "unikey"))
                    folder = self.home / name
                    folder.mkdir(exist_ok=True)
                    if locked:
                        folder.chmod(0o500)
                    else:
                        shutil.rmtree(elsewhere, ignore_errors=True)
                        folder.rename(elsewhere)
                        folder.symlink_to(elsewhere)
                    before = tree(folder.resolve()), self.user_dconf(), self.xinputrc
                    self.login()
                    self.assertEqual(before, (tree(folder.resolve()), self.user_dconf(), self.xinputrc))
                    self.assertEqual(f"convert {ID} 1\n", self.stamp())
                    self.assertFalse(self.copies.exists())
                    if locked:
                        folder.chmod(0o700)


    def test_a_place_that_needs_no_change(self) -> None:
        self.ibus_person()
        self.home_file(".config/fcitx5/profile", fcitx5_profile("keyboard-us", "lotus"))
        self.lock(".config/fcitx5")
        self.assertEqual("fcitx", self.types_with())
        self.assertEqual("caramos\n", self.word())
        self.assertIn("user-steps: converted", self.log_lines())


class LoginProgramTests(LoginCase):
    """caramos-fcitx5-lotus-enable, which every account of every CaramOS starts at login."""

    FILES = (".config/fcitx5/config", ".config/fcitx5/profile", ".config/fcitx5/conf/lotus.conf",
             ".config/environment.d/90-fcitx5-lotus.conf")

    def ours(self) -> dict[str, bytes]:
        return {name: (COMMON / "etc/skel" / name).read_bytes() for name in self.FILES}

    def there(self) -> dict[str, bytes]:
        """Every file below ~/.config, also one with a temporary name."""
        config = self.home / ".config"
        return {str(path.relative_to(self.home)): path.read_bytes() for path in config.rglob("*") if path.is_file()}

    def run_program(self) -> list[str]:
        Path(self.environ["DAEMONS"]).unlink(missing_ok=True)
        self.login_program()
        return self.daemons()

    def test_does_what_that_of_1x_does(self) -> None:
        old = self.program(self.tmp / "old", self.in_root(written_by_1x("/" + LOGIN_PROGRAM)))

        def link() -> None:
            self.home_file("dotfiles/profile", "mine\n")
            (self.home / ".config/fcitx5").mkdir(parents=True)
            (self.home / ".config/fcitx5/profile").symlink_to("../../dotfiles/profile")

        homes = {
            "a new home": lambda: None,
            "a new account": lambda: shutil.copytree(COMMON / "etc/skel", self.home, dirs_exist_ok=True),
            "a profile of the person": lambda: self.home_file(".config/fcitx5/profile", "mine\n"),
            "a link": link,
            "no defaults": lambda: shutil.rmtree(self.root / "etc/skel"),
        }
        for running in (1, 0):
            self.program(self.bin / "pgrep", f"#!/bin/sh\nexit {running}\n")
            for name, prepare in homes.items():
                with self.subTest(name, running=not running):
                    results = []
                    for program in (old, self.root / LOGIN_PROGRAM):
                        shutil.copytree(COMMON / "etc/skel", self.root / "etc/skel", dirs_exist_ok=True)
                        self.fresh_home()
                        prepare()
                        Path(self.environ["DAEMONS"]).unlink(missing_ok=True)
                        done = subprocess.run([str(program)], env=self.environ, stdin=subprocess.DEVNULL, text=True,
                                              capture_output=True, timeout=60)
                        results.append((done.returncode, done.stdout, done.stderr, self.daemons(), tree(self.home)))
                    self.assertEqual(results[0], results[1])
                    self.assertEqual(0, results[0][0])

    def test_an_account_with_an_input_method_of_its_own(self) -> None:
        """The word `own`, and Fcitx's own login entry not hidden: caramos-restore-mint-look gave Fcitx back. It starts
        as it is, without one of CaramOS's defaults."""
        for word, started in (("own\n", ["fcitx5 -d --replace"]), ("own", ["fcitx5 -d --replace"]),
                              ("caramos\n", ["killall ibus-daemon", "fcitx5 -d --replace"]),
                              ("", ["killall ibus-daemon", "fcitx5 -d --replace"])):
            for name in ENTRIES:
                with self.subTest(word=word, entry=name):
                    self.fresh_home()
                    self.home_file(".config/caramos/input-method", word)
                    before = self.there()
                    Path(self.environ["DAEMONS"]).unlink(missing_ok=True)
                    self.start_entry(self.login_entries()[name])
                    self.assertEqual(started, self.daemons())
                    self.assertEqual(before if word.strip() == "own" else before | self.ours(), self.there())

    def test_a_word_that_cannot_be_read(self) -> None:
        self.home_file(".config/caramos/input-method", "own\n").chmod(0)
        self.assertEqual(["killall ibus-daemon", "fcitx5 -d --replace"], self.run_program())
        self.fresh_home()
        (self.home / ".config/caramos/input-method").mkdir(parents=True)
        self.assertEqual(["killall ibus-daemon", "fcitx5 -d --replace"], self.run_program())

    def test_no_room_for_a_file(self) -> None:
        # cp leaves what fitted. At the next login that would count as the person's own.
        for name, stub in (("cp", 'for last; do :; done\nprintf half >"$last"\nexit 1\n'), ("mv", "exit 1\n")):
            with self.subTest(name):
                self.fresh_home()
                self.program(self.bin / name, "#!/bin/sh\n" + stub)
                self.assertEqual(["killall ibus-daemon", "fcitx5 -d"], self.run_program())
                self.assertEqual({}, self.there())
                (self.bin / name).unlink()
                self.assertEqual(["killall ibus-daemon", "fcitx5 -d --replace"], self.run_program())
                self.assertEqual(self.ours(), self.there())

    def test_the_empty_files_that_a_full_drive_leaves(self) -> None:
        """TC-HO-07b, 24/12/2026: Fcitx saved its profile on a drive with no byte left, and the account typed no
        Vietnamese any more, also once there was room."""
        dirs = self.tmp / "dirs"
        self.program(self.bin / "fcitx5", f'#!/bin/sh\necho "fcitx5 $*" >>"$DAEMONS"\nprintf %s "${{XDG_CONFIG_DIRS-}}" >"{dirs}"\n')
        self.environ.pop("XDG_CONFIG_DIRS", None)
        for name in self.FILES[:3]:
            self.home_file(name, "")
        self.home_file(self.FILES[3], "")  # who empties this one switches it off
        # Still no room: the empty files go, and Fcitx reads the defaults where they are.
        self.program(self.bin / "cp", "#!/bin/sh\nexit 1\n")
        self.assertEqual(["killall ibus-daemon", "fcitx5 -d"], self.run_program())
        self.assertEqual({self.FILES[3]: b""}, self.there())
        self.assertEqual(f"{self.root}/etc/skel/.config:/etc/xdg", dirs.read_text())
        # Room again.
        (self.bin / "cp").unlink()
        self.assertEqual(["killall ibus-daemon", "fcitx5 -d --replace"], self.run_program())
        self.assertEqual(self.ours() | {self.FILES[3]: b""}, self.there())
        self.assertEqual("", dirs.read_text())
        # A link stays, also one to an empty file.
        self.fresh_home()
        self.home_file("dotfiles/profile", "")
        (self.home / ".config/fcitx5").mkdir(parents=True)
        (self.home / ".config/fcitx5/profile").symlink_to("../../dotfiles/profile")
        self.run_program()
        self.assertTrue((self.home / ".config/fcitx5/profile").is_symlink())

    def test_folder_that_cannot_be_written_in(self) -> None:
        for name, added in ((".config/fcitx5", 1), (".config/fcitx5/conf", 3), (".config/environment.d", 3),
                            (".config", 0)):
            with self.subTest(name=name):
                self.fresh_home()
                (self.home / name).mkdir(parents=True)
                (self.home / name).chmod(0o500)
                self.assertEqual(["killall ibus-daemon", "fcitx5 -d --replace" if added else "fcitx5 -d"],
                                 self.run_program())
                self.assertEqual(added, len(self.there()))
        self.fresh_home()

    # The second look (gate 14x, 24/12/2026: one login in about 26 came up without Fcitx, cause not found). pgrep
    # answers from FCITX_RUNS and IBUS_RUNS, 0 for "running".
    LOOKING_PGREP = """#!/bin/sh
for last; do :; done
case $last in
  fcitx5) exit "${FCITX_RUNS:-1}" ;;
  ibus-daemon) exit "${IBUS_RUNS:-1}" ;;
esac
exit 1
"""

    def look_again(self, session: int | None = None, **running: str) -> list[str]:
        """The second look by itself, as the login program starts it later; `session` is the session manager's pid."""
        self.program(self.bin / "pgrep", self.LOOKING_PGREP)
        Path(self.environ["DAEMONS"]).unlink(missing_ok=True)
        done = subprocess.run([str(self.root / LOGIN_PROGRAM), "--look-again", str(session or os.getpid())],
                              env=self.environ | running, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=60)
        self.assertEqual((0, "", ""), (done.returncode, done.stdout, done.stderr))
        return self.daemons()

    def test_second_look_starts_fcitx_once_when_it_is_gone(self) -> None:
        shutil.copytree(COMMON / "etc/skel", self.home, dirs_exist_ok=True)
        before = self.there()
        self.assertEqual(["logger -t caramos-fcitx5-lotus-enable -- Fcitx 5 was not running 20 s after the login: "
                          "started it again", "fcitx5 -d"], self.look_again())
        self.assertEqual(before, self.there(), "it writes no file of the account")

    def test_second_look_leaves_a_running_fcitx(self) -> None:
        self.assertEqual([], self.look_again(FCITX_RUNS="0"))

    def test_second_look_never_starts_a_second_engine(self) -> None:
        # The person started IBus in the meantime: that is their choice.
        self.assertEqual([], self.look_again(IBUS_RUNS="0"))

    def test_second_look_after_the_session_ended(self) -> None:
        gone = subprocess.run(["sh", "-c", "echo $$"], capture_output=True, text=True, check=True)
        self.assertEqual([], self.look_again(int(gone.stdout)))

    def test_second_look_while_the_computer_is_converted(self) -> None:
        for mark in ("var/lib/caramos/converting", "run/caramos-convert/converted"):
            with self.subTest(mark):
                self.system_file(mark, "")
                self.assertEqual([], self.look_again())
                (self.root / mark).unlink()

    def test_second_look_of_an_account_with_its_own_input_method(self) -> None:
        # `own` went through Fcitx's own start above; this look is for CaramOS's Fcitx only.
        self.home_file(".config/caramos/input-method", "own\n")
        self.assertEqual([], self.look_again())

    def test_login_arranges_one_second_look(self) -> None:
        """A good login: the look finds Fcitx and does nothing more. A bad one: Fcitx starts once more."""
        self.program(self.bin / "sleep", STARTED)
        for runs, later in (("0", []), ("1", ["logger -t caramos-fcitx5-lotus-enable -- Fcitx 5 was not running 20 s "
                                              "after the login: started it again", "fcitx5 -d"])):
            with self.subTest(fcitx_runs_later=runs):
                self.fresh_home()
                shutil.copytree(COMMON / "etc/skel", self.home, dirs_exist_ok=True)
                self.program(self.bin / "pgrep", self.LOOKING_PGREP)
                Path(self.environ["DAEMONS"]).unlink(missing_ok=True)
                subprocess.run([str(self.root / LOGIN_PROGRAM)], env=self.environ | {"FCITX_RUNS": runs},
                               stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=60)
                expected = ["killall ibus-daemon", *([] if runs == "0" else ["fcitx5 -d"]), "sleep 20", *later]
                for _ in range(100):
                    if len(self.daemons()) >= len(expected):
                        break
                    time.sleep(0.05)
                time.sleep(0.2)
                self.assertEqual(expected, self.daemons())

    def test_link_that_leads_nowhere_stays(self) -> None:
        # Dotfiles on a disk that is not there yet.
        (self.home / ".config/fcitx5").mkdir(parents=True)
        link = self.home / ".config/fcitx5/profile"
        link.symlink_to("/nonexistent/profile")
        self.assertEqual(["killall ibus-daemon", "fcitx5 -d --replace"], self.run_program())
        self.assertEqual("/nonexistent/profile", os.readlink(link))
        self.assertEqual({name: text for name, text in self.ours().items() if name != ".config/fcitx5/profile"},
                         self.there())


class ProfileTests(unittest.TestCase):
    """with_lotus: the profile of Fcitx 5."""

    def assert_becomes(self, expected: str, text: str) -> None:
        self.assertEqual(expected, input_method.with_lotus(text))
        self.assertEqual(expected or "", input_method.with_lotus(expected), "a second time")

    def test_replaced(self) -> None:
        for name in ("unikey", "bamboo"):
            with self.subTest(name=name):
                self.assert_becomes(fcitx5_profile("keyboard-us", "lotus"), fcitx5_profile("keyboard-us", name))
        self.assert_becomes(fcitx5_profile("keyboard-us", "lotus", "mozc", default="mozc"),
                            fcitx5_profile("keyboard-us", "unikey", "mozc", default="mozc"))

    def test_both_become_one(self) -> None:
        # Fcitx reads the items by number until one is missing.
        self.assert_becomes(fcitx5_profile("keyboard-us", "lotus", "pinyin", default="lotus"),
                            fcitx5_profile("keyboard-us", "bamboo", "unikey", "pinyin", default="unikey"))

    def test_added(self) -> None:
        text = fcitx5_profile("keyboard-fr", default="keyboard-fr")
        expected = fcitx5_profile("keyboard-fr", "lotus").replace("# Name\nName=lotus\n# Layout\n", "Name=lotus\n")
        self.assert_becomes(expected, text)
        empty = "[Groups/0]\nName=Default\n"
        self.assert_becomes("[Groups/0]\nDefaultIM=lotus\nName=Default\n\n[Groups/0/Items/0]\nName=lotus\nLayout=\n",
                            empty)

    def test_added_to_the_group_in_use(self) -> None:
        other = "[Groups/1]\nName=Work\nDefaultIM=mozc\n\n[Groups/1/Items/0]\nName=mozc\nLayout=\n\n"
        first = fcitx5_profile("keyboard-us", default="keyboard-us", order="Work")
        text = first.replace("[GroupOrder]", other + "[GroupOrder]")
        result = input_method.with_lotus(text)
        self.assertEqual(text.replace(other, other + "[Groups/1/Items/1]\nName=lotus\nLayout=\n\n"), result)

    def test_every_group(self) -> None:
        second = fcitx5_profile("keyboard-us", "unikey").replace("Groups/0", "Groups/1").replace("Default\n", "B\n", 1)
        text = fcitx5_profile("bamboo").partition("[GroupOrder]")[0] + second
        self.assert_becomes(text.replace("unikey", "lotus").replace("bamboo", "lotus"), text)

    def test_many_items_keep_their_order(self) -> None:
        names = [f"keyboard-{number}" for number in range(10)] + ["bamboo", "pinyin", "unikey"]
        expected = [*names[:10], "lotus", "pinyin"]
        self.assert_becomes(fcitx5_profile(*expected, default="lotus"), fcitx5_profile(*names))

    def test_items_in_any_order(self) -> None:
        # The number counts, not the place in the file.
        items = ["[Groups/0/Items/1]\nName=unikey\n\n", "[Groups/0/Items/0]\nName=keyboard-us\n\n"]
        text = "[Groups/0]\nName=Default\nDefaultIM=unikey\n\n" + "".join(items)
        self.assert_becomes(text.replace("unikey", "lotus"), text)

    def test_not_a_profile(self) -> None:
        for text in ("", "garbage", "[GroupOrder]\n0=Default\n"):
            self.assertEqual("", input_method.with_lotus(text))


def signed(name: str) -> str:
    """~/.xinputrc as im-config writes it (write_config of im-config.common), with a signature that it accepts."""
    import hashlib

    head = f"# im-config(8) generated on Sat, 26 Dec 2026 22:20:00 +0700\nrun_im {name}\n"
    return head + f"# im-config signature: {hashlib.md5(head.encode()).hexdigest()}  -\n"


def im_config_owns(text: str) -> bool:
    """check_md5sum of im-config.common: the last line is the MD5 of the others. Without it im-config says "manually
    managed" and leaves the file alone, and Linux Mint's Input Method window shows "None"."""
    import hashlib

    *head, last = text.splitlines(keepends=True)
    return last.rstrip("\n") == f"# im-config signature: {hashlib.md5(''.join(head).encode()).hexdigest()}  -"


class ChosenInInputMethodTests(LoginCase):
    """lab-20, fault 4: IBus chosen in Linux Mint's Input Method window was lost at the next login, without a word, and
    the window showed "None" while Lotus ran."""

    def ibus_engine(self) -> None:
        engine = self.root / "usr/share/ibus/component/unikey.xml"
        engine.parent.mkdir(parents=True, exist_ok=True)
        engine.write_text("<component/>\n", encoding="utf-8")

    def new_account(self) -> None:
        self.fresh_home()
        shutil.copytree(COMMON / "etc/skel", self.home, dirs_exist_ok=True)

    def test_a_new_account_s_file_is_im_config_s(self) -> None:
        text = (COMMON / "etc/skel/.xinputrc").read_text(encoding="utf-8")
        self.assertTrue(im_config_owns(text), "im-config would not change it")
        self.assertEqual(["fcitx5"], re.findall(r"(?m)^run_im (\S+)$", text))
        system = Path("/usr/share/im-config/im-config.common")
        if system.exists():
            with tempfile.TemporaryDirectory() as tmp:
                rc = Path(tmp) / "xinputrc"
                rc.write_text(text, encoding="utf-8")
                check = subprocess.run(["sh", "-c", f". {system}; check_md5sum {rc}"], capture_output=True, check=False)
                self.assertEqual(0, check.returncode, "im-config of this computer")

    def test_ibus_chosen_then_lotus_again(self) -> None:
        self.ibus_engine()
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.new_account()
                self.assertEqual(CARAMOS, self.display_manager_login(shell))
                (self.home / ".xinputrc").write_text(signed("ibus"), encoding="utf-8")
                self.assertEqual(IBUS, self.display_manager_login(shell))
                for name in ENTRIES:
                    Path(self.environ["DAEMONS"]).unlink(missing_ok=True)
                    self.start_entry(self.login_entries()[name])
                    self.assertEqual([], self.daemons(), "Fcitx is not started, IBus is not stopped")
                self.assertFalse((self.home / ".config/environment.d/90-fcitx5-lotus.conf").exists())
                self.program(self.bin / "pgrep", "#!/bin/sh\nexit 1\n")
                Path(self.environ["DAEMONS"]).unlink(missing_ok=True)
                subprocess.run([str(self.root / LOGIN_PROGRAM), "--look-again", str(os.getpid())], env=self.environ,
                               stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=60)
                self.assertEqual([], self.daemons(), "nor 20 seconds later")
                # Back to Fcitx 5 in the same window.
                (self.home / ".xinputrc").write_text(signed("fcitx5"), encoding="utf-8")
                self.assertEqual(CARAMOS, self.display_manager_login(shell))
                self.assertEqual(["fcitx5 -d --replace"], self.run_login_program()[-1:])

    def test_ibus_without_an_input_method_is_no_choice(self) -> None:
        """An old file from Linux Mint's time, and IBus could not type Vietnamese: Lotus goes on."""
        self.new_account()
        (self.home / ".xinputrc").write_text(signed("ibus"), encoding="utf-8")
        self.assertEqual(CARAMOS, self.display_manager_login())
        self.assertIn("fcitx5 -d", " ".join(self.run_login_program()))

    def test_a_choice_that_nothing_starts_is_none(self) -> None:
        """The program chosen was removed since, or im-config, which starts it: Lotus stepped aside for nobody, and the
        account could not type Vietnamese at all."""
        self.new_account()
        for name, program in (("uim", "uim-xim"), ("hime", "hime")):
            with self.subTest(name=name):
                (self.home / ".xinputrc").write_text(signed(name), encoding="utf-8")
                self.assertEqual(CARAMOS, self.values())
                self.assertIn("fcitx5 -d", " ".join(self.run_login_program()))
                self.program(self.bin / program, STARTED)
                self.assertEqual({}, self.values())
                self.assertEqual([], self.run_login_program())
        self.ibus_engine()
        (self.home / ".xinputrc").write_text(signed("ibus"), encoding="utf-8")
        self.assertEqual({}, self.values())
        (self.root / "usr/bin/im-launch").unlink()
        self.assertEqual(CARAMOS, self.values())
        self.assertIn("fcitx5 -d", " ".join(self.run_login_program()))

    def values(self) -> dict[str, str]:
        """What /etc/profile.d/caramos-fcitx5.sh alone sets, in a shell as strict as Xsession's."""
        script = f'set -eu; . "{self.root / PROFILE_D}"; env'
        result = subprocess.run(["sh", "-c", script], env=self.environ, capture_output=True, text=True, check=True)
        lines = [line.partition("=") for line in result.stdout.splitlines()]
        return {name: value for name, _, value in lines if name in NAMES}

    def test_none_or_nothing_types_with_lotus(self) -> None:
        self.ibus_engine()
        for text in (signed("none"), signed("auto"), "", None):
            with self.subTest(text=text):
                self.new_account()
                if text is None:
                    (self.home / ".xinputrc").unlink()
                else:
                    (self.home / ".xinputrc").write_text(text, encoding="utf-8")
                self.assertIn("fcitx5 -d", " ".join(self.run_login_program()))

    def test_the_file_of_an_old_account_gets_signed(self) -> None:
        self.new_account()
        (self.home / ".xinputrc").write_text("run_im fcitx5\n", encoding="utf-8")
        self.run_login_program()
        self.assertEqual((COMMON / "etc/skel/.xinputrc").read_bytes(), (self.home / ".xinputrc").read_bytes())
        for other in ("run_im fcitx5 # mine\n", "run_im ibus\n"):
            with self.subTest(other=other):
                (self.home / ".xinputrc").write_text(other, encoding="utf-8")
                self.run_login_program()
                self.assertEqual(other, (self.home / ".xinputrc").read_text(encoding="utf-8"), "a person's file stays")

    def run_login_program(self) -> list[str]:
        Path(self.environ["DAEMONS"]).unlink(missing_ok=True)
        self.login_program()
        return self.daemons()


class ProfileFileTests(LoginCase):
    """/etc/profile.d/caramos-fcitx5.sh, which every login shell reads, also one without a desktop."""

    def read(self, *shell: str, **environ: str | None) -> tuple[str, dict[str, str]]:
        """What the shell says, and the variables after it."""
        env = {name: value for name, value in {**self.environ, **environ}.items() if value is not None}
        file = self.root / PROFILE_D
        result = subprocess.run([*shell, "-c", f". {shlex.quote(str(file))}; echo end; env"], env=env, text=True,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertTrue(result.stdout.startswith("end\n"), result.stdout)
        lines = [line.partition("=") for line in result.stdout.splitlines()]
        self.assertEqual([], [name for name, _, _ in lines if name.startswith("_caramos")], "exported")
        return result.stderr, {name: value for name, _, value in lines if name in NAMES}

    def test_profile_d_is_silent(self) -> None:
        word = self.home / ".config/caramos/input-method"
        for shell in (*SHELLS, ("sh", "-eu"), ("bash", "-eu")):
            for case in ("no home", "no file", "a folder in its place", "not readable", "empty", "no newline", "own"):
                with self.subTest(shell=shell, case=case):
                    self.fresh_home()
                    if case == "a folder in its place":
                        word.mkdir(parents=True)
                    elif case not in ("no home", "no file"):
                        text = {"own": "own\n", "no newline": "own", "not readable": "own\n"}.get(case, "")
                        self.home_file(".config/caramos/input-method", text)
                        word.chmod(0 if case == "not readable" else 0o600)
                    said, variables = self.read(*shell, HOME=None if case == "no home" else str(self.home))
                    self.assertEqual("", said)
                    self.assertEqual({} if case in ("own", "no newline") else CARAMOS, variables)

    def test_when_it_sets_nothing(self) -> None:
        for path in (self.root / "var/lib/caramos/converting", self.root / "run/caramos-convert/converted",
                     self.home / ".local/state/caramos/restore-mint-look"):
            with self.subTest(path=path.name):
                self.assertEqual(CARAMOS, self.read("sh")[1])
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
                self.assertEqual(("", {}), self.read("sh"))
                path.unlink()

    def test_the_snippet_starts_nothing_without_a_word(self) -> None:
        # TC-RUN-10: every login passes 98 too. The PATH holds no command.
        empty = self.tmp / "no-commands"
        empty.mkdir()
        shell = shutil.which("sh")
        for word in (None, "caramos\n", "own\n", "", "other\n"):
            with self.subTest(word=word):
                self.fresh_home()
                if word is not None:
                    self.home_file(".config/caramos/input-method", word)
                body = f". {self.root}/{PROFILE_D}; . {self.root}/{SNIPPETS}98caramos-input-method; echo end"
                result = subprocess.run([shell, "-e", "-c", body], env={**self.environ, "PATH": str(empty)}, text=True,
                                        capture_output=True, timeout=60)
                self.assertEqual((0, "end\n", ""), (result.returncode, result.stdout, result.stderr))


if __name__ == "__main__":
    unittest.main()
