"""A look starts nemo-desktop again. cinnamon-session does that too, the moment its own copy leaves (the entry has
X-GNOME-AutoRestart): the look must take the session's new one, neither end it for the old one nor start another beside
it. Otherwise the journal says "nemo-autostart.desktop respawning too quickly" and the session looks after the desktop
icons no longer. Everything here is a stand-in in a folder of its own: no real nemo-desktop is asked, counted or ended."""
import importlib.util
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
APPLY = ROOT / "usr/share/caramos-ota/customize/apply.py"

sys.path.insert(0, str(APPLY.parent))  # its words.py

# One at a time, like the real one: a second exits at once, "--quit" ends the first.
NEMO = """#!/bin/bash
run=@DIR@/run
if [ "$1" = --quit ]; then for p in "$run"/*; do [ -e "$p" ] && kill "${p##*/}"; done; exit 0; fi
echo "start $(cat /proc/$PPID/comm)" >>@DIR@/log
mkdir @DIR@/one 2>/dev/null || { echo "second one left" >>@DIR@/log; exit 0; }
trap 'rmdir @DIR@/one; rm -f "$run/$$"; exit 0' TERM
: >"$run/$$"
while :; do sleep 0.02; done
"""
# What cinnamon-session does (csm-app.c, csm_app_restart): once more when it leaves, but not twice within 60 s.
SESSION = """#!/bin/bash
nemo-desktop; [ -e @DIR@/no-restart ] || { nemo-desktop; echo "respawning too quickly" >>@DIR@/log; }
sleep 60
"""
PGREP = """#!/bin/bash
found=1
for p in @DIR@/run/*; do [ -e "$p" ] && { echo "${p##*/}"; found=0; }; done
exit $found
"""
PKILL = """#!/bin/bash
echo "ended by SIGTERM" >>@DIR@/log
for p in @DIR@/run/*; do [ -e "$p" ] && kill "${p##*/}"; done
exit 0
"""


class DesktopRestart(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="c17-nemo-"))
        (self.dir / "bin").mkdir()
        (self.dir / "run").mkdir()
        for name, text in (("nemo-desktop", NEMO), ("cinnamon-session-binary", SESSION), ("pgrep", PGREP),
                           ("pkill", PKILL)):
            path = self.dir / "bin" / name
            path.write_text(text.replace("@DIR@", str(self.dir)))
            path.chmod(0o755)
        self.path = os.environ["PATH"]
        os.environ["PATH"] = f"{self.dir}/bin:{self.path}"
        spec = importlib.util.spec_from_file_location("apply_desktop_restart", APPLY)
        self.apply = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.apply)
        self.started = []

    def tearDown(self):
        os.environ["PATH"] = self.path
        for p in self.started:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
        (self.dir / "bin/nemo-desktop").unlink()  # nobody starts another one now
        for p in (self.dir / "run").iterdir():
            try:
                os.kill(int(p.name), signal.SIGKILL)
            except ProcessLookupError:
                pass
        shutil.rmtree(self.dir)

    def patient(self, times):
        """The code under test waits that many times as long as on a computer, for a busy one that starts a stand-in late."""
        self.apply.time = types.SimpleNamespace(monotonic=lambda: time.monotonic() / times, sleep=time.sleep)

    def begin(self, name):
        self.started.append(subprocess.Popen([name], start_new_session=True))
        self.until(lambda: self.running())

    def until(self, true):
        end = time.monotonic() + 30
        while not true() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertTrue(true())

    def running(self):
        return sorted(p.name for p in (self.dir / "run").iterdir())

    def log(self):
        return (self.dir / "log").read_text().splitlines()

    def test_the_sessions_new_one_is_taken(self):
        self.patient(20)
        self.begin("cinnamon-session-binary")
        old = self.running()
        self.apply.restart_nemo_desktop()
        time.sleep(0.5)  # a second one, or the session's word about it, would be here by now
        self.assertEqual(self.log(), ["start cinnamon-sessio"] * 2)
        self.assertEqual(len(self.running()), 1)
        self.assertNotEqual(self.running(), old)

    def test_started_here_when_the_session_does_not(self):
        """A second look within a minute: the session leaves it, so the look has to bring the icons back."""
        (self.dir / "no-restart").touch()
        self.patient(3)
        self.begin("cinnamon-session-binary")
        old = self.running()
        self.apply.restart_nemo_desktop()
        self.until(lambda: self.running() and self.running() != old)
        self.assertEqual(len(self.log()), 2)

    def test_the_one_started_here_comes_back_after_a_crash(self):
        """The session no longer looks after the icons then, so the look's own nemo-desktop needs a second go."""
        (self.dir / "no-restart").touch()
        self.patient(3)
        self.begin("cinnamon-session-binary")
        old = self.running()
        self.apply.restart_nemo_desktop()
        self.until(lambda: self.running() and self.running() != old)
        first = self.running()
        (self.dir / "one").rmdir()  # a crash leaves nothing locked
        (self.dir / "run" / first[0]).unlink()
        os.kill(int(first[0]), signal.SIGKILL)
        self.until(lambda: self.running() and self.running() != first)

    def test_a_later_look_ends_it_for_good(self):
        self.patient(10)
        self.apply.restart_nemo_desktop()
        self.until(lambda: self.running())
        first = self.running()
        self.apply.restart_nemo_desktop()
        self.until(lambda: self.running() and self.running() != first)
        time.sleep(0.5)  # a second one beside it would be here by now
        self.assertEqual(len(self.log()), 2)
        self.assertEqual(len(self.running()), 1)

    def test_one_the_session_does_not_own_is_started_at_once(self):
        self.patient(30)  # waiting for the session's would take 30 s
        self.begin("nemo-desktop")
        old = self.running()
        begun = time.monotonic()
        self.apply.restart_nemo_desktop()
        self.assertLess(time.monotonic() - begun, 20)
        self.until(lambda: self.running() and self.running() != old)
        self.assertEqual(len(self.log()), 2)

    def test_none_running(self):
        self.apply.restart_nemo_desktop()
        self.until(lambda: self.running())
        self.assertEqual(len(self.log()), 1)


if __name__ == "__main__":
    unittest.main()
