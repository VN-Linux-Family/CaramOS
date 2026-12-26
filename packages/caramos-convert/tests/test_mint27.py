"""Linux Mint 27 becomes CaramOS 2 (README.md, "Linux Mint 27"): refused until 2.0 is out, let in by a file that root makes for
our tests, and what is taken from where then. The road of a Mint 22 has the other files of this folder, unchanged."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import machines
from aptrepo import LOTUS_27, MINT, PPA, UBUNTU, Machine
from test_support import SUPPORT, SupportCase

from caramos_convert import checks, offer, series, support, texts, way_back
from caramos_convert.view import EXTRA, TEST_OF_2, View

SWITCH = f"{EXTRA}/{TEST_OF_2}"
CLOSED = "CARAMOS_CONVERT_MINT_27=closed\n"
TEST_PPA = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu"


class SwitchTests(SupportCase):
    def open(self) -> None:
        (self.root / SWITCH).parent.mkdir(parents=True, exist_ok=True)
        (self.root / SWITCH).touch()
        # Whatever umask the tests run with.
        (self.root / EXTRA).chmod(0o755)
        (self.root / SWITCH).chmod(0o644)

    def test_closed_for_people(self) -> None:
        """Until the day of the release. That day this test and the package's description change with the word."""
        self.assertEqual(SUPPORT.read_text(encoding="utf-8").count(CLOSED), 1)
        for edition in machines.EDITIONS:
            machines.mint(self.root, "27", edition)
            self.assertEqual(self.support(), "mint-27 -")
            # The folder alone, with sources for a test of 1.x in it, opens nothing.
            (self.root / EXTRA).mkdir(parents=True, exist_ok=True)
            self.assertEqual(self.support(), "mint-27 -")
        with mock.patch.dict("os.environ", {"CARAMOS_CONVERT_MINT_27": "open"}):
            self.assertEqual(self.support(), "mint-27 -")

    def test_the_file_of_the_tests(self) -> None:
        self.open()
        for edition in machines.EDITIONS:
            machines.mint(self.root, "27", edition)
            self.assertEqual(self.support(), f"ok {edition.lower()}")
        machines.mint(self.root, "27", "MATE")
        self.assertEqual(self.support(), "mate -")
        for release in machines.SUPPORTED:
            machines.mint(self.root, release)
            self.assertEqual(self.support(), "ok cinnamon")
        machines.mint(self.root, "21.3")
        self.assertEqual(self.support(), "mint-old -")

    def test_a_file_that_somebody_else_could_have_made(self) -> None:
        """A folder or a file that others can write, a link, a folder in the place of the file: as if there was nothing."""
        machines.mint(self.root, "27")
        folder, switch = self.root / EXTRA, self.root / SWITCH

        def link() -> None:
            switch.unlink()
            switch.symlink_to("/etc/passwd")

        def another() -> None:
            switch.unlink()
            switch.mkdir()

        for change in (lambda: folder.chmod(0o777), lambda: folder.chmod(0o775), lambda: switch.chmod(0o666), link, another):
            self.open()
            self.assertEqual(self.support(), "ok cinnamon")
            change()
            self.assertEqual(self.support(), "mint-27 -")
            shutil.rmtree(folder)

    def test_only_the_release_that_was_tried(self) -> None:
        self.open()
        machines.mint(self.root, "27")
        info = self.root / "etc/linuxmint/info"
        text = info.read_text(encoding="utf-8")
        for old, new in (("RELEASE=27", "RELEASE=27.1"), ("CODENAME=adrien", "CODENAME=zena"), ("RELEASE=27", "RELEASE=22.3")):
            info.write_text(text.replace(old, new), encoding="utf-8")
            self.assertEqual(self.support(), "mint-new -", new)
        # The number of 27 above the Ubuntu of 22.
        machines.mint(self.root)
        info.write_text(text, encoding="utf-8")
        self.assertEqual(self.support(), "mint-new -")

    def test_a_name_that_caramos_ota_left(self) -> None:
        machines.mint(self.root, "27", "Xfce")
        machines.caramos_1x(self.root, "xfce")
        there = (("base-files", "installed", machines.BASE_FILES["27"]), ("mint-info-xfce", "installed"))
        self.dpkg_status(*there)
        self.assertEqual(self.support(), "mint-27 -")
        self.open()
        self.assertEqual(self.support(), "ok xfce")
        self.assertEqual(support.release(self.root), ("27", "adrien"))
        self.dpkg_status(("base-files", "installed", "14ubuntu6mint27.1.0"), there[1])
        self.assertEqual(self.support(), "mint-new -")

    def test_the_day_of_the_release(self) -> None:
        """One word changes, and the answer to a newer Mint names 27 too."""
        opened = self.top / "support.sh"
        opened.write_text(SUPPORT.read_text(encoding="utf-8").replace(CLOSED, "CARAMOS_CONVERT_MINT_27=open\n"), encoding="utf-8")
        machines.mint(self.root, "27")
        with mock.patch("test_support.SUPPORT", opened):
            self.assertEqual(self.support(), "ok cinnamon")
            words = self.shell('caramos_convert_refusal "$@"', "mint-new")[1].splitlines()
        self.assertEqual([line.count("27") for line in words], [1, 1])
        self.assertNotIn("27", self.shell('caramos_convert_refusal "$@"', "mint-new")[1])


