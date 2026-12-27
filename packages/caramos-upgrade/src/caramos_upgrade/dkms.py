"""Kernel modules that DKMS builds on this computer: a Wi-Fi card, a graphics card, VirtualBox. The new release has another
kernel, and a module that does not build for it is a device that no longer works.

look() is for the time before the download: which modules have nobody who would bring them for the new kernel. The rehearsal
builds them all, and without_build() says for which that did not work. A module that somebody has put into the folders of the
kernel by hand has nobody either (by_hand)."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import drivers

TREE = Path("var/lib/dkms")
MODULES = Path("usr/lib/modules")
SOURCE = re.compile(r"/usr/src/([^/]+)/dkms\.conf")
ONLY_FOR = re.compile(r"""^\s*BUILD_EXCLUSIVE_KERNEL=["']?([^"'\n]*)""", re.MULTILINE)
SERIES = re.compile(r"\d+\.\d+")
RUNNING = Path("proc/sys/kernel/osrelease")
# What nobody has put there by hand, though no package has these files: DKMS's own folder, and the ready-made modules of
# NVIDIA, which their package puts together on the computer.
NOT_BY_HAND = re.compile(r"updates/dkms/|kernel/nvidia-\d")
# Packages of Ubuntu 26.04 whose module does not build for this kernel and later ones, up to this version (tried on
# 24/12/2026 with 7.3.0-23; for 7.0 they all build). A newer one passes by itself, from Ubuntu or from the PPA of CaramOS. Whoever changes the kernel tries them
# again: without this table a computer hears of it from the rehearsal, after more than a gigabyte.
TOO_NEW = "7.3"
TOO_OLD = {"broadcom-sta-dkms": "6.30.223.271-29ubuntu1", "evdi-dkms": "1.14.15+dfsg-0ubuntu1", "virtualbox-dkms": "7.2.6-dfsg-4",
           "virtualbox-7.1": "7.1.18-173720"}
# Oracle's VirtualBox works without DKMS: its service builds these at a start, for the kernel that runs, and no package has
# the files. Tried on 27/12/2026 for 7.3.0-23, from its source for 26.04: 7.2.24 builds them, 7.1.18 does not.
ORACLE = re.compile(r"virtualbox-\d+\.\d+")
OF_ORACLE = re.compile(r"misc/vbox\w+\.ko")


@dataclass(frozen=True)
class Module:
    """`version` is empty for one that was put there by hand. `kernels`: those that it is built for here. `files`: the names of
    its kernel objects, without their ends."""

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


def by_hand(root: Path) -> list[Module]:
    """The modules of the kernel that runs which neither DKMS nor a package has brought. Of an older kernel they say nothing:
    nobody has needed them since."""
    try:
        kernel = (root / RUNNING).read_text(encoding="utf-8").strip()
    except OSError:
        return []
    top = root / MODULES / kernel
    files = sorted(path for path in top.rglob("*.ko*") if not NOT_BY_HAND.match(str(path.relative_to(top))))
    if not files:
        return []
    owned = {line.partition("/modules/")[2] for listed in (root / "var/lib/dpkg/info").glob("*.list")
             for line in listed.read_text(encoding="utf-8", errors="replace").splitlines() if f"/modules/{kernel}/" in line}
    # NVIDIA's own installer and those of Wi-Fi cards write between the files of the kernel. Only a kernel that a package has
    # brought can tell them apart.
    if not any(name.startswith(f"{kernel}/kernel/") for name in owned):
        files = [path for path in files if path.relative_to(top).parts[0] != "kernel"]
    alone = [path for path in files if str(path.relative_to(root / MODULES)) not in owned]
    found = []
    if package := _of_oracle(root):
        # One program that a person knows, and not three drivers.
        its = [path for path in alone if OF_ORACLE.match(str(path.relative_to(top)))]
        alone = [path for path in alone if path not in its]
        found = [Module(package, "", (kernel,), frozenset(map(_plain, its)))] if its else []
    return found + [Module(_plain(path), "", (kernel,), frozenset({_plain(path)})) for path in alone]


def _of_oracle(root: Path) -> str:
    """Oracle's VirtualBox that is installed. One that was removed and not purged keeps its list in dpkg's folder, as 7.0 does
    when somebody goes on to 7.2: that one is not here."""
    try:
        status = (root / "var/lib/dpkg/status").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    here = re.findall(r"^Package: (.+)\nStatus: \S+ ok installed$", status, re.MULTILINE)
    return next(filter(ORACLE.fullmatch, here), "")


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
    return alone + [module for module in by_hand(root) if not (ORACLE.fullmatch(module.name) and module.name in coming)]


def too_old(versions: Mapping[str, str], kernel: str) -> set[str]:
    """Of these packages, in the version that the new release has, those whose module does not build for its kernel."""
    if not kernel or not _compare(kernel, "ge", TOO_NEW):
        return set()
    return {name for name, last in TOO_OLD.items() if name in versions and _compare(versions[name], "le", last)}


def _compare(one: str, how: str, other: str) -> bool:
    return subprocess.run(["dpkg", "--compare-versions", one, how, other], check=False).returncode == 0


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
    info = root / "var/lib/dpkg/info"
    # Broadcom's old package has no `dkms` in its name.
    for listed in (*info.glob("*dkms*.list"), *(path for name in drivers.SUCCESSORS if (path := info / f"{name}.list").exists())):
        for match in SOURCE.finditer(listed.read_text(encoding="utf-8", errors="replace")):
            found[match[1]] = listed.stem.partition(":")[0]
    return found


def _plain(path: Path) -> str:
    """The kernel takes - and _ in the name of a module for the same."""
    return path.name.partition(".ko")[0].replace("-", "_")
