"""docs/caramos-1.7-packages/golden-allow-2e*.txt, 2e's rules for the comparison of a computer installed from the new ISO with one
installed from the old (TC-ISO-04), against the two tables that `iso_image.py` reads for the ISOs themselves.

No test needs a computer, an ISO or the network: whether the rules are enough is what the comparison itself says
(qa-runs/phase-2.md, 2e). These tests hold the other side: no rule allows more than what is on record.
"""

from __future__ import annotations

import fnmatch
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tools/qa"))

import qa_golden  # noqa: E402

DOCS = REPO / "docs/caramos-1.7-packages"
EDITIONS = ("cinnamon", "xfce")
# The kinds that one computer has for itself, or that only a running system has: no table of the ISO speaks of them.
OWN = {
    "files:/etc/.updated", "files:/etc/cups/subscriptions.conf", "files:/etc/cups/subscriptions.conf.O", "files:/etc/fstab",
    "files:/etc/ld.so.cache", "files:/etc/ssl/certs/ssl-cert-snakeoil.pem", "files:/etc/ssl/private/ssl-cert-snakeoil.key",
}


def rules(name: str) -> dict[str, str]:
    """Pattern -> reason."""
    path = DOCS / f"golden-allow-{name}.txt"
    return {rule.pattern: rule.reason for rule in qa_golden.load_allow(path)} if path.exists() else {}


def rows(table: str) -> list[list[str]]:
    lines = (REPO / "tools/build" / table).read_text(encoding="utf-8").splitlines()
    return [line.split("\t") for line in lines if line.strip() and not line.startswith("#")]


class GoldenAllow2e(unittest.TestCase):
    def setUp(self) -> None:
        self.common = rules("2e")
        self.own = {edition: rules(f"2e-{edition}") for edition in EDITIONS}

    def lists(self) -> dict[str, dict[str, str]]:
        return {"both": self.common, **self.own}

    def test_every_package_of_the_table_has_its_rule_in_the_list_of_its_edition(self) -> None:
        for edition, _sign, package, _reason in rows("expected-packages.tsv"):
            for name, patterns in self.lists().items():
                with self.subTest(package=package, list=name):
                    self.assertEqual(f"packages:{package}" in patterns, name == edition)

    def test_no_rule_for_a_package_that_no_table_names(self) -> None:
        known = {row[2] for row in rows("expected-packages.tsv")}
        for name, patterns in self.lists().items():
            for pattern in patterns:
                if pattern.startswith("packages:"):
                    package = pattern.removeprefix("packages:")
                    # The build of fcitx5 that Xfce has now is newer, not new: `iso_image.py changes` sees that by itself.
                    fcitx5 = name == "xfce" and re.fullmatch(r"(lib)?fcitx5[a-z0-9-]*", package)
                    self.assertTrue(package in known or fcitx5, f"{name}: {pattern}")

    def test_a_rule_names_one_record_or_a_folder_that_is_gone_as_a_whole(self) -> None:
        gone = {(edition, "files:/" + path.removesuffix("/**")) for edition, _where, change, path, _reason
                in rows("expected-files.tsv") if change == "-" and path.endswith("/**")}
        for name, patterns in self.lists().items():
            for pattern in patterns:
                plain = re.sub(r"\[([\[?*])\]", "", pattern)
                account = re.fullmatch(r"(files:|dconf:|xfconf:)\*:([^*?\[]*)", plain)  # `*` for the name of the account
                if not re.search(r"[*?\[]", plain) or account:
                    continue
                with self.subTest(list=name, rule=pattern):
                    self.assertTrue(pattern.endswith("/*"))
                    self.assertTrue({(name, pattern.removesuffix("/*")), ("both", pattern.removesuffix("/*"))} & gone)

    def test_every_file_of_the_system_is_on_record_for_the_iso(self) -> None:
        """What is neither one computer's own nor in expected-files.tsv belongs to a package, and its reason says from where."""
        table = [(edition, path.replace("/**", "/*")) for edition, _where, _change, path, _reason in rows("expected-files.tsv")]
        folders = [(edition, path.removesuffix("/*")) for edition, path in table if path.endswith("/*")]
        for name, patterns in self.lists().items():
            on = [path for edition, path in table + folders if edition in ("both", name) or name == "both"]
            for pattern, reason in patterns.items():
                if not pattern.startswith("files:/") or pattern in OWN:
                    continue
                path = pattern.removeprefix("files:/").removesuffix("/*")
                if any(fnmatch.fnmatchcase(path, one) for one in on):
                    continue
                with self.subTest(list=name, rule=pattern):
                    self.assertRegex(reason, r"#[0-9]{3}|^2[cd] [0-9]+: |App Center's package|of the package caramos-|compiled from it anew|"
                                             "written by the installation")

    def test_no_rule_stands_in_two_lists_that_are_joined(self) -> None:
        for edition in EDITIONS:
            seen: list[str] = []
            for name in ("2c", f"2c-{edition}", "2d", f"2d-{edition}", "2e", f"2e-{edition}"):
                seen += rules(name)
            self.assertEqual(sorted({pattern for pattern in seen if seen.count(pattern) > 1}), [], edition)


if __name__ == "__main__":
    unittest.main()
