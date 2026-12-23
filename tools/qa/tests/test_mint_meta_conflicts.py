"""Tests of mint_meta_conflicts.py (TC-CONV-12). Mint is a fake: nothing here touches the network."""

from __future__ import annotations

import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import mint_archive
import mint_meta_conflicts as check


def stanza(name: str, version: str = "1", **fields: str) -> str:
    return f"Package: {name}\nVersion: {version}\n" + "".join(
        f"{field.replace('_', '-')}: {value}\n" for field, value in fields.items()) + "\n"


MINT = (stanza("mint-meta-cinnamon", Depends="mint-meta-core, cinnamon (>= 6), nemo") + stanza("cinnamon", "6.6.9")
        + stanza("mint-meta-xfce", Depends="mint-meta-core, xfce4-panel, mail-agent | thunar") + stanza("thunar", "4.18")
        + stanza("mint-meta-core", Depends="mintupdate, x-terminal", Recommends="thingy") + stanza("thingy")
        + stanza("mintupdate", "7", Pre_Depends="aptkit") + stanza("aptkit") + stanza("nemo", Provides="files (= 5), folders")
        + stanza("nemo", "0.9", Conflicts="caramos-ota") + stanza("tilix", Provides="x-terminal"))


class CheckTests(unittest.TestCase):
    def run_check(self, ours: str, mint: str = MINT) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as folder:
            ours_file, mint_file = Path(folder, "Packages"), Path(folder, "available")
            ours_file.write_text(ours)
            mint_file.write_text(mint)
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(out):
                status = check.main(["--available", str(mint_file), str(ours_file)])
        return status, out.getvalue()

    def test_nothing_against_anything(self) -> None:
        status, out = self.run_check(stanza("caramos-ota", Breaks="xfce4-caramos-plugin (<< 2.21)", Conflicts="thingy")
                                     + stanza("xfce4-caramos-plugin", "2.20"))
        self.assertEqual(status, 0, out)
        self.assertIn("Nothing stands against", out)
        # Every relation that was looked at is named: an empty answer can be told from an answer about nothing.
        self.assertIn("caramos-ota: Breaks: xfce4-caramos-plugin (<< 2.21)", out)
        self.assertIn("mint-meta-xfce 1: 7 packages, 1 known by name only", out)

    def test_each_way_to_stand_against_one(self) -> None:
        for relation, where in {
            "Conflicts: cinnamon": "mint-meta-cinnamon: cinnamon 6.6.9",
            "Breaks: cinnamon (<< 6.6.10)": "mint-meta-cinnamon: cinnamon 6.6.9",
            "Conflicts: harmless, mintupdate:any": "mint-meta-xfce: mintupdate 7",
            "Conflicts: aptkit": "mint-meta-xfce: aptkit 1",
            "Conflicts: files (>= 5)": "mint-meta-cinnamon: nemo 1",
            "Conflicts: folders": "mint-meta-cinnamon: nemo 1",
            "Conflicts: mint-meta-xfce": "mint-meta-xfce: mint-meta-xfce 1",
            "Conflicts: thunar": "mint-meta-xfce: thunar 4.18",
            "Conflicts: tilix": "mint-meta-cinnamon: tilix 1",
            "Breaks: xfce4-panel (<< 4)": "mint-meta-xfce: xfce4-panel)",  # Ubuntu's: only the name is known
        }.items():
            with self.subTest(relation):
                field, _, value = relation.partition(": ")
                status, out = self.run_check(stanza("caramos-ota", **{field: value}))
                self.assertEqual(status, 1, out)
                self.assertIn(f"caramos-ota 1: {field}: ", out)
                self.assertIn(f"(needed by {where}", out)

    def test_versions_and_names_that_do_not_fit(self) -> None:
        for relation in ("cinnamon (<< 6.6.9)", "files (>= 6)", "folders (>= 1)", "nemo (= 0.9)", "mail-agent"):
            with self.subTest(relation):
                self.assertEqual(self.run_check(stanza("caramos-ota", Conflicts=relation))[0], 0)

    def test_mint_against_ours(self) -> None:
        mint = MINT + stanza("mintupdate", "8", Breaks="caramos-ota (<< 2), caramos-tools")
        for ours, status in {stanza("caramos-ota"): 1, stanza("caramos-ota", "2"): 0,
                             stanza("caramos-ota", "2", Provides="caramos-tools"): 1}.items():
            with self.subTest(ours):
                self.assertEqual(self.run_check(ours, mint)[0], status)

    def test_a_package_is_never_against_itself(self) -> None:
        """Our own build of a package of Mint conflicts with the name it provides, as the original does."""
        own = stanza("nemo", "2", Provides="files", Conflicts="files")
        self.assertEqual(self.run_check(own)[0], 0)

    def test_no_answer(self) -> None:
        for ours, mint, why in ((stanza("caramos-ota"), stanza("cinnamon"), "mint-meta-cinnamon is not in the list"),
                                ("", MINT, "no package of ours"),
                                (stanza("caramos-ota", Conflicts="(what)"), MINT, "not a relation: (what)")):
            with self.subTest(why):
                status, out = self.run_check(ours, mint)
                self.assertEqual(status, 2)
                self.assertIn(why, out)

    def test_debs_and_mints_index(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            tree = Path(folder, "tree/DEBIAN")
            tree.mkdir(parents=True)
            (tree / "control").write_text("Package: caramos-ota\nVersion: 1\nArchitecture: all\nMaintainer: a <a@b>\n"
                                          "Conflicts: mintupdate\nDescription: x\n")
            subprocess.run(["dpkg-deb", "-b", str(tree.parent), f"{folder}/ours.deb"], check=True, capture_output=True)
            index = mint_archive.Dist("key", {"Date": "today"}, {"main": MINT})
            for path in (folder, f"{folder}/ours.deb"):
                out = io.StringIO()
                with mock.patch.object(mint_archive, "dist", return_value=index), redirect_stdout(out):
                    self.assertEqual(check.main([path]), 1)
                self.assertIn("caramos-ota 1: Conflicts: mintupdate (needed by mint-meta-cinnamon: mintupdate 7)", out.getvalue())
            out = io.StringIO()
            with mock.patch.object(mint_archive, "dist", side_effect=OSError("no network")), redirect_stderr(out):
                self.assertEqual(check.main([folder]), 2)
            self.assertIn("no network", out.getvalue())


if __name__ == "__main__":
    unittest.main()
