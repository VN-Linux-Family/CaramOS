"""Xfce for session_check.py: what is on the screen (look), and what is wrong with it (problems).

Xfce's panel answers no questions about its plugins, so this looks from the outside: which windows the panel has and how
wide they are, before and after a program opens a window; which plugins run inside the panel's process (the three that
CaramOS has there: /proc/<pid>/maps); and whether the Start menu's window comes.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path

COMMAND = ("xfce4-session",)
# The Start menu is the one of CaramOS's look, which a new user has from the first login on, not Whisker.
INSIDE = ("libcaramos-launcher.so", "libdocklike.so", "libsystray.so")
WALLPAPERS = "/usr/share/backgrounds/CaramOS/"
WINDOW = re.compile(r'^\s+(?P<id>0x[0-9a-f]+) (?:"(?P<title>.*)"|\(has no name\)): \("[^"]*" "(?P<kind>[^"]*)"\)\s+'
                    r"(?P<width>\d+)x(?P<height>\d+)\+-?\d+\+-?\d+\s+\+(?P<x>-?\d+)\+(?P<y>-?\d+)")


def _out(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, timeout=20, check=False).stdout


def windows(tree: str, kind: str, shown: Callable[[str], bool] = lambda window: True) -> list[list]:
    """[title, x, y, width, height] of the windows of one program in the output of `xwininfo -root -tree`. The tree has
    those too that are not on the screen, as a Start menu that waits to be opened: `shown` is asked with the id."""
    found = [match for match in map(WINDOW.match, tree.splitlines()) if match and match["kind"] == kind]
    return [[match["title"] or "", *(int(match[name]) for name in ("x", "y", "width", "height"))] for match in found
            if int(match["width"]) > 10 and int(match["height"]) > 10 and shown(match["id"])]


def _panel() -> list[list]:
    return windows(_out("xwininfo", "-root", "-tree"), "Xfce4-panel",
                   lambda window: "IsViewable" in _out("xwininfo", "-id", window))


def _plugins_inside() -> list[str]:
    pid = _out("pgrep", "-x", "xfce4-panel").split()
    maps = Path(f"/proc/{pid[0]}/maps").read_text(encoding="utf-8") if pid else ""
    return [name for name in INSIDE if name in maps]


def ready() -> bool:
    return bool(_panel()) and len(_plugins_inside()) == len(INSIDE)


def _wallpapers() -> list[str]:
    """CaramOS's pictures that the desktop is set to: the look of the first login chooses one, and the screens that are
    not there keep CaramOS's default."""
    set_to = re.findall(r"/last-image\s+(/.+)$", _out("xfconf-query", "-c", "xfce4-desktop", "-l", "-v"), re.MULTILINE)
    return sorted({path for path in set_to if path.lower().startswith(WALLPAPERS.lower())})


def look(wait: Callable[[Callable[[], object]], object], picture: Callable[[str], str],
         window: Callable[[], None]) -> dict:
    facts: dict = {"screen": [int(number) for number in
                              re.findall(r"^\s+(?:Width|Height): (\d+)", _out("xwininfo", "-root"), re.MULTILINE)]}
    facts["panel"] = _panel()
    facts["inside"] = _plugins_inside()
    screen = _mean(picture("wallpaper"))
    ours = sorted(map(_mean, _wallpapers()), key=lambda mean: sum(abs(a - b) for a, b in zip(mean, screen)))
    facts["wallpaper"] = [ours[0] if ours else [], screen]
    facts["blank"] = [int(number) for number in re.findall(r"timeout:\s+(\d+)", _out("xset", "q"))[:1]]
    window()
    wait(lambda: _width(_panel()) > _width(facts["panel"]))
    facts["panel_with_a_window"] = _panel()
    picture("desktop")
    subprocess.Popen(["caramos-launcher"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait(lambda: _menu(_panel()))
    facts["menu"] = _menu(_panel())
    picture("menu")
    return facts


def _mean(picture: Path | str) -> list[int]:
    """The mean colour, each part from 0 to 255, of the right edge of a picture that fills the screen. A new user has
    the icons at the left and CaramOS's first window in the middle."""
    done = subprocess.run(
        ["convert", str(picture), "-resize", "1366x768^", "-gravity", "center", "-extent", "1366x768", "-gravity",
         "northeast", "-crop", "100x650+0+0", "+repage", "-resize", "1x1!", "-depth", "8", "rgb:-"],
        capture_output=True, timeout=30, check=False)
    return list(done.stdout[:3])


def _width(panel: list[list]) -> int:
    return sum(window[3] for window in panel)


def _menu(panel: list[list]) -> list | None:
    """The Start menu among the panel's windows: the only one that is much higher than the panel."""
    return next((window for window in panel if window[4] > 200 and window[3] > 200), None)


def expected(log: str) -> list[str]:
    """Nothing is passed over: only a crash counts in this log."""
    return []


def problems(facts: dict, log: str) -> list[str]:
    found = []
    width, height = facts["screen"]
    if not any(0 <= x < width and height - 80 < y < height for _, x, y, _, _ in facts["panel"]):
        found.append(f"no panel at the bottom of the screen: {facts['panel']}")
    for name in INSIDE:
        if name not in facts["inside"]:
            found.append(f"{name} does not run inside the panel")
    if _width(facts["panel_with_a_window"]) <= _width(facts["panel"]):
        found.append(f"an open window has no button in the taskbar: the panel stays {facts['panel']}")
    if not facts["menu"]:
        found.append("the Start menu does not open")
    ours, screen = facts["wallpaper"]
    if len(ours) != 3 or len(screen) != 3 or any(abs(a - b) > 12 for a, b in zip(ours, screen)):
        found.append(f"the wallpaper is not CaramOS's: mean colour {screen}, not {ours}")
    if facts["blank"] != [900]:
        found.append(f"the screen goes dark after {facts['blank']} seconds, not 900")
    crashed = [line for line in log.splitlines() if re.search(r"segfault|Segmentation|core dumped", line)]
    return found + [f"the session's log: {line.strip()[:300]}" for line in crashed]
