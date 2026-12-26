// CaramOS looks: bigger and smaller icons in the Start menus CaramOS Looks draws (launcher.js, winstart.js,
// launchpad.js), as in the classic Start Menu since 1.3.8: Ctrl and the mouse wheel, or Ctrl and + or -, about 10 % a
// step; Ctrl+0 goes back to the look's own size.
//
// What is kept is not a size but how many steps the account is away from the look's own size, in
// ~/.config/caramos/menu-icon-size (caramos-launcher on Xfce reads and writes the same file): somebody who wants icons
// a third bigger gets that in every look, in the grids and in the lists, each from its own size. No file: the look's.
//
// The menus change what they show in place, once for all the steps that came meanwhile, and write the file when the
// wheel rests. The first part has no imports, so tests run it in node or gjs.

const STEP = 1.1;
const FARTHEST = 20;        // steps either way: more than any size needs from its smallest to its biggest
const GRID = [24, 128];     // the smallest and the biggest icon of a grid
const LIST = [16, 64];      // and of a line
const FRAME = 16;           // ms: the steps that come within it are drawn as one
const TWICE = 50;           // ms: an up or down so soon after a smooth event is the same turn
const REST = 400;           // ms after the last step the file is written

const round = (usual, level) => Math.round(usual * Math.pow(STEP, level));

// The icon's size: usual, the look's own, level steps bigger or smaller, inside the range (never forced away from usual).
function sizeAt(usual, level, [least, most]) {
    if (!usual || !level) return usual;
    return Math.max(Math.min(least, usual), Math.min(Math.max(most, usual), round(usual, level)));
}

// One step on from what is seen: a level beyond what this menu shows (kept from another look) counts as its last one.
function step(usual, level, by, range) {
    let from = level;
    while (from > 0 && sizeAt(usual, from - 1, range) === sizeAt(usual, from, range)) from--;
    while (from < 0 && sizeAt(usual, from + 1, range) === sizeAt(usual, from, range)) from++;
    return sizeAt(usual, from + by, range) === sizeAt(usual, from, range) ? level : from + by;
}

// How many cells of a grid fit in total, where the look has n of them for its usual size: fewer for bigger icons, each
// keeping up to room px beside its icon, more for smaller ones, none under least px.
function cells(total, n, usual, size, room, least) {
    if (size === usual) return n;
    const beside = total / n - usual;
    if (size > usual) return Math.max(1, Math.min(n, Math.floor(total / (size + Math.min(beside, room)))));
    return Math.max(n, Math.floor(total / Math.max(least, size + beside)));
}

function parse(text) {
    const level = /^\s*[+-]?\d{1,3}\s*$/.test(text) ? parseInt(text, 10) : 0;
    return Math.max(-FARTHEST, Math.min(FARTHEST, level));
}

const pure = {sizeAt, step, cells, parse, GRID, LIST};

