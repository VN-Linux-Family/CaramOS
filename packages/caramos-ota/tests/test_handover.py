"""What a 1.x computer needs for the handover to the packages, and whether it may go now (caramos_ota/handover.py,
plan 4b Task 1, design 4.5).

The answers of apt are real: apt 2.8.4 of noble, `apt-get -s install --no-install-recommends --no-remove` on the dpkg
status of both CaramOS 1.5.4 ISOs with the package lists of 23/12/2026, CaramOS's own packages as stand-ins with their
real Depends (plan-4b/apt-runs). Only their Inst lines and errors are copied here. Every command is faked; nothing runs
apt, reads this computer's dpkg or reaches a network.
"""

from __future__ import annotations

import errno
import functools
import importlib
import json
import math
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota import apt, auto_update, diskspace, handover, own_apps, release_packages, rollout
from caramos_ota.release_metadata import PRODUCT_VERSION
from caramos_ota.rollout import Decision
from caramos_ota_update import accounts_file, desktop, handover_step, seed
from caramos_ota_update.registry import NOBODY_LOGGED_IN, discover_migrations, version_le, version_lt
from test_superseded import SEEDED_UP_TO

MIB = diskspace.MIB
RELEASE = "1.7.0.2"
VERSION = "1.7.0.2-0caramos1"
ARTWORK = "1.0-0caramos1"
STEP_ID = "20270105100000_hand_over_to_packages"
WITH_THIS_RELEASE = ("caramos-branding", "caramos-desktop-cinnamon", "caramos-desktop-xfce",
                     "caramos-settings-cinnamon", "caramos-settings-common", "caramos-settings-xfce")
UNMET = "The following packages have unmet dependencies:\n"
HELD_BROKEN = "E: Unable to correct problems, you have held broken packages.\n"


def inst(name: str, version: str, label: str = "localhost [all]") -> str:
    return f"Inst {name} ({version} {label})"


def ours(edition: str, version: str = VERSION) -> list[str]:
    """The Inst lines of CaramOS's own packages, in apt's order."""

    return [inst("caramos-artwork", ARTWORK), inst("caramos-settings-common", version),
            inst("caramos-branding", version), inst(f"caramos-settings-{edition}", version)]


MINT = "linuxmint:22.3/zena [all]"
MINT_META = "2025.12.15+mint22.3"
NOBLE = "Ubuntu:24.04/noble [all]"
WHISKER = inst("xfce4-whiskermenu-plugin", "2.8.3-1build2", "Ubuntu:24.04/noble [amd64]")
# (exit code, stdout, stderr) of the simulation with the metapackage and of the one without it.
RUNS: dict[str, dict[str, tuple[int, str, str]]] = {
    # removed before: mint-meta-cinnamon bulky
    "cinnamon-without-bulky": {
        "with-meta": (0, "\n".join([inst("bulky", "4.2", MINT), inst("mint-meta-cinnamon", MINT_META, MINT),
                                    *ours("cinnamon"), inst("caramos-desktop-cinnamon", VERSION)]), ""),
        "no-meta": (0, "\n".join(ours("cinnamon")), ""),
    },
    # removed before: gnome-calendar
    "cinnamon-without-gnome-calendar": {
        "with-meta": (0, "\n".join([*ours("cinnamon"), inst("caramos-desktop-cinnamon", VERSION)]), ""),
        "no-meta": (0, "\n".join(ours("cinnamon")), ""),
    },
    # removed before: mint-meta-cinnamon mint-meta-core mintbackup
    "cinnamon-without-mintbackup": {
        "with-meta": (0, "\n".join([inst("mintbackup", "2.4.7", MINT), inst("mint-meta-core", MINT_META, MINT),
                                    inst("mint-meta-cinnamon", MINT_META, MINT), *ours("cinnamon"),
                                    inst("caramos-desktop-cinnamon", VERSION)]), ""),
        "no-meta": (0, "\n".join(ours("cinnamon")), ""),
    },
    # removed before: mint-meta-xfce mugshot
    "xfce-without-mugshot": {
        "with-meta": (0, "\n".join([inst("mugshot", "0.4.3-1", NOBLE), inst("mint-meta-xfce", MINT_META, MINT),
                                    *ours("xfce"), inst("caramos-desktop-xfce", VERSION)]), ""),
        "no-meta": (0, "\n".join(ours("xfce")), ""),
    },
    # removed before: mint-meta-xfce xfce4-whiskermenu-plugin
    "xfce-without-xfce4-whiskermenu-plugin": {
        "with-meta": (0, "\n".join([WHISKER, inst("mint-meta-xfce", MINT_META, MINT), *ours("xfce"),
                                    inst("caramos-desktop-xfce", VERSION)]), ""),
        "no-meta": (0, "\n".join([WHISKER, *ours("xfce")]), ""),
    },
    # removed before: mint-meta-xfce xfce4-whiskermenu-plugin, then `apt-mark hold xfce4-whiskermenu-plugin`
    "xfce-without-xfce4-whiskermenu-plugin-and-locked": {
        "with-meta": (100, UNMET + " caramos-settings-xfce : Depends: xfce4-whiskermenu-plugin but it is not going to"
                      " be installed\n mint-meta-xfce : Depends: xfce4-whiskermenu-plugin but it is not going to be"
                      " installed\n", HELD_BROKEN),
        "no-meta": (100, UNMET + " caramos-settings-xfce : Depends: xfce4-whiskermenu-plugin but it is not going to be"
                    " installed\n", HELD_BROKEN),
    },
}

OS_RELEASE = 'NAME="Linux Mint"\nVERSION="22.3 (Zena)"\nID=linuxmint\nID_LIKE="ubuntu debian"\n' \
             'VERSION_CODENAME=zena\nUBUNTU_CODENAME={codename}\n'
MINT_INFO = 'RELEASE=22.3\nCODENAME=zena\nEDITION="{edition}"\nDESCRIPTION="Linux Mint 22.3 Zena"\n'
PPA_LINE = "deb [signed-by=/usr/share/keyrings/caramos-archive-keyring.gpg] " \
           "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu noble main\n"
TEST_PPA_LINE = PPA_LINE.replace("/caram-os/", "/caram-os-test/")


def release_list(artwork: str | None = ARTWORK) -> release_packages.ReleasePackages:
    versions = {"fcitx5": "5.1.7-1build3+caramos2"}
    if artwork:
        versions["caramos-artwork"] = artwork
    return release_packages.ReleasePackages(frozenset(WITH_THIS_RELEASE), versions, {}, "1.7.0")


@functools.lru_cache(maxsize=None)
def newer(left: str, right: str) -> bool:
    return subprocess.run(["dpkg", "--compare-versions", left, "gt", right], check=False).returncode == 0


