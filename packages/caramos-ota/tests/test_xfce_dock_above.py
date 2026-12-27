"""CaramOS Looks on Xfce: the apps' see-through panel stays above the bar it lies over, after every login.

The CaramOS and the Windows looks have a bar along the whole edge and the apps in a panel of their own in its middle.
xfwm4 raises the panel that is clicked, so after one click on the start button the bar was over the apps: they went
pale and a click on them opened nothing (1.6.0 in a virtual machine, 23/12). customize/xfce.py's keep_middle_above()
keeps the apps' panel above, but nothing started it at a normal login: customize/session.py had something to do only
after a change without "Giữ" and for broken bars. Up to 1.7.0.2 it was kept above every window, films in full screen
too (26/12): now it belongs to its bar, and xfwm4 raises the two together, below a window in full screen.

The logins here run the real session.py, with stubs beside it that write their names down: "session" is the engine
started for its session step, "gi" is the wait for the panel's windows, which begins with loading GTK. The stub says
that there is no GTK, so the wait ends there; the wait itself is tested on a desktop made of plain objects.

"Góc nóng" had the same fault: only engine.session() started xfce4-caramos-plugin's caramos-hot-corner again, so the
corner that was picked did nothing after the next login. Its program is a stub here too, which writes its arguments down.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import quoteattr

from test_customize_packaging import APP, CARAMOS_XFCE, ROOT, vendored

LOGIN = ROOT / "usr/share/caramos-ota/look-system/caramos-look-login"
PLUGINS = '"/usr/share/xfce4/panel/plugins"'  # xfce.PLUGINS, a folder of the test's in the copy
LOG = "import sys\nopen({log!r}, 'a').write({what} + '\\n')\n"
START, DOCK, TRAY = 1, 2, 3
TYPES = {START: "whiskermenu", DOCK: "docklike", TRAY: "systray"}

# {panel number: (snap position, length, plugins)}, as engine.xfce_layout has them
BAR = {1: ("12", 100, [START, TRAY]), 2: ("10", 1, [DOCK])}  # the CaramOS look, light and dark
WINDOWS = {1: ("12", 100, [TRAY]), 2: ("10", 1, [START, DOCK])}
ISLANDS = {1: ("8", 1, [START]), 2: ("10", 1, [DOCK]), 3: ("4", 1, [TRAY])}  # Hyprland, the old look
MAC = {1: ("10", 1, [DOCK]), 2: ("11", 100, [START, TRAY])}  # the dock at the bottom, the bar on top
CLOCK = {1: ("11", 100, [START, TRAY]), 2: ("9", 1, [TRAY]), 3: ("8", 1, [DOCK])}  # the clock in the middle on top
CORNER = "caramos-hot-corner --place top-left --action scale"  # what a login starts for "top-left scale"


def values(panels: dict) -> dict:
    """xfce.xml_channel("xfce4-panel") for such panels."""
    out = {"/panels": [str(n) for n in panels]}
    for n, (position, length, ids) in panels.items():
        out.update({f"/panels/panel-{n}/position": f"p={position};x=0;y=0", f"/panels/panel-{n}/length": str(length),
                    f"/panels/panel-{n}/plugin-ids": [str(i) for i in ids]})
    return out


def channel(panels: dict) -> str:
    """xfconf's file of them."""
    def array(name: str, items, inside: str = "") -> str:
        return (f'<property name="{name}" type="array">' + "".join(f'<value type="int" value="{i}"/>' for i in items)
                + f"{inside}</property>")
    each = "".join(
        f'<property name="panel-{n}" type="empty">'
        f'<property name="position" type="string" value="p={position};x=0;y=0"/>'
        f'<property name="length" type="uint" value="{length}"/>{array("plugin-ids", ids)}</property>'
        for n, (position, length, ids) in panels.items())
    held = sorted({i for _position, _length, ids in panels.values() for i in ids})
    plugins = "".join(f'<property name="plugin-{i}" type="string" value={quoteattr(TYPES[i])}/>' for i in held)
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<channel name="xfce4-panel" version="1.0">'
            f'{array("panels", panels, each)}<property name="plugins" type="empty">{plugins}</property></channel>\n')


