"""The update at a start: a systemctl that waits for the start itself is let go.

caramos-ota-boot-update.service (caramos_ota.auto_update.boot_run) runs before systemd-user-sessions.service and the
display manager, and multi-user.target waits for it. A `systemctl start` (restart, enable --now, ...) made meanwhile,
by a migration or by a package's maintainer script, of a unit ordered after any of those waits for a job that waits
for this update: the update waits for systemctl, and nobody can log in until the unit's TimeoutStartSec. Migration
v1_0_12 did that on computers installed from the 1.0.10 and 1.0.11 ISOs, whose Lotus server unit (before September
2026) was ordered After=multi-user.target: "0 of 68 steps done" for 55 minutes at each start.

The guard looks at the processes of this unit every few seconds. A systemctl that has waited WAIT_SECONDS for a job
that systemd says waits, directly or through other jobs, for this unit's own start is stopped. Its job stays queued
and runs as soon as the start goes on; the caller sees systemctl fail, as it would for a unit that fails to start.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

UNIT = "caramos-ota-boot-update.service"
WAIT_SECONDS = 20
INTERVAL_SECONDS = 5

# systemctl verbs that wait for jobs unless --no-block; the unit-file verbs only with --now.
JOB_VERBS = {"start", "stop", "restart", "try-restart", "reload", "reload-or-restart", "try-reload-or-restart",
             "condrestart", "force-reload", "isolate"}
NOW_VERBS = {"enable", "disable", "reenable", "mask"}
UNIT_SUFFIXES = (".service", ".socket", ".target", ".timer", ".path", ".mount", ".automount", ".swap", ".slice",
                 ".scope", ".device")


def unit_name(argument: str) -> str:
    """systemctl's own completion of a unit argument: no known suffix means a service."""

    return argument if argument.endswith(UNIT_SUFFIXES) else f"{argument}.service"


def waiting_units(argv: list[str]) -> list[str]:
    """The units a systemctl command line waits for; [] when it does not wait (--no-block, --user, other verbs)."""

    if not argv or os.path.basename(argv[0]) != "systemctl":
        return []
    options = [item for item in argv[1:] if item.startswith("-")]
    if "--no-block" in options or "--user" in options or "--global" in options:
        return []
    words = [item for item in argv[1:] if not item.startswith("-")]
    if not words:
        return []
    verb, units = words[0], words[1:]
    if verb in NOW_VERBS and "--now" not in options:
        return []
    if verb not in JOB_VERBS | NOW_VERBS:
        return []
    return [unit_name(item) for item in units]


def parse_jobs(text: str) -> tuple[dict[str, str], dict[str, list[str]]]:
    """`systemctl list-jobs --after --full --no-legend --plain`: ({job id: unit}, {job id: ids of the jobs it waits
    for}).

    A job's line is "ID UNIT TYPE STATE". The lines under it, "└─ waiting for job ID (UNIT/TYPE)", name the jobs
    ordered after it: those wait for it (systemd 255 prints multi-user.target's job under
    caramos-ota-boot-update.service's, and nothing under a job that only waits)."""

    units: dict[str, str] = {}
    waits: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        words = line.split()
        if not words:
            continue
        if words[0].isdigit() and len(words) >= 4:
            current = words[0]
            units[current] = words[1]
            continue
        if current is not None and "waiting" in words and "job" in words:
            index = words.index("job")
            if index + 1 < len(words) and words[index + 1].isdigit():
                waits.setdefault(words[index + 1], []).append(current)
    return units, waits


def waits_for(unit: str, own_unit: str, units: dict[str, str], waits: dict[str, list[str]]) -> bool:
    """A job of `unit` waits, directly or through other jobs, for a job of `own_unit`."""

    seen: set[str] = set()
    todo = [job for job, name in units.items() if name == unit]
    while todo:
        job = todo.pop()
        if job in seen:
            continue
        seen.add(job)
        for other in waits.get(job, []):
            if units.get(other) == own_unit:
                return True
            todo.append(other)
    return False


