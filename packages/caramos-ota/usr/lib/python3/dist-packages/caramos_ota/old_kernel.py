"""Gets a computer going again whose new kernel dpkg could not finish, because a DKMS driver does not build for it.

Up to 1.7.0 the background system update took such a kernel (dkms_trial keeps it away now). Since then dpkg --configure
-a fails at every run, apt ends with 100, and no system fix comes any more. Two files free the computer, and no driver
goes away:

SKIP     DKMS's own switch: a driver that does not build no longer fails the kernel's package. It stays as long as one
         does not build, because an update of the driver's package tries the new kernel again and would fail as well.
DEFAULT  the computer goes on starting the kernel it runs now, for which its drivers are built. Written before dpkg
         finishes the new kernel, whose script writes the boot menu: that menu has the old kernel as its default from
         the first moment on. Only when the running kernel uses such a driver.

look_again() takes both away once the drivers build for the newest kernel, or are gone. The new kernel is in the menu
under "Advanced options" all the time. When the entry of the old kernel is gone, GRUB starts the first one, as always.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

from . import dkms_trial
from .logging_utils import log_info, log_warn

ROOT = Path("/")
SKIP = "etc/dkms/no-autoinstall-errors"
DEFAULT = "etc/default/grub.d/90-caramos-old-kernel.cfg"
MENU = "boot/grub/grub.cfg"
OURS = "# CaramOS: "
SKIP_TEXT = (f"{OURS}a driver that does not build for the newest kernel does not stop the installation of software.\n"
             "# The system update deletes this file when every driver builds.\n")
# "linux-image-7.0.0-56-generic iF ": unpacked (U) or half configured (F).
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

    ids = re.findall(r"^\s*(menuentry|submenu)\s.*?\$menuentry_id_option '([A-Za-z0-9._+-]+)'", _read(MENU),
                     re.MULTILINE)
    submenu = ""
    for kind, name in ids:
        if kind == "submenu":
            submenu = name
        elif name.startswith(f"gnulinux-{release}-advanced-"):
            return f"{submenu}>{name}" if submenu else name
    return ""


def _own_default() -> bool:
    """Somebody chose what GRUB starts: another GRUB_DEFAULT than Ubuntu's 0. That is not overruled."""

    settings = ["etc/default/grub", *sorted(str(path.relative_to(ROOT)) for path in
                                            (ROOT / "etc/default/grub.d").glob("*.cfg"))]
    values = [value for path in settings if path != DEFAULT
              for value in re.findall(r"^\s*GRUB_DEFAULT=[\"']?([^\"'\s]*)", _read(path), re.MULTILINE)]
    return bool(values) and values[-1] != "0"


def kept() -> str:
    """The kernel that the computer goes on starting because of DEFAULT, or ""."""

    found = re.search(r"^# kernel: (\S+)$", _read(DEFAULT), re.MULTILINE)
    return found.group(1) if found else ""


def waiting_for() -> list[str]:
    """The drivers for which the old kernel is kept, for the Update Center."""

    found = re.search(r"^# drivers: (.+)$", _read(DEFAULT), re.MULTILINE)
    return found.group(1).split(", ") if found else []


def free(run: Run, *, running: str | None = None) -> bool:
    """After a dpkg --configure -a that failed: True when a kernel was left unfinished by a driver, and the files are
    there now, so that dpkg can be asked again. False changes nothing."""

    running = running or os.uname().release
    listed = run(["dpkg-query", "-W", "-f=${binary:Package} ${db:Status-Abbrev}\\n"])[1]
    releases = sorted(set(UNFINISHED.findall(listed)))
    drivers: dict[str, bool] = {}
    for release in releases:
        drivers |= dkms_trial.to_build(release, running, ROOT / "var/lib/dkms")
    if not drivers:
        return False       # another reason: nothing here helps
    used = sorted(name for name, in_use in drivers.items() if in_use)
    try:
        if used and running not in releases and not kept():
            entry = "" if _own_default() else menu_entry(running)
            if not entry:
                log_warn(f"Kernel {', '.join(releases)} is not finished because of {', '.join(used)}, and the boot "
                         f"menu cannot be told to go on with {running}: left as it is")
                return False
            _write(DEFAULT, f"{OURS}the newest kernel has no working driver yet for a device of this computer.\n"
                            f"# The system update deletes this file when it has.\n# kernel: {running}\n"
                            f"# drivers: {', '.join(used)}\nGRUB_DEFAULT='{entry}'\n")
        if not (ROOT / SKIP).exists():
            _write(SKIP, SKIP_TEXT)
    except OSError as error:
        log_warn(f"Kernel {', '.join(releases)} stays unfinished: {error}")
        return False
    log_warn(f"Kernel {', '.join(releases)} is finished without {', '.join(sorted(drivers))}"
             + (f"; this computer goes on starting {kept()}" if kept() else ""))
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


def look_again(run: Run) -> None:
    """At each system update, with a whole dpkg: the files of free() go when no driver needs them any more. DEFAULT goes
    when each driver that the kept kernel uses is built for the newest one, or its package is gone. Files of the same
    name that somebody else wrote stay."""

    release, skips = kept(), _read(SKIP).startswith(OURS)
    if not release and not skips:
        return
    newest = _newest()
    missing = dkms_trial.to_build(newest, release or os.uname().release, ROOT / "var/lib/dkms") if newest else {}
    if release and not any(missing.values()):
        setting = _read(DEFAULT)
        (ROOT / DEFAULT).unlink()
        code, output = run(["update-grub"])
        if code != 0:
            _write(DEFAULT, setting)       # the menu still has the old default: again at the next run
            log_warn(f"The boot menu keeps kernel {release}: update-grub failed (exit code {code}): {output[-300:]}")
            return
        log_info(f"Every driver works with kernel {newest}: the computer starts it from now on, not {release}")
    if skips and not missing:
        (ROOT / SKIP).unlink()
