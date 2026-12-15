"""CaramOS: "Uninstall" in the Start menu can no longer take the Vietnamese input method (ticket H-1273).

On CaramOS 1.5.4 the Cinnamon Start menu lists "Fcitx 5" (Start Input Method), and its right-click "Uninstall" runs
Mint's mint-remove-application (through the cinnamon-remove-application link). After one OK and the password it
removed fcitx5-lotus, fcitx5, fcitx5-data, fcitx5-modules and libfcitx5core7: fcitx5 is only a dependency of
fcitx5-lotus to APT (marked automatic), so it goes with it. The session then logs "Could not read
/etc/xdg/autostart/org.fcitx.Fcitx5.desktop ... not found TryExec binary" and nobody can type Vietnamese any more.

Three changes, on both editions:

- Mint's program is moved aside with a local dpkg diversion (to /usr/bin/mint-remove-application.distrib, which
  package updates keep) and a small script takes its place. It runs CaramOS's check,
  /usr/share/caramos-ota/remove-application/caramos-remove-application, which refuses with one line of explanation
  when the removal would take a package the App Center locks (its protected.json: CaramOS, the input method and its
  frontends, the session, the core of the system) and otherwise hands over to Mint's program unchanged. Without
  caramos-ota the script runs Mint's program directly. A diversion made by someone else is left alone, and so is a
  file that does not look like Mint's program. The Xfce Start menu (Whisker) has no "Uninstall"; the check is there
  for anything else that runs the program.
- fcitx5 is marked as installed by hand (apt-mark manual), so removing Lotus some other way leaves fcitx5 and its
  modules installed. Only when it is installed and marked automatic.
- Three menu entries that only confuse leave the menu: "Fcitx 5" (it starts the input method, which already starts at
  login), "Fcitx 5 Migration Wizard" (imports settings of fcitx 4, which CaramOS never had) and "Keyboard layout
  viewer". A copy of each, with NoDisplay=true, goes to /usr/local/share/applications, which comes before /usr/share
  in XDG_DATA_DIRS, as migration 20261213170000_hide_mint_update does for Update Manager. The packages' files are not
  changed, the autostart entry of fcitx5 (/etc/xdg/autostart) is another file and stays, and "Fcitx 5 Configuration"
  and Lotus's settings stay in the menu. The copies are made again on every run, so they follow the packages' files.

It takes effect at once for the check and the mark. Whisker drops the menu entries at once, Cinnamon's menu from the
next login (it does not watch /usr/local/share/applications when that folder did not exist as it started). Safe at
any time (unattended "anytime").
"""

from __future__ import annotations

import importlib
import os
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = ("The Start menu's Uninstall keeps the Vietnamese input method; fcitx5 marked manual; three fcitx5 "
               "entries leave the menu")

PROGRAM = Path("/usr/bin/mint-remove-application")
DIVERTED_SUFFIX = ".distrib"
GUARD = Path("/usr/share/caramos-ota/remove-application/caramos-remove-application")
MINT_MARKER = "MintRemoveWindow"
MANUAL_PACKAGES = ("fcitx5",)
HIDDEN_ENTRIES = ("org.fcitx.Fcitx5.desktop", "org.fcitx.fcitx5-migrator.desktop", "kbd-layout-viewer5.desktop")
APPLICATIONS = Path("/usr/share/applications")
LOCAL_APPLICATIONS = Path("/usr/local/share/applications")  # before /usr/share in XDG_DATA_DIRS

WRAPPER = f"""\
#!/bin/sh
# CaramOS (caramos-ota, migration 20261215120000_start_menu_keeps_typing): the Start menu's "Uninstall" first asks
# {GUARD},
# which refuses to remove the Vietnamese input method or anything else the App Center locks, and then runs
# Linux Mint's program, which is {{diverted}} (a local dpkg diversion).
if [ -x {GUARD} ]; then
    exec {GUARD} "$@"
fi
exec {{diverted}} "$@"
"""
NO_DISPLAY_COMMENT = ("# CaramOS (caramos-ota): a copy of {original} that stays out of the menu. The package's file "
                      "is not\n# changed.")

