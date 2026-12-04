"""Restore Cinnamon power profiles through power-profiles-daemon.

Nothing changes on an open desktop: an automatic update runs it while people work ("unattended": "anytime", since
1.5.4.2: computers still on 1.0.x had to restart with the network up to get it).
"""

from __future__ import annotations

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Replace TLP with power-profiles-daemon"


def run(context: MigrationContext) -> None:
    """Install and enable the power profiles backend used by Cinnamon."""

    context.apt_update()
    context.apt_replace(
        install=["power-profiles-daemon"],
        remove=["tlp", "tlp-rdw"],
    )
    context.ensure_service_enabled("power-profiles-daemon.service")
