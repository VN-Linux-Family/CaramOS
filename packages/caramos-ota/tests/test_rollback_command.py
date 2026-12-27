"""`caramos-ota --rollback` after an update that was packages only: it says that there is nothing to take back.

Up to 1.7.0 it asked "Rollback these changes?" under an empty list, and a yes marked the update as rolled back.
"""

from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

from caramos_ota import cli, state


class RollbackTests(unittest.TestCase):
    def rollback(self, transaction: dict) -> str:
        saved = {**state.default_state(), "transactions": [{"id": "abc", "status": "success", **transaction}]}
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch("builtins.input") as asked, \
                mock.patch.object(cli, "update_transaction_status") as written, mock.patch.object(cli, "log_info"):
            asked.side_effect = AssertionError("a question about nothing")
            cli.do_rollback(saved)
        written.assert_not_called()
        return out.getvalue()

    def test_an_update_that_was_packages_only_has_nothing_to_take_back(self) -> None:
        said = self.rollback({"target_version": "1.7.0", "planned_migrations": [], "completed_migrations": []})
        self.assertIn("nothing to take back", said)
        self.assertNotIn("Packages to rollback", said)

    def test_an_update_of_steps_is_told_as_before(self) -> None:
        said = self.rollback({"target_version": "1.6.0", "planned_migrations": ["20261220120000_lunar_mark_orange"]})
        self.assertIn("unavailable for filesystem migrations", said)


if __name__ == "__main__":
    unittest.main()
