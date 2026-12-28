"""The start of the computer that finishes a conversion which was cut (design 4.6; TC-CONV-08, TC-CONV-13), and the guard
that lets go of a systemctl which would wait for this very start."""

from __future__ import annotations

import ast
import contextlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
import unicodedata
import unittest
import unittest.mock
from collections.abc import Iterator
from pathlib import Path

import cuts
from computer import OTA
from engines import CACHE, CONVERTED, DESKTOP, RESUME, START, EngineComputer

from caramos_convert import boot_guard, cli, dialogue, engine, finish, texts  # noqa: E402
from caramos_convert.boot_guard import BootGuard, parse_jobs, waiting_units, waits_for

PACKAGES = Path(__file__).resolve().parents[2]
OTAS_GUARD = PACKAGES / "caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/boot_guard.py"
UNITS = PACKAGES / "caramos-convert/data"
REBOOT = "systemctl --no-block reboot"


class BootTests(unittest.TestCase):
    def setUp(self) -> None:
        cuts.quiet(self.addCleanup)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-boot-")))
        self.number = 0

    def computer(self, cut_at: str = "after-apt", **how: object) -> EngineComputer:
        """One whose conversion was cut, before anybody has logged in again."""
        self.number += 1
        computer = EngineComputer(self.tmp / str(self.number), **how)
        self.assertTrue(computer.cut(cut_at))
        computer.at_home = False
        computer.forget()
        return computer

    @staticmethod
    def stand_in(computer: EngineComputer, name: str) -> None:
        """One more program that only notes how it was called."""
        shutil.copy(computer.base / "bin/plymouth", computer.base / "bin" / name)

    @contextlib.contextmanager
    def no_language(self) -> Iterator[None]:
        with unittest.mock.patch.dict(os.environ):
            for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
                os.environ.pop(name, None)
            yield

    def test_boot_text_has_no_hook_above(self) -> None:
        """Plymouth shows a letter with one as a box."""
        self.assertEqual(engine.BOOT_WORDS["vi"]["working"], "CaramOS đang hoàn tất việc cài đặt, đừng tắt máy.")
        self.assertEqual(engine.BOOT_WORDS["vi"].keys(), engine.BOOT_WORDS["en"].keys())
        for text in engine.BOOT_WORDS["vi"].values():
            self.assertNotIn("\N{COMBINING HOOK ABOVE}", unicodedata.normalize("NFD", text))
            self.assertEqual(text, unicodedata.normalize("NFC", text))

    def test_boot_text_is_on_the_screen(self) -> None:
        computer = self.computer("before-apt")
        del computer.environment["LC_ALL"]
        computer.write("/etc/default/locale", 'LANG="vi_VN.UTF-8"\n')
        with self.no_language():
            self.assertEqual(computer.run("--boot"), 0)
        words = engine.BOOT_WORDS["vi"]
        texts = [note["command"][2] for note in computer.notes() if note["command"][:2] == ["plymouth", "display-message"]]
        self.assertEqual(texts, [f"--text={words['working']}", f"--text={words['done']}"])
        for text in words.values():
            self.assertIn(f"{text}\n", computer.output())
        story = computer.story()
        self.assertLess(story.index("plymouth display-message"), story.index("install"))
        self.assertEqual(story[-1], REBOOT)

    def test_the_console_has_every_letter(self) -> None:
        """Without Plymouth the sentence has the console alone, and the font that Mint has there lacks ạ, ấ, ệ, ừ and more."""
        computer = self.computer("before-apt")
        computer.write(engine.CONSOLE_FONT, "")
        self.stand_in(computer, "setfont")
        (computer.base / "bin/plymouth").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        self.assertEqual(computer.run("--boot"), 0)
        self.assertEqual([note["command"] for note in computer.notes() if note["command"][0] == "setfont"],
                         [["setfont", str(computer.root / engine.CONSOLE_FONT[1:])]] * 2)

    def test_the_console_font_stays_under_plymouth(self) -> None:
        computer = self.computer("before-apt")
        computer.write(engine.CONSOLE_FONT, "")
        self.stand_in(computer, "setfont")
        self.assertEqual(computer.run("--boot"), 0)
        self.assertNotIn("setfont", [note["command"][0] for note in computer.notes()])

    def test_grub_does_not_wait_at_the_restart(self) -> None:
        """CaramOS tells GRUB of a good start once the desktop is there, and this start never has one: without the word
        of the engine GRUB waits 30 seconds at its menu."""
        computer = self.computer("before-apt")
        computer.write(engine.GRUB_ENVIRONMENT, "")
        self.stand_in(computer, "grub-editenv")
        self.assertEqual(computer.run("--boot"), 0)
        commands = [note["command"] for note in computer.notes()]
        self.assertEqual(commands[-2:], [["grub-editenv", str(computer.root / engine.GRUB_ENVIRONMENT[1:]), "unset",
                                          "recordfail"], ["systemctl", "--no-block", "reboot"]])

    def test_a_download_that_failed_reaches_the_window(self) -> None:
        """With the network gone apt has a long line for each package that is missing, 239 KB on a real computer. The
        window takes no line of more than 64 KiB, and went on with "Đang tải phần mềm" for ever."""
        errors = "\n".join(f"E: Failed to fetch package {number} {'ộ' * 900}" for number in range(300))
        detail = engine.short(errors)
        self.assertEqual(len(detail.splitlines()), 40)
        self.assertTrue(detail.splitlines()[-1].startswith("E: Failed to fetch package 299 "))
        self.assertLess(len(json.dumps(finish.result("fetch-failed", detail)).encode()), dialogue.LINE_LIMIT)
        computer = EngineComputer(self.tmp / "network", window={"offer": [START], "result": ["close"]})
        with unittest.mock.patch.object(engine.mint_upgrade, "fetch", side_effect=OSError(errors)):
            computer.run()
        self.assertEqual((computer.result()["code"], computer.result()["detail"]), ("fetch-failed", detail))

    def test_language_of_the_system(self) -> None:
        path = self.tmp / "etc/default/locale"
        path.parent.mkdir(parents=True)
        with self.no_language():
            self.assertEqual(engine._language(self.tmp), "en")
            for text, language in (('LANG="vi_VN.UTF-8"\n', "vi"), ("LANG=en_US.UTF-8\nLC_TIME=vi_VN\n", "en"),
                                   ("# x\nLANG=vi_VN\nLC_MESSAGES=en_US.UTF-8\n", "en"), ("", "en")):
                path.write_text(text, encoding="utf-8")
                self.assertEqual(engine._language(self.tmp), language)
                # What systemd took from that file for its units.
                os.environ["LANG"] = "vi_VN.UTF-8"
                self.assertEqual(engine._language(self.tmp), "vi")
                del os.environ["LANG"]

    def test_restarts_once_after_success(self) -> None:
        computer = self.computer()
        self.assertEqual(computer.run("--boot"), 0)
        self.assertEqual(computer.story().count(REBOOT), 1)
        self.assertEqual({name: computer.states().get(name) for name in CONVERTED}, dict.fromkeys(CONVERTED, "installed"))
        self.assertIsNone(computer.journal())
        self.assertFalse((computer.root / CACHE.lstrip("/")).exists())
        reboot = computer.note(REBOOT)
        self.assertEqual((reboot["inhibited"], reboot["journal"]), (False, False))
        # systemd would not even start it: ConditionPathExists.
        computer.forget()
        self.assertEqual(computer.run("--boot"), 0)
        self.assertEqual(computer.story(), [])

    def test_cut_while_an_app_is_left_out(self) -> None:
        """At each point of the way without the app, and once more at the same point of the start that goes on with it. The
        starts finish it, and it stays without the app."""
        def computer() -> EngineComputer:
            self.number += 1
            made = EngineComputer(self.tmp / str(self.number))
            made.plan(bad={"vlc": "install ok half-configured"})
            return made

        cuts_made = 0
        for point in ("after-apt:2", "before-repair:4", "before-removal", "before-apt:3", "after-apt:3", "before-repair:6",
                      "before-removal:2", "journal:3", "marked-manual", "journal:4", "flag", "way-back", "way-back:2",
                      "journal-removed"):
            with self.subTest(point=point):
                made = computer()
                self.assertTrue(made.cut(point))
                made.at_home = False
                cuts_made += made.cut(point, "--boot")
                if made.journal() is not None:
                    made.forget()
                    self.assertEqual(made.run("--boot"), 0)
                    self.assertEqual(made.story().count(REBOOT), 1)
                self.assertIsNone(made.journal())
                states = made.states()
                self.assertEqual({name: states.get(name) for name in CONVERTED if name != "vlc"},
                                 {name: "installed" for name in CONVERTED if name != "vlc"})
                self.assertEqual(states["vlc"], "config-files")
                self.assertIn("vlc is left out: vlc says no", made.read("/var/log/caramos-convert.log"))
                self.assertIn("\n    sudo apt install vlc\n", made.read(f"/{finish.WAY_BACK}"))
        self.assertGreater(cuts_made, 6)

    def test_app_comes_with_a_later_start(self) -> None:
        """The disk was full at the first start: the next one brings the app, and nobody is told to do it by hand."""
        computer = self.computer("before-apt")
        computer.plan(bad={"vlc": "install ok half-configured"}, says={"vlc": (
            "/var/lib/dpkg/info/vlc.postinst: 3: echo: echo: I/O error\ndpkg: error processing package vlc (--configure):\n"
            " installed vlc package post-installation script subprocess returned error exit status 1")})
        self.assertEqual(computer.run("--boot"), cli.NOT_FINISHED)
        self.assertEqual((computer.journal()["names"], computer.journal()["left_out"]), ([DESKTOP, "vlc"], {}))
        computer.plan(bad={})
        self.assertEqual(computer.run("--boot"), 0)
        self.assertEqual({name: computer.states().get(name) for name in CONVERTED}, dict.fromkeys(CONVERTED, "installed"))
        self.assertNotIn("sudo apt install", computer.read(f"/{finish.WAY_BACK}"))

    def test_no_restart_without_boot(self) -> None:
        computer = self.computer()
        self.assertEqual(computer.run(), 0)
        self.assertEqual([word for word in computer.story() if word.startswith(("systemctl", "plymouth"))], [])

    def test_no_network_and_no_window(self) -> None:
        computer = self.computer("before-apt")
        computer.at_home = True
        self.assertEqual(computer.run("--boot"), 0)
        self.assertEqual([word for word in computer.story() if word.startswith(("window", "look", "fetch", "update"))], [])

    def test_starts_are_counted_before_the_work(self) -> None:
        computer = self.computer("before-apt")
        self.assertTrue(computer.cut("before-apt", "--boot"))
        self.assertTrue(computer.cut("before-apt", "--boot"))
        self.assertEqual(computer.journal()["starts"], 2)

    def test_the_reminder_knows_the_full_disk(self) -> None:
        """The disk filled up during the install, and a start of the computer could not even count its try: the window at the
        login says what to do about it, as the one of the conversion did."""
        computer = self.computer("before-apt")
        with unittest.mock.patch.object(engine.journal, "write", side_effect=OSError(28, "No space left on device")):
            self.assertEqual(computer.run("--boot"), 4)
        page = cli.reminder_needed(computer.root, computer.root)[1]
        self.assertIn("Ổ đĩa hết chỗ", texts.result("vi", page["code"], page["detail"], by_itself=page["by_itself"])[1])

    def test_the_last_sentence_can_be_read(self) -> None:
        """It was on the screen for two seconds, and then the computer was off."""
        computer = self.computer("before-apt")
        self.assertEqual(computer.run("--boot"), 0)
        story = [" ".join(note["command"]) for note in computer.notes()]
        self.assertEqual(story[story.index(f"sleep {engine.READING_SECONDS}") - 1][:24], "plymouth display-message")
        self.assertGreaterEqual(engine.READING_SECONDS, 5)

    def test_fourth_start_lets_the_login_come(self) -> None:
        """Three tries. Each that does not get through ends, and the login comes."""
        computer = self.computer(fail=99, leaves={OTA: "install ok unpacked"}, stuck=True)
        for number in (1, 2, 3):
            self.assertEqual(computer.run("--boot"), 4)
            self.assertEqual(computer.journal()["starts"], number)
            self.assertIn("install", computer.story())
            self.assertNotIn(REBOOT, computer.story())
            computer.forget()
        before = computer.tree()
        for _ in range(2):
            self.assertEqual(computer.run("--boot"), 4)
            self.assertEqual(computer.story(), [])
        after = {name: entry for name, entry in computer.tree().items() if not name.startswith(("run", "var/log"))}
        self.assertEqual(after, {name: before[name] for name in after})

    def test_no_try_that_cannot_be_counted(self) -> None:
        """With a full disk it would be tried at every start for ever."""
        computer = self.computer("before-apt")
        with unittest.mock.patch.object(engine.journal, "write", side_effect=OSError(28, "No space left on device")):
            self.assertEqual(computer.run("--boot"), 4)
        self.assertNotIn("install", computer.story())

    def test_journal_that_cannot_be_read(self) -> None:
        computer = self.computer("before-apt")
        computer.write("/var/lib/caramos/converting", '{"schema": 1, "sta')
        self.assertTrue(computer.cut("before-apt", "--boot"))
        self.assertEqual((computer.journal()["starts"], computer.journal()["names"]), (1, [DESKTOP, "vlc"]))
        self.assertEqual(computer.run("--boot"), 0)
        self.assertIsNone(computer.journal())

    def test_result_that_is_neither_waits_for_the_person(self) -> None:
        for upgrade, code in ((None, "undone"), ({"codename": "xia"}, "upgraded-only")):
            with self.subTest(code=code):
                computer = self.computer("before-apt", fail=3)
                computer.write("/var/lib/caramos/converting", json.dumps(computer.journal() | {"upgrade": upgrade}))
                self.assertEqual(computer.run("--boot"), 4)
                self.assertNotIn(REBOOT, computer.story())
                self.assertIsNone(computer.journal())
                path = computer.root / "var/cache/caramos-convert/result.json"
                result = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual((result["type"], result["ok"], result["code"]), ("result", False, code))
                self.assertEqual(path.stat().st_mode & 0o777, 0o644)

    def test_starts_in_the_stage_of_the_journal(self) -> None:
        computer = self.computer("journal:3")
        self.assertEqual(computer.journal()["stage"], "caramos")
        computer = self.computer("flag")
        self.assertEqual(computer.journal()["stage"], "finish")
        self.assertEqual(computer.run("--boot"), 0)
        self.assertNotIn("install", computer.story())

    def test_the_guard_works_beside_a_boot_only(self) -> None:
        for argv, unit in ((["--boot"], [RESUME]), ([], [])):
            computer = self.computer("flag")
            watched = computer.base / "watched"
            with unittest.mock.patch.object(BootGuard, "watch", lambda guard: watched.write_text(guard.own_unit)):
                self.assertEqual(computer.run(*argv), 0)
            self.assertEqual([path.read_text() for path in (watched,) if path.exists()], unit)


