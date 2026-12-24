"""The machinery of phase 2b together (plan-phase-2b.md, Task 12): the six real packages on both editions, the real
table of known contents, the next test build, and the walk of review round 1 over the files that CaramOS 1.x changed.

The first three tests install the .deb files that `make test` built, under strace (FakeRoot(traced=True)). The two
walks build fake owners from the real files of the seed pack (tools/build/adoption/iso-seeds.tar.xz): each owner ships
Mint 22.3's file, the machine then gets what the 1.5.4 image (and its migrations) left there, and a small package of
ours, composed by the real tools/maintscripts.py from the real lib/, declares the same kinds of lines as the real
packages do. Its patches only add a line; 2c and 2d repeat the walk with their real content (test_identity.py,
test_xfce_plugins.py, test_cinnamon_real_files.py).

Every dpkg call of a walk runs without UNATTENDED: an owner's update that would ask about a conffile fails it, because
dpkg's standard input is closed.
"""

from __future__ import annotations

import difflib
import functools
import hashlib
import json
import os
import re
import shutil
import tarfile
import tempfile
import unittest
from pathlib import Path

from fakepkg import PACKAGE_DIR, composed_deb, make_deb, repacked
from harness import UNATTENDED, FakeRoot, debs, ota_deb
from realfiles import with_blocks
from test_divert import old_local_diversion
from test_fakeroot_install import ALTERNATIVES, BINARIES, DCONF_FLAG, MINT_FILES, SEED_OUTPUTS, SYSTEMD_FOLDERS
from test_seed_in_fakeroot import deb_of

REPOSITORY = Path(__file__).resolve().parents[3]
SEEDS = REPOSITORY / "tools/build/adoption/iso-seeds.tar.xz"
TABLE = PACKAGE_DIR / "data/known-checksums.tsv"
THEME = "/etc/dconf/db/local.d/00-caramos-theme"
# The tables that every build ships (S3, S4), and what caramos-settings-common's seed writes for caramos-ota.
TABLES = ("usr/share/caramos/adoption/known-checksums.tsv", "usr/share/caramos/adoption/old-defaults.json")
STAMPS = ("etc/caramos-release", "var/lib/caramos-ota/migrations.json")
NEXT_BUILD = "1.7.0~test1-0caramos1"
# What a removal or a purge must never leave next to a file.
SIDE_FILE_RE = re.compile(r"\.(?:real|distrib)$|\.caramos-[^/]*$")


@functools.cache
def seed_pack() -> tuple[dict, dict[str, bytes]]:
    """The index of the seed pack and its blobs by sha256, read once."""
    with tarfile.open(SEEDS, "r:xz") as pack:
        index = json.load(pack.extractfile("index.json"))
        blobs = {
            member.name.removeprefix("blobs/"): pack.extractfile(member).read()
            for member in pack.getmembers()
            if member.isfile() and member.name.startswith("blobs/")
        }
    return index, blobs


def seed_file(seed: str, path: str) -> bytes:
    """The content of a file in one image of the pack, `1.5.4-xfce` or `mint22.3-cinnamon`."""
    index, blobs = seed_pack()
    return blobs[index[seed]["files"][path]["sha256"]]


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def real_table() -> dict[str, list[str]]:
    """data/known-checksums.tsv as composed_deb takes it: target path -> sha256 values."""
    table: dict[str, list[str]] = {}
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            path, checksum, _ = line.split("\t", 2)
            table.setdefault(path, []).append(checksum)
    return table


def comment(path: str) -> bytes:
    return b"//" if path.endswith(".js") else b"#"


def with_line(path: str, content: bytes, text: str) -> bytes:
    """The content with a comment line after its second line: what the walk's patches do."""
    lines = content.splitlines(True)
    return b"".join([*lines[:2], comment(path) + f" {text}\n".encode(), *lines[2:]])


def newest(path: str, content: bytes) -> bytes:
    """The owner's next version of a file: a line more at its end, so that the walk's patches still fit."""
    return content + comment(path) + b" the owner's next version\n"


def diff(path: str, old: bytes, new: bytes) -> str:
    """A unified diff from one content to the other, as the files of patches/ are."""
    name = Path(path).name
    lines = difflib.unified_diff(
        old.decode().splitlines(True), new.decode().splitlines(True), f"a/{name}", f"b/{name}"
    )
    text = "".join(lines)
    if not text:
        raise AssertionError(f"no difference for {path}")
    return text


