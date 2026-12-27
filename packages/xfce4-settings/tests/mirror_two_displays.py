"""The small window of xfce4-display-settings, right after a projector smaller than the screen was plugged in.

Run inside a D-Bus session on an X server with two displays (two-displays.conf), with the accessibility bus
(`in-container.sh`). The first display runs at 1920x1080 and the second at 1024x768, both at 0,0, as xfsettingsd starts
a new one: the projector shows the upper left corner, and "mirror" is the chosen button already. It is pressed. Exit
status 0 when both displays get the same size, 1 when nothing happens, 2 when the test could not see it."""

from __future__ import annotations

import subprocess
import sys
import time

from countdown import Atspi, blind, wait_for, xfconf

FIRST, SECOND = "DUMMY0", "DUMMY1"


def xrandr(*words: str) -> str:
    done = subprocess.run(["xrandr", *words], capture_output=True, text=True)
    if done.returncode:
        blind(f"xrandr {' '.join(words)}: {done.stderr}")
    return done.stdout


def main() -> int:
    xrandr("--output", FIRST, "--mode", "1920x1080", "--pos", "0x0")
    xrandr("--addmode", SECOND, "1024x768")
    xrandr("--output", SECOND, "--mode", "1024x768", "--pos", "0x0")
    running = [line for line in xrandr().splitlines() if " connected" in line]
    print("\n".join(running))
    if len(running) != 2 or "1920x1080+0+0" not in running[0] or "1024x768+0+0" not in running[1]:
        blind("the two displays are not there")
    dialog = subprocess.Popen([sys.argv[1], "-m"])
    try:
        chosen = wait_for("the chosen button", lambda node: node.get_role() == Atspi.Role.RADIO_BUTTON
                          and node.get_state_set().contains(Atspi.StateType.CHECKED))
        time.sleep(1)
        chosen.do_action(0)
        time.sleep(2)
        sizes = [xfconf("-p", f"/Default/{output}/Resolution") for output in (FIRST, SECOND)]
        print(f"after the press: {xfconf('-p', '/Schemes/Apply')} is applied, the sizes are {sizes}")
        return 0 if sizes[0] and sizes[0] == sizes[1] else 1  # the largest size that both have
    finally:
        dialog.kill()


if __name__ == "__main__":
    sys.exit(main())
