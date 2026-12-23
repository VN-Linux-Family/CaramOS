"""Nothing of 1.x's Cinnamon and Xfce content is forgotten (docs/caramos-1.7-packages/plan-phase-2d.md, Task 10).

tests/data/coverage-2d.tsv has the two blocks of the plan's section "Coverage". The first has a row for every path of
research/takeover-paths.txt in 2d's area, and says where 1.7 has it; the second has a row for every migration that wrote
something into the accounts (kind D or E of research/inventory.md), and says where a new account gets it in 1.7. The
tests read both lists, so a path or migration added there without a row turns this file red, and they compare each row
with the built .deb files in both directions: the row is true, and every file of the two settings packages has a row.

Row syntax: `{a,b}` stands for either (nested and empty alternatives too), `*` for anything within one folder level,
`/**` at the end for a folder and everything below it. A task that ends in `+` marks a path that takeover-paths.txt
lacks.
"""

from __future__ import annotations

import fnmatch
import io
import json
import re
import subprocess
import sys
import tarfile
import unittest
from pathlib import Path

from harness import debs, ota_deb, require_tools

PACKAGE_DIR = Path(__file__).resolve().parents[1]
REPO = PACKAGE_DIR.parents[1]
DOCS = REPO / "docs/caramos-1.7-packages"
COVERAGE = PACKAGE_DIR / "tests/data/coverage-2d.tsv"
PLAN = DOCS / "plan-phase-2d.md"
TAKEOVER = DOCS / "research/takeover-paths.txt"
INVENTORY = DOCS / "research/inventory.md"
GOLDEN_ALLOW = DOCS / "golden-allow-2d.txt"
LEFTOVERS = PACKAGE_DIR / "data/leftovers"
CHECKSUMS = PACKAGE_DIR / "data/known-checksums.tsv"
SPICES = PACKAGE_DIR / "vendor/spices/sources.json"
ARTWORK_FILES = PACKAGE_DIR.parent / "caramos-artwork/files"
QA_TOOLS = REPO / "tools/qa"

# The paths of takeover-paths.txt that are 2d's; the rest are 2c's (plan-phase-2c.md, Task 14). The same text as the
# plan's `AREA`: test_plan_has_the_same_table compares them.
AREA = (
    r"^/etc/(X11/Xsession\.d/61|dconf/db/local\.d/(01|02|03|90)|skel/\.(config/(autostart|cinnamon)|local/share/locale)"
    r"|xdg/(autostart/caramos-theme|caramos-xfce|xdg-cinnamon|xfce4))|^/usr/(bin/caramos-theme-apply"
    r"|lib/linuxmint/mintreport|local/share/applications/thunar|share/(cinnamon|gnome-background-properties|gvfs"
    r"|linuxmint/mintreport|nemo/actions/change-background|xfce4))"
)
KINDS = {"ship", "moved", "patch", "hide", "override", "dconf", "applet", "drop", "2c"}
# How a row says that 1.7 needs nothing for it.
REPLACED = {"moved", "drop", "override", "dconf", "applet"}
# The package of each task of the first block; "2c" rows are of caramos-settings-common, caramos-branding or
# caramos-artwork.
PACKAGE_OF_TASK = {
    "3": "caramos-settings-cinnamon", "5": "caramos-settings-cinnamon", "6": "caramos-settings-cinnamon",
    "4": "caramos-settings-common", "7": "caramos-settings-xfce", "8": "caramos-settings-xfce",
}
SETTINGS = ("caramos-settings-cinnamon", "caramos-settings-xfce")
ISO_1_5_4 = {"iso:1.5.4-cinnamon", "iso:1.5.4-xfce"}
# Old paths of rows that replace them, on a 1.5.4 ISO, that the handover deliberately leaves where they are: they are in
# no list of data/leftovers/ (2d Task 12's report, note 3), no package ships them or puts the owner's file back.
# Pattern (row syntax) -> why.
STAYS = {
    "/etc/skel/.local/share/locale/*/LC_MESSAGES/cinnamon-dynamic-wallpaper@TobiZog.mo":
        "a new account on a machine that keeps Cinnamon Dynamic Wallpaper still wants its texts",
}
# Files of the two settings packages that need no row: what every package has, and what Task 5 builds from its sources.
EXPLAINED = ("usr/share/doc/**", "usr/share/lintian/**", "usr/share/caramos/{patches,originals}/**",
             "usr/share/cinnamon/applets/*@cinnamon.org/settings-override.json")


