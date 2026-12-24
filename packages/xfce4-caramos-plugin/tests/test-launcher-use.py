#!/usr/bin/env python3
"""caramos-launcher (the command): --use with and without a panel that runs, and the shortcut of the Start menu.

The script is the real one, with its folder of panel plugins moved into a temp folder; xfconf-query, the panel and the
process tools are stand-ins that write down what they were asked to do.
"""

import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parent.parent / "src" / "caramos-launcher").read_text(encoding="utf-8")
PLUGINS = "PANEL_PLUGINS=/usr/share/xfce4/panel/plugins\n"
START, SHORTCUT = "/plugins/plugin-1", "/commands/custom/<Alt>F1"
WHISKER, LAUNCHER = "whiskermenu", "caramos-launcher"
POPUP = "xfce4-popup-whiskermenu"

TOOL = f"""#!{sys.executable}
import json, os, sys
name, args, tmp = os.path.basename(sys.argv[0]), sys.argv[1:], os.environ["TRIED"]
store, panel = tmp + "/values", tmp + "/panel-runs"


def ran(line):
    with open(tmp + "/ran", "a") as log:
        log.write(line + "\\n")


if name == "xfconf-query":
    values = json.load(open(store))
    prop = args[args.index("-p") + 1] if "-p" in args else None
    if "-l" in args:
        print("\\n".join(f"{{k}}  {{v}}" for k, v in values.items() if k.startswith("/plugins/")))
    elif "-s" in args:
        values[prop] = args[args.index("-s") + 1]
        json.dump(values, open(store, "w"))
        ran(f"set {{prop}} {{values[prop]}}")
    elif prop in values:
        print(values[prop])
    else:
        sys.exit(1)
elif name == "pgrep":
    sys.exit(0 if os.path.exists(panel) else 1)
elif name == "setsid":
    os.execvp(args[0], args)
else:
    ran(" ".join([name, *args]))
    if args == ["--quit"] and os.path.exists(panel):
        os.unlink(panel)
"""


class Launcher(unittest.TestCase):
    def run_command(self, *args, panel=True, start=WHISKER, shortcut=None):
        """What it did, in order, and what the shortcut is after it (None: not set)."""
        with tempfile.TemporaryDirectory(prefix="launcher-use ") as tmp:
            tmp = Path(tmp)
            for folder in ("bin", "plugins"):
                (tmp / folder).mkdir()
            for kind in (WHISKER, LAUNCHER):
                (tmp / "plugins" / f"{kind}.desktop").touch()
            for tool in ("sh", "id", "awk", "grep", "sleep"):
                (tmp / "bin" / tool).symlink_to(shutil.which(tool))
            for tool in ("xfconf-query", "xfce4-panel", "pgrep", "pkill", "setsid", POPUP):
                (tmp / "bin" / tool).write_text(TOOL, encoding="utf-8")
                (tmp / "bin" / tool).chmod(0o755)
            self.assertEqual(SCRIPT.count(PLUGINS), 1)
            script, store = tmp / "caramos-launcher", tmp / "values"
            # It starts the panel in the background: waited for here.
            script.write_text(SCRIPT.replace(PLUGINS, f"PANEL_PLUGINS='{tmp}/plugins'\n") + "wait\n", encoding="utf-8")
            values = {START: start, "/plugins/plugin-2": "docklike", **({SHORTCUT: shortcut} if shortcut else {})}
            store.write_text(json.dumps(values), encoding="utf-8")
            (tmp / "ran").touch()
            if panel:
                (tmp / "panel-runs").touch()
            env = {"PATH": str(tmp / "bin"), "TRIED": str(tmp), "XDG_CONFIG_DIRS": "/etc/xdg"}
            done = subprocess.run(["sh", str(script), *args], env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual((done.returncode, done.stderr), (0, ""))
            ran = (tmp / "ran").read_text(encoding="utf-8").splitlines()
            return ran, json.loads(store.read_text(encoding="utf-8")).get(SHORTCUT)

    def test_the_start_button_changes_while_the_panel_is_stopped(self):
        self.assertEqual(self.run_command("--use", "launcher")[0],
                         ["xfce4-panel --quit", f"set {START} {LAUNCHER}", "xfce4-panel"])
        self.assertEqual(self.run_command("--use", "whisker", start=LAUNCHER)[0],
                         ["xfce4-panel --quit", f"set {START} {WHISKER}", "xfce4-panel"])

    def test_without_a_panel(self):
        """Before the desktop starts, or after a crash: xfce4-panel --quit would open Xfce's error window and wait
        until somebody closes it, and a panel is not this command's to start."""
        self.assertEqual(self.run_command("--use", "launcher", panel=False)[0], [f"set {START} {LAUNCHER}"])

    def test_nothing_to_change(self):
        for panel in (True, False):
            self.assertEqual(self.run_command("--use", "whisker", panel=panel, shortcut=POPUP)[0], [])

    def test_the_shortcut_follows_the_start_button(self):
        """With or without a panel, and also when the Start button is right already."""
        for use, command in (("launcher", LAUNCHER), ("whisker", POPUP)):
            for start, shortcut, panel in itertools.product((WHISKER, LAUNCHER), (POPUP, LAUNCHER), (True, False)):
                with self.subTest(use=use, start=start, shortcut=shortcut, panel=panel):
                    self.assertEqual(self.run_command("--use", use, start=start, shortcut=shortcut, panel=panel)[1], command)

    def test_a_shortcut_of_the_persons_own_stays(self):
        for own in ("xfce4-appfinder", f"{POPUP} --pointer", None):  # None: Xfce has not copied its defaults yet
            for use in ("launcher", "whisker"):
                self.assertEqual(self.run_command("--use", use, shortcut=own)[1], own)

    def test_the_command_opens_what_the_panel_has(self):
        self.assertEqual(self.run_command(start=LAUNCHER)[0],
                         ["xfce4-panel --plugin-event=caramos-launcher:popup:bool:false"])
        self.assertEqual(self.run_command(start=WHISKER)[0], [POPUP])


if __name__ == "__main__":
    unittest.main()