class Mint27Case(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-27-")
        self.addCleanup(folder.cleanup)
        self.machine = Machine(Path(folder.name)).with_caramos(release="27")
        self.ppa, self.mint, self.ubuntu = (self.machine.repositories[name] for name in (PPA, MINT, UBUNTU))

    def view(self) -> View:
        self.machine.publish()
        view = self.machine.view()
        view.prepare(release="27")
        self.assertEqual(view.update().failed, [])
        return view


class ViewTests(Mint27Case):
    def test_the_sources_of_2(self) -> None:
        view = self.view()
        self.assertEqual(sorted(view.addresses()), sorted([MINT, UBUNTU, PPA, LOTUS_27]))
        self.assertNotIn("noble", "".join(path.read_text(encoding="utf-8") for path in view.sources.iterdir()))
        # The keys are the same for both, and there is one copy of them.
        share = self.machine.root / "usr/share/caramos-convert"
        text = (view.sources / "caramos-ppa.sources").read_text(encoding="utf-8")
        self.assertIn(f"Signed-By: {share}/apt/caramos-archive-keyring.gpg", text)
        self.assertEqual(list((share / "apt-resolute").glob("*.gpg")), [])

    def test_a_mint_22_gets_none_of_it(self) -> None:
        view = self.machine.view()
        view.prepare(release="22.3")
        self.assertNotIn("resolute", "".join((view.sources / name).read_text(encoding="utf-8")
                                             for name in ("caramos-ppa.sources", "fcitx5-lotus.list")))
        self.assertFalse((view.work / "preferences.d").exists())
        self.assertNotIn("Preferences", (view.work / "apt.conf").read_text(encoding="utf-8"))

    def test_our_desktop_comes_before_mints(self) -> None:
        """Mint 27 prefers its component `upstream` to every other source, and the package with our pin comes too late."""
        self.machine.write("/etc/apt/preferences.d/official-package-repositories.pref",
                           "Package: *\nPin: release o=linuxmint,c=upstream\nPin-Priority: 700\n")
        self.mint.add("xfdesktop4", "4.20.1-1ubuntu3+mint27", component="upstream")
        self.ppa.add("xfdesktop4", "4.20.1-1ubuntu3+mint27+caramos2")
        self.machine.source("mint.list", f"deb [trusted=yes] {MINT} adrien upstream\n")
        self.machine.installed("xfdesktop4", "4.20.1-1ubuntu3+mint27")
        view = self.view()
        self.assertEqual(view.candidates(["xfdesktop4"])["xfdesktop4"]["Version"], "4.20.1-1ubuntu3+mint27+caramos2")
        # The rest of the computer's own pins holds, and a view that nobody has told the release finds it out.
        self.mint.add("vlc", "0.5", component="upstream")
        self.machine.publish()
        self.view()
        other = self.machine.view()
        self.assertEqual(other.candidates(["vlc"])["vlc"]["Version"], "0.5")
        self.assertEqual(other.candidates(["xfdesktop4"])["xfdesktop4"]["Version"], "4.20.1-1ubuntu3+mint27+caramos2")
        # A pin that the person has put at our place counts.
        self.machine.write("/etc/apt/preferences.d/caramos-xfdesktop4.pref", "")
        self.assertEqual(other.candidates(["xfdesktop4"])["xfdesktop4"]["Version"], "4.20.1-1ubuntu3+mint27")

    def test_the_test_ppa_takes_the_place_of_ours(self) -> None:
        """Before the release our PPA has nothing for a Mint 27: its server says so, and that would stop the look."""
        test = self.machine.repository(TEST_PPA, "resolute", origin="LP-PPA-vietnamlinuxfamily-caram-os-test")
        test.stanzas, test.components = dict(self.ppa.stanzas), dict(self.ppa.components)
        for name in list(self.ppa.stanzas):
            source = self.ppa.folder / f"pool/{name[0]}_{name[1]}_all.deb"
            (test.folder / "pool").mkdir(parents=True, exist_ok=True)
            (test.folder / "pool" / source.name).write_bytes(source.read_bytes())
        self.ppa.stanzas.clear()
        for name, text in ((TEST_OF_2, ""), ("test.sources", f"Types: deb\nURIs: {TEST_PPA}\nSuites: resolute\nComponents: main\n"
                                             "Trusted: yes\n"),
                           ("test.pref", "Package: vlc\nPin: release o=Ubuntu\nPin-Priority: -1\n")):
            self.machine.write(f"/{EXTRA}/{name}", text)
        with mock.patch("caramos_convert.view._only_root_writes", return_value=True):
            view = self.view()
            self.assertEqual(sorted(view.addresses()), sorted([MINT, UBUNTU, TEST_PPA, LOTUS_27]))
            self.assertEqual(offer.packages(view, "cinnamon"), (["caramos-desktop-cinnamon", "copyq", "earlyoom"], ["vlc"]))
            # A Mint 22 beside the same file keeps our PPA.
            self.assertIn(PPA, [*map(str, self._addresses("22.3"))])
        # Not what somebody else than root could have written.
        with mock.patch("caramos_convert.view._only_root_writes", return_value=False):
            self.assertNotIn(TEST_PPA, self._addresses("27"))
            # Nor does the mark leave our own PPA out then.
            self.assertIn(PPA, self._addresses("27"))

    def _addresses(self, release: str) -> list[str]:
        view = self.machine.view()
        view.prepare(release=release)
        return list(view.addresses())


class OfferTests(Mint27Case):
    def look(self) -> checks.Offer:
        with mock.patch.object(checks, "_file_system", lambda _: (1, 10**12)):
            return checks.look(self.machine.view(), "cinnamon", "27", "adrien", timeshift="ready")[0]

    def test_no_other_mint_first(self) -> None:
        self.machine.publish()
        found = self.look()
        self.assertFalse(found.upgrade_first)
        self.assertEqual([item.code for item in found.problems if item.stops and not item.code.startswith("home")], [])
        self.assertIn("caramos-desktop-cinnamon", found.adds)
        for lang, words in (("vi", "sẽ thành CaramOS 2."), ("en", "becomes CaramOS 2,")):
            self.assertIn(words, texts.lead(lang, {"release": "27"}))
            self.assertIn("CaramOS 1.7", texts.lead(lang, {"release": "22.1"}))

    def test_what_the_iso_has_besides(self) -> None:
        """Those that a source has and the computer lacks, and the rebuilt ones that it has."""
        self.ubuntu.add("language-pack-vi")
        self.ubuntu.add("hunspell-vi")
        self.machine.installed("hunspell-vi")
        for name in ("xfce4-settings", "xfce4-taskmanager"):
            self.ubuntu.add(name, "4.20.1-1")
            self.ppa.add(name, "4.20.1-1+caramos1")
        self.machine.installed("xfce4-settings", "4.20.1-1")
        view = self.view()
        self.assertEqual(offer.packages(view, "cinnamon"), (["caramos-desktop-cinnamon", "vlc", "copyq", "earlyoom", "language-pack-vi"], []))
        self.assertEqual(offer._recommended(view, "xfce", {"xfce4-settings", "hunspell-vi"})[-2:], ["xfce4-settings", "language-pack-vi"])

    def test_wayland_is_named_and_stops_nothing(self) -> None:
        for path in ("xsessions/cinnamon", "wayland-sessions/cinnamon-wayland", "wayland-sessions/cinnamon"):
            self.machine.write(f"/usr/share/{path}.desktop", "")
        for name, text in (("lan", "[User]\nSession=cinnamon-wayland\n"), ("minh", "[User]\nXSession=cinnamon\n"),
                           ("an", "[User]\nLanguage=vi_VN\n"), ("binh", "[User]\nXSession= cinnamon-wayland \n")):
            self.machine.write(f"/var/lib/AccountsService/users/{name}", text)
        self.machine.publish()
        found = [item for item in self.look().problems if item.code == "wayland"]
        self.assertEqual([(item.detail, item.stops) for item in found], [("binh lan", False)])
        said = texts.problem("vi", "wayland", "binh lan")[0]
        self.assertTrue(said.startswith("Tài khoản binh và lan đang dùng phiên Wayland."), said)
        # On a Mint 22 such a session is a trial of Mint's, and nothing is said, as before.
        with mock.patch.object(checks, "_file_system", lambda _: (1, 10**12)):
            old = checks.look(self.machine.view(), "cinnamon", "22.3", "zena", timeshift="ready")[0]
        self.assertNotIn("wayland", [item.code for item in old.problems])


class WordTests(unittest.TestCase):
    def test_the_way_back(self) -> None:
        """A computer that was a Mint 27 never was a 22.x."""
        old, new = way_back.text([]), way_back.text([], release="27")
        self.assertEqual(old, way_back.text([], release="22.1"))
        self.assertEqual((old.count("22.3"), new.count("22.")), (2, 0))
        self.assertEqual(sorted(line[:20] for line in set(new.splitlines()) - set(old.splitlines())),
                         ["Có một điều bạn nên b"[:20], "One thing to keep in"])
        self.assertNotIn("@", new)

    def test_the_table(self) -> None:
        for release, name in (("", "CaramOS 1.7"), ("22", "CaramOS 1.7"), ("22.3", "CaramOS 1.7"), ("27", "CaramOS 2")):
            self.assertEqual(series.of(release).name, name)
        self.assertEqual(series.READY, ("22.3", "27"))


if __name__ == "__main__":
    unittest.main()
