"""The window of CaramOS Doanh nghiệp.

A machine without a role first chooses one: the admin machine (máy quản lý), an employee machine (máy nhân viên),
taking over from the old admin machine over the network (PROTOCOL.md part 4), or from a backup. Then the admin sees the management pages (admin_window.py) and an
employee the connection's state (employee.py).

Everything that needs root goes through caramos-business-helper (ui/helper.py)."""

from __future__ import annotations

import re
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from .. import ADMIN, AGENT_STATE, EMPLOYEE, HANDED_OVER, backup, client, role, role_transfer, text  # noqa: E402
from ..i18n import _  # noqa: E402
from . import common  # noqa: E402
from .helper import answers_row, in_thread, run_helper  # noqa: E402


class Window(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application) -> None:
        super().__init__(application=application, title=_("CaramOS Business"))
        self.set_size_request(360, 420)  # the narrowest the pages work at (the breakpoints need a minimum)
        self.toasts = Adw.ToastOverlay()
        self.set_content(self.toasts)
        self.show_page()

    def toast(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text), timeout=4))

    def show_page(self) -> None:
        current = role()
        if current == ADMIN and role_transfer.read_handed_over(HANDED_OVER):
            current = None  # handed over: the server deletes the keys and the role within seconds (PROTOCOL.md part 4)
        if current == ADMIN:
            from .admin_window import AdminView

            self.set_default_size(1120, 780)
            page: Gtk.Widget = AdminView(self)
        elif current == EMPLOYEE or (AGENT_STATE / "admin.json").exists():
            from .employee import EmployeeView

            self.set_default_size(720, 640)
            page = EmployeeView(self)
        else:
            self.set_default_size(720, 600)
            page = RolePage(self)
        self.toasts.set_child(page)


