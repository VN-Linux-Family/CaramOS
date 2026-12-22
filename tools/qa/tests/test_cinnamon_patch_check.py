"""Tests for cinnamon_patch_check: the newest package across Packages files, and every patch against a root."""

from __future__ import annotations

import gzip
import hashlib
import http.client
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import zlib
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import cinnamon_patch_check
from caramos_ota_update import cinnamon_patches

# 6.6.10 is newer than 6.6.4, but sorts below it as text.
BACKPORT = (
    "Package: cinnamon\n"
    "Version: 6.6.10+zena\n"
    "Filename: pool/backport/c/cinnamon/cinnamon_6.6.10+zena_amd64.deb\n"
    "\n"
    "Package: cinnamon-common\n"
    "Version: 6.6.10+zena\n"
    "Filename: pool/backport/c/cinnamon/cinnamon-common_6.6.10+zena_all.deb\n"
    "SHA256: 00\n"
    "Description: Innovative and comfortable desktop\n"
    " Cinnamon is a modern Linux desktop.\n"
)
MAIN = (
    "Package: cinnamon-common\n"
    "Version: 6.6.4+zena\n"
    "Filename: pool/main/c/cinnamon/cinnamon-common_6.6.4+zena_all.deb\n"
)

PANEL = "usr/share/cinnamon/js/ui/panel.js"
INPUT_METHOD = "usr/share/cinnamon/js/misc/inputMethod.js"
SYSTRAY = "usr/share/cinnamon/applets/systray@cinnamon.org/applet.js"


def require_tools(*tools: str) -> None:
    """Skip the calling test or class when one of the tools is not installed; fail it in CI, where a skip would drop
    the only tests of the signature check or of a whole run (TC-CIN-01) behind a green job."""
    missing = [tool for tool in tools if shutil.which(tool) is None]
    if not missing:
        return
    message = f"not installed: {', '.join(missing)}"
    if os.environ.get("CI"):
        raise AssertionError(f"{message}: these tests of TC-CIN-01 must run in CI")
    raise unittest.SkipTest(message)


def _write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


class LatestTest(unittest.TestCase):
    def test_latest_across_components(self) -> None:
        packages = {"main": MAIN, "upstream": "", "backport": BACKPORT}
        self.assertEqual(
            cinnamon_patch_check.latest(packages, "cinnamon-common"),
            ("6.6.10+zena", "pool/backport/c/cinnamon/cinnamon-common_6.6.10+zena_all.deb"),
        )
        # The same whatever the order of the components.
        self.assertEqual(
            cinnamon_patch_check.latest(dict(reversed(packages.items())), "cinnamon-common")[0], "6.6.10+zena"
        )


class ChangesMatchRestoreTest(unittest.TestCase):
    """CHANGES is written by hand: it must name the migrations restore() runs, in the order it runs them."""

    @staticmethod
    def migrations_used(call) -> list[str]:
        used: list[str] = []

        def record(name: str) -> mock.MagicMock:
            used.append(name)
            return mock.MagicMock()

        call(record)
        return list(dict.fromkeys(used))

    def test_same_migrations_in_the_same_order(self) -> None:
        def run_restore(record) -> None:
            with mock.patch.object(cinnamon_patches, "_migration", side_effect=record):
                cinnamon_patches.restore(mock.MagicMock())

        restored = self.migrations_used(run_restore)
        self.assertEqual(len(restored), 7, restored)
        checked = list(dict.fromkeys(change.migration for change in cinnamon_patch_check.CHANGES))
        self.assertEqual(checked, restored)

    def test_each_change_runs_its_own_migration(self) -> None:
        for change in cinnamon_patch_check.CHANGES:
            with self.subTest(change=change.name):

                def run_change(record, change=change) -> None:
                    with mock.patch.object(cinnamon_patch_check, "_migration", side_effect=record):
                        change.apply("")

                self.assertEqual(self.migrations_used(run_change), [change.migration])


class FetchTest(unittest.TestCase):
    @staticmethod
    def response(data: bytes) -> mock.MagicMock:
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = data
        return response

    def test_retries_once_after_a_network_error(self) -> None:
        with (
            mock.patch.object(cinnamon_patch_check.urllib.request, "urlopen") as urlopen,
            mock.patch.object(cinnamon_patch_check.time, "sleep") as sleep,
        ):
            urlopen.side_effect = [urllib.error.URLError("reset"), self.response(b"Packages")]
            self.assertEqual(cinnamon_patch_check._fetch("http://mirror.invalid/Packages.gz"), b"Packages")
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once()

    def test_second_error_is_raised(self) -> None:
        with (
            mock.patch.object(cinnamon_patch_check.urllib.request, "urlopen") as urlopen,
            mock.patch.object(cinnamon_patch_check.time, "sleep"),
        ):
            urlopen.side_effect = [TimeoutError("timed out"), urllib.error.URLError("reset")]
            with self.assertRaises(OSError):
                cinnamon_patch_check._fetch("http://mirror.invalid/Packages.gz")
        self.assertEqual(urlopen.call_count, 2)


class CheckTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.roots = {"cinnamon-common": Path(temp.name, "cinnamon"), "nemo-data": Path(temp.name, "nemo")}
        for root in self.roots.values():
            root.mkdir()

    def test_unknown_file_fails_with_name(self) -> None:
        _write(self.roots["cinnamon-common"], PANEL, "// a panel.js without the line the patch goes before\n")
        self.assertIn(f"taskbar-room: {PANEL}", cinnamon_patch_check.check(self.roots))

    def test_missing_file_fails(self) -> None:
        self.assertIn(f"hidden-password: {INPUT_METHOD}", cinnamon_patch_check.check(self.roots))

    def test_native_full_height_tray_is_fine(self) -> None:
        _write(self.roots["cinnamon-common"], SYSTRAY, "// tray\n" + cinnamon_patches.NATIVE_FULL_HEIGHT_TRAY)
        failures = cinnamon_patch_check.check(self.roots)
        self.assertNotIn(f"tray-hover: {SYSTRAY}", failures)
        self.assertFalse([line for line in failures if line.startswith("tray-hover:")], failures)

    def test_symlinked_file_or_parent_is_refused(self) -> None:
        # A path that goes through a symlink of the package may lead out of it: it is never read.
        outside = Path(self.enterContext(tempfile.TemporaryDirectory()))
        text = "// tray\n" + cinnamon_patches.NATIVE_FULL_HEIGHT_TRAY  # what tray-hover accepts
        root = self.roots["cinnamon-common"]
        parts = SYSTRAY.split("/")
        for depth in range(1, len(parts) + 1):
            link, below = "/".join(parts[:depth]), "/".join(parts[depth:])
            with self.subTest(link=link):
                target = outside / str(depth)
                if below:
                    _write(target, below, text)
                else:
                    target.write_text(text, encoding="utf-8")
                shutil.rmtree(root)
                (root / link).parent.mkdir(parents=True)
                (root / link).symlink_to(target)
                self.assertEqual((root / SYSTRAY).read_text(encoding="utf-8"), text)  # the link does lead there
                self.assertIn(f"tray-hover: {SYSTRAY}", cinnamon_patch_check.check(self.roots))


class WholeRunTest(unittest.TestCase):
    """main() on packages built here, served by a fake mirror; the signature check is ReleaseSignatureTest's."""

    def setUp(self) -> None:
        require_tools("dpkg", "dpkg-deb")
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def deb(self, package: str, files: dict[str, str]) -> bytes:
        tree = self.temp / package
        control = f"Package: {package}\nVersion: 1\nArchitecture: all\nMaintainer: x <x@example.org>\nDescription: x\n"
        for path, text in {"DEBIAN/control": control, **files}.items():
            _write(tree, path, text)
        subprocess.run(["dpkg-deb", "--root-owner-group", "-b", tree, tree.with_suffix(".deb")], check=True,
                       capture_output=True)
        return tree.with_suffix(".deb").read_bytes()

    def run_main(self, changes: tuple[cinnamon_patch_check.Change, ...]) -> tuple[int, list[str]]:
        contents = {"cinnamon-common": {PANEL: "old panel\n"}, "nemo-data": {}}
        debs = {name: self.deb(name, files) for name, files in contents.items()}
        index = "\n".join(
            f"Package: {name}\nVersion: 1\nFilename: pool/{name}.deb\nSHA256: {hashlib.sha256(data).hexdigest()}\n"
            for name, data in debs.items()
        )
        packages = {f"{name}/binary-amd64/Packages.gz": gzip.compress(b"") for name in cinnamon_patch_check.COMPONENTS}
        packages["main/binary-amd64/Packages.gz"] = gzip.compress(index.encode())
        files = {f"{MIRROR}/pool/{name}.deb": data for name, data in debs.items()}
        files |= {f"{DIST_URL}/{path}": data for path, data in packages.items()}
        files |= {f"{DIST_URL}/Release": _release(packages), f"{DIST_URL}/Release.gpg": b"signature"}
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out), mock.patch.object(cinnamon_patch_check, "CHANGES", changes):
            status = cinnamon_patch_check.main(
                ["--mirror", MIRROR], fetch=files.__getitem__, verify=lambda release, signature, keyring: "FINGERPRINT"
            )
        return status, out.getvalue().splitlines()

    @staticmethod
    def change(name: str, before: str, after: str) -> cinnamon_patch_check.Change:
        """A change that replaces before in the panel, or does not apply without it."""
        return cinnamon_patch_check.Change(
            name, "cinnamon-common", PANEL, lambda text: text.replace(before, after) if before in text else None, "none"
        )

    def test_a_change_that_applies_prints_no_line(self) -> None:
        first, second = self.change("first", "old", "new"), self.change("second", "new", "newer")
        self.assertEqual(
            self.run_main((first, second)),
            (0, ["Release signed by FINGERPRINT", "2 changes apply to cinnamon-common 1, nemo-data 1"]),
        )

    def test_only_the_change_that_does_not_apply_has_a_line(self) -> None:
        changes = (self.change("first", "old", "new"), self.change("lost", "old", "x"), self.change("last", "new", "x"))
        self.assertEqual(
            self.run_main(changes),
            (
                1,
                [
                    "Release signed by FINGERPRINT",
                    f"lost: {PANEL}",
                    "1 of 3 changes do not apply to cinnamon-common 1, nemo-data 1",
                ],
            ),
        )


def _gpg(home: Path, *args: str, data: bytes | None = None) -> bytes:
    env = dict(os.environ, GNUPGHOME=str(home))
    return subprocess.run(
        ["gpg", "--batch", "--quiet", *args], input=data, env=env, check=True, capture_output=True
    ).stdout


def _release(files: dict[str, bytes]) -> bytes:
    """A Release file of Mint's layout whose SHA256 field lists files (path -> content)."""

    lines = ["Origin: linuxmint", "Suite: zena", "Codename: zena", "MD5Sum:"]
    lines += [f" {hashlib.md5(data).hexdigest()} {len(data)} {path}" for path, data in files.items()]
    lines.append("SHA256:")
    lines += [f" {hashlib.sha256(data).hexdigest()} {len(data)} {path}" for path, data in files.items()]
    return ("\n".join(lines) + "\n").encode()


MIRROR = "http://mirror.invalid"
DIST_URL = f"{MIRROR}/dists/zena"
PACKAGES_GZ = {
    component: gzip.compress(f"Package: {component}-only\nVersion: 1\n".encode())
    for component in cinnamon_patch_check.COMPONENTS
}


def _run_main(fetch, keyring: Path) -> tuple[int, str]:
    """main() against a fake mirror: (exit status, stdout and stderr)."""

    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        status = cinnamon_patch_check.main(["--mirror", MIRROR], fetch=fetch, keyring=keyring)
    return status, out.getvalue()


class RequireToolsTest(unittest.TestCase):
    """The signature tests skip without gpg on a workstation, and fail in CI instead."""

    def test_skip_on_a_workstation(self) -> None:
        with mock.patch.object(shutil, "which", return_value=None), mock.patch.dict(os.environ):
            os.environ.pop("CI", None)
            with self.assertRaisesRegex(unittest.SkipTest, "not installed: gpg, gpgv"):
                require_tools("gpg", "gpgv")

    def test_fail_in_ci(self) -> None:
        with mock.patch.object(shutil, "which", return_value=None), mock.patch.dict(os.environ, {"CI": "true"}):
            with self.assertRaisesRegex(AssertionError, "not installed: gpg-agent"):
                require_tools("gpg-agent")

    def test_nothing_missing(self) -> None:
        with mock.patch.object(shutil, "which", return_value="/usr/bin/gpg"), mock.patch.dict(os.environ, {"CI": "1"}):
            require_tools("gpg")


class ReleaseSignatureTest(unittest.TestCase):
    """Release is checked with gpgv against a keyring, then each Packages.gz against Release's SHA256 field."""

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("gpg", "gpgv", "gpg-agent")
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.homes: dict[str, Path] = {}
        cls.key_ids: dict[str, str] = {}
        cls.keyrings: dict[str, Path] = {}
        # "expired" lives in 2020: made and signing with gpg's faked clock, a key valid for one day.
        cls.faked = {"expired": ["--faked-system-time", "20200101T000000"]}
        for name in ("mint", "other", "revoked", "expired"):
            home = root / name
            home.mkdir(mode=0o700)
            user = f"{name} <{name}@example.org>"
            expiry = "1d" if name == "expired" else "never"
            faked = cls.faked.get(name, [])
            _gpg(home, *faked, "--passphrase", "", "--quick-gen-key", user, "ed25519", "sign", expiry)
            cls.homes[name] = home
            colons = _gpg(home, "--with-colons", "--list-keys").decode().splitlines()
            cls.key_ids[name] = [line for line in colons if line.startswith("fpr:")][0].split(":")[9]
        cls.keyring = root / "mint.gpg"
        cls.keyring.write_bytes(_gpg(cls.homes["mint"], "--export"))
        cls.signatures = {name: cls.sign_as(name, b"Release") for name in ("revoked", "expired")}
        # Revoke "revoked" after it signed, with the certificate gpg wrote for it ("-----BEGIN" behind a ":").
        certificate = cls.homes["revoked"] / "openpgp-revocs.d" / f"{cls.key_ids['revoked']}.rev"
        _gpg(cls.homes["revoked"], "--import", data=certificate.read_bytes().replace(b":-----BEGIN", b"-----BEGIN"))
        for name in ("revoked", "expired"):
            cls.keyrings[name] = root / f"{name}.gpg"
            cls.keyrings[name].write_bytes(_gpg(cls.homes[name], "--export"))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    @classmethod
    def sign_as(cls, signer: str, data: bytes) -> bytes:
        faked = cls.faked.get(signer, [])
        return _gpg(cls.homes[signer], *faked, "--armor", "--detach-sign", "--output", "-", data=data)

    def sign(self, data: bytes, signer: str = "mint") -> bytes:
        return self.sign_as(signer, data)

    def serve(self, release: bytes, signature: bytes, packages: dict[str, bytes] | None = None):
        files = {f"{DIST_URL}/Release": release, f"{DIST_URL}/Release.gpg": signature}
        for component, data in (PACKAGES_GZ if packages is None else packages).items():
            files[f"{DIST_URL}/{component}/binary-amd64/Packages.gz"] = data
        self.fetched: list[str] = []

        def fetch(url: str) -> bytes:
            self.fetched.append(url)
            return files[url]

        return fetch

    def run_main(self, fetch) -> tuple[int, str]:
        return _run_main(fetch, self.keyring)

    def good_release(self) -> bytes:
        return _release({f"{component}/binary-amd64/Packages.gz": data for component, data in PACKAGES_GZ.items()})

    def test_good_signature_gives_hashes(self) -> None:
        release = self.good_release()
        signer, hashes = cinnamon_patch_check.release_hashes(release, self.sign(release), self.keyring)
        self.assertEqual(signer, self.key_ids["mint"])
        data = PACKAGES_GZ["main"]
        self.assertEqual(hashes["main/binary-amd64/Packages.gz"], (hashlib.sha256(data).hexdigest(), len(data)))
        self.assertEqual(len(hashes), len(PACKAGES_GZ))

    def test_matching_packages_are_read(self) -> None:
        release = self.good_release()
        signer, texts = cinnamon_patch_check._packages_files(
            MIRROR, "zena", self.serve(release, self.sign(release)), keyring=self.keyring
        )
        self.assertEqual(signer, self.key_ids["mint"])
        self.assertEqual(texts["main"], "Package: main-only\nVersion: 1\n")
        self.assertEqual(self.fetched.count(f"{DIST_URL}/Release"), 1)

    def test_bad_signature_exits_2(self) -> None:
        release = self.good_release()
        status, output = self.run_main(self.serve(release, self.sign(release, signer="other")))
        self.assertEqual(status, 2, output)
        self.assertIn(f"Release: bad signature (signer {self.key_ids['other'][-16:]}: ERRSIG, NO_PUBKEY)", output)
        self.assertFalse([url for url in self.fetched if url.endswith("Packages.gz")])

    def test_tampered_release_exits_2(self) -> None:
        release = self.good_release()
        signature = self.sign(release)
        status, output = self.run_main(self.serve(release.replace(b"zena", b"zenb"), signature))
        self.assertEqual(status, 2, output)
        self.assertIn(f"Release: bad signature (signer {self.key_ids['mint'][-16:]}: BADSIG)", output)

    def test_revoked_key_exits_2(self) -> None:
        # gpgv says VALIDSIG and exits 0 for this signature; REVKEYSIG is what refuses it.
        refused = rf"^Release: bad signature \(signer {self.key_ids['revoked'][-16:]}: REVKEYSIG\)$"
        with self.assertRaisesRegex(cinnamon_patch_check.ReleaseError, refused):
            cinnamon_patch_check.gpgv(b"Release", self.signatures["revoked"], self.keyrings["revoked"])
        files = {f"{DIST_URL}/Release": b"Release", f"{DIST_URL}/Release.gpg": self.signatures["revoked"]}
        status, output = _run_main(files.__getitem__, self.keyrings["revoked"])
        self.assertEqual(status, 2, output)
        self.assertIn("REVKEYSIG", output)

    def test_expired_key_exits_2(self) -> None:
        refused = rf"^Release: bad signature \(signer {self.key_ids['expired'][-16:]}: EXPKEYSIG\)$"
        with self.assertRaisesRegex(cinnamon_patch_check.ReleaseError, refused):
            cinnamon_patch_check.gpgv(b"Release", self.signatures["expired"], self.keyrings["expired"])
        files = {f"{DIST_URL}/Release": b"Release", f"{DIST_URL}/Release.gpg": self.signatures["expired"]}
        status, output = _run_main(files.__getitem__, self.keyrings["expired"])
        self.assertEqual(status, 2, output)
        self.assertIn("EXPKEYSIG", output)

    def test_unsigned_exits_2(self) -> None:
        status, output = self.run_main(self.serve(self.good_release(), b""))
        self.assertEqual(status, 2, output)
        self.assertIn("Release: no signature", output)

    def test_hash_mismatch_exits_2(self) -> None:
        release = self.good_release()
        packages = dict(PACKAGES_GZ, backport=gzip.compress(b"Package: cinnamon-common\nVersion: 99\n"))
        status, output = self.run_main(self.serve(release, self.sign(release), packages))
        self.assertEqual(status, 2, output)
        self.assertIn("backport/binary-amd64/Packages.gz", output)
        self.assertIn("not the one in Release", output)

    def test_packages_missing_from_release_exits_2(self) -> None:
        release = _release({"main/binary-amd64/Packages.gz": PACKAGES_GZ["main"]})
        status, output = self.run_main(self.serve(release, self.sign(release)))
        self.assertEqual(status, 2, output)
        self.assertIn("upstream/binary-amd64/Packages.gz: not in Release", output)


class CommittedKeyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools("gpg")

    def test_committed_key_fingerprint(self) -> None:
        readme = (Path(cinnamon_patch_check.__file__).parent / "keys/README.md").read_text(encoding="utf-8")
        written = re.findall(r"^Fingerprint of the committed key: `([0-9A-F]{40})`$", readme, re.MULTILINE)
        self.assertEqual(len(written), 1, "keys/README.md names the committed key's fingerprint once")
        with tempfile.TemporaryDirectory() as home:
            os.chmod(home, 0o700)
            colons = _gpg(Path(home), "--with-colons", "--show-keys", str(cinnamon_patch_check.MINT_KEYRING)).decode()
        lines = colons.splitlines()
        self.assertEqual([line.split(":")[4] for line in lines if line.startswith("pub:")], [written[0][-16:]])
        primary = lines[[line.startswith("pub:") for line in lines].index(True) + 1]
        self.assertEqual(primary.split(":")[9], written[0])



class BrokenDownloadTest(unittest.TestCase):
    """A connection closed early or a truncated gzip stream is a failed download: exit 2, never 1."""

    def test_broken_download_exits_2(self) -> None:
        for error in (EOFError(), zlib.error("bad data"), http.client.IncompleteRead(b"par", 10)):
            with self.subTest(error=type(error).__name__):

                def fetch(url: str, error=error) -> bytes:
                    raise error

                status, output = _run_main(fetch, Path("/nonexistent/keyring.gpg"))
                self.assertEqual(status, 2, output)
                self.assertRegex(output, r"^error: \S", "the error line says what broke")

    def test_retries_broken_download(self) -> None:
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"Release"
        with (
            mock.patch.object(cinnamon_patch_check.urllib.request, "urlopen") as urlopen,
            mock.patch.object(cinnamon_patch_check.time, "sleep"),
        ):
            urlopen.side_effect = [http.client.IncompleteRead(b"Rel", 4), response]
            self.assertEqual(cinnamon_patch_check._fetch(f"{DIST_URL}/Release"), b"Release")
        self.assertEqual(urlopen.call_count, 2)