class Computer:
    """A 1.x computer of one edition: its files under a private root, dpkg, apt and the rollout row faked.

    apt answers the simulations of `run` (a key of RUNS, or a function of the specs and the whole command); a run with
    --allow-change-held-packages that names xfce4-whiskermenu-plugin is answered as without the lock."""

    def __init__(self, tmp: Path, edition: str = "cinnamon", *, run: object = "cinnamon-without-gnome-calendar",
                 engine: str = VERSION) -> None:
        self.root = tmp / "root"
        self.edition = edition
        self.write("etc/os-release", OS_RELEASE.format(codename="noble"))
        self.write("etc/linuxmint/info", MINT_INFO.format(edition=edition.capitalize()))
        self.write("etc/apt/sources.list.d/caramos.list", PPA_LINE)
        self.dpkg: dict[str, tuple[str, str]] = {"caramos-ota": ("ii", engine),
                                                 f"mint-info-{edition}": ("ii", "2025.12.15")}
        self.held: set[str] = set()
        self.candidates: dict[str, str] = {}
        self.ppa = {"caramos-artwork": ARTWORK, "caramos-settings-common": VERSION, "caramos-branding": VERSION,
                    f"caramos-settings-{edition}": VERSION, f"caramos-desktop-{edition}": VERSION}
        self.packages = release_list()
        self.run = run
        self.records = ""
        self.unpacked: dict[str, str] = {}             # name → dpkg's Installed-Size
        self.decide = mock.Mock(return_value=Decision(True))
        self.shortages: list[diskspace.Shortage] = []
        self.full = ""                                 # what nearly_full() says; apt answers nothing then
        self.boot_read_only = False
        self.boot_without_links = False
        self.dpkg_cannot_tell: set[str] = set()
        self.commands: list[list[str]] = []
        self.logged: list[str] = []
        self.step = SimpleNamespace(migration_id=STEP_ID, module_path=self.write(
            f"steps/{STEP_ID}/migration.py", f'HANDOVER_RELEASE = "{RELEASE}"\n\n\ndef run(context):\n    pass\n'))

    def write(self, path: str, text: str) -> Path:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    # The commands -------------------------------------------------------------------------------------------------

    def command(self, args: list[str], *, capture: bool = False, allow_fail: bool = False,
                env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        args = list(args)
        self.commands.append(args)
        code, out, err = self.answer(args)
        if code and not allow_fail:
            raise subprocess.CalledProcessError(code, args, out, err)
        return subprocess.CompletedProcess(args, code, out, err)

    def answer(self, args: list[str]) -> tuple[int, str, str]:
        if args[:2] == ["dpkg", "--compare-versions"]:
            return (0 if newer(args[2], args[4]) else 1), "", ""
        if args[0] == "dpkg-query":
            return self.query(args)
        if self.full and args[0].startswith("apt"):
            return 100, "", APT_ON_A_FULL_DRIVE
        if args[:2] == ["apt-mark", "showhold"]:
            return 0, "".join(f"{name}\n" for name in sorted(self.held)), ""
        if args[:2] == ["apt-cache", "policy"]:
            name = args[2]
            installed = self.dpkg.get(name, ("", "(none)"))[1]
            return 0, f"{name}:\n  Installed: {installed}\n  Candidate: {self.candidates.get(name, '(none)')}\n", ""
        if args[:2] == ["apt-cache", "show"]:
            return 0, self.records, ""
        if args[0] == "apt-get" and "-s" in args:
            specs = args[args.index("--") + 1:]
            if callable(self.run):
                return self.run(specs, args)
            run = self.run
            if "--allow-change-held-packages" in args and any(spec.startswith("xfce4-whiskermenu-plugin=")
                                                               for spec in specs):
                run = run.replace("-and-locked", "")
            meta = any(spec.startswith("caramos-desktop-") for spec in specs)
            return RUNS[run]["with-meta" if meta else "no-meta"]
        raise AssertionError(f"unexpected command {args}")

    def query(self, args: list[str]) -> tuple[int, str, str]:
        form = next(arg for arg in args if arg.startswith("-f"))[3:] if any(a.startswith("-f=") for a in args) \
            else args[args.index("-f") + 1]
        names = [arg for arg in args[1:] if not arg.startswith("-") and arg != form]
        if self.dpkg_cannot_tell & set(names):
            return 2, "", "dpkg-query: error: parsing file '/var/lib/dpkg/status'\n"
        out, missing = "", False
        for name in names:
            if name not in self.dpkg:
                missing = True
                continue
            status, version = self.dpkg[name]
            out += (form.replace("${binary:Package}", name).replace("${db:Status-Abbrev}", status)
                    .replace("${db:Status-Status}", "installed" if status.startswith("ii") else "unpacked")
                    .replace("${Version}", version).replace("${Installed-Size}", self.unpacked.get(name, ""))
                    .replace("\\n", "\n"))
        return (1 if missing else 0), out, ("dpkg-query: no packages found\n" if missing else "")

    # The run ------------------------------------------------------------------------------------------------------

    def patches(self) -> list[object]:
        root = self.root
        ppa = lambda names: {name: self.ppa[name] for name in sorted(set(names)) if name in self.ppa}  # noqa: E731
        return [
            mock.patch.object(own_apps, "run_command", self.command),
            mock.patch.object(apt, "run_command", self.command),
            mock.patch.object(handover, "run_command", self.command),
            mock.patch.object(own_apps, "ppa_candidates", ppa),
            mock.patch.object(release_packages, "load", lambda path=None: self.packages),
            mock.patch.object(rollout, "decide", self.decide),
            mock.patch.object(handover, "edition", functools.partial(handover.edition, root=root)),
            mock.patch.object(handover, "source_state", functools.partial(handover.source_state, root=root)),
            mock.patch.object(handover, "begun", functools.partial(handover.begun, root=root)),
            mock.patch.object(handover, "boot_read_only", lambda root=root: self.boot_read_only),
            mock.patch.object(handover, "boot_without_links", lambda root=root: self.boot_without_links),
            mock.patch.object(handover, "room", lambda installs, **_: list(self.shortages)),
            mock.patch.object(handover, "nearly_full", lambda: self.full),
            mock.patch.object(handover, "log_info", self.logged.append),
            mock.patch.object(handover, "log_warn", self.logged.append),
            mock.patch.object(own_apps, "log_info", self.logged.append),
            mock.patch.object(own_apps, "log_warn", self.logged.append),
        ]

    def call(self, function: object, *args: object, **kwargs: object) -> object:
        patches = self.patches()
        for patch in patches:
            patch.start()
        try:
            return function(*args, **kwargs)
        finally:
            for patch in reversed(patches):
                patch.stop()

    def check(self, *, manual: bool = False) -> object:
        return self.call(handover.check, self.step, manual=manual)

    def choose(self) -> object:
        return self.call(handover.choose_set, RELEASE, self.edition)

    def simulations(self) -> list[list[str]]:
        return [args for args in self.commands if args[0] == "apt-get"]

    def log(self) -> str:
        return "\n".join(self.logged)


def plain(edition: str, version: str = VERSION) -> tuple[str, ...]:
    """What apt is asked for without the metapackage: every other package of the set by name."""

    return (f"caramos-settings-common={version}", f"caramos-settings-{edition}={version}",
            f"caramos-branding={version}", f"caramos-artwork={ARTWORK}")


def with_meta(edition: str, version: str = VERSION) -> tuple[str, ...]:
    return (f"caramos-desktop-{edition}={version}", *plain(edition, version))


# apt 2.8.3 on a full drive, measured: apt-cache too has to write its cache first, and ends with 100.
APT_ON_A_FULL_DRIVE = ("E: Write error - write (28: No space left on device)\n"
                       "E: The package lists or status file could not be parsed or opened.\n")


class HandoverTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-handover-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.count = 0

    def computer(self, edition: str = "cinnamon", **kwargs: object) -> Computer:
        self.count += 1
        folder = self.tmp / f"computer{self.count}"
        folder.mkdir()
        return Computer(folder, edition, **kwargs)


def number_problem(release: str, product: str) -> str:
    """What is wrong with HANDOVER_RELEASE in a caramos-ota of the version `product`; "" when nothing is.

    Below 1.7.0 the step is a draft that no release carries yet. From 1.7.0 on it goes out with the next release, to
    every computer that the row of HANDOVER_RELEASE lets go: a number that is not out yet has no row, and a release
    without a row is for everybody."""

    if not re.fullmatch(r"[0-9]+(\.[0-9]+){3}", release):
        return f"HANDOVER_RELEASE {release} has not four parts: the handover goes out with a release of its own"
    if version_le(release, "1.7.0"):
        return f"HANDOVER_RELEASE {release} is not after 1.7.0, which hands nobody over"
    if version_le("1.7.0", product) and version_lt(product, release):
        return (f"HANDOVER_RELEASE {release} is above this caramos-ota ({product}): the step comes with the release "
                "whose number it names (docs/release-process.md, step 3)")
    return ""


class StepOfThisReleaseTests(unittest.TestCase):
    """The handover's migration in the real registry (plan 4b Task 14)."""

    def setUp(self) -> None:
        self.catalog = discover_migrations()
        self.step, = [item for item in self.catalog if item.migration_id.endswith(handover.STEP)]

    def test_the_number(self) -> None:
        self.assertEqual("", number_problem(handover.release_of_step(self.step), PRODUCT_VERSION))
        for release, product, right in (
                ("1.7.0.1", "1.6.0", True), ("1.7.0.1", "1.6.0.1", True), ("1.7.0.1", "1.7.0", False),
                ("1.7.0.1", "1.7.0.1", True), ("1.7.0.1", "1.7.0.2", True), ("1.7.0.3", "1.7.0.2", False),
                ("1.7.0", "1.7.0", False), ("1.7.1", "1.7.1", False), ("1.6.0.2", "1.7.0.1", False),
                ("1.7.0.1~test3", "1.7.0.1", False)):
            with self.subTest(release=release, product=product):
                self.assertEqual(right, not number_problem(release, product))

    def test_a_release_with_the_step_is_connected(self) -> None:
        """Without an address every decision is "go": the step would hand over every computer at once."""

        self.assertTrue(rollout.URL, f"{self.step.migration_id} is in the registry and rollout.URL is empty")

    def test_it_is_never_offered_on_packages(self) -> None:
        """Neither on a system built from the packages (its ledger is seeded) nor once the handover is done."""

        def seeded(root: Path) -> None:
            seed.seed_ledger(root=root, product_version="1.7.0", by="caramos-settings-common",
                             descriptors=[item for item in self.catalog if item is not self.step], now="2027-01-04")

        def handed_over(root: Path) -> None:
            accounts_file.write_done(root, release="1.7.0.1", now="2027-01-05T10:00:00+07:00")

        for computer, offered in ((None, True), (seeded, False), (handed_over, False)):
            with self.subTest(computer=getattr(computer, "__name__", "1.x")), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                if computer:
                    computer(root)
                with mock.patch.object(seed, "runs_on_packages",
                                       functools.partial(seed.runs_on_packages, root=root)):
                    for edition in ("cinnamon", "xfce"):
                        self.assertEqual(offered, desktop.applies_here(self.step, edition))

    def test_what_it_is(self) -> None:
        """It comes after every migration of 1.7.0, for both editions, when nobody is logged in; it hands over with its
        own number."""

        self.assertEqual("caramos-settings-common", self.step.superseded_by)
        self.assertEqual(((), ()), (tuple(self.step.desktops), tuple(self.step.if_installed)))
        self.assertEqual(NOBODY_LOGGED_IN, self.step.unattended)
        self.assertLess(SEEDED_UP_TO, self.step.migration_id)
        module = importlib.import_module(f"caramos_ota_update.migrations.{self.step.migration_id}.migration")
        context = object()
        with mock.patch.object(handover_step, "run") as run:
            module.run(context)
        run.assert_called_once_with(context, handover.release_of_step(self.step))
        self.assertEqual(module.HANDOVER_RELEASE, handover.release_of_step(self.step))

    def test_what_people_read(self) -> None:
        """Both languages: without release_notes_en an English computer would show the Vietnamese summary."""

        for vietnamese, english in ((self.step.title, self.step.title_en), (self.step.summary, self.step.summary_en),
                                    (self.step.size, self.step.size_en),
                                    (self.step.release_notes_vi, self.step.release_notes_en)):
            self.assertTrue(vietnamese and english)
            self.assertNotEqual(vietnamese, english)
        self.assertEqual(len(self.step.release_notes_vi), len(self.step.release_notes_en))
        self.assertRegex(self.step.size, r"^[^()]+ \(khoảng [0-9]+ MB\)$")


class ReleaseTests(HandoverTestCase):
    def test_the_step_in_a_plan_and_its_release(self) -> None:
        computer = self.computer()
        other = SimpleNamespace(migration_id="20270101100000_something_else", module_path=Path("/nonexistent"))
        self.assertIs(computer.step, handover.step_in(SimpleNamespace(migrations=[other, computer.step])))
        self.assertIsNone(handover.step_in(SimpleNamespace(migrations=[other])))
        self.assertEqual(RELEASE, handover.release_of_step(computer.step))

    def test_a_release_that_cannot_be_read_is_an_error(self) -> None:
        computer = self.computer()
        for text in ('HANDOVER_RELEASE = "1.7.x"\n', 'HANDOVER_RELEASE = "1.7.0.2-0caramos1"\n',
                     "HANDOVER_RELEASE = 1702\n", 'HANDOVER_RELEASE = "1.7." + "0.2"\n', "RELEASE = '1.7.0.2'\n",
                     "def run(:\n"):
            computer.step.module_path.write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaises(handover.HandoverError):
                handover.release_of_step(computer.step)
        computer.step.module_path.write_text('HANDOVER_RELEASE = "1.7.0.2~test3"\nraise SystemExit(9)\n',
                                             encoding="utf-8")
        self.assertEqual("1.7.0.2~test3", handover.release_of_step(computer.step), "read, never run")
        computer.step.module_path.unlink()
        with self.assertRaises(handover.HandoverError):
            handover.release_of_step(computer.step)


class EditionTests(HandoverTestCase):
    def edition(self, computer: Computer) -> str:
        return computer.call(handover.edition, root=computer.root)

    def test_edition(self) -> None:
        computer = self.computer()
        computer.dpkg["mint-info-xfce"] = ("ii", "2025.12.15")
        self.assertEqual("cinnamon", self.edition(computer), "both packages: the line decides")

        del computer.dpkg["mint-info-cinnamon"]
        self.assertEqual("xfce", self.edition(computer), "an Xfce computer with Cinnamon added says Cinnamon (H7)")

        computer = self.computer()
        computer.write("etc/linuxmint/info", MINT_INFO.format(edition="MATE"))
        with self.assertRaisesRegex(handover.HandoverError, "MATE"):
            self.edition(computer)

        computer = self.computer("xfce")
        (computer.root / "etc/linuxmint/info").unlink()
        self.assertEqual("xfce", self.edition(computer))
        del computer.dpkg["mint-info-xfce"]
        with self.assertRaises(handover.HandoverError):
            self.edition(computer)

        computer = self.computer()
        computer.write("etc/os-release", OS_RELEASE.format(codename="resolute"))
        with self.assertRaisesRegex(handover.HandoverError, "resolute"):
            self.edition(computer)
        (computer.root / "etc/os-release").unlink()
        with self.assertRaises(handover.HandoverError):
            self.edition(computer)

    def test_spellings_the_edition_guard_accepts(self) -> None:
        for text in ('\ufeffEDITION="Xfce"\n', 'RELEASE=22.3\r\nEDITION="Xfce"\r\n', "EDITION = 'Xfce'\n",
                     "EDITION=XFCE\n", 'EDITION="xfce"\n', 'EDITION=""\nEDITION="Xfce"\n'):
            computer = self.computer()
            del computer.dpkg["mint-info-cinnamon"]
            computer.write("etc/linuxmint/info", text)
            with self.subTest(text=text):
                self.assertEqual("xfce", self.edition(computer))

    def test_os_release_through_its_link(self) -> None:
        computer = self.computer()
        (computer.root / "etc/os-release").unlink()
        computer.write("usr/lib/os-release", OS_RELEASE.format(codename="noble"))
        (computer.root / "etc/os-release").symlink_to("/usr/lib/os-release")
        self.assertEqual("cinnamon", self.edition(computer), "an absolute link is followed inside the root")


class SourceTests(HandoverTestCase):
    def state(self, files: dict[str, str]) -> str:
        computer = self.computer()
        (computer.root / "etc/apt/sources.list.d/caramos.list").unlink()
        for name, text in files.items():
            computer.write(name, text)
        return handover.source_state(root=computer.root)

    def test_source_state(self) -> None:
        sources = "Types: deb\nURIs: https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu\n" \
                  "Suites: noble\nComponents: main\n"
        listing = "etc/apt/sources.list.d/caramos.list"
        stanza = "etc/apt/sources.list.d/caramos.sources"
        self.assertEqual("on", self.state({listing: PPA_LINE}))
        self.assertEqual("on", self.state({stanza: sources}))
        self.assertEqual("on", self.state({"etc/apt/sources.list": PPA_LINE}))
        self.assertEqual("off", self.state({stanza: sources + "Enabled: no\n"}))
        self.assertEqual("off", self.state({stanza: sources + "Enabled: false\n"}))
        self.assertEqual("off", self.state({listing: "#deb " + PPA_LINE[4:]}))
        self.assertEqual("off", self.state({listing: "# " + PPA_LINE}))
        self.assertEqual("off", self.state({stanza + ".disabled": sources}))
        self.assertEqual("off", self.state({listing + ".save": PPA_LINE}))
        self.assertEqual("missing", self.state({}))
        self.assertEqual("missing", self.state({"etc/apt/sources.list.d/caramos-test.list": TEST_PPA_LINE}))
        self.assertEqual("missing", self.state({stanza: sources.replace("/caram-os/", "/caram-os-test/")}))
        self.assertEqual("on", self.state({stanza: sources + "Enabled: no\n\n" + sources,
                                           "etc/apt/sources.list.d/caramos-test.list": TEST_PPA_LINE,
                                           listing + ".disabled": PPA_LINE}))
        self.assertEqual("on", self.state({listing: "#deb " + PPA_LINE[4:] + PPA_LINE}))
        self.assertEqual("on", self.state({listing: PPA_LINE.replace("/ubuntu noble", " noble")}),
                         "the address followed by a space")

    def test_a_trial_version_takes_the_test_ppa_for_its_source(self) -> None:
        """A trial version of 2.0 reads the test PPA (series/README.md): its Update Center said "the update source is
        turned off" each time nothing new was there, and the button to turn it on could not."""

        sources = "Types: deb\nURIs: https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu\n" \
                  "Suites: resolute\nComponents: main\n"
        stanza = "etc/apt/sources.list.d/caramos-ppa.sources"
        trial = "usr/share/caramos-ota/trial"
        self.assertEqual("missing", self.state({stanza: sources}), "no trial version: the test PPA is not the source")
        self.assertEqual("on", self.state({stanza: sources, trial: "2.0.0~test2\n"}))
        self.assertEqual("off", self.state({stanza: sources + "Enabled: no\n", trial: "2.0.0~test2\n"}))
        self.assertEqual("on", self.state({"etc/apt/sources.list.d/caramos-test.list": TEST_PPA_LINE, trial: "2.0.0~test2"}))
        self.assertEqual("on", self.state({stanza: sources.replace("/caram-os-test/", "/caram-os/"), trial: "2.0.0~test2"}),
                         "the last test build brings the PPA back")
        self.assertEqual("missing", self.state({stanza: sources.replace("/caram-os-test/", "/caram-os-testing/"),
                                                trial: "2.0.0~test2"}), "another archive whose name begins the same")
        self.assertEqual("missing", self.state({stanza: sources, trial: "not a number"}))

    def test_stanzas_as_apt_splits_them(self) -> None:
        """apt 2.8.4: only an empty line ends a stanza, a line with a space does not; and apt skips a file whose name
        has other characters than letters, digits, _ . : and -, or begins with a dot."""

        sources = "Types: deb\nURIs: https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu\n" \
                  "Suites: noble\nComponents: main\n"
        stanza = "etc/apt/sources.list.d/caramos.sources"
        self.assertEqual("off", self.state({stanza: sources + " \nEnabled: no\n"}))
        self.assertEqual("off", self.state({stanza: sources + "\t\nEnabled:\n no\n"}))
        self.assertEqual("on", self.state({stanza: sources + "\nTypes: deb\nEnabled: no\n"}))
        self.assertEqual("on", self.state({stanza: sources + "\r\nTypes: deb\r\nEnabled: no\r\n"}))
        self.assertEqual("on", self.state({stanza: sources + "# was\x0cEnabled: no\n"}))
        self.assertEqual("off", self.state({"etc/apt/sources.list.d/caramos (copy).sources": sources}))
        self.assertEqual("off", self.state({"etc/apt/sources.list.d/caramos (copy).list": PPA_LINE}))
        self.assertEqual("on", self.state({"etc/apt/sources.list.d/caramos:ppa.list": PPA_LINE}))
        self.assertEqual("on", self.state({"etc/apt/sources.list.d/:caramos.sources": sources}))
        for name in ("caramos~1.list", "caramos+1.list", ".caramos.list"):
            self.assertEqual("off", self.state({f"etc/apt/sources.list.d/{name}": PPA_LINE}), name)


class VersionTests(HandoverTestCase):
    def test_versions(self) -> None:
        for name, offered in (("caramos-desktop-cinnamon", "1.7.0.1-0caramos1"),
                              ("caramos-desktop-cinnamon", "1.7.0.3-0caramos1"),
                              ("caramos-desktop-cinnamon", None),
                              ("caramos-settings-common", None),
                              ("caramos-artwork", None),
                              ("caramos-artwork", "1.1-0caramos1")):
            computer = self.computer()
            if offered is None:
                del computer.ppa[name]
            else:
                computer.ppa[name] = offered
            with self.subTest(name=name, offered=offered):
                self.assertEqual(handover.Wait("not-published", name), computer.choose())
                self.assertEqual([], computer.simulations(), "nothing is simulated before the versions are right")

    def test_a_held_engine_says_so_when_only_a_newer_one_lists_the_set(self) -> None:
        """"Not ready to download, tries again tomorrow" would be read every day for ever (M4 of the review of #475)."""

        newer_set = {"caramos-settings-common": "1.7.0.3-0caramos1", "caramos-artwork": "1.1-0caramos1"}
        for name, offered in newer_set.items():
            for held, state, candidate, wait in (
                    ({"caramos-ota"}, "hi", "1.7.0.3-0caramos1", handover.Wait("held", "caramos-ota")),
                    (set(), "hi", "1.7.0.3-0caramos1", handover.Wait("held", "caramos-ota")),   # apt-mark failed
                    ({"caramos-ota"}, "hi", VERSION, handover.Wait("not-published", name)),    # unlocking brings nothing
                    (set(), "ii", "1.7.0.3-0caramos1", handover.Wait("not-published", name))):
                with self.subTest(name=name, held=held, state=state, candidate=candidate):
                    computer = self.computer()
                    computer.ppa[name] = offered
                    computer.held, computer.candidates["caramos-ota"] = held, candidate
                    computer.dpkg["caramos-ota"] = (state, VERSION)
                    self.assertEqual(wait, computer.choose())

    def test_an_engine_that_lists_no_artwork(self) -> None:
        computer = self.computer()
        computer.packages = release_list(artwork=None)
        self.assertEqual(handover.Wait("not-published", "caramos-artwork"), computer.choose(),
                         "a caramos-ota that does not list caramos-artwork")

    def test_a_test_build_counts_as_its_release(self) -> None:
        test = "1.7.0.2~test3-0caramos1"
        computer = self.computer(engine=test)
        computer.ppa.update({name: test for name in computer.ppa if name != "caramos-artwork"})

        def run(specs: list[str], args: list[str]) -> tuple[int, str, str]:
            code, out, err = RUNS["cinnamon-without-gnome-calendar"][
                "with-meta" if any(spec.startswith("caramos-desktop-") for spec in specs) else "no-meta"]
            return code, out.replace(VERSION, test), err

        computer.run = run
        chosen = computer.choose()
        self.assertIsInstance(chosen, handover.Set)
        self.assertEqual(with_meta("cinnamon", test), chosen.asked)


class SetTests(HandoverTestCase):
    def test_every_package_by_name(self) -> None:
        """What only a dependency brings in counts as automatically installed. The metapackage goes in last: after a cut
        nothing would need the others, caramos-artwork first of all, and apt autoremove would take them."""

        for edition in ("cinnamon", "xfce"):
            with self.subTest(edition=edition):
                computer = self.computer(edition)
                if edition == "xfce":
                    computer.run = "xfce-without-xfce4-whiskermenu-plugin"
                chosen = computer.choose()
                self.assertEqual(with_meta(edition), chosen.asked)
                ours = {name for name in chosen.installs if name.startswith("caramos-")}
                self.assertEqual({"caramos-artwork", "caramos-branding", "caramos-settings-common",
                                  f"caramos-settings-{edition}", f"caramos-desktop-{edition}"}, ours)
                self.assertLessEqual({f"{name}={chosen.installs[name]}" for name in ours}, set(chosen.asked))
                self.assertEqual([list(with_meta(edition)), list(plain(edition))],
                                 [args[args.index("--") + 1:] for args in computer.simulations()])
                self.assertEqual(tuple(spec.partition("=")[0] for spec in chosen.asked),
                                 handover.set_names(edition, without_meta=False))

    def with_trim(self, specs: list[str], args: list[str]) -> tuple[int, str, str]:
        """apt with caramos-gtk-trim beside the set; self.trim_fails: apt cannot install that one."""

        found = RUNS["xfce-without-mugshot"]["no-meta"]
        if f"{handover.TRIM}=1.0.0" not in specs:
            return found
        return (100, UNMET, HELD_BROKEN) if self.trim_fails else (0, f"{found[1]}\n{inst(handover.TRIM, '1.0.0')}", "")

    def test_what_is_new_on_the_iso_of_xfce_comes_too(self) -> None:
        """The ISO of 1.7.0 installs caramos-gtk-trim by name, for the 2 GB computers of Xfce; 1.6.0's did not have it.
        No package needs it, so whatever keeps it out, the handover goes on without it."""

        spec = f"{handover.TRIM}=1.0.0"

        def computer(edition: str = "xfce") -> Computer:
            made = self.computer(edition)
            self.trim_fails = False
            if edition == "xfce":
                made.run = self.with_trim
            made.ppa[handover.TRIM] = "1.0.0"
            made.packages = release_packages.ReleasePackages(
                made.packages.with_this_release, {**made.packages.versions, handover.TRIM: "1.0.0"}, {}, "1.7.0")
            return made

        chosen = computer().choose()
        self.assertEqual((*with_meta("xfce"), spec), chosen.asked)
        self.assertEqual("1.0.0", chosen.installs[handover.TRIM])
        self.assertNotIn(handover.TRIM, " ".join(computer("cinnamon").choose().asked))
        for case in ("not on the PPA", "not listed", "a newer one than listed", "held", "there already",
                     "apt cannot install it"):
            with self.subTest(case):
                made = computer()
                if case == "not on the PPA":
                    del made.ppa[handover.TRIM]
                elif case == "not listed":
                    made.packages = release_list()
                elif case == "a newer one than listed":
                    made.ppa[handover.TRIM] = "1.0.1"
                elif case == "held":
                    made.held = {handover.TRIM}
                elif case == "there already":
                    made.dpkg[handover.TRIM] = ("ii", "1.0.0")
                else:
                    self.trim_fails = True
                chosen = made.choose()
                self.assertEqual(with_meta("xfce"), chosen.asked)
                self.assertNotIn(handover.TRIM, chosen.installs)

    def test_what_a_person_removed_stays_removed(self) -> None:
        for edition, run, removed in (("cinnamon", "cinnamon-without-bulky", "bulky"),
                                      ("cinnamon", "cinnamon-without-mintbackup", "mintbackup"),
                                      ("xfce", "xfce-without-mugshot", "mugshot")):
            computer = self.computer(edition, run=run)
            chosen = computer.choose()
            with self.subTest(run=run):
                self.assertEqual(handover.Set(edition, plain(edition), {
                    "caramos-artwork": ARTWORK, "caramos-settings-common": VERSION, "caramos-branding": VERSION,
                    f"caramos-settings-{edition}": VERSION}, True), chosen)
                self.assertNotIn(removed, chosen.installs)
                self.assertFalse([name for name in chosen.installs if name.startswith("mint-meta-")])
                self.assertIn(removed, computer.log())
                self.assertNotIn("mint-meta-", computer.log().partition("without")[2].partition("\n")[0])
                self.assertEqual(2, len(computer.simulations()))
                for args in computer.simulations():
                    self.assertNotIn("--allow-change-held-packages", args)

        computer = self.computer()
        chosen = computer.choose()
        self.assertEqual(handover.Set("cinnamon", with_meta("cinnamon"), {
            "caramos-artwork": ARTWORK, "caramos-settings-common": VERSION, "caramos-branding": VERSION,
            "caramos-settings-cinnamon": VERSION, "caramos-desktop-cinnamon": VERSION}, False), chosen,
            "the calendar removed: the metapackage goes in, nothing else")

        computer = self.computer("xfce", run="xfce-without-xfce4-whiskermenu-plugin")
        chosen = computer.choose()
        self.assertFalse(chosen.without_meta, "only mint-meta-xfce is new beside what both bring")
        self.assertEqual("2.8.3-1build2", chosen.installs["xfce4-whiskermenu-plugin"])
        self.assertEqual("2025.12.15+mint22.3", chosen.installs["mint-meta-xfce"])

    def test_something_already_there_is_not_new(self) -> None:
        computer = self.computer(run="cinnamon-without-bulky")
        computer.dpkg["bulky"] = ("ii", "4.1")
        self.assertFalse(computer.choose().without_meta, "an upgrade of an installed app brings nothing back")

    def test_the_meta_cannot_go_in(self) -> None:
        lotus = UNMET + " mint-meta-cinnamon : Depends: fcitx5-lotus but it is not going to be installed\n"

        def without(stdout: str, stderr: str):
            def run(specs: list[str], args: list[str]) -> tuple[int, str, str]:
                if any(spec.startswith("caramos-desktop-") for spec in specs):
                    return 100, stdout, stderr
                return RUNS["cinnamon-without-gnome-calendar"]["no-meta"]
            return run

        computer = self.computer(run=without(lotus, "E: Unable to correct problems, you have held broken packages.\n"))
        chosen = computer.choose()
        self.assertTrue(chosen.without_meta)
        self.assertEqual(plain("cinnamon"), chosen.asked)
        self.assertIn("mint-meta-cinnamon : Depends: fcitx5-lotus but it is not going to be installed", computer.log())

        computer = self.computer(run=without(UNMET + " mint-meta-cinnamon : Depends: bulky but it is not going to be"
                                             " installed\n", HELD_BROKEN))
        computer.held = {"bulky"}
        computer.candidates = {"bulky": "4.2"}
        chosen = computer.choose()
        self.assertTrue(chosen.without_meta, "a hold that only the metapackage meets")
        self.assertIn("Depends: bulky", computer.log())
        self.assertFalse([args for args in computer.simulations() if "--allow-change-held-packages" in args])

        computer = self.computer(run=lambda specs, args: (100, lotus, "E: Unable to correct problems.\n"))
        with self.assertRaisesRegex(handover.HandoverError, "Unable to correct problems"):
            computer.choose()

    def test_a_hold_that_matters(self) -> None:
        computer = self.computer("xfce", run="xfce-without-xfce4-whiskermenu-plugin-and-locked")
        computer.held = {"xfce4-whiskermenu-plugin"}
        computer.candidates = {"xfce4-whiskermenu-plugin": "2.8.3-1build2"}
        self.assertEqual(handover.Wait("held", "xfce4-whiskermenu-plugin"), computer.choose())
        third = computer.simulations()[2]
        self.assertIn("--allow-change-held-packages", third)
        self.assertIn("xfce4-whiskermenu-plugin=2.8.3-1build2", third)

        computer = self.computer("xfce", run="xfce-without-xfce4-whiskermenu-plugin")
        chosen = computer.choose()
        self.assertIsInstance(chosen, handover.Set)
        self.assertIn("xfce4-whiskermenu-plugin", chosen.installs)

        computer = self.computer()
        computer.held = {"fcitx5", "linux-generic"}
        computer.dpkg.update({"fcitx5": ("hi", "5.1.7-1build3"), "linux-generic": ("hi", "6.8.0-31.31")})
        computer.candidates = {"fcitx5": "5.1.7-1build3+caramos2", "linux-generic": "6.8.0-90.91"}
        self.assertIsInstance(computer.choose(), handover.Set, "holds on what the set does not change")
        self.assertFalse([args for args in computer.simulations() if "--allow-change-held-packages" in args])

        for third in (False, True):
            computer = self.computer()
            computer.held = {"zz-made-up", "aa-made-up", "fcitx5"}
            computer.dpkg.update({"aa-made-up": ("hi", "1.0"), "fcitx5": ("hi", "5.1.7-1build3")})
            computer.candidates = {"aa-made-up": "2.0", "zz-made-up": "3.0", "fcitx5": "5.1.7-1build3+caramos2"}
            if third:
                computer.held.add("mm-no-candidate")

            def run(specs: list[str], args: list[str]) -> tuple[int, str, str]:
                if any(spec.startswith("mm-no-candidate") for spec in specs):
                    return 100, "", "E: Version '(none)' for 'mm-no-candidate' was not found\n"
                if "--allow-change-held-packages" in args and {"aa-made-up=2.0", "zz-made-up=3.0"} <= set(specs):
                    return RUNS["cinnamon-without-gnome-calendar"]["no-meta"]
                return 100, UNMET + " caramos-settings-common : Depends: aa-made-up (>= 2) but 1.0 is to be"\
                    " installed\n", HELD_BROKEN

            computer.run = run
            with self.subTest(third=third):
                self.assertEqual(handover.Wait("held", "aa-made-up zz-made-up"), computer.choose())

    def test_a_package_of_the_set_on_hold(self) -> None:
        """apt refuses to change it although the command names it (tried with apt 2.8.3). It alone is told, not what is
        on hold beside it and stands in nobody's way, a package of the set that is in at this version among them."""

        def run(specs: list[str], args: list[str]) -> tuple[int, str, str]:
            if "--allow-change-held-packages" not in args:
                return 100, "", "E: Held packages were changed and -y was used without --allow-change-held-packages.\n"
            return RUNS["cinnamon-without-gnome-calendar"]["no-meta"]

        for name, version in (("caramos-artwork", ""), ("caramos-branding", "1.7.0.1-0caramos1")):
            with self.subTest(name=name):
                computer = self.computer(run=run)
                computer.held = {name, "fcitx5", "caramos-settings-common"}
                computer.dpkg["fcitx5"] = ("hi", "5.1.7-1build3")
                computer.dpkg["caramos-settings-common"] = ("hi", computer.ppa["caramos-settings-common"])
                if version:
                    computer.dpkg[name] = ("hi", version)
                computer.candidates = {"fcitx5": "5.1.7-1build3+caramos2", name: computer.ppa[name]}
                self.assertEqual(handover.Wait("held", name), computer.choose())

    def test_a_hold_that_explains_nothing_is_an_error(self) -> None:
        computer = self.computer(run=lambda specs, args: (100, "", "E: Broken packages\n"))
        computer.held = {"fcitx5"}
        computer.candidates = {"fcitx5": "5.1.7-1build3+caramos2"}
        computer.dpkg["fcitx5"] = ("hi", "5.1.7-1build3")
        with self.assertRaisesRegex(handover.HandoverError, "Broken packages"):
            computer.choose()

    def test_a_dpkg_that_cannot_tell_is_an_error(self) -> None:
        computer = self.computer(run="cinnamon-without-bulky")
        computer.dpkg_cannot_tell = {"bulky"}
        with self.assertRaisesRegex(handover.HandoverError, "dpkg-query failed"):
            computer.choose()

        computer = self.computer("xfce", run="xfce-without-xfce4-whiskermenu-plugin-and-locked")
        computer.held = {"xfce4-whiskermenu-plugin"}
        computer.candidates = {"xfce4-whiskermenu-plugin": "2.8.3-1build2"}
        computer.dpkg_cannot_tell = {"xfce4-whiskermenu-plugin"}
        with self.assertRaisesRegex(handover.HandoverError, "dpkg-query failed"):
            computer.choose()

    def test_a_transaction_that_removes_is_refused(self) -> None:
        def run(specs: list[str], args: list[str]) -> tuple[int, str, str]:
            code, out, err = RUNS["cinnamon-without-gnome-calendar"][
                "with-meta" if any(spec.startswith("caramos-desktop-") for spec in specs) else "no-meta"]
            return code, "Remv mintwelcome [2.1.3]\n" + out, err

        computer = self.computer(run=run)
        with self.assertRaisesRegex(handover.HandoverError, "it would remove mintwelcome"):
            computer.choose()

    def test_no_recommends(self) -> None:
        computers = [self.computer(run=run) for run in ("cinnamon-without-bulky", "cinnamon-without-gnome-calendar")]
        locked = self.computer("xfce", run="xfce-without-xfce4-whiskermenu-plugin-and-locked")
        locked.held = {"xfce4-whiskermenu-plugin"}
        locked.candidates = {"xfce4-whiskermenu-plugin": "2.8.3-1build2"}
        for computer in [*computers, locked]:
            computer.check()
            self.assertTrue(computer.simulations())
            for args in computer.simulations():
                self.assertIn("--no-install-recommends", args)
                self.assertIn("-s", args)
                self.assertLess(args.index("--no-install-recommends"), args.index("--"))


class RoomTests(HandoverTestCase):
    RECORDS = ("Package: caramos-artwork\nVersion: 1.0-0caramos1\nInstalled-Size: 300000\nSize: 6000000\n\n"
               "Package: caramos-branding\nVersion: 1.7.0.2-0caramos1\nInstalled-Size: 2048\nSize: 100000\n\n")

    def room(self, *, boot_free: int, root_free: int, records: str = RECORDS) -> tuple[list, Computer]:
        computer = self.computer()
        computer.records = records
        archives = self.tmp / "archives"

        def stat(path: str) -> SimpleNamespace:
            return SimpleNamespace(st_dev=2 if str(path).startswith("/boot") else 1)

        def statvfs(path: str) -> SimpleNamespace:
            return SimpleNamespace(f_bavail=boot_free if str(path).startswith("/boot") else root_free, f_frsize=1)

        found = computer.call(handover.room, {"caramos-artwork": ARTWORK, "caramos-branding": VERSION},
                              archives=archives, stat=stat, statvfs=statvfs)
        return found, computer

    def test_room(self) -> None:
        need = (300000 + 2048) * 1024 + diskspace.ROOT_MARGIN + 6000000 + 100000
        found, computer = self.room(boot_free=40 * MIB, root_free=need)
        self.assertEqual([], found)
        shows = [args for args in computer.commands if args[:2] == ["apt-cache", "show"]]
        self.assertEqual([["apt-cache", "show", f"caramos-artwork={ARTWORK}", f"caramos-branding={VERSION}"]], shows)

        older = "Package: caramos-branding\nVersion: 1.7.0.1-0caramos1\nInstalled-Size: 99999999\nSize: 99999999\n\n"
        found, _ = self.room(boot_free=40 * MIB, root_free=need, records=older + self.RECORDS + self.RECORDS)
        self.assertEqual([], found, "exactly these versions, each once")

        found, _ = self.room(boot_free=20 * MIB, root_free=need)
        self.assertEqual([diskspace.Shortage("/boot", diskspace.BOOT_MARGIN, 20 * MIB)], found)

        found, _ = self.room(boot_free=40 * MIB, root_free=need - 740 * MIB + 1)
        self.assertEqual([diskspace.Shortage("/", need, need - 740 * MIB + 1)], found)
        self.assertEqual("/ 740", diskspace.detail(found))
        self.assertEqual("/boot 12", diskspace.detail([diskspace.Shortage("/boot", 32 * MIB, 20 * MIB)]))
        self.assertEqual(f"/ {math.ceil(1.5)}", diskspace.detail([diskspace.Shortage("/", 3 * MIB, MIB + MIB // 2)]))

    def test_a_file_already_downloaded_is_not_counted_again(self) -> None:
        need = (300000 + 2048) * 1024 + diskspace.ROOT_MARGIN + 100000
        archives = self.tmp / "archives"
        archives.mkdir()
        (archives / f"caramos-artwork_{ARTWORK}_all.deb").write_bytes(b"x" * 6000000)
        records = self.RECORDS.replace("Size: 6000000", "Size: 6000000\nArchitecture: all")
        found, _ = self.room(boot_free=40 * MIB, root_free=need, records=records)
        self.assertEqual([], found)
        (archives / f"caramos-artwork_{ARTWORK}_all.deb").write_bytes(b"x" * 10)
        found, _ = self.room(boot_free=40 * MIB, root_free=need, records=records)
        self.assertEqual(1, len(found), "a file of another size is downloaded again")

    def test_a_version_apt_does_not_know_is_an_error(self) -> None:
        with self.assertRaisesRegex(handover.HandoverError, "caramos-branding"):
            self.room(boot_free=40 * MIB, root_free=10**12, records=self.RECORDS.split("\n\n")[0] + "\n\n")
        with self.assertRaisesRegex(handover.HandoverError, "caramos-branding"):
            self.room(boot_free=40 * MIB, root_free=10**12,
                      records=self.RECORDS.replace(f"Version: {VERSION}", "Version: 1.7.0.1-0caramos1"))

    def test_a_drive_so_full_that_apt_says_nothing(self) -> None:
        """What dpkg left half-installed there has its size in dpkg's own list."""

        computer = self.computer()
        computer.full = "/ 1568"
        archives = self.tmp / "archives"
        archives.mkdir()
        computer.dpkg["cinnamon-common"] = ("iFR", "6.6.9+zena")
        computer.unpacked = {"cinnamon-common": "20480"}

        def room(version: str = "6.6.9+zena") -> list[diskspace.Shortage]:
            return computer.call(handover.room, {"cinnamon-common": version}, archives=archives,
                                 stat=lambda path: SimpleNamespace(st_dev=1),
                                 statvfs=lambda path: SimpleNamespace(f_bavail=0, f_frsize=1))

        with self.assertRaisesRegex(handover.HandoverError, "cinnamon-common"):
            room()      # no file of it: how much would be downloaded, nobody knows
        (archives / "cinnamon-common_6.6.9+zena_all.deb").write_bytes(b"x")
        # / and /boot are one drive here: its reserve is in the number.
        self.assertEqual(f"/ {1024 + 32 + 20}", diskspace.detail(room()))
        with self.assertRaisesRegex(handover.HandoverError, "cinnamon-common"):
            room("6.6.4+zena")

    def test_a_full_drive_is_not_a_release_that_is_not_published(self) -> None:
        computer = self.computer()
        with mock.patch.object(Computer, "patches", lambda self, original=Computer.patches: [
                *original(self), mock.patch.object(own_apps, "ppa_candidates", side_effect=OSError("no candidate"))]):
            self.assertEqual("not-published", computer.check().reason)
            computer.full = "/ 1568"
            self.assertEqual(handover.Wait("disk", "/ 1568"), computer.check())

    def test_nearly_full(self) -> None:
        """Only below what every install keeps free. An error above that is an error of its own."""

        real = diskspace.shortages

        def said(free: int, boot_free: int = 100 * MIB) -> str:
            def shortages(*args: object) -> list[diskspace.Shortage]:
                return real(*args, stat=lambda path: SimpleNamespace(st_dev=2 if str(path) == "/boot" else 1),
                            statvfs=lambda path: SimpleNamespace(
                                f_bavail=boot_free if str(path) == "/boot" else free, f_frsize=1))

            with mock.patch.object(diskspace, "shortages", shortages), \
                    mock.patch.object(auto_update, "shortages", shortages):
                return handover.nearly_full()

        self.assertEqual("", said(1024 * MIB))
        self.assertEqual("/ 1536", said(0))
        self.assertEqual("/ 513", said(1023 * MIB))
        self.assertEqual("", said(1024 * MIB, boot_free=0), "that is no reason for apt to say nothing")

    def test_the_wait_names_the_drive_and_the_mib(self) -> None:
        computer = self.computer()
        computer.shortages = [diskspace.Shortage("/", 2000 * MIB, 1260 * MIB)]
        self.assertEqual(handover.Wait("disk", "/ 740"), computer.check())


class BootTests(HandoverTestCase):
    def test_a_read_only_boot_waits(self) -> None:
        computer = self.computer()
        computer.boot_read_only = True
        room = mock.Mock(return_value=[])
        with mock.patch.object(Computer, "patches", lambda self, original=Computer.patches: [
                *original(self), mock.patch.object(handover, "room", room)]):
            self.assertEqual(handover.Wait("disk", "/boot read-only"), computer.check())
        room.assert_not_called()
        computer.boot_read_only = False
        self.assertIsInstance(computer.check(), handover.Set)

    def test_boot_read_only(self) -> None:
        root = self.tmp / "root"
        self.assertFalse(handover.boot_read_only(root), "no /boot at all")
        (root / "boot").mkdir(parents=True)
        self.assertFalse(handover.boot_read_only(root))
        asked: list[str] = []

        def access(path: object, mode: int) -> bool:
            asked.append(str(path))
            return mode != os.W_OK

        with mock.patch.object(handover.os, "access", access):
            self.assertTrue(handover.boot_read_only(root))
        self.assertEqual([str(root / "boot")], asked)

    def test_a_boot_without_hard_links_waits(self) -> None:
        """With a code of its own: the statistics count these computers, and the person reads what to do."""

        computer = self.computer()
        computer.boot_without_links = True
        self.assertEqual(handover.Wait("boot-fat", "/boot has no hard links"), computer.check())
        computer.boot_read_only = True      # that can pass
        self.assertEqual(handover.Wait("disk", "/boot read-only"), computer.check())

    def test_boot_without_links(self) -> None:
        root = self.tmp / "root"
        self.assertFalse(handover.boot_without_links(root), "no /boot at all")
        boot = root / "boot"
        boot.mkdir(parents=True)
        self.assertFalse(handover.boot_without_links(root))
        for number, answer in ((errno.EPERM, True), (errno.EOPNOTSUPP, True), (errno.ENOSPC, False)):
            with self.subTest(error=errno.errorcode[number]), \
                    mock.patch.object(handover.os, "link", side_effect=OSError(number, os.strerror(number))):
                self.assertEqual(answer, handover.boot_without_links(root))
        with mock.patch.object(handover.tempfile, "mkdtemp", side_effect=OSError(errno.EPERM, "chattr +i")):
            self.assertFalse(handover.boot_without_links(root))
        self.assertEqual([], list(boot.iterdir()))


class RowTests(HandoverTestCase):
    def test_the_row_of_its_own_release(self) -> None:
        for manual in (False, True):
            computer = self.computer(engine="1.7.0.4-0caramos1")
            computer.decide.return_value = Decision(False, "rollout", "this computer's turn has not come (5%)")
            with self.subTest(manual=manual):
                self.assertEqual(handover.Wait("rollout", "this computer's turn has not come (5%)"),
                                 computer.check(manual=manual))
                computer.decide.assert_called_once_with(RELEASE, asker=rollout.HANDOVER, manual=manual)
                self.assertEqual("handover", rollout.HANDOVER)

    def test_the_row_says_go(self) -> None:
        computer = self.computer()
        self.assertIsInstance(computer.check(), handover.Set)
        computer.decide.assert_called_once_with(RELEASE, asker="handover", manual=False)


class BegunTests(HandoverTestCase):
    def begun(self, computer: Computer) -> bool:
        return computer.call(handover.begun, root=computer.root)

    def test_begun(self) -> None:
        computer = self.computer()
        computer.write("var/lib/caramos-ota/handover-begun", '{"schema": 1, "release": "1.7.0.2"}')
        self.assertTrue(self.begun(computer))
        computer.check()
        computer.decide.assert_not_called()

        computer = self.computer()
        computer.dpkg["caramos-artwork"] = ("iHR", ARTWORK)
        self.assertTrue(self.begun(computer), "somebody started the install with apt by hand")
        computer.check()
        computer.decide.assert_not_called()

        computer = self.computer()
        computer.dpkg["caramos-settings-common"] = ("iU", VERSION)
        self.assertTrue(self.begun(computer))
        computer.check()
        computer.decide.assert_not_called()

        computer = self.computer()
        computer.dpkg["caramos-artwork"] = ("ii", ARTWORK)
        self.assertFalse(self.begun(computer), "caramos-artwork alone is not the handover")
        computer.check()
        computer.decide.assert_called_once()

        computer = self.computer()
        computer.dpkg["caramos-branding"] = ("rc", VERSION)
        self.assertFalse(self.begun(computer), "removed, only its configuration files are left")

        computer = self.computer()
        computer.write("var/lib/caramos-ota/handover-begun", "{}")
        computer.dpkg["caramos-settings-common"] = ("iU", VERSION)
        computer.write("var/lib/caramos/handover-done", "")
        self.assertFalse(self.begun(computer), "the done marker, whatever else is there")

        computer = self.computer()
        computer.dpkg["caramos-settings-common"] = ("ii", VERSION)
        computer.write("var/lib/caramos-ota/migrations.json", json.dumps(
            {"schema": 1, "applied_migrations": [], "seeded": {"at": "x", "by": "y", "version": "1.7.0"}}))
        self.assertFalse(self.begun(computer), "a computer built from packages")

    def test_the_record(self) -> None:
        path = self.tmp / "state" / "handover-begun"
        with mock.patch.object(handover, "BEGUN", path):
            self.assertIsNone(handover.begun_record())
            handover.begin(RELEASE, asked=plain("xfce"), reinstall=("nemo-data",), without_meta=True)
            record = handover.begun_record()
            self.assertEqual(1, record["schema"])
            self.assertEqual(RELEASE, record["release"])
            self.assertEqual(list(plain("xfce")), record["asked"])
            self.assertEqual(["nemo-data"], record["reinstall"])
            self.assertIs(True, record["without_meta"])
            self.assertEqual(0o644, path.stat().st_mode & 0o7777)
            self.assertEqual([path.name], os.listdir(path.parent), "no temporary file is left")
            handover.finished()
            self.assertFalse(path.exists())
            handover.finished()

            path.write_text("not json", encoding="utf-8")
            self.assertIsNone(handover.begun_record())
            path.write_text('{"schema": 2}', encoding="utf-8")
            self.assertIsNone(handover.begun_record())

    def test_the_record_keeps_the_version_before(self) -> None:
        """caramos-branding writes the new number into /etc/caramos-release long before the handover ends: the daily
        count takes the one before from here (stats.version_to_count)."""

        begun, release = self.tmp / "state" / "handover-begun", self.tmp / "caramos-release"

        def begin(number: str = RELEASE) -> object:
            handover.begin(number, asked=(), reinstall=(), without_meta=False)
            return handover.begun_record()["from"]

        with mock.patch.object(handover, "BEGUN", begun), mock.patch.object(handover, "RELEASE_FILE", release):
            self.assertEqual("", begin(), "no release file")
            begun.unlink()
            release.write_text('NAME="CaramOS"\nVERSION="1.6.0.1"\n', encoding="utf-8")
            self.assertEqual("1.6.0.1", begin())
            release.write_text(f'NAME="CaramOS"\nVERSION="{RELEASE}"\n', encoding="utf-8")
            self.assertEqual("1.6.0.1", begin("1.7.0.9"), "begun again after a cut: the first one stays")
            begun.write_text("{", encoding="utf-8")
            self.assertEqual("", begin(), "the file has the new number by now, and nobody knows the old one")

    def test_a_record_that_cannot_be_read_is_begun(self) -> None:
        computer = self.computer()
        computer.write("var/lib/caramos-ota/handover-begun", "\x00not json")
        self.assertTrue(self.begun(computer))
        with mock.patch.object(handover, "BEGUN", computer.root / "var/lib/caramos-ota/handover-begun"):
            self.assertIsNone(handover.begun_record())

    def test_the_record_is_written_through_a_synced_rename(self) -> None:
        path = self.tmp / "handover-begun"
        synced: list[int] = []
        real_fsync = os.fsync
        with mock.patch.object(handover, "BEGUN", path), \
                mock.patch.object(handover.os, "fsync", side_effect=lambda fd: synced.append(fd) or real_fsync(fd)), \
                mock.patch.object(handover.os, "replace", wraps=os.replace) as replace:
            handover.begin(RELEASE, asked=(), reinstall=(), without_meta=False)
        self.assertEqual(2, len(synced), "the file, then its folder")
        replace.assert_called_once()
        self.assertEqual(str(path), str(replace.call_args.args[1]))


class OrderTests(HandoverTestCase):
    def test_order(self) -> None:
        computer = self.computer("xfce", run="xfce-without-xfce4-whiskermenu-plugin-and-locked")
        computer.write("etc/linuxmint/info", MINT_INFO.format(edition="MATE"))
        computer.dpkg = {"caramos-ota": ("ii", VERSION)}
        (computer.root / "etc/apt/sources.list.d/caramos.list").unlink()
        computer.decide.return_value = Decision(False, "rollout", "this computer's turn has not come (5%)")
        del computer.ppa["caramos-desktop-xfce"]
        computer.held = {"xfce4-whiskermenu-plugin"}
        computer.candidates = {"xfce4-whiskermenu-plugin": "2.8.3-1build2"}
        computer.boot_read_only = True
        computer.shortages = [diskspace.Shortage("/", 2000 * MIB, 1260 * MIB)]

        with self.assertRaisesRegex(handover.HandoverError, "MATE"):
            computer.check()
        computer.decide.assert_not_called()
        computer.write("etc/linuxmint/info", MINT_INFO.format(edition="Xfce"))
        self.assertEqual("ppa-disabled", computer.check().reason)
        computer.decide.assert_not_called()
        computer.write("etc/apt/sources.list.d/caramos.list", PPA_LINE)
        self.assertEqual("rollout", computer.check().reason)
        computer.decide.return_value = Decision(True)
        self.assertEqual(handover.Wait("not-published", "caramos-desktop-xfce"), computer.check())
        computer.ppa["caramos-desktop-xfce"] = VERSION
        self.assertEqual(handover.Wait("held", "xfce4-whiskermenu-plugin"), computer.check())
        computer.held = set()
        computer.run = "xfce-without-xfce4-whiskermenu-plugin"
        self.assertEqual(handover.Wait("disk", "/boot read-only"), computer.check())
        computer.boot_read_only = False
        self.assertEqual(handover.Wait("disk", "/ 740"), computer.check())
        computer.shortages = []
        chosen = computer.check()
        self.assertEqual(handover.Set("xfce", with_meta("xfce"), dict(
            RUNS_INSTALLS["xfce-without-xfce4-whiskermenu-plugin"]), False), chosen)

    def test_a_source_that_is_off_waits(self) -> None:
        computer = self.computer()
        computer.write("etc/apt/sources.list.d/caramos.list", "# " + PPA_LINE)
        self.assertEqual(handover.Wait("ppa-disabled", "off"), computer.check())
        (computer.root / "etc/apt/sources.list.d/caramos.list").unlink()
        self.assertEqual(handover.Wait("ppa-disabled", "missing"), computer.check())

    def test_check_raises_and_never_returns_an_error(self) -> None:
        computer = self.computer(run=lambda specs, args: (100, "", "E: Broken packages\n"))
        with self.assertRaises(handover.HandoverError):
            computer.check()


def _installs(text: str) -> dict[str, str]:
    found = {}
    for line in text.splitlines():
        if line.startswith("Inst "):
            name, _, rest = line[5:].partition(" (")
            found[name] = rest.split()[0]
    return found


RUNS_INSTALLS = {name: _installs(run["with-meta"][1]) for name, run in RUNS.items()}


class SimulateTests(unittest.TestCase):
    def test_options_and_words(self) -> None:
        calls: list[list[str]] = []

        def command(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            calls.append(list(args))
            code, out, err = RUNS["xfce-without-xfce4-whiskermenu-plugin-and-locked"]["no-meta"]
            return subprocess.CompletedProcess(args, code, out, err)

        with mock.patch.object(own_apps, "run_command", command), mock.patch.object(own_apps, "log_info"):
            simulation = own_apps.simulate(["a=1"], options=("--no-install-recommends",))
        self.assertFalse(simulation.ok)
        self.assertIn("caramos-settings-xfce : Depends: xfce4-whiskermenu-plugin", simulation.words)
        self.assertIn("you have held broken packages", simulation.words)
        args = calls[0]
        self.assertLess(args.index("--no-install-recommends"), args.index("--"))
        self.assertEqual(["--", "a=1"], args[args.index("--"):])
        self.assertEqual("", own_apps.Simulation(True, {}, frozenset()).words)


if __name__ == "__main__":
    unittest.main()
