// CaramOS looks: the entries of a right click on an app in the Windows 11 Start (winstart.js) and in Launchpad
// (launchpad.js), as the CaramOS look's launcher has them (launcher.js, _appItems): "Đưa ra màn hình nền", "Gỡ cài đặt".
const Cinnamon = imports.gi.Cinnamon;
const Clutter = imports.gi.Clutter;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const Main = imports.ui.main;
const Util = imports.misc.util;

const VI = GLib.get_language_names()[0].startsWith('vi');
const tr = (vi, en) => (VI ? vi : en);

const REMOVE = 'cinnamon-remove-application';   // Cinnamon's "Uninstall"; caramos-ota's guard keeps the input method
const EDGE = 8;   // the small menu's room to the sides of what it lies in

// Where the app's icon goes on the desktop; null when it is there already or the account has no desktop folder (GLib
// gives the home folder then).
function desktopIcon(path) {
    const folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP);
    if (!folder || folder === GLib.get_home_dir()) return null;
    const file = Gio.File.new_for_path(GLib.build_filenamev([folder, GLib.path_get_basename(path)]));
    return file.query_exists(null) ? null : file;
}

// Nemo runs a launcher on the desktop without asking only when it is executable. When it fails, the menu the app is in
// closes first: the fullscreen Launchpad would hide the notice.
function toDesktop(path, icon, close) {
    try {
        Gio.File.new_for_path(path).copy(icon, Gio.FileCopyFlags.NONE, null, null);
        icon.set_attribute_uint32('unix::mode', 0o755, Gio.FileQueryInfoFlags.NONE, null);
    } catch (e) {
        global.logError(`caramos app menu: ${e}`);
        close();
        Main.notify(tr('Chưa đưa được biểu tượng ra màn hình nền', 'The icon could not be put on the desktop'));
    }
}

// The entries that work for this app, [{label, run}]: none for a folder, a file or an app still in the App Center.
// close: closes the menu the app is in, before the uninstaller's window opens.
function appItems(app, close) {
    const id = app && app.get_id && app.get_id();
    if (!id || !Cinnamon.AppSystem.get_default().lookup_app(id)) return [];
    const info = app.get_app_info && app.get_app_info(), path = info && info.get_filename();
    if (!path) return [];
    const items = [], icon = desktopIcon(path);
    if (icon) items.push({label: tr('Đưa ra màn hình nền', 'Add to the desktop'), run: () => toDesktop(path, icon, close)});
    if (GLib.find_program_in_path(REMOVE)) {
        items.push({label: tr('Gỡ cài đặt', 'Uninstall'), run: () => {
            close();
            Util.spawn([REMOVE, path]);
        }});
    }
    return items;
}

// Where a menu of this width and height goes for a click at x, y: its corner at the click, moved in to stay whole in
// `area` ({x, y, width, height}: the Start's frame, as on Xfce, or Launchpad's screen).
function place(x, y, width, height, area, scale) {
    const within = (at, size, from, all) =>
        Math.round(Math.max(from + EDGE * scale, Math.min(at, from + all - EDGE * scale - size)));
    return [within(x, width, area.x, area.width), within(y, height, area.y, area.height)];
}

// A key while a small menu is open, as ln_menu_key() on Xfce: Up and Down choose an entry, Enter runs it, any other key
// closes the menu. menu: its children are the entries' buttons. Returns 'done', 'close', or '' for Escape and a modifier
// alone (Ctrl+Shift switches the input method), which go on as without a menu.
function menuKey(menu, sym) {
    if (sym === Clutter.KEY_Escape || (sym >= 0xffe1 && sym <= 0xffee) || [0xfe03, 0xfe08, 0xfe0a].includes(sym)) return '';
    const items = menu.get_children(), n = items.length;
    const chosen = menu._chosen === undefined ? -1 : menu._chosen;
    if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter) {
        if (chosen < 0) return 'close';
        items[chosen].emit('clicked', 0);   // may close the menu: it is not looked at again
        return 'done';
    }
    const step = {[Clutter.KEY_Down]: 1, [Clutter.KEY_Up]: -1}[sym];
    if (!step) return 'close';
    if (chosen >= 0) items[chosen].remove_style_pseudo_class('hover');
    menu._chosen = chosen < 0 ? (step > 0 ? 0 : n - 1) : (chosen + step + n) % n;
    items[menu._chosen].add_style_pseudo_class('hover');
    return 'done';
}

module.exports = {appItems, menuKey, place};
