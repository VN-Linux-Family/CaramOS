"""Gets a computer going again whose new kernel dpkg could not finish, because a DKMS driver does not build for it.

Up to 1.7.0 the background system update took such a kernel (dkms_trial keeps it away now). Since then dpkg --configure
-a fails at every run, apt ends with 100, and no system fix comes any more. Two files free the computer, and no driver
goes away:

SKIP     DKMS's own switch: a driver that does not build no longer fails the kernel's package. It stays as long as one
         does not build, because an update of the driver's package tries the new kernel again and would fail as well.
DEFAULT  the computer goes on starting the kernel it runs now, for which its drivers are built. Written before dpkg
         finishes the new kernel, whose script writes the boot menu: that menu has the old kernel as its default from
         the first moment on. Only when the running kernel uses such a driver. What a person chose to start (another
         system, the last one), before or later, stands: only the kernel behind the menu's first line is the old one.

The package of a driver itself can be what dpkg cannot finish: a new version that does not build for the kernels that are
here, brought by another program (the system update tries it first). SKIP is the way out of that too.

look_again() takes both away once the drivers build for the newest kernel, or are gone. The new kernel is in the menu
under "Advanced options" all the time. When the entry of the old kernel is gone, GRUB starts the first one, as always.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from . import dkms_trial
from .logging_utils import log_info, log_warn

ROOT = Path("/")
SKIP = "etc/dkms/no-autoinstall-errors"
DEFAULT = "etc/default/grub.d/zz-caramos-old-kernel.cfg"   # the last one: a GRUB_DEFAULT=0 in a 99-....cfg would win
GOING = f"{DEFAULT}.going"   # DEFAULT while look_again() writes the menu without it: GRUB reads *.cfg only
MENU = "boot/grub/grub.cfg"
OURS = "# CaramOS: "
SKIP_TEXT = (f"{OURS}a driver that does not build for the newest kernel does not stop the installation of software.\n"
             "# The system update deletes this file when every driver builds.\n")
# "linux-image-7.0.0-56-generic iF ": unpacked (U) or half configured (F).
UNFINISHED_PACKAGE = re.compile(r"^(\S+) .[UF]", re.MULTILINE)
DKMS_SOURCE = re.compile(r"^/usr/src/[^/]+/dkms\.conf$", re.MULTILINE)
UNFINISHED = re.compile(r"^linux-(?:image-(?:unsigned-)?|headers-)(\d\S*-\d+-\S+) .[UF]", re.MULTILINE)
Run = Callable[[list[str]], tuple[int, str]]


def _read(path: str) -> str:
    try:
        return (ROOT / path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _write(path: str, text: str) -> None:
    """On the disk before anything goes on: a boot menu may be written right after it."""

    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_name(f".{target.name}.new")    # grub-mkconfig reads *.cfg, and no name with a dot in front
    with staging.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    staging.chmod(0o644)
    os.replace(staging, target)


def menu_entry(release: str) -> str:
    """What GRUB_DEFAULT has to say for that kernel, from the ids of the menu that is there; "" when it is not in it."""

    # A bracket at the beginning of a line closes the submenu: what is in it is indented.
    ids = re.findall(r"^(?:\s*(menuentry|submenu)\s.*?\$menuentry_id_option '([A-Za-z0-9._+-]+)'|\})", _read(MENU),
                     re.MULTILINE)
    submenu = ""
    for kind, name in ids:
        if not kind:
            submenu = ""
        elif kind == "submenu":
            submenu = name
        elif name.startswith(f"gnulinux-{release}-advanced-"):
            return f"{submenu}>{name}" if submenu else name
    return ""


def _own_default() -> str:
    """What somebody chose GRUB to start, when it is another GRUB_DEFAULT than Ubuntu's 0. That is not overruled."""

    settings = ["etc/default/grub", *sorted(str(path.relative_to(ROOT)) for path in
                                            (ROOT / "etc/default/grub.d").glob("*.cfg"))]
    values = [value for path in settings if path != DEFAULT
              for value in re.findall(r"^\s*GRUB_DEFAULT=(?:\"([^\"\n]*)|'([^'\n]*)|(\S*))", _read(path), re.MULTILINE)]
    last = "".join(values[-1]) if values else "0"
    return "" if last == "0" else last


def _kernel_can_go_first(own: str) -> bool:
    """GRUB_TOP_LEVEL puts a kernel first without a change of what `own` means. A number inside the submenu is that of
    another kernel then."""

    return "GRUB_TOP_LEVEL" in _read("etc/grub.d/10_linux") and not re.search(r">\s*[1-9]\d*$", own)