class UnitTests(unittest.TestCase):
    RUN_DPKG = ("caramos-convert.service", RESUME)

    def unit(self, name: str) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for line in (UNITS / name).read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.startswith("#"):
                key, _, value = line.partition("=")
                found.setdefault(key, []).extend(value.split())
        return found

    def test_resume_unit(self) -> None:
        unit = self.unit(RESUME)
        self.assertEqual(unit["ConditionPathExists"], ["/var/lib/caramos/converting"])
        self.assertEqual(unit["Before"], ["shutdown.target", "display-manager.service", "systemd-user-sessions.service",
                                          "caramos-ota-boot-update.service"])
        self.assertEqual(unit["ExecStart"], ["/usr/lib/caramos-convert/engine", "--boot"])
        self.assertEqual((unit["Type"], unit["TimeoutStartSec"]), (["oneshot"], ["infinity"]))
        self.assertNotIn("network", (UNITS / RESUME).read_text(encoding="utf-8").partition("[Unit]")[2])
        self.assertNotIn("WantedBy", unit)

    def test_a_shutdown_goes_on_beside_them(self) -> None:
        """Many maintainer scripts call `invoke-rc.d dbus force-reload` (bluez, network-manager, avahi-daemon, ...) and wait for
        it. Ubuntu's dbus.service comes after sysinit.target and basic.target, and at a shutdown those stop only after every unit
        that comes after them. With systemd's default dependencies, or after a service that has them, that is this unit, which
        waits for the script: 15 minutes, then dpkg is killed. packages/caramos-ota/tests/test_units_at_shutdown.py has the same
        for the units of caramos-ota."""
        self.assertEqual({path.name for path in UNITS.glob("*.service")}, set(self.RUN_DPKG))
        for name in self.RUN_DPKG:
            with self.subTest(name):
                unit = self.unit(name)
                self.assertEqual(unit["DefaultDependencies"], ["no"])
                # What the default ones did besides: the shutdown asks the unit to stop, and ends after it.
                self.assertIn("shutdown.target", unit["Conflicts"])
                self.assertIn("shutdown.target", unit["Before"])
                # Drives, and nothing else: whatever else is needed is waited for in ExecStartPre.
                self.assertEqual(unit["After"], ["boot.mount", "boot-efi.mount", "home.mount"])
                self.assertFalse({"Requires", "Requisite", "BindsTo", "PartOf", "Wants"} & {*unit})

    def test_the_drives_stay_until_dpkg_has_ended(self) -> None:
        for name in self.RUN_DPKG:
            with self.subTest(name):
                paths = self.unit(name)["RequiresMountsFor"]
                # The first holds the journal, which is the condition of the unit too: without an order after local-fs.target
                # nothing else brings a /var of its own before systemd looks.
                self.assertLessEqual({"/var/lib/caramos", "/usr", "/etc", "/var/lib/dpkg", "/var/cache/caramos-convert", "/var/log",
                                      "/tmp"}, {*paths})
                # One that is broken, or `noauto`, must not keep a conversion from its end: only an order.
                self.assertFalse([path for path in paths if path.startswith(("/boot", "/home"))])

    def test_a_start_brings_all_before_the_conversion_goes_on(self) -> None:
        """Files of tmpfiles.d, a / that can be written, Plymouth; dbus; the font of the console, which engine._boot_screen()
        changes and console-setup would set back."""
        self.assertEqual(self.unit(RESUME)["ExecStartPre"], [
            "-/usr/bin/systemctl", "start", "sysinit.target", "basic.target", "dbus.service", "console-setup.service"])

    def test_nothing_goes_on_in_emergency_mode(self) -> None:
        """A drive of /etc/fstab that cannot be mounted ends in the emergency shell. The default dependencies kept the unit out
        of it, together with sysinit.target; without them dpkg would install beside the person who repairs the drive."""
        self.assertLessEqual({"emergency.service", "emergency.target"}, {*self.unit(RESUME)["Conflicts"]})

    def test_right_beside_an_older_caramos_ota(self) -> None:
        """The packages in the cache can be older than the same cure in caramos-ota. Its boot update then has the default
        dependencies and comes after NetworkManager. It waits for this unit and has not begun, so nothing of a shutdown waits
        for it. That holds as long as this unit is before it and never after one of its units."""
        unit = self.unit(RESUME)
        self.assertIn("caramos-ota-boot-update.service", unit["Before"])
        others = {word for key, words in unit.items() if key != "Before" for word in words if "caramos-ota" in word}
        self.assertEqual(others, set())

    def test_both_let_the_running_apt_end(self) -> None:
        """And "Để sau" is no failed unit."""
        for name in ("caramos-convert.service", RESUME):
            unit = self.unit(name)
            self.assertEqual((unit["KillMode"], unit["TimeoutStopSec"]), (["mixed"], ["15min"]))
            self.assertEqual(unit["SuccessExitStatus"], ["3", "4", "5", "6"])

    def test_systemd_understands_them(self) -> None:
        """Only the units: that their program is there is a matter of the package (test_package)."""
        with tempfile.TemporaryDirectory(prefix="caramos-convert-units-") as folder:
            paths = []
            for name in ("caramos-convert.service", RESUME):
                path = Path(folder) / name
                path.write_text((UNITS / name).read_text(encoding="utf-8").replace("/usr/lib/caramos-convert/engine", "/bin/true"),
                                encoding="utf-8")
                paths.append(str(path))
            result = subprocess.run(["systemd-analyze", "verify", "--man=no", *paths], capture_output=True, text=True,
                                    check=False, env={**os.environ, "SYSTEMD_UNIT_PATH": f"{folder}:"})
            said = [line for line in result.stderr.splitlines() if "caramos-convert" in line]
            self.assertEqual((result.stdout, said), ("", []))


