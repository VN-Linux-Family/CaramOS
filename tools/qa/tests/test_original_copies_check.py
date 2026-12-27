"""Tests of original_copies_check.py (TC-ID-08) and of the committed reference copies. The packages are small .debs
built here, Mint's mirror is a fake and Ubuntu's archive a signed one in a temporary folder: no network."""

from __future__ import annotations

import datetime
import email.utils
import fnmatch
import gzip
import hashlib
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import mint_archive
import original_copies_check
from original_copies_check import COPIES, GRUB_LINE, GRUB_LINES, LOGO_DESTINATIONS, ORIGINALS, PACKAGE_DIR, UBUNTU

# Path below payload/ (without ORIGINALS), md5 as dpkg records it on Mint 22.3, sha256. The two files of
# /etc/linuxmint/info are one path with another content on each edition.
RECORDED = {
    "caramos-branding 22.3/usr/lib/os-release": (
        "0ab138c64d9e5d93f43615119d57559f",
        "0882805ea1c7fa89e45228b326739a5c53556a3d29bbe4eb0f9bb1df67cab6da",
    ),
    "caramos-branding 22.3/etc/lsb-release": (
        "6795754f830988750bc60e4ba469859c",
        "566a5b7668661acbb42cb0ab56c1f753f819132f1005fdc3d3798c9956c46ae8",
    ),
    "caramos-branding 22.3/etc/issue": (
        "3b3b5440080a9436c0f20bd7b7ff0391",
        "b5f18e39baadd2ecb970d94423072c79fab161d7ef74a1f0f35224ce548a3704",
    ),
    "caramos-branding 22.3/etc/issue.net": (
        "d6139ad123509431195875e7fd50aefc",
        "774350bb1a3b443ef57d4c40b749d415997fe64ae93f49f216fec7cd9061b62c",
    ),
    "caramos-branding 22.3-cinnamon/etc/linuxmint/info": (
        "7013981e4b125e48bd6eeca659c5fdbe",
        "b63131237e835179493dbde489e15e94b48884bb2a360c842578262aca6fb375",
    ),
    "caramos-branding 22.3-xfce/etc/linuxmint/info": (
        "c5e3b9602412202edfce696d93130026",
        "e0d998526a2f3efec92bec4d5a986844519de817c5ad5c6f1f25178ff1d672b9",
    ),
    "caramos-branding 22.3/etc/default/grub.d/50_linuxmint.cfg": (
        "3dacba813a3683e93835ec737e72ba05",
        "91d54e3c7d9cfb734b27368099be4ee1a5818b19489e36d43977abeb103a2736",
    ),
    "caramos-branding 22.3/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf": (
        "5de0a42c43a298d15e8805f3b85d4d73",
        "6a4a4ef5679b20a5ad2f28a5e76ecc65f2b8e9184b89c356146197f7475d35d8",
    ),
    "caramos-branding 22.3/usr/share/icons/hicolor/scalable/apps/linuxmint-logo-ring-symbolic.svg": (
        "8d97a104ffd97e342e6644af8156f9c9",
        "94a3feaabd69816be6241b658b1aa2bdd17e376c96919d275af9d750791bce12",
    ),
    "caramos-settings-common 22.3/etc/systemd/zram-generator.conf": (
        "17ba994a9438397a60ce41f5655dc061",
        "9e7db953169fa802b55d69a830eb28eccb0ffbc5d40ed257408ac08554fbe932",
    ),
    "caramos-settings-xfce 22.3/usr/share/nemo/actions/change-background.nemo_action": (
        "ace58b3570a85bce472537fb41a1a860",
        "cfcd631e8190b886ea823f69ac4c0334a7d7b1d41bbd24c815469cbf2cfcb1dd",
    ),
}
# The same for Mint 27: the files of series/resolute/payload/.
RECORDED_27 = {
    "caramos-branding 27/etc/issue": (
        "f7954e7dbdcf50fd94f6d32d623c338d",
        "d77800da7d40b72078f086e6bac6728e4a11f5cde4042e8be248d6c47cd4aae3",
    ),
    "caramos-branding 27/etc/issue.net": (
        "50f3d3a153e51b1fb47eabaa4d963c04",
        "3e5d4f2538bf7c24de0c4c9716ff2aae082694030bec1531c4f04166529a7c52",
    ),
    "caramos-branding 27/etc/lsb-release": (
        "c093062732dc5722785cdda25debeb9c",
        "84703f458a17d13b5c50f4754341232be39e668f1be80b128488d8229887e045",
    ),
    "caramos-branding 27/usr/lib/os-release": (
        "40d14bdb4205422215a8d1ce71ed7da4",
        "6c48a977fd21832475baa022b8d4db12385d618704ce5d0d0e4f615b3a7f40c7",
    ),
    "caramos-branding 27-cinnamon/etc/linuxmint/info": (
        "c130232298f0304a6f0f65180b8f09f4",
        "6212640fad809c256f0b8ade8f1f0edd4864078ea3c2d425c32b5b844b679877",
    ),
    "caramos-branding 27-xfce/etc/linuxmint/info": (
        "8eb0bf2ab2ec5dbf3e7c17b38494550f",
        "ce86e9940740a3736118abcd703e5af1df59ebfb482cbe9b0ade0baaf8a25c7d",
    ),
    "caramos-settings-xfce 27/usr/share/nemo/actions/change-background.nemo_action": (
        "760acd95008644afde1fa5f9c4c85b1d",
        "f8fa270ecbb0a8f6b5589260c501dc1c4f97b22884fc9e4430a14912661d7f80",
    ),
}
# Files of .originals and .replace lines without a row in COPIES, each with its reason. Every other one needs a row.
NEVER_EDITED = {
    "/usr/bin/mint-remove-application": "CaramOS only diverts it and never edited it, so it needs no copy either",
    "/usr/share/backgrounds/linuxmint/default_background.jpg": "the same; the file is a link",
    "/usr/bin/mintupgrade": "CaramOS only diverts it and never edited it",
    "/usr/bin/celluloid": "the same",
}
NOT_COMPARED = {
    "/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/settings-schema.json": (
        "only a machine whose Cinnamon was never updated since the ISO has CaramOS's old file, so the copy of 22.3 is "
        "the only one ever needed (plan-phase-2d.md, Task 3)"
    ),
}
MIRROR = "http://mirror.invalid"
NOW = datetime.datetime.now(datetime.timezone.utc)
CONTROL = "Architecture: all\nMaintainer: x <x@example.org>\nDescription: x\n"  # of every fake package


