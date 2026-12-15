"""Widget helpers shared by the two windows, in the look of Customize (caramos-looks): libadwaita's header bars and
boxed lists, the system's accent colour, sentences instead of chips. User data (names in certificates, file names)
is always shown as plain text, never as markup."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from .. import data_dir  # noqa: E402
from ..i18n import _  # noqa: E402


def load_css() -> None:
    display = Gdk.Display.get_default()
    if display is None:
        return
    base = Gtk.CssProvider()
    base.load_from_path(str(data_dir() / "style.css"))
    Gtk.StyleContext.add_provider_for_display(display, base, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    dark = Gtk.CssProvider()
    dark.load_from_path(str(data_dir() / "style-dark.css"))
    manager = Adw.StyleManager.get_default()

    def apply(*_args) -> None:
        if manager.get_dark():
            Gtk.StyleContext.add_provider_for_display(display, dark, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        else:
            Gtk.StyleContext.remove_provider_for_display(display, dark)

    manager.connect("notify::dark", apply)
    apply()


def label(text: str, *classes: str, wrap: bool = True, selectable: bool = False, xalign: float = 0.0) -> Gtk.Label:
    widget = Gtk.Label(label=text, xalign=xalign, selectable=selectable, wrap=wrap)
    widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    for css_class in classes:
        widget.add_css_class(css_class)
    return widget


def secondary(text: str, *classes: str, **kwargs) -> Gtk.Label:
    return label(text, "dim-label", "secondary", *classes, **kwargs)


def row(title: str, subtitle: str = "", problem: bool = False) -> Adw.ActionRow:
    item = Adw.ActionRow(title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(subtitle))
    item.set_subtitle_selectable(True)
    item.set_title_lines(0)
    item.set_subtitle_lines(0)
    if problem:
        item.add_css_class("problem-row")
        icon = Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
        icon.add_css_class("problem")
        icon.set_tooltip_text(_("Needs attention"))
        item.add_suffix(icon)
    return item


def page(*children: Gtk.Widget) -> Gtk.ScrolledWindow:
    """A scrolling page: a clamp of 720px with the 24px window margins."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, margin_top=24, margin_bottom=24,
                  margin_start=24, margin_end=24)
    for child in children:
        box.append(child)
    clamp = Adw.Clamp(maximum_size=720, child=box)
    return Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)


# From WIDE_FROM px of window width (a maximized window on 1366x768 and up) the signing form is WIDE_WIDTH wide, in two
# columns: one 720 px column was a strip down the middle of a Full HD screen (owner, 7/12), and it needed scrolling
# on a 768 px high screen.
WIDE_FROM = 1000
WIDE_WIDTH = 1100


def form_page(intro: Gtk.Widget, left: list, right: list, bar: Gtk.Widget) -> Gtk.Box:
    """A form: the intro, then the groups of left and of right one under the other, or side by side from WIDE_FROM px
    of window width; under it the bar (the hint at the left, the main button at the right) in line with the groups."""

    columns = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
    for groups in (left, right):
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, valign=Gtk.Align.START)
        for group in groups:
            column.append(group)
        columns.append(column)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, margin_top=24, margin_bottom=24,
                  margin_start=24, margin_end=24)
    box.append(intro)
    box.append(columns)
    # No easing between the window's width and the clamp's (tightening threshold = maximum), so that the bar's
    # clamp lines up at every width.
    clamp = Adw.Clamp(maximum_size=720, tightening_threshold=720, child=box)
    scroll = Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
    # The bar's 24 px padding (style.css) matches the page's margins, so its clamp is the page's less 48 px.
    bar_clamp = Adw.Clamp(maximum_size=720 - 48, tightening_threshold=720 - 48, child=bar)
    bar_box = Gtk.Box()
    bar_box.add_css_class("action-bar")
    bar_clamp.set_hexpand(True)
    bar_box.append(bar_clamp)

    # A breakpoint bin needs a size of its own: about the smallest window's, without the header bar and the bar.
    responsive = Adw.BreakpointBin(child=scroll, width_request=360, height_request=200, vexpand=True)
    wide = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(f"min-width: {WIDE_FROM}px"))
    wide.add_setter(clamp, "maximum-size", WIDE_WIDTH)
    wide.add_setter(clamp, "tightening-threshold", WIDE_WIDTH)
    wide.add_setter(bar_clamp, "maximum-size", WIDE_WIDTH - 48)
    wide.add_setter(bar_clamp, "tightening-threshold", WIDE_WIDTH - 48)
    wide.add_setter(columns, "orientation", Gtk.Orientation.HORIZONTAL)
    wide.add_setter(columns, "homogeneous", True)
    responsive.add_breakpoint(wide)

    form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    form.append(responsive)
    form.append(bar_box)
    return form


def status_page(icon: str, title: str, description: str = "", *buttons: Gtk.Widget,
                child: Optional[Gtk.Widget] = None) -> Adw.StatusPage:
    status = Adw.StatusPage(title=GLib.markup_escape_text(title), description=GLib.markup_escape_text(description))
    if icon:
        status.set_icon_name(icon)
    if buttons or child:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER)
        if child:
            box.append(child)
        for button in buttons:
            box.append(button)
        status.set_child(box)
    return status


def pill(text: str, callback: Callable[..., None], suggested: bool = False) -> Gtk.Button:
    button = Gtk.Button(label=text, halign=Gtk.Align.CENTER)
    button.add_css_class("pill")
    if suggested:
        button.add_css_class("suggested-action")
    button.connect("clicked", callback)
    return button


def when(moment: Optional[dt.datetime]) -> str:
    """A time in the computer's own time zone, as people write it in Vietnam: 16:45 ngày 28/11/2026."""

    if moment is None:
        return ""
    if moment.tzinfo is not None:
        moment = moment.astimezone()
    return _("%(time)s on %(date)s") % {"time": moment.strftime("%H:%M"), "date": moment.strftime("%d/%m/%Y")}


def day(moment: Optional[dt.datetime | str]) -> str:
    if moment is None or moment == "":
        return ""
    if isinstance(moment, str):
        moment = dt.date.fromisoformat(moment[:10])
    return moment.strftime("%d/%m/%Y")


def pdf_filter() -> Gio.ListStore:
    pdf = Gtk.FileFilter(name=_("PDF files"))
    pdf.add_mime_type("application/pdf")
    pdf.add_suffix("pdf")
    filters = Gio.ListStore.new(Gtk.FileFilter)
    filters.append(pdf)
    return filters


def open_folder(path: Path) -> None:
    Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).open_containing_folder(None, None, None)
