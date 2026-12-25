"""Which kernel the system update follows (system_update_apt.kernel_meta): the list that the computer really has."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from caramos_ota import system_update_apt, system_update_plan


def meta(name: str, number: int, release: str, installed: bool = True) -> SimpleNamespace:
    """One of Ubuntu's meta packages. `number` stands for its version."""

    class Version(int):
        dependencies = [[SimpleNamespace(name=f"linux-image-{release}")]]

    return SimpleNamespace(name=name, installed=Version(number) if installed else None, candidate=Version(number))


class Cache(dict):
    def __init__(self, *packages: SimpleNamespace) -> None:
        super().__init__({pkg.name: pkg for pkg in packages})

    def __iter__(self):
        return iter(self.values())


EDGE = "linux-image-generic-hwe-26.04-edge"


class KernelTests(unittest.TestCase):
    def setUp(self) -> None:
        patch = mock.patch.object(system_update_apt, "KERNEL_META", EDGE)
        patch.start()
        self.addCleanup(patch.stop)

    def release(self, *packages: SimpleNamespace) -> str | None:
        return system_update_apt.candidate_kernel_release(Cache(*packages))

    def test_the_list_of_the_iso(self) -> None:
        self.assertEqual(self.release(meta(EDGE, 73, "7.3.0-23-generic"), meta("linux-image-generic", 70, "7.0.0-56-generic")),
                         "7.3.0-23-generic")

    def test_a_computer_that_came_from_1x_has_another_list(self) -> None:
        """Its prebuilt NVIDIA modules are of that list too: those of 7.3 would leave it without a picture."""
        self.assertEqual(self.release(meta(EDGE, 73, "7.3.0-23-generic", installed=False),
                                      meta("linux-image-generic", 70, "7.0.0-48-generic"),
                                      meta("linux-image-generic-hwe-26.04", 71, "7.0.0-56-generic"),
                                      meta("linux-image-generic-lpae", 99, "9.9.9-9-generic")), "7.0.0-56-generic")

    def test_no_list_is_installed(self) -> None:
        self.assertEqual(self.release(meta(EDGE, 73, "7.3.0-23-generic", installed=False)), "7.3.0-23-generic")
        self.assertIsNone(self.release())

    def test_every_list_goes_with_the_kernel(self) -> None:
        for name in ("linux-generic", "linux-generic-hwe-26.04", "linux-generic-hwe-26.04-edge", "linux-image-generic-hwe-26.04",
                     "linux-headers-generic", "linux-modules-nvidia-580-generic-hwe-26.04"):
            self.assertTrue(system_update_plan.is_kernel_package(name), name)
        for name in ("linux-firmware", "linux-libc-dev", "linux-sound-base"):
            self.assertFalse(system_update_plan.is_kernel_package(name), name)


if __name__ == "__main__":
    unittest.main()
