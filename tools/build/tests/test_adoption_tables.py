"""adoption_tables: the known checksums (S3), the old defaults (S4), the forms and the inputs they were written from
(docs/caramos-1.7-packages/plan-phase-2b.md, Task 8, TC-MS-16).

The first tests build tables from small replays written here. The tests on the committed files check them against values
that do not come from the generator: the hooks and the overlay of the 1.5.4 tag, the migrations' own values, and the
checksums that the plans of 2c and 2d took from the ISOs by hand. None of them needs Docker; --check itself runs in the
workflow adoption-tables.yml.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from adoption import adoption_tables, iso_seed, releases, seed_pack

from .support import require_tools

REPO = adoption_tables.REPO
TABLE = REPO / adoption_tables.CHECKSUMS
DEFAULTS = REPO / adoption_tables.OLD_DEFAULTS
FORMS = REPO / adoption_tables.FORMS
ROW = re.compile(r"^(/[^\t]+)\t([0-9a-f]{64})\t((?:iso:[^,\t]+-(?:cinnamon|xfce)|ota:[0-9.]+\+?)"
                 r"(?:,(?:iso:[^,\t]+-(?:cinnamon|xfce)|ota:[0-9.]+\+?))*)$")


def sha256(content: str | bytes) -> str:
    return hashlib.sha256(content.encode() if isinstance(content, str) else content).hexdigest()


def md5(content: str | bytes) -> str:
    return hashlib.md5(content.encode() if isinstance(content, str) else content, usedforsecurity=False).hexdigest()


def table_rows(text: str | None = None) -> dict[str, set[str]]:
    """Path -> checksums of a known-checksums.tsv, the committed one by default."""
    rows: dict[str, set[str]] = {}
    for line in (TABLE.read_text(encoding="utf-8") if text is None else text).splitlines():
        if line and not line.startswith("#"):
            path, checksum, _ = line.split("\t")
            rows.setdefault(path, set()).add(checksum)
    return rows


def git(*arguments: str) -> bytes:
    return subprocess.run(["git", "-C", str(REPO), *arguments], capture_output=True, check=True).stdout


def seed(release: str, edition: str, files: dict[str, tuple[bytes, str | None, bytes | None]] | None = None,
         links: dict[str, str] | None = None) -> seed_pack.Seed:
    """A seed: path -> (content, owner, the owner's content that dpkg records)."""
    entries = {path: {"sha256": sha256(content), "mode": "0644", "owner": owner,
                      "recorded_md5": md5(original) if original is not None else None, "text": True}
               for path, (content, owner, original) in (files or {}).items()}
    return seed_pack.Seed(release, edition, 1, "local", 0, entries, links or {}, [], {})


def state(release: str = "", *, system: dict[str, str] | None = None, changed: dict[str, Any] | None = None,
          account: dict[str, Any] | None = None, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    empty = {part: {} for part in adoption_tables.PARTS}
    return {"release": release, "commit": None, "migrations": {}, "lines": {}, "changed": changed or {},
            "unlisted": [], "system": system or {},
            "settings": {"account": {**empty, **(account or {})}, "system": {**empty, **(settings or {})}}}


class TablesTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="adoption-tables-test-"))
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        self.mint = {"mint22.3-cinnamon": seed("mint22.3", "cinnamon"), "mint22.3-xfce": seed("mint22.3", "xfce")}

    def result(self, key: str, *states: dict[str, Any], texts: dict[str, dict[str, str]] | None = None) -> Path:
        file = self.work / f"{key}-{len(list(self.work.glob(f'{key}-*')))}.json"
        file.write_text(json.dumps({"schema": 1, "seed": key, "states": list(states), "texts": texts or {}}))
        return file

    def looks(self) -> list[Path]:
        """Mint's two images, only looked at, with nothing of their own."""
        return [self.result(key, state()) for key in self.mint]

    def tables(self, observations: list[Path], seeds: dict[str, seed_pack.Seed],
               **options: Any) -> tuple[dict[str, set[str]], dict[str, Any]]:
        text, defaults = adoption_tables.build_tables(observations, {**self.mint, **seeds}, branch="1.5.4.12+",
                                                      **options)
        return table_rows(text), defaults


