"""The engine: from the question to the person to the end of the package (design 4.6). caramos-convert.service runs it, and
at a start of the computer caramos-convert-resume.service, with --boot.

    look      what this computer is, and what a conversion would do; nothing changes
    ask       the person, in the window (dialogue.py). A yes from a terminal is in answer.json (cli.py)
    fetch     the packages, into the private cache
    rehearse  all that follows, on a copy that is thrown away. Nothing begins until it went well (rehearse.py)
    snapshot  a Timeshift copy, when the person wants one
    mint      a Mint 22, 22.1 or 22.2 goes to 22.3, with Mint's own steps (mint_upgrade.py)
    caramos   the files in the way move aside, and the packages come (install.py)
    finish    the checks, and the end of this package (finish.py)

Until the journal is written, a computer that is switched off is the Mint that it was. From then on every stage takes what
it needs from the journal, and a start of the computer goes on with it. There is only one engine at a time, and it holds
caramos-ota's lock and a logind inhibitor from the journal to the purge. All modules of the package are loaded before
anything begins: at the end their files are gone.
"""

from __future__ import annotations

import collections
import contextlib
import dataclasses
import json
import logging
import os
import select
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

from . import (again, checks, cli, dialogue, finish, install, journal, locks, mint_upgrade, rehearse, series, sources, stopping,
               support, texts, timeshift)
from .boot_guard import BootGuard
from .checks import Offer
from .finish import CACHE, result
from .journal import FINISH_STAGE, JOURNAL, MINT_STAGE, Journal
from .mint_upgrade import MintUpgrade, MintUpgradeError
from .view import View, ViewError

log = logging.getLogger("caramos_convert")

LOG = Path("var/log/caramos-convert.log")
# Of a failure in the middle, for "Chi tiết".
LAST_LINES: collections.deque[str] = collections.deque(maxlen=40)
# With so many characters in a line the message stays under the 64 KiB that the window takes (LINE_LIMIT), also when each
# of them is written as \uXXXX.
LINE_LENGTH = 250
SYSTEM_UPDATE = "caramos-ota-system-update.service"
# How often something is looked at again that another program has to end first.
PAUSE = 2
# For the lock of another engine, and between two messages about caramos-ota's.
LOCK_SECONDS = 2
# At a start nobody can log in meanwhile.
BOOT_LOCK_SECONDS = 60
INHIBITOR_SECONDS = 10
# So often the download and the rehearsal are done, when something newer has come out or somebody has changed the computer
# meanwhile. After that nothing begins.
ROUNDS = 5
# Problems of an offer that only say that a source does not answer now (checks.py): after a yes they end the download.
UNREADABLE = ("source", "offline")
# So many starts of the computer try to finish a conversion. Then the reminder after the login offers "Thử lại".
STARTS = 3
WAIT, LOOKING = {"type": "wait"}, {"type": "looking"}
# The font of Mint's console lacks most Vietnamese letters; console-setup-linux, which brings that one, has this one too.
CONSOLE_FONT = "/usr/share/consolefonts/Vietnamese-Fixed16.psf.gz"
# So long the last sentence stays before the computer restarts.
READING_SECONDS = 5
GRUB_ENVIRONMENT = "/boot/grub/grubenv"
# No letter with a hook above (ả, ể, ở…): Plymouth shows those as boxes.
BOOT_WORDS = {
    "vi": {
        "working": "CaramOS đang hoàn tất việc cài đặt, đừng tắt máy.",
        "done": "Xong. Máy sẽ tự tắt rồi bật lại một lần, sau đó vào CaramOS.",
    },
    "en": {
        "working": "CaramOS is finishing the installation. Please leave the computer on.",
        "done": "Done. The computer restarts once more, then CaramOS starts.",
    },
}
# What logind tells a person who shuts the computer down meanwhile.
INHIBITED = {"vi": "Máy đang chuyển sang CaramOS", "en": "This computer is being converted to CaramOS"}


@dataclasses.dataclass
class Found:
    """What a look has found: the message for the person, and what the install needs beside it. `upgrade` is the plan of
    Mint's own upgrade, for the journal."""

    offer: dict
    names: list[str]
    edition: str
    upgrade: dict | None

    def fits(self, yes: str) -> bool:
        """Whether this is still the offer that somebody agreed to."""
        return cli.offer_digest(self.offer) == yes and not texts.stops(self.offer)


