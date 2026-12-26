"""After a power cut: the scripts of the packages that were done right before it run once more."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cuts
from engines import CACHE, EngineComputer

from caramos_convert import again

LINES = """\
2026-12-25 10:00:00 status installed early:all 1.0
2026-12-25 10:04:00 status unpacked lost:amd64 2.0
2026-12-25 10:04:10 status half-configured vlc:amd64 5.1
2026-12-25 10:04:12 status installed vlc:amd64 5.1
2026-12-25 10:04:40 status installed lib:i386 3.0
2026-12-25 10:04:41 status config-files gone:amd64 1.0
2026-12-25 10:04:50 status half-installed new:amd64 1.0
2026-12-25 10:04:52 status installed caramos-convert:all 1.0.2
2026-12-25 10:04:5\0\0\0\0
"""


class AgainTests(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-again-")))

    def test_which_ones(self) -> None:
        """Done in the last minute, or there although the log says less; not one that is gone or not there yet."""
        (self.tmp / "var/log").mkdir(parents=True)
        self.assertEqual(again._done_last(self.tmp, {}), set())
        (self.tmp / again.LOG).write_text(LINES, encoding="utf-8")
        states = dict.fromkeys(("early", "lost", "vlc", "lib:i386"), ("install", "installed")) | {
            "gone": ("deinstall", "config-files"), "new": ("install", "half-installed")}
        self.assertEqual(again._done_last(self.tmp, states), {"lost", "vlc", "lib:i386"})

    def computer(self, script: str) -> EngineComputer:
        """Cut after apt was done; vlc's script then writes down how it was called, and does what `script` says."""
        computer = EngineComputer(self.tmp / script.partition(" ")[0])
        self.assertTrue(computer.cut("after-apt"))
        computer.at_home = False
        computer.write("/var/log/dpkg.log", LINES)
        path = f"{computer.root}/told"
        computer.write("/var/lib/dpkg/info/vlc.postinst",
                       f'#!/bin/sh\necho "$@" "$DPKG_MAINTSCRIPT_PACKAGE" "$DEBIAN_FRONTEND" >> {path}\n{script}\n')
        (computer.root / "var/lib/dpkg/info/vlc.postinst").chmod(0o755)
        computer.write("/var/lib/dpkg/info/early.postinst", f"#!/bin/sh\necho early >> {path}\n")
        return computer

    def told(self, computer: EngineComputer) -> list[str]:
        path = computer.root / "told"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def test_a_start_after_the_cut(self) -> None:
        """Once, before the end; a script that says no keeps nobody from it."""
        for script in ("true", "exit 1"):
            with self.subTest(script):
                computer = self.computer(script)
                self.assertEqual(computer.run("--boot"), 0)
                self.assertEqual(len(self.told(computer)), 1)
                self.assertRegex(self.told(computer)[0], "^configure .+ vlc noninteractive$")
                self.assertIsNone(computer.journal())
                self.assertFalse((computer.root / CACHE[1:]).exists())
                self.assertIn("so once more: vlc\n", computer.read("/var/log/caramos-convert.log"))

    def test_a_second_cut_forgets_nothing(self) -> None:
        """dpkg's log goes on meanwhile: what the first cut has hit is a minute old then."""
        computer = self.computer("true")
        self.assertTrue(computer.cut("before-apt", "--boot"))
        self.assertEqual(self.told(computer), [])
        computer.write("/var/log/dpkg.log", LINES + "2026-12-25 11:00:00 status installed other:all 1.0\n")
        self.assertEqual(computer.run("--boot"), 0)
        self.assertEqual(len(self.told(computer)), 1)

    def test_nothing_was_cut(self) -> None:
        computer = EngineComputer(self.tmp / "whole")
        computer.write("/var/log/dpkg.log", LINES)
        self.assertEqual(computer.run(), 0)
        self.assertNotIn("once more", computer.read("/var/log/caramos-convert.log"))
        self.assertNotIn(["dpkg", "--triggers-only"], [json.loads(line)["command"][:2] for line in
                                                         (computer.base / "calls").read_text(encoding="utf-8").splitlines()])

    def test_a_script_that_never_ends(self) -> None:
        """A script that never ends held the start of the computer for ever. It is ended, with what it started, and the others still
        run; both programs, through `inside` too (caramos-upgrade's again.py is this one)."""
        root, work = self.tmp / "root", self.tmp / "work"
        (root / "var/lib/dpkg/info").mkdir(parents=True)
        work.mkdir()
        for name, text in (("stuck", "sleep 300 &\nsleep 300\n"), ("next", f'echo "$1 $2" > "{self.tmp}/next"\n')):
            script = root / f"var/lib/dpkg/info/{name}.postinst"
            script.write_text(f"#!/bin/sh\n{text}", encoding="utf-8")
            script.chmod(0o755)
        (work / again.LIST).write_text("stuck\nnext\n", encoding="utf-8")
        installed = {name: ("install", "installed") for name in ("stuck", "next")}
        view = SimpleNamespace(root=root, work=work, states=lambda: installed, sync=lambda: None,
                               _query=lambda _format: {name: ("all", "1.0") for name in installed})
        bar: list[int] = []
        with mock.patch.object(again, "LIMIT", ("timeout", "-k", "1", "1")), \
                mock.patch.object(again.locks, "dpkg") as dpkg, self.assertLogs("caramos_convert", "WARNING"):
            began = time.monotonic()
            again.run(view, bar=bar.append)
        self.assertLess(time.monotonic() - began, 30)
        self.assertEqual((self.tmp / "next").read_text(encoding="utf-8"), "configure 1.0\n")
        self.assertEqual(bar, [50, 100])
        dpkg.assert_called_once()
        self.assertFalse((work / again.LIST).exists())
        self.assertEqual(again._script(root, "next", "all", inside=True), "/var/lib/dpkg/info/next.postinst")


if __name__ == "__main__":
    unittest.main()
