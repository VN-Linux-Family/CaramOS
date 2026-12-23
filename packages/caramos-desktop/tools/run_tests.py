#!/usr/bin/env python3
"""Run the test files of tests/ side by side, one process per file: `make test` calls it.

    python3 -B tools/run_tests.py [--jobs N] [--tests-dir tests]

The files are those that `python3 -m unittest discover -s tests` finds (tests/test*.py, not below the folder). Each one
runs as `python3 -B -m unittest -v <module>` in the folder this is started from, with tests/ first on the import path
(discover puts it there too) and the environment of this process (plus CARAMOS_TEST_WORKERS, below), so a test
has what it had one after the other. The longest files start first, by their size, so that the job ends when the last
long one does and no table needs to be kept up to date. CARAMOS_TEST_WORKERS is the share of the cores that a file's own
process pools may use (harness.pool_workers): the cores divided by the files running when it starts, so that four files
at once do not start sixteen workers; a file that starts when it is alone gets all of them.

--jobs: how many files at once; the default is the smaller of 4 and the number of cores, and `make test TEST_JOBS=1`
runs them one after the other.

Each file's whole output is printed in one piece when it ends, never mixed with another's. At the end: one line per
failed file, the number of tests, failures and skips of all files, and the exit status: 1 when a file failed, was ended
by a signal, ended without saying "Ran N tests", could not be imported, or ran no test although it has test classes.
Ctrl+C (and SIGTERM) end the children: SIGINT first, so that the tests clean up their fake roots, SIGKILL after 10 s.

Why the tests are safe side by side (tests/harness.py): every FakeRoot lives in its own folder under its own
tempfile.mkdtemp and finds its processes by its own TMPDIR and session; the System V IPC keys that a fakeroot makes are
looked up and removed only for the keys of that root's own calls. No test opens a port or talks to a D-Bus. The load of
a busy machine is what the time limits (CALL_LIMIT) have to take; a file that cannot stand it is fixed or, when it
cannot be fixed, listed in RUN_ALONE below with the reason: it runs by itself after all the others.

Standard library only; run with `python3 -B`.
"""

from __future__ import annotations

import argparse
import os
import re
import signal
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

# Files that cannot run side by side with others, with the reason. Empty: every file has been made safe.
RUN_ALONE: dict[str, str] = {}

RAN_RE = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)
RESULT_RE = re.compile(r"^(?:OK|FAILED|NO TESTS RAN)(?: \(([^)]*)\))?\s*$", re.MULTILINE)
COUNT_RE = re.compile(r"(\w+)=(\d+)")
TEST_CLASS_RE = re.compile(r"^\s*class\s+\w+\(.*\bTestCase\b.*\)\s*:", re.MULTILINE)
STOP_GRACE = 10  # seconds between SIGINT and SIGKILL of the children


@dataclass
class Result:
    name: str
    output: str
    status: int
    tests: int = 0
    failures: int = 0
    skips: int = 0
    problem: str = ""  # why the file counts as failed; empty when it passed


def default_jobs() -> int:
    return max(1, min(4, os.cpu_count() or 1))


def test_files(tests_dir: Path) -> list[Path]:
    """The files discover finds, longest first (name as the tie-break, so the order is the same every time)."""
    files = [path for path in tests_dir.glob("test*.py") if path.is_file()]
    return sorted(files, key=lambda path: (-path.stat().st_size, path.name))


def judge(path: Path, output: str, status: int) -> Result:
    result = Result(path.name, output, status)
    ran = RAN_RE.search(output)
    if status < 0:
        try:
            name = signal.Signals(-status).name
        except ValueError:
            name = str(-status)
        result.problem = f"ended by signal {name}"
    if ran is None:
        result.problem = result.problem or f"ended (status {status}) without 'Ran N tests'"
        return result
    result.tests = int(ran.group(1))
    summary = RESULT_RE.search(output, ran.end())
    counts = {key: int(value) for key, value in COUNT_RE.findall(summary.group(1) or "")} if summary else {}
    result.failures = counts.get("failures", 0) + counts.get("errors", 0)
    result.skips = counts.get("skipped", 0)
    if not result.problem:
        if summary is None:
            result.problem = "no OK, FAILED or NO TESTS RAN line after 'Ran N tests'"
        elif summary.group(0).startswith("FAILED") or status not in ((0, 5) if result.tests == 0 else (0,)):
            result.problem = f"failed (status {status})"
        elif result.tests == 0 and TEST_CLASS_RE.search(path.read_text(encoding="utf-8", errors="replace")):
            result.problem = "ran no test, although the file has test classes"
    return result


