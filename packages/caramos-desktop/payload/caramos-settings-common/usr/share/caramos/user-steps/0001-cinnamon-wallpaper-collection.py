# migration: none
# (Not 20260804223346: it changed only the accounts that were logged in, so this step has to run in all of them.)
"""An account whose wallpaper collection is Linux Mint's gets CaramOS's.

caramos-settings-cinnamon hides Mint's list of wallpapers (20-code.hide). An account that had chosen that collection in
System Settings > Backgrounds would find an empty page, and its slideshow would stop changing. Migration 20260804223346
did the same for the accounts that were logged in at the time. Only this one value is changed: the picture on the
screen, the slideshow's switch and any other source stay.
"""

KEY = "/org/cinnamon/desktop/background/slideshow/image-source"
LISTS = "/usr/share/cinnamon-background-properties"


def run(session):
    folder = session.root / LISTS.lstrip("/")
    if (folder / "linuxmint.xml").exists() or not (folder / "caramos.xml").exists():
        return
    if session.dconf_read(KEY) == f"'xml://{LISTS}/linuxmint.xml'":
        session.dconf_write(KEY, f"'xml://{LISTS}/caramos.xml'")
        session.log("wallpaper collection: Linux Mint's list is hidden, CaramOS's is chosen")
