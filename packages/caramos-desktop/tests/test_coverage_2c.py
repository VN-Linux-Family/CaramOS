"""Nothing that CaramOS 1.x puts on both editions is forgotten (docs/caramos-1.7-packages/plan-phase-2c.md, Task 14).

tests/data/coverage-2c.tsv has the rows of the plan's section "Coverage": what 1.7 does with every path that 1.x puts on
both editions. The tests compare it with the two lists of those paths (research/takeover-paths.txt, and the paths whose
contents are known, data/known-checksums.tsv) and with the built .deb files, in both directions: each path has one row,
each row is true, and every file of caramos-settings-common, caramos-branding and caramos-artwork has a row. A path or a
file added without a row turns this file red.

tests/data/forms-2c.tsv has the contents that the shared paths had on machines of 1.x, read from the ISOs and written in
the plan's tasks, not with the generator of data/known-checksums.tsv: what is in the one and not in the other is a gap of
the generator, and the handover would take the file for a person's own.

caramos-artwork is not built here, because that takes minutes: its files are read from its tarballs. Its own tests compare
them with the 1.5.4 ISOs.

The syntax of the rows, and what both coverage tests share, is in coverage_tables.py.
"""

from __future__ import annotations

import bisect
import posixpath
import re
import tarfile
import unittest
from collections.abc import Iterable
from pathlib import Path

from coverage_tables import (AREA_2D, DOCS, Deb, PACKAGE_DIR, expand, explained_by, folder_of, golden_patterns,
                             golden_rule_fault, hidden_by, known_contents, known_paths, leftover_paths, matcher,
                             of_series, rows_of_plan, takeover_paths, tsv_blocks, unchanged_records)
from harness import debs, ota_deb, require_tools

COVERAGE = PACKAGE_DIR / "tests/data/coverage-2c.tsv"
FORMS = PACKAGE_DIR / "tests/data/forms-2c.tsv"
PLAN = DOCS / "plan-phase-2c.md"
ARTWORK = PACKAGE_DIR.parent / "caramos-artwork"
# The rules for 2e's comparison of the old and the new ISO: for both editions, and joined with them for one edition alone.
GOLDEN_ALLOW = DOCS / "golden-allow-2c.txt"
GOLDEN_ALLOW_CINNAMON = DOCS / "golden-allow-2c-cinnamon.txt"
GOLDEN_ALLOW_XFCE = DOCS / "golden-allow-2c-xfce.txt"
# The rules that only a computer in use needs, before and after the packages (plan-phase-4b.md, Task 15): never
# joined for the ISOs, so test_golden_rules_hide_no_file_that_stays does not read it.
GOLDEN_ALLOW_IN_USE = DOCS / "golden-in-use-2c.txt"

HEADERS = ("path",)
KINDS = {"ship", "moved", "replace", "put-back", "line-back", "override", "alternative", "service", "merge", "ota", "2e",
         "keep", "drop", "nothing"}
TASKS = {*(str(number) for number in range(1, 15)), "2e"}
# The three packages of 2c, and the paths of 2d's area that both tables have, because 2c's packages ship what is there.
PACKAGES = ("caramos-settings-common", "caramos-branding", "caramos-artwork")
ALSO_2C = {"/usr/share/cinnamon/applications", "/usr/share/cinnamon2d", "/usr/share/cinnamon2d/applications"}

# Old paths of `ship` rows that no package ships at that place. Pattern (row syntax) -> why.
NOT_SHIPPED = {
    "/usr/share/icons/hicolor/scalable/apps/linuxmint-logo-ring-symbolic.svg":
        "Mint's file: 20-caramos.overwrite puts CaramOS's logo there, in every icon theme",
    "/usr/share/nemo/actions/{copy-path-to-clipboard@claudiux,create-desktop-shortcut@anaximeno,"
    "send-with-kdeconnect@rcalixte}/{*.nemo_action,*.nemo_action.in,po/*}":
        "a second copy of each action and the sources of its translations: Files reads neither, so the three actions "
        "stay as they are and the files stay on machines in use",
}
# Known old paths of `moved`, `override` and `drop` rows that are in no list of data/leftovers/, on purpose, and why.
STAYS = {
    "/etc/caramos-customized":
        "a build stamp that nobody reads, it stays on machines in use (2d Task 12, \"Not listed\")",
    "/etc/skel/Desktop/{google-chrome,mintinstall,wps-office-prometheus,zalo}.desktop":
        "on the images up to 1.0.20: migration 20260805111120 takes three of them away. It leaves Chrome's, like "
        "Chrome itself on these machines",
    "/etc/skel/{.icons,.themes}/.gitkeep": "empty, and the folders of a new home that they keep do no harm",
    "/etc/systemd/system/multi-user.target.wants/caramos-fcitx5-lotus-system-enable.service":
        "caramos-settings-common points the link at the unit in /usr/lib (35-input-method.postinst)",
    "/usr/{local/bin/Zalo.AppImage,share/applications/zalo.desktop}":
        "a program that people use, on machines that began with 1.0.x: it stays there, and the App Center installs it on others",
    "/usr/share/applications/nemo.desktop": "nemo-data's path: Nemo's next update brings its own file back",
    "/usr/share/{caramos,pixmaps}/.gitkeep": "empty, in folders that stay",
    "/var/lib/lightdm/.config/gtk-3.0/gtk.css":
        "caramos-branding puts its link there at once, instead of a content of 1.x (30-greeter.postinst)",
}
# Paths of `2e` rows that are in data/leftovers/ all the same (60-live-session.txt), named one by one: the live medium needs
# them, a computer that was installed from a 1.6.0 ISO has them for nothing.
LIVE_SESSION = {"/etc/systemd/system/multi-user.target.wants/caramos-live-english.service",
                "/usr/lib/caramos/live-english", "/usr/lib/caramos/typing-off.sh",
                "/usr/lib/systemd/system/caramos-live-english.service"}
# Files of the three packages that need no row: what every package has, and the tools of 2b's Tasks 7, 8 and 11;
# the Vietnamese of Mint 27's programs, which test_vietnamese.py knows file by file.
EXPLAINED = ("/usr/share/doc/**", "/usr/share/lintian/**", "/usr/lib/caramos/**",
             "/usr/share/caramos/{originals,adoption,user-steps,patches}/**", "/etc/X11/Xsession.d/97caramos-user-steps",
             "/usr/share/locale-langpack/vi/LC_MESSAGES/*.mo",
             # resolute only, no path of 1.x: caramos-ota's GTK 4 rule before Mint 27's 01mint (test_mint_27_cures.py)
             "/etc/X11/Xsession.d/00caramos-gtk4-renderer",
             # resolute only, no path of 1.x: no unfinished kernel first in the boot menu (test_mint_27_cures.py)
             "/etc/default/grub.d/70_caramos-kernel.cfg",
             # no path of 1.x: the words of the question for the passphrase of an encrypted disk (test_passphrase.py)
             "/usr/share/initramfs-tools/hooks/caramos-passphrase")

# Records of the golden comparison (`kind:key`, tools/qa/README.md, section 5) that are the same on the old and the new
# ISO, or that a person sees: a rule that matches one of them can hide a loss. The second kind are the bold lines of
# "Golden differences" in the plan, with their numbers here; all their records are named. `/**` at the end: the folder and
# everything below it.
KEPT_RECORDS = tuple(record for text in (
    "dconf:lan:/org/cinnamon/desktop/interface/icon-theme",
    "diversions:/usr/bin/x",
    "files:/boot/grub/themes/caramos/theme.txt",
    "files:/etc/caramos-release",
    "files:/etc/default/grub.d/60_caramos-theme.cfg",
    "files:/etc/default/locale",
    "files:/etc/dconf/profile/user",
    "files:/etc/firefox/policies/policies.json",
    "files:/etc/profile.d/caramos-fetch.sh",  # line 3
    "files:/etc/skel/.config/mimeapps.list",  # line 14: installing Chrome no longer makes it everybody's browser
    "files:/etc/skel/Desktop/nemo.desktop",
    "files:/etc/systemd/system/multi-user.target.wants/earlyoom.service",
    "files:/etc/xdg/autostart/org.fcitx.Fcitx5.desktop",
    "files:/usr/lib/caramos/live-english",
    # line 2: Mint's own tools say Linux Mint again
    "files:/usr/lib/linuxmint/{mintSources/mintSources,mintUpdate/mintUpdate,mintUpdate/rel_upgrade}.py",
    "files:/usr/lib/linuxmint/{mintdrivers/mintdrivers,mintwelcome/mintwelcome}.py",
    "files:/usr/local/bin/neofetch",  # line 3
    "files:/usr/share/applications/firefox.desktop",
    "files:/usr/share/backgrounds/caramos",
    # line 6: Xfce's window for the wallpaper shows them
    "files:/usr/share/backgrounds/caramos/{caramos-dark,caramos-light,caramos-wallpaper,wallpaper2}.png",
    "files:/usr/share/backgrounds/caramos/{default,elegant-lotus-drawing-stockcake,wallpaper}.jpg",
    "files:/usr/share/caramos/{ascii-logo.txt,ascii-logo-color.ansi}",  # line 3
    "files:/usr/share/caramos/greeter/gtk.css",  # line 9: the names of the other accounts
    "files:/usr/share/{cinnamon,cinnamon2d}/applications/mintwelcome.desktop",  # line 2
    "files:/usr/share/icons/{Bibata-Modern-Classic,Cinnamon-Delight-Icons}/**",  # line 4
    "files:/usr/share/icons/Tela-circle",
    "files:/usr/share/icons/Tela-circle/scalable/apps/start-here.svg",
    "files:/usr/share/icons/Tela-circle/scalable/places",
    "files:/usr/share/icons/hicolor/48x48/apps/caramos-app-center.png",
    "files:/usr/share/icons/hicolor/512x512/apps/caramos-logo.png",
    # line 1: CaramOS's logo stays
    "files:/usr/share/icons/hicolor/{16x16,22x22,24x24,32x32,48x48}/places/start-here.png",
    "files:/usr/share/icons/hicolor/scalable/places/start-here.svg",
    # line 2
    "files:/usr/share/linuxmint/{mintchat/mintchat,mintdrivers/main,mintupdate/main,mintwelcome/mintwelcome}.ui",
    "files:/usr/share/linuxmint/{locale,mintreport/reports}/**",
    # line 14: Copy path gives every file name whole, one or several files
    "files:/usr/share/nemo/actions/copy-path-to-clipboard@claudiux.nemo_action",
    "files:/usr/share/nemo/actions/copy-path-to-clipboard@claudiux/copy-pah.sh",
    "files:/usr/share/pixmaps/caramos-logo.png",
    "files:/usr/share/plymouth/themes/caramos/animation-0001.png",
    "files:/usr/share/plymouth/themes/caramos/throbber-0001.png",
    "files:/usr/share/themes/CaramOS-Light/**",  # line 4
    "files:/usr/share/themes/CaramOS-Light/cinnamon/cinnamon.css",  # line 4
    "files:/usr/share/themes/Cinnamon-Delight/index.theme",
    "files:/var/lib/lightdm/.config/gtk-3.0",
    "files:lan:~/.config/fcitx5/profile",
    "files:lan:~/.config/mimeapps.list",  # line 14
    "identity:/etc/caramos-release",
    "identity:/etc/default/grub.d/60_caramos-theme.cfg",
    "services:cups-browsed.service",
) for record in expand(text))
# The same on one edition only, on top: the rules of these records are in the other edition's list.
KEPT_ON_CINNAMON = (
    *expand("files:/usr/share/backgrounds/caramos/{01-paper-dawn,02-indigo-night,03-sage-mist,04-terracotta-cutout,"
            "05-glass-aurora}-2k.jpg"),
    "files:/usr/share/backgrounds/caramos/default.png",
    "files:/usr/share/themes/Cinnamon-Delight/cinnamon/cinnamon.css",
)
KEPT_ON_XFCE = (
    "files:/usr/share/backgrounds/CaramOS",
    "files:/usr/share/themes/Cinnamon-Delight/gtk-3.0/gtk.css",
)
# The files of caramos-artwork that differ from those of the 1.6.0 ISOs, as records, by the list with their rules.
ARTWORK_CHANGED = {
    GOLDEN_ALLOW: (  # links with the same targets, written relative
        *expand("files:/usr/share/icons/Tela-circle/symbolic/status/fcitx-lotus{,-emoji,-off}-default.svg"),
        *expand("files:/usr/share/icons/Tela-circle-dark/symbolic/status/fcitx-lotus{,-emoji,-off}-default-black.svg")),
    GOLDEN_ALLOW_CINNAMON: ("files:/usr/share/themes/Cinnamon-Delight/gtk-3.0/gtk.css",),
    GOLDEN_ALLOW_XFCE: ("files:/usr/share/themes/Cinnamon-Delight/cinnamon/cinnamon.css",),
}
# Shipped with the content of 1.x, but not executable any more, so their records differ all the same.
MODE_CHANGED = {"files:/usr/share/nemo/actions/create-desktop-shortcut@anaximeno/aui.py",
                "files:/usr/share/nemo/actions/create-desktop-shortcut@anaximeno/helpers.py"}


