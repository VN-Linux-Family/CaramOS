"""stages.upgrade() and arm.py: from a trial run that went well to a computer that upgrades at its next start, and back."""

from __future__ import annotations

import dataclasses
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cuts as convert_cuts
import wayback_standin
from caramos17 import PPA
from startup import LOGIN, Computer

from caramos_upgrade import arm, checks, cli, endings, finding, journal, only_one, rehearse, room, stages


class ArmTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-arm-")))
        self.computer = Computer(self.tmp / "one").whole()
        self.root = self.computer.root
        for target, name, value in ((arm, "wayback", wayback_standin), (wayback_standin, "root", self.root), (wayback_standin, "calls", []),
                                    (rehearse, "UNTRIED", ()), (room, "too_full", lambda *_: [])):
            self.enterContext(mock.patch.object(target, name, value))
        self.enterContext(mock.patch.dict("os.environ", self.computer.around()))
        # A rehearsal needs namespaces: test_rehearsal_whole.py has it.
        self.trials = 0

        def trial(*_: object, **__: object) -> rehearse.Result:
            self.trials += 1
            return rehearse.Result([], {"upgrade": 60})

        self.enterContext(mock.patch.object(rehearse, "run", trial))
        self.found = checks.examine
        self.enterContext(mock.patch.object(checks, "examine", self.examine))

    def examine(self, *args: object) -> finding.Found:
        found = self.found(*args)
        found.problems = [one for one in found.problems if one.code not in ("offline", "metered-unknown", "disk", "unmeasured")]
        return found

    def upgrade(self, **how: object) -> stages.Report:
        return stages.upgrade(self.computer.view(), "cinnamon", **how)

    def test_everything(self) -> None:
        said: list[str] = []
        report = self.upgrade(say=lambda stage, *_: said.append(stage), told={"replaced": ["x"]})
        self.assertEqual((report.stage, report.end, report.problems), (stages.ARM, [], []))
        self.assertEqual(list(dict.fromkeys(said)), ["look", "fetch", "rehearse", "arm", "snapshot"])
        self.assertTrue(arm.is_armed(self.root))
        made = journal.read(self.root)
        self.assertEqual((made.stage, made.edition, made.starts, made.told), ("arm", "cinnamon", 0, {"replaced": ["x"]}))
        self.assertEqual((self.root / journal.JOURNAL).stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.computer.until_login(), 2, self.computer.output())
        self.assertTrue(self.computer.is_new())
        self.assertEqual(self.computer.told()["replaced"], ["x"])

    def test_the_computers_own_updates_begin_meanwhile(self) -> None:
        """The look after the trial run finds packages that are half there. That is no fault: the program is still at work."""
        busy, looks, said = [], [], []

        def examine(*args: object) -> finding.Found:
            found = self.examine(*args)
            looks.append(1)
            if len(looks) == 2:
                found.add("dpkg-broken", "bzip2")
                busy.extend([True] * 3)
            return found

        def say(stage: str, *_: int) -> None:
            if stage != (said or [""])[-1]:
                said.append(stage)

        with mock.patch.object(checks, "examine", examine), mock.patch.object(stages, "PAUSE", 0), \
                mock.patch.object(stages.convert_checks, "busy", lambda _: bool(busy) and busy.pop()):
            report = self.upgrade(say=say)
        self.assertEqual((report.stage, report.end, report.problems), (stages.ARM, [], []))
        self.assertEqual(said, ["look", "fetch", "rehearse", "arm", "wait", "arm", "snapshot", "arm"])

    def test_another_program_that_never_ends(self) -> None:
        with mock.patch.object(stages, "WAIT_SECONDS", 0), mock.patch.object(stages.convert_checks, "busy", lambda _: True):
            self.refused("busy")
            with self.assertRaises(TimeoutError):
                stages.run(self.computer.view(), "cinnamon", until=stages.LOOK)

    def test_disarm(self) -> None:
        before = convert_cuts.tree(self.root, "var/cache/caramos-upgrade", "tmp")
        self.upgrade()
        self.assertTrue(arm.disarm(self.root))
        after = convert_cuts.tree(self.root, "var/cache/caramos-upgrade", "tmp")
        self.assertEqual({name for name in {*before, *after} if before.get(name) != after.get(name)},
                         {"var/lib/caramos", "var/lib/caramos-upgrade", "var/lib/caramos-ota", "var/lib/caramos-ota/lock"})
        self.assertFalse(arm.disarm(self.root))
        self.assertEqual(self.computer.boot(), LOGIN)
        # Nobody has to wait for another trial run.
        self.assertEqual((self.trials, self.upgrade().stage, self.trials), (1, stages.ARM, 1))

    def test_a_cut_at_every_step(self) -> None:
        """Before the last one the computer is 1.x with nothing left, after it the next start upgrades it."""
        self.computer.rehearsed()
        stages.keep_report(self.computer.view(), stages.Report(stage=stages.REHEARSE, edition="cinnamon"))
        for where in ("journal", "journal:2", "link"):
            with self.subTest(where=where):
                self.assertTrue(convert_cuts.killed(where, self.upgrade))
                self.assertFalse(arm.is_armed(self.root))
                self.assertEqual(self.computer.boot(), LOGIN)
                self.assertIsNone(journal.read(self.root))
        for where in ("link", "way-back", "journal-removed"):
            with self.subTest(disarm=where):
                self.assertEqual(self.upgrade().end, [])
                self.assertTrue(convert_cuts.killed(where, arm.disarm, self.root))
                if where == "link":
                    self.assertTrue(arm.disarm(self.root))
                self.assertEqual(self.computer.boot(), LOGIN)
                self.assertIsNone(journal.read(self.root))
                self.assertFalse((self.root / wayback_standin.FOLDER).exists())
        self.assertFalse(self.computer.is_new())

    def refused(self, code: str, **how: object) -> stages.Report:
        report = self.upgrade(**how)
        self.assertEqual(report.end[:1], [code])
        self.assertEqual((arm.is_armed(self.root), journal.read(self.root)), (False, None))
        self.assertFalse((self.root / wayback_standin.FOLDER).exists())
        return report

    def test_no_way_back(self) -> None:
        with mock.patch.object(wayback_standin, "kind", "none"):
            report = stages.run(self.computer.view(), "cinnamon")
            # Said before some gigabytes come.
            self.assertEqual((report.stage, report.problems), (stages.LOOK, [["no-way", "no-room 9000000000 4000000000", True]]))
        self.computer.rehearsed()
        stages.keep_report(self.computer.view(), stages.Report(stage=stages.REHEARSE, edition="cinnamon"))
        with mock.patch.object(wayback_standin, "kind", "none"):
            self.assertEqual(self.refused("no-way-back").end[1], "no-room")
        with mock.patch.object(wayback_standin, "fails", "rsync says no"):
            self.assertEqual(self.refused("snapshot-failed").end[1], "rsync says no")
        busy = wayback_standin.WayBackFailed("busy", "apt")
        with mock.patch.object(wayback_standin, "make", mock.Mock(side_effect=busy)):
            self.refused("busy")

    def test_the_site_closes_the_offer(self) -> None:
        """At 0 % nobody goes on, also not who has downloaded everything: the last question comes after the way back."""
        closed = self.root.parent / "closed"
        self.computer.rehearsed()
        stages.keep_report(self.computer.view(), stages.Report(stage=stages.REHEARSE, edition="cinnamon"))
        closed.touch()
        self.refused("closed")
        self.assertEqual(wayback_standin.calls, [])
        closed.unlink()
        make = wayback_standin.make

        def close(*args: object) -> None:
            make(*args)
            closed.touch()

        with mock.patch.object(wayback_standin, "make", close):
            self.refused("closed")
        with mock.patch.object(stages, "OFFER", ("no-such-program",)):
            self.refused("closed")
        closed.unlink()
        self.assertEqual(self.upgrade().end, [])

    def test_the_update_of_another_program(self) -> None:
        for link in ("system-update", "etc/system-update"):
            (self.root / link).symlink_to("/var/lib/PackageKit")
            self.assertEqual(self.refused("other-update").end[1], f"/{link}")
            self.assertEqual((self.root / link).readlink(), Path("/var/lib/PackageKit"))
            (self.root / link).unlink()

    def test_something_changes_while_the_way_back_is_made(self) -> None:
        make = wayback_standin.make

        def install(*args: object) -> None:
            make(*args)
            self.computer.installed(f"game{len(wayback_standin.calls)}")

        with mock.patch.object(wayback_standin, "make", install):
            self.refused("changed")
        self.assertEqual(self.trials, stages.ROUNDS)

    def test_a_newer_version_comes_out(self) -> None:
        """What was rehearsed is not what would come any more, so it is rehearsed again."""
        self.upgrade()
        arm.disarm(self.root)
        self.computer.new[PPA].add("caramos-ota", "2.0.0.1")
        self.computer.publish()
        self.assertEqual((self.upgrade().end, self.trials), ([], 2))
        self.computer.until_login()
        self.assertEqual(self.computer.view().versions()["caramos-ota"], "2.0.0.1")

    def test_a_problem_that_came_up_since(self) -> None:
        self.computer.rehearsed()
        stages.keep_report(self.computer.view(), stages.Report(stage=stages.REHEARSE, edition="cinnamon"))
        self.computer.write("/proc/cmdline", "systemd.unified_cgroup_hierarchy=0")
        with mock.patch.object(checks.computer, "cgroup1", lambda _: "x"):
            report = self.refused("problems")
        self.assertEqual(report.problems[0][0], "cgroup1")
        self.assertEqual(wayback_standin.calls, [])

    def test_more_would_go_than_was_agreed(self) -> None:
        self.computer.installed("linux-generic-hwe-24.04", "6.17")
        looked = stages.run(self.computer.view(), "cinnamon", until=stages.LOOK)
        self.assertEqual(looked.removals, ["linux-generic-hwe-24.04"])
        for other in ({"removals": []}, {"way": {**looked.way, "kind": "timeshift"}}):
            with self.subTest(other=other):
                self.refused("other-offer", agreed=dataclasses.replace(looked, **other))
        # It is said before anything comes, and not after half an hour.
        self.assertEqual((self.trials, list(self.computer.view().archives.glob("*.deb"))), (0, []))
        self.assertEqual(self.upgrade(agreed=looked).end, [])

    def test_less_goes_than_was_agreed(self) -> None:
        """The computer's own autoremove has run since. Whoever agreed to more is not asked again."""
        looked = stages.run(self.computer.view(), "cinnamon", until=stages.LOOK)
        agreed = dataclasses.replace(looked, removals=[*looked.removals, "game"], off=[*looked.off, "https://x.example.org"],
                                     moved={"https://a": "https://b"})
        self.assertEqual(self.upgrade(agreed=agreed).end, [])

    def test_what_is_new_in_an_offer(self) -> None:
        old = stages.Report(removals=["a"], off=["https://x"], moved={"https://m": "https://n"}, way={"kind": "copy"})
        new = stages.Report(removals=["a", "c", "b"], off=["https://y"], moved={"https://m": "https://o"}, way={"kind": "timeshift"})
        self.assertEqual(new.beyond(old), {"removals": ["b", "c"], "off": ["https://y"], "moved": ["https://m"], "way": "timeshift"})
        self.assertEqual(new.beyond(new), {})

    def test_a_source_that_the_offer_did_not_name(self) -> None:
        """One that came up between the offer and the click would go off as well."""
        source, examine = "https://ppa.launchpadcontent.net/somebody/new/ubuntu", self.examine

        def with_it(*args: object) -> finding.Found:
            found = examine(*args)
            found.off = [*found.off, source]
            return found

        looked = stages.run(self.computer.view(), "cinnamon", until=stages.LOOK)
        with mock.patch.object(checks, "examine", with_it):
            self.refused("other-offer", agreed=looked)
            self.assertIn(source, stages.run(self.computer.view(), "cinnamon", until=stages.LOOK).off)
            self.assertEqual(self.upgrade(agreed=dataclasses.replace(looked, off=[source])).end, [])

    def test_the_way_back_is_another_one_by_then(self) -> None:
        """The person has read about a copy of ours, and a Timeshift snapshot is something else."""
        looked, choose = stages.run(self.computer.view(), "cinnamon", until=stages.LOOK), wayback_standin.choose
        answers = [choose, lambda _: dataclasses.replace(choose(_), kind="timeshift")]
        with mock.patch.object(wayback_standin, "choose", lambda one: answers.pop(0)(one)):
            self.assertEqual(self.refused("other-offer", agreed=looked).way["kind"], "timeshift")

    def test_an_old_trial_and_a_new_yes(self) -> None:
        """The sources have changed since the trial run, and nothing else on the computer. The yes is to what the look says
        now, so there is a new trial run, and no question that would come again and again."""
        self.upgrade()
        arm.disarm(self.root)
        old = stages.last_report(self.computer.view())
        stages.keep_report(self.computer.view(), dataclasses.replace(old, off=["https://x.example.org"]))
        looked = stages.run(self.computer.view(), "cinnamon", until=stages.LOOK)
        self.assertEqual((self.upgrade(agreed=looked).end, self.trials), ([], 2))

    def test_disarm_while_the_window_is_open(self) -> None:
        """The engine waits for an answer and holds the lock. Whoever calls it off at the login has given it."""
        self.upgrade()
        held = only_one.opened(self.root)
        lock = held.__enter__()
        self.assertTrue(only_one.taken(lock))
        real = subprocess.run

        def stop(command: list[str], **how: object) -> object:
            if command[:2] != ["systemctl", "stop"]:
                return real(command, **how)
            self.assertEqual(command[2], "caramos-upgrade.service")
            held.__exit__(None, None, None)

        with mock.patch.object(only_one.subprocess, "run", stop):
            self.assertEqual(self.command("--disarm"), (cli.CAN, endings.word("vi", "disarmed") + "\n"))
        self.assertFalse(arm.is_armed(self.root))

    def test_stopped(self) -> None:
        def say(stage: str, *_: object) -> None:
            if stage == "arm" and wayback_standin.calls:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.upgrade(say=say)
        self.assertEqual((arm.is_armed(self.root), journal.read(self.root)), (False, None))
        self.assertEqual(wayback_standin.calls, ["make", "forget"])

    # -- the terminal
    def command(self, *words: str, typed: str = "") -> tuple[int, str]:
        said = io.StringIO()
        code = cli.main([*words], root=self.root, env={"LANG": "vi_VN.UTF-8"}, stdin=io.StringIO(typed), stdout=said, euid=0, arch="amd64")
        return code, said.getvalue()

    def test_in_a_terminal(self) -> None:
        for typed in ("", "\n", "k\n", "hm\nk\n"):
            code, said = self.command("--upgrade", typed=typed)
            self.assertEqual((code, journal.read(self.root)), (cli.CAN, None), said)
        code, said = self.command("--upgrade", typed="c\nk\n")
        self.assertEqual(code, cli.CAN, said)
        self.assertTrue(arm.is_armed(self.root))
        self.assertIn("caramos-upgrade --disarm", said)
        # Nothing touches the files that the next start needs.
        order = (self.computer.view().work / stages.ORDER).read_bytes()
        for word in ("--check", "--download", "--rehearse", "--upgrade"):
            self.assertEqual(self.command(word)[0], cli.RUNNING)
        self.assertEqual((self.computer.view().work / stages.ORDER).read_bytes(), order)
        code, said = self.command("--disarm")
        self.assertEqual((code, said.strip()), (cli.CAN, endings.word("vi", "disarmed")))
        self.assertEqual(self.command("--disarm"), (cli.CAN, endings.word("vi", "nothing-armed") + "\n"))
        self.assertEqual(self.computer.calls("systemctl"), [])
        self.command("--upgrade", typed="c\nc\n")
        self.assertEqual(self.computer.calls("systemctl"), ["systemctl --no-block reboot"])

    def test_too_late_to_disarm(self) -> None:
        self.upgrade()
        made = journal.read(self.root)
        made.stage = journal.OFFLINE
        journal.write(self.root, made)
        self.assertEqual(self.command("--disarm"), (cli.CANNOT, endings.word("vi", "too-late") + "\n"))
        self.assertEqual(self.command("--upgrade"), (cli.RUNNING, endings.word("vi", "goes-on") + "\n"))

    def test_what_stops_in_a_terminal(self) -> None:
        with mock.patch.object(wayback_standin, "kind", "none"):
            code, said = self.command("--upgrade", "--yes")
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("mà cần 9,0 GB", said)
        self.assertIsNone(journal.read(self.root))


if __name__ == "__main__":
    unittest.main()
