#!/usr/bin/python3
"""Xfce, at the start of a session (CaramOS's autostart entry): `engine.py session` only when there is something to
do, a big change still waiting for "Giữ" or broken bars (design 7.16). Otherwise it loads nothing of the engine and
asks nothing of xfconfd: the bars are read from xfconf's files, the look's hot corner starts if it has one, and it is
done in about 50 ms. Only where a panel lies over a bar does it go on, until xfce4-panel is there and that panel is
kept above the bar (xfce.keep_middle_above). A bar's strip made at another screen width is made again first
(strip_width)."""
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
CONF = pathlib.Path.home() / ".config/caramos/look"  # engine.CONF: PENDING, ACTIVE and REPAIR_OFF are in it


def auto_dark():
    """Sáng hay tối: "Tự động" (autodark.py): the right one at login, when a sunset or sunrise passed while logged out.
    auto-dark.sh only reads a number; it starts the engine only then, and waits for this run (engine.locked)."""
    if (CONF / "auto-dark.next").exists():
        import subprocess
        subprocess.Popen(["/bin/sh", str(HERE / "auto-dark.sh")], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def strip_width(live=False):
    """A bar's strip made again at the screen's width when the screen has another one now (xfce.strips_to_screen):
    the look was put on at another resolution, or on another monitor. live: in a session, asking xfconfd; the Control
    Center of xfce4-caramos-plugin runs `session.py strip-width` when the screen changes."""
    if not (CONF / "active.json").exists():
        return
    sys.path.insert(0, str(HERE))
    import xfce
    try:
        xfce.strips_to_screen(None if live else xfce.xml_channel(xfce.PANEL))
    except (OSError, ValueError):
        pass


def engine_session():
    os.execv(sys.executable, [sys.executable, "-I", str(HERE / "engine.py"), "session"])


def main():
    auto_dark()
    if (CONF / "pending").exists():
        engine_session()
    if not (CONF / "active.json").exists():
        return
    sys.path.insert(0, str(HERE))
    import xfce
    bars = xfce.xml_channel(xfce.PANEL)
    if not (CONF / "repair-off").exists() and xfce.bars_broken(bars)[0] is not None:
        engine_session()
    strip_width()
    xfce.session_start()  # "Góc nóng", before the wait below; engine.session() does both by itself
    # A new account's first session: engine.first_login() has just put the look on, and xfconfd writes its files 5 s
    # after a change. They still hold the old bars, so keep_middle_above() asks xfconfd itself.
    new = (CONF / "first-look").exists()  # engine.FIRST_LOOK
    xfce.keep_middle_above(None if new else xfce.over_bars(bars.get))


if __name__ == "__main__":
    if sys.argv[1:] == ["strip-width"]:
        strip_width(live=True)
    else:
        main()
