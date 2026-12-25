"""The button that turns the CaramOS update source on again (plan 4b Task 9, H9): caramos_ota.ppa_source.enable(), its
program with administrator rights (usr/share/caramos-ota/source/caramos-enable-source-helper) and the daily check that
records a source that is gone. Every test works in a folder of its own: never /etc/apt of this computer."""

from __future__ import annotations

import ast
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import auto_update, cli, ppa_source, repo, state as state_module
from caramos_ota.constants import EXIT_REPO
from host_files import engine_of_this_series as setUpModule  # noqa: F401

ROOT = Path(__file__).parents[1]
SHIPPED = ROOT / "etc/apt/sources.list.d/caramos-ppa.sources"
HELPER = ROOT / "usr/share/caramos-ota/source/caramos-enable-source-helper"
OURS = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu"
TEST_PPA = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu"
KEYRING = "/usr/share/keyrings/caramos-archive-keyring.gpg"
OLD_KEY = "/etc/apt/keyrings/old.gpg"


def stanza(uri: str, enabled: str | None = None, *, keyring: str = KEYRING) -> str:
    text = f"Types: deb\nURIs: {uri}\nSuites: noble\nComponents: main\nSigned-By: {keyring}\n"
    return text + (f"Enabled: {enabled}\n" if enabled is not None else "")


