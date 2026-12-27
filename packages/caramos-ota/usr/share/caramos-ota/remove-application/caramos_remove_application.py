"""The Start menu's "Uninstall" keeps what CaramOS needs: the Vietnamese input method above all (ticket H-1273).

Cinnamon's menu runs `cinnamon-remove-application FILE.desktop` for "Uninstall", a link to Mint's
mint-remove-application (package mint-common). That program removes the package of the menu entry, every package
that depends on it and the packages that are left unused, after one OK and the password. On CaramOS 1.5.4 a click on
"Uninstall" next to "Fcitx 5" took fcitx5-lotus, fcitx5, fcitx5-data, fcitx5-modules and libfcitx5core7: no more
Vietnamese typing, and nothing on screen said why.

Migration 20261215120000_start_menu_keeps_typing moves Mint's program aside with a local dpkg diversion (to
/usr/bin/mint-remove-application.distrib) and puts a small script in its place that runs this one. This one asks APT
what the removal would take, as Mint's program does, and refuses when any of it is locked in the App Center's list
(/usr/share/caramos-app-center/protected.json: the packages, their patterns and the session packages of every
desktop) or is Essential or Priority required, with one line that says why. Anything else goes on to Mint's program
unchanged, which shows its own list and asks.

The App Center's own removals do not come here: they plan and check with that same list themselves.

From 1.7.0 on, caramos-settings-common hides some menu entries with files of the same name in the folder each session
reads first (HIDING_FOLDERS). A person may have pinned such an entry before it was hidden, and "Uninstall" there means
the program, not the CaramOS package that hides its entry. So for these the entry in /usr/share/applications counts
(program_entry()), here and for Mint's program.

Some apps of the App Center are no package: an AppImage or an archive it put into /opt, with a menu entry it wrote. No
package has that entry, so Mint's program would offer to delete the entry alone, and the app would stay on the disk with
no way to open it. For these the App Center opens at the app's page, where its Remove button takes all of it away
(app_center_app()).

When the App Center's list cannot be read (an App Center older than 1.0 has none), FALLBACK below still locks
CaramOS's own packages and the input method. DESKTOP_PACKAGES are locked with either list. When APT cannot say what the removal takes, only the menu entry's own
package is checked.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

from caramos_ota.i18n import _

MINT_PROGRAM = "/usr/bin/mint-remove-application.distrib"
PROTECTED_FILE = Path("/usr/share/caramos-app-center/protected.json")
# The "caramos" packages of the App Center's protected.json (a test keeps them the same).
FALLBACK = frozenset({
    "caramos-ota", "caramos-app-center", "xfce4-caramos-plugin",
    "fcitx5", "fcitx5-config-qt", "fcitx5-data", "fcitx5-frontend-gtk2", "fcitx5-frontend-gtk3",
    "fcitx5-frontend-gtk4", "fcitx5-frontend-qt5", "fcitx5-frontend-qt6", "fcitx5-lotus", "fcitx5-modules",
})
# The binary packages of packages/caramos-desktop and packages/caramos-artwork (a test compares them with debian/control).
DESKTOP_PACKAGES = frozenset({
    "caramos-artwork", "caramos-branding", "caramos-desktop-cinnamon", "caramos-desktop-xfce",
    "caramos-settings-cinnamon", "caramos-settings-common", "caramos-settings-xfce",
})
APPLICATIONS = "/usr/share/applications"
# Where CaramOS hides entries of APPLICATIONS: caramos-settings-common in the first three, the migrations of 1.x in the
# last one, which a computer updated from 1.x may still have.
HIDING_FOLDERS = ("/usr/share/cinnamon/applications", "/usr/share/cinnamon2d/applications",
                  "/usr/share/xfce4/applications", "/usr/local/share/applications")
# A file of caramos-settings-common. A computer of 1.x has none, and "Uninstall" there goes on as it did.
CARAMOS_DESKTOP = Path("/usr/libexec/caramos/mint-remove-application")
TYPING_PREFIX = "fcitx5"
APP_CENTER = "/usr/bin/caramos-app-center"
CATALOG_FILE = Path("/usr/share/caramos-app-center/catalog.json")
# Menu entries of the App Center's recipes that are not named caramos-<recipe>.desktop.
RECIPE_ENTRIES = {"zalo.desktop": "zalo-full", "chitup-office.desktop": "chitup-office"}
APT_SIM = ("apt-get", "-s", "-q", "-o", "Debug::NoLocking=1")
SIM_TIMEOUT = 120
_REMV = re.compile(r"^Remv (\S+)", re.MULTILINE)
_UNUSED = "The following packages were automatically installed and are no longer required:"

Runner = Callable[[Sequence[str]], "subprocess.CompletedProcess[str] | None"]


def run_command(args: Sequence[str]) -> subprocess.CompletedProcess[str] | None:
    """Runs a command with APT's and dpkg's English words; None when it cannot run or takes too long."""

    env = {**os.environ, "LC_ALL": "C.UTF-8"}
    try:
        return subprocess.run(list(args), check=False, capture_output=True, text=True, timeout=SIM_TIMEOUT, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None


@dataclass(frozen=True)
class Locks:
    packages: frozenset[str]
    patterns: tuple[str, ...] = ()
    session: frozenset[str] = field(default_factory=frozenset)

    def locked(self, name: str) -> bool:
        return (name in self.packages or name in self.session
                or any(fnmatchcase(name, pattern) for pattern in self.patterns))


def read_locks(path: Path = PROTECTED_FILE) -> Locks:
    """The App Center's locks, or FALLBACK when its list is missing or not as expected, and DESKTOP_PACKAGES."""

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        packages = data["packages"]
        patterns = data["package_patterns"]
        session = data["session"]
        if (data.get("schema") != 1 or not isinstance(packages, dict) or not isinstance(patterns, dict)
                or not isinstance(session, dict) or not all(isinstance(names, list) for names in session.values())):
            raise ValueError("not a schema 1 protected list")
        return Locks(frozenset(packages) | FALLBACK | DESKTOP_PACKAGES, tuple(patterns),
                     frozenset(name for names in session.values() for name in names))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return Locks(FALLBACK | DESKTOP_PACKAGES)


