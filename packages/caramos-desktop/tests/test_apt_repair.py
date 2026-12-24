"""After a power cut the CaramOS set is repaired, and caramos-ota can always install its next version: caramos-ota's
code of this branch against the real apt-get and dpkg, without root and without network (design 4.1.3; plan-phase-4a,
Task 15, Step 4; the system: apt_root.py).

The computer of every case starts as one that installed release 1 of the set and caramos-ota 2, and then took the set
of release 2 when dpkg was killed: in the preinst of one package of the set (QA_FAIL_AT=kill), or between two packages
(`dpkg --force-depends --install` of two of them). Then the PPA offers the same release with a newer caramos-ota
(1.7.0.2-0caramos2), or the next release (1.7.0.3), and the timer's `caramos-ota --check` runs once.

Needs the built packages: $CARAMOS_DESKTOP_DEBS and $CARAMOS_OTA_DEB (`make test` gives both); skipped without them,
failed in CI. `make test` runs nine of the states and the frozen Depends (few=... below); CARAMOS_SWEEPS=all runs them
all, about five minutes of processor time (.github/workflows/apt-repair.yml).
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

import apt_root
import harness
from apt_root import (APP_CENTER, BUSINESS, FCITX, OTA, PKEXEC, POLKIT, PPA_PATH, SET, UBUNTU_PATH,
                      AptRoot, Engine, Packages, Repo, business_version, fake_landing, fcitx_version, run, version)
from fakepkg import SERIES, make_deb

BRANDING, COMMON, SETTINGS, META = SET
BETWEEN = "between two packages"
CUTS = (BRANDING, COMMON, SETTINGS, META, BETWEEN)
WORKFLOW = Path(__file__).resolve().parents[3] / ".github/workflows/apt-repair.yml"
ALL_SWEEPS = os.environ.get("CARAMOS_SWEEPS") == "all"
# (where dpkg was killed, whether the PPA offers the next release afterwards)
TEN_CUTS = tuple((at, next_release) for at in CUTS for next_release in (False, True))
sweep = unittest.skipUnless(ALL_SWEEPS, "CARAMOS_SWEEPS=all")


def pick(every: tuple, few: tuple) -> tuple:
    """Every state with CARAMOS_SWEEPS=all, else the few that `make test` runs on every pull request."""

    return every if ALL_SWEEPS else few


# Another package from Ubuntu that installs whatever the state of the set: apt refuses it while the set is broken.
OTHER = "hello"
# What a later release of the set needs from Ubuntu besides.
NEW_DEPENDENCY = "libcaramos-new0"

# caramos-ota's Pre-Depends and Depends, frozen from 1.7.0 (design 4.1.3): while a package is broken apt adds nothing
# that the command does not name, and dpkg would leave a caramos-ota with a new dependency unpacked. What a later
# version needs besides goes into Recommends, and caramos-ota works without it.
FROZEN_DEPENDS = ("dconf-gsettings-backend | gsettings-backend, init-system-helpers (>= 1.52), apt, dpkg, gpgv, systemd, "
                  "python3, python3-gi, gir1.2-gtk-3.0, gir1.2-notify-0.7, gir1.2-gtk-4.0, gir1.2-adw-1, python3-pil, "
                  "ffmpeg, kmod, pkexec")
if SERIES == "resolute":  # debhelper 13.31 does not write it any more: every computer has a newer one
    FROZEN_DEPENDS = FROZEN_DEPENDS.replace("init-system-helpers (>= 1.52), ", "")

WORLD: World | None = None


class World:
    """The packages, the two repositories and the computer every case starts from, made once."""

    def __init__(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="caramos-apt-repair-"))
        try:
            self._make()
        except BaseException:
            shutil.rmtree(self.folder, ignore_errors=True)
            raise

    def _make(self) -> None:
        self.packages = Packages(self.folder / "debs", harness.debs(), harness.ota_deb())
        self.ppa = Repo(self.folder / "repos", PPA_PATH, "CaramOS")
        self.ubuntu = Repo(self.folder / "repos", UBUNTU_PATH, "Ubuntu")
        self.publish_ubuntu()
        self.ppa.publish(self.release(1))
        self.base = AptRoot(self.folder / "base")
        self.base.sources(self.ppa, self.ubuntu)
        self.base.apt_get("update")
        self.base.apt_get("install", *SET, OTA, BUSINESS)
        self.ppa.publish(self.release(2))
        self.base.apt_get("update")
        self.base.apt_get("install", OTA)
        self.base.assert_only_its_sources()
        self.cases = 0

    def publish_ubuntu(self, *, pkexec: int = 1) -> None:
        made = self.packages
        self.ubuntu.publish([*made.ubuntu(pkexec=pkexec), made.empty(OTHER, "99"), made.empty(NEW_DEPENDENCY, "99")])

    def release(self, number: int, *, kill: str = "", ota: tuple[int, int] | None = None, needs: str = "",
                with_set: bool = True) -> list[Path]:
        """What the PPA offers in release `number`: the set (its package `kill` can kill dpkg; settings-common
        needing `needs` too), caramos-ota (release and revision), fcitx5 with its library, caramos-business."""

        made = self.packages
        ota_release, revision = ota or (number, 1)
        debs = [made.caramos(name, number, kill=name == kill, needs=needs if name == COMMON else "")
                for name in SET] if with_set else []
        debs.append(made.caramos(OTA, ota_release, revision=revision, kill=kill == OTA))
        return [*debs, *made.fcitx(number, kill=kill), made.business(number, kill=kill == BUSINESS)]

    def computer(self) -> AptRoot:
        self.cases += 1
        return self.base.copy(self.folder / f"case{self.cases}")

    def remove(self, root: AptRoot) -> None:
        """The end of a case: whatever was installed in it, no other source came along."""

        try:
            if root.base.exists():
                root.assert_only_its_sources()
        finally:
            shutil.rmtree(root.base, ignore_errors=True)
            shutil.rmtree(root.bin, ignore_errors=True)

    def close(self) -> None:
        for repo in (self.ppa, self.ubuntu):
            repo.stop()
        shutil.rmtree(self.folder, ignore_errors=True)


def tearDownModule() -> None:
    if WORLD is not None:
        WORLD.close()


def new_ota(next_release: bool) -> str:
    return version(3) if next_release else version(2, 2)


class Case(unittest.TestCase):
    """What the cases share: the cut, what the PPA offers after it, and what a computer looks like when it is whole."""

    world: World

    def setUp(self) -> None:
        global WORLD
        if WORLD is None:
            WORLD = World()
        self.world = WORLD
        self.world.publish_ubuntu()

    def computer(self) -> AptRoot:
        root = self.world.computer()
        self.addCleanup(self.world.remove, root)
        return root

    def engine(self, root: AptRoot) -> Engine:
        return Engine(root, root.base.parent / f"{root.base.name}.log")

    def cut(self, at: str, *, needs: str = "", root: AptRoot | None = None) -> AptRoot:
        """A computer that took release 2 of the set, fcitx5 along, when dpkg died at `at`."""

        world = self.world
        root = root or self.computer()
        world.ppa.publish(world.release(2, kill="" if at == BETWEEN else at, needs=needs))
        root.apt_get("update")
        if at == BETWEEN:
            made = world.packages
            root.command("dpkg", "--force-depends", "--install", str(made.caramos(BRANDING, 2)),
                         str(made.caramos(COMMON, 2)))
        else:
            specs = [f"{name}={version(2)}" for name in SET] + [f"{name}={fcitx_version(2)}" for name in FCITX]
            installed = root.apt_get("install", *specs, check=False, QA_FAIL_AT="kill")
            # apt that stopped before dpkg (a stale list, a lost download) leaves the set as it was: say so here, with
            # apt's whole output, and not later as a repair that did not happen.
            self.assert_cut(root, at, f"apt-get install ended with {installed.returncode}:\n"
                                      f"{installed.stdout}{installed.stderr}")
        return root

    def offer(self, next_release: bool, at: str = "", *, needs: str = "", future: bool = False) -> None:
        """The PPA after the cut: the same release with a newer caramos-ota, or the next release."""

        world = self.world
        kill = "" if at == BETWEEN else at
        debs = world.release(3, needs=needs) if next_release else world.release(2, kill=kill, ota=(2, 2), needs=needs)
        world.ppa.publish(debs, future=future)

    @contextlib.contextmanager
    def served(self) -> Iterator[AptRoot]:
        """A computer whose repositories are on the network (HTTP on 127.0.0.1), as on a real one, where apt keeps the
        files it downloaded in /var/cache/apt/archives. A file: repository has no such copies, and with --no-download
        apt fails on it ("Pathname to install is not absolute")."""

        world = self.world
        world.ppa.serve()
        world.ubuntu.serve()
        try:
            root = self.computer()
            root.sources(world.ppa, world.ubuntu)
            root.apt_get("update")
            yield root
        finally:
            for repo in (world.ppa, world.ubuntu):
                repo.stop()
                repo.port = 0

    def assert_cut(self, root: AptRoot, at: str, message: str = "") -> None:
        states = root.states()
        if at == BETWEEN:
            self.assertEqual([("ii", version(2))] * 2 + [("ii", version(1))] * 2, [states[name] for name in SET],
                             message)
        else:
            self.assertEqual("iHR", states[at][0], f"{states}\n{message}")

    def assert_whole(self, root: AptRoot, release: int, ota: str, before: set[str], *extra: str) -> None:
        """Every package `ii`, the set at one version and the new caramos-ota; apt-get check exits 0 and another
        package installs; nothing was removed; dpkg's journal is empty; no configuration file waits for its adoption."""

        states = root.states()
        self.assertEqual({}, {name: state for name, state in states.items() if state[0] != "ii"})
        self.assertEqual({name: version(release) for name in SET}, {name: states[name][1] for name in SET})
        self.assertEqual(ota, states[OTA][1])
        self.assertEqual(set(), before - set(states), "removed")
        for name in extra:
            self.assertIn(name, states)
        self.assertEqual(0, root.command("apt-get", "check", check=False).returncode)
        self.assertEqual(0, root.apt_get("--simulate", "install", OTHER, check=False).returncode)
        self.assertEqual([], root.journal())
        self.assertEqual([], root.leftovers(".caramos-adopt"))

    def assert_quiet_again(self, root: AptRoot) -> None:
        """The next check finds nothing to do."""

        before = root.states()
        codes, text = self.engine(root).check()
        self.assertEqual([0], codes, text)
        self.assertEqual(before, root.states())
        self.assertNotIn("CaramOS packages are broken", text)

    def new_ota_refused(self, root: AptRoot, next_release: bool) -> bool:
        """What caramos-ota's own update does today, tried on a copy of the computer: `dpkg --configure -a`, then
        `apt-get install caramos-ota=<new>`, with apt's lock (only then does apt look at dpkg's journal). A simulation
        is no proof: it does not look at what dpkg left unfinished."""

        trial = root.copy(root.base.parent / f"{root.base.name}-trial")
        try:
            wanted = new_ota(next_release)
            trial.command("dpkg", "--configure", "-a", check=False)
            result = trial.apt_get("-o", "Debug::NoLocking=0", "install", f"{OTA}={wanted}", check=False)
            return result.returncode != 0 or trial.states()[OTA] != ("ii", wanted)
        finally:
            self.world.remove(trial)


class HostHookTests(unittest.TestCase):
    def test_a_hook_that_outlives_dpkg_is_waited_for(self) -> None:
        """dpkg does not wait for a status-logger of the host. One that starts a program after fakeroot has ended waits
        for ever, and the call with it (harness.py): here a slow hook like the one of GitHub's runners."""

        harness.require_tools("dpkg", "apt-get", "fakeroot")
        with tempfile.TemporaryDirectory(prefix="caramos-apt-hook-") as folder:
            root = AptRoot(Path(folder) / "root")
            # It finds the processes of these calls by their TMPDIR: a call that hangs leaves none, nor fakeroot's queues.
            calls = harness.FakeRoot(root.base)
            self.addCleanup(calls.close)
            deb = make_deb(Path(folder), "hooked")
            for number, call in enumerate((("dpkg", "--configure", "-a"), ("dpkg", "--install", "/nowhere.deb"),
                                           ("apt-get", "install", str(deb)))):
                with self.subTest(call=call):
                    late = root.base / f"tmp/late{number}"
                    (root.base / "home/.dpkg.cfg").write_text(
                        "status-logger=exec python3 -c 'import sys, time, os; sys.stdin.buffer.read(); time.sleep(1); "
                        f"os.execv(\"/bin/sh\", [\"sh\", \"-c\", \"touch {late}\"])'\n", encoding="utf-8")
                    try:
                        with mock.patch.object(apt_root, "CALL_LIMIT", 30):
                            result = root.command(*call, check=False)
                    finally:
                        calls._end_processes()
                    self.assertEqual(result.returncode != 0, "/nowhere.deb" in call, result.stdout + result.stderr)
                    self.assertTrue(late.exists(), result.stdout + result.stderr)


class TenCutsTests(Case):
    def test_the_ten_cuts(self) -> None:
        """The five places, the PPA at the same release and at the next: one check makes the set whole, with the new
        caramos-ota. Before it, apt refuses the new caramos-ota in nine of the ten (looked at when all ten run)."""

        refused = []
        for at, next_release in pick(TEN_CUTS, few=((COMMON, True), (BETWEEN, False))):
            with self.subTest(at=at, next_release=next_release):
                root = self.cut(at)
                before = set(root.states())
                self.offer(next_release, at)
                root.apt_get("update")
                if ALL_SWEEPS:
                    refused.append(self.new_ota_refused(root, next_release))
                codes, text = self.engine(root).check()
                self.assertEqual(0, codes[-1], text)
                self.assert_whole(root, 3 if next_release else 2, new_ota(next_release), before)
                self.assert_quiet_again(root)
                self.world.remove(root)
        if ALL_SWEEPS:
            self.assertGreaterEqual(refused.count(True), 9, refused)


class WhateverTheRestTests(Case):
    """The constraint: caramos-ota installs its next version whatever state the rest is in."""

    def test_caramos_ota_updates_whatever_the_rest_is_like(self) -> None:
        for at, next_release in pick(TEN_CUTS, few=((META, True),)):
            with self.subTest(at=at, next_release=next_release, repair="raises"):
                root = self.cut(at)
                before = set(root.states())
                self.offer(next_release, at)
                _codes, text = self.engine(root).check(repair_raises=True)
                self.assertEqual(("ii", new_ota(next_release)), root.states()[OTA], text)
                self.assertIn("Unfinished packages were not repaired", text)
                codes, text = self.engine(root).check()
                self.assertEqual(0, codes[-1], text)
                self.assert_whole(root, 3 if next_release else 2, new_ota(next_release), before)
                self.world.remove(root)

    def assert_new_ota(self, root: AptRoot, ota: str, **options: object) -> str:
        _codes, text = self.engine(root).check(**options)
        self.assertEqual(("ii", ota), root.states()[OTA], text)
        return text

    @sweep
    def test_a_foreign_package_apt_wants_to_remove(self) -> None:
        root = self.computer()
        driver = self.world.packages.empty("foreign-driver", "1", "foreign-gone (>= 2)")
        root.command("dpkg", "--force-depends", "--install", str(driver))
        simulation = root.apt_get("--simulate", "--fix-broken", "install", check=False).stdout
        self.assertRegex(simulation, r"(?m)^Remv foreign-driver ")
        self.offer(False)
        for repair_raises in (True, False):
            with self.subTest(repair_raises=repair_raises):
                self.assertNotIn("Remv", self.assert_new_ota(root, version(2, 2), repair_raises=repair_raises))
                self.assertEqual("ii", root.states()["foreign-driver"][0])
                self.world.ppa.publish(self.world.release(2, ota=(2, 3)))
                root = self.computer()
                root.command("dpkg", "--force-depends", "--install", str(driver))
                self.offer(False)
        self.world.remove(root)

    @sweep
    def test_one_of_the_set_on_hold(self) -> None:
        for repair_raises in (True, False):
            with self.subTest(repair_raises=repair_raises):
                root = self.cut(COMMON)
                root.command("apt-mark", "hold", SETTINGS)
                held = root.states()[SETTINGS]
                self.assertEqual("h", held[0][0])
                self.offer(True)
                text = self.assert_new_ota(root, version(3), repair_raises=repair_raises)
                self.assertEqual(held, root.states()[SETTINGS], text)
                self.world.remove(root)

    @sweep
    def test_a_set_that_nobody_offers(self) -> None:
        for repair_raises in (True, False):
            with self.subTest(repair_raises=repair_raises):
                root = self.cut(COMMON)
                self.world.ppa.publish(self.world.release(3, with_set=False))
                self.assert_new_ota(root, version(3), repair_raises=repair_raises)
                self.world.remove(root)

    @sweep
    def test_a_half_installed_app_center(self) -> None:
        """No repository offers the App Center: apt refuses everything while it is `R`. Its signed release (faked:
        the file and its checked fields) goes in with dpkg; with the repair raising, caramos-ota goes in anyway. On
        hold, it stays on hold. After a `dpkg --purge` that dpkg refused ("reinstall it before attempting a removal")
        it goes in too."""

        made = self.world.packages
        for repair_raises, held, purged in ((True, False, False), (False, False, False), (False, True, False),
                                            (False, False, True)):
            with self.subTest(repair_raises=repair_raises, held=held, purged=purged):
                root = self.computer()
                root.command("dpkg", "--install", str(made.app_center()))
                root.command("dpkg", "--install", str(made.empty(APP_CENTER, "1.4.3", kill=True)), check=False,
                             QA_FAIL_AT="kill")
                if held:
                    root.command("apt-mark", "hold", APP_CENTER)
                if purged:
                    self.assertNotEqual(0, root.command("dpkg", "--purge", APP_CENTER, check=False).returncode)
                before = "hHR" if held else "pHR" if purged else "iHR"
                self.assertEqual((before, "1.4.3"), root.states()[APP_CENTER])
                self.offer(False)
                root.apt_get("update")
                self.assertTrue(self.new_ota_refused(root, False))
                with self.signed_app_center():
                    self.assert_new_ota(root, version(2, 2), repair_raises=repair_raises)
                expected = "iHR" if repair_raises else "hi" if held else "ii"
                self.assertEqual((expected, "1.4.3"), root.states()[APP_CENTER])
                self.world.remove(root)

    def signed_app_center(self) -> mock._patch:
        from caramos_ota import app_center

        deb = self.world.packages.app_center()

        def fetch(url: str, target: Path, _limit: int) -> None:
            if url.endswith(".deb"):
                shutil.copyfile(deb, target)
            else:
                target.write_text("{}", encoding="utf-8")

        release = {"version": "1.4.3", "file": deb.name, "sha256": hashlib.sha256(deb.read_bytes()).hexdigest()}
        stack = mock.patch.multiple(app_center, read_manifest=lambda *_args: release,
                                    update_app_center=functools.partial(app_center.update_app_center, fetch=fetch))
        return stack

    def test_pkexec_unpacked_before_its_library(self) -> None:
        """An Ubuntu update of a package caramos-ota needs, cut after pkexec and before its library: not CaramOS's to
        repair. caramos-ota goes in with dpkg alone; `apt-get --fix-broken install` repairs pkexec later, and
        caramos-ota stays `ii`."""

        made = self.world.packages
        root = self.computer()
        self.world.publish_ubuntu(pkexec=2)
        pkexec = next(deb for deb in made.ubuntu(pkexec=2) if deb.name.startswith(f"{PKEXEC}_"))
        root.command("dpkg", "--force-depends", "--unpack", str(pkexec))
        self.assertEqual({PKEXEC: ("iU", "2"), POLKIT: ("ii", "1")},
                         {name: root.states()[name] for name in (PKEXEC, POLKIT)})
        self.offer(False)
        root.apt_get("update")
        self.assertTrue(self.new_ota_refused(root, False))
        text = self.assert_new_ota(root, version(2, 2))
        self.assertIn("went in with dpkg alone", text)
        root.apt_get("--fix-broken", "install")
        states = root.states()
        self.assertEqual({PKEXEC: ("ii", "2"), POLKIT: ("ii", "2"), OTA: ("ii", version(2, 2))},
                         {name: states[name] for name in (PKEXEC, POLKIT, OTA)})
        self.assertEqual(0, root.command("apt-get", "check", check=False).returncode)


