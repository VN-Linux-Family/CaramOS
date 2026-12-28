"""The results page: what works, what needs doing (with one-click fixes) and every piece of hardware.

Laid out like the App Center (DESIGN.md): the icon, the page title and a sentence at the top, then titled boxed
lists, and the bar at the bottom with the summary at the left and the main button at the right.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from gi.repository import Adw, Gtk

from caramos_ota.i18n import _, ngettext

from .. import actions
from ..analysis import (
    ABSENT,
    INFO,
    INSTALL,
    PROBLEM_LEVELS,
    REPORT,
    TIP,
    Action,
    Finding,
    Report,
    kernel_version,
    area_label,
)
from .common import (
    AREA_ICONS,
    action_button,
    bottom_bar,
    boxed_list,
    clamp,
    header,
    icon,
    intro,
    label,
    level_label,
    link_button,
    notes_text,
    page_box,
    responsive,
    scrolled,
    secondary,
    section,
    text_row,
)


class ResultsView(Gtk.Box):
    def __init__(self, report: Report, *, came_online: bool, on_action: Callable[[Action, Finding | None], None],
                 on_install_all: Callable[[list[Action]], None], on_report: Callable[[], None],
                 on_recheck: Callable[[], None], on_close: Callable[[], None] | None,
                 on_canon_network: Callable[[], None] | None = None,
                 on_save: Callable[[], None] | None = None) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.report = report
        self.on_action = on_action
        self.on_canon_network = on_canon_network

        view = Adw.ToolbarView()
        bar = header(_("Driver Check"))
        recheck = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text=_("Check again"))
        recheck.connect("clicked", lambda _button: on_recheck())
        bar.pack_end(recheck)
        if on_save is not None:
            # A report to keep: from the USB stick, saved onto a USB drive before deciding to switch.
            save = Gtk.Button(label=_("Save report"), tooltip_text=_("Save what Driver Check found as a web page"))
            save.connect("clicked", lambda _button: on_save())
            bar.pack_end(save)
        view.add_top_bar(bar)

        content = page_box()
        content.append(self._intro(report))
        # What to do on the left and the hardware on the right on a large screen (common.WIDE_FROM); one column under
        # it, as before.
        actions = []
        if came_online and any(finding.area in {"wifi", "ethernet"} for finding in report.problems) \
                and not report.needs_connection:
            actions.append(self._online_row())
        if report.needs_connection:
            actions.append(self._connect_section(report))

        problems = [finding for finding in report.findings if finding.level in PROBLEM_LEVELS]
        suggestions = [finding for finding in report.findings if finding.level in (INFO, TIP)]
        if problems:
            actions.append(section(_("To do"), self._findings(problems),
                                   hint=ngettext("%d thing", "%d things", len(problems)) % len(problems)))
        if suggestions:
            actions.append(section(_("Suggestions"), self._findings(suggestions), hint=_("Optional")))
        hardware, wide = self._hardware(report, two_lists=not actions)
        if actions:
            columns = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
            left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, valign=Gtk.Align.START)
            for widget in actions:
                left.append(widget)
            columns.append(left)
            hardware.set_valign(Gtk.Align.START)
            columns.append(hardware)
            content.append(columns)
            wide += [(columns, "orientation", Gtk.Orientation.HORIZONTAL), (columns, "homogeneous", True)]
        else:
            content.append(hardware)

        page = clamp(content)
        view.set_vexpand(True)
        self.append(view)

        report_button = action_button(_("Ask for help"), on_report, icon_name="help-browser-symbolic")
        installs = list(report.installs)
        if installs:
            main = action_button(ngettext("Install %d driver", "Install %d drivers", len(installs)) % len(installs),
                                 lambda: on_install_all(installs), suggested=True)
        elif on_close is not None:
            main = action_button(_("Close"), on_close, suggested=True)
        else:  # inside CaramOS's welcome: its Tiếp theo is the way on
            main = None
        bar = bottom_bar(self._summary(report), self._detail(report), [report_button] + ([main] if main else []))
        view.set_content(responsive(scrolled(page), [page, bar.get_first_child()], wide))
        self.append(bar)

    # Parts -----------------------------------------------------------------------------------

    @staticmethod
    def _summary(report: Report) -> str:
        if report.needs_connection:
            return _("This computer cannot get online yet")
        if report.problems:
            count = len(report.problems)
            return ngettext("%d thing needs your attention", "%d things need your attention", count) % count
        return _("All drivers are installed")

    @staticmethod
    def _detail(report: Report) -> str:
        parts = [_("Checked at %s") % datetime.now().strftime("%H:%M")]
        if report.kernel:
            parts.append("Linux %s" % kernel_version(report.kernel))
        return ", ".join(parts)

    @staticmethod
    def _intro(report: Report) -> Gtk.Widget:
        if report.needs_connection:
            title = _("This computer cannot get online yet")
            sentence = _("Without a working network card it cannot download drivers. Get online one of the "
                         "ways below, then install the driver.")
        elif report.problems:
            count = len(report.problems)
            title = ngettext("%d thing needs your attention", "%d things need your attention", count) % count
            sentence = _("Everything else works. Follow the steps below to finish setting up this computer.")
        elif report.live:
            title = _("This computer works well with CaramOS")
            sentence = _("CaramOS found drivers for all the hardware it checked. You can install CaramOS with "
                         "confidence.")
        else:
            title = _("All drivers are installed")
            sentence = _("CaramOS found drivers for all the hardware it checked.")
        found = [area for area in report.areas if area.level != ABSENT]
        notes = [_("Checked %(kinds)d kinds of hardware; this computer has %(found)d of them.")
                 % {"kinds": len(report.areas), "found": len(found)}]
        if report.live:
            notes.append(_("You are trying CaramOS from the USB stick. After installing CaramOS, Driver Check "
                           "runs again at the first login."))
        if report.virtual:
            notes.append(_("This is a virtual machine: graphics are not checked."))
        return intro(title, sentence, notes)

    @staticmethod
    def _online_row() -> Gtk.Widget:
        box = Gtk.Box(spacing=12)
        box.append(icon("network-transmit-receive-symbolic", 20, "accent-icon"))
        box.append(label(_("You are online now. Follow the steps below."), "row-title"))
        listbox = boxed_list()
        listbox.add_css_class("online-list")
        listbox.append(text_row(box))
        return listbox

    @staticmethod
    def _connect_section(report: Report) -> Gtk.Widget:
        """Ways to get online: alternatives, so no numbers (DESIGN.md), and a last row that waits for the network."""

        listbox = boxed_list()
        ways = []
        if report.wired_port:
            ways.append(("network-wired-symbolic", _("Plug a network cable into the computer's network port.")))
        ways.append(("phone-symbolic", _(
            "Use your phone's internet: connect the phone with a USB cable and turn on USB tethering. "
            "Android: Settings → Hotspot & tethering → USB tethering. iPhone: turn on Personal Hotspot, "
            "connect the cable and tap Trust.")))
        if report.offline_media:
            ways.append(("drive-removable-media-symbolic", _(
                "No way to get online? Plug in the CaramOS USB stick: the Broadcom driver installs from it.")))
        for icon_name, text in ways:
            box = Gtk.Box(spacing=14)
            image = icon(icon_name, 20, "accent-icon")
            image.set_valign(Gtk.Align.START)
            image.set_margin_top(2)
            box.append(image)
            text_label = label(text)
            text_label.set_hexpand(True)
            box.append(text_label)
            listbox.append(text_row(box))
        waiting = Gtk.Box(spacing=14)
        waiting.append(Gtk.Spinner(spinning=True))
        waiting.append(secondary(_("Waiting for a connection… This page updates automatically.")))
        listbox.append(text_row(waiting))
        return section(_("How to get online"), listbox)

    def _findings(self, findings: list[Finding]) -> Gtk.Widget:
        listbox = boxed_list()
        for finding in findings:
            listbox.append(text_row(self._finding(finding)))
        return listbox

    def _finding(self, finding: Finding) -> Gtk.Widget:
        box = Gtk.Box(spacing=14)
        image = icon(AREA_ICONS.get(finding.area, AREA_ICONS["other"]), 24, "level-icon", f"level-{finding.level}")
        image.set_valign(Gtk.Align.START)
        image.set_margin_top(2)
        box.append(image)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        texts.append(label(finding.title, "row-title"))
        if finding.device:
            device = secondary("%s (%s)" % (finding.device, finding.device_id))
            device.set_selectable(True)
            device.set_can_focus(False)
            texts.append(device)
        detail = label(finding.detail, "paragraph")
        detail.set_margin_top(4)
        texts.append(detail)
        if finding.notes:
            texts.append(secondary(notes_text(finding.notes), "paragraph"))

        # A flow box: in a narrow window, or in a column of a large one, the link goes under the button instead of
        # making the page wider than the window. It takes the whole line: aligned to the start, GTK measured its height
        # for one width and placed it at a smaller one, so the buttons wrapped out of the card, over the next heading.
        buttons = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8, row_spacing=8,
                              max_children_per_line=4, halign=Gtk.Align.FILL)
        buttons.set_margin_top(8)
        first = True
        for action in finding.actions:
            if action.kind not in (INSTALL, REPORT) and not actions.available(action.kind):
                continue
            widget = action_button(action.label, lambda action=action: self.on_action(action, finding),
                                   suggested=first)
            if action.kind == INSTALL and not self.report.can_install(finding):
                widget.set_sensitive(False)
                widget.set_tooltip_text(_("Needs internet"))
            widget.set_halign(Gtk.Align.START)   # its own width when it has a line to itself
            buttons.append(widget)
            buttons.get_last_child().set_focusable(False)   # the button takes the focus, not its place in the box
            first = False
        if finding.link:
            link = link_button(_("This device on linux-hardware.org"), finding.link)
            if buttons.get_first_child() is None:
                link.set_margin_start(-6)   # its text lines up with the paragraphs above
            link.set_halign(Gtk.Align.START)
            buttons.append(link)
            buttons.get_last_child().set_focusable(False)
        if buttons.get_first_child() is not None:
            texts.append(buttons)
        box.append(texts)
        return box

    def _hardware(self, report: Report, *, two_lists: bool = False) -> tuple[Gtk.Widget, list]:
        """The hardware section, and the (widget, property, value) for a large screen: with two_lists (nothing to do
        beside it), two lists side by side there, the first half of the areas and the rest, with rows of their own."""

        def row(area) -> Adw.ActionRow:
            widget = Adw.ActionRow(title=area_label(area.key), subtitle=area.summary)
            widget.add_css_class("hardware-row")
            if area.level == ABSENT:
                widget.add_css_class("absent")
            widget.add_prefix(icon(AREA_ICONS.get(area.key, AREA_ICONS["other"]), 20, "level-icon"))
            widget.add_suffix(level_label(area.level))
            return widget

        listbox = boxed_list()
        for area in report.areas:
            listbox.append(row(area))
        box = section(_("Hardware on this computer"), listbox)
        wide = []
        if two_lists and len(report.areas) > 1:
            half = (len(report.areas) + 1) // 2
            columns = Gtk.Box(spacing=24, homogeneous=True, visible=False)
            for part in (report.areas[:half], report.areas[half:]):
                column = boxed_list()
                column.set_valign(Gtk.Align.START)
                for area in part:
                    column.append(row(area))
                columns.append(column)
            box.append(columns)
            wide = [(listbox, "visible", False), (columns, "visible", True)]
        if self.on_canon_network is not None:
            box.append(self._canon_network_row(self.on_canon_network))
        return box, wide

    @staticmethod
    def _canon_network_row(on_add: Callable[[], None]) -> Gtk.Widget:
        """Network printers are not hardware of this computer, so the check cannot find them: the user adds one."""

        row = Adw.ActionRow(title=_("A Canon laser printer on the office network that needs Canon's driver, such as "
                                    "the LBP6300dn?"))
        row.add_css_class("hardware-row")
        row.add_prefix(icon("printer-symbolic", 20, "level-icon"))
        add = action_button(_("Add printer…"), on_add)
        add.set_valign(Gtk.Align.CENTER)
        row.add_suffix(add)
        listbox = boxed_list()
        listbox.set_margin_top(4)
        listbox.append(row)
        return listbox
