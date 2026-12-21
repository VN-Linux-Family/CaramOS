"""Main window: scan, results, driver installs and help requests (HelpPages) in one stack of pages.

The pages live in CheckPane, a box: MainWindow shows it alone; CaramOS's first-login welcome (caramos_ota.welcome)
shows it as its step 1, embedded: no close button on the results, and asking for help opens this app instead.

While the computer is offline because of a missing network driver, the window watches the connection
and checks again once the user plugged in a cable or a phone. It also checks again quietly when it gets
the focus back, e.g. after Driver Manager installed a driver.
"""

from __future__ import annotations

import threading
from time import monotonic
from typing import Any, Callable

from datetime import datetime
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk

from caramos_ota.i18n import _

from .. import actions, canon_capt, export
from ..analysis import INSTALL, REBOOT, REPORT, WIFI_ON, Action, Finding, Report
from ..logs import Log, install_failure_log, system_logs
from . import canon
from .help import HelpPages
from .install import InstallView, done_page
from .results import ResultsView
from .scan import ScanView

POLL_SECONDS = 3
FOCUS_RECHECK_SECONDS = 3


def _inside_a_window(widget: Gtk.Widget) -> None:
    """A page shown inside another window (CaramOS's welcome): its header bars keep their buttons (check again, save
    the report) but not the window's own buttons or the app's title; the welcome's header has them."""

    child = widget.get_first_child()
    while child is not None:
        if isinstance(child, Adw.HeaderBar):
            child.set_show_start_title_buttons(False)
            child.set_show_end_title_buttons(False)
            child.set_title_widget(Gtk.Box())
        else:
            _inside_a_window(child)
        child = child.get_next_sibling()


