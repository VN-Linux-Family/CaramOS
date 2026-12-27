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
# What guards the name and the number of the system on an installed computer (golden-allow-2e.txt, header): no rule of
# any list may match these, or the loss of the name passes too.
NAME_RECORDS = ("files:/etc/caramos-release", "identity:/etc/caramos-release", "boot:grub.cfg menuentry")


def rules(name: str) -> dict[str, str]:
    """Pattern -> reason."""
    path = DOCS / f"golden-allow-{name}.txt"
    return {rule.pattern: rule.reason for rule in qa_golden.load_allow(path)} if path.exists() else {}


def rows(table: str) -> list[list[str]]:
    lines = (REPO / "tools/build" / table).read_text(encoding="utf-8").splitlines()
    return [line.split("\t") for line in lines if line.strip() and not line.startswith("#")]


class UserSteps(unittest.TestCase):
    def test_every_step_has_a_rule_for_the_handover(self) -> None:
        """A computer before and after the handover differs in every step of the package: the second one had no rule."""
        steps = (REPO / "packages/caramos-desktop/payload/caramos-settings-common/usr/share/caramos/user-steps").iterdir()
        known = [*rules("2c"), *rules("2d"), *(rule.pattern for rule in qa_golden.load_allow(REPO / "tools/qa/golden-allow-4b.txt"))]
        self.assertEqual([], [step.name for step in steps if step.name != "__pycache__" and not any(
            fnmatch.fnmatchcase(f"files:/usr/share/caramos/user-steps/{step.name}", rule) for rule in known)])


class GoldenAllow2e(unittest.TestCase):
    def setUp(self) -> None:
        self.common = rules("2e")
        self.own = {edition: rules(f"2e-{edition}") for edition in EDITIONS}

    def lists(self) -> dict[str, dict[str, str]]:
        return {"both": self.common, **self.own}

    def name_rules(self, lists: dict[str, dict[str, str]]) -> list[str]:
        """Each rule of the given lists that would allow a lost name of the system."""
        return [f"{name}: {pattern}" for name, patterns in lists.items() for pattern in patterns
                for record in NAME_RECORDS if fnmatch.fnmatchcase(record, pattern)]

    def test_no_rule_for_the_name_of_the_system(self) -> None:
        every = {name: rules(name) for name in ("2c", "2d", *(f"2{p}-{e}" for p in "cde" for e in EDITIONS))}
        self.assertEqual(self.name_rules({**every, **self.lists()}), [])

    def test_a_rule_for_the_name_of_the_system_is_found(self) -> None:
        for pattern in (*NAME_RECORDS, "identity:/etc/caramos-*", "boot:*"):
            with self.subTest(rule=pattern):
                self.assertEqual(len(self.name_rules({"2e": {pattern: "#999: a mutant"}})), 1)

    def unknown_packages(self, lists: dict[str, dict[str, str]]) -> list[str]:
        known = {row[2] for row in rows("expected-packages.tsv")}
        return [f"{name}: {pattern}" for name, patterns in lists.items() for pattern in patterns
                if pattern.startswith("packages:") and pattern.removeprefix("packages:") not in known]

    def test_a_package_on_no_table_is_found_on_xfce_too(self) -> None:
        """fcitx5's newer build on Xfce comes from `iso_image.py changes --rules`, never from a list, so no name is
        exempt: a rule for fcitx5-lotus would allow Vietnamese typing to go."""
        self.assertEqual(self.unknown_packages({"xfce": {"packages:fcitx5-lotus": "a mutant"}}),
                         ["xfce: packages:fcitx5-lotus"])

    def test_every_package_of_the_table_has_its_rule_in_the_list_of_its_edition(self) -> None:
        for edition, _sign, package, _reason in rows("expected-packages.tsv"):
            for name, patterns in self.lists().items():
                with self.subTest(package=package, list=name):
                    self.assertEqual(f"packages:{package}" in patterns, name == edition)

    def test_no_rule_for_a_package_that_no_table_names(self) -> None:
        self.assertEqual(self.unknown_packages(self.lists()), [])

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

    def off_record(self, lists: dict[str, dict[str, str]]) -> list[str]:
        """Each rule for a file of the system that is neither one computer's own, nor on record for the ISO of every
        edition that reads the list, nor a package's with a reason that says from where."""
        table = [(edition, path.replace("/**", "/*"))
                 for edition, _where, _change, path, _reason in rows("expected-files.tsv")]
        table += [(edition, path.removesuffix("/*")) for edition, path in table if path.endswith("/*")]
        out = []
        for name, patterns in lists.items():
            # The common list is read for both editions, so its file must be on record for both.
            on = [[path for edition, path in table if edition in ("both", each)]
                  for each in (EDITIONS if name == "both" else (name,))]
            for pattern, reason in patterns.items():
                if not pattern.startswith("files:/") or pattern in OWN:
                    continue
                path = pattern.removeprefix("files:/").removesuffix("/*")
                if all(any(fnmatch.fnmatchcase(path, one) for one in paths) for paths in on):
                    continue
                if not re.search(r"#[0-9]{3}|^2[cd] [0-9]+: |App Center's package|of the package caramos-|"
                                 "compiled from it anew|written by the installation", reason):
                    out.append(f"{name}: {pattern}")
        return out

    def test_every_file_of_the_system_is_on_record_for_the_iso(self) -> None:
        """What is neither one computer's own nor in expected-files.tsv belongs to a package, and its reason says from where."""
        self.assertEqual(self.off_record(self.lists()), [])

    def test_a_file_on_record_for_one_edition_only_is_found_in_the_common_list(self) -> None:
        xfce_only = next(path for edition, _where, _change, path, _reason in rows("expected-files.tsv")
                         if edition == "xfce" and "*" not in path)
        mutant = {f"files:/{xfce_only}": "only Xfce's"}
        self.assertEqual(self.off_record({"xfce": mutant}), [])
        self.assertEqual(self.off_record({"both": mutant}), [f"both: files:/{xfce_only}"])

    def test_no_rule_stands_in_two_lists_that_are_joined(self) -> None:
        for edition in EDITIONS:
            seen: list[str] = []
            for name in ("2c", f"2c-{edition}", "2d", f"2d-{edition}", "2e", f"2e-{edition}"):
                seen += rules(name)
            self.assertEqual(sorted({pattern for pattern in seen if seen.count(pattern) > 1}), [], edition)


if __name__ == "__main__":
    unittest.main()
