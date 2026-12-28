"""The "Ký PDF" window: choose the files, a certificate on a USB token, the stamp, then type the PIN once.

Tokens are listed by probe.py (one child process per PKCS#11 library, with a time limit) and the signing happens in
worker.py (another child process); the PIN goes to the worker on its stdin and is dropped right after. A wrong PIN
stops at once, with what the token says about the tries left."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk

from .. import browsers, pkcs11, settings as settings_store, tsa
from ..i18n import _, ngettext
from ..pinhints import PIN_STATE, dialog_hint, empty_list_text
from .common import day, form_page, label, open_folder, pdf_filter, pill, secondary, status_page

PROBE_TIMEOUT = 20
PACKAGE_PARENT = str(Path(__file__).resolve().parents[2])



def child_env() -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = PACKAGE_PARENT + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def probe_all(preferred: str) -> tuple[list[pkcs11.TokenInfo], list[str], int]:
    results, modules = [], pkcs11.candidate_modules(preferred or None)
    for module in modules:
        try:
            done = subprocess.run([sys.executable, "-m", "caramos_ky_so.probe", module], capture_output=True,
                                  text=True, timeout=PROBE_TIMEOUT, env=child_env())
            results.append(json.loads(done.stdout.strip().splitlines()[-1]))
        except (subprocess.TimeoutExpired, ValueError, IndexError, OSError):
            continue
    readable = [r for r in results if "slots" in r]
    return pkcs11.merge_tokens(readable), modules, pkcs11.unreadable_slots(readable)


class SignWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, files: list[Path]):
        super().__init__(application=app, title=_("Sign PDF"), default_width=760, default_height=800)
        self.settings = settings_store.load()
        self.files: list[Path] = []
        self.tokens: list[pkcs11.TokenInfo] = []
        self.modules: list[str] = []
        self.choice: Optional[tuple[pkcs11.TokenInfo, pkcs11.CertInfo]] = None
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        toolbar = Adw.ToolbarView(content=self.stack)
        toolbar.add_top_bar(Adw.HeaderBar())
        self.set_content(toolbar)
        self.build_form()
        spinner = Gtk.Spinner(spinning=True, width_request=32, height_request=32)
        self.busy = status_page("", _("Signing…"), "", child=spinner)
        self.stack.add_named(self.busy, "busy")
        self.stack.set_visible_child_name("form")
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self.on_drop)
        self.add_controller(drop)
        self.add_files(files)
        self.scan()

    # The form

    def build_form(self) -> None:
        intro = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        intro.append(label(_("Sign PDF files with a USB token"), "page-title"))
        intro.append(secondary(_("The original stays as it is; the signed copy is saved next to it, with “-da-ky” "
                                 "(Vietnamese for “signed”) added to its name.")))

        self.files_group = Adw.PreferencesGroup(title=_("Files to sign"))
        add = Gtk.Button(label=_("Add files…"), valign=Gtk.Align.CENTER)
        add.add_css_class("flat")
        add.connect("clicked", lambda *_a: self.choose_files())
        self.files_group.set_header_suffix(add)
        self.files_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.files_list.add_css_class("boxed-list")
        self.files_group.add(self.files_list)

        self.certs_group = Adw.PreferencesGroup(title=_("Certificate"),
                                                description=_("The certificates found on the USB tokens plugged "
                                                              "into this computer."))
        rescan = Gtk.Button(label=_("Look again"), valign=Gtk.Align.CENTER)
        rescan.add_css_class("flat")
        rescan.connect("clicked", lambda *_a: self.scan())
        self.certs_group.set_header_suffix(rescan)
        self.certs_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.certs_list.add_css_class("boxed-list")
        self.certs_group.add(self.certs_list)

        stamp_group = Adw.PreferencesGroup(title=_("Signature on the page"))
        self.visible_row = Adw.SwitchRow(title=_("Show the signature on the page"),
                                         subtitle=_("A small box with your name and the time, at the bottom right."),
                                         active=self.settings.visible)
        self.page_row = Adw.ComboRow(title=_("Page"), model=Gtk.StringList.new([_("Last page"), _("First page")]))
        self.page_row.set_selected(0 if self.settings.page == "last" else 1)
        self.reason_row = Adw.EntryRow(title=_("Reason (optional)"), text=self.settings.reason)
        self.location_row = Adw.EntryRow(title=_("Place (optional)"), text=self.settings.location)
        for item in (self.visible_row, self.page_row, self.reason_row, self.location_row):
            stamp_group.add(item)
        self.visible_row.bind_property("active", self.page_row, "sensitive", GObject.BindingFlags.SYNC_CREATE)

        time_group = Adw.PreferencesGroup(title=_("Timestamp"))
        self.tsa_row = Adw.ActionRow(title=_("Timestamp server"))
        self.tsa_row.set_subtitle_lines(0)
        time_group.add(self.tsa_row)
        advanced = Adw.ExpanderRow(title=_("Advanced"))
        self.tsa_entry = Adw.EntryRow(title=_("Timestamp server address (empty: automatic)"),
                                      text=self.settings.tsa_url)
        self.tsa_entry.connect("changed", lambda *_a: self.update_tsa_text())
        self.module_row = Adw.ComboRow(title=_("Token library"))
        self.module_row.connect("notify::selected", self.on_module_changed)
        advanced.add_row(self.tsa_entry)
        advanced.add_row(self.module_row)
        if browsers.chromium_installed():
            advanced.add_row(self.chrome_row())
        time_group.add(advanced)
        self.update_tsa_text()

        self.sign_button = Gtk.Button(label=_("Sign"))
        self.sign_button.add_css_class("suggested-action")
        self.sign_button.connect("clicked", lambda *_a: self.start())
        self.hint = secondary(_("Choose the files and a certificate."), wrap=True)
        self.hint.set_hexpand(True)
        bar = Gtk.Box(spacing=12)
        bar.append(self.hint)
        bar.append(self.sign_button)

        # What to sign and with what on the left, how the signature looks on the right (two columns on a large screen).
        form = form_page(intro, [self.files_group, self.certs_group], [stamp_group, time_group], bar)
        self.stack.add_named(form, "form")

    def chrome_row(self) -> Adw.ActionRow:
        """Chrome reads tokens only from the person's own ~/.pki/nssdb: changed on their click only (Firefox gets the
        token from the package, in its policies of the computer)."""
        row = Adw.ActionRow(title=_("Use the USB token in Chrome"))
        row.set_subtitle_lines(0)
        button = Gtk.Button(label=_("Set up"), valign=Gtk.Align.CENTER)
        row.add_suffix(button)
        done_text = _("Chrome can use the USB token now. Close Chrome and open it again.")
        if browsers.chrome_has():
            row.set_subtitle(done_text)
            button.set_visible(False)
            return row
        row.set_subtitle(_("Firefox can already use the token. For Chrome, click Set up; this covers your account "
                           "only."))

        def finished(result: tuple[bool, str]) -> bool:
            ok, said = result
            button.set_sensitive(not ok)
            button.set_visible(not ok)
            row.set_subtitle(done_text if ok else
                             _("Chrome could not be set up for the token: %s") % (said or "modutil"))
            return GLib.SOURCE_REMOVE

        def clicked(*_args) -> None:
            button.set_sensitive(False)
            threading.Thread(target=lambda: GLib.idle_add(finished, browsers.chrome_add()), daemon=True).start()

        button.connect("clicked", clicked)
        return row

    def update_tsa_text(self) -> None:
        custom = self.tsa_entry.get_text().strip()
        text = _("From %s.") % custom if custom else _(
            "Automatic: Ban Cơ yếu's server for Ban Cơ yếu certificates; for the others an international service "
            "(DigiCert or Sectigo).")
        self.tsa_row.set_subtitle(GLib.markup_escape_text(text))

    def on_drop(self, _target, value, _x, _y) -> bool:
        files = [Path(f.get_path()) for f in value.get_files() if f.get_path()]
        self.add_files(files)
        return bool(files)

    def choose_files(self) -> None:
        dialog = Gtk.FileDialog(title=_("Choose PDF files"), filters=pdf_filter(), modal=True)

        def done(source, result):
            try:
                chosen = source.open_multiple_finish(result)
            except GLib.Error:
                return
            self.add_files([Path(chosen.get_item(i).get_path()) for i in range(chosen.get_n_items())
                            if chosen.get_item(i).get_path()])

        dialog.open_multiple(self, None, done)

    def add_files(self, files: list[Path]) -> None:
        for path in files:
            if path.suffix.lower() == ".pdf" and path.is_file() and path not in self.files:
                self.files.append(path)
        self.refresh_files()

    def refresh_files(self) -> None:
        self.files_list.remove_all()
        if not self.files:
            self.files_list.append(Adw.ActionRow(title=GLib.markup_escape_text(_("No file chosen yet"))))
        for path in self.files:
            item = Adw.ActionRow(title=GLib.markup_escape_text(path.name),
                                 subtitle=GLib.markup_escape_text(str(path.parent)))
            remove = Gtk.Button(icon_name="list-remove-symbolic", valign=Gtk.Align.CENTER,
                                tooltip_text=_("Remove from the list"))
            remove.add_css_class("flat")
            remove.connect("clicked", lambda _b, p=path: (self.files.remove(p), self.refresh_files()))
            item.add_suffix(remove)
            self.files_list.append(item)
        self.update_ready()

    def scan(self) -> None:
        self.certs_list.remove_all()
        waiting = Adw.ActionRow(title=GLib.markup_escape_text(_("Looking for USB tokens…")))
        waiting.add_prefix(Gtk.Spinner(spinning=True))
        self.certs_list.append(waiting)
        self.choice = None
        self.update_ready()
        preferred = self.settings.module

        def work():
            tokens, modules, unreadable = probe_all(preferred)
            GLib.idle_add(self.show_tokens, tokens, modules, unreadable)

        threading.Thread(target=work, daemon=True).start()

    def show_tokens(self, tokens: list[pkcs11.TokenInfo], modules: list[str], unreadable: int = 0) -> bool:
        self.tokens, self.modules = tokens, modules
        self.fill_module_row()
        self.certs_list.remove_all()
        group = None
        first_usable = None
        for token in tokens:
            for cert in token.certs:
                if cert.is_ca:      # the issuer's certificate, kept on the token for the chain: not a choice
                    continue
                usable = cert.signing and not cert.expired and not cert.not_yet_valid
                subtitle = _("Issued by %(issuer)s, valid until %(end)s. Token: %(token)s.") % {
                    "issuer": cert.issuer_cn or _("an unknown issuer"), "end": day(cert.not_after),
                    "token": token.label or token.model}
                if cert.expired:
                    subtitle = _("Expired on %(end)s. Token: %(token)s.") % {"end": day(cert.not_after),
                                                                           "token": token.label or token.model}
                elif not cert.signing:
                    subtitle = _("This certificate is not for signing. Token: %s.") % (token.label or token.model)
                state = pkcs11.pin_state(token.flags)
                if state:
                    subtitle += " " + PIN_STATE[state]()
                name = cert.subject_cn or cert.label or _("Certificate")
                if cert.subject_org:
                    name += f", {cert.subject_org}"
                item = Adw.ActionRow(title=GLib.markup_escape_text(name), subtitle=GLib.markup_escape_text(subtitle))
                item.set_subtitle_lines(0)
                radio = Gtk.CheckButton(valign=Gtk.Align.CENTER)
                if group is None:
                    group = radio
                else:
                    radio.set_group(group)
                radio.connect("toggled", self.on_cert_toggled, token, cert)
                item.add_prefix(radio)
                item.set_activatable_widget(radio)
                item.set_sensitive(usable and state != "locked")
                self.certs_list.append(item)
                if usable and state != "locked" and first_usable is None:
                    first_usable = radio
        if self.certs_list.get_first_child() is None:
            title, subtitle = empty_list_text(unreadable)
            empty = Adw.ActionRow(title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(subtitle))
            empty.set_subtitle_lines(0)
            self.certs_list.append(empty)
        if first_usable is not None:
            first_usable.set_active(True)
        self.update_ready()
        return False

    def fill_module_row(self) -> None:
        names = [_("Chosen for each token")] + self.modules
        self._filling = True
        self.module_row.set_model(Gtk.StringList.new(names))
        current = self.settings.module
        self.module_row.set_selected(self.modules.index(current) + 1 if current in self.modules else 0)
        self._filling = False

    def on_module_changed(self, *_args) -> None:
        if getattr(self, "_filling", False):
            return
        index = self.module_row.get_selected()
        self.settings.module = self.modules[index - 1] if 0 < index <= len(self.modules) else ""
        settings_store.save(self.settings)
        self.scan()

    def on_cert_toggled(self, radio: Gtk.CheckButton, token, cert) -> None:
        if radio.get_active():
            self.choice = (token, cert)
        self.update_ready()

    def update_ready(self) -> None:
        ready = bool(self.files) and self.choice is not None
        self.sign_button.set_sensitive(ready)
        if not self.files:
            self.hint.set_text(_("Add the PDF files to sign."))
        elif self.choice is None:
            self.hint.set_text(_("Choose a certificate."))
        else:
            count = len(self.files)
            self.hint.set_text(ngettext("%d file will be signed. The original stays as it is.",
                                        "%d files will be signed. The originals stay as they are.", count) % count)

    # Signing

    def remember(self) -> None:
        self.settings.visible = self.visible_row.get_active()
        self.settings.page = "last" if self.page_row.get_selected() == 0 else "first"
        self.settings.reason = self.reason_row.get_text().strip()
        self.settings.location = self.location_row.get_text().strip()
        self.settings.tsa_url = self.tsa_entry.get_text().strip()
        settings_store.save(self.settings)

    def start(self) -> None:
        if self.choice is None or not self.files:
            return
        self.remember()
        token, cert = self.choice
        self.busy.set_title(GLib.markup_escape_text(_("Getting a test timestamp…")))
        self.busy.set_description("")
        self.stack.set_visible_child_name("busy")
        urls = tsa.candidates(self.issuer_org(cert), self.settings.tsa_url or None)

        def work():
            url = tsa.first_working(urls)
            GLib.idle_add(self.after_tsa_check, url)

        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def issuer_org(cert: pkcs11.CertInfo) -> str:
        import base64

        from cryptography import x509
        from cryptography.x509.oid import NameOID

        try:
            issuer = x509.load_der_x509_certificate(base64.b64decode(cert.der_b64)).issuer
            values = issuer.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
            return str(values[0].value) if values else ""
        except Exception:
            return ""

    def after_tsa_check(self, url: Optional[str]) -> bool:
        self.stack.set_visible_child_name("form")
        if url:
            self.ask_pin(url)
            return False
        dialog = Adw.AlertDialog(
            heading=_("No timestamp available"),
            body=_("No timestamp server answered (the computer may be offline). You can still sign without a "
                   "timestamp, but some checkers, such as Ban Cơ yếu's, may then say there is not enough "
                   "information to validate the signature."))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("sign", _("Sign without a timestamp"))
        dialog.set_close_response("cancel")
        dialog.connect("response", lambda _d, response: response == "sign" and self.ask_pin(None))
        dialog.present(self)
        return False

    def ask_pin(self, tsa_url: Optional[str]) -> None:
        token, cert = self.choice
        if pkcs11.has_pin_pad(token.flags):
            self.run_worker(None, tsa_url)
            return
        entry = Gtk.PasswordEntry(show_peek_icon=True, activates_default=True)
        entry.set_property("placeholder-text", _("PIN"))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(entry)
        hint, problem = dialog_hint(token.flags)
        box.append(label(hint, "problem") if problem else label(hint, "dim-label", "secondary"))
        dialog = Adw.AlertDialog(
            heading=_("Type the PIN"),
            body=_("Token “%s”. The PIN is used once to sign and is never saved.") % (token.label or token.model))
        dialog.set_extra_child(box)
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("sign", _("Sign"))
        dialog.set_response_appearance("sign", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("sign")
        dialog.set_close_response("cancel")

        def respond(_dialog, response):
            pin = entry.get_text()
            entry.set_text("")
            if response == "sign" and pin:
                self.run_worker(pin, tsa_url)

        dialog.connect("response", respond)
        dialog.present(self)
        entry.grab_focus()

    def run_worker(self, pin: Optional[str], tsa_url: Optional[str]) -> None:
        token, cert = self.choice
        request = {
            "module": token.module, "serial": token.serial, "label": token.label, "key_id": cert.key_id,
            "cert_der_b64": cert.der_b64, "pin": pin, "files": [str(p) for p in self.files],
            "options": {"visible": self.settings.visible, "page": self.settings.page,
                        "reason": self.settings.reason, "location": self.settings.location, "tsa_url": tsa_url,
                        "signer_name": cert.subject_cn, "signer_org": cert.subject_org},
        }
        pin = None
        self.tsa_used = tsa_url
        self.busy.set_title(GLib.markup_escape_text(_("Signing…")))
        self.busy.set_description(GLib.markup_escape_text(
            _("The token's light will blink; do not unplug it.") if not pkcs11.has_pin_pad(token.flags) else
            _("Type the PIN on the card reader's keypad.")))
        self.stack.set_visible_child_name("busy")
        self.events: list[dict] = []

        def work():
            try:
                process = subprocess.Popen([sys.executable, "-m", "caramos_ky_so.worker"], stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                           env=child_env())
                process.stdin.write(json.dumps(request) + "\n")
                process.stdin.close()
                request.pop("pin", None)
                for line in process.stdout:
                    try:
                        GLib.idle_add(self.on_event, json.loads(line))
                    except ValueError:
                        continue
                process.wait()
            except OSError as error:
                GLib.idle_add(self.on_event, {"event": "error", "code": "internal", "message": str(error)})
            GLib.idle_add(self.finish)

        threading.Thread(target=work, daemon=True).start()

    def on_event(self, event: dict) -> bool:
        self.events.append(event)
        if event.get("event") == "signing":
            self.busy.set_title(GLib.markup_escape_text(_("Signing file %(n)d of %(total)d…") % {
                "n": event["index"], "total": event["total"]}))
            self.busy.set_description(GLib.markup_escape_text(Path(event["file"]).name))
        return False

    def finish(self) -> bool:
        signed = next((e["signed"] for e in reversed(self.events) if e.get("event") == "done"), [])
        problem = next((e for e in self.events if e.get("event") in ("pin_incorrect", "pin_locked", "error")), None)
        old = self.stack.get_child_by_name("result")
        if old is not None:
            self.stack.remove(old)
        if problem is None and signed:
            outputs = [Path(out) for _src, out in signed]
            text = ngettext("Saved %s next to the original.", "Saved %s next to the originals.", len(outputs)) % \
                ", ".join(p.name for p in outputs)
            service = tsa.international_name(getattr(self, "tsa_used", None))
            if service:
                text += "\n\n" + _("The timestamp comes from %s, an international service. If the recipient needs a "
                                    "timestamp from a provider licensed in Vietnam, enter your signature provider's "
                                    "timestamp server address under Advanced.") % service
            check = pill(_("Check the signature"), lambda *_a: self.open_checker(outputs[0]))
            folder = pill(_("Open the folder"), lambda *_a: open_folder(outputs[0]), suggested=True)
            again = pill(_("Sign other files"), lambda *_a: self.reset())
            content = status_page("emblem-ok-symbolic", ngettext("Signed %d file", "Signed %d files",
                                                                 len(outputs)) % len(outputs), text,
                                  folder, check, again)
        else:
            content = self.problem_page(problem or {"event": "error", "code": "internal", "message": ""}, signed)
        self.stack.add_named(content, "result")
        self.stack.set_visible_child_name("result")
        return False

    def problem_page(self, problem: dict, signed: list) -> Gtk.Widget:
        kind = problem.get("event")
        if kind == "pin_incorrect":
            title = _("Wrong PIN")
            text = _("Signing stopped after this one try and did not try again. The wrong try still counts "
                     "toward the token's limit, so check the PIN before you try again.")
            if problem.get("state"):
                text += " " + PIN_STATE[problem["state"]]()
        elif kind == "pin_locked":
            title = _("The token is locked")
            text = _("The PIN was typed wrong too many times. Ask your signature provider to unlock the token.")
        else:
            code = problem.get("code")
            title = _("Could not sign")
            text = {
                "token_gone": _("The token was unplugged or the reader stopped answering. Plug it in again and "
                                "try again."),
                "no_key": _("The token has no private key for this certificate."),
                "encrypted": _("This file has a password, so it cannot be signed yet."),
                "not_writable": _("Could not write to this folder. Copy the file to a folder of yours, for example "
                                  "Documents, and sign again."),
                "token": _("The token library could not open the token."),
                "pin_expired": _("The token asks for a new PIN. Change it with your provider's tool first."),
            }.get(code, _("Something went wrong while signing."))
            if problem.get("file"):
                text = _("“%s” was not signed.") % Path(problem["file"]).name + " " + text
            if problem.get("message"):
                text += "\n\n" + _("Details: %s") % problem["message"]
        if signed:
            text += "\n\n" + ngettext("%d file was signed before it stopped.",
                                      "%d files were signed before it stopped.", len(signed)) % len(signed)
        back = pill(_("Back"), lambda *_a: self.stack.set_visible_child_name("form"), suggested=True)
        return status_page("dialog-error-symbolic", title, text, back)

    def reset(self) -> None:
        self.files = []
        self.refresh_files()
        self.stack.set_visible_child_name("form")

    def open_checker(self, path: Path) -> None:
        try:
            subprocess.Popen(["caramos-kiem-tra-chu-ky", str(path)], env=child_env())
        except OSError:
            subprocess.Popen([sys.executable, "-m", "caramos_ky_so.ui.apps", "check", str(path)], env=child_env())

