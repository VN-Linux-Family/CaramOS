"""caramos-branding: CaramOS's name on diverted files, Mint's originals put back (TC-MS-18, TC-MS-20, TC-ID-01..04;
design 4.1.1; debian/caramos-branding.d/10-identity.*).

The real caramos-branding and caramos-settings-common .debs ($CARAMOS_DESKTOP_DEBS) are installed into fake roots that
have the real caramos-ota unpacked ($CARAMOS_OTA_DEB), a fake base-files with the four files of Linux Mint 22.3 (and
/etc/os-release, its link to ../usr/lib/os-release), a fake mint-info-<edition> and the desktop's program, by which
caramos-ota tells the edition. A "1.x" root has the five files overwritten by caramos-ota's own writer in its direct
mode, as every 1.x machine has them. The roots of the main tests are traced (FakeRoot(traced=True)): nothing may be
written outside them.

The sweeps kill dpkg before every command that changes a file, in an install, an upgrade, a removal, a purge and an
update of base-files, and make each of them fail at the points fakepkg knows; after every point the five paths, and
/etc/os-release, read as files with content. `make test` runs the failing points and three sweeps, one of each kind:
the first install, the removal of a version that was only unpacked, the update of base-files. CARAMOS_SWEEPS=all runs
them for every call (.github/workflows/diversion-sweeps.yml).
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import multiprocessing
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from unittest import mock

from fakepkg import add_points, failpoints, make_deb, repacked, usurper
from harness import KILLED, PATH, FakeRoot, debs, ota_deb, pool_workers, require_tools
from test_divert import frozen_points

BRANDING = "caramos-branding"
COMMON = "caramos-settings-common"
ORIGINALS = Path(__file__).resolve().parents[1] / "payload/caramos-branding/usr/share/caramos/originals"
IDENTITY = "/etc/caramos/identity"
# Identity name (caramos_ota_update.identity.IDENTITY_FILES) -> the path that caramos-branding diverts.
TARGETS = {
    "os-release": "/usr/lib/os-release",
    "lsb-release": "/etc/lsb-release",
    "issue": "/etc/issue",
    "issue.net": "/etc/issue.net",
    "info": "/etc/linuxmint/info",
}
BASE_FILES = ("os-release", "lsb-release", "issue", "issue.net")
EDITIONS = {
    "Cinnamon": ("mint-info-cinnamon", "/usr/bin/cinnamon"),
    "Xfce": ("mint-info-xfce", "/usr/bin/xfce4-session"),
}
# The release of the 1.x machines in these tests: not the one of the caramos-ota under test.
OLD_VERSION = "1.5.4.11"
LEDGER = "var/lib/caramos-ota/migrations.json"
ALL_SWEEPS = os.environ.get("CARAMOS_SWEEPS") == "all"
LIB = Path(__file__).resolve().parents[1] / "lib"
PAYLOAD = Path(__file__).resolve().parents[1] / "payload/caramos-branding"
TMPFILES = "usr/lib/tmpfiles.d/caramos-branding.conf"
APPARMOR = "etc/apparmor.d/abstractions/base.d/caramos-branding"
# Each script writes down what it syncs, in TMPDIR (inside the root).
SYNCS = "caramos-qa-syncs"
COUNT_SYNCS = f'''sync() {{ printf '%s\\n' "$*" >> "$TMPDIR/{SYNCS}"; command sync "$@"; }}\n'''

# caramos-ota itself, run from the copy unpacked under the root given as the first argument (-I: neither the host's
# PYTHONPATH nor the current folder; -B: no __pycache__ in the root).
OTA = """
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
sys.path.insert(0, str(root / "usr/lib/python3/dist-packages"))
from caramos_ota import series, trial
from caramos_ota.release_metadata import PRODUCT_VERSION
from caramos_ota_update import identity
command = sys.argv[2]
if command == "contents":
    version = sys.argv[3] if len(sys.argv) > 3 else PRODUCT_VERSION
    contents = {edition: identity.identity_contents(version, edition, series.here(root), bool(trial.number(root)))
                for edition in ("Cinnamon", "Xfce")}
    print(json.dumps({"version": version, "contents": contents}))
elif command == "write":
    version, edition = sys.argv[3], sys.argv[4]
    mode = sys.argv[5] if len(sys.argv) > 5 else None
    print(json.dumps({"mode": identity.identity_mode(root), "written": [
        str(path) for path in identity.write_identity(version, root=root, mode=mode, edition=edition)]}))
"""


def original(name: str, edition: str = "Cinnamon") -> str:
    """Linux Mint 22.3's file, from the reference copies that caramos-branding ships."""
    folder = f"22.3-{edition.lower()}" if name == "info" else "22.3"
    return (ORIGINALS / folder / TARGETS[name].lstrip("/")).read_text(encoding="utf-8")


def md5(text: str | bytes) -> str:
    return hashlib.md5(text if isinstance(text, bytes) else text.encode()).hexdigest()


