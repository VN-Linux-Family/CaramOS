"""kernel.py: one list of kernels, and what it takes the place of."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

from caramos_upgrade import kernel

SERIES = Path(__file__).resolve().parents[2] / "caramos-ota/usr/lib/python3/dist-packages/caramos_ota/series.py"


class KernelTests(unittest.TestCase):
    @unittest.skipUnless(SERIES.exists(), "caramos_ota/series.py is not on this branch yet: it comes with caramos-2.0")
    def test_the_same_as_the_iso_and_the_updates(self) -> None:
        spec = importlib.util.spec_from_file_location("series_of_caramos_ota", SERIES)
        series = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
        self.addCleanup(sys.modules.pop, spec.name)
        spec.loader.exec_module(series)
        self.assertEqual(kernel.LIST, series.BY_UBUNTU["resolute"].kernel)

    def test_names(self) -> None:
        here = ["linux-generic-hwe-24.04", "linux-headers-generic", "linux-image-generic-hwe-26.04", "linux-image-6.17.0-9-generic",
                "linux-modules-nvidia-580-generic-hwe-24.04", "linux-modules-nvidia-580-open-generic", "linux-firmware",
                "linux-modules-nvidia-580-6.17.0-9-generic", kernel.META, f"linux-image-{kernel.LIST}", "nvidia-dkms-580"]
        self.assertEqual(kernel.comes(here), [kernel.META, f"linux-modules-nvidia-580-{kernel.LIST}", f"linux-modules-nvidia-580-open-{kernel.LIST}"])
        self.assertEqual(kernel.goes(here), sorted([*here[:3], *here[4:6]]))
        # 26.04 has never had this one; in 24.04 it leads to 580.
        self.assertEqual(kernel.comes(["linux-modules-nvidia-575-server-open-generic-hwe-24.04"])[1:],
                         [f"linux-modules-nvidia-580-server-open-{kernel.LIST}"])
        self.assertEqual((kernel.comes([]), kernel.goes([kernel.META])), ([kernel.META], []))


if __name__ == "__main__":
    unittest.main()
