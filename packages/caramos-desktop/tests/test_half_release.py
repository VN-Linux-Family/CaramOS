"""Half a release on the PPA harms nobody: every state between two uploads, with the real apt-get and dpkg, without
root and without network (plan-phase-4a-release, Task 7; the system: apt_root.py).

Launchpad takes the packages of a release one after the other (tools/release): the single packages, caramos-artwork,
the six packages of caramos-desktop, caramos-ota last. Hours can lie between two of them, and people update meanwhile.
The PPA of these tests starts at release 1, and release 2 arrives in that order. Four computers look at it:

  OLD    CaramOS 1.x: caramos-ota 1.6.0, fcitx5 and caramos-business, no package of caramos-desktop
  BUILT  the Cinnamon edition built from packages, everything at release 1
  XFCE   the same, the Xfce edition
  FRESH  installed from release 2's ISO, before the PPA has that release

and each of them updates in three ways: the daily check, `apt-get upgrade` and `apt-get dist-upgrade`. The daily check
is this branch's `caramos-ota --check` (apt_root.Engine). For OLD, whose engine is not of this branch, one `apt-get
install` of all the CaramOS packages it has stands for it: 1.x takes the newest of what is installed, without a list.

After every update the whole list of installed packages is compared (assert_computer): nothing removed, nothing new,
the set at one version, every package finished, `apt-get check` and `dpkg --audit` content.

OLD also shows apt's marks in a handover that was cut or that failed: `apt autoremove` takes no package of the set away.

Needs the built packages, as test_apt_repair.py does. The states run only with CARAMOS_SWEEPS=all: `make test` skips
them, .github/workflows/apt-repair.yml runs them. FloorTests, which reads the built packages, runs in both.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import harness
from apt_root import (ARTWORK, BUSINESS, EDITION_ONLY, FCITX, LINUX_MINT_INFO, OTA, PPA_PATH, SET, UBUNTU_PATH,
                      AptRoot, Engine, Packages, Repo, artwork_version, business_version, fcitx_version, run, version)

BRANDING, COMMON, SETTINGS, META = SET
XFCE_SETTINGS, XFCE_META = EDITION_ONLY
SIX = (*SET, *EDITION_ONLY)
SINGLE = (BUSINESS, *FCITX)
OLD_OTA = "1.6.0-0caramos1"
# What a later release of the set needs from Ubuntu besides.
NEW_DEPENDENCY = "libcaramos-new0"

OLD, BUILT, XFCE, FRESH = "OLD", "BUILT", "XFCE", "FRESH"
MACHINES = (OLD, BUILT, XFCE, FRESH)
INSTALLED = {OLD: (*SINGLE, OTA), BUILT: (*SINGLE, ARTWORK, *SET, OTA), FRESH: (*SINGLE, ARTWORK, *SET, OTA),
             XFCE: (*SINGLE, ARTWORK, BRANDING, COMMON, XFCE_SETTINGS, XFCE_META, OTA)}
# What a person or the ISO asked for by name; apt marked the rest as automatically installed.
ASKED = {OLD: (OTA, BUSINESS, FCITX[0]), BUILT: (META, BUSINESS), FRESH: (META, BUSINESS), XFCE: (XFCE_META, BUSINESS)}
# How far release 2 has come: its first n steps are on the PPA.
STEPS = ("single packages", "caramos-artwork", "caramos-desktop", "caramos-ota")
PREFIXES = tuple(range(len(STEPS) + 1))
WITH_DESKTOP, COMPLETE = 3, 4
DAILY = "daily check"
UPGRADES = ("upgrade", "dist-upgrade")
WAYS = (DAILY, *UPGRADES)

WORLD: World | None = None


def release_of(release: int) -> dict[str, str]:
    """name → version of every CaramOS package in a release."""

    return {**{name: fcitx_version(release) for name in FCITX}, BUSINESS: business_version(release),
            ARTWORK: artwork_version(release), **{name: version(release) for name in (*SIX, OTA)}}


def name_of(deb: Path) -> str:
    return deb.name.split("_")[0]


def step_of(name: str) -> int:
    """The step of the chain (from 1) that brings the package."""

    return 1 if name in SINGLE else 2 if name == ARTWORK else 4 if name == OTA else 3


def arrived(steps: int) -> str:
    return f"on the PPA: {', '.join(STEPS[:steps]) or 'nothing'}"


class World:
    """The packages, the two repositories and the four computers, made once."""

    def __init__(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="caramos-half-release-"))
        try:
            self._make()
        except BaseException:
            shutil.rmtree(self.folder, ignore_errors=True)
            raise

    def _make(self) -> None:
        made = self.packages = Packages(self.folder / "debs", harness.debs(), harness.ota_deb())
        self.ppa = Repo(self.folder / "repos", PPA_PATH, "CaramOS")
        self.ubuntu = Repo(self.folder / "repos", UBUNTU_PATH, "Ubuntu")
        # caramos-artwork is one of the CaramOS PPA's here.
        self.ubuntu.publish([made.empty(NEW_DEPENDENCY, "99"),
                             *(deb for deb in made.ubuntu(needed_by=SIX) if name_of(deb) != ARTWORK)])
        # caramos-ota 1.6.0: only its number and its Depends matter here, and those are 1.7.0's.
        depends = run(["dpkg-deb", "--showformat=${Depends}", "-W", str(made.real[OTA])]).stdout
        self.old_ota = made.empty(OTA, OLD_OTA, depends)
        self.cases = 0
        self.computers: dict[str, AptRoot] = {}
        for machine in MACHINES:
            self.ppa.publish(self.release(2) if machine == FRESH else self.before(machine))
            root = AptRoot(self.folder / machine.lower())
            if machine == XFCE:   # the packages of an edition go in on that edition only
                info = LINUX_MINT_INFO.replace("Cinnamon", "Xfce")
                (root.base / "etc/linuxmint/info").write_text(info, encoding="utf-8")
            root.sources(self.ppa, self.ubuntu)
            root.apt_get("update")
            root.apt_get("install", *ASKED[machine])
            if set(root.states()) & set(release_of(1)) != set(INSTALLED[machine]):
                raise AssertionError(f"{machine} has {sorted(root.states())}")
            root.assert_only_its_sources()
            self.computers[machine] = root

    def release(self, number: int, *, revision: int = 1, needs: dict[str, str] | None = None, kill: str = "",
                without: tuple[str, ...] = ()) -> list[Path]:
        """Every package of a release but `without`. revision: of the six; needs: name → one more dependency; kill:
        the package whose preinst can kill dpkg."""

        made, needs = self.packages, needs or {}
        if not set(without) <= {*SIX, OTA, ARTWORK}:
            raise ValueError(f"without: only {', '.join((*SIX, OTA, ARTWORK))}, not {without}")
        debs = {name: made.caramos(name, number, revision=revision, needs=needs.get(name, ""), kill=name == kill)
                for name in SIX if name not in without}
        if OTA not in without:
            debs[OTA] = made.caramos(OTA, number, kill=kill == OTA)
        if ARTWORK not in without:
            debs[ARTWORK] = made.artwork(number)
        return [*debs.values(), *made.fcitx(number), made.business(number)]

    def before(self, machine: str) -> list[Path]:
        """The PPA before release 2: release 1, or for OLD what 1.x has there, with no package of the set."""

        if machine == OLD:
            return [*self.release(1, without=(*SIX, ARTWORK, OTA)), self.old_ota]
        return self.release(1)

    def publish(self, steps: int, machine: str = BUILT, **options: object) -> None:
        """The PPA with the first `steps` steps of release 2, and what `machine` had there before of the rest."""

        self.replace(machine, [deb for deb in self.release(2, **options) if step_of(name_of(deb)) <= steps])

    def replace(self, machine: str, new: list[Path]) -> None:
        """The PPA as it was before release 2, with these packages in the place of the old ones."""

        names = {name_of(deb) for deb in new}
        self.ppa.publish([*new, *(deb for deb in self.before(machine) if name_of(deb) not in names)])

    def computer(self, machine: str) -> AptRoot:
        self.cases += 1
        return self.computers[machine].copy(self.folder / f"case{self.cases}")

    def remove(self, root: AptRoot) -> None:
        """The end of a case: whatever was installed in it, no other source came along."""

        try:
            if root.base.exists():
                root.assert_only_its_sources()
        finally:
            shutil.rmtree(root.base, ignore_errors=True)
            shutil.rmtree(root.bin, ignore_errors=True)


def tearDownModule() -> None:
    if WORLD is not None:
        shutil.rmtree(WORLD.folder, ignore_errors=True)


@unittest.skipUnless(os.environ.get("CARAMOS_SWEEPS") == "all", "CARAMOS_SWEEPS=all")
class HalfReleaseTests(unittest.TestCase):
    maxDiff = None
    world: World

    def setUp(self) -> None:
        global WORLD
        if WORLD is None:
            WORLD = World()
        self.world = WORLD

    def computer(self, machine: str) -> AptRoot:
        root = self.world.computer(machine)
        self.addCleanup(self.world.remove, root)
        return root

    def daily_check(self, machine: str, root: AptRoot) -> str:
        """What the timer does there; it ends without an error."""

        if machine == OLD:
            root.apt_get("update")
            result = root.apt_get("install", *INSTALLED[OLD])
            return result.stdout + result.stderr
        codes, text = Engine(root, root.base.parent / f"{root.base.name}.log").check()
        self.assertEqual(0, codes[-1], text)
        return text

    def person(self, command: str, root: AptRoot) -> str:
        root.apt_get("update")
        result = root.apt_get(command)
        return result.stdout + result.stderr

    def update(self, way: str, machine: str, root: AptRoot) -> str:
        return self.daily_check(machine, root) if way == DAILY else self.person(way, root)

    def assert_computer(self, root: AptRoot, before: dict[str, tuple[str, str]], changed: dict[str, str],
                        text: str = "") -> None:
        """Exactly the packages of `before`, all finished, at their old version or the one in `changed`; the set at
        one version; apt and dpkg content."""

        states = root.states()
        expected = {name: ("ii", changed.get(name, number)) for name, (_state, number) in before.items()}
        for name in set(changed) - set(before):
            expected[name] = ("ii", changed[name])
        self.assertEqual({}, {name: {"expected": expected.get(name), "found": states.get(name)}
                              for name in sorted({*expected, *states}) if expected.get(name) != states.get(name)}, text)
        self.assertLessEqual(len({states[name][1] for name in SIX if name in states}), 1)
        self.assert_content(root)

    def assert_content(self, root: AptRoot) -> None:
        check = root.command("apt-get", "check", check=False)
        self.assertEqual(0, check.returncode, check.stdout + check.stderr)
        audit = root.command("dpkg", "--audit", check=False)
        self.assertEqual((0, ""), (audit.returncode, audit.stdout), audit.stderr)

    def assert_updated(self, way: str, machine: str, changed: dict[str, str], root: AptRoot | None = None) -> AptRoot:
        """One update of a computer (a new one unless given) changes these packages and no others."""

        root = root or self.computer(machine)
        before = root.states()
        self.assert_computer(root, before, changed, self.update(way, machine, root))
        return root

    @staticmethod
    def taken(machine: str, steps: int) -> dict[str, str]:
        """The packages of the computer that release 2's first `steps` steps have brought to the PPA."""

        return {name: number for name, number in release_of(2).items()
                if name in INSTALLED[machine] and step_of(name) <= steps}

    # --- release 2 arrives ---------------------------------------------------------------------------------------

    def test_every_prefix_for_the_daily_check(self) -> None:
        """OLD takes what it has as it comes, and never a package of the set; with caramos-ota 2 its own check goes on
        in this branch's code, which brings none either. A computer built from packages takes nothing before
        caramos-ota 2, then everything in one check. FRESH never changes."""

        for steps in PREFIXES:
            for machine in MACHINES:
                self.world.publish(steps, machine)
                with self.subTest(machine=machine, ppa=arrived(steps)):
                    changed = self.taken(machine, steps) if machine == OLD or steps == COMPLETE else {}
                    root = self.assert_updated(DAILY, machine, changed)
                    if machine == OLD and steps == COMPLETE:
                        self.assert_updated(DAILY, BUILT, {}, root)
                    self.world.remove(root)

    def test_every_prefix_for_a_person_with_apt(self) -> None:
        """apt takes what is there. The set comes with its upload, before caramos-ota: whole; the daily check that
        finds caramos-ota 2 then brings the rest. OLD gets no new package, FRESH stays."""

        for steps in PREFIXES:
            for machine in MACHINES:
                self.world.publish(steps, machine)
                for command in UPGRADES:
                    with self.subTest(machine=machine, command=command, ppa=arrived(steps)):
                        root = self.assert_updated(command, machine, self.taken(machine, steps))
                        if machine == BUILT and command == "upgrade" and steps == WITH_DESKTOP:
                            self.world.publish(COMPLETE)
                            self.assert_updated(DAILY, BUILT, self.taken(BUILT, COMPLETE), root)
                            self.world.publish(steps)
                        self.world.remove(root)

    def test_a_new_dependency_keeps_the_set_together(self) -> None:
        """One package of the set needs something new from Ubuntu. `apt-get upgrade` installs nothing new, so it keeps
        that package back, and with it the whole set; `dist-upgrade` and the daily check bring both."""

        self.world.publish(WITH_DESKTOP, needs={COMMON: NEW_DEPENDENCY})
        whole = {**self.taken(BUILT, WITH_DESKTOP), NEW_DEPENDENCY: "99"}
        without_set = self.taken(BUILT, WITH_DESKTOP - 1)
        for command, changed in (("upgrade", without_set), ("dist-upgrade", whole)):
            with self.subTest(command=command):
                self.assert_updated(command, BUILT, changed)
        self.world.publish(COMPLETE, needs={COMMON: NEW_DEPENDENCY})
        self.assert_updated(DAILY, BUILT, {**self.taken(BUILT, COMPLETE), NEW_DEPENDENCY: "99"})

    # --- something is missing --------------------------------------------------------------------------------------

    def test_a_floor_that_is_not_there_holds_the_set(self) -> None:
        """caramos-branding uses something new of caramos-ota 2 or caramos-artwork 2, so its floor is raised, and that
        of caramos-settings-common with it (FloorTests); the PPA does not have that package. The set waits, whoever
        asks, and goes in when it is there."""

        new = release_of(2)
        for missing, floor in ((OTA, f"{OTA} (>= 1.7.0.2~)"), (ARTWORK, f"{ARTWORK} (>= {artwork_version(2)})")):
            needs = {BRANDING: floor, COMMON: floor}
            there = {name: new[name] for name in INSTALLED[BUILT] if name not in (*SET, missing)}
            for way in WAYS:
                with self.subTest(missing=missing, way=way):
                    self.world.replace(BUILT, self.world.release(2, needs=needs, without=(missing,)))
                    # Without caramos-ota 2 the daily check has the list of release 1: it takes nothing at all.
                    waits = way == DAILY and missing == OTA
                    root = self.assert_updated(way, BUILT, {} if waits else there)
                    self.world.publish(COMPLETE, needs=needs)
                    self.assert_updated(way, BUILT, self.taken(BUILT, COMPLETE), root)
                    self.world.remove(root)

    def test_half_the_set_in_the_index(self) -> None:
        """The index has three of the six packages in release 2, the other three in release 1 or not at all. The daily
        check and `apt-get upgrade` keep the set back; caramos-ota 2 is there, so that the daily check wants the set.

        `apt-get dist-upgrade` keeps it back too while caramos-settings-common, which all the others need at their own
        version, is one of the missing. When it is there, apt removes the packages that cannot follow it, after the
        question that -y answers here. No Depends can stop that without a circle in the set. It is written down here
        and not a state of a real upload: the six come out of one build, and Launchpad publishes a build as a whole."""

        rest_of_two = {name: number for name, number in self.taken(BUILT, COMPLETE).items() if name not in SET}
        for half in ((BRANDING, COMMON, SETTINGS), (COMMON, SETTINGS, META), (SETTINGS, XFCE_SETTINGS, COMMON),
                     (META, XFCE_META, BRANDING), (SETTINGS, META, XFCE_SETTINGS)):
            missing = tuple(name for name in SIX if name not in half)
            new = self.world.release(2, without=missing)
            for old_there in (True, False):
                if old_there:
                    self.world.replace(BUILT, new)
                else:
                    self.world.ppa.publish(new)
                for way in WAYS:
                    with self.subTest(half=half, old_there=old_there, way=way):
                        if way == "dist-upgrade" and COMMON in half:
                            root = self.computer(BUILT)
                            self.person(way, root)
                            self.assert_removed_what_is_missing(root, missing)
                        else:
                            root = self.assert_updated(way, BUILT, rest_of_two)
                        self.world.remove(root)

    def assert_removed_what_is_missing(self, root: AptRoot, missing: tuple[str, ...]) -> None:
        """Of the set, what is still there is at release 2, finished; what is gone was missing, or needed that."""

        states = root.states()
        there = {name: states[name] for name in SET if states.get(name, ("rc",))[0] != "rc"}
        gone = set(SET) - set(there)
        self.assertEqual({name: ("ii", version(2)) for name in there}, there)
        self.assertEqual({META, *missing} & set(SET), gone)
        self.assert_content(root)

    def test_a_rebuilt_set_goes_in(self) -> None:
        """Launchpad needed caramos-desktop a second time: the set at 1.7.0.2-0caramos2, caramos-ota at
        1.7.0.2-0caramos1. The daily check takes it, on a computer at release 1 and on one that has 0caramos1."""

        rebuilt = {name: version(2, 2) for name in SET}
        self.world.publish(COMPLETE, revision=2)
        for machine, changed in ((BUILT, {**self.taken(BUILT, COMPLETE), **rebuilt}), (FRESH, rebuilt)):
            with self.subTest(machine=machine):
                self.assert_updated(DAILY, machine, changed)

    # --- the handover of a 1.x computer --------------------------------------------------------------------------

    def test_no_autoremove_takes_a_begun_handover_away(self) -> None:
        """apt unpacks caramos-artwork first and the metapackage last. dpkg dies at one of them, or three preinsts fail
        (a full drive), in the install that the handover's step makes: apt has marked none of the packages as
        automatically installed, so `apt-get autoremove` takes none, after that, after the repair and until the step
        ends. Then caramos-artwork alone is marked, as on the ISO. What is in dpkg's journal only, apt-mark does not
        see, and the log says so."""

        world, release = self.world, "1.7.0.2"
        packages = {ARTWORK, *SET}
        mint = [name_of(deb) for deb in world.packages.ubuntu(needed_by=SET) if name_of(deb) != ARTWORK]
        for how, where in (("kill", (ARTWORK,)), ("kill", (SETTINGS,)), ("kill", (META,)),
                           ("preinst", (BRANDING, SETTINGS, META))):
            with self.subTest(how=how, where=where):
                made = world.packages
                new = {name_of(deb): deb for deb in world.release(2)}
                new.update({name: made.empty(name, artwork_version(2), kill=True) if name == ARTWORK else
                            made.caramos(name, 2, kill=True) for name in where})
                world.ppa.publish([*new.values()])
                root = self.computer(OLD)
                root.apt_get("update")
                root.apt_get("install", OTA, *mint)     # everything of Mint is there, as on an installed computer
                engine = Engine(root, root.base.parent / f"{root.base.name}.log")
                with engine.running():
                    from caramos_ota import apt, auto_update, handover, own_apps, unfinished
                    from caramos_ota_update import handover_step

                    context = SimpleNamespace(log=lambda _line: None, run_command=lambda args, **options:
                                              apt.run_command(list(args), capture=True, **options))

                    def install() -> bool:
                        chosen = handover.choose_set(release, "cinnamon")
                        handover.begin(release, asked=chosen.asked, reinstall=(), without_meta=chosen.without_meta)
                        return apt.install_packages(list(chosen.asked), no_remove=True, options=handover_step._options())

                    with mock.patch.object(handover, "BEGUN", root.base / "var/lib/caramos-ota/handover-begun"):
                        with mock.patch.dict(os.environ, QA_FAIL_AT=how):
                            self.assertFalse(install())
                        self.assert_the_set_is_kept(root)
                        journal = root.journal()
                        self.assertEqual(how == "kill", bool(journal))
                        with mock.patch.object(own_apps, "log_warn"), \
                                mock.patch.object(auto_update, "log_warn") as warned:
                            auto_update.keep_handover_packages()
                        self.assertEqual(how == "kill", "apt does not see what dpkg has not finished" in
                                         " ".join(call.args[0] for call in warned.call_args_list))
                        unfinished.repair(downloaded_only=False)
                        self.assert_the_set_is_kept(root)
                        self.assertTrue(install(), root.states())
                        self.assert_the_set_is_kept(root)
                        handover_step._keep_the_packages(context, "cinnamon")
                self.assertEqual({name: "ii" for name in packages},
                                 {name: state for name, (state, _version) in root.states().items() if name in packages})
                self.assert_the_set_is_kept(root, automatic={ARTWORK})
                self.assert_content(root)
                world.remove(root)

    def assert_the_set_is_kept(self, root: AptRoot, automatic: set[str] = frozenset()) -> None:
        """apt has the automatic mark for these packages of the set alone, and autoremove takes none. (A real apt does
        nothing at all while dpkg's journal is there; the one here takes no lock, and so does not look.)"""

        marked = set(root.command("apt-mark", "showauto").stdout.split())
        self.assertEqual(set(automatic), marked & {ARTWORK, *SET})
        plan = root.apt_get("-s", "autoremove").stdout
        self.assertEqual([], [line for line in plan.splitlines() if line.startswith("Remv caramos-")])

    # --- the emergency stop ----------------------------------------------------------------------------------------

    def cut(self, machine: str, root: AptRoot, name: str, command: tuple[str, ...]) -> dict[str, tuple[str, str]]:
        """The computer, whose dpkg died while it unpacked `name`."""

        root.apt_get("update")
        result = root.apt_get(*command, check=False, QA_FAIL_AT="kill")
        states = root.states()
        self.assertEqual("iHR", states[name][0], f"{machine}: {states}\n{result.stdout}{result.stderr}")
        return states

    def test_a_withdrawn_engine(self) -> None:
        """Release 2 was complete, then caramos-ota 2 was taken off the PPA; the PPA keeps one version of a package, so
        it has no caramos-ota at all. Whoever has not updated keeps the caramos-ota of before, whoever has keeps
        release 2. Only a computer that was cut while it unpacked caramos-ota 2 can install nothing. Release 3 then
        goes in on all of them."""

        world = self.world
        machines: list[tuple[str, str, AptRoot]] = []

        def add(what: str, machine: str, root: AptRoot) -> AptRoot:
            machines.append((what, machine, root))
            return root

        world.publish(WITH_DESKTOP, OLD)
        self.assert_updated(DAILY, OLD, self.taken(OLD, WITH_DESKTOP), add("not updated", OLD, self.computer(OLD)))
        world.publish(WITH_DESKTOP)
        add("not updated", BUILT, self.computer(BUILT))
        self.assert_updated("upgrade", BUILT, self.taken(BUILT, WITH_DESKTOP),
                            add("the set by hand, caramos-ota 1", BUILT, self.computer(BUILT)))
        world.publish(COMPLETE)
        for machine in (OLD, BUILT):
            self.assert_updated(DAILY, machine, self.taken(machine, COMPLETE),
                                add("updated", machine, self.computer(machine)))
        add("from the ISO", FRESH, self.computer(FRESH))
        world.publish(COMPLETE, kill=OTA)
        cut = [(machine, self.computer(machine)) for machine in (OLD, BUILT)]
        for machine, root in cut:
            self.cut(machine, root, OTA, ("install", OTA))

        world.ppa.publish(world.release(2, without=(OTA,)))
        for what, machine, root in machines:
            with self.subTest(what, machine=machine):
                engine = OLD if root.states()[OTA][1] == OLD_OTA else BUILT
                self.assert_updated(DAILY, engine, {}, root)
        for machine, root in cut:
            with self.subTest("cut", machine=machine):
                # What apt asks for first; without it apt here does not look at what dpkg left unfinished (apt_root.py).
                root.command("dpkg", "--configure", "-a", check=False)
                before = root.states()
                root.apt_get("update")
                for command in (("install", BUSINESS), ("--fix-broken", "install"), ("dist-upgrade",)):
                    result = root.apt_get(*command, check=False)
                    self.assertNotEqual(0, result.returncode)
                    self.assertIn("needs to be reinstalled, but I can't find an archive for it", result.stderr)
                if machine == BUILT:
                    Engine(root, root.base.parent / f"{root.base.name}.log").check()
                self.assertEqual(before, root.states())

        world.ppa.publish(world.release(3))
        for what, machine, root in [*machines, *(("cut", machine, root) for machine, root in cut)]:
            with self.subTest(f"{what}, then release 3", machine=machine):
                engine = OLD if root.states()[OTA][1] == OLD_OTA else BUILT
                self.assert_updated(
                    DAILY, engine, {name: release_of(3)[name] for name in INSTALLED[machine]}, root)

    # --- a power cut between two uploads ---------------------------------------------------------------------------

    def test_a_cut_in_the_middle_then_the_next_check(self) -> None:
        """The set is on the PPA, caramos-ota 2 is not yet; the power goes off while a person's `apt-get upgrade`
        unpacks the set. The caramos-ota that is there may not go above its list: a check in this state brings the set
        to one version when only the package that was cut is missing, else it changes nothing and says so. The first
        check that finds caramos-ota 2 brings all of release 2. A person does not have to wait for it: the two commands
        that apt asks for, `dpkg --configure -a` and `apt-get --fix-broken install`, finish the set at once."""

        world = self.world
        for name in SET:
            with self.subTest(cut_in=name):
                world.publish(WITH_DESKTOP, kill=name)
                root = self.computer(BUILT)
                before = root.states()
                cut = self.cut(BUILT, root, name, ("upgrade",))
                by_hand = root.copy(root.base.parent / f"{root.base.name}-by-hand")
                self.addCleanup(world.remove, by_hand)
                text = self.daily_check(BUILT, root)
                states = root.states()
                if {package: states.get(package) for package in SET} == {package: cut[package] for package in SET}:
                    self.assertEqual(set(before), set(states))
                    self.assertIn("They go in with caramos-ota's next version", text)
                else:
                    self.assert_set_finished(root, before, text)
                world.publish(COMPLETE, kill=name)
                text = self.daily_check(BUILT, root)
                self.assert_computer(root, before, self.taken(BUILT, COMPLETE), text)

                by_hand.command("dpkg", "--configure", "-a", check=False)
                by_hand.apt_get("--fix-broken", "install")
                self.assert_set_finished(by_hand, before)
                for computer in (root, by_hand):
                    world.remove(computer)

    def assert_set_finished(self, root: AptRoot, before: dict[str, tuple[str, str]], text: str = "") -> None:
        """The set at release 2 and the rest as before; caramos-artwork 2 when dpkg had unpacked it before the cut."""

        artwork = root.states()[ARTWORK][1]
        self.assertIn(artwork, (artwork_version(1), artwork_version(2)))
        self.assert_computer(root, before, {**{name: version(2) for name in SET}, ARTWORK: artwork}, text)


class FloorTests(unittest.TestCase):
    def test_every_floor_is_in_settings_common_too(self) -> None:
        """caramos-settings-common has every condition on caramos-ota and caramos-artwork that another package of the
        set has. All the others need it at their own version, so while the PPA lacks what it asks for, the whole set
        waits. A floor in caramos-branding alone is not enough: `apt-get dist-upgrade` then takes the new
        caramos-settings-common and removes caramos-branding and the metapackage (seen here, 23/12/2026)."""

        floors = {}
        for deb in harness.debs():
            depends = run(["dpkg-deb", "--showformat=${Depends}", "-W", str(deb)]).stdout
            clauses = {clause.strip() for clause in depends.split(",")}
            floors[name_of(deb)] = {clause for clause in clauses if re.match(rf"({OTA}|{ARTWORK})\b", clause)}
        self.assertEqual(set(SIX), set(floors))
        self.assertEqual({}, {name: found - floors[COMMON] for name, found in floors.items() if found - floors[COMMON]})


if __name__ == "__main__":
    unittest.main()
