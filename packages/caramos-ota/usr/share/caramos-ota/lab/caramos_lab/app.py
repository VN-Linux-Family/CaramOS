"""The Phòng máy window (GTK 4 + libadwaita): set up the teacher's or a student's computer and pair them.

    caramos-lab              open the window
    caramos-lab --status     print this computer's lab state as JSON
    caramos-lab --session    at login (autostart): a student's account stops locking and sleeping (awake.py)

Root work goes through pkexec to caramos-lab-helper (helper.py), which reports JSON lines; the pairing over the
LAN (pairing.py) runs as the user, in threads, with results handed back to the main loop.

The look follows DESIGN.md in the CaramOS repository, like Chuyển dữ liệu từ Windows: libadwaita's navigation pages,
boxed lists and status pages, the forest green accent and two font weights (caramos_ota.adw_style); the main action
of a page is the right-most button of the bar at the bottom; round "pill" buttons only on status pages (done, error,
nothing found); details as sentences, not joined with dots.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from caramos_ota.i18n import _, ngettext

from . import EPOPTES, STUDENT, TEACHER, VEYON
from . import awake, pairing, system

APP_ID = "net.vietnamlinuxfamily.CaramOSLab"
HELPER = "/usr/share/caramos-ota/lab/caramos-lab-helper"
LOGO = Path("/usr/share/pixmaps/caramos-logo.png")
# The six digits of the pairing code: the one thing on its page to read from across the room (DESIGN.md's two weights).
CSS = ".caramos-lab-code { font-size: 3.2em; font-weight: 600; letter-spacing: 0.12em; font-feature-settings: 'tnum'; }"


def backend_name(backend: str) -> str:
    return "Veyon" if backend == VEYON else "Epoptes"


def default_room() -> str:
    return _("Computer lab 1")


def console_name(backend: str) -> str:
    return "Veyon Master" if backend == VEYON else "Epoptes"


# Where veyon-cli keeps the room's computers (the helper adds the students there). Veyon Master reads it once, at its start.
VEYON_CONFIG = Path("/etc/xdg/Veyon Solutions/Veyon.conf")


# What the room was when this window started Veyon Master: {"pid": ..., "room": [the room's lines]}. A rewrite of
# Veyon.conf for another reason (a key, a setting) leaves the room as it was, and Veyon Master shows it all.
MASTER_ROOM = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "caramos-lab" / "master-room.json"


def room_lines(config: Path = VEYON_CONFIG) -> list[str] | None:
    """The lines of the section that holds the room's computers ([BuiltinDirectory]); None when it cannot be read."""

    try:
        text = config.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    lines, inside = [], False
    for line in text.splitlines():
        if line.startswith("["):
            inside = line.strip() == "[BuiltinDirectory]"
        elif inside and line.strip():
            lines.append(line.strip())
    return lines


def master_process(proc: Path = Path("/proc")) -> tuple[int, float] | None:
    """This user's Veyon Master that runs: its process id and when it started (seconds since 1970); None when none."""

    try:
        boot = next(float(line.split()[1]) for line in (proc / "stat").read_text().splitlines()
                    if line.startswith("btime "))
        ticks = os.sysconf("SC_CLK_TCK")
    except (OSError, StopIteration, ValueError, IndexError):
        return None
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if (entry / "comm").read_text().strip() != "veyon-master" or entry.stat().st_uid != os.getuid():
                continue
            fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            if fields[0] in "ZX":     # closed; this window started it and has not asked for its end yet
                continue
            return int(entry.name), boot + int(fields[19]) / ticks     # field 22 of proc(5): the start, after the boot
        except (OSError, IndexError, ValueError):
            continue
    return None


def master_started(proc: Path = Path("/proc")) -> float | None:
    """When this user's Veyon Master started (seconds since 1970), None when none runs."""

    found = master_process(proc)
    return found[1] if found else None


def _room_changed(pid: int, started: float, config: Path, remembered: Path) -> bool:
    """The room has another computer than when that Veyon Master started. Known when this window started it: the room
    of then is remembered. Else a change of the file after its start is all there is to go by."""

    try:
        then = json.loads(remembered.read_text(encoding="utf-8"))
        if then.get("pid") == pid and isinstance(then.get("room"), list):
            now = room_lines(config)
            return now is not None and now != then["room"]
    except (OSError, ValueError, AttributeError):
        pass
    try:
        return config.stat().st_mtime > started
    except OSError:
        return False


def _remember_room(pid: int, room: list[str] | None, remembered: Path) -> None:
    try:
        if room is None:
            remembered.unlink(missing_ok=True)
            return
        remembered.parent.mkdir(parents=True, exist_ok=True)
        remembered.write_text(json.dumps({"pid": pid, "room": room}), encoding="utf-8")
    except OSError:
        pass


def open_console(backend: str, *, config: Path = VEYON_CONFIG, proc: Path = Path("/proc"),
                 remembered: Path = MASTER_ROOM) -> str:
    """Veyon Master, or Epoptes with the epoptes group the teacher joined before their next login. A Veyon Master that
    is open already is not opened a second time (LAB-7 of batch 1): what to tell the teacher then, else ""."""

    if backend == VEYON:
        found = master_process(proc)
        if found is None:
            room = room_lines(config)    # before the start: a student who joins meanwhile is not taken for seen
            started = subprocess.Popen(["veyon-master"], start_new_session=True)
            _remember_room(started.pid, room, remembered)
            return ""
        if _room_changed(*found, config, remembered):
            return _("Veyon Master was opened before the last student's computer joined, and does not show it yet. Close "
                     "Veyon Master, then open it again here.")
        return _("Veyon Master is already open: look for it on the taskbar.")
    elif shutil.which("sg"):
        subprocess.Popen(["sg", "epoptes", "-c", "epoptes"], start_new_session=True)
    else:
        subprocess.Popen(["epoptes"], start_new_session=True)
    return ""


