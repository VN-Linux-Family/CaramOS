"""Shared helpers for updating CaramOS version metadata files."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_VERSION_RE = re.compile(r"^\d+(?:\.\d+){1,3}(?:[-+~][A-Za-z0-9.+:~_-]+)?$")


@dataclass(frozen=True)
class MintBase:
    """The Linux Mint release CaramOS is built on, for one Ubuntu base."""

    name: str
    codename: str


# caramos-ota's own table of Mint's fields, by Ubuntu base (design 4.1.1): the identity files take CODENAME and
# CARAMOS_BASE from here, never from the files caramos-branding diverts. Every CaramOS ISO so far is Mint 22.3 "zena"
# (APT suite zena). Mint tools key off this codename, so it must be the real base, not just any Mint 22 codename:
# - mintreport offers "Upgrade to ..." when /usr/share/mint-upgrade-info/<codename>/ exists; with the
#   old value "wilma" (Mint 22.0) every CaramOS install was offered a bogus upgrade whose removals
#   include power-profiles-daemon;
# - mintsources (add-apt-repository, Software Sources) reads VERSION_CODENAME and
#   /usr/share/mintsources/<codename>/mintsources.conf; zena maps to base_codename=noble like wilma
#   did, so the add-apt-repository fix from 1.0.5 still holds, and the Mint repo stays zena.
# When CaramOS moves machines to a new Mint point release, the same caramos-ota release changes the entry; a new
# Ubuntu base (2.0) adds one.
MINT_BASES: dict[str, MintBase] = {"noble": MintBase("Linux Mint 22.3", "zena")}


def ubuntu_codename() -> str:
    """The Ubuntu base of this CaramOS: the one place that names it (G3, TC-PKG-12)."""

    return "noble"


def mint_base() -> MintBase:
    """The Mint release of this CaramOS's Ubuntu base."""

    return MINT_BASES[ubuntu_codename()]


# Kept for the callers from before the table (the fix_mint_base_codename migration, tests).
MINT_BASE_NAME = mint_base().name
MINT_BASE_CODENAME = mint_base().codename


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


def caramos_release_content(version: str) -> str:
    """Return /etc/caramos-release content for a stable CaramOS release."""

    version = validate_version(version)
    return (
        'NAME="CaramOS"\n'
        f'VERSION="{version}"\n'
        'CHANNEL="stable"\n'
        f'UBUNTU_CODENAME="{ubuntu_codename()}"\n'
    )


def os_release_content(version: str, edition: str | None = None) -> str:
    """Return /etc/os-release content for CaramOS (Cinnamon or Xfce edition)."""

    version = validate_version(version)
    edition = edition or edition_name()
    base = mint_base()
    return (
        'NAME="CaramOS"\n'
        f'VERSION="{version}"\n'
        'ID=caramos\n'
        'ID_LIKE="ubuntu debian linuxmint"\n'
        f'PRETTY_NAME="CaramOS {version} {edition}"\n'
        f'VERSION_ID="{version}"\n'
        'HOME_URL="https://github.com/VN-Linux-Family/CaramOS"\n'
        'SUPPORT_URL="https://github.com/VN-Linux-Family/CaramOS/issues"\n'
        'BUG_REPORT_URL="https://github.com/VN-Linux-Family/CaramOS/issues"\n'
        'PRIVACY_POLICY_URL="https://github.com/VN-Linux-Family/CaramOS"\n'
        f'VERSION_CODENAME={base.codename}\n'
        f'UBUNTU_CODENAME={ubuntu_codename()}\n'
        f'CARAMOS_BASE="{base.name}"\n'
    )


def lsb_release_content(version: str, edition: str | None = None) -> str:
    """Return /etc/lsb-release content for CaramOS."""

    version = validate_version(version)
    edition = edition or edition_name()
    return (
        'DISTRIB_ID=CaramOS\n'
        f'DISTRIB_RELEASE={version}\n'
        f'DISTRIB_CODENAME={mint_base().codename}\n'
        f'DISTRIB_DESCRIPTION="CaramOS {version} {edition}"\n'
    )


def linuxmint_info_content(version: str, edition: str | None = None) -> str:
    """Return /etc/linuxmint/info content expected by Mint tools."""

    version = validate_version(version)
    edition = edition or edition_name()
    return (
        f'RELEASE={version}\n'
        f'CODENAME={mint_base().codename}\n'
        f'EDITION="{edition}"\n'
        f'DESCRIPTION="CaramOS {version} {edition}"\n'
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