def skips() -> bool:
    """DKMS lets packages in whose driver does not build."""

    return (ROOT / SKIP).exists()


def _unfinished_driver(listed: str) -> bool:
    """dpkg left a package unfinished that brings the source of a driver for DKMS."""

    return any(DKMS_SOURCE.search(_read(f"var/lib/dpkg/info/{name}.list")) for name in UNFINISHED_PACKAGE.findall(listed))


def kept() -> str:
    """The kernel that the computer goes on starting because of DEFAULT, or ""."""

    found = re.search(r"^# kernel: (\S+)$", _read(DEFAULT), re.MULTILINE)
    return found.group(1) if found else ""


def waiting_for() -> list[str]:
    """The drivers for which the old kernel is kept, for the Update Center."""

    found = re.search(r"^# drivers: (.+)$", _read(DEFAULT), re.MULTILINE)
    return found.group(1).split(", ") if found else []


def free(run: Run, *, running: str | None = None) -> bool:
    """After a dpkg --configure -a that failed: True when a kernel, or the driver's own package, was left unfinished by a
    driver, and the files are there now, so that dpkg can be asked again. False changes nothing."""

    running = running or os.uname().release
    listed = run(["dpkg-query", "-W", "-f=${binary:Package} ${db:Status-Abbrev}\\n"])[1]
    releases = sorted(set(UNFINISHED.findall(listed)))
    only_the_driver = not releases and _unfinished_driver(listed)
    if only_the_driver:
        releases = sorted({running, _newest() or running})   # what the package's script builds for
    drivers: set[str] = set()
    in_use: set[str] = set()    # built for the kernel that runs, and not for one that would start instead
    for release in releases:
        found = dkms_trial.to_build(release, running, ROOT / "var/lib/dkms")
        drivers |= set(found)
        in_use |= {name for name, uses in found.items() if uses and release != running}
    if not drivers:
        return False       # another reason: nothing here helps
    used = sorted(in_use)
    what = "The package of a driver" if only_the_driver else f"Kernel {', '.join(releases)}"
    try:
        if used and not kept():
            own, entry = _own_default(), menu_entry(running)
            if not entry or own and not _kernel_can_go_first(own):
                log_warn(f"{what} is not finished because of {', '.join(used)}, and the boot "
                         f"menu cannot be told to go on with {running}: left as it is")
                return False
            _write(DEFAULT, _default_text(running, used, entry))
            if only_the_driver:     # else the script of the kernel does it
                code, output = _write_menu(run)
                if code != 0:
                    (ROOT / DEFAULT).unlink()
                    log_warn(f"The boot menu starts the newest kernel, without {', '.join(used)}: update-grub failed "
                             f"(exit code {code}): {output[-300:]}")
        if not skips():
            _write(SKIP, SKIP_TEXT)
    except OSError as error:
        log_warn(f"{what} stays unfinished: {error}")
        return False
    log_warn(f"{what} is finished without {', '.join(sorted(drivers))}"
             + (f"; this computer goes on starting {kept()}" if kept() else ""))
    return True


def _default_text(running: str, used: list[str], entry: str) -> str:
    return (f"{OURS}the newest kernel has no working driver yet for a device of this computer.\n"
            f"# The system update deletes this file when it has.\n# kernel: {running}\n"
            f"# drivers: {', '.join(used)}\n"
            "# What somebody chose to start stands, also when they choose it later.\n"
            f"GRUB_TOP_LEVEL='/boot/vmlinuz-{running}'\n"
            f"[ \"${{GRUB_DEFAULT:-0}}\" != 0 ] || GRUB_DEFAULT='{entry}'\n")


def _only_for_some_kernels(module: str) -> bool:
    """The driver's own dkms.conf rules out kernels (BUILD_EXCLUSIVE_*): that it is not built for one is then no fault,
    and a newer kernel may bring the driver itself."""

    return bool(re.search(r"^\s*BUILD_EXCLUSIVE_", _read(f"var/lib/dkms/{module}/source/dkms.conf"), re.MULTILINE))


