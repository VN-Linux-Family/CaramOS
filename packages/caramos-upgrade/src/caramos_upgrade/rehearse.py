"""The rehearsal: the whole upgrade on a copy of this computer, before the real one may begin (design of the upgrade, stage
`rehearse`). There is no way around it.

The copy is that of caramos-convert (trial.py): overlays over the real file systems, without a network, a bus or a disk.
What runs in it is what the computer will do: steps.py, then the checks of finish.py. And each account is read before and
after (account.py). Then the copy is thrown away. Five processes:

    run         starts the next one, passes on how far it is, and cleans up however it ends
    supervise   in namespaces of its own: makes the copy, starts what happens in it, and judges
    packages    in the copy: the upgrade
    finish      in the copy, with the python of the new release: is it CaramOS 2, and whole?
    account     in the copy, as each account

What it has found is one line each. The first word is one of finish.CODES, or

    room              the disk was full before the end, or nearly
    copy WORDS        there is no copy: nothing could be tried
    changed           the computer was never the same before and after (stages.py)
    apt WORDS         the packages did not come through
    clash NAME        a new package has a file of an old one that is still there, and does not say that it replaces it: dpkg
                      stops. NAME is a program that somebody installed and that needs the old one (_brought_by). Or NAME is of
                      a source that the person added, and its new version does not install. It can come back afterwards
    grub WORDS        the menu of the boot could not be written
    system PATH       a file that belongs to no package would be lost, and it cannot be put aside
    place NAME PATH   the upgrade would write in the home of an account
    account NAME WORDS   its settings cannot be read, or are not what they were
    data NAME         the upgrade would lose or write over data of this program, and it cannot be put aside. Nobody is asked to move
                      those files, for the program works with them
    rewritten PATH    a file that belongs to no package gets other content, and it cannot be put aside (aside.can_keep)
    untried EDITION   no whole rehearsal of this edition has passed yet (UNTRIED); the look says so before the download

These stop the upgrade. The person only has to know of these (NOTES):

    closed NAME       nobody can look into this home before its owner logs in
    away NAME         this home is on a drive that the copy does not have
    lost-app NAME WORD, lost-program, lost-look, lost-applet, lost-plugin, lost-setting, lost-session
                      what this account has used, and will not find any more
    kept PATH         a settings file of the system stays as it is, because it is not the one of its package any more, and the
                      new one lies beside it
    saved PATH        a file that belongs to no package, and that somebody may have made or changed, gets other content or goes. It is
                      put aside before the upgrade (aside.py)

What the trial run is for here is to name the files of a person. No list of names can have everything that the scripts of all
packages write: Ubuntu's Wine alone stopped every computer that had it. So a file never stops the upgrade when it can be put
aside, and nothing at all is said of one that a script of a package has made (_by_a_script), unless a new package has a file of its
own in that place (_taken), nor of a link in /etc to a file of a package, as phpenmod makes 20 for each program with PHP: nobody's work is in it. Where that is a mistake, a person
reads of a file that is not theirs, or finds an own one that they had put in the place of a script's only in the copy for the
way back, for 30 days. A computer that cannot go up over it is the worse mistake.
"""

from __future__ import annotations

import contextlib
import errno
import fnmatch
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from caramos_convert import changes, homes, install, texts, trial
from caramos_convert import rehearse as convert_rehearse
from caramos_convert.rehearse import PYTHON, Person, Tell
from caramos_convert.trial import Copy
from caramos_convert.view import View

from . import account, aside, cuts, finish, mysql, steps
from . import packages as packages_module
from .computer import HOMES
from .finding import LOST_BY, Finding
from .view import WORK, UpgradeView, package_of

log = logging.getLogger("caramos_upgrade")

STOPS = (*finish.CODES, "room", "copy", "changed", "apt", "clash", "grub", "system", "place", "account", "data", "rewritten", "untried")
LOST = ("app", "program", "look", "applet", "plugin", "setting", "session")
NOTES = ("closed", "away", *(f"{LOST_BY}{what}" for what in LOST), "kept", "saved")
# These editions get no "ready" before one whole rehearsal of theirs has ended well on a real installation.
UNTRIED: tuple[str, ...] = ()
FOLDER = WORK.relative_to("/") / "rehearsal"
SRC = Path(__file__).resolve().parents[1]
# -I leaves the folder of this package out of the path.
PROGRAM = f"""\
import sys
sys.path.insert(0, {str(SRC)!r})
from caramos_upgrade import rehearse
rehearse.main(sys.argv[2:])
"""
LOGIN_SECONDS, FINISH_SECONDS = 300, 900
# More lines of one kind help nobody.
LINES = 20
# Where the checks of finish.py end on the bar of 100.
CHECKED = 90
SESSIONS = ("usr/share/xsessions", "usr/share/wayland-sessions", "usr/local/share/xsessions")
SESSION = re.compile(r"^(?:X?Session)=(\S+)", re.MULTILINE)
KEPT = re.compile(r".+\.(?:dpkg-dist|ucf-dist)")


