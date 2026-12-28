"""The Update Center's side of automatic updates; caramos_ota.auto_update is the system's side.

The switches
    enabled() and system_enabled() read the settings in /etc/caramos-ota/auto-update.conf (absent: on). change() and
    change_system() run caramos-auto-update-helper through pkexec, which asks for an administrator's password, and
    return the setting as it is afterwards: unchanged when the window was closed.

The end of an automatic update, for the user of this session
    caramos-ota-auto-update-notify.path, a systemd user unit, runs `caramos-ota-notifier --auto-update-result` when the
    result file changes (notify_result()), and the login autostart looks as well (at_login()):
    - after an update, a notification "CaramOS updated to 1.4.1" whose button See what's new opens the Update Center on
      the changes it installed; once;
    - after a failure, a notification whose button opens the Update Center's failure page, with Ask for help; and at the
      next login that page itself, while the user has not opened it and the update still waits.
    What the user saw is kept in seen_file() (~/.local/state/caramos/auto-update.json). Results older than MAX_AGE_DAYS
    are not shown, nor is an update from before the account was made (before_this_account()).

Why an update waited
    The last automatic try is in state.json: waiting_reason() tells the update page why this update did not install by
    itself, and login_choice() whether the login opens the Update Center on it, shows a notification, or says nothing.
"""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from caramos_ota import auto_update, ppa_source, rollout, system_update
from caramos_ota.constants import LOG_DIR
from caramos_ota.i18n import _, ngettext

from .constants import CANCELLED, FAILED, NO_AGENT, NO_AGENT_MARKERS, PKEXEC_COMMAND, PKEXEC_REFUSED, STATE_FILE

NOTIFIER = "/usr/bin/caramos-ota-notifier"
ICON = "caramos-update-center"
# The Update Center's icon as a picture for Xfce's notifications (the 64 px PNG, the size they show); the CaramOS
# flower when it cannot be read.
ICON_FILE = Path("/usr/share/icons/hicolor/64x64/apps/caramos-update-center.png")
LOGO_FILE = Path("/usr/share/pixmaps/caramos-logo.png")
# What logind keeps of each open session, readable by everyone.
SESSIONS = Path("/run/systemd/sessions")
IMAGE_SIZE = 64
DESKTOP_ENTRY = "caramos-update-center"
MAX_AGE_DAYS = 14
# How long a notification can still open the Update Center from Cinnamon's notification list.
WAIT_SECONDS = 1800
# How long the pop-up stays on the screen.
POPUP_MS = 20000
CLOSED_EXPIRED = 1
HELPER_TIMEOUT = 300

DONE_NOTIFICATION = "notify-done"
FAILED_NOTIFICATION = "notify-failed"
FAILED_PAGE = "page-failed"


# The switches ------------------------------------------------------------------------------------


def enabled() -> bool:
    return auto_update.is_enabled()


