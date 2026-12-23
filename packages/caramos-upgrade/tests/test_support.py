"""support.py: which computer may go to CaramOS 2.x."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from caramos17 import NEW_BASE, OLD_BASE, Caramos17

from caramos_upgrade import support, texts


class SupportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-support-")))
        self.machine = Caramos17(self.tmp / "cinnamon")

    def ask(self, machine: Caramos17 | None = None, arch: str = "amd64") -> tuple[str, str]:
        answer = support.ask((machine or self.machine).view(), arch)
        self.assertTrue(not answer.code or answer.code in texts.REFUSALS["vi"], answer)
        return answer.code, answer.edition

    def gone(self, *names: str) -> None:
        for name in names:
            self.machine.installed(name, status="deinstall ok config-files")

    def test_both_editions(self) -> None:
        self.assertEqual(self.ask(), ("", "cinnamon"))
        self.assertEqual(self.ask(Caramos17(self.tmp / "xfce", "xfce")), ("", "xfce"))

    def test_another_processor(self) -> None:
        self.assertEqual(self.ask(arch="arm64")[0], "arch")

    def test_no_caramos(self) -> None:
        self.gone("caramos-ota", "caramos-settings-common", "caramos-settings-cinnamon", "caramos-desktop-cinnamon")
        self.assertEqual(self.ask()[0], "not-caramos")

    def test_not_on_packages(self) -> None:
        """CaramOS 1.x by migrations, a handover that was cut, and a conversion that was."""
        self.machine.write(str("/" / support.HANDOVER), "")
        self.assertEqual(self.ask()[0], "handover")
        self.machine.write(str("/" / support.CONVERTING), "{}")
        self.assertEqual(self.ask()[0], "converting")
        for path in (support.HANDOVER, support.CONVERTING):
            (self.machine.root / path).unlink()
        self.gone("caramos-settings-common", "caramos-settings-cinnamon", "caramos-desktop-cinnamon")
        self.assertEqual(self.ask()[0], "handover")

    def test_after_mints_own_tool(self) -> None:
        """Begun, or done; the names of the release still say noble then. CaramOS 2.x is no such computer."""
        for word in ("started", "done"):
            mark = self.machine.write(f"/var/lib/linuxmint/mintupgrade-adrien.{word}", "")
            self.assertEqual(self.ask()[0], "byhand")
            mark.unlink()
        self.assertEqual(self.ask()[0], "")
        self.machine.write("/var/lib/linuxmint/mintupgrade-zena.done", "")
        self.assertEqual(self.ask()[0], "")
        self.machine.installed("base-files", NEW_BASE)
        self.assertEqual(self.ask()[0], "byhand")
        self.machine.installed("caramos-settings-common", "2.0.0")
        self.assertEqual(self.ask()[0], "done")

    def test_the_system_below(self) -> None:
        for version, code in ((OLD_BASE, ""), ("13ubuntu10mint22.1.0+xia", "mint-older"), ("13ubuntu10.3", "base"),
                              ("13ubuntu10mint22.4.0", "base"), ("21.3.0", "base")):
            with self.subTest(version=version):
                self.machine.installed("base-files", version)
                self.assertEqual(self.ask()[0], code)

    def test_two_desktops(self) -> None:
        """The metapackage decides, then the settings, then Mint's own mark."""
        self.machine.installed("caramos-settings-xfce", "1.7.0")
        self.assertEqual(self.ask(), ("", "cinnamon"))
        self.gone("caramos-desktop-cinnamon")
        self.assertEqual(self.ask(), ("", "cinnamon"))
        self.gone("mint-info-cinnamon")
        self.assertEqual(self.ask()[0], "edition")
        self.gone("caramos-settings-cinnamon")
        self.assertEqual(self.ask(), ("", "xfce"))


if __name__ == "__main__":
    unittest.main()
