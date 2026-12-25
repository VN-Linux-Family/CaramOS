"""A Timeshift copy of the system before the conversion (design 4.6; TC-CONV-16).

We never set Timeshift up: where its copies go is the person's choice. When they have chosen, the window offers a copy,
and the stage `snapshot` makes it. A copy that fails is the question `snapshot-failed`, asked by the engine.

Timeshift leaves the homes out of its copies by default. Somebody who sets it up and never touches that gets the system
back, and keeps their home as it is now. Who has included the homes gets them back as they were too, and loses what is
newer: way (2) of the text about the way back says both (way_back.py).
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from pathlib import Path

COMMENT = "Trước khi chuyển sang CaramOS"
# Without --tags the copy is one "on demand". Timeshift 24.06 lists O for that in its help and refuses it.
# --scripted: no question in the terminal, and no menu of devices.
COMMAND = ("timeshift", "--create", "--comments", COMMENT, "--scripted")
PROGRAM = Path("usr/bin/timeshift")
SETTINGS = Path("etc/timeshift/timeshift.json")
READY, OFF, MISSING = "ready", "off", "missing"

# Timeshift names the copy after the time it was made. It says so twice, for rsync and for btrfs alike: when it tags the
# copy, and in the path of the copy's control file.
_NAME = r"(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})"
_SNAPSHOT_RE = re.compile(rf"^Tagged snapshot '{_NAME}'|/snapshots/{_NAME}/info\.json$", re.MULTILINE)
# About once a second while it copies, ended by a carriage return: " 12.34% complete (00:01:02 remaining)".
_PROGRESS_RE = re.compile(r"^\s*\d+\.\d+% complete\b")
_ERROR = "E: "


class TimeshiftError(RuntimeError):
    """No copy was made; the message is what Timeshift said about it."""


def state(root: Path = Path("/")) -> str:
    """`ready` when Timeshift is installed and knows where its copies go, `off` when nobody set it up, `missing`."""
    if not (root / PROGRAM).is_file():
        return MISSING
    try:
        settings = json.loads((root / SETTINGS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # Not set up (only default.json is there), or settings that Timeshift itself could not read either.
        return OFF
    device = settings.get("backup_device_uuid") if isinstance(settings, dict) else None
    return READY if isinstance(device, str) and device.strip() else OFF


def create(log: logging.Logger, comment: str = COMMENT) -> str:
    """Make the copy and return its name, or raise TimeshiftError.

    Timeshift exits with 0 also when it made nothing (a device that is not there, a first run), so only the name of the
    new copy in its output counts. Its words are read in English: LANGUAGE would win over LC_ALL in another locale.
    """
    environment = {key: value for key, value in os.environ.items() if key != "LANGUAGE"}
    environment["LC_ALL"] = "C.UTF-8"
    command = [comment if word == COMMENT else word for word in COMMAND]
    try:
        result = subprocess.run(command, env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, errors="replace", check=False)
    except OSError as error:
        raise TimeshiftError(f"timeshift: {error.strerror or error}") from error
    lines = [line.rstrip() for line in result.stdout.splitlines() if line.strip() and not _PROGRESS_RE.match(line)]
    for line in lines:
        log.info("timeshift: %s", line)
    found = _SNAPSHOT_RE.search(result.stdout)
    if result.returncode != 0 or not found:
        raise TimeshiftError(_reason(lines) or f"timeshift made no copy (exit status {result.returncode})")
    name = found.group(1) or found.group(2)
    log.info("Timeshift copy %s made", name)
    return name


def _reason(lines: list[str]) -> str:
    """What went wrong, in Timeshift's words: its errors, then its last line with a letter in it (it likes to end with a
    line of dashes), each once. One of them alone can be the wrong one: the last error may be only advice ("Select
    another device or free up some space"), and the reason may come after a harmless error, without the mark of one."""
    errors = [line.removeprefix(_ERROR) for line in lines if line.startswith(_ERROR)]
    last = [line.removeprefix(_ERROR) for line in lines if any(map(str.isalpha, line))][-1:]
    return "; ".join(dict.fromkeys(errors + last))
