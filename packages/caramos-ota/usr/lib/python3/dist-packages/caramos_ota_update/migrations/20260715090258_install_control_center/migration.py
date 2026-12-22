"""Timestamp migration for 1.0.13: install CaramOS Control Center applet.

An automatic update runs it while people work ("unattended": "anytime", since 1.5.4.2: computers still on 1.0.x
had to restart with the network up to get it). Cinnamon 6.6 crashes when the system dconf database is rebuilt under
a running session, so with someone logged in `dconf update` waits for the next start
(deferred.dconf_update_at_next_start), and the panel of a user who is logged in changes at their next login, before
Cinnamon starts (deferred.wait_for_login, LOGIN_ACTIONS). Accounts that are not logged in, and every account in an
update from the Update Center, change at once as before.
"""

from __future__ import annotations

import ast
import json
import os
import pwd
import shutil
import subprocess
import tempfile
from pathlib import Path

from caramos_ota_update import deferred, look
from caramos_ota_update.context import MigrationContext
from caramos_ota_update.desktop import CINNAMON

DESCRIPTION = "Install CaramOS Control Center Cinnamon applet"
MIGRATION = Path(__file__).resolve().parent.name
# The step a logged-in user's next login runs after an automatic update (LOGIN_ACTIONS, at the end).
LOGIN_STEP = "control-center"

APPLET_UUID = "caramos-control-center@caramos"
REPLACED_APPLET_UUIDS = frozenset(
    {
        "network@cinnamon.org",
        "sound@cinnamon.org",
        "power@cinnamon.org",
    }
)
SOURCE_APPLET_DIR = Path("/usr/share/caramos-ota/applets") / APPLET_UUID
TARGET_APPLET_DIR = Path("/usr/share/cinnamon/applets") / APPLET_UUID
REQUIRED_APPLET_FILES = ("applet.js", "metadata.json", "stylesheet.css")
PANEL_DCONF_FILE = Path("/etc/dconf/db/local.d/01-caramos-task17-panel")
CINNAMON_SECTION = "org/cinnamon"
DEFAULT_ENABLED_APPLETS = (
    "['panel1:left:0:Cinnamenu@json:0', "
    "'panel1:center:0:grouped-window-list@cinnamon.org:1', "
    "'panel1:right:0:systray@cinnamon.org:2', "
    "'panel1:right:1:notifications@cinnamon.org:5', "
    "'panel1:right:2:calendar@cinnamon.org:7', "
    "'panel1:right:3:caramos-control-center@caramos:0']"
)


def _validate_applet(directory: Path) -> None:
    if not directory.is_dir():
        raise RuntimeError(f"applet source directory not found: {directory}")
    if directory.is_symlink():
        raise RuntimeError(f"applet source must not be a symlink: {directory}")

    for name in REQUIRED_APPLET_FILES:
        path = directory / name
        if not path.is_file() or path.is_symlink():
            raise RuntimeError(f"applet source requires regular file: {path}")

    try:
        metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"cannot read applet metadata: {exc}") from exc
    if not isinstance(metadata, dict) or metadata.get("uuid") != APPLET_UUID:
        raise RuntimeError(f"applet metadata UUID must be {APPLET_UUID!r}")


def _clear_directory(directory: Path) -> None:
    for child in directory.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


def _copy_directory_contents(source: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for child in source.iterdir():
        destination = target / child.name
        if child.is_dir() and not child.is_symlink():
            shutil.copytree(child, destination)
        else:
            shutil.copy2(child, destination, follow_symlinks=False)


def _install_applet(context: MigrationContext) -> None:
    _validate_applet(SOURCE_APPLET_DIR)
    TARGET_APPLET_DIR.parent.mkdir(parents=True, exist_ok=True)
    if TARGET_APPLET_DIR.is_symlink():
        raise RuntimeError(f"applet target must not be a symlink: {TARGET_APPLET_DIR}")
    if TARGET_APPLET_DIR.exists() and not TARGET_APPLET_DIR.is_dir():
        raise RuntimeError(f"applet target must be a directory: {TARGET_APPLET_DIR}")

    staging_root = Path(tempfile.mkdtemp(prefix=f".{APPLET_UUID}.", dir=TARGET_APPLET_DIR.parent))
    staging_dir = staging_root / APPLET_UUID
    backup_dir = staging_root / "previous"
    target_existed = TARGET_APPLET_DIR.exists()
    try:
        shutil.copytree(SOURCE_APPLET_DIR, staging_dir)
        _validate_applet(staging_dir)
        if target_existed:
            shutil.copytree(TARGET_APPLET_DIR, backup_dir, symlinks=True)

        TARGET_APPLET_DIR.mkdir(parents=True, exist_ok=True)
        try:
            _clear_directory(TARGET_APPLET_DIR)
            _copy_directory_contents(staging_dir, TARGET_APPLET_DIR)
            _validate_applet(TARGET_APPLET_DIR)
        except Exception:
            _clear_directory(TARGET_APPLET_DIR)
            if target_existed:
                _copy_directory_contents(backup_dir, TARGET_APPLET_DIR)
            else:
                TARGET_APPLET_DIR.rmdir()
            raise
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)

    context.log(f"installed Cinnamon applet: {TARGET_APPLET_DIR}")


