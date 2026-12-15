"""CaramOS Cinnamon: four programs that waited in the background from login no longer do, as on the Xfce edition.

Measured on the 4 GB Cinnamon test VM (CaramOS 1.5.4), 3 minutes after login with nothing open (PSS):

- Linux Mint's System Reports tray icon, mintreport-tray (about 30 MiB). The Xfce edition stopped it on 2026-11-19
  (migration 20261119100200). System Reports stays in the menu.
- The Bluetooth tray applet, blueman-applet (about 25 MiB), also on computers without Bluetooth, like most school
  and office desktops. Linux Mint's Cinnamon has no Bluetooth part of its own: this applet is the tray icon, and
  Blueman's manager and adapters windows open from the menu. It now starts only where there is an adapter at login,
  through the same wrapper as on Xfce. A dongle plugged in later gets the icon at the next login.
- Flameshot (about 26 MiB). Super+Shift+S runs `flameshot gui`, which takes the screenshot by itself; copying it
  starts Flameshot through D-Bus, which keeps the picture on the clipboard and then stays, with its tray icon, until
  the user logs out. Print Screen runs caramos-print-screen and never needed it. CaramOS put Flameshot's autostart
  entry in /etc/skel, so it is in each user's ~/.config/autostart.
- cinnamon-killer-daemon (about 17 MiB), which restarts Cinnamon on Ctrl+Alt+Esc. The owner, 2026-12-13: hardly
  anyone knows it, and whoever has a frozen desktop restarts the computer.

How, with system files CaramOS owns; no file of a Mint package is changed:

- System Reports and Flameshot are switched off in each user's ~/.config/autostart and in /etc/skel, with
  X-GNOME-Autostart-enabled=false, which is what the switch of Cinnamon's Startup Applications writes: it still lists
  them, switched off, and switching one on works. For System Reports that is a copy of the package's entry, made only
  where the user has no entry of that name (one there is the user's own choice). Switching it on again makes the copy
  equal to the package's entry, so Startup Applications deletes it. A switched-off copy in /etc/xdg/xdg-cinnamon/
  autostart would not do: Startup Applications compares the user's change with the last system folder that has the
  entry (/etc/xdg/autostart), finds them equal and tries to delete the copy, which a user cannot (PermissionError,
  seen on the test VM), so the switch would never turn on. Flameshot's entry is changed only while its Exec line is
  still CaramOS's.
- Blueman gets a copy that runs the wrapper in /etc/xdg/xdg-cinnamon/autostart, which Cinnamon sessions read before
  /etc/xdg/autostart (XDG_CONFIG_DIRS), as migrations 20261010120100 and 20261213170000 do, and in
  /etc/xdg/xdg-cinnamon2d/autostart for the "Cinnamon (Software Rendering)" session (Xsession.d/60x11-common_xdg_path
  puts /etc/xdg/xdg-$DESKTOP_SESSION first). The wrapper looks for an adapter once a second for up to 10 seconds, as
  one can show up a few seconds after an automatic login (migration 20261215220000, which gives Xfce the same).
  Startup Applications lists it switched on; switching it off and on again writes the user's own copy that runs
  blueman-applet directly.
- cinnamon-killer-daemon is not an autostart entry: it is a RequiredComponents of cinnamon.session and
  cinnamon2d.session. cinnamon-session looks for a required component's desktop file in the autostart folders first
  (csm_util_find_desktop_file_for_app_name with autostart_first), so a cinnamon-killer-daemon.desktop with Hidden=true
  in /etc/xdg/xdg-cinnamon/autostart (xdg-cinnamon2d for cinnamon2d.session) is the one it reads. A disabled app is
  skipped at start ("Skipping disabled app"), and the session neither waits for it nor reports a failure. The entry
  has NoDisplay=true, like the package's, so Startup Applications does not list it. Removing the files brings
  Ctrl+Alt+Esc back.

Homes are those of /etc/skel and of the users with a uid from 1000, a login shell and a home under /home
(20261010120100's _desktop_users); others are not touched. A home without ~/.config gets nothing (logged); a missing
~/.config/autostart is made for the System Reports copy. --dry-run writes nothing.

Nothing that runs now is stopped: the programs go from the next login, and nothing on screen changes now, so an
automatic update may run it at any time (unattended "anytime").
"""

