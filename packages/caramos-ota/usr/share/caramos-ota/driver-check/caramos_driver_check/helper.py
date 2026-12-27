"""Privileged Driver Check helper, started by the window through pkexec.

    caramos-driver-check-helper install <target>...
    caramos-driver-check-helper setup canon-capt     (caramos-canon-capt-setup.service, on plug-in)
    caramos-driver-check-helper remove canon-capt

A target is an NVIDIA driver series ("nvidia:580-open") or a driver package ("bcmwl-kernel-source"). The
helper does not trust the caller: it asks UbuntuDrivers for the drivers of the hardware it finds itself
and refuses any target that is not one of them, or not one Ubuntu installs automatically (drivers.py).
Canon's own CAPT printer driver is the exception, as it is in no package archive (canon_capt.py): "canon-capt"
downloads it from Canon and sets up the Canon printers plugged in, which the helper looks for itself, and
"canon-capt-net:<model>@<IPv4>" adds a network printer of a model Canon's driver knows.
NVIDIA goes through UbuntuDrivers' desktop package list, like `ubuntu-drivers install nvidia:580-open`,
so the signed kernel modules come with it: those of the newest kernel of the series, which then comes too
(kernel_for_modules()). When another driver that DKMS builds on this computer does not build for that
kernel, NVIDIA's is built here too, for the kernel that runs (without_new_kernel()). A driver that does not
build is taken back (take_back()). Offline, the Broadcom driver installs from the CaramOS USB stick through Linux
Mint's mintdrivers-add-live-media.

Before installing, the helper checks that the disks have room for what APT is about to download and unpack,
and for the initramfs files the drivers and new kernels add to /boot. When one does not, it installs nothing:
an install that runs out of room halfway leaves dpkg broken, and every later install fails until it is fixed.

Progress goes to stdout as JSON lines (events.py):

    {"event": "stage", "stage": "update" | "media" | "trial" | "install" | "finish"}
    {"event": "progress", "percent": 0-100}
    {"event": "log", "line": "..."}
    {"event": "space", "path": "/", "need": bytes, "free": bytes}   (one per file system that lacks room)
    {"event": "done", "ok": true, "restart": true, "packages": [...], "error": ""}
"""

from __future__ import annotations

import fcntl
import io
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from caramos_ota import dkms_trial, old_kernel
from caramos_ota.apt import UNFINISHED_STATES
# The free space check, shared with automatic updates (caramos_ota.auto_update); its names stay helper.X as well.
from caramos_ota.diskspace import (  # noqa: F401
    BOOT_MARGIN, KERNEL_FILES, MIB, ROOT_MARGIN, Needs, Shortage, mount_point, shortages)

from caramos_ota.privilege import open_lock

from . import canon_capt
from .drivers import NVIDIA_DRIVER, ON_INSTALL_MEDIA, one_click
from .events import emit

LOCK_FILE = Path("/run/caramos-driver-check.lock")
MAX_TARGETS = 4
TIMEOUT = 3600
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "HOME": "/root",
       "DEBIAN_FRONTEND": "noninteractive"}
# APT's status lines come on stdout, between its output. dpkg keeps the pty APT gives it (Dpkg::Use-Pty, the
# default): APT marks its status fd close-on-exec, so with Dpkg::Use-Pty=0 dpkg and every maintainer script ran
# with stdout closed and failed at their first echo. update-initramfs is one of them, so every NVIDIA install
# broke dpkg (ticket H-1110).
APT = ["apt-get", "-o", "DPkg::Lock::Timeout=600", "-o", "APT::Status-Fd=1"]
# Linking the NVIDIA kernel modules while installing prints tens of thousands of these, which tell users nothing.
OBJTOOL_WARNING = re.compile(r"^\S+\.o: warning: objtool: ")
TARGET_RE = re.compile(r"^(nvidia:\d{3}(-server)?(-open)?|[a-z0-9][a-z0-9+.-]{1,80}"
                       r"|canon-capt-net:[A-Za-z0-9]{4,12}@[0-9.]{7,15})$")
COMMANDS = ("install", "setup", "remove")
ADD_MEDIA = "mintdrivers-add-live-media"
REMOVE_MEDIA = "mintdrivers-remove-live-media"
MEDIA_INFO = Path("/media/mintdrivers/.disk/info")
# What Driver Manager unloads before loading Broadcom's wl driver, so Wi-Fi works without a restart.
BROADCOM_CONFLICTS = ("b44", "b43", "b43legacy", "ssb", "brcmsmac", "bcma")

