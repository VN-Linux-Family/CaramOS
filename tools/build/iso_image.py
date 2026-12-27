#!/usr/bin/env python3
"""iso_image.py: reads a CaramOS image (an unpacked root, or a whole ISO) and compares two of them.

Standard library only, nothing unpacked, no root but for the check-root of an image that root unpacked. Exit 0: all
well. Exit 1: a check failed, one line `FAIL <check>: <what>` each. Exit 2: a bad argument, a bad rule file, or an ISO
or a file that cannot be read.

Commands (see `--help` of each):

  recommended ROOT                       what the packages of ours recommend and the image lacks, one name a line
  manual ROOT --edition E                what has to be marked as installed by hand, one name a line
  removes ROOT --manifest-remove FILE    the lines of FILE (what the installer takes away at the end), less what our
                                         packages ask for
  manifest ROOT                          the packages of ROOT in the format of casper/filesystem.manifest
  check-root ROOT --edition E --version V --manifest-remove FILE
  check-medium DIR ROOT --edition E      DIR is the medium (build/custom), ROOT its unpacked image
  lost NEW --edition E [--manifest-remove FILE]
                                         a manifest of 2.x, or the list of an installed computer, against the
                                         packages that a computer installed from the last 1.x image keeps
  last-1x CINNAMON XFCE CINNAMON-REMOVE XFCE-REMOVE
                                         the manifests and manifest-removes of a newer 1.x image as last-1.x.tsv
  changes OLD NEW --edition E [--rules]  two manifests; `--rules` prints the newer packages as rules for qa_golden.py
  files OLD.iso NEW.iso --edition E      two whole ISOs, file by file (needs xorriso and unsquashfs)

ROOT only needs the files each command reads. A path of ROOT is read without following a link out of it.
The rule files are the .tsv files beside this script (README.md of this folder).
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import functools
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import BinaryIO, Iterable, Iterator

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
EXPECTED_PACKAGES = HERE / "expected-packages.tsv"
LAST_1X = HERE / "last-1.x.tsv"
DROPPED_PACKAGES = HERE / "dropped-packages.tsv"
EXPECTED_FILES = HERE / "expected-files.tsv"
IMAGE_VERSIONS = HERE / "image-versions.tsv"
SERIES = REPO / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/series.py"
PPA_PACKAGES = REPO / "packages/caramos-ota/tools/ppa-packages.py"
EDITIONS = ("cinnamon", "xfce")

# The installer removes these by its own code (plugininstall.py, remove_extras), besides filesystem.manifest-remove.
# It asks for mokutil too, but leaves it when something that stays needs it: on Mint 27 that is ubuntu-drivers-common.
UBIQUITY_REMOVES = (
    "grub",
    "grub-efi",
    "grub-efi-amd64",
    "grub-efi-amd64-signed",
    "shim-signed",
    "lilo",
)
UNWANTED = ("rhythmbox", "thunderbird", "hexchat", "drawing", "hypnotix", "sysstat")
# caramos-ota's order of the Xfce menu's groups, on both editions; the only file left in this folder of 1.x.
XFCE_MENU_ORDER = "etc/xdg/caramos-xfce/menus/applications-merged/caramos-order.menu"
# Packages whose files move on between two builds although the version of dpkg may be the same one.
MOVING_PACKAGES = ("caramos-ota", "caramos-app-center")

SCRATCH_PREFIXES = ("var/cache", "var/log", "var/lib/apt", "var/lib/dpkg", "tmp", "run")
# Files a program generates: only presence, type, mode and owner count. (pattern on the path, reason).
GENERATED = (
    ("boot/initrd.img-*", "update-initramfs builds it from the installed files"),
    ("etc/ld.so.cache", "ldconfig builds it"),
    ("etc/dconf/db/local", "dconf compile builds it"),
    ("usr/lib/locale/locale-archive", "locale-gen builds it"),
    ("*/icon-theme.cache", "gtk-update-icon-cache builds it"),
    ("*/gschemas.compiled", "glib-compile-schemas builds it"),
    ("*/mimeinfo.cache", "update-desktop-database builds it"),
)
# On the medium these are compared by check-medium or by the comparison of the image.
MEDIUM_LEFT_OUT = (
    "casper/filesystem.squashfs",
    "casper/filesystem.manifest",
    "casper/filesystem.size",
    "casper/initrd.lz",
    "md5sum.txt",
    "isolinux/isolinux.bin",
    "isolinux/boot.cat",
    ".disk/caramos-build",  # the commit of the build (repack.sh): another one in every ISO
)
# The files that repack.sh writes no line of md5sum.txt for: xorriso changes the last two after it.
NOT_IN_MD5SUM = ("md5sum.txt", "isolinux/isolinux.bin", "isolinux/boot.cat")
ROW_KINDS = ("+", "-", "type", "mode", "owner", "link", "content", "missing")
DPKG_INFO = "var/lib/dpkg/info/"
DPKG_STATUS = "var/lib/dpkg/status"
DPKG_DIVERSIONS = "var/lib/dpkg/diversions"
# Where the number of the version stands. `files` compares these with each ISO's own VERSION of etc/caramos-release
# taken out, so that two releases compare equal there and a lost title, disc name or system name still fails.
RELEASE_FILE = "etc/caramos-release"
NUMBERED_MEDIUM = ("boot/grub/grub.cfg", "isolinux/live.cfg")
VERSION_PLACEHOLDER = "@VERSION@"


class IsoError(Exception):
    """An image that cannot be read, or a bad rule file: exit 2."""


# ------------------------------------------------------------------------------------------ versions (dpkg)


def _order(char: str) -> int:
    if char == "~":
        return -1
    if char.isalpha():
        return ord(char)
    return ord(char) + 256


def _compare_part(a: str, b: str) -> int:
    while a or b:
        while (a and not a[0].isdigit()) or (b and not b[0].isdigit()):
            ca = _order(a[0]) if a and not a[0].isdigit() else 0
            cb = _order(b[0]) if b and not b[0].isdigit() else 0
            if ca != cb:
                return -1 if ca < cb else 1
            a = a[1:] if a and not a[0].isdigit() else a
            b = b[1:] if b and not b[0].isdigit() else b
        na = re.match(r"\d*", a).group()
        nb = re.match(r"\d*", b).group()
        a, b = a[len(na):], b[len(nb):]
        if int(na or 0) != int(nb or 0):
            return -1 if int(na or 0) < int(nb or 0) else 1
    return 0


def _split_version(version: str) -> tuple[int, str, str]:
    epoch = 0
    if ":" in version:
        head, _, version = version.partition(":")
        epoch = int(head) if head.isdigit() else 0
    if "-" in version:
        upstream, _, revision = version.rpartition("-")
        return epoch, upstream, revision
    return epoch, version, ""


def compare_versions(a: str, b: str) -> int:
    """-1, 0 or 1 as `dpkg --compare-versions` orders a and b."""
    ea, ua, ra = _split_version(a)
    eb, ub, rb = _split_version(b)
    if ea != eb:
        return -1 if ea < eb else 1
    return _compare_part(ua, ub) or _compare_part(ra, rb)


# ----------------------------------------------------------------------------------------- reading a root


def _resolve(root: Path, rel: str, follow_last: bool = True) -> Path:
    """The place of `rel` inside ROOT: every link on the way is read as if ROOT were `/`, so none leads out."""
    root = Path(os.path.abspath(root))
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    done: list[str] = []
    hops = 0
    while parts:
        part = parts.pop(0)
        if part == "..":
            if done:
                done.pop()
            continue
        here = root.joinpath(*done, part)
        if os.path.islink(here) and (follow_last or parts):
            hops += 1
            if hops > 40:
                raise IsoError(f"too many links at {rel}")
            target = os.readlink(here)
            if target.startswith("/"):
                done = []
            parts = [p for p in target.split("/") if p not in ("", ".")] + parts
            continue
        done.append(part)
    return root.joinpath(*done)


def _read_text(root: Path, rel: str) -> str | None:
    path = _resolve(root, rel)
    try:
        # Not is_file(): since Python 3.14 it says False for a file behind a folder that refuses, too.
        return path.read_text(encoding="utf-8", errors="replace") if stat.S_ISREG(path.stat().st_mode) else None
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:  # a file that is there and cannot be read must not count as good
        raise IsoError(f"cannot read {path}: {error.strerror}") from error


def _lexists(root: Path, rel: str) -> bool:
    return os.path.lexists(_resolve(root, rel, follow_last=False))


def _file_contains(path: Path, needle: bytes) -> bool:
    """Whether the file names `needle` in any case (needle in lower case)."""
    try:
        with open(path, "rb") as handle:
            tail = b""
            while chunk := handle.read(1 << 20):
                chunk = chunk.lower()
                if needle in tail + chunk:
                    return True
                tail = chunk[-len(needle):]
    except OSError as error:
        raise IsoError(f"cannot read {path}: {error.strerror}") from error
    return False


def _walk(folder: Path) -> Iterator[tuple[str, list[str], list[str]]]:
    def stop(error: OSError) -> None:
        if isinstance(error, FileNotFoundError):
            return
        raise IsoError(f"cannot read {error.filename}: {error.strerror}")

    return os.walk(folder, onerror=stop)


def paragraphs(text: str) -> list[dict[str, str]]:
    """Control-file stanzas; a continuation line is joined to its field with a newline."""
    out: list[dict[str, str]] = []
    for block in re.split(r"\n\s*\n", text.strip("\n")):
        fields: dict[str, str] = {}
        last = None
        for line in block.split("\n"):
            if line[:1] in (" ", "\t") and last:
                fields[last] += "\n" + line.strip()
            elif ":" in line:
                last, _, value = line.partition(":")
                fields[last] = value.strip()
        if fields:
            out.append(fields)
    return out


def status_paragraphs(root: Path) -> list[dict[str, str]]:
    text = _read_text(root, DPKG_STATUS)
    if text is None:
        raise IsoError(f"{root}: there is no {DPKG_STATUS}")
    return paragraphs(text)


def _state(stanza: dict[str, str]) -> str:
    return stanza.get("Status", "").rpartition(" ")[2]


def _installed_of(stanzas: Iterable[dict[str, str]]) -> dict[str, dict[str, str]]:
    return {p["Package"]: p for p in stanzas if p.get("Status", "").endswith(" installed") and "Package" in p}


def installed(root: Path) -> dict[str, dict[str, str]]:
    """Fields of the packages whose Status ends in ` installed`, by name."""
    return _installed_of(status_paragraphs(root))


def is_ours(name: str) -> bool:
    return name.startswith("caramos-") or name == "xfce4-caramos-plugin"


def relations(value: str) -> list[list[str]]:
    """`a | b (>= 1), c:any` as [[a, b], [c]]: names only, no version, architecture or profile."""
    out = []
    for relation in value.replace("\n", " ").split(","):
        names = []
        for alternative in relation.split("|"):
            match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9.+-]*)", alternative)
            if match:
                names.append(match.group(1))
        if names:
            out.append(names)
    return out


def _providers(pkgs: dict[str, dict[str, str]]) -> dict[str, str]:
    """A virtual name -> the first installed package (by name) that provides it."""
    out: dict[str, str] = {}
    for name in sorted(pkgs):
        for relation in relations(pkgs[name].get("Provides", "")):
            out.setdefault(relation[0], name)
    return out


def _present(name: str, pkgs: dict[str, dict[str, str]], providers: dict[str, str]) -> str | None:
    return name if name in pkgs else providers.get(name)


def recommended(root: Path) -> list[str]:
    """The first alternative of each Recommends of each installed package of ours, when no alternative is installed."""
    pkgs = installed(root)
    providers = _providers(pkgs)
    wanted = set()
    for name, fields in pkgs.items():
        if is_ours(name):
            for alternatives in relations(fields.get("Recommends", "")):
                if not any(_present(alt, pkgs, providers) for alt in alternatives):
                    wanted.add(alternatives[0])
    return sorted(wanted)


def removes(root: Path, manifest_remove: Path) -> list[str]:
    """The lines of filesystem.manifest-remove, less the packages that an installed package of ours depends on or
    recommends. Mint 27's list has fdisk, which the live system needs: the image had it, and the installed computer did
    not, although CaramOS recommends it."""
    asked = {name for package, fields in installed(root).items() if is_ours(package)
             for field in ("Pre-Depends", "Depends", "Recommends")
             for alternatives in relations(fields.get(field, "")) for name in alternatives}
    lines = [line.strip() for line in manifest_remove.read_text(encoding="utf-8").splitlines()]
    return [line for line in lines if line and line.split(":")[0] not in asked]


def stay_by_name(pkgs: dict[str, dict[str, str]], edition: str) -> list[str]:
    """Our metapackage and what it needs, as dpkg has it on record (debian/control and *.depends of caramos-desktop). They
    have to be marked "manual": who removes one app of Mint removes mint-meta-<edition> with it, and so our metapackage, and
    the next `apt autoremove` would take what only that one needed, the Vietnamese typing too."""
    meta = f"caramos-desktop-{edition}"
    needs = [name for alternatives in relations(pkgs.get(meta, {}).get("Depends", "")) for name in alternatives]
    return [name for name in dict.fromkeys([meta, *needs]) if name in pkgs and name != f"mint-meta-{edition}"]


def manifest(root: Path) -> str:
    """The packages of ROOT as casper/filesystem.manifest: `<package>[:<arch>]<TAB><version>`, sorted by name."""
    rows = []
    for name, fields in installed(root).items():
        arch = fields.get("Architecture", "")
        shared = fields.get("Multi-Arch") == "same" and arch
        rows.append((name, arch, f"{name}:{arch}" if shared else name, fields.get("Version", "")))
    rows.sort(key=lambda row: row[:2])  # as dpkg-query does: by name, the `:arch` is no part of it
    return "".join(f"{label}\t{version}\n" for _, _, label, version in rows)


# ---------------------------------------------------------------------------------------------- check-root


def changelog_version(package: str) -> str:
    """The version on the first line of the changelog of one of our packages."""
    path = REPO / "packages" / package / "debian/changelog"
    first = path.read_text(encoding="utf-8").splitlines()[0]
    match = re.match(r"\S+ \(([^)]+)\)", first)
    if not match:
        raise IsoError(f"cannot read a version from the first line of {path}")
    return match.group(1)


def _names_of(path: Path) -> set[str]:
    return {line.strip().split(":")[0] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def _check_packages(root: Path, edition: str, pkgs: dict, stanzas: list[dict]) -> list[str]:
    needed = (
        f"caramos-desktop-{edition}",
        f"caramos-settings-{edition}",
        "caramos-settings-common",
        "caramos-branding",
        "caramos-artwork",
        "caramos-ota",
        "caramos-app-center",
    )
    fails = [f"FAIL packages: {name} is not installed" for name in needed if name not in pkgs]
    fails += [f"FAIL packages: {name} is recommended by ours and not installed" for name in recommended(root)]
    for fields in stanzas:
        state = fields.get("Status", "").split(" ")[-1]
        if state in ("half-installed", "unpacked", "half-configured", "triggers-awaited", "triggers-pending"):
            fails.append(f"FAIL packages: {fields.get('Package', '?')} is {state}")
    return fails


def _series_of(root: Path) -> str:
    release = _read_text(root, "etc/os-release") or ""
    return dict(re.findall(r'(?m)^(\w+)="?([^"\n]*)"?$', release)).get("UBUNTU_CODENAME", "")


def _check_versions(root: Path, edition: str, pkgs: dict) -> list[str]:
    """The rows of image-versions.tsv for the Ubuntu series of ROOT."""
    series = _series_of(root)
    rows = [f for _, f in _tsv_rows(IMAGE_VERSIONS, 5, "<series> <edition> <package> <minimum> <reason>, with TABs")
            if f[0] == series and f[1] in ("both", edition)]
    if not rows:
        return [f"FAIL versions: {IMAGE_VERSIONS.name} has no row for the series of etc/os-release, {series or 'which names none'}"]
    fails = []
    for _, _, name, minimum, _ in rows:
        version = pkgs[name]["Version"] if name in pkgs else None
        if version is None:
            fails.append(f"FAIL versions: {name} is not installed")
        elif "*" in minimum:
            if not fnmatch.fnmatchcase(version, minimum):
                fails.append(f"FAIL versions: {name} is {version}, not our build")
        elif minimum != "any":
            if compare_versions(version, lowest := changelog_version(name) if minimum == "changelog" else minimum) < 0:
                fails.append(f"FAIL versions: {name} is {version}, needs {lowest} or higher")
    return fails


def _check_sent(root: Path, pkgs: dict) -> list[str]:
    """Every package of ours in the image is one that goes to our PPA for its series: else no update of it ever comes."""
    tool = _ppa_packages()
    series = tool.series_table.BY_UBUNTU.get(_series_of(root))
    if series is None:
        return []   # _check_versions says it
    return [f"FAIL sent: {name} {pkgs[name]['Version']} is ours, and nothing in packages/ sends it to the PPA for "
            f"{series.ubuntu} (tools/release/series_list.py)"
            for name in tool.not_sent(REPO, series, {name: fields.get("Version", "") for name, fields in pkgs.items()})]


@functools.cache
def _ppa_packages():
    spec = importlib.util.spec_from_file_location("caramos_iso_ppa_packages", PPA_PACKAGES)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module   # dataclasses looks the module up here
    writes, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = writes
    return module


def _check_kernel(root: Path, pkgs: dict) -> list[str]:
    """The image has the kernel that the system update follows on its series, and no second one: the live session starts
    from the newest, and the prebuilt NVIDIA modules are of one kernel."""
    wanted = dict(re.findall(r'ubuntu="(\w+)".*?kernel="([^"]+)"', SERIES.read_text(encoding="utf-8"), re.S)).get(_series_of(root))
    fails = [] if wanted is None or f"linux-{wanted}" in pkgs else [f"FAIL kernel: linux-{wanted} is not installed"]
    images = sorted(name for name in pkgs if re.match(r"linux-image-\d", name))
    if len(images) > 1:
        fails.append(f"FAIL kernel: more than one: {', '.join(images)}")
    return fails


def _check_removed(pkgs: dict) -> list[str]:
    return [
        f"FAIL removed: {name} is installed"
        for name in sorted(pkgs)
        if name in UNWANTED or name.startswith("libreoffice")
    ]


def _check_installer(pkgs: dict, manifest_remove: Path) -> list[str]:
    if "ubiquity" not in pkgs:
        return ["FAIL installer: ubiquity is not installed"]
    removed = _names_of(manifest_remove)
    fails = []
    if "ubiquity" not in removed:
        fails.append(f"FAIL installer: ubiquity is not in {manifest_remove.name}")
    removed |= set(UBIQUITY_REMOVES)
    providers = _providers(pkgs)
    parent: dict[str, str | None] = {n: None for n in sorted(pkgs) if is_ours(n)}
    queue = list(parent)
    while queue:
        name = queue.pop(0)
        if name in removed:
            chain, link = [], name
            while link is not None:
                chain.append(link)
                link = parent[link]
            fails.append(f"FAIL installer: {' > '.join(reversed(chain))} is removed by the installer")
            continue
        for field in ("Pre-Depends", "Depends"):
            for alternatives in relations(pkgs[name].get(field, "")):
                reached = next((t for t in (_present(a, pkgs, providers) for a in alternatives) if t), None)
                if reached and reached not in parent:
                    parent[reached] = name
                    queue.append(reached)
    return fails


def _check_seed(root: Path, version: str) -> list[str]:
    fails = []
    try:
        ledger = json.loads(_read_text(root, "var/lib/caramos-ota/migrations.json") or "")
    except ValueError:
        ledger = None
    seeded = ledger.get("seeded") if isinstance(ledger, dict) else None
    if not isinstance(seeded, dict) or seeded.get("by") != "caramos-settings-common":
        fails.append("FAIL seed: the ledger has no `seeded` record made by caramos-settings-common")
    release = _read_text(root, "etc/caramos-release")
    if release is None or not re.search(rf'^VERSION="{re.escape(version)}"$', release, re.M):
        fails.append(f'FAIL seed: /etc/caramos-release has no VERSION="{version}"')
    if _lexists(root, "var/lib/caramos-ota/dconf-update-pending"):
        fails.append("FAIL seed: /var/lib/caramos-ota/dconf-update-pending is there")
    return fails


def _check_manual(root: Path, edition: str, pkgs: dict) -> list[str]:
    auto = {p.get("Package") for p in paragraphs(_read_text(root, "var/lib/apt/extended_states") or "")
            if p.get("Auto-Installed") == "1"}
    return [f"FAIL manual: {name} is marked automatic" for name in stay_by_name(pkgs, edition) if name in auto]


def _check_paths(root: Path, edition: str) -> list[str]:
    fails = []
    top = Path(os.path.abspath(root))
    there = ["etc/dconf/db/local", "etc/caramos-app-center/first-run", "etc/apt/sources.list.d/caramos-ppa.sources",
             "etc/apt/sources.list.d/fcitx5-lotus.list", "usr/share/plymouth/themes/caramos/caramos.plymouth"]
    if edition == "xfce":
        there.append("usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml")
    for rel in there:
        if not _lexists(root, rel):
            fails.append(f"FAIL paths: {rel} is not there")
    for rel in ("etc/dconf/db/local", "usr/lib/locale/locale-archive"):  # generated: there, and not empty
        place = _resolve(root, rel)
        if _lexists(root, rel) and not (place.is_file() and place.stat().st_size > 0):
            fails.append(f"FAIL paths: {rel} is empty or leads nowhere")
    if edition == "cinnamon":
        applet = _resolve(root, "usr/share/cinnamon/applets/Cinnamenu@json")
        if not any(f == "settings-schema.json" for _, _, files in _walk(applet) for f in files):
            fails.append("FAIL paths: no settings-schema.json under usr/share/cinnamon/applets/Cinnamenu@json")
    if not (_lexists(root, "usr/lib/locale/locale-archive") or _lexists(root, "usr/lib/locale/vi_VN.utf8")):
        fails.append("FAIL paths: neither usr/lib/locale/locale-archive nor usr/lib/locale/vi_VN.utf8 is there")
    target = "usr/share/plymouth/themes/caramos-khe/caramos-khe.plymouth"
    default = "usr/share/plymouth/themes/default.plymouth"
    if not _lexists(root, default):
        fails.append(f"FAIL paths: {default} is not there")
    elif _resolve(root, default) != _resolve(root, target) or not _resolve(root, target).is_file():
        fails.append(f"FAIL paths: {default} does not lead to {target}")
    for rel in ("etc/caramos-customized", "etc/apt/apt.conf.d/99caramos-build-retries", "tmp/caramos-local"):
        if _lexists(root, rel):
            fails.append(f"FAIL paths: {rel} is there")
    # The Xfce defaults of 1.x, which the overlay wrote there, are in /usr/share/caramos/xfce now.
    for here, _, files in _walk(_resolve(root, "etc/xdg/caramos-xfce")):
        for name in sorted(files):
            rel = (Path(here) / name).relative_to(top).as_posix()
            if rel != XFCE_MENU_ORDER:
                fails.append(f"FAIL paths: {rel} is there")
    for folder in ("etc/apt", "var/lib/apt/lists"):
        for here, dirs, files in _walk(_resolve(root, folder)):
            for name in sorted([*dirs, *files]):
                path = Path(here) / name
                shown = path.relative_to(top)
                if path.is_symlink():  # apt makes a link of the list of a file: source
                    named = "caramos-local" in (name + " " + os.readlink(path)).lower()
                else:
                    named = "caramos-local" in name.lower() or (path.is_file() and _file_contains(path, b"caramos-local"))
                if named:
                    fails.append(f"FAIL paths: {shown} names caramos-local")
    for here, _, files in _walk(_resolve(root, "etc")):
        for name in sorted(files):
            if name.endswith((".dpkg-new", ".dpkg-dist", ".caramos-adopt")):
                fails.append(f"FAIL paths: {(Path(here) / name).relative_to(top)} is left over")
    return fails


def _check_names(root: Path, version: str) -> list[str]:
    text = _read_text(root, "usr/lib/ubiquity/ubiquity/misc.py")
    if text is None:
        return ["FAIL names: usr/lib/ubiquity/ubiquity/misc.py is not there"]
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return ["FAIL names: misc.py of Ubiquity cannot be read"]
    last = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    code = ast.unparse(last["get_release"]) if "get_release" in last else ""
    if "'CaramOS'" not in code:
        return ["FAIL names: misc.py of Ubiquity does not end in our get_release, which hook 0200 writes"]
    found = re.search(r"version='([^']*)'", code)
    if not found or found[1] != version:
        return [f"FAIL names: the installer calls itself CaramOS {found[1] if found else 'without a version'}, the packages are "
                f"{version}. Hook 0200 writes CARAMOS_VERSION of scripts/config.sh there; caramos-ota has PRODUCT_VERSION"]
    return []


def lost_since_1x(names: Iterable[str], edition: str, last: Path = LAST_1X, dropped: Path = DROPPED_PACKAGES,
                  removed: Iterable[str] = ()) -> list[str]:
    """One FAIL line for each package that a computer installed from the last image of 1.x has, that is not in `names`
    less `removed` (what the installer of the new image takes away: its filesystem.manifest-remove), and that no row of
    dropped-packages.tsv explains. Names without `:<arch>`."""
    def of_edition(path: Path, width: int, shape: str) -> list[str]:
        rows = _tsv_rows(path, width, shape)
        if wrong := [number for number, fields in rows if fields[0] not in ("both", *EDITIONS)]:
            raise IsoError(f"{path}:{wrong[0]}: want {shape}")
        return [fields[1] for _, fields in rows if fields[0] in ("both", edition)]

    had = of_edition(last, 2, "<both|cinnamon|xfce> TAB <package>")
    known = of_edition(dropped, 3, "<both|cinnamon|xfce> TAB <package or pattern> TAB <reason>")
    return [f"FAIL lost: {name} was in CaramOS 1.x, is not here, and has no row in {dropped.name}"
            for name in sorted(set(had) - (set(names) - set(removed)))
            if not any(fnmatch.fnmatchcase(name, one) for one in known)]


def last_1x(cinnamon: str, xfce: str, cinnamon_remove: str, xfce_remove: str) -> str:
    """last-1.x.tsv of two manifests, each without the names of its filesystem.manifest-remove (what the installer
    removes, so what a computer installed from that image keeps), without the lines at its top."""
    first, second = _names_in(cinnamon) - _names_in(cinnamon_remove), _names_in(xfce) - _names_in(xfce_remove)
    where = {name: "both" if name in first & second else "cinnamon" if name in first else "xfce" for name in first | second}
    return "".join(f"{edition}\t{name}\n" for name, edition in sorted(where.items()))


def _names_in(text: str) -> set[str]:
    return {line.partition("\t")[0].split(":")[0] for line in text.splitlines() if line.strip()}


def check_root(root: Path, edition: str, version: str, manifest_remove: Path) -> list[str]:
    """One `FAIL <check>: <what>` line for each fault of an unpacked image."""
    stanzas = status_paragraphs(root)
    pkgs = _installed_of(stanzas)
    return [
        *_check_packages(root, edition, pkgs, stanzas),
        *_check_versions(root, edition, pkgs),
        *_check_sent(root, pkgs),
        *(lost_since_1x(pkgs, edition, removed=_names_of(manifest_remove)) if _series_of(root) != "noble" else []),
        *_check_kernel(root, pkgs),
        *_check_removed(pkgs),
        *_check_installer(pkgs, manifest_remove),
        *_check_seed(root, version),
        *_check_manual(root, edition, pkgs),
        *_check_paths(root, edition),
        *_check_names(root, version),
    ]


# -------------------------------------------------------------------------------------------- check-medium


def _newest_initrd(root: Path) -> Path | None:
    boot = _resolve(root, "boot")
    names = sorted(n for n in os.listdir(boot) if n.startswith("initrd.img-")) if boot.is_dir() else []
    if not names:
        return None
    names.sort(key=functools.cmp_to_key(lambda a, b: compare_versions(a[11:], b[11:])))
    return boot / names[-1]


def _summed_blocks(root: Path) -> int:
    """The blocks of every inode under ROOT once (hard links once), in bytes, as `du` counts them."""
    seen = set()
    total = 0
    for here, dirs, files in os.walk(Path(os.path.abspath(root))):
        for path in (Path(here), *(Path(here) / n for n in (*dirs, *files))):
            info = os.lstat(path)
            if (info.st_dev, info.st_ino) not in seen:
                seen.add((info.st_dev, info.st_ino))
                total += info.st_blocks * 512
    return total


def check_medium(medium: Path, root: Path, edition: str, kernel_block: int = 131072) -> list[str]:
    fails = []
    casper = medium / "casper"
    try:
        with open(casper / "filesystem.squashfs", "rb") as handle:
            header = handle.read(16)
        block = int.from_bytes(header[12:16], "little") if header[:4] == b"hsqs" else None
    except OSError:
        block = None
    if block != kernel_block:
        fails.append(f"FAIL medium: filesystem.squashfs has block size {block}, needs {kernel_block}")
    try:
        if (casper / "filesystem.manifest").read_text(encoding="utf-8") != manifest(root):
            fails.append("FAIL medium: casper/filesystem.manifest is not the manifest of the image")
    except OSError:
        fails.append("FAIL medium: casper/filesystem.manifest is not there")
    try:
        size = (casper / "filesystem.size").read_text(encoding="utf-8")
        if not (size.isascii() and size.isdigit()):
            fails.append(f"FAIL medium: filesystem.size is not a whole number without a newline: {size!r}")
        else:
            summed = _summed_blocks(root)
            if abs(int(size) - summed) > summed * 0.01:
                fails.append(f"FAIL medium: filesystem.size is {size}, the files of ROOT sum to {summed}")
    except OSError:
        fails.append("FAIL medium: casper/filesystem.size is not there")
    try:
        if "ubiquity" not in _names_of(casper / "filesystem.manifest-remove"):
            fails.append("FAIL medium: filesystem.manifest-remove does not name ubiquity")
    except OSError:
        fails.append("FAIL medium: casper/filesystem.manifest-remove is not there")
    initrd = _newest_initrd(root)
    try:
        if initrd is None:
            fails.append("FAIL medium: ROOT has no boot/initrd.img-*")
        elif (casper / "initrd.lz").read_bytes() != initrd.read_bytes():
            fails.append(f"FAIL medium: casper/initrd.lz is not {initrd.name}")
    except OSError:
        fails.append("FAIL medium: casper/initrd.lz is not there")
    # The initrd has the modules of its own kernel only.
    kernel = initrd.with_name(initrd.name.replace("initrd.img-", "vmlinuz-", 1)) if initrd else None
    if kernel and kernel.is_file():
        try:
            if (casper / "vmlinuz").read_bytes() != kernel.read_bytes():
                fails.append(f"FAIL medium: casper/vmlinuz is not {kernel.name}")
        except OSError:
            fails.append("FAIL medium: casper/vmlinuz is not there")
    try:
        lines = (medium / "md5sum.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        fails.append("FAIL medium: md5sum.txt is not there")
    else:
        listed = {}
        for line in lines:
            if len(parts := line.split(None, 1)) == 2:
                listed[parts[1].strip().lstrip("*").removeprefix("./")] = parts[0]
        for rel, wanted in sorted(listed.items()):
            path = medium / rel
            if not path.is_file():
                fails.append(f"FAIL medium: md5sum.txt names {rel}, which is not there")
                continue
            digest = hashlib.md5()
            with open(path, "rb") as handle:
                while chunk := handle.read(1 << 20):
                    digest.update(chunk)
            if digest.hexdigest() != wanted.lower():
                fails.append(f"FAIL medium: md5sum.txt has the wrong hash for {rel}")
        there = {p.relative_to(medium).as_posix() for p in medium.rglob("*") if p.is_file() and not p.is_symlink()}
        for rel in sorted(there - listed.keys() - set(NOT_IN_MD5SUM)):
            fails.append(f"FAIL medium: md5sum.txt has no line for {rel}")
    return fails


# ------------------------------------------------------------------------------------------------ changes


def _tsv_rows(path: Path, width: int, shape: str) -> list[tuple[int, list[str]]]:
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != width or not all(f.strip() for f in fields):
            raise IsoError(f"{path}:{number}: want {shape}")
        rows.append((number, fields))
    return rows


def _package_rows(expected: Path, edition: str) -> list[tuple[str, str]]:
    shape = "<both|cinnamon|xfce> TAB <+|-|<> TAB <package> TAB <reason>"
    rows = []
    for number, fields in _tsv_rows(expected, 4, shape):
        if fields[0] not in ("both", *EDITIONS) or fields[1] not in ("+", "-", "<"):
            raise IsoError(f"{expected}:{number}: want {shape}")
        if fields[0] in ("both", edition):
            rows.append((fields[1], fields[2]))
    return rows


def _manifest_versions(text: str) -> dict[str, str]:
    """Version by name; the `:<arch>` of a name is left out when only one architecture of it is in the manifest, as
    qa_golden.py and the rows of expected-packages.tsv name packages."""
    pairs = []
    for line in text.splitlines():
        if line.strip():
            label, _, version = line.partition("\t")
            pairs.append((label, version.strip()))
    count: dict[str, int] = {}
    for label, _ in pairs:
        count[label.split(":")[0]] = count.get(label.split(":")[0], 0) + 1
    return {(label.split(":")[0] if count[label.split(":")[0]] == 1 else label): version for label, version in pairs}


def package_changes(old: str, new: str, edition: str, expected: Path) -> list[str]:
    """FAIL lines, and `newer <package> <old> <new>` lines that are no fault, for two manifests.

    A row `<` in the rule file accepts a lower version of that package, with its reason."""
    before, after = _manifest_versions(old), _manifest_versions(new)
    rows = _package_rows(expected, edition)
    plus = {name for sign, name in rows if sign == "+"}
    minus = {name for sign, name in rows if sign == "-"}
    lower_ok = {name for sign, name in rows if sign == "<"}
    out: list[str] = []
    added, lost = sorted(after.keys() - before.keys()), sorted(before.keys() - after.keys())
    out += [f"FAIL changes: {n} {after[n]} is new and has no row in {expected.name}" for n in added if n not in plus]
    out += [f"FAIL changes: {n} {before[n]} is lost and has no row in {expected.name}" for n in lost if n not in minus]
    out += [f"FAIL changes: {n} should be new in the second ISO, and is not" for n in sorted(plus - set(added))]
    out += [f"FAIL changes: {n} should be lost in the second ISO, and is not" for n in sorted(minus - set(lost))]
    lowered = set()
    for name in sorted(before.keys() & after.keys()):
        order = compare_versions(before[name], after[name])
        if order > 0:
            lowered.add(name)
            if name not in lower_ok:
                out.append(f"FAIL changes: {name} is lower in the second ISO: {before[name]} then {after[name]}")
        elif order < 0:
            out.append(f"newer {name} {before[name]} {after[name]}")
    out += [f"FAIL changes: {n} should be lower in the second ISO, and is not" for n in sorted(lower_ok - lowered)]
    return out


def rules_of(lines: Iterable[str]) -> list[str]:
    """Each `newer` line as a rule of the allow file of qa_golden.py."""
    out = []
    for line in lines:
        if line.startswith("newer "):
            _, name, old, new = line.split(" ", 3)
            out.append(f"packages:{name}  # newer because the second ISO was built later: {old} then {new}")
    return out


# ------------------------------------------------------------------------------------------------- files


def _unescape(text: str) -> tuple[str, str]:
    """The first word of an unsquashfs -pf line, its escapes undone, and the rest after the space."""
    out = []
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            out.append(text[i + 1])
            i += 2
        elif c == " ":
            return "".join(out), text[i + 1:]
        else:
            out.append(c)
            i += 1
    return "".join(out), ""


def _read_line(stream: BinaryIO) -> str | None:
    """One line of the stream; a newline behind an odd number of backslashes belongs to the line."""
    line = stream.readline()
    if not line:
        return None
    while line.endswith(b"\n"):
        body = line[:-1]
        if (len(body) - len(body.rstrip(b"\\"))) % 2 == 0:
            break
        more = stream.readline()
        if not more:
            break
        line += more
    text = line.decode("utf-8", "surrogateescape")
    return text[:-1] if text.endswith("\n") else text


def _scratch(path: str) -> bool:
    """Below a left-out folder (the folder itself is compared) or in a __pycache__."""
    return "__pycache__" in path.split("/") or any(path.startswith(p + "/") for p in SCRATCH_PREFIXES)


def _dpkg_file(path: str) -> bool:
    return path in (DPKG_STATUS, DPKG_DIVERSIONS) or (path.startswith(DPKG_INFO) and path.endswith(".list"))


class Image:
    """What one squashfs gives: a record for each path, and the files of dpkg."""

    def __init__(self) -> None:
        # path -> (type, mode, uid, gid, size, extra); extra: link target of a link, "major minor" of a device node,
        # sha256 (bytes) of a file
        self.records: dict[str, tuple] = {}
        self.status = b""
        self.diversions = b""
        self.lists: dict[str, bytes] = {}
        self.release = b""  # the content of etc/caramos-release, when it is a file

    def versions(self) -> dict[str, str]:
        stanzas = paragraphs(self.status.decode("utf-8", "replace"))
        return {name: p.get("Version", "") for name, p in _installed_of(stanzas).items()}

    def there(self) -> set[str]:
        """The packages whose files should be in the image: installed, or left unfinished (`triggers-awaited`...)."""
        stanzas = paragraphs(self.status.decode("utf-8", "replace"))
        return {p["Package"] for p in stanzas if "Package" in p and _state(p) not in ("config-files", "not-installed")}

    def require_dpkg(self, where: str) -> None:
        if not self.status.strip() or not self.lists or DPKG_DIVERSIONS not in self.records:
            raise IsoError(f"{where}: the image has no readable dpkg status, file lists or diversions")


def parse_stream(stream: BinaryIO) -> Image:
    """Read what `unsquashfs -pf -` prints: a line for every path, then the data of the files, by place."""
    image = Image()
    files: list[tuple[str, str, str, str, int, int]] = []  # path, mode, uid, gid, size, place
    links: dict[str, list[str]] = {}  # the target of hard links -> their names
    while True:
        line = _read_line(stream)
        if line is None:
            raise IsoError("the stream of unsquashfs ended before its data")
        if line == "# START OF DATA - DO NOT MODIFY":
            if _read_line(stream) != "#":
                raise IsoError("the line after START OF DATA is not `#`")
            break
        if line == "" or line == "#" or line.startswith("# "):
            # A path that starts with `#` has its next space escaped, so it is no comment. An empty line comes from a
            # symlink whose target ends in a newline (Tela-circle's CherryStudio.svg): it is the rest of that line.
            continue
        path, rest = _unescape(line)
        kind, _, rest = rest.partition(" ")
        if kind == "L":
            links.setdefault(_unescape(rest)[0], []).append(path)
            continue
        fields = rest.split(" ", 4)  # mtime mode uid gid, then what the type adds
        if len(fields) < 4:
            raise IsoError(f"cannot read the line of {path!r}")
        extra = fields[4] if len(fields) > 4 else ""
        if kind == "R":
            numbers = extra.split(" ")
            files.append((path, fields[1], fields[2], fields[3], int(numbers[0]), int(numbers[1])))
        elif not _scratch(path):
            image.records[path] = (kind, fields[1], fields[2], fields[3], 0, extra if kind in ("S", "B", "C") else "")
    # The data comes in the order of the places; two paths can name the same place.
    groups: dict[tuple[int, int], list[tuple]] = {}
    for entry in files:
        groups.setdefault((entry[5], entry[4]), []).append(entry)
    position = 0
    held: dict[str, tuple] = {}  # a file below a left-out folder that a hard link outside it names
    for (place, size), group in sorted(groups.items()):
        names = [e[0] for e in group] + [n for e in group for n in links.get(e[0], [])]
        wanted = [e for e in group if not _scratch(e[0]) or _dpkg_file(e[0])]
        counts = any(not _scratch(n) for n in names)
        if size and place != position:
            raise IsoError(f"data at {place}, expected {position}")
        hasher = hashlib.sha256() if counts or wanted else None
        keep = bytearray() if any(_dpkg_file(e[0]) or e[0] == RELEASE_FILE for e in wanted) else None
        left = size
        while left:
            chunk = stream.read(min(left, 1 << 20))
            if not chunk:
                raise IsoError("the stream of unsquashfs ended inside the data")
            if hasher is not None:
                hasher.update(chunk)
            if keep is not None:
                keep += chunk
            left -= len(chunk)
        position += size
        digest = hasher.digest() if hasher else b""
        for path, mode, uid, gid, size_, _ in group:
            record = ("R", mode, uid, gid, size_, digest)
            if path in (e[0] for e in wanted):
                image.records[path] = record
            elif counts:
                held[path] = record
            if path == DPKG_STATUS:
                image.status = bytes(keep)
            elif path == DPKG_DIVERSIONS:
                image.diversions = bytes(keep)
            elif _dpkg_file(path):
                image.lists[path[len(DPKG_INFO):-5].split(":")[0]] = bytes(keep)
            elif path == RELEASE_FILE:
                image.release = bytes(keep)
    for target, names in links.items():
        record = image.records.get(target) or held.get(target)
        for path in names:
            if record is not None and not _scratch(path):
                image.records[path] = record
    return image


def read_image(iso: Path, offset: int, processors: int = 4) -> Image:
    command = ["unsquashfs", "-no-xattrs", "-processors", str(processors), "-o", str(offset), "-pf", "-", str(iso)]
    with tempfile.TemporaryFile() as errors:  # a pipe that nobody reads would stop unsquashfs
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors)
        try:
            image = parse_stream(process.stdout)
            while process.stdout.read(1 << 20):
                pass
        except IsoError:
            process.kill()
            raise
        finally:
            process.stdout.close()
            code = process.wait()
        errors.seek(0)
        error = errors.read().decode("utf-8", "replace")
    if code != 0:
        raise IsoError(f"unsquashfs failed on {iso}: {error.strip()[-300:]}")
    image.require_dpkg(str(iso))
    return image


def _run(command: list[str]) -> str:
    result = subprocess.run(command, capture_output=True, text=True, errors="replace")
    if result.returncode != 0:
        raise IsoError(f"{command[0]} failed: {result.stderr.strip()[-300:]}")
    return result.stdout


def _unquote(text: str) -> str:
    """A path as xorriso quotes it: '...' with each apostrophe written as '"'"'."""
    return text.replace("'\"'\"'", "'")