from __future__ import annotations

import importlib
import os
import stat
from collections.abc import Callable
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = ("Cinnamon sessions no longer start System Reports, Flameshot and cinnamon-killer-daemon at login, and "
               "the Bluetooth applet only on computers with Bluetooth")

lighten = importlib.import_module("caramos_ota_update.migrations.20261010120100_lighten_desktop_session.migration")
xfce = importlib.import_module("caramos_ota_update.migrations.20261119100200_lighten_xfce_session.migration")
wait = importlib.import_module("caramos_ota_update.migrations.20261215220000_bluetooth_waits_flameshot_dbus.migration")

CINNAMON_AUTOSTART = lighten.CINNAMON_AUTOSTART
# Xsession.d/60x11-common_xdg_path puts /etc/xdg/xdg-$DESKTOP_SESSION first in XDG_CONFIG_DIRS: "cinnamon" for
# Cinnamon, "cinnamon2d" for Cinnamon (Software Rendering).
CINNAMON_AUTOSTART_DIRS = (CINNAMON_AUTOSTART, Path("/etc/xdg/xdg-cinnamon2d/autostart"))
SYSTEM_AUTOSTART = lighten.SYSTEM_AUTOSTART
ENABLED_KEY = "X-GNOME-Autostart-enabled"

MINTREPORT = "mintreport.desktop"
MINTREPORT_EXEC = "Exec=mintreport-tray"
MINTREPORT_COMMENT = (
    f"CaramOS (caramos-ota): a copy of {SYSTEM_AUTOSTART / MINTREPORT}, switched off as Startup Applications",
    "does it. The System Reports tray icon (~30 MiB) does not start at login; System Reports is in the menu.",
    "Switching it on again in Startup Applications removes this file.",
)

BLUEMAN = xfce.BLUEMAN
BLUEMAN_WRAPPER = xfce.BLUEMAN_WRAPPER  # the same path as on Xfce
# The wrapper that waits up to 10 s for a late adapter; 20261215220000 gives Xfce's wrapper the same text.
BLUEMAN_WRAPPER_SCRIPT = wait.BLUEMAN_WRAPPER_SCRIPT

FLAMESHOT_AUTOSTART = lighten.FLAMESHOT_AUTOSTART
AUTOSTART = FLAMESHOT_AUTOSTART.parent  # .config/autostart in a home
FLAMESHOT_EXECS = xfce.FLAMESHOT_EXECS
FLAMESHOT_COMMENT = (
    "CaramOS (caramos-ota): Flameshot does not wait in the background from login (~26 MiB). Super+Shift+S",
    "starts it when it is needed. Startup Applications can switch this on again.",
)

KILLER = "cinnamon-killer-daemon.desktop"
KILLER_ENTRY = """\
[Desktop Entry]
# CaramOS (caramos-ota): cinnamon-killer-daemon (~17 MiB, Ctrl+Alt+Esc restarts Cinnamon) does not start. It is a
# required component of cinnamon.session, and cinnamon-session reads this file before the cinnamon package's
# /usr/share/applications/cinnamon-killer-daemon.desktop; it skips a hidden one without waiting for it. Remove this
# file to have Ctrl+Alt+Esc again.
Type=Application
Name=Cinnamon Killer Daemon
Exec=cinnamon-killer-daemon
NoDisplay=true
Hidden=true
"""

SKEL = lighten.SKEL


