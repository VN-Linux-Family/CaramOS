"""Restart notice after a background system update installs a new kernel.

caramos-ota-system-update.service writes the new kernel release (one line) to /var/lib/caramos-ota/reboot-required-notice.
caramos-ota-reboot-notice.path runs `caramos-ota-notifier --reboot-notice` when that file changes (notify()), and the
login autostart checks as well (at_login()).

When the computer already runs that kernel (os.uname().release), nothing happens. Otherwise one notification asks the
user to restart when convenient, with a "Khởi động lại" button that restarts as the menu's Restart does
(session_restart: programs can still say that they have unsaved work, and nobody is asked for a password). Each kernel release is shown at most once per user (~/.local/state/caramos/reboot-notice.json),
and nothing ever restarts the computer by itself.

The same call has a second notice: a computer that waits for a new kernel because of a driver (system_update's "waits" and
"kernel_since") gets no security fixes for the one it runs. After OLD_KERNEL_DAYS each user is told so once, at login.
"""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from caramos_ota import session_restart, system_update
from caramos_ota.i18n import _

from . import auto_update, problem, ui

NOTICE_FILE = system_update.NOTICE_FILE
NOTIFIER = auto_update.NOTIFIER

TITLE = "System updates installed"
BODY = "Restart the computer when convenient to use the new kernel. Save your work first."
BUTTON = "Restart"
OLD_KERNEL_DAYS = 90


def read_notice(path: Path | None = None) -> str:
    """The kernel release in /var/lib/caramos-ota/reboot-required-notice; "" when absent or unreadable."""

    try:
        lines = (path or NOTICE_FILE).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return ""
    return lines[0].strip() if lines else ""


def running_kernel() -> str:
    return os.uname().release


def seen_file(environ: dict[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    state_home = env.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return Path(state_home) / "caramos" / "reboot-notice.json"


def load_seen(path: Path | None = None) -> dict[str, str]:
    try:
        seen = json.loads((path or seen_file()).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    return {key: str(value) for key, value in seen.items()} if isinstance(seen, dict) else {}


def mark(release: str, path: Path | None = None, key: str = "notified") -> bool:
    """Record that this user was shown the notice for `release`; False when another notifier did it first."""

    path = path or seen_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_name(path.name + ".lock"), "w", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            seen = load_seen(path)
            if seen.get(key) == release:
                return False
            seen[key] = release
            staging = path.with_name(f".{path.name}.{os.getpid()}")
            staging.write_text(json.dumps(seen, indent=2) + "\n", encoding="utf-8")
            os.replace(staging, path)
    except OSError:
        return True   # could not write it down: show it rather than never
    return True


def pending(release: str | None = None, *, running: str | None = None, seen: dict[str, str] | None = None,
            notice_path: Path | None = None, seen_path: Path | None = None) -> str | None:
    """The kernel release to tell this user about now, or None when already running it or already shown."""

    target = read_notice(notice_path) if release is None else release.strip()
    if not target:
        return None
    current = running_kernel() if running is None else running
    if current == target:
        return None
    state = load_seen(seen_path) if seen is None else seen
    if state.get("notified") == target:
        return None
    return target


def notification_texts() -> tuple[str, str, str]:
    """(title, body, button) of the restart notice."""

    return _(TITLE), _(BODY), _(BUTTON)


def reboot() -> None:
    """The notification's button. Through the session, not `systemctl reboot`: that goes past the session manager, and
    unsaved text was lost without a question."""

    session_restart.restart_computer(popen=_run_to_the_end)


def _run_to_the_end(command: list[str], **options) -> None:
    """Xfce's restart command, waited for: systemd stops what caramos-ota-reboot-notice.service started as soon as this
    program ends, which it does after the click, and xfce4-session-logout could be gone before it had asked. It may be the
    question about unsaved work, which waits for the person."""

    try:
        subprocess.run(command, timeout=600, check=False, **options)
    except subprocess.TimeoutExpired:
        pass


def old_kernel(seen_path: Path | None = None) -> tuple[str, str]:
    """(the drivers, since when) of a computer that has waited for a new kernel for months, when this user was not told
    yet; ("", "") otherwise."""

    state = system_update.load_state()
    drivers, since = ui.waits_for_drivers(str(state.get("waits") or "")), str(state.get("kernel_since") or "")
    try:
        waited = datetime.now(timezone.utc) - datetime.fromisoformat(since)
    except (TypeError, ValueError):
        return "", ""
    if (not drivers or waited < timedelta(days=OLD_KERNEL_DAYS) or not system_update.is_enabled()
            or load_seen(seen_path).get("old_kernel") == since):
        return "", ""
    return drivers, since


def old_kernel_texts(drivers: str) -> tuple[str, str, str]:
    return (_("This computer is still on an old kernel"),
            _("Its kernel has had no security fixes for some months, because the %s driver does not work with the new kernel. "
              "If you no longer need that driver, remove it, or the app it came with, and the new kernel installs "
              "automatically. If you do need it, you can go on using the computer, or ask us for help.") % drivers,
            _("Ask for help"))


def ask_about_the_kernel() -> None:
    """Feedback & Help, with the question written already."""

    drivers = ui.waits_for_drivers(str(system_update.load_state().get("waits") or ""))
    message = _("My computer is still on an old kernel because of this driver: %s. What can I do?") % drivers
    argv = [problem.HELP_COMMAND, "--message", message]
    if os.environ.get("INVOCATION_ID"):
        # Started by systemd (caramos-ota-reboot-notice.service): the window gets its own scope, or systemd stops it
        # together with the service as soon as this program ends, which is right after the click.
        argv = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--", *argv]
    try:
        subprocess.Popen(argv, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except OSError:
        pass


def notify(*, notice_path: Path | None = None, seen_path: Path | None = None) -> int:
    """`caramos-ota-notifier --reboot-notice`: show the restart notification once for the new kernel release, else the one
    about months on an old kernel."""

    release = pending(notice_path=notice_path, seen_path=seen_path)
    if not release:
        drivers, since = old_kernel(seen_path)
        if drivers and mark(since, path=seen_path, key="old_kernel"):
            auto_update.show_notification(*old_kernel_texts(drivers), ask_about_the_kernel)
        return 0
    if not mark(release, path=seen_path):
        return 0
    title, body, button = notification_texts()
    auto_update.show_notification(title, body, button, reboot)
    return 0


def at_login(*, notice_path: Path | None = None, seen_path: Path | None = None) -> None:
    """The login autostart: start `--reboot-notice` on its own when there is something that was not told yet."""

    if not pending(notice_path=notice_path, seen_path=seen_path) and not old_kernel(seen_path)[0]:
        return
    try:
        subprocess.Popen([NOTIFIER, "--reboot-notice"], start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass
