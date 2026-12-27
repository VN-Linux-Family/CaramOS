"""Logging helpers for CaramOS OTA."""

from __future__ import annotations

import contextlib
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from .constants import LOG_DIR

_log_file: Path | None = None
ADMINISTRATORS = "adm"   # the group that reads the logs of the system


def for_administrators(fd: int) -> None:
    """The open file of root is read by root and by the administrators' accounts, as those of the journal: apt names the
    software and the sources of the computer in it."""

    os.fchmod(fd, 0o640)
    if os.geteuid() == 0:
        with contextlib.suppress(OSError, LookupError):   # without that group it is root's alone
            shutil.chown(fd, group=ADMINISTRATORS)


def now_iso() -> str:
    """Return the current local time in ISO-8601 format."""

    return datetime.now().astimezone().isoformat()


def init_log() -> None:
    """Initialize the daily OTA log file. Where it cannot be written (a full disk, a read-only folder) there is none:
    no update may end because of its log."""

    global _log_file
    _log_file = None
    path = LOG_DIR / f"{datetime.now().strftime('%Y-%m-%d')}.log"
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
        try:
            for_administrators(fd)
        finally:
            os.close(fd)
        _log_file = path
    except OSError as error:
        log_warn(f"No log: {path} cannot be written ({error.strerror})")


def current_log_file() -> Path | None:
    """Return the active log file path, if logging has been initialized."""

    return _log_file


def log(level: str, message: str) -> None:
    """Write one OTA log line and mirror warnings/errors to stderr. A file that cannot be written is no error: the log
    is given up for the rest of the run, so that no command gets it as its stderr (apt.run_command)."""

    global _log_file
    line = f"{now_iso()} [{level}] {message}"
    path = _log_file
    if path is not None:
        try:
            with path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError as error:
            _log_file = None
            log_warn(f"No log: {path} cannot be written ({error.strerror})")
    if level in {"ERROR", "WARN"}:
        with contextlib.suppress(OSError):
            print(line, file=sys.stderr)


def log_info(message: str) -> None:
    log("INFO", message)


def log_warn(message: str) -> None:
    log("WARN", message)


def log_error(message: str) -> None:
    log("ERROR", message)


def print_ok(message: str) -> None:
    print(f"[✓] {message}")


def print_fail(message: str) -> None:
    print(f"[✗] {message}")
