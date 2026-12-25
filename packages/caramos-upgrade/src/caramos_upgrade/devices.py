"""The cards that give a computer its picture and its network, and whether the new kernel has a driver for each of them.

DKMS knows only of what it builds itself (dkms.py). A card can lose its driver in other ways: NVIDIA's ready-made modules did
not come for the new kernel, or are of another version than the libraries beside them, a driver was put into the kernel's
folders by its maker's own installer, or the new kernel has dropped one. So here the question is asked from the other side:
each card that works today, by the name under which the kernel looks for its driver (modalias)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

NETWORK, PICTURE = "network", "picture"
# Modules that only carry the bus of a card, and drive nothing by themselves.
CARRIERS = {"bcma", "ssb", "mac80211", "cfg80211"}
# The class of a graphics card on the PCI bus begins so.
DISPLAY = "0x03"
FORBIDDEN = re.compile(r"^\s*blacklist\s+(\S+)", re.MULTILINE)
LIBRARIES = re.compile(r"libnvidia-(?:gl|compute)-\d+(?:-server)?")


def look(root: Path) -> list[list[str]]:
    """[NETWORK or PICTURE, module, modalias] of each card that a module drives now. A driver inside the kernel itself has no
    module, and a network that is only software has no device."""
    places = [(NETWORK, path / "device") for path in sorted((root / "sys/class/net").glob("*"))]
    places += [(PICTURE, path) for path in sorted((root / "sys/bus/pci/devices").glob("*"))
               if _read(path / "class").startswith(DISPLAY)]
    found = []
    for kind, path in places:
        module, alias = path / "driver/module", _read(path / "modalias")
        if alias and module.exists() and (one := [kind, module.resolve().name, alias]) not in found:
            found.append(one)
    return found


def without_driver(root: Path, cards: list[list[str]], kernel: str, versions: dict[str, str]) -> list[tuple[str, str]]:
    """(kind, module of before) of each card that would have none on this kernel. Another module than before is as good: the
    kernel's own r8169 for a card that r8168 of DKMS drove. `versions`: of the installed packages."""
    lost = set()
    for kind, module, alias in cards:
        there = _modules(root, kernel, alias) - CARRIERS
        if not there or module == "nvidia" and "nvidia" in there and not _fits(root, kernel, versions):
            lost.add((kind, module))
    return sorted(lost)


def _modules(root: Path, kernel: str, alias: str) -> set[str]:
    """What the start of the computer would load for this name, without what is forbidden in modprobe.d: NVIDIA's packages
    forbid nouveau there. (modprobe itself looks at that only when it loads.)"""
    shown = _run("modprobe", "--dirname", str(root), "--set-version", kernel, "--resolve-alias", alias)
    files = [path for folder in ("etc", "run", "usr/lib") for path in (root / folder / "modprobe.d").glob("*.conf")]
    forbidden = {name.replace("-", "_") for path in files for name in FORBIDDEN.findall(_read(path))}
    return {line.strip().replace("-", "_") for line in shown.splitlines()} - forbidden


def _fits(root: Path, kernel: str, versions: dict[str, str]) -> bool:
    """NVIDIA's module works only with libraries of the very same version."""
    module = _run("modinfo", "--basedir", str(root), "--set-version", kernel, "--field", "version", "nvidia").strip()
    libraries = {version.partition("-")[0].rpartition(":")[2] for name, version in versions.items() if LIBRARIES.fullmatch(name)}
    return bool(module) and (not libraries or module in libraries)


def _run(*command: str) -> str:
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False).stdout
    except OSError:
        return ""


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
