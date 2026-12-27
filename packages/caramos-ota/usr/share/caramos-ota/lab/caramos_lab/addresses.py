"""A teacher's Veyon finds its students' computers again when the router gives them other IP addresses.

Up to CaramOS 1.5.2.9 Phòng máy put each student's computer in Veyon's room by the IP address it had when it paired,
with its network card's address (MAC). Routers hand addresses out again: after a restart, after a computer was off for
some days, when phones and laptops took them. Veyon Master then shows that computer as unreachable, or shows another
student's screen in its tile: a school lab's Veyon Master on 2/12/2026 had several students' sessions in other
computers' tiles, and half the room gone.

Now each student's computer goes into Veyon by a name made from its MAC (alias(), caramos-lab-<12 hex digits>), and
the teacher's /etc/hosts says where that name is now, between MARK_BEGIN and MARK_END. Every REFRESH seconds the
lab's check on the teacher's computer (caramos-lab-veyon-check, root, watchdog.py) sends one empty UDP packet to every
address of the teacher's own /24 networks, so that the kernel asks who has each address (ARP), reads the neighbour
table, and writes the lines again where a card moved. Veyon looks the name up whenever it connects, so an open Veyon
Master finds a computer at its new address by itself, within a minute or two.

Entries that still hold an IP address and a MAC (set up before this) get their name the first time. Entries without
a MAC, the teacher's own computer (in by its host name), and anything Phòng máy did not add stay as they are. A card
that did not answer keeps its last known address.
"""

from __future__ import annotations

import errno
import ipaddress
import json
import os
import re
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

HOSTS = Path("/etc/hosts")
ARP = Path("/proc/net/arp")
MARK_BEGIN = "# BEGIN CaramOS Phòng máy: the students' computers, kept up to date by caramos-lab-veyon-check"
MARK_END = "# END CaramOS Phòng máy"
PREFIX = "caramos-lab-"
REFRESH = 120  # seconds between two looks at the network
STAMP = Path("/run/caramos-lab/addresses-checked")
ARP_WAIT = 3.0  # seconds the kernel gets to hear back from the addresses it asked
SWEEP_MAX_HOSTS = 254
MAC = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
COMPUTER, LOCATION = 3, 2  # Veyon's builtin directory: the type of an entry

Runner = Callable[[list[str]], subprocess.CompletedProcess]


def alias(mac: str) -> str:
    return PREFIX + mac.lower().replace(":", "")


def valid_mac(text: str) -> bool:
    return bool(MAC.fullmatch(text.lower())) and text != "00:00:00:00:00:00"


def is_ipv4(text: str) -> bool:
    try:
        ipaddress.IPv4Address(text)
    except ValueError:
        return False
    return True


def parse_network_objects(text: str) -> list[dict]:
    """The rooms and computers in `veyon-cli config get BuiltinDirectory/NetworkObjects` output."""

    start = text.find("[")
    try:
        objects = json.loads(text[start:]) if start >= 0 else []
    except json.JSONDecodeError:
        return []
    return [item for item in objects if isinstance(item, dict)] if isinstance(objects, list) else []


def read_neighbours(path: Path | None = None) -> dict[str, str]:
    """{MAC: IP} of the neighbours whose address the kernel knows now (complete ARP entries only)."""

    path = path or ARP
    found: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="ascii", errors="replace").splitlines()[1:]
    except OSError:
        return found
    for line in lines:
        fields = line.split()
        if len(fields) < 4 or fields[2] == "0x0":
            continue
        mac = fields[3].lower()
        if valid_mac(mac) and is_ipv4(fields[0]):
            found[mac] = fields[0]
    return found


def hosts_block(text: str) -> dict[str, str]:
    """{name: IP} of the lines between the markers in a hosts file."""

    found: dict[str, str] = {}
    inside = False
    for line in text.splitlines():
        if line == MARK_BEGIN:
            inside = True
        elif line == MARK_END:
            inside = False
        elif inside:
            fields = line.split()
            if len(fields) == 2 and is_ipv4(fields[0]) and fields[1].startswith(PREFIX):
                found[fields[1]] = fields[0]
    return found


def with_block(text: str, mapping: dict[str, str]) -> str:
    """The hosts file with its marked lines replaced by mapping (none at all for an empty mapping)."""

    kept: list[str] = []
    inside = False
    for line in text.splitlines():
        if line == MARK_BEGIN:
            inside = True
        elif line == MARK_END:
            inside = False
        elif not inside:
            kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    if mapping:
        kept += ["", MARK_BEGIN, *(f"{ip}\t{name}" for name, ip in sorted(mapping.items())), MARK_END]
    return "\n".join(kept) + "\n"


def write_hosts(mapping: dict[str, str], path: Path | None = None) -> bool:
    """Write the marked lines; True when the file changed. Never through a symbolic link."""

    path = path or HOSTS
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = "127.0.0.1\tlocalhost\n"
    new = with_block(text, mapping)
    if new == text:
        return False
    if path.is_symlink():
        raise OSError(f"{path} is a symbolic link")
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(new)
        os.chmod(name, 0o644)
        try:
            os.replace(name, path)
        except OSError as exc:
            if exc.errno != errno.EBUSY:
                raise
            # A container's /etc/hosts is a file mounted over (Docker, LXC, systemd-nspawn): it cannot be replaced,
            # only written again in place.
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(new)
            Path(name).unlink(missing_ok=True)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    return True


