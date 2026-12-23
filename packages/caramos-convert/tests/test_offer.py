"""Which packages are installed by name, and what the offer says (design 4.6, 4.7)."""

from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from aptrepo import PPA, UBUNTU, Machine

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
        self.assertEqual((offer.download_bytes, offer.disk_bytes), (simulation.download_bytes, simulation.disk_bytes))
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
