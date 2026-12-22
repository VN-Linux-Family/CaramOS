"""Widget helpers shared by the Driver Check and Feedback & Help pages, after CaramOS's DESIGN.md: libadwaita's own
header bars and lists, like the App Center, with the CaramOS green and a little of its orange."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, Gtk, Pango  # noqa: E402

from caramos_ota.i18n import _  # noqa: E402

from ..analysis import ABSENT, CRITICAL, INFO, OK, TIP, WARNING  # noqa: E402

APP_DIR = Path(__file__).resolve().parents[2]
APP_ICON = "caramos-driver-check"
# /usr/share/icons/... once installed; the same path in a source tree, so a preview from the tree shows the icon too.
APP_ICON_FILE = APP_DIR.parents[1] / "icons/hicolor/256x256/apps" / f"{APP_ICON}.png"

AREA_ICONS = {
    "wifi": "network-wireless-symbolic",
    "ethernet": "network-wired-symbolic",
    "graphics": "video-display-symbolic",
    "audio": "audio-speakers-symbolic",
    "bluetooth": "bluetooth-active-symbolic",
    "camera": "camera-web-symbolic",
    "fingerprint": "auth-fingerprint-symbolic",
    "printer": "printer-symbolic",
    "other": "preferences-system-symbolic",
    "drivers": "system-software-install-symbolic",
}
LEVEL_ICONS = {
    OK: "emblem-ok-symbolic",
    TIP: "emblem-ok-symbolic",
    INFO: "dialog-information-symbolic",
    WARNING: "dialog-warning-symbolic",
    CRITICAL: "dialog-error-symbolic",
    ABSENT: "list-remove-symbolic",
}


def level_text(level: str) -> str:
    return {
        OK: _("Works"),
        TIP: _("Works"),
        INFO: _("Limited"),
        WARNING: _("Needs attention"),
        CRITICAL: _("Not working"),
        ABSENT: _("Not present"),
    }.get(level, level)


def level_label(level: str) -> Gtk.Label:
    """The state of a piece of hardware as a word at the right of its row, in the colour of the state."""

    widget = label(level_text(level), "level-text", f"level-{level}", wrap=False, xalign=1.0)
    widget.set_valign(Gtk.Align.CENTER)
    return widget


def load_css() -> None:
    display = Gdk.Display.get_default()
    # Icons the icon theme does not have: the bug of bug reports. In hicolor/, or GTK does not recolour them.
    Gtk.IconTheme.get_for_display(display).add_search_path(str(APP_DIR / "icons"))
    base = Gtk.CssProvider()
    base.load_from_path(str(APP_DIR / "style.css"))
    Gtk.StyleContext.add_provider_for_display(display, base, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    dark = Gtk.CssProvider()
    dark.load_from_path(str(APP_DIR / "style-dark.css"))
    manager = Adw.StyleManager.get_default()

    def apply(*_args) -> None:
        if manager.get_dark():
            Gtk.StyleContext.add_provider_for_display(display, dark, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        else:
            Gtk.StyleContext.remove_provider_for_display(display, dark)

    manager.connect("notify::dark", apply)
    apply()


def label(text: str, *classes: str, wrap: bool = True, xalign: float = 0.0, lines: int = 0,
          selectable: bool = False) -> Gtk.Label:
    widget = Gtk.Label(label=text, xalign=xalign)
    widget.set_wrap(wrap)
    widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if lines:
        widget.set_lines(lines)
        widget.set_ellipsize(Pango.EllipsizeMode.END)
    if selectable:
        widget.set_selectable(True)
        widget.set_can_focus(False)
    for css_class in classes:
        widget.add_css_class(css_class)
    return widget


def icon(name: str, size: int = 16, *classes: str) -> Gtk.Image:
    display = Gdk.Display.get_default()
    theme = Gtk.IconTheme.get_for_display(display) if display is not None else None
    if theme is not None and not theme.has_icon(name):
        name = "dialog-information-symbolic"
    image = Gtk.Image.new_from_icon_name(name)
    image.set_pixel_size(size)
    for css_class in classes:
        image.add_css_class(css_class)
    return image


def icon_bubble(name: str, size: int, *classes: str) -> Gtk.Widget:
    """An icon on a round tinted background (area icons of the cards, the status of the hero).

    The image itself carries the background; GTK draws the icon centred in it, and the size comes from
    the min-width/min-height of the bubble's CSS class.
    """

    image = icon(name, size, "bubble", *classes)
    image.set_halign(Gtk.Align.CENTER)
    image.set_valign(Gtk.Align.START)
    return image


def logo(size: int) -> Gtk.Widget:
    """Driver Check's icon: a chip with a tick on the teal tile."""

    display = Gdk.Display.get_default()
    theme = Gtk.IconTheme.get_for_display(display) if display is not None else None
    if theme is not None and theme.has_icon(APP_ICON):
        image = Gtk.Image.new_from_icon_name(APP_ICON)
    elif APP_ICON_FILE.is_file():
        image = Gtk.Image.new_from_gicon(Gio.FileIcon.new(Gio.File.new_for_path(str(APP_ICON_FILE))))
    else:
        image = Gtk.Image.new_from_icon_name("hardinfo")
    image.set_pixel_size(size)
    return image


