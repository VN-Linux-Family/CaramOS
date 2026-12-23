"""iso_image.py: a file of the image that cannot be read is an error, never a missing file."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

import iso_image


class UnreadableTests(unittest.TestCase):
    @unittest.skipIf(os.geteuid() == 0, "root reads every file")
    def test_a_file_behind_a_folder_that_refuses(self) -> None:
        with tempfile.TemporaryDirectory(prefix="caramos-iso-image-") as name:
            root, folder = Path(name), Path(name, "etc/x")
            self.assertIsNone(iso_image._read_text(root, "etc/x/release"))
            folder.mkdir(parents=True)
            (folder / "release").write_text("text", encoding="utf-8")
            self.assertEqual("text", iso_image._read_text(root, "etc/x/release"))
            self.assertIsNone(iso_image._read_text(root, "etc/x"))
            folder.chmod(0)
            try:
                with self.assertRaisesRegex(iso_image.IsoError, "cannot read .*Permission denied"):
                    iso_image._read_text(root, "etc/x/release")
            finally:
                folder.chmod(0o700)


if __name__ == "__main__":
    unittest.main()
