"""A system for the real apt-get and dpkg, without root: the repair of what a power cut left unfinished, and caramos-ota's
self-update, against them (caramos_ota.unfinished, caramos_ota.cli; design 4.1.3; test_apt_repair.py).

AptRoot is a folder with dpkg's database and apt's own folders, and an APT_CONFIG file that points apt there. A folder
next to it holds the commands caramos-ota runs, first in PATH: `dpkg` (--root, --force-not-root,
--force-script-chrootless) and `dpkg-query` (--admindir) on the root; `apt-get`, `apt-mark` and `apt-cache` with the
root's APT_CONFIG. apt-get, dpkg and apt-mark run under fakeroot, which ends only when every process they started has
closed its standard error (harness.UNDER_FAKEROOT, which says why). Before every apt call the wrappers remove pkgcache.bin
and srcpkgcache.bin: apt compares whole seconds and trusts a cache of the same second. With Debug::NoLocking apt does
not notice dpkg's journal: the tests assert that the code finished it.

Packages makes the packages: the six real .deb files of caramos-desktop ($CARAMOS_DESKTOP_DEBS) and the caramos-ota of
$CARAMOS_OTA_DEB, taken apart and packed again as releases 1, 2 and 3 (Version and every `(= version)` changed;
caramos-ota without its maintainer scripts, which take no path through $DPKG_ROOT, without its source of the real PPA,
and with the list of its release; caramos-settings-common without its source of Lotus).
A package whose preinst can kill dpkg is a copy that fakepkg.failpoints made: QA_FAIL_AT=kill in apt-get's environment
kills dpkg at the end of the preinst of the one such package in the transaction, like a power cut. What they need from
Ubuntu or Mint is empty packages, among them caramos-ota's pkexec, tied to its library by (= version) as Ubuntu does.
The CaramOS PPA is a repository whose path holds ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu, so that
own_apps.ppa_package_names finds its lists; Repo serves it as file:, or over HTTP on 127.0.0.1.

Engine runs caramos-ota's own code (this branch's, not the one in the root) in this process, with its paths pointed into
the root, and Engine.check runs `caramos-ota --check` (cli.main) as the timer does, the restart after the self-update
included.

Nothing reaches the network or the host's apt and dpkg. The real caramos-ota ships the source of the real PPA, the
real caramos-settings-common that of Lotus; the ones packed here do not. Should another source come in, apt's requests
to any host but 127.0.0.1 go to a proxy where nothing answers, `apt-get update` fails here on any source that fails, and
assert_only_its_sources names it.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import http.server
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fakepkg import failpoints, make_deb
from harness import UNDER_FAKEROOT

OTA_SOURCE = Path(__file__).resolve().parents[2] / "caramos-ota"
sys.path.insert(0, str(OTA_SOURCE / "usr/lib/python3/dist-packages"))


def fake_landing() -> object:
    """caramos-ota's tests/fake_landing.py, loaded from its file: the folder of caramos-ota's tests is not put in
    sys.path, where its test modules would hide the ones of the same name here."""

    name = "caramos_ota_tests_fake_landing"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, OTA_SOURCE / "tests/fake_landing.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


PPA_PATH = "ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu"
UBUNTU_PATH = "archive.ubuntu.com/ubuntu"
SET = ("caramos-branding", "caramos-settings-common", "caramos-settings-cinnamon", "caramos-desktop-cinnamon")
EDITION_ONLY = ("caramos-settings-xfce", "caramos-desktop-xfce")
OTA = "caramos-ota"
APP_CENTER = "caramos-app-center"
# Another set of the PPA whose packages depend on each other with (= version), as fcitx5 with its library.
FCITX = ("fcitx5", "libfcitx5core7")
BUSINESS = "caramos-business"
ARTWORK = "caramos-artwork"
# caramos-ota's dependency that Ubuntu ties to its library with (= version), and updates often.
PKEXEC, POLKIT = "pkexec", "libpolkit-agent-1-0"
UBUNTU_VERSION = "99"
# The files that name a repository on the network: the real PPA (caramos-ota's debian/install), and Lotus's.
NETWORK_SOURCES = {OTA: "etc/apt/sources.list.d/caramos-ppa.sources",
                   "caramos-settings-common": "etc/apt/sources.list.d/fcitx5-lotus.list"}
# A proxy that refuses every connection (the discard port), for everything that is not on 127.0.0.1.
NOWHERE = "http://127.0.0.1:9/"
LINUX_MINT_INFO = 'RELEASE=22.3\nCODENAME=zena\nEDITION="Cinnamon"\nDESCRIPTION="Linux Mint 22.3 Zena"\n'


def version(release: int, revision: int = 1) -> str:
    """The version of caramos-ota and of the set in release n; revision 2: one of the two built again."""

    return f"1.7.0.{release}-0caramos{revision}"


def fcitx_version(release: int) -> str:
    return f"5.1.{6 + release}-0caramos1"


def business_version(release: int) -> str:
    return f"0.5.{release}"


def artwork_version(release: int) -> str:
    return f"0.{release}"


def run(command: list[str], **options: object) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, capture_output=True, text=True, check=False, **options)
    if result.returncode != 0:
        raise AssertionError(f"{' '.join(command)} failed ({result.returncode}):\n{result.stdout}{result.stderr}")
    return result


class Packages:
    """Every .deb of the tests, made once in `folder`."""

    # package -> its file that is left out when it is packed again
    left_out = NETWORK_SOURCES

    def __init__(self, folder: Path, desktop_debs: list[Path], ota_deb: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.real = {re.sub(r"_.*", "", deb.name): deb for deb in desktop_debs}
        self.real[OTA] = ota_deb
        self.made: dict[tuple, Path] = {}

    # --- CaramOS -------------------------------------------------------------------------------------------------

    def caramos(self, name: str, release: int, *, kill: bool = False, revision: int = 1, needs: str = "") -> Path:
        """A real package as release n; kill: its preinst can kill dpkg; needs: one more dependency."""

        key = (name, release, kill, revision, needs)
        if key not in self.made:
            self.made[key] = self._repack(name, release, revision, kill, needs)
        return self.made[key]

    def _repack(self, name: str, release: int, revision: int, kill: bool, needs: str) -> Path:
        new = version(release, revision)
        tree = self.folder / f"{name}_{new}{'-' + needs if needs else ''}-tree"
        shutil.rmtree(tree, ignore_errors=True)
        run(["dpkg-deb", "-R", str(self.real[name]), str(tree)])
        control = tree / "DEBIAN/control"
        text = control.read_text(encoding="utf-8")
        old = re.search(r"^Version: (.*)$", text, re.MULTILINE)[1]
        text = re.sub(r"^Version: .*$", f"Version: {new}", text, flags=re.MULTILINE)
        text = text.replace(f"(= {old})", f"(= {new})")
        # The floor on caramos-ota, which debian/control writes with the version (${source:Upstream-Version}).
        text = text.replace(f"{OTA} (>= {old.rpartition('-')[0]}~)", f"{OTA} (>= {new.rpartition('-')[0]}~)")
        if needs:
            text = re.sub(r"^(Depends: .*)$", rf"\1, {needs}", text, count=1, flags=re.MULTILINE)
        control.write_text(text, encoding="utf-8")
        if name in self.left_out:
            # Both raise when the package names its repository in another way: then this has to follow.
            (tree / self.left_out[name]).unlink()
            conffiles = tree / "DEBIAN/conffiles"
            lines = conffiles.read_text(encoding="utf-8").splitlines()
            lines.remove(f"/{self.left_out[name]}")
            conffiles.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        if name == OTA:
            for script in ("preinst", "postinst", "prerm", "postrm", "triggers"):
                (tree / "DEBIAN" / script).unlink(missing_ok=True)
            listing = tree / "usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"
            listing.write_text(self.ppa_list(release), encoding="utf-8")
            self._sums(tree)
        self.adjust(name, tree)
        folder = self.folder / needs if needs else self.folder
        folder.mkdir(exist_ok=True)
        deb = folder / f"{name}_{new}_all.deb"
        run(["dpkg-deb", "--root-owner-group", "-Zgzip", "-z1", "-b", str(tree), str(deb)])
        shutil.rmtree(tree)
        return self._killable(deb) if kill else deb

    def adjust(self, name: str, tree: Path) -> None:
        """What a test changes in the unpacked package before it is packed again."""

    @staticmethod
    def ppa_list(release: int) -> str:
        import json

        return json.dumps({"schema": 1, "release": "1.7.0", "with_this_release": [*SET, *EDITION_ONLY],
                           "packages": {**{name: fcitx_version(release) for name in FCITX},
                                        ARTWORK: artwork_version(release), BUSINESS: business_version(release)},
                           "may_remove": {}}, indent=1) + "\n"

    @staticmethod
    def _sums(tree: Path) -> None:
        """As debhelper writes them: without the conffiles."""

        listed = tree / "DEBIAN/conffiles"
        conffiles = listed.read_text(encoding="utf-8").split("\n") if listed.exists() else []
        lines = []
        for path in sorted(tree.rglob("*")):
            if path.is_file() and not path.is_symlink() and "DEBIAN" not in path.relative_to(tree).parts and \
                    f"/{path.relative_to(tree).as_posix()}" not in conffiles:
                lines.append(f"{hashlib.md5(path.read_bytes()).hexdigest()}  {path.relative_to(tree).as_posix()}\n")
        (tree / "DEBIAN/md5sums").write_text("".join(lines), encoding="utf-8")

    def _killable(self, deb: Path) -> Path:
        """fakepkg.failpoints' copy under the name and version of the original: QA_FAIL_AT=kill kills dpkg."""

        folder = deb.parent / "killable"
        folder.mkdir(exist_ok=True)
        made = failpoints(deb, folder)
        target = folder / deb.name
        made.rename(target)
        return target

    # --- empty packages ------------------------------------------------------------------------------------------

    def empty(self, name: str, release_version: str, depends: str = "", *, kill: bool = False) -> Path:
        key = ("empty", name, release_version, depends, kill)
        if key not in self.made:
            folder = self.folder / "empty"
            folder.mkdir(exist_ok=True)
            deb = make_deb(folder, name, {f"usr/share/doc/{name}/{name}.txt": f"{name} {release_version}\n"},
                           version=release_version, depends=depends, preinst="#!/bin/sh\nset -e\n")
            shutil.rmtree(folder / f"{name}_{release_version}-tree")
            target = folder / f"{name}_{release_version}_all.deb"
            deb.rename(target)
            self.made[key] = self._killable(target) if kill else target
        return self.made[key]

    def fcitx(self, release: int, *, kill: str = "") -> list[Path]:
        """fcitx5 and its library, tied by (= version), in the PPA's release n."""

        tied = f"{FCITX[1]} (= {fcitx_version(release)})"
        return [self.empty(FCITX[0], fcitx_version(release), tied, kill=kill == FCITX[0]),
                self.empty(FCITX[1], fcitx_version(release), kill=kill == FCITX[1])]

    def business(self, release: int, *, kill: bool = False) -> Path:
        return self.empty(BUSINESS, business_version(release), kill=kill)

    def artwork(self, release: int) -> Path:
        return self.empty(ARTWORK, artwork_version(release))

    def app_center(self, number: str = "1.4.3") -> Path:
        return self.empty(APP_CENTER, number)

    def ubuntu(self, *, pkexec: int = 1, needed_by: tuple[str, ...] = SET) -> list[Path]:
        """What the real packages `needed_by` and caramos-ota need from Ubuntu or Mint, empty (caramos-artwork too);
        pkexec and its library in the version `pkexec`."""

        names: set[str] = set()
        for deb in [*(self.real[name] for name in (*needed_by, OTA))]:
            fields = run(["dpkg-deb", "--showformat=${Pre-Depends}, ${Depends}", "-W", str(deb)]).stdout
            for clause in fields.split(","):
                first = clause.split("|")[0].strip()
                if first:
                    names.add(re.split(r"[\s:(]", first, maxsplit=1)[0])
        names -= {*needed_by, OTA, *FCITX, PKEXEC, POLKIT}
        debs = [self.empty(name, UBUNTU_VERSION) for name in sorted(names)]
        debs.append(self.empty(POLKIT, str(pkexec)))
        debs.append(self.empty(PKEXEC, str(pkexec), f"{POLKIT} (= {pkexec})"))
        return debs


