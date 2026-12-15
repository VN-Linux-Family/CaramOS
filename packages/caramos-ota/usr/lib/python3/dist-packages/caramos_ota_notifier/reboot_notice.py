"""Restart notice after a background system update installs a new kernel.

caramos-ota-system-update.service writes the new kernel release (one line) to /var/lib/caramos-ota/reboot-required-notice.
caramos-ota-reboot-notice.path runs `caramos-ota-notifier --reboot-notice` when that file changes (notify()), and the
login autostart checks as well (at_login()).

When the computer already runs that kernel (os.uname().release), nothing happens. Otherwise one notification asks the
user to restart when convenient, with a "Khởi động lại" button that runs `systemctl reboot` (logind allows the active
desktop user without pkexec). Each kernel release is shown at most once per user (~/.local/state/caramos/reboot-notice.json),
and nothing ever restarts the computer by itself.
"""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
from pathlib import Path

from caramos_ota import system_update
from caramos_ota.i18n import _

from . import auto_update

NOTICE_FILE = system_update.NOTICE_FILE
NOTIFIER = auto_update.NOTIFIER
REBOOT_COMMAND = ("systemctl", "reboot")

TITLE = "System updates installed"
BODY = "Restart the computer when convenient to use the new kernel."
BUTTON = "Restart"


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


def mark(release: str, path: Path | None = None) -> bool:
    """Record that this user was shown the notice for `release`; False when another notifier did it first."""

    path = path or seen_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_name(path.name + ".lock"), "w", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            seen = load_seen(path)
            if seen.get("notified") == release:
                return False
            seen["notified"] = release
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
    """Restart the computer when the user presses the notification button (no pkexec; logind allows the active user)."""

    try:
        subprocess.run(list(REBOOT_COMMAND), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def notify(*, notice_path: Path | None = None, seen_path: Path | None = None) -> int:
    """`caramos-ota-notifier --reboot-notice`: show the restart notification once for the new kernel release."""

    release = pending(notice_path=notice_path, seen_path=seen_path)
    if not release or not mark(release, path=seen_path):
        return 0
    title, body, button = notification_texts()
    auto_update.show_notification(title, body, button, reboot)
    return 0


def at_login(*, notice_path: Path | None = None, seen_path: Path | None = None) -> None:
    """The login autostart: start `--reboot-notice` on its own when a new kernel has not been told yet."""

    if not pending(notice_path=notice_path, seen_path=seen_path):
        return
    try:
        subprocess.Popen([NOTIFIER, "--reboot-notice"], start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass
