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
//
// "Nhắc thông báo mới" (notify_summary, Khay và trạng thái): a small card above the bar at the right, "3 thông báo
// mới", for the notifications that came after Cinnamon's notifications applet was last opened (the applet keeps every
// one until it is cleared: nothing in Cinnamon is "unread"). The engine writes the notify-summary mark while it is
// picked: the words, and whether the look is dark. Clicking the card opens the applet. It hides with nothing new,
// while the applet is open, while a notification is on screen and while notifications are off. Only while it shows,
// a check every 2 seconds catches notifications closed from their banners.
//
// Applets taken off a bar (a look's new set, a reload): Cinnamon (6.6, and its master in 12/2026) leaves behind what an
// applet put outside its bar. Its popup and right-click menus stay in Main.uiGroup, and its actor is never destroyed,
// so the tooltip's handler on the stage keeps it. Each one keeps the whole old applet: about 1-2 MB for each applet
// taken off, 15 MB on a change of look that swaps every applet (VM, 16/12). After Cinnamon has taken an applet off, the
// menus whose button was in it are destroyed, and then its actor (with its tooltips), when it is no longer on a bar.
// A menu already gone or no longer in uiGroup is left alone: once Cinnamon destroys them itself, nothing is done.
// "Ẩn thanh tiêu đề khi phóng to" (topbar max_titleless): while the engine's titleless mark is there, a window
// maximised both ways loses its title bar, as Spices' Maximus does it: _MOTIF_WM_HINTS say "no decorations" (xprop).
// It gets its frame back once it is no longer maximised. The top bar's app name (caramos-appname@caramos) shows the
// window's buttons meanwhile, so only on a monitor whose bar has it (bareMonitors). Only frames Muffin draws: a window
// that draws its own (a GTK header bar) stays as it is, and so does one that had no frame before. The windows it took a frame from are kept in the bare-windows mark, so a
// restarted or reloaded Cinnamon takes them over; off, or the extension off, every one of them gets its frame back.
const Clutter = imports.gi.Clutter;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const GObject = imports.gi.GObject;
const Gtk = imports.gi.Gtk;
const St = imports.gi.St;
const Main = imports.ui.main;
const Meta = imports.gi.Meta;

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
// "Nút Start: Ẩn" (engine.START_HIDDEN): the Start applet's button hidden, the applet kept, so Super opens its menu.
const START_HIDDEN = GLib.build_filenamev([DIR, 'start-hidden']);
const AUTO_DARK_NEXT = GLib.build_filenamev([DIR, 'auto-dark.next']);  // autodark.NEXT
const NO_TASKS = GLib.build_filenamev([DIR, 'no-tasks']);  // engine.NO_TASKS: the look has no window list
const ACTIVE = GLib.build_filenamev([DIR, 'active.json']);
const CARAMOS_LOGO = '/usr/share/pixmaps/caramos-logo.png';  // engine.CARAMOS_LOGO
const START = 'Cinnamenu@json';
const SPIN_MS = 300;
// "Chuyển động" in CaramOS Looks (motion.py): the user's choice, "off" for Tắt.
const MOTION = GLib.build_filenamev([DIR, 'motion.json']);
const SUMMARY = GLib.build_filenamev([DIR, 'notify-summary']);  // engine.NOTIFY_SUMMARY
const NOTIFICATIONS = 'notifications@cinnamon.org';
const CALENDAR = 'calendar@cinnamon.org';
const SUMMARY_GAP = 8;  // px between the card and the bar, and the screen's edge
const TITLELESS = GLib.build_filenamev([DIR, 'titleless']);  // engine.TITLELESS
const BARE = GLib.build_filenamev([DIR, 'bare-windows']);  // the X ids of the windows without their frame now
const MOTIF_BARE = '2, 0, 0, 0, 0';  // _MOTIF_WM_HINTS: decorations given (flag 2), none
const MOTIF_FRAMED = '2, 0, 1, 0, 0';  // all of them

let monitor = null;
let monitorId = 0;
let themeId = 0;
let context = null;     // St.ThemeContext: its scale-factor
let scaleId = 0;
let scale = 0;          // the one the stylesheet was loaded at
let loaded = null;      // {theme, path}
let serial = 0;
let timer = 0;
let checkTimer = 0;
let autoDarkTimer = 0;
let hooks = [];         // [actor, [signal ids]] on the Start buttons
let hookTimer = 0;
let hookTries = 0;
let appletsId = 0;
let iface = null;       // org.cinnamon.desktop.interface: its gtk-theme
let gtkThemeId = 0;
let framesTimer = 0;
let gtkSettings = null;  // the GTK theme as Muffin's frames have it
let gtkSettingsId = 0;
let cornerTimers = [];
let bare = null;  // {on, monitor(Id), createdId, monitorsId, barsIds, pruneId, windows: Map(window -> [ids]), xids}
let removeApplet = null;  // appletManager.removeAppletFromPanels as Cinnamon has it, while it is wrapped
let summary = null;     // {conf, monitor, monitorId, card, label, applet, menuId, trayId, seen, timer, idle, notif}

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

// The pictures of the stylesheet by a name of their own for each size of the desktop (Cài đặt > Hiển thị, 200 %): links
// to their folders in CACHE. St keeps a picture by its file's name alone (st-texture-cache.c), and cuts a bar's in nine
// at the new size: after a change of size in an open session it cut the small picture of before, and the bar was four
// circles and two lenses until the next login.
function picturesAt(css, size) {
    const build = GLib.build_filenamev([DIR, 'build']);
    const links = new Map();
    return css.replace(/url\("file:\/\/(\/[^"]+)\/([^"\/]+)"\)/g, (whole, folder, name) => {
        const inBuild = folder === build || folder.startsWith(`${build}/`);
        const target = inBuild ? build : folder;
        if (!links.has(target)) {
            const id = GLib.compute_checksum_for_string(GLib.ChecksumType.MD5, target, -1).slice(0, 8);
            const link = GLib.build_filenamev([CACHE, `size-${size}-${id}`]);
            try {
                if (!GLib.file_test(link, GLib.FileTest.IS_SYMLINK))
                    Gio.File.new_for_path(link).make_symbolic_link(target, null);
                links.set(target, link);
            } catch (e) {
                links.set(target, target);  // a full disk: the picture by its own name, as before
            }
        }
        return `url("file://${links.get(target)}${folder.slice(target.length)}/${name}")`;
    });
}

// At once, before the next frame is drawn: no picture of the old size is seen, or kept under the new size's name.
function rescale() {
    if (context.scale_factor === scale) return;
    if (timer) GLib.source_remove(timer);
    load();
}

function load() {
    timer = 0;
    scale = context.scale_factor;
    hookLater();  // a new look: "Nút Start" may have changed without the Start applet reloading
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
            GLib.file_set_contents(path, picturesAt(css, scale));
            theme.load_stylesheet(path);
            loaded = {theme, path};
        } catch (e) {
            global.logError('caramos-look: ' + e);
        }
    }
    serial++;
    restyle();
    trayLater();
    Main.caramosLook = {pending: false, serial};
    return GLib.SOURCE_REMOVE;
}

function later() {
    // The engine writes once; editors and copies may write in pieces. Load once things are quiet.
    if (timer) GLib.source_remove(timer);
    timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 150, load);
    // apply.wait_for_look(): the engine waits for this load, not for a fixed time.
    Main.caramosLook = {pending: true, serial};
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

function autoDark() {
    // Sáng hay tối: "Tự động" (autodark.py): the right one at login, when a sunset or sunrise passed while logged out.
    // auto-dark.sh only reads a number; it starts the engine only when a switch is due.
    const engine = readText(ENGINE);
    if (!engine || !engine.endsWith('/engine.py') || !GLib.file_test(AUTO_DARK_NEXT, GLib.FileTest.EXISTS)) return;
    const script = GLib.build_filenamev([GLib.path_get_dirname(engine), 'auto-dark.sh']);
    if (!GLib.file_test(script, GLib.FileTest.EXISTS)) return;
    try {
        GLib.spawn_async(null, ['/bin/sh', script], null, GLib.SpawnFlags.DEFAULT, null);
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

// The user picked "Tắt" for Chuyển động. Not Cinnamon's own switch (Main.animations_enabled): Cinnamon turns that off
// whenever the CPU draws the desktop, and "Tự động" picks Tắt there too, so the star fruit never turned on such a
// machine (owner 20/12, a VM). Its turn is the Start button's mark, 300 ms on a 22 px icon.
function motionOff() {
    try {
        return JSON.parse(readText(MOTION) || '{}').choice === 'off';
    } catch (e) {
        return false;
    }
}

function spin(applet) {
    const icon = applet._applet_icon;
    if (!icon || icon._caramosSpin || motionOff() || !spins(icon)) return;
    icon._caramosSpin = true;
    icon.set_pivot_point(0.5, 0.5);
    const done = () => {
        icon.rotation_angle_z = 0;
        icon._caramosSpin = false;
    };
    // animationRequired: Cinnamon's ease() makes every other animation 0 ms while its animations are off.
    icon.ease({rotation_angle_z: 72, duration: SPIN_MS, mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
        animationRequired: true});
    icon.ease({scale_x: 1.08, scale_y: 1.08, duration: SPIN_MS / 2, mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        animationRequired: true,
        onComplete: () => icon.ease({scale_x: 1, scale_y: 1, duration: SPIN_MS / 2, animationRequired: true,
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
    const hidden = GLib.file_test(START_HIDDEN, GLib.FileTest.EXISTS);
    for (const applet of running) {
        const actor = applet.actor;
        actor.visible = !hidden;
        const ids = [
            actor.connect('enter-event', () => { spin(applet); return Clutter.EVENT_PROPAGATE; }),
            actor.connect('button-press-event', () => { spin(applet); return Clutter.EVENT_PROPAGATE; }),
            // Reloaded (a look changes its settings) or moved: the new one comes a moment later.
            actor.connect('destroy', () => { hooks = hooks.filter(h => h[0] !== actor); hookLater(); }),
        ];
        hooks.push([actor, ids]);
        // Owner (19/12): the Super key turns the star fruit too, as a click does (the menu opens without a click).
        const menu = applet.menu;
        if (menu && menu.connect) {
            hooks.push([menu, [menu.connect('open-state-changed', (m, open) => { if (open) spin(applet); })]]);
        }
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

// Cinnamon's tray (systray@cinnamon.org) draws its icons at the bar's size, never above 16 px. The top bar's "Cỡ
// biểu tượng" names a bigger one on it in the look's stylesheet (-caramos-tray-icon, menubar/style.css): the tray's
// resizeIcons() takes that as its limit instead. Without it, 16 px as Cinnamon has it.
const TRAY = 'systray@cinnamon.org';
let trayTimer = 0;

function traySize(applet) {
    const [ok, cap] = applet.actor.get_theme_node().lookup_length('-caramos-tray-icon', false);
    return Math.min(applet.getPanelIconSize() * global.ui_scale, ok && cap > 0 ? cap : 16 * global.ui_scale);
}

function trayResize() {
    this.icon_size = traySize(this);
    Main.statusIconDispatcher.redisplay();
}

function trayCap() {
    trayTimer = 0;
    for (const applet of imports.ui.appletManager.getRunningInstancesForUuid(TRAY)) {
        applet.resizeIcons = trayResize;  // also when the bar's icon size changes (on_panel_icon_size_changed)
        if (traySize(applet) !== applet.icon_size) applet.resizeIcons();
    }
    return GLib.SOURCE_REMOVE;
}

function trayLater() {
    // after the new stylesheet has reached the tray (restyle), and after applets that came with a look
    if (trayTimer) GLib.source_remove(trayTimer);
    trayTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1500, trayCap);
}

function trayUncap() {
    if (trayTimer) GLib.source_remove(trayTimer);
    trayTimer = 0;
    for (const applet of imports.ui.appletManager.getRunningInstancesForUuid(TRAY)) {
        if (applet.resizeIcons !== trayResize) continue;
        delete applet.resizeIcons;  // the applet's own again
        applet.resizeIcons();
    }
}

// The GTK theme picked in Cài đặt > Giao diện over a look's window frame: the frame's copy of the theme
// (<theme>-CaramOS-Looks-<stamp>, engine frames.py) is no longer used, the engine deletes it. Not while a look is being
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
            if (/-CaramOS-Looks-[0-9a-f]+$|-caramos-frame-/.test(info.get_name())) any = true;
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

// Muffin cuts a window's corners with a mask of its frame, and makes that mask only when the window's size changes: after
// "Góc cửa sổ" (or another theme) the windows that are open kept the old corners until they were resized (computer
// 23/12). Its handler of the surface's size-changed makes the mask again and does nothing else. The frames take the new
// theme a moment after the setting: a mask made in the first 150 ms was the old one or cut a black corner, at 300 ms it
// was right. The later two are for a slow computer.
const CORNERS_AFTER = [300, 1000, 3000];  // ms

function newCorners() {
    for (const actor of global.get_window_actors()) {
        if (!actor.meta_window || !actor.meta_window.decorated) continue;
        for (const child of actor.get_children())
            if (GObject.signal_lookup('size-changed', child.constructor.$gtype)) child.emit('size-changed');
    }
}

function cornersStop() {
    for (const id of cornerTimers) GLib.source_remove(id);
    cornerTimers = [];
}

function cornersLater() {
    cornersStop();
    cornerTimers = CORNERS_AFTER.map(ms => {
        const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            cornerTimers = cornerTimers.filter(other => other !== id);
            newCorners();
            return GLib.SOURCE_REMOVE;
        });
        return id;
    });
}

function summaryConf() {
    try {
        const conf = JSON.parse(readText(SUMMARY));
        return conf && typeof conf.words === 'string' && conf.words.includes('%d') ? conf : null;
    } catch (e) {
        return null;
    }
}

function summaryHide() {
    if (summary.card) summary.card.hide();
    if (summary.timer) GLib.source_remove(summary.timer);
    summary.timer = 0;
}

function summaryUnhook() {
    if (summary.applet && summary.menuId) {
        try { summary.applet.menu.disconnect(summary.menuId); } catch (e) { /* reloaded: gone with it */ }
    }
    summary.applet = null;
    summary.menuId = 0;
}

function summaryPlace(applet) {
    const card = summary.card;
    const box = applet.actor;
    const [ax, ay] = box.get_transformed_position();
    const [aw, ah] = box.get_transformed_size();
    const mon = Main.layoutManager.findMonitorForActor(box) || Main.layoutManager.primaryMonitor;
    const [, cw] = card.get_preferred_width(-1);
    const [, ch] = card.get_preferred_height(cw);
    const side = applet._orientation;
    const panel = applet.panel && applet.panel.actor ? applet.panel.actor : box;
    const [px, py] = panel.get_transformed_position();
    const [pw, ph] = panel.get_transformed_size();
    let x = ax + aw - cw;  // the card's right edge with the applet's
    let y = side === St.Side.TOP ? py + ph + SUMMARY_GAP : py - SUMMARY_GAP - ch;
    if (side === St.Side.LEFT || side === St.Side.RIGHT) {
        x = side === St.Side.LEFT ? px + pw + SUMMARY_GAP : px - SUMMARY_GAP - cw;
        y = ay + (ah - ch) / 2;
    }
    x = Math.max(mon.x + SUMMARY_GAP, Math.min(x, mon.x + mon.width - SUMMARY_GAP - cw));
    y = Math.max(mon.y + SUMMARY_GAP, Math.min(y, mon.y + mon.height - SUMMARY_GAP - ch));
    card.set_position(Math.round(x), Math.round(y));
}

function summaryUpdate() {
    if (!summary) return GLib.SOURCE_REMOVE;
    summary.idle = 0;
    const applet = summary.conf ? imports.ui.appletManager.getRunningInstancesForUuid(NOTIFICATIONS)[0] : null;
    if (applet !== summary.applet) {  // the applet came, went or was reloaded (a look changes its copy)
        summaryUnhook();
        if (applet && applet.menu) {
            summary.applet = applet;
            summary.menuId = applet.menu.connect('open-state-changed', () => summaryLater());
        }
    }
    const count = applet && Array.isArray(applet.notifications) ? applet.notifications.length : 0;
    if (applet && applet.menu && applet.menu.isOpen) summary.seen = count;  // open: every one is seen
    summary.seen = Math.min(summary.seen, count);
    const fresh = count - summary.seen;
    const tray = Main.messageTray;
    const banner = tray && tray._notification && tray._notificationState !== 0;  // messageTray's State.HIDDEN
    const off = summary.notif && !summary.notif.get_boolean('display-notifications');
    if (!summary.conf || !applet || fresh <= 0 || banner || off || !applet.actor.is_visible() || Main.overview.visible) {
        summaryHide();
        if (summary.conf && applet && fresh > 0 && !summary.timer)  // a banner or the overview: look again soon
            summary.timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, summaryTick);
        return GLib.SOURCE_REMOVE;
    }
    if (!summary.card) {
        summary.card = new St.Button({style_class: 'caramos-notify-summary', reactive: true, can_focus: false,
                                      track_hover: true});
        const row = new St.BoxLayout({style_class: 'caramos-notify-summary-box'});
        row.add_actor(new St.Icon({icon_name: 'notifications-symbolic', icon_type: St.IconType.SYMBOLIC,
                                   style_class: 'caramos-notify-summary-icon'}));
        summary.label = new St.Label({style_class: 'caramos-notify-summary-text', y_align: Clutter.ActorAlign.CENTER});
        row.add_actor(summary.label);
        summary.card.set_child(row);
        summary.card.connect('clicked', () => {
            const a = summary && summary.applet;
            if (a && typeof a._openMenu === 'function') a._openMenu();
            summaryLater();
        });
        Main.layoutManager.addChrome(summary.card, {visibleInFullscreen: false, affectsStruts: false});
    }
    if (summary.conf.dark) summary.card.add_style_class_name('caramos-notify-summary-dark');
    else summary.card.remove_style_class_name('caramos-notify-summary-dark');
    summary.label.set_text(summary.conf.words.replace('%d', String(Math.min(fresh, 999))));
    summary.card.show();
    summaryPlace(applet);
    if (!summary.timer) summary.timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, summaryTick);
    return GLib.SOURCE_REMOVE;
}

function summaryTick() {
    if (!summary) return GLib.SOURCE_REMOVE;
    summary.timer = 0;
    summaryUpdate();
    return GLib.SOURCE_REMOVE;
}

function summaryLater() {
    // The applet takes a new notification on the same signal: count after it has.
    if (summary && !summary.idle) summary.idle = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, summaryUpdate);
}

function summaryRead() {
    const was = !!summary.conf;
    summary.conf = summaryConf();
    if (summary.conf && !was) {  // switched on: what is there already is not new
        const applet = imports.ui.appletManager.getRunningInstancesForUuid(NOTIFICATIONS)[0];
        summary.seen = applet && Array.isArray(applet.notifications) ? applet.notifications.length : 0;
    }
    summaryLater();
}

function summaryEnable() {
    summary = {conf: null, card: null, label: null, applet: null, menuId: 0, seen: 0, timer: 0, idle: 0,
               trayId: 0, notif: null, monitor: null, monitorId: 0};
    try {
        summary.notif = new Gio.Settings({schema_id: 'org.cinnamon.desktop.notifications'});
    } catch (e) { /* no such schema: notifications count as on */ }
    summary.monitor = Gio.File.new_for_path(SUMMARY).monitor_file(Gio.FileMonitorFlags.NONE, null);
    summary.monitorId = summary.monitor.connect('changed', (m, file, other, event) => {
        if (event === Gio.FileMonitorEvent.CHANGES_DONE_HINT || event === Gio.FileMonitorEvent.DELETED ||
            event === Gio.FileMonitorEvent.CREATED) summaryRead();
    });
    summary.trayId = Main.messageTray.connect('notify-applet-update', () => summaryLater());
    summaryRead();
}

function summaryDisable() {
    if (!summary) return;
    summaryHide();
    if (summary.idle) GLib.source_remove(summary.idle);
    summaryUnhook();
    if (summary.trayId) Main.messageTray.disconnect(summary.trayId);
    if (summary.monitor) {
        summary.monitor.disconnect(summary.monitorId);
        summary.monitor.cancel();
    }
    if (summary.card) {
        Main.layoutManager.removeChrome(summary.card);
        summary.card.destroy();
    }
    summary = null;
}

function bareSave() {
    try {
        if (bare.xids.size) GLib.file_set_contents(BARE, JSON.stringify([...bare.xids]));
        else Gio.File.new_for_path(BARE).delete(null);
    } catch (e) { /* nothing kept: nothing to give back */ }
}

// One xprop at a time for a window, the last state asked for last: two at once may land the wrong way round.
const bareWanted = new Map();  // X id -> framed, waiting for the xprop before it
const bareBusy = new Set();    // X ids with an xprop running

function bareFrame(xid, framed) {
    bareWanted.set(xid, framed);
    if (!bareBusy.has(xid)) bareNext(xid);
}

function bareNext(xid) {
    if (!bareWanted.has(xid)) return;
    const framed = bareWanted.get(xid);
    bareWanted.delete(xid);
    try {
        const [, pid] = GLib.spawn_async(null, ['xprop', '-id', String(xid), '-f', '_MOTIF_WM_HINTS', '32c', '-set',
                                                '_MOTIF_WM_HINTS', framed ? MOTIF_FRAMED : MOTIF_BARE],
                                         null, GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.DO_NOT_REAP_CHILD, null);
        bareBusy.add(xid);
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, pid, () => {
            GLib.spawn_close_pid(pid);
            bareBusy.delete(xid);
            bareNext(xid);
        });
    } catch (e) {
        global.logError('caramos-look: ' + e);
    }
}

// The monitors whose bars hold the app name, which shows the window's buttons: a window maximised on another monitor
// (a second screen with no top bar) keeps its frame.
function bareMonitors() {
    const panels = new Map(global.settings.get_strv('panels-enabled').map(p => p.split(':')).map(p => [p[0], +p[1]]));
    return new Set(global.settings.get_strv('enabled-applets').map(a => a.split(':'))
        .filter(a => a[3] === 'caramos-appname@caramos' && panels.has(a[0].replace(/^panel/, '')))
        .map(a => panels.get(a[0].replace(/^panel/, ''))));
}

function bareWants(w) {
    return bare.on && w.get_window_type() === Meta.WindowType.NORMAL && w.maximized_horizontally &&
        w.maximized_vertically && !w.is_fullscreen() && !w.is_client_decorated() &&
        bareMonitors().has(w.get_monitor());
}

function bareCheck(w) {
    let xid = 0;
    try { xid = w.get_xwindow(); } catch (e) { return; /* gone */ }
    if (!xid) return;
    const has = bare.xids.has(xid);
    if (bareWants(w)) {
        if (!has && w.decorated) {  // a window with no frame of its own choosing stays so
            bare.xids.add(xid);
            bareFrame(xid, false);
            bareSave();
        }
    } else if (has) {
        bare.xids.delete(xid);
        bareFrame(xid, true);
        bareSave();
    }
}

function bareWatch(w) {
    if (bare.windows.has(w) || w.get_window_type() !== Meta.WindowType.NORMAL) return;
    // Maximised both ways: both notifications come; look once they have.
    const later = () => GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
        if (bare) bareCheck(w);
        return GLib.SOURCE_REMOVE;
    });
    bare.windows.set(w, [w.connect('notify::maximized-horizontally', later),
                         w.connect('notify::maximized-vertically', later),
                         w.connect('notify::fullscreen', later),
                         w.connect('unmanaged', () => {
                             let xid = 0;
                             try { xid = w.get_xwindow(); } catch (e) { /* gone */ }
                             bare.windows.delete(w);
                             // Later: a Cinnamon going away (restarting) unmanages every window and never gets there,
                             // so the next one still has the list.
                             GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                                 if (bare && bare.xids.delete(xid)) bareSave();
                                 return GLib.SOURCE_REMOVE;
                             });
                         })]);
    later();
}

