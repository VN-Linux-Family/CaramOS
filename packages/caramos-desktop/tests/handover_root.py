"""A CaramOS 1.x computer for the real apt-get and dpkg, without root, and the handover to the packages on it
(caramos_ota_update.handover_step; design 4.5; plan-phase-4b, Task 13; the cases: test_handover_apt.py).

HandoverRoot is an AptRoot (apt_root.py) that holds what a 1.5.4 ISO (or 1.6.0's) installs, out of
tools/build/adoption/iso-seeds: every file of CaramOS and every file that its migrations read, and in dpkg's database
every package of the ISO at its version. The packages that the tests install again, hold or remove are real .debs, made
here at the same versions (standins()): those of Mint that CaramOS patches with Mint's own files (realfiles.py). The
computer's own /etc/apt is what the ISO has, and what the handover's questions read; apt here gets its settings and
sources from the folder with the commands, next to the root. CaramOS's packages keep the source of Lotus and of the PPA,
which no apt reads here.

run() runs a piece of caramos-ota on it in a process of its own, with the paths of caramos-ota pointed into the root,
in the computer's language (Vietnamese), and can cut it like a power cut: the process and its apt-get and dpkg die at
once and nothing of theirs goes on. A Cut names the place: the n-th rename of the n-th dpkg call (strace kills dpkg
there), the n-th command of the packages' scripts (fakepkg.failpoints), or a function of the step.

Nothing here starts a service, an initramfs or a desktop: those commands are stand-ins that write down their words.
"""

from __future__ import annotations

import contextlib
import dataclasses
import errno
import functools
import hashlib
import json
import multiprocessing
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import traceback
from collections.abc import Callable, Iterable
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import harness
import realfiles
from apt_root import NOWHERE, OTA, PPA_PATH, SET, WRAPPERS, AptRoot, Packages, Repo, run, version
from fakepkg import failpoints, make_deb, write_files

REPOSITORY = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPOSITORY / "tools/build/adoption"))

import seed_pack  # noqa: E402 (tools/build/adoption is on no path by itself)

SEEDS = REPOSITORY / "tools/build/adoption/iso-seeds.tar.xz"
MINT_PATH = "packages.linuxmint.com"
EDITIONS = ("cinnamon", "xfce")
ARTWORK, ARTWORK_VERSION = "caramos-artwork", "0.1"
BRANDING, COMMON = "caramos-branding", "caramos-settings-common"
# caramos-settings-xfce breaks an older one, so apt upgrades it in the same run: a release has it on the PPA and in the
# list of caramos-ota.
PLUGIN = "xfce4-caramos-plugin"
TRIM, TRIM_VERSION = "caramos-gtk-trim", "1.0.0"
PLUGIN_VERSION = re.match(r"\S+ \((\S+)\)", (REPOSITORY / f"packages/{PLUGIN}/debian/changelog").read_text(
    encoding="utf-8"))[1]
# Its Depends as shlibs wrote them for 2.22.0 (built in ubuntu:24.04; libxfce4util7 is new in it): a library that the
# ISO has in an older version would come along in the handover, and test_a_1_5_4_computer would name it.
PLUGIN_DEPENDS = (
    "libatk1.0-0t64 (>= 1.12.4), libc6 (>= 2.38), libcairo2 (>= 1.10.0), libgarcon-1-0 (>= 0.6.2), "
    "libgdk-pixbuf-2.0-0 (>= 2.31.1), libglib2.0-0t64 (>= 2.79.0), libgtk-3-0t64 (>= 3.21.6), "
    "libjson-glib-1.0-0 (>= 1.5.2), libnm0 (>= 1.24.0), libpango-1.0-0 (>= 1.14.0), "
    "libpulse-mainloop-glib0 (>= 0.99.1), libpulse0 (>= 0.99.1), libwnck-3-0 (>= 43.0), libx11-6 (>= 2:1.2.99.901), "
    "libxfce4panel-2.0-4 (>= 4.17.2), libxfce4util7 (>= 4.17.1), libxfconf-0-3 (>= 4.6.0), libxi6 (>= 2:1.2.99.4), "
    "libxrandr2 (>= 2:1.2.99.2), "
    "caramos-ota, xfce4-panel")
RELEASE = "1.7.0.2"      # HANDOVER_RELEASE of the step here; apt_root.version(2) is its packages'
VERSION = version(2)
FROM, LATER = "1.5.4", "1.6.0"      # the ISOs: every case starts from the first one, a few from the other
STEP = "20270105100000_hand_over_to_packages"
OTHER_STEP = "20270104100000_before"
FCITX_NEWER = "5.1.7-1build3+caramos2"
CINNAMON_NEWER = "6.6.5+zena"
# What an interrupted adoption must never take away from the login screen (Task 4: test_unfinished.TYPING).
TYPING = ("etc/profile.d/caramos-fcitx5.sh", "etc/xdg/autostart/org.fcitx.Fcitx5.desktop",
          "etc/xdg/autostart/caramos-fcitx5-lotus-enable.desktop", "etc/dconf/profile/user",
          "etc/apt/sources.list.d/fcitx5-lotus.list")

CINNAMON = "cinnamon-common"
CALENDAR = "/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js"

DISTRIB = ".distrib"
LARGE, LARGE_BYTES = "/usr/share/cinnamon/zz-large-test-file", 4 << 20

STATE = "var/lib/caramos-ota"
BEGUN, DONE = f"{STATE}/handover-begun", "var/lib/caramos/handover-done"
ARCHIVES = "var/cache/apt/archives"

# The packages of the ISO that are real .debs here: those whose files CaramOS patches, and those of the holds and of
# the removals. name -> Depends, as Linux Mint 22.3 has them where the tests need it.
STANDINS = {
    "cinnamon": {
        "cinnamon-common": "", "nemo-data": "", "mintreport": "", "mint-artwork": "",
        "bulky": "", "gnome-calendar": "",
        "mint-meta-core": "mintreport, mint-artwork",
        "mint-meta-cinnamon": "mint-meta-core, cinnamon, nemo, bulky",
    },
    "xfce": {
        "nemo-data": "", "mintreport": "", "mint-artwork": "", "xfce4-panel": "", "gvfs-backends": "",
        "xfce4-whiskermenu-plugin": "xfce4-panel", "xfce4-docklike-plugin": "xfce4-panel",
        "gnome-calendar": "",
        "mint-meta-core": "mintreport, mint-artwork",
        "mint-meta-xfce": "mint-meta-core, xfce4-panel, xfce4-whiskermenu-plugin",
    },
}


def settings(edition: str) -> str:
    return f"caramos-settings-{edition}"


def meta(edition: str) -> str:
    return f"caramos-desktop-{edition}"


def parts(edition: str) -> tuple[str, ...]:
    """The packages of the handover without the metapackage, and what comes along: caramos-artwork, and for Xfce the
    panel's plugin and caramos-gtk-trim, which is new on that ISO."""

    return (ARTWORK, *((PLUGIN, TRIM) if edition == "xfce" else ()), COMMON, BRANDING, settings(edition))


def version_of(name: str) -> str:
    return {ARTWORK: ARTWORK_VERSION, PLUGIN: PLUGIN_VERSION, TRIM: TRIM_VERSION}.get(name, VERSION)


