"""caramos-ota for a conversion in a fake root (plan-phase-3 Task 9; TC-MS-22).

The real package cannot be installed there: its preinst, postinst and prerm work on `/` (tests/harness.py of
caramos-desktop says so too, and unpacks it with `dpkg-deb -x`). This stand-in has every file of the real .deb, with its
control file and its list of configuration files, so caramos-package-helper and the two files of CaramOS's PPA are the
real ones and belong to caramos-ota in dpkg's database. Only the scripts differ:

- no preinst and no prerm;
- a postinst that makes `$DPKG_ROOT/var/lib/caramos-ota`, as the real one does, and leaves the flag for dconf there (D-FLAG
  of the plan), which the real one does not: that flag comes from caramos-settings-common's 30-defaults.postinst and from
  the engine (finish.py). So the flag that test_whole.py looks for after a conversion is there through this stand-in
  alone; only the sweeps of test_cuts.py, whose next start takes the flag away, test the engine's own;
- the real postrm, whose `purge` works through `$DPKG_ROOT`. Its `systemctl daemon-reload` reaches whatever `systemctl`
  is first in PATH: the tests put a stand-in there;
- no triggers: those of the real package start its postinst for work on `/`.

A conversion installs caramos-ota from CaramOS's PPA, which names that PPA. A test build for a series on trial (caramos-ota's
series/<name>/TRIAL, as resolute is before CaramOS 2.0) names the test PPA instead and says so in usr/share/caramos-ota/trial:
debian/rules does that, and no conversion ever gets such a package, as caramos-convert refuses Mint 27. The stand-in of one
is what the same build gives without TRIAL, as the main PPA has it: the same address, without the file of the trial version.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from pathlib import Path

# The files that the conversion needs from it, and checks.
NEEDED = ("etc/apt/sources.list.d/caramos-ppa.sources", "usr/share/keyrings/caramos-archive-keyring.gpg",
          "usr/lib/caramos-ota/caramos-package-helper")
# What debian/rules of caramos-ota changes in a trial version (TRIAL there): the two copies of the source, and its number.
PPA_SOURCES = ("etc/apt/sources.list.d/caramos-ppa.sources", "usr/share/caramos-ota/source/caramos-ppa.sources")
TRIAL_ADDRESS, ADDRESS = "/caram-os-test/ubuntu\n", "/caram-os/ubuntu\n"
TRIAL_FILE = "usr/share/caramos-ota/trial"
POSTINST = """\
#!/bin/sh
# Stand-in for the tests of caramos-convert (tests/ota_standin.py): the real postinst works on /.
set -e
if [ "$1" = configure ]; then
    mkdir -p "$DPKG_ROOT/var/lib/caramos-ota"
    : > "$DPKG_ROOT/var/lib/caramos-ota/dconf-update-pending"
fi
exit 0
"""


def standin(real: Path, folder: Path) -> Path:
    """caramos-ota_<version>_all.deb in `folder`, made of `real`."""
    tree = folder / "caramos-ota-standin-tree"
    shutil.rmtree(tree, ignore_errors=True)
    subprocess.run(["dpkg-deb", "-R", str(real), str(tree)], check=True)
    for path in NEEDED:
        if not (tree / path).is_file():
            raise AssertionError(f"{real.name} has no {path}: the stand-in would test nothing")
    control = tree / "DEBIAN"
    if (tree / TRIAL_FILE).exists():
        _not_a_trial(tree)
    for name in ("preinst", "prerm", "triggers"):
        (control / name).unlink(missing_ok=True)
    (control / "postinst").write_text(POSTINST, encoding="utf-8")
    (control / "postinst").chmod(0o755)
    if "purge)" not in (control / "postrm").read_text(encoding="utf-8"):
        raise AssertionError(f"the postrm of {real.name} has no purge any more")
    version = re.search(r"^Version: (.*)$", (control / "control").read_text(encoding="utf-8"), re.MULTILINE)[1]
    target = folder / f"caramos-ota_{version}_all.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zgzip", "-z1", "-b", str(tree), str(target)], check=True,
                   capture_output=True)
    shutil.rmtree(tree)
    return target


def _not_a_trial(tree: Path) -> None:
    """The trial version in `tree` (dpkg-deb -R) as the build of the release makes it, its md5sums too."""
    (tree / TRIAL_FILE).unlink()
    for path in PPA_SOURCES:
        text = (tree / path).read_text(encoding="utf-8")
        if TRIAL_ADDRESS not in text:
            raise AssertionError(f"{path} of a trial version names no test PPA: {text!r}")
        (tree / path).write_text(text.replace(TRIAL_ADDRESS, ADDRESS), encoding="utf-8")
    sums = tree / "DEBIAN/md5sums"
    lines = []
    for line in sums.read_text(encoding="utf-8").splitlines():
        name = line.split(None, 1)[1]
        if name != TRIAL_FILE:
            lines.append(f"{hashlib.md5((tree / name).read_bytes()).hexdigest()}  {name}")  # noqa: S324 - dpkg's own sums
    sums.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
