# migration: none
# (Not 20260803120000: it changed only the accounts that were logged in, so this step has to run in all of them.)
"""An account whose bar still has the height of CaramOS 1.0.12 (32 pixels) gets the height of the islands.

The theme draws the bar as three islands and leaves eight pixels above them, for a bar of 48 pixels: on one of 32 the
lower part of the islands is cut off. Migration 20260803120000 raised the bar, only for the accounts that were logged
in: not for a second account, and for nobody when the update was installed at the start of the computer. An account
with another theme, whose bar has no islands, keeps its bar.
"""

HEIGHT = "/org/cinnamon/panels-height"
OLD_HEIGHT = "['1:32']"
ICON_SIZES = "/org/cinnamon/panel-zone-icon-sizes"
THEME = "/org/cinnamon/theme/name"


def run(session):
    if session.dconf_read(HEIGHT) != OLD_HEIGHT or session.dconf_read(THEME) not in ("", "'Cinnamon-Delight'"):
        return
    if session.follow_dconf(HEIGHT):
        session.follow_dconf(ICON_SIZES)
