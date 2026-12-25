"""Does this computer take a CaramOS release now, or does it wait for its turn, and why?

A release may go out in stages. The CaramOS site gives it a percentage, 5, 25, then 100; each computer is in one of 100
groups (its bucket, 0 to 99), and it takes the release once its group is below the percentage. 0 stops a release that
turned out bad. decide() answers for one release, and three ask it:
    SELF_UPDATE   caramos-ota, before it installs its next version;
    PACKAGES      the other CaramOS packages of the release that caramos-ota already has;
    HANDOVER      the step that moves a computer to packages, always about the release that first brought the step.

The rules, the first that fits:
 1. Nobody to ask (address() is empty): go.
 2. The site says 100: go. Nothing else is looked at, so nothing broken on the computer can hold it back.
 3. The site says 0: wait, also when something on the computer is broken. A fix is another release.
 4. No usable answer, and the last one about this release was 0: wait, however long it takes. The release stays stopped
    until the site says something else about it, or another release comes.
 5. manual is set: go. This computer does not wait for its turn, only for a stop: the person asked for the update, or a
    broken CaramOS set needs that release to be repaired.
 6. Something is broken on the computer (the version, the state file, anything unforeseen): caramos-ota's own update
    goes, because it may bring the fix; the others wait. A full disk is no such error for the self-update when the
    site has just answered: only the memory of the answer is missing, and rules 10 to 12 decide by the answer.
 7. No usable answer, and the last one was 100: go.
 8. No usable answer for 14 days: go.
 9. Never a usable answer: wait.
10. The computer's group cannot be worked out: as rule 6.
11. The group is below the percentage, today's or without a usable answer the last one: go.
12. Otherwise wait.

"No usable answer" is a network error, a status other than 200, or a body that is not what the site must send. It is
never a reason to go at once: the day the site is down would end every rollout at 100%.

The 14 days start with the first request that got no usable answer after the last usable one, so the time a computer is
switched off does not count. How they are counted depends on who asks:
- The self-update counts across releases. The PPA keeps only the newest caramos-ota: with a count for each release, a
  computer that cannot reach the site would never update while releases come faster than every 14 days. The count ends
  with a usable answer to the self-update, or when caramos-ota is at the newest version (up_to_date()).
- The packages go in with the release that the self-update let through this way ("let_through"), else 14 days after the
  first request about their release. Counted alone they would stay behind for good, for the same reason.
- The handover counts for its own release only: the riskiest step always waits its full 14 days.
A stored time later than now counts as now: a clock that was ahead makes nobody wait longer than 14 days. The wait can
end early, though, on a computer whose clock is wrong: when it jumps ahead, and when it was behind for one request
without an answer and is then right again, because the times stored meanwhile are the old ones. A stop holds all the
same.

The state file (STATE_FILE) remembers this:
    {"schema": 1, "self_update_unanswered_since": 1767776400,
     "releases": {"1.7.0.2": {"asked": 1767603600, "unanswered_since": 1766394000, "let_through": true},
                  "1.7.0.3": {"asked": 1767776400, "percent": 5, "unanswered_since": 1767776400}},
     "waiting": {"release": "1.7.0.3", "reason": "rollout"}}
"percent" is the last usable answer, "waiting" what the self-update waits for (the daily count, caramos-ota --status). A
file that is not of this form is moved to rollout.json.corrupt and counts as broken once: the next question has a new
one.

Never sent, logged or saved: the bucket, the machine-id and the address of the network card. The request names the
release and nothing else.

Nothing that caramos_ota.cli loads at its start may import this module: an error in here must never stop the self-update
that brings its fix.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from . import machine, stats
from .auto_update import ROLLOUT, ROLLOUT_UNREACHABLE
from .constants import STATE_DIR
from .logging_utils import log_info, log_warn

URL = "https://caramos.vietnamlinuxfamily.net/api/rollout"      # empty: nobody is asked, and every release goes
URL_ENV = "CARAMOS_OTA_ROLLOUT_URL"              # test computers: another address
BUCKET_ENV = "CARAMOS_OTA_ROLLOUT_BUCKET"        # test computers: this bucket, 0 to 99
STATE_FILE = STATE_DIR / "rollout.json"
SCHEMA = 1
WITHOUT_ANSWER_DAYS = 14
TIMEOUT_SECONDS = 10                             # without a byte
TOTAL_SECONDS = 20                               # for the whole request, the name server included
MAX_BYTES = 4096
KEEP_RELEASES = 50
# tools/prepare-release.py stamps no other number: one that cannot be read here has no rollout and no stop (rule 6).
RELEASE = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3}){1,3}(~test[0-9]{1,4})?")

# Who asks.
SELF_UPDATE = "self-update"
PACKAGES = "packages"
HANDOVER = "handover"

STOPPED, EVERYONE = 0, 100                       # the two percentages with a rule of their own


class GateError(Exception):
    """Something is broken in the part of the gate that runs on this computer. The text goes into the log: it never
    names the bucket, the machine-id or the card's address."""


