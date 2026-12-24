"""caramos-branding's logos and wallpapers (TC-DEF-08), and the stop for pictures whose source is not confirmed
(TC-PKG-14; plan-phase-2c.md, Task 4).

PayloadTests read payload/caramos-branding/; DebTests read the built caramos-branding .deb and install it in a fake root;
UnconfirmedTests run tools/unconfirmed_copyright.py on the repository's copyright files and on copies of them, with its
list of the pictures the owner accepted (tools/unconfirmed_accepted.tsv);
CreditsTests look for folders of caramos-ota with a CREDITS or COPYING and no stanza of their own.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

from fakepkg import failpoints, make_deb
from harness import KILLED, FakeRoot, debs, ota_deb

PACKAGE_DIR = Path(__file__).resolve().parents[1]
TOP = PACKAGE_DIR.parents[1]
PAYLOAD = PACKAGE_DIR / "payload/caramos-branding"
TOOL = TOP / "tools/unconfirmed_copyright.py"
ACCEPTED = TOP / "tools/unconfirmed_accepted.tsv"
MINT_LOGOS = Path(__file__).resolve().parent / "data/15-mint-logos.overwrite"
ADJUSTMENTS = "usr/share/linuxmint/adjustments"
OURS = "20-caramos.overwrite"
HICOLOR = "usr/share/icons/hicolor"
SIZES = (16, 22, 24, 32, 48, 64, 96, 128, 256, 512)
LOGOS = ("caramos-logo", "caramos-logo-symbolic", "linuxmint-logo-ring-symbolic", "start-here")
# caramos-ota ships this one (its debian/install), and mint-artwork the ring svg in apps/, which the adjustment
# overwrites instead.
NOT_OURS = (f"{HICOLOR}/512x512/apps/caramos-logo.png", f"{HICOLOR}/scalable/apps/linuxmint-logo-ring-symbolic.svg")
PIXMAPS = ("caramos", "caramos-lockup", "caramos-logo-full", "caramos-logo-symbolic", "linuxmint-logo-ring-symbolic",
           "start-here")
RING = "/usr/share/icons/hicolor/scalable/apps/linuxmint-logo-ring-symbolic.svg"
# Mint 22.3's mint-artwork has it; Task 13 ships the reference copy.
MINT_RING = PAYLOAD / "usr/share/caramos/originals/22.3" / RING.lstrip("/")
OUR_LOGO_SVG = f"{HICOLOR}/scalable/apps/caramos-logo-symbolic.svg"
WALLPAPERS = {
    "01-paper-dawn-2k.jpg": "624ea954a428ef03326f96d2402edde8a3ba3c59e5d2370ebab8f1fdb4e9c6cf",
    "02-indigo-night-2k.jpg": "bd2fab5b8342e8e5800d9b4342d5ef499bab98e790f7ed9591b5081e063f78c2",
    "03-sage-mist-2k.jpg": "4786c0e22c71f7d5f451fbfc69d7760626dc63087a519fbf2c0e0fb9ef61078c",
    "04-terracotta-cutout-2k.jpg": "766acdca6df3ce744a55f5f13ea55792c3becdd62d70bb152badc5785bbc3948",
    "05-glass-aurora-2k.jpg": "e7f0c75e984254cd7307910f83f9385499eec8e26acbd3a9f34f8f98842c1ac3",
}
BACKGROUNDS = "usr/share/backgrounds"
# The live medium's files and the pictures of the old overlay: never in the package, and never deleted on 1.x either
# (an account may still show one).
OLD_PICTURES = ("wallpaper.jpg", "wallpaper2.png", "default.jpg", "caramos-wallpaper.png", "caramos-dark.png",
                "caramos-light.png", "elegant-lotus-drawing-stockcake.jpg")
# The files nobody has confirmed the source of today: the five wallpapers, in caramos-branding and in caramos-ota's
# migration 20260804223346, the screenshots of CaramOS Looks that show two of them, eight of its pictures for the Start
# button, the background of the installer's slides (caramos-ota's copy and the ISO's), and the USB boot menu's
# background.
OTA_WALLPAPERS = ("usr/lib/python3/dist-packages/caramos_ota_update/migrations/20260804223346_change_default_wallpaper/"
                  "payload")
PREVIEWS = tuple(f"usr/share/caramos-ota/customize/previews/{folder}{look}-{half}.jpg" for folder in ("", "xfce/")
                 for look in ("caramos", "caramos-classic", "mac") for half in ("dark", "light"))
START_BUTTONS = tuple(f"usr/share/caramos-ota/customize/start/{name}" for name in (
    "glass-1.png", "glass-2.png", "glass-3.png", "square-1.svg", "square-2.svg", "square-3.svg", "square-dark-1.svg",
    "square-dark-2.svg"))
SLIDES = ("usr/share/caramos-ota/slideshow/slides/screenshots/bg.png",)
UNCONFIRMED = {
    *(f"packages/caramos-desktop/debian/copyright.d/40-pictures: {BACKGROUNDS}/caramos/{name}" for name in WALLPAPERS),
    *(f"packages/caramos-ota/debian/copyright: {OTA_WALLPAPERS}/{name}" for name in WALLPAPERS),
    *(f"packages/caramos-ota/debian/copyright: {name}" for name in (*PREVIEWS, *START_BUTTONS, *SLIDES)),
    "assets/grub/copyright: background.png",
    "config/copyright: screenshots/bg.png",
}
NOT_CONFIRMED = ": source not confirmed"
TAKEN = f"{NOT_CONFIRMED}, accepted until it is replaced"
OTA = TOP / "packages/caramos-ota"
# A file that says whose work a folder holds. credits.json is CaramOS Looks' list.
NOTE_RE = re.compile(r"(?:credits|copying|licen[cs]e|notice|authors)(?:[-.](?!py$).*)?", re.IGNORECASE)


def default_copyright(top: Path = TOP) -> list[str]:
    """What the tool reads without arguments: every package's copyright file and copyright.d stanzas, the USB boot
    menu's and the installer slides'. Not the submodules': they have a repository and releases of their own."""
    names = [path for pattern in ("packages/*/debian/copyright", "packages/*/*/debian/copyright",
                                  "packages/*/debian/copyright.d/[0-9][0-9]-*") for path in top.glob(pattern)
             if not path.is_relative_to(top / "packages/caramos-app-center")]
    return sorted(path.relative_to(top).as_posix() for path in names) + ["assets/grub/copyright", "config/copyright"]


