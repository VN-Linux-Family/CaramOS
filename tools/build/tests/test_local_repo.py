"""local_repo: a local apt repository of the freshly built .deb files (design 4.8, TC-MS-17, TC-PKG-06).

The fake packages are real .deb files built by dpkg-deb, and the index is the one dpkg-scanpackages writes (both from
dpkg-dev, which the runner has); the tests that need them skip without them, and fail in CI.
"""

from __future__ import annotations

import contextlib
import email.utils
import hashlib
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import local_repo

from .support import require_tools


def fake_deb(where: Path, package: str, version: str) -> Path:
    """Build an empty Architecture: all package with dpkg-deb -b, named <package>_<version>_all.deb."""
    tree = where / f"{package}-tree"
    (tree / "DEBIAN").mkdir(parents=True)
    (tree / "DEBIAN" / "control").write_text(
        f"Package: {package}\nVersion: {version}\nArchitecture: all\n"
        "Maintainer: Vietnam Linux Family <developer@vietnamlinuxfamily.net>\n"
        f"Description: fake {package}\n test package\n",
        encoding="utf-8",
    )
    deb = where / f"{package}_{version}_all.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(tree), str(deb)], check=True, capture_output=True)
    return deb


def stanzas(text: str) -> list[dict[str, str]]:
    out = []
    for block in text.strip().split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if line[:1] not in (" ", "\t") and ":" in line:
                name, _, value = line.partition(":")
                fields[name] = value.strip()
        out.append(fields)
    return out


class LocalRepoTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="local-repo-test-"))
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        self.debs = self.work / "debs"
        self.debs.mkdir()
        self.out = self.work / "repo"


class WriteRepoTests(LocalRepoTestCase):
    def setUp(self) -> None:
        require_tools("dpkg-deb", "dpkg-scanpackages")
        super().setUp()

    def test_repo_lists_every_deb(self) -> None:
        first = fake_deb(self.debs, "caramos-ota", "1.7.0~test0-0caramos1")
        second = fake_deb(self.debs, "caramos-settings-common", "1.7.0~test0-0caramos1")
        self.assertEqual(local_repo.write_repo(self.out, [first, second]), self.out)
        entries = stanzas((self.out / "Packages").read_text(encoding="utf-8"))
        self.assertEqual(
            sorted((entry["Package"], entry["Version"], entry["Filename"]) for entry in entries),
            [
                ("caramos-ota", "1.7.0~test0-0caramos1", f"./{first.name}"),
                ("caramos-settings-common", "1.7.0~test0-0caramos1", f"./{second.name}"),
            ],
        )
        self.assertTrue((self.out / first.name).is_file())
        self.assertTrue((self.out / second.name).is_file())

    def test_release_hash(self) -> None:
        deb = fake_deb(self.debs, "caramos-ota", "1.7.0~test0-0caramos1")
        local_repo.write_repo(self.out, [deb])
        packages = (self.out / "Packages").read_bytes()
        release = stanzas((self.out / "Release").read_text(encoding="utf-8"))[0]
        self.assertEqual(release["Origin"], "CaramOS-local")
        self.assertEqual(release["Label"], "CaramOS-local")
        self.assertEqual(release["Suite"], "local")
        self.assertIsNotNone(email.utils.parsedate_to_datetime(release["Date"]).tzinfo)
        lines = (self.out / "Release").read_text(encoding="utf-8").split("SHA256:\n", 1)[1].splitlines()
        self.assertIn(f" {hashlib.sha256(packages).hexdigest()} {len(packages)} Packages", lines)

    def test_refuses_an_out_that_holds_files(self) -> None:
        deb = fake_deb(self.debs, "caramos-ota", "1.7.0~test0-0caramos1")
        self.out.mkdir()
        (self.out / "old_1.0_all.deb").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "not empty"):
            local_repo.write_repo(self.out, [deb])
        self.assertEqual([path.name for path in self.out.iterdir()], ["old_1.0_all.deb"])

    def test_failure_leaves_nothing_in_out(self) -> None:
        # A folder with .deb files and no Packages is no repository, and the next build would refuse it.
        good = fake_deb(self.debs, "caramos-ota", "1.7.0~test0-0caramos1")
        no_index = mock.patch.object(local_repo.subprocess, "run",
                                     side_effect=subprocess.CalledProcessError(1, "dpkg-scanpackages"))
        full_disk = mock.patch.object(local_repo.Path, "write_text", side_effect=OSError(28, "No space left on device"))
        for what, broken, debs, error in (
            ("no index", no_index, [good], subprocess.CalledProcessError),
            ("no Release", full_disk, [good], OSError),
            ("a wrong file", contextlib.nullcontext(), [good, self.debs / "missing.deb"], ValueError),
        ):
            for existed in (False, True):
                with self.subTest(what, existed=existed):
                    if existed:
                        self.out.mkdir()
                    with broken, self.assertRaises(error):
                        local_repo.write_repo(self.out, debs)
                    self.assertEqual(self.out.exists(), existed)
                    if existed:
                        self.out.rmdir()  # only an empty folder can be removed


class TextTests(unittest.TestCase):
    def test_sources_and_pin(self) -> None:
        self.assertEqual(local_repo.sources_line(Path("/srv/caramos-local")), "deb [trusted=yes] file:/srv/caramos-local ./")
        self.assertEqual(local_repo.pin_text(), "Package: *\nPin: release o=CaramOS-local\nPin-Priority: 1001\n")


if __name__ == "__main__":
    unittest.main()
