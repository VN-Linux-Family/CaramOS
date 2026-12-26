"""The computer of computer.py with everything around an engine: systemd, logind, Plymouth, Timeshift and the window are
small stand-ins too. An engine runs in a process of its own, as in its unit.

Every stand-in writes what it was asked into one file, together with what was true at that moment: whether the journal
and the mark are there, caramos-ota's lock is held, a shutdown is held back. Computer.story() is that file in short.
"""

from __future__ import annotations

import contextlib
import copy
import fcntl
import json
import os
import shutil
import signal
import sys
import time
import traceback
import unittest.mock
from collections.abc import Callable, Iterator
from pathlib import Path

import cuts
import machines
from aptrepo import OLDER, UPGRADE_INFO, upgrade_data
from computer import BRINGS, FILES, INSTALLED, OFFICIAL, Computer
from harness import PATH

from caramos_convert import checks, cli, cut, engine, mint_upgrade, person, rehearse
from caramos_convert.view import View

UNIT, RESUME = "caramos-convert.service", "caramos-convert-resume.service"
WAY_BACK = "/var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt"
FLAG = "/var/lib/caramos-ota/dconf-update-pending"
CACHE = "/var/cache/caramos-convert"
DESKTOP = "caramos-desktop-cinnamon"
START = {"answer": "start", "snapshot": False}
# The release file and the ledger as the real caramos-ota writes them, and what caramos-branding makes of os-release.
SEEDED = json.dumps({"applied": [], "seeded": {"at": "now", "by": "install", "version": "1.7.0"}})
IDENTITY = {"/usr/lib/os-release": 'NAME="CaramOS"\nID=caramos\nID_LIKE="linuxmint ubuntu debian"\n'}
DEPENDS = {DESKTOP: "caramos-settings-common (>= 1.7), caramos-settings-cinnamon, caramos-branding, caramos-ota",
           "caramos-settings-common": "cinnamon | xfce4-session"}

OTHERS = """\
#!/usr/bin/python3 -IS
import fcntl, json, os, sys, time

base = os.environ["QA_COMPUTER"]
root = f"{base}/root"
program, args = os.path.basename(sys.argv[0]), sys.argv[1:]
with open(f"{base}/plan") as file:
    plan = json.load(file)

def there(path):
    return os.path.lexists(root + path)

def held(path):
    try:
        with open(root + path) as file:
            fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return False
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True

def note(command, **more):
    with open(f"{base}/calls", "a") as file:
        file.write(json.dumps({
            "command": [program, *command],
            "journal": there("/var/lib/caramos/converting"),
            "mark": there("/run/caramos-convert/converted"),
            "locked": held("/var/lib/caramos-ota/lock"),
            "inhibited": any(name.startswith("inhibited") for name in os.listdir(base)),
            "rehearsal": there("/var/cache/caramos-convert/rehearsal"),
            **more,
        }) + "\\n")

if program == "systemctl" and args[0] == "is-active":
    states = plan["system_update"] or ["inactive"]
    if plan["system_update"]:
        plan["system_update"] = states[1:]
        # In one step: a window that begins at this moment reads it too, and would end with half of it.
        with open(f"{base}/plan.new", "w") as file:
            json.dump(plan, file)
        os.replace(f"{base}/plan.new", f"{base}/plan")
    note(args, state=states[0])
    print(states[0])
    sys.exit(0 if states[0] == "active" else 3)
elif program == "systemd-inhibit":
    note([word for word in args if word.startswith("--w") and "why" not in word or word.startswith("--mode")])
    command = [word for word in args if not word.startswith("--")]
    mine = f"{base}/inhibited-{os.getpid()}"
    open(mine, "w").close()
    os.spawnvp(os.P_WAIT, command[0], command)
    os.unlink(mine)
    note(["ends"])
elif program == "timeshift":
    note(args)
    # A window that the person closes at this stage has gone before this ends: else the next question may still reach it.
    with open(f"{base}/window") as file:
        closes = "progress:snapshot" in json.load(file)
    end = time.monotonic() + 20
    while closes and '"closes"' not in open(f"{base}/calls").read() and time.monotonic() < end:
        time.sleep(0.01)
    if plan["timeshift_fails"]:
        print("E: Device not found")
        sys.exit(1)
    print("Tagged snapshot '2026-12-23_10-00-00': ondemand")
elif program == "window":
    here = open(f"{base}/window-here", "a")
    fcntl.flock(here, fcntl.LOCK_SH)    # until it has ended: wait_for_the_window() below
    note(["opens"])
    time.sleep(plan["window_loads"])
    note(["ready"])
    print(json.dumps({"type": "ready"}), flush=True)
    last = ""
    for line in sys.stdin:
        message = json.loads(line)
        kind = message["type"]
        name = kind + "".join(f":{message[key]}" for key in ("stage", "code") if key in message)
        # The same stage once more is no news for the story.
        note([name], message=message, question=kind == "progress" and name == last)
        last = name
        with open(f"{base}/window") as file:
            rules = json.load(file)
        answers = rules.get(name) or rules.get(kind) or []
        if answers:
            answer = answers.pop(0)
            with open(f"{base}/window", "w") as file:
                json.dump(rules, file)
            if answer == "close":
                os.close(0), os.close(1)    # gone for the engine before the story says so
                note(["closes"])
                os._exit(0)
            if answer == "hang":
                time.sleep(5)
                break
            print(answer if isinstance(answer, str) else json.dumps(answer), flush=True)
elif program == "rehearse":
    # What it finds: the next one of the list, or nothing.
    spec = json.loads(sys.stdin.readline())
    found = plan["rehearsal"].pop(0) if plan["rehearsal"] else []
    with open(f"{base}/plan.new", "w") as file:
        json.dump(plan, file)
    os.replace(f"{base}/plan.new", f"{base}/plan")
    note([], spec=spec, there=os.path.isdir(spec["folder"]), found=found)
    for done in (2, 40, 80):
        print(json.dumps({"done": done}), flush=True)
        time.sleep(plan["rehearsal_takes"] / 3)
    print(json.dumps({"log": "from the copy"}), flush=True)
    print(json.dumps({"found": found}), flush=True)
else:
    note(args)
"""