def require_tools(*tools: str) -> None:
    """Skip the calling class when one of the tools is not installed; fail it in CI, where a skip would drop the only
    tests of what TC-ID-08 reads behind a green job."""
    missing = [tool for tool in tools if shutil.which(tool) is None]
    if missing and os.environ.get("CI"):
        raise AssertionError(f"not installed: {', '.join(missing)}: the tests of TC-ID-08 must run in CI")
    if missing:
        raise unittest.SkipTest(f"not installed: {', '.join(missing)}")


def make_deb(folder: Path, package: str, files: dict[str, bytes | tuple[str]], version: str = "1") -> Path:
    """A .deb of package in folder; files maps a path to its content, or to ("target",) for a symlink."""
    with tempfile.TemporaryDirectory(prefix="fake-deb-") as temp:
        tree = Path(temp, "tree")
        control = f"Package: {package}\nVersion: {version}\n{CONTROL}"
        for path, content in {"/DEBIAN/control": control.encode(), **files}.items():
            target = tree / path.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, tuple):
                target.symlink_to(content[0])
            else:
                target.write_bytes(content)
        deb = folder / f"{package}_{version}_all.deb"
        command = ["dpkg-deb", "--root-owner-group", "-Znone", "-b", tree, deb]
        subprocess.run(command, check=True, capture_output=True)
    return deb


def package_files() -> dict[str, dict[str, bytes | tuple[str]]]:
    """package -> path -> content of the packages the check reads, as they are today: the files with a copy have the
    committed copy's content, the others what the check expects."""
    files: dict[str, dict[str, bytes | tuple[str]]] = {}
    for copy in COPIES:
        content = original_copies_check.copies_of(copy, PACKAGE_DIR, release=f"22.3{copy.edition}")[0].read_bytes()
        files.setdefault(copy.package, {})[copy.path] = content
    files["bash"] = {"/etc/skel/.bashrc": b"# ~/.bashrc\n", "/etc/skel/.profile": b"# ~/.profile\n"}
    files["grub2-common"] = {
        "/usr/share/grub/default/grub": f"GRUB_TIMEOUT=0\n{GRUB_LINE}\nGRUB_CMDLINE_LINUX=\"\"\n".encode()
    }
    files["mint-artwork"]["/usr/share/linuxmint/adjustments/15-mint-logos.overwrite"] = "".join(
        f"/usr/share/mint-artwork/logos/x.png {destination}\n" for destination in LOGO_DESTINATIONS
    ).encode()
    files["mint-common"] = {
        "/usr/bin/mint-remove-application": b"#!/usr/bin/python3\n",
        "/usr/bin/cinnamon-remove-application": ("mint-remove-application",),
    }
    return files


def run_main(*argv: str, **injected) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        status = original_copies_check.main(list(argv), **injected)
    return status, out.getvalue()


class TempCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg", "dpkg-deb")
        cls.today = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="original-copies-today-")))
        for package, files in package_files().items():
            make_deb(cls.today, package, files)

    def setUp(self) -> None:
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="original-copies-test-")))
        self.debs = self.temp / "debs"
        self.debs.mkdir()
        # A copy of the payload's originals, so that a test can add one.
        self.package_dir = self.temp / "caramos-desktop"
        for folder in PACKAGE_DIR.glob(f"payload/*/{ORIGINALS}"):
            shutil.copytree(folder, self.package_dir / folder.relative_to(PACKAGE_DIR))

    def build(self, changed: dict[str, dict[str, bytes | tuple[str] | None]] | None = None) -> None:
        """The packages as they are today; changed (package -> path -> content, or None for no such file) is version 2
        of that package."""
        shutil.copytree(self.today, self.debs, dirs_exist_ok=True)
        for package, files in (changed or {}).items():
            merged = {path: data for path, data in (package_files()[package] | files).items() if data is not None}
            make_deb(self.debs, package, merged, version="2")

    def run_check(self, *argv: str) -> tuple[int, str]:
        return run_main("--packages", str(self.debs), *argv, package_dir=self.package_dir)

    def assert_only_line(self, line: str, output: str) -> None:
        """output says exit 1's one mismatch, line, and nothing about any other file."""
        self.assertEqual([found for found in output.splitlines() if re.match(r"\S+ \S+ /", found)], [line], output)


