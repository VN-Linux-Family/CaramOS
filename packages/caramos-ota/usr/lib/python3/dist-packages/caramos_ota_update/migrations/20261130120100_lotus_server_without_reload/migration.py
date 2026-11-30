"""Lotus: turn a new user's Lotus server on without reloading systemd.

caramos-fcitx5-lotus-system-enable (written by 20261010120100_lighten_desktop_session) runs at every boot and enables
the Lotus server of each desktop user whose server is not enabled yet, with `systemctl enable --now --no-block`.
`systemctl enable` reloads systemd, which stalls the units starting at that moment. A live USB creates its user at
every boot, so every live boot paid it: 12.8 s of the oneshot's 16.7 s, on the path to the desktop, in a VM like a
2 GB lab computer reading the ISO (2026-11-30). An installed computer paid it at the first boot of each new account.

`systemctl enable --no-reload` writes the same link without the reload; the template unit is loaded already, so the
instance starts with `systemctl start --no-block`, and the next boot reads the link. Only the helper changes; its
service and the rest of 20261010120100 stay.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Lotus: enable a new user's server without reloading systemd (faster live USB boot)"

LOTUS_SYSTEM_HELPER = Path("/usr/local/sbin/caramos-fcitx5-lotus-system-enable")
LOTUS_SYSTEM_HELPER_SCRIPT = r'''#!/bin/sh
set -eu

TEMPLATE_UNIT="/lib/systemd/system/fcitx5-lotus-server@.service"

[ -f "$TEMPLATE_UNIT" ] || [ -f "/etc/systemd/system/fcitx5-lotus-server@.service" ] || exit 0
command -v systemctl >/dev/null 2>&1 || exit 0

while IFS=: read -r user _ uid _ _ home shell; do
    [ "$uid" -ge 1000 ] 2>/dev/null || continue
    [ "$uid" -lt 60000 ] 2>/dev/null || continue
    [ -d "$home" ] || continue
    case "$home" in
        /home/*) ;;
        *) continue ;;
    esac
    case "$shell" in
        */nologin|*/false) continue ;;
    esac

    unit="fcitx5-lotus-server@${user}.service"
    # multi-user.target starts an enabled server.
    systemctl is-enabled --quiet "$unit" 2>/dev/null && continue
    # A new user (the live USB's at every boot): write the link without reloading systemd, which stalls the rest
    # of boot; the template is loaded, so the instance starts anyway. --no-block: fcitx5-lotus-server@ is ordered
    # After=multi-user.target, which waits for this oneshot; waiting for the start job deadlocks boot.
    if ! systemctl enable --no-reload "$unit" >/dev/null 2>&1; then
        echo "caramos-fcitx5-lotus-system-enable: failed to enable service for ${user}" >&2
    fi
    systemctl start --no-block "$unit" >/dev/null 2>&1 || true
done < /etc/passwd
'''


def run(context: MigrationContext) -> None:
    path = LOTUS_SYSTEM_HELPER
    if not path.is_file():
        context.log(f"{path} is not here (no Lotus boot helper); nothing to change")
        return
    if path.read_text(encoding="utf-8") == LOTUS_SYSTEM_HELPER_SCRIPT and path.stat().st_mode & 0o777 == 0o755:
        context.log(f"file unchanged: {path}")
        return
    context.log(f"write {path}: a new user's Lotus server starts without reloading systemd")
    if context.dry_run:
        return
    fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(LOTUS_SYSTEM_HELPER_SCRIPT)
        os.chmod(staging, 0o755)
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise
