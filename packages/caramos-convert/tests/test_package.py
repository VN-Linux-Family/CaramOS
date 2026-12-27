"""The built package in a fake root: whom the preinst refuses, what the four scripts do, what is in the .deb (design
4.6; TC-CONV-04, 08, TC-MS-14). `make test` builds the .deb first ($CARAMOS_CONVERT_DEB)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path

import machines
from dpkg_root_lint import find_unrooted_paths
from fakepkg import SCRIPTS, make_deb
from harness import PATH, FakeRoot, require_tools
from test_package_rules import ms14_apt

PACKAGE_DIR = Path(__file__).resolve().parents[1]
PACKAGES = PACKAGE_DIR.parent
SUPPORT = PACKAGE_DIR / "support/support.sh"
DEB_VARIABLE = "CARAMOS_CONVERT_DEB"
NAME = "caramos-convert"
UNIT, RESUME_UNIT = "caramos-convert.service", "caramos-convert-resume.service"
AUTOSTART = "/etc/xdg/autostart/caramos-convert-autostart.desktop"
JOURNAL = "/var/lib/caramos/converting"
STATUS_JSON = "/run/caramos-convert/status.json"
ASKED_BY = "/run/caramos-convert/asked-by"
# On Linux Mint 22.3's ISO; those of 22 to 22.2 are looked at on the first computer of each (plan-phase-3.md, Task 10).
DEPENDS = ("gir1.2-gtk-3.0", "pkexec", "python3", "python3-apt", "python3-gi", "systemd")
# Ubuntu 20.04 and older have pkexec in policykit-1. Without it apt would stop there before the preinst can say why.
OLD_NAME = {"pkexec": "policykit-1"}
LOTUS_KEY = "321E097BA44B5A53DB8BA81D55991878A14D5828"
UNFINISHED = "Máy đang chuyển dở sang CaramOS. Bạn mở “Chuyển sang CaramOS” trong menu để làm nốt.\n"
# dpkg notes that somebody wanted the package: every first install that a preinst refuses leaves this in its status file.
WANTED = f"Package: {NAME}\nStatus: install ok not-installed\nPriority: optional\nSection: admin\nArchitecture: all"
# What dpkg itself writes in every call, whatever the package does.
DPKG_OWN = re.compile(r"tmp|var/log/dpkg\.log|var/lib/dpkg/(?:available|status-old|lock|lock-frontend|updates|triggers)(?:/.*)?")


def built_deb() -> Path:
    """The .deb of `make test`; the calling test skips without it, and fails in CI."""
    value = os.environ.get(DEB_VARIABLE)
    if not value:
        if os.environ.get("CI"):
            raise AssertionError(f"{DEB_VARIABLE} is not set: the tests of the package must run in CI")
        raise unittest.SkipTest(f"{DEB_VARIABLE} is not set: run `make test`, which builds the .deb")
    return Path(value).resolve(strict=True)


def installed(root: Path, name: str, state: str = "installed", version: str = "1") -> None:
    """Add a package to dpkg's status file."""
    with (root / "var/lib/dpkg/status").open("a", encoding="utf-8") as status:
        status.write(f"Package: {name}\nStatus: install ok {state}\nMaintainer: x <x@example.org>\n"
                     f"Architecture: all\nVersion: {version}\nDescription: x\n\n")
    (root / f"var/lib/dpkg/info/{name}.list").write_text("/.\n", encoding="utf-8")


# How a computer gets each answer of the support check.
REFUSED: dict[str, Callable[[Path], None]] = {
    "arch": machines.mint,
    "caramos": lambda root: (machines.mint(root), installed(root, "caramos-ota"), installed(root, "caramos-desktop-xfce")),
    "caramos-ota": lambda root: (machines.mint(root), installed(root, "caramos-ota")),
    "not-mint": machines.ubuntu,
    "lmde": machines.lmde,
    "mint-old": lambda root: machines.mint(root, "21.3"),
    "mint-27": lambda root: machines.mint(root, "27"),
    "mint-new": lambda root: machines.mint(root, "22.4"),
    "mate": lambda root: machines.mint(root, "22.3", "MATE"),
    "edition": lambda root: machines.mint(root, "22.3", "KDE"),
}


