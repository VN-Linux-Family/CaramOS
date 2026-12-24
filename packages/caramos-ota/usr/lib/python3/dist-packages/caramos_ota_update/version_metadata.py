"""What the files with CaramOS's name and release say (caramos_ota_update.identity writes them).

The names of Ubuntu and Mint in them are those of the computer's series (caramos_ota.series), `on`: by default the
series of the computer this runs on.
"""

from __future__ import annotations

import re
from pathlib import Path

from caramos_ota import series
from caramos_ota.series import Series

_VERSION_RE = re.compile(r"^\d+(?:\.\d+){1,3}(?:[-+~][A-Za-z0-9.+:~_-]+)?$")


# The names of the Mint release that 1.x is built on, for the migration that wrote them (fix_mint_base_codename).
MINT_BASE_NAME = series.ALL[0].mint_name
MINT_BASE_CODENAME = series.ALL[0].mint


# What a person reads in place of "CaramOS 2.0.0 Cinnamon" on the image that the owner looks at. Only branch
# caramos-2.0-demo has it: the release of 2.0.0 takes this name out again.
PREVIEW = {"2.0.0": "CaramOS 2.0 (bản xem thử)"}


def full_name(version: str, edition: str) -> str:
    """The system's name in full, for people."""

    return PREVIEW.get(version, f"CaramOS {version} {edition}")


def edition_name(desktop: str | None = None) -> str:
    """The edition in CaramOS's names ("CaramOS 1.4.0 Xfce"): Xfce on the Xfce edition, Cinnamon otherwise."""

    from .desktop import XFCE, current_desktop

    return "Xfce" if (current_desktop() if desktop is None else desktop) == XFCE else "Cinnamon"


class VersionMetadataError(ValueError):
    """Raised when version metadata input is unsafe or invalid."""


def validate_version(version: str) -> str:
    """Validate a CaramOS version string and return it unchanged."""

    if not _VERSION_RE.fullmatch(version):
        raise VersionMetadataError(f"invalid CaramOS version: {version!r}")
    return version


def caramos_release_content(version: str, on: Series | None = None) -> str:
    """Return /etc/caramos-release content for a stable CaramOS release."""

    version = validate_version(version)
    on = on or series.here()
    return (
        'NAME="CaramOS"\n'
        f'VERSION="{version}"\n'
        'CHANNEL="stable"\n'
        f'UBUNTU_CODENAME="{on.ubuntu}"\n'
    )


def os_release_content(version: str, edition: str | None = None, on: Series | None = None) -> str:
    """Return /etc/os-release content for CaramOS (Cinnamon or Xfce edition)."""

    version = validate_version(version)
    edition = edition or edition_name()
    on = on or series.here()
    return (
        'NAME="CaramOS"\n'
        f'VERSION="{version}"\n'
        'ID=caramos\n'
        'ID_LIKE="ubuntu debian linuxmint"\n'
        f'PRETTY_NAME="{full_name(version, edition)}"\n'
        f'VERSION_ID="{version}"\n'
        'HOME_URL="https://github.com/VN-Linux-Family/CaramOS"\n'
        'SUPPORT_URL="https://github.com/VN-Linux-Family/CaramOS/issues"\n'
        'BUG_REPORT_URL="https://github.com/VN-Linux-Family/CaramOS/issues"\n'
        'PRIVACY_POLICY_URL="https://github.com/VN-Linux-Family/CaramOS"\n'
        f'VERSION_CODENAME={on.mint}\n'
        f'UBUNTU_CODENAME={on.ubuntu}\n'
        f'CARAMOS_BASE="{on.mint_name}"\n'
    )


def lsb_release_content(version: str, edition: str | None = None, on: Series | None = None) -> str:
    """Return /etc/lsb-release content for CaramOS."""

    version = validate_version(version)
    edition = edition or edition_name()
    on = on or series.here()
    return (
        'DISTRIB_ID=CaramOS\n'
        f'DISTRIB_RELEASE={version}\n'
        f'DISTRIB_CODENAME={on.mint}\n'
        f'DISTRIB_DESCRIPTION="{full_name(version, edition)}"\n'
    )


def linuxmint_info_content(version: str, edition: str | None = None, on: Series | None = None) -> str:
    """Return /etc/linuxmint/info content expected by Mint tools."""

    version = validate_version(version)
    edition = edition or edition_name()
    on = on or series.here()
    return (
        f'RELEASE={version}\n'
        f'CODENAME={on.mint}\n'
        f'EDITION="{edition}"\n'
        f'DESCRIPTION="{full_name(version, edition)}"\n'
        'DESKTOP=Gnome\n'
        'TOOLKIT=GTK\n'
        'NEW_FEATURES_URL=https://caramos.org/\n'
        'RELEASE_NOTES_URL=https://caramos.org/\n'
        'USER_GUIDE_URL=https://caramos.org/\n'
        f'GRUB_TITLE=CaramOS {version} {edition}\n'
    )


def issue_content(version: str) -> str:
    """Return /etc/issue content."""

    version = validate_version(version)
    return f"CaramOS {version} \\n \\l\n"


def issue_net_content(version: str) -> str:
    """Return /etc/issue.net content."""

    version = validate_version(version)
    return f"CaramOS {version}\n"


def version_metadata_files(version: str) -> dict[Path, str]:
    """Return every version metadata file that must be kept in sync."""

    version = validate_version(version)
    return {
        Path("/etc/caramos-release"): caramos_release_content(version),
        Path("/etc/os-release"): os_release_content(version),
        Path("/etc/lsb-release"): lsb_release_content(version),
        Path("/etc/linuxmint/info"): linuxmint_info_content(version),
        Path("/etc/issue"): issue_content(version),
        Path("/etc/issue.net"): issue_net_content(version),
    }


def write_version_metadata(version: str, *, dry_run: bool = False) -> list[Path]:
    """Write all CaramOS version metadata files and return changed paths.

    The identity writer picks its mode by itself: through base-files' /etc/os-release symlink on a 1.x machine, into
    /etc/caramos/identity once caramos-branding has diverted the files (caramos_ota_update.identity).
    """

    from .identity import write_identity

    return write_identity(version, dry_run=dry_run)