class Repo:
    """A repository of one suite (noble main), at a path of its own below `top`; file: or HTTP on 127.0.0.1."""

    def __init__(self, top: Path, path: str, label: str) -> None:
        self.top, self.label = top, label
        self.folder = top / path
        self.path = path
        self.server: http.server.ThreadingHTTPServer | None = None
        self.port = 0
        self.serial = 0
        self.publish([])

    @property
    def uri(self) -> str:
        return f"http://127.0.0.1:{self.port}/{self.path}" if self.port else f"file:{self.folder}"

    def publish(self, debs: list[Path], *, future: bool = False) -> None:
        """Only these packages from now on: Launchpad keeps one version of each. future: a Release file dated 2099,
        which a computer whose clock is wrong sees as not valid yet."""

        pool = self.folder / "pool"
        shutil.rmtree(pool, ignore_errors=True)
        pool.mkdir(parents=True)
        for deb in debs:
            os.link(deb, pool / deb.name)
        lists = self.folder / "dists/noble/main/binary-amd64"
        lists.mkdir(parents=True, exist_ok=True)
        packages = run(["dpkg-scanpackages", "--multiversion", "pool", "/dev/null"], cwd=self.folder).stdout
        (lists / "Packages").write_text(packages, encoding="utf-8")
        data = packages.encode()
        self.serial += 1
        release = (f"Origin: {self.label}\nLabel: {self.label}\nSuite: noble\nCodename: noble\n"
                   f"Date: Tue, 22 Dec {2099 if future else 2020} {self.serial // 3600 % 24:02d}:{self.serial // 60 % 60:02d}:"
                   f"{self.serial % 60:02d} UTC\nArchitectures: amd64 all\nComponents: main\n"
                   f"SHA256:\n {hashlib.sha256(data).hexdigest()} {len(data)} main/binary-amd64/Packages\n")
        (self.folder / "dists/noble/Release").write_text(release, encoding="utf-8")
        # apt asks with If-Modified-Since, in whole seconds: published twice within one second, the new list would be "not
        # modified" and apt would keep the old one. So every publication is a second newer than the one before.
        changed = 1_600_000_000 + self.serial
        for path in (lists / "Packages", self.folder / "dists/noble/Release"):
            os.utime(path, (changed, changed))

    def serve(self) -> None:
        handler = functools.partial(_QuietHandler, directory=str(self.top))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        """The network is gone: the address stays in sources.list, nothing answers there."""

        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_args: object) -> None:
        pass


