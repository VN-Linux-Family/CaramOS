#!/usr/bin/python3
""""Chọn giao diện quen thuộc": the chooser at the first login of a new account (design 7.5).

`caramos-customize --first-run` (an autostart entry of CaramOS) shows it when ~/.config/caramos/look/first-run is
there, no look of CaramOS Looks is in use and the computer has no look for every account (/etc/caramos/look/system.json;
then the mark goes). CaramOS puts the mark in /etc/skel, so accounts made before CaramOS Looks came never see it. A card changes the desktop at
once, Sáng and Tối pick its half; Xong, Để sau or closing the window take the mark away, so it shows once.

While it is open, $XDG_RUNTIME_DIR/caramos-look-first-run holds its process id: the first-login windows of the App
Center and Driver Check wait for it, so there is one window at a time.
"""
import json
import os
import pathlib
import subprocess
import sys
import threading

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine  # noqa: E402
from words import listing, megabytes, tr  # noqa: E402

OPEN_MARK = engine.OPEN_MARK  # $XDG_RUNTIME_DIR/caramos-look-first-run
# FAMILY-light.jpg and FAMILY-dark.jpg (tools/build.py), in xfce/ as the Xfce edition shows them.
PREVIEWS = HERE / "previews" / ("xfce" if engine.desktop() == "xfce" else "")
# The looks of the chooser (design 7.5): the family of their presets, name, line. caramos is CaramOS's look since
# 1.6.0; caramos-classic (engine.CLASSIC) the one before, the desktop's own settings. Hyprland since 21/12, the
# classic one last since 22/12 (owner).
LOOKS = (
    ("caramos", "CaramOS", tr("Thanh tác vụ nổi, có lịch âm")),
    ("win", "Windows", tr("Giống Windows 11, Start ở giữa")),
    ("mac", "macOS", tr("Giống macOS, Dock ở dưới")),
    ("hypr", "Hyprland", tr("Tối giản, các thanh nổi tách rời")),
    ("caramos-classic", tr("CaramOS cổ điển"), tr("Giao diện CaramOS trước đây")),
)
COLUMNS = 3  # owner 21/12: a grid, not one long row
CLASSIC = engine.CLASSIC
# A card is drawn as CaramOS Looks's picture tiles (customize.py, .thumb-frame): the picked one has a 2 px line in the
# accent colour, no tint (owner 21/12: "Như trang Kiểu trong Looks"), and a check mark on its picture.
CSS = b"""
.first-card { padding: 0; background: none; box-shadow: none; border-radius: 12px; }
.thumb-frame { border-radius: 10px; padding: 3px; border: 2px solid transparent; }
.first-card:hover .thumb-frame { background: alpha(currentColor, 0.05); }
.thumb-frame.picked { border-color: @accent_bg_color; }
.pick-mark { background: @accent_bg_color; color: @accent_fg_color; border-radius: 999px; padding: 3px; }
.thumb { border-radius: 8px; }
"""
# The window and the looks' pictures, (window width, height, picture width, height): the looks in a grid of COLUMNS,
# bigger on a Full HD screen or larger. The pictures are 512 x 288 (build.py), shot at 1920 x 1080.
SIZES = (
    ((1600, 1000), (1440, 900, 336, 189)),
    # 224 x 126 pictures were 34 px too tall for it: the buttons at the bottom were cut at 1280 x 800 (22/12/2026).
    ((0, 0), (1120, 690, 192, 108)),
)


def chooser_size(screens):
    """The size for the smallest of the screens [(width, height)...]: the window opens on any of them."""
    width = min((w for w, _h in screens), default=0)
    height = min((h for _w, h in screens), default=0)
    return next(size for (min_w, min_h), size in SIZES if width >= min_w and height >= min_h)


def screens():
    """The monitors' (width, height), for the first size of this window and of CaramOS Looks's (customize.window_size)."""
    try:
        monitors = Gdk.Display.get_default().get_monitors()
        geometry = [monitors.get_item(i).get_geometry() for i in range(monitors.get_n_items())]
    except (AttributeError, TypeError):
        return []
    return [(g.width, g.height) for g in geometry]


