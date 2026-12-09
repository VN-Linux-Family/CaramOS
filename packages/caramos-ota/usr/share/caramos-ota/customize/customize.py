#!/usr/bin/python3
"""Tùy biến: every screen is built from the modules' module.json; nothing here knows a module by name.

Changes are collected and applied once, with "Áp dụng" (engine.py active), so Cinnamon reloads once per apply.
"""
import json
import pathlib
import subprocess
import sys
import threading

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine  # noqa: E402

SLOT_INFO = {
    "icons": ("Icon", "applications-graphics-symbolic"),
    "cursor": ("Con trỏ chuột", "input-mouse-symbolic"),
    "wallpaper": ("Hình nền", "preferences-desktop-wallpaper-symbolic"),
    "taskbar": ("Thanh tác vụ", "view-app-grid-symbolic"),
    "topbar": ("Thanh trên", "go-top-symbolic"),
    "start-button": ("Nút Start", "starred-symbolic"),
    "start-menu": ("Menu Start", "view-grid-symbolic"),
    "control-center": ("Control Center", "emblem-system-symbolic"),
    "today": ("Hôm nay", "x-office-calendar-symbolic"),
    "clock": ("Đồng hồ", "preferences-system-time-symbolic"),
    "windows": ("Cửa sổ", "focus-windows-symbolic"),
    "files": ("Tệp", "folder-symbolic"),
}
POINTERS = ("left_ptr", "hand2", "xterm", "watch")  # what a cursor module's card shows; tools/previews.py draws the same
PAGE_ORDER = ["presets", "taskbar", "start-button", "start-menu", "control-center", "topbar", "today", "clock",
              "icons", "windows", "wallpaper", "cursor", "files"]
CSS = b"""
.thumb { border-radius: 8px; }
.thumb-frame { border-radius: 10px; padding: 3px; border: 2px solid transparent; }
.thumb-frame.picked { border-color: @accent_bg_color; }
.value { font-variant-numeric: tabular-nums; min-width: 52px; }
.pick { border-radius: 10px; padding: 6px; border: 2px solid transparent; }
.pick.picked { border-color: @accent_bg_color; background: alpha(@accent_bg_color, 0.08); }
.strip { margin-top: 6px; }
.logo-tile { background-color: #8b939c; border-radius: 10px; padding: 8px; }
.part-row .dim-label { font-size: 0.9em; }
"""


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