def table() -> list[list[str]]:
    return tsv_blocks(COVERAGE.read_text(encoding="utf-8"), *HEADERS)[0]


def in_area(path: str) -> bool:
    return path in ALSO_2C or not re.search(AREA_2D, path)


def targets(row: list[str]) -> list[str]:
    """The third field up to its note, braces expanded; `same path` is the path of the first field."""
    path, _, target, _ = row
    target = target.partition(", ")[0] if "{" not in target else re.match(r"(?:\{[^{}]*\}|[^{},]|,(?! ))*", target)[0]
    return expand(path if target == "same path" else target)


class Artwork:
    """The files and links of caramos-artwork, as its debian/rules puts them together: the tarballs, then files/."""

    def __init__(self, source: Path = ARTWORK) -> None:
        self.links: dict[str, str] = {}
        names: set[str] = set()
        for tarball in sorted((source / "vendor").glob("*.tar.xz")):
            with tarfile.open(tarball) as tar:
                for member in tar:
                    name = "/" + member.name.removeprefix("./")
                    if member.issym():
                        self.links[name] = member.linkname
                    if not member.isdir():
                        names.add(name)
        for path in (source / "files").rglob("*"):
            if path.is_symlink() or not path.is_dir():
                names.add("/" + path.relative_to(source / "files").as_posix())
        self.names = sorted(names)

    def files(self) -> list[str]:
        return self.names

    def real(self, path: str) -> str:
        """The path behind the package's links to folders, as dpkg's file is found there."""
        done = ""
        for part in path.strip("/").split("/"):
            done = f"{done}/{part}"
            if done in self.links and done != path:
                done = posixpath.normpath(posixpath.join(posixpath.dirname(done), self.links[done]))
        return done

    def has_below(self, path: str) -> bool:
        path = self.real(path)
        at = bisect.bisect_left(self.names, path)
        below = bisect.bisect_left(self.names, path + "/")
        return any(index < len(self.names) and (self.names[index] == path or self.names[index].startswith(path + "/"))
                   for index in (at, below))


class TableTests(unittest.TestCase):
    """The table against the lists it accounts for; no .deb needed."""

    maxDiff = None  # a list that differs is the message

    def test_every_path_has_one_row(self) -> None:
        rows = [(matcher(row[0]), row) for row in table()]
        self.assertTrue(rows)
        listed = [path for path in takeover_paths() if in_area(path)]
        self.assertGreater(len(listed), 400)
        for path in listed:
            hits = [row[0] for rx, row in rows if rx.fullmatch(path)]
            with self.subTest(path=path):
                self.assertEqual(len(hits), 1, f"{path} needs exactly one row in tests/data/coverage-2c.tsv and in the "
                                               f"plan's table, has {hits}")
        for rx, row in rows:
            with self.subTest(row=row[0]):
                self.assertIn(row[1], KINDS)
                self.assertLessEqual(set(row[3].removesuffix("+").split(", ")), TASKS)
                used = any(rx.fullmatch(path) for path in listed)
                # A `+` says that the list lacks the path: when the list has it, the `+` goes.
                self.assertEqual(used, not row[3].endswith("+"), "no listed path matches" if not used else "drop the +")

    def test_every_known_path_has_a_row(self) -> None:
        # takeover-paths.txt names some folders only; the table of known contents has what the ISOs before 1.7.0 really
        # hold, and what caramos-ota wrote until today.
        rows = [(matcher(row[0]), row[0]) for row in table()]
        old = sorted(path for path in known_paths() if in_area(path))
        self.assertGreater(len(old), 250)
        for path in old:
            hits = [text for rx, text in rows if rx.fullmatch(path)]
            with self.subTest(path=path):
                self.assertEqual(len(hits), 1, "in data/known-checksums.tsv and not in 2d's area: needs exactly "
                                               f"one row in tests/data/coverage-2c.tsv and in the plan's table, has {hits}")

    def test_plan_has_the_same_table(self) -> None:
        # The plan's reviewer check reads the plan; a row corrected here is corrected there too.
        in_plan, in_table = (["\t".join(row) for row in rows] for rows in (rows_of_plan(PLAN, *HEADERS)[0], table()))
        both = "a row changed in tests/data/coverage-2c.tsv or in the plan's section \"Coverage\" is changed in both"
        self.assertEqual([row for row in in_plan if row not in in_table], [], f"only in the plan: {both}")
        self.assertEqual([row for row in in_table if row not in in_plan], [], f"only in the table: {both}")
        self.assertEqual(in_plan, in_table, f"the same rows in another order: {both}")

    def test_old_paths_are_listed(self) -> None:
        # What 1.7 replaces is deleted on a machine in use, by data/leftovers/; what it keeps there is in no list.
        known, listed, used = known_paths(), leftover_paths(), set()
        replaced = {one for row in table() if row[1] in ("moved", "override", "drop") for one in known
                    if matcher(row[0]).fullmatch(one)}
        self.assertGreater(len(replaced), 60)
        for path in sorted(replaced - listed):
            why = explained_by(STAYS, path)
            used.update(why)
            with self.subTest(path=path):
                self.assertTrue(why, "1.7 replaces it, but it is in no list of data/leftovers/ and not in STAYS")
        self.assertEqual(sorted(set(STAYS) - used), [], "patterns of STAYS that no old path needs")
        self.assertEqual(sorted(LIVE_SESSION - listed), [], "paths of LIVE_SESSION that no list has")
        for row in table():
            if row[1] not in ("moved", "override", "drop", "ship"):
                rx, allowed = matcher(row[0]), LIVE_SESSION if row[1] == "2e" else set()
                with self.subTest(row=row[0]):
                    self.assertEqual([one for one in sorted(listed - allowed) if rx.fullmatch(one)], [],
                                     f"a path of a `{row[1]}` row is in data/leftovers/: the handover would delete it")

    def test_golden_allow_file_is_valid(self) -> None:
        # 2e's Task 11 joins GOLDEN_ALLOW for both editions, each of the other two for its edition alone.
        kinds = ("files:/", "identity:/", "diversions:/", "stamp:*:~/")
        seen = []
        for path, kept in ((GOLDEN_ALLOW, KEPT_RECORDS + KEPT_ON_CINNAMON + KEPT_ON_XFCE),
                           (GOLDEN_ALLOW_CINNAMON, KEPT_RECORDS + KEPT_ON_CINNAMON),
                           (GOLDEN_ALLOW_XFCE, KEPT_RECORDS + KEPT_ON_XFCE),
                           (GOLDEN_ALLOW_IN_USE, KEPT_RECORDS + KEPT_ON_CINNAMON + KEPT_ON_XFCE)):
            patterns = golden_patterns(path)
            self.assertTrue(patterns)
            seen += patterns
            for pattern in patterns:
                with self.subTest(file=path.name, rule=pattern):
                    self.assertEqual(golden_rule_fault(pattern, kinds, kept), "")
        seen += golden_patterns(*(DOCS / f"golden-{name}.txt" for name in ("allow-2d", "allow-2d-xfce", "in-use-2d")))
        self.assertEqual(sorted({pattern for pattern in seen if seen.count(pattern) > 1}), [], "rules in two lists")

    def test_every_replaced_file_of_both_editions_has_its_diversion_rule(self) -> None:
        # The old ISO diverts none of them, so a comparison reports each diversion (the lock on mintupgrade).
        rules = set(golden_patterns(GOLDEN_ALLOW, GOLDEN_ALLOW_IN_USE))
        replaced = [line.split()[0] for area in ("caramos-branding", "caramos-settings-common")
                    for path in sorted((PACKAGE_DIR / "debian" / f"{area}.d").glob("*.replace"))
                    for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
                    and not line.startswith("#")]
        self.assertIn("/usr/bin/mintupgrade", replaced)
        self.assertEqual([path for path in replaced if f"diversions:{path}" not in rules], [])

    def test_a_golden_rule_that_cannot_match_is_seen(self) -> None:
        for pattern in ("packages:caramos-ota", "files:/usr/lib/tmpfiles.d/caramos-branding.conf", "files:*:~/.bashrc",
                        "files:/usr/share/icons/Tela-circle/16/actions/phone.svg"):
            with self.subTest(pattern=pattern):
                self.assertNotEqual(golden_rule_fault(pattern, ("files:/", "files:*:~/"), ()), "")

    def test_a_wide_golden_rule_is_seen(self) -> None:
        for pattern in ("files:/*", "identity:*", "diversions:*", "files:*:*", "files:/etc/default/*",
                        "files:/usr/lib/caramos/*", "files:/usr/lib/linuxmint/*", "files:/usr/local/*",
                        "files:/usr/share/backgrounds/caramos*", "files:/usr/share/caramos/*",
                        "files:/usr/share/cinnamon/applications/*", "files:/usr/share/icons/Tela-circle*",
                        "files:/usr/share/icons/hicolor/*/apps/caramos-logo.png",
                        "files:/usr/share/nemo/actions/*.nemo_action", "files:/usr/share/pixmaps/*",
                        "files:/usr/share/plymouth/themes/caramos/*", "files:/usr/share/themes/*/cinnamon.css",
                        # Of the bold lines, one file each.
                        "files:/etc/profile.d/caramos-fetch.sh", "files:/usr/share/backgrounds/caramos/wallpaper2.png",
                        "files:/usr/share/icons/Bibata-Modern-Classic/index.theme",
                        "files:/usr/share/icons/Cinnamon-Delight-Icons/scalable/apps", "files:/usr/share/themes/CaramOS-Light",
                        "files:/usr/share/linuxmint/locale/fr/LC_MESSAGES/mintwelcome.mo"):
            with self.subTest(pattern=pattern):
                self.assertTrue(hidden_by(pattern, KEPT_RECORDS))

    def test_targets(self) -> None:
        for target, expected in (
            ("same path", ["/x"]),
            ("same path, a note, with {braces}", ["/x"]),
            ("/a/{b,c}.d/e, note", ["/a/b.d/e", "/a/c.d/e"]),
            ("{one.service,two.timer}, the last on Xfce", ["one.service", "two.timer"]),
            ("two words", ["two words"]),
        ):
            with self.subTest(target=target):
                self.assertEqual(targets(["/x", "ship", target, "1"]), expected)


