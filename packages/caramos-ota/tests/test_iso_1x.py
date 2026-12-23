"""The migrations' tests read the last 1.x ISO's files from tests/data/iso-1x (iso_1x.py), not from the repository's
old overlay: since 1.7.0 config/ keeps only the live medium's and the installer's files, and a test that looked there
would skip without a word, or fail, and the package-only build (Launchpad) had none of it anyway."""

from __future__ import annotations

import fnmatch
import re
import unittest
from pathlib import Path

import iso_1x

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]

# What stays in config/includes.chroot/ in 1.7.0 (plan-phase-2e.md, "What stays in config/, what goes"): the live
# medium and the installer. A test may name these; everything else of the overlay is gone.
STAYS = (
    "etc/caramos-app-center/first-run",
    "etc/hostname",
    "etc/localtime",
    "etc/timezone",
    "etc/systemd/system/multi-user.target.wants/caramos-live-english.service",
    "usr/lib/caramos/live-english",
    "usr/lib/caramos/typing-off.sh",
    "usr/lib/caramos/typing-off.xsession",
    "usr/lib/systemd/system/caramos-live-english.service",
    "usr/lib/ubiquity/target-config/50caramos_root_label",
    "usr/lib/ubiquity/target-config/60caramos_language",
    "usr/share/applications/ubiquity.desktop",
    "usr/share/icons/hicolor/*/apps/mintubiquity.png",
    "usr/share/pixmaps/mintubiquity.png",
    "usr/share/ubiquity-slideshow/**",
)

# Names of the old overlay that no test may use any more, whatever the path is built from.
GONE = re.compile(r"includes\.chroot\.xfce|packages(?:-xfce|\*)?\.txt|config/packages|0150-fcitx5-lotus|"
                  r"0170-cinnamon-task17-spices")
# A path into config/includes.chroot/; group 1 is the part below it, empty for the folder itself.
OVERLAY = re.compile(r"includes\.chroot(?![.\w])/?([\w.@+*/-]*)")
# iso_1x.py says where its copy came from, and this file names what it looks for.
RULE_FILES = {"iso_1x.py", "test_iso_1x.py"}


def stays(path: str) -> bool:
    path = path.rstrip("/")
    if not path:
        return False
    for pattern in STAYS:
        if pattern.endswith("/**"):
            folder = pattern[:-3]
            if path == folder or path.startswith(folder + "/"):
                return True
        elif fnmatch.fnmatchcase(path, pattern):
            return True
        # A folder on the way to a file that stays (usr/lib/ubiquity/target-config).
        if pattern.startswith(path + "/"):
            return True
    return False


def offences(text: str) -> list[str]:
    found = [match.group(0) for match in GONE.finditer(text)]
    found += [match.group(0) for match in OVERLAY.finditer(text) if not stays(match.group(1))]
    return found


class NoTestReadsTheOldOverlay(unittest.TestCase):
    def test_no_test_reads_the_old_overlay(self) -> None:
        found = {}
        for path in sorted(TESTS.glob("*.py")):
            if path.name in RULE_FILES:
                continue
            hits = offences(path.read_text(encoding="utf-8"))
            if hits:
                found[path.name] = sorted(set(hits))
        self.assertEqual({}, found, "read the 1.x ISO's files through iso_1x (tests/data/iso-1x)")

    def test_the_rule_sees_each_way_of_naming_the_overlay(self) -> None:
        for text in ('REPO / "config/includes.chroot.xfce/etc/xdg/x.xml"',
                     'REPO_CONFIG / "includes.chroot/usr/bin/caramos-theme-apply"',
                     'REPO_CONFIG.glob("includes.chroot*/etc/xdg/autostart/*.desktop")',
                     '(REPO / "config/includes.chroot").is_dir()',
                     '(REPO / "config").glob("packages*.txt")',
                     'for name in ("packages.txt", "packages-xfce.txt")',
                     'REPO / "config/hooks/live/0150-fcitx5-lotus.hook.chroot"',
                     'REPO / "config/hooks/live/0170-cinnamon-task17-spices.hook.chroot"'):
            with self.subTest(text=text):
                self.assertTrue(offences(text))

    def test_the_live_medium_and_the_installer_may_be_named(self) -> None:
        for text in ('REPO / "config/includes.chroot/etc/caramos-app-center/first-run"',
                     'REPO / "config/includes.chroot/usr/lib/ubiquity/target-config"',
                     'REPO / "config/includes.chroot/usr/share/applications",',
                     'config/includes.chroot/usr/share/icons/hicolor/48x48/apps/mintubiquity.png',
                     'config/includes.chroot/usr/share/ubiquity-slideshow/slides/l10n/vi/README',
                     'Path(tmp) / "config"'):
            with self.subTest(text=text):
                self.assertEqual([], offences(text))


class CopyOfTheLastIso(unittest.TestCase):
    def test_the_copy_is_there(self) -> None:
        self.assertTrue(iso_1x.COMMON.is_dir())
        self.assertTrue(iso_1x.XFCE.is_dir())
        self.assertIn("xcape", iso_1x.packages("xfce"))
        self.assertNotIn("xcape", iso_1x.packages("cinnamon"))
        self.assertIn("copyq", iso_1x.packages("cinnamon"))
        with self.assertRaises(ValueError):
            iso_1x.packages("gnome")

    def test_the_copy_is_the_overlay_while_the_overlay_has_the_file(self) -> None:
        """Until the overlay goes (2e Task 8) a change in it, a merge of `main` say, must reach the copy too."""
        for copy, overlay in ((iso_1x.COMMON, REPO / "config/includes.chroot"),
                              (iso_1x.XFCE, REPO / "config/includes.chroot.xfce")):
            for path in sorted(p for p in copy.rglob("*") if p.is_file() or p.is_symlink()):
                original = overlay / path.relative_to(copy)
                if not (original.is_file() or original.is_symlink()):
                    continue
                with self.subTest(path=str(path.relative_to(iso_1x.DATA))):
                    if path.is_symlink() or original.is_symlink():
                        self.assertEqual(original.readlink(), path.readlink())
                    else:
                        self.assertEqual(original.read_bytes(), path.read_bytes())

    def test_the_package_lists_are_the_old_ones_while_they_are_there(self) -> None:
        for name, edition in (("packages.txt", "cinnamon"), ("packages-xfce.txt", "xfce")):
            path = REPO / "config" / name
            if not path.is_file():
                continue
            listed = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()
                      if line.strip() and not line.lstrip().startswith("#")]
            with self.subTest(name=name):
                self.assertEqual(listed, [name for name in iso_1x.packages(edition) if
                                          edition == "cinnamon" or name not in iso_1x.packages("cinnamon")])


if __name__ == "__main__":
    unittest.main()
