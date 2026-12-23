"""A complete removal forgets the seed too (TC-PKG-09, design 4.1.2; plan 2e Task 3).

caramos-settings-common's postinst seeds a computer that runs on packages: a ledger with every timestamp migration
"superseded by package", then /etc/caramos-release. The seed writes nothing when either file is there. So when a purge
of caramos-ota takes the ledger and leaves the release file, CaramOS installed again is never seeded, and caramos-ota
would run every old migration over the packages' files. caramos-ota's `postrm purge` therefore takes the release file
and the handover's mark too, on a computer that runs on packages (seed.runs_on_packages: a seeded ledger, or the mark
`/var/lib/caramos/handover-done`). On a 1.x computer that was never handed over the release file and the ledger stay.

caramos-ota is only unpacked into the fake root (FakeRoot.extract), so dpkg never runs its maintainer scripts there: the
tests run packages/caramos-ota/debian/postrm themselves, with DPKG_ROOT set and an empty `systemctl` first in PATH.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from dpkg_root_lint import find_unrooted_paths
from harness import PATH, FakeRoot, debs, ota_deb
from test_seed_in_fakeroot import LEDGER_1_5_4, READ_SEEDED, RELEASE_1_5_4, SEED_SOURCE

REPO = Path(__file__).resolve().parents[3]
POSTRM = REPO / "packages/caramos-ota/debian/postrm"
XFCE = ("caramos-branding", "caramos-desktop-xfce", "caramos-settings-common", "caramos-settings-xfce")
SETTINGS_COMMON = "caramos-settings-common"
LEDGER = "var/lib/caramos-ota/migrations.json"
RELEASE_FILE = "etc/caramos-release"
STATE = "var/lib/caramos"
MARK = "var/lib/caramos/handover-done"
ACCOUNTS = "var/lib/caramos/accounts.json"
LOGS = "var/log/caramos-ota/caramos-ota.log"
# What the handover of 4b writes (S7): which accounts are older than the packages. Still true after a new installation.
ACCOUNTS_JSON = '{"schema": 1, "mode": "handover", "id": "h1", "accounts": []}\n'
# A ledger as caramos-package-helper seed writes it (save_ledger: json.dump with indent=2).
SEEDED_LEDGER = {
    "schema": 1,
    "applied_migrations": [
        {
            "id": "20260715090258_install_control_center",
            "applied_at": "2026-12-20T10:00:00+07:00",
            "source": SEED_SOURCE,
        },
    ],
    "seeded": {"at": "2026-12-20T10:00:00+07:00", "by": SETTINGS_COMMON, "version": "1.7.0"},
}
RELEASE_1_7_0 = 'NAME="CaramOS"\nVERSION="1.7.0"\nCHANNEL="stable"\nUBUNTU_CODENAME="noble"\n'
# Every postrm call of dpkg that is not a purge: none of them may take anything of the three.
NOT_PURGE = (
    ("remove",),
    ("upgrade", "1.7.1-0caramos1"),
    ("failed-upgrade", "1.7.0-0caramos1"),
    ("abort-install",),
    ("abort-upgrade", "1.7.0-0caramos1"),
    ("disappear", "caramos-other", "1.0"),
)

# The states that a cut purge of a computer that runs on packages can leave: (a seeded ledger, cut after).
CUTS = tuple((seeded, cut_after) for seeded in (True, False) for cut_after in ("release file", "ledger"))
# Asks the caramos-ota of the fake root, as test_seed_in_fakeroot does.
RUNS_ON_PACKAGES = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1] + "/usr/lib/python3/dist-packages")
from caramos_ota_update.seed import runs_on_packages
print(runs_on_packages(root=Path(sys.argv[1])))
"""


def deb_of(package: str, found: list[Path]) -> Path:
    matches = [deb for deb in found if deb.name.startswith(f"{package}_")]
    if len(matches) != 1:
        raise FileNotFoundError(f"expected one {package}_*.deb, found {[deb.name for deb in matches]}")
    return matches[0]


class PurgeAndSeedTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.root = FakeRoot(Path(tmp.name))
        self.addCleanup(self.root.close)
        self.root.mint("Xfce")
        # An empty systemctl first in PATH, outside the root: `systemctl daemon-reload` must reach no real systemd.
        bin_tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-bin-")
        self.addCleanup(bin_tmp.cleanup)
        self.bin_dir = Path(bin_tmp.name)
        stub = self.bin_dir / "systemctl"
        stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        stub.chmod(0o755)

    # --- helpers ---

    def setUp_again(self) -> None:
        """A new, empty fake root for the next subtest."""
        self.setUp()

    def path(self, relative: str) -> Path:
        return self.root.base / relative

    def put(self, relative: str, content: str) -> None:
        target = self.path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def postrm(self, *arguments: str) -> None:
        """Run caramos-ota's postrm as dpkg would; it must succeed."""
        result = self.run_postrm(*arguments)
        self.assertEqual(result.returncode, 0, f"postrm {' '.join(arguments)}:\n{result.stdout}{result.stderr}")

    def run_postrm(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        """caramos-ota's postrm with DPKG_ROOT pointing at the fake root."""
        script = POSTRM.read_text(encoding="utf-8")
        # Checked before it runs: a path of the host would be this computer's own /etc/caramos-release.
        self.assertEqual(find_unrooted_paths(script), [], f"{POSTRM} names a path outside $DPKG_ROOT")
        env = self.root.env() | {"DPKG_ROOT": str(self.root.base), "PATH": f"{self.bin_dir}:{PATH}"}
        return subprocess.run(["sh", str(POSTRM), *arguments], env=env, capture_output=True, text=True, check=False)

    def runs_on_packages_state(self, *, seeded: bool, mark: bool) -> None:
        """A computer whose packages are gone already, with its ledger, release file, mark and accounts.json."""
        self.put(LEDGER, json.dumps(SEEDED_LEDGER if seeded else LEDGER_1_5_4, indent=2) + "\n")
        self.put(RELEASE_FILE, RELEASE_1_7_0 if seeded else RELEASE_1_5_4)
        if mark:
            self.put(MARK, "")
            self.put(ACCOUNTS, ACCOUNTS_JSON)

    def install(self) -> subprocess.CompletedProcess[str]:
        """Install the Xfce set: caramos-settings-common's postinst seeds."""
        found = debs()
        return self.root.install(*(deb_of(package, found) for package in XFCE))

    def assert_seeded_again(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertIn("seed: seeded ", result.stdout)
        self.assertTrue(self.path(RELEASE_FILE).is_file())
        read = subprocess.run(
            ["python3", "-IB", "-c", READ_SEEDED, str(self.root.base)],
            env=self.root.env(),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(read.returncode, 0, read.stderr)
        seeded = json.loads(read.stdout)
        ledger = seeded["ledger"]
        self.assertEqual(ledger["seeded"]["by"], SETTINGS_COMMON)
        self.assertEqual(ledger["seeded"]["version"], seeded["release"]["VERSION"])
        records = ledger["applied_migrations"]
        self.assertEqual(sorted(record["id"] for record in records), seeded["timestamp_ids"])
        for record in records:
            with self.subTest(migration=record["id"]):
                self.assertEqual(record["source"], SEED_SOURCE)
        # caramos-ota finds nothing left to run over the packages' files.
        self.assertEqual(seeded["plan_timestamp"], [])

    # --- the tests ---

    def test_postrm_names_no_host_path(self) -> None:
        self.assertEqual(find_unrooted_paths(POSTRM.read_text(encoding="utf-8")), [])
        self.assertEqual(find_unrooted_paths("rm -rf /var/lib/caramos-ota\n"), [(1, "/var/lib/caramos-ota")])

    def test_purge_then_install_seeds_again(self) -> None:
        self.root.extract(ota_deb())
        first = self.install()
        self.assertIn("seed: seeded ", first.stdout)
        self.root.purge(*XFCE)
        self.put(LOGS, "kept for support\n")
        self.postrm("purge")
        self.assertFalse(self.path(RELEASE_FILE).exists())
        self.assertFalse(self.path("var/lib/caramos-ota").exists())
        self.assertFalse(self.path(STATE).exists())
        self.assertEqual(self.path(LOGS).read_text(encoding="utf-8"), "kept for support\n")
        self.assert_seeded_again(self.install())

    def test_purge_after_a_handover_seeds_again(self) -> None:
        # dpkg purges caramos-settings-common, which depends on caramos-ota, before it. The other order happens after
        # `dpkg --remove caramos-settings-common`, or with --force-depends.
        for postrm_first in (False, True):
            with self.subTest(postrm_first=postrm_first):
                self.setUp_again()
                self.root.extract(ota_deb())
                # A 1.x computer handed over to the packages (4b): its ledger was written by migrations and has no
                # "seeded"; only the mark says that the packages look after it.
                self.runs_on_packages_state(seeded=False, mark=False)
                installed = self.install()
                self.assertIn("seed: ledger exists, nothing to do", installed.stdout)
                self.put(MARK, "")
                self.put(ACCOUNTS, ACCOUNTS_JSON)
                if postrm_first:
                    self.postrm("purge")
                    self.root.purge(*XFCE)
                else:
                    self.root.purge(*XFCE)
                    # caramos-settings-common's removal and purge leave the mark to caramos-ota.
                    self.assertTrue(self.path(MARK).exists())
                    self.postrm("purge")
                self.assertFalse(self.path(RELEASE_FILE).exists())
                self.assertFalse(self.path(MARK).exists())
                self.assertFalse(self.path("var/lib/caramos-ota").exists())
                self.assertEqual(self.path(ACCOUNTS).read_text(encoding="utf-8"), ACCOUNTS_JSON)
                self.assert_seeded_again(self.install())
                self.assertFalse(self.path(MARK).exists())
                self.assertEqual(self.path(ACCOUNTS).read_text(encoding="utf-8"), ACCOUNTS_JSON)

    def test_purge_keeps_a_1x_release_file_and_its_ledger(self) -> None:
        # Migrations wrote the ledger and there is no mark: caramos-ota installed again must still find the version, and
        # what ran already. Above the last legacy release it refuses every check without a ledger (seen on a real 1.6.0
        # computer), so the two stay together. The rest of the folder goes.
        self.runs_on_packages_state(seeded=False, mark=False)
        before = {name: self.path(name).read_bytes() for name in (LEDGER, RELEASE_FILE)}
        self.put("var/lib/caramos-ota/state.json", "{}\n")
        self.put("var/lib/caramos-ota/.hidden", "")
        self.put("var/lib/caramos-ota/folder/migrations.json", "{}\n")
        self.postrm("purge")
        self.assertEqual({name: self.path(name).read_bytes() for name in before}, before)
        self.assertEqual(["migrations.json"], [path.name for path in self.path("var/lib/caramos-ota").iterdir()])

    def test_purge_then_install_on_a_1x_computer_knows_what_ran(self) -> None:
        self.root.extract(ota_deb())
        self.runs_on_packages_state(seeded=False, mark=False)
        before = self.path(LEDGER).read_bytes()
        self.postrm("purge")
        self.root.extract(ota_deb())
        self.assertIn("seed: ledger exists, nothing to do", self.install().stdout)
        self.assertEqual(self.path(LEDGER).read_bytes(), before)

    def test_a_ledger_without_a_release_file_goes(self) -> None:
        # Alone it would stop the seed of the next installation, which then has no version to go by.
        self.runs_on_packages_state(seeded=False, mark=False)
        self.path(RELEASE_FILE).unlink()
        self.postrm("purge")
        self.assertFalse(self.path("var/lib/caramos-ota").exists())

    def test_purge_does_not_follow_a_linked_ledger(self) -> None:
        # Only a regular file counts as the ledger: a link to a seeded one elsewhere says nothing about this computer.
        elsewhere = self.path("srv/migrations.json")
        self.put("srv/migrations.json", json.dumps(SEEDED_LEDGER, indent=2) + "\n")
        self.put(RELEASE_FILE, RELEASE_1_5_4)
        self.path(LEDGER).parent.mkdir(parents=True)
        self.path(LEDGER).symlink_to(elsewhere)
        self.postrm("purge")
        self.assertEqual(self.path(RELEASE_FILE).read_text(encoding="utf-8"), RELEASE_1_5_4)
        self.assertTrue(elsewhere.is_file())
        self.assertFalse(self.path("var/lib/caramos-ota").exists())

    def test_remove_alone_keeps_all_three(self) -> None:
        for arguments in NOT_PURGE:
            with self.subTest(arguments=arguments):
                self.setUp_again()
                self.runs_on_packages_state(seeded=True, mark=True)
                before = {name: self.path(name).read_bytes() for name in (LEDGER, RELEASE_FILE, MARK, ACCOUNTS)}
                self.postrm(*arguments)
                self.assertEqual({name: self.path(name).read_bytes() for name in before}, before)

    def cut_purge(self, seeded: bool, cut_after: str) -> None:
        """A new root as a cut purge leaves it: the release file goes first, then the ledger, then the mark. With
        seeded=False, a computer handed over from 1.x, only the mark says that the packages look after it."""
        self.setUp_again()
        self.runs_on_packages_state(seeded=seeded, mark=True)
        self.path(RELEASE_FILE).unlink()
        if cut_after == "ledger":
            shutil.rmtree(self.path("var/lib/caramos-ota"))

    def test_a_cut_purge_is_finished(self) -> None:
        for seeded, cut_after in CUTS:
            with self.subTest(seeded=seeded, cut_after=cut_after):
                self.cut_purge(seeded, cut_after)
                self.postrm("purge")
                self.assertFalse(self.path(RELEASE_FILE).exists())
                self.assertFalse(self.path(MARK).exists())
                self.assertFalse(self.path("var/lib/caramos-ota").exists())
                self.assertEqual(self.path(ACCOUNTS).read_text(encoding="utf-8"), ACCOUNTS_JSON)

    def test_an_installation_after_a_cut_purge_runs_on_packages(self) -> None:
        # Installed again instead of purged again: caramos-ota must not take the computer for one that still runs 1.x.
        for seeded, cut_after in CUTS:
            with self.subTest(seeded=seeded, cut_after=cut_after):
                self.cut_purge(seeded, cut_after)
                self.root.extract(ota_deb())
                self.install()
                read = subprocess.run(
                    ["python3", "-IB", "-c", RUNS_ON_PACKAGES, str(self.root.base)],
                    env=self.root.env(), capture_output=True, text=True, check=False,
                )
                self.assertEqual((0, "True\n"), (read.returncode, read.stdout), read.stderr)

    def test_the_mark_goes_last(self) -> None:
        # The order itself, which cut_states only assumes: a purge that cannot delete the ledger's folder keeps the mark.
        self.runs_on_packages_state(seeded=False, mark=True)
        stub = self.bin_dir / "rm"
        stub.write_text('#!/bin/sh\ncase "$*" in *caramos-ota*) exit 1 ;; esac\nexec /bin/rm "$@"\n', encoding="utf-8")
        stub.chmod(0o755)
        self.assertEqual(self.run_postrm("purge").returncode, 1)
        self.assertFalse(self.path(RELEASE_FILE).exists())
        self.assertTrue(self.path(LEDGER).exists())
        self.assertTrue(self.path(MARK).exists())

    def test_purge_does_not_follow_a_linked_state_folder(self) -> None:
        # /var/lib/caramos as a link out of the root: the mark behind it is neither read nor deleted.
        with tempfile.TemporaryDirectory(prefix="caramos-desktop-outside-") as outside:
            mark = Path(outside) / "handover-done"
            for seeded in (True, False):
                with self.subTest(seeded=seeded):
                    self.setUp_again()
                    mark.write_text("", encoding="utf-8")
                    self.runs_on_packages_state(seeded=seeded, mark=False)
                    self.path(STATE).symlink_to(outside)
                    self.postrm("purge")
                    self.assertTrue(mark.exists())
                    self.assertEqual(self.path(RELEASE_FILE).exists(), not seeded)

    def test_an_empty_state_folder_goes(self) -> None:
        self.runs_on_packages_state(seeded=True, mark=False)
        self.put(MARK, "")
        self.postrm("purge")
        self.assertFalse(self.path(STATE).exists())
        # A folder with something else in it stays, with that.
        self.runs_on_packages_state(seeded=True, mark=True)
        self.postrm("purge")
        self.assertEqual(sorted(path.name for path in self.path(STATE).iterdir()), ["accounts.json"])


if __name__ == "__main__":
    unittest.main()
