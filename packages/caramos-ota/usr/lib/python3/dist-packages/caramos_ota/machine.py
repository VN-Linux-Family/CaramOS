"""What tells two computers cloned from one disk apart: the permanent address of a network card.

A school lab is often installed from one disk image, so all its computers have the same /etc/machine-id. The address
the maker gave a network card differs. The daily count (stats.py) and the rollout's bucket hash both together. The
address itself is never sent, logged or saved.

Which card: one inside the computer before one in a dock or a USB adapter, then the lowest address, so that the answer
stays the same when a dock or an adapter comes and goes. Interface names do not decide: wlp2s0 can become wlp3s0 when a
card is added. Nor does /sys/class/net/*/address, the address in use, which NetworkManager may have made up for a Wi-Fi
network: the kernel is asked for the permanent one, as `ethtool -P` does.

stats.py imports this module where it uses it, not at the top: caramos_ota.cli loads stats.py at start, and an error
here must never stop the self-update that brings its fix.
"""

from __future__ import annotations

import array
import fcntl
import os
import re
import socket
import struct
from collections.abc import Callable
from pathlib import Path

NET = Path("/sys/class/net")
ARPHRD_ETHER = "1"           # /sys/class/net/*/type of wired and Wi-Fi cards (linux/if_arp.h)
SIOCETHTOOL = 0x8946         # linux/sockios.h
ETHTOOL_GPERMADDR = 0x20     # linux/ethtool.h: the one ethtool question used here, which needs no root
MAX_ADDR_LEN = 32            # linux/netdevice.h: the longest address a card can have
ADDRESS = re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}")
NO_ADDRESS = ("00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff")   # the card has no permanent address
USB_DEVICE = re.compile(r"[0-9]+-[0-9]+(\.[0-9]+)*")       # 1-2, or 1-2.1 behind a hub; not usb1, nor 1-2:1.0

# Not cards, though they have a device and an address: a Thunderbolt cable to another computer (thunderbolt0) and the
# internet of a phone over Bluetooth (bnep0). They come and go. The card in a Thunderbolt dock is on PCI, not here.
LINKS = ("thunderbolt", "bluetooth")

# Where a card is, the first choice first.
INSIDE, INSIDE_ON_USB, OUTSIDE = range(3)


def ethtool_address(name: str) -> str:
    """The permanent address of a card, as the kernel has it ("aa:bb:cc:dd:ee:ff"; other kinds of card have shorter or
    longer ones); "" when it cannot be asked."""

    # struct ethtool_perm_addr: the command, the room for the address (the kernel answers its length), the address.
    answer = array.array("B", struct.pack("=II", ETHTOOL_GPERMADDR, MAX_ADDR_LEN) + bytes(MAX_ADDR_LEN))
    # struct ifreq, 40 bytes: the name and a pointer to the above.
    request = struct.pack("16sP16x", os.fsencode(name), answer.buffer_info()[0])
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            fcntl.ioctl(sock.fileno(), SIOCETHTOOL, request)
    except OSError:
        return ""
    length = struct.unpack_from("=II", answer)[1]
    return answer[8:8 + length].tobytes().hex(":")


def _removable(device: Path) -> str:
    """What the kernel says of a USB or PCI device: "removable", "fixed" or "unknown"; "" when it says nothing."""

    try:
        return (device / "removable").read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def _where(device: Path) -> int:
    """Where a card is (its device in /sys/devices). Outside when it, or anything it is plugged into, is removable.

    The card of a Thunderbolt dock is on PCI, like one inside: it is seen as outside only when the firmware marks the
    Thunderbolt port as external. Where it does not, the card counts as inside, and the answer can change with the dock.

    A USB card is inside only when the kernel calls every USB device from the card up to the computer's own port fixed:
    it also says so of the card in a USB dock, but not of the dock. The kernel has this from the firmware too, which can
    be wrong about a port, so a card on PCI comes first."""

    chain = [(folder.name, _removable(folder)) for folder in (device, *device.parents)]
    if any(said == "removable" for _, said in chain):
        return OUTSIDE
    if "/usb" not in str(device):
        return INSIDE
    on_usb = {said for name, said in chain if USB_DEVICE.fullmatch(name)}
    return INSIDE_ON_USB if on_usb == {"fixed"} else OUTSIDE


def permanent_mac(net: Path = NET, read: Callable[[str], str] = ethtool_address) -> str:
    """The permanent address of this computer's own network card, in lower case; "" without a card that has one."""

    try:
        entries = list(net.iterdir())
    except OSError:
        return ""
    cards = []
    for card in entries:
        try:
            device = (card / "device").resolve(strict=True)    # lo, docker0, veth* and tun* have none
            if (card / "type").read_text(encoding="ascii").strip() != ARPHRD_ETHER:
                continue
            if (device / "subsystem").resolve().name in LINKS:
                continue
            address = read(card.name).lower()
        except (OSError, UnicodeDecodeError):    # unplugged meanwhile
            continue
        if ADDRESS.fullmatch(address) and address not in NO_ADDRESS:
            cards.append((_where(device), address))
    return min(cards)[1] if cards else ""
