"""The upgrade with a window, up to the restart. caramos-upgrade.service runs it, because the window is the person's and
this program is root's. The dialogue is that of caramos-convert (dialogue.py): messages go to the window and into
/run/caramos-upgrade/status.json, answers come back.

    {"type": "looking"}
    {"type": "offer", "edition", ...}     all of stages.Report; `can` is whether "Bắt đầu" may be pressed, `code` why it is
                                          asked once more (`other-offer`), and `different` what is new
                                          then (Report.beyond). Answers: start (with "metered": true when the
                                          person takes a network that costs), later, check
    {"type": "progress", "stage", "done", "total": 100}   fetch, rehearse, snapshot, arm. Answer: stop. In the trial run `packages`
                                          says how many are unpacked and set up, and of how many; `still`: no byte has come for a
                                          while; `again`: something has changed, and all of it is done once more
    {"type": "result", "code": "armed", "report", "way"}   everything is ready. Answers: restart, later (the next start upgrades, whenever it
                                          comes), disarm (not after all)
    {"type": "result", "ok", "code", "detail", "notes", "report"}   nothing has changed. A code of endings.py, of fetch.py, of
                                          support.py, `rehearsal` when the trial run failed, or `stopped`. Answer: retry
    {"type": "result", "code": "half", "by_itself", "way"}   an upgrade that has begun and is not finished. Answer: retry

What a closed window means: at the offer and at the end "later", and at the bar nothing, for the work goes on. Whoever opens
the program again meanwhile gets the window back (cli.SHOW).
"""

from __future__ import annotations

import contextlib
import dataclasses
import logging
import subprocess
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from caramos_convert import cli as convert_cli
from caramos_convert import dialogue, person, stopping
from caramos_convert.checks import busy
from caramos_convert.engine import inhibitor
from caramos_convert.view import ViewError

from . import arm, cli, endings, journal, messages, only_one, pages, stages, support
from .offline import STARTS, _language, start_log
from .view import WORK, UpgradeView

log = logging.getLogger("caramos_upgrade")

WINDOW = Path("/usr/lib/caramos-upgrade/window")
STATUS = cli.RUN / "status.json"
SPANS = {"look": (0, 0), "wait": (0, 0), "fetch": (0, 35), "rehearse": (35, 72), "arm": (72, 74), "snapshot": (74, 98)}
PAUSE = 2


class Dialogue(dialogue.Dialogue):
    """With the window and the status file of this package."""

    def open(self) -> bool:
        if self.closed and not self.silent:
            if (who := person.find(self.asked_by)) is None:
                log.warning("nobody is logged in who could see the window")
                return False
            try:
                self._window = dialogue.Window(person.open_window(who, WINDOW))
            except OSError:
                log.exception("no window")
        return not self.closed

    def say(self, stage: str, message: Mapping) -> None:
        try:
            convert_cli._write(self.root / STATUS, convert_cli.status_text(stage, message), 0o600)
        except OSError:
            log.exception("status.json")
        if not self.closed:
            self._window.send(message, 0 if message["type"] == "progress" else dialogue.WRITE_SECONDS)


class StopAsked(Exception):
    """The person has pressed "Dừng lại"."""