class CheckTest(TempCase):
    def test_every_copy_matches(self) -> None:
        self.build()
        status, output = self.run_check()
        self.assertEqual(status, 0, output)
        self.assertIn("base-files 1", output)

    def test_changed_file_is_reported(self) -> None:
        self.build({"base-files": {"/etc/issue": b"Linux Mint 22.4 \\n \\l\n"}})
        status, output = self.run_check()
        self.assertEqual(status, 1, output)
        md5 = hashlib.md5(b"Linux Mint 22.4 \\n \\l\n").hexdigest()
        self.assert_only_line(f"base-files 2 /etc/issue: md5 {md5}, no reference copy", output)
        # Where the copy goes, as the issue shows it.
        self.assertIn(f"\n  packages/caramos-desktop/payload/caramos-branding/{ORIGINALS}/22.3.1/etc/issue\n", output)

    def test_the_same_report_twice(self) -> None:
        # The workflow comments only on a new report: no version of a package that has nothing to say, no temp folder.
        self.build({"base-files": {"/etc/issue": b"new\n"}})
        first = self.run_check()[1]
        make_deb(self.debs, "bash", package_files()["bash"], version="2")
        self.assertEqual(self.run_check()[1], first)

    def test_new_release_folder_is_enough(self) -> None:
        self.build({"base-files": {"/etc/issue": b"Linux Mint 22.4\n"}})
        copy = self.package_dir / f"payload/caramos-branding/{ORIGINALS}/22.4/etc/issue"
        copy.parent.mkdir(parents=True)
        copy.write_bytes(b"Linux Mint 22.4\n")
        status, output = self.run_check()
        self.assertEqual(status, 0, output)

    def test_copy_in_another_package_does_not_count(self) -> None:
        self.build({"systemd-zram-generator": {"/etc/systemd/zram-generator.conf": b"[zram1]\n"}})
        copy = self.package_dir / f"payload/caramos-branding/{ORIGINALS}/22.4/etc/systemd/zram-generator.conf"
        copy.parent.mkdir(parents=True)
        copy.write_bytes(b"[zram1]\n")
        self.assertEqual(self.run_check()[0], 1)

    def test_each_edition_has_its_own_info(self) -> None:
        cinnamon, xfce = (package_files()[f"mint-info-{edition}"] for edition in ("cinnamon", "xfce"))
        self.assertNotEqual(cinnamon, xfce)
        self.build({"mint-info-xfce": {"/etc/linuxmint/info": b"RELEASE=22.4\n"}})
        status, output = self.run_check()
        self.assertEqual(status, 1, output)
        place = f"payload/caramos-branding/{ORIGINALS}/22.3.1-xfce/etc/linuxmint/info"
        self.assertIn(f"\n  packages/caramos-desktop/{place}\n", output)

    def test_file_that_left_the_package_is_reported(self) -> None:
        path = "/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf"
        for content in (None, ("/dev/null",)):  # gone, or a link now
            with self.subTest(content=content):
                self.build({"mint-artwork": {path: content}})
                status, output = self.run_check()
                self.assertEqual(status, 1, output)
                self.assert_only_line(f"mint-artwork 2 {path}: not a file of this package any more", output)
                self.assertNotIn("--add", output)  # there is no content to add a copy of

    def test_word_mint_in_skel_is_reported(self) -> None:
        for path in ("/etc/skel/.bashrc", "/etc/skel/.profile"):
            with self.subTest(path=path):
                self.build({"bash": {path: b"PS1='Mint> '\n"}})
                status, output = self.run_check()
                self.assertEqual(status, 1, output)
                self.assert_only_line(f"bash 2 {path}: has the word mint", output)

    def test_other_grub_line_is_reported(self) -> None:
        path = "/usr/share/grub/default/grub"
        for text, reason in (
            ("GRUB_DISTRIBUTOR=Ubuntu\n", "the GRUB_DISTRIBUTOR line is now: GRUB_DISTRIBUTOR=Ubuntu"),
            ("GRUB_TIMEOUT=0\n", "no GRUB_DISTRIBUTOR line any more"),
            (f"{GRUB_LINE}\n{GRUB_LINE}\n", f"the GRUB_DISTRIBUTOR line is now: {GRUB_LINE} | {GRUB_LINE}"),
        ):
            with self.subTest(text=text):
                self.build({"grub2-common": {path: text.encode()}})
                status, output = self.run_check()
                self.assertEqual(status, 1, output)
                self.assert_only_line(f"grub2-common 2 {path}: {reason}", output)

    def test_new_logo_destination_is_reported(self) -> None:
        path = "/usr/share/linuxmint/adjustments/15-mint-logos.overwrite"
        today = package_files()["mint-artwork"][path]
        new = "/usr/share/icons/*/64x64/places/start-here.png"
        self.build({"mint-artwork": {path: today + f"/usr/share/mint-artwork/logos/64.png {new}\n".encode()}})
        status, output = self.run_check()
        self.assertEqual(status, 1, output)
        self.assert_only_line(f"mint-artwork 2 {path}: new destination {new}", output)

    def test_logo_destination_that_is_gone_is_reported(self) -> None:
        path = "/usr/share/linuxmint/adjustments/15-mint-logos.overwrite"
        lines = package_files()["mint-artwork"][path].splitlines(keepends=True)
        self.build({"mint-artwork": {path: b"".join(lines[1:])}})
        status, output = self.run_check()
        self.assertEqual(status, 1, output)
        self.assert_only_line(f"mint-artwork 2 {path}: destination {LOGO_DESTINATIONS[0]} is gone", output)
        # Another order changes nothing: mint-adjust.py keeps one source per destination.
        self.build({"mint-artwork": {path: b"".join(reversed(lines))}})
        self.assertEqual(self.run_check()[0], 0)

    def test_other_uninstall_program_is_reported(self) -> None:
        # The Start menu runs the second name. When it leads past the first, CaramOS's check is no longer asked.
        program, menu = "/usr/bin/mint-remove-application", "/usr/bin/cinnamon-remove-application"
        past = f'no link to {program} any more, so "Uninstall" in the Start menu goes past CaramOS\'s check'
        for path, content, reason in (
            (program, None, "not a file of this package any more"),
            (program, ("mint-uninstall",), "not a file of this package any more"),
            (menu, None, "not a file of this package any more"),
            (menu, ("mint-uninstall",), past),
            (menu, b"#!/usr/bin/python3\n", past),
        ):
            with self.subTest(path=path, content=content):
                self.build({"mint-common": {path: content}})
                status, output = self.run_check()
                self.assertEqual(status, 1, output)
                self.assert_only_line(f"mint-common 2 {path}: {reason}", output)
        self.build({"mint-common": {menu: (program,)}})  # the same link, written with its whole path
        self.assertEqual(self.run_check()[0], 0)

    def test_missing_package_is_red_not_an_issue(self) -> None:
        self.build()
        (self.debs / "mint-info-xfce_1_all.deb").unlink()
        status, output = self.run_check()
        self.assertEqual(status, 2, output)
        self.assertRegex(output, r"(?m)^error: .*mint-info-xfce")

    def test_unreadable_package_is_red_not_an_issue(self) -> None:
        self.build()
        deb = self.debs / "bash_1_all.deb"
        whole = deb.read_bytes()
        for name, data in (("no archive", b"<html>maintenance</html>"), ("cut short", whole[: len(whole) - 60])):
            with self.subTest(name):
                deb.write_bytes(data)
                status, output = self.run_check()
                self.assertEqual(status, 2, output)
                self.assertRegex(output, r"(?m)^error: \S")


