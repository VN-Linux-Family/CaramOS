"""apt's private view (caramos_convert.view) with the sources of the new release: Linux Mint 27 and Ubuntu 26.04, and
CaramOS's PPA and Lotus for them. The computer's own sources, lists and downloads stay as they are."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from caramos_convert import series
from caramos_convert import view as convert_view
from caramos_convert.journal import sync_folder
from caramos_convert.view import Simulation, UpdateResult, View, ViewError, whose, without_credentials

from . import calendars, computer, drivers, kernel, mint, sources, support

log = logging.getLogger("caramos_upgrade")

WORK = Path("/var/cache/caramos-upgrade")
SHARE = "usr/share/caramos-upgrade/apt"
# The two files with our own sources, there and in /etc/apt/sources.list.d.
OUR_FILES = ("caramos-ppa.sources", "fcitx5-lotus.list")
# More sources, for a test computer that takes the packages from the test PPA.
EXTRA = "etc/caramos-upgrade.d"
# The keys that caramos-ota and caramos-settings-common have on every computer that may go.
KEYS = ("/usr/share/keyrings/caramos-archive-keyring.gpg", "/etc/apt/keyrings/fcitx5-lotus.gpg")
# As Mint's tool does it, with what the new versions recommend. Ubuntu gives an update to a part of the computers first;
# a new release from the middle of that would be one that nobody has tried.
UPGRADE = ("dist-upgrade", "-o", "APT::Get::Always-Include-Phased-Updates=true")
# The apt of 24.04 says this in a simulation of the change to the coreutils and the sudo of 26.04, and then does it
# without trouble (upgrade-facts.md, 3a). The list of changes is whole. Of any other package it is a real fault.
HARMLESS = re.compile(r"E: Conf Broken (?:coreutils-from-uutils|sudo-common)(?::[a-z0-9]+)?")
# An old package of 24.04 and a new one of 26.04 that has files of it and does not say so (Replaces): dpkg stops there, in Ubuntu's
# own upgrade as well. The first comes with Octave and ParaView, the second with ParaView, the other two with Kdenlive. The files
# belong to the new one from then on: dpkg takes them out of its list of the old one, which then goes or stays without them. Only a
# computer that has the old one and gets the new one tells dpkg to go on (steps.packages), and a clash of two others still stops the
# trial run. mysql-client-core-8.0 and mysql-server-core have files in common as well, and are not here on purpose: apt takes the old one
# away first, so there was no clash where it was tried. Should there be one, the trial run stops before anything touches the databases,
# which the script of the new server writes anew for 8.4 and 8.0 cannot read any more.
CLASHES = frozenset({("libopenmpi3t64", "libopenmpi40"), ("python3-paraview", "python3-vtk9"),
                     ("libkf5guiaddons-data", "libkf6guiaddons-bin"), ("libkf5purpose-bin", "libkf6purpose-bin")})
OVERWRITE = "--force-overwrite"
# The other architecture that programs on a computer can have.
OTHER = "i386"
VEYON = re.compile(r"veyon-[a-z]+")
# The kernel ends apt when this program ends, also when nothing here could do it any more. An apt that goes on alone would
# hold the locks of the view, and the next look would find nothing.
WITH_US = ("setpriv", "--pdeathsig", "KILL")
# After a cut apt sees nothing but the files of the download, each in the one version that the plan has. From the lists of the
# whole release it would take what the half-way state seems to want: a library that the plan takes away and that nobody has
# downloaded, and without a network no try ever came to its end. The person's pins have done their part in the plan.
# The solver is that of the apt of 24.04, which has made the plan. The other one, of 26.04, finds no way out of some of the
# states that a cut leaves (8 of 112 that were tried).
HERE = """\
Dir::Etc::SourceParts "{work}/here/sources.list.d";
Dir::Etc::Preferences "/dev/null";
Dir::Etc::PreferencesParts "{work}/here/preferences.d";
Dir::State::Lists "{work}/here/lists";
Dir::Cache::pkgcache "here/pkgcache.bin";
Dir::Cache::srcpkgcache "here/srcpkgcache.bin";
APT::Install-Recommends "false";
APT::Solver "internal";
APT::Sandbox::User "root";
"""
# apt writes its cache of the computer's own lists only when it has a place for it.
NO_CACHE = ("-o", "Dir::Cache::pkgcache=", "-o", "Dir::Cache::srcpkgcache=")


# What --print-uris says of a file: 'https://.../vlc.deb' vlc_1_amd64.deb 1234 SHA256:abc
WANTED = re.compile(r"^'[^']*' (\S+) (\d+)(?: ([A-Za-z0-9]+):([0-9a-f]+))?", re.MULTILINE)


@dataclass(frozen=True)
class File:
    """A package file as the signed list of its source has it."""

    size: int
    kind: str
    digest: str


ON_A_DISK, COPIED = re.compile(r"(?<![\w/])file:(?=/)"), re.compile(r"(?<![\w/])copy:(?=/)")
# apt cannot read the sources at all then, whatever address it names.
UNREADABLE = re.compile(r"E: (?:Malformed|Conflicting values|Type '.*' is not known|The list of sources)")
VERSION = re.compile(r" (?:\*\*\*|   ) (\S+) (-?\d+)\b")
# Below this apt takes a version only when it is told to: those of the backports.
USUAL = 500


@dataclass(frozen=True)
class Offer:
    """A version in apt's table, how much it counts, and the addresses of the sources that have it: none when only this
    computer has it."""

    version: str
    priority: int
    addresses: frozenset[str]


@dataclass(frozen=True)
class Known:
    """What apt knows of a package: the version that is here or `(none)`, the one that would come, and every version, the
    newest first."""

    installed: str
    candidate: str
    offers: tuple[Offer, ...] = ()

    @property
    def addresses(self) -> frozenset[str]:
        """Of the sources that have any version of it."""
        return frozenset().union(*(offer.addresses for offer in self.offers))

    def offered(self) -> bool:
        """Whether the version that would come is in a source, and not only on this computer."""
        return any(offer.addresses for offer in self.offers if offer.version == self.candidate)

    def left_behind(self) -> bool:
        """Whether the version that is here is in no source any more, and another one is."""
        there = {offer.version for offer in self.offers if offer.addresses and offer.priority >= USUAL}
        return bool(there) and self.installed not in there

    def passed_over(self) -> bool:
        """Whether the newest version of all is a build of CaramOS's, and a pin puts another one before it."""
        newest = next((offer for offer in self.offers if offer.addresses and offer.priority >= USUAL), None)
        return newest is not None and "caramos" in newest.version and self.candidate != newest.version


