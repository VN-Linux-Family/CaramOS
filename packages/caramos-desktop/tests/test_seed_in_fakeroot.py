"""caramos-settings-common's postinst seeds the migration ledger through caramos-ota (TC-MS-12, TC-MS-13; design
4.1.2).

Every dpkg call runs under strace (FakeRoot(traced=True)) and fails when anything was written outside the fake root.
caramos-ota is unpacked into the fake root first (FakeRoot.extract), without its maintainer scripts: its
caramos-package-helper runs from there and imports the caramos-ota next to it.

TC-MS-12's "caramos-ota --check without a ledger error" runs on a VM installed from the 2e ISO (ISO-08): caramos-ota
reads absolute paths and cannot run inside a fake root. Here the same code reads the seeded files instead:
release.parse_key_value_file gives what detect_caramos checks, ledger.bootstrap_ledger takes the seeded ledger without
its "post-legacy" error, and resolve_plan finds no timestamp migration left to run.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from harness import FakeRoot, debs, ota_deb

PACKAGE = "caramos-settings-common"
LEDGER = Path("var/lib/caramos-ota/migrations.json")
RELEASE_FILE = Path("etc/caramos-release")
DIST_PACKAGES = Path("usr/lib/python3/dist-packages")
SEED_SOURCE = "superseded-by-package"

# What caramos-ota itself reads of the seeded files, run with the caramos-ota unpacked in the fake root. -I: neither
# the host's PYTHONPATH nor the current folder; -B: no __pycache__ left in the fake root.
READ_SEEDED = textwrap.dedent(
    """
    import json, sys
    root = sys.argv[1]
    sys.path.insert(0, root + "/usr/lib/python3/dist-packages")
    from pathlib import Path
    from caramos_ota import release
    from caramos_ota_update import ledger as ledger_module
    from caramos_ota_update.registry import discover_migrations, resolve_plan

    values = release.parse_key_value_file(Path(root) / "etc/caramos-release")
    descriptors = discover_migrations()
    ledger = ledger_module.bootstrap_ledger(
        values["VERSION"], descriptors, path=Path(root) / "var/lib/caramos-ota/migrations.json", persist=False
    )
    plan = resolve_plan(
        values["VERSION"],
        applied_ids=ledger_module.applied_ids(ledger),
        target_version=values["VERSION"],
        descriptors=descriptors,
    )
    print(json.dumps({
        "release": values,
        "ledger": ledger,
        "timestamp_ids": sorted(item.migration_id for item in descriptors if not item.legacy),
        "plan_timestamp": [item.migration_id for item in plan.migrations if not item.legacy],
        "imported_from": ledger_module.__file__,
    }))
    """
)

# The ledger of a machine updated by caramos-ota up to 1.5.4.12: legacy records from the version bootstrap, then
# timestamp migrations as mark_applied records them (their manifest as source, the time they ran).
MANIFESTS = "/usr/lib/python3/dist-packages/caramos_ota_update/migrations"
LEDGER_1_5_4 = {
    "schema": 1,
    "applied_migrations": [
        {"id": "v1_0_8", "release": "1.0.9", "applied_at": None, "source": "legacy-version-bootstrap"},
        {"id": "v1_0_9", "release": "1.0.10", "applied_at": None, "source": "legacy-version-bootstrap"},
        {
            "id": "20260715090258_install_control_center",
            "applied_at": "2026-10-02T09:14:03+07:00",
            "source": f"{MANIFESTS}/20260715090258_install_control_center/migration.json",
        },
        {
            "id": "20261003210000_fix_system_file_ownership",
            "applied_at": "2026-11-25T20:41:55+07:00",
            "source": f"{MANIFESTS}/20261003210000_fix_system_file_ownership/migration.json",
        },
    ],
}
RELEASE_1_5_4 = 'NAME="CaramOS"\nVERSION="1.5.4.12"\nCHANNEL="stable"\nUBUNTU_CODENAME="noble"\n'


def deb_of(package: str, found: list[Path]) -> Path:
    matches = [deb for deb in found if deb.name.startswith(f"{package}_")]
    if len(matches) != 1:
        raise FileNotFoundError(f"expected one {package}_*.deb, found {[deb.name for deb in matches]}")
    return matches[0]


class SeedInFakeRootTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings_common = deb_of(PACKAGE, debs())
        tmp = tempfile.TemporaryDirectory(prefix="caramos-desktop-root-")
        self.addCleanup(tmp.cleanup)
        self.root = FakeRoot(Path(tmp.name), traced=True)
        self.addCleanup(self.root.close)
        self.root.mint()
        self.ledger = self.root.base / LEDGER
        self.release_file = self.root.base / RELEASE_FILE

    def extract_ota(self) -> None:
        self.root.extract(ota_deb())

    def read_seeded(self) -> dict:
        result = subprocess.run(
            ["python3", "-IB", "-c", READ_SEEDED, str(self.root.base)],
            env=self.root.env(),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_ms12_seed_on_empty_system(self) -> None:
        self.extract_ota()
        self.assertFalse(self.ledger.exists())
        self.assertFalse(self.release_file.exists())
        result = self.root.install(self.settings_common)
        self.assertEqual(self.root.status(PACKAGE), "ii")
        self.assertIn("seed: seeded ", result.stdout)
        self.assertTrue(self.ledger.is_file())
        self.assertTrue(self.release_file.is_file())

        seeded = self.read_seeded()
        # The caramos-ota unpacked in the fake root, not one installed on the host.
        imported_from = seeded["imported_from"]
        self.assertTrue(imported_from.startswith(f"{self.root.base}/{DIST_PACKAGES}/"), imported_from)
        # bootstrap_ledger returned the seeded ledger itself: no "post-legacy" error, nothing made up.
        ledger = seeded["ledger"]
        self.assertEqual(ledger, json.loads(self.ledger.read_text(encoding="utf-8")))
        records = ledger["applied_migrations"]
        self.assertEqual(sorted(record["id"] for record in records), seeded["timestamp_ids"])
        for record in records:
            with self.subTest(migration=record["id"]):
                self.assertEqual(record["source"], SEED_SOURCE)
        self.assertEqual(ledger["seeded"]["by"], PACKAGE)
        # What detect_caramos checks.
        self.assertEqual(seeded["release"]["NAME"], "CaramOS")
        self.assertEqual(seeded["release"]["CHANNEL"], "stable")
        self.assertEqual(seeded["release"]["UBUNTU_CODENAME"], "noble")
        self.assertEqual(ledger["seeded"]["version"], seeded["release"]["VERSION"])
        self.assertEqual(seeded["plan_timestamp"], [])
        # FakeRoot(traced=True) already fails the install otherwise; this shows what it saw.
        self.assertTrue(self.root.writes, "strace saw no writing call: the trace is not working")
        self.assertEqual(self.root.outside(self.root.writes), [])
        self.assertIn(str(self.ledger), self.root.writes)

    def test_ms13_existing_ledger_unchanged(self) -> None:
        self.extract_ota()
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.ledger.write_text(json.dumps(LEDGER_1_5_4, indent=2) + "\n", encoding="utf-8")
        self.release_file.parent.mkdir(parents=True, exist_ok=True)
        self.release_file.write_text(RELEASE_1_5_4, encoding="utf-8")
        ledger_before = self.ledger.read_bytes()
        release_before = self.release_file.read_bytes()

        result = self.root.install(self.settings_common)
        self.assertEqual(self.root.status(PACKAGE), "ii")
        self.assertIn("seed: ledger exists, nothing to do", result.stdout)
        self.assertEqual(self.ledger.read_bytes(), ledger_before)
        self.assertEqual(self.release_file.read_bytes(), release_before)
        self.assertNotIn(str(self.ledger), self.root.writes)
        self.assertNotIn(str(self.release_file), self.root.writes)

    def test_release_file_without_ledger_unchanged(self) -> None:
        # A 1.0.x machine: caramos-ota's own legacy bootstrap writes its ledger, never the seed.
        self.extract_ota()
        self.release_file.parent.mkdir(parents=True, exist_ok=True)
        self.release_file.write_text(RELEASE_1_5_4.replace("1.5.4.12", "1.0.11"), encoding="utf-8")
        release_before = self.release_file.read_bytes()

        result = self.root.install(self.settings_common)
        self.assertEqual(self.root.status(PACKAGE), "ii")
        self.assertIn("seed: /etc/caramos-release exists without a ledger, nothing to do", result.stdout)
        self.assertFalse(self.ledger.exists())
        self.assertEqual(self.release_file.read_bytes(), release_before)

    def test_helper_missing_fails_configure(self) -> None:
        # No caramos-ota: through apt the floor makes that impossible; with dpkg -i the postinst fails loudly and
        # seeds nothing.
        result = self.root.dpkg("--install", str(self.settings_common))
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("caramos-package-helper", result.stdout + result.stderr)
        self.assertEqual(self.root.status(PACKAGE), "iF")
        self.assertFalse(self.ledger.exists())
        self.assertFalse(self.release_file.exists())

    def test_a_damaged_ledger_does_not_fail_configure(self) -> None:
        # An empty file is what a power cut leaves: a ledger is there, so nothing is seeded, and the package goes in.
        self.extract_ota()
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.ledger.write_text("", encoding="utf-8")
        result = self.root.install(self.settings_common)
        self.assertEqual(self.root.status(PACKAGE), "ii")
        self.assertIn("seed: ledger exists, nothing to do", result.stdout)
        self.assertIn("Warning: ", result.stderr)
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), "")

    def test_helper_failure_fails_configure(self) -> None:
        # The helper is there but refuses (a ledger that is a symlink): set -e makes the postinst fail with it, so
        # the package stays half-configured and nothing is half-written.
        self.extract_ota()
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.ledger.symlink_to("elsewhere.json")
        result = self.root.dpkg("--install", str(self.settings_common))
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("caramos-package-helper: seed:", output)
        self.assertEqual(self.root.status(PACKAGE), "iF")
        self.assertFalse(self.release_file.exists())
        self.assertEqual(sorted(path.name for path in self.ledger.parent.iterdir()), ["migrations.json"])
        self.assertFalse(any(path.name.startswith(".caramos-release") for path in self.release_file.parent.iterdir()))


if __name__ == "__main__":
    unittest.main()