class AddTest(TempCase):
    """--add writes the files that have no copy to a folder of their release, from the packages the check has read."""

    def setUp(self) -> None:
        super().setUp()
        self.originals = self.package_dir / f"payload/caramos-branding/{ORIGINALS}"

    def test_add_writes_the_copies_and_the_check_passes(self) -> None:
        # A new Mint release: its number is the one in the os-release of its base-files.
        self.build(
            {
                "base-files": {"/usr/lib/os-release": b'NAME=x\nVERSION_ID="22.4"\n', "/etc/issue": b"22.4\n"},
                "mint-info-xfce": {"/etc/linuxmint/info": b"RELEASE=22.4\n"},
            }
        )
        status, output = self.run_check("--add")
        self.assertEqual(status, 0, output)
        self.assertIn(f"added packages/caramos-desktop/payload/caramos-branding/{ORIGINALS}/22.4/etc/issue\n", output)
        self.assertEqual((self.originals / "22.4/etc/issue").read_bytes(), b"22.4\n")
        self.assertEqual((self.originals / "22.4-xfce/etc/linuxmint/info").read_bytes(), b"RELEASE=22.4\n")
        self.assertEqual(stat.S_IMODE((self.originals / "22.4/etc/issue").stat().st_mode), 0o644)
        self.assertEqual(sorted(path.name for path in self.originals.glob("22.4*")), ["22.4", "22.4-xfce"])
        self.assertEqual(self.run_check()[0], 0)

    def test_add_never_overwrites(self) -> None:
        # The same release has another content now. A machine without that update still needs the older copies.
        old = (self.originals / "22.3/etc/issue").read_bytes()
        for version, content in ("2", b"second\n"), ("3", b"third\n"):
            self.build()
            make_deb(self.debs, "base-files", package_files()["base-files"] | {"/etc/issue": content}, version)
            status, output = self.run_check("--add")
            self.assertEqual(status, 0, output)
        contents = [(self.originals / name / "etc/issue").read_bytes() for name in ("22.3", "22.3.1", "22.3.2")]
        self.assertEqual(contents, [old, b"second\n", b"third\n"])

    def test_add_leaves_what_is_no_copy(self) -> None:
        self.build({"bash": {"/etc/skel/.bashrc": b"mint\n"}})
        before = sorted(self.package_dir.rglob("*"))
        status, output = self.run_check("--add")
        self.assertEqual(status, 1, output)
        self.assertEqual(sorted(self.package_dir.rglob("*")), before)

    def test_release_without_a_number(self) -> None:
        # The number becomes a folder name. Without a usable one the copies go to a folder named like Mint's dist.
        for text in (b"NAME=x\n", b'VERSION_ID="../../x"\n', b"VERSION_ID=\n"):
            with self.subTest(text):
                self.build({"base-files": {"/usr/lib/os-release": text}})
                shutil.rmtree(self.originals / "zena", ignore_errors=True)
                status, output = self.run_check("--add")
                self.assertEqual(status, 0, output)
                self.assertEqual((self.originals / "zena/usr/lib/os-release").read_bytes(), text)