# A full disk for dpkg: no file it writes may grow above $QA_DISK_FULL blocks of 512 bytes; such a write fails (EFBIG),
# as one on a full disk fails (ENOSPC). Only dpkg: apt's own cache would make apt stop before dpkg starts.
DISK_FULL = "QA_DISK_FULL"

# Seconds that one command of AptRoot may take.
CALL_LIMIT = 600

WRAPPERS = {
    "dpkg": """#!/bin/sh
if [ -z "${{FAKEROOTKEY:-}}" ]; then {under_fakeroot} "$0" "$@"; fi
if [ -n "${{QA_DISK_FULL:-}}" ]; then trap '' XFSZ; ulimit -f "$QA_DISK_FULL"; fi
exec /usr/bin/dpkg --root={root} --admindir={root}/var/lib/dpkg --force-not-root --force-script-chrootless \\
    --log={root}/var/log/dpkg.log --path-include='*' "$@"
""",
    "dpkg-query": """#!/bin/sh
exec /usr/bin/dpkg-query --admindir={root}/var/lib/dpkg "$@"
""",
}
for _command in ("apt-get", "apt-mark", "apt-cache"):
    WRAPPERS[_command] = f"""#!/bin/sh
export APT_CONFIG={{conf}}
rm -f {{root}}/var/cache/apt/pkgcache.bin {{root}}/var/cache/apt/srcpkgcache.bin
""" + ("exec /usr/bin/apt-cache \"$@\"\n" if _command == "apt-cache" else
       f'if [ -z "${{{{FAKEROOTKEY:-}}}}" ]; then {{under_fakeroot}} /usr/bin/{_command} "$@"; fi\n'
       f'exec /usr/bin/{_command} "$@"\n')