# The size of an initramfs when the running kernel's cannot be read.
DEFAULT_INITRAMFS = 128 * MIB
KERNEL_IMAGE = re.compile(r"^linux-image-(\d\S*)$")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2


class UsageError(ValueError):
    pass


class Refused(RuntimeError):
    """A target that is not a driver for this computer, or a step that cannot run."""


def parse_args(argv: list[str]) -> tuple[str, list[str]]:
    """(command, targets). setup and remove only know canon-capt; Canon targets are not mixed with others."""

    if len(argv) < 2 or argv[0] not in COMMANDS:
        raise UsageError("usage: caramos-driver-check-helper install <target>... | setup canon-capt | "
                         "remove canon-capt")
    command, targets = argv[0], argv[1:]
    if command != "install":
        if targets != [canon_capt.INSTALL_TARGET]:
            raise UsageError(f"{command} only knows {canon_capt.INSTALL_TARGET}")
        return command, targets
    if len(targets) > MAX_TARGETS or len(set(targets)) != len(targets):
        raise UsageError("too many or duplicate targets")
    for target in targets:
        if not TARGET_RE.fullmatch(target):
            raise UsageError(f"invalid target: {target!r}")
        if target.startswith("canon-capt-net:"):
            try:
                canon_capt.parse_network_target(target)
            except ValueError as exc:
                raise UsageError(str(exc)) from exc
    canon = [target for target in targets if canon_capt.is_target(target)]
    if canon and len(canon) != len(targets):
        raise UsageError("Canon's printer driver installs on its own")
    return command, targets


def apt_progress(line: str) -> float | None:
    """APT::Status-Fd lines: dlstatus:/pmstatus:<pkg>:<percent>:<text> -> 0..1, downloads first."""

    parts = line.split(":", 3)
    if len(parts) < 3 or parts[0] not in ("dlstatus", "pmstatus"):
        return None
    try:
        percent = float(parts[2])
    except ValueError:
        return None
    return percent / 200 if parts[0] == "dlstatus" else 0.5 + percent / 200


def online() -> bool:
    """The same test Driver Manager makes."""

    try:
        socket.create_connection(("8.8.8.8", 53), timeout=5).close()
        return True
    except OSError:
        return False


def _stream(args: list[str], on_line: Callable[[str], None]) -> int:
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=ENV,
                               stdin=subprocess.DEVNULL)
    timer = threading.Timer(TIMEOUT, process.kill)
    timer.start()
    assert process.stdout is not None
    # Lines end at \n only: on dpkg's pty they end in \r\n, and a line redrawn in place
    # ("Reading database ... 5%\r...") keeps only its last state.
    output = io.TextIOWrapper(process.stdout, encoding="utf-8", errors="replace", newline="\n")
    try:
        for raw in output:
            on_line(raw.rstrip("\r\n").rsplit("\r", 1)[-1])
        return process.wait()
    finally:
        timer.cancel()
        output.close()


def run_apt(args: list[str], start: int, end: int) -> int:
    """Run apt-get, mapping its progress to start..end percent of the whole run."""

    hidden = 0

    def on_line(line: str) -> None:
        nonlocal hidden
        fraction = apt_progress(line)
        if fraction is not None:
            emit("progress", percent=int(start + (end - start) * fraction))
        elif OBJTOOL_WARNING.match(line):
            hidden += 1
        elif line.strip():
            emit("log", line=line)

    code = _stream([*APT, *args], on_line)
    if hidden:
        emit("log", line=f"({hidden} objtool warnings from linking the NVIDIA kernel modules are not shown)")
    return code


def _detect():
    import apt_pkg
    from UbuntuDrivers import detect

    apt_pkg.init_config()
    apt_pkg.init_system()
    return apt_pkg, detect, apt_pkg.Cache(None)


def plan(targets: list[str], cache, detect) -> list[str]:
    """The packages to install for the targets; Refused when a target is not for this computer."""

    drivers = detect.system_driver_packages(cache, include_oem=False)
    packages: list[str] = []
    for target in targets:
        if target.startswith("nvidia:"):
            name = "nvidia-driver-" + target.split(":", 1)[1]
            if name not in drivers or not NVIDIA_DRIVER.match(name):
                raise Refused(f"{name} is not a driver for this computer")
            wanted = detect.get_desktop_package_list(cache, include_oem=False, driver_string=target)
            if not wanted:
                # No signed kernel modules for this kernel: build them with DKMS, as Driver Manager does.
                wanted = detect.get_desktop_package_list(cache, include_oem=False, driver_string=target,
                                                         include_dkms=True)
            packages.extend(wanted)
            packages.extend(kernel_for_modules(wanted, cache))
        else:
            if target not in drivers or not one_click(target):
                raise Refused(f"{target} is not a driver for this computer")
            try:
                installed = cache[target].current_ver is not None
            except KeyError:
                installed = False
            if not installed:
                packages.append(target)
    return list(dict.fromkeys(packages))