class LoginTests(unittest.TestCase):
    """What a login starts, and that it does not load GTK or the engine to find out."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="caramos-dock-above-")
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.ran = self.home / "ran"
        self.look = self.home / "look"
        self.look.mkdir()
        plugins = self.home / "plugins"
        plugins.mkdir()
        for name in TYPES.values():
            (plugins / f"{name}.desktop").touch()
        (self.look / "session.py").write_bytes((APP / "session.py").read_bytes())
        xfce = (APP / "xfce.py").read_text(encoding="utf-8")
        self.assertEqual(1, xfce.count(PLUGINS))
        # A program that session.py leaves behind is waited for here, so that what it writes is there in its place.
        (self.look / "xfce.py").write_text(xfce.replace(PLUGINS, repr(str(plugins)))
                                           + "\n\nstart_detached = subprocess.check_call\n", encoding="utf-8")
        self.stub("motion", "'motion'", quiet=True)
        self.stub("engine", "' '.join(sys.argv[1:]) if __name__ == '__main__' else 'engine loaded'")
        for name in ("apply", "download"):
            self.stub(name, f"'{name} loaded'")
        self.stub("gi", "'gi'", "raise ImportError('no GTK here')\n")
        self.conf = self.home / ".config/caramos/look"
        self.conf.mkdir(parents=True)

    def stub(self, name: str, what: str, then: str = "", quiet: bool = False) -> None:
        (self.look / f"{name}.py").write_text("" if quiet else LOG.format(log=str(self.ran), what=what) + then)

    def account(self, panels: dict | None, *marks: str) -> None:
        """The account's bars, and the files of CaramOS Looks it has."""
        if panels is not None:
            file = self.home / ".config/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(channel(panels), encoding="utf-8")
        for mark in marks:
            (self.conf / mark).write_text("{}", encoding="utf-8")

    def xfconfd(self, panels: dict) -> None:
        """What xfconfd answers about the bars."""
        (self.look / "apply.py").write_text("SKIP_SAME = False\n")  # xfce.query() looks at it
        lines = {p: [f"Value is an array with {len(v)} items:", "", *v] if isinstance(v, list) else [v]
                 for p, v in values(panels).items()}
        query = self.home / "bin/xfconf-query"
        query.parent.mkdir(exist_ok=True)
        query.write_text(f"#!{sys.executable}\nimport sys\n"
                         f"assert sys.argv[1:4] == ['-c', 'xfce4-panel', '-p'], sys.argv\n"
                         f"print('\\n'.join({lines!r}[sys.argv[4]]))\n")
        query.chmod(0o755)

    def corner(self, kept: str | None = "top-left scale\n", program: bool = True) -> None:
        """"Góc nóng" as xfce.write_hot_corner() leaves it, and xfce4-caramos-plugin's program."""
        if kept is not None:
            file = self.home / ".local/share/caramos/look/hot-corner"
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(kept, encoding="utf-8")
        if program:
            file = self.home / "bin/caramos-hot-corner"
            file.parent.mkdir(exist_ok=True)
            file.write_text(f'#!/bin/sh\necho "caramos-hot-corner $*" >> "{self.ran}"\n', encoding="utf-8")
            file.chmod(0o755)

    def login(self, desktop: str = "XFCE") -> list[str]:
        """The whole login step, caramos-look-login: what it started."""
        script = self.home / "login"
        script.write_text(LOGIN.read_text(encoding="utf-8")
                          .replace("look=/usr/share/caramos-ota/customize", f"look={self.look}", 1)
                          .replace("/etc/caramos/look/system.json", str(self.home / "no-system.json"))
                          .replace(CARAMOS_XFCE, str(self.home))
                          .replace("/usr/bin/python3", sys.executable), encoding="utf-8")
        return self.started(["sh", str(script)], desktop)

    def started(self, command: list[str], desktop: str = "XFCE") -> list[str]:
        self.ran.unlink(missing_ok=True)
        env = {"HOME": str(self.home), "PATH": f"{self.home / 'bin'}:/usr/bin:/bin", "XDG_CURRENT_DESKTOP": desktop,
               "XDG_CONFIG_DIRS": str(self.home / "nothing")}
        done = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        return self.ran.read_text(encoding="utf-8").splitlines() if self.ran.exists() else []

    def test_a_normal_login_puts_the_apps_above_their_bar(self) -> None:
        for name, panels in (("CaramOS", BAR), ("Windows", WINDOWS), ("clock on top", CLOCK)):
            with self.subTest(look=name):
                self.account(panels, "active.json")
                self.assertEqual(["gi"], self.login())  # once, without the engine; and no GTK is no error

    def test_the_first_session_of_a_new_account(self) -> None:
        """engine.first_login() puts the look on right before that session. xfconfd writes its files 5 s after a
        change: they still have the old look's islands, and only xfconfd itself knows the new bars."""
        self.account(ISLANDS, "active.json", "first-look")
        self.xfconfd(BAR)
        self.assertEqual(["gi"], self.login())
        (self.conf / "first-look").unlink()  # the chooser is done; every later login reads the files
        self.assertEqual([], self.login())

    def test_nothing_starts_where_no_panel_lies_over_a_bar(self) -> None:
        for name, panels in (("islands", ISLANDS), ("macOS", MAC)):
            with self.subTest(look=name):
                self.account(panels, "active.json")
                self.assertEqual([], self.login())

    def test_nothing_starts_without_a_look(self) -> None:
        self.account(BAR)  # such bars made by hand
        self.assertEqual([], self.login())
        self.assertEqual([], self.started([sys.executable, "-I", str(self.look / "session.py")]))

    def test_nothing_starts_on_cinnamon(self) -> None:
        self.account(BAR, "active.json")
        self.assertEqual([], self.login("X-Cinnamon"))

    def test_a_change_left_waiting_is_the_engines_alone(self) -> None:
        """engine.session() puts the panel above itself, once the bars are back."""
        self.account(BAR, "active.json", "pending")
        self.assertEqual(["session"], self.login())
        (self.conf / "active.json").unlink()
        self.assertEqual(["session"], self.login())

    def test_broken_bars_are_the_engines_alone(self) -> None:
        self.account({**BAR, 2: ("10", 1, [TRAY])}, "active.json")
        self.assertEqual(["session"], self.login())

    def test_repair_off_is_for_the_repair_only(self) -> None:
        self.account(BAR, "active.json", "repair-off")
        self.assertEqual(["gi"], self.login())
        self.account({**BAR, 2: ("10", 1, [TRAY])})  # no dock, and the person did not want it repaired
        self.assertEqual(["gi"], self.login())
        self.account(ISLANDS)
        self.assertEqual([], self.login())

    def test_the_hot_corner_starts_at_every_login(self) -> None:
        """Once, whatever the bars are, and before the wait for the panel, which can take its time."""
        self.corner()
        for name, panels, then in (("Hyprland", ISLANDS, []), ("macOS", MAC, []), ("CaramOS", BAR, ["gi"])):
            with self.subTest(look=name):
                self.account(panels, "active.json")
                self.assertEqual([CORNER, *then], self.login())
        self.account({**BAR, 2: ("10", 1, [TRAY])}, "repair-off")
        self.assertEqual([CORNER, "gi"], self.login())

    def test_the_hot_corner_of_a_look_from_before_the_desktop(self) -> None:
        """engine.first_login(): nothing to start yet, but the file is there for the session that comes."""
        self.corner(None)
        self.assertEqual([], self.started([sys.executable, "-IB", "-c", f"""if True:
            import sys
            sys.path.insert(0, {str(APP)!r})
            import apply, xfce
            apply.LIVE = False
            xfce.write_hot_corner(["top-left", "scale"])"""]))
        self.account(ISLANDS, "active.json", "first-look")
        self.xfconfd(BAR)
        self.assertEqual([CORNER, "gi"], self.login())

    def test_no_hot_corner_starts_nothing(self) -> None:
        """An account without one reads no more than that: no other part of CaramOS Looks is loaded to find out."""
        self.account(ISLANDS, "active.json")
        self.corner(None)
        self.assertEqual([], self.login())
        for kept in ("", "top-left\n"):  # a full disk
            self.corner(kept)
            self.assertEqual([], self.login())
        self.corner()
        self.assertEqual([], self.login("X-Cinnamon"))
        (self.home / "bin/caramos-hot-corner").unlink()  # a plugin older than it, or taken away
        self.assertEqual([], self.login())

    def test_the_engine_starts_the_hot_corner_by_itself(self) -> None:
        """engine.session() does it once the bars are back: session.py leaves it to it."""
        self.corner()
        self.account({**BAR, 2: ("10", 1, [TRAY])}, "active.json")
        self.assertEqual(["session"], self.login())
        self.account(ISLANDS, "pending")
        self.assertEqual(["session"], self.login())