@functools.lru_cache(maxsize=1)
def seeds() -> dict[str, seed_pack.Seed]:
    return seed_pack.load(SEEDS)


# The packages ----------------------------------------------------------------------------------------------------


class HandoverPackages(Packages):
    """apt_root's packages with every source in place, caramos-artwork (a small one: the real package has 46,000
    files) and the stand-ins for Mint's packages."""

    left_out: dict[str, str] = {}

    @staticmethod
    def ppa_list(release: int) -> str:
        listed = json.loads(Packages.ppa_list(release))
        listed["packages"] |= {ARTWORK: ARTWORK_VERSION, "fcitx5": FCITX_NEWER, "libfcitx5core7": FCITX_NEWER,
                               "xfce4-docklike-plugin": "0.4.2-0caramos2", PLUGIN: PLUGIN_VERSION, TRIM: TRIM_VERSION}
        return json.dumps(listed, indent=1) + "\n"

    def adjust(self, name: str, tree: Path) -> None:
        """CaramOS 1.5.4's calendar.js is not in the repository (its licence): the packages know the stand-in for it
        (calendar()) as they know the real one, by the checksum of the file and by that of its marked lines."""

        if name == COMMON:
            table = tree / "usr/share/caramos/adoption/known-checksums.tsv"
            row = f"{CALENDAR}\t{hashlib.sha256(calendar()).hexdigest()}\tiso:{FROM}-cinnamon\n"
        elif name == settings("cinnamon"):
            table = next((tree / "usr/share/caramos/patches" / name).rglob("calendar.js.1x-blocks"))
            row = f"{realfiles.STAND_IN_SHA256}  a stand-in\n"
        else:
            return
        with table.open("a", encoding="utf-8") as file:
            file.write(row)
        self._sums(tree)

    def artwork(self) -> Path:
        files = {f"usr/share/icons/CaramOS-test/{number}.svg": f"<svg>{number}</svg>\n" for number in range(24)}
        return self.standin(ARTWORK, ARTWORK_VERSION, files)

    def plugin(self) -> Path:
        """The real one is compiled: this one has the files that the ISO of 1.6.0 has of it, and its Depends."""

        files = {path: (iso("xfce", LATER) / path.lstrip("/")).read_bytes()
                 for path, entry in seeds()[f"{LATER}-xfce"].files.items() if entry["owner"] == PLUGIN}
        assert files
        return self.standin(PLUGIN, PLUGIN_VERSION, files, PLUGIN_DEPENDS)

    def trim(self) -> Path:
        """The real one is compiled too: this one has the script that the session reads."""

        script = REPOSITORY / f"packages/{TRIM}/data/91caramos-trim"
        return self.standin(TRIM, TRIM_VERSION, {"etc/X11/Xsession.d/91caramos-trim": script.read_bytes()})

    def standin(self, name: str, number: str, files: dict[str, object], depends: str = "") -> Path:
        key = ("standin", name, number, depends, *sorted(files))
        if key not in self.made:
            folder = self.folder / f"standin{len(self.made)}"
            folder.mkdir()
            deb = make_deb(folder, name, files, version=number, depends=depends)
            self.made[key] = deb.rename(folder / f"{name}_{number}_all.deb")
            shutil.rmtree(folder / f"{name}_{number}-tree")
        return self.made[key]

    def points(self, name: str) -> Path:
        """The real package of release 2 with failure points in its scripts (Cut.script)."""

        key = ("points", name)
        if key not in self.made:
            folder = self.folder / "points"
            folder.mkdir(exist_ok=True)
            deb = self.caramos(name, 2)
            self.made[key] = failpoints(deb, folder).rename(folder / deb.name)
        return self.made[key]


def calendar() -> bytes:
    """What stands for the calendar.js that CaramOS 1.5.4 wrote."""

    return realfiles.with_blocks(next(item for item in realfiles.PRISTINE if item.path == CALENDAR).file.read_bytes())


def mint_files(edition: str, package: str) -> dict[str, object]:
    """The files of a package as Mint ships them: those that CaramOS patches out of realfiles, the others out of the
    ISO (unchanged there), a line that names it for one that the ISO has in another form only."""

    seed = seeds()[f"{FROM}-{edition}"]
    unchanged = {item.path: item.file.read_bytes() for item in (*realfiles.PRISTINE, *realfiles.PRISTINE_XFCE)
                 if item.package == package}
    files: dict[str, object] = {}
    for path, entry in seed.files.items():
        if entry["owner"] != package:
            continue
        content = (iso(edition) / path.lstrip("/")).read_bytes()
        if hashlib.md5(content).hexdigest() != entry["recorded_md5"]:
            content = f"{package}: a file of Mint that the test does not have\n".encode()
        path = path.removesuffix(DISTRIB)
        files[path] = (unchanged.pop(path, content), int(str(entry["mode"]), 8))
    if package == CINNAMON:      # what a drive that is nearly full has no room for (Day.full_for)
        files[LARGE] = b"\0" * LARGE_BYTES
    return {**files, **unchanged}


ISO_FOLDER: Path | None = None


def iso(edition: str, release: str = FROM) -> Path:
    """The files of an ISO, unpacked once (World makes the folder)."""

    assert ISO_FOLDER is not None
    folder = ISO_FOLDER / f"{release}-{edition}"
    if not folder.exists():
        folder.mkdir(parents=True)
        without = seed_pack.unpack(SEEDS, f"{release}-{edition}", folder)
        # Pictures and what has no licence have only their checksum in the pack. For the packages' question whether a
        # file is CaramOS's own such a file is one that somebody changed, which it is not: so under /etc none stays.
        for path in without:
            if path.startswith("/etc/"):
                (folder / path.lstrip("/")).unlink()
        if CALENDAR in without:
            (folder / CALENDAR.lstrip("/")).write_bytes(calendar())
    return folder


# The commands ----------------------------------------------------------------------------------------------------

# dpkg of AptRoot; QA_DISK_FULL only for the calls with QA_DISK_FULL_FOR in their words; QA_NO_LINKS: the files that
# get no second name, as on a FAT file system. And the power cut: QA_CUT is "record" (write down the renames of every
# call that changes something, in <folder of the commands>/renames.<call>), "<call>:<n>" (dpkg dies before the n-th
# rename of that call) or "script" (a script kills dpkg, QA_KILL_AT). When dpkg was killed, caramos-ota and the apt-get
# that called it die as well; only fakeroot's shell goes on, to end its own daemon.
DPKG = """#!/bin/sh
if [ -z "${{FAKEROOTKEY:-}}" ]; then {under_fakeroot} "$0" "$@"; fi
case "${{QA_DISK_FULL:-}}:$*" in
    :*) ;;
    *"${{QA_DISK_FULL_FOR:-}}"*) trap '' XFSZ; ulimit -f "$QA_DISK_FULL" ;;
esac
changes=
for word in "$@"; do
    case "$word" in --unpack | --configure | --install | --remove | --purge | --triggers-only) changes=yes ;; esac
done
set -- --root={root} --admindir={root}/var/lib/dpkg --force-not-root --force-script-chrootless \\
    --log={root}/var/log/dpkg.log --path-include='*' "$@"
if [ -n "$changes" ] && [ -n "${{QA_NO_LINKS:-}}" ]; then
    set -- /usr/bin/dpkg "$@"
    for file in $QA_NO_LINKS; do set -- -P "$file" "$@"; done
    exec strace -qq -o /dev/null -e trace=link,linkat -e inject=link,linkat:error=EPERM "$@"
fi
if [ -z "$changes" ] || [ -z "${{QA_CUT:-}}" ]; then exec /usr/bin/dpkg "$@"; fi
call=0
if [ -e {bin}/calls ]; then read -r call < {bin}/calls; fi
call=$((call + 1))
echo "$call" > {bin}/calls
status=0
case "$QA_CUT" in
    record) echo "$call $*" >> {bin}/dpkg-calls
        strace -qq -o {bin}/renames.$call -e trace=rename /usr/bin/dpkg "$@" || status=$? ;;
    "$call":*) strace -qq -o /dev/null -e trace=rename -e "inject=rename:signal=SIGKILL:when=${{QA_CUT#*:}}" \\
        /usr/bin/dpkg "$@" || status=$? ;;
    *) /usr/bin/dpkg "$@" || status=$? ;;
esac
if [ "$status" = 137 ]; then
    kill -9 "$QA_ENGINE"
    read -r parent < "/proc/$PPID/comm"
    if [ "$parent" = apt-get ]; then kill -9 "$PPID"; fi
fi
exit "$status"
"""

