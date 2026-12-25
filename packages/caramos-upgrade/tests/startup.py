"""A made-up computer (caramos17.py) that starts, for the tests of the real upgrade: at-start as the two units run it, in a
process group of its own, with the real apt and dpkg, on a computer in a folder. Around it systemd, Plymouth and GRUB's
tools are small stand-ins that write down what they were asked.

The power can go at any point of cuts.py (cut_at), and in dpkg at any file that it puts in its place (kill_rename), as in the
tests of caramos-convert (whole.py), whose dpkg this is."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import wayback_standin
import whole
from caramos17 import KERNEL, Caramos17
from harness import PATH

from caramos_convert import cut
from caramos_upgrade import after, arm, endings, journal, stages
from caramos_upgrade.view import WORK

PACKAGE_DIR = Path(__file__).resolve().parents[1]
# In the place of /usr/lib/caramos-upgrade/run: the same, for a computer in a folder.
RUN = """\
import json, os, sys
from pathlib import Path

sys.path[:0] = [{source!r}, {tests!r}]
import wayback_standin
from caramos_convert import cut
from caramos_upgrade import after, arm, engine, offline

root = Path(os.environ["CARAMOS_UPGRADE_ROOT"])
arm.wayback = wayback_standin
os.sync = lambda: None
kernel = root.parent / "kernel"
after.running_kernel = lambda: kernel.read_text() if kernel.exists() else {kernel!r}
status = {{"after": after}}.get(sys.argv[1], offline).main(sys.argv[1:], root=root)
(root.parent / "passed").write_text(json.dumps(cut.passed))
sys.exit(status)
"""
OTHERS = """\
#!/bin/sh
name=${0##*/}
[ "$name" = sleep ] || printf '%s\\n' "$name $*" >> "$QA_COMPUTER/calls"
case "$name $1" in
    "plymouth watch-keystroke") cat "$QA_COMPUTER/key" 2>/dev/null; rm -f "$QA_COMPUTER/key" ;;
    "systemd-inhibit "*) while [ "${1#--}" != "$1" ]; do shift; done; exec "$@" ;;
    "caramos-ota --upgrade-offer") [ ! -e "$QA_COMPUTER/closed" ]; exit ;;
    "caramos-ota "*) cat "$QA_COMPUTER/ota" 2>/dev/null && exit 1 ;;
