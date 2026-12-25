"""Which of Ubuntu's kernels CaramOS 2 follows, for this package the one place that says so (LIST). caramos_ota/series.py has
the same name in the row of `resolute`, for the ISO and for the updates later: tests/test_kernel.py holds the two together,
for this package is built alone.

Ubuntu 26.04 has several lists of kernels: Mint asks for `linux-generic` (7.0), and a computer of 1.x has
`linux-generic-hwe-24.04`, which 26.04 leads to 7.0 as well. Both would come beside ours, with an initrd each, and with
the modules of NVIDIA for a kernel that never starts. So ours takes their place, as in the ISO of CaramOS 2. The kernel
itself that runs today stays."""

from __future__ import annotations

import re
from collections.abc import Iterable

LIST = "generic-hwe-26.04-edge"
META = f"linux-{LIST}"
ANY_LIST = r"generic(?:-hwe-\d\d\.\d\d)?(?:-edge)?"
# linux-generic, linux-image-generic-hwe-24.04, linux-headers-generic
LISTS = re.compile(rf"linux-(?:image-|headers-)?{ANY_LIST}")
# linux-modules-nvidia-580-open-generic-hwe-24.04: modules that Ubuntu has built for every kernel of a list. (Without a
# list a computer builds them itself, with DKMS.)
NVIDIA = re.compile(rf"(linux-modules-nvidia-\d+(?:-server)?(?:-open)?)-{ANY_LIST}")

SERIES = re.compile(r"\d+")
# Series that 24.04 has as an empty package leading to another one, and 26.04 does not have at all.
LEADS = {"525": "535", "575": "580"}


def comes(here: Iterable[str]) -> list[str]:
    """The list, and NVIDIA's modules for it where a computer has those of another one. Without them the new kernel would
    start without a driver for the screen."""
    return [META, *sorted({f"{SERIES.sub(lambda one: LEADS.get(one[0], one[0]), match[1])}-{LIST}" for name in here
                           if (match := NVIDIA.fullmatch(name))})]


def goes(here: Iterable[str]) -> list[str]:
    """What the names of comes() take the place of."""
    return sorted(name for name in here if (LISTS.fullmatch(name) or NVIDIA.fullmatch(name)) and not name.endswith(f"-{LIST}"))