class Medium:
    """The files of an ISO outside the squashfs, its label, boot lines and the parts of a USB stick."""

    def __init__(self, iso: Path) -> None:
        self.iso = iso
        self.places: dict[str, tuple[int, int]] = {}  # path -> (first block, size)
        listing = _run(["xorriso", "-indev", str(iso), "-find", "/", "-type", "f", "-exec", "report_lba"])
        for line in listing.splitlines():
            match = re.match(r"File data lba:\s*\d+ ,\s*(\d+) ,\s*\d+ ,\s*(\d+) , '(.*)'$", line)
            if match:
                self.places[_unquote(match.group(3)).lstrip("/")] = (int(match.group(1)), int(match.group(2)))
        if "casper/filesystem.squashfs" not in self.places:
            raise IsoError(f"{iso}: there is no casper/filesystem.squashfs")
        self.links: dict[str, str] = {}
        for line in _run(["xorriso", "-indev", str(iso), "-find", "/", "-type", "l", "-exec", "lsdl"]).splitlines():
            match = re.search(r" '(.*)' -> '(.*)'$", line)
            if match:
                self.links[_unquote(match.group(1)).lstrip("/")] = _unquote(match.group(2))
        self.folders = {_unquote(m.group(1)).lstrip("/") for line in
                        _run(["xorriso", "-indev", str(iso), "-find", "/", "-type", "d"]).splitlines()
                        if (m := re.fullmatch(r"'(.*)'", line)) and m.group(1) != "/"}
        info = _run(["xorriso", "-indev", str(iso), "-pvd_info"]).splitlines()
        self.label = next((ln.split(":", 1)[1].strip() for ln in info if ln.startswith("Volume Id")), "")
        self.volume_info = [ln for ln in info if re.match(
            r"(Volume Set|Publisher|Preparer|App|System) Id|CopyrightFile|Abstract File|Biblio File", ln)]
        self.boot = []
        for line in _run(["xorriso", "-indev", str(iso), "-report_el_torito", "plain"]).splitlines():
            if line.startswith("El Torito boot img"):
                line = line.rsplit(None, 1)[0]  # the block number
            elif line.startswith("El Torito catalog"):
                line = "El Torito catalog : " + line.split()[-1]
            if line.startswith("El Torito"):
                self.boot.append(line)
        # What a USB stick starts from lies outside the file tree: the MBR and the appended partitions.
        self.system_area, self.partitions = [], []
        for line in _run(["xorriso", "-indev", str(iso), "-report_system_area", "plain"]).splitlines():
            if line.startswith("System area summary"):
                # `cyl-align-*` follows from the size of the ISO alone, and so do the options, which are not read.
                self.system_area.append(re.sub(r"\s*cyl-align-\w+", "", line))
            elif match := re.match(r"MBR partition\s*:\s*(\d+)\s+(0x\w+)\s+(0x\w+)\s+(\d+)\s+(\d+)", line):
                self.system_area.append(f"partition {match[1]} status {match[2]} type {match[3]}")
                if match[3] == "0xef":
                    self.partitions.append((int(match[4]), int(match[5])))

    def read(self, path: str) -> bytes:
        """The content of a file of the medium (outside the squashfs)."""
        block, size = self.places[path]
        with open(self.iso, "rb") as handle:
            handle.seek(block * 2048)
            data = handle.read(size)
        if len(data) != size:
            raise IsoError(f"{self.iso} is cut short")
        return data

    def squashfs_offset(self) -> int:
        return self.places["casper/filesystem.squashfs"][0] * 2048

    def _hash(self, handle: BinaryIO, start: int, size: int) -> bytes:
        hasher = hashlib.sha256()
        handle.seek(start)
        left = size
        while left:
            chunk = handle.read(min(left, 1 << 20))
            if not chunk:
                raise IsoError(f"{self.iso} is cut short")
            hasher.update(chunk)
            left -= len(chunk)
        return hasher.digest()

    def digests(self) -> dict[str, tuple[int, bytes]]:
        """Size and sha256 of every file, less the ones that check-medium or the image's comparison have; folders and
        links (their target), the MBR code (its first 432 bytes) and the EFI partition."""
        out: dict[str, tuple[int, bytes]] = {}
        with open(self.iso, "rb") as handle:
            for path, (block, size) in sorted(self.places.items()):
                if path not in MEDIUM_LEFT_OUT:
                    out[path] = (size, self._hash(handle, block * 2048, size))
            for index, (start, blocks) in enumerate(self.partitions):
                out["efi-partition" if index == 0 else f"efi-partition-{index + 1}"] = (
                    blocks * 512, self._hash(handle, start * 512, blocks * 512))
            if self.system_area:
                out["mbr-code"] = (432, self._hash(handle, 0, 432))
        for path, target in self.links.items():
            out[path] = (len(target), b"link:" + target.encode())
        for path in self.folders:
            out.setdefault(path, (0, b"folder"))
        return out


