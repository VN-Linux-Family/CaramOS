"""CaramOS Looks on Cinnamon: Cinnamon lives through its calendar applet being put away.

The applet makes its UPowerGlib.Client with `new`, which leaves it without its connection to UPower, and libupower-glib
1.90 reads that connection when the client is freed. Once the Calendar app had been opened, Cinnamon freed the applet at
every change of look and crashed (1.6.0 in a virtual machine, 24/12)."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_customize_packaging import vendored

BAR = ["panel1:right:0:calendar@cinnamon.org:7"]


class CalendarFreedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.apply, self.engine = vendored("apply"), vendored("engine")
        self.asked: list[object] = []  # what Cinnamon is asked to do, in order

        def cinnamon_eval(js: str) -> None:
            self.asked.append("init" if "calendar@cinnamon.org" in js and ".init(null)" in js else js)

        def run(command: list[str], **_kwargs: object) -> None:
            self.asked.append(tuple(command[2:4]))

        for target, name, value in (
                (self.apply, "LIVE", True), (self.apply, "SKIP_SAME", False),
                (self.apply, "gs_same", lambda *_: False), (self.apply, "cinnamon_eval", cinnamon_eval),
                (self.apply, "cinnamon_call", lambda method, _sig, args: self.asked.append((method, args[0]))),
                (subprocess, "run", run)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_client_is_whole_before_the_bars_change(self) -> None:
        for key, value in (("enabled-applets", BAR), ("panels-enabled", ["1:0:bottom"])):
            with self.subTest(key):
                self.asked.clear()
                self.apply.gset("org.cinnamon", key, value)
                self.assertEqual(["init", ("org.cinnamon", key)], self.asked)

    def test_the_client_is_whole_before_the_applet_loads_again(self) -> None:
        self.apply.dbus("ReloadXlet", "(ss)", ("calendar@cinnamon.org", "APPLET"))
        self.assertEqual(["init", ("ReloadXlet", "calendar@cinnamon.org")], self.asked)

    def test_a_client_is_made_whole_once(self) -> None:
        """A second init() makes a second connection and loses the first, which still knows the client after it is
        freed: Cinnamon crashed at the next word from UPower, the charger pulled out (VM, 24/12)."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        with mock.patch.object(self.apply, "cinnamon_eval", self.asked.append):
            self.apply.calendar_can_go()
        script = """const times = [];
class Client {
    constructor(n) { this.n = n; }
    init() { times[this.n] = (times[this.n] || 0) + 1; if (this.n === 1) throw new Error('no UPower'); }
    static new(n) { return new Client(n); }
}
const UPowerGlib = {Client};
class Stock { constructor(n) { this._upClient = new UPowerGlib.Client(n); } }
class Mended { constructor(n) { this._upClient = UPowerGlib.Client.new(n); } }
const running = [new Stock(0), new Stock(1), new Mended(2), {}];
const found = uuid => uuid === 'calendar@cinnamon.org' ? running : [];
const imports = {ui: {appletManager: {getRunningInstancesForUuid: found}}};
const js = %s;
eval(js); eval(js); running.push(new Stock(3)); eval(js);
console.log(JSON.stringify(times));""" % json.dumps(self.asked[0])
        with subprocess.Popen([node, "-e", script], stdout=subprocess.PIPE, text=True) as done:  # run() is a mock here
            self.assertEqual([1, 1, None, 1], json.loads(done.communicate()[0]))

    def test_other_settings_and_applets_ask_nothing_more(self) -> None:
        self.apply.gset("org.cinnamon", "panels-height", ["1:48"])
        self.apply.dbus("ReloadXlet", "(ss)", ("notifications@cinnamon.org", "APPLET"))
        self.assertEqual([("org.cinnamon", "panels-height"), ("ReloadXlet", "notifications@cinnamon.org")], self.asked)

    def test_taking_a_repair_back_does_it_too(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            conf = Path(folder)
            repaired = conf / "repaired"
            repaired.write_text('{"enabled-applets": "[]"}', encoding="utf-8")
            with mock.patch.multiple(self.engine, CONF=conf, REPAIR_OFF=conf / "off", REPAIRED=repaired,
                                     desktop=lambda: "cinnamon"):
                self.assertTrue(self.engine.repair_undo())
        self.assertEqual(["init", ("org.cinnamon", "enabled-applets")], self.asked)

    def test_a_cinnamon_that_does_not_answer_stops_nothing(self) -> None:
        with mock.patch.object(self.apply, "cinnamon_eval", side_effect=RuntimeError("no Cinnamon")):
            self.apply.gset("org.cinnamon", "enabled-applets", BAR)
        self.assertEqual([("org.cinnamon", "enabled-applets")], self.asked)

    def test_outside_a_session_cinnamon_is_not_asked(self) -> None:
        with mock.patch.object(self.apply, "LIVE", False):
            self.apply.gset("org.cinnamon", "enabled-applets", BAR)
        self.assertEqual([("org.cinnamon", "enabled-applets")], self.asked)


if __name__ == "__main__":
    unittest.main()
