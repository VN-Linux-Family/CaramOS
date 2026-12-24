#!/usr/bin/env python3
"""Run the test files of tests/ side by side, one process per file: `make test` calls it.

    python3 -B tools/run_tests.py [--jobs N] [--file-timeout SECONDS] [--part K/N] [--tests-dir tests]

The files are those that `python3 -m unittest discover -s tests` finds (tests/test*.py, not below the folder). Each one
runs as `python3 -B -m unittest discover -v -s <tests-dir> -p <file>` in the folder this is started from: discover's
own path and loader, in the environment of this process (plus CARAMOS_TEST_WORKERS, below), so a test has what it had
one after the other. The longest files start first, by their size, so that the job ends when the last long one does and
no table needs to be kept up to date. CARAMOS_TEST_WORKERS is the share of the cores that a file's own process pools
may use (harness.pool_workers): the cores divided by the number of files that run at once, or by the files left when
there are fewer than --jobs, so that four files at once do not start sixteen workers and the last file gets the cores
that the others leave.

--jobs: how many files at once; the default is the smaller of 4 and the number of cores this process may use, and
`make test TEST_JOBS=1` runs them one after the other.
--file-timeout: seconds one file may run (default 1500, below the job's own limit in pr-checks.yml). A file that is
still running then is ended (SIGINT, SIGKILL after 10 s) and counts as failed, with what it said until then; without
this a hung test would end the whole job from outside and leave a log that does not name it.

--part K/N: only part K of N, for N machines side by side (pr-checks.yml runs 1/2 and 2/2). Every file is in exactly one
part, whatever N is: the longest first, each into the part that has the least so far, by size. A new file needs no list.

`started <file>` is printed when a file starts. Each file's output goes to a temporary file and is printed in one piece
when the file ends, never mixed with another's; on every way out (the time limit, Ctrl+C, SIGTERM) what each running
file has said so far is printed too. At the end: one line per failed file, the number of tests, failures (with errors
and unexpected successes) and skips of all files, and the exit status: 1 when a file failed, timed out, was ended by a
signal, ended without saying "Ran N tests", could not be imported, or ran no test although it has test classes (a text
match on `class X(...TestCase...)`: a file whose classes come from elsewhere is not caught, as with discover). 2: no
test file found, or none in this part. 130: stopped by a signal.
Ctrl+C and SIGTERM end the children: SIGINT first, so that the tests clean up their fake roots, SIGKILL after 10 s; a
second signal changes nothing.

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
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

# Files that cannot run side by side with others, with the reason. Empty: every file has been made safe.
RUN_ALONE: dict[str, str] = {}

RAN_RE = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)
RESULT_RE = re.compile(r"^(?:OK|FAILED|NO TESTS RAN)(?: \(([^)]*)\))?\s*$", re.MULTILINE)
COUNT_RE = re.compile(r"([a-z ]+)=(\d+)")
TEST_CLASS_RE = re.compile(r"^\s*class\s+\w+\(.*\bTestCase\b.*\)\s*:", re.MULTILINE)
STOP_GRACE = 10  # seconds between SIGINT and SIGKILL of the children
FILE_TIMEOUT = 1500  # seconds one file may run


@dataclass
class Result:
    name: str
    output: str
    status: int
    tests: int = 0
    failures: int = 0
    skips: int = 0
    problem: str = ""  # why the file counts as failed; empty when it passed


def cores() -> int:
    """The cores this process may use (as nproc and harness.pool_workers count them)."""
    return len(os.sched_getaffinity(0))


def default_jobs() -> int:
    return max(1, min(4, cores()))


def test_files(tests_dir: Path) -> list[Path]:
    """The files discover finds, longest first (name as the tie-break, so the order is the same every time)."""
    files = [path for path in tests_dir.glob("test*.py") if path.is_file()]
    return sorted(files, key=lambda path: (-path.stat().st_size, path.name))


def part_of(files: list[Path], part: int, parts: int) -> list[Path]:
    """The files of part `part` (from 1) of `parts`, in the order of `files` (longest first)."""
    sizes = [0] * parts
    mine = []
    for path in files:
        least = sizes.index(min(sizes))
        sizes[least] += path.stat().st_size
        if least == part - 1:
            mine.append(path)
    return mine


def part_argument(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"([1-9]\d*)/([1-9]\d*)", text)
    if not match or int(match[1]) > int(match[2]):
        raise argparse.ArgumentTypeError(f"{text!r} is not K/N with K from 1 to N")
    return int(match[1]), int(match[2])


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
    counts = {key.strip(): int(value) for key, value in COUNT_RE.findall(summary.group(1) or "")} if summary else {}
    result.failures = counts.get("failures", 0) + counts.get("errors", 0) + counts.get("unexpected successes", 0)
    result.skips = counts.get("skipped", 0)
    if not result.problem:
        if summary is None:
            result.problem = "no OK, FAILED or NO TESTS RAN line after 'Ran N tests'"
        elif summary.group(0).startswith("FAILED") or status not in ((0, 5) if result.tests == 0 else (0,)):
            result.problem = f"failed (status {status})"
        elif result.tests == 0 and result.skips == 0 and TEST_CLASS_RE.search(path.read_text(encoding="utf-8", errors="replace")):
            result.problem = "ran no test, although the file has test classes"
    return result


class Running:
    """A file that runs now: its child process and the temporary file that holds its output."""

    def __init__(self, path: Path, child: subprocess.Popen, output: tempfile._TemporaryFileWrapper) -> None:
        self.path, self.child, self.output = path, child, output

    def said(self) -> str:
        self.output.flush()
        with open(self.output.name, "rb") as handle:
            return handle.read().decode("utf-8", errors="replace")


class Runner:
    def __init__(self, tests_dir: Path, files: list[Path], jobs: int, file_timeout: float = FILE_TIMEOUT) -> None:
        self.tests_dir = tests_dir
        self.files = files
        self.jobs = jobs
        self.file_timeout = file_timeout
        self.lock = threading.Lock()
        self.running: dict[int, Running] = {}
        self.unfinished = 0
        self.stopping = False

    def environment(self) -> dict[str, str]:
        """The environment of a file that starts now: the cores are shared between the files that run at once (or the
        files that are left, when there are fewer than --jobs), for the pools that tests start themselves
        (harness.pool_workers), so four files at once do not make sixteen processes."""
        env = dict(os.environ)
        env["CARAMOS_TEST_WORKERS"] = str(max(1, cores() // max(1, min(self.jobs, self.unfinished))))
        return env

    def say(self, path: Path, result: Result) -> None:
        print(f"===== {path.name}: {'FAILED, ' + result.problem if result.problem else 'ok'} =====")
        print(result.output, end="" if result.output.endswith("\n") else "\n")
        print(flush=True)

    def end_child(self, child: subprocess.Popen) -> None:
        """SIGINT to its process group, SIGKILL after STOP_GRACE seconds (also when a second signal came)."""
        try:
            os.killpg(child.pid, signal.SIGINT)
            try:
                child.wait(timeout=STOP_GRACE)
            except subprocess.TimeoutExpired:
                pass
        finally:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            child.wait()

    def run_file(self, path: Path) -> Result:
        command = [sys.executable, "-B", "-m", "unittest", "discover", "-v", "-s", str(self.tests_dir), "-p", path.name]
        with self.lock:
            if self.stopping:
                return Result(path.name, "", 0, problem="not started: stopped")
            output = tempfile.NamedTemporaryFile(prefix="run-tests-", suffix=".log")
            print(f"started {path.name}", flush=True)
            # Its own session: a Ctrl+C at the terminal reaches only this runner, which ends the children in order.
            child = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                env=self.environment(),
                start_new_session=True,
            )
            running = self.running[child.pid] = Running(path, child, output)
        timed_out = False
        try:
            child.wait(timeout=self.file_timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            self.end_child(child)
        except BaseException:
            self.end_child(child)
            raise
        with self.lock:
            self.running.pop(child.pid, None)
            self.unfinished -= 1
        said = running.said()
        output.close()
        result = judge(path, said, child.returncode)
        if timed_out:
            result.problem = f"timed out after {self.file_timeout:g} s"
        elif self.stopping and not result.problem:
            result.problem = "stopped"
        with self.lock:
            self.say(path, result)
        return result

    def stop_children(self) -> None:
        """End every running file (the workers print what each said), then wait for them."""
        with self.lock:
            self.stopping = True
            children = [running.child for running in self.running.values()]
        for child in children:
            try:
                os.killpg(child.pid, signal.SIGINT)
            except (ProcessLookupError, PermissionError):
                pass
        end = time.monotonic() + STOP_GRACE
        for child in children:
            try:
                child.wait(timeout=max(0.1, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                pass
        for child in children:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

    def run(self) -> list[Result]:
        files = self.files
        alone = [path for path in files if path.name in RUN_ALONE]
        side_by_side = [path for path in files if path.name not in RUN_ALONE]
        self.unfinished = len(files)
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
    parser.add_argument("--file-timeout", type=float, default=FILE_TIMEOUT, help="seconds one file may run (1500)")
    parser.add_argument("--part", type=part_argument, default=(1, 1), metavar="K/N",
                        help="only part K of N of the files (default: 1/1, all)")
    parser.add_argument("--tests-dir", type=Path, default=Path("tests"))
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if not args.tests_dir.is_dir():
        parser.error(f"{args.tests_dir} is not a folder")
    if args.file_timeout <= 0:
        parser.error("--file-timeout must be positive")
    everything = test_files(args.tests_dir)
    part, parts = args.part
    files = part_of(everything, part, parts)
    if not files:
        print(f"No test*.py file in {args.tests_dir}" + (f" for part {part}/{parts}" if everything else ""),
              file=sys.stderr)
        return 2
    if parts > 1:
        print(f"Part {part}/{parts}: {len(files)} of {len(everything)} files", flush=True)
    runner = Runner(args.tests_dir, files, args.jobs, args.file_timeout)

    def terminate(signum: int, frame: object) -> None:
        # The first signal stops the run; a second one must not break the stop (the children get their SIGKILL).
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, terminate)
    # A background job of a script starts with SIGINT ignored, and the children would inherit that: with a handler
    # of ours the children start with the default again (an ignored signal stays ignored over exec, a handled one not).
    signal.signal(signal.SIGINT, terminate)
    try:
        results = runner.run()
    except KeyboardInterrupt:
        print("\nInterrupted: the tests were ended.", file=sys.stderr)
        return 130
    return summary(results)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
