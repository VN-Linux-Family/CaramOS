"""The update at a start lets go of a systemctl that waits for the start itself (caramos_ota_update.boot_guard).

Computers installed from the 1.0.10 and 1.0.11 ISOs stayed at "0 of 68 steps done" for 55 minutes at each start
(2026-12-03): migration v1_0_12 ran `systemctl enable --now fcitx5-lotus-server@USER`, a unit ordered
After=multi-user.target in Lotus before September 2026, while multi-user.target waited for the update.
"""

from __future__ import annotations

import importlib.util
import signal
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota_update import boot_guard
from caramos_ota_update.boot_guard import BootGuard, parse_jobs, waiting_units, waits_for
from caramos_ota_update.runner import DEADLINE_ENV, MigrationRunner

ROOT = Path(__file__).parents[1]
MIGRATIONS = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations"
OWN = "caramos-ota-boot-update.service"

# `systemctl list-jobs --after --full --no-legend --plain` on a VM stuck at "xong 0/68 bước" (CaramOS 1.5.2 made to
# look like 1.0.11, with the Lotus unit of before September 2026), systemd 255. Under each job: the jobs ordered after
# it, which wait for it.
STUCK_JOBS = """\
175 fcitx5-lotus-server@caram.service                                       start waiting
166 plymouth-quit-wait.service                                              start waiting
└─  \twaiting for job 2 (multi-user.target/start)                            -     -
└─  \twaiting for job 66 (setvtrgb.service/start)                            -     -
└─  \twaiting for job 137 (getty@tty1.service/start)                         -     -
1   graphical.target                                                        start waiting
└─  \twaiting for job 131 (systemd-update-utmp-runlevel.service/start)       -     -
162 systemd-user-sessions.service                                           start waiting
└─  \twaiting for job 2 (multi-user.target/start)                            -     -
└─  \twaiting for job 183 (lightdm.service/start)                            -     -
2   multi-user.target                                                       start waiting
└─  \twaiting for job 1 (graphical.target/start)                             -     -
└─  \twaiting for job 175 (fcitx5-lotus-server@caram.service/start)          -     -
└─  \twaiting for job 178 (casper-md5check.service/start)                    -     -
163 caramos-ota-boot-update.service                                         start running
└─  \twaiting for job 2 (multi-user.target/start)                            -     -
└─  \twaiting for job 162 (systemd-user-sessions.service/start)              -     -
└─  \twaiting for job 183 (lightdm.service/start)                            -     -
183 lightdm.service                                                         start waiting
└─  \twaiting for job 1 (graphical.target/start)                             -     -
178 casper-md5check.service                                                 start waiting
42  apt-daily.service                                                       start waiting
"""

LOTUS_ENABLE = ["systemctl", "enable", "--now", "fcitx5-lotus-server@caram.service"]


class CommandLineTests(unittest.TestCase):
    def test_which_systemctl_calls_wait_for_a_job(self) -> None:
        self.assertEqual(["fcitx5-lotus-server@caram.service"], waiting_units(LOTUS_ENABLE))
        self.assertEqual(["veyon.service"], waiting_units(["/bin/systemctl", "restart", "veyon"]))
        self.assertEqual(["a.service", "b.timer"], waiting_units(["systemctl", "start", "a", "b.timer"]))
        self.assertEqual(["graphical.target"], waiting_units(["systemctl", "isolate", "graphical.target"]))
        for argv in (["systemctl", "enable", "--now", "--no-block", "x.service"],
                     ["systemctl", "enable", "x.service"],
                     ["systemctl", "--user", "start", "x.timer"],
                     ["systemctl", "daemon-reload"],
                     ["systemctl", "show", "-p", "ActiveState", "x.service"],
                     ["systemctl", "is-active", "x.service"],
                     ["/bin/sh", "/usr/local/sbin/caramos-fcitx5-lotus-system-enable"],
                     []):
            self.assertEqual([], waiting_units(argv), argv)


