"""Does what DKMS builds on this computer also build for the kernel that is about to come?

DKMS builds VirtualBox, DisplayLink (evdi) or a Realtek Wi-Fi driver on the computer itself, for each kernel anew. When
that fails, dpkg leaves the new kernel half configured, without the initramfs it starts from, and every later install
fails, CaramOS' own too. Ubuntu 24.04's packages of these three do not build for its Linux 7.0 (December 2026). So the
system update tries it first and leaves the kernel out while it does not work.

The trial is the real build in a mount namespace of its own: the headers of the new kernel are downloaded into a
temporary folder and unpacked over /usr/src and /usr/lib/modules, DKMS builds there, and nothing of it is left when the
process ends. It has process numbers of its own too, so all of it ends with the process that began it. What a power cut
leaves in WORK goes at the next run (sweep). A shutdown ends the trial at once (Stopped). Standard library only.
"""

from __future__ import annotations

import fcntl
import os
import re
import shutil
import signal
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .errors import Stopped
from .logging_utils import log_warn

TREE = Path("/var/lib/dkms")
AUTOINSTALLER = Path("/usr/lib/dkms/dkms_autoinstaller")   # what the kernel's package calls (/etc/kernel/postinst.d/dkms)
WORK = Path("/var/tmp")   # on the disk: the headers and a build take some 300 MB, and /tmp can be memory
PREFIX = "caramos-dkms-"
BUILD_TIMEOUT = 1800
NOT_FOR_THIS_KERNEL = 77   # dkms build: the module's own dkms.conf rules this kernel out (BUILD_EXCLUSIVE_*)
AUTOINSTALL = re.compile(r"^\s*AUTOINSTALL=[\"']?[yY]", re.MULTILINE)

# $1 the folder with the downloaded headers, $2 the new kernel, $3 a folder for the layers, then <module>/<version>...
# What does not build comes out on descriptor 3, with the exit code of dkms. When each one builds, the command of the
# kernel's own script has the last word ("*": it also fails for a BUILD_DEPENDS that is not there). Nothing is signed: for
# a computer without a signing key DKMS would make one and ask the firmware to take it. Status 9: no trial was possible.
SCRIPT = r"""
debs=$1 kernel=$2 layers=$3; shift 3
export DEBIAN_FRONTEND=noninteractive TMPDIR="$layers/tmp"; mkdir -p "$TMPDIR" || exit 9
for place in /usr/src /usr/lib/modules /var/lib/dkms /etc/dkms; do
    here=$layers$place; mkdir -p "$here/up" "$here/work" || exit 9
    mount -t overlay overlay -o "lowerdir=$place,upperdir=$here/up,workdir=$here/work" "$place" || exit 9
done
for deb in "$debs"/*.deb; do
    case ${deb##*/} in linux-*) into=unpacked ;; libc6_*) continue ;; *) into=libs ;; esac
    dpkg-deb -x "$deb" "$layers/$into" || exit 9
done
# The tools of the headers (objtool) need libelf and libdw; where they are not installed they came along.
libs=$layers/libs/usr/lib/$(dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || echo x86_64-linux-gnu)
[ ! -d "$libs" ] || export LD_LIBRARY_PATH="$libs"
for place in usr/src usr/lib/modules lib/modules; do
    [ ! -d "$layers/unpacked/$place" ] || cp -a "$layers/unpacked/$place/." "/$place/" || exit 9
done
[ -e "/usr/lib/modules/$kernel/build/Makefile" ] || exit 9
mkdir -p /etc/dkms/framework.conf.d && echo 'sign_file=/nonexistent' > /etc/dkms/framework.conf.d/zz-trial.conf || exit 9
bad=
for one in "$@"; do
    dkms build -m "${one%/*}" -v "${one#*/}" -k "$kernel" || { echo "$one $?" >&3; bad=1; }
done
[ -n "$bad" ] || dkms autoinstall --kernelver "$kernel" || echo "* $?" >&3
exit 0
"""


class NotTried(Exception):
    """The trial could not be made (no network, no room): nobody knows whether the modules build."""


@contextmanager
def _stoppable() -> Iterator[None]:
    """SIGTERM ends what runs in here: a trial may be cut anywhere, and a shutdown must not wait for a build."""

    def stop(*_args: object) -> None:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)   # once is enough: the folder is still to be removed
        raise Stopped

    previous = signal.signal(signal.SIGTERM, stop)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