Difference = tuple[str, str, str, str]  # area, kind, path, detail


def _generated(path: str) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern, _ in GENERATED)


def _compare_records(old: dict[str, tuple], new: dict[str, tuple]) -> list[Difference]:
    out: list[Difference] = []
    for path in sorted(old.keys() | new.keys()):
        if _scratch(path):
            continue
        a, b = old.get(path), new.get(path)
        if a is None:
            out.append(("image", "+", path, b[0]))
        elif b is None:
            out.append(("image", "-", path, a[0]))
        elif a[0] != b[0]:
            out.append(("image", "type", path, f"{a[0]} then {b[0]}"))
        else:
            if a[1] != b[1]:
                out.append(("image", "mode", path, f"{a[1]} then {b[1]}"))
            if a[2:4] != b[2:4]:
                out.append(("image", "owner", path, f"{a[2]}:{a[3]} then {b[2]}:{b[3]}"))
            if a[0] == "S" and a[5] != b[5]:
                out.append(("image", "link", path, f"{a[5]} then {b[5]}"))
            if a[0] in ("B", "C") and a[5] != b[5]:
                out.append(("image", "content", path, f"device {a[5]} then {b[5]}"))
            if a[0] == "R":
                if _generated(path):
                    if (a[4] == 0) != (b[4] == 0):
                        out.append(("image", "content", path, f"size {a[4]} then {b[4]}"))
                elif a[4:] != b[4:]:
                    out.append(("image", "content", path, f"size {a[4]} then {b[4]}"))
    return out


