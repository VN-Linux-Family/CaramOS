"""Phòng máy (computer lab), on the teacher's computer: Demo shares the main screen, and power actions ask first.

1. A teacher's computer with a projector beside its monitor (the desktop extended over both) showed the students both
   screens side by side when it shared its screen: Veyon 4.11's Demo menu defaults to "All screens", so the students'
   computers showed the two screens squeezed into the top half of their screens, with a black band below. Veyon does
   not remember the choice, so the default came back every time Veyon Master opened (a lab's photo, 2026-11-30).
   Veyon 4.11.5+repack1-0caramos2 (packages/veyon/4.11, 1004_demo-shares-the-primary-screen-by-default.patch)
   defaults to the primary screen when there is more than one; the teacher can still pick "All screens" or another.
2. The same lab turned off the teacher's own computer with one click on Power down for the whole room: a computer the
   teacher uses sat in the room. Veyon asks "really power down / reboot / log off ALL computers?" only with
   Master/ConfirmUnsafeActions, which Phòng máy now sets on a teacher's computer (caramos_lab.helper) and this sets on
   the teachers' computers set up before.

Only Veyon Master uses either, so only a computer with veyon-master changes here:
- its Veyon packages go up to the new build, all of them together, as they must have the same version;
- when Phòng máy set it up as a teacher's computer (/var/lib/caramos-ota/lab/state.json), ConfirmUnsafeActions goes
  on. A Veyon set up by hand keeps its settings.
The students' computers do not change: their Veyon restarts on an upgrade, and a demo or a lock in progress would end.
They get the new build later with any other Veyon upgrade. Upgrading restarts veyon.service on the teacher's computer
once, and an open Veyon Master keeps the old behaviour until it opens again. "anytime", as the earlier Veyon
migrations: a no-op outside labs.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

from caramos_ota_update.context import MigrationContext, MigrationContextError

DESCRIPTION = ("Computer lab: on the teacher's computer Veyon's Demo shares the main screen (Veyon "
               "4.11.5+repack1-0caramos2) and Power down, Reboot and Log off ask first")

veyon_fix = importlib.import_module("caramos_ota_update.migrations.20261125120100_veyon_lock_and_demo_show.migration")

PACKAGES = veyon_fix.PACKAGES
CORE_PACKAGE = veyon_fix.CORE_PACKAGE
MASTER_PACKAGE = "veyon-master"
VERSION = "4.11.5+repack1-0caramos2"
LAB_STATE = Path("/var/lib/caramos-ota/lab/state.json")
CONFIRM_KEY = "Master/ConfirmUnsafeActions"


def lab_teacher(path: Path | None = None) -> bool:
    """Phòng máy set this computer up as a teacher's computer with Veyon."""

    try:
        state = json.loads((path or LAB_STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(state, dict) and state.get("role") == "teacher" and state.get("backend") == "veyon"


def upgrade(context: MigrationContext) -> None:
    core = veyon_fix.installed_version(context, CORE_PACKAGE) or veyon_fix.installed_version(context, MASTER_PACKAGE)
    if core and not veyon_fix.older(context, core, VERSION):
        context.log(f"{CORE_PACKAGE} {core}: Demo shares the main screen already")
        return
    present = [package for package in PACKAGES if veyon_fix.installed_version(context, package)]
    auto = veyon_fix.automatic(context, present)
    try:
        context.apt_install(present, recommends=False, only_upgrade=True)
    except MigrationContextError as exc:
        context.log(f"could not upgrade Veyon ({exc}); Demo keeps sharing all screens by default")
        return
    finally:
        # apt-get install marks the packages it is given as installed by hand; give back the automatic marks.
        if auto:
            context.run_command(["apt-mark", "auto", *auto], allow_fail=True)
    now = veyon_fix.installed_version(context, CORE_PACKAGE)
    if now and not veyon_fix.older(context, now, VERSION):
        context.log(f"{CORE_PACKAGE} {now}: Demo shares the teacher's main screen by default")
    else:
        context.log(f"warning: {CORE_PACKAGE} is {now}, older than {VERSION}; the CaramOS PPA may not have it yet")


def run(context: MigrationContext) -> None:
    if veyon_fix.installed_version(context, MASTER_PACKAGE) is None:
        context.log(f"{MASTER_PACKAGE} is not installed (not a teacher's computer); nothing to change")
        return
    upgrade(context)
    if not lab_teacher():
        context.log("Phòng máy did not set this computer up as a teacher's: Veyon's settings stay as they are")
        return
    result = context.run_command(["veyon-cli", "config", "set", CONFIRM_KEY, "true"], allow_fail=True)
    if result is not None and result.returncode == 0:
        context.log("Veyon Master asks before Power down, Reboot and Log off")
    else:
        context.log(f"could not set {CONFIRM_KEY}; Power down, Reboot and Log off do not ask first")
