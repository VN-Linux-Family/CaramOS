"""Checks for the Update Center's pages: what they say, how they are built and styled (DESIGN.md)."""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_notifier import ui
from caramos_ota_notifier.constants import BUSY, CANCELLED, DONE, FAILED, PENDING

ROOT = Path(__file__).parents[1]
DIST = ROOT / "usr/lib/python3/dist-packages"
UI = DIST / "caramos_ota_notifier/ui.py"
NOTIFIER = [UI, DIST / "caramos_ota_notifier/app.py", DIST / "caramos_ota_notifier/state.py",
            DIST / "caramos_ota_notifier/auto_update.py"]

UPDATE = {
    "release": "1.4.0",
    "current_version": "1.3.11",
    "channel": "stable",
    "severity": "normal",
    "size": "CopyQ (~3 MB) + Giao diện (dưới 1 MB) + Giao diện (dưới 1 MB)",
    "size_en": "CopyQ (~3 MB) + Look (under 1 MB) + Look (under 1 MB)",
    "packages": [
        {"name": "Bấm Super+V để xem lịch sử clipboard", "name_en": "Press Super+V for the clipboard history",
         "description": "Như Win+V trên Windows.", "description_en": "As Win+V on Windows."},
        {"name": "Các menu bo tròn góc", "name_en": "Round corners for the menus",
         "description": "Menu chuột phải bo tròn góc.", "description_en": "Right-click menus have round corners."},
    ],
}


def builder_source(name: str) -> str:
    source = UI.read_text(encoding="utf-8")
    return source.split(f"def {name}", 1)[1].split("\ndef ", 1)[0]


class UpdatePageTextTests(unittest.TestCase):
    """No compiled catalog in the source tree: the English source strings show."""

    def test_the_headline_is_the_new_version_and_the_sentence_the_installed_one(self) -> None:
        self.assertEqual(("CaramOS 1.4.0", "You are using 1.3.11."), ui.update_intro(UPDATE))
        self.assertEqual(("CaramOS 1.4.0", ""), ui.update_intro(dict(UPDATE, current_version="")))

    def test_changes_that_keep_the_version_name_the_version_they_are_for(self) -> None:
        # Timestamp migrations released without a new version number: 1.4.0 before and after.
        same = dict(UPDATE, current_version="1.4.0")
        self.assertEqual(("An update for CaramOS 1.4.0", "This update has 2 changes for the version you have."),
                         ui.update_intro(same))
        self.assertEqual("Updating CaramOS", ui.progress_title(same))
        self.assertEqual("CaramOS was updated", ui.done_title(same))
        self.assertEqual("Updating to CaramOS 1.4.0", ui.progress_title(UPDATE))
        self.assertEqual("Updated to CaramOS 1.4.0", ui.done_title(UPDATE))
        self.assertEqual("Updating CaramOS", ui.progress_title(None))

    def test_only_a_security_update_says_its_severity(self) -> None:
        self.assertFalse(ui.is_security_update(UPDATE))
        self.assertFalse(ui.is_security_update(dict(UPDATE, severity="important")))
        self.assertTrue(ui.is_security_update(dict(UPDATE, severity="security")))
        page = builder_source("build_update_page")
        self.assertIn('if is_security_update(update_info):', page)
        self.assertIn('"warning"', page)

    def test_sizes_and_the_channel_are_only_under_details(self) -> None:
        self.assertEqual([("Size", "CopyQ (~3 MB)\nLook (under 1 MB)"), ("Update channel", "stable")],
                         ui.update_details(UPDATE))
        version_only = {"channel": "stable", "size_en": "Release metadata",
                        "packages": [{"name": "CaramOS release metadata"}]}
        self.assertEqual([("Update channel", "stable")], ui.update_details(version_only))
        page = builder_source("build_update_page")
        self.assertIn("_details(Adw, details)", page)
        for removed in ("chip", "Severity", "_(\"Update channel\")", "version-box", "→"):
            self.assertNotIn(removed, page)

    def test_the_list_shows_titles_and_descriptions_without_versions_or_badges(self) -> None:
        page = builder_source("build_update_page")
        self.assertIn("for title, description in change_rows(update_info)", page)
        source = UI.read_text(encoding="utf-8")
        for removed in ('badge = "bắt buộc"', "ver_lbl.set_text", "set_tooltip_text(str(pkg", "Gtk.Paned",
                        "notes_panel", "object-select-symbolic", "eyebrow", "hero"):
            self.assertNotIn(removed, source)

    def test_result_and_empty_pages_say_what_happened_and_what_to_do(self) -> None:
        self.assertEqual(("Updated to CaramOS 1.4.0", "Some changes show after you log in again."),
                         ui.result_texts(DONE, UPDATE, can_ask_for_help=True))
        # What happened, then what to do, one sentence a line.
        self.assertEqual(("Could not update", "The update stopped because of an error.\n"
                                              "Click Ask for help to ask VNLF, with this update's log attached."),
                         ui.result_texts(FAILED, UPDATE, can_ask_for_help=True))
        self.assertNotIn("Ask for help", ui.result_texts(FAILED, UPDATE, can_ask_for_help=False)[1])
        for outcome in (CANCELLED, BUSY):
            text = ui.result_texts(outcome, UPDATE, can_ask_for_help=False)[1]
            self.assertIn("Try again", text.split("\n")[1])
        self.assertEqual("You are using the latest version, 1.4.0.\nThe computer checks for new versions every day.",
                         ui.no_update_text({"current_version": "1.4.0"}))
        self.assertEqual("You are using the latest version.\nThe computer checks for new versions every day.",
                         ui.no_update_text({"current_version": "Unknown"}))
        with mock.patch.object(ui, "trial_number", return_value="2.0.0~test2"):
            self.assertEqual("You are using the latest trial version, 2.0.0~test2.\n"
                             "The computer checks for new versions every day.",
                             ui.no_update_text({"current_version": "2.0.0"}))

    def test_the_check_page_says_how_long_it_takes_in_both_languages(self) -> None:
        """A few seconds, and a few minutes when there is something to install."""

        from unittest import mock

        said = []
        with mock.patch.object(ui, "import_gtk", return_value=(None, None, None)), \
                mock.patch.object(ui, "_button", return_value=None), \
                mock.patch.object(ui, "_status_page", side_effect=lambda *args, **_k: said.append(args[3:5])):
            ui.build_checking_page(lambda: None)
        (title, text), = said
        self.assertEqual("Checking for updates…", title)
        lines = text.split("\n")
        self.assertEqual(2, len(lines))
        self.assertIn("a few seconds", lines[1])
        self.assertIn("When there is something new to install, it takes a few minutes.", lines[1])
        catalog = (ROOT / "po/caramos-ota/vi.po").read_text(encoding="utf-8")
        entries = {re.sub(r'"\n"', "", match.group(1)): re.sub(r'"\n"', "", match.group(2))
                   for match in re.finditer(r'msgid ((?:"[^\n]*"\n)+)msgstr ((?:"[^\n]*"\n)+)', catalog)}
        vietnamese = {msgid.strip().strip('"'): msgstr.strip().strip('"') for msgid, msgstr in entries.items()}
        self.assertIn("mất vài phút", vietnamese.get(lines[1], ""))

    def test_an_update_stopped_at_the_gate_says_nothing_went_in_in_both_languages(self) -> None:
        """Automatic updates off, nothing of the update went in: "not updated yet", no "part of",
        no promise that the computer updates by itself, and the window passes it on only then."""

        from caramos_ota import auto_update as system

        catalog = (ROOT / "po/caramos-ota/vi.po").read_text(encoding="utf-8")
        entries = {re.sub(r'"\n"', "", match.group(1)): re.sub(r'"\n"', "", match.group(2))
                   for match in re.finditer(r'msgid ((?:"[^\n]*"\n)+)msgstr ((?:"[^\n]*"\n)+)', catalog)}
        vietnamese = {msgid.strip().strip('"'): msgstr.strip().strip('"') for msgid, msgstr in entries.items()}
        for reason in (system.ROLLOUT, system.ROLLOUT_UNREACHABLE):
            with self.subTest(reason=reason):
                title, text = ui.result_texts(PENDING, UPDATE, can_ask_for_help=False, reason=reason,
                                              until_a_click=True)
                self.assertEqual("Not updated yet", title)
                lines = text.split("\n")
                self.assertEqual(2, len(lines))
                self.assertTrue(lines[0].endswith("so nothing was installed."))
                self.assertIn("the Update Center will let you know", lines[1].replace("The Update", "the Update"))
                said = [vietnamese.get(line, "") for line in (title, *lines)]
                self.assertEqual("Chưa cập nhật", said[0])
                self.assertTrue(said[1].endswith("nên máy chưa cài gì cả."), said[1])
                self.assertTrue(said[2].endswith("Trung tâm cập nhật sẽ báo để bạn bấm Cập nhật."), said[2])
                for words in ("tự cập nhật", "Còn một phần", "by itself", "automatically", "Part of"):
                    self.assertNotIn(words, " ".join((title, text, *said)))
                # The switch on, or a wait of a step of the runner: the words of the wait, as before.
                self.assertEqual("Part of this update has to wait",
                                 ui.result_texts(PENDING, UPDATE, can_ask_for_help=False, reason=reason)[0])
        page = (DIST / "caramos_ota_notifier/app.py").read_text(encoding="utf-8").split("def on_upgrade_done", 1)[1]
        page = page.split("\n    def ", 1)[0]
        self.assertIn("whole_update_waits(waited) and not auto_update_ui.enabled()", page)
        self.assertIn("until_a_click=until_a_click", page)

    def test_no_technical_words_outside_details(self) -> None:
        # DESIGN.md: migration, systemd, timer, the stable channel, severity, package, PPA only under "Details".
        details_only = {"The pkexec command was not found."}
        jargon = re.compile(r"migration|systemd|timer|\bstable\b|severity|package|\bPPA\b|sudo|repair", re.I)
        for path in NOTIFIER:
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") in {"_", "ngettext"}:
                    text = node.args[0].value
                    if text not in details_only:
                        self.assertIsNone(jargon.search(text), f"{path.name}: {text!r}")


class PageStructureTests(unittest.TestCase):
    def test_every_page_keeps_its_buttons_on_screen(self) -> None:
        # Issue #77: on small screens the update button fell below the window.
        source = UI.read_text(encoding="utf-8")
        self.assertIn("window.set_size_request(380, 360)", source)
        for builder in ("build_update_page", "build_progress_page"):
            body = builder_source(builder)
            self.assertIn("return _page(Gtk, Adw", body.replace("page = _page(Gtk, Adw", "return _page(Gtk, Adw"),
                          builder)
        for builder in ("build_result_page", "build_no_update_page"):
            self.assertIn("return _status_page(Gtk, Adw", builder_source(builder), builder)
        # The action bar comes after the scrolled body, outside it; a status page has its buttons right under its
        # text, above the details, so they show at the smallest window size.
        page = builder_source("_page")
        self.assertLess(page.index("page.append(scroll)"), page.index("page.append(bar_clamp)"))
        self.assertLess(page.index("page.append(responsive)"), page.index("page.append(bar_clamp)"))
        status = builder_source("_status_page")
        self.assertLess(status.index("status.append(row)"), status.index("_log_details(Gtk, detail"))

    def test_the_window_title_is_the_name_of_the_app(self) -> None:
        window = builder_source("build_update_window")
        self.assertIn('window.set_title(_("Update Center"))', window)
        self.assertNotIn("set_subtitle", window)
        self.assertNotIn("CaramOS - ", UI.read_text(encoding="utf-8"))
        self.assertNotIn("set_title(", (DIST / "caramos_ota_notifier/app.py").read_text(encoding="utf-8"))

    def test_the_look_is_libadwaita_with_the_system_accent(self) -> None:
        # The owner's model is CaramOS Looks (caramos-looks, 2026-12-11): libadwaita's own widgets, the accent the person
        # chose, no colour or font of the Update Center's own (caramos_ota.adw_style has CaramOS's shared rules).
        source = UI.read_text(encoding="utf-8")
        for widget in ("Adw.ToolbarView(", "Adw.HeaderBar(", "Adw.PreferencesGroup(", "Adw.ActionRow(",
                       "Adw.ExpanderRow(", "Adw.Clamp("):
            self.assertIn(widget, source)
        self.assertIn("adw_style.apply()", source)
        self.assertEqual(["monospace"], re.findall(r"font-family:\s*([^;]+);", ui.CSS))   # the log and a command to type
        self.assertNotIn("#", ui.CSS)
        self.assertNotIn("rgba", ui.CSS)
        for removed in ("uc-section-mark", "stylesheet(", "Gtk.HeaderBar", "OffscreenWindow", "pack_start"):
            self.assertNotIn(removed, source)


LAYOUT_CHECK = textwrap.dedent(
    """
    import json, sys, time
    from caramos_ota_notifier import ui
    from caramos_ota_notifier.constants import BUSY, CANCELLED, DONE, FAILED, PENDING
    Gtk, Adw, GLib = ui.import_gtk()
    if not Gtk.init_check():
        print("SKIP"); sys.exit(0)
    ui.apply_theme(Gtk, Adw)
    ui.upgrade_unfinished = lambda: False   # the page "moved" as on every such computer, not as the host is
    long = "Như Win+V trên Windows: Super+V hiện những gì bạn sao chép gần đây ngay chỗ con trỏ chuột. " * 2
    info = {"release": "1.4.0", "current_version": "1.3.11", "channel": "stable", "severity": "security",
            "size": "CopyQ (~3 MB)", "packages": [{"name": "Thay đổi %d" % n, "description": long} for n in range(8)]}
    noop = lambda: None
    switch = ui.AutoUpdateSwitch(True, lambda wanted, finish: None, "metered")
    pages = {
        "update": ui.build_update_page(info, noop, noop, auto_update=switch),
        "progress": ui.build_progress_page(info)[0],
        "none": ui.build_no_update_page({"current_version": "1.4.0"}, noop, auto_update=switch),
        "notes": ui.build_no_update_page({"current_version": "1.4.0"}, noop, auto_update=switch, on_whats_new=noop),
        "whats-new": ui.build_whats_new_page("1.4.0", [("Thay đổi", long)], on_back=noop),
        "held": ui.build_no_update_page({"current_version": "1.4.0"}, noop, auto_update=switch, held="1.4.1"),
        "still-installing": ui.build_still_installing_page(noop),
        "checking": ui.build_checking_page(noop),
        "busy-check": ui.build_busy_page(noop),
        "moved": ui.build_moved_page(noop, noop),
        "invited": ui.build_no_update_page({"current_version": "1.4.0"}, noop, auto_update=switch, on_upgrade=noop),
        "upgrading": ui.build_upgrading_page(noop, noop),
        "getting-upgrade": ui.build_getting_upgrade_page(noop),
        "upgrade-failed": ui.build_upgrade_failed_page(FAILED, "", noop, noop),
        "upgrade-closed": ui.build_upgrade_failed_page(PENDING, "", noop, noop),
        "auto-updated": ui.build_auto_updated_page({"update": info, "restart": True}, noop, auto_update=switch),
        "auto-restart": ui.build_auto_updated_page({"update": info, "restart": True}, noop, auto_update=switch,
                                                   on_restart=noop),
    }
    for outcome in (DONE, FAILED, CANCELLED, BUSY):
        pages[outcome] = ui.build_result_page(outcome, "Error\\n" * 50, noop, noop if outcome == FAILED else None,
                                              noop if outcome in (CANCELLED, BUSY) else None, update_info=info)
    context = GLib.MainContext.default()
    result = {}
    for name, page in pages.items():
        window, stack = ui.build_update_window()
        stack.add_named(page, name)
        window.set_default_size(380, 360)   # the smallest window
        window.present()
        deadline = time.time() + 0.5
        while time.time() < deadline:
            while context.pending():
                context.iteration(False)
            time.sleep(0.01)
        buttons = []
        def walk(widget):
            if isinstance(widget, Gtk.Button) and widget.get_mapped():
                _found, box = widget.compute_bounds(window)
                buttons.append({"label": widget.get_label(), "x": box.get_x(), "y": box.get_y(),
                                "w": box.get_width(), "h": box.get_height(),
                                "scrolled": widget.get_ancestor(Gtk.ScrolledWindow) is not None})
            child = widget.get_first_child()
            while child is not None:
                walk(child)
                child = child.get_next_sibling()
        walk(page)
        # GTK 4 gives the content its height at its narrowest, also when that is taller than the window: then the
        # bottom of the page, with its buttons, is cut off (a wrapping hint did it in the first GTK 4 version).
        result[name] = {"width": window.get_width(), "height": window.get_height(), "buttons": buttons,
                        "content": window.get_content().get_height()}
        window.destroy()
    print(json.dumps(result))
    """
)


