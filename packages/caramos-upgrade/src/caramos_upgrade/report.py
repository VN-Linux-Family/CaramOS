"""What the stages found, for a person to read: what comes and goes, what is in the way, how the trial run went, and what
each account loses."""

from __future__ import annotations

import time

from caramos_convert.texts import joined, printable, size

from . import texts
from .rehearse import LOST
from .stages import FETCH, LOOK, REHEARSE, Report

# The names in these lines are for the sentence. The rest of every other one is a program's own words.
NAMED = ("package", "removed", "missing", "unwanted", "identity", "source", "module", "system", "rewritten", "kept")


def lines(lang: str, report: Report) -> list[str]:
    found = ["", texts.word(lang, "title"), ""]
    if report.upgrades:
        found += texts.plan(lang, report.installs, report.upgrades, tuple(report.removals), report.download, report.growth,
                            report.timeshift)
        found.append("")
    for heading, stops in (("problems", True), ("notes", False)):
        items = [(code, detail) for code, detail, one in report.problems if bool(one) == stops]
        found += [*listed(lang, heading, items), ""] if items else []
    if report.stage == LOOK or not report.looked_well:
        return found + [texts.word(lang, "can" if report.looked_well else "cannot"), texts.word(lang, "unchanged")]
    if report.end:
        code, detail = report.end
        found += [texts.ENDS[lang][code], *_words(lang, [detail] if code == "fetch-failed" else []), ""]
        return found + [texts.word(lang, "not-downloaded"), texts.word(lang, "kept")]
    if report.stage == FETCH:
        return found + [texts.word(lang, "downloaded"), texts.word(lang, "kept")]
    return found + _trial(lang, report)


def headed(lang: str, report: Report, same: bool = True) -> list[str]:
    """A report of an earlier time, with its time. `same`: whether the computer is still the one that was rehearsed."""
    when = time.strftime("%H:%M %d/%m/%Y" if lang == "vi" else "%Y-%m-%d %H:%M", time.localtime(report.time))
    late = [] if same or report.stage != REHEARSE or report.end or report.failed else ["", texts.word(lang, "outdated")]
    return [texts.word(lang, "when", time=when), *lines(lang, report), *late]


def listed(lang: str, heading: str, items: list[tuple[str, str]]) -> list[str]:
    found = [texts.word(lang, heading)]
    for code, detail in items:
        sentence, command, words = texts.problem(lang, code, detail)
        found += f"- {sentence}".replace("\n", "\n    ").split("\n")
        if command:
            found.append(f"    {command}")
        found += _words(lang, [words] if words else [])
    return found


def _words(lang: str, words: list[str]) -> list[str]:
    given = [line for word in words for line in word.strip().splitlines()]
    return [f"    {texts.word(lang, 'details')}", *(f"    {line}" for line in given)] if given else []


def _trial(lang: str, report: Report) -> list[str]:
    kinds: dict[str, list[str]] = {}
    losses: dict[str, dict[str, list[str]]] = {}
    unseen = []
    for line in report.lines:
        code, _, rest = line.partition(" ")
        if code in ("closed", "away"):
            unseen.append((code, rest))
        elif code.removeprefix("lost-") in LOST and code.startswith("lost-"):
            name, _, what = rest.partition(" ")
            losses.setdefault(name, {}).setdefault(code.removeprefix("lost-"), []).append(what)
        else:
            kinds.setdefault(code, []).append(rest)
    found = []
    numbers = report.numbers
    if "written" in numbers and "upgrade" in numbers:
        minutes = max(1, round(sum(numbers.get(part, 0) for part in ("before", "upgrade", "finish", "accounts")) / 60))
        found += [texts.word(lang, "tried", minutes=minutes, written=size(lang, numbers["written"])), ""]
    failed = [line.partition(" ")[0] for line in report.failed]
    for heading, wanted in (("found", True), ("notes", False)):
        codes = [code for code in kinds if (code in failed) == wanted]
        if codes:
            found += [texts.word(lang, heading), *(line for code in codes for line in _kind(lang, code, kinds[code])), ""]
    people = [texts.word(lang, code, name=printable(name)) for code, name in unseen]
    for name, lost in losses.items():
        things = [texts.LOSSES[lang][kind].format(names=joined(lang, lost[kind]), count=len(lost[kind])) for kind in LOST if kind in lost]
        people.append(texts.word(lang, "losing", name=printable(name), things="; ".join(things)))
    if people:
        found += [texts.word(lang, "accounts"), *(f"- {line}" for line in people), ""]
    if failed:
        return [*found, texts.word(lang, "not-ready"), texts.word(lang, "kept")]
    return [*found, texts.word(lang, "ready"), texts.word(lang, "kept"), texts.word(lang, "later")]


def _kind(lang: str, code: str, given: list[str]) -> list[str]:
    sentence = texts.FOUND[lang][code].format(names=", ".join(given))
    if code == "account":
        # <name> <words>
        return [f"- {sentence}", *(f"    {line.replace(' ', ': ', 1)}" for line in given)]
    if code == "place":
        sentence = texts.FOUND[lang][code].format(names=", ".join(line.partition(" ")[2] for line in given))
    return [f"- {sentence}", *(_words(lang, [line for line in given if line]) if code not in (*NAMED, "place") else [])]