def _normal(path: str) -> str:
    """A path of a file list of dpkg as the image has it: merged /usr, no leading slash."""
    path = path.strip().lstrip("/")
    head, _, tail = path.partition("/")
    if head in ("bin", "sbin", "lib", "lib32", "lib64", "libx32"):
        return f"usr/{head}/{tail}" if tail else f"usr/{head}"
    return path


def _each_listed_path(image: Image) -> Iterator[tuple[str, str]]:
    """(path, package) for every path that the file list of a package names whose files should be there; a diverted
    file at its new place."""
    diverted: dict[str, tuple[str, str]] = {}
    lines = image.diversions.decode("utf-8", "replace").splitlines()
    for i in range(0, len(lines) - 2, 3):
        diverted[_normal(lines[i])] = (_normal(lines[i + 1]), lines[i + 2])
    there = image.there()
    for package, blob in image.lists.items():
        if package not in there:
            continue
        for raw in blob.decode("utf-8", "replace").splitlines():
            path = _normal(raw)
            moved = diverted.get(path)
            if moved and moved[1] != package:
                path = moved[0]
            yield path, package


def _owners(image: Image, wanted: set[str]) -> dict[str, set[str]]:
    """For each wanted path the packages whose file lists give it."""
    out: dict[str, set[str]] = {}
    for path, package in _each_listed_path(image):
        if path in wanted:
            out.setdefault(path, set()).add(package)
    return out