lighten = importlib.import_module("caramos_ota_update.migrations.20261010120100_lighten_desktop_session.migration")
tray = importlib.import_module("caramos_ota_update.migrations.20261125090000_fcitx5_tray_shows_input_method.migration")


def wrapper(diverted: Path) -> str:
    return WRAPPER.format(diverted=diverted)


def guard_uninstall(context: MigrationContext, program: Path = PROGRAM) -> None:
    diverted = program.with_name(program.name + DIVERTED_SUFFIX)
    # dpkg-divert answers in the language of the session (Vietnamese on CaramOS); its English words are read here.
    listed = context.run_command(["dpkg-divert", "--list", str(program)], allow_fail=True,
                                 env={**os.environ, "LC_ALL": "C.UTF-8"})
    diversion = listed.stdout.strip() if listed is not None and listed.returncode == 0 else ""
    if diversion and not (diversion.startswith("local diversion") and diversion.endswith(f" to {diverted}")):
        context.log(f"{program}: left alone: {diversion}")
        return
    source = diverted if diversion else program
    try:
        original = source.read_text(encoding="utf-8")
    except FileNotFoundError:
        context.log(f"{program}: not installed")
        return
    except (OSError, UnicodeDecodeError) as exc:
        context.log(f"warning: {source} could not be read ({exc}); left alone")
        return
    if MINT_MARKER not in original:
        context.log(f"{source} is not Linux Mint's program; left alone")
        return
    if not diversion:
        if context.dry_run:
            context.log(f"would divert {program} to {diverted}")
        else:
            context.run_command(["dpkg-divert", "--local", "--rename", "--divert", str(diverted), "--add",
                                 str(program)])
    lighten._write(context, program, wrapper(diverted), mode=0o755)
    context.log(f"{program}: the Start menu's Uninstall keeps the input method")


def mark_manual(context: MigrationContext, packages: tuple[str, ...] = MANUAL_PACKAGES) -> None:
    present = [package for package in packages if tray.installed_version(context, package)]
    auto = tray.automatic(context, present)
    if not auto:
        context.log(f"nothing to mark: {', '.join(packages)} not installed or already manual")
        return
    context.run_command(["apt-mark", "manual", *auto], allow_fail=True)
    context.log(f"marked as installed by hand: {', '.join(auto)}")


def without_display(original: str, path: Path) -> str:
    """The desktop entry `original` with NoDisplay=true at the end of its [Desktop Entry] group; "" when it has none.

    Any NoDisplay line of that group is replaced."""

    lines = original.splitlines()
    if "[Desktop Entry]" not in lines:
        return ""
    start = lines.index("[Desktop Entry]") + 1
    end = next((index for index in range(start, len(lines)) if lines[index].startswith("[")), len(lines))
    group = [line for line in lines[start:end] if not (line.split("=", 1)[0].strip() == "NoDisplay" and "=" in line)]
    while group and not group[-1].strip():
        group.pop()
    spacing = [""] if end < len(lines) else []
    comment = NO_DISPLAY_COMMENT.format(original=path).splitlines()
    return "\n".join(lines[:start] + group + comment + ["NoDisplay=true"] + spacing + lines[end:]) + "\n"


def hide_entries(context: MigrationContext, applications: Path = APPLICATIONS,
                 local_applications: Path = LOCAL_APPLICATIONS) -> None:
    for name in HIDDEN_ENTRIES:
        original = applications / name
        try:
            text = original.read_text(encoding="utf-8")
        except FileNotFoundError:
            context.log(f"no {original}; nothing to hide")
            continue
        except (OSError, UnicodeDecodeError) as exc:
            context.log(f"warning: {original} could not be read ({exc}); left in the menu")
            continue
        hidden = without_display(text, original)
        if not hidden:
            context.log(f"{original} is not as expected; left in the menu")
            continue
        lighten._write(context, local_applications / name, hidden)


def run(context: MigrationContext, program: Path = PROGRAM, applications: Path = APPLICATIONS,
        local_applications: Path = LOCAL_APPLICATIONS) -> None:
    guard_uninstall(context, program)
    mark_manual(context)
    hide_entries(context, applications, local_applications)
