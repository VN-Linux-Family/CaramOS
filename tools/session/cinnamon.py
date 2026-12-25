"""Cinnamon for session_check.py: what is on the screen (look), and what is wrong with it (problems).

Cinnamon itself answers, through org.Cinnamon.Eval: where each applet lies, what the Start menu shows, which windows the
taskbar has a button for. A box is [x, y, width, height, mapped]; Cinnamon gives no numbers for an actor that was never
laid out, and those come as null. That is how the fault of the 2.0 trial looks: an error in panel.js while the panel is
laid out leaves every applet loaded, without an error message, and none of them on the screen.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable

COMMAND = ("cinnamon", "--replace")
MENU, TASKBAR = "Cinnamenu@json", "grouped-window-list@cinnamon.org"
EVAL = ("gdbus", "call", "--session", "--dest", "org.Cinnamon", "--object-path", "/org/Cinnamon", "--method",
        "org.Cinnamon.Eval")
HELPERS = """
const definitions = imports.ui.appletManager.definitions;
const applet = uuid => (definitions.find(d => d.uuid === uuid) || {}).applet;
const box = actor => {
    if (!actor) return null;
    const numbers = [...actor.get_transformed_position(), ...actor.get_transformed_size()].map(Math.round);
    return numbers.some(isNaN) ? null : [...numbers, actor.mapped];
};
"""
DESKTOP = HELPERS + """
const method = imports.gi.Clutter.get_default_backend().get_input_method();
JSON.stringify({
    version: imports.misc.config.PACKAGE_VERSION,
    screen: [global.screen_width, global.screen_height],
    panels: Main.panelManager.panels.filter(p => p).map(p => box(p.actor || p)),
    applets: definitions.map(d => [d.uuid, box(d.applet && d.applet.actor)]),
    input_method: method ? [method.constructor.name, /CARAMOS_PASSWORD_PURPOSE/.test(method.constructor.toString())]
                         : null,
})"""
WINDOWS = HELPERS + """
const list = applet(%s);
const groups = list ? list.workspaces.flatMap(space => space.appGroups) : [];
JSON.stringify(groups.map(g => ({
    id: g.groupState.appId, windows: (g.groupState.metaWindows || []).length, box: box(g.actor),
    dot: g.runningDot && g.runningDot.visible ? box(g.runningDot) : null})))""" % json.dumps(TASKBAR)
OPEN_MENU = HELPERS + "applet(%s).on_applet_clicked(null); 'opened'" % json.dumps(MENU)
# The menu is what has the keyboard after the click: CaramOS's look opens a menu of its own, not Cinnamenu's.
MENU_SHOWS = HELPERS + """
const labels = (actor, found) => {
    if (actor.mapped && actor.get_text && actor.get_text()) found.push(actor.get_text());
    actor.get_children().forEach(child => labels(child, found));
    return found;
};
let menu = Main.modalCount > 0 ? global.stage.get_key_focus() : null;
while (menu && menu.get_parent() && ![Main.uiGroup, global.stage].includes(menu.get_parent())) menu = menu.get_parent();
JSON.stringify({open: Boolean(menu), box: box(menu), labels: menu ? labels(menu, []) : []})"""
ERRORS = re.compile(r"JS ERROR|LookingGlass/error")
# What a container has no part for, and says as an error: no logind, no polkit, no graphics card. The lock screen
# (ScreenShield) is CaramOS's default: an error of its counts whatever it names.
EXPECTED_ERRORS = re.compile(r"^(?!.*ScreenShield).*(?:logind|ConsoleKit|unlocking from greeter|Software Rendering|[Pp]olkit)")


def ask(script: str) -> object:
    """The JSON value that script gives in Cinnamon; ValueError when Cinnamon cannot run it or is not there."""
    done = subprocess.run([*EVAL, script], capture_output=True, text=True, timeout=20, check=False)
    match = re.fullmatch(r"\((true|false), (.*)\)\s*", done.stdout, re.DOTALL)
    if done.returncode or match is None:
        raise ValueError(done.stderr.strip() or done.stdout.strip() or "Cinnamon does not answer")
    value = json.loads(subprocess.run(
        ["python3", "-I", "-c", "import ast, json, sys; print(json.dumps(ast.literal_eval(sys.argv[1])))", match[2]],
        capture_output=True, text=True, check=True).stdout)
    if match[1] == "false":
        raise ValueError(f"Cinnamon: {value}")
    try:
        # Eval gives JSON of the script's value; the value is JSON text itself.
        value = json.loads(value)
        return json.loads(value) if isinstance(value, str) else value
    except ValueError:
        return value


def ready() -> bool:
    """Cinnamon has read every applet of its panel."""
    try:
        return bool(ask("Main.panelManager.panels.some(p => p) && imports.ui.appletManager.appletsLoaded"))
    except (ValueError, subprocess.TimeoutExpired):
        return False


def look(wait: Callable[[Callable[[], object]], object], picture: Callable[[str], None],
         window: Callable[[], None]) -> dict:
    """wait calls a function until it gives something true, or for some seconds; picture saves the screen; window opens
    a program's window."""
    facts: dict = {"desktop": ask(DESKTOP)}
    window()
    wait(lambda: any(group["windows"] and group["box"] for group in ask(WINDOWS)))  # type: ignore[union-attr]
    facts["windows"] = ask(WINDOWS)
    picture("desktop")
    try:
        ask(OPEN_MENU)
        wait(lambda: ask(MENU_SHOWS)["labels"])  # type: ignore[index, call-overload]
        facts["menu"] = ask(MENU_SHOWS)
    except ValueError as error:
        facts["menu"] = {"error": str(error)}
    picture("menu")
    return facts


