"""The back button beside the login screen's list of desktop sessions shows on CaramOS's light wallpaper (ticket
H-1269: "phần chọn môi trường ... mò mãi mới thấy nút back ẩn").

The session icon in the login box opens slick-greeter's list of desktop sessions (Cinnamon, Software Rendering,
Wayland). The only way back with the mouse is a button left of the list: a thin white arrow with no background of its
own, nearly invisible on the pale wallpaper (Escape and the Left key also go back; a click outside the list does
nothing). The button now has a dark square like the list's own box, so its arrow reads, and a darker one under the
pointer.

slick-greeter 2.2.6 (Mint 22.3) puts the button alone in a GtkAlignment, a "widget" node without the "lightdm" class.
Its other buttons with that class have other parents: the session icon (.option-button) and the "Log In" buttons sit
in the login box's grid, the list's rows are .toggle-button, and the shutdown dialog's buttons sit in a box or in the
dialog itself, which has the class. A later slick-greeter that changes this only loses the square.

The whole greeter CSS is written again through 20261210190000's install(), with the rules of 20261213200100 kept: a
gtk.css someone else wrote, or a link, stays. The next login screen shows it, also the one of a locked Xfce session.
"""

from __future__ import annotations

import importlib

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Make the login screen's back button visible beside the list of desktop sessions"

names = importlib.import_module("caramos_ota_update.migrations.20261210190000_login_names_readable.migration")
names_list = importlib.import_module("caramos_ota_update.migrations.20261213200100_login_list_readable.migration")

BACK_BUTTON = """/* The back button beside the list of desktop sessions: a dark square like the list's box, so its white arrow shows
   on the light wallpaper (migration 20261215100100_login_back_button_visible). */
widget:not(.lightdm) > button.lightdm:not(.option-button):not(.toggle-button) {
  background-image: none;
  background-color: rgba(0, 0, 0, 0.4);
  border-radius: 8px;
}
widget:not(.lightdm) > button.lightdm:not(.option-button):not(.toggle-button):hover {
  background-color: rgba(0, 0, 0, 0.6);
}
"""
CSS = names_list.CSS + BACK_BUTTON


def run(context: MigrationContext) -> None:
    names.install(context, CSS)
