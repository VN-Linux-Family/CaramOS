"""GTK 4 + libadwaita pages of the CaramOS Update Center, the window of caramos-ota-notifier.

The look is caramos-looks' (CaramOS Looks), the owner's model for every CaramOS app (2026-12-11), as the App Center and
Driver Check: libadwaita's header bar, boxed lists, switches and buttons with the system's accent colour, nothing
tinted, no colour of CaramOS's own (caramos_ota.adw_style); the desktop's font (Be Vietnam Pro on CaramOS); technical
words only under "Details". Up to 1.5.4.7 the window was GTK 3 drawn to look like libadwaita.

The update page keeps its buttons in a bar under the scrolled body, so they stay on screen however small the window
or long the list of changes (issue #77). The status pages (updated, not updated, nothing new) centre a short text with
its buttons right under it, above the collapsed details.

The "Automatic updates" and "Install system fixes automatically" switches (caramos_ota.auto_update,
caramos_ota.system_update) are rows of a boxed list on the update page, the page saying CaramOS is up to date, and the
page of what an automatic update installed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from caramos_ota import auto_update as system_auto_update
from caramos_ota import ppa_source, system_update, system_update_plan
from caramos_ota.diskspace import megabytes_to_free
from caramos_ota.i18n import _, localized, ngettext
from caramos_ota.release import trial_number, upgrade_unfinished

from .constants import APT_BUSY, BUSY, CANCELLED, DISK_FULL, DONE, FAILED, NO_AGENT, OFFLINE, PENDING
from .state import RELEASE_METADATA_NAME, change_rows, format_value, size_parts, update_versions, version_text

# The window's icon, the Update Center's own in the icon theme; the CaramOS flower where an older theme lacks it.
ICON_NAMES = ("caramos-update-center", "caramos-logo")
LOGO_SIZE = 64
STATUS_ICON_SIZE = 64
SPINNER_SIZE = 32
# The width of the text, as the App Center and CaramOS Looks: lines of about 70 letters at most (DESIGN.md).
CONTENT_WIDTH = 560
LINE_CHARS = 60
SMALLEST = (380, 360)
COPIED_MS = 2000   # how long a copy button says "Copied"
# From WIDE_FROM px of window width (a maximized window on 1366x768 and up), the update pages put the changes in two
# lists side by side and the switch beside Details, in WIDE_WIDTH: one 560 px column was a strip down the middle of a
# Full HD screen (owner, 7/12). Each list stays about as wide as the one column, so its lines stay as short.
WIDE_FROM = 960
WIDE_WIDTH = 1100

STATUS_ICONS = {
    DONE: "emblem-ok-symbolic",
    CANCELLED: "dialog-password-symbolic",
    NO_AGENT: "dialog-password-symbolic",
    BUSY: "emblem-synchronizing-symbolic",
    APT_BUSY: "emblem-synchronizing-symbolic",
    PENDING: "emblem-synchronizing-symbolic",
    FAILED: "dialog-warning-symbolic",
}
UP_TO_DATE_ICON = "emblem-ok-symbolic"
ENGINE = "caramos-ota"   # the package that brings every new version

# Only what libadwaita does not do: the log's font. caramos_ota.adw_style has the rest.
CSS = """
.uc-log-view, .uc-log-view text, .uc-command { font-family: monospace; font-size: 0.92em; }
"""

_styled = False


def import_gtk(program: str = "caramos-ota-notifier"):
    """Import GTK 4 and libadwaita lazily, so sessions without a desktop exit quietly; (Gtk, Adw, GLib).

    The renderer is chosen first (caramos_ota.gtk_renderer: cairo, and gl_off: no OpenGL in memory), as every
    CaramOS GTK 4 tool does: the window opens by itself at login on 2 GB machines. program: the name GTK gives the
    window (its WM_CLASS), set before GTK starts, which the taskbar matches to the menu entry's StartupWMClass.
    """

    import sys

    if "gi.repository.Adw" in sys.modules:   # GTK is open already: the renderer was chosen the first time
        return sys.modules["gi.repository.Gtk"], sys.modules["gi.repository.Adw"], sys.modules["gi.repository.GLib"]
    from caramos_ota import gl_off, gtk_renderer, session_env

    session_env.remember()  # for the programs these windows start
    gtk_renderer.apply()  # cairo without a graphics card driver or with 8 GB of memory or less
    import gi

    from gi.repository import GLib

    GLib.set_prgname(program)
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Adw", "1")
    with gl_off.while_gtk_opens():   # and then no OpenGL in memory either
        from gi.repository import Adw, GLib, Gtk

    return Gtk, Adw, GLib


def apply_theme(Gtk, Adw) -> None:
    """libadwaita, CaramOS's shared rules (adw_style) and the log's font, once; libadwaita follows light and dark."""

    global _styled
    if _styled:
        return
    _styled = True
    Adw.init()
    from caramos_ota import adw_style

    adw_style.apply()
    from gi.repository import Gdk

    display = Gdk.Display.get_default()
    if display is not None:
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def icon_name(Gtk) -> str:
    """The first of ICON_NAMES the icon theme has."""

    from gi.repository import Gdk

    display = Gdk.Display.get_default()
    if display is not None:
        theme = Gtk.IconTheme.get_for_display(display)
        for name in ICON_NAMES:
            if theme.has_icon(name):
                return name
    return ICON_NAMES[-1]


# What the pages say ----------------------------------------------------------------------------


def update_intro(update_info: dict[str, Any]) -> tuple[str, str]:
    """Headline and sentence of the update page.

    The version number leads when the update brings a new one. Timestamp migrations can also come without one (the
    same 1.4.0 before and after): then the headline names the version they are for.
    """

    current, target = update_versions(update_info)
    if target and target != current:
        return "CaramOS %s" % target, (_("You are using %s.") % current) if current else ""
    count = len(change_rows(update_info))
    sentence = ngettext(
        "This update has %d change for the version you have.",
        "This update has %d changes for the version you have.",
        count,
    ) % count
    if target:
        return _("An update for CaramOS %s") % target, sentence
    return _("A new CaramOS update is available"), sentence


def is_security_update(update_info: dict[str, Any]) -> bool:
    return format_value(update_info.get("severity"), "").lower() == "security"


def update_details(update_info: dict[str, Any]) -> list[tuple[str, str]]:
    """The technical facts under Details, as (name, value): the size of each part, one a line, and the channel."""

    rows = []
    names = [package.get("name") for package in update_info.get("packages") or [] if isinstance(package, dict)]
    # An update that only changes the version number has no parts to size ("Release metadata").
    version_only = bool(names) and all(name == RELEASE_METADATA_NAME for name in names)
    parts = [] if version_only else size_parts(localized(update_info, "size"))
    if parts:
        rows.append((_("Size"), "\n".join(parts)))
    channel = format_value(update_info.get("channel"), "")
    if channel:
        rows.append((_("Update channel"), channel))
    return rows


def progress_title(update_info: dict[str, Any] | None) -> str:
    current, target = update_versions(update_info or {})
    if target and target != current:
        return _("Updating to CaramOS %s") % target
    return _("Updating CaramOS")


def done_title(update_info: dict[str, Any] | None) -> str:
    current, target = update_versions(update_info or {})
    if target and target != current:
        return _("Updated to CaramOS %s") % target
    return _("CaramOS was updated")


def until_a_click_text(reason: str) -> str:
    """The text of an Update that installed nothing and waits for a click (caramos_ota.wait_words.until_a_click), one
    sentence a line; "" for a reason without such words."""

    from caramos_ota.wait_words import until_a_click

    return "\n".join(until_a_click(reason))


def result_texts(outcome: str, update_info: dict[str, Any] | None, *, can_ask_for_help: bool, reason: str = "",
                 detail: str = "", until_a_click: bool = False) -> tuple[str, str]:
    """Title and text of the page shown after an update run: what happened, then what to do, a line each.

    One sentence a line: the centred text then breaks where the sentences do, not before a last lone word.
    reason, detail: why a part waits (PENDING), from the newest transaction (caramos_ota.auto_update.pending_wait).
    until_a_click: automatic updates are off and nothing of the update went in (auto_update.whole_update_waits): a
    wait at the rollout gate is then "not updated", and only a click installs it later, never the computer by itself.
    """

    if outcome == DONE:
        return done_title(update_info), _("Some changes show after you log in again.")
    if outcome == NO_AGENT:
        return _("The password window did not open"), "\n".join((
            _("This session cannot ask for the administrator password right now."),
            _("Log out and log in again, then click Try again."),
        ))
    if outcome == CANCELLED:
        return _("Not updated yet"), "\n".join((
            _("Updating needs the password of an administrator account."),
            _("Click Try again and type it when asked."),
        ))
    if outcome == BUSY:
        return _("Another update is running"), "\n".join((
            _("CaramOS is already updating, in another Update Center window or in the background."),
            _("Wait until it finishes, then click Try again."),
        ))
    if outcome == APT_BUSY:
        return _("Another program is installing software"), "\n".join((
            _("Another program, such as the App Center or Update Manager, is installing software on this computer."),
            _("When it has finished, click Try again."),
        ))
    if outcome == PENDING and until_a_click and until_a_click_text(reason):
        return _("Not updated yet"), until_a_click_text(reason)
    if outcome == PENDING:
        # What happens next depends on why: the reason's own words when the step said one, else only where to look.
        # A disk without its figure has only 4a's sentence, about an automatic try: here the person clicked Update.
        if waiting_text(reason, detail) and (reason != system_auto_update.DISK or _disk_text(detail)):
            return _("Part of this update has to wait"), waiting_text(reason, detail)
        return _("Part of this update has to wait"), "\n".join((
            _("The rest cannot install right now."),
            _("Open Details to see why."),
        ))
    advice = (_("Click Ask for help to ask VNLF, with this update's log attached.") if can_ask_for_help
              else _("Open the Update Center again later to try once more."))
    return _("Could not update"), "\n".join((_("The update stopped because of an error."), advice))


def auto_update_texts() -> tuple[str, str]:
    """Title and description of the "Automatic updates" switch."""

    return _("Automatic updates"), _("New versions of CaramOS install automatically, and a message tells you when "
                                     "they are done.")


def system_update_texts() -> tuple[str, str]:
    """Title and description of the "Install system fixes automatically" switch."""

    return (
        _("Install system fixes automatically"),
        _("Security and bug fixes for Ubuntu, Firefox and the kernel, installed in the background while the computer "
          "is plugged in."),
    )


def waits_for_drivers(why: str) -> str:
    """The drivers that keep the new kernel away, as a person reads them ("evdi, virtualbox"); "" for another reason."""

    reason, _colon, detail = str(why or "").partition(": ")
    if reason not in (system_update_plan.DKMS_FAILS, system_update_plan.DKMS_NO_PREBUILT):
        return ""
    return ", ".join(module.split("/")[0] for module in detail.split(", "))


def system_waits_text(why: str) -> str:
    """Why system fixes wait, under the switches ("" for none): the "waits" of caramos_ota.system_update's state."""

    reason, _colon, detail = str(why or "").partition(": ")
    if drivers := waits_for_drivers(why):
        return _("The new kernel waits until this computer's own drivers work with it: %s. Other fixes still install as "
                 "usual.") % drivers
    if reason == system_update_plan.DKMS_NOT_TRIED:
        return _("The new kernel waits until this computer's own drivers have been tried with it. Other fixes still "
                 "install as usual.")
    only_kernel = reason == system_update_plan.NO_ROOM_KERNEL
    shortage = disk_shortage(detail) if only_kernel or reason == system_update_plan.NO_ROOM else None
    if shortage is None:
        return ""
    if only_kernel and shortage[0] == BOOT:
        return _("The boot partition (/boot) has no room for the new kernel. Other fixes still install as usual.")
    if only_kernel:
        return _("The new kernel needs about %s MB more free space. Try emptying the Trash and your Downloads folder. Other "
                 "fixes still install as usual.") % megabytes_to_free(shortage[1])
    return _("System fixes need about %s MB more free space. Try emptying the Trash and your Downloads folder; they then "
             "install automatically.") % megabytes_to_free(shortage[1])


