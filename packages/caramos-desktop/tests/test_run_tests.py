"""tools/run_tests.py runs the test files side by side (`make test`), and must not hide a failure.

Each test writes a few small fake test files into a folder of its own and runs the real runner on it: a failing file, a
file that cannot be imported, one that kills itself, one that crashes before it says "Ran N tests", one without tests,
a file that has test classes but ran none, and the totals.
"""

from __future__ import annotations

import os
import subprocess
import sys
import signal
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
RUNNER = PACKAGE_DIR / "tools" / "run_tests.py"

PASSING = """
import unittest
class T(unittest.TestCase):
    def test_one(self): pass
    def test_two(self): pass
"""
SKIPPING = """
import unittest
class T(unittest.TestCase):
    @unittest.skip("not here")
    def test_skipped(self): pass
    def test_ran(self): pass
"""
FAILING = """
import unittest
class T(unittest.TestCase):
    def test_bad(self): self.fail("this is the failure")
    def test_error(self): raise RuntimeError("this is the error")
    def test_good(self): pass
"""
KILLED = """
import os, signal, unittest
class T(unittest.TestCase):
    def test_kill(self): os.kill(os.getpid(), signal.SIGKILL)
"""
CRASHING = """
import os
os._exit(3)
"""
NO_TESTS = """
VALUE = 1
"""
NO_TESTS_WITH_CLASS = """
import unittest
class T(unittest.TestCase):
    pass
"""
MISSING_IMPORT = """
import a_module_that_does_not_exist
"""


HANGING = """
import sys, time, unittest
class T(unittest.TestCase):
    def test_hang(self):
        print("LAST WORDS", flush=True)
        time.sleep(300)
"""
STUBBORN = """
import os, pathlib, signal, time, unittest
class T(unittest.TestCase):
    def test_stubborn(self):
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        print("STUBBORN WORDS", flush=True)
        pathlib.Path({marker!r}).write_text(str(os.getpid()))
        time.sleep(300)
"""
SKIPPING_CLASS = """
import unittest
@unittest.skip("not here")
class T(unittest.TestCase):
    def test_one(self): pass
"""
UNEXPECTED = """
import unittest
class T(unittest.TestCase):
    @unittest.expectedFailure
    def test_passes_unexpectedly(self): pass
"""


class RunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-run-tests-")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.tests = self.dir / "tests"
        self.tests.mkdir()

    def write(self, name: str, source: str) -> None:
        (self.tests / name).write_text(textwrap.dedent(source), encoding="utf-8")

    def run_runner(self, *options: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-B", str(RUNNER), "--tests-dir", str(self.tests), *options],
            cwd=self.dir,
            env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    def test_passing_files_add_up(self) -> None:
        self.write("test_a.py", PASSING)
        self.write("test_b.py", SKIPPING)
        self.write("helper.py", FAILING)  # not test*.py: discover does not take it
        for jobs in ("1", "3"):
            with self.subTest(jobs=jobs):
                result = self.run_runner("--jobs", jobs)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("2 files, 4 tests, 0 failures, 1 skipped, 0 files failed", result.stdout)
                self.assertNotIn("FAILED FILE", result.stdout)

    def test_a_failing_file_fails_the_run_and_is_named(self) -> None:
        self.write("test_a.py", PASSING)
        self.write("test_bad.py", FAILING)
        result = self.run_runner("--jobs", "2")
        self.assertEqual(result.returncode, 1)
        self.assertIn("this is the failure", result.stdout)
        self.assertIn("FAILED FILE test_bad.py: failed", result.stdout)
        self.assertNotIn("FAILED FILE test_a.py", result.stdout)
        self.assertIn("2 files, 5 tests, 2 failures, 0 skipped, 1 files failed", result.stdout)

    def test_a_file_that_cannot_be_imported_is_a_failure(self) -> None:
        self.write("test_a.py", PASSING)
        self.write("test_import.py", MISSING_IMPORT)
        result = self.run_runner()
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED FILE test_import.py", result.stdout)
        self.assertIn("a_module_that_does_not_exist", result.stdout)

    def test_a_file_killed_by_a_signal_is_a_failure(self) -> None:
        self.write("test_a.py", PASSING)
        self.write("test_killed.py", KILLED)
        result = self.run_runner()
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED FILE test_killed.py: ended by signal SIGKILL", result.stdout)

    def test_a_file_that_ends_before_it_says_ran_is_a_failure(self) -> None:
        self.write("test_crash.py", CRASHING)
        result = self.run_runner()
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED FILE test_crash.py: ended (status 3) without 'Ran N tests'", result.stdout)

    def test_a_file_without_tests(self) -> None:
        self.write("test_a.py", PASSING)
        self.write("test_empty.py", NO_TESTS)
        result = self.run_runner()
        # No test classes in it: nothing is wrong, as with discover.
        self.assertEqual(result.returncode, 0, result.stdout)
        self.write("test_classes.py", NO_TESTS_WITH_CLASS)
        result = self.run_runner()
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED FILE test_classes.py: ran no test, although the file has test classes", result.stdout)
        self.assertNotIn("FAILED FILE test_empty.py", result.stdout)

    def test_output_of_a_file_is_in_one_piece(self) -> None:
        for name in ("test_x.py", "test_y.py", "test_z.py"):
            self.write(name, PASSING.replace("class T", f"class {name[5]}Tests"))
        result = self.run_runner("--jobs", "3")
        lines = result.stdout.splitlines()
        for letter in "xyz":
            heading = lines.index(f"===== test_{letter}.py: ok =====")
            body = lines[heading + 1 : heading + 8]
            self.assertTrue(all(f"{letter}Tests" in line for line in body[:2]), body)
            self.assertTrue(body[4].startswith("Ran 2 tests"), body)

    def test_a_new_file_is_found_by_itself_and_the_longest_starts_first(self) -> None:
        self.write("test_small.py", PASSING)
        self.write("test_big.py", PASSING + "\n# " + "x" * 5000 + "\n")
        result = self.run_runner("--jobs", "1")
        self.assertLess(result.stdout.index("test_big.py"), result.stdout.index("test_small.py"))

    def test_every_file_is_in_exactly_one_part(self) -> None:
        for number in range(7):
            self.write(f"test_{number}.py", PASSING + "\n# " + "x" * 700 * number + "\n")
        everything = sorted(path.name for path in self.tests.glob("test*.py"))
        for parts in (1, 2, 3):
            with self.subTest(parts=parts):
                started = []
                for part in range(1, parts + 1):
                    result = self.run_runner("--part", f"{part}/{parts}")
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    names = [line.split()[1] for line in result.stdout.splitlines() if line.startswith("started ")]
                    self.assertTrue(names)
                    started += names
                self.assertEqual(everything, sorted(started))

    def test_a_failure_is_seen_in_the_part_that_has_the_file(self) -> None:
        self.write("test_a.py", PASSING + "\n# " + "x" * 5000 + "\n")
        self.write("test_bad.py", FAILING)
        self.assertEqual([0, 1], [self.run_runner("--part", part).returncode for part in ("1/2", "2/2")])

    def test_a_part_that_is_none_or_empty_is_refused(self) -> None:
        self.write("test_a.py", PASSING)
        for part in ("0/2", "3/2", "2", "a/b", "2/2"):
            with self.subTest(part=part):
                result = self.run_runner("--part", part)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertNotIn("started", result.stdout)

    def test_the_tests_dir_is_on_the_import_path(self) -> None:
        self.write("shared.py", "VALUE = 7\n")
        self.write("test_uses.py", PASSING.replace("pass", "import shared; self.assertEqual(shared.VALUE, 7)", 1))
        self.assertEqual(self.run_runner().returncode, 0)

    def test_the_cores_are_shared_between_the_files_that_run_at_once(self) -> None:
        source = PASSING.replace("pass", "import os; print('WORKERS', os.environ['CARAMOS_TEST_WORKERS'])", 1)
        self.write("test_w.py", source)
        cores = len(os.sched_getaffinity(0))
        self.assertIn(f"WORKERS {cores}\n", self.run_runner("--jobs", "1").stdout)
        self.write("test_w2.py", source.replace("class T", "class U"))
        shared = max(1, cores // 2)
        self.assertIn(f"WORKERS {shared}\n", self.run_runner("--jobs", "2").stdout)
        # Fewer files than jobs: the share is of the files that are left, not of the jobs.
        self.assertEqual(f"WORKERS {cores}\n", [line for line in self.run_runner("--jobs", "8", "--tests-dir",
                         str(self.make_only("test_w.py"))).stdout.splitlines(True) if "WORKERS" in line][0])

    def make_only(self, name: str) -> Path:
        folder = self.dir / "only"
        folder.mkdir(exist_ok=True)
        (folder / name).write_text((self.tests / name).read_text(encoding="utf-8"), encoding="utf-8")
        return folder

    def test_a_file_is_announced_when_it_starts(self) -> None:
        self.write("test_a.py", PASSING)
        result = self.run_runner()
        self.assertLess(result.stdout.index("started test_a.py"), result.stdout.index("===== test_a.py: ok"))

    def test_a_file_that_runs_too_long_is_ended_and_named_with_what_it_said(self) -> None:
        self.write("test_a.py", PASSING)
        self.write("test_hangs.py", HANGING)
        result = self.run_runner("--file-timeout", "3")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED FILE test_hangs.py: timed out after 3 s", result.stdout)
        self.assertIn("LAST WORDS", result.stdout)
        self.assertIn("2 files", result.stdout)

    def test_two_signals_in_a_row_still_end_the_children_and_say_what_they_said(self) -> None:
        marker = self.dir / "started"
        self.write("test_stubborn.py", STUBBORN.format(marker=str(marker)))
        process = subprocess.Popen(
            [sys.executable, "-B", str(RUNNER), "--tests-dir", str(self.tests)],
            cwd=self.dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(process.kill)
        self.wait_for(marker, process)
        child = int(marker.read_text())
        process.send_signal(signal.SIGINT)
        time.sleep(0.5)
        process.send_signal(signal.SIGTERM)
        out, _err = process.communicate(timeout=60)
        self.assertEqual(process.returncode, 130)
        self.assertIn("test_stubborn.py", out)
        self.assertIn("STUBBORN WORDS", out)
        with self.assertRaises(ProcessLookupError):
            os.kill(child, 0)

    def test_a_file_whose_classes_all_skip_is_not_a_failure(self) -> None:
        self.write("test_skips.py", SKIPPING_CLASS)
        result = self.run_runner()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("1 skipped", result.stdout)

    def test_an_unexpected_success_is_counted(self) -> None:
        self.write("test_unexpected.py", UNEXPECTED)
        result = self.run_runner()
        self.assertEqual(result.returncode, 1)
        self.assertIn("1 failures", result.stdout)

    def test_a_folder_without_test_files_is_refused(self) -> None:
        result = self.run_runner()
        self.assertEqual(result.returncode, 2)

    def wait_for(self, marker: Path, process: subprocess.Popen) -> None:
        for _ in range(300):
            if marker.exists() and marker.read_text():
                return
            self.assertIsNone(process.poll())
            time.sleep(0.1)
        self.fail("the test did not start")

    def test_ctrl_c_ends_the_children(self) -> None:
        marker = self.dir / "started"
        self.write(
            "test_slow.py",
            f"import os, time, unittest, pathlib\nclass T(unittest.TestCase):\n    def test_slow(self):\n"
            f"        pathlib.Path({str(marker)!r}).write_text(str(os.getpid()))\n        time.sleep(120)\n",
        )
        process = subprocess.Popen(
            [sys.executable, "-B", str(RUNNER), "--tests-dir", str(self.tests)],
            cwd=self.dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(process.kill)
        for _ in range(200):
            if marker.exists() and marker.read_text():
                break
            process.poll()
            unittest.TestCase.assertIsNone(self, process.returncode)
            subprocess.run(["sleep", "0.1"], check=True)
        child = int(marker.read_text())
        process.send_signal(2)
        process.communicate(timeout=60)
        self.assertEqual(process.returncode, 130)
        with self.assertRaises(ProcessLookupError):
            os.kill(child, 0)


if __name__ == "__main__":
    unittest.main()