class OtherStatesTests(Case):
    @sweep
    def test_a_stop_at_zero_percent(self) -> None:
        """0%: the same release is repaired (no gate up to the listed version), its newer caramos-ota waits; what
        needs the next release waits too, and the log says why."""

        FakeLanding = fake_landing().FakeLanding

        for next_release in (False, True):
            with self.subTest(next_release=next_release):
                root = self.cut(COMMON)
                self.offer(next_release, COMMON)
                row = "1.7.0.3" if next_release else "1.7.0.2"
                with FakeLanding({row: 0}) as landing:
                    _codes, text = self.engine(root).check(rollout_url=landing.rollout_url)
                states = root.states()
                self.assertEqual(("ii", version(2)), states[OTA], text)
                if next_release:
                    self.assertEqual("iHR", states[COMMON][0])
                    self.assertIn("not repaired now", text)
                else:
                    self.assertEqual({name: ("ii", version(2)) for name in SET}, {name: states[name] for name in SET})
                self.assertRegex(text, r"(?i)wait|0%|stop")
                self.world.remove(root)

    @sweep
    def test_a_set_that_gained_a_dependency_from_ubuntu(self) -> None:
        for next_release in (False, True):
            with self.subTest(next_release=next_release):
                root = self.cut(COMMON, needs="" if next_release else NEW_DEPENDENCY)
                before = set(root.states())
                self.offer(next_release, COMMON, needs=NEW_DEPENDENCY)
                codes, text = self.engine(root).check()
                self.assertEqual(0, codes[-1], text)
                self.assert_whole(root, 3 if next_release else 2, new_ota(next_release), before, NEW_DEPENDENCY)
                self.assert_quiet_again(root)
                self.world.remove(root)

    @sweep
    def test_caramos_ota_cut_with_the_set(self) -> None:
        """caramos-ota 3 half-installed, with the set of release 3: the PPA still at 3 (caramos-ota goes in again),
        or at 4."""

        world = self.world
        for later in (False, True):
            with self.subTest(next_release=later):
                root = self.computer()
                before = set(root.states())
                world.ppa.publish(world.release(3, kill=OTA))
                root.apt_get("update")
                specs = [f"{name}={version(3)}" for name in (*SET, OTA)]
                root.apt_get("install", *specs, check=False, QA_FAIL_AT="kill")
                self.assertEqual("iHR", root.states()[OTA][0])
                world.ppa.publish(world.release(4) if later else world.release(3, kill=OTA))
                codes, text = self.engine(root).check()
                self.assertEqual(0, codes[-1], text)
                self.assert_whole(root, 4 if later else 3, version(4 if later else 3), before)
                self.assert_quiet_again(root)
                world.remove(root)

    def test_caramos_ota_on_hold(self) -> None:
        """A hold is someone's choice: caramos-ota stays at its version, and that is no error. The other packages go up as
        far as its list allows: with a newer caramos-ota of the same release to all of it, cut before or not; with the
        next release a whole set stays where it was."""

        world = self.world
        for cut, next_release in pick(((False, False), (False, True), (True, False), (True, True)),
                                      few=((False, False), (True, False))):
            with self.subTest(cut=cut, next_release=next_release):
                root = self.cut(COMMON) if cut else self.computer()
                root.command("apt-mark", "hold", OTA)
                self.offer(next_release)
                codes, text = self.engine(root).check()
                self.assertEqual([0], codes, text)
                states = root.states()
                self.assertEqual(("hi", version(2)), states[OTA], text)
                self.assertEqual(1, text.count("sudo apt-mark unhold caramos-ota"), text)
                if not next_release:
                    self.assertEqual({name: ("ii", version(2)) for name in SET}, {name: states[name] for name in SET}, text)
                    self.assertEqual({BUSINESS: ("ii", business_version(2)), FCITX[0]: ("ii", fcitx_version(2))},
                                     {name: states[name] for name in (BUSINESS, FCITX[0])}, text)
                    self.assertEqual(0, root.command("apt-get", "check", check=False).returncode)
                elif not cut:
                    self.assertEqual({name: ("ii", version(1)) for name in SET}, {name: states[name] for name in SET}, text)
                world.remove(root)

    def test_a_metered_connection(self) -> None:
        """The packages wait for the next check; the repair of a cut set and caramos-ota's own update do not."""

        root = self.cut(COMMON)
        self.offer(False, COMMON)
        codes, text = self.engine(root).check(metered=True)
        self.assertEqual(0, codes[-1], text)
        states = root.states()
        self.assertEqual({OTA: ("ii", version(2, 2)), **{name: ("ii", version(2)) for name in SET}},
                         {name: states[name] for name in (OTA, *SET)}, text)
        self.assertEqual(("ii", business_version(1)), states[BUSINESS], text)
        self.assertIn("CaramOS packages wait: metered (the connection is metered)", text)
        codes, text = self.engine(root).check()
        self.assertEqual([0], codes, text)
        self.assertEqual(("ii", business_version(2)), root.states()[BUSINESS], text)

    def test_a_package_that_stands_alone(self) -> None:
        """caramos-business, cut while it went up, and cut while it went in the first time (its recorded version is
        the one the PPA offers: only --reinstall takes it)."""

        world = self.world
        for fresh in pick((False, True), few=(True,)):
            with self.subTest(fresh_install=fresh):
                root = self.computer()
                if fresh:
                    root.command("dpkg", "--purge", BUSINESS)
                world.ppa.publish(world.release(2, kill=BUSINESS))
                root.apt_get("update")
                root.apt_get("install", f"{BUSINESS}={business_version(2)}", check=False, QA_FAIL_AT="kill")
                expected = business_version(2) if fresh else business_version(1)
                self.assertEqual(("iHR", expected), root.states()[BUSINESS])
                world.ppa.publish(world.release(2, kill=BUSINESS, ota=(2, 2)))
                codes, text = self.engine(root).check()
                self.assertEqual(0, codes[-1], text)
                states = root.states()
                self.assertEqual({BUSINESS: ("ii", business_version(2)), OTA: ("ii", version(2, 2))},
                                 {name: states[name] for name in (BUSINESS, OTA)})
                self.assert_quiet_again(root)
                world.remove(root)

    def test_without_network(self) -> None:
        """The cut set is repaired from the files apt already has; without them nothing changes. apt_update then
        stops the check as today."""

        for files in pick((True, False), few=(True,)):
            with self.subTest(files=files):
                with self.served() as root:
                    self.cut(COMMON, root=root)
                    self.offer(False, COMMON)
                if not files:
                    for deb in (root.base / "var/cache/apt/archives").glob("*.deb"):
                        deb.unlink()
                before = root.states()
                _codes, text = self.engine(root).check()
                states = root.states()
                self.assertEqual(("ii", version(2)), states[OTA], text)
                if files:
                    self.assertEqual({name: ("ii", version(2)) for name in SET}, {name: states[name] for name in SET},
                                     text)
                    self.assertEqual(0, root.command("apt-get", "check", check=False).returncode)
                else:
                    self.assertEqual(before, states, text)
                self.world.remove(root)

    def test_two_publications_within_one_second(self) -> None:
        """apt asks for a list with If-Modified-Since, in whole seconds: a list published twice within one second must
        not get a 304 the second time (Repo.publish gives every publication its own modification time)."""

        world = self.world
        releases = {release: world.release(release) for release in (1, 2, 3)}
        with self.served() as root:
            for release, debs in releases.items():
                world.ppa.publish(debs)
                root.apt_get("update")
                policy = root.command("apt-cache", "policy", SET[0]).stdout
                self.assertIn(f"Candidate: {version(release)}", policy)

    @sweep
    def test_a_clock_that_is_wrong(self) -> None:
        """The computer's clock is years behind: apt takes no new list ("not valid yet"). The cut set is repaired
        with the lists apt has; the newer caramos-ota waits for a list it can take."""

        with self.served() as root:
            self.cut(COMMON, root=root)
            self.offer(False, COMMON, future=True)
            _codes, text = self.engine(root).check()
        states = root.states()
        self.assertEqual({name: ("ii", version(2)) for name in SET}, {name: states[name] for name in SET}, text)
        self.assertEqual(("ii", version(2)), states[OTA], text)
        self.assertEqual(0, root.command("apt-get", "check", check=False).returncode)

    @sweep
    def test_a_full_disk(self) -> None:
        """The disk fills up while dpkg unpacks the set of release 2 (no file may grow above 400 kB: the big file of
        caramos-settings-cinnamon fails). While it stays full (4 kB: not even dpkg's status file can be written) a check
        changes nothing and removes nothing; once there is room again, one check makes the set whole."""

        world = self.world
        root = self.computer()
        before = set(root.states())
        world.ppa.publish(world.release(2))
        root.apt_get("update")
        specs = [f"{name}={version(2)}" for name in SET] + [f"{name}={fcitx_version(2)}" for name in FCITX]
        result = root.apt_get("install", *specs, check=False, QA_DISK_FULL="800")
        self.assertNotEqual(0, result.returncode)
        self.assertIn("File too large", result.stdout + result.stderr)
        cut = root.states()
        self.assertEqual(("ii", version(1)), cut[SETTINGS])
        self.assertEqual([("iU", version(2))] * 2, [cut[BRANDING], cut[META]])
        self.offer(False)
        _codes, text = self.engine(root).check(disk_full="8")
        self.assertEqual(cut, root.states(), text)
        codes, text = self.engine(root).check()
        self.assertEqual(0, codes[-1], text)
        self.assert_whole(root, 2, version(2, 2), before)
        self.assert_quiet_again(root)


