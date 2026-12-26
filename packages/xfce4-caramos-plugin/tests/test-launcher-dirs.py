#!/usr/bin/env python3
"""start_panel of caramos-launcher puts CaramOS's Xfce defaults first in XDG_CONFIG_DIRS, in a fixed order.

The function is cut out of the script, its two folders are moved into a temp folder and xfce4-panel is a stub that
writes the XDG_CONFIG_DIRS it was started with. Order wanted: OLD (/etc/xdg/caramos-xfce), NEW (/usr/share/caramos/xfce),
the rest; each only when its folder exists; machines with only the old folder get exactly the order they had.
"""

import os
import re
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = (ROOT / "src" / "caramos-launcher").read_text(encoding="utf-8")


def function_start_panel():
    match = re.search(r"^start_panel\(\) \{\n.*?^\}\n", SCRIPT, re.S | re.M)
    assert match, "start_panel not found"
    return match.group(0)


class StartPanelDirs(unittest.TestCase):
    def run_panel(self, env_dirs, old=True, new=True):
        """The XDG_CONFIG_DIRS that xfce4-panel got (None = variable unset)."""
        with tempfile.TemporaryDirectory(prefix="launcher-dirs ") as tmp:  # a space in the path on purpose
            tmp = Path(tmp)
            old_dir, new_dir = tmp / "etc xdg" / "caramos-xfce", tmp / "usr share" / "caramos" / "xfce"
            if old:
                old_dir.mkdir(parents=True)
            if new:
                new_dir.mkdir(parents=True)
            bindir = tmp / "bin"
            bindir.mkdir()
            out = tmp / "out"
            stub = bindir / "xfce4-panel"
            stub.write_text('#!/bin/sh\nprintf %s "$XDG_CONFIG_DIRS" > "$OUT"\n', encoding="utf-8")
            stub.chmod(0o755)
            body = function_start_panel()
            self.assertIn("/etc/xdg/caramos-xfce", body)
            self.assertIn("/usr/share/caramos/xfce", body)
            body = body.replace("/etc/xdg/caramos-xfce", str(old_dir)).replace("/usr/share/caramos/xfce", str(new_dir))
            script = tmp / "run.sh"
            script.write_text("set -u\n" + body + "start_panel\nwait\n", encoding="utf-8")
            env = {"PATH": f"{bindir}:{os.environ['PATH']}", "OUT": str(out)}
            if env_dirs is not None:
                env["XDG_CONFIG_DIRS"] = env_dirs.replace("OLD", str(old_dir)).replace("NEW", str(new_dir))
            subprocess.run(["sh", str(script)], env=env, check=True, timeout=60)
            for _ in range(600):
                if out.exists():
                    break
                time.sleep(0.1)
            got = out.read_text(encoding="utf-8")
            return got.replace(str(old_dir), "OLD").replace(str(new_dir), "NEW")

    def test_machine_in_use_has_only_the_old_folder(self):
        self.assertEqual(self.run_panel("/etc/xdg", new=False), "OLD:/etc/xdg")
        self.assertEqual(self.run_panel("/a:/b", new=False), "OLD:/a:/b")
        self.assertEqual(self.run_panel("OLD:/a", new=False), "OLD:/a")
        self.assertEqual(self.run_panel(None, new=False), "OLD:/etc/xdg")

    def test_only_the_new_folder(self):
        self.assertEqual(self.run_panel("/etc/xdg", old=False), "NEW:/etc/xdg")

    def test_both_folders(self):
        self.assertEqual(self.run_panel("/etc/xdg"), "OLD:NEW:/etc/xdg")
        self.assertEqual(self.run_panel(None), "OLD:NEW:/etc/xdg")

    def test_both_already_listed_in_order(self):
        self.assertEqual(self.run_panel("OLD:NEW:/etc/xdg"), "OLD:NEW:/etc/xdg")

    def test_listed_in_the_wrong_place(self):
        self.assertEqual(self.run_panel("/etc/xdg:NEW:OLD"), "OLD:NEW:/etc/xdg")
        self.assertEqual(self.run_panel("NEW:OLD:/x"), "OLD:NEW:/x")
        self.assertEqual(self.run_panel("OLD:/etc/xdg", ), "OLD:NEW:/etc/xdg")

    def test_neither_exists_leaves_the_rest(self):
        self.assertEqual(self.run_panel("/etc/xdg:/b", old=False, new=False), "/etc/xdg:/b")
        self.assertEqual(self.run_panel(None, old=False, new=False), "/etc/xdg")

    def test_empty_entries_and_trailing_slashes(self):
        self.assertEqual(self.run_panel("/a::/b:"), "OLD:NEW:/a:/b")
        self.assertEqual(self.run_panel("NEW/:OLD//:/a"), "OLD:NEW:/a")
        self.assertEqual(self.run_panel("/a/:/b/"), "OLD:NEW:/a/:/b/")

    def test_only_ours_listed_keeps_the_system_default(self):
        self.assertEqual(self.run_panel("OLD"), "OLD:NEW:/etc/xdg")
        self.assertEqual(self.run_panel("OLD:NEW", old=True, new=False), "OLD:/etc/xdg")


if __name__ == "__main__":
    unittest.main()
