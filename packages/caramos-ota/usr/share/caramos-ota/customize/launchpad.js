// CaramOS looks: a full-screen app grid like macOS Launchpad, opened from the Start button or the
// Super key when Cinnamenu's `caramos-launchpad` switch is on.
//
// Light by design: nothing exists while it is closed (built on open, destroyed on close); the backdrop is a
// blurred copy of the wallpaper made ahead of time (<wallpaper>-blur.jpg), so no blur runs on screen; the
// only animations are the one-off open/close fade and the page slide, and they follow Cinnamon's
// "effects on menus" switch.

const Clutter = imports.gi.Clutter;
const Cinnamon = imports.gi.Cinnamon;
const GdkPixbuf = imports.gi.GdkPixbuf;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const Pango = imports.gi.Pango;
const St = imports.gi.St;
const Main = imports.ui.main;
const {menuGroups} = require('./menugroups');
const caramosSearch = require('./caramosSearch');
const appmenu = require('./appmenu');   // a right click on an app
// Files of the home folder for the search, found while typing pauses (owner 20/12: "2026" found no picture).
const homesearch = require('./homesearch');
const {Zoom, cells, resize, GRID} = require('./iconsize');   // Ctrl and the mouse wheel

// Vietnamese as written, English for a session in any other language (as CaramOS Looks's words.py).
const VI = GLib.get_language_names()[0].startsWith('vi');
const tr = (vi, en) => (VI ? vi : en);

// Actors take real pixels, while St scales the stylesheet's lengths and the icons' sizes by the desktop's 100 % or
// 200 %: every length given to an actor goes through px(), or the menu is half its size at 200 % (Mkt, 22/12).
const px = n => n * (global.ui_scale || 1);

// The grid's size and its groups: CaramOS Looks' options for Launchpad (Menu Start), written by the engine
// (apply.LP_OPTIONS) with those not at their default only, read at each opening.
const OPTIONS = GLib.build_filenamev([GLib.get_home_dir(), '.config', 'caramos', 'look', 'launchpad.json']);
let COLS = 7;
let ROWS = 5;
let FLAT = false;

function readOptions() {
    let o = {};
    try {
        const [ok, bytes] = GLib.file_get_contents(OPTIONS);
        if (ok) o = JSON.parse(imports.byteArray.toString(bytes)) || {};
    } catch (e) { /* none: Launchpad as it was */ }
    COLS = o.columns >= 4 && o.columns <= 10 ? o.columns : 7;
    ROWS = o.rows >= 3 && o.rows <= 7 ? o.rows : 5;
    FLAT = o.groups === 'flat';
}

// The apps search finds: every app the menu shows, settings panes too.
function findable(app) {
    if (app.get_nodisplay()) return false;
    // Owner (17/12): the classic menu finds Terminal; this one did not. GNOME Terminal says OnlyShowIn=GNOME;Unity;,
    // so should_show() is false on Cinnamon, but Cinnamon's own menu lists every app without NoDisplay.
    return true;
}

// The grid's: settings panes stay in System Settings, as on a Mac (search still finds them).
function listed(app) {
    return findable(app) && !(app.get_id() || '').startsWith('cinnamon-settings-');
}