def badge(text: str, *classes: str) -> Gtk.Label:
    widget = label(text, "badge", *classes, wrap=False)
    widget.set_valign(Gtk.Align.CENTER)
    return widget


def action_button(text: str, callback, *, suggested: bool = False, icon_name: str = "") -> Gtk.Button:
    """A button as DESIGN.md has it: the main one green, the others a light green (.tinted)."""

    widget = Gtk.Button()
    if icon_name:
        content = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        content.append(Gtk.Image.new_from_icon_name(icon_name))
        content.append(Gtk.Label(label=text))
        widget.set_child(content)
    else:
        widget.set_label(text)
    if suggested:
        widget.add_css_class("suggested-action")
    widget.connect("clicked", lambda _button: callback())
    return widget


def link_button(text: str, url: str) -> Gtk.Button:
    button = Gtk.Button()
    button.add_css_class("flat")
    button.add_css_class("see-more")
    content = Gtk.Box(spacing=6)
    content.append(Gtk.Label(label=text))
    content.append(Gtk.Image.new_from_icon_name("web-browser-symbolic"))
    button.set_child(content)
    button.set_tooltip_text(url)
    button.connect("clicked", lambda widget: open_uri(widget, url))
    return button


def open_uri(widget: Gtk.Widget, uri: str) -> None:
    root = widget.get_root()
    Gtk.UriLauncher.new(uri).launch(root if isinstance(root, Gtk.Window) else None, None, None, None)


def notes_text(notes) -> str:
    """The facts of a finding (what is good, what to mind) as sentences, one after the other."""

    sentences = []
    for text, _good in notes:
        text = text.strip()
        if text and not text.endswith((".", "!", "?", "…", ":")):
            text += "."
        if text:
            sentences.append(text)
    return " ".join(sentences)


def page_title(text: str, xalign: float = 0.0) -> Gtk.Label:
    return label(text, "page-title", xalign=xalign)


def secondary(text: str, *classes: str, xalign: float = 0.0) -> Gtk.Label:
    return label(text, "secondary", "dim-label", *classes, xalign=xalign)


def intro(title: str, sentence: str, notes: list[str] | tuple[str, ...] = ()) -> Gtk.Box:
    """The top of a first page, as in the App Center: the icon at 48 px, the page title, a sentence, then any
    remarks as secondary text."""

    box = Gtk.Box(spacing=16)
    image = logo(48)
    image.set_valign(Gtk.Align.START)
    box.append(image)
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
    texts.append(page_title(title))
    if sentence:
        texts.append(label(sentence, "paragraph"))
    for note in notes:
        texts.append(secondary(note, "paragraph"))
    box.append(texts)
    return box


def boxed_list() -> Gtk.ListBox:
    listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    listbox.add_css_class("boxed-list")
    return listbox


def text_row(child: Gtk.Widget) -> Gtk.ListBoxRow:
    """A row of a boxed list that holds more than a title and a line: a finding, a way to get online."""

    row = Gtk.ListBoxRow(activatable=False, selectable=False)
    row.add_css_class("text-row")
    row.set_child(child)
    return row