def tree(root: FakeRoot) -> list[str]:
    return sorted(
        f"/{Path(folder, name).relative_to(root.base).as_posix()}"
        for folder, folders, files in os.walk(root.base)
        for name in folders + files
    )


class MachineryCase(unittest.TestCase):
    maxDiff = None

    def folder(self) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-machinery-")
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def fake_root(self, edition: str, *, traced: bool = True, ota: bool = True) -> FakeRoot:
        root = FakeRoot(self.folder() / "root", traced=traced)
        self.addCleanup(root.close)
        if ota:
            self.ota_files = root.extract(ota_deb())
            (root.base / "etc/alternatives").mkdir(parents=True, exist_ok=True)
            root.mint(edition)
        return root

    def ok(self, result) -> str:
        self.assertEqual(result.returncode, 0, f"{result.args}\n{result.stdout}{result.stderr}")
        return result.stdout


class RealPackagesTests(MachineryCase):
    """The six .deb files of `make test`, traced."""

    def setUp(self) -> None:
        found = debs()
        self.debs = {package: deb_of(package, found) for edition in BINARIES.values() for package in edition}

    def test_both_editions_install_and_purge(self) -> None:
        for edition, packages in BINARIES.items():
            with self.subTest(edition=edition):
                root = self.fake_root(edition)
                root.install(*(self.debs[package] for package in packages))
                self.assertEqual({package: root.status(package) for package in packages}, dict.fromkeys(packages, "ii"))
                self.purge(root, packages)

    def test_real_table_adopts(self) -> None:
        """The 1.5.4 Cinnamon image's own 00-caramos-theme is in the real table: taken over, nothing kept beside it.
        One byte changed is a person's: kept, and again nothing beside it."""
        table = real_table()
        old = seed_file("1.5.4-cinnamon", THEME)
        self.assertIn(sha256(old), table[THEME], "the real table lost the 1.5.4 image's file")
        shipped = b"[org/cinnamon/theme]\nname='CaramOS'\n"
        deb = composed_deb(self.folder(), "caramos-qa-theme", {THEME: shipped}, checksums=table)
        edited = old.replace(b"=", b" =", 1)
        self.assertNotEqual(sha256(edited), sha256(old))
        # A person's file stays: dpkg would ask about it, so the call is an unattended one, as caramos-ota's.
        cases = ((old, shipped, "took over", ()), (edited, edited, "kept user file", UNATTENDED))
        for found, expected, line, options in cases:
            with self.subTest(line=line):
                root = self.fake_root("Cinnamon", ota=False)
                root.mint("Cinnamon")
                root.write(THEME, found)
                output = self.ok(root.dpkg(*options, "--install", str(deb)))
                self.assertIn(f"adopt: {line} {THEME}\n", output)
                self.assertEqual(root.read(THEME).encode("utf-8", "surrogateescape"), expected)
                beside = [path for path in tree(root) if path.startswith(f"{THEME}.")]
                self.assertEqual(beside, [], "a second version stays next to a file that dconf reads")

    def test_upgrade_to_next_test_build(self) -> None:
        for edition, packages in BINARIES.items():
            with self.subTest(edition=edition):
                root = self.fake_root(edition)
                root.install(*(self.debs[package] for package in packages))
                before = {path: (root.base / path).read_bytes() for path in STAMPS}
                folder = self.folder()
                later = [self.next_build(self.debs[package], folder) for package in packages]
                output = self.ok(root.dpkg("--install", *map(str, later)))
                for package in packages:
                    self.assertEqual(root.status(package), "ii", package)
                    self.assertIn(f"\nVersion: {NEXT_BUILD}\n", self.status_stanza(root, package))
                self.assertNotIn("adopt: ", output)
                self.assertEqual({path: (root.base / path).read_bytes() for path in STAMPS}, before)
                for path in TABLES:
                    shipped = (PACKAGE_DIR / "data" / Path(path).name).read_bytes()
                    self.assertEqual((root.base / path).read_bytes(), shipped, path)
                self.purge(root, packages)

    def purge(self, root: FakeRoot, packages: tuple[str, ...]) -> None:
        """Purge them all: nothing of theirs is left."""
        root.purge(*packages)
        self.assertEqual([root.status(package) for package in packages], [""] * len(packages))
        left = [path for path in root.leftovers() if path != DCONF_FLAG]
        self.assertEqual(left, sorted({*self.ota_files, *SEED_OUTPUTS, *MINT_FILES, *ALTERNATIVES, *SYSTEMD_FOLDERS}))

    def next_build(self, deb: Path, folder: Path) -> Path:
        """The same package as the next test build: every `1.7.0~test0-0caramos1` of its control file becomes
        NEXT_BUILD, its own version and the exact dependencies on its siblings alike."""
        built = re.search(r"_(.*)_all\.deb$", deb.name)[1]

        def change(unpacked: Path) -> None:
            control = unpacked / "DEBIAN/control"
            control.write_text(control.read_text(encoding="utf-8").replace(built, NEXT_BUILD), encoding="utf-8")

        target = folder / deb.name.split("_", 1)[0]
        target.mkdir()
        return repacked(deb, target, "", change)

    def status_stanza(self, root: FakeRoot, package: str) -> str:
        text = (root.admindir / "status").read_text(encoding="utf-8")
        return next(stanza for stanza in text.split("\n\n") if stanza.startswith(f"Package: {package}\n")) + "\n"


class Owner:
    """A fake package of another vendor with real files: version 1 ships them as Mint 22.3 has them, version 2 with a
    line more (newest)."""

    def __init__(self, name: str, versions: tuple[str, str], files: dict[str, bytes], links: dict[str, str] = {}):
        self.name, self.versions, self.files, self.links = name, versions, files, links

    def content(self, path: str, version: int) -> bytes:
        return self.files[path] if version == 1 else newest(path, self.files[path])

    def deb(self, folder: Path, version: int) -> Path:
        files = {path: self.content(path, version) for path in self.files}
        place = folder / f"{self.name}-{version}"
        place.mkdir()
        return make_deb(place, self.name, {**files, **{path: (to,) for path, to in self.links.items()}},
                        version=self.versions[version - 1])


class WalkCase(MachineryCase):
    """Install, the owners' updates, an upgrade, a removal and a purge of a small package of ours on a 1.x machine."""

    PACKAGE = "caramos-qa-walk"
    EDITION = ""

    def owners(self) -> list[Owner]:
        raise NotImplementedError

    def machine(self, root: FakeRoot) -> None:
        """What the 1.5.4 image and its migrations left, over the owners' version 1."""
        raise NotImplementedError

    def declarations(self) -> tuple[dict[str, str], dict[str, str], dict[str, bytes], dict[str, list[str]]]:
        """areas, patch files, files of the package, table of known contents."""
        raise NotImplementedError

    def walk(self) -> tuple[FakeRoot, list[Owner], dict[str, str]]:
        """Every step must work as dpkg runs it for a person; returns what each step printed."""
        folder = self.folder()
        owners = self.owners()
        root = self.fake_root(self.EDITION, traced=False, ota=False)
        outputs = {}
        outputs["owners"] = self.ok(root.dpkg("--install", *(str(owner.deb(folder, 1)) for owner in owners)))
        self.machine(root)
        areas, patch_files, files, checksums = self.declarations()
        ours = {
            version: composed_deb(
                folder, self.PACKAGE, files, version=version, areas=areas, patch_files=patch_files,
                checksums=checksums, editions=self.EDITION,
            )
            for version in ("1", "2")
        }
        outputs["install"] = self.ok(root.dpkg("--install", str(ours["1"])))
        self.assertEqual(root.status(self.PACKAGE), "ii")
        self.installed(root, owners, 1)
        outputs["update"] = self.ok(root.dpkg("--install", *(str(owner.deb(folder, 2)) for owner in owners)))
        self.assertEqual([root.status(owner.name) for owner in owners], ["ii"] * len(owners))
        self.assertEqual(root.status(self.PACKAGE), "ii", outputs["update"])
        self.installed(root, owners, 2)
        outputs["upgrade"] = self.ok(root.dpkg("--install", str(ours["2"])))
        self.installed(root, owners, 2)
        outputs["remove"] = self.ok(root.dpkg("--remove", self.PACKAGE))
        self.assertEqual(root.status(self.PACKAGE), "rc")
        self.given_back(root, owners)
        outputs["purge"] = self.ok(root.dpkg("--purge", self.PACKAGE))
        self.assertEqual(root.status(self.PACKAGE), "")
        self.given_back(root, owners)
        for step, output in outputs.items():
            self.assertNotIn("waiting", output, step)
            self.assertNotIn("failed", output, step)
        return root, owners, outputs

    def installed(self, root: FakeRoot, owners: list[Owner], version: int) -> None:
        """What a machine with our package has while the owners are at that version."""
        raise NotImplementedError

    def given_back(self, root: FakeRoot, owners: list[Owner]) -> None:
        """Every file is its owner's newest, byte for byte; no diversion, and nothing beside the files."""
        self.assertEqual(root.diversions(), {})
        for owner in owners:
            for path in owner.files:
                with self.subTest(path=path):
                    self.assertFalse((root.base / path.lstrip("/")).is_symlink(), path)
                    self.assertEqual(self.content(root, path), owner.content(path, 2))
            for path, to in owner.links.items():
                self.assertEqual(os.readlink(root.base / path.lstrip("/")), to, path)
        self.assertEqual([path for path in tree(root) if SIDE_FILE_RE.search(path)], [])

    def content(self, root: FakeRoot, path: str) -> bytes | None:
        place = root.base / path.lstrip("/")
        return root.read(path).encode("utf-8", "surrogateescape") if place.exists() else None


