"""Drivers whose package has another name in the new release. apt does not know that the one does the work of the other: it
would leave a Wi-Fi card without a module, or a printer with libraries that get no more fixes."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence

# Broadcom's Wi-Fi driver. Ubuntu 26.04 only has the second one, and CaramOS's build of it is for the kernel of CaramOS 2.
SUCCESSORS = {"bcmwl-kernel-source": "broadcom-sta-dkms"}
# Canon's CAPT driver brings 32-bit programs that need two libraries of Ubuntu 24.04. On CaramOS 2 they are in a package of
# ours, in a folder that nothing else looks into (packages/caramos-canon-capt-libs), and the old ones have no source.
CANON, CANON_LIBRARIES, OLD_LIBRARIES = "cndrvcups-common", "caramos-canon-capt-libs", ("libxml2", "libicu74")
# What Driver Check installed from Canon's own files. It goes on with those libraries, and there is no newer one to look for.
CANON_FILES = (CANON, "cndrvcups-capt")
I386 = ":i386"


def comes(here: Collection[str]) -> list[str]:
    """What the drivers of this computer need of the new release."""
    return [*(new for old, new in SUCCESSORS.items() if old in here), *([CANON_LIBRARIES] if CANON in here else [])]


def goes(here: Collection[str], offered: Collection[str], depends: Mapping[str, Sequence[str]]) -> list[str]:
    """What the packages of comes() take the place of, for those that a source has (`offered`). `depends`: of each installed
    package what it asks for. A library that another 32-bit program asks for stays."""
    found = [old for old, new in SUCCESSORS.items() if old in here and new in offered]
    if CANON not in here or CANON_LIBRARIES not in offered:
        return found
    old = [f"{name}{I386}" for name in OLD_LIBRARIES if f"{name}{I386}" in here]
    asked = {word for name, words in depends.items() if name.endswith(I386) and name not in old
             for part in re.split("[,|]", " ".join(words)) if part.strip() for word in [part.split()[0].partition(":")[0]]}
    return found if asked & set(OLD_LIBRARIES) else [*found, *old]
