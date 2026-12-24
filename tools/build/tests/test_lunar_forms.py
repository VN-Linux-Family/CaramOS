"""The calendars that CaramOS 1.x left on machines, of which this repository keeps only checksums (TC-MS-16).

The lunar calendar was written anew for 1.7.0. Here the older forms of Cinnamon's calendar.js are made again out of
git's history, as the replay does it for a seed, to see that everything that has to know one on a computer knows it:
the migration of caramos-ota, the patch library of caramos-desktop, and the lists that both and the adoption tables use.
"""

from __future__ import annotations

import hashlib
import importlib
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

from adoption import adoption_tables, iso_seed, releases, replay_inside, seed_pack

from .support import require_tools

REPO = iso_seed.REPO
DESKTOP = REPO / "packages/caramos-desktop"
MODULES = REPO / "packages/caramos-ota" / replay_inside.MODULES
CALENDAR = "/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js"
BLOCKS = DESKTOP / "patches/lunar/6.6/calendar.js.1x-blocks"
ORANGE = "20261220120000_lunar_mark_orange"


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def rows(file: Path) -> list[list[str]]:
    return [line.split("\t") for line in file.read_text(encoding="utf-8").splitlines() if line and line[0] != "#"]


def marked_lines(content: bytes) -> bytes:
    """The lines from each start mark to its end mark, all together."""
    kept, inside = [], False
    for line in content.splitlines(keepends=True):
        inside = inside or b"CARAMOS_LUNAR_START" in line
        if inside:
            kept.append(line)
        inside = inside and b"CARAMOS_LUNAR_END" not in line
    return b"".join(kept)


class LunarFormsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools("git")
        sys.path.insert(0, str(MODULES))
        cls.addClassCleanup(sys.path.remove, str(MODULES))
        cls.only = {row.sha256: row for row in seed_pack.read_checksum_only(seed_pack.CHECKSUM_ONLY).values()
                    if row.path == CALENDAR}
        [[_, _, _, recorded, _, cls.today]] = [
            row for row in rows(DESKTOP / "tests/data/mint-22.3/index.tsv") if row[0] == CALENDAR]
        cls.mint = (DESKTOP / f"tests/data/mint-22.3/cinnamon-common{CALENDAR}").read_bytes()
        assert hashlib.md5(cls.mint).hexdigest() == recorded
        commits = {release.version: release.commit for release in releases.read()}
        cls.forms: dict[str, bytes] = {}
        with tempfile.TemporaryDirectory(prefix="lunar-forms-") as folder:
            for row in cls.only.values():
                if row.release:
                    tree = Path(folder, row.release)
                    releases.export(REPO, commits[row.release], tree, Path(folder, "contents"))
                    cls.forms[row.sha256] = replay_inside.made_again(tree, row.migration, "calendar.js", cls.mint)
        # The one that no release makes at once: 20261220120000 changed the colour of the mark of the first one.
        module = importlib.import_module(f"caramos_ota_update.migrations.{ORANGE}.migration")
        [orange] = [row.sha256 for row in cls.only.values() if not row.release]
        [red] = [content.decode() for content in cls.forms.values() if module.RED.encode() in content]
        cls.forms[orange] = red.replace(module.RED, module.ORANGE).encode()

    def test_the_checksums_are_of_what_the_releases_wrote(self) -> None:
        self.assertEqual(len(self.forms), 3)
        for checksum, content in self.forms.items():
            self.assertEqual(sha256(content), checksum)

    def test_the_lists_name_the_same_three(self) -> None:
        """The whole files: checksum-only.tsv, the forms of caramos-desktop's tests and, as far as a replayed machine
        had them, the adoption tables. Their marked lines: the migration and the patch library."""
        desktop = {row[1]: row[3] for row in rows(DESKTOP / "tests/data/forms-1.x/index.tsv") if row[0] == CALENDAR}
        self.assertEqual(desktop, dict.fromkeys(self.forms, BLOCKS.relative_to(DESKTOP / "patches").as_posix()))
        found = {row[2]: row[4] for row in rows(REPO / adoption_tables.FORMS / "index.tsv") if row[0] == CALENDAR}
        self.assertEqual({checksum for checksum, diff in found.items() if diff == adoption_tables.CHECKSUM_ONLY},
                         set(found) & set(self.forms))
        self.assertTrue(set(found) & set(self.forms))
        blocks = {sha256(marked_lines(content)) for content in self.forms.values()}
        self.assertEqual({row[0].split()[0] for row in rows(BLOCKS)}, blocks)
        self.assertEqual(self.migration().OLDER_BLOCKS, blocks)

    def migration(self) -> types.ModuleType:
        return importlib.import_module("caramos_ota_update.migrations.20261120100200_lunar_calendar.migration")

    def test_the_migration_puts_todays_calendar_in(self) -> None:
        lunar = self.migration()
        applet = (DESKTOP / f"tests/data/mint-22.3/cinnamon-common{CALENDAR}").with_name("applet.js").read_text("utf-8")
        for checksum, content in self.forms.items():
            with self.subTest(checksum[:8]), tempfile.TemporaryDirectory(prefix="lunar-forms-") as name:
                folder, lines = Path(name), []
                (folder / "calendar.js").write_bytes(content)
                (folder / "applet.js").write_text(lunar.patched("applet.js", applet), encoding="utf-8")
                record = f"{hashlib.md5(self.mint).hexdigest()}  {CALENDAR[1:]}\n"
                (folder / f"{lunar.OWNER}.md5sums").write_text(record)
                context = types.SimpleNamespace(dry_run=False, log=lines.append)
                lunar.restore(context, folder, folder)
                self.assertEqual(sha256((folder / "calendar.js").read_bytes()), self.today)
                self.assertEqual(lines, [f"put the new lunar calendar into {folder / 'calendar.js'}"])

    def test_the_package_gives_mints_file_back(self) -> None:
        script = '. "$1/common.sh"; . "$1/patches.sh"; caramos_patches_unblock "$2/original" "$2/form" "$3"'
        shells = [shell for shell in ("dash", "bash") if os.path.exists(f"/bin/{shell}")]
        for checksum, content in self.forms.items():
            for shell in shells:
                with self.subTest(checksum[:8], shell=shell), \
                        tempfile.TemporaryDirectory(prefix="lunar-forms-") as name:
                    Path(name, "form").write_bytes(content)
                    command = [shell, "-ec", script, shell, str(DESKTOP / "lib"), name, str(BLOCKS)]
                    result = subprocess.run(command, capture_output=True, text=True, check=False)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
                    self.assertEqual(Path(name, "original").read_bytes(), self.mint)


if __name__ == "__main__":
    unittest.main()