# dpkg-divert answers in the computer's language (the words of dpkg's own vi.po; the .mo files are not on every
# machine that runs the tests).
DIVERT = """#!/bin/sh
language=${{LC_ALL:-${{LC_MESSAGES:-${{LANG:-C}}}}}}
case "$language" in C | C.* | POSIX) ;; *) language=${{LANGUAGE:-$language}} ;; esac
case "$language $*" in
    vi*--list*)
        /usr/bin/dpkg-divert --root={root} --admindir={root}/var/lib/dpkg "$@" |
            sed -E -e 's/^local diversion of (.*) to (.*)$/\\1 bị làm trệch nội bộ tới \\2/' \\
                -e 's/^diversion of (.*) to (.*) by (.*)$/\\1 bị \\3 làm trệch tới \\2/' ;;
    *) exec /usr/bin/dpkg-divert --root={root} --admindir={root}/var/lib/dpkg "$@" ;;
esac
"""

DCONF = """#!/bin/sh
echo "dconf $*" >> {bin}/ran
[ "$*" = update ] || exit 1
exec env DBUS_SYSTEM_BUS_ADDRESS=unix:path=/nonexistent /usr/bin/dconf update {root}/etc/dconf/db
"""

DCONF_REAL = """#!/bin/sh
exec env DBUS_SESSION_BUS_ADDRESS=unix:path=/nonexistent /usr/bin/dconf "$@"
"""