def _missing(new: Image) -> list[Difference]:
    """Every path that a package of the second image lists and the image lacks (a file of a new package that is
    missing shows in no difference), unless it is left out."""
    out = []
    seen = set()
    for path, package in _each_listed_path(new):
        if path in ("", ".") or path in seen or _scratch(path) or path in new.records:
            continue
        seen.add(path)
        if not any(path == p for p in SCRATCH_PREFIXES):
            out.append(("image", "missing", path, f"listed by {package}"))
    return sorted(out, key=lambda d: d[2])


def _explain(differences: list[Difference], old: Image, new: Image) -> tuple[list[Difference], list[tuple[str, str, str]]]:
    """Take away the presence and content differences that the file lists of dpkg explain, and say which. Mode, owner,
    type and link are never explained.

    - a new path: its package only in the second image, or in both with another version (or caramos-ota,
      caramos-app-center, which move on between two builds), and no list of the first image names the path;
    - a lost path: the same for the first image's lists, and no list of the second image names it, and no package of
      ours that the second image still has;
    - other content of a path: such a package in the lists of both.

    A package that dpkg left unfinished in one of the images explains nothing."""
    wanted = {path for area, kind, path, _ in differences if area == "image" and kind in ("+", "-", "content")}
    old_versions, new_versions = old.versions(), new.versions()
    old_owners, new_owners = _owners(old, wanted), _owners(new, wanted)
    new_there = new.there()
    unfinished = (old.there() - old_versions.keys()) | (new_there - new_versions.keys())

    def moves(package: str) -> bool:
        if package in unfinished:
            return False
        return package in MOVING_PACKAGES or old_versions.get(package) != new_versions.get(package)

    kept, explained = [], []
    for difference in differences:
        _, kind, path, _ = difference
        owners: set[str] = set()
        if kind == "+" and path not in old_owners:
            owners = new_owners.get(path, set())
        elif kind == "-" and path not in new_owners:
            owners = {p for p in old_owners.get(path, set()) if not is_ours(p) or p not in new_there}
        elif kind == "content":
            owners = old_owners.get(path, set()) & new_owners.get(path, set())
        why = sorted(p for p in owners if moves(p))
        if difference[0] == "image" and why:
            explained.append((kind, path, why[0]))
        else:
            kept.append(difference)
    return kept, explained


