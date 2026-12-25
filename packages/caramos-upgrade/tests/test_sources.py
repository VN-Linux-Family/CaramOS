"""sources.py and the sources of the view: noble to resolute, zena to adrien, and nothing of the computer changes."""

from __future__ import annotations

import tempfile
import unittest
import unittest.mock
from pathlib import Path

from caramos17 import FOREIGN, MINT, NEW_LOTUS, PPA, UBUNTU, Caramos17

from caramos_upgrade.sources import MOVED, mapped, names_the_old_release, of_the_new_release, of_the_old_release, suite, switched

PACKAGE_DIR = Path(__file__).resolve().parents[1]


class SuiteTests(unittest.TestCase):
    def test_suites(self) -> None:
        for old, new in (("noble", "resolute"), ("noble-updates", "resolute-updates"), ("noble/updates", "resolute/updates"),
                         ("zena", "adrien"), ("stable", "stable"), ("./", "./"), ("jammy", "jammy"), ("nobler", "nobler"),
                         ("ignoble", "ignoble")):
            with self.subTest(old=old):
                self.assertEqual(suite(old), new)

    def test_one_line(self) -> None:
        text = ("# deb http://noble.example.org noble main\n"
                "deb http://noble.example.org/noble  noble-updates main noble # noble\n"
                "  deb-src [arch=amd64 signed-by=/noble.gpg] https://a.example.org zena main\n"
                "nonsense noble\ndeb https://b.example.org ./\n")
        self.assertEqual(mapped(text, False), (
            "# deb http://noble.example.org noble main\n"
            "deb http://noble.example.org/noble  resolute-updates main noble # noble\n"
            "  deb-src [arch=amd64 signed-by=/noble.gpg] https://a.example.org adrien main\n"
            "nonsense noble\ndeb https://b.example.org ./\n"))

    def test_at_another_address(self) -> None:
        """Only an address that is in the table, as a whole. Everything else of the line stays, a password too."""
        moved = {"https://a.example.org/x_24.04": "https://a.example.org/x_26.04"}
        self.assertEqual(mapped("deb [signed-by=/x_24.04.gpg] https://a.example.org/x_24.04/ ./ # x_24.04\n"
                                "deb https://me:pw@a.example.org/x_24.04 noble main\ndeb https://a.example.org/x_24.04/more ./\n"
                                "deb http://a.example.org/x_24.04 ./\n# deb https://a.example.org/x_24.04 ./\n", False, moved),
                         "deb [signed-by=/x_24.04.gpg] https://a.example.org/x_26.04/ ./ # x_24.04\n"
                         "deb https://me:pw@a.example.org/x_26.04 resolute main\ndeb https://a.example.org/x_24.04/more ./\n"
                         "deb http://a.example.org/x_24.04 ./\n# deb https://a.example.org/x_24.04 ./\n")
        self.assertEqual(switched("Types: deb\nURIs: https://a.example.org/x_24.04/ https://b\nSuites: ./\n", True, [], moved),
                         "Types: deb\nURIs: https://a.example.org/x_26.04/ https://b\nSuites: ./\n")

    def test_the_table(self) -> None:
        for old, new in MOVED.items():
            self.assertEqual((names_the_old_release(old), names_the_old_release(new), new.endswith("/")), (True, False, False))
            self.assertEqual(old.split("/")[:3], new.split("/")[:3], "the same vendor")

    def test_as_app_center_writes_them(self) -> None:
        """The addresses of the three vendors: installed on both releases there, by App Center's own window."""
        for old, new in (
            ("https://ftp.postgresql.org/pub/pgadmin/pgadmin4/apt/noble pgadmin4 main",
             "https://ftp.postgresql.org/pub/pgadmin/pgadmin4/apt/resolute pgadmin4 main"),
            ("https://mega.nz/linux/repo/xUbuntu_24.04/ ./", "https://mega.nz/linux/repo/xUbuntu_26.04/ ./"),
            ("https://download.opensuse.org/repositories/home:/npreining:/debian-ubuntu-onedrive/xUbuntu_24.04 ./",
             "https://download.opensuse.org/repositories/home:/npreining:/debian-ubuntu-onedrive/xUbuntu_26.04 ./"),
            ("https://download.docker.com/linux/ubuntu noble stable", "https://download.docker.com/linux/ubuntu resolute stable"),
            ("https://linux.dropbox.com/ubuntu noble main", "https://linux.dropbox.com/ubuntu resolute main"),
            ("https://repo.waydro.id/ noble main", "https://repo.waydro.id/ resolute main"),
        ):
            self.assertEqual(mapped(f"deb [arch=amd64] {old}\n", False, MOVED), f"deb [arch=amd64] {new}\n")
            (address, name, *_), (there, then, *_) = old.split(), new.split()
            self.assertEqual(mapped(f"Types: deb\nURIs: {address}\nSuites: {name}\n", True, MOVED),
                             f"Types: deb\nURIs: {there}\nSuites: {then}\n")

    def test_switched_off(self) -> None:
        """What has nothing for the new release: still there to be read, and the file has no line less."""
        text = "deb https://a.example.org/x/ noble main\n deb [arch=amd64] https://who:secret@b.example.org noble main\n"
        new = switched(text, False, ["https://b.example.org"])
        self.assertEqual(new, "deb https://a.example.org/x/ resolute main\n"
                              "# deb [arch=amd64] https://who:secret@b.example.org resolute main\n")
        self.assertEqual((of_the_old_release(text, False), of_the_old_release(new, False)),
                         (["https://a.example.org/x", "https://b.example.org"], []))

    def test_switched_off_deb822(self) -> None:
        text = ("Types: deb\nURIs: https://a\nSuites: noble\n\nTypes: deb\nURIs: https://b/\nSuites: noble\n\n"
                "Enabled: yes\nURIs: https://b\nSuites: zena\n\nEnabled: no\nURIs: https://c\nSuites: noble-updates\n\n"
                "URIs: https://a https://b\nSuites: noble\n")
        new = switched(text, True, ["https://b"])
        self.assertEqual(new, (
            "Types: deb\nURIs: https://a\nSuites: resolute\n\nTypes: deb\nEnabled: no\nURIs: https://b/\nSuites: resolute\n\n"
            "Enabled: no\nURIs: https://b\nSuites: adrien\n\nEnabled: no\nURIs: https://c\nSuites: resolute-updates\n\n"
            "URIs: https://a\nSuites: resolute\n"))
        self.assertEqual((of_the_old_release(text, True), of_the_old_release(new, True)),
                         (["https://a", "https://b", "https://b", "https://a", "https://b"], []))

    def test_of_the_new_release(self) -> None:
        for text, modern in (("deb [a=b] https://a/ resolute-updates main\n# deb https://b resolute main\ndeb https://c resolutely x\n", False),
                             ("URIs: https://a\nSuites: noble adrien\n\nEnabled: no\nURIs: https://b\nSuites: resolute\n", True)):
            self.assertEqual(of_the_new_release(text, modern), ["https://a"])

    def test_the_old_release_in_an_address(self) -> None:
        for address, there in (("https://x.org/ubuntu/24.04/prod", True), ("https://x.org/repo/noble", True), ("https://noble.org/x", False),
                               ("https://x.org/a/124.04", False), ("https://x.org/22.3.1", False), ("https://x.org/nobles", False)):
            self.assertEqual(names_the_old_release(address), there, address)

    def test_deb822(self) -> None:
        text = ("Types: deb\nURIs: http://noble.example.org/noble\nSuites: noble  noble-updates\n noble-security\n"
                "Components: main\nSigned-By:\n -----BEGIN noble\n\n# Suites: noble\nsuites:zena\nURIs: https://b\nTypes: deb\n")
        self.assertEqual(mapped(text, True), (
            "Types: deb\nURIs: http://noble.example.org/noble\nSuites: resolute  resolute-updates\n resolute-security\n"
            "Components: main\nSigned-By:\n -----BEGIN noble\n\n# Suites: noble\nsuites:adrien\nURIs: https://b\nTypes: deb\n"))

    def test_our_two_sources_are_those_of_today(self) -> None:
        """caramos-convert's copies are compared with those of the packages that bring them; ours with its."""
        for name in ("caramos-ppa.sources", "fcitx5-lotus.list"):
            old = (PACKAGE_DIR.parent / "caramos-convert/apt" / name).read_text(encoding="utf-8")
            self.assertEqual((PACKAGE_DIR / "apt" / name).read_text(encoding="utf-8"), old.replace("noble", "resolute"))


class ViewTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-sources-")))
        self.machine = Caramos17(tmp)

    def text(self, view) -> str:
        return "\n".join(path.read_text(encoding="utf-8") for path in sorted(view.sources.iterdir()))

    def test_the_sources_of_the_new_release(self) -> None:
        self.machine.source("mine.list", f"deb {FOREIGN} noble main\ndeb https://who:secret@b.example.org/deb stable main\n")
        # The person's own copies of our two, also among others: apt refuses one repository with two keys.
        self.machine.source("both.list", f"deb {PPA} noble main\ndeb https://c.example.org noble main\n")
        before = self.machine.snapshot()
        view = self.machine.view()
        view.point_at_target()
        text = self.text(view)
        live = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
        self.assertNotRegex(live, r"\b(noble|zena)\b")
        self.assertEqual(text.count(PPA), 1)
        self.assertEqual(set(view.addresses()), {MINT, UBUNTU, PPA, NEW_LOTUS, FOREIGN, "https://b.example.org/deb",
                                                 "https://c.example.org"})
        self.assertIn(f"signed-by={self.machine.root}/etc/apt/keyrings/fcitx5-lotus.gpg", text)
        view.point_at_target([FOREIGN, "https://b.example.org/deb"])
        self.assertEqual(set(view.addresses()), {MINT, UBUNTU, PPA, NEW_LOTUS, "https://c.example.org"})
        after = self.machine.snapshot("var/cache")
        before.pop("var/cache", None)
        self.assertEqual({name: value for name, value in after.items() if not name.startswith("var/cache/caramos-upgrade")}, before)

    def test_the_test_ppa(self) -> None:
        """Only a file that root alone can write; here nobody is root."""
        self.machine.write("/etc/caramos-upgrade.d/test.sources", "Types: deb\nURIs: https://d.example.org\nSuites: x\n")
        view = self.machine.view()
        view.point_at_target()
        self.assertNotIn("https://d.example.org", view.addresses())
        with unittest.mock.patch("caramos_convert.view._only_root_writes", return_value=True):
            view.point_at_target()
        self.assertIn("https://d.example.org", view.addresses())


if __name__ == "__main__":
    unittest.main()
