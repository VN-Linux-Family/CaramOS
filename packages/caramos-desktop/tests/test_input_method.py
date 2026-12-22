"""The input method (plan-phase-2c Task 9): Fcitx 5 and Lotus from caramos-settings-common, one Lotus source on a machine
(TC-MS-21), and the unit that turns the Lotus server on for every account.

FilesTests compares the payload with the constants of caramos-ota's migrations, hook 0150 and the overlay. The others
install packages whose scripts tools/maintscripts.py composed from the real area files
(debian/caramos-settings-common.d/35-input-method.*) and payload, or the built package (RealPackageTests, `make test`).
Nothing here touches the systemd or the apt of this machine: deb-systemd-helper works in $DPKG_ROOT, systemctl gets it as
--root, and apt reads nothing but the fake root.
"""

from __future__ import annotations

import configparser
import hashlib
import importlib
import os
import re
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from fakepkg import PACKAGE_DIR, composed_deb, failpoints
from harness import KILLED, UNATTENDED, FakeRoot, debs, ota_deb, require_tools

PACKAGE = "caramos-settings-common"
PAYLOAD = PACKAGE_DIR / "payload" / PACKAGE
AREA = PACKAGE_DIR / "debian" / f"{PACKAGE}.d"
REPO = PACKAGE_DIR.parents[1]
OTA_PACKAGES = PACKAGE_DIR.parent / "caramos-ota/usr/lib/python3/dist-packages"
HOOK = REPO / "config/hooks/live/0150-fcitx5-lotus.hook.chroot"
OVERLAY = REPO / "config/includes.chroot"

SOURCE = "/etc/apt/sources.list.d/fcitx5-lotus.list"
KEY = "/etc/apt/keyrings/fcitx5-lotus.gpg"
PROFILE = "/etc/profile.d/caramos-fcitx5.sh"
SKEL = "/etc/skel/.config"
SKEL_ENVIRONMENT = f"{SKEL}/environment.d/90-fcitx5-lotus.conf"
SKEL_CONFIG = f"{SKEL}/fcitx5/config"
SKEL_LOTUS = f"{SKEL}/fcitx5/conf/lotus.conf"
SKEL_PROFILE = f"{SKEL}/fcitx5/profile"
SKEL_XINPUTRC = "/etc/skel/.xinputrc"
AUTOSTART_FCITX = "/etc/xdg/autostart/org.fcitx.Fcitx5.desktop"
AUTOSTART_LOTUS = "/etc/xdg/autostart/caramos-fcitx5-lotus-enable.desktop"
CLASSICUI = "/etc/xdg/fcitx5/conf/classicui.conf"
LOGIN_PROGRAM = "/usr/libexec/caramos/caramos-fcitx5-lotus-enable"
BOOT_PROGRAM = "/usr/libexec/caramos/caramos-fcitx5-lotus-system-enable"
UNIT = "caramos-fcitx5-lotus-system-enable.service"
UNIT_FILE = f"/usr/lib/systemd/system/{UNIT}"

# The brief's table; but for the two files that name a program, what both 1.5.4 ISOs have.
SHA256 = {
    SOURCE: "4b95681019c827b0fa665e37db35e23fecd3caf52b043b2821eb316f1d4eac5d",
    KEY: "5920b30200a770e98260fd1b9dd7a7bcc9557f1fd8275fa630a4963ab5a0a9f2",
    PROFILE: "4533f8bf6b8bf0d3d26af50140a7f9e30326ed48ba28fa04f73928d5bfbc8bc0",
    SKEL_ENVIRONMENT: "4575fe69f8f7efe16c5dc3bdf6d4dc7edd4be14adc110c98f02bed2842a56a89",
    SKEL_CONFIG: "dfef1ddbb74ff9f72be19bd99efc2eff22e130041b8d531d473bc2ba3af4f622",
    SKEL_LOTUS: "fc0153998e087a1ab93b7e5dc73c1b2035c1c909da6cec83d78fcea80b8eb00e",
    SKEL_PROFILE: "e1f8848e8310e4b90a771c5acfae76c0b2116e7adf16c5560e37d35d9ad57b09",
    SKEL_XINPUTRC: "29b905231d020c86f1ec58403f5325e2d968b5727fa6a8f9a79222313859c040",
    AUTOSTART_FCITX: "ed4e0cdf14610690000fc862f858976924b8ffbfc675c7ce9f3943b4d5c522e8",
    AUTOSTART_LOTUS: "29090da4e05d95b7",
    CLASSICUI: "0b8e5cb4528cec5b30f046fc5232edf907a5e3e46808f45427b30e208102d2fb",
    LOGIN_PROGRAM: "563dbebe9ab88328ae8635cb9bbb213f17a5bb0a55ac500ce4395ddd102ab1b4",
    BOOT_PROGRAM: "0040760568ca57e99b1909e2fd4b2414362afdf6735ee1729aa7f15b9a13cdb0",
    UNIT_FILE: "9d6af25d89ccbc11",
}
PROGRAMS = (LOGIN_PROGRAM, BOOT_PROGRAM)
CONFFILES = tuple(path for path in SHA256 if path.startswith("/etc/"))
# What stays away when a person deleted it on a 1.x machine, and what comes back.
STAYS_DELETED = (
    PROFILE, AUTOSTART_FCITX, AUTOSTART_LOTUS, SKEL_ENVIRONMENT, SKEL_CONFIG, SKEL_LOTUS, SKEL_PROFILE, SKEL_XINPUTRC
)  # fmt: skip
COMES_BACK = (SOURCE, KEY, CLASSICUI)
KEY_FINGERPRINT = "321E097BA44B5A53DB8BA81D55991878A14D5828"
LOTUS = "https://fcitx5-lotus.pages.dev/apt/noble noble main"

