"""The journal cannot be read, and the power went while Mint's packages were being unpacked: the computer can say 22.3
then although other packages of Mint are still old. CaramOS's packages never come onto such a computer."""

from __future__ import annotations

import os
import subprocess
import unittest.mock

import machines
import test_mint_upgrade as base
from test_mint_upgrade import CONVERTED, LIST, OLDER, OlderMint, ViewError, support

from caramos_convert import engine, install, journal, sources
from caramos_convert.journal import replace_file

NEW = {name: new for name, (_, new) in OLDER.items()}


class UnreadableStageTests(base.StageCase):
    """The whole engine, with the stand-ins."""

    def cut(self, new: dict[str, str], *, had_caramos_ota: bool = False) -> OlderMint:
        """`new`: the packages that dpkg had come to, and their state. cinnamon is never among them."""
        computer = self.computer(window={"offer": [{"answer": "start", "snapshot": False}], "result": ["close"]})
        if had_caramos_ota:
            machines.caramos_1x(computer.root)
        self.assertTrue(computer.cut("before-upgrade:2"))
        states = {name: f"install ok {state}" for name, state in computer.states().items()}
        states |= {name: f"install ok {state}" for name, state in new.items()}
        computer.packages(states, versions=computer.versions() | {name: NEW[name] for name in new})
        # dpkg puts the new info file in its place when it configures the package.
        if new.get("mint-info-cinnamon") == "installed":
            computer.write("/etc/linuxmint/info", machines.texts("22.3")[0])
        computer.write("/var/lib/caramos/converting", "{")
        computer.window({"offer": [], "result": ["close"]})
        return computer

    def check(self, computer: OlderMint, *argv: str) -> None:
        """Either all of Mint's packages are new, or none of CaramOS's is there and the journal still is."""
        computer.run(*argv)
        versions = computer.versions()
        if {name: versions[name] for name in NEW} != NEW:
            self.assertEqual(set(computer.states()) & set(CONVERTED), set(), f"CaramOS on cinnamon {versions['cinnamon']}")
            self.assertIsNotNone(computer.read("/var/lib/caramos/converting"), "nobody goes on with this computer")

    def test_repair_makes_it_a_22_3(self) -> None:
        """A 22.1 until again() configures mint-info-cinnamon."""
        computer = self.cut({"base-files": "installed", "mint-info-cinnamon": "unpacked"})
        self.assertEqual(support.release(computer.root), ("22.1", "xia"))
        self.check(computer, "--boot")
        self.check(computer)

    def test_plan_fails_after_that_repair(self) -> None:
        def no(*_: object) -> dict:
            raise ViewError("E: no way")

        computer = self.cut({"base-files": "installed", "mint-info-cinnamon": "unpacked"})
        computer.mints_upgrade = no
        self.check(computer)

    def test_release_is_new_and_the_rest_is_not(self) -> None:
        for had, new in ((False, ("base-files", "mint-info-cinnamon")), (True, ("base-files",))):
            for argv in (["--boot"], []):
                with self.subTest(had_caramos_ota=had, argv=argv):
                    self.check(self.cut(dict.fromkeys(new, "installed"), had_caramos_ota=had), *argv)

    def test_caramos_fails_there(self) -> None:
        """`undone` takes the journal away from a computer between two releases."""
        computer = self.cut({"base-files": "installed", "mint-info-cinnamon": "installed"})
        computer.plan(fail=9)
        self.check(computer, "--boot")


class UnreadableRealTests(base.RealCaseOf22):
    """The real apt and dpkg, with the servers there."""

    @classmethod
    def setUpClass(cls) -> None:
        remove = base.shutil.rmtree

        def keep(path: object, *args: object, **more: object) -> None:
            if str(path).endswith("/net"):
                os.rename(path, f"{path}.away")
            else:
                remove(path, *args, **more)

        with unittest.mock.patch.object(base.shutil, "rmtree", keep):
            super().setUpClass()

    def test_unpacked_and_not_configured(self) -> None:
        os.rename(f"{self.machine.net}.away", self.machine.net)
        root, view = self.root, self.view
        # What run() does before apt.
        sources.move(root, self.journal, {sources.MINT})
        replace_file(root / LIST[1:], self.journal.upgrade["sources"], folder=None)
        for name, how in (("base-files", "--install"), ("mint-info-cinnamon", "--unpack")):
            archive = next((view.work / "archives").glob(f"{name}_*.deb"))
            subprocess.run(["dpkg", f"--root={root}", how, str(archive)], check=True, capture_output=True)
        self.assertEqual(support.release(root), ("22", "wilma"))
        (root / "var/lib/caramos/converting").write_text("{", encoding="utf-8")
        made = journal.read(root)
        again = engine.Engine(root, boot=False, asked_by=None, answer={"offer": ""})
        again.view = view
        again._refresh(made)
        if made.stage != "mint":
            install.stage_caramos(view, made, root, lambda *_: None)
            self.assertEqual({name for name in self.states() if name.startswith("caramos-")}, set(),
                             f"CaramOS on cinnamon {self.versions()['cinnamon']}")


if __name__ == "__main__":
    unittest.main()
