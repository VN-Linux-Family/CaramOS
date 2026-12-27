"""The window of the upgrade. It is the one of caramos-convert: the same parts, the same pipe and the same way of being
started; only the pages of the offer and of the results are others, and the words are those of pages.py.

    window             the program's own window: messages on stdin, answers on stdout (messages.py)
    window --page      one page without a program behind it, from one message on stdin: the first login of CaramOS 2

Every page can be used without a mouse. It begins at its title, which a screen reader reads aloud, and never at a button: the
window may come up while the person is typing somewhere else."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import gi

from caramos_convert import window as base
from caramos_convert.window import GLib, Gtk, escape, label, log, runs_markup

gi.require_version("Atk", "1.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Atk, Gdk  # noqa: E402

from . import messages, pages  # noqa: E402
from .view import WORK  # noqa: E402

PROGRAM = "/usr/bin/caramos-upgrade"
# How a taskbar finds the entry of this window (StartupWMClass): GTK would name it after its file, `window`.
GLib.set_prgname("caramos-upgrade")
Gdk.set_program_class("caramos-upgrade")
AGAIN = (PROGRAM, "--window")
DISARM = (PROGRAM, "--disarm")
GO_BACK = (PROGRAM, "--go-back")
WHATS_NEW = ("/usr/bin/caramos-ota-notifier", "--whats-new")
# systemd's offline update: while it points at the folder of the upgrade, the next start upgrades (arm.py of the engine).
LINK = Path("/system-update")
# After so long without a sign the page says that an old computer takes its time here.
LONG_SECONDS = 60
ICONS = {"ok": "emblem-ok-symbolic", "info": "dialog-information-symbolic", "warning": "dialog-warning-symbolic",
         "error": "dialog-error-symbolic"}


def armed() -> bool:
    """Whether the next start of this computer upgrades it. Everybody can read the link."""
    try:
        return os.readlink(LINK) == str(WORK)
    except OSError:
        return False


def has_notes() -> bool:
    """Whether the Update Center has notes of the CaramOS that runs here, and can open them: that came with 2.0's."""
    try:
        from caramos_ota.release_metadata import PRODUCT_VERSION
        from caramos_ota_notifier.state import running_version_rows
        return bool(running_version_rows(PRODUCT_VERSION))
    except Exception:  # noqa: BLE001 - the page is good without the button
        return False


