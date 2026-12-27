"""journal.py and the mark of the way back: what a newer caramos-upgrade must still read."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from caramos_upgrade import back, journal

# A journal as caramos-upgrade 0.1.0 writes it, at the stage `offline`.
WRITTEN = {"schema": 1, "stage": "offline", "edition": "cinnamon", "names": ["caramos-desktop-cinnamon"], "off": [],
           "before": {"caramos-desktop-cinnamon": "1.7.0.3"}, "state": "", "files": {}, "sessions": {}, "told": {}, "growth": 0,
           "starts": 1, "moved": {}}


class SchemaTests(unittest.TestCase):
    def test_the_schemas_stay(self) -> None:
        """apt may bring a newer caramos-upgrade in the middle of an upgrade: the upgrade itself installs the packages of 2.0,
        and caramos-ota updates it on 2.0 within the 30 days of the way back. A journal of another SCHEMA cannot be read then,
        and the computer can only go back (journal.read, offline-report section 7); a mark of the way back of another SCHEMA
        is no way back at all (wayback.exists, back.py). So neither changes during CaramOS 2: a new field gets a default
        value, and the reading of an old file stays as it is."""
        self.assertEqual((journal.SCHEMA, back.SCHEMA), (1, 1))

    def test_a_journal_of_today_is_read(self) -> None:
        with tempfile.TemporaryDirectory(prefix="caramos-upgrade-journal-") as tmp:
            root = Path(tmp)
            path = root / journal.JOURNAL
            path.parent.mkdir(parents=True)
            for given in (WRITTEN, {key: value for key, value in WRITTEN.items() if key not in ("moved", "starts", "told")}):
                path.write_text(json.dumps(given), encoding="utf-8")
                made = journal.read(root)
                self.assertEqual((made.stage, made.edition, made.names), ("offline", "cinnamon", ["caramos-desktop-cinnamon"]))


if __name__ == "__main__":
    unittest.main()