class CommittedCopiesTest(unittest.TestCase):
    def test_copies_have_the_recorded_md5(self) -> None:
        places = {name: PACKAGE_DIR / "payload" for name in RECORDED}
        places |= {name: PACKAGE_DIR / "series/resolute/payload" for name in RECORDED_27}
        for name, (md5, sha256) in (RECORDED | RECORDED_27).items():
            binary, path = name.split(" ", 1)
            with self.subTest(name):
                copy = places[name] / binary / ORIGINALS / path
                self.assertFalse(copy.is_symlink())
                data = copy.read_bytes()
                self.assertEqual((hashlib.md5(data).hexdigest(), hashlib.sha256(data).hexdigest()), (md5, sha256))
                # A copy is data, never a program. Git keeps only the executable bit, and dh_fixperms takes the
                # write bits of group and others off every file of the .deb, so the umask of the checkout does
                # not count here.
                self.assertEqual(stat.S_IMODE(copy.stat().st_mode) & 0o111, 0)

    def test_every_recorded_copy_is_checked_daily(self) -> None:
        for series, recorded in (("noble", RECORDED), ("resolute", RECORDED | RECORDED_27)):
            checked = {
                path.as_posix().split("/payload/", 1)[1].replace(f"/{ORIGINALS}/", " ", 1)
                for copy in COPIES
                for path in original_copies_check.copies_of(copy, PACKAGE_DIR, series=series)
            }
            with self.subTest(series):
                self.assertLessEqual(set(recorded), checked)
                self.assertEqual(checked & set(RECORDED_27), set(recorded) & set(RECORDED_27))

    def test_every_put_back_has_a_copy(self) -> None:
        for series in ("noble", "resolute"):
            with self.subTest(series):
                self.assertEqual(not_covered(PACKAGE_DIR, series), [])

    def test_a_put_back_without_a_copy_or_a_row_is_seen(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            package_dir = Path(temp)
            area = package_dir / "debian/caramos-branding.d"
            area.mkdir(parents=True)
            (area / "10-identity.replace").write_text(
                "# five files\n\n/etc/issue base-files /etc/caramos/identity/issue\n"
                "/etc/linuxmint/info mint-info-cinnamon|mint-info-xfce /etc/caramos/identity/info\n"
                "/usr/bin/mint-remove-application mint-common /usr/libexec/caramos/x local:.distrib\n"
            )
            (area / "20-boot.originals").write_text(
                "/etc/default/grub.d/50_linuxmint.cfg ubuntu-system-adjustments\n/etc/motd base-files\n"
            )
            cinnamon = package_dir / "debian/caramos-settings-cinnamon.d"
            cinnamon.mkdir()
            window_list = next(iter(NOT_COMPARED))
            # A row of COPIES belongs to one CaramOS package: this one has none for /etc/issue.
            (cinnamon / "20-code.originals").write_text(f"{window_list} cinnamon-common\n/etc/issue base-files\n")
            for place in (
                f"caramos-branding/{ORIGINALS}/22.3/etc/issue",
                f"caramos-branding/{ORIGINALS}/22.3-xfce/etc/linuxmint/info",
                f"caramos-branding/{ORIGINALS}/22.3/etc/motd",
                f"caramos-settings-cinnamon/{ORIGINALS}/22.3{window_list}",
                f"caramos-settings-cinnamon/{ORIGINALS}/22.3/etc/issue",
            ):
                (package_dir / "payload" / place).parent.mkdir(parents=True, exist_ok=True)
                (package_dir / "payload" / place).write_text("x")
            self.assertEqual(
                not_covered(package_dir),
                [
                    "10-identity.replace: /etc/linuxmint/info has 1 of 2 copies",
                    "20-boot.originals: /etc/default/grub.d/50_linuxmint.cfg has 0 of 1 copies",
                    "20-boot.originals: /etc/motd of base-files has no row in COPIES",
                    "20-code.originals: /etc/issue of base-files has no row in COPIES",
                ],
            )

    def test_every_copy_names_its_holder(self) -> None:
        """Third-party text in a public repository: a Files: stanza of debian/copyright.d/ covers each copy."""
        patterns = []
        for area in sorted(PACKAGE_DIR.glob("**/debian/copyright.d/[0-9][0-9]-*")):
            for stanza in re.split(r"\n\s*\n", area.read_text(encoding="utf-8")):
                fields = dict(re.findall(r"^([A-Z][\w-]*):((?:.*\n?)(?:[ \t].*\n?)*)", stanza, re.MULTILINE))
                if "Files" in fields:
                    self.assertTrue(fields.get("Copyright", "").strip() and fields.get("License", "").strip(), stanza)
                    patterns += fields["Files"].split()
        copies = [path for path in PACKAGE_DIR.glob(f"**/payload/*/{ORIGINALS}/**/*") if path.is_file()]
        self.assertGreaterEqual(len(copies), len(RECORDED | RECORDED_27))
        for copy in copies:
            path = copy.relative_to(PACKAGE_DIR).as_posix()
            named = any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)
            self.assertTrue(named, f"{path}: no Files: stanza")


def not_covered(package_dir: Path, series: str = "noble") -> list[str]:
    """One line per file that a CaramOS package puts back (.originals and .replace of debian/<binary>.d/) and that has
    fewer reference copies in that package than it has owners, or an owner without a row in COPIES."""
    rows = {(copy.package, copy.path, copy.binary) for copy in COPIES}
    found = []
    places = [package_dir, package_dir / "series" / series]
    areas = {area.relative_to(place): area for place in places for area in place.glob("debian/*.d/*")}
    for _, area in sorted(areas.items()):
        if area.suffix not in (".originals", ".replace"):
            continue
        binary = area.parent.name.removesuffix(".d")
        for line in area.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            path, owners = line.split()[0], line.split()[1].split("|")
            if path in NEVER_EDITED:
                continue
            copies = sum(len(list((place / "payload" / binary).glob(f"{ORIGINALS}/*{path}"))) for place in places)
            if copies < len(owners):
                found.append(f"{area.name}: {path} has {copies} of {len(owners)} copies")
            if path not in NOT_COMPARED:
                missing = [owner for owner in owners if (owner, path, binary) not in rows]
                found += [f"{area.name}: {path} of {owner} has no row in COPIES" for owner in missing]
    return found


