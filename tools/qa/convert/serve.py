#!/usr/bin/env python3
"""serve.py: the test page of the conversion runs, served on the VM network only (plan-phase-3.md Task 10).

    serve.py build OUT --deb caramos-convert_….deb --host ADDR [--port N] [--ppa-key KEY.asc]
    serve.py serve OUT [--bind ADDR] [--port N]

`build` writes into OUT, without the network:
- `index.html`, the page a person opens in the machine's browser, with a link to the `.deb` beside it; so "download and
  open" is what the person does;
- `repo/`, a small apt repository (flat, unsigned) with one made-up package, `caramconv-late-unit`, whose postinst
  runs `systemctl start` for a unit ordered after `multi-user.target` (Task 12 step 2: a start that must not hang);
- `late-unit.sources`, the source for that repository, for `/etc/apt/sources.list.d/` of a test machine;
- with `--ppa-key`, `test.sources`, for `/etc/caramos-convert.d/` of a test machine: CaramOS's test PPA with that key
  inline. The engine adds such a file to its private apt view, so the packages come from the test PPA. Never on a
  person's computer.

`serve` serves OUT over HTTP on the host's address of the VM network (libvirt's `virbr0`), never on a wildcard address or
loopback, and answers only to addresses of that network: Linux answers for virbr0's address on every network card, so a
computer beside this one could otherwise ask with a route through it. Every machine on that libvirt network can.
"""

from __future__ import annotations

import argparse
import email.utils
import functools
import hashlib
import html
import http.server
import ipaddress
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# The only server named here: the test PPA, and only as the text of test.sources (qa.md 2.7). This script never
# connects to it.
TEST_PPA = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu"
TEST_PPA_SUITE = "noble"
BRIDGE = "virbr0"
DEFAULT_PORT = 8471

LATE_PACKAGE = "caramconv-late-unit"
LATE_VERSION = "1.0"
LATE_UNIT = "caramconv-late.service"
LATE_UNIT_TEXT = f"""[Unit]
Description=caramconv test: a unit ordered after multi-user.target (plan-phase-3.md Task 12 step 2)
After=multi-user.target

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'date -Is >> /var/lib/{LATE_PACKAGE}.ran'
"""
# Started the way some real packages do it: plain systemctl, which waits for the unit. During a start of the machine
# that unit waits for multi-user.target, which waits for whoever runs this postinst.
LATE_POSTINST = f"""#!/bin/sh
set -e
if [ "$1" = configure ]; then
    systemctl start {LATE_UNIT}
fi
"""


class Refused(Exception):
    """An address this script does not serve on."""


def allowed_bind(address: str, bridge_addresses: list[str]) -> str:
    """The address to serve on, when it is one of the VM bridge's own private addresses; Refused otherwise."""

    try:
        ip = ipaddress.ip_address(address)
    except ValueError as error:
        raise Refused(f"not an address: {address!r}") from error
    if ip.is_unspecified or ip.is_loopback or not ip.is_private or ip.is_link_local:
        raise Refused(f"{address} is not an address of the VM network only")
    if address not in bridge_addresses:
        raise Refused(f"{address} is not an address of {BRIDGE} ({', '.join(bridge_addresses) or 'none'})")
    return address


def bridge_interfaces(bridge: str = BRIDGE) -> list[ipaddress.IPv4Interface]:
    """The IPv4 addresses of the host on the VM bridge with their networks, as `ip -j addr` reports them."""

    try:
        out = subprocess.run(
            ["ip", "-j", "-4", "addr", "show", "dev", bridge], capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    return [
        ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}")
        for item in json.loads(out or "[]")
        for a in item.get("addr_info", [])
        if "local" in a and "prefixlen" in a
    ]


def page(deb_name: str) -> str:
    name = html.escape(deb_name)
    return f"""<!doctype html>
<html lang="vi">
<head><meta charset="utf-8"><title>CaramOS: trang thử</title></head>
<body>
<h1>Chuyển máy Linux Mint sang CaramOS</h1>
<p>Trang thử, chỉ có trong máy ảo. Tải file về rồi mở lên.</p>
<p><a href="{name}">Tải {name}</a></p>
</body>
</html>
"""


