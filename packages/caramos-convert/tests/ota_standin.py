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
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

# The files that the conversion needs from it, and checks.
NEEDED = ("etc/apt/sources.list.d/caramos-ppa.sources", "usr/share/keyrings/caramos-archive-keyring.gpg",
          "usr/lib/caramos-ota/caramos-package-helper")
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