class SmallWindowLayoutTests(unittest.TestCase):
    """Every page in the smallest window, 380x360, under a real GTK 4. The pull request checks run this class under
    xvfb-run with CARAMOS_TEST_NEEDS_X=1 (pr-checks.yml): there a missing GTK or display is a failure, not a skip.
    The pages are measured once, in one process; each test looks at its own."""

    EXPECTED = {"update": ["Later", "Update"], "none": ["Close"], "notes": ["Close", "What's new in this version"], "whats-new": ["Back"], "auto-updated": ["Close"],
                "still-installing": ["Close"], "checking": ["Close"], "busy-check": ["Close"], "moved": ["Close", "Ask for help"],
                "invited": ["Close", "View"], "upgrading": ["Close", "Open the upgrade"],
                "getting-upgrade": ["Close"], "upgrade-failed": ["Close", "Try again"], "upgrade-closed": ["Close"],
                "held": ["Copy the command", "Close"], "auto-restart": ["Later", "Restart"], DONE: ["Close"],
                FAILED: ["Close", "Ask for help"], CANCELLED: ["Close", "Try again"], BUSY: ["Close", "Try again"],
                "progress": []}
    measured: dict | None = None

    @classmethod
    def pages(cls) -> dict:
        if cls.measured is None:
            env = dict(os.environ, PYTHONPATH=str(DIST), NO_AT_BRIDGE="1", GSK_RENDERER="cairo")
            try:
                run = subprocess.run([sys.executable, "-c", LAYOUT_CHECK], env=env, capture_output=True, text=True,
                                     timeout=60)
                cls.measured = {"code": run.returncode, "stdout": run.stdout, "stderr": run.stderr}
            except subprocess.TimeoutExpired:
                cls.measured = {"code": None, "stdout": "", "stderr": "GTK did not answer"}
        return cls.measured

    def measure(self) -> dict:
        run = self.pages()
        missing = run["code"] is None or "No module named 'gi'" in run["stderr"] or "not available" in run["stderr"] \
            or run["stdout"].strip() == "SKIP" or "cannot open display" in run["stderr"].lower() \
            or "GDK_IS_DISPLAY (display)" in run["stderr"]   # GTK 4 without a display: init_check said yes
        if missing:
            if os.environ.get("CARAMOS_TEST_NEEDS_X") == "1":
                self.fail(f"GTK 4 with a display is needed here: {run['stderr'][-500:]}")
            self.skipTest("GTK 4 with a display is not available")
        self.assertEqual(0, run["code"], run["stderr"][-2000:])
        pages = json.loads(run["stdout"].strip().splitlines()[-1])
        self.assertEqual(set(self.EXPECTED), set(pages))
        return pages

    def check(self, name: str, page: dict) -> None:
        # The page fits the smallest window: it did not grow the window, and is not cut off by it.
        self.assertLessEqual(page["width"], 380)
        self.assertLessEqual(page["height"], 360)
        self.assertLessEqual(page["content"], page["height"])
        self.assertEqual(self.EXPECTED[name], [button["label"] for button in page["buttons"]])
        for button in page["buttons"]:
            self.assertGreaterEqual(button["x"], 0)
            self.assertGreaterEqual(button["y"], 0)
            self.assertLessEqual(button["x"] + button["w"], page["width"])
            if button["label"] in ("View", "What's new in this version"):    # under Close, as the switches: the page scrolls to it
                self.assertTrue(button["scrolled"])
                continue
            self.assertLessEqual(button["y"] + button["h"], page["height"])
        if name in ("update", "auto-updated"):
            # In the fixed bar, not in the scrolled list of changes.
            self.assertFalse(any(button["scrolled"] for button in page["buttons"]))

    def test_buttons_are_fully_visible_in_the_smallest_window(self) -> None:
        for name, page in self.measure().items():
            with self.subTest(page=name):
                self.check(name, page)