def change(wanted: bool) -> bool:
    """Turn automatic updates on or off through pkexec; the setting afterwards."""

    try:
        subprocess.run([PKEXEC_COMMAND, auto_update.HELPER, "on" if wanted else "off"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=HELPER_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        pass
    return auto_update.is_enabled()


def system_enabled() -> bool:
    return system_update.is_enabled()


def system_waits() -> str:
    """Why the kernel or all system fixes wait, as the last background run found it (system_update._note_waits)."""

    return str(system_update.load_state().get("waits") or "")


def change_system(wanted: bool) -> bool:
    """Turn background system updates on or off through pkexec; the setting afterwards."""

    try:
        subprocess.run([PKEXEC_COMMAND, auto_update.HELPER, "system", "on" if wanted else "off"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=HELPER_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        pass
    return system_update.is_enabled()


def enable_source() -> str:
    """The button of ppa-disabled: caramos-enable-source-helper through pkexec, which asks for an administrator's
    password. When the helper turned the CaramOS update source on (or found it on): ppa_source.CHECKING, or
    ppa_source.LATER when it could not start the check. Else CANCELLED (no password, or refused), NO_AGENT (no password
    window in this session) or FAILED; the helper's reason is in the OTA log."""

    try:
        done = subprocess.run([PKEXEC_COMMAND, ppa_source.HELPER], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, errors="replace", timeout=HELPER_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return FAILED
    if done.returncode == 0:
        return ppa_source.CHECKING if ppa_source.CHECKING in done.stdout.split() else ppa_source.LATER
    if done.returncode in PKEXEC_REFUSED:
        return NO_AGENT if any(marker in done.stderr.lower() for marker in NO_AGENT_MARKERS) else CANCELLED
    return FAILED


def _source_is_on() -> bool:
    """The CaramOS update source is on, whatever the record of the last automatic try says: the button turned it on, or
    the person did. False when the files cannot say."""

    try:
        from caramos_ota import handover

        return handover.source_state() == handover.ON
    except Exception:   # noqa: BLE001 - the record stands then
        return False


def source_is_off() -> bool:
    """The CaramOS update source is switched off or gone. False when the files cannot say: also when one of them is
    only for root to read (a tool of an administrator with umask 077), where the source may be on."""

    try:
        from caramos_ota import handover, repo

        if handover.source_state() == handover.ON:
            return False
        files = [repo.SOURCES_LIST, *(repo.SOURCES_DIR.iterdir() if repo.SOURCES_DIR.is_dir() else ())]
        return all(os.access(path, os.R_OK) for path in files if path.exists())
    except Exception:   # noqa: BLE001 - the check's own answer stands then
        return False


def read_state(path: Path = STATE_FILE) -> dict[str, Any]:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    return state if isinstance(state, dict) else {}


def superseded(failed_at: Any, state: dict[str, Any]) -> bool:
    """A later run of the updater ended with a step that waits: it got past what failed, so the failure is no longer
    how things stand (exit code 11 after "Update now" followed a failed automatic try)."""

    latest = state.get("transaction")
    if not isinstance(latest, dict) or latest.get("status") != "pending":
        return False
    try:
        return datetime.fromisoformat(str(latest.get("finished_at"))) > datetime.fromisoformat(str(failed_at))
    except (TypeError, ValueError):
        return False


def waiting(update_info: dict[str, Any] | None, state: dict[str, Any] | None = None, *,
            now: datetime | None = None) -> tuple[str, str]:
    """(reason, detail): why automatic updates did not install this update (auto_update.REASONS), and the detail that
    the Update Center words it with (the drive and MB of disk, the packages of held; "" when there is none).
    ("", "") when they did not try, and for ppa-disabled once the source is on again: the record stays until a later try
    writes another. With automatic updates off only a wait for its turn (WAITS_ITS_TURN) is answered,
    while its record stands (_turn_record_stands): the check records it there so that the login opens nothing for it
    (H14 of plan 4b). On a drive that is full to the end no try can write down why it waits: then the drive itself is
    asked."""

    if not update_info:
        return "", ""
    switched_on = enabled()
    reason, detail = _recorded_wait(update_info, read_state() if state is None else state, switched_on, now)
    if switched_on and not reason:
        full = auto_update._nearly_full()
        if full and not service_running():
            return auto_update.DISK, full
    return reason, detail


def _recorded_wait(update_info: dict[str, Any], state: dict[str, Any], switched_on: bool,
                   now: datetime | None) -> tuple[str, str]:
    """waiting() as the last try left it in state.json."""

    last = state.get(auto_update.STATUS_KEY)
    if not isinstance(last, dict) or last.get("update") != auto_update.update_key(update_info):
        return "", ""
    if not switched_on:
        reason = str(last.get("reason") or "")
        its_turn = last.get("outcome") == auto_update.SKIPPED and reason in WAITS_ITS_TURN and \
            _turn_record_stands(last.get("at"), state.get("last_check"), now)
        return (reason, "") if its_turn else ("", "")
    if last.get("outcome") == auto_update.FAILED:
        return ("", "") if superseded(last.get("at"), state) else (auto_update.FAILED_BEFORE, "")
    reason = str(last.get("reason") or "")
    if last.get("outcome") != auto_update.SKIPPED or reason not in auto_update.REASONS:
        return "", ""
    if reason == auto_update.PPA_DISABLED and _source_is_on():
        return "", ""
    detail = last.get("detail")
    return reason, detail if isinstance(detail, str) else ""


def held_release() -> str:
    """The newer CaramOS that waits because caramos-ota itself is on hold, as the last check found; "" for none. A wait
    for this computer's turn is not told: it ends by itself."""

    release, reason = rollout.waiting() or ("", "")
    return release if reason == auto_update.HELD else ""


def waiting_reason(update_info: dict[str, Any] | None, state: dict[str, Any] | None = None, *,
                   now: datetime | None = None) -> str:
    """Why automatic updates did not install this update (auto_update.REASONS); "" when they did not try (waiting())."""

    return waiting(update_info, state, now=now)[0]


def service_running(run=subprocess.run) -> bool:
    """caramos-ota-auto-update.service is installing an update now (not waiting 15 minutes to try again)."""

    try:
        result = run(["systemctl", "show", "--property=ActiveState,SubState", auto_update.UNIT],
                     capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    props = dict(line.split("=", 1) for line in (result.stdout or "").splitlines() if "=" in line)
    return props.get("ActiveState") in ("activating", "active", "deactivating") and props.get("SubState") != "auto-restart"


# What this user has seen -------------------------------------------------------------------------


def seen_file(environ: dict[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    state_home = env.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(state_home) / "caramos" / "auto-update.json"


def load_seen(path: Path | None = None) -> dict[str, str]:
    try:
        seen = json.loads((path or seen_file()).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    return {key: str(value) for key, value in seen.items()} if isinstance(seen, dict) else {}


def mark(result: dict[str, Any], *keys: str, path: Path | None = None) -> bool:
    """Record that this user was shown the result ("notified", "opened"); False when another notifier did it first."""

    path = path or seen_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_name(path.name + ".lock"), "w", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            seen = load_seen(path)
            identifier = str(result.get("id", ""))
            if all(seen.get(key) == identifier for key in keys):
                return False
            seen.update({key: identifier for key in keys})
            staging = path.with_name(f".{path.name}.{os.getpid()}")
            staging.write_text(json.dumps(seen, indent=2) + "\n", encoding="utf-8")
            os.replace(staging, path)
    except OSError:
        return True   # could not write it down: show it rather than never
    return True


def _age_days(result: dict[str, Any], now: datetime | None = None) -> float:
    try:
        finished = datetime.fromisoformat(str(result.get("finished_at")))
    except (TypeError, ValueError):
        return float("inf")
    now = now or datetime.now().astimezone()
    if finished.tzinfo is None:
        finished = finished.astimezone()
    return (now - finished).total_seconds() / 86400


def relevant(result: dict[str, Any] | None, state: dict[str, Any], now: datetime | None = None) -> bool:
    """A result worth telling: recent, and for a failure, the update it was for still waits."""

    if not result or _age_days(result, now) > MAX_AGE_DAYS:
        return False
    if result.get("outcome") == auto_update.FAILED:
        waiting = state.get("available_update")
        return (isinstance(waiting, dict) and auto_update.update_key(waiting) == result.get("update_key")
                and not superseded(result.get("finished_at"), state))
    return result.get("outcome") == auto_update.DONE


def home_made() -> float | None:
    """When this account's home folder was made (seconds since 1970); None when the file system does not say."""

    try:
        done = subprocess.run(["stat", "--format=%W", os.path.expanduser("~")], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=10, check=False)
        return float(done.stdout) or None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def before_this_account(result: dict[str, Any]) -> bool:
    """The update ended before this account was made: its owner never knew the older version, so "CaramOS updated to …"
    at the first login would only puzzle them."""

    made = home_made()
    try:
        return made is not None and datetime.fromisoformat(str(result.get("finished_at"))).timestamp() < made
    except ValueError:
        return False


def pending(result: dict[str, Any] | None, state: dict[str, Any], seen: dict[str, str], *, at_login: bool,
            now: datetime | None = None) -> str | None:
    """What this user is shown now: DONE_NOTIFICATION, FAILED_NOTIFICATION, FAILED_PAGE (at login only) or None."""

    if not relevant(result, state, now):
        return None
    identifier = str(result.get("id", ""))
    if result.get("outcome") == auto_update.FAILED:
        if at_login and seen.get("opened") != identifier:
            return FAILED_PAGE
        return FAILED_NOTIFICATION if not at_login and seen.get("notified") != identifier else None
    return DONE_NOTIFICATION if seen.get("notified") != identifier else None


# The notification --------------------------------------------------------------------------------


def after_update(result: dict[str, Any]) -> str:
    """When the user has what an update without a restart brought. An update at a start (the handover to the packages)
    ends before anyone logs in, so there is nothing left that a new login would show; up to 1.6.0 it was asked for."""

    if _logged_in_after(result):
        return _("It is ready to use. There is nothing more to do.")
    return _("Some changes show after you log in again.")


def _logged_in_after(result: dict[str, Any]) -> bool:
    """Whether this session began after the update ended. False when logind's record of the session does not say."""

    number = os.environ.get("XDG_SESSION_ID", "")
    if not number.isalnum():
        return False
    try:
        lines = (SESSIONS / number).read_text(encoding="utf-8", errors="replace").splitlines()
        began = next(int(line.partition("=")[2]) for line in lines if line.startswith("REALTIME="))   # microseconds
        return datetime.fromisoformat(str(result.get("finished_at"))).timestamp() <= began / 1e6
    except (OSError, ValueError, StopIteration):
        return False


def notification_texts(result: dict[str, Any]) -> tuple[str, str, str]:
    """(title, body, button) of the notification for a result."""

    if result.get("outcome") == auto_update.FAILED:
        return (_("CaramOS could not update automatically"),
                _("Open the Update Center to see what went wrong and to ask for help."), _("View details"))
    if result.get("waiting"):
        # Part of the update installed and needs a restart; the rest waits (caramos_ota.auto_update.install).
        return _("Part of the CaramOS update is installed"), _("Restart the computer to use it."), _("See what's new")
    target, current = str(result.get("to_version") or ""), str(result.get("from_version") or "")
    title = _("CaramOS updated to %s") % target if target and target != current else _("CaramOS was updated")
    body = _("Restart to finish.") if result.get("restart") else after_update(result)
    return title, body, _("See what's new")


def draws_default_action(Notify) -> bool:
    """Whether the notification server shows the "default" action as a button (xfce4-notifyd) instead of opening it
    on a click on the notification (Cinnamon, GNOME)."""

    try:
        info = Notify.get_server_info()
    except Exception:   # noqa: BLE001 - an old libnotify or no server: the Cinnamon way
        return False
    name = info[1] if isinstance(info, tuple) and len(info) > 1 else ""
    return "xfce" in str(name).lower()


def open_update_center() -> None:
    """The Update Center on the last automatic update: what it installed, or the failure page."""

    argv = [NOTIFIER, "--show-auto-update"]
    if os.environ.get("INVOCATION_ID"):
        # Started by systemd (caramos-ota-auto-update-notify.service): the window gets its own scope, or systemd
        # stops it together with the service as soon as this notification exits.
        argv = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--", *argv]
    subprocess.Popen(argv, start_new_session=True, stdin=subprocess.DEVNULL)


def logo_image(size: int = IMAGE_SIZE):
    """The Update Center's icon as a picture of the size notifications show (ICON_FILE, else the CaramOS flower of
    LOGO_FILE): xfce4-notifyd draws a themed icon at the largest size the theme has, over half the screen. None when
    neither can be read."""

    try:
        import gi

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf, GLib
    except (ImportError, ValueError):
        return None
    for path in (ICON_FILE, LOGO_FILE):
        try:
            return GdkPixbuf.Pixbuf.new_from_file_at_size(str(path), size, size)
        except GLib.Error:
            continue
    return None


def show_notification(title: str, body: str, button: str, on_open: Callable[[], Any],
                      wait_seconds: int = WAIT_SECONDS) -> bool:
    """A notification whose button runs on_open, as Driver Check's; False when none could be shown."""

    try:
        import gi

        gi.require_version("Notify", "0.7")
        from gi.repository import GLib, Notify
    except (ImportError, ValueError):
        return False
    if not Notify.init(_("Update Center")):
        return False
    loop = GLib.MainLoop()
    image = logo_image()
    note = Notify.Notification.new(title, body, None if image is not None else ICON)
    if image is not None:
        note.set_image_from_pixbuf(image)
    note.set_hint("desktop-entry", GLib.Variant("s", DESKTOP_ENTRY))
    # Time to read a sentence and press its button: xfce4-notifyd's own 5 seconds are too short, and its list of
    # past notifications has no buttons.
    note.set_timeout(POPUP_MS)

    def opened(_note, _action) -> None:
        on_open()
        loop.quit()

    if "actions" in (Notify.get_server_caps() or []):
        # Cinnamon opens the "default" action on a click on the notification and shows the others as buttons;
        # xfce4-notifyd shows every action as a button, so there it would be the same button twice.
        if not draws_default_action(Notify):
            note.add_action("default", button, opened)
        note.add_action("open", button, opened)

    def closed(closed_note) -> None:
        # Expired popups stay in Cinnamon's notification list, where the button still works.
        if closed_note.get_closed_reason() != CLOSED_EXPIRED:
            loop.quit()

    note.connect("closed", closed)
    try:
        note.show()
    except GLib.Error:
        return False
    GLib.timeout_add_seconds(wait_seconds, loop.quit)
    loop.run()
    Notify.uninit()
    return True


def after_first_login_windows() -> None:
    """Return once the first login's own windows are closed: CaramOS's welcome and CaramOS Looks' chooser, which share
    their mark (caramos_ota.look_chooser). On a computer just installed from an ISO, the daily check 10 minutes after
    the start can bring a newer version while the person is still in them. A service of the session may not know its
    desktop (XDG_CURRENT_DESKTOP): then as on Cinnamon, which costs at most look_chooser.START_WAIT where no chooser
    opens. Never raises."""

    try:
        from caramos_ota import look_chooser

        look_chooser.wait(desktop=os.environ.get("XDG_CURRENT_DESKTOP") or look_chooser.DESKTOPS[0])
    except Exception:   # noqa: BLE001 - the notice comes now, then
        pass


def notify_result(*, at_login: bool = False) -> int:
    """`caramos-ota-notifier --auto-update-result`: the notification for the last automatic update, once. The result is
    read again after the first login's windows: during that wait a later try may have written another one, or another
    notifier may have shown it."""

    result = auto_update.read_result()
    decision = pending(result, read_state(), load_seen(), at_login=at_login)
    if decision not in (DONE_NOTIFICATION, FAILED_NOTIFICATION):
        return 0
    after_first_login_windows()
    result = auto_update.read_result()
    decision = pending(result, read_state(), load_seen(), at_login=at_login)
    if decision not in (DONE_NOTIFICATION, FAILED_NOTIFICATION):
        return 0
    if not mark(result, "notified"):
        return 0
    if decision == DONE_NOTIFICATION and before_this_account(result):
        return 0
    title, body, button = notification_texts(result)
    show_notification(title, body, button, open_update_center)
    return 0


def at_login() -> dict[str, Any] | None:
    """The login autostart: the failure page's result when it opens now (marked as seen); a notification to show is
    started on its own, so the rest of the login check goes on."""

    result = auto_update.read_result()
    decision = pending(result, read_state(), load_seen(), at_login=True)
    if decision == FAILED_PAGE:
        mark(result, "notified", "opened")
        return result
    if decision == DONE_NOTIFICATION:
        try:
            subprocess.Popen([NOTIFIER, "--auto-update-result"], start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
    return None


# An update that waits, at login --------------------------------------------------------------------


# With automatic updates on, an update that waits for one of these reasons installs by itself later (15 minutes later,
# at the next daily check, or at the next start), so the login says nothing about it at first. After
# WAITING_NOTICE_DAYS a notification says it still waits, once a day at most. The reasons of WAITS_FOR_YOU get a
# notification of their own. The other reasons need the user (the last try failed, the starts gave up): the Update
# Center opens on the update, as when automatic updates are off. Up to 1.5.2.7 it opened for every reason, so a laptop
# whose Wi-Fi came up after the start-up update had given up saw the Update Center at each login, automatic updates on.
TRIES_AGAIN_BY_ITSELF = frozenset({auto_update.METERED, auto_update.BATTERY, auto_update.APT_BUSY,
                                   auto_update.OTA_BUSY, auto_update.IN_USE, auto_update.NO_NETWORK,
                                   auto_update.TIME_LIMIT, auto_update.HALF_INSTALLED})
# Waiting for its turn in the rollout, or for packages that are not ready: also by itself, and never worth a notice.
WAITS_ITS_TURN = auto_update.WAITS_ITS_TURN
# With automatic updates off, such a wait counts until a check that ended more than this after it (_turn_record_stands).
TURN_RECORD_LAG = timedelta(hours=3)
# A moment further ahead than this lies in the future. Less is a clock that was ahead when it was written: Windows on
# the same computer leaves it in local time, seven hours ahead in Vietnam, until the network sets it.
CLOCK_AHEAD = timedelta(days=1)
# These wait for the person: room on the disk, the CaramOS source switched on, a hold lifted. A notification at the
# first login after the wait began, then one every WAITING_FOR_YOU_DAYS at most, never the window: up to 1.7.0 the
# Update Center opened at every login, also for somebody who had locked a version on purpose (plan 4b, Task 8). The
# week belongs to what the person has to do (_to_do), not to the update: a newer version behind the same hold is no
# news, another held package is; and a day on which the battery was the reason does not start it anew.
WAITS_FOR_YOU = frozenset({auto_update.DISK, auto_update.PPA_DISABLED, auto_update.HELD, auto_update.BOOT_FAT})
WAITING_NOTICE_DAYS = 3
WAITING_FOR_YOU_DAYS = 7
LOGIN_SILENT = "silent"
LOGIN_NOTICE = "notice"
LOGIN_WINDOW = "window"
WAITING_SINCE = "waiting-since:"
WAITING_NOTICE = "waiting-notice"
# "waiting-for-you:<reason> <what to do>" (_to_do): when the last notice that said so was shown.
WAITING_FOR_YOU = "waiting-for-you:"


def _when(text: str | None) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.astimezone()


def _days_since(text: Any, now: datetime | None = None) -> float:
    """Days from a written moment to now; infinity when it cannot be read or lies in the future (a clock that was
    wrong): what it dates then counts as old, so it silences nothing."""

    moment = _when(text)
    days = -1.0 if moment is None else ((now or datetime.now().astimezone()) - moment).total_seconds() / 86400
    return days if days >= 0 else float("inf")


def _turn_record_stands(at: Any, last_check: Any, now: datetime | None = None) -> bool:
    """With automatic updates off, a wait for its turn that was recorded at `at` still holds: no check since then has
    left the record as it was.

    Every check writes last_check into the same state.json, and then the record: auto_update.record_turn() writes it
    anew, with a new `at`, at every check while the wait lasts, also at that of an Update Center that somebody opens,
    and nothing once the turn has come. So a last_check more than TURN_RECORD_LAG newer than `at` found the turn. The
    days since do not count: after a weekend or a holiday the record of the last day the computer was on is the newest
    there is, and the login comes before the check.

    False when one of the two is missing, cannot be read, or lies in the future (CLOCK_AHEAD): the update is then
    offered as any other."""

    recorded, checked = _when(at), _when(last_check)
    if recorded is None or checked is None:
        return False
    now = now or datetime.now().astimezone()
    return recorded - now <= CLOCK_AHEAD and checked - recorded <= TURN_RECORD_LAG


def _told_lately(seen: dict[str, str], now: datetime) -> bool:
    """A notice of the last WAITING_FOR_YOU_DAYS said what the person has to do about an update that waits."""

    return any(key.startswith(WAITING_FOR_YOU) and _days_since(value, now) < WAITING_FOR_YOU_DAYS
               for key, value in seen.items())


def _remember(changes: dict[str, str], since_key: str, now: datetime, path: Path | None = None) -> None:
    """Write changes into this user's seen file. Dropped there: the WAITING_SINCE entries of other updates than
    since_key's, and the WAITING_FOR_YOU entries whose week is over, whatever update waits now."""

    def stays(key: str, value: str) -> bool:
        if key.startswith(WAITING_FOR_YOU):
            return _days_since(value, now) < WAITING_FOR_YOU_DAYS
        return key == since_key or not key.startswith(WAITING_SINCE)

    path = path or seen_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_name(path.name + ".lock"), "w", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            seen = {key: value for key, value in load_seen(path).items() if stays(key, value)}
            seen.update(changes)
            staging = path.with_name(f".{path.name}.{os.getpid()}")
            staging.write_text(json.dumps(seen, indent=2) + "\n", encoding="utf-8")
            os.replace(staging, path)
    except OSError:
        pass


def login_choice(update_info: dict[str, Any], state: dict[str, Any] | None = None, *, now: datetime | None = None,
                 path: Path | None = None) -> str:
    """What the login autostart shows for an update that waits: LOGIN_WINDOW (the Update Center on the update),
    LOGIN_NOTICE (a notification) or LOGIN_SILENT.

    On the live USB and on a frozen system drive (overlayroot) an update would be gone at the next start: nothing opens
    by itself there, whatever the switch says."""

    if auto_update.live_session() or auto_update.overlay_root():
        return LOGIN_SILENT
    now = now or datetime.now().astimezone()
    if not enabled():
        # The update is offered when it is its turn, as every update with the switch off (H14 of plan 4b).
        return LOGIN_SILENT if waiting_reason(update_info, state, now=now) in WAITS_ITS_TURN else LOGIN_WINDOW
    if service_running():
        return LOGIN_SILENT   # installing it now; its notification comes when it is done
    state = read_state() if state is None else state
    reason, detail = waiting(update_info, state, now=now)
    if reason in WAITS_ITS_TURN:
        return LOGIN_SILENT
    since_key = WAITING_SINCE + auto_update.update_key(update_info)
    if for_you(reason, detail):
        return _notice_for_you(reason, detail, since_key, now, path)
    if reason and reason not in TRIES_AGAIN_BY_ITSELF:
        return LOGIN_WINDOW
    seen = load_seen(path)
    since = _when(seen.get(since_key))
    last_notice = _when(seen.get(WAITING_NOTICE))
    changes = {} if since else {since_key: now.isoformat()}
    since = since or now
    # Not in the week after a notice of WAITS_FOR_YOU: "it installs by itself when the computer can" is not true while
    # a hold is behind today's battery or missing network.
    due = (now - since).total_seconds() >= WAITING_NOTICE_DAYS * 86400 and \
        (last_notice is None or (now - last_notice).total_seconds() >= 86400) and not _told_lately(seen, now)
    if due:
        changes[WAITING_NOTICE] = now.isoformat()
    if changes or any(key.startswith(WAITING_SINCE) and key != since_key for key in seen):
        _remember(changes, since_key, now, path)
    return LOGIN_NOTICE if due else LOGIN_SILENT


def for_you(reason: str, detail: str) -> bool:
    """The wait is for the person: a reason of WAITS_FOR_YOU, or one that no longer ends by itself (HALF_INSTALLED that
    stays, ui.needs_help)."""

    from . import ui

    return reason in WAITS_FOR_YOU or ui.needs_help(reason, detail)


def _to_do(reason: str, detail: str) -> list[str]:
    """What the person has to do about a wait for them (for_you), an entry each: the packages to unlock, the drive to
    make room on (without the MB, which change at every check), a read-only /boot. [""] when the detail names none."""

    from . import ui

    if reason == auto_update.HELD:
        return ui.held_packages(detail) or [""]
    if reason == auto_update.DISK:
        if ui.boot_problem(reason, detail) == "read-only":
            return [ui.BOOT_READ_ONLY]
        shortage = ui.disk_shortage(detail)
        return [shortage[0]] if shortage else [""]
    return [""]


def _notice_for_you(reason: str, detail: str, since_key: str, now: datetime, path: Path | None) -> str:
    """LOGIN_NOTICE when the wait has something to do that no notice said in the last WAITING_FOR_YOU_DAYS; else
    LOGIN_SILENT. The count of a wait that ends by itself (since_key) stays."""

    seen = load_seen(path)
    keys = [f"{WAITING_FOR_YOU}{reason} {what}".rstrip() for what in _to_do(reason, detail)]
    if all(_days_since(seen.get(key), now) < WAITING_FOR_YOU_DAYS for key in keys):
        return LOGIN_SILENT
    _remember(dict.fromkeys(keys, now.isoformat()), since_key, now, path)
    return LOGIN_NOTICE


def _for_you_sentence(reason: str, detail: str) -> str:
    """The first sentence of a wait for the person, for its notification ("" for another reason)."""

    from . import ui

    if reason == auto_update.DISK:
        problem = ui.boot_problem(reason, detail)
        if problem == "read-only":
            return _("The boot partition (/boot) is read-only, so this update cannot be installed.")
        if problem == "full":
            return _("The boot partition (/boot) is too full for this update.")
        return _("The drive is too full for this update.")
    if reason == auto_update.HELD:
        names = ui.held_packages(detail)
        if not names:
            return ui.waiting_text(reason)
        return ngettext("%s is locked to its current version on this computer, which keeps the update from "
                        "installing.",
                        "%s are locked to their current versions on this computer, which keeps the update from "
                        "installing.", len(names)) % ", ".join(names)
    if reason == auto_update.PPA_DISABLED:
        return ui.waiting_text(reason)
    if reason == auto_update.BOOT_FAT:
        return _("The boot partition (/boot) of this computer is formatted as FAT, so this update cannot be installed.")
    if reason == auto_update.HALF_INSTALLED and ui.needs_help(reason, detail):
        return ui.half_installed_sentence(detail)
    return ""


def waiting_notice_texts(update_info: dict[str, Any], reason: str = "", detail: str = "") -> tuple[str, str, str]:
    """(title, body, button) of the notification for an update that waits: for the person (WAITS_FOR_YOU), what it
    waits for; else that it has waited for days and installs by itself."""

    target = str(update_info.get("release") or update_info.get("to_version") or "")
    sentence = _for_you_sentence(reason, detail)
    if sentence:
        title = _("CaramOS %s cannot install yet") % target if target else _("A CaramOS update cannot install yet")
        return title, sentence, _("See what to do")
    title = _("CaramOS %s is waiting to install") % target if target else _("A CaramOS update is waiting to install")
    body = _("It installs automatically as soon as it can, for example the next time the computer starts with a "
             "network connection. Click Update now to install it now.")
    return title, body, _("Update now")


def open_update_window() -> None:
    """The Update Center on the waiting update, with its Update button."""

    argv = [NOTIFIER]
    if os.environ.get("INVOCATION_ID"):
        argv = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--", *argv]
    subprocess.Popen(argv, start_new_session=True, stdin=subprocess.DEVNULL)


def notify_waiting(update_info: dict[str, Any]) -> int:
    title, body, button = waiting_notice_texts(update_info, *waiting(update_info))
    show_notification(title, body, button, open_update_window)
    return 0


def failure_detail(result: dict[str, Any]) -> str:
    """What the failure page shows under Details and sends with a help request: when it ran, then its output."""

    header = f"Automatic update (caramos-ota --auto-upgrade), {result.get('started_at', '?')} to " \
             f"{result.get('finished_at', '?')}, exit code {result.get('exit_code', '?')}"
    if "output" not in result:
        return f"{header}\n\nWhat the update said is for the administrators of this computer: {LOG_DIR}"
    return f"{header}\n\n{str(result['output'] or '').strip()}"