class Controller(base.Controller):
    words = pages
    again = AGAIN

    def handle(self, message: dict) -> None:
        if message["type"] == "offer":
            # Also after a yes: more would go than the person has agreed to.
            self.started = False
            self._uninhibit()
        super().handle(messages.understood(message))
        if message.get("later"):   # the reminder at a login: it is armed since another day
            self.page = "later"
            self.render()

    def end_of_pipe(self) -> None:
        """The program is gone before a result: ended by somebody, or by an error. Without a word the person would wait for a
        window that never comes. Until the link is there nothing has changed, and with it the next start upgrades."""
        if self.finished or self.closed:
            super().end_of_pipe()
            return
        log("the engine has gone before a result")
        self.engine_gone = True
        self.handle({**messages.result("armed"), "later": True} if armed() else messages.result("gone"))

    # -- the pages -----------------------------------------------------------------------------------------------------
    # What stands still, since when, and the words about it (_say_when_long).
    long_for: tuple[str, float] = ("", 0.0)
    long: Gtk.Label | None = None

    def render(self) -> None:
        self.titles: list[Gtk.Label] = []
        self.long, kind = None, self.message.get("type")
        if self.long_for[0] != {"looking": "looking", "progress": self.message.get("stage")}.get(kind):
            self.long_for = ("", 0.0)
        super().render()
        for child in self.body.get_children():
            if isinstance(child, Gtk.Expander):
                child.connect("notify::expanded", lambda *_: self._fit())
        self._fit()
        self._begin_at_the_title()

    def _fit(self) -> None:
        """As high as the text is at this width. GTK asks how high it would be at another width, and then a page scrolls by a
        line, or has an empty place, although the screen has room."""
        # Without a compositor the frame of the window is within its width, and would take 10 pixels of the text.
        self.body.set_size_request(base.WIDTH, -1)
        needed = self.body.get_preferred_height_for_width(base.WIDTH)[1]
        self.actions.set_margin_top(0)
        if needed > self._max_height():   # the text goes on below: it must not touch the buttons
            self.actions.set_margin_top(base.MARGIN // 2)
        height = min(needed, self._max_height())
        self.scroll.set_propagate_natural_height(False)
        # The smaller one first: GTK wants the least height below the greatest at any time.
        self.scroll.set_min_content_height(-1)
        self.scroll.set_max_content_height(height)
        self.scroll.set_min_content_height(height)
        self.window.resize(base.WIDTH, 1)

    def _begin_at_the_title(self) -> None:
        """The keyboard goes on from here, and a screen reader begins to read here."""
        accessible = self.window.get_accessible()
        accessible.set_role(Atk.Role.DIALOG)
        for title in self.titles[:1]:
            accessible.set_description(title.get_text())
            title.set_selectable(True)
            title.get_accessible().set_role(Atk.Role.HEADING)
            css = Gtk.CssProvider()
            css.load_from_data(b"label { caret-color: transparent; }")
            title.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            title.grab_focus()
            title.select_region(0, 0)
        if self.bar is not None:
            self.bar.get_accessible().set_name(self.words.word(self.lang, "bar"))

    def _intro(self, title: str, lead: str = "") -> None:
        super()._intro(title, lead)
        self._remember_title()

    def _status(self, icon: str, title: str, body: str = "") -> None:
        super()._status(icon, title, body)
        self._remember_title()

    def _remember_title(self) -> None:
        def labels(widget: Gtk.Widget) -> list[Gtk.Label]:
            if isinstance(widget, Gtk.Label):
                return [widget]
            return [one for child in widget.get_children() for one in labels(child)] if isinstance(widget, Gtk.Container) else []

        self.titles += labels(self.body.get_children()[-1])[:1]

    def _heading(self, text: str) -> None:
        heading = label(f"<b>{escape(text)}</b>")
        heading.get_accessible().set_role(Atk.Role.HEADING)
        self.body.pack_start(heading, False, False, 0)

    # -- while nothing moves ---------------------------------------------------------------------------------------------
    def _page_looking(self) -> None:
        super()._page_looking()
        self._say_when_long("looking")

    def _page_progress(self) -> None:
        super()._page_progress()
        self.count = label(text="")
        self.body.pack_start(self.count, False, False, 0)
        self.body.reorder_child(self.count, 3)   # below the words of the stage
        self.count.set_no_show_all(True)
        self._show_count()
        if self.message.get("stage") == "rehearse":
            self._say_when_long("rehearse")

    def _show_bar(self) -> None:
        super()._show_bar()
        if self.page == "progress" and getattr(self, "count", None) is not None:
            self._show_count()

    def _show_count(self) -> None:
        text = self.words.news(self.lang, self.message)
        before = self.count.get_text()
        self.count.set_text(text)
        self.count.set_visible(bool(text))
        if self.words.count(self.lang, self.message) and self.long is not None:   # it moves again
            self.long.hide()
        if text.count("\n") != before.count("\n") or bool(text) != bool(before):
            self._fit()

    def _say_when_long(self, what: str) -> None:
        """The time counts from when this began, also when the page is drawn once more in the other language."""
        if self.long_for[0] != what:
            self.long_for = (what, time.monotonic())
        self.long = label(text=self.words.word(self.lang, f"long-{what}"), dim=True)
        self.long.set_no_show_all(True)
        self.body.pack_start(self.long, False, False, 0)
        mine, left = self.long, self.long_for[1] + LONG_SECONDS - time.monotonic()

        def show() -> bool:
            if self.long is mine and not self.closed and not (what == "rehearse" and self.words.count(self.lang, self.message)):
                mine.show()
                self._fit()
            return GLib.SOURCE_REMOVE

        if left <= 0:
            show()
        else:
            GLib.timeout_add(int(left * 1000), show)

    def _said(self, heading: str, items: list[pages.Said]) -> None:
        if items:
            self._heading(self.words.word(self.lang, heading))
            for sentence, command, details in items:
                self._problem(sentence, command, details)

    def _page_offer(self) -> None:
        self.page = "offer"
        lang, offer = self.lang, self.message
        stopping, notes = self.words.offer_problems(lang, offer)
        self._intro(self.words.word(lang, "offer-title"), self.words.word(lang, "offer-lead"))
        if offer.get("code") == "other-offer":
            self.body.pack_start(label(text=self.words.other_offer(lang, offer)), False, False, 0)
        # What stops comes first: on a small screen it is what has to be seen.
        self._said("problems", stopping)
        for line in self.words.offer_lines(lang, offer, stops=bool(stopping)):
            self.body.pack_start(label(runs_markup(line)), False, False, 0)
        self._said("notes", notes)
        if details := self.words.offer_details(lang, offer):
            self._details(details, mono=False)
        note = self.words.word(lang, "still-same-note" if stopping else "later-note")
        self.body.pack_start(label(text=note, dim=True, small=True), False, False, 0)
        if stopping:
            self._button("check", "check", self._check, suggested=True)
            self._button("close", "close", self._later)
        else:
            self._button("start", "start", self._start, suggested=True)
            self._button("later", "later", self._later)

    def _page_result(self) -> None:
        if self.page == "back" or self.message.get("code") == "ask-back" and self.page != "waiting":
            self._page_back()
            return
        if self.page == "waiting":
            self._status(ICONS["info"], self.words.word(self.lang, "waiting-title"), self.words.word(self.lang, "waiting"))
            return
        result = self.words.result(self.lang, self.message)
        self.page = str(self.message.get("code") or "internal")
        self._status(ICONS[result.icon], result.title, result.body)
        self._said("found" if self.page == "rehearsal" else "problems", result.found)
        # The first login has one short page and no headings.
        if self.page == "upgraded":
            for sentence, _, _ in result.notes:
                self.body.pack_start(label(text=sentence), False, False, 0)
        else:
            self._said("notes", result.notes)
        if result.details:
            self._details(result.details)
        self._note()
        self._actions((result.actions[0], "news", *result.actions[1:]) if self.page == "upgraded" and has_notes() else result.actions)

    def _page_later(self) -> None:
        """The person restarts later, and any start will do the upgrade: that has to be said once more."""
        self.page = "later"
        self._status(ICONS["ok"], self.words.word(self.lang, "armed-later-title"),
                     self.words.word(self.lang, "armed-later", time=self.words.how_long(self.lang, self.message)))
        self._note()
        self._actions(("restart-upgrade", "close", "disarm"))

    def _page_back(self) -> None:
        self.page = "back"
        self._status(ICONS["warning"], self.words.word(self.lang, "back-ask-title"), self.words.word(self.lang, "back-ask"))
        self._note()
        # A computer in the middle has not reached CaramOS 2, so nobody can stay there.
        self._button("back-stay", "back-later" if self._is_half() else "back-stay", self._stay)
        self._button("back-go", "back-go", self._go_back, end=False).get_style_context().add_class("destructive-action")

    def _note(self) -> None:
        """Why what the person asked for has not happened."""
        if self.note:
            self.body.pack_start(label(f"<b>{escape(self.note)}</b>"), False, False, 0)

    def _page_ask(self) -> None:
        """caramos-convert asks whether to go on without a copy. Here nobody goes on without one (decision D3)."""
        self.message = {"type": "result", "code": "snapshot-failed"}
        self.finished = True
        self._page_result()

    # -- the buttons -----------------------------------------------------------------------------------------------------
    def _button(self, name: str, key: str, *args, **how):
        """The copy of the trial run is taken down first, which can take half a minute: the button says that it was heard."""
        return super()._button(name, "stop-asked" if name == "stop" and self.stopping else key, *args, **how)

    def _stop(self) -> None:
        super()._stop()
        self.buttons["stop"].set_label(self.words.word(self.lang, "stop-asked"))

    def _on_delete(self, *args) -> bool:
        """Any start upgrades now, also one by somebody else: whoever closes the window is told so once, as with "Để lát
        nữa". The program hears nothing, and the computer stays as it is."""
        if self.page == "armed" and not self.closed:
            self._restart_later()
            return True
        return super()._on_delete(*args)

    def _actions(self, names: tuple[str, ...]) -> None:
        do = {"close": self.quit, "use": self.quit, "retry": self._retry, "check": self._retry, "restart": self._restart,
              "restart-upgrade": self._restart_and_upgrade, "restart-later": self._restart_later, "disarm": self._disarm, "back": self._ask_back, "news": self._news}
        for number, name in enumerate(names):
            # What takes something back stands on its own side.
            aside = name in ("disarm", "back") and number > 0
            self._button(name, name, do[name], suggested=number == 0 and name != "close", end=not aside)

    def _start(self) -> None:
        self.started = True
        # Whoever reads that the network costs, and starts all the same, has agreed to that.
        costs = any(str(one.get("code", "")).startswith("metered") for one in self.message.get("problems") or ())
        self.send({"answer": "start", **({"metered": True} if costs else {})})
        self._inhibit()
        self.message = {"type": "progress", "stage": "fetch", "done": 0, "total": 0}
        self.render()

    def _retry(self) -> None:
        """The program begins with a look again, and asks once more."""
        super()._retry()
        if not self.closed:
            self.started = False
            self._uninhibit()
            self.message = {"type": "looking"}
            self.render()

    def _restart_and_upgrade(self) -> None:
        """The program restarts the computer itself while it is there; it needs no password for that."""
        if self.engine_gone or self.on_retry is not None or not self.send({"answer": "restart"}):
            self._restart()

    def _disarm(self) -> None:
        """The program may still be there and wait for this, or have ended: then the command does it, in a window of its own."""
        if self.on_retry is None and not self.engine_gone and self.send({"answer": "disarm"}):
            self.finished = self.told = False
            self.page = ""
            self.message = {"type": "progress", "stage": "finish", "done": 0, "total": 0}
            self.render()
            return
        self._command(DISARM, self._disarm_ended)

    def _disarm_ended(self, _status: int) -> None:
        """The link says what the next start does, whatever the command has said."""
        if armed():
            self.note = self.words.word(self.lang, "not-disarmed")
            self.page = "later"
            self.message = {**self.message, "type": "result"}
        else:
            self.page = ""
            self.message = messages.result("disarmed")
        self.render()

    def _news(self) -> None:
        """The notes open beside this window, which stays: the way back is on it."""
        try:
            self.run(list(WHATS_NEW))
        except OSError as error:
            log(f"could not start {WHATS_NEW[0]}: {error}")

    def _ask_back(self) -> None:
        self.page = "back"
        self.render()

    def _is_half(self) -> bool:
        return self.message.get("code") in ("half", "lost-files")

    def _stay(self) -> None:
        if self.message.get("code") == "ask-back":   # there is no other page behind this one
            self.quit()
            return
        self.page = ""
        self.render()

    def _go_back(self) -> None:
        self._command(GO_BACK, self._go_back_ended)

    def _go_back_ended(self, status: int) -> None:
        """Going back restarts the computer. A command that ends otherwise has not done it: no password, or an error."""
        if status == 0:
            self.quit()
            return
        self.note = self.words.word(self.lang, "not-back-half" if self._is_half() else "not-back")
        self.page = "back"
        self.render()

    def _command(self, argv: tuple[str, ...], ended: Callable[[int], None]) -> None:
        """The command asks for an administrator's password in a window of its own, and the person may say no there, or it
        may fail. So this window stays until it has ended, and says what has become of it."""
        self.note = ""
        try:
            process = self.run(list(argv))
        except OSError as error:
            log(f"could not start {argv[0]}: {error}")
            ended(-1)
            return
        if getattr(process, "pid", None) is None:   # a runner of the tests
            return
        self.page = "waiting"
        self.render()
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, process.pid, lambda _pid, status: ended(status))


def main(argv: list[str]) -> int:
    if argv[:1] != ["--page"]:
        return base.main(argv, Controller)
    message = base.parse(sys.stdin.buffer.readline())
    if message is None:
        return 2
    return base.show(message, on_retry=lambda: subprocess.Popen(base.in_session(list(AGAIN)), start_new_session=True),
                     controller_class=Controller)
