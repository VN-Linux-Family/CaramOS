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
their processes apart in the strace check. What needrestart's hook says on dpkg's stderr is left out of the result
(NEEDRESTART_LINE_RE), so that a test can ask for an empty one. The third file dpkg reads, ~/.dpkg.cfg, is the one in
FakeRoot's own HOME.

FakeRoot(base, traced=True) runs every dpkg call under strace and fails it when dpkg, a maintainer script or one of
their children wrote outside the fake root (TC-MS-19), whether the call itself succeeded or not. Relative paths count
too: strace -y gives the directory behind a descriptor, and written_paths follows each process's working directory.

FakeRoot.extract unpacks a .deb with `dpkg-deb -x`, outside dpkg: that is how caramos-ota ($CARAMOS_OTA_DEB, ota_deb)
gets into the fake root, as its own maintainer scripts do not take their paths through $DPKG_ROOT.

dpkg never processes the trigger of a package with a missing dependency, whatever --force-depends says: the package
stays "triggers-pending" (dpkg 1.22.6). So FakeRoot.dpkg records what the .deb files it is given depend on, and the root
does not have, as provided by a package without files (PROVIDER).

FakeRoot.dpkg can make a package of fakepkg.failpoints fail (fail_at), or be killed like in a power cut (fail_at="kill",
kill_at=n). dpkg's standard input is always closed: a question about a conffile is an error, never a wait. UNATTENDED
holds the options of an unattended update, which asks nothing.

A call ends when the last process it started has ended, not when dpkg has. dpkg does not wait for a status-logger, such
as needrestart's on GitHub's runners, while fakeroot ends its server (faked) as soon as its command ends. A program that
starts after that finds no server, makes the server's message queues and semaphore anew (libfakeroot does, when it is
loaded) and waits on them for ever; it held dpkg's stderr, so the call never ended either. So fakeroot runs dpkg below a
shell that waits for all of them (WAIT_FOR_ALL). A call that still takes longer than CALL_LIMIT is ended, with all its
processes and queues, and fails with the list of them. So does a call after which a process of it runs on that closed
all its descriptors, such as a daemon a script started: WAIT_FOR_ALL cannot see it (LEFT_GRACE).
"""

from __future__ import annotations

import os
import posixpath
import re
import resource
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
import weakref
from collections.abc import Callable
from pathlib import Path

from fakepkg import COMPOSED, COUNT_FILE, FAILPOINT, SCRIPTS, make_deb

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

# libfakeroot 1.37 (Ubuntu 26.04) writes this when a signal interrupts its wait for an answer. It waits again, and
# nothing is lost (send_get_fakem in its communicate.c). The line says nothing about our scripts.
FAKEROOT_INTERRUPTED = "libfakeroot internal error: payload not recognized!\n"

# The whole environment of a dpkg call, apart from HOME, TMPDIR and QA_FAIL_AT. fakeroot needs only PATH (getopt,
# sed, cut; it sets FAKEROOTKEY, LD_LIBRARY_PATH and LD_PRELOAD itself), dpkg needs ldconfig and start-stop-daemon
# in PATH.
PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
LOCALE = "C.UTF-8"
# What FakeRoot makes itself: dpkg's database and log, and TMPDIR. Anything else left after a purge is a leftover.
ADMINDIR = "var/lib/dpkg"
SKELETON = frozenset(("var", "var/lib", ADMINDIR, "var/log", "var/log/dpkg.log", "tmp"))
# The values of fail_at. The first three act in the preinst or the unpack of a .deb.
FAIL_AT_A_DEB = ("preinst", "kill", "unpack")
FAIL_AT = (*FAIL_AT_A_DEB, "postinst")
# How caramos-ota and unattended-upgrades call dpkg: a person's own conffile stays, and nobody is asked.
UNATTENDED = ("--force-confdef", "--force-confold")
# The exit status of a dpkg call that kill_at or fail_at="kill" ended: fakeroot's, for a child ended by SIGKILL.
KILLED = 128 + 9
# A call that takes longer hangs: in seconds, far above the slowest honest one (a traced install of an edition's four
# packages, about a second on GitHub's runners). On a disk that other jobs keep busy every synced file can wait for
# seconds, and a whole call far longer: run the tests with TMPDIR in memory, or raise the limit with this variable.
CALL_LIMIT = int(os.environ.get("CARAMOS_CALL_LIMIT", "300"))
# How long the processes of a call that has ended may take to end too (faked, after its command): in seconds. What
# runs longer was left running by a script, with all its descriptors closed, so WAIT_FOR_ALL did not wait for it.
LEFT_GRACE = 5
# Runs its arguments and ends with their exit status, but not before every process they started has closed descriptor 8,
# which each of them inherits: the shell reads the other end until then.
WAIT_FOR_ALL = 'exec 3>&1; status=$("$@" 8>&1 >&3 3>&-; echo $?); exit "$status"'
# The same for a program that is a shell script (apt_root.py, and whole.py of caramos-convert): it goes on as a command
# under fakeroot and ends with its exit status, but not before every process it started has closed its standard error.
# Standard error, and not descriptor 8: apt closes every descriptor above 2 in the dpkg it starts, dpkg the logger's
# output. bash for its pipefail: the exit status is the command's, not cat's.
UNDER_FAKEROOT = """exec fakeroot -- bash -c 'set -o pipefail; { "$@" 2>&1 >&3 3>&- | cat >&2 3>&-; } 3>&1' bash"""
# The package that owns the file of a conflict (fail_at="unpack").
BLOCKER = "caramos-qa-blocker"
# The package that stands in for missing dependencies, in dpkg's database only.
PROVIDER = "caramos-qa-provider"
# One relation of a Depends field: the first alternative, its operator and version.
RELATION_RE = re.compile(
    r"\s*(?P<name>[a-z0-9][a-z0-9.+-]*)(?::\w+)?\s*(?:\((?P<operator>[<=>]+)\s*(?P<version>[^)\s]+)\s*\))?"
)
# /etc/linuxmint/info of Linux Mint 22.3 (mint-info-cinnamon, mint-info-xfce), but for the edition.
MINT_INFO = """\
RELEASE=22.3
CODENAME=zena
EDITION="{edition}"
DESCRIPTION="Linux Mint 22.3 Zena"
DESKTOP=Gnome
TOOLKIT=GTK
NEW_FEATURES_URL=https://www.linuxmint.com/rel_zena_whatsnew.php
RELEASE_NOTES_URL=https://www.linuxmint.com/rel_zena.php
USER_GUIDE_URL=https://www.linuxmint.com/documentation.php
GRUB_TITLE=Linux Mint 22.3 {edition}
"""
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
# The program behind that hook, and what its mkdir and touch say on dpkg's stderr when they may not write in /run, as on
# GitHub's runners, where the tests are not root. In a UTF-8 locale mkdir's quotes are typographic ones.
NEEDRESTART_PROGRAM = "/usr/lib/needrestart/dpkg-status"
NEEDRESTART_LINE_RE = re.compile(
    r"^(?:mkdir: cannot create directory ['‘]/run/needrestart['’]"
    r"|touch: cannot touch ['‘]/run/needrestart/(?:unpacked|errored)['’])"
    r": (?:Permission denied|No such file or directory)\n",
    re.MULTILINE,
)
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


def without_mkdir_above(trace: str, root: Path) -> str:
    """The trace without each mkdir of a folder that `root` lies in: that folder exists, so the call makes nothing.
    systemd-tmpfiles --root tries every folder from / on down to the one it needs. It names them in full; a relative
    name stays relative here and matches none, because this does not know the working directory of its process."""
    above = {str(path) for path in root.parents}

    def makes_nothing(line: str) -> bool:
        entry = parse_line(line)
        if entry is None or entry[1] not in ("mkdir", "mkdirat") or entry[3]:
            return False
        return above.issuperset(call_paths(entry[2], ""))

    return "".join(line for line in trace.splitlines(keepends=True) if not makes_nothing(line))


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


def memory_folder() -> str | None:
    """/dev/shm when packages can be installed below it, else None, the usual place: dpkg syncs every file it writes. In
    a container it is noexec unless `docker run` was told otherwise, and dpkg can run no package's script there."""
    if not os.access("/dev/shm", os.W_OK) or os.statvfs("/dev/shm").f_flag & os.ST_NOEXEC:
        return None
    return "/dev/shm"


