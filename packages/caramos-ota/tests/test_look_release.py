"""CaramOS Looks downloads from the newest release it has seen: a list of sets that is older is not used after it
(usr/share/caramos-ota/customize/download.py)."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_customize_packaging import vendored

download = vendored("download")


def release(version: str | None, size: int = 1) -> dict:
    sets = {"icons/caramos-one": {"file": "icons-caramos-one.tar.xz", "size": size, "sha256": "0" * 64}}
    return {"schema": 1, "sets": sets} | ({} if version is None else {"version": version})


class NewestReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="caramos-look-release-"))
        self.addCleanup(shutil.rmtree, self.home)
        for name, value in (("CACHE", self.home / "cache"), ("NEWEST", self.home / "state"), ("get", self.get),
                            ("checked", self.checked)):
            self.enterContext(mock.patch.object(download, name, value))

    def get(self, name: str, _limit: int) -> bytes:
        return b"good" if name.endswith(".sig") else json.dumps(self.site).encode()

    def checked(self, data: bytes, sig: bytes) -> dict:
        if sig != b"good":
            raise download.DownloadError(download.BAD_SIGNATURE)
        return json.loads(data)

    def ask(self, site: dict) -> dict:
        self.site = site
        return download.manifest()

    def test_an_older_release_does_not_replace_a_newer_one(self) -> None:
        for version in ("0.4.0", "0.9.0", "0.10.0"):
            self.assertEqual(release(version), self.ask(release(version)))
        newest = release("0.10.0")
        for older in ("0.9.0", "0.4.0", None, "x", "0.11"):
            with self.subTest(version=older):
                self.assertEqual(newest, self.ask(release(older, size=2)))
                self.assertEqual(newest, download.cached_manifest())
        # The same release once more, signed again, and then the next one.
        for site in (release("0.10.0", size=3), release("0.10.1")):
            self.assertEqual(site, self.ask(site))
            self.assertEqual(site, download.cached_manifest())

    def test_it_is_remembered_without_the_cache(self) -> None:
        self.ask(release("0.4.0"))
        for folder in ("cache", "state"):   # emptied by the person; an account of an older CaramOS Looks has no other
            with self.subTest(without=folder):
                shutil.rmtree(self.home / folder)
                self.assertEqual(release("0.4.0"), self.ask(release("0.3.0")))
                self.ask(release("0.4.0"))

    def test_a_copy_that_is_damaged_stops_nothing(self) -> None:
        self.ask(release("0.4.0"))
        for folder in ("cache", "state"):
            (self.home / folder / "manifest.json.sig").write_bytes(b"cut")
        self.assertIsNone(download.cached_manifest())
        self.assertEqual(release("0.3.0"), self.ask(release("0.3.0")))


if __name__ == "__main__":
    unittest.main()
