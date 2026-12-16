"""CaramOS, both editions: the Bluetooth tray applet waits for a late adapter, and Flameshot started through D-Bus
does without OpenGL like the one started at login.

- /usr/local/libexec/caramos-blueman-applet (Xfce: migration 20261119100200; Cinnamon: 20261215210000) starts
  blueman-applet only on a computer with Bluetooth. Xfce's version looked at /sys/class/bluetooth once, when the
  session started. With an automatic login on a fast disk, btusb and its firmware can register hci0 a few seconds
  later, and such a computer had no Bluetooth icon for the whole session. The wrapper now looks once a second for up
  to 10 seconds (WAIT_SECONDS) before it gives up; a computer without Bluetooth keeps a 2 MB shell for those seconds.
  Only a wrapper that is still Xfce's text is replaced; Cinnamon's already waits.
- Flameshot no longer starts at login on either edition (20261119100200, 20261215210000). Super+Shift+S runs
  `flameshot gui`; copying the picture starts Flameshot's D-Bus service, which stays with its tray icon until logout.
  The package's service file starts /usr/bin/flameshot without QT_XCB_GL_INTEGRATION=none, which the login entry
  had (20261010120100). A copy in /usr/local/share/dbus-1/services, which the session bus reads before
  /usr/share/dbus-1/services, sets it. Measured on the 4 GB Cinnamon VM (no GPU), the D-Bus-started Flameshot had
  libGL but no Mesa driver loaded (28 MiB PSS against 26 MiB for the login one), so the gain is small; it keeps the
  two ways of starting it alike. Changing the shortcut to `env QT_XCB_GL_INTEGRATION=none flameshot gui` would not
  do it: the capture process ends, and the one that stays is the D-Bus-started one. Without the package's file
  (Flameshot removed) nothing is written.

Nothing running changes; an automatic update may run it at any time (unattended "anytime").
"""

from __future__ import annotations

import importlib
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "The Bluetooth applet waits up to 10 s for the adapter; Flameshot's D-Bus start goes without OpenGL"

lighten = importlib.import_module("caramos_ota_update.migrations.20261010120100_lighten_desktop_session.migration")
xfce = importlib.import_module("caramos_ota_update.migrations.20261119100200_lighten_xfce_session.migration")

BLUEMAN_WRAPPER = xfce.BLUEMAN_WRAPPER
WAIT_SECONDS = 10
BLUEMAN_WRAPPER_SCRIPT = f"""\
#!/bin/sh
# CaramOS (caramos-ota): the Bluetooth tray applet (~25 MiB) only on a computer with Bluetooth. The adapter can show
# up a few seconds after an automatic login (btusb, firmware), so look once a second for up to {WAIT_SECONDS} seconds.
# A dongle plugged in later gets the applet at the next login.
waited=0
while :; do
    for adapter in /sys/class/bluetooth/hci*; do
        [ -e "$adapter" ] && exec blueman-applet "$@"
    done
    [ "$waited" -ge {WAIT_SECONDS} ] && exit 0
    waited=$((waited + 1))
    sleep 1
done
"""
OLD_WRAPPER_SCRIPTS = (xfce.BLUEMAN_WRAPPER_SCRIPT,)

FLAMESHOT_SERVICE = "org.flameshot.Flameshot.service"
SYSTEM_SERVICES = Path("/usr/share/dbus-1/services")
LOCAL_SERVICES = Path("/usr/local/share/dbus-1/services")  # before /usr/share in the session bus's search
FLAMESHOT_EXEC = "Exec=/usr/bin/flameshot"
FLAMESHOT_SERVICE_TEXT = """\
[D-BUS Service]
# CaramOS (caramos-ota): the flameshot package's service, started without Qt's OpenGL integration like the login entry
# (Flameshot paints with QPainter). /usr/share/dbus-1/services/org.flameshot.Flameshot.service stays as it is.
Name=org.flameshot.Flameshot
Exec=/usr/bin/env QT_XCB_GL_INTEGRATION=none /usr/bin/flameshot
"""


def update_wrapper(context: MigrationContext, wrapper: Path = BLUEMAN_WRAPPER) -> None:
    try:
        current = wrapper.read_text(encoding="utf-8")
    except FileNotFoundError:
        context.log(f"no {wrapper}")
        return
    except (OSError, UnicodeDecodeError) as exc:
        context.log(f"could not read {wrapper}: {exc}; left alone")
        return
    if current == BLUEMAN_WRAPPER_SCRIPT:
        context.log(f"file unchanged: {wrapper}")
    elif current in OLD_WRAPPER_SCRIPTS and not wrapper.is_symlink():
        lighten._write(context, wrapper, BLUEMAN_WRAPPER_SCRIPT, 0o755)
    else:
        context.log(f"{wrapper} is not CaramOS's; left alone")


def flameshot_service(context: MigrationContext, system_services: Path = SYSTEM_SERVICES,
                      local_services: Path = LOCAL_SERVICES) -> None:
    original = system_services / FLAMESHOT_SERVICE
    try:
        lines = original.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        context.log(f"no readable {original}; Flameshot's D-Bus start stays as it is")
        return
    if "Name=org.flameshot.Flameshot" not in lines or FLAMESHOT_EXEC not in lines:
        context.log(f"{original} is not as expected; left alone")
        return
    lighten._write(context, local_services / FLAMESHOT_SERVICE, FLAMESHOT_SERVICE_TEXT)


def run(context: MigrationContext, wrapper: Path = BLUEMAN_WRAPPER, system_services: Path = SYSTEM_SERVICES,
        local_services: Path = LOCAL_SERVICES) -> None:
    update_wrapper(context, wrapper)
    flameshot_service(context, system_services, local_services)