def vi(d):
    if isinstance(d, dict):
        return d.get("vi") or d.get("en") or ""
    return str(d or "")


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Tùy biến", default_width=1180, default_height=780)
        self.mods = engine.load_modules()
        self.presets = {p.stem: engine.load_preset(p.stem) for p in sorted(engine.PRESETS.glob("*.json"))}
        self.state = self._initial_state()
        self.applying = False

        self.split = Adw.NavigationSplitView(min_sidebar_width=300, max_sidebar_width=340, sidebar_width_fraction=0.3)
        self.sidebar = Gtk.ListBox(css_classes=["navigation-sidebar"])
        self.sidebar.connect("row-selected", self._on_page)
        side_page = Adw.NavigationPage(title="Tùy biến")
        side_view = Adw.ToolbarView()
        side_view.add_top_bar(Adw.HeaderBar())
        side_view.set_content(Gtk.ScrolledWindow(child=self.sidebar, vexpand=True))
        side_page.set_child(side_view)
        self.split.set_sidebar(side_page)

        self.content_page = Adw.NavigationPage(title="")
        self.content_view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.status = Gtk.Label(css_classes=["dim-label"])
        self.spinner = Gtk.Spinner()
        self.apply_btn = Gtk.Button(label="Áp dụng", css_classes=["suggested-action"], sensitive=False)
        self.apply_btn.connect("clicked", self._apply)
        header.pack_end(self.apply_btn)
        header.pack_end(self.spinner)
        header.pack_end(self.status)
        self.content_view.add_top_bar(header)
        self.toasts = Adw.ToastOverlay()
        self.content_view.set_content(self.toasts)
        self.content_page.set_child(self.content_view)
        self.split.set_content(self.content_page)
        self.set_content(self.split)

        for key in PAGE_ORDER:
            title, icon = ("Chọn nhanh", "view-paged-symbolic") if key == "presets" else SLOT_INFO[key]
            box = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=6, margin_end=6)
            box.append(Gtk.Image(icon_name=icon))
            label = Gtk.Label(label=title, xalign=0, hexpand=True)
            box.append(label)
            row = Gtk.ListBoxRow(child=box)
            row.key = key
            row.sub = Gtk.Label(css_classes=["dim-label", "caption"], xalign=1)
            box.append(row.sub)
            self.sidebar.append(row)
        self._refresh_sidebar()
        self.sidebar.select_row(self.sidebar.get_row_at_index(0))

    # ------------------------------------------------------------ state
    def _initial_state(self):
        try:
            a = json.loads(engine.ACTIVE.read_text(encoding="utf-8"))
            return {"preset": a.get("preset"), "variant": a.get("variant", "light"),
                    "modules": a["modules"], "pins": a.get("pins"), "edited": False}
        except (OSError, ValueError, KeyError):
            p = self.presets["caramos"]
            return {"preset": "caramos", "variant": p["variant"], "modules": json.loads(json.dumps(p["modules"])),
                    "pins": p.get("pins"), "edited": False}

    def _sel(self):
        return engine.resolve(self.mods, self.state["modules"], self.state["variant"])

    def _changed(self):
        self.state["edited"] = True
        self.apply_btn.set_sensitive(not self.applying)
        self.status.set_label("Có thay đổi chưa áp dụng")
        self._refresh_sidebar()

    def _refresh_sidebar(self):
        sel = self._sel()
        i = 0
        while (row := self.sidebar.get_row_at_index(i)) is not None:
            if row.key == "presets":
                p = self.presets.get(self.state["preset"])
                name = vi(p["name"]).replace(" sáng", "").replace(" tối", "") if p else ""
                row.sub.set_label(name + (" (đã chỉnh)" if self.state["edited"] else ""))
            else:
                row.sub.set_label(self._summary(row.key, sel[row.key]))
            i += 1

    def _summary(self, slot, chosen):
        """What the sidebar shows for a part: the module's name, or its main value when the name says nothing."""
        m = self.mods[slot][chosen["use"]]
        name = vi(m["name"])
        if slot == "wallpaper":
            return "CaramOS" if chosen.get("file") == "caramos" else pathlib.Path(chosen.get("file", "")).stem
        opts = m.get("options", [])
        if name.lower() != SLOT_INFO[slot][0].lower() and not any(o["type"] == "image" for o in opts):
            return name
        for o in sorted(opts, key=lambda o: o["type"] != "image"):
            if o["type"] in ("choice", "image"):
                return next((vi(c["label"]) for c in o["choices"] if c["value"] == chosen.get(o["key"])), name)
        return "Có"

    # ------------------------------------------------------------ pages
    def _on_page(self, box, row):
        if row is None:
            return
        page = Adw.PreferencesPage()
        if row.key == "presets":
            self._presets_page(page)
            self.content_page.set_title("Chọn nhanh")
        else:
            self._slot_page(page, row.key)
            self.content_page.set_title(SLOT_INFO[row.key][0])
        self.toasts.set_child(page)
        self.current = row.key

    def _rerender(self):
        row = self.sidebar.get_selected_row()
        self._on_page(self.sidebar, row)

    def _presets_page(self, page):
        g = Adw.PreferencesGroup(title="Bạn quen dùng máy nào?",
                                 description="Bấm một kiểu để chọn sẵn mọi phần cho giống máy đó. Sau đó đổi phần nào "
                                             "cũng được, ví dụ giữ kiểu Windows mà vẫn bật Thanh trên.")
        first = None
        base = {}
        for pid, p in self.presets.items():
            stem = pid.rsplit("-", 1)[0] if pid.endswith(("-light", "-dark")) else pid
            base.setdefault(stem, p)
        for stem, p in base.items():
            check = Gtk.CheckButton(group=first, valign=Gtk.Align.CENTER)
            first = first or check
            cur = (self.state["preset"] or "").rsplit("-", 1)[0] if (self.state["preset"] or "").endswith(("-light", "-dark")) else self.state["preset"]
            check.set_active(stem == cur)
            row = Adw.ActionRow(title=vi(p["name"]).replace(" sáng", "").replace(" tối", ""), activatable_widget=check)
            row.set_subtitle(vi(p.get("summary", "")))
            row.add_prefix(check)
            check.connect("toggled", self._pick_preset, stem)
            g.add(row)
        page.add(g)
        g2 = Adw.PreferencesGroup(title="Sáng hay tối")
        first = None
        for v, name in (("light", "Sáng"), ("dark", "Tối")):
            check = Gtk.CheckButton(group=first, valign=Gtk.Align.CENTER, active=self.state["variant"] == v)
            first = first or check
            row = Adw.ActionRow(title=name, activatable_widget=check)
            row.add_prefix(check)
            check.connect("toggled", self._pick_variant, v)
            g2.add(row)
        page.add(g2)
        sel = self._sel()
        g3 = Adw.PreferencesGroup(title="Từng phần đang chọn", description="Bấm vào một phần để đổi riêng phần đó.")
        for i, key in enumerate(PAGE_ORDER):
            if key == "presets":
                continue
            row = Adw.ActionRow(title=SLOT_INFO[key][0], activatable=True, css_classes=["part-row"])
            row.add_prefix(Gtk.Image(icon_name=SLOT_INFO[key][1]))
            row.add_suffix(Gtk.Label(label=self._summary(key, sel[key]), css_classes=["dim-label"]))
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.connect("activated", lambda _r, n=i: self.sidebar.select_row(self.sidebar.get_row_at_index(n)))
            g3.add(row)
        page.add(g3)

    def _pick_preset(self, check, stem):
        if not check.get_active():
            return
        pid = stem if stem in self.presets else f"{stem}-{self.state['variant']}"
        p = self.presets[pid]
        self.state.update(preset=pid, variant=p["variant"], modules=json.loads(json.dumps(p["modules"])), pins=p.get("pins"))
        self._changed()
        self.state["edited"] = False
        self._refresh_sidebar()
        GLib.idle_add(self._rerender)

    def _pick_variant(self, check, v):
        if not check.get_active() or self.state["variant"] == v:
            return
        self.state["variant"] = v
        pid = self.state["preset"] or ""
        stem = pid.rsplit("-", 1)[0]
        if pid.endswith(("-light", "-dark")) and not self.state["edited"] and f"{stem}-{v}" in self.presets:
            p = self.presets[f"{stem}-{v}"]
            self.state.update(preset=p["id"], modules=json.loads(json.dumps(p["modules"])))
        # Options that differ between light and dark (colours) go back to the new variant's default.
        for slot, chosen in self.state["modules"].items():
            m = self.mods[slot].get(chosen.get("use"))
            for o in (m or {}).get("options", []):
                if isinstance(o["default"], dict) and o["key"] in chosen:
                    chosen.pop(o["key"])
        edited = self.state["edited"]
        self._changed()
        self.state["edited"] = edited
        self._refresh_sidebar()
        GLib.idle_add(self._rerender)

    def _slot_page(self, page, slot):
        sel = self._sel()[slot]
        mods = self.mods[slot]
        if any("preview_icons" in m or "preview_cursor" in m for m in mods.values()):
            page.add(self._preview_group(slot, mods, sel["use"]))
        elif len(mods) > 1:
            g = Adw.PreferencesGroup(title="Kiểu")
            first = None
            for mid, m in mods.items():
                check = Gtk.CheckButton(group=first, valign=Gtk.Align.CENTER, active=mid == sel["use"])
                first = first or check
                row = Adw.ActionRow(title=vi(m["name"]), subtitle=vi(m.get("description", "")), activatable_widget=check)
                row.add_prefix(check)
                check.connect("toggled", self._pick_module, slot, mid)
                g.add(row)
            page.add(g)
        m = mods[sel["use"]]
        opts = m.get("options", [])
        basic = [o for o in opts if not o.get("advanced")]
        adv = [o for o in opts if o.get("advanced")]
        if basic:
            g = Adw.PreferencesGroup(title="Tùy chỉnh" if len(mods) > 1 else "")
            for o in basic:
                g.add(self._option_row(slot, o, sel[o["key"]]))
            page.add(g)
        if adv:
            g = Adw.PreferencesGroup()
            exp = Adw.ExpanderRow(title="Nâng cao")
            for o in adv:
                exp.add_row(self._option_row(slot, o, sel[o["key"]]))
            g.add(exp)
            page.add(g)
        if not opts and len(mods) <= 1:
            g = Adw.PreferencesGroup(description="Phần này không có gì để chỉnh.")
            page.add(g)

    def _preview_group(self, slot, mods, current):
        g = Adw.PreferencesGroup(title="Chọn bộ " + SLOT_INFO[slot][0].lower())
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=2, min_children_per_line=1,
                           column_spacing=8, row_spacing=8, homogeneous=True)
        cards = []
        variant = self.state["variant"]
        for mid, m in mods.items():
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["pick", "card"])
            card.append(Gtk.Label(label=vi(m["name"]), xalign=0, css_classes=["heading"], margin_start=6, margin_top=4))
            if m.get("description"):
                card.append(Gtk.Label(label=vi(m["description"]), xalign=0, css_classes=["dim-label", "caption"],
                                      margin_start=6))
            strip = Gtk.Box(spacing=10, css_classes=["strip"], margin_start=6, margin_bottom=6, margin_end=6)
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
            if mid == current:
                card.add_css_class("picked")
            click = Gtk.GestureClick()

            def chosen(_g, _n, _x, _y, mid=mid, me=card):
                for other in cards:
                    other.remove_css_class("picked")
                me.add_css_class("picked")
                if self.state["modules"].get(slot, {}).get("use") != mid:
                    self.state["modules"][slot] = {"use": mid}
                    self._changed()
            click.connect("released", chosen)
            card.add_controller(click)
            cards.append(card)
            flow.append(card)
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

    def _pick_module(self, check, slot, mid):
        if not check.get_active() or self.state["modules"].get(slot, {}).get("use") == mid:
            return
        self.state["modules"][slot] = {"use": mid}
        self._changed()
        GLib.idle_add(self._rerender)

    def _set(self, slot, key, value):
        self.state["modules"].setdefault(slot, {"use": self._sel()[slot]["use"]})[key] = value
        self._changed()

    def _option_row(self, slot, o, value):
        t = o["type"]
        title = vi(o["label"])
        if t == "switch":
            row = Adw.SwitchRow(title=title, active=bool(value))
            row.connect("notify::active", lambda r, _p: self._set(slot, o["key"], r.get_active()))
            return row
        if t == "choice":
            labels = [vi(c["label"]) for c in o["choices"]]
            values = [c["value"] for c in o["choices"]]
            row = Adw.ComboRow(title=title, model=Gtk.StringList.new(labels))
            row.set_selected(values.index(value) if value in values else 0)
            row.connect("notify::selected", lambda r, _p: self._set(slot, o["key"], values[r.get_selected()]))
            return row
        if t == "int":
            row = Adw.ActionRow(title=title)
            unit = o.get("unit", "")
            label = Gtk.Label(label=f"{value} {unit}".strip(), css_classes=["value", "dim-label"], xalign=1)
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, o["min"], o["max"], o.get("step", 1))
            scale.set_value(value)
            scale.set_size_request(260, -1)
            scale.set_valign(Gtk.Align.CENTER)

            def moved(s):
                step = o.get("step", 1)
                v = int(round((s.get_value() - o["min"]) / step) * step + o["min"])
                label.set_label(f"{v} {unit}".strip())
                self._set(slot, o["key"], v)
            scale.connect("value-changed", moved)
            row.add_suffix(scale)
            row.add_suffix(label)
            return row
        if t == "color":
            row = Adw.ActionRow(title=title)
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
        return Adw.ActionRow(title=title, subtitle=str(value))

    def _image_row(self, slot, o, value):
        row = Adw.PreferencesRow(activatable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12, margin_bottom=12,
                      margin_start=12, margin_end=12)
        box.append(Gtk.Label(label=vi(o["label"]), xalign=0))
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=6, min_children_per_line=3,
                           column_spacing=6, row_spacing=6, homogeneous=True)
        frames = []
        for c in o["choices"]:
            f = next((engine.HERE / o["folder"]).glob(c["value"] + ".*"), None)
            if f is None:
                continue
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(f), 112, 112, True)
            frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["pick"])
            tile = Gtk.Box(css_classes=["logo-tile"], halign=Gtk.Align.CENTER)
            tile.append(Gtk.Image(paintable=Gdk.Texture.new_for_pixbuf(pb), pixel_size=48))
            frame.append(tile)
            frame.append(Gtk.Label(label=vi(c["label"]), css_classes=["caption"]))
            if c["value"] == value:
                frame.add_css_class("picked")
            click = Gtk.GestureClick()

            def chosen(_g, _n, _x, _y, v=c["value"], fr=frame):
                for other in frames:
                    other.remove_css_class("picked")
                fr.add_css_class("picked")
                self._set(slot, o["key"], v)
            click.connect("released", chosen)
            frame.add_controller(click)
            frames.append(frame)
            flow.append(frame)
        box.append(flow)
        row.set_child(box)
        return row

    def _file_row(self, slot, o, value):
        row = Adw.PreferencesRow(activatable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12, margin_bottom=12,
                      margin_start=12, margin_end=12)
        box.append(Gtk.Label(label=vi(o["label"]), xalign=0))
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, min_children_per_line=2,
                           column_spacing=6, row_spacing=6, homogeneous=True)
        folder = engine.HERE / o["folder"]
        frames = []
        for f in sorted(folder.glob("*.jpg")):
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(f), 200, 113, True)
            pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
            pic.add_css_class("thumb")
            pic.set_size_request(200, 113)
            frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["thumb-frame"])
            frame.append(pic)
            frame.append(Gtk.Label(label=f.stem, css_classes=["caption"]))
            if f.name == value:
                frame.add_css_class("picked")
            click = Gtk.GestureClick()

            def chosen(_g, _n, _x, _y, name=f.name, fr=frame):
                for other in frames:
                    other.remove_css_class("picked")
                fr.add_css_class("picked")
                self._set(slot, o["key"], name)
            click.connect("released", chosen)
            frame.add_controller(click)
            frames.append(frame)
            flow.append(frame)
        box.append(flow)
        row.set_child(box)
        return row

    # ------------------------------------------------------------ apply
    def _apply(self, _btn):
        if self.applying:
            return
        self.applying = True
        self.apply_btn.set_sensitive(False)
        self.spinner.start()
        self.status.set_label("Đang áp dụng…")
        p = self.presets.get(self.state["preset"] or "", {})
        restore = bool(p.get("restore")) and not self.state["edited"]
        data = {"schema": 1, "preset": self.state["preset"], "restore": restore, "variant": self.state["variant"],
                "modules": self._sel(), **({"pins": self.state["pins"]} if self.state.get("pins") else {})}
        engine.CONF.mkdir(parents=True, exist_ok=True)
        engine.ACTIVE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

        def work():
            p = subprocess.Popen([sys.executable, str(HERE / "engine.py"), "active"], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True)
            for line in p.stdout:
                w = line.split()
                if len(w) == 3 and w[0] == "download" and w[1].isdigit() and w[2].isdigit():
                    GLib.idle_add(self._downloading, int(w[1]), int(w[2]))
            err = p.stderr.read()
            GLib.idle_add(self._applied, p.wait(), err[-400:])
        threading.Thread(target=work, daemon=True).start()

    def _downloading(self, done, total):
        mb = lambda n: f"{n / 1e6:.1f}".replace(".", ",")  # noqa: E731
        self.status.set_label(f"Đang tải phần còn thiếu của kiểu này… {mb(done)} / {mb(total)} MB")
        return False

    def _applied(self, code, err):
        self.applying = False
        self.spinner.stop()
        self.status.set_label("")
        if code == engine.DOWNLOAD_FAILED:
            msg = next((ln[len("download-error "):] for ln in reversed(err.splitlines())
                        if ln.startswith("download-error ")), "Không tải được phần còn thiếu của kiểu này.")
            self.toasts.add_toast(Adw.Toast(title=msg, timeout=8))
        else:
            self.toasts.add_toast(Adw.Toast(title="Đã áp dụng" if code == 0 else "Không áp dụng được, xem nhật ký"))
        if code != 0:
            print(err, file=sys.stderr)
            self.apply_btn.set_sensitive(True)
        return False


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="net.vietnamlinuxfamily.caramos.Customize",
                         flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        (self.props.active_window or Window(self)).present()


if __name__ == "__main__":
    App().run([sys.argv[0]] + sys.argv[1:])