EPOPTES_CLIENT = "/usr/sbin/epoptes-client"


def show_in_epoptes(popen=subprocess.Popen) -> None:
    """Epoptes' client of this session, which its autostart entry starts at each login. Without it the teacher saw the
    computer without a name and a picture until the next login."""

    try:
        popen([EPOPTES_CLIENT], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              start_new_session=True)
    except OSError:
        pass    # it starts at the next login


def teacher_line(teacher: pairing.Teacher) -> str:
    """A teacher's computer found on the network, as a sentence."""

    return _("Teacher's computer {name}, at {address}, with {software}.").format(
        name=teacher.name, address=teacher.host, software=backend_name(teacher.backend))


def student_line(student: pairing.Student, added: bool) -> str:
    """A paired student's computer on the teacher's pairing page, as a sentence."""

    if added:
        return _("At {address}, in the room.").format(address=student.ip)
    return _("At {address}, being added to the room…").format(address=student.ip)


def older_room() -> str:
    """What a computer with an older CaramOS lists instead of the room: the only words of ours that it shows."""

    text = _("Update CaramOS on this computer first")
    return text if pairing.valid_room(text) else pairing.OLDER_ROOM


def older_line(addresses: list[str]) -> str:
    """On the teacher's pairing page: students' computers that asked and have an older CaramOS."""

    shown = ", ".join(addresses[:5]) + (", …" if len(addresses) > 5 else "")
    return ngettext("The computer at {addresses} has an older CaramOS. Update CaramOS on it, then pair it.",
                    "The computers at {addresses} have an older CaramOS. Update CaramOS on them, then pair them.",
                    len(addresses)).format(addresses=shown)


def refused_line(addresses: list[str]) -> str:
    """On the teacher's pairing page: students' computers that typed too many wrong codes."""

    shown = ", ".join(addresses[:5]) + (", …" if len(addresses) > 5 else "")
    return ngettext("The computer at {addresses} typed the wrong code too many times and can no longer pair. To let it "
                    "try again, go back and open this page again.",
                    "The computers at {addresses} typed the wrong code too many times and can no longer pair. To let "
                    "them try again, go back and open this page again.", len(addresses)).format(addresses=shown)


def same_named_line(teacher: pairing.Teacher, other: pairing.Teacher) -> str:
    return _("{name} at {address} and {other_name} at {other_address} have the same name or the same room. Ask your "
             "teacher which address is on their screen, close the pairing page on the other computer, then search "
             "again.").format(name=teacher.name, address=teacher.host, other_name=other.name, other_address=other.host)


def pairing_problem(reason: str) -> str:
    """Why a student's computer could not pair, under the code."""

    if reason == "code":
        return _("The code does not match. Check the code on the teacher's computer.")
    if reason == "closed":
        return _("The code was mistyped too many times, so the teacher's computer stopped pairing. Open its pairing "
                 "page again and type the new code.")
    if reason == "computer":
        return _("This computer typed the wrong code too many times. Ask your teacher to open the pairing page again, "
                 "then type the new code.")
    return _("The teacher's computer does not answer. Keep its pairing page open and try again.")