def _user_environment(username: str, uid: int, home: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "USER": username,
            "LOGNAME": username,
        }
    )

    runtime_dir = Path(f"/run/user/{uid}")
    if runtime_dir.is_dir() and (runtime_dir / "bus").exists():
        env.update(
            {
                "DISPLAY": os.environ.get("DISPLAY", ":0"),
                "XAUTHORITY": str(home / ".Xauthority"),
                "XDG_RUNTIME_DIR": str(runtime_dir),
                "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime_dir}/bus",
            }
        )
    else:
        env.pop("DBUS_SESSION_BUS_ADDRESS", None)

    return env


def _desktop_users() -> list[tuple[str, int, Path]]:
    users: list[tuple[str, int, Path]] = []
    for user_info in pwd.getpwall():
        if user_info.pw_uid < 1000 or user_info.pw_dir in ("", "/nonexistent"):
            continue
        home = Path(user_info.pw_dir)
        if not home.is_dir():
            continue
        users.append((user_info.pw_name, user_info.pw_uid, home))
    return sorted(users, key=lambda item: item[1])


def _run_gsettings(user: str, env: dict[str, str], args: list[str]) -> subprocess.CompletedProcess[str]:
    command = ["runuser", "-u", user, "--"]
    if "DBUS_SESSION_BUS_ADDRESS" not in env:
        command.extend(["dbus-run-session", "--"])
    command.extend(["gsettings", *args])
    return subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def _update_blueman_plugins(plugin_list: str) -> str | None:
    """Disable only Blueman's tray icon while preserving all other plugins."""

    value = plugin_list.strip()
    if value.startswith("@as "):
        value = value[4:].lstrip()
    try:
        parsed = ast.literal_eval(value)
    except (SyntaxError, ValueError):
        return None
    if not isinstance(parsed, list) or any(not isinstance(entry, str) for entry in parsed):
        return None
    for plugin in ("ShowConnected", "StatusIcon"):
        disabled = f"!{plugin}"
        if disabled not in parsed:
            parsed.append(disabled)
    return f"[{', '.join(repr(entry) for entry in parsed)}]"


def _update_enabled_applets(enabled_applets: str) -> str | None:
    """Replace redundant stock indicators with Control Center atomically.

    Existing entries keep their text, order, and position fields. Both the
    four-field and five-field Cinnamon formats are accepted; unknown top-level
    list formats are rejected without changing user settings.
    """

    value = enabled_applets.strip()
    if not value.startswith("[") or not value.endswith("]"):
        return None

    try:
        parsed = ast.literal_eval(value)
    except (SyntaxError, ValueError):
        return None
    if not isinstance(parsed, list) or any(not isinstance(entry, str) for entry in parsed):
        return None

    inner = value[1:-1].strip()
    if inner and not parsed:
        return None

    entries: list[str] = []
    has_control_center = False
    for entry in parsed:
        parts = entry.split(":", 4)
        uuid = parts[3] if len(parts) >= 4 else None
        if uuid in REPLACED_APPLET_UUIDS:
            continue
        entries.append(entry)
        if uuid == APPLET_UUID:
            has_control_center = True

    if not has_control_center:
        positions = [
            int(parts[2])
            for entry in entries
            for parts in [entry.split(":", 4)]
            if len(parts) >= 4
            and parts[0] == "panel1"
            and parts[1] == "right"
            and parts[2].isdigit()
        ]
        next_position = max(positions, default=-1) + 1
        entries.append(f"panel1:right:{next_position}:{APPLET_UUID}:0")

    quoted = [repr(entry) for entry in entries]
    return f"[{', '.join(quoted)}]"


def _updated_dconf_text(source: str) -> str:
    """Update Control Center defaults while preserving unrelated config."""

    lines = source.splitlines()
    section_start = None
    section_end = len(lines)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped == f"[{CINNAMON_SECTION}]":
            section_start = index
            continue
        if section_start is not None and index > section_start and stripped.startswith("[") and stripped.endswith("]"):
            section_end = index
            break

    if section_start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend((f"[{CINNAMON_SECTION}]", f"enabled-applets={DEFAULT_ENABLED_APPLETS}"))
        return "\n".join(lines) + "\n"

    key_index = None
    for index in range(section_start + 1, section_end):
        if lines[index].strip().startswith("enabled-applets="):
            key_index = index
            break
    if key_index is None:
        lines.insert(section_end, f"enabled-applets={DEFAULT_ENABLED_APPLETS}")
        return "\n".join(lines) + "\n"

    current = lines[key_index].split("=", 1)[1].strip()
    updated = _update_enabled_applets(current)
    if updated is None:
        raise RuntimeError(f"unexpected enabled-applets format in {PANEL_DCONF_FILE}")
    lines[key_index] = f"enabled-applets={updated}"
    return "\n".join(lines) + "\n"