class BuiltPackagesTests(unittest.TestCase):
    """The table against the built packages of this source, caramos-ota and the files of caramos-artwork."""

    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg-deb")
        cls.debs = {path.name.partition("_")[0]: Deb(path) for path in (*debs(), ota_deb())}
        missing = sorted({"caramos-settings-common", "caramos-branding", "caramos-ota"} - set(cls.debs))
        if missing:
            raise FileNotFoundError(f"not built: {missing}")
        cls.packages = {**cls.debs, "caramos-artwork": Artwork()}
        cls.scripts = "\n".join(cls.debs[name].scripts["postinst"].replace("\\\n", " ")
                                for name in ("caramos-settings-common", "caramos-branding"))
        cls.rows = of_series("2c", table())
        cls.old = sorted({*takeover_paths(), *known_paths()})
        cls.leftovers = leftover_paths()
        # What the rows say that a package ships: a file that another row's pattern matches too is explained by these.
        cls.shipping = [matcher(folder_of(target) + "/**") for row in cls.rows if row[1] in ("ship", "moved", "ota")
                        for target in targets(row) if target != "/usr/share/caramos"]
        cls.shipping += [matcher(pattern) for pattern in EXPLAINED]

    def shippers(self, path: str) -> list[str]:
        """The packages with a file or a link at the path or below it; a bare folder does not count."""
        found = []
        for name, package in self.packages.items():
            if isinstance(package, Artwork):
                below = package.has_below(path)
            else:
                below = any(one == path or one.startswith(path + "/") for one in package.files())
            if below:
                found.append(name)
        return found

    def call(self, pattern: str) -> re.Match[str]:
        """The command of a postinst that begins with the pattern."""
        found = re.search(rf"^\s*(?:if .*?; then |if ! )?{pattern}", self.scripts, re.M)
        self.assertIsNotNone(found, f"no postinst has {pattern}")
        return found

    def nobody_ships(self, row: list[str], old: Iterable[str]) -> None:
        """No package ships the row's paths or anything below them, but for what another row says."""
        for one in {*old, *(folder_of(text) for text in expand(row[0]) if "*" not in folder_of(text))}:
            self.assertEqual([name for name, package in self.packages.items() if one in package.files()], [],
                             f"{one} is `{row[1]}`, but shipped")
        everywhere = matcher("{" + ",".join(folder_of(text) for text in expand(row[0])) + "}/**")
        shipped = {one for package in self.packages.values() for one in package.files() if everywhere.fullmatch(one)}
        self.assertEqual(sorted(one for one in shipped if not any(rx.fullmatch(one) for rx in self.shipping)), [],
                         f"below a `{row[1]}` row, but shipped, and no other row says so")

    def check(self, row: list[str]) -> set[str]:
        """Fails unless the row is true; the patterns of NOT_SHIPPED it needed."""
        path, how, target, task = row
        rx, used = matcher(path), set()
        old = [one for one in self.old if rx.fullmatch(one)]
        if how == "ship":
            self.assertTrue(target.startswith("same path"))
            wanted = {*old, *(folder_of(text) for text in expand(path) if "*" not in folder_of(text))}
            if not wanted:  # new in 1.7, by a pattern
                wanted = {one for package in self.packages.values() for one in package.files() if rx.fullmatch(one)}
            self.assertTrue(wanted, "the row names nothing")
            for one in sorted(wanted):
                shippers = self.shippers(one)
                if not shippers and path.endswith("/**") and one in self.leftovers:
                    continue  # the folder has fewer files now, the handover deletes the others
                if not shippers and (why := explained_by(NOT_SHIPPED, one)):
                    used.update(why)
                    continue
                self.assertTrue(shippers, f"no package ships {one}")
                self.assertNotIn(one, self.leftovers, "shipped, but the handover deletes it")
                if "caramos-artwork" in target:
                    self.assertEqual(shippers, ["caramos-artwork"])
        elif how == "moved":
            for one in targets(row):
                self.assertTrue(self.shippers(one), f"no package ships {one}")
            self.nobody_ships(row, old)
        elif how == "ota":
            for one in {*old, *(folder_of(text) for text in expand(path))}:
                self.assertEqual(self.shippers(one), ["caramos-ota"], one)
        elif how == "replace":
            for one in expand(path):
                call = self.call(rf"caramos_replace {re.escape(one.removesuffix('.distrib'))} \S+ (\S+) (\S+)")
                self.assertIn(call[1], targets(row))
                self.assertEqual(posixpath.basename(call[1]), posixpath.basename(one.removesuffix(".distrib")))
                if one.endswith(".distrib"):  # 1.x diverted it there, with no package's name
                    self.assertEqual(call[2], "local", call[0])
                if call[1].startswith("/usr/"):
                    self.assertTrue(self.shippers(call[1]), f"no package ships {call[1]}")
        elif how == "put-back":
            self.call(rf"caramos_put_back {re.escape(path)} {re.escape(targets(row)[0])} ")
            hidden = f"hidden at {posixpath.basename(path)}.distrib" in target
            self.assertEqual(f"caramos_hide {path} " in self.scripts, hidden, "hidden or not: the row says otherwise")
        elif how == "line-back":
            self.call(rf"caramos_line_back {re.escape(path)} '{re.escape(targets(row)[0])}=")
        elif how == "override":
            text = self.debs["caramos-settings-common"].read("/usr/share/glib-2.0/schemas/zz_caramos.gschema.override")
            have = set(re.findall(r"^\[(.+)\]$", text, re.M))
            self.assertEqual(sorted(set(targets(row)) - have), [], "schemas that the joined override lacks")
            self.nobody_ships(row, old)
        elif how == "alternative":
            priority = re.search(r", priority (\d+)$", target)[1]
            self.call(rf"update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth\s+"
                      rf"{re.escape(targets(row)[0])} {priority}\b")
            self.assertTrue(self.shippers(targets(row)[0]))
        elif how == "service":
            units = {unit for text in re.findall(r"units=\"(.*?)\"", self.scripts) for unit in text.split()} - {"$units"}
            self.assertEqual(units, set(targets(row)))
        elif how == "merge":
            self.assertTrue(self.shippers(targets(row)[0]))
            self.assertIn(f'"{path.lstrip("/")}"', self.debs["caramos-settings-common"].read(
                "/usr/libexec/caramos/firefox-policies"))
            self.call(r"\"\$DPKG_ROOT/usr/libexec/caramos/firefox-policies\" merge ")
        elif how in ("drop", "keep", "2e", "nothing"):
            self.nobody_ships(row, old)
        else:
            self.fail(f"unknown kind {how}")
        return used

    def test_rows_are_true(self) -> None:
        """Each row against the packages, by its kind. Two things only a person can tell: `drop`, `keep`, `nothing` and
        `2e` all mean here that no package ships the path (test_old_paths_are_listed tells the first two apart, for a path
        of data/known-checksums.tsv), and an `override` row whose third field names a schema of the joined override passes
        for any path that no package ships, also where `drop` would be right."""
        used = set()
        for row in self.rows:
            with self.subTest(row=row[0], how=row[1]):
                used |= self.check(row)
        self.assertEqual(sorted(set(NOT_SHIPPED) - used), [], "patterns of NOT_SHIPPED that no old path needs")

    def test_known_contents_are_in_the_table(self) -> None:
        known = {(path, digest) for path, digest, _ in known_contents()}
        rows = [matcher(row[0]) for row in self.rows]
        forms = [line.split("\t") for line in FORMS.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
        self.assertGreater(len(forms), 200)
        for path, digest, where in forms:
            with self.subTest(path=path, where=where):
                self.assertTrue(any(rx.fullmatch(path) for rx in rows), "no row of tests/data/coverage-2c.tsv has it")
                shipped = [name for name, deb in self.debs.items() if deb.has(path) and not deb.members[path].isdir()
                           and deb.digest(path) == digest]
                self.assertTrue((path, digest) in known or shipped,
                                "a content of 1.x that data/known-checksums.tsv lacks: a gap of its generator "
                                "(tools/build/adoption/README.md), and the handover would leave the file alone")

    def test_the_test_sees_a_false_row(self) -> None:
        for row in (
            ["/etc/skel/.icons", "ship", "same path", "12"],
            ["/usr/share/plymouth/themes", "ship", "/usr/share/plymouth/themes", "6"],
            ["/usr/share/pixmaps/{caramos,nothing}.png", "ship", "same path", "4"],
            ["/usr/share/pixmaps/nothing-*.png", "ship", "same path", "4"],
            ["/usr/share/pixmaps/caramos.png", "ship", "same path, caramos-artwork", "2"],
            ["/usr/share/icons/Tela-circle/nothing", "ship", "same path, caramos-artwork", "2"],
            ["/x", "moved", "/usr/libexec/caramos/nothing", "12"],
            ["/etc/skel/.xinputrc", "moved", "/usr/share/caramos/greeter/gtk.css", "7"],
            ["/usr/share/pixmaps/caramos.png", "ota", "same path", "4"],
            ["/etc/issue", "replace", "/etc/caramos/identity/info", "5"],
            ["/etc/issue.distrib", "replace", "/etc/caramos/identity/issue", "5"],
            ["/etc/debian_version", "replace", "/etc/caramos/identity/debian_version", "5"],
            ["/etc/default/grub.d/50_linuxmint.cfg", "put-back", "mint-artwork", "6"],
            ["/etc/default/grub.d/50_linuxmint.cfg", "put-back", "ubuntu-system-adjustments", "6"],
            ["/etc/default/grub", "line-back", "GRUB_TIMEOUT", "6"],
            ["/x", "override", "{org.cinnamon,org.nemo.preferences}", "8"],
            ["/x", "alternative", "/usr/share/plymouth/themes/caramos/caramos.plymouth, priority 200", "6"],
            ["/x", "service", "{cups-browsed.service,kerneloops.service}", "10"],
            ["/etc/firefox/policies.json", "merge", "/usr/share/caramos/firefox/policies.json", "11"],
            ["/etc/dconf/profile/user", "drop", "nobody needs it", "8"],
            ["/etc/skel/.config/**", "nothing", "no package touches it", "8"],
            ["/usr/share/icons/Tela-circle-dark/index.theme", "keep", "stays", "2"],
            ["/usr/share/caramos/greeter", "drop", "nobody needs it", "7"],
        ):
            with self.subTest(row=row):
                if row[1:3] == ["drop", "nobody needs it"] and row[0].endswith("greeter"):
                    self.check(row)  # the row of the greeter's css explains it
                    continue
                with self.assertRaises(AssertionError):
                    self.check(row)

    def staying(self) -> set[str]:
        """The files of 2c's three packages and of caramos-ota that are the same on the old and the new ISO, as records,
        and the eight files of ARTWORK_CHANGED."""
        artwork = {f"files:{path}" for path in self.packages["caramos-artwork"].files()}
        return artwork | unchanged_records((self.debs[name] for name in ("caramos-settings-common", "caramos-branding")),
                                           self.debs["caramos-ota"]) - MODE_CHANGED

    def test_golden_rules_hide_no_file_that_stays(self) -> None:
        stays = self.staying()
        self.assertIn("files:/usr/share/pixmaps/caramos-logo.png", stays)
        self.assertIn("files:/etc/xdg/fcitx5/conf/classicui.conf", stays)
        for path, changed in ARTWORK_CHANGED.items():
            rules = golden_patterns(path)
            self.assertEqual([record for record in changed if record not in rules or record not in stays], [],
                             f"{path.name} has no rule for them, or caramos-artwork no such file")
            for rule in rules:
                with self.subTest(file=path.name, rule=rule):
                    self.assertEqual(hidden_by(rule, stays - set(changed)), [],
                                     "the rule would hide the loss of these files")

    def test_a_golden_rule_for_a_file_that_stays_is_seen(self) -> None:
        stays = self.staying()
        for rule in ("files:/usr/share/fonts/truetype/be-vietnam-pro/*",
                     "files:/usr/share/themes/Cinnamon-Delight/gtk-4.0/gtk.css",
                     "files:/usr/share/themes/Cinnamon-Delight/gtk-3.0/thumbnail.png",
                     "files:/usr/share/icons/Bibata-Modern-Classic-CaramOS/index.theme",
                     "files:/usr/share/pixmaps/caramos.png"):
            with self.subTest(rule=rule):
                self.assertTrue(hidden_by(rule, stays))

    def test_nothing_unexplained(self) -> None:
        explained = [matcher(pattern) for pattern in EXPLAINED]
        for row in self.rows:
            for target in targets(row) if row[1] in ("ship", "moved", "merge", "replace") else ():
                # caramos-artwork ships whole trees; elsewhere a folder's row does not speak for the files in it, unless
                # it says so with /**.
                explained.append(matcher(folder_of(target) + "/**" if "caramos-artwork" in row[2] else target))
        explained = re.compile("|".join(rx.pattern for rx in explained))
        for package in PACKAGES:
            self.assertEqual([path for path in self.packages[package].files() if not explained.fullmatch(path)], [],
                             f"{package} ships them, but no row has them: add rows to tests/data/coverage-2c.tsv and to "
                             "the plan's table (section \"Coverage\" of docs/caramos-1.7-packages/plan-phase-2c.md)")


if __name__ == "__main__":
    unittest.main()
