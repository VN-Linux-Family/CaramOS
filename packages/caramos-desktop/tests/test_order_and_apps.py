"""Order, apps and build steps (2c Task 1, TC-PKG-06): what the built packages say about the order of configuring,
the apps as Recommends, the input method as Depends, and the one place for build steps (debian/build.d/).

The first five tests read the built .deb files ($CARAMOS_DESKTOP_DEBS; `make test` sets it). The last one reads
debian/rules only.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from harness import FakeRoot, debs, ota_deb

PACKAGE_DIR = Path(__file__).resolve().parents[1]
CONFIG = PACKAGE_DIR.parents[1] / "config"
METAS = {"Cinnamon": "caramos-desktop-cinnamon", "Xfce": "caramos-desktop-xfce"}
EDITION_OF = {"caramos-desktop-cinnamon": "Cinnamon", "caramos-desktop-xfce": "Xfce"}
# Hook 0150's list: fcitx5-frontend-all would bring the Chinese dictionaries.
FRONTENDS = (
    "fcitx5-frontend-gtk2",
    "fcitx5-frontend-gtk3",
    "fcitx5-frontend-gtk4",
    "fcitx5-frontend-qt5",
    "fcitx5-frontend-qt6",
    "fcitx5-config-qt",
    "im-config",
)
# Where the apps of 20261012120000, 20261117100100 and 20261124130000 come from (they have no list in config/).
EXTRA_APPS = ("hw-probe", "xclip", "fastfetch")
NAME_RE = re.compile(r"\s*([a-z0-9][a-z0-9.+-]*)")
CONFIGURE_RE = re.compile(r" configure ([^\s:]+)(?::\w+)? ")


def lines_of(path: Path) -> list[str]:
    names = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            names.append(line)
    return names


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
                self.assertFalse(named & {"caramos-branding", *METAS.values()}, f"{name}: {named}")

    def test_branding_depends_on_common_at_its_own_version(self) -> None:
        self.assertIn("caramos-settings-common (= ${binary:Version})", (PACKAGE_DIR / "debian/control").read_text())
        depends = field(by_name()["caramos-branding"], "Depends").split(", ")
        version = field(by_name()["caramos-branding"], "Version")
        self.assertIn(f"caramos-settings-common (= {version})", depends)


class AppTests(unittest.TestCase):
    def apps(self, edition: str) -> set[str]:
        names = set(lines_of(CONFIG / "packages.txt")) | set(EXTRA_APPS)
        if edition == "Xfce":
            names |= set(lines_of(CONFIG / "packages-xfce.txt"))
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
        xfce_only = set(lines_of(CONFIG / "packages-xfce.txt")) - set(lines_of(CONFIG / "packages.txt"))
        cinnamon = names_in(field(found["caramos-desktop-cinnamon"], "Recommends"))
        self.assertEqual(xfce_only & cinnamon, set())

    def test_frontends_are_required(self) -> None:
        found = by_name()
        for package in EDITION_OF:
            depends = names_in(field(found[package], "Depends"))
            with self.subTest(package=package):
                self.assertEqual(set(FRONTENDS) - depends, set())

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


if __name__ == "__main__":
    unittest.main()