class HotCornerTests(unittest.TestCase):
    def test_once_after_a_look_was_put_on(self) -> None:
        """engine.session() with bars to repair: the look starts the corner, and session_start() comes milliseconds
        later. caramos-hot-corner ends the one before it by its pid file, but two that start together do not see each
        other: both stay, and each move into the corner hides the windows and brings them back."""
        xfce = vendored("xfce")
        with tempfile.TemporaryDirectory(prefix="caramos-dock-above-") as directory:
            kept = Path(directory) / "look/hot-corner"

            def started(*steps) -> list[list[str]]:
                """What a new process that does these steps starts."""
                with mock.patch.object(xfce, "HOT_CORNER_SET", kept), mock.patch.object(xfce, "live", lambda: True), \
                        mock.patch.object(xfce, "HOT_CORNER_RUNS", False, create=True), \
                        mock.patch.object(xfce.shutil, "which", lambda name: name), \
                        mock.patch.object(xfce, "start_detached") as start:
                    for name, *corner in steps:
                        getattr(xfce, name)(*corner)
                return [call.args[0] for call in start.call_args_list]
            self.assertEqual([CORNER.split()], started(("write_hot_corner", ["top-left", "scale"]), ("session_start",)))
            self.assertEqual([CORNER.split()], started(("session_start",)))  # the next login
            other = ["caramos-hot-corner", "--place", "top-right", "--action", "expo"]  # CaramOS Looks, look after look
            self.assertEqual([CORNER.split(), other], started(("write_hot_corner", ["top-left", "scale"]),
                                                              ("write_hot_corner", ["top-right", "expo"])))