def shown(box: list | None, screen: list[int]) -> bool:
    """The box is drawn, has a size, and its middle lies on the screen: a menu's box has its shadow too."""
    if not box:
        return False
    x, y, width, height, mapped = box
    return bool(mapped and width > 1 and height > 1
                and 0 <= x + width / 2 < screen[0] and 0 <= y + height / 2 < screen[1])


def errors(log: str) -> list[str]:
    """Every error line of the log, once."""
    return list(dict.fromkeys(line.strip() for line in log.splitlines() if ERRORS.search(line)))


def expected(log: str) -> list[str]:
    """The error lines that are no fault here. session_check.py prints them, so that nothing is dropped unseen."""
    return [line for line in errors(log) if EXPECTED_ERRORS.search(line)]


def problems(facts: dict, log: str) -> list[str]:
    desktop, found = facts["desktop"], []
    screen = desktop["screen"]
    if not any(shown(panel, screen) and panel[2] >= screen[0] // 2 for panel in desktop["panels"]):
        found.append(f"no panel on the screen: {desktop['panels']}")
    applets = dict(desktop["applets"])
    for uuid, name in ((MENU, "Start menu's button"), (TASKBAR, "taskbar"), ("calendar@cinnamon.org", "clock")):
        if not shown(applets.get(uuid), screen):
            found.append(f"the {name} ({uuid}) is not on the screen: {applets.get(uuid, 'not loaded')}")
    running = [group for group in facts["windows"] if group["windows"]]
    if not any(shown(group["box"], screen) for group in running):
        found.append(f"an open window has no button in the taskbar: {facts['windows']}")
    elif not any(shown(group["dot"], screen) for group in running):
        found.append(f"the button of an open window has no dot (patch running-dot): {running}")
    menu = facts["menu"]
    if not menu.get("open") or not shown(menu.get("box"), screen) or len(set(menu.get("labels", []))) < 10:
        found.append(f"the Start menu does not open with its programs: {json.dumps(menu, ensure_ascii=False)[:300]}")
    method = desktop["input_method"]
    if not method or not method[1]:
        found.append(f"Cinnamon's input method is not one that CaramOS patched (hidden-password): {method}")
    return found + [f"Cinnamon's log: {line[:300]}" for line in errors(log) if not EXPECTED_ERRORS.search(line)]
