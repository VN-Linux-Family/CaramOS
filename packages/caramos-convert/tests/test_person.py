"""Who sits at the computer, and the window in a unit of its own (plan-phase-3.md, Task 3; TC-CONV-13).

`loginctl`, `systemctl`, `systemd-run` and `runuser` are stand-ins on PATH: nothing here asks the real logind. Only
`test_window_has_a_unit_of_its_own` uses this computer's own user manager, when it has one."""

from __future__ import annotations

import json
import os
import shutil
import socket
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

from caramos_convert import person  # noqa: E402

# One session per seat state: the active one of seat0 is chosen by `ActiveSession`.
DESKTOP = {"Name": "lan", "User": "1000", "Class": "user", "Type": "x11", "Active": "yes", "Seat": "seat0",
           "Remote": "no", "Display": ":0"}
ENVIRONMENT = textwrap.dedent("""\
    DISPLAY=:0
    XAUTHORITY=/home/lan/.Xauthority
    XDG_RUNTIME_DIR=/run/user/1000
    DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
    XDG_CURRENT_DESKTOP=X-Cinnamon
    LANG=vi_VN.UTF-8
    HOME=/home/lan
    USER=lan
    PATH=/usr/local/bin:/usr/bin:/bin
    LD_PRELOAD=/home/lan/evil.so
    PYTHONPATH=/home/lan/py
    GTK_MODULES=evil
    SECRET_TOKEN=abc
    XDG_DATA_DIRS=$'/usr/share/cinnamon:/usr/share\\nx'
    """)