# CaramOS 1.x, as the 1.5.4 ISOs have it (both editions alike).
OLD_LOGIN_PROGRAM = "/usr/local/bin/caramos-fcitx5-lotus-enable"
OLD_BOOT_PROGRAM = "/usr/local/sbin/caramos-fcitx5-lotus-system-enable"
OLD_UNIT_FILE = f"/etc/systemd/system/{UNIT}"
OLD_UNIT_SHA256 = "ae0f7a7206b9fdc98809741b61c413817f07bc096f8ea3acd363d4a7be75b001"
OLD_AUTOSTART_SHA256 = "43ea2a562e915557feab0a6480af334c0de5e4ef88e0eed87b48b539c692035c"
OLD_TRACES = (OLD_LOGIN_PROGRAM, OLD_BOOT_PROGRAM, OLD_UNIT_FILE)
WANTS = f"/etc/systemd/system/multi-user.target.wants/{UNIT}"
RELATIVE_LINK = f"../{UNIT}"  # what migration v1_0_12 made, on both ISOs
LINKS_OF_1X = (RELATIVE_LINK, OLD_UNIT_FILE)  # and what `systemctl enable` of a person makes
HELPER_STATE = "/var/lib/systemd/deb-systemd-helper-enabled"
LIST = "/var/lib/caramos/input-method-deleted"
# Folders that every real system has and the fake root does not: deb-systemd-helper makes them there and leaves them.
SYSTEM_FOLDERS = ("/etc/systemd/system", "/var/lib/systemd")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def shipped(path: str) -> bytes:
    return (PAYLOAD / path.lstrip("/")).read_bytes()


def migration(name: str):
    with mock.patch.object(sys, "path", [str(OTA_PACKAGES), *sys.path]):
        return importlib.import_module(f"caramos_ota_update.migrations.{name}")


def old_text(path: str) -> bytes:
    """What a 1.x machine has at an old path: the file of today with the programs where they were."""
    today = {OLD_LOGIN_PROGRAM: LOGIN_PROGRAM, OLD_BOOT_PROGRAM: BOOT_PROGRAM, OLD_UNIT_FILE: UNIT_FILE}
    text = shipped(today.get(path, path)).decode("utf-8", "surrogateescape")
    text = text.replace(LOGIN_PROGRAM, OLD_LOGIN_PROGRAM) if path == AUTOSTART_LOTUS else text
    text = text.replace(BOOT_PROGRAM, OLD_BOOT_PROGRAM) if path == OLD_UNIT_FILE else text
    return text.encode("utf-8", "surrogateescape")


def area(kind: str) -> dict[str, str]:
    path = AREA / f"35-input-method.{kind}"
    return {path.name: path.read_text(encoding="utf-8")} if path.exists() else {}


def input_method_deb(folder: Path, version: str = "1", changed: dict[str, bytes] | None = None) -> Path:
    """caramos-settings-common with nothing but this area, its scripts made by the real tool."""
    files = {path: (shipped(path), 0o755 if path in PROGRAMS else 0o644) for path in SHA256}
    files |= {path: (content, 0o644) for path, content in (changed or {}).items()}
    areas = {name: text for kind in ("preinst", "postinst", "prerm", "postrm") for name, text in area(kind).items()}
    checksums = {path: [SHA256[path]] for path in CONFFILES if path != AUTOSTART_LOTUS}
    checksums[AUTOSTART_LOTUS] = [OLD_AUTOSTART_SHA256]
    return composed_deb(folder, PACKAGE, files, version=version, areas=areas, checksums=checksums)


class InputMethodCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-input-method-debs-")
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.first = input_method_deb(cls.folder)
        cls.second = input_method_deb(cls.folder, "2")
        cls.third = input_method_deb(cls.folder, "3")

    def new_root(self, *, traced: bool = False, systemctl: bool = False) -> FakeRoot:
        """An empty Mint. With `systemctl`, deb-systemd-helper asks the real one (with --root), as on a machine."""
        tmp = tempfile.TemporaryDirectory(prefix="caramos-input-method-root-")
        self.addCleanup(tmp.cleanup)
        root = FakeRoot(Path(tmp.name), traced=traced)
        self.addCleanup(root.close)
        root.mint()
        for folder in SYSTEM_FOLDERS:
            (root.base / folder.lstrip("/")).mkdir(parents=True, exist_ok=True)
        if systemctl:
            require_tools("systemctl")
            root.write("/usr/bin/systemctl", "#!/bin/false\nonly looked for: PATH has the real one\n", 0o755)
        return root

    def old_root(self, *, without: tuple[str, ...] = (), link: str | None = RELATIVE_LINK, **options) -> FakeRoot:
        """CaramOS 1.x: the files of the 1.5.4 ISOs, but for those a person deleted, and the unit's link."""
        root = self.new_root(**options)
        for path in (*CONFFILES, *OLD_TRACES):
            if path not in without:
                root.write(path, old_text(path), 0o755 if "/usr/local/" in path else 0o644)
        if link is not None:
            self.link(root, link)
        return root

    @staticmethod
    def link(root: FakeRoot, target: str) -> None:
        path = root.base / WANTS.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        path.symlink_to(target)

    @staticmethod
    def link_of(root: FakeRoot) -> str | None:
        path = root.base / WANTS.lstrip("/")
        return os.readlink(path) if path.is_symlink() else None

    @staticmethod
    def exists(root: FakeRoot, path: str) -> bool:
        return os.path.lexists(root.base / path.lstrip("/"))

    @staticmethod
    def delete(root: FakeRoot, *paths: str) -> None:
        for path in paths:
            (root.base / path.lstrip("/")).unlink()

    def assert_nothing_left(self, root: FakeRoot) -> None:
        """No file of an install that is done: neither dpkg's nor ours."""
        left = [path for path in root.leftovers() if re.search(r"\.(dpkg|caramos)-\w+$", path) or f"/{path}" == LIST]
        self.assertEqual(left, [])

    def assert_present(self, root: FakeRoot, *paths: str) -> None:
        for path in paths:
            with self.subTest(path=path):
                self.assertTrue(self.exists(root, path), path)
                self.assertEqual(root.read(path).encode("utf-8", "surrogateescape"), shipped(path))

    def assert_absent(self, root: FakeRoot, *paths: str) -> None:
        self.assertEqual([path for path in paths if self.exists(root, path)], [])


