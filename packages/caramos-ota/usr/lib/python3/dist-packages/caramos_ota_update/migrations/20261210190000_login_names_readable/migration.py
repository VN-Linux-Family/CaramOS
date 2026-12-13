"""The names on the login screen read on CaramOS's light wallpaper.

slick-greeter draws every account's name in white. The selected one sits in a dark box, but the other accounts' names
(a lab's teacher and students, a family) stand on the wallpaper itself, and on CaramOS's pale default they almost
vanished. This puts a dark shadow under the greeter's text, as under the names of the desktop icons, in the GTK user
CSS of the greeter's account (lightdm): /var/lib/lightdm/.config/gtk-3.0/gtk.css. GTK loads that file above any
theme, so the shadow stays whichever theme the login screen uses. slick-greeter tags its own widgets "lightdm".

The shadow keeps within 2 px: slick-greeter draws each name into a surface the size of its label, which cuts a wider
shadow off in a visible box. The next login screen shows it, also the one of a locked Xfce session. A gtk.css
someone else wrote stays as it is.
"""

from __future__ import annotations

import os
import pwd
import tempfile
from pathlib import Path

from caramos_ota_update.context import MigrationContext

DESCRIPTION = "Make the names on the login screen readable"
GREETER_USER = "lightdm"
MARK = "/* CaramOS: the names on the login screen"
CSS = MARK + """ read on the light wallpaper (migration 20261210190000_login_names_readable). */
.lightdm label {
  text-shadow: 0 1px 2px black, 0 0 2px black, 0 0 1px black;
}
"""


def _folder(path: Path, uid: int, gid: int, context: MigrationContext) -> bool:
    """path as a real folder of the greeter's account (made when missing); never through a link."""

    if path.is_symlink():
        context.log(f"skip: {path} is a link")
        return False
    if not path.exists():
        context.log(f"make {path}")
        if not context.dry_run:
            path.mkdir(mode=0o700)
            if os.geteuid() == 0:
                os.chown(path, uid, gid)
        return True
    return path.is_dir()


def run(context: MigrationContext) -> None:
    install(context, CSS)


def install(context: MigrationContext, css: str) -> None:
    """Write css as the greeter account's GTK user CSS, unless that file is a link or someone else's (no MARK).
    Migration 20261213200100_login_list_readable writes a newer CSS through this too."""

    try:
        info = pwd.getpwnam(GREETER_USER)
    except KeyError:
        context.log(f"no {GREETER_USER} account: nothing to do")
        return
    home = Path(info.pw_dir)
    if home.is_symlink() or not home.is_dir():
        context.log(f"no usable home for {GREETER_USER} at {home}")
        return
    folder = home / ".config" / "gtk-3.0"
    target = folder / "gtk.css"
    if target.is_symlink():
        context.log(f"keep {target}: a link")
        return
    if target.exists():
        current = target.read_text(encoding="utf-8", errors="replace")
        if current == css:
            context.log(f"{target} is already there")
            return
        if MARK not in current:
            context.log(f"keep {target}: written by someone else")
            return
    for path in (home / ".config", folder):
        if not _folder(path, info.pw_uid, info.pw_gid, context):
            return
    context.log(f"write {target}")
    if context.dry_run:
        return
    # A new file renamed over the name: nothing in the account's folder can redirect this root write.
    fd, staging = tempfile.mkstemp(prefix=".gtk.css.", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(css)
            os.fchmod(handle.fileno(), 0o644)
            if os.geteuid() == 0:
                os.fchown(handle.fileno(), info.pw_uid, info.pw_gid)
        os.replace(staging, target)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise
