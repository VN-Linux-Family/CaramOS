"""The size of the first display after a projector was unplugged, and at the next login (xfsettingsd).

Run inside a D-Bus session on an X server with two displays (two-displays.conf), with unplugged-display.c built as the
library that is named first (`in-container.sh`). The first display runs at 1920x1080. A projector of 1024x768 is plugged
in, both get its size, as "mirror" does, and it is unplugged. Exit status 0 when the first display is back at 1920x1080,
stays so when xfsettingsd starts again, and keeps a size that is chosen for it alone, or in the settings window with the
projector beside it; 1 when it does not; 2 when the test could not see it."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from countdown import blind, xfconf
from mirror_two_displays import FIRST, SECOND, xrandr

UNPLUGGED = Path("/tmp/unplugged")


def size() -> str:
    [line] = [line for line in xrandr().splitlines() if line.startswith(FIRST + " ")]
    return line.split("+")[0].split()[-1]


def rate(output: str, wanted: str) -> str:
    """The refresh rate of a size, as xrandr names it."""
    inside = False
    for line in xrandr().splitlines():
        if not line.startswith(" "):
            inside = line.startswith(output + " ")
        elif inside and line.split()[0] == wanted:
            return line.split()[1].rstrip("*+")
    blind(f"{output} has no {wanted}")


def choose(wanted: str, *outputs: str) -> None:
    """What the small window of the display settings writes, and tells xfsettingsd to apply."""
    write("Default", [(output, wanted, 0) for output in outputs])
    xfconf("-p", "/Schemes/Apply", "-n", "-t", "string", "-s", "Default")
    time.sleep(3)


def choose_side_by_side(first: str, second: str) -> None:
    """The big window: it tries a scheme "Temp", and writes "Default" when "Keep" was pressed."""
    layout = [(FIRST, first, 0), (SECOND, second, int(first.split("x")[0]))]
    write("Temp", layout)
    xfconf("-p", "/Schemes/Apply", "-n", "-t", "string", "-s", "Temp")
    time.sleep(3)
    write("Default", layout)
    xfconf("-p", "/Temp", "-r", "-R")


def write(scheme: str, layout: list[tuple[str, str, int]]) -> None:
    for output, wanted, left in layout:
        base = f"/{scheme}/{output}"
        for name, kind, value in (("", "string", output), ("/Active", "bool", "true"), ("/EDID", "string", "none"),
                                  ("/Resolution", "string", wanted), ("/RefreshRate", "double", rate(output, wanted)),
                                  ("/Position/X", "int", str(left)), ("/Position/Y", "int", "0")):
            xfconf("-p", base + name, "-n", "-t", kind, "-s", value)


def screen_changes(width: int) -> None:
    """The server tells of a change, as it does when a cable goes in or out. xfsettingsd looks a second later."""
    xrandr("--fb", f"{width}x1080")
    time.sleep(4)


def plug_in(width: int) -> None:
    UNPLUGGED.unlink()
    # The dummy driver has a second display only while it is given a size, so this plugs it in and starts it at once.
    xrandr("--output", SECOND, "--mode", "1024x768", "--pos", "0x0")
    time.sleep(3)
    # The server says "connected" only after it was asked to look again, as xrandr does; the event comes after that.
    if f"{SECOND} connected" not in xrandr():
        blind("no second display")
    screen_changes(width)


def login(library: str) -> subprocess.Popen:
    daemon = subprocess.Popen(["xfsettingsd", "--replace", "--no-daemon"], env={**os.environ, "LD_PRELOAD": library})
    time.sleep(4)
    return daemon


def main() -> int:
    xrandr("--addmode", SECOND, "1024x768")
    xrandr("--output", FIRST, "--mode", "1920x1080", "--pos", "0x0")
    UNPLUGGED.touch()
    xfconf("-p", "/", "-r", "-R")  # what another run left
    xfconf("-p", "/Notify", "-n", "-t", "int", "-s", "2")  # mirror, and no window
    daemon = login(sys.argv[1])
    try:
        plug_in(1930)
        choose("1024x768", FIRST, SECOND)
        if size() != "1024x768":
            blind(f"the mirror did not come: {size()}")
        UNPLUGGED.touch()
        screen_changes(1940)
        after = size()
        daemon.terminate()
        daemon.wait()
        daemon = login(sys.argv[1])
        later = size()
        print(f"unplugged: {after}, at the next login: {later}, profile {xfconf('-p', '/ActiveProfile')}")
        if (after, later) != ("1920x1080", "1920x1080"):
            return 1
        choose("1024x768", FIRST)
        daemon.terminate()
        daemon.wait()
        daemon = login(sys.argv[1])
        print(f"1024x768 chosen for this display alone, at the next login: {size()}")
        if size() != "1024x768":
            return 1
        plug_in(1950)
        choose_side_by_side("1920x1080", "1024x768")
        if size() != "1920x1080":
            blind(f"the two beside each other did not come: {size()}")
        UNPLUGGED.touch()
        screen_changes(2950)
        after = size()
        daemon.terminate()
        daemon.wait()
        daemon = login(sys.argv[1])
        print(f"1920x1080 chosen with the projector beside it, unplugged: {after}, at the next login: {size()}")
        return 0 if (after, size()) == ("1920x1080", "1920x1080") else 1
    finally:
        daemon.kill()
        UNPLUGGED.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
