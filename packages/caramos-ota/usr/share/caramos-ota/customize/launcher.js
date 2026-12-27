// CaramOS looks: the launcher of the CaramOS look, opened from the Start button or the Super key when Cinnamenu's
// `caramos-launcher` switch is on. A bubble in the bottom-left corner, 8 px from the screen edge and the shelf:
// search across the top, "Mở gần đây" (the five apps opened most), then every app A to Z in five columns. Typing
// searches apps and settings. The power button at the search box's right end opens Ngủ, Khởi động lại, Tắt máy and
// Đăng xuất (owner 24/12, H-1290: people looked for them here); the quick settings have them too.
//
// Built on the first opening and kept, hidden, while closed, as Cinnamon's own menu is: building it at every opening
// held the first frame 0.6 to 1.7 s on a computer without a graphics driver (perfbench, menu-open). The list is
// built again only when apps come or go, the "Mở gần đây" row when it changes. The only animation is the rise on
// open and the drop on close, which follow Cinnamon's "effects on menus" switch.

const Clutter = imports.gi.Clutter;
const Gio = imports.gi.Gio;
const Cinnamon = imports.gi.Cinnamon;
const GdkPixbuf = imports.gi.GdkPixbuf;
const GLib = imports.gi.GLib;
const Pango = imports.gi.Pango;
const St = imports.gi.St;
const Main = imports.ui.main;
const Util = imports.misc.util;
const {menuGroups} = require('./menugroups');
const {everyday, recentRow, parsePins, togglePin} = require('./recent');
const caramosSearch = require('./caramosSearch');
const appmenu = require('./appmenu');   // the keys in the small menu
// Files of the home folder for the search, found while typing pauses (owner 20/12: "2026" found no picture).
const homesearch = require('./homesearch');
const {Zoom, cells, keepPlace, resize, loosen, GRID, LIST} = require('./iconsize');   // Ctrl and the mouse wheel

const WIDTH = 624;
const HEIGHT = 656;
const GAP = 8;                                  // from the screen edge and from the shelf
const RECENT = 5;
const PINNED_ROWS = 2;                          // of the look's pinned apps over the folders; all of one's own
const PINS = GLib.build_filenamev([GLib.get_user_config_dir(), 'caramos', 'menu-pins']);
const PAD = 12;                                 // the grid's inset from the bubble's sides
const SIDE = 176;
const MIN_HEIGHT = 320;                         // the home view's height never under this (owner 19/12: as tall as it is)                               // the groups' column ("Cột nhóm bên trái")
const WARM_STEP = 24;                           // widgets styled per idle turn before the first opening
const SHADE = 56;                               // the shadow picture's room around the bubble (shadow.svg)
// Opening shows the first rows at once and adds the others once it has risen, a few rows at a time while Cinnamon is
// idle: building every tile before the first frame took 1.7 s on a computer without a graphics driver (perfbench,
// menu-open), and rows built during the rise slowed it to 6 frames a second. FIRST and CHUNK are rows.
const FIRST = 4;
const CHUNK = 4;
// The launcher's options in CaramOS Looks (Menu Start), as xfce4-caramos-plugin's launcher has them (launcher-1):
// written by the engine (apply.LN_OPTIONS) with those not at their default only, read at each opening (a change of
// them alone does not always reload the menu). The transparency is in the stylesheet.
const SLEEP_ICON = GLib.build_filenamev([GLib.get_home_dir(), '.local/share/caramos/look/ws-sleep-symbolic.svg']);
const REMOVE = 'cinnamon-remove-application';   // Cinnamon's "Uninstall"; caramos-ota's guard keeps the input method
const OPTIONS = GLib.build_filenamev([GLib.get_home_dir(), '.config', 'caramos', 'look', 'launcher.json']);
const DEFAULTS = {view: 'grid', 'icon-size': null, place: 'corner', size: 'normal', 'show-recent': true,
                  groups: 'folders'};

function readOptions() {
    const o = Object.assign({}, DEFAULTS);
    try {
        const [ok, bytes] = GLib.file_get_contents(OPTIONS);
        if (ok) Object.assign(o, JSON.parse(imports.byteArray.toString(bytes)));
    } catch (e) { /* none: the launcher as it was */ }
    if (!['grid', 'list'].includes(o.view)) o.view = 'grid';
    if (!(o.columns >= 1 && o.columns <= 8)) o.columns = o.view === 'list' ? 1 : 5;  // a list: one column
    if (![0, 16, 24, 32, 48, 64].includes(o['icon-size'])) o['icon-size'] = null;
    if (o['icon-size'] === 0 && o.view !== 'list') o['icon-size'] = null;  // no icon only in a list
    if (!['folders', 'sidebar', 'flat'].includes(o.groups)) o.groups = 'folders';
    return o;
}
// The glass under the bubble (owner, 20/12): the wallpaper under it, blurred, and the bubble's colour over it; never
// the windows or the desktop behind it. The blurred picture is the copy CaramOS Looks made when it put the picture on
// the desktop (wallimg.glass: glass-<16 hex of the SHA-256 of its path>.jpg, blurred a little, "Mờ vừa", not older
// than the picture); else Launchpad's (launchpad.js, blurred 36 px), so a picture put on the desktop without the look
// still lies on glass: the release set's blur/<name> for CaramOS's wallpapers, <name>-blur.jpg next to any other.
// None: the glass is the bubble's colour, solid (.caramos-ln-glass). -> {uri, width, height} or null.
const MADE = GLib.build_filenamev([GLib.get_home_dir(), '.config', 'caramos', 'look', 'build', 'wall']);
const SIZES = new Map();                        // a picture's size by its path and time, read once

function modified(path) {
    try {
        return Gio.File.new_for_path(path).query_info('time::modified', Gio.FileQueryInfoFlags.NONE, null)
            .get_attribute_uint64('time::modified');
    } catch (e) {
        return -1;
    }
}

// The picture the desktop shows. On Cinnamon 6.8 (Linux Mint 27, CaramOS 2.x) that is the first entry of
// picture-uri-list: its Backgrounds page writes the list alone, and picture-uri keeps an older picture, or the default,
// until a program writes it. Cinnamon 6.6 (CaramOS 1.x) has no such key and reads picture-uri as before.
function shownWallpaperUri(settings) {
    const listed = settings.settings_schema.has_key('picture-uri-list')
        ? settings.get_value('picture-uri-list').deepUnpack() : [];
    for (const entry of listed) {
        let value = entry['picture-uri'];
        if (value instanceof GLib.Variant) value = value.unpack();
        if (value) return value;
    }
    return settings.get_string('picture-uri');
}

function glassPicture() {
    let path = null;
    try {
        const uri = shownWallpaperUri(new Gio.Settings({schema_id: 'org.cinnamon.desktop.background'}));
        path = uri ? Gio.File.new_for_uri(uri).get_path() : null;
    } catch (e) {
        path = null;
    }
    if (!path) return null;
    const sum = GLib.compute_checksum_for_string(GLib.ChecksumType.SHA256, path, -1).slice(0, 16);
    const made = GLib.build_filenamev([MADE, `glass-${sum}.jpg`]);
    let pic = GLib.file_test(made, GLib.FileTest.EXISTS) && modified(made) >= modified(path) ? made : null;
    if (!pic) {
        const found = [];
        const set = GLib.path_get_dirname(GLib.path_get_dirname(path));
        if (GLib.path_get_basename(set) === 'caramos-wallpapers')
            found.push(GLib.build_filenamev([set, 'blur', GLib.path_get_basename(path)]));
        found.push(path.replace(/\.[^./]+$/, '') + '-blur.jpg');
        pic = found.find(f => GLib.file_test(f, GLib.FileTest.EXISTS)) || null;
    }
    if (!pic) return null;
    const key = `${pic}|${modified(pic)}`;
    if (!SIZES.has(key)) {
        let size = null;
        try {
            const [, width, height] = GdkPixbuf.Pixbuf.get_file_info(pic);
            if (width > 0 && height > 0) size = {uri: Gio.File.new_for_path(pic).get_uri(), width, height};
        } catch (e) {
            size = null;
        }
        SIZES.set(key, size);
    }
    return SIZES.get(key);
}

