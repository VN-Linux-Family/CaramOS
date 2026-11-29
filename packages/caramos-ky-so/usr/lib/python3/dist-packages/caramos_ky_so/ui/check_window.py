"""The "Kiểm tra chữ ký PDF" window: open a PDF (from Nemo, the menu or a drop), see each signature in plain words.

The check runs in a thread and fetches nothing. "Kiểm tra thu hồi qua Internet" runs it again with fetching on, to
ask the issuers whether the certificates were revoked."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from .. import verify, wording
from ..i18n import _, is_vietnamese
from .common import label, page, pdf_filter, pill, row, secondary, status_page


class CheckWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application):
        super().__init__(application=app, title=_("Check PDF signatures"), default_width=760, default_height=760)
        self.path: Optional[Path] = None
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        header = Adw.HeaderBar()
        open_button = Gtk.Button(icon_name="document-open-symbolic", tooltip_text=_("Open a PDF file"))
        open_button.connect("clicked", lambda *_a: self.choose_file())
        header.pack_start(open_button)
        toolbar = Adw.ToolbarView(content=self.stack)
        toolbar.add_top_bar(header)
        self.set_content(toolbar)
        self.stack.add_named(status_page(
            "x-office-document-symbolic", _("Check the signatures in a PDF file"),
            _("Choose a PDF file to see who signed it, whether the signed content is intact, and whether it has a "
              "timestamp. You can also drop a file here."),
            pill(_("Choose a PDF file"), lambda *_a: self.choose_file(), suggested=True)), "empty")
        spinner = Gtk.Spinner(spinning=True, width_request=32, height_request=32)
        self.busy = status_page("", _("Checking…"), "", child=spinner)
        self.stack.add_named(self.busy, "busy")
        drop = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        drop.connect("drop", self.on_drop)
        self.add_controller(drop)

    def on_drop(self, _target, value, _x, _y) -> bool:
        if isinstance(value, Gio.File) and value.get_path():
            self.open_path(Path(value.get_path()))
            return True
        return False

    def choose_file(self) -> None:
        dialog = Gtk.FileDialog(title=_("Choose a PDF file"), filters=pdf_filter(), modal=True)

        def done(source, result):
            try:
                chosen = source.open_finish(result)
            except GLib.Error:
                return
            if chosen and chosen.get_path():
                self.open_path(Path(chosen.get_path()))

        dialog.open(self, None, done)

    def open_path(self, path: Path, online: bool = False) -> None:
        self.path = path
        self.busy.set_title(GLib.markup_escape_text(_("Asking the issuers…") if online else _("Checking…")))
        self.busy.set_description(GLib.markup_escape_text(path.name))
        self.stack.set_visible_child_name("busy")

        def work():
            report = verify.check_file(path, online=online, vietnamese=is_vietnamese())
            GLib.idle_add(self.show_report, report, online)

        threading.Thread(target=work, daemon=True).start()

    def show_report(self, report: verify.FileReport, online: bool) -> bool:
        old = self.stack.get_child_by_name("result")
        if old is not None:
            self.stack.remove(old)
        if report.error:
            text = _("The file has a password; open it in a PDF reader first.") if report.encrypted else \
                _("This file could not be read as a PDF. It may be damaged.")
            content = status_page("dialog-error-symbolic", _("Cannot check this file"), text,
                                  pill(_("Choose another file"), lambda *_a: self.choose_file()))
        elif not report.signatures:
            content = status_page("x-office-document-symbolic", _("No digital signatures"),
                                  _("“%s” has no digital signature.") % report.path.name,
                                  pill(_("Choose another file"), lambda *_a: self.choose_file()))
        else:
            content = self.result_page(report, online)
        self.stack.add_named(content, "result")
        self.stack.set_visible_child_name("result")
        return False

    def result_page(self, report: verify.FileReport, online: bool) -> Gtk.Widget:
        heading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        heading.append(label(report.path.name, "page-title"))  # selectable, it opened with the name highlighted
        heading.append(secondary(wording.summary(report)))
        parts: list[Gtk.Widget] = [heading]
        for sig in report.signatures:
            cover = wording.covered_by(report, sig)
            is_settled = cover is not None
            group = Adw.PreferencesGroup(title=GLib.markup_escape_text(wording.title(sig)),
                                         description=GLib.markup_escape_text(wording.verdict(sig, is_settled, cover)))
            if not wording.is_good(sig, is_settled):
                group.add_css_class("needs-attention")
            for title, text, problem in wording.rows(sig, is_settled):
                group.add(row(title, text, problem))
            if sig.details:
                details = Gtk.Expander(label=_("Details"))
                text = "\n".join(f"{key}: {value}" for key, value in sig.details if value)
                details.set_child(label(text, "monospace", "secondary", selectable=True))
                box = Gtk.Box(margin_top=8)
                box.append(details)
                group.add(box)
            parts.append(group)
        footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        if not online:
            button = Gtk.Button(label=_("Check revocation over the internet"), halign=Gtk.Align.START)
            button.connect("clicked", lambda *_a: self.open_path(report.path, online=True))
            hint = secondary(_("This asks each certificate's issuer whether the certificate was revoked. It needs "
                               "the internet; nothing from the file is sent, only the certificates' serial numbers."))
            footer.append(button)
            footer.append(hint)
        footer.append(secondary(wording.disclaimer()))
        parts.append(footer)
        return page(*parts)
