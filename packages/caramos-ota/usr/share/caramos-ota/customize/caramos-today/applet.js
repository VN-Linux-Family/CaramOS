// CaramOS looks: "Hôm nay" at the left end of the Windows 11 taskbar, where Windows puts its weather widget.
// Today's weekday and date, and the lunar date under it (mùng 1 and rằm by name); a click opens the clock's calendar,
// which shows the lunar month. lunar.js is the lunar block of CaramOS's calendar applet, copied in at apply time.
// The look's options ("Ngày âm lịch", "Thứ", "Hình trăng") are in ~/.config/caramos/look/today.json, read when the applet starts.

const Applet = imports.ui.applet;
const AppletManager = imports.ui.appletManager;
const Clutter = imports.gi.Clutter;
const GLib = imports.gi.GLib;
const St = imports.gi.St;
const Cairo = imports.cairo;
const Lunar = require('./lunar');

// Vietnamese as written, English for a session in any other language (as CaramOS Looks's words.py).
const VI = GLib.get_language_names()[0].startsWith('vi');
const tr = (vi, en) => (VI ? vi : en);

// {lunar: false, weekday: "short", moon: false} from CaramOS Looks; none: the defaults (lunar date and moon shown,
// weekday in full).
function readOptions() {
    try {
        const path = GLib.build_filenamev([GLib.get_user_config_dir(), 'caramos', 'look', 'today.json']);
        const [ok, bytes] = GLib.file_get_contents(path);
        if (ok) return JSON.parse(imports.byteArray.toString(bytes));
    } catch (e) {
        // no file (every option at its default), or one being written
    }
    return {};
}

