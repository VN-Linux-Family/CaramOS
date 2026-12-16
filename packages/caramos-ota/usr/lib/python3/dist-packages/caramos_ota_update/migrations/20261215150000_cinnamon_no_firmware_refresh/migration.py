"""CaramOS Cinnamon: the firmware list is no longer downloaded in the background, as on the Xfce edition since
migration 20261119100200 (the owner, 2026-12-15).

fwupd-refresh.timer ran twice a day, and soon after a boot that missed its time (Persistent=true). Each time it
started fwupd-refresh.service, which started the fwupd daemon (about 50 MiB RSS on the owner's 4 GB laptop with
CaramOS 1.5.4.11, among the largest processes there) to download the list of firmware updates; fwupd then stayed
until it went idle. The timer is disabled and stopped. fwupdmgr still works when someone runs it, and it can be
turned on again with `sudo systemctl enable --now fwupd-refresh.timer`.

Only a system unit changes. An automatic update may run it while people work: nothing on the screen changes.
"""

from __future__ import annotations

import importlib
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Cinnamon computers no longer download the firmware list in the background twice a day"

lighten = importlib.import_module("caramos_ota_update.migrations.20261010120100_lighten_desktop_session.migration")

FIRMWARE_REFRESH = "fwupd-refresh.timer"


def run(context: MigrationContext, unit_dirs: tuple[Path, ...] = lighten.UNIT_DIRS,
        running: bool | None = None) -> None:
    if not any((directory / FIRMWARE_REFRESH).exists() for directory in unit_dirs):
        context.log(f"{FIRMWARE_REFRESH} is not installed")
        return
    context.ensure_service_disabled(FIRMWARE_REFRESH)
    if lighten._systemd_running() if running is None else running:
        context.run_command(["systemctl", "stop", "--no-block", FIRMWARE_REFRESH], allow_fail=True)