MODULES_META = re.compile(r"^linux-modules-nvidia-\d+(?:-server)?(?:-open)?-(?P<kernel>[a-z].*)$")


def kernel_for_modules(packages: list[str], cache) -> list[str]:
    """The kernel metapackage of the NVIDIA modules metapackage in packages (linux-generic-hwe-24.04).

    The modules metapackage follows the newest kernel of its series, and its install links the modules
    against that kernel's headers. On a computer not updated since installing (the CaramOS ISO has 6.14,
    the series is at 7.0 by now), APT brought the new kernel's modules without its headers: the link failed
    and dpkg was left broken. Installing the kernel metapackage too brings the headers and the rest of that
    kernel; on an up-to-date computer it changes nothing.
    """

    found = []
    for package in packages:
        match = MODULES_META.match(package)
        if not match:
            continue
        kernel = f"linux-{match.group('kernel')}"
        try:
            if cache[kernel].has_versions:
                found.append(kernel)
        except KeyError:
            continue
    return found


def _known(name: str, cache) -> bool:
    try:
        return bool(cache[name].has_versions)
    except KeyError:
        return False


def without_new_kernel(packages: list[str], targets: list[str], cache) -> list[str] | None:
    """The packages, with NVIDIA's modules built on this computer when the ready-made ones would bring a kernel that
    another driver of this computer does not build for: dpkg would stay broken, or that driver would be gone after the
    restart. The same when such a kernel is here already and the old one is kept (old_kernel). None when the driver
    cannot come without the kernel."""

    if not any(MODULES_META.match(name) for name in packages):
        return packages
    kept = old_kernel.kept()
    if not kept:
        try:
            kernels = needs(cache, packages).kernels
        except Exception as exc:   # noqa: BLE001 - as check_space()
            emit("log", line=f"Could not see which kernel comes along ({type(exc).__name__}: {exc})")
            return packages
        if not kernels:
            return packages
        emit("stage", stage="trial")
        try:
            why = ", ".join(sorted({module for kernel in kernels for module in dkms_trial.failing(kernel)}))
        except dkms_trial.NotTried as exc:
            why = f"a driver that could not be tried ({exc})"
        if not why:
            return packages
        emit("log", line=f"Linux {', '.join(kernels)} does not work with {why}: the driver is built for the kernel "
                         "that runs now")
    flavours = [target.split(":", 1)[1] for target in targets if target.startswith("nvidia:")]
    left_out = kernel_for_modules(packages, cache)
    wanted = [*(name for name in packages if not name.startswith("nvidia-") and not MODULES_META.match(name)
                and name not in left_out),
              *(f"nvidia-{part}-{flavour}" for flavour in flavours for part in ("driver", "dkms")),
              f"linux-headers-{os.uname().release}"]
    missing = [name for name in wanted if not _known(name, cache)]
    if missing:
        emit("log", line=f"Ubuntu does not have {', '.join(missing)}")
        return None
    return wanted


def needs(cache, packages: list[str]) -> Needs:
    """Mark packages the way apt-get install does and read the sizes APT would print.

    The download leaves out archives APT already has. The installed size is the change in Installed-Size, so
    upgrades count only what they add. A kernel the install adds (linux-image-7.0.0-42-generic for a modules
    metapackage of a newer kernel, see kernel_for_modules()) also brings an initramfs in /boot.
    """

    import apt_pkg

    depcache = apt_pkg.DepCache(cache)
    with apt_pkg.ActionGroup(depcache):
        for name in packages:
            depcache.mark_install(cache[name])
    sources = apt_pkg.SourceList()
    sources.read_main_list()
    fetcher = apt_pkg.Acquire()
    try:
        apt_pkg.PackageManager(depcache).get_archives(fetcher, sources, apt_pkg.PackageRecords(cache))
        download = fetcher.fetch_needed
    finally:
        fetcher.shutdown()
    kernels = tuple(match.group(1) for package in cache.packages
                    if depcache.marked_install(package) and (match := KERNEL_IMAGE.match(package.name)))
    return Needs(download, depcache.usr_size, kernels)