class SameAsThePackageTest(unittest.TestCase):
    """What the check expects of GRUB's file and of Mint's logo list is what caramos-branding writes. Two later tasks of
    plan-phase-2c.md bring that. Each test skips only until its task has brought any of its files; from then on a file
    that is missing, or has another name, fails."""

    def read(self, path: str, task: str, *brought: str) -> str:
        """The text of path; brought: patterns of the files that say the task is done."""
        if not any(any(PACKAGE_DIR.glob(pattern)) for pattern in brought):
            self.skipTest(f"waits for {task} of plan-phase-2c.md, which brings {path}")
        self.assertTrue((PACKAGE_DIR / path).is_file(), f"{task} is there, but {path} is not")
        return (PACKAGE_DIR / path).read_text(encoding="utf-8")

    def test_grub_line(self) -> None:
        for series, folder in (("noble", ""), ("resolute", "series/resolute/")):
            lines = self.read(
                f"{folder}debian/caramos-branding.d/20-boot.line-back",
                "Task 6 (Boot menu and boot screen)",
                "debian/caramos-branding.d/*boot*",
                "payload/caramos-branding/boot/*",
                "payload/caramos-branding/etc/default/*",
            ).splitlines()
            rows = [line.split("\t") for line in lines if line.strip() and not line.startswith("#")]
            with self.subTest(series):
                self.assertEqual([row[2] for row in rows if row[0] == "/etc/default/grub"], [GRUB_LINES[series]])

    def test_logo_destinations(self) -> None:
        lines = self.read(
            "payload/caramos-branding/usr/share/linuxmint/adjustments/20-caramos.overwrite",
            "Task 4 (Logos and wallpapers)",
            "debian/caramos-branding.d/*pictures*",
            "payload/caramos-branding/usr/share/linuxmint/*",
            "payload/caramos-branding/usr/share/backgrounds/*",
        ).splitlines()
        ours = [line.split()[1] for line in lines if len(line.split()) == 2]
        self.assertEqual(tuple(ours[: len(LOGO_DESTINATIONS)]), LOGO_DESTINATIONS)


def _date(days_old: float) -> str:
    """The Date field of a Release signed days_old days ago."""
    return email.utils.format_datetime(NOW - datetime.timedelta(days=days_old), usegmt=True)


def _hashes(files: dict[str, bytes]) -> str:
    return "SHA256:\n" + "".join(
        f" {hashlib.sha256(data).hexdigest()} {len(data)} {path}\n" for path, data in files.items()
    )


def _stanza(deb: Path, data: bytes) -> str:
    name, version, _ = deb.name.split("_")
    return (
        f"Package: {name}\nVersion: {version}\n{CONTROL}"
        f"Filename: pool/{deb.name}\nSize: {len(data)}\nSHA256: {hashlib.sha256(data).hexdigest()}\n"
    )