# The installer's slides: the ISO's copy, whose pictures config/copyright records (paths relative to the folder), and
# caramos-ota's, which its debian/copyright records.
SLIDESHOW = TOP / "config/includes.chroot/usr/share/ubiquity-slideshow/slides"
OTA_SLIDESHOW = TOP / "packages/caramos-ota/usr/share/caramos-ota/slideshow/slides"
GRUB = TOP / "assets/grub"
PICTURE_RE = re.compile(r".*\.(?:png|jpe?g|svg|gif|webp|bmp|ico|xpm|tga)", re.IGNORECASE)
# A picture named in a slide: src="..." of the html, url(...) of the css.
PICTURE_REF_RE = re.compile(r"""(?:src\s*=\s*["']|url\(\s*["']?)([^"')\s]+)""")


def files_fields(text: str) -> list[list[str]]:
    """The patterns of each Files: field of a DEP-5 text, in order."""
    return [field.split() for field in re.findall(r"^Files:(.*(?:\n[ \t].*)*)", text, re.MULTILINE | re.IGNORECASE)]


def stanza_problems(folder: Path, copyright_file: Path, wildcards: bool) -> list[str]:
    """What is wrong with the record of the pictures in folder: a picture whose stanza is no stanza of its own (none,
    or only "Files: *", or with wildcards=False any pattern with a * or ?), a path named in two stanzas, and a path
    named that is not there."""
    text = copyright_file.read_text(encoding="utf-8")
    problems = []
    for picture in sorted(path for path in folder.rglob("*") if path.is_file() and PICTURE_RE.fullmatch(path.name)):
        name = picture.relative_to(folder).as_posix()
        pattern = stanza_of(text, name)
        if pattern is None or pattern == "*" or (not wildcards and any(char in pattern for char in "*?")):
            problems.append(f"{name}: no stanza of its own")
    named = [pattern for field in files_fields(text) for pattern in field if not any(char in pattern for char in "*?")]
    problems += sorted(f"{name}: named twice" for name in set(named) if named.count(name) > 1)
    problems += [f"{name}: named, but not there" for name in named if not (folder / name).is_file()]
    if not wildcards:
        problems += [f"{pattern}: a wildcard" for field in files_fields(text) for pattern in field
                     if any(char in pattern for char in "*?")]
    return problems


def slide_pictures(folder: Path) -> tuple[set[str], set[str]]:
    """(the pictures in a copy of the slides, the pictures its html and css name), as paths relative to folder. The
    English slides in en/ have <base href="../">, so their paths are relative to the folder as well."""
    pictures = {path.relative_to(folder).as_posix() for path in folder.rglob("*")
                if path.is_file() and PICTURE_RE.fullmatch(path.name)}
    named = set()
    for page in sorted(folder.rglob("*")):
        if page.suffix not in (".html", ".css"):
            continue
        base = page.parent if page.suffix == ".css" else folder
        for ref in PICTURE_REF_RE.findall(page.read_text(encoding="utf-8")):
            if PICTURE_RE.fullmatch(ref.rsplit("/", 1)[-1]):
                named.add(Path(os.path.relpath(os.path.normpath(base / ref), folder)).as_posix())
    return pictures, named


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def png_size(data: bytes) -> tuple[int, int]:
    """Width and height from the IHDR chunk, which the PNG standard puts first."""
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("not a PNG file")
    return struct.unpack(">II", data[16:24])


def overwrite_lines(path: Path) -> list[list[str]]:
    return [line.split() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def glob_regex(pattern: str) -> re.Pattern[str]:
    """glob.glob's meaning of a pattern of mint-adjust.py: * never crosses a /."""
    return re.compile("".join("[^/]*" if char == "*" else re.escape(char) for char in pattern))


def stanza_of(text: str, path: str) -> str | None:
    """The pattern of a DEP-5 text that decides about path: the last one that matches (its * crosses a /)."""
    found = None
    for patterns in files_fields(text):
        for pattern in patterns:
            regex = "".join({"*": ".*", "?": "."}.get(char, re.escape(char)) for char in pattern)
            if re.fullmatch(regex, path, re.DOTALL):
                found = pattern
    return found


def without_stanza(package: Path) -> list[str]:
    """The folders of a package with a CREDITS, COPYING or the like that no stanza of debian/copyright is about: every
    file in them must belong to a stanza that names the folder or something in it, not one of its parents."""
    text = (package / "debian/copyright").read_text(encoding="utf-8")
    missing = []
    for note in sorted(package.rglob("*")):
        folder = note.parent.relative_to(package).as_posix()
        if not note.is_file() or not NOTE_RE.fullmatch(note.name) or folder.split("/")[0] in (".", "debian"):
            continue
        files = [path.relative_to(package).as_posix() for path in note.parent.rglob("*") if path.is_file()]
        if folder not in missing and not all((stanza_of(text, name) or "").startswith(f"{folder}/") for name in files):
            missing.append(folder)
    return missing


def accepted_entries(text: str) -> list[str]:
    """The lines of the list of accepted pictures that name one."""
    return [line for line in text.splitlines() if not line.startswith("#")]


def without_entries(path: Path) -> None:
    """Leave only the comment lines of a copy of the list: nothing is accepted."""
    path.write_text("".join(line for line in path.read_text(encoding="utf-8").splitlines(True)
                            if line.startswith("#")), encoding="utf-8")


def run_tool(*args: str, cwd: Path | None = None, tool: Path = TOOL) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", str(tool), *args], cwd=cwd, capture_output=True, text=True,
                          check=False)