class Stubs:
    """A bin folder first on PATH, with the stand-ins and their data."""

    def __init__(self, tmp: Path) -> None:
        self.tmp, self.bin = tmp, tmp / "bin"
        self.bin.mkdir()
        self.calls = tmp / "calls"
        self.write("loginctl", f"""
            echo "loginctl $*" >> {self.calls}
            case "$1" in
              show-seat) cat {tmp}/active 2>/dev/null ;;
              show-user) cat "{tmp}/user-$2" 2>/dev/null || exit 1 ;;
              show-session) cat "{tmp}/session-$2" 2>/dev/null || exit 1 ;;
            esac
        """)
        self.write("systemctl", f"""
            echo "systemctl $*" >> {self.calls}
            [ -e {tmp}/environment ] && cat {tmp}/environment
        """)

    def write(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + textwrap.dedent(body), encoding="utf-8")
        path.chmod(0o755)

    def session(self, number: str, values: dict[str, str], *, active: bool = True) -> None:
        (self.tmp / f"session-{number}").write_text("".join(f"{key}={value}\n" for key, value in values.items()),
                                                    encoding="utf-8")
        if active:
            (self.tmp / "active").write_text(number + "\n", encoding="utf-8")

    def environment(self, text: str = ENVIRONMENT) -> None:
        (self.tmp / "environment").write_text(text, encoding="utf-8")

    def env(self) -> dict[str, str]:
        return {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"}


class PersonCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="person-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.stubs = Stubs(self.tmp)
        patcher = mock.patch.dict(os.environ, {"PATH": f"{self.stubs.bin}:{os.environ['PATH']}"})
        patcher.start()
        self.addCleanup(patcher.stop)


class FindTests(PersonCase):
    def test_active_seat_session(self) -> None:
        self.stubs.session("3", DESKTOP)
        self.stubs.environment()
        found = person.find(None)
        self.assertEqual((found.uid, found.name), (1000, "lan"))
        self.assertEqual(found.environment["DISPLAY"], ":0")
        self.assertEqual(found.environment["LANG"], "vi_VN.UTF-8")
        self.assertEqual(found.environment["XDG_DATA_DIRS"], "/usr/share/cinnamon:/usr/share\nx")
        calls = (self.tmp / "calls").read_text(encoding="utf-8")
        self.assertIn("systemctl --user -M lan@ show-environment", calls)
        self.assertEqual(person.find(1000).name, "lan")
        for kind in ("wayland",):
            self.stubs.session("3", {**DESKTOP, "Type": kind})
            self.assertIsNotNone(person.find(None))

    def test_greeter_and_ssh_are_nobody(self) -> None:
        cases = {
            "greeter": {**DESKTOP, "Class": "greeter", "Name": "lightdm", "User": "113"},
            "tty": {**DESKTOP, "Type": "tty"},
            "inactive": {**DESKTOP, "Active": "no"},
            "ssh": {**DESKTOP, "Seat": "", "Type": "tty", "Remote": "yes"},
            "remote x11": {**DESKTOP, "Remote": "yes"},
            "root": {**DESKTOP, "User": "0", "Name": "root"},
        }
        for case, values in cases.items():
            with self.subTest(case=case):
                self.stubs.session("5", values)
                self.assertIsNone(person.find(None))
        with self.subTest(case="no active session"):
            (self.tmp / "active").write_text("\n", encoding="utf-8")
            self.assertIsNone(person.find(None))

    def test_other_person_asked(self) -> None:
        """Somebody installed over ssh: the window does not open on the screen of the one at the computer."""
        self.stubs.session("3", DESKTOP)
        self.assertIsNone(person.find(1001))
        self.assertIsNotNone(person.find(1000))

    def test_session_from_afar_of_the_one_who_asked(self) -> None:
        """conv-home: over xrdp the password was asked, and then no window and no word came."""
        self.stubs.session("c3", {**DESKTOP, "Seat": "", "Display": ":10"}, active=False)
        self.stubs.session("7", {**DESKTOP, "Seat": "", "Type": "tty", "Display": ""}, active=False)
        (self.tmp / "user-1000").write_text("7 c3\n", encoding="utf-8")
        self.assertIsNone(person.find(None), "nobody asked: no window on a screen far away")
        self.assertIsNone(person.find(1001))
        self.assertEqual(person.find(1000).uid, 1000)

    def test_environment_without_a_user_manager(self) -> None:
        self.stubs.session("3", DESKTOP)
        found = person.find(None)
        self.assertEqual(found.environment["DISPLAY"], ":0")
        self.assertEqual(found.environment["XDG_RUNTIME_DIR"], "/run/user/1000")
        self.assertEqual(found.environment["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/run/user/1000/bus")
        self.assertEqual(found.environment["USER"], "lan")

    def test_language_without_a_user_manager(self) -> None:
        """M2 of the review: the computer's own language, then the engine's; never English by default."""
        self.stubs.session("3", DESKTOP)
        system = self.tmp / "locale"
        system.write_text('# set by the installer\nLANG="vi_VN.UTF-8"\nLANGUAGE=\n', encoding="utf-8")
        with mock.patch.object(person, "SYSTEM_LOCALE", system), mock.patch.dict(os.environ, {"LANG": "en_US.UTF-8"}):
            self.assertEqual(person.find(None).environment["LANG"], "vi_VN.UTF-8")
            system.unlink()
            self.assertEqual(person.find(None).environment["LANG"], "en_US.UTF-8")
            self.stubs.environment("LANG=fr_FR.UTF-8\n")
            self.assertEqual(person.find(None).environment["LANG"], "fr_FR.UTF-8")


class WindowCommandTests(PersonCase):
    def stand_in(self) -> Path:
        """A window that writes its environment and its user to a file."""
        program = self.tmp / "window"
        program.write_text(textwrap.dedent(f"""\
            import json, os, sys
            with open({str(self.tmp / 'seen.json')!r}, "w") as out:
                json.dump({{"env": dict(os.environ), "path": sys.path, "flags": sys.flags.isolated}}, out)
            """), encoding="utf-8")
        return program

    def test_environment_is_a_short_list(self) -> None:
        """LD_PRELOAD of the person's manager, and the engine's own variables, never reach the window."""
        self.stubs.session("3", DESKTOP)
        self.stubs.environment()
        self.stubs.write("systemd-run", f"""
            echo "systemd-run $*" >> {self.tmp}/calls
            while [ $# -gt 0 ]; do case "$1" in --*) shift ;; *) break ;; esac; done
            exec "$@"
        """)
        self.stubs.write("runuser", f"""
            echo "runuser $*" >> {self.tmp}/calls
            [ "$1" = -u ] && [ "$3" = -- ] || exit 9
            shift 3
            exec "$@"
        """)
        found = person.find(None)
        self.assertLessEqual(set(found.environment), set(person.KEEP))
        with mock.patch.dict(os.environ, {"ENGINE_SECRET": "x"}):
            process = person.open_window(found, self.stand_in())
            process.communicate(timeout=30)
        self.assertEqual(process.returncode, 0)
        seen = json.loads((self.tmp / "seen.json").read_text(encoding="utf-8"))
        self.assertLessEqual(set(seen["env"]) - {"PWD", "LC_CTYPE", "SHLVL", "_"}, set(person.KEEP))
        self.assertNotIn("LD_PRELOAD", seen["env"])
        self.assertNotIn("ENGINE_SECRET", seen["env"])
        self.assertEqual(seen["env"]["LANG"], "vi_VN.UTF-8")
        self.assertEqual(seen["flags"], 1)
        calls = (self.tmp / "calls").read_text(encoding="utf-8")
        self.assertIn("runuser -u lan -- env -i ", calls)

    def test_window_has_a_unit_of_its_own(self) -> None:
        """The command begins with systemd-run --scope. Where a user manager runs, a oneshot unit opens a stand-in
        in a scope, the unit ends, and the stand-in still answers."""
        command = person.window_command(person.Person(1000, "lan", {"DISPLAY": ":0"}))
        self.assertEqual(command[:2], ["systemd-run", "--scope"])
        self.assertIn("--collect", command)
        unit = next(part for part in command if part.startswith("--unit="))
        self.assertRegex(unit, r"^--unit=caramos-convert-window-[0-9a-f]{8}\.scope$")
        self.assertEqual(command[command.index(unit) + 1:command.index(unit) + 5], ["runuser", "-u", "lan", "--"])
        self.assertEqual(command[-3:], [person.PYTHON, "-I", str(person.WINDOW)])
        self.assertNotEqual(person.window_command(person.Person(1000, "lan", {}))[4], unit)

        os.environ["PATH"] = os.environ["PATH"].split(":", 1)[1]
        if shutil.which("systemd-run") is None or subprocess.run(
                ["systemctl", "--user", "is-system-running"], capture_output=True, text=True,
                check=False).stdout.strip() not in ("running", "degraded"):
            self.skipTest("no user manager here (GitHub's runners have none)")
        stand_in = self.tmp / "stand-in.py"
        sock = self.tmp / "answer.sock"
        stand_in.write_text(textwrap.dedent(f"""\
            import socket
            server = socket.socket(socket.AF_UNIX)
            server.bind({str(sock)!r})
            server.listen(1)
            server.settimeout(60)
            connection, _ = server.accept()
            connection.sendall(b"still here")
            connection.close()
            """), encoding="utf-8")
        starter = self.tmp / "starter.py"
        starter.write_text(textwrap.dedent(f"""\
            import subprocess, sys
            sys.path.insert(0, {str(SRC)!r})
            from caramos_convert import person
            command = person.scope_command([sys.executable, "-I", {str(stand_in)!r}], user=True)
            open({str(self.tmp / 'unit')!r}, "w").write(command[4][len("--unit="):])
            subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            import os, time
            deadline = time.monotonic() + 30
            while not os.path.exists({str(sock)!r}) and time.monotonic() < deadline:
                time.sleep(0.1)
            """), encoding="utf-8")
        done = subprocess.run(["systemd-run", "--user", "--quiet", "--wait", "--collect", "-p", "Type=oneshot",
                               sys.executable, "-I", str(starter)], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        scope = (self.tmp / "unit").read_text(encoding="utf-8")
        self.addCleanup(subprocess.run, ["systemctl", "--user", "stop", scope], capture_output=True)
        deadline = time.monotonic() + 30
        while not sock.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        client = socket.socket(socket.AF_UNIX)
        client.settimeout(10)
        client.connect(str(sock))
        self.assertEqual(client.recv(64), b"still here")
        client.close()


if __name__ == "__main__":
    unittest.main()