def _gpg(home: Path, *args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(
        ["gpg", "--batch", "--quiet", *args], input=data, env=dict(os.environ, GNUPGHOME=str(home)), check=True,
        capture_output=True,
    ).stdout


class ArchivesTest(TempCase):
    """A whole run without --packages. Mint is a fake mirror (its signature check has its tests in
    test_cinnamon_patch_check.py), Ubuntu a signed archive in a folder that the real apt-get reads."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        require_tools("apt-get", "gpg", "gpgv", "gpg-agent")
        cls.keys = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="original-copies-keys-")))
        for name in ("ubuntu", "other"):
            home = cls.keys / name
            home.mkdir(mode=0o700)
            user = f"{name} <{name}@example.org>"
            _gpg(home, "--passphrase", "", "--quick-gen-key", user, "rsa3072", "sign", "never")
            (cls.keys / f"{name}.gpg").write_bytes(_gpg(home, "--export"))

    def setUp(self) -> None:
        super().setUp()
        self.build()
        self.archive = self.temp / "ubuntu"
        self.mint_files: dict[str, bytes] = {}
        self.sign_ubuntu()
        self.serve_mint()

    def sign_ubuntu(self, signer: str = "ubuntu", updates: list[Path] | None = None, days_old: int = 0) -> None:
        """The archive with noble, noble-updates and noble-security. The packages of UBUNTU are in noble, those of
        updates in noble-updates, offered to hardly any machine yet, as Ubuntu starts each update; days_old is the age
        of the signed Release of -updates and -security."""
        shutil.rmtree(self.archive, ignore_errors=True)
        (self.archive / "pool").mkdir(parents=True)
        release = [deb for deb in self.debs.glob("*_1_*.deb") if deb.name.split("_")[0] in UBUNTU]
        for suite, debs in (("noble", release), ("noble-updates", updates or []), ("noble-security", [])):
            index = ""
            for deb in debs:
                shutil.copy(deb, self.archive / "pool")
                phased = "Phased-Update-Percentage: 0\n" if suite == "noble-updates" else ""
                index += _stanza(deb, deb.read_bytes()) + phased + "\n"
            # noble's own Release is from the day of the release, 2024, as in the real archive.
            date = _date(900 if suite == "noble" else days_old)
            files = {"main/binary-amd64/Packages": index.encode(), "universe/binary-amd64/Packages": b""}
            text = (
                f"Origin: Ubuntu\nLabel: Ubuntu\nSuite: {suite}\nCodename: noble\n"
                f"Date: {date}\n"
                f"Architectures: amd64\nComponents: main universe\n{_hashes(files)}"
            )
            folder = self.archive / "dists" / suite
            for path, data in files.items():
                (folder / path).parent.mkdir(parents=True)
                (folder / path).write_bytes(data)
            signed = _gpg(self.keys / signer, "--clearsign", "--output", "-", data=text.encode())
            (folder / "InRelease").write_bytes(signed)

    def serve_mint(self, *more: Path, date: str | None = None, stanza: str = "") -> None:
        """Mint's mirror with the packages that are not Ubuntu's, and more; date: Release's Date field, else now's;
        stanza: one more in the index."""
        debs = [deb for deb in self.debs.glob("*_1_*.deb") if deb.name.split("_")[0] not in UBUNTU]
        index = "\n".join([*(_stanza(deb, deb.read_bytes()) for deb in [*debs, *more]), stanza])
        packages = {f"{name}/binary-amd64/Packages.gz": gzip.compress(b"") for name in mint_archive.COMPONENTS}
        packages["main/binary-amd64/Packages.gz"] = gzip.compress(index.encode())
        dist = f"{MIRROR}/dists/zena"
        self.mint_files = {f"{MIRROR}/pool/{deb.name}": deb.read_bytes() for deb in [*debs, *more]}
        self.mint_files |= {f"{dist}/{path}": data for path, data in packages.items()}
        release = f"Origin: linuxmint\nSuite: zena\nDate: {_date(0) if date is None else date}\n{_hashes(packages)}"
        self.mint_files |= {f"{dist}/Release": release.encode(), f"{dist}/Release.gpg": b"signature"}

    def run_whole(
        self, verify=lambda release, signature, keyring: "FINGERPRINT", ubuntu_mirror: str = ""
    ) -> tuple[int, str]:
        return run_main(
            "--mirror", MIRROR, "--ubuntu-mirror", ubuntu_mirror or f"file:{self.archive}",
            package_dir=self.package_dir, fetch=self.mint_files.__getitem__, verify=verify,
            ubuntu_keyring=self.keys / "ubuntu.gpg",
        )

    def assert_red(self, expected: str, **kwargs) -> None:
        status, output = self.run_whole(**kwargs)
        self.assertEqual(status, 2, output)
        self.assertRegex(output, rf"(?m)^error: .*{expected}")

    def test_both_archives_are_read(self) -> None:
        self.serve_mint(date=_date(40))
        self.sign_ubuntu(days_old=2)
        status, output = self.run_whole()
        self.assertEqual(status, 0, output)
        # The date of each index, for whoever reads the report.
        self.assertEqual(
            output.splitlines()[:-1],
            [
                f"Index: Mint zena, {_date(40)}, signed by FINGERPRINT",
                f"Index: Ubuntu noble, {_date(900)}",
                f"Index: Ubuntu noble-security, {_date(2)}",
                f"Index: Ubuntu noble-updates, {_date(2)}",
            ],
        )

    def test_a_new_index_date_is_no_new_report(self) -> None:
        # The indexes change almost every day. The workflow's marker leaves their lines out, or an open issue would get
        # the same report again each time.
        self.build({"mint-artwork": {"/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf": b"new\n"}})
        reports = []
        for days_old in (3, 1):
            self.serve_mint(self.debs / "mint-artwork_2_all.deb", date=_date(days_old))
            self.sign_ubuntu(days_old=days_old)
            status, output = self.run_whole()
            self.assertEqual(status, 1, output)
            reports.append(output.splitlines())
        self.assertNotEqual(*reports)
        without = [[line for line in report if not line.startswith("Index: ")] for report in reports]
        self.assertEqual(*without)
        workflow = original_copies_check.HERE.parents[1] / ".github/workflows/original-copies.yml"
        self.assertIn("$(grep -v '^Index: ' report.txt | sha256sum", workflow.read_text(encoding="utf-8"))

    def test_newest_version_of_the_updates_is_read(self) -> None:
        deb = make_deb(self.temp, "bash", {"/etc/skel/.bashrc": b"mint\n", "/etc/skel/.profile": b""}, version="1.10")
        self.sign_ubuntu(updates=[deb])
        status, output = self.run_whole()
        self.assertEqual(status, 1, output)
        self.assert_only_line("bash 1.10 /etc/skel/.bashrc: has the word mint", output)

    def test_mints_own_build_of_an_ubuntu_package_is_read(self) -> None:
        # The case the skel row is there for (design 4.1.1): machines get Mint's bash as soon as Mint has one.
        files = {"/etc/skel/.bashrc": b"mint\n", "/etc/skel/.profile": b""}
        self.serve_mint(make_deb(self.temp, "bash", files, version="1+mint1"))
        status, output = self.run_whole()
        self.assertEqual(status, 1, output)
        self.assert_only_line("bash 1+mint1 /etc/skel/.bashrc: has the word mint", output)

    def test_ubuntu_signed_by_another_key_is_red(self) -> None:
        self.sign_ubuntu(signer="other")
        self.assert_red("apt-get update: .*(not signed|NO_PUBKEY)")

    def test_ubuntu_unsigned_is_red(self) -> None:
        for file in self.archive.glob("dists/*/InRelease"):
            text = file.read_text(encoding="utf-8")
            body = text.split("\n\n", 1)[1].split("-----BEGIN PGP SIGNATURE-----")[0]
            (file.parent / "Release").write_text(body, encoding="utf-8")
            file.unlink()
        self.assert_red("apt-get update: ")

    def test_ubuntu_index_that_is_not_the_signed_one_is_red(self) -> None:
        index = self.archive / "dists/noble/main/binary-amd64/Packages"
        index.write_bytes(index.read_bytes().replace(b"Description: x", b"Description: y"))
        self.assert_red("apt-get update: ")

    def test_ubuntu_package_that_is_not_the_listed_one_is_red(self) -> None:
        deb = self.archive / "pool/bash_1_all.deb"
        data = bytearray(deb.read_bytes())
        data[-1] ^= 1  # the same size, another checksum
        deb.write_bytes(data)
        self.assert_red("apt-get download: ")

    def test_ubuntu_index_that_stopped_moving_is_red(self) -> None:
        # Signed, but weeks old: a mirror that is stuck would say "nothing changed" for ever.
        self.sign_ubuntu(days_old=original_copies_check.UPDATES_MAX_AGE_DAYS + 1)
        self.assert_red("apt-get update: .*(expired|not valid)")
        self.sign_ubuntu(days_old=original_copies_check.UPDATES_MAX_AGE_DAYS - 1)
        self.assertEqual(self.run_whole()[0], 0)

    def test_ubuntu_out_of_reach_is_red(self) -> None:
        shutil.rmtree(self.archive)
        self.assert_red("apt-get update: ")

    def test_ubuntu_that_does_not_answer_is_red_at_once(self) -> None:
        # Of its own accord apt-get update only warns and exits 0 when a server does not answer. With -updates out of
        # reach that way, the check would go on and read noble's old packages. (Port 1 of this machine: no network.)
        self.assert_red("apt-get update: .*127.0.0.1", ubuntu_mirror="http://127.0.0.1:1/ubuntu")

    def test_mint_bad_signature_is_red(self) -> None:
        def refuse(release: bytes, signature: bytes, keyring: Path) -> str:
            raise mint_archive.ReleaseError("Release: bad signature (signer 0123456789ABCDEF: BADSIG)")

        self.assert_red("Release: bad signature", verify=refuse)

    def test_mint_index_that_stopped_moving_is_red(self) -> None:
        self.serve_mint(date=_date(original_copies_check.MINT_MAX_AGE_DAYS + 1))
        self.assert_red("Mint's zena index is of .*, more than 180 days ago")
        self.serve_mint(date=_date(original_copies_check.MINT_MAX_AGE_DAYS - 1))
        self.assertEqual(self.run_whole()[0], 0)

    def test_mint_index_without_a_date_is_red(self) -> None:
        for date in ("", "soon"):
            with self.subTest(date):
                self.serve_mint(date=date)
                self.assert_red("Mint's zena index has no date")

    def test_version_that_dpkg_cannot_compare_is_red(self) -> None:
        self.serve_mint(stanza="Package: base-files\nVersion: x:2\nFilename: pool/x.deb\nSHA256: 00\n")
        self.assert_red("dpkg cannot compare the versions x:2 and 1")

    def test_mint_package_that_is_not_the_listed_one_is_red(self) -> None:
        self.mint_files[f"{MIRROR}/pool/base-files_1_all.deb"] += b"x"
        self.assert_red("base-files_1_all.deb: SHA256 .* is not the one in Packages")

    def test_mint_without_the_package_is_red(self) -> None:
        (self.debs / "mint-artwork_1_all.deb").unlink()
        self.serve_mint()
        self.assert_red("mint-artwork is in none of Mint's Packages files")


class CrashTest(unittest.TestCase):
    """Run as the daily workflow runs it, anything unexpected exits 2 (a red run, no issue), never 1 (an issue)."""

    def run_copy(self, mint_archive_text: str) -> subprocess.CompletedProcess[str]:
        temp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="original-copies-crash-")))
        qa = temp / "tools/qa"
        qa.mkdir(parents=True)
        (qa / "original_copies_check.py").write_bytes(Path(original_copies_check.__file__).read_bytes())
        (qa / "mint_archive.py").write_text(mint_archive_text, encoding="utf-8")
        ota = original_copies_check.OTA
        shutil.copytree(ota / "caramos_ota", temp / ota.relative_to(PACKAGE_DIR.parents[1]) / "caramos_ota")
        return subprocess.run(
            [sys.executable, "-I", "-B", str(qa / "original_copies_check.py")],
            capture_output=True, text=True, check=False, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )

    def test_crash_in_main_exits_2(self) -> None:
        real = Path(mint_archive.__file__).read_text(encoding="utf-8")
        result = self.run_copy(real + "\n\ndef fetch(url, user_agent):\n    raise RuntimeError('a bug in fetch')\n")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("RuntimeError: a bug in fetch", result.stderr)

    def test_crash_at_import_exits_2(self) -> None:
        result = self.run_copy("raise RuntimeError('a bug in mint_archive')\n")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("RuntimeError: a bug in mint_archive", result.stderr)


if __name__ == "__main__":
    unittest.main()