class JobGraphTests(unittest.TestCase):
    def test_the_lotus_server_waits_for_the_update_through_multi_user_target(self) -> None:
        units, waits = parse_jobs(STUCK_JOBS)
        self.assertEqual("fcitx5-lotus-server@caram.service", units["175"])
        self.assertEqual(["2"], waits["175"])
        self.assertIn("163", waits["2"])
        self.assertTrue(waits_for("fcitx5-lotus-server@caram.service", OWN, units, waits))
        self.assertTrue(waits_for("lightdm.service", OWN, units, waits))

    def test_jobs_that_do_not_wait_for_the_update(self) -> None:
        units, waits = parse_jobs(STUCK_JOBS)
        self.assertFalse(waits_for("apt-daily.service", OWN, units, waits))
        self.assertFalse(waits_for("plymouth-quit-wait.service", OWN, units, waits))
        self.assertFalse(waits_for(OWN, OWN, units, waits))
        self.assertFalse(waits_for("no-job.service", OWN, units, waits))
        self.assertEqual(({}, {}), parse_jobs(""))
        self.assertEqual(({}, {}), parse_jobs("No jobs running.\n"))


class GuardTests(unittest.TestCase):
    def guard(self, processes: dict[int, tuple[list[str], float]], jobs: str = STUCK_JOBS):
        log, kill = mock.Mock(), mock.Mock()
        listed = mock.Mock(return_value=jobs)
        guard = BootGuard(log, pids=lambda: list(processes), argv=lambda pid: processes[pid][0],
                          age=lambda pid: processes[pid][1], jobs=listed, kill=kill)
        return guard, log, kill, listed

    def test_a_systemctl_that_waits_for_the_update_is_stopped_once(self) -> None:
        guard, log, kill, _ = self.guard({1523: (["/bin/sh", "/usr/local/sbin/x"], 90.0), 1524: (LOTUS_ENABLE, 25.0)})
        self.assertEqual([1524], guard.check())
        kill.assert_called_once_with(1524, signal.SIGTERM)
        self.assertIn("fcitx5-lotus-server@caram.service", log.call_args.args[0])
        self.assertEqual([], guard.check())
        kill.assert_called_once()

    def test_a_systemctl_gets_its_time_first(self) -> None:
        guard, _, kill, listed = self.guard({1524: (LOTUS_ENABLE, 3.0)})
        self.assertEqual([], guard.check())
        kill.assert_not_called()
        listed.assert_not_called()   # nothing to ask systemd while no systemctl waited long

    def test_a_systemctl_waiting_for_something_else_is_left_alone(self) -> None:
        guard, _, kill, _ = self.guard({7: (["systemctl", "start", "apt-daily.service"], 600.0),
                                        8: (["systemctl", "restart", "veyon.service"], 600.0)})
        self.assertEqual([], guard.check())
        kill.assert_not_called()

    def test_a_systemctl_gone_meanwhile_is_no_error(self) -> None:
        guard, log, kill, _ = self.guard({1524: (LOTUS_ENABLE, 25.0)})
        kill.side_effect = ProcessLookupError
        self.assertEqual([], guard.check())
        log.assert_not_called()

    def test_watch_checks_in_a_thread_until_stopped(self) -> None:
        guard, _, kill, _ = self.guard({1524: (LOTUS_ENABLE, 25.0)})
        guard.watch(interval=0.01)
        for _ in range(6000):
            if kill.called:
                break
            time.sleep(0.01)
        guard.stop()
        kill.assert_called_once_with(1524, signal.SIGTERM)

    def test_the_processes_of_its_own_cgroup(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "proc" / "self").mkdir(parents=True)
            (root / "proc" / "self" / "cgroup").write_text(f"0::/system.slice/{OWN}\n", encoding="utf-8")
            unit = root / "cgroup" / "system.slice" / OWN
            (unit / "sub").mkdir(parents=True)
            (unit / "cgroup.procs").write_text("817\n877\n", encoding="utf-8")
            (unit / "sub" / "cgroup.procs").write_text("1524\n", encoding="utf-8")
            found = boot_guard.own_cgroup(root / "proc", root / "cgroup")
            self.assertEqual(unit, found)
            self.assertEqual([817, 877, 1524], boot_guard.cgroup_pids(found))
            self.assertEqual([], boot_guard.cgroup_pids(root / "missing"))

    def test_process_age_and_command_line(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            proc = Path(directory)
            (proc / "1524").mkdir()
            ticks = boot_guard.os.sysconf("SC_CLK_TCK")
            fields = ["S"] + ["0"] * 18 + [str(100 * ticks)]   # field 22, start time: 100 s after boot
            (proc / "1524" / "stat").write_text(f"1524 (systemctl) {' '.join(fields)} 0 0\n", encoding="utf-8")
            (proc / "uptime").write_text("130.50 100.00\n", encoding="utf-8")
            (proc / "1524" / "cmdline").write_bytes(b"\0".join(item.encode() for item in LOTUS_ENABLE) + b"\0")
            self.assertAlmostEqual(30.5, boot_guard.process_age(1524, proc), places=2)
            self.assertEqual(LOTUS_ENABLE, boot_guard.command_line(1524, proc))
            self.assertIsNone(boot_guard.process_age(99, proc))
            self.assertEqual([], boot_guard.command_line(99, proc))

    def test_systemd_asked_for_the_wait_graph(self) -> None:
        run = mock.Mock(return_value=mock.Mock(stdout=STUCK_JOBS))
        self.assertEqual(STUCK_JOBS, boot_guard.list_jobs(run))
        self.assertEqual(["systemctl", "list-jobs", "--after", "--full", "--no-legend", "--plain", "--no-pager"],
                         run.call_args.args[0])
        self.assertEqual("", boot_guard.list_jobs(mock.Mock(side_effect=OSError)))


class RunnerGuardTests(unittest.TestCase):
    def run_plan(self, environ: dict[str, str]):
        context = mock.MagicMock()
        context.dry_run = False
        runner = MigrationRunner(context=context)
        descriptor = mock.Mock(migration_id="v1_0_12", description="Lotus", desktops=(), legacy=True,
                               release="1.0.12")
        plan = mock.Mock(migrations=[descriptor], target_version="1.5.2.11")
        guard = mock.Mock()
        with mock.patch.dict("os.environ", environ, clear=False), \
                mock.patch("caramos_ota_update.runner.bootstrap_ledger", return_value={}), \
                mock.patch("caramos_ota_update.runner.resolve_plan", return_value=plan), \
                mock.patch.object(runner, "discover", return_value=[descriptor]), \
                mock.patch("caramos_ota_update.runner.start_transaction", return_value="t"), \
                mock.patch("caramos_ota_update.runner.mark_transaction_success"), \
                mock.patch("caramos_ota_update.runner.mark_migration_running"), \
                mock.patch("caramos_ota_update.runner.mark_migration_complete"), \
                mock.patch("caramos_ota_update.runner.mark_applied"), \
                mock.patch.object(runner, "_run_one"), \
                mock.patch("caramos_ota_update.boot_guard.BootGuard", return_value=guard) as made:
            runner.run(current_version="1.0.11", target_version="1.5.2.11")
        return made, guard

    def test_the_update_at_a_start_runs_its_migrations_under_the_guard(self) -> None:
        made, guard = self.run_plan({DEADLINE_ENV: "9999999999"})
        made.assert_called_once()
        guard.watch.assert_called_once()
        guard.stop.assert_called_once()

    def test_other_updates_run_without_it(self) -> None:
        made, _ = self.run_plan({DEADLINE_ENV: ""})
        made.assert_not_called()


class MigrationHelperTests(unittest.TestCase):
    """The Lotus helpers that migrations run as root, at a start too, never wait for the server's start job."""

    def test_system_helpers_start_lotus_without_waiting(self) -> None:
        checked = 0
        for path in sorted(MIGRATIONS.glob("*/*.py")):
            names = ("SYSTEM_ENABLE_HELPER_SCRIPT", "LOTUS_SYSTEM_HELPER_SCRIPT")
            if not any(name in path.read_text(encoding="utf-8") for name in names):
                continue
            spec = importlib.util.spec_from_file_location(f"helper_check_{path.parent.name}", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            script = "\n".join(getattr(module, name, "") for name in names)
            for line in script.splitlines():
                command = line.split("#", 1)[0]
                if "systemctl" in command and (" --now" in command or " start " in command):
                    self.assertIn("--no-block", command, f"{path.parent.name}: {line.strip()}")
                    checked += 1
        self.assertGreaterEqual(checked, 4)


if __name__ == "__main__":
    unittest.main()
