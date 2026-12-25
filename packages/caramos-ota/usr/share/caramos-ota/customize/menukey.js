// The Windows key of the Start menu, kept while the menu's applet loads again (a change of look swaps its code).
//
// Cinnamenu gives the key up when it is taken off the panel and takes it anew when it is ready. A press in between was
// lost, or worse: Muffin frees the key's handler at once but makes its table of keys again only when it is idle, so a
// press that waited behind the loading called a handler that was gone, and Cinnamon crashed. Here the key stays where it
// is: it does not belong to one menu but looks for the one running under its id at each press, and waits for it.
const Main = imports.ui.main;
const AppletManager = imports.ui.appletManager;
const GLib = imports.gi.GLib;

const STEP = 100;
const WAIT = 5000;  // no menu came back after this many ms: the key is let go
const LONGEST = 60000;  // but not in the middle of a change of look, which takes the menu off for some ten seconds
// The engine's mark of a change of look under way (engine.APPLYING). One left by an engine that died counts for LONGEST.
const APPLYING = GLib.build_filenamev([GLib.get_home_dir(), '.config', 'caramos', 'look', 'applying']);

const keyName = id => 'overlay-key-' + id;
const changing = () => GLib.file_test(APPLYING, GLib.FileTest.EXISTS);

// Who took or left the key last, over all the times this file was loaded: only the last one to leave may let it go.
// Without it the timer of one change let go the key that the next change, seconds later, was holding.
function mark(id) {
    const all = Main.keybindingManager.caramosMenuKeys = Main.keybindingManager.caramosMenuKeys || {};
    const mine = all[id] = {};
    return () => all[id] === mine;
}

function running(uuid, id) {
    return (AppletManager.getRunningInstancesForUuid(uuid) || [])
        .find(a => a && a.instance_id === id && !a.caramosGone && a.menu && a.settings);
}

function open(applet) {
    if (applet.caramosPress) {
        applet.caramosPress();
        return;
    }
    // The classic look's: the system's Cinnamenu as it is. Its own handler is not taken while the key is still held here.
    if (Main.overview.visible || Main.expo.visible) return;
    if (!applet.menu.isOpen) {
        applet.panel.peekPanel();
    }
    applet.menu.toggle_with_options(applet.settings.enableAnimation);
}

// Instead of keybindingManager.addHotKey(): the same name and key again leave what is there alone.
function takeKey(applet, press) {
    applet.caramosPress = press;
    const uuid = applet.metadata.uuid, id = applet.instance_id;
    mark(id);
    let waiting = 0;
    Main.keybindingManager.addHotKey(keyName(id), applet.settings.overlayKey, () => {
        const now = running(uuid, id);
        if (now) {
            open(now);
            return;
        }
        if (waiting) return;
        let left = WAIT / STEP;
        waiting = GLib.timeout_add(GLib.PRIORITY_DEFAULT, STEP, () => {
            const back = running(uuid, id);
            if (!back && --left > 0) return GLib.SOURCE_CONTINUE;
            waiting = 0;
            if (back) open(back);
            return GLib.SOURCE_REMOVE;
        });
    });
}

// Instead of keybindingManager.removeHotKey(): only when this applet does not come back. enabled-applets has it no more
// then, but also in the first step of a change to or from the macOS look, whose menu is on another bar (apply.first_step).
function leaveKey(applet) {
    applet.caramosGone = true;
    const uuid = applet.metadata.uuid, id = applet.instance_id;
    const comesBack = global.settings.get_strv('enabled-applets').some(a => (a + ':').includes(`:${uuid}:${id}:`));
    const last = mark(id);
    if (!comesBack && !changing()) {
        Main.keybindingManager.removeHotKey(keyName(id));
        return;
    }
    let left = LONGEST / WAIT;
    GLib.timeout_add(GLib.PRIORITY_DEFAULT, WAIT, () => {
        if (!last() || running(uuid, id)) return GLib.SOURCE_REMOVE;
        if (changing() && --left > 0) return GLib.SOURCE_CONTINUE;
        Main.keybindingManager.removeHotKey(keyName(id));
        return GLib.SOURCE_REMOVE;
    });
}

module.exports = {takeKey, leaveKey};
