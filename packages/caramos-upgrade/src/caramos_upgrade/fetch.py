"""The download of everything that the upgrade needs, into the folder of the view (design of the upgrade, stage `fetch`).

Nothing else on the computer changes: its sources, lists, downloads and the marks of apt stay. What has come is kept when
the network goes, when the power goes and when the person stops, and the next try asks only for the rest. Before a try the
files that are there are compared with the signed lists, and those that no version of the plan needs any more go.

How it can end (END):

    ""              every file is here, and is the one of the signed lists
    fetch-metered   somebody pays for this network by the megabyte, and nobody has said that it may be used
    fetch-offline   the network is gone, and has not come back for a while
    fetch-room      the disk is nearly full
    fetch-renewed   a source has other files now than its lists said: look again, then go on
    fetch-damaged   what came is not what the signed lists say, also when it came again
    fetch-failed    anything else; the detail has apt's words
"""

from __future__ import annotations

import logging
import re
import shutil
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from caramos_convert import checks as convert_checks
from caramos_convert.checks import MIB
from caramos_convert.texts import FULL
from caramos_convert.view import ViewError

from . import cuts
from .view import File, UpgradeView

log = logging.getLogger("caramos_upgrade")

ENDS = ("fetch-metered", "fetch-offline", "fetch-room", "fetch-renewed", "fetch-damaged", "fetch-failed")
# The seconds before another try. They are counted anew whenever something has come: a line that drops every few minutes
# still gets there. apt itself has asked for each file three times by then.
# After the first ones it asks each minute for an hour: the person was told that it goes on when the network is back (SILENT).
WAITS = (5, 15, 30, *(60,) * 60)
# The seconds in which not one byte comes. apt does not try an address again that has not answered it once: when the network is
# back, the same apt goes on through all the other files and brings none (tried with 181 files). A new one brings them.
STILL = 90
# After so many the person hears of it. They cannot know otherwise: the bar stands still in large files too.
SILENT = 60
# The person's programs write on the same disk meanwhile.
LEAST_FREE = 500 * MIB
NETWORK = re.compile(r"Could not (?:resolve|connect)|Temporary failure|Connection (?:failed|timed out|refused|reset)|timed out"
                     r"|Cannot initiate the connection|Network is unreachable|No route to host|Failed to fetch .* 5\d\d "
                     r"|Error reading from server|Connection closed|Unable to connect|TLS connection|Undetermined Error")
# Of a file asked for by its version: no later try brings it.
GONE = re.compile(r" 404 |File not found|^E: Version .* was not found|^E: Can't find a source to download", re.MULTILINE)
RENEWED = re.compile(r" 404 |Hash Sum mismatch|File has unexpected size|Unable to fetch some archives, maybe run apt-get update")


@dataclass(frozen=True)
class End:
    code: str = ""
    detail: str = ""


class _Full(Exception):
    pass


class _Still(Exception):
    pass


def run(view: UpgradeView, names: Sequence[str], files: dict[str, File], *, metered: bool, say: Callable[..., None]) -> End:
    """Have every file of `files` in the cache. `metered`: the person has said that this network may be used even when it
    costs. `say` gets the bytes that are here and those of the whole, and `still=True` besides while nothing has come for
    SILENT seconds; an exception from it ends the download."""
    cuts.point("fetch-tidy", view.root)
    view.tidy(files)
    missing = view.not_here(files, drop=True)
    whole = sum(file.size for file in files.values())
    waits, again = list(WAITS), False
    last = (-1, 0.0)    # the bytes, and since when there are so many
    came = time.monotonic()    # the last byte, whichever try has brought it

    def tell(done: int) -> None:
        say(done, whole, **({"still": True} if time.monotonic() - came >= SILENT else {}))

    def show(done: int, total: int) -> None:
        nonlocal last, came
        if done != last[0]:
            if done > last[0] >= 0:
                came = time.monotonic()
            last = (done, time.monotonic())
        elif time.monotonic() - last[1] >= STILL:
            raise _Still
        if shutil.disk_usage(view.archives).free < LEAST_FREE:
            raise _Full
        tell(whole - total + done)

    while missing:
        if not metered and convert_checks.metered(view.root):
            return End("fetch-metered")
        rest = sum(files[name].size for name in missing)
        before = _bytes(view)
        words, last = "", (-1, 0.0)
        cuts.point("fetch", view.root)
        try:
            show(0, rest)
            view.bring(names, rest, show)
        except _Full:
            return End("fetch-room")
        except _Still:
            words = "Connection timed out: nothing has come for a while"
        except ViewError as error:
            words = str(error)
        there = {name for name in missing if (view.archives / name).is_file()}
        if not words:
            # apt has compared what it brought. Only what it did not bring can be missing, or what was changed since.
            missing = view.not_here({name: files[name] for name in missing}, drop=True)
            if missing and again:
                return End("fetch-damaged", " ".join(missing))
            again = True
            continue
        missing = [name for name in missing if name not in there]
        log.warning("the download stopped: %s", words)
        if any(map(FULL.search, words.splitlines())):
            return End("fetch-room")
        if NETWORK.search(words):
            if _bytes(view) > before:
                waits = list(WAITS)
            if not waits:
                return End("fetch-offline")
            _wait(waits.pop(0), lambda: tell(whole - sum(files[name].size for name in missing)))
        elif RENEWED.search(words):
            return End("fetch-renewed", words)
        else:
            return End("fetch-failed", words)
    cuts.point("fetch-sync", view.root)
    view.sync()
    say(whole, whole)
    return End()


def _bytes(view: UpgradeView) -> int:
    """What is in the cache, with the files that are there in part."""
    return sum(path.stat().st_size for path in view.archives.rglob("*.deb*") if path.is_file())


def _wait(seconds: float, tick: Callable[[], None]) -> None:
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        tick()
        time.sleep(min(1, left))
