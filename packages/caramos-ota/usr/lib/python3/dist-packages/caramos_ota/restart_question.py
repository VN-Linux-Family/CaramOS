"""The one question before a restart on Xfce, when a program has unsaved work (session_restart.py): python3 -m caramos_ota.restart_question

xfce4-session-logout --reboot asks nothing and ends the programs. The question and its words are those of the Control Center.
"""

from __future__ import annotations

import subprocess
import sys

from caramos_ota.i18n import _

RESTART = ("xfce4-session-logout", "--reboot")


def ask() -> bool:
    """Whether the person wants to restart all the same. Cancel, Esc and closing the window say no."""

    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.WARNING, text=_("Restart the computer?"),
                               secondary_text=_("An app is busy or has unsaved work. What is not saved will be lost."))
    dialog.set_title(_("Restart"))
    dialog.set_icon_name("system-reboot")
    dialog.set_position(Gtk.WindowPosition.CENTER)
    dialog.set_keep_above(True)
    dialog.set_skip_taskbar_hint(False)
    dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
    dialog.add_button(_("Restart"), Gtk.ResponseType.OK).get_style_context().add_class("destructive-action")
    dialog.set_default_response(Gtk.ResponseType.CANCEL)
    dialog.show_all()
    dialog.present()
    answer = dialog.run()
    dialog.destroy()
    return answer == Gtk.ResponseType.OK


def main() -> int:
    return subprocess.run(RESTART, check=False).returncode if ask() else 0


if __name__ == "__main__":
    sys.exit(main())