@dataclass
class UpgradeView(View):
    work: Path = WORK
    # The addresses that are left out, because they have nothing for the new release.
    off: Collection[str] = field(default=(), init=False)
    # Old address -> new one, for the sources of this computer that are in sources.MOVED and answer there.
    moved: Mapping[str, str] = field(default=sources.NOWHERE, init=False)
    # apt's words when the last update() failed for a reason that no source explains: nothing is known then.
    trouble: str = field(default="", init=False)
    # Whether dpkg goes on over a file that two packages have (CLASHES). It is in the settings of the view, which at-start reads too.
    overwrite: bool = field(default=False, init=False)
    # Of caramos-convert's two kinds of computers it is always the one with Ubuntu 24.04. Without a word here the view would ask
    # support.sh, which this package does not have.
    release: str = field(default=series.NOBLE.mint, init=False)

    def point_at_target(self, off: Collection[str] = (), moved: Mapping[str, str] = sources.MOVED) -> None:
        """Make the sources of the view anew, without the addresses in `off`, and with those in `moved` at their new place."""
        self.off, used = off, set()
        self._configure()
        for old in self.sources.iterdir():
            old.unlink()
        main = self.root / "etc/apt/sources.list"
        for path in [main, *convert_view._source_files(self.root / "etc/apt/sources.list.d")]:
            if path.is_file():
                modern = path.suffix == ".sources"
                text = convert_view._without_ours(convert_view._read(path), modern, self._left_out)
                used |= {address for entry in convert_view._entries(text, modern)
                         if (address := without_credentials(entry.uri).rstrip("/")) in moved}
                self._add("00-sources.list" if path == main else path.name, sources.mapped(text, modern, moved))
        self.moved = {old: new for old, new in moved.items() if old in used}
        for name in OUR_FILES:
            text = convert_view._read(self.root / SHARE / name)
            for key in KEYS:
                text = text.replace(key, str(self.root / key.lstrip("/")))
            self._add(name, text)
        for path in convert_view._source_files(self.root / EXTRA):
            if path.suffix == ".sources" and convert_view._only_root_writes(path) and convert_view._only_root_writes(path.parent):
                self._add(path.name, convert_view._read(path))

    # apt reads the packages of a source on a disk of this computer (`file:`) where they are, and gives up over them when it may
    # not download. With `copy:` they come into the cache like all others. Outside of apt they keep their own address.
    def _add(self, name: str, text: str) -> None:
        super()._add(name, "\n".join(line if line.lstrip().startswith("#") else ON_A_DISK.sub("copy:", line)
                                      for line in text.split("\n")))

    def _run(self, command: list[str], folder: Path | None = None) -> subprocess.CompletedProcess[str]:
        done = super()._run(command, folder)
        done.stdout, done.stderr = (COPIED.sub("file:", words) for words in (done.stdout, done.stderr))
        return done

    def addresses(self) -> dict[str, set[str]]:
        return {COPIED.sub("file:", address): files for address, files in super().addresses().items()}

    def _look(self, *args: str, program: str = "apt-get") -> list[str]:
        return [*WITH_US, *super()._look(*args, program=program)]

    def update(self) -> UpdateResult:
        result = super().update()
        words = [line for line in self.answer.stderr.splitlines() if line.startswith("E: ")]
        unexplained = self.answer.returncode != 0 and not result.failed
        self.trouble = convert_view._words(self.answer) if unexplained or any(map(UNREADABLE.match, words)) else ""
        return result

    def _configure(self) -> None:
        """With the pins that the packages of the new release bring: these packages come too late for their own upgrade. A
        file of the same name on this computer comes before ours. Without App Center's pin of the old Veyon: the look stops
        for it (`veyon-old`), and says of everything else what it is once the person has taken the new one."""
        super()._configure()
        folder = self.work / "preferences.d"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(mode=0o755)
        for place in (SHARE, "etc/apt/preferences.d"):
            for path in sorted((self.root / place).glob("*")):
                if path.is_file() and (path.suffix == ".pref" or place != SHARE) and path.name != computer.VEYON_PIN.name:
                    shutil.copyfile(path, folder / path.name)
        with (self.work / "apt.conf").open("a", encoding="utf-8") as config:
            # A program that goes keeps its settings, whatever the computer's own apt is told: the way back wants them, and
            # the script of Dropbox stops in a purge on 26.04.
            config.write(f'Dir::Etc::PreferencesParts "{folder}";\nAPT::Get::Purge "false";\n')
            if self.overwrite:
                config.write(f'DPkg::Options:: "{OVERWRITE}";\n')

    def _left_out(self, uri: str) -> bool:
        return bool(whose(uri)) or without_credentials(uri).rstrip("/") in self.off

    def wanted(self, edition: str) -> tuple[list[str], list[str]]:
        """What apt gets besides `dist-upgrade`, for Mint's upgrade and for CaramOS (`gdebi-`: one that goes), and the
        names that no source has although the upgrade cannot do without them."""
        states = self.states()
        here = [name for name, (_, state) in states.items() if state == "installed"]
        table = mint.table()
        needed = [f"caramos-desktop-{edition}", f"mint-meta-{edition}", *kernel.comes(here), *table["must_be_present"]]
        # Nothing on a computer needs Veyon but the person, and apt would rather take it away than bring the libraries of a
        # new version. By its name it stays.
        extras = ["mint-meta-codecs", *mint.additions(edition), *drivers.comes(here), *(name for name in here if VEYON.fullmatch(name))]
        # The new calendar does not have the appointments of the old one.
        if calendar := calendars.OLD in here and calendars.in_use(self.root):
            extras = [calendars.OLD, *(name for name in extras if name != calendars.NEW)]
        # Not candidates(): that knows a package too that only this computer has.
        known = {name for name, one in self.known([*needed, *extras, "base-files", support.COMMON]).items() if one.offered()}
        if absent := [name for name in extras if name not in known]:
            log.warning("no source has these additions of Mint's: %s", " ".join(absent))
        # Mint takes programs away that CaramOS 2 still brings (baobab): those stay.
        ours = self.candidates([f"caramos-desktop-{edition}"]).get(f"caramos-desktop-{edition}", {}).get("Recommends", "")
        kept = {part.split()[0] for part in re.split("[,|]", ours) if part.strip()} | ({calendars.OLD} if calendar else set())
        gone = [*(name for name in mint.removals(edition) if name not in kept), *table["must_be_absent"], *kernel.goes(here),
                *self.replaced_drivers(here, known)]
        goes = [f"{name}-" for name in gone if name in here]
        return ([name for name in [*needed, *extras] if name in known] + self._for_both(here) + goes,
                [name for name in needed if name not in known] + self._too_old(edition))

    def replaced_drivers(self, here: Collection[str], offered: Collection[str]) -> list[str]:
        return drivers.goes(here, offered, self._query("${Depends}")) if drivers.comes(here) else []

    def _for_both(self, here: list[str]) -> list[str]:
        """Mint has a GTK 3 of its own, for amd64 alone. A computer with programs for i386 too, such as Wine or Steam, needs
        the same version of a library for both, and apt would leave all of GTK 3 at the one of the old release. What the
        other source has for both is asked for by its number (`name=version`), with all that was built together with it."""
        pairs = [name for name in here if f"{name}:{OTHER}" in here]
        known = self.known([*pairs, *(f"{name}:{OTHER}" for name in pairs)]) if pairs else {}
        chosen: dict[str, str] = {}
        built = {name: words[0] for name, words in self._query("${source:Package}").items() if words} if pairs else {}
        for name in pairs:
            one, other = known.get(name), known.get(f"{name}:{OTHER}")
            if not one or not other or one.candidate == other.candidate:
                continue
            there = {offer.version for offer in other.offers if offer.addresses and offer.priority >= USUAL}
            if both := [offer.version for offer in one.offers if offer.version in there and offer.addresses]:
                chosen[built[name]] = both[0]
        family = self.known([name for name in here if built.get(name) in chosen]) if chosen else {}
        return [f"{name}={version}" for name, one in family.items() for version in [chosen[built[name]]]
                if any(offer.addresses for offer in one.offers if offer.version == version)]

    def _too_old(self, edition: str) -> list[str]:
        """The packages that say which release this is, where a source has them and in the version of the old one."""
        ours = [f"caramos-desktop-{edition}", support.COMMON]
        return [name for name, one in self.known([*ours, "base-files"]).items() if one.offered()
                and not (support.is_new_caramos(one.candidate) if name in ours else support.is_new_mint(one.candidate))]

    def plan(self, names: Sequence[str]) -> Simulation:
        """What the whole upgrade would do. The sizes are what is still to come and what the disk loses."""
        result = self._apt("-s", *UPGRADE, *convert_view.NO_LOCK, *names)
        errors = [line for line in result.stderr.splitlines() if line.startswith("E: ")]
        if result.returncode != 0 and not (errors and all(map(HARMLESS.fullmatch, errors))):
            return Simulation(error=convert_view._words(result))
        return self.with_sizes(convert_view._changes(result.stdout), list(names), UPGRADE)

    # -- the files
    @property
    def archives(self) -> Path:
        return self.work / "archives"

    def files(self, names: Sequence[str]) -> dict[str, File]:
        """Every file that the whole upgrade needs, by its name in the cache, also those that are there already: apt is
        asked with a cache that is empty, and for the better sum, because it prints MD5 by itself."""
        empty = self.work / "none"
        (empty / "partial").mkdir(parents=True, exist_ok=True)
        result = self._apt(*UPGRADE, "--print-uris", "-o", f"Dir::Cache::Archives={empty}", "-o",
                           "Acquire::ForceHash=SHA256", *names)
        if result.returncode != 0:
            raise ViewError(convert_view._words(result))
        return {match[1]: File(int(match[2]), (match[3] or "").lower(), match[4] or "")
                for match in WANTED.finditer(result.stdout)}

    def tidy(self, files: dict[str, File]) -> None:
        """Take out of the cache what an earlier try has left and this one does not need: old versions, whole or in part."""
        for folder in (self.archives, self.archives / "partial"):
            for path in folder.glob("*.deb*"):
                if path.name.removesuffix(".FAILED") not in files or path.suffix == ".FAILED":
                    path.unlink()

    def not_here(self, files: dict[str, File], *, drop: bool = False) -> list[str]:
        """The files that are missing or are not those of the signed lists. apt itself compares only the size of a file
        that lies there, and after a power cut one can have its size and nothing but zeros in it. `drop`: a wrong one goes,
        so that it comes again."""
        wrong = []
        for name, file in files.items():
            path = self.archives / name
            if not path.is_file():
                wrong.append(name)
            elif path.stat().st_size != file.size or not _is_right(path, file):
                wrong.append(name)
                log.warning("%s is not as its source has it", name)
                if drop:
                    path.unlink()
        return wrong

    def not_there(self, files: Iterable[str]) -> list[str]:
        """The files of an upgrade whose packages are not installed yet."""
        states, versions = self.states(), self.versions()
        return [file for file in files if (package := package_of(file))
                and (states.get(package[0], ("", ""))[1], versions.get(package[0])) != ("installed", package[1])]

    def still_to_come(self, files: dict[str, File]) -> list[str]:
        """Of an upgrade that was cut, the files that it still needs and that are gone or damaged."""
        return self.not_here({file: files[file] for file in self.not_there(files)})

    def bring_again(self, files: dict[str, File], wrong: Sequence[str]) -> tuple[list[str], str]:
        """Those of still_to_come() once more, with a network and by their numbers. The ones that did not come, and apt's words."""
        words = ""
        for file in wrong:
            (self.archives / file).unlink(missing_ok=True)
        if asked := [f"{name}={version}" for name, version in filter(None, map(package_of, wrong))]:
            words = self._run(self._look("download", *asked), self.archives).stderr
        self.sync()
        return self.not_here({file: files[file] for file in wrong}), words

    def bring(self, names: Sequence[str], total: int, progress: Callable[[int, int], None]) -> None:
        """Download what is not here yet, `total` bytes. What has come stays when it fails (ViewError), also the part of a
        file, and the next call goes on from there."""
        self._download((*UPGRADE, *names), total, progress)

    def upgrade_command(self, names: Sequence[str]) -> list[str]:
        """The upgrade itself, from the files that are here. It runs in environment()."""
        self._configure()
        return ["apt-get", "-c", str(self.work / "apt.conf"), *UPGRADE, "--no-download", "-y", *names]

    def only_the_files(self) -> set[str]:
        """The files of the download as the one source of apt (HERE), and the names of the packages in them. Before the first
        package of the upgrade: from then on the programs that this takes can be half there. ViewError when it cannot be done."""
        self._configure()
        here, ready = self.work / "here", self.work / "here.conf"
        ready.unlink(missing_ok=True)
        shutil.rmtree(here, ignore_errors=True)
        for folder in ("sources.list.d", "preferences.d", "lists/partial"):
            (here / folder).mkdir(parents=True)
        (here / "apt.conf").write_text(HERE.format(work=self.work), encoding="utf-8")
        (here / "sources.list.d/here.list").write_text(f"deb [trusted=yes] copy:{self.work} here/\n", encoding="utf-8")
        found: dict[str, str] = {}
        there = {path.name for path in self.archives.glob("*.deb")}
        asked = [f"{name}={version}" for name, version in filter(None, map(package_of, sorted(there)))]
        shown = self._run(self._look("show", *asked, program="apt-cache")) if asked else None
        for stanza in shown.stdout.split("\n\n") if shown else ():
            fields = dict(re.findall(r"^(Package|Version|Architecture): (\S+)$", stanza, re.MULTILINE))
            if len(fields) == 3:
                file = f"{fields['Package']}_{fields['Version'].replace(':', '%3a')}_{fields['Architecture']}.deb"
                if file in there:
                    found[file] = re.sub(r"^Filename: .*$", f"Filename: archives/{file}", stanza.strip("\n"), flags=re.MULTILINE)
        if lost := sorted(there - set(found)):
            raise ViewError(f"no list has {', '.join(lost[:5])}" if shown is None or not shown.stderr else convert_view._words(shown))
        (here / "Packages").write_text("\n\n".join(found.values()) + "\n", encoding="utf-8")
        done = self._run(["apt-get", "-c", str(self.work / "apt.conf"), "-c", str(here / "apt.conf"), "update"])
        if done.returncode or not list((here / "lists").glob("*Packages*")):
            raise ViewError(convert_view._words(done))
        self.sync()
        # Last of all, for this file says that the rest is whole. After a cut before it, all of it is made anew.
        os.replace(here / "apt.conf", ready)
        sync_folder(self.work)
        return self.in_the_files()

    def in_the_files(self) -> set[str]:
        """The names of those packages, as apt has them. Empty when only_the_files() has not come to its end."""
        if not (self.work / "here.conf").exists():
            return set()
        try:
            text = (self.work / "here/Packages").read_text(encoding="utf-8")
        except OSError:
            return set()
        pairs = re.findall(r"^Package: (\S+)$(?:\n.+)*?\nArchitecture: (\S+)$", text, re.MULTILINE)
        return {name if architecture in ("all", "amd64") else f"{name}:{architecture}" for name, architecture in pairs}

    def _here(self) -> list[str]:
        """The settings for a call of apt after a cut."""
        self._configure()
        return ["-c", str(self.work / "apt.conf"), *(["-c", str(self.work / "here.conf")] if (self.work / "here.conf").exists() else [])]

    def repair_command(self) -> list[str]:
        """What is half there after a failed upgrade is made whole, from the same files."""
        return ["apt-get", *self._here(), "-f", "install", "--no-download", "-y"]

    def torn(self) -> list[str]:
        """The files of the packages that dpkg wants to have unpacked once more, because the power went while it put their files in
        place. apt leaves such a package alone when its version is the new one already, and nothing would ever put it right."""
        versions = self.versions()
        files = {pair: str(path) for path in sorted(self.archives.glob("*.deb")) if (pair := package_of(path.name))}
        torn = sorted(name for name, (_, state) in self.states().items() if state in ("half-installed", "reinstreq"))
        return [files[name, versions[name]] for name in torn if (name, versions.get(name, "")) in files]

    def rest_command(self, names: Sequence[str]) -> list[str]:
        """The rest of an upgrade that was cut, from the same files. `names` are all that comes and goes, so that nothing is left
        for apt to find: what a package only recommends it brings with a new version of that package alone. `-f`: also from a
        state that repair_command() could only put right by taking away more than the person has read about."""
        return ["apt-get", *self._here(), "-f", *UPGRADE, "--no-install-recommends", "--no-download", "-y", *names]

    def owners(self, path: str) -> set[str]:
        """The packages that have this file, without their architecture."""
        shown = self._run(["dpkg-query", f"--admindir={self.root / 'var/lib/dpkg'}", "--search", path]).stdout
        return {name.partition(":")[0] for line in shown.splitlines() if line.endswith(f": {path}") and not line.startswith("diversion by ")
                for name in line.removesuffix(f": {path}").split(", ")}

    def heirs(self) -> set[str]:
        """What the empty packages with an old name lead to, as `network-manager-gnome` to `network-manager-applet`."""
        empty = [name for name, section in self._query("${Section}").items() if section and section[0].endswith("oldlibs")]
        return {name for package in empty for name in self.needs(package)}

    def auto_command(self, names: Sequence[str]) -> list[str]:
        """Nobody has asked for these by name: they may go with what needs them."""
        return ["apt-mark", "-c", str(self.work / "apt.conf"), "auto", *names]

    def takes(self, command: Sequence[str]) -> tuple[str, ...]:
        """The packages that this command would take away."""
        return convert_view._changes(self._run([*command, "-s", *convert_view.NO_LOCK]).stdout).removals

    def own_faults(self) -> list[str]:
        """What the computer's own apt, with its own sources and settings, cannot live with. Every later `apt update` would
        end with it."""
        done = self._run(["apt-get", *NO_CACHE, *convert_view.NO_LOCK, "-s", "check"])
        return [without_credentials(line) for line in done.stderr.splitlines() if line.startswith("E: ")]

    def forget(self) -> None:
        """All of it goes: the lists, the settings and the downloads."""
        shutil.rmtree(self.work, ignore_errors=True)

    def known(self, names: Collection[str], *, here: bool = False) -> dict[str, Known]:
        """apt's answer for each of the installed packages. `here`: from the computer's own sources and lists, as they
        were read last, and not from those of the new release."""
        command = ["apt-cache", *NO_CACHE] if here else self._look(program="apt-cache")
        found: dict[str, Known] = {}
        name, versions, offers = "", ["", ""], []
        for line in [*self._run([*command, "policy", *names]).stdout.splitlines(), "end:"]:
            if line and not line[0].isspace():
                if name:
                    found[name] = Known(*versions, tuple(Offer(version, priority, frozenset(addresses))
                                                         for version, priority, addresses in offers))
                name, versions, offers = line.removesuffix(":"), ["", ""], []
            elif match := re.match(r"  (Installed|Candidate): (\S+)", line):
                versions[match[1] == "Candidate"] = match[2]
            elif match := VERSION.match(line):
                offers.append((match[1], int(match[2]), set()))
            elif offers and (match := re.match(r"\s+-?\d+ ([a-z][a-z0-9+.-]*:\S+) ", line)):
                offers[-1][2].add(without_credentials(match[1]).rstrip("/"))
        return found


def package_of(file: str) -> tuple[str, str] | None:
    """The name of the package, as apt has it, and its version, from the name of its file in the cache."""
    if len(words := file.removesuffix(".deb").split("_")) != 3:
        return None
    name, version, architecture = words
    return name if architecture in ("all", "amd64") else f"{name}:{architecture}", version.replace("%3a", ":")


def _is_right(path: Path, file: File) -> bool:
    if file.kind not in hashlib.algorithms_guaranteed:
        # A source of the person's without a sum that this program knows: apt has judged it when it came.
        return True
    with path.open("rb") as data:
        return hashlib.file_digest(data, file.kind).hexdigest() == file.digest