# What a wait for the person carries in its detail (plan 4b, Task 1): "<mount> <MiB still needed>" or "/boot read-only"
# with disk, the names of the held packages with held. It comes from root's state.json; a detail of another form gives
# the general sentence of 4a, and never a command.
BOOT = "/boot"
BOOT_READ_ONLY = "/boot read-only"
# So many days the background system update has to finish what is half installed before the person is offered help.
HALF_INSTALLED_DAYS = 3


def held_packages(detail: str) -> list[str]:
    """The packages of a held wait's detail, when every word is a package name; [] otherwise."""

    from caramos_ota.release_packages import valid_name

    names = str(detail or "").split(" ")
    return names if all(valid_name(name) for name in names) else []


def unhold_command(detail: str) -> str:
    """The command that lifts the holds of a held wait's detail ("" when it names no packages)."""

    names = held_packages(detail)
    return "sudo apt-mark unhold " + " ".join(names) if names else ""


def disk_shortage(detail: str) -> tuple[str, int] | None:
    """(mount, MB still needed) of a disk wait's detail, None for any other form."""

    parts = str(detail or "").split(" ")
    if len(parts) != 2 or not parts[0].startswith("/") or not parts[1].isdigit() or not parts[1].isascii():
        return None
    megabytes = int(parts[1])
    return (parts[0], megabytes) if megabytes > 0 else None


def boot_problem(reason: str, detail: str) -> str:
    """"read-only" or "full" when a disk wait is about /boot, else "": the person then needs a helper."""

    if reason != system_auto_update.DISK:
        return ""
    if detail == BOOT_READ_ONLY:
        return "read-only"
    shortage = disk_shortage(detail)
    return "full" if shortage and shortage[0] == BOOT else ""


def source_text(outcome: str, *, can_ask_for_help: bool) -> str:
    """What the button of ppa-disabled did (auto_update.enable_source's answer)."""

    if outcome == ppa_source.CHECKING:
        return _("The CaramOS update source is on again. The computer is checking for updates now; you can close this "
                 "window.")
    if outcome == ppa_source.LATER:
        return _("The CaramOS update source is on again. The computer looks for updates at its next daily check.")
    if outcome == CANCELLED:
        return _("The update source is still off: it needs an administrator's password. Click the button to try again.")
    if outcome == NO_AGENT:
        return _("The password window did not open. Log out and log in again, then click this button once more.")
    if can_ask_for_help:
        return _("The update source could not be turned on. Click Ask for help and we will sort it out with you.")
    return _("The update source could not be turned on. Please try again later.")


def needs_help(reason: str, detail: str) -> bool:
    """The words of this wait ask the person to click Ask for help."""

    return reason == system_auto_update.BOOT_FAT or bool(boot_problem(reason, detail)) or \
        reason == system_auto_update.HALF_INSTALLED and _stays_half_installed(detail)


def _half_installed(detail: str) -> tuple[date | None, list[str]]:
    """(the day since when, the half-installed packages) of a half-installed wait's detail, "2026-12-24 bluez
    cups" (handover_download.others_half_installed); (None, []) for any other form."""

    day, _space, names = str(detail or "").partition(" ")
    try:
        return date.fromisoformat(day), held_packages(names)
    except ValueError:
        return None, []


