"""Programs that show OpenGL content keep GTK's own renderer where the session draws GTK 4 with cairo.

/etc/X11/Xsession.d/90caramos-gtk4-renderer sets GSK_RENDERER=cairo for the whole session on a computer without a
graphics card driver. A GTK 4 program that shows OpenGL content (a video player drawing with mpv into a GtkGLArea, a
GStreamer OpenGL sink) still works with cairo, but each frame goes from OpenGL back to memory first: a GtkGLArea redrawn
at every frame showed 8.4 frames a second with cairo and 11.6 with GTK's OpenGL renderer on the 4 GB VM (2026-12-13).

Of the programs CaramOS installs one shows OpenGL content with GTK 4: Celluloid on Linux Mint 27. It stays with cairo
(caramos-settings-common starts it with the option that this needs); on Linux Mint 22 Celluloid is a GTK 3 program, as
Hypnotix is. The ones below come from Flathub (the App Center's Flathub search): a system
override of Flatpak takes GSK_RENDERER away from them, so GTK picks its renderer as on any other computer. Flatpak reads
it at each start, also for programs installed later. An override the administrator made for GSK_RENDERER stays.
Run as root by caramos-ota's postinst: `python3 -IB -m caramos_ota.opengl_apps`.
"""

from __future__ import annotations

import configparser
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

VARIABLE = "GSK_RENDERER"
# Flathub's GTK 4 video players and camera/video tools that draw OpenGL content.
FLATPAK_IDS = (
    "io.github.celluloid_player.Celluloid",   # mpv in a GtkGLArea
    "com.github.rafostar.Clapper",            # GStreamer, OpenGL sink
    "org.gnome.Showtime",                     # GNOME's video player (GStreamer, gtk4paintablesink)
    "org.gnome.Totem",                        # its name up to GNOME 47
    "org.gnome.Snapshot",                     # GNOME's camera
    "org.gnome.gitlab.YaLTeR.VideoTrimmer",
)
OVERRIDES = Path("/var/lib/flatpak/overrides")


def has_own_setting(path: Path) -> bool:
    """True when the override file of a program already says something about GSK_RENDERER (set or taken away)."""

    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    parser.optionxform = str   # keys keep their case
    try:
        parser.read_string(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    except (OSError, UnicodeDecodeError, configparser.Error):
        return True   # not ours to rewrite
    if parser.has_option("Environment", VARIABLE):
        return True
    unset = parser.get("Context", "unset-environment", fallback="")
    return VARIABLE in [name.strip() for name in unset.split(";")]


def command(app_id: str) -> list[str]:
    return ["flatpak", "override", "--system", f"--unset-env={VARIABLE}", app_id]


def apply(overrides: Path = OVERRIDES, which: Callable[[str], str | None] = shutil.which,
          run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[str]:
    """Writes the overrides that are missing; the programs it wrote them for."""

    if which("flatpak") is None:
        return []
    done = []
    for app_id in FLATPAK_IDS:
        if has_own_setting(overrides / app_id):
            continue
        try:
            result = run(command(app_id), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.PIPE, text=True, timeout=30, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"caramos-ota: flatpak override {app_id}: {exc}", file=sys.stderr)
            continue
        if result.returncode == 0:
            done.append(app_id)
        else:
            print(f"caramos-ota: flatpak override {app_id}: {result.stderr.strip()}", file=sys.stderr)
    return done


def main() -> int:
    apply()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