function bareAll() {
    for (const a of global.get_window_actors()) bareWatch(a.meta_window);
    for (const w of bare.windows.keys()) bareCheck(w);
}

// The listed windows that closed while no Cinnamon watched them. Not at once: a Cinnamon starting manages its windows
// after the extensions are on (window-created).
function barePrune() {
    bare.pruneId = 0;
    const live = new Set();
    for (const w of bare.windows.keys()) {
        try { live.add(w.get_xwindow()); } catch (e) { /* gone */ }
    }
    const before = bare.xids.size;
    [...bare.xids].filter(x => !live.has(x)).forEach(x => bare.xids.delete(x));
    if (bare.xids.size !== before) bareSave();
    return GLib.SOURCE_REMOVE;
}

function bareRead() {
    bare.on = GLib.file_test(TITLELESS, GLib.FileTest.EXISTS);
    bareAll();
}

function bareEnable() {
    bare = {on: false, monitor: null, monitorId: 0, createdId: 0, monitorsId: 0, barsIds: [], pruneId: 0,
            windows: new Map(), xids: new Set()};
    try {  // the windows a Cinnamon before this one took the frame from: theirs to give back
        JSON.parse(readText(BARE) || '[]').filter(x => Number.isInteger(x)).forEach(x => bare.xids.add(x));
    } catch (e) { /* none */ }
    bare.monitor = Gio.File.new_for_path(TITLELESS).monitor_file(Gio.FileMonitorFlags.NONE, null);
    bare.monitorId = bare.monitor.connect('changed', (m, file, other, event) => {
        if (event === Gio.FileMonitorEvent.CREATED || event === Gio.FileMonitorEvent.DELETED) bareRead();
    });
    // A new window: maximised from the start, it is so before it shows.
    bare.createdId = global.display.connect('window-created', (d, w) => bareWatch(w));
    // Moved to another monitor (Super + Shift + arrow), or the bars changed: its buttons are there or not any more.
    bare.monitorsId = global.display.connect('window-entered-monitor', (d, i, w) => {
        if (bare.windows.has(w)) bareCheck(w);
    });
    bare.barsIds = ['changed::enabled-applets', 'changed::panels-enabled']
        .map(s => global.settings.connect(s, bareAll));
    bareRead();
    bare.pruneId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 10, barePrune);
}

function bareDisable() {
    if (!bare) return;
    for (const [w, ids] of bare.windows) {
        try { ids.forEach(id => w.disconnect(id)); } catch (e) { /* gone */ }
    }
    // Still on in the settings, with the mark there: a reload (CaramOS Looks updated) or Cinnamon going away. The
    // windows keep their state and the list, which the next enable() takes over: a frame given back and taken away
    // again at once makes Muffin unmaximise the window.
    const reload = GLib.file_test(TITLELESS, GLib.FileTest.EXISTS) &&
        global.settings.get_strv('enabled-extensions').includes('caramos-look@caramos');
    if (!reload) {
        for (const xid of bare.xids) bareFrame(xid, true);
        bare.xids.clear();
    }
    bareSave();
    if (bare.createdId) global.display.disconnect(bare.createdId);
    if (bare.monitorsId) global.display.disconnect(bare.monitorsId);
    bare.barsIds.forEach(id => global.settings.disconnect(id));
    if (bare.pruneId) GLib.source_remove(bare.pruneId);
    if (bare.monitor) {
        bare.monitor.disconnect(bare.monitorId);
        bare.monitor.cancel();
    }
    bare = null;
}

function init(meta) {}

// Cinnamon's notifications applet goes on listening to the message tray after it left the bar (Cinnamon 6.6; cured after
// 6.6.7). It then puts every notification into a list that is gone: several hundred error lines each, 1.5 MB in
// ~/.xsession-errors (842 MB in eight hours, VM 24/12), and it stays in memory with every notification. A bound handler
// does not say whose it is. This applet's reads ignoreTransientNotifications first, so each is asked with an empty,
// transient notification: that of an applet still on a bar ends there too, before it has changed anything.
function notificationsLetGo(applet) {
    const tray = Main.messageTray;
    const connections = tray && tray._signalConnections;
    if (!connections || typeof applet._notification_added !== 'function') return;
    try {
        if (applet.settings && applet.settings.finalize) applet.settings.finalize();
    } catch (e) {
        global.logError(e);
    }
    let asked = false;
    Object.defineProperty(applet, 'ignoreTransientNotifications', {configurable: true, set: () => {},
                                                                   get: () => { asked = true; return true; }});
    for (const [key, {id = Number(key), name, callback}] of Object.entries(connections)) {
        if (name !== 'notify-applet-update' || !/\b_notification_added$/.test(callback.name)) continue;
        asked = false;
        try {
            callback(tray, {isTransient: true, destroy: () => {}});
        } catch (e) { /* another applet's, for want of a notification */ }
        if (asked) tray.disconnect(id);
    }
}

