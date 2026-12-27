"""CaramOS's welcome at a new account's first login: Driver Check, then the look, in one window; the App Center's
picker after it (spec docs/superpowers/specs/2026-12-20-first-login-welcome-design.md).

`caramos-customize --first-run` (its autostart entry, 2 s after login) comes here. The steps:

1. Your computer: Driver Check's first check (its state.json has no first_check_done), its own pages (CheckPane).
2. Look: CaramOS Looks' chooser (engine.first_run_wanted()), its own page (ChooserPage).
3. Apps: the App Center's first-run picker, in its own window, once this one closed (its own test, repeated here
   on its files, only to name the step and the last button).

A step shows only when it has something to do. Only step 2: Looks' own chooser, as before 1.6.0. Neither 1 nor 2: no
window. While the welcome is open, $XDG_RUNTIME_DIR/caramos-look-first-run holds its process id, as for the chooser:
the App Center's picker and Driver Check's autostart wait for it, so there is one window at a time.
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

DRIVER_CHECK = "/usr/share/caramos-ota/driver-check"
LOOKS = "/usr/share/caramos-ota/customize"
APP_CENTER = Path("/usr/bin/caramos-app-center")
APP_CENTER_FLAG = Path("/etc/caramos-app-center/first-run")  # from the ISO's overlay
APP_CENTER_DONE = Path(".config/caramos-app-center/first-run-done")  # the App Center's marker (its Later button writes it)
PROC_CMDLINE = Path("/proc/cmdline")
STEPS = ("machine", "look", "apps")


def steps(*, driver_due: bool, look_wanted: bool, apps_follow: bool) -> list[str]:
    """The steps of this login, in order; [] when the welcome has nothing to show."""
    if not (driver_due or look_wanted):
        return []
    return [s for s, on in zip(STEPS, (driver_due, look_wanted, apps_follow)) if on]


def apps_follow(home: Path, *, flag: Path = APP_CENTER_FLAG, binary: Path = APP_CENTER, uid: int | None = None,
                cmdline: Path = PROC_CMDLINE) -> bool:
    """Whether the App Center's picker opens after the welcome: caramos_app_center.firstrun.should_run() on the
    same files (its flag, its marker, a desktop user: uid 1000, or casper's 999 on the live USB)."""
    uid = os.getuid() if uid is None else uid
    try:
        live = "boot=casper" in cmdline.read_text(encoding="utf-8").split()
    except OSError:
        live = False
    if not binary.exists() or not flag.exists() or uid < (999 if live else 1000):
        return False
    return not (home / APP_CENTER_DONE).exists()


def mark_apps_done(home: Path | None = None) -> None:
    """The welcome's close button: no App Center picker either (the file its own Later button writes)."""
    marker = (Path.home() if home is None else home) / APP_CENTER_DONE
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()


def _driver_check():
    if DRIVER_CHECK not in sys.path:
        sys.path.insert(0, DRIVER_CHECK)
    from caramos_driver_check import state

    return state


def driver_check_due(environ: dict[str, str] | None = None) -> bool:
    """Driver Check is installed and its first check has not been made for this account."""
    if not Path(DRIVER_CHECK, "caramos_driver_check").is_dir():
        return False
    state = _driver_check()
    return not state.load(state.state_path(environ)).first_check_done


def _looks():
    if LOOKS not in sys.path:
        sys.path.insert(0, LOOKS)
    import engine

    return engine


def plan() -> list[str]:
    engine = _looks()
    return steps(driver_due=driver_check_due(), look_wanted=engine.first_run_wanted(),
                 apps_follow=apps_follow(Path.home()))


def main(argv: list[str]) -> int:
    from caramos_ota import look_chooser

    if look_chooser.before_conversion():
        return 0
    todo = plan()
    if not todo:
        return 0
    engine = _looks()
    if "machine" not in todo:  # the look only: Looks' own chooser, as before 1.6.0
        from caramos_ota import gl_off

        with gl_off.while_gtk_opens():
            from customize import App
        return App().run(argv)
    # Before GTK loads: the App Center (8 s) and Driver Check (12 s) find it even on a slow first login.
    engine.OPEN_MARK.write_text(str(os.getpid()), encoding="utf-8")
    try:
        return run_window(todo)
    finally:
        engine.OPEN_MARK.unlink(missing_ok=True)


def run_window(todo: list[str], on_ready=None) -> int:
    from caramos_ota import gl_off

    with gl_off.while_gtk_opens():
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, GLib, Gtk  # noqa: F401
    GLib.set_prgname("caramos-welcome")
    application = Adw.Application(application_id="org.caramos.Welcome")

    def activate(app) -> None:
        window = _window_class()(app, todo)
        window.present()
        if on_ready is not None:
            on_ready(window)

    application.connect("activate", activate)
    return application.run([sys.argv[0]])


def self_test() -> int:
    """For the tests: build the welcome on a headless display, press Next once the check is saved, report."""
    from gi.repository import GLib

    todo = plan()
    print("steps", " ".join(todo), flush=True)

    def ready(window) -> None:
        def step() -> bool:
            if not window.saved:
                return True
            window.next_button.emit("clicked")
            print("page", window.page_name(), flush=True)
            window.get_application().quit()
            return False

        GLib.timeout_add(200, step)

    return run_window(todo, on_ready=ready)


def _window_class():
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk

    from caramos_ota.i18n import _

    engine = _looks()
    import firstrun

    state = _driver_check()
    from caramos_driver_check.app import make_scanner
    from caramos_driver_check.ui.common import load_css
    from caramos_driver_check.ui.window import CheckPane

    css = b"""
    .welcome-step .number { min-width: 22px; min-height: 22px; border-radius: 999px; font-weight: bold;
      background: alpha(currentColor, 0.1); }
    .welcome-step.current .number { background: @accent_bg_color; color: @accent_fg_color; }
    .welcome-step.done .number { background: alpha(@accent_bg_color, 0.18); color: @accent_color; }
    .welcome-step .name { opacity: 0.65; }
    .welcome-step.current .name { opacity: 1; font-weight: bold; }
    .welcome-line { min-width: 40px; min-height: 1px; background: alpha(currentColor, 0.18); }
    """

    NAMES = {"machine": _("Your computer"), "look": _("Look"), "apps": _("Apps")}

    class WelcomeWindow(Adw.ApplicationWindow):
        def __init__(self, app, todo: list[str]) -> None:
            width, height, pic_width, pic_height = firstrun.chooser_size(firstrun.screens())
            super().__init__(application=app, title=_("Welcome to CaramOS"), default_width=width,
                             default_height=height, icon_name="caramos-customize")
            provider = Gtk.CssProvider()
            provider.load_from_data(css + firstrun.CSS)
            Gtk.StyleContext.add_provider_for_display(self.get_display(), provider,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            load_css()
            self.todo = todo
            self.pages = [s for s in todo if s != "apps"]
            self.at = 0
            self.saved = "machine" not in todo
            self.leaving = False

            self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, vexpand=True,
                                   vhomogeneous=False, hhomogeneous=False,
                                   transition_duration=220)
            self.pane = self.chooser = None
            if "machine" in self.pages:
                self.pane = CheckPane(make_scanner(), embedded=True, on_first_analysis=self._first_analysis,
                                      on_busy_changed=self._sync)
                self.stack.add_named(self.pane, "machine")
            if "look" in self.pages:
                self.chooser = firstrun.ChooserPage(on_change=self._sync, pic_size=(pic_width, pic_height))
                # With a bigger text the cards are taller than a small screen: they scroll, the buttons below stay in sight.
                self.stack.add_named(Gtk.ScrolledWindow(child=self.chooser, hscrollbar_policy=Gtk.PolicyType.NEVER), "look")

            self.marks = {}
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            content.append(self.stack)
            bottom = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_end=24, margin_bottom=20, margin_top=8)
            self.back_button = Gtk.Button(label=_("Back"))
            self.back_button.connect("clicked", self._back)
            self.later_button = Gtk.Button(label=_("Later"))
            self.later_button.connect("clicked", self._later)
            self.next_button = Gtk.Button(css_classes=["suggested-action"], width_request=96)
            self.next_button.connect("clicked", self._next)
            bottom.append(self.back_button)
            bottom.append(self.later_button)
            bottom.append(self.next_button)
            view = Adw.ToolbarView(content=content)
            top = Adw.HeaderBar(css_classes=["flat"])
            # The steps in the title's place: one row less for the pages under it.
            top.set_title_widget(self._indicator() if len(todo) > 1 else Gtk.Box())
            view.add_top_bar(top)
            view.add_bottom_bar(bottom)
            self.set_content(view)
            self.set_default_widget(self.next_button)
            self.connect("close-request", self._on_close_request)
            if self.pane is not None:
                self.connect("notify::is-active", self.pane._on_active)
            self._show_page()

        def _indicator(self) -> Gtk.Widget:
            row = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, css_classes=["welcome-steps"],
                          can_target=False)
            for i, name in enumerate(self.todo):
                if i:
                    row.append(Gtk.Box(css_classes=["welcome-line"], valign=Gtk.Align.CENTER))
                step = Gtk.Box(spacing=8, css_classes=["welcome-step"])
                number = Gtk.Stack(css_classes=["number"], valign=Gtk.Align.CENTER)
                number.add_named(Gtk.Label(label=str(i + 1)), "number")
                number.add_named(Gtk.Image(icon_name="object-select-symbolic", pixel_size=12), "done")
                step.append(number)
                step.append(Gtk.Label(label=NAMES[name], css_classes=["name"]))
                step.number = number
                row.append(step)
                self.marks[name] = step
            return row

        def page_name(self) -> str:
            return self.pages[self.at]

        def _show_page(self) -> None:
            name = self.page_name()
            self.stack.set_visible_child_name(name)
            for i, step_name in enumerate(self.todo):
                step = self.marks.get(step_name)
                if step is None:
                    continue
                current = step_name == name
                done = i < self.todo.index(name)
                (step.add_css_class if current else step.remove_css_class)("current")
                (step.add_css_class if done else step.remove_css_class)("done")
                step.number.set_visible_child_name("done" if done else "number")
            if name == "look":
                self.chooser.start()
            self._sync()

        def _last(self) -> bool:
            return self.at == len(self.pages) - 1

        def _sync(self) -> None:
            if not hasattr(self, "next_button"):
                return
            name = self.page_name()
            # The page of a look that waits for a yes speaks of these two buttons, by the names in CaramOS Looks.
            offer = name == "look" and self.chooser.offer
            self.next_button.set_label(firstrun.tr("Xong") if offer else
                                       _("Next") if not self._last() or "apps" in self.todo else _("Finish"))
            self.later_button.set_visible(offer)
            self.later_button.set_sensitive(not self.chooser.closing if offer else False)
            if name == "machine":
                ok = self.saved and not self.pane.busy
            else:
                ok = not self.chooser.closing
            self.next_button.set_sensitive(ok and not self.leaving)
            self.back_button.set_visible(self.at > 0)
            self.back_button.set_sensitive(self.at > 0 and self.chooser is not None and not self.chooser.busy)

        def _first_analysis(self, report, snapshot) -> None:
            """Driver Check's quick analysis is in: saved as its autostart would, which then stays quiet."""
            try:
                state.record(report, snapshot)
            except OSError:
                pass
            self.saved = True
            self._sync()

        def _back(self, _button) -> None:
            if self.at > 0 and not (self.chooser and self.chooser.busy):
                self.at -= 1
                self._show_page()

        def _next(self, _button) -> None:
            if not self.next_button.get_sensitive():
                return
            if not self._last():
                self.at += 1
                self._show_page()
            elif self.page_name() == "look":
                self.chooser.accept()
                self.chooser.finish(lambda: self._leave(by_next=True))
                self._sync()
            else:
                self._leave(by_next=True)

        def _later(self, _button) -> None:
            """The look on the screen stays; whatever comes after the look still comes."""
            self._leave(by_next=True)

        def _on_close_request(self, _window) -> bool:
            if self.leaving:
                return False
            if self.pane is not None and not self.pane.can_close():
                return True
            if self.chooser is not None and self.chooser.busy:
                self.chooser.finish(lambda: self._save_then(lambda: self._leave(by_next=False)))
                return True
            self._save_then(lambda: self._leave(by_next=False))
            return True

        def _save_then(self, done) -> None:
            """Driver Check's state is saved before the window goes, so its autostart does not open its own window
            right after: the quick check runs first when it is not in yet."""
            if self.saved:
                done()
                return
            self.leaving = True
            self._sync()
            scanner = self.pane.scanner

            def work() -> None:
                try:
                    snapshot = scanner.snapshot()
                    state.record(scanner.analyze(snapshot, ()), snapshot)
                except Exception:  # noqa: BLE001 - leaving must never hang on a check
                    pass
                GLib.idle_add(lambda: (done(), False)[1])

            threading.Thread(target=work, daemon=True).start()

        def _leave(self, *, by_next: bool) -> None:
            """The welcome is over: the Looks marks go; the close button also ends the App Center's picker."""
            if not by_next:
                try:
                    mark_apps_done()
                except OSError:
                    pass
            if self.chooser is not None:
                self.chooser.forget()
            engine.OPEN_MARK.unlink(missing_ok=True)
            if self.pane is not None:
                self.pane.cleanup()
            self.leaving = True
            self.destroy()

    return WelcomeWindow