def _file_rows(expected: Path, edition: str) -> list[list]:
    shape = "<both|cinnamon|xfce> TAB <medium|image> TAB <+|-|type|mode|owner|link|content|missing> TAB <path> TAB <reason>"
    rows = []
    for number, fields in _tsv_rows(expected, 5, shape):
        if (fields[0] not in ("both", *EDITIONS) or fields[1] not in ("medium", "image")
                or fields[2] not in ROW_KINDS):
            raise IsoError(f"{expected}:{number}: want {shape}")
        if fields[0] in ("both", edition):
            rows.append([fields[1], fields[2], fields[3], "\t".join(fields), False])
    return rows


def _row_matches(pattern: str, path: str) -> bool:
    if pattern.endswith("**"):
        base = pattern[:-2].rstrip("/")
        return path == base or path.startswith(base + "/")
    return path == pattern


def release_version(release: bytes) -> str | None:
    """VERSION of an etc/caramos-release, or None when it has none."""
    match = re.search(rb'^VERSION="?([^"\n]+)"?\s*$', release, re.MULTILINE)
    return match[1].decode("utf-8", "replace") if match else None


def _without_number(data: bytes, version: str | None) -> bytes:
    return data.replace(version.encode(), VERSION_PLACEHOLDER.encode()) if version else data


