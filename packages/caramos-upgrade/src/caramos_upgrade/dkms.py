"""Kernel modules that DKMS builds on this computer: a Wi-Fi card, a graphics card, VirtualBox. The new release has another
kernel, and a module that does not build for it is a device that no longer works.

look() is for the time before the download: which modules have nobody who would bring them for the new kernel. The rehearsal
builds them all, and without_build() says for which that did not work."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

TREE = Path("var/lib/dkms")
MODULES = Path("usr/lib/modules")
SOURCE = re.compile(r"/usr/src/([^/]+)/dkms\.conf")
ONLY_FOR = re.compile(r"""^\s*BUILD_EXCLUSIVE_KERNEL=["']?([^"'\n]*)""", re.MULTILINE)
SERIES = re.compile(r"\d+\.\d+")


@dataclass(frozen=True)
class Module:
    """`kernels`: those that it is built for here. `files`: the names of its kernel objects, without their ends."""

    name: str
    version: str
    kernels: tuple[str, ...]
    files: frozenset[str]


def modules(root: Path) -> list[Module]:
    """What DKMS keeps: var/lib/dkms/<name>/<version>/<kernel>/<architecture>/module/<file>.ko.zst"""
    found = []
    for source in sorted((root / TREE).glob("*/*/source")):
        folder = source.parent
        built = [path for path in folder.glob("*/*/module/*") if ".ko" in path.name]
        found.append(Module(folder.parent.name, folder.name, tuple(sorted({path.parents[2].name for path in built})),
                            frozenset(_plain(path) for path in built)))
    return found


def look(root: Path, coming: Collection[str], kernel: str) -> list[Module]:
    """The modules that nobody brings for the new kernel. `coming`: the installed packages that some source of the new
    release has; `kernel`: the version of the new one. A module stays out of the list when its package comes in a new
    version, or when it is built already for a kernel of the same series, as on a computer that gets the newer kernels."""
    owners = _owners(root)
    series = SERIES.match(kernel)
    alone = []
    for module in modules(root):
        if owners.get(f"{module.name}-{module.version}") in coming:
            continue
        same = series and any((match := SERIES.match(one)) and match[0] == series[0] for one in module.kernels)
        if not (same and _allows(root, module, kernel)):
            alone.append(module)
    return alone


def without_build(root: Path, before: Mapping[str, Collection[str]], kernel: str) -> list[str]:
    """Which modules (name -> its files, as they were built before) do not exist for this kernel. One that the kernel
    itself brings by now needs no build."""
    there = {_plain(path) for path in (root / MODULES / kernel).rglob("*.ko*")}
    return sorted(name for name, files in before.items() if files and not set(files) <= there)


def _allows(root: Path, module: Module, kernel: str) -> bool:
    try:
        text = (root / "usr/src" / f"{module.name}-{module.version}" / "dkms.conf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    only = ONLY_FOR.search(text)
    try:
        return only is None or re.search(only[1], kernel) is not None
    except re.error:
        # As the shell reads it, which knows other forms. The rehearsal will tell.
        return True


def _owners(root: Path) -> dict[str, str]:
    """The folder in /usr/src -> the package that has it."""
    found = {}
    for listed in (root / "var/lib/dpkg/info").glob("*dkms*.list"):
        for match in SOURCE.finditer(listed.read_text(encoding="utf-8", errors="replace")):
            found[match[1]] = listed.stem.partition(":")[0]
    return found


def _plain(path: Path) -> str:
    """The kernel takes - and _ in the name of a module for the same."""
    return path.name.partition(".ko")[0].replace("-", "_")
