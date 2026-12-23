"""The desktop of a session that was started without its name: /etc/X11/Xsession.d/55caramos-desktop-session (plan-phase-3
Task 11b; W15 of the runs of Task 11).

xrdp's startwm.sh runs /etc/X11/Xsession with neither DESKTOP_SESSION nor XDG_CURRENT_DESKTOP. Xsession(5) sources the
snippets in one shell, with `set -e`, after 50x11-common_determine-startup has put what starts into $STARTUP. Each test runs
a copy whose x-session-manager is a link of the test, sourced by a small script under `sh -e` (Debian's Xsession) and
bash (LightDM's lightdm-session), which then asks a child process what it was given.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
SNIPPETS = PACKAGE_DIR / "payload/caramos-settings-common/etc/X11/Xsession.d"
SNIPPET = SNIPPETS / "55caramos-desktop-session"
USER_STEPS = SNIPPETS / "97caramos-user-steps"
SHELLS = (("/bin/sh", "-e"), ("/bin/bash",), ("/bin/bash", "-e"))
WRAPPER = """set -- one "two words"
. "$SNIPPET"
printf '%s|%s|%s\\n' "$#" "$1" "$2" >"$OUT"
/bin/sh -c 'printf "%s|%s\\n" "${DESKTOP_SESSION-unset}" "${XDG_CURRENT_DESKTOP-unset}"' >>"$OUT"
set | /bin/grep '^_caramos_' >>"$OUT" || :
"""


class SessionDesktopTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="session-desktop-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.manager = self.bin / "x-session-manager"
        text = SNIPPET.read_text(encoding="utf-8")
        line = "_caramos_ds_manager=/usr/bin/x-session-manager\n"
        self.assertEqual(1, text.count(line))
        self.snippet = self.tmp / "55caramos-desktop-session"
        self.snippet.write_text(text.replace(line, f"_caramos_ds_manager={self.manager}\n"), encoding="utf-8")
        self.wrapper = self.tmp / "wrapper.sh"
        self.wrapper.write_text(WRAPPER, encoding="utf-8")
        self.out = self.tmp / "out"

    def program(self, name: str) -> Path:
        path = self.bin / name
        path.write_text("#!/bin/sh\n", encoding="utf-8")
        path.chmod(0o755)
        return path

    def manager_leads_to(self, name: str) -> None:
        """x-session-manager as update-alternatives makes it: a link to /etc/alternatives, which links to the program."""
        alternative = self.tmp / "alternatives/x-session-manager"
        alternative.parent.mkdir(exist_ok=True)
        alternative.unlink(missing_ok=True)
        alternative.symlink_to(self.program(name))
        self.manager.unlink(missing_ok=True)
        self.manager.symlink_to(alternative)

    def script(self, name: str, text: str, mode: int = 0o644) -> Path:
        path = self.home / name
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)
        return path

    def session(self, startup: str | None, shell: tuple[str, ...] = SHELLS[0], path: str | None = None,
                **environ: str) -> tuple[str, str]:
        """(DESKTOP_SESSION, XDG_CURRENT_DESKTOP) of the session's child; "unset" for one that is not there. Asserts that
        the session went on with its arguments and kept no variable of the snippet."""
        env = {"HOME": str(self.home), "PATH": path if path is not None else f"{self.bin}:/usr/bin:/bin",
               "SNIPPET": str(self.snippet), "OUT": str(self.out), **environ}
        if startup is not None:
            env["STARTUP"] = startup
        self.out.unlink(missing_ok=True)
        result = subprocess.run([*shell, str(self.wrapper)], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual((0, ""), (result.returncode, result.stderr))
        lines = self.out.read_text(encoding="utf-8").splitlines()
        self.assertEqual("2|one|two words", lines[0])
        self.assertEqual(2, len(lines), lines[2:])
        name, current = lines[1].split("|")
        return name, current

    def test_x_session_manager(self) -> None:
        # xrdp with no ~/.xsession: Xsession starts the system's session manager.
        for program, name in (("cinnamon-session", "cinnamon"), ("xfce4-session", "xfce"), ("startxfce4", "xfce"),
                              ("cinnamon-session-cinnamon2d", "cinnamon")):
            self.manager_leads_to(program)
            for shell in SHELLS:
                with self.subTest(program=program, shell=shell):
                    self.assertEqual((name, "unset"), self.session("x-session-manager", shell))
                    self.assertEqual((name, "unset"), self.session(str(self.manager), shell))

    def test_another_desktop_gets_nothing(self) -> None:
        for program in ("gnome-session", "mate-session", "openbox-session", "lxqt-session"):
            with self.subTest(program=program):
                self.manager_leads_to(program)
                self.assertEqual(("unset", "unset"), self.session("x-session-manager"))
        self.assertEqual(("unset", "unset"), self.session("x-window-manager"))
        self.assertEqual(("unset", "unset"), self.session("/usr/bin/x-terminal-emulator"))

    def test_a_session_with_a_name_is_left_alone(self) -> None:
        self.manager_leads_to("xfce4-session")
        for environ, expected in (({"DESKTOP_SESSION": "cinnamon"}, ("cinnamon", "unset")),
                                  ({"DESKTOP_SESSION": "ubuntu"}, ("ubuntu", "unset")),
                                  ({"XDG_CURRENT_DESKTOP": "X-Cinnamon"}, ("unset", "X-Cinnamon")),
                                  ({"XDG_CURRENT_DESKTOP": "GNOME"}, ("unset", "GNOME")),
                                  ({"DESKTOP_SESSION": "xfce", "XDG_CURRENT_DESKTOP": "XFCE"}, ("xfce", "XFCE"))):
            with self.subTest(environ=environ):
                self.assertEqual(expected, self.session("x-session-manager", **environ))
        # An empty one counts as missing, as in the other snippets.
        self.assertEqual(("xfce", ""), self.session("x-session-manager", DESKTOP_SESSION="", XDG_CURRENT_DESKTOP=""))

    def test_a_program_that_a_display_manager_named(self) -> None:
        self.assertEqual(("cinnamon", "unset"), self.session("cinnamon-session-cinnamon"))
        self.assertEqual(("xfce", "unset"), self.session("/usr/bin/startxfce4"))
        self.assertEqual(("unset", "unset"), self.session("/usr/bin/gnome-session --session=ubuntu"))

    def test_the_persons_xsession(self) -> None:
        # 50x11-common_determine-startup: the script itself when it can be run, else "$SHELL script".
        self.manager_leads_to("cinnamon-session")
        for text, name in (("#!/bin/sh\nexec startxfce4\n", "xfce"),
                           ("xfce4-session", "xfce"),
                           ("# not cinnamon any more\nexport LANG=vi_VN.UTF-8\n/usr/bin/xfce4-session\n", "xfce"),
                           ("exec cinnamon-session-cinnamon  # was xfce\n", "cinnamon"),
                           ("#!/bin/sh\nexec dbus-run-session -- cinnamon-session\n", "cinnamon"),
                           ("exec cinnamon\n", "cinnamon"),
                           ("/usr/bin/cinnamon --replace  # was xfce\n", "cinnamon"),
                           ("xfce4-power-manager &\nstartxfce4 --with-ck-launch\n", "xfce"),
                           ("exec openbox-session\n", "unset"),
                           # Another session with a program of Xfce or Cinnamon in it.
                           ("xfce4-power-manager &\nxfce4-terminal &\nexec i3\n", "unset"),
                           ("cinnamon-settings &\nxterm -T 'my cinnamon' &\nexec mate-session\n", "unset"),
                           ("alias out=xfce4-session-logout\nexec openbox-session\n", "unset"),
                           ("", "unset")):
            for mode, startup in ((0o755, "{file}"), (0o644, "sh {file}"), (0o644, "/bin/bash {file}")):
                with self.subTest(text=text, startup=startup):
                    file = self.script(".xsession", text, mode)
                    self.assertEqual((name, "unset"), self.session(startup.format(file=file)))
        # ~/.Xsession, the other name Xsession looks for.
        file = self.script(".Xsession", "startxfce4\n")
        self.assertEqual(("xfce", "unset"), self.session(f"sh {file}"))

    def test_xclients(self) -> None:
        file = self.script(".xsession", "#!/bin/sh\n[ -x ~/.Xclients ] && exec ~/.Xclients\nexec xterm\n", 0o755)
        self.script(".Xclients", "#!/bin/sh\nexec xfce4-session\n", 0o755)
        self.assertEqual(("xfce", "unset"), self.session(str(file)))
        # Only when the script runs it.
        file = self.script(".xsession", "exec xterm\n", 0o755)
        self.assertEqual(("unset", "unset"), self.session(str(file)))

    def test_long_scripts_are_read_up_to_200_lines(self) -> None:
        file = self.script(".xsession", "true\n" * 199 + "startxfce4\n")
        self.assertEqual(("xfce", "unset"), self.session(f"sh {file}"))
        file = self.script(".xsession", "true\n" * 200 + "startxfce4\n")
        self.assertEqual(("unset", "unset"), self.session(f"sh {file}"))

    def test_nothing_fails(self) -> None:
        # A link that leads nowhere, no readlink, a script that cannot be read, a folder, a FIFO, no STARTUP, no HOME.
        self.manager.symlink_to(self.tmp / "nowhere")
        self.assertEqual(("unset", "unset"), self.session("x-session-manager"))
        empty = self.tmp / "no-commands"
        empty.mkdir()
        self.assertEqual(("unset", "unset"), self.session("x-session-manager", path=str(empty)))
        if os.getuid() != 0:
            file = self.script(".xsession", "startxfce4\n", 0o000)
            self.assertEqual(("unset", "unset"), self.session(f"sh {file}"))
        (self.home / ".xsession").unlink()
        (self.home / ".xsession").mkdir()
        self.assertEqual(("unset", "unset"), self.session(str(self.home / ".xsession")))
        os.rmdir(self.home / ".xsession")
        os.mkfifo(self.home / ".xsession")
        self.assertEqual(("unset", "unset"), self.session(str(self.home / ".xsession")))
        self.assertEqual(("unset", "unset"), self.session(None))
        self.assertEqual(("unset", "unset"), self.session(""))

    def test_the_runner_then_knows_the_desktop(self) -> None:
        # 97caramos-user-steps, sourced after it in the same shell, starts the runner for this desktop.
        root = self.tmp / "root"
        calls = self.tmp / "calls"
        runner = root / "usr/lib/caramos/user-steps"
        runner.parent.mkdir(parents=True)
        runner.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >>"$CALLS"\n', encoding="utf-8")
        runner.chmod(0o755)
        text = USER_STEPS.read_text(encoding="utf-8")
        for path in ("/usr/lib/caramos/user-steps", "/usr/share/caramos/user-steps", "/var/lib/caramos/",
                     "/run/caramos-convert/", "/etc/X11/Xsession.d/"):
            text = text.replace(f"={path}", f"={root}{path}")
        user_steps = self.tmp / "97caramos-user-steps"
        user_steps.write_text(text, encoding="utf-8")
        self.wrapper.write_text(WRAPPER.replace('. "$SNIPPET"\n', f'. "$SNIPPET"\n. {user_steps}\n'), encoding="utf-8")
        for program, name in (("cinnamon-session", "cinnamon"), ("xfce4-session", "xfce")):
            with self.subTest(program=program):
                self.manager_leads_to(program)
                calls.unlink(missing_ok=True)
                self.assertEqual((name, "unset"), self.session("x-session-manager", CALLS=str(calls)))
                self.assertEqual([name], calls.read_text(encoding="utf-8").splitlines())
        self.manager_leads_to("gnome-session")
        calls.unlink()
        self.session("x-session-manager", CALLS=str(calls))
        self.assertFalse(calls.exists())


if __name__ == "__main__":
    unittest.main()