def section(title: str, child: Gtk.Widget, *, hint: str = "", description: str = "") -> Gtk.Box:
    """A titled group, like a libadwaita preferences group: the title and a hint at the right, a sentence, then the
    list."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    head = Gtk.Box(spacing=10)
    heading = label(title, "section-title")
    heading.set_hexpand(True)
    heading.set_valign(Gtk.Align.CENTER)
    head.append(heading)
    if hint:
        hint_label = secondary(hint, xalign=1.0)
        hint_label.set_wrap(False)
        hint_label.set_valign(Gtk.Align.CENTER)
        head.append(hint_label)
    box.append(head)
    if description:
        box.append(secondary(description, "paragraph"))
    box.append(child)
    return box


# From WIDE_FROM px of window width (a maximized window on 1366x768 and up) the results page is WIDE_WIDTH wide, in two
# columns: one 820 px column was a strip down the middle of a Full HD screen (owner, 7/12), and wider it would make
# the lines too long to read.
WIDE_FROM = 1200
WIDE_WIDTH = 1100


def clamp(child: Gtk.Widget, width: int = 820) -> Adw.Clamp:
    widget = Adw.Clamp(maximum_size=width, tightening_threshold=width - 200)
    widget.set_child(child)
    return widget


def responsive(child: Gtk.Widget, clamps: list[Adw.Clamp], setters: list[tuple[Gtk.Widget, str, object]]):
    """child in a libadwaita breakpoint bin: from WIDE_FROM px of window width, the clamps are WIDE_WIDTH wide and each
    (widget, property, value) of setters applies."""

    # A breakpoint bin needs a size of its own: the smallest window's, without the header bar and the bottom bar.
    responsive_bin = Adw.BreakpointBin(child=child, width_request=360, height_request=200, vexpand=True)
    wide = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(f"min-width: {WIDE_FROM}px"))
    for widget in clamps:
        wide.add_setter(widget, "maximum-size", WIDE_WIDTH)
        wide.add_setter(widget, "tightening-threshold", WIDE_WIDTH - 200)
    for widget, name, value in setters:
        wide.add_setter(widget, name, value)
    responsive_bin.add_breakpoint(wide)
    return responsive_bin


def scrolled(child: Gtk.Widget) -> Gtk.ScrolledWindow:
    window = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
    window.set_child(child)
    return window


def page_box(spacing: int = 24) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    box.set_margin_top(24)
    box.set_margin_bottom(32)
    box.set_margin_start(24)
    box.set_margin_end(24)
    return box


def header(title: str, subtitle: str = "") -> Adw.HeaderBar:
    bar = Adw.HeaderBar()
    bar.set_title_widget(Adw.WindowTitle(title=title, subtitle=subtitle))
    return bar


def bottom_bar(title: str, detail: str, buttons: list[Gtk.Widget], *, status: Gtk.Widget | None = None) -> Gtk.Box:
    """The bar under every page, as in the App Center: the summary at the left (and a status line that changes, such
    as the help form's), the buttons at the right with the main one last, in the same column as the page."""

    inner = Gtk.Box(spacing=12)
    totals = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
    if title:
        totals.append(label(title, "row-title", lines=1))
    if detail:
        totals.append(secondary(detail))
    if status is not None:
        totals.append(status)
    inner.append(totals)
    for widget in buttons:
        widget.set_valign(Gtk.Align.CENTER)
        inner.append(widget)
    bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    bar.add_css_class("action-bar")
    bar.append(clamp(inner))
    return bar


def log_view(text: str = "") -> tuple[Gtk.Expander, Gtk.TextView]:
    expander = Gtk.Expander(label=_("Details"))
    view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    view.add_css_class("log-view")
    view.set_left_margin(10)
    view.set_right_margin(10)
    view.set_top_margin(8)
    view.set_bottom_margin(8)
    view.get_buffer().set_text(text)
    window = Gtk.ScrolledWindow(min_content_height=180, hscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
    window.add_css_class("log-scroll")
    window.set_child(view)
    window.set_margin_top(8)
    expander.set_child(window)
    return expander, view


def append_log(view: Gtk.TextView, line: str) -> None:
    buffer = view.get_buffer()
    buffer.insert(buffer.get_end_iter(), line + "\n")
