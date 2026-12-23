"""save_ledger writes the migration ledger durably, on any filesystem, and never through a planted link.

The 1.x runner (mark_applied, bootstrap_ledger) and the seed of a package-built system (caramos_ota_update.seed) both
save through it.
"""

from __future__ import annotations

import errno
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import logging_utils
from caramos_ota_update.ledger import MigrationLedgerError, load_ledger, save_ledger

LEDGER = {
    "schema": 1,
    "applied_migrations": [{"id": "20261203100000_start_menu_search", "applied_at": "t", "source": "timestamp"}],
}
EXPECTED = json.dumps(LEDGER, indent=2, ensure_ascii=False) + "\n"


def failing_folder_fsync(error: int):
    """An os.fsync that fails with `error` on a folder, as FUSE or 9p do, and syncs files as usual."""

    real_fsync = os.fsync

    def fsync(fd: int) -> None:
        if os.path.isdir(f"/proc/self/fd/{fd}"):
            raise OSError(error, os.strerror(error))
        real_fsync(fd)

    return fsync


class SaveLedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-ledger-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.path = self.base / "state/migrations.json"

    def assert_saved(self) -> None:
        self.assertEqual(EXPECTED, self.path.read_text(encoding="utf-8"))
        self.assertEqual(LEDGER, load_ledger(self.path))
        self.assertEqual(["migrations.json"], os.listdir(self.path.parent))

    def test_a_ledger_that_cannot_be_read_is_not_a_missing_one(self) -> None:
        """A computer without a ledger is taken for a new one. Python 3.14's Path.exists() hides every error."""
        self.assertIsNone(load_ledger(self.path))
        save_ledger(LEDGER, self.path)
        for error in (errno.EIO, errno.EACCES):
            with self.subTest(error=errno.errorcode[error]), \
                    mock.patch("os.stat", side_effect=OSError(error, os.strerror(error))), \
                    mock.patch.object(Path, "read_text", side_effect=OSError(error, os.strerror(error))), \
                    self.assertRaisesRegex(MigrationLedgerError, "cannot read migration ledger"):
                load_ledger(self.path)

    def test_folder_without_fsync_is_no_failure(self) -> None:
        for error in (errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP):
            with self.subTest(error=errno.errorcode[error]):
                with mock.patch("os.fsync", side_effect=failing_folder_fsync(error)):
                    save_ledger(LEDGER, self.path)
                self.assert_saved()
                self.path.unlink()

    def test_debug_line_when_a_log_is_open(self) -> None:
        log_file = self.base / "ota.log"
        with mock.patch.object(logging_utils, "_log_file", log_file):
            with mock.patch("os.fsync", side_effect=failing_folder_fsync(errno.EINVAL)):
                save_ledger(LEDGER, self.path)
        self.assert_saved()
        self.assertIn(f"[DEBUG] cannot fsync folder {self.path.parent}", log_file.read_text(encoding="utf-8"))

    def test_no_log_written_without_an_open_log(self) -> None:
        with mock.patch.object(logging_utils, "_log_file", None):
            with mock.patch("os.fsync", side_effect=failing_folder_fsync(errno.EINVAL)):
                save_ledger(LEDGER, self.path)
        self.assert_saved()
        self.assertEqual(sorted(["state"]), sorted(os.listdir(self.base)))

    def test_other_folder_fsync_errors_raise(self) -> None:
        with mock.patch("os.fsync", side_effect=failing_folder_fsync(errno.EIO)):
            with self.assertRaises(OSError) as caught:
                save_ledger(LEDGER, self.path)
        self.assertEqual(errno.EIO, caught.exception.errno)

    def test_planted_tmp_link_is_not_followed(self) -> None:
        outside = self.base / "outside"
        outside.mkdir()
        target = outside / "target"
        target.write_text("keep\n", encoding="utf-8")
        self.path.parent.mkdir(parents=True)
        temp = self.path.with_name("migrations.json.tmp")
        for link_to in (target, outside / "new-file"):
            with self.subTest(link_to=link_to.name):
                temp.symlink_to(link_to)
                save_ledger(LEDGER, self.path)
                self.assert_saved()
                self.assertFalse(self.path.is_symlink())
                self.assertEqual("keep\n", target.read_text(encoding="utf-8"))
                self.assertEqual(["target"], os.listdir(outside))


if __name__ == "__main__":
    unittest.main()