def _stays_half_installed(detail: str) -> bool:
    """Nothing on this computer will finish what is half installed: the background system update, which usually does, is
    off, or it had HALF_INSTALLED_DAYS and did not (it installs nothing when the repair would remove something). A day
    in the future is that of a clock that was wrong: it counts as long ago."""

    if not system_update.is_enabled():
        return True
    since = _half_installed(detail)[0]
    return since is not None and not 0 <= (date.today() - since).days < HALF_INSTALLED_DAYS


def half_installed_sentence(detail: str) -> str:
    """The first sentence of a half-installed wait that needs help: of a program only when dpkg names one."""

    if _half_installed(detail)[1]:
        return _("Another program on this computer is only partly installed, so this update cannot install.")
    return _("The software installer of this computer reports an error, so this update cannot install.")


def _half_installed_text(detail: str) -> str:
    if _stays_half_installed(detail):
        return " ".join((half_installed_sentence(detail),
                         _("Click Ask for help and we will sort it out with you.")))
    if _half_installed(detail)[1]:
        return _("Another program on this computer is only partly installed, so this update cannot install yet. The "
                 "background system update usually finishes it, and the next check tries again.")
    return _("The software installer of this computer reports an error, so this update cannot install yet. The next check "
             "tries again.")


def _held_text(detail: str) -> str:
    names = held_packages(detail)
    if not names:
        return ""
    return ngettext("%s is locked to its current version on this computer, which keeps the update from installing. "
                    "To unlock it, run this in a terminal:",
                    "%s are locked to their current versions on this computer, which keeps the update from "
                    "installing. To unlock them, run this in a terminal:", len(names)) % ", ".join(names)


def _disk_text(detail: str) -> str:
    problem = boot_problem(system_auto_update.DISK, detail)
    if problem == "read-only":
        return _("The boot partition (/boot) is read-only, so this update cannot be installed. Click Ask for help "
                 "and we will sort it out with you.")
    if problem == "full":
        return _("The boot partition (/boot) is too full for this update. Click Ask for help and we will sort it out "
                 "with you.")
    shortage = disk_shortage(detail)
    if shortage is None:
        return ""
    return _("This update needs about %s MB more free space. Try emptying the Trash and your Downloads folder; the "
             "update then installs automatically after the next check.") % megabytes_to_free(shortage[1])


def waiting_text(reason: str, detail: str = "") -> str:
    """Why the last automatic try waited, under the switch of the update page ("" for none). detail: the wait's
    detail (state.json), which names the drive and the MB for disk and the packages for held; without one, or in
    another form, the general sentence."""

    if reason == system_auto_update.DISK and _disk_text(detail):
        return _disk_text(detail)
    if reason == system_auto_update.HELD and _held_text(detail):
        return _held_text(detail)
    if reason == system_auto_update.HALF_INSTALLED:
        return _half_installed_text(detail)
    texts = {
        system_auto_update.METERED: _("It could not update automatically this time: the connection is metered."),
        system_auto_update.BATTERY: _("It could not update automatically this time: the battery is low and the "
                                      "charger is not plugged in."),
        system_auto_update.DISK: _("It could not update automatically this time: the drive is almost full."),
        system_auto_update.APT_BUSY: _("It could not update automatically this time: another program was installing "
                                       "software."),
        system_auto_update.OTA_BUSY: _("It could not update automatically this time: another update was running."),
        system_auto_update.IN_USE: _("This update changes the desktop, so it installs automatically the next time the "
                                     "computer starts, before the login screen. This happens only once. Click Update "
                                     "to install it now."),
        system_auto_update.NO_NETWORK: _("It could not update automatically at startup: there was no network, or the "
                                         "CaramOS servers could not be reached. It will try again the next time the "
                                         "computer starts."),
        system_auto_update.TIME_LIMIT: _("Part of this update was installed at startup; the rest will install the next "
                                         "time the computer starts. Click Update to finish it now."),
        system_auto_update.GAVE_UP: _("This update did not finish in the last three startups. Click Update to install "
                                      "it."),
        system_auto_update.FAILED_BEFORE: _("The last automatic update did not work. Click Update to try again."),
        system_auto_update.LIVE: _("The computer is running from a USB stick, so it does not update automatically."),
        system_auto_update.ROLLOUT: _("This version is being sent out to computers in stages. Yours will update "
                                      "automatically when its turn comes."),
        system_auto_update.ROLLOUT_UNREACHABLE: _("Your computer could not reach the CaramOS site to find out whether "
                                                  "its turn has come. It will ask again tomorrow."),
        system_auto_update.NOT_PUBLISHED: _("This version is not ready to download yet. Your computer will try "
                                            "again tomorrow."),
        system_auto_update.NOT_DOWNLOADED: _("This version is not fully downloaded yet. The next check will continue "
                                             "the download."),
        system_auto_update.PPA_DISABLED: _("The CaramOS update source is turned off on this computer, so new "
                                           "versions cannot arrive."),
        system_auto_update.HELD: _("Some software is held at its old version (apt-mark hold), so this update "
                                   "cannot install."),
        system_auto_update.BOOT_FAT: _("The boot partition (/boot) of this computer is formatted as FAT, so this "
                                       "update cannot be installed. Click Ask for help and we will sort it out with "
                                       "you."),
        system_auto_update.OVERLAY: _("The system drive is frozen, so the computer does not update automatically."),
    }
    return texts.get(reason, "")


def auto_updated_texts(result: dict[str, Any], *, can_restart: bool = False) -> tuple[str, str, str]:
    """Title, sentence and hint of the page of what an automatic update installed.

    can_restart: the page has a Restart button, so the hint also asks to save first, as Driver Check does.
    """

    if result.get("restart"):
        # With a part that waits, a restart does not finish the update: the notification's words.
        hint = _("Restart the computer to use it.") if result.get("waiting") else _("Restart to finish.")
        if can_restart:
            hint = " ".join((hint, _("Save your work first.")))
    else:
        from .auto_update import after_update

        hint = after_update(result)
    if result.get("waiting"):
        # Part of the update installed; the rest waits (caramos_ota.auto_update.install).
        return _("Part of the CaramOS update is installed"), _("The rest cannot install right now."), hint
    return done_title(result.get("update") or {}), _("CaramOS installed this update automatically."), hint


def check_failed_texts(outcome: str, *, can_ask_for_help: bool) -> tuple[str, str]:
    """Title and text of the page shown when the check for new versions did not work, one sentence a line.

    Up to 1.5.0 the Update Center said CaramOS was up to date instead: it never asked the CaramOS PPA itself.
    """

    if outcome == APT_BUSY:
        # Up to 1.5.4.10 this said the check had stopped because of an error, and offered to ask VNLF (ticket H-1272).
        return _("Another program is installing software"), "\n".join((
            _("Another program, such as the App Center or Update Manager, is installing software on this computer."),
            _("When it has finished, click Try again."),
        ))
    if outcome == DISK_FULL:
        return _("Could not check for updates"), "\n".join((
            _("The drive is full, so the computer cannot look for new versions."),
            _("Empty the Trash and delete files you no longer need in Downloads, then click Try again."),
        ))
    if outcome == OFFLINE:
        return _("Could not check for updates"), "\n".join((
            _("The computer could not reach the CaramOS update server."),
            _("Check the internet connection, then click Try again."),
            _("On a company network, ask its administrator to allow the CaramOS update server: its address is "
              "under Details."),
        ))
    if outcome == NO_AGENT:
        return _("The password window did not open"), "\n".join((
            _("This session cannot ask for the administrator password right now."),
            _("Log out and log in again, then click Try again."),
        ))
    if outcome == CANCELLED:
        return _("Could not check for updates"), "\n".join((
            _("This account is not allowed to check for updates on this computer."),
            _("Ask the computer's administrator to open the Update Center."),
        ))
    advice = (_("Click Ask for help to ask VNLF, with the check's log attached.") if can_ask_for_help
              else _("Open the Update Center again later to try once more."))
    return _("Could not check for updates"), "\n".join((_("Checking stopped because of an error."), advice))