class OverBarsTests(unittest.TestCase):
    def test_the_count_is_the_one_of_the_layouts(self) -> None:
        """Every look, light and dark, as it comes and with the bar on top, the clock in the middle or the apps at the
        left: xfce.over_bars() reads from the panels what engine.xfce_layout marks with "struts": False."""
        engine, xfce = vendored("engine"), vendored("xfce")
        modules = engine.load_modules()
        changes = ([], ["--use", "topbar=menubar", "--set", "topbar.clock_place=center"],
                   *(["--set", f"taskbar.{o}"] for o in ("position=top", "tray_clock=center", "apps_place=left",
                                                         "apps_labels=true", "joined=false")))
        as_they_come, counts = {}, set()
        with mock.patch.object(engine, "PLUGIN_FEATURES", Path("/nonexistent")):
            for file in sorted(engine.PRESETS.glob("*.json")):
                look = engine.load_preset(file.stem)
                if look.get("restore"):  # CaramOS's own look before 1.6.0: its panels are Xfce's defaults
                    continue
                for variant in ("light", "dark"):
                    for change in changes:
                        with self.subTest(look=file.stem, variant=variant, change=change):
                            chosen = engine.parse_changes(change, {k: dict(v) for k, v in look["modules"].items()})
                            chosen = engine.resolve(modules, chosen, variant)
                            panels = engine.xfce_layout(modules, chosen, look.get("pins"))
                            want = sum(p.get("struts") is False for p in panels)
                            read = values({n: (p["position"], p["length"], p["plugins"])
                                           for n, p in enumerate(panels, start=1)}).get
                            self.assertEqual(want, xfce.over_bars(read))
                            counts.add(want)
                            if not change:
                                as_they_come[file.stem, variant] = want
        both = {name for name, variant in as_they_come if as_they_come[name, "light"] and as_they_come[name, "dark"]}
        self.assertLessEqual({"caramos", "caramos-dark", "win-light", "win-dark"}, both)
        self.assertEqual({0, 1, 2}, counts)  # two: the clock over the top bar, the apps over theirs

    def test_an_account_without_panels(self) -> None:
        self.assertEqual(0, vendored("xfce").over_bars({}.get))