def build_window(app):
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gio, GLib, Gtk, Pango

    def label(content: str, *classes: str, xalign: float = 0.0, visible: bool = True) -> Gtk.Label:
        widget = Gtk.Label(label=content, xalign=xalign, wrap=True, visible=visible)
        widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        for name in classes:
            widget.add_css_class(name)
        return widget

    def content_box() -> Gtk.Box:
        return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=24, margin_bottom=24,
                       margin_start=24, margin_end=24)

    def section(box: Gtk.Box, title: str) -> None:
        heading = label(title, "section-title")
        heading.set_margin_top(16)
        box.append(heading)

    def intro(box: Gtk.Box, sentence: str) -> None:
        """The first page's introduction: the logo, the app's name and one sentence (DESIGN.md)."""

        row = Gtk.Box(spacing=16)
        if LOGO.exists():
            logo = Gtk.Image.new_from_file(str(LOGO))
            logo.set_pixel_size(48)
            logo.set_valign(Gtk.Align.START)
            row.append(logo)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True)
        texts.append(label(_("Computer Lab"), "page-title"))
        texts.append(label(sentence))
        row.append(texts)
        box.append(row)

    def scrolled(child: Gtk.Widget) -> Gtk.ScrolledWindow:
        return Gtk.ScrolledWindow(child=Adw.Clamp(maximum_size=640, child=child), vexpand=True,
                                  hscrollbar_policy=Gtk.PolicyType.NEVER)

    def chevron_row(title: str, subtitle: str, handler) -> Adw.ActionRow:
        row = Adw.ActionRow(title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(subtitle),
                            activatable=True)
        row.set_subtitle_lines(3)
        row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        row.connect("activated", lambda *_a: handler())
        return row

    def button(text: str, handler, primary: bool = False) -> Gtk.Button:
        widget = Gtk.Button(label=text, valign=Gtk.Align.CENTER)
        if primary:
            widget.add_css_class("suggested-action")
        widget.connect("clicked", lambda *_a: handler())
        return widget

    def status_page(icon: str | None, title: str, description: str, buttons: list[Gtk.Button],
                    child: Gtk.Widget | None = None) -> Adw.StatusPage:
        """Done, error, nothing found, waiting: centred, with round buttons (DESIGN.md)."""

        # A status page's title is plain text, its description Pango markup.
        page = Adw.StatusPage(title=title, description=GLib.markup_escape_text(description))
        if icon:
            page.set_icon_name(icon)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        if child is not None:
            box.append(child)
        if buttons:
            row = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
            for widget in buttons:
                widget.add_css_class("pill")
                row.append(widget)
            box.append(row)
        page.set_child(box)
        return page

    class Window(Adw.ApplicationWindow):
        def __init__(self) -> None:
            super().__init__(application=app, title=_("Computer Lab"), default_width=640, default_height=640)
            self.set_size_request(360, 480)
            self.toasts = Adw.ToastOverlay()
            self.nav = Adw.NavigationView()
            self.nav.connect("popped", self.on_popped)
            self.toasts.set_child(self.nav)
            self.set_content(self.toasts)
            self.server: pairing.TeacherServer | None = None
            # caramos-lab-helper add-computers: one for the life of the window, so one password (adder_start).
            self.adder: Gio.Subprocess | None = None
            self.adder_room: str | None = None
            self.adder_waiting: dict[str, pairing.Student] = {}   # registered, not in Veyon's room yet
            self.adder_refused = False
            self.pairing_view: dict | None = None                   # what the open pairing page shows (start_pairing)
            self.paired: dict[str, bytes] = {}    # those still installing when the pairing page is closed and opened again
            self.software: Gtk.Widget | None = None
            self.epoptes_gone = False
            self.connect("close-request", self.on_close)
            self.show_home()
            # apt answers after a moment, on a slow computer after some seconds: the first page does not wait for it.
            threading.Thread(target=lambda: GLib.idle_add(self.archive_read, system.epoptes_gone()), daemon=True).start()

        # ---- navigation -------------------------------------------------------------------------------------

        def page(self, title: str, content: Gtk.Widget, tag: str, bar: Gtk.Widget | None = None,
                 can_pop: bool = True) -> Adw.NavigationPage:
            view = Adw.ToolbarView(content=content)
            view.add_top_bar(Adw.HeaderBar())
            if bar is not None:
                view.add_bottom_bar(bar)
            page = Adw.NavigationPage(child=view, title=title, tag=tag)
            page.set_can_pop(can_pop)
            return page

        def push(self, page: Adw.NavigationPage) -> None:
            """Show a page; one with the same tag in the stack (a search to search again, a wait that has an answer)
            goes, with the pages above it, without an animation."""

            stack = list(self.nav.get_navigation_stack())
            tags = [item.get_tag() for item in stack]
            if page.get_tag() in tags:
                self.nav.replace(stack[:tags.index(page.get_tag())] + [page])
            else:
                self.nav.push(page)

        def on_popped(self, _nav, page: Adw.NavigationPage) -> None:
            if page.get_tag() == "pairing":
                self.stop_pairing()
            # Its tag is free at once, while it slides away: going back and on again quickly shows the new page.
            page.set_tag(None)

        def bar(self, hint: Gtk.Label, buttons: list[Gtk.Button]) -> Gtk.Widget:
            """The bar at the bottom: a hint at the left, the buttons at the right, the main one right-most."""

            box = Gtk.Box(spacing=12)
            box.add_css_class("action-bar")
            hint.set_hexpand(True)
            hint.set_valign(Gtk.Align.CENTER)
            box.append(hint)
            for widget in buttons:
                box.append(widget)
            outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            outer.append(Gtk.Separator())
            outer.append(box)
            return outer

        def open_console(self, backend: str) -> None:
            told = open_console(backend)
            if told:
                self.toast(told)

        def toast(self, message: str) -> None:
            self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(message), timeout=6))

        def archive_read(self, gone: bool) -> bool:
            """Whether the archive still has Epoptes (system.epoptes_gone). Pages that are open already follow."""

            self.epoptes_gone = gone
            if gone and self.software is not None:
                self.software.set_visible(False)
            stack = list(self.nav.get_navigation_stack())
            if gone and stack[0].get_tag() == "home" and system.read_state().get("backend") == EPOPTES:
                self.nav.replace([self.home_page(), *stack[1:]])
            return False

        def show_home(self) -> None:
            self.stop_pairing()
            self.nav.replace([self.home_page()])

        def home_page(self) -> Adw.NavigationPage:
            state = system.read_state()
            role = state.get("role")
            if role == TEACHER:
                return self.home_teacher(state)
            if role == STUDENT:
                return self.home_student(state)
            return self.home_new()

        # ---- the first page ---------------------------------------------------------------------------------

        def home_new(self) -> Adw.NavigationPage:
            box = content_box()
            intro(box, _("The teacher's computer sees every student's screen, shows its own screen to the class, "
                         "locks the screens, sends files and turns the computers off."))
            section(box, _("Which computer is this?"))
            group = Adw.PreferencesGroup()
            group.add(chevron_row(_("Teacher's computer"),
                                  _("Installs Veyon and shows a code for pairing the students' computers."),
                                  self.teacher_setup))
            group.add(chevron_row(_("Student's computer"),
                                  _("Finds the teacher's computer on the network and pairs with its code."),
                                  self.student_find))
            box.append(group)
            hint = label(_("All the computers must be on the same network: the school's cable or Wi-Fi."),
                         "dim-label")
            hint.set_margin_top(8)
            box.append(hint)
            return self.page(_("Computer Lab"), scrolled(box), "home")

        def home_teacher(self, state: dict) -> Adw.NavigationPage:
            backend = state.get("backend", VEYON)
            software = backend_name(backend)
            box = content_box()
            intro(box, _("This is the teacher's computer of “{room}”, with {software}.").format(
                room=state.get("room", ""), software=software))
            left_behind = backend == EPOPTES and self.epoptes_gone
            if left_behind:
                box.append(label(_("This version of CaramOS no longer has Epoptes, so your lab needs Veyon. Change this "
                                   "computer first, then open Computer Lab on each student's computer and choose “Pair "
                                   "again”.")))
            else:
                section(box, _("Students' computers"))
                group = Adw.PreferencesGroup()
                group.add(chevron_row(_("Pair students' computers"),
                                      _("Shows the code that adds a student's computer to the room."),
                                      lambda: self.start_pairing(state)))
                box.append(group)
            section(box, _("This computer"))
            leave = Adw.PreferencesGroup()
            leave.add(chevron_row(_("Stop being the teacher's computer"),
                                  _("{software} stops on your computer. You can set it up again later.").format(
                                      software=software),
                                  lambda: self.confirm_leave(state)))
            box.append(leave)
            if left_behind:
                change = button(_("Change to Veyon"), lambda: self.teacher_setup(state.get("room")), primary=True)
                return self.page(_("Computer Lab"), scrolled(box), "home", bar=self.bar(label(""), [change]))
            hint = label(_("{console} shows the students' screens, locks them and shows yours.").format(
                console=console_name(backend)), "dim-label")
            console = button(_("Open Veyon Master") if backend == VEYON else _("Open Epoptes"),
                             lambda: self.open_console(backend), primary=True)
            return self.page(_("Computer Lab"), scrolled(box), "home", bar=self.bar(hint, [console]))

        def home_student(self, state: dict) -> Adw.NavigationPage:
            teacher = state.get("teacher") or {}
            software = backend_name(state.get("backend", VEYON))
            box = content_box()
            intro(box, _("This is a student's computer of “{room}”, paired with the teacher's computer {name} "
                         "({host}).").format(room=state.get("room", ""), name=teacher.get("name", ""),
                                             host=teacher.get("host", "")))
            if state.get("backend") == EPOPTES and self.epoptes_gone:
                box.append(label(_("This version of CaramOS no longer has Epoptes, so your lab needs Veyon. Once the "
                                   "teacher's computer has Veyon, choose “Pair again” here.")))
            note = label(_("While it is in the lab, your computer does not lock, sleep or turn its screen off "
                           "automatically, so that the teacher always sees it."), "dim-label")
            note.set_margin_top(8)
            box.append(note)
            section(box, _("This computer"))
            group = Adw.PreferencesGroup()
            group.add(chevron_row(_("Pair again"), _("When the teacher's computer changed or was set up again."),
                                  self.student_find))
            group.add(chevron_row(_("Leave the computer lab"),
                                  _("{software} stops on your computer, and it locks and sleeps automatically as "
                                    "before.").format(software=software),
                                  lambda: self.confirm_leave(state)))
            box.append(group)
            return self.page(_("Computer Lab"), scrolled(box), "home")

        # ---- leaving ----------------------------------------------------------------------------------------

        def confirm_leave(self, state: dict) -> None:
            backend = state.get("backend", VEYON)
            software = backend_name(backend)
            if state.get("role") == TEACHER:
                heading = _("Stop being the teacher's computer?")
                body = (_("{software} stops on your computer and its key is deleted: if you set it up again, the "
                          "students' computers have to pair again.") if backend == VEYON else
                        _("{software} stops on your computer. You can set it up again later.")).format(
                    software=software)
                action = _("Stop being the teacher's computer")
            else:
                heading = _("Leave the computer lab?")
                body = _("{software} stops on your computer and it leaves “{room}”. You can pair it again "
                         "later.").format(software=software, room=state.get("room", ""))
                action = _("Leave the computer lab")
            dialog = Adw.MessageDialog(transient_for=self, heading=heading, body=body)
            dialog.add_response("cancel", _("Cancel"))
            dialog.add_response("leave", action)
            dialog.set_response_appearance("leave", Adw.ResponseAppearance.DESTRUCTIVE)
            dialog.set_default_response("cancel")
            dialog.set_close_response("cancel")
            dialog.connect("response", lambda _d, response: response == "leave" and self.run_helper(
                ["leave"], _("Leaving the computer lab"), lambda _event: self.left_lab(state)))
            dialog.present()

        def left_lab(self, state: dict) -> None:
            self.adder_stop()
            self.adder_waiting.clear()
            self.adder_refused = False
            # This account's screen lock and sleep come back as they were; other accounts get theirs at their next
            # login (caramos-lab --session).
            threading.Thread(target=awake.restore, daemon=True).start()
            software = backend_name(state.get("backend", VEYON))
            if state.get("role") == STUDENT:
                description = _("{software} no longer runs on your computer, and it locks and sleeps automatically as "
                                "before.").format(software=software)
            else:
                description = _("{software} no longer runs on your computer. You can set it up again at any "
                                "time.").format(software=software)
            status = status_page("emblem-ok-symbolic", _("Your computer left the computer lab"), description,
                                 [button(_("Done"), self.show_home, primary=True)])
            self.nav.replace([self.page(_("Computer Lab"), status, "left", can_pop=False)])

        # ---- root helper ------------------------------------------------------------------------------------

        def run_helper(self, args: list[str], title: str, on_done, stdin: bool = False) -> None:
            spinner = Gtk.Spinner(spinning=True, width_request=32, height_request=32, halign=Gtk.Align.CENTER)
            log = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                               top_margin=8, bottom_margin=8, left_margin=8, right_margin=8)
            log.add_css_class("caramos-log")
            expander = Gtk.Expander(label=_("Details"), child=Gtk.ScrolledWindow(
                child=log, min_content_height=160, hscrollbar_policy=Gtk.PolicyType.NEVER))
            details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
            details.append(spinner)
            details.append(Adw.Clamp(maximum_size=560, child=expander))
            status = status_page(None, title, _("Waiting for the password…"), [], child=details)
            progress = self.page(title, status, "progress", can_pop=False)
            self.push(progress)
            steps = {"install": _("Installing the software. It may take a few minutes."),
                     "apt-update": _("Updating the list of software…"),
                     "configure": _("Setting up…")}
            process = Gio.Subprocess.new(["pkexec", HELPER, *args],
                                         Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
            stream = Gio.DataInputStream.new(process.get_stdout_pipe())
            result: dict = {}

            def append(line: str) -> None:
                buffer = log.get_buffer()
                buffer.insert(buffer.get_end_iter(), line + "\n")

            def read(_stream, task) -> None:
                line, _length = stream.read_line_finish_utf8(task)
                if line is None:
                    process.wait_async(None, finished)
                    return
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    append(line)
                else:
                    kind = event.get("event")
                    if kind == "step":
                        status.set_description(GLib.markup_escape_text(steps.get(event.get("text"),
                                                                                 event.get("text", ""))))
                    elif kind == "log":
                        append(event.get("text", ""))
                    elif kind in ("done", "error"):
                        result.update(event)
                        if kind == "error":
                            append(event.get("text", ""))
                stream.read_line_async(GLib.PRIORITY_DEFAULT, None, read)

            def finished(proc, task) -> None:
                proc.wait_finish(task)
                exit_status = proc.get_exit_status() if proc.get_if_exited() else 1
                if result.get("event") == "done":
                    on_done(result)
                    return
                spinner.set_visible(False)
                progress.set_can_pop(True)
                back = button(_("Back"), self.nav.pop)
                back.add_css_class("pill")
                if exit_status in (126, 127):
                    status.set_icon_name("dialog-information-symbolic")
                    status.set_title(_("Cancelled"))
                    status.set_description(GLib.markup_escape_text(_("The password window was closed, so nothing "
                                                                      "was changed.")))
                    expander.set_visible(False)
                elif result.get("reason") == "epoptes-gone":
                    self.archive_read(True)
                    status.set_icon_name("dialog-information-symbolic")
                    status.set_title(_("Epoptes cannot be installed"))
                    status.set_description(GLib.markup_escape_text(_(
                        "This version of CaramOS no longer has it. Set up the teacher's computer with Veyon, then pair "
                        "the students' computers.")))
                else:
                    status.set_icon_name("dialog-error-symbolic")
                    status.set_title(_("The setup did not finish"))
                    status.set_description(GLib.markup_escape_text(_("Something went wrong. The details below say "
                                                                     "what.")))
                    expander.set_expanded(True)
                details.append(back)
                back.set_halign(Gtk.Align.CENTER)

            stream.read_line_async(GLib.PRIORITY_DEFAULT, None, read)

        # ---- teacher ----------------------------------------------------------------------------------------

        def teacher_setup(self, room_name: str | None = None) -> None:
            box = content_box()
            box.append(label(_("Teacher's computer"), "page-title"))
            box.append(label(_("The students' computers find the teacher's computer by the room's name.")))
            name = Adw.PreferencesGroup(margin_top=16)
            room = Adw.EntryRow(title=_("Room name"), text=room_name or default_room())
            name.add(room)
            box.append(name)
            wrong = label("", "error", visible=False)
            box.append(wrong)
            room.connect("changed", lambda *_a: (room.remove_css_class("error"), wrong.set_visible(False)))
            self.software = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=not self.epoptes_gone)
            section(self.software, _("Software"))
            choices = Adw.PreferencesGroup()
            veyon = Gtk.CheckButton(active=True, valign=Gtk.Align.CENTER)
            epoptes = Gtk.CheckButton(group=veyon, valign=Gtk.Align.CENTER)
            for check, title, subtitle in (
                    (veyon, "Veyon",
                     _("See and control the students' screens, show the teacher's screen, lock screens, send files, "
                       "turn computers off. Works with Veyon on Windows too. Recommended for most labs.")),
                    (epoptes, "Epoptes",
                     _("Lighter, for computers with 2 GB of memory. The students' computers connect to the "
                       "teacher's automatically."))):
                row = Adw.ActionRow(title=title, subtitle=GLib.markup_escape_text(subtitle),
                                    activatable_widget=check)
                row.set_subtitle_lines(4)
                row.add_prefix(check)
                choices.add(row)
            self.software.append(choices)
            box.append(self.software)
            hint = label(_("Setting up takes a few minutes and needs the administrator's password."), "dim-label")

            def start(*_args) -> None:
                name_text = room.get_text().strip()
                if not pairing.valid_room(name_text):
                    wrong.set_label(_("Use letters, digits, spaces or dashes for the room name (up to 40)."))
                    wrong.set_visible(True)
                    room.add_css_class("error")
                    return
                backend = EPOPTES if epoptes.get_active() and not self.epoptes_gone else VEYON
                self.run_helper(["teacher", "--backend", backend, "--room", name_text],
                                _("Setting up the teacher's computer"),
                                lambda _event: self.teacher_ready())

            room.connect("entry-activated", start)
            go = button(_("Set up as the teacher's computer"), start, primary=True)
            self.push(self.page(_("Teacher's computer"), scrolled(box), "teacher-setup", bar=self.bar(hint, [go])))

        def teacher_ready(self) -> None:
            state = system.read_state()
            self.nav.replace([self.home_page()])
            self.start_pairing(state)

        def start_pairing(self, state: dict) -> None:
            backend, room = state.get("backend", VEYON), state.get("room", default_room())
            key = system.teacher_key(backend)
            if key is None:
                self.toast(_("The teacher's key is missing: set it up again."))
                return
            box = content_box()
            box.append(label(_("Pair students' computers"), "page-title"))
            box.append(label(_("On each student's computer open Computer Lab, choose Student's computer, then "
                               "“{room}”, and type this code.").format(room=room)))
            code = label("", "caramos-lab-code")
            code.set_margin_top(8)
            box.append(code)
            older = label("", visible=False)
            box.append(older)
            refused = label("", "error", visible=False)
            box.append(refused)
            box.append(label(_("Your computer is {name}, at {address}.").format(
                name=system.hostname(), address=system.local_ip() or "?"), "dim-label"))
            section(box, _("Paired computers"))
            group = Adw.PreferencesGroup()
            box.append(group)
            empty = Adw.ActionRow(title=_("No computers yet."))
            empty.add_css_class("dim-label")
            group.add(empty)
            count = label(_("Keep this page open while the students pair."), "dim-label")
            console = button(_("Open Veyon Master") if backend == VEYON else _("Open Epoptes"),
                             lambda: self.open_console(backend), primary=True)
            done = button(_("Done"), lambda: self.nav.pop())
            self.push(self.page(_("Pair students' computers"), scrolled(box), "pairing",
                                bar=self.bar(count, [done, console])))
            rows: dict[str, Adw.ActionRow] = {}

            def show_student(student: pairing.Student, added: bool) -> None:
                if empty.get_parent() is not None:
                    group.remove(empty)
                row = rows.get(student.mac)
                if row is None:
                    row = Adw.ActionRow(title=GLib.markup_escape_text(student.name))
                    rows[student.mac] = row
                    group.add(row)
                row.set_subtitle(GLib.markup_escape_text(student_line(student, added)))
                count.set_label(ngettext("{count} computer paired.", "{count} computers paired.",
                                         len(rows)).format(count=len(rows)))

            def show_not_added(shown: bool) -> None:
                adder_problem.set_visible(shown)

            if backend == VEYON:
                adder_problem = Adw.Banner(title=_("The students' computers that paired are not in the room yet, because "
                                                   "the password was not entered."), button_label=_("Try again"),
                                           revealed=True, visible=False)
                adder_problem.connect("button-clicked", lambda *_args: self.adder_start(room, again=True))
                box.prepend(adder_problem)
                self.pairing_view = {"student": show_student, "refused": show_not_added}
                for student in self.adder_waiting.values():
                    show_student(student, False)
                if self.adder_refused:
                    show_not_added(True)
                else:
                    self.adder_start(room)

            asked_older: list[str] = []

            def show_older(address: str) -> bool:
                if address not in asked_older:
                    asked_older.append(address)
                    older.set_label(older_line(asked_older))
                    older.set_visible(True)
                return False

            def registered(student: pairing.Student) -> bool:
                show_student(student, backend != VEYON)
                if student.ip in asked_older:  # updated in the meantime
                    asked_older.remove(student.ip)
                    older.set_label(older_line(asked_older))
                    older.set_visible(bool(asked_older))
                if backend == VEYON:
                    self.adder_send(room, student)
                return False

            def problem(text: str) -> None:
                # On the page, where the teacher looks while students search: a toast goes after a few seconds.
                code.set_visible(False)
                count.set_label(text)
                count.remove_css_class("dim-label")
                count.add_css_class("error")

            refused_addresses: list[str] = []

            def show_refused(address: str) -> bool:
                refused_addresses.append(address)
                refused.set_label(refused_line(refused_addresses))
                refused.set_visible(True)
                return False

            def stopped() -> bool:
                problem(_("The code was mistyped too many times, so pairing has stopped. Go back and open this page "
                          "again for a new code."))
                return False

            try:
                self.server = pairing.TeacherServer(
                    system.hostname(), room, backend, key, lambda student: GLib.idle_add(registered, student),
                    on_older=lambda address: GLib.idle_add(show_older, address),
                    on_stopped=lambda: GLib.idle_add(stopped), older_room=older_room(), paired=self.paired,
                    on_refused=lambda address: GLib.idle_add(show_refused, address)).start()
                code.set_label(pairing.spaced(self.server.code))
            except OSError as error:
                problem(_("Pairing cannot start: {error}").format(error=error))

        def stop_pairing(self) -> None:
            """The page goes: no more students pair. The helper stays (adder_start), with what it is still adding."""
            if self.server is not None:
                self.server.stop()
                self.server = None
            self.pairing_view = None

        # ---- adding the paired students to Veyon's room --------------------------------------------------------

        def adder_start(self, room: str, again: bool = False) -> None:
            """One caramos-lab-helper add-computers for the life of the window: pkexec asks for the password once, the
            first time the pairing page opens (the helper opens the firewall's ports for it), not at each visit. Each
            visit used to start one more, and the questions piled up (lab-20, fault 3). A refused or cancelled password
            is said on the page, which offers to try again; a later visit does not ask by itself."""

            if self.adder is not None and self.adder_room == room:
                return
            if self.adder_refused and not again:
                return
            self.adder_stop()
            self.adder_refused = False
            if self.pairing_view is not None:
                self.pairing_view["refused"](False)
            try:
                adder = Gio.Subprocess.new(["pkexec", HELPER, "add-computers", "--room", room],
                                           Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE)
            except GLib.Error:
                self.adder_ended(None, room)
                return
            self.adder, self.adder_room = adder, room
            stream = Gio.DataInputStream.new(adder.get_stdout_pipe())

            def read(_stream, task) -> None:
                try:
                    line, _length = stream.read_line_finish_utf8(task)
                except GLib.Error:
                    return
                if line is None:
                    return
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    event = {}
                if event.get("event") == "added":
                    student = pairing.Student(event["name"], event["ip"], event["mac"])
                    self.adder_waiting.pop(student.mac, None)
                    if self.pairing_view is not None:
                        self.pairing_view["student"](student, True)
                stream.read_line_async(GLib.PRIORITY_DEFAULT, None, read)

            stream.read_line_async(GLib.PRIORITY_DEFAULT, None, read)
            adder.wait_async(None, lambda process, task: self.adder_ended(process, room, task))
            for student in self.adder_waiting.values():
                self.adder_write(student)

        def adder_ended(self, process: Gio.Subprocess | None, room: str, task=None) -> None:
            if process is not None:
                try:
                    process.wait_finish(task)
                except GLib.Error:
                    pass
                if process is not self.adder:
                    return     # one that adder_stop ended: its successor runs
            self.adder, self.adder_room = None, None
            # pkexec: 126 the question was cancelled, 127 the password was refused or nobody could be asked. Any end
            # with students still waiting means the same to the teacher: they are not in the room.
            exit_status = process.get_exit_status() if process is not None and process.get_if_exited() else 1
            if exit_status in (126, 127) or self.adder_waiting:
                self.adder_refused = True
                if self.pairing_view is not None:
                    self.pairing_view["refused"](True)

        def adder_send(self, room: str, student: pairing.Student) -> None:
            self.adder_waiting[student.mac] = student
            if self.adder is None or self.adder_room != room:
                self.adder_start(room)
            elif self.adder is not None:
                self.adder_write(student)

        def adder_write(self, student: pairing.Student) -> None:
            line = json.dumps(student.as_json()) + "\n"
            try:
                self.adder.get_stdin_pipe().write_bytes(GLib.Bytes.new(line.encode("utf-8")), None)
            except GLib.Error:
                pass       # it has ended: adder_ended tells the page

        def adder_stop(self) -> None:
            """Its input closes: the helper adds what it has read, then ends."""
            adder, self.adder, self.adder_room = self.adder, None, None
            if adder is not None:
                try:
                    adder.get_stdin_pipe().close(None)
                except GLib.Error:
                    pass

        def on_close(self, *_args) -> bool:
            self.stop_pairing()
            self.adder_stop()
            return False

        # ---- student ----------------------------------------------------------------------------------------

        def student_find(self) -> None:
            spinner = Gtk.Spinner(spinning=True, width_request=32, height_request=32, halign=Gtk.Align.CENTER)
            status = status_page(None, _("Looking for the teacher's computer on the network…"), "", [],
                                 child=spinner)
            searching = self.page(_("Student's computer"), status, "student-find")
            stack = list(self.nav.get_navigation_stack())
            if len(stack) > 1 and stack[-1].get_tag() not in ("home", "student-find"):
                # Pair again after a code or a result page: back to a fresh search above the first page.
                self.nav.replace([stack[0], searching])
            else:
                self.push(searching)

            def found(teachers: list[pairing.Teacher]) -> bool:
                if not teachers:
                    self.student_none()
                    return False
                box = content_box()
                box.append(label(_("Choose your room"), "page-title"))
                box.append(label(_("These teachers' computers have their pairing page open.")))
                group = Adw.PreferencesGroup(margin_top=16)
                for teacher in teachers:
                    group.add(chevron_row(teacher.room, teacher_line(teacher), lambda t=teacher: self.student_code(t, teachers)))
                box.append(group)
                hint = label(_("Not in the list? Open the pairing page on the teacher's computer."), "dim-label")
                again = button(_("Search again"), self.student_find)
                self.push(self.page(_("Student's computer"), scrolled(box), "student-find",
                                    bar=self.bar(hint, [again])))
                return False

            threading.Thread(target=lambda: GLib.idle_add(found, pairing.discover()), daemon=True).start()

        def student_none(self) -> None:
            """Nobody answered the search: search again, or type the address the teacher's pairing page shows."""

            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            hint = label(_("Or type the address that the teacher's pairing page shows, for example 192.168.1.15."),
                         xalign=0.5)
            hint.set_justify(Gtk.Justification.CENTER)
            box.append(hint)
            group = Adw.PreferencesGroup(margin_top=8)
            entry = Adw.EntryRow(title=_("Address of the teacher's computer"))
            group.add(entry)
            box.append(group)
            wrong = label("", "error", visible=False, xalign=0.5)
            wrong.set_justify(Gtk.Justification.CENTER)
            box.append(wrong)
            entry.connect("changed", lambda *_a: (entry.remove_css_class("error"), wrong.set_visible(False)))

            def problem(text: str) -> None:
                wrong.set_label(text)
                wrong.set_visible(True)
                entry.add_css_class("error")

            def answered(address: str, teachers: list[pairing.Teacher]) -> bool:
                connect.set_sensitive(True)
                if teachers:
                    self.student_code(teachers[0])
                else:
                    problem(_("The computer at {address} does not answer. Check the address, and keep the pairing "
                              "page open on the teacher's computer.").format(address=address))
                return False

            def start(*_args) -> None:
                address = entry.get_text().strip()
                if not pairing.valid_ip(address):
                    problem(_("Type an address like 192.168.1.15."))
                    return
                connect.set_sensitive(False)
                threading.Thread(target=lambda: GLib.idle_add(
                    answered, address, pairing.discover(timeout=1.5, targets=[address])), daemon=True).start()

            entry.connect("entry-activated", start)
            connect = button(_("Connect"), start)
            page = status_page("system-search-symbolic", _("No teacher's computer found"),
                               _("On the teacher's computer open Computer Lab and keep its pairing page open. All "
                                 "the computers must be on the same network."),
                               [connect, button(_("Search again"), self.student_find, primary=True)],
                               child=Adw.Clamp(maximum_size=420, child=box))
            self.push(self.page(_("Student's computer"), page, "student-find"))

        def student_cannot(self, title: str, description: str) -> None:
            status = status_page("dialog-information-symbolic", title, description,
                                 [button(_("Search again"), self.student_find, primary=True)])
            self.push(self.page(_("Student's computer"), status, "student-find"))

        def student_code(self, teacher: pairing.Teacher, teachers: list[pairing.Teacher] = []) -> None:
            if teacher.pairing < pairing.PAIRING:
                self.student_cannot(_("The teacher's computer needs an update"),
                                    _("It has an older CaramOS, which pairs in another way. Update CaramOS on the "
                                      "teacher's computer, open its pairing page again, then search again here. "
                                      "Computers that are already in the room keep working."))
                return
            if teacher.pairing > pairing.PAIRING:
                self.student_cannot(_("This computer needs an update"),
                                    _("The teacher's computer has a newer CaramOS, which pairs in another way. Update "
                                      "CaramOS on this computer, then search again."))
                return
            other = pairing.same_named(teacher, teachers)
            if other is not None:
                self.student_cannot(_("Two teachers' computers look the same"), same_named_line(teacher, other))
                return
            if teacher.backend == EPOPTES and self.epoptes_gone:
                self.student_cannot(_("This lab still uses Epoptes"),
                                    _("Your computer can only join a lab with Veyon. On the teacher's computer open "
                                      "Computer Lab, choose “Stop being the teacher's computer”, then set it up again "
                                      "with Veyon. After that, search again here."))
                return
            box = content_box()
            box.append(label(_("Pair with “{room}”").format(room=teacher.room), "page-title"))
            box.append(label(_("Type the 6-digit code shown on the teacher's computer.")))
            group = Adw.PreferencesGroup(margin_top=16)
            entry = Adw.EntryRow(title=_("Pairing code"))
            entry.set_input_purpose(Gtk.InputPurpose.DIGITS)
            group.add(entry)
            box.append(group)
            wrong = label("", "error", visible=False)
            box.append(wrong)
            entry.connect("changed", lambda *_a: (entry.remove_css_class("error"), wrong.set_visible(False)))
            hint = label(_("Setting up takes a few minutes and needs the administrator's password."), "dim-label")

            def problem(text: str) -> None:
                wrong.set_label(text)
                wrong.set_visible(True)
                entry.add_css_class("error")

            def answered(paired: pairing.Paired | None, reason: str) -> bool:
                go.set_sensitive(True)
                if paired is None:
                    problem(pairing_problem(reason))
                    return False
                handle, path = tempfile.mkstemp(prefix="caramos-lab-key-", suffix=".pem")
                with os.fdopen(handle, "wb") as stream:
                    stream.write(paired.key)
                os.chmod(path, 0o644)
                self.run_helper(["student", "--backend", teacher.backend, "--room", teacher.room,
                                 "--teacher-host", teacher.host, "--teacher-name", teacher.name, "--key", path],
                                _("Setting up the student's computer"),
                                lambda _event: (os.unlink(path), self.student_register(teacher, paired)))
                return False

            def start(*_args) -> None:
                if len(pairing.clean_code(entry.get_text())) != 6:
                    problem(_("The code has 6 digits."))
                    return
                go.set_sensitive(False)
                typed = entry.get_text()

                def work() -> None:
                    try:
                        paired = pairing.pair(teacher, typed)
                    except pairing.PairingError as error:
                        GLib.idle_add(answered, None, error.reason)
                        return
                    GLib.idle_add(answered, paired, "")

                threading.Thread(target=work, daemon=True).start()

            go = button(_("Pair"), start, primary=True)
            entry.connect("entry-activated", start)
            self.push(self.page(_("Pairing code"), scrolled(box), "student-code", bar=self.bar(hint, [go])))

        def student_register(self, teacher: pairing.Teacher, paired: pairing.Paired) -> None:
            def work() -> None:
                # Veyon sees and controls the session on screen: no screensaver, lock or sleep in its way (awake.py).
                awake.apply()
                if teacher.backend == EPOPTES:
                    show_in_epoptes()
                ip = system.local_ip(teacher.host)
                mac = system.mac_of(ip) if ip else None
                try:
                    if not (ip and mac):
                        raise pairing.PairingError("no address")
                    pairing.register(teacher, paired, pairing.Student(system.hostname(), ip, mac))
                    GLib.idle_add(done, True)
                except pairing.PairingError:
                    GLib.idle_add(done, False)

            def done(ok: bool) -> bool:
                software = backend_name(teacher.backend)
                if ok or teacher.backend == EPOPTES:
                    status = status_page("emblem-ok-symbolic", _("Your computer is in “{room}”").format(
                        room=teacher.room),
                        _("The teacher can see it now in {software}. While it is in the lab, it does not lock, sleep "
                          "or turn its screen off automatically.").format(software=software),
                        [button(_("Done"), self.show_home, primary=True)])
                else:
                    status = status_page("dialog-warning-symbolic", _("Not in the room's list yet"),
                                         _("The teacher's computer did not add it to the room's list: keep the "
                                           "pairing page open on the teacher's computer and pair again."),
                                         [button(_("Done"), self.show_home),
                                          button(_("Pair again"), self.student_find, primary=True)])
                self.nav.replace([self.home_page(), self.page(_("Student's computer"), status, "student-done",
                                                              can_pop=False)])
                return False

            threading.Thread(target=work, daemon=True).start()

    return Window()


