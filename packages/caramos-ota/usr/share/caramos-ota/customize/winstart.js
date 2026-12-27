// CaramOS looks: a Windows 11 Start menu, opened from the Start button or the Super key when Cinnamenu's
// `caramos-winstart` switch is on. Search across the top; "Đã ghim" (pinned apps, 6 x 3) and "Đề xuất" (recent
// files, 2 x 3) in the middle; the user and the power button along the bottom. "Tất cả" lists every app in the classic
// menu's groups (CaramOS's first), "Thêm" lists more recent files, and typing searches apps, settings and recent files.
//
// Light by design, like launchpad.js: nothing exists while it is closed (built on open, destroyed on close), and the
// only animation is the slide-up on open and the drop on close, which follow Cinnamon's "effects on menus" switch.

const Clutter = imports.gi.Clutter;
const Cinnamon = imports.gi.Cinnamon;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const Gtk = imports.gi.Gtk;
const Pango = imports.gi.Pango;
const St = imports.gi.St;
const Main = imports.ui.main;
const Util = imports.misc.util;
const {menuGroups} = require('./menugroups');
const caramosSearch = require('./caramosSearch');
const appmenu = require('./appmenu');   // a right click on an app
// Files of the home folder for the search, found while typing pauses (owner 20/12: "2026" found no picture).
const homesearch = require('./homesearch');
const {Zoom, cells, keepPlace, resize, loosen, GRID, LIST} = require('./iconsize');   // Ctrl and the mouse wheel

const COLS = 6;
// Rows of pinned apps and recent files under "Đề xuất" (0: no such part): CaramOS Looks' options for this Start
// (Menu Start), written by the engine (apply.WS_OPTIONS) with those not at their default only, read at each opening.
const OPTIONS = GLib.build_filenamev([GLib.get_home_dir(), '.config', 'caramos', 'look', 'winstart.json']);
let ROWS = 3;
let RECS = 6;

function readOptions() {
    let o = {};
    try {
        const [ok, bytes] = GLib.file_get_contents(OPTIONS);
        if (ok) o = JSON.parse(imports.byteArray.toString(bytes)) || {};
    } catch (e) { /* none: the Start as it was */ }
    ROWS = o['pin-rows'] >= 1 && o['pin-rows'] <= 3 ? o['pin-rows'] : 3;
    RECS = [0, 2, 4, 6].includes(o.recommended) ? o.recommended : 6;
}
// Actors take real pixels, while St scales the stylesheet's lengths and the icons' sizes by the desktop's 100 % or
// 200 %: every length given to an actor goes through px(), or the menu is half its size at 200 % (Mkt, 22/12).
const px = n => n * (global.ui_scale || 1);
const WIDTH = 640;
const PAD = 32;                                // content inset from the panel's sides
const CELL_H = 86;                             // a pinned app's, 96 px wide, as in Windows 11
const PIN = 32;                                // its icon, and a line's: the account may want them bigger (iconsize.js)
const ROW = 24;
// Vietnamese as written, English for a session in any other language (as CaramOS Looks's words.py).
const VI = GLib.get_language_names()[0].startsWith('vi');
const tr = (vi, en) => (VI ? vi : en);
const HINT = tr('Tìm ứng dụng, cài đặt và tệp', 'Search for apps, settings and files');
// The theme has no moon for "Ngủ": the look ships one next to its other files.
const SLEEP_ICON = GLib.build_filenamev([GLib.get_home_dir(), '.local/share/caramos/look/ws-sleep-symbolic.svg']);

// What Windows 11 pins out of the box, with the CaramOS app that does the same job; apps that are missing are skipped.
const PINS = [
    'firefox.desktop', 'nemo.desktop', 'caramos-app-center.desktop', 'cinnamon-settings.desktop',
    'xviewer.desktop', 'io.github.celluloid_player.Celluloid.desktop',
    'org.x.editor.desktop', 'org.gnome.Calculator.desktop', 'org.gnome.Calendar.desktop',
    'org.x.clockenstein.Calendar.desktop', 'sticky.desktop',
    'org.gnome.Screenshot.desktop', 'cinnamon-screenshot.desktop', 'org.gnome.Terminal.desktop', 'org.x.velocitty.desktop',
    'caramos-windows-transfer.desktop', 'caramos-update-center.desktop', 'org.x.Warpinator.desktop',
    'simple-scan.desktop', 'xreader.desktop', 'caramos-help.desktop',
];

