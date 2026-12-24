"""The apt sources that an ISO build puts into the image (scripts/packages.sh, TC-ISO-01).

apt in the image has to read the CaramOS PPA and the Lotus source before the packages that own their four files are
installed. The build takes the files out of the .deb files it has just made: the same bytes and mode, so dpkg takes them
over without a question, which would stop the build.
"""

from __future__ import annotations

import io
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from harness import debs, ota_deb, require_tools

REPO = Path(__file__).resolve().parents[3]
FILES = {
    "caramos-ota": ("etc/apt/sources.list.d/caramos-ppa.sources", "usr/share/keyrings/caramos-archive-keyring.gpg"),
    "caramos-settings-common": ("etc/apt/sources.list.d/fcitx5-lotus.list", "etc/apt/keyrings/fcitx5-lotus.gpg"),
}


class BuildSourcesTests(unittest.TestCase):
    def test_sources_are_the_packages_own_bytes(self) -> None:
        require_tools("dpkg-deb")
        (common,) = (deb for deb in debs() if deb.name.startswith("caramos-settings-common_"))
        built = {"caramos-ota": ota_deb(), "caramos-settings-common": common}
        with tempfile.TemporaryDirectory(prefix="caramos-build-sources-") as temporary:
            work = Path(temporary)
            (work / "squashfs").mkdir()
            (work / "debs").mkdir()
            (work / "debs/Packages").touch()
            for package, deb in built.items():  # the build finds a package by its name
                (work / f"debs/{package}_1.7.0_all.deb").symlink_to(Path(deb).resolve())
            script = """
            set -e
            cd "$1"; SCRIPT_DIR="$2" WORK_DIR="$3"
            . scripts/utils.sh; . scripts/packages.sh
            chroot() { :; }
            umask 077
            add_apt_sources
            """
            done = subprocess.run(["bash", "-c", script, "bash", str(REPO), str(REPO), str(work)], text=True, check=False,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={"PATH": os.environ["PATH"]})
            self.assertEqual(done.returncode, 0, done.stdout)
            for package, names in FILES.items():
                data = subprocess.run(["dpkg-deb", "--fsys-tarfile", str(built[package])], capture_output=True, check=True).stdout
                with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                    for name in names:
                        with self.subTest(file=name):
                            member = tar.getmember(f"./{name}")
                            there = work / "squashfs" / name
                            self.assertEqual(there.read_bytes(), tar.extractfile(member).read())
                            self.assertEqual(there.stat().st_mode & 0o7777, member.mode)
            # apt reads the build's own repository as the user _apt.
            self.assertEqual((work / "squashfs/tmp/caramos-local/Packages").stat().st_mode & 0o044, 0o044)
            self.assertEqual((work / "squashfs/etc/apt/sources.list.d/zz-caramos-local.list").stat().st_mode & 0o777, 0o644)


if __name__ == "__main__":
    unittest.main()
