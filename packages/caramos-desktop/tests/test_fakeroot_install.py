"""The caramos-desktop packages install and purge in a fake root, without root (MS-19, qa.md 3.2)."""

from __future__ import annotations

import os
import re
import resource
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from harness import FakeRoot, debs

BINARIES = (
    "caramos-desktop-cinnamon",
    "caramos-desktop-xfce",
    "caramos-settings-common",
    "caramos-settings-cinnamon",
    "caramos-settings-xfce",
    "caramos-branding",
)
TRACED = (
    "openat,creat,mkdir,mkdirat,rename,renameat,renameat2,unlink,unlinkat,symlink,symlinkat,link,linkat,chmod,fchmodat"
)
TRACED_CALLS = frozenset(TRACED.split(","))
# One strace line: an optional pid, the call, then its arguments (or the start of them, for "<unfinished ...>").
CALL_RE = re.compile(r"^(?:\[pid\s+\d+\]\s+|\d+\s+)?(?P<call>\w+)\((?P<args>.*)$")
STRING_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
OPEN_WRITE_FLAGS = ("O_WRONLY", "O_RDWR", "O_CREAT")
# These calls write only their last path, the new name: a symlink's target and a hard link's source are not written
# (dpkg unpacks an absolute symlink with symlink("/etc/...", "<root>/usr/....dpkg-new")).
NEW_NAME_ONLY = frozenset(("symlink", "symlinkat", "link", "linkat"))


def written_paths(trace: str) -> list[str]:
    """The absolute paths of the writing calls in an strace log."""
    paths: list[str] = []
    for line in trace.splitlines():
        match = CALL_RE.match(line)
        if match is None or match["call"] not in TRACED_CALLS:
            continue
        args = match["args"]
        if match["call"] == "openat" and not any(flag in args for flag in OPEN_WRITE_FLAGS):
            continue
        strings = STRING_RE.findall(args)
        if match["call"] in NEW_NAME_ONLY:
            strings = strings[-1:]
        paths += [path for path in strings if path.startswith("/")]
    return paths


def ptrace_blocked() -> str | None:
    """Why strace cannot run here, or None when it can."""
    if shutil.which("strace") is None:
        return "strace is not installed"
    command = ["strace", "-f", "-qq", "-o", os.devnull, "true"]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return f"strace cannot trace here (ptrace not allowed?): {result.stderr.strip()}"
    return None


def few_file_descriptors() -> None:
    """Lower the soft open-file limit in the traced process: faked closes every descriptor up to it when it starts,
    and under strace that takes about 40 s with the limit of a desktop session (1048576)."""
    hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(1024, hard), hard))


class WrittenPathsTests(unittest.TestCase):
    def test_link_targets_and_sources_are_not_written(self) -> None:
        trace = "\n".join(
            (
                '12 symlink("/etc/caramos/identity/os-release", "/r/usr/lib/os-release.dpkg-new") = 0',
                '12 symlinkat("/etc/alternatives/x", AT_FDCWD, "/r/usr/bin/x.dpkg-tmp") = 0',
                '12 link("/etc/passwd", "/r/x") = 0',
                '12 linkat(AT_FDCWD, "/etc/group", AT_FDCWD, "/r/y", 0) = 0',
            )
        )
        self.assertEqual(
            written_paths(trace), ["/r/usr/lib/os-release.dpkg-new", "/r/usr/bin/x.dpkg-tmp", "/r/x", "/r/y"]
        )

    def test_rename_writes_both_paths(self) -> None:
        trace = "\n".join(
            (
                '12 rename("/r/a", "/r/b") = 0',
                '[pid 13] renameat(AT_FDCWD, "/r/c", AT_FDCWD, "/r/d") = 0',
                '13 renameat2(AT_FDCWD, "/r/e", AT_FDCWD, "/r/f", RENAME_NOREPLACE) = 0',
            )
        )
        self.assertEqual(written_paths(trace), ["/r/a", "/r/b", "/r/c", "/r/d", "/r/e", "/r/f"])

    def test_openat_counts_only_when_writing(self) -> None:
        trace = "\n".join(
            (
                '12 openat(AT_FDCWD, "/etc/ld.so.cache", O_RDONLY|O_CLOEXEC) = 3',
                '12 openat(AT_FDCWD, "/r/var/lib/dpkg/status-new", O_WRONLY|O_CREAT|O_TRUNC, 0666) = 8',
                '12 openat(AT_FDCWD, "/r/var/lib/dpkg/lock", O_RDWR|O_CREAT|O_TRUNC, 0660) = 4',
                '12 openat(AT_FDCWD, "/r/var/log/dpkg.log", O_WRONLY|O_APPEND <unfinished ...>',
            )
        )
        self.assertEqual(
            written_paths(trace), ["/r/var/lib/dpkg/status-new", "/r/var/lib/dpkg/lock", "/r/var/log/dpkg.log"]
        )


class FakeRootInstallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.debs = debs()
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.root = FakeRoot(Path(tmp.name))

    def test_all_binaries_install(self) -> None:
        self.root.install(*self.debs)
        for package in BINARIES:
            with self.subTest(package=package):
                self.assertEqual(self.root.status(package), "ii")

    def test_install_writes_only_inside_root(self) -> None:
        blocked = ptrace_blocked()
        if blocked:
            self.skipTest(blocked)
        with tempfile.TemporaryDirectory(prefix="caramos-desktop-strace-") as logdir:
            log = Path(logdir) / "strace.log"
            command = ["strace", "-f", "-qq", "-o", str(log), "-e", f"trace={TRACED}"]
            command += self.root.argv("--install", *map(str, self.debs))
            result = subprocess.run(
                command,
                cwd=self.root.base,
                env=self.root.env(),
                capture_output=True,
                text=True,
                check=False,
                preexec_fn=few_file_descriptors,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            trace = log.read_text(encoding="utf-8", errors="replace")
        paths = written_paths(trace)
        self.assertTrue(paths, "strace saw no writing call: the trace is not working")
        root = f"{self.root.base}/"
        outside = sorted({path for path in paths if not path.startswith((root, "/dev/"))})
        self.assertEqual(outside, [], "dpkg wrote outside the fake root")

    def test_purge_leaves_only_dpkg_records(self) -> None:
        self.root.install(*self.debs)
        self.root.purge(*BINARIES)
        left = sorted(
            str(path.relative_to(self.root.base)) for path in self.root.base.rglob("*")
            if path.is_file() and not path.is_symlink()
        )
        self.assertEqual([path for path in left if not path.startswith(("var/lib/dpkg/", "var/log/"))], [])


if __name__ == "__main__":
    unittest.main()