APT_CONF = """Dir "{root}/";
Dir::State "var/lib/apt/";
Dir::State::status "{root}/var/lib/dpkg/status";
Dir::Cache "var/cache/apt/";
Dir::Etc "etc/apt/";
Dir::Etc::main "/dev/null";
Dir::Etc::parts "{root}/etc/apt/apt.conf.d";
Dir::Log "var/log/apt/";
Dir::Bin::dpkg "{bin}/dpkg";
Dir::Bin::methods "/usr/lib/apt/methods/";
Dir::Bin::solvers:: "/usr/lib/apt/solvers";
Dir::Bin::planners:: "/usr/lib/apt/planners";
Debug::NoLocking "1";
APT::Sandbox::User "";
Dpkg::Use-Pty "0";
APT::Architecture "amd64";
APT::Architectures {{ "amd64"; }};
APT::Install-Recommends "0";
Acquire::Languages "none";
Acquire::http::Proxy "{nowhere}";
Acquire::https::Proxy "{nowhere}";
Acquire::ftp::Proxy "{nowhere}";
Acquire::http::Proxy::127.0.0.1 "DIRECT";
Acquire::Retries "0";
"""


class AptRoot:
    """The root at `base`, its commands in `base`-bin."""

    wrappers = WRAPPERS

    def __init__(self, base: Path) -> None:
        self.base = base
        self.bin = base.parent / f"{base.name}-bin"
        self.uris: list[str] = []
        for folder in ("var/lib/dpkg/info", "var/lib/dpkg/updates", "var/lib/dpkg/triggers", "var/lib/apt/lists/partial",
                       "var/cache/apt/archives/partial", "var/log/apt", "etc/apt/apt.conf.d", "etc/apt/preferences.d",
                       "etc/apt/sources.list.d", "etc/linuxmint", "tmp", "home"):
            (base / folder).mkdir(parents=True, exist_ok=True)
        for name in ("status", "available"):
            (base / "var/lib/dpkg" / name).touch()
        (base / "etc/linuxmint/info").write_text(LINUX_MINT_INFO, encoding="utf-8")
        self._commands()

    # Where apt's settings and its sources of the test are.
    @property
    def conf(self) -> Path:
        return self.base / "etc/apt/test.conf"

    @property
    def source_list(self) -> Path:
        return self.base / "etc/apt/sources.list"

    def _commands(self) -> None:
        self.bin.mkdir(exist_ok=True)
        for name, text in self.wrappers.items():
            path = self.bin / name
            path.write_text(text.format(root=self.base, bin=self.bin, conf=self.conf, under_fakeroot=UNDER_FAKEROOT),
                            encoding="utf-8")
            path.chmod(0o755)
        self.conf.write_text(APT_CONF.format(root=self.base, bin=self.bin, nowhere=NOWHERE), encoding="utf-8")

    def copy(self, base: Path) -> AptRoot:
        shutil.copytree(self.base, base, symlinks=True)
        root = type(self).__new__(type(self))
        root.base, root.bin, root.uris = base, base.parent / f"{base.name}-bin", self.uris
        root._commands()
        return root

    def sources(self, *repos: Repo) -> None:
        self.source_list.write_text(
            "".join(f"deb [trusted=yes] {repo.uri} noble main\n" for repo in repos), encoding="utf-8")
        self.uris = sorted(repo.uri for repo in repos)

    def assert_only_its_sources(self) -> None:
        """apt here knows the repositories of sources() and no other."""

        listed = self.command("apt-get", "indextargets", "--format", "$(REPO_URI)").stdout.split()
        found = sorted({uri.rstrip("/") for uri in listed})
        if found != self.uris:
            raise AssertionError(f"apt in {self.base} asks {found}, not only the repositories of the test, {self.uris}")

    @property
    def environment(self) -> dict[str, str]:
        return {"PATH": f"{self.bin}:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "APT_CONFIG": str(self.conf), "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8",
                "HOME": str(self.base / "home"), "TMPDIR": str(self.base / "tmp"),
                "http_proxy": NOWHERE, "https_proxy": NOWHERE, "no_proxy": "127.0.0.1",
                "DEBIAN_FRONTEND": "noninteractive"}

    def command(self, *args: str, check: bool = True, **more: str) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(list(args), capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL,
                                env={**self.environment, **more}, timeout=CALL_LIMIT)
        if check and result.returncode != 0:
            raise AssertionError(f"{' '.join(args)}: {result.returncode}\n{result.stdout}{result.stderr}")
        return result

    def apt_get(self, *args: str, check: bool = True, **more: str) -> subprocess.CompletedProcess[str]:
        """apt-get as caramos-ota calls it. An `update` in which a source fails is an error here; apt itself only
        warns about one that it cannot reach."""

        if args[0] == "update":
            args = ("-o", "APT::Update::Error-Mode=any", *args)
        return self.command("apt-get", "-y", "-o", "Dpkg::Options::=--force-confdef", "-o",
                            "Dpkg::Options::=--force-confold", *args, check=check, **more)

    def states(self) -> dict[str, tuple[str, str]]:
        """name → (${db:Status-Abbrev} without its spaces, version) of every package dpkg knows."""

        listing = self.command("dpkg-query", "-W", "-f=${binary:Package}|${db:Status-Abbrev}|${Version}\n").stdout
        found = {}
        for line in listing.splitlines():
            name, abbreviation, number = line.split("|")
            if abbreviation.strip() not in ("un", "pn"):
                found[name] = (abbreviation.strip(), number)
        return found

    def journal(self) -> list[str]:
        return sorted(path.name for path in (self.base / "var/lib/dpkg/updates").iterdir() if path.name.isdigit())

    def leftovers(self, suffix: str) -> list[str]:
        return sorted(str(path.relative_to(self.base)) for path in self.base.rglob(f"*{suffix}"))


