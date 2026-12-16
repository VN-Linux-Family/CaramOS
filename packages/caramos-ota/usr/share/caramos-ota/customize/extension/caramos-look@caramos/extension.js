// CaramOS look: loads the stylesheet the look modules make, on top of the Cinnamon theme.
//
// The engine (engine.py) writes ~/.config/caramos/look/cinnamon.css. This extension loads it, and loads it again when
// the file changes (inotify, no polling) or when Cinnamon builds a new theme (theme-set drops extra stylesheets).
// Nothing runs while idle.
//
// At enable it also looks for a look change that was never kept ("Giữ giao diện này?" in CaramOS Looks, cut short by the
// end of the session): the engine named in that mark goes back to the look before. A few seconds later it looks at
// the bars: with no bar, or no Start button or window list on one, it asks the engine to repair them (the engine
// decides, see engine.broken). That is a few settings and two folders; nothing runs when the bars are whole.
//
// The Start logo "Khế động" (design 7.9): the khế on the Start button turns a fifth of a round and grows a little, once,
// when the pointer comes onto it or it is clicked (300 ms). Five petals: after 72 degrees it looks as before. With a
// look from CaramOS Looks the engine says when (the start-spin mark); without one, when the button shows CaramOS's own logo.
// Not while Cinnamon has animations off.
const Clutter = imports.gi.Clutter;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const St = imports.gi.St;
const Main = imports.ui.main;

const DIR = GLib.build_filenamev([GLib.get_user_config_dir(), 'caramos', 'look']);
const SOURCE = GLib.build_filenamev([DIR, 'cinnamon.css']);
const CACHE = GLib.build_filenamev([GLib.get_user_cache_dir(), 'caramos', 'look']);
const PENDING = GLib.build_filenamev([DIR, 'pending']);
const ENGINE = GLib.build_filenamev([DIR, 'engine']);
const APPLYING = GLib.build_filenamev([DIR, 'applying']);
const REPAIR_OFF = GLib.build_filenamev([DIR, 'repair-off']);
const ESSENTIAL = ['Cinnamenu@json', 'grouped-window-list@cinnamon.org'];  // engine.ESSENTIAL
const SCOPE = 'caramos-look';  // engine.SCOPE: every selector of the look's stylesheet starts with it, to outweigh the theme
const CHECK_AFTER = 4;  // seconds after enable: Cinnamon has settled, and a look being applied has written its mark
const SPIN = GLib.build_filenamev([DIR, 'start-spin']);
const NO_TASKS = GLib.build_filenamev([DIR, 'no-tasks']);  // engine.NO_TASKS: the look has no window list
const ACTIVE = GLib.build_filenamev([DIR, 'active.json']);
const CARAMOS_LOGO = '/usr/share/pixmaps/caramos-logo.png';  // engine.CARAMOS_LOGO
const START = 'Cinnamenu@json';
const SPIN_MS = 300;

let monitor = null;
let monitorId = 0;
let themeId = 0;
let loaded = null;      // {theme, path}
let serial = 0;
let timer = 0;
let checkTimer = 0;
let hooks = [];         // [actor, [signal ids]] on the Start buttons
let hookTimer = 0;
let hookTries = 0;
let appletsId = 0;
let iface = null;       // org.cinnamon.desktop.interface: its gtk-theme
let gtkThemeId = 0;
let framesTimer = 0;

function restyle() {
    // St keeps finished style nodes in a cache keyed by the actor's classes, so a new stylesheet reaches actors that
    // already exist only when their classes change. A new class on the UI group gives every panel, menu and popup new
    // nodes, once.
    const group = Main.uiGroup;
    if (serial > 0) group.remove_style_class_name(`caramos-look-${serial - 1}`);
    group.add_style_class_name(`caramos-look-${serial}`);
}

function unload() {
    if (!loaded) return;
    try { loaded.theme.unload_stylesheet(loaded.path); } catch (e) { /* that theme is gone */ }
    try { Gio.File.new_for_path(loaded.path).delete(null); } catch (e) { /* already gone */ }
    loaded = null;
}

function load() {
    timer = 0;
    const theme = St.ThemeContext.get_for_stage(global.stage).get_theme();
    let css = '';
    try {
        const [ok, bytes] = GLib.file_get_contents(SOURCE);
        if (ok) css = imports.byteArray.toString(bytes);
    } catch (e) { /* no file: the plain theme */ }
    unload();
    if (theme && css.trim()) {
        // A new name every time: St does not read a file again that it already has.
        GLib.mkdir_with_parents(CACHE, 0o755);
        const path = GLib.build_filenamev([CACHE, `look-${GLib.get_monotonic_time()}.css`]);
        try {
            GLib.file_set_contents(path, css);
            theme.load_stylesheet(path);
            loaded = {theme, path};
        } catch (e) {
            global.logError('caramos-look: ' + e);
        }
    }
    serial++;
    restyle();
    return GLib.SOURCE_REMOVE;
}

