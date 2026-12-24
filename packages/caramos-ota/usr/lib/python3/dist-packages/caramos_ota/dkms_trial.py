"""Does what DKMS builds on this computer also build for the kernel that is about to come?

DKMS builds VirtualBox, DisplayLink (evdi) or a Realtek Wi-Fi driver on the computer itself, for each kernel anew. When
that fails, dpkg leaves the new kernel half configured, without the initramfs it starts from, and every later install
fails, CaramOS' own too. Ubuntu 24.04's packages of these three do not build for its Linux 7.0 (December 2026). So the
system update tries it first and leaves the kernel out while it does not work.

The trial is the real build in a mount namespace of its own: the headers of the new kernel are downloaded into a
temporary folder and unpacked over /usr/src and /usr/lib/modules, DKMS builds there, and nothing of it is left when the
process ends. Standard library only.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from .logging_utils import log_warn

TREE = Path("/var/lib/dkms")
WORK = Path("/var/tmp")   # on the disk: the headers and a build take some 300 MB, and /tmp can be memory
BUILD_TIMEOUT = 1800
NOT_FOR_THIS_KERNEL = 77   # dkms build: the module's own dkms.conf rules this kernel out (BUILD_EXCLUSIVE_*)
AUTOINSTALL = re.compile(r"^\s*AUTOINSTALL=[\"']?[yY]", re.MULTILINE)

# $1 the folder with the downloaded headers, $2 the new kernel, $3 a folder for the layers, then <module>/<version>...
# What does not build comes out on descriptor 3, with the exit code of dkms. Status 9: the trial could not be made.
SCRIPT = r"""
debs=$1 kernel=$2 layers=$3; shift 3
for place in /usr/src /usr/lib/modules /var/lib/dkms; do
    here=$layers$place; mkdir -p "$here/up" "$here/work" || exit 9
    mount -t overlay overlay -o "lowerdir=$place,upperdir=$here/up,workdir=$here/work" "$place" || exit 9
done
for deb in "$debs"/*.deb; do
    case ${deb##*/} in linux-*) ;; *) continue ;; esac
    dpkg-deb -x "$deb" "$layers/unpacked" || exit 9
done
for place in usr/src usr/lib/modules lib/modules; do
    [ ! -d "$layers/unpacked/$place" ] || cp -a "$layers/unpacked/$place/." "/$place/" || exit 9
done
[ -e "/usr/lib/modules/$kernel/build/Makefile" ] || exit 9
for one in "$@"; do
    dkms build -m "${one%/*}" -v "${one#*/}" -k "$kernel" || echo "$one $?" >&3
done
exit 0
"""


def _order(version: str) -> list[tuple[int, int, str]]:
    return [(1, int(part), "") if part.isdigit() else (0, 0, part) for part in re.findall(r"\d+|[^\d.]+", version)]


def built_for(module: str, release: str, tree: Path = TREE) -> bool:
    return any((tree / module / release).glob("*/module/*.ko*"))


def to_build(release: str, running: str, tree: Path = TREE) -> dict[str, bool]:
    """{<module>/<version>: the running kernel uses it}, of what DKMS will build for the kernel `release`: the newest
    version of each module it knows, also of one that was never built (the package's script tries it all the same, and
    fails), and of those that a person builds by hand only the ones in use."""

    found: dict[str, bool] = {}
    for folder in sorted(tree.glob("*")):
        confs = {conf.parents[1].name: conf for conf in folder.glob("*/source/dkms.conf")}
        if not confs:
            continue
        newest = max(confs, key=_order)
        name = f"{folder.name}/{newest}"
        used = any(built_for(f"{folder.name}/{version}", running, tree) for version in confs)
        if built_for(name, release, tree):
            continue
        if used or AUTOINSTALL.search(confs[newest].read_text(encoding="utf-8", errors="replace")):
            found[name] = used
    return found


def failing(release: str, *, running: str | None = None, apt_get: tuple[str, ...] = ("apt-get",),
            tree: Path = TREE, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[str]:
    """The DKMS modules of this computer that keep the kernel `release` away; [] when there are none.

    When the trial cannot be made (no network, no room), all of them are named: the kernel can wait a day, and a dpkg
    that is left broken, or a computer without Wi-Fi, cannot get the cure.
    """

    modules: dict[str, bool] = {}
    try:
        modules = to_build(release, running or os.uname().release, tree)
        if not modules:
            return []
        with tempfile.TemporaryDirectory(prefix="caramos-dkms-", dir=WORK) as folder:
            debs, layers, answer = Path(folder, "debs"), Path(folder, "layers"), Path(folder, "failed")
            (debs / "partial").mkdir(parents=True)
            layers.mkdir()
            got = run([*apt_get, "-y", "--download-only", "--no-install-recommends",
                       "-o", f"Dir::Cache::archives={debs}", "install", f"linux-headers-{release}"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                      errors="replace", timeout=BUILD_TIMEOUT, check=False)
            if got.returncode != 0:
                raise OSError(f"no headers: {(got.stderr or '').strip()[-300:]}")
            done = run(["unshare", "--mount", "--propagation", "private", "sh", "-c", f'exec 3>"$0"\n{SCRIPT}',
                        str(answer), str(debs), release, str(layers), *modules], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, errors="replace", timeout=BUILD_TIMEOUT, check=False)
            if done.returncode != 0:
                raise OSError(f"exit code {done.returncode}: {(done.stderr or '').strip()[-300:]}")
            codes = dict(line.rsplit(" ", 1) for line in answer.read_text(encoding="utf-8").splitlines())
            return [module for module, used in modules.items()
                    if module in codes and (used or codes[module] != str(NOT_FOR_THIS_KERNEL))]
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        log_warn(f"The DKMS modules could not be tried with kernel {release}: {error}")
        return list(modules)
