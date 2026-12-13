"""Where CaramOS's GTK 4 programs draw with cairo (gtk_renderer.py, or the session's GSK_RENDERER), GTK loads no OpenGL.

GTK 4.14 sets up OpenGL when it opens the display, even when cairo draws: on X11 it asks EGL for the window's visual,
and EGL loads Mesa's driver and LLVM with it (libgallium, libLLVM, and llvmpipe's threads). Nothing of that draws with
cairo. GDK_DEBUG=gl-disable makes GTK skip it, as the App Center does (caramos_app_center/gl_off.py). Measured on the
4 GB VM (2026-12-13, PSS of the first window): Driver Check 100 MB before, 64 MB after; Feedback & Help 92 and 55;
Phòng máy 82 and 45; the Update Center 69 and 37; 7 threads instead of 12.

Only while GTK opens the display (the import of Gtk): GTK reads GDK_DEBUG then. The programs these windows start
afterwards (a browser, Driver Manager, the Update Manager) get the environment as it was.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager

from caramos_ota import session_env

FLAG = "gl-disable"


@contextmanager
def while_gtk_opens(environ: MutableMapping[str, str] | None = None) -> Iterator[None]:
    """Around the import of Gtk: no OpenGL when GSK_RENDERER is cairo; the user's own GDK_DEBUG flags stay, and
    GDK_DEBUG is as it was afterwards. GSK_RENDERER goes back to the session's value when the first window shows
    (session_env.py), for the programs the window starts."""

    own = environ is None
    environ = os.environ if environ is None else environ
    if environ.get("GSK_RENDERER") != "cairo":
        yield
    else:
        old = environ.get("GDK_DEBUG")
        flags = [flag for flag in (old or "").split(",") if flag.strip()]
        environ["GDK_DEBUG"] = ",".join([*flags, FLAG]) if FLAG not in flags else old
        try:
            yield
        finally:
            if old is None:
                environ.pop("GDK_DEBUG", None)
            else:
                environ["GDK_DEBUG"] = old
    if own:
        session_env.give_back_when_shown()
