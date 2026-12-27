"""caramos-package-helper, the command caramos-settings-common's postinst runs (design 4.1.2).

`caramos-package-helper seed` seeds the migration ledger under --root (or $DPKG_ROOT) and writes nothing else: the
strace check below runs it with the write list and the parser of the caramos-desktop fake root
(packages/caramos-desktop/tests/harness.py), copied here because the Launchpad-like build of caramos-ota sees only
packages/caramos-ota. packages/caramos-desktop/tests/test_harness.py checks that the copy stays equal to the harness.
"""

from __future__ import annotations

import os
import posixpath
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from caramos_ota.release_metadata import PRODUCT_VERSION
from caramos_ota_update.ledger import load_ledger
from caramos_ota_update.registry import discover_migrations
from caramos_ota_update.seed import is_seeded
from caramos_ota_update.version_metadata import caramos_release_content
from computer_1x import on_noble as setUpModule  # noqa: F401

PACKAGE = Path(__file__).resolve().parents[1]
HELPER = PACKAGE / "usr/lib/caramos-ota/caramos-package-helper"
DIST_PACKAGES = PACKAGE / "usr/lib/python3/dist-packages"
LEDGER = "var/lib/caramos-ota/migrations.json"
RELEASE = "etc/caramos-release"
PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
# Writes there are not files.
DEVICES = "/dev/"

# --- copied from packages/caramos-desktop/tests/harness.py (test_harness.py keeps the two equal) -----------------

TRACED = (
    "openat,creat,mkdir,mkdirat,rename,renameat,renameat2,unlink,unlinkat,symlink,symlinkat,link,linkat,chmod,fchmodat,"
    "rmdir,truncate,ftruncate,fchownat,chown,lchown,fchown,fchmod,fchmodat2,utimensat"
)
TRACED_CALLS = frozenset(TRACED.split(","))
# Traced as well, to tell the processes of host dpkg hooks apart (hook_processes) and to follow each process's
# working directory (written_paths).
PROCESS_CALLS = "execve,clone,clone3,fork,vfork,chdir,fchdir"
FORK_CALLS = frozenset(("clone", "clone3", "fork", "vfork"))
CHDIR_CALLS = frozenset(("chdir", "fchdir"))
UNFINISHED = "<unfinished ...>"
SUCCESS_RE = re.compile(r"\)\s+=\s+0\s*$")
# One strace line: an optional pid, then the call and its arguments (or the start of them, for "<unfinished ...>"), or
# the end of an unfinished call ("<... clone resumed>, ...) = 123").
LINE_RE = re.compile(
    r"^(?:\[pid\s+(?P<bracket_pid>\d+)\]\s+|(?P<pid>\d+)\s+)?"
    r"(?:(?P<call>\w+)\((?P<args>.*)|<\.\.\. (?P<resumed>\w+) resumed>(?P<rest>.*))$"
)
RESULT_RE = re.compile(r"=\s+(\d+)\s*$")
# The arguments of a call, as strace -y prints them: a quoted string, or a descriptor with the path behind it
# (`AT_FDCWD</dir>`, `3</dir/file>`), up to the `)` that ends them; the result (`= 3</file>`) comes after it.
ARGUMENT_RE = re.compile(
    r'"(?P<string>(?:[^"\\]|\\.)*)"'
    r"|(?<![\w-])(?:AT_FDCWD|\d+)<(?P<fd>(?:[^>\\]|\\.)*)>"
    r"|(?P<end>\))"
)
OPEN_WRITE_FLAGS = ("O_WRONLY", "O_RDWR", "O_CREAT")
# These calls write only their last path, the new name: a symlink's target and a hard link's source are not written
# (dpkg unpacks an absolute symlink with symlink("/etc/...", "<root>/usr/....dpkg-new")).
NEW_NAME_ONLY = frozenset(("symlink", "symlinkat", "link", "linkat"))


def parse_line(line: str) -> tuple[str | None, str, str, bool] | None:
    """(pid, call, arguments or what follows "resumed>", whether it is a resumed line), or None."""
    match = LINE_RE.match(line)
    if match is None:
        return None
    pid = match["pid"] or match["bracket_pid"]
    if match["call"]:
        return pid, match["call"], match["args"], False
    return pid, match["resumed"], match["rest"], True