# These do nothing here but write down that they were called.
STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> {bin}/ran
"""
STUBS = ("systemctl", "update-initramfs", "glib-compile-schemas", "loginctl", "plymouth", "logger", "nm-online")

# apt's sources and settings of the test, after those of AptRoot. The proxy of 127.0.0.1 is the network of the computer.
CONF = """Dir::Etc::sourcelist "{bin}/sources.list";
Dir::Etc::sourceparts "/dev/null";
Acquire::http::Proxy::127.0.0.1 "{proxy}";
"""


@dataclasses.dataclass(frozen=True)
class Cut:
    """Where the power goes: Cut.dpkg, Cut.script or Cut.step."""

    label: str
    environment: tuple[tuple[str, str], ...] = ()
    function: tuple[str, str, int] | None = None    # module, name, before its n-th call

    @classmethod
    def dpkg(cls, label: str, call: int, number: int) -> Cut:
        return cls(label, (("QA_CUT", f"{call}:{number}"),))

    @classmethod
    def script(cls, label: str, number: int) -> Cut:
        return cls(label, (("QA_CUT", "script"), ("QA_KILL_AT", str(number))))

    @classmethod
    def step(cls, label: str, module: str, name: str, number: int = 1) -> Cut:
        return cls(label, function=(module, name, number))


RECORD = Cut("a record of every place", (("QA_CUT", "record"), ("QA_KILL_AT", "0")))


@dataclasses.dataclass
class Ran:
    """What became of a piece of caramos-ota: its exit code, or minus the signal; what its function returned; and
    what it, apt and dpkg printed and logged."""

    code: int
    value: object
    text: str

    @property
    def end(self) -> str:
        """The last lines, for the message of a test."""

        lines = [line for line in self.text.splitlines()
                 if not re.search(r"\] Running: |leftovers: (removed|kept) ", line)]
        return "\n".join([f"exit code {self.code}, answer {self.value}", *lines[-60:]])


@dataclasses.dataclass(frozen=True)
class Day:
    """What caramos-ota finds around it. free: MiB free on every drive; no_space: apt-mark cannot write; full: dpkg can
    write no file above that many blocks (apt_root.DISK_FULL), full_for: only in the calls that name this file;
    no_links: /boot is a FAT file system, on which a file has one name only; boot_looks_writable: /boot became read-only
    after the last question about it; enabled: automatic updates."""

    network: bool = True
    sessions: tuple[str, ...] = ()
    battery: int = 100
    free: int = 100_000
    full: str = ""
    full_for: str = ""
    no_links: bool = False
    no_space: bool = False
    enabled: bool = True
    boot_looks_writable: bool = False


class HandoverRoot(AptRoot):
    """The computer at `base`; its commands, apt's settings and its sources in `base`-bin."""

    wrappers = {**WRAPPERS, "dpkg": DPKG, "dpkg-divert": DIVERT, "dconf": DCONF, "dconf-real": DCONF_REAL,
                **{name: STUB for name in STUBS}}
    edition, release = "cinnamon", FROM
    migrations: Path

    @property
    def conf(self) -> Path:
        return self.bin / "apt.conf"

    @property
    def source_list(self) -> Path:
        return self.bin / "sources.list"

    def _commands(self) -> None:
        super()._commands()
        self.own_conf = self.conf.read_text(encoding="utf-8")
        self.network(True)
        # apt-mark on a full drive, in the computer's language (glibc's own words).
        marker = self.bin / "apt-mark"
        marker.write_text(marker.read_text(encoding="utf-8").replace("#!/bin/sh\n", """#!/bin/sh
if [ -n "${QA_NO_SPACE:-}" ] && [ "$1" = manual ]; then
    case "${LC_ALL:-${LANG:-C}}" in
        vi*) echo "E: Lỗi ghi - write (28: Không có đủ chỗ trống trên thiết bị)" >&2 ;;
        *) echo "E: Write error - write (28: No space left on device)" >&2 ;;
    esac
    exit 100
fi
""", 1), encoding="utf-8")

    def network(self, there: bool) -> None:
        """Whether apt reaches the repositories of the test; it never reaches another."""

        self.conf.write_text(self.own_conf + CONF.format(bin=self.bin, proxy="DIRECT" if there else NOWHERE),
                             encoding="utf-8")

    def copy(self, base: Path) -> HandoverRoot:
        root = super().copy(base)
        root.edition, root.release, root.migrations = self.edition, self.release, self.migrations
        shutil.copy(self.source_list, root.source_list)
        return root

    def remove(self) -> None:
        for folder in (self.base, self.bin):
            for path in (folder, *folder.rglob("*")):   # a folder that a test made read-only
                if path.is_dir() and not path.is_symlink() and not os.access(path, os.W_OK | os.X_OK):
                    path.chmod(0o755)
            shutil.rmtree(folder)

    # --- what is there -------------------------------------------------------------------------------------------

    def path(self, relative: str, *more: str) -> Path:
        return Path(self.base, relative.lstrip("/"), *more)

    def read(self, relative: str) -> str:
        return self.path(relative).read_text(encoding="utf-8")

    def there(self, relative: str) -> bool:
        return os.path.lexists(self.path(relative))

    @property
    def done(self) -> bool:
        return self.there(DONE)

    def failures(self) -> list[str]:
        """What tells the person at the login, or the statistics, that an update failed. Not boot-update-gave-up: it
        stays after three starts, names that one update, and says nothing once the update is in."""

        def read(name: str) -> dict[str, object]:
            path = self.path(STATE, name)
            return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

        last = read("state.json").get("auto_update") or {}
        found = [f"state.json: {last}"] if last.get("outcome") == "failed" or last.get("failed") else []
        if read("auto-update.json").get("outcome") == "failed":
            found.append("auto-update.json says that the update failed")
        return found

    @property
    def missing_at_login(self) -> list[str]:
        """The files of the input method that were not there after the repair of the last start, should its update
        never end."""

        return (self.bin / "missing-at-login").read_text(encoding="utf-8").splitlines()

    @property
    def autoremove(self) -> list[str]:
        """What `apt autoremove` would have taken of CaramOS's packages after the repair of the last start, while the
        handover was not ended."""

        return (self.bin / "autoremove").read_text(encoding="utf-8").splitlines()

    @property
    def ran(self) -> list[str]:
        file = self.bin / "ran"
        return file.read_text(encoding="utf-8").splitlines() if file.exists() else []

    def whole(self, *, without_meta: bool = False) -> bool:
        names = [*parts(self.edition), *([] if without_meta else [meta(self.edition)])]
        states = self.states()
        return all(states.get(name, ("",))[0][1:] == "i" for name in names)

    def defaults(self) -> list[str]:
        """What the compiled database of the system's defaults holds."""

        profile = self.bin / "profile"
        profile.write_text(f"file-db:{self.path('etc/dconf/db/local')}\n", encoding="utf-8")
        return self.command("dconf-real", "dump", "/", DCONF_PROFILE=str(profile)).stdout.splitlines()

    def divert(self, path: str) -> None:
        """As the migrations of 1.x did."""

        self.command("dpkg-divert", "--local", "--rename", "--divert", f"{path}{DISTRIB}", "--add", path)

    def diversions(self) -> list[str]:
        return sorted(self.command("dpkg-divert", "--list").stdout.splitlines())

    # --- what runs on it -----------------------------------------------------------------------------------------

    def environment_of(self, day: Day, cut: Cut | None) -> dict[str, str]:
        environment = {**self.environment, "LANG": "vi_VN.UTF-8", "LANGUAGE": "vi_VN:vi", "QA_DISK_FULL": day.full,
                       "QA_DISK_FULL_FOR": day.full_for,
                       "QA_POINTS": str(self.bin / "points"), "CARAMOS_OTA_DESKTOP": self.edition,
                       "QA_NO_SPACE": "1" if day.no_space else ""}
        del environment["LC_ALL"]
        if day.no_links:
            environment["QA_NO_LINKS"] = " ".join(str(path) for path in self.path("boot").rglob("*") if path.is_file())
        if (locale := self.bin.parent / "locale").is_dir():
            environment["LOCPATH"] = str(locale)
        return environment | dict(cut.environment if cut else ())

    def run(self, work: Callable[[], object], day: Day = Day(), *, cut: Cut | None = None) -> Ran:
        """work() in a process of its own, as caramos-ota on this computer on such a day. Returns when it, its apt-get
        and its dpkg have ended."""

        self.network(day.network)
        for path in (self.bin / "calls", self.bin / "answer", self.bin / "points", *self.bin.glob("renames.*")):
            path.unlink(missing_ok=True)
        (self.base / "tmp/caramos-qa-count").unlink(missing_ok=True)
        log = self.bin / "ota.log"
        log.write_text("", encoding="utf-8")
        sys.stdout.flush()
        sys.stderr.flush()
        reader, writer = os.pipe()
        child = os.fork()
        if child == 0:
            code = 99
            try:
                os.close(reader)
                self._become(writer, day, cut, log)
                value = work()
                (self.bin / "answer").write_text(json.dumps(value, default=str), encoding="utf-8")
                code = 0
            except SystemExit as error:
                code = error.code if isinstance(error.code, int) else 98
            except BaseException:  # noqa: BLE001 - the parent reads it
                traceback.print_exc()
            finally:
                with contextlib.suppress(Exception):
                    sys.stdout.flush()
                    sys.stderr.flush()
                os._exit(code)
        os.close(writer)
        # Until everything that got this pipe has ended: a dpkg that is cut leaves a fakeroot behind for a moment.
        with open(reader, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        code = os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])
        answer = self.bin / "answer"
        value = json.loads(answer.read_text(encoding="utf-8")) if answer.exists() else None
        self.network(True)
        return Ran(code, value, text + log.read_text(encoding="utf-8", errors="replace"))

    def _become(self, writer: int, day: Day, cut: Cut | None, log: Path) -> None:
        """In the new process: it is caramos-ota on this computer from now on, and never comes back."""

        os.setsid()
        harness.few_file_descriptors()
        nothing = os.open(os.devnull, os.O_RDONLY)
        os.dup2(nothing, 0)
        for number in (1, 2):
            os.dup2(writer, number)
        os.close(writer)
        sys.stdout = open(1, "w", encoding="utf-8", closefd=False, buffering=1)
        sys.stderr = open(2, "w", encoding="utf-8", closefd=False, buffering=1)
        os.environ.clear()
        os.environ.update(self.environment_of(day, cut), QA_ENGINE=str(os.getpid()))
        tempfile.tempdir = None
        for target, name, value in self._patches(day, log):
            setattr(target, name, value)
        if day.no_links:
            os.link = functools.partial(_link_on_fat, os.link, str(self.path("boot")))
        from caramos_ota import apt, rollout
        from caramos_ota_update import runner

        os.environ[apt.CONFIGURED_ENV] = ""
        os.environ[rollout.URL_ENV] = ""
        os.environ[runner.DEADLINE_ENV] = ""
        if cut and cut.function:
            module, name, number = cut.function
            _die_before(sys.modules[f"caramos_ota_update.{module}"], name, number)

    def _patches(self, day: Day, log: Path) -> list[tuple[object, str, object]]:
        import caramos_ota.manifest
        import caramos_ota.release
        import caramos_ota_update.boot_guard
        import caramos_ota_update.context
        from caramos_ota import (apt, auto_update, cli, handover, handover_download, logging_utils, own_apps,
                                 release_packages, rollout, unfinished)
        from caramos_ota import state as ota_state
        from caramos_ota.constants import STATE_DIR
        from caramos_ota_update import (accounts_file, deferred, handover_step, leftovers, ledger, registry, runner,
                                        seed)
        from caramos_ota_update import cli as update_cli

        assert accounts_file and leftovers    # loaded, for the cuts in them
        base, state = self.base, self.base / STATE
        state.mkdir(parents=True, exist_ok=True)
        edition, source, begun = handover.edition, handover.source_state, handover.begun
        read_only, room, on_packages = handover.boot_read_only, handover.room, seed.runs_on_packages
        drive = os.statvfs(base)

        def statvfs(_path: str) -> object:
            return SimpleNamespace(f_bavail=day.free * 1024 * 1024 // drive.f_frsize, f_frsize=drive.f_frsize)

        def upgrade(_language: str | None = None, *, environment_extra: dict[str, str] | None = None,
                    progress: object = None, guard: object = None, offline: bool = False) -> tuple[int, str]:
            """`caramos-ota --upgrade`: what it does with --offline; else the runner is called at once."""

            os.environ.update(environment_extra or {})
            if not offline:
                return update(), ""
            try:
                cli.do_offline_step(caramos_ota.release.detect_caramos())
            except SystemExit as error:
                return error.code, ""
            return 0, ""

        def updater(_target: str, *, dry_run: bool, unattended: bool, only: str = "") -> None:
            """caramos-ota-update in this process."""

            assert unattended and not dry_run
            if code := update(only=only):
                raise SystemExit(code)

        def first_repair() -> bool:
            ended = repair()
            missing = "".join(f"{path}\n" for path in TYPING if not self.path(path).is_file())
            (self.bin / "missing-at-login").write_text(missing, encoding="utf-8")
            taken = ""
            if self.there(BEGUN):
                plan = self.command("apt-get", "-s", "autoremove", check=False).stdout
                taken = "".join(f"{name}\n" for name in (*parts(self.edition), meta(self.edition), OTA)
                                if f"Remv {name} " in plan)
            (self.bin / "autoremove").write_text(taken, encoding="utf-8")
            return ended

        repair = auto_update.first_repair
        kept = [(auto_update, name, state / path.relative_to(STATE_DIR)) for name, path in vars(auto_update).items()
                if isinstance(path, Path) and path.is_relative_to(STATE_DIR)]
        assert {"HANDOVER_BEGUN", "BOOT_FLAG", "BOOT_GAVE_UP", "BOOT_REPAIR"} <= {name for _module, name, _to in kept}
        return [
            *kept, (auto_update, "first_repair", first_repair),
            (ota_state, "STATE_DIR", state), (ota_state, "STATE_FILE", state / "state.json"),
            (ledger, "MIGRATION_LEDGER_FILE", state / "migrations.json"),
            (registry, "migration_root", lambda: self.migrations),
            (caramos_ota_update.context, "write_version_metadata", lambda _version, **_how: []),
            (update_cli, "_current_release_values", dict), (update_cli, "init_log", lambda: None),
            (update_cli, "acquire_lock", lambda _fd: None),
            (caramos_ota_update.boot_guard, "BootGuard", mock.MagicMock()),
            (apt, "DPKG_UPDATES", base / "var/lib/dpkg/updates"),
            (apt, "APT_SOURCES_LIST", base / "etc/apt/sources.list"),
            (apt, "APT_SOURCES_DIR", base / "etc/apt/sources.list.d"),
            (own_apps, "APT_LISTS_DIR", base / "var/lib/apt/lists"),
            (release_packages, "LIST_FILE", base / "usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"),
            (rollout, "URL", ""), (rollout, "STATE_FILE", state / "rollout.json"),    # nobody is asked
            (logging_utils, "_log_file", log),
            (auto_update, "REBOOT_REQUIRED", self.bin / "reboot-required"),
            (auto_update, "PROC_CMDLINE", base / "proc/cmdline"), (auto_update, "PROC_MOUNTS", base / "proc/mounts"),
            (auto_update, "desktop_sessions", lambda: list(day.sessions)),
            (auto_update, "apt_busy", lambda *_locks: False), (auto_update, "ota_busy", lambda *_lock: False),
            (auto_update, "wait_for_apt", lambda *_seconds: True),
            (auto_update, "wait_for_network", lambda *_seconds: day.network),
            (auto_update, "battery_low", lambda *_root, minimum=50: day.battery < minimum),
            (auto_update, "metered", lambda: False), (auto_update, "is_enabled", lambda: day.enabled),
            (auto_update, "low_disk", lambda: handover.diskspace.shortages(
                auto_update.OTA_NEEDS, str(base / ARCHIVES), 0, statvfs=statvfs)),
            (auto_update, "system_language", lambda: "vi"), (auto_update, "boot_message", lambda _text: None),
            (auto_update, "run_upgrade", upgrade),
            (caramos_ota.release, "detect_caramos", lambda: SimpleNamespace(version=self.release)),
            *((module, "resolve_update_plan", lambda *_info, **_how: waiting_plan())
              for module in (caramos_ota.manifest, apt, cli)),
            (cli, "run_migration_update", updater),
            (unfinished, "ROOT", base), (unfinished, "is_root", lambda: True),
            (seed, "runs_on_packages", lambda known=None, root=base: on_packages(known, base)),
            (handover, "BEGUN", base / BEGUN), (handover, "_under", lambda _root, path: Path(path)),
            (handover, "edition", lambda _root=None: edition(base)),
            (handover, "source_state", lambda _root=None: source(base)),
            (handover, "begun", lambda _root=None: begun(base)),
            (handover, "boot_read_only", lambda _root=None: not day.boot_looks_writable and read_only(base)),
            (handover, "room", lambda installs: room(installs, archives=base / ARCHIVES, statvfs=statvfs)),
            (handover_download, "ROOT", base), (handover_download, "ARCHIVES", base / ARCHIVES),
            (handover_download, "STATE", state / "handover.json"),
            (handover_download, "SET_ASIDE", base / "var/lib/caramos/set-aside"),
            (handover_download, "ARTWORK_SEEN", state / "handover-artwork"),
            (handover_step, "ROOT", base), (deferred, "DCONF_FLAG", state / "dconf-update-pending"),
            (runner, "LOOK_SOURCES_CHANGED", state / "look-sources-changed"),
        ]


def _link_on_fat(link: Callable[..., None], boot: str, source: object, target: object, **more: object) -> None:
    if str(target).startswith(boot):
        raise PermissionError(errno.EPERM, os.strerror(errno.EPERM), str(source), None, str(target))
    link(source, target, **more)


def _die_before(module: object, name: str, number: int) -> None:
    function, calls = getattr(module, name), []

    @functools.wraps(function)
    def wrapped(*args: object, **more: object) -> object:
        calls.append(name)
        if len(calls) == number:
            os.kill(os.getpid(), signal.SIGKILL)
        return function(*args, **more)

    setattr(module, name, wrapped)


# What runs on the computer: the functions for HandoverRoot.run() ---------------------------------------------------


def waiting_plan() -> object:
    """The plan of an update on this computer, as caramos_ota.manifest makes it, with the registry of the test."""

    from caramos_ota import release
    from caramos_ota_update import ledger, registry

    return registry.resolve_plan(release.detect_caramos().version, applied_ids=ledger.applied_ids(
        ledger.load_ledger() or {}), target_version=RELEASE, descriptors=registry.discover_migrations())


def update(*, manual: bool = False, only: str = "") -> int:
    """caramos-ota-update to the release; manual: "Cập nhật ngay" of a person; only: that migration alone."""

    from caramos_ota import release
    from caramos_ota_update import cli

    return cli.main(["--from", release.detect_caramos().version, "--to", RELEASE, "--lock-fd", "9",
                     *([] if manual else ["--unattended"]), *(["--only", only] if only else [])])


def prepare() -> dict[str, object]:
    """What the daily check of the day before leaves for the next start."""

    from caramos_ota import handover_download

    step = next(item for item in waiting_plan().migrations if item.migration_id == STEP)
    return dataclasses.asdict(handover_download.prepare(step))


def offer_the_update() -> dict[str, object] | None:
    """state.json says what waits, as the daily check leaves it."""

    from caramos_ota import state

    waiting = [item.migration_id for item in waiting_plan().migrations]
    data = state.load_state()
    data["available_update"] = {"release": RELEASE, "packages": [OTA], "migration_ids": waiting} if waiting else None
    state.save_state(data)
    return data["available_update"]


def start(*, tries: int = 0, failed: bool = False) -> int:
    """A start before the login screen: caramos-ota-dconf-update.service, then `caramos-ota --boot-update`. What a day
    prepared waits for it, if automatic updates are on; one that has begun needs nothing but its record. tries: so
    many starts before this one did not finish the update; failed: the step itself failed at the last one."""

    from caramos_ota import auto_update
    from caramos_ota_update import deferred

    if deferred.DCONF_FLAG.exists():
        subprocess.run(["dconf", "update"], check=True)
        deferred.DCONF_FLAG.unlink()
    waiting = offer_the_update()
    if waiting and auto_update.is_enabled() and not auto_update.handover_begun():
        auto_update.leave_for_start(waiting)
    if failed:
        auto_update.record(auto_update.FAILED, waiting, step_failed=True)
    if tries:
        auto_update.write_boot_flag(waiting, tries)
    return auto_update.boot_run()


def day_run() -> int:
    """The unit of the automatic update in the daytime, after a check that looked for unfinished packages."""

    from caramos_ota import auto_update, cli

    cli.repair_unfinished(downloaded_only=False)
    offer_the_update()
    return auto_update.run()


# The world -------------------------------------------------------------------------------------------------------

STEP_TEXT = '''"""The handover, in the registry of the test only."""

DESCRIPTION = "Hand this computer over to the CaramOS packages"
HANDOVER_RELEASE = "{release}"


def run(context):
    from caramos_ota_update import handover_step

    handover_step.run(context, HANDOVER_RELEASE)
'''


class World:
    """The packages, the repositories and the computers that the cases start from, each made once in `folder`."""

    def __init__(self) -> None:
        global ISO_FOLDER

        harness.require_strace()
        harness.require_tools("fakeroot", "apt-get", "apt-mark", "dpkg-scanpackages", "dpkg-divert", "patch", "dconf")
        debs, ota = harness.debs(), harness.ota_deb()
        self.folder = Path(tempfile.mkdtemp(prefix="caramos-handover-"))
        self.cases = 0
        self.servers: list[multiprocessing.Process] = []
        try:
            ISO_FOLDER = self.folder / "iso"
            self._locale()
            self.packages = HandoverPackages(self.folder / "debs", debs, ota)
            self._registry()
            self._repositories()
            self.fresh: dict[tuple[str, str], HandoverRoot] = {}
            self.prepared: dict[tuple[str, str], HandoverRoot] = {}
        except BaseException:
            self.close()
            raise

    def _locale(self) -> None:
        """vi_VN.UTF-8, CaramOS's own, where the machine has its source: sort and [a-z] follow it."""

        if shutil.which("localedef") and Path("/usr/share/i18n/locales/vi_VN").exists():
            (self.folder / "locale").mkdir()
            subprocess.run(["localedef", "-i", "vi_VN", "-f", "UTF-8", str(self.folder / "locale/vi_VN.UTF-8")],
                           check=False, capture_output=True)

    def _registry(self) -> None:
        """The step alone, with the manifest that it will have (plan-phase-4b, H5), and with another migration before it
        (two_steps)."""

        self.migrations, self.two_steps = self.folder / "migrations", self.folder / "two-steps"
        manifest = {"schema": 2, "codename": "noble"}
        for registry in (self.migrations, self.two_steps):
            write_files(registry / STEP, {"manifest.json": json.dumps({**manifest, "superseded_by_package": COMMON}),
                                          "migration.py": STEP_TEXT.format(release=RELEASE)})
        write_files(self.two_steps / OTHER_STEP, {
            "manifest.json": json.dumps(manifest),
            "migration.py": 'DESCRIPTION = "another"\n\n\ndef run(context):\n    pass\n'})

    def _repositories(self) -> None:
        """The PPA with the real packages, once as they are and once with failure points; Mint's; served by one
        process, so that nothing here has threads when it forks."""

        made = self.packages
        both = [*SET[:2], *(kind(edition) for edition in EDITIONS for kind in (settings, meta))]
        plugin = made.plugin()
        others = [made.artwork(), plugin, made.trim(), *(made.empty(name, FCITX_NEWER, depends) for name, depends in (
            ("fcitx5", f"libfcitx5core7 (= {FCITX_NEWER})"), ("libfcitx5core7", "")))]
        real = [*(made.caramos(name, 2) for name in both), *others]
        self.ppa = self._repo("real", PPA_PATH, [*real, made.caramos(OTA, 2)])
        self.points = self._repo("points", PPA_PATH, [*(made.points(name) for name in both), *others,
                                                      made.caramos(OTA, 2)])
        self.without_plugin = self._repo("without-plugin", PPA_PATH, [
            deb for deb in (*real, made.caramos(OTA, 2)) if deb != plugin])
        self.next_ota = self._repo("next-ota", PPA_PATH, [*real, made.caramos(OTA, 2, revision=2)])
        self.mint = {edition: self._repo(f"mint-{edition}", MINT_PATH, self.standins(edition, STANDINS[edition]))
                     for edition in EDITIONS}
        # Linux Mint with a newer cinnamon-common, and with none.
        rest = self.standins("cinnamon", [name for name in STANDINS["cinnamon"] if name != CINNAMON])
        newer = made.standin(CINNAMON, CINNAMON_NEWER, {**mint_files("cinnamon", CINNAMON), f"{LARGE}-2": "new\n"})
        self.mint_newer = self._repo("mint-newer", MINT_PATH, [*rest, newer])
        self.mint_without = self._repo("mint-without", MINT_PATH, rest)

    def standins(self, edition: str, names: Iterable[str], release: str = FROM) -> list[Path]:
        """The .debs of the packages of Mint, at the versions of the ISO; not of one that the ISO does not have."""

        versions = seeds()[f"{release}-{edition}"].packages
        return [self.packages.standin(name, versions[name], mint_files(edition, name), STANDINS[edition][name])
                for name in names if name in versions]

    def _repo(self, name: str, path: str, debs: list[Path]) -> Repo:
        import http.server

        from apt_root import _QuietHandler

        repo = Repo(self.folder / f"repos/{name}", path, "linuxmint" if path == MINT_PATH else
                    "LP-PPA-vietnamlinuxfamily-caram-os")
        repo.publish(debs)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
                                                 functools.partial(_QuietHandler, directory=str(repo.top)))
        repo.port = server.server_address[1]
        process = multiprocessing.get_context("fork").Process(target=server.serve_forever, daemon=True)
        process.start()
        server.server_close()
        self.servers.append(process)
        return repo

    def _computer(self, edition: str, release: str) -> HandoverRoot:
        """A computer of that ISO whose caramos-ota is the one that brings the step."""

        root = HandoverRoot(self.folder / f"fresh-{release}-{edition}")
        root.edition, root.release, root.migrations = edition, release, self.migrations
        seed = seeds()[f"{release}-{edition}"]
        write_database(root, seed, STANDINS[edition])
        for path in seed.files:
            if path.endswith(DISTRIB):    # what the ISO's migrations diverted: goa.monitor on Xfce
                root.divert(path.removesuffix(DISTRIB))
        root.command("dpkg", "--install", *map(str, self.standins(edition, STANDINS[edition], release)))
        shutil.copytree(iso(edition, release), root.base, symlinks=True, dirs_exist_ok=True)
        write_files(root.base, {
            "etc/passwd": "root:x:0:0:root:/root:/bin/bash\nlan:x:1000:1000:Lan,,,:/home/lan:/bin/bash\n",
            "home/lan/.config/user-dirs.dirs": 'XDG_DESKTOP_DIR="$HOME/Màn hình nền"\n'})
        root.sources(self.ppa, self.mint[edition])
        root.apt_get("update")
        root.apt_get("install", f"{OTA}={VERSION}")
        root.apt_get("clean")
        return root

    def _prepared(self, edition: str, release: str) -> None:
        """A fresh computer, and the same after the check of a day on which somebody was logged in: the next start
        installs."""

        fresh = self.fresh[edition, release] = self._computer(edition, release)
        root = self.prepared[edition, release] = fresh.copy(self.folder / f"prepared-{release}-{edition}")
        ran = root.run(prepare)
        if ran.code != 0 or not ran.value or ran.value["ready"] is not True:
            raise AssertionError(f"the handover of {edition} was not prepared: {ran.value}\n{ran.text}")

    def computer(self, edition: str, *, release: str = FROM, prepared: bool = False,
                 points: bool = False) -> HandoverRoot:
        """A copy of its own. points: the repository has the packages with failure points; prepare() fetches them."""

        self.cases += 1
        if (edition, release) not in self.fresh:
            self._prepared(edition, release)
        root = (self.prepared if prepared else self.fresh)[edition, release].copy(
            self.folder / f"case{os.getpid()}-{self.cases}")
        if points:
            root.sources(self.points, self.mint[edition])
            root.apt_get("update")
        return root

    def close(self) -> None:
        for process in self.servers:
            process.kill()
            process.join()
        shutil.rmtree(self.folder, ignore_errors=True)


