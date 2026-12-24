"""The programs CaramOS's GTK 4 windows start get the session's GSK_RENDERER, not the window's own.

gtk_renderer.apply() sets GSK_RENDERER=cairo for Driver Check, Feedback & Help, Phòng máy, the Update Center and the
other windows, and a program a window starts inherits its environment: a browser from a link, Nemo from "Open the
folder", Veyon from Phòng máy, the Update Manager, or a GTK 4 video player opened from a folder, which would then
copy every OpenGL frame back to memory. GTK reads GSK_RENDERER once, when it realizes the program's first window, and
every later window of the program keeps that renderer (checked with GTK 4.14.5 on 2026-12-13: a window made after the
variable changed still drew with cairo). So the variable goes back to the session's value as soon as the first
window shows:

    session_env.remember()      # before gtk_renderer.apply()
    gtk_renderer.apply()
    with gl_off.while_gtk_opens():   # its switches are back as they were when this ends,
        from gi.repository import Gtk   # and GSK_RENDERER when the first widget is mapped

The App Center does the same in caramos_app_center/session_env.py, with the launch contexts of its Open buttons.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, MutableMapping

NAME = "GSK_RENDERER"
_UNSET = object()
_session: object = _UNSET


def remember(environ: Mapping[str, str] | None = None) -> None:
    """Keep the session's GSK_RENDERER (or that it had none); call it before gtk_renderer.apply(). Later calls change
    nothing."""

    global _session
    if _session is _UNSET:
        _session = (os.environ if environ is None else environ).get(NAME)


def forget() -> None:
    """For tests."""

    global _session
    _session = _UNSET


def changed(environ: Mapping[str, str] | None = None) -> bool:
    """True when this program's GSK_RENDERER is not the session's."""

    environ = os.environ if environ is None else environ
    return _session is not _UNSET and environ.get(NAME) != _session


def give_back(environ: MutableMapping[str, str] | None = None) -> bool:
    """Put the session's GSK_RENDERER back; True when it changed something."""

    environ = os.environ if environ is None else environ
    if not changed(environ):
        return False
    if _session is None:
        environ.pop(NAME, None)
    else:
        environ[NAME] = str(_session)
    return True


def give_back_when_shown() -> None:
    """After the import of Gtk: give the session's value back when the first widget is mapped (its window is realized
    then, and GTK has read GSK_RENDERER)."""

    if not changed():
        return
    from gi.repository import GObject, Gtk

    GObject.type_class_ref(Gtk.Widget)   # the "map" signal is known once the class is

    def shown(*_args) -> bool:
        give_back()
        return False   # once

    GObject.add_emission_hook(Gtk.Widget, "map", shown)
