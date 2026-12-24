"""Every package refuses the wrong Linux Mint edition before it changes anything (TC-MS-11, lib/edition.sh).

The preinst runs caramos_edition_guard on `install` only. The edition is read from /etc/linuxmint/info, and from the
installed mint-info-<edition> package: either one naming a listed edition is enough, so that the handover of an Xfce
machine with Cinnamon added (caramos-ota's identity writer then says EDITION="Cinnamon") is not refused. The real
files come from the seed pack of tools/build/adoption: Linux Mint 22.3 and CaramOS 1.5.4, both editions.
"""

from __future__ import annotations

import json
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from fakepkg import LIB, composed_deb, make_deb
from harness import MINT_INFO, PROVIDER, FakeRoot, debs, ota_deb

SEEDS = Path(__file__).resolve().parents[3] / "tools/build/adoption/iso-seeds.tar.xz"
INFO = "/etc/linuxmint/info"
MINT_FILES = ["etc", "etc/linuxmint", "etc/linuxmint/info"]
EDITION_PACKAGES = {
    "Cinnamon": ("caramos-desktop-cinnamon", "caramos-settings-cinnamon"),
    "Xfce": ("caramos-desktop-xfce", "caramos-settings-xfce"),
}
SHARED = ("caramos-settings-common", "caramos-branding")
# What dpkg shows for a package whose first install the preinst refused: unknown, or known but not installed.
NOT_INSTALLED = ("", "un", "in")


def seed_infos() -> dict[str, str]:
    """`<release>-<edition>` -> /etc/linuxmint/info of that image, from the seed pack."""
    with tarfile.open(SEEDS, "r:xz") as pack:
        index = json.load(pack.extractfile("index.json"))
        infos = {}
        for key, seed in sorted(index.items()):
            entry = seed["files"].get(INFO)
            if entry is not None:
                infos[key] = pack.extractfile(f"blobs/{entry['sha256']}").read().decode("utf-8")
    return infos


def info(edition_line: str) -> str:
    """Mint 22.3's file with this line in place of its EDITION line."""
    return MINT_INFO.format(edition="Cinnamon").replace('EDITION="Cinnamon"', edition_line)


class GuardTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-edition-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.count = 0

    def fake_root(self, *, ota: bool = False) -> FakeRoot:
        self.count += 1
        root = FakeRoot(self.tmp / f"root{self.count}")
        self.addCleanup(root.close)
        if ota:
            root.extract(ota_deb())
        return root

    def mint_info_package(self, edition: str, info_text: str | None = None) -> Path:
        """A stand-in for mint-info-<edition>: with the file as its conffile, or without it."""
        folder = self.tmp / f"mint-info-{edition.lower()}-{self.count}"
        folder.mkdir()
        # Without the file it still has a conffile, so that a removed one stays known to dpkg (`rc`).
        files = {INFO: info_text} if info_text is not None else {f"/etc/caramos-qa/mint-info-{edition.lower()}": "x"}
        return make_deb(folder, f"mint-info-{edition.lower()}", files)

    def assert_refused(self, root: FakeRoot, result: subprocess.CompletedProcess[str], package: str, text: str) -> None:
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"{package}: this package is for Linux Mint ", result.stderr)
        self.assertIn(text, result.stderr)
        self.assertIn("Nothing was changed.", result.stderr)
        self.assertIn(root.status(package), NOT_INSTALLED)
        self.assertEqual(root.diversions(), {})
        # The next dpkg call, as `apt-get -f install` makes it, has nothing left to do and ends with 0.
        # (The harness's own stand-in for missing dependencies has no md5sums, which --audit names.)
        audit = root.dpkg("--audit")
        named = [line.split()[0] for line in audit.stdout.splitlines() if line.startswith(" ")]
        self.assertEqual((audit.returncode, [name for name in named if name != PROVIDER]), (0, []), audit.stdout)
        self.assertEqual(root.dpkg("--configure", "-a").returncode, 0)


class RealPackagesTests(GuardTestCase):
    """The six built packages."""

    def setUp(self) -> None:
        super().setUp()
        self.debs = {deb.name.split("_", 1)[0]: deb for deb in debs()}

    def install(self, root: FakeRoot, package: str) -> subprocess.CompletedProcess[str]:
        return root.dpkg("--install", str(self.debs[package]))

    def test_ms11_mate_refused(self) -> None:
        for package in sorted(self.debs):
            with self.subTest(package=package):
                root = self.fake_root()
                root.mint("MATE")
                result = self.install(root, package)
                self.assert_refused(root, result, package, '/etc/linuxmint/info says EDITION="MATE".')
                self.assertEqual(root.leftovers(), MINT_FILES)

    def test_other_edition_refused(self) -> None:
        for package, edition, wanted in (
            ("caramos-settings-cinnamon", "Xfce", "Cinnamon"),
            ("caramos-desktop-cinnamon", "Xfce", "Cinnamon"),
            ("caramos-settings-xfce", "Cinnamon", "Xfce"),
            ("caramos-desktop-xfce", "Cinnamon", "Xfce"),
        ):
            with self.subTest(package=package):
                root = self.fake_root()
                root.mint(edition)
                result = self.install(root, package)
                text = f'for Linux Mint {wanted}; /etc/linuxmint/info says EDITION="{edition}". Nothing was changed.'
                self.assert_refused(root, result, package, text)
                self.assertEqual(root.leftovers(), MINT_FILES)

    def test_right_edition_installs(self) -> None:
        for edition, own in EDITION_PACKAGES.items():
            for package in (*SHARED, *own):
                with self.subTest(edition=edition, package=package):
                    root = self.fake_root(ota=True)
                    root.mint(edition)
                    result = self.install(root, package)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual(root.status(package), "ii")

    def test_real_info_files(self) -> None:
        # Every image in the pack of seeds, Mint's and CaramOS's (whose caramos-ota rewrote the file), each edition: its
        # own packages install, the other edition's are refused. The guard reads nothing but the EDITION lines, so one
        # image is tried for all that have the same ones.
        infos = seed_infos()
        self.assertLessEqual({"1.5.4-cinnamon", "1.5.4-xfce", "mint22.3-cinnamon", "mint22.3-xfce"}, set(infos))
        different = {}
        for key, text in infos.items():
            lines = tuple(line for line in text.splitlines() if "EDITION" in line)
            different.setdefault((key.rpartition("-")[2], key.startswith("mint"), lines), key)
        self.assertGreaterEqual(len(different), 4)
        for key in different.values():
            text = infos[key]
            edition = "Xfce" if key.endswith("-xfce") else "Cinnamon"
            other = "Cinnamon" if edition == "Xfce" else "Xfce"
            for package in (*SHARED, *EDITION_PACKAGES[edition]):
                with self.subTest(seed=key, package=package):
                    root = self.fake_root(ota=True)
                    root.write(INFO, text)
                    result = self.install(root, package)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for package in EDITION_PACKAGES[other]:
                with self.subTest(seed=key, package=package):
                    root = self.fake_root()
                    root.write(INFO, text)
                    result = self.install(root, package)
                    self.assert_refused(root, result, package, f'says EDITION="{edition}"')

    def test_edition_from_the_installed_package(self) -> None:
        for case in ("no file", "no EDITION line", "EDITION empty"):
            for package, installs in (
                ("caramos-settings-common", True),
                ("caramos-branding", True),
                ("caramos-settings-xfce", True),
                ("caramos-settings-cinnamon", False),
            ):
                with self.subTest(case=case, package=package):
                    root = self.fake_root(ota=True)
                    root.install(self.mint_info_package("Xfce"))
                    if case == "no EDITION line":
                        root.write(INFO, info(""))
                    elif case == "EDITION empty":
                        root.write(INFO, info('EDITION=""'))
                    result = self.install(root, package)
                    if installs:
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                        self.assertEqual(root.status(package), "ii")
                    else:
                        text = "/etc/linuxmint/info names no edition, and no mint-info package of it is installed."
                        self.assert_refused(root, result, package, text)

    def test_handover_of_xfce_with_cinnamon_added(self) -> None:
        # The Xfce edition, its mint-info-xfce untouched, but the file as caramos-ota's identity writer leaves it once
        # Cinnamon is added: it names Cinnamon. The handover installs both editions' packages there for the first time.
        root = self.fake_root(ota=True)
        root.install(self.mint_info_package("Xfce", MINT_INFO.format(edition="Xfce")))
        root.write(INFO, seed_infos()["1.5.4-cinnamon"])
        for package in (*SHARED, *EDITION_PACKAGES["Xfce"], *EDITION_PACKAGES["Cinnamon"]):
            with self.subTest(package=package):
                result = self.install(root, package)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(root.status(package), "ii")

    def test_info_diverted_by_branding(self) -> None:
        # caramos-branding's `replace` line makes /etc/linuxmint/info a relative link to its own file; an absolute one
        # is followed inside the root too.
        for link in ("../caramos/identity/info", "/etc/caramos/identity/info"):
            with self.subTest(link=link):
                root = self.fake_root(ota=True)
                root.write("/etc/caramos/identity/info", MINT_INFO.format(edition="Xfce"))
                (root.base / "etc/linuxmint").mkdir(parents=True)
                (root.base / "etc/linuxmint/info").symlink_to(link)
                result = self.install(root, "caramos-settings-xfce")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(root.status("caramos-settings-xfce"), "ii")


class ComposedTests(GuardTestCase):
    """One small package of the Xfce edition, with the real lib/: the spellings of the file, and the cases that need
    no real package."""

    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-edition-debs-")
        cls.addClassCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        files = {"/usr/share/caramos-qa/x": "1\n"}
        cls.deb = composed_deb(folder, "caramos-qa-xfce", files, editions="Xfce")
        cls.deb2 = composed_deb(folder, "caramos-qa-xfce", files, version="2", editions="Xfce")

    def install(self, root: FakeRoot, deb: Path | None = None) -> subprocess.CompletedProcess[str]:
        return root.dpkg("--install", str(deb or self.deb))

    def test_spellings_accepted(self) -> None:
        # Every way a person, an editor or a tool may have written "Xfce".
        for name, content in (
            ("quoted", info('EDITION="Xfce"')),
            ("unquoted", info("EDITION=Xfce")),
            ("single quotes", info("EDITION='Xfce'")),
            ("spaces around =", info('EDITION = "Xfce" ')),
            ("upper case", info('EDITION="XFCE"')),
            ("lower case", info("EDITION=xfce")),
            ("CRLF", info('EDITION="Xfce"').replace("\n", "\r\n")),
            ("byte order mark", "\ufeff" + 'EDITION="Xfce"\n' + info("")),
            ("no newline at the end", info("").rstrip("\n") + '\nEDITION="Xfce"'),
            ("second line", info('EDITION="Cinnamon"') + 'EDITION="Xfce"\n'),
            ("second line first", info('EDITION="Xfce"') + 'EDITION="Cinnamon"\n'),
        ):
            with self.subTest(name=name):
                root = self.fake_root()
                root.write(INFO, content)
                result = self.install(root)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(root.status("caramos-qa-xfce"), "ii")

    def test_near_misses_refused(self) -> None:
        # A line that only holds the word EDITION= names nothing, and another edition's name may begin like ours.
        nothing = "/etc/linuxmint/info names no edition"
        for line, text in (
            ('#EDITION="Xfce"', nothing),
            ("OLD_EDITION=Xfce", nothing),
            ("EDITION_ID=Xfce", nothing),
            ('EDITION="Xfce Edge"', 'says EDITION="Xfce Edge"'),
            ('EDITION="My Xfce"', 'says EDITION="My Xfce"'),
        ):
            with self.subTest(line=line):
                root = self.fake_root()
                root.write(INFO, info(line))
                self.assert_refused(root, self.install(root), "caramos-qa-xfce", text)

    def test_unquoted_edition(self) -> None:
        root = self.fake_root()
        root.write(INFO, info("EDITION=Cinnamon"))
        result = self.install(root)
        self.assert_refused(root, result, "caramos-qa-xfce", 'says EDITION="Cinnamon". Nothing was changed.')
        root = self.fake_root()
        root.write(INFO, info("EDITION=Xfce"))
        self.assertEqual(self.install(root).returncode, 0)

    def test_refusal_names_the_last_value(self) -> None:
        # An empty EDITION line names nothing, so the message shows the value before it.
        root = self.fake_root()
        root.write(INFO, info('EDITION="MATE"') + 'EDITION=""\n')
        result = self.install(root)
        self.assert_refused(root, result, "caramos-qa-xfce", 'says EDITION="MATE". Nothing was changed.')

    def test_nothing_tells_refused(self) -> None:
        text = (
            "caramos-qa-xfce: this package is for Linux Mint Xfce; /etc/linuxmint/info names no edition, and no"
            " mint-info package of it is installed. Nothing was changed.\n"
        )
        for case in ("no file", "empty value", "no EDITION line", "unreadable", "a folder", "dangling link", "removed"):
            with self.subTest(case=case):
                root = self.fake_root()
                if case == "empty value":
                    root.write(INFO, info('EDITION=""'))
                elif case == "no EDITION line":
                    root.write(INFO, info(""))
                elif case == "unreadable":
                    root.write(INFO, MINT_INFO.format(edition="Xfce"), mode=0o000)
                elif case == "a folder":
                    (root.base / "etc/linuxmint/info").mkdir(parents=True)
                elif case == "dangling link":
                    (root.base / "etc/linuxmint").mkdir(parents=True)
                    (root.base / "etc/linuxmint/info").symlink_to("../caramos/identity/info")
                elif case == "removed":
                    # mint-info-xfce removed but not purged: its conffiles stay, so dpkg still knows it.
                    root.install(self.mint_info_package("Xfce"))
                    root.dpkg("--remove", "mint-info-xfce")
                    self.assertEqual(root.status("mint-info-xfce"), "rc")
                result = self.install(root)
                self.assert_refused(root, result, "caramos-qa-xfce", text)
                self.assertTrue(result.stderr.endswith(text) or text in result.stderr, result.stderr)
                if case == "unreadable":
                    (root.base / "etc/linuxmint/info").chmod(0o644)

    def test_a_file_that_names_another_edition_counts_with_the_package(self) -> None:
        # MATE in the file, but mint-info-xfce is there: an Xfce machine. And the reverse: the file says Xfce, the
        # package is another edition's: the file is enough.
        root = self.fake_root()
        root.install(self.mint_info_package("Xfce"))
        root.write(INFO, info('EDITION="MATE"'))
        self.assertEqual(self.install(root).returncode, 0)
        root = self.fake_root()
        root.install(self.mint_info_package("Cinnamon"))
        root.write(INFO, info('EDITION="Xfce"'))
        self.assertEqual(self.install(root).returncode, 0)
        root = self.fake_root()
        root.install(self.mint_info_package("Cinnamon"))
        root.write(INFO, info('EDITION="MATE"'))
        result = self.install(root)
        self.assert_refused(root, result, "caramos-qa-xfce", 'says EDITION="MATE". Nothing was changed.')

    def test_package_unpacked_counts(self) -> None:
        # In one apt run that also updates mint-info-xfce, it can be unpacked but not configured yet.
        root = self.fake_root()
        root.dpkg("--unpack", str(self.mint_info_package("Xfce")))
        self.assertEqual(root.status("mint-info-xfce"), "iU")
        self.assertEqual(self.install(root).returncode, 0)

    def test_upgrade_never_refused(self) -> None:
        root = self.fake_root()
        root.mint("Xfce")
        self.assertEqual(self.install(root).returncode, 0)
        root.mint("MATE")
        result = self.install(root, self.deb2)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(root.status("caramos-qa-xfce"), "ii")
        self.assertNotIn("this package is for", result.stderr)

    def test_reinstall_after_remove_is_checked(self) -> None:
        # Removed, then installed again: dpkg calls the preinst with `install` again, and the guard runs.
        root = self.fake_root()
        root.mint("Xfce")
        self.assertEqual(self.install(root).returncode, 0)
        root.dpkg("--remove", "caramos-qa-xfce")
        root.mint("MATE")
        result = self.install(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('says EDITION="MATE"', result.stderr)


class FailedStepTests(unittest.TestCase):
    """A step of the guard that fails makes it fail, also when it is called in a condition, where sh ignores set -e."""

    def run_guard(self, tmp: Path, broken: str) -> subprocess.CompletedProcess[str]:
        """The guard for Xfce on a machine whose file names nothing and that has mint-info-xfce, so that it returns 0
        unless a step fails; `broken` is a command that fails instead of running."""
        stubs = tmp / "bin"
        stubs.mkdir()
        (stubs / "dpkg-query").write_text("#!/bin/sh\nprintf installed\n")
        (stubs / broken).write_text("#!/bin/sh\nexit 3\n")
        for stub in stubs.iterdir():
            stub.chmod(0o755)
        script = (
            f'. "{LIB}/common.sh"; . "{LIB}/edition.sh"\n'
            'if caramos_edition_guard Xfce; then echo passed; else echo "failed $?"; fi\n'
        )
        env = {"PATH": f"{stubs}:{os.environ['PATH']}", "DPKG_ROOT": str(tmp / "root"), "LC_ALL": "C.UTF-8"}
        return subprocess.run(
            ["sh", "-c", script], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False
        )

    def test_each_step(self) -> None:
        for broken, expected in (("tr", "failed 3"), ("nothing", "passed")):
            with self.subTest(broken=broken), tempfile.TemporaryDirectory(prefix="caramos-edition-sh-") as tmp:
                result = self.run_guard(Path(tmp), broken)
                self.assertEqual(result.stdout.strip(), expected, result.stderr)

    def test_a_cinnamon_computer_that_wants_xfce_is_told_what_to_do(self) -> None:
        """`apt install caramos-desktop-xfce` on the Cinnamon edition: after what the package found, a sentence for the
        person, in the language of the terminal. Nothing of it where Xfce is not the question."""
        def said(wanted: str, edition: str, locale: dict[str, str]) -> str:
            with tempfile.TemporaryDirectory(prefix="caramos-edition-sh-") as tmp:
                file = Path(tmp, "etc/linuxmint/info")
                file.parent.mkdir(parents=True)
                file.write_text(f'EDITION="{edition}"\n', encoding="utf-8")
                Path(tmp, "dpkg-query").write_text("#!/bin/sh\nexit 1\n")
                Path(tmp, "dpkg-query").chmod(0o755)
                script = f'. "{LIB}/common.sh"; . "{LIB}/edition.sh"\nset -eu\ncaramos_edition_guard "{wanted}"\n'
                env = {"PATH": f"{tmp}:{os.environ['PATH']}", "DPKG_ROOT": tmp, **locale}
                result = subprocess.run(["sh", "-c", script], env=env, stdin=subprocess.DEVNULL, capture_output=True,
                                        encoding="utf-8", check=False)
            self.assertEqual((result.returncode, result.stdout), (1, ""), result.stderr)
            first, _, rest = result.stderr.partition("\n")
            self.assertTrue(first.endswith("Nothing was changed."), result.stderr)
            return rest

        vietnamese = said("Xfce", "Cinnamon", {"LANG": "vi_VN"})
        self.assertIn("chưa có cách thêm Xfce của CaramOS vào máy bản Cinnamon", vietnamese)
        self.assertIn("cài lại máy bằng bộ cài CaramOS Xfce", vietnamese)
        english = said("Xfce", "cinnamon", {"LANG": "en_US.UTF-8"})
        self.assertIn("install the computer again from the CaramOS Xfce image", english)
        self.assertEqual(english, said("Xfce", "Cinnamon", {}))   # no language set, as in a service
        self.assertEqual(english, said("Xfce", "Cinnamon", {"LANG": "vi_VN", "LC_ALL": "C"}))
        self.assertEqual(vietnamese, said("Xfce", "Cinnamon", {"LANG": "en_US.UTF-8", "LC_MESSAGES": "vi_VN"}))
        for wanted, edition in (("Cinnamon", "Xfce"), ("Xfce", "MATE"), ("Cinnamon Xfce", "MATE")):
            self.assertEqual("", said(wanted, edition, {"LANG": "vi_VN"}), (wanted, edition))

    def test_message_step(self) -> None:
        # Nothing tells, so the guard refuses; a failing sed must not turn that into a pass, nor print half a message.
        with tempfile.TemporaryDirectory(prefix="caramos-edition-sh-") as tmp:
            stubs = Path(tmp, "bin")
            stubs.mkdir()
            for name, text in (("dpkg-query", "exit 1"), ("sed", "exit 3")):
                (stubs / name).write_text(f"#!/bin/sh\n{text}\n")
                (stubs / name).chmod(0o755)
            script = (
                f'. "{LIB}/common.sh"; . "{LIB}/edition.sh"\n'
                'if caramos_edition_guard Xfce; then echo passed; else echo "failed $?"; fi\n'
            )
            env = {"PATH": f"{stubs}:{os.environ['PATH']}", "DPKG_ROOT": f"{tmp}/root", "LC_ALL": "C.UTF-8"}
            result = subprocess.run(
                ["sh", "-c", script], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False
            )
            self.assertEqual(result.stdout.strip(), "failed 3", result.stderr)

    def test_real_path_step(self) -> None:
        # /etc/linuxmint/info is a link that readlink cannot read: caramos_real fails, and so does the guard.
        with tempfile.TemporaryDirectory(prefix="caramos-edition-sh-") as tmp:
            root = Path(tmp, "root/etc/linuxmint")
            root.mkdir(parents=True)
            (root / "info").symlink_to("x")
            result = self.run_guard(Path(tmp), "readlink")
            self.assertEqual(result.stdout.strip(), "failed 3", result.stderr)


if __name__ == "__main__":
    unittest.main()