def first_pick():
    """(the look on screen, the card picked, the half picked or None for the one on screen) when the chooser opens. A
    look of this chooser on screen stays picked, in its half. Else CaramOS's look since 1.6.0 is picked, in dark (owner,
    22/12: "mặc định sẽ là cái mới nhất"): a new account (no active.json) gets it at once, one that had CaramOS cổ điển
    before only with Xong (offered)."""
    try:
        a = engine.classic(json.loads(engine.ACTIVE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        a = None
    fam = engine.family(a) if isinstance(a, dict) else CLASSIC
    if fam != CLASSIC and any(fam == f for f, _n, _l in LOOKS):
        return fam, fam, None
    return CLASSIC, "caramos", "dark"


def offered():
    """Whether the picked look waits for Xong: the account had the old look before (invited by an update, or a record
    of its own). A new account's is put on the screen as the chooser opens."""
    return engine.invited() or engine.ACTIVE.exists()


def on_screen_half(dark_mode):
    """The half on the screen: the look's own when one is in use (the one engine.first_login put there before the
    desktop started is dark), else the desktop's mode (dark_mode)."""
    try:
        a = json.loads(engine.ACTIVE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "dark" if dark_mode else "light"
    if isinstance(a, dict) and not a.get("restore") and a.get("variant") in ("light", "dark"):
        return a["variant"]
    return "dark" if dark_mode else "light"


def is_dark():
    try:
        out = subprocess.run(["gsettings", "get", "org.x.apps.portal", "color-scheme"], capture_output=True,
                             text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "prefer-dark" in out


class ChooserPage(Gtk.Box):
    """The chooser itself: the cards, Sáng and Tối, the status line and the work of putting a look on the screen. The
    Chooser window below shows it alone; CaramOS's first-login welcome (caramos-ota, 1.6.0) shows it as its second
    step, after Driver Check. Its owner asks it to finish (a change under way ends first) and then to forget the marks;
    the owner keeps the pid file of $XDG_RUNTIME_DIR/caramos-look-first-run."""

    def __init__(self, on_change=None, pic_size=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER,
                         margin_start=32, margin_end=32, margin_bottom=12)
        pic_width, pic_height = pic_size or chooser_size(screens())[2:]
        on, pick, picked_half = first_pick()
        half = on_screen_half(is_dark())
        self.on_screen = (on, half)
        self.want = (pick, picked_half or half)
        self.offer = self.want[0] != on and offered()  # picked, and not on the screen before Xong
        self.view = "dark"  # owner 21/12: the chooser always opens on Tối and its pictures; the screen waits for a pick
        self.busy = False
        self.closing = False
        self.on_change = on_change or (lambda: None)
        self.done_cb = None

        self.append(Gtk.Image(file=str(HERE / "start" / "khe-color.svg"), pixel_size=40))
        invite = engine.invited()  # an update's invitation to the new look: the look on screen stays until a pick
        self.append(Gtk.Label(label=tr("CaramOS có giao diện mới") if invite else tr("Chọn giao diện quen thuộc"),
                              css_classes=["title-1"], margin_top=6))
        self.append(Gtk.Label(label=tr("Bấm Xong để dùng giao diện mới, hoặc Để sau để giữ giao diện đang dùng. Bạn có thể "
                                       "tùy chỉnh lại sau trong CaramOS Looks (beta).") if self.offer else
                              tr("Bấm vào một giao diện để dùng ngay. Bạn có thể tùy chỉnh lại sau trong CaramOS Looks "
                                 "(beta)."),
                              css_classes=["dim-label"], wrap=True, justify=Gtk.Justification.CENTER))
        # A grid of COLUMNS: full rows, the last one in the middle.
        grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER, margin_top=12)
        self.cards = {}
        row = None
        for i, (family, name, line) in enumerate(LOOKS):
            if i % COLUMNS == 0:
                row = Gtk.Box(spacing=12, homogeneous=True, halign=Gtk.Align.CENTER, valign=Gtk.Align.START)
                grid.append(row)
            card = Gtk.Button(css_classes=["first-card"], valign=Gtk.Align.START)  # never taller than its frame
            card.label = f"{name}: {line}"
            card.frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["thumb-frame"])
            card.picture = Gtk.Picture(width_request=pic_width, height_request=pic_height,
                                       content_fit=Gtk.ContentFit.COVER, css_classes=["thumb"])
            # The picked card has a check mark besides its line: colour is not the only sign (design 7.3).
            card.mark = Gtk.Image(icon_name="object-select-symbolic", pixel_size=12, css_classes=["pick-mark"],
                                  halign=Gtk.Align.END, valign=Gtk.Align.START, margin_top=8, margin_end=8,
                                  can_target=False)
            over = Gtk.Overlay(child=card.picture)
            over.add_overlay(card.mark)
            # Held to the card's size: a picture asks for its file's own size (512 px) where a row has room.
            card.frame.append(Adw.Clamp(child=over, maximum_size=pic_width, tightening_threshold=pic_width))
            card.frame.append(Gtk.Label(label=name, css_classes=["heading"], margin_top=4))
            # Wrapped to the picture's width (max_width_chars=1): every card as wide as its picture, in both rows.
            card.frame.append(Gtk.Label(label=line, css_classes=["dim-label", "caption"], wrap=True,
                                        max_width_chars=1, justify=Gtk.Justification.CENTER, margin_bottom=4))
            card.set_child(card.frame)
            card.connect("clicked", lambda _b, f=family: self._choose(family=f, half=self.view))
            row.append(card)
            self.cards[family] = card
        self.append(grid)
        halves = Gtk.Box(css_classes=["linked"], halign=Gtk.Align.CENTER, margin_top=12)
        self.light = Gtk.ToggleButton(label=tr("Sáng"), width_request=96)
        self.dark = Gtk.ToggleButton(label=tr("Tối"), width_request=96, group=self.light)
        (self.dark if self.view == "dark" else self.light).set_active(True)
        self.light.connect("toggled", self._on_half)
        halves.append(self.light)
        halves.append(self.dark)
        self.append(halves)
        status = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, margin_top=10, height_request=24)
        self.spinner = Gtk.Spinner()
        self.status = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=70)
        status.append(self.spinner)
        status.append(self.status)
        self.append(status)
        self.closing_note = Gtk.Label(label=tr("Cửa sổ sẽ tự đóng khi chuyển xong."), css_classes=["dim-label", "caption"],
                                      visible=False)
        self.append(self.closing_note)
        self._show()

    @property
    def untouched(self):
        """Nothing picked besides what is on the screen (the Chooser shows Để sau then)."""
        return self.want == self.on_screen

    def start(self):
        """Once on the screen: a new account's picked CaramOS look goes on the desktop."""
        if not self.untouched and not self.offer:
            GLib.idle_add(self._first)

    def accept(self):
        """Xong with the look only offered: it goes on the desktop now (finish waits for it)."""
        if self.offer:
            self.offer = False
            self._run()

    def _first(self):
        if not self.busy and not self.closing:
            self._run()
        return GLib.SOURCE_REMOVE

    def _show(self):
        family = self.want[0]
        for f, card in self.cards.items():
            (card.frame.add_css_class if f == family else card.frame.remove_css_class)("picked")
            card.mark.set_visible(f == family)
            card.update_property([Gtk.AccessibleProperty.LABEL],
                                 [card.label + tr(" (đang chọn)") if f == family else card.label])
            pic = PREVIEWS / f"{f}-{self.view}.jpg"
            card.picture.set_filename(str(pic) if pic.is_file() else None)
        self.on_change()

    def _on_half(self, button):
        self.view = "light" if button.get_active() else "dark"
        if self.offer:  # still only offered: its pictures, and the half Xong puts on
            self.want = (self.want[0], self.view)
            self._show()
            return
        self._choose(half=self.view)

    def _choose(self, family=None, half=None):
        if self.closing:
            return
        self.offer = False
        self.want = (family or self.want[0], half or self.want[1])
        self._show()
        if not self.busy:
            self._run()

    def _run(self):
        """Put the look chosen on the screen, in a thread; the last choice made meanwhile follows."""
        if self.want == self.on_screen:
            if self.closing:
                self._finished()
            return
        family, half = want = self.want
        name = next(n for f, n, _l in LOOKS if f == family)
        self.busy = True
        self.spinner.start()
        self.busy_status = (tr("Đang chuyển sang {name}…").format(name=name) if family.startswith("caramos") else
                            tr("Đang chuyển sang giao diện {name}…").format(name=name))
        self.status.set_label(self.busy_status)
        self.on_change()

        def work():
            code, err = 0, ""
            if family != CLASSIC:
                code, err = self._engine(["preset", engine.preset_for(family, half), "--partial"])
            elif engine.desktop() == "xfce":  # Xfce's settings are not Cinnamon's keys: CaramOS's look in that half
                code, err = self._engine(["apply"], json.dumps({"schema": 1, "preset": CLASSIC, "restore": True,
                                                                "variant": half}))
            else:
                if self.on_screen[0] != CLASSIC:  # a look of this chooser is on screen: the user's own settings back
                    code, err = self._engine(["preset", CLASSIC])
                if code == 0:
                    for schema, key, value in engine.own_variant(half == "dark"):
                        subprocess.run(["gsettings", "set", schema, key, value], check=False)
            GLib.idle_add(self._ran, want, code, err)
        threading.Thread(target=work, daemon=True).start()

    def _engine(self, args, data=None):
        p = subprocess.Popen([sys.executable, str(HERE / "engine.py"), *args], stdin=subprocess.PIPE if data else
                             subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if data:
            p.stdin.write(data)
            p.stdin.close()
        for line in p.stdout:
            w = line.split()
            if len(w) == 3 and w[0] == "download" and w[1].isdigit() and w[2].isdigit():
                GLib.idle_add(self._downloading, int(w[1]), int(w[2]))
        err = p.stderr.read()
        return p.wait(), err[-400:]

    def _downloading(self, done, total):
        if done >= total:  # all there: the look is being put on the screen now (it takes a while longer)
            self.status.set_label(self.busy_status)
            return False
        self.status.set_label(tr("Đang tải bộ biểu tượng và theme cho giao diện này… {done} / {total} MB").format(
            done=megabytes(done), total=megabytes(total)))
        return False

    def _ran(self, want, code, err):
        self.busy = False
        self.spinner.stop()
        if code == 0:
            self.on_screen = want
            # No network (design 7.5): the bars, the Start menu and the window buttons changed; the icons, theme and
            # wallpaper come when CaramOS Looks applies the look again. The window waits for Xong to say so.
            missing = engine.missing_names(engine.missing_parts()) if want[0] != CLASSIC else []
            partial = bool(missing)
            if partial:
                text, listed = tr("Đã đổi thanh tác vụ, menu Start và nút cửa sổ. {listed} của giao diện này cần mạng "
                                  "để tải về. Khi có mạng, bạn mở CaramOS Looks và bấm Áp dụng."), listing(missing)
                if ". {listed}" in text:  # at the start of a sentence
                    listed = listed[:1].upper() + listed[1:]
                self.status.set_label(text.format(listed=listed))
            else:
                self.status.set_label("")
            if partial and self.closing and want == self.want:
                self._stop_closing()
        else:
            if self.closing:  # what went wrong stays on screen; the owner's buttons close it then
                self._stop_closing()
            if code == engine.DOWNLOAD_FAILED:
                self.status.set_label(tr("Giao diện này cần tải bộ biểu tượng và theme, nhưng máy chưa có mạng. Khi có "
                                         "mạng, bạn mở CaramOS Looks để chọn lại."))
            else:
                print(err, file=sys.stderr)
                self.status.set_label(tr("Chưa chuyển được sang giao diện này. Bạn có thể chọn lại sau trong "
                                         "CaramOS Looks."))
            self.want = self.on_screen  # the cards show what is on screen again
            self.view = self.want[1]
            (self.dark if self.view == "dark" else self.light).set_active(True)
        self._show()
        self._run()
        return False

    def finish(self, done):
        """The owner is leaving the chooser (Xong, Tiếp theo, closing the window): call done now, or, while a look is
        being put on the screen (a download of its icons and theme can take minutes), once it is there. Meanwhile
        nothing more can be picked and a line says the window closes by itself."""
        if not self.busy:
            done()
            return
        self.done_cb = done
        self.closing = True
        self.lock(True)

    def _stop_closing(self):
        """A change that ended with something to read (offline, failed): the window stays, the owner's buttons work."""
        self.closing = False
        self.done_cb = None
        self.lock(False)

    def _finished(self):
        done, self.done_cb, self.closing = self.done_cb, None, False
        self.lock(False)
        if done:
            done()

    def lock(self, on):
        for widget in (*self.cards.values(), self.light, self.dark):
            widget.set_sensitive(not on)
        self.closing_note.set_visible(on)
        self.on_change()

    def forget(self):
        """The chooser is done: no more at the next login."""
        engine.FIRST_RUN.unlink(missing_ok=True)
        engine.FIRST_LOOK.unlink(missing_ok=True)


class Chooser(Adw.ApplicationWindow):
    """Today's window: the page with Để sau and Xong."""

    def __init__(self, app):
        width, height, pic_width, pic_height = chooser_size(screens())
        super().__init__(application=app, title=tr("CaramOS Looks"), default_width=width, default_height=height)
        OPEN_MARK.write_text(str(os.getpid()), encoding="utf-8")
        bottom = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_end=24, margin_bottom=20)
        self.later = Gtk.Button(label=tr("Để sau"))
        self.later.connect("clicked", lambda _b: self.close())
        self.done = Gtk.Button(label=tr("Xong"), css_classes=["suggested-action"], width_request=96)
        self.done.connect("clicked", self._on_done)
        bottom.append(self.later)
        bottom.append(self.done)
        self.page = ChooserPage(on_change=self._changed, pic_size=(pic_width, pic_height))
        # With a bigger text the cards are taller than a small screen: they scroll, the buttons below stay in sight.
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=self.page, hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar(show_title=False, css_classes=["flat"]))
        view.add_bottom_bar(bottom)
        self.set_content(view)
        self.connect("close-request", self._on_close)
        self._changed()
        self.page.start()

    def _changed(self):
        page = getattr(self, "page", None)
        if page is None:
            return
        self.later.set_visible(page.untouched or page.offer)
        for widget in (self.later, self.done):
            widget.set_sensitive(not page.closing)

    def _on_done(self, _button):
        self.page.accept()
        self.close()

    def _on_close(self, _win):
        """Xong, Để sau and the window's close button: the chooser is done. Still changing: finish that first, with
        the window on screen, and close it then."""
        if self.page.busy:
            self.page.finish(self._finish)
            return True
        self._forget()
        return False

    def _finish(self):
        self._forget()
        self.destroy()

    def _forget(self):
        self.page.forget()
        OPEN_MARK.unlink(missing_ok=True)