function later() {
    // The engine writes once; editors and copies may write in pieces. Load once things are quiet.
    if (timer) GLib.source_remove(timer);
    timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 150, load);
}

function goBackIfNeverKept() {
    // The engine waits until the question has had its time, and does nothing if CaramOS Looks answered meanwhile.
    let engine = null;
    try {
        const [ok, bytes] = GLib.file_get_contents(PENDING);
        if (ok) engine = JSON.parse(imports.byteArray.toString(bytes)).engine;
    } catch (e) { return; /* nothing waits */ }
    if (typeof engine !== 'string' || !engine.endsWith('/engine.py') || !GLib.file_test(engine, GLib.FileTest.EXISTS))
        return;
    try {
        GLib.spawn_async(null, ['python3', '-I', engine, 'undo', '--pending'], null, GLib.SpawnFlags.SEARCH_PATH, null);
    } catch (e) {
        global.logError('caramos-look: ' + e);
    }
}

function readText(path) {
    try {
        const [ok, bytes] = GLib.file_get_contents(path);
        return ok ? imports.byteArray.toString(bytes).trim() : null;
    } catch (e) {
        return null;
    }
}

function appletOnDisk(uuid) {
    const dirs = [GLib.get_user_data_dir(), ...GLib.get_system_data_dirs()];
    return dirs.some(d => GLib.file_test(GLib.build_filenamev([d, 'cinnamon', 'applets', uuid]), GLib.FileTest.IS_DIR));
}

function barsBroken() {
    const on = new Set(global.settings.get_strv('panels-enabled').map(p => p.split(':')[0]));
    if (on.size === 0) return true;
    const applets = global.settings.get_strv('enabled-applets').map(a => a.split(':'));
    const noTasks = GLib.file_test(NO_TASKS, GLib.FileTest.EXISTS);
    return ESSENTIAL.filter((uuid, i) => !(i === 1 && noTasks)).some(uuid => !appletOnDisk(uuid) ||
        !applets.some(f => f.length >= 4 && f[3] === uuid && on.has(f[0].replace(/^panel/, ''))));
}

function repairIfBroken() {
    checkTimer = 0;
    const engine = readText(ENGINE);
    if (!engine || !engine.endsWith('/engine.py') || !GLib.file_test(engine, GLib.FileTest.EXISTS)) return GLib.SOURCE_REMOVE;
    if (GLib.file_test(REPAIR_OFF, GLib.FileTest.EXISTS)) return GLib.SOURCE_REMOVE;
    const pid = readText(APPLYING);  // a look is being applied: its bars are half built
    if (pid && /^[0-9]+$/.test(pid) && GLib.file_test(`/proc/${pid}`, GLib.FileTest.EXISTS)) return GLib.SOURCE_REMOVE;
    if (!barsBroken()) return GLib.SOURCE_REMOVE;
    try {
        GLib.spawn_async(null, ['python3', '-I', engine, 'repair'], null, GLib.SpawnFlags.SEARCH_PATH, null);
    } catch (e) {
        global.logError('caramos-look: ' + e);
    }
    return GLib.SOURCE_REMOVE;
}

function spins(icon) {
    if (GLib.file_test(SPIN, GLib.FileTest.EXISTS)) return true;
    if (GLib.file_test(ACTIVE, GLib.FileTest.EXISTS)) return false;
    const g = icon.gicon;
    return g instanceof Gio.FileIcon && g.get_file().get_path() === CARAMOS_LOGO;
}