class CheckPane(HelpPages, Gtk.Box):
    def __init__(self, scanner, *, embedded: bool = False,
                 on_first_analysis: Callable[[Report, Any], None] | None = None,
                 on_busy_changed: Callable[[], None] | None = None) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        self.embedded = embedded
        self.on_first_analysis = on_first_analysis
        self.on_busy_changed = on_busy_changed or (lambda: None)
        self.first_analysis_told = False
        self.scanner = scanner
        self.report: Report | None = None
        self.snapshot = None             # the hardware of the last check, for a saved report
        self.pending: Report | None = None
        self.scanning = False
        self._busy = False           # a driver install, a hardware report or a help request is running
        self.came_online = False
        self.last_scan = 0.0
        self.poll_id: int | None = None

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=220,
                               vexpand=True)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        demo = getattr(scanner, "demo", "")
        if demo:
            # Made-up hardware must never pass for a check of this computer.
            banner = Adw.Banner(title=_("Demo: made-up hardware (%s) to show the app. This is NOT a check of this "
                                        "computer.") % demo, revealed=True)
            banner.add_css_class("demo-banner")
            content.append(banner)
        content.append(self.stack)
        self.toasts = Adw.ToastOverlay(child=content, vexpand=True)
        self.append(self.toasts)
        self.network_id = Gio.NetworkMonitor.get_default().connect("network-changed", self._on_network_changed)
        self.start_scan()

    @property
    def busy(self) -> bool:
        return self._busy

    @busy.setter
    def busy(self, value: bool) -> None:
        self._busy = value
        self.on_busy_changed()

    def window(self) -> Gtk.Window | None:
        root = self.get_root()
        return root if isinstance(root, Gtk.Window) else None

    def _set_page(self, name: str, widget: Gtk.Widget) -> None:
        if self.embedded:
            _inside_a_window(widget)
        old = self.stack.get_child_by_name(name)
        if old is not None:
            self.stack.remove(old)
        self.stack.add_named(widget, name)
        self.stack.set_visible_child_name(name)

    def toast(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=text))

    # Scanning --------------------------------------------------------------------------------

    def start_scan(self) -> None:
        if self.scanning or self.busy:
            return
        self.scanning = True
        view = ScanView()
        self._set_page("scan", view)

        def work() -> None:
            snapshot = self.scanner.snapshot()
            self.snapshot = snapshot
            basic = self.scanner.analyze(snapshot, ())
            GLib.idle_add(self._first_analysis, basic, snapshot)
            GLib.idle_add(lambda: (view.reveal(basic, lambda: self._scan_finished()), False)[1])
            full = self.scanner.analyze(snapshot, self.scanner.proposals(snapshot))
            GLib.idle_add(self._proposals_ready, view, full)

        threading.Thread(target=work, daemon=True).start()

    def _first_analysis(self, report: Report, snapshot) -> bool:
        """The quick analysis (without driver proposals) is in: the welcome saves Driver Check's state then."""
        if not self.first_analysis_told and self.on_first_analysis is not None:
            self.first_analysis_told = True
            self.on_first_analysis(report, snapshot)
        return False

    def _proposals_ready(self, view: ScanView, report: Report) -> bool:
        self.pending = report
        view.drivers_found(len(report.installs))
        return False

    def _scan_finished(self) -> None:
        self.scanning = False
        self.last_scan = monotonic()
        if self.pending is not None:
            self.show_results(self.pending)

    def quiet_rescan(self) -> None:
        """Check again without the scan page; the results change only when something changed."""

        if self.scanning or self.busy:
            return
        self.scanning = True

        def work() -> None:
            snapshot = self.scanner.snapshot()
            self.snapshot = snapshot
            report = self.scanner.analyze(snapshot, self.scanner.proposals(snapshot))
            GLib.idle_add(self._quiet_done, report)

        threading.Thread(target=work, daemon=True).start()

    def _quiet_done(self, report: Report) -> bool:
        self.scanning = False
        self.last_scan = monotonic()
        if self.report is not None and report != self.report and self.stack.get_visible_child_name() == "results":
            if self.report.needs_connection and not report.needs_connection and report.connected:
                self.came_online = True
            self.show_results(report)
        return False

    def show_results(self, report: Report) -> None:
        self.report = report
        view = ResultsView(report, came_online=self.came_online, on_action=self._on_action,
                           on_install_all=self.install, on_report=lambda: self.show_help("driver"),
                           on_recheck=self.start_scan, on_close=None if self.embedded else self._close_window,
                           on_canon_network=self.add_canon_network_printer, on_save=self.save_report)
        self._set_page("results", view)
        if report.needs_connection and self.poll_id is None:
            self.poll_id = GLib.timeout_add_seconds(POLL_SECONDS, self._poll)

    def _poll(self) -> bool:
        if self.report is None or not self.report.needs_connection:
            self.poll_id = None
            return False
        if self.scanner.connected():
            self.quiet_rescan()
        return True

    def _on_network_changed(self, _monitor, _available) -> None:
        if self.report is not None and self.report.needs_connection:
            GLib.timeout_add_seconds(2, lambda: (self.quiet_rescan(), False)[1])

    def _on_active(self, *_args) -> None:
        window = self.window()
        if window is not None and window.is_active() and self.stack.get_visible_child_name() == "results" \
                and monotonic() - self.last_scan > FOCUS_RECHECK_SECONDS:
            self.quiet_rescan()

    # Saving a report -------------------------------------------------------------------------

    def save_report(self) -> None:
        """Save report: a web page (and its JSON) wherever the user chooses, such as a USB drive."""

        if self.report is None:
            return
        report, snapshot, when = self.report, self.snapshot, datetime.now()
        dialog = Gtk.FileDialog(title=_("Save the hardware report"), initial_name=export.default_name(when),
                                modal=True)
        web_pages = Gtk.FileFilter(name=_("Web page"))
        web_pages.add_suffix("html")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(web_pages)
        dialog.set_filters(filters)

        def chosen(_dialog, result) -> None:
            try:
                target = dialog.save_finish(result)
            except GLib.Error:
                return                      # closed without saving
            if target is None or not target.get_path():
                return
            try:
                page, _data = export.save(Path(target.get_path()), report, snapshot, when)
            except OSError as error:
                self.toast(_("The report could not be saved: {error}").format(error=error.strerror or error))
                return
            self.toast(_("Report saved as “{name}”.").format(name=page.name))

        dialog.save(self.window(), None, chosen)

    # Actions ---------------------------------------------------------------------------------

    def _on_action(self, action: Action, _finding: Finding | None) -> None:
        if action.kind == INSTALL:
            self.install([action])
            return
        if action.kind == REPORT:
            self.show_help("driver")
            return
        if not actions.run(action.kind):
            self.toast(_("This tool is not installed on this computer."))
            return
        if action.kind == WIFI_ON:
            GLib.timeout_add_seconds(2, lambda: (self.quiet_rescan(), False)[1])

    def install(self, installs: list[Action]) -> None:
        """Canon's printer driver is downloaded only once the user agreed to Canon's terms."""

        if self.busy or not installs:
            return
        if any(canon_capt.is_target(action.target) for action in installs) and not canon_capt.installed():
            canon.ask_terms(self.window() or self, lambda: self._install(installs))
            return
        self._install(installs)

    def add_canon_network_printer(self) -> None:
        if self.busy:
            return
        canon.ask_network_printer(self.window() or self, lambda model, address: self.install(
            [Action(INSTALL, _("Set up the Canon printer at %s") % address,
                    canon_capt.network_target(model, address))]))

    def _install(self, installs: list[Action]) -> None:
        if self.busy:
            return
        self.busy = True
        view = InstallView(installs, on_done=lambda ok, restart, error, log, space: self._install_done(
            installs, ok, restart, error, log, space, view.printers), on_cancelled=self._install_cancelled)
        self._set_page("install", view)
        view.start()

    def _install_cancelled(self) -> None:
        self.busy = False
        if self.report is not None:
            self.show_results(self.report)
        self.toast(_("Not installed: the password was not entered."))

    def _install_done(self, installs: list[Action], ok: bool, restart: bool, error: str, log: str,
                      space: list[dict[str, Any]], printers: list[str] | None = None) -> None:
        self.busy = False
        page = done_page(ok, restart, error, log, on_restart=lambda: actions.run(REBOOT),
                         on_back=self.start_scan, on_retry=lambda: self.install(installs), space=space,
                         on_help=lambda: self._install_help(installs, error, log), printers=printers)
        self._set_page("done", page)

    def _install_help(self, installs: list[Action], error: str, log: str) -> None:
        """Like the App Center's and the Update Center's failure pages: the request starts with what failed and
        carries what the helper printed."""

        targets = [action.target for action in installs]
        self.show_help("driver", _("Driver Check could not install %s.") % ", ".join(targets),
                       (install_failure_log(targets, error, log),))

    # Asking for help (HelpPages) -------------------------------------------------------------

    def show_help(self, kind: str, message: str = "", logs: tuple[Log, ...] = ()) -> None:
        if self.embedded:  # in the welcome: asking for help is the Driver Check app's, in its own window
            actions.open_app("caramos-driver-check")
            return
        if self.report is None:
            return
        self.help_message, self.help_logs = message, logs
        super().show_help(kind)
        form = self.help_form

        def work() -> None:
            # What the scans logged and this boot's warnings: a freeze or a slow scan shows there.
            try:
                found = system_logs()
            except Exception:   # noqa: BLE001 - a log that cannot be read must not keep the user from asking
                found = ()
            GLib.idle_add(attach, found)

        def attach(found) -> bool:
            if found and form is not None and self.help_form is form:
                self.help_logs = logs + found
                form.set_context("", self.help_logs)
            return False

        threading.Thread(target=work, daemon=True).start()

    def help_report(self) -> Report | None:
        return self.report

    def help_online(self) -> bool:
        return self.scanner.connected()

    def leave_help(self) -> None:
        self._back_to_results()

    def _back_to_results(self) -> None:
        if self.stack.get_child_by_name("results") is not None:
            self.stack.set_visible_child_name("results")
        else:
            self.start_scan()

    def _close_window(self) -> None:
        window = self.window()
        if window is not None:
            window.close()

    def can_close(self) -> bool:
        """False, with a note, while a driver installs or a help request is sent."""
        if self.busy:
            self.toast(_("Please wait until it finishes."))
            return False
        return True

    def cleanup(self) -> None:
        self.help_cleanup()
        if self.poll_id is not None:
            GLib.source_remove(self.poll_id)
            self.poll_id = None
        Gio.NetworkMonitor.get_default().disconnect(self.network_id)


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application, scanner) -> None:
        super().__init__(application=application, title=_("Driver Check"), default_width=1000, default_height=780)
        self.set_size_request(360, 480)
        self.pane = CheckPane(scanner)
        if getattr(scanner, "demo", ""):
            self.set_title(_("Driver Check (demo)"))
        self.set_content(self.pane)
        self.connect("close-request", self._on_close_request)
        self.connect("notify::is-active", self.pane._on_active)

    def _on_close_request(self, _window) -> bool:
        if not self.pane.can_close():
            return True
        self.pane.cleanup()
        return False