def write_database(root: HandoverRoot, seed: seed_pack.Seed, without: Iterable[str]) -> None:
    """dpkg's database of the ISO: every package at its version with those of its files that the seed has, each at the
    name that its package gives it. Without the packages that come as .debs."""

    owned: dict[str, dict[str, str]] = {}       # package -> path -> md5, "" when dpkg has none
    for path, entry in sorted(seed.files.items()):      # the .distrib of a path comes after it
        if entry["owner"]:
            owned.setdefault(str(entry["owner"]), {})[path.removesuffix(DISTRIB)] = str(entry["recorded_md5"] or "")
    skipped = set(without)
    info = root.path("var/lib/dpkg/info")
    (info / "format").write_text("1\n", encoding="utf-8")
    stanzas = []
    for name, number in sorted(seed.packages.items()):
        if name in skipped:
            continue
        paths = owned.get(name, {})
        folders = {str(parent) for path in paths for parent in Path(path).parents if str(parent) != "/"}
        (info / f"{name}.list").write_text("".join(f"{path}\n" for path in ("/.", *sorted({*folders, *paths}))),
                                           encoding="utf-8")
        conffiles = [path for path, md5 in paths.items() if path.startswith("/etc/") and md5]
        sums = [f"{md5}  {path[1:]}\n" for path, md5 in paths.items() if path not in conffiles and md5]
        (info / f"{name}.md5sums").write_text("".join(sums), encoding="utf-8")   # dpkg --audit asks for it
        stanza = [f"Package: {name}", "Status: install ok installed", "Priority: optional", "Section: misc",
                  "Installed-Size: 1", "Maintainer: test <test@example.org>", "Architecture: all",
                  f"Version: {number}"]
        if conffiles:
            stanza += ["Conffiles:", *(f" {path} {paths[path]}" for path in conffiles)]
        stanzas.append("\n".join([*stanza, f"Description: {name} of CaramOS {seed.release}\n"]))
    root.path("var/lib/dpkg/status").write_text("\n".join(stanzas) + "\n", encoding="utf-8")


# The computer as a whole -------------------------------------------------------------------------------------------

# What differs between two computers that are the same, and logs. The compiled dconf database has its keys in another
# order each time: HandoverRoot.defaults() reads it. The .wants of deb-systemd-helper is its note that it switched
# a unit on, which it makes when caramos-settings-common is configured for the second time, after a cut or with its next
# version; the link that counts is under /etc.
VOLATILE = ("tmp/", "etc/dconf/db/local", "var/cache/", "var/log/", "var/lib/apt/", "var/lib/dpkg/status",
            "var/lib/dpkg/available", "var/lib/dpkg/lock", "var/lib/dpkg/updates/", "var/lib/dpkg/triggers/",
            "var/lib/dpkg/diversions-old", "var/lib/dpkg/statoverride-old",
            "var/lib/systemd/deb-systemd-helper-enabled/multi-user.target.wants/", f"{STATE}/")
# Their times and the id of the handover are left out.
DATED = ("var/lib/caramos/accounts.json", DONE)


def files(root: HandoverRoot, below: str = "") -> dict[str, tuple[object, ...]]:
    """path -> what it is, of everything below the root but VOLATILE."""

    found: dict[str, tuple[object, ...]] = {}
    for folder, folders, names in os.walk(root.path(below)):
        for name in (*folders, *names):
            path = Path(folder, name)
            relative = path.relative_to(root.base).as_posix()
            if f"{relative}/".startswith(VOLATILE) and not relative.startswith("etc/dconf/db/local.d"):
                continue
            status = path.lstat()
            if stat.S_ISLNK(status.st_mode):
                found[relative] = ("link", os.readlink(path))
            elif stat.S_ISDIR(status.st_mode):
                found[relative] = ("folder", oct(stat.S_IMODE(status.st_mode)))
            else:
                content = path.read_bytes()
                if relative in DATED:
                    content = re.sub(rb'"(at|id|recorded_at)": "[^"]*"', b"", content)
                found[relative] = (oct(stat.S_IMODE(status.st_mode)), hashlib.sha256(content).hexdigest())
    return found