class Restart(Exception):
    """os.execv of the restart after the self-update."""


class Engine:
    """caramos-ota's code of this branch, run in this process against an AptRoot."""

    def __init__(self, root: AptRoot, log: Path) -> None:
        self.root, self.log = root, log

    @contextlib.contextmanager
    def running(self, *, repair_raises: bool = False, rollout_url: str = "", disk_full: str = "",
                metered: bool = False) -> Iterator[SimpleNamespace]:
        from caramos_ota import (apt, auto_update, cli, logging_utils, own_apps, release, release_packages, rollout,
                                 stats, unfinished)

        base = self.root.base
        out = SimpleNamespace(output=io.StringIO())
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, {**self.root.environment, rollout.URL_ENV: rollout_url,
                                                             rollout.BUCKET_ENV: "50", DISK_FULL: disk_full}))
            patches = [
                (apt, "DPKG_UPDATES", base / "var/lib/dpkg/updates"),
                (apt, "APT_SOURCES_LIST", base / "etc/apt/sources.list"),
                (apt, "APT_SOURCES_DIR", base / "etc/apt/sources.list.d"),
                (own_apps, "APT_LISTS_DIR", base / "var/lib/apt/lists"),
                # Which series caramos-ota was built for (release.moved_by_mint): what the installed package says.
                (release, "OWN_SOURCE", base / "usr/share/caramos-ota/source/caramos-ppa.sources"),
                (release_packages, "LIST_FILE", base / "usr/lib/python3/dist-packages/caramos_ota/ppa_packages.json"),
                (rollout, "URL", ""), (rollout, "STATE_FILE", base / "tmp/rollout.json"),
                (auto_update, "apt_busy", lambda *_args: False),
                # Not those of the computer that runs the tests.
                (auto_update, "metered", lambda: metered), (auto_update, "battery_low", lambda **_options: False),
                (auto_update, "low_disk", list),
                (unfinished, "is_root", lambda: True),
                (logging_utils, "_log_file", self.log),
                (cli, "update_installed_own_apps",
                 functools.partial(own_apps.update_installed_own_apps, is_root=lambda: True)),
                (cli, "update_installed_app_center", lambda: None),
                (cli, "require_root", lambda: None), (cli, "init_log", lambda: None),
                (cli, "acquire_lock", lambda: None), (cli, "load_state", dict),
                (cli, "save_state", lambda _state: None), (cli, "verify_repo", lambda: None),
                (cli, "detect_caramos", lambda: SimpleNamespace(version="1.7.0")),
                (cli, "detect_updates", lambda *_args, **_kwargs: (SimpleNamespace(release="1.7.0"), [])),
                (cli, "finish_outside_packages", lambda: None),
                (cli.zalo_update, "resume_in_background", lambda: None),
                (stats, "run_from_check", lambda *_args: None),
                (cli.os, "execv", self._restart),
            ]
            if repair_raises:
                patches.append((unfinished, "repair", mock.Mock(side_effect=RuntimeError("made up"))))
            for target, name, value in patches:
                stack.enter_context(mock.patch.object(target, name, value))
            stack.enter_context(contextlib.redirect_stdout(out.output))
            stack.enter_context(contextlib.redirect_stderr(out.output))
            yield out

    @staticmethod
    def _restart(_path: str, arguments: list[str]) -> None:
        raise Restart(arguments)

    def check(self, **options: object) -> tuple[list[int | None], str]:
        """`caramos-ota --check` as the timer runs it, with the restart after a self-update: the exit codes of each
        run (0, or what SystemExit gave), and what it printed and logged."""

        from caramos_ota import cli

        arguments, codes = ["--check"], []
        start = self.log.stat().st_size if self.log.exists() else 0
        with self.running(**options) as out:
            for _round in range(3):
                try:
                    codes.append(cli.main(arguments))
                    break
                except Restart as restart:
                    codes.append(None)
                    arguments = list(restart.args[0][1:])
                except SystemExit as exit_:
                    codes.append(exit_.code)
                    break
        logged = self.log.read_text(encoding="utf-8")[start:] if self.log.exists() else ""
        return codes, out.output.getvalue() + logged

    def prepare_system_update(self) -> tuple[int | None, str]:
        """What the background system update does before its plan (system_update.prepare): its exit code, None when the
        run would go on, and what it logged."""

        from caramos_ota import system_update

        start = self.log.stat().st_size if self.log.exists() else 0
        with self.running(), mock.patch.object(system_update, "INHIBIT", ()):   # there is no logind here
            code = system_update.prepare()
        return code, self.log.read_text(encoding="utf-8")[start:] if self.log.exists() else ""
