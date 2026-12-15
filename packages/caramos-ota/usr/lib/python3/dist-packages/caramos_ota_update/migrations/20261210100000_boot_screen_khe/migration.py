"""CaramOS 1.6.0: on the boot screen the khế's petals light up in turn (Plymouth theme caramos-khe, "Khế động", this
package; CaramOS Looks' design 7.9).

A computer on CaramOS's still boot screen (the theme "caramos", which the ISO's hook 0900-caramos-plymouth makes)
moves to caramos-khe: update-alternatives, then update-initramfs -u, because Plymouth starts from the initramfs. A
computer on another boot screen keeps it: someone chose that one. The theme "caramos" stays, and CaramOS Looks' Mọi tài khoản
puts it back as "Khế tĩnh".

Nothing changes on the screen before the next start, so this runs at any time. update-initramfs takes up to a minute
on a slow computer. When it fails (a full /boot), the next kernel update writes the new boot screen; the migration
does not fail, since a failed migration stops every later one. In the ISO build the hook made the theme "caramos"
just before, so the ISO starts with the new boot screen too.
"""

from __future__ import annotations

import os
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "The boot screen's khế lights its petals in turn (Plymouth theme caramos-khe)"

THEMES = Path("/usr/share/plymouth/themes")
LINK = THEMES / "default.plymouth"
STILL = THEMES / "caramos/caramos.plymouth"
MOVING = THEMES / "caramos-khe/caramos-khe.plymouth"
NAME = "default.plymouth"
PRIORITY = "100"  # below the ISO's "caramos" (300): only a choice (--set) makes it the boot screen


def run(context: MigrationContext) -> None:
    if not MOVING.is_file():
        context.log(f"skip: no {MOVING}")
        return
    current = os.path.realpath(LINK) if os.path.lexists(LINK) else ""
    if current != str(STILL):
        context.log(f"the boot screen is {current or 'not set'}: leave it")
        return
    context.run_command(["update-alternatives", "--install", str(LINK), NAME, str(MOVING), PRIORITY])
    context.run_command(["update-alternatives", "--set", NAME, str(MOVING)])
    done = context.run_command(["update-initramfs", "-u"], allow_fail=True)
    if done is not None and done.returncode != 0:
        context.log(f"update-initramfs failed ({done.returncode}): the next kernel update writes the new boot screen;"
                    f" {done.stderr.strip()[-300:]}")