// How a name breaks over two lines, measured once per name and width for the session: [first line, second line, too wide].
// Actors take real pixels, while St scales the stylesheet's lengths and the icons' sizes by the desktop's 100 % or
// 200 %: every length given to an actor goes through px(), or the menu is half its size at 200 % (Mkt, 22/12).
const px = n => n * (global.ui_scale || 1);
const FITS = new Map();
// Vietnamese as written, English for a session in any other language (as CaramOS Looks's words.py).
const VI = GLib.get_language_names()[0].startsWith('vi');
const tr = (vi, en) => (VI ? vi : en);
const HINT = tr('Tìm ứng dụng, cài đặt…', 'Search for apps and settings…');

function fold(s) {
    return (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D')
        .toLowerCase();
}

function shown(app) {
    if (!app || app.get_nodisplay()) return false;
    // Owner (17/12): the classic menu finds Terminal; this one did not. GNOME Terminal says OnlyShowIn=GNOME;Unity;,
    // so should_show() is false on Cinnamon, but Cinnamon's own menu lists every app without NoDisplay.
    return true;
}

var Launcher = class Launcher {
    constructor(applet) {
        this.applet = applet;
        this.actor = null;
        this._open = false;
        this.pool = null;
        this.rows = [];
        this.selected = -1;
        this.o = readOptions();
        this.list = this.o.view === 'list';
        this._runs = [];
        this._zoom = new Zoom(() => [this._usual, this.list ? LIST : GRID], () => this._resize());
        // Apps installed or removed: the list is built again at the next opening.
        this._appsId = Cinnamon.AppSystem.get_default().connect('installed-changed', () => {
            this.pool = null;
            this._prepareSoon();
        });
        // A new look or icon theme: styles and icons again before the next opening. St tells a closed menu's outermost
        // widget only, so the first opening read all the others again (some 170, icons too) and held its first frame.
        this._styleId = Main.uiGroup.connect('style-changed', () => {
            if (!this.isOpen) this._warmSoon();
        });
        this._prepareSoon();
    }

    // Built while Cinnamon has nothing else to do, so even the first opening only shows it.
    _prepareSoon() {
        if (this._prepId) return;
        this._prepId = GLib.idle_add(GLib.PRIORITY_LOW, () => {
            this._prepId = 0;
            if (!this.isOpen && this._ready() && this.view !== 'home') this._home();
            this._warmSoon();
            return GLib.SOURCE_REMOVE;
        });
    }

    // Style the prebuilt bubble while Cinnamon is idle, a few widgets at a time: the first opening after login
    // styled every widget and looked up every icon (the folders' small ones too) at once and took 2 s on a computer
    // without a graphics driver. Icons load when their style is set, mapped or not.
    _warmSoon() {
        if (this._warmId) GLib.source_remove(this._warmId);   // from the top: a look came meanwhile
        this._warmId = 0;
        if (!this.actor) return;
        const todo = [];
        const walk = a => {
            if (a instanceof St.Widget) todo.push(a);
            a.get_children().forEach(walk);
        };
        walk(this.bubble);
        this._warmId = GLib.idle_add(GLib.PRIORITY_LOW, () => {
            if (this.isOpen || !todo.length) {
                this._warmId = 0;
                return GLib.SOURCE_REMOVE;
            }
            todo.splice(0, WARM_STEP).forEach(w => w.get_stage() && w.ensure_style());
            return GLib.SOURCE_CONTINUE;
        });
    }

    // The bubble for this screen and bar, and the list of apps: false while there is no screen yet.
    _ready() {
        const mon = Main.layoutManager.primaryMonitor;
        if (!mon) return false;
        const barH = this._panelHeight();
        // The options again at each opening, as Launchpad and the Windows 11 Start read theirs: a look that changes
        // only them ("Kiểu: Danh sách", "Chỗ mở: Giữa màn hình") may leave this menu as it was, and up to 1.6.0 they
        // then waited for the next restart of Cinnamon (owner, 17/12).
        this.o = readOptions();
        this.list = this.o.view === 'list';
        const where = `${mon.x},${mon.y},${mon.width}x${mon.height},${barH},${this._atTop()},${JSON.stringify(this.o)}`;
        const resized = this._zoom.read();      // another menu may have changed it
        if (!this.actor || this._where !== where) {
            this._build(mon, barH);
            this._where = where;
        } else if (resized) {
            this._resize();
        }
        if (!this.pool) {
            this.pool = this._pool();
            this.groups = menuGroups(shown);
            this.view = null;
        }
        return true;
    }

    get isOpen() {
        return this._open;
    }

    toggle() {
        if (this.isOpen) this.close();
        else this.open();
    }

    _animate() {
        return global.settings.get_boolean('desktop-effects-on-menus');
    }

    _panelHeight() {
        const panel = this.applet.panel;
        return panel && panel.actor ? panel.actor.get_height() : 48;
    }

    _atTop() {
        return this.applet._orientation === St.Side.TOP;
    }

    // Every launchable app with its search text; settings panes are searched but not listed A to Z.
    _pool() {
        const pool = [];
        for (const app of Cinnamon.AppSystem.get_default().get_all()) {
            if (!shown(app)) continue;
            const info = app.get_app_info();
            const id = app.get_id() || '';
            const cats = (info && info.get_categories && info.get_categories()) || '';
            const settings = id.startsWith('cinnamon-settings-') || cats.includes('X-Cinnamon-Settings-Panel');
            const gen = info && info.get_generic_name ? info.get_generic_name() || '' : '';
            const kw = info && info.get_keywords ? (info.get_keywords() || []).join(' ') : '';
            pool.push({app, name: app.get_name(), settings, hay: fold(`${app.get_name()} ${gen} ${kw} ${id}`)});
        }
        pool.sort((a, b) => a.name.localeCompare(b.name, 'vi'));
        return pool;
    }

    // "Mở gần đây": the apps opened most (Cinnamon counts them), topped up with the everyday apps (recent.js), five
    // at most.
    _recent() {
        let used = [];
        try {
            used = Cinnamon.AppUsage.get_default().get_most_used();
        } catch (e) {
            try {
                used = Cinnamon.AppUsage.get_default().get_most_used('');
            } catch (e2) {
                used = [];
            }
        }
        const sys = Cinnamon.AppSystem.get_default();
        let browser = null;
        try {
            const web = Gio.AppInfo.get_default_for_uri_scheme('http');
            browser = web ? web.get_id() : null;
        } catch (e) {
            browser = null;
        }
        const fill = everyday(browser).map(id => sys.lookup_app(id));
        if (!this.o['show-recent']) return [];
        return recentRow(used, fill, RECENT, app => (shown(app) ? app.get_id() : null));
    }

    // The bubble, for this screen and bar: built again when they change.
    _build(mon, barH) {
        if (this.actor) this.actor.destroy();
        this.mon = mon;
        this.rows = [];
        this.selected = -1;
        this.view = null;
        this._recentKey = null;

        // "Cỡ bảng": 0.85 or 1.2 times, never more than the screen less the shelf and 8 px around.
        const scale = {small: 0.85, large: 1.2}[this.o.size] || 1;
        const gap = px(GAP), shade = px(SHADE);
        if (this._ui !== px(1)) FITS.clear();   // the widths in it are of the other scale
        this._ui = px(1);
        const height = Math.min(Math.round(px(HEIGHT) * scale), mon.height - barH - 2 * gap);
        const width = Math.min(Math.round(px(WIDTH) * scale), mon.width - 2 * gap);
        // "Chỗ mở": by the Start button (its left edge, kept 8 px inside the screen), or the middle of the screen less
        // the shelf.
        const area = mon.y + (this._atTop() ? barH : 0), free = mon.height - barH;
        let x = mon.x + gap, y = this._atTop() ? area + gap : area + free - gap - height;
        if (this.o.place === 'center') {
            x = mon.x + Math.round((mon.width - width) / 2);
            y = area + Math.round((free - height) / 2);
        } else if (this.applet.actor) {
            const [bx] = this.applet.actor.get_transformed_position();
            x = Math.max(mon.x + gap, Math.min(Math.round(bx), mon.x + mon.width - gap - width));
        }
        // The bubble over its shadow, which is a picture (the theme's .caramos-ln-shade): neither the shadow nor the
        // holder takes clicks, so a click in the shadow is a click outside (_onCaptured). No layer over the whole
        // screen: showing one made every opening repaint all of it.
        this.bubble = new St.Widget({width: width + 2 * shade, height: height + 2 * shade});
        this.bubble.set_position(x - shade, y - shade);
        this._shade = new St.Widget({style_class: 'caramos-ln-shade', width: width + 2 * shade,
                                     height: height + 2 * shade});
        this.bubble.add_child(this._shade);
        // The glass (glassPicture), as big as the bubble and under it: the bubble's colour, see-through by "Độ trong
        // suốt", lies on it.
        this._glass = new St.Widget({style_class: 'caramos-ln-glass', width, height});
        this._glass.set_position(shade, shade);
        this.bubble.add_child(this._glass);
        // What _fitHeight needs to stand a shorter bubble where this one stands.
        this._maxHeight = height;
        this._width = width;
        this._place = {y, bottom: y + height, middle: y + height / 2, x};
        this.panel = new St.BoxLayout({style_class: 'caramos-ln' + (this.list ? ' caramos-ln-list' : ''), vertical: true,
                                       reactive: true, width, height});
        this.panel.set_position(shade, shade);
        this.bubble.add_child(this.panel);
        this.actor = this.bubble;

        const top = new St.BoxLayout({style_class: 'caramos-ln-top'});
        this.search = new St.Entry({style_class: 'caramos-ln-search', hint_text: HINT, can_focus: true,
                                    track_hover: true});
        this.search.set_primary_icon(new St.Icon({icon_name: 'edit-find-symbolic', style_class: 'caramos-ln-search-icon'}));
        top.add(this.search, {expand: true, x_fill: true, y_fill: false, y_align: St.Align.MIDDLE});
        this._power = null;
        if (this.o.power !== false) {   // the Hyprland look's bubble has none
            const power = new St.Button({style_class: 'caramos-ln-power', reactive: true, track_hover: true,
                                         accessible_name: tr('Nguồn', 'Power'),
                                         child: new St.Icon({icon_name: 'system-shutdown-symbolic', icon_size: 16})});
            power.connect('clicked', () => this._powerMenu());
            top.add(power, {x_fill: false, y_fill: false, y_align: St.Align.MIDDLE});
            this._power = power;
        }
        this.panel.add(top, {x_fill: true});
        this.panel.add(new St.Widget({style_class: 'caramos-ln-line caramos-ln-top-line'}), {x_fill: true});

        const scroll = new St.ScrollView({style_class: 'caramos-ln-scroll vfade', x_fill: true, y_fill: true});
        scroll.set_clip_to_allocation(true);   // a row scrolled away takes no press below the frame
        scroll.set_policy(St.PolicyType.NEVER, St.PolicyType.AUTOMATIC);
        this.body = new St.BoxLayout({style_class: 'caramos-ln-body', vertical: true});
        scroll.add_actor(this.body);
        this.scroll = scroll;
        this.side = null;
        if (this.o.groups === 'sidebar') {
            // "Cột nhóm bên trái": the groups in a column, the chosen one's apps beside it.
            const mid = new St.BoxLayout({style_class: 'caramos-ln-mid'});
            const sideScroll = new St.ScrollView({style_class: 'caramos-ln-side-scroll vfade', width: px(SIDE)});
            sideScroll.set_clip_to_allocation(true);   // a row scrolled away takes no press below the frame
            sideScroll.set_policy(St.PolicyType.NEVER, St.PolicyType.AUTOMATIC);
            sideScroll.overlay_scrollbars = true;  // the names get the column's whole width
            this.side = new St.BoxLayout({style_class: 'caramos-ln-sidebar', vertical: true});
            sideScroll.add_actor(this.side);
            mid.add(sideScroll, {y_fill: true});
            mid.add(scroll, {expand: true, x_fill: true, y_fill: true});
            this.panel.add(mid, {expand: true, x_fill: true, y_fill: true});
        } else {
            this.panel.add(scroll, {expand: true, x_fill: true, y_fill: true});
        }

        this.search.clutter_text.connect('text-changed', () => this._queueSearch());
        this.search.clutter_text.connect('key-press-event', (a, e) => this._onKey(e));
        this.search.clutter_text.connect('key-release-event', (a, e) => this._onKeyRelease(e));
        this.actor.connect('key-press-event', (a, e) => this._onKey(e));
        // Super closes it on release: closing on press would hand the release to Cinnamon, which opens it again.
        this.actor.connect('key-release-event', (a, e) => this._onKeyRelease(e));

        this.actor.hide();
        Main.uiGroup.add_child(this.actor);
        // The cells once the panel is styled: its frame (1 px, 2 px "Vuông") and the theme's scroll bar (21 px with
        // the CaramOS windows) take room from them. Guessed (1 px, 12 px), the grid asked 13 px more than the square
        // frame holds and the line under the search box ran past its right side (owner 20/12, Hyprland).
        const node = this.panel.get_theme_node();
        const frame = node.get_border_width(St.Side.LEFT) + node.get_border_width(St.Side.RIGHT);
        const [, bar] = this.scroll.vscroll.get_preferred_width(-1);
        this._cells(Math.round(px(WIDTH) * scale), frame, Math.ceil(bar));
    }

    // Columns, cells and icons for a bubble this wide ("Cỡ bảng", not cut down to a small screen: it scrolls), as
    // xfce4-caramos-plugin's ln_layout_compute(): "Số cột", "Cỡ biểu tượng", and the groups' column.
    // The home view sets the bubble's height (owner 19/12: 220 px of nothing under the groups at Full HD): its natural
    // height, at most "Cỡ bảng" and the screen, at least MIN_HEIGHT. A search, a folder or another group of the column
    // keeps it and scrolls. Kept tall while rows wait to be built (they are longer than it). The bubble stays on the side it opens from: its bottom over a shelf below, its middle in the middle.
    // least: not shorter than this, for a menu that is open (its tiles would run away from under the pointer).
    _fitHeight(least = 0) {
        if (!this.panel || !this._maxHeight) return;
        const shade = px(SHADE);
        let height = this._maxHeight;
        if (!(this._rest || this._restId)) {
            this.panel.height = -1;
            // A widget made just now has no margins, padding or spacing until its style is read (a line's 16 px, the
            // body's 4): read them all first, or the bubble came out that much short, with a scroll bar. The tiles have
            // a height of their own.
            const styled = actor => {
                if (actor.ensure_style) actor.ensure_style();
                if (!(actor instanceof St.Button)) actor.get_children().forEach(styled);
            };
            styled(this.bubble);
            const [, natural] = this.panel.get_preferred_height(this._width);
            height = Math.min(this._maxHeight, Math.max(Math.ceil(natural), px(MIN_HEIGHT), least));
        }
        this.panel.height = height;
        this._shade.height = height + 2 * shade;
        this._glass.height = height;
        this.bubble.height = height + 2 * shade;
        const p = this._place;
        let y = p.y;
        if (this.o.place === 'center') y = Math.round(p.middle - height / 2);
        else if (!this._atTop()) y = p.bottom - height;
        this.bubble.set_position(p.x - shade, y - shade);
        // At each opening: the wallpaper may have changed while it was closed.
        const style = this._glassStyle(p.x, y);
        if (this._glass.style !== style) this._glass.style = style;
    }

    // The blurred wallpaper's piece under the bubble standing at x, y: the picture over the monitor as "Phóng to"
    // lays the wallpaper (the looks' way), moved by the bubble's place on the monitor. null: the glass stays solid.
    _glassStyle(x, y) {
        const pic = glassPicture();
        if (!pic) return null;
        const mon = this.mon;
        const scale = Math.max(mon.width / pic.width, mon.height / pic.height);
        const w = Math.ceil(pic.width * scale), h = Math.ceil(pic.height * scale);
        const left = Math.round((mon.width - w) / 2) - (x - mon.x), top = Math.round((mon.height - h) / 2) - (y - mon.y);
        const u = px(1);   // a style's lengths: St scales them
        return `background-image: url("${pic.uri}"); background-size: ${w / u}px ${h / u}px; ` +
            `background-position: ${left / u}px ${top / u}px;`;
    }

    _cells(width, frame, bar) {
        const content = width - (this.o.groups === 'sidebar' ? px(SIDE) : 0);
        this._content = content - frame - 2 * px(PAD) - bar;
        this._measure();
    }

    // The look's icons made bigger or smaller by the account (iconsize.js); a grid's columns follow.
    _measure() {
        const o = this.o;
        this._usual = o['icon-size'] !== null ? o['icon-size'] : this.list ? 24 : 48;
        this.icon = this._zoom.size(this._usual, this.list ? LIST : GRID);
        this.cols = this.list ? o.columns
            : cells(this._content, o.columns, px(this._usual), px(this.icon), px(44), px(88));
        this.cellW = Math.floor(this._content / this.cols);
        // A tile: the icon, then two lines of name (112 px for 48 px icons); a line of a list: one line of name.
        this.cellH = px(this.list ? Math.max(this.icon, 20) + 12 : this.icon + 64);
        // A folder's plate is as big as an icon: its inset, gaps and corners scale with it, and its four icons fit.
        const k = this.icon / 48;
        this.plate = {pad: Math.round(3 * k), gap: Math.max(Math.round(2 * k), 1), radius: Math.round(16 * k)};
        this.folderIcon = Math.max(Math.min(Math.round(20 * k),
                                            Math.floor((this.icon - 2 * this.plate.pad - this.plate.gap) / 2)), 4);
    }

    // The tiles at the size chosen now, as they are: nothing is built again.
    _resize() {
        if (!this.actor || !this.body) return;
        this._closePinMenu();
        const cols = this.cols, cellW = this.cellW, height = this.panel.height;
        this._measure();
        keepPlace(this.scroll, () => {
            for (const tile of this.rows) {
                tile.set_size(this.cellW, this.cellH);
                if (tile._icon) resize(tile._icon, this.icon);
                if (tile._plate) this._drawPlate(tile);
                if (tile._name && this.cellW !== cellW) {
                    loosen(tile._name.lines);
                    this._fit.push(tile._name);
                }
            }
            if (this.cols !== cols) this._runs.forEach(run => this._deal(run));
            this._fitLabels();
            if (this.isOpen && this.view === 'home') this._fitHeight(height);
        });
        if (this._picked && this.selected >= 0) this._select(this.selected);
    }

    open() {
        if (this.isOpen || !this._ready()) return;
        this._open = true;
        this._pressed = false;
        this._rising = this._animate();
        // The button answers the click at once (the shelf's ring), as the classic menu's does.
        if (this.applet.actor) this.applet.actor.add_style_pseudo_class('checked');
        if (this.view !== 'home') this._home();
        else this._freshen();
        this._fitHeight();
        // The rows under the first ones stay hidden until it has risen: laying them all out held the first frame.
        this._fold(true);
        this.actor.show();
        // The search box's focus before the first frame, so the grab after it changes nothing on screen.
        const before = global.stage.get_key_focus();
        this._before = before && !this.actor.contains(before) ? before : null;
        global.stage.set_key_focus(this.search);

        this.bubble.remove_all_transitions();
        this.bubble.opacity = 255;
        this.bubble.translation_y = 0;
        const risen = () => {
            this._rising = false;
            if (!this.isOpen) return;
            this._fold(false);
            this._startRest();
        };
        if (this._animate()) {
            // Half seen from the first frame: a rise from nothing showed nothing for a frame more. The fade draws the
            // bubble once into a picture that the next frames move (a slide alone drew it all again at every frame).
            this.bubble.opacity = 96;
            this.bubble.translation_y = this._atTop() ? -16 : 16;
            this.bubble.ease({opacity: 255, translation_y: 0, duration: 200, mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
                              onComplete: risen});
        }
        // The grab takes 40-100 ms without a graphics driver: after the first frame.
        this._paintId = global.stage.connect('after-paint', () => {
            global.stage.disconnect(this._paintId);
            this._paintId = 0;
            this._grab();
            if (!this._animate()) risen();
        });
        this.actor.queue_redraw();
    }

    // The modal actor is the text that has the focus already: pushModal gives it the focus, which is then no change.
    _grab() {
        if (!this.isOpen || this._modal) return;
        this._modalActor = global.stage.get_key_focus() || this.search.clutter_text;
        if (!Main.pushModal(this._modalActor)) {
            this._open = false;
            this.actor.hide();
            this._unfocus();
            return;
        }
        this._modal = true;
        this._connectPreedit();
        this._capturedId = global.stage.connect('captured-event', (a, e) => this._onCaptured(e));
    }

    // The focus back where it was before the launcher opened.
    _unfocus() {
        const focus = global.stage.get_key_focus();
        if (focus && this.actor.contains(focus)) global.stage.set_key_focus(this._before);
        this._before = null;
    }

    // A full click outside the bubble closes it: the release of the click that opened it comes here too.
    _onCaptured(event) {
        const type = event.type();
        const press = type === Clutter.EventType.BUTTON_PRESS || type === Clutter.EventType.TOUCH_BEGIN;
        const release = type === Clutter.EventType.BUTTON_RELEASE || type === Clutter.EventType.TOUCH_END;
        if (!press && !release && type !== Clutter.EventType.SCROLL) return Clutter.EVENT_PROPAGATE;
        const source = event.get_source();
        if (this._menu) {   // the small menu: a press anywhere else only closes it
            if (source && (source === this._menu || this._menu.contains(source))) return Clutter.EVENT_PROPAGATE;
            if (!release) {
                this._closePinMenu();
                return Clutter.EVENT_STOP;
            }
        }
        if (source && this.panel.contains(source)) {
            return type === Clutter.EventType.SCROLL && this._zoom.onScroll(event) ? Clutter.EVENT_STOP
                : Clutter.EVENT_PROPAGATE;
        }
        if (press) this._pressed = true;
        else if (release && this._pressed) {
            this._pressed = false;
            this.close();
        }
        return Clutter.EVENT_STOP;
    }

    // The grids after the first while it opens (true), all of them once it has risen (false).
    _fold(folded) {
        if (!this.body) return;
        const grids = this.body.get_children().filter(c => c !== this.top);
        if (this.list && this.o.groups !== 'flat' && !this.side && this.view === 'home') return;  // titles and lines
        grids.slice(1).forEach(c => (folded ? c.hide() : c.show()));
    }

    close() {
        if (!this.isOpen) return;
        this._zoom.rest();
        this._closePinMenu();
        if (this._restId) {
            GLib.source_remove(this._restId);
            this._restId = 0;
        }
        this._rising = false;
        this._open = false;
        if (this._files) this._files.stop();
        if (this.applet.actor) this.applet.actor.remove_style_pseudo_class('checked');
        const actor = this.actor;
        if (this._paintId) {
            global.stage.disconnect(this._paintId);
            this._paintId = 0;
        }
        if (this._capturedId) {
            global.stage.disconnect(this._capturedId);
            this._capturedId = 0;
        }
        if (this._modal) Main.popModal(this._modalActor);
        this._modal = false;
        this._modalActor = null;
        this._unfocus();
        this._disconnectPreedit();
        if (this._searchId) {
            GLib.source_remove(this._searchId);
            this._searchId = 0;
        }
        // Hidden, it finishes the list and goes back to it from a search, so the next opening shows it at once.
        const after = () => {
            if (this.isOpen || this.actor !== actor) return;
            actor.hide();
            if (this.search.get_text()) this.search.set_text('');
            if (this.view !== 'home') this._home();
            this._startRest();
        };
        if (this._animate()) {
            this.bubble.ease({opacity: 0, translation_y: this._atTop() ? -16 : 16, duration: 120,
                              mode: Clutter.AnimationMode.EASE_IN_QUAD, onComplete: after});
        } else {
            after();
        }
    }

    // ----- Views -----

    _clear() {
        if (this._restId) {
            GLib.source_remove(this._restId);
            this._restId = 0;
        }
        this._rest = null;
        this._closePinMenu();
        this.body.destroy_all_children();
        this.rows = [];
        this._runs = [];
        this._fit = [];
        this.selected = -1;
        const bar = this.scroll.get_vscroll_bar();
        const adj = bar && bar.get_adjustment();
        if (adj) adj.value = 0;
    }

    _home() {
        this.view = 'home';
        if (this.side) {
            this._sidebar();
            return;
        }
        this._clear();
        this.top = new St.BoxLayout({vertical: true});
        this.body.add(this.top, {x_fill: true});
        this._nRecent = 0;
        this._fillRecent(this._recent());
        if (this.o.groups === 'flat') {
            // "Bỏ nhóm": every app by name, no folders.
            this._gridSoon(this.pool.filter(e => !e.settings).map(e => e.app));
        } else if (this.list) {
            // A list keeps the groups too: each a title, its apps under it.
            this._titledSoon(this.groups || []);
        } else {
            // The classic menu's groups as folders, CaramOS's first, a group of one app too (owner, 15/12: everything
            // in groups; only "Mở gần đây" holds apps at the top).
            this._gridSoon(this.groups || []);
        }
    }

    // "Đã ghim": pins of LN_OPTIONS (engine.LAUNCHER_PINS), comma separated, each one id or alternatives split by
    // "|", the first one the computer has; the others are left out.
    // The account's own list (PINS) once it has pinned or unpinned an app.
    _pinned() {
        if (!this.o.pins) return [];
        const sys = Cinnamon.AppSystem.get_default();
        const own = this._ownPins();
        if (own) return own.map(id => sys.lookup_app(id)).filter(app => app);
        const apps = String(this.o.pins).split(',')
            .map(entry => entry.split('|').map(id => (id ? sys.lookup_app(id) : null)).find(app => app && shown(app)))
            .filter(app => app);
        return this.side ? apps : apps.slice(0, PINNED_ROWS * this.o.columns);
    }

    _ownPins() {
        try {
            const [ok, bytes] = GLib.file_get_contents(PINS);
            return ok ? parsePins(imports.byteArray.toString(bytes)) : null;
        } catch (e) {
            return null;
        }
    }

    _togglePin(id) {
        const ids = togglePin(this._ownPins() || this._pinned().map(app => app.get_id()), id);
        try {
            GLib.mkdir_with_parents(GLib.path_get_dirname(PINS), 0o755);
            GLib.file_set_contents(PINS, ids.map(one => `${one}\n`).join(''));
        } catch (e) {
            global.logError(`caramos launcher: ${e}`);
            Main.notify(tr('Chưa đưa được biểu tượng ra màn hình nền', 'The icon could not be put on the desktop'));
            return;
        }
        if (this.view !== 'home') return;   // going home builds it again
        if (this.side) this._sidebar();
        else this._fillRecent(this._recent());
    }

    // A right click on an app (or the Menu key): "Bỏ ghim" or "Ghim lên đầu menu", "Đưa ra màn hình nền", "Gỡ cài đặt".
    _pinMenu(app, x, y) {
        this._openMenu(this._appItems(app), x, y);
    }

    // Its entries, only those that work for this app: [{label, run}].
    _appItems(app) {
        const id = app.get_id && app.get_id();
        if (!id || !Cinnamon.AppSystem.get_default().lookup_app(id)) return [];
        const items = [];
        if (this.o.pins) {
            const pinned = this._pinned().some(one => one.get_id() === id);
            items.push({label: pinned ? tr('Bỏ ghim', 'Unpin') : tr('Ghim lên đầu menu', 'Pin to the top'),
                        run: () => this._togglePin(id)});
        }
        const info = app.get_app_info && app.get_app_info(), path = info && info.get_filename();
        if (!path) return items;
        const icon = this._desktopIcon(path);
        if (icon) items.push({label: tr('Đưa ra màn hình nền', 'Add to the desktop'), run: () => this._toDesktop(path, icon)});
        if (GLib.find_program_in_path(REMOVE)) {
            items.push({label: tr('Gỡ cài đặt', 'Uninstall'), run: () => {
                this.close();
                Util.spawn([REMOVE, path]);
            }});
        }
        return items;
    }

    // Where the app's icon goes on the desktop; null when it is there already or the account has no desktop folder (GLib
    // gives the home folder then).
    _desktopIcon(path) {
        const folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP);
        if (!folder || folder === GLib.get_home_dir()) return null;
        const file = Gio.File.new_for_path(GLib.build_filenamev([folder, GLib.path_get_basename(path)]));
        return file.query_exists(null) ? null : file;
    }

    // Nemo runs a launcher on the desktop without asking only when it is executable.
    _toDesktop(path, icon) {
        try {
            Gio.File.new_for_path(path).copy(icon, Gio.FileCopyFlags.NONE, null, null);
            icon.set_attribute_uint32('unix::mode', 0o755, Gio.FileQueryInfoFlags.NONE, null);
        } catch (e) {
            global.logError(`caramos launcher: ${e}`);
        }
    }

    // The power button's entries. Cinnamon's own dialog asks before the session ends, as from the Control Center.
    _powerItems() {
        const run = (...argv) => () => {
            this.close();
            Util.spawn(argv);
        };
        return [{icon: SLEEP_ICON, label: tr('Ngủ', 'Sleep'), run: run('systemctl', 'suspend')},
                {icon: 'system-reboot-symbolic', label: tr('Khởi động lại', 'Restart'),
                 run: run('cinnamon-session-quit', '--reboot')},
                {icon: 'system-shutdown-symbolic', label: tr('Tắt máy', 'Shut down'),
                 run: run('cinnamon-session-quit', '--power-off')},
                {icon: 'system-log-out-symbolic', label: tr('Đăng xuất', 'Log out'),
                 run: run('cinnamon-session-quit', '--logout')}];
    }

    // Under the button, its right side on the button's.
    _powerMenu() {
        const [x, y] = this._power.get_transformed_position(), [w, h] = this._power.get_transformed_size();
        this._openMenu(this._powerItems(), x + w, y + h + px(4), true);
    }

    // The small menu inside the bubble: items [{icon, label, run}] with its top left corner at x, y (right: top right).
    _openMenu(items, x, y, right = false) {
        this._closePinMenu();
        if (!items.length) return;
        const menu = new St.BoxLayout({style_class: 'caramos-ln-menu', vertical: true, reactive: true});
        for (const {icon, label, run} of items) {
            const row = new St.BoxLayout({style_class: 'caramos-ln-menu-row'});
            if (icon) {
                row.add(new St.Icon(icon.startsWith('/')
                    ? {gicon: new Gio.FileIcon({file: Gio.File.new_for_path(icon)}), icon_size: 16}
                    : {icon_name: icon, icon_size: 16}), {y_fill: false, y_align: St.Align.MIDDLE});
            }
            row.add(new St.Label({text: label}), {y_fill: false, y_align: St.Align.MIDDLE});
            const button = new St.Button({style_class: 'caramos-ln-menu-item', reactive: true, track_hover: true,
                                          x_fill: true, x_align: St.Align.START, accessible_name: label, child: row});
            button.connect('clicked', () => {
                this._closePinMenu();
                run();
            });
            menu.add(button, {x_fill: true});
        }
        this.bubble.add_child(menu);
        this._menu = menu;
        const [left, top] = this.bubble.get_transformed_position(), edge = px(SHADE) + px(GAP);
        const [, width] = menu.get_preferred_width(-1), [, height] = menu.get_preferred_height(-1);
        const within = (at, size, all) => Math.round(Math.max(edge, Math.min(at, all - edge - size)));
        menu.set_position(within(x - left - (right ? width : 0), width, this.bubble.width),
                          within(y - top, height, this.bubble.height));
    }

    _closePinMenu() {
        if (this._menu) this._menu.destroy();
        this._menu = null;
    }

    _onRightClick(app, event) {
        if (event.get_button() !== 3) return Clutter.EVENT_PROPAGATE;
        this._pinMenu(app, ...event.get_coords());
        return Clutter.EVENT_STOP;
    }

    // "Cột nhóm bên trái": "Đã ghim", "Mở gần đây" and the groups in the column, the chosen one's apps beside it.
    _sidebar() {
        const recent = this._recent(), pinned = this._pinned();
        this._recentKey = recent.map(a => a.get_id()).join(' ');
        const entries = (pinned.length ? [{name: tr('Đã ghim', 'Pinned'), apps: pinned}] : [])
            .concat(recent.length ? [{name: tr('Mở gần đây', 'Recently opened'), apps: recent, recent: true}] : [])
            .concat(this.groups || []);
        this.side.destroy_all_children();
        this._sideButtons = entries.map((entry, i) => {
            const button = new St.Button({style_class: 'caramos-ln-group', reactive: true, track_hover: true,
                                          x_fill: true, label: entry.name});
            button.connect('clicked', () => this._showGroup(i));
            this.side.add(button, {x_fill: true});
            return button;
        });
        this._entries = entries;
        this._showGroup(0);
    }

    _showGroup(i) {
        const entry = this._entries && this._entries[i];
        if (this._files) this._files.stop();    // opened during a search: its files stay out of the group
        if (this.view === 'search') this.view = 'group';
        this._chosen = i;
        (this._sideButtons || []).forEach((b, n) => (n === i ? b.add_style_pseudo_class('checked')
            : b.remove_style_pseudo_class('checked')));
        this._clear();
        this.top = null;
        if (entry) this._gridSoon(entry.apps);
    }

    // The groups as titles with their apps under them (a list), the first rows now and the rest when idle.
    _titledSoon(groups) {
        const body = this.body;
        let g = 0;
        const add = () => {
            const group = groups[g++];
            this.body.add(new St.Label({style_class: 'caramos-ln-title', text: group.name}),
                          {x_fill: false, x_align: St.Align.START});
            this._grid(group.apps);
            this._fitLabels();
        };
        while (g < groups.length && g < 2) add();
        if (g >= groups.length) return;
        this._rest = () => {
            if (this.body !== body) {
                this._restId = 0;
                return GLib.SOURCE_REMOVE;
            }
            add();
            if (g < groups.length) return GLib.SOURCE_CONTINUE;
            this._restId = 0;
            return GLib.SOURCE_REMOVE;
        };
        if (!this._rising) this._startRest();
    }

    // A folder opened in the launcher: its name with a way back, and its apps (built when it opens).
    _folder(group) {
        this.view = 'folder';
        this._clear();
        const head = new St.BoxLayout({style_class: 'caramos-ln-head'});
        const back = new St.Button({style_class: 'caramos-ln-back', reactive: true, track_hover: true,
                                    accessible_name: tr('Quay lại', 'Back'),
                                    child: new St.Icon({icon_name: 'go-previous-symbolic', icon_size: 16})});
        back.connect('clicked', () => this._home());
        head.add(back, {y_fill: false, y_align: St.Align.MIDDLE});
        head.add(new St.Label({style_class: 'caramos-ln-title caramos-ln-folder-title', text: group.name}),
                 {y_fill: false, y_align: St.Align.MIDDLE});
        this.body.add(head, {x_fill: true});
        this.top = head;
        this._gridSoon(group.apps);
    }

    // "Đã ghim" (two rows) and "Mở gần đây", over the groups: their tiles are the first of this.rows.
    _fillRecent(recent) {
        this._recentKey = recent.map(a => a.get_id()).join(' ');
        this.top.destroy_all_children();
        this._runs = this._runs.filter(run => run.parent !== this.top);
        const rest = this.rows.slice(this._nRecent);
        this.rows = [];
        const pinned = this._pinned();
        if (pinned.length) {
            this.top.add(new St.Label({style_class: 'caramos-ln-title', text: tr('Đã ghim', 'Pinned')}),
                         {x_fill: false, x_align: St.Align.START});
            this._grid(pinned, this.top);
            this.top.add(new St.Widget({style_class: 'caramos-ln-line'}), {x_fill: true});
            this._fitLabels();
        }
        if (recent.length) {
            this.top.add(new St.Label({style_class: 'caramos-ln-title', text: tr('Mở gần đây', 'Recently opened')}),
                         {x_fill: false, x_align: St.Align.START});
            this._grid(recent, this.top);
            this.top.add(new St.Widget({style_class: 'caramos-ln-line'}), {x_fill: true});
            this._fitLabels();
        }
        this._nRecent = this.rows.length;
        this.rows = this.rows.concat(rest);
    }

    // An opening of the kept list: at the top, nothing chosen, "Mở gần đây" as it is now.
    _freshen() {
        this._select(-1);
        const recent = this._recent();
        if (recent.map(a => a.get_id()).join(' ') !== this._recentKey) {
            if (this.side) this._sidebar();
            else this._fillRecent(recent);
        } else if (this.side && this._chosen !== 0) {
            this._showGroup(0);     // each opening starts at the head of the column
        }
        const bar = this.scroll.get_vscroll_bar();
        const adj = bar && bar.get_adjustment();
        if (adj) adj.value = 0;
    }

    // The first rows now, the rest when Cinnamon is idle (FIRST, CHUNK).
    _gridSoon(apps) {
        let at = FIRST * this.cols;
        const run = this._grid(apps.slice(0, at), this.body, FIRST);
        this._fitLabels();
        if (at >= apps.length) return;
        const body = this.body;
        const more = () => {
            if (this.body !== body) {
                this._restId = 0;
                return GLib.SOURCE_REMOVE;
            }
            const from = run.tiles.length, to = at + CHUNK * this.cols;
            apps.slice(at, to).forEach(app => run.tiles.push(this._make(app)));
            this._deal(run, from);
            this._fitLabels();
            at = to;
            if (at < apps.length) return GLib.SOURCE_CONTINUE;
            this._restId = 0;
            return GLib.SOURCE_REMOVE;
        };
        this._rest = more;
        if (!this._rising) this._startRest();
    }

    // The rows _gridSoon keeps for later, once the launcher has risen.
    _startRest() {
        if (!this._rest || this._restId) return;
        this._restRun = this._rest;
        this._restId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, this._rest);
        this._rest = null;
    }

    // All of them now, so that what is added next lies under them.
    _restNow() {
        const rest = this._restId ? this._restRun : this._rest;
        if (this._restId) GLib.source_remove(this._restId);
        this._restId = 0;
        this._rest = null;
        if (rest) while (rest() === GLib.SOURCE_CONTINUE);
    }

    // The apps found the way CaramOS's classic Start Menu finds them (caramosSearch.js: words from their start,
    // Vietnamese without its marks, the name first), then up to three apps to get from the App Center, under their
    // own title ("any desk", "zalo", "photoshop"). A weak match among the apps gives way to a strong suggestion.
    // typed: with its marks, which tell what Telex made of a word that is not Vietnamese ("tẻm": term).
    _results(q, typed = q) {
        this.view = 'search';
        (this._sideButtons || []).forEach(b => b.remove_style_pseudo_class('checked'));  // no group while searching
        this._clear();
        const entries = this.pool.map(e => caramosSearch.entryFor(e.app));  // each kept on its app
        let found = caramosSearch.rank(typed, entries).map(({entry, score}) => ({app: entry.app, score}));
        const more = caramosSearch.appCenterApps(typed, this.pool.map(e => e.name));
        if (more.some(app => app.score >= caramosSearch.STRONG_SUGGESTION))
            found = found.filter(e => e.score >= caramosSearch.WEAK_APP);
        // The files of the home folder, once typing pauses (homesearch.js): drawn again when they come.
        if (!this._files) this._files = new homesearch.HomeSearch(() => {
            if (this.isOpen && this.view === 'search') this._drawFiles();
        });
        this._files.search(q);
        this._none = null;
        if (more.length) {  // a short list: all at once, so the title stays under the apps
            if (found.length) this._grid(found.map(e => e.app));
            this.body.add(new St.Label({style_class: 'caramos-ln-title', text: caramosSearch.appCenterTitle(more)}),
                          {x_fill: true});
            this._grid(more);
            this._fitLabels();
        } else if (found.length) {
            this._gridSoon(found.map(e => e.app));
        } else {
            this._none = new St.Label({style_class: 'caramos-ln-empty', text: tr('Không tìm thấy ứng dụng nào.',
                'No apps found.')});
            this.body.add(this._none, {x_fill: false, x_align: St.Align.MIDDLE});
        }
        this._picked = false;   // the choice moved by the keys since: it follows its file (_drawFiles)
        this._fileParts = [];
        this._drawFiles();
    }

    // The files found so far under "Tệp", after the apps. They alone are drawn again as more come: the apps stay under
    // the pointer, the choice and the scrolling where they were (Xfce: on_files_found, ln-window.c).
    _drawFiles() {
        const files = this._files.found, chosen = this.rows[this.selected];
        const file = chosen && chosen._app && chosen._app.caramosFile, uri = file && this._picked ? chosen._app.uri : null;
        this.rows = this.rows.filter(row => !(row._app && row._app.caramosFile));
        if (file) this.selected = -1;
        this._fileParts.forEach(part => part.destroy());
        this._fileParts = [];
        if (files.length) {
            this._restNow();
            const title = new St.Label({style_class: 'caramos-ln-title', text: tr('Tệp', 'Files')});
            this.body.add(title, {x_fill: true});
            this._fileParts = [title, this._grid(files)];
            this._fitLabels();
        }
        if (this._none) this._none.visible = !files.length;
        const again = uri ? this.rows.findIndex(row => row._app && row._app.uri === uri) : -1;
        if (again >= 0) {  // the file chosen with the keys, wherever it is now
            this.selected = again;
            this.rows[again].add_style_pseudo_class('selected');
        } else if (this.selected < 0 && this.rows.length) {
            this._select(0);
        }
    }

    _make(app) {
        return app.apps ? this._folderTile(app) : this.list ? this._line(app) : this._tile(app);
    }

    // Tiles that follow each other, in rows of this.cols: one grid of them, or, with first, one of that many rows and
    // one for every CHUNK rows after them (_gridSoon).
    _grid(apps, parent = this.body, first = 0) {
        const run = {parent, first, tiles: apps.map(app => this._make(app)), grids: []};
        run.destroy = () => {
            run.grids.forEach(grid => grid.destroy());
            this._runs = this._runs.filter(one => one !== run);
        };
        this._runs.push(run);
        this._deal(run);
        return run;
    }

    // The tiles from the from-th on into their rows; from 0, all of them again: the columns are others now.
    _deal(run, from = 0) {
        const old = from ? [] : run.grids, cols = this.cols, {parent, first, tiles} = run;
        let at = old.length ? parent.get_children().indexOf(old[0]) : -1;
        if (!from) run.grids = [];
        for (let i = from; i < tiles.length; i++) {
            const r = Math.floor(i / cols), n = !first || r < first ? 0 : 1 + Math.floor((r - first) / CHUNK);
            let grid = run.grids[n];
            if (!grid) {
                grid = run.grids[n] = new St.BoxLayout({style_class: 'caramos-ln-grid', vertical: true});
                parent.add(grid, {x_fill: false, x_align: St.Align.START});
                if (at >= 0) parent.set_child_at_index(grid, at++);
            }
            if (i % cols === 0) grid.add(new St.BoxLayout({style_class: 'caramos-ln-row'}));
            const had = tiles[i].get_parent();
            if (had) had.remove_child(tiles[i]);
            grid.get_last_child().add(tiles[i]);
        }
        old.forEach(grid => grid.destroy());
    }

    _tile(app) {
        // The box fills the tile from the top: icons stay on one line whether a name takes one line or two.
        const button = new St.Button({style_class: 'caramos-ln-tile', reactive: true, track_hover: true,
                                      width: this.cellW, height: this.cellH, x_fill: true, y_fill: true});
        const box = new St.BoxLayout({vertical: true, style_class: 'caramos-ln-tile-box'});
        button._icon = app.create_icon_texture(this.icon);
        box.add(button._icon, {x_fill: false, x_align: St.Align.MIDDLE, y_fill: false});
        // A name takes two lines at most: a wrapped label would ellipsize its one line, so two labels.
        const lines = [0, 1].map(() => {
            const label = new St.Label({style_class: 'caramos-ln-label', text: ''});
            label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            box.add(label, {x_fill: false, x_align: St.Align.MIDDLE});
            return label;
        });
        button._name = {lines, text: app.get_name()};
        this._fit.push(button._name);
        button.set_child(box);
        button.connect('clicked', () => this._launch(app));
        button.connect('button-press-event', (b, event) => this._onRightClick(app, event));
        button._app = app;
        button._activate = () => this._launch(app);
        this.rows.push(button);
        return button;
    }

    // A line of a list ("Danh sách"): the icon ("Cỡ biểu tượng", none at 0), then the name on one line.
    _line(app) {
        const button = new St.Button({style_class: 'caramos-ln-tile caramos-ln-item', reactive: true, track_hover: true,
                                      width: this.cellW, height: this.cellH, x_fill: true, y_fill: true});
        const box = new St.BoxLayout({style_class: 'caramos-ln-item-box'});
        if (this.icon) {
            button._icon = app.create_icon_texture(this.icon);
            box.add(button._icon, {y_fill: false, y_align: St.Align.MIDDLE});
        }
        const label = new St.Label({style_class: 'caramos-ln-label', text: app.get_name()});
        label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        box.add(label, {expand: true, x_fill: true, y_fill: false, y_align: St.Align.MIDDLE});
        button.set_child(box);
        button.connect('clicked', () => this._launch(app));
        button.connect('button-press-event', (b, event) => this._onRightClick(app, event));
        button._app = app;
        button._activate = () => this._launch(app);
        this.rows.push(button);
        return button;
    }

    // A folder: the first four icons of its apps on a round plate, two by two, and its name.
    _folderTile(group) {
        const button = new St.Button({style_class: 'caramos-ln-tile caramos-ln-folder-tile', reactive: true,
                                      track_hover: true, width: this.cellW, height: this.cellH, x_fill: true, y_fill: true});
        const box = new St.BoxLayout({vertical: true, style_class: 'caramos-ln-tile-box'});
        const plate = new St.BoxLayout({vertical: true, style_class: 'caramos-ln-folder'});
        for (let r = 0; r < 2; r++) {
            const row = new St.BoxLayout({style_class: 'caramos-ln-folder-row'});
            group.apps.slice(r * 2, r * 2 + 2).forEach(app => row.add(app.create_icon_texture(this.folderIcon)));
            plate.add(row);
        }
        button._plate = plate;
        this._drawPlate(button);
        box.add(plate, {x_fill: false, x_align: St.Align.MIDDLE, y_fill: false});
        const lines = [0, 1].map(() => {
            const label = new St.Label({style_class: 'caramos-ln-label', text: ''});
            label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            box.add(label, {x_fill: false, x_align: St.Align.MIDDLE});
            return label;
        });
        button._name = {lines, text: group.name};
        this._fit.push(button._name);
        button.set_child(box);
        button.connect('clicked', () => this._folder(group));
        button._activate = () => this._folder(group);
        this.rows.push(button);
        return button;
    }

    // The stylesheet's plate is for 48 px icons; another size has its own lengths.
    _drawPlate(tile) {
        const {pad, gap, radius} = this.plate, usual = this.icon === 48;
        tile._plate.set_style(usual ? null : `width: ${this.icon}px; height: ${this.icon}px; padding: ${pad}px; ` +
                              `spacing: ${gap}px; border-radius: ${radius}px;`);
        for (const row of tile._plate.get_children()) {
            row.set_style(usual ? null : `spacing: ${gap}px;`);
            row.get_children().forEach(icon => resize(icon, this.folderIcon));
        }
    }

    // Break a name after the last word that fits the first line, evenly when both lines fit (Vietnamese words are
    // syllables: "Trung tâm / cập nhật"); the rest ellipsized on the second. Measured once the labels have their
    // style, where the theme's font applies (as winstart.js).
    _fitLabels() {
        const max = this.cellW - px(12);
        for (const {lines, text} of this._fit) {
            const [first, second] = lines;
            const key = `${max} ${text}`, known = FITS.get(key);
            if (known) {
                [first.text, second.text] = known;
                if (known[2]) first.set_width(max);
                if (known[3]) second.set_width(max);
                second.visible = second.text !== '';
                continue;
            }
            first.ensure_style();
            const font = first.get_theme_node().get_font();
            const width = t => {
                const layout = first.clutter_text.create_pango_layout(t);
                layout.set_font_description(font);
                return layout.get_pixel_size()[0];
            };
            const words = text.split(' ');
            let cut = words.length;
            if (width(text) > max) {
                let best = Infinity;
                cut = 0;
                for (let i = 1; i < words.length; i++) {
                    const a = width(words.slice(0, i).join(' ')), b = width(words.slice(i).join(' '));
                    if (a <= max && b <= max && Math.max(a, b) < best) {
                        best = Math.max(a, b);
                        cut = i;
                    }
                }
                if (!cut) {
                    for (let i = 1; i < words.length && width(words.slice(0, i).join(' ')) <= max; i++) cut = i;
                }
            }
            if (cut === 0) cut = 1;
            first.text = words.slice(0, cut).join(' ');
            second.text = words.slice(cut).join(' ');
            const wide = lines.map(label => width(label.text) > max);
            lines.forEach((label, i) => wide[i] && label.set_width(max));
            FITS.set(key, [first.text, second.text, ...wide]);
            second.visible = second.text !== '';
        }
        this._fit = [];
    }

    _launch(app) {
        this.close();
        app.activate();
    }

    // ----- Search (with Vietnamese typing) -----

    // Lotus holds the word being typed as preedit: drawn in the box but not its text until a space or Enter, so
    // text-changed alone would search nothing while a word is typed. Its IBus context has the preedit signals.
    _connectPreedit() {
        this._preedit = '';
        const ctx = Main.inputMethod && Main.inputMethod._context;
        if (!ctx) {
            // Cinnamon 6.8 talks to Fcitx itself and has no IBus context: the box says when its preedit changes. The
            // word is read a turn later, because the input method notes it after it has drawn it.
            const text = this.search.clutter_text;
            this._readPreedit = () => text.has_preedit() ? Main.inputMethod._preeditStr || '' : '';
            const read = () => {
                if (this._preeditId) return;
                this._preeditId = GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                    this._preeditId = 0;
                    this._setPreedit(this._readPreedit());
                    return GLib.SOURCE_REMOVE;
                });
            };
            this._imContext = text;
            this._imIds = [text.connect('cursor-changed', read), text.connect('text-changed', read)];
            return;
        }
        this._imContext = ctx;
        this._imIds = [
            ctx.connect('update-preedit-text', (c, text, pos, visible) => this._setPreedit(visible ? text.get_text() : '')),
            ctx.connect('show-preedit-text', () => this._setPreedit(Main.inputMethod._preeditStr || '')),
            ctx.connect('hide-preedit-text', () => this._setPreedit('')),
            ctx.connect('commit-text', () => this._setPreedit('')),
        ];
    }

    _disconnectPreedit() {
        if (this._imContext) this._imIds.forEach(id => this._imContext.disconnect(id));
        if (this._preeditId) GLib.source_remove(this._preeditId);
        this._preeditId = 0;
        this._readPreedit = null;
        this._imContext = null;
        this._imIds = [];
        this._preedit = '';
    }

    _setPreedit(text) {
        if (!this.isOpen || text === this._preedit) return;
        this._notePreedit(text);
        this._queueSearch();
    }

    _notePreedit(text) {
        // What is selected goes with the first letter held, as it does without an input method: Clutter leaves it until
        // the word is handed over, and both were searched for together (Ctrl+A, then another word).
        const box = this.search.clutter_text;
        if (text && !this._preedit && box.get_selection()) box.delete_selection();
        this._preedit = text;
        this.search.hint_text = text ? '' : HINT;
    }

    // What was typed last, searched now: a word Lotus has just put in the box must not count as preedit as well.
    _searchNow() {
        if (this._searchId) GLib.source_remove(this._searchId);
        this._searchId = 0;
        if (!this.isOpen) return;
        if (this._readPreedit) this._notePreedit(this._readPreedit());
        this._onSearch();
    }

    _queueSearch() {
        if (this._searchId) return;
        this._searchId = GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
            this._searchId = 0;
            this._searchNow();
            return GLib.SOURCE_REMOVE;
        });
    }

    _onSearch() {
        const typed = (this.search.get_text() + (this._preedit || '')).trim();
        const q = fold(typed);
        if (q) this._results(q, typed);
        else if (this.view === 'search') this._home();
    }

    _clearSearch() {
        const im = Main.inputMethod;
        if (this._preedit && im) {
            if (im._context) im._context.reset();
            else if (im._icCall) im._icCall('Reset', null);
            im.set_preedit_text(null, 0);
            im._preeditStr = '';
        }
        this.search.set_text('');
        this._setPreedit('');
    }

    // ----- Keyboard -----

    _select(index) {
        if (this.selected >= 0 && this.rows[this.selected]) this.rows[this.selected].remove_style_pseudo_class('selected');
        this.selected = index;
        const item = this.rows[index];
        if (index < 0 || !item) return;
        item.add_style_pseudo_class('selected');
        const bar = this.scroll && this.scroll.get_vscroll_bar();
        const adj = bar && bar.get_adjustment();
        if (!adj) return;
        // The tile's place in the scrolled box: its row's place plus the grid's.
        const row = item.get_parent(), grid = row && row.get_parent();
        if (!row || !grid) return;
        const y1 = grid.get_allocation_box().y1 + row.get_allocation_box().y1;
        const y2 = y1 + item.get_height();
        if (y1 < adj.value) adj.value = y1;
        else if (y2 > adj.value + adj.page_size) adj.value = y2 - adj.page_size;
    }

    _onKey(event) {
        const sym = event.get_key_symbol();
        const inMenu = this._menu ? appmenu.menuKey(this._menu, sym) : '';
        if (inMenu === 'close') this._closePinMenu();
        if (inMenu || this._zoom.onKey(event)) return Clutter.EVENT_STOP;
        // Enter while Lotus holds a word: the word goes into the box first, and Enter comes before its search.
        if ((sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter) && this._searchId) this._searchNow();
        if (sym === Clutter.KEY_Escape && this._menu) {
            this._closePinMenu();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Menu && this.selected >= 0 && this.rows[this.selected]._app) {
            const tile = this.rows[this.selected], [x, y] = tile.get_transformed_position();
            this._pinMenu(tile._app, x + tile.width / 2, y + tile.height / 2);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Escape) {
            if (this.search.get_text() || this._preedit) this._clearSearch();
            else if (this.view === 'folder') this._home();
            else this.close();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Super_L || sym === Clutter.KEY_Super_R) return Clutter.EVENT_STOP;
        const n = this.rows.length;
        const cols = this.cols;
        const move = {[Clutter.KEY_Right]: 1, [Clutter.KEY_Left]: -1, [Clutter.KEY_Down]: cols, [Clutter.KEY_Up]: -cols}[sym];
        // Left and right move the caret while there is text to search; the grid takes them once a tile is chosen.
        const typing = (sym === Clutter.KEY_Left || sym === Clutter.KEY_Right) && this.selected < 0 &&
            this.search.get_text() !== '';
        if (move !== undefined && n && !typing) {
            // The first key only chooses the first tile; then the keys move through the grid.
            this._select(this.selected < 0 ? 0 : Math.max(0, Math.min(n - 1, this.selected + move)));
            this._picked = true;
            return Clutter.EVENT_STOP;
        }
        const pick = this.selected >= 0 ? this.selected : this.view === 'search' ? 0 : -1;
        if ((sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter) && n && pick >= 0) {
            this.rows[pick]._activate();
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    _onKeyRelease(event) {
        const sym = event.get_key_symbol();
        if (sym === Clutter.KEY_Super_L || sym === Clutter.KEY_Super_R) {
            this.close();
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    destroy() {
        this.close();
        if (this._prepId) {
            GLib.source_remove(this._prepId);
            this._prepId = 0;
        }
        if (this._warmId) {
            GLib.source_remove(this._warmId);
            this._warmId = 0;
        }
        if (this._restId) {
            GLib.source_remove(this._restId);
            this._restId = 0;
        }
        if (this._appsId) Cinnamon.AppSystem.get_default().disconnect(this._appsId);
        this._appsId = 0;
        if (this._styleId) Main.uiGroup.disconnect(this._styleId);
        this._styleId = 0;
        if (this.actor) this.actor.destroy();
        this.actor = null;
        this.body = null;
    }
};
