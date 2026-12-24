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
TRASH = "/org/nemo/desktop/trash-icon-visible"
ROW = re.compile(r"^(/[^\t]+)\t([0-9a-f]{64})\t((?:iso:[^,\t]+-(?:cinnamon|xfce)|ota:[0-9.]+(?:-0caramos[0-9]+)?\+?)"
                 r"(?:,(?:iso:[^,\t]+-(?:cinnamon|xfce)|ota:[0-9.]+(?:-0caramos[0-9]+)?\+?))*)$")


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

    def test_dpkg_original_whose_licence_keeps_it_out(self) -> None:
        # No content in the pack and none in Mint's image: originals.tsv has the md5 that was read in the ISO.
        path = "/usr/share/fonts-list"
        caramos = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon", {path: (b"theirs\n", "good", b"theirs\n")})}
        observations = [*self.looks(), self.result("1.5.4-cinnamon", state(system={path: sha256("theirs\n")}))]
        file = self.work / "originals.tsv"
        for recorded, rows in ((md5(b"theirs\n"), {}), (md5(b"changed\n"), {path: {sha256("theirs\n")}})):
            file.write_text(f"# a comment\n{path}\t{sha256('theirs' + chr(10))}\t{recorded}\tno licence\n")
            with self.subTest(rows), mock.patch.object(adoption_tables, "ORIGINALS", file):
                self.assertEqual(self.tables(observations, caramos)[0], rows)
        for line in (f"{path}\t{sha256('x')}\t{md5(b'x')}\n", f"{path}\tx\t{md5(b'x')}\twhy\n", "a\n"):
            file.write_text(line)
            with self.subTest(line), mock.patch.object(adoption_tables, "ORIGINALS", file), \
                    self.assertRaisesRegex(ValueError, "originals.tsv, line 1"):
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

    def test_a_default_of_the_other_edition_is_mints_too(self) -> None:
        # Mint's Xfce image has no Nemo: only its Cinnamon image shows that these defaults are Mint's. S4 names no
        # edition, so the value would count on Cinnamon as well, where it is what somebody chose who wants the icons.
        mint = self.result("mint22.3-cinnamon", state(settings={"dconf": {"/org/nemo/volumes": ["true"]}}))
        caramos = {f"1.5.4-{edition}": seed("1.5.4", edition) for edition in ("cinnamon", "xfce")}
        observations = [mint, self.result("mint22.3-xfce", state()),
                        self.result("1.5.4-xfce", state(settings={"dconf": {"/org/nemo/volumes": ["true"]}})),
                        self.result("1.5.4-cinnamon", state(settings={"dconf": {"/org/nemo/volumes": ["false"]}}))]
        self.assertEqual(self.tables(observations, caramos)[1]["dconf"], {"/org/nemo/volumes": ["false"]})

    def test_a_file_of_mints_skeleton_left_out(self) -> None:
        # Of the account's files only what CaramOS wrote: another content than Mint's, one that its overlay or a hook
        # put there, one that a migration wrote. The other edition's Mint image counts as well.
        def account(**files: str) -> dict[str, Any]:
            names = {"bashrc": ".bashrc", "own": ".xinputrc", "overlay": ".config/overlay", "back": ".config/back",
                     "other": ".other", "new": ".new"}
            return {"files": {names[key]: [sha256(text)] for key, text in files.items()},
                    "ini": {names[key]: {"s": {"k": [text]}} for key, text in files.items()}}

        def values(*expected: tuple[str, str]) -> tuple[dict[str, Any], dict[str, Any]]:
            files: dict[str, list[str]] = {}
            for name, text in expected:
                files.setdefault(name, []).append(text)
            return ({name: sorted(map(sha256, texts)) for name, texts in files.items()},
                    {name: {"s": {"k": sorted(texts)}} for name, texts in files.items()})

        mint = [self.result("mint22.3-cinnamon", state(account=account(
                    bashrc="mint", own="mint", overlay="mint", back="mint", new="mint"))),
                self.result("mint22.3-xfce", state(account=account(other="mint")))]
        caramos = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon")}
        observations = [*mint, self.result(
            "1.5.4-cinnamon",
            state(account=account(bashrc="mint", own="caramos", overlay="mint", back="caramos", other="mint")),
            state("1.5.4.1", account=account(bashrc="mint", own="caramos", overlay="mint", back="mint", other="mint",
                                             new="mint")))]
        _, defaults = self.tables(observations, caramos, skeletons={"1.5.4-cinnamon": {".config/overlay"}})
        self.assertEqual((defaults["files"], defaults["ini"]), values(
            (".xinputrc", "caramos"), (".config/overlay", "mint"), (".config/back", "caramos"), (".config/back", "mint"),
            (".new", "mint")))

    def test_a_packages_own_file_is_no_old_default(self) -> None:
        # "Add to desktop" copies a package's launcher byte for byte, so nobody can tell a person's copy from the one that
        # an ISO of 1.0.x put on the desktop. CaramOS's own App Center stays: every account got its launcher.
        folder, contents = "/usr/share/applications", {name: f"{name}\n".encode() for name in (
            "theirs", "elsewhere", "changed", "ours", "written")}
        caramos = {"1.0.1-cinnamon": seed("1.0.1", "cinnamon", {
            f"{folder}/theirs.desktop": (contents["theirs"], "good", contents["theirs"]),
            f"{folder}/changed.desktop": (contents["changed"], "good", b"another\n"),
            f"{folder}/ours.desktop": (contents["ours"], "caramos-app-center", contents["ours"]),
            f"{folder}/written.desktop": (contents["written"], None, None)}), "1.4.0-cinnamon": seed(
            "1.4.0", "cinnamon", {f"{folder}/elsewhere.desktop": (contents["elsewhere"], "good", contents["elsewhere"])})}
        files = {f"Desktop/{name}.desktop": [sha256(content)] for name, content in contents.items()}
        observations = [*self.looks(), self.result("1.0.1-cinnamon", state(account={"files": files}))]
        blobs = {sha256(content): content for content in contents.values()}
        options = {"skeletons": {"1.0.1-cinnamon": set(files)}}
        _, defaults = self.tables(observations, caramos, blobs=blobs, **options)
        self.assertEqual(sorted(defaults["files"]), [f"Desktop/{name}.desktop" for name in ("changed", "ours", "written")])
        # Without a copy the md5 in originals.tsv decides, and without either nobody can tell.
        kept_out = sha256(contents["theirs"])
        del blobs[kept_out]
        with self.assertRaisesRegex(adoption_tables.TableError, f"~/Desktop/theirs.desktop: cannot tell whether {kept_out}"):
            self.tables(observations, caramos, blobs=blobs, **options)
        file = self.work / "originals.tsv"
        for recorded, there in ((md5(contents["theirs"]), False), (md5(b"another\n"), True)):
            file.write_text(f"{folder}/theirs.desktop\t{kept_out}\t{recorded}\tno licence\n")
            with self.subTest(there), mock.patch.object(adoption_tables, "ORIGINALS", file):
                _, defaults = self.tables(observations, caramos, blobs=blobs, **options)
                self.assertEqual("Desktop/theirs.desktop" in defaults["files"], there)

    def test_a_packages_file_in_mints_account_needs_no_copy(self) -> None:
        # Mint's web apps in a new account, which CaramOS did not write: nobody asks whose they are.
        path, name = "/usr/share/webapps/userChrome.css", ".local/share/ice/userChrome.css"
        mint = seed("mint22.3", "cinnamon", {path: (b"theirs\n", "webapps", b"theirs\n")})
        caramos = {"1.0.1-cinnamon": seed("1.0.1", "cinnamon", {path: (b"theirs\n", "webapps", b"theirs\n")}),
                   "mint22.3-cinnamon": mint}
        account = {"files": {name: [sha256("theirs\n")]}}
        observations = [self.result("mint22.3-cinnamon", state(account=account)), self.result("mint22.3-xfce", state()),
                        self.result("1.0.1-cinnamon", state(account=account))]
        self.assertEqual(self.tables(observations, caramos)[1]["files"], {})

    def test_what_a_click_writes_is_no_old_default(self) -> None:
        (name, content), = adoption_tables.MADE_BY_A_CLICK
        caramos = {"1.0.1-cinnamon": seed("1.0.1", "cinnamon")}
        observations = [*self.looks(), self.result("1.0.1-cinnamon", state(account={
            "files": {name: [content], ".config/other": [content]}}), state("1.3.0", account={
                "files": {name: [sha256("off")], ".config/other": [content]}}))]
        _, defaults = self.tables(observations, caramos, skeletons={"1.0.1-cinnamon": {name, ".config/other"}})
        self.assertEqual(defaults["files"], {name: [sha256("off")], ".config/other": [content]})

    def test_what_a_release_put_into_the_skeleton(self) -> None:
        require_tools("git")
        written = adoption_tables.skeleton(REPO, "1.5.4")
        self.assertLessEqual({".config/mimeapps.list", ".xinputrc", ".config/cinnamon/.gitkeep"}, written)  # overlay
        self.assertIn("Desktop/ubiquity.desktop", written)  # hook 0200 alone
        self.assertFalse({".bashrc", ".profile", ".gtkrc-2.0"} & written)
        with self.assertRaisesRegex(adoption_tables.TableError, "v9.9.9"):
            adoption_tables.skeleton(REPO, "9.9.9")

    def test_a_link_of_mints_left_out(self) -> None:
        links = {"/etc/os-release": "../usr/lib/os-release", "/etc/own": "caramos"}
        self.mint["mint22.3-xfce"] = seed("mint22.3", "xfce", links={**links, "/etc/own": "mint"})
        caramos = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon", links=links)}
        rows, _ = self.tables([*self.looks(), self.result("1.5.4-cinnamon", state(system={
            path: sha256(target) for path, target in links.items()}))], caramos)
        self.assertEqual(rows, {"/etc/own": {sha256("caramos")}})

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
        for edition, there in (("xfce", "cinnamon"), ("cinnamon", "xfce")):
            with self.subTest(missing=edition), \
                    self.assertRaisesRegex(adoption_tables.TableError, f"Mint seed of the {edition} edition"):
                adoption_tables.build_tables([self.result("1.5.4-xfce", state()), self.result(
                    f"mint22.3-{there}", state())], {**caramos, f"mint22.3-{there}": self.mint[f"mint22.3-{there}"]})

    def test_form_diff_reverses(self) -> None:
        require_tools("diff", "patch")
        path = "/usr/share/good/patched.js"
        original, forms = b"one\ntwo\nthree\n", {"patched": b"one\nTWO\nthree\n", "cut": b"one\ntwo"}
        caramos = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon", {path: (original, "good", original),
                                                                "/etc/other": (b"x\n", "nobody", b"y\n")})}
        self.mint["mint22.3-cinnamon"] = seed("mint22.3", "cinnamon", {path: (original, "good", original)})
        licences = self.work / "licences.tsv"
        licences.write_text("good\tGPL-2+\n")
        holders = self.work / "holders.tsv"
        holders.write_text("# comment\ngood\t2011 Some Body\thttps://example.org/good\n")
        observations = [*self.looks(), self.result(
            "1.5.4-cinnamon", state(system={path: sha256(forms["patched"]), "/etc/other": sha256("x\n")}),
            state("1.5.4.1", system={path: sha256(forms["cut"])}),
            texts={path: {sha256(text): text.decode() for text in forms.values()}, "/etc/other": {sha256("x\n"): "x\n"}})]
        with mock.patch.object(seed_pack, "LICENCES", licences), \
                mock.patch.object(adoption_tables, "HOLDERS", holders):
            files = adoption_tables.build_forms(observations, {**self.mint, **caramos}, branch="1.5.4.12+",
                                                blobs={sha256(original): original})
            holders.write_text("other\tnobody\tnowhere\n")
            with self.assertRaisesRegex(adoption_tables.TableError, "holders.tsv .* good"):
                adoption_tables.build_forms(observations, {**self.mint, **caramos}, blobs={sha256(original): original})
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
        self.assertIn("| good | 2011 Some Body | GPL-2+ | https://example.org/good | `/usr/share/good/patched.js` |", files["README.md"])
        self.assertNotIn("/etc/other", files["README.md"])

    def test_a_form_without_its_text(self) -> None:
        """checksum-only.tsv: the tables have the form, and forms/ has no lines of it, also where the replay knows them."""
        path, original, form = "/usr/share/good/patched.js", b"one\n", b"one\nour old lines\n"
        only = self.work / "checksum-only.tsv"
        only.write_text(f"{path}\t{sha256(form)}\t1.5.0 a\tthese tests\n")
        seeds = {"1.5.4-cinnamon": seed("1.5.4", "cinnamon", {path: (form, "good", original)}),
                 "mint22.3-xfce": self.mint["mint22.3-xfce"],
                 "mint22.3-cinnamon": seed("mint22.3", "cinnamon", {path: (original, "good", original)})}
        observations = [*self.looks(), self.result("1.5.4-cinnamon", state(system={path: sha256(form)}),
                                                   texts={path: {sha256(form): form.decode()}})]
        with mock.patch.object(seed_pack, "CHECKSUM_ONLY", only):
            rows, _ = self.tables(observations, seeds)
            files = adoption_tables.build_forms(observations, seeds, blobs={sha256(original): original})
        self.assertEqual(rows, {path: {sha256(form)}})
        self.assertEqual(sorted(files), ["README.md", "index.tsv"])
        index = [line.split("\t") for line in files["index.tsv"].splitlines() if not line.startswith("#")]
        self.assertEqual(index, [[path, "good", sha256(form), "iso:1.5.4-cinnamon", "checksum only"]])
        self.assertNotIn("our old lines", "".join(files.values()))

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
        changelog = repo / adoption_tables.OTA / "debian/changelog"
        changelog.parent.mkdir(parents=True)
        changelog.write_text("caramos-ota (1.5.4-0caramos1) noble; urgency=medium\n")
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
        written = {"seeds_sha256": "x", "branch": "1.5.4+", "migrations": {},
                   "releases": [{"version": "1.5.4", "commit": "a"}]}
        now = {**written, "releases": [{"version": "1.5.4", "commit": "b"}, {"version": "1.6.0", "commit": "c"}]}
        self.assertEqual(adoption_tables.stale_inputs(written, now),
                         ["new release: 1.6.0", "changed release: 1.5.4"])
        self.assertEqual(adoption_tables.stale_inputs({**written, "seeds_sha256": "y"}, written),
                         [f"the pack of seeds changed: {iso_seed.PACK.name}"])

    def test_a_version_with_two_commits(self) -> None:
        # Nobody knows which of the two was uploaded, so both are in the list, and both count.
        both = [{"version": "1.0.13", "commit": "a"}, {"version": "1.0.13", "commit": "b"}]
        written, now = ({"seeds_sha256": "x", "branch": "1.0.13+", "migrations": {}, "releases": each}
                        for each in (both[1:], both))
        self.assertEqual(adoption_tables.stale_inputs(written, now), ["changed release: 1.0.13"])
        self.assertEqual(adoption_tables.stale_inputs(now, written), ["changed release: 1.0.13"])
        self.assertEqual(adoption_tables.stale_inputs(now, now), [])

    def test_a_new_number_makes_inputs_stale(self) -> None:
        # The tables name the branch by its number, so --check is red after a stamp: --check-inputs says it at once.
        written = {"seeds_sha256": "x", "branch": "1.6.0.1+", "migrations": {}, "releases": []}
        self.assertEqual(adoption_tables.stale_inputs(written, {**written, "branch": "1.7.0+"}),
                         ["new number of caramos-ota: 1.7.0+, the tables have 1.6.0.1+"])

    def test_a_number_of_2_0_makes_no_input_stale(self) -> None:
        changelog = self.work / adoption_tables.OTA / "debian/changelog"
        changelog.parent.mkdir(parents=True)
        noble = "caramos-ota (1.7.0.1-0caramos1) noble; urgency=medium\n\n  * x\n"
        for text in (noble, f"caramos-ota (2.0.0-0caramos1) resolute; urgency=medium\n\n  * y\n\n{noble}"):
            changelog.write_text(text)
            self.assertEqual(adoption_tables.branch_label(self.work), "1.7.0.1+")

    def test_the_message_names_what_is_enough(self) -> None:
        # In a repository of its own with one release: after a new number, its tag and a new migration, the command that
        # --check-inputs names makes it green, and --check reports a releases.json that is behind.
        require_tools("git")
        repo = self.work / "repo"

        def run_git(*arguments: str) -> None:
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.org", *arguments],
                           check=True, capture_output=True)

        def stamp(version: str) -> None:
            changelog = repo / adoption_tables.OTA / "debian/changelog"
            changelog.parent.mkdir(parents=True, exist_ok=True)
            changelog.write_text(f"caramos-ota ({version}-0caramos1) noble; urgency=medium\n")
            run_git("add", "."), run_git("commit", "-m", version)

        def migration(name: str) -> None:
            (repo / adoption_tables.MIGRATIONS / name).mkdir(parents=True)
            (repo / adoption_tables.MIGRATIONS / name / "migration.py").write_text(f"# {name}\n")

        def replayed(seeds: list[str], chain: None, out: Path, **options: Any) -> int:
            ran.append([each.version for each in options["known"]])
            return 0

        ran: list[list[str]] = []
        repo.mkdir()
        run_git("init", "--quiet")
        migration("20260101000000_one")
        stamp("1.0"), run_git("tag", "ota-1.0")
        with mock.patch.object(adoption_tables, "REPO", repo), \
                mock.patch.object(adoption_tables.replay, "replay", replayed):
            self.assertEqual(self.run_main("--write")[0], 0)
            self.assertEqual(self.run_main("--check"), (0, ""))
            for what, change in (("new number of caramos-ota: 1.1+, the tables have 1.0+", lambda: stamp("1.1")),
                                 ("new release: 1.1", lambda: run_git("tag", "ota-1.1")),
                                 ("new migration: 20260102000000_two", lambda: migration("20260102000000_two"))):
                with self.subTest(what=what):
                    change()
                    status, printed = self.run_main("--check-inputs")
                    self.assertEqual((status, len(printed.splitlines())), (1, 1), printed)
                    found, _, command = printed.strip().rpartition(": run ")
                    self.assertEqual(found, what)
                    status, printed = self.run_main("--check")
                    self.assertEqual(status, 1)
                    self.assertEqual(f"+++ generated/{adoption_tables.RELEASES}" in printed, "release" in what)
                    program, *arguments = command.split()
                    self.assertEqual(REPO / program, Path(adoption_tables.__file__).resolve())
                    self.assertEqual(self.run_main(*arguments)[0], 0)
                    self.assertEqual(adoption_tables.check_inputs(repo), [])
        self.assertEqual(ran[-1], ["1.0", "1.1"])
        self.assertEqual([each.version for each in releases.read(repo / adoption_tables.RELEASES)], ["1.0", "1.1"])

    def test_adoption_inputs_current(self) -> None:
        require_tools("git")
        self.assertEqual(adoption_tables.check_inputs(REPO), [], "run tools/build/adoption/adoption_tables.py --write")

    def test_inputs_have_their_fields(self) -> None:
        written = json.loads((REPO / adoption_tables.INPUTS).read_text())
        self.assertEqual(list(written), ["schema", "seeds_sha256", "seeds", "branch", "releases", "migrations"])
        self.assertEqual(written["releases"], [each._asdict() for each in releases.read()])
        self.assertEqual({f"{each['release']}-{each['edition']}" for each in written["seeds"]},
                         set(seed_pack.load(iso_seed.PACK)))
        self.assertTrue(all(set(each) == {"release", "edition", "iso_bytes", "source"} for each in written["seeds"]))


