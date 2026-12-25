#!/usr/bin/python3
"""Opens xfce4-taskmanager and reads its window through the accessibility bus: is a loader of pictures in the list, and are
its words Vietnamese? Run by in-container.sh below xvfb-run and dbus-run-session. Exit 1 when one of them is wrong."""

import subprocess
import sys
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402

# What opens a picture, what draws a preview for Files, and the "bwrap" of a preview: stand-ins (in-container.sh).
LOADERS = (["/usr/libexec/glycin-loaders/2+/stand-in", "61.5"], ["/usr/bin/glycin-thumbnailer", "61.5"],
           ["/usr/bin/bwrap-stand-in", "61.5", "/tmp/cinnamon-desktop-thumbnailer-1D0D03"])
OTHER = "61.25"  # the argument of a program that has to stay in the list
ENGLISH = {"Filter on process name", "Starting task", "Changing task", "Terminating task", "Group CPU"}


def names(node: Atspi.Accessible, found: list[str], depth: int = 0) -> list[str]:
    if node is None or depth > 25:
        return found
    for text in (node.get_name(), node.get_description()):
        if text:
            found.append(text)
    for index in range(min(node.get_child_count(), 2000)):
        names(node.get_child_at_index(index), found, depth + 1)
    return found


def window() -> list[str]:
    desktop = Atspi.get_desktop(0)
    for index in range(desktop.get_child_count()):
        program = desktop.get_child_at_index(index)
        if program is not None and "taskmanager" in (program.get_name() or ""):
            return names(program, [])
    return []


def main() -> int:
    # With the whole command of each program, as a person can set it: the list otherwise says only "sh".
    subprocess.run(["xfconf-query", "-c", "xfce4-taskmanager", "-p", "/interface/full-command-line", "-n", "-t", "bool",
                    "-s", "true"], check=True)
    started = [*(subprocess.Popen(command) for command in LOADERS), subprocess.Popen(["/bin/sleep", OTHER]),
               subprocess.Popen(["xfce4-taskmanager"], stderr=subprocess.DEVNULL)]
    try:
        for _ in range(40):
            time.sleep(0.5)
            seen = window()
            if any(f"sleep {OTHER}" in name for name in seen):
                break
        else:
            print("the list does not show a running program:", seen[:40])
            return 2
        time.sleep(2)
        seen = window()
    finally:
        for process in started:
            process.kill()
    loaders = [name for name in seen if "glycin-" in name or "desktop-thumbnailer" in name]
    english = sorted(ENGLISH & set(seen))
    print("loaders of pictures in the list:", loaders)
    print("English words:", english)
    return 1 if loaders or english else 0


if __name__ == "__main__":
    sys.exit(main())