class StartButtonTests(unittest.TestCase):
    def test_a_panel_that_the_launcher_started_again(self) -> None:
        """Another Start menu on the same bar: `caramos-launcher --use` restarts the panel itself. Its new process may
        not be there yet when the command returns."""
        xfce = vendored("xfce")
        for name, pids, times in (("the same", ["10", "10"], 0), ("another", ["10", "11"], 1),
                                  ("not there yet", ["10", None], 1), ("before the desktop starts", [None, None], 0)):
            with self.subTest(panel=name), mock.patch.object(xfce.subprocess, "run") as run, \
                    mock.patch.object(xfce, "panel_pid", side_effect=pids), \
                    mock.patch.object(xfce, "panel_above_soon") as soon:
                xfce.use_start_button("whiskermenu")
                self.assertEqual(["caramos-launcher", "--use", "whisker"], run.call_args.args[0])
                self.assertEqual(times, soon.call_count)


class Window:
    """A window as Wnck has it."""

    def __init__(self, number: int, geometry: tuple, name: str = "xfce4-panel", kind: str = "dock") -> None:
        self.number, self.geometry, self.name, self.kind = number, geometry, name, kind
        self.owner: Window | None = None  # WM_TRANSIENT_FOR
        self.asked, self.deaf = 0, 0  # asked: times it was given an owner; deaf: how many of them are lost
        self.raised = 0
        self.above = False  # _NET_WM_STATE_ABOVE, over full-screen windows too
        self.gone = False  # closed since its number was read

    def get_xid(self) -> int:
        return self.number

    def get_geometry(self) -> tuple:
        return self.geometry

    def get_window_type(self) -> str:
        return self.kind

    def get_class_instance_name(self) -> str:
        return self.name

    def get_transient(self) -> Window | None:
        return self.owner

    def is_above(self) -> bool:
        return self.above

    def make_above(self) -> None:
        self.above = True

    def unmake_above(self) -> None:
        self.above = False


class Display:
    """X11's display as Gdk has it: an error of X ends the program unless it is trapped."""

    def __init__(self) -> None:
        self.traps = 0

    def error_trap_push(self) -> None:
        self.traps += 1

    def error_trap_pop_ignored(self) -> None:
        self.traps -= 1


class Foreign:
    """The same window as Gdk has it."""

    def __init__(self, window: Window, display: Display) -> None:
        self.window, self.display = window, display

    def set_transient_for(self, bar: Foreign) -> None:
        if self.window.gone and not self.display.traps:
            raise SystemExit("BadWindow (invalid Window parameter)")
        self.window.asked += 1
        if self.window.asked > self.window.deaf:
            self.window.owner = bar.window

    def raise_(self) -> None:
        self.window.raised += 1