class WorkflowTests(unittest.TestCase):
    def test_it_runs_for_everything_the_replay_reads(self) -> None:
        text = (REPO / ".github/workflows/adoption-tables.yml").read_text()
        lists = [re.findall(r'^      - "([^"]+)"$', block, re.MULTILINE) for block in text.split("    paths:\n")[1:]]
        self.assertEqual(len(lists), 2)
        self.assertEqual(lists[0], lists[1], "pull requests and pushes")
        self.assertLessEqual({"packages/caramos-ota/**", "tools/qa/file_owners.py", "tools/build/adoption/**",
                              "packages/caramos-desktop/data/**",
                              "docs/caramos-1.7-packages/research/takeover-paths.txt"}, set(lists[0]))
        # A later pattern wins: the exception has to come after what it is taken from.
        self.assertGreater(lists[0].index("!packages/caramos-ota/tests/**"), lists[0].index("packages/caramos-ota/**"))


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


# The releases whose ISOs have a seed in the pack: all that were released before 1.7.0.
ISO_RELEASES = (
    "1.0.1", "1.0.10", "1.0.11", "1.0.12", "1.0.16", "1.0.18", "1.0.19", "1.0.20",
    *(f"1.3.{number}" for number in range(12)), "1.4.0", "1.5.0", "1.5.1", "1.5.2", "1.5.3.1", "1.5.4", "1.6.0",
)


