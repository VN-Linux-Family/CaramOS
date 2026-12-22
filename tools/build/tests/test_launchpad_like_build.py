"""launchpad-like-build.sh leaves nothing behind when a build is cut short.

The real builds run in the ota-launchpad and desktop-launchpad jobs; here a stand-in for docker plays a container that
stops in the middle, so nothing is built and no image is needed.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / ".github/scripts/launchpad-like-build.sh"
# `docker run`: finds the host folder mounted on /work, and does what the container's root did before it was cut short.
# A folder that root made there is played by one that this user may not change: rm -rf cannot empty either.
DOCKER = """#!/bin/bash
[ "$1" = run ] || exit 0
while [ $# -gt 0 ]; do
  case "$1" in *:/work) work=${1%:/work} ;; esac
  shift
done
for name in source debs; do
  made=0
  [ -d "${work}/${name}" ] || { mkdir "${work}/${name}"; made=1; }
  echo half > "${work}/${name}/half-written.deb"
  chmod 0400 "${work}/${name}/half-written.deb"
  [ "${made}" = 0 ] || chmod 0500 "${work}/${name}"
done
echo cut short >&2
exit 137
"""


class CutShortTests(unittest.TestCase):
    def test_a_build_cut_short_leaves_nothing_behind(self) -> None:
        folder = Path(tempfile.mkdtemp(prefix="launchpad-like-build-"))
        self.addCleanup(self.remove, folder)
        docker, temp = folder / "bin/docker", folder / "tmp"
        docker.parent.mkdir()
        docker.write_text(DOCKER, encoding="utf-8")
        docker.chmod(0o755)
        temp.mkdir()
        changelog = folder / "tree/packages/caramos-ota/debian/changelog"
        changelog.parent.mkdir(parents=True)
        changelog.write_text("caramos-ota (1) noble; urgency=medium\n", encoding="utf-8")
        env = dict(os.environ, PATH=f"{docker.parent}:{os.environ.get('PATH', '/usr/bin:/bin')}", TMPDIR=str(temp))
        result = subprocess.run(
            [str(SCRIPT), str(folder / "tree")], capture_output=True, text=True, env=env, check=False
        )
        self.assertEqual(result.returncode, 137, result.stderr)
        self.assertEqual(result.stderr, "cut short\n")  # and no "rm: cannot remove"
        self.assertEqual(list(temp.iterdir()), [])

    @staticmethod
    def remove(folder: Path) -> None:
        for path in [folder, *folder.rglob("*")]:
            if path.is_dir() and not path.is_symlink():
                path.chmod(0o700)
        shutil.rmtree(folder)


if __name__ == "__main__":
    unittest.main()