# -- looking -----------------------------------------------------------------------------------------------------------
def look(root: Path) -> dict:
    """For caramos-convert in a terminal, which holds the engine's lock: the offer, or a result that says why there is
    none."""
    found = examine(View(root, root / CACHE), lambda message: cli.write_status(root, "look", message))
    return found.offer if isinstance(found, Found) else found


def examine(view: View, say: Callable[[Mapping], None]) -> Found | dict:
    """What this computer would become. A result instead when it is refused, or when a conversion was cut here already."""
    root = view.root
    try:
        code, edition = support.ask(root, 'caramos_convert_support "$1" "$(dpkg --print-architecture)"').split()
        if code != "ok":
            return result(code, support.ask(root, f"caramos_convert_refusal {code}"))
        if edition == "-":
            return result("half")
        release, codename = support.release(root)
        while True:
            if checks.busy(root):
                say(WAIT)
                while checks.busy(root):
                    time.sleep(PAUSE)
                say(LOOKING)
            offer, names = checks.look(view, edition, release, codename, timeshift=timeshift.state(root))
            # What another program was installing meanwhile seemed to be broken.
            if not checks.busy(root):
                return Found(_message(offer), names, edition, view.upgrade.record() if view.upgrade else None)
    except Exception:
        log.exception("the look failed")
        return result("internal")


def _message(offer: Offer) -> dict:
    """As it comes out of a file or a pipe."""
    return json.loads(json.dumps({"type": "offer", **dataclasses.asdict(offer)}))


def _only_unreadable(found: Found | dict) -> str:
    """When the only problems that stop this offer are sources that cannot be read now (no network, a server away): their
    lines, as _difference() writes them. "" otherwise."""
    if not isinstance(found, Found):
        return ""
    stopping = [problem for problem in found.offer["problems"] if problem["stops"]]
    if not stopping or any(problem["code"] not in UNREADABLE for problem in stopping):
        return ""
    return "\n".join(f"{problem['code']}: {problem['detail']}".rstrip(": ") for problem in stopping)


def _waits(found: Found | dict) -> dict | None:
    """The result when a release that is halfway out is all that is new since the yes: nothing on the computer is another."""
    if not isinstance(found, Found) or not texts.only_waits(found.offer):
        return None
    return result(texts.WAIT, "\n".join(problem["detail"] for problem in found.offer["problems"] if problem["code"] == texts.WAIT))


def _difference(old: Mapping, new: Mapping) -> str:
    """What the offer says now that it did not say when the person agreed to it, one line for each."""
    lines = [f"{problem['code']}: {problem['detail']}".rstrip(": ") for problem in new["problems"] if problem["stops"]]
    if old.get("type") == "offer":
        lines += [f"{problem['code']}: {names}" for problem in new["problems"] if problem["code"] in texts.UNTRIED
                  if (names := " ".join(name for name in problem["detail"].split() if name not in texts.untried(old)))]
        # With home-none nobody can be tried, and the accounts are named there.
        if not any(problem["code"] == "home-none" for problem in new["problems"]):
            lines += [f"can-try: {name}" for name in texts.untried(old) if name not in texts.untried(new)]
        lines += [f"+ {name}" for name in new["adds"] if name not in old["adds"]]
        lines += [f"- {name}" for name in old["adds"] if name not in new["adds"]]
        if not any(problem["code"] == "removes" for problem in new["problems"]):
            lines += [f"removes: {name}" for name in new["removes"] if name not in old["removes"]]
    return "\n".join(lines)


