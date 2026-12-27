"""devices.py: no card may lose its driver without a word."""

from __future__ import annotations

import fnmatch
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_upgrade import devices

NEW = "7.3.0-23-generic"
WIFI, LAN = "pci:v000014E4d00004331sv0000106Bsd000000F5bc02sc80i00", "pci:v000010ECd00008168sv00001043sd00008554bc02sc00i00"
CARD = "pci:v000010DEd00001C8Dsv00001043sd000015E0bc03sc02i00"


class DevicesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-devices-")))
        (self.root / "usr/lib/modules" / NEW).mkdir(parents=True)
        (self.root / "lib").symlink_to("usr/lib")

    def write(self, path: str, text: str) -> Path:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    def card(self, address: str, alias: str, module: str, kind: str, net: str = "") -> None:
        device = self.write(f"sys/bus/pci/devices/{address}/modalias", f"{alias}\n").parent
        self.write(f"sys/bus/pci/devices/{address}/class", f"{kind}\n")
        if module:
            (self.root / "sys/module" / module).mkdir(parents=True, exist_ok=True)
            (self.root / "sys/bus/pci/drivers" / module).mkdir(parents=True)
            (self.root / "sys/bus/pci/drivers" / module / "module").symlink_to(self.root / "sys/module" / module)
            (device / "driver").symlink_to(self.root / "sys/bus/pci/drivers" / module)
        if net:
            (self.root / "sys/class/net" / net).mkdir(parents=True)
            (self.root / "sys/class/net" / net / "device").symlink_to(device)

    def kernel(self, **aliases: str) -> None:
        """What the new kernel has: module -> the cards that it is for. modprobe reads this from tables that only depmod can
        write, from real modules, so here somebody answers for it."""
        self.aliases, self.nvidia = aliases, ""
        self.enterContext(mock.patch.object(devices, "_run", self.answer))

    def answer(self, program: str, *words: str) -> str:
        self.assertEqual(words[:4:2] + words[3:4], ("--dirname" if program == "modprobe" else "--basedir", "--set-version", NEW))
        if program == "modinfo":
            return self.nvidia
        return "".join(f"{name}\n" for name, alias in self.aliases.items() if fnmatch.fnmatchcase(words[-1], alias))

    def lost(self, *cards: list[str], **versions: str) -> list[tuple[str, str]]:
        return devices.without_driver(self.root, list(cards), NEW, {name.replace("_", "-"): one for name, one in versions.items()})

    def test_look(self) -> None:
        self.card("0000:00:1f.6", LAN, "r8169", "0x020000", "eth0")
        self.card("0000:01:00.0", CARD, "nvidia", "0x030200")
        self.card("0000:02:00.0", WIFI, "wl", "0x028000", "wlan0")
        self.card("0000:03:00.0", "pci:v0", "snd_hda_intel", "0x040300")
        self.card("0000:04:00.0", "pci:v1", "", "0x030000")
        (self.root / "sys/class/net/lo").mkdir()
        self.assertEqual(devices.look(self.root), [["network", "r8169", LAN], ["network", "wl", WIFI], ["picture", "nvidia", CARD]])

    def test_all_there(self) -> None:
        self.kernel(r8169="pci:v000010ECd00008168sv*sd*bc*sc*i*", wl="pci:v000014E4d*sv*sd*bc02sc80i*")
        self.assertEqual(self.lost(["network", "r8169", LAN], ["network", "wl", WIFI]), [])

    def test_the_kernel_has_another_one_for_it(self) -> None:
        self.kernel(r8169="pci:v000010ECd00008168sv*sd*bc*sc*i*")
        self.assertEqual(self.lost(["network", "r8168", LAN]), [])

    def test_no_network(self) -> None:
        """bcma knows the card and only carries its bus."""
        self.kernel(bcma="pci:v000014E4d00004331sv*sd*bc*sc*i*")
        self.assertEqual(self.lost(["network", "wl", WIFI]), [("network", "wl")])

    def test_no_picture(self) -> None:
        """NVIDIA's packages forbid nouveau, and their own module did not come."""
        self.kernel(nouveau="pci:v000010DEd*sv*sd*bc03sc*i*")
        self.assertEqual(self.lost(["picture", "nvidia", CARD]), [])
        self.write("usr/lib/modprobe.d/nvidia-graphics-drivers.conf", "blacklist nouveau\nblacklist lbm-nouveau\n")
        self.assertEqual(self.lost(["picture", "nvidia", CARD]), [("picture", "nvidia")])

    def test_nvidia_of_another_version(self) -> None:
        self.kernel(nvidia="pci:v000010DEd*sv*sd*bc03sc*i*")
        self.nvidia = "580.142\n"
        self.assertEqual(self.lost(["picture", "nvidia", CARD], libnvidia_gl_580="580.142-0ubuntu3"), [])
        self.assertEqual(self.lost(["picture", "nvidia", CARD], libnvidia_gl_580="580.196.07-0ubuntu0.26.04.1"), [("picture", "nvidia")])

    @unittest.skipUnless(shutil.which("modprobe"), "no modprobe here")
    def test_the_real_modprobe(self) -> None:
        """It knows every word that it is asked with, and looks into this folder."""
        shown = subprocess.run(["modprobe", "--dirname", str(self.root), "--set-version", NEW, "--resolve-alias", LAN],
                               capture_output=True, text=True, check=False)
        self.assertRegex(shown.stderr, f"not found in directory {self.root}/+lib/modules/{NEW}")


if __name__ == "__main__":
    unittest.main()