def run_ota(base: Path, *args: str) -> dict:
    result = subprocess.run(
        ["python3", "-IB", "-c", OTA, str(base), *args],
        env={"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8"},
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(f"caramos-ota {' '.join(args)} failed:\n{result.stdout}{result.stderr}")
    return json.loads(result.stdout)


def repack(
    deb: Path,
    folder: Path,
    label: str,
    *,
    version: str | None = None,
    without: str | None = None,
    prelude: str | None = None,
) -> Path:
    """The same package with another Version, without one relation of its Depends, or with lines at the start of its
    preinst and postinst."""
    tree = folder / f"{deb.stem}-{label}-tree"
    subprocess.run(["dpkg-deb", "-R", str(deb), str(tree)], check=True)
    control = tree / "DEBIAN/control"
    text = control.read_text(encoding="utf-8")
    if version is not None:
        text = re.sub(r"^Version: .*$", f"Version: {version}", text, flags=re.MULTILINE)
    if without is not None:
        changed = re.sub(rf"{re.escape(without)} \([^)]*\),\s*", "", text)
        if changed == text:
            raise AssertionError(f"{deb.name} does not depend on {without}")
        text = changed
    control.write_text(text, encoding="utf-8")
    for script in ("preinst", "postinst") if prelude is not None else ():
        path = tree / "DEBIAN" / script
        first, _, rest = path.read_text(encoding="utf-8").partition("\n")
        path.write_text(f"{first}\n{prelude}{rest}", encoding="utf-8")
    target = folder / f"{deb.stem}-{label}.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(tree), str(target)], check=True, capture_output=True)
    shutil.rmtree(tree)
    return target


def deb_of(package: str, found: list[Path]) -> Path:
    matches = [deb for deb in found if deb.name.startswith(f"{package}_")]
    if len(matches) != 1:
        raise FileNotFoundError(f"expected one {package}_*.deb, found {[deb.name for deb in matches]}")
    return matches[0]


def logged(result: subprocess.CompletedProcess[str], prefix: str) -> list[str]:
    return [line for line in result.stdout.splitlines() if line.startswith(prefix)]


class IdentityCase(unittest.TestCase):
    """Fake packages and prepared roots for the whole class; each test works on copies of the roots."""

    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("fakeroot")
        found = debs()
        cls.branding = deb_of(BRANDING, found)
        cls.common = deb_of(COMMON, found)
        cls.ota = ota_deb()
        tmp = tempfile.TemporaryDirectory(prefix="caramos-identity-")
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name)
        # On the disk, not in /dev/shm: a sweep makes a root of about 40 MB for each point, and memory is what the
        # machines that run these tests have least of.
        fast = tempfile.TemporaryDirectory(prefix="caramos-identity-roots-")
        cls.addClassCleanup(fast.cleanup)
        cls.fast = Path(fast.name)
        cls.count = 0
        cls.debs = cls.tmp / "debs"
        cls.debs.mkdir()
        files = {TARGETS[name]: original(name) for name in BASE_FILES} | {"/etc/os-release": ("../usr/lib/os-release",)}
        cls.base_files_1 = make_deb(cls.debs, "base-files", files, version="13.0ubuntu1")
        cls.files_2 = {name: original(name).replace("22.3", "22.3.1") for name in BASE_FILES}
        files_2 = {TARGETS[name]: text for name, text in cls.files_2.items()}
        cls.base_files_2 = make_deb(
            cls.debs, "base-files", files_2 | {"/etc/os-release": ("../usr/lib/os-release",)}, version="13.0ubuntu2"
        )
        # A release whose files no reference copy has.
        other = {TARGETS[name]: original(name).replace("22.3", "22.4") for name in BASE_FILES}
        cls.base_files_other = make_deb(
            cls.debs, "base-files", other | {"/etc/os-release": ("../usr/lib/os-release",)}, version="14.0"
        )
        cls.mint_info = {
            edition: make_deb(cls.debs, package, {TARGETS["info"]: original("info", edition)}, version="2025.12.1")
            for edition, (package, _) in EDITIONS.items()
        }
        cls.branding_2 = repack(cls.branding, cls.debs, "v2", version=cls.version_of(cls.branding) + "+2")
        cls.ota_tree = cls.tmp / "ota"
        subprocess.run(["dpkg-deb", "-x", str(cls.ota), str(cls.ota_tree)], check=True)
        answer = run_ota(cls.ota_tree, "contents")
        cls.product_version, cls.contents = answer["version"], answer["contents"]
        cls.prepared: dict[tuple[str, str, str], Path] = {}

    @staticmethod
    def version_of(deb: Path) -> str:
        return subprocess.run(
            ["dpkg-deb", "-f", str(deb), "Version"], capture_output=True, text=True, check=True
        ).stdout.strip()

    # --- roots -----------------------------------------------------------------------------------------------------

    def prepare(self, machine: str, edition: str, base_files: str) -> Path:
        """A root of that kind with caramos-settings-common installed, made once per class."""
        key = (machine, edition, base_files)
        if key not in self.prepared:
            cls = type(self)
            cls.count += 1
            base = self.fast / f"prepared{cls.count}"
            root = FakeRoot(base)
            try:
                root.extract(self.ota)
                root.install({"1": self.base_files_1, "other": self.base_files_other}[base_files])
                root.install(self.mint_info[edition])
                root.write(EDITIONS[edition][1], "", 0o755)
                if machine == "1.x":
                    run_ota(root.base, "write", OLD_VERSION, edition, "direct")
                root.install(self.common)
            finally:
                root.close()
            self.prepared[key] = base
        return self.prepared[key]

    def root(
        self, machine: str = "Mint", edition: str = "Cinnamon", *, traced: bool = False, base_files: str = "1"
    ) -> FakeRoot:
        """A copy of the prepared root."""
        cls = type(self)
        cls.count += 1
        parent = self.tmp if traced else self.fast
        target = parent / f"root{cls.count}"
        subprocess.run(["cp", "-a", "--", str(self.prepare(machine, edition, base_files)), str(target)], check=True)
        self.addCleanup(shutil.rmtree, target, ignore_errors=True)
        root = FakeRoot(target, traced=traced)
        self.addCleanup(root.close)
        return root

    @staticmethod
    def drop(root: FakeRoot) -> None:
        """A root that is no longer needed goes at once, not at the end of the test."""
        root.close()
        shutil.rmtree(root.base, ignore_errors=True)

    def folder(self) -> Path:
        cls = type(self)
        cls.count += 1
        folder = self.tmp / f"debs{cls.count}"
        folder.mkdir()
        return folder

    # --- assertions ------------------------------------------------------------------------------------------------

    def ok(self, result: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
        self.assertEqual(result.returncode, 0, f"{result.stdout}{result.stderr}")
        return result

    def on_disk(self, root: FakeRoot, path: str) -> Path:
        return root._on_disk(path)

    def assert_whole(self, root: FakeRoot, label: str) -> None:
        """Each of the five paths, and /etc/os-release, reads as a regular file with content, for every account: no link
        leads nowhere."""
        for path in [*TARGETS.values(), "/etc/os-release"]:
            file = self.on_disk(root, path)
            self.assertTrue(file.is_file() and not file.is_symlink(), f"{label}: {path} leads to no file ({file})")
            self.assertGreater(file.stat().st_size, 0, f"{label}: {path} is empty")
            self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o644, f"{label}: the mode of {path}")

    def assert_caramos(self, root: FakeRoot, edition: str = "Cinnamon", label: str = "") -> None:
        """CaramOS's text at the five paths, each a relative link to its own file, Mint's originals beside them."""
        texts = self.contents[edition]
        for name, path in TARGETS.items():
            with self.subTest(label=label, path=path):
                link = root.base / path.lstrip("/")
                self.assertTrue(link.is_symlink(), f"{label}: {path} is no link")
                self.assertFalse(os.readlink(link).startswith("/"), os.readlink(link))
                self.assertEqual(self.on_disk(root, path), root.base / f"{IDENTITY}/{name}".lstrip("/"))
                self.assertEqual(root.read(path), texts[name], label)
                self.assertEqual(root.diversions().get(path), (f"{path}.distrib", BRANDING))
        self.assertEqual(os.readlink(root.base / "etc/os-release"), "../usr/lib/os-release")
        self.assertEqual(root.read("/etc/os-release"), texts["os-release"])

    def assert_originals(self, root: FakeRoot, edition: str = "Cinnamon", label: str = "") -> None:
        """Each .distrib has the md5 that dpkg records for it."""
        for name, path in TARGETS.items():
            owner = EDITIONS[edition][0] if name == "info" else "base-files"
            with self.subTest(label=label, path=path):
                distrib = root.base / f"{path}.distrib".lstrip("/")
                self.assertTrue(distrib.is_file() and not distrib.is_symlink(), f"{label}: no {path}.distrib")
                self.assertEqual(md5(distrib.read_bytes()), self.recorded(root, owner, path), label)

    def recorded(self, root: FakeRoot, owner: str, path: str) -> str:
        """The md5 dpkg records for the path: the Conffiles entry, else the package's md5sums."""
        query = ["dpkg-query", f"--admindir={root.admindir}", "-W", "-f", "${Conffiles}\n", owner]
        conffiles = subprocess.run(query, capture_output=True, text=True, check=True).stdout
        for line in conffiles.splitlines():
            fields = line.split()
            if fields[:1] == [path]:
                return fields[1]
        md5sums = (root.admindir / f"info/{owner}.md5sums").read_text(encoding="utf-8")
        for line in md5sums.splitlines():
            sum_, _, name = line.partition("  ")
            if f"/{name}" == path:
                return sum_
        raise AssertionError(f"dpkg records no md5 for {path} of {owner}")

    def diverted(self, root: FakeRoot) -> dict[str, str]:
        """Our package's diversions: target -> new path. caramos-settings-common has some of its own."""
        return {path: renamed for path, (renamed, package) in root.diversions().items() if package == BRANDING}

    def assert_given_back(self, root: FakeRoot, texts: dict[str, str | None], label: str = "") -> None:
        """No diversion of ours, no .distrib, nothing of /etc/caramos; each path holds the text given, or is missing (None)."""
        self.assertEqual(self.diverted(root), {}, label)
        self.assertFalse((root.base / "etc/caramos").exists(), label)
        for name, path in TARGETS.items():
            with self.subTest(label=label, path=path):
                file = root.base / path.lstrip("/")
                self.assertFalse(os.path.lexists(f"{file}.distrib"), f"{label}: {path}.distrib")
                if texts[name] is None:
                    self.assertFalse(os.path.lexists(file), f"{label}: {path}")
                else:
                    self.assertFalse(file.is_symlink(), f"{label}: {path}")
                    self.assertEqual(root.read(path), texts[name], label)

    def mint_texts(self, edition: str = "Cinnamon") -> dict[str, str | None]:
        return {name: original(name, edition) for name in TARGETS}

    def old_texts(self, edition: str = "Cinnamon") -> dict[str, str]:
        return run_ota(self.ota_tree, "contents", OLD_VERSION)["contents"][edition]

    def copies(self, build: Callable[[], FakeRoot]) -> Callable[[], FakeRoot]:
        """A function that gives a new copy of the root that `build` makes, which runs once."""
        made: list[FakeRoot] = []

        def copy() -> FakeRoot:
            if not made:
                made.append(build())
            # Not counted: the processes of a sweep each make their own.
            target = Path(tempfile.mkdtemp(prefix="copy-", dir=self.fast))
            subprocess.run(["cp", "-a", "-T", "--", str(made[0].base), str(target)], check=True)
            self.addCleanup(shutil.rmtree, target, ignore_errors=True)
            root = FakeRoot(target)
            self.addCleanup(root.close)
            return root

        return copy


