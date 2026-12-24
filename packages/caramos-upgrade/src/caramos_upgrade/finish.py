"""Whether a computer is CaramOS 2 after the upgrade, and whole. The rehearsal asks it of the copy, from inside, and later
the real upgrade asks it at the first start.

What is wrong is one line each. The first word says what it is about, the rest is a name or a program's own words
(texts.py has the sentences):

    package NAME       it did not come through its installation
    dpkg WORDS         dpkg finds something wrong that was not wrong before
    depends WORDS      apt misses something that a package depends on
    removed NAME       it is gone, and the look did not say so
    missing NAME       a part of the desktop, or of what Mint wants on every computer, is not there
    unwanted NAME      Mint's upgrade takes it away, and it is still there
    caramos WORDS      the packages of CaramOS 2 are not there
    typing WORDS       the Vietnamese input method is not the one that was made for the new release
    login WORDS        nobody could log in
    identity FILE      it still has the name of the old release
    source ADDRESS     a source is still for the old release, one of ours is not there, or one is there twice in two forms
    source WORDS       the computer's own apt cannot read its sources (its words begin with E:)
    initrd WORDS       the new kernel has nothing to start with
    module NAME        a kernel module of this computer was not built for the new kernel
"""

from __future__ import annotations

import dataclasses
import logging
import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from caramos_convert import install
from caramos_convert import finish as convert_finish
from caramos_convert import rehearse as convert_rehearse
from caramos_convert import view as convert_view
from caramos_convert.view import Simulation, ViewError

from . import dkms, mint, sources, steps, support
from .finding import Finding
from .view import OUR_FILES, SHARE, UpgradeView

log = logging.getLogger("caramos_upgrade")

CODES = ("package", "dpkg", "depends", "removed", "missing", "unwanted", "caramos", "typing", "login", "identity", "source",
         "initrd", "module")
LOTUS = "fcitx5-lotus"
# The file, and the word before the codename in it.
IDENTITY = (("etc/os-release", "VERSION_CODENAME", "mint"), ("etc/os-release", "UBUNTU_CODENAME", "ubuntu"),
            ("etc/lsb-release", "DISTRIB_CODENAME", "mint"), ("etc/linuxmint/info", "CODENAME", "mint"))
SESSIONS = {"cinnamon": "cinnamon.desktop", "xfce": "xfce.desktop"}
# More lines of one kind help nobody.
LINES = 20


@dataclass
class Before:
    """What has to be known from before the upgrade. It goes through JSON."""

    edition: str = ""
    packages: list[str] = field(default_factory=list)
    # What the look said would go.
    removals: list[str] = field(default_factory=list)
    # A kernel module -> the names of its files.
    modules: dict[str, list[str]] = field(default_factory=dict)
    # What dpkg had to say already.
    audit: list[str] = field(default_factory=list)
    # Version and Depends of the input method that the new release has for this computer.
    typing: list[str] = field(default_factory=list)

    @classmethod
    def of(cls, view: UpgradeView, edition: str, simulation: Simulation) -> Before:
        lotus = view.candidates([LOTUS]).get(LOTUS, {})
        return cls(edition=edition, packages=sorted(name for name, (_, state) in view.states().items() if state == "installed"),
                   removals=sorted(simulation.removals),
                   modules={module.name: sorted(module.files) for module in [*dkms.modules(view.root), *dkms.by_hand(view.root)]},
                   audit=convert_rehearse._audit(view.root), typing=[lotus.get("Version", ""), lotus.get("Depends", "")])

    def words(self) -> dict:
        return dataclasses.asdict(self)


def look(view: UpgradeView, before: Before) -> list[str]:
    root = view.root
    try:
        states = view.states()
    except ViewError as error:
        return [str(Finding("dpkg", _last(str(error))))]
    here = {name for name, (_, state) in states.items() if state == "installed"}
    broken = sorted(install.unclean(states))
    # The others only wait for the one whose script has failed.
    broken = [name for name in broken if states[name][1].startswith("half-")] or broken
    found = [Finding("package", name) for name in broken]
    found += [Finding("dpkg", line) for line in convert_rehearse._audit(root) if line not in before.audit]
    if words := view.check():
        found.append(Finding("depends", _last(words)))
    # Of a library for another architecture, or one that changed its name, nobody has said that it stays.
    gone = set(before.packages) - here - set(before.removals) - set(broken)
    found += _some("removed", gone)
    needed = {part for name in (f"caramos-desktop-{before.edition}", f"mint-meta-{before.edition}")
              for part in convert_finish._not_installed(root, name)}
    found += _some("missing", needed | set(mint.table()["must_be_present"]) - here)
    found += _some("unwanted", set(mint.table()["must_be_absent"]) & here)
    answer = support.ask(view, "amd64")
    if answer.code != "done":
        found.append(Finding("caramos", answer.code or "it is still the release from before"))
    found += _typing(root, before)
    found += _login(root, before.edition)
    found += identity(root)
    found += _sources(root)
    # The program's view has sources of its own. With packages that miss something apt would speak of those.
    if not words:
        found += _some("source", view.own_faults())
    kernel = steps.new_kernel(root)
    found += _initrd(root, kernel)
    found += _some("module", dkms.without_build(root, before.modules, kernel))
    lines = [str(one) for one in found]
    for line in lines:
        log.error("after the upgrade: %s", line)
    return lines


def _some(code: str, names: Sequence[str] | set[str]) -> list[Finding]:
    return [Finding(code, name) for name in sorted(names)[:LINES]]


def _typing(root: Path, before: Before) -> list[Finding]:
    """Lotus has the same number for both releases (decision D10), and the one of the old release does not work with the
    fcitx5 of the new one. What it depends on tells them apart."""
    if LOTUS not in before.packages:
        return []
    shown = subprocess.run(["dpkg-query", f"--admindir={root / 'var/lib/dpkg'}", "--show", r"--showformat=${Version}\n${Depends}",
                            LOTUS], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    there = [part.strip() for part in [*shown.stdout.split("\n", 1), ""][:2]]
    return [] if there == before.typing else [Finding("typing", f"{there[0] or 'none'} instead of {before.typing[0] or 'none'}")]


def _login(root: Path, edition: str) -> list[Finding]:
    """The program with the login window, and the session of the desktop with its program."""
    found = []
    try:
        manager = (root / "etc/X11/default-display-manager").read_text(encoding="utf-8").strip()
    except OSError:
        manager = ""
    if not manager or not _is_there(root, manager):
        found.append(Finding("login", manager or "no display manager"))
    session = root / "usr/share/xsessions" / SESSIONS[edition]
    try:
        command = re.search(r"^Exec=(.+)$", session.read_text(encoding="utf-8", errors="replace"), re.MULTILINE)
    except OSError:
        command = None
    if command is None or not _is_there(root, shlex.split(command[1])[0]):
        found.append(Finding("login", SESSIONS[edition]))
    return found


def _is_there(root: Path, program: str) -> bool:
    if root == Path("/"):
        return shutil.which(program) is not None
    places = [program] if program.startswith("/") else [f"/usr/bin/{program}", f"/usr/local/bin/{program}"]
    return any((root / place.lstrip("/")).is_file() for place in places)


def identity(root: Path) -> list[Finding]:
    """The files by which programs know the release. They have to say CaramOS, on the new Mint and the new Ubuntu."""
    found = []
    for name, key, system in IDENTITY:
        values = _values(root / name)
        if values.get(key) != mint.table()["to"][system]:
            found.append(name)
    if "CaramOS" not in _values(root / "etc/os-release").get("NAME", ""):
        found.append("etc/os-release")
    return [Finding("identity", f"/{name}") for name in dict.fromkeys(found)]


def _values(path: Path) -> dict[str, str]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    return {key.strip(): value.strip().strip("\"'") for key, _, value in (line.partition("=") for line in lines)}


def _sources(root: Path) -> list[Finding]:
    old: list[str] = []
    here: set[str] = set()
    for path in (root / "etc/apt/sources.list", *convert_view._source_files(root / "etc/apt/sources.list.d")):
        if path.is_file():
            text, modern = convert_view._read(path), path.suffix == ".sources"
            old += sources.of_the_old_release(text, modern)
            here |= {convert_view.without_credentials(entry.uri).rstrip("/") for entry in convert_view._entries(text, modern)}
    ours = {convert_view.without_credentials(entry.uri).rstrip("/") for name in OUR_FILES
            for entry in convert_view._entries(convert_view._read(root / SHARE / name), name.endswith(".sources"))}
    # The address of the old release with the suite of the new one: `apt update` would fail for ever.
    other = {address for address in here - ours if convert_view.whose(address)}
    return _some("source", {*old, *(ours - here), *other})


def _initrd(root: Path, kernel: str) -> list[Finding]:
    """The kernel is there with its modules, and its initrd is whole and has some of them in it."""
    if not kernel:
        return [Finding("initrd", "there is no new kernel")]
    initrd = root / f"boot/initrd.img-{kernel}"
    for path in (root / f"boot/vmlinuz-{kernel}", initrd, root / f"usr/lib/modules/{kernel}/modules.dep"):
        if not path.is_file() or not path.stat().st_size:
            return [Finding("initrd", f"/{path.relative_to(root)} is not there")]
    done = subprocess.run(["lsinitramfs", str(initrd)], env=os.environ | {"LC_ALL": "C.UTF-8"}, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, errors="replace", check=False)
    if done.returncode or f"lib/modules/{kernel}/" not in done.stdout:
        return [Finding("initrd", f"/{initrd.relative_to(root)}: {_last(done.stderr) or 'it has no modules of its kernel'}")]
    return []


def _last(text: str) -> str:
    return convert_rehearse._last_line(text)
