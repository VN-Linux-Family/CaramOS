"""The generated RELEASE_HISTORY equals the hand-written one it replaces (TC-REL-05). Branch only.

tests/data/release_history_hand_written.py is a frozen copy of the tuple release_metadata.py held before it was
generated, refreshed from main's tuple at each merge of main into caramos-1.7-packages. This file and the frozen copy
are removed, with tools/qa/tests/test_release_history_main.py, in the 1.7.0 merge (docs/caramos-1.7-packages/README.md,
"Nhánh"). The stamped tree of a branch build gives the same entries (test_release_history.test_stamped_tree_in_sync).
"""

from __future__ import annotations

import unittest

from test_release_history import PKG_DIR, assert_round_trip, changelog_entries, load

FROZEN = load("release_history_hand_written", PKG_DIR / "tests/data/release_history_hand_written.py").RELEASE_HISTORY


class HandWrittenTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        assert_round_trip(self, FROZEN)

    def test_generated_equals_hand_written(self) -> None:
        # Every entry, both languages, in order; the three latest releases named when it fails.
        generated = changelog_entries()
        latest = ", ".join(row[0] for row in FROZEN[:3])
        self.assertEqual([row[0] for row in FROZEN], [row[0] for row in generated], f"versions (latest: {latest})")
        for row, made in zip(FROZEN, generated):
            with self.subTest(version=row[0]):
                self.assertEqual(row, made, f"{row[0]}: the changelog's notes differ from the hand-written entry "
                                            f"(TC-REL-05, latest: {latest})")
        self.assertEqual(FROZEN, generated, f"TC-REL-05 (latest: {latest})")


if __name__ == "__main__":
    unittest.main()