class PayloadTests(unittest.TestCase):
    def test_logo_files(self) -> None:
        expected = {f"{HICOLOR}/{size}x{size}/{folder}/{name}.png"
                    for size in SIZES for folder in ("apps", "places") for name in LOGOS}
        expected |= {f"{HICOLOR}/scalable/{folder}/{name}.svg" for folder in ("apps", "places") for name in LOGOS}
        expected -= set(NOT_OURS)
        expected |= {f"usr/share/pixmaps/{name}.png" for name in PIXMAPS}
        found = {path.relative_to(PAYLOAD).as_posix() for folder in ("usr/share/icons", "usr/share/pixmaps")
                 for path in (PAYLOAD / folder).rglob("*") if not path.is_dir()}
        self.assertEqual(sorted(found), sorted(expected))
        for path in sorted(expected):
            with self.subTest(path=path):
                self.assertTrue((PAYLOAD / path).is_file())

    def test_one_file_per_picture(self) -> None:
        # Review M6: one regular file per drawing in each folder of sizes, the other names are relative links to it
        # inside that folder (gtk-update-icon-cache, GTK and Xfce follow links). The places Mint's adjustments copy a
        # file over stay regular files, since `cp` onto a link would write through it into our own picture, and so do
        # the sources of our lines in 20-caramos.overwrite.
        mint_destinations = [glob_regex(line[1]) for line in overwrite_lines(MINT_LOGOS)]
        sources = {line[0].lstrip("/") for line in overwrite_lines(PAYLOAD / ADJUSTMENTS / OURS)}
        seen: dict[tuple[str, str], str] = {}
        regular: list[tuple[str, tuple[str, str]]] = []
        links = 0
        for folder in ("usr/share/icons", "usr/share/pixmaps"):
            for path in sorted((PAYLOAD / folder).rglob("*")):
                name = path.relative_to(PAYLOAD).as_posix()
                if path.is_dir():
                    continue
                destination = any(pattern.fullmatch(f"/{name}") for pattern in mint_destinations)
                with self.subTest(path=name):
                    if path.is_symlink():
                        links += 1
                        target = path.readlink()
                        self.assertFalse(target.is_absolute())
                        resolved = (path.parent / target).resolve()
                        self.assertTrue(resolved.is_file() and not resolved.is_symlink())
                        group = (path.parent.parent if folder == "usr/share/icons" else path.parent).resolve()
                        self.assertTrue(resolved.is_relative_to(group), "outside its own folder of sizes")
                        self.assertFalse(destination, "a place Mint's adjustments copy a file over is a link")
                        continue
                    group = path.parent.parent.name if folder == "usr/share/icons" else folder
                    checksum = (group, sha256(path))
                    if destination or name in sources:
                        seen.setdefault(checksum, name)
                    else:
                        regular.append((name, checksum))
        for name, checksum in regular:
            with self.subTest(path=name):
                self.assertNotIn(checksum, seen, f"the same bytes as {seen.get(checksum)}: make it a link")
                seen[checksum] = name
        self.assertGreater(links, 60)

    def test_icons_have_the_size_of_their_folder(self) -> None:
        pictures = sorted((PAYLOAD / HICOLOR).glob("*x*/*/*.png"))
        self.assertEqual(len(pictures), len(SIZES) * 2 * len(LOGOS) - 1)
        for path in pictures:
            with self.subTest(path=path.relative_to(PAYLOAD).as_posix()):
                width, height = path.parent.parent.name.split("x")
                self.assertEqual(png_size(path.read_bytes()), (int(width), int(height)))

    def test_destinations_are_mints(self) -> None:
        mint = overwrite_lines(MINT_LOGOS)
        ours = overwrite_lines(PAYLOAD / ADJUSTMENTS / OURS)
        self.assertEqual(len(mint), 17)
        self.assertEqual([len(line) for line in ours], [2] * 18)
        # Character by character, in Mint's order: mint-adjust.py keys on the text of a destination, and the last
        # file to name it wins (the survey, 1.5).
        self.assertEqual([line[1] for line in ours[:17]], [line[1] for line in mint])
        for (source, _), (mint_source, _) in zip(ours[:17], mint, strict=True):
            size = re.fullmatch(r"/usr/share/mint-artwork/logos/(?:(\d+)\.png|scalable\.svg)", mint_source)
            self.assertIsNotNone(size, mint_source)
            folder = f"{size[1]}x{size[1]}" if size[1] else "scalable"
            ending = "png" if size[1] else "svg"
            self.assertEqual(source, f"/{HICOLOR}/{folder}/apps/start-here.{ending}")
        self.assertEqual(ours[17], [f"/{OUR_LOGO_SVG}", RING])
        destinations = [glob_regex(line[1]) for line in ours]
        for source, _ in ours:
            with self.subTest(source=source):
                self.assertTrue((PAYLOAD / source.lstrip("/")).is_file(), "not a file of the payload")
                self.assertFalse((PAYLOAD / source.lstrip("/")).is_symlink())
                overwritten = [pattern.pattern for pattern in destinations if pattern.fullmatch(source)]
                self.assertEqual(overwritten, [], "a line overwrites the source of another")

    def test_file_sorts_after_mints(self) -> None:
        names = [path.name for path in (PAYLOAD / ADJUSTMENTS).iterdir()]
        self.assertEqual(names, [OURS])
        # mint-adjust.py: sorted(os.listdir(...)), and a later line for the same destination wins.
        self.assertEqual(sorted([MINT_LOGOS.name, OURS]), [MINT_LOGOS.name, OURS])

    def test_wallpapers(self) -> None:
        caramos = PAYLOAD / BACKGROUNDS / "caramos"
        for name, checksum in WALLPAPERS.items():
            with self.subTest(name=name):
                self.assertFalse((caramos / name).is_symlink())
                self.assertEqual(sha256(caramos / name), checksum)
        links = {caramos / "default.png": "03-sage-mist-2k.jpg"}
        links |= {PAYLOAD / BACKGROUNDS / "CaramOS" / name: f"../caramos/{name}" for name in WALLPAPERS}
        self.assertEqual(sorted((PAYLOAD / BACKGROUNDS / "CaramOS").iterdir()), sorted(links)[:5])
        for link, target in links.items():
            with self.subTest(link=link.relative_to(PAYLOAD).as_posix()):
                self.assertTrue(link.is_symlink())
                self.assertEqual(link.readlink().as_posix(), target)
                self.assertTrue((link.parent / target).resolve().is_file())


class DebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        found = {deb.name.split("_", 1)[0]: deb for deb in debs()}
        cls.branding = found["caramos-branding"]
        cls.common = found["caramos-settings-common"]
        tar = subprocess.run(["dpkg-deb", "--fsys-tarfile", str(cls.branding)], capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(tar)) as archive:
            cls.members = {member.name.removeprefix("./").rstrip("/"): member for member in archive.getmembers()}

    def test_nothing_from_the_live_medium(self) -> None:
        names = {path.rsplit("/", 1)[-1] for path in self.members}
        # The boot screen's own single frame; the live medium's animation has many.
        self.assertEqual(sorted(name for name in names if name.startswith(("mintubiquity", "animation-"))),
                         ["animation-0001.png"])
        self.assertNotIn(".gitkeep", names)
        for name in OLD_PICTURES:
            self.assertNotIn(f"{BACKGROUNDS}/caramos/{name}", self.members)
        for path in NOT_OURS:
            self.assertNotIn(path, self.members)

    def test_pictures_in_the_deb(self) -> None:
        for name, target in {"caramos/default.png": "03-sage-mist-2k.jpg",
                             **{f"CaramOS/{name}": f"../caramos/{name}" for name in WALLPAPERS}}.items():
            with self.subTest(link=name):
                member = self.members[f"{BACKGROUNDS}/{name}"]
                self.assertTrue(member.issym())
                self.assertEqual(member.linkname, target)
        for name in WALLPAPERS:
            self.assertTrue(self.members[f"{BACKGROUNDS}/caramos/{name}"].isfile())
        self.assertTrue(self.members[f"{ADJUSTMENTS}/{OURS}"].isfile())

    def root(self, *packages: Path) -> FakeRoot:
        """A Mint Cinnamon with Mint's ring logo (mint-artwork), caramos-ota's files and these packages."""
        tmp = tempfile.TemporaryDirectory(prefix="caramos-pictures-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "root").mkdir()
        (base / "debs").mkdir()
        root = FakeRoot(base / "root")
        self.addCleanup(root.close)
        root.extract(ota_deb())
        root.mint()
        root.install(make_deb(base / "debs", "mint-artwork", {RING: MINT_RING.read_bytes()}))
        root.install(*packages)
        return root

    def debs_with_failpoints(self) -> tuple[Path, Path]:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-pictures-failpoints-")
        self.addCleanup(tmp.cleanup)
        return failpoints(self.common, Path(tmp.name)), failpoints(self.branding, Path(tmp.name))

    def assert_mints_ring(self, root: FakeRoot) -> None:
        self.assertEqual(hashlib.md5((root.base / RING.lstrip("/")).read_bytes()).hexdigest(),
                         hashlib.md5(MINT_RING.read_bytes()).hexdigest())
        self.assertEqual(sorted(path.name for path in (root.base / RING.lstrip("/")).parent.glob("*.caramos-new")), [])

    def test_removed_gives_mints_logo_back(self) -> None:
        root = self.root(self.common, self.branding)
        # What mint-adjust.py does with our line at the next boot or icon update.
        root.write(RING, (PAYLOAD / OUR_LOGO_SVG).read_bytes())
        result = root.dpkg("--remove", "caramos-branding")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"original: put back {RING}", result.stdout)
        self.assert_mints_ring(root)

    def test_removed_keeps_a_persons_logo(self) -> None:
        root = self.root(self.common, self.branding)
        root.write(RING, "<svg>somebody's own</svg>\n")
        result = root.dpkg("--remove", "caramos-branding")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(root.read(RING), "<svg>somebody's own</svg>\n")

    def test_removal_killed_anywhere(self) -> None:
        killed = 0
        for kill_at in range(1, 40):
            common, branding = self.debs_with_failpoints()
            root = self.root(common, branding)
            root.write(RING, (PAYLOAD / OUR_LOGO_SVG).read_bytes())
            result = root.dpkg("--remove", "caramos-branding", kill_at=kill_at)
            if result.returncode != KILLED:
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assert_mints_ring(root)
                break
            killed += 1
            again = root.dpkg("--remove", "caramos-branding")
            with self.subTest(kill_at=kill_at):
                self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
                self.assertEqual(root.status("caramos-branding"), "rc")
                self.assert_mints_ring(root)
        self.assertGreater(killed, 0, "no call was killed: the sweep tested nothing")

    def test_trigger_in_a_fake_root_runs_nothing(self) -> None:
        # Mint's tool works on / only: in a fake root ($DPKG_ROOT) the trigger must leave it alone.
        root = self.root(self.common, self.branding)
        marker = root.base / "tmp/mint-adjust-ran"
        root.write("/usr/lib/linuxmint/mintsystem/mint-adjust.py", f"#!/bin/sh\ntouch {marker}\n", 0o755)
        tmp = tempfile.TemporaryDirectory(prefix="caramos-pictures-icons-")
        self.addCleanup(tmp.cleanup)
        result = root.dpkg("--install", str(make_deb(Path(tmp.name), "an-icon-theme",
                                                       {"/usr/share/icons/X/index.theme": "[Icon Theme]\n"})))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(root.status("caramos-branding"), "ii")
        self.assertFalse(marker.exists())


class CreditsTests(unittest.TestCase):
    """Somebody else's work that comes with its CREDITS or COPYING gets a stanza in caramos-ota's debian/copyright."""

    def test_every_folder_with_credits_has_a_stanza(self) -> None:
        self.assertEqual(without_stanza(OTA), [], "folders with CREDITS or COPYING and no stanza of their own in "
                                                  "packages/caramos-ota/debian/copyright")

    def test_the_check_sees_a_missing_stanza(self) -> None:
        everything = "Files: *\nCopyright: me\nLicense: GPL-3+\n"
        cases = ((everything, ["usr/share/themes/x"]),
                 (f"{everything}\nFiles: usr/share/themes/*\nCopyright: y\nLicense: GPL-3\n", ["usr/share/themes/x"]),
                 (f"{everything}\nFiles: usr/share/themes/x/COPYING\nCopyright: y\nLicense: GPL-3\n",
                  ["usr/share/themes/x"]),
                 (f"Files: usr/share/themes/x/*\nCopyright: y\nLicense: GPL-3\n\n{everything}",
                  ["usr/share/themes/x"]),
                 (f"{everything}\nFiles: usr/share/a/*\n usr/share/themes/x/*\nCopyright: y\nLicense: GPL-3\n", []))
        for note in ("CREDITS", "COPYING", "CREDITS-THEME", "LICENSE.md", "credits.json"):
            for text, missing in cases:
                with self.subTest(note=note, text=text), tempfile.TemporaryDirectory(prefix="caramos-credits-") as tmp:
                    package = Path(tmp)
                    theme = package / "usr/share/themes/x"
                    (theme / "gtk-3.0").mkdir(parents=True)
                    (package / "debian").mkdir()
                    (package / "debian/copyright").write_text(text, encoding="utf-8")
                    (theme / note).write_text("by y\n", encoding="utf-8")
                    (theme / "gtk-3.0/gtk.css").write_text("", encoding="utf-8")
                    self.assertEqual(without_stanza(package), missing)


