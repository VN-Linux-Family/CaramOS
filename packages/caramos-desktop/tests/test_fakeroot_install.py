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

from harness import FakeRoot, debs, dpkg_hook_commands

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
# Traced as well, to tell the processes of host dpkg hooks apart (hook_processes).
PROCESS_CALLS = "execve,clone,clone3,fork,vfork"
FORK_CALLS = frozenset(("clone", "clone3", "fork", "vfork"))
# One strace line: an optional pid, then the call and its arguments (or the start of them, for "<unfinished ...>"), or
# the end of an unfinished call ("<... clone resumed>, ...) = 123").
LINE_RE = re.compile(
    r"^(?:\[pid\s+(?P<bracket_pid>\d+)\]\s+|(?P<pid>\d+)\s+)?"
    r"(?:(?P<call>\w+)\((?P<args>.*)|<\.\.\. (?P<resumed>\w+) resumed>(?P<rest>.*))$"
)
RESULT_RE = re.compile(r"=\s+(\d+)\s*$")
STRACE_ESCAPE_RE = re.compile(r"\\(?:x([0-9a-fA-F]{2})|([0-7]{1,3})|(.))")
STRACE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "v": "\v", "f": "\f"}
STRING_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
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


def strace_unescape(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        if match[1]:
            return chr(int(match[1], 16))
        if match[2]:
            return chr(int(match[2], 8))
        return STRACE_ESCAPES.get(match[3], match[3])

    return STRACE_ESCAPE_RE.sub(replace, text)


def runs_hook(args: str, hooks: frozenset[str]) -> bool:
    """Whether an execve runs one of the hooks: dpkg starts each with `sh -c [--] <command>`."""
    argv = [strace_unescape(text) for text in STRING_RE.findall(args)[1:]]
    if argv[1:2] != ["-c"]:
        return False
    command = argv[2:]
    if command[:1] == ["--"]:
        command = command[1:]
    return bool(command) and command[0] in hooks


# needrestart's hook, as /etc/dpkg/dpkg.cfg.d/needrestart has it (needrestart 3.6-7ubuntu4.6, Ubuntu 24.04).
NEEDRESTART_HOOK = "(test -x /usr/lib/needrestart/dpkg-status && /usr/lib/needrestart/dpkg-status || cat > /dev/null)"


def hook_processes(trace: str, hooks: frozenset[str]) -> frozenset[str]:
    """The pids that run one of the host's dpkg hook commands, and their children.

    dpkg reads its host configuration whatever --root says (harness.dpkg_hook_commands), so a hook there, such as
    needrestart's status-logger on GitHub's runners, runs during the fake-root install and writes on the host (/run).
    The packages did not cause those writes, so the test sets them apart: only a process that execs `sh -c` with the
    exact command of a configured hook, or descends from one, is excluded. Maintainer scripts are executed directly,
    never through such a command.
    """
    parents: dict[str, str] = {}
    roots: set[str] = set()
    for line in trace.splitlines():
        entry = parse_line(line)
        if entry is None or entry[0] is None:
            continue
        pid, call, args, resumed = entry
        if call in FORK_CALLS:
            result = RESULT_RE.search(args)
            if result:
                parents[result[1]] = pid
        elif call == "execve" and not resumed and runs_hook(args, hooks):
            roots.add(pid)
    excluded: set[str] = set()
    for pid in set(parents) | roots:
        ancestor: str | None = pid
        for _ in range(len(parents) + 1):
            if ancestor is None:
                break
            if ancestor in roots:
                excluded.add(pid)
                break
            ancestor = parents.get(ancestor)
    return frozenset(excluded)


def written_paths(trace: str, ignored: frozenset[str] = frozenset()) -> list[str]:
    """The absolute paths of the writing calls in an strace log, apart from those of the `ignored` pids."""
    paths: list[str] = []
    for line in trace.splitlines():
        entry = parse_line(line)
        if entry is None:
            continue
        pid, call, args, resumed = entry
        if resumed or call not in TRACED_CALLS or (pid is not None and pid in ignored):
            continue
        if call == "openat" and not any(flag in args for flag in OPEN_WRITE_FLAGS):
            continue
        strings = STRING_RE.findall(args)
        if call in NEW_NAME_ONLY:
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


class HookProcessesTests(unittest.TestCase):
    TRACE = "\n".join(
        (
            '10 clone(child_stack=NULL, flags=SIGCHLD) = 11',
            f'11 execve("/usr/local/bin/sh", ["sh", "-c", "--", "{NEEDRESTART_HOOK}"], 0x1 <unfinished ...>',
            '11 <... execve resumed>) = -1 ENOENT (No such file or directory)',
            f'11 execve("/usr/bin/sh", ["sh", "-c", "--", "{NEEDRESTART_HOOK}"], 0x1) = 0',
            '11 clone(child_stack=NULL, flags=SIGCHLD <unfinished ...>',
            '12 mkdir("/run/needrestart", 0755) = -1 EACCES (Permission denied)',
            '11 <... clone resumed>, child_tidptr=0x7f) = 12',
            '11 openat(AT_FDCWD, "/run/needrestart/unpacked", O_WRONLY|O_CREAT|O_APPEND, 0666) = -1 EACCES',
            '10 clone(child_stack=NULL, flags=SIGCHLD) = 13',
            '13 execve("/r/var/lib/dpkg/info/caramos-branding.postinst", ["/r/var/lib/dpkg/info/caramos-bran'
            'ding.postinst", "configure", ""], 0x1 /* 9 vars */) = 0',
            '13 clone(child_stack=NULL, flags=SIGCHLD) = 14',
            '14 execve("/usr/bin/sh", ["sh", "-c", "touch /etc/x"], 0x1 /* 9 vars */) = 0',
            '14 openat(AT_FDCWD, "/etc/x", O_WRONLY|O_CREAT|O_NOCTTY|O_NONBLOCK, 0666) = 3',
            '10 openat(AT_FDCWD, "/r/var/lib/dpkg/status-new", O_WRONLY|O_CREAT|O_TRUNC, 0666) = 8',
        )
    )
    HOOKS = frozenset((NEEDRESTART_HOOK,))

    def test_hook_and_its_children_only(self) -> None:
        self.assertEqual(hook_processes(self.TRACE, self.HOOKS), frozenset(("11", "12")))

    def test_writes_of_maintainer_scripts_stay(self) -> None:
        paths = written_paths(self.TRACE, hook_processes(self.TRACE, self.HOOKS))
        self.assertEqual(paths, ["/etc/x", "/r/var/lib/dpkg/status-new"])

    def test_no_hooks_no_exclusion(self) -> None:
        self.assertEqual(hook_processes(self.TRACE, frozenset()), frozenset())

    def test_escaped_command(self) -> None:
        trace = '20 execve("/usr/bin/sh", ["sh", "-c", "if [ -x \\"$X\\" ]; then x; fi"], 0x1) = 0'
        self.assertEqual(hook_processes(trace, frozenset(('if [ -x "$X" ]; then x; fi',))), frozenset(("20",)))


class DpkgHookCommandsTests(unittest.TestCase):
    def test_reads_the_files_dpkg_reads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config, home = Path(tmp, "etc-dpkg"), Path(tmp, "home")
            (config / "dpkg.cfg.d").mkdir(parents=True)
            home.mkdir()
            (config / "dpkg.cfg").write_text("# comment\nno-debsig\nlog /var/log/dpkg.log\n", encoding="utf-8")
            (config / "dpkg.cfg.d/needrestart").write_text(
                f"# needrestart\nstatus-logger={NEEDRESTART_HOOK}\n", encoding="utf-8"
            )
            (config / "dpkg.cfg.d/local_hooks").write_text(
                'pre-invoke "echo before"\n  post-invoke = \'echo after\'  \n', encoding="utf-8"
            )
            # dpkg skips fragments whose name has a dot (dpkg(1), FILES).
            (config / "dpkg.cfg.d/old.dpkg-old").write_text("post-invoke=echo skipped\n", encoding="utf-8")
            (home / ".dpkg.cfg").write_text("status-logger cat\n", encoding="utf-8")
            self.assertEqual(
                dpkg_hook_commands(home, config),
                frozenset((NEEDRESTART_HOOK, "echo before", "echo after", "cat")),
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

    def trace_install(self) -> str:
        """The strace log of installing the .deb files into the fake root."""
        blocked = ptrace_blocked()
        if blocked:
            self.skipTest(blocked)
        with tempfile.TemporaryDirectory(prefix="caramos-desktop-strace-") as logdir:
            log = Path(logdir) / "strace.log"
            # -s 4096: whole argv strings, so hook_processes can compare a hook's command.
            command = ["strace", "-f", "-qq", "-s", "4096", "-o", str(log), "-e", f"trace={TRACED},{PROCESS_CALLS}"]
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
            return log.read_text(encoding="utf-8", errors="replace")

    def outside_root(self, paths: list[str]) -> list[str]:
        return sorted({path for path in paths if not path.startswith((f"{self.root.base}/", "/dev/"))})

    def test_install_writes_only_inside_root(self) -> None:
        trace = self.trace_install()
        paths = written_paths(trace, hook_processes(trace, dpkg_hook_commands(self.root.home)))
        self.assertTrue(paths, "strace saw no writing call: the trace is not working")
        self.assertEqual(self.outside_root(paths), [], "dpkg wrote outside the fake root")

    def test_host_hook_writes_are_set_apart(self) -> None:
        # A dpkg hook that writes outside the fake root, like needrestart's, is seen and set apart, and only it.
        outside = tempfile.TemporaryDirectory(prefix="caramos-desktop-hook-")
        self.addCleanup(outside.cleanup)
        unpacked = f"{outside.name}/run/unpacked"
        # A stand-in for needrestart's dpkg-status, run the way its hook runs it: it writes outside the fake root.
        status = Path(outside.name, "dpkg-status")
        status.write_text(f'#!/bin/sh\nmkdir -p "{outside.name}/run"\ntouch "{unpacked}"\ncat > /dev/null\n')
        status.chmod(0o755)
        hook = NEEDRESTART_HOOK.replace("/usr/lib/needrestart/dpkg-status", str(status))
        # ~/.dpkg.cfg is one of the files dpkg reads its hooks from; the harness points HOME into the fake root.
        self.root.home.mkdir(parents=True, exist_ok=True)
        (self.root.home / ".dpkg.cfg").write_text(f"status-logger={hook}\n", encoding="utf-8")
        trace = self.trace_install()
        self.assertIn(unpacked, written_paths(trace), "the hook did not run, or strace did not see it")
        paths = written_paths(trace, hook_processes(trace, dpkg_hook_commands(self.root.home)))
        self.assertTrue(paths, "the package's own writes were set apart too")
        self.assertEqual(self.outside_root(paths), [])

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
