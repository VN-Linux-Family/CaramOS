#!/usr/bin/env python3
"""Write or check caramos_ota/ppa_packages.json, the version of every PPA package that belongs to a release.

    ppa-packages.py --write | --check [--packages-file FILE] [--set NAME=VERSION ...] [--list-file FILE]

Reads the `Packages.gz` of ppa:vietnamlinuxfamily/caram-os (noble, amd64; one anonymous GET, no redirect followed),
or FILE (plain or gzip) for tests. The index is untrusted data: names and versions are checked before they are used.

- Of each name it keeps the newest version. A version with `~test` is a test build and never belongs in a release's
  list: it is skipped (and said on stderr), so a name that has only test builds is left out of the list.
- It leaves out caramos-ota, caramos-app-center and the packages of caramos-desktop (the list's `with_this_release`).
- `--set NAME=VERSION` wins over the index: for a package that is not Published yet.
- `may_remove` is read from the existing list and kept as it is. It is written by hand: old package → the listed
  package whose upgrade needs it gone. That has to be a package the computers already have, never a new dependency
  that replaces the old one: the removal would never be allowed, and the upgrade would wait for good.
- `--write` writes the list (sorted keys). `--check` writes nothing and exits 1 with one line per difference.

Exit status: 0 = done / no difference, 1 = `--check` found differences, 2 = no usable index, bad argument or list.
Run with `python3 -I`; standard library only.
"""

from __future__ import annotations

import argparse
import gzip
import importlib.util
import http.client
import json
import os
import re
import sys
import urllib.error
import tempfile
import urllib.request
import zlib
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1] / "usr/lib/python3/dist-packages/caramos_ota"
LIST_FILE = PACKAGE_DIR / "ppa_packages.json"
URL = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu/dists/noble/main/binary-amd64/Packages.gz"
USER_AGENT = "ppa-packages/1"
TIMEOUT = 60
MAX_BYTES = 64 * 1024 * 1024  # of the index, packed and unpacked
ARCHITECTURES = ("amd64", "all")

# The binaries of packages/caramos-desktop/debian/control (tools/qa/tests/test_ppa_package_list.py compares them).
WITH_THIS_RELEASE = [
    "caramos-branding",
    "caramos-desktop-cinnamon",
    "caramos-desktop-xfce",
    "caramos-settings-cinnamon",
    "caramos-settings-common",
    "caramos-settings-xfce",
]


def _load_release_packages():
    spec = importlib.util.spec_from_file_location("caramos_ota_release_packages", PACKAGE_DIR / "release_packages.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses looks the module up here
    spec.loader.exec_module(module)
    return module


rp = _load_release_packages()


class ToolError(Exception):
    """The index, an argument or the list cannot be used."""


def say(message: str) -> None:
    print(f"ppa-packages: {message}", file=sys.stderr)


# ---- Debian version order (policy 5.6.12) --------------------------------------------------------------------

def _order(char: str) -> int:
    if char == "~":
        return -1
    if char.isalpha():
        return ord(char)
    return ord(char) + 256


def _compare_part(left: str, right: str) -> int:
    while left or right:
        left_text = re.match(r"[^0-9]*", left).group()
        right_text = re.match(r"[^0-9]*", right).group()
        left, right = left[len(left_text):], right[len(right_text):]
        width = max(len(left_text), len(right_text))
        for index in range(width):
            a = _order(left_text[index]) if index < len(left_text) else 0
            b = _order(right_text[index]) if index < len(right_text) else 0
            if a != b:
                return -1 if a < b else 1
        left_num = re.match(r"[0-9]*", left).group()
        right_num = re.match(r"[0-9]*", right).group()
        left, right = left[len(left_num):], right[len(right_num):]
        a, b = int(left_num or 0), int(right_num or 0)
        if a != b:
            return -1 if a < b else 1
    return 0


def _split(version: str) -> tuple[int, str, str]:
    epoch = 0
    if ":" in version:
        head, version = version.split(":", 1)
        epoch = int(head)
    revision = ""
    if "-" in version:
        version, revision = version.rsplit("-", 1)
    return epoch, version, revision


def compare_versions(left: str, right: str) -> int:
    """-1, 0 or 1, as `dpkg --compare-versions` orders them."""

    (e1, u1, r1), (e2, u2, r2) = _split(left), _split(right)
    if e1 != e2:
        return -1 if e1 < e2 else 1
    return _compare_part(u1, u2) or _compare_part(r1, r2)


# ---- The index -----------------------------------------------------------------------------------------------

def unpack(raw: bytes) -> bytes:
    """The index as text bytes. A gzip stream must end properly (a cut download would drop packages silently)."""

    if raw[:2] != b"\x1f\x8b":
        if raw and not raw.endswith(b"\n"):
            raise ToolError("the index does not end with a newline (cut short?)")
        return raw
    decompressor = zlib.decompressobj(31)
    try:
        unpacked = decompressor.decompress(raw, MAX_BYTES + 1)
    except zlib.error as error:
        raise ToolError(f"the index is not valid gzip: {error}") from error
    if len(unpacked) > MAX_BYTES:
        raise ToolError("the index unpacks to more than the size limit")
    if not decompressor.eof:
        raise ToolError("the index is cut short (the gzip stream does not end)")
    if decompressor.unused_data or decompressor.unconsumed_tail:
        raise ToolError("the index has data after the end of its gzip stream")
    if unpacked and not unpacked.endswith(b"\n"):
        raise ToolError("the index does not end with a newline (cut short?)")
    return unpacked


def fetch(url: str = URL) -> bytes:
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args: object, **kwargs: object) -> None:
            return None

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/gzip"})
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_BYTES + 1)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as error:
        raise ToolError(f"cannot read {url}: {error}") from error
    if len(raw) > MAX_BYTES:
        raise ToolError(f"{url} is larger than the size limit")
    return raw


def parse_index(raw: bytes) -> dict[str, str]:
    """Name -> newest non-test version of amd64 and all binaries. Skips are said on stderr."""

    try:
        text = unpack(raw).decode("utf-8")
    except UnicodeDecodeError as error:
        raise ToolError(f"the index is not text: {error}") from error
    newest: dict[str, str] = {}
    only_tests: set[str] = set()
    seen = 0
    for block in re.split(r"\n\s*\n", text):
        fields: dict[str, str] = {}
        for line in block.splitlines():
            if line[:1] in (" ", "\t") or ":" not in line:
                continue
            key, value = line.split(":", 1)
            fields.setdefault(key.strip(), value.strip())
        if not fields:
            continue
        name, version = fields.get("Package"), fields.get("Version")
        if not rp.valid_name(name) or not rp.valid_version(version):
            raise ToolError(f"the index has a stanza with the package {name!r} and the version {version!r}")
        if fields.get("Architecture") not in ARCHITECTURES:
            continue
        seen += 1
        if rp.TEST_BUILD in version:
            only_tests.add(name)
            continue
        if name not in newest or compare_versions(version, newest[name]) > 0:
            newest[name] = version
    if not seen:
        raise ToolError("the index holds no amd64 or all package")
    for name in sorted(only_tests - set(WITH_THIS_RELEASE) - rp.NEVER_LISTED):  # those are never listed anyway
        say(f"skipped the test build(s) of {name}" + ("" if name in newest else " (no other version: left out)"))
    return newest


def parse_set(values: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for value in values:
        name, separator, version = value.partition("=")
        if not separator or not rp.valid_name(name) or not rp.valid_version(version):
            raise ToolError(f"--set {value!r}: expected NAME=VERSION with a valid name and version")
        if rp.TEST_BUILD in version:
            raise ToolError(f"--set {value!r}: a test build never belongs in a release's list")
        result[name] = version
    return result


# ---- The list ------------------------------------------------------------------------------------------------

def build(index: dict[str, str], overrides: dict[str, str], list_file: Path) -> dict:
    may_remove: dict[str, str] = {}
    if list_file.exists():
        may_remove = dict(rp.load(list_file).may_remove)
    excluded = rp.NEVER_LISTED | set(WITH_THIS_RELEASE)
    for name in overrides:
        if name in excluded:
            raise ToolError(f"--set {name}: it is never in the list of single packages")
    packages = {name: version for name, version in index.items() if name not in excluded}
    packages.update(overrides)
    data = {"schema": rp.SCHEMA, "with_this_release": list(WITH_THIS_RELEASE), "packages": packages, "may_remove": may_remove}
    rp.parse(data)  # the same checks as the loader's, before anything is written
    return data


def render(data: dict) -> str:
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def write_atomically(path: Path, text: str) -> None:
    handle, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def differences(old: rp.ReleasePackages, new: dict) -> list[str]:
    lines: list[str] = []
    before_desktop = sorted(old.with_this_release)
    if before_desktop != sorted(new["with_this_release"]):
        lines.append(f"with_this_release: {before_desktop} -> {sorted(new['with_this_release'])}")
    old_packages, new_packages = old.versions, new["packages"]
    for name in sorted(set(old_packages) | set(new_packages)):
        before, after = old_packages.get(name), new_packages.get(name)
        if before == after:
            continue
        if before is None:
            lines.append(f"{name}: not in the list, the PPA has {after}")
        elif after is None:
            lines.append(f"{name}: listed as {before}, not in the PPA")
        else:
            lines.append(f"{name}: listed as {before}, the PPA has {after}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write or check the PPA package list of caramos-ota.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="write the list")
    mode.add_argument("--check", action="store_true", help="compare the list with the index; exit 1 on a difference")
    parser.add_argument("--packages-file", type=Path, help="a Packages or Packages.gz file instead of the PPA")
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VERSION", help="a version that wins over the index")
    parser.add_argument("--list-file", type=Path, default=LIST_FILE, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        overrides = parse_set(args.set)
        raw = args.packages_file.read_bytes() if args.packages_file else fetch()
        new = build(parse_index(raw), overrides, args.list_file)
        if args.write:
            write_atomically(args.list_file, render(new))
            say(f"wrote {args.list_file}: {len(new['packages'])} packages")
            return 0
        old = rp.load(args.list_file)
        lines = differences(old, new)
        for line in lines:
            print(line)
        return 1 if lines else 0
    except (ToolError, rp.ReleasePackagesError, OSError) as error:
        say(str(error))
        return 2
    except Exception as error:  # never exit 1 ("the list differs") because the tool itself broke
        say(f"unexpected {type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
