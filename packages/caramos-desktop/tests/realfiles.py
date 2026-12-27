"""Mint's own files that CaramOS changes, and the older forms of them found on 1.x machines, for the tests.

tests/data/mint-22.3/ holds files of the Mint packages as Linux Mint 22.3 installs them, unchanged, and index.tsv says
which patch of patches/ changes each and what comes out. tests/data/forms-1.x/index.tsv lists the forms 1.x machines
have besides Mint's file and today's patched one; the files themselves are not kept, only the diffs from Mint's file to
the form, in patches/ next to the patch, where the package needs them to get back to Mint's bytes (design 4.4). Of a
form that the package knows by the checksum of its marked lines (<file name>.1x-blocks) nothing is kept: with_blocks()
makes a file of the same kind for the tests.

tests/data/noble-xfce/ holds, in the same form, the files of the Xfce edition's packages that caramos-settings-xfce
patches or hides.

tests/data/mint-27/ holds the files of Linux Mint 27's Cinnamon (6.8) that the patches in the folders 6.8 are for. The
packages of 1.x have those patches for the middle of an upgrade to CaramOS 2.0, when Mint's new Cinnamon is there before
our new packages; on Cinnamon 6.6 they do nothing.

In all three indexes a path is the absolute path on an installed system, "-" stands for no patch, and lines that start
with "#" are comments.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

TESTS = Path(__file__).resolve().parent
PATCHES = TESTS.parent / "patches"
MINT = TESTS / "data/mint-22.3"
XFCE = TESTS / "data/noble-xfce"
MINT_27 = TESTS / "data/mint-27"
FORMS_INDEX = TESTS / "data/forms-1.x/index.tsv"
# The options the packages call patch with, on a temporary copy. --batch alone would take a patch out again when the
# file already has it, and exit 0; with --forward it exits 1. --fuzz=0: a patch applies exactly or not at all.
PATCH_COMMAND = ("patch", "--batch", "--forward", "--fuzz=0", "--silent", "--reject-file=-")


class PatchError(Exception):
    """patch could not work at all, for example with a file that is no patch."""


class MintFile(NamedTuple):
    path: str
    package: str
    version: str
    md5: str  # as dpkg records it in the package's md5sums
    patch: str | None  # the name of the patch, a folder of patches/
    patched_sha256: str | None
    file: Path  # the package's file in tests/data/mint-22.3 or tests/data/noble-xfce

    @property
    def patch_file(self) -> Path:
        """patches/<name>/<major.minor of the package>/<file name>.patch"""
        if self.patch is None:
            raise ValueError(f"no patch changes {self.path}")
        series = ".".join(self.version.split(".")[:2])
        return PATCHES / self.patch / series / f"{Path(self.path).name}.patch"


class Form(NamedTuple):
    path: str
    sha256: str
    where: str  # the 1.x machines that have it
    diff: Path  # from Mint's file to this form, or the list with the checksum of its marked lines

    @property
    def text_is_kept(self) -> bool:
        return self.diff.suffix == ".patch"


def _rows(index: Path) -> list[list[str]]:
    lines = index.read_text(encoding="utf-8").splitlines()
    return [line.split("\t") for line in lines if line and not line.startswith("#")]


def _mint_file(
    folder: Path, path: str, package: str, version: str, md5: str, patch: str, patched_sha256: str
) -> MintFile:
    file = folder / package / path.lstrip("/")
    if patch == "-":
        return MintFile(path, package, version, md5, None, None, file)
    return MintFile(path, package, version, md5, patch, patched_sha256, file)


def _form(path: str, sha256: str, where: str, diff: str) -> Form:
    return Form(path, sha256, where, PATCHES / diff)


PRISTINE: list[MintFile] = [_mint_file(MINT, *row) for row in _rows(MINT / "index.tsv")]
PRISTINE_XFCE: list[MintFile] = [_mint_file(XFCE, *row) for row in _rows(XFCE / "index.tsv")]
_APPLETS = "/usr/share/cinnamon/applets"
# As the index of the branch of CaramOS 2.0 has them; md5 from the package's md5sums on linuxmint-27-cinnamon-64bit.iso.
PRISTINE_27: list[MintFile] = [
    _mint_file(MINT_27, path, "cinnamon-common", "6.8.7+mint27", md5, patch, patched_sha256)
    for path, md5, patch, patched_sha256 in (
        (f"{_APPLETS}/calendar@cinnamon.org/applet.js", "8c4ddce00c863185362eeae1e94c5fc1", "lunar",
         "d6794a1f30192060ca81d71daa96c21c72456057a87deae2b77d87b85afcfd1e"),
        (f"{_APPLETS}/calendar@cinnamon.org/calendar.js", "f740b474bfa8ef5f7d2073e44de327a4", "lunar",
         "a68e715086a9532726a798c13d8c112dc1b0dea60afc869a8b2b5b3a1b9cf282"),
        (f"{_APPLETS}/grouped-window-list@cinnamon.org/appGroup.js", "d6e8ec1e1d32e4b283524da26a421c00", "running-dot",
         "e079341811967f03ccc3e593c3d291cfb5aeb387551717eadd5b681c3ca869ae"),
        ("/usr/share/cinnamon/js/ui/panel.js", "7f0351542cc5762e564ebc49fd6eb4af", "taskbar-room",
         "5de5468dcbd59f3d7139537429f04e1ffbe7301fb73f30114fcde6f09c72c5e8"),
    )
]
FORMS: list[Form] = [_form(*row) for row in _rows(FORMS_INDEX)]


def run_patch(patch: Path, source: Path, result: Path, *, reverse: bool = False) -> bool:
    """Write source with the patch applied, or taken out with reverse, to result; False when it does not fit (patch
    exits 1). patch writes result in that case too: only the answer counts."""
    command = [*PATCH_COMMAND, *(["--reverse"] if reverse else []), f"--output={result}", str(source), str(patch)]
    done = subprocess.run(command, capture_output=True, text=True, env=dict(os.environ, LC_ALL="C"), check=False)
    if done.returncode not in (0, 1):
        raise PatchError(f"{patch}: patch exits {done.returncode}: {(done.stderr or done.stdout).strip()}")
    return done.returncode == 0


def apply_patch(patch: Path, content: bytes, *, reverse: bool = False) -> bytes | None:
    """content with the patch applied, or taken out with reverse; None when it does not fit."""
    with tempfile.TemporaryDirectory(prefix="caramos-patch-") as folder:
        source, result = Path(folder, "source"), Path(folder, "result")
        source.write_bytes(content)
        return result.read_bytes() if run_patch(patch, source, result, reverse=reverse) else None


# What with_blocks() puts into a calendar.js, after the lines that the patch puts its own blocks after.
STAND_IN_BLOCKS = {
    "const MSECS_IN_DAY = 24 * 60 * 60 * 1000;\n":
        "// CARAMOS_LUNAR_START: a stand-in\nfunction caramosLunar() {\n\n}\n// CARAMOS_LUNAR_END\n",
    "            group.add_actor(dot_box);\n": "            // CARAMOS_LUNAR_START\n            // CARAMOS_LUNAR_END\n",
}
STAND_IN_SHA256 = hashlib.sha256("".join(STAND_IN_BLOCKS.values()).encode()).hexdigest()


def with_blocks(calendar: bytes) -> bytes:
    """Cinnamon's calendar.js as an older form of ours of which only the checksum is kept: with marked blocks, whose
    checksum a test adds to the package's list (STAND_IN_SHA256). No release ever wrote these."""
    text = calendar.decode()
    for number, (anchor, block) in enumerate(STAND_IN_BLOCKS.items()):
        if text.count(anchor) != 1:
            raise PatchError(f"calendar.js does not have this line once: {anchor!r}")
        text = text.replace(anchor, anchor + ("" if number else "\n") + block)
    return text.encode()


def form_bytes(form: Form) -> bytes:
    """The file as the 1.x machines have it, made from Mint's file and checked."""
    mint = next(item for item in PRISTINE if item.path == form.path)
    content = apply_patch(form.diff, mint.file.read_bytes())
    if content is None or hashlib.sha256(content).hexdigest() != form.sha256:
        raise PatchError(f"{form.diff} does not give the form {form.sha256[:8]} of {form.path}")
    return content
