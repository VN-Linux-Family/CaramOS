// CaramOS looks: the files of the home folder for the search of the Start menus CaramOS Looks draws (winstart.js,
// launcher.js, launchpad.js), as the classic Start Menu (Cinnamenu, with CaramOS's patch) finds them. Owner 20/12: an
// image named "2026…" in the home folder, and "2026" in the Windows 11 Start ("Tìm ứng dụng, cài đặt và tệp") found
// nothing.
//
// Cinnamon draws on the thread that walks the folders, so the walk never holds a key: it starts DELAY ms after the
// last key, reads the folders with Gio's async calls at low priority, a batch of names at a time, and stops as soon as
// another key comes (a new search cancels the old one) or the menu closes. It stays on the home folder's file system
// (no network drive or disk mounted in it), out of hidden folders, at most MAX_DEPTH deep and MAX_FOLDERS folders,
// and keeps at most KEEP names found. The apps do not wait for it: the menu shows them at once, the files come after.
// The first part has no imports, so tests run it in node or gjs.

const DELAY = 250;          // ms after the last key
const MIN_LENGTH = 2;       // letters typed before the files are searched
const MAX_DEPTH = 6;        // folders under the home folder
const MAX_FOLDERS = 4000;
const KEEP = 200;           // names found before the walk stops
const SHOW = 6;             // shown
const BATCH = 64;           // names read at a time
const HOLD = 50;            // ms between two looks at a mouse button that is down
const SKIP = new Set(['node_modules', '__pycache__', 'snap', 'site-packages']);

// Whether every word typed (folded: caramosSearch.fold) is in the file's folded name.
function matches(words, folded) {
    return words.length > 0 && words.every(w => folded.includes(w));
}

// Found files in the order shown: names that start with the first word typed, then the newest.
function order(found, first) {
    return found.slice().sort((a, b) =>
        (b.folded.startsWith(first) - a.folded.startsWith(first)) || (b.modified - a.modified));
}

// Merged with the recent files the menu has (their uri), each file once, at most SHOW.
function merge(recent, found, limit = SHOW) {
    const seen = new Set(recent.map(r => r.uri));
    return recent.concat(found.filter(f => !seen.has(f.uri))).slice(0, limit);
}

// Whether the two lists show the same files in the same order.
function sameFiles(a, b) {
    return a.length === b.length && a.every((f, i) => f.uri === b[i].uri);
}

const pure = {matches, order, merge, sameFiles, DELAY, MIN_LENGTH, MAX_DEPTH, MAX_FOLDERS, KEEP, SHOW, SKIP};

