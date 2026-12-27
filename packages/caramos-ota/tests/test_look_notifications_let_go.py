"""CaramOS Looks on Cinnamon: the notifications applet stops listening when a change of look takes it off the bar.

Cinnamon 6.6's applet never lets go of the message tray (Cinnamon cured it after 6.6.7). After a look change every
notification went into the lists of the applets that were gone too: 1.5 MB of error lines each in ~/.xsession-errors,
842 MB in eight hours (1.7.0 and 1.6.0.1, VM 24/12).
caramos-looks has the same test (tests/test_notifications_let_go.py)."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_customize_packaging import APP

EXTENSION = APP / "extension/caramos-look@caramos/extension.js"
RUN = r"""
const fs = require('fs');
const tray = {_signalConnections: {}, n: 0,  // cjs's signals: a bound callback by its number
    connect(name, callback) { this._signalConnections[++this.n] = {name, callback}; return this.n; },
    disconnect(id) { if (typeof id !== 'number' || !(id in this._signalConnections)) throw new Error('no connection ' + id);
                     delete this._signalConnections[id]; },
    emit(name, ...a) { Object.values(this._signalConnections).filter(c => c.name === name).forEach(c => c.callback(this, ...a)); }};
let bars = [], errors = 0, finalized = 0;
class Notifications {  // Cinnamon 6.6's applet, the parts of it that matter here
    constructor(transient) {
        const kept = {transient};
        Object.defineProperty(this, 'ignoreTransientNotifications', {configurable: true, enumerable: true,
                                                                       get: () => kept.transient, set: v => { kept.transient = v; }});
        this.settings = {finalize: () => { finalized++; delete this.ignoreTransientNotifications; }};
        this.notifications = []; this.actor = {contains: () => false, connect: () => 1, get_parent: () => null};
        tray.connect('notify-applet-update', this._notification_added.bind(this));
        bars.push(this);
    }
    _notification_added(from, notification) {
        if (this.ignoreTransientNotifications && notification.isTransient) { notification.destroy(); return; }
        notification.actor.unparent();
        this.notifications.push(notification);
        if (!bars.includes(this)) errors += 1800;  // its list is gone
    }
}
const imports = {gi: {GLib: {build_filenamev: p => p.join('/'), get_user_config_dir: () => '/c', get_user_cache_dir: () => '/k',
                              timeout_add: () => 1}, Clutter: {}, Gio: {}, GObject: {}, Gtk: {}, St: {}, Meta: {}},
    ui: {main: {messageTray: tray, uiGroup: {get_children: () => []}},
         appletManager: {getRunningInstancesForUuid: () => bars, removeAppletFromPanels: d => { bars = bars.filter(a => a !== d.applet); }}}};
const ext = new Function('imports', 'global', fs.readFileSync(process.argv[1], 'utf8') + '\nreturn {sweepEnable, sweepDisable};')(
    imports, {logError: e => { throw e; }});
ext.sweepEnable();
const manager = imports.ui.appletManager, uuid = 'notifications@cinnamon.org', out = {};
const listeners = () => Object.values(tray._signalConnections).filter(c => c.name === 'notify-applet-update').length;
const notify = n => tray.emit('notify-applet-update', {isTransient: false, destroyed: 0, destroy() { this.destroyed++; }, actor: {unparent() {}}, ...n});
let summary = 0; tray.connect('notify-applet-update', () => { summary++; });  // the look's own card, which stays
let applet = new Notifications(false);
for (let i = 0; i < 16; i++) { manager.removeAppletFromPanels({uuid, applet}); applet = new Notifications(false); }  // looks
summary = 0; notify({});
out.changes = {listeners: listeners(), errors, shown: applet.notifications.length, summary, finalized};
// A second applet of the same code (a person's own copy under another name) goes on, whatever its setting.
const copies = [new Notifications(false), new Notifications(true)];
manager.removeAppletFromPanels({uuid, applet}); notify({});
out.copies = {got: copies.map(a => a.notifications.length), errors, listeners: listeners()};
manager.removeAppletFromPanels({uuid: 'notes@someone', applet: copies[1]});
out.others = listeners();
// An applet that lets go by itself, as Cinnamon's does after 6.6.7: nothing is left to do.
const later = {actor: applet.actor, notifications: [], _notification_added() {}};
manager.removeAppletFromPanels({uuid, applet: later}); out.later = listeners();
console.log(JSON.stringify(out));
"""


class NotificationsLetGoTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is unavailable")
    def test_an_applet_off_the_bar_hears_no_notification(self) -> None:
        done = subprocess.run(["node", "-e", RUN, str(EXTENSION)], capture_output=True, text=True, timeout=60)
        self.assertEqual("", done.stderr)
        self.assertEqual(
            {"changes": {"listeners": 2, "errors": 0, "shown": 1, "summary": 1, "finalized": 16},
            "copies": {"got": [1, 1], "errors": 0, "listeners": 3}, "others": 3, "later": 3},
            json.loads(done.stdout))


if __name__ == "__main__":
    unittest.main()