// Cinnamon's calendar goes on working after it left the bar: its events manager answers the calendar server and its month
// is drawn again, in the popup that sweepApplet took away. A line and a stack in ~/.xsession-errors for each of the 42 days,
// twice over ("has been already disposed": 182 lines for three changes of look, Cinnamon 6.8, VM 27/12). Its handlers are
// bound and it keeps no number of them, so what they end in does nothing from here on.
function calendarLetGo(applet) {
    const {events_manager: events, _calendar: month, event_list: list} = applet;
    const nothing = () => {};
    const still = (object, ...names) => names.forEach(name => {
        if (object && typeof object[name] === 'function') object[name] = nothing;
    });
    still(applet, '_updateClockAndDate', '_onSettingsChanged');
    still(events, 'queue_reload', 'select_date', '_start_gc_timer');
    still(month, 'setDate', '_buildHeader', '_update', '_queue_update');
    still(list, 'set_date', 'set_events');
    try {
        if (applet.settings && applet.settings.finalize) applet.settings.finalize();
        if (events && events.disconnectAll) events.disconnectAll();
        for (const id of ['_no_events_timeout_id', '_scroll_to_idle_id']) {
            if (list && list[id] > 0) GLib.source_remove(list[id]);
            if (list) list[id] = 0;
        }
    } catch (e) {
        global.logError(e);
    }
}

function sweepApplet(uuid, applet) {
    const AppletManager = imports.ui.appletManager;
    if (!applet || !applet.actor) return;
    try {
        if (AppletManager.getRunningInstancesForUuid(uuid).includes(applet)) return;  // still on a bar
    } catch (e) {
        return;
    }
    if (uuid === NOTIFICATIONS) notificationsLetGo(applet);
    if (uuid === CALENDAR) calendarLetGo(applet);
    Main.uiGroup.get_children().forEach(child => {
        try {
            const menu = child._delegate;
            const button = menu && menu.sourceActor;
            if (!button || !menu.destroy || !(button === applet.actor || applet.actor.contains(button))) return;
            if (menu.isOpen) menu.close(false);
            menu.destroy();
        } catch (e) {
            global.logError(e);
        }
    });
    sweepActorLater(uuid, applet);
}

