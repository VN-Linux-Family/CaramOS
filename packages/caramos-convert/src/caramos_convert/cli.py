"""caramos-convert: the text form of the same dialogue as the window (design 4.6; plan-phase-3.md, Task 3).

    caramos-convert              as root in a terminal: what changes, what stays, then the question; a conversion that
                                 was cut goes on without one
    caramos-convert --check      the offer and the problems; changes nothing
    caramos-convert --yes        yes to everything the offer says (tests, labs); --no-snapshot: without Timeshift
    caramos-convert --status     how far a conversion is
    caramos-convert --window     the menu entry: starts the unit, or says that one works already
    caramos-convert --reminder   the login entry, as the person: a conversion to finish or a result not yet seen

Exit codes: 0 converted (or `--check` found that it can), 3 a stopping problem or a refused computer, 4 not finished,
5 a conversion runs already, 6 a new release of CaramOS is halfway out: nothing has changed, and later it can.

A yes in a terminal never runs the conversion in this process: the program looks and asks while it holds the engine's
lock, writes answer.json, lets the lock go and starts caramos-convert.service. A dropped ssh connection then ends this
program, never the install. Everything is imported before the start, because the package is gone at the end.
"""

from __future__ import annotations

import argparse
import errno
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TextIO

from caramos_convert import texts

UNIT = "caramos-convert.service"
RESUME_UNIT = "caramos-convert-resume.service"
RUN = "run/caramos-convert"
STATUS = f"{RUN}/status.json"
# The same for the other accounts of the computer, without what root found out about programs and accounts.
STAGE = f"{RUN}/stage.json"
FOR_EVERYBODY = ("type", "done", "total", "ok", "code", "changed", "by_itself")
ANSWER = f"{RUN}/answer.json"
LOCK = f"{RUN}/lock"
ASKED_BY = f"{RUN}/asked-by"
JOURNAL = "var/lib/caramos/converting"
RESULT = "var/cache/caramos-convert/result.json"
WAY_BACK = "/var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt"
SEEN = ".local/state/caramos-convert/seen"
CACHE = "var/cache/caramos-convert"
PROGRAM = "/usr/bin/caramos-convert"
# So many starts of the computer try to finish a conversion. After that only a person does.
STARTS = 3

CONVERTED, STOPPED, NOT_FINISHED, RUNNING, NOT_OUT_YET = 0, 3, 4, 5, 6
# The stages in which the engine only looks and asks: a new start may replace it.
ASKING = ("look", "ask")
# How long the text form waits for the engine's lock: `lock_is_held` of root (`sudo caramos-convert --status`) takes it for
# a moment. The other accounts cannot open the file.
LOCK_WAIT = 2.0

Look = Callable[[Path], dict]