class EngineComputer(Computer):
    """`window`: what the person does at a message, by its name (`offer`, `progress:caramos`, `result:half`): each time
    the next one of the list, an answer, a line as it is, "close", or "hang": it reads nothing any more. `at_home`: whether
    somebody is logged in, or "at first"."""

    def __init__(self, base: Path, *, window: dict[str, list] | None = None, at_home: bool = True, **how: object) -> None:
        how["installed"] = {"mint-meta-cinnamon": INSTALLED, "caramos-convert": INSTALLED} | how.get("installed", {})
        super().__init__(base, **how)
        self.at_home: bool | str = at_home
        self.environment |= {"LC_ALL": "C.UTF-8"}
        self.plan(files=FILES | {"caramos-branding": IDENTITY}, seeded=SEEDED, depends=DEPENDS,
                  recommends={DESKTOP: ["vlc"]}, system_update=[], timeshift_fails=False, window_loads=0, rehearsal=[], rehearsal_takes=0)
        self.window(window if window is not None else {"offer": [START]})
        for name in ("systemctl", "systemd-inhibit", "plymouth", "timeshift", "sync", "window", "rehearse", "sleep"):
            program = base / "bin" / name
            program.write_text(OTHERS, encoding="utf-8")
            program.chmod(0o755)

    def copy(self) -> EngineComputer:
        """The same computer once more, as it is now. No program is at work in the copy: the file of the stand-in for
        systemd-inhibit stays out, and it can go away at any moment after a cut."""
        twin = copy.copy(self)
        twin.base = self.base.with_name(f"{self.base.name}-copy")
        shutil.copytree(self.base, twin.base, symlinks=True, ignore=lambda folder, names: [
            name for name in names if Path(folder) == self.base and name.startswith("inhibited-")])
        twin.root, twin.view = twin.base / "root", View(twin.base / "root", twin.base / "root" / CACHE[1:])
        twin.environment = self.environment | {"PATH": f"{twin.base}/bin:{PATH}", "QA_COMPUTER": str(twin.base)}
        return twin

    def window(self, rules: dict[str, list]) -> None:
        (self.base / "window").write_text(json.dumps(rules), encoding="utf-8")

    def with_timeshift(self, *, fails: bool = False) -> None:
        self.write("/usr/bin/timeshift", "")
        self.write("/etc/timeshift/timeshift.json", '{"backup_device_uuid": "7"}')
        self.plan(timeshift_fails=fails)

    # --- the engine

    def rehearsal(self) -> list[str]:
        return ["env", f"QA_COMPUTER={self.base}", str(self.base / "bin/rehearse")]

    def engine(self, *argv: str, environment: dict[str, str] | None = None) -> int:
        """main() as in the unit, with this computer around it."""
        def find(asked_by: int | None) -> person.Person | None:
            path = self.base / "asked"
            first = not path.exists()
            with open(path, "a", encoding="utf-8") as file:
                file.write(f"{asked_by}\n")
            return person.Person(1000, "lan", {}) if self.at_home is True or self.at_home and first else None

        with (
            unittest.mock.patch.dict(os.environ, self.environment | {"INVOCATION_ID": "1"} | (environment or {})),
            unittest.mock.patch.object(person, "find", find),
            unittest.mock.patch.object(person, "window_command", lambda *_: [str(self.base / "bin/window")]),
            unittest.mock.patch.object(checks, "_file_system", lambda _: (1, 10**12)),
            unittest.mock.patch.object(engine, "PAUSE", 0.05),
            # The copy needs mounts, and has its tests in test_rehearse.py and test_trial.py.
            unittest.mock.patch.object(rehearse, "command", self.rehearsal),
            # The stand-in for apt has no lists that the real one could read.
            unittest.mock.patch.object(mint_upgrade, "_ask_apt", self.mints_upgrade),
        ):
            return engine.main(list(argv), root=self.root)

    def start(self, *argv: str, cut_at: str = "", **how: object) -> int:
        """An engine in a process of its own: its number."""
        child = os.fork()
        if child == 0:
            status = 99
            try:
                os.environ[cut.VARIABLE] = cut_at
                cut.start_counting()
                # What it writes to the terminal of the tests: the log, and the text for the boot screen.
                out = os.open(self.base / "output", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
                os.dup2(out, 1)
                os.dup2(out, 2)
                # Such as a lock that the test holds, which would be this process's too.
                os.closerange(3, 256)
                status = self.engine(*argv, **how)
            except BaseException:
                traceback.print_exc()
            finally:
                sys.stdout.flush()
                os._exit(status)
        return child

    def wait(self, child: int, seconds: float = 30) -> int:
        """The exit status of an engine, which has to end by itself."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            done, status = os.waitpid(child, os.WNOHANG)
            if done:
                self.wait_for_the_window()
                return os.waitstatus_to_exitcode(status)
            time.sleep(0.01)
        os.kill(child, signal.SIGKILL)
        os.waitpid(child, 0)
        raise AssertionError(f"the engine did not end:\n{self.output()}\n{self.story()}")

    def wait_for_the_window(self) -> None:
        """Its last words may come after the engine has ended."""
        end = time.monotonic() + 20
        with open(self.base / "window-here", "a", encoding="utf-8") as file:
            while time.monotonic() < end:
                try:
                    return fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    time.sleep(0.01)

    def run(self, *argv: str, **how: object) -> int:
        return self.wait(self.start(*argv, **how))

    def cut(self, where: str, *argv: str) -> bool:
        """Run the engine until the power goes at this point. False when it did not come there."""
        return self.run(*argv, cut_at=where) == -signal.SIGKILL

    def until(self, what: Callable[[], object], seconds: float = 20) -> None:
        end = time.monotonic() + seconds
        while not what():
            if time.monotonic() > end:
                raise AssertionError(f"it never came:\n{self.output()}\n{self.story()}")
            time.sleep(0.01)

    def mints_upgrade(self, view: View, blacklist: list[str]) -> dict[str, list[str]]:
        """What Mint's upgrade would bring here."""
        plan, here = json.loads((self.base / "plan").read_text(encoding="utf-8")), self.versions()
        newer = [name for name, version in plan["new"].items() if here.get(name, version) != version]
        return {"upgrades": newer, "replaced": [name for name in plan["replaced"] if self.states().get(name) == "installed"]}

    # --- what was seen

    def output(self) -> str:
        path = self.base / "output"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def notes(self) -> list[dict]:
        path = self.base / "calls"
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True) if path.exists() else []
        return [json.loads(line) for line in lines if line.endswith("\n")]

    def forget(self) -> None:
        for name in ("calls", "output", "asked"):
            (self.base / name).unlink(missing_ok=True)

    def story(self) -> list[str]:
        """What happened, one short word or two for each thing; questions to apt and dpkg are left out."""
        return [word for note in self.notes() if (word := name_of(note))]

    def note(self, word: str, number: int = 0) -> dict:
        return [note for note in self.notes() if name_of(note) == word][number]

    def synced(self) -> list[str]:
        """The folders whose file system was synced."""
        return [note["command"][-1] for note in self.notes() if note["command"][:2] == ["sync", "--file-system"]]

    def results(self) -> list[dict]:
        """The results that reached a window."""
        return [note["message"] for note in self.notes() if note.get("message", {}).get("type") == "result"]

    def status(self) -> dict:
        return cli.read_status(self.root) or {}

    def result(self) -> dict:
        """The last message, which has to be a result."""
        found = self.status()
        if found.get("type") != "result":
            raise AssertionError(f"no result: {found}\n{self.output()}")
        return found

    def journal(self) -> dict | None:
        text = self.read("/var/lib/caramos/converting")
        return json.loads(text) if text is not None else None


