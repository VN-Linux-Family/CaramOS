"""CaramOS Looks on Cinnamon: the calendar stops working when a change of look takes it off the bar.

Cinnamon's applet never lets go of its events manager: the calendar server's answer still drew the month of the applet
that was gone, in the popup the look's extension had destroyed (182 "has been already disposed" lines for three changes
of look, Cinnamon 6.8, VM 27/12).
caramos-looks has the same test (tests/test_calendar_lets_go.py)."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_customize_packaging import APP

EXTENSION = APP / "extension/caramos-look@caramos/extension.js"
RUN = r"""
const fs = require('fs');
class Signals {
    connect(name, callback) { (this.handlers = this.handlers || []).push({name, callback}); }
    emit(name, ...a) { (this.handlers || []).slice().filter(h => h.name === name).forEach(h => h.callback(this, ...a)); }
    disconnectAll() { this.handlers = []; }
}
let bars = [], disposed = 0, idles = [], sources = new Map(), finalized = 0;
const server = new Signals(), system = new Signals();  // the calendar server; what the whole session shares
const removed = id => { if (!sources.delete(id)) throw new Error('no source ' + id); };
class Calendar {  // Cinnamon 6.8's applet, the parts of it that matter here
    constructor() {
        const applet = this;
        this.gone = false; this.drawn = 0;
        const draw = () => { if (this.gone) disposed++; else this.drawn++; };
        this.settings = {finalize: () => { finalized++; }};
        this.event_list = {_no_events_timeout_id: 0, _scroll_to_idle_id: 0, set_date: draw, set_events: draw};
        const events = this.events_manager = Object.assign(new Signals(), {
            queue_reload() { idles.push(() => this.select_date()); },
            select_date() { applet.event_list.set_date(); applet.event_list.set_events(); },
            _start_gc_timer() {},
            _added() { applet.event_list.set_events(); this.emit('events-updated'); },
            _status() { this.queue_reload(); this.emit('has-calendars-changed'); }});
        server.connect('events-added', events._added.bind(events));
        server.connect('status', events._status.bind(events));
        const month = this._calendar = {
            setDate() { this._update(); }, _buildHeader: draw, _update: draw,
            _queue_update() { idles.push(() => this._update()); },
            _onSettingsChange() { this._buildHeader(); this._update(); }};
        system.connect('first-weekday', month._onSettingsChange.bind(month));
        events.connect('events-updated', () => month._queue_update());
        events.connect('has-calendars-changed', draw);
        system.connect('24h', () => this._onSettingsChanged());
        system.connect('woke-up', () => this._updateClockAndDate());
        this.actor = {contains: () => false, connect: () => 1, get_parent: () => null};
        bars.push(this);
    }
    _onSettingsChanged() { this._updateClockAndDate(); }
    _updateClockAndDate() { this.events_manager.select_date(); }
}
const imports = {gi: {GLib: {build_filenamev: p => p.join('/'), get_user_config_dir: () => '/c', get_user_cache_dir: () => '/k',
                              timeout_add: () => 1, source_remove: removed}, Clutter: {}, Gio: {}, GObject: {}, Gtk: {}, St: {}, Meta: {}},
    ui: {main: {uiGroup: {get_children: () => []}},
         appletManager: {getRunningInstancesForUuid: () => bars, removeAppletFromPanels: d => { bars = bars.filter(a => a !== d.applet); }}}};
const ext = new Function('imports', 'global', fs.readFileSync(process.argv[1], 'utf8') + '\nreturn {sweepEnable, sweepDisable};')(
    imports, {logError: e => { throw e; }});
ext.sweepEnable();
const manager = imports.ui.appletManager, uuid = 'calendar@cinnamon.org';
const all = () => { server.emit('events-added'); server.emit('status'); for (const n of ['first-weekday', '24h', 'woke-up']) system.emit(n);
                    idles.splice(0).forEach(f => f()); };
const old = new Calendar();
all(); const alive = old.drawn;
sources.set(7, 1); old.event_list._scroll_to_idle_id = 7;
server.emit('events-added'); server.emit('status');  // what waits for an idle moment when the look changes
manager.removeAppletFromPanels({uuid, applet: old}); old.gone = true;  // its popup goes with it
const now = new Calendar(); all();
// An applet of the same name with nothing of the kind in it.
manager.removeAppletFromPanels({uuid, applet: {actor: old.actor}});
console.log(JSON.stringify({alive: alive > 8, disposed, same: now.drawn === alive, sources: sources.size, finalized}));
"""


class CalendarLetsGoTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is unavailable")
    def test_a_calendar_off_the_bar_draws_nothing(self) -> None:
        done = subprocess.run(["node", "-e", RUN, str(EXTENSION)], capture_output=True, text=True, timeout=60)
        self.assertEqual("", done.stderr)
        self.assertEqual({"alive": True, "disposed": 0, "same": True, "sources": 0, "finalized": 1}, json.loads(done.stdout))


if __name__ == "__main__":
    unittest.main()
