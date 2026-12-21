"""The 1.7 inventory has one row in section 3 for every caramos-ota migration, and its heading gives the right count.

docs/caramos-1.7-packages/research/inventory.md, section 3, lists each migration the 1.7 packages have to take over
(design 6). `main` keeps adding migrations while 1.7 is built, and a merge of `main` brings them in without a row:
this test makes that merge fail until the row is written. The migrations are the ones caramos-ota's registry
discovers in the repository (the timestamped directories and the v1_0_* ones).
"""

from __future__ import annotations

import re
import unittest
from collections import Counter
from pathlib import Path

from caramos_ota_update import registry

REPO = Path(__file__).resolve().parents[3]
INVENTORY = REPO / "docs/caramos-1.7-packages/research/inventory.md"
MIGRATIONS = REPO / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/migrations"
HEADING_RE = re.compile(r"^## 3\. caramos-ota migrations \((\d+)\)$", re.MULTILINE)
HINT = "add a row to (or remove one from) docs/caramos-1.7-packages/research/inventory.md, section 3"


def section_3(text: str) -> tuple[int, list[str]]:
    """The count in section 3's heading and the first cell of each of its table rows, in file order."""

    match = HEADING_RE.search(text)
    if match is None:
        raise AssertionError('inventory.md has no heading "## 3. caramos-ota migrations (N)"')
    body = text[match.end():].split("\n## ", 1)[0]
    rows = []
    for line in body.splitlines():
        if not line.startswith("|") or line.startswith("|---"):
            continue
        cell = line.split("|")[1].strip()
        if cell != "item":
            rows.append(cell)
    return int(match.group(1)), rows


def migrations_on_disk() -> set[str]:
    return {item.migration_id for item in registry.discover_migrations(MIGRATIONS)}


class InventoryMigrationsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.count, self.rows = section_3(INVENTORY.read_text(encoding="utf-8"))
        self.on_disk = migrations_on_disk()

    def test_every_migration_has_a_row(self) -> None:
        listed = set(self.rows)
        missing = sorted(self.on_disk - listed)
        extra = sorted(listed - self.on_disk)
        if missing or extra:
            self.fail(
                f"migrations without a row: {', '.join(missing) or 'none'}; "
                f"rows without a migration: {', '.join(extra) or 'none'}. To fix: {HINT}."
            )

    def test_one_row_per_migration(self) -> None:
        twice = sorted(name for name, seen in Counter(self.rows).items() if seen > 1)
        self.assertEqual(twice, [], f"migrations with more than one row in section 3: {twice}")

    def test_heading_count(self) -> None:
        self.assertEqual(
            self.count,
            len(self.on_disk),
            f'the heading "## 3. caramos-ota migrations ({self.count})" of research/inventory.md must give '
            f"{len(self.on_disk)}, the number of migrations; the section has {len(self.rows)} rows",
        )


if __name__ == "__main__":
    unittest.main()
