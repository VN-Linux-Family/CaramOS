"""The built caramos-artwork .deb: what it ships, under which names, and which licences and version it states.

CARAMOS_ARTWORK_DEB names the .deb (`make test` builds one). It is unpacked with dpkg-deb -x into a temporary folder;
nothing is installed.
"""

from __future__ import annotations

import csv
import hashlib
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_DIR / "tools"))

import tree_sum  # noqa: E402
import vendor  # noqa: E402

ICONS = "usr/share/icons"
FONTS = "usr/share/fonts/truetype/be-vietnam-pro"
THEME = "usr/share/themes/Cinnamon-Delight"
POINTER = f"{ICONS}/Bibata-Modern-Classic-CaramOS-base"
# tree_sum of each folder in the 1.5.4 ISOs, the pointer's under its new name: equal sums mean the same bytes as on
# the machines in use.
ISO_SUMS = {
    f"{ICONS}/Tela-circle": "543f0ebc23d25628c4593c9c8d7fe975ad11d84fdfa8b06e4445c35c0d53c952",
    f"{ICONS}/Tela-circle-light": "b50ca9e6a3474dd1a7ebb3ff00576fe4aaedc8cd0ce83e874e627a3126cd711c",
    f"{ICONS}/Tela-circle-dark": "aff442088f1f881fb7e369ed0871382d82c34e90a5df714928d8490de9545fe7",
    f"{POINTER}/cursors": "f96edeb291c711e08d9ffa79263eb6cf9f01dbed6a71167c210f9cc4f11d27aa",
    FONTS: "d75a62233fb87a8621f50f0a8f417348444600473dd24b23f6ad4f02c89954a7",
    THEME: "d5c9901665611bdfb412e05a4aafcffd6888e02496c00cbd8bd274009dc93e83",
}
# The same trees in the build for Ubuntu 26.04, after debian/symbolic-icons.
RESOLUTE_SUMS = {
    f"{ICONS}/Tela-circle": "a3723e7c93e6e8be197aee65f4fb05c786519a2f89cda12e5d079a4608602ac1",
    f"{ICONS}/Tela-circle-light": "80447e701e41f35ed819a18524e14deedd7c13bf482d2d9ce1ba15c43cd2dc64",
    f"{ICONS}/Tela-circle-dark": "770fea946f950bbfef4fd16ab4ed2c9577f1c78f65672df043c74e912520a2d7",
}
RESOLUTE = re.compile(r"(\+26\.04)\.\d+$")  # packages/series.mk
HICOLOR_STATUS = "/usr/share/icons/hicolor/scalable/status"
LOTUS_LINKS = {
    **{f"{ICONS}/Tela-circle/symbolic/status/{name}.svg": f"{HICOLOR_STATUS}/{name}-black.svg"
       for name in ("fcitx-lotus-default", "fcitx-lotus-off-default", "fcitx-lotus-emoji-default")},
    **{f"{ICONS}/Tela-circle-dark/symbolic/status/{name}-black.svg": f"{HICOLOR_STATUS}/{name}.svg"
       for name in ("fcitx-lotus-default", "fcitx-lotus-off-default", "fcitx-lotus-emoji-default")},
}
POINTER_FILES = {
    "index.theme": "[Icon Theme]\nName=Bibata-Modern-Classic-CaramOS-base\n"
                   "Comment=Bibata Modern Classic 2.0.6, the drawings behind CaramOS's pointer\nInherits=hicolor\n",
    "cursor.theme": "[Icon Theme]\nName=Bibata-Modern-Classic-CaramOS-base\n"
                    "Inherits=Bibata-Modern-Classic-CaramOS-base\n",
}
THEME_CSS = {  # the Xfce ISO's gtk.css, the Cinnamon ISO's cinnamon.css
    "gtk-3.0/gtk.css": "2ad3ad31c6091914a00c44345817652c4e8ffbe506bc6a5fa32edbf7ea1956d6",
    "cinnamon/cinnamon.css": "1d07381c9eb9bc69100265e21fed811e926050d99c49bf7430a09c39c9548a76",
}


