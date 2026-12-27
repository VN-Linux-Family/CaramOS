"""Why an update waits, in the words of the command line: one sentence for each reason a command can meet.

The Update Center has its own (caramos_ota_notifier.ui.waiting_text): it shows a button for what to do, a terminal shows
the command. The engine loads this only when it has such a sentence to say (cli.why_it_waits)."""

from __future__ import annotations

from . import auto_update
from .diskspace import megabytes_to_free
from .i18n import _, ngettext


def _held(detail: str) -> str:
    from .release_packages import valid_name

    names = detail.split(" ")
    if not all(valid_name(name) for name in names):
        return _("Some software is held at its old version (apt-mark hold), so this update cannot install.")
    why = ngettext("%s is locked to its current version on this computer, which keeps the update from installing.",
                   "%s are locked to their current versions on this computer, which keeps the update from installing.",
                   len(names)) % ", ".join(names)
    return " ".join((why, _("To unlock: %s.") % f"sudo apt-mark unhold {' '.join(names)}"))


def _disk(detail: str) -> str:
    """detail: "<mount> <MiB still needed>" or "/boot read-only"."""

    if detail == "/boot read-only":
        return _("The boot partition (/boot) is read-only, so this update cannot be installed.")
    mount, _space, needed = detail.partition(" ")
    if mount == "/boot":
        return _("The boot partition (/boot) is too full for this update.")
    if not (needed.isascii() and needed.isdigit()):
        return _("The drive is too full for this update.")
    return _("This update needs about %s MB more free space. Try emptying the Trash and your Downloads folder; the "
             "update then installs automatically after the next check.") % megabytes_to_free(int(needed))


def _half_installed(detail: str) -> str:
    """detail: the day since when, then the half-installed packages (handover_download.others_half_installed);
    without one, only apt's check is not content."""

    if not detail.partition(" ")[2]:
        return " ".join((_("The software installer of this computer reports an error, so this update cannot install yet. "
                           "The next check tries again."), _("To see the error: %s.") % "sudo apt-get check"))
    return " ".join((_("Another program on this computer is only partly installed, so this update cannot install yet. The "
                       "background system update usually finishes it, and the next check tries again."),
                     _("To finish it now: %s.") % "sudo apt --fix-broken install"))


def sentence(reason: str, detail: str = "") -> str:
    """The sentence of this reason (auto_update.REASONS), "" for one that no command ends with."""

    if reason == auto_update.HELD:
        return _held(detail)
    if reason == auto_update.DISK:
        return _disk(detail)
    return {
        auto_update.ROLLOUT: _("This version is being sent out to computers in stages. Yours will update "
                               "automatically when its turn comes."),
        auto_update.ROLLOUT_UNREACHABLE: _("Your computer could not reach the CaramOS site to find out whether its "
                                           "turn has come. It will ask again tomorrow."),
        auto_update.NOT_PUBLISHED: _("This version is not ready to download yet. Your computer will try again "
                                     "tomorrow."),
        auto_update.NOT_DOWNLOADED: _("This version is not fully downloaded yet. The next check will continue the "
                                      "download."),
        auto_update.PPA_DISABLED: _("The CaramOS update source is turned off on this computer, so new versions cannot "
                                    "arrive."),
        auto_update.BOOT_FAT: _("The boot partition (/boot) of this computer is formatted as FAT, so this update cannot "
                                "be installed."),
        auto_update.HALF_INSTALLED: _half_installed(detail),
        auto_update.APT_BUSY: _("Another program is installing software. This update will continue at the next check."),
        auto_update.IN_USE: _("This update changes the desktop, so it installs automatically the next time the "
                              "computer starts, before the login screen."),
        auto_update.LIVE: _("The computer is running from a USB stick, so it does not update automatically."),
        auto_update.OVERLAY: _("The system drive is frozen, so the computer does not update automatically."),
    }.get(reason, "")


def until_a_click(reason: str) -> tuple[str, ...]:
    """With automatic updates off, an Update that installed nothing because the rollout gate held the release: what
    happened, then what comes next, a sentence each (the Update Center puts them on two lines, a terminal on one). ()
    for another reason. Nothing installs it by itself here: the login offers it again once the gate lets it through
    (auto_update.record_turn)."""

    if reason == auto_update.ROLLOUT:
        return (_("CaramOS is not sending this version to your computer right now, so nothing was installed."),
                _("The Update Center will let you know when it is available again, and you can click Update then."))
    if reason == auto_update.ROLLOUT_UNREACHABLE:
        return (_("Your computer could not reach the CaramOS site to ask whether this version is ready for it, so "
                  "nothing was installed."),
                _("It asks again every day, and the Update Center will let you know when the version is ready, so "
                  "you can click Update then."))
    return ()