@dataclass(frozen=True)
class Decision:
    """reason, only when it does not go: a code of auto_update.REASONS. why: a sentence for the log."""

    go: bool
    reason: str = ""
    why: str = ""


def release_of(version: str) -> str:
    """The CaramOS release of a Debian version: 1.7.0.2-0caramos1 is of 1.7.0.2, 1.7.0~test5-0caramos1 of 1.7.0~test5.
    A release stays as it is. GateError for anything else."""

    release = version.rpartition("-")[0] or version
    if not RELEASE.fullmatch(release):
        raise GateError("not a CaramOS version")
    return release


def _tell(log: Callable[[str], None], message: str) -> None:
    """Log it. A full disk stops the log too, and that must not change a decision."""

    try:
        log(message)
    except Exception:   # noqa: BLE001 - there is nowhere left to say it
        pass


def _name(error: Exception) -> str:
    """An error for the log. Of one that is not ours only the kind: its text could hold anything."""

    return str(error) if isinstance(error, GateError) else type(error).__name__


# The question to the site -----------------------------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any) -> None:
        return None    # the redirect then comes out as an HTTPError with its status


@functools.cache
def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_NoRedirect)


def address() -> str:
    """Where to ask; "" when this caramos-ota is not connected."""

    return os.environ.get(URL_ENV) or URL


def _request(release: str, url: str, opener: Callable | None) -> tuple[int | None, str]:
    """(the percentage, "") or (None, why the answer cannot be used)."""

    request = urllib.request.Request(f"{url}?release={quote(release)}",
                                     headers={"User-Agent": "caramos-ota", "Accept": "application/json"})
    try:
        with (opener or _opener().open)(request, timeout=TIMEOUT_SECONDS) as response:
            if response.status != 200:
                return None, f"HTTP {response.status}"
            body = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        error.close()
        return None, f"HTTP {error.code}"
    if len(body) > MAX_BYTES:
        return None, "too long"
    try:
        said = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        return None, "not JSON"
    percent = said.get("percent") if isinstance(said, dict) else None
    # type(), not isinstance(): JSON's true is a whole number to Python.
    if type(percent) is not int or not STOPPED <= percent <= EVERYONE or not _is_schema(said.get("schema")) \
            or not isinstance(said.get("release"), str):
        return None, "not the expected form"
    if said["release"] != release:
        return None, "another release"
    return percent, ""


def ask(release: str, *, opener: Callable | None = None) -> int | None:
    """The percentage of a release, from the site; None without a usable answer. Never raises.

    opener is called as urlopen(request, timeout=seconds). The request runs in a thread of its own: neither a name
    server that does not answer nor a byte now and then is under a socket's timeout, and the check must go on."""

    answers: list[tuple[int | None, str]] = []

    def run() -> None:
        try:
            answers.append(_request(release, url, opener))
        except Exception:   # noqa: BLE001 - whatever went wrong, there is no answer
            pass

    try:
        url = address()
        thread = threading.Thread(target=run, name="caramos-ota-rollout", daemon=True)
        thread.start()
        thread.join(TOTAL_SECONDS)
    except Exception:   # noqa: BLE001 - no thread, no answer
        pass
    percent, cause = answers[0] if answers else (None, "no reply")
    _tell(log_info, f"Rollout {release}: {percent}%" if percent is not None
          else f"Rollout {release}: no usable answer ({cause})")
    return percent


