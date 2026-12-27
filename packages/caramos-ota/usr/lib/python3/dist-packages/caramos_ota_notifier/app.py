"""Desktop notifier orchestration for CaramOS OTA."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from typing import Any

from caramos_ota.i18n import _

from caramos_ota import auto_update as system_auto_update
from caramos_ota import ppa_source, session_restart
from caramos_ota.release import moved_by_mint, waits_for_the_upgrade

from . import auto_update as auto_update_ui
from . import one_window, problem, reboot_notice, way_back
from .constants import (
    APT_BUSY,
    APT_LOCKED,
    BUSY,
    CANCELLED,
    NO_AGENT,
    NO_AGENT_MARKERS,
    OPENED,
    CHECK_HELPER,
    CHECK_TIMEOUT_SECONDS,
    CHECKED,
    DISK_FULL,
    DONE,
    DOUBLE_CLICK_SECONDS,
    FAILED,
    OFFLINE,
    OTA_BUSY,
    OTA_COMMAND,
    PENDING,
    PKEXEC_COMMAND,
    PKEXEC_REFUSED,
    UPDATE_PENDING,
    UPGRADE_TIMEOUT_SECONDS,
)
from .state import read_available_update, read_no_update_status, resolve_available_update_now, running_version_rows, version_text
from .ui import (
    AutoUpdateSwitch,
    build_auto_updated_page,
    build_busy_page,
    build_check_failed_page,
    build_checking_page,
    build_getting_upgrade_page,
    build_moved_page,
    build_no_update_page,
    build_progress_page,
    build_result_page,
    build_source_off_page,
    build_still_installing_page,
    build_update_page,
    build_update_window,
    build_upgrade_failed_page,
    build_upgrading_page,
    build_whats_new_page,
    import_gtk,
    moved_texts,
    needs_help,
    source_text,
    waiting_text,
)

LOG_VIEW_LINES = 2000   # the progress view keeps the end of the output; the result page gets all of it
LOG_FLUSH_MS = 100      # queued output lines reach the progress view in one batch at most this often
NOTIFIER = "/usr/bin/caramos-ota-notifier"
AFTER_CHECK = "--after-check"
INSTALL_LOOK_SECONDS = 5   # between two looks at whether the check has begun to install
BUSY_SECONDS = 5        # between two looks at whether another update has ended
ANSWERS = frozenset({"no-update", "info", "check-failed"})   # the pages that say what a check found
OLD_ANSWER_SECONDS = 3600


def now() -> float:
    """Seconds since the computer started, those asleep among them (time.monotonic leaves them out)."""

    return time.clock_gettime(time.CLOCK_BOOTTIME)


# The check could not reach the CaramOS PPA: caramos-ota's own message (from 1.5.1), or what apt-get says.
UNREACHABLE = (
    "could not reach the caramos update server",
    "temporary failure resolving",
    "could not resolve",
    "could not connect to",
    "network is unreachable",
    "connection timed out",
    "no route to host",
)

# The check found no room to write: caramos-ota's own message (caramos_ota.apt.say_drive_full), or Python's when it had to
# end. Not every "No space left on device": the output has that of the packages' scripts too, and for a full /boot
# (update-initramfs) emptying the Trash does nothing. The last one is what Python's tempfile says then, as errno 2.
DRIVE_FULL = ("the drive is full", "[errno 28]", "no usable temporary directory found")
# A failing disk that Linux made read-only gives those last words too, but emptying the Trash is no help there.
READ_ONLY = ("read-only file system", "[errno 30]")


def has_display() -> bool:
    """Return True when a graphical display is available."""

    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def stage_for_line(line: str) -> str:
    """Map updater output to a progress stage in plain words."""

    text = line.lower()
    if "waiting for another program" in text:
        # caramos_ota.apt waits up to 2 minutes for APT's lock (ticket H-1272).
        return _("Waiting for another program that is installing software…")
    if "updating package index" in text or "apt-get update" in text:
        return _("Downloading the list of software…")
    if "repository:" in text:
        return _("Checking the update source…")
    if "migration path" in text:
        return _("Preparing the changes…")
    if "run:" in text or "starting migration" in text:
        return _("Applying the changes…")
    if "updated version metadata" in text or "set caramos system version" in text:
        return _("Saving the new version number…")
    if "update complete" in text or "finished migration" in text:
        return _("Finishing…")
    if "error" in text or "failed" in text:
        return _("The update ran into an error.")
    return _("Updating…")


def no_agent_or(outcome: str, output: str) -> str:
    """NO_AGENT when pkexec says it had no way to ask for the password (no polkit agent in the session), else outcome."""

    text = (output or "").lower()
    return NO_AGENT if any(marker in text for marker in NO_AGENT_MARKERS) else outcome


def upgrade_outcome(return_code: int, output: str = "") -> str:
    """DONE, CANCELLED (no password given), BUSY (another update holds the OTA lock), APT_BUSY (another program
    holds APT's lock), PENDING (part of the update has to wait) or FAILED.

    Up to 1.3.9 a closed password window and an update already running elsewhere showed "Update failed" and
    offered to send the log to VNLF, though nothing went wrong.
    """

    if return_code == 0:
        return DONE
    if return_code in PKEXEC_REFUSED:
        return no_agent_or(CANCELLED, output)
    if return_code == OTA_BUSY:
        return BUSY
    if return_code == APT_LOCKED:
        return APT_BUSY
    if return_code == UPDATE_PENDING:
        return PENDING
    return FAILED


def run_upgrade_stream(on_line) -> tuple[str, str]:
    """Run the OTA upgrade via pkexec and stream output lines to the UI: (upgrade_outcome, output)."""

    output: list[str] = []
    process: subprocess.Popen[str] | None = None
    try:
        # --knows-pending: UPDATE_PENDING has a page here; without it the engine ends with 0 (caramos_ota.cli).
        process = subprocess.Popen(
            [PKEXEC_COMMAND, OTA_COMMAND, "--upgrade", "--yes", "--knows-pending"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        assert process.stdout is not None

        def kill_process() -> None:
            if process and process.poll() is None:
                process.kill()

        timer = threading.Timer(UPGRADE_TIMEOUT_SECONDS, kill_process)
        timer.start()
        try:
            for raw_line in process.stdout:
                line = raw_line.rstrip("\n")
                output.append(line)
                on_line(line)
            return_code = process.wait(timeout=5)
        finally:
            timer.cancel()
        detail = "\n".join(output).strip()
        if return_code < 0:
            return FAILED, _("The update timed out (10 minutes).")
        return upgrade_outcome(return_code, detail), detail
    except subprocess.TimeoutExpired:
        if process and process.poll() is None:
            process.kill()
        return FAILED, _("The update timed out (10 minutes).")
    except FileNotFoundError:
        return FAILED, _("The pkexec command was not found.")
    except Exception as exc:
        return FAILED, str(exc)


def check_outcome(return_code: int, output: str) -> str:
    """CHECKED, CANCELLED (pkexec refused), BUSY (another update holds the OTA lock), APT_BUSY (another program
    holds APT's lock: up to 1.5.4.10 that was an error, ticket H-1272), DISK_FULL, OFFLINE (the CaramOS update server
    could not be reached) or FAILED."""

    if return_code in (0, UPDATE_PENDING):
        # A step that waits is no problem of the check: the update page shows what is there to install.
        return CHECKED
    if return_code in PKEXEC_REFUSED:
        return no_agent_or(CANCELLED, output)
    if return_code == OTA_BUSY:
        return BUSY
    if return_code == APT_LOCKED:
        return APT_BUSY
    text = output.lower()
    # caramos-ota's own line measured the free room: a read-only file system somewhere else in the output does not
    # hide it (rev-last-1703, S4 8). Python's words alone can come from a failing disk.
    if DRIVE_FULL[0] in text or (any(marker in text for marker in DRIVE_FULL)
                                 and not any(marker in text for marker in READ_ONLY)):
        return DISK_FULL
    if any(marker in text for marker in UNREACHABLE):
        return OFFLINE
    return FAILED


def run_check(on_slow=lambda: None) -> tuple[str, str]:
    """Run the daily check now, through pkexec without a password: (check_outcome, output).

    on_slow() is called once, when the check installs or takes longer than CHECK_TIMEOUT_SECONDS. Its output comes only
    at its end (CHECK_HELPER), but the first thing it installs of a release is caramos-ota, whose version anybody can
    ask. The check is waited for all the same: it runs as root, so this window could not stop it, and stopping it
    halfway could leave a package half installed.
    """

    before = engine_version()
    try:
        process = subprocess.Popen([PKEXEC_COMMAND, CHECK_HELPER], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, errors="replace")
        output, told, end = None, False, now() + CHECK_TIMEOUT_SECONDS
        while output is None:
            try:
                output, _unused = process.communicate(timeout=None if told else INSTALL_LOOK_SECONDS)
            except subprocess.TimeoutExpired:
                if now() >= end or engine_version() != before:
                    told = True
                    on_slow()
    except FileNotFoundError:
        return FAILED, _("The pkexec command was not found.")
    except Exception as exc:
        return FAILED, str(exc)
    output = (output or "").strip()
    return check_outcome(process.returncode, output), output


def check_first() -> bool:
    """Whether the Update Center, opened by hand, checks for new versions before it says anything: not on a live USB
    or a frozen system drive, where an update cannot stay."""

    try:
        return not (system_auto_update.live_session() or system_auto_update.overlay_root())
    except Exception:
        return True


# How the Update Center restarts the computer: caramos_ota/session_restart.py (Driver Check restarts the same way).
from caramos_ota.session_restart import (  # noqa: E402
    RESTART_COMMANDS, SESSION_MANAGER, ask_session_manager, restart_command,
)


def restart_computer(popen=subprocess.Popen, ask=ask_session_manager) -> bool:
    """Start restarting the computer without waiting; False when that could not start."""

    return session_restart.restart_computer(popen, ask, find=lambda: restart_command())


def engine_version() -> str:
    """The installed caramos-ota, which a check may have just updated."""

    try:
        result = subprocess.run(["dpkg-query", "-W", "-f=${Version}", "caramos-ota"], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30, check=False)
    except Exception:
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


class UpdateWindowController:
    """Drive every OTA state inside one top-level GTK window.

    auto_result: the result of the last automatic update (caramos_ota.auto_update), shown instead: what it installed,
    or the failure page with Ask for help. moved: Linux Mint's own tool moved this computer to Mint 27; the window says
    that and nothing else. upgrading: caramos-upgrade is taking it to CaramOS 2; the window says that and nothing else.
    """

    def __init__(self, Gtk, GLib, update_info: dict[str, Any] | None, no_update_status: dict[str, str] | None,
                 auto_result: dict[str, Any] | None = None, check: bool = False, moved: bool = False,
                 upgrading: bool = False, whats_new: bool = False):
        self.Gtk = Gtk
        self.GLib = GLib
        self.update_info = update_info
        self.window, self.stack = build_update_window()
        self.loop = GLib.MainLoop()
        self.upgrade_running = False
        self.checking = False
        self.answered_at = 0.0
        self.progress_bar = None
        self.stage_label = None
        self.log_view = None
        self.pulse_source_id: int | None = None
        self.thread: threading.Thread | None = None
        # Lines from the updater thread wait here until the GTK thread shows them, see queue_log_line.
        self._log_lock = threading.Lock()
        self._log_queue: list[str] = []
        self._log_flush_queued = False
        self._log_end_queued = False

        self.window.connect("close-request", self._on_close_request)

        if moved:
            self._show_page("moved", build_moved_page(self.close, self.help_after_mint if problem.help_available() else None))
        elif upgrading:
            self._show_page("upgrading", build_upgrading_page(self.close, self.open_upgrade_window))
        elif whats_new:
            self.show_whats_new(no_update_status, alone=True)
        elif auto_result is not None:
            self._show_auto_result(auto_result)
        elif update_info is None and check:
            # Opened by hand with nothing waiting: ask the CaramOS PPA before saying CaramOS is up to date.
            self.start_check()
        elif update_info is None:
            self._show_no_update(no_update_status)
        else:
            self._show_update(update_info)

    def _show_page(self, name: str, page, *, show: bool = True) -> None:
        """Show a page, in place of an older one of the same name (after Try again). show: False when it only takes the
        place of the older one, under the page that the person reads.

        In 1.5.1 (GTK 3) the Update Center that opened at login with an update waiting showed its progress page
        ("Updating to CaramOS …", "Getting ready…") with no button, and the update never started: GTK 3's stack ignored
        showing a page not shown yet. GTK 4's shows the page it is told, shown or not.
        """

        old = self.stack.get_child_by_name(name)
        if old is not None:
            self.stack.remove(old)
        self.stack.add_named(page, name)
        if show:
            self.stack.set_visible_child_name(name)
        if name in ANSWERS:
            self.answered_at = now()

    def _show_no_update(self, status: dict[str, str] | None) -> None:
        held = auto_update_ui.held_release()
        self._show_page("no-update", build_no_update_page(status, self.close, auto_update=self.auto_update_switch(),
                                                          held=held, **self._way_back(), **self._whats_new(status)))
        if not held:
            threading.Thread(target=lambda: self._ask_for_offer(status), daemon=True).start()

    def _whats_new(self, status: dict[str, str] | None) -> dict[str, Any]:
        """The button to the notes of the version that runs, where it has some."""

        if not running_version_rows(version_text((status or {}).get("current_version"))):
            return {}
        return {"on_whats_new": lambda: self.show_whats_new(status)}

    def show_whats_new(self, status: dict[str, str] | None, alone: bool = False) -> None:
        """The notes of the version that runs. alone: opened by another program (--whats-new), so Close and not Back."""

        version = version_text((status or {}).get("current_version"))
        way_out = {"on_close": self.close} if alone else {"on_back": self.leave_whats_new}
        self._show_page("whats-new", build_whats_new_page(version, running_version_rows(version), **way_out))

    def leave_whats_new(self) -> None:
        self.stack.set_visible_child_name("no-update")
        self.look_again()   # who read for an hour gets a new answer

    def _way_back(self) -> dict[str, tuple]:
        back = way_back.words()
        return {"way_back": (*back, self.open_way_back)} if back else {}

    def open_way_back(self) -> None:
        """To the question of caramos-upgrade; this window goes, as the computer restarts after a yes."""

        if way_back.open_window():
            self.close()

    def _ask_for_offer(self, status: dict[str, str] | None) -> None:
        """Is this computer invited to CaramOS 2? Asked anew each time the page shows, away from GTK's thread."""

        try:
            from . import upgrade_offer

            who = upgrade_offer.invited()
        except Exception:   # noqa: BLE001 - the page stays as it is
            return
        if who:
            self.GLib.idle_add(self.on_offer, status, who)

    def on_offer(self, status: dict[str, str] | None, who: str) -> bool:
        shown = self.stack.get_visible_child_name()
        if shown in ("no-update", "whats-new"):   # who reads the notes finds the invitation when they come back
            self._show_page("no-update", build_no_update_page(
                status, self.close, auto_update=self.auto_update_switch(), on_upgrade=self.open_upgrade, lab=who == "lab",
                **self._way_back(), **self._whats_new(status)), show=shown == "no-update")
        return False

    def open_upgrade(self) -> None:
        """View on the invitation: bring caramos-upgrade, then open its window."""

        self._show_page("getting-upgrade", build_getting_upgrade_page(self.close))
        self.thread = threading.Thread(target=self._get_upgrade, daemon=True)
        self.thread.start()

    def _get_upgrade(self) -> None:
        from . import upgrade_offer

        self.GLib.idle_add(self.on_upgrade_there, *upgrade_offer.get())

    def on_upgrade_there(self, outcome: str, output: str) -> bool:
        if outcome == OPENED:
            self.close()
        elif outcome == DONE:
            self.open_upgrade_window()
        else:
            self._show_page("upgrade-failed", build_upgrade_failed_page(outcome, output, self.close, self.open_upgrade))
        return False

    def open_upgrade_window(self) -> None:
        """To the window of caramos-upgrade; this one goes."""

        from . import upgrade_offer

        if upgrade_offer.open_window():
            self.close()
        else:
            self._show_page("upgrade-failed", build_upgrade_failed_page(FAILED, "", self.close, self.open_upgrade))

    def help_after_mint(self) -> None:
        """Ask for help on a computer that Mint's own tool moved."""

        title, sentence = moved_texts()
        problem.ask_for_help(sentence, None, checking=True, message=title)

    def _show_update(self, update_info: dict[str, Any]) -> None:
        self.update_info = update_info
        note, note_detail = auto_update_ui.waiting(update_info)
        info_page = build_update_page(update_info, self.start_upgrade, self.close,
                                      auto_update=self.auto_update_switch(note, note_detail))
        # The update page first, then the progress page that Update switches to (see _show_page).
        self._show_page("info", info_page)
        progress_page, self.progress_bar, self.stage_label, self.log_view = build_progress_page(update_info)
        self.log_view.get_vadjustment().connect("changed", self._log_resized)
        old = self.stack.get_child_by_name("progress")
        if old is not None:
            self.stack.remove(old)
        self.stack.add_named(progress_page, "progress")

    def start_check(self) -> None:
        """Check for new versions (again after Try again): the daily check, now, through pkexec without a password.

        Up to 1.5.0 the window only read the updater already installed. Where the daily check kept failing (a
        software source that no longer worked, a firewall), it said CaramOS was up to date for weeks: CaramOS 1.3.3
        computers were still told so when 1.5.0 was out.
        """

        if self.checking:
            return
        self.checking = True
        self._show_page("checking", build_checking_page(self.close))
        self.thread = threading.Thread(target=self._do_check, daemon=True)
        self.thread.start()

    def look_again(self) -> None:
        """The Update Center was opened from the menu, or raised, while this window was open: an answer from hours or days ago is
        asked for anew, as a new window would (check_first). A page that waits for the person or shows work going on
        stays."""

        if self.stack.get_visible_child_name() in ANSWERS and now() - self.answered_at >= OLD_ANSWER_SECONDS and \
                check_first():
            self.start_check()

    def _do_check(self) -> None:
        before = engine_version()
        if system_auto_update.apt_busy():
            # The daily system update, or an installation: the check waits until it is over, which can take minutes.
            self.GLib.idle_add(self.on_check_busy)
        outcome, output = run_check(lambda: self.GLib.idle_add(self.on_check_slow))
        if outcome == BUSY:
            self.GLib.idle_add(self.on_check_busy)
        while outcome == BUSY:
            # This window was opened again, or a second person has one: the other check goes on as root. The lock is
            # looked at from here, as each try through pkexec would leave its lines in the logs.
            time.sleep(BUSY_SECONDS)
            if not system_auto_update.ota_busy():
                outcome, output = run_check(lambda: self.GLib.idle_add(self.on_check_slow))
        self.GLib.idle_add(self.on_check_done, outcome, output, engine_version() != before)

    def on_check_slow(self) -> bool:
        """The check takes long: say what the computer is doing. on_check_done() replaces the page when it ends."""

        if self.checking:
            self._show_page("still-installing", build_still_installing_page(self.close))
        return False

    def on_check_busy(self) -> bool:
        """Another check or update is at work: say so. on_check_done() replaces the page once it has ended."""

        if self.checking:
            self._show_page("busy", build_busy_page(self.close))
        return False

    def on_check_done(self, outcome: str, output: str, engine_updated: bool = False) -> bool:
        """Show what the check found: the update, CaramOS up to date, or why it could not check."""

        self.checking = False
        if outcome == CHECKED:
            if engine_updated:
                self.restart_after_check()
            update_info, status = resolve_available_update_now()
            if update_info is None and auto_update_ui.source_is_off():
                self._show_source_off()
            elif update_info is None:
                self._show_no_update(status)
            else:
                self._show_update(update_info)
            return False
        if outcome == FAILED and auto_update_ui.source_is_off():
            self._show_source_off()
            return False
        on_help = None
        if outcome in (FAILED, OFFLINE) and problem.help_available():
            on_help = lambda: problem.ask_for_help(output, None, checking=True)   # noqa: E731
        self._show_page("check-failed", build_check_failed_page(outcome, output, self.close, on_help, self.start_check, **self._way_back()))
        return False

    def _show_source_off(self) -> None:
        """The CaramOS update source is switched off or gone, and nothing is offered: nothing new can be found, which is
        not "up to date" (up to 1.7.0 the window said that)."""

        self._show_page("source-off", build_source_off_page(self.close, self.enable_source_and_check, self.help_with_source()))

    def enable_source_and_check(self, finish) -> None:
        """The button of that page. The source is on: look for updates at once, in place of a page that says there was no
        check. The daily check that the helper started is waited for, as any other one (_do_check)."""

        def done(outcome: str) -> None:
            if outcome in (ppa_source.CHECKING, ppa_source.LATER):
                self.start_check()
            else:
                finish(outcome)

        self.enable_source(done)

    def restart_after_check(self) -> None:
        """The check installed a newer updater: open the Update Center again with that updater's code, which knows
        its own changes. Returns only if that did not work."""

        try:
            sys.stdout.flush()
            sys.stderr.flush()
            os.execv(NOTIFIER, [NOTIFIER, AFTER_CHECK])
        except OSError:
            pass

    def auto_update_switch(self, note: str = "", note_detail: str = "") -> AutoUpdateSwitch:
        return AutoUpdateSwitch(
            enabled=auto_update_ui.enabled(),
            on_toggle=self.toggle_auto_update,
            note=note,
            system_enabled=auto_update_ui.system_enabled(),
            on_system_toggle=self.toggle_system_update,
            system_waits=auto_update_ui.system_waits(),
            note_detail=note_detail,
            on_help=self.help_with_wait(note, note_detail),
            on_enable_source=self.enable_source,
            on_source_help=self.help_with_source(),
        )

    def enable_source(self, finish) -> None:
        """The person clicked Turn the CaramOS update source on: pkexec asks for an administrator's password in a
        thread of its own, then finish(outcome) in the main loop (auto_update_ui.enable_source)."""

        def work() -> None:
            self.GLib.idle_add(finish, auto_update_ui.enable_source())

        threading.Thread(target=work, daemon=True).start()

    def help_with_source(self):
        """Ask for help when the update source could not be turned on; None where help is not available. The request
        carries what the person read, and the OTA log, which has the helper's reason."""

        if not problem.help_available():
            return None
        text = "\n".join((f"The update waits: {system_auto_update.PPA_DISABLED}",
                          source_text(FAILED, can_ask_for_help=True)))
        return lambda: problem.ask_for_help(text, self.update_info)

    def help_with_wait(self, reason: str, detail: str):
        """Ask for help about an update that waits, where its words say to (/boot full or read-only); else None. The
        request carries the reason and the sentence the person read, besides the end of the OTA log; the detail stays
        on the computer (plan 4b)."""

        if not needs_help(reason, detail) or not problem.help_available():
            return None
        text = "\n".join((f"The update waits: {reason}", waiting_text(reason, detail)))
        return lambda: problem.ask_for_help(text, self.update_info)

    def toggle_auto_update(self, wanted: bool, finish) -> None:
        """The person flipped Automatic updates: pkexec asks for an administrator's password in a thread of its own,
        then the switch goes where the setting is."""

        def work() -> None:
            self.GLib.idle_add(finish, auto_update_ui.change(wanted))

        threading.Thread(target=work, daemon=True).start()

    def toggle_system_update(self, wanted: bool, finish) -> None:
        """The person flipped Install system fixes automatically: pkexec asks in a thread of its own, as above."""

        def work() -> None:
            self.GLib.idle_add(finish, auto_update_ui.change_system(wanted))

        threading.Thread(target=work, daemon=True).start()

    def _show_auto_result(self, result: dict[str, Any]) -> None:
        if result.get("outcome") == auto_update_ui.auto_update.FAILED:
            # The page a failed update shows in the Update Center, with this run's output under Details.
            self.update_info = result.get("update") or None
            detail = auto_update_ui.failure_detail(result)
            on_help = None
            if problem.help_available():
                on_help = lambda: problem.ask_for_help(detail, self.update_info)   # noqa: E731
            page = build_result_page(FAILED, detail, self.close, on_help, None, update_info=self.update_info)
            self._show_page("result", page)
            return
        # Every CaramOS has systemctl at least; the check keeps the page honest elsewhere.
        on_restart = restart_computer if restart_command() is not None else None
        self._show_page("auto-updated", build_auto_updated_page(result, self.close,
                                                                auto_update=self.auto_update_switch(),
                                                                on_restart=on_restart))

    def show(self) -> None:
        """Show the Update Center."""

        self.window.present()

    def run(self) -> None:
        """Run the window's GLib loop until it closes."""

        self.loop.run()

    def close(self) -> bool:
        """Close the window unless an upgrade is active."""

        if self.upgrade_running:
            return True
        self.window.destroy()
        self.loop.quit()
        return False

    def _on_close_request(self, _window) -> bool:
        """The window's close button: stays open while updating, else ends the loop."""

        if self.upgrade_running:
            return True
        self.loop.quit()
        return False

    def start_upgrade(self) -> None:
        """Switch to progress and launch the privileged updater (again after Try again)."""

        if self.upgrade_running or self.progress_bar is None:
            return

        self.upgrade_running = True
        self.window.set_deletable(False)
        if self.log_view is not None and self.stage_label is not None:
            # Try again: the progress shows this run only.
            self.log_view.get_buffer().set_text("")
            self.stage_label.set_text(_("Getting ready…"))
            self.progress_bar.set_fraction(0.0)
        self.stack.set_visible_child_name("progress")
        self.pulse_source_id = self.GLib.timeout_add(100, self.pulse)

        self.thread = threading.Thread(target=self._do_upgrade, daemon=True)
        self.thread.start()

    def _do_upgrade(self) -> None:
        # The second click of a double click on "Update" would land on this window, below the password window, and take
        # the keyboard from it (Xfce).
        time.sleep(DOUBLE_CLICK_SECONDS)
        outcome, detail = run_upgrade_stream(self.queue_log_line)
        self.GLib.idle_add(self.on_upgrade_done, outcome, detail)

    def queue_log_line(self, line: str) -> None:
        """Queue one updater line (updater thread); the GTK thread shows the queue every LOG_FLUSH_MS.

        Up to 1.3.5 every line had its own GLib callback and its own text mark, never deleted, so each
        line cost more than the one before. The update that finished an NVIDIA install left unfinished by
        Driver Check printed 49,000 lines; the window then froze for a quarter of an hour.
        """

        with self._log_lock:
            self._log_queue.append(line)
            if self._log_flush_queued:
                return
            self._log_flush_queued = True
        self.GLib.timeout_add(LOG_FLUSH_MS, self.flush_log_lines)

    def flush_log_lines(self) -> bool:
        """Show the queued lines (GTK thread): one insert, at most LOG_VIEW_LINES lines kept."""

        with self._log_lock:
            lines, self._log_queue = self._log_queue[-LOG_VIEW_LINES:], []
            self._log_flush_queued = False
        if not lines or self.log_view is None or self.stage_label is None:
            return False
        buffer = self.log_view.get_buffer()
        buffer.insert(buffer.get_end_iter(), "\n".join(lines) + "\n")
        extra = buffer.get_line_count() - 1 - LOG_VIEW_LINES   # the text ends with "\n": one empty line
        if extra > 0:
            found = buffer.get_iter_at_line(extra)   # GTK 4: (found, iter)
            buffer.delete(buffer.get_start_iter(), found[1] if isinstance(found, tuple) else found)
        self.stage_label.set_text(stage_for_line(lines[-1]))
        self._queue_log_end()
        return False

    def _log_resized(self, _adjustment) -> None:
        """The log's height changed: lines were laid out, or the reader opened the log or resized the window."""

        self._queue_log_end()

    def _queue_log_end(self) -> None:
        """Show the end of the log once GTK has laid out its lines, which it does at a higher priority.

        scroll_to_mark, which 1.3.5 used, does not do it once many lines come at once: GTK scrolls by the
        height it estimates for the lines not yet laid out, and the view stayed at the top of the log.
        """

        if self._log_end_queued:
            return
        self._log_end_queued = True
        self.GLib.idle_add(self._show_log_end, priority=self.GLib.PRIORITY_LOW)

    def _show_log_end(self) -> bool:
        self._log_end_queued = False
        if self.log_view is not None:
            adjustment = self.log_view.get_vadjustment()
            adjustment.set_value(adjustment.get_upper() - adjustment.get_page_size())
        return False

    def pulse(self) -> bool:
        """Pulse while the updater has no numeric progress value."""

        if not self.upgrade_running or self.progress_bar is None:
            return False
        self.progress_bar.pulse()
        return True

    def on_upgrade_done(self, outcome: str, detail: str) -> bool:
        """Replace progress with the result inside the same window (outcome: see upgrade_outcome)."""

        self.flush_log_lines()
        self.upgrade_running = False
        if self.pulse_source_id is not None:
            self.GLib.source_remove(self.pulse_source_id)
            self.pulse_source_id = None
        if self.progress_bar is not None:
            self.progress_bar.set_fraction(1.0)
        if self.stage_label is not None:
            stages = {DONE: _("Updated."), CANCELLED: _("Not updated."), NO_AGENT: _("Not updated."), BUSY: _("Another update is running."),
                      APT_BUSY: _("Another program is installing software."),
                      PENDING: _("Not everything could be installed yet.")}
            self.stage_label.set_text(stages.get(outcome, _("Could not update.")))

        # Only a real failure goes to VNLF; no password or a busy updater only needs another try.
        on_help = None
        if outcome == FAILED and problem.help_available():
            on_help = lambda: problem.ask_for_help(detail, self.update_info)   # noqa: E731
        on_retry = self.start_upgrade if outcome in (CANCELLED, NO_AGENT, BUSY, APT_BUSY) else None
        if outcome != PENDING:
            self._show_page("result", build_result_page(outcome, detail, self.close, on_help, on_retry,
                                                        update_info=self.update_info))
        else:
            # Why it waits, from the newest transaction: its words, and Ask for help only where they say so. With
            # automatic updates off, an Update that installed nothing waits for the next click (result_texts).
            waited = auto_update_ui.read_state()
            reason, wait_detail = system_auto_update.pending_wait(waited)
            until_a_click = system_auto_update.whole_update_waits(waited) and not auto_update_ui.enabled()
            if needs_help(reason, wait_detail) and problem.help_available():
                on_help = lambda: problem.ask_for_help(detail, self.update_info)   # noqa: E731
            self._show_page("result", build_result_page(outcome, detail, self.close, on_help, on_retry,
                                                        update_info=self.update_info, reason=reason,
                                                        wait_detail=wait_detail,
                                                        on_enable_source=self.enable_source,
                                                        on_source_help=self.help_with_source(),
                                                        until_a_click=until_a_click))
        # The title stays the app's name, "Update Center": the page says how the update went.
        self.window.set_deletable(True)
        return False


def open_window(controller: UpdateWindowController) -> None:
    """Show the window until it closes; an Update Center opened meanwhile raises it."""

    controller.show()
    one_window.answer_for(controller.window, controller.look_again)
    # Start and the bar raise an open window themselves; nobody is asked to open the program then.
    controller.window.connect("notify::is-active", lambda window, _property: window.is_active() and controller.look_again())
    controller.run()


def main(argv: list[str] | None = None) -> int:
    """Run the desktop notifier."""

    import argparse

    parser = argparse.ArgumentParser(prog="caramos-ota-notifier")
    parser.add_argument(
        "--autostart",
        action="store_true",
        help="Run from desktop autostart and stay silent when no update is available.",
    )
    parser.add_argument(
        "--auto-update-result",
        action="store_true",
        help="Tell this user how the last automatic update went, once (caramos-ota-auto-update-notify.service).",
    )
    parser.add_argument(
        "--reboot-notice",
        action="store_true",
        help="Tell this user a background system update installed a new kernel, once (caramos-ota-reboot-notice.service).",
    )
    parser.add_argument(
        "--show-auto-update",
        action="store_true",
        help="Show what the last automatic update installed, or why it failed.",
    )
    parser.add_argument(
        AFTER_CHECK,
        action="store_true",
        help="Opened again by the Update Center after its check installed a newer updater: do not check again.",
    )
    parser.add_argument(
        "--whats-new",
        action="store_true",
        help="Show the notes of the CaramOS version that runs; without notes, open as usual.",
    )
    args = parser.parse_args(argv)

    if args.auto_update_result:
        # A notification only: GTK starts if the person clicks its button (--show-auto-update).
        return auto_update_ui.notify_result()
    if args.reboot_notice:
        return reboot_notice.notify()

    if not has_display():
        return 0

    status = read_no_update_status() if args.whats_new else {}
    args.whats_new = bool(running_version_rows(version_text(status.get("current_version"))))
    by_hand = not (args.autostart or args.show_auto_update or args.after_check or args.whats_new)
    # GTK takes the id out of the environment when it starts.
    if by_hand and one_window.raise_open_window(os.environ.get("DESKTOP_STARTUP_ID", "")):
        return 0

    try:
        Gtk, _adw, GLib = import_gtk()
        GLib.set_application_name(_("Update Center"))
    except Exception:
        return 0

    if moved_by_mint():
        if args.autostart:
            reboot_notice.at_login()   # system updates go on, kernels among them
            return 0
        open_window(UpdateWindowController(Gtk, GLib, None, None, moved=True))
        return 0

    if waits_for_the_upgrade():
        if not args.autostart:
            open_window(UpdateWindowController(Gtk, GLib, None, None, upgrading=True))
        return 0

    if args.whats_new:
        open_window(UpdateWindowController(Gtk, GLib, None, status, whats_new=True))
        return 0

    auto_result = None
    if args.show_auto_update:
        auto_result = auto_update_ui.auto_update.read_result()
        if auto_result is not None:
            auto_update_ui.mark(auto_result, "notified", "opened")
    elif args.autostart:
        # A failed automatic update the user has not seen opens its failure page; a finished one has its
        # notification, started on its own.
        auto_result = auto_update_ui.at_login()
        reboot_notice.at_login()

    update_info = read_available_update() if args.autostart else None
    no_update_status = read_no_update_status()
    if not args.autostart and auto_result is None:
        update_info, no_update_status = resolve_available_update_now()

    if args.autostart and auto_result is None:
        if update_info is None:
            return 0
        # With automatic updates on, an update that will install by itself opens nothing (auto_update_ui.login_choice).
        choice = auto_update_ui.login_choice(update_info)
        if choice == auto_update_ui.LOGIN_SILENT:
            return 0
        if choice == auto_update_ui.LOGIN_NOTICE:
            return auto_update_ui.notify_waiting(update_info)

    check = not args.autostart and auto_result is None and not args.after_check and check_first()
    open_window(UpdateWindowController(Gtk, GLib, update_info, no_update_status, auto_result=auto_result, check=check))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
