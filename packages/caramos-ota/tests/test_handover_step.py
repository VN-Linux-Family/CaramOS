"""The step that hands a CaramOS 1.x computer over to the packages (caramos_ota_update/handover_step.py, plan 4b
Task 11, design 4.5).

Everything of caramos-ota is real here: the runner and its CLI, the migration that carries the step, check(),
prepare() and ready_files(), the repair, the removal of the old files, accounts.json and the marker. Faked is what the
computer answers: apt, dpkg, logind, the rollout row and the PPA (a folder of real .deb files). Computer keeps dpkg's
states and the files that the packages' own scripts change, each computer under a root of its own. The real apt and
dpkg are packages/caramos-desktop/tests/test_handover_apt.py (Task 13).

A power cut is a PowerCut at one of Computer.points: before and after every command and every write that changes
something, and inside dpkg between the states of each package. Nothing runs after it, no `finally` either.
"""

from __future__ import annotations

import contextlib
import errno
import functools
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from collections.abc import Iterable
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import caramos_ota
from caramos_ota import (apt, auto_update, diskspace, handover, handover_download, logging_utils, own_apps,
                         release_packages, rollout, unfinished)
from caramos_ota import state as ota_state
from caramos_ota.constants import EXIT_ERROR, EXIT_OK, EXIT_PENDING
from caramos_ota.rollout import Decision
from caramos_ota_notifier import ui
from caramos_ota_notifier.constants import PENDING
from caramos_ota_update import cli as update_cli
from caramos_ota_update import accounts_file, deferred, handover_step, leftovers, ledger, registry, runner
from caramos_ota_update.context import MigrationContext
from caramos_ota_update.pending import MigrationPending, MigrationRefused
from computer_1x import on_noble as setUpModule  # noqa: F401
from test_handover_download import make_deb, manifest, table
from test_unfinished import ADOPT, TYPING, login_finds

INSTALLED, TARGET = "1.6.0", "1.7.0.3"
RELEASE = "1.7.0.2"
VERSION = "1.7.0.2-0caramos1"
ENGINE = "1.7.0.3-0caramos1"
BEFORE = "20270101100000_before"
STEP = "20270105100000_hand_over_to_packages"
HOTFIX = "20270106100000_hotfix"

ARTWORK, COMMON, BRANDING = "caramos-artwork", "caramos-settings-common", "caramos-branding"
SETTINGS, META = "caramos-settings-cinnamon", "caramos-desktop-cinnamon"
# In the order in which dpkg unpacks and configures them.
DEPENDS = {ARTWORK: (), COMMON: (ARTWORK,), BRANDING: (COMMON,), SETTINGS: (COMMON, BRANDING),
           META: (COMMON, BRANDING, SETTINGS)}
# Vietnamese typing, which on some computers came in as a package that another one needs.
LOTUS = "fcitx5-lotus"
META_DEPENDS = f"mint-meta-cinnamon, {COMMON} (= {VERSION}), {SETTINGS} (= {VERSION}), {BRANDING} (= {VERSION}), " \
    f"caramos-ota (>= {VERSION}~), {LOTUS}, not-there | {LOTUS} (>= 1)"
OFFERED = {ARTWORK: "0.1", COMMON: VERSION, BRANDING: VERSION, SETTINGS: VERSION, META: VERSION}
# A package of Mint with a file that CaramOS patches.
CINNAMON, CINNAMON_VERSION, CINNAMON_NEXT = "cinnamon-common", "6.6.4+zena", "6.6.5+zena"
PLUGIN = "xfce4-caramos-plugin"
# A package of a source that somebody added.
OLD_SOURCE = "from-an-old-source"
MARKED = {COMMON, SETTINGS, BRANDING, "caramos-ota", META, LOTUS}
# What apt is asked for: every package by name, in this order (handover.set_names).
ASKED = [f"{META}={VERSION}", f"{COMMON}={VERSION}", f"{SETTINGS}={VERSION}", f"{BRANDING}={VERSION}", f"{ARTWORK}=0.1"]

APPLET = "usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js"
CLEAN, EDITED = b"// Mint's calendar\n", b"// a calendar that somebody edited\n"
# What CaramOS 1.x wrote and no package takes over: one entry of a login, one picture of the boot screen.
# And one default of its panel, which would beat that of caramos-settings-cinnamon: it goes when that package is there.
OLD_ENTRY, OLD_PICTURE = "etc/xdg/autostart/caramos-old.desktop", "usr/share/plymouth/themes/caramos/old.png"
OLD_PANEL = "etc/dconf/db/local.d/01-caramos-old-panel"
OLD = {OLD_ENTRY: b"[Desktop Entry]\nExec=old\n", OLD_PICTURE: b"picture\n",
       OLD_PANEL: b"[org/cinnamon]\nenabled-applets=['old']\n"}
LEFTOVERS = f"""# list: 10-login
# when: always
/{OLD_ENTRY}  # the login entry of CaramOS 1.x
# list: 20-boot
# when: always
/{OLD_PICTURE}  # the picture of CaramOS 1.x
# list: 30-panel
# when: cinnamon
/{OLD_PANEL}  # the file would beat the package's
"""
TABLE = "".join(f"/{path}\t{hashlib.sha256(data).hexdigest()}\tiso:1.5.4-cinnamon\n" for path, data in OLD.items())
PASSWD = "root:x:0:0:root:/root:/bin/bash\nlan:x:1000:1000:Lan,,,:/home/lan:/bin/bash\n"
OS_RELEASE = "ID=linuxmint\nUBUNTU_CODENAME=noble\n"
MINT_INFO = 'RELEASE=22.3\nEDITION="{edition}"\n'
PPA_LINE = "deb https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu noble main\n"
HELD_BROKEN = "E: Unable to correct problems, you have held broken packages.\n"
HELD_CHANGED = "E: Held packages were changed and -y was used without --allow-change-held-packages.\n"
NO_SPACE = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

LIST = release_packages.ReleasePackages(
    frozenset({COMMON, BRANDING, SETTINGS, META, "caramos-settings-xfce", "caramos-desktop-xfce"}),
    {ARTWORK: "0.1"}, {}, TARGET)
STATUS = {"i": "installed", "U": "unpacked", "H": "half-installed", "F": "half-configured", "t": "triggers-pending"}
REAL_RUN = subprocess.run
# Of a refusal. Not "nothing was changed": the preparation may have deleted apt's files and old kernels for room.
UNTOUCHED = "no CaramOS package was changed"
# CaramOS runs in Vietnamese (/etc/default/locale). LC_ALL is set to nothing, for a test run in another language.
LANGUAGE = {"LANG": "vi_VN.UTF-8", "LC_ALL": "", "LANGUAGE": "vi_VN:vi"}
# What the commands say then (dpkg.mo, apt.mo and libc.mo of Ubuntu 24.04).
VIETNAMESE = ((r"local diversion of (\S+) to (\S+)", r"\1 bị làm trệch nội bộ tới \2"),
              (r"diversion of (\S+) to (\S+) by (\S+)", r"\1 bị làm trệch tới \2 bởi \3"),
              (r"  Installed: ", "  Đã cài đặt: "), (r"  Candidate: ", "  Ứng cử: "),
              (r"No space left on device", "Không có đủ chỗ trống trên thiết bị"),
              (r"Disk quota exceeded", "Vượt quá hạn ngạch đĩa"))


def in_english(environment: dict[str, str] | None) -> bool:
    """gettext reads LANGUAGE under every locale but "C"; C.UTF-8 is not "C"."""

    environment = os.environ if environment is None else environment
    locale = next((environment[name] for name in ("LC_ALL", "LC_MESSAGES", "LANG") if environment.get(name)), "C")
    return locale == "C" or (locale == "C.UTF-8" and not environment.get("LANGUAGE"))


@functools.lru_cache(maxsize=None)
def compared(*versions: str) -> int:
    return REAL_RUN(["dpkg", "--compare-versions", *versions], check=False).returncode


class PowerCut(BaseException):
    """The power is gone."""


class NotAllowed(BaseException):
    """A command that the step must never give; no `except Exception` on the way hides it."""


class DpkgFailed(Exception):
    """A script of a package ended with an error."""