def build_late_unit(pool: Path) -> Path:
    """caramconv-late-unit_1.0_all.deb in pool, built without root."""

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "pkg"
        (root / "DEBIAN").mkdir(parents=True)
        unit = root / "usr/lib/systemd/system" / LATE_UNIT
        unit.parent.mkdir(parents=True)
        unit.write_text(LATE_UNIT_TEXT)
        (root / "DEBIAN/control").write_text(
            f"Package: {LATE_PACKAGE}\nVersion: {LATE_VERSION}\nArchitecture: all\n"
            "Maintainer: CaramOS QA <developer@vietnamlinuxfamily.net>\nSection: misc\nPriority: optional\n"
            "Description: test only: a postinst that waits for a unit ordered after multi-user.target\n"
            " Made by tools/qa/convert/serve.py for the conversion runs. Never on a person's computer.\n"
        )
        postinst = root / "DEBIAN/postinst"
        postinst.write_text(LATE_POSTINST)
        postinst.chmod(0o755)
        deb = pool / f"{LATE_PACKAGE}_{LATE_VERSION}_all.deb"
        subprocess.run(
            ["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(root), str(deb)],
            check=True,
            capture_output=True,
        )
    return deb


def packages_entry(deb: Path) -> str:
    control = subprocess.run(["dpkg-deb", "-f", str(deb)], capture_output=True, text=True, check=True).stdout
    data = deb.read_bytes()
    return (
        control.rstrip("\n")
        + f"\nFilename: ./{deb.name}\nSize: {len(data)}\nSHA256: {hashlib.sha256(data).hexdigest()}\n"
    )


def build_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    deb = build_late_unit(repo)
    packages = packages_entry(deb)
    (repo / "Packages").write_text(packages)
    raw = packages.encode()
    (repo / "Release").write_text(
        "Origin: caramconv\nLabel: caramconv\nSuite: ./\nArchitectures: all\n"
        f"Date: {email.utils.formatdate(usegmt=True)}\nSHA256:\n {hashlib.sha256(raw).hexdigest()} {len(raw)} Packages\n"
    )


def late_unit_sources(host: str, port: int) -> str:
    return f"Types: deb\nURIs: http://{host}:{port}/repo/\nSuites: ./\nTrusted: yes\n"


def test_sources(key_text: str) -> str:
    """deb822 for the test PPA with the key inline (Signed-By as a field of its own, each key line indented)."""

    lines = [line if line.strip() else "." for line in key_text.strip().splitlines()]
    key = "\n".join(" " + line for line in lines)
    return (
        f"Types: deb\nURIs: {TEST_PPA}\nSuites: {TEST_PPA_SUITE}\nComponents: main\n"
        f"Signed-By:\n{key}\n"
    )


def build(out: Path, deb: Path, host: str, port: int, ppa_key: Path | None) -> None:
    ipaddress.ip_address(host)  # an address, never a name that a resolver would look up
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(deb, out / deb.name)
    (out / "index.html").write_text(page(deb.name))
    build_repo(out / "repo")
    (out / "late-unit.sources").write_text(late_unit_sources(host, port))
    if ppa_key is not None:
        key_text = ppa_key.read_text()
        if "BEGIN PGP PUBLIC KEY BLOCK" not in key_text:
            raise SystemExit(f"{ppa_key}: not an armored public key")
        (out / "test.sources").write_text(test_sources(key_text))


class PageServer(http.server.ThreadingHTTPServer):
    """Closes the connection of a client that is not in `network`, before it reads a word of it."""

    network: ipaddress.IPv4Network

    def verify_request(self, request, client_address) -> bool:
        return ipaddress.ip_address(client_address[0]) in self.network


def page_server(directory: Path, address: str, port: int, network: ipaddress.IPv4Network) -> PageServer:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
    server = PageServer((address, port), handler)
    server.network = network
    return server


def serve(directory: Path, address: str, port: int, network: ipaddress.IPv4Network) -> None:
    with page_server(directory, address, port, network) as server:
        print(f"serving {directory} at http://{address}:{port}/ (Ctrl+C stops)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="write the page, the made-up package and the sources into OUT")
    b.add_argument("out", type=Path)
    b.add_argument("--deb", type=Path, required=True, help="caramos-convert's .deb")
    b.add_argument("--host", required=True, help="the host's address on the VM network, as the machines reach it")
    b.add_argument("--port", type=int, default=DEFAULT_PORT)
    b.add_argument("--ppa-key", type=Path, help="the test PPA's public key, armored (README.md says how it is checked)")
    s = sub.add_parser("serve", help=f"serve OUT on {BRIDGE}'s address only")
    s.add_argument("out", type=Path)
    s.add_argument("--bind", help=f"default: the IPv4 address of {BRIDGE}")
    s.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)

    if args.command == "build":
        build(args.out, args.deb, args.host, args.port, args.ppa_key)
        print(f"[OK] {args.out}")
        return 0
    interfaces = {str(interface.ip): interface for interface in bridge_interfaces()}
    addresses = list(interfaces)
    try:
        address = allowed_bind(args.bind or (addresses[0] if addresses else ""), addresses)
    except Refused as error:
        print(f"serve.py: {error}", file=sys.stderr)
        return 1
    serve(args.out, address, args.port, interfaces[address].network)
    return 0


if __name__ == "__main__":
    sys.exit(main())
