"""Phòng máy (computer lab): Veyon 4.11.7 from the CaramOS PPA, on every lab computer (GitHub issue #139).

Upstream's Veyon 4.11.7 (2026-12-10) fixes three security holes that a school lab has: veyon-server runs as root in
the session of whoever is logged in (on CaramOS's lab computers too) and took toolkit and XDG settings from that
user's environment, so a student's account could run code as root (GHSA-gqpv-6xvf-xfch); collecting files let a
student's computer write into hidden or existing paths of the teacher's home, e.g. ~/.ssh/authorized_keys
(GHSA-q864-46h7-xjrp), and collected files now go to ~/Veyon, one folder per collection; the WebAPI ran file
transfers as root (GHSA-www3-5h89-xrr5; Phòng máy does not turn the WebAPI on). packages/veyon/4.11 keeps patch 1004
(Demo shares the primary screen by default).

The same upgrade as 20261126120000_computer_lab_veyon_4_11 (its upgrade_to): only computers that have Veyon (only
Phòng máy installs it), only the Veyon packages that are there, their "installed automatically" marks kept. Keys,
rooms and settings stay. veyon.service restarts once: Veyon Master reconnects within seconds, and a lock or a demo in
progress ends and can be started again. "anytime", as the earlier Veyon migrations: it touches only lab computers.
"""

from __future__ import annotations

import importlib

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Computer lab: upgrade Veyon to 4.11.7 from the CaramOS PPA"

veyon_4_11 = importlib.import_module("caramos_ota_update.migrations.20261126120000_computer_lab_veyon_4_11.migration")

PACKAGES = veyon_4_11.PACKAGES
CORE_PACKAGE = veyon_4_11.CORE_PACKAGE
VERSION = "4.11.7+repack1-0caramos1"


def run(context: MigrationContext) -> None:
    veyon_4_11.upgrade_to(context, VERSION)