class Computer:
    """An installed CaramOS 1.5.4 Cinnamon computer that updates itself to TARGET, whose plan has the step."""

    def __init__(self, folder: Path, ppa: Path) -> None:
        self.folder, self.ppa = folder, ppa
        self.root = folder / "root"
        self.state = self.root / "var/lib/caramos-ota"
        self.archives = self.root / "var/cache/apt/archives"
        self.run_folder = self.root / "run"
        self.migrations = folder / "migrations"
        self.ran_file = folder / "ran"
        self.version = INSTALLED
        # name -> (${db:Status-Abbrev}, ${Version})
        self.dpkg = {"caramos-ota": ("ii ", ENGINE), "mint-info-cinnamon": ("ii ", "2025.12.15"),
                     "cinnamon": ("ii ", CINNAMON_VERSION), CINNAMON: ("ii ", CINNAMON_VERSION),
                     "mint-meta-cinnamon": ("ii ", "2025.11.17"), LOTUS: ("ii ", "3.1.0")}
        self.offered = {**OFFERED, CINNAMON: CINNAMON_VERSION}
        self.manual: set[str] = set()       # what `apt-mark manual` marked
        self.auto: set[str] = {LOTUS}       # what has apt's mark of an automatic install
        self.unmerged: set[str] = set()     # changed by a dpkg that has not ended: apt does not see these changes
        self.held: set[str] = set()
        # A package that is not CaramOS's stands half installed (a power cut in the middle of the system's update).
        self.foreign_broken = False
        self.foreign_states = {"accountsservice": "iH ", "libaccountsservice0:amd64": "iU ",
                               "libaccountsservice0:i386": "iU ", "wps-office": "ii "}
        # wps-office is whole and came without checksums: dpkg --audit names it all the same.
        self.audit = "The following packages are only half installed, due to problems during\nthe installation.\n" \
                     " accountsservice      query and manipulate user account information\n" \
                     " libaccountsservice0:amd64 query and manipulate user account information\n\n" \
                     "The following packages are missing the md5sums control file in the\ndatabase.\n" \
                     " wps-office           an office suite\n"
        self.sessions: list[str] | None = []
        self.busy = lambda: False
        self.online = True
        self.ppa_answers = True
        self.shortages: list[diskspace.Shortage] = []
        self.full = ""                                 # what handover.nearly_full() says; apt answers nothing then
        self.boot_read_only = False
        self.boot_without_links = False
        self.dpkg_cannot_tell = False
        self.decision = Decision(True, why="its turn has come")
        self.diversions = ""
        self.breaks: list[str] = []         # points at which dpkg fails, each once
        self.fails: dict[str, tuple[int, str]] = {}    # the first word of a command -> its exit code and stderr
        self.configured = ""    # apt.CONFIGURED_ENV: "1" when `dpkg --configure -a` has run in this check already
        self.at_start = False
        self.runs = 0           # of the runner, from automatic()
        self.dead = False
        self.cut: int | None = None
        self.points: list[str] = []
        self.commands: list[list[str]] = []
        self.environments: list[dict[str, str] | None] = []     # of each command
        self.calls: list[str] = []
        self.logged: list[str] = []
        self.output = ""

    def first_day(self) -> "Computer":
        """The files of the computer as CaramOS 1.x left it."""

        for path, data in {APPLET: EDITED, "etc/passwd": PASSWD.encode(),
                           "etc/caramos-release": f'NAME="CaramOS"\nVERSION="{INSTALLED}"\n'.encode(), "etc/os-release": OS_RELEASE.encode(),
                           "etc/linuxmint/info": MINT_INFO.format(edition="Cinnamon").encode(),
                           "etc/apt/sources.list.d/caramos.list": PPA_LINE.encode(),
                           "proc/cmdline": b"BOOT_IMAGE=/boot/vmlinuz quiet splash\n",
                           "proc/mounts": b"/dev/sda2 / ext4 rw 0 0\n", "home/lan/.config/dconf/user": b"lan's\n",
                           **OLD}.items():
            self.write(path, data)
        for path, (content, mode) in TYPING.items():
            self.write(path, content.encode()).chmod(mode)
        for folder in (self.state, self.archives, self.run_folder, self.root / "var/lib/dpkg/updates"):
            folder.mkdir(parents=True, exist_ok=True)
        self.migration(STEP, "handover_step.run(context, HANDOVER_RELEASE)")
        return self

    def copy(self, folder: Path) -> "Computer":
        """Another computer in the same state."""

        shutil.copytree(self.folder, folder, symlinks=True)
        other = Computer(folder, self.ppa)
        for name in ("version", "dpkg", "offered", "manual", "auto", "unmerged", "held", "sessions", "online",
                     "decision"):
            value = getattr(self, name)
            setattr(other, name, value.copy() if isinstance(value, (dict, set, list)) else value)
        for path in other.migrations.glob("*/migration.py"):
            path.write_text(path.read_text(encoding="utf-8").replace(str(self.folder), str(folder)),
                            encoding="utf-8")
        return other

    def write(self, path: str, data: bytes) -> Path:
        target = self.root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def migration(self, migration_id: str, body: str = "pass") -> None:
        folder = self.migrations / migration_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "manifest.json").write_text(json.dumps(
            {"schema": 2, "codename": "noble", "unattended": "nobody-logged-in"}), encoding="utf-8")
        (folder / "migration.py").write_text(
            "from caramos_ota_update import handover_step\n\n"
            f'DESCRIPTION = "{migration_id}"\nHANDOVER_RELEASE = "{RELEASE}"\n\n\n'
            "def run(context):\n"
            f"    with open({str(self.ran_file)!r}, 'a', encoding='utf-8') as ran:\n"
            f"        ran.write('{migration_id}\\n')\n"
            f"    {body}\n", encoding="utf-8")

    # Power ----------------------------------------------------------------------------------------------------------

    def point(self, name: str) -> None:
        if self.dead:
            raise PowerCut
        self.points.append(name)
        if self.cut == len(self.points):
            self.dead = True
            raise PowerCut(name)

    def watched(self, module: object, name: str, label: str = "") -> object:
        """A patch of a function that changes something: a point before it and one after it."""

        real = getattr(module, name)

        def function(*args: object, **kwargs: object) -> object:
            shown = label or f"{name} {Path(args[0]).name}"
            self.point(f"before {shown}")
            result = real(*args, **kwargs)
            if label:
                self.calls.append(label)
            self.point(f"after {shown}")
            return result

        return mock.patch.object(module, name, function)

    # apt and dpkg ---------------------------------------------------------------------------------------------------

    def run(self, args: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        """subprocess.run of everything that caramos-ota starts."""

        args = [str(arg) for arg in args]
        if args[:2] == ["dpkg", "--compare-versions"]:
            return subprocess.CompletedProcess(args, compared(*args[2:]), "", "")
        if self.dead:
            raise PowerCut
        self.commands.append(args)
        self.environments.append(options.get("env"))
        changes = self.change(args)
        if changes:
            self.calls.append(changes)
            self.point(f"before {changes}")
        try:
            code, out, err = self.answer(args)
        except Exception as error:      # a fault of this fake, which the repair would take for one of dpkg
            raise NotAllowed(f"{args}: {error!r}") from error
        if not in_english(options.get("env")):
            for words, meaning in VIETNAMESE:
                out, err = re.sub(words, meaning, out), re.sub(words, meaning, err)
        if changes:
            self.point(f"after {changes}")
        if code and options.get("check"):
            raise subprocess.CalledProcessError(code, args, out, err)
        return subprocess.CompletedProcess(args, code, out, err)

    @staticmethod
    def change(args: list[str]) -> str:
        """The name of a command that changes something, "" for one that only asks."""

        if args[0] == "apt-get":
            if {"-s", "--print-uris", "check"} & set(args):
                return ""
            words = [word for word in ("clean", "update", "install") if word in args]
            words += [word for word in ("--download-only", "--reinstall", "--fix-broken") if word in args]
            return " ".join(["apt-get", *words])
        if args[:2] in (["apt-mark", "manual"], ["apt-mark", "auto"], ["dpkg", "--configure"], ["dconf", "update"]) \
                or args[0] in ("glib-compile-schemas", "systemctl", "update-initramfs"):
            return " ".join(args[:2])
        return ""

    def answer(self, args: list[str]) -> tuple[int, str, str]:
        named = args[args.index("--") + 1:] if "--" in args else []
        if args[0] in self.fails and self.change(args):
            code, words = self.fails[args[0]]
            return code, "", words
        if args[0] == "dpkg-query":
            if self.dpkg_cannot_tell:
                return 2, "", "dpkg-query: error: parsing file '/var/lib/dpkg/status'\n"
            return self.owners(named) if args[1] == "-S" else self.states(args)
        if args == ["dpkg", "--audit"]:
            return 0, self.audit if self.foreign_broken else "", ""
        if args[:2] == ["dpkg", "--verify"]:
            changed = CINNAMON in args and (self.root / APPLET).read_bytes() != CLEAN
            return 0, f"??5?????? . /{APPLET}\n" if changed else "", ""
        if args[:2] == ["dpkg", "--configure"]:
            def configure() -> None:
                failed = []
                for name in (*DEPENDS, CINNAMON):
                    if name in self.dpkg and self.dpkg[name][0][1:] in ("U ", "F "):
                        try:
                            self.configure(name)
                        except DpkgFailed as error:     # dpkg goes on with the others
                            failed.append(str(error))
                self.run_triggers()
                if failed:
                    raise DpkgFailed("; ".join(failed))

            return self.finish(configure)
        if args[:2] == ["dpkg-divert", "--list"]:
            return 0, self.diversions, ""
        if self.full and args[0] == "apt-cache":
            return 100, "", "E: Write error - write (28: No space left on device)\n"
        if args[:2] == ["apt-cache", "policy"]:
            # What no source offers any more has its own installed version as the candidate.
            known = {**{name: version for name, (_status, version) in self.dpkg.items()}, **self.offered}
            return 0, "".join(f"{name}:\n  Installed: (none)\n  Candidate: {known[name]}\n"
                              for name in args[2:] if name in known), ""
        if args[:2] == ["apt-cache", "show"]:
            return 0, "\n".join(self.record(spec) for spec in args[2:]), ""
        if args[0] == "apt-mark":
            return self.mark(args[1], args[2:])
        if args == ["dconf", "update"]:
            self.write("etc/dconf/db/local", b"GVariant")
            return 0, "", ""
        if args[0] in ("glib-compile-schemas", "systemctl", "update-initramfs"):
            return 0, "", ""
        if args[0] == "apt-get":
            if self.full:
                return 100, "", "E: Write error - write (28: No space left on device)\n"
            return self.apt_get(args, named)
        raise NotAllowed(f"unexpected command {args}")

    def mark(self, action: str, names: list[str]) -> tuple[int, str, str]:
        """apt-mark 2.8.3. It does not see what is in dpkg's journal only, marks nothing then, and ends with 0;
        showauto and showmanual say nothing of such a package."""

        if action == "showhold":
            return 0, "".join(f"{name}\n" for name in sorted(self.held)), ""
        seen = [name for name in names if name in self.dpkg and self.dpkg[name][0][2:] != "R"
                and name not in self.unmerged]
        if action in ("showauto", "showmanual"):
            return 0, "".join(f"{name}\n" for name in seen if (name in self.auto) == (action == "showauto")), ""
        if action == "manual":
            self.manual.update(seen)
            self.auto.difference_update(seen)
        elif action == "auto":
            self.auto.update(seen)
        else:
            raise NotAllowed(f"apt-mark {action}")
        return 0, "".join(f"{name} can not be marked as it is not installed.\n" for name in names
                          if name not in seen), ""

    def unneeded(self) -> set[str]:
        """The packages of CaramOS that `apt autoremove` takes away once dpkg has finished: automatic, and no other
        package that is there and that somebody asked for needs them."""

        there = {name for name in DEPENDS if name in self.dpkg}
        return (there & self.auto) - set(self.with_depends(sorted(there - self.auto)))

    def record(self, spec: str) -> str:
        """apt-cache show of name=version: nothing for a version that no source offers. The pictures are in two sources
        at the same version, packed at two times. An old source names no SHA-256."""

        name, _, version = spec.partition("=")
        if self.offered.get(name) != version:
            return ""
        if name == OLD_SOURCE:
            return f"Package: {name}\nVersion: {version}\nArchitecture: all\nMD5sum: {'0' * 32}\n"
        text = f"Package: {name}\nVersion: {version}\nArchitecture: all\nSHA256: %s\nDescription: x\n more\n"
        right = hashlib.sha256((self.ppa / apt.deb_file_name(name, version)).read_bytes()).hexdigest()
        return "\n".join(text % checksum for checksum in ([right, "0" * 64] if name == ARTWORK else [right]))

    def states(self, args: list[str]) -> tuple[int, str, str]:
        form = next(arg for arg in args if arg.startswith("-f="))[3:]
        names = [arg for arg in args[1:] if not arg.startswith("-")]
        out, missing = "", ""
        if self.foreign_broken and form == "${binary:Package} ${db:Status-Abbrev}\n":
            out = "".join(f"{name} {status}\n" for name, status in self.foreign_states.items())
        for name in names or sorted(self.dpkg):
            if name not in self.dpkg:
                missing += f"dpkg-query: no packages found matching {name}\n"
                continue
            status, version = self.dpkg[name]
            for field, value in (("${binary:Package}", name), ("${Package}", name), ("${db:Status-Abbrev}", status),
                                 ("${db:Status-Status}", STATUS[status[1]]), ("${Version}", version),
                                 ("${Depends}", META_DEPENDS if name == META else ""), ("\\t", "\t"),
                                 ("\\n", "\n")):
                form_of_this = form if field == "${binary:Package}" else form_of_this
                form_of_this = form_of_this.replace(field, value)
            out += form_of_this
        return (1 if missing else 0), out, missing

    def owners(self, paths: list[str]) -> tuple[int, str, str]:
        out = "".join(f"{line}\n" for line in self.owned() if line.partition(": ")[2] in paths)
        missing = "".join(f"dpkg-query: no path found matching pattern {path}\n" for path in paths
                          if f": {path}\n" not in out)
        return (1 if missing else 0), out, missing

    def owned(self) -> list[str]:
        """dpkg-query -S of the files of self.diversions (`local diversion of <from> to <to>`)."""

        found = []
        for line in self.diversions.splitlines():
            origin, _, target = line.partition("diversion of ")[2].partition(" to ")
            found += [f"local diversion from: {origin}", f"local diversion to: {target}"]
        return found

    def whole(self, name: str) -> bool:
        """Installed as offered; the pictures at any version, the others need no newer one."""

        status, version = self.dpkg.get(name, ("", ""))
        return status == "ii " and (version == self.offered[name] or name == ARTWORK)

    def with_depends(self, names: list[str]) -> list[str]:
        """The names and all that they need, in dpkg's order."""

        found: set[str] = set()
        todo = [name for name in names if name in DEPENDS]
        while todo:
            name = todo.pop()
            found.add(name)
            todo += DEPENDS[name]
        return [name for name in DEPENDS if name in found]

    def broken(self, after: list[str] | tuple[str, ...] = ()) -> list[str]:
        """What apt-get check complains about; after: once these are installed."""

        there = {name for name, (status, _version) in self.dpkg.items() if status[1] in "iUFt" and status[2] != "R"}
        there.update(after)
        return [name for name in DEPENDS if name in self.dpkg
                and (name not in there or not set(DEPENDS[name]) <= there)]

    def apt_get(self, args: list[str], named: list[str]) -> tuple[int, str, str]:
        if self.dpkg[CINNAMON][0] == "iHR" and CINNAMON not in self.offered and "clean" not in args:
            return 100, "", f"E: The package {CINNAMON} needs to be reinstalled, but I can't find an archive for it.\n"
        if self.foreign_broken and "clean" not in args:
            return 100, "", " accountsservice : Depends: libaccountsservice0 (= 23.13.9-2ubuntu6.1)\n" \
                            "E: Unmet dependencies. Try 'apt --fix-broken install' with no packages\n"
        if "check" in args:
            broken = self.broken()
            return (100 if broken else 0), "".join(f" {name} : Depends: something\n" for name in broken), ""
        if "clean" in args:
            for deb in self.archives.glob("*.deb"):
                deb.unlink()
            return 0, "", ""
        if "autoremove" in args:
            return 0, "", ""
        simulated, download = "-s" in args, "--download-only" in args
        if self.at_start and not simulated and "--no-download" not in args:
            raise NotAllowed(f"a start downloads: {args}")
        if not simulated and self.busy():
            return 100, "", "E: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 7603 (aptk)\n"
        specs = dict(spec.split("=", 1) for spec in named)
        if any(version not in (self.offered.get(name), self.dpkg.get(name, ("", ""))[1])
               for name, version in specs.items()):
            return 100, "", "E: Version was not found\n"
        if self.held - set(specs):
            return 100, "", HELD_BROKEN
        if "--allow-change-held-packages" not in args and any(
                self.dpkg.get(name, ("", ""))[1] != specs[name] for name in self.held):
            return 100, "", HELD_CHANGED
        if "--reinstall" in args:
            wanted = list(specs)
        else:
            # What dpkg left half-installed goes in with everything that apt does.
            half = [name for name in DEPENDS if self.dpkg.get(name, "ii ")[0][2:] == "R"]
            # What waits for its trigger ("it") is installed for apt: it has nothing to do there.
            # One that is unpacked at this version does not bring what it lacks: only --fix-broken does.
            asked = [name for name in specs if self.dpkg.get(name, "ii ")[0][1:2] != "U"]
            wanted = [name for name in self.with_depends(self.broken() if "--fix-broken" in args else [*asked, *half])
                      if not self.whole(name) and self.dpkg.get(name) != ("it ", self.offered[name])
                      or name in specs and specs[name] != self.dpkg.get(name, ("", ""))[1]]
            if self.broken(after=wanted):
                return 100, "", "E: Unmet dependencies. Try 'apt --fix-broken install'\n"
        debs = {name: apt.deb_file_name(name, self.offered[name]) for name in wanted}
        if "--no-download" in args and not all((self.archives / deb).exists() for deb in debs.values()):
            return 100, "", ("E: Unable to fetch some archives, maybe run apt-get update or try with --fix-missing?\n")
        if simulated:
            return 0, "".join(f"Inst {name} ({self.offered[name]} CaramOS [all])\n" for name in wanted), ""
        if "--print-uris" in args:
            shown = Path(next(arg for arg in args if arg.startswith("Dir::Cache::archives=")).partition("=")[2])
            if list(shown.iterdir()) or "Acquire::ForceHash=SHA256" not in args:
                raise NotAllowed(f"apt does not name every file with its checksum: {args}")
            return 0, "".join(
                f"'https://ppa.example/{deb}' {deb} {(self.ppa / deb).stat().st_size} "
                f"SHA256:{hashlib.sha256((self.ppa / deb).read_bytes()).hexdigest()}\n" for deb in debs.values()), ""
        for deb in debs.values():
            if not (self.archives / deb).exists():
                if "--no-download" in args or not (self.online and self.ppa_answers):
                    return 100, "", f"E: Failed to fetch {deb}\n"
                self.point(f"downloads {deb}")
                shutil.copyfile(self.ppa / deb, self.archives / deb)
        if download:
            return 0, "", ""
        if not {"--no-remove", "--yes"} <= set(args):
            raise NotAllowed(f"apt may remove something, or asks: {args}")

        # Before dpkg starts: what somebody names is no automatic package, what comes along with it is one.
        self.auto.difference_update(specs)
        self.auto.update(name for name in wanted if name not in self.dpkg and name not in specs)

        def put_in() -> None:
            for name in wanted:
                self.unpack(name)
            for name in wanted:
                self.configure(name)
            self.run_triggers()

        return self.finish(put_in)

    def finish(self, work: object) -> tuple[int, str, str]:
        """One run of dpkg. Its journal is merged at the beginning and at the end; a power cut leaves it."""

        journal = self.root / "var/lib/dpkg/updates/0001"
        self.unmerged.clear()
        journal.touch()
        try:
            work()
        except DpkgFailed as error:
            answer = 100, "", f"dpkg: error processing package ({error})\n"
        else:
            answer = 0, "", ""
        self.unmerged.clear()
        journal.unlink()
        return answer

    def dpkg_point(self, name: str) -> None:
        self.point(name)
        if name in self.breaks:
            self.breaks.remove(name)
            raise DpkgFailed(name)

    def run_triggers(self) -> None:
        """The packages that wait for their trigger: their script runs (it applies CaramOS's patches again)."""

        for name in DEPENDS:
            if self.dpkg.get(name, "ii ")[0] == "it ":
                self.point(f"trigger of {name}")
                self.dpkg[name] = ("iF ", self.offered[name])
                self.dpkg_point(f"in the trigger of {name}")
                self.dpkg[name] = ("ii ", self.offered[name])

    def unpack(self, name: str) -> None:
        self.unmerged.add(name)
        self.dpkg_point(f"unpack {name}")
        if name == BRANDING and self.boot_read_only:
            raise DpkgFailed("its preinst: /boot is read-only")
        before = self.dpkg.get(name)
        self.dpkg[name] = ("iHR", self.offered[name])
        if name == CINNAMON and self.dpkg.get(SETTINGS, "  ")[0] == "ii ":
            # Its trigger on the file that it patches (interest-noawait <file>), with the first byte of the file.
            self.dpkg[SETTINGS] = ("it ", self.dpkg[SETTINGS][1])
        if f"no room for {name}" in self.breaks:
            # A write that fails: dpkg puts the package back as it was, and what has woken up stays awake.
            self.breaks.remove(f"no room for {name}")
            self.dpkg[name] = before
            raise DpkgFailed("failed to write (No space left on device)")
        self.dpkg_point(f"in the unpack of {name}")
        if name == COMMON:
            # The adoption (lib/adopt.sh): the input method's files are set aside before the unpack.
            for path in TYPING:
                file = self.root / path.lstrip("/")
                if file.exists() and not Path(f"{file}{ADOPT}").exists():
                    file.rename(f"{file}{ADOPT}")
            self.write(f"{leftovers.LIST_FILE}", LEFTOVERS.encode())
            self.write(f"{leftovers.TABLE_FILE}", TABLE.encode())
        if name == CINNAMON:
            self.write(APPLET, CLEAN)
        self.dpkg[name] = ("iU ", self.offered[name])

    def configure(self, name: str) -> None:
        self.unmerged.add(name)
        if not all(self.whole(other) or self.dpkg.get(other) == ("it ", self.offered[other])
                   for other in DEPENDS.get(name, ())):
            raise DpkgFailed(f"{name}: dependency problems")
        self.dpkg_point(f"configure {name}")
        self.dpkg[name] = ("iF ", self.offered[name])
        self.dpkg_point(f"in the configuration of {name}")
        if name == COMMON:
            for path in TYPING:
                self.write(path, b"the package's\n")
                (self.root / f"{path.lstrip('/')}{ADOPT}").unlink(missing_ok=True)
            (self.state / "dconf-update-pending").write_text("dconf update\n", encoding="utf-8")
        self.dpkg[name] = ("ii ", self.offered[name])

    # The runs -------------------------------------------------------------------------------------------------------

    def patches(self) -> list[object]:
        root, state = self.root, self.state
        edition, source, begun = handover.edition, handover.source_state, handover.begun

        def decide(release: str, *, asker: str, manual: bool = False) -> Decision:
            self.calls.append(f"rollout {release} {asker} manual={manual}")
            return self.decision

        return [
            mock.patch.object(subprocess, "run", self.run),
            mock.patch.object(logging_utils, "log", lambda level, text: self.logged.append(text)),
            mock.patch.object(ota_state, "STATE_DIR", state),
            mock.patch.object(ota_state, "STATE_FILE", state / "state.json"),
            mock.patch.object(ledger, "MIGRATION_LEDGER_FILE", state / "migrations.json"),
            mock.patch.object(registry, "migration_root", lambda: self.migrations),
            mock.patch("caramos_ota_update.context.write_version_metadata", self.write_version),
            mock.patch.object(update_cli, "_current_release_values", return_value={}),
            mock.patch.object(update_cli, "init_log"),
            mock.patch.object(update_cli, "acquire_lock"),
            mock.patch("caramos_ota_update.boot_guard.BootGuard"),
            mock.patch.object(apt, "DPKG_UPDATES", root / "var/lib/dpkg/updates"),
            mock.patch.object(auto_update, "HANDOVER_BEGUN", state / "handover-begun"),
            mock.patch.object(auto_update, "BOOT_REPAIR", state / "boot-repair-begun"),
            mock.patch.object(auto_update, "REBOOT_REQUIRED", self.run_folder / "reboot-required"),
            mock.patch.object(auto_update, "PROC_CMDLINE", root / "proc/cmdline"),
            mock.patch.object(auto_update, "PROC_MOUNTS", root / "proc/mounts"),
            mock.patch.object(auto_update, "desktop_sessions", lambda: self.sessions),
            mock.patch.object(auto_update, "apt_busy", lambda *_locks: self.busy()),
            mock.patch.object(auto_update, "wait_for_apt", lambda seconds=60: not self.busy()),
            mock.patch.object(auto_update, "wait_for_network", lambda seconds=30: self.online),
            mock.patch.object(auto_update, "battery_low", lambda minimum=50: False),
            mock.patch.object(auto_update, "boot_message"),
            mock.patch.object(own_apps, "ppa_candidates", self.ppa_candidates),
            mock.patch.object(own_apps, "ppa_package_names", lambda: set(OFFERED)),
            mock.patch.object(release_packages, "load", lambda path=None: LIST),
            mock.patch.object(rollout, "decide", decide),
            mock.patch.object(unfinished, "ROOT", root),
            mock.patch.object(unfinished, "is_root", lambda: True),
            mock.patch.object(handover, "BEGUN", state / "handover-begun"),
            mock.patch.object(handover, "RELEASE_FILE", self.root / "etc/caramos-release"),
            mock.patch.object(handover, "_under", lambda _root, path: Path(path)),
            mock.patch.object(handover, "edition", lambda _root=None: edition(root)),
            mock.patch.object(handover, "source_state", lambda _root=None: source(root)),
            mock.patch.object(handover, "begun", lambda _root=None: begun(root)),
            mock.patch.object(handover, "boot_read_only", lambda _root=None: self.boot_read_only),
            mock.patch.object(handover, "boot_without_links", lambda _root=None: self.boot_without_links),
            mock.patch.object(handover, "room", self.room),
            mock.patch.object(handover, "nearly_full", lambda: self.full),
            mock.patch.object(handover_download, "ROOT", root),
            mock.patch.object(handover_download, "ARCHIVES", self.archives),
            mock.patch.object(handover_download, "STATE", state / "handover.json"),
            mock.patch.object(handover_download, "SET_ASIDE", root / "var/lib/caramos/set-aside"),
            mock.patch.object(handover_download, "ARTWORK_SEEN", state / "handover-artwork"),
            mock.patch.object(handover_step, "ROOT", root),
            mock.patch.object(deferred, "DCONF_FLAG", state / "dconf-update-pending"),
            mock.patch.object(runner, "LOOK_SOURCES_CHANGED", state / "look-sources-changed"),
            self.watched(handover, "begin", "begin"),
            self.watched(handover, "finished", "finished"),
            self.watched(handover_download, "forget", "forget"),
            self.watched(handover_download, "_unlink"),
            self.watched(runner, "look_sources_changed", "the looks are copied again"),
            self.watched(leftovers, "remove", "leftovers.remove"),
            self.watched(accounts_file, "write", "accounts.json"),
            self.watched(accounts_file, "write_done", "handover-done"),
            self.watched(ledger, "save_ledger", "the ledger"),
        ]

    def ppa_candidates(self, names: Iterable[str]) -> dict[str, str]:
        if self.full:
            raise OSError("apt-cache policy gave no candidate (exit code 100)")
        return {name: self.offered[name] for name in sorted(set(names)) if name in OFFERED and name in self.offered}

    def room(self, _installs: object, **_: object) -> list[diskspace.Shortage]:
        if self.full:
            raise handover.HandoverError("apt-cache show has no size of anything (exit code 100)")
        return list(self.shortages)

    @contextlib.contextmanager
    def here(self, at_start: bool = False):
        """Everything of caramos-ota sees this computer; at_start: during the update of a start."""

        environment = {**LANGUAGE, "CARAMOS_OTA_DESKTOP": "cinnamon", apt.CONFIGURED_ENV: self.configured,
                       runner.DEADLINE_ENV: str(int(time.time()) + 900) if at_start else ""}
        output = io.StringIO()
        self.at_start = at_start
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, environment))
            for patch in self.patches():
                stack.enter_context(patch)
            stack.enter_context(contextlib.redirect_stdout(output))
            stack.enter_context(contextlib.redirect_stderr(output))
            try:
                yield self
            finally:
                self.output = output.getvalue()

    def write_version(self, version: str, *, dry_run: bool = False) -> list[Path]:
        self.version = version
        return []

    def update(self, *, at_start: bool = False, manual: bool = False) -> int:
        """caramos-ota-update to TARGET: its exit code. manual: "Cập nhật ngay" of a person."""

        self.commands.clear()
        self.environments.clear()
        self.calls.clear()
        self.logged.clear()
        self.points.clear()
        with self.here(at_start):
            return update_cli.main(["--from", self.version, "--to", TARGET, "--lock-fd", "9",
                                    *([] if manual else ["--unattended"])])

    def automatic(self, *, at_start: bool = False) -> int:
        """The unit of the automatic update: auto_update.run(), or boot_run() before the login screen, with its real
        questions. `caramos-ota --upgrade` in between is left out: the runner is called at once."""

        def run_upgrade(language: str | None = None, *, environment_extra: dict[str, str] | None = None,
                        progress: object = None, guard: object = None, offline: bool = False) -> tuple[int, str]:
            self.runs += 1
            with mock.patch.dict(os.environ, environment_extra or {}):
                return update_cli.main(["--from", self.version, "--to", TARGET, "--lock-fd", "9", "--unattended",
                                        *(["--only", STEP] if offline else [])]), ""

        state = self.state
        with self.here(at_start), mock.patch.dict(os.environ, {runner.DEADLINE_ENV: ""}):
            plan = registry.MigrationPlan(TARGET, TARGET, registry.discover_migrations())
            data = ota_state.load_state()
            data["available_update"] = {"release": TARGET, "packages": ["caramos-ota"],
                                        "migration_ids": [item.migration_id for item in plan.migrations]}
            ota_state.save_state(data)
            with contextlib.ExitStack() as stack:
                for patch in (
                        mock.patch.object(auto_update, "is_enabled", return_value=True),
                        mock.patch("caramos_ota.release.detect_caramos",
                                   return_value=SimpleNamespace(version=self.version)),
                        mock.patch("caramos_ota.manifest.resolve_update_plan", return_value=plan),
                        mock.patch.object(auto_update, "run_upgrade", run_upgrade),
                        mock.patch.object(auto_update, "ota_busy", return_value=False),
                        mock.patch.object(auto_update, "metered", return_value=False),
                        mock.patch.object(auto_update, "low_disk", return_value=[]),
                        mock.patch.object(auto_update, "system_language", return_value="vi"),
                        mock.patch.object(auto_update, "RESULT_FILE", state / "auto-update.json"),
                        mock.patch.object(auto_update, "BOOT_FLAG", state / "boot-update-pending"),
                        mock.patch.object(auto_update, "BOOT_GAVE_UP", state / "boot-update-gave-up")):
                    stack.enter_context(patch)
                return auto_update.boot_run() if at_start else auto_update.run()

    def prepare(self) -> handover_download.Readiness:
        """What the automatic update of the day before did (Task 3)."""

        with self.here():
            step = next(item for item in registry.discover_migrations() if item.migration_id == STEP)
            return handover_download.prepare(step)

    def power_on(self) -> None:
        """The next start up to its update: no network, /run is empty, the services before the login screen."""

        self.dead, self.cut, self.online, self.busy, self.sessions = False, None, False, lambda: False, []
        shutil.rmtree(self.run_folder)
        self.run_folder.mkdir()
        with self.here(at_start=True):
            if deferred.DCONF_FLAG.exists():     # caramos-ota-dconf-update.service
                self.run(["dconf", "update"])
                deferred.DCONF_FLAG.unlink()
            auto_update.first_repair()

    def next_start(self) -> int:
        self.power_on()
        code = self.update(at_start=True)
        with self.here(at_start=True):
            auto_update.finish_ended_handover()
        return code

    # What is there --------------------------------------------------------------------------------------------------

    def exists(self, path: str) -> bool:
        return os.path.lexists(self.root / path)

    @property
    def begun(self) -> bool:
        return self.exists("var/lib/caramos-ota/handover-begun")

    @property
    def done(self) -> bool:
        return self.exists("var/lib/caramos/handover-done")

    def ledger(self) -> list[str]:
        file = self.state / "migrations.json"
        return [item["id"] for item in json.loads(file.read_text(encoding="utf-8"))["applied_migrations"]]

    def transaction(self) -> dict:
        return json.loads((self.state / "state.json").read_text(encoding="utf-8"))["transactions"][-1]

    def ran(self) -> list[str]:
        ids = self.ran_file.read_text(encoding="utf-8").split() if self.ran_file.exists() else []
        self.ran_file.unlink(missing_ok=True)
        return ids

    def real(self, *words: str) -> list[list[str]]:
        """The commands with all of these words that are no simulation."""

        return [args for args in self.commands if set(words) <= set(args) and "-s" not in args]

    def installs(self) -> list[list[str]]:
        """The commands that put a package in."""

        return [args for args in self.real("install") if not {"--print-uris", "--download-only"} & set(args)]

    def files(self, *, without: tuple[str, ...] = ()) -> dict[str, tuple]:
        """path -> what it is, of every file under the root but those that start with one of `without`."""

        found = {}
        for path in sorted(self.root.rglob("*")):
            name = str(path.relative_to(self.root))
            if name.startswith(without) or path.is_dir():
                continue
            status = path.lstat()
            found[name] = (stat.S_IMODE(status.st_mode), path.read_bytes())
        return found

    def log(self) -> str:
        return "\n".join(self.logged)


class StepTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-step-ppa-")
        cls.addClassCleanup(tmp.cleanup)
        cls.ppa = Path(tmp.name)
        adoption, patches = "usr/share/caramos/adoption", "usr/share/caramos/patches"
        make_deb(cls.ppa, COMMON, VERSION, {f"{adoption}/known-checksums.tsv": table(**{f"/{APPLET}": CLEAN})})
        make_deb(cls.ppa, SETTINGS, VERSION, {
            f"{patches}/{SETTINGS}/manifest": manifest(("lunar", f"/{APPLET}", CINNAMON))})
        for name, version in ((ARTWORK, "0.1"), (BRANDING, VERSION), (META, VERSION), (CINNAMON, CINNAMON_VERSION),
                              (CINNAMON, CINNAMON_NEXT)):
            make_deb(cls.ppa, name, version)

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-step-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.count = 0

    def folder(self) -> Path:
        self.count += 1
        return self.tmp / f"computer{self.count}"

    def computer(self) -> Computer:
        return Computer(self.folder(), self.ppa).first_day()

    def prepared(self) -> Computer:
        """A computer whose automatic update has downloaded everything the day before."""

        computer = self.computer()
        self.assertEqual(handover_download.Readiness(True), computer.prepare(), computer.log())
        return computer

    def installed_not_marked(self) -> Computer:
        """The packages are whole, the rest of the step is not done, and there is no record."""

        computer = self.prepared()
        computer.breaks = []
        with computer.here():
            for name in DEPENDS:
                computer.unpack(name)
                computer.configure(name)
        computer.unmerged.clear()
        return computer

    def assert_done(self, computer: Computer, *, reinstalled: bool = True) -> None:
        """Handed over, as after a run that nothing disturbed."""

        log = computer.log()
        self.assertTrue(computer.done, log)
        self.assertEqual({name: ("ii ", OFFERED[name]) for name in DEPENDS},
                         {name: computer.dpkg.get(name) for name in DEPENDS}, log)
        self.assertEqual(("ii ", CINNAMON_VERSION), computer.dpkg[CINNAMON])
        self.assertLessEqual(MARKED, computer.manual)
        # As on a computer from the ISO: only the pictures count as brought in by the others.
        self.assertEqual({ARTWORK}, computer.auto & {*DEPENDS, "caramos-ota"})
        self.assertEqual([], [path for path in OLD if computer.exists(path)], log)
        if reinstalled:
            self.assertEqual(CLEAN, (computer.root / APPLET).read_bytes(), log)
        found = login_finds(computer.root)
        self.assertEqual(set(TYPING), set(found))
        self.assertEqual({"the package's\n"}, {text for text, _mode in found.values()})
        self.assertEqual([], list((computer.root / "etc").rglob(f"*{ADOPT}")))
        self.assertFalse(computer.begun, log)
        self.assertFalse(computer.exists("var/lib/caramos-ota/handover.json"))
        self.assertTrue(computer.exists("var/lib/caramos-ota/look-sources-changed"))
        accounts = json.loads((computer.root / accounts_file.ACCOUNTS).read_text(encoding="utf-8"))
        self.assertEqual({"1000": {"user": "lan", "mode": "handover"}}, accounts["accounts"])

    def assert_untouched(self, computer: Computer, before: dict) -> None:
        """Nothing has been written but what a try notes about itself."""

        self.assertEqual(before, computer.files(without=NOTES), computer.log())
        self.assertFalse(computer.begun)
        self.assertEqual([], computer.installs())
        self.assertEqual({}, {name: computer.dpkg[name] for name in DEPENDS if name in computer.dpkg})


