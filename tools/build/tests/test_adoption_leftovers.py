"""The lists of the old files that the handover may delete (packages/caramos-desktop/data/leftovers/), and what the
committed table knows about them: docs/caramos-1.7-packages/plan-phase-2d.md, Task 12. The expected values are written
down here from the ISOs and the plan; none comes from the generator."""

from __future__ import annotations

import hashlib
import posixpath
import re
import subprocess
import unittest
from pathlib import Path

from adoption import iso_seed, seed_pack

from .support import require_tools

REPO = Path(__file__).resolve().parents[3]
DESKTOP = REPO / "packages/caramos-desktop"
LEFTOVERS = DESKTOP / "data/leftovers"
CHECKSUMS = DESKTOP / "data/known-checksums.tsv"
EMPTY = hashlib.sha256(b"").hexdigest()
PLYMOUTH = "/usr/share/plymouth/themes/caramos"
BACKGROUNDS = "/usr/share/backgrounds/caramos"
CATALOGS = "/etc/skel/.local/share/locale"
XFCE = "/etc/xdg/caramos-xfce"
# List -> its files and links, its folders.
COUNTS = {
    "20-boot.txt": (144, 0), "20-cinnamon-code.txt": (2, 0), "30-cinnamon-spices.txt": (93, 88),
    "30-defaults.txt": (2, 0), "30-greeter.txt": (1, 0), "35-input-method.txt": (3, 0),
    "40-cinnamon-session.txt": (11, 3), "40-system.txt": (1, 1), "40-xfce-defaults.txt": (22, 5),
    "50-menu.txt": (29, 5), "60-live-session.txt": (4, 0),
}

# List -> the start of the sha256 of its paths, sorted, one per line.
PATHS = {
    "20-boot.txt": "4ceebb0c58bf87c5", "20-cinnamon-code.txt": "b08f4bd66e8ed162",
    "30-cinnamon-spices.txt": "bdb2e9ae3d47729c", "30-defaults.txt": "04b003a60dc0bf61",
    "30-greeter.txt": "73e391400a9ff012", "35-input-method.txt": "8a8984cc0531e310",
    "40-cinnamon-session.txt": "e4f3961c37ebb695", "40-system.txt": "a2a94f971b2a701f",
    "40-xfce-defaults.txt": "c5bd792bd7993e2d", "50-menu.txt": "722cf85f29c138cc",
    "60-live-session.txt": "4684fdbb12114f73",
}


def lists() -> dict[str, list[str]]:
    return {file.name: iso_seed.file_owners.read_paths(file) for file in sorted(LEFTOVERS.glob("*.txt"))}


def listed() -> list[str]:
    return [path for paths in lists().values() for path in paths]


def rows() -> dict[str, dict[str, str]]:
    """Path -> sha256 -> sources, of the committed table."""
    table: dict[str, dict[str, str]] = {}
    for line in CHECKSUMS.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            path, sha, sources = line.split("\t")
            table.setdefault(path, {})[sha] = sources
    return table


