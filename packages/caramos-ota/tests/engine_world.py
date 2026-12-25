"""A made-up computer on which the whole daily check runs (`caramos-ota --check`): every line of caramos-ota itself is
the real one, what it asks and changes is made up.

    with World(bucket=50) as world:
        world.release("1.7.0.2", {"fcitx5": "5.1.8"})      # the PPA has it from now on
        world.landing.rows["1.7.0.2"] = 5                  # tests/fake_landing.py, over the loopback
        world.check()                                      # the exit code
        world.version("caramos-ota"), world.asked, world.did, world.log
        world.auto_upgrade()                               # the automatic update after a check
        world.start(network=False, battery=30)             # the computer starts: its update before the login screen
        world.days(1)

Nothing else of this computer is read, changed or asked:
- apt and dpkg are a small model of them (Apt below) that answers the commands of caramos_ota in the form the real ones
  answer. What the real ones do with a computer that a power cut left broken is tested with them, in
  packages/caramos-desktop/tests/test_apt_repair.py: the model follows what those tests found. The only real process is
  `dpkg --compare-versions`.
- every path that a module of caramos-ota names lies in a temporary folder.
- a connection to anything but the made-up site, a question to a name server and any other process fail, and also fail
  the check() in which they were tried, or the next one: caramos-ota itself goes on without an answer, as it must, so an
  error alone would not be seen. The real CaramOS site counts the computers that report to it, and a test must never be
  one of them.
- caramos-ota starts itself (`caramos-ota --upgrade`, after its self-update) and caramos-ota-update: both run in this
  process, with the environment and the arguments they would get. So do logind, NetworkManager, Plymouth and the guard
  of a start, as far as caramos-ota asks them: who is logged in (sessions), whether a network comes up (start()), the
  lines on the screen of a start (screen).

One computer at a time. Standard library only, no root, no network, no python3-gi.
"""

from __future__ import annotations

import contextlib
import functools
import importlib
import io
import json
import os
import pkgutil
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple
from unittest import mock

import caramos_ota
import caramos_ota_update
from caramos_ota import (apt, auto_update, cli, constants, handover, logging_utils, machine, manifest, own_apps,
                         release_packages, rollout, state, stats, trial, unfinished)
from caramos_ota.constants import EXIT_OK
from caramos_ota_update import boot_guard, context, deferred, desktop, ledger, registry, seed
from caramos_ota_update import cli as update_cli
from fake_landing import FakeLanding

# All of caramos-ota is loaded here, also what it loads only when it needs it: host_paths() finds the paths of loaded
# modules.
for _package in (caramos_ota, caramos_ota_update):
    for _module in pkgutil.iter_modules(_package.__path__, f"{_package.__name__}."):
        if not _module.ispkg:
            importlib.import_module(_module.name)

LIBRARY = Path(caramos_ota.__file__).resolve().parents[1]
DAY = 86400
FIRST_DAY = 1766394000                              # 22/12/2025, 09:00 UTC
LOOPBACK, NOWHERE_PORT = "127.0.0.1", 9
NOWHERE = f"http://{LOOPBACK}:{NOWHERE_PORT}"        # nothing answers there
PROXIES = ("http_proxy", "https_proxy", "all_proxy", "ftp_proxy")
MAC = "02:00:00:00:00:01"                           # made up: the bit 02 is that of no maker's card
PPA_ADDRESS = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu"
PPA_LIST = "ppa.launchpadcontent.net_vietnamlinuxfamily_caram-os_ubuntu_dists_noble_main_binary-amd64_Packages"
ENGINE = "caramos-ota"
UPDATER = "/usr/bin/caramos-ota-update"
# The packages of caramos-desktop that are on a Cinnamon computer, in the order apt unpacks them.
DESKTOP = ("caramos-branding", "caramos-settings-common", "caramos-settings-cinnamon", "caramos-desktop-cinnamon")
RELATION = re.compile(r"(?P<name>\S+)(?: \((?P<operator>=|>=) (?P<version>\S+)\))?")

_run, _Popen = subprocess.run, subprocess.Popen


def deb(release: str) -> str:
    """The version of caramos-ota, and of the packages of caramos-desktop, in a release."""

    return f"{release}-0caramos1"


# Asked once: at each check, the 110 folders of the migrations and dpkg for each pair of releases take longer than all the
# rest of it.
# The real registry, also while a test points migration_root() to one of its own.
migrations = functools.cache(functools.partial(registry.discover_migrations, registry.migration_root()))
compare_releases = functools.cache(registry.compare_versions)


@functools.cache
def compare(left: str, operator: str, right: str) -> bool:
    return _run(["dpkg", "--compare-versions", left, operator, right], check=False).returncode == 0


class Offer(NamedTuple):
    """A package as a repository has it. depends: "name", "name (= version)" or "name (>= version)"."""

    version: str
    depends: tuple[str, ...] = ()


class Installed(NamedTuple):
    """A package as dpkg has it. state: ${db:Status-Abbrev}; auto: marked as automatically installed."""

    version: str
    depends: tuple[str, ...] = ()
    state: str = "ii"
    auto: bool = False


class Restart(BaseException):
    """os.execv: this program ends here, and the caramos-ota that is installed now starts with these arguments."""


class PowerCut(BaseException):
    """The computer went off. Not an Exception, nor SystemExit: caramos-ota goes on after those, as it should."""