class SlideshowTests(unittest.TestCase):
    """The installer's slides (TC-PKG-14): every picture has a source written down, and every one is shown."""

    def test_slideshow_pictures_have_a_stanza(self) -> None:
        self.assertEqual(stanza_problems(SLIDESHOW, TOP / "config/copyright", wildcards=False), [])
        self.assertEqual(stanza_problems(GRUB, GRUB / "copyright", wildcards=True), [])
        # Every other picture under config/ is the CaramOS logo as the installer's icon: a copy, byte for byte, of a file
        # of caramos-branding with a stanza there.
        branding = PACKAGE_DIR / "payload/caramos-branding"
        stanzas = (PACKAGE_DIR / "debian/copyright.d/40-pictures").read_text(encoding="utf-8")
        known = {sha256(path) for path in branding.rglob("*.png")
                 if stanza_of(stanzas, path.relative_to(branding).as_posix())}
        stray = sorted(path.relative_to(TOP).as_posix() for path in (TOP / "config").rglob("*")
                       if path.is_file() and PICTURE_RE.fullmatch(path.name) and not path.is_relative_to(SLIDESHOW)
                       and sha256(path) not in known)
        self.assertEqual(stray, [])

    def test_a_picture_without_a_stanza_fails(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-slides-")
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name) / "slides"
        shutil.copytree(SLIDESHOW, folder)
        record = Path(tmp.name) / "copyright"
        text = (TOP / "config/copyright").read_text(encoding="utf-8")
        record.write_text(text, encoding="utf-8")
        self.assertEqual(stanza_problems(folder, record, wildcards=False), [])
        (folder / "icons-app/new.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        self.assertEqual(stanza_problems(folder, record, wildcards=False), ["icons-app/new.png: no stanza of its own"])
        for pattern in ("*", "icons-app/*", "icons-app/new.pn?"):
            with self.subTest(pattern=pattern):
                record.write_text(f"{text}\nFiles: {pattern}\nCopyright: me\nLicense: GPL-3+\n", encoding="utf-8")
                self.assertIn("icons-app/new.png: no stanza of its own", stanza_problems(folder, record, False))
        # Named twice, and named but gone.
        (folder / "icons-app/new.png").unlink()
        record.write_text(f"{text}\nFiles: screenshots/bg.png\n gone.png\nCopyright: me\nLicense: GPL-3+\n",
                          encoding="utf-8")
        self.assertEqual(stanza_problems(folder, record, wildcards=False),
                         ["screenshots/bg.png: named twice", "gone.png: named, but not there"])
        # In assets/grub a pattern may decide, but not "Files: *".
        grub = Path(tmp.name) / "grub"
        shutil.copytree(GRUB, grub)
        (grub / "new.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        self.assertEqual(stanza_problems(grub, grub / "copyright", wildcards=True), ["new.png: no stanza of its own"])

    def test_no_unused_slide_picture(self) -> None:
        # Both copies: the ISO's and caramos-ota's. A picture no slide shows has no business on the ISO, and a slide
        # that names a picture that is not there shows a broken image.
        for folder in (SLIDESHOW, OTA_SLIDESHOW):
            with self.subTest(folder=folder.relative_to(TOP).as_posix()):
                pictures, named = slide_pictures(folder)
                self.assertEqual(sorted(pictures - named), [], "pictures that no slide shows")
                self.assertEqual(sorted(named - pictures), [], "pictures that a slide names but are not there")

    def test_no_logo_of_another_company(self) -> None:
        # Row 40 of the owner's table (23/12/2026): the slides name other companies' apps and sites in plain text.
        for folder in (SLIDESHOW, OTA_SLIDESHOW):
            with self.subTest(folder=folder.relative_to(TOP).as_posix()):
                self.assertEqual(slide_pictures(folder)[0], {"icons-app/caramos-logo.png",
                                                             "icons-app/fcitx-lotus-README.svg", "screenshots/bg.png",
                                                             "screenshots/caramos-logo.png"})

    def test_both_copies_show_the_same_pictures(self) -> None:
        for name in sorted(slide_pictures(SLIDESHOW)[0]):
            with self.subTest(name=name):
                self.assertEqual(sha256(SLIDESHOW / name), sha256(OTA_SLIDESHOW / name))


class UnconfirmedTests(unittest.TestCase):
    def copy(self, text: str, name: str = "copyright") -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-unconfirmed-")
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / name
        path.write_text(text, encoding="utf-8")
        return path

    def lines(self, result: subprocess.CompletedProcess[str]) -> list[str]:
        return result.stdout.splitlines()

    def test_unconfirmed_is_reported(self) -> None:
        # Every one is printed, and the owner accepted them all (23/12/2026): no release stops for them.
        result = run_tool(cwd=Path("/"))
        self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
        self.assertEqual(sorted(self.lines(result)), sorted(f"{entry}{TAKEN}" for entry in UNCONFIRMED))

    def test_the_list_says_who_decided(self) -> None:
        text = ACCEPTED.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# "))
        comments = " ".join(line.lstrip("# ") for line in text.splitlines() if line.startswith("#"))
        self.assertIn("the owner of the project, 23/12/2026: released as they are, to be replaced later", comments)
        self.assertEqual(sorted(line.replace("\t", ": ") for line in accepted_entries(text)), sorted(UNCONFIRMED))

    def test_a_picture_that_is_not_accepted_stops(self) -> None:
        # Each line of the list lets one picture pass and no other.
        tree, tool = self.tree()
        accepted = tree / "tools" / ACCEPTED.name
        text = accepted.read_text(encoding="utf-8")
        for line in accepted_entries(text):
            with self.subTest(line=line):
                accepted.write_text(text.replace(f"{line}\n", ""), encoding="utf-8")
                result = run_tool(tool=tool)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                entry = line.replace("\t", ": ")
                stopping = [found for found in self.lines(result) if not found.endswith(TAKEN)]
                self.assertEqual(stopping, [f"{entry}{NOT_CONFIRMED}"])
                self.assertEqual(self.lines(result)[-1], stopping[0])  # last: the end of a long output is what is read
                self.assertEqual(len(self.lines(result)), len(UNCONFIRMED))
                self.assertIn("Error: 1 pictures or files", result.stderr)
        without_entries(accepted)
        result = run_tool(tool=tool)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(sorted(self.lines(result)), sorted(f"{entry}{NOT_CONFIRMED}" for entry in UNCONFIRMED))

    def test_a_name_counts_only_in_its_own_file(self) -> None:
        # The same path in another copyright file, and one that only begins or ends like an accepted one.
        tree, tool = self.tree()
        record = tree / "assets/grub/copyright"
        text = record.read_text(encoding="utf-8")
        for path in ("screenshots/bg.png", "background.png.bak", "x/background.png", "Background.png", "*.png"):
            with self.subTest(path=path):
                record.write_text(f"{text}\nFiles: {path}\nCopyright: unconfirmed\nLicense: unconfirmed\n",
                                  encoding="utf-8")
                result = run_tool(tool=tool)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"assets/grub/copyright: {path}{NOT_CONFIRMED}", self.lines(result))

    def test_a_line_that_is_not_needed_any_more(self) -> None:
        tree, tool = self.tree()
        accepted = tree / "tools" / ACCEPTED.name
        text = accepted.read_text(encoding="utf-8")
        number = text.splitlines().index("config/copyright\tscreenshots/bg.png") + 1
        record = tree / "config/copyright"
        before = record.read_text(encoding="utf-8")
        for change, after in (
                ("it got a source", re.sub(r"^(License|Copyright): unconfirmed$", r"\1: GPL-3+", before,
                                           flags=re.MULTILINE)),
                ("it was renamed", before.replace("Files: screenshots/bg.png", "Files: screenshots/new.png"))):
            with self.subTest(change=change):
                self.assertNotEqual(after, before)
                record.write_text(after, encoding="utf-8")
                result = run_tool(tool=tool)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn(f"Error: tools/{ACCEPTED.name}: line {number}: config/copyright: screenshots/bg.png",
                              result.stderr)
                self.assertIn("delete this line", result.stderr)
                self.assertEqual(result.stderr.count("delete this line"), 1)
                # With FILE arguments the other files are not read: nothing is known about their lines.
                self.assertEqual(run_tool(str(tree / "assets/grub/copyright"), tool=tool).returncode, 0)
        record.write_text(before, encoding="utf-8")
        self.assertEqual(run_tool(tool=tool).returncode, 0)
        # A file that cannot be read says nothing about its pictures: no line is called needless.
        record.write_text("nothing\n", encoding="utf-8")
        result = run_tool(tool=tool)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("delete this line", result.stderr)

    def test_the_list_must_be_there_and_exact(self) -> None:
        tree, tool = self.tree()
        accepted = tree / "tools" / ACCEPTED.name
        good = accepted.read_bytes()
        confirmed = str(self.copy("Files: a.png\nCopyright: me\nLicense: GPL-3+\n"))
        entry = b"config/copyright\tscreenshots/bg.png\n"
        self.assertIn(entry, good)
        for problem, data in (
                ("missing", None), ("not UTF-8", good + b"# \xff\n"), ("a byte order mark", b"\xef\xbb\xbf" + good),
                ("twice", good + entry), ("an empty line", good + b"\n"),
                ("no tab", good + b"config/copyright a.png\n"),
                ("one field", good + b"config/copyright\n"), ("no path", good + b"config/copyright\t\n"),
                ("no file", good + b"\ta.png\n"), ("three fields", good + b"config/copyright\ta.png\twhy\n"),
                ("a space", good + b"config/copyright\ta.png \n"), ("a carriage return", good.replace(b"\n", b"\r\n")),
                ("a pattern", good + b"config/copyright\tscreenshots/*\n"),
                ("a pattern", good + b"config/copyright\tscreenshots/bg.pn?\n"),
                ("a pattern", good + b"config/*\tscreenshots/bg.png\n")):
            with self.subTest(problem=problem, data=data and data[-50:]):
                accepted.unlink(missing_ok=True)
                if data is not None:
                    accepted.write_bytes(data)
                # With FILE arguments as well, also when nothing in them is unconfirmed.
                for args in ((), (confirmed,)):
                    result = run_tool(*args, tool=tool)
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                    self.assertIn(f"Error: tools/{ACCEPTED.name}: ", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertNotIn("delete this line", result.stderr)
        accepted.unlink()
        accepted.mkdir()  # a folder is no file
        self.assertEqual(run_tool(tool=tool).returncode, 2)

    def test_accepted_with_file_arguments(self) -> None:
        # The repository's own file counts as itself however it is written; one of the same name elsewhere does not.
        for name, cwd in (("config/copyright", TOP), (str(TOP / "config/copyright"), Path("/")),
                          ("../config/copyright", TOP / "tools")):
            with self.subTest(name=name):
                result = run_tool(name, cwd=cwd)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.lines(result), [f"{name}: screenshots/bg.png{TAKEN}"])
        elsewhere = self.copy("").parent
        (elsewhere / "config").mkdir()
        shutil.copy2(TOP / "config/copyright", elsewhere / "config/copyright")
        result = run_tool("config/copyright", cwd=elsewhere)
        self.assertEqual((result.returncode, self.lines(result)),
                         (1, [f"config/copyright: screenshots/bg.png{NOT_CONFIRMED}"]))

    def test_copies_with_a_licence_pass(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-unconfirmed-")
        self.addCleanup(tmp.cleanup)
        copies = []
        for name in default_copyright():
            text = (TOP / name).read_text(encoding="utf-8")
            copy = Path(tmp.name) / name.replace("/", "_")
            copy.write_text(re.sub(r"^(License|Copyright): unconfirmed$", r"\1: GPL-3+", text, flags=re.MULTILINE),
                            encoding="utf-8")
            copies.append(str(copy))
        result = run_tool(*copies)
        self.assertEqual((result.returncode, result.stdout), (0, ""), result.stderr)

    def test_missing_file(self) -> None:
        result = run_tool(str(self.copy("") .parent / "nothing"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("nothing", result.stderr)

    def test_unreadable_file(self) -> None:
        path = self.copy("Files: x\nCopyright: me\nLicense: GPL-3+\n")
        path.write_bytes(b"Files: x\nCopyright: \xff\nLicense: GPL-3+\n")
        self.assertEqual(run_tool(str(path)).returncode, 2)
        self.assertEqual(run_tool(str(path.parent)).returncode, 2)  # a folder is no file

    def test_empty_file(self) -> None:
        self.assertEqual(run_tool(str(self.copy("\n# nothing but a comment\n"))).returncode, 2)

    def test_stanza_without_licence(self) -> None:
        for text in ("Files: x.png\nCopyright: me\n", "Files: x.png\nCopyright: me\nLicense:\n text only\n"):
            with self.subTest(text=text):
                result = run_tool(str(self.copy(f"Files: *\nCopyright: me\nLicense: GPL-3+\n\n{text}")))
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_files_over_several_lines(self) -> None:
        path = self.copy("Files: a.png\n b.png\n\tc.png d.png\nCopyright: unconfirmed\nLicense: unconfirmed\n Nobody knows.\n")
        result = run_tool(str(path))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.lines(result), [f"{path}: {name}: source not confirmed"
                                              for name in ("a.png", "b.png", "c.png", "d.png")])

    def test_comments(self) -> None:
        # A comment line is no field and ends no stanza (deb822(5)); a commented-out licence counts for nothing.
        path = self.copy("Files: a.png\n# b.png is gone\n c.png\nCopyright: me\n# License: GPL-3+\nLicense: unconfirmed\n")
        result = run_tool(str(path))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(self.lines(result), [f"{path}: {name}: source not confirmed" for name in ("a.png", "c.png")])
        commented = self.copy("Files: a.png\nCopyright: me\n# License: unconfirmed\nLicense: GPL-3+\n")
        self.assertEqual(run_tool(str(commented)).returncode, 0)

    def test_two_licences(self) -> None:
        for licence in ("GPL-3+ or unconfirmed", "unconfirmed and GPL-3+", "(GPL-2+ or Unconfirmed), MIT"):
            with self.subTest(licence=licence):
                result = run_tool(str(self.copy(f"Files: a.png\nCopyright: me\nLicense: {licence}\n")))
                self.assertEqual((result.returncode, len(self.lines(result))), (1, 1), result.stderr)
        # The text of a licence may say the word: only the name on the License: line counts.
        text = "Files: a.png\nCopyright: me\nLicense: GPL-3+\n Not unconfirmed.\n"
        self.assertEqual(run_tool(str(self.copy(text))).returncode, 0)
        # A field twice in one stanza: which one counts is anybody's guess.
        twice = "Files: a.png\nCopyright: me\nLicense: GPL-3+\nlicense: unconfirmed\n"
        self.assertEqual(run_tool(str(self.copy(twice))).returncode, 2)

    def test_errors_win_over_reports(self) -> None:
        bad = self.copy("Files: x.png\nCopyright: me\n")
        unconfirmed = self.copy("Files: a.png\nCopyright: me\nLicense: unconfirmed\n")
        result = run_tool(str(unconfirmed), str(bad))
        self.assertEqual(result.returncode, 2)
        self.assertEqual(len(self.lines(result)), 1)

    def test_unknown_licence_names_stop(self) -> None:
        # Only names somebody has vetted pass (KNOWN_LICENCES): a typo of `unconfirmed`, an unknown word, two names
        # glued together or a name with an invisible character in it is an error, not a pass.
        for licence in ("unknown", "not-confirmed", "unconfirmd", "unconfirmed.", "GPL-3+/unconfirmed",
                        "GPL-3+;unconfirmed", "GPL-3+ or Proprietary", "MIT (each crate's own)", "GPL-3+ with X exception"):
            with self.subTest(licence=licence):
                result = run_tool(str(self.copy(f"Files: a.png\nCopyright: me\nLicense: {licence}\n text\n")))
                self.assertEqual((result.returncode, result.stdout), (2, ""), result.stderr)
        for hidden in ("un\u00adconfirmed", "unconfirmed\u200b", "GPL\u20603+"):
            with self.subTest(hidden=hidden.encode("unicode_escape")):
                result = run_tool(str(self.copy(f"Files: a.png\nCopyright: me\nLicense: {hidden}\n")))
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("invisible character", result.stderr)

    def test_known_names_pass(self) -> None:
        for licence in ("GPL-3+", "gpl-3+", "Expat and BSD-2-clause", "(MIT or Apache-2.0), GPL-2+", "OFL-1.1"):
            with self.subTest(licence=licence):
                result = run_tool(str(self.copy(f"Files: a.png\nCopyright: me\nLicense: {licence}\n")))
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_byte_order_mark(self) -> None:
        result = run_tool(str(self.copy("\ufeffFiles: a.png\nCopyright: me\nLicense: unconfirmed\n")))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("byte order mark", result.stderr)

    def test_unknown_fields_stop(self) -> None:
        for text in ("File: a.png\nCopyright: me\nLicense: unconfirmed\n",
                     "Flies: a.png\nCopyright: me\nLicense: unconfirmed\n",
                     "Files: a.png\nCopyright: me\nLicense: GPL-3+\nLicence: unconfirmed\n",
                     "Files: a.png\nCopyright: me\nLicense: GPL-3+\nX-Source: somewhere\n",
                     "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\nLicence: x\n\n"
                     "Files: *\nCopyright: me\nLicense: GPL-3+\n",
                     "License: GPL-3+\nFiles-Excluded: a.png\n text\n"):
            with self.subTest(text=text):
                result = run_tool(str(self.copy(text)))
                self.assertEqual((result.returncode, result.stdout), (2, ""), result.stderr)

    def test_paragraph_kinds(self) -> None:
        files = "Files: *\nCopyright: me\nLicense: GPL-3+\n"
        header = "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\nUpstream-Name: x\n"
        for text in (f"{files}\n{header}",  # a header that is not the first paragraph
                     f"{files}\nComment: a paragraph of nothing\n",
                     f"{files}\nUpstream-Name: x\nSource: y\n",  # a header without Format:
                     f"{files}\nLicense: not-a-licence\n Its text.\n",
                     f"{files}\nLicense: GPL-3+ or MIT\n Two texts in one.\n"):
            with self.subTest(text=text):
                self.assertEqual(run_tool(str(self.copy(text))).returncode, 2)
        good = f"{header}\n{files}\nLicense: GPL-3+\n Its text.\nComment: The text.\n"
        self.assertEqual(run_tool(str(self.copy(good))).returncode, 0)
        # A stand-alone licence called `unconfirmed`, and a header that says it, are reported too.
        for text in (f"{files}\nLicense: unconfirmed\n Nobody knows.\n",
                     f"{header}License: unconfirmed\n\n{files}", f"{header}Copyright: unconfirmed\n\n{files}"):
            with self.subTest(text=text):
                result = run_tool(str(self.copy(text)))
                self.assertEqual((result.returncode, len(self.lines(result))), (1, 1), result.stderr)

    def test_unconfirmed_holder(self) -> None:
        # The owner may know the licence and still not the holder: that stops as well.
        for holder in ("unconfirmed", "Unconfirmed (drawn by somebody)", "2026 X\n           unconfirmed", "unconfirmd",
                       "2026unconfirmed",
                       "unknown", "2026 Unknown", "not confirmed yet", "TODO", "?"):
            with self.subTest(holder=holder):
                result = run_tool(str(self.copy(f"Files: a.png b.png\nCopyright: {holder}\nLicense: CC0-1.0\n")))
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(len(self.lines(result)), 2)
        # A note behind a name is no missing holder.
        noted = "Files: a.png\nCopyright: 2026 X (not confirmed whether that is Y)\nLicense: CC0-1.0\n"
        self.assertEqual(run_tool(str(self.copy(noted))).returncode, 0)
        for text in ("Files: a.png\nCopyright:\nLicense: GPL-3+\n", "Files: a.png\nLicense: GPL-3+\n"):
            with self.subTest(text=text):
                self.assertEqual(run_tool(str(self.copy(text))).returncode, 2)

    def test_repository_files_parse(self) -> None:
        # Every copyright file the tool reads is one it can vouch for: the only output is the list of reports.
        result = run_tool()
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_caramos_ota_ships_the_same_wallpapers(self) -> None:
        for name, checksum in WALLPAPERS.items():
            with self.subTest(name=name):
                self.assertEqual(sha256(TOP / "packages/caramos-ota" / OTA_WALLPAPERS / name), checksum)

    def tree(self) -> tuple[Path, Path]:
        """A copy of the tool, its list and every copyright file it reads; (top, tool)."""
        tmp = tempfile.TemporaryDirectory(prefix="caramos-unconfirmed-tree-")
        self.addCleanup(tmp.cleanup)
        tree = Path(tmp.name)
        (tree / "tools").mkdir()
        shutil.copy2(TOOL, tree / "tools")
        shutil.copy2(ACCEPTED, tree / "tools")
        for name in default_copyright():
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(TOP / name, tree / name)
        return tree, tree / "tools" / TOOL.name

    def test_default_files_must_be_there(self) -> None:
        tree, tool = self.tree()
        self.assertEqual(default_copyright(tree), default_copyright())
        self.assertEqual(run_tool(tool=tool).returncode, 0)
        # A stanza file of copyright.d is found by its name; the copyright files must be there.
        for name in (name for name in default_copyright() if "/copyright.d/" not in name):
            with self.subTest(missing=name):
                moved = (tree / name).rename(tree / "aside")
                result = run_tool(tool=tool)
                moved.rename(tree / name)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn(f"{name}: missing", result.stderr)
        # Without any stanza file left, copyright.d is named.
        stanzas = tree / "packages/caramos-desktop/debian/copyright.d"
        for path in stanzas.iterdir():
            path.unlink()
        result = run_tool(tool=tool)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("packages/caramos-desktop/debian/copyright.d", result.stderr)

    def test_every_package_is_read(self) -> None:
        # A package nobody lists is read all the same: packages/<name>/debian and packages/<name>/<v>/debian.
        tree, tool = self.tree()
        for folder in ("packages/new-package/debian", "packages/new-package/2.0/debian"):
            with self.subTest(folder=folder):
                (tree / folder).mkdir(parents=True)
                result = run_tool(tool=tool)
                self.assertEqual(result.returncode, 2)
                self.assertIn(f"{folder}/copyright: missing", result.stderr)
                (tree / folder / "copyright").write_text(
                    "Files: icons/x.png\nCopyright: unconfirmed\nLicense: unconfirmed\n", encoding="utf-8")
                result = run_tool(tool=tool)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"{folder}/copyright: icons/x.png: source not confirmed", self.lines(result))
                (tree / folder / "copyright").write_text("Files: *\nCopyright: me\nLicense: GPL-3+\n",
                                                          encoding="utf-8")
        # Its copyright.d too, and an empty one is an error.
        stanzas = tree / "packages/new-package/debian/copyright.d"
        stanzas.mkdir()
        self.assertIn("packages/new-package/debian/copyright.d", run_tool(tool=tool).stderr)
        (stanzas / "10-x").write_text("Files: y.png\nCopyright: me\nLicense: unconfirmed\n", encoding="utf-8")
        self.assertIn("packages/new-package/debian/copyright.d/10-x: y.png: source not confirmed",
                      self.lines(run_tool(tool=tool)))
        # A folder of patches over somebody else's source (fcitx5, opensc) has no debian/ and is not read.
        shutil.rmtree(stanzas)
        self.assertEqual(run_tool(tool=tool).returncode, 0)
        (tree / "packages/patches-only").mkdir()
        self.assertEqual(run_tool(tool=tool).returncode, 0)

    def test_the_answer_does_not_depend_on_the_submodule(self) -> None:
        # The ISO build of a tag checks the App Center's submodule out, a plain clone does not: a licence name that this
        # repository does not know would stop every tag, and nobody would have seen it before.
        listed = subprocess.run(["git", "config", "-f", str(TOP / ".gitmodules"), "--get-regexp", r"\.path$"],
                                capture_output=True, text=True, check=True).stdout
        self.assertEqual([line.split()[1] for line in listed.splitlines()], ["packages/caramos-app-center"])
        tree, tool = self.tree()
        before = run_tool(tool=tool)
        debian = tree / "packages/caramos-app-center/debian"
        debian.mkdir(parents=True)
        for text in (None, "Files: icons/*\nCopyright: their projects\nLicense: other\n"):
            with self.subTest(text=text):
                if text is not None:
                    (debian / "copyright").write_text(text, encoding="utf-8")
                after = run_tool(tool=tool)
                self.assertEqual((after.returncode, after.stdout), (before.returncode, before.stdout), after.stderr)


if __name__ == "__main__":
    unittest.main()