class KnownContentTests(unittest.TestCase):
    def test_the_link_of_the_boot_screen(self) -> None:
        # Hook 0900 copied /usr/share/backgrounds/caramos/*.png into the folder of the boot screen with cp -a, the link
        # default.png too, which leads nowhere there; no package owns it (vm-cin1, finding 5). Its target on all four
        # ISOs: sha256 of "wallpaper.jpg", without a newline.
        self.assertIn(f"{PLYMOUTH}/default.png", lists()["20-boot.txt"])
        known = rows().get(f"{PLYMOUTH}/default.png", {})
        self.assertEqual(set(known), {hashlib.sha256(b"wallpaper.jpg").hexdigest()})
        for sources in known.values():
            self.assertLessEqual({"iso:1.5.4-cinnamon", "iso:1.5.4-xfce", "iso:1.6.0-cinnamon", "iso:1.6.0-xfce"},
                                 set(sources.split(",")))

    def test_boot_pictures_have_their_checksum(self) -> None:
        table = rows()
        for folder in (PLYMOUTH, BACKGROUNDS):  # one file of 19,051 bytes in both, on both 1.5.4 ISOs
            known = table.get(f"{folder}/animation-0002.png", {})
            self.assertEqual(set(known), {"71007dfb8990e8e710122f4e0f78ab7b3f4bcc9a1231805fe317b4b78b5f2e14"}, folder)
            for sources in known.values():
                self.assertLessEqual({"iso:1.5.4-cinnamon", "iso:1.5.4-xfce"}, set(sources.split(",")))
        # In a replay an empty file could stand for a picture.
        self.assertEqual([path for path, known in table.items() if path.endswith(".png") and EMPTY in known], [])

    def test_a_link_is_known_by_its_target(self) -> None:
        # sha256 of "../xfconf/xfce-perchannel-xml/xfce4-panel.xml", without a newline
        self.assertEqual(set(rows().get(f"{XFCE}/xfce4/panel/default.xml", {})),
                         {"47ec48b0c8a048493b1a6b543a161651570b83e9fdc98a51b141a55e2bd2c360"})

    def test_the_two_forms_that_no_iso_has(self) -> None:
        # Of caramos-ota 1.5.4.12 (plan-phase-2d.md, Task 7): without them CaramOS's own file would stay for good.
        table = rows()
        channels = f"{XFCE}/xfce4/xfconf/xfce-perchannel-xml"
        for name, start in (("xfce4-keyboard-shortcuts.xml", "375c47c78285"), ("xfwm4.xml", "637b80b852b9")):
            self.assertTrue([sha for sha in table[f"{channels}/{name}"] if sha.startswith(start)], name)

    def test_the_live_session_of_1_6_0(self) -> None:
        # What the overlay of the tag has (a link's blob is its target text). Both released ISOs have the four, no package
        # owns one of them, and they lie where the list says: /lib is a link to usr/lib, so /lib/... would have no row,
        # and the handover goes through no link.
        require_tools("git")
        expected = {path: subprocess.run(["git", "-C", str(REPO), "show", f"v1.6.0:config/includes.chroot{path}"],
                                         check=True, capture_output=True).stdout
                    for path in ("/etc/systemd/system/multi-user.target.wants/caramos-live-english.service",
                                 "/usr/lib/systemd/system/caramos-live-english.service",
                                 "/usr/lib/caramos/live-english", "/usr/lib/caramos/typing-off.sh")}
        self.assertEqual(set(lists()["60-live-session.txt"]), set(expected))
        table, seeds = rows(), seed_pack.load(iso_seed.PACK)
        for path, content in expected.items():
            sha = hashlib.sha256(content).hexdigest()
            self.assertEqual(set(table.get(path, {})), {sha}, path)
            self.assertLessEqual({"iso:1.6.0-cinnamon", "iso:1.6.0-xfce"}, set(table[path][sha].split(",")))
            for key in ("1.6.0-cinnamon", "1.6.0-xfce"):
                self.assertIsNone(seeds[key].files.get(path, {}).get("owner"), f"{key}: {path}")