def owner(desktop_file: str, run: Runner = run_command) -> str:
    """The deb package of a menu entry, as Mint's program finds it; "" when no package has the file."""

    done = run(["dpkg-query", "-S", desktop_file])
    if done is None or done.returncode != 0:
        return ""
    first = done.stdout.split(":", 1)[0].split(",")[0].strip()
    return first


def _unused(output: str) -> set[str]:
    names: set[str] = set()
    lines = output.splitlines()
    if _UNUSED not in (line.strip() for line in lines):
        return names
    start = next(index for index, line in enumerate(lines) if line.strip() == _UNUSED) + 1
    for line in lines[start:]:
        if not line.startswith("  "):
            break
        names.update(line.split())
    return names


def _bare(name: str) -> str:
    base, _, arch = name.partition(":")
    return base if arch else name


def removal(package: str, run: Runner = run_command) -> set[str]:
    """What Mint's program would remove: the package, what depends on it, and what only it kept installed.

    An empty set when APT cannot tell (a failed or empty simulation)."""

    # The two simulations at once: each takes several seconds on a slow disk, before Mint's program runs its own.
    with ThreadPoolExecutor(max_workers=2) as pool:
        asked = pool.submit(run, [*APT_SIM, "remove", "--", package])
        already = pool.submit(run, [*APT_SIM, "autoremove"])
        plain, before = asked.result(), already.result()
    if plain is None or plain.returncode != 0 or before is None or before.returncode != 0:
        return set()
    removed = {_bare(name) for name in _REMV.findall(plain.stdout)}
    if package not in removed:
        return set()
    existing = {_bare(name) for name in _REMV.findall(before.stdout)}
    return removed | ({_bare(name) for name in _unused(plain.stdout)} - existing)