# The cases of packages/caramos-ota/tests/test_boot_guard.py, with this unit: `systemctl list-jobs --after --full
# --no-legend --plain` on a computer stuck in its start (systemd 255). Under each job: the jobs ordered after it.
STUCK_JOBS = f"""\
175 fcitx5-lotus-server@caram.service                                       start waiting
166 plymouth-quit-wait.service                                              start waiting
└─  \twaiting for job 2 (multi-user.target/start)                            -     -
1   graphical.target                                                        start waiting
162 systemd-user-sessions.service                                           start waiting
└─  \twaiting for job 2 (multi-user.target/start)                            -     -
└─  \twaiting for job 183 (lightdm.service/start)                            -     -
2   multi-user.target                                                       start waiting
└─  \twaiting for job 1 (graphical.target/start)                             -     -
└─  \twaiting for job 175 (fcitx5-lotus-server@caram.service/start)          -     -
163 {RESUME}                                         start running
└─  \twaiting for job 2 (multi-user.target/start)                            -     -
└─  \twaiting for job 162 (systemd-user-sessions.service/start)              -     -
└─  \twaiting for job 183 (lightdm.service/start)                            -     -
183 lightdm.service                                                         start waiting
└─  \twaiting for job 1 (graphical.target/start)                             -     -
42  apt-daily.service                                                       start waiting
"""
LOTUS = "fcitx5-lotus-server@caram.service"
LOTUS_ENABLE = ["systemctl", "enable", "--now", LOTUS]