class Root:
    """A computer's root in a temporary folder: the shipped copy and two keys in place, sources.list.d empty."""

    def __init__(self, case: unittest.TestCase) -> None:
        self.path = Path(tempfile.mkdtemp(prefix="ppa-source-"))
        case.addCleanup(shutil.rmtree, self.path, ignore_errors=True)
        self.sources = self.path / "etc/apt/sources.list.d"
        self.sources.mkdir(parents=True)
        shipped = self.path / ppa_source.SHIPPED
        shipped.parent.mkdir(parents=True)
        shutil.copyfile(SHIPPED, shipped)
        for key in (KEYRING, OLD_KEY):
            path = self.path / key.lstrip("/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"key")

    @property
    def target(self) -> Path:
        return self.path / ppa_source.TARGET

    def write(self, name: str, text: str, mode: int = 0o644) -> Path:
        path = self.path / "etc/apt" / name
        path.write_bytes(text.encode("utf-8"))
        os.chmod(path, mode)
        return path

    def snapshot(self) -> dict[str, bytes | str]:
        """Every entry under etc/: its bytes, or "-> target" for a link."""

        found: dict[str, bytes | str] = {}
        for path in sorted((self.path / "etc").rglob("*")):
            key = str(path.relative_to(self.path))
            if path.is_symlink():
                found[key] = "-> " + os.readlink(path)
            elif path.is_file():
                found[key] = path.read_bytes()
        return found


class FakeApt:
    """Stands for ppa_source.apt_accepts(): accepts every set of files but those that refuses(files) names, and keeps
    what it was asked. The real apt judges in test_ppa_source_apt.py (.github/workflows/apt-repair.yml)."""

    def __init__(self, case: unittest.TestCase) -> None:
        self.refuses = lambda files: False
        self.asked: list[dict[str, bytes]] = []
        patch = mock.patch.object(ppa_source, "apt_accepts", self)
        patch.start()
        case.addCleanup(patch.stop)

    def __call__(self, files) -> bool:
        self.asked.append(dict(files))
        return not self.refuses(files)


class EnableTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Root(self)
        self.apt = FakeApt(self)

    def test_the_shipped_copy_is_the_package_source(self) -> None:
        """debian/rules copies etc/apt/sources.list.d/caramos-ppa.sources there; the helper writes that copy back."""

        rules = (ROOT / "debian/rules").read_text(encoding="utf-8")
        self.assertIn("install -D -m 0644 etc/apt/sources.list.d/caramos-ppa.sources "
                      "debian/caramos-ota/usr/share/caramos-ota/source/caramos-ppa.sources", rules)
        self.assertEqual(Path("usr/share/caramos-ota/source/caramos-ppa.sources"), ppa_source.SHIPPED)
        self.assertEqual(Path("etc/apt/sources.list.d/caramos-ppa.sources"), ppa_source.TARGET)
        # Without it Mint's Software Sources shows the source switched off (F3 of phase 3), though apt reads it.
        self.assertIn("\nEnabled: yes\n", SHIPPED.read_text(encoding="utf-8"))
        self.assertIn(f"URIs: {OURS}\n", SHIPPED.read_text(encoding="utf-8"))
        self.assertTrue(os.access(ROOT / "debian/rules", os.X_OK))   # dpkg-buildpackage runs it

    def test_enable(self) -> None:
        """Enabled: no becomes yes in the stanza of the CaramOS PPA, and nowhere else; the rest of every file stays
        byte for byte."""

        mixed = (f"# Written by hand\n{stanza(TEST_PPA, 'no')}\n{stanza(OURS, 'no')}# a comment inside\n"
                 "\n" + stanza("http://archive.example.org/ubuntu", "no"))
        self.root.write("sources.list.d/caramos-ppa.sources", mixed, 0o640)
        other = self.root.write("sources.list.d/other.sources", stanza("http://mirror.example.org/x", "no"))
        before = self.root.snapshot()

        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))

        expected = mixed.replace(stanza(OURS, "no"), stanza(OURS, "yes"))
        self.assertNotEqual(expected, mixed)
        self.assertEqual(expected.encode(), self.root.target.read_bytes())
        self.assertEqual(before[str(other.relative_to(self.root.path))], other.read_bytes())
        self.assertEqual(0o640, self.root.target.stat().st_mode & 0o7777)
        self.assertEqual(sorted(before), sorted(self.root.snapshot()))   # no file more, none less
        # Again: nothing left to do, and nothing is written.
        after = self.root.snapshot()
        self.assertEqual(ppa_source.NOTHING, ppa_source.enable(self.root.path))
        self.assertEqual(after, self.root.snapshot())

    def test_the_value_keeps_its_place(self) -> None:
        """Any of apt's words for no, in any case, with spaces around: only the value changes."""

        for word in ("no", "No", "false", "off", "without", "disable", "0"):
            with self.subTest(word=word):
                text = stanza(OURS).replace("Types: deb\n", f"Types: deb\nEnabled:   {word}  \n")
                self.root.write("sources.list.d/caramos-ppa.sources", text)
                self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
                self.assertEqual(text.replace(f"Enabled:   {word}  \n", "Enabled:   yes  \n").encode(),
                                 self.root.target.read_bytes())

    def test_the_address_as_a_whole(self) -> None:
        """The test PPA's address begins with the CaramOS PPA's: switched off, it stays off, and the shipped source is
        written beside it."""

        test_file = self.root.write("sources.list.d/vietnamlinuxfamily-ubuntu-caram-os-test-noble.sources",
                                    stanza(TEST_PPA, "no"))
        lines = self.root.write("sources.list", f"# deb {TEST_PPA} noble main\n"
                                "#deb https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os2/ubuntu noble main\n")
        before = self.root.snapshot()

        self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))

        self.assertEqual(before[str(test_file.relative_to(self.root.path))], test_file.read_bytes())
        self.assertEqual(before[str(lines.relative_to(self.root.path))], lines.read_bytes())
        self.assertEqual(SHIPPED.read_bytes(), self.root.target.read_bytes())
        self.assertEqual(0o644, self.root.target.stat().st_mode & 0o7777)

    def test_a_trial_version_turns_the_test_ppa_on(self) -> None:
        """On a trial version (caramos_ota.trial) the test PPA is the source that the Update Center counts
        (handover.source_state): the button turns it on, and the shipped copy, which names it, is no other archive."""

        (self.root.path / "usr/share/caramos-ota/trial").write_text("2.0.0~test1\n", encoding="utf-8")
        trial_copy = SHIPPED.read_text(encoding="utf-8").replace(OURS, TEST_PPA)
        (self.root.path / ppa_source.SHIPPED).write_text(trial_copy, encoding="utf-8")
        self.root.write("sources.list.d/caramos-ppa.sources", stanza(TEST_PPA, "no"))
        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        self.assertEqual(stanza(TEST_PPA, "yes").encode(), self.root.target.read_bytes())
        self.assertEqual(ppa_source.NOTHING, ppa_source.enable(self.root.path))

        self.root.write("sources.list.d/caramos-ppa.sources", f"# deb {TEST_PPA} noble main\n")
        self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
        self.assertEqual(trial_copy.encode(), self.root.target.read_bytes())

        self.root.target.unlink()
        self.root.write("sources.list.d/caramos-ppa.sources.disabled", stanza(TEST_PPA, "no"))
        self.root.write("sources.list.d/mine.list", f"deb {TEST_PPA} noble main\n")
        self.assertEqual(ppa_source.NOTHING, ppa_source.enable(self.root.path), "on already")

    def test_a_commented_line(self) -> None:
        """#deb becomes deb on the line of the CaramOS PPA; deb-src, the test PPA and other lines stay as they are."""

        text = (f"deb http://archive.ubuntu.com/ubuntu noble main\n"
                f"# deb [signed-by={KEYRING}] {OURS} noble main\n"
                f"#deb-src {OURS} noble main\n"
                f"# deb {TEST_PPA} noble main\n"
                f"#deb http://archive.example.org/ubuntu noble main\n")
        path = self.root.write("sources.list.d/caramos.list", text, 0o600)
        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        expected = text.replace(f"# deb [signed-by={KEYRING}] {OURS}", f"deb [signed-by={KEYRING}] {OURS}")
        self.assertEqual(expected.encode(), path.read_bytes())
        self.assertEqual(0o600, path.stat().st_mode & 0o7777)
        self.assertFalse(self.root.target.exists())
        # sources.list itself is read the same way.
        self.root.write("sources.list.d/caramos.list", "")
        line = f"deb [ arch=amd64 Signed-By={KEYRING} ] {OURS} noble main"
        self.root.write("sources.list", f"##  {line}\n \t# {line} # was on\n")
        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        # The first line only: twice the same source is one too many.
        self.assertEqual(f"{line}\n \t# {line} # was on\n".encode(),
                         (self.root.path / "etc/apt/sources.list").read_bytes())

    def test_one_source_not_two(self) -> None:
        """The PPA switched off in several places: one comes on, the package's own file before others. Two enabled
        entries with different keys (Signed-By) stop apt for every archive ("Conflicting values set for option
        Signed-By")."""

        line = f"# deb [signed-by=/etc/apt/keyrings/old.gpg] {OURS} noble main\n"
        old_list = self.root.write("sources.list.d/a-old.list", line)
        other = self.root.write("sources.list.d/a.sources", stanza(OURS, "no", keyring="/etc/apt/keyrings/old.gpg"))
        self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no") + "\n" + stanza(OURS, "no"))
        before = self.root.snapshot()
        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        self.assertEqual((stanza(OURS, "yes") + "\n" + stanza(OURS, "no")).encode(), self.root.target.read_bytes())
        self.assertEqual(line.encode(), old_list.read_bytes())
        self.assertEqual(before[str(other.relative_to(self.root.path))], other.read_bytes())

        # Without the package's file: a deb822 file before a commented line.
        self.root.target.unlink()
        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        self.assertIn(b"Enabled: yes", other.read_bytes())
        self.assertEqual(line.encode(), old_list.read_bytes())
        self.assertFalse(self.root.target.exists())

    def test_one_that_is_on_is_enough(self) -> None:
        """Another entry that is switched off stays off, wherever it stands."""

        self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"))
        self.root.write("sources.list.d/z.list", f"deb [signed-by={KEYRING}] {OURS} noble main\n")
        before = self.root.snapshot()
        self.assertEqual(ppa_source.NOTHING, ppa_source.enable(self.root.path))
        self.assertEqual(before, self.root.snapshot())

    def test_only_a_line_feed_ends_a_line(self) -> None:
        """As apt reads it: a form feed or a Unicode line separator inside a comment starts no line of its own."""

        text = stanza(OURS).replace("Types: deb\n", "Types: deb\n# was\u2028Enabled: no\x0cEnabled: no\n")
        self.root.write("sources.list.d/caramos-ppa.sources", text)
        self.assertEqual(ppa_source.NOTHING, ppa_source.enable(self.root.path))
        self.assertEqual(text.encode(), self.root.target.read_bytes())

    def test_a_renamed_file_or_none(self) -> None:
        """A file renamed .disabled (apt does not read it) or no file at all: the shipped file is written, and the
        renamed one stays."""

        renamed = self.root.write("sources.list.d/caramos-ppa.sources.disabled", stanza(OURS))
        self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
        self.assertEqual(SHIPPED.read_bytes(), self.root.target.read_bytes())
        self.assertEqual(stanza(OURS).encode(), renamed.read_bytes())

        renamed.unlink()
        self.root.target.unlink()
        self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
        self.assertEqual(SHIPPED.read_bytes(), self.root.target.read_bytes())
        self.assertEqual(["caramos-ppa.sources"], sorted(path.name for path in self.root.sources.iterdir()))

        # No sources.list.d at all: made as apt's own, whatever the umask.
        shutil.rmtree(self.root.sources)
        umask = os.umask(0o077)
        try:
            self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
        finally:
            os.umask(umask)
        self.assertEqual(SHIPPED.read_bytes(), self.root.target.read_bytes())
        self.assertEqual(0o755, self.root.sources.stat().st_mode & 0o7777)

    def test_already_on(self) -> None:
        for name, text in (("caramos-ppa.sources", stanza(OURS)), ("caramos-ppa.sources", stanza(OURS, "yes")),
                           ("old.list", f"deb [signed-by={KEYRING}] {OURS}/ noble main\n")):
            with self.subTest(name=name, text=text):
                for path in self.root.sources.iterdir():
                    path.unlink()
                self.root.write(f"sources.list.d/{name}", text)
                before = self.root.snapshot()
                self.assertEqual(ppa_source.NOTHING, ppa_source.enable(self.root.path))
                self.assertEqual(before, self.root.snapshot())

    def test_a_link_is_replaced_not_followed(self) -> None:
        outside = self.root.path / "outside.sources"
        outside.write_text(stanza(OURS, "no"), encoding="utf-8")
        self.root.target.symlink_to(outside)
        self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
        self.assertFalse(self.root.target.is_symlink())
        self.assertEqual(SHIPPED.read_bytes(), self.root.target.read_bytes())
        self.assertEqual(stanza(OURS, "no"), outside.read_text(encoding="utf-8"))

        # A link under another name is not edited through either; apt reads it, so it counts when it is on.
        self.root.target.unlink()
        linked = self.root.sources / "linked.list"
        linked.symlink_to(outside)
        self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
        self.assertTrue(linked.is_symlink())
        self.assertEqual(stanza(OURS, "no"), outside.read_text(encoding="utf-8"))
        self.root.target.unlink()
        linked.unlink()
        (self.root.sources / "linked.sources").symlink_to(outside)
        outside.write_text(stanza(OURS), encoding="utf-8")
        self.assertEqual(ppa_source.NOTHING, ppa_source.enable(self.root.path))
        self.assertFalse(self.root.target.exists())

    def test_a_link_to_a_file_with_another_archive_stays(self) -> None:
        """Re-review of Task 9: the link in the package's place is replaced, so apt would no longer read another archive
        that the file it points to names. Refused as for a file there; nothing changes."""

        outside = self.root.path / "outside.sources"
        outside.write_text(stanza(OURS, "no") + "\n" + stanza("http://archive.example.org/ubuntu"), encoding="utf-8")
        self.root.target.symlink_to(outside)
        before = self.root.snapshot()
        with self.assertRaises(ppa_source.SourceError):
            ppa_source.enable(self.root.path)
        self.assertEqual(before, self.root.snapshot())
        self.assertEqual(stanza(OURS, "no") + "\n" + stanza("http://archive.example.org/ubuntu"),
                         outside.read_text(encoding="utf-8"))
        # A link that points nowhere, or to a folder, is still replaced.
        for make in (lambda: None, lambda: (self.root.path / "folder").mkdir()):
            self.root.target.unlink()
            make()
            self.root.target.symlink_to(self.root.path / ("folder" if (self.root.path / "folder").exists() else "gone"))
            self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
            self.assertFalse(self.root.target.is_symlink())

    def test_a_stanza_with_other_addresses_too(self) -> None:
        """A stanza that names another archive besides the CaramOS PPA is not switched on (that would switch the other
        on too): the shipped file is written instead, when its place holds nothing else."""

        text = stanza(f"{OURS} http://archive.example.org/ubuntu", "no")
        path = self.root.write("sources.list.d/both.sources", text)
        self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
        self.assertEqual(text.encode(), path.read_bytes())

    def test_what_is_ours_in_its_place_is_replaced(self) -> None:
        """The file at the shipped place names only the CaramOS PPA, in a way that is not on (commented out, deb-src
        only): it is the package's own, and becomes the shipped one again."""

        for text in ("".join("# " + line + "\n" for line in stanza(OURS).splitlines()),
                     stanza(OURS).replace("Types: deb", "Types: deb-src"), ""):
            with self.subTest(text=text):
                self.root.write("sources.list.d/caramos-ppa.sources", text)
                self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
                self.assertEqual(SHIPPED.read_bytes(), self.root.target.read_bytes())

    def test_other_sources_in_its_place_stay(self) -> None:
        """When in doubt the computer stays as it is: the file at the shipped place names another archive and the PPA
        is not on → an error, nothing written."""

        for text in (stanza(TEST_PPA), stanza(TEST_PPA, "no") + "\n" + stanza(OURS).replace("Types: deb", "Types: x"),
                     f"# deb http://archive.example.org/ubuntu noble main\n"):
            with self.subTest(text=text):
                self.root.write("sources.list.d/caramos-ppa.sources", text)
                before = self.root.snapshot()
                with self.assertRaises(ppa_source.SourceError):
                    ppa_source.enable(self.root.path)
                self.assertEqual(before, self.root.snapshot())

    def test_no_address_in_the_error(self) -> None:
        """The error goes into the log, which a request for help carries: the address of a private archive can hold
        a name and a password."""

        self.root.write("sources.list.d/caramos-ppa.sources", stanza("https://name:secret@private.example.org/x"))
        with self.assertRaises(ppa_source.SourceError) as caught:
            ppa_source.enable(self.root.path)
        self.assertNotIn("secret", str(caught.exception))
        self.assertNotIn("private.example.org", str(caught.exception))

    def test_a_name_apt_does_not_read(self) -> None:
        """apt skips a file whose name has other characters than letters, digits, _ . and -: a copy made in the file
        manager neither counts nor is edited."""

        for enabled in ("no", None):
            with self.subTest(enabled=enabled):
                copy = self.root.write("sources.list.d/caramos-ppa (copy).sources", stanza(OURS, enabled))
                self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
                self.assertEqual(stanza(OURS, enabled).encode(), copy.read_bytes())
                self.assertEqual(SHIPPED.read_bytes(), self.root.target.read_bytes())
                self.root.target.unlink()

    def test_a_folder_in_its_place(self) -> None:
        self.root.target.mkdir()
        with self.assertRaises(ppa_source.SourceError):
            ppa_source.enable(self.root.path)
        self.assertEqual([], list(self.root.target.iterdir()))

    def test_without_the_shipped_copy(self) -> None:
        (self.root.path / ppa_source.SHIPPED).unlink()
        with self.assertRaises(ppa_source.SourceError):
            ppa_source.enable(self.root.path)
        self.assertFalse(self.root.target.exists())

    def test_bytes_that_are_not_utf8_stay(self) -> None:
        text = b"# caf\xe9\n" + stanza(OURS, "no").encode() + b"\n# \xff\xfe\n"
        path = self.root.target
        path.write_bytes(text)
        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        self.assertEqual(text.replace(b"Enabled: no", b"Enabled: yes"), path.read_bytes())

    def test_a_failed_write_leaves_the_file(self) -> None:
        path = self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"))
        with mock.patch.object(ppa_source.os, "replace", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(OSError):
                ppa_source.enable(self.root.path)
        self.assertEqual(stanza(OURS, "no").encode(), path.read_bytes())
        self.assertEqual(["caramos-ppa.sources"], sorted(item.name for item in self.root.sources.iterdir()))

    # I1: apt judges before anything is written.

    def test_apt_judges_before_anything_is_written(self) -> None:
        """apt is asked about every file it reads, with the new text in place, while the computer is as it was."""

        self.root.write("sources.list", "deb http://archive.example.org/ubuntu noble main\n")
        self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"))
        self.root.write("sources.list.d/a copy.list", "deb x\n")   # apt does not read it
        before = self.root.snapshot()
        seen = []
        self.apt.refuses = lambda files: seen.append(self.root.snapshot()) or False
        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        self.assertEqual([before], seen)
        self.assertEqual({"sources.list": b"deb http://archive.example.org/ubuntu noble main\n",
                          "sources.list.d/caramos-ppa.sources": stanza(OURS, "yes").encode()}, self.apt.asked[0])

    def test_the_names_apt_reads(self) -> None:
        """apt 2.8 reads a name with a colon, even one that begins with it, and skips names with ~ or +, or beginning
        with a dot (tried with apt-get update --print-uris in a private folder): apt judges exactly those it reads."""

        self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"))
        for name in ("a:b.list", ":lead.list", "c:d.sources", "x~y.list", "a+b.list", ".hidden.list"):
            self.root.write(f"sources.list.d/{name}", f"deb http://{name}.example.org/ubuntu noble main\n")
        self.apt.refuses = lambda files: False
        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        self.assertEqual(["sources.list.d/:lead.list", "sources.list.d/a:b.list", "sources.list.d/c:d.sources",
                          "sources.list.d/caramos-ppa.sources"], sorted(self.apt.asked[0]))

    def test_what_apt_refuses_is_skipped(self) -> None:
        """The next commented line, the next stanza, the next file, then the shipped copy."""

        bad, good = (f"deb [{option}signed-by={KEYRING}] {OURS} noble main\n" for option in ("foo ", ""))
        stanzas = [stanza(OURS, "no").replace("Types", f"X-Number: {number}\nTypes") for number in (1, 2)]
        lists = self.root.write("sources.list.d/a.list", "#" + bad + "#" + good)
        deb822 = self.root.write("sources.list.d/b.sources", "\n".join(stanzas))
        before = self.root.snapshot()
        text = deb822.read_bytes()

        refused = []

        def first(count: int):
            refused.clear()

            def refuses(files) -> bool:
                refused.append(files)
                return len(refused) <= count
            return refuses

        for count, path, expected in ((0, deb822, "\n".join((stanzas[0].replace("Enabled: no", "Enabled: yes"), stanzas[1]))),
                                      (1, deb822, "\n".join((stanzas[0], stanzas[1].replace("Enabled: no", "Enabled: yes")))),
                                      (2, lists, bad + "#" + good), (3, lists, "#" + bad + good)):
            with self.subTest(count=count):
                self.apt.refuses = first(count)
                self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
                self.assertEqual(expected.encode(), path.read_bytes())
                lists.write_bytes(("#" + bad + "#" + good).encode())
                deb822.write_bytes(text)
                self.assertEqual(before, self.root.snapshot())
        self.apt.refuses = first(4)
        self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
        self.assertEqual(SHIPPED.read_bytes(), self.root.target.read_bytes())

    def test_when_apt_refuses_everything_nothing_changes(self) -> None:
        self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"))
        self.root.write("sources.list.d/x.list", f"deb-src [signed-by=/other.gpg] {OURS} noble main\n")
        before = self.root.snapshot()
        self.apt.refuses = lambda files: files["sources.list.d/caramos-ppa.sources"] != stanza(OURS, "no").encode()
        with self.assertRaises(ppa_source.SourceError) as caught:
            ppa_source.enable(self.root.path)
        self.assertEqual(before, self.root.snapshot())
        self.assertNotIn("other.gpg", str(caught.exception))

    def test_refused_already_and_our_own_file_is_the_reason(self) -> None:
        """apt refuses our file as it is (its Types: line commented out): the shipped one mends it. An entry that apt
        would take in another file does not come first: apt would go on refusing everything."""

        broken = stanza(OURS).replace("Types", "# Types")
        self.root.write("sources.list.d/caramos-ppa.sources", broken)
        other = self.root.write("sources.list.d/x.list", f"# deb [signed-by={KEYRING}] {OURS} noble main\n")
        self.apt.refuses = lambda files: files.get("sources.list.d/caramos-ppa.sources") == broken.encode()
        self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
        self.assertEqual(SHIPPED.read_bytes(), self.root.target.read_bytes())
        self.assertTrue(other.read_bytes().startswith(b"# deb"))

    def test_refused_already_because_of_another_file(self) -> None:
        """No new obstacle: the source comes on when apt takes it together with the files that name the PPA; and when
        apt does not, nothing changes, as it would be worse than before."""

        other = self.root.write("sources.list.d/other.list", "deb broken\n")
        self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"))
        self.root.write("sources.list.d/x.list", f"deb-src {OURS} noble main\n")
        before = self.root.snapshot()
        self.apt.refuses = lambda files: "sources.list.d/other.list" in files or (
            b"Enabled: no" not in files["sources.list.d/caramos-ppa.sources"])
        with self.assertRaises(ppa_source.SourceError):
            ppa_source.enable(self.root.path)
        self.assertEqual(before, self.root.snapshot())

        self.apt.refuses = lambda files: "sources.list.d/other.list" in files
        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        self.assertEqual(stanza(OURS, "yes").encode(), self.root.target.read_bytes())
        self.assertEqual(b"deb broken\n", other.read_bytes())
        self.assertFalse(ppa_source.apt_reads(self.root.path))

    def test_apt_that_works_is_never_risked(self) -> None:
        """The smaller question (only the files that name the PPA) counts only where apt refuses the files already."""

        self.root.write("sources.list.d/other.list", "deb http://archive.example.org/ubuntu noble main\n")
        self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"))
        before = self.root.snapshot()
        self.apt.refuses = lambda files: "sources.list.d/other.list" in files and (
            files["sources.list.d/caramos-ppa.sources"] != stanza(OURS, "no").encode())
        with self.assertRaises(ppa_source.SourceError):
            ppa_source.enable(self.root.path)
        self.assertEqual(before, self.root.snapshot())

    # What may come on.

    def test_an_entry_that_cannot_work_stays_off(self) -> None:
        """M1: another suite, or a key that is not there: updates would still not come, and the next click would say
        that all is well. The shipped source is written instead."""

        for text in (stanza(OURS, "no", keyring="/other.gpg"), stanza(OURS, "no").replace("noble", "jammy"),
                     stanza(OURS, "no").replace("Suites: noble\n", ""),
                     stanza(OURS, "no").replace("Components: main\n", ""),
                     stanza(OURS, "no").replace(f"Signed-By: {KEYRING}\n", "")):
            with self.subTest(text=text):
                path = self.root.write("sources.list.d/x.sources", text)
                self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
                self.assertEqual(text.encode(), path.read_bytes())
                self.assertEqual(SHIPPED.read_bytes(), self.root.target.read_bytes())
                self.root.target.unlink()
                path.unlink()
        for line in (f"#deb {OURS} noble\n", f"#deb [signed-by={KEYRING}] {OURS} noble\n", f"#deb {OURS} noble main\n",
                     f"#deb [foo] {OURS} noble main\n", f"#deb [signed-by=/other.gpg] {OURS} noble main\n",
                     f"#deb [signed-by={KEYRING}] {OURS} jammy main\n",
                     f"#deb [signed-by={KEYRING}] {OURS} noble # main\n"):
            with self.subTest(line=line):
                path = self.root.write("sources.list.d/x.list", line)
                self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
                self.assertEqual(line.encode(), path.read_bytes())
                self.root.target.unlink()
                path.unlink()

    def test_an_entry_for_another_architecture_stays_off(self) -> None:
        """Re-review of Task 9: an entry that apt reads for other architectures only would come on and bring nothing
        (the PPA builds amd64 and all), and the next click would say that all is well. The shipped source is written.
        apt reads commas as well as spaces between the architectures of a deb822 field."""

        for text in (stanza(OURS, "no") + "Architectures: arm64\n", stanza(OURS, "no") + "Architectures: i386 arm64\n",
                     stanza(OURS, "no") + "Architectures: arm64,i386\n",
                     stanza(OURS, "no") + "Architectures-Remove: amd64\n",
                     stanza(OURS, "no") + "Architectures-Remove: i386,amd64\n"):
            with self.subTest(text=text):
                path = self.root.write("sources.list.d/x.sources", text)
                self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
                self.assertEqual(text.encode(), path.read_bytes())
                self.root.target.unlink()
                path.unlink()
        for line in (f"#deb [arch=arm64 signed-by={KEYRING}] {OURS} noble main\n",
                     f"#deb [arch=i386,arm64 signed-by={KEYRING}] {OURS} noble main\n",
                     f"#deb [arch-=amd64 signed-by={KEYRING}] {OURS} noble main\n"):
            with self.subTest(line=line):
                path = self.root.write("sources.list.d/x.list", line)
                self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))
                self.assertEqual(line.encode(), path.read_bytes())
                self.root.target.unlink()
                path.unlink()
        # amd64 among them, or only added to: it comes on.
        for text in (stanza(OURS, "no") + "Architectures: amd64\n", stanza(OURS, "no") + "Architectures: i386 amd64\n",
                     stanza(OURS, "no") + "Architectures: i386,amd64\n",
                     stanza(OURS, "no") + "Architectures: i386, amd64\n",
                     stanza(OURS, "no") + "Architectures-Add: arm64\n"):
            with self.subTest(text=text):
                path = self.root.write("sources.list.d/x.sources", text)
                self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
                self.assertEqual(text.replace("Enabled: no", "Enabled: yes").encode(), path.read_bytes())
                path.unlink()
        for line in (f"deb [arch=amd64 signed-by={KEYRING}] {OURS} noble main\n",
                     f"deb [arch=i386,amd64 signed-by={KEYRING}] {OURS} noble main\n",
                     f"deb [arch+=arm64 signed-by={KEYRING}] {OURS} noble main\n"):
            with self.subTest(line=line):
                path = self.root.write("sources.list.d/x.list", "#" + line)
                self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
                self.assertEqual(line.encode(), path.read_bytes())
                path.unlink()

    def test_an_embedded_key_is_a_key(self) -> None:
        text = stanza(OURS, "no").replace(f"Signed-By: {KEYRING}\n", "Signed-By:\n -----BEGIN PGP PUBLIC KEY BLOCK-----"
                                          "\n .\n mQIN\n -----END PGP PUBLIC KEY BLOCK-----\n")
        path = self.root.write("sources.list.d/x.sources", text)
        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        self.assertEqual(text.replace("Enabled: no", "Enabled: yes").encode(), path.read_bytes())

    def test_stanzas_as_apt_splits_them(self) -> None:
        """M2 (apt 2.8.4): a line with only a space or a tab does not end a stanza, and a value may stand on the next
        line."""

        for ending, expected in ((" \nEnabled: no\n", " \nEnabled: yes\n"), ("\t\nEnabled: no\n", "\t\nEnabled: yes\n"),
                                 ("Enabled:\n no\n", "Enabled:\n yes\n"),
                                 ("Enabled:\n# why\n false\n", "Enabled:\n# why\n yes\n"),
                                 ("Enabled: no\r\n", "Enabled: yes\r\n"),
                                 ("Enabled: yes\nEnabled: no\n", "Enabled: yes\nEnabled: yes\n")):
            with self.subTest(ending=ending):
                self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS) + ending)
                self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
                self.assertEqual((stanza(OURS) + expected).encode(), self.root.target.read_bytes())
        # Windows line ends: an empty line is still one.
        text = stanza(OURS) + "\r\n" + stanza("http://archive.example.org/x", "no")
        self.root.write("sources.list.d/caramos-ppa.sources", text)
        self.assertEqual(ppa_source.NOTHING, ppa_source.enable(self.root.path))

    def test_an_enabled_stanza_with_a_mirror_counts_as_on(self) -> None:
        """apt reads the PPA from it (handover.source_state() says so too): a second entry could only conflict."""

        self.root.write("sources.list.d/both.sources", stanza(f"{OURS} http://mirror.example.org/x", keyring=OLD_KEY))
        before = self.root.snapshot()
        self.assertEqual(ppa_source.NOTHING, ppa_source.enable(self.root.path))
        self.assertEqual(before, self.root.snapshot())

    def test_another_archive_without_slashes_stays(self) -> None:
        """M3: file:, copy: and cdrom: addresses have no "://"; commented out they count too."""

        for uris in ("file:/srv/mirror", "copy:/srv/mirror", "cdrom:[CaramOS]/", f"{OURS}\n file:/srv/mirror"):
            for prefix in ("", "# "):
                text = "".join(prefix + line + "\n" for line in stanza(uris).replace("Types: deb", "Types: deb-src")
                               .splitlines())
                with self.subTest(text=text):
                    self.root.write("sources.list.d/caramos-ppa.sources", text)
                    before = self.root.snapshot()
                    with self.assertRaises(ppa_source.SourceError):
                        ppa_source.enable(self.root.path)
                    self.assertEqual(before, self.root.snapshot())
        for text in ("#deb file:/srv/mirror noble main\n", "deb-src [trusted=yes] file:/srv/mirror ./\n"):
            with self.subTest(text=text):
                self.root.write("sources.list.d/caramos-ppa.sources", text)
                with self.assertRaises(ppa_source.SourceError):
                    ppa_source.enable(self.root.path)

    def test_an_address_in_a_remark_is_no_archive(self) -> None:
        """Only addresses that name an archive keep our own file from being replaced."""

        self.root.write("sources.list.d/caramos-ppa.sources",
                        "# Note: see https://wiki.example.org/caramos\n" + stanza(OURS).replace("Types", "# Types"))
        self.assertEqual(ppa_source.WRITTEN, ppa_source.enable(self.root.path))

    # Writing.

    def test_the_owner_stays(self) -> None:
        """M5: an edited file keeps its owner, given before it takes the old file's place."""

        path = self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"), 0o640)
        owner = path.stat()
        calls = mock.Mock()
        with mock.patch.object(ppa_source.os, "geteuid", return_value=owner.st_uid + 1), \
                mock.patch.object(ppa_source.os, "fchown", calls.fchown), \
                mock.patch.object(ppa_source.os, "replace", side_effect=os.replace) as replace:
            calls.attach_mock(replace, "replace")
            self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        self.assertEqual(["fchown", "replace"], [call[0] for call in calls.mock_calls])
        self.assertEqual((owner.st_uid, owner.st_gid), calls.fchown.call_args.args[1:])
        self.assertEqual(0o640, path.stat().st_mode & 0o7777)

    def test_two_helpers_at_once(self) -> None:
        """M4, M5: the new file has a name of its own, made exclusively: a second helper in the middle of the first
        neither deletes nor renames its half-written file, and what lies at a name of before is not followed."""

        victim = self.root.path / "victim"
        victim.write_bytes(b"untouched")
        path = self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"))
        planted = self.root.sources / ".caramos-ppa.sources.caramos-enable"
        planted.symlink_to(victim)
        real_open, real_replace, names = os.open, os.replace, []

        def opening(name, flags, *args, **kwargs):
            if flags & os.O_CREAT:
                self.assertTrue(flags & os.O_EXCL, "a new file is made exclusively")
            return real_open(name, flags, *args, **kwargs)

        def replacing(source, target):
            names.append(str(source))
            if len(names) == 1:
                self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
            real_replace(source, target)

        with mock.patch.object(os, "open", opening), mock.patch.object(ppa_source.os, "replace", replacing):
            self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        self.assertEqual(2, len(set(names)))
        self.assertTrue(all(Path(name).name.startswith(".") for name in names))   # apt skips it
        self.assertEqual(stanza(OURS, "yes").encode(), path.read_bytes())
        self.assertEqual(b"untouched", victim.read_bytes())
        self.assertEqual({path.name, planted.name}, {item.name for item in self.root.sources.iterdir()})


