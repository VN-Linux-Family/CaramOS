#!/usr/bin/env python3
"""Make the four tarballs in vendor/ from the upstream projects pinned in vendor/SOURCES.tsv.

  vendor.py fetch DIR   download the pinned commits and the pointer's release into DIR, new or empty (network)
  vendor.py build DIR   make the four .tar.xz in DIR from what fetch left there (Docker: Tela has an install script)
  vendor.py check DIR   compare the four .tar.xz in DIR, with files/ on top, with the sums below and with
                        debian/content-history; `check vendor` checks the committed ones, without network or Docker

Only this tool runs code of an upstream project, Tela's install.sh, in a container without network. The package build
only unpacks the tarballs. Which bytes were read from where: vendor/SOURCES.tsv.
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python3 -I leaves the script's own folder out of sys.path

import tree_sum  # noqa: E402

PACKAGE_DIR = HERE.parent
SOURCES = PACKAGE_DIR / "vendor/SOURCES.tsv"
FILES = PACKAGE_DIR / "files"

TELA, BIBATA, FONT, DELIGHT = TARBALLS = (
    "tela-circle.tar.xz", "bibata.tar.xz", "be-vietnam-pro.tar.xz", "cinnamon-delight.tar.xz")
TELA_FOLDERS = ("Tela-circle", "Tela-circle-light", "Tela-circle-dark")
POINTER = "usr/share/icons/Bibata-Modern-Classic-CaramOS-base"
FONTS = "usr/share/fonts/truetype/be-vietnam-pro"
THEME = "usr/share/themes/Cinnamon-Delight"
NOT_THEME = (".git", ".gitignore", "README.md")

# tree_sum of what the package installs. All six were taken from the 1.5.4 ISOs, the pointer's under its new name.
TREES = {
    "usr/share/icons/Tela-circle": "543f0ebc23d25628c4593c9c8d7fe975ad11d84fdfa8b06e4445c35c0d53c952",
    "usr/share/icons/Tela-circle-light": "b50ca9e6a3474dd1a7ebb3ff00576fe4aaedc8cd0ce83e874e627a3126cd711c",
    "usr/share/icons/Tela-circle-dark": "aff442088f1f881fb7e369ed0871382d82c34e90a5df714928d8490de9545fe7",
    f"{POINTER}/cursors": "f96edeb291c711e08d9ffa79263eb6cf9f01dbed6a71167c210f9cc4f11d27aa",
    FONTS: "d75a62233fb87a8621f50f0a8f417348444600473dd24b23f6ad4f02c89954a7",
    THEME: "d5c9901665611bdfb412e05a4aafcffd6888e02496c00cbd8bd274009dc93e83",
}

# install.sh asks lsb_release for the distribution and DESKTOP_SESSION for the desktop, and draws other icons for some
# of them: it runs in a plain ubuntu:24.04, which has no lsb_release, and without that variable.
IMAGE = "caramos-artwork-tela"
DOCKERFILE = """\
FROM ubuntu:24.04
RUN export DEBIAN_FRONTEND=noninteractive \\
 && apt-get update -qq \\
 && apt-get install -y -qq --no-install-recommends gtk-update-icon-cache >/dev/null \\
 && rm -rf /var/lib/apt/lists/*
"""
INSTALL_TELA = f"""\
trap 'chown -R "$OWNER" /out' EXIT
cp -r /src /tmp/tela
cd /tmp/tela
./install.sh standard
mkdir -p /out/usr/share/icons
cd /usr/share/icons
rm -f {" ".join(f"{name}/{tree_sum.CACHE}" for name in TELA_FOLDERS)}
cp -a {" ".join(TELA_FOLDERS)} /out/usr/share/icons/
"""


class VendorError(Exception):
    pass


def _run(*command: str | Path, **options) -> None:
    try:
        subprocess.run(command, check=True, **options)
    except OSError as error:
        raise VendorError(str(error)) from error
    except subprocess.CalledProcessError as error:
        said = f": {error.stderr.decode(errors='replace').strip()}" if error.stderr else ""
        raise VendorError(f"{command[0]} exited {error.returncode}{said}") from error


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources() -> dict[str, dict[str, str]]:
    """The rows of SOURCES.tsv by tarball."""
    with SOURCES.open(encoding="utf-8", newline="") as stream:
        rows = csv.DictReader((line for line in stream if not line.startswith("#")), delimiter="\t")
        return {row["tarball"]: row for row in rows}


# --- fetch ---

def checkout(url: str, commit: str, folder: Path) -> None:
    """The files of one commit of a git repository, which serves it by its id."""
    git = ("git", "-C", folder)
    _run("git", "init", "-q", folder)
    _run(*git, "fetch", "-q", "--depth", "1", url, commit, stderr=subprocess.PIPE)
    _run(*git, "-c", "advice.detachedHead=false", "checkout", "-q", commit)


def download(url: str, digest: str, target: Path) -> None:
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read()
    found = hashlib.sha256(data).hexdigest()
    if found != digest:
        raise VendorError(f"{url}: its sha256 is {found}, SOURCES.tsv says {digest}")
    target.write_bytes(data)


def _source(folder: Path, row: dict[str, str]) -> Path:
    """Where fetch puts a project and build looks for it: a folder for a commit, the file itself for a release."""
    if row["pin"].startswith("sha256:"):
        return folder / row["upstream"].rsplit("/", 1)[1]
    return folder / row["tarball"].removesuffix(".tar.xz")


def fetch(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise VendorError(f"{folder}: not empty")
    for row in sources().values():
        kind, _, pin = row["pin"].partition(":")
        (download if kind == "sha256" else checkout)(row["upstream"], pin, _source(folder, row))


# --- build ---

def pack(tree: Path, target: Path) -> None:
    """The same files give the same tarball: no times, no owners, no umask, one order."""
    archive = target.with_suffix("")
    _run("tar", "--sort=name", "--mtime=@0", "--owner=0", "--group=0", "--numeric-owner", "--mode=u=rwX,go=rX",
         "-cf", archive, "-C", tree, "usr")
    _run("xz", "-9e", "-T1", "-f", archive)


def _tela(source: Path, tree: Path) -> None:
    _run("docker", "build", "--quiet", "--tag", IMAGE, "-", input=DOCKERFILE.encode(), stdout=subprocess.DEVNULL)
    _run("docker", "run", "--rm", "--network", "none", "-e", f"OWNER={os.getuid()}:{os.getgid()}",
         "-v", f"{source.resolve()}:/src:ro", "-v", f"{tree.resolve()}:/out", IMAGE,
         "bash", "-euo", "pipefail", "-c", INSTALL_TELA)


def _bibata(source: Path, tree: Path) -> None:
    (tree / POINTER).mkdir(parents=True)
    _run("tar", "-xf", source, "-C", tree / POINTER, "--strip-components=1", "Bibata-Modern-Classic")


def _font(source: Path, tree: Path) -> None:
    (tree / FONTS).mkdir(parents=True)
    for path in source.rglob("*.ttf"):
        shutil.copyfile(path, tree / FONTS / path.name)


def _delight(source: Path, tree: Path) -> None:
    shutil.copytree(source, tree / THEME, symlinks=True,
                    ignore=lambda where, _: NOT_THEME if Path(where) == source else ())


def build(folder: Path) -> None:
    makers = {TELA: _tela, BIBATA: _bibata, FONT: _font, DELIGHT: _delight}
    found = {tarball: _source(folder, row) for tarball, row in sources().items()}
    for source in found.values():
        if not source.exists():
            raise VendorError(f"{source}: missing, run `vendor.py fetch` first")
    for tarball, source in found.items():
        # A file that cannot be deleted must not hide why the build failed.
        with tempfile.TemporaryDirectory(prefix="caramos-artwork-", ignore_cleanup_errors=True) as temporary:
            tree = Path(temporary)
            makers[tarball](source, tree)
            pack(tree, folder / tarball)


# --- check ---

def _expected_content() -> tuple[str, str | None]:
    """The version on top of debian/changelog, and its sum in debian/content-history."""
    top = (PACKAGE_DIR / "debian/changelog").read_text(encoding="utf-8").split("\n", 1)[0]
    version = re.search(r"\((.+?)\)", top)[1]
    history = (PACKAGE_DIR / "debian/content-history").read_text(encoding="utf-8")
    return version, dict(line.split() for line in history.splitlines()).get(version)


def _unpack(tarball: Path, root: Path) -> None:
    """Python's data filter refuses what would leave ROOT, a link too, so nothing after this writes outside it."""
    try:
        with tarfile.open(tarball) as tar:
            tar.extractall(root, filter="data")
    except tarfile.TarError as error:
        raise VendorError(f"{tarball.name}: {error}") from error


# The modes the package build gives every file and folder, from dh_fixperms of debhelper 13: `go=rX,u+rw,a-s`, then 0644
# for files with these names. The content sum counts modes, so check gives the tree the same ones whatever the umask
# and git left on the files.
MODE_0644 = ("*.so.*", "*.so", "*.la", "*.a", "*.js", "*.css", "*.scss", "*.sass", "*.jpeg", "*.jpg", "*.png", "*.gif",
             "*.cmxs", "*.node")


def as_built(root: Path) -> None:
    for where, folders, files in os.walk(root):
        for name in (*folders, *files):
            path = os.path.join(where, name)
            if os.path.islink(path):
                continue
            mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777 | 0o600
            folder = os.path.isdir(path)
            mode = mode & 0o700 | 0o044 | (0o011 if folder or mode & 0o111 else 0)
            if not folder and any(fnmatch.fnmatchcase(name, pattern) for pattern in MODE_0644):
                mode = 0o644
            os.chmod(path, mode)


def check(folder: Path) -> list[str]:
    """What differs, one line each; nothing when the tarballs hold what the package should."""
    for tarball in TARBALLS:
        if not (folder / tarball).is_file():
            raise VendorError(f"{folder / tarball}: missing")
    differences = []
    with tempfile.TemporaryDirectory(prefix="caramos-artwork-") as temporary:
        root = Path(temporary)
        for tarball in TARBALLS:
            _unpack(folder / tarball, root)
        shutil.copytree(FILES, root, symlinks=True, dirs_exist_ok=True)
        as_built(root)
        for name, expected in TREES.items():
            found = tree_sum.tree_sum(root, name)
            if found != expected:
                differences.append(f"{name}: tree_sum {found}, not {expected}")
        version, expected = _expected_content()
        found = tree_sum.content_sum(root)
        if found != expected:
            differences.append(f"debian/content-history: the content is {found}, version {version} has {expected}")
    return differences


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("fetch", "build", "check"))
    parser.add_argument("folder", type=Path, metavar="DIR")
    args = parser.parse_args()
    try:
        if args.command != "check":
            {"fetch": fetch, "build": build}[args.command](args.folder)
            return 0
        differences = check(args.folder)
        rows = sources()
        for tarball in TARBALLS:
            same = sha256(args.folder / tarball) == rows[tarball]["sha256"]
            print(f"{tarball}: {'the' if same else 'not the'} bytes SOURCES.tsv names")
    except (OSError, VendorError) as error:
        parser.exit(1, f"vendor.py: {error}\n")
    print(*differences or ["same content: the six trees and debian/content-history"], sep="\n")
    return 1 if differences else 0


if __name__ == "__main__":
    raise SystemExit(main())