WIDE_CHECK = textwrap.dedent(
    """
    import json, sys, time
    from caramos_ota_notifier import ui
    Gtk, Adw, GLib = ui.import_gtk()
    if not Gtk.init_check():
        print("SKIP"); sys.exit(0)
    ui.apply_theme(Gtk, Adw)
    long = "Như Win+V trên Windows: Super+V hiện những gì bạn sao chép gần đây ngay chỗ con trỏ chuột. " * 2
    info = {"release": "1.4.0", "current_version": "1.3.11", "channel": "stable", "size": "CopyQ (~3 MB)",
            "packages": [{"name": "Thay đổi %d" % n, "description": long} for n in range(5)]}
    switch = ui.AutoUpdateSwitch(True, lambda wanted, finish: None)
    context = GLib.MainContext.default()
    result = {}
    one = dict(info, packages=info["packages"][:1], size="")
    for width, height, update in ((1366, 720, info), (1920, 1032, info), (640, 700, info), (1366, 721, one)):
        window, stack = ui.build_update_window()
        stack.add_named(ui.build_update_page(update, lambda: None, lambda: None, auto_update=switch), "update")
        window.set_default_size(width, height)
        window.present()
        deadline = time.time() + 0.8
        while time.time() < deadline:
            while context.pending():
                context.iteration(False)
            time.sleep(0.01)
        lists, rows, switches, buttons = [], [], [], []
        def walk(widget):
            if not widget.get_mapped():
                return
            _found, box = widget.compute_bounds(window)
            where = [box.get_x(), box.get_x() + box.get_width(), box.get_y()]
            if isinstance(widget, Gtk.ListBox) and widget.has_css_class("boxed-list"):
                lists.append(where)
            if isinstance(widget, Adw.PreferencesRow) and widget.get_title().startswith("Thay"):
                rows.append(widget.get_title())
            if isinstance(widget, Gtk.Switch):
                switches.append(where)
            if isinstance(widget, Gtk.Button) and widget.get_label() in ("Later", "Update"):
                buttons.append(where)
            child = widget.get_first_child()
            while child is not None:
                walk(child)
                child = child.get_next_sibling()
        walk(window.get_content())
        result["%dx%d" % (width, height)] = {"width": window.get_width(), "lists": lists, "rows": rows,
                                             "switches": switches, "buttons": buttons}
        window.destroy()
    print(json.dumps(result))
    """
)


class LargeScreenLayoutTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "no screen here")
    def test_two_columns_on_a_large_screen(self) -> None:
        """A maximized window on 1366x768 or Full HD: the changes in two lists side by side, 1100 px in all, the bar's
        buttons where the text ends; the default window keeps one 560 px list."""

        env = dict(os.environ, PYTHONPATH=str(DIST), NO_AT_BRIDGE="1", GSK_RENDERER="cairo")
        try:
            run = subprocess.run([sys.executable, "-c", WIDE_CHECK], env=env, capture_output=True, text=True,
                                 timeout=60)
        except subprocess.TimeoutExpired:
            self.skipTest("GTK did not answer")
        if "No module named 'gi'" in run.stderr or "not available" in run.stderr \
                or run.stdout.strip() == "SKIP" or "cannot open display" in run.stderr.lower():
            self.skipTest("GTK 4 with a display is not available")
        self.assertEqual(0, run.returncode, run.stderr[-2000:])
        sizes = json.loads(run.stdout.strip().splitlines()[-1])
        for size in ("1366x720", "1920x1032"):
            with self.subTest(size=size):
                found = sizes[size]
                # Each change once, in reading order, the newest first: the first three on the left, the other two on the right.
                self.assertEqual(["Thay đổi %d" % n for n in reversed(range(5))], found["rows"])
                changes, extras = found["lists"][:2], found["lists"][2:]
                left, right = changes
                self.assertEqual(left[2], right[2])   # side by side
                self.assertLess(left[1], right[0])
                self.assertEqual(1100 - 48, right[1] - left[0])   # WIDE_WIDTH inside the 24 px margins
                self.assertEqual((found["width"] - (1100 - 48)) // 2, left[0])
                self.assertEqual(2, len(extras))   # the switch beside Details
                self.assertEqual(extras[0][2], extras[1][2])
                self.assertEqual(right[1], found["buttons"][-1][1])   # Update ends where the text ends
        narrow = sizes["640x700"]
        self.assertEqual(["Thay đổi %d" % n for n in reversed(range(5))], narrow["rows"])
        changes = narrow["lists"][0]
        self.assertEqual(560 - 48, changes[1] - changes[0])
        self.assertEqual(changes[1], narrow["buttons"][-1][1])
        self.assertGreater(narrow["switches"][0][2], changes[2])
        # One change and the switch: each in the left column, as wide as a column, not the whole page.
        alone = sizes["1366x721"]
        self.assertEqual(["Thay đổi 0"], alone["rows"])
        column = (1100 - 48 - 24) // 2
        for found in alone["lists"]:
            self.assertEqual(column, found[1] - found[0])


COPY_CHECK = textwrap.dedent(
    """
    import json, sys, time
    from caramos_ota_notifier import ui
    Gtk, Adw, GLib = ui.import_gtk()
    if not Gtk.init_check():
        print("SKIP"); sys.exit(0)
    ui.COPIED_MS = 300
    window = Gtk.Window()
    widgets = ui._waiting_actions(Gtk, "held", "dconf-cli xfce4-whiskermenu-plugin")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    for widget in widgets:
        box.append(widget)
    window.set_child(box)
    window.present()
    context = GLib.MainContext.default()
    for _ in range(50):
        while context.pending():
            context.iteration(False)
        time.sleep(0.01)
    copy = [widget for widget in widgets if isinstance(widget, Gtk.Button)][0]
    copy.emit("clicked")
    found = {}
    copy.get_clipboard().read_text_async(None, lambda clipboard, res: found.update(text=clipboard.read_text_finish(res)))
    for _ in range(200):
        while context.pending():
            context.iteration(False)
        if "text" in found:
            break
        time.sleep(0.01)
    copied = copy.get_label()
    deadline = time.monotonic() + 10
    while copy.get_label() == copied and time.monotonic() < deadline:
        while context.pending():
            context.iteration(False)
        time.sleep(0.01)
    print(json.dumps([found.get("text"), copied, copy.get_label()]))
    """
)


class CopyTheCommandTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "no screen here")
    def test_the_button_copies_the_command(self) -> None:
        env = dict(os.environ, PYTHONPATH=str(DIST), NO_AT_BRIDGE="1", GSK_RENDERER="cairo")
        try:
            run = subprocess.run([sys.executable, "-c", COPY_CHECK], env=env, capture_output=True, text=True,
                                 timeout=60)
        except subprocess.TimeoutExpired:
            self.skipTest("GTK did not answer")
        if "No module named 'gi'" in run.stderr or "not available" in run.stderr \
                or run.stdout.strip() == "SKIP" or "cannot open display" in run.stderr.lower():
            self.skipTest("GTK 4 with a display is not available")
        self.assertEqual(0, run.returncode, run.stderr[-2000:])
        # "Copied" for a moment, then the button's own words: a second copy says so too.
        self.assertEqual(["sudo apt-mark unhold dconf-cli xfce4-whiskermenu-plugin", "Copied", "Copy the command"],
                         json.loads(run.stdout.strip().splitlines()[-1]))


class GtkImportTests(unittest.TestCase):
    def test_gtk4_and_libadwaita_import_even_when_gtk3_typelibs_are_installed(self) -> None:
        code = (
            "import gi\n"
            "from caramos_ota_notifier.ui import import_gtk\n"
            "Gtk, Adw, _ = import_gtk()\n"
            "print(Gtk.get_major_version(), gi.get_required_version('Gdk'), gi.get_required_version('Adw'))\n"
        )
        env = dict(os.environ, PYTHONPATH=str(DIST))
        result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
        if "not available" in result.stderr or "No module named 'gi'" in result.stderr:
            self.skipTest("GTK 4 or libadwaita introspection is not installed")
        self.assertEqual("4 4.0 1", result.stdout.strip(), result.stderr)