def system(root: HandoverRoot) -> dict[str, object]:
    """Everything that has to be the same after a cut: files, packages, diversions, apt's marks, the ledger."""

    conffiles = []
    for line in root.command("dpkg-query", "-W", "-f=${Conffiles}\n").stdout.splitlines():
        path, _, recorded = line.strip().partition(" ")
        if recorded == "newconffile":
            # dpkg was killed between the file and its record, and says so until the package's next version. That does no
            # harm: that version's preinst knows the content from the installed postinst (lib/adopt.sh), so a changed
            # file takes the place without a question or a .dpkg-dist.
            recorded = hashlib.md5(root.path(path).read_bytes()).hexdigest()
        conffiles.append(f"{path} {recorded}")
    ledger = root.path(f"{STATE}/migrations.json")
    record = json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else {}
    return {
        "files": files(root), "defaults": root.defaults(), "packages": root.states(), "conffiles": sorted(conffiles),
        "diversions": root.diversions(),
        "auto": sorted(root.command("apt-mark", "showauto").stdout.split()),
        "manual": sorted(root.command("apt-mark", "showmanual").stdout.split()),
        "audit": root.command("dpkg", "--audit").stdout,
        "ledger": [item["id"] for item in record.get("applied_migrations", [])],
        "state": sorted(path.name for path in root.path(STATE).iterdir()
                        if path.name.startswith("handover") or path.name in (
                            "boot-update-pending", "boot-repair-begun", "dconf-update-pending")),
    }