class FilesTests(unittest.TestCase):
    def test_contents_are_the_briefs(self) -> None:
        for path, expected in SHA256.items():
            with self.subTest(path=path):
                self.assertTrue(sha256(shipped(path)).startswith(expected), sha256(shipped(path)))

    def test_contents_are_the_migrations(self) -> None:
        """Every file is what 1.x writes, with only the two paths of the programs replaced."""
        defaults = migration("v1_0_9.configure_fcitx5")
        keep = migration("20261105120000_keep_lotus_settings.migration")
        hook = HOOK.read_text(encoding="utf-8")

        def written_by_hook(path: str) -> str:
            return re.search(rf"^cat > {re.escape(path)} <<'(\w+)'\n(.*?)^\1$", hook, re.MULTILINE | re.DOTALL)[2]

        source_line = re.search(r"^printf '(deb .*)\\n' ", hook, re.MULTILINE)[1]
        boot = migration("20261006090100_fix_lotus_boot_deadlock.migration")
        expected = {
            SOURCE: source_line.replace("%s", "noble") + "\n",
            PROFILE: defaults.PROFILE_CONFIG,
            SKEL_ENVIRONMENT: defaults.ENVIRONMENT_CONFIG,
            SKEL_CONFIG: defaults.FCITX5_CONFIG,
            SKEL_LOTUS: defaults.LOTUS_CONFIG,
            SKEL_PROFILE: keep.reordered_profile(defaults.FCITX5_PROFILE_CONFIG),
            SKEL_XINPUTRC: (OVERLAY / "etc/skel/.xinputrc").read_text(encoding="utf-8"),
            AUTOSTART_FCITX: written_by_hook(AUTOSTART_FCITX),
            AUTOSTART_LOTUS: written_by_hook(AUTOSTART_LOTUS).replace(OLD_LOGIN_PROGRAM, LOGIN_PROGRAM),
            CLASSICUI: migration("20261010120100_lighten_desktop_session.migration").FCITX_CLASSICUI_CONFIG,
            LOGIN_PROGRAM: keep.LOGIN_HELPER_SCRIPT,
            BOOT_PROGRAM: migration("20261130120100_lotus_server_without_reload.migration").LOTUS_SYSTEM_HELPER_SCRIPT,
            UNIT_FILE: boot.SYSTEM_ENABLE_SERVICE_CONFIG.replace(OLD_BOOT_PROGRAM, BOOT_PROGRAM),
        }
        self.assertEqual(set(SHA256) - set(expected), {KEY})
        for path, text in expected.items():
            with self.subTest(path=path):
                self.assertEqual(shipped(path).decode("utf-8"), text)

    def test_the_old_files_of_these_tests_are_the_isos(self) -> None:
        table = (PACKAGE_DIR / "data/known-checksums.tsv").read_text(encoding="utf-8")
        known = {tuple(line.split("\t")[:2]) for line in table.splitlines()}
        for path in (*CONFFILES, *OLD_TRACES):
            with self.subTest(path=path):
                self.assertIn((path, sha256(old_text(path))), known)
        self.assertEqual(sha256(old_text(OLD_UNIT_FILE)), OLD_UNIT_SHA256)
        self.assertEqual(sha256(old_text(AUTOSTART_LOTUS)), OLD_AUTOSTART_SHA256)

    def test_key_is_lotus_own(self) -> None:
        require_tools("gpg")
        with tempfile.TemporaryDirectory(prefix="caramos-gpg-") as home:
            result = subprocess.run(
                ["gpg", "--homedir", home, "--show-keys", "--with-colons", str(PAYLOAD / KEY.lstrip("/"))],
                capture_output=True, text=True, check=True,
            )  # fmt: skip
        self.assertEqual(re.findall(r"^fpr:+([0-9A-F]+):", result.stdout, re.MULTILINE), [KEY_FINGERPRINT])
        self.assertIn(f"signed-by={KEY}]", shipped(SOURCE).decode())

    def test_programs_exist(self) -> None:
        """Every Exec and ExecStart of ours is a 0755 file of the package, and fcitx5 is a dependency of both metas."""
        commands = []
        for path in (AUTOSTART_FCITX, AUTOSTART_LOTUS, UNIT_FILE):
            commands += re.findall(r"^Exec(?:Start)?=(\S+)", shipped(path).decode("utf-8"), re.MULTILINE)
        self.assertEqual(commands, ["fcitx5", LOGIN_PROGRAM, BOOT_PROGRAM])
        for path in PROGRAMS:
            with self.subTest(path=path):
                self.assertEqual((PAYLOAD / path.lstrip("/")).stat().st_mode & 0o755, 0o755)
                self.assertEqual(shipped(path).split(b"\n", 1)[0], b"#!/bin/sh")
        control = (PACKAGE_DIR / "debian/control").read_text(encoding="utf-8")
        for stanza in control.split("\n\n"):
            if stanza.startswith("Package: caramos-desktop-"):
                self.assertRegex(stanza, r"\n fcitx5,\n fcitx5-lotus,\n")

    def test_unit_never_holds_the_start_up(self) -> None:
        """What hung old machines at boot: the unit waited for a server that starts after multi-user.target."""
        unit = configparser.ConfigParser(strict=False)
        unit.optionxform = str
        unit.read_string(shipped(UNIT_FILE).decode("utf-8"))
        self.assertEqual(unit["Service"]["TimeoutStartSec"], "90")
        self.assertEqual(unit["Install"]["WantedBy"], "multi-user.target")
        starts = [line.strip() for line in shipped(BOOT_PROGRAM).decode().splitlines() if "systemctl start" in line]
        self.assertEqual(starts, ['systemctl start --no-block "$unit" >/dev/null 2>&1 || true'])

    def test_scripts_start_and_stop_nothing(self) -> None:
        for kind in ("preinst", "postinst", "postrm"):
            text = "\n".join(line for line in area(kind).popitem()[1].splitlines() if not line.lstrip().startswith("#"))
            with self.subTest(kind=kind):
                self.assertNotRegex(text, r"systemctl|deb-systemd-invoke|(?<![-.\w])service\s|invoke-rc|fcitx5 -d|killall")


