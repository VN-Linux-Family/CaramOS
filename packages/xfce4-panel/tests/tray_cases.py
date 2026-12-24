#!/usr/bin/python3
"""Is a tray icon of the old kind on the screen, in its place? Runs in the container of `make test`.

Every case has its own X server without a graphics card (Xvfb), D-Bus session, settings and panel, with the tray
inside the panel's process, as on CaramOS. The icons are plain colours. A case passes when each colour that ought to
be seen fills its icon's own window on the screen and is nowhere else, and a hidden one is nowhere.

    tray_cases.py [CASE...]     exit 0: every case passes
"""

import concurrent.futures
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from Xlib import X, display

HERE = Path(__file__).resolve().parent
WIDTH, HEIGHT = 1000, 700
ICONS = {"red": "e01010", "green": "10c020", "blue": "1030e0"}
# position: 8 and 10 bottom left and centre, 4 bottom right, 12 top centre; mode 1 is a vertical panel (5 left, 1 right)
CASES = {
    "bottom": {},
    "bottom-composited-desktop": {"compositor": True},
    "alone": {"before": False},
    "top": {"p": 6},
    "left-edge": {"p": 5, "mode": 1},
    "right-edge": {"p": 1, "mode": 1},
    "two-rows": {"size": 56, "single_row": False, "icon_size": 22},
    "scale-2": {"scale": 2},
    "scale-2-right-edge": {"scale": 2, "p": 1, "mode": 1},
    "no-alpha": {"kind": "rgb"},
    "hidden": {"hidden": ["green"]},
    "hidden-shown": {"hidden": ["green"], "press": True},
}


def settings(case):
    strings = "".join(f'<value type="string" value="{n}"/>' for n in case.get("hidden", []))
    hidden = f'<property name="hidden-legacy-items" type="array">{strings}</property>' if strings else ""
    # A launcher without items is a button; it stands before the tray, as the clock or the dock do in the looks.
    plugins = '<value type="int" value="1"/>' * case.get("before", True) + '<value type="int" value="2"/>'
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<channel name="xfce4-panel" version="1.0">
  <property name="configver" type="int" value="2"/>
  <property name="panels" type="array"><value type="int" value="1"/>
    <property name="panel-1" type="empty">
      <property name="position" type="string" value="p={case.get("p", 8)};x=0;y=0"/>
      <property name="mode" type="uint" value="{case.get("mode", 0)}"/>
      <property name="length" type="uint" value="60"/>
      <property name="position-locked" type="bool" value="true"/>
      <property name="size" type="uint" value="{case.get("size", 48)}"/>
      <property name="plugin-ids" type="array">{plugins}</property>
    </property>
  </property>
  <property name="plugins" type="empty">
    <property name="plugin-1" type="string" value="launcher"/>
    <property name="plugin-2" type="string" value="systray">
      <property name="icon-size" type="int" value="{case.get("icon_size", 20)}"/>
      <property name="square-icons" type="bool" value="false"/>
      <property name="single-row" type="bool" value="{str(case.get("single_row", True)).lower()}"/>
      {hidden}
    </property>
  </property>
</channel>
"""


class Session:
    def __init__(self, number, case, home):
        self.case, self.number = case, number
        self.children = []
        self.log = open(home / "log", "w+")
        folder = home / ".config/xfce4/xfconf/xfce-perchannel-xml"
        folder.mkdir(parents=True)
        (folder / "xfce4-panel.xml").write_text(settings(case))
        runtime = home / "run"
        runtime.mkdir(mode=0o700)
        self.env = {"PATH": os.environ["PATH"], "HOME": str(home), "DISPLAY": f":{number}", "LC_ALL": "C.UTF-8",
                    "XDG_RUNTIME_DIR": str(runtime), "GDK_SCALE": str(case.get("scale", 1)), "NO_AT_BRIDGE": "1"}

    def start(self, *command, **kwargs):
        child = subprocess.Popen(command, env=self.env, text=True, start_new_session=True,
                                 **{"stdout": self.log, "stderr": self.log, **kwargs})
        self.children.append(child)
        return child

    def stop(self):
        for child in reversed(self.children):
            child.kill()
            child.wait()


def wait(what, condition, seconds=25):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if result := condition():
                return result
        except Exception:  # the X server is not up yet
            pass
        time.sleep(0.2)
    raise AssertionError(f"waited {seconds} s for {what}")


def picture(d):
    raw = d.screen().root.get_image(0, 0, WIDTH, HEIGHT, X.ZPixmap, 0xFFFFFFFF).data
    return raw if isinstance(raw, bytes) else raw.encode("latin-1")


def bounds(raw, colour):
    """(left, top, right, bottom, number of pixels) of a colour on the screen, or None."""

    pixel = bytes.fromhex(colour)[::-1]
    found, at = [], raw.find(pixel)
    while at != -1:
        if at % 4 == 0:
            found.append(divmod(at // 4, WIDTH))
        at = raw.find(pixel, at + 1)
    if not found:
        return None
    ys, xs = [y for y, _ in found], [x for _, x in found]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1, len(found)


def place(d, window):
    """(left, top, right, bottom) of the icon's own window on the screen."""

    window = d.create_resource_object("window", window)
    size = window.get_geometry()
    corner = d.screen().root.translate_coords(window, 0, 0)
    return corner.x, corner.y, corner.x + size.width, corner.y + size.height


