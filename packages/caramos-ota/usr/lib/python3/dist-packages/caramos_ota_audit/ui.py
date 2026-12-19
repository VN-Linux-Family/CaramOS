"""One-click GTK 4 UI for CaramOS audit collection."""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

from caramos_ota.i18n import _
from caramos_ota_notifier.ui import apply_theme, icon_name, import_gtk

from .cli import AuditReport, create_audit_bundle

DEFAULT_OUTPUT_DIR = str(Path.home() / "Desktop")
AREAS = (
    (_("Detect automatically"), "automatic"),
    (_("Wi-Fi / Network"), "network"),
    ("Bluetooth", "bluetooth"),
    (_("Sound"), "audio"),
    (_("Display"), "display"),
    (_("Power / Battery"), "power"),
    ("Control Center", "control-center"),
    (_("OTA updates"), "ota"),
    (_("Other"), "other"),
)


def _open_folder(path: Path) -> None:
    subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_gui(*, summary: str = "", steps: str = "", expected: str = "", actual: str = "", area: str = "", output_dir: str = DEFAULT_OUTPUT_DIR) -> int:
    """Show one-click collector; optional note only helps identify symptom. GTK 4 + libadwaita, like the Update
    Center and CaramOS Looks."""

    Gtk, Adw, GLib = import_gtk("caramos-ota-audit")
    apply_theme(Gtk, Adw)

    window = Adw.Window(title="CaramOS Audit", default_width=620, default_height=520)
    window.set_icon_name(icon_name(Gtk))
    loop = GLib.MainLoop()
    window.connect("close-request", lambda _window: loop.quit() or False)

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, margin_top=24, margin_bottom=24,
                    margin_start=24, margin_end=24)
    title = Gtk.Label(label=_("Collect a bug report"), xalign=0, wrap=True)
    title.add_css_class("page-title")
    outer.append(title)
    intro = Gtk.Label(label=_("After the problem happens, press the button below. CaramOS collects the state and logs it needs."),
                      xalign=0, wrap=True)
    outer.append(intro)
    privacy = Gtk.Label(label=_("No steps to type. Nothing is uploaded. Passwords, cookies, the clipboard, SSH/GPG keys and browser history are never collected."),
                        xalign=0, wrap=True)
    privacy.add_css_class("dim-label")
    outer.append(privacy)

    group = Adw.PreferencesGroup()
    area_row = Adw.ComboRow(title=_("Problem area:").rstrip(":"), model=Gtk.StringList.new([label for label, _value in AREAS]))
    values = [value for _label, value in AREAS]
    area_row.set_selected(values.index(area) if area in values else 0)
    group.add(area_row)
    note = Adw.EntryRow(title=_("Optional short note, for example: Wi-Fi does not connect when I click it"))
    note.set_text(summary)
    group.add(note)
    outer.append(group)

    status = Gtk.Label(label=_("Ready. Press Collect now right after the problem happens."), xalign=0, wrap=True)
    outer.append(status)
    progress = Gtk.ProgressBar(show_text=True, text=_("Not collected yet"))
    outer.append(progress)

    buttons = Gtk.Box(spacing=12, halign=Gtk.Align.END)
    open_button = Gtk.Button(label=_("Open containing folder"), visible=False)
    close_button = Gtk.Button(label=_("Close"))
    collect_button = Gtk.Button(label=_("Collect now"))
    collect_button.add_css_class("suggested-action")
    for button in (open_button, close_button, collect_button):
        buttons.append(button)
    outer.append(buttons)

    view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=Adw.Clamp(maximum_size=600, child=outer),
                                                      hscrollbar_policy=Gtk.PolicyType.NEVER))
    view.add_top_bar(Adw.HeaderBar())
    window.set_content(view)
    opened: list[Path] = []

    def finish(result) -> bool:
        progress.set_fraction(1.0)
        progress.set_text(_("Done"))
        status.set_text(_("Created: %s") % result.bundle_path)
        collect_button.set_sensitive(True)
        opened[:] = [result.output_dir]
        open_button.set_visible(True)
        return False

    def fail(message: str) -> bool:
        progress.set_fraction(0.0)
        progress.set_text(_("Error"))
        status.set_text(_("Could not create the report: %s") % message)
        collect_button.set_sensitive(True)
        return False

    def start(_: object) -> None:
        selected_area = values[area_row.get_selected()] if area_row.get_selected() < len(values) else "automatic"
        user_note = note.get_text().strip()
        report = AuditReport(
            summary=user_note or _("Automatic report after the problem happened"),
            steps=[_("The user reproduced the problem, then opened CaramOS Audit")],
            expected=_("The feature works normally"),
            actual=user_note or _("See the automatically collected state and logs"),
            area=selected_area,
            created_at=None,
        )
        target_dir = output_dir or DEFAULT_OUTPUT_DIR
        collect_button.set_sensitive(False)
        progress.set_text(_("Collecting"))
        progress.pulse()
        status.set_text(_("Collecting the hardware, network and sound state and the latest logs…"))

        def progress_callback(message: str) -> None:
            GLib.idle_add(status.set_text, str(message))
            GLib.idle_add(progress.pulse)

        def worker() -> None:
            try:
                result = create_audit_bundle(report, target_dir, progress_callback)
                GLib.idle_add(finish, result)
            except Exception as exc:  # pragma: no cover - GUI boundary
                GLib.idle_add(fail, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def close(_button) -> None:
        window.destroy()
        loop.quit()

    collect_button.connect("clicked", start)
    open_button.connect("clicked", lambda _button: opened and _open_folder(opened[0]))
    close_button.connect("clicked", close)
    window.present()
    loop.run()
    return 0
