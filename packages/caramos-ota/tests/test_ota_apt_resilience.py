"""The Update Center against a system it does not own (tickets H-1100, H-1102, H-1105):

- a software source added by another program that no longer works fails `apt-get update`; the CaramOS PPA is
  updated alone and the update goes on;
- a package dpkg could not finish fails every `apt-get install`; the OTA engine counts as updated when it
  was installed anyway, and the CaramOS Lotus package is upgraded along with it when that is the one.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from caramos_ota import apt, cli, logging_utils, rollout

GITHUB_IO_FAILURE = """E: Failed to fetch https://github.io/./InRelease  Clearsigned file is not valid, got 'NOSPLIT' (does the network require authentication?)
E: The repository 'https://github.io ./ InRelease' is not signed.
"""
PPA_FAILURE = """E: Failed to fetch https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu/dists/noble/InRelease  Could not resolve 'ppa.launchpadcontent.net'
"""
# What apt-get update said on the computer of ticket H-1272, while Mint's Update Manager installed 66 updates.
LISTS_LOCKED = """E: Could not get lock /var/lib/apt/lists/lock. It is held by process 7603 (aptk)
E: Unable to lock directory /var/lib/apt/lists/
"""
# What apt says while it waits, and what it says when that was too long. All words here were taken down from apt 2.8 with
# dpkg 1.22 (noble) and apt 3.2 with dpkg 1.23 (resolute).
APT_WAITS = "Waiting for cache lock: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 61 (aptk)...\n"
BUSY = {
    "apt, its lists": LISTS_LOCKED,
    "apt, its files": "E: Could not get lock /var/cache/apt/archives/lock. It is held by process 87 (apt-get)\n"
                      "E: Unable to lock directory /var/cache/apt/archives/\n",
    "apt, the frontend": APT_WAITS * 2 + "E: Unable to acquire the dpkg frontend lock (/var/lib/dpkg/lock-frontend), is "
                                         "another process using it?\n",
    "apt, the database": APT_WAITS.replace("lock-frontend", "lock") * 2 + "E: Unable to lock the administration "
                         "directory (/var/lib/dpkg/), is another process using it?\n",
    **{f"dpkg, the {lock}, {holder}": f"dpkg: error: dpkg {lock} lock was locked by {holder} process with pid 7\n"
                                      "Note: removing the lock file is always wrong, can damage the locked area\n"
       for lock in ("frontend", "database") for holder in ("another", "/usr/bin/apt-get")},
}
THE_SCRIPT_FAILED = """dpkg: error processing package outer (--configure):
 installed outer package post-installation script subprocess returned error exit status 2
Errors were encountered while processing:
 outer
