"""What tells two computers cloned from one disk apart (caramos_ota.machine): the permanent address of a network card.
The same card answers after a dock or a USB adapter is plugged in, after the interfaces are renamed and with a random
Wi-Fi address, also when the computer's only card is a USB one soldered inside. A made-up /sys in a temporary folder
and made-up addresses: no test reads this computer's cards."""

from __future__ import annotations

import ctypes
import itertools
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import machine

WIFI = "52:54:00:4a:00:50"
LOWER = "52:54:00:4a:00:10"      # the lower address wins between two cards of the same kind
LOWEST = "52:54:00:4a:00:01"
RANDOM = "02:00:00:00:00:01"     # what NetworkManager may give a Wi-Fi card instead of its own

PCI = "devices/pci0000:00"
BUILT_IN = f"{PCI}/0000:00:1c.0/0000:02:00.0"
BUILT_IN_TWO = f"{PCI}/0000:00:1f.6"
USB_PORT = f"{PCI}/0000:00:14.0/usb1"    # the computer's own ports: the kernel says "unknown" of them
USB_CARD = f"{USB_PORT}/1-2"             # what the kernel says of a USB card is here, not at its interface 1-2:1.0
USB = f"{USB_CARD}/1-2:1.0"
USB_TWO = f"{USB_PORT}/1-3/1-3:1.0"
USB_HUB = f"{USB_PORT}/1-4"
USB_IN_HUB_CARD = f"{USB_HUB}/1-4.1"
USB_IN_HUB = f"{USB_IN_HUB_CARD}/1-4.1:1.0"
DOCK_PORT = f"{PCI}/0000:00:07.0/0000:05:00.0"
DOCK = f"{DOCK_PORT}/0000:06:01.0/0000:3a:00.0"
OTHER_COMPUTER = f"{PCI}/0000:00:0d.2/domain0/0-0/0-1/0-1.0"        # joined by a Thunderbolt cable
PHONE = f"{PCI}/0000:00:14.7/bluetooth/hci0/hci0:256"               # joined by a Bluetooth adapter on PCI


class Computer(unittest.TestCase):
    """A /sys like the kernel's: /sys/class/net/<name> is a link to <device>/net/<name>, whose `device` links back."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.sys = Path(folder.name) / "sys"
        self.net = self.sys / "class/net"
        self.net.mkdir(parents=True)
        self.permanent: dict[str, str] = {}

    def card(self, name: str, address: str, device: str | None = BUILT_IN, kind: str = "1") -> None:
        """An interface with a permanent address; without a device it is one that software made (docker0, tun0...)."""

        folder = self.sys / (device or "devices/virtual") / "net" / name
        folder.mkdir(parents=True)
        (folder / "type").write_text(kind + "\n", encoding="ascii")
        (folder / "address").write_text(address + "\n", encoding="ascii")
        if device:
            (folder / "device").symlink_to("../..")
        (self.net / name).symlink_to(folder)
        self.permanent[name] = address

    def removable(self, device: str, value: str) -> None:
        folder = self.sys / device
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "removable").write_text(value + "\n", encoding="ascii")

    def subsystem(self, device: str, folder: str) -> None:
        """The kernel's part a device belongs to: a link to bus/<name> or class/<name>."""

        (self.sys / folder).mkdir(parents=True, exist_ok=True)
        (self.sys / device / "subsystem").symlink_to(self.sys / folder)

    def rename(self, old: str, new: str) -> None:
        folder = (self.net / old).resolve()
        (self.net / old).unlink()
        (self.net / new).symlink_to(folder.rename(folder.with_name(new)))
        self.permanent[new] = self.permanent.pop(old)

    def mac(self) -> str:
        return machine.permanent_mac(self.net, self.permanent.__getitem__)


