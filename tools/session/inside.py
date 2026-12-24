#!/usr/bin/env python3
"""Runs inside the session that session_check.py starts: starts the desktop, waits for it, looks, writes facts.json.

  inside.py cinnamon|xfce OUT      OUT gets facts.json, session.log and the pictures; exit 0 once facts.json is there
"""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

FIRST_LOOK = Path.home() / ".config/caramos/look/first-look"  # engine.py first-login wrote the look's name
START, STEP = 60, 12  # seconds to wait for the desktop, and for each thing after it


def wait(check: Callable[[], object], seconds: float = STEP) -> object:
    """What check gives, as soon as it is true, or its last answer. An error counts as "not yet"."""
    answer: object = None
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            answer = check()
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            answer = None
        if answer:
            break
        time.sleep(0.5)
    return answer


def main(edition: str, out: Path) -> int:
    desktop = importlib.import_module(edition)

    def picture(name: str) -> str:
        time.sleep(1)  # until what just changed is drawn
        path = str(out / f"{name}.png")
        subprocess.run(["import", "-window", "root", path], check=False, timeout=30)
        return path

    def window() -> None:
        subprocess.Popen(["xterm"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    with (out / "session.log").open("wb") as log:
        session = subprocess.Popen(desktop.COMMAND, stdout=log, stderr=subprocess.STDOUT)
        facts: dict = {"ready": bool(wait(desktop.ready, START))}
        try:
            time.sleep(3)  # the panel moves its parts for a moment after it has them
            facts |= desktop.look(wait, picture, window)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            facts["error"] = f"{type(error).__name__}: {error}"
            picture("failed")
        facts["first_look"] = FIRST_LOOK.is_file()
        facts["running"] = session.poll() is None
        (out / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")
        session.terminate()
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
