"""Cinnamon 6.8 (Mint 27): its own notices go by themselves and stay on the screen (patch notices), and the lock screen
says in Vietnamese that a password was wrong (patch lock-screen-words). The patched functions run in node with stand-ins
for Cinnamon's libraries; what Launchpad, which has no node, can see is looked at in the text."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from realfiles import PRISTINE_27, apply_patch
from test_vietnamese import catalog

UI = "/usr/share/cinnamon/js/ui"
NODE = shutil.which("node")
# Three drives pulled out, one after the other: the notices that are there afterwards, the shown and the waiting ones.
PULLED = """
const _ = text => text;
String.prototype.format = function (name) { return this.replace('%%s', name); };
const Urgency = { LOW: 0, NORMAL: 1, HIGH: 2, CRITICAL: 3 }, MessageTray = { Urgency, extensionsHandlingNotifications: %d };
const St = { Icon: class {}, IconType: { SYMBOLIC: 0 } };
let there = [];
class Notice {
    constructor(title, body, urgency) { Object.assign(this, { title, body, urgency, gone: [] }); }
    connect(signal, done) { if (signal !== 'destroy') throw new Error(signal); this.gone.push(done); }
    destroy() { if (!there.includes(this)) throw new Error('destroyed twice'); there = there.filter(n => n !== this); this.gone.forEach(done => done(this)); }
}
const Main = {
    createSystemNotification: (title, body, icon, urgency) => {
        const notice = new Notice(title, body, urgency);
        notice.source = { notify: n => there.push(n) };
        return notice;
    },
    criticalNotify: (title, body, icon) => {
        const notice = Main.createSystemNotification(title, body, icon, Urgency.CRITICAL);
        notice.source.notify(notice);
    },
};
%s
notifyUnsafeRemoval('KINGSTON');
notifyUnsafeRemoval('BAI GIANG');
const two = there.map(n => [n.urgency === Urgency.CRITICAL, n.body.includes('BAI GIANG')]);
there[0].destroy();        // its time is over, or somebody closed it
notifyUnsafeRemoval(null);
console.log(JSON.stringify([two, there.length]));
"""
# A notice in the corner while the screen goes from 3840x2160 at 100 % to 200 %, and then to a smaller second one.
MOVED = """
const State = { HIDDEN: 0, SHOWN: 2 };
let panel = 40, monitors = [{ index: 0, x: 0, y: 0, width: 3840, height: 2160 }];
const later = [];
const GLib = { PRIORITY_LOW: 300, SOURCE_REMOVE: false, idle_add: (priority, run) => { later.push(run); return later.length; } };
const Main = {
    layoutManager: { get monitors() { return monitors; }, get primaryMonitor() { return monitors[0]; } },
    panelManager: { getPanel: (monitor, side) => side === 3 ? null : { actor: { get_height: () => panel } } },
};
const tray = {
    _notificationState: State.SHOWN, bottomPosition: %(bottom)s, _monitor: monitors[0], _caramosPlaceId: 0,
    _notificationBin: { x: 3840 - 400 - 20, y: 50, height: 100 },
    _notification: { _table: { width: 400, get_theme_node: () => ({ get_length: () => margin }) } },
    %(method)s
};
let margin = 20;
const seen = [];
function change(width, height, scale) {
    monitors = [{ index: 0, x: 0, y: 0, width, height }]; panel = 40 * scale; margin = 20 * scale;
    tray._caramosPlaceAgain(); tray._caramosPlaceAgain();
    tray._notification._table.width = 400 * scale;    // the theme has the new size only later
    if (later.length !== 1) throw new Error(later.length + ' waits');
    later.shift()();
    seen.push([tray._notificationBin.x, tray._notificationBin.y, tray._monitor.width]);
}
change(3840, 2160, 2);
change(1280, 720, 1);
tray._notificationState = State.HIDDEN; tray._notification = null; tray._monitor = null;
tray._caramosPlaceAgain(); later.shift()();
console.log(JSON.stringify(seen));
"""
# A critical notice that is shown, another one waiting: how often the shown one was told to go.
QUEUE = """
const State = { HIDDEN: 0, SHOWN: 2 }, Urgency = { NORMAL: 1, CRITICAL: 3 };
const extensionsHandlingNotifications = %(keepers)d;
let hidden = 0;
const tray = {
    _notificationState: State.SHOWN, _notification: { urgency: Urgency.CRITICAL }, _notificationTimeoutId: %(timer)d,
    _notificationQueue: [{ urgency: Urgency.NORMAL }], _locked: false, _notificationRemoved: false, _busy: false,
    _hideNotification: () => { hidden++; },
    %(method)s
};
tray._updateState();
console.log(hidden);
"""
# The end of a notice that is hidden: what the bar gets, and whether it may keep it.
HIDDEN = """
const State = { HIDDEN: 0 }, Urgency = { NORMAL: 1, CRITICAL: 3 }, NotificationDestroyedReason = { EXPIRED: 1 };
const extensionsHandlingNotifications = 1;
const seen = [];
for (const urgency of [Urgency.CRITICAL, Urgency.NORMAL]) {
    const notice = { urgency, isTransient: true, setTransient(value) { this.isTransient = value; } };
    const tray = {
        _notification: notice, _notificationRemoved: false, _notificationBin: { hide: () => {} },
        emit: (signal, given) => seen.push([signal, given === notice, given.isTransient]),
        %(method)s
    };
    tray._hideNotificationCompleted();
}
console.log(JSON.stringify(seen));
"""


def item_of(path: str):
    [item] = [item for item in PRISTINE_27 if item.path == f"{UI}/{path}"]
    return item


def in_use(path: str) -> str:
    """The file as a computer with CaramOS 2 has it."""
    item = item_of(path)
    content = item.file.read_bytes()
    return (apply_patch(item.patch_file, content) if item.patch else content).decode()


def run(script: str):
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr[-1500:])
    return json.loads(done.stdout)


class PulledDriveTests(unittest.TestCase):
    def test_no_notice_of_it_holds_up_the_others(self) -> None:
        """Main.criticalNotify() adds one for each pull; where nothing in the bar keeps them, each stays until it is closed."""
        self.assertNotIn("Main.criticalNotify(", in_use("automountManager.js"))

    @unittest.skipUnless(NODE, "needs node")
    def test_one_at_a_time_and_it_goes_by_itself(self) -> None:
        text = in_use("automountManager.js")
        functions = "\n".join(re.findall(r"^let caramos.*$", text, re.M) +
                              re.findall(r"^function notifyUnsafeRemoval.*?^}$", text, re.S | re.M))
        # Critical where the bar keeps it: it stands for ten seconds then (QueueTests), long enough for its seven lines.
        for keepers, critical in ((1, True), (0, False)):
            with self.subTest(keepers=keepers):
                self.assertEqual([[[critical, True]], 1], run(PULLED % (keepers, functions)))


class ScaleTests(unittest.TestCase):
    def test_a_change_of_the_screen_or_its_scale_places_it_again(self) -> None:
        text = in_use("messageTray.js")
        self.assertIn("Main.layoutManager.connect('monitors-changed', () => this._caramosPlaceAgain());", text)
        self.assertIn("St.ThemeContext.get_for_stage(global.stage).connect('changed', () => this._caramosPlaceAgain());", text)

    @unittest.skipUnless(NODE, "needs node")
    def test_the_whole_notice_is_on_the_screen(self) -> None:
        text = in_use("messageTray.js")
        method = re.search(r"^    _caramosPlaceAgain: function \(\) {.*?^    },", text, re.S | re.M)[0]
        top = run(MOVED % {"bottom": "false", "method": method})
        self.assertEqual([[3840 - 800 - 40, 90, 3840], [1280 - 400 - 20, 50, 1280]], top)
        # At the bottom Cinnamon sets the height itself at every drawing, from the monitor that the tray remembers.
        self.assertEqual([[3000, 50, 3840], [860, 50, 1280]], run(MOVED % {"bottom": "true", "method": method}))


class QueueTests(unittest.TestCase):
    @unittest.skipUnless(NODE, "needs node")
    def test_a_critical_notice_does_not_hold_up_the_others(self) -> None:
        """Its ten seconds are over (_showNotificationCompleted): it goes where a program of the bar keeps it, as the disk
        warning does; without one it stays, or it would be lost."""
        method = re.search(r"^    _updateState: function \(\) {.*?^    },", in_use("messageTray.js"), re.S | re.M)[0]
        for keepers, timer, gone in ((1, 0, 1), (1, 7, 0), (0, 0, 0)):
            with self.subTest(keepers=keepers, timer=timer):
                self.assertEqual(gone, run(QUEUE % {"keepers": keepers, "timer": timer, "method": method}))

    @unittest.skipUnless(NODE, "needs node")
    def test_the_bar_keeps_a_critical_notice(self) -> None:
        """The bar's applet leaves out transient notices, and the settings daemon sends "low disk space" and the battery's
        warning as such: after their ten seconds they would be gone for good. An ordinary transient one still goes."""
        method = re.search(r"^    _hideNotificationCompleted: function \(\) {.*?^    }", in_use("messageTray.js"), re.S | re.M)[0]
        self.assertEqual([["notify-applet-update", True, False], ["notify-applet-update", True, True]],
                         run(HIDDEN % {"method": method}))


class LockScreenTests(unittest.TestCase):
    def test_what_the_password_helper_says_is_in_vietnamese(self) -> None:
        self.assertIn("this._messageLabel.text = _(error);", in_use("screensaver/unlockDialog.js"))
        words = catalog("cinnamon")._catalog
        for text in ("Incorrect password", "Authentication failed.", "Not permitted to gain access at this time.",
                     "No longer permitted to access the system."):
            with self.subTest(text):
                self.assertTrue(words.get(text))
        self.assertIn("Mật khẩu chưa đúng", words["Incorrect password"])


if __name__ == "__main__":
    unittest.main()
