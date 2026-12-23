"""The files by which support.sh tells one computer from another, for the tests.

The texts are those of the packages mint-info-<edition> (/etc/linuxmint/info) and base-files (/usr/lib/os-release, to
which /etc/os-release is a link) of each release, read in Mint's repository on 23/12/2026. Those of 20.3 differ from the
form below in ID_LIKE and two web addresses, which nobody here reads. Two releases are made up: 22.0, which is how Mint
22 could write its own number, and 22.4, the next one.
"""

from __future__ import annotations

from pathlib import Path

# Release -> its codename and the Ubuntu release below it.
RELEASES = {
    "20.3": ("una", "focal"),
    "21.3": ("virginia", "jammy"),
    "22": ("wilma", "noble"),
    "22.0": ("wilma", "noble"),
    "22.1": ("xia", "noble"),
    "22.2": ("zara", "noble"),
    "22.3": ("zena", "noble"),
    "22.4": ("zoe", "noble"),
    "27": ("adrien", "resolute"),
}
# What CaramOS 1.7 converts (design 4.6).
SUPPORTED = ("22", "22.0", "22.1", "22.2", "22.3")
EDITIONS = ("Cinnamon", "Xfce")

INFO = """\
RELEASE={release}
CODENAME={codename}
EDITION="{edition}"
DESCRIPTION="Linux Mint {release} {title}"
DESKTOP=Gnome
TOOLKIT=GTK
NEW_FEATURES_URL=https://www.linuxmint.com/rel_{codename}_whatsnew.php
RELEASE_NOTES_URL=https://www.linuxmint.com/rel_{codename}.php
USER_GUIDE_URL=https://www.linuxmint.com/documentation.php
GRUB_TITLE=Linux Mint {release} {edition}
"""
OS_RELEASE = """\
NAME="Linux Mint"
VERSION="{release} ({title})"
ID=linuxmint
ID_LIKE="ubuntu debian"
PRETTY_NAME="Linux Mint {release}"
VERSION_ID="{release}"
HOME_URL="https://www.linuxmint.com/"
SUPPORT_URL="https://forums.linuxmint.com/"
BUG_REPORT_URL="http://linuxmint-troubleshooting-guide.readthedocs.io/en/latest/"
PRIVACY_POLICY_URL="https://www.linuxmint.com/"
VERSION_CODENAME={codename}
UBUNTU_CODENAME={base}
"""
LMDE_INFO = """\
RELEASE=7
CODENAME=gigi
EDITION="Cinnamon"
DESCRIPTION="LMDE 7 Gigi"
DESKTOP=Gnome
TOOLKIT=GTK
NEW_FEATURES_URL=None
RELEASE_NOTES_URL=https://www.linuxmint.com/rel_gigi.php
USER_GUIDE_URL=https://linuxmint-user-guide.readthedocs.io
GRUB_TITLE=LMDE 7 Gigi
"""
LMDE_OS_RELEASE = """\
PRETTY_NAME="LMDE 7 (gigi)"
NAME="LMDE"
VERSION_ID="7"
VERSION="7 (gigi)"
VERSION_CODENAME=gigi
ID=linuxmint
HOME_URL="https://www.linuxmint.com/"
SUPPORT_URL="https://forums.linuxmint.com/"
BUG_REPORT_URL="http://linuxmint-troubleshooting-guide.readthedocs.io/en/latest/"
PRIVACY_POLICY_URL="https://www.linuxmint.com/"
ID_LIKE=debian
DEBIAN_CODENAME=trixie
DEBIAN_VERSION_FULL=13.0
"""
UBUNTU_OS_RELEASE = """\
PRETTY_NAME="Ubuntu 24.04.4 LTS"
NAME="Ubuntu"
VERSION_ID="24.04"
VERSION="24.04.4 LTS (Noble Numbat)"
VERSION_CODENAME=noble
ID=ubuntu
ID_LIKE=debian
HOME_URL="https://www.ubuntu.com/"
SUPPORT_URL="https://help.ubuntu.com/"
BUG_REPORT_URL="https://bugs.launchpad.net/ubuntu/"
PRIVACY_POLICY_URL="https://www.ubuntu.com/legal/terms-and-policies/privacy-policy"
UBUNTU_CODENAME=noble
LOGO=ubuntu-logo
"""


def _write(root: Path, info: str | None, os_release: str) -> None:
    for name in ("etc/linuxmint", "usr/lib"):
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "etc/linuxmint/info").unlink(missing_ok=True)
    if info is None:
        (root / "etc/linuxmint").rmdir()
    else:
        (root / "etc/linuxmint/info").write_text(info, encoding="utf-8")
    (root / "usr/lib/os-release").write_text(os_release, encoding="utf-8")
    link = root / "etc/os-release"
    if not link.is_symlink():
        link.symlink_to("../usr/lib/os-release")


def mint(root: Path, release: str = "22.3", edition: str = "Cinnamon") -> None:
    """Make the root that release and edition of Linux Mint, whatever it was."""
    codename, base = RELEASES[release]
    words = {"release": release, "codename": codename, "title": codename.title(), "edition": edition, "base": base}
    _write(root, INFO.format(**words), OS_RELEASE.format(**words))


def lmde(root: Path) -> None:
    _write(root, LMDE_INFO, LMDE_OS_RELEASE)


def ubuntu(root: Path) -> None:
    _write(root, None, UBUNTU_OS_RELEASE)
