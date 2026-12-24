"""Memory and services (plan-phase-2c Task 10): zram and earlyoom's command as drop-ins, and the units of other packages
that CaramOS switches off on a system built from packages (TC-DEF-09, the zram part of TC-MS-18; design 4.1.1, 4.2).

ServiceTests and ZramTests install packages whose scripts tools/maintscripts.py composed from the real area files
(debian/caramos-settings-common.d/40-system.*) and payload, next to fake owners. Nothing here touches the services, the
zram or the systemd of this machine: every path is in the fake root, deb-systemd-helper works in $DPKG_ROOT, where it
finds no systemctl, and zram-generator, with $ZRAM_GENERATOR_ROOT set, only writes unit files into a folder of the test.
RealPackageTests install the built package (`make test`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import repeat
from pathlib import Path
from unittest import mock

import harness
from fakepkg import PACKAGE_DIR, SERIES, composed_deb, failpoints, make_deb
from harness import KILLED, FakeRoot, debs, ota_deb, require_tools

PACKAGE = "caramos-settings-common"
PAYLOAD = PACKAGE_DIR / "payload" / PACKAGE
AREA = PACKAGE_DIR / "debian" / f"{PACKAGE}.d"
STATE = "/var/lib/caramos/units-switched-off"
LEDGER = "/var/lib/caramos-ota/migrations.json"
UNITS = "/usr/lib/systemd/system"

CONF = "/etc/systemd/zram-generator.conf"
DROPIN = "/usr/lib/systemd/zram-generator.conf.d/00-caramos.conf"
ADMIN = "/etc/systemd/zram-generator.conf.d"
LINK = f"{ADMIN}/00-caramos.conf"
COPY = f"/usr/share/caramos/originals/22.3{CONF}"
EARLYOOM = "/usr/lib/systemd/system/earlyoom.service.d/caramos.conf"
# _ZRAM_CONFIG of migration v1_0_3 (our drop-in without its comment), EARLYOOM_DROPIN_CONFIG of 20261010120100, and
# Ubuntu's zram-generator.conf.
ZRAM_SHA256 = "26a91d3eff236064bf774af09bea3256d47020096f387b89189c67d4512cad7c"
EARLYOOM_SHA256 = "558251221d48c61fddbfc284596128da33f92f5a10cfcb0510a7672452b4b064"
MINT_MD5 = "17ba994a9438397a60ce41f5655dc061"
LEFT_OUT = f"zram: {CONF} has settings of its own, CaramOS's are left out\n"
KEPT = f"original: kept user file {CONF}\n"
PUT_BACK = f"original: put back {CONF}\n"

GENERATOR = Path("/usr/lib/systemd/system-generators/zram-generator")
RAM_MB = 4000
CREATED_RE = re.compile(r"Creating unit file dev-zram0\.swap \(/dev/zram0 with (\d+)MB\)")
OWN_512 = "[zram0]\nzram-size = 512\nswap-priority = 5\n"

# Unit -> (its package, its [Install] section), as Ubuntu 24.04 has them.
OWNERS = {
    "cups-browsed.service": ("cups-browsed", "WantedBy=multi-user.target\n"),
    "kerneloops.service": ("kerneloops", "WantedBy=multi-user.target\n"),
    "fwupd-refresh.timer": ("fwupd", "WantedBy=timers.target\n"),
    "ModemManager.service": (
        "modemmanager",
        "WantedBy=multi-user.target\nAlias=dbus-org.freedesktop.ModemManager1.service\n",
    ),
}
# The links that switch each unit on, below /etc/systemd/system.
LINKS = {
    "cups-browsed.service": ["multi-user.target.wants/cups-browsed.service"],
    "kerneloops.service": ["multi-user.target.wants/kerneloops.service"],
    "fwupd-refresh.timer": ["timers.target.wants/fwupd-refresh.timer"],
    "ModemManager.service": [
        "dbus-org.freedesktop.ModemManager1.service",
        "multi-user.target.wants/ModemManager.service",
    ],
}
ALL_LINKS = {link: f"{UNITS}/{unit}" for unit, links in LINKS.items() for link in links}
MODEM_LINKS = {link: f"{UNITS}/ModemManager.service" for link in LINKS["ModemManager.service"]}
MASK = {"kerneloops.service": "/dev/null"}  # what `systemctl mask kerneloops` makes
CUPS_LINK = {"multi-user.target.wants/cups-browsed.service": f"{UNITS}/cups-browsed.service"}
SEEDED = json.dumps({"schema_version": 1, "seeded": {"at": "2027-01-10", "by": PACKAGE}, "migrations": []}, indent=2)
OF_1X = json.dumps({"schema_version": 1, "migrations": [{"id": "v1_0_3", "source": "legacy"}]}, indent=2)

# What dh_installsystemd of debhelper 13 adds to the scripts of a package with a unit, without the parts that ask the
# running systemd.
OWNER_POSTINST = """\
#!/bin/sh
set -e
if [ "$1" = "configure" ] || [ "$1" = "abort-upgrade" ] || [ "$1" = "abort-deconfigure" ] || [ "$1" = "abort-remove" ] ; then
	deb-systemd-helper unmask '{unit}' >/dev/null || true
	if deb-systemd-helper --quiet was-enabled '{unit}'; then
		deb-systemd-helper enable '{unit}' >/dev/null || true
	else
		deb-systemd-helper update-state '{unit}' >/dev/null || true
	fi
