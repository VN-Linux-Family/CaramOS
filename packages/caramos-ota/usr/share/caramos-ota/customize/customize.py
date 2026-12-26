#!/usr/bin/python3
"""CaramOS Looks: every screen is built from the modules' module.json; nothing here knows a module by name.

A change applies by itself a moment after the last one (AUTO_APPLY_MS), as the settings of Windows, macOS and GNOME
do; changes made while one applies wait, and the newest of them applies right after it: owner (17/12), what was
dragged while it applied was lost. One apply for many quick changes, so Cinnamon reloads once for them. "Áp dụng"
stays for what has to be downloaded first (its size shown), and after an apply that failed. The
engine keeps the looks before (Hoàn tác); after a change that moves the bars, "Giữ giao diện này?" goes back by itself
in 15 seconds. The [≡] menu saves the look to a .caramos-look file and opens one (also: caramos-customize FILE).
"Mọi tài khoản" sets the look in use for every account of the computer, locked or not, and the boot screen (engine.py
system, through pkexec and CaramOS's helper); a locked look keeps an account that is not an admin from changing it
here.
"""
import json
import pathlib
import shutil
import subprocess
import sys
import threading
import time

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import autodark  # noqa: E402
import download  # noqa: E402
import engine  # noqa: E402
import motion  # noqa: E402
from words import bare, listing, megabytes, pick, tr  # noqa: E402

# Words (owner 17/12, UX review): one term a thing. "Biểu tượng", never "icon", as CaramOS says it elsewhere; "khoá",
# "xoá" (the spelling this repo uses most). A value that keeps what is there says where from, the same way in every
# module: "Mặc định của máy" (the system's settings: what System Settings has; owner 20/12, "Như trong cài đặt" was
# not understood), with what it is when the option can tell ("Be Vietnam Pro (mặc định của máy)");
# "Như kiểu này" (the style picked here has its own: its frame, its tray order); "Như CaramOS", "Như Windows", "Như
# macOS" only for a way of its own named after them. The sidebar names a part by its module (or the value that names
# it, when the module's name is only the part's), " (đã chỉnh)" after it when it is not as the look has it.
SLOT_INFO = {
    "icons": (tr("Biểu tượng"), "applications-graphics-symbolic"),
    "cursor": (tr("Con trỏ chuột"), "input-mouse-symbolic"),
    "wallpaper": (tr("Hình nền"), "preferences-desktop-wallpaper-symbolic"),
    "taskbar": (tr("Thanh tác vụ"), "view-app-grid-symbolic"),
    "topbar": (tr("Thanh trên"), "go-top-symbolic"),
    "start-button": (tr("Nút Start"), "starred-symbolic"),
    "start-menu": (tr("Menu Start"), "view-grid-symbolic"),
    "control-center": ("Control Center", "emblem-system-symbolic"),
    "status": (tr("Khay và trạng thái"), "battery-good-symbolic"),
    "today": (tr("Hôm nay"), "x-office-calendar-symbolic"),
    "clock": (tr("Đồng hồ"), "preferences-system-time-symbolic"),
    "windows": (tr("Cửa sổ"), "focus-windows-symbolic"),
    "fonts": (tr("Phông chữ"), "preferences-desktop-font-symbolic"),
    "files": (tr("Quản lý tệp"), "folder-symbolic"),
}
OWN_COLOUR, OTHER_COLOUR = "own", "other"  # a bar's colour: the look's own, or one from the colour picker
SWATCH_NAMES = {OWN_COLOUR: tr("Theo kiểu"), "green": tr("Xanh lá"), "caramel": tr("Cam"), "blue": tr("Xanh dương"),
                "rose": tr("Hồng"), "stone": tr("Xám"), "white": tr("Trắng"), "black": tr("Đen"),
                "orange": tr("Cam"), "leaf": tr("Xanh lá"), "sky": tr("Xanh dương"), "pink": tr("Hồng"),
                OTHER_COLOUR: tr("Màu khác…")}
AUTO_NAME = tr("Tự động")  # a colour option's "auto" (engine.AUTO): the look picks it, light or dark
NONE_COLOUR, NONE_NAME = "none", tr("Không nền")  # a block of the taskbar that draws no background (engine.NONE)
AUTO_COLOUR = "auto"  # its "Tự động" beside it, when "Không nền" is the block's default
POINTERS = ("left_ptr", "hand2", "xterm", "watch")  # what a cursor module's card shows; tools/previews.py draws the same
# Owner (17/12): "Hôm nay" and "Đồng hồ" on one page, "Ngày giờ": the clock first, the date at the bar's left after.
PAGE_SLOTS = {"clock": ["clock", "today"]}
# The blocks of the taskbar (module "blocks") as the page names them, and the options a block's look is made of: a
# block sharing a place with one before it shares its background, so these do nothing there (engine.shared_place).
BLOCK_NAMES = {"start": tr("Start"), "apps": tr("Ứng dụng"), "tray": tr("Khay")}
BLOCK_LOOK = ("color", "transparency", "radius", "border", "border_color", "glass")
# A block the top bar holds (engine.blocks_on_top): what of it still does something on the taskbar. "Hiện màn hình
# nền" stays at its end; "Hôm nay" goes with the tray, or to the bar's left end.
ON_TOP_STAYS = ("tray_show_desktop", "today_place")
PAGE_TITLES = {"clock": tr("Ngày giờ")}
# CaramOS's own pictures (engine.OS_WALLPAPERS) by the names System Settings > Backgrounds gives them in English
OS_WALLPAPER_NAMES = {"01-paper-dawn-2k.jpg": tr("Rạng đông"), "02-indigo-night-2k.jpg": tr("Đêm chàm"),
                      "03-sage-mist-2k.jpg": tr("Sương lá"), "04-terracotta-cutout-2k.jpg": tr("Đất nung"),
                      "05-glass-aurora-2k.jpg": tr("Cực quang")}
PAGE_ORDER = ["presets", "taskbar", "start-button", "start-menu", "control-center", "status", "topbar", "clock",
              "icons", "windows", "fonts", "wallpaper", "cursor", "files"]
XFCE = engine.desktop() == "xfce"
# The sidebar's pages: on Xfce without the parts it has no counterpart for (engine.XFCE_SLOTS_OFF), unless the
# installed plugin has them now (engine.xfce_slots_off).
PAGES = [k for k in PAGE_ORDER if not (XFCE and k in engine.xfce_slots_off())]
KEEP_SECONDS = 15  # "Giữ giao diện này?" after a big change (engine.big_change)
AUTO_APPLY_MS = 800  # a change applies by itself this long after the last one (a slider dragged: once, at the end)
# The pages' column, as wide as the App Center's (its ui/common.py): a page grows with the window, so on a Full HD screen
# it is not a thin strip in the middle, and it narrows below TIGHTENING_WIDTH.
CONTENT_WIDTH = 1040
TIGHTENING_WIDTH = 720
# The window's first size, smaller on a smaller screen with room left for the panel and the title bar, as the App
# Center's (its ui/common.py): Xfce does not shrink a window taller than the screen, and at 1366 x 768 the bottom of
# CaramOS Looks was below it.
WINDOW_SIZE = (1180, 780)


def window_size(screens):
    """The first size on the smallest of the screens [(width, height)...]; WINDOW_SIZE when there is none."""
    if not screens:
        return WINDOW_SIZE
    width = min(w for w, _h in screens)
    height = min(h for _w, h in screens)
    return min(WINDOW_SIZE[0], width - 48), min(WINDOW_SIZE[1], height - 64)
LOOK_FILE = ".caramos-look"
OTHER_PICTURE = "\x00other"  # the value of the "Ảnh khác…" tile on the Hình nền page: never a file's name
OTHER_SOLID = "\x00solid"  # the value of its "Màu khác…" tile ("Màu trơn")
KINDS = {"themes": tr("cửa sổ"), "icons": tr("biểu tượng và con trỏ chuột")}
# CaramOS's root helper for "Mọi tài khoản": engine.py system set|clear, with its own polkit message. From a checkout, the
# engine itself through pkexec.
SYSTEM_HELPER = pathlib.Path("/usr/share/caramos-ota/look-system/caramos-look-system-helper")
PKEXEC_CANCELLED = (126, 127)  # the password dialog was closed, or the password was wrong


def system_command(*args):
    if SYSTEM_HELPER.exists():
        return ["pkexec", str(SYSTEM_HELPER), *args]
    return ["pkexec", sys.executable, "-I", str(HERE / "engine.py"), "system", *args]
CSS = b"""
.busy-cover { background-color: alpha(@window_bg_color, 0.72); }
.busy-cover .busy-card { background-color: @popover_bg_color; border-radius: 14px; padding: 22px 30px;
                         box-shadow: 0 2px 12px alpha(black, 0.18); }
.keep-bar { padding: 10px 12px 10px 18px; background: alpha(@accent_bg_color, 0.12);
            border-bottom: 1px solid alpha(currentColor, 0.12); }
.thumb { border-radius: 8px; }
.thumb-frame { border-radius: 10px; padding: 3px; border: 2px solid transparent; }
.thumb-frame.picked { border-color: @accent_bg_color; }
.other-picture { border-radius: 8px; background: alpha(currentColor, 0.06); }
.value { font-variant-numeric: tabular-nums; min-width: 52px; }
.pick { border-radius: 10px; padding: 6px; border: 2px solid transparent; }
.download-note { color: @accent_color; }
.pick.picked { border-color: @accent_bg_color; background: alpha(@accent_bg_color, 0.08); }
.pick-mark { background: @accent_bg_color; color: @accent_fg_color; border-radius: 999px; padding: 3px; }
.strip { margin-top: 6px; }
.logo-tile { background-color: #8b939c; border-radius: 10px; padding: 8px; }
.swatch-other { color: alpha(currentColor, 0.7); }
.swatch.pick { padding: 3px; border-radius: 999px; }
.swatch .pick-mark { padding: 1px; }
.part-row .dim-label { font-size: 0.9em; }
.machine-row { margin-top: 12px; }
/* A closed fold inside an open one (the taskbar page: "Advanced" in "Whole bar", in each block): libadwaita turns
   the arrows of every row under an open fold up and green (row.expander:checked image.expander-row-arrow), so a
   closed one looked open and did not seem to close again (owner 20/12). Its arrow down and grey, as a closed fold's. */
row.expander:checked row.expander:not(:checked) image.expander-row-arrow:dir(ltr) {
  -gtk-icon-transform: rotate(0.5turn); opacity: 0.55; }
row.expander:checked row.expander:not(:checked) image.expander-row-arrow:dir(rtl) {
  -gtk-icon-transform: rotate(-0.5turn); opacity: 0.55; }
row.expander:checked row.expander:not(:checked) image.expander-row-arrow:not(:disabled) { color: inherit; }
"""


def own_in_use(o, value):
    """What a choice that keeps the account's own setting ("Mặc định của máy"; the option's "own_choice", "Như
    CaramOS" for the window titles) is, said by name when the option tells (its "own": engine.own_value):
    "Be Vietnam Pro", "10"; "" for any other choice (owner 19/12)."""
    if not o.get("own") or value != o.get("own_choice", "system"):
        return ""
    return engine.own_value(o["own"])


def whole_words_factory():
    """The drop-down's chosen words, whole: Adw.ComboRow's own cut "Be Vietnam Pro (mặc định của máy)" to "Be Vietnam
    Pro (mặc địn…" (owner 20/12)."""
    f = Gtk.SignalListItemFactory()
    f.connect("setup", lambda _f, item: item.set_child(Gtk.Label(xalign=0)))
    f.connect("bind", lambda _f, item: item.get_child().set_label(item.get_item().get_string()))
    return f


def choice_list_factory():
    """The drop-down's list with whole_words_factory: each choice's words and a check mark at the chosen one, as
    Adw.ComboRow's own list has."""
    f = Gtk.SignalListItemFactory()

    def mark(item, _param=None):
        item.get_child().get_last_child().set_opacity(1 if item.get_selected() else 0)

    def setup(_f, item):
        box = Gtk.Box(spacing=6)
        box.append(Gtk.Label(xalign=0, hexpand=True))
        box.append(Gtk.Image(icon_name="object-select-symbolic"))
        item.set_child(box)
        item.connect("notify::selected", mark)

    def bind(_f, item):
        item.get_child().get_first_child().set_label(item.get_item().get_string())
        mark(item)
    f.connect("setup", setup)
    f.connect("bind", bind)
    return f


def choice_words(o, c):
    """A choice's words in the drop-down. The one that keeps the account's own setting says what that is when the
    option tells (owner 20/12: "Như trong cài đặt", and "Đang dùng Be Vietnam Pro" under it, said nothing to anyone):
    "Be Vietnam Pro (mặc định của máy)", "Cỡ 10 (mặc định của máy)", "Như CaramOS (Be Vietnam Pro Medium)"."""
    said = pick(c["label"])
    name = own_in_use(o, c["value"])
    if not name:
        return said
    if o["own"].endswith("size"):
        name = tr("Cỡ {name}").format(name=name)
    if c["value"] == "system":
        return tr("{name} (mặc định của máy)").format(name=name)
    return f"{said} ({name})"


def pick_flow(flow, tiles, on_pick):
    """Fills flow (a Gtk.FlowBox) with tiles, [(widget, value, name, picked)], one of which is picked. A click, or Enter
    or Space on the focused tile (Tab and the arrows move the focus), picks a tile: FlowBox's child-activated. The
    picked tile has the "picked" border and a check mark at its top right, so colour is not the only sign, and each
    tile's accessible name is its name, "(đang chọn)" after the picked one's (design 7.3). Returns add(widget, value,
    name, position) for a tile that comes later, and show(value), which picks a tile without on_pick."""
    marks = {}

    def show(value):
        for v, (widget, mark, child, name) in marks.items():
            (widget.add_css_class if v == value else widget.remove_css_class)("picked")
            mark.set_visible(v == value)
            child.update_property([Gtk.AccessibleProperty.LABEL],
                                  [name + tr(" (đang chọn)") if v == value else name])

    def add(widget, value, name, position=-1):
        if value in marks:
            return  # its tile is there already
        over = Gtk.Overlay(child=widget)
        mark = Gtk.Image(icon_name="object-select-symbolic", pixel_size=12, css_classes=["pick-mark"],
                         halign=Gtk.Align.END, valign=Gtk.Align.START, margin_top=6, margin_end=6, can_target=False)
        over.add_overlay(mark)
        child = Gtk.FlowBoxChild(child=over)
        child.pick_value = value
        flow.insert(child, position)
        marks[value] = (widget, mark, child, name)

    for widget, value, name, _picked in tiles:
        add(widget, value, name)
    show(next((v for _w, v, _n, picked in tiles if picked), None))

    def activated(_flow, child):
        show(child.pick_value)
        on_pick(child.pick_value)
    flow.connect("child-activated", activated)
    return add, show


def xcursor_pixbuf(path, want=32):
    """One image from an X cursor file (the size nearest to want), as a GdkPixbuf; None if unreadable."""
    import struct
    try:
        data = path.read_bytes()
        if data[:4] != b"Xcur":
            return None
        hsize, _ver, ntoc = struct.unpack_from("<III", data, 4)
        best = None
        for i in range(ntoc):
            typ, sub, pos = struct.unpack_from("<III", data, 16 + i * 12)
            if typ == 0xfffd0002 and (best is None or abs(sub - want) < abs(best[0] - want)):
                best = (sub, pos)
        _h, _t, _s, _v, w, h, _xh, _yh, _d = struct.unpack_from("<IIIIIIIII", data, best[1])
        argb = data[best[1] + 36: best[1] + 36 + w * h * 4]
        rgba = bytearray(len(argb))
        rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = argb[2::4], argb[1::4], argb[0::4], argb[3::4]
        # X cursors are premultiplied; GdkPixbuf wants straight alpha.
        for k in range(0, len(rgba), 4):
            a = rgba[k + 3]
            if 0 < a < 255:
                for j in range(3):
                    rgba[k + j] = min(255, rgba[k + j] * 255 // a)
        return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(rgba)), GdkPixbuf.Colorspace.RGB, True, 8, w, h,
                                               w * 4)
    except (OSError, struct.error, TypeError, IndexError):
        return None


def page_slots(key):
    """The parts a page of the sidebar shows (PAGE_SLOTS), without those Xfce has no counterpart for."""
    return [s for s in PAGE_SLOTS.get(key, [key]) if not (XFCE and s in engine.xfce_slots_off())]


def shown_value(o, value):
    """The choice CaramOS Looks shows for `value`: on Xfce the turning khế is the coloured one, which it is there (Whisker
    shows a still picture), so that choice is left out and the coloured one stands for it. A value under its name of
    before ("was": the clock's "date-lunar") is its choice of now ("Ngày")."""
    value = next((c["value"] for c in o.get("choices", []) if value in c.get("was", ())), value)
    c = next((c for c in o.get("choices", []) if c["value"] == value), {})
    return c.get("picture", value) if XFCE and c.get("spin") else value


def own_logo_png(path):
    """The picture at `path` as the PNG bytes of a Start logo (at most 256 px a side), or what is wrong with it."""
    try:
        if not path or pathlib.Path(path).stat().st_size > engine.OWN_LOGO_MAX:
            return tr("Ảnh lớn hơn 1 MB. Hãy chọn ảnh nhỏ hơn.")
        info = GdkPixbuf.Pixbuf.get_file_info(path)
        if not info or not info[0] or info[0].get_name() not in ("png", "svg"):
            return tr("Chỉ dùng được ảnh PNG hoặc SVG.")
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 256, 256, True)
        ok, data = pb.save_to_bufferv("png", [], [])
    except (OSError, GLib.Error):
        return tr("Không mở được ảnh này.")
    return bytes(data) if ok else tr("Không mở được ảnh này.")


def no_wheel(scale):
    """Owner (17/12): rolling the wheel to go down the page changed every slider the pointer passed over ("Cỡ biểu
    tượng" 32 to 16), so "Áp dụng" saved what nobody chose. The wheel scrolls the page; a slider moves by dragging or
    with the keys only."""
    wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
    wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

    def scrolled(_c, dx, dy):
        w = scale.get_parent()
        while w is not None and not isinstance(w, Gtk.ScrolledWindow):
            w = w.get_parent()
        if w is not None:
            adj = w.get_vadjustment()
            adj.set_value(adj.get_value() + dy * 50)
        return True
    wheel.connect("scroll", scrolled)
    scale.add_controller(wheel)
    return scale


# The taskbar strip's own options: shown in its Nền thanh fold, not in Cả thanh.
STRIP_KEYS = ("bar_color", "bar_transparency", "bar_radius", "bar_border", "bar_border_color", "bar_glass")


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        import firstrun  # its screens(): the monitors' sizes
        width, height = window_size(firstrun.screens())
        super().__init__(application=app, title=tr("CaramOS Looks"), default_width=width, default_height=height)
        self.mods = engine.load_modules()
        self.presets = {p.stem: engine.load_preset(p.stem) for p in sorted(engine.PRESETS.glob("*.json"))}
        self.state = self._initial_state()
        self.applied = self._look()  # what is on screen, to tell a big change (engine.big_change)
        self.dirty = False  # changes not applied yet
        self.applying = False
        self.auto_timer = 0
        self.auto_applying = False  # the apply running is one that started by itself (_auto_apply)
        self.keep_timer = 0
        # A look for every account, locked by an admin (engine.system_look): nothing to change here.
        self.locked = engine.system_look()[1] and not engine.is_admin()
        self.motion_group = None  # Hiệu ứng chuyển động on the page shown: it stays when the look is locked
        # "Tải N MB" before a look downloads its sets (design 7.8): from the last manifest that checked out until the
        # release's own comes; online False when the release could not be reached ("Cần mạng để tải").
        self.manifest = download.cached_manifest()
        self.online = None
        self.notes = []  # (widget, its setter, the sets it is about)
        threading.Thread(target=self._fetch_manifest, daemon=True).start()
        self.left = 0
        # Control Center changes the look too (dark mode, taskbar Centre/Left): the window follows it.
        self.active_timer = 0
        self.active_monitor = Gio.File.new_for_path(str(engine.ACTIVE)).monitor_file(Gio.FileMonitorFlags.NONE, None)
        self.active_monitor.connect("changed", self._on_active_changed)

        # 364: "CaramOS Looks (beta)" whole beside the macOS look's window buttons, which are on that side.
        self.split = Adw.NavigationSplitView(min_sidebar_width=300, max_sidebar_width=364, sidebar_width_fraction=0.31)
        self.sidebar = Gtk.ListBox(css_classes=["navigation-sidebar"])
        self.sidebar.connect("row-selected", self._on_page)
        # GtkListBox takes Tab as Down, and a row that gets the focus opens its page: Tab went from page to page, and
        # only the last page could be reached from the keyboard. The arrows move between the pages; Tab goes into the
        # page, Shift+Tab to the buttons above (design 7.3: the whole window works from the keyboard).
        sidebar_keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        sidebar_keys.connect("key-pressed", self._on_sidebar_key)
        self.sidebar.add_controller(sidebar_keys)
        # Beta (owner, 22/12/2026): said in the title only; feedback goes through CaramOS's own Feedback & Help.
        side_page = Adw.NavigationPage(title=tr("CaramOS Looks (beta)"))
        side_view = Adw.ToolbarView()
        side_header = Adw.HeaderBar()
        self.undo_btn = Gtk.Button(icon_name="edit-undo-symbolic", tooltip_text=tr("Hoàn tác"))
        self.undo_btn.update_property([Gtk.AccessibleProperty.LABEL], [tr("Hoàn tác")])
        self.undo_btn.connect("clicked", lambda _b: self._undo())
        menu, files, own, about = Gio.Menu(), Gio.Menu(), Gio.Menu(), Gio.Menu()
        files.append(tr("Lưu kiểu hiện tại thành tệp…"), "win.save-look")
        files.append(tr("Mở tệp kiểu…"), "win.open-look")
        own.append(tr("Bộ đã tải về…"), "win.sets")
        own.append(tr("Về mặc định CaramOS"), "win.restore-own")
        about.append(tr("Giới thiệu và ghi công"), "win.about")
        for section in (files, own, about):
            menu.append_section(None, section)
        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True, tooltip_text="Menu")
        menu_btn.update_property([Gtk.AccessibleProperty.LABEL], ["Menu"])
        # The pointer stays on the button once the menu is open, and GTK then showed "Menu" over its first line.
        menu_btn.connect("notify::active", lambda b, _p: b.set_has_tooltip(not b.get_active()))
        self.actions = {}
        for name, run in (("save-look", self._save_file), ("open-look", self._pick_file),
                          ("restore-own", self._restore_own), ("about", self._about), ("sets", self._sets_dialog)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, run=run: run())
            self.add_action(action)
            self.actions[name] = action
        side_header.pack_end(menu_btn)
        side_header.pack_end(self.undo_btn)
        self.side_header = side_header
        side_view.add_top_bar(side_header)
        side_view.set_content(side_scroll(self.sidebar))
        side_page.set_child(side_view)
        self.split.set_sidebar(side_page)

        self.content_page = Adw.NavigationPage(title="")
        self.content_view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.status = Gtk.Label(css_classes=["dim-label"])
        self.spinner = Gtk.Spinner()
        self.apply_btn = Gtk.Button(label=tr("Áp dụng"), css_classes=["suggested-action"], sensitive=False)
        self.apply_btn.connect("clicked", self._apply)
        header.pack_end(self.apply_btn)
        header.pack_end(self.spinner)
        header.pack_end(self.status)
        header.pack_start(self._variant_switcher())
        self.content_view.add_top_bar(header)
        self.toasts = Adw.ToastOverlay(vexpand=True)
        self.keep_bar = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        bar = Gtk.Box(spacing=8, css_classes=["keep-bar"])
        bar.append(Gtk.Label(label=tr("Giữ giao diện này?"), xalign=0, hexpand=True, css_classes=["heading"]))
        self.back_btn = Gtk.Button()
        self.back_btn.connect("clicked", lambda _b: self._go_back())
        keep_btn = Gtk.Button(label=tr("Giữ"), css_classes=["suggested-action"])
        keep_btn.connect("clicked", lambda _b: self._keep())
        bar.append(self.back_btn)
        bar.append(keep_btn)
        self.keep_bar.set_child(bar)
        # What a .caramos-look file asked for that this computer does not have (engine.read_look_file).
        self.file_banner = Adw.Banner(button_label=tr("Đóng"))
        self.file_banner.connect("button-clicked", lambda b: b.set_revealed(False))
        self.lock_banner = Adw.Banner(title=tr("Người quản trị đã đặt chung một giao diện cho mọi tài khoản, nên bạn "
                                               "không đổi được ở đây."),
                                      revealed=self.locked)
        # Parts changed outside CaramOS Looks (engine.by_hand): kept until picked again here, or the look takes them back.
        self.hand = {}
        self.hand_banner = Adw.Banner(button_label=tr("Theo kiểu"))
        self.hand_banner.connect("button-clicked", lambda _b: self._follow_look())
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(self.lock_banner)
        content.append(self.hand_banner)
        content.append(self.keep_bar)
        content.append(self.file_banner)
        content.append(self.toasts)
        self.page_box = content
        self.content_view.set_content(content)
        self.content_page.set_child(self.content_view)
        self.split.set_content(self.content_page)
        self.blocker, self.blocker_label = busy_cover()
        over = Gtk.Overlay(child=self.split)
        over.add_overlay(self.blocker)
        self.set_content(over)

        for key in PAGES:
            title, icon = (tr("Chọn nhanh"), "view-paged-symbolic") if key == "presets" else SLOT_INFO[key]
            row = side_row(icon, PAGE_TITLES.get(key, title))
            row.key = key
            self.sidebar.append(row)
        row = side_row("computer-symbolic", tr("Mọi tài khoản"))
        row.add_css_class("machine-row")
        row.key = "machine"
        self.sidebar.append(row)
        self._check_hand()
        gone = None if self.locked else engine.picture_gone(self._active_record())
        missing = [] if self.locked else engine.missing_parts()
        if gone or missing:
            self.dirty = True
            self.status.set_label(self._dirty_text())
        if missing:
            self.toasts.add_toast(Adw.Toast(
                title=tr("Kiểu này còn thiếu {listed}. Bấm Áp dụng để tải về.")
                .format(listed=listing(engine.missing_names(missing))), timeout=12))
        elif gone:
            self.toasts.add_toast(Adw.Toast(
                title=tr("Ảnh “{name}” đã bị xoá hoặc chuyển chỗ. Bấm Áp dụng để dùng hình nền của kiểu.")
                .format(name=gone.name), timeout=10))
        self.sidebar.select_row(self.sidebar.get_row_at_index(0))
        self._sync_buttons()
        self.connect("close-request", self._on_close)
        if engine.PENDING.exists():
            # The last big change was never kept: the window or the session closed while it asked.
            GLib.idle_add(self._go_back_for_last_time)

    # ------------------------------------------------------------ state
    def _initial_state(self):
        try:
            a = engine.as_shown(engine.classic(engine.without_gone_picture(
                json.loads(engine.ACTIVE.read_text(encoding="utf-8")))))
            p = self.presets.get(a.get("preset") or "")
            variant = a.get("variant", "light")
            if a.get("restore"):  # CaramOS's own look (a record of an older engine may hold other parts)
                a["modules"] = engine.own_modules(self.presets[engine.CLASSIC]["modules"])
            # a taskbar of a style before the blocks, as the page shows it: its options are the blocks' now
            a["modules"] = engine.blocks_look(self.mods, a.get("modules") or {})
            # "(đã chỉnh)": the parts differ from the look's own.
            edited = bool(p) and not p.get("restore") and \
                engine.resolve(self.mods, p["modules"], variant) != engine.resolve(self.mods, a["modules"], variant)
            # A look saved before an option moved to another part (Cửa sổ's fonts, now on Phông chữ) has it there.
            return {"preset": a.get("preset"), "variant": variant,
                    "modules": engine.migrate(self.mods, a["modules"]), "pins": a.get("pins"), "edited": edited,
                    "auto": None if a.get("restore") else autodark.settings(engine.CONF)}
        except (OSError, ValueError, KeyError):
            p = self.presets[engine.CLASSIC]
            return {"preset": engine.CLASSIC, "variant": engine.as_shown(engine.OWN)["variant"],
                    "modules": engine.own_modules(p["modules"]), "pins": p.get("pins"), "edited": False, "auto": None}

    def _sel(self):
        return engine.resolve(self.mods, self.state["modules"], self.state["variant"])

    def _fetch_manifest(self):
        try:
            m, online = download.manifest(), True
        except download.DownloadError as e:
            print(f"manifest: {e}", file=sys.stderr)
            m, online = None, str(e) != download.OFFLINE  # reached, but it did not check out: the copy stays
        GLib.idle_add(self._manifest_known, m, online)

    def _manifest_known(self, m, online):
        self.manifest, self.online = m or self.manifest, online
        self._refresh_notes()
        if m and not self.locked:
            # Design 7.8: the sets of the look in use update by themselves; the others say "Có bản mới".
            try:
                todo = [k for k in download.outdated(m["sets"]) if k in self._in_use()]
            except download.DownloadError:
                todo = []
            if todo:
                self._run_sets(lambda: download.update(todo, m["sets"]),
                               tr("Đã cập nhật bộ giao diện đang dùng. Bản mới hiện đủ từ lần đăng nhập sau."))
        return False

    def _refresh_notes(self):
        self.notes = [n for n in self.notes if n[0].get_root() is not None]
        for widget, setter, keys in self.notes:
            self._show_note(widget, setter, keys)
        if self._waits_for_button() and not self.applying:
            self.status.set_label(self._dirty_text())

    def _in_use(self):
        """The sets of the look in use and of the one picked here, with the sets they need: never deleted, and
        updated by themselves."""
        keys = set()
        for look in (self._active_record(), self._look()):
            if look.get("restore") or not look.get("modules"):
                continue
            keys |= set(download.wanted(self.mods, engine.resolve(self.mods, look["modules"],
                                                                  look.get("variant", "light"))))
        sets = (self.manifest or {}).get("sets", {})
        return keys | {n for k in keys for n in self._needs(k, sets)}

    @staticmethod
    def _needs(key, sets):
        """The sets key needs, and theirs (from the manifest; none known without one)."""
        out, todo = set(), [key]
        while todo:
            for n in sets.get(todo.pop(), {}).get("needs", []):
                if n not in out:
                    out.add(n)
                    todo.append(n)
        return out

    def _run_sets(self, work, done, after=None):
        """work() changes downloaded sets, in a thread and one look change at a time (engine.locked); then the
        toast done, or what went wrong."""
        def run():
            try:
                engine.locked(work)()
                msg = done
            except download.DownloadError as e:
                msg = tr("Không tải được. Kiểm tra kết nối mạng rồi thử lại.") if str(e) == download.OFFLINE else str(e)
            except OSError as e:
                print(f"sets: {e}", file=sys.stderr)
                msg = tr("Không làm được, xem nhật ký")

            def finish():
                if after:
                    after(msg)
                else:
                    self.toasts.add_toast(Adw.Toast(title=msg, timeout=6))
                self._refresh_notes()
                return False
            GLib.idle_add(finish)
        threading.Thread(target=run, daemon=True).start()

    def _download_note(self, keys):
        """"Tải 6,2 MB" for the sets of keys not on the computer yet, "Cần mạng để tải" offline, "" otherwise."""
        keys = [k for k in keys if not download.here(k)]
        if not keys:
            return ""
        if self.online is False:
            return tr("Cần mạng để tải")
        n = download.to_download(keys, self.manifest["sets"]) if self.manifest else None
        return tr("Tải {size} MB").format(size=megabytes(n)) if n else ""

    def _note(self, widget, setter, keys):
        """A label that says what picking this downloads, now and once the manifest comes."""
        if keys:
            self.notes.append((widget, setter, keys))
        self._show_note(widget, setter, keys)
        return widget

    def _show_note(self, widget, setter, keys):
        text = self._download_note(keys) if keys else ""
        setter(text)
        widget.set_visible(bool(text))

    def _dirty_text(self):
        """Có thay đổi chưa áp dụng, and what Áp dụng downloads."""
        note = self._download_note(download.wanted(self.mods, self._sel()))
        return tr("Có thay đổi chưa áp dụng") + (" · " + note if note else "")

    def _look(self):
        """The look chosen, as the engine gets it: every part with all its options."""
        return {"preset": self.state["preset"], "variant": self.state["variant"], "modules": self._sel()}

    def _data(self):
        """The look chosen, as engine.py apply gets it. follow: the parts picked here since the last apply, which the
        look sets even when they were changed by hand (engine.by_hand)."""
        p = self.presets.get(self.state["preset"] or "", {})
        restore = bool(p.get("restore")) and not self.state["edited"]
        return {"schema": 1, "preset": self.state["preset"], "restore": restore, "variant": self.state["variant"],
                "modules": self._sel(), **({"pins": self.state["pins"]} if self.state.get("pins") else {}),
                "auto": None if restore else self.state.get("auto"),
                "follow": [s for s in engine.HAND if s not in self._kept()]}

    def _kept(self):
        """The parts changed by hand that the look chosen here leaves as they are: not picked again since."""
        if not self.hand:
            return set()
        before = engine.on_screen(self.mods, self.applied)["modules"]
        now = self._sel()
        return {s for s in self.hand if before.get(s) == now.get(s)}

    def _check_hand(self):
        """Ask the engine which parts were changed by hand, and say so (design 7.16)."""
        before = set(self.hand)
        self.hand = {} if self.locked else engine.by_hand()
        names = [SLOT_INFO[s][0] for s in engine.HAND if s in self.hand]
        if names:
            listed = listing(names)
            these = tr("phần đó") if len(names) == 1 else tr("các phần đó")
            self.hand_banner.set_title(tr("Bạn đã tự đổi {listed} ngoài CaramOS Looks. Đổi phần khác ở đây thì {these} "
                                          "vẫn giữ nguyên.").format(listed=listed, these=these))
        self.hand_banner.set_revealed(bool(names))
        self._refresh_sidebar()
        if set(self.hand) != before and self.sidebar.get_selected_row() is not None:
            self._rerender()  # the page lists the parts too

    def _follow_look(self):
        """"Theo kiểu": the parts changed by hand back to the look's own."""
        if self.applying or self.locked:
            return
        self.hand_banner.set_revealed(False)
        data = {**self._data(), "follow": list(engine.HAND)}

        def done(code, _err):
            if code == 0:
                self._applied_toast()
            elif code == engine.MISSING_FILE:
                self.toasts.add_toast(Adw.Toast(title=tr("CaramOS Looks thiếu tệp. Bạn cài lại CaramOS Looks rồi thử lại."), timeout=8))
            else:
                self._failed(tr("Không áp dụng được"), _err)
            self._check_hand()
            self._sync_buttons()
        self._run_engine(["apply"], json.dumps(data, ensure_ascii=False), tr("Đang áp dụng…"), done)

    def _changed(self):
        self.state["edited"] = True
        # Back to the look in use (a part picked, then the one before it again): nothing to apply, as for a file of
        # the look in use (_open_file). Parts changed by hand would change back.
        self.dirty = self._needs_apply()
        if not self.dirty:
            self.state["edited"] = self._initial_state()["edited"]
        self._refresh_sidebar()
        self._schedule_auto()

    def _schedule_auto(self):
        """Apply by itself AUTO_APPLY_MS after the last change; not what has to be downloaded first (Áp dụng shows its
        size), not a look an admin locked. While one applies, the timer waits for it (_auto_apply)."""
        if self.auto_timer:
            GLib.source_remove(self.auto_timer)
            self.auto_timer = 0
        # Owner's review (17/12): a change made while "Giữ giao diện này?" counts down waits for the answer; applied
        # then, it kept the risky look without anyone pressing Giữ. Giữ applies it (_keep); Quay lại drops it.
        if self.dirty and not self.locked and not self.keep_timer and self._new_since() and not self._missing_sets():
            self.auto_timer = GLib.timeout_add(AUTO_APPLY_MS, self._auto_apply)
        self._sync_buttons()
        if not self.applying:
            self.status.set_label(self._dirty_text() if self._waits_for_button() else "")

    def _new_since(self):
        """Whether something was picked here since the last apply. A part changed by hand (a wallpaper of the person's own)
        stays changed after it, so _needs_apply() stays true: without this one move of a slider applied without end."""
        data = self._data()
        return not engine.same_on_screen(self.mods, data, self.applied) or data["auto"] != autodark.settings(engine.CONF)

    def _missing_sets(self):
        """The sets of the look picked that are not on the computer yet. Those that are here need no network: up to
        CaramOS 1.7.0.2 a look with any set of ours (CaramOS's own, macOS, Windows...) waited for "Áp dụng" at every
        change, and a slider moved in it seemed to do nothing."""
        return [k for k in download.wanted(self.mods, self._sel()) if not download.here(k)]

    def _waits_for_button(self):
        """Owner (17/12), UX review: a change applies by itself, yet "Áp dụng" stayed in the header and "Có thay đổi
        chưa áp dụng" flashed for the wait. They show only when a change waits for the button: what has to be
        downloaded first, an apply that failed, a file opened, a look an admin locked; not while the change is about
        to apply by itself or applies so, nor while "Giữ giao diện này?" asks (Giữ applies it)."""
        return self.dirty and not self.auto_timer and not self.auto_applying and not self.keep_timer

    def _auto_apply(self):
        self.auto_timer = 0
        if self.applying:  # the change waits: _apply's done applies what is chosen then
            return False
        if self.dirty and not self.locked:
            self.auto_applying = True
            self._apply(None)
        return False

    def _needs_apply(self):
        """Parts changed by hand would change back; a picture of the user's own that is gone (engine.picture_gone)
        shows as the look's wallpaper, which is not on the screen yet; parts still waiting for their sets (a look
        picked with no network, engine.missing_parts) come with Áp dụng."""
        active = self._active_record()
        return bool(self.hand) or engine.picture_gone(active) is not None or bool(active.get("missing")) or \
            not engine.same_on_screen(self.mods, self._data(), active) or \
            self._data()["auto"] != autodark.settings(engine.CONF)

    def _sync_buttons(self):
        self.apply_btn.set_visible(self._waits_for_button())
        self.apply_btn.set_sensitive(self.dirty and not self.applying and not self.locked)
        self.variant_box.set_sensitive(not self.locked)
        self.undo_btn.set_sensitive(bool(engine.history()) and not self.applying and not self.locked)
        for name in ("open-look", "restore-own"):
            self.actions[name].set_enabled(not self.applying and not self.locked)

    def _reload_state(self):
        """What the engine applied (after Hoàn tác, a different look than the one on screen)."""
        self.state = self._initial_state()
        self.applied = self._look()
        self.dirty = False
        self._check_hand()
        self._refresh_sidebar()
        self._rerender()

    def _on_active_changed(self, *_args):
        if self.active_timer:
            GLib.source_remove(self.active_timer)
        self.active_timer = GLib.timeout_add(500, self._follow_active)  # the engine writes it in more than one go

    def _follow_active(self):
        """active.json changed: if not by this window, show the look now on screen. Changes not applied yet stay,
        to be applied over it; nothing changes while the window applies or asks "Giữ giao diện này?"."""
        self.active_timer = 0
        if self.applying or self.keep_timer:
            return False
        if engine.applying():
            # active.json comes first, the settings after (dark mode from Control Center, a look from the command
            # line): checked now, the icons, pointer and wallpaper not set yet read as "Bạn tự đổi" (round 3).
            self.active_timer = GLib.timeout_add(500, self._follow_active)
            return False
        try:
            now = engine.on_screen(self.mods, engine.as_shown(json.loads(engine.ACTIVE.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            return False  # half written: another change event comes
        if now != engine.on_screen(self.mods, self.applied):
            if self.dirty:
                self.applied = now
            else:
                self._reload_state()
        self._sync_buttons()
        return False

    def _refresh_sidebar(self):
        sel = self._sel()
        i = 0
        while (row := self.sidebar.get_row_at_index(i)) is not None:
            if row.key == "presets":
                p = self.presets.get(self.state["preset"])
                name = bare(pick(p["name"])) if p else ""
                set_side_line(row, name + (tr(" (đã chỉnh)") if self.state["edited"] else ""))
            elif row.key == "machine":
                look, _locked = engine.system_look()
                set_side_line(row, self._name_of(look) if look else "")
            elif row.key in self._kept():
                set_side_line(row, tr("Bạn tự đổi"))
            else:
                set_side_line(row, self._part_line(row.key, sel))
            i += 1
        self._sync_variant()

    def _variant_switcher(self):
        """Owner (17/12), UX review: Sáng, Tối and Tự động were only on Chọn nhanh. The window's header has them on
        every page, the same choice as there (_pick_variant); _sync_variant shows what the look has."""
        box = Gtk.Box(css_classes=["linked"], valign=Gtk.Align.CENTER)
        self.variant_buttons, self.syncing_variant, first = {}, False, None
        for v, name in (("light", tr("Sáng")), ("dark", tr("Tối")), ("auto", tr("Tự động"))):
            b = Gtk.ToggleButton(label=name, group=first)
            first = first or b
            b.connect("toggled", self._on_variant_button, v)
            box.append(b)
            self.variant_buttons[v] = b
        self.variant_box = box
        return box

    def _on_variant_button(self, button, v):
        if button.get_active() and not self.syncing_variant:
            self._pick_variant(button, v)

    def _sync_variant(self):
        """The header's Sáng, Tối, Tự động as the look has them now, without picking anything."""
        auto = self.state.get("auto")
        restore = bool(self.presets.get(self.state["preset"] or "", {}).get("restore")) and not self.state["edited"]
        self.syncing_variant = True
        try:
            self.variant_buttons["auto" if auto else self.state["variant"]].set_active(True)
        finally:
            self.syncing_variant = False
        # CaramOS cổ điển keeps CaramOS's own light and dark (Control Center), with no hours of its own.
        self.variant_buttons["auto"].set_sensitive(not restore)
        self.variant_buttons["auto"].set_tooltip_text(tr("Không dùng với CaramOS cổ điển") if restore else
                                                      self._auto_line(auto))

    def _part_line(self, key, sel):
        """A page's line in the sidebar (and on Chọn nhanh): its part's name (_summary), " (đã chỉnh)" after it when
        a part of the page is not as the look has it (Đặt lại phần này would change it). A taskbar no quick pick is
        says "Tùy chỉnh", once."""
        name = self._summary(key, sel[key])
        return name + ("" if name == tr("Tùy chỉnh") or self._is_reset(page_slots(key)) else tr(" (đã chỉnh)"))

    def _summary(self, slot, chosen):
        """What the sidebar shows for a part: the module's name, or its main value when the name says nothing."""
        m = self.mods[slot][chosen["use"]]
        if "blocks" in m and all(o["key"] in chosen for o in m["options"]):
            # the taskbar in blocks: the quick pick it is exactly, else "Tùy chỉnh" (design, section 5)
            # Owner (18/12): styles only on Chọn nhanh. Where the bar is, and its strip when it has one.
            o = next(o for o in m["options"] if o["key"] == "position")
            where = next((pick(c["label"]) for c in o["choices"] if c["value"] == chosen["position"]), "")
            return where + (" · " + tr("Một thanh liền") if chosen.get("joined") else "")
        name = pick(m["name"])
        if slot == "wallpaper":
            if engine.solid_colour(chosen.get("file")):
                return tr("Màu trơn")
            if chosen.get("file") == engine.DAILY:
                return tr("Việt Nam mỗi ngày")
            if any(str(path) == chosen.get("file") for path, _t in engine.os_wallpapers()):
                return OS_WALLPAPER_NAMES[pathlib.Path(chosen["file"]).name]
            return "CaramOS" if chosen.get("file") == "caramos" else tr(pathlib.Path(chosen.get("file", "")).stem)
        opts = m.get("options", [])
        if m.get("summary"):  # the option that names the part (the top bar's style, not where its clock sits)
            o = next(o for o in opts if o["key"] == m["summary"])
            value = chosen.get(o["key"], o.get("default"))
            return next((pick(c["label"]) for c in o["choices"] if c["value"] == value), name)
        if name.lower() != SLOT_INFO[slot][0].lower() and not any(o["type"] == "image" for o in opts):
            return name
        for o in sorted(opts, key=lambda o: o["type"] != "image"):
            if o["type"] in ("choice", "image"):
                value = shown_value(o, chosen.get(o["key"]))
                return own_in_use(o, value) or \
                    next((pick(c["label"]) for c in o["choices"] if c["value"] == value), name)
        return tr("Có")

    # ------------------------------------------------------------ pages
    def _on_sidebar_key(self, _keys, keyval, _code, state):
        if keyval not in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_KP_Tab):
            return False
        if keyval == Gdk.KEY_ISO_Left_Tab or state & Gdk.ModifierType.SHIFT_MASK:
            self.side_header.child_focus(Gtk.DirectionType.TAB_BACKWARD)
        else:
            self.page_box.child_focus(Gtk.DirectionType.TAB_FORWARD)
        return True

    def show_page(self, key):
        """caramos-customize --page KEY: that page of the sidebar, also on a narrow window. -> whether there is one.
        A part shown on another's page (PAGE_SLOTS: Hôm nay on Ngày giờ) opens that page."""
        key = next((k for k, slots in PAGE_SLOTS.items() if key in slots), key)
        i = 0
        while (row := self.sidebar.get_row_at_index(i)) is not None:
            if row.key == key:
                self.sidebar.select_row(row)
                self.split.set_show_content(True)
                return True
            i += 1
        return False

    @staticmethod
    def _all(widget, cls):
        """Every cls inside widget, in the order they are drawn."""
        out, todo = [], [widget]
        while todo:
            w = todo.pop(0)
            if isinstance(w, cls):
                out.append(w)
            child = w.get_first_child()
            kids = []
            while child is not None:
                kids.append(child)
                child = child.get_next_sibling()
            todo = kids + todo
        return out

    def _page_state(self):
        """Where the page shown is scrolled to and which of its folds are open: owner (17/12), once a change applied,
        the page came back at its top with "Nâng cao" folded, so they scrolled down and opened it again each time."""
        old = self.toasts.get_child()
        if old is None:
            return None
        scrolled = self._all(old, Gtk.ScrolledWindow)
        return {"y": scrolled[0].get_vadjustment().get_value() if scrolled else 0,
                "open": [e.get_expanded() for e in self._all(old, Adw.ExpanderRow)]}

    def _keep_state(self, page, state):
        """The page drawn again (_rerender) as it was: the same folds open, scrolled as far (once it has its size)."""
        for e, was in zip(self._all(page, Adw.ExpanderRow), state["open"]):
            e.set_expanded(was)
        scrolled = self._all(page, Gtk.ScrolledWindow)
        if not scrolled or not state["y"]:
            return
        adj = scrolled[0].get_vadjustment()
        tries = [0]

        def scroll():
            tries[0] += 1
            if adj.get_upper() - adj.get_page_size() >= state["y"] or tries[0] > 20:
                adj.set_value(min(state["y"], max(0, adj.get_upper() - adj.get_page_size())))
                return False
            return True  # not laid out yet: its height is not there to scroll to
        GLib.timeout_add(15, scroll)

    def _on_page(self, box, row):
        if row is None:
            return
        state = self._page_state() if row.key == getattr(self, "current", None) else None
        page = Adw.PreferencesPage()
        self._widen(page)
        if row.key == "presets":
            self._presets_page(page)
            self.content_page.set_title(tr("Chọn nhanh"))
        elif row.key == "machine":
            self._machine_page(page)
            self.content_page.set_title(tr("Mọi tài khoản"))
        else:
            slots = page_slots(row.key)
            for slot in slots:
                self._slot_page(page, slot, SLOT_INFO[slot][0] if len(slots) > 1 else None)
            title = PAGE_TITLES.get(row.key, SLOT_INFO[row.key][0])
            page.add(self._reset_group(slots, title))
            self.content_page.set_title(title)
        if self.locked and row.key != "machine":
            self._lock_page(page)
        # Not on Mọi tài khoản: an admin's password still changes everything there (its own words say so).
        self.lock_banner.set_revealed(self.locked and row.key != "machine")
        self.toasts.set_child(page)
        self.current = row.key
        if state:
            self._keep_state(page, state)

    @staticmethod
    def _widen(page):
        """Adw.PreferencesPage keeps its groups in an Adw.Clamp of 600 px, with no property to change it: that clamp
        gets CONTENT_WIDTH. True when it was found (libadwaita 1.5 has it in the page's template)."""
        todo = [page]
        while todo:
            w = todo.pop()
            if isinstance(w, Adw.Clamp):
                w.set_maximum_size(CONTENT_WIDTH)
                w.set_tightening_threshold(TIGHTENING_WIDTH)
                return True
            child = w.get_first_child()
            while child is not None:
                todo.append(child)
                child = child.get_next_sibling()
        return False

    def _lock_page(self, page):
        """A look an admin locked for every account: the page shows it, and nothing on it can be picked (it could not
        be applied). Hiệu ứng chuyển động stays: it is of this machine and this account, not of the look."""
        def walk(w):
            while w is not None:
                if isinstance(w, Adw.PreferencesGroup):
                    w.set_sensitive(w is self.motion_group)
                else:
                    walk(w.get_first_child())
                w = w.get_next_sibling()
        walk(page.get_first_child())

    def _rerender(self):
        row = self.sidebar.get_selected_row()
        self._on_page(self.sidebar, row)

    def _presets_page(self, page):
        g = Adw.PreferencesGroup(title=tr("Chọn giao diện quen thuộc"),
                                 description=tr("Bấm vào một giao diện để chọn sẵn mọi phần cho giống. Sau đó bạn vẫn chỉnh "
                                                "riêng từng phần được, ví dụ dùng giao diện Windows nhưng bật "
                                                "thêm Thanh trên."))
        first = None
        base = {}
        for pid, p in self.presets.items():
            stem = pid.rsplit("-", 1)[0] if pid.endswith(("-light", "-dark")) else pid
            base.setdefault(stem, p)
        # The new CaramOS look first, the others A to Z, CaramOS cổ điển last (owner, 22/12).
        for stem, p in sorted(base.items(), key=lambda sp: (sp[0] != "caramos", sp[0] == engine.CLASSIC)):
            check = Gtk.CheckButton(group=first, valign=Gtk.Align.CENTER)
            first = first or check
            cur = (self.state["preset"] or "").rsplit("-", 1)[0] if (self.state["preset"] or "").endswith(("-light", "-dark")) else self.state["preset"]
            check.set_active(stem == cur)
            row = Adw.ActionRow(title=bare(pick(p["name"])), activatable_widget=check)
            # On Xfce a look has no Hôm nay and no Control Center of its own: its line says what it does there.
            row.set_subtitle(pick(p.get("summary_xfce") if XFCE and p.get("summary_xfce") else p.get("summary", "")))
            row.add_prefix(check)
            pv = self.presets.get(engine.preset_for(stem, self.state["variant"]) or "", p)
            note = Gtk.Label(css_classes=["caption", "download-note"], valign=Gtk.Align.CENTER)
            row.add_suffix(self._note(note, note.set_label, [] if pv.get("restore") else download.wanted(
                self.mods, engine.resolve(self.mods, pv["modules"], pv["variant"]))))
            check.connect("toggled", self._pick_preset, stem)
            g.add(row)
        page.add(g)
        g2 = Adw.PreferencesGroup(title=tr("Sáng hay tối"))
        first = None
        auto = self.state.get("auto")
        restore = bool(self.presets.get(self.state["preset"] or "", {}).get("restore")) and not self.state["edited"]
        for v, name in (("light", tr("Sáng")), ("dark", tr("Tối")), ("auto", tr("Tự động"))):
            on = bool(auto) if v == "auto" else not auto and self.state["variant"] == v
            check = Gtk.CheckButton(group=first, valign=Gtk.Align.CENTER, active=on)
            first = first or check
            row = Adw.ActionRow(title=name, activatable_widget=check)
            row.add_prefix(check)
            if v == "auto":
                # CaramOS cổ điển keeps CaramOS's own light and dark (Control Center), with no hours of its own.
                row.set_sensitive(not restore)
                row.set_subtitle(tr("Không dùng với CaramOS cổ điển") if restore else self._auto_line(auto))
            check.connect("toggled", self._pick_variant, v)
            g2.add(row)
        if auto:
            for key, title, hours, sun in (("dark", tr("Tối từ"), autodark.DARK_HOURS, tr("Khi mặt trời lặn")),
                                           ("light", tr("Sáng từ"), autodark.LIGHT_HOURS, tr("Khi mặt trời mọc"))):
                row = Adw.ComboRow(title=title, model=Gtk.StringList.new([sun if h == autodark.SUN else h
                                                                           for h in hours]))
                row.set_selected(hours.index(auto[key]))
                row.connect("notify::selected", lambda r, _p, k=key, hs=hours: self._pick_hour(k, hs[r.get_selected()]))
                g2.add(row)
        page.add(g2)
        sel = self._sel()
        g3 = Adw.PreferencesGroup(title=tr("Từng phần đang chọn"),
                                  description=tr("Bấm vào một phần để đổi riêng phần đó."))
        for i, key in enumerate(PAGES):
            if key == "presets":
                continue
            row = Adw.ActionRow(title=PAGE_TITLES.get(key, SLOT_INFO[key][0]), activatable=True, css_classes=["part-row"])
            row.add_prefix(Gtk.Image(icon_name=SLOT_INFO[key][1]))
            row.add_suffix(Gtk.Label(label=tr("Bạn tự đổi") if key in self._kept() else self._part_line(key, sel),
                                     css_classes=["dim-label"]))
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.connect("activated", lambda _r, n=i: self.sidebar.select_row(self.sidebar.get_row_at_index(n)))
            g3.add(row)
        page.add(g3)

    def _pick_preset(self, check, stem):
        if not check.get_active():
            return
        pid = engine.preset_for(stem, self.state["variant"]) or stem
        p = self.presets[pid]
        self.state.update(preset=pid, variant=p["variant"], modules=json.loads(json.dumps(p["modules"])), pins=p.get("pins"))
        if p.get("restore"):
            self.state["auto"] = None  # CaramOS cổ điển: CaramOS's own light and dark
        elif self.state.get("auto"):
            v = autodark.now_and_next(self.state["auto"])[0]
            if v != self.state["variant"] and engine.preset_for(stem, v):
                p = self.presets[engine.preset_for(stem, v)]
                self.state.update(preset=p["id"], variant=v, modules=json.loads(json.dumps(p["modules"])),
                                  pins=p.get("pins"))
        self._changed()
        self.state["edited"] = False
        self._refresh_sidebar()
        GLib.idle_add(self._rerender)

    @staticmethod
    def _auto_line(auto):
        """"Hôm nay sáng từ 06:12, tối từ 17:41" (autodark.today)."""
        light, dark = autodark.today(auto or autodark.DEFAULT)
        return tr("Hôm nay sáng từ {light}, tối từ {dark}").format(light=light, dark=dark)

    def _pick_hour(self, key, hour):
        if self.state["auto"].get(key) == hour:
            return
        self.state["auto"] = {**self.state["auto"], key: hour}
        self._pick_variant(None, "auto")

    def _pick_variant(self, check, v):
        """Sáng, Tối, or "Tự động" (autodark.py): the variant the hour wants now, the other one when it turns."""
        if check is not None and not check.get_active():
            return
        auto = (self.state.get("auto") or dict(autodark.DEFAULT)) if v == "auto" else None
        was = self.state.get("auto")
        self.state["auto"] = auto
        if auto:
            v = autodark.now_and_next(auto)[0]
        if self.state["variant"] == v and bool(auto) == bool(was) and check is not None:
            return
        if self.state["variant"] != v:
            self.state.update(engine.with_variant(self.mods, self.state, v))
        edited = self.state["edited"]
        self._changed()
        self.state["edited"] = edited
        self._refresh_sidebar()
        GLib.idle_add(self._rerender)

    def _slot_page(self, page, slot, heading=None):
        """The groups of a part. heading: its name over them, on a page of more than one part (PAGE_SLOTS)."""
        sel = self._sel()[slot]
        mods = self.mods[slot]
        if "blocks" in mods.get(sel["use"], {}):
            return self._taskbar_page(page, slot, sel)
        other = engine.switched(mods)
        if any("preview_icons" in m or "preview_cursor" in m for m in mods.values()):
            page.add(self._preview_group(slot, mods, sel["use"]))
        elif other:
            # Owner (17/12): the top bar and Hôm nay are on or off, not "Không có" or one style; off keeps what was set
            g = Adw.PreferencesGroup(title=heading or "")
            heading = None
            on = sel["use"] != "none"
            row = Adw.SwitchRow(title=tr("Hiện {name}").format(name=pick(mods[other]["name"]).lower()),
                                subtitle=pick(mods[other].get("description", "")), active=on)
            row.connect("notify::active", lambda r, _p: self._switch_part(slot, other, r.get_active()))
            if slot == "topbar" and self._sel()["taskbar"].get("position") == "top":
                g.set_description(tr("Thanh tác vụ đang ở mép trên nên không có Thanh trên. Bật Thanh trên thì thanh "
                                     "tác vụ chuyển xuống mép dưới."))
            g.add(row)
            page.add(g)
            if not on:  # its options as they were, greyed until it is on again
                sel = sel.get(engine.OFF) or sel.get("under") or \
                    engine.resolve(self.mods, {slot: {"use": other}}, self.state["variant"])[slot]
        elif len(mods) > 1 and not (XFCE and slot in engine.XFCE_NO_STYLES):
            g = Adw.PreferencesGroup(title=heading or tr("Kiểu"))
            heading = None  # said once, over the first group
            if slot == "topbar" and self._sel()["taskbar"].get("position") == "top":
                g.set_description(tr("Thanh tác vụ đang ở mép trên nên không có Thanh trên. Chọn một Thanh trên thì "
                                     "thanh tác vụ chuyển xuống mép dưới."))
            first = None
            for mid, m in mods.items():
                if m.get("hidden") and mid != sel["use"]:
                    continue  # "hidden": not a style to pick (the taskbar in blocks, until its own page)
                check = Gtk.CheckButton(group=first, valign=Gtk.Align.CENTER, active=mid == sel["use"])
                first = first or check
                # "description_xfce": what the style is on Xfce, where it is not what its name says (Whisker's grid)
                about = (XFCE and engine.xfce_description(m)) or m.get("description", "")
                row = Adw.ActionRow(title=pick(m["name"]), subtitle=pick(about),
                                    activatable_widget=check)
                row.add_prefix(check)
                if slot in ("icons", "cursor", "windows"):
                    note = Gtk.Label(css_classes=["caption", "download-note"], valign=Gtk.Align.CENTER)
                    row.add_suffix(self._note(note, note.set_label, download.module_sets(slot, m)))
                check.connect("toggled", self._pick_module, slot, mid)
                g.add(row)
            page.add(g)
        m = mods[sel["use"]]
        # On Xfce neither the options nor the choices marked "xfce": false (engine.xfce_options keeps them at their defaults).
        opts = [engine.xfce_option(o) if XFCE else o for o in engine.module_options(m)
                if not (XFCE and engine.xfce_off(o)) and not o.get("hidden")]  # "hidden": a preset's alone
        basic = [o for o in opts if not o.get("advanced")]
        adv = [o for o in opts if o.get("advanced")]
        if basic and m.get("sections"):
            # Owner (18/12): the top bar set out as the taskbar, in blocks: "Cả thanh", then each block with what is in
            # it ("sections", an option's "section"); a part said once over the first group
            for sec in m["sections"]:
                these = [o for o in basic if o.get("section") == sec["id"]]
                if not these:
                    continue
                title = pick(sec["title"])
                g = Adw.PreferencesGroup(title=f"{heading} · {title}" if heading else title,
                                         description=pick(sec.get("description", "")))
                heading = None
                for o in these:
                    g.add(self._off(self._applying(self._option_row(slot, o, sel[o["key"]]), o, opts, sel), slot, o))
                page.add(g)
        elif basic:
            styles = len(mods) > 1 and not (XFCE and slot in engine.XFCE_NO_STYLES)
            g = Adw.PreferencesGroup(title=heading or (tr("Tùy chỉnh") if styles else ""))
            for o in basic:
                g.add(self._off(self._applying(self._option_row(slot, o, sel[o["key"]]), o, opts, sel), slot, o))
            page.add(g)
        if slot == "windows":
            page.add(self._motion_group())
        own_logo = slot == "start-button" and any(c.get("custom") for o in opts for c in o.get("choices", []))
        if adv or own_logo:
            g = Adw.PreferencesGroup()
            exp = Adw.ExpanderRow(title=tr("Nâng cao"))
            for o in adv:
                exp.add_row(self._off(self._applying(self._option_row(slot, o, sel[o["key"]]), o, opts, sel), slot, o))
            if own_logo:
                exp.add_row(self._own_logo_row())
            g.add(exp)
            page.add(g)
        if not opts and len(mods) <= 1 and slot != "windows":
            g = Adw.PreferencesGroup(description=tr("Phần này không có gì để chỉnh."))
            page.add(g)

    # ------------------------------------------------------------ the taskbar in blocks
    def _taskbar_page(self, page, slot, sel):
        """The taskbar in three blocks (docs/superpowers/specs/2026-12-17-taskbar-blocks-design.md, section 5): Chọn
        nhanh fills in the whole bar, then Cả thanh and a fold for each block (Start, Ứng dụng, Khay), set alike. Owner
        (17/12): "mỗi cái là 1 cục riêng, mỗi cái cài như nhau thôi". What does nothing as it is now is greyed, with
        why; nothing is hidden."""
        m = self.mods[slot][sel["use"]]
        opts = [engine.xfce_option(o) if XFCE else o for o in engine.module_options(m) if not o.get("hidden")]
        # Owner (18/12): "việc setup nhanh chỉ là ở cái Chọn nhanh duy nhất thôi": no styles on this page. The bar's
        # own background (a strip behind the blocks) is a block of its own, Nền thanh, so nothing greys out here.
        whole = [o for o in opts if not o.get("block") and o["key"] not in STRIP_KEYS + ("joined",)]
        # Owner (18/12): "cái chỗ cả thanh nên cho thu lại mở ra". A fold of its own, open at first, its subtitle what
        # the bar is (where, joined); _keep_state keeps it as the user left it when the page is drawn again.
        g = Adw.PreferencesGroup()
        said = []
        for key in ("position",):
            o = next((o for o in whole if o["key"] == key), None)
            if o:
                said += [pick(c["label"]) for c in o.get("choices", []) if c["value"] == sel.get(key)]
        fold = Adw.ExpanderRow(title=tr("Cả thanh"), subtitle=" · ".join(said), expanded=True)
        for o in whole:
            if not o.get("advanced"):
                fold.add_row(self._block_row(slot, o, opts, sel))
        adv = [o for o in whole if o.get("advanced")]
        if adv:
            exp = Adw.ExpanderRow(title=tr("Nâng cao"))
            for o in adv:
                exp.add_row(self._block_row(slot, o, opts, sel))
            fold.add_row(exp)
        g.add(fold)
        page.add(g)
        g = Adw.PreferencesGroup(title=tr("Các khối"))
        g.add(self._strip_fold(slot, opts, sel))
        shared = engine.shared_place(self.mods, sel)  # the taskbar's options (not the whole look: every block "shared")
        top = engine.blocks_on_top(self.mods, self._sel())
        for b in m["blocks"]:
            mine = [o for o in opts if o.get("block") == b]
            place = next((o for o in mine if o["key"] == f"{b}_place"), None)
            where = next((pick(c["label"]) for c in place["choices"] if c["value"] == sel[place["key"]]), "") \
                if place else ""
            exp = Adw.ExpanderRow(title=BLOCK_NAMES[b], subtitle=tr("Đang ở Thanh trên") if b in top else where)
            why = None
            if b in top:
                # The top bar holds it (design, section 4): its look is the top bar's there, its place too; shown,
                # greyed with why, and a way back.
                why = tr("Đang ở Thanh trên: chỉnh ở trang Thanh trên")
                back = Adw.ActionRow(title=tr("Đưa về thanh dưới"),
                                     subtitle=pick(next(o["label"] for o in self.mods["topbar"][self._sel()["topbar"][
                                         "use"]]["options"] if o["key"] == top[b])) + ": " + tr("Tắt"))
                button = Gtk.Button(label=tr("Đưa về"), valign=Gtk.Align.CENTER)
                button.connect("clicked", lambda _b, k=top[b]: self._bring_down(k))
                back.add_suffix(button)
                back.set_activatable_widget(button)
                exp.add_row(back)
            elif b in shared:  # sharing a zone with a block before it: its background, the first one's
                why = tr("{first} và {second} đang chung một chỗ nên dùng chung nền").format(
                    first=BLOCK_NAMES[shared[b]], second=BLOCK_NAMES[b])
            for o in mine:
                if o.get("advanced"):
                    continue
                if o["key"] == "today_place":  # Hôm nay's switch, then where it goes
                    exp.add_row(self._today_row())
                if o["key"] == "start_icon" and b not in top:
                    exp.add_row(self._start_size_row(slot, o, opts, sel))
                    continue
                src = self._shared_option(b, o, opts, shared) if b not in top else None
                row = self._block_row(slot, src or o, opts, sel)
                if src:
                    # Owner (18/12): the apps' colour, transparency and corners greyed while sharing Start's zone.
                    # Live here too: they show and set the first block's, the one look of the zone.
                    row.set_title(pick(o["label"]))
                if src and row.get_sensitive():  # greyed for its own why (no colour yet): that why stays
                    self._say_why(row, tr("Dùng chung với khối {first}, vì đang chung một chỗ").format(
                        first=BLOCK_NAMES[shared[b]]))
                elif b in top and o["key"] not in ON_TOP_STAYS and row.get_sensitive():
                    row.set_sensitive(False)
                    self._say_why(row, why)
                elif why and b not in top and o["key"] == f"{b}_place" and row.get_sensitive():
                    row.set_subtitle(why)
                elif why and not src and b not in top and o["key"].removeprefix(f"{b}_") in BLOCK_LOOK:
                    row.set_sensitive(False)
                    self._say_why(row, why)
                elif o["key"] == "today_place" and self._sel()["today"]["use"] == "none":
                    row.set_sensitive(False)
                    self._say_why(row, tr("Chỉ dùng khi bật {name}").format(name=pick(
                        self.mods["today"][engine.switched(self.mods["today"])]["name"])))
                exp.add_row(row)
            if b == "tray":  # what the tray shows is the page Khay và trạng thái's: said there once, not twice
                link = Adw.ActionRow(title=tr("Biểu tượng trong khay, số % pin"),
                                     subtitle=tr("Chỉnh ở trang {page}").format(page=SLOT_INFO["status"][0]),
                                     activatable=True)
                link.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
                link.connect("activated", lambda _r: self.show_page("status"))
                exp.add_row(link)
            more = [o for o in mine if o.get("advanced")]
            if more:
                inner = Adw.ExpanderRow(title=tr("Nâng cao"))
                for o in more:
                    src = self._shared_option(b, o, opts, shared) if b not in top else None
                    row = self._block_row(slot, src or o, opts, sel)
                    if src:
                        row.set_title(pick(o["label"]))
                    if src and row.get_sensitive():
                        self._say_why(row, tr("Dùng chung với khối {first}, vì đang chung một chỗ").format(
                            first=BLOCK_NAMES[shared[b]]))
                    elif why and not src and (b in top or o["key"].removeprefix(f"{b}_") in BLOCK_LOOK):
                        row.set_sensitive(False)
                        self._say_why(row, why)
                    inner.add_row(row)
                exp.add_row(inner)
            g.add(exp)
        page.add(g)

    @staticmethod
    def _say_why(row, why):
        """A greyed row's one line of why: its subtitle; a colour's row, which has none, its line under the name
        (_swatch_row) and its tooltip."""
        if hasattr(row, "set_subtitle"):
            row.set_subtitle(why)
            return
        row.set_tooltip_text(why)
        if getattr(row, "why", None) is not None:
            row.why.set_label(why)
            row.why.set_visible(True)

    def _strip_fold(self, slot, opts, sel):
        """Nền thanh: the strip behind the blocks, a block like Start, Ứng dụng and Khay. Its switch first; its colour,
        transparency, corners, outline and glass show only while it is on (owner 18/12: nothing greys out because of
        a style). Turning it on or off shows or hides them at once."""
        joined = next(o for o in opts if o["key"] == "joined")
        exp = Adw.ExpanderRow(title=tr("Nền thanh"),
                              subtitle=tr("Một thanh liền phía sau các khối") if sel.get("joined") else tr("Không có"))
        switch = self._block_row(slot, joined, opts, sel)
        exp.add_row(switch)
        rows = [self._block_row(slot, o, opts, sel) for o in opts if o["key"] in STRIP_KEYS and not o.get("advanced")]
        adv = [o for o in opts if o["key"] in STRIP_KEYS and o.get("advanced")]
        if adv:
            more = Adw.ExpanderRow(title=tr("Nâng cao"))
            for o in adv:
                more.add_row(self._block_row(slot, o, opts, sel))
            rows.append(more)
        for r in rows:
            exp.add_row(r)
            r.set_visible(bool(sel.get("joined")))

        def toggled(r, _p):
            on = r.get_active()
            for x in rows:
                x.set_visible(on)
            exp.set_subtitle(tr("Một thanh liền phía sau các khối") if on else tr("Không có"))
        switch.connect("notify::active", toggled)
        return exp

    def _block_row(self, slot, o, opts, sel):
        """An option of the taskbar in blocks: greyed with why when it does nothing now ("applies"), or on Xfce when
        Xfce cannot do it ("xfce": false, its "xfce_why"); never hidden (design, section 7)."""
        row = self._applying(self._option_row(slot, o, sel[o["key"]]), o, opts, sel)
        if XFCE and engine.xfce_off(o):
            row.set_sensitive(False)
            self._say_why(row, pick(o["xfce_why"]) if o.get("xfce_why") else tr("Xfce chưa có lựa chọn này"))
        return row

    def _start_size_row(self, slot, o, opts, sel):
        """Start's "Cỡ biểu tượng": the size it is drawn at. That is "Cỡ" of the page Nút Start, one setting for both
        (this row made the bar higher and left the picture as it was); the apps' size while Start stands among them; its
        own only with the account's own logo, which takes the size of its place on the bar."""
        look = self._sel()
        if engine.start_with_apps(look):
            row = self._block_row(slot, next(x for x in opts if x["key"] == "apps_icon"), opts, sel)
            self._say_why(row, tr("Dùng chung với khối {first}, vì đang chung một chỗ").format(first=BLOCK_NAMES["apps"]))
            return row
        start = look["start-button"]
        if start.get("icon") == "caramos":
            return self._block_row(slot, o, opts, sel)
        its = [engine.xfce_option(x) if XFCE else x
               for x in engine.module_options(self.mods["start-button"][start["use"]])]
        size = {**next(x for x in its if x["key"] == "size"), "label": o["label"]}
        return self._applying(self._option_row("start-button", size, start["size"]), size, its, start)

    @staticmethod
    def _shared_option(b, o, opts, shared):
        """The first block's option in place of this block's look option (BLOCK_LOOK) when they share a zone, else
        None: one look for the zone, set from either fold."""
        part = o["key"].removeprefix(f"{b}_")
        if b not in shared or part not in BLOCK_LOOK:
            return None
        return next((p for p in opts if p["key"] == f"{shared[b]}_{part}"), None)

    def _bring_down(self, key):
        """"Đưa về thanh dưới": the top bar lets the block go (its "start_here" or "tray_here" off)."""
        self._set("topbar", key, False)
        GLib.idle_add(self._rerender)

    def _today_row(self):
        """Hôm nay, in the tray's fold: the same switch as on Ngày giờ (the part "today"), one setting for both."""
        mods = self.mods["today"]
        other = engine.switched(mods)
        on = self._sel()["today"]["use"] != "none"
        row = Adw.SwitchRow(title=pick(mods[other]["name"]), subtitle=pick(mods[other].get("description", "")),
                            active=on)
        row.connect("notify::active", lambda r, _p: self._switch_part("today", other, r.get_active()))
        return row

    # ------------------------------------------------------------ Đặt lại phần này
    def _reset_base(self):
        """(the parts of the look picked, its name), what "Đặt lại phần này" goes back to; (None, None) without a look
        (a file's parts of its own): then a part's module with its defaults."""
        p = self.presets.get(self.state["preset"] or "")
        if not p:
            return None, None
        return (engine.own_modules(p["modules"]) if p.get("restore") else p["modules"]), bare(pick(p["name"]))

    def _reset_target(self, slot):
        """A part as "Đặt lại phần này" gives it back: the look's, or its module's defaults."""
        base, _name = self._reset_base()
        if base is None:
            base = {slot: {"use": self._sel()[slot]["use"]}}
        return engine.resolve(self.mods, base, self.state["variant"])[slot]

    def _is_reset(self, slots):
        sel = self._sel()
        return all(sel[s] == self._reset_target(s) for s in slots)

    def _reset_group(self, slots, title):
        """Owner (17/12), UX review: a way back from a part changed too far, at the foot of its page: the part as the
        look picked has it (both parts of Ngày giờ), the other parts as they are. Its toast has "Hoàn tác"."""
        _base, name = self._reset_base()
        done = self._is_reset(slots)
        if name:
            line = (tr("Đang giống {name}") if done else tr("Đặt lại như {name}")).format(name=name)
        else:
            line = tr("Đang là mặc định của phần này") if done else tr("Về mặc định của phần này")
        row = Adw.ActionRow(title=tr("Đặt lại phần này"), subtitle=line, use_markup=False)
        btn = Gtk.Button(label=tr("Đặt lại"), valign=Gtk.Align.CENTER, sensitive=not done)
        btn.connect("clicked", lambda _b: self._reset_part(slots, title))
        row.add_suffix(btn)
        row.set_activatable_widget(btn)
        g = Adw.PreferencesGroup()
        g.add(row)
        return g

    def _reset_part(self, slots, title):
        base, _name = self._reset_base()
        before = {s: json.loads(json.dumps(self.state["modules"].get(s))) for s in slots}
        edited = self.state["edited"]
        for s in slots:
            if base is None:
                self.state["modules"][s] = {"use": self._sel()[s]["use"]}
            elif s in base:
                self.state["modules"][s] = json.loads(json.dumps(base[s]))
            else:
                self.state["modules"].pop(s, None)
        self._hold_start()
        self._parts_changed(base is not None and engine.resolve(self.mods, base, self.state["variant"]) != self._sel()
                            or base is None and edited)
        toast = Adw.Toast(title=tr("Đã đặt lại {part}").format(part=title), button_label=tr("Hoàn tác"), timeout=8)
        toast.connect("button-clicked", lambda _t: self._unreset_part(before, edited))
        self.toasts.add_toast(toast)

    def _unreset_part(self, before, edited):
        """The toast's Hoàn tác: the parts as they were before "Đặt lại phần này"."""
        for s, chosen in before.items():
            if chosen is None:
                self.state["modules"].pop(s, None)
            else:
                self.state["modules"][s] = chosen
        self._hold_start()
        self._parts_changed(edited)

    def _parts_changed(self, edited):
        self._changed()
        self.state["edited"] = edited
        self._refresh_sidebar()
        GLib.idle_add(lambda: self._rerender() and False)

    def _motion_group(self):
        """Hiệu ứng chuyển động (design 7.21): of this machine, not of the look, so it stays when the look changes."""
        choice = motion.load().get("choice")
        choice = choice if choice in motion.CHOICES else "auto"
        m = motion.machine()
        level, reason = motion.auto_level(m)
        g = Adw.PreferencesGroup(title=tr("Hiệu ứng chuyển động"))
        subtitles = {"auto": motion.why(level, reason, m), "full": "",
                     "light": tr("Bỏ hiệu ứng mở, đóng, thu nhỏ cửa sổ"), "off": tr("Không có hiệu ứng nào")}
        first = None
        for c in motion.CHOICES:
            check = Gtk.CheckButton(group=first, valign=Gtk.Align.CENTER, active=c == choice)
            first = first or check
            row = Adw.ActionRow(title=motion.NAMES[c], subtitle=subtitles[c], activatable_widget=check)
            row.add_prefix(check)
            if c == "auto" and reason == "driver" and motion.DRIVER_CHECK.exists():
                btn = Gtk.Button(label=tr("Kiểm tra driver"), valign=Gtk.Align.CENTER)
                btn.connect("clicked", lambda _b: subprocess.Popen([str(motion.DRIVER_CHECK)], start_new_session=True))
                row.add_suffix(btn)
            check.connect("toggled", self._pick_motion, c)
            g.add(row)
        self.motion_group = g
        return g

    def _pick_motion(self, check, choice):
        if check.get_active():
            self._set_motion(choice, toast=True)

    def _set_motion(self, choice, toast=False, rerender=False):
        """motion.choose in a thread: a few gsettings calls. rerender: show the new choice after (it was not
        clicked on the page)."""
        def work():
            try:
                motion.choose(choice)
                ok = True
            except OSError as e:
                print(f"motion: {e}", file=sys.stderr)
                ok = False
            if toast or not ok:
                name = motion.NAMES[choice]
                if choice == "auto":
                    name += tr(" (mức {level})").format(level=motion.NAMES[motion.load().get('level', 'full')].lower())
                GLib.idle_add(lambda: self.toasts.add_toast(Adw.Toast(
                    title=tr("Hiệu ứng chuyển động: {name}").format(name=name) if ok else
                    tr("Không đổi được hiệu ứng chuyển động, xem nhật ký"))) and False)
            if rerender:
                GLib.idle_add(lambda: self._rerender() and False)
        threading.Thread(target=work, daemon=True).start()

    def _preview_group(self, slot, mods, current):
        g = Adw.PreferencesGroup(title=tr("Chọn bộ {part}").format(part=SLOT_INFO[slot][0].lower()))
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, min_children_per_line=1,
                           column_spacing=8, row_spacing=8, homogeneous=True)
        cards = []
        variant = self.state["variant"]
        for mid, m in mods.items():
            # vexpand set on the card: its strip's (below) stays inside it, or the page's cards grow to fill the window.
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["pick", "card"], vexpand=False)
            card.append(Gtk.Label(label=pick(m["name"]), xalign=0, css_classes=["heading"], margin_start=6,
                                  margin_top=4))
            if m.get("description"):
                card.append(Gtk.Label(label=pick(m["description"]), xalign=0, css_classes=["dim-label", "caption"],
                                      margin_start=6))
            note = Gtk.Label(xalign=0, css_classes=["caption", "download-note"], margin_start=6)
            card.append(self._note(note, note.set_label, download.module_sets(slot, m)))
            # At the foot of the card: the strips of a line stay level when one card has a download note.
            strip = Gtk.Box(spacing=10, css_classes=["strip"], margin_start=6, margin_bottom=6, margin_end=6,
                            vexpand=True, valign=Gtk.Align.END)
            # The caramos-* sets come only once a look uses them (download.py): until then, pictures made by
            # tools/previews.py stand in for them.
            pics = m["dir"] / "preview"
            if "preview_icons" in m and (pics / variant).is_dir():
                for name in m["preview_icons"]:
                    strip.append(Gtk.Image(paintable=Gdk.Texture.new_from_filename(str(pics / variant / f"{name}.png")),
                                           pixel_size=40))
            elif "preview_icons" in m:
                theme = Gtk.IconTheme.new()
                theme.set_theme_name(engine.by_variant(m["set"], variant))
                for name in m["preview_icons"]:
                    pt = theme.lookup_icon(name, None, 40, 1, Gtk.TextDirection.NONE, 0)
                    strip.append(Gtk.Image(paintable=pt, pixel_size=40))
            elif pics.is_dir():
                for name in POINTERS:
                    strip.append(Gtk.Image(paintable=Gdk.Texture.new_from_filename(str(pics / f"{name}.png")),
                                           pixel_size=32))
            else:
                for f in self._cursor_files(m["preview_cursor"]):
                    strip.append(Gtk.Image(paintable=Gdk.Texture.new_for_pixbuf(f), pixel_size=32))
            card.append(strip)
            cards.append((card, mid, pick(m["name"]), mid == current))

        def chosen(mid):
            if self.state["modules"].get(slot, {}).get("use") != mid:
                self.state["modules"][slot] = {"use": mid}
                self._changed()
        pick_flow(flow, cards, chosen)
        g.add(flow)
        return g

    @staticmethod
    def _cursor_files(theme):
        """The arrow, hand, text and wait pointers of a cursor theme, drawn from its X cursor files."""
        out = []
        for base in (pathlib.Path.home() / ".local/share/icons", pathlib.Path("/usr/share/icons")):
            d = base / theme / "cursors"
            if not d.is_dir():
                continue
            for name in POINTERS:
                pb = xcursor_pixbuf(d / name)
                if pb:
                    out.append(pb)
            break
        return out

    def _off(self, row, slot, o=None):
        """row, greyed out while its part is switched off (engine.switched): what was set waits there. "Ngày âm lịch"
        (Đồng hồ) greyed with why while it has no place (engine.lunar_unused)."""
        if engine.switched(self.mods[slot]) and self._sel()[slot]["use"] == "none":
            row.set_sensitive(False)
        why = slot == "clock" and o and o["key"] == "lunar" and engine.lunar_unused(self._sel())
        if slot == "start-button" and o and o["key"] == "size" and row.get_sensitive() and \
                engine.start_with_apps(self._sel()) and "start" not in engine.blocks_on_top(self.mods, self._sel()):
            why = tr("Đang bằng biểu tượng của khối {first}: chỉnh ở trang Thanh tác vụ").format(first=BLOCK_NAMES["apps"])
        if why:
            row.set_sensitive(False)
            row.set_subtitle(why)
        return row

    def _switch_part(self, slot, other, on):
        """A part shown as a switch (engine.switched) on or off. Off keeps what it had (engine.OFF); on brings that
        back, or the top bar a taskbar on top took ("under", the taskbar then goes to the bottom)."""
        sel = self._sel()[slot]
        if on == (sel["use"] != "none"):
            return
        if on:
            tb = self._sel()["taskbar"]
            if slot == "topbar" and tb.get("position") == "top":
                self.state["modules"].setdefault("taskbar", {"use": tb["use"]})["position"] = "bottom"
            self.state["modules"][slot] = dict(sel.get(engine.OFF) or sel.get("under") or {"use": other})
        else:
            self.state["modules"][slot] = {"use": "none", engine.OFF: dict(sel)}
        self._changed()
        GLib.idle_add(self._rerender)

    def _pick_module(self, check, slot, mid):
        if not check.get_active() or self.state["modules"].get(slot, {}).get("use") == mid:
            return
        tb = self._sel()["taskbar"]
        if slot == "topbar" and mid != "none" and tb.get("position") == "top":
            # One panel an edge: a top bar picked takes the top edge back, the taskbar goes to the bottom.
            self.state["modules"].setdefault("taskbar", {"use": tb["use"]})["position"] = "bottom"
        # Owner's review (17/12): picking another style reset what was set (the cursor's size, the Control Center's
        # tiles, the file view). Options the new style has too, with a value it takes, stay as they were.
        before = self.state["modules"].get(slot, {})
        keep = engine.carried(self.mods, slot, before, mid, self.state["variant"])  # what was set, not old defaults
        self.state["modules"][slot] = {"use": mid, **keep}
        self._changed()
        GLib.idle_add(self._rerender)

    def _hold_start(self):
        """The bar as high as a Start button of its own size needs, and no higher: whatever moved, that size, the icons
        beside it or "Đặt lại" of either page."""
        look = self._sel()
        bar, start = look["taskbar"], look["start-button"]
        if "start_icon" not in bar or "size" not in start or start.get("icon") == "caramos" or \
                engine.start_with_apps(look) or "start" in engine.blocks_on_top(self.mods, look):
            return
        room = engine.start_room(bar, start["size"], self._reset_target("taskbar").get("start_icon", bar["start_icon"]))
        if room != bar["start_icon"]:
            self.state["modules"].setdefault("taskbar", {"use": bar["use"]})["start_icon"] = room

    def _set(self, slot, key, value):
        before = self._sel()[slot]
        self.state["modules"] = engine.blocks_look(self.mods, self.state["modules"])  # the blocks' options
        chosen = self.state["modules"].setdefault(slot, {"use": before["use"]})
        chosen[key] = value
        if (slot, key) in (("start-button", "size"), ("taskbar", "apps_icon"), ("taskbar", "tray_icon"), ("taskbar", "pad")):
            self._hold_start()
        # An option whose default follows this one ("default_by": Số cột, 5 for a grid, 1 for a list): still at the
        # default it had, it takes the new one; one picked by hand stays.
        follow = False
        for o in self.mods[slot][before["use"]].get("options", []):
            by = o.get("default_by", {}).get(key)
            if by is None:
                continue
            was, now = by.get(before.get(key), o["default"]), by.get(value, o["default"])
            if before.get(o["key"]) == was and was != now:
                chosen[o["key"]] = now
                follow = True
        self._changed()
        # an option whose default follows this one, or one that applies only with some of its values ("Cách hiện"
        # of Đồng hồ: "Ngày âm lịch", engine.lunar_unused)
        # a block's place: blocks sharing one share its background (engine.shared_place), the page says so
        if follow or (slot, key) == ("clock", "format") or (slot == "taskbar" and key.endswith("_place")) or any(
                key in o.get("applies", {}) or key in o.get("applies_not", {}) or key in o.get("applies_not_all", {})
                or key in o.get("xfce_grey", {}).get("applies", {})  # greyed on Xfce with it ("Một thanh liền...")
                         for o in self.mods[slot][before["use"]].get("options", [])):
            GLib.idle_add(lambda: self._rerender() and False)

    @staticmethod
    def _applying(row, o, opts, sel):
        """row, greyed out with what it needs when the option does not apply to the part as it is now
        (engine.not_applying: "Bo góc" of the top bar only for "Một dải nổi"); the page is drawn again when that
        changes (_set)."""
        if XFCE and engine.not_applying({"applies": o.get("xfce_applies", {})}, sel):
            row.set_visible(False)  # "xfce_applies": not on Xfce with this (Whisker for CaramOS cổ điển's menu)
            return row
        grey = o.get("xfce_grey")  # what Xfce alone cannot do with this (Bo góc of the top bar's two islands): why
        if XFCE and grey and engine.not_applying({"applies": grey["applies"]}, sel):
            row.set_sensitive(False)
            Window._say_why(row, pick(grey["why"]))
            return row
        if o.get("cannot"):  # a shared option this style cannot do (engine.module_options): greyed, and why
            row.set_sensitive(False)
            Window._say_why(row, tr("{name} không có lựa chọn này").format(name=pick(o["cannot"])))
            return row
        unmet = engine.not_applying(o, sel)
        if not unmet:
            return row
        by = {x["key"]: x for x in opts}
        needs, on, nots = [], [], []
        for key, values in unmet.items():
            neg = isinstance(key, tuple)  # ("not", option): "applies_not", it does not apply with those values
            x = by.get(key[1] if neg else key)
            if x is None:
                continue
            if x["type"] == "switch":  # "Biểu tượng trên màn hình nền" on: said as such; off: "…: Tắt"
                if True in values:
                    on.append(pick(x["label"]))
                else:
                    needs.append(f'{pick(x["label"])}: {tr("Tắt")}')
                continue
            names = [pick(c["label"]) for c in x.get("choices", []) if c["value"] in values] or \
                [engine.VALUE_NAMES[v] for v in values if v in engine.VALUE_NAMES]  # "Ảnh: Màu trơn"
            (nots if neg else needs).append(f'{pick(x["label"])}: {", ".join(names)}')
        row.set_sensitive(False)
        text = tr("Chỉ dùng khi chọn {needs}").format(needs="; ".join(needs)) if needs else \
            tr("Chỉ dùng khi bật {name}").format(name="; ".join(on)) if on else \
            tr("Không dùng khi chọn {needs}").format(needs="; ".join(nots)) if nots else ""
        if text:
            Window._say_why(row, text)
        return row

    @staticmethod
    def _what_it_does(o):
        """An option's "description" (what it does), as plain text; "" without one."""
        return pick(o["description"]) if o.get("description") else ""

    def _option_row(self, slot, o, value):
        """Owner (17/12), UX review: what an option does was lost or only in a tooltip. Its description is the row's
        second line, as written (not read as markup); _applying puts why it does not apply there instead."""
        t = o["type"]
        title = pick(o["label"])
        about = self._what_it_does(o)
        plain = {"use_markup": False} if about else {}
        if t == "switch":
            # what to do without it ("Ứng dụng trên thanh"): said while off, the description while on
            hint = pick(o["off_hint"]) if o.get("off_hint") else ""
            row = Adw.SwitchRow(title=title, active=bool(value), **plain)

            def toggled(r, _p):
                r.set_subtitle(about if r.get_active() or not hint else hint)
                self._set(slot, o["key"], r.get_active())
            row.set_subtitle(about if value or not hint else hint)
            row.connect("notify::active", toggled)
            return row
        if t == "choice":
            labels = [choice_words(o, c) for c in o["choices"]]
            values = [c["value"] for c in o["choices"]]
            # a value under its name of before ("was": the clock's "date-lunar" is "Ngày" with "Ngày âm lịch" on)
            value = next((c["value"] for c in o["choices"] if value in c.get("was", ())), value)
            row = Adw.ComboRow(title=title, subtitle=about, **plain,
                               model=Gtk.StringList.new(labels))
            row.set_factory(whole_words_factory())
            row.set_list_factory(choice_list_factory())
            row.set_selected(values.index(value) if value in values else 0)

            def picked(r, _p):
                new = values[r.get_selected()]
                self._set(slot, o["key"], new)
            row.connect("notify::selected", picked)
            return row
        if t == "int":
            row = Adw.ActionRow(title=title, subtitle=about, **plain)
            unit = o.get("unit", "")
            pill = o.get("pill") and value == engine.PILL  # "Tròn hẳn": a block's corners as round as it is high
            label = Gtk.Label(label="" if pill else f"{value} {unit}".strip(), css_classes=["value", "dim-label"],
                              xalign=1)
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, o["min"], o["max"], o.get("step", 1))
            scale.set_value(o["max"] if pill else value)
            # Owner (17/12), UX review: a screen reader read it as a bare number; it is named by its row.
            scale.update_property([Gtk.AccessibleProperty.LABEL], [title])
            scale.set_size_request(260, -1)
            scale.set_valign(Gtk.Align.CENTER)

            def moved(s):
                step = o.get("step", 1)
                v = int(round((s.get_value() - o["min"]) / step) * step + o["min"])
                label.set_label(f"{v} {unit}".strip())
                self._set(slot, o["key"], v)
            scale.connect("value-changed", moved)
            no_wheel(scale)
            row.add_suffix(scale)
            row.add_suffix(label)
            if o.get("pill"):
                round_ = Gtk.CheckButton(label=tr("Tròn hẳn"), active=bool(pill), valign=Gtk.Align.CENTER)

                def rounded(c):  # the check box says it: no number beside the slider then
                    scale.set_sensitive(not c.get_active())
                    if c.get_active():
                        label.set_label("")
                        self._set(slot, o["key"], engine.PILL)
                    else:
                        moved(scale)
                round_.connect("toggled", rounded)
                scale.set_sensitive(not pill)
                row.add_suffix(round_)
            return row
        if t == "color" and o.get("swatches"):
            return self._swatch_row(slot, o, value)
        if t == "color":
            row = Adw.ActionRow(title=title, subtitle=about, **plain)
            rgba = Gdk.RGBA()
            rgba.parse(value)
            btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False), rgba=rgba, valign=Gtk.Align.CENTER)

            def picked(b, _p):
                c = b.get_rgba()
                self._set(slot, o["key"], "#%02x%02x%02x" % (round(c.red * 255), round(c.green * 255), round(c.blue * 255)))
            btn.connect("notify::rgba", picked)
            row.add_suffix(btn)
            return row
        if t == "file":
            return self._file_row(slot, o, value)
        if t == "image":
            return self._image_row(slot, o, value)
        if t == "set":
            return self._set_row(slot, o, value)
        if t == "text":
            return self._text_row(slot, o, value)
        return Adw.ActionRow(title=title, subtitle=str(value))

    def _text_row(self, slot, o, value):
        """An option of kind "text": one line, taken with Enter or the row's tick. "check": "strftime" (a clock
        format): the time it gives shows after it, and one GLib cannot read is refused (the row turns red), so the
        clock is never blank."""
        row = Adw.EntryRow(title=pick(o["label"]), text=str(value), show_apply_button=True)
        if self._what_it_does(o):
            # An entry has no second line: a button shows the description (the clock's "%H giờ, %M phút…"), which a
            # tooltip hid from whoever did not hover there.
            text = Gtk.Label(label=self._what_it_does(o), wrap=True, max_width_chars=40, xalign=0, margin_top=6,
                             margin_bottom=6, margin_start=6, margin_end=6)
            info = Gtk.MenuButton(icon_name="help-about-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"],
                                  tooltip_text=tr("Giải thích"), popover=Gtk.Popover(child=text))
            info.update_property([Gtk.AccessibleProperty.LABEL], [tr("Giải thích")])
            row.add_suffix(info)
        shown = Gtk.Label(css_classes=["dim-label"], valign=Gtk.Align.CENTER)
        clock = o.get("check") == "strftime"
        if clock:
            row.add_suffix(shown)

        def good(text):
            text = text.strip()
            if not text and o.get("empty"):  # "empty": an empty row is a value of its own (Lời nhắn: none)
                return True
            return bool(text) and len(text) <= o.get("max", 80) and (not clock or engine.strftime_ok(text))

        def changed(r):
            text = r.get_text()
            ok = good(text)
            (r.remove_css_class if ok else r.add_css_class)("error")
            r.set_show_apply_button(ok)  # nothing to take
            if clock:
                shown.set_label(GLib.DateTime.new_now_local().format(text.strip()) or "" if ok else tr("Không đọc được"))

        def applied(r):
            if good(r.get_text()):
                self._set(slot, o["key"], r.get_text().strip())
        row.connect("changed", changed)
        row.connect("apply", applied)
        changed(row)
        return row

    def _set_row(self, slot, o, value):
        """An option of kind "set": a list of things, each with its switch (the Control Center's tiles); the value is
        the list of those switched on, in the choices' order. Folded, the row says how many are on."""
        values = [c["value"] for c in o["choices"]]
        on = {v for v in value if v in values} if isinstance(value, list) else set()
        row = Adw.ExpanderRow(title=pick(o["label"]))

        def count():
            row.set_subtitle(tr("{on}/{all} đang bật").format(on=len(on), all=len(values)))
        count()
        for c in o["choices"]:
            switch = Adw.SwitchRow(title=pick(c["label"]), active=c["value"] in on)

            def toggled(r, _p, v=c["value"]):
                (on.add if r.get_active() else on.discard)(v)
                count()
                self._set(slot, o["key"], [v for v in values if v in on])
            switch.connect("notify::active", toggled)
            row.add_row(switch)
        return row

    def _swatch_row(self, slot, o, value):
        """A bar's colour (design 7.6): the look's own, five colours in the bar's tone (engine.swatches: pale where
        the theme writes dark text, deep where it writes light), or any other from the colour picker."""
        variant = self.state["variant"]
        colours = {OWN_COLOUR: engine.by_variant(o["default"], variant), **engine.swatches(o, variant)}
        # a block of the taskbar in blocks: "Không nền" and "Tự động" both, whichever is its default
        if o.get("none") and colours[OWN_COLOUR] != engine.NONE:
            colours = {NONE_COLOUR: engine.NONE, **colours}
        if o.get("auto") and colours[OWN_COLOUR] == engine.NONE:
            colours = {OWN_COLOUR: engine.NONE, AUTO_COLOUR: engine.AUTO,
                       **{k: v for k, v in colours.items() if k != OWN_COLOUR}}
        value = str(value).lower()
        names = {**SWATCH_NAMES, NONE_COLOUR: NONE_NAME, AUTO_COLOUR: AUTO_NAME,
                 **({OWN_COLOUR: AUTO_NAME} if colours[OWN_COLOUR] == engine.AUTO else {}),
                 **({OWN_COLOUR: NONE_NAME} if colours[OWN_COLOUR] == engine.NONE else {})}
        current = next((n for n, c in colours.items() if c == value), OTHER_COLOUR)
        row = Adw.PreferencesRow(activatable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12, margin_bottom=12,
                      margin_start=12, margin_end=12)
        head = Gtk.Box(spacing=12)
        head.append(Gtk.Label(label=pick(o["label"]), xalign=0, hexpand=True))
        named = Gtk.Label(css_classes=["dim-label"], xalign=1)  # the colour's name: colour is not the only sign
        head.append(named)
        box.append(head)
        if self._what_it_does(o):
            box.append(Gtk.Label(label=self._what_it_does(o), xalign=0, wrap=True, css_classes=["dim-label", "caption"]))
        # why it is greyed (_say_why), under its name as on the other rows: a tooltip alone was never seen
        row.why = Gtk.Label(xalign=0, wrap=True, visible=False, css_classes=["dim-label", "caption"])
        box.append(row.why)
        per_line = max(7, len(colours) + 1)  # one line: the colours and the picker
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=per_line,
                           min_children_per_line=per_line, column_spacing=4, row_spacing=4, halign=Gtk.Align.START)
        other = {"colour": value if current == OTHER_COLOUR else None}

        def chip(colour_of):
            def draw(_area, cr, w, h):
                colour = colour_of()
                r = min(w, h) / 2 - 1
                if colour == engine.AUTO:  # "Tự động": half light, half dark
                    for start, shade in ((1.5708, 0.96), (4.7124, 0.16)):
                        cr.move_to(w / 2, h / 2)
                        cr.arc(w / 2, h / 2, r, start, start + 3.1416)
                        cr.close_path()
                        cr.set_source_rgb(shade, shade, shade)
                        cr.fill()
                    colour = None
                if colour == engine.NONE:  # "Không nền": an empty ring, struck through
                    cr.move_to(w / 2 - r * 0.7, h / 2 + r * 0.7)
                    cr.line_to(w / 2 + r * 0.7, h / 2 - r * 0.7)
                    colour = None
                cr.arc(w / 2, h / 2, r, 0, 6.2832)
                if colour:
                    rgba = Gdk.RGBA()
                    rgba.parse(colour)
                    cr.set_source_rgb(rgba.red, rgba.green, rgba.blue)
                    cr.fill_preserve()
                cr.set_source_rgba(0.5, 0.5, 0.5, 0.45)  # a ring, so a white swatch shows on a white row
                cr.set_line_width(1)
                cr.stroke()
            area = Gtk.DrawingArea(content_width=34, content_height=34, halign=Gtk.Align.CENTER)
            area.set_draw_func(draw)
            return area

        tiles = []
        for name, colour in [*colours.items(), (OTHER_COLOUR, None)]:
            frame = Gtk.Box(css_classes=["pick", "swatch"], tooltip_text=names[name])
            if name == OTHER_COLOUR:
                over = Gtk.Overlay(child=chip(lambda: other["colour"]))
                icon = Gtk.Image(icon_name="color-select-symbolic", pixel_size=16, css_classes=["swatch-other"],
                                 halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, can_target=False)
                over.add_overlay(icon)
                icon.set_visible(other["colour"] is None)
                frame.append(over)
                other["chip"], other["icon"] = over.get_child(), icon
            else:
                frame.append(chip(lambda c=colour: c))
            tiles.append((frame, name, names[name], name == current))
        shown = {"name": current}

        def name_it():
            n = shown["name"]
            named.set_label(f"{tr('Màu khác')} {other['colour']}" if n == OTHER_COLOUR else names[n])
        name_it()

        def picked(name):
            if name != OTHER_COLOUR:
                shown["name"] = name
                name_it()
                self._set(slot, o["key"], colours[name])
                return
            start = Gdk.RGBA()
            first = other["colour"] or colours.get(shown["name"], colours[OWN_COLOUR])
            start.parse(engine.by_variant(o.get("tone", "#808080"), variant) if first == engine.AUTO else first)

            def done(dialog, result):
                try:
                    c = dialog.choose_rgba_finish(result)
                except GLib.Error:  # closed without a colour: the one before stays
                    show(shown["name"])
                    return
                hexed = "#%02x%02x%02x" % (round(c.red * 255), round(c.green * 255), round(c.blue * 255))
                match = next((n for n, v in colours.items() if v == hexed), None)
                if match:  # one of the colours above after all
                    show(match)
                    picked(match)
                    return
                other["colour"] = hexed
                other["icon"].set_visible(False)
                other["chip"].queue_draw()
                shown["name"] = OTHER_COLOUR
                name_it()
                self._set(slot, o["key"], hexed)
            Gtk.ColorDialog(with_alpha=False, title=pick(o["label"])).choose_rgba(self, start, None, done)
        _add, show = pick_flow(flow, tiles, picked)
        box.append(flow)
        row.set_child(box)
        return row

    def _image_row(self, slot, o, value):
        row = Adw.PreferencesRow(activatable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12, margin_bottom=12,
                      margin_start=12, margin_end=12)
        box.append(Gtk.Label(label=pick(o["label"]), xalign=0))
        if self._what_it_does(o):
            box.append(Gtk.Label(label=self._what_it_does(o), xalign=0, wrap=True, css_classes=["dim-label", "caption"]))
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=6, min_children_per_line=3,
                           column_spacing=6, row_spacing=6, homogeneous=True)
        frames = []
        value = shown_value(o, value)
        for c in o["choices"]:
            if XFCE and c.get("spin"):
                continue
            # the picture of a choice: its own, or the one for a dark bar (white, on the grey tile); the person's own
            # once they picked one (Nâng cao)
            if c.get("custom"):
                f = engine.own_logo()
            else:
                f = next((engine.HERE / o["folder"]).glob((c.get("picture") or c.get("dark_bar") or c["value"]) + ".*"),
                         None)
            if f is None:
                continue
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(f), 112, 112, True)
            frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["pick"])
            tile = Gtk.Box(css_classes=["logo-tile"], halign=Gtk.Align.CENTER)
            tile.append(Gtk.Image(paintable=Gdk.Texture.new_for_pixbuf(pb), pixel_size=48))
            frame.append(tile)
            frame.append(Gtk.Label(label=pick(c["label"]), css_classes=["caption"]))
            if c.get("hint"):
                frame.set_tooltip_text(pick(c["hint"]))
            frames.append((frame, c["value"], pick(c["label"]), c["value"] == value))
        pick_flow(flow, frames, lambda v: self._set(slot, o["key"], v))
        box.append(flow)
        row.set_child(box)
        return row

    def _own_logo_row(self):
        """Ảnh của bạn (design 7.9): a PNG or SVG of the person's, as a 256 px PNG; it stands still."""
        row = Adw.ActionRow(title=tr("Ảnh của bạn"), subtitle=tr("Ảnh PNG hoặc SVG, tối đa 1 MB. Logo này đứng yên."))
        btn = Gtk.Button(label=tr("Chọn ảnh…"), valign=Gtk.Align.CENTER)
        btn.connect("clicked", lambda _b: self._pick_own_logo())
        row.add_suffix(btn)
        return row

    def _pick_own_logo(self):
        f = Gtk.FileFilter(name=tr("Ảnh PNG hoặc SVG"))
        f.add_mime_type("image/png")
        f.add_mime_type("image/svg+xml")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(f)
        Gtk.FileDialog(title=tr("Chọn ảnh cho nút Start"), modal=True, filters=filters, default_filter=f).open(
            self, None, self._own_logo_picked)

    def _own_logo_picked(self, dialog, result):
        try:
            path = dialog.open_finish(result).get_path()
        except GLib.Error:
            return
        msg = own_logo_png(path)
        if isinstance(msg, str):
            self.toasts.add_toast(Adw.Toast(title=msg, timeout=6))
            return
        engine.save_own_logo(msg)
        self._set("start-button", "icon", "custom")
        self._rerender()

    def _file_row(self, slot, o, value):
        row = Adw.PreferencesRow(activatable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12, margin_bottom=12,
                      margin_start=12, margin_end=12)
        box.append(Gtk.Label(label=pick(o["label"]), xalign=0))
        if self._what_it_does(o):
            box.append(Gtk.Label(label=self._what_it_does(o), xalign=0, wrap=True, css_classes=["dim-label", "caption"]))
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, min_children_per_line=2,
                           column_spacing=6, row_spacing=6, homogeneous=True)
        folder = engine.HERE / o["folder"]
        frames = []
        if o.get("same"):  # "Như ảnh trên": the picture of the option before it (wallpaper.dark_file)
            same = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["thumb-frame"])
            tile = Gtk.Box(css_classes=["other-picture"], width_request=200, height_request=113, halign=Gtk.Align.CENTER)
            tile.append(Gtk.Image(icon_name="go-up-symbolic", pixel_size=32, hexpand=True))
            same.append(tile)
            same.append(Gtk.Label(label=pick(o["same"]), css_classes=["caption"]))
            frames.append((same, "", pick(o["same"]), value == ""))
        # Owner (17/12): "sao trong hình tối lại có cả những hình sáng". The picture of a light look offers the light
        # pictures, of a dark look and "Ảnh khi dùng chế độ tối" the dark ones; those with no tone in both, and the one
        # picked always.
        want = "dark" if o["key"] == "dark_file" or self.state["variant"] == "dark" else "light"
        for f in sorted(folder.glob("*.jpg")):
            if engine.picture_tone(f.name) not in (None, want) and f.name != value:
                continue
            shown = tr(f.stem)  # the wallpapers' names are in en.json
            frames.append(self._picture_tile(f, shown, f.name, f.name == value))
        # CaramOS's own pictures and "Việt Nam mỗi ngày", as System Settings > Backgrounds has them
        system = engine.os_wallpapers()
        for path, tone in system:
            if tone == want or str(path) == value:
                frames.append(self._picture_tile(path, OS_WALLPAPER_NAMES[path.name], str(path), str(path) == value))
        daily = engine.daily_picture()
        if daily:
            frames.append(self._picture_tile(daily, tr("Việt Nam mỗi ngày"), engine.DAILY, value == engine.DAILY))
        if isinstance(value, str) and value.startswith("/") and value not in {str(p) for p, _t in system}:
            # a picture of the user's own, picked with "Ảnh khác…"
            frames.append(self._picture_tile(pathlib.Path(value), pathlib.Path(value).stem, value, True))
        other = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["thumb-frame"])
        tile = Gtk.Box(css_classes=["other-picture"], width_request=200, height_request=113, halign=Gtk.Align.CENTER)
        tile.append(Gtk.Image(icon_name="folder-pictures-symbolic", pixel_size=32, hexpand=True))
        other.append(tile)
        other.append(Gtk.Label(label=tr("Ảnh khác…"), css_classes=["caption"]))
        frames.append((other, OTHER_PICTURE, tr("Ảnh khác…"), False))
        # "Màu trơn": a few colours, the one picked with "Màu khác…" after them
        names = {"solid:#2f4a3a": tr("Xanh rêu"), "solid:#1f2a38": tr("Xanh đêm"), "solid:#2b2b2b": tr("Xám than"),
                 "solid:#d9dee2": tr("Xám sương"), "solid:#e9e4d8": tr("Kem")}
        for v in engine.SOLIDS:
            frames.append(self._colour_tile(v, names.get(v, engine.solid_colour(v)), v == value))
        if engine.solid_colour(value) and value not in engine.SOLIDS:
            frames.append(self._colour_tile(value, engine.solid_colour(value), True))
        more = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["thumb-frame"])
        tile = Gtk.Box(css_classes=["other-picture"], width_request=200, height_request=113, halign=Gtk.Align.CENTER)
        tile.append(Gtk.Image(icon_name="color-select-symbolic", pixel_size=32, hexpand=True))
        more.append(tile)
        more.append(Gtk.Label(label=tr("Màu khác…"), css_classes=["caption"]))
        frames.append((more, OTHER_SOLID, tr("Màu khác…"), False))
        frames = [f for f in frames if f]

        def picked(v):
            if v in (OTHER_PICTURE, OTHER_SOLID):
                at = 0
                while flow.get_child_at_index(at).pick_value != v:
                    at += 1
                if v == OTHER_SOLID:
                    self._choose_colour(slot, o["key"], tiles, at)  # before "Màu khác…"
                else:
                    self._choose_picture(slot, o["key"], tiles, at)  # before "Ảnh khác…", which stays last
            else:
                self._set(slot, o["key"], v)
        tiles = pick_flow(flow, frames, picked)
        box.append(flow)
        row.set_child(box)
        return row

    @staticmethod
    def _colour_tile(value, shown, picked):
        """A "Màu trơn" tile for pick_flow: the colour, as big as a picture's tile, with its name under it."""
        rgba = Gdk.RGBA()
        if not rgba.parse(engine.solid_colour(value) or ""):
            return None
        pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 200, 113)
        pb.fill((round(rgba.red * 255) << 24) | (round(rgba.green * 255) << 16) | (round(rgba.blue * 255) << 8) | 255)
        pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
        pic.add_css_class("thumb")
        pic.set_size_request(200, 113)
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["thumb-frame"])
        frame.append(pic)
        frame.append(Gtk.Label(label=shown, css_classes=["caption"]))
        return frame, value, shown, picked

    def _choose_colour(self, slot, key, tiles, at):
        """"Màu khác…": any colour for "Màu trơn"; its tile goes at `at`, before "Màu khác…"."""
        add, show = tiles
        dialog = Gtk.ColorDialog(title=tr("Chọn màu làm hình nền"), modal=True, with_alpha=False)

        def chosen(d, result):
            try:
                rgba = d.choose_rgba_finish(result)
            except GLib.Error:
                show(self._sel()[slot][key])  # closed without a colour: the tile picked before
                return
            hexa = "#{:02x}{:02x}{:02x}".format(*(round(c * 255) for c in (rgba.red, rgba.green, rgba.blue)))
            value = "solid:" + hexa
            tile = self._colour_tile(value, hexa, True)
            add(*tile[:3], position=at)
            show(value)
            self._set(slot, key, value)
        dialog.choose_rgba(self, None, None, chosen)

    @staticmethod
    def _picture_tile(path, shown, value, picked):
        """A wallpaper's tile for pick_flow: its picture, small, with its name under it; None if it cannot be read."""
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 200, 113, True)
        except GLib.Error:
            return None
        pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
        pic.add_css_class("thumb")
        pic.set_size_request(200, 113)
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["thumb-frame"])
        frame.append(pic)
        frame.append(Gtk.Label(label=shown, css_classes=["caption"], ellipsize=Pango.EllipsizeMode.MIDDLE,
                               max_width_chars=24))
        return frame, value, shown, picked

    def _choose_picture(self, slot, key, tiles, at):
        """"Ảnh khác…": a picture of the user's own, JPG or PNG, from Pictures first. Its tile goes at `at`, before
        "Ảnh khác…", with tiles (pick_flow's add and show): the page stays where it is."""
        f = Gtk.FileFilter(name=tr("Ảnh JPG, PNG"))
        for suffix in engine.OWN_PICTURE:
            f.add_suffix(suffix[1:])
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(f)
        dialog = Gtk.FileDialog(title=tr("Chọn ảnh làm hình nền"), modal=True, filters=filters, default_filter=f)
        pictures = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        if pictures and pathlib.Path(pictures).is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(pictures))
        dialog.open(self, None, lambda d, r: self._picture_chosen(d, r, slot, key, tiles, at))

    def _picture_chosen(self, dialog, result, slot, key, tiles, at):
        add, show = tiles
        try:
            path = dialog.open_finish(result).get_path()
        except GLib.Error:
            path = None  # closed without a picture
        tile = self._picture_tile(pathlib.Path(path), pathlib.Path(path).stem, path, True) \
            if path and engine.own_picture(path) else None
        if tile is None:
            if path:
                said = tr("Không mở được ảnh này") if engine.own_picture(path) else tr("Chỉ dùng được ảnh JPG hoặc PNG")
                self.toasts.add_toast(Adw.Toast(title=said, timeout=6))
            show(self._sel()[slot][key])  # the tile picked before
            return
        add(*tile[:3], position=at)
        show(path)
        self._set(slot, key, path)

    # ------------------------------------------------------------ apply
    def _apply(self, _btn):
        if self.applying:
            return
        if self.keep_timer:  # applying again while asked: the look being changed is kept, Hoàn tác still goes back
            self._stop_asking()
            engine.PENDING.unlink(missing_ok=True)
        data = self._data()
        big = engine.big_change(self.applied, data)

        def done(code, err):
            if code == engine.DOWNLOAD_FAILED:
                msg = next((ln[len("download-error "):] for ln in reversed(err.splitlines())
                            if ln.startswith("download-error ")), tr("Không tải được phần còn thiếu của kiểu này."))
                self.toasts.add_toast(Adw.Toast(title=msg, timeout=8))
            elif code == engine.MISSING_FILE:
                self.toasts.add_toast(Adw.Toast(title=tr("CaramOS Looks thiếu tệp. Bạn cài lại CaramOS Looks rồi thử lại."), timeout=8))
            elif code != 0:
                self._failed(tr("Không áp dụng được"), err)
            else:
                self.applied = data
                self.file_banner.set_revealed(False)
                self._check_hand()
                # Changed again while it applied (a slider dragged on): still to apply, right after this one.
                self.dirty = self._needs_apply()
                if big:
                    self._ask_keep()
                elif not self.dirty:
                    self._applied_toast()
                if XFCE:  # the lock screen is the login screen there: its part needs an admin (greeter.py)
                    GLib.idle_add(self._greeter_after_apply)
            if self.dirty and code == 0:
                self._schedule_auto()
            self._sync_buttons()
            if self._waits_for_button():
                self.status.set_label(self._dirty_text())

        # Xfce: a look that moves the bars restarts xfce4-panel (design 7.12): say so before it happens.
        status = tr("Đang áp dụng… Thanh tác vụ sẽ chớp một lần.") if XFCE and big else tr("Đang áp dụng…")
        self._run_engine(["apply"], json.dumps(data, ensure_ascii=False), status, done)

    def _screen_size(self):
        """(width, height) of the screen this window is on: the message is drawn for it (greeter.layout)."""
        display = self.get_display()
        surface = self.get_surface()
        mon = display.get_monitor_at_surface(surface) if surface else None
        if mon is None:
            mons = display.get_monitors()
            mon = mons.get_item(0) if mons.get_n_items() else None
        if mon is None:
            return None
        g = mon.get_geometry()
        return g.width * mon.get_scale_factor(), g.height * mon.get_scale_factor()

    def _greeter_after_apply(self):
        """Xfce: Đồng hồ's lock screen options are slick-greeter's, for every account (owner, 21/12). Asked once per
        change: the admin password, then engine.py system greeter through pkexec. Nothing asked when the login screen
        has them already, nor again for the same picks after Hủy."""
        import greeter
        size = self._screen_size()
        want = engine.lock_screen_greeter(self._sel())
        if size is None or self.applying or self.keep_timer or not greeter.differs(want, size):  # Giữ asks it then
            return False
        ask = (want, tuple(size))
        if ask == getattr(self, "greeter_declined", None):
            return False

        def done(code, err):
            if code == 0:
                self.greeter_declined = None
                title = tr("Đã đổi màn khoá. Lời nhắn hiện cả ở màn đăng nhập.") if want["message"] else \
                    tr("Đã đổi màn khoá.")
                self.toasts.add_toast(Adw.Toast(title=title, timeout=6))
            elif code in PKEXEC_CANCELLED:
                self.greeter_declined = ask
                toast = Adw.Toast(title=tr("Màn khoá chưa đổi: cần mật khẩu quản trị"), button_label=tr("Thử lại"),
                                  timeout=8)
                toast.connect("button-clicked", lambda _t: self._greeter_retry())
                self.toasts.add_toast(toast)
            else:
                self._failed(tr("Không đổi được màn khoá"), err)

        self._run_engine([], greeter.request(want, size), tr("Đang đổi màn khoá…"), done,
                         command=system_command("greeter"))
        return False

    def _greeter_retry(self):
        self.greeter_declined = None
        self._greeter_after_apply()

    def _applied_toast(self):
        """Owner (17/12), UX review: "Đã áp dụng" went in a second with nothing to press. It stays a few seconds with
        "Hoàn tác": the look before, as the undo button of the sidebar's bar."""
        toast = Adw.Toast(title=tr("Đã áp dụng"), button_label=tr("Hoàn tác"), timeout=4)
        toast.connect("button-clicked", lambda _t: self._undo())
        # One at a time: toasts queue, and a few quick changes would show "Đã áp dụng" for half a minute.
        if getattr(self, "applied_toast", None) is not None:
            self.applied_toast.dismiss()
        self.applied_toast = toast
        self.toasts.add_toast(toast)

    def _busy(self, text):
        """The cover over the window (busy_cover) with text, or away with None."""
        if text is None:
            self.blocker.set_visible(False)
            return
        self.blocker_label.set_label(text)
        self.blocker.set_visible(True)

    def _run_engine(self, args, data, status, done, command=None):
        """engine.py with args (and data on stdin) in a thread; done(code, stderr tail) back on the main loop.
        command: another way to run it (the root helper of "Mọi tài khoản"). Lines "dropped X" go to self.dropped."""
        self.applying = True
        self.dropped = []
        self._sync_buttons()
        self.spinner.start()
        self.status.set_label(status)
        self.busy_status = status
        self._busy(status)

        def work():
            p = subprocess.Popen(command or [sys.executable, str(HERE / "engine.py"), *args], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, stdin=subprocess.PIPE if data else subprocess.DEVNULL,
                                 text=True)
            if data:
                p.stdin.write(data)
                p.stdin.close()
            for line in p.stdout:
                w = line.split()
                if len(w) == 3 and w[0] == "download" and w[1].isdigit() and w[2].isdigit():
                    GLib.idle_add(self._downloading, int(w[1]), int(w[2]))
                elif len(w) == 2 and w[0] == "dropped":
                    self.dropped.append(w[1])
            err = p.stderr.read()
            GLib.idle_add(self._finished, p.wait(), err[-400:], done)
        threading.Thread(target=work, daemon=True).start()

    def _finished(self, code, err, done):
        self.applying = False
        self.auto_applying = False
        self.spinner.stop()
        self.status.set_label("")
        self._busy(None)
        if code not in (0, engine.DOWNLOAD_FAILED, engine.NOTHING_TO_UNDO, *PKEXEC_CANCELLED):
            print(err, file=sys.stderr)
        done(code, err)
        self._refresh_notes()  # the sets it downloaded are here now: no "Tải … MB" on them any more
        self._sync_buttons()
        return False

    def _failed(self, title, err):
        """Owner's review (17/12): "Không áp dụng được, xem nhật ký" named a log nobody could find. The toast says what
        failed, "Xem lỗi" shows the engine's last lines (its stderr tail) to read out or send for help."""
        toast = Adw.Toast(title=title, timeout=10)
        lines = (err or "").strip()
        if lines:
            toast.set_button_label(tr("Xem lỗi"))

            def show(_t):
                d = Adw.AlertDialog(heading=title, body=lines[-400:])
                d.add_response("ok", tr("Đóng"))
                d.present(self)
            toast.connect("button-clicked", show)
        self.toasts.add_toast(toast)

    def _downloading(self, done, total):
        if done >= total:  # all there: the look is being applied now (it takes a while longer)
            self.status.set_label(self.busy_status)
            self._busy(self.busy_status)
            return False
        text = tr("Đang tải phần còn thiếu của kiểu này… {done} / {total} MB").format(
            done=megabytes(done), total=megabytes(total))
        self.status.set_label(text)
        self._busy(text)
        return False

    # ------------------------------------------------------------ Mọi tài khoản (design 7.18)
    def _name_of(self, look):
        """The name of a look record (as in active.json or a .caramos-look file): its preset, "(đã chỉnh)" when its
        parts are not the preset's own."""
        if not look or look.get("restore"):
            return "CaramOS"
        p = self.presets.get(look.get("preset") or "")
        if not p:
            return tr("Kiểu riêng")
        name = bare(pick(p["name"]))
        try:
            own = engine.resolve(self.mods, p["modules"], look.get("variant", "light"))
            mine = engine.resolve(self.mods, look.get("modules") or {}, look.get("variant", "light"))
        except Exception:  # a part this version no longer has
            return name
        return name + (tr(" (đã chỉnh)") if own != mine else "")

    def _machine_page(self, page):
        look, locked = engine.system_look()
        mine = self._active_record()
        group = Adw.PreferencesGroup(
            title=tr("Giao diện cho mọi tài khoản"),
            description=tr("Cho phòng máy và văn phòng: mọi tài khoản dùng chung một giao diện. "
                           "Mỗi việc ở đây cần mật khẩu quản trị."))
        now = Adw.ActionRow(title=tr("Đang đặt"), subtitle=(
            tr("{name}, có khoá").format(name=self._name_of(look)) if look and locked else self._name_of(look) if look
            else tr("Chưa đặt. Mỗi tài khoản tự chọn giao diện của mình.")))
        now.add_prefix(Gtk.Image(icon_name="computer-symbolic"))
        group.add(now)
        set_row = Adw.ActionRow(title=tr("Đặt giao diện đang dùng cho mọi tài khoản"),
                                subtitle=tr("Có thay đổi chưa áp dụng: bấm Áp dụng trước.") if self.dirty else
                                tr("Đang dùng: {name}. Mỗi tài khoản nhận giao diện này ở lần đăng "
                                   "nhập sau, tài khoản mới nhận ngay.").format(name=self._name_of(mine)))
        set_btn = Gtk.Button(label=tr("Đặt cho mọi tài khoản"), valign=Gtk.Align.CENTER,
                             sensitive=not self.dirty and not self.applying)
        set_row.add_suffix(set_btn)
        group.add(set_row)
        lock_row = Adw.SwitchRow(title=tr("Khoá, không cho đổi"), active=locked,
                                 subtitle=tr("Tài khoản thường không đổi được giao diện trong CaramOS Looks. Nếu đổi "
                                             "ở chỗ khác, lần đăng nhập sau giao diện sẽ trở lại như cũ."))
        group.add(lock_row)
        set_btn.connect("clicked", lambda _b: self._set_for_all(self._file_json(mine), lock_row.get_active()))

        def lock_changed(row, _pspec):
            if look and row.get_active() != locked:  # set already: the same look, with or without the lock
                self._set_for_all(engine.SYSTEM_LOOK.read_text(encoding="utf-8"), row.get_active(),
                                  tr("Đã khoá giao diện cho mọi tài khoản") if row.get_active() else
                                  tr("Đã bỏ khoá: mỗi tài khoản lại tự đổi được giao diện"))
        lock_row.connect("notify::active", lock_changed)
        if look:
            clear_row = Adw.ActionRow(title=tr("Thôi dùng chung cho mọi tài khoản"),
                                      subtitle=tr("Mỗi tài khoản giữ giao diện đang có và tự đổi được."))
            clear_btn = Gtk.Button(label=tr("Thôi dùng chung"), valign=Gtk.Align.CENTER, css_classes=["destructive-action"],
                                   sensitive=not self.applying)
            clear_btn.connect("clicked", lambda _b: self._clear_for_all())
            clear_row.add_suffix(clear_btn)
            group.add(clear_row)
        page.add(group)
        self._boot_group(page)

    def _boot_group(self, page):
        """Màn khởi động (design 7.9): Khế động or Khế tĩnh, for the whole computer."""
        now, have = engine.boot_screen()
        if len(have) < 2:  # a computer without CaramOS's two boot screens (caramos-ota before 1.6.0, a checkout)
            return
        group = Adw.PreferencesGroup(title=tr("Màn khởi động"),
                                     description=tr("Hiện lúc bật và tắt máy, với mọi tài khoản."))
        def toggled(check, key):
            if check.get_active() and key != engine.boot_screen()[0]:
                self._set_boot(key)

        first, self.boot_checks = None, []
        for key, title, subtitle in (("khe", tr("Khế động"), tr("Năm cánh khế sáng lần lượt theo vòng")),
                                     ("still", tr("Khế tĩnh"), tr("Logo đứng yên, như các bản CaramOS trước 1.6"))):
            check = Gtk.CheckButton(active=now == key, valign=Gtk.Align.CENTER, sensitive=not self.applying)
            if first:
                check.set_group(first)
            first = first or check
            row = Adw.ActionRow(title=title, subtitle=subtitle, activatable_widget=check)
            row.add_prefix(check)
            group.add(row)
            check.connect("toggled", toggled, key)
            self.boot_checks.append(check)
        page.add(group)

    def _set_boot(self, which):
        if self.applying:
            return

        def done(code, err):
            if code == 0:
                self.toasts.add_toast(Adw.Toast(title=tr("Đã đổi màn khởi động. Bạn sẽ thấy ở lần bật máy sau."),
                                                timeout=6))
            elif code in PKEXEC_CANCELLED:
                self.toasts.add_toast(Adw.Toast(title=tr("Chưa đổi gì: cần mật khẩu quản trị")))
            else:
                self.toasts.add_toast(Adw.Toast(title=(err.strip().splitlines() or [tr("Chưa đổi được màn khởi động")])[-1],
                                                timeout=8))
            self._machine_changed()  # the page again, as the computer has it

        self._run_engine([], None, tr("Đang đổi màn khởi động… Máy yếu có thể mất một phút."), done,
                         command=system_command("boot", which))
        for check in self.boot_checks:  # until it is written: the page comes again then (done)
            check.set_sensitive(False)

    def _machine_changed(self):
        self.locked = engine.system_look()[1] and not engine.is_admin()
        self.lock_banner.set_revealed(self.locked and self.current != "machine")
        self._sync_buttons()
        self._refresh_sidebar()
        self._rerender()

    def _active_record(self):
        try:
            return engine.as_shown(json.loads(engine.ACTIVE.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return dict(engine.as_shown(engine.OWN))

    @staticmethod
    def _file_json(look):
        return json.dumps({"schema": 1, "kind": engine.LOOK_FILE_KIND,
                           **{k: look[k] for k in engine.LOOK_KEYS if k in look}}, ensure_ascii=False)

    def _set_for_all(self, data, lock, toast=tr("Đã đặt giao diện cho mọi tài khoản")):
        if self.applying:
            return

        def done(code, err):
            if code == 0:
                engine.system_done_here()  # this account has it already: nothing to apply at its next login
                names = [SLOT_INFO[s][0] if s in SLOT_INFO else s for s in self.dropped]
                self.toasts.add_toast(Adw.Toast(title=toast + (tr(" (trừ {names}, vì chưa có trên máy)").format(
                    names=", ".join(names)) if names else ""), timeout=6))
            elif code in PKEXEC_CANCELLED:
                self.toasts.add_toast(Adw.Toast(title=tr("Chưa đổi gì: cần mật khẩu quản trị")))
            elif code == engine.DOWNLOAD_FAILED:
                msg = next((ln[len("download-error "):] for ln in reversed(err.splitlines())
                            if ln.startswith("download-error ")), tr("Không tải được phần còn thiếu của kiểu này."))
                self.toasts.add_toast(Adw.Toast(title=msg, timeout=8))
            else:
                self.toasts.add_toast(Adw.Toast(title=(err.strip().splitlines() or [tr("Không đặt được")])[-1], timeout=8))
            self._machine_changed()

        args = ("set", "--lock") if lock else ("set",)
        self._run_engine([], data, tr("Đang đặt cho mọi tài khoản…"), done, command=system_command(*args))

    def _clear_for_all(self):
        if self.applying:
            return

        def done(code, _err):
            if code == 0:
                self.toasts.add_toast(Adw.Toast(title=tr("Đã thôi dùng chung. Mỗi tài khoản tự chọn giao diện của "
                                                         "mình.")))
            elif code in PKEXEC_CANCELLED:
                self.toasts.add_toast(Adw.Toast(title=tr("Chưa đổi gì: cần mật khẩu quản trị")))
            else:
                self._failed(tr("Chưa thôi dùng chung được"), _err)
            self._machine_changed()

        self._run_engine([], None, tr("Đang thôi dùng chung…"), done, command=system_command("clear"))

    # ------------------------------------------------------------ the [≡] menu
    def _file_dialog(self, title):
        f = Gtk.FileFilter(name=tr("Tệp kiểu (.caramos-look)"))
        f.add_pattern(f"*{LOOK_FILE}")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(f)
        return Gtk.FileDialog(title=title, modal=True, filters=filters, default_filter=f)

    def _save_file(self):
        p = self.presets.get(self.state["preset"] or "")
        name = tr("Kiểu của tôi") if self.state["edited"] or not p else \
            bare(pick(p["name"]))
        dialog = self._file_dialog(tr("Lưu kiểu hiện tại thành tệp"))
        dialog.set_initial_name(name + LOOK_FILE)
        dialog.save(self, None, self._saved)

    def _saved(self, dialog, result):
        try:
            path = pathlib.Path(dialog.save_finish(result).get_path() or "")
        except GLib.Error:
            return  # closed without a name
        if not path.suffix:  # "Lưu" with a bare name: the file manager knows the file by its ending
            path = path.with_name(path.name + LOOK_FILE)
            if path.exists():
                self.toasts.add_toast(Adw.Toast(title=tr("Đã có tệp {name}, hãy chọn tên khác").format(name=path.name),
                                                timeout=6))
                return
        try:
            engine.export_look(self._data(), path)
        except OSError:
            self.toasts.add_toast(Adw.Toast(title=tr("Không lưu được tệp ở chỗ này")))
            return
        self.toasts.add_toast(Adw.Toast(title=tr("Đã lưu {name}").format(name=path.name)))

    def _pick_file(self):
        self._file_dialog(tr("Mở tệp kiểu")).open(self, None, self._picked)

    def _picked(self, dialog, result):
        try:
            path = dialog.open_finish(result).get_path()
        except GLib.Error:
            return
        if path:
            self.open_file(path)

    def open_file(self, path):
        """A .caramos-look file into the window, as changes not applied yet: the window shows what it holds."""
        if self.applying:  # going back from a change never kept, at start: open the file after
            GLib.timeout_add(300, lambda: self.open_file(path) and False)
            return
        try:
            look, dropped = engine.read_look_file(path, self.mods)
        except engine.LookFileError as e:
            self.toasts.add_toast(Adw.Toast(title=str(e), timeout=8))
            return
        self._stop_asking()
        if look.get("restore"):
            self._choose_own()
        else:
            p = self.presets.get(look["preset"] or "")
            self.state = {"preset": look["preset"], "variant": look["variant"], "modules": look["modules"],
                          "pins": look.get("pins") or (p or {}).get("pins"),
                          "edited": not p or engine.resolve(self.mods, p["modules"], look["variant"]) != look["modules"]}
        # The look in use (a file just saved, opened again): nothing to apply. Parts changed by hand would change back.
        self.dirty = self._needs_apply()
        self._sync_buttons()
        self.status.set_label(self._dirty_text() if self.dirty else "")
        self._refresh_sidebar()
        self.sidebar.select_row(self.sidebar.get_row_at_index(0))
        self._rerender()
        names = [SLOT_INFO[s][0] if s in SLOT_INFO else s for s in dropped]
        names = listing(names) if names else ""
        p = self.presets.get(self.state["preset"] or "")
        look_name = bare(pick(p["name"])) if p else "CaramOS"
        self.file_banner.set_title(tr("Tệp dùng {names} nhưng máy chưa có, nên CaramOS Looks lấy phần của {look} "
                                      "thay vào.").format(
            names=names, look=look_name) if dropped else "")
        self.file_banner.set_revealed(bool(dropped))
        name = pathlib.Path(path).name.removesuffix(LOOK_FILE)
        self.toasts.add_toast(Adw.Toast(title=(tr("Đã mở “{name}”. Bấm Áp dụng để dùng kiểu này.") if self.dirty else
                                               tr("Máy đang dùng đúng kiểu trong “{name}” rồi.")).format(name=name),
                                        timeout=8))

    def _choose_own(self):
        own = next(k for k, p in self.presets.items() if p.get("restore"))
        p = self.presets[own]
        self.state = {"preset": own, "variant": p["variant"], "modules": json.loads(json.dumps(p["modules"])),
                      "pins": p.get("pins"), "edited": False}

    def _restore_own(self):
        """Về mặc định CaramOS: the CaramOS look, applied now (the bars move: "Giữ giao diện này?"), and the motion
        level back to Tự động."""
        if self.applying:
            return
        if motion.load().get("choice", "auto") != "auto":
            self._set_motion("auto", rerender=True)
        self._choose_own()
        self._refresh_sidebar()
        self._rerender()
        self._apply(None)

    def _downloaded(self):
        """[(title, keys with the sets they need, in use, has a new release, bytes or None)] of the sets downloaded
        for this account, one row per part of a look that uses them, the looks' wallpapers last."""
        have = download.installed()
        sets = (self.manifest or {}).get("sets", {})
        try:
            new = set(download.outdated(sets)) if sets else set()
        except download.DownloadError:
            new = set()
        in_use = self._in_use()
        rows = []

        def add(title, direct):
            keys = set(direct)
            for k in direct:
                keys |= self._needs(k, sets)
            keys = sorted(keys & set(have))
            size = sum(sets[k].get("unpacked_size", 0) for k in keys) if all(k in sets for k in keys) else None
            rows.append((title, keys, bool(set(direct) & in_use), bool(set(keys) & new), size))
        for slot in ("icons", "cursor", "windows"):
            for m in self.mods[slot].values():
                direct = [k for k in download.module_sets(slot, m) if k in have]
                if direct:
                    add(f"{SLOT_INFO[slot][0]} · {pick(m['name'])}", direct)
        if "wallpapers/caramos-wallpapers" in have:
            add(tr("Hình nền của các kiểu"), ["wallpapers/caramos-wallpapers"])
        return rows

    def _sets_dialog(self):
        """Bộ đã tải về (design 7.8): each part of a look downloaded for this account, its size, "Có bản mới" with
        Cập nhật, and Xoá for those no look in use needs."""
        group = Adw.PreferencesGroup(description=tr(
            "Các bộ biểu tượng, theme, con trỏ và hình nền mà CaramOS Looks đã tải cho tài khoản này. Bộ của giao "
            "diện đang dùng tự cập nhật mỗi khi mở CaramOS Looks. Bộ đã xoá sẽ được tải lại khi bạn chọn giao diện "
            "cần đến nó."))
        page = Adw.PreferencesPage()
        page.add(group)
        toasts = Adw.ToastOverlay(child=page)
        view = Adw.ToolbarView(content=toasts)
        view.add_top_bar(Adw.HeaderBar())
        rows = []

        def fill():
            for r in rows:
                group.remove(r)
            rows.clear()
            found = self._downloaded()
            if not found:
                r = Adw.ActionRow(title=tr("Chưa tải bộ nào"), subtitle=tr(
                    "Bộ của giao diện Windows và macOS chỉ tải về khi bạn chọn giao diện đó."), use_markup=False)
                group.add(r)
                rows.append(r)
            for title, keys, used, new, size in found:
                bits = ([tr("Đang dùng")] if used else []) + ([tr("Có bản mới")] if new else []) + (
                    [tr("{size} MB").format(size=megabytes(size))] if size else [])
                r = Adw.ActionRow(title=title, subtitle=" · ".join(bits), use_markup=False)
                if new:
                    b = Gtk.Button(label=tr("Cập nhật"), valign=Gtk.Align.CENTER)
                    b.connect("clicked", lambda _b, keys=keys, title=title, r=r: update(keys, title, r))
                    r.add_suffix(b)
                if not used:
                    b = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"],
                                   tooltip_text=tr("Xoá bộ này"))
                    b.update_property([Gtk.AccessibleProperty.LABEL], [tr("Xoá bộ {name}").format(name=title)])
                    b.connect("clicked", lambda _b, keys=keys, title=title, r=r: delete(keys, title, r))
                    r.add_suffix(b)
                group.add(r)
                rows.append(r)

        def say(msg):
            toasts.add_toast(Adw.Toast(title=msg, timeout=6))
            fill()

        def update(keys, title, row):
            sets = self.manifest["sets"]
            row.set_sensitive(False)
            row.set_subtitle(tr("Đang tải bản mới…"))
            todo = [k for k in download.outdated(sets) if k in keys]
            self._run_sets(lambda: download.update(todo, sets), tr("Đã cập nhật {name}").format(name=title), say)

        def delete(keys, title, row):
            # What the other downloaded parts or the look in use still need stays.
            others = {k for t, ks, *_ in self._downloaded() if t != title for k in ks} | self._in_use()
            row.set_sensitive(False)
            self._run_sets(lambda: [download.remove(k) for k in keys if k not in others],
                           tr("Đã xoá {name}").format(name=title), say)
        fill()
        Adw.Dialog(title=tr("Bộ đã tải về"), content_width=520, content_height=560, child=view).present(self)

    def _about(self):
        """Giới thiệu và ghi công, in Vietnamese (Adw.AboutDialog's own words are English on CaramOS)."""
        source = {}
        try:
            for line in (HERE / "SOURCE").read_text(encoding="utf-8").splitlines():
                key, _, value = line.partition(" ")
                source[key] = value
        except OSError:
            pass
        try:
            credits = json.loads((HERE / "credits.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            credits = []
        page = Adw.PreferencesPage()
        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_bottom=6)
        top.append(Gtk.Image(icon_name=ICON, pixel_size=96))
        top.append(Gtk.Label(label=tr("CaramOS Looks"), css_classes=["title-1"]))
        top.append(Gtk.Label(label=tr("Phiên bản {version} (beta)").format(
                             version=source.get('version', tr('đang phát triển')).removeprefix('v')),
                             css_classes=["dim-label"]))
        top.append(Gtk.Label(label=tr("Đổi giao diện CaramOS: chọn nhanh một giao diện có sẵn, hoặc chỉnh riêng từng "
                                      "phần như thanh tác vụ, menu Start, biểu tượng, con trỏ chuột, hình nền."),
                             wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=44, margin_top=6))
        head = Adw.PreferencesGroup()
        head.add(top)
        page.add(head)

        def link(group, title, subtitle, uri):
            row = Adw.ActionRow(title=title, subtitle=subtitle, activatable=True, use_markup=False)
            row.add_suffix(Gtk.Image(icon_name="adw-external-link-symbolic"))
            row.connect("activated", lambda _r: Gtk.UriLauncher(uri=uri).launch(self, None, None, None))
            group.add(row)
        repo = "https://github.com/VN-Linux-Family/caramos-looks"
        made = Adw.PreferencesGroup(title=tr("Dự án"))
        link(made, "VN Linux Family", tr("Mã nguồn của CaramOS Looks, giấy phép GPL-3.0"), repo)
        link(made, tr("Báo lỗi"), tr("Trên GitHub; cũng có thể gửi qua Feedback & Help của CaramOS"), repo + "/issues")
        page.add(made)
        thanks = Adw.PreferencesGroup(title=tr("Ghi công"),
                                      description=tr("Các bộ giao diện và biểu tượng lấy từ những dự án này, CaramOS chỉnh "
                                                     "lại cho hợp và giữ nguyên giấy phép."))
        for c in credits:
            link(thanks, f"{c['name']}, {KINDS.get(c['kind'], c['kind'])}", f"{c['author']} · {c['license']}",
                 c["upstream"])
        thanks.add(Adw.ActionRow(title=tr("Logo khế, hình nền và các kiểu"), subtitle=tr("Dự án CaramOS · GPL-3.0"),
                                 use_markup=False))
        page.add(thanks)
        view = Adw.ToolbarView(content=page)
        view.add_top_bar(Adw.HeaderBar())
        Adw.Dialog(title=tr("Giới thiệu và ghi công"), content_width=460, content_height=640, child=view).present(self)

    # ------------------------------------------------------------ Hoàn tác and "Giữ giao diện này?"
    def _undo(self, args=("undo",), toast=tr("Đã trở lại giao diện trước"), then=None):
        if self.applying:
            return
        self._stop_asking()

        def done(code, _err):
            if code == 0:
                self._reload_state()
                if toast:
                    self.toasts.add_toast(Adw.Toast(title=toast))
                if XFCE and then is None:
                    GLib.idle_add(self._greeter_after_apply)
            elif code != engine.NOTHING_TO_UNDO:
                self._failed(tr("Không quay lại được"), _err)
            if then:
                then()
        self._run_engine(list(args), None, tr("Đang quay lại…"), done)

    def _ask_keep(self):
        engine.PENDING.write_text(json.dumps({"engine": str(HERE / "engine.py"), "since": time.time()}),
                                  encoding="utf-8")
        self.left = KEEP_SECONDS
        self.back_btn.set_label(tr("Quay lại ({seconds})").format(seconds=self.left))
        self.keep_bar.set_reveal_child(True)
        self.keep_timer = GLib.timeout_add_seconds(1, self._tick)

    def _tick(self):
        self.left -= 1
        if self.left > 0:
            self.back_btn.set_label(tr("Quay lại ({seconds})").format(seconds=self.left))
            return True
        self.keep_timer = 0
        self._go_back()
        return False

    def _stop_asking(self):
        if self.keep_timer:
            GLib.source_remove(self.keep_timer)
            self.keep_timer = 0
        self.keep_bar.set_reveal_child(False)

    def _keep(self):
        self._stop_asking()
        engine.PENDING.unlink(missing_ok=True)
        self.toasts.add_toast(Adw.Toast(title=tr("Đã giữ giao diện này")))
        if XFCE:
            GLib.idle_add(self._greeter_after_apply)
        self._schedule_auto()  # what was changed while asked

    def _go_back(self):
        self._undo()  # the engine takes the pending mark away once it is back

    def _go_back_for_last_time(self):
        self._undo(("undo", "--pending", "--quiet"),
                   tr("Giao diện đã trở lại như trước, vì bạn chưa bấm Giữ sau lần đổi vừa rồi."))
        return False

    def _on_close(self, _win):
        """Closing the window while it asks means no: go back first, then close."""
        if not self.keep_timer:
            return False
        app = self.get_application()
        app.hold()
        self.set_visible(False)

        def closed():
            app.release()
            self.destroy()
        self._undo(toast=None, then=closed)
        return True


ICON = "caramos-customize"  # caramos-customize.desktop's (caramos-ota, on the CaramOS apps' plate): the window's icon in Xfce's window list too
# The window's WM_CLASS, as the menu entry's name: started as customize.py, Xfce's top bar named it "customize.py" and
# the taskbars did not match the window to caramos-customize.desktop (VM, 18/12).
GLib.set_prgname(ICON)


def busy_cover():
    """(cover, label): what lies over the whole window while the engine runs (Owner 18/12: after Áp dụng the window
    could still be changed, and Áp dụng was gone after with changes left). It takes the pointer; hidden at first."""
    cover = Gtk.Box(css_classes=["busy-cover"], visible=False, can_target=True, halign=Gtk.Align.FILL,
                    valign=Gtk.Align.FILL, hexpand=True, vexpand=True)
    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["busy-card"],
                   halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True)
    spinner = Gtk.Spinner(spinning=True, width_request=32, height_request=32, halign=Gtk.Align.CENTER)
    label = Gtk.Label(wrap=True, max_width_chars=40, justify=Gtk.Justification.CENTER)
    card.append(spinner)
    card.append(label)
    cover.append(card)
    return cover, label


def side_row(icon, title):
    """A part's row in the sidebar: its icon, its name, and a line on the right (set_side_line). Owner (18/12, real
    machine): "Menu Start  Bảng ứng dụng CaramOS (đã chỉnh)" was wider than the sidebar, which then scrolled sideways
    and cut the icons in half: the line shortens with "…" and the name never does."""
    box = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=6, margin_end=6)
    box.append(Gtk.Image(icon_name=icon))
    box.append(Gtk.Label(label=title, xalign=0))
    row = Gtk.ListBoxRow(child=box)
    row.sub = Gtk.Label(css_classes=["dim-label", "caption"], xalign=1, hexpand=True,
                        ellipsize=Pango.EllipsizeMode.END, max_width_chars=1)
    box.append(row.sub)
    return row


