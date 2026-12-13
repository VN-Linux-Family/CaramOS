"""CaramOS: Linux Mint's Update Manager no longer starts at login, and leaves the menu.

Measured on CaramOS 1.5.4.7 test VMs, just after login with no application open: the Update Manager tray
(mintUpdate, from the mintupdate 7.1.4 package of the Mint 22.3 repository) takes 45 MB on Xfce and 52 MB on Cinnamon
for the whole session. It also checks for updates 10 minutes after login and every 2 hours, and each check loads the
apt cache, which adds about 110 MB for about a minute.

It does not even do its job. On the same machines `apt list --upgradable` shows 523 pending updates (392 from
noble-security, a new kernel, Firefox) while Update Manager lists exactly one, mint-upgrade-info: its code hides every
other update until that priority package is installed. A computer where nobody opens Update Manager and installs it
gets no security update at all.

So CaramOS stops it and updates the system by itself in the background (the system-update job of caramos-ota).

IMPORTANT: this migration must ship in the same release as the system-update job. Without that job, hiding the tray
leaves the computer with no update path at all. Never ship it before.

What it does, with system files only. No file of the mintupdate package is edited, so package updates and dpkg
conffile questions (ticket H-1207) are never involved:

- A mintupdate.desktop with Hidden=true goes into /etc/xdg/caramos-xfce/autostart (Xfce sessions) and
  /etc/xdg/xdg-cinnamon/autostart (Cinnamon sessions). Both come before /etc/xdg in XDG_CONFIG_DIRS, so they win over
  the package's /etc/xdg/autostart/mintupdate.desktop, as migrations 20261010120100 and 20261119100200 already do. A
  user's own ~/.config/autostart/mintupdate.desktop still wins over both, so whoever turns it on in Session and
  Startup (or Startup Applications) keeps it.
- The menu entry is hidden by a copy of /usr/share/applications/mintupdate.desktop in /usr/local/share/applications,
  which comes before /usr/share in XDG_DATA_DIRS, with NoDisplay=true (an existing NoDisplay line is replaced). The
  package stays installed (mint-meta-core needs it) and the `mintupdate` command still works. If the package's file is
  not there, there is nothing to copy and this step is skipped. The copy is made again on every run, so it follows the
  package's file after an update.

The restart notice of the system updates (caramos-ota-reboot-notice.path, a systemd user unit enabled for every user)
is seen by a user service manager that is already running only after a reload: here each logged-in user's manager is
reloaded and the unit started, as migration 20261123100000 does for the automatic update notice, so someone who only
locks the screen and never logs out is told when a new kernel waits for a restart.

It never stops a running mintUpdate: killing it while it updates Flatpaks leaves a flatpak-update-worker that loops at
about 46% CPU (upstream issue #1041). The change applies from the next login, and nothing on screen changes now, so it
is safe at any time (unattended "anytime").
"""

from __future__ import annotations

import importlib
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = ("Linux Mint's Update Manager no longer starts at login (about 45 MB of memory) and leaves the menu; "
               "CaramOS installs the system updates itself")

MINTUPDATE = "mintupdate.desktop"
# Before /etc/xdg in an Xfce session's and a Cinnamon session's XDG_CONFIG_DIRS.
AUTOSTART_DIRS = (Path("/etc/xdg/caramos-xfce/autostart"), Path("/etc/xdg/xdg-cinnamon/autostart"))
APPLICATIONS = Path("/usr/share/applications")
LOCAL_APPLICATIONS = Path("/usr/local/share/applications")  # before /usr/share in XDG_DATA_DIRS

AUTOSTART_ENTRY = """\
[Desktop Entry]
# CaramOS (caramos-ota): hides /etc/xdg/autostart/mintupdate.desktop of the mintupdate package. The Update Manager
# tray (~45 MB) does not start at login; CaramOS installs the system updates in the background. Session and Startup
# can turn it on again.
Type=Application
Name=Update Manager
Exec=mintupdate-launcher
Hidden=true
"""
NO_DISPLAY_COMMENT = (
    f"CaramOS (caramos-ota): a copy of {APPLICATIONS / MINTUPDATE} that stays out of the menu. The package's file is",
    "not changed; Update Manager still opens with the `mintupdate` command.",
)

lighten = importlib.import_module("caramos_ota_update.migrations.20261010120100_lighten_desktop_session.migration")
files_new_menu = importlib.import_module("caramos_ota_update.migrations.20261118090000_files_new_menu.migration")

NOTICE_UNIT = "caramos-ota-reboot-notice.path"
NOTICE_UNIT_FILE = files_new_menu.TIMER_FILE.parent / NOTICE_UNIT


def without_display(original: str) -> str:
    """The desktop entry `original` with `NoDisplay=true` at the end of its [Desktop Entry] group.

    Any NoDisplay line of that group is replaced. "" when there is no [Desktop Entry] group.
    """

    lines = original.splitlines()
    if "[Desktop Entry]" not in lines:
        return ""
    start = lines.index("[Desktop Entry]") + 1
    end = next((index for index in range(start, len(lines)) if lines[index].startswith("[")), len(lines))
    group = [line for line in lines[start:end]
             if not (line.split("=", 1)[0].strip() == "NoDisplay" and "=" in line)]
    while group and not group[-1].strip():
        group.pop()
    spacing = [""] if end < len(lines) else []  # keep one empty line before the next group
    return "\n".join(lines[:start] + group + [f"# {line}" for line in NO_DISPLAY_COMMENT] + ["NoDisplay=true"]
                     + spacing + lines[end:]) + "\n"


def start_notice_unit(context: MigrationContext) -> None:
    """Reload each logged-in user's service manager and start the restart notice unit there."""

    if context.dry_run:
        context.log(f"start {NOTICE_UNIT} in the open sessions")
        return
    if not NOTICE_UNIT_FILE.exists():
        context.log(f"{NOTICE_UNIT_FILE} is missing; nothing to start")
        return
    for username, uid in files_new_menu._desktop_users():
        if not files_new_menu._user_manager_running(uid):
            continue
        reload = files_new_menu._systemctl(username, uid, "daemon-reload")
        start = files_new_menu._systemctl(username, uid, "start", NOTICE_UNIT) if reload.returncode == 0 else reload
        if start.returncode == 0:
            context.log(f"started {NOTICE_UNIT} for {username}")
        else:
            context.log(f"could not start {NOTICE_UNIT} for {username} ({start.stderr.strip()[:160]}); "
                        "it starts at the next login")


def run(context: MigrationContext, autostart_dirs: tuple[Path, ...] = AUTOSTART_DIRS,
        applications: Path = APPLICATIONS, local_applications: Path = LOCAL_APPLICATIONS) -> None:
    start_notice_unit(context)
    for directory in autostart_dirs:
        lighten._write(context, directory / MINTUPDATE, AUTOSTART_ENTRY)
    original = applications / MINTUPDATE
    if not original.is_file():
        context.log(f"no {original}; the menu entry stays as it is")
        return
    hidden = without_display(original.read_text(encoding="utf-8"))
    if not hidden:
        context.log(f"{original} is not as expected; the menu entry stays as it is")
        return
    lighten._write(context, local_applications / MINTUPDATE, hidden)