class PermanentMacTests(Computer):
    def test_only_real_cards_count(self) -> None:
        self.card("lo", "00:00:00:00:00:00", device=None, kind="772")
        for name in ("docker0", "veth1a2b3c4", "tun0", "br-lan"):
            self.card(name, LOWEST, device=None)
        (self.net / "bonding_masters").write_text("", encoding="ascii")   # a file among the interfaces
        self.assertEqual("", self.mac())
        self.card("wwan0", LOWEST, kind="65534")    # a real card, but not an Ethernet or Wi-Fi one
        self.assertEqual("", self.mac())
        self.card("wlp2s0", WIFI, BUILT_IN_TWO)
        self.assertEqual(WIFI, self.mac())

    def test_a_dock_and_a_random_address_change_nothing(self) -> None:
        self.removable(BUILT_IN, "fixed")
        self.card("wlp2s0", WIFI)
        self.assertEqual(WIFI, self.mac())
        self.card("enx5254004a0010", LOWER, USB)
        self.assertEqual(WIFI, self.mac(), "a USB adapter")
        self.removable(DOCK_PORT, "removable")      # a Thunderbolt dock: its card sits on PCI, some levels below
        self.card("eth0", LOWEST, DOCK)
        self.assertEqual(WIFI, self.mac(), "the card of a dock")
        self.rename("wlp2s0", "wlp3s0")
        self.assertEqual(WIFI, self.mac(), "another name")
        (self.net / "wlp3s0/address").write_text(RANDOM + "\n", encoding="ascii")
        self.assertEqual(WIFI, self.mac(), "a random address in use")

    def test_a_cable_to_another_computer_is_not_a_card(self) -> None:
        """thunderbolt0 has a made-up address that begins with 02 or 12, so it would nearly always be the lowest."""

        self.card("thunderbolt0", RANDOM, OTHER_COMPUTER)
        self.subsystem(OTHER_COMPUTER, "bus/thunderbolt")
        self.assertEqual("", self.mac())
        self.card("wlp2s0", WIFI)
        self.subsystem(BUILT_IN, "bus/pci")
        self.assertEqual(WIFI, self.mac())

    def test_a_phone_over_bluetooth_is_not_a_card(self) -> None:
        self.card("bnep0", LOWER, PHONE)
        self.subsystem(PHONE, "class/bluetooth")
        self.assertEqual("", self.mac())
        self.card("wlp2s0", WIFI)
        self.subsystem(BUILT_IN, "bus/pci")
        self.assertEqual(WIFI, self.mac())

    def test_a_usb_card_alone_is_used(self) -> None:
        self.card("wlx5254004a0050", WIFI, USB)
        self.assertEqual(WIFI, self.mac())
        self.card("enx5254004a0010", LOWER, USB_TWO)
        self.assertEqual(LOWER, self.mac(), "two of them: the lowest, too")

    def test_a_usb_card_soldered_inside_comes_before_an_adapter(self) -> None:
        """Some laptops have their Wi-Fi card on USB, inside: the kernel says "fixed" of it. "removable" is an adapter,
        and "unknown" (or no word) may be one."""

        self.removable(USB_PORT, "unknown")
        self.card("wlx5254004a0050", WIFI, USB)
        self.card("enx5254004a0010", LOWER, USB_TWO)
        for value, expected in (("fixed", WIFI), ("removable", LOWER), ("unknown", LOWER)):
            with self.subTest(value=value):
                self.removable(USB_CARD, value)
                self.assertEqual(expected, self.mac())
        self.removable(USB_CARD, "fixed")
        self.removable(f"{USB_PORT}/1-3", "fixed")
        self.assertEqual(LOWER, self.mac(), "both inside: the lowest")

    def test_the_card_of_a_usb_dock_is_not_inside(self) -> None:
        """A dock's hub says "fixed" of the card in it, which cannot be taken out of the dock; the dock can go."""

        self.removable(USB_CARD, "fixed")
        self.card("wlx5254004a0050", WIFI, USB)
        self.removable(USB_IN_HUB_CARD, "fixed")
        self.card("enx5254004a0010", LOWER, USB_IN_HUB)
        for value, expected in (("removable", WIFI), ("unknown", WIFI), ("fixed", LOWER)):    # fixed: a hub inside
            with self.subTest(hub=value):
                self.removable(USB_HUB, value)
                self.assertEqual(expected, self.mac())

    def test_a_card_on_pci_comes_before_any_usb_card(self) -> None:
        """Firmware can call an outside port "fixed": an adapter there never takes the place of the built-in card."""

        self.card("eno1", WIFI)
        self.removable(USB_CARD, "fixed")
        self.card("wlx5254004a0010", LOWER, USB)
        self.assertEqual(WIFI, self.mac())

    def test_two_cards_give_the_lowest(self) -> None:
        self.card("eno1", WIFI)
        self.card("wlp2s0", LOWER.upper(), BUILT_IN_TWO)
        self.card("enx5254004a0001", LOWEST, USB)
        for order in itertools.permutations(self.permanent):
            with self.subTest(order=order), \
                    mock.patch.object(Path, "iterdir", lambda folder, names=order: (folder / name for name in names)):
                self.assertEqual(LOWER, self.mac(), "in lower case")

    def test_zero_broadcast_and_short_addresses_are_skipped(self) -> None:
        for number, address in enumerate(("00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "FF:FF:FF:FF:FF:FF", "52:54:00",
                                          "00:00:00:00:52:54:00:01", "52:54:00:4a:00", "not an address", "")):
            self.card(f"eth{number}", address, f"{PCI}/0000:00:19.{number}")
            with self.subTest(address=address):
                self.assertEqual("", self.mac())
        self.card("wlp2s0", WIFI)
        self.assertEqual(WIFI, self.mac())

    def test_no_card_no_error(self) -> None:
        self.assertEqual("", self.mac(), "no interface at all")
        self.assertEqual("", machine.permanent_mac(self.sys / "missing", self.permanent.__getitem__))
        self.card("wlp2s0", WIFI)
        with mock.patch.object(machine.fcntl, "ioctl", side_effect=OSError("not supported")):
            self.assertEqual("", machine.permanent_mac(self.net))

    def test_a_card_unplugged_while_it_is_read_is_skipped(self) -> None:
        self.card("eno1", WIFI)
        self.card("wlp2s0", LOWER, BUILT_IN_TWO)
        (self.net / "wlp2s0/type").unlink()
        self.assertEqual(WIFI, self.mac())
        (self.net / "wlp9s0").symlink_to(self.sys / "gone")
        self.assertEqual(WIFI, self.mac())