class IdentityTests(IdentityCase):
    def test_ms18_originals(self) -> None:
        for machine in ("Mint", "1.x"):
            for edition in EDITIONS:
                label = f"{machine} {edition}"
                root = self.root(machine, edition, traced=True)
                before = {name: root.read(path) for name, path in TARGETS.items()}
                self.ok(root.dpkg("--install", str(self.branding)))
                self.assertEqual(root.status(BRANDING), "ii")
                self.assert_caramos(root, edition, label)
                self.assert_originals(root, edition, label)
                self.assertEqual(root.outside(root.writes), [])
                if machine == "Mint":
                    self.assertEqual(before, self.mint_texts(edition))
                else:
                    self.assertEqual(before, self.old_texts(edition))

    def test_ms18_update_asks_nothing(self) -> None:
        root = self.root(traced=True)
        root.install(self.branding)
        # No UNATTENDED: dpkg's standard input is closed, so a question would be an error.
        self.ok(root.dpkg("--install", str(self.base_files_2)))
        for name, text in self.files_2.items():
            path = TARGETS[name]
            self.assertEqual(root.read(f"{path}.distrib"), text)
            self.assertEqual(root.read(path), self.contents["Cinnamon"][name])
        self.assertEqual(root.read("/etc/os-release"), self.contents["Cinnamon"]["os-release"])
        self.assert_originals(root)

    def test_ms18_unknown_release(self) -> None:
        root = self.root("1.x", base_files="other")
        old = self.old_texts()
        result = self.ok(root.dpkg("--install", str(self.branding)))
        said = logged(result, "original: ")
        for name in BASE_FILES:
            path = TARGETS[name]
            self.assertIn(f"original: no copy of {path} matches {self.recorded(root, 'base-files', path)}, left as it is",
                          said)
            self.assertEqual(root.read(f"{path}.distrib"), old[name])
            self.assertEqual(root.read(path), self.contents["Cinnamon"][name])

    def test_id03_new_file_not_a_write_through(self) -> None:
        root = self.root()
        root.install(self.branding)
        own = root.base / f"{IDENTITY}/issue".lstrip("/")
        link = root.base / "etc/issue"
        distrib = root.base / "etc/issue.distrib"
        before = (own.stat().st_ino, os.readlink(link), distrib.stat().st_ino, distrib.stat().st_mtime_ns)
        answer = run_ota(root.base, "write", "99.0", "Cinnamon")
        self.assertEqual(answer["mode"], "diverted")
        self.assertNotEqual(own.stat().st_ino, before[0])
        self.assertEqual(os.readlink(link), before[1])
        self.assertEqual((distrib.stat().st_ino, distrib.stat().st_mtime_ns), before[2:])
        self.assertEqual(root.read("/etc/issue"), "CaramOS 99.0 \\n \\l\n")
        self.assertEqual(root.read("/etc/issue.distrib"), original("issue"))

    def test_removed_and_purged(self) -> None:
        for machine in ("Mint", "1.x"):
            root = self.root(machine, traced=True)
            root.install(self.branding)
            root.write("/etc/caramos/theirs", "not of this package\n")
            root.write(f"{IDENTITY}/theirs", "not of this package\n")
            self.ok(root.dpkg("--purge", BRANDING))
            self.assertEqual(root.status(BRANDING), "")
            # What is not of this package stays, and with it the folders; only its own files go.
            left = sorted(path.relative_to(root.base).as_posix() for path in (root.base / "etc/caramos").rglob("*"))
            self.assertEqual(left, ["etc/caramos/identity", "etc/caramos/identity/theirs", "etc/caramos/theirs"])
            shutil.rmtree(root.base / "etc/caramos")
            # Mint's files, also on a 1.x machine: the originals were put back.
            self.assert_given_back(root, self.mint_texts(), machine)
            self.assertEqual(root.read("/etc/os-release"), original("os-release"))
            # caramos-ota's writer works as on 1.x again: through base-files' link, in place.
            answer = run_ota(root.base, "write", "99.0", "Cinnamon")
            self.assertEqual(answer["mode"], "direct")
            self.assertFalse((root.base / "usr/lib/os-release").is_symlink())
            self.assertIn('PRETTY_NAME="CaramOS 99.0 Cinnamon', root.read("/etc/os-release"))
            self.assertFalse((root.base / "etc/caramos").exists())

    def test_removed_with_a_locked_original(self) -> None:
        # A person locked one of Mint's originals (chattr +i): the path gets a copy of it, and dpkg goes on.
        for path in (TARGETS["os-release"], TARGETS["issue"]):
            with self.subTest(path):
                points = frozen_points(f"{path}.distrib")
                root = self.root()
                root.install(self.branding)
                root.install(repacked(self.branding, self.folder(), "+2", lambda tree: add_points(tree, points)))
                self.assert_caramos(root)
                result = self.ok(root.dpkg("--purge", BRANDING))
                self.assertIn(f"divert: {path}.distrib cannot be changed, left alone\n", result.stdout)
                file = root.base / f"{path}.distrib".lstrip("/")
                self.assertEqual(file.read_text(encoding="utf-8"), root.read(path))
                file.unlink()
                self.assert_given_back(root, self.mint_texts())

    def test_all_files_taken_by_another_package(self) -> None:
        # dpkg lets the package disappear without a prerm: Mint's name is back all the same, and no link leads nowhere.
        root = self.root()
        root.install(self.branding)
        self.ok(root.dpkg("--force-overwrite", "--install", str(usurper(self.branding, self.folder()))))
        self.assertNotIn(root.status(BRANDING), ("ii", "iU"))
        self.assert_whole(root, "disappeared")
        self.assertFalse((root.base / "etc/caramos").exists(), "our own files stay, and nothing leads to them")
        self.assert_given_back(root, self.mint_texts())

    def test_missing_identity_file(self) -> None:
        self.missing_identity_file("Mint")

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_missing_identity_file_1x(self) -> None:
        self.missing_identity_file("1.x")

    def missing_identity_file(self, *machines: str) -> None:
        for machine in machines:
            for name, path in TARGETS.items():
                for how in ("deleted", "empty"):
                    label = f"{machine}, {path} {how}"
                    with self.subTest(label):
                        root = self.root(machine)
                        if how == "deleted":
                            (root.base / path.lstrip("/")).unlink()
                        else:
                            (root.base / path.lstrip("/")).write_bytes(b"")
                        result = self.ok(root.dpkg("--install", str(self.branding)))
                        # Nothing to copy, and no original yet: the stand-in, until caramos-ota wrote the file.
                        self.assertIn(f"identity: {path} says only ", result.stdout, label)
                        self.assert_caramos(root, label=label)
                        self.ok(root.dpkg("--remove", BRANDING))
                        expected = self.mint_texts()
                        if how == "deleted":
                            expected[name] = None  # as it was
                        self.assertEqual(self.diverted(root), {}, label)
                        for other, text in expected.items():
                            file = root.base / TARGETS[other].lstrip("/")
                            if text is None:
                                self.assertFalse(os.path.lexists(file), label)
                            else:
                                self.assertEqual(root.read(TARGETS[other]), text, label)
                    with self.subTest(f"{label}, package already there"):
                        root = self.root(machine)
                        root.install(self.branding)
                        own = root.base / f"{IDENTITY}/{name}".lstrip("/")
                        if how == "deleted":
                            own.unlink()
                        else:
                            own.write_bytes(b"")
                        self.ok(root.dpkg("--install", str(self.branding)))
                        self.assert_caramos(root, label=label)
                        self.assert_originals(root, label=label)

    def test_identity_folder_deleted(self) -> None:
        # An administrator whose new files are closed to others: every program has to read these all the same.
        closed = repack(self.branding, self.folder(), "umask", prelude="umask 077\n")
        failing = failpoints(closed, self.folder())
        for machine in ("Mint", "1.x"):
            root = self.root(machine)
            root.install(self.branding)
            # Between the preinst and caramos-ota's writer the links lead to Mint's originals, not to a stand-in.
            shutil.rmtree(root.base / "etc/caramos")
            self.assertNotEqual(root.dpkg("--install", str(failing), fail_at="postinst").returncode, 0)
            self.assert_whole(root, machine)
            self.assertEqual({name: root.read(path) for name, path in TARGETS.items()}, self.mint_texts(), machine)
            for deb in (self.branding, self.branding_2):
                shutil.rmtree(root.base / "etc/caramos")
                result = self.ok(root.dpkg("--install", str(deb)))
                self.assertIn("identity: /usr/lib/os-release is missing, empty or unreadable, passed over",
                              result.stdout)
                self.assert_caramos(root, label=f"{machine} {deb.name}")
                self.assert_originals(root, label=f"{machine} {deb.name}")

    def test_configure_order_seeds_the_ledger(self) -> None:
        # Both real packages unpacked, then configured with their names in both orders: the Depends of branding on
        # common makes dpkg configure common first, whose seed must find no /etc/caramos-release.
        cut = repack(self.branding, self.folder(), "cut", without=COMMON)
        for deb, order, seeded in (
            (self.branding, (COMMON, BRANDING), True),
            (self.branding, (BRANDING, COMMON), True),
            (cut, (BRANDING, COMMON), False),
        ):
            with self.subTest(deb=deb.name, order=order):
                tmp = tempfile.TemporaryDirectory(prefix="caramos-identity-order-", dir=self.fast)
                self.addCleanup(tmp.cleanup)
                root = FakeRoot(Path(tmp.name))
                self.addCleanup(root.close)
                root.extract(self.ota)
                root.install(self.base_files_1, self.mint_info["Cinnamon"])
                root.write("/usr/bin/cinnamon", "", 0o755)
                self.ok(root.dpkg("--unpack", str(self.common), str(deb)))
                self.ok(root.dpkg("--configure", *order))
                self.assertTrue((root.base / "etc/caramos-release").is_file())
                ledger = root.base / LEDGER
                if seeded:
                    self.assertIn("seeded", json.loads(ledger.read_text(encoding="utf-8")))
                else:
                    self.assertFalse(ledger.exists())

    def test_persons_login_text_kept(self) -> None:
        mine = {"issue": "Phòng máy 3 \\n \\l\n", "issue.net": "Phòng máy 3\n"}
        root = self.root(traced=True)
        for name, text in mine.items():
            root.write(TARGETS[name], text)
        result = self.ok(root.dpkg("--install", str(self.branding)))
        for name, text in mine.items():
            path = TARGETS[name]
            self.assertEqual(root.read(f"{path}.dpkg-old"), text)
            self.assertIn(f"identity: a person's own text in {path}, a copy is kept as {path}.dpkg-old", result.stdout)
            self.assertFalse(os.path.lexists(root.base / f"{path}.distrib.dpkg-old".lstrip("/")))
        self.assert_caramos(root)
        self.assert_originals(root)
        # The next update leaves it alone, and so does the removal.
        self.ok(root.dpkg("--install", str(self.branding_2)))
        self.ok(root.dpkg("--remove", BRANDING))
        for name, text in mine.items():
            self.assertEqual(root.read(f"{TARGETS[name]}.dpkg-old"), text)
        # Installed again (its own files are still there): a text the person wrote in between is kept as well.
        root.write("/etc/issue", "Phòng máy 4 \\n \\l\n")
        self.ok(root.dpkg("--install", str(self.branding)))
        self.assertEqual(root.read("/etc/issue.dpkg-old"), "Phòng máy 4 \\n \\l\n")
        self.assertEqual(root.read("/etc/issue"), self.contents["Cinnamon"]["issue"])
        # The purge leaves what is the person's.
        self.ok(root.dpkg("--purge", BRANDING))
        self.assertEqual(root.read("/etc/issue.dpkg-old"), "Phòng máy 4 \\n \\l\n")
        self.assertEqual(root.read("/etc/issue.net.dpkg-old"), mine["issue.net"])

    def test_persons_login_text_edited_twice(self) -> None:
        # Twice in a row a person puts a text of their own in the place of our link: lib/divert.sh keeps each at a name
        # of its own, and this package neither deletes the first nor keeps the second again.
        root = self.root()
        root.install(self.branding)
        texts = ("Phòng máy A \\n \\l\n", "Phòng máy B \\n \\l\n")
        kept = ("/etc/issue.dpkg-old", "/etc/issue.1.dpkg-old")
        for text, deb, name in zip(texts, (self.branding_2, self.branding), kept, strict=True):
            (root.base / "etc/issue").unlink()
            root.write("/etc/issue", text)
            result = self.ok(root.dpkg("--install", str(deb)))
            self.assertEqual(root.read(name), text)
            self.assertNotIn("a person's own text", result.stdout)
            self.assert_caramos(root, label=name)
        self.assertEqual(root.read(kept[0]), texts[0])
        self.assertEqual(self.kept(root), list(map(os.path.basename, reversed(kept))))

    def test_persons_login_text_next_to_an_older_one(self) -> None:
        # The names a person's older files have stay theirs: the new one takes the first free name, and the log says it.
        root = self.root()
        root.install(self.branding)
        self.ok(root.dpkg("--remove", BRANDING))
        root.write("/etc/issue", "Phòng máy C \\n \\l\n")
        self.assertNotEqual(root.dpkg("--install", str(failpoints(self.branding, self.folder())),
                                      fail_at="postinst").returncode, 0)
        for name in ("issue.dpkg-old", "issue.distrib.dpkg-old"):
            root.write(f"/etc/{name}", f"older, {name}\n")
        result = self.ok(root.dpkg("--install", str(self.branding)))
        self.assertIn("identity: a person's own text in /etc/issue, a copy is kept as /etc/issue.1.dpkg-old", result.stdout)
        self.assertEqual(root.read("/etc/issue.1.dpkg-old"), "Phòng máy C \\n \\l\n")
        self.assertEqual({root.read(f"/etc/{name}") for name in self.kept(root)},
                         {"older, issue.dpkg-old\n", "older, issue.distrib.dpkg-old\n", "Phòng máy C \\n \\l\n"})

    def test_persons_login_text_with_a_local_diversion(self) -> None:
        # An administrator diverts /usr/lib/os-release, so caramos-ota writes in its direct mode: through our link into
        # the own file, in place. The person's text is a file of its own by then.
        root = self.root()
        root.write("/etc/issue", "Phòng máy 3 \\n \\l\n")
        divert = ["dpkg-divert", f"--admindir={root.admindir}", f"--instdir={root.base}", "--local", "--no-rename"]
        divert += ["--divert", "/usr/lib/os-release.admin", "--add", "/usr/lib/os-release"]
        subprocess.run(divert, check=True, capture_output=True, env=root.env())
        result = self.ok(root.dpkg("--install", str(self.branding)))
        self.assertIn("identity: direct, ", result.stdout)
        self.assertIn("identity: a person's own text in /etc/issue, a copy is kept as /etc/issue.dpkg-old", result.stdout)
        self.assertEqual(root.read("/etc/issue"), self.contents["Cinnamon"]["issue"])
        self.assertEqual(root.read("/etc/issue.dpkg-old"), "Phòng máy 3 \\n \\l\n")
        self.assertEqual((root.base / "etc/issue.dpkg-old").stat().st_nlink, 1)
        self.assertEqual(root.diversions()["/usr/lib/os-release"], ("/usr/lib/os-release.admin", "LOCAL"))

    def test_persons_login_text_in_a_path_left_alone(self) -> None:
        # An administrator's own diversion of /etc/issue: our link does not come there and the text stays in use, so the
        # log must not say that it is gone. The copy is made all the same: with a diversion of /usr/lib/os-release too,
        # caramos-ota's direct mode writes over /etc/issue in place.
        root = self.root()
        text = "Phòng máy 5 \\n \\l\n"
        divert = ["dpkg-divert", f"--admindir={root.admindir}", f"--instdir={root.base}", "--local", "--no-rename"]
        divert += ["--divert", "/etc/issue.admin", "--add", "/etc/issue"]
        subprocess.run(divert, check=True, capture_output=True, env=root.env())
        root.write("/etc/issue", text)
        result = self.ok(root.dpkg("--install", str(self.branding)))
        self.assertIn("identity: a person's own text in /etc/issue, a copy is kept as /etc/issue.dpkg-old", result.stdout)
        self.assertFalse((root.base / "etc/issue").is_symlink())
        self.assertEqual([root.read(path) for path in ("/etc/issue", "/etc/issue.dpkg-old")], [text, text])

    def test_mint_text_of_the_version_before(self) -> None:
        # base-files updated in the same dpkg run: what the preinst copied is no longer what dpkg records.
        root = self.root()
        result = self.ok(root.dpkg("--install", str(self.base_files_2), str(self.branding)))
        self.assertEqual(root.read("/etc/issue.distrib"), self.files_2["issue"])
        self.assertNotIn("a person's own text", result.stdout)
        self.assertEqual(self.kept(root), [])
        self.assert_caramos(root)

    def test_whose_login_text(self) -> None:
        # caramos_login_text, asked by the preinst and the postinst (lib/identity.sh).
        folder = self.folder()
        (folder / "dpkg").mkdir()
        (folder / "dpkg/status").touch()
        files = {
            True: (
                "CaramOS phong may 3, goi 0123 khi hong \\n \\l\n",
                "CaramOS 3 \\n \\l\n",
                "CaramOS 1.7.0 phong 3\n",
                "CaramOS 1.7.0 \\n \\l\nGọi 0123 khi máy hỏng\n",
                "CaramOS1.7.0\n",
                "\nCaramOS 1.7.0\n",
                "Phòng máy 3\n",
                "Phòng máy 3",
                b"Ph\xf2ng m\xe1y 3\n",
            ),
            False: (
                "CaramOS\n",  # the stand-in of the preinst
                "CaramOS 0.1 \\n \\l\n",  # the overlay
                "CaramOS 22.3\n",  # the first ISO hook
                "CaramOS 1.5.4.12 \\n \\l\n",
                "CaramOS 1.5.4.12\n",
                "CaramOS 1.5.4.12 \\n \\l\n\n",
                "CaramOS 1.7.0~test0-0caramos1 \\n \\l\n",
                "CaramOS 1.5.2.1+test3\n",
                self.contents["Cinnamon"]["issue"],
                original("issue"),
                "",
            ),
        }
        script = '. "$1/common.sh"; . "$1/identity.sh"; caramos_login_text /etc/issue "$2"'
        env = {"PATH": PATH, "DPKG_ROOT": str(folder), "DPKG_ADMINDIR": str(folder / "dpkg")}
        copy = folder / "usr/share/caramos/originals/22.3/etc/issue"
        copy.parent.mkdir(parents=True)
        copy.write_text(original("issue"), encoding="utf-8")
        for persons, texts in files.items():
            for text in texts:
                with self.subTest(text):
                    file = folder / "text"
                    file.write_bytes(text if isinstance(text, bytes) else text.encode())
                    result = subprocess.run(["sh", "-c", script, "sh", str(LIB), str(file)], env=env, text=True,
                                            capture_output=True, check=False)
                    self.assertEqual((result.returncode == 0, result.stderr), (persons, ""))

    def test_synced_before_it_has_its_name(self) -> None:
        # A file that is renamed before it is on the disk can come back from a power cut empty, behind a link.
        root = self.root()
        root.write("/etc/issue", "Phòng máy 3 \\n \\l\n")
        root.install(repack(self.branding, self.folder(), "syncs", prelude=COUNT_SYNCS))
        folder = f"{root.base}{IDENTITY}"
        synced = (root.base / "tmp" / SYNCS).read_text(encoding="utf-8").splitlines()
        expected = [line for name in TARGETS for line in (f"-- {folder}/{name}.caramos-new", f"-- {folder}")]
        self.assertEqual([line for line in synced if folder in line], expected)
        self.assertEqual(synced.count(f"-- {root.base}/etc/issue.dpkg-old.caramos-new"), 1)

    def test_helper_gets_a_root_on_a_real_computer(self) -> None:
        # $DPKG_ROOT is empty there, and the helper refuses an empty --root. No fake root can show it.
        control = self.folder()
        subprocess.run(["dpkg-deb", "-e", str(self.branding), str(control)], check=True)
        calls = [line.strip() for line in (control / "postinst").read_text(encoding="utf-8").splitlines()
                 if re.search(r"caramos-package-helper\" ", line) and "[" not in line]
        self.assertEqual(
            calls, ['"$DPKG_ROOT/usr/lib/caramos-ota/caramos-package-helper" identity --root "${DPKG_ROOT:-/}"']
        )

    def test_apparmor_rule(self) -> None:
        # Every profile with abstractions/base reads this file: a mistake in it would switch all of them off.
        require_tools("apparmor_parser")
        rules = [line for line in (PAYLOAD / APPARMOR).read_text(encoding="utf-8").splitlines()
                 if not line.startswith("#")]
        self.assertEqual(len(rules), 1)
        path, permissions = rules[0].removesuffix(",").split()
        self.assertEqual(permissions, "r")
        for name in TARGETS:
            self.assertTrue(fnmatch.fnmatchcase(f"{IDENTITY}/{name}", path), name)
        profile = self.folder() / "profile"
        text = f'profile caramos-qa /caramos-qa {{\n  include "{PAYLOAD / APPARMOR}"\n}}\n'
        profile.write_text(text, encoding="utf-8")
        result = subprocess.run(["apparmor_parser", "-Q", "-K", str(profile)], capture_output=True, text=True,
                                env={"PATH": PATH}, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def tmpfiles(self, root: FakeRoot) -> None:
        """What systemd does at every start."""
        command = ["systemd-tmpfiles", f"--root={root.base}", "--create", os.path.basename(TMPFILES)]
        result = subprocess.run(command, capture_output=True, text=True, env={"PATH": PATH}, check=False)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    @staticmethod
    def entries(root: FakeRoot) -> dict[str, tuple]:
        """Every entry of the root, with what a write or a chmod would change."""
        found = {}
        for path in root.base.rglob("*"):
            info = path.lstat()
            content = os.readlink(path) if path.is_symlink() else md5(path.read_bytes()) if path.is_file() else None
            found[str(path)] = (info.st_ino, info.st_mode, info.st_mtime_ns, content)
        return found

    def test_tmpfiles_changes_nothing_on_a_whole_system(self) -> None:
        # A new image, unpacked and then configured; then what a person changed there.
        require_tools("systemd-tmpfiles")
        root = self.root()
        self.ok(root.dpkg("--unpack", str(self.branding)))
        before = self.entries(root)
        self.tmpfiles(root)
        self.assertEqual(self.entries(root), before)
        self.ok(root.dpkg("--configure", BRANDING))
        victim = root.base / "home/victim"
        victim.parent.mkdir()
        folder = root.base / IDENTITY.lstrip("/")
        for change in ("nothing", "own text", "an empty file", "a closed folder", "a link", "a link to nowhere"):
            with self.subTest(change):
                own = folder / "issue"
                if change == "own text":
                    own.write_text("Phòng máy 3\n", encoding="utf-8")
                elif change == "an empty file":
                    own.write_bytes(b"")
                elif change == "a closed folder":
                    folder.chmod(0o700)
                elif change.startswith("a link"):
                    own.unlink()
                    own.symlink_to(victim)
                    if change == "a link":
                        victim.write_text("keep\n", encoding="utf-8")
                        victim.chmod(0o600)  # the mode of what a link leads to is not set either
                    else:
                        victim.unlink()
                before = self.entries(root)
                self.tmpfiles(root)
                self.assertEqual(self.entries(root), before)

    def test_tmpfiles_brings_the_name_back(self) -> None:
        require_tools("systemd-tmpfiles")
        root = self.root()
        snapshot = self.folder() / "etc"
        subprocess.run(["cp", "-a", "--", str(root.base / "etc"), str(snapshot)], check=True)
        root.install(self.branding)
        with self.subTest("/etc/caramos deleted"):
            shutil.rmtree(root.base / "etc/caramos")
            self.tmpfiles(root)
            self.assert_whole(root, "/etc/caramos deleted")
            self.assertEqual({name: root.read(path) for name, path in TARGETS.items()}, self.mint_texts())
        with self.subTest("a file that only root may read"):
            root._on_disk("/etc/os-release").chmod(0o600)
            self.tmpfiles(root)
            self.assert_whole(root, "0600")
        with self.subTest("/etc restored alone"):
            shutil.rmtree(root.base / "etc")
            subprocess.run(["cp", "-a", "--", str(snapshot), str(root.base / "etc")], check=True)
            self.tmpfiles(root)
            # The other four are the snapshot's own files, and their originals are gone: nothing to bring back.
            self.assert_whole(root, "/etc restored")
            self.assertEqual(root.read("/etc/os-release"), original("os-release"))
            self.assertEqual(os.listdir(root.base / IDENTITY.lstrip("/")), ["os-release"])
        # CaramOS's own text comes with the next update.
        self.ok(root.dpkg("--install", str(self.branding_2)))
        self.assert_caramos(root)
        self.assert_originals(root)

    def kept(self, root: FakeRoot) -> list[str]:
        """The files kept next to the login texts."""
        return sorted(path.name for path in (root.base / "etc").glob("issue*") if path.name.endswith(".dpkg-old"))

    def test_no_copy_of_mint_or_caramos_text(self) -> None:
        for machine in ("Mint", "1.x"):
            root = self.root(machine)
            self.ok(root.dpkg("--install", str(self.branding)))
            for path in (TARGETS["issue"], TARGETS["issue.net"]):
                self.assertFalse(os.path.lexists(root.base / f"{path}.dpkg-old".lstrip("/")), machine)

    def test_etc_restored_from_before(self) -> None:
        # Timeshift put back an /etc from before the package came; dpkg's database (in /var) and /usr stayed. The next
        # update of caramos-branding repairs it.
        for machine in ("Mint", "1.x"):
            root = self.root(machine)
            snapshot = self.tmp / f"etc-{machine}"
            subprocess.run(["cp", "-a", "--", str(root.base / "etc"), str(snapshot)], check=True)
            root.install(self.branding)
            shutil.rmtree(root.base / "etc")
            subprocess.run(["cp", "-a", "--", str(snapshot), str(root.base / "etc")], check=True)
            self.ok(root.dpkg("--install", str(self.branding_2)))
            self.assert_caramos(root, label=machine)
            self.assert_originals(root, label=machine)
            self.ok(root.dpkg("--purge", BRANDING))
            self.assert_given_back(root, self.mint_texts(), machine)


REMOVE = ("--remove", BRANDING)
PURGE = ("--purge", "--force-remove-reinstreq", BRANDING)


# What a sweep does at one point: a function of the test that runs, which the forked processes find here.
point_of_sweep: Callable[[int], bool]


def at_point(number: int) -> bool:
    return point_of_sweep(number)


class EveryMomentTests(IdentityCase):
    """TC-MS-20: no moment in which one of the five paths is missing or leads nowhere."""

    def sweep(
        self,
        prepare: Callable[[], FakeRoot],
        args: tuple[str, ...],
        finish: Callable[[FakeRoot, str], None],
        label: str,
    ) -> None:
        """Kill the call before each command that changes a file, then finish what it was doing. Four points at a time:
        a root in memory is about 40 MB."""

        def point(number: int) -> bool:
            root = prepare()
            result = root.dpkg(*args, kill_at=number)
            where = f"{label}, kill_at={number}"
            # A failed subTest is recorded in this process, where nobody reads it: here it has to raise.
            with mock.patch.object(self, "subTest", lambda *_, **__: nullcontext()):
                self.assert_whole(root, where)
                finish(root, where)
                if result.returncode != KILLED:
                    self.ok(result)
            self.drop(root)
            return result.returncode == KILLED

        global point_of_sweep
        point_of_sweep = point
        self.drop(prepare())  # the root that the processes copy
        workers = pool_workers(4)
        killed: list[bool] = []
        with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork")) as pool:
            while not killed or killed[-1]:
                killed += pool.map(at_point, range(len(killed) + 1, len(killed) + workers + 1))
        number = killed.index(False)
        self.assertGreater(number, 0, f"{label}: no call was killed")
        self.assertNotIn(True, killed[number:], f"{label}: killed after a call that ended by itself")

    def failures(
        self,
        prepare: Callable[[], FakeRoot],
        deb: Path,
        finish: Callable[[FakeRoot, str], None],
        label: str,
        points: tuple[str, ...] = ("preinst", "kill", "unpack", "postinst"),
    ) -> None:
        for point in points:
            root = prepare()
            result = root.dpkg("--install", str(deb), fail_at=point)
            self.assertNotEqual(result.returncode, 0, f"{label}, fail_at={point}")
            self.assert_whole(root, f"{label}, fail_at={point}")
            finish(root, f"{label}, fail_at={point}")
            self.drop(root)

    def finish_install(self, deb: Path) -> Callable[[FakeRoot, str], None]:
        def finish(root: FakeRoot, point: str) -> None:
            self.ok(root.dpkg("--install", str(deb)))
            self.assert_caramos(root, label=point)
            self.assert_originals(root, label=point)

        return finish

    def finish_removal(self, *args: str) -> Callable[[FakeRoot, str], None]:
        def finish(root: FakeRoot, point: str) -> None:
            self.ok(root.dpkg(*args))
            if "--purge" in args:
                self.assert_given_back(root, self.mint_texts(), point)
            else:
                self.assertEqual(self.diverted(root), {}, point)
                for name, path in TARGETS.items():
                    self.assertEqual(root.read(path), original(name), point)

        return finish

    def installed(self, machine: str, deb: Path) -> FakeRoot:
        root = self.root(machine)
        root.install(deb)
        return root

    def points(self) -> tuple[Path, Path]:
        """This version and the next one, with failure points."""
        folder = self.folder()
        return failpoints(self.branding, folder), failpoints(self.branding_2, folder)

    def test_ms20_install_and_upgrade_fail(self) -> None:
        fp_1, fp_2 = self.points()
        for machine in ("Mint", "1.x"):
            fresh = self.copies(lambda machine=machine: self.root(machine))
            installed = self.copies(lambda machine=machine: self.installed(machine, fp_1))
            self.failures(fresh, fp_1, self.finish_install(fp_1), f"{machine} install")
            self.failures(installed, fp_2, self.finish_install(fp_2), f"{machine} upgrade")

    def install_killed(self, machine: str) -> None:
        fp_1, _ = self.points()
        fresh = self.copies(lambda: self.root(machine))
        self.sweep(fresh, ("--install", str(fp_1)), self.finish_install(fp_1), f"{machine} install")

    def test_ms20_install_killed(self) -> None:
        self.install_killed("Mint")

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_ms20_install_killed_1x(self) -> None:
        self.install_killed("1.x")

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_ms20_upgrade_killed(self) -> None:
        fp_1, fp_2 = self.points()
        for machine in ("Mint", "1.x"):
            installed = self.copies(lambda machine=machine: self.installed(machine, fp_1))
            self.sweep(installed, ("--install", str(fp_2)), self.finish_install(fp_2), f"{machine} upgrade")

    def unpacked_goes(self, machine: str, *args: str) -> None:
        """The next version unpacked, not configured: the links of the last one are there, and dpkg runs no prerm for
        such a package, so the postrm undoes the diversions and must not take their files first."""
        fp_1, fp_2 = self.points()

        def unpacked() -> FakeRoot:
            root = self.installed(machine, fp_1)
            self.ok(root.dpkg("--unpack", str(fp_2)))
            self.assertEqual(root.status(BRANDING), "iU")
            self.assertTrue((root.base / "etc/issue").is_symlink())
            return root

        label = f"{machine} {args[0]} of the unpacked next version"
        self.sweep(self.copies(unpacked), args, self.finish_removal(*args), label)

    def test_ms20_removal_of_an_unpacked_version_killed(self) -> None:
        self.unpacked_goes("Mint", *REMOVE)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_ms20_removal_of_an_unpacked_version_killed_1x(self) -> None:
        self.unpacked_goes("1.x", *REMOVE)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_ms20_purge_of_an_unpacked_version_killed(self) -> None:
        for machine in ("Mint", "1.x"):
            self.unpacked_goes(machine, *PURGE)

    def installed_goes(self, *args: str) -> None:
        fp_1, _ = self.points()
        for machine in ("Mint", "1.x"):
            installed = self.copies(lambda machine=machine: self.installed(machine, fp_1))
            self.sweep(installed, args, self.finish_removal(*args), f"{machine} {args[0]}")

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_ms20_removal_killed(self) -> None:
        self.installed_goes(*REMOVE)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_ms20_purge_killed(self) -> None:
        self.installed_goes(*PURGE)

    @unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")
    def test_ms20_purge_after_the_removal_killed(self) -> None:
        fp_1, _ = self.points()
        for machine in ("Mint", "1.x"):

            def removed(machine: str = machine) -> FakeRoot:
                root = self.installed(machine, fp_1)
                self.ok(root.dpkg(*REMOVE))
                return root

            self.sweep(self.copies(removed), PURGE, self.finish_removal(*PURGE), f"{machine} purge after the removal")

    def test_ms20_base_files_update(self) -> None:
        folder = self.folder()
        fp_1 = failpoints(self.branding, folder)
        base_files_2 = failpoints(self.base_files_2, folder)
        installed = self.copies(lambda: self.installed("Mint", fp_1))

        def finish(root: FakeRoot, point: str) -> None:
            self.ok(root.dpkg("--install", str(base_files_2)))
            for name, text in self.files_2.items():
                self.assertEqual(root.read(f"{TARGETS[name]}.distrib"), text, point)
                self.assertEqual(root.read(TARGETS[name]), self.contents["Cinnamon"][name], point)

        self.failures(installed, base_files_2, finish, "base-files update")
        # Killed in caramos-branding's own update in the same dpkg run, after base-files was unpacked.
        self.sweep(
            installed,
            ("--install", str(base_files_2), str(failpoints(self.branding_2, folder))),
            finish,
            "base-files and caramos-branding",
        )


if __name__ == "__main__":
    unittest.main()
