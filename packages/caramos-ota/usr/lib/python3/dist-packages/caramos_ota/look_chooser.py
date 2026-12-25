"""CaramOS Looks' "Bạn quen dùng máy nào?" at a new account's first login, seen from the other first-login windows.

caramos-customize --first-run starts 2 s after login (etc/xdg/autostart/caramos-customize-first-run.desktop) when
the account has the mark ~/.config/caramos/look/first-run (from /etc/skel). While it is open, its process id is in
$XDG_RUNTIME_DIR/caramos-look-first-run. Closing it, or finding nothing to ask, takes the mark away. Driver Check's
first check waits for it, and so does the App Center's picker (its own copy of this, in caramos_app_center.firstrun):
one window at a time. Both editions ask (Cinnamon and Xfce); other desktops never see the chooser.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

OPEN_FILE = "caramos-look-first-run"
MARK = Path(".config/caramos/look/first-run")
WAIT = 15 * 60  # seconds, at most, for the chooser to close
DESKTOPS = ("X-Cinnamon", "XFCE")  # where the chooser opens: OnlyShowIn of its autostart entry
# A computer that is being converted from Linux Mint (the journal of caramos-convert), or was and has not been restarted.
CONVERTING = (Path("var/lib/caramos/converting"), Path("run/caramos-convert/converted"))
START_WAIT = 20  # seconds, at most, for a chooser that has its mark but is not up yet (a slow first login)


def is_open(runtime_dir: Path | None = None, proc: Path = Path("/proc")) -> bool:
    """Whether the chooser is open: its file names a running caramos-customize."""
    runtime = runtime_dir or Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    try:
        pid = int((runtime / OPEN_FILE).read_text(encoding="utf-8").strip())
        return b"customize" in (proc / str(pid) / "cmdline").read_bytes()
    except (OSError, ValueError):
        return False


def before_conversion(root: Path = Path("/")) -> bool:
    """Whether this session is still the person's Linux Mint: nothing of a first login shows before the restart."""
    return any((root / path).exists() for path in CONVERTING)


def wait(
    *,
    home: Path | None = None,
    runtime_dir: Path | None = None,
    proc: Path = Path("/proc"),
    desktop: str | None = None,
    sleep=time.sleep,
    clock=time.monotonic,
    need_mark: bool = True,
) -> None:
    """Return when the chooser is not open (on a desktop it opens on), at most WAIT seconds from now.

    need_mark=False (Driver Check's first check): wait START_WAIT for a chooser that is not up yet even without the
    Looks mark. CaramOS's welcome (caramos_ota.welcome, same pid file) also comes on a lab computer whose accounts have
    no mark, when only Driver Check's step is due."""
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "") if desktop is None else desktop
    if not set(DESKTOPS) & set(desktop.split(":")):
        return
    mark = (Path.home() if home is None else home) / MARK
    start = clock()
    while clock() - start < WAIT:
        if is_open(runtime_dir, proc):
            sleep(1)
        elif (mark.exists() or not need_mark) and clock() - start < START_WAIT:
            sleep(1)
        else:
            return
