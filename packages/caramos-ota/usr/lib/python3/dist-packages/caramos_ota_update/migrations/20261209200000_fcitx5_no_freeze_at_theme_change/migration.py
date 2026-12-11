"""No 25-second freeze of the desktop when the theme or the icon theme changes, with fcitx5 from the CaramOS PPA.

Fcitx5 5.1.7 reads XSETTINGS, which change with the theme, while it holds the X server grabbed, and sends the ungrab
only when its event loop gets back to it. In between, Lotus picks its tray icon: it runs dbus-send for the portal's
color-scheme and waits for the answer. The portal asks xdg-desktop-portal-xapp, an X client that cannot run while the
server is grabbed; neither can Cinnamon. Everything stood still until the portal gave up after 25 seconds, in 3 of 8
light/dark switches of the Control Center's Dark mode tile on a CaramOS 1.5.4 test machine. The CaramOS PPA has fcitx5
5.1.7-1build3+caramos2 (packages/fcitx5), which sends the ungrab at once.

Like 20261125090000_fcitx5_tray_shows_input_method, whose helpers this uses, it brings the fcitx5 packages installed
here up to that version, installs no other package and keeps their "installed automatically" marks. Cinnamon only,
like that one. The running fcitx5 keeps the old code until the next login.
"""

from __future__ import annotations

import importlib

from caramos_ota_update.context import MigrationContext, MigrationContextError

tray = importlib.import_module("caramos_ota_update.migrations.20261125090000_fcitx5_tray_shows_input_method.migration")

DESCRIPTION = "Upgrade fcitx5 from the CaramOS PPA, so that the desktop does not freeze when the theme changes"

FIXED_VERSION = "5.1.7-1build3+caramos2"


def run(context: MigrationContext) -> None:
    modules = tray.installed_version(context, tray.TRAY_PACKAGE)
    if modules is None:
        context.log(f"{tray.TRAY_PACKAGE} is not installed; nothing to change")
        return
    if not tray.older(context, modules, FIXED_VERSION):
        context.log(f"{tray.TRAY_PACKAGE} {modules} lets the X server go at once already")
        return
    present = [package for package in tray.PACKAGES if tray.installed_version(context, package)]
    auto = tray.automatic(context, present)
    try:
        context.apt_install(present, recommends=False, only_upgrade=True)
    except MigrationContextError as exc:
        context.log(f"could not upgrade fcitx5 ({exc}); a theme change can still freeze the desktop for 25 seconds")
        return
    finally:
        # apt-get install marks the packages it is given as installed by hand; give back the automatic marks.
        if auto:
            context.run_command(["apt-mark", "auto", *auto], allow_fail=True)
    now = tray.installed_version(context, tray.TRAY_PACKAGE)
    if now and not tray.older(context, now, FIXED_VERSION):
        context.log(f"{tray.TRAY_PACKAGE} {now}: no freeze at theme changes from the next login")
    else:
        context.log(f"warning: {tray.TRAY_PACKAGE} is {now}, older than {FIXED_VERSION}; the CaramOS PPA may not have it yet")