class SystemUpdateTests(Case):
    """The background system update meets the cut set before the daily check does."""

    def versions(self, root: AptRoot) -> dict[str, str]:
        return {name: number for name, (_state, number) in root.states().items()}

    @sweep
    def test_it_repairs_the_set_of_the_installed_release(self) -> None:
        for at in (COMMON, BETWEEN):
            with self.subTest(at=at):
                root = self.cut(at)
                before = set(root.states())
                self.offer(False, at)
                code, text = self.engine(root).prepare_system_update()
                self.assertIsNone(code, text)
                self.assert_whole(root, 2, version(2), before)
                self.world.remove(root)

    @sweep
    def test_it_leaves_the_next_release_to_the_check(self) -> None:
        """The PPA has the next release only: apt's repair would bring it in, though its turn may not have come. The
        run changes no version, says so in one line and has not failed, as often as it runs. The next check repairs the
        set together with the new caramos-ota, and the run after that goes on."""

        for at in (COMMON, BETWEEN):
            with self.subTest(at=at):
                root = self.cut(at)
                before = set(root.states())
                self.offer(True, at)
                cut = self.versions(root)
                for _day in range(2):
                    code, text = self.engine(root).prepare_system_update()
                    self.assertEqual(0, code, text)
                    self.assertEqual(1, text.count("System update waits"), text)
                    self.assertNotIn("[ERROR]", text)
                    self.assertEqual(cut, self.versions(root), text)
                codes, text = self.engine(root).check()
                self.assertEqual(0, codes[-1], text)
                self.assert_whole(root, 3, version(3), before)
                code, text = self.engine(root).prepare_system_update()
                self.assertIsNone(code, text)
                self.assertNotIn("half installed", text)
                self.world.remove(root)