// The actor of an applet taken off every bar goes once Cinnamon is done with it. Cinnamon flashes an applet 300 ms
// after it adds one and reads its actor then (applet.js, on_applet_added_to_panel_internal; finishExtensionLoad adds a
// reloaded applet that way). Destroyed before, the flash read a disposed StBoxLayout and Cinnamon died into its fallback
// mode (VM 20/12: a look switch reloaded the Control Center, then moved it on the bar before the flash). Low priority:
// after every default-priority source due in the same turn, the flash among them.
const SWEEP_DELAY = 1000;

function sweepActorLater(uuid, applet) {
    const actor = applet.actor;
    let alive = true;
    const destroyId = actor.connect('destroy', () => { alive = false; });
    GLib.timeout_add(GLib.PRIORITY_LOW, SWEEP_DELAY, () => {
        if (!alive) return GLib.SOURCE_REMOVE;  // destroyed meanwhile, its handlers with it
        actor.disconnect(destroyId);
        try {
            const AppletManager = imports.ui.appletManager;
            if (!AppletManager.getRunningInstancesForUuid(uuid).includes(applet) && !actor.get_parent())
                actor.destroy();
        } catch (e) {
            global.logError(e);
        }
        return GLib.SOURCE_REMOVE;
    });
}

function sweepEnable() {
    const AppletManager = imports.ui.appletManager;
    if (removeApplet || typeof AppletManager.removeAppletFromPanels !== 'function') return;
    removeApplet = AppletManager.removeAppletFromPanels;
    const original = removeApplet;
    AppletManager.removeAppletFromPanels = function (definition, ...rest) {
        const applet = definition ? definition.applet : null;
        const result = original.call(this, definition, ...rest);
        if (applet) sweepApplet(definition.uuid, applet);
        return result;
    };
}

function sweepDisable() {
    if (removeApplet) imports.ui.appletManager.removeAppletFromPanels = removeApplet;
    removeApplet = null;
}

// A bar's tooltips over the middle of their item (the macOS look's dock): Cinnamon puts a panel item's tooltip over the
// mouse, so a name sat off the icon it names (owner, 17/12). A bar whose look sets -caramos-tip-gap (dock/style.css)
// gets its tooltips centred on the item, that far from the bar, within the screen; the other bars stay as they were.
let tipShow = null;

function tipCentre(tip) {
    if (!tip.visible || (tip.orientation !== St.Side.BOTTOM && tip.orientation !== St.Side.TOP)) return;
    const item = tip._panelItem && tip._panelItem.actor;
    if (!item || !item.get_stage()) return;
    let panel = item.get_parent();
    while (panel && panel.get_name() !== 'panel') panel = panel.get_parent();
    if (!panel) return;
    const gap = panel.get_theme_node().get_length('-caramos-tip-gap');
    if (!gap) return;
    const monitor = Main.layoutManager.findMonitorForActor(item);
    const [, , width] = tip._tooltip.get_preferred_size();
    const [x] = item.get_transformed_position();
    let left = Math.round(x + item.width / 2 - width / 2);
    left = Math.max(monitor.x, Math.min(left, monitor.x + monitor.width - width));
    const top = tip._tooltip.y + (tip.orientation === St.Side.BOTTOM ? -gap : gap);
    tip._tooltip.set_position(left, Math.round(top));
}

function tipEnable() {
    if (tipShow) return;
    const proto = imports.ui.tooltips.PanelItemTooltip.prototype;
    const show = tipShow = proto.show;
    proto.show = function () {
        show.call(this);
        try {
            tipCentre(this);
        } catch (e) {
            global.logError(e);
        }
    };
}

function tipDisable() {
    if (tipShow) imports.ui.tooltips.PanelItemTooltip.prototype.show = tipShow;
    tipShow = null;
}

// No icons on the desktop (Nemo's desktop-layout false::false, the Hyprland look): Nemo keeps an empty see-through
// desktop window. Muffin 6.6 gets no damage of it, so each paint sets a 200 ms timeout that invalidates it again
// (meta-shaped-texture.c, texture_is_idle_and_not_mipmapped): the screen is painted 5 times a second, 60-70 % of a
// CPU at rest without a graphics driver (VM 20/12). Its actor gets opacity 0 meanwhile: Clutter skips it, the screen
// is the same and the right-click still reaches Nemo. Not hidden: hidden from login, the right-click shows no menu.
const NEMO_DESKTOP = 'org.nemo.desktop';
let blank = null;  // {settings, layoutId, createdId, idle}

function blankActors() {
    return global.get_window_actors().filter(a => {
        const w = a.get_meta_window();
        return w && w.get_window_type() === Meta.WindowType.DESKTOP && w.get_wm_class() === 'Nemo-desktop';
    });
}

function blankCheck() {
    if (!blank) return GLib.SOURCE_REMOVE;
    blank.idle = 0;
    const empty = blank.settings.get_string('desktop-layout') === 'false::false';
    for (const actor of blankActors()) actor.opacity = empty ? 0 : 255;
    return GLib.SOURCE_REMOVE;
}

function blankLater() {
    // Nemo makes its new window after the setting changes; Muffin makes the actor after the window
    if (blank && !blank.idle) blank.idle = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 500, blankCheck);
}

function blankEnable() {
    const source = Gio.SettingsSchemaSource.get_default();
    if (blank || !source || !source.lookup(NEMO_DESKTOP, true)) return;
    const settings = new Gio.Settings({schema_id: NEMO_DESKTOP});
    blank = {settings, idle: 0};
    blank.layoutId = settings.connect('changed::desktop-layout', blankLater);
    blank.createdId = global.display.connect('window-created', (d, w) => {
        if (w.get_window_type() === Meta.WindowType.DESKTOP) blankLater();
    });
    blankCheck();
}

