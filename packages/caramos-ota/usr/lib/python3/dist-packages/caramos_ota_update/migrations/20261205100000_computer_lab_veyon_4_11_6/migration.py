"""Phòng máy (computer lab): Veyon 4.11.6 from the CaramOS PPA, on every lab computer (GitHub issue #83).

Upstream's Veyon 4.11.6 (2026-11-27) fixes things a school lab meets: Veyon Server could keep a CPU core busy after a
network interface went down (libvncserver), and Demo of a single screen showed only its upper left part when the
teacher's display scaling was above 100% (CaramOS's Demo shares the primary screen by default since 0caramos2, patch
1004, which packages/veyon/4.11 keeps). It also hardens the server: messages before authentication are limited to
64 KiB, a text message shows only safe rich text, and password checks through the service's D-Bus interface are
rate-limited.

The same upgrade as 20261126120000_computer_lab_veyon_4_11 (its upgrade_to): only computers that have Veyon (only
Phòng máy installs it), only the Veyon packages that are there, their "installed automatically" marks kept. Keys,
rooms and settings stay. veyon.service restarts once: Veyon Master reconnects within seconds, and a lock or a demo in
progress ends and can be started again. "anytime", as the earlier Veyon migrations: it touches only lab computers.
"""

from __future__ import annotations

import importlib

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Computer lab: upgrade Veyon to 4.11.6 from the CaramOS PPA"

veyon_4_11 = importlib.import_module("caramos_ota_update.migrations.20261126120000_computer_lab_veyon_4_11.migration")

PACKAGES = veyon_4_11.PACKAGES
CORE_PACKAGE = veyon_4_11.CORE_PACKAGE
VERSION = "4.11.6+repack1-0caramos1"


def run(context: MigrationContext) -> None:
    veyon_4_11.upgrade_to(context, VERSION)
