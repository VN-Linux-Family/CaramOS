"""Build the Cinnamon applets and extensions of others that caramos-settings-cinnamon ships, from vendor/spices/:

    python3 -I tools/spices.py build OUT

OUT is the package's tree (debian/build.d/20-spices). Each spice of sources.json is its published files
(upstream/<uuid>/), CaramOS's own files over them (files/<uuid>/) and then CaramOS's patches in the order of their
names (patches/<uuid>/NN-<name>.patch), those of the series being built among them (tools/series.py). It goes to
OUT/usr/share/cinnamon/<kind>s/<uuid>/, without po/ and the licence files, and its translations to
OUT/usr/share/locale/<language>/LC_MESSAGES/<uuid>.mo.

The settings windows read <uuid>.mo there. A running applet cannot: Cinnamon points the domain of every applet's uuid
at the home folder. So the patches give the applets a domain of their own, "domain" in sources.json, whose .mo files
are links to the others.

Three places in Cinnamon itself read an applet's catalog from the home folder and nowhere else. For the languages in
"skel" of sources.json, new home folders get a link to it (OUT/etc/skel).

No network, nothing but Python, patch and msgfmt, and the same tree every time. vendor/spices/README.md says how to
take a newer version.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves the script's own folder out

import series  # noqa: E402

SOURCE = Path(__file__).resolve().parents[1] / "vendor/spices"
CINNAMON = "usr/share/cinnamon"
LOCALE = "usr/share/locale"
SKEL_LOCALE = "etc/skel/.local/share/locale"
NOT_SHIPPED = shutil.ignore_patterns("po", "LICENSE", "licence.txt")
# --batch alone would take a patch out again when the file already has it; with --forward patch exits 1. --fuzz=0: the
# lines around a change have to be the same.
PATCH_COMMAND = ("patch", "-p1", "--batch", "--forward", "--fuzz=0", "--no-backup-if-mismatch", "--reject-file=-")


class SpiceError(Exception):
    """What stops the build."""


def read_sources(source: Path) -> list[dict]:
    return json.loads((source / "sources.json").read_text(encoding="utf-8"))


def patch_files(source: Path, uuid: str) -> list[Path]:
    """source is <package folder>/vendor/spices."""
    found = series.entries(source.parents[1], f"vendor/spices/patches/{uuid}")
    return [found[name] for name in sorted(found) if name.endswith(".patch")]


def unpack(source: Path, uuid: str, folder: Path) -> None:
    """The published files, without what the package leaves out, and CaramOS's own files over them."""
    options = {"symlinks": True, "ignore": NOT_SHIPPED, "copy_function": _copy, "dirs_exist_ok": True}
    for part in (source / "upstream" / uuid, source / "files" / uuid):
        if part.is_dir():
            shutil.copytree(part, folder, **options)
    for path in (folder, *folder.rglob("*")):
        if path.is_dir():
            path.chmod(0o755)


def apply_patch(patch: Path, folder: Path) -> None:
    """The patch has to fit at its own lines. patch also accepts another place in the file, with "Hunk #1 succeeded at
    12 (offset 1 line)" and exit 0. The sources are fixed, so that means that somebody changed one of them."""
    result = _run([*PATCH_COMMAND, f"--directory={folder}", f"--input={patch.resolve()}"])
    if result.returncode != 0 or "Hunk #" in result.stdout:
        raise SpiceError(f"{patch.parent.name}/{patch.name} does not fit exactly:\n{result.stdout}")


def compile_catalogs(po_folder: Path, uuid: str, domain: str | None, locale: Path) -> None:
    for po in sorted(po_folder.glob("*.po")):
        folder = locale / po.stem / "LC_MESSAGES"
        _make_folder(folder)
        catalog = folder / f"{uuid}.mo"
        result = _run(["msgfmt", "-c", "-o", str(catalog), str(po)])
        print(result.stdout, end="", file=sys.stderr)
        if result.returncode != 0:
            raise SpiceError(f"msgfmt refuses {uuid}/po/{po.name}")
        catalog.chmod(0o644)
        if domain is not None:
            (folder / f"{domain}.mo").symlink_to(catalog.name)


def link_in_new_homes(uuid: str, language: str, out: Path) -> None:
    """A link for ~/.local/share/locale. adduser and useradd copy it from /etc/skel as a link, so it is absolute."""
    name = f"{language}/LC_MESSAGES/{uuid}.mo"
    if not (out / LOCALE / name).is_file():
        raise SpiceError(f"{uuid} has no catalog for {language}, which its \"skel\" names")
    link = out / SKEL_LOCALE / name
    _make_folder(link.parent)
    link.symlink_to(f"/{LOCALE}/{name}")


def build(source: Path, out: Path) -> None:
    for spice in read_sources(source):
        uuid = spice["uuid"]
        folder = out / CINNAMON / f"{spice['kind']}s" / uuid
        _make_folder(folder.parent)
        unpack(source, uuid, folder)
        for patch in patch_files(source, uuid):
            apply_patch(patch, folder)
        compile_catalogs(source / "upstream" / uuid / "po", uuid, spice["domain"], out / LOCALE)
        for language in spice["skel"]:
            link_in_new_homes(uuid, language, out)


def _copy(source: str, target: str) -> None:
    """One file with the mode git has for it, whatever the umask of the checkout was."""
    shutil.copyfile(source, target)
    os.chmod(target, 0o755 if os.stat(source).st_mode & 0o100 else 0o644)


def _make_folder(folder: Path) -> None:
    """Like mkdir -p, with the same mode for every umask."""
    if not folder.is_dir():
        _make_folder(folder.parent)
        folder.mkdir()
        folder.chmod(0o755)


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    """Both outputs of the command are in .stdout, in the order they came."""
    env = dict(os.environ, LC_ALL="C.UTF-8")
    return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the vendored Cinnamon applets and extensions.")
    parser.add_argument("command", choices=["build"])
    parser.add_argument("out", type=Path, help="the package's tree, such as debian/caramos-settings-cinnamon")
    arguments = parser.parse_args()
    try:
        build(SOURCE, arguments.out)
    except SpiceError as error:
        print(f"spices.py: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
