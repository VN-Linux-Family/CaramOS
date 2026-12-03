"""Nhật ký (the newest 500 lines of the audit log) and Sao lưu (a backup another machine can restore, and handing
the admin role over to another machine, PROTOCOL.md part 4)."""

from __future__ import annotations

import datetime
import time
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from .. import HANDED_OVER, HANDOVER, admin, backup, role_transfer, summaries, text  # noqa: E402
from ..i18n import _, ngettext  # noqa: E402
from . import common  # noqa: E402
from .admin_window import Context, Page  # noqa: E402

AUDIT_LINES = 500


class AuditPage(Page):
    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx, _("Activity log"), "audit")
        self.shown: list[Any] | None = None

    def refresh(self, force: bool = False) -> None:
        lines = admin.read_audit(limit=AUDIT_LINES)
        if not force and lines == self.shown:
            return
        self.shown = lines
        self.clear()
        self.body.append(common.label(_("Every change made here, newest first: who made it and when. Registrations "
                                        "of new machines are written by the machine itself."), "paragraph"))
        target = common.group(_("Changes"))
        if not lines:
            target.add(common.row(_("Nothing yet.")))
        departments = self.ctx.draft.departments()
        for line in lines:
            who = line.get("user") or _("automatic")
            summary = summaries.audit_text(line, lambda key: departments.get(key, {}).get("name", key),
                                           self.ctx.machine_name)
            target.add(common.row(summary, f"{text.clock(line.get('time', ''))}, {who}"))
        if len(lines) >= AUDIT_LINES:
            target.set_description(_("The newest 500 changes."))
        self.body.append(target)


def read_handover(remembered: dict[str, Any] | None) -> dict[str, Any] | None:
    """The open handover window: role_transfer.json (root:sudo 0640), or the helper's last answer when it cannot be read."""

    window = role_transfer.read_window(HANDOVER)
    if window is None and remembered and remembered.get("until", 0) > time.time() and HANDOVER.exists():
        return remembered
    return window


class BackupPage(Page):
    def __init__(self, ctx: Context) -> None:
        super().__init__(ctx, _("Backup"), "backup")
        self.remembered: dict[str, Any] | None = None
        self.code_box: Gtk.Box | None = None
        self.timer = GLib.timeout_add_seconds(1, self.tick)
        self.navigation_page.connect("hidden", lambda _page: self.stop_timer())

    def stop_timer(self) -> None:
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def tick(self) -> bool:
        if role_transfer.read_handed_over(HANDED_OVER):
            # The new admin took over: this machine has no role now (PROTOCOL.md part 4).
            self.timer = 0
            self.ctx.window.show_page()
            return False
        if self.code_box is not None:
            self.refresh_handover()
        return True

    def refresh(self, force: bool = False) -> None:
        if not force:
            return
        self.clear()
        self.body.append(common.label(_("A backup holds this machine's keys and every setting, the machine list, the "
                                        "asset details and the activity log. If this machine breaks, install CaramOS "
                                        "Business on another one and choose Restore from a backup: the employee "
                                        "machines find the new one by themselves, without pairing again."),
                                      "paragraph"))
        target = common.group(_("Make a backup"))
        target.add(common.row(_("Keep the file and its passphrase in a safe place"),
                              _("For example on a USB drive in a locked drawer. Whoever has both can manage the "
                                "employee machines. Without the passphrase the backup cannot be opened.")))
        make = common.button(_("Make a backup…"), self.make, "suggested-action")
        make.set_halign(Gtk.Align.START)
        make.set_margin_top(12)
        target.add(make)
        self.body.append(target)
        lines = [line for line in admin.read_audit(limit=200) if line.get("action") == "backup"]
        if lines:
            last = common.group(_("Last backup"))
            last.add(common.row(summaries.audit_text(lines[0], lambda key: key, self.ctx.machine_name),
                                text.clock(lines[0].get("time", ""))))
            self.body.append(last)
        self.body.append(self.handover_group())
        self.refresh_handover()

    def handover_group(self) -> Adw.PreferencesGroup:
        group = common.group(_("Hand over to another machine"), _(
            "When the company changes its admin machine. The keys, the settings, the machine list and the activity log "
            "go to the new machine over the network, encrypted; the employee machines find it by themselves, without "
            "pairing again. This machine then stops being the admin machine."))
        group.add(common.row(_("On the new machine"), _(
            "Install CaramOS Business from the App Center, on the same network. Open it, choose Take over from the old "
            "admin machine, and type the code this machine shows.")))
        self.code_label = common.label("", "pairing-code", selectable=True, xalign=0.5)
        self.code_hint = common.secondary("", xalign=0.5)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=12, margin_bottom=12)
        box.append(self.code_label)
        box.append(self.code_hint)
        self.code_box = box
        group.add(box)
        self.handover_button = common.button(_("Hand over to another machine…"), self.toggle_handover)
        self.handover_button.set_halign(Gtk.Align.START)
        self.handover_button.set_margin_top(12)
        group.add(self.handover_button)
        return group

    def refresh_handover(self) -> None:
        if self.code_box is None:
            return
        window = read_handover(self.remembered)
        self.code_box.set_visible(window is not None)
        if window is None:
            self.handover_button.set_label(_("Hand over to another machine…"))
            self.handover_button.remove_css_class("destructive-action")
            return
        self.handover_button.set_label(_("Stop handing over"))
        self.handover_button.add_css_class("destructive-action")
        self.code_label.set_label(f"{window['code'][:3]} {window['code'][3:]}")
        minutes = max(1, int((window["until"] - time.time()) // 60) + 1)
        self.code_hint.set_label(ngettext("Type it on the new machine. Works for %d more minute.",
                                          "Type it on the new machine. Works for %d more minutes.", minutes) % minutes)

    def toggle_handover(self) -> None:
        action = "close" if read_handover(self.remembered) is not None else "open"

        def done(ok: bool, answer: dict[str, Any]) -> None:
            if not ok:
                self.ctx.toast(answer.get("error", _("Could not change it.")))
            elif action == "open":
                self.remembered = {"code": answer.get("code", ""), "until": answer.get("until", 0)}
            else:
                self.remembered = None
            self.refresh_handover()

        self.ctx.helper(["handover", action], done)

    def make(self) -> None:
        first = Adw.PasswordEntryRow(title=_("Passphrase"))
        second = Adw.PasswordEntryRow(title=_("The passphrase again"))

        def valid() -> bool:
            return len(first.get_text()) >= backup.MIN_PASSPHRASE and first.get_text() == second.get_text()

        common.form_dialog(self.ctx.window, _("Make a backup"),
                           _("At least 8 characters. Write it down: it cannot be found again."), [first, second],
                           _("Choose where…"), lambda: self.choose_file(first.get_text()), valid)

    def choose_file(self, passphrase: str) -> None:
        dialog = Gtk.FileDialog(title=_("Save the backup"),
                                initial_name=f"caramos-doanh-nghiep-{datetime.date.today():%Y-%m-%d}.cbkp")

        def saved(source: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                path = Path(source.save_finish(result).get_path())
            except (GLib.Error, TypeError):
                return

            def done(ok: bool, answer: dict[str, Any]) -> None:
                if ok:
                    self.ctx.toast(_("Backup saved: %s.") % path.name, 6)
                    self.refresh(force=True)
                else:
                    self.ctx.toast(answer.get("error", _("Could not make the backup.")), 8)

            self.ctx.helper(["backup", str(path)], done, passphrase + "\n")

        dialog.save(self.ctx.window, None, saved)
