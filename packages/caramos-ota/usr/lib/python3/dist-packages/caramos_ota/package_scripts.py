"""Repairs to the scripts of outside packages that fail on a CaramOS computer.

WPS Office 12.1 (wps-office) looks up each user's Desktop and Templates folders, in its postinst and prerm, with

    export $(sed 's|$HOME|'"${FILENAME}"'|g' ${FILENAME}/.config/user-dirs.dirs | grep XDG_DESKTOP_DIR | grep -v '^#')

The command is not quoted, so a folder name with spaces falls apart into words. A Vietnamese account's Desktop is
"Màn hình nền": export fails ("`hình': not a valid identifier") and the script stops, as it runs under set -e.
Installing WPS left it half-configured, and every apt-get run after that tried to finish it and failed: the Update
Manager, App Center installs, an update that installs packages. Removing it failed the same way (ticket H-1252).

App Center 0.7.2 repairs the scripts before it installs or removes anything (its own package_scripts.py, the same
repair). A computer where WPS was left half-configured, by an older App Center or a package installed by hand, gets
mended by the OTA too: each check repairs the scripts and finishes the package (apt.mend_package_scripts).

Quoting the command keeps the name whole. The script takes the quotes off the value itself, as it did before.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

INFO_DIR = Path("/var/lib/dpkg/info")
PACKAGES = ("wps-office",)
SCRIPTS = ("preinst", "postinst", "prerm", "postrm")
UNQUOTED_EXPORT = re.compile(
    r"^([ \t]*)export \$\((sed [^\n]*/\.config/user-dirs\.dirs \| grep XDG_[A-Z]+_DIR \| grep -v '\^#')\)[ \t]*$",
    re.MULTILINE)


def repaired(text: str) -> str:
    """The script with the user folder lookups quoted; the same text when it has none."""

    return UNQUOTED_EXPORT.sub(r'\1export "$(\2)"', text)


def _write(path: Path, text: str) -> None:
    mode = path.stat().st_mode & 0o7777
    fd, staging = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(staging, mode)
        os.replace(staging, path)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def repair(info_dir: Path | None = None, packages: tuple[str, ...] = PACKAGES) -> list[Path]:
    """Repair the scripts dpkg keeps (INFO_DIR) for the packages; the scripts changed."""

    info_dir = INFO_DIR if info_dir is None else info_dir
    changed = []
    for package in packages:
        for script in SCRIPTS:
            path = info_dir / f"{package}.{script}"
            if path.is_symlink() or not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            fixed = repaired(text)
            if fixed != text:
                _write(path, fixed)
                changed.append(path)
    return changed