def held_texts(release: str) -> tuple[str, str]:
    """Title and sentence for a computer where somebody locked caramos-ota itself, so that this newer one waits; the
    command follows (_waiting_actions)."""

    return _("CaramOS %s cannot install yet") % release, _held_text(ENGINE)


def moved_texts() -> tuple[str, str]:
    """Title and sentence for a computer that Linux Mint's own tool moved to Mint 27, or began to
    (caramos_ota.release.moved_by_mint); the sentence is that of the command line."""

    if upgrade_unfinished():
        return (_("The upgrade to Linux Mint 27 has not finished"),
                _("Linux Mint's own tool has started moving this computer to Mint 27 but has not finished, so CaramOS "
                  "updates are paused here for now. To go back, open Timeshift and restore a snapshot from before the "
                  "upgrade. If there is none, write to us in Feedback & Help."))
    return (_("This computer was upgraded to Linux Mint 27"),
            _("CaramOS 1.7 does not support Linux Mint 27, so CaramOS does not update here any more. Your own files are "
              "still there. To get CaramOS back, open Timeshift and restore a snapshot from before the upgrade. If "
              "there is none, write to us in Feedback & Help."))


def upgrading_texts() -> tuple[str, str]:
    """Title and sentence while caramos-upgrade takes the computer to CaramOS 2 (caramos_ota.release.upgrading); the
    sentence is that of the command line."""

    return (_("The upgrade to CaramOS 2 is under way"),
            _("This computer is about to be upgraded to CaramOS 2, so other updates are paused. They resume once the "
              "upgrade is finished or called off."))


def no_update_text(status: dict[str, str] | None) -> str:
    current = version_text((status or {}).get("current_version"))
    using = (_("You are using the latest version, %s.") % current) if current else _("You are using the latest version.")
    if trial := trial_number():
        using = _("You are using the latest trial version, %s.") % trial
    return "\n".join((using, _("The computer checks for new versions every day.")))




# Widgets -------------------------------------------------------------------------------------------


def _label(Gtk, text: str, *classes: str, center: bool = False):
    """A wrapping label whose lines stay short enough to read (LINE_CHARS)."""

    from gi.repository import Pango

    label = Gtk.Label(label=text, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=LINE_CHARS,
                      xalign=0.5 if center else 0.0, halign=Gtk.Align.CENTER if center else Gtk.Align.FILL)
    if center:
        label.set_justify(Gtk.Justification.CENTER)
    for css_class in classes:
        label.add_css_class(css_class)
    return label


def _button(Gtk, text: str, callback, *, suggested: bool = False, pill: bool = False):
    button = Gtk.Button(label=text)
    if suggested:
        button.add_css_class("suggested-action")
    if pill:
        button.add_css_class("pill")
    button.connect("clicked", lambda _button: callback())
    return button


def _escape(text: str) -> str:
    from gi.repository import GLib

    return GLib.markup_escape_text(text)


def _intro(Gtk, headline: str, sentence: str):
    """The Update Center's icon beside the version and a sentence, as the top of an app's page in the App Center."""

    intro = Gtk.Box(spacing=16)
    intro.append(Gtk.Image(icon_name=icon_name(Gtk), pixel_size=LOGO_SIZE, valign=Gtk.Align.CENTER))
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER, hexpand=True)
    texts.append(_label(Gtk, headline, "page-title"))
    if sentence:
        texts.append(_label(Gtk, sentence, "dim-label"))
    intro.append(texts)
    return intro


def _change_row(Gtk, Adw, title: str, description: str = "", *classes: str):
    """A change of "What's new": its title over its notes, one paragraph per line of the description, each the size
    of normal text with room between them (up to 1.7.0 they were a row's subtitle: one small, dense block)."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=12, margin_bottom=12, margin_start=12,
                  margin_end=12)
    box.append(_label(Gtk, title, "heading"))
    for note in description.split("\n"):
        if note.strip():
            box.append(_label(Gtk, note.strip()))   # the window's own font: libadwaita's .body is larger
    row = Adw.PreferencesRow(title=_escape(title), activatable=False)
    row.set_child(box)
    for css_class in classes:
        row.add_css_class(css_class)
    return row


def _section(Adw, heading: str, rows: list):
    """A titled boxed list: libadwaita's preferences group."""

    group = Adw.PreferencesGroup(title=_escape(heading))
    for row in rows:
        group.add(row)
    return group


def _details(Adw, rows: list[tuple[str, str]]):
    """Technical facts in a collapsed Details row: each name over its value."""

    group = Adw.PreferencesGroup()
    expander = Adw.ExpanderRow(title=_("Details"))
    for name, value in rows:
        row = Adw.ActionRow(title=_escape(name), subtitle=_escape(value), subtitle_lines=0)
        row.add_css_class("property")
        expander.add_row(row)
    group.add(expander)
    return group


def _log_details(Gtk, text: str, *, fill: bool):
    """A collapsed Details expander over a read-only log; returns (expander, text view).

    fill: once open, the log takes the rest of the page (the progress page) instead of 180 px.
    """

    expander = Gtk.Expander(label=_("Details"), vexpand=fill)
    scroll = Gtk.ScrolledWindow(min_content_height=180, vexpand=fill, margin_top=8)
    scroll.add_css_class("card")
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=12,
                        right_margin=12, top_margin=8, bottom_margin=8)
    view.add_css_class("uc-log-view")
    view.get_buffer().set_text(text)
    scroll.set_child(view)
    expander.set_child(scroll)
    return expander, view


def _scrolled_body(Gtk, Adw, width: int = CONTENT_WIDTH):
    """(scrolled window, body box, clamp) of a page: the text at width (CONTENT_WIDTH) in the middle, 24 px margins and
    between sections."""

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, margin_top=24, margin_bottom=24,
                   margin_start=24, margin_end=24)
    clamp = Adw.Clamp(maximum_size=width, tightening_threshold=width, child=body)
    scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, child=clamp,
                                min_content_height=120)
    return scroll, body, clamp


def _page(Gtk, Adw, body_children: list, buttons: list, hint: str = "", *, wide: list | None = None,
          width: int = CONTENT_WIDTH):
    """A scrolled body over a fixed bar that is always visible: the hint at the left, the buttons at the right with the
    main one last. The bar's content is as wide as the body's, so the buttons end where the text ends.

    wide: (widget, property, value) to set while the window is at least WIDE_FROM wide; the body and the bar are then
    WIDE_WIDTH wide. None: the page never changes its layout (width: its body's width).
    """

    page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    scroll, body, clamp = _scrolled_body(Gtk, Adw, width)
    for child in body_children:
        body.append(child)
    if wide is None:
        page.append(scroll)
    else:
        # Adw.BreakpointBin needs a size of its own: the smallest window's, without the header bar and the action bar.
        responsive = Adw.BreakpointBin(child=scroll, width_request=SMALLEST[0], height_request=120, vexpand=True)
        breakpoint_ = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(f"min-width: {WIDE_FROM}px"))
        for name in ("maximum-size", "tightening-threshold"):
            breakpoint_.add_setter(clamp, name, WIDE_WIDTH)
        for widget, name, value in wide:
            breakpoint_.add_setter(widget, name, value)
        responsive.add_breakpoint(breakpoint_)
        page.append(responsive)
    if buttons or hint:
        page.append(Gtk.Separator())
        bar = Gtk.Box(spacing=12)
        bar.add_css_class("action-bar")
        note = _label(Gtk, hint, "dim-label")
        note.set_hexpand(True)
        note.set_valign(Gtk.Align.CENTER)
        # At least 12 letters a line. GTK 4 sizes the window's content by its height at its narrowest: a hint that
        # could wrap after every letter was 45 lines tall there, and pushed the bar out of a small window.
        from gi.repository import Pango

        note.set_wrap_mode(Pango.WrapMode.WORD)
        note.set_width_chars(12)
        bar.append(note)
        for button in buttons:
            button.set_valign(Gtk.Align.CENTER)
            bar.append(button)
        # The action bar's padding stays on the whole width; its content is as wide as the body's text, inside the
        # body's 24 px margins.
        bar_width = width - 48
        bar_clamp = Adw.Clamp(maximum_size=bar_width, tightening_threshold=bar_width, child=bar)
        bar_clamp.add_css_class("action-bar")
        bar.remove_css_class("action-bar")
        if wide is not None:
            for name in ("maximum-size", "tightening-threshold"):
                breakpoint_.add_setter(bar_clamp, name, WIDE_WIDTH - 48)
        page.append(bar_clamp)
    return page