class OlderMint(EngineComputer):
    """A Linux Mint 22, 22.1 or 22.2 with what Mint's upgrade takes away: gdebi by its list, and libcscreensaver0, which the
    new Cinnamon replaces."""

    def __init__(self, base: Path, release: str = "22.1", **how: object) -> None:
        how["installed"] = dict.fromkeys((*OLDER, "gdebi", "libcscreensaver0"), INSTALLED) | how.get("installed", {})
        super().__init__(base, **how)
        machines.mint(self.root, release)
        before = {name: old for name, (old, _) in OLDER.items()} | {"base-files": machines.BASE_FILES[release]}
        self.packages(dict.fromkeys(self.states(), INSTALLED) | how["installed"], versions=before)
        self.new_list = (UPGRADE_INFO / Path(OFFICIAL).name).read_text(encoding="utf-8")
        self.old_list = self.read(OFFICIAL).replace("zena", machines.RELEASES[release][0])
        self.write(OFFICIAL, self.old_list)
        shutil.copy(upgrade_data(self.new_list), base / "mint-upgrade-info.deb")
        info, system = machines.texts("22.3")
        self.plan(new={name: new for name, (_, new) in OLDER.items()}, replaced=["libcscreensaver0"],
                  was={"/etc/linuxmint/info": self.read("/etc/linuxmint/info")},
                  files=json.loads((base / "plan").read_text(encoding="utf-8"))["files"]
                  | {"mint-info-cinnamon": {"/etc/linuxmint/info": info}, "base-files": {"/usr/lib/os-release": system}})
        for path in mint_upgrade.GRUB:
            self.write(str(path), f'#!/bin/sh\necho {path.name} $LANG $LC_ALL >> "$QA_COMPUTER/grub"\n')
            (self.root / str(path).lstrip("/")).chmod(0o755)


def name_of(note: dict) -> str:
    program, *words = note["command"]
    if note.get("question") or program == "sync" or program == "systemctl" and words[0] == "is-active":
        return ""
    if program == "apt-get":
        if words[-1] == "update":
            return "look" if "-c" in words else "update"
        repair = {"--fix-broken", "--reinstall"} & set(words)
        return "fetch" if "--download-only" in words else "repair" if repair else "install"
    if program == "dpkg":
        return "purge" if "--purge" in words else "configure"
    return " ".join([program, *words[:1]]) if program != "systemctl" else " ".join([program, *words])


@contextlib.contextmanager
def lock_held(path: Path, take: Callable[[int], None]) -> Iterator[None]:
    """A lock file that another program holds."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        take(descriptor)
        yield
    finally:
        os.close(descriptor)


CONVERTED = [*BRINGS, DESKTOP, "vlc"]
quiet = cuts.quiet