def fork_parents(trace: str) -> dict[str, str]:
    """The parent pid of each child pid that a clone, fork or vfork in the trace returned."""
    parents: dict[str, str] = {}
    for line in trace.splitlines():
        entry = parse_line(line)
        if entry is None or entry[0] is None or entry[1] not in FORK_CALLS:
            continue
        result = RESULT_RE.search(entry[2])
        if result:
            parents[result[1]] = entry[0]
    return parents


def call_paths(args: str, cwd: str) -> list[str]:
    """The paths a call names, made absolute: a string after a descriptor is relative to the descriptor's path, any
    other string to `cwd`, and a descriptor with no string after it (ftruncate, fchown, fchmod) is the path itself."""
    paths: list[str] = []
    directory: str | None = None
    for match in ARGUMENT_RE.finditer(args):
        if match["end"]:
            break
        if match["fd"] is not None:
            if directory is not None:
                paths.append(directory)
            directory = match["fd"]
            continue
        paths.append(posixpath.normpath(posixpath.join(cwd if directory is None else directory, match["string"])))
        directory = None
    if directory is not None:
        paths.append(directory)
    return paths


def written_paths(trace: str, ignored: frozenset[str] = frozenset(), cwd: str = "/") -> list[str]:
    """The paths of the writing calls in an strace -y log, apart from those of the `ignored` pids.

    A relative path is made absolute with the descriptor strace -y decodes, or else (mkdir, rename, unlink, creat,
    chmod, truncate, chown...) with the working directory of its process: `cwd` for the first one, then what chdir
    and fchdir change, and a child starts in the directory its parent was in when it called clone, fork or vfork.
    """
    parents = fork_parents(trace)
    cwds: dict[str | None, str] = {}
    # The parent's directory when its last clone, fork or vfork started: a child can run before the call returns.
    forking: dict[str | None, str] = {}
    # The directory a chdir or fchdir names, until it returns.
    pending_chdir: dict[str | None, list[str]] = {}

    def cwd_of(pid: str | None) -> str:
        if pid not in cwds:
            parent = parents.get(pid) if pid is not None else None
            cwds[pid] = forking.get(parent, cwd) if parent is not None else cwd
        return cwds[pid]

    paths: list[str] = []
    for line in trace.splitlines():
        entry = parse_line(line)
        if entry is None:
            continue
        pid, call, args, resumed = entry
        if call in FORK_CALLS:
            if not resumed:
                forking[pid] = cwd_of(pid)
            child = RESULT_RE.search(args)
            if child and child[1] not in cwds:
                cwds[child[1]] = forking.get(pid, cwd_of(pid))
            continue
        if call in CHDIR_CALLS:
            if not resumed:
                pending_chdir[pid] = call_paths(args, cwd_of(pid))[:1]
            if not args.endswith(UNFINISHED):
                target = pending_chdir.pop(pid, [])
                if target and SUCCESS_RE.search(args):
                    cwds[pid] = target[0]
            continue
        if resumed or call not in TRACED_CALLS or (pid is not None and pid in ignored):
            continue
        if call == "openat" and not any(flag in args for flag in OPEN_WRITE_FLAGS):
            continue
        found = call_paths(args, cwd_of(pid))
        paths += found[-1:] if call in NEW_NAME_ONLY else found
    return paths


# --- end of the copy -------------------------------------------------------------------------------------------


def strace_blocked() -> str | None:
    """Why strace cannot run here, or None when it can."""
    if shutil.which("strace", path=PATH) is None:
        return "strace is not installed"
    result = subprocess.run(
        ["strace", "-f", "-qq", "-o", os.devnull, "true"], capture_output=True, text=True, check=False, env={"PATH": PATH}
    )
    if result.returncode != 0:
        return f"strace cannot trace here (ptrace not allowed?): {result.stderr.strip()}"
    return None


def timestamp_count() -> int:
    return sum(1 for item in discover_migrations() if not item.legacy)


class HelperTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-package-helper-")
        self.addCleanup(tmp.cleanup)
        # The fake root, and next to it (outside it) the working directory of the helper: a relative write lands
        # outside the root and shows up.
        self.root = Path(tmp.name) / "root"
        self.work = Path(tmp.name) / "work"
        self.root.mkdir()
        self.work.mkdir()

    def env(self, **extra: str) -> dict[str, str]:
        return {"PATH": PATH, "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", **extra}

    def run_helper(
        self, *args: str, helper: Path = HELPER, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(helper), *args],
            cwd=self.work,
            env=self.env() if env is None else env,
            capture_output=True,
            text=True,
            check=False,
        )

    def assert_seeded(self, root: Path, version: str = PRODUCT_VERSION, by: str = "caramos-settings-common") -> None:
        ledger = load_ledger(root / LEDGER)
        self.assertIsNotNone(ledger)
        assert ledger is not None
        self.assertTrue(is_seeded(ledger))
        self.assertEqual(by, ledger["seeded"]["by"])
        self.assertEqual(version, ledger["seeded"]["version"])
        self.assertEqual(caramos_release_content(version), (root / RELEASE).read_text(encoding="utf-8"))


