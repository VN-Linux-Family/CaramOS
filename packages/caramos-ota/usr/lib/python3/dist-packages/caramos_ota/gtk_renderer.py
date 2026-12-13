"""How CaramOS's own GTK 4 programs draw: Driver Check, Feedback & Help, Phòng máy, the Update Center, Chuyển từ
Windows, the Unicode converter, CaramOS Doanh nghiệp and Ký số (the App Center, in its own package, has the same rule
in caramos_app_center/renderer.py).

GTK 4 draws with OpenGL. Without a graphics card whose driver does OpenGL, the CPU runs OpenGL itself (llvmpipe), and
that is the heavy part of these programs, not Python. Measured on the 2 GB Xfce VM (2026-11-20): the App Center took
178-202 MB and 18-19 s of CPU to scroll 80 steps with OpenGL, and 105-118 MB and 13 s with cairo, GTK's own software
renderer; an empty libadwaita window took 152-213 MB with OpenGL and 73 MB with cairo, in C as in Python.

With a real graphics card OpenGL costs memory too: Mesa's driver and LLVM in every window, and their threads. Measured
on an Intel UHD (Alder Lake, i915/iris) on 2026-12-13, each program's first window, PSS with GTK's own choice (ngl) and
with cairo and no OpenGL at all (gl_off.py): Driver Check 99 and 39 MB, Feedback & Help 100 and 46, Phòng máy 92 and
38, the Update Center 102 and 48, Chuyển từ Windows 90 and 35, CaramOS Doanh nghiệp 99 and 45, Ký số 116 and 61; 8
threads instead of 14. But OpenGL on that card scrolls smoother at Full HD: the Update Center's "What's new" 85 frames
a second with ngl (4.7 ms of work a frame), 48 with cairo (13.6 ms). So cairo where memory counts, GTK's own choice
where it does not: cairo when no graphics card has an Intel, AMD or NVIDIA driver, or when the machine has 8 GB of
memory or less; GTK's own choice otherwise. An "8 GB" machine reports a little under 8 GiB (the firmware and the
graphics card keep a part), so the line is 8.5 GiB: every 8 GB machine is under it, a 12 GB one above. A GSK_RENDERER
the user set stays. Only these programs: Celluloid and other programs that show OpenGL content need GTK's OpenGL
renderer, and the programs these windows start get the session's GSK_RENDERER back (session_env.py). The session
itself keeps GTK's own choice where there is a graphics card (/etc/X11/Xsession.d/90caramos-gtk4-renderer, which uses
GPU_DRIVERS).

opengl_costly() is the rule for WebKit in the App Center's web windows (no graphics card driver, or 4 GiB of memory or
less); cinnamon_effects.py uses gpu_drivers().
"""

from __future__ import annotations

import os
from collections.abc import Mapping, MutableMapping
from pathlib import Path

# The kernel drivers of graphics cards that do OpenGL in hardware (the PCI driver of an NVIDIA card is "nvidia").
GPU_DRIVERS = frozenset({"i915", "xe", "amdgpu", "radeon", "nouveau", "nvidia"})
# MemTotal of an "8 GB" machine is a little under 8 GiB: 8.5 GiB keeps every 8 GB machine in, a 12 GB one out.
CAIRO_MEMORY_KIB = 8 * 1024 * 1024 + 512 * 1024
LOW_MEMORY_KIB = 4 * 1024 * 1024
DRM = Path("/sys/class/drm")
MEMINFO = Path("/proc/meminfo")


def gpu_drivers(drm: Path = DRM) -> set[str]:
    """The drivers of the graphics cards (card0, card1…; card0-HDMI-A-1 and the like are their outputs)."""

    drivers = set()
    for card in drm.glob("card*"):
        if not card.name[4:].isdigit():
            continue
        try:
            drivers.add((card / "device" / "driver").resolve(strict=True).name)
        except OSError:
            continue
    return drivers


def memory_kib(meminfo: Path = MEMINFO) -> int | None:
    try:
        for line in meminfo.read_text(encoding="ascii").splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def renderer(environ: Mapping[str, str], drivers: set[str], memory: int | None) -> str | None:
    """"cairo", or None for GTK's own choice."""

    if environ.get("GSK_RENDERER"):
        return None
    if not drivers & GPU_DRIVERS:
        return "cairo"
    if memory is not None and memory <= CAIRO_MEMORY_KIB:
        return "cairo"
    return None


def opengl_costly(drivers: set[str], memory: int | None) -> bool:
    """True when no graphics card has an Intel, AMD or NVIDIA driver (the CPU would run OpenGL), or when the machine
    has 4 GiB of memory or less."""

    if not drivers & GPU_DRIVERS:
        return True
    return memory is not None and memory <= LOW_MEMORY_KIB


def apply(environ: MutableMapping[str, str] | None = None) -> str | None:
    """Sets GSK_RENDERER for this program; call it before GTK opens its first window."""

    environ = os.environ if environ is None else environ
    choice = renderer(environ, gpu_drivers(), memory_kib())
    if choice:
        environ["GSK_RENDERER"] = choice
    return choice