class EthtoolTests(unittest.TestCase):
    """The question put to the kernel (linux/ethtool.h, struct ethtool_perm_addr), with a kernel of the test's own."""

    def ask(self, name: str, answer: bytes) -> str:
        def ioctl(_fd: int, request: int, ifreq: bytes) -> bytes:
            self.assertEqual(0x8946, request)
            asked, address = struct.unpack_from("16sP", ifreq)
            self.assertEqual(name, asked.rstrip(b"\0").decode())
            command, room = struct.unpack("=II", ctypes.string_at(address, 8))
            self.assertEqual(0x20, command)
            self.assertGreaterEqual(room, len(answer), "the kernel refuses an answer that does not fit")
            ctypes.memmove(address, struct.pack("=II", command, len(answer)) + answer, 8 + len(answer))
            return ifreq

        with mock.patch.object(machine.fcntl, "ioctl", ioctl):
            return machine.ethtool_address(name)

    def test_the_card_is_asked_for_its_permanent_address(self) -> None:
        self.assertEqual(WIFI, self.ask("wlp2s0", bytes.fromhex(WIFI.replace(":", ""))))

    def test_a_longer_address_comes_whole(self) -> None:
        """InfiniBand has 20 bytes: not one of ours, and never cut to six that look right."""

        self.assertEqual(20, len(self.ask("ib0", bytes(range(20))).split(":")))

    def test_a_card_that_does_not_answer(self) -> None:
        with mock.patch.object(machine.fcntl, "ioctl", side_effect=OSError("no such device")):
            self.assertEqual("", machine.ethtool_address("wlp2s0"))
        with mock.patch.object(machine.socket, "socket", side_effect=PermissionError()):
            self.assertEqual("", machine.ethtool_address("wlp2s0"))


if __name__ == "__main__":
    unittest.main()
