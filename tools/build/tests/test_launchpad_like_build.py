"""launchpad-like-build.sh leaves nothing behind when a build is cut short.

The real builds run in the job launchpad of pr-checks.yml; here a stand-in for docker plays a container that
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


# `docker build` writes what it was given; anything else does nothing.
RECORDING_DOCKER = """#!/bin/bash
[ "$1" = build ] || exit 0
{ echo "== $*"; cat; } >> "${DOCKER_LOG}"
"""


class ImageTests(unittest.TestCase):
    """The image of a .dsc has only what Launchpad's chroot has before `apt-get build-dep`: build-essential and
    fakeroot (rebuilds-review.md, Minor 1). The tree form keeps the tools that its packages need."""

    def images(self, form: str) -> str:
        folder = Path(tempfile.mkdtemp(prefix="launchpad-like-build-"))
        self.addCleanup(shutil.rmtree, folder)
        docker, log = folder / "bin/docker", folder / "docker.log"
        docker.parent.mkdir()
        docker.write_text(RECORDING_DOCKER, encoding="utf-8")
        docker.chmod(0o755)
        if form == "dsc":
            (folder / "x_1.dsc").write_text("Source: x\nFiles:\n d41d8cd98f00b204e9800998ecf8427e 0 x_1.tar.xz\n",
                                            encoding="utf-8")
            (folder / "x_1.tar.xz").write_text("", encoding="utf-8")
            (folder / "x_1_source.changes").write_text("Distribution: resolute\n", encoding="utf-8")
            command = [str(SCRIPT), str(folder / "x_1.dsc")]
        else:
            changelog = folder / "tree/packages/caramos-ota/debian/changelog"
            changelog.parent.mkdir(parents=True)
            changelog.write_text("caramos-ota (1) noble; urgency=medium\n", encoding="utf-8")
            command = [str(SCRIPT), str(folder / "tree")]
        env = dict(os.environ, PATH=f"{docker.parent}:{os.environ.get('PATH', '/usr/bin:/bin')}", DOCKER_LOG=str(log))
        result = subprocess.run(command, capture_output=True, text=True, env=env, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        return log.read_text(encoding="utf-8")

    def test_a_dsc_starts_from_build_essential_alone(self) -> None:
        text = self.images("dsc")
        self.assertIn("--no-install-recommends build-essential fakeroot >/dev/null", text)
        self.assertIn("caramos-lp-resolute-bare ", text)
        self.assertIn("apt-get build-dep", text)
        for tool in ("gettext", "debhelper", "python3", "gpg"):
            self.assertNotIn(tool, text)

    def test_a_tree_keeps_its_tools(self) -> None:
        text = self.images("tree")
        self.assertIn("build-essential debhelper dpkg-dev fakeroot gettext gpg gpg-agent gpgv python3", text)
        self.assertNotIn("-bare", text)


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