def open_window() -> int:
    from caramos_ota import adw_style, gl_off, gtk_renderer, session_env

    session_env.remember()  # for the programs these windows start
    gtk_renderer.apply()  # cairo without a graphics card driver or with 8 GB of memory or less
    with gl_off.while_gtk_opens():   # and then no OpenGL in memory either
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gdk, GLib, Gtk

    GLib.set_prgname("caramos-lab")
    GLib.set_application_name(_("Computer Lab"))
    application = Adw.Application(application_id=APP_ID)

    def activate(app) -> None:
        window = app.get_active_window()
        if window is None:
            adw_style.apply()
            css = Gtk.CssProvider()
            css.load_from_string(CSS)
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            window = build_window(app)
        window.present()

    application.connect("activate", activate)
    return application.run([sys.argv[0]])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="caramos-lab", description=_("Computer Lab"))
    parser.add_argument("--status", action="store_true", help="print this computer's lab state as JSON")
    parser.add_argument("--session", action="store_true",
                        help="at login: keep a lab student's account from locking or sleeping, or give it back its "
                             "settings after the computer left the lab")
    args = parser.parse_args(argv)
    if args.status:
        print(json.dumps(system.read_state(), ensure_ascii=False, indent=1))
        return 0
    if args.session:
        print(awake.at_login(system.read_state().get("role")))
        return 0
    return open_window()