function fold(s) {
    return (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D')
        .toLowerCase();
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

function blurredWallpaper() {
    try {
        const uri = shownWallpaperUri(new Gio.Settings({schema_id: 'org.cinnamon.desktop.background'}));
        const path = Gio.File.new_for_uri(uri).get_path();
        if (!path) return null;
        // The look's wallpapers come with theirs (same name, in blur/ of their set: apply.wallpapers(), the
        // account's own or the one for every account); any other picture may have <name>-blur.jpg next to it.
        const set = GLib.path_get_dirname(GLib.path_get_dirname(path));
        if (GLib.path_get_basename(set) === 'caramos-wallpapers') {
            const own = GLib.build_filenamev([set, 'blur', GLib.path_get_basename(path)]);
            if (GLib.file_test(own, GLib.FileTest.EXISTS)) return own;
        }
        const blur = path.replace(/\.[^./]+$/, '') + '-blur.jpg';
        return GLib.file_test(blur, GLib.FileTest.EXISTS) ? blur : null;
    } catch (e) {
        return null;
    }
}

// How dark the layer over the blurred wallpaper is: 30 % on a dark or middling picture, up to 55 % on a light one,
// so the white labels and the search text stay readable there too (on the macOS look's light wallpaper the search
// text was white on #b5b5ae). By the mean lightness (0 to 1) of the blurred picture.
function dimForLightness(lightness) {
    const light = Math.max(0, Math.min(1, (lightness - 0.45) / 0.45));
    return Math.round((0.30 + 0.25 * light) * 100) / 100;
}

function dimFor(blur) {
    if (!blur) return 0.30;
    try {
        // A 16 x 16 copy is enough for the mean, and JPEG decodes it scaled down, so it costs next to nothing.
        const pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(blur, 16, 16, false);
        const pixels = pb.get_pixels();
        const n = pb.get_n_channels();
        const stride = pb.get_rowstride();
        let sum = 0;
        for (let y = 0; y < pb.get_height(); y++) {
            for (let x = 0; x < pb.get_width(); x++) {
                const i = y * stride + x * n;
                sum += 0.2126 * pixels[i] + 0.7152 * pixels[i + 1] + 0.0722 * pixels[i + 2];
            }
        }
        return dimForLightness(sum / (pb.get_width() * pb.get_height()) / 255);
    } catch (e) {
        return 0.30;
    }
}

var Launchpad = class Launchpad {
    constructor(applet) {
        this.applet = applet;
        this.actor = null;
        this._zoom = new Zoom(() => [this._usual, GRID], () => this._resize());
    }

    // Grid geometry: Launchpad keeps wide side margins and a 7 x 5 grid (COLS x ROWS: the look's options), fewer cells
    // on a page when the account wants the icons bigger, more when smaller (iconsize.js).
    _measure() {
        const mon = this.mon, u = px(1);
        const gridW = Math.min(Math.round(mon.width * 0.76), px(1500));
        const gridH = Math.round(mon.height * 0.70);
        const usual = Math.round(Math.min(96, Math.floor(gridH / ROWS) * 0.62 / u, Math.floor(gridW / COLS) * 0.52 / u));
        this._usual = usual;
        this.iconSize = this._zoom.size(usual, GRID);
        this.cols = cells(gridW, COLS, px(usual), px(this.iconSize), px(66), px(96));
        this.perPage = this.cols * cells(gridH, ROWS, px(usual), px(this.iconSize), px(41), px(72));
        this.cellW = Math.floor(gridW / this.cols);
        this.cellH = Math.floor(gridH / (this.perPage / this.cols));
        this.gridX = Math.round((mon.width - this.cellW * this.cols) / 2);
        this.gridY = Math.round(mon.height * 0.135);
    }

    // The same tiles at the size chosen now, on the page that has the first one seen before.
    _resize() {
        if (!this.items) return;
        this._closeMenu();
        const first = this.page * this.perPage;
        this._measure();
        this.items.forEach((item, i) => {
            item.set_size(this.cellW, this.cellH);
            item._label.set_width(this.cellW - px(16));
            if (this.shown[i].apps) this._drawFolder(item._icon);
            else resize(item._icon, this.iconSize);
        });
        this._lay(0);
        const at = this._picked && this.selected >= 0 ? this.selected : first;
        this.page = Math.min(Math.floor(at / this.perPage), this._pageCount() - 1);
        this.pages.remove_transition('translation-x');
        this.pages.translation_x = -this.page * this.mon.width;
        this._updateDots();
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

    _apps() {
        const apps = Cinnamon.AppSystem.get_default().get_all().filter(findable);
        apps.sort((a, b) => a.get_name().localeCompare(b.get_name(), 'vi'));
        return apps;
    }

    open() {
        if (this.isOpen) return;
        readOptions();
        this._zoom.read();
        this._picked = false;
        const mon = Main.layoutManager.primaryMonitor;
        this.mon = mon;
        this.page = 0;
        if (!this._files) this._files = new homesearch.HomeSearch(() => {
            if (this.isOpen && this._found) this._drawFiles();
        });
        this.selected = -1;
        // The grid holds the classic menu's groups as folders, CaramOS's first, a group of one app too;
        // search looks through every app.
        this.allApps = this._apps();
        this.root = FLAT ? this.allApps.filter(listed) : menuGroups(listed);
        this.folder = null;
        this._found = null;  // the apps of the search shown
        this.shown = this.root;

        this.actor = new St.Widget({style_class: 'caramos-lp', reactive: true, x: mon.x, y: mon.y,
                                    width: mon.width, height: mon.height});
        const blur = blurredWallpaper();
        this.backdrop = new St.Widget({style_class: 'caramos-lp-backdrop', width: mon.width, height: mon.height});
        if (blur) {
            this.backdrop.style = `background-image: url("${blur}"); background-size: cover;`;
        } else {
            this.backdrop.add_style_class_name('caramos-lp-backdrop-plain');
        }
        this.actor.add_child(this.backdrop);
        const dim = new St.Widget({style_class: 'caramos-lp-dim', width: mon.width, height: mon.height});
        dim.style = `background-color: rgba(0, 0, 0, ${dimFor(blur)});`;
        this.actor.add_child(dim);

        this._measure();

        this.search = new St.Entry({style_class: 'caramos-lp-search', hint_text: tr('Tìm kiếm', 'Search'), can_focus: true,
                                    track_hover: true});
        this.search.set_primary_icon(new St.Icon({icon_name: 'edit-find-symbolic', style_class: 'caramos-lp-search-icon'}));
        const searchW = Math.max(px(240), Math.round(mon.width * 0.14));
        this.search.set_width(searchW);
        this.search.set_position(Math.round((mon.width - searchW) / 2), Math.round(mon.height * 0.055));
        this.actor.add_child(this.search);
        this.search.clutter_text.connect('text-changed', () => this._queueSearch());
        this._connectPreedit();
        this.search.clutter_text.connect('key-press-event', (a, e) => this._onKey(e));

        // The name of the open folder, between the search box and the grid.
        this.title = new St.Label({style_class: 'caramos-lp-folder-title', visible: false});
        this.actor.add_child(this.title);

        this.pages = new Clutter.Actor({x: 0, y: 0, width: mon.width, height: mon.height});
        this.pages.set_pivot_point(0.5, 0.45);
        this.actor.add_child(this.pages);
        this.dots = new St.BoxLayout({style_class: 'caramos-lp-dots'});
        this.actor.add_child(this.dots);

        // Anything but a click on it closes an app's menu, and only that.
        this.actor.connect('captured-event', (a, e) => {
            const type = e.type();
            if (!this._menu || (type !== Clutter.EventType.BUTTON_PRESS && type !== Clutter.EventType.SCROLL)
                || this._menu.contains(e.get_source())) return Clutter.EVENT_PROPAGATE;
            this._pressed = false;
            this._closeMenu();
            return Clutter.EVENT_STOP;
        });
        // A click on empty space closes it, as on a Mac; clicks on an app, a page dot or the search box do not.
        // Only a full click counts: the release of the click that opened it lands here too.
        this.actor.connect('button-press-event', (a, e) => {
            this._pressed = e.get_source() === this.actor;
            return Clutter.EVENT_STOP;
        });
        this.actor.connect('button-release-event', (a, e) => {
            if (this._pressed && e.get_source() === this.actor && (e.get_button() === 1 || e.get_button() === 3)) {
                // From an open folder, empty space goes back to every folder first.
                if (this.folder) this._openFolder(null);
                else this.close();
            }
            this._pressed = false;
            return Clutter.EVENT_STOP;
        });
        this.actor.connect('scroll-event', (a, e) => this._onScroll(e));
        this.actor.connect('key-press-event', (a, e) => this._onKey(e));
        // Super closes it on release: closing on press would hand the release to Cinnamon, which opens it again.
        this.actor.connect('key-release-event', (a, e) => this._onKeyRelease(e));
        this.search.clutter_text.connect('key-release-event', (a, e) => this._onKeyRelease(e));

        Main.uiGroup.add_child(this.actor);
        this._build();
        if (!Main.pushModal(this.actor)) {
            this.actor.destroy();
            this.actor = null;
            return;
        }
        global.stage.set_key_focus(this.search);

        if (this._animate()) {
            this.actor.opacity = 0;
            this.pages.set_scale(1.06, 1.06);
            this.actor.ease({opacity: 255, duration: 200, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
            this.pages.ease({scale_x: 1, scale_y: 1, duration: 220, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        }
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
        if (this._animate()) {
            this.pages.ease({scale_x: 1.06, scale_y: 1.06, duration: 160, mode: Clutter.AnimationMode.EASE_IN_QUAD});
            actor.ease({opacity: 0, duration: 160, mode: Clutter.AnimationMode.EASE_IN_QUAD,
                        onComplete: () => actor.destroy()});
        } else {
            actor.destroy();
        }
        this.items = null;
        this._menu = null;   // goes with the actor
    }

    _pageCount() {
        return Math.max(1, Math.ceil(this.shown.length / this.perPage));
    }

    _build() {
        this._closeMenu();   // an app's menu does not outlive the app's tile
        this.pages.destroy_all_children();
        this.items = [];
        this.none = null;
        this._place(0);
        this.page = Math.min(this.page, this._pageCount() - 1);
        this.pages.translation_x = -this.page * this.mon.width;
        this._updateDots();
    }

    // The items from the first-th on, on their pages, and the dots.
    _place(first) {
        this.items.splice(first).forEach(item => item.destroy());
        if (this.none) this.none.destroy();
        this.none = null;
        for (let i = first; i < this.shown.length; i++) this.items.push(this._item(this.shown[i], i));
        this._lay(first);
    }

    // The items from the first-th on in their places, and as many pages and dots as they need.
    _lay(first) {
        const pageCount = this._pageCount(), pages = this.pages.get_children().filter(page => page !== this.none);
        for (let p = pages.length; p < pageCount; p++) {
            pages.push(new Clutter.Actor({x: p * this.mon.width, y: 0, width: this.mon.width, height: this.mon.height}));
            this.pages.add_child(pages[p]);
        }
        // An open folder's apps sit lower, under its name.
        const top = this.gridY + (this.folder ? Math.round(this.mon.height * 0.05) : 0);
        for (let i = first; i < this.shown.length; i++) {
            const item = this.items[i], at = i % this.perPage, page = pages[Math.floor(i / this.perPage)];
            const had = item.get_parent();
            item.set_position(this.gridX + (at % this.cols) * this.cellW,
                              top + Math.floor(at / this.cols) * this.cellH);
            if (had === page) continue;
            if (had) had.remove_child(item);
            page.add_child(item);
        }
        pages.slice(pageCount).forEach(page => page.destroy());
        if (this.shown.length === 0 && !this.none) {
            this.none = new St.Label({style_class: 'caramos-lp-empty', text: tr('Không tìm thấy ứng dụng', 'No apps found')});
            this.pages.add_child(this.none);
            this.none.set_position(Math.round(this.mon.width / 2 - px(120)), Math.round(this.mon.height * 0.4));
        }
        this.dots.destroy_all_children();
        if (pageCount > 1) {
            for (let p = 0; p < pageCount; p++) {
                const dot = new St.Button({style_class: 'caramos-lp-dot', reactive: true});
                dot.connect('clicked', () => this._goto(p));
                this.dots.add_child(dot);
            }
        }
        this._updateDots();
        // Dots sit under the grid, centred.
        const [, dotsW] = this.dots.get_preferred_width(-1);
        this.dots.set_position(Math.round((this.mon.width - dotsW) / 2), Math.round(this.mon.height * 0.905));
    }

    // A folder's icon: the first four icons of its apps, two by two, on a round plate the size of an app icon.
    _folderIcon(group) {
        const plate = new St.BoxLayout({vertical: true, style_class: 'caramos-lp-folder'});
        for (let r = 0; r < 2; r++) {
            const row = new St.BoxLayout({});
            group.apps.slice(r * 2, r * 2 + 2).forEach(app => row.add(app.create_icon_texture(this._smallIcon())));
            plate.add(row);
        }
        this._drawFolder(plate);
        return plate;
    }

    _smallIcon() {
        return Math.round(this.iconSize * 0.36);
    }

    _drawFolder(plate) {
        const part = share => `${Math.round(this.iconSize * share)}px`;
        plate.set_size(px(this.iconSize), px(this.iconSize));
        plate.style = `padding: ${part(0.1)}; spacing: ${part(0.08)}; border-radius: ${part(0.24)};`;
        for (const row of plate.get_children()) {
            row.style = `spacing: ${part(0.08)};`;
            row.get_children().forEach(icon => resize(icon, this._smallIcon()));
        }
    }

    _item(app, index) {
        const button = new St.Button({style_class: 'caramos-lp-item', reactive: true, can_focus: false,
                                      track_hover: true, width: this.cellW, height: this.cellH});
        const box = new St.BoxLayout({vertical: true, x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        const icon = app.apps ? this._folderIcon(app) : app.create_icon_texture(this.iconSize);
        // Cinnamon's St.BoxLayout fills the width unless told not to (St.Align, not Clutter.ActorAlign: St.Bin's
        // own x-align takes St.Align, so ActorAlign.CENTER there means END and pushed the icon to the right).
        box.add(icon, {x_fill: false, x_align: St.Align.MIDDLE, y_fill: false});
        const label = new St.Label({style_class: 'caramos-lp-label', text: app.apps ? app.name : app.get_name(),
                                    x_align: Clutter.ActorAlign.CENTER});
        label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        label.set_width(this.cellW - px(16));
        label.style = 'text-align: center;';   // in its style: a tile moved to another page has it read again
        box.add(label, {x_fill: true});
        button.set_child(box);
        button.connect('clicked', () => this._launch(app));
        button.connect('button-press-event', (b, event) => {
            if (event.get_button() !== 3 || app.apps) return Clutter.EVENT_PROPAGATE;
            this._appMenu(app, ...event.get_coords());
            return Clutter.EVENT_STOP;
        });
        button._index = index;
        button._icon = icon;
        button._label = label;
        return button;
    }

    // An app's menu at x, y of the stage; none where nothing can be done with the app (appmenu.js). Adding an icon to
    // the desktop leaves Launchpad open, for the next one.
    _appMenu(app, x, y) {
        this._closeMenu();
        const items = appmenu.appItems(app, () => this.close());
        if (!items.length) return;
        const menu = new St.BoxLayout({style_class: 'caramos-lp-menu', vertical: true, reactive: true});
        for (const {label, run} of items) {
            const button = new St.Button({style_class: 'caramos-lp-menu-item', reactive: true, track_hover: true,
                                          x_fill: true, x_align: St.Align.START, accessible_name: label,
                                          child: new St.Label({text: label})});
            button.connect('clicked', () => {
                this._closeMenu();
                run();
            });
            menu.add(button, {x_fill: true});
        }
        this.actor.add_child(menu);
        this._menu = menu;
        const [, w] = menu.get_preferred_width(-1);
        const [, h] = menu.get_preferred_height(w);
        menu.set_position(...appmenu.place(x - this.mon.x, y - this.mon.y, w, h,
                                           {x: 0, y: 0, width: this.mon.width, height: this.mon.height}, px(1)));
    }

    _closeMenu() {
        if (this._menu) this._menu.destroy();
        this._menu = null;
    }

    _launch(app) {
        if (app.apps) {
            this._openFolder(app);
            return;
        }
        this.close();
        app.activate();
    }

    // Open a folder in the grid under its name, or go back to every folder (null).
    _openFolder(group) {
        this.folder = group;
        this.title.text = group ? group.name : '';
        this.title.visible = !!group;
        if (group) {
            const [, w] = this.title.get_preferred_width(-1);
            this.title.set_position(Math.round((this.mon.width - w) / 2), Math.round(this.mon.height * 0.118));
        }
        this.shown = group ? group.apps : this.root;
        this.page = 0;
        this._build();
        this._select(-1);
    }

    _goto(page) {
        const count = this._pageCount();
        page = Math.max(0, Math.min(count - 1, page));
        if (page === this.page) return;
        this.page = page;
        const x = -page * this.mon.width;
        if (this._animate()) {
            this.pages.ease({translation_x: x, duration: 260, mode: Clutter.AnimationMode.EASE_OUT_CUBIC});
        } else {
            this.pages.translation_x = x;
        }
        this._updateDots();
    }

    _updateDots() {
        this.dots.get_children().forEach((d, i) => {
            if (i === this.page) d.add_style_pseudo_class('checked');
            else d.remove_style_pseudo_class('checked');
        });
    }

    _onScroll(event) {
        if (this._zoom.onScroll(event)) return Clutter.EVENT_STOP;
        const now = GLib.get_monotonic_time();
        if (this._lastScroll && now - this._lastScroll < 350000) return Clutter.EVENT_STOP;
        const dir = event.get_scroll_direction();
        let step = 0;
        if (dir === Clutter.ScrollDirection.DOWN || dir === Clutter.ScrollDirection.RIGHT) step = 1;
        else if (dir === Clutter.ScrollDirection.UP || dir === Clutter.ScrollDirection.LEFT) step = -1;
        else if (dir === Clutter.ScrollDirection.SMOOTH) {
            const [dx, dy] = event.get_scroll_delta();
            const d = Math.abs(dx) > Math.abs(dy) ? dx : dy;
            if (Math.abs(d) < 0.3) return Clutter.EVENT_STOP;
            step = d > 0 ? 1 : -1;
        }
        if (step) {
            this._lastScroll = now;
            this._goto(this.page + step);
        }
        return Clutter.EVENT_STOP;
    }

    // Vietnamese typing (Lotus) holds the word being typed as preedit: it is drawn in the box but is not its text
    // until a space or Enter, so text-changed alone would search nothing while a word is typed. Cinnamon's input
    // method has no preedit signal of its own; its IBus context does.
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
        // The hint would sit under the word being typed.
        this.search.hint_text = text ? '' : tr('Tìm kiếm', 'Search');
    }

    // What was typed last, searched now: a word Lotus has just put in the box must not count as preedit as well.
    _searchNow() {
        if (this._searchId) GLib.source_remove(this._searchId);
        this._searchId = 0;
        if (!this.isOpen) return;
        if (this._readPreedit) this._notePreedit(this._readPreedit());
        this._onSearch();
    }

    // One search per main-loop turn: a commit changes the text and clears the preedit in two steps.
    _queueSearch() {
        if (this._searchId) return;
        this._searchId = GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
            this._searchId = 0;
            this._searchNow();
            return GLib.SOURCE_REMOVE;
        });
    }

    _onSearch() {
        // With its marks, which tell what Telex made of a word that is not Vietnamese ("tẻm": term).
        const typed = (this.search.get_text() + (this._preedit || '')).trim();
        const q = fold(typed);
        if (q && this.folder) {
            // Search runs over every app, so a folder closes when typing starts.
            this.folder = null;
            this.title.visible = false;
        }
        if (!q) {
            this._found = null;
            this.shown = this.folder ? this.folder.apps : this.root;
        } else {
            // As CaramOS's classic Start Menu finds them (caramosSearch.js), then up to three apps to get from the
            // App Center ("any desk": AnyDesk), which open the App Center on the app.
            const entries = this.allApps.map(app => caramosSearch.entryFor(app));  // each kept on its app
            let found = caramosSearch.rank(typed, entries).map(({entry, score}) => ({app: entry.app, score}));
            const more = caramosSearch.appCenterApps(typed, this.allApps.map(app => app.get_name()));
            if (more.some(app => app.score >= caramosSearch.STRONG_SUGGESTION))
                found = found.filter(e => e.score >= caramosSearch.WEAK_APP);
            // and the files of the home folder after them, once typing pauses (homesearch.js)
            this._files.search(q);
            this._found = found.map(e => e.app).concat(more);
            this.shown = this._found.concat(this._files.found);
        }
        this.page = 0;
        this._picked = false;   // the choice moved by the keys since: it follows its file (_drawFiles)
        this._build();
        this._select(q && this.shown.length ? 0 : -1);
    }

    // The files found so far after the apps. They alone are drawn again as more come: the apps stay under the pointer,
    // the page and the choice where they were (as launcher.js).
    _drawFiles() {
        const chosen = this.shown[this.selected], first = this._found.length;
        const file = this.selected >= first && chosen, uri = file && this._picked ? chosen.uri : null;
        this.shown = this._found.concat(this._files.found);
        if (file) this.selected = -1;
        this._place(first);
        const again = uri ? this.shown.findIndex(app => app.uri === uri) : -1;
        if (again >= 0) {  // the file chosen with the keys, wherever it is now
            this.selected = again;
            this.items[again].add_style_pseudo_class('selected');
        } else if (this.selected < 0 && this.shown.length) {
            this._select(0);
        }
    }

    _clearSearch() {
        const im = Main.inputMethod;
        if (this._preedit && im) {
            // Drop the word Lotus is holding, or it comes back with the next key.
            if (im._context) im._context.reset();
            else if (im._icCall) im._icCall('Reset', null);
            im.set_preedit_text(null, 0);
            im._preeditStr = '';
        }
        this.search.set_text('');
        this._setPreedit('');
    }

    _select(index) {
        if (!this.items) return;
        if (this.selected >= 0 && this.items[this.selected]) this.items[this.selected].remove_style_pseudo_class('selected');
        this.selected = index;
        if (index < 0 || !this.items[index]) return;
        this.items[index].add_style_pseudo_class('selected');
        const page = Math.floor(index / this.perPage);
        if (page !== this.page) this._goto(page);
    }

    _onKey(event) {
        const sym = event.get_key_symbol();
        const inMenu = this._menu ? appmenu.menuKey(this._menu, sym) : '';
        if (inMenu === 'close') this._closeMenu();
        if (inMenu || this._zoom.onKey(event)) return Clutter.EVENT_STOP;
        // Enter while Lotus holds a word: the word goes into the box first, and Enter comes before its search.
        if ((sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter) && this._searchId) this._searchNow();
        if (sym === Clutter.KEY_Escape) {
            if (this._menu) this._closeMenu();
            else if (this.search.get_text() || this._preedit) this._clearSearch();
            else if (this.folder) this._openFolder(null);
            else this.close();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Super_L || sym === Clutter.KEY_Super_R) return Clutter.EVENT_STOP;
        const n = this.shown.length;
        const chosen = this.items && this.items[this.selected];
        if (sym === Clutter.KEY_Menu && chosen && !this.shown[this.selected].apps) {
            const [x, y] = chosen.get_transformed_position();
            this._appMenu(this.shown[this.selected], x + chosen.width / 2, y + chosen.height / 2);
            return Clutter.EVENT_STOP;
        }
        const move = {[Clutter.KEY_Right]: 1, [Clutter.KEY_Left]: -1, [Clutter.KEY_Down]: this.cols, [Clutter.KEY_Up]: -this.cols}[sym];
        if (move !== undefined && n) {
            const from = this.selected < 0 ? this.page * this.perPage - (move > 0 ? 1 : 0) : this.selected;
            this._select(Math.max(0, Math.min(n - 1, from + move)));
            this._picked = true;
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Page_Down) {
            this._goto(this.page + 1);
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Page_Up) {
            this._goto(this.page - 1);
            return Clutter.EVENT_STOP;
        }
        if ((sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter) && n) {
            this._launch(this.shown[this.selected >= 0 ? this.selected : 0]);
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
