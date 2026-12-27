"""The rehearsal: the whole conversion on a copy of this computer, before the real one begins (design 4.6).

Every conversion goes through it, whatever window or terminal it was asked for in, and there is no way around it. It comes
after the download, so that it has the packages, and before the Timeshift copy, so that a computer on which it fails has
had nothing done to it. When all is well the real conversion begins by itself, and nobody is asked again.

Three processes, one inside the other:

    run        in the engine: starts the next one, passes on how far it is, and cleans up however it ends
    supervise  in namespaces of its own (trial.APART): makes the copy, starts what happens in it, and judges
    packages   in the copy: the stages of the engine as they are, with the packages of the cache and their scripts
    login.py   in the copy, as each account: the runner's own conversion, and the way back

What it has found is one line each, and the first word says what it is about (texts.py has the sentences):

    package NAME            it does not come through its installation
    step WORDS              the stages ended with something else than `converted`
    account NAME WORDS      its conversion does not work
    untried NAME            it cannot be tried, and the person was not told so before the yes, or nobody can be tried
    way-back NAME WORDS     its way back to Linux Mint's look does not work
    place NAME PATH         something of the person would be touched
    system PATH             a file that belongs to no package would be lost
    room                    the disk was full before the end, or nearly
    changed                 the computer was never the same before and after (engine.py)
    copy WORDS              there is no copy: nothing could be tried, so nothing begins
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import logging
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO, TYPE_CHECKING

from . import accounts, changes, cut, drives, finish, homes, install, login, mint_upgrade, support, texts, trial
from .finish import result
from .mint_upgrade import MintUpgrade
from .view import View, ViewError, _source_files, without_credentials

if TYPE_CHECKING:
    from .engine import Found
    from .trial import Copy
    from .view import Simulation

log = logging.getLogger("caramos_convert")

CODE = "rehearsal"
SRC = Path(__file__).resolve().parents[1]
# -I leaves the folder of this package out of the path.
PROGRAM = """\
import sys
sys.path.insert(0, sys.argv[1])
from caramos_convert import rehearse
rehearse.main(sys.argv[2])
"""
PYTHON = ("/usr/bin/python3", "-IBc")
# How often somebody who wants to stop is noticed.
TICK = 0.5
# An install says something for each package. After so long without a word it waits for something that never comes.
SILENT_SECONDS = 1800
LOGIN_SECONDS = 600
# More lines of one kind help nobody.
LINES = 20
# In the log, of the files that no package owns.
LOGGED = 200
# The lists and databases that apt, dpkg and the triggers write anew in the copy.
STATE_BYTES = 200 * 1024 * 1024
# The person's programs write on the same disk meanwhile. With less free than this the rehearsal ends, and gives back what it
# took. The look before the yes asks for more (checks.SPARE).
LEAST_FREE = 500 * 1024 * 1024
# Where the parts end on a bar of 100: estimates, until Task 11 has measured them on machines. The packages take nearly all
# of it.
COPY_STANDS, PACKAGES_THERE, JUDGED = 2, 80, 84

Tell = Callable[..., None]


# -- in the engine -----------------------------------------------------------------------------------------------------
def run(view: View, found: Found, *, say: Callable[[int, int], None]) -> dict | None:
    """None when all is well: the real conversion can begin. Else the result for the person, and nothing has changed.
    `say` gets how much is done of how much, at least twice a second; an exception from it ends the rehearsal. The answer
    counts only while state() stays the same, and the engine asks for that."""
    started = time.monotonic()
    lines = _once(view, found, say)
    log.info("the rehearsal took %.0f seconds: %s", time.monotonic() - started, "; ".join(lines) or "all is well")
    return result(CODE, "\n".join(lines)) if lines else None


def state(root: Path) -> tuple:
    """What a rehearsal depends on and somebody else can change: the packages, the accounts and the package sources. What
    lies under an overlay must not change either, so with another state neither a good end nor a bad one says anything."""
    status = (root / "var/lib/dpkg/status").stat()
    texts = {}
    for path in (root / "etc/passwd", root / "etc/apt/sources.list", *_source_files(root / "etc/apt/sources.list.d")):
        with contextlib.suppress(FileNotFoundError):
            texts[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    # dpkg writes this one anew for each package, also when the same version comes once more: its content would hide that.
    return status.st_mtime_ns, status.st_ino, texts


def clean(root: Path) -> bool:
    """Whether nothing is left of a rehearsal that was cut."""
    return trial.clean(root)


def room(view: View, simulation: Simulation) -> int:
    """The bytes that the copy may need: everything that comes is unpacked once more, and no file of the computer goes
    meanwhile. The initrds are written anew too."""
    names = [*simulation.installs, *simulation.upgrades]
    if not names:
        return 0
    known = view.candidates(names)
    # apt names a package of another architecture `wine32:i386`, and its fields are under the name alone.
    kib = sum(int(size) for name in names if (size := known.get(name.partition(":")[0], {}).get("Installed-Size", "")).isdigit())
    initrds = sum(path.stat().st_size for path in (view.root / "boot").glob("initrd.img-*") if not path.is_symlink())
    return kib * 1024 + initrds + STATE_BYTES


def _once(view: View, found: Found, say: Callable[[int, int], None]) -> list[str]:
    if not clean(view.root):
        return ["copy an earlier one still stands"]
    cut.point("rehearsal", view.root)
    folder = trial.make_folder(view.root)
    try:
        cut.point("rehearsal", view.root)
        spec = {"folder": str(folder), "names": found.names, "edition": found.edition, "upgrade": found.upgrade,
                "untried": texts.untried(found.offer)}
        return _listen(spec, view.root, say)
    except OSError as error:
        log.exception("the rehearsal could not begin")
        return [f"copy {error}"]
    finally:
        clean(view.root)


def command() -> list[str]:
    """What makes the copy."""
    return [*trial.APART, *PYTHON, PROGRAM, str(SRC), "supervise"]


def _listen(spec: dict, root: Path, say: Callable[[int, int], None], order: Callable[[], list[str]] | None = None,
            folder: Path = trial.FOLDER) -> list[str]:
    """Start it, and follow it to its end. `order` and `folder`: caramos-upgrade has a program and a place of its own."""
    done, last, more = 0, time.monotonic(), {}
    with tempfile.TemporaryFile() as words:
        process = subprocess.Popen((order or command)(), env=trial.ENVIRONMENT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=words)
        try:
            with contextlib.suppress(BrokenPipeError):
                process.stdin.write(json.dumps(spec).encode() + b"\n")
                process.stdin.flush()
            for message in _messages(process.stdout):
                if message:
                    last = time.monotonic()
                elif time.monotonic() - last > SILENT_SECONDS:
                    return [f"step nothing has happened for {SILENT_SECONDS // 60} minutes"]
                if _free(root / folder) < LEAST_FREE:
                    log.error("the copy fills the disk: less than %s MiB are free", LEAST_FREE >> 20)
                    return ["room"]
                if "log" in message:
                    log.info("rehearsal: %s", message["log"])
                if "found" in message:
                    return [str(line) for line in message["found"]]
                done = max(done, message.get("done", 0))
                if "packages" in message:   # only that of caramos-upgrade counts them
                    more = {"packages": message["packages"]} if message["packages"] else {}
                say(done, 100, **more)
                cut.point("rehearsal", root)
        finally:
            # The first process of the namespace goes with it, and everything in there.
            process.kill()
            process.stdout.close()
            with contextlib.suppress(BrokenPipeError):
                process.stdin.close()
            process.wait()
        words.seek(0)
        said = words.read().decode("utf-8", "replace").strip().splitlines()
    log.error("the rehearsal ended without a word: %s\n%s", process.returncode, "\n".join(said))
    return [f"copy {said[-1] if said else process.returncode}"]


def _free(folder: Path) -> int:
    """The bytes that everybody has left where the folder of the copy lies."""
    return shutil.disk_usage(folder.parent).free


def _messages(pipe: IO[bytes]) -> Iterator[dict]:
    """What comes, one line of JSON each, and an empty one when nothing has come for a moment."""
    rest = b""
    while True:
        if not select.select([pipe], [], [], TICK)[0]:
            yield {}
            continue
        chunk = os.read(pipe.fileno(), 1 << 16)
        if not chunk:
            return
        *lines, rest = (rest + chunk).split(b"\n")
        for line in lines:
            yield json.loads(line)


# -- around the copy ---------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Person:
    """An account that the conversion converts, the real path of its home, and the path that /etc/passwd has."""

    uid: int
    name: str
    home: Path
    written: str


def people(root: Path) -> list[Person]:
    """Those of accounts.json, in the order of their numbers."""
    mounts = drives.mounted(root)
    return [Person(uid, name, drives.resolve(root, mounts, home)[0], home)
            for uid, (name, home, _) in sorted(accounts.people_at_home(root).items())]


def main(what: str) -> None:
    """The program of the two processes: one line of JSON from standard input, many to standard output."""
    # Nothing else may write into it, whatever a module or a command prints.
    out = open(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)

    def tell(**message: object) -> None:
        out.write(json.dumps(message) + "\n")
        out.flush()

    handler = _ToTheEngine(tell)
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False
    spec = json.loads(sys.stdin.readline())
    if what == "supervise":
        tell(found=supervise(spec, tell))
    else:
        tell(said=packages(Path(spec["root"]), spec, tell))


class _ToTheEngine(logging.Handler):
    def __init__(self, tell: Tell) -> None:
        super().__init__()
        self.tell = tell

    def emit(self, record: logging.LogRecord) -> None:
        self.tell(log=self.format(record))


def supervise(spec: dict, tell: Tell) -> list[str]:
    """Make the copy of this computer, convert it and look at it. Only in trial.APART."""
    try:
        everybody = people(Path("/"))
        copy = trial.build(Path(spec["folder"]), [person.home for person in everybody])
        log.info("the copy stands: %s", ", ".join(str(layer.place) for layer in copy.layers))
        return look(copy, spec, everybody, tell)
    except trial.TrialError as error:
        return [f"copy {error}"]
    except Exception as error:
        log.exception("the rehearsal stopped")
        if isinstance(error, OSError) and error.errno == errno.ENOSPC:
            return ["room"]
        return [f"copy {type(error).__name__}: {error}"]


def look(copy: Copy, spec: dict, everybody: list[Person], tell: Tell) -> list[str]:
    """Convert the copy, and say what speaks against doing the same to the computer."""
    tell(done=COPY_STANDS)
    computer, converted = View(copy.real), View(copy.root)
    said = _packages(copy, spec, tell)
    # An app that CaramOS only recommends is not among them: the stages have left it out, as they will on the computer.
    states = converted.states()
    broken = sorted(install.unclean(states))
    # The others only wait for the one whose script has failed.
    broken = [name for name in broken if states[name][1].startswith("half-")] or broken
    for call in trial.calls(copy.root):
        log.info("the boot loader, in the copy only: %s", call)
    if said["code"] != "converted":
        log.error("the copy did not become CaramOS: %s\n%s", said["code"], said["detail"])
        # In the copy nobody else holds a lock, and every file has just come. So this is all that can pass, and it is no
        # fault of the package that was the one to notice.
        if any(install.FULL.search(line) for line in said["detail"].splitlines()):
            return ["room"]
        return [f"package {name}" for name in broken[:LINES]] or [f"step {said['code']} {_last_line(said['detail'])}".rstrip()]
    found = [f"package {name}" for name in broken[:LINES]]
    usual = _audit(copy.real)
    found += [f"step dpkg --audit: {line}" for line in _audit(copy.root) if line not in usual]
    listed = _listed(copy.root)
    # A home on a drive that the copy does not have (a network drive) may not be there in the copy at all, and
    # accounts.py leaves such an account out. On the computer itself it is in the list.
    if listed is None:
        found.append("step accounts.json cannot be read")
    elif _without_strangers(copy, listed, everybody) != {person.uid: person.name for person in everybody if person.uid in listed or copy.reaches(person.home)}:
        found.append("step accounts.json does not have every account")
    tell(done=PACKAGES_THERE)
    before, after = computer.versions(), converted.versions()
    came = [name for name in {*before, *after} if before.get(name) != after.get(name)]
    known = changes.owners(copy.real, copy.root, came)
    moved = [*said["moves"], f"/{trial.POLICY}"]
    lost, counted = _of_the_system(copy, everybody, known, moved)
    log.info("the system: %s; packages: %s", _numbers(counted), len(came))
    found += lost
    tell(done=JUDGED)
    places: dict[int, list[str]] = {}
    untried = [person.name for person in everybody if why_closed(copy, person)]
    # With the names that somebody has agreed to it may go on, but not when nobody is left to be tried.
    told = spec["untried"] if len(untried) < len(everybody) else []
    found += [f"untried {texts.printable(name)}" for name in untried if texts.printable(name) not in told]
    for number, person in enumerate(everybody):
        lines, places[person.uid] = _account(copy, spec["edition"], person)
        found += lines
        tell(done=JUDGED + (100 - JUDGED) * (number + 1) // len(everybody))
    # Once more, all of it: a login can reach whatever its account may write, such as a folder that the family shares or
    # the home of somebody who was looked at already, and so can the way back.
    found += _of_the_system(copy, everybody, known, moved)[0]
    for person in everybody:
        found += _of_the_home(copy, person, places[person.uid])[0]
    return list(dict.fromkeys(found))


def _without_strangers(copy: Copy, listed: dict[int, str], everybody: list[Person]) -> dict[int, str]:
    """The list without those who are in it only because the copy does not have a drive of /etc/fstab: accounts.py takes
    every home there for one that is away. On the computer the drive is mounted, and they have no home on it."""
    mounts, known = drives.mounted(copy.real), {person.uid for person in everybody}
    strangers = {uid for uid, _, home, _ in accounts.written(copy.real)
                 if uid not in known and not copy.reaches(drives.resolve(copy.real, mounts, home)[0])}
    return {uid: name for uid, name in listed.items() if uid not in strangers}


def _of_the_system(copy: Copy, everybody: list[Person], known: changes.Owners, moved: list[str]) -> tuple[list[str], dict[str, int]]:
    """What is lost outside of all homes, and how much has changed."""
    outside = (change for change in copy.changes() if not any(change.path.is_relative_to(person.home) for person in everybody))
    lost, counted = changes.of_the_system(outside, known, moved)
    return [f"system {texts.printable(str(path))}" for path in lost[:LINES]], counted


def _of_the_home(copy: Copy, person: Person, places: list[str]) -> tuple[list[str], list[changes.Change]]:
    """What has changed there outside of the places that the runner names, and all that has changed."""
    touched = [change for change in copy.changes(person.home) if change.path.is_relative_to(person.home)]
    return [f"place {person.name} {texts.printable(str(path))}" for path in changes.of_a_home(touched, places)[:LINES]], touched


def _packages(copy: Copy, spec: dict, tell: Tell, program: str = PROGRAM) -> dict:
    """The stages of the engine, in the copy. What it says, with a bar of its own, goes on to the engine. `program`: of
    caramos-upgrade, which has other stages."""
    order = copy.command(*PYTHON, program, str(SRC), "packages")
    with subprocess.Popen(order, env=copy.environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        with contextlib.suppress(BrokenPipeError):
            process.stdin.write(json.dumps(spec | {"root": str(copy.inside)}).encode() + b"\n")
            process.stdin.close()
        for message in _messages(process.stdout):
            if "said" in message:
                return message["said"]
            if "done" in message:
                message["done"] = COPY_STANDS + (PACKAGES_THERE - COPY_STANDS) * message["done"] // 100
            if message:
                tell(**message)
    return {"code": "ended", "detail": f"the install in the copy ended with {process.returncode}", "moves": []}


def _account(copy: Copy, edition: str, person: Person) -> tuple[list[str], list[str]]:
    """One account in the copy, from its first login on CaramOS back to Linux Mint's look: what speaks against it, and the
    places in its home that the runner has named for both."""
    closed = why_closed(copy, person)
    if closed:
        # Its owner is told before the yes (homes.py), and the runner asks everything once more at the login.
        log.warning("the account %s could not be tried: %s", person.name, closed)
        said = {"places": [], "why": ""}
    else:
        said = _login(copy, "convert", person, edition)
    found = [f"account {person.name} {said['why']}"] if said["why"] else []
    places = said["places"]
    # Before the way back, which could put right what the conversion has done.
    foreign, touched = _of_the_home(copy, person, places)
    log.info("the account %s: %s", person.name, _numbers(_count(touched)))
    found += foreign
    if not closed and not found:
        back = _login(copy, "back", person, edition)
        places = [*places, *back["places"]]
        found += [f"way-back {person.name} {back['why']}"] if back["why"] else []
    return found, places


def _login(copy: Copy, what: str, person: Person, edition: str) -> dict:
    text = Path(login.__file__).read_text(encoding="utf-8")
    order = copy.command("setpriv", "--no-new-privs", *PYTHON, text, what, str(person.uid), edition)
    started = time.monotonic()
    try:
        done = subprocess.run(order, env=copy.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                              timeout=LOGIN_SECONDS, check=False)
        said = json.loads(done.stdout.splitlines()[-1]) if done.stdout else {
            "places": [], "why": _last_line(done.stderr) or f"the login ended with {done.returncode}"}
    except subprocess.TimeoutExpired:
        said = {"places": [], "why": f"it took longer than {LOGIN_SECONDS} seconds"}
    log.info("the account %s, %s: %.1f seconds: %s", person.name, what, time.monotonic() - started, said["why"] or "well")
    return said


def why_closed(copy: Copy, person: Person) -> str:
    """Why this account cannot be tried now, or empty. An encrypted home is closed until its owner logs in."""
    if not copy.reaches(person.home):
        return "the home is on a drive that the copy does not have"
    # It is in the list all the same (accounts.py): /etc/fstab knows its drive.
    if not accounts.is_there(copy.real / person.written.lstrip("/")):
        return "the drive of the home is not mounted now"
    if homes.closed(copy.real, person.name, person.written):
        return "nobody but its owner, logged in, can read the home"
    return ""


def _audit(root: Path) -> list[str]:
    """What dpkg finds wrong. A package that came without checksums is as it should be: many from elsewhere do."""
    done = subprocess.run(["dpkg", f"--admindir={root / 'var/lib/dpkg'}", "--audit"], env=trial.ENVIRONMENT,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", check=False)
    return [line.strip() for part in done.stdout.split("\n\n") if "md5sums" not in part.partition(":\n")[0]
            for line in part.splitlines() if line.startswith(" ")]


def _listed(root: Path) -> dict[int, str] | None:
    """The accounts that will be converted at their login. None when the file is missing or damaged."""
    try:
        data = json.loads((root / accounts.ACCOUNTS).read_text(encoding="utf-8"))
        return {int(uid): entry["user"] for uid, entry in data["accounts"].items() if entry["mode"] == accounts.MODE}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _count(touched: Iterable[changes.Change]) -> dict[str, int]:
    found: dict[str, int] = {}
    for change in touched:
        if change.is_one():
            found[change.kind] = found.get(change.kind, 0) + 1
            if sum(found.values()) <= LOGGED:
                log.info("%s: %s", change.kind, change.path)
    return found


def _numbers(counted: dict[str, int]) -> str:
    return ", ".join(f"{number} {kind}" for kind, number in sorted(counted.items())) or "nothing changed"


def _last_line(text: str) -> str:
    lines = [line.strip() for line in without_credentials(text).splitlines() if line.strip()]
    return lines[-1] if lines else ""


# -- in the copy -------------------------------------------------------------------------------------------------------
class _Talk:
    """In the place of the window: only how far it is."""

    closed = True

    def __init__(self, tell: Tell) -> None:
        self.tell = tell

    def open(self) -> bool:
        return False

    def load(self) -> None:
        pass

    def say(self, _: str, message: dict) -> None:
        if message["type"] == "progress":
            self.tell(done=message["done"])


def packages(root: Path, spec: dict, tell: Tell) -> dict:
    """The conversion itself, from the journal to the purge of this package, as the engine does it."""
    from . import engine  # it needs this module

    # The end of the log, which says what failed.
    log.addHandler(engine.Memory())
    worker = engine.Engine(root, boot=False, asked_by=None, answer={}, rehearsal=True)
    worker.talk = _Talk(tell)
    worker.view.release = support.release(root)[0]
    mint_upgrade.use(worker.view, MintUpgrade.of(spec["upgrade"]) if spec["upgrade"] else None)
    try:
        with contextlib.ExitStack() as held:
            worker._lock(held)
            made = install.begin(worker.view, spec["names"], spec["edition"], root, spec["upgrade"])
            moves = [move.source for move in made.moves]
            worker._spans_of(made)
            outcome = worker._stages(made, held)
    except ViewError as error:
        return {"code": "begin", "detail": str(error), "moves": []}
    # The runner waits for a restart when it sees it, and the copy has its own /run.
    (root / finish.MARK).unlink(missing_ok=True)
    return {"code": outcome["code"], "detail": outcome["detail"], "moves": moves}
