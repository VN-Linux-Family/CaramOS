"""`caramos-upgrade --check`: what it prints, its exit codes, and that the computer is as before."""

from __future__ import annotations

import contextlib
import fcntl
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from caramos17 import FOREIGN, PPA, Caramos17

from caramos_convert.view import ViewError
from caramos_upgrade import checks, cli, journal, only_one, rehearse, stages, support, texts


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-cli-")))
        self.machine = Caramos17(self.tmp)
        self.enterContext(mock.patch.object(checks.convert_checks, "_file_system", lambda path: (1, 10**12)))
        self.enterContext(mock.patch.object(checks.convert_checks, "metered", return_value=False))
        self.enterContext(mock.patch.object(rehearse, "UNTRIED", ()))
        self.enterContext(mock.patch.object(checks.convert_checks, "_battery", return_value=None))

    def snapshot(self) -> dict[str, tuple[int, int, str]]:
        """All of it but the lock, which every program of this kind has in /run, and the folder that held the cache."""
        return self.machine.snapshot("run", str(only_one.LOCK), "var/cache")

    def check_changes_nothing(self, *more: str, **how: object) -> tuple[int, str]:
        before = self.snapshot()
        result = self.machine.check(*more, **how)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.machine.view().work.exists())
        return result

    def test_it_can(self) -> None:
        code, text = self.check_changes_nothing()
        self.assertEqual(code, cli.CAN, text)
        self.assertIn("This computer can be upgraded to CaramOS 2.\nThis was only a check; nothing has been "
                      "changed.\n", text)
        self.assertRegex(text, r"\d+ .*\d+ ")
        code, text = self.check_changes_nothing(lang="vi_VN.UTF-8")
        self.assertEqual(code, cli.CAN, text)
        self.assertIn("Máy này lên CaramOS 2 được.\nĐây mới là xem thử, máy chưa đổi gì.\n", text)

    def test_it_cannot(self) -> None:
        self.machine.source("mine.list", f"deb https://who:secret@{FOREIGN.partition('://')[2]} noble main\n")
        self.machine.installed("fcitx5", status="hold ok installed")
        code, text = self.check_changes_nothing()
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("    sudo apt-mark unhold fcitx5\n", text)
        self.assertIn(FOREIGN.split("/")[2], text)
        self.assertNotIn("secret", text)
        self.assertIn("cannot be upgraded to CaramOS 2 yet.", text)

    def test_an_edition_that_nobody_has_tried(self) -> None:
        with mock.patch.object(rehearse, "UNTRIED", ("cinnamon",)):
            code, text = self.check_changes_nothing()
            self.assertEqual(code, cli.CANNOT, text)
            self.assertIn("the upgrade of the Cinnamon edition", text)
            self.assertIn("cannot be upgraded to CaramOS 2 yet.", text)
            # Whoever goes on all the same reads it before the first file comes.
            said, before = io.StringIO(), []
            with mock.patch.object(stages.fetch, "run", side_effect=lambda *_, **__: before.append(said.getvalue()) or stages.fetch.End("fetch-offline")):
                cli.main(["--rehearse"], root=self.machine.root, env={}, stdout=said, euid=0, arch="amd64")
            self.assertIn("the upgrade of the Cinnamon edition", before[0])

    def test_the_ppa_of_today(self) -> None:
        shutil.rmtree(self.machine.new[PPA].folder / "dists/resolute")
        code, text = self.check_changes_nothing()
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("PPA vietnamlinuxfamily/caram-os", text)

    def test_refused(self) -> None:
        """At once: nothing is asked of a server."""
        self.machine.requests()
        code, text = self.check_changes_nothing(arch="arm64")
        self.assertEqual((code, self.machine.requests()), (cli.CANNOT, []))
        self.machine.write(f"/{support.HANDOVER}", "")
        code, text = self.check_changes_nothing()
        self.assertEqual((code, self.machine.requests()), (cli.CANNOT, []))
        self.assertIn("Update Center", text)

    def test_unreadable_database(self) -> None:
        with mock.patch.object(support, "ask", side_effect=ViewError("dpkg-query: error")):
            code, text = self.check_changes_nothing()
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("dpkg-query: error", text)

    def test_not_root(self) -> None:
        code, text = self.check_changes_nothing(euid=1000)
        self.assertEqual(code, cli.CANNOT)
        self.assertIn("sudo", text)

    def test_what_a_button_calls_asks_for_the_password_itself(self) -> None:
        """Going back has an action of its own, which asks each time."""
        for word, command in (("--window", ["pkexec", "/usr/bin/caramos-upgrade", "--window"]),
                              ("--disarm", ["pkexec", "/usr/bin/caramos-upgrade", "--disarm"]),
                              ("--go-on", ["pkexec", "/usr/bin/caramos-upgrade", "--go-on"]),
                              ("--go-back", ["pkexec", "/usr/lib/caramos-upgrade/way-back", "--restart"])):
            with mock.patch.object(cli.subprocess, "run", return_value=mock.Mock(returncode=126)) as run:
                self.assertEqual(cli.main([word], root=self.machine.root, env={}, stdout=io.StringIO(), euid=1000), 126)
            self.assertEqual(run.call_args.args[0], command)

    def test_a_pupils_computer(self) -> None:
        """Its administrator takes it up, one computer at a time: the window asks for the administrator's password there as
        anywhere else, and a pupil's own account stops at that."""
        state = self.machine.write(f"/{cli.LAB}", "{}")
        for role in ("student", "teacher"):
            state.write_text(json.dumps({"role": role}), encoding="utf-8")
            with mock.patch.object(cli.subprocess, "run", return_value=mock.Mock(returncode=126)) as run:
                code = cli.main(["--window"], root=self.machine.root, env={"LANG": "vi_VN.UTF-8"}, stdout=io.StringIO(), euid=1000)
            self.assertEqual((code, run.call_args.args[0][:2]), (126, ["pkexec", "/usr/bin/caramos-upgrade"]))
        # Set up by hand: caramos-ota knows such a pupil by Veyon's keys too.
        state.unlink()
        self.machine.write("/etc/veyon/keys/public/room/key", "k")
        self.assertTrue(cli.is_pupil(self.machine.root))

    def test_the_offer_on_a_pupils_computer(self) -> None:
        """A closed offer on a pupil's computer is no question of its turn: it has to be put on the list."""
        self.machine.write(f"/{cli.LAB}", json.dumps({"backend": "veyon", "role": "student"}))
        for lang, sentence in (("vi_VN.UTF-8", texts.word("vi", "pupil")), ("C.UTF-8", texts.word("en", "pupil"))):
            out = io.StringIO()
            with mock.patch.object(stages, "is_open", return_value=False):
                code = cli.main(["--upgrade"], root=self.machine.root, env={"LANG": lang}, stdout=out, stdin=io.StringIO(), euid=0, arch="amd64")
            self.assertEqual(code, cli.CANNOT)
            self.assertIn(sentence, out.getvalue())
            self.assertIn("sudo caramos-ota --upgrade-offer on", sentence)
            self.assertNotIn(cli.endings.ENDS[lang[:2] if lang.startswith("vi") else "en"]["closed"], out.getvalue())

    def test_no_way_back_with_the_password_of_the_upgrade(self) -> None:
        """The upgrade keeps its password for some minutes. A program of the person's must not go back with that one."""
        out = io.StringIO()
        with mock.patch.object(cli.arm.wayback, "exists", return_value=object()), mock.patch.object(cli.wayback, "main") as main:
            self.assertEqual(cli.main(["--go-back", "--yes"], root=self.machine.root, env={"PKEXEC_UID": "1000"}, stdout=out, euid=0), cli.CANNOT)
            main.assert_not_called()
            cli.main(["--go-back", "--yes"], root=self.machine.root, env={}, stdout=out, euid=0)
            main.assert_called_once_with(["--restart"], self.machine.root)

    def test_go_on(self) -> None:
        """After three starts it does nothing by itself, until the person says so."""
        root = self.machine.root
        with mock.patch.object(cli.subprocess, "run") as run, mock.patch.object(cli.UpgradeView, "still_to_come", return_value=[]):
            self.assertEqual(cli.main(["--go-on"], root=root, env={}, stdout=io.StringIO(), euid=0), cli.CANNOT)
            run.assert_not_called()
            for stage, then in ((journal.OFFLINE, journal.OFFLINE), (journal.FINISH, journal.FINISH), (journal.BACK, journal.OFFLINE)):
                journal.write(root, journal.Journal(stage, "cinnamon", ["x"], [], {}, starts=3))
                flag = root / cli.wayback.BOOT / cli.wayback.FLAG
                flag.parent.mkdir(parents=True, exist_ok=True)
                flag.touch()
                self.assertEqual(cli.main(["--go-on"], root=root, env={}, stdout=io.StringIO(), euid=0), cli.CAN)
                made = journal.read(root)
                self.assertEqual((made.stage, made.starts, flag.exists()), (then, 0, False))
                self.assertEqual(run.call_args.args[0], ["systemctl", "--no-block", "reboot"])

    def test_going_on_brings_what_is_gone(self) -> None:
        """The start has no network, so a file that the upgrade still needs has to come before it."""
        task = self.machine.task()
        view, root = self.machine.view(), self.machine.root
        files = {name: [file.size, file.kind, file.digest] for name, file in view.files(task.names).items()}
        lost = next(name for name in files if name.startswith("caramos-ota_"))
        for code, starts in ((cli.NOT_DOWNLOADED, 3), (cli.CAN, 0)):
            journal.write(root, journal.Journal(journal.OFFLINE, "cinnamon", task.names, [], {}, files=files, starts=3))
            (view.archives / lost).unlink(missing_ok=True)
            out = io.StringIO()
            with self.subTest(code), mock.patch.object(cli.subprocess, "run", wraps=cli.subprocess.run) as run, \
                    mock.patch.object(cli.UpgradeView, "bring_again", autospec=True,
                                      side_effect=(lambda _view, _files, wrong: (wrong, "E: Failed to fetch https://x/a.deb  Could not resolve 'x'")) if code else cli.UpgradeView.bring_again):
                run.side_effect = lambda command, **more: None if command[0] == "systemctl" else mock.DEFAULT
                self.assertEqual(cli.main(["--go-on"], root=root, env={}, stdout=out, euid=0), code)
                restarts = [call for call in run.call_args_list if call.args[0][0] == "systemctl"]
            self.assertEqual((journal.read(root).starts, len(restarts)), (starts, 0 if code else 1))
            self.assertEqual((view.archives / lost).exists(), not code)
            self.assertEqual("network went away" in out.getvalue(), bool(code))

    def test_going_on_without_a_file_that_nobody_has_any_more(self) -> None:
        """The repository has a newer version since. Another try never brings the old one, so nobody is sent to look at the network."""
        task, root = self.machine.task(), self.machine.root
        view = self.machine.view()
        files = {name: [file.size, file.kind, file.digest] for name, file in view.files(task.names).items()}
        lost = next(name for name in files if name.startswith("caramos-ota_"))
        (view.archives / lost).unlink()
        for published in root.parent.rglob(lost.replace("%3a", ":")):
            published.unlink()
        for published in root.parent.rglob("caramos-ota_*.deb"):
            if published.parent != view.archives:
                published.unlink()
        journal.write(root, journal.Journal(journal.OFFLINE, "cinnamon", task.names, [], {}, files=files, starts=3))
        for lang, way, words in (("vi_VN.UTF-8", object(), "sudo caramos-upgrade --go-back"), ("vi_VN.UTF-8", None, "nhắn cho bọn mình"),
                                 ("en_US.UTF-8", object(), "sudo caramos-upgrade --go-back")):
            out = io.StringIO()
            with self.subTest(lang=lang, way=way), mock.patch.object(cli.arm.wayback, "exists", return_value=way):
                self.assertEqual(cli.main(["--go-on"], root=root, env={"LANG": lang}, stdout=out, euid=0), cli.NOT_DOWNLOADED)
                self.assertIn(words, out.getvalue())
                self.assertNotRegex(out.getvalue(), "Mất mạng|network went away")
        self.assertEqual(journal.read(root).starts, 3)

    def test_the_words_of_apt_for_a_file_that_is_gone(self) -> None:
        for words, gone in (("E: Failed to fetch https://x/a.deb  404  Not Found [IP: 1.2.3.4 443]", True),
                            ("E: Failed to fetch file:/x/a.deb  File not found - /x/a.deb (2: No such file or directory)", True),
                            ("E: Version '1' for 'a' was not found", True), ("E: Can't find a source to download version '1' of 'a:amd64'", True),
                            ("E: Failed to fetch https://x/a.deb  503  Service Unavailable", False),
                            ("E: Failed to fetch https://x/a.deb  Could not resolve 'x'", False)):
            self.assertEqual(bool(cli.fetch.GONE.search(words)), gone, words)

    def test_running_already(self) -> None:
        lock = self.machine.root / only_one.LOCK
        lock.parent.mkdir(parents=True, exist_ok=True)
        with lock.open("w") as other:
            # A shared one too: two of this program would be in one folder.
            for kind in (fcntl.LOCK_EX, fcntl.LOCK_SH):
                fcntl.flock(other, kind)
                self.assertEqual(self.machine.check()[0], cli.RUNNING)

    def test_a_link_in_the_place_of_the_lock(self) -> None:
        target = self.machine.write("/home/lan/letter", "Dear")
        lock = self.machine.root / only_one.LOCK
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.symlink_to(target)
        with self.assertRaises(OSError):
            self.machine.check()
        self.assertEqual(target.read_text(encoding="utf-8"), "Dear")

    def test_another_program_installs(self) -> None:
        with mock.patch.object(cli, "busy", return_value=True):
            self.assertEqual(self.check_changes_nothing()[0], cli.RUNNING)

    def test_the_folder_goes_after_a_fault_too(self) -> None:
        with mock.patch.object(checks.packages, "look", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.machine.check()
        self.assertFalse(self.machine.view().work.exists())

    def test_the_commands(self) -> None:
        """Each has a stage of its own to go to; test_arm.py has the upgrade."""
        for word, until in (("--check", "look"), ("--download", "fetch"), ("--rehearse", "rehearse")):
            for more, metered in (((), False), (("--even-metered",), True)):
                with mock.patch.object(cli, "go", return_value=0) as go:
                    cli.main([word, *more], root=self.machine.root, euid=0, arch="amd64")
                self.assertEqual(go.call_args.args[-2:], (until, metered))
        for words in ([], ["--check", "--rehearse"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                cli.main(words, root=self.machine.root, euid=0)

    def run_with(self, report: stages.Report, word: str = "--rehearse") -> tuple[int, str]:
        said = io.StringIO()
        with mock.patch.object(stages, "run", return_value=report):
            code = cli.main([word], root=self.machine.root, env={"LANG": "vi_VN.UTF-8"}, stdout=said, euid=0, arch="amd64")
        return code, said.getvalue()

    def test_exit_codes_and_the_last_report(self) -> None:
        self.assertEqual(self.report()[0], cli.CANNOT)
        ways = ((stages.Report("look", problems=[["held", "a", True]]), cli.CANNOT),
                (stages.Report("fetch", end=["fetch-offline", ""]), cli.NOT_DOWNLOADED),
                (stages.Report("rehearse", lines=["package vlc"]), cli.FOUND),
                (stages.Report("rehearse", lines=["closed lan"]), cli.CAN))
        for report, wanted in ways:
            with self.subTest(wanted=wanted):
                code, text = self.run_with(report)
                self.assertEqual(code, wanted, text)
                self.assertEqual(self.report()[0], cli.CAN)
                late = f"\n{texts.word('vi', 'outdated')}\n" if code == cli.CAN else ""
                self.assertEqual(self.report()[1].split("\n", 1)[1], text + late, "without an order it is not that computer")
        path = self.machine.view().work / "report.json"
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        # A look afterwards leaves it there.
        self.machine.check()
        self.assertTrue(path.exists())

    def report(self) -> tuple[int, str]:
        said = io.StringIO()
        code = cli.main(["--report"], root=self.machine.root, env={"LANG": "vi_VN.UTF-8"}, stdout=said, euid=0)
        return code, said.getvalue()

    def test_stopped(self) -> None:
        """Ctrl+C, and a shutdown: both end in one line, and what was downloaded stays."""
        def ended(*_: object, **how: object) -> None:
            os.kill(os.getpid(), number)
            time.sleep(5)

        for number in (signal.SIGINT, signal.SIGTERM):
            self.machine.write("/var/cache/caramos-upgrade/archives/a.deb", "x")
            with mock.patch.object(stages, "run", ended):
                said = io.StringIO()
                code = cli.main(["--rehearse"], root=self.machine.root, env={}, stdout=said, euid=0, arch="amd64")
            self.assertEqual((code, said.getvalue().strip()), (cli.STOPPED, texts.word("en", "stopped")))
            self.assertTrue(stages.has_download(self.machine.view()))

    def test_killed(self) -> None:
        """However it ends, no apt goes on without it, and at the latest the next look clears the folder, also on a computer
        that is refused."""
        program = ("import sys; from pathlib import Path; from caramos_upgrade import cli;"
                   " sys.exit(cli.main(['--check'], root=Path(sys.argv[1]), euid=0, arch='amd64'))")
        method = self.tmp / "methods/http"
        # A server that never answers.
        method.write_text(f"#!/bin/sh\necho $PPID > {self.tmp}/apt\nexec sleep 60\n", encoding="utf-8")
        for number, folder_goes in ((signal.SIGTERM, True), (signal.SIGHUP, True), (signal.SIGKILL, False)):
            with self.subTest(number=number):
                (self.tmp / "apt").unlink(missing_ok=True)
                process = subprocess.Popen([sys.executable, "-B", "-c", program, str(self.machine.root)], stdout=subprocess.DEVNULL,
                                           env={**os.environ, "PYTHONPATH": str(Path(cli.__file__).parents[1])}, stderr=subprocess.DEVNULL)
                self.wait_for(lambda: (self.tmp / "apt").exists() and (self.tmp / "apt").read_text().strip())
                apt = Path("/proc", (self.tmp / "apt").read_text().strip())
                self.assertIn(b"apt-get", (apt / "cmdline").read_bytes())
                process.send_signal(number)
                process.wait(20)
                self.wait_for(lambda: b"apt-get" not in self.command_of(apt))
                self.assertEqual(self.machine.view().work.exists(), not folder_goes)
        self.assertEqual(self.machine.check(arch="arm64")[0], cli.CANNOT)
        self.assertFalse(self.machine.view().work.exists())

    def command_of(self, process: Path) -> bytes:
        try:
            return (process / "cmdline").read_bytes()
        except OSError:
            # It has ended, perhaps between the opening and the reading.
            return b""

    def wait_for(self, what: Callable[[], object]) -> None:
        end = time.monotonic() + 20
        while not what():
            self.assertLess(time.monotonic(), end, "it did not come to that")
            time.sleep(0.05)

    def test_a_command_is_needed(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli.main([], root=self.machine.root, euid=0)


if __name__ == "__main__":
    unittest.main()
