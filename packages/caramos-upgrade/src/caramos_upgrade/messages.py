"""What the program tells the window: one dictionary for each page, as JSON over the pipe of caramos-convert's window. The
answers are its own as well: start, later, check, stop, retry.

    looking, wait     nothing more to say
    offer()           what the upgrade would do, or what is in the way
    progress()        a stage and how far it is
    armed()           the trial run went well and the way back is there: the next start upgrades
    failed()          the download or the trial run did not end well
    result()          every other end, by its code (pages.result)
    upgraded()        the page of the first login, from the file that the end of the upgrade has left

A program can also send its Report as it is: understood() makes the page of it, with the names of this computer.

Names are looked up by root before the upgrade (names.py): the window belongs to the person, and afterwards the old
entries of the menu are gone. So the program keeps what replaced() gives until the first login of the new release."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping, Sequence
from pathlib import Path

from . import names, report
from .endings import DAYS
from .stages import Report

# How much longer the real upgrade takes than the one in the copy, where nothing waits for the disk: 421 and 1493 seconds
# with Cinnamon, 781 and 1965 with Xfce.
REAL = 3.5
# A line of the pipe has 64 KiB (LINE_LIMIT of the window).
PACKAGES = 200


def looking() -> dict:
    return {"type": "looking"}


def wait() -> dict:
    return {"type": "wait"}


def progress(stage: str, done: int = 0, total: int = 0) -> dict:
    return {"type": "progress", "stage": stage, "done": int(done), "total": int(total)}


def known(root: Path, given: Report) -> dict[str, dict]:
    """The names in the menu for everything that a report names. `root` is the computer before the upgrade."""
    return names.known(root, given.edition, report.words_of(given))


def replaced(given: Report, called: Mapping[str, Mapping]) -> list[dict]:
    """The apps with a successor in the new release."""
    return _called(given, called, new=True)


def offer(given: Report, called: Mapping[str, Mapping], way: object, off: Sequence[str] = ()) -> dict:
    """`way` is the answer of wayback.choose(), `off` the sources that will be switched off (Found.off)."""
    return {"type": "offer", "edition": given.edition, "download_bytes": given.download, "disk_bytes": given.growth,
            "replaced": replaced(given, called), "leaves": _called(given, called, new=False),
            "removes": sorted(given.removals)[:PACKAGES], "off": list(off), "names": dict(called), "way": _way(way),
            "problems": _problems(given)}


def armed(given: Report, called: Mapping[str, Mapping], way: object) -> dict:
    return result("armed", ok=True, minutes=minutes(given), lines=given.lines, names=dict(called), way=_way(way))


def failed(given: Report, called: Mapping[str, Mapping]) -> dict:
    """After stages.run: the download did not come to its end, or the trial run found what stops the upgrade."""
    if given.end:
        code, detail = given.end
        return result(code, detail=detail)
    return result("rehearsal", lines=given.lines, names=dict(called))


def result(code: str, *, ok: bool = False, detail: str = "", **more: object) -> dict:
    """returned, return-failed, disarmed, stopped, changed, damaged, weak, interrupted, other-update, closed, no-way-back,
    snapshot-failed, problems, half(by_itself, way), busy, internal, or a code of support.py."""
    return {"type": "result", "ok": ok, "code": code, "detail": detail, **more}


def upgraded(told: Mapping, way: object = None) -> dict:
    """`told` is the result that was kept for the login, `way` the answer of wayback.exists()."""
    made = getattr(way, "made", 0)
    return {**told, "type": "result", "way": {**_way(way), **({"until": made + DAYS * 86400} if made else {})}}


def understood(message: Mapping, root: Path = Path("/")) -> dict:
    """What the program sends, as the pages want it. An offer can be the fields of a Report, and a result can have one below
    `report`. The names are those of this computer, which is still the old one then."""
    if message.get("type") == "offer" and "download_bytes" not in message:
        given = _report(message)
        made = offer(given, known(root, given), None, given.off)
        # No word about a way back is no word that there is one, nor that there is none: the program looks for one before it
        # changes anything, and stops without it. So the page says that, and promises no days.
        way = message.get("way") or {"kind": "unknown", "days": DAYS}
        return {**made, "way": way, "code": message.get("code", ""), "different": message.get("different") or {}}
    if message.get("type") == "result" and isinstance(message.get("report"), Mapping):
        given = _report(message["report"])
        more = {"names": known(root, given), "lines": given.lines, "problems": _problems(given)}
        if given.numbers.get("upgrade"):
            more["minutes"] = minutes(given)
        return {**more, **{key: value for key, value in message.items() if key != "report"}}
    return dict(message)


def _report(fields: Mapping) -> Report:
    ours = {one.name for one in dataclasses.fields(Report)}
    return Report(**{key: value for key, value in fields.items() if key in ours})


def _problems(given: Report) -> list[dict]:
    return [{"code": code, "detail": detail, "stops": bool(stops)} for code, detail, stops in given.problems]


def minutes(given: Report) -> int:
    """How long the real upgrade may take, in steps of five minutes and never too short; 0 when nobody knows."""
    seconds = given.numbers.get("upgrade", 0) * REAL
    return max(15, 5 * math.ceil(seconds / 300)) if seconds else 0


def _called(given: Report, called: Mapping[str, Mapping], *, new: bool) -> list[dict]:
    found = [{"vi": one["vi"], "en": one["en"]} for name in given.removals if (one := called.get(name)) and bool(one["new"]) == new]
    return [one for number, one in enumerate(found) if one not in found[:number]]


def _way(way: object) -> dict:
    return {"kind": getattr(way, "kind", "none"), "days": DAYS, "why": str(getattr(way, "why", "") or ""),
            "needs": int(getattr(way, "needs_bytes", 0) or 0), "free": int(getattr(way, "free_bytes", 0) or 0)}