def expand(pattern: str) -> list[str]:
    """Every text that a pattern with {a,b} stands for, nested braces too; `/**` stays as it is."""
    start = pattern.find("{")
    if start < 0:
        return [pattern]
    depth, parts, begin = 0, [], start + 1
    for at in range(start, len(pattern)):
        char = pattern[at]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                parts.append(pattern[begin:at])
                end = at
                break
        elif char == "," and depth == 1:
            parts.append(pattern[begin:at])
            begin = at + 1
    else:
        raise ValueError(f"unbalanced braces in {pattern}")
    head, tail = pattern[:start], pattern[end + 1:]
    return [text for part in parts for text in expand(head + part + tail)]


def folder_of(text: str) -> str:
    """A pattern's text without its `/**`."""
    return text.removesuffix("/**")


def matcher(pattern: str) -> re.Pattern[str]:
    """The pattern as a regular expression on whole paths: braces, `*` within one folder level, `/**` at the end for
    the folder and everything below it."""
    texts = [re.escape(folder_of(text)).replace(r"\*", "[^/]*") + ("(/.*)?" if text.endswith("/**") else "")
             for text in expand(pattern)]
    return re.compile("(?:" + "|".join(texts) + ")")


def tsv_blocks(text: str) -> tuple[list[list[str]], list[list[str]]]:
    """The two blocks of the table: rows after the header `# path...`, then after `# migration...`."""
    blocks: dict[str, list[list[str]]] = {"path": [], "migration": []}
    current = None
    for number, line in enumerate(text.splitlines(), start=1):
        if line.startswith("# path\t") or line.startswith("# migration\t"):
            current = line[2:].partition("\t")[0]
        elif line and not line.startswith("#"):
            fields = line.split("\t")
            if current is None or len(fields) != 4 or not all(fields):
                raise ValueError(f"line {number}: four fields after a header, tab-separated: {line!r}")
            blocks[current].append(fields)
    return blocks["path"], blocks["migration"]


def table() -> tuple[list[list[str]], list[list[str]]]:
    return tsv_blocks(COVERAGE.read_text(encoding="utf-8"))


def takeover_paths() -> list[str]:
    """The paths of takeover-paths.txt in 2d's area."""
    lines = TAKEOVER.read_text(encoding="utf-8").splitlines()
    paths = [line.split("  #")[0].strip() for line in lines if line.startswith("/")]
    return [path for path in paths if re.search(AREA, path)]


def per_user_migrations() -> set[str]:
    """The migrations of inventory.md whose kind has D or E: the time stamp, or the name of a v1_0_* one."""
    text = INVENTORY.read_text(encoding="utf-8")
    found = re.finditer(r"^\| (2026\d+_\w+|v1_0_\d+) \|[^|]*\|[^|]*\| (?=[^|]*\b[DE]\b)([A-Z+]+)", text, re.M)
    return {match[1].split("_")[0] if match[1][0] == "2" else match[1] for match in found if set("DE") & set(match[2])}


def known_on_1_5_4() -> set[str]:
    """The paths that a 1.5.4 ISO has, of the table of known contents."""
    paths = set()
    for line in CHECKSUMS.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            path, _, sources = line.split("\t")
            if ISO_1_5_4 & set(sources.split(",")):
                paths.add(path)
    return paths


def leftover_paths() -> set[str]:
    paths = set()
    for file in sorted(LEFTOVERS.glob("*.txt")):
        for line in file.read_text(encoding="utf-8").splitlines():
            if line.startswith("/"):
                paths.add(line.split("  #")[0].strip())
    return paths


def targets(row: list[str]) -> list[str]:
    """The target paths of a row: its third field, braces expanded; `same path` is the path of the first field."""
    path, _, target, _ = row
    return [folder_of(text) for text in expand(path if target == "same path" else target)]


