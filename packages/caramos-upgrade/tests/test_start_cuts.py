"""The power goes in the middle of the real upgrade: at every step of this program that writes, and in every call of dpkg, at
the first file that it puts in its place, in the middle and at the last one. After it the computer is switched on again until
somebody can log in, and it always is what it would have been without the cut: CaramOS 2 and whole, or, before the first
package, the CaramOS 1.x that it was. dpkg and apt are the real ones, and the computer is in a folder (startup.py)."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import whole
from caramos17 import UBUNTU
from fakepkg import failpoints, make_deb
from startup import LOGIN, RESTART, Computer

from caramos_upgrade import arm, journal, stages

# A package whose scripts have some commands, for a cut between two of them.
SCRIPT = """\
#!/bin/sh
set -e
folder=$DPKG_ROOT/etc/app
mkdir -p $folder
echo 2 > $folder/new
cp $folder/new $folder/$1.copy
mv $folder/new $folder/$1
rm -f $folder/$1.copy
"""


class CutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="caramos-upgrade-cuts-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.first = Computer(cls.tmp / "first").whole()
        deb = make_deb(cls.tmp, "app", {"/usr/share/app/data": "2\n"}, version="2", preinst=SCRIPT, postinst=SCRIPT, prerm=SCRIPT, postrm=SCRIPT)
        for name in ("app", "kept"):
            cls.first.installed(name)
        cls.first.new[UBUNTU].add("app", "2", deb=failpoints(deb, cls.tmp))
        cls.first.publish()
        cls.first.armed()
        cls.number = 0
        # What it is without a cut, and how much there is to cut.
        cls.good = cls.copy()
        assert cls.good.boot(kill_rename="none 0 0", kill_at="100000") == RESTART, cls.good.output()
        cls.points = {"offline": cls.good.passed()}
        cls.renames = cls.good.renames
        count = cls.good.root / "tmp/caramos-qa-count"
        cls.commands = int(count.read_text(encoding="ascii")) if count.exists() else 0
        assert cls.good.boot() == LOGIN, cls.good.output()
        cls.points["finish"] = cls.good.passed()
        assert cls.good.told()["code"] == "upgraded", cls.good.told()
        cls.end = cls.good.state()

    @classmethod
    def copy(cls) -> Computer:
        cls.number += 1
        other = cls.first.twin(cls.tmp / f"computer-{cls.number}")
        made = journal.read(other.root)
        # The files are the same ones, and the copy has other numbers for them.
        made.state = stages._state(other.view())
        journal.write(other.root, made)
        return other

    def ends_well(self, computer: Computer, starts: int = 3) -> None:
        self.assertLessEqual(computer.until_login(), starts, computer.output())
        self.assertIsNone(computer.journal(), computer.output())
        self.assertFalse((computer.root / "system-update").is_symlink())
        if computer.told()["code"] != "upgraded":
            self.assertEqual(computer.told()["code"], "interrupted", computer.output())
            self.assertFalse(computer.is_new())
            self.assertEqual(computer.view().versions(), self.first.view().versions())
            return
        self.assertEqual(whole.differences(self.end, computer.state()), [], computer.output())
        self.assertEqual(computer.told()["notes"], [])

    def cut(self, **where: str) -> None:
        computer = self.copy()
        try:
            computer.boot(**where)
            if "cut_at" not in where:
                self.assertIsNotNone(computer.journal())
                self.assertNotEqual(computer.journal().stage, journal.FINISH, "nothing was cut")
            self.ends_well(computer)
        finally:
            shutil.rmtree(computer.root.parent, ignore_errors=True)

    def test_at_every_step_of_the_upgrade(self) -> None:
        points = [(name, number) for name, times in self.points["offline"].items() for number in range(1, times + 1)]
        self.assertLessEqual({"journal", "services", "before-apt", "sources", "initrd", "grub", "restart"}, {name for name, _ in points})
        for name, number in points:
            with self.subTest(name=name, number=number):
                self.cut(cut_at=f"{name}:{number}")

    def test_at_every_step_of_the_first_start(self) -> None:
        self.assertLessEqual({"result", "to-do", "journal-removed"}, set(self.points["finish"]))
        for name, times in self.points["finish"].items():
            for number in range(1, times + 1):
                with self.subTest(name=name, number=number):
                    computer = self.copy()
                    self.assertEqual(computer.boot(), RESTART)
                    computer.boot(cut_at=f"{name}:{number}")
                    self.ends_well(computer, 2)
                    self.assertEqual(computer.told()["code"], "upgraded")
                    shutil.rmtree(computer.root.parent, ignore_errors=True)

    def dpkg(self, kind: str) -> None:
        calls = {call: times for call, times in self.renames.items() if call.startswith(kind) and times}
        self.assertTrue(calls, self.renames)
        for call, times in sorted(calls.items()):
            for number in sorted({1, (times + 1) // 2, times}):
                with self.subTest(call=call, number=number, of=times):
                    self.cut(kill_rename=f"{call} {number}")

    def test_while_dpkg_unpacks(self) -> None:
        self.dpkg("--unpack")

    def test_while_dpkg_configures(self) -> None:
        self.dpkg("--configure")

    def test_between_the_commands_of_a_script(self) -> None:
        self.assertGreater(self.commands, 3)
        for number in range(1, self.commands + 1):
            with self.subTest(number=number, of=self.commands):
                self.cut(kill_at=str(number))

    def test_the_power_goes_again_and_again(self) -> None:
        """Three starts that were cut, each a little further. Then the person says once that it shall go on."""
        computer = self.copy()
        call, times = max(self.renames.items(), key=lambda item: item[1])
        computer.boot(kill_rename=f"{call} {times // 2}")
        computer.boot(cut_at="before-repair")
        computer.boot(cut_at="before-apt")
        self.assertEqual(computer.boot(), LOGIN)
        self.assertEqual(computer.told()["code"], "half")
        computer.press("1")
        self.ends_well(computer)
        self.assertEqual(computer.told()["code"], "upgraded")

    def test_the_link_of_a_cut_disarm(self) -> None:
        computer = self.copy()
        arm.disarm(computer.root)
        self.assertEqual(computer.boot(), LOGIN)
        self.assertEqual(computer.told(), {})
        self.assertFalse(computer.is_new())


if __name__ == "__main__":
    unittest.main()
