"""tools/maintscripts.py, the build tool that composes the maintainer scripts from one file per area, and lib/common.sh
(README.md, "How content gets into a package").

Four kinds of test: the tool on a small source folder made in a temp folder (SourceCase); the same tool run by the real
debian/rules on a fake source package, with debhelper (BuiltWithDebhelperTests); the scripts of the six real .deb files
(BuiltScriptsTests); and the functions of lib/common.sh, run by sh in a fake root.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from dpkg_root_lint import find_unrooted_paths
from fakepkg import (
    LIB,
    PACKAGE_DIR,
    TOOL,
    UNIT,
    buildpackage,
    composed_deb,
    make_deb,
    maintscripts,
    whole_source,
    write_source,
)
from harness import FakeRoot, debs, ota_deb, require_tools

SCRIPTS = ("preinst", "postinst", "prerm", "postrm")
SHA_X = "ab" * 32
# What debhelper puts into a script between these two lines is debhelper's, not ours to lint.
DEBHELPER_SECTION_RE = re.compile(r"^# Automatically added by dh_.*?^# End automatically added section\n", re.M | re.S)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def md5(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()


class TempFolderCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-maintscripts-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def write(self, relative: str, text: str) -> Path:
        path = self.tmp / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


def run_script(text: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    """A composed script run by sh, as dpkg runs it: the event and its versions as arguments."""
    with tempfile.NamedTemporaryFile("w", suffix=".sh", encoding="utf-8") as script:
        script.write(text)
        script.flush()
        return subprocess.run(
            ["sh", script.name, *args],
            env={"PATH": os.environ["PATH"], "DPKG_ROOT": "", "DPKG_MAINTSCRIPT_PACKAGE": "p", **env},
            capture_output=True,
            text=True,
            check=False,
        )


class SourceCase(TempFolderCase):
    """A small source folder with one binary package, `p`, whose scripts the tool composes."""

    BINARY = "p"

    def source(
        self,
        areas: dict[str, str] | None = None,
        shipped: dict[str, str] | None = None,
        patch_files: dict[str, str] | None = None,
        checksums: dict[str, list[str]] | None = None,
        lib: dict[str, str] | None = None,
    ) -> Path:
        """The source folder; `shipped` goes into the tree of the binary package, `lib` replaces the real lib/."""
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        write_source(folder, self.BINARY, areas=areas, patch_files=patch_files, checksums=checksums)
        if lib is not None:
            (folder / "lib").unlink()
            (folder / "lib").mkdir()
            for name, text in lib.items():
                (folder / "lib" / name).write_text(text, encoding="utf-8")
        for path, text in (shipped or {}).items():
            target = self.tree(folder) / path.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return folder

    def tree(self, folder: Path) -> Path:
        return folder / "debian" / self.BINARY

    def compose(self, folder: Path, editions: str = "Cinnamon") -> dict[str, str]:
        return maintscripts.compose(folder, self.BINARY, self.tree(folder), editions=editions)

    def install(self, folder: Path, editions: str = "Cinnamon") -> Path:
        maintscripts.install(folder, self.BINARY, self.tree(folder), editions=editions)
        return self.tree(folder)


# Functions that say what was called, in place of the real lib/.
RECORDING_LIB = {
    "record.sh": "".join(
        f'{name}() {{ echo "{name} $*"; }}\n'
        for name in (
            "caramos_edition_guard",
            "caramos_adopt_preinst",
            "caramos_adopt_postinst",
            "caramos_adopt_postrm",
            "caramos_diversions_keep",
            "caramos_undivert_all",
            "caramos_hide",
            "caramos_replace",
            "caramos_put_back",
            "caramos_line_back",
            "caramos_patches_apply",
            "caramos_patches_release",
            "caramos_patched_changed",
            "caramos_patched_withdraw",
        )
    )
}


class ComposeTests(SourceCase):
    def test_two_areas_joined_in_order(self) -> None:
        patches = {"one/6.6/a.js.patch": "x\n", "two/6.6/b.js.patch": "y\n",
                   "two/6.6/b.js.1x-blocks": f"{'0' * 64}  red\n"}
        areas = {
            "20-a.patches": "# the first area\none /usr/share/x/a.js owner-a\n",
            "30-b.patches": "\ntwo /usr/share/x/b.js owner-b local:.distrib\n",
        }
        tree = self.install(self.source(areas, patch_files=patches))
        folder = tree / "usr/share/caramos/patches/p"
        # The last column: the md5 of the name's patches, each with its path below patches/<name>/ and a 0 byte.
        one = hashlib.md5(b"6.6/a.js.patch\0x\n\0").hexdigest()
        two = hashlib.md5(f"6.6/b.js.1x-blocks\0{'0' * 64}  red\n\0".encode() + b"6.6/b.js.patch\0y\n\0").hexdigest()
        self.assertEqual(
            (folder / "manifest").read_text(encoding="utf-8"),
            f"one\t/usr/share/x/a.js\towner-a\t.real\t\t{one}\ntwo\t/usr/share/x/b.js\towner-b\t.distrib\tlocal\t{two}\n",
        )
        self.assertEqual((folder / "one/6.6/a.js.patch").read_text(encoding="utf-8"), "x\n")
        self.assertEqual((folder / "two/6.6/b.js.patch").read_text(encoding="utf-8"), "y\n")
        self.assertEqual((folder / "two/6.6/b.js.1x-blocks").read_text(encoding="utf-8"), f"{'0' * 64}  red\n")

        areas["30-b.patches"] = "two /usr/share/x/b.js\n"
        with self.assertRaises(maintscripts.MaintscriptError) as caught:
            self.compose(self.source(areas, patch_files=patches))
        self.assertTrue(str(caught.exception).startswith("debian/p.d/30-b.patches:1: "), caught.exception)

    def everything(self) -> Path:
        """A package that uses every kind of line, with a library that only says what is called."""
        areas = {
            "20-a.hide": "/usr/share/h1 owner-h\n/usr/share/h2 owner-h local:.distrib\n",
            "20-a.replace": "/etc/r1 owner-1|owner-2 /etc/own/r1\n",
            "20-a.patches": "clock /usr/share/x/b.js owner-p\nclock /usr/share/x/c.js owner-p\n",
            "20-a.originals": "/etc/o1 owner-o\n",
            "20-a.line-back": '/etc/default/g\tNAME="Old"\t'
            "NAME=`( . /etc/x; echo ${N:-U} ) 2>/dev/null || echo 'U'`\n",
            **{f"20-a.{script}": f'echo "fragment a {script} $1 $2"\n' for script in SCRIPTS},
            **{f"30-b.{script}": f'echo "fragment b {script} $1 $2"\n' for script in SCRIPTS},
        }
        folder = self.source(
            areas,
            shipped={"/etc/a": "a", "/etc/dconf/db/local.d/50-x": "k"},
            patch_files={"clock/6.6/b.js.patch": "x\n", "clock/6.6/c.js.patch": "x\n"},
            checksums={"/etc/o1": [SHA_X]},
            lib=RECORDING_LIB,
        )
        control = self.tree(folder) / "DEBIAN"
        control.mkdir()
        for script in SCRIPTS:
            # What dh_installdeb writes when only debhelper's snippets go into the script.
            (control / script).write_text(f'#!/bin/sh\nset -e\necho "debhelper {script} $1"\n', encoding="utf-8")
        return folder

    def test_order_of_events(self) -> None:
        """The table of S2 in plan-phase-2b.md, one row after the other, for every argument dpkg gives a script."""
        scripts = self.compose(self.everything())
        self.assertEqual(sorted(scripts), sorted(SCRIPTS))

        targets = "/usr/share/h1 /usr/share/h2 /etc/r1 /usr/share/x/b.js /usr/share/x/c.js"
        diversions = [
            # What an older version had goes back before anything of this one is made: first the patched files, which
            # are recorded in their order.
            f"caramos_patched_changed {targets}",
            f"caramos_diversions_keep {targets}",
            "caramos_hide /usr/share/h1 owner-h ",
            "caramos_hide /usr/share/h2 owner-h local",
            "caramos_replace /etc/r1 owner-1|owner-2 /etc/own/r1 ",
            "caramos_put_back /etc/r1 owner-1|owner-2 .distrib",
        ]
        # The last one first, so that no file is left calling another that has already gone back. Of each: whether it was
        # a migration's local diversion, and what of ours is at the path: a patched file, a link to our file, or nothing.
        undivert = "caramos_undivert_all " + " ".join(
            (
                "/usr/share/x/c.js .real owner-p  patched",
                "/usr/share/x/b.js .real owner-p  patched",
                "/etc/r1 .distrib owner-1|owner-2  /etc/own/r1",
                "/usr/share/h2 .distrib owner-h local ",
                "/usr/share/h1 .distrib owner-h  ",
            )
        )
        line_back = (
            "caramos_line_back /etc/default/g NAME=\"Old\" NAME=`( . /etc/x; echo ${N:-U} ) 2>/dev/null || echo 'U'`"
        )
        adopt_preinst = [
            f"caramos_adopt_preinst /etc/a {sha256('a')}",
            f"caramos_adopt_preinst /etc/dconf/db/local.d/50-x {sha256('k')}",
        ]
        adopt_postinst = [
            f"caramos_adopt_postinst /etc/a {sha256('a')}",
            f"caramos_adopt_postinst /etc/dconf/db/local.d/50-x {sha256('k')}",
        ]
        adopt_postrm = ["caramos_adopt_postrm /etc/a", "caramos_adopt_postrm /etc/dconf/db/local.d/50-x"]
        originals = [f"caramos_put_back /etc/o1 owner-o - {SHA_X}"]
        patches = ["caramos_patches_apply "]
        # With the record of the patched files, and for a computer without it.
        release = ["caramos_patched_withdraw ", "caramos_patches_release clock /usr/share/x/b.js /usr/share/x/c.js"]

        def fragments(script: str, *args: str) -> list[str]:
            event = f"{args[0]} {args[1] if len(args) > 1 else ''}"
            return [f"fragment {area} {script} {event}" for area in "ab"]

        def before(script: str, *args: str) -> list[str]:  # preinst and postinst: ours, then debhelper's part
            return [*fragments(script, *args), f"debhelper {script} {args[0]}"]

        def after(script: str, *args: str) -> list[str]:  # prerm and postrm: debhelper's part, then ours
            return [f"debhelper {script} {args[0]}", *fragments(script, *args)]

        table: list[tuple[str, tuple[str, ...], list[str]]] = [
            (
                "preinst",
                ("install",),
                ["caramos_edition_guard Cinnamon", *adopt_preinst, *before("preinst", "install")],
            ),
            ("preinst", ("upgrade", "1"), [*adopt_preinst, *before("preinst", "upgrade", "1")]),
            ("preinst", ("abort-upgrade", "2"), before("preinst", "abort-upgrade", "2")),
            (
                "postinst",
                ("configure",),
                [*adopt_postinst, *diversions, *originals, line_back, *patches, *before("postinst", "configure")],
            ),
            (
                "postinst",
                ("configure", "1"),
                [*adopt_postinst, *diversions, *originals, *patches, *before("postinst", "configure", "1")],
            ),
            (
                "postinst",
                ("abort-remove", "in-favour"),
                [*diversions, *patches, *before("postinst", "abort-remove", "in-favour")],
            ),
            *[
                ("postinst", (event, "x"), [*patches, *before("postinst", event, "x")])
                for event in ("triggered", "abort-deconfigure", "abort-upgrade")
            ],
            ("prerm", ("remove",), [*after("prerm", "remove"), *release, undivert]),
            *[
                ("prerm", (event, "2"), after("prerm", event, "2"))
                for event in ("upgrade", "failed-upgrade", "deconfigure")
            ],
            *[
                ("postrm", args, [*after("postrm", *args), *adopt_postrm, *release, undivert])
                for args in (("remove",), ("purge",), ("abort-install",))
            ],
            # The fragments then find the paths given back, as on a purge after the removal.
            ("postrm", ("disappear", "other", "2"),
             ["debhelper postrm disappear", *release, undivert, *fragments("postrm", "disappear", "other", "2"),
              *adopt_postrm]),
            ("postrm", ("abort-upgrade", "2"), [*after("postrm", "abort-upgrade", "2"), *adopt_postrm]),
            *[("postrm", (event, "2"), after("postrm", event, "2")) for event in ("upgrade", "failed-upgrade")],
        ]
        for script, args, expected in table:
            with self.subTest(script=script, args=args):
                result = run_script(scripts[script], *args, DPKG_ROOT=str(self.tmp / "no-such-root"))
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout.splitlines(), expected)

    def test_a_failed_call_fails_the_script(self) -> None:
        # No call of the tool stands in a condition, where sh would not see that it failed.
        folder = self.everything()
        library = folder / "lib/record.sh"
        root = self.tmp / "failed"
        for function, script, args in (
            ("caramos_edition_guard", "preinst", ("install",)),
            ("caramos_adopt_preinst", "preinst", ("upgrade", "1")),
            ("caramos_adopt_postinst", "postinst", ("configure",)),
            ("caramos_patched_changed", "postinst", ("configure",)),
            ("caramos_diversions_keep", "postinst", ("configure",)),
            ("caramos_hide", "postinst", ("configure",)),
            ("caramos_replace", "postinst", ("configure",)),
            ("caramos_put_back", "postinst", ("configure",)),
            ("caramos_line_back", "postinst", ("configure",)),
            ("caramos_patches_apply", "postinst", ("triggered", "x")),
            ("caramos_patched_withdraw", "prerm", ("remove",)),
            ("caramos_patches_release", "prerm", ("remove",)),
            ("caramos_patches_release", "postrm", ("purge",)),
            ("caramos_undivert_all", "prerm", ("remove",)),
            ("caramos_adopt_postrm", "postrm", ("abort-upgrade", "2")),
            ("caramos_undivert_all", "postrm", ("purge",)),
        ):
            with self.subTest(function=function, script=script):
                text = RECORDING_LIB["record.sh"] + f'{function}() {{ echo "{function} fails"; return 7; }}\n'
                library.write_text(text, encoding="utf-8")
                result = run_script(self.compose(folder)[script], *args, DPKG_ROOT=str(root))
                self.assertEqual(result.returncode, 7)
                self.assertTrue(result.stdout.endswith(f"{function} fails\n"), result.stdout)
        # The two things the tool does without a library: folders stand in their way here.
        library.write_text(RECORDING_LIB["record.sh"], encoding="utf-8")
        scripts = self.compose(folder)
        (root / "var/lib/caramos-ota/dconf-update-pending").mkdir(parents=True)
        self.assertNotEqual(run_script(scripts["postinst"], "configure", DPKG_ROOT=str(root)).returncode, 0)
        (root / "var/lib/caramos-ota/dconf-update-pending").rmdir()
        (root / "etc/o1.caramos-new").mkdir(parents=True)
        self.assertNotEqual(run_script(scripts["postrm"], "purge", DPKG_ROOT=str(root)).returncode, 0)

    def test_temporary_files_deleted_after_a_removal(self) -> None:
        # The .caramos-new of an originals or line-back target: a kill between the copy and the rename leaves it.
        scripts = self.compose(self.everything())
        root = self.tmp / "root"
        for event, gone in (
            ("remove", True),
            ("purge", True),
            ("disappear", True),
            ("abort-install", True),
            ("abort-upgrade", False),
        ):
            with self.subTest(event=event):
                left = [self.write(f"root/etc/{name}.caramos-new", "") for name in ("o1", "default/g")]
                self.write("root/etc/o1", "the owner's")
                self.assertEqual(run_script(scripts["postrm"], event, DPKG_ROOT=str(root)).returncode, 0)
                self.assertEqual([path.exists() for path in left], [not gone] * 2)
                self.assertTrue((root / "etc/o1").exists())

    def test_dconf_flag(self) -> None:
        # caramos-ota's service runs `dconf update` at the next start: Cinnamon would crash under it in a session.
        scripts = self.compose(self.everything())
        self.assertNotRegex(re.sub(r"echo 'dconf update'", "", "".join(scripts.values())), r"dconf update")
        state = self.tmp / "root/var/lib/caramos-ota"
        flag = state / "dconf-update-pending"
        for script, args, written in (
            ("postinst", ("configure", "1"), True),
            ("postinst", ("triggered", "x"), False),
            ("postrm", ("remove",), True),
            ("postrm", ("purge",), True),
            ("postrm", ("disappear", "other", "2"), True),
            ("postrm", ("upgrade", "2"), False),
        ):
            with self.subTest(script=script, args=args):
                state.mkdir(parents=True, exist_ok=True)
                result = run_script(scripts[script], *args, DPKG_ROOT=str(self.tmp / "root"))
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                self.assertEqual(flag.exists(), written)
                if written:
                    self.assertEqual(flag.read_text(encoding="utf-8"), "dconf update\n")
                shutil.rmtree(state)
                # After a purge of caramos-ota its folder is gone: the script neither fails nor makes it again.
                result = run_script(scripts[script], *args, DPKG_ROOT=str(self.tmp / "root"))
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                self.assertFalse(state.exists())
        without = self.compose(self.source({}, shipped={"/etc/a": "a"}))
        self.assertNotIn("dconf-update-pending", "".join(without.values()))

    def test_fragment_takes_the_dconf_flag_back(self) -> None:
        # 40-session.postrm of caramos-settings-cinnamon, when nothing is left to compile: it runs after the flag.
        area = 'if [ "$1" = purge ]; then rm -- "$DPKG_ROOT/var/lib/caramos-ota/dconf-update-pending"; fi\n'
        script = self.compose(self.source({"40-a.postrm": area}, shipped={"/etc/dconf/db/local.d/50-x": "k"}))["postrm"]
        state = self.tmp / "root/var/lib/caramos-ota"
        state.mkdir(parents=True)
        for event, left in (("remove", True), ("purge", False)):
            with self.subTest(event):
                result = run_script(script, event, DPKG_ROOT=str(self.tmp / "root"))
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                self.assertEqual((state / "dconf-update-pending").exists(), left)

    def test_hidden_and_put_back(self) -> None:
        # The one pair of kinds that a target can have, in whatever order the files come: hidden first, so that the
        # owner's text is never in use, not for a moment.
        for areas in (
            {"20-a.hide": "/etc/x oo\n", "20-a.originals": "/etc/x oo\n"},
            {"20-a.originals": "/etc/x oo\n", "30-b.hide": "/etc/x oo\n"},
        ):
            with self.subTest(areas=sorted(areas)):
                postinst = self.compose(self.source(areas))["postinst"]
                calls = re.findall(r"^\s*(caramos_\w+ /etc/x .*)$", postinst, re.MULTILINE)
                self.assertEqual(calls, ["caramos_hide /etc/x oo ''", "caramos_put_back /etc/x oo -"])

    def test_origin_of_every_part(self) -> None:
        # Somebody who reads an installed script finds the line of the source without a search.
        areas = {
            "20-a.hide": "# two\n/usr/h1 oo\n\n/usr/h2 oo\n",
            "20-a.replace": "/etc/r oo /etc/own\n",
            "30-b.hide": "/usr/h3 oo\n",
            "30-b.originals": "/etc/o oo\n",
            "30-b.line-back": "/etc/g\ta\tb\n",
            "30-b.patches": "x /usr/b.js oo\nx /usr/c.js oo\n",
            "30-b.postinst": "caramos_log hello\n",
        }
        folder = self.source(areas, patch_files={"x/6.6/b.js.patch": "x\n", "x/6.6/c.js.patch": "x\n"})
        scripts = self.compose(folder)
        d = "debian/p.d"
        postinst = [line.strip() for line in scripts["postinst"].splitlines()]
        for origin, call in (
            (f"# {d}/20-a.hide:2, 4", "caramos_hide /usr/h1 oo ''"),
            (f"# {d}/30-b.hide:1", "caramos_hide /usr/h3 oo ''"),
            (f"# {d}/20-a.replace:1", "caramos_replace /etc/r oo /etc/own ''"),
            (f"# {d}/20-a.replace:1", "caramos_put_back /etc/r oo .distrib"),
            (f"# {d}/30-b.originals:1", "caramos_put_back /etc/o oo -"),
            (f"# {d}/30-b.line-back:1", 'if [ -z "$2" ]; then caramos_line_back /etc/g a b; fi'),
            (f"# {d}/30-b.patches:1, 2", "caramos_patches_apply"),
            (f"# {d}/30-b.postinst", "("),
        ):
            with self.subTest(call=call):
                self.assertEqual(postinst[postinst.index(call) - 1] if call != "(" else origin, origin)
                self.assertIn(origin, postinst)
        self.assertEqual(postinst[postinst.index("caramos_hide /usr/h2 oo ''") - 1], "caramos_hide /usr/h1 oo ''")
        # The lines that the undoing takes back, in its order.
        origins = [f"{d}/30-b.patches:2, 1", f"{d}/20-a.replace:1", f"{d}/30-b.hide:1", f"{d}/20-a.hide:4, 2"]
        for script in ("prerm", "postrm"):
            lines = [line.strip() for line in scripts[script].splitlines()]
            index = next(n for n, line in enumerate(lines) if line.startswith("caramos_undivert_all "))
            self.assertEqual(lines[index - 4 : index], [f"# {origin}" for origin in origins])
        # Every function stands below the name of its library.
        for name, text in scripts.items():
            library = ""
            for line in text.splitlines():
                if line.startswith("# lib/"):
                    library = line.removeprefix("# ")
                elif match := re.match(r"(caramos_\w+)\(\)", line):
                    source = (LIB.parent / library).read_text(encoding="utf-8")
                    self.assertIn(f"\n{match[1]}()", f"\n{source}", name)
        # The same on every machine and on every run: no time, no absolute path of the build.
        self.assertEqual(self.compose(folder), scripts)
        self.assertNotIn(str(self.tmp), "".join(scripts.values()))

    def test_empty_fragment(self) -> None:
        for fragment in ("", "\n", "# nothing to do yet\n"):
            with self.subTest(fragment=fragment):
                script = self.compose(self.source({"20-a.postinst": fragment}))["postinst"]
                result = run_script(script, "configure")
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_own_file_shipped_as_long_as_its_row(self) -> None:
        # dpkg deletes the files that version 2 no longer has when it unpacks it; the link to one of them goes only when
        # version 2 is configured.
        line = {"20-a.replace": "/etc/issue base-files /usr/lib/p/issue\n"}
        table = "data/own-files.tsv"

        def mistakes(row: str | None, *, areas: dict[str, str], shipped: bool, version: str = "1.7.1") -> str:
            folder = self.source(areas, shipped={"/usr/lib/p/issue": "own"} if shipped else {})
            changelog = f"p ({version}) noble; urgency=medium\n\n  * x\n"
            (folder / "debian/changelog").write_text(changelog, encoding="utf-8")
            (folder / table).unlink()
            if row is not None:
                (folder / table).write_text(f"# x\n{row}", encoding="utf-8")
            try:
                self.compose(folder)
            except maintscripts.MaintscriptError as error:
                return str(error)
            return ""

        row = "p\t/etc/issue\t/usr/lib/p/issue\t{}\n".format
        self.assertEqual(mistakes(row("-"), areas=line, shipped=True), "")
        # The next version without the line: the table remembers it.
        said = mistakes(row("-"), areas={}, shipped=True, version="1.7.1~test2-0caramos1")
        self.assertRegex(said, rf"^{table}:2: no \.replace line puts /usr/lib/p/issue at /etc/issue.* write 1\.7\.1 in")
        # Shipped as long as the row is there, also in later versions: a computer may skip 1.7.1.
        for version in ("1.7.1", "1.7.1~test2-0caramos1", "1.7.1-0caramos2", "1.7.1.1", "1.7.2-0caramos1"):
            self.assertEqual(mistakes(row("1.7.1"), areas={}, shipped=True, version=version), "")
            said = mistakes(row("1.7.1"), areas={}, shipped=False, version=version)
            self.assertRegex(said, rf"^{table}:2: ship /usr/lib/p/issue as long as this row is there: 1\.7\.1 was ")
        # A new line, another own file in a line, and rows that are not right.
        new = f"debian/p.d/20-a.replace:1: add this row to {table}, with tabs: p /etc/issue /usr/lib/p/issue -"
        self.assertEqual(mistakes("", areas=line, shipped=True), new)
        said = mistakes(row("-").replace("lib/p/", "lib/p/old-"), areas=line, shipped=True).splitlines()
        self.assertEqual([said[0].partition(": no .replace line")[0], *said[1:]], [f"{table}:2", new])
        self.assertIn("has the line: write -", mistakes(row("1.7.1"), areas=line, shipped=True))
        self.assertIn("write <package>TAB", mistakes(row("-") + "p /etc/issue /x -\n", areas=line, shipped=True))
        self.assertIn("the table is missing", mistakes(None, areas=line, shipped=True))
        self.assertEqual(mistakes(None, areas={}, shipped=True), "")
        # One that a script makes, such as /etc/caramos/identity/issue: dpkg never deletes it.
        self.assertEqual(mistakes(None, areas=line, shipped=False), "")
        self.assertEqual(mistakes("", areas=line, shipped=False), "")
        # Another package's row.
        self.assertEqual(mistakes("q" + row("-")[1:], areas={}, shipped=False), "")

    def test_old_diversions_undone_without_a_line(self) -> None:
        # Version 2 declares no diversion any more: what version 1 diverted must still go, at the upgrade and at the
        # removal, so every package has these calls.
        scripts = self.compose(self.source({}, lib=RECORDING_LIB))
        changed = "caramos_patched_changed \ncaramos_diversions_keep \n"
        gone = "caramos_patched_withdraw \ncaramos_undivert_all \n"
        self.assertEqual(run_script(scripts["postinst"], "configure", "1").stdout, changed)
        self.assertEqual(run_script(scripts["prerm"], "remove").stdout, gone)
        self.assertEqual(run_script(scripts["postrm"], "purge").stdout, gone)

    def test_fragment_runs_in_its_own_shell(self) -> None:
        first = 'x=from-a\nif [ "$1" = configure ]; then echo a; exit 0; fi\necho not-reached'
        areas = {"20-a.postinst": first, "30-b.postinst": 'echo "b sees [$x] $1 $2"\n'}
        script = self.compose(self.source(areas))["postinst"]
        result = run_script(script, "configure", "1.7.0")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(result.stdout, "a\nb sees [] configure 1.7.0\n")

        for failing in ("false\n", "exit 3\n", "ls /nonexistent/x >/dev/null 2>&1\necho after\n", "true && false\n"):
            with self.subTest(fragment=failing):
                script = self.compose(self.source(areas | {"20-a.postinst": failing}))["postinst"]
                result = run_script(script, "configure")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")

    def test_fragment_stays_as_written(self) -> None:
        # Python's splitlines() would cut at U+2028 and the form feed, and change what the here-document says.
        fragment = "cat <<'X'\na\u2028b\x0cc\n\n  # d\nX\n"
        script = self.compose(self.source({"20-a.postinst": fragment}))["postinst"]
        self.assertEqual(run_script(script, "configure").stdout, "a\u2028b\x0cc\n\n  # d\n")

    def test_fragment_that_ends_in_a_false_condition_is_no_failure(self) -> None:
        # The commonest way to end a fragment; for every other event its status is 1.
        areas = {"20-a.postinst": '[ "$1" = configure ] && echo configured'}
        script = self.compose(self.source(areas))["postinst"]
        for event, output in (("configure", "configured\n"), ("triggered", "")):
            result = run_script(script, event)
            self.assertEqual((result.returncode, result.stdout), (0, output), event)

    def test_library_knows_the_event(self) -> None:
        # Inside a function $1 is the function's own, and caramos_adopt_postrm does something more on purge.
        lib = {"record.sh": RECORDING_LIB["record.sh"] + 'caramos_adopt_postrm() { echo "$caramos_event $1"; }\n'}
        script = self.compose(self.source({}, shipped={"/etc/a": "a"}, lib=lib))["postrm"]
        self.assertIn("purge /etc/a\n", run_script(script, "purge").stdout)

    def test_only_used_libraries_inlined(self) -> None:
        def defined(text: str) -> set[str]:
            return set(re.findall(r"^(caramos_\w+)\(\)", text, re.MULTILINE))

        real = {path.name: defined(path.read_text(encoding="utf-8")) for path in LIB.glob("*.sh")}
        scripts = self.compose(self.source({}))
        self.assertTrue(real["edition.sh"] <= defined(scripts["preinst"]))
        for name in ("adopt.sh", "divert.sh", "originals.sh", "patched.sh", "patches.sh"):
            self.assertFalse(real[name] & defined(scripts["preinst"]), name)
        for name in ("adopt.sh", "edition.sh", "originals.sh", "patches.sh"):
            self.assertFalse(real[name] & defined(scripts["postinst"]), name)
        # What an older version diverted or patched can go back in every other script.
        for script in ("postinst", "prerm", "postrm"):
            self.assertTrue(real["divert.sh"] | real["patched.sh"] <= defined(scripts[script]), script)
        # A function that a fragment calls.
        scripts = self.compose(self.source({"20-a.preinst": "caramos_put_back /etc/x owner - \n"}))
        self.assertTrue(real["originals.sh"] <= defined(scripts["preinst"]))
        # A comment is no call.
        scripts = self.compose(self.source({"20-a.preinst": "# like caramos_put_back\ntrue\n"}))
        self.assertNotIn("caramos_put_back", defined(scripts["preinst"]))

    def test_libraries_bring_what_they_use(self) -> None:
        lib = RECORDING_LIB | {
            "a.sh": "caramos_log() { caramos_b; }\n",
            "b.sh": "caramos_b() {\n    caramos_c\n}\n",
            "c.sh": "caramos_c() { echo c; }\n",
            "d.sh": "caramos_d() { echo d; }\n",
        }
        script = self.compose(self.source({"20-a.postinst": "caramos_log x\n"}, lib=lib))["postinst"]
        self.assertTrue(run_script(script, "configure").stdout.endswith("c\n"))
        self.assertNotIn("caramos_d()", script)

    def test_no_comment_lines_of_libraries(self) -> None:
        lib = RECORDING_LIB | {
            "common.sh": "# A long story.\ncaramos_log() {\n    # why\n\n    echo \"# not a comment: $1\"\n}\n"
        }
        fragment = "# why this area does it\ncaramos_log x\n"
        script = self.compose(self.source({"20-a.postinst": fragment}, lib=lib))["postinst"]
        self.assertNotIn("A long story", script)
        self.assertNotIn("# why\n", script)
        self.assertIn('echo "# not a comment: $1"', script)
        # A fragment stays as its author wrote it: that is what a person reads on the machine.
        self.assertIn(fragment, script)

    def test_every_etc_file_is_adopted(self) -> None:
        folder = self.source(
            {},
            shipped={"/etc/a": "new a", "/etc/b": "new b", "/etc/with space": "s", "/usr/share/c": "c"},
            checksums={"/etc/a": [SHA_X], "/etc/other": [SHA_X]},
            lib=RECORDING_LIB,
        )
        (self.tree(folder) / "etc/link").symlink_to("/usr/share/c")
        output = run_script(self.compose(folder)["preinst"], "upgrade", "1").stdout.splitlines()
        self.assertEqual(
            output,
            [
                f"caramos_adopt_preinst /etc/a {' '.join(sorted((SHA_X, sha256('new a'))))}",
                f"caramos_adopt_preinst /etc/b {sha256('new b')}",
                f"caramos_adopt_preinst /etc/with space {sha256('s')}",
            ],
        )

    def test_triggers_on_the_diverted_name(self) -> None:
        # dpkg fires a file trigger for the name a file is unpacked to, never for the diverted one.
        areas = {
            "20-a.patches": "one /usr/share/x/a.js owner-a\ntwo /usr/share/x/b.js owner-b local:.distrib\n",
            "20-a.triggers": "interest-noawait /usr/share/icons\n",
        }
        patches = {"one/6.6/a.js.patch": "x\n", "two/6.6/b.js.patch": "y\n"}
        folder = self.source(areas, patch_files=patches)
        control = self.tree(folder) / "DEBIAN"
        control.mkdir()
        (control / "triggers").write_text("activate-noawait debhelpers-own\n", encoding="utf-8")
        self.install(folder)
        self.assertEqual(
            (control / "triggers").read_text(encoding="utf-8").splitlines(),
            [
                "activate-noawait debhelpers-own",
                "interest-noawait /usr/share/x/a.js.real",
                "interest-noawait /usr/share/x/b.js.distrib",
                "interest-noawait /usr/share/icons",
            ],
        )
        self.assertEqual((control / "triggers").stat().st_mode & 0o777, 0o644)
        self.assertFalse((self.install(self.source({})) / "DEBIAN/triggers").exists())

    def test_depends_joined(self) -> None:
        areas = {
            "10-base.depends": "xfconf\n",
            "20-a.depends": "patch\nxfconf\npython3 (>= 3.12) | python3-minimal\n",
            "20-a.patches": "one /usr/share/x/a.js owner-a\n",
            "20-a.recommends": "earlyoom\n",
        }
        folder = self.source(areas, patch_files={"one/6.6/a.js.patch": "x\n"})
        substvars = folder / "debian/p.substvars"
        substvars.write_text("misc:Depends=\ncaramos:Depends=stale\n", encoding="utf-8")
        self.install(folder)
        self.assertEqual(
            substvars.read_text(encoding="utf-8").splitlines(),
            [
                "misc:Depends=",
                "caramos:Depends=xfconf, patch, python3 (>= 3.12) | python3-minimal",
                "caramos:Recommends=earlyoom",
            ],
        )
        # Always defined: every stanza of debian/control uses both.
        folder = self.source({})
        self.install(folder)
        self.assertEqual(
            (folder / "debian/p.substvars").read_text(encoding="utf-8"), "caramos:Depends=\ncaramos:Recommends=\n"
        )

    def test_copyright_joined(self) -> None:
        folder = self.source({})
        for name, text in (
            ("README", "how to write one\n"),
            ("30-b", "Files: b/*\nCopyright: B\nLicense: MIT\n"),
            ("20-a", "Files: a/*\nCopyright: A\nLicense: MIT"),
        ):
            path = folder / "debian/copyright.d" / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")
        target = self.tree(folder) / "usr/share/doc/p/copyright"
        target.parent.mkdir(parents=True)
        target.write_text("Files: *\nCopyright: C\nLicense: GPL-3+\n", encoding="utf-8")
        self.install(folder)
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            "Files: *\nCopyright: C\nLicense: GPL-3+\n"
            "\nFiles: a/*\nCopyright: A\nLicense: MIT\n"
            "\nFiles: b/*\nCopyright: B\nLicense: MIT\n",
        )

    def test_local_diversion_override_written(self) -> None:
        # lintian reports every script with `dpkg-divert --local`: the override is there exactly when a script has it.
        divert = 'caramos_hide() {\n    dpkg-divert --quiet --local --no-rename \\\n        --remove "$1"\n}\n'
        areas = {
            "20-a.hide": "/usr/share/h owner local:.distrib\n",
            "20-a.lintian-overrides": "# why\npackage-contains-file-in-etc-skel\n",
        }
        folder = self.source(areas, lib=RECORDING_LIB | {"divert.sh": divert})
        overrides = self.tree(folder) / "usr/share/lintian/overrides/p"
        overrides.parent.mkdir(parents=True)
        overrides.write_text("debhelpers-own\n", encoding="utf-8")
        self.install(folder)
        lines = overrides.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "debhelpers-own")
        self.assertEqual(lines.count("package-uses-local-diversion"), 1)
        self.assertTrue(lines[lines.index("package-uses-local-diversion") - 1].startswith("# "), lines)
        self.assertEqual(lines[-1], "package-contains-file-in-etc-skel")

        tree = self.install(self.source({"20-a.hide": "/usr/share/h owner\n"}, lib=RECORDING_LIB))
        self.assertFalse((tree / "usr/share/lintian/overrides/p").exists())

    def test_no_edition_known(self) -> None:
        # A new binary package that nobody gave an edition would have no guard at all.
        folder = self.source({})
        with self.assertRaisesRegex(maintscripts.MaintscriptError, r"p has no line in EDITIONS of tools/maint"):
            maintscripts.compose(folder, "p", self.tree(folder))

    def test_every_package_has_an_edition(self) -> None:
        control = (PACKAGE_DIR / "debian/control").read_text(encoding="utf-8")
        self.assertEqual(sorted(re.findall(r"^Package: (.*)$", control, re.M)), sorted(maintscripts.EDITIONS))


class BadLinesTests(SourceCase):
    """What a person sees who made a mistake: exit status 2, the file and the line, and what to write instead."""

    BINARY = "caramos-branding"  # the command line knows only the packages of EDITIONS

    def run_tool(self, folder: Path, command: str = "compose") -> subprocess.CompletedProcess[str]:
        (folder / "debian/control").write_text(f"Source: x\n\nPackage: {self.BINARY}\n", encoding="utf-8")
        argv = [sys.executable, "-IB", str(TOOL), command, self.BINARY]
        return subprocess.run(argv, cwd=folder, capture_output=True, text=True, check=False)

    def assert_refused(self, folder: Path, where: str, *says: str, command: str = "compose") -> None:
        result = self.run_tool(folder, command)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        lines = [line for line in result.stderr.splitlines() if line.startswith(where)]
        self.assertEqual(len(lines), 1, f"{where} not in:\n{result.stderr}")
        for text in says:
            self.assertIn(text, lines[0])

    def test_bad_lines_exit_2(self) -> None:
        d = f"debian/{self.BINARY}.d"
        ok = {"clock/6.6/b.js.patch": "x\n", "clock/6.6/c.js.patch": "x\n"}
        two = "clock /usr/x/b.js owner\nclock /usr/x/c.js owner\n"
        cases: dict[str, tuple[dict[str, str], dict[str, str], str, tuple[str, ...]]] = {
            # what is wrong: (areas, patch files, where the error is, what it says)
            "two columns": (
                {"20-a.patches": "# x\n\nclock /usr/x/b.js\n"},
                ok,
                f"{d}/20-a.patches:3: ",
                ("<name> <target path> <owner> [local:.distrib]", "clock /usr/x/b.js"),
            ),
            "five columns": ({"20-a.hide": "/usr/x a b c d\n"}, {}, f"{d}/20-a.hide:1: ", ("<target path> <owner>",)),
            "another suffix": (
                {"20-a.hide": "/usr/x owner local:.orig\n"},
                {},
                f"{d}/20-a.hide:1: ",
                ("local:.orig", "local:.distrib"),
            ),
            "replace without the own file": (
                {"20-a.replace": "/etc/issue base-files\n"},
                {},
                f"{d}/20-a.replace:1: ",
                ("<path of the own file>",),
            ),
            "own file is the target": (
                {"20-a.replace": "/etc/issue base-files /etc/issue\n"},
                {},
                f"{d}/20-a.replace:1: ",
                ("a path of its own",),
            ),
            "unknown patch folder": (
                {"20-a.patches": "clok /usr/x/b.js owner\n"},
                ok,
                f"{d}/20-a.patches:1: ",
                ("patches/clok/", "patches/clok/<series>/b.js.patch"),
            ),
            "one file of a group has no patch": (
                {"20-a.patches": two},
                {"clock/6.6/b.js.patch": "x\n"},
                f"{d}/20-a.patches:2: ",
                ("patches/clock/6.6/c.js.patch",),
            ),
            "series with three numbers": (
                {"20-a.patches": "clock /usr/x/b.js owner\n"},
                {"clock/6.6.4/b.js.patch": "x\n"},
                f"{d}/20-a.patches:1: ",
                ("patches/clock/6.6.4", "major.minor"),
            ),
            "patch of no target": (
                {"20-a.patches": "clock /usr/x/b.js owner\n"},
                ok,
                f"{d}/20-a.patches:1: ",
                ("patches/clock/6.6/c.js.patch", "<file name of the target>.1x-<id>.patch", "1x-blocks"),
            ),
            "checksums of no target": (
                {"20-a.patches": "clock /usr/x/b.js owner\n"},
                {"clock/6.6/b.js.patch": "x\n", "clock/6.6/c.js.1x-blocks": f"{'0' * 64}  x\n"},
                f"{d}/20-a.patches:1: ",
                ("patches/clock/6.6/c.js.1x-blocks",),
            ),
            "a checksum list with something else in it": (
                {"20-a.patches": "clock /usr/x/b.js owner\n"},
                {"clock/6.6/b.js.patch": "x\n", "clock/6.6/b.js.1x-blocks": f"# x\n{'0' * 64}  x\nabc  y\n"},
                "patches/clock/6.6/b.js.1x-blocks:3: ",
                ("<sha256, 64 lower-case digits>", "abc  y"),
            ),
            "group with two targets of one file name": (
                {"20-a.patches": "clock /usr/x/b.js owner\nclock /usr/y/b.js owner\n"},
                {"clock/6.6/b.js.patch": "x\n"},
                f"{d}/20-a.patches:2: ",
                ("b.js", f"{d}/20-a.patches:1"),
            ),
            "group with two owners": (
                {"20-a.patches": "clock /usr/x/b.js owner\n", "30-b.patches": "clock /usr/x/c.js other\n"},
                ok,
                f"{d}/30-b.patches:1: ",
                ("clock", "owner", "other", f"{d}/20-a.patches:1"),
            ),
            "hidden keyfile of dconf": (
                {"20-a.hide": "/etc/dconf/db/local.d/50-x owner\n"},
                {},
                f"{d}/20-a.hide:1: ",
                ("/etc/dconf/db/local.d/50-x", "dconf reads every file"),
            ),
            "replaced keyfile of dconf": (
                {"20-a.replace": "/etc/dconf/db/local.d/50-x owner /usr/share/x/50-x\n"},
                {},
                f"{d}/20-a.replace:1: ",
                ("/etc/dconf/db/", "dconf reads every file"),
            ),
            "patched keyfile of dconf": (
                {"20-a.patches": "clock /etc/dconf/db/local.d/b.js owner\n"},
                {"clock/6.6/b.js.patch": "x\n"},
                f"{d}/20-a.patches:1: ",
                ("/etc/dconf/db/", "dconf reads every file"),
            ),
            "owner with alternatives in .patches": (
                {"20-a.patches": "clock /usr/x/b.js a|b\n"},
                {"clock/6.6/b.js.patch": "x\n"},
                f"{d}/20-a.patches:1: ",
                ("a|b", "one package"),
            ),
            "target in two kinds": (
                {"20-a.hide": "/usr/x owner\n", "30-b.replace": "/etc/y owner /z\n/usr/x owner /z\n"},
                {},
                f"{d}/30-b.replace:2: ",
                ("/usr/x", f"{d}/20-a.hide:1"),
            ),
            "target of .hide and twice of .originals": (
                {"20-a.hide": "/usr/x owner\n", "30-b.originals": "/usr/x owner\n/usr/x owner\n"},
                {},
                f"{d}/30-b.originals:2: ",
                ("/usr/x", f"{d}/30-b.originals:1"),
            ),
            "relative target": ({"20-a.hide": "usr/x owner\n"}, {}, f"{d}/20-a.hide:1: ", ("usr/x", "absolute path")),
            "target with DPKG_ROOT": (
                {"20-a.hide": "$DPKG_ROOT/usr/x owner\n"},
                {},
                f"{d}/20-a.hide:1: ",
                ("without $DPKG_ROOT",),
            ),
            "no such package name": ({"20-a.hide": "/usr/x Owner\n"}, {}, f"{d}/20-a.hide:1: ", ("Owner", "package")),
            "spaces for tabs": (
                {"20-a.line-back": "/etc/x A=1 A=2\n"},
                {},
                f"{d}/20-a.line-back:1: ",
                ("<target path>TAB<the line now>TAB<the line to write>",),
            ),
            "relation with a comma": (
                {"20-a.depends": "patch,\n"},
                {},
                f"{d}/20-a.depends:1: ",
                ("one relation", "comma"),
            ),
            "no relation": ({"20-a.recommends": "patch (1.2)\n"}, {}, f"{d}/20-a.recommends:1: ", ("patch (>= 1.2)",)),
            "no trigger": (
                {"20-a.triggers": "/usr/share/icons\n"},
                {},
                f"{d}/20-a.triggers:1: ",
                ("interest-noawait",),
            ),
            "unknown kind": ({"20-a.patch": "x\n"}, {}, f"{d}/20-a.patch:1: ", ("patches", "line-back", "postinst")),
            "area name": ({"2-a.hide": "/usr/x o\n"}, {}, f"{d}/2-a.hide:1: ", ("<NN>-<area>.<kind>", "20-")),
            "fragment with #!": ({"20-a.postinst": "#!/bin/sh\ntrue\n"}, {}, f"{d}/20-a.postinst:1: ", ("#!",)),
            "fragment with #DEBHELPER#": (
                {"20-a.postinst": "true\n\n#DEBHELPER#\n"},
                {},
                f"{d}/20-a.postinst:3: ",
                ("#DEBHELPER#",),
            ),
            "fragment with a syntax error": (
                {"20-a.postinst": 'if [ "$1" = configure ]; then\n    true\n}\n'},
                {},
                f"{d}/20-a.postinst:3: ",
                ("Syntax error",),
            ),
            "fragment that closes its subshell": (
                {"20-a.postinst": "true\n)\n(\ntrue\n"},
                {},
                f"{d}/20-a.postinst:2: ",
                ("Syntax error",),
            ),
            "open here-document": ({"20-a.postinst": "cat <<X\nx\n"}, {}, f"{d}/20-a.postinst:2: ", ("here-document",)),
            "last line goes on": (
                {"20-a.postinst": "true\necho a \\\n"},
                {},
                f"{d}/20-a.postinst:2: ",
                ("\\ at the end",),
            ),
            "unknown function": (
                {"20-a.postinst": 'if true; then caramos_putback /etc/x o; fi\n'},
                {},
                f"{d}/20-a.postinst:1: ",
                ("caramos_putback", "caramos_put_back"),
            ),
            "function of the tool": (
                {"20-a.postinst": "true\ncaramos_hide /usr/x owner ''\n"},
                {},
                f"{d}/20-a.postinst:2: ",
                ("caramos_hide", "<area>.hide"),
            ),
        }
        for wrong, (areas, patch_files, where, says) in cases.items():
            with self.subTest(wrong=wrong):
                self.assert_refused(self.source(areas, patch_files=patch_files), where, *says)

    def test_backslash_at_the_end_that_joins_nothing(self) -> None:
        for fragment in ("echo a\\\\\n", "true # a \\\n", "# a \\\n"):
            with self.subTest(fragment=fragment):
                result = self.run_tool(self.source({"20-a.postinst": fragment}))
                self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_files_that_cannot_be_read(self) -> None:
        d = f"debian/{self.BINARY}.d"
        for name in (f"{d}/20-a.hide", f"{d}/20-a.postinst", "lib/x.sh"):
            with self.subTest(name=name):
                folder = self.source({"10-z.hide": "bad\n"}, lib={})
                path = folder / name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(b"# fine\n# caf\xe9\n")
                self.assert_refused(folder, f"{name}:2: ", "UTF-8")
                # The other mistakes are not hidden by it.
                self.assert_refused(folder, f"{d}/10-z.hide:1: ")
        for name in ("20-a.hide", "20-a.postinst"):
            with self.subTest(folder=name):
                folder = self.source({})
                (folder / d / name).mkdir(parents=True)
                self.assert_refused(folder, f"{d}/{name}:1: ", "folder", "file")
        folder = self.source({})
        (folder / "debian/copyright.d").mkdir()
        (folder / "debian/copyright.d/20-a").write_bytes(b"Files: x\nCopyright: Andr\xe9\n")
        self.assert_refused(folder, "debian/copyright.d/20-a:2: ", "UTF-8")

    def test_shipped_at_a_target(self) -> None:
        d = f"debian/{self.BINARY}.d"
        for kind, line in (
            ("replace", "/etc/issue base-files /etc/caramos/issue\n"),
            ("hide", "/etc/issue base-files\n"),
            ("originals", "/etc/issue base-files\n"),
            ("line-back", "/etc/issue\ta\tb\n"),
        ):
            with self.subTest(kind=kind):
                folder = self.source({f"20-a.{kind}": line}, shipped={"/etc/issue": "CaramOS"})
                self.assert_refused(folder, f"{d}/20-a.{kind}:1: ", "ships /etc/issue", "a path of its own")

    def test_every_mistake_at_once(self) -> None:
        # Three people wait for three builds otherwise.
        areas = {"20-a.hide": "/usr/x\n/usr/y Owner\n", "30-b.depends": "a, b\n", "40-c.postinst": "fi\n"}
        result = self.run_tool(self.source(areas))
        self.assertEqual(result.returncode, 2)
        self.assertEqual(len(result.stderr.splitlines()), 4, result.stderr)

    def test_no_mistakes_that_follow_from_another(self) -> None:
        # b.js.patch belongs to the line that lacks its owner: only that is wrong.
        patches = {"clock/6.6/b.js.patch": "x\n", "clock/6.6/c.js.patch": "x\n"}
        folder = self.source({"20-a.patches": "clock /usr/x/b.js\nclock /usr/x/c.js owner\n"}, patch_files=patches)
        self.assertEqual(len(self.run_tool(folder).stderr.splitlines()), 1)

    def test_whole_script_refused(self) -> None:
        # debhelper would take it without a word, and nothing of the tool's part would be in the way it is expected.
        for name in (f"{self.BINARY}.postinst", "preinst"):
            with self.subTest(name=name):
                folder = self.source({})
                (folder / "debian" / name).write_text("#!/bin/sh\n", encoding="utf-8")
                self.assert_refused(folder, f"debian/{name}:1: ", f"debian/{self.BINARY}.d/<NN>-<area>.")

    def test_folder_of_no_package(self) -> None:
        for name in ("debian/caramos-brandin.d", "payload/caramos-brandin"):
            with self.subTest(name=name):
                folder = self.source({})
                (folder / name).mkdir(parents=True)
                self.assert_refused(folder, f"{name}/: ", self.BINARY)
        # These belong to no package.
        folder = self.source({})
        (folder / "debian/build.d").mkdir()
        (folder / "debian/copyright.d").mkdir(exist_ok=True)
        self.assertEqual(self.run_tool(folder).returncode, 0)

    def test_copyright_name(self) -> None:
        folder = self.source({})
        (folder / "debian/copyright.d").mkdir()
        (folder / "debian/copyright.d/fonts.txt").write_text("Files: x\n", encoding="utf-8")
        self.assert_refused(folder, "debian/copyright.d/fonts.txt:1: ", "<NN>-<area>")

    def test_bad_checksum_table(self) -> None:
        folder = self.source({})
        table = folder / "data/known-checksums.tsv"
        table.write_text(f"# path\n/etc/a\t{SHA_X}\tota:1.5.4\n/etc/b\tabc\tota:1.5.4\n", encoding="utf-8")
        self.assert_refused(folder, "data/known-checksums.tsv:3: ", "<sha256")
        table.unlink()
        self.assert_refused(folder, "data/known-checksums.tsv:1: ", "missing")

    def test_editor_files_ignored(self) -> None:
        folder = self.source({"README": "notes\n", ".20-a.hide.swp": "x"})
        self.assertEqual(self.run_tool(folder).returncode, 0)


class PayloadTests(SourceCase):
    BINARY = "caramos-settings-common"

    def test_payload_copied_as_it_is(self) -> None:
        folder = self.source({})
        payload = folder / "payload" / self.BINARY
        (payload / "usr/libexec/caramos").mkdir(parents=True)
        (payload / "usr/libexec/caramos/tool").write_text("#!/bin/sh\n", encoding="utf-8")
        (payload / "usr/libexec/caramos/tool").chmod(0o755)
        (payload / "etc").mkdir()
        (payload / "etc/a").write_text("a", encoding="utf-8")
        (payload / "etc/link").symlink_to("/usr/share/nowhere")
        # What a build step of debian/build.d put there before stays.
        (self.tree(folder) / "usr/libexec/caramos").mkdir(parents=True)
        (self.tree(folder) / "usr/libexec/caramos/built").write_text("b", encoding="utf-8")
        (folder / "data/old-defaults.json").write_text("{}\n", encoding="utf-8")
        maintscripts.payload(folder, self.BINARY, self.tree(folder))
        tree = self.tree(folder)
        self.assertEqual((tree / "usr/libexec/caramos/tool").stat().st_mode & 0o777, 0o755)
        self.assertEqual((tree / "usr/libexec/caramos/built").read_text(encoding="utf-8"), "b")
        self.assertEqual((tree / "etc/a").read_text(encoding="utf-8"), "a")
        self.assertEqual(os.readlink(tree / "etc/link"), "/usr/share/nowhere")

    def test_adoption_tables(self) -> None:
        folder = self.source({}, checksums={"/etc/a": [SHA_X]})
        (folder / "data/old-defaults.json").write_text('{"schema": 1}\n', encoding="utf-8")
        leftovers = folder / "data/leftovers"
        leftovers.mkdir()
        (leftovers / "README").write_text("how\n", encoding="utf-8")
        (leftovers / "30-b.txt").write_text("# when: xfce\n/etc/b  # moved to /usr\n", encoding="utf-8")
        text = "# the boot screen\n# when: always\n\n/etc/a/x  # gone\n# when: unnamed\n/etc/a/  # empty then"
        (leftovers / "20-a.txt").write_text(text, encoding="utf-8")
        maintscripts.payload(folder, self.BINARY, self.tree(folder))
        shipped = self.tree(folder) / "usr/share/caramos/adoption"
        # The conditions go with the paths, and each list says where it begins (plan-phase-4b.md, Task 6).
        self.assertEqual(
            (shipped / "leftovers.txt").read_text(encoding="utf-8"),
            "# list: 20-a\n# when: always\n/etc/a/x  # gone\n# when: unnamed\n/etc/a/  # empty then\n"
            "# list: 30-b\n# when: xfce\n/etc/b  # moved to /usr\n",
        )
        for name in ("known-checksums.tsv", "old-defaults.json"):
            self.assertEqual((shipped / name).read_bytes(), (folder / "data" / name).read_bytes())
        (folder / "data/old-defaults.json").unlink()
        (leftovers / "40-c.txt").write_text("bad\n", encoding="utf-8")
        with self.assertRaises(maintscripts.MaintscriptError) as caught:
            maintscripts.payload(folder, self.BINARY, self.tree(folder))
        mistakes = str(caught.exception).splitlines()
        self.assertEqual(len(mistakes), 2, mistakes)
        self.assertTrue(mistakes[0].startswith("data/old-defaults.json:1: "), mistakes)
        self.assertTrue(mistakes[1].startswith("data/leftovers/40-c.txt:1: "), mistakes)
        # Only this package has them.
        maintscripts.payload(folder, "caramos-branding", folder / "debian/caramos-branding")
        self.assertFalse((folder / "debian/caramos-branding").exists())

        for name, text, says in (
            ("20-a.txt", "/etc/a\n", "a reason"),
            ("20-a.txt", "etc/a  # x\n", "<target path>"),
            ("a.txt", "/etc/a  # x\n", "<NN>-<area>.txt"),
        ):
            if name != "a.txt":
                text = f"# when: always\n{text}"
            with self.subTest(text=text):
                (folder / "data/old-defaults.json").write_text("{}\n", encoding="utf-8")
                for path in leftovers.iterdir():
                    path.unlink()
                (leftovers / name).write_text(text, encoding="utf-8")
                with self.assertRaises(maintscripts.MaintscriptError) as caught:
                    maintscripts.payload(folder, self.BINARY, self.tree(folder))
                line = 1 if name == "a.txt" else 2
                self.assertTrue(str(caught.exception).startswith(f"data/leftovers/{name}:{line}: "), caught.exception)
                self.assertIn(says, str(caught.exception))

    def test_a_list_without_a_condition_is_refused(self) -> None:
        # Read without its condition, a line of a second desktop's list would take that desktop's files away.
        folder = self.source({}, checksums={"/etc/a": [SHA_X]})
        (folder / "data/old-defaults.json").write_text("{}\n", encoding="utf-8")
        leftovers = folder / "data/leftovers"
        leftovers.mkdir()
        for text, line, says in (
            ("/etc/a  # x\n", 1, "# when: <word>"),
            ("# the old files\n\n/etc/a  # x\n# when: always\n", 3, "# when: <word>"),
            ("# when: sometimes\n/etc/a  # x\n", 1, "sometimes"),
            ("# when:always\n/etc/a  # x\n", 1, "# when: <word>"),
            ("# when: always xfce\n/etc/a  # x\n", 1, "# when: <word>"),
            ("# when: always\n# list: 20-b\n/etc/a  # x\n", 2, "# list:"),
        ):
            with self.subTest(text=text):
                (leftovers / "20-a.txt").write_text(text, encoding="utf-8")
                with self.assertRaises(maintscripts.MaintscriptError) as caught:
                    maintscripts.payload(folder, self.BINARY, self.tree(folder))
                self.assertTrue(str(caught.exception).startswith(f"data/leftovers/20-a.txt:{line}: "),
                                caught.exception)
                self.assertIn(says, str(caught.exception))
        # A comment that only mentions the word is a comment.
        (leftovers / "20-a.txt").write_text("# when the boot screen changed\n# when: always\n/etc/a  # x\n",
                                            encoding="utf-8")
        maintscripts.payload(folder, self.BINARY, self.tree(folder))

    def test_the_conditions_are_shipped(self) -> None:
        # The real lists, as caramos-settings-common ships them: every path with the condition that the plan gives its
        # list (plan-phase-4b.md, Task 6, the table of words).
        shipped = maintscripts._leftovers(PACKAGE_DIR)
        words: dict[str, str] = {}
        area = word = ""
        for text in shipped.splitlines():
            if text.startswith("# list: "):
                area, word = text.removeprefix("# list: "), ""
            elif text.startswith("# when: "):
                word = text.removeprefix("# when: ")
            else:
                self.assertTrue(area and word, text)
                words[text.split("  #")[0]] = f"{area} {word}"
        found: dict[str, int] = {}
        for value in words.values():
            found[value] = found.get(value, 0) + 1
        self.assertEqual(found, {
            "20-boot always": 144, "20-cinnamon-code always": 2, "30-cinnamon-spices cinnamon": 181,
            "30-defaults always": 2, "30-greeter always": 1, "35-input-method always": 1, "35-input-method unnamed": 2,
            "40-cinnamon-session cinnamon": 11, "40-cinnamon-session no-cinnamon": 3, "40-system always": 2,
            "40-xfce-defaults xfce": 27, "50-menu always": 32, "50-menu unnamed": 2,
            "60-live-session always": 4,
        })
        autostart = "/etc/xdg/xdg-cinnamon/autostart"
        self.assertEqual(sorted(path for path, value in words.items() if value.endswith(" no-cinnamon")), [
            f"{autostart}/mintupdate.desktop", f"{autostart}/org.gnome.Evolution-alarm-notify.desktop",
            f"{autostart}/print-applet.desktop"])
        self.assertEqual(sorted(path for path, value in words.items() if value.endswith(" unnamed")), [
            "/usr/local/bin/caramos-fcitx5-lotus-enable", "/usr/local/libexec/caramos-blueman-applet",
            "/usr/local/libexec/caramos-evolution-alarm-notify", "/usr/local/sbin/caramos-fcitx5-lotus-system-enable"])


class BuiltWithDebhelperTests(unittest.TestCase):
    """A small source package with the real tools/, lib/ and debian/rules, the latter without its empty override of
    dh_installsystemd (test_order_and_apps.BuildStepTests builds with the rules as they are)."""

    PACKAGE = "caramos-settings-xfce"

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg-buildpackage", "dh", "fakeroot")
        tmp = tempfile.TemporaryDirectory(prefix="caramos-maintscripts-build-")
        cls.addClassCleanup(tmp.cleanup)
        source = Path(tmp.name) / "source"
        whole_source(
            source,
            cls.PACKAGE,
            areas={
                "10-base.depends": "xfconf\n",
                "20-a.depends": "xfconf\npatch\n",
                "20-a.patches": "clock /usr/share/x/b.js owner\n",
                "20-a.recommends": "earlyoom\n",
                "20-a.triggers": "interest-noawait /usr/share/icons\n",
                "20-a.lintian-overrides": "some-tag\n",
                "20-a.postinst": 'echo "our postinst"\n',
                "20-a.prerm": 'echo "our prerm"\n',
            },
            patch_files={"clock/6.6/b.js.patch": "--- a\n+++ b\n"},
            payload={
                "usr/lib/systemd/system/caramos-x.service": UNIT,
                "etc/caramos/x.conf": "x\n",
                "usr/libexec/caramos/x": ("#!/bin/sh\n", 0o755),
            },
        )
        (source / "debian/copyright.d").mkdir()
        (source / "debian/copyright.d/20-a").write_text("Files: a/*\nCopyright: A\nLicense: MIT\n", encoding="utf-8")
        # The real rules, but for the empty override of dh_installsystemd (no snippets, 2c Task 1): this test wants
        # debhelper's part in the scripts, to see that ours keep it.
        rules = (PACKAGE_DIR / "debian/rules").read_text(encoding="utf-8")
        assert "\noverride_dh_installsystemd:\n" in rules, "debian/rules lost its empty override of dh_installsystemd"
        (source / "debian/rules").write_text(rules.replace("\noverride_dh_installsystemd:\n", "\n"), encoding="utf-8")
        built = buildpackage(source)
        if built.returncode != 0:
            raise AssertionError(f"dpkg-buildpackage failed:\n{built.stdout}{built.stderr}")
        cls.deb = source.parent / f"{cls.PACKAGE}_1_all.deb"
        cls.unpacked = source.parent / "unpacked"
        subprocess.run(["dpkg-deb", "-R", str(cls.deb), str(cls.unpacked)], check=True)

    def control(self, name: str) -> str:
        return (self.unpacked / "DEBIAN" / name).read_text(encoding="utf-8")

    def field(self, name: str) -> str:
        command = ["dpkg-deb", "-f", str(self.deb), name]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout

    def test_debhelper_part_kept(self) -> None:
        postinst, prerm = self.control("postinst"), self.control("prerm")
        self.assertIn("caramos-x.service", postinst)
        section = postinst.index("# Automatically added by dh_installsystemd")
        self.assertLess(postinst.index('echo "our postinst"'), section)
        self.assertIn("caramos-x.service", prerm)
        self.assertLess(prerm.index("# End automatically added section"), prerm.index('echo "our prerm"'))
        for name in SCRIPTS:
            with self.subTest(script=name):
                text = self.control(name)
                self.assertTrue(text.startswith("#!/bin/sh\n"))
                self.assertEqual(text.count("#!/bin/sh"), 1)
                self.assertEqual(re.findall(r"^set -e$", text, re.M), ["set -e"])
                self.assertNotIn("#DEBHELPER#", text)
                self.assertEqual((self.unpacked / "DEBIAN" / name).stat().st_mode & 0o777, 0o755)

    def test_depends_joined(self) -> None:
        self.assertEqual(sorted(self.field("Depends").strip().split(", ")), ["patch", "xfconf"])
        self.assertEqual(self.field("Recommends").strip(), "earlyoom")

    def test_what_the_tool_writes_is_in_the_package(self) -> None:
        self.assertEqual(
            self.control("triggers"), "interest-noawait /usr/share/x/b.js.real\ninterest-noawait /usr/share/icons\n"
        )
        self.assertIn("\nFiles: a/*\n", (self.unpacked / f"usr/share/doc/{self.PACKAGE}/copyright").read_text())
        self.assertIn("some-tag\n", (self.unpacked / f"usr/share/lintian/overrides/{self.PACKAGE}").read_text())
        manifest = f"usr/share/caramos/patches/{self.PACKAGE}/manifest"
        self.assertTrue((self.unpacked / manifest).is_file())
        # dh_md5sums ran after the tool, dh_installdeb (conffiles) after the payload was copied.
        self.assertIn(f"  {manifest}\n", self.control("md5sums"))
        self.assertEqual(self.control("conffiles"), "/etc/caramos/x.conf\n")
        self.assertIn("caramos_adopt_preinst /etc/caramos/x.conf ", self.control("preinst"))
        self.assertEqual((self.unpacked / "usr/libexec/caramos/x").stat().st_mode & 0o777, 0o755)

    def test_modes(self) -> None:
        # The tool writes after dh_fixperms, so the umask of the builder must not show.
        listed = subprocess.run(["dpkg-deb", "-c", str(self.deb)], capture_output=True, text=True, check=True).stdout
        modes = {line.split()[0] for line in listed.splitlines()}
        self.assertEqual(modes, {"drwxr-xr-x", "-rw-r--r--", "-rwxr-xr-x"})


def script_texts(deb: Path, folder: Path) -> dict[str, str]:
    """The maintainer scripts of a .deb."""
    control = folder / deb.stem
    subprocess.run(["dpkg-deb", "-e", str(deb), str(control)], check=True)
    return {name: (control / name).read_text(encoding="utf-8") for name in SCRIPTS if (control / name).exists()}


class BuiltScriptsTests(TempFolderCase):
    """The scripts of the six real packages, as `make test` built them."""

    def setUp(self) -> None:
        super().setUp()
        self.scripts = {deb.name.split("_")[0]: script_texts(deb, self.tmp) for deb in debs()}

    def test_built_scripts_parse(self) -> None:
        self.assertEqual(len(self.scripts), 6)
        for package, scripts in self.scripts.items():
            self.assertEqual(sorted(scripts), sorted(SCRIPTS), package)
            for name, text in scripts.items():
                with self.subTest(package=package, script=name):
                    result = subprocess.run(["sh", "-n"], input=text, capture_output=True, text=True, check=False)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_built_scripts_are_rooted(self) -> None:
        for package, scripts in self.scripts.items():
            for name, text in scripts.items():
                with self.subTest(package=package, script=name):
                    self.assertEqual(find_unrooted_paths(DEBHELPER_SECTION_RE.sub("", text)), [])
        for path in sorted(LIB.glob("*.sh")):
            with self.subTest(library=path.name):
                self.assertEqual(find_unrooted_paths(path.read_text(encoding="utf-8")), [])

    def test_guard_names_the_edition(self) -> None:
        for package, scripts in self.scripts.items():
            with self.subTest(package=package):
                editions = maintscripts.EDITIONS[package]
                quoted = f"'{editions}'" if " " in editions else editions
                self.assertIn(f"caramos_edition_guard {quoted}\n", scripts["preinst"])


class SeedFragmentTests(SourceCase):
    """debian/caramos-settings-common.d/10-seed.postinst alone in a postinst, whatever other areas the package gets."""

    BINARY = "caramos-settings-common"

    def test_seed_fragment_ignores_triggered(self) -> None:
        # Until phase 2b this postinst failed on every argument it did not know. A trigger of any area of the package
        # now runs it with `triggered`.
        fragment = (PACKAGE_DIR / "debian" / f"{self.BINARY}.d/10-seed.postinst").read_text(encoding="utf-8")
        postinst = self.compose(self.source({"10-seed.postinst": fragment}), editions="Cinnamon Xfce")["postinst"]
        root = FakeRoot(self.tmp / "root")
        self.addCleanup(root.close)
        env = {
            "DPKG_ROOT": str(root.base),
            "DPKG_ADMINDIR": str(root.admindir),
            "DPKG_MAINTSCRIPT_PACKAGE": self.BINARY,
        }
        result = run_script(postinst, "configure", "", **env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("caramos-package-helper is missing: install caramos-ota (>= 1.7.0~) first", result.stderr)

        root.extract(ota_deb())
        ledger = root.base / "var/lib/caramos-ota/migrations.json"
        for args in (
            ("triggered", "/usr/share/icons"),
            ("abort-upgrade", "1.7.0-0caramos1"),
            ("abort-remove",),
            ("abort-deconfigure", "in-favour", "x", "1"),
        ):
            with self.subTest(args=args):
                result = run_script(postinst, *args, **env)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
                self.assertFalse(ledger.exists())
                self.assertFalse((root.base / "etc/caramos-release").exists())
        result = run_script(postinst, "configure", "", **env)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertIn("seed: seeded ", result.stdout)
        self.assertTrue(ledger.is_file())


class LibraryTests(unittest.TestCase):
    def test_no_function_defined_twice(self) -> None:
        # The files are written by different people and end up in one script, where the later definition would win.
        defined = [
            name
            for path in sorted(LIB.glob("*.sh"))
            for name in re.findall(r"^(\w+)\s*\(\)", path.read_text(encoding="utf-8"), re.MULTILINE)
        ]
        self.assertEqual(sorted(defined), sorted(set(defined)))

    def test_every_function_that_is_called_is_there(self) -> None:
        # A function that got another name stays called by the old one where another branch added a call.
        code = "\n".join(re.sub(r"(^|\s)#.*", "", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
                         for path in sorted(LIB.glob("*.sh")))
        known = set(re.findall(r"^(\w+)\s*\(\)", code, re.MULTILINE)) | set(re.findall(r"\b(\w+)=", code))
        self.assertEqual(set(), set(re.findall(r"(?<![\w${])caramos_\w+", code)) - known)


class CommonLibraryTests(TempFolderCase):
    """lib/common.sh, sourced by sh with DPKG_ROOT and DPKG_ADMINDIR of a fake root, as in a maintainer script."""

    def setUp(self) -> None:
        super().setUp()
        self.root = FakeRoot(self.tmp / "root")
        self.addCleanup(self.root.close)

    def sh(self, code: str, *args: str, path: str = "", **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["sh", "-c", f'set -e\n. "{LIB}/common.sh"\n{code}', "test", *args],
            env={
                "PATH": path or os.environ["PATH"],
                "DPKG_ROOT": str(self.root.base),
                "DPKG_ADMINDIR": str(self.root.admindir),
                **env,
            },
            capture_output=True,
            text=True,
            check=False,
        )

    def output(self, code: str, *args: str, **env: str) -> str:
        result = self.sh(code, *args, **env)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return result.stdout

    def test_recorded_md5(self) -> None:
        self.root.install(
            make_deb(self.tmp, "owner-b", {"etc/b.conf": "conffile", "usr/share/b": "file"}),
            make_deb(self.tmp, "owner-c", {"etc/c.conf": "c"}),
        )
        # An owner that is gone, but for its conffile: it no longer says what the file should be.
        self.root.dpkg("--remove", "owner-c")
        self.assertEqual(self.root.status("owner-c"), "rc")
        for owner, path, expected in (
            ("owner-b", "/etc/b.conf", md5("conffile")),
            ("owner-b", "/usr/share/b", md5("file")),
            ("owner-a|owner-b", "/usr/share/b", md5("file")),
            ("owner-a|owner-b", "/etc/b.conf", md5("conffile")),
            ("owner-b", "/usr/share/unknown", ""),
            ("owner-a", "/usr/share/b", ""),
            ("owner-c", "/etc/c.conf", ""),
        ):
            with self.subTest(owner=owner, path=path):
                line = f"{expected}\n" if expected else ""
                self.assertEqual(self.output('caramos_recorded_md5 "$1" "$2"', owner, path), line)
                # Also in the way callers use it, under set -e.
                in_a_variable = self.output('x=$(caramos_recorded_md5 "$1" "$2"); echo "$x"', owner, path)
                self.assertEqual(in_a_variable, f"{expected}\n")

    def test_recorded_md5_of_a_conffile_not_configured_yet(self) -> None:
        # dpkg writes `newconffile` in place of the md5 until the package is configured: that is no record.
        self.root.dpkg("--unpack", str(make_deb(self.tmp, "owner-b", {"etc/b.conf": "conffile"})))
        self.assertEqual(self.output("caramos_recorded_md5 owner-b /etc/b.conf"), "")

    def test_real_follows_symlink_inside_root(self) -> None:
        base = self.root.base
        self.root.write("/etc/caramos/identity/info", "inside")
        (base / "etc/linuxmint").mkdir()
        link = base / "etc/linuxmint/info"
        info = "caramos/identity/info"
        for target in (f"/etc/{info}", f"../{info}", f"../../../../etc/{info}"):
            with self.subTest(target=target):
                link.unlink(missing_ok=True)
                link.symlink_to(target)
                path = self.output("caramos_real /etc/linuxmint/info").rstrip("\n")
                self.assertEqual(path, f"{base}/etc/caramos/identity/info")
                self.assertEqual(Path(path).read_text(encoding="utf-8"), "inside")
        link.unlink()
        link.symlink_to("info")  # a loop ends as well
        self.output("caramos_real /etc/linuxmint/info")
        self.assertEqual(self.output("caramos_real /etc/not-there"), f"{base}/etc/not-there\n")
        self.assertEqual(self.output("caramos_real /etc/not-there", DPKG_ROOT=""), "/etc/not-there\n")

    def test_copy(self) -> None:
        self.root.write("/a", "new", mode=0o755)
        self.root.write("/b", "old", mode=0o600)
        self.output('caramos_copy "$DPKG_ROOT/a" "$DPKG_ROOT/b"')
        self.assertEqual(self.root.read("/b"), "new")
        self.assertEqual((self.root.base / "b").stat().st_mode & 0o777, 0o755)
        # A link is copied as a link, also when it points to nothing.
        (self.root.base / "link").symlink_to("/nowhere/x")
        self.output('caramos_copy "$DPKG_ROOT/link" "$DPKG_ROOT/b"')
        self.assertEqual(os.readlink(self.root.base / "b"), "/nowhere/x")
        self.assertEqual(self.root.leftovers(), ["a", "b", "link"])

    def test_copy_never_writes_through_a_link(self) -> None:
        self.root.write("/a", "new")
        self.root.write("/other", "untouched")
        (self.root.base / "x.caramos-new").symlink_to("other")
        self.output('caramos_copy "$DPKG_ROOT/a" "$DPKG_ROOT/x"')
        self.assertEqual(self.root.read("/other"), "untouched")
        self.assertEqual(self.root.read("/x"), "new")
        self.assertFalse((self.root.base / "x").is_symlink())
        self.assertFalse(os.path.lexists(self.root.base / "x.caramos-new"))

    def test_synced_before_the_name(self) -> None:
        # ext4 can bring back a file that got its name before it was on disk as an empty one.
        log = self.tmp / "log"
        for name in ("sync", "mv"):
            text = f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexec {shutil.which(name)} "$@"\n'
            self.write(f"bin/{name}", text).chmod(0o755)
        self.root.write("/usr/a", "new")
        base = self.root.base
        self.output('caramos_copy "$DPKG_ROOT/usr/a" "$DPKG_ROOT/usr/b"', path=f"{self.tmp}/bin:{os.environ['PATH']}")
        self.assertEqual(
            log.read_text(encoding="utf-8").splitlines(),
            [
                f"sync -- {base}/usr/b.caramos-new",
                f"mv -f -T -- {base}/usr/b.caramos-new {base}/usr/b",
                f"sync -- {base}/usr",
            ],
        )
        # Every file the library writes gets its name through caramos_settle. `.caramos-adopt` is no written file: the
        # old one itself, moved aside.
        for path in sorted(LIB.glob("*.sh")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                self.assertNotRegex(line, r"^[^#]*\bmv\b.*\.caramos-(?!adopt)", f"{path.name}:{number}")

    def failing(self, name: str) -> str:
        """A PATH in which the tool `name` fails with exit status 7."""
        folder = self.tmp / f"failing-{name}"
        folder.mkdir(exist_ok=True)
        (folder / name).write_text("#!/bin/sh\nexit 7\n", encoding="utf-8")
        (folder / name).chmod(0o755)
        return f"{folder}:{os.environ['PATH']}"

    def assert_fails_in_every_context(self, call: str, tool: str) -> None:
        """Called plainly the script stops there; in a condition, where sh switches `set -e` off for the whole call, the
        function still reports the status of the step that failed."""
        path = self.failing(tool)
        plain = self.sh(f"{call}\necho went-on", path=path)
        self.assertEqual((plain.returncode, plain.stdout), (7, ""), "plainly")
        for name, code, expected in (
            ("||", f'x=0; {call} || x=$?; echo "$x"', "7\n"),
            ("if", f"if {call}; then echo reported-success; else echo failed; fi", "failed\n"),
            ("!", f"if ! {call}; then echo failed; fi", "failed\n"),
            ("&&", f"{call} && echo reported-success; echo end", "end\n"),
        ):
            result = self.sh(code, path=path)
            self.assertEqual((result.returncode, result.stdout), (0, expected), name)

    def test_a_failed_step_is_never_reported_as_success(self) -> None:
        self.root.write("/usr/a", "new")
        base = self.root.base
        for function, call in (
            ("caramos_settle", 'caramos_settle "$DPKG_ROOT/usr/b.caramos-new" "$DPKG_ROOT/usr/b"'),
            ("caramos_copy", 'caramos_copy "$DPKG_ROOT/usr/a" "$DPKG_ROOT/usr/b"'),
        ):
            for tool in ("rm", "cp", "sync", "mv") if function == "caramos_copy" else ("sync", "mv"):
                with self.subTest(function=function, tool=tool):
                    self.root.write("/usr/b.caramos-new", "new")
                    self.root.write("/usr/b", "old")
                    self.assert_fails_in_every_context(call, tool)
                    # What was not synced gets no name, and a failed rename leaves the old file.
                    self.assertEqual(self.root.read("/usr/b"), "old")
        # The last step: the file has its name, but the folder may not be on the disk.
        tool = self.tmp / "folder-sync/sync"
        tool.parent.mkdir()
        text = f'#!/bin/sh\nif [ -d "$2" ]; then exit 7; fi\nexec {shutil.which("sync")} "$@"\n'
        tool.write_text(text, encoding="utf-8")
        tool.chmod(0o755)
        for function in ("caramos_settle", "caramos_copy"):
            with self.subTest(function=function, tool="sync of the folder"):
                self.root.write("/usr/b.caramos-new", "new")
                source = f"{base}/usr/b.caramos-new" if function == "caramos_settle" else f"{base}/usr/a"
                result = self.sh(
                    f'x=0; {function} "{source}" "{base}/usr/b" || x=$?; echo "$x"',
                    path=f"{tool.parent}:{os.environ['PATH']}",
                )
                self.assertEqual(result.stdout, "7\n")

    def test_failed_readers_are_no_answer(self) -> None:
        # Half an answer is worse than none: caramos_real without realpath printed $DPKG_ROOT, the whole system.
        self.root.write("/etc/target", "x")
        (self.root.base / "etc/link").symlink_to("target")
        for call, tool in (
            ("caramos_real /etc/link", "readlink"),
            ("caramos_real /etc/link", "dirname"),
            ("caramos_real /etc/link", "realpath"),
            ('caramos_md5 "$DPKG_ROOT/etc/target"', "md5sum"),
            ('caramos_sha256 "$DPKG_ROOT/etc/target"', "sha256sum"),
            ("caramos_recorded_md5 owner /etc/target", "awk"),
        ):
            with self.subTest(call=call, tool=tool):
                self.assert_fails_in_every_context(call, tool)
        for name in ("caramos_md5", "caramos_sha256"):
            result = self.sh(f'x=$({name} "$DPKG_ROOT/etc/not-there") || echo "failed [$x]"')
            self.assertEqual(result.stdout, "failed []\n")

    def test_log(self) -> None:
        log = self.tmp / "log"
        self.write("bin/logger", f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{log}"\nexit 1\n').chmod(0o755)
        path = f"{self.tmp}/bin:{os.environ['PATH']}"
        message = r"patch: applied clock (6.6) \n 100%"
        # In a fake root or an image build the journal is the host's.
        self.assertEqual(self.output('caramos_log "$1"', message, path=path), f"{message}\n")
        self.assertFalse(log.exists())
        # On a machine, and never a reason to fail.
        self.assertEqual(self.output('caramos_log "$1"', message, path=path, DPKG_ROOT=""), f"{message}\n")
        self.assertEqual(log.read_text(encoding="utf-8"), f"-t caramos-packages -- {message}\n")

    def test_checksums_of_a_file(self) -> None:
        self.root.write("/a", "x")
        self.assertEqual(self.output('caramos_md5 "$DPKG_ROOT/a"'), f"{md5('x')}\n")
        self.assertEqual(self.output('caramos_sha256 "$DPKG_ROOT/a"'), f"{sha256('x')}\n")


class ComposedDebTests(TempFolderCase):
    """fakepkg.composed_deb: a fake package with the real tool and the real lib/, installed and purged by dpkg."""

    def test_installs_and_purges(self) -> None:
        root = FakeRoot(self.tmp / "root", traced=True)
        self.addCleanup(root.close)
        root.mint()
        folder = self.tmp / "debs"
        folder.mkdir()
        deb = composed_deb(
            folder,
            "p",
            {"etc/a.conf": "a", "usr/libexec/p": ("#!/bin/sh\n", 0o755)},
            version="2",
            checksums={"/etc/a.conf": [SHA_X]},
            areas={
                "20-a.patches": "clock /usr/share/x/b.js owner\n",
                "20-a.postinst": 'caramos_log "configured $1 [$2]"\n',
                "20-a.depends": "xfconf\n",
            },
            patch_files={"clock/6.6/b.js.patch": "x\n"},
        )
        self.assertEqual(deb.name, "p_2.deb")
        depends = subprocess.run(["dpkg-deb", "-f", str(deb), "Depends"], capture_output=True, text=True, check=True)
        self.assertEqual(depends.stdout, "xfconf, patch\n")
        known = " ".join(sorted((SHA_X, sha256("a"))))
        self.assertIn(f"caramos_adopt_preinst /etc/a.conf {known}\n", script_texts(deb, self.tmp)["preinst"])
        result = root.install(deb)
        self.assertIn("configured configure []\n", result.stdout)
        self.assertEqual(root.status("p"), "ii")
        self.assertTrue((root.base / "usr/share/caramos/patches/p/clock/6.6/b.js.patch").is_file())
        root.purge("p")
        self.assertEqual(root.leftovers(), ["etc", "etc/linuxmint", "etc/linuxmint/info"])


if __name__ == "__main__":
    unittest.main()