def few_file_descriptors() -> None:
    """Lower the soft open-file limit of the dpkg process: faked closes every descriptor up to it when it starts, and
    with the limit of a desktop session (1048576) that takes seconds, about 40 of them under strace."""
    hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(1024, hard), hard))


# --- the fake root ---------------------------------------------------------------------------------------------


def pool_workers(limit: int | None = None) -> int:
    """How many processes a test's own pool may start: the cores, at most `limit`, and at most $CARAMOS_TEST_WORKERS,
    which tools/run_tests.py sets so that files running side by side share the cores between them."""
    workers = len(os.sched_getaffinity(0))
    if limit is not None:
        workers = min(workers, limit)
    given = os.environ.get("CARAMOS_TEST_WORKERS", "")
    return max(1, min(workers, int(given))) if given.isdigit() else workers


def ipc_keys() -> set[int]:
    """The keys of all message queues, shared memory and semaphores of this machine."""
    keys = set()
    for kind in ("msg", "shm", "sem"):
        lines = Path("/proc/sysvipc", kind).read_text(encoding="ascii").splitlines()[1:]
        keys |= {int(line.split()[0]) & 0xFFFFFFFF for line in lines}
    return keys


def fakeroot_ipc_keys(key: int) -> tuple[int, int, int]:
    """The keys of what a fakeroot with FAKEROOTKEY=key uses: two message queues and a semaphore (libfakeroot 1.33)."""
    return key, key + 1, key + 2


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