class SourceTests(InputMethodCase):
    """TC-MS-21: one Lotus source, owned by the package."""

    def read_sources(self, root: FakeRoot) -> subprocess.CompletedProcess[str]:
        """apt reads the sources of the root, and nothing of this machine. It opens no connection."""
        for folder in ("etc/apt/apt.conf.d", "etc/apt/preferences.d", "var/lib/apt/lists/partial", "var/cache/apt"):
            (root.base / folder).mkdir(parents=True, exist_ok=True)
        environment = {**root.env(), "APT_CONFIG": "/dev/null"}
        command = ["apt-get", "-o", f"Dir={root.base}", "-o", f"Dir::State::status={root.admindir}/status"]
        command += ["-o", "APT::Architecture=amd64", "update", "--print-uris"]
        return subprocess.run(command, capture_output=True, text=True, check=False, env=environment)

    def test_ms21_one_lotus_source(self) -> None:
        require_tools("apt-get")
        root = self.new_root()
        for path in (SOURCE, KEY):
            root.write(path, old_text(path))
        root.install(self.first)
        self.assert_present(root, SOURCE, KEY)
        self.assert_nothing_left(root)
        for path in (SOURCE, KEY):
            command = ["dpkg-query", f"--admindir={root.admindir}", "-S", path]
            owner = subprocess.run(command, capture_output=True, text=True, check=True)
            self.assertEqual(owner.stdout, f"{PACKAGE}: {path}\n")
        result = self.read_sources(root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Signed-By", result.stderr)
        self.assertIn("https://fcitx5-lotus.pages.dev", result.stdout)
        # The test sees the fault: two sources for one address, with two keys.
        root.write("/etc/apt/sources.list.d/lotus.list", f"deb [signed-by=/etc/apt/keyrings/lotus.gpg] {LOTUS}\n")
        result = self.read_sources(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Conflicting values set for option Signed-By", result.stderr)

    def test_own_lotus_source_of_a_person_stays_the_only_one(self) -> None:
        """Ours next to it would stop every `apt update` of the machine. Its key comes all the same: alone it does
        nothing."""
        require_tools("apt-get")
        line = f"deb [arch=amd64 signed-by=/etc/apt/keyrings/lotus.gpg] {LOTUS}\n"
        stanza = (
            "Types: deb\nURIs: https://fcitx5-lotus.pages.dev/apt/noble\nSuites: noble\nComponents: main\n"
            "Signed-By: /etc/apt/keyrings/lotus.gpg\n"
        )
        for path, text in (
            ("/etc/apt/sources.list.d/lotus.list", line),
            ("/etc/apt/sources.list.d/lotus.sources", stanza),
            ("/etc/apt/sources.list", f"# mine\n{line}"),
        ):
            for old in (False, True):
                with self.subTest(path=path, old=old):
                    root = self.old_root(without=(SOURCE,)) if old else self.new_root()
                    root.write(path, text)
                    result = root.install(self.first)
                    self.assertIn(f"input method: {SOURCE} stays away", result.stdout)
                    self.assert_absent(root, SOURCE)
                    self.assert_present(root, KEY)
                    self.assert_nothing_left(root)
                    self.assertEqual(self.read_sources(root).returncode, 0)
                    root.install(self.second)
                    self.assert_absent(root, SOURCE)

    def test_a_source_that_apt_does_not_read_is_no_source(self) -> None:
        root = self.new_root()
        root.write("/etc/apt/sources.list.d/lotus.list", f"# deb {LOTUS}\n")
        root.write("/etc/apt/sources.list.d/lotus.list.save", f"deb {LOTUS}\n")
        root.install(self.first)
        self.assert_present(root, SOURCE)

    def test_key_changes_with_the_package(self) -> None:
        """The day Lotus signs with another key, a new version of the package brings it, without a question."""
        root = self.old_root()
        root.install(self.first)
        new = input_method_deb(self.folder, "4", {KEY: b"another key"})
        root.install(new)
        self.assertEqual(root.read(KEY), "another key")
        self.assert_nothing_left(root)


class DeletedTests(InputMethodCase):
    """What a person deleted on a 1.x machine: Fcitx must not be back in the session of someone who uses another input
    method."""

    def test_deleted_on_1x_stays_deleted(self) -> None:
        for path in STAYS_DELETED:
            with self.subTest(path=path):
                root = self.old_root(without=(path,))
                result = root.install(self.first)
                self.assertIn(f"input method: {path} stays away", result.stdout)
                self.assert_absent(root, path)
                self.assert_present(root, *(other for other in CONFFILES if other != path))
                self.assert_nothing_left(root)

    def test_all_deleted_on_1x_and_the_old_files_gone_later(self) -> None:
        changed = {path: shipped(path) + b"# new\n" for path in STAYS_DELETED}
        new = input_method_deb(self.folder, "5", changed)
        for trace in OLD_TRACES:
            with self.subTest(trace=trace):
                gone = tuple(path for path in OLD_TRACES if path != trace)
                root = self.old_root(without=(*STAYS_DELETED, *gone), link=None, traced=True)
                root.install(self.first)
                self.assert_absent(root, *STAYS_DELETED, WANTS)
                self.delete(root, trace)  # the handover
                result = root.dpkg(*UNATTENDED, "--install", str(new))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assert_absent(root, *STAYS_DELETED)
                # dpkg's own note that there is a newer one, for /etc/skel out of the way of new accounts (lib/).
                notes = {path for path in root.leftovers() if path.endswith(".dpkg-dist")}
                aside = {path: "var/lib/caramos/set-aside" for path in STAYS_DELETED if path.startswith("/etc/skel/")}
                expected = {f"{aside.get(path, '')}{path}.dpkg-dist".lstrip("/") for path in STAYS_DELETED}
                self.assertEqual(notes, expected)
                self.assertFalse(self.exists(root, LIST))

    def test_these_come_back(self) -> None:
        """The metapackage needs Lotus, and Lotus its source; the look of Fcitx's menu switches nothing on."""
        root = self.old_root(without=COMES_BACK)
        root.install(self.first)
        self.assert_present(root, *CONFFILES)
        self.assert_nothing_left(root)
        self.assertEqual(sorted((*STAYS_DELETED, *COMES_BACK)), sorted(CONFFILES))

    def test_new_system_has_all(self) -> None:
        root = self.new_root()
        root.install(self.first)
        self.assert_present(root, *SHA256)
        self.assert_nothing_left(root)

    def test_purged_and_installed_again_has_all(self) -> None:
        """Also on a machine that was 1.x: its old files are gone since the handover."""
        root = self.old_root()
        root.install(self.first)
        self.delete(root, *OLD_TRACES)
        root.purge(PACKAGE)
        root.install(self.first)
        self.assert_present(root, *SHA256)
        self.assertEqual(self.link_of(root), UNIT_FILE)

    def test_login_entry_without_its_program_stays_away(self) -> None:
        """Somebody deleted the login program of 1.x or took its x away, because it stops ibus at every login. No session
        starts an entry with such a program (GLib does not even load it), and the package's entry has a program again."""
        for closed in (False, True):
            for others in ((), (OLD_BOOT_PROGRAM, OLD_UNIT_FILE)):
                with self.subTest(closed=closed, others=others):
                    root = self.old_root(without=(*others, *(() if closed else (OLD_LOGIN_PROGRAM,))), link=None)
                    if closed:
                        (root.base / OLD_LOGIN_PROGRAM.lstrip("/")).chmod(0o644)
                    deb = failpoints(self.first, self.folder)
                    self.assertNotEqual(root.dpkg("--install", str(deb), fail_at="unpack").returncode, 0)
                    self.assertEqual(root.read(AUTOSTART_LOTUS).encode(), old_text(AUTOSTART_LOTUS))
                    self.assertFalse(self.exists(root, LIST))
                    result = root.install(self.first)
                    self.assertIn(f"input method: {AUTOSTART_LOTUS} stays away", result.stdout)
                    self.assert_absent(root, AUTOSTART_LOTUS)
                    self.assert_present(root, *(path for path in CONFFILES if path != AUTOSTART_LOTUS))
                    self.assert_nothing_left(root)
                    root.install(self.second)
                    self.assert_absent(root, AUTOSTART_LOTUS)

    def test_switched_off_in_the_file_stays(self) -> None:
        off = old_text(AUTOSTART_FCITX).replace(b"Autostart-enabled=true", b"Autostart-enabled=false")
        root = self.old_root()
        root.write(AUTOSTART_FCITX, off)
        result = root.dpkg("--install", *root.UNATTENDED, str(self.first))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(root.read(AUTOSTART_FCITX).encode(), off)

    def test_entry_linked_to_nothing_stays(self) -> None:
        root = self.old_root(without=(AUTOSTART_FCITX,))
        entry = root.base / AUTOSTART_FCITX.lstrip("/")
        entry.symlink_to("/dev/null")
        for deb in (self.first, self.second):
            result = root.dpkg("--install", *root.UNATTENDED, str(deb))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(os.readlink(entry), "/dev/null")

    def test_typing_that_an_english_install_starts_off_stays_off(self) -> None:
        """From 1.6.0 on the installer switches Vietnamese typing off for new accounts too, when the system is in English
        and not in Vietnam (/usr/lib/caramos/typing-off.sh). It changes a file that is this package's now: never back."""
        new = input_method_deb(self.folder, "6", {SKEL_CONFIG: shipped(SKEL_CONFIG) + b"# new\n"})
        table = (PACKAGE_DIR / "data/known-checksums.tsv").read_text(encoding="utf-8")
        for old in (True, False):
            with self.subTest(old=old):
                root = self.old_root() if old else self.new_root()
                if not old:
                    root.install(self.first)
                script = '. "$1"; typing_off "$2"'
                library = OVERLAY / "usr/lib/caramos/typing-off.sh"
                subprocess.run(["sh", "-c", script, "sh", str(library), str(root.base)], check=True)
                off = shipped(SKEL_CONFIG).decode().replace("ActiveByDefault=True", "ActiveByDefault=False")
                self.assertEqual(root.read(SKEL_CONFIG), off)
                self.assertNotIn(sha256(off.encode()), table, "the first install would take it for an old default")
                for deb in (self.first, new):
                    result = root.dpkg("--install", *root.UNATTENDED, str(deb))
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual(root.read(SKEL_CONFIG), off)

    def test_a_file_put_there_meanwhile_is_a_persons(self) -> None:
        root = self.old_root(without=(PROFILE,))
        self.assertEqual(root.dpkg("--unpack", str(self.first)).returncode, 0)
        root.write(PROFILE, "export GTK_IM_MODULE=ibus\n")
        result = root.dpkg("--configure", *root.UNATTENDED, PACKAGE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(root.read(PROFILE), "export GTK_IM_MODULE=ibus\n")
        self.assertFalse(self.exists(root, LIST))

    def test_a_list_cut_short_by_a_power_cut_is_forgotten(self) -> None:
        """The half of a list that was never settled says nothing: the person has put the file back since."""
        root = self.old_root(without=(SKEL_XINPUTRC,))
        root.write(f"{LIST}.caramos-new", PROFILE.lstrip("/") + "\n")
        root.install(self.first)
        self.assert_present(root, PROFILE)
        self.assert_absent(root, SKEL_XINPUTRC)
        self.assert_nothing_left(root)

    def test_an_install_that_fails_forgets(self) -> None:
        root = self.old_root(without=(PROFILE,))
        deb = failpoints(self.first, self.folder)
        self.assertNotEqual(root.dpkg("--install", str(deb), fail_at="unpack").returncode, 0)
        self.assertFalse(self.exists(root, LIST))
        self.assert_absent(root, PROFILE)
        root.write(PROFILE, old_text(PROFILE))
        root.install(deb)
        self.assert_present(root, PROFILE)

    def test_an_upgrade_that_fails_leaves_no_list(self) -> None:
        """Once the package was configured, dpkg knows what a person deleted. A list of ours would outlive the upgrade
        that failed, and take the file away from a person who has put it back since."""
        root = self.old_root()
        root.install(self.first)
        self.delete(root, PROFILE)
        deb = failpoints(self.second, self.folder)
        self.assertNotEqual(root.dpkg("--install", str(deb), fail_at="unpack").returncode, 0)
        self.assertFalse(self.exists(root, LIST))
        root.write(PROFILE, shipped(PROFILE))
        root.install(self.second)
        self.assert_present(root, PROFILE)


class UnitTests(InputMethodCase):
    def test_unit_enabled_on_a_new_system(self) -> None:
        for systemctl in (False, True):
            with self.subTest(systemctl=systemctl):
                root = self.new_root(systemctl=systemctl)
                root.install(self.first)
                self.assertEqual(self.link_of(root), UNIT_FILE)
                root.install(self.second)
                self.assertEqual(self.link_of(root), UNIT_FILE)

    def test_1x_unit_link_moves(self) -> None:
        for target in LINKS_OF_1X:
            for systemctl in (False, True):
                with self.subTest(target=target, systemctl=systemctl):
                    root = self.old_root(link=target, traced=True, systemctl=systemctl)
                    root.install(self.first)
                    self.assertEqual(self.link_of(root), UNIT_FILE)
                    self.assertTrue(self.exists(root, OLD_UNIT_FILE), "deleting it is the handover's")
                    self.delete(root, *OLD_TRACES)
                    self.assertEqual(root.read(WANTS), shipped(UNIT_FILE).decode())
                    root.install(self.second)
                    self.assertEqual(self.link_of(root), UNIT_FILE)
                    self.assert_nothing_left(root)

    def test_a_link_to_the_new_place_stays(self) -> None:
        root = self.old_root(link=UNIT_FILE)
        root.install(self.first)
        self.assertEqual(self.link_of(root), UNIT_FILE)

    def test_unit_switched_off_by_a_person_stays_off(self) -> None:
        root = self.new_root(systemctl=True)
        root.install(self.first)
        self.delete(root, WANTS)
        root.install(self.second)
        self.assertIsNone(self.link_of(root))

    def test_unit_switched_on_again_stays_on(self) -> None:
        root = self.old_root(link=None)
        root.install(self.first)
        self.delete(root, *OLD_TRACES)
        self.link(root, UNIT_FILE)
        root.install(self.second)
        root.install(self.third)
        self.assertEqual(self.link_of(root), UNIT_FILE)

    def test_unit_switched_off_on_1x_stays_off(self) -> None:
        """`systemctl disable`: the unit file is there and its link is not. Or somebody deleted the unit file, with the
        link or without it."""
        for without, link in (((), None), ((OLD_UNIT_FILE,), None), *(((OLD_UNIT_FILE,), old) for old in LINKS_OF_1X)):
            for systemctl in (False, True):
                with self.subTest(without=without, link=link, systemctl=systemctl):
                    root = self.old_root(without=without, link=link, systemctl=systemctl)
                    root.install(self.first)
                    self.assertIsNone(self.link_of(root))
                    root.install(self.second)
                    self.assertIsNone(self.link_of(root))
                    self.delete(root, *(path for path in OLD_TRACES if path not in without))
                    root.install(self.third)
                    self.assertIsNone(self.link_of(root))

    def test_masked_unit_stays_masked(self) -> None:
        root = self.old_root(without=(OLD_UNIT_FILE,), link=None, systemctl=True)
        (root.base / OLD_UNIT_FILE.lstrip("/")).symlink_to("/dev/null")
        root.install(self.first)
        self.assertEqual(os.readlink(root.base / OLD_UNIT_FILE.lstrip("/")), "/dev/null")
        self.assertIsNone(self.link_of(root))

    def test_removed(self) -> None:
        for old in (False, True):
            with self.subTest(old=old):
                root = self.old_root(traced=True) if old else self.new_root(traced=True)
                before = root.leftovers()
                root.install(self.first)
                self.assertTrue(self.exists(root, f"{HELPER_STATE}/{UNIT}.dsh-also"))
                root.purge(PACKAGE)
                expected = before
                if old:
                    # The ISO's files are the package's now, and go with it; the old programs and unit stay.
                    gone = {path.lstrip("/") for path in (*CONFFILES, WANTS, os.path.dirname(WANTS))}
                    folders = {str(parent) for path in gone for parent in Path(path).parents}
                    expected = [path for path in before if path not in gone | folders]
                    left = [path for path in root.leftovers() if path not in folders]
                    self.assertEqual(left, expected)
                else:
                    self.assertEqual(root.leftovers(), expected)


class KillTests(InputMethodCase):
    def sweep(self, once: Callable[[int], FakeRoot | None]) -> list[tuple[int, FakeRoot]]:
        """once(n) for n = 1, 2, 3, ... four at a time, until one comes to its end unkilled (None)."""
        ended: list[tuple[int, FakeRoot]] = []
        with ThreadPoolExecutor(4) as pool:
            for start in range(1, 200, 4):
                numbers = range(start, start + 4)
                roots = list(pool.map(once, numbers))
                ended += [(number, root) for number, root in zip(numbers, roots) if root is not None]
                if None in roots:
                    return ended
        self.fail("no call came to its end")

    def test_killed_anywhere_ends_the_same(self) -> None:
        """A power cut before every command that changes a file; then the same install again. A person without the
        session's files and the login program, and with the unit on."""
        deb = failpoints(self.first, self.folder)

        def once(number: int) -> FakeRoot | None:
            root = self.old_root(without=(PROFILE, AUTOSTART_FCITX, SKEL_XINPUTRC, OLD_LOGIN_PROGRAM))
            result = root.dpkg("--install", str(deb), kill_at=number)
            if result.returncode != KILLED:
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return None
            root.install(deb)
            return root

        ended = self.sweep(once)
        for number, root in ended:
            with self.subTest(number=number):
                self.assert_absent(root, PROFILE, AUTOSTART_FCITX, SKEL_XINPUTRC, AUTOSTART_LOTUS)
                self.assert_present(root, SKEL_PROFILE, SOURCE, KEY)
                self.assertEqual(self.link_of(root), UNIT_FILE)
                self.assert_nothing_left(root)
        self.assertGreater(len(ended), 20)

    def test_killed_and_only_configured(self) -> None:
        """What the next start does: dpkg --configure -a, when the unpack was done."""
        deb = failpoints(self.first, self.folder)

        def once(number: int) -> FakeRoot | None:
            root = self.old_root(without=(PROFILE,), link=None)
            self.assertEqual(root.dpkg("--unpack", str(deb)).returncode, 0)
            if root.dpkg("--configure", PACKAGE, kill_at=number).returncode != KILLED:
                return None
            result = root.dpkg("--configure", "-a")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return root

        ended = self.sweep(once)
        for number, root in ended:
            with self.subTest(number=number):
                self.assert_absent(root, PROFILE, WANTS)
                self.assert_nothing_left(root)
        self.assertGreater(len(ended), 10)


class RealPackageTests(unittest.TestCase):
    """The built package, with every other area (`make test`)."""

    def test_built_package(self) -> None:
        deb = next(deb for deb in debs() if deb.name.startswith(f"{PACKAGE}_"))
        with tempfile.TemporaryDirectory(prefix="caramos-input-method-real-") as tmp:
            root = FakeRoot(Path(tmp), traced=True)
            self.addCleanup(root.close)
            root.extract(ota_deb())
            root.mint()
            root.install(deb)
            for path in SHA256:
                with self.subTest(path=path):
                    file = root.base / path.lstrip("/")
                    self.assertEqual(file.read_bytes(), shipped(path))
                    self.assertEqual(file.stat().st_mode & 0o7777, 0o755 if path in PROGRAMS else 0o644)
            self.assertEqual(InputMethodCase.link_of(root), UNIT_FILE)
            # What wants 0755 folders: useradd copies /etc/skel, and every program reads /etc/xdg.
            for path in (SKEL, f"{SKEL}/fcitx5/conf", f"{SKEL}/environment.d", "/etc/xdg/fcitx5/conf"):
                self.assertEqual((root.base / path.lstrip("/")).stat().st_mode & 0o7777, 0o755, path)


if __name__ == "__main__":
    unittest.main()