def look(d, windows, hidden):
    """What is wrong on the screen now: a list of sentences."""

    raw, wrong = picture(d), []
    for name, window in windows.items():
        seen, where = bounds(raw, ICONS[name]), place(d, window)
        if name in hidden:
            if seen:
                wrong.append(f"{name} is hidden and on the screen at {seen[:4]}")
        elif not (0 <= where[0] < where[2] <= WIDTH and 0 <= where[1] < where[3] <= HEIGHT):
            wrong.append(f"{name} has no place on the screen: {where}")
        elif not seen:
            wrong.append(f"{name} is not on the screen; its place is {where}")
        elif seen[:4] != where or seen[4] != (where[2] - where[0]) * (where[3] - where[1]):
            wrong.append(f"{name} is at {seen[:4]} ({seen[4]} pixels); its place is {where}")
    return wrong


def press_arrow(d, windows):
    """Press the button that shows the hidden icons: it is the last thing of the tray, after the icons."""

    from Xlib.ext import xtest

    right = max(place(d, window)[2] for name, window in windows.items() if name != "green")
    middle = (place(d, windows["red"])[1] + place(d, windows["red"])[3]) // 2
    d.screen().root.warp_pointer(right + 8, middle)
    d.sync()
    time.sleep(0.3)
    for kind in (X.ButtonPress, X.ButtonRelease):
        xtest.fake_input(d, kind, 1)
        d.sync()
        time.sleep(0.1)
    d.screen().root.warp_pointer(WIDTH // 2, HEIGHT // 3)
    d.sync()


def run(number, name):
    case = CASES[name]
    # xfconfd may still write its settings when the case is over: then the folder stays, the container goes anyway.
    with tempfile.TemporaryDirectory(prefix="tray-", ignore_cleanup_errors=True) as folder:
        session = Session(number, case, Path(folder))
        try:
            session.start("Xvfb", f":{number}", "-screen", "0", f"{WIDTH}x{HEIGHT}x24", "-nolisten", "tcp",
                          stderr=subprocess.DEVNULL)
            d = wait("the X server", lambda: display.Display(f":{number}"))
            bus = session.start("dbus-daemon", "--session", "--nofork", "--print-address", stdout=subprocess.PIPE)
            session.env["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().strip()
            if case.get("compositor"):
                session.start("xfwm4", "--compositor=on", "--vblank=off")
                wait("the compositor", lambda: d.get_selection_owner(d.intern_atom("_NET_WM_CM_S0")))
            session.start("xfce4-panel", "--disable-wm-check")
            wait("the tray", lambda: d.get_selection_owner(d.intern_atom("_NET_SYSTEM_TRAY_S0")))
            # The panel starts wrapper-2.0 for a plugin that is not to run inside it.
            assert subprocess.run(["pgrep", "-x", "wrapper-2.0"], stdout=subprocess.DEVNULL).returncode == 1, \
                "the tray runs in a process of its own, not in the panel's"
            windows = {}
            for icon, colour in ICONS.items():
                child = session.start(sys.executable, str(HERE / "tray_icon.py"), icon, colour,
                                      case.get("kind", "rgba"), stdout=subprocess.PIPE)
                windows[icon] = int(child.stdout.readline())
            hidden = set(case.get("hidden", []))
            if case.get("press"):
                wait("the icons that are not hidden to have a place", lambda: all(
                    place(d, window)[0] > 0 for icon, window in windows.items() if icon not in hidden))
                time.sleep(1)
                press_arrow(d, windows)
                hidden = set()
            # Icons come one after the other and move each other: right for two looks in a row, or wrong after 6 s.
            end, good, wrong = time.monotonic() + 6, 0, []
            while time.monotonic() < end and good < 2:
                time.sleep(0.5)
                wrong = look(d, windows, hidden)
                good = 0 if wrong else good + 1
            return wrong if good < 2 else []
        except (AssertionError, ValueError) as error:
            session.log.seek(0)
            return [f"{error}\n{session.log.read()[-1500:]}"]
        finally:
            session.stop()


def main():
    names = sys.argv[1:] or list(CASES)
    failed = 0
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for name, wrong in zip(names, pool.map(run, range(50, 50 + len(names)), names)):
            print(f"{'FAIL' if wrong else 'ok  '} {name}")
            for line in wrong:
                print(f"       {line}")
            failed += bool(wrong)
    print(f"{len(names) - failed} of {len(names)} pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