def switched_off(original: str, execs: tuple[str, ...], comment: tuple[str, ...]) -> str:
    """The autostart entry `original` switched off as Cinnamon's Startup Applications does it.

    Its X-GNOME-Autostart-enabled=true line, if any, goes; `comment` and X-GNOME-Autostart-enabled=false end its
    [Desktop Entry] group. "" when its Exec line is not one of `execs` (someone changed it), it is already off, or it
    says Hidden.
    """

    lines = original.splitlines()
    if "[Desktop Entry]" not in lines:
        return ""
    start = lines.index("[Desktop Entry]") + 1
    end = next((index for index in range(start, len(lines)) if lines[index].startswith("[")), len(lines))
    group = lines[start:end]
    exec_lines = [line for line in group if line.startswith("Exec=")]
    if len(exec_lines) != 1 or exec_lines[0] not in execs:
        return ""
    keys = {line.split("=", 1)[0].strip(): line.split("=", 1)[1].strip() for line in group if "=" in line
            and not line.lstrip().startswith("#")}
    if "Hidden" in keys or keys.get(ENABLED_KEY, "true") != "true":
        return ""
    group = [line for line in group if not ("=" in line and line.split("=", 1)[0].strip() == ENABLED_KEY)]
    while group and not group[-1].strip():
        group.pop()
    spacing = [""] if end < len(lines) else []  # keep one empty line before the next group
    return "\n".join(lines[:start] + group + [f"# {line}" for line in comment] + [f"{ENABLED_KEY}=false"]
                     + spacing + lines[end:]) + "\n"


def blueman_override(original: str) -> str:
    """The package's entry, run through the wrapper that checks for an adapter, or "" if it is not as expected."""

    lines = original.splitlines()
    exec_lines = [index for index, line in enumerate(lines) if line.startswith("Exec=")]
    if "[Desktop Entry]" not in lines or len(exec_lines) != 1 or lines[exec_lines[0]] != "Exec=blueman-applet":
        return ""
    lines[exec_lines[0]] = f"Exec={BLUEMAN_WRAPPER}"
    index = lines.index("[Desktop Entry]") + 1
    lines[index:index] = [f"# CaramOS (caramos-ota): copy of {SYSTEM_AUTOSTART / BLUEMAN} started through",
                          f"# {BLUEMAN_WRAPPER}, which runs it only on a computer with Bluetooth."]
    return "\n".join(lines) + "\n"


def _rewrite(folder: int, name: str, content: str, uid: int, gid: int, mode: int) -> None:
    """Replace or create `name` in the folder `folder` in a single rename, owned by uid:gid with `mode`."""

    temporary = f".{name}.caramos-ota-{os.getpid()}"
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)
    try:
        with os.fdopen(handle, "wb") as output:
            output.write(content.encode("utf-8"))
            output.flush()
            os.fsync(output.fileno())
            os.fchown(output.fileno(), uid, gid)
            os.fchmod(output.fileno(), mode)
        os.rename(temporary, name, src_dir_fd=folder, dst_dir_fd=folder)
    except BaseException:
        try:
            os.unlink(temporary, dir_fd=folder)
        except OSError:
            pass
        raise


def _autostart_folder(home: Path, uid: int, create: bool) -> int:
    """A descriptor of <home>/.config/autostart, every folder owned by `uid` and opened without following a link.

    With `create`, a missing autostart folder in an existing ~/.config is made, owned by `uid` and the group of
    ~/.config.
    """

    try:
        return xfce._open_folder(home, AUTOSTART.parts, uid)
    except FileNotFoundError:
        if not create:
            raise
    config = xfce._open_folder(home, AUTOSTART.parts[:-1], uid)
    try:
        try:
            os.mkdir(AUTOSTART.name, 0o755, dir_fd=config)
            created = True
        except FileExistsError:
            created = False
        folder = os.open(AUTOSTART.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=config)
        if created:
            os.fchown(folder, uid, os.fstat(config).st_gid)
        elif os.fstat(folder).st_uid != uid:
            os.close(folder)
            raise PermissionError(f"{AUTOSTART.name} is not its user's")
        return folder
    finally:
        os.close(config)


