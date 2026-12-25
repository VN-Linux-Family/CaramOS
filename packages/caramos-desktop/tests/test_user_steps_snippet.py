"""The login snippet /etc/X11/Xsession.d/97caramos-user-steps (Task 10; TC-RUN-10, TC-RUN-15, TC-MS-15).

Xsession(5) sources it with `set -e`. Each test runs a copy whose paths (the runner, the steps folder, accounts.json,
the conversion's journal and mark) point into a temporary root, sourced by a small script under `sh -e` that sets
arguments first and prints them afterwards. The runner is a stub that records its call: the snippet's only job is to
decide whether to start it.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from fakepkg import SERIES
from harness import debs, ota_deb, require_strace, require_tools

PACKAGE_DIR = Path(__file__).resolve().parents[1]
SNIPPET = PACKAGE_DIR / "payload/caramos-settings-common/etc/X11/Xsession.d/97caramos-user-steps"
# CaramOS Xfce's own bars (caramos-settings-xfce).
XFCE_BARS = "/usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"
ID = "0f2c1d6e-6a0b-4d5e-9a57-0d3c8f3f9b11"
# The sample of S7, as the handover writes it (json.dumps(..., indent=1)).
SAMPLE = {
    "schema": 1,
    "id": ID,
    "system": "handover",
    "recorded_at": "2027-01-10T08:00:00+07:00",
    "baseline": {"cinnamon": 4, "xfce": 4},
    "accounts": {"1000": {"user": "lan", "mode": "handover"}},
}
WRAPPER = """set -- one "two words"
. "$SNIPPET"
printf '%s|%s|%s\\n' "$#" "$1" "$2" >"$OUT"
"""
RUNNER_STUB = """#!/bin/sh
printf '%s\\n' "$*" >>"$CALLS"
{extra}
"""


class SnippetCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="user-steps-snippet-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "root"
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.runner = self.root / "usr/lib/caramos/user-steps"
        self.steps = self.root / "usr/share/caramos/user-steps"
        self.accounts = self.root / "var/lib/caramos/accounts.json"
        self.steps.mkdir(parents=True)
        self.calls = self.tmp / "calls"
        self.out = self.tmp / "out"
        self.make_runner()
        text = SNIPPET.read_text(encoding="utf-8")
        for name, path in (("runner", "usr/lib/caramos/user-steps"), ("steps", "usr/share/caramos/user-steps"),
                           ("accounts", "var/lib/caramos/accounts.json"), ("journal", "var/lib/caramos/converting"),
                           ("mark", "run/caramos-convert/converted")):
            line = f"_caramos_us_{name}=/{path}\n"
            self.assertEqual(1, text.count(line), line)
            text = text.replace(line, f"_caramos_us_{name}={self.root / path}\n")
        self.snippet = self.tmp / "97caramos-user-steps"
        self.snippet.write_text(text, encoding="utf-8")
        self.wrapper = self.tmp / "wrapper.sh"
        self.wrapper.write_text(WRAPPER, encoding="utf-8")

    def make_runner(self, extra: str = "") -> None:
        self.runner.parent.mkdir(parents=True, exist_ok=True)
        self.runner.write_text(RUNNER_STUB.format(extra=extra), encoding="utf-8")
        self.runner.chmod(0o755)

    def add_step(self, name: str) -> None:
        (self.steps / name).write_text("def run(session):\n    pass\n", encoding="utf-8")

    def stamp(self, text: str) -> None:
        path = self.home / ".local/state/caramos/user-steps"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def write_accounts(self, data: dict | None = None) -> None:
        self.accounts.parent.mkdir(parents=True, exist_ok=True)
        self.accounts.write_text(json.dumps(data or SAMPLE, indent=1) + "\n", encoding="utf-8")

    def login(self, *, session: str = "cinnamon", current: str = "", path: str | None = None,
              environ: dict | None = None) -> subprocess.CompletedProcess:
        """One login: the wrapper under `sh -e`. Asserts that the login went on with its arguments."""
        self.calls.unlink(missing_ok=True)
        self.out.unlink(missing_ok=True)
        env = {"HOME": str(self.home), "PATH": path if path is not None else "/usr/bin:/bin",
               "DESKTOP_SESSION": session, "SNIPPET": str(self.snippet), "OUT": str(self.out),
               "CALLS": str(self.calls)}
        if current:
            env["XDG_CURRENT_DESKTOP"] = current
        env.update(environ or {})
        result = subprocess.run(["/bin/sh", "-e", str(self.wrapper)], env=env, capture_output=True, text=True,
                                timeout=120)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("2|one|two words\n", self.out.read_text(encoding="utf-8"))
        return result

    def runner_calls(self) -> list[str]:
        return self.calls.read_text(encoding="utf-8").splitlines() if self.calls.exists() else []


class SnippetTests(SnippetCase):
    def test_up_to_date_login_starts_nothing(self) -> None:
        # RUN-10: an account that is up to date: no process at all. The PATH holds no command, so any command the
        # snippet started would fail with a message on stderr; and the stub runner would leave its call.
        self.add_step("0001-all-a.py")
        self.add_step("0002-cinnamon-b.py")
        self.add_step("0003-xfce-c.py")
        self.write_accounts()
        self.stamp(f"xfce 1\ncinnamon 2\naccounts {ID}\n")
        empty = self.tmp / "no-commands"
        empty.mkdir()
        result = self.login(path=str(empty))
        self.assertEqual("", result.stderr + result.stdout)
        self.assertEqual([], self.runner_calls())
        # Under 200 ms: the best of five runs on a busy machine, the start of sh included.
        best = min(self._timed(str(empty)) for _ in range(5))
        self.assertLess(best, 0.2)

    def test_up_to_date_login_forks_nothing(self) -> None:
        # RUN-10, with strace where the machine allows it: no fork, no clone and no exec but sh's own, so also no
        # $( ) subshell.
        require_strace()
        self.add_step("0001-all-a.py")
        self.write_accounts()
        self.stamp(f"cinnamon 1\naccounts {ID}\n")
        trace = self.tmp / "trace"
        env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "DESKTOP_SESSION": "cinnamon",
               "SNIPPET": str(self.snippet), "OUT": str(self.out), "CALLS": str(self.calls)}
        subprocess.run(["strace", "-f", "-qq", "-e", "trace=fork,vfork,clone,clone3,execve", "-o", str(trace),
                        "/bin/sh", "-e", str(self.wrapper)], env=env, check=True, timeout=120)
        calls = [line for line in trace.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(1, len(calls), calls)
        self.assertIn('execve("/bin/sh"', calls[0])
        self.assertEqual([], self.runner_calls())

    def _timed(self, path: str) -> float:
        started = time.monotonic()
        self.login(path=path)
        return time.monotonic() - started

    def test_password_login_runs_new_step(self) -> None:
        # RUN-15: no queue file of caramos-ota, no automatic login: a new step still starts the runner.
        self.add_step("0001-all-a.py")
        self.add_step("0002-all-b.py")
        self.write_accounts()
        self.stamp(f"cinnamon 1\naccounts {ID}\n")
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())

    def test_no_stamp_starts_the_runner(self) -> None:
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())
        self.stamp("xfce 0\n")
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())
        self.stamp("cinnamon x\n")
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())
        self.stamp("cinnamon 0")  # no newline at the end
        self.login()
        self.assertEqual([], self.runner_calls())

    def test_failed_step_in_the_stamp_starts_the_runner(self) -> None:
        self.add_step("0005-all-a.py")
        self.stamp("cinnamon 4 5 2\n")
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())

    def test_new_id_starts_the_runner_once(self) -> None:
        self.add_step("0001-all-a.py")
        self.add_step("0002-all-b.py")
        self.stamp("cinnamon 2\n")
        self.login()
        self.assertEqual([], self.runner_calls(), "no accounts.json: nothing to compare")
        self.write_accounts()
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())
        self.stamp("cinnamon 2\naccounts 7d1b2a44-0000-4c3e-8f00-111122223333\n")
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())
        self.stamp(f"cinnamon 2\naccounts {ID}\n")
        self.login()
        self.assertEqual([], self.runner_calls())
        # The handover's sample has "id" on its second line; one written with the id first counts too.
        self.accounts.write_text(json.dumps({"id": "abc-1", **{k: v for k, v in SAMPLE.items() if k != "id"}},
                                            indent=1), encoding="utf-8")
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())

    def test_conversion_tries_in_the_stamp(self) -> None:
        # A conversion that is not finished runs again; one that was given up (the runner then writes the other lines
        # too) starts nothing.
        self.add_step("0001-all-a.py")
        self.write_accounts()
        for stamp, calls in ((f"convert {ID} 1\n", ["cinnamon"]), (f"cinnamon 1\nconvert {ID} 2\n", ["cinnamon"]),
                             (f"cinnamon 1\nxfce 1\naccounts {ID}\nconvert {ID} 3\n", [])):
            with self.subTest(stamp=stamp):
                self.stamp(stamp)
                self.login()
                self.assertEqual(calls, self.runner_calls())

    def test_first_id_line_counts(self) -> None:
        # The id is the first `"id": "` line; a later one (deeper in the file) is not the file's id.
        self.add_step("0001-all-a.py")
        self.stamp(f"cinnamon 1\naccounts {ID}\n")
        self.write_accounts(dict(SAMPLE, note={"id": "later-id"}))
        self.assertIn('"id": "later-id"', self.accounts.read_text(encoding="utf-8"))
        self.login()
        self.assertEqual([], self.runner_calls())

    def test_real_runner_writes_the_new_id(self) -> None:
        # The real runner, then the snippet (A7): a stamped account with no newer step gets the id of a new
        # accounts.json into its stamp, so the next login starts no process.
        library = PACKAGE_DIR / "payload/caramos-settings-common/usr/lib/caramos"
        code = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
                "from caramos_user_steps.main import main; sys.exit(main(sys.argv[3:], root=Path(sys.argv[2])))")
        self.make_runner(f'exec {shlex.quote(sys.executable)} -IB -c {shlex.quote(code)} '
                         f'{shlex.quote(str(library))} {shlex.quote(str(self.root))} "$@"')
        self.add_step("0001-all-a.py")
        self.write_accounts()
        self.stamp("cinnamon 1\naccounts 7d1b2a44-0000-4c3e-8f00-111122223333\n")
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())
        self.assertEqual(f"cinnamon 1\naccounts 7d1b2a44-0000-4c3e-8f00-111122223333\naccounts {ID}\n",
                         (self.home / ".local/state/caramos/user-steps").read_text(encoding="utf-8"))
        self.login()
        self.assertEqual([], self.runner_calls())

    def test_removed_package(self) -> None:
        # The snippet is a conffile: it stays after a removal, and then does nothing.
        self.runner.unlink()
        result = self.login()
        self.assertEqual("", result.stderr + result.stdout)
        self.assertEqual([], self.runner_calls())
        self.make_runner()
        self.runner.chmod(0o644)
        result = self.login()
        self.assertEqual("", result.stderr + result.stdout)
        self.assertEqual([], self.runner_calls())

    def test_numbers_0009_and_0010(self) -> None:
        # 0009 and 0010 are nine and ten, not octal numbers (which would be an error in $(( )) or a wrong order).
        self.add_step("0009-all-a.py")
        self.add_step("0010-cinnamon-b.py")
        self.stamp("cinnamon 9\n")
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())
        self.stamp("cinnamon 10\n")
        result = self.login()
        self.assertEqual([], self.runner_calls())
        self.assertEqual("", result.stderr)
        self.stamp("cinnamon 0010\n")
        self.login()
        self.assertEqual([], self.runner_calls())
        self.stamp("cinnamon 0009\n")
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())

    def test_desktop_names(self) -> None:
        self.add_step("0001-all-a.py")
        self.add_step("0002-xfce-b.py")
        self.stamp("cinnamon 1\nxfce 1\n")
        cases = (("cinnamon", "", ["cinnamon"]), ("cinnamon2d", "", ["cinnamon"]), ("", "X-Cinnamon", ["cinnamon"]),
                 ("xfce", "", ["xfce"]), ("", "XFCE", ["xfce"]), ("Xfce Session", "", ["xfce"]))
        for session, current, expected in cases:
            with self.subTest(session=session, current=current):
                self.stamp("cinnamon 0\nxfce 0\n")
                self.login(session=session, current=current)
                self.assertEqual(expected, self.runner_calls())

    def test_other_session_ignored(self) -> None:
        self.add_step("0001-all-a.py")
        for session, current in (("gnome", "GNOME"), ("", ""), ("plasma", "KDE"), ("i3", "")):
            with self.subTest(session=session):
                result = self.login(session=session, current=current)
                self.assertEqual([], self.runner_calls())
                self.assertEqual("", result.stderr)

    def test_runner_failure_does_not_stop_the_login(self) -> None:
        self.make_runner("exit 1")
        self.login()
        self.assertEqual(["cinnamon"], self.runner_calls())
        self.make_runner("kill -9 $$")
        self.login()
        # A runner that hangs is stopped by the time limit (60 s in the file, 1 s in this copy).
        text = self.snippet.read_text(encoding="utf-8")
        self.assertEqual(1, text.count('timeout -k 5 60 "$_caramos_us_runner"'))
        self.snippet.write_text(text.replace("timeout -k 5 60 ", "timeout -k 1 1 "), encoding="utf-8")
        self.make_runner("sleep 30")
        started = time.monotonic()
        self.login()
        self.assertLess(time.monotonic() - started, 25)
        # One that ignores the stop signal (a step installed a handler) is killed a moment later.
        self.make_runner("trap '' TERM\nwhile :; do sleep 1; done")
        started = time.monotonic()
        self.login()
        self.assertLess(time.monotonic() - started, 25)

    def test_arguments_kept(self) -> None:
        # $# and $1 after the snippet are what they were before; the login() helper checks it for every case.
        self.add_step("0001-all-a.py")
        self.login()
        self.write_accounts()
        self.stamp(f"cinnamon 1\naccounts {ID}\n")
        self.login()
        self.assertEqual("2|one|two words\n", self.out.read_text(encoding="utf-8"))

    def test_no_variable_left(self) -> None:
        self.add_step("0001-all-a.py")
        self.write_accounts()
        self.wrapper.write_text(WRAPPER + 'set | grep -c "^_caramos_us_" >"$OUT.vars" || true\n', encoding="utf-8")
        self.login()
        self.assertEqual("0", Path(str(self.out) + ".vars").read_text(encoding="utf-8").strip())

    def test_unreadable_stamp_and_accounts(self) -> None:
        self.add_step("0001-all-a.py")
        self.write_accounts()
        self.stamp(f"cinnamon 1\naccounts {ID}\n")
        self.accounts.chmod(0)
        stamp = self.home / ".local/state/caramos/user-steps"
        stamp.chmod(0)
        if os.access(stamp, os.R_OK):
            self.skipTest("running as a user who reads anything")
        result = self.login()
        self.assertEqual("", result.stderr)
        self.assertEqual(["cinnamon"], self.runner_calls())
        stamp.unlink()
        stamp.mkdir()
        result = self.login()
        self.assertEqual("", result.stderr)

    def test_xdg_state_home(self) -> None:
        self.add_step("0001-all-a.py")
        state = self.tmp / "state"
        (state / "caramos").mkdir(parents=True)
        (state / "caramos/user-steps").write_text("cinnamon 1\n", encoding="utf-8")
        self.login(environ={"XDG_STATE_HOME": str(state)})
        self.assertEqual([], self.runner_calls())
        # A relative XDG_STATE_HOME does not count: the stamp in the home folder does.
        self.login(environ={"XDG_STATE_HOME": "relative"})
        self.assertEqual(["cinnamon"], self.runner_calls())
        self.stamp("cinnamon 1\n")
        relative = self.tmp / "relative/caramos"
        relative.mkdir(parents=True)
        (relative / "user-steps").write_text("cinnamon 0\n", encoding="utf-8")
        self.login(environ={"XDG_STATE_HOME": "relative"})
        self.assertEqual([], self.runner_calls())


class OrderTests(unittest.TestCase):
    def test_ms15_order_and_override(self) -> None:
        """TC-MS-15: from the built packages, 97caramos-user-steps comes after caramos-ota's 96 hooks, caramos-ota's
        hooks name nothing of caramos-desktop (but one file, below), and of two gschema overrides the zz_caramos one
        wins."""
        require_tools("dpkg-deb", "glib-compile-schemas", "gsettings")
        common = [deb for deb in debs() if deb.name.startswith("caramos-settings-common_")]
        self.assertEqual(1, len(common))
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)
            for name, deb in (("common", common[0]), ("ota", ota_deb())):
                subprocess.run(["dpkg-deb", "-x", str(deb), str(tmp / name)], check=True)
            ours = sorted(p.name for p in (tmp / "common/etc/X11/Xsession.d").iterdir())
            # resolute: 00caramos-gtk4-renderer runs caramos-ota's GTK 4 rule before Mint 27's 01mint.
            first = ["00caramos-gtk4-renderer"] if SERIES == "resolute" else []
            self.assertEqual([*first, "55caramos-desktop-session", "60caramos-prime-gtk-visuals",
                              "69caramos-restore-input-method", "97caramos-user-steps", "98caramos-input-method"], ours)
            ota_hooks = sorted((tmp / "ota/etc/X11/Xsession.d").iterdir())
            names = [p.name for p in ota_hooks]
            self.assertIn("96caramos-login-actions", names)
            self.assertIn("96caramos-cinnamon-effects", names)
            for name in names:
                self.assertLess(name.encode(), b"97caramos-user-steps", name)
            for hook in ota_hooks:
                text = "".join(line for line in hook.read_text(encoding="utf-8").splitlines(keepends=True)
                               if not line.startswith("#"))
                if hook.name == "97caramos-look-refresh":  # only asks whether this Xfce is CaramOS's own, once
                    self.assertEqual(1, text.count(f"[ ! -e {XFCE_BARS} ]"))
                    self.assertTrue((PACKAGE_DIR / f"payload/caramos-settings-xfce{XFCE_BARS}").is_file())
                    text = text.replace(XFCE_BARS, "")
                self.assertNotIn("caramos-settings-", text, hook.name)
                self.assertNotIn("/usr/share/caramos/", text, hook.name)
            self.assertEqual(0o755, (tmp / "common/usr/lib/caramos/user-steps").stat().st_mode & 0o777)
            # Two overrides of one key: glib-compile-schemas reads them in name order, the later one wins.
            schemas = tmp / "schemas"
            schemas.mkdir()
            (schemas / "org.caramos.qa.gschema.xml").write_text(
                '<schemalist><schema id="org.caramos.qa" path="/org/caramos/qa/">'
                '<key name="size" type="i"><default>1</default></key></schema></schemalist>\n', encoding="utf-8")
            (schemas / "zz_caramos-ota.gschema.override").write_text("[org.caramos.qa]\nsize=2\n", encoding="utf-8")
            (schemas / "zz_caramos.gschema.override").write_text("[org.caramos.qa]\nsize=3\n", encoding="utf-8")
            subprocess.run(["glib-compile-schemas", "--strict", str(schemas)], check=True)
            env = dict(os.environ, GSETTINGS_SCHEMA_DIR=str(schemas), GSETTINGS_BACKEND="memory")
            result = subprocess.run(["gsettings", "get", "org.caramos.qa", "size"], env=env, capture_output=True,
                                    text=True, check=True)
            self.assertEqual("3", result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
