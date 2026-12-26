"""What a trial version says of itself in the log of the check, and: the update from a trial version to the release takes the computer back to the CaramOS PPA, also where somebody
changed the package's own source and dpkg kept it (caramos_ota.trial.leave_the_test_ppa, debian/preinst and postinst).
Every test works in a folder of its own."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from unittest import mock

from caramos_ota import cli, repo, trial

ROOT = Path(__file__).parents[1]
OURS = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu"
TEST_PPA = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu"
EDITED = (f"# my own change\nTypes: deb\nURIs: {TEST_PPA}\nSuites: resolute\nComponents: main\n"
          "Signed-By: /usr/share/keyrings/caramos-archive-keyring.gpg\nEnabled: no\n\n"
          "Types: deb\nURIs: https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-testing/ubuntu\n"
          "Suites: resolute\nComponents: main\n")


class LeaveTheTestPpaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="trial-source-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.sources = self.root / trial.SOURCES
        self.sources.parent.mkdir(parents=True)

    def write(self, text: str, mode: int = 0o644) -> None:
        self.sources.write_text(text, encoding="utf-8")
        os.chmod(self.sources, mode)

    def test_a_changed_source_names_the_ppa_after_the_trial(self) -> None:
        """Only the test PPA's address changes; the person's other lines stay, an entry switched off stays off, and
        an archive whose name only begins the same is left alone."""

        self.write(EDITED, 0o640)
        self.assertTrue(trial.leave_the_test_ppa(self.root))
        self.assertEqual(EDITED.replace(TEST_PPA, OURS), self.sources.read_text(encoding="utf-8"))
        self.assertEqual(0o640, self.sources.stat().st_mode & 0o7777)
        self.assertEqual([trial.SOURCES.name], [path.name for path in self.sources.parent.iterdir()])
        self.assertFalse(trial.leave_the_test_ppa(self.root), "nothing left to do")

    def test_a_trial_after_a_trial_stays_on_the_test_ppa(self) -> None:
        self.write(EDITED)
        (self.root / trial.FILE).parent.mkdir(parents=True)
        (self.root / trial.FILE).write_text("2.0.0~test2\n", encoding="utf-8")
        self.assertFalse(trial.leave_the_test_ppa(self.root))
        self.assertEqual(EDITED, self.sources.read_text(encoding="utf-8"))

    def test_a_one_line_entry_and_a_link(self) -> None:
        self.write(f"deb [signed-by=/x.gpg] {TEST_PPA} resolute main\n# deb {TEST_PPA}/ resolute main\n")
        self.assertTrue(trial.leave_the_test_ppa(self.root))
        self.assertEqual(f"deb [signed-by=/x.gpg] {OURS} resolute main\n# deb {OURS}/ resolute main\n",
                         self.sources.read_text(encoding="utf-8"))
        elsewhere = self.root / "elsewhere.sources"
        elsewhere.write_text(EDITED, encoding="utf-8")
        self.sources.unlink()
        self.sources.symlink_to(elsewhere)
        self.assertFalse(trial.leave_the_test_ppa(self.root), "a link is never written through")
        self.assertEqual(EDITED, elsewhere.read_text(encoding="utf-8"))

    def test_only_after_a_trial(self) -> None:
        """main() does it only when preinst saw a trial version before; nothing there is no error."""

        self.write(EDITED)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(0, trial.main(self.root))
        self.assertEqual(EDITED, self.sources.read_text(encoding="utf-8"), "a computer that never was a trial")
        (self.root / trial.BEFORE).parent.mkdir(parents=True)
        (self.root / trial.BEFORE).touch()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(0, trial.main(self.root))
        self.assertIn(OURS, self.sources.read_text(encoding="utf-8"))
        self.sources.unlink()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(0, trial.main(self.root))

    def test_the_maintainer_scripts_call_it(self) -> None:
        preinst = (ROOT / "debian/preinst").read_text(encoding="utf-8")
        postinst = (ROOT / "debian/postinst").read_text(encoding="utf-8")
        self.assertIn('if [ -s "$DPKG_ROOT/usr/share/caramos-ota/trial" ]', preinst)
        self.assertIn(f'"$DPKG_ROOT/{trial.BEFORE}"', preinst)
        self.assertIn("python3 -IB -m caramos_ota.trial || true", postinst)
        self.assertIn(f'rm -f "$DPKG_ROOT/{trial.BEFORE}"', postinst)
        # A power cut between unpacking and configuring: the mark must still be there when dpkg configures afterwards.
        self.assertNotEqual("run", trial.BEFORE.parts[0], "/run is empty after a power cut")
        self.assertIn('sync "$mark"', preinst)
        self.assertEqual(Path("usr/share/caramos-ota/trial"), trial.FILE)
        self.assertEqual(Path("etc/apt/sources.list.d/caramos-ppa.sources"), trial.SOURCES)


class PowerCutTests(unittest.TestCase):
    """The mark of preinst outlives a power cut between unpacking and configuring."""

    def preinst(self, root: Path, *files: str) -> None:
        for name in files:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text("2.0.0~test2\n", encoding="utf-8")
        env = {**os.environ, "DPKG_ROOT": str(root), "PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        script = (ROOT / "debian/preinst").read_text(encoding="utf-8").replace("#DEBHELPER#", "")
        subprocess.run(["sh", "-c", script, "preinst", "upgrade", "2.0.0~test1-0caramos1"], env=env, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_the_mark_is_on_the_disk_and_a_second_unpack_keeps_it(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.preinst(root, "usr/share/caramos-ota/trial")
            self.assertTrue((root / trial.BEFORE).is_file())
            self.assertFalse((root / "run/caramos-ota/trial-before").exists())
            # The power cut came during the unpack: the trial file is gone, and apt unpacks again.
            (root / "usr/share/caramos-ota/trial").unlink()
            self.preinst(root)
            self.assertTrue((root / trial.BEFORE).is_file(), "only postinst deletes the mark")


class LogTests(unittest.TestCase):
    """The log of a check on a trial version named the main PPA and the release's number (trial 3 of 2.0.0~test1)."""

    def said(self, number: str) -> str:
        out = io.StringIO()
        with mock.patch.object(cli, "trial_number", return_value=number), \
                mock.patch.object(repo, "trial_number", return_value=number), \
                mock.patch.object(repo, "keyring_present", return_value=True), \
                mock.patch.object(repo, "ppa_listed", return_value=True), mock.patch.object(repo, "log_info"), \
                redirect_stdout(out):
            cli.banner()
            repo.verify_repo()
        return out.getvalue()

    def test_a_trial_version_says_so(self) -> None:
        said = self.said("2.0.0~test1")
        self.assertIn("Repository: ppa:vietnamlinuxfamily/caram-os-test\n", said)
        self.assertIn(f"v{cli.TOOL_VERSION} (trial version 2.0.0~test1)", said)

    def test_the_release_as_before(self) -> None:
        said = self.said("")
        self.assertIn("Repository: ppa:vietnamlinuxfamily/caram-os\n", said)
        self.assertIn(f"CaramOS OTA Updater v{cli.TOOL_VERSION} ", said)
        self.assertNotIn("trial", said)


if __name__ == "__main__":
    unittest.main()
