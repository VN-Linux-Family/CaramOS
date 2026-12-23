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

ROOT = Path(__file__).parents[1]
SHIPPED = ROOT / "etc/apt/sources.list.d/caramos-ppa.sources"
HELPER = ROOT / "usr/share/caramos-ota/source/caramos-enable-source-helper"
OURS = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu"
TEST_PPA = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu"
KEYRING = "/usr/share/keyrings/caramos-archive-keyring.gpg"


def stanza(uri: str, enabled: str | None = None, *, keyring: str = KEYRING) -> str:
    text = f"Types: deb\nURIs: {uri}\nSuites: noble\nComponents: main\nSigned-By: {keyring}\n"
    return text + (f"Enabled: {enabled}\n" if enabled is not None else "")


class Root:
    """A computer's root in a temporary folder: the shipped copy in place, sources.list.d empty."""

    def __init__(self, case: unittest.TestCase) -> None:
        self.path = Path(tempfile.mkdtemp(prefix="ppa-source-"))
        case.addCleanup(shutil.rmtree, self.path, ignore_errors=True)
        self.sources = self.path / "etc/apt/sources.list.d"
        self.sources.mkdir(parents=True)
        shipped = self.path / ppa_source.SHIPPED
        shipped.parent.mkdir(parents=True)
        shutil.copyfile(SHIPPED, shipped)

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


class EnableTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Root(self)

    def test_the_shipped_copy_is_the_package_source(self) -> None:
        """debian/rules copies etc/apt/sources.list.d/caramos-ppa.sources there; the helper writes that copy back."""

        rules = (ROOT / "debian/rules").read_text(encoding="utf-8")
        self.assertIn("install -D -m 0644 etc/apt/sources.list.d/caramos-ppa.sources "
                      "debian/caramos-ota/usr/share/caramos-ota/source/caramos-ppa.sources", rules)
        self.assertEqual(Path("usr/share/caramos-ota/source/caramos-ppa.sources"), ppa_source.SHIPPED)
        self.assertEqual(Path("etc/apt/sources.list.d/caramos-ppa.sources"), ppa_source.TARGET)
        self.assertNotIn("Enabled", SHIPPED.read_text(encoding="utf-8"))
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
        self.root.write("sources.list", f"##  deb {OURS} noble main\n \t# deb {OURS} noble main # was on\n")
        self.assertEqual(ppa_source.ENABLED, ppa_source.enable(self.root.path))
        # The first line only: twice the same source is one too many.
        self.assertEqual(f"deb {OURS} noble main\n \t# deb {OURS} noble main # was on\n".encode(),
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


def load_helper():
    loader = importlib.machinery.SourceFileLoader("caramos_enable_source_helper", str(HELPER))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class HelperTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Root(self)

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

    def test_it_enables_and_starts_the_check_without_waiting(self) -> None:
        self.root.write("sources.list.d/caramos-ppa.sources", stanza(OURS, "no"))
        helper = load_helper()
        run = mock.Mock(return_value=SimpleNamespace(returncode=0))
        with mock.patch.dict(os.environ, {"PATH": "/home/somebody/bin", "SYSTEMD_UNIT_PATH": "/tmp/x"}), \
                mock.patch.object(helper, "log_line") as log, mock.patch("sys.stdout"):
            self.assertEqual(0, helper.main([], root=self.root.path, run=run))
        self.assertEqual(stanza(OURS, "yes").encode(), self.root.target.read_bytes())
        self.assertEqual((["/usr/bin/systemctl", "start", "--no-block", "caramos-ota-check.service"],),
                         run.call_args.args)
        self.assertEqual({"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}, run.call_args.kwargs["env"])
        self.assertIs(subprocess.DEVNULL, run.call_args.kwargs["stdin"])
        self.assertIn("enabled", log.call_args.args[0])

    def test_an_error_starts_nothing(self) -> None:
        self.root.write("sources.list.d/caramos-ppa.sources", stanza(TEST_PPA))
        helper = load_helper()
        run = mock.Mock()
        with mock.patch.object(helper, "log_line") as log, mock.patch("sys.stderr"):
            self.assertEqual(1, helper.main([], root=self.root.path, run=run))
        run.assert_not_called()
        self.assertIn("caramos-ppa.sources", log.call_args.args[0])

    def test_a_check_that_does_not_start_is_no_failure(self) -> None:
        """The source is on: that is what the person asked for. The daily timer checks later all the same."""

        helper = load_helper()
        for run in (mock.Mock(side_effect=OSError(2, "No such file")), mock.Mock(return_value=SimpleNamespace(
                returncode=5))):
            with self.subTest(run=run), mock.patch.object(helper, "log_line"), mock.patch("sys.stdout"):
                self.assertEqual(0, helper.main([], root=self.root.path, run=run))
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

    def test_a_click_asks_once_and_says_what_happened(self) -> None:
        asked = []
        widgets = self.actions(auto_update.PPA_DISABLED, asked.append)
        button = next(w for w in self.find(widgets, "label") if "clicked" in w.handlers)
        said = next(w for w in self.find(widgets, "label") if "clicked" not in w.handlers)
        self.assertFalse(said.props["visible"])
        button.handlers["clicked"](button)
        self.assertFalse(button.props["sensitive"])   # one password window at a time
        self.assertEqual(1, len(asked))
        # No password, or the helper failed: the button again, nothing said.
        self.assertFalse(asked[0](False))
        self.assertTrue(button.props["sensitive"])
        self.assertTrue(button.props["visible"])
        self.assertFalse(said.props["visible"])
        button.handlers["clicked"](button)
        asked[1](True)
        self.assertFalse(button.props["visible"])
        self.assertTrue(said.props["visible"])
        self.assertEqual("The CaramOS update source is on again. The computer is checking for updates now; you can "
                         "close this window.", said.props["label"])

    def test_the_pages_hand_it_on(self) -> None:
        source = (ROOT / "usr/lib/python3/dist-packages/caramos_ota_notifier/ui.py").read_text(encoding="utf-8")
        block = source.split("def _waiting_block", 1)[1].split("\ndef ", 1)[0]
        self.assertIn("on_enable_source=model.on_enable_source", block)
        page = source.split("def build_result_page", 1)[1].split("\ndef ", 1)[0]
        self.assertIn("on_enable_source=on_enable_source", page)
        app = (ROOT / "usr/lib/python3/dist-packages/caramos_ota_notifier/app.py").read_text(encoding="utf-8")
        for method in ("auto_update_switch", "on_upgrade_done"):
            body = app.split(f"    def {method}", 1)[1].split("\n    def ", 1)[0]
            self.assertIn("on_enable_source=self.enable_source", body, method)
        self.assertIsNone(self.ui.AutoUpdateSwitch(True, lambda wanted, finish: None).on_enable_source)

    def test_it_asks_pkexec_for_the_helper(self) -> None:
        notifier = self.notifier
        for result, expected in ((SimpleNamespace(returncode=0), True), (SimpleNamespace(returncode=126), False),
                                 (SimpleNamespace(returncode=1), False)):
            with self.subTest(result=result), mock.patch.object(notifier.subprocess, "run", return_value=result) as run:
                self.assertEqual(expected, notifier.enable_source())
            self.assertEqual(["pkexec", "/usr/share/caramos-ota/source/caramos-enable-source-helper"],
                             run.call_args.args[0])
            self.assertIs(subprocess.DEVNULL, run.call_args.kwargs["stdin"])
        for error in (OSError(2, "pkexec"), subprocess.TimeoutExpired("pkexec", 300)):
            with self.subTest(error=error), mock.patch.object(notifier.subprocess, "run", side_effect=error):
                self.assertFalse(notifier.enable_source())

    def test_the_vietnamese_words(self) -> None:
        if shutil.which("msgfmt") is None:
            self.skipTest("msgfmt is not installed")
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "vi/LC_MESSAGES").mkdir(parents=True)
        subprocess.run(["msgfmt", "-c", "-o", str(tmp / "vi/LC_MESSAGES/caramos-ota.mo"),
                        str(ROOT / "po/caramos-ota/vi.po")], check=True)
        code = ("import json\n"
                "from caramos_ota_notifier import ui\n"
                "print(json.dumps([ui._('Turn the CaramOS update source on'), ui._('The CaramOS update source is on "
                "again. The computer is checking for updates now; you can close this window.')]))\n")
        env = dict(os.environ, PYTHONPATH=str(ROOT / "usr/lib/python3/dist-packages"), CARAMOS_OTA_LOCALEDIR=str(tmp),
                   LANGUAGE="vi", LANG="vi_VN.UTF-8")
        run = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, run.returncode, run.stderr)
        self.assertEqual(["Bật lại nguồn cập nhật CaramOS",
                          "Đã bật lại nguồn cập nhật CaramOS. Máy đang tìm bản mới, bạn cứ đóng cửa sổ này nhé."], json.loads(run.stdout))


if __name__ == "__main__":
    unittest.main()
