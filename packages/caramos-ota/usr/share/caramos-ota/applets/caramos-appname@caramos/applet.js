// CaramOS looks: the name of the focused app, bold, next to the menu (the macOS menu bar's app name).
//
// "Ẩn thanh tiêu đề khi phóng to" (topbar max_titleless): while the engine's titleless mark is there, CaramOS Looks'
// extension takes the title bar from maximised windows, and this applet puts the window's buttons (close, minimise,
// restore) before the name, for the focused window while it is so. A double click on the name restores the window;
// dragging the name drags the window off its maximised place, as a title bar would.
const Applet = imports.ui.applet;
const Cinnamon = imports.gi.Cinnamon;
const Clutter = imports.gi.Clutter;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const Meta = imports.gi.Meta;
const St = imports.gi.St;

// Vietnamese as written, English for a session in any other language (as CaramOS Looks's words.py).
const VI = GLib.get_language_names()[0].startsWith('vi');
const tr = (vi, en) => (VI ? vi : en);

const DRAG = 6;  // px the pointer moves with the button down before the window follows it
// engine.TITLELESS
const TITLELESS = GLib.build_filenamev([GLib.get_user_config_dir(), 'caramos', 'look', 'titleless']);

class AppNameApplet extends Applet.TextApplet {
    constructor(metadata, orientation, panelHeight, instanceId) {
        super(orientation, panelHeight, instanceId);
        this.actor.add_style_class_name("caramos-appname");
        this._tracker = Cinnamon.WindowTracker.get_default();
        this._window = null;
        this._lastPress = 0;
        this._dragTimer = 0;
        this._windowIds = [];
        this._buttons = new St.BoxLayout({style_class: "caramos-appname-buttons"});
        this._buttons.hide();
        this._close = this._button("window-close-symbolic", "caramos-appname-btn-close",
                                   w => w.delete(global.get_current_time()));
        this._min = this._button("window-minimize-symbolic", "caramos-appname-btn-min", w => w.minimize());
        this._max = this._button("window-restore-symbolic", "caramos-appname-btn-max",
                                 w => w.unmaximize(Meta.MaximizeFlags.BOTH));
        this.actor.insert_child_at_index(this._buttons, 0);
        this._on = GLib.file_test(TITLELESS, GLib.FileTest.EXISTS);
        this._mark = Gio.File.new_for_path(TITLELESS).monitor_file(Gio.FileMonitorFlags.NONE, null);
        this._markId = this._mark.connect("changed", (m, file, other, event) => {
            if (event === Gio.FileMonitorEvent.CREATED || event === Gio.FileMonitorEvent.DELETED) {
                this._on = GLib.file_test(TITLELESS, GLib.FileTest.EXISTS);
                this._update();
            }
        });
        this._focusId = global.display.connect("notify::focus-window", () => this._update());
        this._update();
    }

    _button(icon, style, act) {
        const b = new St.Button({style_class: "caramos-appname-btn " + style, can_focus: false,
                                 child: new St.Icon({icon_name: icon, icon_type: St.IconType.SYMBOLIC,
                                                     style_class: "applet-icon"})});
        b.connect("clicked", () => {
            if (this._window) act(this._window);
        });
        this._buttons.add_actor(b);
        return b;
    }

    // The window without its title bar: maximised both ways and frameless (the extension took its frame).
    _bare(w) {
        return this._on && w && w.get_window_type() === Meta.WindowType.NORMAL && w.maximized_horizontally &&
            w.maximized_vertically && !w.decorated && !w.is_client_decorated();  // its own title bar: its own buttons
    }

    _follow(w) {
        if (this._window === w) return;
        if (this._window) {
            try { this._windowIds.forEach(id => this._window.disconnect(id)); } catch (e) { /* gone */ }
        }
        this._window = w;
        this._windowIds = w ? ["notify::maximized-horizontally", "notify::maximized-vertically", "notify::decorated"]
            .map(s => w.connect(s, () => this._showButtons())) : [];
    }

    _showButtons() {
        this._buttons.visible = this._bare(this._window);
    }

    _update() {
        const w = global.display.focus_window;
        // The desktop's, or no window at all (after logging in nothing is focused, where xfwm4 makes the desktop the
        // active window): "Màn hình nền", as the Xfce plugin (docs/xfce-plugin-spec-appname.md).
        let name = tr('Màn hình nền', 'Desktop');
        if (w && w.get_window_type() !== Meta.WindowType.DESKTOP) {
            const app = this._tracker.get_window_app(w);
            if (app && app.get_name())
                name = app.get_name();
        }
        this._follow(w && w.get_window_type() === Meta.WindowType.NORMAL ? w : null);
        this._showButtons();
        this.set_applet_label(name);
        this.set_applet_tooltip("");
    }

    // Applet's own handler stops the press (it opens nothing here): the window's gestures first.
    _onButtonPressEvent(actor, event) {
        if (this._pressed(event) === Clutter.EVENT_STOP) return true;
        return super._onButtonPressEvent(actor, event);
    }

    _pressed(event) {
        const w = this._window;
        if (!this._bare(w) || event.get_button() !== 1 || this._buttons.contains(event.get_source()))
            return Clutter.EVENT_PROPAGATE;
        const now = event.get_time(), last = this._lastPress;
        this._lastPress = now;
        if (event.get_click_count() === 2 || (last && now - last <= Clutter.Settings.get_default().double_click_time)) {
            this._lastPress = 0;
            this._stopDrag();
            w.unmaximize(Meta.MaximizeFlags.BOTH);
            return Clutter.EVENT_STOP;
        }
        this._startDrag(w, event.get_coords());
        return Clutter.EVENT_STOP;
    }

    // As a title bar: with the button down, once the pointer has moved a few pixels the window comes off its maximised
    // place and follows the pointer, held where it was taken. The pointer is read every frame while the button is down
    // (the bar holds the pointer meanwhile, its motion never reaches this applet); Muffin's own move would put the
    // pointer in the window's middle (it is its keyboard move from here).
    _startDrag(w, [x0, y0]) {
        this._stopDrag();
        let hold = null;
        this._dragTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
            const [x, y, mods] = global.get_pointer();
            if (!(mods & Clutter.ModifierType.BUTTON1_MASK) || !w.get_compositor_private()) {
                this._dragTimer = 0;
                return GLib.SOURCE_REMOVE;
            }
            if (!hold) {
                if (Math.abs(x - x0) < DRAG && Math.abs(y - y0) < DRAG) return GLib.SOURCE_CONTINUE;
                const was = w.get_frame_rect();
                const share = was.width ? (x0 - was.x) / was.width : 0.5;
                w.unmaximize(Meta.MaximizeFlags.BOTH);
                const now = w.get_frame_rect();
                hold = [Math.round(share * now.width), Math.min(Math.max(0, y0 - was.y), 12)];
            }
            w.move_frame(true, x - hold[0], y - hold[1]);
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stopDrag() {
        if (this._dragTimer) GLib.source_remove(this._dragTimer);
        this._dragTimer = 0;
    }

    on_applet_removed_from_panel() {
        this._stopDrag();
        this._follow(null);
        global.display.disconnect(this._focusId);
        this._mark.disconnect(this._markId);
        this._mark.cancel();
    }
}

function main(metadata, orientation, panelHeight, instanceId) {
    return new AppNameApplet(metadata, orientation, panelHeight, instanceId);
}