# The computer's group ---------------------------------------------------------------------------------------------


def bucket(machine_id: str | None = None, mac: str | None = None) -> int:
    """This computer's group, 0 to 99: always the same one, from its machine-id and the permanent address of its network
    card (the computers of a lab cloned from one disk share the machine-id). GateError without both. It is worked out
    each time and never saved: a cloned disk would carry it along."""

    forced = os.environ.get(BUCKET_ENV)
    if forced:
        if not re.fullmatch(r"[0-9]{1,2}", forced):
            raise GateError(f"{BUCKET_ENV} is not a whole number from 0 to 99")
        return int(forced)
    if machine_id is None:
        machine_id = stats.machine_id()
    if mac is None:
        mac = machine.permanent_mac()
    if not machine_id and not mac:
        raise GateError("neither a machine-id nor a network card to tell this computer by")
    digest = hashlib.sha256(f"caramos-rollout:{machine_id}:{mac}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % 100


# The state file ---------------------------------------------------------------------------------------------------


def _is_schema(value: Any) -> bool:
    return type(value) is int and value == SCHEMA


def _is_time(value: Any) -> bool:
    return type(value) is int and value >= 0


TIMES = ("self_update_unanswered_since", "asked", "unanswered_since")
RELEASE_FIELDS: dict[str, Callable[[Any], bool]] = {
    "asked": _is_time,
    "percent": lambda value: type(value) is int and STOPPED <= value <= EVERYONE,
    "unanswered_since": _is_time,
    "let_through": lambda value: value is True,
}
FIELDS: dict[str, Callable[[Any], bool]] = {
    "self_update_unanswered_since": _is_time,
    "releases": lambda value: isinstance(value, dict) and all(_fits(it, RELEASE_FIELDS) for it in value.values()),
    "waiting": lambda value: isinstance(value, dict) and all(
        isinstance(value.get(name), str) for name in ("release", "reason")),
    "failed": lambda value: isinstance(value, str),
}


def _fits(value: Any, fields: dict[str, Callable[[Any], bool]]) -> bool:
    """A JSON object whose known fields are what they must be. It may have others: a later version's stay."""

    return isinstance(value, dict) and all(right(value[name]) for name, right in fields.items() if name in value)


def _is_ours(state: Any) -> bool:
    return _fits(state, FIELDS) and _is_schema(state.get("schema")) and "releases" in state


def _fresh() -> dict[str, Any]:
    return {"schema": SCHEMA, "releases": {}}


def _load(path: Path, *, move_aside: bool = True) -> dict[str, Any]:
    """The state; a fresh one without a file. GateError when it cannot be read. A file that is not of our form is moved
    aside, so that it is an error only once."""

    try:
        state = json.loads(path.read_bytes())
        if _is_ours(state):
            return state
    except FileNotFoundError:
        return _fresh()
    except (ValueError, RecursionError, IsADirectoryError):
        pass
    except OSError as error:
        raise GateError(f"{path.name} cannot be read ({_name(error)})") from error
    if move_aside:
        try:
            os.replace(path, path.with_name(path.name + ".corrupt"))
        except OSError:
            pass    # it stays, and is an error the next time too
    raise GateError(f"{path.name} is damaged")


def _save(path: Path, state: dict[str, Any]) -> None:
    """Write the state, readable by everyone (the Update Center runs as the user). GateError when it cannot be written:
    what was there then stays whole."""

    if not _is_ours(state):    # _load would throw it all away, a stop that was heard included
        raise GateError(f"{path.name} was not written: this would not be its form")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                os.fchmod(handle.fileno(), 0o644)
                handle.write(json.dumps(state) + "\n")
                handle.flush()
                os.fsync(handle.fileno())    # after a power cut, an empty file would have forgotten a stop
            os.replace(staging, path)
        except BaseException:
            Path(staging).unlink(missing_ok=True)
            raise
    except OSError as error:
        raise GateError(f"{path.name} cannot be written ({_name(error)})") from error


def _note(state: dict[str, Any], release: str, percent: int | None, asker: str, now: int) -> None:
    """Bring the state up to date with one request about a release and its answer."""

    releases = state["releases"]
    for times in (state, *releases.values()):
        for name in TIMES:
            if name in times:
                times[name] = min(times[name], now)
    record = releases.setdefault(release, {})
    record["asked"] = now
    if percent is None:
        record.setdefault("unanswered_since", now)
        if asker == SELF_UPDATE:
            state.setdefault("self_update_unanswered_since", now)
    else:
        record["percent"] = percent
        record.pop("unanswered_since", None)
        record.pop("let_through", None)
        if asker == SELF_UPDATE:
            state.pop("self_update_unanswered_since", None)
    # No time is later than now any more, so the release asked about just now is the last one of these.
    for name in sorted(releases, key=lambda name: releases[name].get("asked", 0))[:-KEEP_RELEASES]:
        del releases[name]


# The decision -----------------------------------------------------------------------------------------------------


def decide(version: str, *, asker: str, manual: bool = False, answer: Callable[[str], int | None] = ask,
           bucket: Callable[[], int] = bucket, state_file: Path | None = None, now: int | None = None) -> Decision:
    """Does this computer take that version (a Debian version or a release) now? The rules are at the top. Never raises;
    every decision is logged with its why."""

    log = log_info
    try:
        if address():
            decision = _decide(release_of(version), asker, manual, answer, bucket, state_file or STATE_FILE,
                               int(time.time() if now is None else now))
        else:
            decision = Decision(True, why="caramos-ota is not connected to the CaramOS site, nobody was asked")
    except Exception as error:   # noqa: BLE001 - rules 6 and 10: broken on this computer
        log = log_warn
        why = f"looking up its turn failed on this computer ({_name(error)})"
        if asker == SELF_UPDATE:
            decision = Decision(True, why=f"{why}, and caramos-ota's own update may bring the fix")
        else:
            decision = Decision(False, ROLLOUT_UNREACHABLE, why)
    release = str(version).rpartition("-")[0] or version
    _tell(log, f"Rollout {release}: {'goes' if decision.go else f'waits ({decision.reason})'}: {decision.why}")
    return decision


def _decide(release: str, asker: str, manual: bool, answer: Callable[[str], int | None], bucket: Callable[[], int],
            path: Path, now: int) -> Decision:
    """Rules 2 to 12; an exception is rule 6 or 10. No error in here, of whatever kind, comes before a stop."""

    broken: Exception | None = None
    try:
        percent = answer(release)
    except Exception as error:   # noqa: BLE001 - ask() never raises; should it, a release that was stopped stays so
        percent, broken = None, error
    try:
        state = _load(path)
    except Exception as error:   # noqa: BLE001
        state, broken = _fresh(), error
    last = state["releases"].get(release, {}).get("percent")
    if broken is None or percent in (STOPPED, EVERYONE):
        try:
            _note(state, release, percent, asker, now)
            _save(path, state)
        except Exception as error:   # noqa: BLE001
            if asker == SELF_UPDATE and percent not in (None, STOPPED, EVERYONE):
                _tell(log_warn, f"Rollout {release}: the answer was not written down: {_name(error)}")
            else:
                broken = error

    decision = None
    if percent == EVERYONE:
        decision = Decision(True, why="it is out for every computer (100%), this computer's group is not looked at")
    elif percent == STOPPED:
        decision = Decision(False, ROLLOUT, "the release is stopped (0%)")
    elif percent is None and last == STOPPED:
        decision = Decision(False, ROLLOUT, "no usable answer, and by the last one the release is stopped (0%)")
    elif manual:
        decision = Decision(True, why="this computer does not wait for its turn this time, only for a stop")
    if decision:
        if broken:
            _tell(log_warn, f"Rollout {release}: {_name(broken)}")
        return decision
    if broken:
        raise broken

    if percent is None:
        record = state["releases"][release]
        if last == EVERYONE:
            return Decision(True, why="no usable answer, and by the last one it is out for every computer (100%)")
        if asker == PACKAGES and record.get("let_through"):
            return Decision(True, why="no usable answer, and caramos-ota went ahead with this release without one")
        since = state["self_update_unanswered_since"] if asker == SELF_UPDATE else record["unanswered_since"]
        if now - since >= WITHOUT_ANSWER_DAYS * 86400:
            if asker == SELF_UPDATE:
                record["let_through"] = True
                try:
                    _save(path, state)
                except GateError as error:
                    _tell(log_warn, f"Rollout {release}: its packages will wait: {_name(error)}")
            return Decision(True, why=f"no usable answer for {WITHOUT_ANSWER_DAYS} days")
        if last is None:
            return Decision(False, ROLLOUT_UNREACHABLE,
                            f"no usable answer so far; it goes {WITHOUT_ANSWER_DAYS} days after the first request")
    share, by = (last, "no usable answer; by the last one, ") if percent is None else (percent, "")
    if bucket() < share:
        return Decision(True, why=f"{by}this computer's turn has come ({share}%)")
    return Decision(False, ROLLOUT, f"{by}this computer's turn has not come ({share}%)")


# What the self-update waits for -----------------------------------------------------------------------------------


def remember_wait(release: str, reason: str, *, state_file: Path | None = None) -> None:
    """The self-update waits for this release, for one of auto_update.REASONS. Never raises."""

    path = state_file or STATE_FILE
    try:
        state = _load(path)
        state["waiting"] = {"release": release, "reason": reason}
        _save(path, state)
    except Exception as error:   # noqa: BLE001 - only what the reports say depends on it
        _tell(log_warn, f"Rollout {release}: that it waits was not written down: {_name(error)}")


def waiting(*, state_file: Path | None = None) -> tuple[str, str] | None:
    """(release, reason) while the self-update waits, else None, also when the file cannot be read. It leaves a broken
    file where it is: the daily count calls this before the self-update asks, which must still see it. Never raises."""

    try:
        held = _load(state_file or STATE_FILE, move_aside=False).get("waiting")
        return (held["release"], held["reason"]) if held else None
    except Exception:   # noqa: BLE001 - nothing to report
        return None


def forget_wait(*, state_file: Path | None = None) -> None:
    """The self-update goes ahead. The 14 days stay: should the install fail, the next check goes ahead too. Never
    raises."""

    _forget(state_file, "waiting", "failed")


def up_to_date(*, state_file: Path | None = None) -> None:
    """caramos-ota is at the newest version: nothing waits, and the 14 days of its self-update end. Never raises."""

    _forget(state_file, "waiting", "failed", "self_update_unanswered_since")


def remember_failed(release: str, *, state_file: Path | None = None) -> None:
    """The self-update went ahead and the install of this release failed (its own preinst, say): the daily count says
    so until a later try goes ahead (forget_wait). Never raises."""

    path = state_file or STATE_FILE
    try:
        state = _load(path)
        state["failed"] = release
        _save(path, state)
    except Exception as error:   # noqa: BLE001 - only what the reports say depends on it
        _tell(log_warn, f"Rollout {release}: that its install failed was not written down: {_name(error)}")


def failed(*, state_file: Path | None = None) -> str | None:
    """The release whose install by the self-update failed last, else None, also when the file cannot be read. Never
    raises."""

    try:
        release = _load(state_file or STATE_FILE, move_aside=False).get("failed")
        return release if isinstance(release, str) else None
    except Exception:   # noqa: BLE001 - nothing to report
        return None


def _forget(state_file: Path | None, *names: str) -> None:
    path = state_file or STATE_FILE
    try:
        state = _load(path)
        if any(name in state for name in names):
            for name in names:
                state.pop(name, None)
            _save(path, state)
    except Exception as error:   # noqa: BLE001 - the next check tries again
        _tell(log_warn, f"Rollout: the state was not brought up to date: {_name(error)}")