class HelperTests(HelperTestCase):
    def test_helper_is_executable_and_isolated(self) -> None:
        self.assertTrue(os.access(HELPER, os.X_OK))
        self.assertEqual("#!/usr/bin/python3 -IB", HELPER.read_text(encoding="utf-8").splitlines()[0])

    def test_seed_writes_both_files(self) -> None:
        result = self.run_helper("seed", "--root", str(self.root), "--by", "caramos-settings-common")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(f"seed: seeded {timestamp_count()} migrations at {PRODUCT_VERSION}\n", result.stdout)
        self.assertEqual("", result.stderr)
        self.assert_seeded(self.root)
        self.assertEqual([], os.listdir(self.work))
        self.assertEqual(sorted(["etc", "var"]), sorted(os.listdir(self.root)))

    def test_second_run_finds_the_ledger(self) -> None:
        self.assertEqual(0, self.run_helper("seed", "--root", str(self.root)).returncode)
        ledger = (self.root / LEDGER).read_bytes()
        result = self.run_helper("seed", "--root", str(self.root))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("seed: ledger exists, nothing to do\n", result.stdout)
        self.assertEqual(ledger, (self.root / LEDGER).read_bytes())

    def test_resumes_a_cut_seed(self) -> None:
        self.assertEqual(0, self.run_helper("seed", "--root", str(self.root)).returncode)
        (self.root / RELEASE).unlink()
        result = self.run_helper("seed", "--root", str(self.root))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("seed: resumed, release file written\n", result.stdout)
        self.assert_seeded(self.root)

    def test_release_file_without_ledger(self) -> None:
        (self.root / "etc").mkdir()
        (self.root / RELEASE).write_text(caramos_release_content("1.0.11"), encoding="utf-8")
        result = self.run_helper("seed", "--root", str(self.root))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("seed: /etc/caramos-release exists without a ledger, nothing to do\n", result.stdout)
        self.assertFalse((self.root / "var").exists())

    def test_dpkg_root_without_root_option(self) -> None:
        result = self.run_helper("seed", env=self.env(DPKG_ROOT=str(self.root)))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(f"seed: seeded {timestamp_count()} migrations at {PRODUCT_VERSION}\n", result.stdout)
        self.assert_seeded(self.root)

    def test_root_option_beats_dpkg_root(self) -> None:
        other = self.work / "other"
        result = self.run_helper("seed", "--root", str(self.root), env=self.env(DPKG_ROOT=str(other)))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assert_seeded(self.root)
        self.assertFalse(other.exists())

    def test_empty_root_is_an_error(self) -> None:
        # An empty --root (an unset variable in a postinst) never falls back to $DPKG_ROOT or the host's /.
        for root in ("", "relative/root"):
            with self.subTest(root=root):
                result = self.run_helper("seed", "--root", root, env=self.env(DPKG_ROOT=str(self.root)))
                self.assertEqual(1, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertIn("--root must be an absolute folder", result.stderr)
                self.assertEqual([], os.listdir(self.root))
                self.assertEqual([], os.listdir(self.work))

    def test_symlinked_release_file_is_an_error(self) -> None:
        (self.root / "etc").mkdir()
        (self.root / RELEASE).symlink_to(self.work / "caramos-release")
        result = self.run_helper("seed", "--root", str(self.root))
        self.assertEqual(1, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertIn("is a symlink", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual([], os.listdir(self.work))
        self.assertFalse((self.root / "var").exists())

    def test_by_is_recorded(self) -> None:
        result = self.run_helper("seed", "--root", str(self.root), "--by", "caramos-convert")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assert_seeded(self.root, by="caramos-convert")

    def test_a_damaged_ledger_is_a_warning(self) -> None:
        # The postinst that seeds must not fail with it: the package would stay half-configured.
        (self.root / LEDGER).parent.mkdir(parents=True)
        (self.root / LEDGER).write_text("{not json", encoding="utf-8")
        result = self.run_helper("seed", "--root", str(self.root))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("seed: ledger exists, nothing to do\n", result.stdout)
        self.assertRegex(result.stderr, r"\AWarning: [^\n]*migrations\.json[^\n]*\n\Z")
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse((self.root / RELEASE).exists())

    def test_imports_the_copy_under_its_own_root(self) -> None:
        # Installed in a fake root, the helper runs the caramos-ota of that root, not the one of the system (nor the
        # source tree): here a copy whose version says so.
        fake = self.work / "fake"
        (fake / "usr/lib/caramos-ota").mkdir(parents=True)
        helper = fake / "usr/lib/caramos-ota/caramos-package-helper"
        shutil.copy2(HELPER, helper)
        ignore = shutil.ignore_patterns("__pycache__")
        for name in ("caramos_ota", "caramos_ota_update"):
            shutil.copytree(DIST_PACKAGES / name, fake / "usr/lib/python3/dist-packages" / name, ignore=ignore)
        metadata = fake / "usr/lib/python3/dist-packages/caramos_ota/release_metadata.py"
        text = metadata.read_text(encoding="utf-8")
        self.assertIn(f'PRODUCT_VERSION = "{PRODUCT_VERSION}"', text)
        metadata.write_text(
            text.replace(f'PRODUCT_VERSION = "{PRODUCT_VERSION}"', 'PRODUCT_VERSION = "9.9.9"'), encoding="utf-8"
        )
        result = self.run_helper("seed", "--root", str(self.root), helper=helper)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("at 9.9.9", result.stdout)
        self.assert_seeded(self.root, version="9.9.9")
        # -B: the copy got no __pycache__.
        self.assertEqual([], list(fake.rglob("__pycache__")))


class TracedTests(HelperTestCase):
    def setUp(self) -> None:
        super().setUp()
        blocked = strace_blocked()
        if blocked is not None:
            # In CI a skip would hide the check behind a green job.
            if os.environ.get("CI"):
                raise AssertionError(f"{blocked}: the strace check of caramos-package-helper must run in CI")
            raise unittest.SkipTest(blocked)

    def traced(self, *args: str, env: dict[str, str] | None = None) -> tuple[subprocess.CompletedProcess[str], list[str]]:
        log = self.work.parent / "strace.log"
        command = ["strace", "-f", "-qq", "-y", "-s", "4096", "-o", str(log), "-e", f"trace={TRACED},{PROCESS_CALLS}"]
        result = subprocess.run(
            [*command, str(HELPER), *args],
            cwd=self.work,
            env=self.env() if env is None else env,
            capture_output=True,
            text=True,
            check=False,
        )
        trace = log.read_text(encoding="utf-8", errors="replace")
        log.unlink()
        return result, written_paths(trace, cwd=str(self.work))

    def outside(self, paths: list[str]) -> list[str]:
        inside = f"{self.root}/"
        return sorted({path for path in paths if not path.startswith((inside, DEVICES)) and path != str(self.root)})

    def test_writes_only_under_the_root(self) -> None:
        result, writes = self.traced("seed", "--root", str(self.root))
        self.assertEqual(0, result.returncode, result.stderr)
        # The trace works: it saw both files written.
        self.assertIn(str(self.root / LEDGER), writes)
        self.assertIn(str(self.root / RELEASE), writes)
        self.assertEqual([], self.outside(writes), result.stdout + result.stderr)
        self.assert_seeded(self.root)

    def test_second_run_writes_nothing(self) -> None:
        self.assertEqual(0, self.run_helper("seed", "--root", str(self.root)).returncode)
        result, writes = self.traced("seed", "--root", str(self.root))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("seed: ledger exists, nothing to do\n", result.stdout)
        self.assertEqual([], [path for path in writes if not path.startswith(DEVICES)])

    def test_dpkg_root_writes_only_under_the_root(self) -> None:
        result, writes = self.traced("seed", env=self.env(DPKG_ROOT=str(self.root)))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn(str(self.root / RELEASE), writes)
        self.assertEqual([], self.outside(writes), result.stdout + result.stderr)

    def test_parser_sees_a_write_outside(self) -> None:
        # The copied parser finds a write outside the root, so the checks above can fail.
        trace = f'100 openat(AT_FDCWD</>, "{self.work}/x", O_WRONLY|O_CREAT|O_TRUNC, 0644) = 3</x>\n'
        self.assertEqual([f"{self.work}/x"], self.outside(written_paths(trace)))


if __name__ == "__main__":
    unittest.main()
