"""The Ubuntu series that CaramOS is built for, and the names that go with each: the one table of them.

    22.3 zena   is made of  24.04 noble      CaramOS 1.x
    27   adrien is made of  26.04 resolute   CaramOS 2.x

Every other place takes the names from here: the check that this is a CaramOS (release.py), the identity files
(caramos_ota_update/version_metadata.py), which migrations a computer is offered (caramos_ota_update/registry.py), the
kernel's packages (system_update_plan.py), the update source (debian/rules) and the tools of a release (tools/release,
tools/ppa-packages.py). A new Mint point release of the same series (22.4) changes its row; a new series adds one.

A computer says itself which series it is (here()). A package says it in its changelog: debian/rules asks

    python3 -IB series.py ppa_suite resolute

Standard library only, and nothing of caramos_ota: the tools load this file by its path.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass(frozen=True)
class Series:
    ubuntu: str           # the codename: UBUNTU_CODENAME, a manifest's "codename", the distribution of a changelog
    mint_name: str        # CARAMOS_BASE in os-release
    mint: str             # Mint's codename: its tools and its archive go by it, so it must be the real one
    caramos: str          # the first number of the CaramOS releases on this series
    ppa_suite: str
    kernel: str           # the kernel's packages that an update follows: linux-<kernel>, linux-image-<kernel>, ...
    version_suffix: str   # what a build of one of our own packages has at the end of its number
    migrations: bool      # CaramOS 1.x is here: updated by migrations, then handed over to the packages


# Oldest first. mint: with "wilma" (22.0) instead of "zena" mintreport offered every computer an upgrade that removes
# power-profiles-daemon, and mintsources reads /usr/share/mintsources/<codename>/. version_suffix: README.md of
# tools/release has the rule and its examples. kernel: the one place that says which kernel of Ubuntu CaramOS follows. The
# ISO's build puts that list into the image of Mint 27 (step_kernel in scripts/packages.sh), and the system update follows
# it. Ubuntu 26.04 has 7.3 only in the -edge list so far; from the day generic-hwe-26.04 has it too, 2.x follows that one.
ALL = (
    Series(ubuntu="noble", mint_name="Linux Mint 22.3", mint="zena", caramos="1", ppa_suite="noble",
           kernel="generic-hwe-24.04", version_suffix="", migrations=True),
    Series(ubuntu="resolute", mint_name="Linux Mint 27", mint="adrien", caramos="2", ppa_suite="resolute",
           kernel="generic-hwe-26.04-edge", version_suffix="+26.04.1", migrations=False),
)
BY_UBUNTU = {series.ubuntu: series for series in ALL}

# Where a computer says its series, relative to its root. The first one is Mint's own file once caramos-branding has
# diverted it: it changes when Mint's packages do, while the names CaramOS wrote stay the old ones until they are
# written again. CaramOS's own record comes last.
OS_RELEASE = "usr/lib/os-release"
RECORDS = (f"{OS_RELEASE}.distrib", OS_RELEASE, "etc/caramos-release")


def here(root: Path = Path("/")) -> Series:
    """The series of the computer under `root`. One that names none of ours is taken for the oldest, as every CaramOS
    was before there were two."""

    for record in RECORDS:
        path = Path(root) / record
        try:
            # A link in a fake root can lead to the real computer's file.
            text = "" if path.is_symlink() else path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "UBUNTU_CODENAME" and value.strip().strip("\"'") in BY_UBUNTU:
                return BY_UBUNTU[value.strip().strip("\"'")]
    return ALL[0]


def of_release(number: str) -> Series | None:
    """The series of a CaramOS release, by its first number: 1.7.0.1 is noble's, 2.0.0 resolute's."""

    return next((row for row in ALL if row.caramos == str(number).split(".")[0]), None)


def is_first(series: Series) -> bool:
    """The series that is meant where none is named: by a Makefile without SERIES=, a changelog that says UNRELEASED,
    ppa.py without its last word. Nothing that is made for a newer one is built for it."""

    return series == ALL[0]


def may_have_nothing_yet(series: Series) -> bool:
    """Launchpad makes the suite of a series with the first upload for it, and that of the first one has had packages
    for years: no index there is no answer, never an empty one."""

    return not is_first(series)


def main(argv: list[str]) -> int:
    """`series.py FIELD UBUNTU`: one name out of the table, for debian/rules and shell scripts."""

    if len(argv) != 2 or argv[0] not in {field.name for field in fields(Series)}:
        print("usage: series.py FIELD UBUNTU", file=sys.stderr)
        return 2
    if argv[1] not in BY_UBUNTU:
        print(f"series.py: CaramOS is not built for {argv[1]!r}, only for {', '.join(BY_UBUNTU)}", file=sys.stderr)
        return 1
    print(getattr(BY_UBUNTU[argv[1]], argv[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
