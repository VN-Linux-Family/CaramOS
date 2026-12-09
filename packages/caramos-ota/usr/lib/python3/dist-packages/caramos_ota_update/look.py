"""Tùy biến: whether a person chose a look other than CaramOS's own (Super Customize design, 7.13).

Tùy biến (/usr/share/caramos-ota/customize, `caramos-customize`) lays out the panel, the theme and the icons of a
look the person picks: macOS, Windows, Unity. An update must not change that under them. So a migration that
changes one person's panel layout, theme or icons skips the people for whom user_has_custom_look() is true, both in
its run() and in the steps it leaves for their next login (unless_custom_look). See MIGRATIONS.md.

The look in use is ~/.config/caramos/look/active.json, which the look engine writes. CaramOS's own look, chosen
again in Tùy biến, is written with "restore": true; a person who never opened Tùy biến has no file.
"""

from __future__ import annotations

import functools
import json
import os
import stat
from pathlib import Path

from caramos_ota_update.desktop import CINNAMON

ACTIVE = Path(".config/caramos/look/active.json")
MAX_SIZE = 1 << 20  # active.json is a few kB; anything bigger is not one


def user_has_custom_look(home: Path) -> bool:
    """Whether the person with this home uses a look of Tùy biến other than CaramOS's own."""

    try:
        # Root reads it in a migration: never through a link the person made, and never more than a look's size.
        fd = os.open(home / ACTIVE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        with os.fdopen(fd, "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                return False
            data = file.read(MAX_SIZE + 1)
    except OSError:
        return False
    if len(data) > MAX_SIZE:
        return False
    try:
        look = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return False
    return isinstance(look, dict) and isinstance(look.get("modules"), dict) and look.get("restore") is not True


def keeps_custom_look(context, username: str, home: Path) -> bool:
    """For a migration's loop over people: True (and logged) when this person's look stays as Tùy biến made it."""

    if not user_has_custom_look(home):
        return False
    context.log(f"kept the look {username} chose in Tùy biến")
    return True


def unless_custom_look(step):
    """A step for the next login (LOGIN_ACTIONS) that leaves people with their own look alone in Cinnamon, the
    desktop Tùy biến lays out; an Xfce login runs it as before. A step left out is still done: it does not come back
    if they later choose CaramOS's own look again, which puts back the panel they had."""

    @functools.wraps(step)
    def guarded(session):
        if session.desktop == CINNAMON and keeps_custom_look(session, session.username, session.home):
            return None
        return step(session)

    return guarded
