// CaramOS look: loads the stylesheet the look modules make, on top of the Cinnamon theme.
//
// The engine (engine.py) writes ~/.config/caramos/look/cinnamon.css. This extension loads it, and loads it again when
// the file changes (inotify, no polling) or when Cinnamon builds a new theme (theme-set drops extra stylesheets).
// Nothing runs while idle.
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const St = imports.gi.St;
const Main = imports.ui.main;

const DIR = GLib.build_filenamev([GLib.get_user_config_dir(), 'caramos', 'look']);
const SOURCE = GLib.build_filenamev([DIR, 'cinnamon.css']);
const CACHE = GLib.build_filenamev([GLib.get_user_cache_dir(), 'caramos', 'look']);

let monitor = null;
let monitorId = 0;
let themeId = 0;
let loaded = null;      // {theme, path}
let serial = 0;
let timer = 0;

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

function init(meta) {}

function enable() {
    GLib.mkdir_with_parents(DIR, 0o755);
    monitor = Gio.File.new_for_path(SOURCE).monitor_file(Gio.FileMonitorFlags.NONE, null);
    monitorId = monitor.connect('changed', (m, file, other, event) => {
        if (event === Gio.FileMonitorEvent.CHANGES_DONE_HINT || event === Gio.FileMonitorEvent.DELETED ||
            event === Gio.FileMonitorEvent.CREATED) later();
    });
    themeId = Main.themeManager.connect('theme-set', later);
    load();
}

function disable() {
    if (timer) GLib.source_remove(timer);
    timer = 0;
    if (monitor) {
        monitor.disconnect(monitorId);
        monitor.cancel();
        monitor = null;
    }
    if (themeId) Main.themeManager.disconnect(themeId);
    themeId = 0;
    unload();
    Main.uiGroup.remove_style_class_name(`caramos-look-${serial}`);
    serial = 0;
}