class MS16Tests(unittest.TestCase):
    """TC-MS-16 on the committed files, with values that do not come from the generator."""

    def test_ms16_lotus_source(self) -> None:
        # The hook of each ISO that has a seed: 1.7.0 no longer has it, its line comes with caramos-settings-common.
        # Up to 1.3.10 the line named no architecture, and the computers installed from those ISOs may still have it.
        require_tools("git")
        self.assertEqual({key.rpartition("-")[0] for key in seed_pack.load(iso_seed.PACK)} - {"mint22.3"},
                         set(ISO_RELEASES))
        for release in ISO_RELEASES:
            with self.subTest(release=release):
                hook = git("show", f"v{release}:config/hooks/live/0150-fcitx5-lotus.hook.chroot").decode()
                line = re.search(r"^printf '([^']+)' \"\$CODENAME\" \"\$CODENAME\" > "
                                 r"/etc/apt/sources.list.d/fcitx5-lotus.list$", hook, re.MULTILINE)
                codename = re.search(r"^\s+CODENAME=(\w+)$", hook, re.MULTILINE)
                self.assertTrue(line and codename)
                content = line[1].replace("\\n", "\n") % (codename[1], codename[1])
                older = [int(part) for part in release.split(".")] < [1, 3, 11]
                self.assertEqual("arch=amd64" in content, not older)
                self.assertIn(sha256(content), table_rows()["/etc/apt/sources.list.d/fcitx5-lotus.list"])

    def test_ms16_overlay_files(self) -> None:
        require_tools("git")
        only_overlay = {path for path, comment in (
            (line.split("#", 1)[0].strip(), line.split("#", 1)[1].strip()) for line in
            (REPO / "docs/caramos-1.7-packages/research/takeover-paths.txt").read_text().splitlines()
            if line.startswith("/etc") and "#" in line) if comment == "overlay"}
        checked, rows = dict.fromkeys(ISO_RELEASES, 0), table_rows()
        for release, overlay in ((release, overlay) for release in ISO_RELEASES
                                 for overlay in ("config/includes.chroot", "config/includes.chroot.xfce")):
            for entry in git("ls-tree", "-r", "-z", f"v{release}", "--", f"{overlay}/").decode().split("\0"):
                if not entry:
                    continue
                mode, _, blob, name = entry.split(None, 3)
                name = name.removeprefix(f"{overlay}/")
                if f"/{name}" not in only_overlay:
                    continue
                content = git("cat-file", "blob", blob)  # a link's blob is its target text, as S3 wants
                with self.subTest(path=f"/{name}", overlay=overlay, release=release):
                    self.assertIn(sha256(content), rows.get(f"/{name}", set()))
                checked[release] += 1
        for release, count in checked.items():  # the overlay files under /etc that nothing else writes
            self.assertGreaterEqual(count, 6 if release.startswith("1.0.") else 8, release)

    def test_ms16_migration_values(self) -> None:
        dconf = json.loads(DEFAULTS.read_text())["dconf"]
        self.assertIn("['1:48']", dconf["/org/cinnamon/panels-height"])
        self.assertLessEqual({"'Bibata-Modern-Classic'", "'Bibata-Modern-Classic-CaramOS'"},
                             set(dconf["/org/cinnamon/desktop/interface/cursor-theme"]))
        self.assertNotIn("'Ubuntu Medium 10'", dconf.get("/org/cinnamon/desktop/wm/preferences/titlebar-font", []))
        self.assertIn("'Be Vietnam Pro Bold 10'", dconf["/org/cinnamon/desktop/wm/preferences/titlebar-font"])

    def test_ms16_nothing_of_mints(self) -> None:
        # The defaults of Mint's Nemo and Cinnamon (nemo.gschema.xml, mint-artwork.gschema.override), which came in
        # through the Xfce edition, and the skeleton files of bash and Mint. What CaramOS wrote stays, also when it is
        # Mint's value as well.
        table = json.loads(DEFAULTS.read_text())
        for key, value in (("desktop/volumes-visible", "true"), ("desktop/font", "'Ubuntu 10'"),
                           ("preferences/show-hidden-files", "false"),
                           ("preferences/default-folder-viewer", "'icon-view'")):
            self.assertNotIn(value, table["dconf"].get(f"/org/nemo/{key}", []), key)
        # Mint hides the Trash as well, and up to 1.5.0 caramos-theme-apply wrote that into each account.
        self.assertEqual(table["dconf"][TRASH], ["false", "true"])
        self.assertIn("false", table["dconf"]["/org/nemo/desktop/volumes-visible"])  # caramos-theme-apply
        self.assertIn("':minimize,maximize,close'",
                      table["dconf"]["/org/cinnamon/desktop/wm/preferences/button-layout"])
        for name in (".bashrc", ".profile", ".bash_logout", ".gtkrc-2.0", ".gtkrc-xfce", ".config/caja/desktop-metadata"):
            self.assertNotIn(name, table["files"])
            self.assertNotIn(name, table["ini"])
        self.assertIn(".xinputrc", table["files"])
        self.assertFalse({"/etc/os-release", "/usr/share/linuxmint/mintlocale/data/pkg_depends"} & set(table_rows()))

    def test_ms16_nothing_that_a_person_makes(self) -> None:
        table = json.loads(DEFAULTS.read_text())["files"]
        seeds, blobs = seed_pack._read(iso_seed.PACK)
        packages = {entry["sha256"] for seed in seeds.values() for entry in seed.files.values()
                    if entry["owner"] and "caramos" not in entry["owner"]}
        self.assertEqual([(name, value) for name, values in table.items() for value in values if value in packages], [])
        # The desktop of 1.0.x also had Chrome, WPS and the Software Manager: copies of their packages' launchers.
        self.assertEqual({name for name in table if name.startswith("Desktop/")},
                         {f"Desktop/{name}.desktop" for name in ("caramos-app-center", "nemo", "zalo")})
        # What the ISOs of 1.0.x had is what CopyQ's own preferences make again of what 20261014120000 made of it.
        shipped = {entry["sha256"] for seed in seeds.values() for path, entry in seed.files.items()
                   if path == "/etc/skel/.config/autostart/copyq.desktop"}
        self.assertEqual({(".config/autostart/copyq.desktop", each) for each in shipped}, adoption_tables.MADE_BY_A_CLICK)
        switched_off = blobs[shipped.pop()].replace(b"Autostart-enabled=true", b"Autostart-enabled=false")
        self.assertEqual(table[".config/autostart/copyq.desktop"], [sha256(switched_off)])

    def test_originals_are_of_the_images(self) -> None:
        seeds = seed_pack.load(iso_seed.PACK).values()
        for line in adoption_tables.ORIGINALS.read_text().splitlines():
            if not line.startswith("#"):
                path, checksum, recorded, _ = line.split("\t")
                with self.subTest(path):
                    self.assertIn((checksum, recorded), {(each.files[path]["sha256"], each.files[path]["recorded_md5"])
                                                         for each in seeds if path in each.files})

    def test_a_switch_has_one_old_default(self) -> None:
        # follow_*() resets what is listed. A switch with both positions listed is always reset, whatever the person chose.
        both = []
        table = json.loads(DEFAULTS.read_text())
        for keys, values in adoption_tables._leaves({part: table[part] for part in adoption_tables.PARTS}):
            positions = {str(value[1] if isinstance(value, list) else value).lower() for value in values}
            if {"true", "false"} <= positions:
                both.append(keys)
        # CaramOS hid the Trash up to 1.5.0 and shows it since. No step may follow this key: "hidden" is also what a
        # person has who switched it off in Desktop settings.
        self.assertEqual(both, [("dconf", TRASH)])

    def test_no_step_follows_what_cannot_be_told_apart(self) -> None:
        steps = sorted((REPO / "packages/caramos-desktop/payload").glob("*/usr/share/caramos/user-steps/*.py"))
        self.assertTrue(steps)
        for step in steps:
            for name in (TRASH.rpartition("/")[2], ".config/autostart/"):
                with self.subTest(step=step.name):
                    self.assertNotIn(name, step.read_text(encoding="utf-8"),
                                     "the S4 part of tools/build/adoption/README.md says why no step may follow this")

    def test_ms16_known_forms(self) -> None:
        index = [line.split("\t") for line in (FORMS / "index.tsv").read_text().splitlines()
                 if not line.startswith("#")]
        only = seed_pack.read_checksum_only(seed_pack.CHECKSUM_ONLY)
        for path, start in (("/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js", "a62b1b23"),
                            ("/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js", "a0b92d13")):
            with self.subTest(path=path):
                rows = [row for row in index if row[0] == path and row[2].startswith(start)]
                self.assertEqual(len(rows), 1)
                if rows[0][2] in only:
                    self.assertEqual(rows[0][4], adoption_tables.CHECKSUM_ONLY)
                else:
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
