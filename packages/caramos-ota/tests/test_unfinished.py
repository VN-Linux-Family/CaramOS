"""What a power cut left unfinished in the CaramOS packages is repaired first (caramos_ota.unfinished, design 4.1.3).

Every command is faked, with the outputs that noble's apt 2.8 and dpkg 1.22 gave for the cuts of the plan's table. The
same cuts against the real apt and dpkg are in packages/caramos-desktop/tests/test_apt_repair.py."""

from __future__ import annotations

import errno
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import apt, app_center, auto_update, own_apps, release_packages, rollout, unfinished
from caramos_ota.own_apps import Simulation

OLD, NEW, NEXT = "1.7.0.1-0caramos1", "1.7.0.2-0caramos1", "1.7.0.3-0caramos1"
SET = ("caramos-branding", "caramos-settings-common", "caramos-settings-cinnamon", "caramos-desktop-cinnamon")
PPA = frozenset({*SET, "caramos-ota", "caramos-business", "fcitx5", "fcitx5-lotus"})
CHECK_OK = (0, "Reading package lists...\nBuilding dependency tree...\nReading state information...\n", "")
ADOPT = ".caramos-adopt"
# What a cut inside the unpack of caramos-artwork leaves of the input method and the defaults (design 4.5, H15): the
# adoption of caramos-settings-common set them aside, and its postinst has not run yet. path -> (content, mode).
TYPING = {
    "/etc/profile.d/caramos-fcitx5.sh": ("export XMODIFIERS=@im=fcitx\n", 0o644),
    "/etc/xdg/autostart/org.fcitx.Fcitx5.desktop": ("[Desktop Entry]\nExec=fcitx5\n", 0o644),
    "/etc/xdg/autostart/caramos-fcitx5-lotus-enable.desktop": ("[Desktop Entry]\nExec=lotus\n", 0o600),
    "/etc/dconf/profile/user": ("user-db:user\nsystem-db:local\n", 0o644),
    "/etc/apt/sources.list.d/fcitx5-lotus.list": ("deb https://lotus.example/ noble main\n", 0o640),
}


def cut_in_the_unpack(root: Path) -> None:
    """Every file of TYPING exists only as <file>.caramos-adopt under root."""

    for path, (content, mode) in TYPING.items():
        aside = root / f"{path.lstrip('/')}{ADOPT}"
        aside.parent.mkdir(parents=True, exist_ok=True)
        aside.write_text(content, encoding="utf-8")
        aside.chmod(mode)


def login_finds(root: Path) -> dict[str, tuple[str, int]]:
    """What a login would read: path -> (content, mode) of each file of TYPING found under its own name."""

    found = {}
    for path in TYPING:
        file = root / path.lstrip("/")
        if file.is_file() and not file.is_symlink():
            found[path] = (file.read_text(encoding="utf-8"), stat.S_IMODE(file.stat().st_mode))
    return found


def check_output(*lines: str) -> tuple[int, str, str]:
    """What apt-get check says when dependencies are broken."""

    return (100, "Reading package lists...\nBuilding dependency tree...\nReading state information...\n"
                 "You might want to run 'apt --fix-broken install' to correct these.\n"
                 "The following packages have unmet dependencies:\n" + "".join(f" {line}\n" for line in lines),
            "E: Unmet dependencies. Try 'apt --fix-broken install' with no packages (or specify a solution).\n")


def listing(packages: dict[str, tuple[str, str]]) -> str:
    """dpkg-query -W -f='${binary:Package}|${db:Status-Abbrev}|${Version}\\n'."""

    return "".join(f"{name}|{abbreviation.ljust(3)}|{version}\n" for name, (abbreviation, version) in packages.items())


def newer(left: str, right: str) -> bool:
    """dpkg's order for the numbers in these tests: 1.7.0.2-0caramos2 < 1.7.0.2+ (a limit) < 1.7.0.3-0caramos1."""

    def key(version: str) -> tuple[list[int], bool, int]:
        number, _, revision = version.partition("-0caramos")
        return [int(part) for part in number.removesuffix("+").split(".")], number.endswith("+"), int(revision or 0)

    return key(left) > key(right)


