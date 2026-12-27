"""apt's private view (caramos_convert.view) with the sources of the new release: Linux Mint 27 and Ubuntu 26.04, and
CaramOS's PPA and Lotus for them. The computer's own sources, lists and downloads stay as they are."""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import subprocess
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from caramos_convert import view as convert_view
from caramos_convert.view import Simulation, UpdateResult, View, ViewError, whose, without_credentials

from . import computer, drivers, kernel, mint, sources, support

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
# The other architecture that programs on a computer can have.
OTHER = "i386"
VEYON = re.compile(r"veyon-[a-z]+")
# The kernel ends apt when this program ends, also when nothing here could do it any more. An apt that goes on alone would
# hold the locks of the view, and the next look would find nothing.
WITH_US = ("setpriv", "--pdeathsig", "KILL")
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
        # Not candidates(): that knows a package too that only this computer has.
        known = {name for name, one in self.known([*needed, *extras, "base-files", support.COMMON]).items() if one.offered()}
        if absent := [name for name in extras if name not in known]:
            log.warning("no source has these additions of Mint's: %s", " ".join(absent))
        # Mint takes programs away that CaramOS 2 still brings (baobab): those stay.
        ours = self.candidates([f"caramos-desktop-{edition}"]).get(f"caramos-desktop-{edition}", {}).get("Recommends", "")
        kept = {part.split()[0] for part in re.split("[,|]", ours) if part.strip()}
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

    def bring(self, names: Sequence[str], total: int, progress: Callable[[int, int], None]) -> None:
        """Download what is not here yet, `total` bytes. What has come stays when it fails (ViewError), also the part of a
        file, and the next call goes on from there."""
        self._download((*UPGRADE, *names), total, progress)

    def upgrade_command(self, names: Sequence[str]) -> list[str]:
        """The upgrade itself, from the files that are here. It runs in environment()."""
        self._configure()
        return ["apt-get", "-c", str(self.work / "apt.conf"), *UPGRADE, "--no-download", "-y", *names]

    def repair_command(self) -> list[str]:
        """What is half there after a failed upgrade is made whole, from the same files."""
        return ["apt-get", "-c", str(self.work / "apt.conf"), "-f", "install", "--no-download", "-y"]

    def add_command(self, names: Sequence[str]) -> list[str]:
        """These as well, from the same files, and nothing goes for them."""
        return ["apt-get", "-c", str(self.work / "apt.conf"), "install", "--no-download", "--no-remove", "-y", *names]

    def auto_command(self, names: Sequence[str]) -> list[str]:
        """Nobody has asked for these by name: they may go with what needs them."""
        return ["apt-mark", "-c", str(self.work / "apt.conf"), "auto", *names]

    def repair_takes(self) -> tuple[str, ...]:
        """The packages that this repair would take away."""
        return convert_view._changes(self._run([*self.repair_command(), "-s", *convert_view.NO_LOCK]).stdout).removals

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


def _is_right(path: Path, file: File) -> bool:
    if file.kind not in hashlib.algorithms_guaranteed:
        # A source of the person's without a sum that this program knows: apt has judged it when it came.
        return True
    with path.open("rb") as data:
        return hashlib.file_digest(data, file.kind).hexdigest() == file.digest
