// CaramOS looks: the name of the focused app, bold, next to the menu (the macOS menu bar's app name).
const Applet = imports.ui.applet;
const Cinnamon = imports.gi.Cinnamon;
const GLib = imports.gi.GLib;
const Meta = imports.gi.Meta;

// Vietnamese as written, English for a session in any other language (as CaramOS Looks's words.py).
const VI = GLib.get_language_names()[0].startsWith('vi');
const tr = (vi, en) => (VI ? vi : en);

class AppNameApplet extends Applet.TextApplet {
    constructor(metadata, orientation, panelHeight, instanceId) {
        super(orientation, panelHeight, instanceId);
        this.actor.add_style_class_name("caramos-appname");
        this._tracker = Cinnamon.WindowTracker.get_default();
        this._focusId = global.display.connect("notify::focus-window", () => this._update());
        this._update();
    }

    _update() {
        const w = global.display.focus_window;
        let name = "";
        if (w) {
            const app = this._tracker.get_window_app(w);
            name = app ? app.get_name() : "";
            if (w.get_window_type() === Meta.WindowType.DESKTOP || !name)
                name = tr('Màn hình nền', 'Desktop');
        }
        this.set_applet_label(name);
        this.set_applet_tooltip("");
    }

    on_applet_removed_from_panel() {
        global.display.disconnect(this._focusId);
    }
}

function main(metadata, orientation, panelHeight, instanceId) {
    return new AppNameApplet(metadata, orientation, panelHeight, instanceId);
}