def _atomic_write_text(path: Path, content: str, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, staging_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    os.close(descriptor)
    staging = Path(staging_name)
    try:
        staging.write_text(content, encoding="utf-8")
        staging.chmod(mode)
        os.replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)


def _update_system_defaults(context: MigrationContext) -> bool:
    if PANEL_DCONF_FILE.is_symlink():
        raise RuntimeError(f"dconf defaults must not be a symlink: {PANEL_DCONF_FILE}")
    if PANEL_DCONF_FILE.exists() and not PANEL_DCONF_FILE.is_file():
        raise RuntimeError(f"dconf defaults must be a regular file: {PANEL_DCONF_FILE}")
    source = PANEL_DCONF_FILE.read_text(encoding="utf-8") if PANEL_DCONF_FILE.exists() else ""
    updated = _updated_dconf_text(source)
    if updated == source:
        context.log("Control Center already enabled in system dconf defaults")
        return False
    context.log(f"enable Control Center in system dconf defaults: {PANEL_DCONF_FILE}")
    if not context.dry_run:
        mode = PANEL_DCONF_FILE.stat().st_mode & 0o777 if PANEL_DCONF_FILE.exists() else 0o644
        _atomic_write_text(PANEL_DCONF_FILE, updated, mode)
    return True


def apply_for(gsettings, log, username: str) -> None:
    """The Control Center on the user's panel and no Blueman tray icon; gsettings(args) runs gsettings as the user."""

    current = gsettings(["get", "org.cinnamon", "enabled-applets"])
    if current.returncode != 0:
        log(f"warning: could not read Cinnamon applets for {username}: {current.stderr.strip()}")
    else:
        updated_applets = _update_enabled_applets(current.stdout)
        if updated_applets is None:
            log(f"warning: unexpected enabled-applets format for {username}; skip Control Center panel update")
        elif updated_applets == current.stdout.strip():
            log(f"kept existing Control Center panel layout for user: {username}")
        else:
            result = gsettings(["set", "org.cinnamon", "enabled-applets", updated_applets])
            if result.returncode == 0:
                log(f"enabled Control Center and removed redundant network, sound, and power applets for: {username}")
            else:
                log(f"warning: could not update Control Center panel for {username}: {result.stderr.strip()}")

    plugins = gsettings(["get", "org.blueman.general", "plugin-list"])
    if plugins.returncode != 0:
        log(f"warning: could not read Blueman plugins for {username}: {plugins.stderr.strip()}")
        return
    updated_plugins = _update_blueman_plugins(plugins.stdout)
    if updated_plugins is None:
        log(f"warning: unexpected Blueman plugin-list format for {username}; keep current plugins")
        return
    if updated_plugins == plugins.stdout.strip():
        log(f"kept Blueman tray icon disabled for user: {username}")
        return
    result = gsettings(["set", "org.blueman.general", "plugin-list", updated_plugins])
    if result.returncode == 0:
        log(f"disabled redundant Blueman tray icon for user: {username}")
    else:
        log(f"warning: could not disable Blueman tray icon for {username}: {result.stderr.strip()}")


def _apply_to_user(context: MigrationContext, username: str, uid: int, home: Path) -> None:
    env = _user_environment(username, uid, home)
    apply_for(lambda args: _run_gsettings(username, env, args), context.log, username)


def run(context: MigrationContext) -> None:
    """Install and enable the CaramOS Control Center applet."""

    if context.dry_run:
        context.log(f"[dry-run] copy {SOURCE_APPLET_DIR} to {TARGET_APPLET_DIR}")
        _update_system_defaults(context)
        context.log("[dry-run] enable Control Center and remove redundant network, sound, and power applets for all desktop users")
        return

    _install_applet(context)
    users = _desktop_users()
    defaults_changed = _update_system_defaults(context)
    if defaults_changed:
        logged_in = [username for username, uid, _home in users if deferred.logged_in(uid)]
        if logged_in:
            context.log(f"{', '.join(logged_in)} logged in")
            deferred.dconf_update_at_next_start(context)
        else:
            context.run_command(["dconf", "update"], allow_fail=True)

    for username, uid, home in users:
        if look.keeps_custom_look(context, username, home):
            continue
        if deferred.wait_for_login(context, MIGRATION, LOGIN_STEP, username, uid):
            continue
        _apply_to_user(context, username, uid, home)


# The next login, after an automatic update ----------------------------------------------------------------------

def control_center_at_login(session: deferred.Session) -> None:
    """The Control Center on the panel, before Cinnamon starts."""

    if session.desktop == CINNAMON:
        apply_for(lambda args: session.gsettings(*args), session.log, session.username)


LOGIN_ACTIONS = {LOGIN_STEP: look.unless_custom_look(control_center_at_login)}