def _changes(Gtk, Adw, heading: str, changes: list[tuple[str, str, tuple[str, ...]]], extras: list):
    """The changes of an update under heading, then extras (the Automatic updates switch, Details): (children, wide).

    One boxed list, the extras under it; from WIDE_FROM, two boxed lists side by side (the first half of the changes,
    then the rest) and the extras side by side under them. Rows hold only text, so the two layouts have rows of their
    own; the extras, which have state, move between the two places.
    changes: (title, description, CSS classes) of each row.
    """

    narrow = _section(Adw, heading, [_change_row(Gtk, Adw, title, text, *classes) for title, text, classes in changes])
    half = (len(changes) + 1) // 2
    columns = Gtk.Box(spacing=24, homogeneous=True)
    for part in (changes[:half], changes[half:]):
        if part:
            listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START)
            listbox.add_css_class("boxed-list")
            for title, text, classes in part:
                listbox.append(_change_row(Gtk, Adw, title, text, *classes))
            columns.append(listbox)
        else:
            columns.append(Gtk.Box())   # an empty right column: a single change stays half as wide, its lines short
    wide_section = Adw.PreferencesGroup(title=_escape(heading), visible=False)
    wide_section.add(columns)
    children = [narrow, wide_section]
    wide = [(narrow, "visible", False), (wide_section, "visible", True)]
    if extras:
        below = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        for extra in extras:
            extra.set_valign(Gtk.Align.START)
            below.append(extra)
        wide += [(below, "orientation", Gtk.Orientation.HORIZONTAL), (below, "homogeneous", True)]
        if len(extras) == 1:
            # The same for a lone switch; the empty column shows only side by side.
            empty = Gtk.Box(visible=False)
            below.append(empty)
            wide.append((empty, "visible", True))
        children.append(below)
    return children, wide


@dataclass
class AutoUpdateSwitch:
    """The update switches of a page: "Automatic updates" and "Install system fixes automatically".

    on_toggle(wanted, finish) and on_system_toggle(wanted, finish) run when the person flips a switch; each changes its
    setting (an administrator's password) and then calls finish(actual) with the setting as it is, which puts the switch
    there. note: why the last automatic try waited (caramos_ota.auto_update.REASONS), said under the switches, with
    note_detail (the wait's detail) and what the person can do there (_waiting_actions); system_waits: why system fixes
    wait (system_waits_text), said there too; on_help: Ask for help, for a
    wait whose words ask for it (needs_help); on_enable_source(finish): the button of ppa-disabled, which turns the
    CaramOS update source on (an administrator's password) and then calls finish(outcome) (auto_update.enable_source);
    on_source_help: Ask for help, beside that button when it failed.
    """

    enabled: bool
    on_toggle: Callable[[bool, Callable[[bool], Any]], Any]
    note: str = ""
    system_enabled: bool = True
    on_system_toggle: Callable[[bool, Callable[[bool], Any]], Any] | None = None
    note_detail: str = ""
    on_help: Callable[[], Any] | None = None
    on_enable_source: Callable[[Callable[[str], Any]], Any] | None = None
    on_source_help: Callable[[], Any] | None = None
    system_waits: str = ""


def _auto_update_list(Gtk, Adw, model: AutoUpdateSwitch):
    """The switches in a boxed list (title, description, switch at the right), and the note under them."""

    group = Adw.PreferencesGroup()

    def add_row(title: str, description: str, attr: str, on_toggle) -> None:
        switch = Gtk.Switch(active=getattr(model, attr), valign=Gtk.Align.CENTER)
        switch.update_property([Gtk.AccessibleProperty.LABEL], [title])
        syncing = [False]

        def finish(actual: bool) -> bool:
            syncing[0] = True
            switch.set_active(actual)
            switch.set_state(actual)
            syncing[0] = False
            switch.set_sensitive(True)
            setattr(model, attr, actual)
            return False   # once, as a GLib idle callback

        def state_set(widget, wanted: bool) -> bool:
            if syncing[0] or wanted == getattr(model, attr) or on_toggle is None:
                return False
            widget.set_sensitive(False)
            on_toggle(wanted, finish)
            return True   # the switch shows the new place; its state follows once the setting is written

        switch.connect("state-set", state_set)
        row = Adw.ActionRow(title=_escape(title), subtitle=_escape(description), subtitle_lines=0)
        row.add_suffix(switch)
        row.set_activatable_widget(switch)
        group.add(row)

    add_row(*auto_update_texts(), "enabled", model.on_toggle)
    add_row(*system_update_texts(), "system_enabled", model.on_system_toggle)
    note = waiting_text(model.note, model.note_detail) if model.enabled else ""
    notes = [note] if note and not _said_at_the_top(model) else []
    if model.system_enabled and (system_note := system_waits_text(model.system_waits)):
        notes.append(system_note)
    if not notes:
        return group
    section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    section.append(group)
    for text in notes:
        section.append(_label(Gtk, text, "dim-label"))
    return section


def _waits_for_you(model: AutoUpdateSwitch | None) -> bool:
    """The update waits for the person (disk, ppa-disabled, held, or a wait that needs help): its words and what to do
    stand at the top of the update page, under the version, where the notification's "See what to do" brings them; the
    other waits end by themselves (_said_at_the_top)."""

    from .auto_update import WAITS_FOR_YOU

    return model is not None and model.enabled and bool(waiting_text(model.note, model.note_detail)) and \
        (model.note in WAITS_FOR_YOU or needs_help(model.note, model.note_detail))


def _said_at_the_top(model: AutoUpdateSwitch | None) -> bool:
    """The wait's words stand under the version: those for the person (_waits_for_you), and those of a computer whose
    turn has not come. Up to 2.0's trial the latter stood below all of "What's new", so a person saw a new version
    and an Update button, and not why the computer had not updated. The other waits are said dimly under the switches."""

    return _waits_for_you(model) or (model is not None and model.enabled and
                                     model.note in system_auto_update.WAITS_ITS_TURN)


def _waiting_block(Gtk, Adw, model: AutoUpdateSwitch):
    """The words of a wait, then what they can do about it (_waiting_actions)."""

    block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    sentence = _label(Gtk, waiting_text(model.note, model.note_detail))
    block.append(sentence)
    for action in _waiting_actions(Gtk, model.note, model.note_detail, on_help=model.on_help,
                                   on_enable_source=model.on_enable_source, on_source_help=model.on_source_help,
                                   sentence=sentence):
        block.append(action)
    # As wide as one column of the changes on a wide page: lines of a readable length.
    return Adw.Clamp(maximum_size=CONTENT_WIDTH, tightening_threshold=CONTENT_WIDTH, child=block,
                     halign=Gtk.Align.START)


