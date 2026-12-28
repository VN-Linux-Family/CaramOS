"""The window that asks first (design 4.6; plan-phase-3.md, Task 3).

It runs as the person, started by the engine through `person.open_window`, and talks with it over a pipe: one JSON
object per line, the engine's on stdin, its own answers on stdout. Everything it needs is loaded before it says
`{"type":"ready"}`: at the end of a conversion the package and its files are gone, and the last page has to open all
the same.

GTK 3, the system's theme and accent, no colours of its own (DESIGN.md). 640 px wide.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from caramos_convert import person, texts  # noqa: E402

WIDTH = 640
MARGIN = 24
# A problem that names more accounts than this (Task 15) shows their lines in a list of its own, this high.
ACCOUNTS = 3
ACCOUNT_LINES_HEIGHT = 160
LINE_LIMIT = 64 * 1024
# So long after the login the reminder stays above what the desktop still opens.
LOGIN_SECONDS = 30
ICON = "system-software-update"
# When the icon theme of the computer lacks one. GNOME's own, which stands behind every other, has no emblem-ok since
# Ubuntu 26.04.
INSTEAD = {ICON: "software-update-available-symbolic", "emblem-ok-symbolic": "object-select-symbolic"}
# Every icon the window shows, loaded before `ready`.
ICONS = (ICON, "emblem-ok-symbolic", "dialog-warning-symbolic", "dialog-information-symbolic",
         "dialog-error-symbolic")
ANSWERS = ("start", "later", "check", "continue", "stop", "retry")
MESSAGES = ("wait", "looking", "offer", "progress", "ask", "result")
TIMESHIFT = ("timeshift-launcher",)
# "Thử lại" when no engine hears it any more: the menu entry starts a new one (cli.PROGRAM), as the reminder does.
RETRY = ("/usr/bin/caramos-convert", "--window")

# Through the session, as CaramOS's own windows restart: the desktop asks when a program has unsaved work, which
# `systemctl reboot` alone would lose. A computer that was converted has caramos-ota; without it, the plain way.
RESTART = ("sh", "-c", '/usr/bin/python3 -I -c "import sys; from caramos_ota import session_restart; '
                       'sys.exit(not session_restart.restart_computer())" || exec systemctl reboot')


def log(text: str) -> None:
    print(f"caramos-convert window: {text}", file=sys.stderr, flush=True)


def in_session(argv: list[str]) -> list[str]:
    """A command that belongs to the person's session. The window does not: the engine started it in a scope of the system
    (person.py), and there polkit wants an administrator's password for a restart and has no window to ask for it, so
    nothing at all happens. The person's own systemd starts the command where polkit finds the session."""
    if not os.path.exists(os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/nonexistent", "systemd/private")):
        return argv
    return person.scope_command(argv, user=True)


def parse(line: bytes) -> dict | None:
    """One line of the engine, or None (logged) when it is none of the messages."""
    if len(line) > LINE_LIMIT:
        log(f"ignored a line of {len(line)} bytes")
        return None
    try:
        message = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        log(f"ignored a line that is not JSON: {line[:200]!r}")
        return None
    if not isinstance(message, dict) or message.get("type") not in MESSAGES:
        log(f"ignored a message: {line[:200]!r}")
        return None
    if message["type"] == "progress" and not all(isinstance(message.get(key), int) for key in ("done", "total")):
        log(f"ignored a progress without numbers: {line[:200]!r}")
        return None
    return message


class LineReader:
    """Lines of a file descriptor in the main loop. A line over LINE_LIMIT is dropped whole, whatever its length."""

    def __init__(self, fd: int, on_line: Callable[[bytes], None], on_end: Callable[[], None]) -> None:
        self.fd, self.on_line, self.on_end = fd, on_line, on_end
        self.buffer = b""
        self.dropping = False
        os.set_blocking(fd, False)
        self.source = GLib.io_add_watch(fd, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._ready)

    def _ready(self, _fd: int, _condition: int) -> bool:
        try:
            chunk = os.read(self.fd, 65536)
        except BlockingIOError:
            return True
        except OSError:
            chunk = b""
        if not chunk:
            self.source = 0
            self.on_end()
            return False
        self.buffer += chunk
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            if self.dropping:
                self.dropping = False
                log("ignored a line longer than 64 KiB")
            elif line.strip():
                self.on_line(line)
        if len(self.buffer) > LINE_LIMIT:
            self.buffer, self.dropping = b"", True
        return True


def free_name(folder: Path, stem: str, suffix: str = ".txt") -> Path:
    """`stem.txt`, or `stem (2).txt` and on when it is taken."""
    candidate, number = folder / f"{stem}{suffix}", 1
    while candidate.exists() or candidate.is_symlink():
        number += 1
        candidate = folder / f"{stem} ({number}){suffix}"
    return candidate


def save_way_back(home: Path, lang: str, text: str) -> Path:
    """Write the way back into the home, as the person: never over a file that is there. A write that fails (a full
    disk) takes its file away again, so that the next try gets the same name."""
    while True:
        path = free_name(home, texts.word(lang, "way-back-file"))
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
        except FileExistsError:
            continue
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(text if text.endswith("\n") else text + "\n")
        except OSError:
            path.unlink(missing_ok=True)
            raise
        return path


def escape(text: str) -> str:
    return GLib.markup_escape_text(text)


def runs_markup(line: texts.Line) -> str:
    return "".join(f"<b>{escape(text)}</b>" if bold else escape(text) for text, bold in line)


def label(markup: str = "", *, text: str | None = None, dim: bool = False, small: bool = False,
          selectable: bool = False, mono: bool = False) -> Gtk.Label:
    widget = Gtk.Label(xalign=0, wrap=True, selectable=selectable)
    widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    widget.set_max_width_chars(70)
    widget.set_width_chars(40)
    if text is not None:
        markup = escape(text)
    if small:
        markup = f"<small>{markup}</small>"
    if mono:
        markup = f"<tt>{markup}</tt>"
    widget.set_markup(markup)
    if dim:
        widget.get_style_context().add_class("dim-label")
    return widget


class Controller:
    """The window and its state. `send` writes one answer to the engine; `app` holds the inhibitor when there is one.

    caramos-upgrade has a window of the same parts: its own class says here what is different."""

    words = texts
    icon = ICON
    icons_shown = ICONS
    # "Thử lại" when no engine hears it any more.
    again = RETRY

    def __init__(self, *, env: Mapping[str, str], send: Callable[[dict], None], app: Gtk.Application | None = None,
                 home: Path | None = None, on_retry: Callable[[], None] | None = None,
                 run: Callable[[list[str]], None] | None = None) -> None:
        self.lang = self.words.language(env)
        self.log_pages = bool(env.get("CARAMOS_CONVERT_WINDOW_LOG"))  # for the tests that run it as a program
        self.send_line, self.app = send, app
        self.home = home or Path(env.get("HOME") or os.path.expanduser("~"))
        self.on_retry = on_retry
        self.run = run or (lambda argv: subprocess.Popen(in_session(argv), start_new_session=True))
        self.message: dict = {"type": "looking"}
        self.started = False
        self.finished = False  # a result came
        self.closed = False
        self.asked = False  # the offer was shown once
        self.told = False  # so was the result
        self.engine_gone = False  # the pipe ended after a result: no engine hears an answer any more
        self.snapshot = True
        self.stopping = False  # "Dừng lại" was pressed at the bar, and the engine has not said so yet
        self.note = ""  # a line under a result: where the way back was saved
        self.inhibit_cookie = 0
        self.inhibited = False
        self.page = ""
        self.pulse = 0
        self.bar: Gtk.ProgressBar | None = None

        self.window = Gtk.ApplicationWindow(application=app) if app else Gtk.Window()
        self.window.set_default_size(WIDTH, -1)
        self.window.set_size_request(WIDTH, -1)
        self.window.set_resizable(False)
        self.window.set_position(Gtk.WindowPosition.CENTER)
        self.window.set_icon_name(self.icon)
        self.window.connect("delete-event", self._on_delete)
        self.size: tuple[int, int] | None = None
        self.window.connect("size-allocate", self._on_size)
        self.icons = self._load_icons()

        self.header = Gtk.HeaderBar(show_close_button=True)
        switch = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        switch.get_style_context().add_class("linked")
        self.lang_buttons = {}
        group = None
        for lang in self.words.LANGUAGES:
            button = Gtk.RadioButton.new_with_label_from_widget(group, self.words.word(lang, f"switch-{lang}"))
            button.set_mode(False)
            group = group or button
            button.set_active(lang == self.lang)
            button.connect("toggled", self._on_language, lang)
            switch.pack_start(button, False, False, 0)
            self.lang_buttons[lang] = button
        self.header.pack_end(switch)
        self.window.set_titlebar(self.header)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        # GTK's overlay bar is hidden until the pointer moves: on 1024x600 nothing would show that there is more.
        self.scroll.set_overlay_scrolling(False)
        self.scroll.set_propagate_natural_height(True)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        for side in ("top", "bottom", "start", "end"):
            getattr(self.body, f"set_margin_{side}")(MARGIN)
        self.scroll.add(self.body)
        outer.pack_start(self.scroll, True, True, 0)
        self.actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for side in ("bottom", "start", "end"):
            getattr(self.actions, f"set_margin_{side}")(MARGIN)
        outer.pack_end(self.actions, False, False, 0)
        self.window.add(outer)
        self.buttons: dict[str, Gtk.Button] = {}
        self.render()
        self.window.show_all()

    # -- loading -------------------------------------------------------------------------------------------------
    def _load_icons(self) -> dict[tuple[str, int], object]:
        """A symbolic icon takes the colour of the text, so that it can be seen in a dark theme too."""
        theme, style = Gtk.IconTheme.get_default(), self.window.get_style_context()
        icons = {}
        for name in self.icons_shown:
            for size in (48, 64):
                info = theme.choose_icon([name, INSTEAD.get(name, name)], size, Gtk.IconLookupFlags.FORCE_SIZE)
                try:
                    icons[(name, size)] = info.load_symbolic_for_context(style)[0] if info else None
                except GLib.Error:
                    icons[(name, size)] = None
        return icons

    def _add_image(self, box: Gtk.Box, name: str, size: int, *, dim: bool = False) -> None:
        """Nothing at all, not an empty place, when the icon is missing."""
        pixbuf = self.icons.get((name, size))
        if pixbuf is None:
            return
        image = Gtk.Image.new_from_pixbuf(pixbuf)
        if dim:
            image.get_style_context().add_class("dim-label")
        box.pack_start(image, False, False, 0)

    def _max_height(self) -> int:
        """What the title bar and the buttons of this page leave of the screen: more text than that scrolls."""
        area = self._area()
        if area is None:  # before the first showing
            display = self.window.get_display()
            area = (display.get_primary_monitor() or display.get_monitor(0)).get_workarea()
        around = sum(box.get_preferred_height()[1] for box in (self.header, self.actions))
        return max(100, area.height - around)

    def outer_height(self) -> int:
        """get_size() leaves out the title bar, which GTK draws here."""
        return self.header.get_allocated_height() + self.window.get_size()[1]

    def _on_size(self, _window: Gtk.Window, _allocation: object) -> None:
        size = tuple(self.window.get_size())
        if size != self.size:
            self.size = size
            GLib.idle_add(self._keep_on_screen)

    def _area(self) -> Gdk.Rectangle | None:
        """The part of the window's monitor that no panel covers."""
        surface = self.window.get_window()
        return surface and self.window.get_display().get_monitor_at_window(surface).get_workarea()

    def _keep_on_screen(self) -> bool:
        """The window opens small, in the middle of the screen, and grows downwards with the question. Xfce leaves it
        where it is, and the buttons end up below the edge. Nothing else moves it: before the desktop has placed it, its
        position is 0,0, which may be under a panel."""
        area = self._area()
        if area is not None:
            left, top = self.window.get_position()
            highest = area.y + area.height - self.outer_height()
            if top > max(area.y, highest):
                self.window.move(left, max(area.y, highest))
        return GLib.SOURCE_REMOVE

    # -- the pipe ------------------------------------------------------------------------------------------------
    def send(self, answer: dict) -> bool:
        """Whether the answer was written. A write into a pipe whose engine has gone comes back as EPIPE."""
        try:
            self.send_line(answer)
            return True
        except OSError as error:
            log(f"could not answer: {error}")
            return False

    def receive(self, line: bytes) -> None:
        message = parse(line)
        if message is not None:
            self.handle(message)

    def handle(self, message: dict) -> None:
        kind = message["type"]
        if self.finished and kind != "result":
            log(f"ignored {kind} after the result")
            return
        if kind == "result":
            self.finished = True
            self.note, self.page = "", ""
            self._uninhibit()
        if kind in ("progress", "ask"):
            self.started = True
        before, self.message = self.message, message
        if self._same_bar(before):
            self._show_bar()
        else:
            self.stopping = False
            self.render()
        if not self.window.get_visible() and not self.closed:
            self.window.show_all()
        if kind == "offer" and not self.asked:
            # The program that installed the package shows its last page after this window opened, and in Cinnamon on top of
            # it. Only this once: later the person may be typing somewhere else.
            self.asked = True
            self.window.present()
        if kind == "result" and not self.told:
            # Mint's Update Manager opens by itself ten minutes after the login when nobody ever set it up, and hides the
            # button that restarts, or what is wrong (Task 11, W13). No button of these pages is the default one, so a key
            # that the person is typing presses nothing.
            self.told = True
            self.window.present()

    def end_of_pipe(self) -> None:
        """Before a result: the engine was replaced, the window closes. After it, the page stays as it is, and
        "Thử lại" starts a new engine through the menu entry (`_retry`)."""
        if not self.finished:
            log("the engine has gone before a result")
            self.quit()
            return
        self.engine_gone = True

    # -- actions -------------------------------------------------------------------------------------------------
    def _on_delete(self, *_args) -> bool:
        if not self.started and not self.finished:
            self.send({"answer": "later"})
        self.quit()
        return True

    def _on_language(self, button: Gtk.RadioButton, lang: str) -> None:
        if button.get_active() and lang != self.lang:
            self.lang = lang
            self.render()

    def press(self, name: str) -> None:
        """What a button does; the tests press them by name too."""
        button = self.buttons.get(name)
        if button is None:
            raise KeyError(f"no button {name!r} on the page {self.page!r}")
        button.clicked()

    def _start(self) -> None:
        self.started = True
        self.send({"answer": "start", "snapshot": bool(self.snapshot and self.message.get("timeshift") == "ready")})
        self._inhibit()
        self.message = {"type": "progress", "stage": "fetch", "done": 0, "total": 0}
        self.render()

    def _later(self) -> None:
        self.send({"answer": "later"})
        self.quit()

    def _check(self) -> None:
        self.send({"answer": "check"})
        self.message = {"type": "looking"}
        self.render()

    def _answer(self, answer: str) -> None:
        self.send({"answer": answer})
        if answer == "stop":
            self.message = {"type": "progress", "stage": "finish", "done": 0, "total": 0}
            self.render()
        elif answer == "continue":
            self.message = {"type": "progress", "stage": "snapshot", "done": 0, "total": 0}
            self.render()

    def _stop(self) -> None:
        """At the bar, while nothing has changed yet. The engine answers in a moment."""
        self.stopping = True
        self.buttons["stop"].set_sensitive(False)
        self.send({"answer": "stop"})

    def _retry(self) -> None:
        if self.on_retry is None and not self.engine_gone and self.send({"answer": "retry"}):
            self.finished = self.told = False
            self.started = True
            self._inhibit()
            self.message = {"type": "progress", "stage": "fetch", "done": 0, "total": 0}
            self.render()
            return
        # The reminder, or an engine that has gone (replaced, or ended by `systemctl stop`): nobody would do the work
        # that a progress page shows. The menu entry starts a new conversation, in a window of its own.
        if self.on_retry is not None:
            self.on_retry()
        else:
            self.engine_gone = True
            try:
                self.run(list(self.again))
            except OSError as error:
                log(f"could not start {self.again[0]}: {error}")
        self.quit()

    def _restart(self) -> None:
        self.run(list(RESTART))

    def _restart_later(self) -> None:
        self.page = "later"
        self.render()

    def _save_way_back(self) -> None:
        try:
            path = save_way_back(self.home, self.lang, str(self.message.get("way_back", "")))
            self.note = self.words.word(self.lang, "way-back-saved", path=str(path))
        except OSError as error:
            self.note = self.words.word(self.lang, "way-back-failed", reason=error.strerror or str(error))
        self.render()

    def _open_timeshift(self) -> None:
        try:
            process = subprocess.Popen(in_session(list(TIMESHIFT)), start_new_session=True)
        except OSError as error:
            log(f"could not open Timeshift: {error}")
            return
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, process.pid, lambda *_: self._timeshift_ended())

    def _timeshift_ended(self) -> None:
        """Look again, as Timeshift may be set up now; only while the offer is the open question. By then the person
        may have said yes, or the result may be there."""
        if self.page == "offer" and not self.closed:
            self._check()

    def _copy(self, button: Gtk.Button, command: str) -> None:
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(command, -1)
        button.set_label(self.words.word(self.lang, "copied"))

    def _inhibit(self) -> None:
        if self.inhibited:
            return
        self.inhibited = True
        if self.app is not None:
            self.inhibit_cookie = self.app.inhibit(self.window, Gtk.ApplicationInhibitFlags.IDLE,
                                                   self.words.word(self.lang, "progress-title"))

    def _uninhibit(self) -> None:
        if self.inhibited and self.app is not None and self.inhibit_cookie:
            self.app.uninhibit(self.inhibit_cookie)
        self.inhibited, self.inhibit_cookie = False, 0

    def quit(self) -> None:
        if self.closed:
            return
        self.closed = True
        self._uninhibit()
        self.window.hide()
        if self.app is not None:
            self.app.quit()

    # -- pages ---------------------------------------------------------------------------------------------------
    def _pulse(self, bar: Gtk.ProgressBar) -> bool:
        if self.page != "progress" or bar is not self.bar or int(self.message.get("total") or 0) > 0:
            self.pulse = 0
            return False
        bar.pulse()
        return True

    def _clear(self) -> None:
        if self.pulse:
            GLib.source_remove(self.pulse)
            self.pulse = 0
        self.bar = None
        for box in (self.body, self.actions):
            for child in box.get_children():
                box.remove(child)
                child.destroy()
        self.buttons = {}

    def _button(self, name: str, key: str, action: Callable[[], None], *, suggested: bool = False,
                end: bool = True) -> Gtk.Button:
        button = Gtk.Button(label=self.words.word(self.lang, key))
        if suggested:
            button.get_style_context().add_class("suggested-action")
        button.connect("clicked", lambda *_: action())
        (self.actions.pack_end if end else self.actions.pack_start)(button, False, False, 0)
        self.buttons[name] = button
        return button

    def _intro(self, title: str, lead: str = "") -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self._add_image(row, self.icon, 48)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        column.set_valign(Gtk.Align.CENTER)
        column.pack_start(label(f'<span size="x-large" weight="bold">{escape(title)}</span>'), False, False, 0)
        if lead:
            column.pack_start(label(text=lead), False, False, 0)
        row.pack_start(column, True, True, 0)
        self.body.pack_start(row, False, False, 0)

    def _status(self, icon: str, title: str, body: str = "") -> None:
        """A status page: a symbolic icon, a title and a sentence or two."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(12)
        self._add_image(box, icon, 64, dim=True)
        heading = label(f'<span size="x-large" weight="bold">{escape(title)}</span>')
        heading.set_xalign(0.5)
        heading.set_justify(Gtk.Justification.CENTER)
        box.pack_start(heading, False, False, 0)
        if body:
            text = label(text=body)
            text.set_xalign(0.5)
            text.set_justify(Gtk.Justification.CENTER)
            box.pack_start(text, False, False, 0)
        self.body.pack_start(box, False, False, 0)

    def _details(self, text: str, *, mono: bool = True) -> None:
        """`mono`: the words of a program, as it wrote them; else sentences of ours."""
        expander = Gtk.Expander(label=self.words.word(self.lang, "details"))
        view = label(text=text, selectable=True, mono=mono, small=mono)
        view.set_margin_top(8)
        expander.add(view)
        self.body.pack_start(expander, False, False, 0)

    def _spinner_page(self, text: str) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        spinner = Gtk.Spinner(active=True)
        box.pack_start(spinner, False, False, 0)
        box.pack_start(label(text=text), True, True, 0)
        self.body.pack_start(box, False, False, 0)

    def render(self) -> None:
        self._clear()
        self.window.set_title(self.words.word(self.lang, "app"))
        self.header.set_title(self.words.word(self.lang, "app"))
        for lang, button in self.lang_buttons.items():
            button.set_label(self.words.word(lang, f"switch-{lang}"))
        kind = self.message.get("type")
        if self.page == "later" and kind == "result":
            self._page_later()
        else:
            getattr(self, f"_page_{kind}")()
        self.body.show_all()
        self.actions.show_all()
        self.scroll.set_max_content_height(self._max_height())
        self.window.resize(WIDTH, 1)
        if self.log_pages:
            log(f"page {self.page}")

    def _page_looking(self) -> None:
        self.page = "looking"
        self._intro(self.words.word(self.lang, "offer-title"))
        self._spinner_page(self.words.word(self.lang, "looking"))
        self._button("later", "later", self._later)

    def _page_wait(self) -> None:
        self.page = "wait"
        self._intro(self.words.word(self.lang, "offer-title"))
        self._spinner_page(self.words.word(self.lang, "busy"))
        if not self.started:
            self._button("later", "later", self._later)

    def _page_offer(self) -> None:
        self.page = "offer"
        lang, offer = self.lang, self.message
        self._intro(self.words.word(lang, "offer-title"), self.words.lead(lang, offer))
        stopping, notes = self.words.offer_problems(lang, offer)

        def problems(heading: str, items: list[tuple[str, str, str]]) -> None:
            if items:
                self.body.pack_start(label(f"<b>{escape(heading)}</b>"), False, False, 0)
                for sentence, command, details in items:
                    self._problem(sentence, command, details)

        # What stops comes first: on a small screen it is what has to be seen.
        problems(self.words.word(lang, "wait" if self.words.only_waits(offer) else "problems"), stopping)
        for line in self.words.offer_lines(lang, offer):
            self.body.pack_start(label(runs_markup(line)), False, False, 0)
        problems(self.words.word(lang, "notes"), notes)
        if not stopping:
            self._timeshift_row(str(offer.get("timeshift", "missing")))
        # With a problem that stops there is no "Để sau" to choose.
        note = self.words.word(lang, "still-same-note" if stopping else "later-note", command=self.words.PURGE)
        self.body.pack_start(label(text=note, dim=True, small=True, selectable=True), False, False, 0)
        if stopping:
            self._button("check", "check", self._check, suggested=True)
            self._button("close", "close", self._later)
        else:
            self._button("start", "start", self._start, suggested=True)
            self._button("later", "later", self._later)

    def _problem(self, sentence: str, command: str, details: str) -> None:
        # A problem that names accounts (Task 15) has its lead first, then one line for each account, set in.
        lead, *lines = sentence.split("\n")
        self.body.pack_start(label(text=lead), False, False, 0)
        if lines:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            box.set_margin_start(16)
            for line in lines:
                box.pack_start(label(text=line), False, False, 0)
            # More than ACCOUNTS accounts (a user name has no colon): their lines scroll in a list of their own, so
            # that the command and "Kiểm tra lại" stay near the lead.
            if len({line.split(": ", 1)[0] for line in lines}) > ACCOUNTS:
                inner = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
                inner.set_overlay_scrolling(False)
                inner.set_propagate_natural_height(True)
                inner.set_min_content_height(ACCOUNT_LINES_HEIGHT)
                inner.set_max_content_height(ACCOUNT_LINES_HEIGHT)
                inner.add(box)
                box = inner
            self.body.pack_start(box, False, False, 0)
        if command:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.pack_start(label(text=command, selectable=True, mono=True), True, True, 0)
            copy = Gtk.Button(label=self.words.word(self.lang, "copy"))
            copy.set_valign(Gtk.Align.CENTER)
            copy.connect("clicked", self._copy, command)
            row.pack_end(copy, False, False, 0)
            self.body.pack_start(row, False, False, 0)
        if details:
            self._details(details)

    def _timeshift_row(self, state: str) -> None:
        if state == "ready":
            check = Gtk.CheckButton(label=self.words.word(self.lang, "snapshot"))
            check.set_active(self.snapshot)
            check.connect("toggled", lambda button: setattr(self, "snapshot", button.get_active()))
            self.body.pack_start(check, False, False, 0)
            self.buttons["snapshot"] = check
            return
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.pack_start(label(text=self.words.no_timeshift(self.lang, self.message)), True, True, 0)
        if state == "off":
            button = Gtk.Button(label=self.words.word(self.lang, "open-timeshift"))
            button.set_valign(Gtk.Align.CENTER)
            button.connect("clicked", lambda *_: self._open_timeshift())
            row.pack_end(button, False, False, 0)
            self.buttons["timeshift"] = button
        self.body.pack_start(row, False, False, 0)

    def _page_progress(self) -> None:
        self.page = "progress"
        lang, message = self.lang, self.message
        self._intro(self.words.word(lang, "progress-title"))
        self.bar = Gtk.ProgressBar()
        self._show_bar()
        self.body.pack_start(self.bar, False, False, 0)
        stage = str(message.get("stage", ""))
        self.body.pack_start(label(text=self.words.stage(lang, stage)), False, False, 0)
        self.body.pack_start(label(text=self.words.word(lang, "progress-close"), dim=True), False, False, 0)
        if stage in self.words.STOPPABLE:
            self._button("stop", "stop", self._stop).set_sensitive(not self.stopping)

    def _same_bar(self, before: dict) -> bool:
        """Whether only the bar has moved. The page stays then: a new button would lose the click on the old one."""
        return (self.page == "progress" and self.bar is not None
                and before.get("type") == self.message["type"] == "progress"
                and before.get("stage") == self.message.get("stage"))

    def _show_bar(self) -> None:
        total, done = int(self.message.get("total") or 0), int(self.message.get("done") or 0)
        if total > 0:
            self.bar.set_fraction(min(1.0, max(0.0, done / total)))
        elif not self.pulse:
            self.bar.pulse()
            self.pulse = GLib.timeout_add(150, self._pulse, self.bar)

    def _page_ask(self) -> None:
        self.page = "ask"
        self._status("dialog-warning-symbolic", self.words.word(self.lang, "ask-title"),
                     self.words.word(self.lang, "ask-body"))
        self._button("continue", "continue", lambda: self._answer("continue"))
        self._button("stop", "stop", lambda: self._answer("stop"))

    def _page_result(self) -> None:
        lang, message = self.lang, self.message
        code, detail = str(message.get("code", "")), str(message.get("detail", ""))
        by_itself = message.get("by_itself") is not False
        changed = message.get("changed") is True
        title, body = self.words.result(lang, code, detail, by_itself=by_itself, changed=changed)
        if message.get("ok") and code == "converted":
            self.page = "converted"
            self._status("emblem-ok-symbolic", title, body)
            missing, command = self.words.left_out(lang, message)
            if missing:
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                box.pack_start(self._centered(missing), False, False, 0)
                box.pack_start(self._centered(command, command=True), False, False, 0)
                self.body.pack_start(box, False, False, 0)
            if self.note:
                self.body.pack_start(self._centered(self.note), False, False, 0)
            self._button("restart", "restart", self._restart, suggested=True)
            self._button("restart-later", "restart-later", self._restart_later)
            if message.get("way_back"):
                self._button("save-way-back", "save-way-back", self._save_way_back, end=False)
            return
        if code == "half":
            self.page = "half"
            self._status("dialog-warning-symbolic", title, body)
            self._button("retry", "retry", self._retry, suggested=True)
            if by_itself:
                self._button("restart", "restart", self._restart)
        else:
            self.page = "failed"
            nothing_wrong = code in ("stopped", self.words.WAIT)
            self._status("dialog-information-symbolic" if nothing_wrong else "dialog-error-symbolic", title, body)
            # The engine ends after `stopped`, and no try changes a refusal.
            if code not in self.words.REFUSALS and (code != "stopped" or self.on_retry is not None):
                self._button("retry", "check" if code == "rehearsal" else "retry", self._retry, suggested=True)
            self._button("close", "close", self.quit)
        details = self.words.result_details(code, detail, lang=lang, changed=changed)
        if details:
            self._details(details, mono=not changed)

    def _page_later(self) -> None:
        self.page = "later"
        self._status("emblem-ok-symbolic", self.words.result(self.lang, "converted")[0],
                     self.words.word(self.lang, "later-restart-first"))
        self._button("restart", "restart", self._restart, suggested=True)
        self._button("close", "close", self.quit)

    def _centered(self, text: str, *, command: bool = False) -> Gtk.Label:
        # Pango breaks a line after the hyphen of `hw-probe` too, and a command has to be read as it is typed.
        markup = " ".join(f'<span allow_breaks="false">{escape(word)}</span>' for word in text.split(" "))
        widget = label(markup if command else escape(text), selectable=True, mono=command)
        widget.set_xalign(0.5)
        widget.set_justify(Gtk.Justification.CENTER)
        return widget


def _send_to(stream) -> Callable[[dict], None]:
    def send(answer: dict) -> None:
        stream.write(json.dumps(answer, ensure_ascii=False) + "\n")
        stream.flush()
    return send


def application() -> Gtk.Application:
    """With an id of its own on the session bus GTK can hold the inhibitor; without a bus the window still opens."""
    app = Gtk.Application(application_id=f"com.caramos.Convert.Window{os.getpid()}")
    try:
        if app.register(None):
            return app
    except GLib.Error as error:
        log(f"no session bus, so no inhibitor: {error.message}")
    return Gtk.Application(flags=Gio.ApplicationFlags.NON_UNIQUE)


def main(argv: list[str] | None = None, controller_class: type[Controller] = Controller) -> int:
    """The window of the engine: the pipe on stdin and stdout."""
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    # Nothing of GTK's chatter may reach the pipe.
    os.dup2(2, 1)
    app = application()
    state: dict = {}

    def activate(application: Gtk.Application) -> None:
        if "controller" in state:
            return
        controller = controller_class(env=os.environ, send=_send_to(out), app=application)
        state["controller"] = controller
        LineReader(0, controller.receive, controller.end_of_pipe)
        controller.send({"type": "ready"})

    app.connect("activate", activate)
    return app.run([sys.argv[0]])


def show(message: dict, *, on_retry: Callable[[], None] | None = None,
         controller_class: type[Controller] = Controller) -> int:
    """One page without an engine: the reminder at login."""
    app = application()
    state: dict = {}

    def activate(application: Gtk.Application) -> None:
        if "controller" in state:
            return
        controller = controller_class(env=os.environ, send=lambda _answer: None, app=application, on_retry=on_retry)
        state["controller"] = controller
        controller.handle(message)
        # Mint's welcome window opens at the login too, and later. Afterwards Xfce puts the window with the keyboard on top;
        # to raise this one again would take the keyboard from somebody who types.
        controller.window.set_keep_above(True)
        GLib.timeout_add_seconds(LOGIN_SECONDS, lambda: controller.window.set_keep_above(False))

    app.connect("activate", activate)
    return app.run([sys.argv[0]])


def tell(title: str, text: str) -> None:
    """A short message on the screen, for a second start from the menu."""
    dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.CLOSE, text=title)
    dialog.format_secondary_text(text)
    dialog.set_icon_name(ICON)
    dialog.run()
    dialog.destroy()