def differences(before: dict[str, object], after: dict[str, object]) -> str:
    """What system() of one computer has and the other's has not, a line for each; "" when they are the same."""

    lines = []
    for key in before:
        left, right = before[key], after[key]
        if left == right:
            continue
        if isinstance(left, dict) and isinstance(right, dict):
            lines += [f"{key}: {name}: {left.get(name, 'not there')} -> {right.get(name, 'not there')}"
                      for name in sorted({*left, *right}) if left.get(name) != right.get(name)]
        elif isinstance(left, list) and isinstance(right, list):
            lines += [f"{key}: only before: {item}" for item in left if item not in right]
            lines += [f"{key}: only after: {item}" for item in right if item not in left]
        else:
            lines.append(f"{key}: {left!r} -> {right!r}")
    return "\n".join(lines)


# The places of a cut --------------------------------------------------------------------------------------------------

RENAME = re.compile(r'rename\("((?:[^"\\]|\\.)*)", "((?:[^"\\]|\\.)*)"\)')


@dataclasses.dataclass(frozen=True)
class Record:
    """What a whole run did: for each dpkg call its words and the (from, to) of its renames, paths as on the computer;
    for each command of a script that changes something, the package and the script."""

    calls: tuple[tuple[str, tuple[tuple[str, str], ...]], ...]
    points: tuple[tuple[str, str], ...]


def record(root: HandoverRoot) -> Record:
    """After root.run(..., cut=RECORD)."""

    calls = []
    for line in (root.bin / "dpkg-calls").read_text(encoding="utf-8").splitlines():
        number, _, words = line.partition(" ")
        trace = (root.bin / f"renames.{number}").read_text(encoding="utf-8", errors="replace")
        found = tuple(tuple(harness.strace_unescape(name).removeprefix(str(root.base)) for name in match.groups())
                      for match in RENAME.finditer(trace))
        calls.append((words, found))
    points, counted = [], root.bin / "points"       # not there: the packages have no failure points
    for line in counted.read_text(encoding="utf-8").splitlines() if counted.exists() else ():
        _number, package, script = line.split()
        points.append((package, script))
    return Record(tuple(calls), tuple(points))


def places(done: Record, edition: str, *, every: bool = False) -> list[Cut]:
    """Where dpkg and the packages' scripts are cut: before the unpack; at the first, the middle and the last file of
    each package, and before dpkg writes down that it is unpacked; at the beginning, in the middle and at the end of
    the configuration, where the metapackage comes last, and between the end of a package's postinst and dpkg's word
    that it is configured; and at the first, the middle and the last command of each script's run. every: at every
    command of the scripts, and at every fifth rename of dpkg."""

    # By what it wrote: from six packages on, apt gives dpkg a folder instead of their names (--recursive).
    unpack = next(number for number, (words, renames) in enumerate(done.calls, 1)
                  if "--unpack" in words and any(to == f"/var/lib/dpkg/info/{COMMON}.list" for _from, to in renames))
    renames = done.calls[unpack - 1][1]
    cuts = [Cut.dpkg("before the unpack", unpack, 1)]
    mine: list[int] = []
    for number, (_from, to) in enumerate(renames, 1):
        if not to.startswith("/var/lib/dpkg/"):
            mine.append(number)
        elif to.startswith("/var/lib/dpkg/info/") and to.endswith(".list"):
            name = Path(to).stem
            cuts += [Cut.dpkg(f"in the unpack of {name}, file {mine.index(at) + 1} of {len(mine)}", unpack, at)
                     for at in sorted({mine[0], mine[len(mine) // 2], mine[-1]})]
            cuts.append(Cut.dpkg(f"after the files of {name}", unpack, number))
            mine = []
    cuts.append(Cut.dpkg("before the configuration", unpack, len(renames)))
    configuration = done.calls[unpack][1]
    configure = len(configuration)
    assert "--configure" in done.calls[unpack][0], done.calls[unpack][0]
    some = {1, configure // 4, configure // 2, configure * 3 // 4, *range(configure - 3, configure + 1)}
    cuts += [Cut.dpkg(f"in the configuration, rename {at} of {configure}", unpack + 1, at) for at in sorted(some)]
    # dpkg writes after each conffile, and after a package's last one three times: the conffiles, "half-configured",
    # and after the postinst "installed".
    conffiles = [number for number, (_from, to) in enumerate(configuration, 1) if to.startswith("/etc/")]
    ends = [at for at, following in zip(conffiles, [*conffiles[1:], configure]) if following - at > 2]
    assert ends, configuration
    cuts += [Cut.dpkg(f"after a postinst, rename {at + 3} of {configure}", unpack + 1, at + 3) for at in ends]
    if every:
        cuts += [Cut.dpkg(f"at rename {at} of {len(renames)} of the unpack", unpack, at)
                 for at in range(5, len(renames), 5)]
        cuts += [Cut.dpkg(f"at rename {at} of {configure} of the configuration", unpack + 1, at)
                 for at in range(1, configure)]
    first = 1
    for number, script in enumerate(done.points, 1):
        if number < len(done.points) and done.points[number] == script:
            continue
        run_of = range(first, number + 1)
        chosen = run_of if every else sorted({first, (first + number) // 2, number})
        cuts += [Cut.script(f"in the {script[1]} of {script[0]}, command {at - first + 1} of {len(run_of)}", at)
                 for at in chosen]
        first = number + 1
    return cuts


# What the step itself does after apt, one cut before each.
STEP_CUTS = (
    Cut.step("the record is written, apt has not started", "handover_step", "_install"),
    Cut.step("between the install and the reinstall", "handover_step", "_reinstall"),
    Cut.step("between the install and its marks", "handover_step", "_keep_the_packages"),
    Cut.step("before the first old file", "leftovers", "_delete", 1),
    Cut.step("in the old files", "leftovers", "_delete", 40),
    Cut.step("after the old files", "leftovers", "after"),
    Cut.step("before dconf", "handover_step", "_update_dconf"),
    Cut.step("before accounts.json", "accounts_file", "write"),
    Cut.step("between accounts.json and the marker", "accounts_file", "write_done"),
    Cut.step("after the marker", "handover_step", "_tidy"),
    Cut.step("before the ledger", "runner", "mark_applied"),
)
