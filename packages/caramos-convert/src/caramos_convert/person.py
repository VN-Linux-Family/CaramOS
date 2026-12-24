"""The person at the computer, and the window on their screen (plan-phase-3.md, Task 3).

`find` asks logind for the active session of seat0; `open_window` starts the window as that person in a scope of its
own. The scope matters: caramos-convert.service is a oneshot unit, and when its engine ends, systemd ends everything
left in it. The page with "Khởi động lại" must outlive it.
"""

from __future__ import annotations

import os
import pwd
import re
import secrets
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

WINDOW = Path("/usr/lib/caramos-convert/window")
PYTHON = "/usr/bin/python3"
# The only variables that reach the window. Everything else of the person's manager (LD_PRELOAD, a token) stays out.
KEEP = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "XDG_CURRENT_DESKTOP",
        "XDG_DATA_DIRS", "LANG", "LANGUAGE", "LC_ALL", "HOME", "USER", "PATH")
DEFAULT_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
GRAPHICAL = ("x11", "wayland")
# The computer's language, for a person whose user manager does not answer (Debian's place; systemd reads it too).
SYSTEM_LOCALE = Path("/etc/default/locale")
LOCALE_NAME = re.compile(r"[A-Za-z0-9_.@-]+")
LANGUAGE_NAMES = ("LANG", "LANGUAGE", "LC_ALL")


@dataclass(frozen=True)
class Person:
    uid: int
    name: str
    environment: Mapping[str, str] = field(default_factory=dict)


def _run(argv: list[str]) -> str | None:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def _properties(text: str) -> dict[str, str]:
    values = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            values[key] = value
    return values


def find(asked_by: int | None) -> Person | None:
    """The active graphical session of a person on seat0, or None.

    None also when `asked_by` names somebody else: a package installed over ssh must not put a window on the screen of
    whoever happens to sit at the computer. Somebody who asked and works from afar (xrdp) has a graphical session without
    a seat: the window belongs there then.
    """
    seat = (_run(["loginctl", "show-seat", "seat0", "--property=ActiveSession", "--value"]) or "").strip()
    found = _in_session(seat, "seat0") if seat else None
    if found is not None and (asked_by is None or asked_by == found.uid):
        return found
    if asked_by is None:
        return None
    listed = _run(["loginctl", "show-user", str(asked_by), "--property=Sessions", "--value"]) or ""
    for session in listed.split():
        found = _in_session(session, "")
        if found is not None and found.uid == asked_by:
            return found
    return None


def _in_session(session: str, seat: str) -> Person | None:
    """The person of this session when it is an active graphical one on `seat` (empty: on no seat)."""
    text = _run(["loginctl", "show-session", session, "--property=Name", "--property=User", "--property=Class",
                 "--property=Type", "--property=Active", "--property=Seat", "--property=Remote",
                 "--property=Display"])
    if text is None:
        return None
    values = _properties(text)
    if (values.get("Seat", "") != seat or values.get("Active") != "yes" or values.get("Class") != "user"
            or values.get("Type") not in GRAPHICAL or (seat and values.get("Remote") == "yes")):
        return None
    try:
        uid = int(values.get("User", ""))
    except ValueError:
        return None
    name = values.get("Name", "")
    if uid == 0 or not name:
        return None
    return Person(uid, name, environment(uid, name, display=values.get("Display", "")))


def _unquote(value: str) -> str:
    """systemctl show-environment writes a value with special characters as $'…', with C escapes."""
    if not (value.startswith("$'") and value.endswith("'")):
        return value
    inner = value[2:-1].encode("utf-8")
    return inner.decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")


def environment(uid: int, name: str, *, display: str = "") -> dict[str, str]:
    """The person's own session variables, from their user manager, cut down to KEEP."""
    values: dict[str, str] = {}
    text = _run(["systemctl", "--user", "-M", f"{name}@", "show-environment"])
    for key, value in _properties(text or "").items():
        if key in KEEP:
            values[key] = _unquote(value)
    try:
        entry = pwd.getpwnam(name)
        home = entry.pw_dir
    except KeyError:
        home = f"/home/{name}"
    if not any(values.get(key) for key in LANGUAGE_NAMES):
        # Without it a Vietnamese computer would get the window in English (M2 of the review).
        lang = system_lang() or os.environ.get("LANG", "")
        if lang:
            values["LANG"] = lang
    values.setdefault("HOME", home)
    values.setdefault("USER", name)
    values.setdefault("PATH", DEFAULT_PATH)
    values.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    values.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
    if display:
        values.setdefault("DISPLAY", display)
    if "XAUTHORITY" not in values and os.path.exists(os.path.join(values["HOME"], ".Xauthority")):
        values["XAUTHORITY"] = os.path.join(values["HOME"], ".Xauthority")
    return values


def system_lang(root: Path = Path("/")) -> str:
    """LANG of /etc/default/locale, or an empty string: also when a power cut has left something else there, which no
    program could be started with."""
    try:
        text = (root / SYSTEM_LOCALE.relative_to("/")).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    value = _properties(text).get("LANG", "").strip().strip('"\'')
    return value if LOCALE_NAME.fullmatch(value) else ""


def scope_command(argv: list[str], *, user: bool = False) -> list[str]:
    """`systemd-run --scope` around argv, as a unit `caramos-convert-window-<8 hex digits>.scope`."""
    unit = f"caramos-convert-window-{secrets.token_hex(4)}.scope"
    return ["systemd-run", *(["--user"] if user else []), "--scope", "--collect", "--quiet", f"--unit={unit}", *argv]


def window_command(person: Person, program: Path = WINDOW) -> list[str]:
    """The whole command: a scope, the person, an environment of KEEP only, and the window."""
    variables = [f"{key}={person.environment[key]}" for key in KEEP if key in person.environment]
    return scope_command(["runuser", "-u", person.name, "--", "env", "-i", *variables, PYTHON, "-I", str(program)])


def open_window(person: Person, program: Path = WINDOW) -> subprocess.Popen:
    """Start the window; the pipe is its stdin (engine → window) and its stdout (window → engine)."""
    return subprocess.Popen(window_command(person, program), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            close_fds=True, cwd="/")