def list_jobs(run=subprocess.run) -> str:
    try:
        result = run(["systemctl", "list-jobs", "--after", "--full", "--no-legend", "--plain", "--no-pager"],
                     stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout or ""


def own_cgroup(proc: Path = Path("/proc"), sys_fs: Path = Path("/sys/fs/cgroup")) -> Path | None:
    """This process's cgroup directory (cgroup v2), or None."""

    try:
        text = (proc / "self" / "cgroup").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("0::"):
            return sys_fs / line[3:].lstrip("/")
    return None


def cgroup_pids(directory: Path) -> list[int]:
    pids: list[int] = []
    try:
        files = [directory / "cgroup.procs", *sorted(directory.rglob("*/cgroup.procs"))]
    except OSError:
        return pids
    for path in files:
        try:
            pids.extend(int(item) for item in path.read_text(encoding="utf-8").split())
        except (OSError, ValueError):
            continue
    return pids


def process_age(pid: int, proc: Path = Path("/proc")) -> float | None:
    """Seconds since the process started."""

    try:
        stat = (proc / str(pid) / "stat").read_text(encoding="utf-8")
        uptime = float((proc / "uptime").read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        return None
    try:
        started = int(stat.rsplit(")", 1)[1].split()[19])
    except (IndexError, ValueError):
        return None
    return uptime - started / os.sysconf("SC_CLK_TCK")


def command_line(pid: int, proc: Path = Path("/proc")) -> list[str]:
    try:
        raw = (proc / str(pid) / "cmdline").read_bytes()
    except OSError:
        return []
    return [item.decode("utf-8", "replace") for item in raw.split(b"\0") if item]


class BootGuard:
    """check() once, or watch() in a thread for as long as the update runs."""

    def __init__(self, log: Callable[[str], None], *, own_unit: str = UNIT, wait_seconds: float = WAIT_SECONDS,
                 pids: Callable[[], list[int]] | None = None, argv: Callable[[int], list[str]] = command_line,
                 age: Callable[[int], float | None] = process_age, jobs: Callable[[], str] = list_jobs,
                 kill: Callable[[int, int], None] = os.kill) -> None:
        self.log = log
        self.own_unit = own_unit
        self.wait_seconds = wait_seconds
        self.pids = pids or self._own_pids
        self.argv = argv
        self.age = age
        self.jobs = jobs
        self.kill = kill
        self.released: set[int] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _own_pids() -> list[int]:
        directory = own_cgroup()
        return cgroup_pids(directory) if directory is not None else []

    def check(self) -> list[int]:
        """Stop each systemctl of this unit that waits for this unit's own start; the pids stopped."""

        waiting: list[tuple[int, list[str], list[str]]] = []
        for pid in self.pids():
            if pid in self.released or pid == os.getpid():
                continue
            argv = self.argv(pid)
            units = waiting_units(argv)
            if not units:
                continue
            age = self.age(pid)
            if age is None or age < self.wait_seconds:
                continue
            waiting.append((pid, argv, units))
        if not waiting:
            return []
        units_by_job, waits = parse_jobs(self.jobs())
        stopped: list[int] = []
        for pid, argv, units in waiting:
            blocked = [unit for unit in units if waits_for(unit, self.own_unit, units_by_job, waits)]
            if not blocked:
                continue
            try:
                self.kill(pid, signal.SIGTERM)
            except OSError:
                continue
            self.released.add(pid)
            stopped.append(pid)
            self.log(f"`{' '.join(argv)}` waited for {', '.join(blocked)}, which waits for this start-up update "
                     f"({self.own_unit}); systemctl stopped, the job starts once the start goes on")
        return stopped

    def watch(self, interval: float = INTERVAL_SECONDS) -> None:
        """Check in a daemon thread until stop()."""

        def loop() -> None:
            while not self._stop.wait(interval):
                try:
                    self.check()
                except Exception as exc:   # noqa: BLE001 - the guard never stops the update
                    self.log(f"boot guard: {exc}")

        self._thread = threading.Thread(target=loop, name="caramos-ota-boot-guard", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