class Deb:
    """The members of a built .deb and its maintainer scripts, read without unpacking it."""

    def __init__(self, deb: Path) -> None:
        data = subprocess.run(["dpkg-deb", "--fsys-tarfile", str(deb)], capture_output=True, check=True).stdout
        control = subprocess.run(["dpkg-deb", "--ctrl-tarfile", str(deb)], capture_output=True, check=True).stdout
        self.tar = tarfile.open(fileobj=io.BytesIO(data))
        self.members = {"/" + member.name.removeprefix("./").rstrip("/"): member for member in self.tar.getmembers()}
        self.members.pop("/", None)
        with tarfile.open(fileobj=io.BytesIO(control)) as scripts:
            self.scripts = {member.name.removeprefix("./"): scripts.extractfile(member).read().decode()
                            for member in scripts.getmembers() if member.isfile()}

    def has(self, path: str) -> bool:
        return path in self.members

    def has_below(self, path: str) -> bool:
        return any(name == path or name.startswith(path + "/") for name in self.members)

    def read(self, path: str) -> str:
        return self.tar.extractfile(self.members[path]).read().decode()

    def files(self) -> list[str]:
        """Its files and links, not its folders."""
        return sorted(name for name, member in self.members.items() if not member.isdir())


class TableTests(unittest.TestCase):
    """The table against the lists it accounts for; no .deb needed."""

    def test_every_path_has_one_row(self) -> None:
        paths, _ = table()
        self.assertTrue(paths)
        rows = [(matcher(row[0]), row) for row in paths]
        listed = takeover_paths()
        self.assertGreater(len(listed), 90)
        for path in listed:
            hits = [row[0] for rx, row in rows if rx.fullmatch(path)]
            with self.subTest(path=path):
                self.assertEqual(len(hits), 1, f"{path} needs exactly one row, has {hits}")
        for rx, row in rows:
            with self.subTest(row=row[0]):
                self.assertIn(row[1], KINDS)
                used = any(rx.fullmatch(path) for path in listed)
                # A `+` says that the list lacks the path: when the list has it, the `+` goes.
                self.assertEqual(used, not row[3].endswith("+"), "no listed path matches" if not used else "drop the +")

    def test_every_per_user_migration_has_a_row(self) -> None:
        _, users = table()
        have = [row[0] for row in users]
        self.assertEqual(sorted({name for name in have if have.count(name) > 1}), [])
        self.assertGreaterEqual(len(per_user_migrations()), 44)
        self.assertEqual(sorted(set(have) ^ per_user_migrations()), [])

    def test_plan_has_the_same_table(self) -> None:
        # The plan's reviewer check reads the plan; a row corrected here is corrected there too.
        plan = PLAN.read_text(encoding="utf-8")
        self.assertEqual(re.search(r"`AREA` = `(.+?)`\n", plan)[1], AREA)
        blocks = ["".join(line + "\n" for line in block.splitlines() if not line.startswith("#") or "\t" in line)
                  for block in re.findall(r"```tsv\n(.*?)```", plan, re.S)]
        self.assertEqual(tsv_blocks("".join(blocks)), table())

    def test_matcher(self) -> None:
        rx = matcher("/a/{b,c/{d,}}x/**")
        for path, expected in (("/a/bx", True), ("/a/c/x/y/z", True), ("/a/c/dx", True), ("/a/bxy", False),
                               ("/a/cx", False), ("/a/c/ex", False), ("/a/x", False)):
            with self.subTest(path=path):
                self.assertEqual(bool(rx.fullmatch(path)), expected)
        self.assertTrue(matcher("/a/*.mo").fullmatch("/a/b.mo"))
        self.assertFalse(matcher("/a/*.mo").fullmatch("/a/b/c.mo"))
        self.assertEqual(expand("/p/{a,b}.desktop{,.distrib}"),
                         ["/p/a.desktop", "/p/a.desktop.distrib", "/p/b.desktop", "/p/b.desktop.distrib"])

    def test_golden_allow_file_is_valid(self) -> None:
        sys.path.insert(0, str(QA_TOOLS))
        try:
            import qa_golden
        finally:
            sys.path.remove(str(QA_TOOLS))
        rules = qa_golden.load_allow(GOLDEN_ALLOW)
        self.assertTrue(rules)
        kinds = ("files:", "diversions:", "dconf:*:", "files:*:", "xfconf:*:")
        for rule in rules:
            with self.subTest(rule=rule.pattern):
                self.assertTrue(rule.pattern.startswith(kinds), "a kind of tools/qa/README.md, section 5")
                # Nothing of what a person sees: every account's wallpaper, panel and applets are no rule here.
                self.assertFalse(fnmatch.fnmatch("dconf:lan:/org/cinnamon/enabled-applets", rule.pattern))
                self.assertFalse(fnmatch.fnmatch("xfconf:lan:/xfce4-panel/panels/panel-1/plugin-ids", rule.pattern))