function fold(s) {
    return (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D')
        .toLowerCase();
}

// System Settings' own panes (display, colour, tablet...): Windows lists these under Settings, not apps.
function isSetting(app) {
    const info = app.get_app_info();
    const cats = (info && info.get_categories && info.get_categories()) || '';
    return (app.get_id() || '').startsWith('cinnamon-settings-') || cats.includes('X-Cinnamon-Settings-Panel');
}

function listed(app) {
    if (app.get_nodisplay() || isSetting(app)) return false;
    // Owner (17/12): the classic menu finds Terminal; this one did not. GNOME Terminal says OnlyShowIn=GNOME;Unity;,
    // so should_show() is false on Cinnamon, but Cinnamon's own menu lists every app without NoDisplay.
    return true;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

// "5 phút trước", "2 giờ trước", "Hôm qua lúc 15:20", "3/12": how Windows 11 dates its recommendations.
function ago(seconds) {
    const now = Date.now() / 1000;
    const d = now - seconds;
    if (d < 60) return tr('Vừa xong', 'Just now');
    if (d < 3600) return tr(`${Math.floor(d / 60)} phút trước`, `${Math.floor(d / 60)} min ago`);
    const then = new Date(seconds * 1000), today = new Date();
    const hours = Math.floor(d / 3600);
    if (then.toDateString() === today.toDateString()) return tr(`${hours} giờ trước`, `${hours} h ago`);
    const yesterday = new Date(today);
    yesterday.setDate(today.getDate() - 1);
    const hm = `${then.getHours()}:${String(then.getMinutes()).padStart(2, '0')}`;
    if (then.toDateString() === yesterday.toDateString()) return tr(`Hôm qua lúc ${hm}`, `Yesterday at ${hm}`);
    const other = then.getFullYear() !== today.getFullYear();
    // English names the month: "3/12" reads as March 12 to an American.
    return tr(`${then.getDate()}/${then.getMonth() + 1}${other ? `/${then.getFullYear()}` : ''}`,
        `${then.getDate()} ${MONTHS[then.getMonth()]}${other ? ` ${then.getFullYear()}` : ''}`);
}

function recentFiles(limit) {
    let items;
    try {
        items = Gtk.RecentManager.get_default().get_items();
    } catch (e) {
        return [];
    }
    return items.filter(i => i.exists())
        .sort((a, b) => b.get_modified() - a.get_modified())
        .slice(0, limit);
}

var WinStart = class WinStart {
    constructor(applet) {
        this.applet = applet;
        this.actor = null;
        this._zoom = new Zoom(() => (this.view === 'home' ? [PIN, GRID] : [ROW, LIST]), () => this._resize());
        this._measure();
    }

    // The icons' sizes now, and the columns of pinned apps that fit with them.
    _measure() {
        this.pinIcon = this._zoom.size(PIN, GRID);
        this.rowIcon = this._zoom.size(ROW, LIST);
        const width = px(WIDTH - 2 * PAD);
        this.cols = cells(width, COLS, px(PIN), px(this.pinIcon), px(44), px(88));
        this.cellW = Math.floor(width / this.cols);
        this.cellH = px(CELL_H + this.pinIcon - PIN);
    }

    // What the view shows at the size chosen now, as it is: nothing is built again.
    _resize() {
        this._closeFlyout();
        const cols = this.cols, cellW = this.cellW;
        this._measure();
        keepPlace(this.scroll, () => {
            if (this.view !== 'home') {
                this.rows.forEach(row => resize(row._icon, this.rowIcon));
                return;
            }
            for (const tile of this.rows) {
                tile.set_size(this.cellW, this.cellH);
                resize(tile._icon, this.pinIcon);
                if (this.cellW !== cellW) {
                    loosen(tile._name.lines);
                    this._fit.push(tile._name);
                }
            }
            if (this.cols !== cols) this._deal();
            this._fitLabels();
            this._fitHeight(this.panel.height);
        });
        if (this._picked && this.selected >= 0) this._select(this.selected);
    }

    // The pinned apps' tiles in rows of this.cols.
    _deal() {
        const old = this.pins.get_children();
        this.rows.forEach((tile, i) => {
            if (i % this.cols === 0) this.pins.add(new St.BoxLayout({}));
            const had = tile.get_parent();
            if (had) had.remove_child(tile);
            this.pins.get_last_child().add(tile);
        });
        old.forEach(row => row.destroy());
    }

    get isOpen() {
        return this.actor !== null;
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

    // The bar on the top edge ("Vị trí" of the solid bar): the menu hangs under it and slides down.
    _atTop() {
        return this.applet._orientation === St.Side.TOP;
    }

    // Every launchable app with its search text; settings panes are searched but not listed under "Tất cả".
    _pool() {
        const pool = [];
        for (const app of Cinnamon.AppSystem.get_default().get_all()) {
            if (app.get_nodisplay()) continue;
            // Every app without NoDisplay, as Cinnamon's own menu (should_show() hides GNOME Terminal).
            const info = app.get_app_info();
            const id = app.get_id() || '';
            const settings = isSetting(app);
            const gen = info && info.get_generic_name ? info.get_generic_name() || '' : '';
            const kw = info && info.get_keywords ? (info.get_keywords() || []).join(' ') : '';
            pool.push({app, name: app.get_name(), settings,   // with the words people type for it, as the launcher
                       hay: fold(`${app.get_name()} ${gen} ${kw} ${id} ${caramosSearch.EXTRA_KEYWORDS[id] || ''}`)});
        }
        pool.sort((a, b) => a.name.localeCompare(b.name, 'vi'));
        return pool;
    }

    open() {
        if (this.isOpen) return;
        readOptions();
        this._zoom.read();
        this._picked = false;
        const mon = Main.layoutManager.primaryMonitor;
        this.mon = mon;
        this.pool = this._pool();
        this._recentFiles = null;  // read at the first search of this opening, not at each key
        if (!this._files) this._files = new homesearch.HomeSearch(() => {
            if (this.isOpen && this.view === 'search') this._drawFiles();
        });
        this.rows = [];
        this.selected = -1;
        this._fit = [];

        // A see-through layer over the whole screen: a click outside the menu closes it, as on Windows.
        this.actor = new St.Widget({style_class: 'caramos-ws-catcher', reactive: true, x: mon.x, y: mon.y,
                                    width: mon.width, height: mon.height});
        const barH = this._panelHeight();
        const height = Math.min(px(720), mon.height - barH - px(24));
        this.panel = new St.BoxLayout({style_class: 'caramos-ws', vertical: true, reactive: true,
                                       width: px(WIDTH), height});
        this.panel.set_position(Math.round((mon.width - px(WIDTH)) / 2),
                                this._atTop() ? barH + px(12) : mon.height - barH - px(12) - height);
        this.actor.add_child(this.panel);

        const top = new St.BoxLayout({style_class: 'caramos-ws-top'});
        this.search = new St.Entry({style_class: 'caramos-ws-search', hint_text: HINT, can_focus: true,
                                    track_hover: true});
        this.search.set_primary_icon(new St.Icon({icon_name: 'edit-find-symbolic', style_class: 'caramos-ws-search-icon'}));
        top.add(this.search, {expand: true, x_fill: true, y_fill: false, y_align: St.Align.MIDDLE});
        this.panel.add(top, {x_fill: true});
        this.body = new St.BoxLayout({style_class: 'caramos-ws-body', vertical: true});
        this.panel.add(this.body, {expand: true, x_fill: true, y_fill: true});
        const foot = this._footer();
        this.panel.add(foot, {x_fill: true});
        // What the body may take: all of the Start but the search above and the foot below.
        this._room = () => [top, foot].reduce((h, a) => h - a.get_preferred_height(px(WIDTH))[1], height);

        this.search.clutter_text.connect('text-changed', () => this._queueSearch());
        this._connectPreedit();
        this.search.clutter_text.connect('key-press-event', (a, e) => this._onKey(e));
        this.search.clutter_text.connect('key-release-event', (a, e) => this._onKeyRelease(e));

        // A flyout (power, account) closes on any click outside it; a click on its own button only closes it. So does
        // any click or turn of the wheel outside an app's menu, which has no button.
        this.actor.connect('captured-event', (a, e) => {
            const type = e.type(), wheel = type === Clutter.EventType.SCROLL;
            if (!this._fly) {
                return wheel && this.panel.contains(e.get_source()) && this._zoom.onScroll(e) ? Clutter.EVENT_STOP
                    : Clutter.EVENT_PROPAGATE;
            }
            if (type !== Clutter.EventType.BUTTON_PRESS && !(wheel && !this._flyAnchor)) return Clutter.EVENT_PROPAGATE;
            const src = e.get_source();
            if (this._fly.contains(src)) return Clutter.EVENT_PROPAGATE;
            if (!this._flyAnchor) {
                this._pressed = false;
                this._closeFlyout();
                return Clutter.EVENT_STOP;
            }
            const onAnchor = this._flyAnchor && this._flyAnchor.contains(src);
            this._closeFlyout();
            return onAnchor ? Clutter.EVENT_STOP : Clutter.EVENT_PROPAGATE;
        });
        // Only a full click outside counts: the release of the click that opened it lands here too.
        this.actor.connect('button-press-event', (a, e) => {
            this._pressed = e.get_source() === this.actor;
            return Clutter.EVENT_STOP;
        });
        this.actor.connect('button-release-event', (a, e) => {
            if (this._pressed && e.get_source() === this.actor) this.close();
            this._pressed = false;
            return Clutter.EVENT_STOP;
        });
        this.actor.connect('key-press-event', (a, e) => this._onKey(e));
        // Super closes it on release: closing on press would hand the release to Cinnamon, which opens it again.
        this.actor.connect('key-release-event', (a, e) => this._onKeyRelease(e));

        Main.uiGroup.add_child(this.actor);
        this._home();
        this._barH = barH;
        this._full = height;
        this._fitHeight();
        if (!Main.pushModal(this.actor)) {
            this.actor.destroy();
            this.actor = null;
            return;
        }
        global.stage.set_key_focus(this.search);

        if (this._animate()) {
            this.panel.opacity = 0;
            this.panel.translation_y = px(this._atTop() ? -48 : 48);
            this.panel.ease({opacity: 255, translation_y: 0, duration: 240, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        }
    }

    // Fewer pinned rows or recent files than Windows' 3 + 3 (the look's options): the Start as tall as its first view
    // needs, not empty below it; "Tất cả" and search scroll in that height. least: not shorter than this, while it is
    // open.
    _fitHeight(least = 0) {
        if (ROWS === 3 && RECS === 6) return;
        const barH = this._barH, full = this._full;
        this.panel.height = -1;
        const [, natural] = this.panel.get_preferred_height(px(WIDTH));
        const height = Math.min(full, Math.max(least, Math.ceil(natural) + px(24)));  // the space under the last row, as above the first
        this.panel.height = height;
        this.panel.y = this._atTop() ? barH + px(12) : this.mon.height - barH - px(12) - height;
    }

    close() {
        if (!this.isOpen) return;
        this._zoom.rest();
        const actor = this.actor;
        this.actor = null;
        Main.popModal(actor);
        this._disconnectPreedit();
        if (this._searchId) {
            GLib.source_remove(this._searchId);
            this._searchId = 0;
        }
        if (this._files) this._files.stop();
        this._fly = null;
        this.rows = [];
        this.scroll = null;
        if (this._animate()) {
            this.panel.ease({opacity: 0, translation_y: this._atTop() ? -32 : 32, duration: 150, mode: Clutter.AnimationMode.EASE_IN_QUAD,
                             onComplete: () => actor.destroy()});
        } else {
            actor.destroy();
        }
    }

    // ----- Views -----

    _clearBody() {
        this._closeFlyout();   // an app's menu does not outlive the app's tile
        this.body.destroy_all_children();
        this.rows = [];
        this.selected = -1;
        this.scroll = null;
        this._fit = [];
    }

    _home() {
        this.view = 'home';
        this._clearBody();
        this._measure();
        this.body.add(this._header(tr('Đã ghim', 'Pinned'), tr('Tất cả', 'All'), () => this._all()), {x_fill: true});
        const sys = Cinnamon.AppSystem.get_default();
        const pins = PINS.map(id => sys.lookup_app(id)).filter(app => app).slice(0, COLS * ROWS);
        // Bigger icons may need more than the Start's height: the pinned apps and the files scroll then.
        const home = this._scrolled('caramos-ws-home');
        this.scroll.overlay_scrollbars = true;
        this.pins = new St.BoxLayout({style_class: 'caramos-ws-grid', vertical: true});
        home.add(this.pins, {x_fill: false, x_align: St.Align.START});
        pins.forEach(app => this._tile(app));
        this._deal();

        if (RECS === 0) {
            this._fitLabels();
            return;
        }
        home.add(this._header(tr('Đề xuất', 'Recommended'), tr('Thêm', 'More'), () => this._more()), {x_fill: true});
        const recent = recentFiles(RECS);
        let rec = null;
        if (recent.length) {
            rec = new St.BoxLayout({style_class: 'caramos-ws-recs', vertical: true});
            for (let r = 0; r * 2 < recent.length; r++) {
                const row = new St.BoxLayout({});
                recent.slice(r * 2, r * 2 + 2).forEach(info => row.add(this._recItem(info, px(WIDTH - 2 * PAD) / 2)));
                rec.add(row);
            }
            home.add(rec, {x_fill: true});
        } else {
            home.add(new St.Label({style_class: 'caramos-ws-empty', text: tr('Tệp bạn mở gần đây sẽ hiện ở đây.',
                'Files you open will show up here.')}),
                          {x_fill: false, x_align: St.Align.START});
        }
        // A low screen: fewer files (2560 x 1440 at 200 % has room for four), and none of this part where not even two
        // fit (1920 x 1080 at 200 %), or the foot with the power button would lie on the taskbar.
        // With the look's own icons, that is: what bigger ones push down is scrolled to.
        const taller = Math.ceil(pins.length / this.cols) * this.cellH - Math.ceil(pins.length / COLS) * px(CELL_H);
        const tooTall = () => this.body.get_preferred_height(px(WIDTH))[1] - taller > this._room();
        while (rec && rec.get_n_children() > 1 && tooTall()) rec.get_last_child().destroy();
        if (tooTall()) {
            home.get_children().slice(1).forEach(child => child.destroy());
        }
        this._fitLabels();
    }

    _all() {
        this.view = 'all';
        this._clearBody();
        this.body.add(this._header(tr('Tất cả', 'All'), tr('Quay lại', 'Back'), () => this._home(), true), {x_fill: true});
        const list = this._list();
        // The classic menu's groups under their names, CaramOS's first.
        for (const group of menuGroups(listed)) {
            list.add(new St.Label({style_class: 'caramos-ws-group', text: group.name}), {x_fill: false, x_align: St.Align.START});
            for (const app of group.apps) {
                list.add(this._appRow(app), {x_fill: true});
            }
        }
    }

    _more() {
        this.view = 'more';
        this._clearBody();
        this.body.add(this._header(tr('Đề xuất', 'Recommended'), tr('Quay lại', 'Back'), () => this._home(), true), {x_fill: true});
        const list = this._list();
        const recent = recentFiles(40);
        if (!recent.length) {
            list.add(new St.Label({style_class: 'caramos-ws-empty', text: tr('Tệp bạn mở gần đây sẽ hiện ở đây.',
                'Files you open will show up here.')}));
        }
        for (const info of recent) {
            list.add(this._row(this._fileIcon(info, this.rowIcon), info.get_display_name(), () => this._openUri(info.get_uri()),
                               ago(info.get_modified())), {x_fill: true});
        }
    }

    // typed: with its marks, which tell what Telex made of a word that is not Vietnamese ("tẻm": term).
    _results(q, typed = q) {
        this.view = 'search';
        this._clearBody();
        const words = q.split(/\s+/);
        const match = hay => words.every(w => hay.includes(w));
        const byName = list => {
            const starts = [], rest = [];
            for (const e of list) (fold(e.name).startsWith(words[0]) ? starts : rest).push(e);
            return starts.concat(rest);
        };
        // Apps as CaramOS's classic Start Menu finds them (caramosSearch.js), then up to three to get from the App
        // Center ("any desk", "zalo"); a strong one drops the apps only matched on a keyword, as in the launcher.
        const appPool = this.pool.filter(e => !e.settings);
        let ranked = caramosSearch.rank(typed, appPool.map(e => caramosSearch.entryFor(e.app)))
            .map(({entry, score}) => ({app: entry.app, name: entry.app.get_name(), score}));
        const more = caramosSearch.appCenterApps(typed, appPool.map(e => e.name));
        if (more.some(a => a.score >= caramosSearch.STRONG_SUGGESTION))
            ranked = ranked.filter(e => e.score >= caramosSearch.WEAK_APP);
        const apps = ranked.slice(0, 10);
        const settings = byName(this.pool.filter(e => e.settings && match(e.hay)))
            .sort((a, b) => caramosSearch.nameMatch(typed, b.name) - caramosSearch.nameMatch(typed, a.name)).slice(0, 6);
        // Files: the recent ones that match at once, then those of the home folder (homesearch.js) when typing pauses.
        if (!this._recentFiles) this._recentFiles = recentFiles(60);
        this._files.search(q);
        this._recentFound = homesearch.recentItems(this._recentFiles, words);
        const list = this._resultList = this._list();
        const app = e => this._appRow(e.app);
        const showSettings = () => this._group(list, tr('Cài đặt', 'Settings'), settings, app);
        const settingsFirst = caramosSearch.settingsFirst(typed, apps, settings);
        if (settingsFirst) showSettings();
        this._group(list, tr('Ứng dụng', 'Apps'), apps, app);
        this._group(list, caramosSearch.appCenterTitle(more), more,
                    a => this._row(a.create_icon_texture(this.rowIcon), a.get_name(), () => this._launchApp(a)));
        if (!settingsFirst) showSettings();
        this._none = null;
        if (!this.rows.length) {
            this._none = new St.Label({style_class: 'caramos-ws-empty', text: tr('Không tìm thấy kết quả nào.', 'No results.')});
            list.add(this._none);
        }
        this._picked = false;   // the choice moved by the keys since: it follows its file (_drawFiles)
        this._fileParts = [];
        this._drawFiles();
    }

    // A title and its rows at the end of the list; returns them.
    _group(list, title, items, make) {
        if (!items.length) return [];
        const label = new St.Label({style_class: 'caramos-ws-group', text: title});
        list.add(label, {x_fill: false, x_align: St.Align.START});
        return [label].concat(items.map(item => {
            const row = make(item);
            list.add(row, {x_fill: true});
            return row;
        }));
    }

    // The files at the end of the list, the recent ones and those found so far. They alone are drawn again as more
    // come: the rows above stay under the pointer, the choice and the scrolling where they were (as launcher.js).
    _drawFiles() {
        const files = homesearch.merge(this._recentFound, this._files.found), chosen = this.rows[this.selected];
        const file = chosen && chosen._uri, uri = this._picked ? file : null;
        this.rows = this.rows.filter(row => !row._uri);
        if (file) this.selected = -1;
        this._fileParts.forEach(part => part.destroy());
        this._fileParts = this._group(this._resultList, tr('Tệp', 'Files'), files, i => {
            const row = this._row(i.create_icon_texture(this.rowIcon), i.get_name(), () => {
                this.close();
                i.activate();
            }, ago(i.modified));
            row._uri = i.uri;
            return row;
        });
        if (this._none) this._none.visible = !files.length;
        const again = uri ? this.rows.findIndex(row => row._uri === uri) : -1;
        if (again >= 0) {  // the file chosen with the keys, wherever it is now
            this.selected = again;
            this.rows[again].add_style_pseudo_class('selected');
        } else if (this.selected < 0 && this.rows.length) {
            this._select(0);
        }
    }

    // ----- Parts -----

    _header(title, action, callback, back) {
        const row = new St.BoxLayout({style_class: 'caramos-ws-header'});
        row.add(new St.Label({style_class: 'caramos-ws-title', text: title}),
                {expand: true, x_fill: false, x_align: St.Align.START, y_fill: false, y_align: St.Align.MIDDLE});
        const button = new St.Button({style_class: 'caramos-ws-more', reactive: true, track_hover: true});
        const box = new St.BoxLayout({style_class: 'caramos-ws-more-box'});
        const icon = new St.Icon({icon_name: back ? 'go-previous-symbolic' : 'go-next-symbolic', icon_size: 12,
                                  style_class: 'caramos-ws-more-icon'});
        const label = new St.Label({style_class: 'caramos-ws-more-label', text: action});
        if (back) box.add(icon, {y_fill: false, y_align: St.Align.MIDDLE});
        box.add(label, {y_fill: false, y_align: St.Align.MIDDLE});
        if (!back) box.add(icon, {y_fill: false, y_align: St.Align.MIDDLE});
        button.set_child(box);
        button.connect('clicked', callback);
        row.add(button, {x_fill: false, y_fill: false, y_align: St.Align.MIDDLE});
        return row;
    }

    _tile(app) {
        // From the top: in the middle of its cell, a tile with a name of one line had its icon lower than its neighbours.
        const button = new St.Button({style_class: 'caramos-ws-tile', reactive: true, track_hover: true,
                                      y_align: St.Align.START, width: this.cellW, height: this.cellH});
        const box = new St.BoxLayout({vertical: true, style_class: 'caramos-ws-tile-box'});
        button._icon = app.create_icon_texture(this.pinIcon);
        box.add(button._icon, {x_fill: false, x_align: St.Align.MIDDLE, y_fill: false});
        const lines = [0, 1].map(() => {
            const label = new St.Label({style_class: 'caramos-ws-tile-label', text: ''});
            label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            box.add(label, {x_fill: false, x_align: St.Align.MIDDLE});
            return label;
        });
        lines[1].add_style_class_name('caramos-ws-tile-label2');
        button.set_child(box);
        button.connect('clicked', () => this._launchApp(app));
        button._activate = () => this._launchApp(app);
        this._rightClick(button, app);
        this.rows.push(button);
        button._name = {lines, text: app.get_name()};
        this._fit.push(button._name);
        return button;
    }

    // Windows 11 lets a pinned name take two lines: break it after the last word that fits the first line and
    // ellipsize the rest on the second. Measured once the labels are on stage, where the theme's font applies.
    _fitLabels() {
        const max = this.cellW - px(10);
        for (const {lines, text} of this._fit) {
            const [first, second] = lines;
            // Pango measures directly: a label's preferred width stays cached until the next relayout.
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
                // Vietnamese words are syllables, so the most even break keeps compounds together ("Cài đặt /
                // Hệ thống", "Máy tính / bỏ túi"); when no break fits both lines, fill the first and ellipsize.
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
            if (cut === 0) cut = 1;  // one long word: it takes the first line, ellipsized
            first.text = words.slice(0, cut).join(' ');
            second.text = words.slice(cut).join(' ');
            for (const label of lines) {
                if (width(label.text) > max) label.set_width(max);
                label.clutter_text.line_alignment = Pango.Alignment.CENTER;
            }
            second.visible = second.text !== '';
        }
        this._fit = [];
    }

    _recItem(info, width) {
        const button = new St.Button({style_class: 'caramos-ws-rec', reactive: true, track_hover: true, width,
                                      x_fill: true, x_align: St.Align.START});
        const box = new St.BoxLayout({style_class: 'caramos-ws-rec-box'});
        box.add(this._fileIcon(info, 32), {y_fill: false, y_align: St.Align.MIDDLE});
        const text = new St.BoxLayout({vertical: true});
        const name = new St.Label({style_class: 'caramos-ws-rec-name', text: info.get_display_name()});
        name.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        text.add(name, {x_fill: true});
        text.add(new St.Label({style_class: 'caramos-ws-rec-time', text: ago(info.get_modified())}), {x_fill: true});
        box.add(text, {expand: true, x_fill: true, y_fill: false, y_align: St.Align.MIDDLE});
        button.set_child(box);
        button.connect('clicked', () => this._openUri(info.get_uri()));
        return button;
    }

    _fileIcon(info, size) {
        const gicon = info.get_gicon();
        return gicon ? new St.Icon({gicon, icon_size: size}) : new St.Icon({icon_name: 'text-x-generic', icon_size: size});
    }

    _list() {
        return this._scrolled('caramos-ws-list');
    }

    // The rest of the body, which scrolls: -> its box.
    _scrolled(style) {
        const home = style === 'caramos-ws-home';
        const scroll = new St.ScrollView({style_class: home ? 'caramos-ws-home-scroll' : 'caramos-ws-scroll vfade', x_fill: true, y_fill: true});
        scroll.set_clip_to_allocation(true);   // a row scrolled away takes no press below the frame
        scroll.set_policy(St.PolicyType.NEVER, St.PolicyType.AUTOMATIC);
        const box = new St.BoxLayout({style_class: style, vertical: true});
        scroll.add_actor(box);
        this.body.add(scroll, {expand: true, x_fill: true, y_fill: true});
        this.scroll = scroll;
        this._box = box;
        return box;
    }

    _row(icon, text, callback, sub) {
        const button = new St.Button({style_class: 'caramos-ws-row', reactive: true, track_hover: true,
                                      x_fill: true, x_align: St.Align.START});
        const box = new St.BoxLayout({style_class: 'caramos-ws-row-box'});
        box.add(icon, {y_fill: false, y_align: St.Align.MIDDLE});
        const label = new St.Label({style_class: 'caramos-ws-row-label', text});
        label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        box.add(label, {expand: true, x_fill: true, y_fill: false, y_align: St.Align.MIDDLE});
        if (sub) box.add(new St.Label({style_class: 'caramos-ws-row-sub', text: sub}), {y_fill: false, y_align: St.Align.MIDDLE});
        button.set_child(box);
        button.connect('clicked', callback);
        button._activate = callback;
        button._icon = icon;
        this.rows.push(button);
        return button;
    }

    _appRow(app) {
        const button = this._row(app.create_icon_texture(this.rowIcon), app.get_name(), () => this._launchApp(app));
        this._rightClick(button, app);
        return button;
    }

    // A right click on an app's tile or line (or the Menu key, _onKey) opens its menu.
    _rightClick(button, app) {
        button._app = app;
        button.connect('button-press-event', (b, event) => {
            if (event.get_button() !== 3) return Clutter.EVENT_PROPAGATE;
            this._appMenu(app, ...event.get_coords());
            return Clutter.EVENT_STOP;
        });
    }

    _footer() {
        const foot = new St.BoxLayout({style_class: 'caramos-ws-foot'});
        const user = new St.Button({style_class: 'caramos-ws-user', reactive: true, track_hover: true});
        const box = new St.BoxLayout({});
        // A round avatar as on Windows 11: the user's picture, or a person on a soft grey disc.
        const face = GLib.build_filenamev([GLib.get_home_dir(), '.face']);
        let avatar;
        if (GLib.file_test(face, GLib.FileTest.EXISTS)) {
            avatar = new St.Bin({style_class: 'caramos-ws-avatar caramos-ws-avatar-photo'});
            avatar.style = `background-image: url("file://${face}"); background-size: cover;`;
        } else {
            avatar = new St.DrawingArea({style_class: 'caramos-ws-avatar'});
            avatar.connect('repaint', area => this._drawPerson(area));
        }
        box.add(avatar, {y_fill: false, y_align: St.Align.MIDDLE});
        box.add(new St.Label({style_class: 'caramos-ws-name', text: GLib.get_real_name() || GLib.get_user_name()}),
                {y_fill: false, y_align: St.Align.MIDDLE});
        user.set_child(box);
        // Windows 11's account menu and power menu. Cinnamon's own question comes before the session ends: logging out with
        // --no-prompt skips it, and a program with unsaved work then holds the session up without a word.
        user.connect('clicked', () => this._flyout(user, [
            [null, tr('Đổi cài đặt tài khoản', 'Change account settings'), 'cinnamon-settings user'],
            [null, tr('Khoá', 'Lock'), 'cinnamon-screensaver-command --lock'],
            [null, tr('Đăng xuất', 'Sign out'), 'cinnamon-session-quit --logout'],
        ], false));
        foot.add(user, {expand: true, x_fill: false, x_align: St.Align.START, y_fill: false, y_align: St.Align.MIDDLE});
        const power = new St.Button({style_class: 'caramos-ws-power', reactive: true, track_hover: true,
                                     child: new St.Icon({icon_name: 'system-shutdown-symbolic', icon_size: 16})});
        power.connect('clicked', () => this._flyout(power, [
            [SLEEP_ICON, tr('Ngủ', 'Sleep'), 'systemctl suspend'],
            ['system-shutdown-symbolic', tr('Tắt máy', 'Shut down'), 'cinnamon-session-quit --power-off'],
            ['system-reboot-symbolic', tr('Khởi động lại', 'Restart'), 'cinnamon-session-quit --reboot'],
        ], true));
        foot.add(power, {x_fill: false, y_fill: false, y_align: St.Align.MIDDLE});
        return foot;
    }

    _drawPerson(area) {
        const cr = area.get_context();
        const [w, h] = area.get_surface_size();
        const node = area.get_theme_node();
        const [, disc] = node.lookup_color('-caramos-disc', false);
        const person = node.get_foreground_color();
        const rgba = c => cr.setSourceRGBA(c.red / 255, c.green / 255, c.blue / 255, c.alpha / 255);
        const r = Math.min(w, h) / 2;
        cr.arc(w / 2, h / 2, r, 0, 2 * Math.PI);
        rgba(disc);
        cr.fillPreserve();
        cr.clip();
        rgba(person);
        cr.arc(w / 2, h * 0.39, r * 0.36, 0, 2 * Math.PI);
        cr.fill();
        cr.save();
        cr.translate(w / 2, h * 1.02);
        cr.scale(r * 0.70, r * 0.52);
        cr.arc(0, 0, 1, 0, 2 * Math.PI);
        cr.restore();
        cr.fill();
        cr.$dispose();
    }

    _flyout(anchor, items, alignRight) {
        const fly = this._newFlyout(items.map(([icon, text, command]) => ({icon, label: text, run: () => {
            this.close();
            Util.spawnCommandLine(command);
        }})));
        const [ax, ay] = anchor.get_transformed_position();
        const [, w] = fly.get_preferred_width(-1);
        const [, h] = fly.get_preferred_height(w);
        const x = alignRight ? ax + anchor.width - w : ax;
        fly.set_position(Math.round(x - this.mon.x), Math.round(ay - this.mon.y - h - px(6)));
        this._flyAnchor = anchor;
    }

    // An app's menu at x, y of the stage; none where nothing can be done with the app. Adding an icon to the desktop
    // leaves the Start open, for the next one.
    _appMenu(app, x, y) {
        this._closeFlyout();
        const items = appmenu.appItems(app, () => this.close());
        if (!items.length) return;
        const fly = this._newFlyout(items.map(({label, run}) => ({label, run: () => {
            this._closeFlyout();
            run();
        }})));
        const [, w] = fly.get_preferred_width(-1);
        const [, h] = fly.get_preferred_height(w);
        fly.set_position(...appmenu.place(x - this.mon.x, y - this.mon.y, w, h, this.panel, px(1)));
    }

    // The small menu over the Start: items [{icon, label, run}].
    _newFlyout(items) {
        this._closeFlyout();
        const fly = new St.BoxLayout({style_class: 'caramos-ws-flyout', vertical: true, reactive: true});
        for (const {icon, label, run} of items) {
            const gicon = icon && icon.startsWith('/') ? new Gio.FileIcon({file: Gio.File.new_for_path(icon)}) : null;
            const button = new St.Button({style_class: 'caramos-ws-flyout-item', reactive: true, track_hover: true,
                                          x_fill: true, x_align: St.Align.START});
            const row = new St.BoxLayout({style_class: 'caramos-ws-flyout-row'});
            if (icon) {
                row.add(gicon ? new St.Icon({gicon, icon_size: 16}) : new St.Icon({icon_name: icon, icon_size: 16}),
                        {y_fill: false, y_align: St.Align.MIDDLE});
            }
            row.add(new St.Label({text: label}), {y_fill: false, y_align: St.Align.MIDDLE});
            button.set_child(row);
            button.connect('clicked', run);
            fly.add(button, {x_fill: true});
        }
        this.actor.add_child(fly);
        this._fly = fly;
        return fly;
    }

    _closeFlyout() {
        if (this._fly) this._fly.destroy();
        this._fly = null;
        this._flyAnchor = null;
    }

    // ----- Actions -----

    _launchApp(app) {
        this.close();
        app.activate();
    }

    _openUri(uri) {
        this.close();
        try {
            Gio.AppInfo.launch_default_for_uri(uri, global.create_app_launch_context(0, -1));
        } catch (e) {
            global.logError(`caramos-winstart: cannot open ${uri}: ${e.message}`);
        }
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
        this._closeFlyout();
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
        if (!this.scroll) return;
        const bar = this.scroll.get_vscroll_bar();
        const adj = bar && bar.get_adjustment();
        if (!adj) return;
        // Its place in the scrolled box: a line lies in it, a tile in a row of the pinned apps.
        let y = 0;
        for (let a = item; a && a !== this._box; a = a.get_parent()) y += a.get_allocation_box().y1;
        if (y < adj.value) adj.value = y;
        else if (y + item.height > adj.value + adj.page_size) adj.value = y + item.height - adj.page_size;
    }

    _onKey(event) {
        const sym = event.get_key_symbol();
        const inMenu = this._fly ? appmenu.menuKey(this._fly, sym) : '';
        if (inMenu === 'close') this._closeFlyout();
        if (inMenu || this._zoom.onKey(event)) return Clutter.EVENT_STOP;
        // Enter while Lotus holds a word: the word goes into the box first, and Enter comes before its search.
        if ((sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter) && this._searchId) this._searchNow();
        if (sym === Clutter.KEY_Escape) {
            if (this._fly) this._closeFlyout();
            else if (this.search.get_text() || this._preedit) this._clearSearch();
            else if (this.view !== 'home') this._home();
            else this.close();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Super_L || sym === Clutter.KEY_Super_R) return Clutter.EVENT_STOP;
        const n = this.rows.length;
        const chosen = this.rows[this.selected];
        if (sym === Clutter.KEY_Menu && chosen && chosen._app) {
            const [x, y] = chosen.get_transformed_position();
            this._appMenu(chosen._app, x + chosen.width / 2, y + chosen.height / 2);
            return Clutter.EVENT_STOP;
        }
        const grid = this.view === 'home';
        const keys = grid
            ? {[Clutter.KEY_Right]: 1, [Clutter.KEY_Left]: -1, [Clutter.KEY_Down]: this.cols, [Clutter.KEY_Up]: -this.cols}
            : {[Clutter.KEY_Down]: 1, [Clutter.KEY_Up]: -1};
        const move = keys[sym];
        if (move !== undefined && n) {
            const from = this.selected < 0 ? (move > 0 ? -1 : n) : this.selected;
            const to = from + move;
            if (to >= 0 && to < n) this._select(to);
            this._picked = true;
            return Clutter.EVENT_STOP;
        }
        // Enter opens the selection, or the first result while searching (on Windows, Enter on the empty Start
        // does nothing).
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
    }
};
