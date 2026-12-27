"""aside.py: the files of the person that the upgrade would overwrite are copied before it begins."""

from __future__ import annotations

import errno
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_upgrade import aside


class AsideTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-aside-")))
        self.folder = self.root / aside.FOLDER

    def write(self, name: str, text: str, mode: int = 0o644) -> Path:
        path = self.root / name.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)
        return path

    def test_as_they_are(self) -> None:
        """A secret stays one, a program loses the rights of root, a link stays a link, and an older copy goes."""
        self.write("/etc/secret/key", "k", 0o600).parent.chmod(0o700)
        self.write("/usr/bin/mine", "m", 0o4755)
        (self.root / "etc/link").symlink_to("/run/x")
        self.write(f"/{aside.FOLDER}/etc/old", "o")
        names = ["/etc/secret/key", "/usr/bin/mine", "/etc/link", "/etc/none"]
        for _ in range(2):   # and once more after a cut
            aside.keep(self.root, names)
        self.assertEqual((self.folder / "etc/secret/key").read_text(encoding="utf-8"), "k")
        rights = [(self.folder / name).stat().st_mode & 0o7777 for name in ("etc/secret", "etc/secret/key", "usr/bin/mine")]
        self.assertEqual(rights, [0o700, 0o600, 0o755])
        self.assertEqual(os.readlink(self.folder / "etc/link"), "/run/x")
        self.assertFalse((self.folder / "etc/old").exists())
        self.assertEqual(aside.different(self.root, names), [])
        (self.root / "etc/link").unlink()
        self.write("/usr/bin/mine", "other")
        self.assertEqual(aside.different(self.root, names), ["/usr/bin/mine", "/etc/link"])

    def test_a_full_disk(self) -> None:
        """The result of this start has to be written to the same disk: no half copy may fill it."""
        self.write("/etc/a", "a")
        self.write("/etc/b", "b")
        real, calls = aside.shutil.copyfileobj, []

        def full(old: object, new: object) -> None:
            calls.append(1)
            if len(calls) == 2:
                raise OSError(errno.ENOSPC, "No space left on device")
            real(old, new)

        with mock.patch.object(aside.shutil, "copyfileobj", full), self.assertRaises(OSError):
            aside.keep(self.root, ["/etc/a", "/etc/b"])
        self.assertFalse(self.folder.exists())

    def test_which_can_be(self) -> None:
        for name in ("/etc/a", "/srv/a", "/usr/b", "/etc/two\nlines"):
            self.write(name, "text")
        (self.root / "etc/pipe").parent.mkdir(exist_ok=True)
        os.mkfifo(self.root / "etc/pipe")
        for names, answer in ((["/etc/a", "/usr/b", "/etc/none"], True), ([], True), (["/etc/a", "/srv/a"], False),
                              (["/etc/two\nlines"], False), (["/etc/pipe"], False)):
            with self.subTest(names=names):
                self.assertEqual(aside.can_keep(self.root, list(map(Path, names))), answer)
        both = [Path("/etc/a"), Path("/usr/b")]
        for limit, value in (("MOST_FILES", 1), ("MOST_BYTES", 7)):
            with mock.patch.object(aside, limit, value):
                self.assertFalse(aside.can_keep(self.root, both))


if __name__ == "__main__":
    unittest.main()