def set_side_line(row, text):
    """The line on the right of a sidebar row, its whole text as a tooltip when "…" shortens it."""
    row.sub.set_label(text)
    row.sub.set_tooltip_text(text or None)


def side_scroll(sidebar):
    """The sidebar scrolls up and down only (side_row)."""
    return Gtk.ScrolledWindow(child=sidebar, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)


class Beside(Adw.ApplicationWindow):
    """In place of CaramOS Looks in an Xfce or a Cinnamon that is not CaramOS's own (engine.beside()): why nothing can be
    changed here, and where it can."""

    def __init__(self, app):
        super().__init__(application=app, title=tr("CaramOS Looks"), default_width=560, default_height=400)
        title, why, elsewhere = engine.beside_words()
        if shutil.which("xfce4-session" if engine.desktop() == "cinnamon" else "cinnamon-session"):
            why += " " + elsewhere
        view = Adw.ToolbarView(content=Adw.StatusPage(icon_name=ICON, title=title, description=why))
        view.add_top_bar(Adw.HeaderBar(show_title=False, css_classes=["flat"]))
        self.set_content(view)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="net.vietnamlinuxfamily.caramos.Customize",
                         flags=Gio.ApplicationFlags.HANDLES_OPEN)
        Gtk.Window.set_default_icon_name(ICON)
        self.first_run = False
        self.page = None
        self.add_main_option("first-run", 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
                             tr("Hỏi \"Chọn giao diện quen thuộc\" ở lần đăng nhập đầu (chỉ khi còn dấu first-run)"), None)
        self.add_main_option("page", 0, GLib.OptionFlags.NONE, GLib.OptionArg.STRING,
                             tr("Mở thẳng một trang: {pages}").format(pages=", ".join(PAGES + ["machine"])), tr("TÊN"))
        # The page goes through an action: when CaramOS Looks is open already, the running one turns to it.
        action = Gio.SimpleAction.new("page", GLib.VariantType.new("s"))
        action.connect("activate", self._on_page_action)
        self.add_action(action)

    def do_handle_local_options(self, options):
        if options.contains("first-run"):
            if not engine.first_run_wanted():
                return 0
            self.first_run = True
        elif options.contains("page"):
            page = options.lookup_value("page", GLib.VariantType.new("s")).get_string()
            if page in PAGES or page == "machine" or any(page in v for v in PAGE_SLOTS.values()):
                self.register(None)
                self.activate_action("page", GLib.Variant("s", page))
            else:
                print(f"caramos-customize: no page {page!r} here; pages: {', '.join(PAGES + ['machine'])}",
                      file=sys.stderr)
        return -1

    def _on_page_action(self, _action, value):
        self.page = value.get_string()
        win = self.props.active_window
        if isinstance(win, Window):
            win.show_page(self.page)
            self.page = None

    def do_activate(self):
        win = self.props.active_window
        if not win:
            css = CSS
            if self.first_run:
                import firstrun
                css += firstrun.CSS
            prov = Gtk.CssProvider()
            prov.load_from_data(css)
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            win = Beside(self) if engine.beside() else firstrun.Chooser(self) if self.first_run else Window(self)
            if self.page and isinstance(win, Window):
                win.show_page(self.page)
            self.page = None
        win.present()

    def do_open(self, files, *_hint):
        """caramos-customize FILE.caramos-look (double-click in the file manager): the window, with the file."""
        self.activate()
        if files and files[0].get_path() and isinstance(self.props.active_window, Window):
            self.props.active_window.open_file(files[0].get_path())


if __name__ == "__main__":
    App().run([sys.argv[0]] + sys.argv[1:])