class NoGuard:
    """caramos_ota_update.boot_guard.BootGuard, which asks systemd for the jobs of a start: nothing waits for one here."""

    def __init__(self, *_args: Any, **_options: Any) -> None:
        pass

    def watch(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def check(self) -> list[int]:
        return []


class Apt:
    """apt and dpkg as caramos-ota sees them. A repository has one version of a package, as a PPA does; apt knows what
    it had at the last apt-get update. A command or a flag that the model does not know, and what it cannot answer, is
    in `errors`: caramos-ota would go on after an exception alone.

    Kinder than apt here (the unit tests hold each command word for word, and test_apt_repair.py runs the real ones):
    nobody looks at what an -o says, and what dpkg configures always works (_configure)."""

    FLAGS = {"install": {"-s", "--yes", "--no-remove", "--reinstall", "--no-download", "--fix-broken"},
             "download": set(), "check": set()}
    # What subprocess.run may start (World._process); any other program is a way out of the computer.
    PROGRAMS = frozenset({"dpkg", "dpkg-query", "dpkg-deb", "apt-get", "apt-cache", "apt-mark", own_apps.APT_HELPER})

    def __init__(self, root: Path) -> None:
        self.root = root
        self.dpkg: dict[str, Installed] = {}
        self.ppa: dict[str, Offer] = {}
        self.ubuntu: dict[str, Offer] = {}
        self.known: tuple[dict[str, Offer], dict[str, Offer]] = ({}, {})    # the PPA and Ubuntu, by apt's lists
        self.files: set[tuple[str, str]] = set()                            # /var/cache/apt/archives: name, version
        self.carries: dict[str, dict] = {}       # version of caramos-ota → the list in it (ppa_packages.json)
        self.ppa_answers = True
        self.power_fails: tuple[str, str] | None = None                     # World.cut_power
        self.off = False
        self.errors: list[str] = []
        self.did: list[tuple] = []               # what changed the computer or used the network, in order
        self.lists = root / "var/lib/apt/lists"
        self.journal = root / "var/lib/dpkg/updates"

    # --- what the tests ask and set ---------------------------------------------------------------------------------

    def offers(self, name: str) -> dict[str, Offer]:
        """The versions apt can fetch, by its lists."""

        return {offer.version: offer for known in self.known if (offer := known.get(name))}

    def candidate(self, name: str) -> Offer | None:
        """The newest of what the repositories offer and what is installed."""

        best: Offer | None = None
        have = self.dpkg.get(name)
        for offer in (*([Offer(have.version, have.depends)] if have else []), *self.offers(name).values()):
            if best is None or compare(offer.version, "gt", best.version):
                best = offer
        return best

    def put(self, name: str, offer: Offer, **fields: Any) -> None:
        """dpkg has it now, with caramos-ota's own files."""

        self.dpkg[name] = Installed(offer.version, offer.depends, **fields)
        if name == ENGINE:
            release_packages.LIST_FILE.write_text(json.dumps(self.carries[offer.version]), encoding="utf-8")

    # --- the commands -----------------------------------------------------------------------------------------------

    def run(self, args: list[str], *, capture: bool = False, allow_fail: bool = False,
            env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        """caramos_ota.apt.run_command."""

        if self.off:
            raise PowerCut
        logging_utils.log_info("Running: " + " ".join(args))
        try:
            code, out, err = self._answer(args, cwd)
        except Exception as error:
            self.errors.append(f"{' '.join(args)}: {error!r}")
            raise
        if not capture and err:
            logging_utils.log_info(err)          # the real one gives the command the log as its stderr
        if code and not allow_fail:
            raise subprocess.CalledProcessError(code, args, output=out, stderr=err)
        return subprocess.CompletedProcess(args, code, out if capture else None, err if capture else None)

    def update(self, _extra: list[str], _wait_seconds: float | None = None) -> subprocess.CompletedProcess[str]:
        """caramos_ota.apt._apt_get_update. The real one ends with 0 too when a server cannot be reached."""

        if self.off:
            raise PowerCut
        self.did.append(("update",))
        if not self.ppa_answers:
            return subprocess.CompletedProcess(["apt-get", "update"], 0, "",
                                               f"W: Failed to fetch {PPA_ADDRESS}/dists/noble/InRelease  Could not "
                                               "connect to ppa.launchpadcontent.net:443\n")
        self.read_repositories()
        return subprocess.CompletedProcess(["apt-get", "update"], 0, "", "")

    def read_repositories(self) -> None:
        self.known = (dict(self.ppa), dict(self.ubuntu))
        self.lists.mkdir(parents=True, exist_ok=True)
        (self.lists / PPA_LIST).write_text("".join(f"Package: {name}\nVersion: {offer.version}\n\n"
                                                   for name, offer in self.ppa.items()), encoding="utf-8")

    def _answer(self, args: list[str], cwd: Path | None) -> tuple[int, str, str]:
        program, *rest = args
        if program == "dpkg" and rest[0] == "--compare-versions":
            return (0 if compare(*rest[1:]) else 1), "", ""
        if program == "dpkg-query" and rest[0] == "-W" and rest[1].startswith("-f="):
            return self._query(rest[1][3:], rest[2:])
        if program == "dpkg-deb" and rest[0].startswith("--showformat=") and rest[1] == "-W":
            name, offer = self._read_deb(Path(rest[2]))
            return 0, self._format(rest[0].partition("=")[2], name, Installed(*offer)), ""
        if program == "dpkg" and "--configure" in rest:
            names = [word for word in rest if not word.startswith("-")]
            self.did.append(("configure", *names))
            return self._configure(names or None), "", ""
        if program == "dpkg" and "--install" in rest and "--force-depends" in rest:
            name, offer = self._read_deb(Path(rest[-1]))
            self.did.append(("dpkg alone", {name: offer.version}))
            self.put(name, offer, auto=self.dpkg[name].auto if name in self.dpkg else False)
            return 0, "", ""
        if program == "apt-cache" and rest[0] == "policy":
            return 0, self._policy(rest[1]), ""
        if program == "apt-mark" and rest == ["showhold"]:
            return 0, "".join(f"{name}\n" for name in sorted(self.dpkg) if self._held(name)), ""
        if program == "apt-mark" and rest[0] == "showauto":
            return 0, "".join(f"{name}\n" for name in rest[1:] if name in self.dpkg and self.dpkg[name].auto), ""
        if program == "apt-mark" and rest[0] == "auto":
            for name in rest[1:]:
                self.dpkg[name] = self.dpkg[name]._replace(auto=True)
            return 0, "", ""
        if program == own_apps.APT_HELPER and rest[0] == "cat-file":
            return 0, Path(rest[1]).read_text(encoding="utf-8"), ""
        if program == "apt-get":
            return self._apt_get(rest, cwd)
        raise NotImplementedError(program)

    def _format(self, text: str, name: str, package: Installed) -> str:
        fields = {"Version": package.version, "db:Status-Abbrev": package.state.ljust(3), "binary:Package": name,
                  "Pre-Depends": "", "Depends": ", ".join(package.depends)}
        return re.sub(r"\$\{([^}]+)\}", lambda field: fields[field[1]], text).replace("\\n", "\n")

    def _query(self, text: str, names: list[str]) -> tuple[int, str, str]:
        if names and names[0] not in self.dpkg:
            return 1, "", f"dpkg-query: no packages found matching {names[0]}\n"
        return 0, "".join(self._format(text, name, self.dpkg[name]) for name in names or sorted(self.dpkg)), ""

    def _policy(self, name: str) -> str:
        have, candidate = self.dpkg.get(name), self.candidate(name)
        if candidate is None:
            return ""
        lines = [f"{name}:", f"  Installed: {have.version if have else '(none)'}",
                 f"  Candidate: {candidate.version}", "  Version table:"]
        ppa, ubuntu = (known.get(name) for known in self.known)
        for version in dict.fromkeys(offer.version for offer in (candidate, ppa, ubuntu, have) if offer):
            lines.append(f" {'***' if have and version == have.version else '   '} {version} 500")
            if ppa and version == ppa.version:
                lines.append(f"        500 {PPA_ADDRESS} noble/main amd64 Packages")
            if ubuntu and version == ubuntu.version:
                lines.append("        500 http://archive.ubuntu.com/ubuntu noble/main amd64 Packages")
            if have and version == have.version:
                lines.append("        100 /var/lib/dpkg/status")
        return "\n".join(lines) + "\n"

    # --- apt-get ----------------------------------------------------------------------------------------------------

    def _apt_get(self, rest: list[str], cwd: Path | None) -> tuple[int, str, str]:
        words, specs = (rest[:rest.index("--")], rest[rest.index("--") + 1:]) if "--" in rest else (rest, [])
        flags = {word for word in words if word.startswith("-") and word != "-o"}
        verb = next(word for word, before in zip(words, ["", *words]) if not word.startswith("-") and before != "-o")
        if verb not in self.FLAGS or not flags <= self.FLAGS[verb]:
            raise NotImplementedError(f"{verb} {sorted(flags)}")
        if verb == "download":
            return self._download(specs[0], cwd)
        if verb == "check":
            after, _goes, error = self._start()
            broken = self._unmet(after)
            return (100, self._words(broken), error or "E: Unmet dependencies.\n") if error or broken else (0, "", "")
        if not flags & {"-s", "--yes"}:
            raise NotImplementedError("without --yes it asks, and nobody answers")
        goes, removed, out, error = self._plan(specs, flags)
        if "-s" in flags:
            return (100, out, error) if error else (0, "".join(
                [f"Remv {name} [{self.dpkg[name].version}]\n" for name in removed]
                + [f"Inst {name}{f' [{self.dpkg[name].version}]' if name in self.dpkg else ''} "
                   f"({offer.version} CaramOS Packages:24.04/noble [amd64])\n" for name, offer in goes.items()]), "")
        error = self._interrupted() or error
        if error:
            return 100, out, error
        return self._install(goes, removed, {spec.partition("=")[0] for spec in specs}, "--no-download" in flags)

    def _held(self, name: str) -> bool:
        return name in self.dpkg and self.dpkg[name].state.startswith("h")

    def _interrupted(self) -> str:
        """What apt-get says while dpkg's journal is there. (A simulation does not look: test_apt_repair.py.)"""

        return "E: dpkg was interrupted, you must manually run 'dpkg --configure -a' to correct the problem.\n" \
            if any(self.journal.iterdir()) else ""

    def _start(self) -> tuple[dict[str, Offer], dict[str, Offer], str]:
        """(every package as apt begins to plan with it, those that go in in any case, why nothing can). A package
        that dpkg left half-installed goes in at the version of a repository; one whose recorded version is still
        there stays (dpkg wants it again, but only --reinstall does that)."""

        after = {name: Offer(have.version, have.depends) for name, have in self.dpkg.items()}
        goes: dict[str, Offer] = {}
        for name, have in self.dpkg.items():
            offers = self.offers(name)
            if have.state[2:3] == "R" and have.version not in offers:
                if not offers:
                    return after, {}, (f"E: The package {name} needs to be reinstalled, but I can't find an archive "
                                       "for it.\n")
                after[name] = goes[name] = self.candidate(name)
        return after, goes, ""

    def _met(self, relation: str, packages: dict[str, Offer]) -> bool:
        need = RELATION.fullmatch(relation)
        have = packages.get(need["name"])
        return have is not None and (not need["operator"] or compare(
            have.version, "eq" if need["operator"] == "=" else "ge", need["version"]))

    def _unmet(self, packages: dict[str, Offer]) -> list[tuple[str, str]]:
        return [(name, relation) for name, offer in packages.items() for relation in offer.depends
                if not self._met(relation, packages)]

    @staticmethod
    def _words(broken: list[tuple[str, str]]) -> str:
        return "The following packages have unmet dependencies:\n" + "".join(
            f" {name} : Depends: {relation} but another version is installed\n" for name, relation in broken) \
            if broken else ""

    def _plan(self, specs: list[str], flags: set[str]) -> tuple[dict[str, Offer], list[str], str, str]:
        """(what goes in, what is removed, what is unmet, the error)."""

        after, goes, error = self._start()
        if error:
            return {}, [], "", error
        # While something is broken, apt adds nothing that the command does not name (and here it removes nothing).
        whole = not self._unmet(after)
        may_add = "--fix-broken" in flags or whole
        for spec in specs:
            name, _, version = spec.partition("=")
            offer = self.offers(name).get(version) if version else self.candidate(name)
            if offer is None:
                return {}, [], "", f"E: Version '{version}' for '{name}' was not found\n"
            have = self.dpkg.get(name)
            if have is None or have.version != offer.version or "--reinstall" in flags:
                after[name] = goes[name] = offer
        while may_add:
            chosen = self._solve(after, goes)
            if chosen is None:
                break
            name, offer = chosen
            after[name] = goes[name] = offer
        removed: list[str] = []
        while whole and (lost := sorted({name for name, _relation in self._unmet(after)
                                         if name not in goes and not self._held(name)})):
            removed += lost
            after = {name: offer for name, offer in after.items() if name not in lost}
        broken = self._unmet(after)
        if broken:
            return {}, [], self._words(broken), "E: Unmet dependencies. Try 'apt --fix-broken install'.\n"
        if removed and "--no-remove" in flags:
            return {}, [], "", "E: Packages need to be removed but remove is disabled.\n"
        if any(name in self.dpkg and compare(offer.version, "lt", self.dpkg[name].version)
               for name, offer in goes.items()):
            return {}, [], "", "E: Packages were downgraded and -y was used without --allow-downgrades.\n"
        if any(self._held(name) for name in goes):
            return {}, [], "", "E: Held packages were changed and -y was used without --allow-change-held-packages.\n"
        return goes, removed, "", ""

    def _solve(self, after: dict[str, Offer], goes: dict[str, Offer]) -> tuple[str, Offer] | None:
        """A package whose newest version helps with the first dependency that can be helped: the one that is needed,
        else the one that needs it. apt leaves a held one as it is."""

        for name, relation in self._unmet(after):
            needed = RELATION.fullmatch(relation)["name"]
            for other in (needed, name):
                offer = self.candidate(other)
                if other not in goes and not self._held(other) and offer is not None and offer != after.get(other) \
                        and (other == name or self._met(relation, {other: offer})):
                    return other, offer
        return None

    def _fetch(self, name: str, version: str) -> bool:
        """The file is there, or comes from the repository as it is now: it keeps only the newest version."""

        if (name, version) not in self.files:
            here = [offer.version for offer in (self.ppa.get(name), self.ubuntu.get(name)) if offer]
            if not self.ppa_answers or version not in here:
                return False
            self.files.add((name, version))
        return True

    def _download(self, spec: str, cwd: Path) -> tuple[int, str, str]:
        name, _, version = spec.partition("=")
        self.did.append(("download", {name: version}))
        if not self._fetch(name, version):
            return 100, "", f"E: Failed to fetch {name} {version}\n"
        depends = self.offers(name)[version].depends
        (cwd / f"{name}_{version}_all.deb").write_text(json.dumps([name, [version, depends]]), encoding="utf-8")
        return 0, "", ""

    @staticmethod
    def _read_deb(path: Path) -> tuple[str, Offer]:
        name, (version, depends) = json.loads(path.read_text(encoding="utf-8"))
        return name, Offer(version, tuple(depends))

    def _install(self, goes: dict[str, Offer], removed: list[str], named: set[str],
                 only_files: bool) -> tuple[int, str, str]:
        missing = [name for name, offer in goes.items() if (name, offer.version) not in self.files
                   and (only_files or not self._fetch(name, offer.version))]
        if missing:
            return 100, "", f"E: Unable to fetch some archives ({', '.join(missing)})\n"
        if removed:
            self.did.append(("remove", *removed))
            for name in removed:
                del self.dpkg[name]
        if goes:
            self.did.append(("install", {name: offer.version for name, offer in goes.items()}))
        needed_first = sorted(goes, key=lambda name: (DESKTOP.index(name) if name in DESKTOP else -1, name))
        for name in needed_first:
            have = self.dpkg.get(name)
            if self.power_fails == ("while unpacking", name):
                self.dpkg[name] = have._replace(state="iHR")
                self._power_off()
            self.put(name, goes[name], state="iU", auto=have.auto if have else name not in named)
            if self.power_fails == ("after", name):
                self._power_off()
        code = self._configure(None)
        for name in named & set(self.dpkg):
            self.dpkg[name] = self.dpkg[name]._replace(auto=False)      # apt marks what a person names as manual
        return code, "", "E: Sub-process /usr/bin/dpkg returned an error code (1)\n" if code else ""

    def _configure(self, names: list[str] | None) -> int:
        """dpkg --configure: what is unpacked. A half-installed package stays so. Kinder than dpkg, which ends with 1
        and leaves a package as it is while a dependency of it is not met, or half-configured when its script fails."""

        for entry in list(self.journal.iterdir()):
            entry.unlink()
        for name, have in list(self.dpkg.items()):
            if have.state[1:] in ("U", "F") and (names is None or name in names):
                self.dpkg[name] = have._replace(state=have.state[0] + "i")
        return 0

    def _power_off(self) -> None:
        self.power_fails, self.off = None, True
        (self.journal / "0001").write_text("", encoding="utf-8")
        raise PowerCut


class World:
    """The computer, its clock, the CaramOS PPA, Ubuntu's archive and the CaramOS site. It starts with caramos-ota of
    `release`, and everything of the PPA at that release.

    bucket: the computer's group in the rollout, 0 to 99, by a made-up machine-id that gives it; None: a computer
    without a machine-id and without a network card, whose group cannot be worked out."""

    apt_model = Apt          # a test may give apt and dpkg more to answer

    def __init__(self, release: str = "1.7.0.1", packages: dict[str, str] | None = None, *, bucket: int | None = 50,
                 installed: tuple[str, ...] = ()) -> None:
        self.now = FIRST_DAY
        self.bucket = bucket
        self.landing = FakeLanding()
        self.output = self.log = ""
        self.asked: list[str] = []            # the releases the site was asked about in the last check
        self.leaks: list[str] = []
        self.screen: list[str] = []           # the lines under the start-up animation, in the last run
        self.sessions: list[str] | None = []  # who has a desktop open (logind); None: logind cannot tell
        self.network = True                   # whether NetworkManager has a connection (start() sets it)
        self.unit_ran = False                 # whether the unit of the last start() ran
        self._checks = 0
        self._first = (release, dict(packages or {}), installed)
        self._stack = contextlib.ExitStack()

    # --- set up -----------------------------------------------------------------------------------------------------

    def __enter__(self) -> World:
        assert not isinstance(rollout.time, SimpleNamespace), "one made-up computer at a time"
        with contextlib.ExitStack() as stack:
            self.root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="caramos-world.")))
            self.apt = self.apt_model(self.root)
            stack.enter_context(self.landing)
            stack.enter_context(mock.patch.dict(os.environ, {"LANGUAGE": "C"}))
            for name in list(os.environ):
                if name.startswith("CARAMOS_OTA_") or name.lower() in PROXIES:
                    del os.environ[name]
            os.environ["CARAMOS_OTA_DESKTOP"] = "cinnamon"
            self.site_answers = True
            for target, name, new in self._replaced():
                stack.enter_context(mock.patch.object(target, name, new))
            self._files()
            self._stack = stack.pop_all()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stack.__exit__(*exc)
        if exc[0] is None:
            self._nothing_left()

    def _replaced(self) -> Iterator[tuple[Any, str, Any]]:
        yield from ((module, name, self.root / path.relative_to("/")) for module, name, path in host_paths())
        yield release_packages, "LIST_FILE", self.root / "ppa_packages.json"
        # apt, dpkg, and who else uses them.
        for module in (apt, own_apps, unfinished):
            yield module, "run_command", self.apt.run
        yield apt, "_apt_get_update", self.apt.update
        yield desktop, "installed", lambda name: self.apt.dpkg.get(name, Installed("", state="un")).state == "ii"
        yield auto_update, "apt_busy", lambda *_locks: False
        # Every other process: caramos-ota-update in this process, apt and dpkg by the model, nothing else.
        yield subprocess, "run", self._process
        yield auto_update, "run_upgrade", self._upgrade
        yield cli, "current_lock_fd", lambda: 9
        for name in ("init_log", "acquire_lock"):
            yield update_cli, name, lambda *_args, **_options: None
        yield update_cli, "_current_release_values", lambda: {}
        yield context, "write_version_metadata", self._write_version
        # logind, NetworkManager, Plymouth and systemd, as far as caramos-ota asks them.
        yield auto_update, "desktop_sessions", lambda *_args: None if self.sessions is None else list(self.sessions)
        yield auto_update, "metered", lambda *_args: False
        yield auto_update, "wait_for_network", lambda *_args, **_options: self.network
        yield auto_update, "boot_message", lambda text, *_args: self.screen.append(text)
        yield boot_guard, "BootGuard", NoGuard
        # The steps of a check with a network, files or a lock of their own.
        for name in ("verify_repo", "update_installed_app_center", "mend_package_scripts", "require_root",
                     "acquire_lock", "update_look_sets"):
            yield cli, name, lambda *_args, **_options: None
        yield cli.zalo_update, "resume_in_background", lambda *_args, **_options: None
        yield cli, "init_log", lambda: None
        yield logging_utils, "_log_file", None
        # caramos-ota's number (check() gives it that of the installed one) and its migrations.
        yield manifest, "PRODUCT_VERSION", ""
        yield manifest, "discover_migrations", migrations
        yield registry, "compare_versions", compare_releases
        # The computer: root, the clock, one network card, no school lab or company, not built from packages.
        yield os, "geteuid", lambda: 0
        yield os, "execv", self._execv
        yield rollout, "time", SimpleNamespace(time=lambda: self.now)
        today, place, on_packages = stats.today, stats.place, seed.runs_on_packages
        upgrade = stats.about_the_upgrade
        yield stats, "today", lambda now=None: today(now or datetime.fromtimestamp(self.now, timezone.utc))
        number = trial.number
        yield trial, "number", lambda _root=None: number(self.root)
        yield cli, "trial_number", lambda: number(self.root)
        yield stats, "place", lambda root=None: place(root or self.root)
        yield stats, "about_the_upgrade", lambda _root, now=None, look=None: upgrade(self.root, now, look)
        # The daily check asks for the edition whose packages to mark. A made-up computer without a base has none.
        edition, edition_here = handover.edition, handover.edition_here
        yield handover, "edition", lambda root=None: edition(self._here(root))
        yield handover, "edition_here", lambda root=None: edition_here(root) if root else edition(self._here(None))
        yield seed, "runs_on_packages", lambda ledger=None, root=None: on_packages(ledger, self._here(root))
        yield machine, "permanent_mac", lambda *_args: "" if self.bucket is None else MAC
        # The network. rollout.URL is the real site. What urllib remembers of this computer's proxy is left behind too:
        # one on 127.0.0.1 would let a request out.
        yield rollout, "URL", ""
        yield rollout, "_opener", functools.cache(rollout._opener.__wrapped__)
        yield urllib.request, "_opener", None
        connect = socket.socket.connect
        yield socket.socket, "connect", lambda sock, address: connect(sock, self._site(address))
        yield socket.socket, "connect_ex", lambda sock, address: self._leak(f"a connection to {address}")
        for name in ("sendto", "sendmsg"):
            yield socket.socket, name, lambda sock, *args: self._leak(f"a packet to {args[-1]}")
        lookup = socket.getaddrinfo
        yield socket, "getaddrinfo", lambda host, *args, **options: lookup(self._name(host), *args, **options)
        for name in ("gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
            yield socket, name, lambda host: self._leak(f"a question to a name server for {host}")
        yield subprocess, "Popen", self._popen
        for name in ("system", "posix_spawn", "posix_spawnp"):
            yield os, name, lambda program, *_args, **_options: self._leak(f"the program {program}")

    def _files(self) -> None:
        """What a check reads on the computer."""

        release, packages, installed = self._first
        for path, text in {
                "etc/caramos-release": f'NAME="CaramOS"\nVERSION="{release}"\nUBUNTU_CODENAME="noble"\n'
                                       'CHANNEL="stable"\n',
                "etc/apt/sources.list.d/caramos.list": f"deb {PPA_ADDRESS} noble main\n",
                "proc/cmdline": "BOOT_IMAGE=/boot/vmlinuz root=/dev/sda2 ro quiet splash\n"}.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(text, encoding="utf-8")
        self.apt.journal.mkdir(parents=True)
        if self.bucket is not None:
            # Of 5000 computers some are in each group, or the groups are wrong.
            self._machine_id = next((made_up for made_up in (f"{number:032x}" for number in range(5000))
                                     if rollout.bucket(made_up, MAC) == self.bucket), "")
            assert self._machine_id, f"no computer of 5000 is in the group {self.bucket}"
            stats.MACHINE_ID.write_text(self._machine_id + "\n", encoding="ascii")
        ledger.save_ledger({"schema": 1, "applied_migrations": [
            {"id": item.migration_id, "applied_at": None, "source": "engine_world"}
            for item in migrations()]})
        self.release(release, packages)
        self.apt.read_repositories()
        for name in (ENGINE, *installed):
            self.apt.put(name, self.apt.candidate(name))
            self.apt.files.add((name, self.version(name)))

    # --- what a test does -------------------------------------------------------------------------------------------

    def publish(self, package: str, version: str, depends: tuple[str, ...] = ()) -> None:
        """The CaramOS PPA has this version from now on, and no other."""

        self.apt.ppa[package] = Offer(version, tuple(depends))

    def release(self, number: str, packages: dict[str, str] | None = None) -> None:
        """A CaramOS release on the PPA: caramos-ota, whose list names `packages` in these versions, those packages, and
        caramos-desktop, whose packages depend on each other as the real ones do."""

        self.apt.carries[deb(number)] = {"schema": 1, "release": number, "with_this_release": list(DESKTOP),
                                         "packages": dict(packages or {}), "may_remove": {}}
        self.publish(ENGINE, deb(number))
        same = f"(= {deb(number)})"
        engine = f"{ENGINE} (>= {number}~)"
        branding, common, settings, _meta = DESKTOP
        for package, depends in ((branding, ()), (common, (engine, f"{branding} {same}")),
                                 (settings, (engine, f"{common} {same}")),
                                 (DESKTOP[-1], tuple(f"{name} {same}" for name in DESKTOP[:-1]))):
            self.publish(package, deb(number), depends)
        for package, version in (packages or {}).items():
            self.publish(package, version)

    def days(self, number: float) -> None:
        self.now += int(number * DAY)

    @property
    def site_answers(self) -> bool:
        return os.environ[rollout.URL_ENV] == self.landing.rollout_url

    @site_answers.setter
    def site_answers(self, answers: bool) -> None:
        """False: the CaramOS site cannot be reached, while the PPA can (ppa_answers)."""

        os.environ[rollout.URL_ENV] = self.landing.rollout_url if answers else f"{NOWHERE}/api/rollout"
        os.environ["CARAMOS_OTA_STATS_URL"] = self.landing.stats_url if answers else f"{NOWHERE}/api/active"
        os.environ["CARAMOS_OTA_OFFER_URL"] = self.landing.offer_url if answers else f"{NOWHERE}/api/upgrade-offer"

    def not_connected(self) -> None:
        """caramos-ota as it is before it is connected to the CaramOS site: no address to ask. The daily count goes to
        the made-up site all the same."""

        os.environ[rollout.URL_ENV] = ""

    def cut_power(self, *, while_unpacking: str = "", after: str = "") -> None:
        """The power goes in a later check, while dpkg unpacks this package, or once it has unpacked it and before it
        goes on to the next one. check() then gives None."""

        self.apt.power_fails = ("while unpacking", while_unpacking) if while_unpacking else ("after", after)

    def check(self, *arguments: str) -> int | None:
        """`caramos-ota --check` and these arguments, with the restart after its self-update: the exit code. None: the
        power went."""

        return self._run(["--check", *arguments])

    def auto_upgrade(self) -> int | None:
        """caramos-ota-auto-update.service, which runs after a check that ended well: `caramos-ota --auto-upgrade`, and
        the update it starts. The exit code; None: the power went."""

        return self._run(["--auto-upgrade"])

    def start(self, network: bool = True, battery: int = 100) -> int | None:
        """The computer starts: /run is empty, caramos-ota-boot-update.service (`caramos-ota --boot-update`, one run of
        auto_update.boot_run()) runs when one of its conditions holds (unit_ran), then, as its Before= says,
        caramos-ota-dconf-update.service when its flag is there. The exit code, 0 when the boot update did not run;
        None: the power went.

        network: whether a connection comes up, to the PPA and the site alike. battery: its level in percent, on
        battery; 100: on mains power."""

        shutil.rmtree(self.root / "run", ignore_errors=True)
        (self.root / "run").mkdir()
        supplies = auto_update.POWER_SUPPLY
        shutil.rmtree(supplies, ignore_errors=True)
        if battery < 100:
            for name, files in (("AC", {"type": "Mains", "online": "0"}),
                                ("BAT0", {"type": "Battery", "status": "Discharging", "capacity": str(battery)})):
                (supplies / name).mkdir(parents=True)
                for file, text in files.items():
                    (supplies / name / file).write_text(f"{text}\n", encoding="ascii")
        self.screen = []
        self.unit_ran = any(os.path.lexists(path) for path in (auto_update.BOOT_FLAG, auto_update.HANDOVER_BEGUN))
        code = self._boot_update(network) if self.unit_ran else EXIT_OK
        if code is not None and deferred.DCONF_FLAG.exists():
            self.apt.did.append(("dconf update",))
            deferred.DCONF_FLAG.unlink()
        return code

    def _boot_update(self, network: bool) -> int | None:
        """`caramos-ota --boot-update`, with or without a connection."""

        answers = self.network, self.site_answers, self.apt.ppa_answers
        self.network = self.apt.ppa_answers = network
        self.site_answers = network and answers[1]
        try:
            return self._run(["--boot-update"])
        finally:
            self.network, self.site_answers, self.apt.ppa_answers = answers

    def _run(self, argv: list[str]) -> int | None:
        """caramos-ota with these arguments: the exit code, None when the power went. Its log is self.log."""

        asked = len(self.landing.requests)
        self.apt.did, self.apt.off = [], False
        if argv[0] != "--boot-update":
            self.screen = []
        self._checks += 1
        log = self.root / f"var/log/caramos-ota/{self._checks}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.touch()
        logging_utils._log_file = log
        output = io.StringIO()
        code = None
        # What caramos-ota leaves in the environment is for the engine it restarts into, not for the next check.
        with mock.patch.dict(os.environ), contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                code = self._main(argv)
            except PowerCut:
                pass
        if self.apt.off:            # also when it went in one of the parts that caramos-ota runs in a thread
            code = None
        self.output, self.log = output.getvalue(), log.read_text(encoding="utf-8")
        requests = self.landing.requests[asked:]
        self.asked = [request.path.partition("?release=")[2] for request in requests
                      if request.path.startswith("/api/rollout")]
        self._nothing_left()
        assert not self.apt.errors, f"the made-up apt could not answer: {self.apt.errors}"
        self._told_nobody(requests)
        return code

    def _main(self, argv: list[str]) -> int | None:
        """cli.main, and again with the arguments of its restart into the caramos-ota that it installed."""

        while True:
            manifest.PRODUCT_VERSION = rollout.release_of(self.apt.dpkg[ENGINE].version)
            try:
                return cli.main(argv)
            except Restart as restart:
                argv = list(restart.args)
            except SystemExit as end:
                return end.code

    # --- what a test looks at ---------------------------------------------------------------------------------------

    @property
    def did(self) -> list[tuple]:
        """What the last check changed on the computer, and its apt-get update, in order."""

        return self.apt.did

    def version(self, package: str) -> str:
        """The version that is fully installed; "" without one."""

        have = self.apt.dpkg.get(package)
        return have.version if have and have.state in ("ii", "hi") else ""

    def versions(self, *packages: str) -> set[str]:
        """The versions these packages have: one, when they belong together."""

        return {self.version(package) for package in packages}

    @property
    def offered(self) -> str:
        """The release that the Update Center and the automatic update have to install after the last check; "" when
        there is nothing."""

        update = json.loads(state.STATE_FILE.read_text(encoding="utf-8"))["available_update"]
        return update["release"] if update else ""

    def lines(self, words: str) -> list[str]:
        """The lines of the last check's log with these words, without their time."""

        return [line.partition("] ")[2] for line in self.log.splitlines() if words in line]

    # --- the borders ------------------------------------------------------------------------------------------------

    def _execv(self, path: str, arguments: list[str]) -> None:
        assert (path, arguments[0]) == ("/usr/bin/caramos-ota", "caramos-ota"), (path, arguments)
        self.apt.did.append(("restart", *arguments[1:]))
        raise Restart(*arguments[1:])

    def _here(self, root: Path | str | None) -> Path:
        """The made-up computer's root for a root that a module of caramos-ota names: "/" is this computer."""

        return self.root if root is None or Path(root) == Path("/") else Path(root)

    def _process(self, args: Any, *_rest: Any, **options: Any) -> subprocess.CompletedProcess:
        """subprocess.run: caramos-ota-update runs in this process, what apt and dpkg answer comes from the model, and
        dpkg --compare-versions is the real one."""

        words = [str(word) for word in args] if not isinstance(args, (str, bytes)) else [str(args)]
        if words[0] == UPDATER:
            return self._updater(words)
        if words[:2] == ["dpkg", "--compare-versions"]:
            return _run(words, *_rest, **options)
        if words[0] not in self.apt.PROGRAMS:
            self._leak(f"the program {words}")
        done = self.apt.run(words, capture=True, allow_fail=True, env=options.get("env"))
        if options.get("check") and done.returncode:
            raise subprocess.CalledProcessError(done.returncode, words, done.stdout, done.stderr)
        return done

    def _updater(self, words: list[str]) -> subprocess.CompletedProcess:
        """caramos-ota-update with these arguments, in this process."""

        try:
            code = update_cli.main(words[1:])
        except SystemExit as end:
            code = end.code
        return subprocess.CompletedProcess(words, code)

    def _upgrade(self, language: str | None = None, *, environment_extra: dict[str, str] | None = None,
                 progress: Any = None, guard: Any = None, offline: bool = False) -> tuple[int, str]:
        """auto_update.run_upgrade: `caramos-ota --upgrade --yes --unattended`, in this process, with the environment it
        gets; its exit code and output."""

        argv = ["--upgrade", "--yes", "--unattended", *(["--offline"] if offline else [])]
        output = io.StringIO()
        with mock.patch.dict(os.environ, {**auto_update.UNATTENDED_ENV, **(environment_extra or {})}), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = self._main(argv)
        if progress is not None:
            progress()
        return code, output.getvalue()

    def _write_version(self, version: str, *, dry_run: bool = False) -> list[Path]:
        """version_metadata.write_version_metadata, for the one file of it that caramos-ota reads here."""

        text = constants.RELEASE_FILE.read_text(encoding="utf-8")
        new = re.sub(r'(?m)^VERSION=.*$', f'VERSION="{version}"', text)
        if new == text:
            return []
        if not dry_run:
            constants.RELEASE_FILE.write_text(new, encoding="utf-8")
        return [constants.RELEASE_FILE]

    def _leak(self, what: str) -> Any:
        self.leaks.append(what)
        raise PermissionError(f"the made-up computer has no way to {what}")

    def _nothing_left(self) -> None:
        """Nor since the last check: a thread of it may be late."""

        leaks, self.leaks = self.leaks, []
        assert not leaks, f"the check wanted to leave this computer: {leaks}"

    def _site(self, address: Any) -> Any:
        """The address, when it is that of the made-up site or the one where nothing answers."""

        if address not in ((LOOPBACK, int(self.landing.url.rpartition(":")[2])), (LOOPBACK, NOWHERE_PORT)):
            self._leak(f"a connection to {address}")
        return address

    def _name(self, host: Any) -> Any:
        """The host, when no name server is asked for it."""

        if host != LOOPBACK:
            self._leak(f"a question to a name server for {host}")
        return host

    def _popen(self, args: Any, *rest: Any, **options: Any) -> subprocess.Popen:
        if list(args[:2]) != ["dpkg", "--compare-versions"]:
            self._leak(f"the program {args}")
        return _Popen(args, *rest, **options)

    def _told_nobody(self, requests: list) -> None:
        """The machine-id and the card's address: in no request, no log and no state file. (The computer's group cannot be
        looked for: it is a number of one or two digits.)"""

        if self.bucket is None:
            return
        texts = [self.log, self.output, *map(str, requests), *map(str, self.landing.reports)]
        texts += [path.read_text(encoding="utf-8") for path in (rollout.STATE_FILE, stats.LAST_FILE) if path.exists()]
        for secret in (self._machine_id, MAC):
            assert not any(secret in text for text in texts), "the machine-id or the card's address was told"


def host_paths() -> list[tuple[Any, str, Path]]:
    """Every absolute path that a module of caramos-ota names, but those of its own files and of the migrations:
    (module, name, path)."""

    found = []
    for module in list(sys.modules.values()):
        name = getattr(module, "__name__", None) or ""
        if name.partition(".")[0] not in ("caramos_ota", "caramos_ota_update") or ".migrations." in name:
            continue
        found += [(module, constant, value) for constant, value in list(vars(module).items())
                  if isinstance(value, Path) and value.is_absolute() and LIBRARY not in value.parents]
    return found
