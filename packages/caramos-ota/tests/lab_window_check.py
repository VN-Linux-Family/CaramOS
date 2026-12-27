"""Builds the Phòng máy window's pages (never shown) and prints what they hold as JSON, for tests/test_lab.py.

It runs in a process of its own: GTK 4 loaded into the test run would keep the GTK 3 tests (Xfce Control Center,
tray icons) from loading theirs. Not a test module itself (its name does not start with test_).
"""

from __future__ import annotations

import dataclasses
import json
import sys
import threading
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "usr/lib/python3/dist-packages"))
sys.path.insert(0, str(ROOT / "usr/share/caramos-ota/lab"))

TEACHER_STATE = {"role": "teacher", "backend": "veyon", "room": "Phòng máy 1", "user": "cogiao"}
STUDENT_STATE = {"role": "student", "backend": "veyon", "room": "Phòng máy 1",
                 "teacher": {"host": "192.168.1.2", "name": "maygv"}}


def main() -> int:
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gdk, GLib, Gtk
    except (ImportError, ValueError):
        print(json.dumps({"gtk": False}))
        return 0
    if not Gtk.init_check() or Gdk.Display.get_default() is None:
        print(json.dumps({"gtk": False}))
        return 0
    Adw.init()
    from caramos_lab import app as lab_app, awake, pairing, system

    application = Adw.Application(application_id="net.vietnamlinuxfamily.CaramOSLabTest")
    application.register(None)

    def widgets(widget, kind):
        found = [widget] if isinstance(widget, kind) else []
        child = widget.get_first_child()
        while child is not None:
            found += widgets(child, kind) if child.get_visible() else []
            child = child.get_next_sibling()
        return found

    def window(state: dict, gone: bool = False):
        """gone: apt has answered that the archive no longer has Epoptes. The window asks in a thread, which waits for a
        main loop that is not there."""
        with mock.patch.object(system, "read_state", return_value=state), mock.patch.object(threading, "Thread"):
            win = lab_app.build_window(application)
            win.archive_read(gone)
            return win

    def page_of(win):
        return win.nav.get_visible_page()

    def buttons(win):
        return [button for button in widgets(page_of(win), Gtk.Button) if button.get_label()]

    def describe(win) -> dict:
        page = page_of(win)
        return {"tag": page.get_tag(),
                "rows": [row.get_title() for row in widgets(page, Adw.ActionRow)],
                "pills": [button.get_label() for button in buttons(win) if button.has_css_class("pill")],
                "main": [button.get_label() for button in buttons(win) if button.has_css_class("suggested-action")],
                "status": [(status.get_title(), status.get_description()) for status in widgets(page, Adw.StatusPage)],
                "labels": [text.get_label() for text in widgets(page, Gtk.Label)],
                "entries": [entry.get_title() for entry in widgets(page, Adw.EntryRow)]}

    def chosen(win) -> str:
        """The software that the helper is told to set up."""
        with mock.patch.object(win, "run_helper") as run:
            next(button for button in buttons(win) if button.has_css_class("suggested-action")).emit("clicked")
        return run.call_args[0][0][2]

    result: dict = {"gtk": True}
    result["first"] = describe(window({}))
    teacher = window(TEACHER_STATE)
    result["teacher"] = describe(teacher)
    teacher.teacher_setup()
    result["teacher_setup"] = describe(teacher)
    student = window(STUDENT_STATE)
    result["student"] = describe(student)
    with mock.patch.object(system, "read_state", return_value=STUDENT_STATE):
        stacks = []
        with mock.patch.object(threading, "Thread"):
            student.student_find()                       # from the first page
            student.student_find()                       # Search again
            stacks.append([page.get_tag() for page in student.nav.get_navigation_stack()])
            student.student_code(pairing.Teacher("192.168.1.2", "maygv", "Phòng máy 1", "veyon"))
            result["student_code"] = describe(student)
            stacks.append([page.get_tag() for page in student.nav.get_navigation_stack()])
            student.student_find()                       # Pair again from a later page
            stacks.append([page.get_tag() for page in student.nav.get_navigation_stack()])
        result["search_stacks"] = stacks
        with mock.patch.object(threading, "Thread"):
            student.student_none()                       # nobody answered the search
        result["student_none"] = describe(student)
        with mock.patch.object(awake, "restore"):
            student.left_lab(STUDENT_STATE)
        result["left"] = describe(student)

    here = pairing.Teacher("192.168.1.2", "maygv", "Phòng máy 1", "veyon", page="a")
    for name, teacher, others in (("older", dataclasses.replace(here, pairing=1), []),
                                  ("newer", dataclasses.replace(here, pairing=3), []),
                                  ("two", here, [here, dataclasses.replace(here, host="192.168.1.3", page="b")])):
        new = window({})
        new.student_code(teacher, others)
        result[f"student_{name}"] = describe(new)

    class Server:
        """The pairing page's server, without a network. What it reports comes through the main loop."""
        code = "012345"

        def __init__(self, *_args, **told) -> None:
            Server.told = {**told, "registered": _args[4]}

        def start(self):
            return self

        def stop(self) -> None:
            pass

    def settle() -> None:
        while GLib.MainContext.default().iteration(False):
            pass

    page = window({**TEACHER_STATE, "backend": "epoptes"})
    with mock.patch.object(pairing, "TeacherServer", Server), mock.patch.object(system, "teacher_key", return_value=b"key"):
        page.start_pairing({**TEACHER_STATE, "backend": "epoptes"})
        for address in ("192.168.1.30", "192.168.1.31", "192.168.1.30"):
            Server.told["on_older"](address)
        Server.told["on_refused"]("192.168.1.32")
        settle()
        result["pairing"] = {"open": describe(page)["labels"]}
        # Each of the two is updated, then paired: the page no longer asks for its update.
        for key, address in (("one_updated", "192.168.1.30"), ("both_updated", "192.168.1.31")):
            Server.told["registered"](pairing.Student(f"may-{address[-2:]}", address, f"52:54:00:00:00:{address[-2:]}"))
            settle()
            result["pairing"][key] = describe(page)["labels"]
        Server.told["on_stopped"]()
        settle()
        result["pairing"]["stopped"] = describe(page)["labels"]

    words = {"en": "Update CaramOS on this computer first", "vi": ""}
    po = (ROOT / "po/caramos-ota/vi.po").read_text(encoding="utf-8")
    words["vi"] = po.split(f'msgid "{words["en"]}"\nmsgstr "', 1)[1].split('"', 1)[0]
    result["older_room"] = {lang: pairing.valid_room(text) for lang, text in words.items()}

    # Epoptes: in the archive (Ubuntu 24.04), or gone from it (26.04).
    room = pairing.Teacher("192.168.1.2", "maygv", "Phòng máy 1", "epoptes")
    for suffix, gone in (("", False), ("_gone", True)):
        for role, state in (("teacher", TEACHER_STATE), ("student", STUDENT_STATE)):
            result[f"epoptes_{role}{suffix}"] = describe(window({**state, "backend": "epoptes"}, gone))
        new = window({}, gone)
        new.student_code(room)
        result[f"found_epoptes{suffix}"] = describe(new)
    changing = window({**TEACHER_STATE, "backend": "epoptes"}, True)
    next(button for button in buttons(changing) if button.has_css_class("suggested-action")).emit("clicked")
    result["change"] = {"stack": [page.get_tag() for page in changing.nav.get_navigation_stack()],
                        "room": widgets(page_of(changing), Adw.EntryRow)[0].get_text()}
    result["chosen"] = {"there": [], "gone": []}
    for when, before, after in (("there", False, False), ("before", True, True), ("while", False, True)):
        new = window({}, before)
        new.teacher_setup()
        if when != "before":
            widgets(page_of(new), Gtk.CheckButton)[1].set_active(True)
        new.archive_read(after)
        if after:
            result[f"teacher_setup_gone_{when}"] = describe(new)
        result["chosen"]["gone" if after else "there"].append(chosen(new))
    new = window({})
    new.teacher_setup()
    result["chosen"]["there"].append(chosen(new))
    # The pairing page opened three times, as a teacher goes back and forth (lab-20, fault 3): one pkexec for the life of
    # the window. A refused password is said on the page, a later visit does not ask again by itself, "Try again" does.
    from gi.repository import Gio, GLib

    started = []

    class FakeHelper:
        def __init__(self, argv, _flags):
            self.argv, self.ended, self.written = argv, None, []
            started.append(self)

        def get_stdout_pipe(self):
            return Gio.MemoryInputStream.new()

        def get_stdin_pipe(self):
            helper = self

            class Pipe:
                def write_bytes(self, data, _cancellable):
                    helper.written.append(bytes(data.get_data()).decode("utf-8"))

                def close(self, _cancellable):
                    helper.written.append("EOF")
            return Pipe()

        def wait_async(self, _cancellable, callback):
            self.ended = callback

        def wait_finish(self, _task):
            return True

        def get_if_exited(self):
            return True

        def get_exit_status(self):
            return 126

    class FakeServer:
        code = "123456"

        def __init__(self, *args, **kwargs):
            self.on_student = args[4]

        def start(self):
            servers.append(self)
            return self

        def stop(self):
            pass

    servers: list = []

    def banner(win):
        return [item.get_title() for item in widgets(page_of(win), Adw.Banner)]

    with mock.patch.object(Gio.Subprocess, "new", FakeHelper), \
            mock.patch.object(pairing, "TeacherServer", FakeServer), \
            mock.patch.object(system, "teacher_key", return_value=b"key"), \
            mock.patch.object(GLib, "idle_add", lambda function, *args: function(*args)):
        teacher = window(TEACHER_STATE)
        for _visit in range(3):
            teacher.start_pairing(TEACHER_STATE)
            teacher.nav.pop()
        visits = len(started)
        teacher.start_pairing(TEACHER_STATE)
        servers[-1].on_student(pairing.Student("may-hs01", "192.168.1.21", "52:54:00:00:00:21"))
        sent = list(started[0].written)
        started[0].ended(started[0], None)          # pkexec: the question was cancelled
        refused = banner(teacher)
        teacher.nav.pop()
        teacher.start_pairing(TEACHER_STATE)
        after_refusal = len(started)
        refused_again = banner(teacher)
        teacher.adder_start(TEACHER_STATE["room"], again=True)
        result["adder"] = {"visits": visits, "sent": sent, "refused": refused, "after_refusal": after_refusal,
                           "refused_again": refused_again, "retried": len(started),
                           "resent": started[-1].written, "banner_after_retry": banner(teacher)}
        teacher.on_close()
        result["adder"]["closed"] = started[-1].written[-1:]
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