class FrozenDependsTests(unittest.TestCase):
    def test_depends_are_frozen(self) -> None:
        """The built caramos-ota: Depends as in 1.7.0, and no Pre-Depends, Breaks or Conflicts."""

        deb = harness.ota_deb()
        evened = {}
        for field in ("Pre-Depends", "Depends", "Breaks", "Conflicts"):
            value = run(["dpkg-deb", f"--showformat=${{{field}}}", "-W", str(deb)]).stdout
            evened[field] = re.sub(r"\s+", " ", value).strip()
        self.assertEqual({"Pre-Depends": "", "Depends": FROZEN_DEPENDS, "Breaks": "", "Conflicts": ""}, evened)


class WorkflowTests(unittest.TestCase):
    """The last step of apt-repair.yml, with a python3 that only prints what unittest would."""

    def test_step_fails_when_a_case_is_skipped(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        step = text.split("        run: |\n")[-1]
        self.assertIn("python3 -B -m unittest -v test_apt_repair test_half_release 2>&1", step)
        self.assertIn("          CARAMOS_SWEEPS: all\n", text)
        self.assertIn("        shell: bash\n", text)  # which GitHub runs with pipefail
        for last, status, ends in (("OK", 0, 0), ("OK (skipped=1)", 0, 1), ("FAILED (failures=1)", 1, 1), ("", 0, 1)):
            with self.subTest(last), tempfile.TemporaryDirectory() as folder:
                python = Path(folder, "python3")
                python.write_text(f"#!/bin/sh\necho 'Ran 16 tests in 1.0s' >&2\necho '{last}' >&2\nexit {status}\n")
                python.chmod(0o755)
                environment = {"PATH": f"{folder}:{os.environ['PATH']}", "RUNNER_TEMP": folder}
                command = ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", textwrap.dedent(step)]
                result = subprocess.run(command, env=environment, cwd=folder, capture_output=True, text=True,
                                        check=False)
                self.assertEqual(ends, result.returncode, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