# --- Xfce --------------------------------------------------------------------------------------------------------

PLUGINS = {
    "/usr/share/xfce4/panel/plugins/whiskermenu.desktop": ("xfce4-whiskermenu-plugin", ("2.8.3-1", "2.8.4-1")),
    "/usr/share/xfce4/panel/plugins/docklike.desktop": ("xfce4-docklike-plugin", ("0.4.2-1", "0.4.3-1")),
    "/usr/share/xfce4/panel/plugins/systray.desktop": ("xfce4-panel", ("4.18.4-1", "4.18.5-1")),
}
GOA = "/usr/share/gvfs/remote-volume-monitors/goa.monitor"
IDENTITY = {
    "/usr/lib/os-release": "base-files",
    "/etc/lsb-release": "base-files",
    "/etc/issue": "base-files",
    "/etc/issue.net": "base-files",
    "/etc/linuxmint/info": "mint-info-xfce",
}
OWN_IDENTITY = "/usr/share/caramos-qa-walk/identity"
GRUB_CFG = "/etc/default/grub.d/50_linuxmint.cfg"
GRUB = "/etc/default/grub"
GRUB_LINE = 'GRUB_DISTRIBUTOR="CaramOS"'
MINT_GRUB_LINE = "GRUB_DISTRIBUTOR=`( . /etc/os-release; echo ${NAME:-Ubuntu} ) 2>/dev/null || echo Ubuntu`"
# Mint 22.3 has no Docklike: the 1.5.4 image's file is Docklike's own.
NOT_IN_MINT = {"/usr/share/xfce4/panel/plugins/docklike.desktop": "1.5.4-xfce"}


def series(version: str) -> str:
    return ".".join(version.split(".")[:2])