def _only_the_number(difference: Difference, media: list["Medium"], images: list[Image]) -> bool:
    """Whether a content difference of the boot menus, the disc name or etc/caramos-release is the number of the
    version alone: equal once each side's own VERSION of etc/caramos-release is taken out. Needs that VERSION on both
    sides; a side without it keeps every difference."""
    area, kind, path, _ = difference
    versions = [release_version(image.release) for image in images]
    if kind != "content" or None in versions:
        return False
    if area == "medium" and path == "volume-label":
        sides = [m.label.encode() for m in media]
    elif area == "medium" and path in NUMBERED_MEDIUM:
        sides = [m.read(path) for m in media]
    elif area == "image" and path == RELEASE_FILE and all(image.release for image in images):
        sides = [image.release for image in images]
    else:
        return False
    return _without_number(sides[0], versions[0]) == _without_number(sides[1], versions[1])


def file_changes(old_iso: Path, new_iso: Path, edition: str, expected: Path, show_explained: bool = False) -> list[str]:
    """Every difference between two ISOs that no row of the rule file and no package of dpkg explains. The last line
    counts what dpkg explained, by kind; with `show_explained` each of those paths comes first, with its package."""
    rows = _file_rows(expected, edition)
    media = [Medium(old_iso), Medium(new_iso)]
    differences: list[Difference] = []
    a, b = media[0].digests(), media[1].digests()
    for path in sorted(a.keys() | b.keys()):
        if path not in a:
            differences.append(("medium", "+", path, f"size {b[path][0]}"))
        elif path not in b:
            differences.append(("medium", "-", path, f"size {a[path][0]}"))
        elif a[path] != b[path]:
            differences.append(("medium", "content", path, f"size {a[path][0]} then {b[path][0]}"))
    if media[0].label != media[1].label:
        differences.append(("medium", "content", "volume-label", f"{media[0].label!r} then {media[1].label!r}"))
    if media[0].volume_info != media[1].volume_info:
        differences.append(("medium", "content", "volume-info", "the volume descriptor differs"))
    if media[0].boot != media[1].boot:
        differences.append(("medium", "content", "el-torito", "the El Torito lines differ"))
    if media[0].system_area != media[1].system_area:
        a_lines, b_lines = ("; ".join(m.system_area) or "nothing" for m in media)
        differences.append(("medium", "content", "system-area", f"{a_lines!r} then {b_lines!r}"))
    old = read_image(old_iso, media[0].squashfs_offset())
    new = read_image(new_iso, media[1].squashfs_offset())
    differences += _compare_records(old.records, new.records)
    differences, explained = _explain(differences, old, new)
    differences += _missing(new)
    differences = [d for d in differences if not _only_the_number(d, media, [old, new])]
    out = [f"explained {kind} {path} {package}" for kind, path, package in explained] if show_explained else []
    for area, kind, path, detail in differences:
        matching = [r for r in rows if r[0] == area and r[1] == kind and _row_matches(r[2], path)]
        for row in matching:
            row[4] = True
        if not matching:
            out.append(f"FAIL files: {area} {kind} {path}: {detail}, and no row in {expected.name}")
    out += [f"FAIL files: this row matches nothing: {row[3]}" for row in rows if not row[4]]
    by_kind = {kind: sum(1 for k, _, _ in explained if k == kind) for kind in ("+", "-", "content")}
    out.append(f"explained by dpkg: {len(explained)} paths (+ {by_kind['+']}, - {by_kind['-']}, "
               f"content {by_kind['content']})")
    return out