if (typeof module !== 'undefined' && typeof imports === 'undefined') {
    module.exports = pure;
} else {
    const {Clutter, Gio, GLib, St} = imports.gi;
    const Util = imports.misc.util;
    const {fold} = require('./caramosSearch');
    const ATTRS = 'standard::name,standard::display-name,standard::type,standard::is-hidden,standard::is-backup,' +
        'standard::fast-content-type,time::modified,unix::device';

    // A file found, in the shape the menus draw an app in (as caramosSearch.appCenterApps's): its name, its type's
    // icon, opened by the program the account opens it with.
    function fileItem(file, name, type, modified, folded) {
        const uri = file.get_uri();
        return {
            caramosFile: true,
            uri, folded, modified,
            get_name: () => name,
            get_id: () => uri,
            get_app_info: () => null,
            get_nodisplay: () => false,
            create_icon_texture: size => new St.Icon({gicon: Gio.content_type_get_icon(type || 'application/octet-stream'),
                                                      icon_size: size}),
            activate: () => {
                try {
                    Gio.AppInfo.launch_default_for_uri(uri, null);
                } catch (e) {
                    Util.spawn(['xdg-open', uri]);
                }
            },
        };
    }

    var HomeSearch = class HomeSearch {
        // onFound(items): the files to show for the search under way, each time they change. The menu draws these
        // alone again, never while a mouse button is down: a tile drawn again between the press and the release of
        // the button loses the click.
        constructor(onFound) {
            this._onFound = onFound;
            this._timer = 0;
            this._held = 0;
            this._cancel = null;
            this.query = '';
            this.found = [];
        }

        // query: what is typed, folded. The walk starts DELAY ms later unless another key comes first. The same query
        // again (the menu drawing what was found) keeps the walk and what it found.
        search(query) {
            if (query === this.query) return;
            this.stop();
            this.query = query;
            this.found = [];
            if (!query || query.length < MIN_LENGTH) return;
            this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, DELAY, () => {
                this._timer = 0;
                this._walk(query);
                return GLib.SOURCE_REMOVE;
            });
        }

        stop() {
            if (this._timer) GLib.source_remove(this._timer);
            this._timer = 0;
            if (this._held) GLib.source_remove(this._held);
            this._held = 0;
            if (this._cancel) this._cancel.cancel();
            this._cancel = null;
            this.query = '';
        }

        // Tells the menu, once the button is up and its release has reached the tile (one HOLD later).
        _tell() {
            if (this._held) return;
            const down = () => (global.get_pointer()[2] & Clutter.ModifierType.BUTTON1_MASK) !== 0;
            if (!down()) {
                this._onFound(this.found);
                return;
            }
            let up = false;
            this._held = GLib.timeout_add(GLib.PRIORITY_DEFAULT, HOLD, () => {
                const was = up;
                up = !down();
                if (!up || !was) return GLib.SOURCE_CONTINUE;
                this._held = 0;
                this._onFound(this.found);
                return GLib.SOURCE_REMOVE;
            });
        }

        _walk(query) {
            const cancel = this._cancel = new Gio.Cancellable();
            const words = query.split(/\s+/).filter(Boolean);
            const home = Gio.File.new_for_path(GLib.get_home_dir());
            const todo = [[home, 0]];
            const found = [];
            let device = null, folders = 0, shown = 0;
            const report = done => {
                if (cancel.is_cancelled()) return;
                if (done) this._cancel = null;
                shown = found.length;
                const before = this.found;
                this.found = order(found, words[0]).slice(0, SHOW);
                if (!sameFiles(before, this.found)) this._tell();
            };
            const next = () => {
                if (cancel.is_cancelled()) return;
                if (!todo.length || folders >= MAX_FOLDERS || found.length >= KEEP) {
                    report(true);
                    return;
                }
                const [dir, depth] = todo.shift();
                folders++;
                dir.enumerate_children_async(ATTRS, Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, GLib.PRIORITY_LOW, cancel,
                    (d, res) => {
                        let en;
                        try {
                            en = d.enumerate_children_finish(res);
                        } catch (e) {
                            next();  // unreadable, or cancelled (next() sees it)
                            return;
                        }
                        const batch = () => en.next_files_async(BATCH, GLib.PRIORITY_LOW, cancel, (e2, r2) => {
                            let infos = [];
                            try {
                                infos = e2.next_files_finish(r2);
                            } catch (e) {
                                infos = [];
                            }
                            if (!infos.length || cancel.is_cancelled()) {
                                en.close_async(GLib.PRIORITY_LOW, null, null);
                                if (found.length !== shown) report(false);  // a folder at a time on the screen
                                next();
                                return;
                            }
                            for (const info of infos) {
                                const name = info.get_display_name();
                                if (info.get_is_hidden() || info.get_is_backup() || name.startsWith('.')) continue;
                                const folder = info.get_file_type() === Gio.FileType.DIRECTORY;
                                const child = d.get_child(info.get_name());
                                if (folder && depth < MAX_DEPTH && !SKIP.has(name) &&
                                    (device === null || info.get_attribute_uint32('unix::device') === device))
                                    todo.push([child, depth + 1]);
                                const folded = fold(name);
                                if (found.length < KEEP && matches(words, folded)) {
                                    const when = info.get_modification_date_time();
                                    found.push(fileItem(child, name, folder ? 'inode/directory'
                                        : info.get_attribute_string('standard::fast-content-type'),
                                                        when ? when.to_unix() : 0, folded));
                                }
                            }
                            batch();
                        });
                        batch();
                    });
            };
            home.query_info_async('unix::device', Gio.FileQueryInfoFlags.NONE, GLib.PRIORITY_LOW, cancel, (h, r) => {
                try {
                    device = h.query_info_finish(r).get_attribute_uint32('unix::device');
                } catch (e) {
                    if (cancel.is_cancelled()) return;
                }
                next();
            });
        }
    };

    // The recent files (Gtk.RecentManager) that match, as file items: read once per opening by the menu, not at
    // each key (each one's exists() reads the disk).
    function recentItems(infos, words) {
        return infos.filter(i => matches(words, fold(i.get_display_name()))).map(i => fileItem(
            Gio.File.new_for_uri(i.get_uri()), i.get_display_name(), i.get_mime_type(), i.get_modified(),
            fold(i.get_display_name())));
    }

    var exported = {...pure, HomeSearch, fileItem, recentItems};
    if (typeof module !== 'undefined') module.exports = exported;
}