class Machine(unittest.TestCase):
    """A computer whose dpkg database is self.dpkg, cut while it upgraded the set from OLD to NEW. caramos-ota NEW is
    installed and lists NEW for the set; the PPA offers self.offered for each package. What --fix-broken would do is
    self.fix (a Simulation); what the commands did is in self.done."""

    def setUp(self) -> None:
        self.dpkg: dict[str, tuple[str, str]] = {"caramos-ota": ("ii", NEW), "bash": ("ii", "5.2")}
        self.check: tuple[int, str, str] | None = None     # None: whatever the database says
        self.offered: dict[str, str] = {name: NEW for name in SET}
        self.fix = Simulation(True, {}, frozenset())
        self.held: set[str] = set()
        self.done: list = []
        self.logged: list[tuple[str, str]] = []
        self.busy = lambda: False       # whether another program is at work now; self.done says how far the repair is
        self.install_works = True
        self.options: list[tuple[str, ...]] = []       # apt-get's own options of each install
        self.journal = False
        self.after_fix = lambda: self.dpkg.update({name: ("ii", NEW) for name in SET})
        # dpkg --configure -a: what of the set is unpacked or half-configured is configured; nothing happens for "R".
        self.after_configure = lambda: self.dpkg.update({name: ("ii", version) for name, (state, version)
                                                         in self.dpkg.items() if state in ("iU", "iF") and name in SET})
        self.reinstalled = lambda spec: self.dpkg.update({spec.partition("=")[0]: ("ii", spec.partition("=")[2])})
        self.root = Path(tempfile.mkdtemp(prefix="caramos-unfinished-root-"))
        self.addCleanup(subprocess.run, ["rm", "-r", "--", str(self.root)], check=False)
        self.list = release_packages.parse({"schema": 1, "release": "1.7.0", "with_this_release": list(SET),
                                            "packages": {"caramos-business": "0.5.0", "fcitx5": "5.1.8"},
                                            "may_remove": {}})
        for target, name, value in (
                (unfinished, "is_root", lambda: True),
                (unfinished, "run_command", self.command),
                (unfinished, "finish_interrupted_dpkg", self.finish),
                (apt, "repair_dpkg", self.configure),
                (unfinished, "is_installed", lambda name, version="": self.dpkg.get(name) == ("ii", version)),
                (unfinished, "install_packages", self.install),
                (unfinished, "log_info", lambda text: self.logged.append(("info", text))),
                (unfinished, "log_warn", lambda text: self.logged.append(("warn", text))),
                (auto_update, "apt_busy", lambda *_locks: self.busy()),
                (own_apps, "simulate", self.simulate),
                (own_apps, "ppa_package_names", lambda: set(PPA)),
                (own_apps, "ppa_candidates", lambda names: {name: self.offered[name] for name in names
                                                           if name in self.offered}),
                (own_apps, "installed_engine", lambda: self.dpkg["caramos-ota"][1]),
                (own_apps, "held_packages", lambda: self.held),
                (own_apps, "auto_installed", lambda names: {name for name in names if name == "fcitx5-lotus"}),
                (own_apps, "mark_auto", lambda names: self.done.append(("mark auto", *names))),
                (own_apps, "version_gt", newer),
                (app_center, "update_app_center", self.app_center),
                (release_packages, "load", lambda: self.list),
                (rollout, "decide", mock.Mock(side_effect=AssertionError("the gate was asked"))),
                (unfinished, "ROOT", self.root)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        environment = mock.patch.dict(os.environ, {apt.CONFIGURED_ENV: ""})
        environment.start()
        self.addCleanup(environment.stop)

    # --- the faked commands -----------------------------------------------------------------------------------------

    def command(self, args: list[str], **_options: object) -> subprocess.CompletedProcess[str]:
        self.done.append(tuple(args[:2]) if args[0] == "dpkg-query" else tuple(args))
        if args[0] == "dpkg-query":
            return subprocess.CompletedProcess(args, 0, listing(self.dpkg), "")
        if args == ["apt-get", "-o", "Debug::NoLocking=1", "check"]:
            code, out, err = self.check or self.apt_check()
            return subprocess.CompletedProcess(args, code, out, err)
        raise AssertionError(f"unexpected command {args}")

    def apt_check(self) -> tuple[int, str, str]:
        """The set depends on itself with (= version)."""

        versions = {name: self.dpkg.get(name, ("", ""))[1] for name in SET}
        lines = [f"{name} : Depends: caramos-settings-common (= {versions[name]}) but "
                 f"{versions['caramos-settings-common']} is installed"
                 for name in SET if name in self.dpkg and versions[name] != versions["caramos-settings-common"]]
        return check_output(*lines) if lines else CHECK_OK

    def finish(self) -> bool:
        if self.journal:
            self.done.append("dpkg --configure -a (journal)")
            self.journal = False
        return True

    def configure(self) -> bool:
        self.done.append("dpkg --configure -a")
        self.after_configure()
        return True

    def simulate(self, specs: list[str], *, reinstall: bool = False, downloaded_only: bool = False,
                 fix_broken: bool = False) -> Simulation:
        self.done.append(("simulate", *specs, *(["--reinstall"] if reinstall else []),
                          *(["--no-download"] if downloaded_only else []), *(["--fix-broken"] if fix_broken else [])))
        if fix_broken:
            return self.fix
        return Simulation(True, dict(spec.split("=", 1) for spec in specs), frozenset())

    def install(self, packages: list[str], **options: object) -> bool:
        flags = [f"--{name.replace('_', '-')}" for name, value in sorted(options.items())
                 if value is True or name == "options" and value]
        self.done.append(("install", *packages, *flags))
        self.options.append(options.get("options", ()))
        if not self.install_works:
            return False
        if options.get("fix_broken"):
            self.after_fix()
        for spec in packages:
            self.reinstalled(spec)
        return True

    def app_center(self, **options: object) -> str:
        self.done.append(("App Center", options))
        self.dpkg["caramos-app-center"] = ("ii", "1.5.0")
        return "updated"

    # --- helpers ----------------------------------------------------------------------------------------------------

    def repair(self, *, downloaded_only: bool = False, same_check: bool = False) -> tuple[bool, dict[str, str]]:
        """The repair at the start of a check; same_check: a later one of the same check."""

        self.done.clear()
        self.logged.clear()
        self.options.clear()
        if not same_check:
            os.environ[apt.CONFIGURED_ENV] = ""
        return unfinished.repair(downloaded_only=downloaded_only)

    def changes(self) -> list:
        return [step for step in self.done if isinstance(step, tuple) and step[0] in ("install", "App Center")
                or step == "dpkg --configure -a"]

    def warnings(self) -> list[str]:
        return [text for level, text in self.logged if level == "warn"]

    def cut(self, abbreviation: str, at: str) -> None:
        """The set went from OLD to NEW and dpkg was killed while it unpacked `at`."""

        index = SET.index(at)
        for name in SET[:index]:
            self.dpkg[name] = ("ii", NEW)
        self.dpkg[at] = (abbreviation, OLD)
        for name in SET[index + 1:]:
            self.dpkg[name] = ("ii", OLD)
        self.fix = Simulation(True, {name: NEW for name in SET[index:]}, frozenset())


class ReadTests(Machine):
    def test_nothing_unfinished_costs_two_commands(self) -> None:
        self.dpkg.update({name: ("ii", NEW) for name in SET})
        self.assertEqual((False, {}), self.repair())
        self.assertEqual([("dpkg-query", "-W"), ("apt-get", "-o", "Debug::NoLocking=1", "check")], self.done)
        self.assertEqual([], self.logged)

    def test_states_are_read(self) -> None:
        self.dpkg = {"a": ("iHR", "1"), "b": ("hHR", "2"), "c": ("rH", "3"), "d": ("iU", "4"), "e": ("iF", "5"),
                     "f": ("iW", "6"), "g": ("it", "7"), "libx:i386": ("iU", "8"), "ok": ("ii", "9"),
                     "gone": ("rc", "1"), "held": ("hi", "1"), "reinstreq": ("iiR", "2")}
        self.assertEqual({"a": ("iHR", "1"), "b": ("hHR", "2"), "c": ("rH", "3"), "d": ("iU", "4"), "e": ("iF", "5"),
                          "f": ("iW", "6"), "g": ("it", "7"), "libx": ("iU", "8"), "reinstreq": ("iiR", "2")},
                         unfinished.states())

    def test_apt_get_check_is_read(self) -> None:
        for output, expected in (
                (check_output("caramos-desktop-cinnamon : Depends: caramos-branding (= 2) but 1 is installed",
                              "               Depends: caramos-settings-cinnamon (= 2) but 1 is installed",
                              "pkexec : Depends: libpolkit-agent-1-0 (= 124-2ubuntu1.24.04.3) but "
                              "124-2ubuntu1.24.04.2 is installed"),
                 (False, frozenset({"caramos-desktop-cinnamon", "pkexec"}))),
                (check_output("libfoo:i386 : Depends: libbar:i386 (= 2) but 1 is installed"),
                 (False, frozenset({"libfoo"}))),
                ((100, "", "E: The package caramos-app-center needs to be reinstalled, but I can't find an archive "
                           "for it.\n"), (False, frozenset())),
                (CHECK_OK, (True, frozenset()))):
            with self.subTest(expected=expected):
                self.check = output
                self.assertEqual(expected, unfinished.dependencies())


class SetTests(Machine):
    def test_all_installed_but_apt_disagrees(self) -> None:
        """The cut between two packages: every package `ii`, dpkg --audit silent, only apt-get check sees it."""

        self.dpkg.update({"caramos-branding": ("ii", NEW), "caramos-settings-common": ("ii", NEW),
                          "caramos-settings-cinnamon": ("ii", OLD), "caramos-desktop-cinnamon": ("ii", OLD)})
        self.fix = Simulation(True, {"caramos-settings-cinnamon": NEW, "caramos-desktop-cinnamon": NEW}, frozenset())
        self.assertEqual((True, {}), self.repair())
        self.assertEqual([("simulate", "--fix-broken"), ("install", "--fix-broken", "--no-remove", "--options")],
                         [step[:4] if step[0] == "install" else step for step in self.done
                          if isinstance(step, tuple) and step[0] in ("simulate", "install")])
        self.assertEqual({name: ("ii", NEW) for name in SET}, {name: self.dpkg[name] for name in SET})

    def test_every_cut_of_the_set(self) -> None:
        """The set as this fake knows it; which package dpkg unpacks first is the real apt's (test_apt_repair.py)."""

        for at in SET[1:]:
            for abbreviation in ("iHR", "iU"):
                with self.subTest(at=at, abbreviation=abbreviation):
                    self.cut(abbreviation, at)
                    self.assertEqual((True, {}), self.repair())
                    self.assertEqual(["dpkg --configure -a"], self.changes()[:1])
                    self.assertEqual({name: ("ii", NEW) for name in SET}, {name: self.dpkg[name] for name in SET})

    def test_the_set_was_built_again_since(self) -> None:
        """The PPA has -0caramos2 of the installed release now: the repair takes the whole set there."""

        rebuilt = NEW.replace("-0caramos1", "-0caramos2")
        self.cut("iHR", "caramos-settings-common")
        self.offered = {name: rebuilt for name in SET}
        self.fix = Simulation(True, dict.fromkeys(SET, rebuilt), frozenset())
        self.after_fix = lambda: self.dpkg.update({name: ("ii", rebuilt) for name in SET})
        self.assertEqual((True, {}), self.repair())
        self.assertIn("install", [step[0] for step in self.changes()])
        self.assertEqual([], self.warnings())
        self.assertEqual({name: ("ii", rebuilt) for name in SET}, {name: self.dpkg[name] for name in SET})

    def test_dpkg_configure_is_enough_sometimes(self) -> None:
        self.dpkg.update({name: ("ii", NEW) for name in SET})
        self.dpkg["caramos-desktop-cinnamon"] = ("iU", NEW)
        self.after_configure = lambda: self.dpkg.update({"caramos-desktop-cinnamon": ("ii", NEW)})
        self.assertEqual((True, {}), self.repair())
        self.assertEqual(["dpkg --configure -a"], self.changes())
        self.assertIn(("info", "dpkg --configure -a finished the CaramOS packages"), self.logged)

    def test_a_package_of_someone_else_is_left_alone(self) -> None:
        self.dpkg.update({name: ("ii", NEW) for name in SET})
        self.dpkg["nvidia-dkms-470"] = ("iF", "470.256")
        for check in (CHECK_OK, check_output("nvidia-driver-470 : Depends: nvidia-dkms-470 (= 470.256)")):
            with self.subTest(check=check[0]):
                self.check = check
                self.assertEqual((False, {}), self.repair())
                self.assertEqual([], self.changes())
                self.assertEqual([], [step for step in self.done if step[0] == "simulate"])

    def test_busy_apt_does_nothing(self) -> None:
        """Nothing was looked at, so the later calls of the same check look again (True)."""

        self.cut("iHR", "caramos-settings-common")
        self.busy = lambda: True
        self.journal = True
        self.assertEqual((True, {}), self.repair())
        self.assertEqual([], self.done)
        self.busy = lambda: False
        self.assertEqual((True, {}), self.repair(same_check=True))
        self.assertEqual({name: ("ii", NEW) for name in SET}, {name: self.dpkg[name] for name in SET})

    def test_a_program_that_starts_during_the_look(self) -> None:
        """Another program's install makes a healthy set look cut: nothing is done, and no package is named, which
        would let the computer skip its turn in the rollout."""

        self.busy = lambda: ("dpkg-query", "-W") in self.done
        for name in ("caramos-app-center", "caramos-settings-common"):
            with self.subTest(name):
                self.dpkg.update({name: ("ii", NEW) for name in SET})
                if name in SET:
                    self.cut("iHR", name)
                else:
                    self.dpkg[name] = ("iHR", "1.4.3")
                self.assertEqual((True, {}), self.repair())
                self.assertEqual([], self.changes())
                self.dpkg.pop("caramos-app-center", None)

    def test_a_program_that_starts_after_the_simulation(self) -> None:
        """What it installs was not simulated: apt-get is not started. When it starts even later, apt-get does not wait
        for its lock (DPkg::Lock::Timeout=0), or it would work out another transaction than the one looked at."""

        def simulated() -> bool:
            return any(step[0] == "simulate" for step in self.done)

        self.dpkg.update({name: ("ii", NEW) for name in SET})
        alone = {"caramos-business": ("iHR", "0.5.0")}
        self.offered["caramos-business"] = "0.5.0"
        for case in ("--fix-broken", "--reinstall", "the next release"):
            with self.subTest(case):
                self.dpkg.pop("caramos-business", None)
                self.dpkg.update({name: ("ii", NEW) for name in SET})
                if case == "--reinstall":
                    self.dpkg.update(alone)
                else:
                    self.cut("iHR", "caramos-settings-common")
                if case == "the next release":
                    self.offered.update({name: NEXT for name in SET})
                    self.fix = Simulation(True, {name: NEXT for name in SET[1:]}, frozenset())
                self.busy = simulated
                self.assertEqual((True, {}), self.repair())
                self.assertTrue(simulated())
                self.assertEqual(["dpkg --configure -a"], self.changes())
                self.busy = lambda: False
                self.offered.update({name: NEW for name in SET})
        self.dpkg.update({name: ("ii", NEW) for name in SET} | alone)
        self.repair()
        self.assertEqual([own_apps.KEEP_UNNEEDED + own_apps.DO_NOT_WAIT], self.options)
        self.cut("iHR", "caramos-settings-common")
        self.repair()
        self.assertEqual(own_apps.KEEP_UNNEEDED + own_apps.DO_NOT_WAIT, self.options[0])

    def test_without_a_list_of_the_ppa_it_looks_again_later(self) -> None:
        """After a power cut APT may have no list of the PPA until apt-get update: nothing says which packages are
        CaramOS's. A computer where nothing is unfinished does not need the list."""

        self.cut("iHR", "caramos-settings-common")
        for answer in (dict(return_value=set()), dict(side_effect=OSError("cannot be read"))):
            with self.subTest(answer), mock.patch.object(own_apps, "ppa_package_names", **answer):
                self.assertEqual((True, {}), self.repair())
                self.assertEqual([], self.changes())
                self.assertEqual(1, len(self.warnings()), self.logged)
        self.assertEqual((True, {}), self.repair(same_check=True))
        self.assertEqual("ii", self.dpkg["caramos-settings-common"][0])
        with mock.patch.object(own_apps, "ppa_package_names", return_value=set()):
            self.assertEqual((False, {}), self.repair())

    def test_dpkg_configure_runs_once_in_a_check(self) -> None:
        """A package of the PPA whose script fails: dpkg --configure -a would also build every driver again."""

        self.dpkg.update({name: ("ii", NEW) for name in SET})
        self.dpkg["fcitx5"] = ("iF", "5.1.8")
        self.assertEqual((True, {}), self.repair())
        self.assertEqual(["dpkg --configure -a"], self.changes())
        for _later in range(2):
            self.assertEqual((True, {}), self.repair(same_check=True))
            self.assertEqual([], self.changes())
        self.repair()
        self.assertEqual(["dpkg --configure -a"], self.changes())

    def test_a_failed_install_is_one_line_in_the_log(self) -> None:
        self.install_works = False
        self.cut("iHR", "caramos-settings-common")
        self.assertEqual((True, {}), self.repair())
        self.assertEqual(["apt-get --fix-broken install failed; CaramOS packages are still broken"], self.warnings())
        self.dpkg.update({name: ("ii", NEW) for name in SET})
        self.dpkg["caramos-business"] = ("iHR", "0.5.0")
        self.offered["caramos-business"] = "0.5.0"
        self.assertEqual((True, {}), self.repair())
        self.assertEqual(["caramos-business 0.5.0 was not installed again: apt-get failed"], self.warnings())

    def test_the_journal_comes_first(self) -> None:
        self.cut("iHR", "caramos-settings-common")
        self.journal = True
        self.repair()
        self.assertEqual("dpkg --configure -a (journal)", self.done[0])

    def test_no_gate_is_asked(self) -> None:
        """rollout.decide raises AssertionError in every test here; also when the release stands at 0%."""

        self.cut("iHR", "caramos-branding")
        self.assertEqual((True, {}), self.repair())
        self.assertFalse(rollout.decide.called)

    def test_what_fix_broken_may_not_do(self) -> None:
        removal = Simulation(True, {"caramos-settings-common": NEW}, frozenset({"caramos-settings-xfce"}))
        cases = {
            "remove a package": (removal, None),
            "change caramos-ota": (Simulation(True, {"caramos-settings-common": NEW, "caramos-ota": NEXT},
                                              frozenset()), None),
            "change the App Center": (Simulation(True, {"caramos-settings-common": NEW, "caramos-app-center": "1.6"},
                                                 frozenset()), None),
            "go above the list": (Simulation(True, {"caramos-settings-common": NEXT}, frozenset()), None),
            "change Ubuntu while someone else is broken": (
                Simulation(True, {"caramos-settings-common": NEW, "libpolkit-agent-1-0": "124-3"}, frozenset()),
                "pkexec"),
            "what apt cannot do": (Simulation(False, {}, frozenset()), None),
        }
        for case, (simulation, foreign) in cases.items():
            with self.subTest(case):
                self.cut("iHR", "caramos-settings-common")
                self.check = None
                if foreign:
                    self.dpkg[foreign] = ("iU", "124-3")
                    self.check = check_output("caramos-desktop-cinnamon : Depends: caramos-settings-common (= 1)",
                                              f"{foreign} : Depends: libpolkit-agent-1-0 (= 124-3)")
                if case == "go above the list":
                    self.offered["caramos-settings-common"] = NEXT
                self.fix = simulation
                before = dict(self.dpkg)
                self.assertEqual(True, self.repair()[0])
                self.assertEqual(["dpkg --configure -a"], self.changes())
                self.assertEqual(before, self.dpkg)
                self.assertTrue(any(text.startswith("CaramOS packages are broken (") and "not repaired now: " in text
                                    for text in self.warnings()), self.logged)
                self.dpkg.pop(foreign or "", None)
                self.offered["caramos-settings-common"] = NEW

    def test_fix_broken_with_nothing_to_do_is_not_a_repair(self) -> None:
        self.cut("iU", "caramos-settings-common")
        self.fix = Simulation(True, {}, frozenset())
        self.assertEqual((True, {}), self.repair())
        self.assertEqual(["dpkg --configure -a"], self.changes())
        self.assertEqual(1, len(self.warnings()), self.logged)
        self.assertRegex(self.warnings()[0], r"^CaramOS packages are broken \(caramos-[a-z, -]+\); not repaired now: "
                                             "apt-get --fix-broken install finds nothing to do$")

    def test_ubuntu_dependencies_come_along_when_only_caramos_is_broken(self) -> None:
        self.cut("iHR", "caramos-settings-common")
        self.fix = Simulation(True, {**self.fix.installs, "libnew1": "2.0"}, frozenset())
        self.assertEqual((True, {}), self.repair())
        self.assertIn("install", [step[0] for step in self.changes()])

    def test_in_a_begun_handover_mints_package_is_ours_to_repair(self) -> None:
        """The handover brings mint-meta-xfce back with the plugin that caramos-settings-xfce needs; the plugin's
        unpack failed. Nobody else would bring it in, and apt refuses every install until it is there."""

        self.cut("iU", "caramos-settings-common")
        self.dpkg["mint-meta-xfce"] = ("iU", "2025.12.15")
        self.check = check_output("caramos-desktop-cinnamon : Depends: caramos-settings-common (= 1)",
                                  "mint-meta-xfce : Depends: xfce4-whiskermenu-plugin")
        self.fix = Simulation(True, {**self.fix.installs, "xfce4-whiskermenu-plugin": "2.8.3"}, frozenset())
        for begun in (False, True):
            with self.subTest(begun=begun), mock.patch.object(auto_update, "handover_begun", lambda: begun):
                self.assertEqual((True, {}), self.repair())
                self.assertEqual(begun, "install" in [step[0] for step in self.changes()], self.logged)

    def test_it_waits_for_the_next_release(self) -> None:
        """The PPA offers the next release: above the list; with caramos-ota and the PPA free it is fine, so its
        packages go in with caramos-ota's next version, a new Ubuntu dependency too, but not caramos-ota itself."""

        self.cut("iHR", "caramos-settings-common")
        self.offered = {name: NEXT for name in SET} | {"caramos-ota": NEXT}
        self.fix = Simulation(True, {**{name: NEXT for name in SET[1:]}, "libnew1": "2.0", "caramos-ota": NEXT},
                              frozenset())
        broken, result = self.repair()
        self.assertTrue(broken)
        self.assertEqual({**{name: NEXT for name in SET[1:]}, "libnew1": "2.0"}, result)
        self.assertEqual(["dpkg --configure -a"], self.changes())

    def test_what_the_next_release_cannot_repair_is_not_in_the_result(self) -> None:
        self.cut("iHR", "caramos-settings-common")
        self.offered = {name: NEXT for name in SET}
        for case, simulation in (("a removal", Simulation(True, {"caramos-settings-common": NEXT},
                                                           frozenset({"caramos-settings-xfce"}))),
                                 ("apt refuses", Simulation(False, {}, frozenset())),
                                 ("the App Center", Simulation(True, {"caramos-settings-common": NEXT,
                                                                      "caramos-app-center": "1.6"}, frozenset()))):
            with self.subTest(case):
                self.fix = simulation
                self.assertEqual((True, {}), self.repair())

    def test_downloaded_only(self) -> None:
        self.cut("iHR", "caramos-settings-common")
        self.dpkg["caramos-app-center"] = ("iHR", "1.4.3")
        self.fix = Simulation(True, {name: NEW for name in SET[1:]}, frozenset())
        self.repair(downloaded_only=True)
        apt_steps = [step for step in self.done if isinstance(step, tuple) and step[0] in ("simulate", "install")]
        self.assertTrue(apt_steps)
        for step in apt_steps:
            self.assertIn("--no-download" if step[0] == "simulate" else "--downloaded-only", step)
        self.assertNotIn("App Center", [step[0] for step in self.done if isinstance(step, tuple)])

    def test_a_repair_that_raises_is_no_error_of_the_check(self) -> None:
        self.cut("iHR", "caramos-settings-common")
        for name in ("ppa_package_names", "ppa_candidates", "installed_engine"):
            with self.subTest(name), mock.patch.object(own_apps, name, side_effect=OSError("no PPA list")):
                found, result = self.repair()
                self.assertEqual({}, result)
                self.assertIn("CaramOS packages not repaired: no PPA list", self.warnings())
        with mock.patch.object(release_packages, "load", side_effect=release_packages.ReleasePackagesError("bad")):
            self.assertEqual((True, {}), self.repair())
        with mock.patch.object(unfinished, "states", side_effect=OSError("dpkg-query failed")):
            self.assertEqual((True, {}), self.repair(), "it could not look: the next call of the check looks again")


class ReinstallTests(Machine):
    def test_a_cut_fresh_install_needs_reinstall(self) -> None:
        """A stand-alone package with R at the version the PPA offers: apt says "already the newest version"."""

        self.dpkg.update({name: ("ii", NEW) for name in SET})
        self.dpkg.update({"caramos-business": ("iHR", "0.5.0"), "fcitx5-lotus": ("iHR", "3.5.7")})
        self.offered.update({"caramos-business": "0.5.0", "fcitx5-lotus": "3.5.7"})
        self.list = release_packages.parse({"schema": 1, "release": "1.7.0", "with_this_release": list(SET),
                                            "packages": {"caramos-business": "0.5.0", "fcitx5-lotus": "3.5.7"},
                                            "may_remove": {}})
        self.assertEqual((True, {}), self.repair())
        self.assertEqual([("install", "caramos-business=0.5.0", "--no-remove", "--options", "--reinstall"),
                          ("install", "fcitx5-lotus=3.5.7", "--no-remove", "--options", "--reinstall")],
                         [step for step in self.changes() if step[0] == "install"])
        self.assertIn(("simulate", "caramos-business=0.5.0", "--reinstall"), self.done)
        self.assertIn(("mark auto", "fcitx5-lotus"), self.done)
        self.assertEqual("ii", self.dpkg["caramos-business"][0])

    def test_held_removed_and_ubuntus_are_left_alone(self) -> None:
        self.dpkg.update({name: ("ii", NEW) for name in SET})
        self.dpkg.update({"caramos-business": ("iHR", "0.5.0"), "fcitx5": ("rH", "5.1.8"),
                          "fcitx5-lotus": ("iHR", "3.5.7")})
        self.held = {"caramos-business"}
        self.offered.pop("fcitx5-lotus", None)          # Ubuntu offers a newer one: not the PPA's candidate
        self.offered["fcitx5"] = "5.1.8"
        self.assertEqual((True, {}), self.repair())
        self.assertEqual(["dpkg --configure -a"], self.changes())
        self.assertEqual(3, len([text for text in self.warnings() if "not repaired now" in text]), self.logged)

    def test_a_removal_that_was_cut_is_not_undone(self) -> None:
        """dpkg --remove leaves "rH", dpkg --purge and apt purge "pH"; the App Center too."""

        self.dpkg.update({name: ("ii", NEW) for name in SET})
        self.offered["caramos-business"] = "0.5.0"
        for abbreviation in ("rH", "rHR", "pH", "pHR"):
            for name in ("caramos-business", "caramos-app-center"):
                with self.subTest(name=name, abbreviation=abbreviation):
                    self.dpkg[name] = (abbreviation, "0.5.0")
                    self.repair()
                    changes = [step for step in self.changes() if step[0] in ("install", "App Center")]
                    if name == "caramos-app-center" and abbreviation.endswith("R"):
                        # dpkg removes it only after a reinstall, and apt refuses everything until then.
                        self.assertEqual([("App Center", {"reinstall": True})], changes)
                        self.assertEqual("ii", self.dpkg[name][0])
                    else:
                        self.assertEqual([], changes)
                        self.assertEqual((abbreviation, "0.5.0"), self.dpkg[name])
                        self.assertEqual([f"CaramOS packages are broken ({name}); not repaired now: it is to be "
                                          "removed"], self.warnings())
                    del self.dpkg[name]

    def test_a_hold_that_only_dpkg_tells(self) -> None:
        """apt-mark showhold failed: held_packages() is empty."""

        self.dpkg.update({name: ("ii", NEW) for name in SET})
        self.dpkg["caramos-business"] = ("hHR", "0.5.0")
        self.offered["caramos-business"] = "0.5.0"
        self.assertEqual((True, {}), self.repair())
        self.assertEqual(["dpkg --configure -a"], self.changes())
        self.assertIn("it is held", self.warnings()[0])

    def test_a_half_installed_engine_is_left_to_the_self_update(self) -> None:
        self.dpkg.update({name: ("ii", NEW) for name in SET})
        self.dpkg["caramos-ota"] = ("iHR", OLD)
        self.offered["caramos-ota"] = NEW
        self.assertEqual((True, {"caramos-ota": NEW}), self.repair())
        self.assertEqual(["dpkg --configure -a"], self.changes())
        self.offered["caramos-ota"] = OLD
        self.assertEqual((True, {}), self.repair())

    def test_a_half_installed_app_center(self) -> None:
        """No repository offers it: its signed release goes in with dpkg (update_app_center(reinstall=True)), before
        the set."""

        self.cut("iHR", "caramos-settings-common")
        self.dpkg["caramos-app-center"] = ("iHR", "1.4.3")
        self.assertEqual((True, {}), self.repair())
        self.assertEqual(("App Center", {"reinstall": True}), self.changes()[0])
        self.assertEqual(("ii", "1.5.0"), self.dpkg["caramos-app-center"])
        self.assertEqual("install", self.changes()[2][0])

    def test_an_app_center_that_fails_does_not_stop_the_set(self) -> None:
        for error in (app_center.AppCenterUpdateError("no network"), FileNotFoundError("gpgv"), ValueError("HTTP")):
            with self.subTest(error=error), mock.patch.object(app_center, "update_app_center", side_effect=error):
                self.cut("iHR", "caramos-settings-common")
                self.dpkg["caramos-app-center"] = ("iHR", "1.4.3")
                self.assertEqual((True, {}), self.repair())
                self.assertEqual({name: ("ii", NEW) for name in SET}, {name: self.dpkg[name] for name in SET})
                self.assertIn(f"The App Center was not repaired: {error}", self.warnings())

    def test_only_the_app_center(self) -> None:
        self.dpkg.update({name: ("ii", NEW) for name in SET})
        self.dpkg["caramos-app-center"] = ("iHR", "1.4.3")
        self.assertEqual((True, {}), self.repair())
        self.assertEqual([("App Center", {"reinstall": True})], self.changes())


class DaytimeTests(Machine):
    """The repair of a check puts the set-aside files back at its end, unless another program installs."""

    def test_another_program_installs_in_the_daytime(self) -> None:
        cut_in_the_unpack(self.root)
        self.busy = lambda: True
        self.assertEqual((True, {}), self.repair())
        # Its dpkg may be between the unpack and the configuration of caramos-settings-common: a copy now would make
        # it ask about a file that nobody edited.
        self.assertEqual({}, login_finds(self.root))
        self.busy = lambda: False
        self.repair()
        self.assertEqual({path: value for path, value in TYPING.items()}, login_finds(self.root))
        # The .caramos-adopt stays: it tells the package that the file is CaramOS's old one.
        self.assertTrue(all((self.root / f"{path.lstrip('/')}{ADOPT}").is_file() for path in TYPING))

    def test_whatever_happened_in_the_repair(self) -> None:
        for how in ("raises", "fails", "repairs"):
            with self.subTest(how=how):
                cut_in_the_unpack(self.root)
                self.cut("iU", "caramos-settings-common")
                self.install_works = how != "fails"
                with mock.patch.object(own_apps, "ppa_package_names",
                                       side_effect=OSError("no lists") if how == "raises" else lambda: set(PPA)):
                    self.repair()
                self.assertEqual(TYPING, login_finds(self.root))
                for path in TYPING:
                    (self.root / path.lstrip("/")).unlink()

    def test_not_as_an_ordinary_user(self) -> None:
        cut_in_the_unpack(self.root)
        with mock.patch.object(unfinished, "is_root", return_value=False):
            self.repair()
        self.assertEqual({}, login_finds(self.root))


class PutBackTests(unittest.TestCase):
    """unfinished.put_back: a copy of each set-aside file under its own name, when nothing is there."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="caramos-put-back-"))
        self.addCleanup(subprocess.run, ["rm", "-r", "--", str(self.base)], check=False)
        self.root = self.base / "root"
        self.root.mkdir()
        self.logged: list[tuple[str, str]] = []
        for name, level in (("log_info", "info"), ("log_warn", "warn")):
            patcher = mock.patch.object(unfinished, name, side_effect=lambda text, level=level:
                                        self.logged.append((level, text)))
            patcher.start()
            self.addCleanup(patcher.stop)

    def on_disk(self, path: str) -> Path:
        return self.root / path.lstrip("/")

    def leftovers(self) -> list[str]:
        """Anything put_back may have left behind: files that are neither a TYPING file nor its .caramos-adopt."""

        expected = {*TYPING, *(f"{path}{ADOPT}" for path in TYPING)}
        return sorted(f"/{path.relative_to(self.root)}" for path in self.root.rglob("*")
                      if not path.is_dir() and f"/{path.relative_to(self.root)}" not in expected)

    def test_put_back(self) -> None:
        cut_in_the_unpack(self.root)
        self.assertEqual(sorted(TYPING), sorted(unfinished.put_back(self.root)))
        self.assertEqual(TYPING, login_finds(self.root))
        for path in TYPING:
            copy, aside = self.on_disk(path).stat(), self.on_disk(f"{path}{ADOPT}").stat()
            self.assertNotEqual(copy.st_ino, aside.st_ino, "a copy, not a second name of the same file")
            self.assertEqual((aside.st_uid, aside.st_gid), (copy.st_uid, copy.st_gid))
        self.assertEqual([], self.leftovers())
        # Once there, the files are left alone.
        self.assertEqual([], unfinished.put_back(self.root))

    def test_the_owner_is_copied(self) -> None:
        cut_in_the_unpack(self.root)
        calls = []
        real = os.fchown
        with mock.patch.object(unfinished.os, "fchown", side_effect=lambda fd, uid, gid: calls.append((uid, gid))
                               or real(fd, uid, gid)):
            unfinished.put_back(self.root)
        aside = self.on_disk(f"/etc/dconf/profile/user{ADOPT}").stat()
        self.assertEqual(len(TYPING), len(calls))
        self.assertIn((aside.st_uid, aside.st_gid), calls)

    def test_what_is_there_is_not_touched(self) -> None:
        cut_in_the_unpack(self.root)
        mine = self.on_disk("/etc/profile.d/caramos-fcitx5.sh")
        mine.write_text("mine\n", encoding="utf-8")
        mine.chmod(0o600)
        link = self.on_disk("/etc/dconf/profile/user")
        link.symlink_to("/nowhere")
        before = (mine.stat().st_ino, mine.stat().st_mtime_ns, link.lstat().st_ino)
        unfinished.put_back(self.root)
        self.assertEqual(before, (mine.stat().st_ino, mine.stat().st_mtime_ns, link.lstat().st_ino))
        self.assertEqual(("mine\n", "/nowhere"), (mine.read_text(encoding="utf-8"), os.readlink(link)))
        # The three others got their copy; the link stays a link.
        self.assertEqual(sorted(set(TYPING) - {"/etc/dconf/profile/user"}), sorted(login_finds(self.root)))

    def test_a_folder_that_links_out_of_the_root_is_not_followed(self) -> None:
        outside = self.base / "outside"
        outside.mkdir()
        (outside / f"x.desktop{ADOPT}").write_text("x", encoding="utf-8")
        (self.root / "etc/xdg").mkdir(parents=True)
        (self.root / "etc/xdg/autostart").symlink_to(outside)
        self.assertEqual([], unfinished.put_back(self.root))
        self.assertEqual([f"x.desktop{ADOPT}"], sorted(path.name for path in outside.iterdir()))
        # Nor /etc itself.
        other = self.base / "other"
        other.mkdir()
        (other / "etc").symlink_to(outside)
        self.assertEqual([], unfinished.put_back(other))
        self.assertEqual([f"x.desktop{ADOPT}"], sorted(path.name for path in outside.iterdir()))

    def test_only_files_are_copied(self) -> None:
        (self.root / "etc/a").mkdir(parents=True)
        (self.root / f"etc/a/link{ADOPT}").symlink_to("/etc/passwd")
        (self.root / f"etc/a/folder{ADOPT}").mkdir()
        (self.root / f"etc/a/fifo{ADOPT}").parent.mkdir(exist_ok=True)
        os.mkfifo(self.root / f"etc/a/fifo{ADOPT}")
        (self.root / f"etc/a/{ADOPT}").write_text("no name", encoding="utf-8")
        self.assertEqual([], unfinished.put_back(self.root))
        self.assertEqual(sorted(["fifo", "folder", "link", ""]),
                         sorted(path.name.removesuffix(ADOPT) for path in (self.root / "etc/a").iterdir()))

    def test_cut_before_the_rename(self) -> None:
        cut_in_the_unpack(self.root)

        class Cut(BaseException):
            pass

        with mock.patch.object(unfinished, "_publish", side_effect=Cut), self.assertRaises(Cut):
            unfinished.put_back(self.root)
        self.assertEqual({}, login_finds(self.root))
        self.assertTrue(self.leftovers(), "the cut left the temporary copy")
        # A temporary name that no program reads in these folders: dconf, autostart, profile.d and apt read only names
        # without a dot in front.
        self.assertTrue(all(path.rpartition("/")[2].startswith(".") for path in self.leftovers()))
        self.assertEqual(sorted(TYPING), sorted(unfinished.put_back(self.root)))
        self.assertEqual(TYPING, login_finds(self.root))
        self.assertEqual([], self.leftovers())

    def test_a_write_that_takes_only_a_part(self) -> None:
        # On an almost full disk write() can take a part and say so: the copy is whole or it is not there. Half a one
        # would look like a person's file to the package, which then deletes the whole one.
        cut_in_the_unpack(self.root)
        real = os.write
        with mock.patch.object(unfinished.os, "write", side_effect=lambda fd, data: real(fd, data[:7])):
            self.assertEqual(sorted(TYPING), sorted(unfinished.put_back(self.root)))
        self.assertEqual(TYPING, login_finds(self.root))

    def test_a_disk_that_fills_up_in_the_middle(self) -> None:
        cut_in_the_unpack(self.root)
        real = os.write
        calls: list[int] = []

        def write(fd: int, data) -> int:
            """For each file: a part of it, then no room."""
            calls.append(fd)
            if len(calls) % 2 == 0:
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(fd, data[:7])

        with mock.patch.object(unfinished.os, "write", side_effect=write), \
                mock.patch.object(unfinished.os, "fchown", side_effect=AssertionError("half a copy was finished")):
            self.assertEqual([], unfinished.put_back(self.root))
        self.assertEqual({}, login_finds(self.root))
        self.assertEqual([], self.leftovers())
        self.assertEqual(len(TYPING), sum(level == "warn" for level, _text in self.logged))
        # The next start has room again.
        self.assertEqual(sorted(TYPING), sorted(unfinished.put_back(self.root)))
        self.assertEqual(TYPING, login_finds(self.root))

    def test_a_file_system_without_hard_links(self) -> None:
        for code in (errno.EPERM, errno.EOPNOTSUPP, errno.EMLINK):
            with self.subTest(errno.errorcode[code]):
                subprocess.run(["rm", "-rf", "--", str(self.root / "etc")], check=True)
                cut_in_the_unpack(self.root)
                theirs = self.on_disk("/etc/dconf/profile/user")

                def link(_staging, target, code=code, theirs=theirs) -> None:
                    if target == theirs:   # the package's own file comes at this moment
                        target.write_text("the package's\n", encoding="utf-8")
                    raise OSError(code, os.strerror(code))

                with mock.patch.object(unfinished.os, "link", side_effect=link):
                    self.assertEqual(sorted(set(TYPING) - {"/etc/dconf/profile/user"}),
                                     sorted(unfinished.put_back(self.root)))
                self.assertEqual("the package's\n", theirs.read_text(encoding="utf-8"))
                theirs.unlink()
                self.assertEqual({path: found for path, found in TYPING.items() if path != "/etc/dconf/profile/user"},
                                 login_finds(self.root))
                self.assertEqual([], self.leftovers())

    def test_a_path_that_fails_does_not_stop_the_others(self) -> None:
        cut_in_the_unpack(self.root)
        failing = self.on_disk("/etc/dconf/profile/user")
        real = unfinished._publish

        def publish(staging: Path, target: Path) -> bool:
            if target == failing:
                raise OSError(28, "No space left on device")
            return real(staging, target)

        with mock.patch.object(unfinished, "_publish", side_effect=publish):
            self.assertEqual(sorted(set(TYPING) - {"/etc/dconf/profile/user"}), sorted(unfinished.put_back(self.root)))
        self.assertEqual(len(TYPING) - 1, len(login_finds(self.root)))
        self.assertEqual([], self.leftovers())
        self.assertTrue(any(level == "warn" and "/etc/dconf/profile/user" in text for level, text in self.logged))

    def test_a_name_taken_meanwhile_is_not_replaced(self) -> None:
        # The package's own file can come between the look and the name: it stays, and the copy goes.
        cut_in_the_unpack(self.root)
        real = unfinished._publish
        theirs = self.on_disk("/etc/dconf/profile/user")

        def publish(staging: Path, target: Path) -> bool:
            if target == theirs:
                target.write_text("the package's\n", encoding="utf-8")
            return real(staging, target)

        with mock.patch.object(unfinished, "_publish", side_effect=publish):
            self.assertNotIn("/etc/dconf/profile/user", unfinished.put_back(self.root))
        self.assertEqual("the package's\n", theirs.read_text(encoding="utf-8"))
        self.assertEqual([], self.leftovers(), "no temporary copy stays")

    def test_nothing_to_do_says_nothing(self) -> None:
        self.assertEqual([], unfinished.put_back(self.root))
        self.assertEqual([], unfinished.put_back(self.base / "no such root"))
        self.assertEqual([], self.logged)


class AppCenterTests(unittest.TestCase):
    """update_app_center(reinstall=True): the signed release, also when it is the recorded version, with dpkg."""

    def run_update(self, installed: str, latest: str, *, state: str = "iHR", dpkg_works: bool = True,
                   ) -> tuple[str, list]:
        calls: list = []
        self.calls = calls

        def fetch(url: str, target, _limit: int) -> None:
            target.write_bytes(b"deb" if url.endswith(".deb") else b"x")

        release = {"version": latest, "file": f"caramos-app-center_{latest}_all.deb",
                   "sha256": __import__("hashlib").sha256(b"deb").hexdigest()}
        with mock.patch.object(app_center, "installed_version", return_value=installed), \
                mock.patch.object(app_center, "read_manifest", return_value=release), \
                mock.patch.object(app_center, "_newer", side_effect=newer_plain), \
                mock.patch.object(app_center, "install_file",
                                  side_effect=lambda deb, name, version: calls.append((deb.name, name, version))
                                  or dpkg_works), \
                mock.patch.object(app_center, "package_status", return_value=(state, installed)), \
                mock.patch.object(app_center, "log_warn", side_effect=lambda text: self.lines.append(text)), \
                mock.patch.object(app_center, "run_command", side_effect=lambda args, **_options: calls.append(args)
                                  or subprocess.CompletedProcess(args, 0, "", "")):
            return app_center.update_app_center(reinstall=True, fetch=fetch), calls

    def setUp(self) -> None:
        self.lines: list[str] = []

    def test_a_held_one_stays_at_its_version(self) -> None:
        """dpkg overrules a hold and takes it away: only the recorded version goes in, and the hold comes back, also
        when dpkg fails."""

        hold = ["apt-mark", "hold", "caramos-app-center"]
        file = ("caramos-app-center_1.4.3_all.deb", "caramos-app-center", "1.4.3")
        self.assertEqual(("updated", [file, hold]), self.run_update("1.4.3", "1.4.3", state="hHR"))
        with self.assertRaises(app_center.AppCenterUpdateError):
            self.run_update("1.4.3", "1.4.3", state="hHR", dpkg_works=False)
        self.assertEqual([file, hold], self.calls)
        self.lines.clear()
        self.assertEqual(("held", []), self.run_update("1.4.3", "1.5.0", state="hHR"))
        self.assertEqual(["The App Center is half-installed and on hold at 1.4.3, the latest release is 1.5.0: not "
                          "installed again. apt refuses every install until then; after `sudo apt-mark unhold "
                          "caramos-app-center` the next check repairs it"], self.lines)

    def test_the_recorded_version_goes_in_again(self) -> None:
        self.assertEqual(("updated", [("caramos-app-center_1.4.3_all.deb", "caramos-app-center", "1.4.3")]),
                         self.run_update("1.4.3", "1.4.3"))
        self.assertEqual("updated", self.run_update("1.4.3", "1.5.0")[0])

    def test_never_an_older_one(self) -> None:
        with self.assertRaises(app_center.AppCenterUpdateError):
            self.run_update("1.5.0", "1.4.3")


def newer_plain(left: str, right: str) -> bool:
    return [int(part) for part in left.split(".")] > [int(part) for part in right.split(".")]


if __name__ == "__main__":
    unittest.main()
