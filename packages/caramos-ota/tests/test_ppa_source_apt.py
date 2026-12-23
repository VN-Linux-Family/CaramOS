"""The button that turns the CaramOS update source on, judged by the real apt (plan 4b Task 9, review I1): after
ppa_source.enable() apt can still read every archive, and it reads the CaramOS PPA whenever enable() says so. Without
root and without network: apt-get only lists what it would read, from a private folder.

Runs with CARAMOS_REAL_APT=1 (.github/workflows/apt-repair.yml); test_ppa_source.py has the same rules with a stand-in
for apt, for every pull request."""

from __future__ import annotations

import os
import subprocess
import unittest
from unittest import mock

from caramos_ota import handover, ppa_source
from test_ppa_source import KEYRING, OLD_KEY, OURS, SHIPPED, TEST_PPA, Root, stanza

UBUNTU = "http://archive.ubuntu.com/ubuntu"
OWN = "sources.list.d/caramos-ppa.sources"
GOOD = f"deb [signed-by={KEYRING}] {OURS} noble main\n"
OFF = stanza(OURS, "no")
ERROR = "error"


@unittest.skipUnless(os.environ.get("CARAMOS_REAL_APT") == "1", "CARAMOS_REAL_APT=1 runs the cases with the real apt")
class RealAptTests(unittest.TestCase):
    def computer(self, files: dict[str, str]) -> Root:
        root = Root(self)
        private = mock.patch.object(ppa_source, "PRIVATE", root.path)
        private.start()
        self.addCleanup(private.stop)
        root.write("sources.list.d/ubuntu.sources", f"Types: deb\nURIs: {UBUNTU}\nSuites: noble\nComponents: main\n"
                   "Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n")
        for name, text in files.items():
            root.write(name, text)
        return root

    def read_by_apt(self, root: Root) -> set[str] | None:
        """The addresses that apt would fetch from; None when it cannot read its sources. Asked here, not through the
        code under test."""

        folder = root.path / "etc/apt"
        result = subprocess.run(["apt-get", "-o", f"Dir::Etc::sourcelist={folder / 'sources.list'}", "-o",
                                 f"Dir::Etc::sourceparts={folder / 'sources.list.d'}", "indextargets",
                                 "--no-release-info", "--format", "$(REPO_URI)"], capture_output=True, text=True,
                                timeout=60, env=ppa_source.COMMAND_ENV, check=False)
        return {line.rstrip("/") for line in result.stdout.splitlines()} if result.returncode == 0 else None

    def click(self, root: Root) -> str:
        try:
            return ppa_source.enable(root.path)
        except ppa_source.SourceError:
            return ERROR

    def test_the_button_never_stops_apt(self) -> None:
        """Before the click apt reads the sources; before Task 9's fix round it could not after it, in the first eight
        cases."""

        source = f"deb-src [signed-by={OLD_KEY}] {OURS} noble main\n"
        for name, files, expected in (
                ("a line without a component", {"sources.list.d/x.list": f"#deb {OURS} noble\n"}, "written"),
                ("the same, a correct line follows",
                 {"sources.list.d/x.list": f"#deb {OURS} noble\n#{GOOD}"}, "enabled"),
                ("a line with a broken option", {"sources.list.d/x.list": f"#deb [foo] {OURS} noble main\n"}, "written"),
                ("a stanza without Suites", {"sources.list.d/x.sources": OFF.replace("Suites: noble\n", "")}, "written"),
                ("a stanza without Components",
                 {"sources.list.d/x.sources": OFF.replace("Components: main\n", "")}, "written"),
                ("our own file, and deb-src with another key", {OWN: OFF, "sources.list.d/x.list": source}, ERROR),
                ("deb-src without a key", {"sources.list.d/x.list": f"deb-src {OURS} noble main\n"}, ERROR),
                ("a stanza with a mirror and another key",
                 {"sources.list.d/x.sources": stanza(f"{OURS} http://mirror.example.org/x", keyring=OLD_KEY)},
                 "nothing"),
                ("a broken option beside the key, then a correct line",
                 {"sources.list.d/x.list": f"#deb [foo signed-by={KEYRING}] {OURS} noble main\n#{GOOD}"}, "enabled"),
                ("a broken option beside the key",
                 {"sources.list.d/x.list": f"#deb [foo signed-by={KEYRING}] {OURS} noble main\n"}, "written"),
                ("a stanza with a broken neighbour that is off too",
                 {"sources.list.d/x.sources": OFF + "\nEnabled: no\nURIs: x\n"}, None),
                ("the package's file, gone", {}, "written"), ("the package's file, off", {OWN: OFF}, "enabled"),
                ("a commented line", {"sources.list": "#" + GOOD}, "enabled"),
                ("the test PPA is on", {"sources.list.d/t.sources": stanza(TEST_PPA)}, "written"),
                ("off in two places with two keys",
                 {OWN: OFF, "sources.list.d/x.sources": stanza(OURS, "no", keyring=OLD_KEY)}, "enabled")):
            with self.subTest(name=name):
                root = self.computer(files)
                before, read_before = root.snapshot(), self.read_by_apt(root)
                if expected is None:   # apt refuses it already: only that the click makes nothing worse
                    self.assertIsNone(read_before)
                    self.click(root)
                    continue
                self.assertIsNotNone(read_before, "the case is one where apt works before the click")
                self.assertEqual(expected, self.click(root))
                read = self.read_by_apt(root)
                self.assertIsNotNone(read, "apt can read its sources after the click")
                self.assertLessEqual(read_before, read)
                if expected in (ERROR, "nothing"):
                    self.assertEqual(before, root.snapshot())
                if expected != ERROR:
                    self.assertIn(OURS, read)
                    self.assertEqual(handover.ON, handover.source_state(root.path))
                    self.assertEqual("nothing", self.click(root))
                self.assertEqual([], [path for path in root.path.iterdir() if path.name.startswith("caramos-enable")])

    def test_refused_before_the_click(self) -> None:
        """Our own broken file is mended, and apt works again; another archive's broken file is no obstacle and stays;
        a change that would make things worse is not made."""

        commented = stanza(OURS).replace("Types", "# Types")
        root = self.computer({OWN: commented})
        self.assertIsNone(self.read_by_apt(root))
        self.assertEqual("written", self.click(root))
        self.assertEqual({UBUNTU, OURS}, self.read_by_apt(root))

        # A commented line in another file would work, and leave apt refusing our own file.
        root = self.computer({OWN: commented, "sources.list.d/x.list": "#" + GOOD})
        self.assertEqual("written", self.click(root))
        self.assertEqual({UBUNTU, OURS}, self.read_by_apt(root))

        for own, expected in (({OWN: OFF}, "enabled"), ({}, "written")):
            with self.subTest(expected=expected):
                root = self.computer({"sources.list.d/other.list": "deb http://other.example.org\n", **own})
                self.assertIsNone(self.read_by_apt(root))
                self.assertEqual(expected, self.click(root))
                self.assertEqual(b"deb http://other.example.org\n", (root.sources / "other.list").read_bytes())
                (root.sources / "other.list").unlink()   # the person mends it: everything works
                self.assertEqual({UBUNTU, OURS}, self.read_by_apt(root))

        root = self.computer({"sources.list.d/other.list": "deb http://other.example.org\n", OWN: OFF,
                              "sources.list.d/x.list": f"deb-src {OURS} noble main\n"})
        before = root.snapshot()
        self.assertEqual(ERROR, self.click(root))
        self.assertEqual(before, root.snapshot())

    def test_on_and_off_as_apt_reads_it(self) -> None:
        """ppa_source and handover.source_state() read the files as apt does (M2)."""

        own = stanza(OURS)
        for text in (own, OFF, own + " \nEnabled: no\n", own + "\t\nEnabled: no\n", own + "\nEnabled: no\n",
                     own + "Enabled:\n no\n", own + "Enabled:\n# why\n false\n", own + "Enabled: no\r\n",
                     own + "Enabled: no\nEnabled: yes\n", own + "Enabled: yes\nEnabled: no\n",
                     own + "Enabled: no # x\n", own + "Enabled : off\n", own + "# was\x0cEnabled: no\n",
                     f"\r\n{own}\r\n{stanza(UBUNTU, 'no')}"):
            for name in (OWN, "sources.list.d/caramos-ppa (copy).sources"):
                with self.subTest(text=text, name=name):
                    root = self.computer({name: text})
                    read = self.read_by_apt(root)
                    if read is None:
                        continue
                    self.assertEqual(OURS in read, handover.source_state(root.path) == handover.ON)
                    self.assertEqual(OURS in read, self.click(root) == "nothing")
                    self.assertIn(OURS, self.read_by_apt(root))

    def test_the_shipped_source(self) -> None:
        self.assertTrue(ppa_source.apt_reads(self.computer({OWN: SHIPPED.read_text(encoding="utf-8")}).path))


if __name__ == "__main__":
    unittest.main()