class Engine:
    def __init__(self, root: Path, asked_by: int | None, arch: str) -> None:
        self.root, self.arch = root, arch
        self.view = UpgradeView(root, root / WORK.relative_to("/"))
        self.talk = Dialogue(root, asked_by)
        self.done, self.said = 0, {}

    def run(self) -> int:
        if not self.talk.open():
            return cli.CANNOT
        again, before = "", None
        while True:
            made = journal.read(self.root)
            if made is not None:
                if made.stage == journal.ARM:
                    return self._restart()
                half = endings.result("half", by_itself=made.stage != journal.BACK and made.starts < STARTS,
                                      way=endings.way(arm.wayback.exists(self.root)), blocked=endings.blocked(self.root))
                if self.talk.ask("offline", half, "retry") is None:
                    return cli.RUNNING
                self.talk.say("offline", {"type": "looking"})
                missing: list[str] = []
                if (code := cli.go_on(self.root, "vi", log.info, missing.append)) != cli.NOT_DOWNLOADED:
                    return code
                if self.talk.ask("offline", endings.result(missing[0], way=half["way"]), "retry") is None:
                    return cli.RUNNING
                continue
            looked = self._guarded(self._look)
            if isinstance(looked, stages.Report):
                offer = {"type": "offer", "code": again, "can": looked.looked_well and not looked.untried, **dataclasses.asdict(looked),
                         "different": looked.beyond(before) if before else {}}
                given = self.talk.ask("ask", offer, "start", "later", "check")
                if given is None or given["answer"] == "later":
                    cli._tidy(self.view)
                    (self.root / STATUS).unlink(missing_ok=True)
                    return cli.CAN
                again, before = "", None
                if given["answer"] == "check" or not offer["can"]:
                    continue
                self.done = 0
                # Should the power go in the next hour, the next login says that this was not finished.
                self._keep(endings.result("gone"))
                ended = self._guarded(self._upgrade, looked, given.get("metered") is True)
                (self.root / endings.RESULT).unlink(missing_ok=True)
                if ended is None:
                    return self._restart()
                if ended["code"] == "other-offer":
                    again, before = "other-offer", looked
                    continue
            else:
                ended = looked
            # The person can have closed the window during the hour that this took.
            if not self.talk.open():
                self._keep(ended)
                return cli.CANNOT
            if self.talk.ask("ask", ended, "retry") is None:
                return cli.CANNOT

    def _guarded(self, work, *args):
        try:
            with stopping.at_once():
                return work(*args)
        except StopAsked:
            return endings.result("stopped")
        except Exception as error:
            log.exception("the upgrade stopped before it began")
            return endings.result("internal", str(error))

    def _look(self) -> stages.Report | dict:
        self.said = {}
        self.talk.say("look", {"type": "looking"})
        if busy(self.root):
            self.talk.say("look", {"type": "wait"})
            while busy(self.root):
                time.sleep(PAUSE)
            self.talk.say("look", {"type": "looking"})
        cli._tidy(self.view)
        try:
            answer = support.ask(self.view, self.arch)
        except ViewError as error:
            return endings.result("dpkg-broken", str(error))
        if not answer.code and not stages.is_open(self.root):
            return endings.result("closed", "pupil" if cli.is_pupil(self.root) else "")
        if answer.code:
            return endings.result(answer.code)
        try:
            return stages.run(self.view, answer.edition, until=stages.LOOK, say=self._waits)
        except TimeoutError as error:
            return endings.result("busy", str(error))

    def _waits(self, stage: str, *_: int, **__: object) -> None:
        """During the look nothing moves but this: another program has begun to install something."""
        message = {"type": "wait" if stage == stages.WAIT else "looking"}
        if message != self.said:
            self.said = message
            self.talk.say("look", message)

    def _upgrade(self, looked: stages.Report, metered: bool) -> dict | None:
        """None when the computer is armed."""
        # An open laptop that is left alone goes to sleep, and the download with it. A shutdown loses nothing.
        with inhibitor(pages.word(_language(self.root), "progress-title"), "sleep:handle-lid-switch"):
            report = stages.upgrade(self.view, looked.edition, metered=metered, say=self._progress, agreed=looked,
                                    told=cli.told(self.root, looked))
        if not report.end and report.stage == stages.ARM:
            return None
        code, detail = [*report.end, "", ""][:2] if report.end else ("rehearsal" if report.looked_well else "problems", "")
        return endings.result(code, detail, way=report.way) | {"report": dataclasses.asdict(report)}

    def _progress(self, stage: str, done: int, whole: int, packages: Sequence[int] = (), *, still: bool = False,
                  again: bool = False) -> None:
        """One bar for the whole that never goes back."""
        if self.talk.stop_asked():
            raise StopAsked
        if (self.root / cli.SHOW).exists():
            (self.root / cli.SHOW).unlink(missing_ok=True)
            if self.talk.closed and self.talk.open():
                self.said = {}
        first, last = SPANS[stage]
        self.done = max(self.done, first + (last - first) * done // whole if whole else first)
        message = {"type": "progress", "stage": stage, "done": self.done, "total": 100, **({"packages": list(packages)} if packages else {}),
                   **({"still": True} if still else {}), **({"again": True} if again else {})}
        if message != self.said:
            self.said = message
            self.talk.say(stage, message)

    def _restart(self) -> int:
        """Armed. The next start upgrades, whenever it comes, unless the person presses the button that calls it off."""
        report = stages.last_report(self.view) or stages.Report()
        message = endings.result("armed", way=report.way) | {"report": dataclasses.asdict(report)}
        # The next login says the same time as this page.
        self._keep(endings.result("armed", minutes=messages.minutes(report)))
        given = self.talk.ask("ask", message, "restart", "later", "disarm") if self.talk.open() else None
        if given and given["answer"] == "restart":
            subprocess.run(["systemctl", "--no-block", "reboot"], check=False)
        elif given and given["answer"] == "disarm":
            arm.disarm(self.root)
            self.talk.say("ask", endings.result("disarmed"))
        return cli.CAN

    def _keep(self, ended: dict) -> None:
        """For the next login."""
        try:
            endings.keep(self.root, {name: value for name, value in ended.items() if name != "report"})
        except OSError:
            log.exception("the result for the next login")


def main(argv: list[str], *, root: Path = Path("/"), arch: str | None = None) -> int:
    (root / cli.RUN).mkdir(mode=0o755, parents=True, exist_ok=True)
    start_log(root)
    stopping.listen()
    with only_one.opened(root) as lock:
        if not only_one.taken(lock):
            log.warning("a terminal does this already")
            return cli.RUNNING
        (root / cli.SHOW).unlink(missing_ok=True)
        asked_by = None
        with contextlib.suppress(OSError, ValueError):
            asked_by = int((root / cli.RUN / "asked-by").read_text(encoding="ascii"))
        try:
            return Engine(root, asked_by, arch or cli.architecture()).run()
        except stopping.Stopped:
            log.warning("asked to stop")
            return cli.STOPPED