# -- the files the engine and this program share ---------------------------------------------------------------------
def offer_digest(offer: Mapping) -> str:
    """sha256 over what the person said yes to: edition, release, upgrade_first, adds, removes, and the accounts that
    cannot be tried."""
    chosen = {
        "edition": offer.get("edition"),
        "release": offer.get("release"),
        "upgrade_first": bool(offer.get("upgrade_first")),
        "adds": sorted(offer.get("adds") or ()),
        "removes": sorted(offer.get("removes") or ()),
        "untried": sorted(texts.untried(offer)),
    }
    return hashlib.sha256(json.dumps(chosen, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def status_text(stage: str, message: Mapping) -> str:
    """A line of status.json: the file's own "stage" first, because the package's scripts read the first one."""
    body = {key: value for key, value in message.items() if key != "stage"}
    return json.dumps({"stage": stage, **body}, ensure_ascii=False) + "\n"


def _run_folder(root: Path) -> Path:
    folder = root / RUN
    folder.mkdir(mode=0o755, parents=True, exist_ok=True)
    return folder


def _write(path: Path, text: str, mode: int) -> None:
    """Temporary file, then rename: a reader never sees half of it."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
    try:
        os.fchmod(fd, mode)
        os.write(fd, text.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(temporary, path)


def write_status(root: Path, stage: str, message: Mapping) -> None:
    """/run/caramos-convert/status.json, for root alone, and stage.json for everybody, in a folder of 0755."""
    _run_folder(root)
    _write_both(root, status_text(stage, message))


def _write_both(root: Path, status: str) -> None:
    _write(root / STATUS, status, 0o600)
    said = json.loads(status)
    _write(root / STAGE, status_text(said.get("stage", ""), {key: said[key] for key in FOR_EVERYBODY if key in said}), 0o644)


def remove_status(root: Path) -> None:
    for name in (STATUS, STAGE):
        (root / name).unlink(missing_ok=True)


def read_status(root: Path) -> dict | None:
    """All of it for root, and what is for everybody for another account."""
    try:
        try:
            text = (root / STATUS).read_text(encoding="utf-8")
        except PermissionError:
            text = (root / STAGE).read_text(encoding="utf-8")
        value = json.loads(text)
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def write_answer(root: Path, offer: Mapping, snapshot: bool) -> None:
    """The yes of a terminal, for the engine: answer.json, 0600."""
    _run_folder(root)
    answer = {"answer": "start", "snapshot": bool(snapshot), "offer": offer_digest(offer)}
    _write(root / ANSWER, json.dumps(answer) + "\n", 0o600)


def take_lock(root: Path, *, wait: float = 0) -> int | None:
    """flock on /run/caramos-convert/lock, the engine's own; None when somebody else holds it after `wait` seconds. The
    file is root's alone, as the one of caramos-ota."""
    _run_folder(root)
    fd = os.open(root / LOCK, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    os.fchmod(fd, 0o600)
    deadline = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except OSError as error:
            if error.errno not in (errno.EWOULDBLOCK, errno.EAGAIN) or time.monotonic() >= deadline:
                os.close(fd)
                return None
        time.sleep(0.2)


def _in_the_list_of_locks(path: Path, listed: Path = Path("/proc/locks")) -> bool:
    """A line of a lock that is held: `1: FLOCK  ADVISORY  WRITE 1234 00:1a:1048 0 EOF`."""
    try:
        inode = str(path.stat().st_ino)
        lines = listed.read_text(encoding="ascii", errors="replace").splitlines()
    except OSError:
        return False
    return any(len(words) > 5 and words[1] == "FLOCK" and words[5].rpartition(":")[2] == inode for words in map(str.split, lines))


def lock_is_held(root: Path) -> bool:
    """Whether an engine (or a terminal that asks) holds the lock. Without root the kernel's list of locks says so."""
    try:
        fd = os.open(root / LOCK, os.O_RDONLY | os.O_CLOEXEC)
    except PermissionError:
        return _in_the_list_of_locks(root / LOCK)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except OSError:
        return True
    finally:
        os.close(fd)


def unit_works(unit: str = UNIT) -> bool:
    """A oneshot unit that works is `activating`; `systemctl is-active` exits with 3 then."""
    try:
        state = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, check=False).stdout
    except OSError:
        return False
    return state.strip() in ("active", "activating")


# -- what the person reads -------------------------------------------------------------------------------------------
def second_start(lang: str, status: Mapping | None) -> list[str]:
    """What a second start says, from status.json read once."""
    stage = str((status or {}).get("stage", ""))
    if stage in ASKING:
        return [texts.word(lang, "open-elsewhere")]
    lines = [texts.word(lang, "working")]
    if stage in texts.STAGES:
        lines.append(texts.stage(lang, stage) + ".")
    return lines


def offer_text(lang: str, offer: Mapping, *, asks: bool = True) -> list[str]:
    """The offer page as text. `asks`: the question comes after it."""
    lines = [texts.word(lang, "offer-title"), "", texts.lead(lang, offer), ""]
    lines += [texts.flat(line) for line in texts.offer_lines(lang, offer)]
    stopping, notes = texts.offer_problems(lang, offer, terminal=True)
    for heading, items in ((texts.word(lang, "wait" if texts.only_waits(offer) else "problems"), stopping), (texts.word(lang, "notes"), notes)):
        if items:
            lines += ["", heading + ":"]
            for sentence, command, details in items:
                lead, *named = sentence.split("\n")
                lines.append(f"- {lead}")
                # A problem that names accounts (Task 15): one line for each, set in.
                lines += [f"    {line}" for line in named]
                if command:
                    lines.append(f"    {command}")
                if details:
                    lines.append(f"    {texts.word(lang, 'details')}:")
                    lines += [f"    {line}" for line in details.splitlines()]
    if not stopping:
        state = offer.get("timeshift")
        if state != "ready":
            lines += ["", texts.no_timeshift(lang, offer)]
    note = "later-note-terminal" if asks and not stopping else "still-same-note"
    lines += ["", texts.word(lang, note, command=texts.PURGE)]
    return lines


def result_text(lang: str, message: Mapping) -> list[str]:
    code, detail = str(message.get("code", "")), str(message.get("detail", ""))
    changed = message.get("changed") is True
    title, body = texts.result(lang, code, detail, by_itself=message.get("by_itself") is not False, terminal=True,
                               changed=changed)
    lines = [title] + ([body] if body else [])
    details = texts.result_details(code, detail, lang=lang, changed=changed, terminal=True)
    if details:
        lines += ["", texts.word(lang, "details") + ":", details]
    missing, command = texts.left_out(lang, message)
    if message.get("ok") and missing:
        lines += ["", missing, f"    {command}"]
    if message.get("ok") and message.get("way_back"):
        lines += ["", WAY_BACK]
    return lines


def result_code(message: Mapping | None) -> int:
    if not message or message.get("type") != "result":
        return NOT_FINISHED
    code = message.get("code")
    if message.get("ok") and code == "converted":
        return CONVERTED
    if code == texts.WAIT:
        return NOT_OUT_YET
    if code in texts.REFUSALS or code in texts.STOPPING:
        return STOPPED
    return NOT_FINISHED


# -- the parts of main -----------------------------------------------------------------------------------------------
class Terminal:
    def __init__(self, lang: str, out: TextIO, inp: TextIO) -> None:
        self.lang, self.out, self.inp = lang, out, inp

    def say(self, *lines: str) -> None:
        for line in lines:
            print(line, file=self.out, flush=True)

    def yes(self, key: str, default: bool) -> bool:
        """A clear yes or no; Enter takes the default that the question shows; anything else is asked again. The end
        of the input is a no: nothing starts on an answer that was not understood."""
        while True:
            print(texts.word(self.lang, key), end="", file=self.out, flush=True)
            line = self.inp.readline()
            if not line:
                self.say("")
                return False
            if not line.strip():
                return default
            answer = texts.answer(line)
            if answer is not None:
                return answer
            self.say(texts.word(self.lang, "answer-again"))


def _engine_look(root: Path) -> dict:
    """The engine's look: support check, private view, checks and the offer (Tasks 2 and 4b)."""
    from caramos_convert import engine  # Task 4b: engine.look(root) -> an offer, or a result for a refusal
    return engine.look(root)


def _restore(root: Path, before: str | None) -> None:
    """Put status.json back as it was before this program looked (a `--check`, or "Để sau")."""
    if before is None:
        remove_status(root)
    else:
        _write_both(root, before)


def unfinished(root: Path) -> dict:
    """The page of a conversion that was cut, with what the last try since the start of the computer says of it.
    `by_itself`: the next start still tries to finish it."""
    last = read_status(root) or {}
    detail = str(last.get("detail", "")) if last.get("code") == "half" else ""
    try:
        starts = json.loads((root / JOURNAL).read_text(encoding="utf-8"))["starts"]
    except (OSError, ValueError, KeyError, TypeError):
        starts = 0
    return {"type": "result", "ok": False, "code": "half", "detail": detail, "way_back": "",
            "by_itself": not (isinstance(starts, int) and starts >= STARTS)}


def _empty_cache(root: Path, *keep: str) -> None:
    """The lists of the look (about 320 MB) go when nothing comes of it. A result that nobody has seen stays."""
    try:
        entries = list((root / CACHE).iterdir())
    except OSError:
        return
    for path in entries:
        if path.name in (Path(RESULT).name, *keep):
            continue
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)


def _watch(root: Path, terminal: Terminal, stop: threading.Event) -> None:
    """Print the stage and every tenth of the progress while the unit works."""
    last = ("", -1)
    while not stop.wait(1.0):
        status = read_status(root) or {}
        if status.get("type") != "progress":
            continue
        stage, total, done = str(status.get("stage", "")), status.get("total"), status.get("done")
        tenth = int(10 * done / total) if isinstance(total, int) and isinstance(done, int) and total > 0 else -1
        if (stage, tenth) != last:
            last = (stage, tenth)
            percent = str(max(tenth, 0) * 10)
            terminal.say(texts.word(terminal.lang, "progress-line", stage=texts.stage(terminal.lang, stage),
                                    percent=percent))


def _start_unit(root: Path, terminal: Terminal) -> None:
    """`systemctl start` returns when the conversion is over; then an answer that nobody read goes."""
    stop = threading.Event()
    watcher = threading.Thread(target=_watch, args=(root, terminal, stop), daemon=True)
    watcher.start()
    try:
        subprocess.run(["systemctl", "start", UNIT], check=False)
    finally:
        stop.set()
        (root / ANSWER).unlink(missing_ok=True)


def _ask(args: argparse.Namespace, *, root: Path, look: Look, terminal: Terminal) -> int | None:
    """Look and ask under the engine's lock. None when answer.json holds a yes, else the exit status."""
    lang = terminal.lang
    status = read_status(root)
    lock = take_lock(root, wait=LOCK_WAIT)
    if lock is None:
        if args.yes and status and status.get("stage") in ASKING and unit_works(UNIT):
            # The unit that the postinst started only looks or asks: --yes replaces it.
            subprocess.run(["systemctl", "stop", UNIT], check=False)
            lock = take_lock(root, wait=60)
        if lock is None:
            terminal.say(*second_start(lang, read_status(root) or status))
            return RUNNING
    try:
        before = (root / STATUS).read_text(encoding="utf-8")
    except OSError:
        before = None
    started = False
    try:
        if (root / JOURNAL).exists():
            if args.check:
                terminal.say(*result_text(lang, unfinished(root)))
                return NOT_FINISHED
            # The person said yes to it before. The engine takes this for somebody in a terminal and opens no window.
            write_answer(root, {}, False)
            started = True
            terminal.say(texts.word(lang, "goes-on"))
            return None
        write_status(root, "look", {"type": "looking"})
        terminal.say(texts.word(lang, "looking"))
        message = look(root)
        if message.get("type") != "offer":
            _restore(root, before)
            _empty_cache(root)
            terminal.say("", *result_text(lang, message))
            return result_code(message) if message.get("type") == "result" else NOT_FINISHED
        offer = message
        write_status(root, "ask", offer)
        terminal.say("", *offer_text(lang, offer, asks=not (args.yes or args.check)), "")
        if texts.stops(offer):
            _restore(root, before)
            _empty_cache(root, "archives")
            waits = texts.only_waits(offer)
            terminal.say(texts.word(lang, "no-start-wait" if waits else "no-start"))
            return NOT_OUT_YET if waits else STOPPED
        if args.check:
            _restore(root, before)
            _empty_cache(root, "archives")
            terminal.say(texts.word(lang, "can-convert"))
            return CONVERTED
        ready = offer.get("timeshift") == "ready"
        if args.yes:
            snapshot = ready and not args.no_snapshot
        else:
            snapshot = ready and not args.no_snapshot and terminal.yes("ask-snapshot", True)
            if not terminal.yes("ask-start", False):
                _restore(root, before)
                _empty_cache(root)
                terminal.say(texts.word(lang, "said-later"))
                return NOT_FINISHED
        write_answer(root, offer, snapshot)
        started = True
        return None
    except KeyboardInterrupt:
        (root / ANSWER).unlink(missing_ok=True)
        _restore(root, before)
        _empty_cache(root)
        terminal.say("", texts.word(lang, "said-later"))
        return NOT_FINISHED
    except Exception:
        if not started:
            _restore(root, before)
        raise
    finally:
        os.close(lock)


def converse(args: argparse.Namespace, *, root: Path, look: Look, terminal: Terminal) -> int:
    """The text form: look and ask, then hand the yes to the unit."""
    lang = terminal.lang
    code = _ask(args, root=root, look=look, terminal=terminal)
    if code is not None:
        return code
    terminal.say(texts.word(lang, "terminal-go-on", command=texts.STATUS_COMMAND))
    try:
        _start_unit(root, terminal)
    except KeyboardInterrupt:
        # Ctrl+C ends this program, not the unit.
        terminal.say("", *second_start(lang, read_status(root)))
        return NOT_FINISHED
    final = read_status(root)
    if final and final.get("type") == "offer":
        terminal.say(texts.word(lang, "new-offer"))
        return NOT_FINISHED
    if final and final.get("type") == "result":
        terminal.say("", *result_text(lang, final))
        return result_code(final)
    terminal.say(*second_start(lang, final))
    return NOT_FINISHED


def show_status(*, root: Path, terminal: Terminal) -> int:
    lang = terminal.lang
    status = read_status(root)
    if lock_is_held(root):
        terminal.say(*second_start(lang, status))
        if status and status.get("type") == "progress" and isinstance(status.get("total"), int) and status["total"]:
            terminal.say(f"{int(100 * status.get('done', 0) / status['total'])}%")
        return RUNNING
    if (root / JOURNAL).exists():
        terminal.say(*result_text(lang, unfinished(root)))
        return NOT_FINISHED
    if status and status.get("type") == "result":
        terminal.say(*result_text(lang, status))
        return result_code(status)
    terminal.say(texts.word(lang, "nothing-yet"))
    return NOT_FINISHED


def _asked_by(env: Mapping[str, str]) -> str | None:
    """The person who asked through pkexec or sudo; root is nobody at the screen."""
    for name in ("PKEXEC_UID", "SUDO_UID"):
        value = env.get(name, "")
        if value.isdigit() and value != "0" and not value.startswith("0"):
            return value
    return None


def open_from_menu(*, root: Path, env: Mapping[str, str], terminal: Terminal) -> int:
    """`--window` as root: say what works, or start the unit for the person who asked."""
    if lock_is_held(root):
        terminal.say(*second_start(terminal.lang, read_status(root)))
        return RUNNING
    folder = _run_folder(root)
    who = _asked_by(env)
    if who is None:
        (folder / "asked-by").unlink(missing_ok=True)
    else:
        _write(folder / "asked-by", who + "\n", 0o644)
    subprocess.run(["systemctl", "--no-block", "restart", UNIT], check=False)
    return CONVERTED


def reminder_needed(root: Path, home: Path) -> tuple[str, dict, str] | None:
    """("retry", page, "") while a conversion is unfinished; ("result", page, key) for a result nobody has seen."""
    if lock_is_held(root):
        return None
    if (root / JOURNAL).exists():
        return ("retry", unfinished(root), "")
    try:
        data = (root / RESULT).read_bytes()
        message = json.loads(data)
    except (OSError, ValueError):
        return None
    if not isinstance(message, dict) or not isinstance(message.get("code"), str):
        return None
    key = hashlib.sha256(data).hexdigest()
    try:
        seen = (home / SEEN).read_text(encoding="utf-8").split()
    except OSError:
        seen = []
    if key in seen:
        return None
    return ("result", {**message, "type": "result"}, key)


def mark_seen(home: Path, key: str) -> None:
    path = home / SEEN
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(key + "\n")


def remind(*, root: Path, home: Path) -> int:
    """`--reminder`, as the person at login. Leaves at once when there is nothing to say."""
    need = reminder_needed(root, home)
    if need is None:
        return CONVERTED
    kind, page, key = need
    from caramos_convert import window  # GTK only when there is something to show
    code = window.show(page, on_retry=lambda: subprocess.Popen([PROGRAM, "--window"], start_new_session=True))
    # Seen once it was on the screen; a home that cannot be written means that it comes again at the next login.
    if kind == "result" and code == 0:
        try:
            mark_seen(home, key)
        except OSError:
            pass
    return code


def _tell_on_screen(lang: str, lines: list[str]) -> None:
    from caramos_convert import window
    window.tell(texts.word(lang, "app"), "\n".join(lines))


def parser() -> argparse.ArgumentParser:
    parse = argparse.ArgumentParser(prog="caramos-convert", description="Turn this Linux Mint computer into CaramOS.")
    group = parse.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="show the offer and the problems; change nothing")
    group.add_argument("--yes", action="store_true", help="say yes to everything the offer says")
    group.add_argument("--status", action="store_true", help="say how far a conversion is")
    group.add_argument("--window", action="store_true", help="the menu entry: open the window")
    group.add_argument("--reminder", action="store_true", help="the login entry, as the person")
    parse.add_argument("--no-snapshot", action="store_true", help="no Timeshift backup")
    return parse


def main(argv: list[str], *, root: Path = Path("/"), look: Look | None = None, euid: int | None = None,
         env: Mapping[str, str] | None = None, stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    args = parser().parse_args(argv)
    env = os.environ if env is None else env
    terminal = Terminal(texts.language(env), stdout or sys.stdout, stdin or sys.stdin)
    euid = os.geteuid() if euid is None else euid
    if args.status:
        return show_status(root=root, terminal=terminal)
    if args.reminder:
        return remind(root=root, home=Path(env.get("HOME") or os.path.expanduser("~")))
    if euid != 0:
        if args.window and lock_is_held(root):
            lines = second_start(terminal.lang, read_status(root))
            if env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"):
                _tell_on_screen(terminal.lang, lines)
            else:
                terminal.say(*lines)
            return RUNNING
        try:
            return subprocess.run(["pkexec", PROGRAM, *argv], check=False).returncode
        except OSError:
            terminal.say(texts.word(terminal.lang, "need-root"))
            return STOPPED
    if args.window:
        return open_from_menu(root=root, env=env, terminal=terminal)
    return converse(args, root=root, look=look or _engine_look, terminal=terminal)