const DAYS = VI ? ['Chủ nhật', 'Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy']
    : ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const SHORT_DAYS = VI ? ['CN', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7'] : ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
// English names the month: "10/12" reads as October 12 to an American.
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function lunarMonthName(month) {
    if (!VI) return String(month);
    return month === 1 ? 'Giêng' : month === 12 ? 'Chạp' : String(month);
}

class TodayApplet extends Applet.Applet {
    constructor(metadata, orientation, panelHeight, instanceId) {
        super(orientation, panelHeight, instanceId);
        this.actor.add_style_class_name('caramos-today');
        this._options = Object.assign({ lunar: true, weekday: 'full', moon: true }, readOptions());
        this._days = this._options.weekday === 'short' ? SHORT_DAYS : DAYS;
        const box = new St.BoxLayout({ style_class: 'caramos-today-box' });
        // The moon as it is tonight, drawn from the lunar day, where Windows shows the weather.
        const size = 22 * (global.ui_scale || 1);  // an actor's length: real pixels, twice as many at 200 %
        const icon = new St.DrawingArea({ style_class: 'caramos-today-moon', width: size, height: size });
        icon.connect('repaint', area => this._drawMoon(area));
        this._moon = icon;
        icon.visible = this._options.moon !== false;  // "Hình trăng" off: the date alone
        const lines = new St.BoxLayout({ vertical: true });
        this._day = new St.Label({ style_class: 'caramos-today-day' });
        this._lunar = new St.Label({ style_class: 'caramos-today-lunar' });
        // Filled to the width of the longer line, its words at the start (centred on a bar down the side).
        lines.add(this._day, { x_fill: true, x_align: St.Align.START });
        lines.add(this._lunar, { x_fill: true, x_align: St.Align.START });
        this._lunar.visible = this._options.lunar !== false;  // "Ngày âm lịch" off: the date alone, the moon stays
        box.add(icon, { y_fill: false, y_align: St.Align.MIDDLE });
        box.add(lines, { y_fill: false, y_align: St.Align.MIDDLE });
        this.actor.add_child(box);
        this._box = box;
        this._lines = [this._day, this._lunar];
        this._vertical = this._isVertical(orientation);
        this._layout();
        this._update();
        // The date changes once a day; a check a minute also covers a wake from sleep.
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_LOW, 60, () => {
            this._update();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _isVertical(orientation) {
        return orientation === St.Side.LEFT || orientation === St.Side.RIGHT;
    }

    // A bar down the side of the screen (owner's machine, 18/12): the moon over the lines, each line short and centred
    // ("T6", "18/12", "10/11"), inside the bar's width; "Thứ Sáu, 18/12" was cut there.
    _layout() {
        this._box.vertical = this._vertical;
        this._lines.forEach(l => l.set_style(this._vertical ? 'text-align: center;' : null));
    }

    on_orientation_changed(orientation) {
        this._vertical = this._isVertical(orientation);
        this._layout();
        this._shown = null;
        this._update();
    }

    _update() {
        const now = new Date();
        const key = now.toDateString();
        if (key === this._shown) return;
        this._shown = key;
        const lunar = Lunar.caramosLunar(now.getDate(), now.getMonth() + 1, now.getFullYear());
        if (this._vertical) {
            const short = SHORT_DAYS[now.getDay()];
            this._day.text = tr(`${short}\n${now.getDate()}/${now.getMonth() + 1}`, `${short}\n${now.getDate()} ${MONTHS[now.getMonth()]}`);
            this._lunar.text = `${lunar.day}/${lunar.month}`;
            this.set_applet_tooltip(Lunar.caramosLunarText(now, VI ? 'vi' : 'en'));
            this._lunarDay = lunar.day;
            this._moon.queue_repaint();
            return;
        }
        const day = this._days[now.getDay()];
        this._day.text = tr(`${day}, ${now.getDate()}/${now.getMonth() + 1}`, `${day}, ${now.getDate()} ${MONTHS[now.getMonth()]}`);
        const leap = lunar.leap ? tr(' nhuận', ' (leap)') : '';
        const month = lunarMonthName(lunar.month) + leap;
        if (lunar.day === 1) this._lunar.text = tr(`Mùng 1 tháng ${month}`, `Lunar month ${month} begins`);
        else if (lunar.day === 15) this._lunar.text = tr(`Rằm tháng ${month}`, `Full moon, lunar month ${month}`);
        else this._lunar.text = tr(`${lunar.day}/${lunar.month}${leap} âm lịch`, `Lunar month ${month}, day ${lunar.day}`);
        this.set_applet_tooltip(Lunar.caramosLunarText(now, VI ? 'vi' : 'en'));
        this._lunarDay = lunar.day;
        this._moon.queue_repaint();
    }

    _drawMoon(area) {
        const cr = area.get_context();
        const [w, h] = area.get_surface_size();
        const r = Math.min(w, h) / 2 - 1.5, cx = w / 2, cy = h / 2;
        // Phase 0 at the new moon (mùng 1), 0.5 at the full moon (rằm); lit from the right while it waxes.
        const phase = ((this._lunarDay || 1) - 1) / 29.53;
        // Warm moonlight on a night-blue disc: even the new moon reads as a moon, not an empty circle.
        const lit = [0.98, 0.80, 0.36, 1], dark = [0.20, 0.27, 0.42, 0.92];
        const fill = c => cr.setSourceRGBA(c[0], c[1], c[2], c[3]);
        cr.arc(cx, cy, r, 0, 2 * Math.PI);
        fill(dark);
        cr.fill();
        const waxing = phase < 0.5;
        // The lit half...
        if (waxing) cr.arc(cx, cy, r, -Math.PI / 2, Math.PI / 2);
        else cr.arcNegative(cx, cy, r, -Math.PI / 2, Math.PI / 2);
        cr.closePath();
        fill(lit);
        cr.fill();
        // ...then the terminator, an ellipse: dark over the lit half for a crescent, lit over the dark half past
        // the quarter.
        const k = Math.cos(2 * Math.PI * phase);
        const rx = Math.max(0.01, Math.abs(k) * r);
        cr.save();
        cr.translate(cx, cy);
        cr.scale(rx / r, 1);
        cr.arc(0, 0, r, 0, 2 * Math.PI);
        cr.restore();
        fill(k > 0 ? dark : lit);
        if (k > 0) {
            // A crescent: clear the ellipse back to the dark disc colour first, so the dark does not add up.
            cr.setOperator(Cairo.Operator.SOURCE);
        }
        cr.fill();
        cr.setOperator(Cairo.Operator.OVER);
        // A rim of moonlight round the disc.
        cr.arc(cx, cy, r, 0, 2 * Math.PI);
        cr.setSourceRGBA(0.98, 0.80, 0.36, 0.55);
        cr.setLineWidth(1);
        cr.stroke();
        cr.$dispose();
    }

    // The clock's calendar (with the lunar days), opened here: its menu is anchored to this applet while it is open.
    on_applet_clicked() {
        const clock = AppletManager.getRunningInstancesForUuid('calendar@cinnamon.org')[0];
        if (!clock || !clock.menu) return;
        const menu = clock.menu;
        if (menu.isOpen) {
            menu.close();
            return;
        }
        const own = menu.sourceActor;
        menu.sourceActor = this.actor;
        const id = menu.connect('open-state-changed', (m, open) => {
            if (open) return;
            menu.disconnect(id);
            menu.sourceActor = own;
        });
        menu.open(true);
    }

    on_applet_removed_from_panel() {
        if (this._timer) GLib.source_remove(this._timer);
        this._timer = 0;
    }
}

function main(metadata, orientation, panelHeight, instanceId) {
    return new TodayApplet(metadata, orientation, panelHeight, instanceId);
}