def hold(run: Run, *, running: str | None = None) -> bool:
    """With a whole dpkg: the newest kernel is installed, but a driver that the running kernel uses is not built for it.
    So it is after `RELEASE_UPGRADE_IN_PROGRESS=1 dpkg --configure -a` by hand, which finishes the kernel without the
    driver (UP-3 of batch 1). The computer goes on starting the running kernel, as free() has it, until look_again()
    sees the driver built. Only before the computer was started with the newest kernel: then the driver is not there
    already, and this does not choose another kernel for the person. True when the boot menu was written so."""

    running = running or os.uname().release
    newest = _newest()
    if kept() or not newest or newest == running or not (ROOT / f"boot/initrd.img-{newest}").exists():
        return False
    used = sorted(name for name, uses in dkms_trial.to_build(newest, running, ROOT / "var/lib/dkms").items()
                  if uses and not _only_for_some_kernels(name))
    if not used:
        return False
    own, entry = _own_default(), menu_entry(running)
    if not entry or own and not _kernel_can_go_first(own):
        log_warn(f"Kernel {newest} has no {', '.join(used)}, and the boot menu cannot be told to go on with {running}: "
                 "left as it is")
        return False
    try:
        _write(DEFAULT, _default_text(running, used, entry))
    except OSError as error:
        log_warn(f"Kernel {newest} has no {', '.join(used)}; the boot menu stays as it is: {error}")
        return False
    code, output = _write_menu(run)
    if code != 0:
        (ROOT / DEFAULT).unlink(missing_ok=True)
        log_warn(f"Kernel {newest} has no {', '.join(used)}, and update-grub failed (exit code {code}): {output[-300:]}")
        return False
    log_warn(f"Kernel {newest} was finished without {', '.join(used)}; this computer goes on starting {running}")
    return True


def _newest() -> str:
    """The newest kernel in /boot, by dpkg's order of versions as GRUB sorts them."""

    newest = ""
    for path in (ROOT / "boot").glob("vmlinuz-*"):
        release = path.name.removeprefix("vmlinuz-")
        compare = ["dpkg", "--compare-versions", release, "gt", newest]
        if not newest or subprocess.run(compare, check=False).returncode == 0:
            newest = release
    return newest


def _write_menu(run: Run) -> tuple[int, str]:
    """update-grub, but the menu changes with a rename: update-grub writes over the one in use, and a power cut or a
    full /boot at that moment leaves half a menu, with which the computer stops at GRUB's prompt (as caramos-desktop's
    lib/boot.sh)."""

    menu = (ROOT / MENU).resolve()
    new = menu.with_name(f"{menu.name}.caramos-new")
    new.unlink(missing_ok=True)
    try:
        code, output = run(["update-grub", "-o", str(new)])
        if code == 0 and new.exists():         # a person's own update-grub that takes no -o has written the menu itself
            if not new.stat().st_size:
                return 1, "the new menu is empty"
            shutil.copymode(menu, new)
            with new.open("rb") as handle:
                os.fsync(handle.fileno())
            os.replace(new, menu)
        return code, output
    except OSError as error:
        return 1, str(error)
    finally:
        new.unlink(missing_ok=True)
        new.with_name(f"{new.name}.new").unlink(missing_ok=True)


def look_again(run: Run, *, running: str | None = None) -> None:
    """At each system update, with a whole dpkg: the files of free() go when no driver needs them any more. DEFAULT goes
    when each driver that the kept kernel uses is built for the newest one, or its package is gone, and also when the
    person started the newest kernel by hand (under "Advanced options"): that choice stands from then on, as hold()
    never chooses another kernel for a computer that runs the newest. Files of the same name that somebody else wrote
    stay."""

    if (ROOT / GOING).exists() and not (ROOT / DEFAULT).exists():
        os.replace(ROOT / GOING, ROOT / DEFAULT)     # cut before the menu was written: it still has the old default
    release, skips = kept(), _read(SKIP).startswith(OURS)
    if not release and not skips:
        return
    newest = _newest()
    missing = dkms_trial.to_build(newest, release or os.uname().release, ROOT / "var/lib/dkms") if newest else {}
    if release and newest and not (ROOT / f"boot/initrd.img-{newest}").exists():
        log_warn(f"The boot menu keeps kernel {release}: {newest} has no initrd")   # it would not find its own disk
        return
    chosen = bool(release) and newest != release and newest == (running or os.uname().release)
    if release and (not any(missing.values()) or chosen):
        os.replace(ROOT / DEFAULT, ROOT / GOING)
        code, output = _write_menu(run)
        if code != 0:
            os.replace(ROOT / GOING, ROOT / DEFAULT)       # the menu still has the old default: again at the next run
            log_warn(f"The boot menu keeps kernel {release}: update-grub failed (exit code {code}): {output[-300:]}")
            return
        (ROOT / GOING).unlink(missing_ok=True)
        if any(missing.values()):
            log_info(f"Kernel {newest} was started by hand without {', '.join(sorted(missing))}: the computer starts it "
                     f"from now on, not {release}")
        else:
            log_info(f"Every driver works with kernel {newest}: the computer starts it from now on, not {release}")
    if skips and not missing:
        (ROOT / SKIP).unlink()