class GuardTests(unittest.TestCase):
    def guard(self, processes: dict[int, tuple[list[str], float]]) -> tuple[BootGuard, unittest.mock.Mock]:
        kill = unittest.mock.Mock()
        self.said: list[str] = []
        return BootGuard(self.said.append, pids=lambda: list(processes), argv=lambda pid: processes[pid][0],
                         age=lambda pid: processes[pid][1], jobs=lambda: STUCK_JOBS, kill=kill), kill

    def test_guard_is_the_same_code(self) -> None:
        """caramos-ota may not be there yet, so this package has a copy of its guard. Only the unit's name and the
        docstring differ; a change there comes here too."""
        def code(path: Path) -> str:
            lines = path.read_text(encoding="utf-8").splitlines()
            docstring = ast.parse("\n".join(lines)).body[0]
            return "\n".join(lines[docstring.end_lineno:]).replace(f'UNIT = "{self.name(path)}"', "UNIT = …")

        self.assertEqual((boot_guard.UNIT, self.name(OTAS_GUARD)), (RESUME, "caramos-ota-boot-update.service"))
        self.assertEqual(code(Path(boot_guard.__file__)), code(OTAS_GUARD))

    def name(self, path: Path) -> str:
        return path.read_text(encoding="utf-8").partition('\nUNIT = "')[2].partition('"')[0]

    def test_waiting_systemctl_is_let_go(self) -> None:
        """Lotus's server, whose unit was ordered after multi-user.target until September 2026: started by a package's
        script, it would wait for this unit, which waits for the script. Its job runs when the start goes on."""
        guard, kill = self.guard({1523: (["/bin/sh", "/var/lib/dpkg/info/x.postinst"], 90.0), 1524: (LOTUS_ENABLE, 25.0)})
        self.assertEqual(guard.check(), [1524])
        kill.assert_called_once_with(1524, signal.SIGTERM)
        self.assertIn(LOTUS, self.said[0])
        self.assertEqual(guard.check(), [])
        kill.assert_called_once()

    def test_other_systemctls_are_left_alone(self) -> None:
        for processes in ({1524: (LOTUS_ENABLE, 3.0)}, {7: (["systemctl", "start", "apt-daily.service"], 600.0)},
                          {8: (["systemctl", "restart", "veyon.service"], 600.0)}):
            guard, kill = self.guard(processes)
            self.assertEqual(guard.check(), [])
            kill.assert_not_called()

    def test_who_waits_for_whom(self) -> None:
        self.assertEqual(waiting_units(LOTUS_ENABLE), [LOTUS])
        self.assertEqual(waiting_units(["systemctl", "--no-block", "reboot"]), [])
        units, waits = parse_jobs(STUCK_JOBS)
        self.assertTrue(waits_for(LOTUS, RESUME, units, waits))
        self.assertTrue(waits_for("lightdm.service", RESUME, units, waits))
        self.assertFalse(waits_for("apt-daily.service", RESUME, units, waits))

    def test_watches_in_a_thread(self) -> None:
        guard, kill = self.guard({1524: (LOTUS_ENABLE, 25.0)})
        guard.watch(interval=0.01)
        end = time.monotonic() + 10
        while not kill.called and time.monotonic() < end:
            time.sleep(0.01)
        guard.stop()
        kill.assert_called_once_with(1524, signal.SIGTERM)


if __name__ == "__main__":
    unittest.main()
