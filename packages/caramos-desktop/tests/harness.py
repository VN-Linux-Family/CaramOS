"""A fake root to install and purge the caramos-desktop packages without root (qa.md 3.2, design A6).

dpkg runs under fakeroot with --root, so the maintainer scripts run outside a chroot with DPKG_ROOT set to the fake
root (--force-script-chrootless): that is why every path in them goes through $DPKG_ROOT (dpkg_root_lint.py). For
the same reason FakeRoot refuses to run as root: there, a path without $DPKG_ROOT would change the real system.

The scripts get a minimal environment (FakeRoot.env): no display, no D-Bus session, no runtime folder of the person
running the tests. HOME is a folder of its own next to the fake root, not inside it, so a script that writes to
$HOME writes outside the fake root and the strace check sees it.

dpkg still reads the host's /etc/dpkg/dpkg.cfg and /etc/dpkg/dpkg.cfg.d/, whatever --root and --admindir say, and no
option or environment variable points it elsewhere (dpkg(1), FILES; dpkg 1.22.6). Their hooks (pre-invoke,
post-invoke, status-logger) run during every fake-root call; dpkg_hook_commands lists them, and hook_processes sets
their processes apart in the strace check. The third file dpkg reads, ~/.dpkg.cfg, is the one in FakeRoot's own
HOME.

FakeRoot(base, traced=True) runs every dpkg call under strace and fails it when dpkg, a maintainer script or one of
their children wrote outside the fake root (TC-MS-19), whether the call itself succeeded or not. Relative paths count
too: strace -y gives the directory behind a descriptor, and written_paths follows each process's working directory.

FakeRoot.extract unpacks a .deb with `dpkg-deb -x`, outside dpkg: that is how caramos-ota ($CARAMOS_OTA_DEB, ota_deb)
gets into the fake root, as its own maintainer scripts do not take their paths through $DPKG_ROOT.
"""

from __future__ import annotations

import os
import posixpath
import re
import resource
import shutil
import subprocess
import tempfile
import unittest
import weakref
from pathlib import Path

DEBS_VARIABLE = "CARAMOS_DESKTOP_DEBS"
# The caramos-ota .deb that caramos-settings-common's postinst needs (its caramos-package-helper): `make test` builds a
# stamped one into dist/ota/ unless the variable is already set.
OTA_DEB_VARIABLE = "CARAMOS_OTA_DEB"
DPKG_CONFIG_DIR = Path("/etc/dpkg")
HOOK_OPTIONS = frozenset(("pre-invoke", "post-invoke", "status-logger"))
# dpkg reads the fragments in dpkg.cfg.d/ whose names match this (dpkg(1), FILES).
FRAGMENT_NAME_RE = re.compile(r"[0-9a-zA-Z_-]+")
# "option value", "option=value" or "option = value"; quotes around the value are dropped, as dpkg does.
CONFIG_LINE_RE = re.compile(r"(?P<option>[0-9A-Za-z-]+)(?:\s*=\s*|\s+)(?P<value>.*)")

# The whole environment of a dpkg call, apart from HOME, TMPDIR and QA_FAIL_AT. fakeroot needs only PATH (getopt,
# sed, cut; it sets FAKEROOTKEY, LD_LIBRARY_PATH and LD_PRELOAD itself), dpkg needs ldconfig and start-stop-daemon
# in PATH.
PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
LOCALE = "C.UTF-8"
# What FakeRoot makes itself: dpkg's database and log, and TMPDIR. Anything else left after a purge is a leftover.
ADMINDIR = "var/lib/dpkg"
SKELETON = frozenset(("var", "var/lib", ADMINDIR, "var/log", "var/log/dpkg.log", "tmp"))
ROOT_REFUSED = (
    "FakeRoot refuses to run as root: dpkg runs the maintainer scripts outside a chroot "
    "(--force-script-chrootless), so a path without $DPKG_ROOT would change this machine. "
    "Run the tests as a normal user."
)

# --- strace ----------------------------------------------------------------------------------------------------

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
STRACE_ESCAPE_RE = re.compile(r"\\(?:x([0-9a-fA-F]{2})|([0-7]{1,3})|(.))")
STRACE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "v": "\v", "f": "\f"}
STRING_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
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
# needrestart's hook, as /etc/dpkg/dpkg.cfg.d/needrestart has it (needrestart 3.6-7ubuntu4.6, Ubuntu 24.04): the
# host hook the tests stand in for.
NEEDRESTART_HOOK = "(test -x /usr/lib/needrestart/dpkg-status && /usr/lib/needrestart/dpkg-status || cat > /dev/null)"
# Writes there are not files: dpkg and the scripts write to /dev/null.
DEVICES = "/dev/"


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


def hook_processes(trace: str, hooks: frozenset[str]) -> frozenset[str]:
    """The pids that run one of the host's dpkg hook commands, and their children.

    dpkg reads its host configuration whatever --root says (dpkg_hook_commands), so a hook there, such as
    needrestart's status-logger on GitHub's runners, runs during the fake-root install and writes on the host (/run).
    The packages did not cause those writes, so the check sets them apart: only a process that execs `sh -c` with the
    exact command of a configured hook, or descends from one, is excluded. Maintainer scripts are executed directly,
    never through such a command.
    """
    parents = fork_parents(trace)
    roots: set[str] = set()
    for line in trace.splitlines():
        entry = parse_line(line)
        if entry is None or entry[0] is None:
            continue
        pid, call, args, resumed = entry
        if call == "execve" and not resumed and runs_hook(args, hooks):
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


def ptrace_blocked() -> str | None:
    """Why strace cannot run here, or None when it can."""
    if shutil.which("strace", path=PATH) is None:
        return "strace is not installed"
    command = ["strace", "-f", "-qq", "-o", os.devnull, "true"]
    result = subprocess.run(command, capture_output=True, text=True, check=False, env={"PATH": PATH})
    if result.returncode != 0:
        return f"strace cannot trace here (ptrace not allowed?): {result.stderr.strip()}"
    return None


def skip_or_fail(blocked: str) -> None:
    """Skip the calling test; fail it in CI, where a skip would hide TC-MS-19 behind a green job."""
    if os.environ.get("CI"):
        raise AssertionError(f"{blocked}: the strace check (TC-MS-19) must run in CI")
    raise unittest.SkipTest(blocked)


def require_strace() -> None:
    """Skip the calling test when strace cannot run; fail it in CI."""
    blocked = ptrace_blocked()
    if blocked is not None:
        skip_or_fail(blocked)


def require_tools(*tools: str) -> None:
    """Skip the calling test when one of the tools is not installed; fail it in CI."""
    missing = [tool for tool in tools if shutil.which(tool, path=PATH) is None]
    if missing:
        skip_or_fail(f"not installed: {', '.join(missing)}")


def few_file_descriptors() -> None:
    """Lower the soft open-file limit in the traced process: faked closes every descriptor up to it when it starts,
    and under strace that takes about 40 s with the limit of a desktop session (1048576)."""
    hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(1024, hard), hard))


# --- the fake root ---------------------------------------------------------------------------------------------


def debs() -> list[Path]:
    """The .deb files in $CARAMOS_DESKTOP_DEBS (`make test` sets it); the calling test skips when it is unset, and
    fails in CI, where a skip would hide the package tests behind a green job."""
    folder = os.environ.get(DEBS_VARIABLE)
    if not folder:
        unset = f"{DEBS_VARIABLE} is not set: run `make test`, which builds the .deb files"
        if os.environ.get("CI"):
            raise AssertionError(f"{unset}: the tests of the built packages must run in CI")
        raise unittest.SkipTest(unset)
    found = sorted(Path(folder).resolve().glob("*.deb"))
    if not found:
        raise FileNotFoundError(f"no .deb file in {DEBS_VARIABLE}={folder}")
    return found


def ota_deb() -> Path:
    """The caramos-ota .deb in $CARAMOS_OTA_DEB (`make test` sets it); the calling test skips when it is unset, and
    fails in CI, where a skip would hide the seed tests behind a green job."""
    value = os.environ.get(OTA_DEB_VARIABLE)
    if not value:
        unset = f"{OTA_DEB_VARIABLE} is not set: run `make test`, which builds the caramos-ota .deb"
        if os.environ.get("CI"):
            raise AssertionError(f"{unset}: the seed tests (TC-MS-12, TC-MS-13) must run in CI")
        raise unittest.SkipTest(unset)
    deb = Path(value).resolve()
    if not deb.is_file():
        raise FileNotFoundError(f"{OTA_DEB_VARIABLE}={value} is not a file")
    return deb


def dpkg_hook_commands(home: Path, config_dir: Path = DPKG_CONFIG_DIR) -> frozenset[str]:
    """The hook commands (pre-invoke, post-invoke, status-logger) of dpkg's configuration files.

    Those are config_dir/dpkg.cfg.d/*, config_dir/dpkg.cfg and home/.dpkg.cfg, the files dpkg reads.
    """
    fragments = config_dir / "dpkg.cfg.d"
    files = sorted(path for path in fragments.glob("*") if FRAGMENT_NAME_RE.fullmatch(path.name))
    files += [config_dir / "dpkg.cfg", home / ".dpkg.cfg"]
    commands: set[str] = set()
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            match = CONFIG_LINE_RE.fullmatch(line.strip())
            if match is None or match["option"] not in HOOK_OPTIONS:
                continue
            value = match["value"]
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            commands.add(value)
    return frozenset(commands)


class FakeRoot:
    """An empty system under `base`, with its own dpkg database, and a HOME of its own next to it.

    With traced=True every dpkg call runs under strace and raises AssertionError when anything was written outside
    `base`; `trace` and `writes` then hold the strace log and the written paths of the last call.
    """

    def __init__(self, base: Path, *, traced: bool = False) -> None:
        if os.geteuid() == 0:
            raise RuntimeError(ROOT_REFUSED)
        if traced:
            require_tools("fakeroot")
            require_strace()
        self.base = base.resolve()
        self.admindir = self.base / ADMINDIR
        self.traced = traced
        self.trace = ""
        self.writes: list[str] = []
        # dpkg reads ~/.dpkg.cfg, so the person's own file stays out; outside base, so writes there count.
        self.home = Path(tempfile.mkdtemp(prefix=f"{self.base.name}-home-", dir=self.base.parent))
        self._remove_home = weakref.finalize(self, shutil.rmtree, self.home, ignore_errors=True)
        for folder in ("info", "updates", "triggers"):
            (self.admindir / folder).mkdir(parents=True, exist_ok=True)
        for name in ("status", "available"):
            (self.admindir / name).touch()
        (self.base / "var/log").mkdir(parents=True, exist_ok=True)
        (self.base / "tmp").mkdir(exist_ok=True)

    def close(self) -> None:
        """Remove HOME; the caller owns `base`."""
        self._remove_home()

    def argv(self, *args: str) -> list[str]:
        """The dpkg command line."""
        return [
            "fakeroot",
            "dpkg",
            f"--root={self.base}",
            f"--admindir={self.admindir}",
            "--force-not-root",
            "--force-script-chrootless",
            "--force-depends",
            f"--log={self.base}/var/log/dpkg.log",
            # Command-line options come after dpkg's host configuration: a host path-exclude (Ubuntu's minimized
            # images drop /usr/share/doc, man pages, locales) must not drop files from the fake root.
            "--path-include=*",
            *args,
        ]

    def env(self, fail_at: str | None = None) -> dict[str, str]:
        """The whole environment dpkg runs with; QA_FAIL_AT makes a maintainer script fail on purpose (qa.md 3.2)."""
        # Built from nothing, so FAKEROOTDONTTRYCHOWN in particular stays unset: fakeroot then tries the real chown
        # first, which is what makes a chown outside the root visible to strace.
        env = {"PATH": PATH, "LANG": LOCALE, "LC_ALL": LOCALE}
        env |= {"TMPDIR": str(self.base / "tmp"), "HOME": str(self.home)}
        if fail_at is not None:
            env["QA_FAIL_AT"] = fail_at
        return env

    def dpkg(self, *args: str, fail_at: str | None = None) -> subprocess.CompletedProcess[str]:
        if self.traced:
            return self._traced(args, fail_at)
        return subprocess.run(
            self.argv(*args), cwd=self.base, env=self.env(fail_at), capture_output=True, text=True, check=False
        )

    def install(self, *debs: Path) -> subprocess.CompletedProcess[str]:
        return self._checked("--install", *map(str, debs))

    def extract(self, *debs: Path) -> list[str]:
        """Unpack the .deb files into the fake root with `dpkg-deb -x`; return the entries that were not there before,
        relative to the root.

        dpkg does not know them: no database entry and no maintainer script. caramos-ota's own postinst takes no path
        through $DPKG_ROOT, so it must never run here, and its files are all the caramos-desktop scripts need (its
        caramos-package-helper). The --force-depends of `argv` lets the packages that depend on it install anyway.
        """
        before = set(_tree(self.base))
        for deb in debs:
            command = ["dpkg-deb", "-x", str(deb), str(self.base)]
            result = subprocess.run(command, env=self.env(), capture_output=True, text=True, check=False)
            if result.returncode != 0:
                raise AssertionError(f"dpkg-deb -x {deb} failed ({result.returncode}):\n{result.stdout}{result.stderr}")
        return sorted(set(_tree(self.base)) - before)

    def purge(self, *packages: str) -> subprocess.CompletedProcess[str]:
        return self._checked("--purge", *packages)

    def status(self, package: str) -> str:
        """`${db:Status-Abbrev}` of the package ("ii", "rc"...), or "" when dpkg does not know it."""
        result = subprocess.run(
            ["dpkg-query", f"--admindir={self.admindir}", "-W", "-f", "${db:Status-Abbrev}", package],
            env=self.env(),
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.rstrip() if result.returncode == 0 else ""

    def outside(self, paths: list[str]) -> list[str]:
        """The paths that are neither in the fake root nor devices."""
        inside = f"{self.base}/"
        return sorted({path for path in paths if not path.startswith((inside, DEVICES)) and path != str(self.base)})

    def leftovers(self) -> list[str]:
        """Every file, symlink and directory in the fake root apart from its skeleton (dpkg's database and log,
        TMPDIR), relative to it, then everything in HOME as `~/...`."""
        found = [path for path in _tree(self.base) if path not in SKELETON and not path.startswith(f"{ADMINDIR}/")]
        found += [f"~/{path}" for path in _tree(self.home)]
        return sorted(found)

    def _traced(self, args: tuple[str, ...], fail_at: str | None) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory(prefix="caramos-desktop-strace-") as logdir:
            log = Path(logdir) / "strace.log"
            # -s 4096: whole argv strings, so hook_processes can compare a hook's command. -y: the path behind each
            # descriptor, so written_paths can resolve the relative path of an *at call.
            command = ["strace", "-f", "-qq", "-y", "-s", "4096", "-o", str(log)]
            command += ["-e", f"trace={TRACED},{PROCESS_CALLS}"]
            result = subprocess.run(
                command + self.argv(*args),
                cwd=self.base,
                env=self.env(fail_at),
                capture_output=True,
                text=True,
                check=False,
                preexec_fn=few_file_descriptors,
            )
            self.trace = log.read_text(encoding="utf-8", errors="replace")
        hooks = hook_processes(self.trace, dpkg_hook_commands(self.home))
        self.writes = written_paths(self.trace, hooks, cwd=str(self.base))
        call = " ".join(args)
        if not self.writes:
            raise AssertionError(
                f"strace saw no writing call in dpkg {call} (exit status {result.returncode}): the trace is not "
                f"working, or dpkg failed before writing:\n{result.stdout}{result.stderr}"
            )
        outside = self.outside(self.writes)
        if outside:
            raise AssertionError(
                f"dpkg {call} wrote outside the fake root {self.base}:\n  "
                + "\n  ".join(outside)
                + f"\n{result.stdout}{result.stderr}"
            )
        return result

    def _checked(self, *args: str) -> subprocess.CompletedProcess[str]:
        result = self.dpkg(*args)
        if result.returncode != 0:
            raise AssertionError(f"dpkg {' '.join(args)} failed ({result.returncode}):\n{result.stdout}{result.stderr}")
        return result


def _tree(top: Path) -> list[str]:
    """Every entry below top, relative to it; symlinks to directories are listed, not followed."""
    entries: list[str] = []
    for folder, directories, files in os.walk(top):
        relative = Path(folder).relative_to(top)
        entries += [(relative / name).as_posix() for name in directories + files]
    return entries