class OtherProcessor(FakeRoot):
    """A fake root whose `dpkg --print-architecture` says arm64; every other call is dpkg's own."""

    def env(self, fail_at: str | None = None, kill_at: int | None = None) -> dict[str, str]:
        programs = self.home / "bin"
        programs.mkdir(exist_ok=True)
        (programs / "dpkg").write_text(
            '#!/bin/sh\nif [ "$1" = --print-architecture ]; then echo arm64; exit; fi\n'
            f'exec {shutil.which("dpkg", path=PATH)} "$@"\n',
            encoding="utf-8",
        )
        (programs / "dpkg").chmod(0o755)
        env = super().env(fail_at, kill_at)
        return env | {"PATH": f"{programs}:{env['PATH']}"}


def tree(root: Path) -> dict[str, tuple[int, bytes | str]]:
    """Every path below root with its mode and content, apart from what dpkg writes in every call."""
    found: dict[str, tuple[int, bytes | str]] = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if DPKG_OWN.fullmatch(name) or name == "var/lib/dpkg/status":
            continue
        content: bytes | str = "folder"
        if path.is_symlink():
            content = f"-> {os.readlink(path)}"
        elif path.is_file():
            content = path.read_bytes()
        found[name] = (path.lstat().st_mode, content)
    return found


class PackageCase(unittest.TestCase):
    def setUp(self) -> None:
        self.deb = built_deb()
        folder = tempfile.TemporaryDirectory(prefix="caramos-convert-package-")
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def fake_root(self, name: str = "root", *, kind: type[FakeRoot] = FakeRoot) -> FakeRoot:
        """A small system with what the package depends on. Every dpkg call in it runs under strace and fails when it
        writes outside."""
        base = self.tmp / name
        base.mkdir()
        root = kind(base, traced=True)
        self.addCleanup(root.close)
        root.write("/var/lib/dpkg/info/format", "1\n")
        for package in DEPENDS:
            installed(base, package)
        return root

    def control(self) -> Path:
        """The folder with the maintainer scripts of the .deb."""
        folder = self.tmp / "control"
        if not folder.exists():
            subprocess.run(["dpkg-deb", "-e", str(self.deb), str(folder)], check=True)
        return folder

    def files(self) -> list[str]:
        """What the .deb ships, folders left out, with a / in front."""
        listing = subprocess.run(["dpkg-deb", "-c", str(self.deb)], capture_output=True, text=True, check=True).stdout
        return [line.split()[5].removeprefix(".") for line in listing.splitlines() if not line.startswith("d")]


class RefusalTests(PackageCase):
    def words(self, code: str) -> str:
        command = ["sh", "-c", '. "$1"; caramos_convert_refusal "$2"', "sh", str(SUPPORT), code]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout

    def database(self, root: FakeRoot) -> set[str]:
        """The stanzas of dpkg's status file, whose order dpkg changes when it writes it."""
        return {stanza for stanza in root.read("/var/lib/dpkg/status").split("\n\n") if stanza.strip()}

    def test_refused_install_leaves_nothing(self) -> None:
        for code, make in REFUSED.items():
            with self.subTest(code=code):
                root = self.fake_root(code, kind=OtherProcessor if code == "arch" else FakeRoot)
                make(root.base)
                before, packages = tree(root.base), self.database(root)
                result = root.dpkg("--install", str(self.deb))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(self.words(code), result.stderr)
                self.assertEqual(tree(root.base), before)
                self.assertEqual(self.database(root) - {WANTED}, packages)

    def test_refused_upgrade_leaves_the_old_version(self) -> None:
        """Somebody opened the package, chose "later", went to Mint 27 and opens a newer one."""
        root = self.fake_root()
        machines.mint(root.base)
        old = make_deb(self.tmp, NAME, {"/usr/lib/caramos-convert/engine": ("old\n", 0o755)}, version="0.9")
        root.install(old)
        machines.mint(root.base, "27")
        before = tree(root.base)
        result = root.dpkg("--install", str(self.deb))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(self.words("mint-27"), result.stderr)
        self.assertEqual(root.status(NAME), "ii")
        self.assertEqual(tree(root.base), before)

    def test_second_run_on_caramos(self) -> None:
        """TC-CONV-08: after a conversion the package has removed itself, and the file is opened once more."""
        root = self.fake_root()
        machines.mint(root.base)
        root.install(self.deb)
        root.purge(NAME)
        for name in ("caramos-ota", "caramos-settings-common", "caramos-desktop-cinnamon"):
            installed(root.base, name)
        before = tree(root.base)
        result = root.dpkg("--install", str(self.deb))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(self.words("caramos"), result.stderr)
        self.assertEqual(tree(root.base), before)

    def test_cut_conversion_can_get_the_package_again(self) -> None:
        root = self.fake_root()
        machines.mint(root.base, "22.1", "Xfce")
        installed(root.base, "caramos-settings-common", "unpacked")
        root.write(JOURNAL, '{"schema": 1, "stage": "caramos"}\n')
        root.install(self.deb)
        root.install(self.deb)
        self.assertEqual(root.status(NAME), "ii")

    def test_the_check_in_the_preinst_is_the_installed_one(self) -> None:
        preinst = (self.control() / "preinst").read_text(encoding="utf-8")
        self.assertIn(SUPPORT.read_text(encoding="utf-8").strip(), preinst)
        self.assertNotIn("#SUPPORT#", preinst)