class BuildTests(TablesTestCase):
    def test_symlink_row(self) -> None:
        caramos = {"1.5.4-xfce": seed("1.5.4", "xfce")}
        link = "/etc/xdg/caramos-xfce/xfce4/panel/default.xml"
        target = "../xfconf/xfce-perchannel-xml/xfce4-panel.xml"
        rows, _ = self.tables([*self.looks(), self.result("1.5.4-xfce", state(system={link: sha256(target)}))], caramos)
        self.assertEqual(rows, {link: {sha256(target)}})
        if link in table_rows():
            self.assertEqual(table_rows()[link], {sha256(target)})

    def test_format(self) -> None:
        text = TABLE.read_text(encoding="utf-8")
        lines = text.splitlines()
        header = [line for line in lines if line.startswith("#")]
        self.assertEqual(lines[:len(header)], header, "the header comes first")
        self.assertTrue(text.startswith(adoption_tables.CHECKSUMS_HEADER))
        rows = lines[len(header):]
        self.assertGreater(len(rows), 300)
        for line in rows:
            self.assertRegex(line, ROW)
        keys = [(line.split("\t")[0].encode(), line.split("\t")[1]) for line in rows]
        self.assertEqual(keys, sorted(set(keys)), "sorted by path, then checksum, each once")

    def test_sources_name_the_image_and_the_release(self) -> None:
        caramos = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon")}
        observations = [*self.looks(), self.result(
            "1.5.4-cinnamon", state(system={"/etc/a": sha256("iso")}),
            state("1.5.4.1", system={"/etc/a": sha256("iso")}),
            state("branch", system={"/etc/a": sha256("new")}, changed={"/etc/a": {"as": "takeover", "by": {
                "m1": sha256("between"), "m2": sha256("new")}}}))]
        text, _ = adoption_tables.build_tables(observations, {**self.mint, **caramos}, branch="1.5.4.12+")
        self.assertEqual(text.splitlines()[len(adoption_tables.CHECKSUMS_HEADER.splitlines()):], sorted([
            f"/etc/a\t{sha256('iso')}\tiso:1.5.4-cinnamon,ota:1.5.4.1",
            f"/etc/a\t{sha256('new')}\tota:1.5.4.12+",
            f"/etc/a\t{sha256('between')}\tota:1.5.4.12+"], key=lambda line: line.split("\t")[1]))

    def test_dpkg_original_left_out(self) -> None:
        path = "/usr/share/good/patched.js"
        caramos = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon", {path: (b"original\n", "good", b"original\n")})}
        observations = [*self.looks(), self.result(
            "1.5.4-cinnamon", state(system={path: sha256("original\n")}),
            state("1.5.4.1", system={path: sha256("patched\n")}),
            texts={path: {sha256("patched\n"): "patched\n"}})]
        rows, _ = self.tables(observations, caramos, blobs={sha256("original\n"): b"original\n"})
        self.assertEqual(rows, {path: {sha256("patched\n")}})

    def test_dpkg_original_without_a_copy(self) -> None:
        # A picture of Mint's that the pack keeps no copy of counts as Mint's when Mint's image has it under the same
        # record. Anything else the generator cannot decide, and says so.
        path = "/usr/share/linuxmint/logo.png"
        owned = {path: (b"\x89PNG", "mint-common", b"\x89PNG")}
        self.mint["mint22.3-cinnamon"] = seed("mint22.3", "cinnamon", owned)
        caramos = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon", owned)}
        observations = [*self.looks(), self.result("1.5.4-cinnamon", state(system={path: sha256(b"\x89PNG")}))]
        self.assertEqual(self.tables(observations, caramos)[0], {})
        self.mint["mint22.3-cinnamon"] = seed("mint22.3", "cinnamon")
        with self.assertRaisesRegex(adoption_tables.TableError, re.escape(path)):
            self.tables(observations, caramos)

    def test_what_a_migration_took_away_or_made_from_a_stand_in_is_no_content(self) -> None:
        caramos = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon")}
        observations = [*self.looks(), self.result("1.5.4-cinnamon", state(), state("1.5.4.1", changed={
            "/etc/a": {"as": "takeover", "by": {"m1": None}}, "/etc/b": {"as": "takeover", "by": {"m1": "stand-in"}},
            "/etc/c": {"as": "ignored", "by": {"m1": sha256("c")}}}))]
        self.assertEqual(self.tables(observations, caramos)[0], {})

    def test_mint_default_left_out(self) -> None:
        mint = self.result("mint22.3-cinnamon", state(settings={
            "dconf": {"/a/font": ["'Ubuntu Medium 10'"], "/a/title": ["'Ubuntu Medium 10'"]},
            "spices": {"app@x": {"k": ["1"], "m": ["true"], "n": ["7"]}}}))
        caramos = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon")}
        observations = [mint, self.result("mint22.3-xfce", state()), self.result(
            "1.5.4-cinnamon",
            state(settings={"dconf": {"/a/font": ["'Ubuntu Medium 10'"], "/a/title": ["'Ubuntu Medium 10'"],
                                      "/a/height": ["['1:48']"]}},
                  account={"spices": {"app@x": {"k": ["1"], "m": ["false"]}}}),
            # A migration writes Mint's font into the account, and the applet's value back to Mint's default.
            state("1.5.4.1", settings={"dconf": {"/a/title": ["'Ubuntu Medium 10'"]}},
                  account={"dconf": {"/a/font": ["'Ubuntu Medium 10'"]}, "spices": {"app@x": {"k": ["1"], "m": [
                      "true"], "n": ["7"]}}}))]
        _, defaults = self.tables(observations, caramos)
        self.assertEqual(defaults["dconf"], {"/a/font": ["'Ubuntu Medium 10'"], "/a/height": ["['1:48']"]})
        self.assertEqual(defaults["spices"], {"app@x": {"m": ["false", "true"]}})

    def test_xfce_shortcuts_count_like_applets(self) -> None:
        # Xfce copies its default shortcuts into an account at the first login: Mint's own are no default of CaramOS's.
        mint = self.result("mint22.3-xfce", state(account={"xfconf": {"xfce4-keyboard-shortcuts": {
            "/commands/custom/<Super>l": [["string", "xflock4"]]}}}))
        caramos = {"1.5.4-xfce": seed("1.5.4", "xfce")}
        observations = [mint, self.result("mint22.3-cinnamon", state()), self.result("1.5.4-xfce", state(account={
            "xfconf": {"xfce4-keyboard-shortcuts": {"/commands/custom/<Super>l": [["string", "xflock4"]],
                                                    "/commands/custom/Print": [["string", "caramos-print-screen"]]},
                       "xsettings": {"/Net/ThemeName": [["string", "Mint-Y"]]}}}))]
        _, defaults = self.tables(observations, caramos)
        self.assertEqual(defaults["xfconf"], {
            "xfce4-keyboard-shortcuts": {"/commands/custom/Print": [["string", "caramos-print-screen"]]},
            "xsettings": {"/Net/ThemeName": [["string", "Mint-Y"]]}})

    def test_a_mint_seed_is_needed(self) -> None:
        caramos = {"1.5.4-xfce": seed("1.5.4", "xfce")}
        with self.assertRaisesRegex(adoption_tables.TableError, "Mint seed of the xfce edition"):
            adoption_tables.build_tables([self.result("1.5.4-xfce", state())], caramos)

    def test_form_diff_reverses(self) -> None:
        require_tools("diff", "patch")
        path = "/usr/share/good/patched.js"
        original, forms = b"one\ntwo\nthree\n", {"patched": b"one\nTWO\nthree\n", "cut": b"one\ntwo"}
        caramos = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon", {path: (original, "good", original),
                                                                "/etc/other": (b"x\n", "nobody", b"y\n")})}
        self.mint["mint22.3-cinnamon"] = seed("mint22.3", "cinnamon", {path: (original, "good", original)})
        licences = self.work / "licences.tsv"
        licences.write_text("good\tGPL-2+\n")
        observations = [*self.looks(), self.result(
            "1.5.4-cinnamon", state(system={path: sha256(forms["patched"]), "/etc/other": sha256("x\n")}),
            state("1.5.4.1", system={path: sha256(forms["cut"])}),
            texts={path: {sha256(text): text.decode() for text in forms.values()}, "/etc/other": {sha256("x\n"): "x\n"}})]
        with mock.patch.object(seed_pack, "LICENCES", licences):
            files = adoption_tables.build_forms(observations, {**self.mint, **caramos}, branch="1.5.4.12+",
                                                blobs={sha256(original): original})
        for name, text in forms.items():
            patch = adoption_tables.form_name(path, sha256(text))
            self.assertEqual(patch, f"usr__share__good__patched.js/{sha256(text)[:8]}.patch")
            (self.work / "form").write_bytes(text)
            (self.work / "diff").write_text(files[patch])
            subprocess.run(["patch", "--silent", "--reverse", "--output", str(self.work / "back"),
                            str(self.work / "form"), str(self.work / "diff")], check=True)
            self.assertEqual(md5((self.work / "back").read_bytes()), md5(original), name)
        index = [line.split("\t") for line in files["index.tsv"].splitlines() if not line.startswith("#")]
        self.assertEqual(index, [
            ["/etc/other", "nobody", sha256("x\n"), "iso:1.5.4-cinnamon", "no original here"],
            *sorted([[path, "good", sha256(forms["patched"]), "iso:1.5.4-cinnamon",
                      adoption_tables.form_name(path, sha256(forms["patched"]))],
                     [path, "good", sha256(forms["cut"]), "ota:1.5.4.1",
                      adoption_tables.form_name(path, sha256(forms["cut"]))]], key=lambda row: row[2])])
        self.assertIn("| good | GPL-2+ | `/usr/share/good/patched.js` |", files["README.md"])
        self.assertNotIn("/etc/other", files["README.md"])

    def test_no_stand_in_in_a_table(self) -> None:
        picture = b"\x89PNG"
        caramos = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon", {"/etc/logo.png": (picture, None, None)})}
        stand_in = sha256(f"{seed_pack.STAND_IN}{sha256(picture)}\n")
        for path, content in (("/etc/logo.png", stand_in), ("/etc/copy.png", stand_in)):
            with self.subTest(path=path), self.assertRaisesRegex(adoption_tables.TableError, re.escape(path)):
                self.tables([*self.looks(), self.result("1.5.4-cinnamon", state(system={path: content}))], caramos)
        with self.assertRaisesRegex(adoption_tables.TableError, "~/.face"):
            self.tables([*self.looks(), self.result("1.5.4-cinnamon", state(account={"files": {".face": [stand_in]}}))],
                        caramos)
        # A picture that no seed and no release has is nobody's.
        with self.assertRaisesRegex(adoption_tables.TableError, "/etc/new.png"):
            self.tables([*self.looks(), self.result("1.5.4-cinnamon", state(system={"/etc/new.png": sha256("x")}))],
                        caramos)
        rows, _ = self.tables([*self.looks(), self.result("1.5.4-cinnamon", state(system={
            "/etc/logo.png": sha256(picture), "/etc/new.png": sha256("x")}))], caramos, trees={sha256("x"): b"x"})
        self.assertEqual(rows, {"/etc/logo.png": {sha256(picture)}, "/etc/new.png": {sha256("x")}})

    def test_committed_pictures_are_real(self) -> None:
        require_tools("git")
        pack = seed_pack.load(iso_seed.PACK)
        indexed = {entry["sha256"] for each in pack.values() for entry in each.files.values()}
        indexed |= {sha256(os.fsencode(target)) for each in pack.values() for target in each.links.values()}
        stand_ins = {sha256(f"{seed_pack.STAND_IN}{entry['sha256']}\n") for each in pack.values()
                     for entry in each.files.values()}
        pictures = {(path, checksum) for path, checksums in table_rows().items() for checksum in checksums
                    if path.lower().endswith((".png", ".jpg"))}
        self.assertTrue(pictures)
        missing = {checksum for _, checksum in pictures if checksum not in indexed}
        if missing:
            missing -= release_pictures()
        for path, checksum in sorted(pictures):
            self.assertNotEqual(checksum, seed_pack.EMPTY, path)
            self.assertNotIn(checksum, stand_ins, path)
            self.assertNotIn(checksum, missing, f"{path}: in no seed's index and in no release")


def release_pictures() -> set[str]:
    """sha256 of every picture of packages/caramos-ota in the released commits and in the checkout."""
    blobs = set()
    for release in releases.read():
        for line in git("ls-tree", "-r", release.commit, "--", "packages/caramos-ota").decode().splitlines():
            mode, kind, blob, path = line.split(None, 3)
            if kind == "blob" and path.lower().endswith((".png", ".jpg")):
                blobs.add(blob)
    found = {sha256(git("cat-file", "blob", blob)) for blob in sorted(blobs)}
    return found | {sha256(path.read_bytes()) for path in (REPO / "packages/caramos-ota").rglob("*")
                    if path.is_file() and path.name.lower().endswith((".png", ".jpg"))}


class CommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="adoption-tables-test-"))
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)

    def run_main(self, *arguments: str) -> tuple[int, str]:
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(io.StringIO()):
            status = adoption_tables.main(list(arguments))
        return status, printed.getvalue()

    def test_check_reports_a_missing_checksum(self) -> None:
        copy = self.work / "repo"
        for name in adoption_tables.committed(REPO):
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / name, copy / name)
        generated = adoption_tables.committed(REPO)
        with mock.patch.object(adoption_tables, "REPO", copy), \
                mock.patch.object(adoption_tables, "generate", return_value=generated):
            self.assertEqual(self.run_main("--check"), (0, ""))
            lines = (copy / adoption_tables.CHECKSUMS).read_text().splitlines(keepends=True)
            removed = lines[len(adoption_tables.CHECKSUMS_HEADER.splitlines()) + 7]
            (copy / adoption_tables.CHECKSUMS).write_text("".join(line for line in lines if line != removed))
            status, printed = self.run_main("--check")
        self.assertEqual(status, 1)
        self.assertIn(f"+{removed.rstrip()}", printed.splitlines())
        self.assertIn(removed.split("\t")[0], printed)

    def test_check_names_a_form_that_is_missing_or_left_over(self) -> None:
        generated = {str(adoption_tables.FORMS / "a/1.patch"): "x\n"}
        self.assertEqual(adoption_tables.differences(generated, {}), [
            f"missing: {adoption_tables.FORMS}/a/1.patch", f"--- committed/{adoption_tables.FORMS}/a/1.patch",
            f"+++ generated/{adoption_tables.FORMS}/a/1.patch", "@@ -0,0 +1 @@", "+x"])
        self.assertEqual(adoption_tables.differences({}, generated)[0], f"left over: {adoption_tables.FORMS}/a/1.patch")

    def test_a_replay_that_finds_something_writes_nothing(self) -> None:
        with mock.patch.object(adoption_tables, "generate", return_value=["unlisted: /etc/x"]), \
                mock.patch.object(adoption_tables, "write") as write:
            self.assertEqual(self.run_main("--write")[0], 1)
        write.assert_not_called()

    def test_changed_migration_makes_inputs_stale(self) -> None:
        repo = self.work / "repo"
        migrations = repo / adoption_tables.MIGRATIONS
        for name in ("20260101000000_one", "20260102000000_two"):
            (migrations / name / "__pycache__").mkdir(parents=True)
            (migrations / name / "migration.py").write_text(f"# {name}\n")
        known = [releases.Release("1.5.4", "a" * 40)]
        with mock.patch.object(releases, "from_git", return_value=known):
            (repo / adoption_tables.INPUTS).parent.mkdir(parents=True)
            (repo / adoption_tables.INPUTS).write_text(adoption_tables.inputs_text(
                adoption_tables.inputs(repo, iso_seed.PACK, known)))
            self.assertEqual(adoption_tables.check_inputs(repo), [])
            (migrations / "20260101000000_one/__pycache__/migration.cpython-312.pyc").write_bytes(b"\0")
            self.assertEqual(adoption_tables.check_inputs(repo), [])
            (migrations / "20260102000000_two/migration.py").write_text("# changed\n")
            (migrations / "20260103000000_three").mkdir()
            (migrations / "20260103000000_three/migration.py").write_text("")
            self.assertEqual(adoption_tables.check_inputs(repo), [
                "new migration: 20260103000000_three", "changed migration: 20260102000000_two"])
            with mock.patch.object(adoption_tables, "REPO", repo):
                status, printed = self.run_main("--check-inputs")
        self.assertEqual(status, 1)
        self.assertIn("changed migration: 20260102000000_two: run tools/build/adoption/adoption_tables.py --write",
                      printed)

    def test_a_new_release_makes_inputs_stale(self) -> None:
        written = {"seeds_sha256": "x", "migrations": {}, "releases": [{"version": "1.5.4", "commit": "a"}]}
        now = {**written, "releases": [{"version": "1.5.4", "commit": "b"}, {"version": "1.6.0", "commit": "c"}]}
        self.assertEqual(adoption_tables.stale_inputs(written, now),
                         ["new release: 1.6.0", "changed release: 1.5.4"])
        self.assertEqual(adoption_tables.stale_inputs({**written, "seeds_sha256": "y"}, written),
                         [f"the pack of seeds changed: {iso_seed.PACK.name}"])

    def test_adoption_inputs_current(self) -> None:
        require_tools("git")
        self.assertEqual(adoption_tables.check_inputs(REPO), [], "run tools/build/adoption/adoption_tables.py --write")

    def test_inputs_have_their_fields(self) -> None:
        written = json.loads((REPO / adoption_tables.INPUTS).read_text())
        self.assertEqual(list(written), ["schema", "seeds_sha256", "seeds", "releases", "migrations"])
        self.assertEqual(written["releases"], [each._asdict() for each in releases.read()])
        self.assertEqual({f"{each['release']}-{each['edition']}" for each in written["seeds"]},
                         set(seed_pack.load(iso_seed.PACK)))
        self.assertTrue(all(set(each) == {"release", "edition", "iso_bytes", "source"} for each in written["seeds"]))