class Runner:
    def __init__(self, tests_dir: Path, jobs: int) -> None:
        self.tests_dir = tests_dir.resolve()
        self.jobs = jobs
        self.lock = threading.Lock()
        self.children: set[subprocess.Popen] = set()
        self.stopping = False

    def environment(self, running: int) -> dict[str, str]:
        """The environment of a file that starts when `running` files (itself included) are running: the cores are
        shared between them for the pools that tests start themselves (harness.pool_workers), so four files at once do
        not make sixteen processes. A file that starts when it is the only one running gets all the cores."""
        env = dict(os.environ)
        env["CARAMOS_TEST_WORKERS"] = str(max(1, (os.cpu_count() or 1) // running))
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(self.tests_dir), env.get("PYTHONPATH", "")]))
        return env

    def run_file(self, path: Path) -> Result:
        command = [sys.executable, "-B", "-m", "unittest", "-v", path.stem]
        with self.lock:
            if self.stopping:
                return Result(path.name, "", 0, problem="not started: stopped")
            # Its own session: a Ctrl+C at the terminal reaches only this runner, which ends the children in order.
            child = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=self.environment(len(self.children) + 1),
                start_new_session=True,
            )
            self.children.add(child)
        output = child.communicate()[0].decode("utf-8", errors="replace")
        with self.lock:
            self.children.discard(child)
        result = judge(path, output, child.returncode)
        with self.lock:
            print(f"===== {path.name}: {'FAILED, ' + result.problem if result.problem else 'ok'} =====")
            print(output, end="" if output.endswith("\n") else "\n")
            print(flush=True)
        return result

    def stop_children(self) -> None:
        with self.lock:
            self.stopping = True
            children = list(self.children)
        for sig in (signal.SIGINT, signal.SIGKILL):
            for child in children:
                try:
                    os.killpg(child.pid, sig)
                except (ProcessLookupError, PermissionError):
                    pass
            if sig == signal.SIGINT:
                for child in children:
                    try:
                        child.wait(timeout=STOP_GRACE)
                    except subprocess.TimeoutExpired:
                        pass
        for child in children:
            try:
                child.wait(timeout=STOP_GRACE)
            except subprocess.TimeoutExpired:
                pass

    def run(self) -> list[Result]:
        files = test_files(self.tests_dir)
        alone = [path for path in files if path.name in RUN_ALONE]
        side_by_side = [path for path in files if path.name not in RUN_ALONE]
        results: list[Result] = []
        pool = ThreadPoolExecutor(max_workers=self.jobs)
        try:
            results += list(pool.map(self.run_file, side_by_side))
            pool.shutdown()
            for path in alone:
                results.append(self.run_file(path))
        except KeyboardInterrupt:
            # The children first: the pool would wait for them to end by themselves.
            self.stop_children()
            pool.shutdown(wait=True, cancel_futures=True)
            raise
        return results


def summary(results: list[Result]) -> int:
    failed = [result for result in results if result.problem]
    print("=" * 70)
    for result in failed:
        print(f"FAILED FILE {result.name}: {result.problem}")
    tests = sum(result.tests for result in results)
    failures = sum(result.failures for result in results)
    skips = sum(result.skips for result in results)
    print(f"{len(results)} files, {tests} tests, {failures} failures, {skips} skipped, {len(failed)} files failed")
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--jobs", type=int, default=default_jobs(), help="files at once (default: min(4, cores))")
    parser.add_argument("--tests-dir", type=Path, default=Path("tests"))
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if not args.tests_dir.is_dir():
        parser.error(f"{args.tests_dir} is not a folder")
    runner = Runner(args.tests_dir, args.jobs)

    def terminate(signum: int, frame: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, terminate)
    # A background job of a script starts with SIGINT ignored, and the children would inherit that: with a handler
    # of ours the children start with the default again (an ignored signal stays ignored over exec, a handled one not).
    signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        results = runner.run()
    except KeyboardInterrupt:
        print("\nInterrupted: the tests were ended.", file=sys.stderr)
        return 130
    return summary(results)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
