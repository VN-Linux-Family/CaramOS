"""Order, apps and build steps (2c Task 1, TC-PKG-06): what the built packages say about the order of configuring,
the apps as Recommends, the input method as Depends, and the one place for build steps (debian/build.d/).

OrderTests and AppTests read the built .deb files ($CARAMOS_DESKTOP_DEBS; `make test` sets it). RulesTests reads
debian/ only. BuildStepTests builds small source packages with the real debian/rules, to see what the two new rules do.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from fakepkg import SERIES, UNIT, buildpackage, whole_source
from harness import FakeRoot, debs, ota_deb, require_tools

PACKAGE_DIR = Path(__file__).resolve().parents[1]
EDITION_OF = {"caramos-desktop-cinnamon": "Cinnamon", "caramos-desktop-xfce": "Xfce"}
# Hook 0150's list: fcitx5-frontend-all would bring the Chinese dictionaries.
FRONTENDS = (
    "fcitx5-frontend-gtk3",
    "fcitx5-frontend-gtk4",
    "fcitx5-frontend-qt5",
    "fcitx5-frontend-qt6",
    "fcitx5-config-qt",
    "im-config",
)
# Not in the ISOs before 10/10/2026 (51d7c7ce2). In Depends, a computer from one of those would never get the metapackage at
# the handover: caramos-ota takes a missing package for one that somebody removed (seen at 1.0.12).
GTK2 = "fcitx5-frontend-gtk2"
# The apps that the 1.x ISO installed by name: config/packages.txt (both editions) and config/packages-xfce.txt of
# CaramOS 1.6.0, which 1.7.0 no longer has. The metas recommend them now.
APPS = ("flameshot", "copyq", "ddcutil", "fonts-crosextra-carlito", "pst-utils")
XFCE_APPS = ("nemo", "nemo-fileroller", "cinnamon-l10n", "xcape")
# Where the apps of 20261012120000, 20261117100100 and 20261124130000 come from (they had no list in config/).
EXTRA_APPS = ("hw-probe", "xclip", "fastfetch", "copyq-plugins")
# The same for Xfce: CaramOS Looks' "Hot corner" shows every window with it. In 1.6.0 only xfce4-caramos-plugin
# recommends it.
XFCE_EXTRA_APPS = ("xfdashboard",)
if SERIES == "resolute":
    # Mint 27 opens archives with Unfold. The others are what it has dropped and CaramOS keeps (dropped-packages.tsv).
    XFCE_APPS = ("nemo", "unfold", "cinnamon-l10n", "xcape")
    EXTRA_APPS += ("baobab", "gnome-online-accounts-gtk", "papirus-icon-theme", "yaru-theme-icon", "humanity-icon-theme")
    XFCE_EXTRA_APPS += ("mugshot",)
# Ubuntu's Vietnamese for its own programs: without them a computer installed without a network had Printers in English.
LANGUAGE_PACKS = ("language-pack-vi", "language-pack-gnome-vi")
# Typing with IBus on Xfce; Mint's Cinnamon edition has them.
IBUS_GTK = ("ibus-gtk3", "ibus-gtk4")
NAME_RE = re.compile(r"\s*([a-z0-9][a-z0-9.+-]*)")
CONFIGURE_RE = re.compile(r" configure ([^\s:]+)(?::\w+)? ")


def field(deb: Path, name: str) -> str:
    result = subprocess.run(["dpkg-deb", "-f", str(deb), name], capture_output=True, text=True, check=True)
    return " ".join(result.stdout.split())


def names_in(value: str) -> set[str]:
    """The package names of a relation field, every alternative included."""
    return {m[1] for relation in re.split(r"[,|]", value) if (m := NAME_RE.match(relation))}


def by_name() -> dict[str, Path]:
    return {deb.name.split("_", 1)[0]: deb for deb in debs()}


class OrderTests(unittest.TestCase):
    def fake_root(self) -> FakeRoot:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-order-")
        self.addCleanup(tmp.cleanup)
        root = FakeRoot(Path(tmp.name), traced=True)
        self.addCleanup(root.close)
        root.extract(ota_deb())
        # As dpkg ships it. Without it update-alternatives makes every folder of the path, also those above the root.
        (root.base / "etc/alternatives").mkdir(parents=True)
        root.mint("Cinnamon")
        return root

    def configure_order(self, first: str, second: str) -> list[str]:
        """The packages of `dpkg --configure first second`, in the order dpkg.log shows."""
        debs_by_name = by_name()
        root = self.fake_root()
        root.dpkg("--unpack", str(debs_by_name["caramos-branding"]), str(debs_by_name["caramos-settings-common"]))
        result = root.dpkg("--configure", first, second)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        log = (root.base / "var/log/dpkg.log").read_text(encoding="utf-8")
        return CONFIGURE_RE.findall(log)

    def test_common_is_configured_first(self) -> None:
        for names in (("caramos-branding", "caramos-settings-common"), ("caramos-settings-common", "caramos-branding")):
            with self.subTest(names=names):
                order = self.configure_order(*names)
                self.assertLess(order.index("caramos-settings-common"), order.index("caramos-branding"), order)

    def test_common_does_not_depend_on_branding(self) -> None:
        common = by_name()["caramos-settings-common"]
        for name in ("Depends", "Pre-Depends", "Recommends", "Suggests"):
            with self.subTest(field=name):
                named = names_in(field(common, name))
                self.assertFalse(named & {"caramos-branding", *EDITION_OF}, f"{name}: {named}")

    def test_branding_depends_on_what_it_uses(self) -> None:
        """caramos-settings-common before it (the ledger), caramos-ota with the writer of the CaramOS names, and
        caramos-artwork, without which the default icons, font, pointer and theme would be names of nothing."""
        depends = field(by_name()["caramos-branding"], "Depends").split(", ")
        version = field(by_name()["caramos-branding"], "Version")
        expected = {f"caramos-settings-common (= {version})", "caramos-artwork (>= 0.1)",
                    f"caramos-ota (>= {version.rpartition('-')[0]}~)"}
        self.assertEqual(expected - set(depends), set())


class AppTests(unittest.TestCase):
    def apps(self, edition: str) -> set[str]:
        names = set(APPS) | set(EXTRA_APPS)
        if edition == "Xfce":
            names |= set(XFCE_APPS) | set(XFCE_EXTRA_APPS)
        return names

    def test_apps_are_recommended(self) -> None:
        found = by_name()
        for package, edition in EDITION_OF.items():
            recommends = names_in(field(found[package], "Recommends"))
            depends = names_in(field(found[package], "Depends"))
            with self.subTest(package=package):
                self.assertEqual(self.apps(edition) - recommends, set(), "missing from Recommends")
                self.assertEqual(self.apps(edition) & depends, set(), "an app in Depends")
        # The Xfce apps are not for Cinnamon (Nemo and xcape are Mint's own there, or not wanted).
        xfce_only = self.apps("Xfce") - self.apps("Cinnamon")
        cinnamon = names_in(field(found["caramos-desktop-cinnamon"], "Recommends"))
        self.assertEqual(xfce_only & cinnamon, set())

    def test_one_program_for_archives(self) -> None:
        """Two of them would put their entries into the menu of Files twice."""
        xfce = names_in(field(by_name()["caramos-desktop-xfce"], "Recommends"))
        self.assertEqual(xfce & {"nemo-fileroller", "unfold"}, {"unfold" if SERIES == "resolute" else "nemo-fileroller"})

    def test_frontends_are_required(self) -> None:
        found = by_name()
        for package in EDITION_OF:
            depends = names_in(field(found[package], "Depends"))
            with self.subTest(package=package):
                self.assertEqual(set(FRONTENDS) - depends, set())
                self.assertNotIn(GTK2, depends)
                self.assertIn(GTK2, names_in(field(found[package], "Recommends")))

    def test_ubuntus_vietnamese_comes_along(self) -> None:
        recommends = names_in(field(by_name()["caramos-settings-common"], "Recommends"))
        self.assertEqual(set(LANGUAGE_PACKS) - recommends, set())

    def test_ibus_types_in_gtk_programs_on_xfce(self) -> None:
        found = by_name()
        self.assertEqual(set(IBUS_GTK) - names_in(field(found["caramos-desktop-xfce"], "Recommends")), set())
        self.assertFalse(set(IBUS_GTK) & names_in(field(found["caramos-desktop-cinnamon"], "Recommends")))

    def test_a_unit_with_install_is_enabled_by_the_package_that_ships_it(self) -> None:
        self.assertEqual({deb.name: units for deb in debs() if (units := units_not_enabled(deb))}, {})

    def test_what_counts_as_enabled(self) -> None:
        for postinst, enabled in (
            ("deb-systemd-helper enable a.service\n", True),
            ("unit=a.service\nif x; then\n    deb-systemd-helper \"$verb\" \"$unit\" > /dev/null\nfi\n", True),
            ("# deb-systemd-helper enable a.service\ndeb-systemd-helper enable b.service\n", False),
            ("deb-systemd-helper enable ba.service\n", False),
            ("deb-systemd-helper enable a.service.d\n", False),
            ("unit=ba.service\ndeb-systemd-helper enable \"$unit\"\n", False),
            ("unit=a.service\necho \"$unit\"\n", False),
        ):
            with self.subTest(postinst=postinst):
                self.assertEqual(enables(postinst, "a.service"), enabled)

    def test_no_systemctl_in_scripts(self) -> None:
        found = []
        for deb in debs():
            with tempfile.TemporaryDirectory(prefix="caramos-systemctl-") as tmp:
                control = Path(tmp) / "DEBIAN"
                subprocess.run(["dpkg-deb", "-e", str(deb), str(control)], check=True)
                for script in sorted(control.iterdir()):
                    text = script.read_text(encoding="utf-8", errors="replace")
                    for number, line in enumerate(text.splitlines(), 1):
                        if "systemctl" in line or "/run/systemd" in line:
                            found.append(f"{deb.name}: {script.name}:{number}: {line.strip()}")
        self.assertEqual(found, [])


def enables(postinst: str, unit: str) -> bool:
    """Whether the script gives the unit to deb-systemd-helper, by its whole name or in a variable, in a line that is no
    comment."""
    lines = [line for line in postinst.splitlines() if not line.lstrip().startswith("#")]
    name = rf"(?<![\w.@-]){re.escape(unit)}(?![\w.@-])"
    words = [name]
    words += [rf"\$\{{?{variable}\b" for line in lines for variable in re.findall(rf"\b(\w+)=[\"']?{name}", line)]
    return any("deb-systemd-helper" in line and re.search("|".join(words), line) for line in lines)


def units_not_enabled(deb: Path) -> list[str]:
    """The system's units with an [Install] section in the .deb that its postinst does not enable: with no
    dh_installsystemd snippets, an area that ships such a unit has to do it itself. debhelper still does it for the
    units of the accounts (systemd/user)."""
    with tempfile.TemporaryDirectory(prefix="caramos-units-") as tmp:
        subprocess.run(["dpkg-deb", "-x", str(deb), tmp], check=True)
        postinst = subprocess.run(["dpkg-deb", "-I", str(deb), "postinst"], capture_output=True, text=True).stdout
        files = [path for path in Path(tmp).glob("**/lib/systemd/system/*") if path.is_file() and not path.is_symlink()]
        units = [path.name for path in files if "[Install]" in path.read_text(encoding="utf-8", errors="replace")]
    return sorted(unit for unit in units if not enables(postinst, unit))


class RulesTests(unittest.TestCase):
    def test_one_recipe_per_target(self) -> None:
        rules = (PACKAGE_DIR / "debian/rules").read_text(encoding="utf-8")
        targets = [m[1] for m in re.finditer(r"^([A-Za-z0-9_.%-]+)\s*:(?!=)", rules, re.MULTILINE)]
        twice = sorted({target for target in targets if targets.count(target) > 1})
        self.assertEqual(twice, [], "a target with two recipes: make runs the later one and only warns")
        result = subprocess.run(
            ["make", "-n", "-f", "debian/rules", "execute_before_dh_install"],
            cwd=PACKAGE_DIR,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("overriding recipe", result.stdout + result.stderr)
        self.assertIn("debian/build.d/", result.stdout)

    def test_build_d_has_a_readme_and_only_numbered_steps(self) -> None:
        folder = PACKAGE_DIR / "debian/build.d"
        self.assertTrue((folder / "README").is_file())
        for path in sorted(folder.iterdir()):
            if path.name != "README":
                self.assertRegex(path.name, r"^\d\d-[a-z0-9-]+$", "a step is NN-name, with no extension")


# A step that leaves a line in a file of the package's tree, so that the .deb shows which steps ran and in what order.
STEP = """\
#!/bin/sh
set -e
mkdir -p debian/caramos-settings-xfce/usr/share/qa
echo {name} >> debian/caramos-settings-xfce/usr/share/qa/steps
"""
FAILING = "#!/bin/sh\necho 'step failed on purpose' >&2\nexit 3\n"


class BuildStepTests(unittest.TestCase):
    """debian/rules, unchanged, builds a small source package: a unit in payload/ and steps in debian/build.d/."""

    PACKAGE = "caramos-settings-xfce"
    good: Path

    @classmethod
    def build(cls, steps: dict[str, tuple[str, int]]) -> tuple[int, str, Path]:
        """(exit status, output, source folder) of dpkg-buildpackage; a step is (text, mode)."""
        require_tools("dpkg-buildpackage", "dh", "fakeroot")
        tmp = tempfile.TemporaryDirectory(prefix="caramos-steps-")
        cls.addClassCleanup(tmp.cleanup)
        source = Path(tmp.name) / "source"
        unit = {"usr/lib/systemd/system/caramos-qa.service": UNIT}
        whole_source(source, cls.PACKAGE, areas={"10-base.depends": "xfconf\n"}, payload=unit)
        for name, (text, mode) in steps.items():
            path = source / "debian/build.d" / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")
            path.chmod(mode)
        built = buildpackage(source)
        return built.returncode, built.stdout + built.stderr, source

    @classmethod
    def setUpClass(cls) -> None:
        # Names in the wrong order on purpose: the steps run in the byte order of their names.
        names = ("20-second", "10-first")
        status, output, source = cls.build({name: (STEP.format(name=name), 0o755) for name in names})
        if status != 0:
            raise AssertionError(f"dpkg-buildpackage failed:\n{output}")
        cls.good = source.parent / "caramos-settings-xfce_1_all.deb"

    def test_steps_run_in_name_order_and_the_unit_is_shipped(self) -> None:
        listing = subprocess.run(["dpkg-deb", "-c", str(self.good)], capture_output=True, text=True, check=True).stdout
        self.assertIn("lib/systemd/system/caramos-qa.service", listing)
        steps = subprocess.run(
            ["dpkg-deb", "--fsys-tarfile", str(self.good)], capture_output=True, check=True
        ).stdout
        extracted = subprocess.run(
            ["tar", "-xO", "./usr/share/qa/steps"], input=steps, capture_output=True, check=True
        ).stdout.decode()
        self.assertEqual(extracted, "10-first\n20-second\n")

    def test_no_systemd_snippets_in_the_scripts(self) -> None:
        with tempfile.TemporaryDirectory(prefix="caramos-steps-control-") as tmp:
            control = Path(tmp) / "DEBIAN"
            subprocess.run(["dpkg-deb", "-e", str(self.good), str(control)], check=True)
            for script in sorted(control.iterdir()):
                text = script.read_text(encoding="utf-8", errors="replace")
                with self.subTest(script=script.name):
                    for word in ("systemctl", "/run/systemd", "deb-systemd", "dh_installsystemd"):
                        self.assertNotIn(word, text)

    def test_a_unit_with_install_that_nobody_enables_is_reported(self) -> None:
        self.assertEqual(units_not_enabled(self.good), ["caramos-qa.service"])

    def test_a_failing_step_stops_the_build(self) -> None:
        steps = {"10-first": (FAILING, 0o755), "20-second": (STEP.format(name="20-second"), 0o755)}
        status, output, source = self.build(steps)
        self.assertNotEqual(status, 0, output)
        self.assertIn("step failed on purpose", output)
        self.assertEqual(list(source.parent.glob("*.deb")), [])

    def test_a_step_without_the_executable_bit_stops_the_build_with_its_name(self) -> None:
        status, output, source = self.build({"30-defaults": (STEP.format(name="30-defaults"), 0o644)})
        self.assertNotEqual(status, 0, output)
        self.assertIn("debian/build.d/30-defaults is not executable", output)
        self.assertEqual(list(source.parent.glob("*.deb")), [])

    def test_a_step_of_the_package_is_executable(self) -> None:
        for path in sorted((PACKAGE_DIR / "debian/build.d").iterdir()):
            if path.name != "README":
                self.assertTrue(os.access(path, os.X_OK), f"{path.name} is not executable")


if __name__ == "__main__":
    unittest.main()