class XfceWalkTests(WalkCase):
    EDITION = "Xfce"

    def owners(self) -> list[Owner]:
        def mint(path: str) -> bytes:
            return seed_file(NOT_IN_MINT.get(path, "mint22.3-xfce"), path)

        owners = [Owner(name, versions, {path: mint(path)}) for path, (name, versions) in PLUGINS.items()]
        owners.append(Owner("gvfs-backends", ("1.54.0-1", "1.54.1-1"), {GOA: mint(GOA)}))
        base = {path: mint(path) for path, name in IDENTITY.items() if name == "base-files"}
        owners.append(Owner("base-files", ("13ubuntu10", "13ubuntu11"), base, {"/etc/os-release": "../usr/lib/os-release"}))
        owners.append(Owner("mint-info-xfce", ("2025.11.1", "2025.11.2"), {"/etc/linuxmint/info": mint("/etc/linuxmint/info")}))
        owners.append(Owner("ubuntu-system-adjustments", ("2025.1", "2025.2"), {GRUB_CFG: mint(GRUB_CFG)}))
        return owners

    def machine(self, root: FakeRoot) -> None:
        # Migrations of 1.5.4.x: the plugins' files at .distrib, a copy of their own at the path; gvfs's monitor at
        # .distrib, nothing at the path. dpkg-divert as the migrations ran it (test_divert.old_local_diversion).
        for path in PLUGINS:
            copy = b"# CaramOS 1.x: the plugin runs inside the panel\n" + root.read(path).encode()
            old_local_diversion(root, path, copy.decode())
        old_local_diversion(root, GOA, None)
        # The image wrote the identity files, Mint's boot settings and /etc/default/grub in place.
        for path in (*IDENTITY, GRUB_CFG, GRUB):
            root.write(path, seed_file("1.5.4-xfce", path))

    def declarations(self):
        patches, patch_files = [], {}
        for path, (name, versions) in PLUGINS.items():
            group = Path(path).stem
            patches.append(f"{group} {path} {name} local:.distrib")
            owner = seed_file(NOT_IN_MINT.get(path, "mint22.3-xfce"), path)
            patch_files[f"{group}/{series(versions[0])}/{Path(path).name}.patch"] = diff(
                path, owner, with_line(path, owner, "CaramOS walk")
            )
        replace = [f"{path} {name} {OWN_IDENTITY}/{Path(path).name}" for path, name in IDENTITY.items()]
        areas = {
            "10-walk.patches": "\n".join(patches) + "\n",
            "10-walk.hide": f"{GOA} gvfs-backends local:.distrib\n{GRUB_CFG} ubuntu-system-adjustments\n",
            "10-walk.replace": "\n".join(replace) + "\n",
            "10-walk.originals": f"{GRUB_CFG} ubuntu-system-adjustments\n",
            "10-walk.line-back": f"{GRUB}\t{GRUB_LINE}\t{MINT_GRUB_LINE}\n",
        }
        files = {f"{OWN_IDENTITY}/{Path(path).name}": seed_file("1.5.4-xfce", path) for path in IDENTITY}
        # The reference copies of the originals that go back: Mint 22.3's.
        files |= {
            f"/usr/share/caramos/originals/22.3{path}": seed_file("mint22.3-xfce", path) for path in (*IDENTITY, GRUB_CFG)
        }
        checksums = {path: [sha256(seed_file("1.5.4-xfce", path))] for path in (*IDENTITY, GRUB_CFG)}
        return areas, patch_files, files, checksums

    def installed(self, root: FakeRoot, owners: list[Owner], version: int) -> None:
        contents = {path: owner.content(path, version) for owner in owners for path in owner.files}
        for path in PLUGINS:
            self.assertEqual(self.content(root, path), with_line(path, contents[path], "CaramOS walk"), path)
            self.assertEqual(self.content(root, f"{path}.distrib"), contents[path], path)
        self.assertIsNone(self.content(root, GOA))
        self.assertEqual(self.content(root, f"{GOA}.distrib"), contents[GOA])
        for path in IDENTITY:
            self.assertEqual(os.readlink(root.base / path.lstrip("/")), os.path.relpath(
                f"{OWN_IDENTITY}/{Path(path).name}", os.path.dirname(path)), path)
            self.assertEqual(self.content(root, f"{path}.distrib"), contents[path], path)
        self.assertIsNone(self.content(root, GRUB_CFG))
        self.assertEqual(self.content(root, f"{GRUB_CFG}.distrib"), contents[GRUB_CFG])
        self.assertEqual(self.content(root, GRUB), seed_file("mint22.3-xfce", GRUB))
        package = {path: (f"{path}.distrib", self.PACKAGE) for path in (*PLUGINS, GOA, GRUB_CFG, *IDENTITY)}
        self.assertEqual(root.diversions(), package)

    def test_walk_1x_xfce(self) -> None:
        root, owners, outputs = self.walk()
        taken = re.findall(r"^divert: took over the local diversion of (.*)$", outputs["install"], re.MULTILINE)
        self.assertEqual(sorted(taken), sorted([*PLUGINS, GOA]))
        self.assertIn(f"original: put back {GRUB_CFG}\n", outputs["install"])
        self.assertIn(f"original: put back one line of {GRUB}\n", outputs["install"])
        # /etc/default/grub has no owner: Mint's own after the first installation, and never touched again.
        self.assertEqual(self.content(root, GRUB), seed_file("mint22.3-xfce", GRUB))
        for step in ("update", "upgrade", "remove", "purge"):
            self.assertNotIn("original: put back one line", outputs[step], step)


# --- Cinnamon -----------------------------------------------------------------------------------------------------

APPLETS = "/usr/share/cinnamon/applets"
# The eight files that CaramOS patches, by the names of the real lines (20-code.patches); the two of the calendar are
# one group, its callee first.
PATCHED = {
    f"{APPLETS}/grouped-window-list@cinnamon.org/appGroup.js": ("running-dot", "cinnamon-common"),
    "/usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py": ("wallpaper-collection", "cinnamon-common"),
    f"{APPLETS}/calendar@cinnamon.org/calendar.js": ("lunar", "cinnamon-common"),
    f"{APPLETS}/calendar@cinnamon.org/applet.js": ("lunar", "cinnamon-common"),
    "/usr/share/cinnamon/js/misc/inputMethod.js": ("hidden-password", "cinnamon-common"),
    f"{APPLETS}/systray@cinnamon.org/applet.js": ("tray-order", "cinnamon-common"),
    "/usr/share/cinnamon/js/ui/panel.js": ("taskbar-room", "cinnamon-common"),
    "/usr/share/nemo/actions/change-background.nemo_action": ("nemo-menu-spaces", "nemo-data"),
}
MINT_XML = "/usr/share/cinnamon-background-properties/linuxmint.xml"
CINNAMON_OWNERS = {
    "cinnamon-common": ("6.6.1+zena", "6.6.9+zena"),
    "nemo-data": ("6.6.1+zena", "6.6.4+zena"),
    "mint-artwork": ("1.9.1", "1.9.2"),
}