E: Sub-process /usr/bin/dpkg returned an error code (1)
"""
NOT_BUSY = {
    # The package's script ran dpkg or apt, whose words are the same, while the lock was ours: so at every try.
    **{f"a script: {name}": f"Setting up outer (1) ...\n{words}{THE_SCRIPT_FAILED}" for name, words in BUSY.items()},
    "apt waited and got the lock": f"{APT_WAITS}Setting up outer (1) ...\nno such user\n{THE_SCRIPT_FAILED}",
    "words of another program": "Setting up outer (1) ...\nouter: Could not get lock /run/outer\n"
                                "outer: the frontend lock was locked by me\nE: The package outer needs to be reinstalled\n",
    "another error": GITHUB_IO_FAILURE,
}
PPA_SOURCES = """Types: deb
URIs: https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu
Suites: noble
Components: main
Signed-By: /usr/share/keyrings/caramos-archive-keyring.gpg
"""


def done(code: int, stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, "", stderr)


class DamagedListTests(unittest.TestCase):
    """The power went before the disk had the new lists: InRelease is whole, the list beside it is not. apt asks for a
    list again only when its InRelease is another one, so that computer found no update, and its half installed
    caramos-ota stayed half installed (field-170, finding 1)."""

    PPA = "ppa.launchpadcontent.net_vietnamlinuxfamily_caram-os_ubuntu_dists_noble_"
    LIST = PPA + "main_binary-amd64_Packages"

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.lists = Path(folder.name)
        self.packages = "Package: caramos-ota\nVersion: 1.7.0.3-0caramos1\n"
        sums = "".join(f" {'a' * 64} {size:>16} main/binary-{name}/Packages\n"
                       for name, size in (("amd64", len(self.packages)), ("i386", 0)))
        self.write(self.PPA + "InRelease", f"-----BEGIN PGP SIGNED MESSAGE-----\n\nSuite: noble\nSHA256:\n{sums}"
                   "-----BEGIN PGP SIGNATURE-----\n\nabc\n-----END PGP SIGNATURE-----\n")
        self.write(self.LIST, self.packages)
        self.write(self.PPA + "main_binary-i386_Packages", "")    # rightly empty
        self.write("archive.ubuntu.com_ubuntu_dists_noble_main_binary-amd64_Packages", "of a source without InRelease")

    def write(self, name: str, text: str) -> None:
        (self.lists / name).write_text(text, encoding="utf-8")

    def test_whole_lists_stay(self) -> None:
        before = sorted(path.name for path in self.lists.iterdir())
        self.assertEqual([], apt.drop_damaged_lists(self.lists))
        self.assertEqual(before, sorted(path.name for path in self.lists.iterdir()))

    def test_an_empty_or_cut_list_goes(self) -> None:
        for left in ("", self.packages[:20]):
            with self.subTest(left=left):
                self.write(self.LIST, left)
                self.assertEqual([self.LIST], apt.drop_damaged_lists(self.lists))
                self.assertEqual(3, len(list(self.lists.iterdir())))

    def test_a_list_of_zeros_goes(self) -> None:
        self.write(self.LIST, "\0" * len(self.packages))
        self.assertEqual([self.LIST], apt.drop_damaged_lists(self.lists))

    def test_an_empty_or_cut_inrelease_goes_with_its_lists(self) -> None:
        """The same cut can empty both. Beside an empty list without its InRelease apt fails with "Hash Sum mismatch" at
        every try, and it never replaces an InRelease that it cannot read."""

        text = (self.lists / (self.PPA + "InRelease")).read_text(encoding="utf-8")
        for left in ("", "\0" * 40, text[:60], text[:-30]):
            for beside in ("", self.packages):
                with self.subTest(left=left, beside=beside):
                    self.write(self.PPA + "InRelease", left)
                    self.write(self.LIST, beside)
                    self.write(self.PPA + "main_binary-i386_Packages", "")
                    apt.drop_damaged_lists(self.lists)
                    self.assertEqual(["archive.ubuntu.com_ubuntu_dists_noble_main_binary-amd64_Packages"],
                                     sorted(path.name for path in self.lists.iterdir()))

    def test_the_check_does_it_before_apt_asks(self) -> None:
        self.write(self.LIST, "")
        with mock.patch.object(apt, "LISTS", self.lists), mock.patch.object(apt, "disable_cdrom_sources"), \
                mock.patch.object(apt, "print_ok"), mock.patch.object(
                    apt, "_apt_get_update", side_effect=lambda _extra: done(int((self.lists / self.LIST).exists()))):
            apt.apt_update()


class FailedSourcesTests(unittest.TestCase):
    def test_reads_the_sources_out_of_apt_errors(self) -> None:
        self.assertEqual(["https://github.io"], apt.failed_sources(GITHUB_IO_FAILURE))
        self.assertEqual(["https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu"],
                         apt.failed_sources(PPA_FAILURE))
        self.assertEqual(["http://archive.example.org/ubuntu"], apt.failed_sources(
            "W: Failed to fetch http://archive.example.org/ubuntu/dists/noble/main/binary-amd64/Packages  404\n"))
        self.assertEqual([], apt.failed_sources("E: Could not get lock /var/lib/apt/lists/lock\n"))


class LockHeldTests(unittest.TestCase):
    """Busy is no error: the run comes back later and nobody is told. So it has to be apt or dpkg that says it."""

    def test_the_words_of_both_series(self) -> None:
        for answer, outputs in ((True, BUSY), (False, NOT_BUSY)):
            for name, output in outputs.items():
                with self.subTest(name):
                    self.assertIs(answer, apt.lock_held(output))


class AptUpdateTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "sources.list.d").mkdir()
        (root / "sources.list").write_text("# see sources.list.d\n", encoding="utf-8")
        (root / "sources.list.d/caramos-ppa.sources").write_text(PPA_SOURCES, encoding="utf-8")
        (root / "sources.list.d/broken-guide.list").write_text("deb https://github.io ./\n", encoding="utf-8")
        self.lists = root / "lists"
        self.lists.mkdir()
        for name, value in (("APT_SOURCES_LIST", root / "sources.list"), ("APT_SOURCES_DIR", root / "sources.list.d"),
                            ("LISTS", self.lists)):
            patcher = mock.patch.object(apt, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.calls: list[list[str]] = []
        self.copied: list[str] = []

    def fake_update(self, results):
        answers = iter(results)

        def update(extra):
            self.calls.append(extra)
            parts = next((item.split("=", 1)[1] for item in extra if item.startswith("Dir::Etc::SourceParts=")), "")
            if parts:
                self.copied = sorted(path.name for path in Path(parts).iterdir())
            return next(answers)
        return update

    def test_a_broken_source_of_another_program_is_skipped(self) -> None:
        with mock.patch.object(apt, "_apt_get_update", side_effect=self.fake_update([done(100, GITHUB_IO_FAILURE), done(0)])), \
                mock.patch.object(apt, "log_warn") as warn, redirect_stdout(io.StringIO()) as out:
            apt.apt_update()
        self.assertEqual(2, len(self.calls))
        self.assertIn("APT::Get::List-Cleanup=0", self.calls[1])
        self.assertEqual(["caramos-ppa.sources"], self.copied)
        self.assertIn("https://github.io", warn.call_args.args[0])
        self.assertIn("broken-guide.list", warn.call_args.args[0])
        self.assertIn("the CaramOS update goes on", out.getvalue())

    def test_a_failed_caramos_ppa_still_stops_the_update(self) -> None:
        for results in ([done(100, GITHUB_IO_FAILURE), done(100, PPA_FAILURE)],
                        [done(100, "E: Problem executing scripts APT::Update::Post-Invoke-Success\n")]):
            self.calls = []
            with mock.patch.object(apt, "_apt_get_update", side_effect=self.fake_update(results)), \
                    redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit):
                apt.apt_update()
            self.assertIn("Failed to update package index", out.getvalue())

    def test_an_unreachable_caramos_ppa_fails_the_check_even_when_apt_get_says_it_worked(self) -> None:
        """apt-get update ends with 0 and a warning when it cannot reach a source at all, and keeps the old list: up to
        1.5.0 the daily check then found nothing new, every day, and the Update Center said CaramOS was up to date."""

        warning = PPA_FAILURE.replace("E: ", "W: ", 1) + (
            "W: Some index files failed to download. They have been ignored, or old ones used instead.\n")
        for result in (done(0, warning), done(100, PPA_FAILURE)):
            self.calls = []
            with mock.patch.object(apt, "_apt_get_update", side_effect=self.fake_update([result])), \
                    redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as stopped:
                apt.apt_update()
            self.assertEqual(apt.EXIT_APT, stopped.exception.code)
            self.assertEqual([[]], self.calls)   # the PPA alone is not tried again: it is the one that failed
            self.assertIn("Could not reach the CaramOS update server", out.getvalue())

    def test_a_ppa_without_this_series_is_no_missing_connection(self) -> None:
        """A trial version before the first upload of its series (trial report of 2.0.0~test1): the Update Center said
        that the computer had no connection, and caramos-ota-check.service failed. The check goes on and finds nothing
        new. When other archives answer the same way, something in between answers for all, and it stays a failure; so
        does a PPA with a broken index."""

        test_ppa = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu"
        no_release = f"E: The repository '{test_ppa} resolute Release' does not have a Release file.\n" \
                     "N: Updating from such a repository can't be done securely, and is therefore disabled by default.\n"
        broken = f"E: Failed to fetch {test_ppa}/dists/resolute/main/binary-amd64/Packages  404  Not Found [IP: 1.2.3.4 443]\n"
        for stderr in (no_release, no_release + GITHUB_IO_FAILURE):
            with self.subTest(stderr=stderr):
                self.calls = []
                with mock.patch.object(apt, "_apt_get_update", side_effect=self.fake_update([done(100, stderr)])), \
                        mock.patch.object(apt, "log_warn") as warn, redirect_stdout(io.StringIO()) as out:
                    apt.apt_update()
                self.assertEqual([[]], self.calls)
                self.assertIn("has no updates for this version yet", out.getvalue())
                self.assertNotIn("Could not reach", out.getvalue())
                self.assertIn("nothing for this series", warn.call_args_list[0].args[0])
        for stderr in (no_release + no_release.replace(test_ppa, "http://archive.ubuntu.com/ubuntu"),
                       no_release + PPA_FAILURE, broken):
            with self.subTest(stderr=stderr):
                with mock.patch.object(apt, "_apt_get_update", side_effect=self.fake_update([done(100, stderr)])), \
                        redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as stopped:
                    apt.apt_update()
                self.assertEqual(apt.EXIT_APT, stopped.exception.code)
                self.assertIn("Could not reach the CaramOS update server", out.getvalue())

    def test_another_source_warning_with_success_goes_on(self) -> None:
        warning = "W: Failed to fetch http://archive.example.org/ubuntu/dists/noble/InRelease  Could not resolve\n"
        with mock.patch.object(apt, "_apt_get_update", side_effect=self.fake_update([done(0, warning)])), \
                redirect_stdout(io.StringIO()):
            apt.apt_update()
        self.assertEqual([[]], self.calls)

    def test_another_program_holding_the_lock_is_not_an_error(self) -> None:
        """Ticket H-1272: Mint's Update Manager installed updates through AptKit while the Update Center checked; the
        check said it had stopped because of an error."""

        with mock.patch.object(apt, "_apt_get_update", side_effect=self.fake_update([done(100, LISTS_LOCKED)])), \
                mock.patch.object(apt, "log_error"), redirect_stdout(io.StringIO()) as out, \
                self.assertRaises(SystemExit) as stopped:
            apt.apt_update()
        self.assertEqual(apt.EXIT_APT_BUSY, stopped.exception.code)
        self.assertEqual([[]], self.calls)
        self.assertIn("Another program is installing or updating software (process 7603, aptk)", out.getvalue())
        self.assertNotIn("Failed to update package index", out.getvalue())

    def test_a_clean_update_runs_once(self) -> None:
        with mock.patch.object(apt, "_apt_get_update", side_effect=self.fake_update([done(0)])), \
                redirect_stdout(io.StringIO()):
            apt.apt_update()
        self.assertEqual([[]], self.calls)


class ListsLockTests(unittest.TestCase):
    """apt-get update does not wait for /var/lib/apt/lists/lock (DPkg::Lock::Timeout is for dpkg's lock only): the
    OTA engine waits for it, as long as apt waits for dpkg's."""

    def run_update(self, results, *, seconds=30.0):
        answers = iter(results)
        clock = [0.0]
        slept = []

        def sleep(delay):
            slept.append(delay)
            clock[0] += delay

        with mock.patch.object(apt.subprocess, "run", side_effect=lambda *args, **kwargs: next(answers)) as run, \
                mock.patch.object(apt.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(apt.time, "sleep", side_effect=sleep), \
                mock.patch.object(apt, "log_info"), mock.patch.object(apt, "_append_to_log") as logged, \
                redirect_stdout(io.StringIO()) as out:
            result = apt._apt_get_update([], wait_seconds=seconds)
        return result, run.call_count, slept, out.getvalue(), logged

    def test_it_waits_for_another_program_to_let_go_of_the_lists(self) -> None:
        result, runs, slept, out, logged = self.run_update([done(100, LISTS_LOCKED), done(100, LISTS_LOCKED), done(0)])
        self.assertEqual(0, result.returncode)
        self.assertEqual(3, runs)
        self.assertEqual([apt.LISTS_LOCK_RETRY_SECONDS] * 2, slept)
        self.assertIn("Waiting for another program", out)
        logged.assert_called_once()   # only the last answer goes to the log

    def test_it_gives_up_when_the_lock_stays_taken(self) -> None:
        result, runs, slept, _out, _logged = self.run_update([done(100, LISTS_LOCKED)] * 20, seconds=12)
        self.assertEqual(100, result.returncode)
        self.assertTrue(apt.lock_held(result.stderr))
        self.assertEqual(4, runs)   # at 0, 5, 10 and 15 seconds
        self.assertEqual(3, len(slept))

    def test_other_failures_are_not_tried_again(self) -> None:
        for answer in (done(0), done(100, GITHUB_IO_FAILURE)):
            _result, runs, slept, out, _logged = self.run_update([answer])
            self.assertEqual((1, []), (runs, slept))
            self.assertEqual("", out)

    def test_apt_waits_as_long_for_the_lists_as_for_dpkg(self) -> None:
        self.assertEqual(apt.DPKG_LOCK_TIMEOUT_SECONDS, apt.LISTS_LOCK_WAIT_SECONDS)


class LogTests(unittest.TestCase):
    """A log that cannot be written, on a full disk or in a folder that is read-only, never ends an update."""

    def test_a_full_disk_and_a_folder_that_cannot_be_written(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "file").write_text("", encoding="utf-8")
        for log_dir, log_file in ((Path(folder.name) / "file/caramos-ota", None), (None, Path("/dev/full"))):
            with self.subTest(log_dir=log_dir, log_file=log_file), \
                    mock.patch.object(logging_utils, "_log_file", log_file), redirect_stderr(io.StringIO()) as err:
                if log_dir:
                    with mock.patch.object(logging_utils, "LOG_DIR", log_dir):
                        logging_utils.init_log()
                    self.assertIsNone(apt.current_log_file())
                    self.assertIn("No log", err.getvalue())
                logging_utils.log_info("installing")
                logging_utils.log_warn("still in the journal")
                apt._append_to_log("what apt-get said")
                self.assertTrue(apt.run_command(["true"]))
                self.assertIn("still in the journal", err.getvalue())

    def test_the_administrators_read_it(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        log_dir = Path(folder.name)
        with mock.patch.object(logging_utils, "_log_file", None), mock.patch.object(logging_utils, "LOG_DIR", log_dir):
            for _ in ("a new one", "one that an older caramos-ota began"):
                logging_utils.init_log()
                logging_utils.log_info("installing")
                [log] = log_dir.iterdir()
                self.assertEqual(0o640, log.stat().st_mode & 0o777)
                if os.geteuid() == 0:
                    self.assertEqual("adm", log.group())
                log.chmod(0o644)
        self.assertEqual(2, log.read_text(encoding="utf-8").count("installing"))

    def test_the_administrators_read_those_of_an_older_version(self) -> None:
        """debian/postinst: the logs and the result of the last automatic update that are there already."""

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        postinst = (Path(__file__).resolve().parents[1] / "debian/postinst").read_text(encoding="utf-8")
        part = postinst[postinst.index("        # What the updates said is for root"):postinst.index("        # Enable and start the daily")]
        result = root / "var/lib/caramos-ota/auto-update.json"
        logs = [root / "var/log/caramos-ota" / name for name in ("2026-12-25.log", "2026-12-24.log.1.gz")]
        for path in (result, *logs):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")
        for text, mode in (('{\n  "id": "1",\n  "output": "E: ..."\n}\n', 0o640), ('{\n  "id": "1"\n}\n', 0o644)):
            with self.subTest(text=text):
                result.write_text(text, encoding="utf-8")
                for path in (result, *logs):
                    path.chmod(0o644)
                subprocess.run(["sh", "-e", "-c", part.replace("/var/", f"{root}/var/")], check=True, capture_output=True)
                self.assertEqual([mode, 0o640, 0o640], [path.stat().st_mode & 0o777 for path in (result, *logs)])

    def test_a_command_can_always_say_what_is_wrong(self) -> None:
        """What dpkg and apt-get say on stderr goes into the log. On a full disk the script of a package that wrote a
        line there failed, and dpkg with it; and without a log apt's "E:" lines were thrown away. They go to the journal
        then, where caramos-ota's own errors go."""

        script = ("import sys\nfrom pathlib import Path\nfrom caramos_ota import apt, logging_utils\n"
                  "logging_utils._log_file = Path(sys.argv[1]) if sys.argv[1] else None\n"
                  "print(apt.run_command(['sh', '-c', 'echo E: said >&2'], allow_fail=True).returncode)\n"
                  "print(logging_utils.current_log_file())\n")
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "ota.log"
            for log_file, in_journal, kept in (("/dev/full", True, None), ("", True, None), (str(log), False, log)):
                with self.subTest(log_file=log_file):
                    result = subprocess.run([sys.executable, "-c", script, log_file], capture_output=True, text=True,
                                            env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}, check=True)
                    self.assertEqual(f"0\n{kept}\n", result.stdout)
                    self.assertEqual(in_journal, "E: said" in result.stderr)
                    self.assertEqual(log_file == "/dev/full", "No log: /dev/full cannot be written" in result.stderr)
            self.assertIn("E: said", log.read_text(encoding="utf-8"))


class CandidateVersionTests(unittest.TestCase):
    def test_apt_cache_runs_in_english_on_a_vietnamese_system(self) -> None:
        # What apt-cache policy prints with LANG=vi_VN and LANGUAGE=vi_VN:vi, as on CaramOS installs.
        vietnamese = "fcitx5-lotus:\n  Đã cài đặt: 3.5.6-1\n  Ứng cử:     6.0.5-1\n"
        english = "fcitx5-lotus:\n  Installed: 3.5.6-1\n  Candidate: 6.0.5-1\n"

        def fake_run(args, **kwargs):
            environment = kwargs.get("env") or {}
            localized = "LANGUAGE" in environment or environment.get("LC_ALL") != "C.UTF-8"
            return subprocess.CompletedProcess(args, 0, vietnamese if localized else english, "")

        with mock.patch.dict(apt.os.environ, {"LANG": "vi_VN", "LANGUAGE": "vi_VN:vi"}), \
                mock.patch.object(apt.subprocess, "run", side_effect=fake_run):
            self.assertEqual("6.0.5-1", apt.candidate_version("fcitx5-lotus"))


class SelfUpdateTests(unittest.TestCase):
    """Without a rollout: tests/test_self_update_gate.py has the ones that wait."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patcher in (mock.patch.object(rollout, "URL", ""),
                        mock.patch.object(rollout, "STATE_FILE", Path(folder.name) / "rollout.json"),
                        mock.patch.dict(apt.os.environ, {rollout.URL_ENV: ""})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_self_update(self, *, install_ok: bool, status: dict[str, tuple[str, str]], candidates: dict[str, str],
                        apt_busy: bool = False):
        installed = []

        def package_status(name):
            return status.get(name, ("", ""))

        def install(packages):
            installed.append(packages)
            return install_ok

        with mock.patch.object(cli, "install_packages", side_effect=install), \
                mock.patch.object(cli.auto_update, "apt_busy", return_value=apt_busy), \
                mock.patch.object(cli, "finish_interrupted_dpkg", side_effect=lambda: installed.append("repair")), \
                mock.patch.object(apt, "package_status", side_effect=package_status), \
                mock.patch.object(cli, "package_status", side_effect=package_status), \
                mock.patch.object(cli, "held_packages", return_value=set()), \
                mock.patch.object(cli, "install_alone", return_value=False), \
                mock.patch.object(cli, "candidate_version", side_effect=lambda name: candidates.get(name, "")), \
                mock.patch.object(apt, "candidate_version", side_effect=lambda name: candidates.get(name, "")), \
                mock.patch.object(cli, "broken_packages", return_value=["nvidia-dkms-470"]), \
                mock.patch.object(cli, "installed_version", return_value=status.get("caramos-ota", ("", ""))[1]), \
                mock.patch.object(cli, "update_installed_app_center"), \
                mock.patch.object(cli, "update_installed_own_apps"), \
                mock.patch.object(cli.os, "execv") as execv, redirect_stdout(io.StringIO()) as out:
            try:
                cli.self_update_ota_if_needed(skip_self_update=False, reexec_args=["/usr/bin/caramos-ota", "--check"])
                exit_code = None
            except SystemExit as exc:
                exit_code = exc.code
        return installed, exit_code, out.getvalue(), execv

    def test_installed_despite_another_broken_package_goes_on(self) -> None:
        installed, exit_code, out, _execv = self.run_self_update(
            install_ok=False, status={"caramos-ota": ("ii", "1.3.4-0caramos1")}, candidates={"caramos-ota": "1.3.4-0caramos1"})
        self.assertEqual(["repair", ["caramos-ota"]], installed)
        self.assertIsNone(exit_code)
        self.assertIn("nvidia-dkms-470", out)

    def test_not_installed_still_stops(self) -> None:
        installed, exit_code, out, _execv = self.run_self_update(
            install_ok=False, status={"caramos-ota": ("ii", "1.3.3-0caramos1")}, candidates={"caramos-ota": "1.3.4-0caramos1"})
        self.assertEqual(["repair", ["caramos-ota=1.3.4-0caramos1"]], installed)
        self.assertEqual(apt.EXIT_APT, exit_code)
        self.assertIn("Failed to update caramos-ota", out)

    def test_another_program_holding_dpkg_is_not_a_failed_update(self) -> None:
        with mock.patch.object(apt, "log_error"):
            _installed, exit_code, out, _execv = self.run_self_update(
                install_ok=False, status={"caramos-ota": ("ii", "1.3.3-0caramos1")},
                candidates={"caramos-ota": "1.3.4-0caramos1"}, apt_busy=True)
        self.assertEqual(apt.EXIT_APT_BUSY, exit_code)
        self.assertIn("Another program is installing or updating software", out)

    def test_without_a_known_candidate_a_failed_install_stops(self) -> None:
        installed, exit_code, _out, _execv = self.run_self_update(
            install_ok=False, status={"caramos-ota": ("ii", "1.3.3-0caramos1")}, candidates={})
        self.assertEqual(["repair", ["caramos-ota"]], installed)
        self.assertEqual(apt.EXIT_APT, exit_code)

    def test_a_broken_lotus_is_upgraded_with_the_engine(self) -> None:
        # CaramOS 1.0.12 machines kept Lotus 3.5.6, whose postinst has a syntax error (ticket H-1100).
        installed, exit_code, _out, _execv = self.run_self_update(
            install_ok=True, status={"caramos-ota": ("ii", "1.3.4-0caramos1"), "fcitx5-lotus": ("iF", "3.5.6-1")},
            candidates={"caramos-ota": "1.3.4-0caramos1", "fcitx5-lotus": "6.0.0-1"})
        self.assertEqual(["repair", ["caramos-ota", "fcitx5-lotus"]], installed)
        self.assertIsNone(exit_code)

    def test_what_was_printed_reaches_a_pipe_before_the_restart(self) -> None:
        class Pipe(io.StringIO):
            flushed_text = ""

            def flush(self) -> None:
                Pipe.flushed_text = self.getvalue()

        pipe = Pipe()
        versions = iter(["1.3.3-0caramos1", "1.3.4-0caramos1"])
        with mock.patch.object(cli, "install_packages", return_value=False), \
                mock.patch.object(cli, "finish_interrupted_dpkg", return_value=True), \
                mock.patch.object(apt, "package_status", return_value=("ii", "1.3.4-0caramos1")), \
                mock.patch.object(cli, "candidate_version", return_value="1.3.4-0caramos1"), \
                mock.patch.object(apt, "candidate_version", return_value="1.3.4-0caramos1"), \
                mock.patch.object(cli, "broken_packages", return_value=["nvidia-dkms-470"]), \
                mock.patch.object(cli, "installed_version", side_effect=lambda name: next(versions)), \
                mock.patch.object(cli, "update_installed_app_center"), \
                mock.patch.object(cli, "update_installed_own_apps"), \
                mock.patch.object(cli.os, "execv", side_effect=lambda *args: self.assertIn("nvidia-dkms-470", Pipe.flushed_text)) as execv, \
                mock.patch.object(cli.sys, "stdout", pipe):
            cli.self_update_ota_if_needed(skip_self_update=False, reexec_args=["/usr/bin/caramos-ota", "--check"])
        execv.assert_called_once()

    def test_a_working_lotus_is_left_to_the_update_manager(self) -> None:
        installed, _exit_code, _out, _execv = self.run_self_update(
            install_ok=True, status={"caramos-ota": ("ii", "1.3.4-0caramos1"), "fcitx5-lotus": ("ii", "5.0.5-1")},
            candidates={"caramos-ota": "1.3.4-0caramos1", "fcitx5-lotus": "6.0.0-1"})
        self.assertEqual(["repair", ["caramos-ota"]], installed)


class InterruptedDpkgTests(unittest.TestCase):
    """dpkg stopped half-way (a shutdown or a power cut during an install): APT refuses every install until
    dpkg --configure -a, so the OTA runs it first (tickets H-1218, H-1221)."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.updates = Path(folder.name) / "updates"
        self.updates.mkdir()
        for name, value in (("DPKG_UPDATES", self.updates), ("DPKG_LOCKS", (Path(folder.name) / "lock",))):
            patcher = mock.patch.object(apt, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_journal_files_named_by_number_mean_interrupted_as_for_apt(self) -> None:
        self.assertFalse(apt.dpkg_interrupted())
        (self.updates / "tmp.i").write_text("", encoding="utf-8")   # dpkg's own temporary file, which APT skips
        self.assertFalse(apt.dpkg_interrupted())
        (self.updates / "0003").write_text("Package: caramos-ota\nStatus: install ok half-configured\n", encoding="utf-8")
        self.assertTrue(apt.dpkg_interrupted())
        self.assertFalse(apt.dpkg_interrupted(self.updates / "missing"))

    def test_nothing_runs_when_dpkg_finished_its_work(self) -> None:
        with mock.patch.object(apt, "repair_dpkg") as repair:
            self.assertTrue(apt.finish_interrupted_dpkg())
        repair.assert_not_called()

    def test_an_interrupted_dpkg_is_finished_first(self) -> None:
        (self.updates / "0000").write_text("", encoding="utf-8")

        def configure() -> bool:
            (self.updates / "0000").unlink()   # dpkg --configure -a folds the journal into its status file
            return True

        with mock.patch.object(apt, "repair_dpkg", side_effect=configure) as repair, \
                mock.patch.object(apt, "log_warn") as warn, redirect_stdout(io.StringIO()) as out:
            self.assertTrue(apt.finish_interrupted_dpkg())
        repair.assert_called_once()
        self.assertIn("dpkg was interrupted", warn.call_args.args[0])
        self.assertIn("dpkg --configure -a", out.getvalue())

    def test_another_program_at_work_is_no_interruption(self) -> None:
        # The daily check came in the middle of a system update and wrote that the computer had been turned off.
        (self.updates / "0000").write_text("", encoding="utf-8")
        with mock.patch("caramos_ota.auto_update.apt_busy", return_value=True), \
                mock.patch.object(apt, "repair_dpkg") as repair, mock.patch.object(apt, "log_warn") as warn, \
                mock.patch.object(apt, "log_info") as info, redirect_stdout(io.StringIO()) as out:
            self.assertFalse(apt.finish_interrupted_dpkg())
        repair.assert_not_called()
        warn.assert_not_called()
        self.assertIn("Another program", info.call_args.args[0])
        self.assertEqual("", out.getvalue())

    def test_a_repair_that_fails_is_said_and_the_update_goes_on(self) -> None:
        (self.updates / "0000").write_text("", encoding="utf-8")
        with mock.patch.object(apt, "repair_dpkg", return_value=False), mock.patch.object(apt, "log_warn") as warn, \
                redirect_stdout(io.StringIO()):
            self.assertFalse(apt.finish_interrupted_dpkg())
        self.assertIn("could not finish", warn.call_args.args[0])

    def test_the_repair_asks_nothing(self) -> None:
        with mock.patch.object(apt, "run_command", return_value=done(0)) as run:
            self.assertTrue(apt.repair_dpkg())
        command = run.call_args.args[0]
        self.assertEqual(["dpkg", "--configure", "-a", "--force-confdef", "--force-confold"], command)
        self.assertEqual("noninteractive", run.call_args.kwargs["env"]["DEBIAN_FRONTEND"])


if __name__ == "__main__":
    unittest.main()