def _waiting_actions(Gtk, reason: str, detail: str, *, on_help=None, on_enable_source=None, on_source_help=None,
                     sentence=None, centred: bool = False) -> list:
    """What the person can do about a wait, under its words (the update page and, centred, the page after Update):
    - held: the command, selectable, on a line of its own, and under it a button that copies it;
    - /boot full or read-only, a program that stays half installed: Ask for help (on_help; the page after Update has it
      among its buttons instead);
    - ppa-disabled: Turn the CaramOS update source on (on_enable_source, on_source_help, _enable_source_action).
    sentence: the label with the wait's words, which ppa-disabled changes once the source is on."""

    align = Gtk.Align.CENTER if centred else Gtk.Align.START
    if reason == system_auto_update.PPA_DISABLED and on_enable_source is not None:
        return [_enable_source_action(Gtk, on_enable_source, on_source_help, sentence, align, centred)]
    widgets = []
    command = unhold_command(detail) if reason == system_auto_update.HELD else ""
    if command:
        frame = Gtk.Box(halign=align)
        frame.add_css_class("card")
        # A line of its own, so that it breaks only when it is longer than the page is wide.
        text = Gtk.Label(label=command, selectable=True, wrap=True, xalign=0.0, margin_start=12, margin_end=12,
                         margin_top=8, margin_bottom=8)
        text.add_css_class("uc-command")
        frame.append(text)
        widgets.append(frame)
        copy = Gtk.Button(label=_("Copy the command"), halign=align)
        from gi.repository import GLib

        def copy_command(button) -> None:
            button.get_clipboard().set(command)
            button.set_label(_("Copied"))
            GLib.timeout_add(COPIED_MS, lambda: button.set_label(_("Copy the command")))   # None: once

        copy.connect("clicked", copy_command)
        widgets.append(copy)
    if on_help is not None and needs_help(reason, detail):
        widgets.append(_button(Gtk, _("Ask for help"), on_help))
        widgets[-1].set_halign(align)
    return widgets


