from __future__ import annotations

import subprocess
import tempfile
import tracemalloc
import unittest
from pathlib import Path

from caramos_ota_audit.collector import _read_file, collect_audit
from caramos_ota_audit.sources import command_source, file_source


class CollectorTest(unittest.TestCase):
    def test_collect_audit_continues_on_failure_and_redacts(self) -> None:
        calls: list[tuple[str, ...]] = []

        def fake_command_runner(command: list[str] | tuple[str, ...], timeout_seconds: float) -> subprocess.CompletedProcess[str]:
            calls.append(tuple(command))
            if command[0] == "uname":
                return subprocess.CompletedProcess(command, 0, stdout="name=CaramOS\nowner=alice@example.com\npassword=secret\n", stderr="")
            raise RuntimeError("boom")

        def fake_file_reader(path: Path, max_bytes: int, max_lines: int) -> tuple[str, bool]:
            if path.name == "os-release":
                return "NAME=CaramOS\nVERSION=1.2.3\nCONTACT=admin@example.com\n", False
            raise FileNotFoundError(path)

        report = collect_audit(
            sources=(
                file_source("/etc/os-release", name="os-release"),
                command_source(("uname", "-a"), name="uname"),
                command_source(("id",), name="id"),
            ),
            command_runner=fake_command_runner,
            file_reader=fake_file_reader,
        )

        summary = report.summary()
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["ok"], 2)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(calls[0][0], "uname")
        os_release = report.sources[0]
        self.assertEqual(os_release.data["CONTACT"], "[REDACTED_EMAIL]")
        self.assertEqual(report.sources[1].data["owner"], "[REDACTED_EMAIL]")
        self.assertEqual(report.sources[2].status, "failed")
        self.assertIn("boom", report.notes[0])

    def test_a_log_with_a_hole_is_not_taken_into_memory(self) -> None:
        # session-log-limit cuts the middle out of a big ~/.xsession-errors; the hole reads as one line of zeros.
        with tempfile.NamedTemporaryFile() as log:
            log.write(b"first line\n")
            log.truncate(60 * 1024 * 1024)
            log.flush()
            tracemalloc.start()
            self.addCleanup(tracemalloc.stop)
            text, truncated = _read_file(Path(log.name), 256 * 1024, 4000)
            self.assertLess(tracemalloc.get_traced_memory()[1], 8 * 1024 * 1024)
        self.assertTrue(truncated)
        self.assertTrue(text.startswith("first line\n"))
        self.assertEqual(256 * 1024, len(text.encode()))

    def test_a_file_within_the_limits_is_read_whole(self) -> None:
        with tempfile.NamedTemporaryFile() as log:
            log.write("một dòng\nhai dòng".encode())
            log.flush()
            size = len("một dòng\nhai dòng".encode())
            self.assertEqual(("một dòng\nhai dòng", False), _read_file(Path(log.name), size, 10))
            self.assertEqual(("một dòng\n", True), _read_file(Path(log.name), size, 1))


if __name__ == "__main__":
    unittest.main()