class ListTests(unittest.TestCase):
    def test_every_list_is_complete(self) -> None:
        found = {name: (sum(not path.endswith("/") for path in paths), sum(path.endswith("/") for path in paths))
                 for name, paths in lists().items()}
        self.assertEqual(found, COUNTS)
        self.assertEqual(sum(files for files, _ in found.values()), 312)
        # Not only as many paths, the same ones: a wrong path deletes a file on people's computers. When a list changes
        # on purpose, compare it with the plan and write the new value here.
        self.assertEqual({name: hashlib.sha256("\n".join(sorted(paths)).encode()).hexdigest()[:16]
                          for name, paths in lists().items()}, PATHS)

    def test_the_conditions_are_written_down(self) -> None:
        # What the code of the handover (4b) has to look at before a line may act, in the words of the lists.
        text = {file.name: " ".join(file.read_text(encoding="utf-8").replace("\n#", " ").split())
                for file in LEFTOVERS.iterdir()}
        for name, desktop, package in (("40-cinnamon-session.txt", "Cinnamon", "caramos-settings-cinnamon"),
                                       ("40-xfce-defaults.txt", "Xfce", "caramos-settings-xfce")):
            self.assertIn(f"Only when {package} is installed and configured, or when {desktop} is not installed.",
                          text[name])
        self.assertIn("Only when Cinnamon is not installed:", text["40-cinnamon-session.txt"])
        self.assertIn("A line may act only when what takes the file's place is there", text["README"])
        programs = [line for file in LEFTOVERS.glob("*.txt") for line in file.read_text(encoding="utf-8").splitlines()
                    if re.match(r"/usr/local/(bin|sbin|libexec)/[^ ]*[^/ ]  #", line)]
        self.assertEqual(len(programs), 4)
        for line in programs:  # shipped with its reason, so the condition is on the computer too
            self.assertRegex(line, r"; only when no file under /etc/xdg.* "
                                   r"or an account's ~/\.config/autostart names this one$")

    def test_every_path_has_its_condition(self) -> None:
        # plan-phase-4b.md, Task 6: a line "# when: <word>" holds for the paths after it. Counted on 23/12/2026: 414
        # lines, four of them in 60-live-session.txt; the link default.png of the boot screen (vm-cin1, finding 5) is the last.
        found: dict[str, int] = {}
        for file in sorted(LEFTOVERS.glob("*.txt")):
            word = ""
            for line in file.read_text(encoding="utf-8").splitlines():
                if line.startswith("# when: "):
                    word = line.removeprefix("# when: ")
                elif line.startswith("/"):
                    self.assertTrue(word, f"{file.name}: {line}")
                    found[word] = found.get(word, 0) + 1
        self.assertEqual(found, {"always": 188, "cinnamon": 192, "no-cinnamon": 3, "xfce": 27, "unnamed": 4})
        self.assertEqual(sum(found.values()), len(listed()))
        self.assertEqual(len(listed()), 414)

    def test_no_path_twice(self) -> None:
        paths = [path.rstrip("/") for path in listed()]
        self.assertEqual(sorted({path for path in paths if paths.count(path) > 1}), [])

    def test_folders_after_what_is_in_them(self) -> None:
        for name, paths in lists().items():
            for number, folder in enumerate(paths):
                if folder.endswith("/"):
                    self.assertEqual([path for path in paths[number + 1:] if path.startswith(folder)], [], name)

    def test_a_folder_is_listed_only_for_something_in_it(self) -> None:
        paths = listed()
        self.assertEqual([folder for folder in paths if folder.endswith("/")
                          and not any(path.startswith(folder) and not path.endswith("/") for path in paths)], [])

    def test_nothing_of_mints(self) -> None:
        # The seeds of Mint's images were read with these lists: whatever Mint has at one of the paths is in them.
        seeds = {key: seed for key, seed in seed_pack.load(iso_seed.PACK).items() if seed.release.startswith("mint")}
        self.assertEqual(set(seeds), {"mint22.3-cinnamon", "mint22.3-xfce"})
        for key, seed in seeds.items():
            there = {*seed.files, *seed.links, *seed.dirs}
            there |= {folder for path in list(there) for folder in parents(path)}
            self.assertEqual([path for path in listed() if path.rstrip("/") in there], [], key)

    def test_nothing_that_our_packages_ship(self) -> None:
        paths = {path.rstrip("/") for path in listed()}
        links = {f"{CATALOGS}/vi/LC_MESSAGES/{uuid}.mo" for uuid in (
            "Cinnamenu@json", "weather@mockturtl", "blur-overview@nailfarmer.nailfarmer.com")}  # tools/spices.py
        payload = {f"/{path.relative_to(binary).as_posix()}" for binary in (DESKTOP / "payload").iterdir()
                   for path in binary.rglob("*") if not path.is_dir()}
        shipped = links | payload
        shipped |= {folder for path in shipped for folder in parents(path)}
        # caramos-settings-cinnamon ships these three; the list names them for computers without Cinnamon only (its
        # comment, test_the_conditions_are_written_down). Where the package is, it owns them, and 4b deletes no path that
        # a package owns.
        autostart = "/etc/xdg/xdg-cinnamon/autostart"
        self.assertEqual(sorted(paths & shipped), [
            f"{autostart}/mintupdate.desktop", f"{autostart}/org.gnome.Evolution-alarm-notify.desktop",
            f"{autostart}/print-applet.desktop"])

    def test_nothing_that_others_write(self) -> None:
        # A listed folder brings the content of every file in it into the table, as CaramOS's. desktop-file-utils writes
        # this one into each folder with menu entries.
        self.assertEqual([path for path in rows() if path.endswith("/mimeinfo.cache")], [])

    def test_what_an_account_may_use_stays(self) -> None:
        # Seven old wallpapers (plan-phase-2c.md, Task 4), and the catalogs of an extension that nobody ships any more.
        paths = set(listed())
        for name in ("wallpaper.jpg", "wallpaper2.png", "default.jpg", "caramos-wallpaper.png", "caramos-dark.png",
                     "caramos-light.png", "elegant-lotus-drawing-stockcake.jpg", "default.png"):
            self.assertNotIn(f"{BACKGROUNDS}/{name}", paths)
        self.assertEqual([path for path in paths if "TobiZog" in path or re.search(r"\.distrib$", path)], [])


def parents(path: str) -> set[str]:
    found = set()
    while (path := posixpath.dirname(path)) != "/":
        found.add(path)
    return found


if __name__ == "__main__":
    unittest.main()
