"""The busy cursor turns evenly (ticket H-1269: "con trỏ chờ vừa quay vừa giật").

Bibata Modern Classic's busy cursors (wait, and progress: the arrow with a small disc) morph: the four slices of the
pinwheel grow, shrink and vanish into the black disc, which reads as a jerky spin on every computer. The package now
ships Bibata-Modern-Classic-CaramOS (usr/share/icons, made by tools/build-busy-cursor.py): the same theme, inheriting
every cursor from Bibata-Modern-Classic, except the two busy cursors, whose four quarters keep their size and turn at
one speed, at every size Bibata ships.

It becomes the cursor theme wherever Bibata-Modern-Classic is now, and nowhere else:
- CaramOS's defaults, files of the ISO that say Bibata-Modern-Classic: 99_caramos.gschema.override (Cinnamon, GTK,
  login screen; compiled again), /etc/dconf/db/local.d/00-caramos-theme (`dconf update` at once, or at the next start
  when someone is logged in: Cinnamon 6.6 crashes under it), /etc/lightdm/slick-greeter.conf (the login screen, also
  Xfce's lock screen), /usr/bin/caramos-theme-apply (Cinnamon's first-login script) and the Xfce edition's xsettings.xml.
- Every account whose cursor theme is still Bibata-Modern-Classic. Cinnamon: org.cinnamon.desktop.interface and
  org.gnome.desktop.interface cursor-theme (gsettings). Xfce: xsettings /Gtk/CursorThemeName of the account's own,
  in ~/.config/xfce4/xfconf (an account without a value of its own follows the defaults). An account that chose
  another cursor keeps it.

Nothing else looks different: the other cursors are Bibata's own. A logged-in desktop changes at once in an update from
the Update Center; in an automatic update it changes at the user's next login (deferred.wait_for_login), and accounts
that are not logged in change at once. Without Bibata-Modern-Classic (the ISO downloads it), nothing changes: the new
theme takes all its other cursors from it.

An account with a look chosen in CaramOS Looks keeps its cursor: the look set it (caramos_ota_update.look,
MIGRATIONS.md), and CaramOS Looks would take a cursor changed under it for one changed by hand.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

from caramos_ota_update import deferred, look
from caramos_ota_update.context import MigrationContext
from caramos_ota_update.desktop import CINNAMON, XFCE, current_desktop

DESCRIPTION = "The busy cursor turns evenly: Bibata-Modern-Classic-CaramOS replaces Bibata-Modern-Classic"

MIGRATION = Path(__file__).resolve().parent.name
LOGIN_STEP = "busy-cursor"
OLD = "Bibata-Modern-Classic"
NEW = "Bibata-Modern-Classic-CaramOS"
ICONS = Path("/usr/share/icons")

help_applet = importlib.import_module("caramos_ota_update.migrations.20261012180000_add_help_applet.migration")
clipboard = importlib.import_module("caramos_ota_update.migrations.20261120100000_clipboard_history.migration")

SCHEMAS = clipboard.SCHEMAS
OVERRIDE = clipboard.OVERRIDE
DCONF_DEFAULTS = Path("/etc/dconf/db/local.d/00-caramos-theme")
GREETER = Path("/etc/lightdm/slick-greeter.conf")
THEME_SCRIPT = Path("/usr/bin/caramos-theme-apply")
XFCE_DEFAULTS = Path("/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml")
USER_XSETTINGS = Path(".config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml")
GSETTINGS_KEYS = (("org.cinnamon.desktop.interface", "cursor-theme"), ("org.gnome.desktop.interface", "cursor-theme"))
XFCE_CHANNEL = "xsettings"
XFCE_PROPERTY = "/Gtk/CursorThemeName"

# The lines that name the cursor theme, in each file; the value is the only thing that changes.
_KEYFILE_LINE = re.compile(rf"^(\s*cursor-theme(?:-name)?\s*=\s*)'{OLD}'(\s*)$", re.M)
_GREETER_LINE = re.compile(rf"^(\s*cursor-theme-name\s*=\s*){OLD}(\s*)$", re.M)
_SCRIPT_LINE = re.compile(rf"^(\s*gsettings set org\.cinnamon\.desktop\.interface cursor-theme )'{OLD}'", re.M)
_XSETTINGS_LINE = re.compile(rf'^(\s*<property name="CursorThemeName" type="string" value="){OLD}("/>\s*)$', re.M)


def keyfile_updated(text: str) -> str:
    """A gschema override or dconf keyfile naming the new theme; "" when there is nothing to change."""

    new, count = _KEYFILE_LINE.subn(rf"\1'{NEW}'\2", text)
    return new if count else ""


def greeter_updated(text: str) -> str:
    new, count = _GREETER_LINE.subn(rf"\g<1>{NEW}\2", text)
    return new if count else ""


def script_updated(text: str) -> str:
    new, count = _SCRIPT_LINE.subn(rf"\1'{NEW}'", text)
    return new if count else ""


def xsettings_updated(text: str) -> str:
    new, count = _XSETTINGS_LINE.subn(rf"\g<1>{NEW}\2", text)
    return new if count else ""


def themes_installed(icons: Path = ICONS) -> bool:
    return (icons / NEW / "cursors" / "wait").is_file() and (icons / OLD / "cursors" / "left_ptr").exists()


def _update_file(context: MigrationContext, path: Path, updated) -> bool:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        context.log(f"no {path}")
        return False
    except (OSError, UnicodeDecodeError) as exc:
        context.log(f"warning: could not read {path}: {exc}")
        return False
    new = updated(text)
    if not new:
        context.log(f"{path}: no {OLD} cursor there; left alone")
        return False
    context.write_file_if_changed(path, new)
    return True


def update_defaults(context: MigrationContext, users: list[tuple[str, int, Path]]) -> None:
    if _update_file(context, OVERRIDE, keyfile_updated) and not context.dry_run:
        result = context.run_command(["glib-compile-schemas", str(SCHEMAS)], allow_fail=True)
        if result is None or result.returncode != 0:
            context.log(f"warning: glib-compile-schemas failed: {result.stderr.strip() if result is not None else ''}")
    if _update_file(context, DCONF_DEFAULTS, keyfile_updated) and not context.dry_run:
        logged_in = [username for username, uid, _home in users if deferred.logged_in(uid)]
        if logged_in:
            context.log(f"{', '.join(logged_in)} logged in")
            deferred.dconf_update_at_next_start(context)
        else:
            context.run_command(["dconf", "update"], allow_fail=True)
    _update_file(context, GREETER, greeter_updated)
    _update_file(context, THEME_SCRIPT, script_updated)
    _update_file(context, XFCE_DEFAULTS, xsettings_updated)


# Cinnamon -------------------------------------------------------------------------------------------------------

def switch_gsettings(gsettings, log, username: str) -> None:
    """The new theme in each cursor-theme key that still says Bibata-Modern-Classic; gsettings(args) runs gsettings
    as the user."""

    for schema, key in GSETTINGS_KEYS:
        current = gsettings(["get", schema, key])
        if current.returncode != 0:
            log(f"warning: could not read {schema} {key} of {username}: {current.stderr.strip()[:200]}")
            continue
        value = current.stdout.strip().strip("'\"")
        if value != OLD:
            log(f"{schema} {key} of {username}: {value or 'empty'}; left as it is")
            continue
        result = gsettings(["set", schema, key, NEW])
        if result.returncode == 0:
            log(f"{schema} {key} of {username}: {NEW}")
        else:
            log(f"warning: could not set {schema} {key} for {username}: {result.stderr.strip()[:200]}")


def cinnamon_user(context: MigrationContext, username: str, uid: int, home: Path) -> None:
    env = help_applet._user_environment(username, uid, home)
    switch_gsettings(lambda args: help_applet._gsettings(username, env, args), context.log, username)


# Xfce -----------------------------------------------------------------------------------------------------------

def switch_xfconf(run, log, username: str) -> None:
    """The new theme in the user's /Gtk/CursorThemeName when it says Bibata-Modern-Classic; run(args) runs a command
    as the user in their session."""

    current = run(["xfconf-query", "-c", XFCE_CHANNEL, "-p", XFCE_PROPERTY])
    value = current.stdout.strip() if current is not None and current.returncode == 0 else ""
    if value != OLD:
        log(f"cursor of {username}: {value or 'the default'}; left as it is")
        return
    result = run(["xfconf-query", "-c", XFCE_CHANNEL, "-p", XFCE_PROPERTY, "-s", NEW])
    if result is not None and result.returncode == 0:
        log(f"cursor of {username}: {NEW}")
    else:
        log(f"warning: could not set the cursor for {username}: "
            f"{result.stderr.strip()[:200] if result is not None else 'not run'}")


def xfce_user(context: MigrationContext, username: str, uid: int, home: Path,
              runtime_root: Path = clipboard.RUNTIME_ROOT) -> None:
    if clipboard._logged_in(uid, runtime_root):
        # xfconfd keeps the account's settings in memory: ask it, so it does not write the old value back.
        runtime = runtime_root / str(uid)
        env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "XDG_CONFIG_DIRS": clipboard.XFCE_CONFIG_DIRS,
               "XDG_RUNTIME_DIR": str(runtime), "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime}/bus"}
        switch_xfconf(lambda args: context.run_command(["runuser", "-u", username, "--", *args], allow_fail=True,
                                                       env=env),
                      context.log, username)
        return
    path = home / USER_XSETTINGS
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        context.log(f"cursor of {username}: the default")
        return
    except (OSError, UnicodeDecodeError) as exc:
        context.log(f"warning: could not read {path}: {exc}")
        return
    new = xsettings_updated(text)
    if not new:
        context.log(f"cursor of {username}: not {OLD} of their own; left as it is")
        return
    context.write_file_if_changed(path, new)


# Both -----------------------------------------------------------------------------------------------------------

def cursor_at_login(session: deferred.Session) -> None:
    """At the next login of a user who was logged in during an automatic update, before the desktop starts."""

    if session.desktop == CINNAMON:
        switch_gsettings(lambda args: session.gsettings(*args), session.log, session.username)
    elif session.desktop == XFCE:
        switch_xfconf(session.run, session.log, session.username)


LOGIN_ACTIONS = {LOGIN_STEP: look.unless_custom_look(cursor_at_login)}


def run(context: MigrationContext, desktop: str | None = None, icons: Path = ICONS) -> None:
    if not themes_installed(icons):
        context.log(f"{icons / NEW} or {icons / OLD} is missing: the cursor stays as it is")
        return
    desktop = current_desktop() if desktop is None else desktop
    users = help_applet._desktop_users()
    update_defaults(context, users)
    if desktop not in (CINNAMON, XFCE):
        context.log(f"desktop {desktop}: no account settings to change")
        return
    if context.dry_run:
        context.log(f"{NEW} for every account still on {OLD}")
        return
    for username, uid, home in users:
        if look.keeps_custom_look(context, username, home):
            continue
        if deferred.wait_for_login(context, MIGRATION, LOGIN_STEP, username, uid):
            continue
        if desktop == CINNAMON:
            cinnamon_user(context, username, uid, home)
        else:
            xfce_user(context, username, uid, home)
