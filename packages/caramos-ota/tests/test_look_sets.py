"""CaramOS Looks' sets for every account update with the daily check (caramos_ota/look_sets.py): through the engine of
the CaramOS Looks installed, as root, and a failure never stops the check."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import look_sets


class LookSetsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.engine = Path(self.folder.name) / "engine.py"
        self.engine.write_text("")
        self.calls: list[list[str]] = []
        self.enterContext(mock.patch.object(look_sets, "automatic_conditions", return_value=None))

    def tearDown(self) -> None:
        self.folder.cleanup()

    def runner(self, code: int = 0, out: str = "", err: str = "", raises: Exception | None = None):
        def run(args, **kwargs):
            self.calls.append(args)
            self.assertEqual(look_sets.TIMEOUT, kwargs["timeout"])
            if raises:
                raise raises
            return subprocess.CompletedProcess(args, code, out, err)
        return run

    def test_the_engine_updates_them(self) -> None:
        with mock.patch.object(look_sets, "log_info") as info:
            updated = look_sets.update_look_sets(self.engine, self.runner(out="icons/caramos-mactahoe-cursors\n"))
        self.assertEqual(["icons/caramos-mactahoe-cursors"], updated)
        self.assertEqual([["/usr/bin/python3", "-I", str(self.engine), "system", "sets"]], self.calls)
        self.assertIn("icons/caramos-mactahoe-cursors", info.call_args.args[0])

    def test_without_caramos_looks_nothing_runs(self) -> None:
        self.engine.unlink()
        self.assertEqual([], look_sets.update_look_sets(self.engine, self.runner()))
        self.assertEqual([], self.calls)

    def test_a_bad_moment_waits_unless_somebody_asked(self) -> None:
        """On a phone's connection the sets of a look are not worth the person's money (M6 of the review of #475)."""

        wait = mock.Mock(return_value=("metered", "the connection is metered"))
        with mock.patch.object(look_sets, "automatic_conditions", wait), \
                mock.patch.object(look_sets, "log_info") as info:
            self.assertEqual([], look_sets.update_look_sets(self.engine, self.runner(out="icons/x\n"), by_hand=False))
            self.assertEqual([], self.calls)
            self.assertIn("metered", info.call_args.args[0])
            self.assertEqual(["icons/x"], look_sets.update_look_sets(self.engine, self.runner(out="icons/x\n"),
                                                                     by_hand=True))
        wait.side_effect = RuntimeError("no systemd")     # never the end of the check
        with mock.patch.object(look_sets, "automatic_conditions", wait), mock.patch.object(look_sets, "log_warn"):
            self.assertEqual([], look_sets.update_look_sets(self.engine, self.runner(out="icons/x\n"), by_hand=False))

    def test_a_failure_is_logged_and_never_raised(self) -> None:
        with mock.patch.object(look_sets, "log_warn") as warn:
            self.assertEqual([], look_sets.update_look_sets(self.engine, self.runner(3, err="download-error x")))
            self.assertIn("exit 3", warn.call_args.args[0])
            self.assertEqual([], look_sets.update_look_sets(
                self.engine, self.runner(raises=subprocess.TimeoutExpired("engine", 1))))
            self.assertEqual([], look_sets.update_look_sets(self.engine, self.runner(raises=OSError("no python"))))
        self.assertEqual(3, warn.call_count)

    def test_the_engine_is_the_one_caramos_ota_ships(self) -> None:
        self.assertEqual(Path("/usr/share/caramos-ota/customize/engine.py"), look_sets.ENGINE)


if __name__ == "__main__":
    unittest.main()