# ----------------------------------------------------------------------------------------------------- CLI


def _emit(lines: Iterable[str], stream=None) -> int:
    failed = False
    for line in lines:
        print(line, file=stream or sys.stdout)
        failed = failed or line.startswith("FAIL")
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="iso_image.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("recommended", help="what our packages recommend and the image lacks")
    p.add_argument("root", type=Path)
    p = sub.add_parser("manual", help="what has to be marked as installed by hand")
    p.add_argument("root", type=Path)
    p.add_argument("--edition", required=True, choices=EDITIONS)
    p = sub.add_parser("removes", help="what the installer may take away at the end, less what our packages ask for")
    p.add_argument("root", type=Path)
    p.add_argument("--manifest-remove", required=True, type=Path)
    p = sub.add_parser("manifest", help="the manifest of an unpacked image")
    p.add_argument("root", type=Path)
    p = sub.add_parser("check-root", help="the checks of an unpacked image")
    p.add_argument("root", type=Path)
    p.add_argument("--edition", required=True, choices=EDITIONS)
    p.add_argument("--version", required=True)
    p.add_argument("--manifest-remove", required=True, type=Path)
    p = sub.add_parser("check-medium", help="the checks of a medium against its image")
    p.add_argument("medium", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("--edition", required=True, choices=EDITIONS)
    p = sub.add_parser("lost", help="what a computer of the last 1.x image keeps and a manifest of 2.x lacks")
    p.add_argument("new", type=Path)
    p.add_argument("--edition", required=True, choices=EDITIONS)
    p.add_argument("--manifest-remove", type=Path, help="of the 2.x image; not for the list of an installed computer")
    p = sub.add_parser("last-1x", help="last-1.x.tsv of the manifests and manifest-removes of a 1.x image")
    p.add_argument("cinnamon", type=Path)
    p.add_argument("xfce", type=Path)
    p.add_argument("cinnamon_remove", type=Path)
    p.add_argument("xfce_remove", type=Path)
    p = sub.add_parser("changes", help="the packages two manifests differ in")
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    p.add_argument("--edition", required=True, choices=EDITIONS)
    p.add_argument("--expected", type=Path, default=EXPECTED_PACKAGES)
    p.add_argument("--rules", action="store_true", help="print each newer package as a rule for qa_golden.py")
    p = sub.add_parser("files", help="two whole ISOs, file by file")
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    p.add_argument("--edition", required=True, choices=EDITIONS)
    p.add_argument("--expected", type=Path, default=EXPECTED_FILES)
    p.add_argument("--show-explained", action="store_true", help="print each path that dpkg explains, with its package")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "recommended":
            for name in recommended(args.root):
                print(name)
            return 0
        if args.command == "manual":
            for name in stay_by_name(installed(args.root), args.edition):
                print(name)
            return 0
        if args.command == "removes":
            for line in removes(args.root, args.manifest_remove):
                print(line)
            return 0
        if args.command == "manifest":
            sys.stdout.write(manifest(args.root))
            return 0
        if args.command == "check-root":
            return _emit(check_root(args.root, args.edition, args.version, args.manifest_remove))
        if args.command == "check-medium":
            return _emit(check_medium(args.medium, args.root, args.edition))
        if args.command == "lost":
            removed = _names_of(args.manifest_remove) if args.manifest_remove else set()
            return _emit(lost_since_1x(_names_in(args.new.read_text(encoding="utf-8")), args.edition, removed=removed))
        if args.command == "last-1x":
            sys.stdout.write(last_1x(*(path.read_text(encoding="utf-8")
                                       for path in (args.cinnamon, args.xfce, args.cinnamon_remove, args.xfce_remove))))
            return 0
        if args.command == "changes":
            lines = package_changes(args.old.read_text(encoding="utf-8"), args.new.read_text(encoding="utf-8"),
                                    args.edition, args.expected)
            if args.rules:
                for rule in rules_of(lines):
                    print(rule)
                return _emit((line for line in lines if line.startswith("FAIL")), sys.stderr)
            return _emit(lines)
        return _emit(file_changes(args.old, args.new, args.edition, args.expected, args.show_explained))
    except (IsoError, OSError) as error:
        print(f"iso_image.py: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
