"""Tests for the OTA state: its schema upgrade and its history."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import state as ota_state
from caramos_ota.state import _upgrade_state


class StateTests(unittest.TestCase):
    def test_v1_state_upgrades_without_losing_history(self) -> None:
        transaction = {"id": "old", "status": "failed"}
        state = {
            "schema": 1,
            "installed_release": "1.0.12",
            "available_update": {"release": "1.0.13"},
            "transactions": [transaction],
        }

        upgraded = _upgrade_state(state)

        self.assertEqual(2, upgraded["schema"])
        self.assertEqual("1.0.12", upgraded["installed_release"])
        self.assertEqual([transaction], upgraded["transactions"])
        self.assertIn("transaction", upgraded)


class HistoryTests(unittest.TestCase):
    """The newest 20 transactions, and always the last successful one: `caramos-ota --status` shows it."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        for name, value in (("STATE_DIR", self.tmp), ("STATE_FILE", self.tmp / "state.json")):
            patcher = mock.patch.object(ota_state, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def add(self, *statuses: str) -> list[str]:
        """Transactions with these statuses, one update after the other, called by their number: the history."""

        for number, status in enumerate(statuses):
            ota_state.add_transaction(ota_state.load_state(), {"id": f"{number} {status}", "status": status})
        return [item["id"] for item in ota_state.load_state()["transactions"]]

    def test_the_newest_twenty(self) -> None:
        self.assertEqual([f"{number} failed" for number in range(5, 25)], self.add(*["failed"] * 25))

    def test_a_success_among_them_moves_nothing(self) -> None:
        history = self.add("success", *["failed"] * 10, "success", *["failed"] * 13)
        self.assertEqual("5 failed", history[0])
        self.assertEqual((20, 1), (len(history), sum("success" in item for item in history)))

    def test_the_last_success_is_never_dropped(self) -> None:
        history = self.add("success", "success", *["failed"] * 30)
        self.assertEqual(["1 success", *[f"{number} failed" for number in range(13, 32)]], history)
        self.assertEqual("1 success", ota_state.latest_success_transaction(ota_state.load_state())["id"])

    def test_what_a_cut_left_of_a_file_goes_the_next_day(self) -> None:
        (self.tmp / "handover").mkdir()
        old = time.time() - 2 * 86400
        for name in (".rollout.json.k2j4x9ab", ".boot-update-pending.zz_19abc",   # two cuts
                     ".rollout.json.12345678x", ".hidden", "rollout.json", "state.json.corrupt.1766600000"):
            (self.tmp / name).write_text("{", encoding="utf-8")
            os.utime(self.tmp / name, (old, old))
        (self.tmp / ".rollout.json.aaaaaaaa").write_text("{", encoding="utf-8")   # at work now
        ota_state.sweep_staging()
        self.assertEqual({".rollout.json.aaaaaaaa", ".rollout.json.12345678x", ".hidden", "rollout.json",
                          "state.json.corrupt.1766600000", "handover"}, {path.name for path in self.tmp.iterdir()})
        ota_state.sweep_staging(self.tmp / "missing")


if __name__ == "__main__":
    unittest.main()