def essential(names: Iterable[str], run: Runner = run_command) -> set[str]:
    """Those of the installed packages that dpkg calls Essential or Priority required."""

    wanted = sorted(set(names))
    if not wanted:
        return set()
    done = run(["dpkg-query", "-W", "-f=${Package}\\t${Essential}\\t${Priority}\\n", "--", *wanted])
    if done is None:
        return set()
    found = set()
    for line in done.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and (parts[1].strip() == "yes" or parts[2].strip() == "required"):
            found.add(_bare(parts[0].strip()))
    return found


def locked_packages(package: str, locks: Locks, run: Runner = run_command) -> list[str]:
    """The locked packages that removing `package` from the menu would take, sorted; [] when it may go."""

    if locks.locked(package):
        return [package]
    taken = removal(package, run) or {package}
    return sorted({name for name in taken if locks.locked(name)} | essential(taken, run))


def reason(locked: Sequence[str]) -> str:
    if any(name.startswith(TYPING_PREFIX) for name in locked):
        return _("It is the Vietnamese input method of CaramOS: without it, you cannot type Vietnamese any more.")
    return _("It is part of CaramOS: the computer needs it to work properly.")


def show_refusal(locked: Sequence[str]) -> None:
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.OK,
                               text=_("This app cannot be uninstalled"))
    dialog.format_secondary_text(reason(locked))
    dialog.set_title(_("Uninstall"))
    dialog.set_keep_above(True)
    dialog.set_position(Gtk.WindowPosition.CENTER)
    dialog.run()
    dialog.destroy()


def desktop_path(argument: str) -> str:
    """The menu entry's file as Mint's program reads it: the path, or the path with .desktop added."""

    if os.path.exists(argument) or not os.path.exists(f"{argument}.desktop"):
        return argument
    return f"{argument}.desktop"


def program_entry(entry: str) -> str:
    """The entry in APPLICATIONS that an entry below one of HIDING_FOLDERS hides; "" for any other entry."""

    folder, name = os.path.split(entry)
    return f"{APPLICATIONS}/{name}" if folder in HIDING_FOLDERS else ""


def app_center_app(entry: str, catalog: Path = CATALOG_FILE) -> str:
    """The App Center's app whose recipe wrote this menu entry; "" for any other. Only asked about an entry of no
    package. A website of the App Center (caramos-web-<id>.desktop) is nothing but its entry: Mint's program deletes it."""

    folder, name = os.path.split(entry)
    if folder != APPLICATIONS or not name.endswith(".desktop"):
        return ""
    recipe = RECIPE_ENTRIES.get(name) or (name[len("caramos-"):-len(".desktop")] if name.startswith("caramos-") else "")
    try:
        apps = json.loads(catalog.read_text(encoding="utf-8"))["apps"]
        return next((str(app["id"]) for app in apps if recipe and app["install"].get("recipe") == recipe), "")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def main(argv: Sequence[str] | None = None, run: Runner = run_command,
         execv: Callable[[str, list[str]], object] = os.execv,
         refuse: Callable[[Sequence[str]], None] = show_refusal, protected: Path = PROTECTED_FILE,
         caramos_desktop: Path = CARAMOS_DESKTOP, catalog: Path = CATALOG_FILE) -> int:
    args = list(sys.argv if argv is None else argv)
    entry = desktop_path(args[1]) if len(args) > 1 else ""
    program = program_entry(entry) if caramos_desktop.exists() else ""
    package = owner(program, run) if program else ""
    if package:
        args[1] = program  # Mint's program looks for the owner of the file itself
    elif entry:  # no hidden entry, or its program is not installed
        package = owner(entry, run)
    if package:
        locked = locked_packages(package, read_locks(protected), run)
        if locked:
            print(f"caramos-remove-application: {package} stays: it would take {', '.join(locked)}", file=sys.stderr)
            refuse(locked)
            return 0
    elif entry and os.path.exists(APP_CENTER) and (app := app_center_app(entry, catalog)):
        execv(APP_CENTER, [APP_CENTER, f"caramos-app://install/{app}"])
        return 0
    execv(MINT_PROGRAM, [MINT_PROGRAM, *args[1:]])
    return 0