def deb_scripts(deb: str) -> tuple[str, str]:
    """The package name of a .deb, and the text of its maintainer scripts, one after the other."""
    with tempfile.TemporaryDirectory(prefix="caramos-desktop-control-") as tmp:
        subprocess.run(["dpkg-deb", "-e", deb, tmp], capture_output=True, check=True)
        control = Path(tmp)
        package = re.search(r"^Package: (.*)$", (control / "control").read_text(encoding="utf-8"), re.MULTILINE)[1]
        files = [control / name for name in SCRIPTS if (control / name).exists()]
        return package, "".join(path.read_text(encoding="utf-8", errors="replace") for path in files)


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

    A "target path" is a path on the installed system, such as /etc/issue: `write`, `read` and `diversions` use them.
    """

    UNATTENDED = UNATTENDED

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
        # The session of the dpkg call that runs now: the pid of its first process.
        self._session = 0
        self.writes: list[str] = []
        # dpkg reads ~/.dpkg.cfg, so the person's own file stays out; outside base, so writes there count.
        self.home = Path(tempfile.mkdtemp(prefix=f"{self.base.name}-home-", dir=self.base.parent))
        self._remove_home = weakref.finalize(self, shutil.rmtree, self.home, ignore_errors=True)
        for folder in ("info", "updates", "triggers", "alternatives"):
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
            "sh",
            "-c",
            WAIT_FOR_ALL,
            "dpkg",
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

    def env(self, fail_at: str | None = None, kill_at: int | None = None) -> dict[str, str]:
        """The whole environment dpkg runs with; QA_FAIL_AT and QA_KILL_AT make a maintainer script fail or die on
        purpose (qa.md 3.2)."""
        # Built from nothing, so FAKEROOTDONTTRYCHOWN in particular stays unset: fakeroot then tries the real chown
        # first, which is what makes a chown outside the root visible to strace.
        env = {"PATH": PATH, "LANG": LOCALE, "LC_ALL": LOCALE}
        env |= {"TMPDIR": str(self.base / "tmp"), "HOME": str(self.home)}
        if fail_at is not None:
            env["QA_FAIL_AT"] = fail_at
        if kill_at is not None:
            env["QA_KILL_AT"] = str(kill_at)
        return env

    def dpkg(
        self, *args: str, fail_at: str | None = None, kill_at: int | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run dpkg. With a package of fakepkg.failpoints:

        fail_at="preinst" or "postinst": that script fails; "unpack": another package owns one of its files, so dpkg
        stops in the middle of the unpack and calls postrm abort-install or abort-upgrade; "kill": the preinst ends by
        killing dpkg. kill_at=n: dpkg and the script die before the n-th command that changes a file (fakepkg.COUNTED,
        deb-systemd-helper, and dpkg-divert --add and --remove), counted over all scripts of the call; with an n above
        their number the call ends by itself. The exit status of a killed call is KILLED.

        A point that no script of the call has is a ValueError (_check_points): the call would end by itself, and the
        test that waits for a failure or sweeps over kill_at would be green without having tested anything.
        """
        self._check_points(args, fail_at, kill_at)
        run = self._traced if self.traced else self._untraced
        self._provide_dependencies([arg for arg in args if arg.endswith(".deb")])
        if fail_at == "unpack":
            return self._with_blocker(args, run)
        # In TMPDIR, inside the root: outside it the counter itself would be a write that the strace check reports.
        count = self.base / "tmp" / COUNT_FILE
        count.unlink(missing_ok=True)
        try:
            return run(args, self.env(fail_at, kill_at))
        finally:
            count.unlink(missing_ok=True)

    def install(self, *debs: Path | str) -> subprocess.CompletedProcess[str]:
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

    def cut_before_the_record(self, deb: Path, *paths: str) -> None:
        """Unpack the package and give its configuration files at `paths` their names, as dpkg does before it notes
        their checksums: a power cut in between leaves this. dpkg's next run finds no .dpkg-new and takes the file for
        done, so `without_record` names it until the package is installed once more."""
        self._checked("--unpack", str(deb))
        for path in paths:
            file = self._on_disk(path)
            file.with_name(f"{file.name}.dpkg-new").rename(file)

    def without_record(self) -> list[str]:
        """The configuration files of all packages for which dpkg has no checksum."""
        status = (self.admindir / "status").read_text(encoding="utf-8")
        return re.findall(r"^ (/.*) newconffile$", status, re.MULTILINE)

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

    def write(self, path: str, content: str | bytes, mode: int = 0o644) -> None:
        """Write a file at a target path, as a person or an old migration would: through a link at that path."""
        target = self._on_disk(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8", "surrogateescape"))
        target.chmod(mode)

    def read(self, path: str) -> str:
        """The content of the file at a target path, links followed inside the root. Two files with equal texts have
        equal bytes: nothing is replaced, neither line ends nor bytes that are no UTF-8."""
        return self._on_disk(path).read_bytes().decode("utf-8", "surrogateescape")

    def diversions(self) -> dict[str, tuple[str, str]]:
        """Every diversion dpkg knows: target path -> (new path, package, or LOCAL for one without a package)."""
        path = self.admindir / "diversions"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return {
            target: (renamed, "LOCAL" if package == ":" else package)
            for target, renamed, package in zip(lines[::3], lines[1::3], lines[2::3], strict=True)
        }

    def mint(self, edition: str = "Cinnamon") -> None:
        """Make the root a Linux Mint 22.3 of that edition, for the edition guard of the packages."""
        self.write("/etc/linuxmint/info", MINT_INFO.format(edition=edition))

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

    def _on_disk(self, path: str) -> Path:
        """Where a target path is on disk, every symlink followed as in a chroot: an absolute target starts at the
        fake root, and no .. leads out of it, so a test never reads or writes a file of the host."""
        if not path.startswith("/"):
            raise ValueError(f"write a target path, such as /etc/passwd, not {path!r}")
        waiting = path.split("/")[::-1]
        found: list[str] = []
        links = 0
        while waiting:
            name = waiting.pop()
            if name == "..":
                del found[-1:]
            if name in ("", ".", ".."):
                continue
            entry = self.base.joinpath(*found, name)
            if not entry.is_symlink():
                found.append(name)
                continue
            links += 1
            if links > 40:
                raise OSError(f"too many symlinks at {path} in {self.base}")
            target = os.readlink(entry)
            if target.startswith("/"):
                found = []
            waiting += target.split("/")[::-1]
        return self.base.joinpath(*found)

    def _provide_dependencies(self, debs: list[str]) -> None:
        """Let PROVIDER provide each dependency of the .deb files that neither the root nor the command has."""
        given, relations = set(), []
        for deb in debs:
            command = ["dpkg-deb", "-W", "--showformat=${Package}\n${Depends}, ${Pre-Depends}", deb]
            result = subprocess.run(command, capture_output=True, text=True, check=False)
            if result.returncode != 0:
                return  # dpkg itself says what is wrong with the file
            name, _, depends = result.stdout.partition("\n")
            given.add(name)
            relations += depends.split(",")
        path = self.admindir / "status"
        stanzas = [stanza for stanza in path.read_text(encoding="utf-8").split("\n\n") if stanza.strip()]
        provider = next((stanza for stanza in stanzas if stanza.startswith(f"Package: {PROVIDER}\n")), "")
        provides = re.findall(r"^Provides: (.*)$", provider, re.MULTILINE)
        provided = provides[0].split(", ") if provides else []
        installed = {
            stanza.split("\n", 1)[0].removeprefix("Package: ")
            for stanza in stanzas
            if re.search(r"^Status: \S+ \S+ (?!config-files|not-installed)", stanza, re.MULTILINE)
        }
        missing = []
        for match in map(RELATION_RE.match, relations):
            if match is None or match["name"] in given | installed:
                continue
            # A version that also satisfies << and >>.
            version = {"<<": "0", ">>": f"{match['version']}+qa"}.get(match["operator"], match["version"])
            entry = f"{match['name']} (= {version})" if version else match["name"]
            if entry not in provided + missing:
                missing.append(entry)
        if not missing:
            return
        stanza = (
            f"Package: {PROVIDER}\nStatus: install ok installed\nMaintainer: test <test@example.org>\n"
            f"Architecture: all\nVersion: 1\nProvides: {', '.join(provided + missing)}\nDescription: fake\n"
        )
        others = [other.strip("\n") + "\n" for other in stanzas if other is not provider]
        path.write_text("\n".join([*others, stanza]) + "\n", encoding="utf-8")
        (self.admindir / "info" / f"{PROVIDER}.list").write_text("/.\n", encoding="utf-8")

    def _check_points(self, args: tuple[str, ...], fail_at: str | None, kill_at: int | None) -> None:
        """Refuse a failure point that cannot act. The scripts of a call are those of its .deb files, and for a kill
        also the installed ones (a trigger, the old version's prerm and postrm on an upgrade). One of them must have
        failure points, and so must every package of ours, one that tools/maintscripts.py composed: those the call
        names, or every installed one when it names none. Without them it is one that nobody passed through
        fakepkg.failpoints. Another package may go without: the owner of a patched file, whose update fires the
        trigger of ours.

        What this cannot see: scripts with failure points in which no counted command runs. A sweep has to assert that
        it killed something."""
        if fail_at is None and kill_at is None:
            return
        if fail_at is not None and fail_at not in FAIL_AT:
            raise ValueError(f"{fail_at!r} is no value of fail_at: write one of {', '.join(FAIL_AT)}")
        if kill_at is not None and kill_at < 1:
            raise ValueError(f"kill_at counts from 1, not {kill_at}")
        if fail_at == "unpack" and kill_at is not None:
            raise ValueError('fail_at="unpack" or kill_at, not both')
        call = f"dpkg {' '.join(args)}"
        given = dict(deb_scripts(arg) for arg in args if arg.endswith(".deb"))
        if fail_at in FAIL_AT_A_DEB and not given:
            raise ValueError(f'fail_at="{fail_at}" needs a .deb to unpack: {call}')
        installed: dict[str, str] = {}
        for path in sorted((self.admindir / "info").iterdir()):
            package, _, name = path.name.rpartition(".")
            if name in SCRIPTS:
                installed[package] = installed.get(package, "") + path.read_text(encoding="utf-8", errors="replace")
        # (package, what a message calls it, its scripts); on an upgrade both versions.
        scripts = [(name, name, text) for name, text in given.items()]
        if kill_at is not None or not given:
            scripts += [(name, f"the installed {name}", text) for name, text in installed.items()]
        ours = [script for script in scripts if COMPOSED in script[2]]
        named = [script for script in ours if script[0] in {*given, *args}]
        plain = [label for _, label, text in named or ours if FAILPOINT not in text]
        if plain:
            raise ValueError(
                f"no failure points in {', '.join(plain)}: pass its .deb through fakepkg.failpoints ({call})"
            )
        if not any(FAILPOINT in text for _, _, text in scripts):
            raise ValueError(
                "no script of this call has failure points: pass the .deb of the package under test through"
                f" fakepkg.failpoints ({call})"
            )

    def _with_blocker(
        self,
        args: tuple[str, ...],
        run: Callable[[tuple[str, ...], dict[str, str]], subprocess.CompletedProcess[str]],
    ) -> subprocess.CompletedProcess[str]:
        """Run dpkg while a fake package owns usr/share/caramos-qa/<package> of every .deb in the command."""
        names = [deb_scripts(arg)[0] for arg in args if arg.endswith(".deb")]
        with tempfile.TemporaryDirectory(prefix="caramos-desktop-blocker-") as folder:
            deb = make_deb(Path(folder), BLOCKER, {f"usr/share/caramos-qa/{name}": "blocker\n" for name in names})
            # An installed older version of the package can own the file already.
            self._bare("--force-overwrite", "--install", str(deb))
        try:
            return run(args, self.env("unpack"))
        finally:
            self._bare("--purge", BLOCKER)

    def _bare(self, *args: str) -> None:
        """A dpkg call of the harness itself: `trace` and `writes` stay those of the test's own call."""
        result = self._untraced(args, self.env())
        if result.returncode != 0:
            raise AssertionError(f"dpkg {' '.join(args)} failed ({result.returncode}):\n{result.stdout}{result.stderr}")

    def _untraced(self, args: tuple[str, ...], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        return self._run(self.argv(*args), env)

    def _run(self, command: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        process = subprocess.Popen(
            command,
            cwd=self.base,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            preexec_fn=few_file_descriptors,
            start_new_session=True,
        )
        self._session = process.pid
        try:
            stdout, stderr = process.communicate(timeout=CALL_LIMIT)
        except BaseException as error:  # also Ctrl+C, which does not reach the new session
            stuck = "\n".join(self.processes())
            self._end_processes()
            try:
                output = "".join(process.communicate(timeout=10))
            except subprocess.TimeoutExpired:
                output = "(no output: a process that left the session and dropped its environment still holds it)"
            if not isinstance(error, subprocess.TimeoutExpired):
                raise
            raise AssertionError(
                f"{' '.join(command)}\ndid not end within {CALL_LIMIT} s. Its processes, now ended:\n{stuck}\n"
                + output
            ) from None
        else:
            # While the session is known: a process that is just starting its program has no environment to be found by.
            left = self._left_running()
            if left:
                self._end_processes()
                raise AssertionError(
                    f"{' '.join(command)}\nended, but left these processes running, now ended:\n" + "\n".join(left)
                )
        finally:
            self._session = 0
        if any(NEEDRESTART_PROGRAM in hook for hook in dpkg_hook_commands(self.home)):
            stderr = NEEDRESTART_LINE_RE.sub("", stderr)
        stderr = stderr.replace(FAKEROOT_INTERRUPTED, "")
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)

    def _environments(self) -> dict[int, dict[str, str]]:
        """pid -> environment of every process of this root's calls: those with its TMPDIR (faked starts a session of
        its own), and those in the session of the call that runs now, whatever their environment."""
        found = {}
        for folder in Path("/proc").glob("[0-9]*"):
            try:
                variables = os.fsdecode((folder / "environ").read_bytes()).split("\0")
                state, session = _stat_fields(int(folder.name), "state", "session")
            except OSError:  # it has ended, or belongs to somebody else
                continue
            if state == "Z":
                continue
            environment = dict(variable.split("=", 1) for variable in variables if "=" in variable)
            if environment.get("TMPDIR") == self.env()["TMPDIR"] or int(session) == self._session:
                found[int(folder.name)] = environment
        return found

    def processes(self) -> list[str]:
        """What still runs of this root's calls, one line each, children below their parents: pid, state, the kernel
        function it waits in, command line."""
        rows: dict[int, tuple[int, str]] = {}
        for pid in self._environments():
            folder = Path("/proc", str(pid))
            try:
                command = os.fsdecode((folder / "cmdline").read_bytes()).replace("\0", " ").strip()
                state, parent = _stat_fields(pid, "state", "ppid")
                rows[pid] = (int(parent), f"{pid} {state} {(folder / 'wchan').read_text() or '-'} {command}")
            except OSError:
                continue

        def below(parent: int, depth: int) -> list[str]:
            lines = []
            for pid in sorted(rows):
                if rows[pid][0] == parent:
                    lines += ["  " * depth + rows[pid][1], *below(pid, depth + 1)]
            return lines

        tops = sorted({parent for parent, _ in rows.values() if parent not in rows})
        return [line for parent in tops for line in below(parent, 1)]

    def _left_running(self) -> list[str]:
        """What still runs of this root's calls LEFT_GRACE seconds after the last one ended."""
        end = time.monotonic() + LEFT_GRACE
        while True:
            left = self.processes()
            if not left or time.monotonic() > end:
                return left
            time.sleep(0.05)

    def _end_processes(self) -> None:
        """End every process of this root's calls, faked last, and remove the queues and semaphores of their fakeroots.
        Only theirs, found by TMPDIR and FAKEROOTKEY: others on this machine belong to tests that still run."""
        keys = set()
        for attempt in range(50):
            running = self._environments()
            if not running:
                break
            keys |= {int(env["FAKEROOTKEY"]) for env in running.values() if env.get("FAKEROOTKEY", "").isdigit()}
            servers = [pid for pid in running if _command_name(pid).startswith("faked")]
            for pid in [pid for pid in running if pid not in servers] or servers:
                # faked removes its queues itself on SIGTERM.
                _kill(pid, signal.SIGTERM if pid in servers and attempt < 40 else signal.SIGKILL)
            time.sleep(0.1)
        for key in keys:
            queue, answers, semaphore = fakeroot_ipc_keys(key)
            for option, value in (("-Q", queue), ("-Q", answers), ("-S", semaphore)):
                # Fails when faked has removed it.
                subprocess.run(["ipcrm", option, str(value)], capture_output=True, check=False)

    def _traced(self, args: tuple[str, ...], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory(prefix="caramos-desktop-strace-") as logdir:
            log = Path(logdir) / "strace.log"
            # -s 4096: whole argv strings, so hook_processes can compare a hook's command. -y: the path behind each
            # descriptor, so written_paths can resolve the relative path of an *at call.
            command = ["strace", "-f", "-qq", "-y", "-s", "4096", "-o", str(log)]
            command += ["-e", f"trace={TRACED},{PROCESS_CALLS}"]
            result = self._run(command + self.argv(*args), env)
            self.trace = log.read_text(encoding="utf-8", errors="replace")
        hooks = hook_processes(self.trace, dpkg_hook_commands(self.home))
        self.writes = written_paths(without_mkdir_above(self.trace, self.base), hooks, cwd=str(self.base))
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


def _stat_fields(pid: int, *names: str) -> list[str]:
    """Fields of /proc/<pid>/stat after the command name, which can hold anything (proc_pid_stat(5))."""
    fields = Path("/proc", str(pid), "stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()
    return [fields[("state", "ppid", "pgrp", "session").index(name)] for name in names]


def _command_name(pid: int) -> str:
    try:
        return Path("/proc", str(pid), "comm").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _kill(pid: int, number: int) -> None:
    try:
        os.kill(pid, number)
    except ProcessLookupError:
        pass


def _tree(top: Path) -> list[str]:
    """Every entry below top, relative to it; symlinks to directories are listed, not followed."""
    entries: list[str] = []
    for folder, directories, files in os.walk(top):
        relative = Path(folder).relative_to(top)
        entries += [(relative / name).as_posix() for name in directories + files]
    return entries