fi
"""
OWNER_POSTRM = """\
#!/bin/sh
set -e
if [ "$1" = "purge" ]; then
	deb-systemd-helper purge '{unit}' >/dev/null || true
fi
"""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def text_of_1x() -> str:
    """What v1_0_3 wrote into the main file: our drop-in without its comment."""
    lines = (PAYLOAD / DROPIN.lstrip("/")).read_text(encoding="utf-8").splitlines(keepends=True)
    return "".join(line for line in lines if not line.startswith("#"))


def owner_deb(folder: Path, unit: str, version: str = "1") -> Path:
    name, install = OWNERS[unit]
    text = f"[Unit]\nDescription=fake {version}\n[Service]\nExecStart=/bin/true\n[Install]\n{install}"
    scripts = {"postinst": OWNER_POSTINST.format(unit=unit), "postrm": OWNER_POSTRM.format(unit=unit)}
    return make_deb(folder, name, {f"{UNITS}/{unit}": text}, version=version, **scripts)


def links_of(root: FakeRoot) -> dict[str, str]:
    """Every link below /etc/systemd/system: name -> target."""
    folder = root.base / "etc/systemd/system"
    return {str(path.relative_to(folder)): os.readlink(path) for path in folder.rglob("*") if path.is_symlink()}


@dataclass(frozen=True)
class Cut:
    """What the calls after a killed one leave."""

    number: int
    killed: bool
    listed: bool  # the state file was still there after the first call
    problems: str  # the output of a call that failed
    links: dict[str, str]
    state: list[str] | None
    left: list[str]


def cut_at(start: Path, base: Path, call: tuple[str, ...], number: int, then: tuple[tuple[str, ...], ...]) -> Cut:
    """In a process of its own: `call` killed at the n-th command, on a copy of the root `start`, then the others."""
    subprocess.run(["cp", "-a", "--", start, base], check=True)
    root = FakeRoot(base)
    results = [root.dpkg(*call, kill_at=number)]
    killed = results[0].returncode == KILLED
    state = root.base / STATE.lstrip("/")
    listed = state.exists()
    results = [root.dpkg(*later) for later in then] if killed else results
    problems = "".join(result.stdout + result.stderr for result in results if result.returncode != 0)
    left = [path for path in ("/var/lib/caramos", ADMIN) if os.path.lexists(root.base / path.lstrip("/"))]
    lines = state.read_text(encoding="utf-8").splitlines() if state.exists() else None
    cut = Cut(number, killed, listed, problems, links_of(root), lines, left)
    root.close()
    shutil.rmtree(base)
    return cut


class SystemCase(unittest.TestCase):
    """caramos-settings-common with only the area 40-system, in two versions."""

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("fakeroot", "deb-systemd-helper")
        tmp = tempfile.TemporaryDirectory(prefix="caramos-system-debs-")
        cls.addClassCleanup(tmp.cleanup)
        cls.debs = Path(tmp.name)
        areas = {path.name: path.read_text(encoding="utf-8") for path in sorted(AREA.glob("40-system.*"))}
        files = {path: (PAYLOAD / path.lstrip("/")).read_bytes() for path in (DROPIN, EARLYOOM, COPY)}
        cls.v1, cls.v2 = (
            composed_deb(cls.debs, PACKAGE, files, version=version, areas=areas, checksums={CONF: [ZRAM_SHA256]})
            for version in ("1", "2")
        )
        cls.f1 = failpoints(cls.v1, cls.debs)
        cls.owners = {unit: owner_deb(cls.debs, unit) for unit in OWNERS}

    def new_root(self, edition: str = "Cinnamon", ledger: str = SEEDED, *, traced: bool = False) -> FakeRoot:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-system-root-")
        self.addCleanup(tmp.cleanup)
        root = FakeRoot(Path(tmp.name), traced=traced)
        self.addCleanup(root.close)
        root.mint(edition)
        root.write(LEDGER, ledger)
        return root

    def assert_ok(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def exists(self, root: FakeRoot, path: str) -> bool:
        return os.path.lexists(root.base / path.lstrip("/"))


class ServiceTests(SystemCase):
    def with_owners(self, edition: str = "Cinnamon", ledger: str = SEEDED, *, traced: bool = False) -> FakeRoot:
        root = self.new_root(edition, ledger, traced=traced)
        root.install(*self.owners.values())
        self.assertEqual(links_of(root), ALL_LINKS)
        return root

    def helper(self, root: FakeRoot, *args: str) -> None:
        """deb-systemd-helper on the fake root; `enable` and `disable` below stand for systemctl by hand."""
        env = root.env() | {"DPKG_ROOT": str(root.base), "DPKG_MAINTSCRIPT_PACKAGE": "qa"}
        subprocess.run(["deb-systemd-helper", *args], env=env, check=True, capture_output=True)

    def switch_on(self, root: FakeRoot, unit: str) -> None:
        """What `systemctl enable` does: the links, and nothing in deb-systemd-helper's own state."""
        for link in LINKS[unit]:
            path = root.base / "etc/systemd/system" / link
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(f"{UNITS}/{unit}")

    def test_off_on_a_new_system(self) -> None:
        for edition, on in (("Cinnamon", MODEM_LINKS), ("Xfce", {})):
            with self.subTest(edition=edition):
                root = self.with_owners(edition, traced=True)
                root.install(self.v1)
                self.assertEqual(links_of(root), on)
                self.assertEqual(root.read(STATE).splitlines()[-1], "# done")

    def test_1x_units_are_not_touched(self) -> None:
        # The migrations switched them off on a 1.x machine; this person switched cups-browsed on again.
        root = self.with_owners("Xfce", OF_1X)
        for unit in OWNERS:
            self.helper(root, "disable", unit)
        self.switch_on(root, "cups-browsed.service")
        for deb in (self.v1, self.v2):
            root.install(deb)
            self.assertEqual(links_of(root), CUPS_LINK)
            self.assertFalse(self.exists(root, STATE))
        self.assert_ok(root.dpkg("--purge", PACKAGE))
        self.assertEqual(links_of(root), CUPS_LINK)

    def test_no_ledger(self) -> None:
        root = self.with_owners()
        (root.base / LEDGER.lstrip("/")).unlink()
        root.install(self.v1)
        self.assertEqual(links_of(root), ALL_LINKS)

    def test_switched_on_again_stays_on(self) -> None:
        root = self.with_owners()
        root.install(self.v1)
        self.switch_on(root, "cups-browsed.service")
        root.install(self.v2)
        self.assertEqual(links_of(root), MODEM_LINKS | CUPS_LINK)

    def test_owner_update_keeps_it_off(self) -> None:
        root = self.with_owners("Xfce")
        root.install(self.v1)
        root.install(*(owner_deb(self.debs, unit, "2") for unit in OWNERS))
        self.assertEqual(links_of(root), {})

    def test_owner_configured_after_us(self) -> None:
        # One apt run can configure the owner later; its own script then finds the unit switched off.
        root = self.new_root("Xfce")
        self.assert_ok(root.dpkg("--unpack", *map(str, self.owners.values())))
        root.install(self.v1)
        self.assert_ok(root.dpkg("--configure", "-a"))
        self.assertEqual(links_of(root), {})
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(links_of(root), ALL_LINKS)

    def test_missing_unit_is_fine(self) -> None:
        root = self.new_root("Xfce")
        root.install(self.owners["kerneloops.service"])
        result = root.install(self.v1)
        self.assertEqual((links_of(root), result.stderr), ({}, ""))
        self.assertEqual(root.read(STATE), "kerneloops.service\n# done\n")
        # Whoever installs one of the others later wants it.
        root.install(self.owners["cups-browsed.service"])
        root.install(self.v2)
        self.assertEqual(links_of(root), CUPS_LINK)

    def test_off_before_us_stays_off(self) -> None:
        root = self.with_owners()
        self.helper(root, "disable", "cups-browsed.service")
        before = links_of(root)
        root.install(self.v1)
        self.assertEqual(root.read(STATE), "kerneloops.service\nfwupd-refresh.timer\n# done\n")
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(links_of(root), before)

    def test_removed(self) -> None:
        for edition in ("Cinnamon", "Xfce"):
            for option in ("--remove", "--purge"):
                with self.subTest(edition=edition, option=option):
                    root = self.with_owners(edition, traced=(edition, option) == ("Xfce", "--purge"))
                    before = root.leftovers()
                    root.install(self.v1)
                    result = root.dpkg(option, PACKAGE)
                    self.assert_ok(result)
                    self.assertEqual((links_of(root), result.stderr), (ALL_LINKS, ""))
                    self.assertEqual(root.leftovers(), before)

    def test_removed_after_an_owner(self) -> None:
        # The owner went first: nothing to switch on, and no error; when it comes back its unit is on, as Ubuntu has it.
        root = self.with_owners()
        root.install(self.v1)
        self.assert_ok(root.dpkg("--remove", "cups-browsed"))
        result = root.dpkg("--remove", PACKAGE)
        self.assert_ok(result)
        others = {link: target for link, target in ALL_LINKS.items() if link not in CUPS_LINK}
        self.assertEqual((links_of(root), result.stderr), (others, ""))
        root.install(self.owners["cups-browsed.service"])
        self.assertEqual(links_of(root), ALL_LINKS)

    def test_removed_then_installed_again(self) -> None:
        root = self.with_owners("Xfce")
        for _ in range(2):
            root.install(self.v1)
            self.assertEqual(links_of(root), {})
            self.assert_ok(root.dpkg("--remove", PACKAGE))
            self.assertEqual(links_of(root), ALL_LINKS)

    def test_removed_with_a_choice(self) -> None:
        # A unit that the person switched on again stays on, a masked one masked, and nothing of ours is left.
        root = self.with_owners("Xfce")
        before = root.leftovers()
        root.install(self.v1)
        self.switch_on(root, "cups-browsed.service")
        self.assert_ok(root.dpkg("--remove", PACKAGE))
        self.assertEqual(links_of(root), ALL_LINKS)
        self.assertEqual(root.leftovers(), before)

    def removed_with_failing_systemctl(self, *, masked: bool) -> tuple[subprocess.CompletedProcess[str], FakeRoot]:
        """The removal on a root that has a systemctl, which refuses every `preset`, as it does for a masked unit."""
        root = self.new_root()
        root.install(self.owners["kerneloops.service"])
        root.install(self.v1)
        if masked:
            (root.base / "etc/systemd/system/kerneloops.service").symlink_to("/dev/null")
        root.write("/usr/bin/systemctl", "", 0o755)  # deb-systemd-helper looks for it here, and runs the one in PATH
        folder = tempfile.TemporaryDirectory(prefix="caramos-system-systemctl-")
        self.addCleanup(folder.cleanup)
        program = Path(folder.name, "systemctl")
        program.write_text('#!/bin/sh\necho "refused: $*" >&2\nexit 1\n', encoding="utf-8")
        program.chmod(0o755)
        with mock.patch.object(harness, "PATH", f"{folder.name}:{harness.PATH}"):
            result = root.dpkg("--remove", PACKAGE)
        self.assert_ok(result)
        self.assertFalse(self.exists(root, STATE))
        return result, root

    def test_removed_with_a_masked_unit(self) -> None:
        result, root = self.removed_with_failing_systemctl(masked=True)
        self.assertEqual((links_of(root), result.stderr), (MASK, ""))
        self.assertNotIn("units:", result.stdout)

    def test_removal_says_what_failed(self) -> None:
        result, _ = self.removed_with_failing_systemctl(masked=False)
        self.assertRegex(result.stderr, r"refused: .*\bpreset kerneloops\.service\n")
        self.assertIn("units: deb-systemd-helper enable kerneloops.service failed\n", result.stdout)

    def sweep(self, start: FakeRoot, call: tuple[str, ...], then: tuple[tuple[str, ...], ...]) -> list[Cut]:
        """The call killed before each command that changes a file, each time on a copy of `start`, and what the calls
        of `then` make of it. The copies are independent, so a few run at a time."""
        folder = tempfile.TemporaryDirectory(prefix="caramos-system-sweep-")
        self.addCleanup(folder.cleanup)
        workers = harness.pool_workers(4)
        cuts: list[Cut] = []
        with ProcessPoolExecutor(workers) as pool:
            while not cuts or cuts[-1].killed:
                numbers = range(len(cuts) + 1, len(cuts) + workers + 1)
                places = [Path(folder.name, str(number)) for number in numbers]
                cuts += pool.map(cut_at, repeat(start.base), places, repeat(call), numbers, repeat(then))
        killed = [cut for cut in cuts if cut.killed]
        self.assertEqual(cuts[: len(killed)], killed, "a call that ends by itself before one that is killed")
        for cut in cuts[len(killed) :]:
            self.assertEqual(cut.problems, "", f"not killed at {cut.number}")
        return killed

    def test_killed_while_switching_off(self) -> None:
        start = self.with_owners("Xfce")
        install = ("--install", str(self.f1))
        with self.subTest(then="purge"):
            cuts = self.sweep(start, install, (("--purge", PACKAGE),))
            for cut in cuts:
                self.assertEqual((cut.problems, cut.links, cut.left), ("", ALL_LINKS, []), f"killed at {cut.number}")
            # One name after the other, and the last line.
            self.assertGreater(len(cuts), len(OWNERS))
        with self.subTest(then="configure"):
            # Killed before the unpack is done, there is nothing to configure: the install comes again.
            for cut in self.sweep(start, install, (("--configure", "-a"), install)):
                self.assertEqual((cut.problems, cut.links), ("", {}), f"killed at {cut.number}")
                self.assertEqual(cut.state, [*OWNERS, "# done"], f"killed at {cut.number}")

    def test_killed_inside_disable(self) -> None:
        # deb-systemd-helper takes the links out one by one: cut after the first, was-enabled says no although the
        # other one still starts the unit. Its name in the state file says that it goes on.
        root = self.with_owners("Xfce")
        (root.base / "etc/systemd/system/multi-user.target.wants/ModemManager.service").unlink()
        root.write(STATE, "ModemManager.service\n")
        root.install(self.v1)
        self.assertEqual(links_of(root), {})

    def test_killed_while_removed(self) -> None:
        start = self.with_owners("Xfce")
        start.install(self.f1)
        cuts = self.sweep(start, ("--remove", PACKAGE), (("--purge", PACKAGE),))
        for cut in cuts:
            self.assertEqual((cut.problems, cut.links, cut.left), ("", ALL_LINKS, []), f"killed at {cut.number}")
        self.assertGreater(len(cuts), len(OWNERS))

    def test_killed_while_removed_then_installed(self) -> None:
        # Until the list is gone the removal is not done, and an install brings back what was before it. After that it
        # is an install like the first one.
        def as_new(start: FakeRoot) -> None:
            start.install(self.f1)

        def install_was_cut(start: FakeRoot) -> None:
            start.install(self.f1)
            for unit in ("fwupd-refresh.timer", "ModemManager.service"):
                self.helper(start, "purge", unit)
                self.helper(start, "enable", unit)
            start.write(STATE, "cups-browsed.service\nkerneloops.service\n")

        def with_choices(start: FakeRoot) -> None:
            # Switched on again, masked, and a unit whose package came after ours.
            self.assert_ok(start.dpkg("--purge", "modemmanager"))
            start.install(self.f1)
            start.install(self.owners["ModemManager.service"])
            self.switch_on(start, "cups-browsed.service")
            (start.base / "etc/systemd/system/kerneloops.service").symlink_to("/dev/null")

        choices = CUPS_LINK | MODEM_LINKS | MASK
        for prepare, kept, new in ((as_new, {}, {}), (install_was_cut, {}, {}), (with_choices, choices, MASK)):
            with self.subTest(prepare.__name__):
                start = self.with_owners("Xfce")
                prepare(start)
                before = links_of(start)
                if prepare is not install_was_cut:
                    self.assertEqual(before, kept)
                cuts = self.sweep(start, ("--remove", PACKAGE), (("--install", str(self.f1)),))
                for cut in cuts:
                    expected = kept if cut.listed else new
                    self.assertEqual((cut.problems, cut.links), ("", expected), f"killed at {cut.number}")
                    self.assertEqual(cut.state[-1], "# done", f"killed at {cut.number}")
                    self.assertEqual([line for line in cut.state if line.startswith("#")], ["# done"])
                self.assertGreater(sum(cut.listed for cut in cuts), len(OWNERS))