class InstallTests(PackageCase):
    def test_install_writes_only_own_files(self) -> None:
        for release, edition in (("22", "Xfce"), ("22.3", "Cinnamon")):
            with self.subTest(release=release):
                root = self.fake_root(f"root-{release}")
                machines.mint(root.base, release, edition)
                before = tree(root.base)
                root.install(self.deb)
                self.assertEqual(root.status(NAME), "ii")
                after = tree(root.base)
                self.assertEqual({path: after.get(path) for path in before}, before)
                new = {f"/{path}" for path, (_, content) in after.items() if path not in before and content != "folder"}
                listed = root.read(f"/var/lib/dpkg/info/{NAME}.list").splitlines()
                database = {path for path in new if path.startswith(f"/var/lib/dpkg/info/{NAME}.")}
                self.assertEqual(new - database, set(self.files()))
                self.assertLessEqual(new - database, set(listed))
                # The one file in /etc is the reminder at login (Task 3): no source, no key, nothing of apt's.
                self.assertEqual([path for path in new if path.startswith("/etc/")], [AUTOSTART])

    def test_files_of_the_package(self) -> None:
        folder = "/usr/share/caramos-convert/apt/"
        documentation = f"/usr/share/doc/{NAME}/"
        self.assertEqual(
            sorted(path for path in self.files() if not path.startswith(documentation)),
            sorted([
                *(folder + name for name in ("caramos-ppa.sources", "caramos-archive-keyring.gpg",
                                             "fcitx5-lotus.list", "fcitx5-lotus.gpg")),
                *(f"/usr/share/caramos-convert/apt-resolute/{name}"
                  for name in ("caramos-ppa.sources", "caramos-xfdesktop4.pref", "fcitx5-lotus.list")),
                "/usr/lib/caramos-convert/engine",
                "/usr/lib/caramos-convert/support.sh",
                "/usr/lib/caramos-convert/window",
                "/usr/bin/caramos-convert",
                "/usr/share/applications/caramos-convert.desktop",
                "/usr/share/polkit-1/actions/com.caramos.convert.policy",
                AUTOSTART,
                *(f"/usr/lib/python3/dist-packages/caramos_convert/{path.name}"
                  for path in (PACKAGE_DIR / "src/caramos_convert").glob("*.py")),
                # The runner's own code, a copy (homes.py, Task 15).
                *(f"/usr/lib/python3/dist-packages/caramos_convert/runner/{path.name}"
                  for path in (PACKAGE_DIR / "src/caramos_convert/runner").glob("*.py")),
                f"/usr/lib/systemd/system/{UNIT}",
                f"/usr/lib/systemd/system/{RESUME_UNIT}",
                f"/usr/lib/systemd/system/multi-user.target.wants/{RESUME_UNIT}",
                f"/usr/share/lintian/overrides/{NAME}",
                "/usr/share/caramos-convert/cach-quay-lai.txt",
            ]),
        )
        self.assertLess(self.deb.stat().st_size, 200_000)
        listing = subprocess.run(["dpkg-deb", "-c", str(self.deb)], capture_output=True, text=True, check=True).stdout
        self.assertEqual({line.split()[1] for line in listing.splitlines()}, {"root/root"})

    def test_old_dpkg_can_read_the_file(self) -> None:
        """Debian's dpkg reads zstd since 1.21.18 only: on LMDE 5 it would say so instead of our refusal."""
        members = subprocess.run(["ar", "t", str(self.deb)], capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(members, ["debian-binary", "control.tar.xz", "data.tar.xz"])

    def test_computer_that_had_caramos_ota(self) -> None:
        """Review Focus 3 of the plan: caramos-ota 1.x was installed on a Mint and removed, its names are still there."""
        root = self.fake_root()
        machines.mint(root.base, "22.1", "Xfce")
        machines.caramos_1x(root.base, "xfce")
        installed(root.base, "base-files", version=machines.BASE_FILES["22.1"])
        installed(root.base, "mint-info-xfce", version="2024.11.20")
        before = tree(root.base)
        root.install(self.deb)
        self.assertEqual(root.status(NAME), "ii")
        after = tree(root.base)
        self.assertEqual({path: after.get(path) for path in before}, before)

    def test_dependencies_are_those_of_the_plan(self) -> None:
        """One more name here, and opening the file needs the network before it can say anything. Whether each ISO of
        Mint has them is looked at in Task 10. All are Pre-Depends: apt then configures one that is missing before our
        preinst runs, and a refusal does not leave it half installed."""
        def field(name: str) -> str:
            return subprocess.run(["dpkg-deb", "-f", str(self.deb), name], capture_output=True, text=True,
                                  check=True).stdout.strip()

        self.assertEqual(sorted(field("Pre-Depends").split(", ")),
                         sorted(f"{name} | {OLD_NAME[name]}" if name in OLD_NAME else name for name in DEPENDS))
        for name in ("Depends", "Recommends", "Suggests", "Conflicts", "Breaks", "Replaces", "Provides"):
            self.assertEqual(field(name), "", name)
        self.assertEqual(field("Architecture"), "all")

    def test_unit(self) -> None:
        root = self.fake_root()
        root.extract(self.deb)
        unit = root.read(f"/usr/lib/systemd/system/{UNIT}")
        for line in ("Type=oneshot", "ExecStart=/usr/lib/caramos-convert/engine", "KillMode=mixed",
                     "TimeoutStartSec=infinity", "TimeoutStopSec=15min"):
            self.assertIn(f"\n{line}\n", unit)
        self.assertNotIn("[Install]", unit)
        self.assertTrue(os.access(root.base / "usr/lib/caramos-convert/engine", os.X_OK))

    def test_resume_unit_is_there_through_its_link(self) -> None:
        """Nobody enables it. systemd has it at every start, and its condition is the journal."""
        root = self.fake_root()
        root.extract(self.deb)
        folder = root.base / "usr/lib/systemd/system"
        link = folder / "multi-user.target.wants" / RESUME_UNIT
        self.assertEqual(os.readlink(link), f"../{RESUME_UNIT}")
        self.assertEqual(link.resolve(), (folder / RESUME_UNIT).resolve())
        self.assertIn("\nConditionPathExists=/var/lib/caramos/converting\n", link.read_text(encoding="utf-8"))
        self.assertNotIn("[Install]", link.read_text(encoding="utf-8"))

    def test_engine_of_the_package(self) -> None:
        """The programs find the modules where the package puts them, without anything of this checkout, and leave no
        compiled ones beside them, which dpkg would not remove. By hand the engine only says who starts it."""
        root = self.fake_root()
        root.extract(self.deb)
        before = tree(root.base)
        modules = root.base / "usr/lib/python3/dist-packages"
        code = "import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name='__main__')"
        for program, arguments, status, said in (
            ("usr/lib/caramos-convert/engine", [], 4, "This program works in caramos-convert.service only: "
                                                      "sudo /usr/bin/caramos-convert\n"),
            ("usr/bin/caramos-convert", ["--help"], 0, "usage: caramos-convert "),
        ):
            path = root.base / program
            options = path.read_text(encoding="utf-8").splitlines()[0].removeprefix("#!/usr/bin/python3 ")
            result = subprocess.run(["python3", options, "-c", code, str(modules), str(path), *arguments], text=True,
                                    capture_output=True, check=False, env={"PATH": PATH, "LC_ALL": "C.UTF-8"})
            self.assertEqual(result.returncode, status, result.stderr)
            self.assertTrue((result.stderr + result.stdout).startswith(said), result.stderr + result.stdout)
            self.assertEqual(tree(root.base), before, program)

    def test_apt_copies_are_the_shipped_ones(self) -> None:
        copies = PACKAGE_DIR / "apt"
        ota = PACKAGES / "caramos-ota"
        for copy, shipped in (
            ("caramos-ppa.sources", ota / "etc/apt/sources.list.d/caramos-ppa.sources"),
            ("caramos-archive-keyring.gpg", ota / "usr/share/keyrings/caramos-archive-keyring.gpg"),
        ):
            self.assertEqual((copies / copy).read_bytes(), shipped.read_bytes(), copy)
        payload = PACKAGES / "caramos-desktop/payload/caramos-settings-common/etc/apt"
        for copy, shipped in (("fcitx5-lotus.list", payload / "sources.list.d/fcitx5-lotus.list"),
                              ("fcitx5-lotus.gpg", payload / "keyrings/fcitx5-lotus.gpg")):
            self.assertEqual((copies / copy).read_bytes(), shipped.read_bytes(), copy)
        self.assertEqual(self.fingerprints(copies / "fcitx5-lotus.gpg"), [LOTUS_KEY])
        shipped_in_deb = self.tmp / "deb"
        subprocess.run(["dpkg-deb", "-x", str(self.deb), str(shipped_in_deb)], check=True)
        for copy in copies.iterdir():
            target = shipped_in_deb / "usr/share/caramos-convert/apt" / copy.name
            self.assertEqual(target.read_bytes(), copy.read_bytes())
            self.assertEqual(target.stat().st_mode & 0o777, 0o644)

    def test_copies_for_mint_27(self) -> None:
        """The same as the upgrade to CaramOS 2 has (its tests hold them against the packages of 2.0), and in the package."""
        copies, same = PACKAGE_DIR / "apt-resolute", PACKAGES / "caramos-upgrade/apt"
        self.assertEqual(sorted(path.name for path in copies.iterdir()), sorted(path.name for path in same.iterdir()))
        shipped = self.tmp / "deb-27"
        subprocess.run(["dpkg-deb", "-x", str(self.deb), str(shipped)], check=True)
        for copy in copies.iterdir():
            self.assertEqual(copy.read_bytes(), (same / copy.name).read_bytes(), copy.name)
            self.assertEqual((shipped / "usr/share/caramos-convert/apt-resolute" / copy.name).read_bytes(), copy.read_bytes())

    def fingerprints(self, key: Path) -> list[str]:
        """The fingerprints of the main keys in a key file, read with a keyring of its own."""
        require_tools("gpg")
        home = self.tmp / "gnupg"
        home.mkdir(mode=0o700)
        result = subprocess.run(["gpg", "--batch", "--with-colons", "--show-keys", str(key)], capture_output=True,
                                text=True, check=True, env={"PATH": PATH, "GNUPGHOME": str(home), "LC_ALL": "C.UTF-8"})
        records = [line.split(":") for line in result.stdout.splitlines()]
        return [records[number + 1][9] for number, record in enumerate(records) if record[0] == "pub"]


class RemovalTests(PackageCase):
    def test_removal_refused_in_the_middle(self) -> None:
        root = self.fake_root()
        machines.mint(root.base)
        root.install(self.deb)
        files = tree(root.base)
        for journal in ('{"schema": 1, "stage": "mint", "names": []}\n', '{\n "schema": 1,\n "stage": "caramos"\n}\n',
                        '{"schema": 1, "stage": "finish"}\n', '{"schema": 1, "sta', ""):
            for action in ("--remove", "--purge"):
                with self.subTest(journal=journal, action=action):
                    root.write(JOURNAL, journal)
                    result = root.dpkg(action, NAME)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(UNFINISHED, result.stderr)
                    self.assertIn("Open “Convert to CaramOS” in the menu to finish it.\n", result.stderr)
                    self.assertEqual(root.status(NAME)[1:], "i")
                    now = tree(root.base)
                    self.assertEqual({path: now.get(path) for path in files}, files)
        # The engine removes the journal, then the package.
        (root.base / JOURNAL.lstrip("/")).unlink()
        self.assertEqual(root.dpkg("--purge", NAME).returncode, 0)
        self.assertEqual(root.status(NAME), "")

    def test_purge_keeps_way_back(self) -> None:
        root = self.fake_root()
        machines.mint(root.base)
        kept = {
            "/var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt": "x\n",
            "/var/lib/caramos/before-caramos/apt/lotus.list": "deb x\n",
            "/var/log/caramos-convert.log": "x\n",
            "/var/cache/man/index.db": "x",
        }
        for path, text in kept.items():
            root.write(path, text)
        before = tree(root.base)
        root.install(self.deb)
        root.write("/var/cache/caramos-convert/archives/x.deb", "x")
        root.purge(NAME)
        self.assertEqual(tree(root.base), before)
        self.assertEqual(root.status(NAME), "")


class ScriptTests(PackageCase):
    """The scripts as on a computer that runs: without $DPKG_ROOT, their paths moved into a folder, and the programs that
    reach a running system replaced by ones that write down how they were called."""

    def setUp(self) -> None:
        super().setUp()
        self.root = self.tmp / "computer"
        self.bin = self.tmp / "bin"
        self.calls_file = self.tmp / "calls"
        self.bin.mkdir()
        (self.root / "run/systemd/system").mkdir(parents=True)
        (self.root / "var/lib/dpkg").mkdir(parents=True)
        machines.mint(self.root)
        self.systemctl("inactive")

    def program(self, name: str, body: str) -> None:
        """A program that writes its name and arguments to `calls`, then does `body`."""
        path = self.bin / name
        path.write_text(f"#!/bin/sh\nprintf '%s\\n' \"{name} $*\" >> '{self.calls_file}'\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def systemctl(self, state: str) -> None:
        """As systemctl answers for a unit in that state: is-active exits with 3 for every state but active."""
        self.program("systemctl", f'if [ "$1" = is-active ]; then echo {state}; [ {state} = active ] || exit 3; fi')

    def write(self, path: str, text: str) -> None:
        target = self.root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def script(self, name: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        """Run a script of the .deb."""
        text = (self.control() / name).read_text(encoding="utf-8")
        moved = self.tmp / name
        moved.write_text(text.replace("$DPKG_ROOT", str(self.root)), encoding="utf-8")
        self.calls_file.unlink(missing_ok=True)
        return subprocess.run(["sh", str(moved), *args], capture_output=True, text=True, check=False, cwd=self.tmp,
                              env={"PATH": f"{self.bin}:{PATH}", "LC_ALL": "C.UTF-8", **env}, timeout=60)

    def calls(self) -> list[str]:
        return self.calls_file.read_text(encoding="utf-8").splitlines() if self.calls_file.exists() else []

    def configure(self, **env: str) -> list[str]:
        """The calls of systemctl in `postinst configure`, apart from its question."""
        result = self.script("postinst", "configure", "", **env)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return [call.removeprefix("systemctl ") for call in self.calls() if " is-active " not in call]

    RESTART = ["daemon-reload", f"--no-block restart {UNIT}"]
    START = ["daemon-reload", f"--no-block start {UNIT}"]

    def test_working_unit_is_not_restarted(self) -> None:
        for state in ("active", "activating"):
            self.systemctl(state)
            for stage in ("fetch", "rehearse", "snapshot", "mint", "caramos", "finish"):
                with self.subTest(state=state, stage=stage):
                    self.write(STATUS_JSON, f'{{"type": "progress", "stage": "{stage}", "done": 1, "total": 3}}\n')
                    self.assertEqual(self.configure(), self.START)
            # The window still asks, or has not said anything yet: a new one takes its place.
            for text in ('{"stage": "look"}', '{"stage":"ask"}', '{"type": "offer", "stage": "offer"}', "", "{",
                         '{"stage": "ask", "offer": {"stage": "fetch"}}'):
                with self.subTest(state=state, text=text):
                    self.write(STATUS_JSON, text)
                    self.assertEqual(self.configure(), self.RESTART)
            (self.root / STATUS_JSON.lstrip("/")).unlink()
            self.assertEqual(self.configure(), self.RESTART)
            with self.subTest(state=state, journal=True):
                self.write(JOURNAL, '{"schema": 1, "stage": "caramos"}\n')
                self.assertEqual(self.configure(), self.START)
                (self.root / JOURNAL.lstrip("/")).unlink()

    def test_stopped_unit_is_started_anew(self) -> None:
        """The last message of an engine that ended long ago says nothing about now."""
        self.write(STATUS_JSON, '{"stage": "fetch"}\n')
        for state in ("inactive", "failed", "unknown"):
            with self.subTest(state=state):
                self.systemctl(state)
                self.assertEqual(self.configure(), self.RESTART)
        self.write(JOURNAL, '{"schema": 1, "stage": "caramos"}\n')
        self.assertEqual(self.configure(), self.RESTART)

    def test_who_asked(self) -> None:
        path = self.root / ASKED_BY.lstrip("/")
        for env, text in (
            ({"PKEXEC_UID": "1000", "SUDO_UID": "1001"}, "1000\n"),
            ({"SUDO_UID": "1001"}, "1001\n"),
            ({}, None),
            ({"PKEXEC_UID": "", "SUDO_UID": "1002"}, "1002\n"),
            ({"SUDO_UID": "10 $(touch x)"}, None),
            # Root is nobody who sits in front of the computer: `sudo apt install` typed in a root shell.
            ({"SUDO_UID": "0"}, None),
            ({"SUDO_UID": "1001"}, "1001\n"),
            ({"PKEXEC_UID": "0"}, None),
            ({"PKEXEC_UID": "0", "SUDO_UID": "1002"}, "1002\n"),
        ):
            with self.subTest(env=env):
                self.configure(**env)
                self.assertEqual(path.read_text(encoding="utf-8") if path.exists() else None, text)
                self.assertEqual(path.parent.stat().st_mode & 0o777, 0o755)

    def test_nothing_without_a_running_system(self) -> None:
        before = tree(self.root)
        for script, args in (("postinst", ("configure", "")), ("postrm", ("remove",)), ("postrm", ("purge",))):
            with self.subTest(script=script, args=args):
                self.assertEqual(self.script(script, *args, DPKG_ROOT=str(self.root)).returncode, 0)
                self.assertEqual(self.calls(), [])
                shutil.rmtree(self.root / "run/systemd")
                self.assertEqual(self.script(script, *args).returncode, 0)
                self.assertEqual(self.calls(), [])
                (self.root / "run/systemd/system").mkdir(parents=True)
                self.assertEqual(tree(self.root), before)

    def test_other_calls_of_dpkg_start_nothing(self) -> None:
        self.write(JOURNAL, '{"schema": 1, "stage": "caramos"}\n')
        for script, action in (("postinst", "abort-upgrade"), ("postinst", "abort-remove"), ("postrm", "upgrade"),
                               ("postrm", "abort-install"), ("postrm", "abort-upgrade"), ("prerm", "upgrade"),
                               ("preinst", "abort-upgrade")):
            with self.subTest(script=script, action=action):
                result = self.script(script, action, "1.0.0")
                self.assertEqual((result.returncode, result.stdout, result.stderr, self.calls()), (0, "", "", []))

    # Of the postrm, before a daemon-reload.
    QUESTION = f"systemctl is-active {UNIT} {RESUME_UNIT}"

    def test_systemctl_never_fails_the_scripts(self) -> None:
        self.program("systemctl", "echo broken >&2; exit 1")
        self.assertEqual(self.script("postinst", "configure", "").returncode, 0)
        self.assertEqual(self.calls()[-1], f"systemctl --no-block restart {UNIT}")
        self.assertEqual(self.script("postrm", "purge").returncode, 0)
        self.assertEqual(self.calls(), [self.QUESTION, "systemctl daemon-reload"])

    def test_removal_leaves_the_unit_alone(self) -> None:
        """At the end of a conversion one of the two units removes the package: a script that stopped it would stop itself.
        A daemon-reload does that too. The file of the unit is gone by then, so systemd forgets TimeoutStartSec and KillMode
        and ends the whole unit, this dpkg with it, when it has worked for longer than the 90 seconds of a unit without."""
        for states in (("activating", "inactive"), ("inactive", "activating"), ("deactivating", "inactive")):
            self.program("systemctl", f'if [ "$1" = is-active ]; then printf "%s\\n" {" ".join(states)}; exit 3; fi')
            self.assertEqual(self.script("prerm", "remove").returncode, 0)
            self.assertEqual(self.calls(), [])
            for action in ("remove", "purge"):
                with self.subTest(states=states, action=action):
                    self.assertEqual(self.script("postrm", action).returncode, 0)
                    self.assertEqual(self.calls(), [self.QUESTION])

    def test_removal_by_the_person_tells_systemd(self) -> None:
        for state in ("inactive", "failed", "unknown"):
            self.systemctl(state)
            for action in ("remove", "purge"):
                with self.subTest(state=state, action=action):
                    self.assertEqual(self.script("postrm", action).returncode, 0)
                    self.assertEqual(self.calls(), [self.QUESTION, "systemctl daemon-reload"])

    # --- the notification of a refusal

    def seat(self, session: str = "c2", kind: str = "user") -> None:
        """A person in front of the computer, as loginctl tells it."""
        self.program("loginctl", f"""case "$*" in
    "show-seat seat0 -p ActiveSession --value") echo "{session}" ;;
    "show-session {session} -p Class --value") echo {kind} ;;
    "show-session {session} -p Name --value") echo an ;;
    "show-user an -p RuntimePath --value") echo /run/user/1000 ;;
    *) echo "unknown: $*" >&2; exit 1 ;;
esac""")
        self.program("runuser", 'shift 3; exec "$@"')
        self.program("notify-send", f"env | sed 's/^/env /' >> '{self.calls_file}'")

    def refused(self, **env: str) -> tuple[list[str], str]:
        """The calls of a refused install, and what it printed on stderr."""
        machines.mint(self.root, "27")
        result = self.script("preinst", "install", **env)
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("Máy này đang chạy Linux Mint 27.", result.stderr)
        return self.calls(), result.stderr

    def test_person_at_the_computer_is_told(self) -> None:
        self.seat()
        # The limit is the subject of test_notification_in_trouble_changes_nothing. Here a computer that has much else to
        # do gets the time it needs.
        self.program("timeout", 'shift 3; exec "$@"')
        calls, text = self.refused(TOKEN_OF_ROOT="secret")
        self.assertIn("timeout -k 1 2 sh -c ", calls)
        self.assertTrue(any(call.startswith("runuser -u an -- env -i ") for call in calls), calls)
        # Critical: it stays until the person closes it. The window of the installer never says why (seen on Mint 22.3), and
        # an ordinary notification was gone after five seconds.
        self.assertIn(f"notify-send --urgency=critical --expire-time=0 --icon=dialog-information CaramOS {text.splitlines()[0]}", calls)
        self.assertIn(text.splitlines()[1], calls)
        # The person's own process can be looked into by the person: nothing of root's environment goes there.
        environment = dict(call.removeprefix("env ").split("=", 1) for call in calls if call.startswith("env "))
        for name in ("PWD", "OLDPWD", "SHLVL", "_"):  # what a shell sets, here that of the stand-in
            environment.pop(name, None)
        self.assertEqual(environment, {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus", "LC_ALL": "C.UTF-8",
                                       "PATH": f"{self.bin}:{PATH}"})

    def test_nobody_at_the_computer(self) -> None:
        for session, kind in (("", "user"), ("c1", "greeter")):
            with self.subTest(session=session, kind=kind):
                self.seat(session, kind)
                calls, text = self.refused()
                self.assertEqual([call for call in calls if not call.startswith("loginctl")], [])
                self.assertEqual(len(text.splitlines()), 2)

    def test_notification_in_trouble_changes_nothing(self) -> None:
        self.seat()
        self.program("notify-send", "echo trouble >&2; exit 1")
        self.assertEqual(len(self.refused()[1].splitlines()), 2)
        self.program("loginctl", "exit 1")
        self.assertEqual(len(self.refused()[1].splitlines()), 2)
        self.seat()
        self.program("runuser", "trap '' TERM; exec sleep 30")
        start = time.monotonic()
        self.assertEqual(len(self.refused()[1].splitlines()), 2)
        self.assertLess(time.monotonic() - start, 15)  # 3 seconds, on a computer with much else to do

    def test_no_notification_from_a_fake_root(self) -> None:
        self.seat()
        machines.mint(self.root, "27")
        self.assertEqual(self.script("preinst", "install", DPKG_ROOT=str(self.root)).returncode, 1)
        self.assertEqual(self.calls(), [])

    def test_supported_computer_hears_nothing(self) -> None:
        self.seat()
        result = self.script("preinst", "install")
        self.assertEqual((result.returncode, result.stdout, result.stderr, self.calls()), (0, "", "", []))


class RuleTests(PackageCase):
    def test_scripts_never_call_apt(self) -> None:
        self.assertEqual(ms14_apt([self.deb]), [])

    def test_scripts_stay_in_the_root(self) -> None:
        for name in SCRIPTS:
            text = (self.control() / name).read_text(encoding="utf-8")
            with self.subTest(script=name):
                self.assertTrue(text.startswith("#!/bin/sh\n"))
                self.assertEqual(find_unrooted_paths(text), [])


if __name__ == "__main__":
    unittest.main()
