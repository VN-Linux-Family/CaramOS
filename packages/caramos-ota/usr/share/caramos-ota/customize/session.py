#!/usr/bin/python3
"""Xfce, at the start of a session (CaramOS's autostart entry): `engine.py session` only when there is something to
do, a big change still waiting for "Giữ" or broken bars (design 7.16). Otherwise it loads nothing of the engine and
asks nothing of xfconfd: the bars are read from xfconf's files, and it is done in about 50 ms."""
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
CONF = pathlib.Path.home() / ".config/caramos/look"  # engine.CONF: PENDING, ACTIVE and REPAIR_OFF are in it


def needed():
    if (CONF / "pending").exists():
        return True
    if not (CONF / "active.json").exists() or (CONF / "repair-off").exists():
        return False
    sys.path.insert(0, str(HERE))
    import xfce
    return xfce.bars_broken(xfce.xml_channel(xfce.PANEL))[0] is not None


if __name__ == "__main__":
    if needed():
        os.execv(sys.executable, [sys.executable, "-I", str(HERE / "engine.py"), "session"])