class AptJudgeTests(unittest.TestCase):
    """How ppa_source.apt_accepts() asks apt, with a program in apt-get's place."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        patch = mock.patch.object(ppa_source, "PRIVATE", self.folder)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_question(self) -> None:
        files = {"sources.list": b"main\n", "sources.list.d/x.sources": b"secret\xff\n"}
        seen = {}

        def run(args, **kwargs):
            options = dict(args[index + 1].split("=", 1) for index, word in enumerate(args) if word == "-o")
            main, parts = Path(options["Dir::Etc::sourcelist"]), Path(options["Dir::Etc::sourceparts"])
            private = next(self.folder.iterdir())
            self.assertEqual(0o700, private.stat().st_mode & 0o7777)
            self.assertTrue(main.is_relative_to(private) and parts.is_relative_to(private))
            seen.update(args=args, kwargs=kwargs, main=main.read_bytes(),
                        parts={path.name: path.read_bytes() for path in parts.iterdir()})
            return SimpleNamespace(returncode=0)

        with mock.patch.dict(os.environ, {"APT_CONFIG": "/home/x/apt.conf", "TMPDIR": "/home/x"}), \
                mock.patch.object(ppa_source.subprocess, "run", run):
            self.assertTrue(ppa_source.apt_accepts(files))
        self.assertEqual(("/usr/bin/apt-get", "indextargets"), (seen["args"][0], seen["args"][-1]))
        self.assertEqual((b"main\n", {"x.sources": b"secret\xff\n"}), (seen["main"], seen["parts"]))
        self.assertEqual({"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}, seen["kwargs"]["env"])
        self.assertGreater(seen["kwargs"]["timeout"], 0)
        # apt's words can hold an address with a password: nobody reads them.
        for stream in ("stdin", "stdout", "stderr"):
            self.assertIs(subprocess.DEVNULL, seen["kwargs"][stream])
        self.assertEqual([], list(self.folder.iterdir()))

    def test_the_answer(self) -> None:
        with mock.patch.object(ppa_source.subprocess, "run", return_value=SimpleNamespace(returncode=100)):
            self.assertFalse(ppa_source.apt_accepts({}))
        # No answer is no "yes" and no "no": the computer stays as it is.
        for answer in ({"return_value": SimpleNamespace(returncode=-9)}, {"side_effect": OSError(2, "apt-get")},
                       {"side_effect": subprocess.TimeoutExpired("apt-get", 1)}):
            with self.subTest(answer=answer), mock.patch.object(ppa_source.subprocess, "run", **answer):
                with self.assertRaises(ppa_source.SourceError):
                    ppa_source.apt_accepts({})
        self.assertEqual([], list(self.folder.iterdir()))


def load_helper():
    loader = importlib.machinery.SourceFileLoader("caramos_enable_source_helper", str(HELPER))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class HelperTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Root(self)
        self.apt = FakeApt(self)

    def systemctl(self, sub_state: str = "dead", code: int = 0):
        """run(): systemctl show answers sub_state, start and restart end with code."""

        return mock.Mock(side_effect=lambda args, **_kwargs: SimpleNamespace(
            returncode=0 if "show" in args else code, stdout=f"{sub_state}\n" if "show" in args else None))

    def test_the_helper_takes_nothing(self) -> None:
        """With any argument it ends with an error and changes nothing; it reads no environment variable of the
        caller."""

        self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"))
        before = self.root.snapshot()
        helper = load_helper()
        for argv in (["x"], ["--root", "/tmp"], [""], ["on"]):
            with self.subTest(argv=argv):
                run = mock.Mock()
                with mock.patch("sys.stderr"):
                    self.assertEqual(2, helper.main(argv, root=self.root.path, run=run))
                run.assert_not_called()
                self.assertEqual(before, self.root.snapshot())
        # As a program, with the interpreter of its first line: an argument ends it before anything is read.
        self.assertEqual("#!/usr/bin/python3 -I", HELPER.read_text(encoding="utf-8").splitlines()[0])
        self.assertTrue(os.access(HELPER, os.X_OK))
        ended = subprocess.run([sys.executable, "-I", str(HELPER), "anything"], capture_output=True, text=True,
                               timeout=60, check=False)
        self.assertEqual(2, ended.returncode)
        self.assertIn("takes no arguments", ended.stderr)
        self.assertEqual(before, self.root.snapshot())
        # No environment variable anywhere in the helper or in what it imports of caramos-ota.
        for path in (HELPER, ROOT / "usr/lib/python3/dist-packages/caramos_ota/ppa_source.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            names = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
            names |= {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
            self.assertFalse({"environ", "getenv", "environb", "putenv"} & names, path)

    def ask(self, run) -> tuple[int, str, str]:
        """The helper's exit code, what it printed, what it logged."""

        helper = load_helper()
        with mock.patch.object(helper, "log_line") as log, mock.patch("builtins.print") as said:
            code = helper.main([], root=self.root.path, run=run)
        return code, " ".join(str(call.args[0]) for call in said.call_args_list), \
            "\n".join(call.args[0] for call in log.call_args_list)

    def test_it_enables_and_starts_the_check_without_waiting(self) -> None:
        self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"))
        run = self.systemctl()
        with mock.patch.dict(os.environ, {"PATH": "/home/somebody/bin", "SYSTEMD_UNIT_PATH": "/tmp/x"}):
            code, said, logged = self.ask(run)
        self.assertEqual((0, "enabled checking"), (code, said))
        self.assertEqual(stanza(OURS, "yes").encode(), self.root.target.read_bytes())
        self.assertEqual([["/usr/bin/systemctl", "show", "-p", "SubState", "--value", "caramos-ota-check.service"],
                          ["/usr/bin/systemctl", "start", "--no-block", "caramos-ota-check.service"]],
                         [call.args[0] for call in run.call_args_list])
        for call in run.call_args_list:
            self.assertEqual({"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}, call.kwargs["env"])
            self.assertIs(subprocess.DEVNULL, call.kwargs["stdin"])
            self.assertGreater(call.kwargs["timeout"], 0)
        self.assertIn("enabled", logged)

    def test_a_check_that_waits_for_its_next_try_runs_now(self) -> None:
        """I2: after EXIT_REPO the unit waits an hour (Restart=on-failure, RestartSec=1h), and systemd only queues a
        start then; a restart runs it. A check that runs now is never stopped."""

        for sub_state, verb in (("auto-restart", "restart"), ("auto-restart-queued", "restart"), ("start", "start"),
                                ("dead", "start"), ("failed", "start"), ("", "start")):
            with self.subTest(sub_state=sub_state):
                run = self.systemctl(sub_state)
                self.assertEqual((0, "checking"), (lambda answer: (answer[0], answer[1].split()[-1]))(self.ask(run)))
                self.assertEqual(["/usr/bin/systemctl", verb, "--no-block", "caramos-ota-check.service"],
                                 run.call_args.args[0])

    def test_apt_that_refuses_another_file_is_in_the_log(self) -> None:
        self.root.write("sources.list.d/other.list", "deb secret\n")
        self.apt.refuses = lambda files: "sources.list.d/other.list" in files
        code, _said, logged = self.ask(self.systemctl())
        self.assertEqual(0, code)
        self.assertIn("apt refuses", logged)
        self.assertNotIn("secret", logged)
        # apt also reads the lists it stored at the last update (/var/lib/apt/lists): one damaged refuses the same way.
        self.assertIn("/var/lib/apt/lists", logged)

    def test_an_error_starts_nothing(self) -> None:
        self.root.write("sources.list.d/caramos-ppa.sources", stanza(TEST_PPA))
        helper = load_helper()
        run = mock.Mock()
        with mock.patch.object(helper, "log_line") as log, mock.patch("sys.stderr"):
            self.assertEqual(1, helper.main([], root=self.root.path, run=run))
        run.assert_not_called()
        self.assertIn("caramos-ppa.sources", log.call_args.args[0])

    def test_a_check_that_does_not_start_is_no_failure(self) -> None:
        """The source is on: that is what the person asked for. The daily timer checks later all the same, and the
        helper says so, for the window not to promise a check."""

        for run in (mock.Mock(side_effect=OSError(2, "No such file")), self.systemctl(code=5)):
            with self.subTest(run=run):
                code, said, logged = self.ask(run)
                self.assertEqual((0, "later"), (code, said.split()[-1]))
                self.assertIn("did not start", logged)
            self.assertEqual(SHIPPED.read_bytes(), self.root.target.read_bytes())


class MissingSourceTests(unittest.TestCase):
    """H9: verify_repo() ends the daily check before any step could say that the source is gone."""

    UPDATE = {"release": "1.7.0", "migration_ids": ["20270101000000_x"], "packages": [{"name": "x"}]}

    def setUp(self) -> None:
        self.root = Root(self)
        state_dir = self.root.path / "var/lib/caramos-ota"
        state_dir.mkdir(parents=True)
        keyring = self.root.path / "keyring.gpg"
        keyring.write_bytes(b"key")
        for patch in (mock.patch.object(state_module, "STATE_DIR", state_dir),
                      mock.patch.object(state_module, "STATE_FILE", state_dir / "state.json"),
                      mock.patch.object(repo, "KEYRING_FILE", keyring),
                      mock.patch.object(repo, "SOURCES_LIST", self.root.path / "etc/apt/sources.list"),
                      mock.patch.object(repo, "SOURCES_DIR", self.root.sources)):
            patch.start()
            self.addCleanup(patch.stop)
        self.state_file = state_dir / "state.json"
        self.keyring = keyring

    def check(self, available) -> tuple[int, dict]:
        state = state_module.default_state()
        state["available_update"] = available
        self.state_file.write_text(json.dumps(state), encoding="utf-8")
        with mock.patch.object(cli, "require_root"), mock.patch.object(cli, "init_log"), \
                mock.patch.object(cli, "acquire_lock"), mock.patch.object(cli, "log_info"), \
                mock.patch.object(cli, "log_error"), mock.patch.object(repo, "log_error"), \
                mock.patch.object(cli, "detect_caramos", return_value=SimpleNamespace(version="1.6.0")), \
                mock.patch.object(cli, "banner"), mock.patch.object(cli.stats, "run_from_check"), \
                mock.patch.object(cli, "repair_unfinished", return_value=(False, {})), \
                mock.patch.object(cli, "apt_update", side_effect=AssertionError("apt_update")), \
                mock.patch("builtins.print"):
            with self.assertRaises(SystemExit) as stopped:
                cli.main(["--check"])
        return stopped.exception.code, json.loads(self.state_file.read_text(encoding="utf-8"))

    def test_a_missing_source_is_recorded(self) -> None:
        code, state = self.check(self.UPDATE)
        self.assertEqual(EXIT_REPO, code)
        last = state[auto_update.STATUS_KEY]
        self.assertEqual((auto_update.SKIPPED, auto_update.PPA_DISABLED, auto_update.update_key(self.UPDATE)),
                         (last["outcome"], last["reason"], last["update"]))
        self.assertEqual(self.UPDATE, state["available_update"])

    def test_nothing_waits_nothing_recorded(self) -> None:
        for available in (None, {"release": "1.7.0", "packages": []}):
            with self.subTest(available=available):
                code, state = self.check(available)
                self.assertEqual(EXIT_REPO, code)
                self.assertNotIn(auto_update.STATUS_KEY, state)

    def test_a_missing_keyring_is_no_switched_off_source(self) -> None:
        """Without the keyring verify_repo() stops first, and the button would not help: nothing recorded."""

        self.keyring.unlink()
        code, state = self.check(self.UPDATE)
        self.assertEqual(EXIT_REPO, code)
        self.assertNotIn(auto_update.STATUS_KEY, state)

    def test_a_source_that_is_there_is_not_recorded(self) -> None:
        """verify_repo() finds it (switched off too: the step says so, Task 1): the check goes on as today."""

        (self.root.sources / "caramos-ppa.sources").write_text(stanza(OURS, "no"), encoding="utf-8")
        state = state_module.default_state()
        state["available_update"] = self.UPDATE
        self.state_file.write_text(json.dumps(state), encoding="utf-8")
        with mock.patch.object(cli, "note_missing_source", wraps=cli.note_missing_source) as note, \
                mock.patch.object(auto_update, "record") as record:
            self.assertTrue(repo.ppa_listed())
            cli.note_missing_source(state)
        note.assert_called_once()
        record.assert_not_called()


class FakeWidget:
    """Enough of a GTK widget for the button's logic, without python3-gi or a display."""

    def __init__(self, **props) -> None:
        self.props = {"visible": True, "sensitive": True, **props}
        self.handlers: dict = {}
        self.children: list = []
        self.classes: list = []

    def connect(self, signal: str, callback) -> None:
        self.handlers[signal] = callback

    def append(self, child) -> None:
        self.children.append(child)

    def get_child(self) -> FakeWidget:
        """A button's label, whose look the button sets."""

        return self.__dict__.setdefault("child", FakeWidget())

    def add_css_class(self, name: str) -> None:
        self.classes.append(name)

    def __getattr__(self, name: str):
        if name.startswith("set_"):
            return lambda value: self.props.__setitem__(name[4:], value)
        raise AttributeError(name)


FAKE_GTK = SimpleNamespace(Button=FakeWidget, Box=FakeWidget, Label=FakeWidget,
                           Align=SimpleNamespace(CENTER="center", START="start", FILL="fill"),
                           Orientation=SimpleNamespace(VERTICAL="vertical", HORIZONTAL="horizontal"),
                           Justification=SimpleNamespace(CENTER="center"))


class ButtonTests(unittest.TestCase):
    """On the page of ppa-disabled: Bật lại nguồn cập nhật CaramOS / Turn the CaramOS update source on."""

    def setUp(self) -> None:
        from caramos_ota_notifier import auto_update as notifier, ui

        self.ui = ui
        self.notifier = notifier

    def actions(self, reason: str, on_enable_source, **kwargs) -> list:
        return self.ui._waiting_actions(FAKE_GTK, reason, "", on_enable_source=on_enable_source, **kwargs)

    def find(self, widgets, kind: str) -> list:
        found = []
        for widget in widgets:
            if kind in widget.props:
                found.append(widget)
            found += self.find(widget.children, kind)
        return found

    def test_the_button_is_there_for_a_source_switched_off_only(self) -> None:
        asked = []
        for reason in (auto_update.HELD, auto_update.DISK, auto_update.ROLLOUT, ""):
            with self.subTest(reason=reason):
                labels = [w.props["label"] for w in self.find(self.actions(reason, asked.append), "label")]
                self.assertNotIn("Turn the CaramOS update source on", labels)
        self.assertEqual([], self.actions(auto_update.PPA_DISABLED, None))
        for centred in (False, True):
            widgets = self.actions(auto_update.PPA_DISABLED, asked.append, centred=centred)
            buttons = [w for w in self.find(widgets, "label") if "clicked" in w.handlers]
            self.assertEqual(["Turn the CaramOS update source on"], [b.props["label"] for b in buttons])
            self.assertEqual("center" if centred else "start", widgets[0].props["halign"])

    LATER = ("The CaramOS update source is on again. The computer looks for updates at its next daily check.")
    ON = ("The CaramOS update source is on again. The computer is checking for updates now; you can close this window.")
    REFUSED = ("The update source is still off: it needs an administrator's password. Click the button to try again.")
    NO_WINDOW = ("The password window did not open. Log out and log in again, then click this button once more.")
    FAILED = ("The update source could not be turned on. Click Ask for help and we will sort it out with you.")
    FAILED_ALONE = "The update source could not be turned on. Please try again later."

    def click(self, answers: list[str], on_source_help=None):
        """The button's widgets after a click for each answer: (the box of them all, sentence, said, button, help or
        None)."""

        asked = []
        sentence = FakeWidget(label="off")
        widgets = self.actions(auto_update.PPA_DISABLED, asked.append, sentence=sentence, on_source_help=on_source_help)
        found = self.find(widgets, "label")
        button = next(w for w in found if w.props["label"] == "Turn the CaramOS update source on")
        said = next(w for w in found if "clicked" not in w.handlers)
        help_button = next((w for w in found if w.props["label"] == "Ask for help"), None)
        self.assertLess(found.index(said), found.index(button))   # under the sentence, above the button
        self.assertFalse(said.props["visible"])
        for answer in answers:
            button.handlers["clicked"](button)
            self.assertFalse(button.props["sensitive"])   # one password window at a time
            self.assertFalse(said.props["visible"])   # a new click clears the message
            self.assertFalse(help_button is not None and help_button.props["visible"])
            self.assertFalse(asked[-1](answer))   # once, as a GLib idle callback
        self.assertEqual(len(answers), len(asked))
        return widgets[0], sentence, said, button, help_button

    def test_on_again_takes_the_place_of_the_old_sentence(self) -> None:
        """I3: "is turned off" above "is on again" would be two sentences that contradict each other."""

        for answer, words in ((ppa_source.CHECKING, self.ON), (ppa_source.LATER, self.LATER)):
            with self.subTest(answer=answer):
                box, sentence, *_rest = self.click(["cancelled", answer], on_source_help=lambda: None)
                self.assertEqual(words, sentence.props["label"])
                self.assertFalse(box.props["visible"])

    def test_a_failure_is_said(self) -> None:
        """I4: the old sentence stays, as it is still true; under it what happened, and the button to try again."""

        asked_for_help = []
        for answer, words, helps in (("cancelled", self.REFUSED, False), ("no-agent", self.NO_WINDOW, False),
                                     ("failed", self.FAILED, True)):
            with self.subTest(answer=answer):
                box, sentence, said, button, help_button = self.click(
                    ["failed", answer], on_source_help=lambda: asked_for_help.append(1))
                self.assertTrue(box.props["visible"])
                self.assertEqual("off", sentence.props["label"])
                self.assertEqual((True, words), (said.props["visible"], said.props["label"]))
                self.assertEqual((True, True), (button.props["visible"], button.props["sensitive"]))
                self.assertEqual(helps, help_button.props["visible"])
                self.assertNotIn("error", said.classes)   # ordinary text, no red
        help_button.handlers["clicked"](help_button)
        self.assertEqual([1], asked_for_help)
        # Where help is not available.
        _box, _sentence, said, _button, help_button = self.click(["failed"])
        self.assertIsNone(help_button)
        self.assertEqual(self.FAILED_ALONE, said.props["label"])

    def test_the_pages_hand_it_on(self) -> None:
        source = (ROOT / "usr/lib/python3/dist-packages/caramos_ota_notifier/ui.py").read_text(encoding="utf-8")
        block = source.split("def _waiting_block", 1)[1].split("\ndef ", 1)[0]
        for word in ("on_enable_source=model.on_enable_source", "on_source_help=model.on_source_help",
                     "sentence=sentence"):
            self.assertIn(word, block)
        page = source.split("def build_result_page", 1)[1].split("\ndef ", 1)[0]
        for word in ("on_enable_source=on_enable_source", "on_source_help=on_source_help", "sentence=sentence"):
            self.assertIn(word, page)
        app = (ROOT / "usr/lib/python3/dist-packages/caramos_ota_notifier/app.py").read_text(encoding="utf-8")
        for method in ("auto_update_switch", "on_upgrade_done"):
            body = app.split(f"    def {method}", 1)[1].split("\n    def ", 1)[0]
            self.assertIn("on_enable_source=self.enable_source", body, method)
            self.assertIn("on_source_help=self.help_with_source()", body, method)
        self.assertIsNone(self.ui.AutoUpdateSwitch(True, lambda wanted, finish: None).on_enable_source)

    def test_it_asks_pkexec_for_the_helper(self) -> None:
        notifier = self.notifier
        agent = "Error executing command as another user: No authentication agent found.\n"
        for code, said, error, expected in (
                (0, "enabled checking\n", "", ppa_source.CHECKING), (0, "written later\n", "", ppa_source.LATER),
                (0, "", "", ppa_source.LATER),   # nothing said: no check is promised
                (126, "", "", "cancelled"), (127, "", "Not authorized", "cancelled"), (127, "", agent, "no-agent"),
                (1, "", "The CaramOS update source was not turned on", "failed"), (2, "", "", "failed"),
                (-9, "", "", "failed")):
            result = SimpleNamespace(returncode=code, stdout=said, stderr=error)
            with self.subTest(result=result), mock.patch.object(notifier.subprocess, "run", return_value=result) as run:
                self.assertEqual(expected, notifier.enable_source())
            self.assertEqual(["pkexec", "/usr/share/caramos-ota/source/caramos-enable-source-helper"],
                             run.call_args.args[0])
            self.assertIs(subprocess.DEVNULL, run.call_args.kwargs["stdin"])
        for error in (OSError(2, "pkexec"), subprocess.TimeoutExpired("pkexec", 300)):
            with self.subTest(error=error), mock.patch.object(notifier.subprocess, "run", side_effect=error):
                self.assertEqual("failed", notifier.enable_source())

    def test_the_request_for_help(self) -> None:
        """It carries what the person read; the reason is in the OTA log, which goes with it."""

        from caramos_ota_notifier import app

        controller = SimpleNamespace(update_info={"release": "1.7.0"})
        with mock.patch.object(app.problem, "help_available", return_value=False):
            self.assertIsNone(app.UpdateWindowController.help_with_source(controller))
        with mock.patch.object(app.problem, "help_available", return_value=True), \
                mock.patch.object(app.problem, "ask_for_help") as ask:
            app.UpdateWindowController.help_with_source(controller)()
        text, update = ask.call_args.args
        self.assertEqual({"release": "1.7.0"}, update)
        self.assertIn("ppa-disabled", text)
        self.assertIn(self.FAILED, text)

    def test_a_source_that_is_on_is_no_wait_any_more(self) -> None:
        """I3: the record stays in state.json until a later automatic try writes another; the files say how it is."""

        from caramos_ota import handover

        update = MissingSourceTests.UPDATE
        state = {auto_update.STATUS_KEY: {"outcome": auto_update.SKIPPED, "reason": auto_update.PPA_DISABLED,
                                          "update": auto_update.update_key(update)}}
        wait = (auto_update.PPA_DISABLED, "")
        with mock.patch.object(self.notifier, "enabled", return_value=True):
            for answer, expected in (("on", ("", "")), ("off", wait), ("missing", wait)):
                with self.subTest(answer=answer), mock.patch.object(handover, "source_state", return_value=answer):
                    self.assertEqual(expected, self.notifier.waiting(update, state))
            for error in (OSError(5, "input/output"), ValueError("x"), ImportError("x")):
                with self.subTest(error=error), mock.patch.object(handover, "source_state", side_effect=error):
                    self.assertEqual(wait, self.notifier.waiting(update, state))
            # The other waits do not ask about the source.
            state[auto_update.STATUS_KEY]["reason"] = auto_update.HELD
            with mock.patch.object(handover, "source_state", side_effect=AssertionError):
                self.assertEqual((auto_update.HELD, ""), self.notifier.waiting(update, state))

    def test_the_vietnamese_words(self) -> None:
        if shutil.which("msgfmt") is None:
            self.skipTest("msgfmt is not installed")
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "vi/LC_MESSAGES").mkdir(parents=True)
        subprocess.run(["msgfmt", "-c", "-o", str(tmp / "vi/LC_MESSAGES/caramos-ota.mo"),
                        str(ROOT / "po/caramos-ota/vi.po")], check=True)
        words = {"Turn the CaramOS update source on": "Bật lại nguồn cập nhật CaramOS",
                 self.ON: "Đã bật lại nguồn cập nhật CaramOS. Máy đang tìm bản mới, bạn cứ đóng cửa sổ này nhé.",
                 self.LATER: "Đã bật lại nguồn cập nhật CaramOS. Máy sẽ tự tìm bản mới trong lần kiểm tra hằng ngày tới.",
                 self.REFUSED: "Chưa có mật khẩu quản trị nên nguồn cập nhật vẫn tắt. Bạn bấm nút để nhập lại nhé.",
                 self.NO_WINDOW: "Không mở được ô nhập mật khẩu. Bạn đăng xuất rồi đăng nhập lại, sau đó bấm nút này "
                                 "lần nữa.",
                 self.FAILED: "Máy chưa bật lại được nguồn cập nhật. Bạn bấm Nhờ giúp đỡ để bọn mình hỗ trợ nhé.",
                 self.FAILED_ALONE: "Máy chưa bật lại được nguồn cập nhật. Bạn thử lại sau nhé."}
        code = ("import json, sys\n"
                "from caramos_ota_notifier import ui\n"
                "print(json.dumps([ui._(text) for text in json.loads(sys.argv[1])]))\n")
        env = dict(os.environ, PYTHONPATH=str(ROOT / "usr/lib/python3/dist-packages"), CARAMOS_OTA_LOCALEDIR=str(tmp),
                   LANGUAGE="vi", LANG="vi_VN.UTF-8")
        run = subprocess.run([sys.executable, "-c", code, json.dumps(list(words))], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, run.returncode, run.stderr)
        self.assertEqual(list(words.values()), json.loads(run.stdout))


if __name__ == "__main__":
    unittest.main()