def check_space(cache, packages: list[str]) -> list[Shortage]:
    """The shortages of free space for installing packages; none when the estimate itself fails.

    The check only exists to stop an install that cannot finish, so an error in it lets the install go on.
    """

    try:
        import apt_pkg

        need = needs(cache, packages)
        archives = apt_pkg.config.find_dir("Dir::Cache::Archives") or "/var/cache/apt/archives"
        try:
            initramfs = os.stat(f"/boot/initrd.img-{os.uname().release}").st_size
        except OSError:
            initramfs = DEFAULT_INITRAMFS
        emit("log", line=f"Space needed: {need.download // MIB} MiB to download, {need.installed // MIB} MiB "
                         f"once installed, new kernels: {', '.join(need.kernels) or 'none'}")
        return shortages(need, archives, initramfs)
    except Exception as exc:   # noqa: BLE001 - a wrong estimate must not block a driver that fits
        emit("log", line=f"Could not check the free space ({type(exc).__name__}: {exc}); installing anyway")
        return []


def reload_broadcom() -> bool:
    """Start Broadcom's wl driver now; False when it needs a restart (or Secure Boot blocks it)."""

    subprocess.run(["modprobe", "-r", *BROADCOM_CONFLICTS], env=ENV, check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return subprocess.run(["modprobe", "wl"], env=ENV, check=False, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def _dpkg_states() -> str:
    """One line per package that dpkg knows: its name and the two letters of its state."""

    return subprocess.run(["dpkg-query", "-W", "-f", "${binary:Package} ${db:Status-Abbrev}\n"], env=ENV, check=False,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True).stdout


def _packages_here() -> dict[str, str]:
    """{package: state} of what is installed, wholly or in part, or removed with its configuration kept."""

    rows = (line.split() for line in _dpkg_states().splitlines())
    return {row[0]: row[1] for row in rows if len(row) > 1 and row[1][1:2] != "n"}


def _would_go(names: list[str]) -> set[str]:
    """The packages that apt removes when it is asked to remove these."""

    done = subprocess.run(["apt-get", "-s", "purge", "-y", "--", *names], env=ENV, check=False, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    return set(re.findall(r"^(?:Purg|Remv) (\S+)", done.stdout, re.MULTILINE))


def _would_install(packages: list[str]) -> set[str]:
    """The packages that `apt-get install` of these newly installs, as APT reckons it now; empty when it cannot say.

    Asked before the install: what is new afterwards may also be another program's, which installed it while this
    install waited for dpkg's lock (DPkg::Lock::Timeout), or after this one gave up waiting."""

    done = subprocess.run(["apt-get", "-s", "install", "-y", "--", *packages], env=ENV, check=False,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    if done.returncode != 0:
        return set()
    return {name.split(":")[0] for name in re.findall(r"^Inst (\S+) (?!\[)", done.stdout, re.MULTILINE)}


def _unbuilt() -> set[str]:
    """The drivers that DKMS did not build for the kernel that runs, where it goes on without a word then."""

    running = os.uname().release
    return set(dkms_trial.to_build(running, running)) if old_kernel.skips() else set()


def take_back(before: dict[str, str], useless: bool = False, planned: frozenset[str] | set[str] = frozenset()) -> None:
    """Remove what a failed install brought when it left one of its packages unfinished, or `useless`. Only what it
    was to bring (`planned`, _would_install()): a package that another program installed meanwhile stays.

    A driver that DKMS builds on this computer may not build for its kernel. dpkg then keeps the package half
    configured and fails at every later install, and what came with it may keep the open driver from loading: no Wi-Fi,
    no graphics card. The packages that were here before stay, also a broken one. One that had been removed and had
    left its configuration ("rc") is only removed again: that configuration was here before.
    """

    new = {name: state for name, state in _packages_here().items()
           if state[1:2] != "c" and before.get(name, "un")[1:2] in ("n", "c") and name.split(":")[0] in planned}
    if not new or not (useless or any(state[1:2] in UNFINISHED_STATES for state in new.values())):
        return
    names = sorted(new)
    emit("log", line=f"The driver did not install; removing what came with it: {' '.join(names)}")
    others = {name.split(":")[0] for name in _would_go(names)} - {name.split(":")[0] for name in names}
    if others:
        emit("log", line=f"It stays: {' '.join(sorted(others))} would go too")
        return
    # apt purges all that it removes or nothing, so the ones whose configuration stays go first, with the others.
    unknown = [name for name in names if name not in before]
    steps = [["purge", unknown]] if unknown == names else [["remove", names], ["purge", unknown]]
    if any(run_apt([verb, "-y", "--", *some], 95, 95) != 0 for verb, some in steps if some):
        emit("log", line="What came with the driver could not be removed again")


def install(targets: list[str]) -> tuple[bool, bool, list[str], str]:
    """(ok, restart needed, installed packages, error)."""

    media = False
    try:
        if online():
            emit("stage", stage="update")
            if run_apt(["update"], 0, 25) != 0:
                emit("log", line="apt-get update reported errors; installing from the lists it has")
        elif all(target in ON_INSTALL_MEDIA for target in targets) and shutil.which(ADD_MEDIA):
            emit("stage", stage="media")
            _stream([ADD_MEDIA], lambda line: emit("log", line=line) if line.strip() else None)
            media = True
            if not MEDIA_INFO.exists():
                return False, False, [], "no-media"
        else:
            return False, False, [], "offline"

        _apt_pkg, detect, cache = _detect()
        packages = plan(targets, cache, detect)
        if not packages:
            emit("progress", percent=100)
            return True, False, [], ""
        lacking = check_space(cache, packages)
        if lacking:
            for item in lacking:
                emit("space", path=item.path, need=item.need, free=item.free)
                emit("log", line=f"Not enough free space on {item.path}: {item.need // MIB} MiB needed, "
                                 f"{item.free // MIB} MiB free")
            return False, False, [], "space"
        packages = without_new_kernel(packages, targets, cache)
        if packages is None:
            return False, False, [], "kernel"
        nvidia = any(name.startswith("nvidia-") for name in packages)
        if nvidia:
            detect.nvidia_desktop_pre_installation_hook(packages)
        emit("stage", stage="install")
        before, unbuilt, planned = _packages_here(), _unbuilt(), _would_install(packages)
        code = run_apt(["install", "-y", "-o", "DPkg::options::=--force-confnew", "--", *packages], 25, 95)
        useless = bool(_unbuilt() - unbuilt)
        if code != 0 or useless:
            if before:
                take_back(before, useless, planned)
            return False, False, [], "apt"
        emit("stage", stage="finish")
        restart = nvidia
        if nvidia:
            detect.nvidia_desktop_post_installation_hook()
        if any(name in ON_INSTALL_MEDIA for name in packages):
            restart = restart or not reload_broadcom()
        emit("progress", percent=100)
        return True, restart, packages, ""
    finally:
        if media and shutil.which(REMOVE_MEDIA):
            subprocess.run([REMOVE_MEDIA], env=ENV, check=False, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)


def main(argv: list[str] | None = None) -> int:
    try:
        command, targets = parse_args(sys.argv[1:] if argv is None else argv)
    except UsageError as exc:
        print(exc, file=sys.stderr)
        return EXIT_USAGE
    if os.geteuid() != 0:
        print("caramos-driver-check-helper must run as root (through pkexec)", file=sys.stderr)
        return EXIT_USAGE
    with open_lock(LOCK_FILE) as lock:
        try:
            # A printer plugged in during an install or a removal is set up once that is over.
            fcntl.flock(lock, fcntl.LOCK_EX if command == "setup" else fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            emit("done", ok=False, restart=False, packages=[], error="busy")
            return EXIT_FAILED
        if command == "setup":
            return EXIT_OK if canon_capt.setup(emit) else EXIT_FAILED
        if command == "remove":
            removed, error = canon_capt.remove(emit, run_apt)
            emit("done", ok=removed, restart=False, packages=list(canon_capt.PACKAGES) if removed else [],
                 error=error)
            return EXIT_OK if removed else EXIT_FAILED
        try:
            if canon_capt.is_target(targets[0]):
                ok, restart, packages, error = canon_capt.install(targets, emit, run_apt, online)
            else:
                ok, restart, packages, error = install(targets)
        except Refused as exc:
            emit("log", line=str(exc))
            ok, restart, packages, error = False, False, [], "refused"
        except Exception as exc:   # noqa: BLE001 - report anything to the window instead of a traceback
            emit("log", line=f"{type(exc).__name__}: {exc}")
            ok, restart, packages, error = False, False, [], "internal"
    emit("done", ok=ok, restart=restart, packages=packages, error=error)
    return EXIT_OK if ok else EXIT_FAILED
