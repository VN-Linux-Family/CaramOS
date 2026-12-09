"""A place to see and cancel print jobs: Print Queue in the menu, and on Cinnamon a printer on the panel while
something prints (ticket H-1251).

A job sent to a printer that is switched off or not connected waits in that printer's queue, also after the same
document went to another printer, and nothing on the screen says so. Linux Mint's print queue icon
(system-config-printer-applet) does not run on CaramOS: Cinnamon shows print notifications itself, and the Xfce
edition leaves the icon out to save memory (migration 20261119100200). Printers shows one printer's queue at a time,
behind a right-click on the printer.

- Both editions: Print Queue in the menu (caramos-print-queue, this package): every job of every printer in one
  window, system-config-printer's own job list, with Cancel, Hold, Release and Move To another printer. Nothing waits
  in the background for it.
- Cinnamon: the CaramOS Print Queue applet (caramos-printers@caramos, this package) on the panel that holds Feedback &
  Help, right after the system tray. It shows only while there are print jobs, a printer and their number, and a
  click opens Print Queue. Cinnamon 6.6's own printers applet lists the jobs in its menu from lpstat output it reads
  wrongly (each entry shows the whole queue). CaramOS's system defaults (/etc/dconf/db/local.d/01-caramos-task17-panel,
  the ISO's file) get the applet, and each user's panel through gsettings, as migration 20261124100000_show_desktop_button
  adds its corner bar. When that place is taken, the applets after it on the panel move one place on, as Cinnamon's
  Applets settings do; Cinnamon reloads those.

The instance number of the new applet comes after every number on the panel, and next-applet-id after it: CaramOS's
panels were set with ids 0 to 9 while next-applet-id stayed 0, so an applet added in Applets settings got the number
of one already there (0 is the Control Center's), and Cinnamon finds applets by that number.

A panel with a printers applet already (CaramOS's or Cinnamon's), and one without Feedback & Help (someone changed it
by hand), stays as it is. Cinnamon 6.6 crashes when the system dconf database is rebuilt under a running session:
with someone logged in, `dconf update` waits for the next start (deferred.dconf_update_at_next_start).

An automatic update runs it while people work ("unattended": "anytime"): the panel of a user who is logged in
changes at their next login, before Cinnamon starts (deferred.wait_for_login, LOGIN_ACTIONS), so no applet reloads
under them. Print Queue is in the menu at once.
"""

from __future__ import annotations

import ast
import importlib
import re
from pathlib import Path

from caramos_ota_update import deferred, look
from caramos_ota_update.context import MigrationContext
from caramos_ota_update.desktop import CINNAMON, current_desktop

DESCRIPTION = "Print Queue in the menu; on Cinnamon, a printer on the panel while something prints"
MIGRATION = Path(__file__).resolve().parent.name
# The step a logged-in user's next login runs after an automatic update (LOGIN_ACTIONS, at the end).
CINNAMON_STEP = "printers-applet"

help_applet = importlib.import_module("caramos_ota_update.migrations.20261012180000_add_help_applet.migration")

PRINTERS = "caramos-printers@caramos"
# Applets that show print jobs already: a panel with one of them gets no other.
SHOWS_JOBS = (PRINTERS, "printers@cinnamon.org")
SYSTRAY = "systray@cinnamon.org"
HELP = help_applet.APPLET_UUID
PRINTERS_DIR = Path("/usr/share/cinnamon/applets") / PRINTERS
PANEL_DCONF_FILE = help_applet.PANEL_DCONF_FILE


def _parse(enabled_applets: str) -> tuple[str, list[str], list[list[str]]] | None:
    value = enabled_applets.strip()
    if value.startswith("@as "):
        value = value[4:].lstrip()
    try:
        parsed = ast.literal_eval(value)
    except (SyntaxError, ValueError):
        return None
    if not isinstance(parsed, list) or any(not isinstance(entry, str) for entry in parsed):
        return None
    entries = [entry.split(":") for entry in parsed]
    if any(len(parts) < 4 for parts in entries):
        return None
    return value, parsed, entries


def next_id(enabled_applets: str) -> int | None:
    """The instance number after every one in enabled-applets (Cinnamon's next-applet-id); None when its format is
    unknown."""

    found = _parse(enabled_applets)
    if found is None:
        return None
    return max((int(parts[4]) for parts in found[2] if len(parts) >= 5 and parts[4].isdigit()), default=-1) + 1


def add_printers(enabled_applets: str) -> str | None:
    """enabled-applets with the printers applet right after the system tray in the right zone of the panel that holds
    Feedback & Help (first in that zone without a tray).

    The value comes back as it is when a panel has a printers applet already or no panel holds Feedback & Help, and
    None when its format is unknown. Entries are panel:zone:position:uuid:instance. When the position is taken, the
    applets from it on move one place on, as Cinnamon's Applets settings do.
    """

    found = _parse(enabled_applets)
    if found is None:
        return None
    value, parsed, entries = found
    if any(parts[3] in SHOWS_JOBS for parts in entries):
        return value
    helper = next((parts for parts in entries if parts[3] == HELP and parts[1] == "right"), None)
    if helper is None:
        return value
    panel = helper[0]

    def in_zone(parts: list[str]) -> bool:
        return parts[0] == panel and parts[1] == "right"

    zone = [parts for parts in entries if in_zone(parts)]
    if any(not parts[2].isdigit() for parts in zone):
        return None
    tray = next((index for index, parts in enumerate(entries) if in_zone(parts) and parts[3] == SYSTRAY), None)
    position = int(entries[tray][2]) + 1 if tray is not None else 0
    taken = any(int(parts[2]) == position for parts in zone)
    applets = [":".join([*parts[:2], str(int(parts[2]) + 1), *parts[3:]])
               if taken and in_zone(parts) and int(parts[2]) >= position else entry
               for entry, parts in zip(parsed, entries)]
    new = f"{panel}:right:{position}:{PRINTERS}:{next_id(value)}"
    # Next to the system tray in the list too (or before the zone's first applet), where someone reading it looks.
    at = tray + 1 if tray is not None else next(index for index, parts in enumerate(entries) if in_zone(parts))
    applets.insert(at, new)
    return f"[{', '.join(repr(item) for item in applets)}]"


