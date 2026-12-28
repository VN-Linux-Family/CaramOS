"""The private view of apt: the package sources of this computer with those of CaramOS and Lotus beside them, before the
person has said yes (design 4.6).

apt reads the computer's own dpkg status, pins, holds, keys, proxy and passwords, but its sources, package lists and
downloads are below `work`. Nothing outside `work` changes until somebody runs install_command(). Four other changes
would come by themselves:
- the programs that the computer runs after every `apt-get update` write the catalogue of Software Manager and the search
  of command-not-found: CONFIG switches them off;
- the person's own programs for the time before an install would run at every simulation: LOOK switches them off, and
  only the install itself starts them;
- a download of half an hour would keep dpkg's lock from everybody else: NO_LOCK;
- asked with --print-uris about packages that are all there already, apt notes in the computer's extended_states that a
  person wants them: with_sizes() does not ask then.
"""

from __future__ import annotations

import contextlib
import glob
import hashlib
import logging
import os
import re
import shlex
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import IO, TYPE_CHECKING

from . import person, series, support

if TYPE_CHECKING:
    from .mint_upgrade import MintUpgrade

log = logging.getLogger("caramos_convert")

# Whose a file is that has to move. "own": the person's source or key of Lotus, which the way back names. "caramos": one
# of CaramOS's PPA, which it never names, because that source would bring CaramOS's packages back.
OWN, CARAMOS = "own", "caramos"
PPA_SOURCES = "caramos-ppa.sources"
# The files that caramos-ota and caramos-settings-common bring. apt/ of this package has a copy of each, and apt-resolute/ of
# the two sources for a Mint 27.
OUR_FILES = {
    Path(f"/etc/apt/sources.list.d/{PPA_SOURCES}"): CARAMOS,
    Path("/usr/share/keyrings/caramos-archive-keyring.gpg"): CARAMOS,
    Path("/etc/apt/sources.list.d/fcitx5-lotus.list"): OWN,
    Path("/etc/apt/keyrings/fcitx5-lotus.gpg"): OWN,
}
# Mint's own lists. Its program for the point upgrade writes the first anew and deletes the second.
MINT_LISTS = (Path("/etc/apt/sources.list.d/official-package-repositories.list"),
              Path("/etc/apt/sources.list.d/official-source-repositories.list"))
# With one of them there the new caramos-ota does not seed its ledger, and refuses every later update or runs the
# migrations of 1.x over the packages.
LEFTOVERS = (Path("/etc/caramos-release"), Path("/var/lib/caramos-ota/migrations.json"))
SHARE = series.SHARE
# More sources, and pins with them, for a test computer that takes the packages from the test PPA.
EXTRA = "etc/caramos-convert.d"
# With this file in EXTRA support.sh lets a Mint 27 in before CaramOS 2 is out. Our PPA has nothing for it then and does not
# answer: the sources in EXTRA take its place (README.md, "Linux Mint 27").
TEST_OF_2 = "caramos-2.0-test"

# apt reads it after the computer's own settings, so these win. Every update of a list, every simulation and the install
# itself goes through it. The cleared index targets are pictures and descriptions for Software Manager and the like: more
# to download than the lists themselves, and a mirror that has a broken one would stop the conversion for nothing. With
# `quiet` at 2 apt would not say how much room the packages take. A list whose source is not there any more stays: below
# 22.3 every look reads two sets of sources, those of the computer and Mint's new ones, and somebody with a mirror of Ubuntu
# would download all of both lists each time. Without Use-Pty apt gives dpkg a terminal of its own, and closes it when dpkg
# has ended, with whatever it has not read yet: on a busy computer the lines that say why it failed. So dpkg writes straight
# to where apt itself writes, line by line. Never together with APT::Status-Fd=1: apt closes that descriptor for dpkg, and
# every script would fail at its first echo (locks.run() has a pipe for the status). The price: /var/log/apt/term.log stays
# empty for these installs, and /var/log/caramos-convert.log has it all.
CONFIG = """\
Dir::Etc::SourceList "/dev/null";
Dir::Etc::SourceParts "{work}/sources.list.d";
Dir::State::Lists "{work}/lists";
Dir::Cache "{work}";
Dir::Cache::Archives "{work}/archives";
Dir::Cache::pkgcache "pkgcache.bin";
Dir::Cache::srcpkgcache "srcpkgcache.bin";
Dir::Log::Planner "{work}/eipp.log.xz";
#clear APT::Update::Pre-Invoke;
#clear APT::Update::Post-Invoke;
#clear APT::Update::Post-Invoke-Success;
#clear APT::Update::Post-Invoke-Stats;
#clear APT::Update::Auth-Failure;
#clear Acquire::IndexTargets::deb::DEP-11;
#clear Acquire::IndexTargets::deb::DEP-11-icons-small;
#clear Acquire::IndexTargets::deb::DEP-11-icons;
#clear Acquire::IndexTargets::deb::DEP-11-icons-hidpi;
#clear Acquire::IndexTargets::deb::DEP-11-icons-large;
#clear Acquire::IndexTargets::deb::DEP-11-icons-large-hidpi;
#clear Acquire::IndexTargets::deb::CNF;
#clear Acquire::IndexTargets::deb::Contents-deb;
APT::Get::List-Cleanup "false";
APT::Keep-Downloaded-Packages "true";
APT::Get::AutomaticRemove "false";
APT::Install-Suggests "false";
quiet "1";
Acquire::Languages "none";
Acquire::Retries "3";
DPkg::Lock::Timeout "600";
DPkg::Options {{ "--force-confdef"; "--force-confold"; }};
DPkg::Use-Pty "false";
"""
# Read after CONFIG by every call but the install itself: before the yes no program of the person runs, not even one that
# is meant for the time before an install.
LOOK = """\
#clear APT::Install::Pre-Invoke;
#clear AptCli::Hooks::Install;
#clear AptCli::Hooks::Upgrade;
"""
INSTALL = ("install", "--no-install-recommends")
# A slow disk needs a minute for a whole download.
SYNC_SECONDS = 180
# For a call that changes nothing: it waits for nobody, and nobody waits for it.
NO_LOCK = ("-o", "Debug::NoLocking=1")

# The names that apt reads in a sources.list.d; it leaves out every other file.
SOURCE_NAME = re.compile(r"[A-Za-z0-9_:-][A-Za-z0-9_:.-]*\.(?:list|sources)")
ONE_LINE = re.compile(r"\s*deb(?:-src)?\s+(?:\[[^\]]*\]\s*)?(?P<uri>[^\s#]+)")
OFF = ("no", "false", "without", "off", "disable", "0")
CREDENTIALS = re.compile(r"(?<=://)[^/\s]*@")
# 'Get:9 https://… noble/main amd64 Packages [1 kB]': how apt says what came of the file with this number.
ANSWER = re.compile(r"(?:Err|Get|Hit):(\d+) ")
ADDRESS = re.compile(r"[a-z][a-z0-9+.-]*:/[^\s'\"]*")
LOTUS_HOST = "fcitx5-lotus.pages.dev"
PPA_HOSTS = ("ppa.launchpadcontent.net", "ppa.launchpad.net")
PPA_PATH = "/vietnamlinuxfamily/caram-os/ubuntu"
# How apt names its lists, also those of the test PPA.
PPA_LISTS = re.compile(r"_vietnamlinuxfamily_caram-os(?:-[a-z]+)?_ubuntu_")
LOCAL = ("file", "copy", "cdrom")
# What a release of CaramOS needs of itself: these come out first, and the caramos-ota of their number hours later.
RELEASE = ("caramos-desktop-cinnamon", "caramos-desktop-xfce", "caramos-settings-common", "caramos-settings-cinnamon",
           "caramos-settings-xfce", "caramos-branding", "caramos-ota")
# `caramos-ota (>= 1.7.0.5~)`, between the commas of a Depends.
NEEDS = re.compile(r"\s*([a-z0-9][a-z0-9+.-]*)(?::any)?(?:\s*\((<<|<=|=|>=|>>)\s*([^\s)]+)\))?\s*")

UNMET = "The following packages have unmet dependencies:\n"
DISK_SPACE = re.compile(r"^After this operation, ([\d.]+) ([kMGT]?)B (of additional )?disk space will be ", re.MULTILINE)
UNITS = {"": 1, "k": 10**3, "M": 10**6, "G": 10**9, "T": 10**12}


class ViewError(Exception):
    """apt or dpkg could not do it; the text is their own words."""


@dataclass(frozen=True)
class Aside:
    """A file, by its path on the computer, that cannot stay beside the files of CaramOS's packages. Without `line` it
    has to move. With one the conversion has to stop: the file also has sources that are not ours to move, or it is
    /etc/apt/sources.list, and the person has to look at this line."""

    path: Path
    kind: str
    line: int | None


@dataclass(frozen=True)
class UpdateResult:
    """`failed`: the address of each source that could not be read, without user name and password. `offline`: not one
    source on a server could be. `clock`: apt says that a source is from the future, so the clock here is behind."""

    failed: list[str]
    offline: bool
    clock: bool = False


@dataclass(frozen=True)
class Simulation:
    """What apt would do. `error` is empty, or apt's own words, and then nothing else counts. `download_bytes` is what is
    not in the cache yet; `disk_bytes` is negative when the computer has more room afterwards."""

    installs: tuple[str, ...] = ()
    upgrades: tuple[str, ...] = ()
    removals: tuple[str, ...] = ()
    download_bytes: int = 0
    disk_bytes: int = 0
    error: str = ""


@dataclass(frozen=True)
class Entry:
    """An address in a file of sources that is switched on, and its line, counted from 1."""

    line: int
    uri: str


@dataclass
class View:
    root: Path = Path("/")
    work: Path = Path("/var/cache/caramos-convert")
    # Of Linux Mint, as prepare() was told.
    release: str = field(default="", init=False)
    # Mint's own upgrade to 22.3, for as long as it is still to come (mint_upgrade.py). The view has Mint's new list then, and
    # not the lists of the computer.
    upgrade: MintUpgrade | None = field(default=None, init=False)
    # What that upgrade takes away. Nothing else may go.
    allowed_removals: tuple[str, ...] = field(default=(), init=False)
    # What came of the last update().
    updated: UpdateResult = field(default_factory=lambda: UpdateResult([], False), init=False)
    # apt's own answer to the last update().
    answer: subprocess.CompletedProcess[str] | None = field(default=None, init=False, repr=False)
    # The lists of CaramOS's PPA that keep() found: name, content, and the time of the file.
    kept: dict[str, tuple[bytes, int]] = field(default_factory=dict, init=False, repr=False)

    @property
    def sources(self) -> Path:
        return self.work / "sources.list.d"

    @property
    def ahead(self) -> list[str]:
        """What apt gets before the names of CaramOS's packages when it is asked about the whole conversion: all of Mint's
        upgrade that is still to come."""
        return self.upgrade.arguments if self.upgrade else []

    def prepare(self, *, release: str) -> list[Aside]:
        """Make the sources of the view, and say which files of the computer are in the way of CaramOS's own."""
        self.release = release
        self._configure()
        for old in self.sources.iterdir():
            old.unlink()
        asides, kinds = [], dict(OUR_FILES)
        main = self.root / "etc/apt/sources.list"
        for path in [main, *_source_files(self.root / "etc/apt/sources.list.d")]:
            if not path.is_file():
                continue
            place = Path("/") / path.relative_to(self.root)
            if self.upgrade and place in MINT_LISTS:
                continue
            text, modern = _read(path), path.suffix == ".sources"
            entries = _entries(text, modern)
            ours = [entry for entry in entries if whose(entry.uri)]
            others = [entry for entry in entries if not whose(entry.uri)]
            # CaramOS's PPA counts more than Lotus beside it, and more than the name of the file.
            kind = CARAMOS if any(whose(entry.uri) == CARAMOS for entry in ours) else OUR_FILES.get(place, OWN)
            if place in OUR_FILES:
                kinds[place] = kind
                # Moving it would take the person's other repository away without a word.
                if others:
                    asides.append(Aside(place, kind, others[0].line))
            elif ours and (others or path == main):
                asides += [Aside(place, whose(entry.uri), entry.line) for entry in ours]
            elif ours:
                asides.append(Aside(place, kind, None))
            # Also a file in which we find no source: when apt cannot read it, the simulation has to say so.
            if others or path == main or not (ours or place in OUR_FILES):
                self._add("00-sources.list" if path == main else path.name, _without_ours(text, modern))
        named = {aside.path for aside in asides}
        asides += [Aside(place, kind, None) for place, kind in kinds.items()
                   if place not in named and os.path.lexists(self.root / place.relative_to("/"))]
        if self.upgrade:
            self._add(MINT_LISTS[0].name, self.upgrade.sources)
        self._add_ours()
        return asides

    def update(self) -> UpdateResult:
        """Read every source of the view anew. One that does not answer keeps the list it had, and so does CaramOS's PPA
        when a release is halfway out and keep() was called."""
        self.answer = result = self._apt("update")
        if self.kept and self.not_out_yet():
            log.warning("a new release is halfway out, so this goes on with the one before it")
            for name, (data, changed) in self.kept.items():
                path = self.work / "lists" / name
                path.write_bytes(data)
                # By this time apt asks the server whether there is something newer.
                os.utime(path, ns=(changed, changed))
        known = self.addresses()
        lines = without_credentials(result.stdout + result.stderr).splitlines()
        # A repository without a Release file is asked for its index in one form of compression after the other, all under
        # one number. An "Err:" for each that is missing means nothing when another one came.
        answers = {match[1]: line for line in lines if (match := ANSWER.match(line))}
        errors = [line for line in answers.values() if line.startswith("Err:")]
        errors += [line for line in lines if line.startswith(("E: ", "W: Failed to fetch "))]
        failed: list[str] = []
        for line in errors:
            for word in ADDRESS.findall(line):
                # An error names the address of the source, or of one of its files.
                near = [address for address in known if f"{word.rstrip('/')}/".startswith(f"{address}/")]
                failed += [address for address in near[:1] if address not in failed]
        servers = [address for address in known if address.partition(":")[0] not in LOCAL]
        offline = bool(servers) and set(servers) <= set(failed)
        self.updated = UpdateResult(failed, offline, clock=any(" is not valid yet " in line for line in lines))
        return self.updated

    def not_out_yet(self) -> list[str]:
        """The packages of a release of CaramOS that the others of it ask for, and that no source has in that version yet.
        Launchpad's index has one version of each package, so there is no older set to take instead. A version that is there
        and that apt may not take, because of a pin of the person's, is no reason to wait: nothing would ever change."""
        there: dict[str, list[str]] = {}
        for fields in self._shown("--all-versions", RELEASE):
            there.setdefault(fields["Package"], []).append(fields["Version"])
        short: list[str] = []
        for fields in self.candidates(list(RELEASE)).values():
            for part in ",".join((fields.get("Pre-Depends", ""), fields.get("Depends", ""))).split(","):
                match = NEEDS.fullmatch(part)
                if match and match[1] in RELEASE and match[1] not in short and not _is_met(there.get(match[1], []), match[2], match[3]):
                    short.append(match[1])
        return short

    def keep(self) -> None:
        """From here on a release that comes out only in part does not count: the packages of the one before it are here, or
        on this computer already. For this object, and only when the set of the lists is whole."""
        if "caramos-ota" in self.candidates(["caramos-ota"]) and not self.not_out_yet():
            paths = [path for path in (self.work / "lists").glob("*") if PPA_LISTS.search(path.name) and path.is_file()]
            self.kept = {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths}

    def addresses(self) -> dict[str, set[str]]:
        """The address of each source of the view, without credentials and the / at its end, the longest first, and the
        names of the files that have it."""
        found: dict[str, set[str]] = {}
        for path in _source_files(self.sources):
            for entry in _entries(_read(path), path.suffix == ".sources"):
                found.setdefault(without_credentials(entry.uri).rstrip("/"), set()).add(path.name)
        return dict(sorted(found.items(), key=lambda item: -len(item[0])))

    def simulate(self, names: list[str], *, purge: bool = False, ignore_holds: bool = False, sizes: bool = True,
                 options: Sequence[str] = ()) -> Simulation:
        """What installing (or purging) the packages would do, without the packages that they only recommend. `gdebi-` is
        one to remove. Without `sizes` it takes half the time, and both are 0: with_sizes() can still find them."""
        command = (*(("purge",) if purge else INSTALL), *(("--ignore-hold",) if ignore_holds else ()), *options)
        result = self._apt("-s", *command, *names)
        if result.returncode != 0:
            return Simulation(error=_words(result))
        simulation = _changes(result.stdout)
        return self.with_sizes(simulation, names, command) if sizes else simulation

    def with_sizes(self, simulation: Simulation, names: list[str], command: Sequence[str] = INSTALL) -> Simulation:
        """A simulation of installing these packages that was made without its sizes, with them: the bytes that are still
        to come, and those that the disk loses. `-s` tells neither. Not with --assume-no: apt asks no question when only
        the packages change that the command names, and installs them. --print-uris ends before anything is installed,
        and takes no lock. But when there is nothing to do it writes the computer's extended_states."""
        if simulation.error or not (simulation.installs or simulation.upgrades or simulation.removals):
            return simulation
        listed = self._apt(*command, "--print-uris", *names)
        if listed.returncode != 0:
            return Simulation(error=_words(listed))
        # 'https://…/vlc.deb' vlc.deb 1234 SHA256:…, one line for each file that is not in the cache.
        download = sum(int(size) for size in re.findall(r"^'.*' \S+ (\d+)", listed.stdout, re.MULTILINE))
        change = DISK_SPACE.search(listed.stdout)
        disk = round(float(change[1]) * UNITS[change[2]]) if change else 0
        return replace(simulation, download_bytes=download, disk_bytes=disk if change and change[3] else -disk)

    def fetch(self, names: list[str], progress: Callable[[int, int], None]) -> None:
        """Download what installing the packages needs and is not here yet. `progress` gets the bytes that have come and
        those of the whole. Files that came stay when it fails (ViewError), and the next call goes on."""
        planned = self.simulate(names)
        if planned.error:
            raise ViewError(planned.error)
        total = planned.download_bytes
        progress(0, total)
        if not (planned.installs or planned.upgrades):
            return
        self._download((*INSTALL, *names), total, progress)

    def _download(self, what: Sequence[str], total: int, progress: Callable[[int, int], None]) -> None:
        """Bring the files that this command of apt-get needs, `total` bytes. ViewError when one does not come."""
        reader, writer = os.pipe()
        command = self._look(*what, "--download-only", "-y", *NO_LOCK, "-o", f"APT::Status-Fd={writer}")
        with tempfile.TemporaryFile("w+", errors="replace") as output:
            # When `progress` fails, because somebody wants to stop, apt goes too: a closed pipe alone does not end it, and the whole
            # download would be waited for.
            with (subprocess.Popen(command, env=self.environment(), stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                                   pass_fds=(writer,)) as process, open(reader, encoding="utf-8") as status):
                os.close(writer)
                try:
                    for line in status:
                        kind, _, percent, *_ = [*line.split(":"), "", "", ""]
                        if kind == "dlstatus":
                            progress(min(total, int(total * float(percent) / 100)), total)
                except BaseException:
                    process.terminate()
                    raise
            output.seek(0)
            result = subprocess.CompletedProcess(command, process.returncode, "", output.read())
        _note(result)
        if result.returncode != 0:
            raise ViewError(_words(result))
        progress(total, total)

    def sync(self) -> None:
        """Have on the disk what is in the view: after a power cut an install goes on from it, and neither apt nor this class
        syncs its files. Only their file system, because os.sync() waits for every one, also for a network drive that does
        not answer. When it takes too long the work goes on: only a cut at a bad moment could still do harm then."""
        command = ["sync", "--file-system", str(self.work)]
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            code = process.wait(SYNC_SECONDS)
            log.log(logging.WARNING if code else logging.INFO, "%s: %s", shlex.join(command), code)
        except subprocess.TimeoutExpired:
            log.warning("%s: not done after %s seconds", shlex.join(command), SYNC_SECONDS)
            process.kill()
            # One that waits for its disk ends when the disk is done, not before.
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(1)

    def install_command(self, names: list[str]) -> list[str]:
        """The install itself, from the files that fetch() brought and with the configuration files that the person has
        (CONFIG has dpkg's options for it). It runs in environment(). The person's own programs run around it, as around
        every other install."""
        self._configure()
        return ["apt-get", "-c", str(self.work / "apt.conf"), *INSTALL, "--no-download", "-y", *names]

    def unpack(self, name: str) -> Path:
        """The files of the version of a package that apt would install, in a folder of the view. Nothing is installed, and
        none of its programs runs."""
        folder = self.work / name
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        result = self._run(self._look("download", name), folder)
        packages = list(folder.glob("*.deb"))
        if result.returncode == 0 and packages:
            result = self._run(["dpkg-deb", "--extract", str(packages[0]), str(folder / "files")])
        if result.returncode != 0 or not packages:
            raise ViewError(_words(result))
        return folder / "files"

    def candidates(self, names: list[str]) -> dict[str, dict[str, str]]:
        """The fields of the version that apt would install, for each of the packages that it knows."""
        found: dict[str, dict[str, str]] = {}
        for fields in self._shown("--no-all-versions", names):
            found.setdefault(fields["Package"], fields)
        return found

    def _shown(self, which: str, names: Sequence[str]) -> list[dict[str, str]]:
        """The fields of each version that `apt-cache show` has for the packages."""
        shown = self._run(self._look("show", which, *names, program="apt-cache"))
        stanzas = [dict(line.split(": ", 1) for line in stanza.splitlines() if re.match(r"[\w-]+: ", line))
                   for stanza in shown.stdout.split("\n\n")]
        return [fields for fields in stanzas if "Package" in fields]

    def states(self) -> dict[str, tuple[str, str]]:
        """What dpkg says of each package: what the person wants (`install`, `hold`) and what it is (`installed`, or
        `reinstreq` when dpkg itself asks for the package again). Named as apt names them."""
        found = {}
        for name, (want, state, flag) in self._query("${db:Status-Want} ${db:Status-Status} ${db:Status-Eflag}").items():
            found[name] = (want, state if flag == "ok" else flag)
        return found

    def versions(self) -> dict[str, str]:
        """The version of each package that dpkg has files of, also when it is only half there."""
        return {name: version[0] for name, version in self._query("${Version}").items() if version}

    def needs(self, package: str) -> list[str]:
        """The installed packages that this installed one names in its Depends, in that order."""
        depends = re.split("[,|]", " ".join(self._query("${Depends}").get(package, [])))
        states = self.states()
        named = [words[0].partition(":")[0] for words in map(str.split, depends) if words]
        return [name for name in named if states.get(name, ("", ""))[1] == "installed"]

    def without_checksum(self, names: list[str]) -> list[str]:
        """Which of the packages have a configuration file whose checksum dpkg has not noted, because of a power cut right
        after it had put the file in its place. Its status still says `newconffile`, or after an upgrade the checksum of
        the older file, while the file is that of the package in the cache. A person's own file is neither."""
        form = r"${Package} ${Conffiles}\n"
        command = ["dpkg-query", f"--admindir={self.root / 'var/lib/dpkg'}", "--show", f"--showformat={form}", *names]
        found, versions = [], None
        # `<package>  /etc/a <checksum>`, and a line for each further file, which begins with a space.
        for lines in re.split(r"\n(?! )", self._run(command).stdout):
            noted = dict(re.findall(r" (/.*) (newconffile|[0-9a-f]{32})$", lines, re.MULTILINE))
            here = {path: _md5(self.root / path.lstrip("/")) for path in noted}
            other = {path: here[path] for path in noted if here[path] not in ("", noted[path])}
            if "newconffile" not in noted.values():
                if not other:
                    continue
                versions = self.versions() if versions is None else versions
                if not self._has_file_of(lines.split()[0], versions, other):
                    continue
            found.append(lines.split()[0])
        return found

    def _has_file_of(self, name: str, versions: dict[str, str], files: dict[str, str]) -> bool:
        """Whether one of the files, each with its checksum, is as the installed version of the package brings it. The
        archive is read only until each of them was seen: a person's own change, the usual case, matches none, and the rest
        of a large .deb would take seconds."""
        package = self.work / "archives" / f"{name}_{versions.get(name, '').replace(':', '%3a')}"
        for archive in package.parent.glob(f"{glob.escape(package.name)}_*.deb"):
            with subprocess.Popen(["dpkg-deb", "--fsys-tarfile", str(archive)], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
                try:
                    unseen = set(files)
                    with tarfile.open(fileobj=process.stdout, mode="r|") as members:
                        for member in members:
                            path = "/" + member.name.removeprefix("./")
                            wanted = files.get(path)
                            if wanted and member.isfile() and _digest(members.extractfile(member)) == wanted:
                                return True
                            unseen.discard(path)
                            if not unseen:
                                break
                except tarfile.TarError as error:
                    log.warning("%s cannot be read: %s", archive.name, error)
                finally:
                    # dpkg-deb and its decompressor would otherwise write on into a pipe that nobody reads.
                    process.kill()
        return False

    def check(self) -> str:
        """Empty, or apt's words about packages that already miss what they depend on."""
        result = self._apt("check", *NO_LOCK)
        return "" if result.returncode == 0 else _words(result)

    def environment(self) -> dict[str, str]:
        """For every program here."""
        env = package_environment(self.root)
        if self.root != Path("/"):
            env["APT_CONFIG"] = str(self.work / "root.conf")
        return env

    def _look(self, *args: str, program: str = "apt-get") -> list[str]:
        """A command that changes nothing but the view."""
        self._configure()
        return [program, "-c", str(self.work / "apt.conf"), "-c", str(self.work / "look.conf"), *args]

    def _apt(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self._run(self._look(*args))

    def _query(self, fields: str) -> dict[str, list[str]]:
        """What dpkg has in these fields for each package."""
        # The \n is for dpkg-query to read, so that the command is one line of the log.
        form = rf"${{Package}} ${{Architecture}} {fields}\n"
        result = self._run(["dpkg-query", f"--admindir={self.root / 'var/lib/dpkg'}", "--show", f"--showformat={form}"])
        if result.returncode != 0:
            raise ViewError(without_credentials(result.stderr.strip()))
        found = {}
        for line in result.stdout.splitlines():
            name, architecture, values = [*line.split(" ", 2), "", ""][:3]
            other = architecture not in ("", "all", "amd64")
            found[f"{name}:{architecture}" if other else name] = values.split()
        return found

    def _run(self, command: list[str], folder: Path | None = None) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(command, env=self.environment(), stdin=subprocess.DEVNULL, capture_output=True,
                                encoding="utf-8", errors="replace", check=False, cwd=folder)
        _note(result)
        return result

    def _configure(self) -> None:
        """The folders of the view and its settings, also for a process that never called prepare(). apt's own user
        (_apt), which downloads, has to get into the first three; a source can hold a password."""
        for folder, mode in ((self.work, 0o755), (self.work / "lists", 0o755), (self.work / "archives", 0o755),
                             (self.sources, 0o700)):
            folder.mkdir(parents=True, exist_ok=True)
            folder.chmod(mode)
        (self.work / "apt.conf").write_text(CONFIG.format(work=self.work), encoding="utf-8")
        (self.work / "look.conf").write_text(LOOK, encoding="utf-8")
        self._pins()
        if self.root != Path("/"):
            # Read before everything else, so that apt looks for the settings of that computer and not for ours.
            (self.work / "root.conf").write_text(
                f'Dir "{self.root}/";\nDir::State::status "{self.root}/var/lib/dpkg/status";\n', encoding="utf-8")

    def _series(self) -> series.Series:
        return series.of(self.release or support.release(self.root)[0])

    def _pins(self) -> None:
        """The pins that apt needs with CaramOS's sources, beside those of the computer: the package that brings them comes too
        late for its own installation. Only where there are any. A file of the same name on this computer comes before ours."""
        share = self._series().share
        if share == SHARE:
            return
        folder = self.work / "preferences.d"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(mode=0o755)
        for place in (share, "etc/apt/preferences.d", EXTRA):
            for path in sorted((self.root / place).glob("*")):
                if place == EXTRA and not (path.suffix == ".pref" and _only_root_writes(path) and _only_root_writes(path.parent)):
                    continue
                if path.is_file() and (path.suffix == ".pref" or place != share):
                    shutil.copyfile(path, folder / path.name)
        with (self.work / "apt.conf").open("a", encoding="utf-8") as config:
            config.write(f'Dir::Etc::PreferencesParts "{folder}";\n')

    def _add(self, name: str, text: str) -> None:
        """A file of sources for the view, beside one of the same name."""
        path = self.sources / name
        while path.exists():
            path = path.with_name(f"x-{path.name}")
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
            file.write(text.encode("utf-8", "surrogateescape"))

    def _add_ours(self) -> None:
        share = self._series().share
        mark = self.root / EXTRA / TEST_OF_2
        test = share != SHARE and mark.exists() and _only_root_writes(mark) and _only_root_writes(mark.parent)
        for place in OUR_FILES:
            if place.suffix == ".gpg" or place.name == PPA_SOURCES and test:
                continue
            text = _read(self.root / share / place.name)
            for key in OUR_FILES:
                if key.suffix == ".gpg":
                    text = text.replace(str(key), str(self.root / SHARE / key.name))
            self._add(place.name, text)
        for path in _source_files(self.root / EXTRA):
            if path.suffix == ".sources" and _only_root_writes(path) and _only_root_writes(path.parent):
                self._add(path.name, _read(path))


def whose(uri: str) -> str | None:
    """CARAMOS for CaramOS's PPA, OWN for Lotus's repository, None for every other address."""
    host, _, path = CREDENTIALS.sub("", uri).partition("://")[2].rstrip("/").partition("/")
    host = host.lower().partition(":")[0]
    if host in PPA_HOSTS and f"/{path}".endswith(PPA_PATH):
        return CARAMOS
    return OWN if host == LOTUS_HOST and path.startswith("apt") else None


def package_environment(root: Path) -> dict[str, str]:
    """For apt, dpkg and what they start. LC_ALL: they speak English, whose words this package reads. LANG: that of the
    computer, as systemd or sudo gives it. No program looks at it for its own words then, but GRUB's scripts take the
    language of the boot menu from it, and the menu that an install writes is the one that stays."""
    env = {name: value for name, value in os.environ.items() if name not in ("LANG", "LANGUAGE") and not name.startswith("LC_")}
    lang = person.system_lang(root)
    return env | ({"LANG": lang} if lang else {}) | {"LC_ALL": "C.UTF-8"}


def without_credentials(text: str) -> str:
    """The text without the user name and the password of any address in it."""
    return CREDENTIALS.sub("", text)


def _is_met(there: list[str], relation: str | None, version: str | None) -> bool:
    """Whether one of the versions that are there is enough."""
    if not relation:
        return bool(there)
    return any(subprocess.run(["dpkg", "--compare-versions", one, relation, version], stdin=subprocess.DEVNULL,
                              capture_output=True, check=False).returncode == 0 for one in there)


def _changes(output: str) -> Simulation:
    """What the lines of `apt-get -s` say, without the sizes."""
    installs, upgrades, removals = [], [], []
    for line in output.splitlines():
        action, name, *rest = [*line.split(), "", ""][:3]
        if action == "Inst":
            (upgrades if rest[0].startswith("[") else installs).append(name)
        elif action in ("Remv", "Purg") and name not in removals:
            removals.append(name)
    return Simulation(tuple(installs), tuple(upgrades), tuple(removals))


def _note(result: subprocess.CompletedProcess[str]) -> None:
    """The command, how it ended and what went wrong, for the log."""
    errors = [line for line in (result.stdout + result.stderr).splitlines() if re.match(r"[EW]: |Err:|dpkg-query: ", line)]
    text = "\n  ".join([f"{shlex.join(map(str, result.args))}: {result.returncode}", *errors])
    log.info("%s", without_credentials(text))


def _words(result: subprocess.CompletedProcess[str]) -> str:
    """apt's own words about what went wrong."""
    text = result.stdout + result.stderr
    unmet = text.partition(UNMET)[2].partition("\nE: ")[0].splitlines()
    # The solver of apt 3 gives its reasons on the indented lines below its error.
    errors = re.findall(r"^E: .*(?:\n {3}.*)*", text, re.MULTILINE)
    said = [*(line for line in unmet if line.startswith(" ")), *errors] or [text.strip()]
    return without_credentials("\n".join(said)) or f"apt-get: {result.returncode}"


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8", "surrogateescape")


def _source_files(folder: Path) -> list[Path]:
    """The files of a sources.list.d that apt reads, in its order."""
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if SOURCE_NAME.fullmatch(path.name) and path.is_file())


def _only_root_writes(path: Path) -> bool:
    """Of a link too it is the link that counts, and to a link everybody can write."""
    state = path.lstat()
    return state.st_uid == 0 and not state.st_mode & 0o022


def _entries(text: str, modern: bool) -> list[Entry]:
    """The addresses that are switched on in a .list, or in a .sources (`modern`)."""
    if not modern:
        lines = enumerate(text.split("\n"), 1)
        return [Entry(number, match["uri"]) for number, line in lines if (match := ONE_LINE.match(line))]
    return [entry for stanza in _stanzas(text) if _switched_on(stanza) for entry in _uris(stanza)]


Stanza = dict[str, list[tuple[int, str]]]


def _stanzas(text: str) -> list[Stanza]:
    """The stanzas of a .sources: each field, in small letters, with its lines and their numbers."""
    stanzas: list[Stanza] = [{}]
    name = ""
    for number, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            stanzas.append({})
        elif line[0] in " \t":
            stanzas[-1].setdefault(name, []).append((number, line))
        elif line[0] != "#":
            name, _, value = line.partition(":")
            name = name.strip().lower()
            stanzas[-1][name] = [(number, value)]
    return stanzas


def _switched_on(stanza: Stanza) -> bool:
    return "".join(value for _, value in stanza.get("enabled", [])).strip().lower() not in OFF


def _uris(stanza: Stanza) -> list[Entry]:
    return [Entry(number, word) for number, value in stanza.get("uris", []) for word in value.split()]


def _without_ours(text: str, modern: bool, drop: Callable[[str], object] = whose) -> str:
    """The same sources without CaramOS's PPA and Lotus: apt refuses to read one repository twice with two keys. `drop`:
    caramos-upgrade leaves out more addresses."""
    lines = text.split("\n")
    if not modern:
        for entry in _entries(text, modern):
            if drop(entry.uri):
                lines[entry.line - 1] = ""
        return "\n".join(lines)
    for stanza in _stanzas(text):
        entries = _uris(stanza)
        kept = [entry.uri for entry in entries if not drop(entry.uri)]
        if len(kept) == len(entries):
            continue
        # A comment and not an empty line, which would end the stanza.
        for number, _ in stanza["uris"] if kept else [line for values in stanza.values() for line in values]:
            lines[number - 1] = "#"
        if kept:
            lines[stanza["uris"][0][0] - 1] = f"URIs: {' '.join(kept)}"
    return "\n".join(lines)


def _md5(path: Path) -> str:
    """As dpkg notes it for a configuration file. Empty without a file that can be read."""
    try:
        with open(path, "rb") as file:
            return _digest(file)
    except OSError:
        return ""


def _digest(file: IO[bytes]) -> str:
    return hashlib.file_digest(file, lambda: hashlib.md5(usedforsecurity=False)).hexdigest()