esac
exit 0
"""
# A program that forgets whose computer this is must not reach the servers of the world: nobody listens there.
NO_NETWORK = {f"{kind}_proxy": "http://127.0.0.1:9" for kind in ("http", "https", "ftp", "all")}
LOGIN, RESTART = "login", "restart"


class Computer(Caramos17):
    def whole(self) -> Computer:
        super().whole()
        base = self.root.parent
        for name, text in (("dpkg", whole.DPKG), ("apt-get", whole.APT_GET)):
            self.program(name, text)
        for name in ("systemctl", "systemd-inhibit", "plymouth", "sleep", "sync", "grub-editenv", "caramos-ota", "setfont"):
            self.program(name, OTHERS)
        with open(self.root / "etc/apt/apt.conf.d/99test", "a", encoding="utf-8") as conf:
            conf.write(f'Dir::Bin::dpkg "{base}/bin/dpkg";\n')
        (base / "library/caramos_upgrade").mkdir(parents=True)
        (base / "library/caramos_upgrade/__init__.py").touch()
        for name in ("after", "engine", "offline"):
            (base / f"library/caramos_upgrade/{name}.py").touch()
        (base / "library/run").write_text(RUN.format(source=str(PACKAGE_DIR / "src"), tests=str(PACKAGE_DIR / "tests"), kernel=KERNEL), encoding="utf-8")
        (self.root / "usr/bin/python3").symlink_to(sys.executable)
        (self.root / "boot/grub").mkdir(parents=True, exist_ok=True)
        (self.root / "boot/grub/grubenv").touch()
        return self

    def twin(self, base: Path) -> Computer:
        other = super().twin(base)
        other.__class__ = Computer
        conf = other.root / "etc/apt/apt.conf.d/99test"
        assert str(self.root.parent) not in conf.read_text(encoding="utf-8")
        return other

    # -- before the start
    def rehearsed(self) -> stages.Order:
        """As a good rehearsal leaves it."""
        view, task = self.view(), self.task()
        files = {name: [file.size, file.kind, file.digest] for name, file in view.files(task.names).items()}
        order = stages.Order(self.edition, task.names, task.off, stages._state(view), task.before.words(), files, rehearsed=True)
        stages._keep(view, stages.ORDER, order.__dict__)
        return order

    def armed(self) -> Computer:
        order = self.rehearsed()
        (self.root / wayback_standin.FOLDER).mkdir(parents=True)
        arm.arm(self.root, journal.Journal(journal.ARM, self.edition, order.names, order.off, order.before, order.state, order.files,
                                           arm.sessions(self.root)))
        return self

    # -- the starts
    def boot(self, *, cut_at: str = "", kill_rename: str = "", kill_at: str = "", environment: dict[str, str] | None = None) -> str:
        """One start of the computer, as systemd does it: which unit, and what comes after it."""
        shutil.rmtree(self.root / "run", ignore_errors=True)
        (self.root / "run").mkdir()
        if (self.root / "system-update").is_symlink():
            how = "offline"
        elif (self.root / journal.JOURNAL).exists():
            how = "resume"
        else:
            return LOGIN
        base, before = self.root.parent, len(self.calls("systemctl --no-block reboot"))
        more = {cut.VARIABLE: cut_at, "QA_KILL_RENAME": kill_rename, "QA_KILL_AT": kill_at}
        with open(base / "output", "a", encoding="utf-8") as out:
            process = subprocess.Popen(["sh", str(PACKAGE_DIR / "src/at-start"), how], stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                                       env=self.around() | {name: value for name, value in more.items() if value} | (environment or {}),
                                       process_group=0, preexec_fn=lambda: (base / "engine").write_text(str(os.getpid()), encoding="ascii"))
            try:
                process.wait(150)
            finally:
                self.end_leftovers()
        if process.returncode < 0:
            return "cut"
        return RESTART if len(self.calls("systemctl --no-block reboot")) > before else LOGIN

    def until_login(self, limit: int = 6) -> int:
        """Start until somebody can log in: how often. More than `limit` is a computer that goes round and round."""
        for number in range(1, limit + 1):
            if self.boot() == LOGIN:
                return number
        raise AssertionError(f"no login after {limit} starts:\n{self.output()}")

    def online(self) -> int:
        """caramos-upgrade-finish.service."""
        done = subprocess.run([sys.executable, "-IB", str(self.root.parent / "library/run"), "after"], env=self.around(), check=False,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)
        with open(self.root.parent / "output", "a", encoding="utf-8") as out:
            out.write(done.stdout + done.stderr)
        return done.returncode

    def around(self) -> dict[str, str]:
        base = self.root.parent
        return {"PATH": f"{base}/bin:{PATH}", "TMPDIR": str(self.root / "tmp"), "LANG": "vi_VN.UTF-8", "QA_COMPUTER": str(base),
                "CARAMOS_UPGRADE_ROOT": str(self.root), "CARAMOS_UPGRADE_LIBRARY": str(base / "library"), "HOME": str(base),
                "DBUS_SYSTEM_BUS_ADDRESS": whole.NO_BUS} | NO_NETWORK

    def end_leftovers(self) -> None:
        for _ in range(100):
            if not (found := whole.running(self.root.parent)):
                return
            for pid in found:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            time.sleep(0.02)
        raise AssertionError("processes of the computer do not end")

    def press(self, key: str) -> None:
        (self.root.parent / "key").write_text(key, encoding="ascii")

    # -- what is there
    def calls(self, beginning: str = "") -> list[str]:
        path = self.root.parent / "calls"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return [line for line in lines if line.startswith(beginning)]

    def output(self) -> str:
        path = self.root.parent / "output"
        return path.read_text(encoding="utf-8")[-8000:] if path.exists() else ""

    def told(self) -> dict:
        path = self.root / endings.RESULT
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def journal(self) -> journal.Journal | None:
        return journal.read(self.root)

    def passed(self) -> dict[str, int]:
        return json.loads((self.root.parent / "passed").read_text(encoding="utf-8"))

    renames = property(lambda self: {path.name.removeprefix("renames").replace(".", " "): sum(
        line.startswith("rename") for line in path.read_text(encoding="utf-8").splitlines())
        for path in self.root.parent.glob("renames--*")})

    def state(self) -> dict:
        """What an upgrade leaves: the files and dpkg's database, without what is another one each time."""
        found = whole.Whole.end_state(self)
        left_out = (f"{WORK.relative_to('/')}/", str(endings.RESULT), str(after.TO_DO), "var/lib/caramos-ota/lock", "var/cache/debconf/",
                    "usr/bin/python3", "var/lib/caramos-upgrade")
        found["files"] = {name: entry for name, entry in found["files"].items() if not f"{name}/".startswith(left_out)}
        return found

    def read(self, path: str) -> str | None:
        target = self.root / path.lstrip("/")
        return target.read_text(encoding="utf-8") if target.exists() else None

    def is_new(self) -> bool:
        return self.view().versions().get("caramos-ota") == "2.0.0"