function blankDisable() {
    if (!blank) return;
    if (blank.idle) GLib.source_remove(blank.idle);
    blank.settings.disconnect(blank.layoutId);
    global.display.disconnect(blank.createdId);
    blank = null;
    for (const actor of blankActors()) actor.opacity = 255;
}

// The same loop on a tray icon that never changes (flameshot's, VM 21/12): at some places on the bar the stage's
// projection draws it 15.9999 px wide, Muffin takes that as scaled and wants mipmaps. Tray icons, like every
// override-redirect window (menus, tooltips), are only drawn at their own size: their textures make none.
let noMipId = 0;

function noMip(actor, on = false) {
    const texture = actor && actor.get_texture && actor.get_texture();
    if (texture) texture.set_create_mipmaps(on);
}

function noMipWindow(w) {
    if (!w.is_override_redirect()) return;
    if (w.get_compositor_private()) noMip(w.get_compositor_private());
    else GLib.idle_add(GLib.PRIORITY_DEFAULT, () => { noMip(w.get_compositor_private()); return GLib.SOURCE_REMOVE; });
}

function noMipEnable() {
    if (noMipId) return;
    noMipId = global.display.connect('window-created', (d, w) => noMipWindow(w));
    global.get_window_actors().forEach(a => noMipWindow(a.get_meta_window()));
}

function noMipDisable() {
    if (!noMipId) return;
    global.display.disconnect(noMipId);
    noMipId = 0;
    global.get_window_actors().forEach(a => { if (a.get_meta_window().is_override_redirect()) noMip(a, true); });
}

function enable() {
    GLib.mkdir_with_parents(DIR, 0o755);
    monitor = Gio.File.new_for_path(SOURCE).monitor_file(Gio.FileMonitorFlags.NONE, null);
    monitorId = monitor.connect('changed', (m, file, other, event) => {
        if (event === Gio.FileMonitorEvent.CHANGES_DONE_HINT || event === Gio.FileMonitorEvent.DELETED ||
            event === Gio.FileMonitorEvent.CREATED) later();
    });
    themeId = Main.themeManager.connect('theme-set', later);
    context = St.ThemeContext.get_for_stage(global.stage);
    scaleId = context.connect('notify::scale-factor', rescale);
    Main.uiGroup.add_style_class_name(SCOPE);
    load();
    goBackIfNeverKept();
    // After Cinnamon has settled, like the bars' check: a switch is a look change.
    autoDarkTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, CHECK_AFTER, () => {
        autoDarkTimer = 0;
        autoDark();
        return GLib.SOURCE_REMOVE;
    });
    checkTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, CHECK_AFTER, repairIfBroken);
    appletsId = global.settings.connect('changed::enabled-applets', () => { hookTries = 0; hookLater(); trayLater(); });
    hookStart();
    iface = new Gio.Settings({schema_id: 'org.cinnamon.desktop.interface'});
    gtkThemeId = iface.connect('changed::gtk-theme', () => {
        if (framesTimer) GLib.source_remove(framesTimer);
        framesTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, framesUnused);
    });
    gtkSettings = Gtk.Settings.get_default();
    if (gtkSettings) gtkSettingsId = gtkSettings.connect('notify::gtk-theme-name', cornersLater);
    summaryEnable();
    bareEnable();
    sweepEnable();
    tipEnable();
    blankEnable();
    noMipEnable();
}

function disable() {
    noMipDisable();
    blankDisable();
    trayUncap();
    sweepDisable();
    tipDisable();
    bareDisable();
    summaryDisable();
    if (timer) GLib.source_remove(timer);
    timer = 0;
    delete Main.caramosLook;  // apply.wait_for_look(): no extension, the fixed wait
    if (checkTimer) GLib.source_remove(checkTimer);
    checkTimer = 0;
    if (autoDarkTimer) GLib.source_remove(autoDarkTimer);
    autoDarkTimer = 0;
    if (hookTimer) GLib.source_remove(hookTimer);
    hookTimer = 0;
    if (appletsId) global.settings.disconnect(appletsId);
    appletsId = 0;
    if (framesTimer) GLib.source_remove(framesTimer);
    framesTimer = 0;
    if (gtkThemeId) iface.disconnect(gtkThemeId);
    gtkThemeId = 0;
    iface = null;
    if (gtkSettingsId) gtkSettings.disconnect(gtkSettingsId);
    gtkSettingsId = 0;
    gtkSettings = null;
    cornersStop();
    unhookStart();
    for (const applet of imports.ui.appletManager.getRunningInstancesForUuid(START)) applet.actor.visible = true;
    if (monitor) {
        monitor.disconnect(monitorId);
        monitor.cancel();
        monitor = null;
    }
    if (themeId) Main.themeManager.disconnect(themeId);
    themeId = 0;
    if (scaleId) context.disconnect(scaleId);
    scaleId = 0;
    context = null;
    unload();
    Main.uiGroup.remove_style_class_name(`caramos-look-${serial}`);
    Main.uiGroup.remove_style_class_name(SCOPE);
    serial = 0;
}