@dataclass
class Result:
    """`lines` as above. `numbers`: how long the parts took in seconds, and the bytes: `written` by the copy, and `least`,
    what was free on the disk at the worst moment."""

    lines: list[str] = field(default_factory=list)
    numbers: dict[str, int] = field(default_factory=dict)

    @property
    def stops(self) -> list[str]:
        return [line for line in self.lines if Finding.read(line).code not in NOTES]


@dataclass(frozen=True)
class Task:
    """What the look has found, and the rehearsal tries."""

    names: list[str]
    off: list[str]
    before: finish.Before
    moved: dict[str, str] = field(default_factory=dict)


# -- outside -----------------------------------------------------------------------------------------------------------
def run(view: UpgradeView, task: Task, *, say: Callable[..., None]) -> Result:
    """`say` gets how much is done of how much, at least twice a second, and `packages` as _follow() has them; an exception
    from it ends the rehearsal."""
    started = time.monotonic()
    if not clean(view.root):
        return Result([str(Finding("copy", "an earlier one still stands"))])
    cuts.point("rehearsal", view.root)
    try:
        folder = trial.make_folder(view.root, FOLDER)
        cuts.point("rehearsal", view.root)
        spec = {"folder": str(folder), "names": task.names, "off": task.off, "moved": task.moved, "before": task.before.words()}
        said = convert_rehearse._listen(spec, view.root, say, command, FOLDER)
    except OSError as error:
        log.exception("the rehearsal could not begin")
        said = [str(Finding("copy", str(error)))]
    finally:
        clean(view.root)
    result = Result()
    for line in said:
        word, _, rest = line.partition(" ")
        if word == "measure":
            name, _, number = rest.partition(" ")
            result.numbers[name] = int(number)
        else:
            # The words of caramos-convert for an end without an answer.
            result.lines.append(str(Finding("apt", rest)) if word == "step" else line)
    if task.before.edition in UNTRIED:
        result.lines.append(str(Finding("untried", task.before.edition.capitalize())))
    log.info("the rehearsal took %.0f seconds, %s: %s", time.monotonic() - started, result.numbers, "; ".join(result.lines) or "all is well")
    return result


def clean(root: Path) -> bool:
    """Whether nothing is left of a rehearsal that was cut."""
    return trial.clean(root, name=FOLDER)


def command() -> list[str]:
    """What makes the copy."""
    return [*trial.APART, *PYTHON, PROGRAM, "", "supervise"]


# -- around the copy ---------------------------------------------------------------------------------------------------
def main(words: list[str]) -> None:
    """The program of the other four: one line of JSON from standard input, many to standard output."""
    if words[0] == "account":
        account.main(int(words[1]), words[2])
        return
    # Nothing else may write into it, whatever a module or a command prints.
    out = open(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)

    one_at_a_time = threading.Lock()

    def tell(**message: object) -> None:
        with one_at_a_time:
            out.write(json.dumps(message) + "\n")
            out.flush()

    handler = convert_rehearse._ToTheEngine(tell)
    for name in ("caramos_convert", "caramos_upgrade"):
        logger = logging.getLogger(name)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    spec = json.loads(sys.stdin.readline())
    if words[0] == "supervise":
        tell(found=supervise(spec, tell))
    elif words[0] == "packages":
        tell(said=packages(Path(spec["root"]), spec, tell))
    else:
        tell(said=checked(Path(spec["root"]), spec))