def updated_defaults(source: str) -> str | None:
    """The panel defaults file with the printers applet and a next-applet-id after it; None when it has no
    enabled-applets to add to."""

    lines = source.splitlines()
    section = None
    applets_at = None
    next_at = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if section is not None:
                break
            if stripped == f"[{help_applet.CINNAMON_SECTION}]":
                section = index
            continue
        if section is None:
            continue
        if stripped.startswith("enabled-applets="):
            applets_at = index
        elif re.match(r"next-applet-id\s*=", stripped):
            next_at = index
    if applets_at is None:
        return None
    updated = add_printers(lines[applets_at].split("=", 1)[1])
    if updated is None:
        return None
    lines[applets_at] = f"enabled-applets={updated}"
    wanted = next_id(updated)
    if next_at is None:
        lines.insert(applets_at + 1, f"next-applet-id={wanted}")
    else:
        current = lines[next_at].split("=", 1)[1].strip()
        if not current.isdigit() or int(current) < wanted:
            lines[next_at] = f"next-applet-id={wanted}"
    return "\n".join(lines) + "\n"


def cinnamon_defaults(context: MigrationContext, users: list[tuple[str, int, Path]],
                      path: Path = PANEL_DCONF_FILE) -> None:
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        context.log(f"no panel defaults at {path}; leave them as they are")
        return
    updated = updated_defaults(source)
    if updated is None or updated == source:
        context.log(f"{path}: the printers applet is there already, or the panel is not CaramOS's; left alone")
        return
    context.write_file_if_changed(path, updated)
    if context.dry_run:
        return
    logged_in = [username for username, uid, _home in users if help_applet._session_bus(uid).exists()]
    if logged_in:
        context.log(f"{', '.join(logged_in)} logged in")
        deferred.dconf_update_at_next_start(context)
    else:
        context.run_command(["dconf", "update"], allow_fail=True)


def printers_for(gsettings, log, username: str) -> None:
    """The printers applet on the user's panel, and next-applet-id after every applet there; gsettings(args) runs
    gsettings as the user."""

    current = gsettings(["get", "org.cinnamon", "enabled-applets"])
    if current.returncode != 0:
        log(f"warning: could not read the panel of {username}: {current.stderr.strip()}")
        return
    updated = add_printers(current.stdout)
    if updated is None:
        log(f"warning: unexpected panel applets for {username}; leave the panel as it is")
        return
    if updated == current.stdout.strip().removeprefix("@as ").lstrip():
        log(f"the printers applet is on the panel of {username} already, or it has no Feedback & Help")
    else:
        result = gsettings(["set", "org.cinnamon", "enabled-applets", updated])
        if result.returncode != 0:
            log(f"warning: could not add the printers applet for {username}: {result.stderr.strip()}")
            return
        log(f"the panel of {username} shows a printer while something prints")
    wanted = next_id(updated)
    shown = gsettings(["get", "org.cinnamon", "next-applet-id"])
    value = shown.stdout.strip().split()[-1] if shown.returncode == 0 and shown.stdout.strip() else ""
    if value.isdigit() and int(value) >= wanted:
        return
    result = gsettings(["set", "org.cinnamon", "next-applet-id", str(wanted)])
    if result.returncode != 0:
        log(f"warning: could not set next-applet-id of {username}: {result.stderr.strip()}")
    else:
        log(f"next-applet-id of {username}: {value or '?'} -> {wanted}")


def cinnamon_user(context: MigrationContext, username: str, uid: int, home: Path) -> None:
    env = help_applet._user_environment(username, uid, home)
    printers_for(lambda args: help_applet._gsettings(username, env, args), context.log, username)


def run_cinnamon(context: MigrationContext) -> None:
    if not (PRINTERS_DIR / "applet.js").is_file():
        context.log(f"{PRINTERS_DIR} is missing; the panel is left as it is")
        return
    users = help_applet._desktop_users()
    cinnamon_defaults(context, users)
    if context.dry_run:
        context.log("add the printers applet to the panel of every Cinnamon user")
        return
    for username, uid, home in users:
        if look.keeps_custom_look(context, username, home):
            continue
        if deferred.wait_for_login(context, MIGRATION, CINNAMON_STEP, username, uid):
            continue
        cinnamon_user(context, username, uid, home)


def run(context: MigrationContext, desktop: str | None = None) -> None:
    desktop = current_desktop() if desktop is None else desktop
    if desktop == CINNAMON:
        run_cinnamon(context)
    else:
        context.log(f"desktop {desktop}: Print Queue is in the menu; no panel applet to add")


# The next login, after an automatic update ----------------------------------------------------------------------

def printers_at_login(session: deferred.Session) -> None:
    """Cinnamon: the printers applet, before Cinnamon starts."""

    if session.desktop == CINNAMON:
        printers_for(lambda args: session.gsettings(*args), session.log, session.username)


LOGIN_ACTIONS = {CINNAMON_STEP: look.unless_custom_look(printers_at_login)}