def _enable_source_action(Gtk, on_enable_source, on_source_help, sentence, align, centred: bool):
    """The button of ppa-disabled. A click greys it while on_enable_source(finish) asks for an administrator's
    password and runs the helper (caramos-enable-source-helper). finish(outcome) says how it went (source_text):
    - the source is on: in place of the sentence that it is off, and the button goes;
    - no password, or a failure: under that sentence, which is still true, and the button is back. After a failure
      Ask for help stands beside it (on_source_help, None where help is not available). The next click clears it."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=align)
    said = Gtk.Label(label="", wrap=True, max_width_chars=LINE_CHARS, xalign=0.5 if centred else 0.0, halign=align,
                     visible=False)
    if centred:
        said.set_justify(Gtk.Justification.CENTER)
        said.add_css_class("body")   # as the sentence above it on that page
    box.append(said)
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, halign=align)
    button = Gtk.Button(label=_("Turn the CaramOS update source on"))
    row.append(button)
    help_button = _button(Gtk, _("Ask for help"), on_source_help) if on_source_help is not None else None
    if help_button is not None:
        help_button.set_visible(False)
        row.append(help_button)
    for each in (button, help_button):
        if each is not None:   # side by side in the smallest window too (SMALLEST): their words may take two lines
            each.get_child().set_wrap(True)
            each.get_child().set_justify(Gtk.Justification.CENTER)
    box.append(row)

    def finish(outcome: str) -> bool:
        text = source_text(outcome, can_ask_for_help=help_button is not None)
        if outcome in (ppa_source.CHECKING, ppa_source.LATER):
            box.set_visible(False)
            sentence.set_label(text)
        else:
            said.set_label(text)
            said.set_visible(True)
            button.set_sensitive(True)
            if help_button is not None:
                help_button.set_visible(outcome == FAILED)
        return False   # once, as a GLib idle callback

    def clicked(_button) -> None:
        button.set_sensitive(False)   # one password window at a time
        said.set_visible(False)
        if help_button is not None:
            help_button.set_visible(False)
        on_enable_source(finish)

    button.connect("clicked", clicked)
    return box


def _status_page(Gtk, Adw, icon_name_: str | None, title: str, text, buttons: list, detail: str = "", extra=None,
                 under_text=None):
    """text: a string, or the label with it when the caller changes it later (the button of ppa-disabled).

    A centred status, as libadwaita's status page: a 64 px symbolic icon, the title, a sentence or two, then the
    buttons right under them, so they are on screen at the smallest window size; the details sit at the bottom.
    extra: a widget under the buttons (the switch of the page that says CaramOS is up to date), where it does not
    push them off a small window. under_text: a widget between the text and the buttons, which the text speaks of
    (the command that lifts a hold). icon_name_ "": a spinner instead of the icon, while the window waits for
    something; None: neither."""

    scroll, body, _clamp = _scrolled_body(Gtk, Adw)
    status = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, vexpand=True)
    if icon_name_:
        icon = Gtk.Image(icon_name=icon_name_, pixel_size=STATUS_ICON_SIZE, margin_bottom=24)
        icon.add_css_class("dim-label")
    elif icon_name_ is not None:
        # A smaller spinner, closer to the title: the pages that wait have two sentences, and in the smallest window
        # their Close was cut off at the bottom while the spinner kept the icon's 64 px (24/12/2026).
        icon = Gtk.Spinner(spinning=True, width_request=SPINNER_SIZE, height_request=SPINNER_SIZE,
                           halign=Gtk.Align.CENTER, margin_bottom=12)
    if icon_name_ is not None:
        status.append(icon)
    # title-2, as libadwaita's status page when it is small: title-1 pushed Try again under a 360 px window.
    status.append(_label(Gtk, title, "title-2", center=True))
    sentence = _label(Gtk, text, "body", center=True) if isinstance(text, str) else text
    sentence.set_margin_top(12)
    status.append(sentence)
    if under_text is not None:
        under_text.set_margin_top(16)
        status.append(under_text)
    row = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, margin_top=24)
    for button in buttons:
        row.append(button)
    status.append(row)
    if extra is not None:
        extra.set_margin_top(24)
        status.append(extra)
    body.append(status)
    if detail:
        details, _view = _log_details(Gtk, detail, fill=False)
        body.append(details)
    return scroll


# Window and pages ------------------------------------------------------------------------------


def build_update_window():
    """Build the single top-level window used by every notifier state: (window, stack)."""

    Gtk, Adw, _glib = import_gtk()
    apply_theme(Gtk, Adw)
    stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=180)
    view = Adw.ToolbarView(content=stack)
    # A plain header bar; the title is the name of the app in the menu.
    view.add_top_bar(Adw.HeaderBar(title_widget=Adw.WindowTitle(title=_("Update Center"))))
    window = Adw.Window(content=view)
    window.set_title(_("Update Center"))
    window.set_icon_name(icon_name(Gtk))
    window.set_default_size(*_screen_dialog_size())
    # Small enough for any laptop screen; the page bodies scroll and the action bar stays visible.
    window.set_size_request(380, 360)
    return window, stack


def build_update_page(update_info: dict[str, Any], on_accept, on_close, auto_update: AutoUpdateSwitch | None = None):
    """Build the available-update page: what the update brings, the Automatic updates switch, Later and Update."""

    Gtk, Adw, _glib = import_gtk()
    headline, sentence = update_intro(update_info)
    changes = []
    if is_security_update(update_info):
        changes.append((_("Security update"), _("It fixes a security problem. Update soon."), ("warning",)))
    changes += [(title, description, ()) for title, description in change_rows(update_info)]
    extras = [_auto_update_list(Gtk, Adw, auto_update)] if auto_update is not None else []
    details = update_details(update_info)
    if details:
        extras.append(_details(Adw, details))
    sections, wide = _changes(Gtk, Adw, _("What's new"), changes, extras)
    children = [_intro(Gtk, headline, sentence)] + sections
    if _said_at_the_top(auto_update):
        children.insert(1, _waiting_block(Gtk, Adw, auto_update))
    later = _button(Gtk, _("Later"), on_close)
    buttons = [later, _button(Gtk, _("Update"), on_accept, suggested=True)]
    # The window would focus the first control in the page and scroll to it. Later takes the focus instead: the window
    # can open by itself at login, while someone types elsewhere.
    later.connect("map", lambda button: button.grab_focus())
    return _page(Gtk, Adw, children, buttons, hint=_("You can keep using the computer while it updates."), wide=wide)


def _screen_dialog_size(*, max_width: int = 640, max_height: int = 700) -> tuple[int, int]:
    """Default window size: comfortable on large screens, never larger than the monitor."""

    from gi.repository import Gdk

    width, height = 1024, 728
    display = Gdk.Display.get_default()
    monitors = display.get_monitors() if display is not None else None
    if monitors is not None and monitors.get_n_items():
        area = monitors.get_item(0).get_geometry()
        width, height = area.width, area.height - 48   # a panel
    return max(SMALLEST[0], min(max_width, width - 64)), max(SMALLEST[1], min(max_height, height - 64))


def build_progress_page(update_info: dict[str, Any] | None = None):
    """Build the progress page shown during the update: (page, progress bar, stage label, log view)."""

    Gtk, Adw, _glib = import_gtk()
    status = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    status.append(_label(Gtk, progress_title(update_info), "page-title"))
    stage_lbl = _label(Gtk, _("Getting ready…"))
    stage_lbl.set_margin_top(4)
    status.append(stage_lbl)
    progress = Gtk.ProgressBar(pulse_step=0.05, margin_top=16)
    status.append(progress)
    hint = _label(Gtk, _("Do not turn off the computer until it finishes."), "dim-label")
    hint.set_margin_top(8)
    status.append(hint)
    details, log_view = _log_details(Gtk, "", fill=True)
    # No paragraph here: the bar and the log take the width of the update pages on a large screen.
    page = _page(Gtk, Adw, [status, details], [], wide=[])
    return page, progress, stage_lbl, log_view


def build_result_page(outcome: str, detail: str, on_close, on_help=None, on_retry=None, *,
                      update_info: dict[str, Any] | None = None, reason: str = "", wait_detail: str = "",
                      on_enable_source=None, on_source_help=None, until_a_click: bool = False):
    """Build the status page shown after an update run (outcome: DONE, FAILED, CANCELLED, BUSY, APT_BUSY or PENDING).

    on_help: after a failure, ask VNLF for help with the log; after a wait whose words ask for it (needs_help).
    on_retry: run the update again, offered when no password was given or another update was running.
    reason, wait_detail: why a part waits (PENDING): its words, and under them what the person can do.
    on_enable_source, on_source_help: the button of ppa-disabled (AutoUpdateSwitch).
    until_a_click: as for result_texts.
    """

    Gtk, Adw, _glib = import_gtk()
    title, text = result_texts(outcome, update_info, can_ask_for_help=on_help is not None, reason=reason,
                               detail=wait_detail, until_a_click=until_a_click)
    # Close first, the action last, as Later and Update on the update page.
    buttons = [_button(Gtk, _("Close"), on_close, pill=True)]
    if on_help is not None:
        buttons.append(_button(Gtk, _("Ask for help"), on_help, pill=True))
    if on_retry is not None:
        buttons.append(_button(Gtk, _("Try again"), on_retry, suggested=True, pill=True))
    sentence = _label(Gtk, text, "body", center=True)
    under_text = None
    if outcome == PENDING:
        actions = _waiting_actions(Gtk, reason, wait_detail, on_enable_source=on_enable_source,
                                   on_source_help=on_source_help, sentence=sentence, centred=True)
        if actions:
            under_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            for action in actions:
                under_text.append(action)
            # Close takes the focus: the window would give it to the command, and GTK selects a focused label's text.
            buttons[0].connect("map", lambda button: button.grab_focus())
    return _status_page(Gtk, Adw, STATUS_ICONS.get(outcome, STATUS_ICONS[FAILED]), title, sentence, buttons,
                        detail="" if outcome == DONE else detail or "", under_text=under_text)


def build_checking_page(on_close):
    """Build the page shown while the Update Center checks for new versions."""

    Gtk, Adw, _glib = import_gtk()
    return _status_page(Gtk, Adw, "", _("Checking for updates…"), "\n".join((
        _("The Update Center is asking the CaramOS update server for new versions."),
        _("This usually takes a few seconds. When there is something new to install, it takes a few minutes."),
    )), [_button(Gtk, _("Close"), on_close, pill=True)])


def build_still_installing_page(on_close):
    """Build the page that takes the place of the one above once the check installs, or takes long; the check goes on."""

    Gtk, Adw, _glib = import_gtk()
    return _status_page(Gtk, Adw, "", _("Installing the new version…"), "\n".join((
        _("This can take a few minutes."),
        _("This page shows the result as soon as it is done. You can close the window; the installation continues."),
        _("Please leave the computer on."),
    )), [_button(Gtk, _("Close"), on_close, pill=True)])


def build_busy_page(on_close):
    """Build the page shown while another check or update is at work; the check of this window follows it by itself."""

    Gtk, Adw, _glib = import_gtk()
    return _status_page(Gtk, Adw, "", _("Another update is running"), "\n".join((
        _("CaramOS is already checking or updating, in another window or in the background."),
        _("This page shows the result as soon as it is done. You can close the window; the installation continues."),
    )), [_button(Gtk, _("Close"), on_close, pill=True)])


def build_check_failed_page(outcome: str, detail: str, on_close, on_help=None, on_retry=None, way_back=None):
    """Build the page shown when the check for new versions did not work (outcome: OFFLINE, APT_BUSY, CANCELLED or
    FAILED), with the check's output under Details.

    way_back: as in build_no_update_page. A computer whose network died with the new release never gets to that page."""

    Gtk, Adw, _glib = import_gtk()
    title, text = check_failed_texts(outcome, can_ask_for_help=on_help is not None)
    buttons = [_button(Gtk, _("Close"), on_close, pill=True)]
    if on_help is not None:
        buttons.append(_button(Gtk, _("Ask for help"), on_help, pill=True))
    if on_retry is not None:
        buttons.append(_button(Gtk, _("Try again"), on_retry, suggested=True, pill=True))
    icon = STATUS_ICONS[BUSY] if outcome == APT_BUSY else STATUS_ICONS[FAILED]
    return _status_page(Gtk, Adw, icon, title, text, buttons, detail=detail or "",
                        extra=_way_back_row(Gtk, Adw, *way_back) if way_back is not None else None)


def _way_back_row(Gtk, Adw, title: str, text: str, on_view):
    """The release from before (way_back.py): a row like the others, whose button opens a window of caramos-upgrade."""

    row = Adw.ActionRow(title=_escape(title), subtitle=_escape(text), title_lines=0, subtitle_lines=0)
    button = _button(Gtk, _("View"), on_view)
    button.set_valign(Gtk.Align.CENTER)
    button.update_property([Gtk.AccessibleProperty.DESCRIPTION], [title])
    row.add_suffix(button)
    row.set_activatable_widget(button)
    group = Adw.PreferencesGroup()
    group.add(row)
    return group


def _upgrade_row(Gtk, Adw, on_upgrade, lab: bool):
    """The invitation to CaramOS 2 (upgrade_offer.py): a row like the others, whose button leads to the upgrade."""

    title = _("CaramOS 2 is here")
    words = (_("Computers on CaramOS 2 and on 1.7 work together in the lab, so the students' computers can follow one by "
               "one, or stay on 1.7. Have a look first: nothing changes until you agree.") if lab else
             _("Updates until April 2031. Have a look first: nothing changes until you agree."))
    row = Adw.ActionRow(title=_escape(title), subtitle=_escape(words), subtitle_lines=0)
    button = _button(Gtk, _("View"), on_upgrade)
    button.set_valign(Gtk.Align.CENTER)
    button.update_property([Gtk.AccessibleProperty.DESCRIPTION], [title])
    row.add_suffix(button)
    row.set_activatable_widget(button)
    group = Adw.PreferencesGroup()
    group.add(row)
    return group


def build_no_update_page(status: dict[str, str] | None, on_close, auto_update: AutoUpdateSwitch | None = None,
                         held: str = "", way_back=None, on_upgrade=None, lab: bool = False, on_whats_new=None):
    """Build the page shown after a manual check finds no update, with the Automatic updates switch. held: the newer
    release that waits because caramos-ota is locked here; the page then says that, and how to unlock it. on_upgrade: this
    computer is invited to CaramOS 2 (lab: with its whole lab); None shows nothing of it.

    way_back: the title, the text and what the button does, on a computer that can still go back to the release before.
    on_whats_new: to the notes of the version that runs (build_whats_new_page); None when it has none."""

    Gtk, Adw, _glib = import_gtk()
    extra = _auto_update_list(Gtk, Adw, auto_update) if auto_update is not None else None
    rows = ([_way_back_row(Gtk, Adw, *way_back)] if way_back is not None else []) + \
        ([_upgrade_row(Gtk, Adw, on_upgrade, lab)] if on_upgrade is not None else [])
    if rows:
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        for row in rows:
            both.append(row)
        if extra is not None:
            both.append(extra)
        extra = both
    close = _button(Gtk, _("Close"), on_close, pill=True)
    if held:
        title, text = held_texts(held)
        command = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for action in _waiting_actions(Gtk, system_auto_update.HELD, ENGINE, centred=True):
            command.append(action)
        # Close takes the focus, not the command (build_result_page).
        close.connect("map", lambda button: button.grab_focus())
        # No icon: with it, the command pushes Close out of the smallest window.
        return _status_page(Gtk, Adw, None, title, text, [close], extra=extra, under_text=command)
    if on_whats_new is not None:
        # A quiet line under Close: beside it, the two are wider than the smallest window.
        notes = _button(Gtk, _("What's new in this version"), on_whats_new)
        notes.add_css_class("flat")
        notes.set_halign(Gtk.Align.CENTER)
        below = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        below.append(notes)
        if extra is not None:
            below.append(extra)
        extra = below
    return _status_page(Gtk, Adw, UP_TO_DATE_ICON, _("CaramOS is up to date"), no_update_text(status), [close],
                        extra=extra)


def build_whats_new_page(version: str, rows: list[tuple[str, str]], on_close=None, on_back=None):
    """Build the page with the notes of the version that runs (state.running_version_rows), as the update page has those of
    an update. on_back: to the page it was opened from; else on_close, where another program opened it."""

    Gtk, Adw, _glib = import_gtk()
    sections, wide = _changes(Gtk, Adw, _("What's new"), [(title, notes, ()) for title, notes in rows], [])
    children = [_intro(Gtk, "CaramOS %s" % version, _("This is the version you are using."))] + sections
    button = _button(Gtk, _("Back"), on_back) if on_back is not None else _button(Gtk, _("Close"), on_close)
    button.connect("map", lambda widget: widget.grab_focus())
    return _page(Gtk, Adw, children, [button], wide=wide)


def build_moved_page(on_close, on_help=None):
    """Build the only page of a computer that Linux Mint's own tool moved to Mint 27: nothing here updates it."""

    Gtk, Adw, _glib = import_gtk()
    buttons = [_button(Gtk, _("Close"), on_close, pill=True)]
    if on_help is not None:
        buttons.append(_button(Gtk, _("Ask for help"), on_help, pill=True))
    # No icon: with it, the sentences push the buttons out of the smallest window (as on the page of a hold).
    return _status_page(Gtk, Adw, None, *moved_texts(), buttons)


