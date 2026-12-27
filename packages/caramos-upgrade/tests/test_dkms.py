"""dkms.py: which kernel modules have nobody who brings them for the new kernel, and which have no build for it afterwards."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from caramos_upgrade import dkms

OLD, NEW = "6.8.0-90-generic", "7.0.0-56-generic"


class DkmsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-dkms-")))

    def write(self, path: str, text: str = "") -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def module(self, name: str, *kernels: str, package: str = "", conf: str = "") -> None:
        source = self.root / f"usr/src/{name}-1.0"
        self.write(f"usr/src/{name}-1.0/dkms.conf", conf)
        folder = self.root / f"var/lib/dkms/{name}/1.0"
        folder.mkdir(parents=True)
        (folder / "source").symlink_to(source)
        for kernel in kernels:
            self.write(f"var/lib/dkms/{name}/1.0/{kernel}/x86_64/module/{name}.ko.zst")
        if package:
            self.write(f"var/lib/dpkg/info/{package}.list", f"/usr/src/{name}-1.0\n/usr/src/{name}-1.0/dkms.conf\n")

    def look(self, *coming: str) -> list[str]:
        return [module.name for module in dkms.look(self.root, coming, "7.0.0-56.56")]

    def test_none(self) -> None:
        self.assertEqual((dkms.modules(self.root), self.look()), ([], []))

    def test_a_package_that_comes_in_a_new_version(self) -> None:
        self.module("rtl88x2bu", OLD, package="rtl88x2bu-dkms")
        self.assertEqual(self.look("rtl88x2bu-dkms"), [])
        self.assertEqual(self.look(), ["rtl88x2bu"])

    def test_added_by_hand(self) -> None:
        self.module("card", OLD)
        self.assertEqual(self.look("card-dkms"), ["card"])

    def test_not_built_for_any_kernel(self) -> None:
        self.module("card")
        self.assertEqual(self.look(), ["card"])

    def test_its_sources_are_gone(self) -> None:
        """It is loaded today, and nothing could build it for the new kernel."""
        self.module("card", OLD)
        (self.root / "usr/src/card-1.0/dkms.conf").unlink()
        (self.root / "usr/src/card-1.0").rmdir()
        self.assertEqual(self.look(), ["card"])

    def test_put_there_by_hand(self) -> None:
        self.write("proc/sys/kernel/osrelease", f"{OLD}\n")
        for path in (f"{OLD}/extra/net/card-x.ko", f"{OLD}/updates/of-a-package.ko.zst", f"{OLD}/updates/dkms/other.ko.zst",
                     f"{OLD}/kernel/net/wifi.ko.zst", "6.8.0-1-generic/extra/older.ko"):
            self.write(f"usr/lib/modules/{path}")
        self.write("var/lib/dpkg/info/driver.list", f"/lib/modules/{OLD}/updates/of-a-package.ko.zst\n")
        self.assertEqual([(one.name, one.version, one.files) for one in dkms.look(self.root, [], "7.0.0-56.56")],
                         [("card_x", "", frozenset({"card_x"}))])

    def test_put_between_the_files_of_the_kernel(self) -> None:
        """As NVIDIA's own installer does it, VirtualBox's, and the Makefile of many a Wi-Fi driver. The ready-made modules of
        NVIDIA are put together by their package, and no package has the files."""
        self.write("proc/sys/kernel/osrelease", f"{OLD}\n")
        self.write("var/lib/dpkg/info/linux-modules.list", f"/lib/modules/{OLD}/kernel/net/wifi.ko.zst\n")
        for path in ("kernel/net/wifi.ko.zst", "kernel/drivers/video/nvidia.ko", "misc/vboxdrv.ko", "kernel/nvidia-580/nvidia.ko",
                     "kernel/drivers/net/wireless/88x2bu.ko"):
            self.write(f"usr/lib/modules/{OLD}/{path}")
        self.assertEqual(sorted(one.name for one in dkms.look(self.root, [], "7.3.0-23")), ["88x2bu", "nvidia", "vboxdrv"])

    def test_the_new_one_does_not_build(self) -> None:
        """Ubuntu 26.04 has broadcom-sta-dkms for its own kernel 7.0. The PPA of CaramOS, or Ubuntu, may bring a newer one."""
        self.assertEqual(dkms.too_old({"broadcom-sta-dkms": "6.30.223.271-29ubuntu1", "r8168-dkms": "8.055.00-1"}, "7.3.0-23.23"), {"broadcom-sta-dkms"})
        self.assertEqual(dkms.too_old({"broadcom-sta-dkms": "6.30.223.271-33~caramos1"}, "7.3.0-23.23"), set())
        for kernel in ("7.0.0-56.56", ""):
            self.assertEqual(dkms.too_old({"broadcom-sta-dkms": "6.30.223.271-29ubuntu1"}, kernel), set())

    def test_built_for_a_kernel_of_the_same_series(self) -> None:
        """A computer with the newer kernels of 24.04 (HWE) runs 7.0 already."""
        self.module("card", OLD, "7.0.0-40-generic")
        self.assertEqual(self.look(), [])

    def test_only_for_other_kernels(self) -> None:
        self.module("card", "7.0.0-40-generic", conf='PACKAGE_NAME="card"\nBUILD_EXCLUSIVE_KERNEL="^6\\..*"\n')
        self.assertEqual(self.look(), ["card"])
        self.module("other", "7.0.0-40-generic", conf='BUILD_EXCLUSIVE_KERNEL="^(6|7)\\..*"\n')
        self.assertEqual(self.look(), ["card"])

    def test_after_the_upgrade(self) -> None:
        before = {"card": {"card"}, "sound-aloop": {"snd_aloop"}, "in-kernel": {"wifi_x"}, "never": set()}
        self.write(f"usr/lib/modules/{NEW}/updates/dkms/snd-aloop.ko.zst")
        self.write(f"usr/lib/modules/{NEW}/kernel/drivers/net/wifi-x.ko.zst")
        self.assertEqual(dkms.without_build(self.root, before, NEW), ["card"])


if __name__ == "__main__":
    unittest.main()
