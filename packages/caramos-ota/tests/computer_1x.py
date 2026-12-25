"""A test about a CaramOS 1.x computer, run on any series.

Migrations, the ledger and the handover are for CaramOS 1.x on noble only. The tests of them say so in one line:

    from computer_1x import on_noble as setUpModule

From then on the computer under "/" is a noble one for this file, also where the tests run on resolute. A made-up
computer under a root of its own still says itself what it is, and is a noble one if it says nothing.

A test about what the caramos-ota of 1.x does there (the offer of CaramOS 2, the wait for it) says so too, with
caramos_ota_of_1x(): one source serves both series, and from 2.0.0 on its own number is one of 2.x.
"""

import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import release, series, system_update_apt, system_update_plan

NOBLE = series.BY_UBUNTU["noble"]
_base = series.base


def base(root: Path = Path("/")) -> series.Series:
    return NOBLE if Path(root) == Path("/") else _base(root)


def on_noble() -> None:
    kernel = {f"{kind}-{NOBLE.kernel}" for kind in ("linux", "linux-image", "linux-headers")}
    for module, name, value in ((series, "base", base), (system_update_plan, "KERNEL_NAMES", frozenset(kernel)),
                                (system_update_apt, "KERNEL_META", f"linux-image-{NOBLE.kernel}")):
        # Not patch.start(): a test's mock.patch.stopall() would end it.
        unittest.enterModuleContext(mock.patch.object(module, name, value))


def caramos_ota_of_1x():
    """A patch: the caramos-ota under test is one of 1.x, made for noble, as on the computers of a test of CaramOS 1.x. Its
    number decides which series it is made for (release.made_for), and so whether an upgrade comes next. For
    unittest.enterModuleContext, or enterContext in a test."""

    return mock.patch.multiple(release, TOOL_VERSION="1.7.0.2-0caramos1", OWN_SOURCE=Path("/nonexistent"))