class RolePage(Adw.Bin):
    def __init__(self, window: Window) -> None:
        super().__init__()
        self.window = window
        body = common.page_box()
        intro = Gtk.Box(spacing=16)
        intro.append(common.logo(48))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        texts.append(common.label(_("CaramOS Business"), "page-title"))
        texts.append(common.label(_("The company's admin machine manages the employee machines on the network: "
                                    "wallpaper, folders, browsers, printers, Wi-Fi, apps, the power schedule, USB and "
                                    "more. Every feature is off until the admin turns it on."), "paragraph"))
        intro.append(texts)
        body.append(intro)
        handed = role_transfer.read_handed_over(HANDED_OVER)
        if handed:
            notice = common.group()
            notice.add(common.row(_("Your machine handed the admin role over"),
                                  _("To %(machine)s, %(when)s. The employee machines follow that machine now; yours "
                                    "can become an employee machine.") % {"machine": handed["to"],
                                                                          "when": text.clock(handed.get("time", ""))},
                                  icon="emblem-ok-symbolic"))
            body.append(notice)
        choices = common.group(_("Which one is this machine?"))
        for icon, title, subtitle, handler in (
                ("computer-symbolic", _("Admin machine"),
                 _("The machine of the person in charge: one per company, on during working hours"), self.choose_admin),
                ("system-users-symbolic", _("Employee machine"),
                 _("Takes the company's settings from the admin machine"), self.choose_employee),
                ("send-to-symbolic", _("Take over from the old admin machine"),
                 _("The old admin machine is still running: its keys and settings come over the network, and the "
                   "employee machines follow without pairing again"), self.take_over),
                ("document-revert-symbolic", _("Restore the admin machine from a backup"),
                 _("From a backup file, when the old admin machine broke or is gone"),
                 self.restore)):
            row = common.row(title, subtitle, activatable=True, icon=icon)
            row.connect("activated", lambda _row, run=handler: run())
            choices.add(row)
        body.append(choices)
        self.set_child(common.toolbar(common.scrolled(common.clamp(body))))

    def choose_admin(self) -> None:
        def done(ok: bool, answer: dict[str, Any]) -> None:
            if ok:
                self.window.show_page()
            else:
                self.window.toast(answer.get("error", _("Could not make your machine the admin machine.")))

        run_helper(["role", "admin"], done)

    def choose_employee(self) -> None:
        from .employee import EmployeeView

        self.window.toasts.set_child(EmployeeView(self.window, back=self.window.show_page))

    def take_over(self) -> None:
        TakeOverDialog(self.window).present(self.window)

    def restore(self) -> None:
        filters = Gio.ListStore.new(Gtk.FileFilter)
        backups = Gtk.FileFilter(name=_("CaramOS Business backups (.cbkp)"))
        backups.add_suffix("cbkp")
        everything = Gtk.FileFilter(name=_("All files"))
        everything.add_pattern("*")
        filters.append(backups)
        filters.append(everything)
        dialog = Gtk.FileDialog(title=_("Choose the backup"), filters=filters)

        def opened(source: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                path = source.open_finish(result).get_path()
            except (GLib.Error, TypeError):
                return
            passphrase = Adw.PasswordEntryRow(title=_("Passphrase"))

            def go() -> None:
                def done(ok: bool, answer: dict[str, Any]) -> None:
                    if ok:
                        self.window.show_page()
                        self.window.toast(_("Your machine is the admin machine now."))
                    else:
                        self.window.toast(answer.get("error", _("Could not restore.")))

                run_helper(["restore", path], done, passphrase.get_text() + "\n")

            common.form_dialog(self.window, _("Restore from a backup"),
                               _("The passphrase chosen when the backup was made."), [passphrase], _("Restore"), go,
                               lambda: len(passphrase.get_text()) >= backup.MIN_PASSPHRASE)

        dialog.open(self.window, None, opened)


class TakeOverDialog(Adw.AlertDialog):
    """Taking the admin role over from the old admin machine (PROTOCOL.md part 4): the admins that are handing over,
    and the code the old one shows."""

    def __init__(self, window: Window) -> None:
        super().__init__(heading=_("Take over as the admin machine"),
                         body=_("On the old admin machine, open Backup and press Hand over to another machine: it "
                                "shows a code. Choose that machine below and type the code."))
        self.window = window
        self.choice: dict[str, Any] | None = None
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.found = common.group(_("Old admin machine"))
        self.found.set_header_suffix(common.button(_("Search again"), self.search))
        self.rows = common.Rows(self.found)
        box.append(self.found)
        codes = common.group()
        self.code = common.entry_row(_("The 6-digit code on the old admin machine"), activates=self.activate_take)
        self.code.connect("changed", lambda _entry: self.update())
        codes.add(self.code)
        box.append(codes)
        self.set_extra_child(box)
        self.add_response("cancel", _("Cancel"))
        self.add_response("take", _("Take over"))
        self.set_response_appearance("take", Adw.ResponseAppearance.SUGGESTED)
        self.set_default_response("take")
        self.set_close_response("cancel")
        self.connect("response", self.responded)
        self.update()
        self.search()

    def code_digits(self) -> str:
        return re.sub(r"\D", "", self.code.get_text())

    def update(self) -> None:
        self.set_response_enabled("take", self.choice is not None and len(self.code_digits()) == 6)

    def search(self) -> None:
        self.choice = None
        self.rows.clear()
        self.rows.add(common.row(_("Searching…")))
        self.update()

        def done(found: list[dict[str, Any]] | None, error: Exception | None) -> None:
            self.rows.clear()
            handing = [info for info in found or [] if info.get("handover")]
            if not found and (row := answers_row(self.search, self.window.toast)):
                self.rows.add(row)
                self.update()
                return
            if not handing:
                self.rows.add(common.row(_("No admin machine is handing over"),
                                         _("On the old admin machine, press Hand over to another machine, then Search "
                                           "again here. Both machines must be on the same network.")))
                self.update()
                return
            first = None
            for info in handing:
                check = Gtk.CheckButton(group=first, valign=Gtk.Align.CENTER)
                first = first or check
                row = common.row(info["name"], info["ip"])
                row.add_prefix(check)
                row.set_activatable_widget(check)
                check.connect("toggled", lambda button, item=info: button.get_active() and self.choose(item))
                self.rows.add(row)
            first.set_active(True)

        in_thread(lambda: client.discover(2.0), done)

    def choose(self, info: dict[str, Any]) -> None:
        self.choice = info
        self.update()

    def activate_take(self) -> None:
        if self.get_response_enabled("take"):
            self.responded(self, "take")
            self.close()

    def responded(self, _dialog: Adw.AlertDialog, answer: str) -> None:
        if answer != "take" or self.choice is None:
            return
        window, name = self.window, self.choice["name"]

        def done(ok: bool, result: dict[str, Any]) -> None:
            if ok:
                window.show_page()
                window.toast(_("Your machine is the admin machine now, in place of %s.") % name)
            else:
                window.toast(result.get("error", _("Could not take over.")))

        window.toast(_("Copying the keys and settings from %s…") % name)
        run_helper(["takeover", self.choice["ip"], self.code_digits()], done)
