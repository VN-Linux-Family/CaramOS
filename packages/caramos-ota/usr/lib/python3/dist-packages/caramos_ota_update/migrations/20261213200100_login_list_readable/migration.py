"""Every account's name on the login screen reads on CaramOS's light wallpaper, not only the selected one.

slick-greeter draws the names in white. The selected account sits in a dark box; the others stand on the wallpaper
itself, and slick-greeter fades each of them by its distance from the selected one (alpha 0.8, 0.6, 0.4, 0.2 for
the 1st to 4th row away, GreeterList.move_entry; a cairo paint_with_alpha that no setting or CSS changes). White at
0.8 on the pale lotus wallpaper was already hard to read, and the 2 px dark shadow of migration
20261210190000_login_names_readable fades with the name. The names not selected are now dark text, the colour of
text on a light window, with a thin light edge where they cross the drawing's strokes: on the light paper a faded
dark name stays readable. The selected name stays white on its dark box.

slick-greeter sets each name's colour with a CSS provider at APPLICATION priority; the greeter account's GTK user
CSS (/var/lib/lightdm/.config/gtk-3.0/gtk.css, USER priority) comes above it. The rows not selected are the
"small" widgets of each PromptBox: an event box inside the box's fixed (.lightdm > widget > widget > grid > grid >
label); the selected row's grid sits in the fixed itself (.lightdm > widget > grid > grid > label), so the rule
misses it. Written through 20261210190000's install(): a gtk.css someone else wrote, or a link, stays as it is. The
next login screen shows it, also the one of a locked Xfce session.
"""

from __future__ import annotations

import importlib

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Make every name in the login screen's list readable"

names = importlib.import_module("caramos_ota_update.migrations.20261210190000_login_names_readable.migration")

CSS = names.MARK + """ read on the light wallpaper (migrations 20261210190000_login_names_readable and
   20261213200100_login_list_readable). */
.lightdm label {
  text-shadow: 0 1px 2px black, 0 0 2px black, 0 0 1px black;
}
/* The accounts not selected, which stand on the wallpaper: dark text. The selected one stays white on its box. */
.lightdm > widget > widget > grid > grid > label {
  color: rgba(0, 0, 0, 0.8);
  text-shadow: 0 0 2px rgba(255, 255, 255, 0.8), 0 0 1px rgba(255, 255, 255, 0.8);
}
"""


def run(context: MigrationContext) -> None:
    names.install(context, CSS)