def paragraphs(text: str) -> list[dict[str, str]]:
    """The stanzas of a machine-readable debian/copyright."""
    found = []
    for block in re.split(r"\n\s*\n", text.strip()):
        fields: dict[str, str] = {}
        name = ""
        for line in block.splitlines():
            if line[:1].isspace():
                fields[name] += "\n" + line
            else:
                name, _, value = line.partition(":")
                fields[name] = value.strip()
        found.append(fields)
    return found


class ArtworkTest(unittest.TestCase):
    root: Path
    version: str
    shipped: set[str]  # every file and link of the package

    @classmethod
    def setUpClass(cls) -> None:
        deb = os.environ.get("CARAMOS_ARTWORK_DEB")
        if not deb:
            raise RuntimeError("CARAMOS_ARTWORK_DEB is not set: run `make test`, which builds the .deb")
        temporary = tempfile.TemporaryDirectory(prefix="caramos-artwork-deb-")
        cls.addClassCleanup(temporary.cleanup)
        cls.root = Path(temporary.name)
        subprocess.run(["dpkg-deb", "-x", deb, cls.root], check=True)
        cls.version = subprocess.run(["dpkg-deb", "-f", deb, "Version"], check=True, capture_output=True,
                                     text=True).stdout.strip()
        cls.shipped = {str(path.relative_to(cls.root)) for path in cls.root.rglob("*")
                       if path.is_symlink() or not path.is_dir()}

    def resolved(self, name: str) -> str:
        return posixpath.normpath(posixpath.join("/", posixpath.dirname(name), os.readlink(self.root / name)))

    def test_trees_are_the_isos(self) -> None:
        changed = RESOLUTE_SUMS if RESOLUTE.search(self.version) else {}
        for folder, expected in {**ISO_SUMS, **changed}.items():
            with self.subTest(folder):
                self.assertEqual(tree_sum.tree_sum(self.root, folder), expected)

    def test_only_the_artwork_is_shipped(self) -> None:
        folders = (*ISO_SUMS, POINTER, "usr/share/doc/caramos-artwork")
        others = [name for name in self.shipped if not name.startswith(tuple(f"{folder}/" for folder in folders))]
        self.assertEqual(others, [])

    def test_lotus_icons(self) -> None:
        links = {name for name in self.shipped if posixpath.basename(name).startswith("fcitx-lotus")}
        self.assertEqual(links, set(LOTUS_LINKS))
        for name, target in LOTUS_LINKS.items():
            with self.subTest(name):
                self.assertTrue((self.root / name).is_symlink())
                self.assertEqual(self.resolved(name), target)

    def test_pointer_has_its_own_name(self) -> None:
        self.assertFalse(os.path.lexists(self.root / ICONS / "Bibata-Modern-Classic"))
        for name, text in POINTER_FILES.items():
            with self.subTest(name):
                self.assertEqual((self.root / POINTER / name).read_text(encoding="utf-8"), text)

    def test_theme_is_one_copy_for_both(self) -> None:
        texts = {}
        for name, expected in THEME_CSS.items():
            data = (self.root / THEME / name).read_bytes()
            texts[name] = data.decode("utf-8")
            with self.subTest(name):
                self.assertEqual(hashlib.sha256(data).hexdigest(), expected)
        # Pending migrations of 1.x machines look for these and then change nothing.
        self.assertIn("CARAMOS_20260803120000_PANEL_DOCKS_START", texts["cinnamon/cinnamon.css"])
        self.assertIn('@import url("file:///usr/share/caramos-ota/gtk/round-menus.css");', texts["gtk-3.0/gtk.css"])
        self.assertIn('@import url("file:///usr/share/caramos-ota/xfce/panel-islands.css");', texts["gtk-3.0/gtk.css"])
        leftovers = [name for name in self.shipped if name.startswith(f"{THEME}/")
                     and re.search(r"/\.git|/README\.md$|backup", name)]
        self.assertEqual(leftovers, [])

    def test_dropped_sets_stay_out(self) -> None:
        self.assertFalse(os.path.lexists(self.root / ICONS / "Cinnamon-Delight-Icons"))
        self.assertFalse(os.path.lexists(self.root / "usr/share/themes/CaramOS-Light"))
        self.assertEqual([name for name in self.shipped if "caramos-logo" in name], [])

    def test_no_cache_shipped(self) -> None:
        self.assertEqual([name for name in self.shipped if name.endswith("icon-theme.cache")], [])

    def test_version_names_the_content(self) -> None:
        version = RESOLUTE.sub(r"\1", self.version)  # every build of one source for resolute has one content
        self.assertRegex(version, r"^\d+(\.\d+)+(\+26\.04)?$")  # not the CaramOS number, never ~test
        history = [line.split() for line in (PACKAGE_DIR / "debian/content-history").read_text().splitlines()]
        versions = [version for version, _ in history]
        self.assertEqual(len(versions), len(set(versions)), "a version stands twice")
        content = tree_sum.content_sum(self.root)
        self.assertEqual(dict(history).get(version), content,
                         "a shipped byte or mode, the licence text, debian/control or debian/rules changed: give debian/changelog the next number and debian/content-history "
                         f"the line `<that number> {content}`")

    def test_a_changed_lotus_link_changes_the_content(self) -> None:
        name = next(iter(LOTUS_LINKS))
        with tempfile.TemporaryDirectory(prefix="caramos-artwork-") as temporary:
            copies = [Path(temporary, side) for side in ("as-shipped", "changed")]
            for copy in copies:
                for folder in tree_sum.CONTENT:
                    (copy / folder).mkdir(parents=True)
                (copy / name).parent.mkdir(parents=True)
                shutil.copy(self.root / name, copy / name, follow_symlinks=False)
            self.assertEqual(*(tree_sum.content_sum(copy) for copy in copies))
            (copies[1] / name).unlink()
            (copies[1] / name).symlink_to("/usr/share/icons/hicolor/scalable/status/another.svg")
            self.assertNotEqual(*(tree_sum.content_sum(copy) for copy in copies))

    def test_every_project_an_icon_names_is_in_the_copyright_file(self) -> None:
        named: dict[str, set[str]] = {}
        for name in self.shipped:
            path = self.root / name
            if name.endswith(".svg") and not path.is_symlink():
                title = re.search(rb"<title>\s*(\w+) Symbolic Icon", path.read_bytes())
                if title:
                    named.setdefault(title[1].decode(), set()).add(name)
        self.assertEqual({project: len(names) for project, names in named.items()}, {"Gnome": 26, "Paper": 4})
        text = (PACKAGE_DIR / "debian/copyright").read_text(encoding="utf-8")
        listed = {}
        for project, heading in (("Gnome", "GNOME Project"), ("Paper", "Sam Hewitt")):
            block = re.search(rf"^ {heading}: .*?^ Files:\n(.*?)^ \.$", text, re.MULTILINE | re.DOTALL)[1]
            listed[project] = {f"{ICONS}/{folder}/symbolic/{line.strip()}" for line in block.splitlines()
                               for folder in ("Tela-circle", "Tela-circle-dark")}
        self.assertEqual(listed, named)

    def test_licences(self) -> None:
        text = (self.root / "usr/share/doc/caramos-artwork/copyright").read_text(encoding="utf-8")
        self.assertEqual(text, (PACKAGE_DIR / "debian/copyright").read_text(encoding="utf-8"))
        stanzas = {name: stanza for stanza in paragraphs(text) for name in stanza.get("Files", "").split()}
        with (PACKAGE_DIR / "vendor/SOURCES.tsv").open(encoding="utf-8", newline="") as stream:
            sources = list(csv.DictReader((line for line in stream if not line.startswith("#")), delimiter="\t"))
        self.assertEqual(sorted(row["tarball"] for row in sources), sorted(vendor.TARBALLS))
        self.assertEqual(sorted(path.name for path in (PACKAGE_DIR / "vendor").glob("*.tar.xz")),
                         sorted(vendor.TARBALLS))
        for row in sources:
            with self.subTest(row["tarball"]):
                stanza = stanzas[f"vendor/{row['tarball']}"]
                self.assertEqual(stanza["License"], row["licence"])
                self.assertTrue(stanza["Copyright"])
                self.assertEqual(vendor.sha256(PACKAGE_DIR / "vendor" / row["tarball"]), row["sha256"])
                self.assertIn(row["upstream"].split("/releases/")[0], stanza["Comment"])
        self.assertIn("2023-07-30", stanzas["vendor/tela-circle.tar.xz"]["Comment"])


if __name__ == "__main__":
    unittest.main()