def plan(objects: list[dict], neighbours: dict[str, str], known: dict[str, str]):
    """What to do: (entries to rename to their MAC's name, as (entry, room name, name)), and {name: IP} for hosts.

    An entry that already goes by its name keeps it and follows its card (or its last known address). One that holds
    an IP address and a valid MAC gets its name, and the name starts at that IP unless the card is elsewhere now.
    """

    rooms = {item.get("Uid"): item.get("Name", "") for item in objects if item.get("Type") == LOCATION}
    renames = []
    mapping: dict[str, str] = {}
    for item in objects:
        if item.get("Type") != COMPUTER:
            continue
        mac = (item.get("MacAddress") or "").strip().lower()
        host = (item.get("HostAddress") or "").strip()
        if not valid_mac(mac):
            continue
        name = alias(mac)
        if host == name:
            ip = neighbours.get(mac) or known.get(name)
        elif is_ipv4(host) and rooms.get(item.get("ParentUid")):
            renames.append((item, rooms[item.get("ParentUid")], name))
            ip = neighbours.get(mac) or host
        else:
            continue
        if ip:
            mapping[name] = ip
    return renames, mapping


def neighbour_addresses(run: Runner, limit: int = SWEEP_MAX_HOSTS) -> list[str]:
    """Every other address of each small network (a /24 or smaller) this computer is on, as pairing.py asks them;
    here without pairing.py, which the check every 30 seconds does not load."""

    result = run(["ip", "-j", "-4", "addr"])
    try:
        interfaces = json.loads(result.stdout or "[]")
    except json.JSONDecodeError:
        return []
    found: list[str] = []
    for interface in interfaces if isinstance(interfaces, list) else []:
        for info in interface.get("addr_info", []) if isinstance(interface, dict) else []:
            if not isinstance(info, dict) or info.get("scope") != "global":
                continue
            try:
                own = ipaddress.IPv4Interface(f"{info['local']}/{info['prefixlen']}")
            except (KeyError, ValueError):
                continue
            if own.network.num_addresses > limit + 2:
                continue
            found += [str(host) for host in own.network.hosts() if host != own.ip and str(host) not in found]
    return found


def wake(addresses: list[str], wait: float = ARP_WAIT, sleep: Callable[[float], None] = time.sleep) -> None:
    """One empty UDP packet to each address (the discard port), so that the kernel asks who has it."""

    sockets: list[socket.socket] = []
    try:
        for index in range(0, len(addresses), 100):
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setblocking(False)
            sockets.append(sock)
            for address in addresses[index:index + 100]:
                try:
                    sock.sendto(b"", (address, 9))
                except OSError:
                    continue
        if addresses:
            sleep(wait)
    finally:
        for sock in sockets:
            sock.close()


def network_objects(run: Runner) -> list[dict]:
    result = run(["veyon-cli", "config", "get", "BuiltinDirectory/NetworkObjects"])
    if result.returncode != 0 or "[ERROR]" in (result.stdout or "") + (result.stderr or ""):
        return []
    return parse_network_objects(result.stdout or "")


def refresh(run: Runner, *, hosts: Path | None = None, arp: Path | None = None,
            sweep: Callable[[], None] | None = None) -> list[str]:
    """Look at the network once and bring the students' names up to date; what changed, as lines for the journal."""

    hosts, arp = hosts or HOSTS, arp or ARP
    objects = network_objects(run)
    if not any(item.get("Type") == COMPUTER for item in objects):
        return []
    (sweep or (lambda: wake(neighbour_addresses(run))))()
    try:
        known = hosts_block(hosts.read_text(encoding="utf-8"))
    except OSError:
        known = {}
    renames, mapping = plan(objects, read_neighbours(arp), known)
    messages = []
    for name, ip in sorted(mapping.items()):
        if known.get(name) not in (None, ip):
            student = next((item.get("Name") for item in objects if alias(item.get("MacAddress") or "") == name), name)
            messages.append(f"{student} is now at {ip} (was {known[name]})")
    # The names resolve before Veyon uses them; names of computers that left the room go.
    write_hosts(mapping, hosts)
    for item, room, name in renames:
        uid = (item.get("Uid") or "").strip("{}")
        if run(["veyon-cli", "networkobjects", "remove", uid]).returncode != 0:
            continue
        added = run(["veyon-cli", "networkobjects", "add", "computer", item.get("Name", name), name,
                     item.get("MacAddress", ""), room])
        if added.returncode == 0:
            messages.append(f"{item.get('Name')} goes by {name} now (was {item.get('HostAddress')})")
        else:
            # Never lose the computer: put it back as it was.
            run(["veyon-cli", "networkobjects", "add", "computer", item.get("Name", name), item.get("HostAddress", ""),
                 item.get("MacAddress", ""), room])
    return messages


def due(stamp: Path | None = None, now: float | None = None, every: float = REFRESH) -> bool:
    """True once every REFRESH seconds (the watchdog runs every 30)."""

    stamp = stamp or STAMP
    now = time.time() if now is None else now
    try:
        if now - stamp.stat().st_mtime < every:
            return False
    except OSError:
        pass
    try:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.touch()
        os.utime(stamp, (now, now))
    except OSError:
        pass
    return True


def forget(hosts: Path | None = None) -> None:
    """The computer left the lab: the names go from /etc/hosts."""

    try:
        write_hosts({}, hosts)
    except OSError:
        pass