class BuiltPackagesTests(unittest.TestCase):
    """The table against the built packages of this source and caramos-ota."""

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg-deb")
        cls.files = {path.name.partition("_")[0]: path for path in (*debs(), ota_deb())}
        cls.debs = {name: Deb(path) for name, path in cls.files.items()}
        missing = sorted({*PACKAGE_OF_TASK.values(), "caramos-branding"} - set(cls.debs))
        if missing:
            raise FileNotFoundError(f"not built: {missing}")
        cls.paths, _ = table()

    def shipped_anywhere(self, path: str) -> list[str]:
        return [name for name, deb in self.debs.items() if deb.has_below(path)]

    def original(self, path: str) -> list[str]:
        """The packages that put the owner's file back where CaramOS's content is (an .originals line)."""
        return [name for name, deb in self.debs.items() if deb.has(f"/usr/share/caramos/originals/22.3{path}")]

    def override(self) -> dict[str, set[str]]:
        """Section -> keys of the joined gschema override of caramos-settings-common."""
        text = self.debs["caramos-settings-common"].read("/usr/share/glib-2.0/schemas/zz_caramos.gschema.override")
        sections: dict[str, set[str]] = {}
        section = ""
        for line in text.splitlines():
            if line.startswith("["):
                section = line.strip("[]")
            elif "=" in line and not line.startswith("#"):
                sections.setdefault(section, set()).add(line.partition("=")[0].strip())
        return sections

    def manifest(self, package: str) -> dict[str, list[str]]:
        """Target -> fields of the patch manifest that 2b's tool installs for the package."""
        lines = self.debs[package].read(f"/usr/share/caramos/patches/{package}/manifest").splitlines()
        return {fields[1]: fields for fields in (line.split("\t") for line in lines if line)}

    def check(self, row: list[str]) -> None:
        path, how, target, task = row
        package = PACKAGE_OF_TASK.get(task.rstrip("+"))
        if how in ("ship", "moved", "dconf"):
            for one in targets(row):
                self.assertTrue(self.debs[package].has(one), f"{package} does not ship {one}")
        elif how == "patch":
            manifest = self.manifest(package)
            for one, old in zip(targets(row), expand(path)):
                self.assertIn(one, manifest, f"{package} does not patch {one}")
                if old.endswith(".distrib"):  # the owner's file at .distrib: the line is `local:.distrib`
                    self.assertEqual(manifest[one][3], ".distrib")
        elif how == "hide":
            postinst = self.debs[package].scripts["postinst"]
            for one, old in zip(targets(row), expand(path)):
                call = re.search(rf"^\s*caramos_hide {re.escape(one)} \S+ (\S+)$", postinst, re.M)
                self.assertIsNotNone(call, f"{package}'s postinst does not hide {one}")
                if old.endswith(".distrib"):
                    self.assertEqual(call[1], "local", call[0])
        elif how == "override":
            schema, key = target.split()
            sections = self.override()
            found = {section for section, keys in sections.items() if key in keys
                     and (section == schema if ":" in schema else section.partition(":")[0] == schema)}
            self.assertTrue(found, f"the joined override has no {key} in [{schema}]")
        elif how == "applet":
            uuid, key = target.split()
            settings = json.loads(self.debs["caramos-settings-cinnamon"].read(
                f"/usr/share/cinnamon/applets/{uuid}/settings-override.json"))
            self.assertIn(key, settings)
        elif how == "drop":
            for one in expand(path):
                self.assertEqual(self.shipped_anywhere(folder_of(one)), [], f"{one} is dropped, but shipped")
        elif how == "2c":
            for one in targets(row):
                shipped = [name for name in ("caramos-settings-common", "caramos-branding") if self.debs[name].has(one)]
                self.assertTrue(shipped or (ARTWORK_FILES / one.lstrip("/")).exists(), f"2c does not ship {one}")
        else:
            self.fail(f"unknown kind {how}")

    def test_rows_are_true(self) -> None:
        for row in self.paths:
            with self.subTest(row=row[0], how=row[1]):
                self.check(row)

    def test_the_test_sees_a_false_row(self) -> None:
        for row in (
            ["/x", "ship", "/etc/xdg/xfce4/panel/docklike-9.rc", "7"],
            ["/x", "moved", "/usr/share/caramos/xfce", "6"],
            ["/x", "dconf", "/etc/dconf/db/local.d/02-caramos-screenshot-keys", "6"],
            ["/usr/share/cinnamon/js/ui/main.js", "patch", "same path", "3"],
            ["/usr/share/xfce4/panel/plugins/whiskermenu.desktop", "patch", "same path", "3"],
            ["/x", "ship", "/etc/xdg/xfce4/panel/whiskermenu-1.rc", "6"],
            ["/usr/share/cinnamon-background-properties/linuxmint.xml.distrib", "hide",
             "/usr/share/cinnamon-background-properties/linuxmint.xml", "3"],
            ["/x", "hide", "/usr/share/gvfs/remote-volume-monitors/goa.monitor", "3"],
            ["/usr/share/cinnamon/js/ui/panel.js.distrib", "patch", "/usr/share/cinnamon/js/ui/panel.js", "3"],
            ["/x", "override", "org.cinnamon enabled-extensions", "6"],
            ["/x", "override", "org.gnome.nm-applet:X-Cinnamon show-applet", "7"],
            ["/x", "applet", "sound@cinnamon.org keyClose", "6"],
            ["/usr/share/cinnamon/applets/Cinnamenu@json/**", "drop", "anything", "5"],
            ["/etc/xdg/xfce4/panel/{nothing.rc,whiskermenu-1.rc}", "drop", "anything", "7"],
            ["/x", "2c", "/usr/share/xfce4/applications/thunar.desktop", "2c"],
        ):
            with self.subTest(row=row):
                with self.assertRaises(AssertionError):
                    self.check(row)

    def test_xfce_panel_plugins_are_required(self) -> None:
        # The panel's layout names the three plugins. Whisker is Ubuntu's; the dock and CaramOS's own plugin are only on
        # the CaramOS PPA, where a Depends would break CI's check of the dependencies.
        relations = {}
        for field in ("Depends", "Recommends"):
            text = subprocess.run(["dpkg-deb", "-f", str(self.files["caramos-settings-xfce"]), field],
                                  capture_output=True, text=True, check=True).stdout
            relations[field] = {name.strip().split()[0] for name in text.split(",") if name.strip()}
        self.assertIn("xfce4-whiskermenu-plugin", relations["Depends"])
        self.assertLessEqual({"xfce4-docklike-plugin", "xfce4-caramos-plugin"}, relations["Recommends"])
        self.assertFalse({"xfce4-docklike-plugin", "xfce4-caramos-plugin"} & relations["Depends"])

    def test_nothing_unexplained(self) -> None:
        sources = json.loads(SPICES.read_text(encoding="utf-8"))
        names = {f"{name}.mo" for source in sources for name in (source["uuid"], source["domain"]) if name}
        skel = {(language, f"{source['uuid']}.mo") for source in sources for language in source["skel"]}
        rows = [matcher(target + "/**") for row in self.paths for target in targets(row) if target.startswith("/")]
        rows += [matcher("/" + pattern) for pattern in EXPLAINED]
        for package in SETTINGS:
            for path in self.debs[package].files():
                parts = path.split("/")
                explained = any(rx.fullmatch(path) for rx in rows)
                if path.startswith("/usr/share/locale/") and parts[5:6] == ["LC_MESSAGES"]:
                    explained = len(parts) == 7 and parts[6] in names
                elif path.startswith("/etc/skel/.local/share/locale/") and parts[7:8] == ["LC_MESSAGES"]:
                    explained = len(parts) == 9 and (parts[6], parts[8]) in skel
                with self.subTest(package=package, path=path):
                    self.assertTrue(explained, "no row has this file")

    def test_replaced_paths_are_leftovers(self) -> None:
        known, listed = known_on_1_5_4(), leftover_paths()
        stays = [matcher(pattern) for pattern in STAYS]
        used = set()
        for row in self.paths:
            if row[1] not in REPLACED:
                continue
            rx = matcher(row[0])
            for path in sorted(path for path in known if rx.fullmatch(path)):
                if path in listed or self.shipped_anywhere(path) or self.original(path):
                    continue
                staying = [pattern for pattern, one in zip(STAYS, stays) if one.fullmatch(path)]
                used.update(staying)
                with self.subTest(row=row[0], path=path):
                    self.assertTrue(staying, "not in data/leftovers/, shipped and put back by no package, not in STAYS")
        self.assertEqual(sorted(set(STAYS) - used), [], "patterns of STAYS that no old path needs")


if __name__ == "__main__":
    unittest.main()