def sweep(work: Path = WORK) -> None:
    """Remove what a trial left that was killed or lost its power. One that still runs holds the lock of its folder."""

    for folder in work.glob(f"{PREFIX}*"):
        try:
            if folder.is_symlink() or not folder.is_dir() or folder.stat().st_uid != os.geteuid():
                continue   # everybody may write there
            handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                shutil.rmtree(folder)
            finally:
                os.close(handle)
        except OSError as error:
            log_warn(f"An old trial of DKMS modules stays in {folder}: {error}")


@contextmanager
def _folder(work: Path) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix=PREFIX, dir=work, ignore_cleanup_errors=True) as name:
        handle = os.open(name, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield Path(name)
        finally:
            os.close(handle)


def _order(version: str) -> list[tuple[int, int, str]]:
    return [(1, int(part), "") if part.isdigit() else (0, 0, part) for part in re.findall(r"\d+|[^\d.]+", version)]


def built_for(module: str, release: str, tree: Path = TREE) -> bool:
    return any((tree / module / release).glob("*/module/*.ko*"))


def to_build(release: str, running: str, tree: Path = TREE) -> dict[str, bool]:
    """{<module>/<version>: the running kernel uses it}, of what DKMS will build for the kernel `release`: the newest
    version of each module it knows, also of one that was never built (the package's script tries it all the same, and
    fails) or whose source is gone (it fails there too), and of those that a person builds by hand only the ones in
    use."""

    found: dict[str, bool] = {}
    for folder in sorted(tree.glob("*")):
        confs = {version.name: version / "source/dkms.conf" for version in folder.glob("*")
                 if os.path.lexists(version / "source")}
        if not confs:
            continue
        newest = max(confs, key=_order)
        name = f"{folder.name}/{newest}"
        used = any(built_for(f"{folder.name}/{version}", running, tree) for version in confs)
        if built_for(name, release, tree):
            continue
        try:
            auto = AUTOINSTALL.search(confs[newest].read_text(encoding="utf-8", errors="replace"))
        except OSError:
            auto = True
        if used or auto:
            found[name] = used
    return found


def failing(release: str, *, running: str | None = None, apt_get: tuple[str, ...] = ("apt-get",),
            tree: Path = TREE, work: Path = WORK, dkms: Path = AUTOINSTALLER,
            stop_asked: Callable[[], bool] = lambda: False,
            run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[str]:
    """The DKMS modules of this computer that keep the kernel `release` away; [] when there are none.

    NotTried when the trial cannot be made: the kernel has to wait then too, as it can do so for a day, and a dpkg that is
    left broken, or a computer without Wi-Fi, cannot get the cure. Stopped when the computer goes off meanwhile.
    """

    if not dkms.exists():
        return []   # DKMS was removed and left its folder: nothing builds, so nothing fails
    options = {"stdin": subprocess.DEVNULL, "capture_output": True, "text": True, "errors": "replace",
               "timeout": BUILD_TIMEOUT, "check": False, "env": {**os.environ, "LC_ALL": "C"}}   # words for the log
    try:
        modules = to_build(release, running or os.uname().release, tree)
        if not modules:
            return []
        if stop_asked():
            raise Stopped
        with _stoppable(), _folder(work) as folder:
            debs, layers, answer = folder / "debs", folder / "layers", folder / "failed"
            (debs / "partial").mkdir(parents=True)
            layers.mkdir()
            got = run([*apt_get, "-y", "--download-only", "--no-install-recommends",
                       "-o", f"Dir::Cache::archives={debs}", "install", f"linux-headers-{release}"], **options)
            if got.returncode != 0:
                raise OSError(f"no headers: {(got.stderr or '').strip()[-300:]}")
            done = run(["unshare", "--mount", "--propagation", "private", "--pid", "--kill-child", "--mount-proc",
                        "sh", "-c", f'exec 3>"$0"\n{SCRIPT}', str(answer), str(debs), release, str(layers), *modules],
                       **options)
            if done.returncode != 0:
                raise OSError(f"exit code {done.returncode}: {(done.stderr or '').strip()[-300:]}")
            codes = dict(line.rsplit(" ", 1) for line in answer.read_text(encoding="utf-8").splitlines())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise NotTried(str(error)) from error
    if "*" in codes:
        return list(modules)
    return [module for module, used in modules.items()
            if module in codes and (used or codes[module] != str(NOT_FOR_THIS_KERNEL))]
