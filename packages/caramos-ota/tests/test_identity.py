"""caramos-ota's identity writer, with a direct and a diverted mode (caramos_ota_update.identity, design 4.1.1).

On a 1.x machine (no diversions) it writes as caramos-ota always did: through base-files' /etc/os-release symlink into
/usr/lib/os-release, which stays a symlink, and in place into lsb-release, issue, issue.net and /etc/linuxmint/info.
Once caramos-branding has diverted those files and shipped symlinks to /etc/caramos/identity/*, it writes the five
files there, each a temporary file renamed over the old one, and takes nothing from a symlink or a diverted original.
Mint's names come from caramos-ota's own table (caramos_ota.series), by the Ubuntu series that Mint's os-release says.
"""

from __future__ import annotations

import contextlib
import dataclasses
import errno
import io
import os
import re
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import release, series, trial
from computer_1x import caramos_ota_of_1x
from caramos_ota.release_metadata import PRODUCT_VERSION
from caramos_ota_update import identity, version_metadata
from caramos_ota_update.identity import (
    BRANDING,
    IDENTITY_DIR,
    IDENTITY_FILES,
    IdentityPathError,
    diverted_by,
    identity_mode,
    write_identity,
)
from caramos_ota_update.version_metadata import version_metadata_files
from computer_1x import on_noble as setUpModule  # noqa: F401

PACKAGE = Path(__file__).resolve().parents[1]
HELPER = PACKAGE / "usr/lib/caramos-ota/caramos-package-helper"
VERSION_METADATA = PACKAGE / "usr/lib/python3/dist-packages/caramos_ota_update/version_metadata.py"
VERSION = "1.7.0"
PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

# What a 1.x machine carries before caramos-ota writes (Mint's own text, an older CaramOS release).
MINT_OS_RELEASE = 'NAME="Linux Mint"\nVERSION="22.3 (Zena)"\nID=linuxmint\nUBUNTU_CODENAME=noble\n'
MINT_LSB = 'DISTRIB_ID=LinuxMint\nDISTRIB_RELEASE=22.3\nDISTRIB_CODENAME=zena\nDISTRIB_DESCRIPTION="Linux Mint 22.3"\n'
MINT_INFO = 'RELEASE=22.3\nCODENAME=zena\nEDITION="Cinnamon"\nDESCRIPTION="Linux Mint 22.3 Zena"\n'
MINT_ISSUE = "Linux Mint 22.3 Zena \\n \\l\n"
MINT_ISSUE_NET = "Linux Mint 22.3 Zena\n"
POISON = "UBUNTU_CODENAME=poison\nCODENAME=poison\nDISTRIB_CODENAME=poison\nVERSION_CODENAME=poison\n"

DIVERSIONS = "".join(
    f"/{path}\n/{path}.distrib\n{BRANDING}\n" for path in IDENTITY_FILES.values()
)


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class IdentityTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-identity-")
        self.addCleanup(tmp.cleanup)
        # The fake root, and next to it (outside it) a folder a bad symlink could lead to.
        self.root = Path(tmp.name) / "root"
        self.outside = Path(tmp.name) / "outside"
        self.root.mkdir()
        self.outside.mkdir()
        # The host's desktop never leaks in: the edition comes from the fake root, or from CARAMOS_OTA_DESKTOP where
        # a test sets it.
        patcher = mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": ""})
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_1x_root(self) -> None:
        """A 1.x-like root: base-files' os-release symlink, the other files with Mint's content."""

        write(self.root / "usr/lib/os-release", MINT_OS_RELEASE)
        write(self.root / "etc/lsb-release", MINT_LSB)
        (self.root / "etc/os-release").symlink_to("../usr/lib/os-release")
        write(self.root / "etc/linuxmint/info", MINT_INFO)
        write(self.root / "etc/issue", MINT_ISSUE)
        write(self.root / "etc/issue.net", MINT_ISSUE_NET)

    def make_diverted_root(self, distrib: str = MINT_INFO) -> None:
        """A root caramos-branding has diverted: the originals renamed to *.distrib, symlinks to the identity files,
        which its preinst created from the old content."""

        identity_dir = self.root / IDENTITY_DIR
        identity_dir.mkdir(parents=True)
        for name, path in IDENTITY_FILES.items():
            write(identity_dir / name, f"old {name}\n")
            write(self.root / f"{path}.distrib", distrib)
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).symlink_to(f"/etc/caramos/identity/{name}")
        (self.root / "etc/os-release").symlink_to("../usr/lib/os-release")
        write(self.root / "var/lib/dpkg/diversions", DIVERSIONS)

    def files_outside(self) -> list[str]:
        return sorted(str(path.relative_to(self.outside)) for path in self.outside.rglob("*"))


class DirectModeTests(IdentityTestCase):
    def test_direct_mode_same_as_today(self) -> None:
        self.make_1x_root()
        with mock.patch.dict(os.environ, {"CARAMOS_OTA_DESKTOP": "cinnamon"}):
            expected = version_metadata_files(VERSION)
            changed = write_identity(VERSION, root=self.root)
        self.assertEqual([self.root / path.relative_to("/") for path in expected], changed)
        for path, content in expected.items():
            with self.subTest(path=str(path)):
                self.assertEqual(content.encode("utf-8"), (self.root / path.relative_to("/")).read_bytes())

    def test_direct_mode_keeps_os_release_symlink(self) -> None:
        # OTA-11's unit part: the symlink of base-files is written through, never replaced by a file.
        self.make_1x_root()
        lib_inode = (self.root / "usr/lib/os-release").stat().st_ino
        write_identity(VERSION, root=self.root, edition="Cinnamon")
        link = self.root / "etc/os-release"
        self.assertTrue(link.is_symlink())
        self.assertEqual("../usr/lib/os-release", os.readlink(link))
        self.assertEqual(
            version_metadata.os_release_content(VERSION, "Cinnamon"),
            (self.root / "usr/lib/os-release").read_text(encoding="utf-8"),
        )
        # In place, as today: the same file.
        self.assertEqual(lib_inode, (self.root / "usr/lib/os-release").stat().st_ino)

    def test_caramos_release_is_atomic(self) -> None:
        self.make_1x_root()
        write(self.root / "etc/caramos-release", version_metadata.caramos_release_content("1.6.0"))
        inode = (self.root / "etc/caramos-release").stat().st_ino
        write_identity(VERSION, root=self.root, edition="Cinnamon")
        self.assertNotEqual(inode, (self.root / "etc/caramos-release").stat().st_ino)
        self.assertEqual(
            version_metadata.caramos_release_content(VERSION),
            (self.root / "etc/caramos-release").read_text(encoding="utf-8"),
        )
        self.assertEqual(0o644, stat.S_IMODE((self.root / "etc/caramos-release").stat().st_mode))
        self.assertEqual([], [name for name in os.listdir(self.root / "etc") if name.startswith(".")])

    def test_dry_run_writes_nothing(self) -> None:
        self.make_1x_root()
        before = {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        changed = write_identity(VERSION, root=self.root, edition="Cinnamon", dry_run=True)
        self.assertIn(self.root / "etc/os-release", changed)
        self.assertEqual(before, {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()})
        self.assertFalse((self.root / "etc/caramos-release").exists())

    def test_symlink_leaving_root_refused(self) -> None:
        for target in (str(self.outside / "os-release"), "/usr/lib/os-release", "../../../x", "../../outside/x"):
            with self.subTest(target=target):
                for path in list(self.root.iterdir()):
                    subprocess.run(["rm", "-rf", str(path)], check=True)
                self.make_1x_root()
                (self.root / "etc/os-release").unlink()
                (self.root / "etc/os-release").symlink_to(target)
                before = (self.root / "etc/lsb-release").read_bytes()
                with self.assertRaises(IdentityPathError):
                    write_identity(VERSION, root=self.root, edition="Cinnamon")
                self.assertEqual([], self.files_outside())
                self.assertTrue((self.root / "etc/os-release").is_symlink())
                self.assertEqual(target, os.readlink(self.root / "etc/os-release"))
                # Refused before anything was written.
                self.assertEqual(before, (self.root / "etc/lsb-release").read_bytes())
                self.assertFalse((self.root / "etc/caramos-release").exists())

    def test_absolute_os_release_target_on_the_real_root(self) -> None:
        # On the real root an absolute /etc/os-release link names the same file, so it is written through as caramos-ota
        # always did (design 4.1.1: "writes as today"). Only the link reads are mocked: nothing on / is opened.
        real_islink, real_realpath = os.path.islink, os.path.realpath
        links = {"/etc/os-release": "/usr/lib/os-release"}

        def islink(path) -> bool:
            path = os.fspath(path)
            return path in links or (not path.startswith("/etc") and not path.startswith("/usr") and real_islink(path))

        def realpath(path, *args, **kwargs) -> str:
            path = os.fspath(path)
            return path if path in ("/", "/etc", "/usr/lib") else real_realpath(path, *args, **kwargs)

        with mock.patch("os.path.islink", islink), mock.patch("os.readlink", lambda path: links[os.fspath(path)]), \
                mock.patch("os.path.realpath", realpath):
            self.assertEqual(Path("/usr/lib/os-release"), identity._resolve_inside(Path("/"), "/", "etc/os-release"))
            # Under a fake root the same link names the host's file: refused.
            links[str(self.root / "etc/os-release")] = "/usr/lib/os-release"
            (self.root / "etc").mkdir()
            with self.assertRaises(IdentityPathError):
                identity._resolve_inside(self.root, real_realpath(self.root), "etc/os-release")

    def test_relative_chain_inside_root_followed(self) -> None:
        # A link to a link, both inside the root: followed to the file, which is written in place.
        self.make_1x_root()
        (self.root / "usr/lib/os-release").rename(self.root / "usr/lib/os-release.real")
        (self.root / "usr/lib/os-release").symlink_to("os-release.real")
        write_identity(VERSION, root=self.root, edition="Cinnamon")
        self.assertTrue((self.root / "usr/lib/os-release").is_symlink())
        self.assertEqual(version_metadata.os_release_content(VERSION, "Cinnamon"),
                         (self.root / "usr/lib/os-release.real").read_text(encoding="utf-8"))

    def test_folder_leading_out_of_root_refused(self) -> None:
        self.make_1x_root()
        subprocess.run(["rm", "-rf", str(self.root / "etc/linuxmint")], check=True)
        (self.root / "etc/linuxmint").symlink_to(self.outside)
        with self.assertRaises(IdentityPathError):
            write_identity(VERSION, root=self.root, edition="Cinnamon")
        self.assertEqual([], self.files_outside())


class UnchangeableFileTests(IdentityTestCase):
    """A file that a person made unchangeable: `chattr +i` needs root, so os.open answers as the kernel does then."""

    def setUp(self) -> None:
        super().setUp()
        self.make_1x_root()

    def refusing(self, path: str, error: int):
        real = os.open
        refused = str(self.root / path)

        def refusing_open(name, flags, *args, **kwargs):
            if os.fspath(name) == refused and flags & (os.O_WRONLY | os.O_RDWR):
                raise OSError(error, os.strerror(error), refused)
            return real(name, flags, *args, **kwargs)

        return mock.patch("os.open", refusing_open)

    def test_left_alone_with_a_line_and_the_others_written(self) -> None:
        for error in (errno.EPERM, errno.EROFS):
            for name, relative in identity.DIRECT_FILES:
                with self.subTest(name=name, error=errno.errorcode[error]):
                    write(self.root / IDENTITY_FILES[name], "mine\n")
                    others = [path for other, path in identity.DIRECT_FILES if other != name]
                    for other in others:
                        write(self.root / other, "old\n")
                    stderr = io.StringIO()
                    with self.refusing(IDENTITY_FILES[name], error), contextlib.redirect_stderr(stderr):
                        changed = write_identity(VERSION, root=self.root, edition="Cinnamon")
                    self.assertEqual("mine\n", (self.root / relative).read_text(encoding="utf-8"))
                    self.assertLessEqual({self.root / other for other in others}, set(changed))
                    self.assertNotIn(self.root / relative, changed)
                    for other in others:
                        self.assertIn(VERSION, (self.root / other).read_text(encoding="utf-8"))
                    self.assertEqual(1, len(stderr.getvalue().splitlines()), stderr.getvalue())
                    # The file itself, not base-files' link to it: that is what a person has to look at.
                    line = (f"[WARN] identity: {self.root / IDENTITY_FILES[name]} "
                            f"cannot be changed ({os.strerror(error)}), left as it is")
                    self.assertIn(line, stderr.getvalue())

    def test_up_to_date_is_said_only_when_it_is_true(self) -> None:
        from caramos_ota_update.context import MigrationContext

        def write_here(version: str, **options) -> list[Path]:
            return write_identity(version, root=self.root, edition="Cinnamon", **options)

        def said() -> list[str]:
            context, lines = MigrationContext(), []
            with mock.patch.object(context, "log", lines.append), contextlib.redirect_stderr(io.StringIO()), \
                    mock.patch("caramos_ota_update.context.write_version_metadata", write_here):
                context.update_release_file(VERSION)
            return lines[1:]

        write(self.root / "etc/issue", "mine\n")
        with self.refusing("etc/issue", errno.EPERM):
            self.assertIn(f"updated version metadata: {self.root / 'etc/os-release'}", said())
            self.assertEqual([], said())  # every other file is right by now, and the warning has named this one
        self.assertEqual([f"updated version metadata: {self.root / 'etc/issue'}"], said())
        self.assertEqual([f"version metadata already up to date: {VERSION}"], said())

    def test_a_folder_that_cannot_be_made(self) -> None:
        subprocess.run(["rm", "-rf", str(self.root / "etc/linuxmint")], check=True)
        real = Path.mkdir

        def refusing_mkdir(path, *args, **kwargs):
            if path == self.root / "etc/linuxmint":
                raise OSError(errno.EPERM, os.strerror(errno.EPERM), str(path))
            return real(path, *args, **kwargs)

        with mock.patch.object(Path, "mkdir", refusing_mkdir), contextlib.redirect_stderr(io.StringIO()):
            changed = write_identity(VERSION, root=self.root, edition="Cinnamon")
        self.assertNotIn(self.root / "etc/linuxmint/info", changed)
        self.assertEqual(version_metadata.issue_net_content(VERSION),
                         (self.root / "etc/issue.net").read_text(encoding="utf-8"))

    def test_every_other_failure_is_one(self) -> None:
        for error in (errno.EACCES, errno.ENOSPC, errno.EIO):
            with self.subTest(errno.errorcode[error]), self.refusing("etc/issue", error), \
                    self.assertRaises(OSError) as caught:
                write_identity(VERSION, root=self.root, edition="Cinnamon")
            self.assertEqual(error, caught.exception.errno)

    def test_the_release_file_is_a_failure(self) -> None:
        # CaramOS's own record of the release: an update that could not write it is not done.
        with self.refusing("etc/.caramos-release.caramos-ota", errno.EPERM), self.assertRaises(PermissionError):
            write_identity(VERSION, root=self.root, edition="Cinnamon")

    def test_diverted_mode_fails(self) -> None:
        self.make_diverted_root_over_1x()
        with self.refusing(f"{IDENTITY_DIR}/.issue.caramos-ota", errno.EPERM), self.assertRaises(PermissionError):
            write_identity(VERSION, root=self.root, edition="Cinnamon")

    def make_diverted_root_over_1x(self) -> None:
        for path in list(self.root.iterdir()):
            subprocess.run(["rm", "-rf", str(path)], check=True)
        self.make_diverted_root()


class ModeTests(IdentityTestCase):
    def test_mode_from_diversions(self) -> None:
        diversions = self.root / "var/lib/dpkg/diversions"
        self.assertIsNone(diverted_by(self.root, "/usr/lib/os-release"))
        self.assertEqual("direct", identity_mode(self.root))
        write(diversions, f"/usr/lib/os-release\n/usr/lib/os-release.distrib\n{BRANDING}\n")
        self.assertEqual(BRANDING, diverted_by(self.root, "/usr/lib/os-release"))
        self.assertEqual("diverted", identity_mode(self.root))
        write(diversions, "/usr/lib/os-release\n/usr/lib/os-release.distrib\nsomething-else\n")
        self.assertEqual("something-else", diverted_by(self.root, "/usr/lib/os-release"))
        self.assertEqual("direct", identity_mode(self.root))
        # Another file diverted by caramos-branding does not count, nor a record cut short.
        write(diversions, f"/etc/issue\n/etc/issue.distrib\n{BRANDING}\n/usr/lib/os-release\n/usr/lib/os-release.d\n")
        self.assertIsNone(diverted_by(self.root, "/usr/lib/os-release"))
        self.assertEqual(BRANDING, diverted_by(self.root, "/etc/issue"))
        self.assertEqual("direct", identity_mode(self.root))

    def test_unknown_mode_refused(self) -> None:
        with self.assertRaises(ValueError):
            write_identity(VERSION, root=self.root, mode="sideways", edition="Cinnamon")

    def test_identity_paths(self) -> None:
        self.assertEqual([self.root / "etc/caramos-release", *(self.root / path for _name, path in identity.DIRECT_FILES)],
                         identity.identity_paths(self.root))
        write(self.root / "var/lib/dpkg/diversions", DIVERSIONS)
        self.assertEqual([self.root / "etc/caramos-release", *(self.root / IDENTITY_DIR / name for name in IDENTITY_FILES)],
                         identity.identity_paths(self.root))
        # On the real root, the direct mode names what caramos-ota always named.
        self.assertEqual(list(version_metadata_files(VERSION)), identity.identity_paths(Path("/"), mode="direct"))

    def test_context_dry_run_names_the_paths_of_the_mode(self) -> None:
        from caramos_ota_update.context import MigrationContext

        for mode in ("direct", "diverted"):
            with self.subTest(mode=mode):
                context = MigrationContext(dry_run=True)
                lines: list[str] = []
                with mock.patch.object(context, "log", lines.append), \
                        mock.patch.object(identity, "identity_mode", return_value=mode), \
                        mock.patch.object(identity, "write_identity") as writer:
                    context.update_release_file(VERSION)
                writer.assert_not_called()
                named = [line.removeprefix("would write version metadata: ") for line in lines[1:]]
                self.assertEqual([str(path) for path in identity.identity_paths(Path("/"), mode=mode)], named)
                if mode == "diverted":
                    self.assertIn("/etc/caramos/identity/os-release", named)
                    self.assertNotIn("/etc/os-release", named)

    def test_write_version_metadata_picks_the_mode(self) -> None:
        with mock.patch.object(identity, "write_identity", return_value=[]) as writer:
            self.assertEqual([], version_metadata.write_version_metadata(VERSION, dry_run=True))
        writer.assert_called_once_with(VERSION, dry_run=True)


class DivertedModeTests(IdentityTestCase):
    def test_diverted_mode_atomic(self) -> None:
        # ID-03's unit part: each identity file is replaced (a new inode), the symlinks stay, no temporary file is left.
        self.make_diverted_root()
        identity_dir = self.root / IDENTITY_DIR
        inodes = {name: (identity_dir / name).stat().st_ino for name in IDENTITY_FILES}
        changed = write_identity(VERSION, root=self.root, edition="Xfce")
        self.assertEqual(
            [self.root / "etc/caramos-release", *(identity_dir / name for name in IDENTITY_FILES)], changed
        )
        expected = {
            "os-release": version_metadata.os_release_content(VERSION, "Xfce"),
            "lsb-release": version_metadata.lsb_release_content(VERSION, "Xfce"),
            "issue": version_metadata.issue_content(VERSION),
            "issue.net": version_metadata.issue_net_content(VERSION),
            "info": version_metadata.linuxmint_info_content(VERSION, "Xfce"),
        }
        for name, path in IDENTITY_FILES.items():
            with self.subTest(name=name):
                target = identity_dir / name
                self.assertNotEqual(inodes[name], target.stat().st_ino)
                self.assertFalse(target.is_symlink())
                self.assertEqual(expected[name], target.read_text(encoding="utf-8"))
                self.assertEqual(0o644, stat.S_IMODE(target.stat().st_mode))
                self.assertTrue((self.root / path).is_symlink())
                self.assertEqual(f"/etc/caramos/identity/{name}", os.readlink(self.root / path))
        self.assertEqual("../usr/lib/os-release", os.readlink(self.root / "etc/os-release"))
        self.assertEqual(sorted(IDENTITY_FILES), sorted(os.listdir(identity_dir)))
        self.assertEqual([], [name for name in os.listdir(self.root / "etc") if name.startswith(".")])

    def test_diverted_mode_takes_only_the_series_from_the_originals(self) -> None:
        # ID-07's unit part: Mint's names come from caramos-ota's table, never from the diverted originals; os-release
        # is read for the series alone, and one that names none of ours changes nothing.
        self.make_diverted_root(distrib=POISON)
        opened: list[str] = []

        def tracking(real):
            def tracking_open(path, *args, **kwargs):
                if isinstance(path, (str, bytes, os.PathLike)):
                    opened.append(os.fsdecode(path))
                return real(path, *args, **kwargs)
            return tracking_open

        later = dataclasses.replace(series.ALL[0], mint_name="Linux Mint 22.4", mint="zara")
        with mock.patch.object(series, "ALL", (later,)), \
                mock.patch("os.open", tracking(os.open)), mock.patch("io.open", tracking(io.open)), \
                mock.patch("builtins.open", tracking(open)):
            write_identity(VERSION, root=self.root, edition="Cinnamon")
        self.assertIn(str(self.root / IDENTITY_DIR), "\n".join(opened), "the tracking sees the writer's opens")
        identity_dir = self.root / IDENTITY_DIR
        self.assertIn("CODENAME=zara\n", (identity_dir / "info").read_text(encoding="utf-8"))
        self.assertIn("DISTRIB_CODENAME=zara\n", (identity_dir / "lsb-release").read_text(encoding="utf-8"))
        self.assertIn('CARAMOS_BASE="Linux Mint 22.4"\n', (identity_dir / "os-release").read_text(encoding="utf-8"))
        for path in [*identity_dir.iterdir(), self.root / "etc/caramos-release"]:
            self.assertNotIn("poison", path.read_text(encoding="utf-8"))
        # Neither the symlinks nor the diverted originals were opened, but for the one that tells whether Mint's own tool
        # moved the computer to Mint 27 (test_moved_by_mint).
        for name, path in IDENTITY_FILES.items():
            self.assertNotIn(str(self.root / path), opened)
            if name != "os-release":
                self.assertNotIn(str(self.root / f"{path}.distrib"), opened)
            self.assertEqual(POISON, (self.root / f"{path}.distrib").read_text(encoding="utf-8"))

    def test_identity_file_that_is_a_symlink_is_replaced_not_followed(self) -> None:
        self.make_diverted_root()
        victim = self.outside / "victim"
        victim.write_text("keep\n", encoding="utf-8")
        (self.root / IDENTITY_DIR / "issue").unlink()
        (self.root / IDENTITY_DIR / "issue").symlink_to(victim)
        write_identity(VERSION, root=self.root, edition="Cinnamon")
        self.assertEqual("keep\n", victim.read_text(encoding="utf-8"))
        self.assertFalse((self.root / IDENTITY_DIR / "issue").is_symlink())
        self.assertEqual(version_metadata.issue_content(VERSION),
                         (self.root / IDENTITY_DIR / "issue").read_text(encoding="utf-8"))

    def test_symlinked_identity_folder_refused(self) -> None:
        self.make_diverted_root()
        subprocess.run(["rm", "-rf", str(self.root / IDENTITY_DIR)], check=True)
        (self.root / IDENTITY_DIR).symlink_to(self.outside)
        with self.assertRaises(IdentityPathError):
            write_identity(VERSION, root=self.root, edition="Cinnamon")
        self.assertEqual([], self.files_outside())
        self.assertFalse((self.root / "etc/caramos-release").exists())

    def test_missing_identity_files_are_created(self) -> None:
        self.make_diverted_root()
        subprocess.run(["rm", "-rf", str(self.root / "etc/caramos")], check=True)
        write_identity(VERSION, root=self.root, edition="Cinnamon")
        self.assertEqual(sorted(IDENTITY_FILES), sorted(os.listdir(self.root / IDENTITY_DIR)))


class BothModesTests(IdentityTestCase):
    def test_unchanged_files_not_rewritten(self) -> None:
        for mode, make in (("direct", self.make_1x_root), ("diverted", self.make_diverted_root)):
            with self.subTest(mode=mode):
                for path in list(self.root.iterdir()):
                    subprocess.run(["rm", "-rf", str(path)], check=True)
                make()
                self.assertNotEqual([], write_identity(VERSION, root=self.root, edition="Cinnamon"))
                inodes = {
                    str(path): path.lstat().st_ino for path in self.root.rglob("*") if not path.is_dir()
                }
                self.assertEqual([], write_identity(VERSION, root=self.root, edition="Cinnamon"))
                self.assertEqual(
                    inodes, {str(path): path.lstat().st_ino for path in self.root.rglob("*") if not path.is_dir()}
                )

    def test_edition_from_root(self) -> None:
        for mode, make, info in (
            ("direct", self.make_1x_root, "etc/linuxmint/info"),
            ("diverted", self.make_diverted_root, "etc/caramos/identity/info"),
        ):
            with self.subTest(mode=mode):
                for path in list(self.root.iterdir()):
                    subprocess.run(["rm", "-rf", str(path)], check=True)
                make()
                write(self.root / "usr/bin/xfce4-session", "")
                write_identity(VERSION, root=self.root)
                self.assertIn('EDITION="Xfce"\n', (self.root / info).read_text(encoding="utf-8"))
                (self.root / "usr/bin/xfce4-session").unlink()
                write(self.root / "usr/bin/cinnamon", "")
                write_identity(VERSION, root=self.root)
                self.assertIn('EDITION="Cinnamon"\n', (self.root / info).read_text(encoding="utf-8"))

    def test_invalid_version_writes_nothing(self) -> None:
        self.make_1x_root()
        with self.assertRaises(version_metadata.VersionMetadataError):
            write_identity("1.7.0\nNAME=x", root=self.root, edition="Cinnamon")
        self.assertFalse((self.root / "etc/caramos-release").exists())


class SeriesOfTheRootTests(IdentityTestCase):
    """The names follow Mint's own os-release under the root, not the computer that writes."""

    def names(self) -> tuple[str, str, str]:
        content = (self.root / IDENTITY_DIR / "os-release").read_text(encoding="utf-8")
        return tuple(re.search(rf"^{key}=\"?([^\"\n]*)", content, re.MULTILINE)[1]
                     for key in ("UBUNTU_CODENAME", "VERSION_CODENAME", "CARAMOS_BASE"))

    def test_a_computer_that_goes_from_22_to_27(self) -> None:
        self.make_diverted_root(distrib=MINT_OS_RELEASE)
        write_identity(VERSION, root=self.root, edition="Cinnamon")
        self.assertEqual(("noble", "zena", "Linux Mint 22.3"), self.names())
        # Mint's upgrade puts its new file at the diverted place; CaramOS's names are the old ones until this runs.
        write(self.root / "usr/lib/os-release.distrib", MINT_OS_RELEASE.replace("noble", "resolute"))
        # The caramos-ota of 1.x leaves such a computer alone (test_moved_by_mint); the one that comes with 2.0 does it.
        with mock.patch.object(release, "TOOL_VERSION", "2.0.0-0caramos1"):
            write_identity("2.0.0", root=self.root, edition="Cinnamon")
        self.assertEqual(("resolute", "adrien", "Linux Mint 27"), self.names())
        self.assertIn('UBUNTU_CODENAME="resolute"', (self.root / "etc/caramos-release").read_text(encoding="utf-8"))
        for name in ("lsb-release", "info"):
            self.assertIn("CODENAME=adrien\n", (self.root / IDENTITY_DIR / name).read_text(encoding="utf-8"))

    def test_the_caramos_ota_of_1x_while_caramos_upgrade_runs(self) -> None:
        """caramos-upgrade is at work: the caramos-ota of 1.x writes the names of 27 too (dropped in the join of 6a051356f,
        rev-join-4)."""
        self.make_diverted_root(distrib=MINT_OS_RELEASE)
        write_identity(VERSION, root=self.root, edition="Cinnamon")
        write(self.root / "var/lib/caramos/upgrading", "{}")
        write(self.root / "usr/bin/caramos-upgrade", "")
        write(self.root / "usr/lib/os-release.distrib", MINT_OS_RELEASE.replace("noble", "resolute"))
        with caramos_ota_of_1x():
            write_identity("2.0.0", root=self.root, edition="Cinnamon")
        self.assertEqual(("resolute", "adrien", "Linux Mint 27"), self.names())


class TrialVersionTests(IdentityTestCase):
    """What a person reads says that it is a trial version, until the update that takes the package's file away."""

    def test_the_names_with_and_without_the_file(self) -> None:
        self.make_diverted_root(distrib=MINT_OS_RELEASE)
        file = self.root / trial.FILE
        plain = "CaramOS 2.0.0 Cinnamon"
        for there, name in ((True, plain + " (bản dùng thử)"), (False, plain)):
            with self.subTest(there):
                if there:
                    write(file, "2.0.0~test2\n")
                else:
                    file.unlink()
                write_identity("2.0.0", root=self.root, edition="Cinnamon")
                for identity, key in (("os-release", "PRETTY_NAME"), ("lsb-release", "DISTRIB_DESCRIPTION"), ("info", "DESCRIPTION")):
                    content = (self.root / IDENTITY_DIR / identity).read_text(encoding="utf-8")
                    self.assertIn(f'{key}="{name}"\n', content)
                # Programs compare this one.
                self.assertIn('VERSION_ID="2.0.0"\n', (self.root / IDENTITY_DIR / "os-release").read_text(encoding="utf-8"))


class HelperIdentityTests(IdentityTestCase):
    def run_helper(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(HELPER), *args],
            cwd=self.outside,
            env={"PATH": PATH, "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", **(env or {})},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_helper_direct(self) -> None:
        self.make_1x_root()
        result = self.run_helper("identity", "--root", str(self.root))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("identity: direct, 6 files written\n", result.stdout)
        self.assertEqual("", result.stderr)
        self.assertIn(f'VERSION="{PRODUCT_VERSION}"', (self.root / "usr/lib/os-release").read_text(encoding="utf-8"))
        self.assertTrue((self.root / "etc/os-release").is_symlink())
        self.assertEqual([], self.files_outside())
        result = self.run_helper("identity", "--root", str(self.root))
        self.assertEqual("identity: direct, 0 files written\n", result.stdout)

    def test_helper_diverted_from_dpkg_root(self) -> None:
        self.make_diverted_root()
        result = self.run_helper("identity", env={"DPKG_ROOT": str(self.root)})
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("identity: diverted, 6 files written\n", result.stdout)
        self.assertIn(
            f"RELEASE={PRODUCT_VERSION}\n", (self.root / IDENTITY_DIR / "info").read_text(encoding="utf-8")
        )
        self.assertEqual([], self.files_outside())

    def test_helper_error_goes_to_stderr(self) -> None:
        self.make_1x_root()
        (self.root / "etc/os-release").unlink()
        (self.root / "etc/os-release").symlink_to("/usr/lib/os-release")
        result = self.run_helper("identity", "--root", str(self.root))
        self.assertEqual(1, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertIn("caramos-package-helper: identity:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_helper_empty_root_is_an_error(self) -> None:
        result = self.run_helper("identity", "--root", "", env={"DPKG_ROOT": str(self.root)})
        self.assertEqual(1, result.returncode)
        self.assertIn("--root must be an absolute folder", result.stderr)
        self.assertEqual([], os.listdir(self.root))


if __name__ == "__main__":
    unittest.main()