class WhatsNewNotesTests(unittest.TestCase):
    """The notes of a release on "What's new": a paragraph each, the size of normal text (controller note l, 24/12)."""

    def test_every_note_is_a_paragraph_of_normal_text(self):
        # A row's subtitle drew them as one small, dense block.
        self.assertNotIn("subtitle=", builder_source("_changes") + builder_source("_change_row"))
        self.assertIn('description.split("\\n")', builder_source("_change_row"))

    def test_the_notes_as_gtk_draws_them(self):
        env = dict(os.environ, PYTHONPATH=str(DIST), NO_AT_BRIDGE="1", GSK_RENDERER="cairo")
        try:
            run = subprocess.run([sys.executable, "-c", NOTES_CHECK], env=env, capture_output=True, text=True,
                                 timeout=60)
        except subprocess.TimeoutExpired:
            self.skipTest("GTK did not answer")
        if "No module named 'gi'" in run.stderr or "not available" in run.stderr \
                or run.stdout.strip() == "SKIP" or "cannot open display" in run.stderr.lower() \
                or "GDK_IS_DISPLAY (display)" in run.stderr:   # GTK 4 without a display: init_check said yes
            self.skipTest("GTK 4 with a display is not available")
        self.assertEqual(0, run.returncode, run.stderr[-2000:])
        labels = json.loads(run.stdout.strip().splitlines()[-1])
        texts = [label["text"] for label in labels]
        start = texts.index("Cập nhật yên tâm hơn")
        self.assertEqual(["Cập nhật yên tâm hơn", "Một.", "Hai.", "Ba."], texts[start:start + 4])
        notes = [label for label in labels if label["text"] in ("Một.", "Hai.", "Ba.")]
        normal = [label for label in labels if label["text"] == "(normal)"][0]
        for note, after in zip(notes, notes[1:]):
            self.assertGreaterEqual(after["y"] - (note["y"] + note["h"]), 8)   # room between two notes
        for note in notes:
            self.assertEqual(normal["size"], note["size"])                     # the size of normal text
            self.assertFalse(note["dim"])


NOTES_CHECK = textwrap.dedent(
    """
    import json, sys, time
    from caramos_ota_notifier import ui
    Gtk, Adw, GLib = ui.import_gtk()
    if not Gtk.init_check():
        print("SKIP"); sys.exit(0)
    ui.apply_theme(Gtk, Adw)
    info = {"release": "1.7.0", "current_version": "1.6.0", "channel": "stable",
            "version_entries": [{"title": "Cập nhật yên tâm hơn", "notes": ["Một.", "", "  Hai.  ", "Ba."]}]}
    window, stack = ui.build_update_window()
    stack.add_named(ui.build_update_page(info, lambda: None, lambda: None), "update")
    window.set_default_size(1280, 800)
    window.present()
    context = GLib.MainContext.default()
    deadline = time.time() + 0.8
    while time.time() < deadline:
        while context.pending():
            context.iteration(False)
        time.sleep(0.01)
    labels = []
    def walk(widget):
        if not widget.get_mapped():
            return
        if isinstance(widget, Gtk.Label) and widget.get_label():
            _found, box = widget.compute_bounds(window)
            labels.append({"text": widget.get_label(), "y": box.get_y(), "h": box.get_height(),
                           "size": widget.get_pango_context().get_font_description().get_size(),
                           "dim": widget.has_css_class("dim-label") or widget.has_css_class("caption")})
        child = widget.get_first_child()
        while child is not None:
            walk(child)
            child = child.get_next_sibling()
    walk(window.get_content())
    labels.append({"text": "(normal)", "size": window.get_pango_context().get_font_description().get_size()})
    print(json.dumps(labels))
    """
)


if __name__ == "__main__":
    unittest.main()