def build_upgrading_page(on_close, on_upgrade):
    """Build the only page while the computer is on its way to CaramOS 2; on_upgrade opens the upgrade's own window."""

    Gtk, Adw, _glib = import_gtk()
    return _status_page(Gtk, Adw, None, *upgrading_texts(), [   # no icon: as build_moved_page
        _button(Gtk, _("Close"), on_close, pill=True), _button(Gtk, _("Open the upgrade"), on_upgrade, suggested=True, pill=True)])


def build_getting_upgrade_page(on_close):
    """Build the page shown while the button of the invitation fetches caramos-upgrade."""

    Gtk, Adw, _glib = import_gtk()
    return _status_page(Gtk, Adw, "", _("Getting the upgrade ready…"),
                        _("The program that upgrades this computer is being downloaded. It then looks at the computer and "
                          "tells you what would change."), [_button(Gtk, _("Close"), on_close, pill=True)])


def build_upgrade_failed_page(outcome: str, detail: str, on_close, on_retry):
    """Build the page shown when caramos-upgrade could not be fetched or opened: nothing has changed."""

    Gtk, Adw, _glib = import_gtk()
    text = {CANCELLED: _("It needs an administrator's password. Nothing on this computer has changed."),
            BUSY: _("CaramOS is already checking or updating. Try again in a few minutes."),
            APT_BUSY: _("Another program is installing software. When it has finished, click Try again."),
            PENDING: _("The upgrade is not available for this computer right now. Nothing has changed."),
            }.get(outcome, _("Nothing on this computer has changed. Check the internet connection, then click Try again."))
    buttons = [_button(Gtk, _("Close"), on_close, pill=True)]
    if outcome != PENDING:    # another try would only ask for the password again
        buttons.append(_button(Gtk, _("Try again"), on_retry, suggested=True, pill=True))
    return _status_page(Gtk, Adw, STATUS_ICONS.get(outcome, STATUS_ICONS[FAILED]), _("Could not open the upgrade to CaramOS 2"),
                        text, buttons, detail=detail)


def build_auto_updated_page(result: dict[str, Any], on_close, auto_update: AutoUpdateSwitch | None = None,
                            on_restart=None):
    """Build the page of what an automatic update installed ("See what's new" in its notification): the version, the
    changes, the switch, and in the action bar whether a restart or the next login finishes it.

    on_restart: restart the computer (app.restart_computer). When the update needs a restart, the bar then has Later
    and Restart, as Driver Check's after a driver; up to 1.5.4.7 it said "Restart to finish." over a lone Close.
    """

    Gtk, Adw, _glib = import_gtk()
    update_info = result.get("update") or {}
    restart = bool(result.get("restart")) and on_restart is not None
    headline, sentence, hint = auto_updated_texts(result, can_restart=restart)
    changes = [(title, description, ()) for title, description in change_rows(update_info)]
    extras = [_auto_update_list(Gtk, Adw, auto_update)] if auto_update is not None else []
    sections, wide = _changes(Gtk, Adw, _("What's new"), changes, extras)
    children = [_intro(Gtk, headline, sentence)] + sections
    if restart:
        # Later takes the focus, so that Enter never restarts the computer by surprise.
        close = _button(Gtk, _("Later"), on_close)
        buttons = [close, _button(Gtk, _("Restart"), on_restart, suggested=True)]
    else:
        close = _button(Gtk, _("Close"), on_close)
        buttons = [close]
    close.connect("map", lambda button: button.grab_focus())
    return _page(Gtk, Adw, children, buttons, hint=hint, wide=wide)


def build_source_off_page(on_close, on_enable_source, on_source_help=None):
    """Build the page of a check that could find nothing because the CaramOS update source is off, with the button that
    turns it on (AutoUpdateSwitch has the same two calls)."""

    Gtk, Adw, _glib = import_gtk()
    sentence = _label(Gtk, waiting_text(system_auto_update.PPA_DISABLED), "body", center=True)
    action, = _waiting_actions(Gtk, system_auto_update.PPA_DISABLED, "", on_enable_source=on_enable_source,
                               on_source_help=on_source_help, sentence=sentence, centred=True)
    return _status_page(Gtk, Adw, STATUS_ICONS[FAILED], _("Could not check for updates"), sentence,
                        [_button(Gtk, _("Close"), on_close, pill=True)], under_text=action)