class LeftoverTests(unittest.TestCase):
    EDITIONS = {"caramos-settings-common": "Cinnamon Xfce", "caramos-settings-cinnamon": "Cinnamon",
                "caramos-settings-xfce": "Xfce"}

    def mistakes(self, *paths: str, **changes: Any) -> list[str]:
        options = {"declared": {"/etc/declared"}, "installed": {"/usr/bin/caramos-ota"},
                   "shipped": {"caramos-settings-common": {"/etc/common"}, "caramos-settings-cinnamon": {"/etc/cin"}},
                   "editions": self.EDITIONS, **changes}
        table = {"/etc/common", "/etc/cin", "/etc/declared", "/usr/bin/caramos-ota", "/etc/default/grub", "/etc/ok"}
        return adoption_tables.leftover_mistakes(paths, table, **options)

    def test_leftover_that_is_shipped_fails(self) -> None:
        self.assertEqual(self.mistakes("/etc/common"),
                         ["/etc/common: caramos-settings-common ships it, and both editions install that"])
        self.assertEqual(self.mistakes("/etc/cin", "/etc/ok", "/etc/folder/"), [])

    def test_what_a_leftover_may_not_be(self) -> None:
        self.assertEqual(self.mistakes("/etc/default/grub", "/etc/declared", "/usr/bin/caramos-ota", "/etc/no-row"), [
            "/etc/default/grub: the boot settings of the machine, which must stay", "/etc/declared: named in debian/*.d/",
            "/usr/bin/caramos-ota: caramos-ota ships it",
            f"/etc/no-row: no row in {adoption_tables.CHECKSUMS.name}; the generator misses this content"])

    def test_paths_named_in_declarations_and_fragments(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            area = Path(folder, "debian/caramos-settings-common.d")
            area.mkdir(parents=True)
            (area / "20-x.hide").write_text("# /etc/commented\n/usr/share/a/b.desktop  mint-common\n")
            (area / "20-x.postinst").write_text('rm -f "$DPKG_ROOT/etc/c.conf"\n[ -e "${DPKG_ROOT}/etc/d/" ]\n')
            self.assertEqual(adoption_tables.declared_paths(Path(folder)),
                             {"/usr/share/a/b.desktop", "/etc/c.conf", "/etc/d"})

    def test_leftovers_are_safe(self) -> None:
        # Without a list nothing is checked; the first list that comes (2d's Task 12) is.
        self.assertEqual(adoption_tables.committed_leftover_mistakes(), [])


class MS16Tests(unittest.TestCase):
    """TC-MS-16 on the committed files, with values that do not come from the generator."""

    def test_ms16_lotus_source(self) -> None:
        hook = (REPO / "config/hooks/live/0150-fcitx5-lotus.hook.chroot").read_text()
        line = re.search(r"^printf '([^']+)' \"\$CODENAME\" \"\$CODENAME\" > /etc/apt/sources.list.d/fcitx5-lotus.list$",
                         hook, re.MULTILINE)
        codename = re.search(r"^\s+CODENAME=(\w+)$", hook, re.MULTILINE)
        self.assertTrue(line and codename)
        content = line[1].replace("\\n", "\n") % (codename[1], codename[1])
        self.assertIn("arch=amd64", content)
        self.assertIn(sha256(content), table_rows()["/etc/apt/sources.list.d/fcitx5-lotus.list"])

    def test_ms16_overlay_files(self) -> None:
        require_tools("git")
        only_overlay = {path for path, comment in (
            (line.split("#", 1)[0].strip(), line.split("#", 1)[1].strip()) for line in
            (REPO / "docs/caramos-1.7-packages/research/takeover-paths.txt").read_text().splitlines()
            if line.startswith("/etc") and "#" in line) if comment == "overlay"}
        checked, rows = 0, table_rows()
        for overlay in ("config/includes.chroot", "config/includes.chroot.xfce"):
            for entry in git("ls-tree", "-r", "-z", f"v1.5.4:{overlay}").decode().split("\0"):
                if not entry:
                    continue
                mode, _, blob, name = entry.split(None, 3)
                if f"/{name}" not in only_overlay:
                    continue
                content = git("cat-file", "blob", blob)  # a link's blob is its target text, as S3 wants
                with self.subTest(path=f"/{name}", overlay=overlay):
                    self.assertIn(sha256(content), rows.get(f"/{name}", set()))
                checked += 1
        self.assertGreaterEqual(checked, 8)  # 8 on 22/12/2026: the overlay files under /etc that nothing else writes

    def test_ms16_migration_values(self) -> None:
        dconf = json.loads(DEFAULTS.read_text())["dconf"]
        self.assertIn("['1:48']", dconf["/org/cinnamon/panels-height"])
        self.assertLessEqual({"'Bibata-Modern-Classic'", "'Bibata-Modern-Classic-CaramOS'"},
                             set(dconf["/org/cinnamon/desktop/interface/cursor-theme"]))
        self.assertNotIn("'Ubuntu Medium 10'", dconf.get("/org/cinnamon/desktop/wm/preferences/titlebar-font", []))
        self.assertIn("'Be Vietnam Pro Bold 10'", dconf["/org/cinnamon/desktop/wm/preferences/titlebar-font"])

    def test_ms16_known_forms(self) -> None:
        index = [line.split("\t") for line in (FORMS / "index.tsv").read_text().splitlines()
                 if not line.startswith("#")]
        for path, start in (("/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js", "a62b1b23"),
                            ("/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js", "a0b92d13")):
            with self.subTest(path=path):
                rows = [row for row in index if row[0] == path and row[2].startswith(start)]
                self.assertEqual(len(rows), 1)
                self.assertTrue((FORMS / rows[0][4]).is_file(), rows[0])

    def test_old_defaults_form(self) -> None:
        text = DEFAULTS.read_text()
        table = json.loads(text)
        self.assertEqual(list(table), ["schema", *adoption_tables.PARTS])
        self.assertEqual(text, adoption_tables.old_defaults_text(table))
        for keys, values in adoption_tables._leaves({part: table[part] for part in adoption_tables.PARTS}):
            self.assertEqual(values, sorted(values, key=json.dumps), keys)


if __name__ == "__main__":
    unittest.main()