def image_form(path: str) -> bytes:
    """The file as the 1.5.4 Cinnamon image has it. Its calendar.js with the old lunar calendar is kept only as a
    checksum (tools/build/adoption/checksum-only.tsv): a stand-in with marked blocks takes its place."""
    index, blobs = seed_pack()
    if index["1.5.4-cinnamon"]["files"][path]["sha256"] in blobs:
        return seed_file("1.5.4-cinnamon", path)
    if path != f"{APPLETS}/calendar@cinnamon.org/calendar.js":
        raise AssertionError(f"the seed pack lacks the 1.5.4 Cinnamon image's {path}")
    return with_blocks(seed_file("mint22.3-cinnamon", path))


class CinnamonWalkTests(WalkCase):
    EDITION = "Cinnamon"

    def owners(self) -> list[Owner]:
        files: dict[str, dict[str, bytes]] = {name: {} for name in CINNAMON_OWNERS}
        for path, (_, name) in PATCHED.items():
            files[name][path] = seed_file("mint22.3-cinnamon", path)
        files["mint-artwork"][MINT_XML] = seed_file("mint22.3-cinnamon", MINT_XML)
        return [Owner(name, versions, files[name]) for name, versions in CINNAMON_OWNERS.items()]

    def machine(self, root: FakeRoot) -> None:
        root.mint("Cinnamon")
        for path in self.in_place():
            root.write(path, image_form(path))
        (root.base / MINT_XML.lstrip("/")).unlink()

    def in_place(self) -> list[str]:
        return [path for path in PATCHED if image_form(path) != seed_file("mint22.3-cinnamon", path)]

    def declarations(self):
        lines, patch_files = [], {}
        for path, (name, owner) in PATCHED.items():
            lines.append(f"{name} {path} {owner}")
            folder = f"{name}/{series(CINNAMON_OWNERS[owner][0])}"
            mint = seed_file("mint22.3-cinnamon", path)
            patch_files[f"{folder}/{Path(path).name}.patch"] = diff(path, mint, with_line(path, mint, "CaramOS walk"))
            if path in self.in_place():
                # Task 8 writes these for every form it finds: from the owner's file to the form of the image.
                patch_files[f"{folder}/{Path(path).name}.1x-154.patch"] = diff(
                    path, mint, image_form(path)
                )
        areas = {"20-walk.patches": "\n".join(lines) + "\n", "20-walk.hide": f"{MINT_XML} mint-artwork\n"}
        return areas, patch_files, {}, {}

    def installed(self, root: FakeRoot, owners: list[Owner], version: int) -> None:
        contents = {path: owner.content(path, version) for owner in owners for path in owner.files}
        for path in PATCHED:
            self.assertEqual(self.content(root, path), with_line(path, contents[path], "CaramOS walk"), path)
            self.assertEqual(self.content(root, f"{path}.real"), contents[path], path)
        self.assertIsNone(self.content(root, MINT_XML))
        # Deleted by 1.x, it comes back with the owner's next version, at the diverted name.
        self.assertEqual(self.content(root, f"{MINT_XML}.distrib"), None if version == 1 else contents[MINT_XML])
        expected = {path: (f"{path}.real", self.PACKAGE) for path in PATCHED}
        self.assertEqual(root.diversions(), expected | {MINT_XML: (f"{MINT_XML}.distrib", self.PACKAGE)})

    def test_walk_1x_cinnamon(self) -> None:
        self.assertEqual(len(self.in_place()), 6, "the 1.5.4 image had six of the eight files patched in place")
        root, owners, outputs = self.walk()
        applied = re.findall(r"^patch: applied (\S+) ", outputs["install"], re.MULTILINE)
        self.assertEqual(sorted(applied), sorted({name for name, _ in PATCHED.values()}))
        self.assertEqual(sorted(re.findall(r"^patch: applied (\S+) ", outputs["update"], re.MULTILINE)), sorted(applied))


if __name__ == "__main__":
    unittest.main()