# -- the engine ---------------------------------------------------------------------------------------------------------
class Engine:
    def __init__(self, root: Path, *, boot: bool, asked_by: int | None, answer: dict | None = None,
                 rehearsal: bool = False) -> None:
        """`rehearsal`: this one works in the copy (rehearse.packages), where there is no network."""
        self.root, self.boot, self.answer, self.rehearsal = root, boot, answer, rehearsal
        self.view = View(root, root / CACHE)
        self.talk = dialogue.Dialogue(root, asked_by, silent=boot or answer is not None)
        self.stage, self.done, self.spans = "look", 0, {}
        self.said: Mapping = {}
        self.copied = False

    # --- with a person, or with the answer of one

    def run(self) -> int:
        """The exit status."""
        old = cli.read_status(self.root) or {}
        unfinished = (self.root / JOURNAL).exists()
        if self.answer is None and not self.talk.open() and not unfinished:
            log.warning("nothing begins without somebody to ask")
            return cli.NOT_FINISHED
        # Of a conversation that is over.
        (self.root / cli.RESULT).unlink(missing_ok=True)
        yes = self.answer["offer"] if self.answer else ""
        snapshot = bool(self.answer and self.answer.get("snapshot"))
        found: Found | dict | None = None
        while True:
            if (self.root / JOURNAL).exists():
                outcome = self._guarded(self._go_on)
            else:
                found = found or self._look(quiet=bool(yes))
                if not yes and self.talk.closed:
                    return self._later()
                outcome = found
                if isinstance(found, Found) and not found.fits(yes):
                    # After a yes the window may be closed, and the person gone.
                    if yes and (waits := _waits(found)):
                        outcome = waits
                    elif self.answer is not None or yes and not self.talk.open():
                        outcome = self._keep({**result("stopped", _difference(old, found.offer)), "changed": True})
                    else:
                        self.stage = "ask"
                        given = self.talk.ask("ask", found.offer, "start", "later", "check")
                        if given is None or given["answer"] == "later":
                            return self._later()
                        # A yes to an offer with a problem that stops is one to nothing.
                        if given["answer"] == "start" and not texts.stops(found.offer):
                            yes, old = cli.offer_digest(found.offer), found.offer
                            snapshot = bool(given.get("snapshot")) and found.offer["timeshift"] == timeshift.READY
                        else:
                            yes, found = "", None
                        continue
                if isinstance(outcome, Found):
                    outcome = self._guarded(self._convert, found, yes, snapshot)
                    if isinstance(outcome, Found):
                        found, yes = outcome, "changed"
                        continue
                found = None
            if outcome["ok"] or not self._show(outcome):
                return cli.result_code(outcome)

    def _look(self, *, quiet: bool = False) -> Found | dict:
        """`quiet`: the person has said yes already, and the window goes on showing its bar."""
        def say(message: Mapping) -> None:
            if message is WAIT:
                self._wait()
            elif quiet:
                self._progress(self.stage, self.done)
            else:
                self.talk.say(self.stage, message)

        if not quiet:
            self.stage = "look"
            say(LOOKING)
        with stopping.at_once():
            return examine(self.view, say)

    def _later(self) -> int:
        """Nothing was changed, and nothing stays but the package."""
        log.info("not now")
        shutil.rmtree(self.view.work, ignore_errors=True)
        cli.remove_status(self.root)
        return cli.NOT_FINISHED

    def _show(self, outcome: dict) -> bool:
        """A result that is not CaramOS. Whether the person wants another try. The stage is `ask` meanwhile: the postinst
        leaves a unit alone that works, and opening the package again is another try too."""
        self.stage = "ask"
        if outcome["code"] == "stopped":
            # A window that is closed by now has been closed at the question.
            self.talk.say("ask", outcome)
            return False
        if not self.talk.open():
            self.talk.say("ask", self._keep(outcome))
            return False
        self.done = 0
        return self.talk.ask("ask", outcome, "retry") is not None

    def _keep(self, outcome: dict) -> dict:
        """A result that nobody sees now, for the reminder at the next login. Not one for a terminal, and not with a
        journal: the reminder says by itself that a conversion is unfinished."""
        if self.answer is None and not (self.root / JOURNAL).exists():
            try:
                journal.replace_file(self.root / cli.RESULT, json.dumps(outcome, ensure_ascii=False) + "\n")
            except OSError:
                log.exception("the result for the next login")
        return outcome

    def _guarded(self, work: Callable[..., Found | dict], *args: object) -> Found | dict:
        """An error of our own is a result too."""
        try:
            return work(*args)
        except Exception:
            log.exception("the conversion stopped")
            return self._failed()

    def _failed(self) -> dict:
        return result("half", "\n".join(LAST_LINES)) if (self.root / JOURNAL).exists() else result("internal")

    # --- the stages

    def _convert(self, found: Found, yes: str, snapshot: bool) -> Found | dict:
        """From the yes on. When the computer is not the one of the offer any more: what it is now, and nothing has
        changed."""
        LAST_LINES.clear()   # of a try before: its reason (a full disk) may be gone, and the page must not name it again
        self.spans = ({"fetch": (0, 30), "rehearse": (30, 64), "mint": (64, 76), "caramos": (76, 98)} if found.upgrade else
                      {"fetch": (0, 35), "rehearse": (35, 70), "caramos": (70, 98)})
        self.done = 0
        newer, changed = result("fetch-failed", "every time something newer has come out"), result(rehearse.CODE, "changed")
        ended = newer
        for _ in range(ROUNDS):
            try:
                stopped = self._download(found)
                if not stopped:
                    # A release that begins to come out now would send the person away, with everything here already.
                    self.view.keep()
                    before = rehearse.state(self.root)
                    stopped = self._rehearse(found)
                    # dpkg writes its status only at its end, so one that is still at work shows by its lock alone.
                    if stopped and (checks.busy(self.root) or rehearse.state(self.root) != before):
                        log.warning("somebody changed the computer during the rehearsal, so once more")
                        ended = changed
                        with self._dpkg():
                            continue
            except StopAsked:
                log.info("asked to stop, and nothing has changed")
                return result("stopped")
            if not stopped and snapshot and not self.copied:
                stopped = self._copy()
            if stopped:
                return stopped
            with contextlib.ExitStack() as held:
                self._lock(held)
                again = self._look(quiet=True)
                if unreadable := _only_unreadable(again):
                    # A server that does not answer now is no change of the offer: asked again, the person could only
                    # say yes to the same thing once more, as often as the server is away. "Thử lại" of the result.
                    log.warning("the sources cannot be read now, so the download ends here: %s", unreadable)
                    return result("fetch-failed", unreadable)
                if waits := _waits(again):
                    return waits
                if not isinstance(again, Found) or not again.fits(yes):
                    return again
                # A newer version of something has come out since the download began: nobody has tried that one.
                if again.offer["download_bytes"]:
                    found, ended = again, newer
                    continue
                self._inhibit(held)
                try:
                    # The Timeshift copy can take an hour. What was rehearsed has to be the computer as it is now, and to
                    # stay so until the journal is there.
                    with self._dpkg():
                        if rehearse.state(self.root) != before:
                            log.warning("somebody changed the computer after the rehearsal, so once more")
                            found, ended = again, changed
                            continue
                        made = install.begin(self.view, again.names, again.edition, self.root, again.upgrade)
                except ViewError as error:
                    log.error("it cannot begin: %s", error)
                    return self._look(quiet=True)
                return self._stages(made, held)
        return ended

    def _download(self, found: Found) -> dict | None:
        """The stage `fetch`. None to go on."""
        self._progress("fetch", self.done)
        try:
            with stopping.at_once():
                mint_upgrade.fetch(self.view, install.wanted(found.names, found.edition), self._stoppable(self._bar("fetch")))
            return None
        except (OSError, ViewError) as error:
            log.error("the download stopped: %s", error)
            return result("fetch-failed", short(str(error)))

    def _rehearse(self, found: Found) -> dict | None:
        """The stage `rehearse`. None to go on: the real conversion begins by itself."""
        self._progress("rehearse", self.done)
        with stopping.at_once():
            return rehearse.run(self.view, found, say=self._stoppable(self._bar("rehearse")))

    def _stoppable(self, bar: Callable[[int, int], None]) -> Callable[[int, int], None]:
        """The person can stop as long as nothing has changed."""
        def show(done: int, whole: int) -> None:
            if self.talk.stop_asked():
                raise StopAsked
            bar(done, whole)

        return show

    def _copy(self) -> dict | None:
        """The stage `snapshot`. None to go on."""
        self._progress("snapshot", self.done, total=0)
        try:
            with stopping.at_once():
                timeshift.create(log)
            self.copied = True
            return None
        except timeshift.TimeshiftError as error:
            log.error("no Timeshift copy: %s", error)
            stopped = result("stopped", str(error))
            if not self.talk.open():
                return self._keep(stopped)
            given = self.talk.ask("ask", {"type": "ask", "code": "snapshot-failed"}, "continue", "stop")
            return None if given and given["answer"] == "continue" else stopped

    def _go_on(self) -> dict:
        """A conversion that was cut, or that did not get through. The person is there and wants it, so the starts count
        from zero, and what is missing may come from the network."""
        LAST_LINES.clear()   # as in _convert
        made = journal.read(self.root)
        made.starts = 0
        self._spans_of(made)
        self._progress(made.stage, 0)
        with contextlib.ExitStack() as held:
            self._lock(held)
            self._inhibit(held)
            journal.write(self.root, made)
            self._refresh(made)
            return self._stages(made, held)

    def at_the_start(self) -> int:
        """Of the computer, before anybody can log in: without the network, a window or a question."""
        made = journal.read(self.root)
        if made is None:
            return cli.CONVERTED
        # Each start after a cut comes by here, also when only the window goes on with the work later.
        again.note(self.view)
        if made.starts >= STARTS:
            log.warning("%s starts were not enough: the reminder after the login offers another try", made.starts)
            return cli.NOT_FINISHED
        made.starts += 1
        try:
            journal.write(self.root, made)
        except OSError:
            log.exception("a try that cannot be counted would be made at every start")
            self.talk.say("ask", self._failed())
            return cli.NOT_FINISHED
        words = BOOT_WORDS[_language(self.root)]
        _boot_screen(self.root, words["working"])
        guard = BootGuard(log.warning)
        guard.watch()
        try:
            self._spans_of(made)
            with contextlib.ExitStack() as held:
                outcome = self._guarded(self._finish_the_cut_one, made, held)
        finally:
            guard.stop()
        if not outcome["ok"]:
            self.talk.say("ask", self._keep(outcome))
        return cli.result_code(outcome)

    def _finish_the_cut_one(self, made: Journal, held: contextlib.ExitStack) -> dict:
        self._lock(held)
        self._inhibit(held)
        return self._stages(made, held)

    def _stages(self, made: Journal, held: contextlib.ExitStack) -> dict:
        """What the journal says is still to do. `held` ends right before the result is shown."""
        code = ""
        try:
            self.view.release = support.release(self.root)[0]
            if made.stage == MINT_STAGE:
                self._progress("mint", self.done)
                code = self._upgrade_mint(made)
            if not code and made.stage != FINISH_STAGE:
                self._progress("caramos", self.done)
                code = install.stage_caramos(self.view, made, self.root, self._bar("caramos"))
                if code == "converted":
                    code, made.stage = "", FINISH_STAGE
                    journal.write(self.root, made)
            if code in ("", "undone", "upgraded-only"):
                again.run(self.view)
            if not code:
                self._progress("finish", 98)
                code = finish.run(made, self.root, boot=self.boot, host=Around(self, held))
        except Exception:
            log.exception("the stage %s stopped", made.stage)
            return self._failed()
        return result(code, "" if code == "converted" else "\n".join(LAST_LINES))

    def _upgrade_mint(self, made: Journal) -> str:
        """The stage `mint`. Empty when the computer is on 22.3 now and the stage `caramos` can begin, else the code of the
        result."""
        try:
            mint_upgrade.run(MintUpgrade.of(made.upgrade), self.view, made, self.root, self._bar("mint"))
        except MintUpgradeError as error:
            return error.code
        return ""

    def _refresh(self, made: Journal) -> None:
        """Make the view anew and fetch what is missing: after a power cut its files can be empty, and no stage gets out of
        that by itself. Without a network the work goes on with what is there."""
        self.view.release = support.release(self.root)[0]
        mint_upgrade.use(self.view, MintUpgrade.of(made.upgrade) if made.stage == MINT_STAGE else None)
        # With the lists of a release that is halfway out no stage could go on, and the computer would stay half converted.
        self.view.keep()
        with stopping.at_once():
            try:
                if made.names or self.view.release in series.READY and not sources.older_mint(self.root):
                    self.view.prepare(release=self.view.release)
                    self.view.update()
                else:
                    mint_upgrade.again(self.view, made, self.root)
                    self._spans_of(made)
                # Those of another journal that could not be read are found by the stage, from the lists.
                if made.names:
                    mint_upgrade.fetch(self.view, install.wanted(made.names, made.edition), lambda *_: None)
            except (OSError, ViewError, MintUpgradeError) as error:
                log.warning("nothing new from the network: %s", error)
            self.view.sync()

    # --- what is held meanwhile

    def _lock(self, held: contextlib.ExitStack) -> None:
        """caramos-ota's lock. After an earlier try its system update can be at work, which asks for the lock only when it
        starts: with the lock in hand, wait for that one too. It is `activating` between two tries of its own, and nothing
        runs then."""
        if self.boot:
            held.enter_context(locks.ota(self.root, BOOT_LOCK_SECONDS))
            return
        waited = False
        while True:
            try:
                held.enter_context(locks.ota(self.root, LOCK_SECONDS))
                break
            except TimeoutError:
                waited = waited or self._wait()
        with stopping.at_once():
            while _is_active(SYSTEM_UPDATE):
                waited = waited or self._wait()
                time.sleep(PAUSE)
        if waited:
            self._progress(self.stage, self.done)

    @contextlib.contextmanager
    def _dpkg(self) -> Iterator[None]:
        """Hold dpkg's lock, as soon as no other program installs something."""
        with contextlib.ExitStack() as held:
            waited = False
            while True:
                try:
                    held.enter_context(locks.frontend(self.root, LOCK_SECONDS))
                    break
                except TimeoutError:
                    waited = waited or self._wait()
            if waited:
                self._progress(self.stage, self.done)
            yield

    def _wait(self) -> bool:
        self.talk.say(self.stage, WAIT)
        self.said = WAIT
        return True

    def _inhibit(self, held: contextlib.ExitStack) -> None:
        held.enter_context(inhibitor(INHIBITED[_language(self.root)]))

    # --- the bar

    def _spans_of(self, made: Journal) -> None:
        self.done = 0
        self.spans = {"mint": (0, 40), "caramos": (40, 98)} if made.stage == MINT_STAGE else {"caramos": (0, 98)}

    def _bar(self, stage: str) -> Callable[[int, int], None]:
        """One bar for the whole. It never goes back, also when a stage begins again."""
        first, last = self.spans.get(stage, (0, 98))

        def show(done: int, whole: int) -> None:
            self._progress(stage, first + (last - first) * done // whole if whole else last)

        return show

    def _progress(self, stage: str, done: int, total: int = 100) -> None:
        self.stage, self.done = stage, max(self.done, done)
        message = {"type": "progress", "stage": stage, "done": self.done if total else 0, "total": total}
        if message != self.said:
            self.said = message
            self.talk.say(stage, message)


class StopAsked(Exception):
    """The person has pressed "Dừng lại"."""


class Around(finish.Host):
    """What finish.run() finds around it."""

    def __init__(self, engine: Engine, held: contextlib.ExitStack) -> None:
        self.engine, self.held = engine, held

    def load(self) -> None:
        self.engine.talk.load()

    def let_go(self) -> None:
        self.held.close()

    def show(self, message: dict) -> None:
        self.engine.talk.say("finish", message)

    def tell_login(self, root: Path) -> None:
        if not self.engine.rehearsal:
            super().tell_login(root)

    def lists(self, root: Path) -> None:
        if not self.engine.rehearsal:
            super().lists(root)

    def before_restart(self) -> None:
        root = self.engine.root
        _boot_screen(root, BOOT_WORDS[_language(root)]["done"])
        _quietly("sleep", str(READING_SECONDS))
        # caramos-ota tells GRUB of a good start once there is a desktop. This start has none, and GRUB would wait 30 seconds.
        grub = root / GRUB_ENVIRONMENT[1:]
        if grub.exists():
            _quietly("grub-editenv", str(grub), "unset", "recordfail")


@contextlib.contextmanager
def inhibitor(why: str, what: str = "shutdown:sleep:handle-lid-switch") -> Iterator[None]:
    """Hold back a shutdown, sleep and what a closed lid does: without the last one a laptop still goes to sleep. Without
    logind the work goes on all the same: a cut is what the journal is for."""
    command = ["systemd-inhibit", f"--what={what}", "--who=CaramOS", f"--why={why}", "--mode=block",
               "sh", "-c", "echo; exec cat"]
    try:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError as error:
        log.warning("no inhibitor: %s", error)
        yield
        return
    with process:
        # The line comes from below systemd-inhibit, so logind has said yes by then.
        come = select.select([process.stdout], [], [], INHIBITOR_SECONDS)[0]
        if not come or not os.read(process.stdout.fileno(), 1):
            log.warning("no inhibitor: logind does not answer")
            process.kill()
        try:
            yield
        finally:
            process.stdin.close()
            try:
                process.wait(INHIBITOR_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()


def _is_active(unit: str) -> bool:
    try:
        shown = subprocess.run(["systemctl", "is-active", unit], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                               check=False)
    except OSError:
        return False
    return shown.stdout.strip() == "active"


def _language(root: Path) -> str:
    """Of the system: a unit has no session. systemd gives it the variables of /etc/default/locale."""
    names = ("LC_ALL", "LC_MESSAGES", "LANG")
    if any(os.environ.get(name) for name in names):
        return texts.language(os.environ)
    try:
        lines = (root / "etc/default/locale").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        lines = []
    return texts.language({name: value.strip("\"'") for name, _, value in (line.partition("=") for line in lines)})


def _boot_screen(root: Path, text: str) -> None:
    """Under the start-up animation; without Plymouth on the console, where the unit's output goes too."""
    animated = _quietly("plymouth", "--ping")
    font = root / CONSOLE_FONT[1:]
    if not animated and font.exists():
        _quietly("setfont", str(font))
    print(text, flush=True)
    if animated:
        _quietly("plymouth", "display-message", f"--text={text}")


def _quietly(*command: str) -> bool:
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=10, check=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# -- the start ----------------------------------------------------------------------------------------------------------
def main(argv: list[str], *, root: Path) -> int:
    """The program of the two units. Its exit status is that of caramos-convert (cli.py)."""
    boot = "--boot" in argv
    if root == Path("/") and "INVOCATION_ID" not in os.environ:
        # A conversion in a terminal would end in the middle of an install when the terminal closes.
        print(f"This program works in caramos-convert.service only: sudo {cli.PROGRAM}", file=sys.stderr)
        return cli.NOT_FINISHED
    lock = cli.take_lock(root, wait=LOCK_SECONDS)
    if lock is None:
        print(*cli.second_start(_language(root), cli.read_status(root)), sep="\n", flush=True)
        return cli.RUNNING
    try:
        start_log(root)
        stopping.listen()
        # Of one that was cut: before anything looks at the disk.
        rehearse.clean(root)
        engine = Engine(root, boot=boot, asked_by=_asked_by(root), answer=None if boot else _answer(root))
        return engine.at_the_start() if boot else engine.run()
    except stopping.Stopped:
        log.warning("asked to stop")
        return cli.NOT_FINISHED
    finally:
        os.close(lock)


def start_log(root: Path) -> None:
    """Into /var/log/caramos-convert.log and the journal of the system; the last lines also into the memory."""
    # A disk that is full must not end up in a traceback for every line.
    logging.raiseExceptions = False
    form = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    handlers: list[logging.Handler] = [logging.StreamHandler(), Memory()]
    try:
        (root / LOG).parent.mkdir(parents=True, exist_ok=True)
        _for_administrators(root / LOG)
        handlers.append(logging.FileHandler(root / LOG, encoding="utf-8"))
    except OSError as error:
        print(f"{LOG}: {error}", file=sys.stderr)
    for handler in handlers:
        handler.setFormatter(form)
        log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


def _for_administrators(path: Path) -> None:
    """apt names the software and the sources of the person: not for every account."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o640)
    try:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            os.fchmod(fd, 0o640)
            shutil.chown(fd, group="adm")
    except (OSError, LookupError):
        pass   # no such group, or not root: then it is root's alone
    finally:
        os.close(fd)


class Memory(logging.Handler):
    """The end of the log for "Chi tiết", without what the commands said that did their work: what failed is between them."""

    def emit(self, record: logging.LogRecord) -> None:
        lines = self.format(record).splitlines()
        LAST_LINES.extend(short("\n".join(lines if record.levelno > logging.INFO else lines[:1])).splitlines())


def short(text: str) -> str:
    """What "Chi tiết" shows of it: apt says a line for each file that it did not get."""
    lines = text.splitlines()[-LAST_LINES.maxlen:]
    # The end of a long line stays: after two paths dpkg says there why.
    return "\n".join(line if len(line) <= LINE_LENGTH else f"{line[:LINE_LENGTH - 81]}…{line[-80:]}" for line in lines)


def _asked_by(root: Path) -> int | None:
    """The number of the account that opened the package. Read once: somebody else who opens it later replaces it."""
    try:
        text = (root / cli.ASKED_BY).read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return int(text) if text.isdigit() else None


def _answer(root: Path) -> dict | None:
    """The yes of a terminal. It counts once, whatever comes of it."""
    try:
        text = (root / cli.ANSWER).read_text(encoding="utf-8")
        (root / cli.ANSWER).unlink()
        answer = json.loads(text)
    except (OSError, ValueError):
        return None
    if isinstance(answer, dict) and answer.get("answer") == "start" and isinstance(answer.get("offer"), str):
        return answer
    log.warning("answer.json is no yes")
    return None
