"""What our metapackage needs stays when it goes (design 4.1): somebody removes an app of Mint, apt removes
mint-meta-<edition> and caramos-desktop-<edition> with it, and the weekly autoremove comes. The real apt-get and dpkg
with the built packages, marked as the build of the ISO marks them (scripts/packages.sh asks tools/build/iso_image.py).

The list of names is the Depends that dpkg has on record, so a name that is added to debian/control or to a
debian/caramos-desktop-*.d/*.depends is in it, and in this test, by itself. The conversion and the handover, which mark
the same, have their tests in packages/caramos-convert/tests/test_whole.py and packages/caramos-ota/tests.

Needs the built packages ($CARAMOS_DESKTOP_DEBS, $CARAMOS_OTA_DEB: `make test`)."""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import harness
from apt_root import ARTWORK, LINUX_MINT_INFO, OTA, PPA_PATH, UBUNTU_PATH, AptRoot, Packages, Repo, run

DEBIAN = Path(__file__).resolve().parents[1] / "debian"
ISO_IMAGE = Path(__file__).resolve().parents[3] / "tools/build/iso_image.py"
APP = "app-of-mint"


def written(edition: str) -> set[str]:
    """The names in debian/control and the *.depends of the metapackage, without mint-meta-<edition>."""

    stanza = (DEBIAN / "control").read_text(encoding="utf-8").partition(f"\nPackage: caramos-desktop-{edition}\n")[2]
    clauses = re.search(r"^Depends:(.*(?:\n .*)*)", stanza, re.MULTILINE)[1].split(",")
    for path in (DEBIAN / f"caramos-desktop-{edition}.d").glob("*.depends"):
        clauses += path.read_text(encoding="utf-8").splitlines()
    names = {clause.split()[0] for clause in clauses if clause.split() and clause.strip()[0] not in "$#"}
    return names - {f"mint-meta-{edition}"}


class StayByNameTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="caramos-stay-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.packages = Packages(self.folder / "debs", harness.debs(), harness.ota_deb())

    def computer(self, edition: str) -> AptRoot:
        """As the image is before the build marks anything: Mint's own packages are nobody's dependency."""

        made, mint = self.packages, f"mint-meta-{edition}"
        ours = ("caramos-settings-common", f"caramos-settings-{edition}", "caramos-branding", f"caramos-desktop-{edition}")
        ubuntu, ppa = (Repo(self.folder / edition, path, label) for path, label in ((UBUNTU_PATH, "Ubuntu"), (PPA_PATH, "CaramOS")))
        ubuntu.publish([*(deb for deb in made.ubuntu(needed_by=ours) if not deb.name.startswith(f"{mint}_")),
                        made.empty(mint, "1", APP), made.empty(APP, "1")])
        ppa.publish([*(made.caramos(name, 1) for name in (*ours, OTA)), *made.fcitx(1)])
        root = AptRoot(self.folder / f"{edition}-root")
        (root.base / "etc/linuxmint/info").write_text(LINUX_MINT_INFO.replace('"Cinnamon"', f'"{edition.capitalize()}"'),
                                                      encoding="utf-8")
        root.sources(ppa, ubuntu)
        root.apt_get("update")
        root.apt_get("install", mint, APP)
        root.apt_get("install", *ours, OTA)
        root.command("apt-mark", "auto", ARTWORK)
        return root

    def left(self, root: AptRoot, edition: str) -> set[str]:
        """The packages that are there after the app of Mint was removed and apt has cleaned up."""

        root.apt_get("remove", APP)
        self.assertNotIn(f"caramos-desktop-{edition}", {name for name, state in root.states().items() if state[0] == "ii"})
        root.apt_get("autoremove")
        return {name for name, state in root.states().items() if state[0] == "ii"}

    def test_removing_an_app_of_mint(self) -> None:
        for edition in ("cinnamon", "xfce"):
            with self.subTest(edition=edition):
                root, names = self.computer(edition), written(edition)
                self.assertLessEqual({"fcitx5", "fcitx5-lotus", "fcitx5-frontend-gtk3", OTA}, names)
                # Without a mark autoremove takes the typing: the test looks at what it says that it looks at.
                self.assertNotIn("fcitx5-lotus", self.left(root.copy(self.folder / f"{edition}-unmarked"), edition))
                manual = run([sys.executable, "-I", "-B", str(ISO_IMAGE), "manual", str(root.base), "--edition", edition])
                root.command("apt-mark", "manual", *manual.stdout.split())
                self.assertLessEqual({*names, ARTWORK}, self.left(root, edition))


if __name__ == "__main__":
    unittest.main()
