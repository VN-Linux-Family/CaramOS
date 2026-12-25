"""The countdown after "Apply" in xfce4-display-settings, on a computer whose profile "Default" is an old one.

Run inside a D-Bus session on an X server with RandR, with the accessibility bus (`in-container.sh`). The display runs at
scale 1 and "Default" has another one. The dialog is opened, 1.5 is set as the scale and "Apply" is pressed; nobody
confirms. Exit status 0 when "Default", which the dialog then applies, has scale 1; 1 when it does not; 2 when the test
could not see it. A profile keeps the scale as X wants it: 1.5 in the dialog is 1/1.5 there."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any, NoReturn

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402


def xfconf(*words: str) -> str:
    done = subprocess.run(["xfconf-query", "-c", "displays", *words], capture_output=True, text=True)
    return done.stdout.strip()


def find(node: Any, wanted: Callable[[Any], bool]) -> Any:
    if node is None:
        return None
    if wanted(node):
        return node
    for index in range(node.get_child_count()):
        found = find(node.get_child_at_index(index), wanted)
        if found is not None:
            return found
    return None


def blind(why: str) -> NoReturn:
    print(why, file=sys.stderr)
    sys.exit(2)


def wait_for(what: str, wanted: Callable[[Any], bool], seconds: int = 30) -> Any:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = find(Atspi.get_desktop(0), wanted)
        if found is not None:
            return found
        time.sleep(0.5)
    blind(f"not found in the dialog: {what}")


def main() -> int:
    output = subprocess.run("xrandr | awk '/ connected/ {print $1; exit}'", shell=True, capture_output=True,
                            text=True).stdout.strip()
    scale = f"/Default/{output}/Scale"
    xfconf("-p", scale, "-n", "-t", "double", "-s", "2")
    print(f"output {output}, the old Default says {xfconf('-p', scale)}")
    dialog = subprocess.Popen([sys.argv[1]])
    try:
        field = wait_for("the scale", lambda node: node.get_role() == Atspi.Role.SPIN_BUTTON
                         and node.get_value_iface() is not None and abs(node.get_current_value() - 1) < 1e-6
                         and node.get_maximum_value() < 100)
        field.set_current_value(1.5)
        apply = wait_for("Apply", lambda node: node.get_role() == Atspi.Role.PUSH_BUTTON and node.get_name() == "Apply"
                         and node.get_state_set().contains(Atspi.StateType.SENSITIVE))
        apply.do_action(0)
        time.sleep(1)
        tried = xfconf("-p", f"/Temp/{output}/Scale")
        print(f"tried: {tried}")
        if not tried.startswith("0.66"):
            blind("the change was not tried: this test sees nothing")
        time.sleep(13)  # ten seconds and nobody confirms
        applied, back = xfconf("-p", "/Schemes/Apply"), xfconf("-p", scale)
        print(f"after the countdown: {applied} is applied, its scale is {back}")
        return 0 if applied == "Default" and back.startswith("1.0") else 1
    finally:
        dialog.kill()


if __name__ == "__main__":
    sys.exit(main())