class KeepMiddleAboveTests(unittest.TestCase):
    """The wait on a desktop whose clock runs only while it sleeps."""

    def setUp(self) -> None:
        self.xfce = vendored("xfce")
        self.now = 0.0
        self.windows: list[tuple[float, Window]] = []  # (from when it is there, the window)
        for name, value in (("monotonic", lambda: self.now), ("sleep", self.sleep)):
            patcher = mock.patch.object(self.xfce.time, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def wait(self, count: int | None, display: object | None = "a display", **options) -> int:
        display = Display() if display == "a display" else display
        def there() -> list[Window]:
            return [window for since, window in self.windows if since <= self.now]
        screen = types.SimpleNamespace(force_update=lambda: None, get_windows=there)
        gi = types.ModuleType("gi")
        asked = {}  # Gdk without a version is the newest there is, 4.0, and Gtk 3 does not load any more
        gi.require_version = asked.__setitem__
        repository = types.ModuleType("gi.repository")
        repository.Gdk = types.SimpleNamespace(Display=types.SimpleNamespace(get_default=lambda: display))
        found = {window.get_xid(): Foreign(window, display) for _since, window in self.windows}
        repository.GdkX11 = types.SimpleNamespace(X11Window=types.SimpleNamespace(
            foreign_new_for_display=lambda _display, xid: found.get(xid)))
        repository.Gtk = types.SimpleNamespace(events_pending=lambda: False, main_iteration=lambda: None)
        repository.Wnck = types.SimpleNamespace(Screen=types.SimpleNamespace(get_default=lambda: screen),
                                                WindowType=types.SimpleNamespace(DOCK="dock"))
        with mock.patch.dict(sys.modules, {"gi": gi, "gi.repository": repository}):
            above = self.xfce.keep_middle_above(count, **options)
        if count:
            self.assertEqual({"Gdk": "3.0", "GdkX11": "3.0", "Gtk": "3.0", "Wnck": "3.0"}, asked)
        return above

    def bar(self, since: float = 0.0, x: int = 0, width: int = 1920, y: int = 1032) -> tuple[Window, Window]:
        """A bar and the apps' panel in its middle."""
        number = 10 * len(self.windows)
        whole = Window(number + 1, (x, y, width, 48))
        middle = Window(number + 2, (x + width // 2 - 100, y, 200, 48))
        self.windows += [(since, whole), (since, middle)]
        return whole, middle

    def test_only_the_panel_over_the_bar_belongs_to_it(self) -> None:
        whole, middle = self.bar()
        others = [Window(90, (900, 1032, 100, 48), name="plank"), Window(91, (900, 500, 300, 200), kind="normal"),
                  Window(92, (900, 0, 200, 40)), Window(93, (2000, 1032, 200, 48))]  # another edge, another monitor
        self.windows += [(0.0, window) for window in others]
        self.assertEqual(1, self.wait(1))
        self.assertEqual([None, whole, None, None, None, None],
                         [window.owner for window in (whole, middle, *others)])
        self.assertEqual([0, 1, 0, 0, 0, 0], [window.raised for window in (whole, middle, *others)])
        self.assertLess(self.now, 2)

    def test_a_panel_along_the_side_stays_as_it_is(self) -> None:
        """Unity's launcher beside a top bar with the clock in its middle, or a panel of the person's own beside the
        bar below: it touches the bar's end, and above it would cover the Start button there."""
        for y, height in ((0, 26), (1032, 48)):
            with self.subTest(bar=y):
                self.windows.clear()
                side = Window(90, (0, 0, 64, 1080))
                whole = Window(91, (0, y, 1920, height))
                middle = Window(92, (900, y, 120, height))
                self.windows += [(self.now, side), (self.now, whole), (self.now + 3, middle)]
                self.assertEqual(1, self.wait(1))
                self.assertEqual([0, 0, 1], [window.asked for window in (side, whole, middle)])

    def test_no_panel_lies_over_a_film(self) -> None:
        """_NET_WM_STATE_ABOVE, which the panels had up to 1.7.0.2, lies over a window in full screen (26/12)."""
        whole, middle = self.bar()
        self.assertEqual(1, self.wait(1))
        self.assertFalse(whole.is_above() or middle.is_above())
        middle.make_above()  # left by the version before, in a session that goes on after the update
        self.assertEqual(1, self.wait(1))
        self.assertFalse(middle.is_above())
        self.assertIs(whole, middle.owner)

    def test_one_that_belongs_to_its_bar_already_is_left_alone(self) -> None:
        """The second of two that wait, after a repair or a look for every account."""
        whole, middle = self.bar()
        middle.owner = whole
        self.assertEqual(1, self.wait(1))
        self.assertEqual((0, 0, 0.0), (middle.asked, middle.raised, self.now))

    def test_a_panel_that_went_to_another_bar(self) -> None:
        first, middle = self.bar()
        second = Window(90, (0, 0, 1920, 48))
        self.windows.append((0.0, second))
        self.assertEqual(1, self.wait(1))
        middle.geometry = (860, 0, 200, 48)
        self.assertEqual(1, self.wait(1))
        self.assertIs(second, middle.owner)

    def test_a_panel_that_comes_late(self) -> None:
        """A slow disk at login: up to 1.6.0 the wait ended after 20 s."""
        whole, middle = self.bar(since=70)
        self.assertEqual(1, self.wait(1))
        self.assertIs(whole, middle.owner)
        self.assertLess(self.now, 72)

    def test_a_panel_that_never_comes(self) -> None:
        self.assertEqual(0, self.wait(1))
        self.assertTrue(60 <= self.now <= 150, self.now)

    def test_two_monitors(self) -> None:
        """A bar is as wide as its own monitor, and its middle is not the one of the screen."""
        for x in (0, 1920):
            with self.subTest(monitor=x):
                self.windows.clear()
                whole, middle = self.bar(x=x)
                self.assertEqual(1, self.wait(1))
                self.assertIs(whole, middle.owner)

    def test_a_bar_at_both_edges(self) -> None:
        """The windows come one after the other: the first pair is not the end."""
        above, clock = self.bar(y=0)
        below, apps = self.bar(since=3)
        self.assertEqual(2, self.wait(2))
        self.assertEqual((above, below), (clock.owner, apps.owner))

    def test_a_window_that_closes_in_that_instant(self) -> None:
        """The panel started again between the look at its windows and the change: X's error ended the program."""
        whole, middle = self.bar()
        middle.gone = True
        display = Display()
        self.assertEqual(1, self.wait(1, display))
        self.assertEqual(0, display.traps)

    def test_two_bars_at_one_place(self) -> None:
        """The first one, as the Control Center in the panel does (cc-order.c); what that one has chosen stays."""
        whole, middle = self.bar()
        second = Window(90, whole.geometry)
        self.windows.append((0.0, second))
        self.assertEqual(1, self.wait(1))
        self.assertIs(whole, middle.owner)
        middle.owner, middle.asked = second, 0
        self.assertEqual(1, self.wait(1))
        self.assertEqual((second, 0), (middle.owner, middle.asked))

    def test_a_window_manager_that_was_not_there_yet(self) -> None:
        whole, middle = self.bar()
        middle.deaf = 3
        self.assertEqual(1, self.wait(1))
        self.assertIs(whole, middle.owner)

    def test_nothing_to_put_above_loads_nothing(self) -> None:
        with mock.patch.dict(sys.modules, {"gi": None}), mock.patch.object(self.xfce, "over_bars", return_value=0):
            self.assertEqual(0, self.xfce.keep_middle_above())  # engine.py panel-above, for a look with islands
        self.assertEqual(0, self.wait(0))
        self.assertEqual(0.0, self.now)

    def test_without_wnck_or_a_display(self) -> None:
        self.bar()
        with mock.patch.dict(sys.modules, {"gi": None}):
            self.assertEqual(0, self.xfce.keep_middle_above(1))
        self.assertEqual(0, self.wait(1, display=None))
        self.assertEqual(0.0, self.now)


if __name__ == "__main__":
    unittest.main()