# Runs argv[1] as a script with argv[2:] in front of sys.path. With -I and -S the interpreter has nothing else to
# import from but the standard library: no environment, no user site, and not the host's dist-packages, where a CaramOS
# or a developer's machine has a caramos_ota_update of its own.
RUN_ISOLATED = """
import runpy, sys
script, sys.path[:0] = sys.argv[1], sys.argv[2:]
sys.argv = [script]
runpy.run_path(script, run_name="__main__")
"""


class CrashTest(unittest.TestCase):
    """Run as the daily workflow runs it, anything unexpected exits 2 (a red run, no issue), never 1 (an issue)."""

    def run_copy(self, mint_archive_text: str, modules: Path) -> subprocess.CompletedProcess[str]:
        """Run a copy of cinnamon_patch_check.py next to mint_archive_text, with caramos_ota_update from modules."""

        temp = Path(tempfile.mkdtemp(prefix="cinnamon-patch-check-crash-"))
        self.addCleanup(shutil.rmtree, temp, True)
        (temp / "cinnamon_patch_check.py").write_bytes(Path(cinnamon_patch_check.__file__).read_bytes())
        (temp / "mint_archive.py").write_text(mint_archive_text, encoding="utf-8")
        script = str(temp / "cinnamon_patch_check.py")
        return subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", RUN_ISOLATED, script, str(temp), str(modules)],
            capture_output=True, text=True, check=False, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )

    def test_the_copy_never_uses_the_hosts_caramos_ota(self) -> None:
        real = Path(cinnamon_patch_check.mint_archive.__file__).read_text(encoding="utf-8")
        result = self.run_copy(real, Path("/nonexistent"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("No module named 'caramos_ota_update'", result.stderr)

    def test_crash_in_main_exits_2(self) -> None:
        real = Path(cinnamon_patch_check.mint_archive.__file__).read_text(encoding="utf-8")
        crashing = real + "\n\ndef fetch(url, user_agent):\n    raise RuntimeError('a bug in fetch')\n"
        result = self.run_copy(crashing, Path(cinnamon_patches.__file__).resolve().parents[1])
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("RuntimeError: a bug in fetch", result.stderr)

    def test_crash_at_import_exits_2(self) -> None:
        # A caramos_ota_update whose cinnamon_patches fails to import, as a refactor in 2d could make it.
        stub = Path(tempfile.mkdtemp(prefix="cinnamon-patch-check-stub-"))
        self.addCleanup(shutil.rmtree, stub, True)
        (stub / "caramos_ota_update").mkdir()
        (stub / "caramos_ota_update/__init__.py").write_text("", encoding="utf-8")
        (stub / "caramos_ota_update/cinnamon_patches.py").write_text(
            "raise RuntimeError('a bug in cinnamon_patches')\n", encoding="utf-8"
        )
        real = Path(cinnamon_patch_check.mint_archive.__file__).read_text(encoding="utf-8")
        result = self.run_copy(real, stub)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("RuntimeError: a bug in cinnamon_patches", result.stderr)


if __name__ == "__main__":
    unittest.main()