class ZramTests(SystemCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.mint = (PAYLOAD / COPY.lstrip("/")).read_bytes().decode()
        cls.caramos = text_of_1x()
        cls.next = cls.mint.replace("4GiB", "8GiB")
        cls.owner_1, cls.owner_2 = (
            make_deb(cls.debs, "systemd-zram-generator", {CONF: text}, version=version)
            for version, text in (("1", cls.mint), ("2", cls.next))
        )

    def zram_root(self, content: str | None, *, traced: bool = False) -> FakeRoot:
        """A machine whose zram-generator.conf has this content; None: it was deleted."""
        root = self.new_root(traced=traced)
        root.install(self.owner_1)
        if content is None:
            (root.base / CONF.lstrip("/")).unlink()
        elif content != self.mint:
            root.write(CONF, content)
        return root

    def in_force(self, root: FakeRoot) -> tuple[int, int] | None:
        """(size in MB, priority) of the swap that zram-generator makes with this root's settings; None: no swap."""
        if not GENERATOR.exists():
            missing = f"{GENERATOR} is missing: install systemd-zram-generator"
            if os.environ.get("CI"):
                self.fail(f"{missing}: whether a person's zram settings count (TC-MS-18) must be tested in CI")
            self.skipTest(missing)
        # In a test root the generator reads proc/ there, loads no module and starts nothing: it writes unit files.
        root.write("/proc/meminfo", f"MemTotal: {RAM_MB * 1024} kB\n")
        root.write("/proc/cpuinfo", "")
        root.write("/proc/cmdline", "")
        with tempfile.TemporaryDirectory(prefix="caramos-zram-units-") as folder:
            result = subprocess.run(
                [str(GENERATOR), folder, folder, folder],
                env=root.env() | {"ZRAM_GENERATOR_ROOT": str(root.base)},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assert_ok(result)
            swap = Path(folder, "dev-zram0.swap")
            created = CREATED_RE.search(result.stdout + result.stderr)
            self.assertEqual(swap.exists(), created is not None, result.stdout + result.stderr)
            if created is None:
                return None
            return int(created[1]), int(re.search(r"^Priority=(\d+)$", swap.read_text(encoding="utf-8"), re.M)[1])

    def test_files(self) -> None:
        self.assertEqual(sha256(text_of_1x().encode()), ZRAM_SHA256)
        self.assertEqual(sha256((PAYLOAD / EARLYOOM.lstrip("/")).read_bytes()), EARLYOOM_SHA256)

    def test_ms18_zram(self) -> None:
        root = self.zram_root(self.caramos, traced=True)
        f1 = failpoints(self.v1, self.debs)
        self.assertNotEqual(root.dpkg("--install", str(f1), fail_at="postinst").returncode, 0)
        # CaramOS's values are in force from the drop-in before the owner's file goes back.
        self.assertIn(self.caramos, root.read(DROPIN))
        self.assertEqual(root.read(CONF), self.caramos)
        result = root.dpkg("--configure", "-a")
        self.assert_ok(result)
        self.assertIn(PUT_BACK, result.stdout)
        self.assertNotIn(LEFT_OUT, result.stdout)
        self.assertEqual(hashlib.md5(root.read(CONF).encode()).hexdigest(), MINT_MD5)
        # Nobody is asked: dpkg has no terminal here and would fail.
        root.install(self.owner_2)
        self.assertEqual(root.read(CONF), self.next)
        self.assertFalse(self.exists(root, f"{CONF}.dpkg-dist"))

    def test_link_to_dev_null(self) -> None:
        for name, content, linked in (
            ("caramos", self.caramos, False),
            ("mint", self.mint, False),
            ("own", OWN_512, True),
            ("deleted", None, True),
        ):
            with self.subTest(name):
                root = self.zram_root(content, traced=name == "own")
                result = root.install(self.v1)
                self.assertEqual(self.exists(root, LINK), linked)
                self.assertEqual(result.stdout.count(LEFT_OUT), int(linked))
                self.assertEqual(result.stdout.count(KEPT), int(name == "own"))
                if linked:
                    self.assertEqual(os.readlink(root.base / LINK.lstrip("/")), "/dev/null")
                # Said once, and not touched again.
                result = root.install(self.v2)
                self.assertNotIn(LEFT_OUT, result.stdout)
                self.assertEqual(self.exists(root, LINK), linked)
                self.assert_ok(root.dpkg("--remove", PACKAGE))
                self.assertFalse(self.exists(root, ADMIN))
                self.assertEqual(root.read(CONF) if content else None, content if name == "own" else content and self.mint)

    def test_edited_later(self) -> None:
        root = self.zram_root(self.mint)
        root.install(self.v1)
        root.write(CONF, OWN_512)
        self.assertIn(LEFT_OUT, root.install(self.v2).stdout)
        self.assertEqual(os.readlink(root.base / LINK.lstrip("/")), "/dev/null")

    def test_caramos_file_that_cannot_go_back(self) -> None:
        # No reference copy of the owner's version: CaramOS's text stays in the main file, and is nobody's own setting.
        root = self.new_root()
        root.install(self.owner_2)
        root.write(CONF, self.caramos)
        result = root.install(self.v1)
        self.assertIn(f"original: no copy of {CONF} matches", result.stdout)
        self.assertEqual((root.read(CONF), self.exists(root, LINK)), (self.caramos, False))

    def test_what_a_person_put_there_stays(self) -> None:
        # A file or a link of the administrator's with the drop-in's name already takes it out, and is theirs at the
        # removal too.
        for name in ("file", "link"):
            with self.subTest(name):
                root = self.zram_root(OWN_512)
                if name == "link":
                    root.write("/srv/lab-zram.conf", OWN_512)
                    link = root.base / LINK.lstrip("/")
                    link.parent.mkdir()
                    link.symlink_to("/srv/lab-zram.conf")
                else:
                    root.write(LINK, OWN_512)
                self.assertNotIn(LEFT_OUT, root.install(self.v1).stdout)
                self.assert_ok(root.dpkg("--purge", PACKAGE))
                self.assertEqual(root.read(LINK), OWN_512)
                self.assertEqual((root.base / LINK.lstrip("/")).is_symlink(), name == "link")

    def test_without_the_owner(self) -> None:
        root = self.new_root()
        self.assertNotIn("zram", root.install(self.v1).stdout)
        self.assertFalse(self.exists(root, ADMIN))

    def test_generator_removed(self) -> None:
        # Whoever removed systemd-zram-generator on 1.x has no zram, and our package neither asks for it nor fails. With
        # --remove dpkg keeps their zram-generator.conf, which counts again when the program is back.
        for option in ("--remove", "--purge"):
            with self.subTest(option):
                root = self.zram_root(OWN_512, traced=True)
                self.assert_ok(root.dpkg(option, "systemd-zram-generator"))
                for deb in (self.v1, self.v2):
                    result = root.install(deb)
                    self.assertEqual((result.stderr, self.exists(root, ADMIN)), ("", False))
                    self.assertNotIn(LEFT_OUT, result.stdout)
                self.assertEqual(self.exists(root, CONF), option == "--remove")
                root.install(self.owner_1)
                self.assertEqual(root.install(self.v2).stdout.count(LEFT_OUT), int(option == "--remove"))
                self.assertEqual(self.exists(root, LINK), option == "--remove")
                # The program goes again: the link stays at our update, and goes with our package.
                self.assert_ok(root.dpkg(option, "systemd-zram-generator"))
                root.install(self.v2)
                self.assertEqual(self.exists(root, LINK), option == "--remove")
                result = root.dpkg("--purge", PACKAGE)
                self.assert_ok(result)
                self.assertEqual((result.stderr, self.exists(root, ADMIN)), ("", False))

    def test_own_zram_settings_win(self) -> None:
        half, own = (RAM_MB // 2, 100), (512, 5)
        local = f"{ADMIN}/10-local.conf"
        for name, content, dropin, expected, linked in (
            ("caramos", self.caramos, None, half, False),
            ("mint", self.mint, None, half, False),
            ("switched off", "# no zram here\n", None, None, True),
            ("deleted", None, None, None, True),
            ("own values", OWN_512, None, own, True),
            ("own drop-in", self.mint, OWN_512, own, False),
        ):
            with self.subTest(name):
                root = self.zram_root(content)
                if dropin is not None:
                    root.write(local, dropin)
                for deb in (self.v1, self.v2):
                    root.install(deb)
                    self.assertEqual((self.in_force(root), self.exists(root, LINK)), (expected, linked))
                if linked:
                    # The way back: Ubuntu's file, and the link deleted.
                    (root.base / LINK.lstrip("/")).unlink()
                    root.write(CONF, self.mint)
                    root.install(self.v1)
                    self.assertEqual((self.in_force(root), self.exists(root, LINK)), (half, False))
                self.assert_ok(root.dpkg("--remove", PACKAGE))
                self.assertFalse(self.exists(root, LINK))
                self.assertEqual(self.exists(root, ADMIN), dropin is not None)

    def test_earlyoom_command(self) -> None:
        text = (PAYLOAD / EARLYOOM.lstrip("/")).read_text(encoding="utf-8")
        self.assertEqual(
            [line for line in text.splitlines() if line.startswith("ExecStart=")],
            [
                "ExecStart=",
                "ExecStart=/usr/bin/earlyoom -r 3600 --avoid ^(init|systemd|Xorg|lightdm|cinnamon-sessio|dbus-)",
            ],
        )


class RealPackageTests(unittest.TestCase):
    """The built caramos-settings-common (`make test`), with caramos-ota's own seed."""

    def test_new_machine(self) -> None:
        found = [deb for deb in debs() if deb.name.startswith(f"{PACKAGE}_")]
        self.assertEqual(len(found), 1, found)
        fields = subprocess.run(
            ["dpkg-deb", "-f", str(found[0]), "Depends", "Recommends"], capture_output=True, text=True, check=True
        ).stdout
        # Not Depends: whoever removed one of them on 1.x would get it back.
        self.assertNotRegex(fields, r"(?m)^Depends: .*\b(systemd-zram-generator|earlyoom)\b")
        for program in ("systemd-zram-generator", "earlyoom"):
            self.assertRegex(fields, rf"(?m)^Recommends: .*\b{program}\b")
        tmp = tempfile.TemporaryDirectory(prefix="caramos-system-real-")
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        root = FakeRoot(folder / "root", traced=True)
        self.addCleanup(root.close)
        root.mint("Xfce")
        root.extract(ota_deb())
        # Resolute's systemd-zram-generator 1.2 has no main file, only the program.
        has_conf = SERIES == "noble"
        owner_files = {CONF: (PAYLOAD / COPY.lstrip("/")).read_bytes()} if has_conf else {str(GENERATOR): b""}
        root.install(
            *(owner_deb(folder, unit) for unit in OWNERS), make_deb(folder, "systemd-zram-generator", owner_files)
        )
        if has_conf:
            root.write(CONF, text_of_1x())
        root.install(found[0])
        self.assertEqual(root.read(STATE).splitlines(), [*OWNERS, "# done"])
        # The package's own unit is on (test_input_method); of those that CaramOS switches off, none.
        self.assertEqual([link for link in links_of(root) if os.path.basename(link) in OWNERS], [])
        if has_conf:
            self.assertEqual(hashlib.md5(root.read(CONF).encode()).hexdigest(), MINT_MD5)
        self.assertEqual([os.path.lexists(root.base / path[1:]) for path in (CONF, ADMIN)], [has_conf, False])
        for path in (DROPIN, EARLYOOM):
            self.assertEqual(root.read(path), (PAYLOAD / path.lstrip("/")).read_text(encoding="utf-8"), path)
            self.assertEqual((root.base / path.lstrip("/")).stat().st_mode & 0o7777, 0o644)


if __name__ == "__main__":
    unittest.main()