def user_entry(home: Path, uid: int, name: str, change: Callable[[str | None], str], what: str,
               dry_run: bool = False) -> str:
    """Write <home>/.config/autostart/<name>, a file of `uid`: change(its text, or None when there is none).

    change returns the new text, or "" to leave the file as it is. It runs as root in the users' homes, so, as on Xfce
    (20261119100200), it follows no symbolic link and writes only a file of the user in folders of the user, in a
    single rename; an existing file keeps its owner and mode. Says what happened.
    """

    target = home / AUTOSTART / name
    try:
        folder = _autostart_folder(home, uid, create=change(None) != "" and not dry_run)
    except FileNotFoundError:
        if dry_run and change(None):
            return f"would stop {what} from starting at login: {target}"
        return f"no {target.parent}"
    except OSError as exc:
        return f"skip {target}: {exc.strerror or exc} (a symbolic link?)"
    try:
        try:
            handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=folder)
        except FileNotFoundError:
            handle = None
        except OSError as exc:
            return f"skip {target}: {exc.strerror} (a symbolic link?)"
        if handle is None:
            owner = os.fstat(folder)
            uid_gid_mode, text = (owner.st_uid, owner.st_gid, 0o644), None
        else:
            with os.fdopen(handle, "rb") as source:
                info = os.fstat(source.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != uid:
                    return f"skip {target}: not a file of its user"
                raw = source.read()
            uid_gid_mode = (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode))
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                return f"skip {target}: not UTF-8"
        new = change(text)
        if not new:
            return f"{target}: already off, or the user's own; left alone"
        if dry_run:
            return f"would stop {what} from starting at login: {target}"
        _rewrite(folder, name, new, *uid_gid_mode)
        return f"{what} no longer starts at login: {target}"
    finally:
        os.close(folder)


def switch_off_flameshot(home: Path, uid: int, dry_run: bool = False) -> str:
    """Switch off <home>/.config/autostart/flameshot.desktop, a file of `uid`, while it is CaramOS's."""

    return user_entry(home, uid, FLAMESHOT_AUTOSTART.name,
                      lambda text: switched_off(text, FLAMESHOT_EXECS, FLAMESHOT_COMMENT) if text else "",
                      "Flameshot", dry_run)


def switch_off_system_reports(home: Path, uid: int, original: str, dry_run: bool = False) -> str:
    """Put a switched-off copy of the package's System Reports entry in <home>/.config/autostart, unless the user
    has an entry of that name already (turned on or off by them)."""

    return user_entry(home, uid, MINTREPORT,
                      lambda text: switched_off(original, (MINTREPORT_EXEC,), MINTREPORT_COMMENT)
                      if text is None else "", "System Reports", dry_run)


def run(context: MigrationContext, system_autostart: Path = SYSTEM_AUTOSTART,
        cinnamon_autostart: tuple[Path, ...] = CINNAMON_AUTOSTART_DIRS, blueman_wrapper: Path = BLUEMAN_WRAPPER,
        homes: list[tuple[Path, int]] | None = None) -> None:
    original = system_autostart / BLUEMAN
    if original.is_file():
        override = blueman_override(original.read_text(encoding="utf-8"))
        if override:
            lighten._write(context, blueman_wrapper, BLUEMAN_WRAPPER_SCRIPT, 0o755)
            for directory in cinnamon_autostart:
                lighten._write(context, directory / BLUEMAN, override)
        else:
            context.log(f"{original} has an unexpected Exec line; left alone")
    else:
        context.log(f"no {original}")
    for directory in cinnamon_autostart:
        lighten._write(context, directory / KILLER, KILLER_ENTRY)
    if homes is None:
        homes = [(SKEL, 0)] + [(Path(info.pw_dir), info.pw_uid) for info in lighten._desktop_users()]
    original = system_autostart / MINTREPORT
    mintreport = original.read_text(encoding="utf-8") if original.is_file() else ""
    if not mintreport:
        context.log(f"no {original}")
    elif not switched_off(mintreport, (MINTREPORT_EXEC,), MINTREPORT_COMMENT):
        context.log(f"{original} is not as expected; left alone")
        mintreport = ""
    for home, uid in homes:
        try:
            context.log(switch_off_flameshot(home, uid, dry_run=context.dry_run))
            if mintreport:
                context.log(switch_off_system_reports(home, uid, mintreport, dry_run=context.dry_run))
        except OSError as exc:
            context.log(f"could not change {home / AUTOSTART}: {exc}")