if (typeof module !== 'undefined' && typeof imports === 'undefined') {
    module.exports = pure;
} else {
    const {Clutter, GLib, Meta} = imports.gi;
    const FILE = GLib.build_filenamev([GLib.get_user_config_dir(), 'caramos', 'menu-icon-size']);
    const KEYS = new Map([[Clutter.KEY_plus, 1], [Clutter.KEY_equal, 1], [Clutter.KEY_KP_Add, 1], [Clutter.KEY_minus, -1],
                          [Clutter.KEY_KP_Subtract, -1], [Clutter.KEY_0, 0], [Clutter.KEY_KP_0, 0]]);

    // The wheel and the keys of one menu. shown(): [the look's size of what the menu shows now, its range], null where
    // there are no icons; draw(): the menu at the level now.
    var Zoom = class Zoom {
        constructor(shown, draw) {
            this._shown = shown;
            this._draw = draw;
            this.level = 0;
            this._turned = 0;
            this._smoothAt = NaN;
            this._drawId = 0;
            this._saveId = 0;
        }

        // At each opening. -> whether the level is another than before.
        read() {
            if (this._saveId) return false;     // closed and opened again before it was written
            const before = this.level;
            try {
                const [ok, bytes] = GLib.file_get_contents(FILE);
                this.level = ok ? parse(imports.byteArray.toString(bytes)) : 0;
            } catch (e) {
                this.level = 0;
            }
            return this.level !== before;
        }

        size(usual, range) {
            return sizeAt(usual, this.level, range);
        }

        // Ctrl and the wheel: true when the event was for the icons. X11 tells every turn twice, first as a smooth event (a
        // notch is 1, a touchpad's small steps are parts of it), then as up or down, and gives the second one to the
        // window under the menu when the pointer is on a tile: the smooth ones are added up, and up or down counts only
        // for a mouse without them. Wayland's wheel is up or down, and only its touchpad smooth.
        onScroll(event) {
            if ((event.get_state() & Clutter.ModifierType.CONTROL_MASK) === 0) return false;
            const direction = event.get_scroll_direction(), wayland = Meta.is_wayland_compositor();
            if (direction === Clutter.ScrollDirection.SMOOTH) {
                const turned = wayland && event.get_scroll_source() !== Clutter.ScrollSource.FINGER ? 0
                    : event.get_scroll_delta()[1];
                if (!turned) return true;
                this._smoothAt = event.get_time();
                this._turned -= turned;
                const notches = Math.trunc(this._turned);
                this._turned -= notches;
                for (let i = 0; i < Math.abs(notches); i++) this._by(Math.sign(notches));
            } else if (wayland || !(event.get_time() - this._smoothAt < TWICE)) {
                if (direction === Clutter.ScrollDirection.UP) this._by(1);
                else if (direction === Clutter.ScrollDirection.DOWN) this._by(-1);
            }
            return true;
        }

        // Ctrl and +, - or 0: true when the key was for the icons.
        onKey(event) {
            if ((event.get_state() & Clutter.ModifierType.CONTROL_MASK) === 0) return false;
            const by = KEYS.get(event.get_key_symbol());
            if (by === undefined) return false;
            this._by(by);
            return true;
        }

        _by(by) {
            const shown = this._shown();
            if (!shown || !shown[0]) return;
            const level = by ? step(shown[0], this.level, by, shown[1]) : 0;
            if (level === this.level) return;
            this.level = level;
            if (!this._drawId) {
                this._drawId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, FRAME, () => {
                    this._drawId = 0;
                    this._draw();
                    return GLib.SOURCE_REMOVE;
                });
            }
            if (this._saveId) GLib.source_remove(this._saveId);
            this._saveId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, REST, () => {
                this._saveId = 0;
                this._save();
                return GLib.SOURCE_REMOVE;
            });
        }

        // The menu closes (before its actors go): what waits is drawn, for a menu that is kept, and written now.
        rest() {
            if (this._drawId) {
                GLib.source_remove(this._drawId);
                this._drawId = 0;
                this._draw();
            }
            this._turned = 0;
            if (!this._saveId) return;
            GLib.source_remove(this._saveId);
            this._saveId = 0;
            this._save();
        }

        _save() {
            try {
                if (this.level) {
                    GLib.mkdir_with_parents(GLib.path_get_dirname(FILE), 0o755);
                    GLib.file_set_contents(FILE, `${this.level}\n`);
                } else {
                    GLib.unlink(FILE);
                }
            } catch (e) {
                global.logError(`caramos menu: ${e}`);
            }
        }
    };

    // The place in a scrolled list kept over a change of its height: what was a third of the way down is there again.
    function keepPlace(scroll, change) {
        const bar = scroll && scroll.get_vscroll_bar(), adj = bar && bar.get_adjustment();
        const room = adj ? adj.upper - adj.page_size : 0, part = room > 0 ? adj.value / room : 0;
        change();
        if (!part) return;
        scroll.get_allocation_box();    // laid out now, so that the bar knows the new height before anything is drawn
        adj.value = Math.round(part * Math.max(0, adj.upper - adj.page_size));
    }

    // An icon at another size: a St.Icon keeps its picture until the new one is there.
    function resize(icon, size) {
        if (icon.set_icon_size) icon.set_icon_size(size);
        else icon.set_size(size * (global.ui_scale || 1), size * (global.ui_scale || 1));
    }

    // A long name again: its two labels as wide as they like, for the menu's _fitLabels().
    function loosen(lines) {
        lines.forEach(label => label.set_width(-1));
    }

    var exported = {...pure, Zoom, keepPlace, resize, loosen};
    if (typeof module !== 'undefined') module.exports = exported;
}