def supervise(spec: dict, tell: Tell) -> list[str]:
    """Make the copy of this computer, upgrade it and look at it. Only in trial.APART."""
    try:
        everybody = convert_rehearse.people(Path("/"))
        started = time.monotonic()
        copy = trial.build(Path(spec["folder"]), [person.home for person in everybody])
        log.info("the copy stands: %s", ", ".join(str(layer.place) for layer in copy.layers))
        return look(copy, spec, everybody, tell, started)
    except trial.TrialError as error:
        return [str(Finding("copy", str(error)))]
    except Exception as error:
        log.exception("the rehearsal stopped")
        if isinstance(error, OSError) and error.errno == errno.ENOSPC:
            return ["room"]
        return [str(Finding("copy", f"{type(error).__name__}: {error}"))]


class _Meter:
    """How long each part takes, and how little room was left meanwhile."""

    def __init__(self, folder: Path, tell: Tell, started: float) -> None:
        self.folder, self.tell, self.last = folder, tell, started
        self.first = self.least = shutil.disk_usage(folder).free
        self.lines: list[str] = []

    def __call__(self, **message: object) -> None:
        self.look()
        self.tell(**message)

    def look(self) -> None:
        self.least = min(self.least, shutil.disk_usage(self.folder).free)

    def part(self, name: str) -> None:
        now = time.monotonic()
        self.lines.append(f"measure {name} {round(now - self.last)}")
        self.last = now
        self.look()

    def end(self, written: int) -> list[str]:
        return [*self.lines, f"measure written {written}", f"measure used {self.first - self.least}", f"measure least {self.least}"]