# handover.json with the downloaded files, the ledger, state.json and the rollout's own state.
NOTES = ("var/lib/caramos-ota/", "var/cache/apt/archives/")


class WholeRunTests(StepTestCase):
    def test_the_order(self) -> None:
        computer = self.prepared()
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assertEqual([
            f"rollout {RELEASE} handover manual=False",
            "begin",
            "apt-get install",
            "the looks are copied again",
            "apt-get install --reinstall",
            "apt-mark manual", "apt-mark auto",
            "leftovers.remove", "glib-compile-schemas /usr/share/glib-2.0/schemas", "systemctl daemon-reload",
            "update-initramfs -u",
            "dconf update",
            "accounts.json", "handover-done", "forget", "finished",
            # The runner: the step is done.
            "the ledger", "the looks are copied again"], [
            call for number, call in enumerate(computer.calls) if call != "the ledger" or number > 1])
        self.assert_done(computer)
        self.assertEqual([STEP], computer.ledger())
        self.assertEqual(TARGET, computer.version)
        # The install asks for exactly the set, removes nothing and brings no recommended package.
        install, reinstall = computer.installs()
        self.assertEqual(ASKED, install[install.index("--") + 1:])
        self.assertEqual([f"{CINNAMON}={CINNAMON_VERSION}"], reinstall[reinstall.index("--") + 1:])
        for args in (install, reinstall):
            self.assertLessEqual({"--yes", "--no-remove", "--no-download", "--no-install-recommends",
                                  "APT::Get::AutomaticRemove=false"}, set(args))
        # Everybody is logged out: the defaults are there at the first login, and nobody has to restart.
        self.assertFalse(computer.exists("var/lib/caramos-ota/dconf-update-pending"))
        self.assertTrue(computer.exists("etc/dconf/db/local"))
        self.assertFalse((computer.run_folder / "reboot-required").exists())

    def test_a_day_with_nobody_logged_in(self) -> None:
        """The automatic update of a computer that shows its login screen: it downloads and installs in one go."""

        computer = self.computer()
        self.assertEqual(EXIT_OK, computer.update(), computer.output)
        self.assert_done(computer)
        self.assertEqual(1, len([call for call in computer.calls if call.startswith("rollout")]))

    def test_done_and_seeded_do_nothing(self) -> None:
        for kind in ("done", "seeded"):
            with self.subTest(kind=kind):
                computer = self.computer()
                if kind == "done":
                    computer.write("var/lib/caramos/handover-done", b'{"schema": 1}\n')
                else:
                    computer.write("var/lib/caramos-ota/migrations.json", json.dumps(
                        {"schema": 1, "applied_migrations": [], "seeded": {"at": "2027-01-10", "by": "x"}}).encode())
                before = computer.files(without=NOTES)
                self.assertEqual(EXIT_OK, computer.update(), computer.output)
                self.assertEqual([], computer.commands)
                self.assertEqual([STEP], computer.ledger())
                self.assertEqual(before, computer.files(without=NOTES))

    def test_packages_there_but_no_marker(self) -> None:
        for at_start in (True, False):
            with self.subTest(at_start=at_start):
                computer = self.installed_not_marked()
                self.assertEqual(EXIT_OK, computer.update(at_start=at_start), computer.output)
                self.assert_done(computer)
                self.assertEqual([], [args for args in computer.installs() if "--reinstall" not in args])
                self.assertFalse([call for call in computer.calls if call.startswith("rollout")])
                calls = [call for call in computer.calls if call != "the ledger"]
                self.assertEqual("apt-get install --reinstall", calls[2], calls)
                self.assertIn("apt-mark manual", calls)
                self.assertIn("leftovers.remove", calls)
                self.assertIn("handover-done", calls)

    def test_a_set_of_two_versions_is_not_whole(self) -> None:
        """A set that was cut between two of its versions, each package configured: one of them is still the old one."""

        for name in (COMMON, BRANDING, SETTINGS, META):
            for at_start in (True, False):
                with self.subTest(name=name, at_start=at_start):
                    computer = self.installed_not_marked()
                    computer.dpkg[name] = ("ii ", "1.7.0.1-0caramos1")
                    with computer.here():
                        self.assertFalse(handover_step._is_whole("cinnamon"))
                    self.assertEqual(EXIT_OK, computer.update(at_start=at_start), computer.output)
                    self.assert_done(computer)

    def test_a_locked_package_is_whole(self) -> None:
        computer = self.installed_not_marked()
        computer.dpkg[COMMON] = ("hi ", VERSION)
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assertTrue(computer.done)

    def test_a_cut_before_the_metapackage(self) -> None:
        for without_meta in (False, True):
            for at_start in (True, False):
                with self.subTest(without_meta=without_meta, at_start=at_start):
                    computer = self.installed_not_marked()
                    del computer.dpkg[META]
                    # As an older caramos-ota left it: the others automatic, and its record has not every name.
                    computer.auto = {ARTWORK} if without_meta else {ARTWORK, COMMON, SETTINGS, BRANDING}
                    names = [COMMON, SETTINGS, BRANDING] if without_meta else [META]
                    with computer.here():
                        handover.begin(RELEASE, asked=[f"{name}={VERSION}" for name in names], reinstall=[],
                                       without_meta=without_meta)
                    self.assertEqual(EXIT_OK, computer.update(at_start=at_start), computer.output)
                    installs = [args[args.index("--") + 1:] for args in computer.installs()
                                if "--reinstall" not in args]
                    if without_meta:
                        self.assertEqual([], installs)
                        self.assertNotIn(META, computer.dpkg)
                        # It took no metapackage in, so what it finds stays as it was marked.
                        self.assertEqual(MARKED - {META, LOTUS}, computer.manual)
                        self.assertEqual({ARTWORK}, computer.auto)
                        self.assertTrue(computer.done)
                    else:
                        self.assertEqual([ASKED], installs)
                        self.assert_done(computer)
                        self.assertEqual(MARKED, computer.manual)

    def test_the_metapackage_is_left_out_later(self) -> None:
        """The record says "with the metapackage", but by now it cannot go in: the record is written again, or the
        packages would never count as whole."""

        computer = self.prepared()
        with computer.here():
            handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[], without_meta=False)
            for name in (ARTWORK, COMMON, BRANDING, SETTINGS):
                computer.unpack(name)
                computer.configure(name)
        chosen = handover.Set("cinnamon", tuple(ASKED[1:]), {}, True)
        with mock.patch.object(handover, "check", return_value=chosen):
            self.assertEqual(EXIT_OK, computer.update(), computer.output)
        self.assertTrue(computer.done)
        self.assertNotIn(META, computer.dpkg)

    def test_the_record_of_a_day_finishes_at_a_start(self) -> None:
        """Begun, and what prepare() noted is gone or is for another set: the packages that the record names go in from
        apt's files."""

        computer = self.prepared()
        (computer.state / "handover.json").unlink()
        with computer.here():
            handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[f"{CINNAMON}={CINNAMON_VERSION}"],
                           without_meta=False)
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assert_done(computer)
        # The record of an older caramos-ota names the metapackage alone: apt is asked for every package all the same.
        self.assertIn(ASKED, [args[args.index("--") + 1:] for args in computer.installs()])

        for spoiled in ("a file is gone", "another version", "no record"):
            with self.subTest(spoiled=spoiled):
                computer = self.prepared()
                (computer.state / "handover.json").unlink()
                with computer.here():
                    handover.begin(RELEASE, asked=[f"{META}={VERSION}", "openssh-server=1", 7], reinstall=[],
                                   without_meta=False)
                if spoiled == "a file is gone":
                    next(computer.archives.glob(f"{BRANDING}_*")).unlink()
                elif spoiled == "another version":
                    computer.offered[META] = "1.7.0.9-0caramos1"
                else:
                    (computer.state / "handover-begun").write_text("{", encoding="utf-8")
                self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
                self.assertEqual("not-downloaded", computer.transaction()["pending"][0]["reason"])
                self.assertEqual([], computer.installs())
                self.assertTrue(computer.begun)

    def test_newer_pictures_do_not_hold_a_cut_handover_up(self) -> None:
        """caramos-artwork has versions of its own. It went in, the power went, and by the next start apt's lists know a
        newer one: there is no file of it, and nothing needs it."""

        for with_notes in (True, False):
            with self.subTest(with_notes=with_notes):
                computer = self.prepared()
                with computer.here():
                    handover.begin(RELEASE, asked=ASKED, reinstall=[], without_meta=False)
                    for name in (ARTWORK, COMMON):
                        computer.unpack(name)
                        computer.configure(name)
                computer.unmerged.clear()
                computer.offered[ARTWORK] = "0.2"
                if not with_notes:
                    (computer.state / "handover.json").unlink()
                self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output + computer.log())
                self.assertEqual(("ii ", "0.1"), computer.dpkg[ARTWORK])
                self.assertTrue(computer.done)
                self.assertEqual({ARTWORK}, computer.auto)


class MarkTests(StepTestCase):
    """While the handover has not ended, no `apt autoremove` takes a package of it away, whatever became of the install
    (vm-cin1, finding 1). CutTests asks the same at every power cut."""

    def test_an_install_that_fails(self) -> None:
        """A full disk, a script that fails: what is in stays, at once and after each repair of the daytime."""

        for name in DEPENDS:
            for point in ("in the unpack of", "in the configuration of"):
                with self.subTest(point=f"{point} {name}"):
                    computer = self.prepared()
                    computer.breaks = [f"{point} {name}"] * 9
                    computer.update(at_start=True)
                    self.assertFalse(computer.done)
                    self.assertTrue(set(DEPENDS) & set(computer.dpkg))
                    self.assertEqual(set(), computer.unneeded())
                    with computer.here():
                        unfinished.repair(downloaded_only=False)
                    self.assertEqual(set(), computer.unneeded())
                    computer.breaks, computer.online = [], True
                    self.assertEqual(EXIT_OK, computer.update(), computer.output + computer.log())
                    self.assert_done(computer)

    def test_the_step_that_ends_in_the_repair(self) -> None:
        """The install fails once and the repair makes the packages whole: the marks at the end are the same."""

        for name in DEPENDS:
            with self.subTest(name=name):
                computer = self.prepared()
                computer.breaks = [f"in the configuration of {name}"]
                self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output + computer.log())
                self.assertIn("The repair finished the CaramOS packages", computer.output)
                self.assert_done(computer)

    def test_a_dpkg_that_dies_after_its_last_package(self) -> None:
        """Its journal says that the packages are in, and apt-mark does not read it: dpkg finishes first."""

        computer = self.installed_not_marked()
        computer.auto = {ARTWORK, COMMON}
        computer.unmerged = set(DEPENDS)
        (computer.root / "var/lib/dpkg/updates/0001").touch()
        with computer.here():
            handover_step._keep_the_packages(MigrationContext(), "cinnamon")
        self.assertEqual({ARTWORK}, computer.auto)
        self.assertEqual(MARKED, computer.manual)

    def test_pictures_that_cannot_be_marked(self) -> None:
        """They stay somebody's: autoremove leaves them, and the handover ends all the same."""

        computer = self.prepared()
        real = computer.mark
        computer.mark = lambda action, names: (100, "", "E: something\n") if action == "auto" else real(action, names)
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assertTrue(computer.done)
        self.assertEqual(set(), computer.auto)


class WaitTests(StepTestCase):
    def assert_waits(self, computer: Computer, reason: str, detail: str | None = None, **how: bool) -> None:
        before = computer.files(without=NOTES)
        computer.migration(HOTFIX)
        self.assertEqual(EXIT_PENDING, computer.update(**how), computer.output + computer.log())
        pending = computer.transaction()["pending"]
        self.assertEqual([(STEP, reason)], [(item["id"], item["reason"]) for item in pending])
        if detail is not None:
            self.assertEqual(detail, pending[0]["detail"])
        self.assert_untouched(computer, before)
        # The others run, and the version stays.
        self.assertEqual([STEP, HOTFIX], computer.ran())
        self.assertEqual([HOTFIX], computer.ledger())
        self.assertEqual(INSTALLED, computer.version)
        self.assertFalse(computer.done)

    def test_each_wait(self) -> None:
        """All codes of design 4.5 that the step can meet, each from its cause; before a wait nothing has been written
        but handover.json with its files and the notes of the try."""

        def live(computer: Computer) -> None:
            computer.write("proc/cmdline", b"boot=casper quiet\n")
            computer.write("proc/mounts", b"/cow / overlay rw 0 0\n")

        def frozen(computer: Computer) -> None:
            computer.write("proc/mounts", b"overlayroot / overlay rw 0 0\n")

        def off(computer: Computer) -> None:
            computer.write("etc/apt/sources.list.d/caramos.list", f"# {PPA_LINE}".encode())

        def not_there(computer: Computer) -> None:
            del computer.offered[BRANDING]

        def told(**values: object):
            return lambda computer: [setattr(computer, name, value) for name, value in values.items()]

        full = [diskspace.Shortage("/", 740 * diskspace.MIB, 0)]
        later = Decision(False, "rollout", "this computer's turn has not come (5%)")
        no_answer = Decision(False, "rollout-unreachable", "no usable answer so far")
        apt_works = lambda: True  # noqa: E731
        for name, cause, reason, detail in (
                ("live", live, "live", None),
                ("frozen", frozen, "overlayroot", None),
                ("the source is off", off, "ppa-disabled", "off"),
                ("5%", told(decision=later), "rollout", later.why),
                ("no answer", told(decision=no_answer), "rollout-unreachable", no_answer.why),
                ("not on the PPA", not_there, "not-published", BRANDING),
                ("a locked package", told(held={"caramos-artwork"}), "held", None),
                ("a full drive", told(shortages=full), "disk", "/ 740"),
                ("/boot cannot be written", told(boot_read_only=True), "disk", "/boot read-only"),
                ("/boot is FAT", told(boot_without_links=True), "boot-fat", "/boot has no hard links"),
                ("no network", told(online=False), "not-downloaded", ""),
                ("somebody works", told(sessions=["lan"]), "in-use", None),
                ("logind is silent", told(sessions=None), "in-use", None),
                ("apt works", told(busy=apt_works), "apt-busy", None)):
            with self.subTest(name=name):
                computer = self.computer()
                if reason == "held":
                    computer.offered[ARTWORK] = "0.1"
                    computer.held = {ARTWORK}
                    computer.dpkg[ARTWORK] = ("hi ", "0.0")
                cause(computer)
                if reason == "held":
                    self.held_wait(computer)
                    continue
                self.assert_waits(computer, reason, detail)

    def held_wait(self, computer: Computer) -> None:
        self.assertEqual(EXIT_PENDING, computer.update(), computer.output + computer.log())
        self.assertEqual({"id": STEP, "reason": "held", "detail": ARTWORK}, computer.transaction()["pending"][0])
        self.assertFalse(computer.begun)
        self.assertEqual([], computer.installs())

    def test_each_wait_at_a_start(self) -> None:
        """Prepared the day before, and something is different this morning."""

        def newer_there(computer: Computer) -> None:
            computer.offered[META] = "1.7.0.9-0caramos1"

        def told(**values: object):
            return lambda computer: [setattr(computer, name, value) for name, value in values.items()]

        stopped = Decision(False, "rollout", "the release is stopped (0%)")
        for name, cause, reason in (
                ("stopped", told(decision=stopped), "rollout"),
                ("a file is gone", lambda computer: next(computer.archives.glob(f"{COMMON}_*")).unlink(),
                 "not-downloaded"),
                ("nothing was prepared", lambda computer: (computer.state / "handover.json").unlink(),
                 "not-downloaded"),
                ("another version since", newer_there, "not-downloaded"),
                ("the drive filled up", told(shortages=[diskspace.Shortage("/", 740 * diskspace.MIB, 0)]), "disk"),
                ("/boot cannot be written", told(boot_read_only=True), "disk"),
                ("apt-daily works", told(busy=lambda: True), "apt-busy")):
            with self.subTest(name=name):
                computer = self.prepared()
                cause(computer)
                self.assert_waits(computer, reason, at_start=True)

    def test_a_locked_package_at_a_start(self) -> None:
        computer = self.prepared()
        computer.dpkg[ARTWORK], computer.held = ("hi ", "0.0"), {ARTWORK}
        self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
        self.assertEqual({"id": STEP, "reason": "held", "detail": ARTWORK}, computer.transaction()["pending"][0])
        self.assertFalse(computer.begun)

    def test_another_package_is_half_installed_at_a_start(self) -> None:
        """The power went in the middle of the background system update, and dpkg could not finish it at the start: that
        is no failure of the handover. A failure would end it for this release (auto_update.failed_before), also after
        the next system update has repaired the packages."""

        computer = self.prepared()
        computer.foreign_broken = True
        self.assert_waits(computer, "half-installed", at_start=True)
        since = computer.state / "half-installed-since"
        today = since.read_text(encoding="ascii").strip()
        self.assertEqual(f"{today} accountsservice libaccountsservice0", computer.transaction()["pending"][0]["detail"])
        computer.foreign_broken = False
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assert_done(computer)

    def test_the_day_since_when_a_package_is_half_installed(self) -> None:
        """The day of the first check stays; without a name when dpkg has every package installed."""

        for note, named, expected in (("2026-12-20\n", True, "2026-12-20 accountsservice libaccountsservice0"),
                                      ("2026-12-20\n", False, "2026-12-20"),
                                      ("a cut", False, datetime.now().date().isoformat())):
            with self.subTest(note=note, named=named):
                computer = self.prepared()
                computer.foreign_broken = True
                (computer.state / "half-installed-since").write_text(note, encoding="ascii")
                if not named:
                    computer.foreign_states = {}
                self.assert_waits(computer, "half-installed", at_start=True)
                self.assertEqual(expected, computer.transaction()["pending"][0]["detail"])

    def test_another_package_is_half_installed_in_the_daytime(self) -> None:
        """The same with other migrations in the plan (every computer older than 1.7.0): the whole plan runs then, and
        the step fails inside it instead of waiting."""

        computer = self.computer()
        computer.migration(HOTFIX)
        computer.foreign_broken = True
        computer.automatic()
        last = json.loads((computer.state / "state.json").read_text(encoding="utf-8"))["auto_update"]
        self.assertEqual(("skipped", "half-installed"), (last["outcome"], last["reason"]), computer.log())
        self.assertFalse(last.get("step_failed"))
        self.assertEqual([HOTFIX], computer.ledger())
        self.assertFalse(computer.begun)
        # From now on the step is alone in the plan, and says the same.
        self.assertEqual(EXIT_OK, computer.automatic(), computer.output + computer.log())
        last = json.loads((computer.state / "state.json").read_text(encoding="utf-8"))["auto_update"]
        self.assertEqual(("skipped", "half-installed"), (last["outcome"], last["reason"]), computer.log())
        self.assertIn("accountsservice", last["detail"])
        self.assertTrue((computer.state / "half-installed-since").exists())
        computer.foreign_broken = False
        self.assertEqual(EXIT_OK, computer.automatic(), computer.output + computer.log())
        self.assertFalse((computer.state / "half-installed-since").exists(), "a later one has its own three days")
        self.assert_done(computer)

    def test_more_is_needed_than_was_downloaded(self) -> None:
        """An old computer: a migration of the same start removed what the packages need."""

        computer = self.prepared()
        state = json.loads((computer.state / "handover.json").read_text(encoding="utf-8"))
        state["files"] = [item for item in state["files"] if not item[0].startswith(ARTWORK)]
        (computer.state / "handover.json").write_text(json.dumps(state), encoding="utf-8")
        self.assert_waits(computer, "not-downloaded", at_start=True)

    def test_nothing_installs_under_an_open_desktop(self) -> None:
        for sessions in (["lan"], None):
            with self.subTest(sessions=sessions, how="unattended"):
                computer = self.computer()
                computer.sessions = sessions
                self.assert_waits(computer, "in-use")
                # It is prepared, so that the next start needs no network.
                self.assertEqual(5 + 1, len(list(computer.archives.glob("*.deb"))))
                self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
                self.assert_done(computer)

                # The packages are there and only the rest is left: Cinnamon would be reinstalled under its user.
                computer = self.installed_not_marked()
                computer.sessions = sessions
                self.assertEqual(EXIT_PENDING, computer.update(), computer.output)
                self.assertEqual("in-use", computer.transaction()["pending"][0]["reason"])
                self.assertEqual([], computer.installs())

            with self.subTest(sessions=sessions, how="manual"):
                computer = self.computer()
                computer.sessions = sessions
                self.assertEqual(EXIT_OK, computer.update(manual=True), computer.output)
                self.assert_done(computer)
                self.assertIn(f"rollout {RELEASE} handover manual=True", computer.calls)
                self.assertNotIn(["dconf", "update"], computer.commands)
                self.assertTrue(computer.exists("var/lib/caramos-ota/dconf-update-pending"))
                self.assertTrue((computer.run_folder / "reboot-required").exists())
                self.assertEqual("caramos-desktop\n",
                                 (computer.run_folder / "reboot-required.pkgs").read_text(encoding="utf-8"))
                computer.power_on()
                self.assertTrue(computer.exists("etc/dconf/db/local"))

    def test_the_restart_is_asked_for_once(self) -> None:
        computer = self.computer()
        computer.sessions = ["lan"]
        (computer.run_folder / "reboot-required.pkgs").write_text("linux-image-6.14.0-40-generic", encoding="utf-8")
        computer.update(manual=True)
        with computer.here():
            handover_step._ask_for_restart(MigrationContext())
        self.assertEqual("linux-image-6.14.0-40-generic\ncaramos-desktop\n",
                         (computer.run_folder / "reboot-required.pkgs").read_text(encoding="utf-8"))

    def test_a_start_downloads_nothing(self) -> None:
        """Computer refuses every real apt-get install without --no-download at a start."""

        for before in (False, True):
            with self.subTest(before=before):
                computer = self.prepared()
                computer.online = False
                if before:
                    computer.migration(BEFORE)
                never = mock.Mock(side_effect=AssertionError("a start prepares nothing"))
                with mock.patch.object(handover_download, "prepare", never), \
                        mock.patch.object(handover_download, "_fetch", never):
                    self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
                self.assert_done(computer)
                self.assertEqual([], [args for args in computer.commands if "update" in args and args[0] == "apt-get"])

    def test_the_repair_of_a_start_downloads_nothing(self) -> None:
        """Cut in the install, and since then a file of the set went from apt's folder; there is a network."""

        computer = self.prepared()
        with computer.here():
            handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[], without_meta=False)
            for name in (ARTWORK, COMMON, SETTINGS, META):
                computer.unpack(name)
        next(computer.archives.glob(f"{BRANDING}_*")).unlink()
        self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
        self.assertEqual("not-downloaded", computer.transaction()["pending"][0]["reason"])
        self.assertEqual(EXIT_OK, computer.update(), computer.output)
        self.assert_done(computer)

    def test_a_read_only_boot_changes_nothing(self) -> None:
        for at_start in (True, False):
            with self.subTest(at_start=at_start):
                computer = self.prepared()
                computer.boot_read_only = True
                before = computer.files(without=NOTES)
                self.assertEqual(EXIT_PENDING, computer.update(at_start=at_start, manual=not at_start))
                self.assertEqual([{"id": STEP, "reason": "disk", "detail": "/boot read-only"}],
                                 computer.transaction()["pending"])
                self.assert_untouched(computer, before)
            with self.subTest(at_start=at_start, begun=True):
                with computer.here():
                    handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[], without_meta=False)
                self.assertEqual(EXIT_PENDING, computer.update(at_start=at_start, manual=not at_start))
                self.assertEqual("/boot read-only", computer.transaction()["pending"][0]["detail"])
                self.assertEqual([], computer.installs())
                self.assertTrue(computer.begun)
                computer.boot_read_only = False
                self.assertEqual(EXIT_OK, computer.update(at_start=at_start), computer.output)
                self.assert_done(computer)

    def test_a_boot_on_fat_changes_nothing(self) -> None:
        """No error: nobody is told that the update failed, and the other changes of the plan go in."""

        for at_start in (True, False):
            with self.subTest(at_start=at_start):
                computer = self.prepared()
                computer.migration(HOTFIX)
                computer.boot_without_links = True
                before = computer.files(without=NOTES)
                self.assertEqual(EXIT_PENDING, computer.update(at_start=at_start, manual=not at_start))
                self.assertEqual([{"id": STEP, "reason": "boot-fat", "detail": "/boot has no hard links"}],
                                 computer.transaction()["pending"])
                self.assertEqual([HOTFIX], computer.ledger())
                self.assert_untouched(computer, before)

    def test_a_boot_that_became_read_only_in_the_install(self) -> None:
        """caramos-branding ended in its preinst, and dpkg unpacked the others, the metapackage among them. Each run
        says why it waits, and the first one with a /boot that can be written finishes."""

        for at_start in (True, False):
            with self.subTest(at_start=at_start):
                computer = self.prepared()
                with computer.here():
                    handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[], without_meta=False)
                    for name in (ARTWORK, COMMON, SETTINGS, META):
                        computer.unpack(name)
                computer.boot_read_only = True
                for _run in range(2):
                    self.assertEqual(EXIT_PENDING, computer.update(at_start=at_start), computer.output)
                    self.assertEqual("/boot read-only", computer.transaction()["pending"][0]["detail"])
                computer.boot_read_only = False
                self.assertEqual(EXIT_OK, computer.update(at_start=at_start), computer.output)
                self.assert_done(computer)

    def test_such_a_boot_does_not_hold_what_is_installed(self) -> None:
        for name in ("boot_read_only", "boot_without_links"):
            with self.subTest(name):
                computer = self.installed_not_marked()
                setattr(computer, name, True)
                self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
                self.assert_done(computer)

    def test_a_wait_after_the_beginning_ends_the_plan(self) -> None:
        def busy_after_the_install(computer: Computer) -> None:
            computer.busy = lambda: computer.begun

        def full(computer: Computer) -> None:
            patcher = mock.patch.object(accounts_file, "write_done", side_effect=NO_SPACE)
            patcher.start()
            self.addCleanup(patcher.stop)

        for name, cause, reason in (("busy", busy_after_the_install, "apt-busy"), ("full", full, "disk")):
            with self.subTest(name=name):
                computer = self.prepared()
                computer.migration(BEFORE)
                computer.migration(HOTFIX)
                cause(computer)
                self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
                mock.patch.stopall()
                self.assertEqual([(STEP, reason)], [(item["id"], item["reason"])
                                                    for item in computer.transaction()["pending"]])
                self.assertEqual("pending", computer.transaction()["status"])
                self.assertEqual([BEFORE, STEP], computer.ran())
                self.assertEqual([BEFORE], computer.ledger())
                self.assertTrue(computer.begun)
                computer.busy = lambda: False
                self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
                self.assertEqual([STEP, HOTFIX], computer.ran())
                self.assert_done(computer)

    def test_a_wait_of_a_later_run_ends_the_plan_too(self) -> None:
        """Begun, and the next run waits before it installs anything."""

        computer = self.prepared()
        computer.migration(HOTFIX)
        with computer.here():
            handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[], without_meta=False)
        computer.write("proc/mounts", b"overlayroot / overlay rw 0 0\n")
        self.assertEqual(EXIT_PENDING, computer.update(at_start=True))
        self.assertEqual([STEP], computer.ran())
        self.assertEqual([], computer.ledger())

    def test_the_drive_filled_up_before_the_start(self) -> None:
        """apt fails at the first question. A failure of the step would end the handover for this release."""

        computer = self.prepared()
        computer.full = "/ 1536"
        self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
        pending = computer.transaction()["pending"][0]
        self.assertEqual(("disk", "/ 1536"), (pending["reason"], pending["detail"]))
        self.assertFalse(computer.begun)
        computer.full = ""
        self.assertEqual(EXIT_OK, computer.update(), computer.output)
        self.assert_done(computer)

    def test_the_drive_is_still_full_at_the_next_start(self) -> None:
        """The install stopped in the middle for want of room, and nobody has made any since."""

        computer = self.prepared()
        real = computer.unpack

        def unpack(name: str) -> None:
            if name == SETTINGS and not hasattr(computer, "room_again"):
                computer.full = "/ 1536"
                computer.dpkg[name] = ("iHR", computer.offered[name])
                raise DpkgFailed("failed to write (No space left on device)")
            real(name)

        computer.unpack = unpack
        for _start in range(2):
            self.assertEqual(EXIT_PENDING, computer.next_start(), computer.output)
            pending = computer.transaction()["pending"][0]
            self.assertEqual(("disk", "/ 1536"), (pending["reason"], pending["detail"]))
            self.assertTrue(computer.begun)
        computer.full, computer.room_again = "", True
        self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
        self.assert_done(computer)

    def test_begun_asks_no_row_and_no_room(self) -> None:
        computer = self.prepared()
        with computer.here():
            handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[], without_meta=False)
        computer.decision = Decision(False, "rollout", "the release is stopped (0%)")
        computer.shortages = [diskspace.Shortage("/", 1, 0)]
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assert_done(computer)
        self.assertFalse([call for call in computer.calls if call.startswith("rollout")])


class ErrorTests(StepTestCase):
    def mate(self, computer: Computer) -> None:
        computer.write("etc/linuxmint/info", MINT_INFO.format(edition="MATE").encode())

    def test_a_refusal_leaves_the_others(self) -> None:
        def broken(computer: Computer) -> None:
            real = computer.states
            computer.states = lambda args: (2, "", "dpkg-query: error\n") if COMMON in args else real(args)

        for name, cause in (("MATE", self.mate), ("dpkg-query", broken)):
            for at_start in (True, False):
                with self.subTest(name=name, at_start=at_start):
                    computer = self.prepared()
                    computer.migration(BEFORE)
                    computer.migration(HOTFIX)
                    cause(computer)
                    before = computer.files(without=NOTES)
                    self.assertEqual(EXIT_ERROR, computer.update(at_start=at_start), computer.output)
                    self.assertEqual([BEFORE, STEP, HOTFIX], computer.ran())
                    self.assertEqual([BEFORE, HOTFIX], computer.ledger())
                    self.assertEqual(INSTALLED, computer.version)
                    transaction = computer.transaction()
                    self.assertEqual(("failed", STEP), (transaction["status"], transaction["current_migration"]))
                    self.assertIn(name, transaction["message"])
                    self.assertIn(UNTOUCHED, transaction["message"])
                    self.assert_untouched(computer, before)

    def test_an_error_after_the_beginning_stops_the_plan(self) -> None:
        def cannot_mark(computer: Computer) -> None:
            computer.fails["apt-mark"] = (100, "E: something\n")

        def cannot_say_who_owns(computer: Computer) -> None:
            computer.owners = lambda paths: (2, "", "dpkg-query: error\n")

        def begun_before(computer: Computer) -> None:
            with computer.here():
                handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[], without_meta=False)
            self.mate(computer)

        def begun_and_dpkg_is_broken(computer: Computer) -> None:
            begun_before(computer)
            computer.dpkg_cannot_tell = True

        for cause in (cannot_mark, cannot_say_who_owns, begun_before, begun_and_dpkg_is_broken):
            with self.subTest(cause=cause.__name__):
                computer = self.prepared()
                computer.migration(HOTFIX)
                cause(computer)
                self.assertEqual(EXIT_ERROR, computer.update(at_start=True), computer.output)
                self.assertEqual([STEP], computer.ran())
                self.assertEqual("failed", computer.transaction()["status"])
                self.assertNotIn(UNTOUCHED, computer.output + computer.log()
                                 + computer.transaction()["message"])
                self.assertTrue(computer.begun)
                self.assertFalse(computer.done)

    def test_an_error_of_the_preparation(self) -> None:
        computer = self.computer()
        computer.migration(HOTFIX)
        with mock.patch.object(handover_download, "prepare",
                               return_value=handover_download.Readiness(False, error="it would remove cinnamon")):
            self.assertEqual(EXIT_ERROR, computer.update())
        self.assertIn("it would remove cinnamon", computer.transaction()["message"])
        self.assertEqual([STEP, HOTFIX], computer.ran())

    def test_what_a_start_may_not_install(self) -> None:
        """apt's answer at the start is checked again: the lists may have changed since the evening."""

        computer = self.prepared()
        with mock.patch.object(own_apps, "refusal", return_value="it would remove cinnamon"):
            self.assertEqual(EXIT_ERROR, computer.update(at_start=True))
        self.assertIn("it would remove cinnamon", computer.transaction()["message"])
        self.assertIn(UNTOUCHED, computer.transaction()["message"])
        self.assertFalse(computer.begun)

    def test_a_broken_module_is_a_refusal(self) -> None:
        computer = self.prepared()
        computer.migration(HOTFIX)
        with mock.patch.object(caramos_ota, "handover_download"), \
                mock.patch.dict("sys.modules", {"caramos_ota.handover_download": None}):
            del caramos_ota.handover_download
            self.assertEqual(EXIT_ERROR, computer.update(at_start=True))
        self.assertEqual([STEP, HOTFIX], computer.ran())
        self.assertIn(UNTOUCHED, computer.transaction()["message"])

    def test_no_step_of_that_release(self) -> None:
        computer = self.computer()
        with computer.here(), self.assertRaisesRegex(MigrationRefused, "1.7.0.9"):
            handover_step.run(MigrationContext(unattended=True), "1.7.0.9")

    def test_an_install_that_fails(self) -> None:
        for configured in ("", "1"):
            # "1": the repair at the beginning of this check ran `dpkg --configure -a`, for another package.
            with self.subTest("repaired", configured=configured):
                computer = self.prepared()
                computer.configured = configured
                computer.breaks = [f"in the configuration of {COMMON}"]
                self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
                self.assert_done(computer)
        for name, breaks in (
                ("in the unpack", [f"unpack {BRANDING}"] * 3),
                ("half unpacked", [f"in the unpack of {BRANDING}"] * 3),
                ("its script", [f"in the configuration of {COMMON}"] * 5)):
            for at_start in (True, False):
                with self.subTest(name, at_start=at_start):
                    computer = self.prepared()
                    computer.migration(HOTFIX)
                    computer.breaks = list(breaks)
                    self.assertEqual(EXIT_ERROR, computer.update(at_start=at_start), computer.output)
                    self.assertEqual([STEP], computer.ran())
                    self.assertIn(META, computer.transaction()["message"])
                    self.assertEqual("failed", computer.transaction()["status"])
                    self.assertEqual(sorted(OLD), [path for path in sorted(OLD) if computer.exists(path)])
                    self.assertFalse(computer.done)
                    self.assertTrue(computer.begun)
                    self.assertEqual(set(TYPING), set(login_finds(computer.root)), "there is typing at the login")
                    # Without what made it fail, one start without a network ends it.
                    computer.breaks = []
                    if at_start:
                        self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
                        self.assert_done(computer)

    def test_dpkg_runs_once_in_a_repair(self) -> None:
        """Its script of every unconfigured package runs again: a driver that builds for minutes among them."""

        for configured in ("", "1"):
            with self.subTest(configured=configured):
                computer = self.installed_not_marked()
                computer.dpkg[COMMON] = ("iF ", VERSION)
                computer.configured = configured
                with computer.here(at_start=True):
                    computer.commands.clear()
                    computer.breaks = [f"in the configuration of {COMMON}"] * 9
                    handover_step._repair(True)
                self.assertEqual(1, len(computer.real("dpkg", "--configure")))
                # And not at all while another program is at work: its packages are not left behind, they are on the way.
                computer.busy = lambda: True
                with computer.here(at_start=True):
                    computer.commands.clear()
                    handover_step._repair(True)
                self.assertEqual([], computer.real("dpkg", "--configure"))

    def test_apt_fails_but_the_packages_are_whole(self) -> None:
        """apt-get ends with 100 as soon as any package of the computer is left unconfigured, somebody's driver too."""

        computer = self.prepared()
        real = computer.apt_get
        computer.apt_get = lambda args, named: (100, *real(args, named)[1:]) if computer.change(args) else \
            real(args, named)
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assert_done(computer)
        self.assertNotIn("did not finish", computer.log())      # and nothing was repaired

    def test_another_program_takes_over(self) -> None:
        """Somebody's apt starts between our look and our install: dpkg's work of now is not touched."""

        computer = self.prepared()
        computer.busy = lambda: computer.begun
        with mock.patch.object(unfinished, "repair", side_effect=AssertionError("the repair ran")), \
                mock.patch.object(unfinished, "put_back", side_effect=AssertionError("files put back")):
            self.assertEqual(EXIT_PENDING, computer.update())
        self.assertEqual("apt-busy", computer.transaction()["pending"][0]["reason"])
        computer = self.prepared()
        computer.busy = lambda: computer.begun
        with mock.patch.object(unfinished, "put_back", return_value=[]) as put_back:
            self.assertEqual(EXIT_PENDING, computer.update(at_start=True))
        # The login screen comes next: the input method's files are there, whoever works on dpkg's database.
        self.assertGreater(put_back.call_count, 0)
        self.assertTrue(computer.begun)

    def test_the_drive_fills_up_in_the_install(self) -> None:
        computer = self.prepared()
        with computer.here():
            handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[], without_meta=False)
        computer.breaks = [f"in the unpack of {BRANDING}"] * 3
        computer.shortages = [diskspace.Shortage("/", 300 * diskspace.MIB, 0)]
        self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
        self.assertEqual([{"id": STEP, "reason": "disk", "detail": "/ 300"}], computer.transaction()["pending"])
        self.assertTrue(computer.begun)

    def damaged(self, package: str) -> Computer:
        """A prepared computer with one downloaded file that has its size and no content, which apt does not notice."""

        computer = self.prepared()
        deb = computer.archives / apt.deb_file_name(package, OFFERED.get(package, CINNAMON_VERSION))
        deb.write_bytes(bytes(deb.stat().st_size))
        real = computer.unpack

        def unpack(name: str) -> None:
            file = computer.archives / apt.deb_file_name(name, computer.offered[name])
            if file.read_bytes() != (self.ppa / file.name).read_bytes():
                raise DpkgFailed(f"cannot access archive {file.name}: not a debian format archive")
            real(name)

        computer.unpack = unpack
        return computer

    def test_a_damaged_download_before_the_beginning(self) -> None:
        computer = self.damaged(BRANDING)
        self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
        self.assertEqual("not-downloaded", computer.transaction()["pending"][0]["reason"])
        self.assertFalse(computer.begun)
        self.assertEqual(EXIT_OK, computer.update(), computer.output)
        self.assert_done(computer)

    def test_a_damaged_download_in_the_repair(self) -> None:
        """The repair never deletes a .deb that dpkg cannot read, and apt keeps it for its size: after a repair that did
        not work, in the daytime and with a network, each file that is another than apt's lists say goes, or every check
        would fail alike."""

        def cut(damaged: str, without: str) -> Computer:
            """The handover was cut: everything is unpacked but one package, or Cinnamon's in its reinstall."""

            computer = self.damaged(damaged)
            with computer.here():
                handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[f"{CINNAMON}={CINNAMON_VERSION}"],
                               without_meta=False)
                for name in DEPENDS:
                    if name != without:
                        computer.unpack(name)
                if not without:
                    for name in DEPENDS:
                        computer.configure(name)
                    computer.dpkg[CINNAMON] = ("iHR", CINNAMON_VERSION)
            return computer

        def downloaded(computer: Computer) -> list[str]:
            return [point.split()[1] for point in computer.points if point.startswith("downloads")]

        # Without what prepare() noted, only apt's lists know the checksum.
        for damaged, without, notes in ((BRANDING, BRANDING, True), (CINNAMON, "", True), (CINNAMON, "", False)):
            with self.subTest(damaged=damaged, notes=notes, how="a check"):
                computer = cut(damaged, without)
                if not notes:
                    (computer.state / "handover.json").unlink()
                self.assertEqual(EXIT_OK, computer.update(), computer.output + computer.log())
                # Only the damaged one is fetched again: the others are what a start without a network has.
                self.assertEqual([apt.deb_file_name(damaged, computer.offered[damaged])], downloaded(computer))
                # And the repair runs again, with fresh files.
                self.assertEqual(2 if without else 0, len(computer.real("--fix-broken")), computer.log())
                self.assert_done(computer)
        for how in ("at a start", "no network", "apt works"):
            with self.subTest(how):
                computer = cut(BRANDING, BRANDING)
                computer.online = how != "no network"
                computer.busy = lambda: how == "apt works"
                with mock.patch.object(handover_step, "_forget_damaged_files",
                                       wraps=handover_step._forget_damaged_files) as forget:
                    self.assertEqual(EXIT_PENDING, computer.update(at_start=how == "at a start"), computer.output)
                self.assertEqual(how != "at a start", forget.called)
                self.assertEqual([], computer.real("show") if how != "at a start" else [])
                self.assertEqual([], computer.real("clean"))
                self.assertTrue(computer.begun)
                computer.online, computer.busy = True, lambda: False
                self.assertEqual(EXIT_OK, computer.update(), computer.output)
                self.assert_done(computer)

    def test_a_repair_that_fails_deletes_no_good_file(self) -> None:
        """A script fails for a reason that passes, there is a network, and the PPA does not answer: what is downloaded
        stays, so the next start finishes the handover without a network."""

        computer = self.prepared()
        computer.offered[OLD_SOURCE] = "1.0"
        for name in ("somebodys-own_1.0_all.deb", "not the name that apt gives a file.deb", f"{OLD_SOURCE}_1.0_all.deb"):
            # No source offers it, or not with a checksum: nobody can say what has to be in it.
            (computer.archives / name).write_bytes(b"a package that somebody downloaded")
        with computer.here():
            handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[f"{CINNAMON}={CINNAMON_VERSION}"],
                           without_meta=False)
            for name in (ARTWORK, COMMON):
                computer.unpack(name)
        computer.dpkg[BRANDING] = ("iHR", VERSION)
        there = sorted(path.name for path in computer.archives.iterdir())
        self.assertEqual(9, len(there))
        for _check in range(3):
            computer.breaks, computer.ppa_answers = [f"in the unpack of {BRANDING}"] * 9, False
            self.assertEqual(EXIT_ERROR, computer.update(), computer.output)
            self.assertEqual(there, sorted(path.name for path in computer.archives.iterdir()))
            self.assertTrue(computer.real("show"), "their checksums were compared")
        computer.breaks = []
        self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
        self.assert_done(computer)

    def test_a_reinstall_that_fails_is_one_line(self) -> None:
        computer = self.prepared()
        computer.breaks = [f"unpack {CINNAMON}"]
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assert_done(computer, reinstalled=False)
        self.assertEqual(1, len([line for line in computer.logged if CINNAMON in line and "again" in line]))

    def test_a_full_boot_partition_is_not_a_failure(self) -> None:
        computer = self.prepared()
        computer.fails["update-initramfs"] = (1, "update-initramfs: failed for /boot/initrd.img: No space left\n")
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assert_done(computer)

    def test_dconf_update_fails(self) -> None:
        """It runs again at the next start: the package's note stays, or a new one is made."""

        for made in (self.prepared, self.installed_not_marked):
            with self.subTest(made=made.__name__):
                computer = made()
                flag = computer.state / "dconf-update-pending"
                flag.unlink(missing_ok=True)
                computer.fails["dconf"] = (1, "error: cannot rename\n")
                self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
                self.assert_done(computer)
                self.assertTrue(flag.exists())

    def test_the_marks_need_room(self) -> None:
        computer = self.prepared()
        computer.fails["apt-mark"] = (100, "E: Write error - write (28: No space left on device)\n")
        self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
        self.assertEqual("disk", computer.transaction()["pending"][0]["reason"])
        self.assertRegex(computer.transaction()["pending"][0]["detail"], r"^/\S* 50$")


class ReinstallTests(StepTestCase):
    """A reinstall of Cinnamon's package that does not end well leaves more behind than its own files. How dpkg and apt
    answer here was measured with the real ones on Ubuntu 24.04, with two small packages."""

    def assert_not_done(self, computer: Computer, code: int, reason: str = "") -> None:
        self.assertEqual(code, computer.update(at_start=computer.at_start), computer.output + computer.log())
        transaction = computer.transaction()
        if code == EXIT_PENDING:
            self.assertEqual([(STEP, reason)], [(item["id"], item["reason"]) for item in transaction["pending"]])
        else:
            self.assertIn(reason, transaction["message"])
        self.assertFalse(computer.done, "no marker while a package is unfinished")
        self.assertFalse(computer.exists(accounts_file.ACCOUNTS))
        self.assertTrue(computer.begun)
        self.assertEqual([STEP], computer.ran(), "what comes after the step waits for its end")
        # One try and no more: a start goes on to the login screen. dpkg runs at most once in the repair at the beginning,
        # after the install and after the reinstall.
        self.assertLessEqual(len(computer.installs()), 2)
        self.assertLessEqual(len(computer.real("dpkg", "--configure")), 3)

    def half_installed(self, *, notes: bool = True) -> Computer:
        """Cut in the unpack of Cinnamon's package, and its file has gone from apt's folder."""

        computer = self.prepared()
        computer.migration(HOTFIX)
        computer.breaks = [f"in the unpack of {CINNAMON}"]
        computer.at_start = True
        # The file is there, so the next start can do it: this is an error, which counts as a try.
        self.assert_not_done(computer, EXIT_ERROR, f"{CINNAMON} iHR")
        self.assertTrue(computer.exists(OLD_PANEL))
        self.file(computer).unlink()
        if not notes:
            (computer.state / "handover.json").unlink()
        return computer

    def file(self, computer: Computer) -> Path:
        return computer.archives / apt.deb_file_name(CINNAMON, CINNAMON_VERSION)

    def test_a_reinstall_without_room(self) -> None:
        """dpkg puts Cinnamon's package back, and caramos-settings-cinnamon waits for its trigger. apt-get, with
        --fix-broken too, has nothing to do for that one: only `dpkg --configure -a` finishes it, also when it has run
        in this check before. Without it the old defaults stayed for good, and they beat the package's."""

        for at_start in (True, False):
            for configured in ("", "1"):
                with self.subTest(at_start=at_start, configured=configured):
                    computer = self.prepared()
                    computer.configured = configured
                    computer.breaks = [f"no room for {CINNAMON}"]
                    self.assertEqual(EXIT_OK, computer.update(at_start=at_start), computer.output)
                    self.assertEqual([], computer.breaks)
                    self.assert_done(computer, reinstalled=False)
                    self.assertEqual(1, len(computer.real("dpkg", "--configure")))

    def test_our_package_cannot_be_finished_now(self) -> None:
        full = [diskspace.Shortage("/", 300 * diskspace.MIB, 0)]
        for at_start in (True, False):
            for shortages, code, reason in (([], EXIT_ERROR, f"{SETTINGS} iF"), (full, EXIT_PENDING, "disk")):
                with self.subTest(at_start=at_start, reason=reason):
                    computer = self.prepared()
                    computer.migration(HOTFIX)
                    computer.at_start = at_start
                    computer.breaks = [f"no room for {CINNAMON}", f"in the trigger of {SETTINGS}"]
                    self.fill_up(computer, shortages)
                    self.assert_not_done(computer, code, reason)
                    self.assertTrue(computer.exists(OLD_PANEL))
                    computer.shortages = []
                    self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
                    self.assert_done(computer)
                    self.assertEqual([STEP, HOTFIX], computer.ran())

    def test_the_drive_is_full_to_the_end(self) -> None:
        """TC-HO-07b, seen on a machine: apt can no longer say what the packages take, and the handover ended as a
        failure without a word of the drive."""

        for at_start in (True, False):
            with self.subTest(at_start=at_start):
                computer = self.prepared()
                computer.breaks = [f"no room for {CINNAMON}", f"in the trigger of {SETTINGS}"]
                computer.at_start = at_start
                self.fill_up(computer, [], full="/ 1536")
                self.assert_not_done(computer, EXIT_PENDING, "disk")
                pending = computer.transaction()["pending"][0]
                self.assertEqual("/ 1536", pending["detail"])
                self.assertIn("about 1650 MB more free space", ui.result_texts(
                    PENDING, None, can_ask_for_help=True, reason=pending["reason"], detail=pending["detail"])[1])
                computer.full = ""
                self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
                self.assert_done(computer)

    @staticmethod
    def fill_up(computer: Computer, shortages: list[diskspace.Shortage], full: str = "") -> None:
        """The drive is full from the reinstall on; full: so full that apt answers nothing."""

        real = computer.unpack

        def unpack(name: str) -> None:
            if name == CINNAMON:
                computer.shortages, computer.full = list(shortages), full
                computer.unpack = real
            real(name)

        computer.unpack = unpack

    def test_our_package_waits_since_the_last_run(self) -> None:
        """It was left at "it" by a run that was cut, or by somebody's apt, and this check has run dpkg already."""

        for at_start in (True, False):
            with self.subTest(at_start=at_start):
                computer = self.installed_not_marked()
                computer.dpkg[SETTINGS] = ("it ", VERSION)
                computer.configured = "1"
                self.assertEqual(EXIT_OK, computer.update(at_start=at_start), computer.output)
                self.assert_done(computer)
                self.assertEqual(1, len(computer.real("dpkg", "--configure")))
                self.assertEqual([], [args for args in computer.installs() if "--reinstall" not in args])

    def test_half_installed_and_its_file_is_gone(self) -> None:
        """No start can finish it, and none may take long over it; the next check has a network."""

        for notes in (True, False):
            for how in ({}, {"manual": True}):
                with self.subTest(notes=notes, how=how):
                    computer = self.half_installed(notes=notes)
                    for _start in range(4):
                        computer.power_on()
                        computer.at_start = True
                        self.assert_not_done(computer, EXIT_PENDING, "not-downloaded")
                        self.assertIn(CINNAMON, computer.transaction()["pending"][0]["detail"])
                        self.assertLessEqual(len(computer.installs()), 1)
                        # dpkg has nothing to do for a package that has to be installed again.
                        self.assertEqual([], computer.real("dpkg", "--configure"))
                    computer.online = True
                    computer.sessions = ["lan"] if how else []
                    self.assertEqual(EXIT_OK, computer.update(**how), computer.output)
                    self.assert_done(computer)

    def test_our_package_waits_for_the_half_installed_one(self) -> None:
        """dpkg runs no trigger of a package while one that it depends on is half-installed. What is missing is the
        file, which the next check brings: not an error of our package."""

        computer = self.half_installed()
        computer.dpkg[SETTINGS] = ("it ", VERSION)
        real = computer.run_triggers

        def run_triggers() -> None:
            if computer.dpkg[CINNAMON][0] == "iHR":
                raise DpkgFailed(f"{SETTINGS}: dependency problems prevent processing triggers")
            real()

        computer.run_triggers = run_triggers
        for _start in range(2):
            computer.power_on()
            computer.at_start = True
            self.assert_not_done(computer, EXIT_PENDING, "not-downloaded")
        computer.online = True
        self.assertEqual(EXIT_OK, computer.update(), computer.output)
        self.assert_done(computer)

    def test_half_installed_and_a_desktop_is_open_at_every_check(self) -> None:
        """The check only prepares then (Task 3), so the preparation has to fetch that file again: else no start ever
        has it."""

        for applet in (EDITED, CLEAN):      # the cut came before or after this file
            with self.subTest(applet=applet):
                computer = self.half_installed()
                computer.write(APPLET, applet)
                computer.sessions = ["lan"]
                self.assertEqual(handover_download.Readiness(True), computer.prepare(), computer.log())
                self.assertTrue(self.file(computer).exists())
                self.assertEqual(EXIT_OK, computer.next_start(), computer.output + computer.log())
                self.assert_done(computer)

    def test_half_installed_and_that_version_is_not_offered_any_more(self) -> None:
        """apt installs no version that its lists do not name: the one that they offer goes in."""

        computer = self.half_installed()
        computer.offered[CINNAMON] = CINNAMON_NEXT
        computer.at_start = True
        self.assert_not_done(computer, EXIT_PENDING, "not-downloaded")
        self.assertEqual(EXIT_OK, computer.update(), computer.output)
        self.assertEqual(("ii ", CINNAMON_NEXT), computer.dpkg[CINNAMON])
        self.assertTrue(computer.done)
        self.assertEqual([], [path for path in OLD if computer.exists(path)])

    def test_half_installed_and_a_newer_version_is_offered_too(self) -> None:
        """Two sources, as Ubuntu's noble and noble-updates: a start finishes it with the version whose file it has."""

        computer = self.half_installed()
        shutil.copyfile(self.ppa / self.file(computer).name, self.file(computer))
        real = handover_download._candidates
        with mock.patch.object(handover_download, "_candidates", lambda names: {
                **real(names), **({CINNAMON: CINNAMON_NEXT} if CINNAMON in names else {})}):
            self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
        self.assert_done(computer)

    def test_half_installed_and_nothing_is_offered(self) -> None:
        """apt refuses everything now ("needs to be reinstalled, but I can't find an archive for it")."""

        computer = self.half_installed()
        del computer.offered[CINNAMON]
        for _check in range(3):
            computer.at_start = False
            self.assert_not_done(computer, EXIT_PENDING, "not-downloaded")
        computer.offered[CINNAMON] = CINNAMON_VERSION
        self.assertEqual(EXIT_OK, computer.update(), computer.output)
        self.assert_done(computer)

    def test_its_own_script_fails(self) -> None:
        """Everything was there, and dpkg says no: an error that is told, and no marker."""

        for at_start in (True, False):
            with self.subTest(at_start=at_start):
                computer = self.prepared()
                computer.migration(HOTFIX)
                computer.at_start = at_start
                for _run in range(2):
                    computer.breaks = [f"in the configuration of {CINNAMON}"] * 9
                    self.assert_not_done(computer, EXIT_ERROR, f"{CINNAMON} iF")
                computer.breaks = []
                self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
                self.assert_done(computer)

    def test_another_program_works_after_the_reinstall(self) -> None:
        for at_start in (True, False):
            with self.subTest(at_start=at_start):
                computer = self.prepared()
                computer.migration(HOTFIX)
                computer.at_start = at_start
                computer.breaks = [f"no room for {CINNAMON}"]
                computer.busy = lambda computer=computer: computer.dpkg.get(SETTINGS, ("", ""))[0] == "it "
                self.assert_not_done(computer, EXIT_PENDING, "apt-busy")
                self.assertEqual([], computer.real("dpkg", "--configure"))
                self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
                self.assert_done(computer)


class LanguageTests(StepTestCase):
    def test_commands_whose_words_are_read_answer_in_english(self) -> None:
        """CaramOS runs in Vietnamese, and LANGUAGE counts under LC_ALL=C.UTF-8 as well."""

        computer = self.prepared()
        computer.diversions = f"local diversion of /usr/share/other to /{OLD_ENTRY}\n"
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        seen = set()
        for args, environment in zip(computer.commands, computer.environments, strict=True):
            if args[:2] in (["apt-mark", "manual"], ["dpkg-divert", "--list"], ["dconf", "update"]):
                seen.add(args[0])
                with self.subTest(command=args[0]):
                    self.assertEqual("C.UTF-8", (environment or {}).get("LC_ALL"))
                    self.assertNotIn("LANGUAGE", environment or {"LANGUAGE": "of the computer"})
                    self.assertEqual(os.environ["PATH"], (environment or {}).get("PATH"))
        self.assertEqual({"apt-mark", "dpkg-divert", "dconf"}, seen)


class RecordTests(StepTestCase):
    def test_begun_is_written_first(self) -> None:
        for how in ({"at_start": True}, {"manual": True}):
            with self.subTest(how=how):
                computer = self.prepared()
                seen = []
                real = computer.unpack
                computer.unpack = lambda name: (seen.append(computer.begun), real(name))
                self.assertEqual(EXIT_OK, computer.update(**how), computer.output)
                self.assertEqual({True}, set(seen))
                self.assertFalse(computer.begun)

    def test_what_the_record_says(self) -> None:
        computer = self.prepared()
        computer.breaks = [f"in the configuration of {COMMON}"] * 5
        computer.update(at_start=True)
        record = json.loads((computer.state / "handover-begun").read_text(encoding="utf-8"))
        self.assertEqual({"schema": 1, "release": RELEASE, "from": INSTALLED, "asked": ASKED,
                          "reinstall": [f"{CINNAMON}={CINNAMON_VERSION}"], "without_meta": False}, record)
        # A record of the same release stays; one of another release, or without what is reinstalled now, does not.
        for other, kept in (({}, True), ({"release": "1.7.0.1"}, False), ({"reinstall": []}, False)):
            (computer.state / "handover-begun").write_text(json.dumps({**record, **other, "x": 1}))
            computer.breaks = [f"in the configuration of {COMMON}"] * 5
            computer.update(at_start=True)
            self.assertEqual(kept, "x" in json.loads((computer.state / "handover-begun").read_text(encoding="utf-8")))

    def test_the_plugin_of_xfce_is_in_the_record(self) -> None:
        """caramos-settings-xfce breaks an old one, so apt upgrades it in the same run. No package needs it: when apt
        takes it away after a cut, only the record knows that it was there."""

        for installs, asked in (({PLUGIN: "2.21.0", COMMON: VERSION}, [*ASKED, f"{PLUGIN}=2.21.0"]),
                                ({COMMON: VERSION}, ASKED)):
            computer = self.prepared()
            with self.subTest(asked=asked), computer.here():
                handover_step._begin(RELEASE, handover_step._Work(tuple(ASKED), (), installs, False), False)
                self.assertEqual(asked, handover.begun_record()["asked"])
                # The set is still the set: the record's names beside it are nobody's business there.
                self.assertEqual((tuple(ASKED), False), handover_step._recorded_set("cinnamon"))

    def test_the_plugin_that_was_there_comes_back(self) -> None:
        for name, version in ((PLUGIN, "2.21.0"), (handover.TRIM, "1.0.0")):
            self.comes_back(name, version)

    def comes_back(self, package: str, number: str) -> None:
        spec = f"{package}={number}"
        for name, there, asked, at_start, works, installs, ends in (
                ("it is there", True, [spec], True, True, 0, None),
                ("it was never there", False, [], True, True, 0, None),
                ("a start with its file", False, [spec], True, True, 1, None),
                ("a start without it", False, [spec], True, False, 1, "not-downloaded"),
                ("a day", False, [spec], False, True, 1, None),
                # Nothing needs it: a day on which it does not go in does not hold the handover for ever.
                ("a day on which it fails", False, [spec], False, False, 1, None)):
            computer = self.installed_not_marked()
            if there:
                computer.dpkg[package] = ("ii ", number)
            with self.subTest(name, package=package), computer.here(), \
                    mock.patch.object(handover_step, "_offered_version", lambda _name, version: version), \
                    mock.patch.object(handover_step, "install_packages", return_value=works) as install:
                handover.begin(RELEASE, asked=[*ASKED, *asked], reinstall=[], without_meta=False)
                reason = None
                try:
                    handover_step._bring_back(mock.Mock(), at_start)
                except MigrationPending as wait:
                    reason = wait.reason
                self.assertEqual(ends, reason)
                self.assertEqual(installs, install.call_count)
                if installs:
                    self.assertEqual([spec], install.call_args.args[0])
                    self.assertIs(at_start, install.call_args.kwargs["downloaded_only"])
                    self.assertTrue(install.call_args.kwargs["no_remove"])

    def test_a_cut_right_after_the_marker(self) -> None:
        computer = self.prepared()
        computer.update(at_start=True)
        computer = self.prepared()
        self.cut_at(computer, "after handover-done", at_start=True)
        self.assertTrue(computer.done)
        self.assertTrue(computer.begun)
        self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
        self.assertFalse(computer.begun)
        self.assertEqual([], [args for args in computer.commands if args[0].startswith("apt")])
        self.assert_done(computer)

    def test_the_note_of_a_repair_that_hung_goes_with_the_record(self) -> None:
        # Seen on a real machine (qa-runs/phase-4b-rest.md, N2): no start looks at it once the handover is done, so
        # nothing else would delete it.
        for by_hand in (False, True):
            with self.subTest(by_hand=by_hand):
                computer = self.prepared()
                self.cut_at(computer, "before handover-done", at_start=True)
                note = computer.state / "boot-repair-begun"
                note.write_text(json.dumps({"engine": auto_update.TOOL_VERSION}), encoding="utf-8")
                computer.dead = False
                self.assertEqual(EXIT_OK, computer.update(manual=True) if by_hand else computer.update(at_start=True),
                                 computer.output)
                self.assert_done(computer)
                self.assertFalse(note.exists())

    def cut_at(self, computer: Computer, point: str, **how: bool) -> None:
        real = computer.point

        def cut(name: str) -> None:
            real(name)
            if name == point:
                computer.dead = True
                raise PowerCut(name)

        computer.point = cut
        with self.assertRaises(PowerCut):
            computer.update(**how)
        computer.point = real

    def test_the_looks_mark_is_set_once(self) -> None:
        computer = self.prepared()
        mark = computer.state / "look-sources-changed"
        with mock.patch.object(accounts_file, "write", side_effect=NO_SPACE):
            mark.write_text("", encoding="utf-8")
            os.utime(mark, (1000, 1000))
            self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
            self.assertGreater(mark.stat().st_mtime, 1000)
            os.utime(mark, (mark.stat().st_mtime + 5,) * 2)
            before = mark.stat().st_mtime_ns
            self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
            self.assertEqual(before, mark.stat().st_mtime_ns)
            # Without the mark (somebody deleted it) it is made.
            mark.unlink()
            computer.update(at_start=True)
            self.assertTrue(mark.exists())

    def test_a_disk_that_fills_at_the_marker(self) -> None:
        for number in (errno.ENOSPC, errno.EDQUOT):
            for name in ("write", "write_done"):
                with self.subTest(number=number, name=name):
                    computer = self.prepared()
                    with mock.patch.object(accounts_file, name, side_effect=OSError(number, os.strerror(number))):
                        self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
                    pending = computer.transaction()["pending"]
                    self.assertEqual([(STEP, "disk")], [(item["id"], item["reason"]) for item in pending])
                    self.assertRegex(pending[0]["detail"], r"^/\S* 50$")
                    self.assertFalse(computer.done)
                    self.assertTrue(computer.begun)
                    self.assertEqual("pending", computer.transaction()["status"])
                    # With room it ends well by itself, at the next check or at the next start.
                    self.assertEqual(EXIT_OK, computer.update() if name == "write" else computer.next_start(),
                                     computer.output)
                    self.assert_done(computer)

    def test_a_restart_is_asked_for_when_the_marker_waits(self) -> None:
        """Somebody pressed "Cập nhật ngay" and works on: what is new shows after a restart, and that start writes the
        marker."""

        computer = self.prepared()
        computer.sessions = ["lan"]
        with mock.patch.object(accounts_file, "write_done", side_effect=NO_SPACE):
            self.assertEqual(EXIT_PENDING, computer.update(manual=True), computer.output)
        self.assertTrue((computer.run_folder / "reboot-required").exists())
        self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
        self.assert_done(computer)

    def test_the_automatic_update_finishes_it(self) -> None:
        """A wait or an error after the beginning, and the next check or the next start ends it by itself: nobody has
        to press anything."""

        def full(computer: Computer) -> object:
            return mock.patch.object(accounts_file, "write_done", side_effect=NO_SPACE)

        def worn_disk(computer: Computer) -> object:
            """`dconf update` fails, and so does the note that it has to run again."""

            computer.fails["dconf"] = (1, "Input/output error\n")
            return mock.patch.object(deferred, "DCONF_FLAG", computer.root / "etc/passwd/no-folder")

        for cause, first in ((full, EXIT_OK), (worn_disk, EXIT_ERROR)):
            for at_start in (False, True):
                with self.subTest(cause=cause.__name__, at_start=at_start):
                    computer = self.prepared()
                    with mock.patch.object(Computer, "patches", lambda this, real=Computer.patches, cause=cause: [
                            *real(this), cause(this)]):
                        self.assertEqual(first, computer.automatic(), computer.output + computer.log())
                    self.assertEqual(1, computer.runs)
                    self.assertIn("leftovers.remove", computer.calls)
                    self.assertTrue(computer.begun, computer.log())
                    self.assertFalse(computer.done)
                    computer.fails.clear()
                    if at_start:
                        computer.power_on()
                    self.assertEqual(EXIT_OK, computer.automatic(at_start=at_start), computer.output + computer.log())
                    self.assertEqual(2, computer.runs, computer.log())
                    self.assert_done(computer)
                    self.assertEqual([STEP], computer.ledger())
                    self.assertEqual(TARGET, computer.version)

    def test_a_disk_that_is_full_before_the_beginning(self) -> None:
        computer = self.prepared()
        computer.migration(HOTFIX)
        with mock.patch.object(handover, "replace_file", side_effect=NO_SPACE):
            self.assertEqual(EXIT_PENDING, computer.update(at_start=True), computer.output)
        self.assertEqual("disk", computer.transaction()["pending"][0]["reason"])
        self.assertFalse(computer.begun)
        self.assertEqual([STEP, HOTFIX], computer.ran(), "nothing has changed: the others run")

    def test_a_record_that_cannot_be_written(self) -> None:
        computer = self.prepared()
        with mock.patch.object(handover, "replace_file", side_effect=OSError(errno.EROFS, "Read-only file system")):
            self.assertEqual(EXIT_ERROR, computer.update(at_start=True), computer.output)
        self.assertIn(UNTOUCHED, computer.transaction()["message"])
        self.assertEqual([], computer.installs())


class ClockTests(StepTestCase):
    def ledger(self, computer: Computer, *times: str | None) -> None:
        computer.write("var/lib/caramos-ota/migrations.json", json.dumps({"schema": 1, "applied_migrations": [
            {"id": f"2026010100000{number}_x", "applied_at": when, "source": "x"}
            for number, when in enumerate(times)]}).encode())

    def marker(self, computer: Computer) -> tuple[datetime, float]:
        path = computer.root / "var/lib/caramos/handover-done"
        return datetime.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["at"]), path.stat().st_mtime

    def test_a_clock_that_runs_behind(self) -> None:
        """A computer whose clock battery is empty starts in an earlier year. A marker of then would make every home of
        a directory server look younger than the handover: its owner would get the new defaults over his own."""

        newest = datetime.now().astimezone() + timedelta(days=400)
        computer = self.prepared()
        self.ledger(computer, None, "2026-10-01T08:00:00+07:00", newest.isoformat(), "nonsense")
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        at, mtime = self.marker(computer)
        self.assertEqual(newest, at)
        self.assertAlmostEqual(newest.timestamp(), mtime, places=2)
        accounts = computer.root / accounts_file.ACCOUNTS
        self.assertAlmostEqual(newest.timestamp(), accounts.stat().st_mtime, places=2)
        self.assertEqual(newest.isoformat(), json.loads(accounts.read_text(encoding="utf-8"))["recorded_at"])
        self.assertEqual(1, len([line for line in computer.logged if "clock" in line]), computer.log())

    def test_a_right_clock(self) -> None:
        computer = self.prepared()
        self.ledger(computer, "2026-10-01T08:00:00+07:00", "2026-10-02T08:00:00")
        before = time.time()
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        at, mtime = self.marker(computer)
        self.assertTrue(before <= at.timestamp() <= time.time())
        self.assertAlmostEqual(at.timestamp(), mtime, places=2)
        self.assertFalse([line for line in computer.logged if "clock" in line])

    def test_a_clock_that_once_ran_ahead(self) -> None:
        """A migration of that day is dated years from now. As the date of the handover it would make every new account
        of a directory server an old one until then."""

        ahead = (datetime.now().astimezone() + timedelta(days=9000)).isoformat()
        computer = self.prepared()
        self.ledger(computer, "2026-10-01T08:00:00+07:00", ahead)
        before = time.time()
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assertTrue(before <= self.marker(computer)[0].timestamp() <= time.time())
        self.assertFalse([line for line in computer.logged if "clock" in line])
        # And the clock runs behind today: the newest of the others counts.
        newest = datetime.now().astimezone() + timedelta(days=400)
        computer = self.prepared()
        self.ledger(computer, ahead, newest.isoformat())
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assertEqual(newest, self.marker(computer)[0])

    def test_a_file_too_large_for_the_logins(self) -> None:
        computer = self.prepared()
        self.assertEqual(EXIT_OK, computer.update(at_start=True))
        self.assertFalse([line for line in computer.logged if "accounts.json" in line])
        computer = self.prepared()
        with mock.patch.object(handover_step, "ACCOUNTS_LIMIT", 100):
            self.assertEqual(EXIT_OK, computer.update(at_start=True))
        self.assertEqual(1, len([line for line in computer.logged if "accounts.json" in line]), computer.log())


class DiversionTests(StepTestCase):
    def test_a_local_diversion_is_told(self) -> None:
        computer = self.prepared()
        computer.diversions = f"diversion of /bin/sh to /bin/sh.distrib by dash\n" \
                              f"local diversion of /usr/share/other to /{OLD_ENTRY}\n"
        computer.owned = lambda: [f"local diversion from: /usr/share/other", f"local diversion to: /{OLD_ENTRY}"]
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assertTrue(computer.done)
        self.assertTrue(computer.exists(OLD_ENTRY))
        told = [line for line in computer.logged if "local diversion of" in line]
        self.assertEqual(1, len(told), computer.log())
        self.assertIn(f"/usr/share/other to /{OLD_ENTRY}", told[0])

    def test_nobody_asks_without_one(self) -> None:
        computer = self.prepared()
        self.assertEqual(EXIT_OK, computer.update(at_start=True))
        self.assertFalse([args for args in computer.commands if args[0] == "dpkg-divert"])


class NothingElseTests(StepTestCase):
    def test_nothing_written_in_homes(self) -> None:
        """TC-RUN-13: the homes of a school are on a server that may be read-only, slow or away."""

        for home in ("read-only", "away"):
            with self.subTest(home=home):
                computer = self.prepared()
                folder = computer.root / "home/lan"
                before = {str(path): path.lstat().st_mtime_ns for path in folder.rglob("*")}
                if home == "away":
                    shutil.rmtree(folder)
                    before = {}
                else:
                    for path in (folder / ".config/dconf", folder / ".config", folder):
                        path.chmod(0o555)
                try:
                    self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
                finally:
                    if home == "read-only":
                        for path in (folder, folder / ".config", folder / ".config/dconf"):
                            path.chmod(0o755)
                self.assert_done(computer)
                self.assertEqual(before, {str(path): path.lstat().st_mtime_ns for path in folder.rglob("*")})

    def test_dry_run_changes_nothing(self) -> None:
        for made in (self.computer, self.prepared, self.installed_not_marked):
            with self.subTest(made=made.__name__):
                computer = made()
                before = computer.files()
                computer.calls.clear()
                with computer.here():
                    handover_step.run(MigrationContext(dry_run=True), RELEASE)
                self.assertEqual(before, computer.files())
                self.assertEqual([], computer.calls)
                self.assertIn("[dry-run]", computer.output)


class CutTests(StepTestCase):
    """The power goes at every point, one after the other; what one start without a network makes of it."""

    def sweep(self, computer: Computer, **how: bool) -> None:
        whole = computer.copy(self.folder())
        self.assertEqual(EXIT_OK, whole.update(**how), whole.output)
        points = list(whole.points)
        begins = points.index("before begin") if "before begin" in points else -2
        self.assertGreater(len(points), 40, points)
        cuts = 0
        for number, name in enumerate(points, start=1):
            with self.subTest(number=number, name=name):
                other = computer.copy(self.folder())
                other.cut = number
                with self.assertRaises(PowerCut):
                    other.update(**how)
                self.assertEqual(name, other.points[-1])
                self.assertEqual(set(), other.unneeded(), "apt autoremove would take them")
                cuts += 1
                begun = other.begun or number > begins + 2
                other.power_on()
                typing = login_finds(other.root)
                self.assertEqual(set(TYPING), set(typing), "there is typing at the login, whatever comes next")
                self.assertEqual(set(), other.unneeded(), "apt autoremove would take them")
                code = other.next_start()
                if not begun:
                    # Cut in the download or before the record: a start has nothing to install, the next check has.
                    self.assertIn(code, (EXIT_OK, EXIT_PENDING), other.output)
                    if code == EXIT_PENDING:
                        other.online = True
                        code = other.update()
                self.assertEqual(EXIT_OK, code, other.output + other.log())
                self.assert_done(other)
                self.assertEqual([STEP], other.ledger())
                shutil.rmtree(other.folder)
        self.assertEqual(len(points), cuts)

    def test_a_cut_at_every_point_of_a_start(self) -> None:
        self.sweep(self.prepared(), at_start=True)

    def test_a_cut_at_every_point_of_a_manual_run(self) -> None:
        computer = self.computer()
        computer.sessions = ["lan"]
        self.sweep(computer, manual=True)

    def cut_at(self, computer: Computer, point: str) -> None:
        """This computer lost its power at that point of the update of a start."""

        whole = computer.copy(self.folder())
        whole.update(at_start=True)
        computer.cut = whole.points.index(point) + 1
        with self.assertRaises(PowerCut):
            computer.update(at_start=True)
        self.assertEqual(point, computer.points[-1])

    def test_a_cut_at_every_point_of_the_second_try(self) -> None:
        """The first try was cut between the unpack of two packages, and the repair of the next start as well."""

        computer = self.prepared()
        self.cut_at(computer, f"unpack {BRANDING}")
        computer.dead, computer.cut = False, None
        self.sweep(computer, at_start=True)

    def test_a_cut_in_a_reinstall_whose_notes_are_gone(self) -> None:
        """Cinnamon's package is half unpacked, and handover.json with its list is not there or for another set: the
        record says which packages were being installed again, dpkg at which version."""

        for state in ("in the unpack of", "configure", "in the configuration of"):
            with self.subTest(state=state):
                computer = self.prepared()
                self.cut_at(computer, f"{state} {CINNAMON}")
                (computer.state / "handover.json").unlink()
                self.assertEqual(EXIT_OK, computer.next_start(), computer.output)
                self.assert_done(computer)
        # A record that names what is whole, or no package at all, reinstalls nothing.
        computer = self.installed_not_marked()
        (computer.state / "handover.json").unlink()
        with computer.here():
            handover.begin(RELEASE, asked=[f"{META}={VERSION}"], reinstall=[f"{CINNAMON}=1", "--purge=1", 7],
                           without_meta=False)
        self.assertEqual(EXIT_OK, computer.update(at_start=True), computer.output)
        self.assertEqual([], computer.installs())


if __name__ == "__main__":
    unittest.main()
