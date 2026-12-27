"""steps.py and finish.py: the upgrade itself with the real apt and dpkg, on a computer in a folder, and what is looked at
afterwards. One computer is upgraded for all tests; each test has a copy of it."""

from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aptrepo import workshop
from caramos17 import FOREIGN, KERNEL, PPA, UBUNTU, Caramos17
from fakepkg import make_deb

from caramos_upgrade import finish, sources, steps
from caramos_upgrade.view import OUR_FILES


class StepsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-steps-")))
        self.machine = Caramos17(self.tmp / "one").whole()

    def scripted(self, postinst: str) -> None:
        """An app of the person's comes in a version whose script does this."""
        deb = make_deb(self.tmp, "app", version="2", postinst=f"#!/bin/sh\n{postinst}\n")
        self.machine.installed("app")
        self.machine.new[UBUNTU].add("app", "2", deb=deb)
        self.machine.publish()

    def test_everything(self) -> None:
        self.machine.source("mine.list", f"deb [trusted=yes] https://who:secret@{FOREIGN.partition('://')[2]} noble main\n")
        task = self.machine.task()
        said = self.machine.upgrade(task)
        self.assertEqual(said["code"], "", said["log"])
        self.assertEqual(self.machine.view().versions()["caramos-ota"], "2.0.0")
        self.assertEqual(finish_look(self.machine, task), [])
        folder = self.machine.root / "etc/apt/sources.list.d"
        self.assertIn("resolute", (folder / "mine.list").read_text(encoding="utf-8"))
        self.assertNotIn("secret", said["log"])
        for name in OUR_FILES:
            self.assertEqual((folder / name).read_text(encoding="utf-8"),
                             (self.machine.root / "usr/share/caramos-upgrade/apt" / name).read_text(encoding="utf-8"))
        self.assertEqual(list(folder.glob("*.caramos-new")), [])
        # Once more, as after a cut: nothing is left to do, and nothing goes wrong.
        self.assertEqual(self.machine.upgrade(task)["code"], "")
        self.assertEqual(finish_look(self.machine, task), [])

    def test_a_source_on_a_disk_of_this_computer(self) -> None:
        self.machine.on_a_disk("tool")
        said = self.machine.upgrade(self.machine.task())
        self.assertEqual(said["code"], "", said["log"])
        self.assertEqual(self.machine.view().versions()["tool"], "2")

    def test_a_script_that_works_the_second_time(self) -> None:
        self.scripted("[ -e $DPKG_ROOT/etc/once ] || { : > $DPKG_ROOT/etc/once; exit 3; }")
        said = self.machine.upgrade(self.machine.task())
        self.assertEqual(said["code"], "", said["log"])
        self.assertIn("repair number 1", said["log"])

    def test_the_bar_moves_in_a_repair_and_never_goes_back(self) -> None:
        view, codes = mock.MagicMock(), iter([1, 100, 0, 0])
        view.takes.return_value, view.torn.return_value = (), []
        view.in_the_files.return_value = {"a"}

        def run(_command, _environment, bar=None, **_more):
            for percent in (0, 40, 80):
                bar(percent)
            return subprocess.CompletedProcess([], next(codes), "")

        def dpkg(_root, _args, bar, packages):
            self.assertEqual(packages, 2)
            bar(60)

        view.states.return_value = {"a": ("install", "installed"), "b": ("install", "unpacked"), "c": ("install", "half-configured")}
        for repair, wanted in ((True, [15, 25, 35, 45, 50, 70, 90, 90, 90, 90, 90, 90, 90, 90]), (False, [0, 40, 80])):
            shown: list[int] = []
            with self.subTest(repair=repair), mock.patch.object(steps.locks, "run", run), mock.patch.object(steps.locks, "dpkg", dpkg), \
                    mock.patch.object(steps, "_without_the_loader"), mock.patch.object(steps.again, "note", return_value=[]):
                if not repair:
                    codes = iter([0])
                self.assertEqual(steps.packages(view, [], (), shown.append, repair=repair).code, "")
                self.assertEqual(shown, wanted)

    def test_the_disk_of_grub_stays_after_a_cut(self) -> None:
        """A cut while GRUB's script ran leaves it half configured, also on a disk with room. Its disk is forgotten only when
        a repair of the upgrade's own has not brought it through."""
        view = mock.MagicMock()
        view.takes.return_value, view.torn.return_value = (), []
        view.in_the_files.return_value = {"a"}
        view.states.return_value = {"grub-pc": ("install", "half-configured")}
        for repair, codes, forgotten in ((True, [0, 0], 0), (True, [1, 1, 0, 0], 1), (False, [1, 0, 0], 1)):
            answers = iter(codes)
            with self.subTest(repair=repair, codes=codes), \
                    mock.patch.object(steps.locks, "run", lambda *_a, **_k: subprocess.CompletedProcess([], next(answers), "")), \
                    mock.patch.object(steps.locks, "dpkg"), mock.patch.object(steps.again, "note", return_value=[]), \
                    mock.patch.object(steps, "_debconf", return_value="") as debconf:
                self.assertEqual(steps.packages(view, [], (), lambda _percent: None, repair=repair).code, "")
                self.assertEqual([call.args[1] for call in debconf.call_args_list], [f"RESET {steps.LOADER_PLACES[0]}"] * forgotten)

    def test_a_script_that_never_works(self) -> None:
        """The sources stay those of the packages that are there: they are switched after the packages, and not before."""
        mine = self.machine.source("mine.list", f"deb [trusted=yes] {FOREIGN} noble main\n")
        self.scripted("echo it says no >&2; exit 3")
        said = self.machine.upgrade(self.machine.task())
        self.assertEqual(said["code"], "apt")
        self.assertIn("noble", mine.read_text(encoding="utf-8"))
        self.assertIn("noble", (self.machine.root / "etc/apt/sources.list.d/fcitx5-lotus.list").read_text(encoding="utf-8"))
        self.assertIn("app", said["detail"])
        self.assertIn("it says no", said["log"])

    def test_a_recommended_package_survives_a_cut(self) -> None:
        """The power went after the new version was there and before what it recommends came: apt does not ask again."""
        self.machine.installed("tool")
        self.machine.new[UBUNTU].add("tool", "2", recommends="helper")
        self.machine.new[UBUNTU].add("helper")
        self.machine.publish()
        task = self.machine.task()
        self.assertIn("helper", task.before.added)
        self.assertEqual(self.machine.upgrade(task)["code"], "")
        self.machine.forget("helper")
        self.assertNotIn("helper", self.machine.view().versions())
        self.scripted("[ -e $DPKG_ROOT/etc/once ] || { : > $DPKG_ROOT/etc/once; exit 3; }")
        fetched = self.machine.task()
        self.assertNotIn("helper", fetched.before.added)
        said = self.machine.upgrade(task)
        self.assertEqual(said["code"], "", said["log"])
        self.assertIn("helper", self.machine.view().versions(), said["log"])
        extended = (self.machine.root / "var/lib/apt/extended_states").read_text(encoding="utf-8")
        self.assertRegex(extended, r"Package: helper\nArchitecture: \w+\nAuto-Installed: 1")
        self.assertEqual(finish_look(self.machine, task), [])

    def test_a_cut_before_apt_has_read_the_files(self) -> None:
        """The list of the files is written and apt has not read it yet: for apt the list is empty then, and no try would ever get
        further. The same when the disk is full in the middle of the list."""
        task, run = self.machine.task(), steps.UpgradeView._run
        view = self.machine.view()

        def cut(self, command, *more):
            if command[-1] == "update":
                raise KeyboardInterrupt
            return run(self, command, *more)

        with mock.patch.dict(os.environ, self.machine.environment()), mock.patch.object(steps.UpgradeView, "_run", cut), \
                self.assertRaises(KeyboardInterrupt):
            view.only_the_files()
        self.assertTrue((view.work / "here/Packages").exists())
        said = self.machine.upgrade(task, repair=True)
        self.assertEqual(said["code"], "", said["log"])
        self.assertNotIn("repair number 1", said["log"])
        self.assertEqual(finish_look(self.machine, task), [])

    def test_what_went_does_not_come_back_after_a_cut(self) -> None:
        """The driver is gone, and what recommends it is still the old one. With the lists of the whole release apt wants the
        driver again, which nobody has downloaded, and no start would ever get further."""
        task = self.machine.wants_what_goes()
        self.machine.forget("driver")
        said = self.machine.upgrade(task, repair=True)
        self.assertEqual(said["code"], "", said["log"])
        self.assertNotIn("repair number 1", said["log"])
        versions = self.machine.view().versions()
        self.assertEqual((versions["app"], "driver" in versions), ("2", False))
        self.assertEqual(finish_look(self.machine, task), [])

    LIB, SHARED = "/usr/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu/libmpi.so.40"

    def clash(self, old: str = "libopenmpi3t64", new: str = "libopenmpi40", program: str = "prog", shared: str = SHARED) -> None:
        """Octave's library of MPI: the new one has a file of the old one and does not say that it replaces it."""
        own = f"{self.LIB}/{old}.so"
        self.machine.write(shared, "old")
        self.machine.write(own, "old")
        self.machine.installed(old)
        self.machine.write(f"/var/lib/dpkg/info/{old}.list", f"/.\n/usr\n/usr/lib\n{self.LIB}\n{shared}\n{own}\n")
        self.machine.installed(program, depends=f"{old} (>= 1)")
        ubuntu = self.machine.new[UBUNTU]
        ubuntu.add(new, "1", deb=make_deb(self.tmp, new, {shared: "new"}))
        ubuntu.add(program, "2", depends=new, deb=make_deb(self.tmp, program, version="2", depends=new))
        self.machine.publish()

    def content(self, path: str) -> str:
        return (self.machine.root / path.lstrip("/")).read_text(encoding="utf-8")

    def is_of_the_new_one(self, task) -> None:
        view, dpkg = self.machine.view(), ["fakeroot", "dpkg", f"--root={self.machine.root}", "--force-not-root"]
        self.assertEqual(self.content(self.SHARED), "new")
        self.assertEqual(view.owners(self.SHARED), {"libopenmpi40"})
        self.assertEqual((view.versions()["prog"], view.states()["libopenmpi40"][1]), ("2", "installed"))
        self.assertEqual(finish_look(self.machine, task), [])
        # Whoever takes the old one away later, with its settings too, does not take the file along.
        done = subprocess.run([*dpkg, "--purge", "libopenmpi3t64"], env=self.machine.environment(), capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse((self.machine.root / f"{self.LIB}/libopenmpi3t64.so".lstrip("/")).exists())
        self.assertEqual(self.content(self.SHARED), "new")

    def test_two_packages_with_one_file(self) -> None:
        self.clash()
        task = self.machine.task()
        said = self.machine.upgrade(task)
        self.assertEqual(said["code"], "", said["log"])
        self.assertNotIn("repair number", said["log"])
        self.is_of_the_new_one(task)

    def test_two_packages_with_one_file_and_a_cut(self) -> None:
        """The power goes before apt begins, or while dpkg puts the files of the new library in their places: it is half there then,
        and the file still stands in the list of the old one."""
        self.clash()
        task, one = self.machine.task(), self.machine
        for case in ("before-apt", "torn"):
            with self.subTest(case):
                self.machine = one.twin(self.tmp / case)
                if case == "torn":
                    self.machine.installed("libopenmpi40", status="install reinstreq half-installed", architecture="all")
                    self.machine.write(self.SHARED, "")
                else:
                    with self.assertRaises(AssertionError):
                        self.machine.upgrade(task, CARAMOS_CONVERT_CUT=case)
                said = self.machine.upgrade(task, repair=True)
                self.assertEqual(said["code"], "", said["log"])
                self.assertNotIn("repair number 1", said["log"])
                self.assertNotIn("error processing archive", said["log"])
                self.is_of_the_new_one(task)

    def test_a_clash_that_nobody_knows_beside_one_that_is_known(self) -> None:
        """dpkg goes on over both, and the trial run stops all the same: MySQL is not in the table on purpose. After a cut in
        the upgrade itself everything is in its place."""
        self.clash()
        self.clash("mysql-client-core-8.0", "mysql-server-core", "tool", f"{self.LIB}/libother.so.1")
        task = self.machine.task()
        other = self.machine.twin(self.tmp / "other")
        said = self.machine.upgrade(task)
        self.assertEqual(said["code"], "apt", said["log"])
        self.assertIn("also in package mysql-client-core-8.0", said["detail"])
        self.assertNotIn("libopenmpi", said["detail"])
        said = other.upgrade(task, repair=True)
        self.assertEqual(said["code"], "", said["log"])

    def test_a_clash_over_a_file_that_dpkg_does_not_find(self) -> None:
        """dpkg reads its question for `[id].js` as a pattern, and cuts a long path off in what it says. Nobody knows then whose the file
        is, and the trial run stops for that as well."""
        self.clash()
        long = f"{self.LIB}/{'a' * 120}/{'b' * 120}/c.js"
        for number, path in enumerate((f"{self.LIB}/[id].js", long)):
            with self.subTest(path):
                self.machine = (before := self.machine).twin(self.tmp / f"path{number}")
                self.clash("node-old", "node-new", "tool", path)
                said, self.machine = self.machine.upgrade(self.machine.task()), before
                self.assertEqual(said["code"], "apt", said["log"])
                self.assertIn("also in package node-old", said["detail"])

    def test_a_computer_without_the_two_packages(self) -> None:
        """The same commands with the same settings as without the table, also when only one of the two is there."""
        ubuntu = self.machine.new[UBUNTU]
        self.machine.installed("prog")
        ubuntu.add("libopenmpi40", "1")
        ubuntu.add("prog", "2", depends="libopenmpi40")
        self.machine.installed("python3-paraview")
        self.machine.publish()
        seen: dict[str, list[str]] = {}
        run, dpkg, look = steps.locks.run, steps.locks.dpkg, steps.UpgradeView._run
        for case, table in (("with", steps.CLASHES), ("without", frozenset())):
            other = self.machine.twin(self.tmp / case)
            calls = seen.setdefault(case, [])
            config = other.view().work / "apt.conf"

            def note(command) -> None:
                calls.append(f"{command} {config.read_text(encoding='utf-8')}".replace(str(self.tmp / case), ""))

            with mock.patch.object(steps, "CLASHES", table), mock.patch.dict(os.environ, other.environment()), \
                    mock.patch.object(steps.locks, "run", lambda command, *a, **k: note(command) or run(command, *a, **k)), \
                    mock.patch.object(steps.locks, "dpkg", lambda root, args, *a, **k: note(args) or dpkg(root, args, *a, **k)):
                task = other.task()
                with mock.patch.object(steps.UpgradeView, "_run", lambda self, command, *a: note(command) or look(self, command, *a)):
                    for repair in (False, True):
                        self.assertEqual(steps.packages(other.view(), task.names, task.before.removals, lambda _: None,
                                                        repair=repair, added=task.before.added), steps.Outcome())
        self.assertEqual(seen["with"], seen["without"])
        self.assertGreater(len(seen["with"]), 3)
        self.assertNotIn(steps.OVERWRITE, str(seen["with"]))

    def test_a_repair_that_takes_too_much_is_no_dead_end(self) -> None:
        """apt alone would put the state right by taking a program away. With the whole plan it finds what mends it."""
        self.machine.installed("tool")
        self.machine.new[UBUNTU].add("tool", "2", depends="helper")
        self.machine.new[UBUNTU].add("helper")
        self.machine.publish()
        task = self.machine.task()
        self.machine.forget("tool")
        self.machine.installed("tool", "2", depends="helper")
        with mock.patch.object(steps.UpgradeView, "repair_command", lambda view: ["apt-get", *view._here(), "remove", "-y", "tool"]):
            view = self.machine.view()
            with mock.patch.dict(os.environ, self.machine.environment()):
                done = steps.packages(view, task.names, task.before.removals, lambda _percent: None, repair=True, added=task.before.added)
        self.assertEqual(done.code, "", done.detail)
        versions = self.machine.view().versions()
        self.assertEqual((versions["tool"], "helper" in versions), ("2", True))

    def test_a_package_that_was_cut_in_two_is_unpacked_once_more(self) -> None:
        """dpkg has noted the new version already, but not all of its files are there: for apt nothing is left to do."""
        task = self.machine.task()
        self.machine.installed("fcitx5", "5.1.19", status="install reinstreq half-installed", fields="Installed-Size: 1\n")
        said = self.machine.upgrade(task, repair=True)
        self.assertEqual(said["code"], "", said["log"])
        self.assertNotIn("repair number 1", said["log"])
        self.assertEqual(self.machine.view().states()["fcitx5"][1], "installed")

    def test_a_torn_package_that_waits_for_another_one(self) -> None:
        """dpkg refuses python3-minimal until python3.14-minimal is configured, and the power can tear both."""
        view, calls = mock.MagicMock(), []
        view.torn.side_effect = [["one.deb", "two.deb"], ["two.deb"], []]
        with mock.patch.object(steps.locks, "dpkg", lambda _root, words: calls.append(words)):
            steps._whole_again(view)
        self.assertEqual(calls, [["--unpack", "one.deb", "two.deb"], ["--configure", "-a"], ["--unpack", "two.deb"], ["--configure", "-a"]])

    def test_what_took_the_place_of_another_package_stays(self) -> None:
        """apt hands the wish of the person on, from the empty package with the old name to the one that is new. Without that
        `apt autoremove` takes the network symbol of the panel away."""
        self.machine.installed("network-manager-gnome", "2", depends="network-manager-applet", fields="Section: universe/oldlibs\n")
        self.machine.installed("network-manager-applet", "2")
        self.machine.installed("helper", "2")
        view = self.machine.view()
        view.point_at_target()
        with mock.patch.dict(os.environ, self.machine.environment()):
            steps._nobody_asked(view, [], ["network-manager-applet", "helper"], {**os.environ, **view.environment()})
        extended = (self.machine.root / "var/lib/apt/extended_states").read_text(encoding="utf-8")
        self.assertIn("Package: helper\n", extended)
        self.assertNotIn("network-manager-applet", extended)

    def test_the_rest_goes_after_a_cut(self) -> None:
        """The same, and the power went before the driver was taken away."""
        task = self.machine.wants_what_goes()
        said = self.machine.upgrade(task, repair=True)
        self.assertEqual(said["code"], "", said["log"])
        versions = self.machine.view().versions()
        self.assertEqual((versions["app"], "driver" in versions), ("2", False))

    def test_a_repair_takes_nothing_else_away(self) -> None:
        """apt would put things right by removing a program that the person has read nothing about."""
        task = self.machine.task()
        self.machine.installed("tool", depends="nowhere")
        said = self.machine.upgrade(task)
        self.assertEqual(said["code"], "apt")
        self.assertIn("it would take away tool", said["log"])
        self.assertIn("tool", self.machine.view().versions())
        task.before.removals = ["tool"]
        said = self.machine.upgrade(task)
        self.assertEqual(said["code"], "", said["log"])
        self.assertNotIn("tool", self.machine.view().versions())

    def test_nothing_is_purged(self) -> None:
        """A program that goes keeps its settings, also where the computer's own apt is told to purge. The script of
        Dropbox stops in a purge on 26.04 (it calls apt-key), and the upgrade would end there."""
        task = self.machine.task()
        settings = self.machine.root / "etc/apt/apt.conf.d/99mine"
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text('APT::Get::Purge "true";\n', encoding="utf-8")
        self.machine.installed("tool", depends="nowhere")
        script = self.machine.root / "var/lib/dpkg/info/tool.postrm"
        script.write_text('#!/bin/sh\n[ "$1" != purge ] || exit 1\n', encoding="utf-8")
        script.chmod(0o755)
        task.before.removals = ["tool"]
        said = self.machine.upgrade(task)
        self.assertEqual(said["code"], "", said["log"])
        status = (self.machine.root / "var/lib/dpkg/status").read_text(encoding="utf-8")
        self.assertIn("Package: tool\nStatus: deinstall ok config-files", status)

    def test_full(self) -> None:
        self.scripted("echo 'cannot write: No space left on device' >&2; exit 3")
        said = self.machine.upgrade(self.machine.task())
        self.assertEqual(said["code"], "room")
        self.assertNotIn("repair", said["log"])

    def test_the_boot(self) -> None:
        """What Mint's tool lets pass."""
        task = self.machine.task()
        for fails, code in (("update-initramfs", "initrd"), ("update-grub", "grub"), ("full", "room"), ("", "")):
            with self.subTest(fails=fails):
                said = self.machine.upgrade(task, BOOT_FAILS=fails)
                self.assertEqual(said["code"], code, said["log"])
                if code in ("initrd", "grub"):
                    self.assertEqual(said["detail"], f"{fails} says no")

    def test_the_disk_is_another_one(self) -> None:
        """grub-multi-install and grub-pc end with 1 when the disk that they have written down is not there. Those that are
        there stay."""
        for path in ("dev/vda", "dev/disk/by-id/ata-new-part1"):
            self.machine.write(f"/{path}", "")
        for name, there, afterwards in (("grub-efi", "/dev/disk/by-id/ata-old-part1", ""),
                                        ("grub-efi", "/dev/disk/by-id/ata-new-part1, /dev/disk/by-id/ata-old-part1",
                                         "/dev/disk/by-id/ata-new-part1\n"),
                                        ("grub-efi", "/dev/disk/by-id/ata-new-part1", None), ("grub-pc", "/dev/sda", ""),
                                        ("grub-pc", "/dev/vda", None), ("grub-pc", "", None)):
            with self.subTest(name=name, there=there):
                file = self.machine.write(f"/var/cache/debconf/{name}", there)
                with mock.patch.dict("os.environ", self.machine.environment()):
                    steps.forget_lost_disks(self.machine.root)
                self.assertEqual(file.read_text(encoding="utf-8"), there if afterwards is None else afterwards)

    def test_the_disk_is_looked_at_first(self) -> None:
        file = self.machine.write("/var/cache/debconf/grub-pc", "/dev/sda")
        self.scripted("[ ! -s $DPKG_ROOT/var/cache/debconf/grub-pc ]")
        said = self.machine.upgrade(self.machine.task())
        self.assertEqual((said["code"], file.read_text(encoding="utf-8")), ("", ""), said["log"])
        self.assertNotIn("repair", said["log"])

    def test_what_had_to_go_is_gone_before_the_cut(self) -> None:
        """An old driver goes by its name, and the new release has no package of that name: apt knew nothing of it any more and
        did nothing at all, at every try."""
        self.machine.installed("old-driver")
        task = self.machine.task()
        task = dataclasses.replace(task, names=[*task.names, "old-driver-"])
        status = self.machine.root / "var/lib/dpkg/status"
        status.write_text("\n\n".join(one for one in status.read_text(encoding="utf-8").split("\n\n") if "Package: old-driver\n" not in f"{one}\n"),
                          encoding="utf-8")
        self.assertNotIn("old-driver", self.machine.view().states())
        said = self.machine.upgrade(task)
        self.assertEqual(said["code"], "", said["log"])
        self.assertNotIn("repair", said["log"])

    def test_what_a_script_wrote_shortly_before_the_cut(self) -> None:
        """dpkg says that the package is there, and the file has nothing but zeros. dpkg's log can break off before that. What was
        done long before is not done again, and neither is anything without a cut."""
        postinst = 'echo "$DPKG_MAINTSCRIPT_NAME $1 $DEBCONF_RECONFIGURE" >> "$DPKG_ROOT/etc/$DPKG_MAINTSCRIPT_PACKAGE.times"; echo right > "$DPKG_ROOT/etc/$DPKG_MAINTSCRIPT_PACKAGE.made"'
        for name in ("app", "old", "tail"):
            self.machine.installed(name)
            self.machine.new[UBUNTU].add(name, "2", deb=make_deb(self.tmp, name, version="2", postinst=f"#!/bin/sh\n{postinst}\n"))
        self.machine.publish()
        task, etc = self.machine.task(), self.machine.root / "etc"
        self.assertEqual(self.machine.upgrade(task)["code"], "")
        self.assertEqual((etc / "app.times").read_text(encoding="utf-8"), once := "postinst configure \n")
        for name in ("app", "tail"):
            (etc / f"{name}.made").write_bytes(bytes(6))
        self.machine.write("/var/log/dpkg.log", "2026-12-25 16:40:00 status installed old:amd64 2\n2026-12-25 16:48:10 status unpacked tail:amd64 2\n"
                           "2026-12-25 16:48:30 status installed app:amd64 2\n2026-12-25 16:48:38 status installed gone:all 1\n\0\0\0")
        said = self.machine.upgrade(task, repair=True)
        self.assertEqual(said["code"], "", said["log"])
        self.assertEqual({name: (etc / f"{name}.made").read_text(encoding="utf-8") for name in ("app", "tail")}, dict.fromkeys(("app", "tail"), "right\n"))
        self.assertEqual([(etc / f"{name}.times").read_text(encoding="utf-8") for name in ("app", "tail", "old")], [once * 2, once * 2, once])
        self.assertFalse((self.machine.view().work / "scripts-again").exists())

    def test_a_script_without_a_first_line(self) -> None:
        """libxapp1 has one. dpkg runs it, and Python alone says "Exec format error": the whole upgrade ended there. A file with
        nothing but zeros is a line in the log."""
        script, made = self.tmp / "x.postinst", self.tmp / "made"
        script.write_text(f'echo "$1 $2" > {made}\n', encoding="utf-8")
        script.chmod(0o755)
        self.assertEqual(steps.locks.run([*steps.again.CALL, str(script), "configure", "2"], dict(os.environ)).returncode, 0)
        self.assertEqual(made.read_text(encoding="utf-8"), "configure 2\n")
        script.write_bytes(bytes(100))
        with self.assertLogs("caramos_convert", "WARNING"):
            self.assertNotEqual(steps.locks.run([*steps.again.CALL, str(script), "configure", "2"], dict(os.environ)).returncode, 0)

    def test_a_second_cut_forgets_nothing(self) -> None:
        self.machine.write("/var/log/dpkg.log", "2026-12-25 16:48:30 status installed app:amd64 2\n")
        self.machine.installed("app")
        self.machine.installed("tool")
        view = self.machine.view()
        view.work.mkdir(parents=True, exist_ok=True)
        self.assertEqual(steps.again.note(view), ["app"])
        self.machine.write("/var/log/dpkg.log", "2026-12-25 16:48:30 status installed app:amd64 2\n2026-12-25 16:58:30 status installed tool:all 2\n")
        self.assertEqual(steps.again.note(view), ["app", "tool"])

    def test_no_partition_for_uefi(self) -> None:
        """grub-multi-install asks whether that is right, and with nobody there to answer the package ends with 1 each time. In the
        trial run it does not: a stand-in takes the place of that program."""
        self.scripted('[ "$(tr "\\n" " " < $DPKG_ROOT/var/cache/debconf/grub-efi.empty)" = "true seen true " ]')
        said = self.machine.upgrade(self.machine.task())
        self.assertEqual(said["code"], "", said["log"])
        self.assertNotIn("repair", said["log"])

    def test_a_disk_that_takes_no_loader(self) -> None:
        """It is there, and grub-install fails on it: the package ends with 1 each time while it has the name of the disk."""
        self.machine.write("/dev/vda", "")
        self.machine.write("/var/cache/debconf/grub-pc", "/dev/vda")
        deb = make_deb(self.tmp, "grub-pc", version="2", postinst="#!/bin/sh\n[ ! -s $DPKG_ROOT/var/cache/debconf/grub-pc ]\n")
        self.machine.installed("grub-pc")
        self.machine.new[UBUNTU].add("grub-pc", "2", deb=deb)
        self.machine.publish()
        said = self.machine.upgrade(self.machine.task())
        self.assertEqual(said["code"], "", said["log"])

    def test_a_disk_that_only_waits(self) -> None:
        """grub-pc is not at fault when the script of a package fails that it needs: GRUB on the disk has to go on being
        updated."""
        self.machine.write("/dev/vda", "")
        disk = self.machine.write("/var/cache/debconf/grub-pc", "/dev/vda")
        self.scripted("[ -e $DPKG_ROOT/etc/once ] || { : > $DPKG_ROOT/etc/once; exit 3; }")
        self.machine.installed("grub-pc")
        self.machine.new[UBUNTU].add("grub-pc", "2", deb=make_deb(self.tmp, "grub-pc", version="2", depends="app (>= 2)"))
        self.machine.publish()
        said = self.machine.upgrade(self.machine.task())
        self.assertEqual(said["code"], "", said["log"])
        self.assertIn("repair number 1", said["log"])
        self.assertEqual(self.machine.view().versions()["grub-pc"], "2")
        self.assertEqual(disk.read_text(encoding="utf-8"), "/dev/vda")
        self.assertNotIn("GRUB cannot be written", said["log"])

    def test_our_repository_in_another_file(self) -> None:
        """Nothing in it but the suite would be mapped, and the computer's own `apt update` would fail for ever."""
        mine = self.machine.source("mine.list", "deb [trusted=yes] https://fcitx5-lotus.pages.dev/apt/noble noble main\n")
        steps.switch_sources(self.machine.root, [])
        self.assertRegex(mine.read_text(encoding="utf-8"), "^# deb ")

    def test_a_source_at_its_new_address(self) -> None:
        """What the look has tried is what is written, and nothing else is."""
        old, new = next(iter(sources.MOVED.items()))
        mine = self.machine.source("mine.list", f"deb {old}/ ./\n")
        steps.switch_sources(self.machine.root, [])
        self.assertEqual(mine.read_text(encoding="utf-8"), f"deb {old}/ ./\n")
        steps.switch_sources(self.machine.root, [], {old: new})
        self.assertEqual(mine.read_text(encoding="utf-8"), f"deb {new}/ ./\n")

    def test_no_kernel(self) -> None:
        self.assertEqual(steps.new_kernel(self.machine.root), "")
        self.assertEqual(steps.boot(self.machine.root).code, "initrd")

    def test_the_newest_kernel_of_all_lists(self) -> None:
        def answer(command, **_):
            self.assertIn("linux-image-generic*", command)
            return subprocess.CompletedProcess(command, 0, "linux-image-7.0.0-56-generic, linux-firmware\n\n"
                                               "linux-image-7.10.0-3-generic, linux-firmware\nlinux-image-7.3.0-23-generic\n")

        with mock.patch.object(steps.subprocess, "run", answer):
            self.assertEqual(steps.new_kernel(self.machine.root), "7.10.0-3-generic")

    def test_sources(self) -> None:
        folder = self.machine.root / "etc/apt/sources.list.d"
        private = self.machine.source("mine.list", "deb https://who:secret@a.example.org noble main\ndeb https://b.example.org noble main\n")
        private.chmod(0o600)
        (folder / "caramos-ppa.sources").write_text(
            (folder / "caramos-ppa.sources").read_text(encoding="utf-8") + "# mine\n", encoding="utf-8")
        (folder / "fcitx5-lotus.list").unlink()
        steps.switch_sources(self.machine.root, ["https://b.example.org"])
        self.assertEqual(private.read_text(encoding="utf-8"),
                         "deb https://who:secret@a.example.org resolute main\n# deb https://b.example.org resolute main\n")
        self.assertEqual(private.stat().st_mode & 0o777, 0o600)
        self.assertEqual(finish._sources(self.machine.root), [])
        before = {path: path.stat().st_mtime_ns for path in folder.iterdir()}
        steps.switch_sources(self.machine.root, ["https://b.example.org"])
        self.assertEqual({path: path.stat().st_mtime_ns for path in folder.iterdir()}, before)


def finish_look(machine: Caramos17, task) -> list[str]:
    with mock.patch.dict("os.environ", machine.environment()):
        return finish.look(machine.view(), task.before)


class FinishTests(unittest.TestCase):
    """Each thing that can be wrong, on a computer where all is well otherwise."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.first = Caramos17(workshop() / "finish").whole()
        cls.first.installed("app")
        cls.first.new[UBUNTU].add("app", "2")
        cls.first.publish()
        cls.task = cls.first.task()
        said = cls.first.upgrade(cls.task)
        assert not said["code"], said

    def setUp(self) -> None:
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-finish-")))
        self.machine = self.first.twin(tmp / "one")
        self.root = self.machine.root

    def look(self) -> list[str]:
        return finish_look(self.machine, self.task)

    def test_a_card_without_a_driver(self) -> None:
        """NVIDIA's ready-made module that did not come, and a Wi-Fi card that the new kernel does not know."""
        cards = [["picture", "nvidia", "pci:v000010DEd00001C8Dsv00001043sd000015E0bc03sc02i00"],
                 ["network", "wl", "pci:v000014E4d000043A0sv0000106Bsd00000117bc02sc80i00"]]
        with mock.patch.object(self.task.before, "cards", cards):
            self.assertEqual(self.look(), ["network wl", "picture nvidia"])

    def test_well(self) -> None:
        self.assertEqual(self.look(), [])

    def test_a_package_is_half_there(self) -> None:
        self.machine.installed("app", "2", status="install ok half-configured")
        self.assertIn("package app", self.look())

    def test_a_package_is_gone(self) -> None:
        self.machine.installed("app", "2", status="deinstall ok config-files")
        self.assertEqual(self.look(), ["removed app"])

    def test_a_part_of_the_desktop_is_missing(self) -> None:
        self.machine.installed("cinnamon", "27", status="deinstall ok config-files")
        found = self.look()
        self.assertIn("missing cinnamon", found)
        self.assertTrue([line for line in found if line.startswith("depends ")], found)

    def test_what_mint_wants(self) -> None:
        self.machine.installed("os-prober", "2", status="deinstall ok config-files")
        self.machine.installed("ippusbxd")
        self.assertEqual([line for line in self.look() if "removed" not in line], ["missing os-prober", "unwanted ippusbxd"])

    def test_caramos_is_the_old_one(self) -> None:
        self.machine.installed("caramos-settings-common", "1.7.0")
        self.assertTrue([line for line in self.look() if line.startswith("caramos ")])

    def test_lotus_of_the_old_release(self) -> None:
        """Decision D10: the same number for both. Only what it depends on is another."""
        self.machine.installed("fcitx5-lotus", "7.2", depends="fcitx5 (>= 5.1.7)")
        self.assertEqual(self.look(), ["typing 7.2 instead of 7.2"])

    def test_login(self) -> None:
        (self.root / "usr/sbin/lightdm").unlink()
        (self.root / "usr/bin/cinnamon-session-cinnamon").unlink()
        self.assertEqual(self.look(), ["login /usr/sbin/lightdm", "login cinnamon.desktop"])

    def test_identity(self) -> None:
        self.machine.write("/etc/os-release", 'NAME="Linux Mint"\nVERSION_CODENAME=adrien\nUBUNTU_CODENAME=noble\n')
        (self.root / "etc/linuxmint/info").unlink()
        self.assertEqual(self.look(), ["identity /etc/os-release", "identity /etc/linuxmint/info"])

    def test_settings_of_the_whole_computer(self) -> None:
        """A power cut and a script that ran once more: a Vietnamese computer came up in English, and nothing was said."""
        write, root = self.machine.write, self.root
        write("/usr/share/zoneinfo/Asia/Saigon", "TZif2\n<+07>-7\n")
        write("/usr/share/zoneinfo/Asia/Ho_Chi_Minh", "TZif3\n<+07>-7\n")
        write("/usr/share/zoneinfo/Etc/UTC", "TZif2\nUTC0\n")
        write("/etc/default/locale", 'LANG="vi_VN.UTF-8"\n')
        write("/etc/default/keyboard", 'XKBLAYOUT="us,vn"\n')
        write("/etc/hostname", "may-1\n")
        zone = root / "etc/localtime"
        zone.symlink_to("/usr/share/zoneinfo/Asia/Saigon")
        with mock.patch.object(self.task.before, "settings", finish.settings(root)):
            # The same in the form of the new release.
            zone.unlink()
            zone.symlink_to("../usr/share/zoneinfo/Asia/Ho_Chi_Minh")
            (root / "etc/default/locale").unlink()
            write("/etc/locale.conf", "LANG=vi_VN.UTF-8\nLC_PAPER=vi_VN.UTF-8\n")
            self.assertEqual(self.look(), [])
            # The installer of 1.7 wrote the short name, and caramos-settings-common writes the full one during the upgrade.
            with mock.patch.dict(self.task.before.settings, {"etc/default/locale": ["vi_VN", "", "vi_VN", "", "", ""]}):
                write("/etc/locale.conf", "LANG=vi_VN.UTF-8\nLC_TIME=vi_VN.UTF-8\n")
                self.assertEqual(self.look(), [])
                write("/etc/locale.conf", "LANG=C.UTF-8\nLC_TIME=vi_VN.UTF-8\n")
                self.assertEqual(self.look(), ["setting /etc/default/locale"])
            zone.unlink()
            zone.symlink_to("/usr/share/zoneinfo/Etc/UTC")
            write("/etc/locale.conf", '#LANG="vi_VN.UTF-8"\n')
            write("/etc/default/keyboard", 'XKBLAYOUT="us"\n')
            (root / "etc/hostname").unlink()
            self.assertEqual(self.look(), ["setting /etc/default/locale", "setting /etc/default/keyboard", "setting /etc/localtime",
                                           "setting /etc/hostname"])

    def test_sources(self) -> None:
        self.machine.source("mine.list", "deb [trusted=yes] file:/nowhere noble main\n")
        (self.root / "etc/apt/sources.list.d/caramos-ppa.sources").unlink()
        self.assertEqual([line for line in self.look() if line.startswith("source ")], ["source file:/nowhere", f"source {PPA}"])

    def test_the_computers_own_apt(self) -> None:
        """The view has sources of its own, so its apt has nothing to say about these."""
        self.machine.source("mine.list", f"deb [trusted=yes signed-by=/a.gpg] {UBUNTU} resolute main\n"
                                         f"deb [trusted=yes signed-by=/b.gpg] {UBUNTU} resolute main\n")
        found = self.look()
        self.assertTrue(found)
        self.assertEqual({" ".join(line.split()[:2]) for line in found}, {"source E:"}, found)
        self.assertIn("Conflicting values", found[0] + found[-1])
        address = "https://fcitx5-lotus.pages.dev/apt/noble"
        self.machine.source("mine.list", f"deb [trusted=yes] {address} resolute main\n")
        self.assertEqual(self.look(), [f"source {address}"])

    def test_kernel(self) -> None:
        (self.root / f"boot/initrd.img-{KERNEL}").write_text("nothing of use", encoding="utf-8")
        self.assertEqual([line.split(":")[0] for line in self.look()], [f"initrd /boot/initrd.img-{KERNEL}"])
        (self.root / f"boot/vmlinuz-{KERNEL}").unlink()
        self.assertEqual(self.look(), [f"initrd /boot/vmlinuz-{KERNEL} is not there"])

    def test_module(self) -> None:
        self.task.before.modules = {"card": ["card"], "wifi": ["wifi"]}
        self.addCleanup(setattr, self.task.before, "modules", {})
        self.assertEqual(self.look(), ["module card"])
        shutil.copy(self.root / f"usr/lib/modules/{KERNEL}/modules.dep", self.root / f"usr/lib/modules/{KERNEL}/card.ko")
        self.assertEqual(self.look(), [])

    def test_dpkg(self) -> None:
        with mock.patch.object(finish.convert_rehearse, "_audit", return_value=["old", "new"]):
            self.task.before.audit = ["old"]
            self.addCleanup(setattr, self.task.before, "audit", [])
            self.assertEqual(self.look(), ["dpkg new"])
        self.machine.write("/var/lib/dpkg/status", "nothing")
        self.assertEqual([line.split()[0] for line in self.look()], ["dpkg"])


if __name__ == "__main__":
    unittest.main()