def look(copy: Copy, spec: dict, everybody: list[Person], tell: Tell, started: float | None = None) -> list[str]:
    """Upgrade the copy, and say what speaks against doing the same to the computer."""
    meter = _Meter(Path(spec["folder"]), tell, time.monotonic() if started is None else started)
    meter(done=1)
    edition = spec["before"]["edition"]
    closed = {person.uid: why for person in everybody if (why := convert_rehearse.why_closed(copy, person))}
    open_ones = [person for person in everybody if person.uid not in closed]
    first = {person.uid: _account(copy, person, edition) for person in open_ones}
    # Reading must not count as a change of the upgrade.
    seen = {person.uid: {change.path for change in copy.changes(person.home)} for person in everybody}
    meter.part("before")
    computer, upgraded = View(copy.real), View(copy.root)
    said = convert_rehearse._packages(copy, spec, meter, PROGRAM)
    meter.part("upgrade")
    for call in trial.calls(copy.root):
        log.info("the boot loader, in the copy only: %s", call)
    if said["code"]:
        log.error("the copy did not become CaramOS 2: %s\n%s", said["code"], said["detail"])
        return [*map(str, _failed(upgraded, said, computer)), *meter.end(_written(copy))]
    found = [Finding.read(line) for line in _finished(copy, spec)]
    meter(done=CHECKED)
    meter.part("finish")
    before, after = computer.versions(), upgraded.versions()
    came = [name for name in {*before, *after} if before.get(name) != after.get(name)]
    found += _system(copy, everybody, came)
    for person in everybody:
        touched = [change for change in copy.changes(person.home)
                   if change.path.is_relative_to(person.home) and change.path not in seen[person.uid]]
        found += [Finding("place", texts.printable(str(path)), person.name) for path in changes.of_a_home(touched, [])[:LINES]]
    for number, person in enumerate(open_ones):
        found += _compared(person, first[person.uid], _account(copy, person, edition), copy.root)
        meter(done=CHECKED + (100 - CHECKED) * (number + 1) // len(open_ones))
    for person in everybody:
        found += _session(copy, person)
        if person.uid in closed:
            log.warning("the account %s could not be read: %s", person.name, closed[person.uid])
            found.append(Finding("closed" if copy.reaches(person.home) else "away", account=person.name))
    meter.part("accounts")
    return [*map(str, dict.fromkeys(found)), *meter.end(_written(copy))]


def _failed(upgraded: View, said: dict, computer: View | None = None) -> list[Finding]:
    """Why the upgrade did not come to its end: two packages with the same file, the packages that are half there, or what apt
    said. `computer` is the one before the upgrade, whose programs the person knows."""
    if said["code"] == "apt" and computer is not None:
        old = {match["name"] if match["architecture"] in (None, "all", "amd64") else f"{match['name']}:{match['architecture']}"
               for match in map(steps.CLASH.match, said["detail"].splitlines()) if match}
        if old:
            log.error("a new package has a file of %s and does not replace it", ", ".join(sorted(old)))
            return [Finding("clash", name) for name in _brought_by(computer, old)[:LINES]]
    if said["code"] == "apt":
        states = upgraded.states()
        broken = [name for name in sorted(install.unclean(states)) if states[name][1].startswith("half-")]
        if broken:
            # An app of another maker can be taken away and come back afterwards. Proton VPN's script wants a systemd that runs.
            others = packages_module.of_others(_view(computer.root), broken) if computer is not None else set()
            return [Finding("clash" if name in others else "package", name) for name in broken[:LINES]]
    if said["code"] == "room":
        return [Finding("room")]
    code = said["code"] if said["code"] in steps.CODES else "apt"
    return [Finding(code, convert_rehearse._last_line(said["detail"]) or said["code"])]


def _brought_by(computer: View, old: Collection[str]) -> list[str]:
    """The programs that somebody installed and that need these packages, also through others: Octave, and not the library
    that it brought. Those with an entry in the menu when there are any, and the packages themselves when nobody asked for
    anything that needs them."""
    states = computer.states()
    there = {name for name, (_, state) in states.items() if state == "installed"}
    needed: dict[str, set[str]] = {}
    for name, words in computer._query("${Depends}, ${Pre-Depends}, ${Recommends}").items():
        for part in re.split("[,|]", " ".join(words)):
            if part.split():
                needed.setdefault(part.split()[0].removesuffix(":any"), set()).add(name)
    found, todo = set(old), list(old)
    while todo:
        for name in needed.get(todo.pop(), ()):
            if name in there and name not in found:
                found.add(name)
                todo.append(name)
    chosen = packages_module._chosen(computer.root, found - set(old))
    # A tool of the command line that came along (openmpi-bin) says less than the program in the menu.
    return sorted(packages_module._in_the_menu(computer.root, chosen) or chosen) or sorted(old)


def _finished(copy: Copy, spec: dict) -> list[str]:
    """finish.look(), in the copy and in a process of its own: by now its python is another one."""
    order = copy.command(*PYTHON, PROGRAM, "", "finish")
    try:
        done = subprocess.run(order, env=copy.environment, input=json.dumps(spec | {"root": str(copy.inside)}) + "\n",
                              stdout=subprocess.PIPE, text=True, errors="replace", timeout=FINISH_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        return [str(Finding("dpkg", f"the checks took longer than {FINISH_SECONDS} seconds"))]
    for line in done.stdout.splitlines():
        message = json.loads(line)
        if "log" in message:
            log.info("%s", message["log"])
        if "said" in message:
            return message["said"]
    return [str(Finding("dpkg", f"the checks ended with {done.returncode}"))]


def _system(copy: Copy, everybody: list[Person], came: list[str]) -> list[Finding]:
    known = changes.owners(copy.real, copy.root, came)
    outside = [change for change in copy.changes() if not any(change.path.is_relative_to(person.home) for person in everybody)]
    touched, counted = changes.of_the_system(outside, known, [f"/{trial.POLICY}", "/etc/apt/sources.list"], WRITTEN)
    log.info("the system: %s; packages: %s", convert_rehearse._numbers(counted), len(came))
    touched = [path for path in touched if not USUAL.fullmatch(str(path)) and not _of_cups(copy.real, path)]
    taken = _taken(copy.real, outside, known.files, came)
    lost = [path for path in touched if not os.path.lexists(copy.root / path.relative_to("/"))]
    notes = _notes_of_ucf(copy.real)
    other = [path for path in (*touched, *taken) if path not in lost and not MADE_ANEW.fullmatch(str(path))
             and not (str(path) in notes and _as_it_came(copy.real, path, notes)) and not _is_the_same(copy.real, copy.root, path)]
    # Those of PHP go to files that only ucf knows.
    links = {path for path in lost if path.is_relative_to("/etc")
             and ((target := changes._target(copy.real, str(path))) in known.files or target in notes)}
    if links:
        log.info("links to files of packages that go: %s", " ".join(map(str, sorted(links))))
        lost = [path for path in lost if path not in links]
    # dpkg itself writes over the ones in `taken`: that a script names the path as well, as python3.14's do, says nothing about them.
    made = _by_a_script([copy.real, copy.root], [path for path in (*lost, *other) if path not in taken])
    if made:
        log.info("written by the scripts of packages: %s", " ".join(map(str, made)))
    lost, other = ([path for path in paths if path not in made] for paths in (lost, other))
    if not aside.can_keep(copy.real, [*lost, *other]) and not set(taken).isdisjoint(other):
        # They went without a word until 1.7.0.4, and the copy for the way back has them: no reason to refuse a computer.
        log.warning("files of nobody in the places of new packages, not put aside: %s", " ".join(path for path in map(str, other) if Path(path) in taken))
        other = [path for path in other if path not in taken]
    if aside.can_keep(copy.real, [*lost, *other]):
        saved, lost, other = sorted([*lost, *other]), [], []
    else:
        saved = []
    programs = {path: name for path in (*lost, *other) if (name := _program(copy.real, path))}
    lost, other = ([path for path in paths if path not in programs] for paths in (lost, other))
    moved = {"MariaDB"} if "mariadb-server" in came and mysql.moved(copy.real) else set()
    data = sorted({*programs.values(), *_databases_gone(copy.real, copy.root), *moved})
    kept = sorted(change.path for change in outside if change.kind == changes.ADDED and KEPT.fullmatch(change.path.name)
                  and not _of_the_installer(copy.real, change.path.with_suffix("")))
    return [*(Finding("data", name) for name in data[:LINES]),
            *(Finding("system", texts.printable(str(path))) for path in lost[:LINES]),
            *(Finding("rewritten", texts.printable(str(path))) for path in other[:LINES]),
            *(Finding("saved", str(path)) for path in saved),
            *(Finding("kept", texts.printable(str(path.with_suffix("")))) for path in kept[:LINES])]


# The sources go to the new release: that is what the upgrade is for. The other two are taken away by the new packages, on
# every computer: tzdata has the time zone in /etc/localtime alone, and Mint's codecs are installed with the upgrade.
USUAL = re.compile(r"/etc/apt/sources\.list\.d/[^/]+\.(?:list|sources)|/etc/timezone|/usr/share/applications/mint-meta-codecs\.desktop")
# What packages write anew from their own files, on a fresh computer too. It is only not worth a word: one that goes stops.
# base-files and kmod write only over a file that is still as they made it, `.dpkg-old` is what a script keeps of the time
# before, and /root/.cache is what programs of root can make again.
MADE_ANEW = re.compile(r"/etc/caramos/identity/.+|/etc/console-setup/(?:[^/]+\.gz|[^/]+\.acm|cached_[^/]+(?<!\.sh))|/etc/locale\.gen|/etc/profile"
                       r"|/etc/modules|/etc/.+\.dpkg-old|/root/\.(?:profile|bashrc|cache/.+)|/usr/lib/cups/backend/[^/]+"
                       r"|/usr/share/fonts/X11/[^/]+/(?:encodings\.dir|fonts\.alias)|/usr/share/emacs/site-lisp/.+\.elc")
# setupcon writes these three from the settings of the keyboard and of the console. What it puts between the lines of its
# template depends on the moment: without a console, as in an update, there is one call of kbd_mode, and else one for each
# (seen on every computer that had an update of console-setup).
OF_THE_CONSOLE = re.compile(r"/etc/console-setup/cached_setup_(?:keyboard|font|terminal)\.sh")
CONSOLE_LINE = re.compile(r"\s*(?:kbd_mode '-[aksu]'|loadkeys '/(?:etc/console-setup|usr/share)/[^']+'"
                          r"|setfont(?: '-\w'| '/(?:etc/console-setup|usr/share)/[^']+')+|printf '\\033%%[@G]')"
                          r"(?: [<>] '?/dev/(?:null|tty\d*)'?)?\s*|\s*")
# Settings `NAME=value` that the scripts of their packages write anew with the same values: with quotes or without, in the
# order of the package, and those of the language in /etc/locale.conf with a link at the old place.
OF_VALUES = re.compile(r"/etc/default/(?:keyboard|console-setup|locale)|/etc/locale\.conf")
# A conversion passes over the files of the language, which it does not change but for the full name of vi_VN. Here a whole
# release goes by, so their values are compared like the others.
WRITTEN = tuple(pattern for pattern in changes.WRITTEN_BY_PROGRAMS if not pattern.match("/etc/default/locale"))


# Here nobody but packages and their scripts puts a file (/usr/local is the place for everybody else).
OF_PACKAGES = Path("/usr")
SCRIPTS = ("preinst", "postinst", "prerm", "postrm", "config")
# A name with a wildcard, as libwine writes its `zlib*.dll`. One that begins with the wildcard fits everything and says nothing.
WITH_WILDCARD = re.compile(r"(?<![\w.+*?-])[\w.+-]{3,}[*?][\w.+*?-]*")


# What people call them. The folder and the account of MySQL are MariaDB's as well.
SERVERS = {"mysql": "MySQL", "postgresql": "PostgreSQL", "postgres": "PostgreSQL", "mongodb": "MongoDB"}


def _program(real: Path, path: Path) -> str:
    """The program whose data this is, or "": of a folder in /var/lib, or of an account that a package has made for its service,
    as when somebody has moved the databases to another drive."""
    if path.is_relative_to("/var/lib") and len(path.parts) > 4:
        name = path.parts[3]
    else:
        try:
            owner = (real / path.relative_to("/")).lstat().st_uid
        except OSError:
            return ""
        name = _services(real).get(owner, "")
    return _called(real, name)


def _called(real: Path, name: str) -> str:
    if name == "mysql" and (real / "var/lib/dpkg/info/mariadb-server.list").exists():
        return "MariaDB"
    return SERVERS.get(name, name)


def _services(real: Path) -> dict[int, str]:
    lines = [line.split(":") for line in (real / "etc/passwd").read_text(encoding="utf-8", errors="replace").splitlines()]
    return {int(line[2]): line[0] for line in lines if len(line) > 2 and line[2].isdigit() and 0 < int(line[2]) < 1000}


def _databases_gone(before: Path, after: Path) -> set[str]:
    """What a server writes in its own folder is its own business (changes.DATA_OF_SERVERS). But each database is a folder in there,
    and one that is not there afterwards is somebody's work."""
    found = set()
    for place in changes.DATA_OF_SERVERS:
        folder = before / place[1:]
        try:
            names = [path.name for path in folder.iterdir() if path.is_dir() and not path.name.startswith("#")]
        except OSError:
            continue
        if any(not (after / place[1:] / name).is_dir() for name in names):
            found.add(_called(before, "mysql"))
    return found


def _taken(real: Path, outside: Sequence[changes.Change], files: Collection[str], came: Collection[str]) -> list[Path]:
    """Files that no package had, in places where a new one has a file: dpkg writes over them and says nothing. A link to a file
    of a package is nobody's work, as ldconfig makes them."""
    here = [change for change in outside if change.kind == changes.CHANGED and not change.folder and changes.merged(str(change.path)) in files]
    before = changes.owners(real, real, came).files if here else frozenset()
    return [change.path for change in here if (path := changes.merged(str(change.path))) not in before
            and not any(pattern.match(path) for pattern in WRITTEN)
            and changes._target(real, str(change.path)) not in files]


def _by_a_script(roots: Sequence[Path], paths: Sequence[Path]) -> set[Path]:
    """Those below /usr that a script of a package of these computers names, by the name of the file or with a wildcard in it: it
    has made them, and makes them anew. In /etc that says nothing, for there a script names the very files that people change."""
    asked = [path for path in paths if path.is_relative_to(OF_PACKAGES) and not path.is_relative_to("/usr/local")]
    if not asked:
        return set()
    names = {path: re.compile(rf"(?<![\w.+-]){re.escape(path.name)}(?![\w+-])") for path in asked}
    found: set[Path] = set()
    for root in roots:
        for file in (path for kind in SCRIPTS for path in (root / "var/lib/dpkg/info").glob(f"*.{kind}")):
            try:
                text = file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            patterns = set(WITH_WILDCARD.findall(text))
            found.update(path for path in asked if path not in found and (
                names[path].search(text) or any(fnmatch.fnmatchcase(path.name, pattern) for pattern in patterns)))
    return found


def _is_the_same(before: Path, after: Path, path: Path) -> bool:
    """Whether a file of the computer says after the upgrade what it said before: nobody has lost anything by it."""
    old, new = _content(before, path), _content(after, path)
    if old is None:
        # Gone from the computer since the copy was made, or no file at all.
        return False
    if old == new:
        return True
    if new is None:
        return False
    if OF_THE_CONSOLE.fullmatch(str(path)):
        there = set(new.splitlines())
        return all(line in there or CONSOLE_LINE.fullmatch(line) for line in old.splitlines())
    if OF_VALUES.fullmatch(str(path)):
        values, now = _assigned(old), _assigned(new)
        # vi_VN becomes vi_VN.UTF-8, as in finish.look(): the same locale by its full name.
        return values is not None and now is not None and all(now.get(key, "") in (value, f"{value}.UTF-8" if value else "") for key, value in values.items())
    return False


def _content(root: Path, path: Path) -> str | None:
    """Of a file of that computer, also through a link, whose target is a path there."""
    for _ in range(8):
        file = root / path.relative_to("/")
        try:
            if file.is_symlink():
                path = Path(os.path.normpath(path.parent / file.readlink()))
                continue
            return file.read_bytes().decode("utf-8", "surrogateescape") if file.is_file() else None
        except OSError:
            return None
    return None


def _assigned(text: str) -> dict[str, str] | None:
    """The settings in it. None when it has something else, which somebody has written."""
    found = {}
    for line in text.splitlines():
        name, equal, value = line.strip().partition("=")
        if name.startswith("#") or not name and not equal:
            continue
        if not equal or not name.isidentifier():
            return None
        found[name] = value.strip().strip("\"'")
    return found


# cups' own list of the printers, for old programs. cups-bsd takes the link away with each of its versions, and cups-daemon makes
# it anew only while cups runs: neither here nor during the upgrade. The list itself is made at every start of cups.
PRINTERS = Path("/etc/printcap")


def _of_cups(root: Path, path: Path) -> bool:
    link = root / path.relative_to("/")
    return path == PRINTERS and link.is_symlink() and link.readlink() == Path("/run/cups/printcap")


# The installer (user-setup-apply of Ubiquity) writes this file for whoever chose to log in without a password.
LOGIN = Path("/etc/lightdm/lightdm.conf")
LOGIN_LINE = re.compile(r"\s*(?:\[Seat:\*\]|autologin-(?:guest|user|user-timeout)=.*|)")


def _of_the_installer(root: Path, path: Path) -> bool:
    """Whether a settings file that stays has nothing in it but what the installer wrote. No person knows of that one."""
    if path != LOGIN:
        return False
    try:
        text = (root / path.relative_to("/")).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        # Gone from the computer since the copy was made: nobody loses it by the upgrade.
        return True
    return all(LOGIN_LINE.fullmatch(line) for line in text.splitlines())


def _as_it_came(root: Path, path: Path, known: dict[str, str]) -> bool:
    """Whether a settings file is the one that its package wrote, by ucf's notes: nobody has changed anything in it. One
    that has gone from the computer meanwhile is nobody's loss."""
    try:
        content = (root / path.relative_to("/")).read_bytes()
    except FileNotFoundError:
        return True
    return known.get(str(path)) == hashlib.md5(content, usedforsecurity=False).hexdigest()


def _notes_of_ucf(root: Path) -> dict[str, str]:
    try:
        lines = (root / "var/lib/ucf/hashfile").read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return {}
    return {path: total for line in lines for total, _, path in [line.partition("  ")]}


def _account(copy: Copy, person: Person, edition: str) -> dict:
    order = copy.command("setpriv", "--no-new-privs", *PYTHON, PROGRAM, "", "account", str(person.uid), edition)
    try:
        done = subprocess.run(order, env=copy.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                              timeout=LOGIN_SECONDS, check=False)
        said = json.loads(done.stdout.splitlines()[-1]) if done.stdout else {
            "why": convert_rehearse._last_line(done.stderr) or f"it ended with {done.returncode}"}
    except subprocess.TimeoutExpired:
        said = {"why": f"it took longer than {LOGIN_SECONDS} seconds"}
    # Only the numbers: what an account has set is nobody's business.
    log.info("the account %s: %s", person.name, said.get("why") or f"{len(said['settings'])} settings, {len(said['there'])} names")
    return said


# The Start menu of Xfce has a tile for the calendar on every computer, and Mint 27 has another calendar. The menu of the new
# release opens that one when it knows it, and then the old name is no loss.
CALENDAR, NEW_CALENDAR = "app org.gnome.Calendar.desktop", b"org.x.clockenstein.Calendar.desktop"
MENU = "usr/lib/*/xfce4/panel/plugins/libcaramos-launcher.so"


def _compared(person: Person, before: dict, after: dict, root: Path) -> list[Finding]:
    """`root`: the computer after the upgrade."""
    if why := before.get("why") or after.get("why"):
        return [Finding("account", why, person.name)]
    changed, lost = account.compare(before, after)
    if CALENDAR in lost and any(NEW_CALENDAR in path.read_bytes() for path in root.glob(MENU)):
        lost.remove(CALENDAR)
    found = [Finding("account", f"{len(changed)} settings are not what they were", person.name)] if changed else []
    return found + [Finding(f"{LOST_BY}{kind}", texts.printable(name), person.name)
                    for kind, _, name in (word.partition(" ") for word in lost)]


def _session(copy: Copy, person: Person) -> list[Finding]:
    """The kind of session that the account chose at its last login."""
    for path in (copy.real / "var/lib/AccountsService/users" / person.name, copy.real / person.home.relative_to("/") / ".dmrc"):
        try:
            match = SESSION.search(_of_somebody(path))
        except OSError:
            continue
        if match:
            there = [any((root / folder / f"{match[1]}.desktop").exists() for folder in SESSIONS) for root in (copy.real, copy.root)]
            return [Finding(f"{LOST_BY}session", texts.printable(match[1]), person.name)] if there == [True, False] else []
    return []


def _of_somebody(path: Path) -> str:
    """The beginning of a file that an account can put there, for root: no link, no pipe that nobody writes into, no device."""
    with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            return ""
        return file.read(1 << 16).decode("utf-8", "replace")


def _written(copy: Copy) -> int:
    """The bytes that the copy takes on the disk. A file with two names is there once."""
    files = {(found.st_dev, found.st_ino): found.st_blocks for layer in copy.layers for path in _walk(layer.upper)
             for found in [path.lstat()]}
    return sum(files.values()) * 512


def _walk(folder: Path) -> Iterator[Path]:
    for place, folders, files in os.walk(folder):
        for name in (*folders, *files):
            yield Path(place, name)


# -- in the copy -------------------------------------------------------------------------------------------------------
def _view(root: Path) -> UpgradeView:
    return UpgradeView(root, root / WORK.relative_to("/"))


def packages(root: Path, spec: dict, tell: Tell) -> dict:
    """The upgrade itself, as the computer will do it."""
    view = _view(root)
    with _followed(root, {pair for path in view.archives.glob("*.deb") if (pair := package_of(path.name))}, tell):
        outcome = steps.run(view, spec["names"], spec["off"], spec["before"]["removals"], lambda percent: tell(done=percent),
                            moved=spec.get("moved", {}), added=spec["before"].get("added", ()), repair=spec.get("repair", False))
    return {"code": outcome.code, "detail": outcome.detail}


# What dpkg writes down of every package: `2026-12-26 18:30:01 status unpacked vlc:amd64 3.0.23-1`.
STATUS = re.compile(r"^\S+ \S+ status (unpacked|installed) (\S+) (\S+)$")
FOLLOW_SECONDS = 1.0


@contextlib.contextmanager
def _followed(root: Path, comes: Collection[tuple[str, str]], tell: Tell) -> Iterator[None]:
    """Tell how many of the packages that come are unpacked and set up, from dpkg's own notes. The percent of apt is no measure
    of the time: on an old hard disk it stands still for minutes while hundreds of packages are unpacked."""
    log_file, done, ended = root / "var/log/dpkg.log", {"unpacked": set(), "installed": set()}, threading.Event()
    begin = log_file.stat().st_size if log_file.exists() else 0

    def follow() -> None:
        place, rest, last = begin, "", None
        while True:
            over = ended.wait(FOLLOW_SECONDS)
            with contextlib.suppress(OSError):
                with log_file.open("rb") as file:
                    file.seek(place)
                    new = file.read()
                place += len(new)
                *lines, rest = (rest + new.decode("utf-8", "replace")).split("\n")
                for match in filter(None, map(STATUS.match, lines)):
                    if (pair := (re.sub(":(?:amd64|all)$", "", match[2]), match[3])) in comes:
                        done[match[1]].add(pair)
            unpacked, ready = len(done["unpacked"]), len(done["installed"])
            if (unpacked, ready) != last and unpacked and comes:
                last = unpacked, ready
                # Most of the time goes into writing the files. The rest of the bar is the kernel and the menu.
                tell(done=90 * (2 * unpacked + ready) // (3 * len(comes)), packages=[unpacked, ready, len(comes)])
            if over:
                break
        tell(packages=[])

    follower = threading.Thread(target=follow, daemon=True)
    follower.start()
    try:
        yield
    finally:
        ended.set()
        follower.join()


def checked(root: Path, spec: dict) -> list[str]:
    """finish.look(), and once more a look at every home by root: the look before the download has passed them all."""
    before = finish.Before(**spec["before"])
    found = finish.look(_view(root), before)
    return found + [str(Finding("account", item.code, item.user)) for item in homes.look(root, before.edition) if item.code in HOMES]