function spin(applet) {
    const icon = applet._applet_icon;
    if (!icon || icon._caramosSpin || !Main.animations_enabled || !spins(icon)) return;
    icon._caramosSpin = true;
    icon.set_pivot_point(0.5, 0.5);
    const done = () => {
        icon.rotation_angle_z = 0;
        icon._caramosSpin = false;
    };
    icon.ease({rotation_angle_z: 72, duration: SPIN_MS, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
    icon.ease({scale_x: 1.08, scale_y: 1.08, duration: SPIN_MS / 2, mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        onComplete: () => icon.ease({scale_x: 1, scale_y: 1, duration: SPIN_MS / 2,
            mode: Clutter.AnimationMode.EASE_IN_QUAD, onComplete: done, onStopped: done})});
}

function unhookStart() {
    for (const [actor, ids] of hooks) {
        try { ids.forEach(id => actor.disconnect(id)); } catch (e) { /* destroyed */ }
    }
    hooks = [];
}

function hookStart() {
    hookTimer = 0;
    unhookStart();
    const running = imports.ui.appletManager.getRunningInstancesForUuid(START);
    for (const applet of running) {
        const actor = applet.actor;
        const ids = [
            actor.connect('enter-event', () => { spin(applet); return Clutter.EVENT_PROPAGATE; }),
            actor.connect('button-press-event', () => { spin(applet); return Clutter.EVENT_PROPAGATE; }),
            // Reloaded (a look changes its settings) or moved: the new one comes a moment later.
            actor.connect('destroy', () => { hooks = hooks.filter(h => h[0] !== actor); hookLater(); }),
        ];
        hooks.push([actor, ids]);
    }
    if (running.length) {
        hookTries = 0;
    } else if (hookTries++ < 5) {  // not there (yet): a few more tries, then the next applet change
        hookLater();
    }
    return GLib.SOURCE_REMOVE;
}

function hookLater() {
    if (!hookTimer) hookTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1000, hookStart);
}

// The GTK theme picked in Cài đặt > Giao diện over a look's window frame: the frame's copy of the theme
// (<theme>-CaramOS-Looks-1 or -2, engine frames.py) is no longer used, the engine deletes it. Not while a look is being
// applied: the engine sets the theme itself then.
function framesUnused() {
    framesTimer = 0;
    const engine = readText(ENGINE);
    if (!engine || !engine.endsWith('/engine.py') || !GLib.file_test(engine, GLib.FileTest.EXISTS)) return GLib.SOURCE_REMOVE;
    const pid = readText(APPLYING);
    if (pid && /^[0-9]+$/.test(pid) && GLib.file_test(`/proc/${pid}`, GLib.FileTest.EXISTS)) return GLib.SOURCE_REMOVE;
    const themes = GLib.build_filenamev([GLib.get_user_data_dir(), 'themes']);
    let any = false;
    try {
        const e = Gio.File.new_for_path(themes).enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
        let info;
        while ((info = e.next_file(null)) !== null)
            if (/-CaramOS-Looks-[12]$|-caramos-frame-/.test(info.get_name())) any = true;
        e.close(null);
    } catch (err) { /* no themes of the account's own */ }
    if (!any) return GLib.SOURCE_REMOVE;  // nothing to delete: no Python started
    try {
        GLib.spawn_async(null, ['python3', '-I', engine, 'frames-unused'], null, GLib.SpawnFlags.SEARCH_PATH, null);
    } catch (err) {
        global.logError('caramos-look: ' + err);
    }
    return GLib.SOURCE_REMOVE;
}

function init(meta) {}

function enable() {
    GLib.mkdir_with_parents(DIR, 0o755);
    monitor = Gio.File.new_for_path(SOURCE).monitor_file(Gio.FileMonitorFlags.NONE, null);
    monitorId = monitor.connect('changed', (m, file, other, event) => {
        if (event === Gio.FileMonitorEvent.CHANGES_DONE_HINT || event === Gio.FileMonitorEvent.DELETED ||
            event === Gio.FileMonitorEvent.CREATED) later();
    });
    themeId = Main.themeManager.connect('theme-set', later);
    Main.uiGroup.add_style_class_name(SCOPE);
    load();
    goBackIfNeverKept();
    checkTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, CHECK_AFTER, repairIfBroken);
    appletsId = global.settings.connect('changed::enabled-applets', () => { hookTries = 0; hookLater(); });
    hookStart();
    iface = new Gio.Settings({schema_id: 'org.cinnamon.desktop.interface'});
    gtkThemeId = iface.connect('changed::gtk-theme', () => {
        if (framesTimer) GLib.source_remove(framesTimer);
        framesTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, framesUnused);
    });
}

function disable() {
    if (timer) GLib.source_remove(timer);
    timer = 0;
    if (checkTimer) GLib.source_remove(checkTimer);
    checkTimer = 0;
    if (hookTimer) GLib.source_remove(hookTimer);
    hookTimer = 0;
    if (appletsId) global.settings.disconnect(appletsId);
    appletsId = 0;
    if (framesTimer) GLib.source_remove(framesTimer);
    framesTimer = 0;
    if (gtkThemeId) iface.disconnect(gtkThemeId);
    gtkThemeId = 0;
    iface = null;
    unhookStart();
    if (monitor) {
        monitor.disconnect(monitorId);
        monitor.cancel();
        monitor = null;
    }
    if (themeId) Main.themeManager.disconnect(themeId);
    themeId = 0;
    unload();
    Main.uiGroup.remove_style_class_name(`caramos-look-${serial}`);
    Main.uiGroup.remove_style_class_name(SCOPE);
    serial = 0;
}
