"""What the tests of tools/build share."""

from __future__ import annotations

import os
import shutil
import unittest


def require_tools(*tools: str) -> None:
    """Skip the calling test or class when one of the tools is not installed; fail it in CI, where a skip would drop
    it behind a green job."""
    missing = [tool for tool in tools if shutil.which(tool) is None]
    if not missing:
        return
    message = f"not installed: {', '.join(missing)}"
    if os.environ.get("CI"):
        raise AssertionError(f"{message}: the tests of tools/build must run in CI")
    raise unittest.SkipTest(message)
