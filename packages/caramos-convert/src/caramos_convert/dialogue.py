"""The engine's side of the dialogue: every message goes into status.json, and to the window when there is one (the pipe of
plan-phase-3.md, Task 3).

A window can be closed, hang or never come up while an install runs, so nothing here waits for it longer than a few
seconds, except for an answer. The person can also log out meanwhile. The engine opens a window anew only for something
that the person has to see.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import select
import subprocess
import threading
import time
from collections.abc import Mapping
from pathlib import Path

from . import cli, person, stopping

log = logging.getLogger("caramos_convert")

LINE_LIMIT = 64 * 1024
# How long a window has for loading, and how long it may leave a message unread that is not only progress.
READY_SECONDS = 30
WRITE_SECONDS = 5


class Window:
    """A window that runs."""

    def __init__(self, process: subprocess.Popen) -> None:
        self.closed = False
        self._process = process
        self._loaded = threading.Event()
        # None at the end: the window has closed.
        self._answers: queue.Queue[dict | None] = queue.Queue()
        self._unsent = b""
        os.set_blocking(process.stdin.fileno(), False)
        threading.Thread(target=self._read, name="caramos-convert-window", daemon=True).start()

    def _read(self) -> None:
        rest, dropping = b"", False
        while True:
            try:
                chunk = os.read(self._process.stdout.fileno(), LINE_LIMIT)
            except OSError:
                chunk = b""
            if not chunk:
                break
            *lines, rest = (rest + chunk).split(b"\n")
            for line in lines:
                if dropping or len(line) > LINE_LIMIT:
                    log.warning("the window sent a line that is too long")
                    dropping = False
                elif line.strip():
                    self._take(line)
            if len(rest) > LINE_LIMIT:
                rest, dropping = b"", True
        self.closed = True
        self._loaded.set()
        self._answers.put(None)
        log.info("the window has closed: %s", self._process.wait())

    def _take(self, line: bytes) -> None:
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            message = None
        if isinstance(message, dict) and message.get("type") == "ready":
            self._loaded.set()
        elif isinstance(message, dict) and isinstance(message.get("answer"), str):
            log.info("the window: %s", message["answer"])
            self._answers.put(message)
        else:
            log.warning("the window sent something else: %.100r", line)

    def loaded(self, seconds: float) -> bool:
        """Whether it has everything in memory that it will ever need. Not worth a delay of a shutdown."""
        end = time.monotonic() + seconds
        while not self._loaded.wait(0.1) and time.monotonic() < end and not stopping.asked:
            pass
        return self._loaded.is_set() and not self.closed

    def send(self, message: Mapping, seconds: float) -> None:
        """With 0 seconds the message is left out when the window has not read the last one yet."""
        if self._write(0) or seconds:
            self._unsent += json.dumps(message, ensure_ascii=False).encode() + b"\n"
            if not self._write(seconds):
                log.warning("the window does not read what it is sent")

    def _write(self, seconds: float) -> bool:
        """Whether everything is in the pipe."""
        pipe, end = self._process.stdin.fileno(), time.monotonic() + seconds
        while self._unsent and not self.closed:
            try:
                self._unsent = self._unsent[os.write(pipe, self._unsent):]
            except BlockingIOError:
                if not select.select([], [pipe], [], max(0, end - time.monotonic()))[1]:
                    return False
            except OSError:
                self.closed = True
        return True

    def forget(self) -> None:
        """An answer to something that is over must not count for what comes now. "Để sau" always counts."""
        for _ in range(self._answers.qsize()):
            answer = self._answers.get()
            if answer is None or answer["answer"] == "later":
                self._answers.put(answer)

    def has(self, word: str) -> bool:
        """Whether this answer is waiting. It stays there."""
        return any(answer is not None and answer["answer"] == word for answer in tuple(self._answers.queue))

    def answer(self) -> dict | None:
        """The next one. None, from then on each time, when the window has closed."""
        answer = self._answers.get()
        if answer is None:
            self._answers.put(None)
        return answer


class Dialogue:
    """`silent`: nobody sits in front of this conversion, so no window is ever opened."""

    def __init__(self, root: Path, asked_by: int | None, *, silent: bool = False) -> None:
        self.root, self.asked_by, self.silent = root, asked_by, silent
        self._window: Window | None = None

    @property
    def closed(self) -> bool:
        return self._window is None or self._window.closed

    def open(self) -> bool:
        """Have a window, the one that is there or a new one. False when nobody could see it."""
        if self.closed and not self.silent:
            who = person.find(self.asked_by)
            if who is None:
                log.warning("nobody is logged in who could see the window")
                return False
            try:
                self._window = Window(person.open_window(who))
            except OSError:
                log.exception("no window")
        return not self.closed

    def load(self) -> None:
        """Have a window that needs no file of the package any more."""
        if self.open() and not self._window.loaded(READY_SECONDS):
            log.warning("the window is not ready")

    def stop_asked(self) -> bool:
        """Whether the person has pressed "Dừng lại" at the bar. Closing the window is no such answer: the work goes on."""
        return self._window is not None and self._window.has("stop")

    def say(self, stage: str, message: Mapping) -> None:
        try:
            cli.write_status(self.root, stage, message)
        except OSError:
            log.exception("status.json")
        if not self.closed:
            self._window.send(message, 0 if message["type"] == "progress" else WRITE_SECONDS)

    def ask(self, stage: str, message: Mapping, *answers: str) -> dict | None:
        """Say it and wait for one of these answers. None when the window closes, or when there is none."""
        if self._window is None:
            self.say(stage, message)
            return None
        self._window.forget()
        self.say(stage, message)
        with stopping.at_once():
            while (answer := self._window.answer()) is not None:
                if answer["answer"] in answers:
                    return answer
                log.warning("no answer to this: %s", answer["answer"])
        return None
