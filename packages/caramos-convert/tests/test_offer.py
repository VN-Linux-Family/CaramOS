"""Which packages are installed by name, and what the offer says (design 4.6, 4.7)."""

from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest import mock

from aptrepo import PPA, UBUNTU, Machine

from caramos_convert import checks, offer, rehearse
from caramos_convert.checks import look
from caramos_convert.offer import INPUT_METHODS, input_methods, packages
from caramos_convert.view import View

META = "caramos-desktop-cinnamon"


class OfferCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-offer-")
        self.addCleanup(folder.cleanup)
        self.machine = Machine(Path(folder.name)).with_caramos()

    def view(self) -> View:
        """The computer and its servers as they are now, read."""
        self.machine.publish()
        view = self.machine.view()
        view.prepare(release="22.3")
        self.assertEqual(view.update().failed, [])
        return view

    def recommends(self, text: str) -> None:
        self.machine.repositories[PPA].add("caramos-settings-common", "1.7.1", recommends=text,
                                           depends="caramos-ota (>= 1.7.0~), dconf-cli")
        for name in (META, "caramos-settings-cinnamon", "caramos-branding"):
            self.machine.repositories[PPA].add(name, "1.7.1", depends="caramos-settings-common (= 1.7.1)")


class PackageTests(OfferCase):
    def test_recommends_by_name(self) -> None:
        """Those of the desktop package, then of caramos-ota; of `copyq | flameshot` the first, or the one that is here."""
        self.assertEqual(packages(self.view(), "cinnamon"), ([META, "vlc", "copyq", "earlyoom"], []))
        self.machine.installed("flameshot")
        self.assertEqual(packages(self.machine.view(), "cinnamon"), ([META, "vlc", "flameshot", "earlyoom"], []))
        # Its configuration files alone are not the program.
        self.machine.installed("flameshot", status="deinstall ok config-files")
        self.assertEqual(packages(self.machine.view(), "cinnamon"), ([META, "vlc", "copyq", "earlyoom"], []))

    def test_every_package_of_caramos_is_asked(self) -> None:
        for number, name in enumerate(("caramos-settings-common", "caramos-settings-cinnamon", "caramos-branding", "caramos-ota",
                                       "caramos-settings-xfce")):
            self.machine.repositories[UBUNTU].add(f"app{number}")
            self.machine.repositories[PPA].add(name, "1.7.0", recommends=f"app{number}, caramos-branding, vlc (>= 0)")
        names, skipped = packages(self.view(), "cinnamon")
        self.assertEqual((names, skipped), ([META, "vlc", "copyq", "app0", "app1", "app2", "app3"], []))

    def test_rebuilt_packages_of_xfce(self) -> None:
        """Ubuntu's own are there: the PPA's come in their place, and nothing that this computer does not have."""
        names = ("xfce4-panel", "xfdesktop4")
        for name in (*names, "xfdesktop4-data"):
            self.machine.repositories[UBUNTU].add(name, "4.18.1-1")
            self.machine.repositories[PPA].add(name, "4.18.1-1+caramos1")
        for name in names:
            self.machine.installed(name, "4.18.1-1")
        view = self.view()
        self.assertEqual(offer._recommended(view, "xfce", set(names))[-2:], list(names))
        self.assertFalse({*names} & set(packages(view, "cinnamon")[0]))
        self.assertEqual(sorted(view.simulate(list(names)).upgrades), list(names))

    def test_bad_recommend_is_skipped(self) -> None:
        """One that nobody has, one that cannot be installed, one that would throw a program of the person out."""
        ubuntu = self.machine.repositories[UBUNTU]
        ubuntu.add("needy", depends="nothere")
        ubuntu.add("bully", fields="Conflicts: mine\n")
        self.machine.installed("mine")
        self.recommends("nosuch, vlc, needy, bully, flameshot")
        view = self.view()
        names, skipped = packages(view, "cinnamon")
        self.assertEqual((names, skipped), ([META, "vlc", "flameshot", "earlyoom"], ["nosuch", "needy", "bully"]))
        simulation = view.simulate(names)
        self.assertEqual((simulation.error, simulation.removals), ("", ()))

    def test_app_that_throws_another_out_is_skipped(self) -> None:
        """apt has nothing against this one: only the removal speaks against it."""
        self.machine.repositories[UBUNTU].add("vlc", "2", fields="Conflicts: mine\n")
        self.machine.installed("mine")
        self.assertEqual(packages(self.view(), "cinnamon"), ([META, "copyq", "earlyoom"], ["vlc"]))

    def test_held_recommend_is_not_named(self) -> None:
        """apt goes over the hold of a package that a command names."""
        self.machine.repositories[UBUNTU].add("vlc", "2")
        self.machine.installed("vlc", status="hold ok installed")
        self.machine.installed("copyq", status="hold ok config-files")
        view = self.view()
        names, skipped = packages(view, "cinnamon")
        self.assertEqual((names, skipped), ([META, "earlyoom"], ["copyq"]))
        self.assertEqual(view.simulate(names).upgrades, ())

    def test_one_at_a_time_only_when_needed(self) -> None:
        view = self.view()
        with self.assertLogs("caramos_convert", "INFO") as logs:
            packages(view, "cinnamon")
        self.assertEqual(sum(" -s install" in line for line in logs.output), 1)

    def test_nothing_is_skipped_when_the_desktop_itself_cannot_come(self) -> None:
        """Then it is not the fault of an app, and the checks say what it is."""
        self.machine.repositories[UBUNTU].stanzas.clear()
        self.assertEqual(packages(self.view(), "cinnamon"), ([META], []))

    def test_missing_mint_meta_is_added(self) -> None:
        self.machine.installed("mint-meta-cinnamon", status="deinstall ok config-files")
        names, _ = packages(self.view(), "cinnamon")
        self.assertEqual(names[:2], [META, "mint-meta-cinnamon"])

    def test_removals_of_mints_upgrade_are_no_reason_to_skip(self) -> None:
        """For Task 5, whose view has Mint 22.3's sources and takes away what Mint's own upgrade takes away."""
        self.machine.repositories[PPA].add(META, "1.7.1", depends="caramos-ota", recommends="vlc", fields="Conflicts: gdebi\n")
        self.machine.installed("gdebi")
        view = self.view()
        self.assertEqual(packages(view, "cinnamon"), ([META, "vlc", "earlyoom"], []))
        view.allowed_removals = ("gdebi",)
        self.assertEqual(packages(view, "cinnamon"), ([META, "vlc", "earlyoom"], []))


class LookTests(OfferCase):
    def setUp(self) -> None:
        super().setUp()
        # Whatever room there is on the disk of the computer that tests.
        disk = mock.patch.object(checks, "_file_system", return_value=(1, 10**12))
        disk.start()
        self.addCleanup(disk.stop)

    def test_apt_is_asked_once(self) -> None:
        """Every question takes seconds on a real Mint, and many on a slow disk. Also when an app is left out."""
        for recommends, asked in (("vlc", 1), ("vlc, nosuch", 5)):
            self.recommends(recommends)
            self.machine.publish()
            with self.assertLogs("caramos_convert", "INFO") as logs:
                offer, names = look(self.machine.view(), "cinnamon", "22.3", timeshift="off")
            self.assertEqual((names, offer.problems), ([META, "vlc", "earlyoom"], ()))
            self.assertEqual(set(names) - set(offer.adds), set())
            self.assertGreater(offer.disk_bytes, 0)
            self.assertEqual([sum(f" {word} " in line for line in logs.output) for word in ("-s", "--print-uris")], [asked, 1])

    def test_the_offer(self) -> None:
        self.machine.installed("ibus-bamboo")
        view = self.machine.view()
        offer, names = look(view, "cinnamon", "22.3", timeshift="off")
        self.assertEqual(names, [META, "vlc", "copyq", "earlyoom"])
        self.assertEqual((offer.edition, offer.release, offer.upgrade_first, offer.timeshift), ("cinnamon", "22.3", False, "off"))
        self.assertEqual(offer.problems, ())
        self.assertEqual(offer.input_methods, ("Bamboo (IBus)",))
        self.assertEqual(set(names) - set(offer.adds), set())
        self.assertIn("fcitx5-lotus", offer.adds)
        self.assertEqual((offer.removes, offer.skipped), ((), ()))
        simulation = view.simulate(names)
        self.assertEqual((offer.download_bytes, offer.disk_bytes),
                         (simulation.download_bytes, max(simulation.disk_bytes, rehearse.room(view, simulation))))
        self.assertGreater(offer.download_bytes, 0)
        # It goes through the pipe to the window as one line of JSON.
        self.assertEqual(json.loads(json.dumps(asdict(offer)))["adds"], list(offer.adds))

    def test_older_mint_goes_up_first(self) -> None:
        view = self.machine.view()
        offer, _ = look(view, "cinnamon", "22.1", timeshift="off")
        self.assertEqual((offer.release, offer.upgrade_first, view.release), ("22.1", True, "22.1"))

    def test_input_methods_named(self) -> None:
        for name, title in INPUT_METHODS.items():
            self.machine.installed(name)
            self.assertEqual(input_methods(self.machine.view().states()), (title,))
            self.machine.installed(name, status="deinstall ok config-files")
            self.assertEqual(input_methods(self.machine.view().states()), ())
        self.machine.installed("ibus-bamboo")
        self.machine.installed("fcitx5-unikey")
        self.machine.installed("ibus")
        self.assertEqual(input_methods(self.machine.view().states()), ("Bamboo (IBus)", "Unikey (Fcitx 5)"))
        self.assertEqual(set(INPUT_METHODS.values()), {"Bamboo (IBus)", "Unikey (IBus)", "Unikey (Fcitx 5)",
                                                       "Bamboo (Fcitx 5)", "Unikey (Fcitx)"})


if __name__ == "__main__":
    unittest.main()
