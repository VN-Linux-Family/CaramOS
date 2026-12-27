"""The input method (plan-phase-2c Task 9): Fcitx 5 and Lotus from caramos-settings-common, one Lotus source on a machine
(TC-MS-21), and the unit that turns the Lotus server on for every account.

FilesTests compares the payload with the constants of caramos-ota's migrations and the files of the 1.x ISOs; two of the
files have more since then, for a computer that is being converted from Linux Mint (plan-phase-3 Task 7). What they do
is tested in test_user_steps_converting.py and test_user_steps_input_method.py. The others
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
import textwrap
import unittest
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from fakepkg import PACKAGE_DIR, composed_deb, failpoints, make_deb, series
from harness import KILLED, UNATTENDED, FakeRoot, debs, ota_deb, require_tools

PACKAGE = "caramos-settings-common"
PAYLOAD = PACKAGE_DIR / "payload" / PACKAGE
AREA = PACKAGE_DIR / "debian" / f"{PACKAGE}.d"
OTA_PACKAGES = PACKAGE_DIR.parent / "caramos-ota/usr/lib/python3/dist-packages"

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

# The brief's table; but for the two files that name a program and the three of CHANGED and AUTOSTART_FCITX, what both 1.5.4
# ISOs have.
SHA256 = {
    SOURCE: "4b95681019c827b0fa665e37db35e23fecd3caf52b043b2821eb316f1d4eac5d",
    KEY: "5920b30200a770e98260fd1b9dd7a7bcc9557f1fd8275fa630a4963ab5a0a9f2",
    PROFILE: "eb0afccc531b33c5eeab7e4ce70206165c685b73646285112e1f3fe72b42c4d5",
    SKEL_ENVIRONMENT: "4575fe69f8f7efe16c5dc3bdf6d4dc7edd4be14adc110c98f02bed2842a56a89",
    SKEL_CONFIG: "dfef1ddbb74ff9f72be19bd99efc2eff22e130041b8d531d473bc2ba3af4f622",
    SKEL_LOTUS: "fc0153998e087a1ab93b7e5dc73c1b2035c1c909da6cec83d78fcea80b8eb00e",
    SKEL_PROFILE: "e1f8848e8310e4b90a771c5acfae76c0b2116e7adf16c5560e37d35d9ad57b09",
    SKEL_XINPUTRC: "443c2ade2af1e88d83cde21cc7d95eb836d373166b934ec1d73ade26ac554ad1",
    AUTOSTART_FCITX: "18822b0e1cdd336b15885266d0ae12fbfd5afe29dc61aad617c29f59010a85be",
    AUTOSTART_LOTUS: "29090da4e05d95b7",
    CLASSICUI: "0b8e5cb4528cec5b30f046fc5232edf907a5e3e46808f45427b30e208102d2fb",
    LOGIN_PROGRAM: "a4b77e8aaafe48519d85c245f7016fc69d3a3adec09282f9c42876da7742f731",
    BOOT_PROGRAM: "73394b4a320c4985",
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
# The files that are more than 1.x's, and what 1.x has: (migration, its constant).
CHANGED = {
    PROFILE: ("v1_0_9.configure_fcitx5", "PROFILE_CONFIG"),
    LOGIN_PROGRAM: ("20261105120000_keep_lotus_settings.migration", "LOGIN_HELPER_SCRIPT"),
    BOOT_PROGRAM: ("20261130120100_lotus_server_without_reload.migration", "LOTUS_SYSTEM_HELPER_SCRIPT"),
}
OLD_PROFILE_SHA256 = "4533f8bf6b8bf0d3d26af50140a7f9e30326ed48ba28fa04f73928d5bfbc8bc0"
OLD_FCITX_SHA256 = "ed4e0cdf14610690000fc862f858976924b8ffbfc675c7ce9f3943b4d5c522e8"
# ~/.xinputrc of a new account up to 2.0.0~test4, without im-config's signature line (lab-20, fault 4).
OLD_XINPUTRC_SHA256 = "29b905231d020c86f1ec58403f5325e2d968b5727fa6a8f9a79222313859c040"
WANTS = f"/etc/systemd/system/multi-user.target.wants/{UNIT}"
RELATIVE_LINK = f"../{UNIT}"  # what migration v1_0_12 made, on both ISOs
LINKS_OF_1X = (RELATIVE_LINK, OLD_UNIT_FILE)  # and what `systemctl enable` of a person makes
HELPER_STATE = "/var/lib/systemd/deb-systemd-helper-enabled"
LEFTOVERS = PACKAGE_DIR / "data/leftovers/35-input-method.txt"
CHECKSUMS = PACKAGE_DIR / "data/known-checksums.tsv"
# Every content of the two old programs, oldest first, as (migration, its constant); then what no file of today has any
# more, read from the history of the repository (git log -S caramos-fcitx5-lotus).
WRITTEN = {
    OLD_LOGIN_PROGRAM: (
        ("v1_0_9.configure_fcitx5", "LOGIN_HELPER_SCRIPT"),
        ("v1_0_12.fix_fcitx5_lotus_auth_prompt", "LOGIN_HELPER_SCRIPT"),
        ("20261010120100_lighten_desktop_session.migration", "LOTUS_LOGIN_HELPER_SCRIPT"),
        ("20261022120000_start_fcitx_at_login.migration", "LOGIN_HELPER_SCRIPT"),
        ("20261105120000_keep_lotus_settings.migration", "LOGIN_HELPER_SCRIPT"),
    ),
    OLD_BOOT_PROGRAM: (
        ("v1_0_12.fix_fcitx5_lotus_auth_prompt", "SYSTEM_ENABLE_HELPER_SCRIPT"),
        ("20261006090100_fix_lotus_boot_deadlock.migration", "SYSTEM_ENABLE_HELPER_SCRIPT"),
        ("20261010120100_lighten_desktop_session.migration", "LOTUS_SYSTEM_HELPER_SCRIPT"),
        ("20261130120100_lotus_server_without_reload.migration", "LOTUS_SYSTEM_HELPER_SCRIPT"),
    ),
}
WRITTEN_ONCE = {
    # Hook 0150 up to 1.3.3 (6a8909f2).
    OLD_LOGIN_PROGRAM: {"82f6c35c8a3dad2d594a5dcfebc131fab06bad6b6616d5226c5436493453424e"},
    # v1_0_12 before its repairs of 8/7 (c980c8fb) and 3/12/2026 (f3388230).
    OLD_BOOT_PROGRAM: {
        "1293bf8535491ce3d88b0031868e847ac92c86f7299f66c5d88cbaf017ffca1d",
        "fb7bad4fbc8306f2bbf769a215c6da4ffe3378813fa55c52f2a74cb42d847a77",
    },
}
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


def written_by_1x(path: str) -> str:
    module, constant = CHANGED[path]
    return getattr(migration(module), constant)


def old_text(path: str) -> bytes:
    """What a 1.x machine has at an old path: the file of today with the programs where they were, or what 1.x wrote."""
    today = {OLD_LOGIN_PROGRAM: LOGIN_PROGRAM, OLD_BOOT_PROGRAM: BOOT_PROGRAM, OLD_UNIT_FILE: UNIT_FILE}
    if today.get(path, path) in CHANGED:
        return written_by_1x(today.get(path, path)).encode("utf-8")
    if path == SKEL_XINPUTRC:  # without im-config's signature line up to 2.0.0~test4 (lab-20, fault 4)
        return b"run_im fcitx5\n"
    text = shipped(today.get(path, path)).decode("utf-8", "surrogateescape")
    text = text.replace(LOGIN_PROGRAM, OLD_LOGIN_PROGRAM) if path == AUTOSTART_LOTUS else text
    if path == AUTOSTART_FCITX:  # today it starts the program of the other entry, when that is there
        text = re.sub(r'(?m)^#.*\n', "", re.sub(r'(?m)^Exec=.*; exec (fcitx5 .*)"$', r"Exec=\1", text))
    text = text.replace(BOOT_PROGRAM, OLD_BOOT_PROGRAM) if path == OLD_UNIT_FILE else text
    return text.encode("utf-8", "surrogateescape")


def known_checksums() -> dict[str, set[str]]:
    """Path -> what the table says CaramOS wrote there."""
    known: dict[str, set[str]] = {}
    for line in CHECKSUMS.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            path, checksum = line.split("\t")[:2]
            known.setdefault(path, set()).add(checksum)
    return known


def area(kind: str) -> dict[str, str]:
    path = AREA / f"35-input-method.{kind}"
    return {path.name: path.read_text(encoding="utf-8")} if path.exists() else {}


def input_method_deb(
    folder: Path, version: str = "1", changed: dict[str, bytes] | None = None, *, without: tuple[str, ...] = ()
) -> Path:
    """caramos-settings-common with nothing but this area, its scripts made by the real tool."""
    files = {path: (shipped(path), 0o755 if path in PROGRAMS else 0o644) for path in SHA256 if path not in without}
    files |= {path: (content, 0o644) for path, content in (changed or {}).items()}
    areas = {name: text for kind in ("preinst", "postinst", "prerm", "postrm") for name, text in area(kind).items()}
    checksums = {path: [SHA256[path]] for path in CONFFILES if path != AUTOSTART_LOTUS}
    checksums |= {AUTOSTART_LOTUS: [OLD_AUTOSTART_SHA256], PROFILE: [OLD_PROFILE_SHA256],
                  AUTOSTART_FCITX: [OLD_FCITX_SHA256], SKEL_XINPUTRC: [OLD_XINPUTRC_SHA256]}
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
        cls.lotus = make_deb(cls.folder, "fcitx5-lotus", {"/etc/lotus-example": "Lotus\n"})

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

    def handover(self, root: FakeRoot) -> None:
        """What phase 4b does with the old files: those of data/leftovers/35-input-method.txt go when their content is
        one that CaramOS wrote, a program only when no file under /etc/xdg or /etc/systemd/system names it."""
        known = known_checksums()
        listed = re.findall(r"^(/\S+)  # ", LEFTOVERS.read_text(encoding="utf-8"), re.MULTILINE)
        self.assertEqual(sorted(listed), sorted(OLD_TRACES))
        for path in listed:
            file = root.base / path.lstrip("/")
            if file.is_symlink() or not file.is_file() or sha256(file.read_bytes()) not in known[path]:
                continue
            others = [*(root.base / "etc/xdg").rglob("*"), *(root.base / "etc/systemd/system").rglob("*")]
            texts = [other.read_bytes() for other in others if other.is_file() and not other.is_symlink()]
            if "/usr/local/" not in path or not any(path.encode() in text for text in texts):
                file.unlink()

    def configure_after_a_cut(self, root: FakeRoot, deb: Path, *paths: str) -> str:
        """A power cut after dpkg gave the files at `paths` their names and before it noted that; then the next start."""
        root.cut_before_the_record(deb, *paths)
        result = root.dpkg(*UNATTENDED, "--configure", "-a")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(root.status(PACKAGE), "ii")
        self.assertEqual(sorted(root.without_record()), sorted(paths), "dpkg notes the checksum after all")
        return result.stdout

    def install_unattended(self, root: FakeRoot, deb: Path) -> str:
        """As the updates do: dpkg keeps a person's file without a question."""
        result = root.dpkg("--install", *root.UNATTENDED, str(deb))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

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
        """Every file that a migration writes on 1.x is what it writes, with only the paths of the programs replaced. The
        three of CHANGED have tests of their own; the others came with the 1.x ISO:
        test_the_old_files_of_these_tests_are_the_isos."""
        defaults = migration("v1_0_9.configure_fcitx5")
        keep = migration("20261105120000_keep_lotus_settings.migration")
        boot = migration("20261006090100_fix_lotus_boot_deadlock.migration")
        expected = {
            SKEL_ENVIRONMENT: defaults.ENVIRONMENT_CONFIG,
            SKEL_CONFIG: defaults.FCITX5_CONFIG,
            SKEL_LOTUS: defaults.LOTUS_CONFIG,
            SKEL_PROFILE: keep.reordered_profile(defaults.FCITX5_PROFILE_CONFIG),
            CLASSICUI: migration("20261010120100_lighten_desktop_session.migration").FCITX_CLASSICUI_CONFIG,
            UNIT_FILE: boot.SYSTEM_ENABLE_SERVICE_CONFIG.replace(OLD_BOOT_PROGRAM, BOOT_PROGRAM),
        }
        from_the_iso = set(SHA256) - set(expected) - set(CHANGED)
        self.assertEqual(from_the_iso, {SOURCE, KEY, SKEL_XINPUTRC, AUTOSTART_FCITX, AUTOSTART_LOTUS})
        self.assertLessEqual(from_the_iso, set(CONFFILES))  # which that test compares
        for path, text in expected.items():
            with self.subTest(path=path):
                self.assertEqual(shipped(path).decode("utf-8"), text)

    def test_login_program_is_that_of_1x(self) -> None:
        """But for seven parts: it does nothing while the computer is being converted, it signs ~/.xinputrc of an old
        account and steps aside for an input method chosen in Input Method (ChosenInInputMethodTests), it only starts Fcitx for an
        account that keeps its own input method, a folder that cannot be made does not end it, it copies a default
        under another name first and takes an empty one for missing, and it looks once more 20 seconds later (LoginProgramTests, test_second_look_*). That it does the same where nothing fails is tested in
        test_user_steps_input_method.py (LoginProgramTests)."""
        today = shipped(LOGIN_PROGRAM).decode()
        defaults = r"^# The CaramOS defaults, .*?^\}\n"
        for part, instead in ((r"^# While the computer is .*?^fi\n\n", ""), (defaults, ""),
                              (r"^# ~/\.xinputrc as CaramOS gave it .*?^fi\n\n", ""),
                              (r"^# The person chose another input method .*?^esac\n\n", ""),
                              (r"^# An account that keeps its own .*?^fi\n\n", ""),
                              (r"^# IBus is stopped, .*?\n(mkdir -p [^\n]*) \|\| true$", r"\1"),
                              (r"^# The second look \(--look-again.*?^fi\n\n", ""),
                              (r"^# The second look, apart from .*", "")):
            today, count = re.subn(part, instead, today, flags=re.MULTILINE | re.DOTALL)
            self.assertEqual(count, 1, part)
        before = re.sub(defaults, "", written_by_1x(LOGIN_PROGRAM), flags=re.MULTILINE | re.DOTALL)
        self.assertEqual(today, before)

    def test_boot_program_is_that_of_1x(self) -> None:
        """But for the record of the accounts it enabled, and the links of deleted accounts that it takes away (M7 of the
        first Xfce trial of 1.7.0). What the new part does is tested in test_lotus_deleted_accounts.py."""
        today = shipped(BOOT_PROGRAM).decode()
        for part, instead in (
            (r'^# The accounts whose server .*?^NSSWITCH="/etc/nsswitch\.conf"\n', ""),
            (r"^enabled=\nlisted=\n", ""),
            (r'^    listed="\$listed\$user\n"\n', ""),
            (r'^    if systemctl is-enabled --quiet "\$unit" 2>/dev/null; then\n.*?^    fi\n',
             '    systemctl is-enabled --quiet "$unit" 2>/dev/null && continue\n'),
            (r'^    if ! systemctl enable (.*?)\n(.*?\n)    else\n.*?^    fi\n', r"    if ! systemctl enable \1\n\2    fi\n"),
            (r'^done < "\$PASSWD"\n.*', "done < /etc/passwd\n"),
        ):
            today, count = re.subn(part, instead, today, flags=re.MULTILINE | re.DOTALL)
            self.assertEqual(count, 1, part)
        self.assertEqual(today, written_by_1x(BOOT_PROGRAM))

    def test_profile_sets_what_1x_set(self) -> None:
        """The seven lines of 1.x with their comments, now under a condition."""
        part = re.search(r"; then\n(  export .*?)  # Not exported", shipped(PROFILE).decode(), re.S)[1]
        self.assertEqual("#!/bin/sh\n" + textwrap.dedent(part), written_by_1x(PROFILE))

    def test_the_old_files_of_these_tests_are_the_isos(self) -> None:
        known = known_checksums()
        for path in (*CONFFILES, *OLD_TRACES):
            with self.subTest(path=path):
                self.assertIn(sha256(old_text(path)), known[path])
        self.assertEqual(sha256(old_text(OLD_UNIT_FILE)), OLD_UNIT_SHA256)
        self.assertEqual(sha256(old_text(AUTOSTART_LOTUS)), OLD_AUTOSTART_SHA256)

    def test_the_preinst_knows_every_old_program(self) -> None:
        """Its lists are what migrations, hook 0150 and the ISOs have ever written: with one missing, an old program of
        CaramOS would count as a person's. A new row of data/known-checksums.tsv (an older ISO) shows up here."""
        script = area("preinst").popitem()[1]
        table = known_checksums()
        for path, name in ((OLD_LOGIN_PROGRAM, "login_known"), (OLD_BOOT_PROGRAM, "boot_known")):
            with self.subTest(path=path):
                written = {sha256(getattr(migration(module), constant).encode()) for module, constant in WRITTEN[path]}
                listed = re.search(rf'^ *{name}="([^"]*)"', script, re.MULTILINE)[1].split()
                self.assertEqual(sorted(listed), sorted(written | WRITTEN_ONCE[path] | table[path]))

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
        self.assertEqual(commands, ["sh", LOGIN_PROGRAM, BOOT_PROGRAM])
        self.assertIn(f"exec {LOGIN_PROGRAM};", shipped(AUTOSTART_FCITX).decode("utf-8"))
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

    def test_own_lotus_source_and_a_cut_before_dpkgs_record(self) -> None:
        """With ours back next to it no `apt update` works any more, caramos-ota's included."""
        require_tools("apt-get")
        for old in (False, True):
            with self.subTest(old=old):
                root = self.old_root(without=(SOURCE,)) if old else self.new_root()
                root.write("/etc/apt/sources.list.d/lotus.list", f"deb [signed-by=/etc/apt/keyrings/lotus.gpg] {LOTUS}\n")
                output = self.configure_after_a_cut(root, self.first, SOURCE)
                self.assertIn(f"input method: {SOURCE} stays away, there is another source of Lotus\n", output)
                for deb in (None, self.second, self.third):
                    if deb:
                        root.install(deb)
                        self.assert_nothing_left(root)
                    self.assert_absent(root, SOURCE)
                    self.assert_present(root, *(path for path in CONFFILES if path != SOURCE))
                    result = self.read_sources(root)
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_source_that_apt_does_not_read_is_no_source(self) -> None:
        root = self.new_root()
        root.write("/etc/apt/sources.list.d/lotus.list", f"# deb {LOTUS}\n")
        root.write("/etc/apt/sources.list.d/lotus.list.save", f"deb {LOTUS}\n")
        root.install(self.first)
        self.assert_present(root, SOURCE)

    def test_a_source_switched_off_is_no_source(self) -> None:
        """`Enabled: no`, as Software Sources and a person write it. One stanza of a file says nothing about the next."""
        require_tools("apt-get")

        def stanza(uri: str, *more: str) -> str:
            lines = ("Types: deb", f"URIs: {uri}", "Suites: noble", "Components: main", *more)
            return "".join(f"{line}\n" for line in lines)

        lotus = LOTUS.split()[0]
        signed = "Signed-By: /etc/apt/keyrings/lotus.gpg"
        off = stanza(lotus, "Enabled: no", signed)
        other = stanza("https://example.org/apt")
        for text, ours in (
            (off, True),
            (stanza(lotus, signed, "enabled:  No"), True),
            (f"{off}\n{other}", True),
            (f"{other}\n# mine\n{off}", True),
            (stanza(lotus, "Enabled: yes", signed), False),
            (f"{off}\n{stanza(lotus, signed)}", False),
            (f"{stanza(lotus, signed)}\n{off}", False),
            (f"{stanza('https://example.org/apt', 'Enabled: no')}\n{stanza(lotus, signed)}", False),
        ):
            for old in (False, True):
                with self.subTest(text=text, old=old):
                    root = self.old_root(without=(SOURCE,)) if old else self.new_root()
                    root.install(self.lotus)
                    root.write("/etc/apt/sources.list.d/lotus.sources", text)
                    root.install(self.first)
                    self.assertEqual(self.exists(root, SOURCE), ours)
                    result = self.read_sources(root)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(lotus, result.stdout)
                    self.assert_nothing_left(root)

    def test_deleted_source_comes_back_only_for_lotus(self) -> None:
        """Lotus gets its updates from there. Somebody who removed Lotus with its source gets neither back."""
        for state in (None, "installed", "removed"):
            with self.subTest(state=state):
                root = self.old_root(without=(SOURCE,))
                if state:
                    root.install(self.lotus)
                if state == "removed":
                    self.assertEqual(root.dpkg("--remove", "fcitx5-lotus").returncode, 0)
                    self.assertTrue(self.exists(root, "/etc/lotus-example"), "no state config-files to try")
                result = root.install(self.first)
                verb = "is back" if state == "installed" else "stays away"
                self.assertIn(f"input method: {SOURCE} {verb}", result.stdout)
                for deb in (None, self.second):
                    if deb:
                        self.assertNotIn(SOURCE, root.install(deb).stdout)
                    self.assertEqual(self.exists(root, SOURCE), state == "installed")
                self.assert_present(root, *(path for path in CONFFILES if path != SOURCE))
                self.assert_nothing_left(root)
        for root in (self.old_root(), self.new_root()):
            self.assertNotIn(SOURCE, root.install(self.first).stdout.replace(f"adopt: took over {SOURCE}", ""))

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

    def test_deleted_stays_deleted_after_a_cut_before_dpkgs_record(self) -> None:
        """dpkg knows a configuration file from its record. Without one the file is new for it once more at the next
        version, so the list tells that version what the person deleted, and nothing else that it held."""
        for path in STAYS_DELETED:
            with self.subTest(path=path):
                root = self.old_root(without=(path,), link=None)
                output = self.configure_after_a_cut(root, self.first, path)
                self.assertIn(f"input method: {path} stays away, it was deleted on this computer\n", output)
                self.assertEqual(root.read(LIST), f"away {path[1:]} it was deleted on this computer\n")
                for deb in (None, self.second, self.third):
                    if deb:
                        root.install(deb)
                        self.assertEqual(root.without_record(), [])
                        self.assert_nothing_left(root)
                    self.assert_absent(root, path, WANTS)
                    self.assert_present(root, *(other for other in CONFFILES if other != path))

    def test_all_deleted_and_the_next_version_has_other_files(self) -> None:
        """Each of them lost its record, in one cut after the other. The next version is the first after the handover."""
        changed = {path: shipped(path) + b"# new\n" for path in STAYS_DELETED}
        root = self.old_root(without=STAYS_DELETED)
        self.configure_after_a_cut(root, self.first, *STAYS_DELETED)
        self.assertEqual(root.read(LIST).count("\n"), len(STAYS_DELETED))
        self.delete(root, *OLD_TRACES)
        # Once more the same start: the list stays as it is.
        before = root.read(LIST)
        self.assertEqual(root.dpkg("--configure", "-a").returncode, 0)
        self.assertEqual(root.read(LIST), before)
        for version in ("8", "9"):
            root.install(input_method_deb(self.folder, version, changed))
            self.assert_absent(root, *STAYS_DELETED)
            self.assertEqual(self.link_of(root), UNIT_FILE)
            self.assert_nothing_left(root)

    def test_a_persons_file_after_a_cut_before_dpkgs_record(self) -> None:
        """It has another content than the package's, and dpkg asks about it at the next version as about any other."""
        mine = "export GTK_IM_MODULE=ibus\n"
        for made in ("before the next start", "after it"):
            with self.subTest(made=made):
                root = self.old_root(without=(PROFILE,))
                root.cut_before_the_record(self.first, PROFILE)
                if made == "after it":
                    self.assertEqual(root.dpkg("--configure", "-a").returncode, 0)
                root.write(PROFILE, mine)
                for call in (("--configure", "-a"), ("--install", str(self.second)), ("--install", str(self.third))):
                    result = root.dpkg(*UNATTENDED, *call)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual(root.read(PROFILE), mine)
                    self.assertEqual(self.exists(root, LIST), call[0] == "--configure")

    def test_a_list_that_stayed_outlives_a_removal(self) -> None:
        """As dpkg's records do, and as they do an install that fails after it."""
        root = self.old_root(without=(PROFILE, SOURCE))
        self.configure_after_a_cut(root, self.first, PROFILE, SOURCE)
        self.assertEqual(root.dpkg("--remove", PACKAGE).returncode, 0)
        deb = failpoints(self.second, self.folder)
        self.assertNotEqual(root.dpkg("--install", str(deb), fail_at="unpack").returncode, 0)
        self.assertTrue(self.exists(root, LIST))
        for deb in (self.second, self.third):
            root.install(deb)
            self.assert_absent(root, PROFILE, SOURCE)
            self.assert_present(root, *(path for path in CONFFILES if path not in (PROFILE, SOURCE)))
            self.assert_nothing_left(root)

    def test_a_list_that_stayed_goes_with_a_purge(self) -> None:
        root = self.old_root(without=(PROFILE,), traced=True)
        self.configure_after_a_cut(root, self.first, PROFILE)
        self.assertTrue(self.exists(root, LIST))
        root.purge(PACKAGE)
        self.assertFalse(self.exists(root, os.path.dirname(LIST)))
        root.install(self.first)
        self.assert_present(root, *SHA256)

    def test_a_list_that_stayed_and_a_version_without_the_file(self) -> None:
        """The file is no longer the package's: what lies there then is a person's, whatever its content."""
        root = self.old_root(without=(PROFILE,))
        self.configure_after_a_cut(root, self.first, PROFILE)
        root.install(input_method_deb(self.folder, "8.1", without=(PROFILE,)))
        self.assert_absent(root, PROFILE)
        root.write(PROFILE, shipped(PROFILE))
        root.install(input_method_deb(self.folder, "8.2", without=(PROFILE,)))
        self.assert_present(root, *CONFFILES)
        root.purge(PACKAGE)
        self.assert_present(root, PROFILE)
        self.assertFalse(self.exists(root, os.path.dirname(LIST)))

    def test_these_come_back(self) -> None:
        """The metapackage needs Lotus, and Lotus its source; the look of Fcitx's menu switches nothing on."""
        root = self.old_root(without=COMES_BACK)
        root.install(self.lotus)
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

    def test_purged_with_an_old_file_left_has_all(self) -> None:
        """A purge takes everything of ours, but not the old files outside of packages: they say that this was 1.x, and
        no longer that a person deleted the rest. An edited old program stays for good, even after the handover."""
        for left in (*((trace,) for trace in OLD_TRACES), OLD_TRACES):
            for systemctl in (False, True):
                with self.subTest(left=left, systemctl=systemctl):
                    root = self.old_root(systemctl=systemctl)
                    root.install(self.first)
                    self.delete(root, *(trace for trace in OLD_TRACES if trace not in left))
                    root.purge(PACKAGE)
                    self.assert_absent(root, *CONFFILES, WANTS)
                    result = root.install(self.first)
                    self.assertNotIn("stays away", result.stdout)
                    self.assert_present(root, *SHA256)
                    self.assertEqual(self.link_of(root), UNIT_FILE)
                    self.assert_nothing_left(root)
                    self.handover(root)
                    self.assertEqual(root.read(WANTS), shipped(UNIT_FILE).decode())
                    root.install(self.second)
                    self.assert_present(root, *SHA256)
                    self.assertEqual(self.link_of(root), UNIT_FILE)

    def test_a_cut_while_dpkg_puts_the_files_there(self) -> None:
        """dpkg gives its files under /etc their names one by one, then writes down that it did. Cut in between, the same
        install starts again: the first of them must not make a purged system one of 1.x."""
        root = self.old_root()
        root.install(self.first)
        root.purge(PACKAGE)
        self.assertEqual(root.dpkg("--unpack", str(self.first)).returncode, 0)
        root.write(KEY, shipped(KEY))
        self.assertNotIn("stays away", root.install(self.first).stdout)
        self.assert_present(root, *SHA256)
        self.assertEqual(self.link_of(root), UNIT_FILE)
        self.assert_nothing_left(root)

    def test_an_edited_program_left_after_the_handover_and_a_purge(self) -> None:
        root = self.old_root()
        for path in (OLD_LOGIN_PROGRAM, OLD_BOOT_PROGRAM):
            root.write(path, old_text(path) + b"# mine\n", 0o755)
        self.install_unattended(root, self.first)
        self.handover(root)
        self.assertEqual([path for path in OLD_TRACES if self.exists(root, path)], [OLD_LOGIN_PROGRAM, OLD_BOOT_PROGRAM])
        root.purge(PACKAGE)
        root.install(self.first)
        self.assert_present(root, *SHA256)
        self.assertEqual(self.link_of(root), UNIT_FILE)

    def test_own_unit_file_on_a_system_that_never_was_1x(self) -> None:
        """`systemctl mask` and `systemctl edit --full` make a file where 1.x had its unit. Purged and installed again,
        such a system has everything, and the unit is on or masked as before."""
        for edited in (False, True):
            for systemctl in (False, True):
                for purged in (True, False):
                    with self.subTest(edited=edited, systemctl=systemctl, purged=purged):
                        root = self.new_root(systemctl=systemctl)
                        root.install(self.first)
                        if edited:
                            root.write(OLD_UNIT_FILE, shipped(UNIT_FILE) + b"# mine\n")
                        else:
                            (root.base / OLD_UNIT_FILE.lstrip("/")).symlink_to("/dev/null")
                        if purged:
                            root.purge(PACKAGE)
                        else:
                            self.assertEqual(root.dpkg("--remove", PACKAGE).returncode, 0)
                        for deb in (self.first, self.second):
                            result = root.install(deb)
                            self.assertNotIn("stays away", result.stdout)
                            self.assert_present(root, *SHA256)
                            self.assert_nothing_left(root)
                            if edited or not purged:
                                self.assertEqual(self.link_of(root), UNIT_FILE)
                            if not edited:
                                self.assertEqual(os.readlink(root.base / OLD_UNIT_FILE.lstrip("/")), "/dev/null")

    def test_masked_before_the_first_install_is_no_trace_of_1x(self) -> None:
        for systemctl in (False, True):
            with self.subTest(systemctl=systemctl):
                root = self.new_root(systemctl=systemctl)
                root.write(CLASSICUI, "Theme=mine\n")
                (root.base / OLD_UNIT_FILE.lstrip("/")).symlink_to("/dev/null")
                self.install_unattended(root, self.first)
                self.assert_present(root, *(path for path in SHA256 if path != CLASSICUI))

    def test_removed_and_installed_again_is_as_before(self) -> None:
        """dpkg knows what a person deleted, and deb-systemd-helper that the unit is off."""
        root = self.old_root(link=None)
        root.install(self.first)
        self.delete(root, PROFILE, SOURCE)
        self.assertEqual(root.dpkg("--remove", PACKAGE).returncode, 0)
        result = root.install(self.first)
        self.assertNotIn("input method:", result.stdout)
        self.assert_absent(root, PROFILE, SOURCE, WANTS)
        self.assert_nothing_left(root)

    def test_edited_login_program_keeps_its_place(self) -> None:
        """Whoever took ibus out of the login program of 1.x, or put `exit 0` into it, keeps what it does: the entry goes
        on naming it, at every later version and after the handover."""
        text = old_text(OLD_LOGIN_PROGRAM).decode()
        ibus = next(line for line in text.splitlines() if line.startswith("killall ibus-daemon"))
        new = input_method_deb(self.folder, "7", {AUTOSTART_LOTUS: shipped(AUTOSTART_LOTUS) + b"# new\n"})
        for case, edited in (
            ("exit", text.replace("set -eu\n", "exit 0\n", 1)),
            ("without ibus", text.replace(ibus + "\n", "")),
            ("link", None),
        ):
            with self.subTest(case=case):
                root = self.old_root()
                if edited is None:
                    root.write("/opt/mine", "#!/bin/sh\n", 0o755)
                    self.delete(root, OLD_LOGIN_PROGRAM)
                    (root.base / OLD_LOGIN_PROGRAM.lstrip("/")).symlink_to("/opt/mine")
                else:
                    self.assertNotEqual(edited, text)
                    root.write(OLD_LOGIN_PROGRAM, edited, 0o755)
                output = self.install_unattended(root, self.first)
                self.assertIn(f"input method: kept /etc/xdg/autostart/{Path(AUTOSTART_LOTUS).name}", output)
                for deb in (None, self.second, new, "handover", self.third):
                    if deb == "handover":
                        self.handover(root)
                        self.assert_absent(root, OLD_BOOT_PROGRAM, OLD_UNIT_FILE)
                    elif deb:
                        self.install_unattended(root, deb)
                    self.assertEqual(root.read(AUTOSTART_LOTUS).encode(), old_text(AUTOSTART_LOTUS))
                    self.assertTrue(self.exists(root, OLD_LOGIN_PROGRAM))
                    self.assertFalse(self.exists(root, f"{AUTOSTART_LOTUS}.caramos-adopt"))
                    self.assertFalse(self.exists(root, LIST))
                self.assert_present(root, *(path for path in CONFFILES if path != AUTOSTART_LOTUS))
                self.assertEqual(self.link_of(root), UNIT_FILE)

    def test_edited_login_program_and_the_install_begun_twice(self) -> None:
        root = self.old_root(without=(PROFILE,))
        root.write(OLD_LOGIN_PROGRAM, "#!/bin/sh\n", 0o755)
        for action in ("--unpack", "--unpack", "--install"):
            result = root.dpkg(action, *root.UNATTENDED, str(self.first))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(root.read(AUTOSTART_LOTUS).encode(), old_text(AUTOSTART_LOTUS))
        self.assert_absent(root, PROFILE, LIST)

    def test_old_login_programs_of_caramos_give_way(self) -> None:
        for module, constant in WRITTEN[OLD_LOGIN_PROGRAM]:
            with self.subTest(module=module):
                root = self.old_root()
                root.write(OLD_LOGIN_PROGRAM, getattr(migration(module), constant), 0o755)
                result = root.install(self.first)
                self.assertNotIn("input method:", result.stdout)
                self.assert_present(root, *CONFFILES)

    def test_edited_boot_program_is_named_in_the_log(self) -> None:
        """It only starts the Lotus server of each account: the package's takes its place, and the log says so."""
        root = self.old_root()
        root.write(OLD_BOOT_PROGRAM, old_text(OLD_BOOT_PROGRAM) + b"# mine\n", 0o755)
        line = f"input method: {OLD_BOOT_PROGRAM} was changed on this computer"
        self.assertIn(line, root.install(self.first).stdout)
        self.assertNotIn(line, root.install(self.second).stdout)
        self.assertEqual(self.link_of(root), UNIT_FILE)
        for module, constant in WRITTEN[OLD_BOOT_PROGRAM]:
            with self.subTest(module=module):
                root = self.old_root()
                root.write(OLD_BOOT_PROGRAM, getattr(migration(module), constant), 0o755)
                self.assertNotIn("input method:", root.install(self.first).stdout)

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
        """The installer of CaramOS 1.6.0 switched Vietnamese typing off for new accounts too, when the system was in
        English and not in Vietnam. It changed the file of /etc/skel, which is this package's now: never back on. (The
        1.7.0 ISO leaves that file alone, tests/test_typing_off.py.)"""
        new = input_method_deb(self.folder, "6", {SKEL_CONFIG: shipped(SKEL_CONFIG) + b"# new\n"})
        table = CHECKSUMS.read_text(encoding="utf-8")
        # What /usr/lib/caramos/typing-off.sh of 1.6.0 did.
        off = re.sub(r"^ActiveByDefault=.*", "ActiveByDefault=False", shipped(SKEL_CONFIG).decode(), flags=re.MULTILINE)
        self.assertNotEqual(off.encode(), shipped(SKEL_CONFIG))
        self.assertNotIn(sha256(off.encode()), table, "the first install would take it for an old default")
        for old in (True, False):
            with self.subTest(old=old):
                root = self.old_root() if old else self.new_root()
                if not old:
                    root.install(self.first)
                root.write(SKEL_CONFIG, off)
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

    def test_unit_without_its_program_stays_off(self) -> None:
        """Somebody deleted the boot program of 1.x or took its x away: the unit failed at every start. The package's
        has a program again."""
        for closed in (False, True):
            for link in LINKS_OF_1X:
                for systemctl in (False, True):
                    with self.subTest(closed=closed, link=link, systemctl=systemctl):
                        gone = () if closed else (OLD_BOOT_PROGRAM,)
                        root = self.old_root(without=gone, link=link, systemctl=systemctl)
                        if closed:
                            (root.base / OLD_BOOT_PROGRAM.lstrip("/")).chmod(0o644)
                        result = root.install(self.first)
                        self.assertIn(f"input method: {UNIT} stays off", result.stdout)
                        for deb in (None, self.second, "handover", self.third):
                            if deb == "handover":
                                self.handover(root)
                                self.assert_absent(root, *OLD_TRACES)
                            elif deb:
                                root.install(deb)
                            self.assertIsNone(self.link_of(root))
                        self.assert_present(root, *CONFFILES)

    def test_all_traces_gone_but_the_link(self) -> None:
        """The link alone says that this was 1.x: a person deleted the unit and both programs."""
        for link in LINKS_OF_1X:
            with self.subTest(link=link):
                root = self.old_root(without=(*OLD_TRACES, PROFILE), link=link)
                root.install(self.first)
                self.assert_absent(root, PROFILE, AUTOSTART_LOTUS)
                self.assertIsNone(self.link_of(root))

    def test_own_unit_with_another_program_stays_on(self) -> None:
        root = self.old_root(without=(OLD_BOOT_PROGRAM,))
        root.write(OLD_UNIT_FILE, old_text(OLD_UNIT_FILE).replace(OLD_BOOT_PROGRAM.encode(), b"/opt/mine"))
        root.install(self.first)
        self.assertEqual(self.link_of(root), UNIT_FILE)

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

    def test_killed_in_an_install_after_a_purge(self) -> None:
        """Once a part of the files is there, the old program that was left must not make this a 1.x computer again."""
        deb = failpoints(self.first, self.folder)

        def once(number: int) -> FakeRoot | None:
            root = self.old_root()
            root.install(self.first)
            root.purge(PACKAGE)
            result = root.dpkg("--install", str(deb), kill_at=number)
            if result.returncode != KILLED:
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return None
            root.install(deb)
            return root

        ended = self.sweep(once)
        for number, root in ended:
            with self.subTest(number=number):
                self.assert_present(root, *SHA256)
                self.assertEqual(self.link_of(root), UNIT_FILE)
                self.assert_nothing_left(root)
        self.assertGreater(len(ended), 4)

    def test_killed_with_an_edited_login_program(self) -> None:
        deb = failpoints(self.first, self.folder)

        def once(number: int) -> FakeRoot | None:
            root = self.old_root(without=(SKEL_XINPUTRC,))
            root.write(OLD_LOGIN_PROGRAM, "#!/bin/sh\n", 0o755)
            result = root.dpkg("--install", *root.UNATTENDED, str(deb), kill_at=number)
            if result.returncode != KILLED:
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return None
            self.install_unattended(root, deb)
            return root

        ended = self.sweep(once)
        for number, root in ended:
            with self.subTest(number=number):
                self.assertEqual(root.read(AUTOSTART_LOTUS).encode(), old_text(AUTOSTART_LOTUS))
                self.assert_absent(root, SKEL_XINPUTRC, f"{AUTOSTART_LOTUS}.caramos-adopt", LIST)
                self.assert_present(root, PROFILE, AUTOSTART_FCITX, SOURCE)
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

    def test_killed_after_a_cut_before_dpkgs_record(self) -> None:
        """The file goes first and the new list comes last: a second cut in between loses neither the line nor what the
        unit's part needs, at the start after the first cut or in the next version."""
        first, second = failpoints(self.first, self.folder), failpoints(self.second, self.folder)
        gone = (PROFILE, SKEL_XINPUTRC)

        def once(number: int, later: bool) -> FakeRoot | None:
            root = self.old_root(without=gone, link=None)
            root.cut_before_the_record(first, PROFILE)
            calls = [("--configure", "-a"), ("--install", str(second))]
            if later:
                self.assertEqual(root.dpkg(*calls.pop(0)).returncode, 0)
            if root.dpkg(*calls[0], kill_at=number).returncode != KILLED:
                return None
            for call in (*calls, ("--install", str(self.third))):
                result = root.dpkg(*call)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual([path for path in (*gone, WANTS) if self.exists(root, path)], [], (number, call))
            return root

        for later, least in ((False, 8), (True, 2)):
            ended = self.sweep(lambda number: once(number, later))
            for number, root in ended:
                with self.subTest(later=later, number=number):
                    self.assert_present(root, *(path for path in CONFFILES if path not in gone))
                    self.assert_nothing_left(root)
            self.assertGreater(len(ended), least)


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
                    self.assertEqual(file.read_bytes(), series.source(PACKAGE_DIR, f"payload/{PACKAGE}{path}").read_bytes())
                    self.assertEqual(file.stat().st_mode & 0o7777, 0o755 if path in PROGRAMS else 0o644)
            self.assertEqual(InputMethodCase.link_of(root), UNIT_FILE)
            # What wants 0755 folders: useradd copies /etc/skel, and every program reads /etc/xdg.
            for path in (SKEL, f"{SKEL}/fcitx5/conf", f"{SKEL}/environment.d", "/etc/xdg/fcitx5/conf"):
                self.assertEqual((root.base / path.lstrip("/")).stat().st_mode & 0o7777, 0o755, path)


if __name__ == "__main__":
    unittest.main()
