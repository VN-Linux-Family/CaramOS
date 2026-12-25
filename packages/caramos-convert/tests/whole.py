"""A whole conversion in a fake root, with the real apt and dpkg, the real caramos-convert and the real caramos-desktop
packages of this checkout (plan-phase-3 Task 9; TC-MS-22, TC-CONV-09). For test_whole.py and test_cuts.py.

The computer is a Linux Mint 22.3 in a folder (aptrepo.Machine): its own dpkg status, sources and apt settings, and the
servers that it knows, which are folders too. The packages of Mint, Ubuntu and Lotus are small ones of fakepkg; CaramOS's
PPA has the .deb files that `make test` built: `caramos-desktop` stamped as pr-checks.yml stamps it
($CARAMOS_DESKTOP_DEBS), `caramos-convert` ($CARAMOS_CONVERT_DEB), and a fake `caramos-artwork`. Two things stand in for
the real ones, and only these two (README.md, "Kiểm thử"):

- caramos-ota (ota_standin.py): the files of the real .deb ($CARAMOS_OTA_DEB), but scripts that work below $DPKG_ROOT;
- around the engine: systemd, logind, Plymouth, Timeshift, the window and the rehearsal, as in engines.py. The rehearsal
  needs real mounts: test_trial_whole.py has it with these same packages.

apt runs under fakeroot, as in test_install.py's RealCase; dpkg gets `--force-not-root --force-script-chrootless`, so
the maintainer scripts run outside a chroot with DPKG_ROOT set, as in the tests of caramos-desktop. Every package of ours
went through fakepkg.failpoints: with QA_KILL_AT=n the n-th counted command of their scripts kills dpkg. With
QA_KILL_RENAME strace kills dpkg itself, right when it renames a file: that is how it puts each file in its place and
writes its own database. The program that apt calls for dpkg (bin/dpkg) then takes the whole engine with it, as a power
cut would.

The engine runs in a process of its own and in a process group of its own, with an environment of its own: no D-Bus of
the person who runs the tests, so that no `dconf` of a maintainer script can reach a session.
"""

from __future__ import annotations

import contextlib
import copy
import functools
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
import unittest
import unittest.mock
from collections.abc import Callable
from pathlib import Path

import cuts
import machines
from aptrepo import LOTUS, MINT, OFFICIAL, OLD_MINT, PPA, UBUNTU, Machine, Repository, upgrade_data, workshop
from computer import ACCOUNT
from engines import OTHERS, EngineComputer
from fakepkg import failpoints, make_deb
from harness import PATH, UNDER_FAKEROOT
from ota_standin import standin

from caramos_convert import checks, cut, engine, mint_upgrade, person, rehearse
from caramos_convert.view import View

DESKTOP_DEBS, OTA_DEB, CONVERT_DEB = "CARAMOS_DESKTOP_DEBS", "CARAMOS_OTA_DEB", "CARAMOS_CONVERT_DEB"
OURS = ("caramos-desktop-cinnamon", "caramos-desktop-xfce", "caramos-settings-common", "caramos-settings-cinnamon",
        "caramos-settings-xfce", "caramos-branding")
CONVERT, OTA, COMMON = "caramos-convert", "caramos-ota", "caramos-settings-common"
CACHE = "var/cache/caramos-convert"
# A yes in the window.
STARTED = {"answer": "start", "snapshot": False}
JOURNAL, MARK = "var/lib/caramos/converting", "run/caramos-convert/converted"
ACCOUNTS = "var/lib/caramos/accounts.json"
LEDGER, RELEASE = "var/lib/caramos-ota/migrations.json", "etc/caramos-release"
FLAG = "var/lib/caramos-ota/dconf-update-pending"
PARTS = "etc/apt/sources.list.d"
# The four files of design 4.6, and the package that owns each.
FOUR = {f"/{PARTS}/caramos-ppa.sources": OTA, "/usr/share/keyrings/caramos-archive-keyring.gpg": OTA,
        f"/{PARTS}/fcitx5-lotus.list": COMMON, "/etc/apt/keyrings/fcitx5-lotus.gpg": COMMON}
# The app that stands in for all of a person's own: Mint's image has it, CaramOS's ISO removes it (design 4.6).
APP = "libreoffice"
# What every Linux Mint 22.3 here has, of what the packages of this checkout and caramos-convert depend on. Versions
# where a package asks for one.
MINT_HAS = {
    "apt": "2.8.3", "dpkg": "1.22.6", "gpgv": "2.4.4", "systemd": "255.4", "init-system-helpers": "1.66ubuntu1",
    "python3": "3.12.3", "python3-apt": "2.7.7", "python3-gi": "3.48.2", "python3-pil": "10.2.0",
    "gir1.2-gtk-3.0": "3.24.41", "gir1.2-gtk-4.0": "4.14.2", "gir1.2-adw-1": "1.5.0", "gir1.2-notify-0.7": "0.8.3",
    "pkexec": "124", "kmod": "31", "ffmpeg": "6.1.1", "patch": "2.7.6", "dconf-cli": "0.40.0",
    "dconf-gsettings-backend": "0.40.0", "libglib2.0-bin": "2.80.0", "plymouth-theme-spinner": "24.004.60",
    "im-config": "0.57", "xfconf": "4.18.1", "xfce4-whiskermenu-plugin": "2.8.3", APP: "24.2.7",
}
EDITIONS = {"cinnamon": ("cinnamon", "Cinnamon"), "xfce": ("xfce4-session", "Xfce")}
# On Ubuntu's server: what CaramOS brings, and what it recommends.
UBUNTU_HAS = (
    "fcitx5", "fcitx5-frontend-gtk2", "fcitx5-frontend-gtk3", "fcitx5-frontend-gtk4", "fcitx5-frontend-qt5",
    "fcitx5-frontend-qt6", "fcitx5-config-qt", "flameshot", "copyq", "copyq-plugins", "ddcutil",
    "fonts-crosextra-carlito", "pst-utils", "hw-probe", "xclip", "fastfetch", "earlyoom", "systemd-zram-generator",
    "ubuntu-drivers-common", "system-config-printer", "nemo-fileroller", "xcape", "xfdashboard", "xfce4-docklike-plugin",
)
# A Mint package with a script: the stage `mint` has a counted command too (kill_at).
SCRIPTED = '#!/bin/sh\nset -e\nif [ "$1" = configure ]; then rm -f "$DPKG_ROOT/var/lib/qa-{name}"; fi\n'
# The environment of the engine: nothing of the person who runs the tests. No D-Bus: a `dconf update` of a maintainer
# script must never reach a running session.
NO_BUS = "unix:path=/nonexistent/caramos-convert-tests"
DPKG = """\
#!/bin/sh
# dpkg in the fake root. Below apt it is in apt's fakeroot already. When a failure point (QA_KILL_AT) or strace
# (QA_KILL_RENAME) has killed it, the power goes out for the whole computer: the engine and everything it started.
# QA_KILL_RENAME="--configure 2 15": the 15th rename of the second call that configures. Each call of a kind has its number
# and an output of strace of its own.
# Outside apt it has a fakeroot of its own, which waits for everything that dpkg has started (harness.UNDER_FAKEROOT): a
# test reads what dpkg says, up to the end.
trace=
for word in "$@"; do
    case $word in
        --unpack | --configure | --purge)
            [ -n "${QA_KILL_RENAME:-}" ] || break
            call=$(( $(cat "$QA_COMPUTER/calls$word" 2>/dev/null || echo 0) + 1 ))
            echo "$call" > "$QA_COMPUTER/calls$word"
            trace="strace -qq -o $QA_COMPUTER/renames$word.$call -e trace=rename,renameat,renameat2"
            [ "${QA_KILL_RENAME% *}" != "$word $call" ] ||
                trace="$trace -e inject=rename,renameat,renameat2:signal=KILL:when=${QA_KILL_RENAME##* }"
            break ;;
    esac
done
if [ -n "${FAKEROOTKEY:-}" ]; then
    $trace /usr/bin/dpkg "$@"
else
    (
        ulimit -n 1024
        UNDER_FAKEROOT $trace /usr/bin/dpkg --force-not-root --force-script-chrootless --path-include='*' \
            --log="$QA_COMPUTER/root/var/log/dpkg.log" "$@"
    )
fi
status=$?
if [ "$status" = 137 ] && [ -n "${QA_KILL_AT:-}${QA_KILL_RENAME:-}" ]; then
    # apt runs dpkg in a session of its own, so the engine is in another process group.
    kill -9 "-$(cat "$QA_COMPUTER/engine")"
    kill -9 0
fi
exit "$status"
""".replace(" UNDER_FAKEROOT ", f" {UNDER_FAKEROOT} ")
APT_GET = '#!/bin/sh\nulimit -n 1024\nexec fakeroot /usr/bin/apt-get "$@"\n'
# The runner of caramos-settings-common (design 4.3), as it is in the root: what it decides for one account at a login,
# and what it writes into that account's stamp then. Nothing when it is not installed or cannot be loaded.
RUNNER = """\
import json, sys
from pathlib import Path

root, stamp_path, desktop = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
if not (root / "etc/X11/Xsession.d/97caramos-user-steps").exists():
    print(json.dumps({"action": None}))
    sys.exit(0)
sys.path.insert(0, str(root / "usr/lib/caramos"))
try:
    from caramos_user_steps.accounts import ACCOUNTS, AccountsError, converting, read_accounts, system_ready
    from caramos_user_steps.decide import CONVERT, RUN, STAMP, Account, decide
    from caramos_user_steps.stamp import Line, parse_stamp
    from caramos_user_steps.steps import find_steps
except Exception as error:
    print(json.dumps({"action": None, "why": repr(error)}))
    sys.exit(0)
stamp = parse_stamp(stamp_path.read_text() if stamp_path.exists() else "")
try:
    accounts = read_accounts(root / ACCOUNTS)
except AccountsError as error:
    accounts = error
steps = find_steps(root / "usr/share/caramos/user-steps", desktop)
newest = max((step.number for step in steps), default=0)
decision = decide(stamp=stamp, latest=newest, account=Account(int(sys.argv[4]), "lan", desktop), home_older=False,
                  accounts=accounts, ready=system_ready(root), converting=converting(root))
valid = None if isinstance(accounts, AccountsError) else accounts
if decision.action in (CONVERT, RUN, STAMP):
    if valid is not None:
        stamp.add_accounts(valid.id)
    stamp.desktops[desktop] = Line(newest)
    stamp_path.write_text(stamp.text())
print(json.dumps({"action": decision.action, "why": decision.why, "id": valid.id if valid else None}))
"""


def given(variable: str) -> Path:
    """A file that `make test` built; the calling test skips without it, and fails in CI."""
    value = os.environ.get(variable)
    if not value:
        if os.environ.get("CI"):
            raise AssertionError(f"{variable} is not set: `make test` sets it")
        raise unittest.SkipTest(f"{variable} is not set: run `make test`, which builds the .deb files")
    return Path(value).resolve(strict=True)


@functools.cache
def ours() -> dict[str, Path]:
    """Our packages, each through fakepkg.failpoints: name -> .deb."""
    found, folder = {}, workshop() / "ours"
    for name in OURS:
        debs = sorted(given(DESKTOP_DEBS).glob(f"{name}_*_all.deb"))
        if len(debs) != 1:
            raise AssertionError(f"{DESKTOP_DEBS} has {len(debs)} .deb files of {name}")
        found[name] = debs[0]
    ota, found[CONVERT] = given(OTA_DEB), given(CONVERT_DEB)
    folder.mkdir()
    found[OTA] = standin(ota, folder)
    return {name: failpoints(deb, folder) for name, deb in found.items()}


def control(deb: Path, field: str) -> str:
    return subprocess.run(["dpkg-deb", "-f", str(deb), field], capture_output=True, text=True, check=True).stdout.strip()


def fake(name: str, version: str = "1", *, depends: str = "", files: dict[str, str] | None = None,
         scripted: bool = False) -> Path:
    """A package of somebody else's, with one file of its own and `files`."""
    key = (name, version, depends, tuple(sorted((files or {}).items())), scripted)
    if key in _FAKES:
        return _FAKES[key]
    folder = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=workshop()))
    scripts = {"postinst": SCRIPTED.format(name=name)} if scripted else {}
    made = make_deb(folder, name, {f"/usr/share/qa/{name}": f"{name} {version}\n", **(files or {})}, version=version,
                    depends=depends, **scripts)
    _FAKES[key] = failpoints(made, folder) if scripted else made
    return _FAKES[key]


_FAKES: dict[tuple, Path] = {}


class Whole(EngineComputer):
    """A Linux Mint 22.3 of one edition, with caramos-convert installed and the person `lan` logged in. `release`: an
    older one, which goes to 22.3 first (Task 5)."""

    def __init__(self, base: Path, *, edition: str = "cinnamon", release: str = "22.3",
                 window: dict[str, list] | None = None, at_home: bool | str = True) -> None:
        self.base = base.resolve()
        self.edition = edition
        self.machine = machine = Machine(self.base)
        self.root = machine.root
        self.view = View(self.root, self.root / CACHE)
        self.at_home = at_home
        self.stamp = self.base / "stamp-lan"
        self.environment = {
            "PATH": f"{self.base}/bin:{PATH}", "QA_COMPUTER": str(self.base), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
            "TMPDIR": str(self.root / "tmp"), "HOME": str(self.base / "home"), "DBUS_SYSTEM_BUS_ADDRESS": NO_BUS,
        }
        (self.base / "home").mkdir()
        (self.base / "bin").mkdir()
        for name, text in (("dpkg", DPKG), ("apt-get", APT_GET)):
            self.program(name, text)
        for name in ("systemctl", "systemd-inhibit", "plymouth", "timeshift", "sync", "window", "rehearse", "sleep"):
            self.program(name, OTHERS)
        self.plan(system_update=[], timeshift_fails=False, window_loads=0, rehearsal=[], rehearsal_takes=0)
        self.window(window if window is not None else {"offer": [STARTED]})
        with open(self.root / "etc/apt/apt.conf.d/99test", "a", encoding="utf-8") as conf:
            conf.write(f'Dir::Bin::dpkg "{self.base}/bin/dpkg";\n')
        self._servers()
        self._mint(edition)
        if release != "22.3":
            self._older(release)
        # The account is the one who runs the tests, so that its home belongs to it (homes.py looks).
        self.write("/etc/passwd", f"root:x:0:0::/root:/bin/sh\nlan:x:{ACCOUNT}:{ACCOUNT}:Lan:/home/lan:/bin/bash\n")
        (self.root / "home/lan").mkdir(parents=True)
        (self.root / "run").mkdir()
        self.dpkg_ok("--install", str(ours()[CONVERT]))
        self.trusted()

    def window(self, rules: dict[str, list]) -> None:
        """Nobody presses "Thử lại" when it stays half: the run ends, and the test sees why."""
        super().window({"result:half": ["close"]} | rules)

    def twin(self, base: Path) -> Whole:
        """The same computer once more, as it is now, in another folder. Both read the same servers."""
        base = base.resolve()
        shutil.copytree(self.base, base, symlinks=True, ignore=lambda folder, _: ["net"] if Path(folder) == self.base else [])
        other = copy.copy(self)
        other.base, other.root, other.stamp = base, base / "root", base / self.stamp.name
        other.view = View(other.root, other.root / CACHE)
        other.environment = {name: value.replace(str(self.base), str(base)) for name, value in self.environment.items()}
        other.machine = copy.copy(self.machine)
        other.machine.root, other.machine.log = other.root, base / "requests"
        for name in ("root/etc/apt/apt.conf.d/99test", "methods/http", "methods/https"):
            text = (base / name).read_text(encoding="utf-8").replace(str(self.base), str(base))
            (base / name).write_text(text.replace(f"'{base}/net'", f"'{self.machine.net}'"), encoding="utf-8")
        return other

    def program(self, name: str, text: str) -> None:
        path = self.base / "bin" / name
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def plan(self, **changes: object) -> None:
        path = self.base / "plan"
        plan = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        path.write_text(json.dumps(plan | changes), encoding="utf-8")

    def write(self, path: str, content: str | bytes, mode: int = 0o644) -> Path:
        return self.machine.write(path, content, mode)

    def read(self, path: str) -> str | None:
        target = self.root / path.lstrip("/")
        return target.read_text(encoding="utf-8") if target.exists() else None

    # --- the world

    def _servers(self) -> None:
        machine = self.machine
        mint = machine.repository(MINT, "zena", origin="linuxmint")
        ubuntu = machine.repository(UBUNTU, "noble", origin="Ubuntu")
        ppa = machine.repository(PPA, "noble")
        lotus = machine.repository(LOTUS, "noble")
        for edition, (session, _) in EDITIONS.items():
            mint.add(session, deb=fake(session))
            mint.add(f"mint-meta-{edition}", depends=session, deb=fake(f"mint-meta-{edition}", depends=session))
        for name in ("nemo", "cinnamon-l10n"):
            mint.add(name, deb=fake(name))
        for name in UBUNTU_HAS:
            ubuntu.add(name, deb=fake(name))
        lotus.add("fcitx5-lotus", depends="fcitx5", deb=fake("fcitx5-lotus", depends="fcitx5"))
        for name, deb in ours().items():
            if name != CONVERT:
                version, depends = control(deb, "Version"), control(deb, "Depends")
                others = [(field, control(deb, field)) for field in ("Pre-Depends", "Breaks", "Conflicts", "Replaces", "Provides")]
                ppa.add(name, version, depends=depends, recommends=control(deb, "Recommends"), deb=deb,
                        fields="".join(f"{field}: {value}\n" for field, value in others if value))
        # caramos-settings-xfce goes with no older plugin.
        for name, version in (("caramos-artwork", "0.1"), ("xfce4-caramos-plugin", "2.21")):
            ppa.add(name, version, deb=fake(name, version))
        machine.publish()
        machine.write(f"/{PARTS}/{OFFICIAL}", f"deb [trusted=yes] {MINT} zena main\n\ndeb [trusted=yes] {UBUNTU} noble main\n")
        machine.write("/etc/apt/sources.list", "#deb cdrom:[Linux Mint 22.3]/ noble main\n")

    def _mint(self, edition: str) -> None:
        session, title = EDITIONS[edition]
        self.release(edition, "22.3", base_files=machines.BASE_FILES["22.3"], info="2025.11.11", session="1")
        for name, version in MINT_HAS.items():
            self.machine.installed(name, version)

    def release(self, edition: str, release: str, *, base_files: str, info: str, session: str) -> None:
        """Mint's two files of a release, owned as on a real Mint: os-release by base-files, the info file, a
        configuration file, by mint-info-<edition>."""
        name, title = EDITIONS[edition]
        machines.mint(self.root, release, title)
        machine = self.machine
        info_bytes = (self.root / "etc/linuxmint/info").read_bytes()
        system = (self.root / "usr/lib/os-release").read_bytes()
        machine.installed("base-files", base_files)
        machine.write("/var/lib/dpkg/info/base-files.list", "/.\n/usr\n/usr/lib\n/usr/lib/os-release\n")
        machine.write("/var/lib/dpkg/info/base-files.md5sums", f"{hashlib.md5(system).hexdigest()}  usr/lib/os-release\n")
        machine.installed(f"mint-info-{edition}", info,
                          fields=f"Conffiles:\n /etc/linuxmint/info {hashlib.md5(info_bytes).hexdigest()}\n")
        machine.write(f"/var/lib/dpkg/info/mint-info-{edition}.list", "/.\n/etc\n/etc/linuxmint\n/etc/linuxmint/info\n")
        machine.installed(name, session)
        machine.installed(f"mint-meta-{edition}", depends=name)

    def _older(self, release: str) -> None:
        """That release instead, with Mint's own data for the way to 22.3 (Task 5) on Mint's server, and gdebi, which Mint's
        list takes away. The new mint-info package has a script of its own: the stage `mint` has a command that kill_at
        counts."""
        machine, edition = self.machine, self.edition
        session, title = EDITIONS[edition]
        codename = machines.RELEASES[release][0]
        old = machine.repositories[OLD_MINT] = Repository(machine.net, MINT, codename, origin="linuxmint")
        new = machine.repositories[MINT]
        data = upgrade_data(f"deb [trusted=yes] {MINT} zena main\n\ndeb [trusted=yes] {UBUNTU} noble main\n")
        for repository in (old, new):
            repository.add("mint-upgrade-info", "1.3.0", deb=data)
        for name in ("xapp-ora-thumbnailer", "power-profiles-daemon", "mint-backgrounds-wallpapers", "captain", "fingwit"):
            new.add(name, deb=fake(name))
        info, system = machines.texts("22.3", title)
        versions = {"base-files": (machines.BASE_FILES[release], machines.BASE_FILES["22.3"]),
                    f"mint-info-{edition}": ("2024.11.20", "2025.11.11"), session: (f"1+{codename}", "2+zena")}
        files = {"base-files": {"/usr/lib/os-release": system}, f"mint-info-{edition}": {"/etc/linuxmint/info": info}}
        for name, (before, after) in versions.items():
            old.add(name, before, deb=fake(name, before))
            new.add(name, after, deb=fake(name, after, files=files.get(name), scripted=name.startswith("mint-info")))
        self.release(edition, release, base_files=versions["base-files"][0], info=versions[f"mint-info-{edition}"][0],
                     session=versions[session][0])
        old.add("gdebi", deb=fake("gdebi"))
        machine.installed("gdebi")
        machine.publish()
        machine.source(OFFICIAL, f"deb [trusted=yes] {MINT} {codename} main\n\ndeb [trusted=yes] {UBUNTU} noble main\n")

    def trusted(self) -> None:
        """The servers of the tests sign nothing: caramos-convert's copies of the sources trust them as they are."""
        share = self.root / "usr/share/caramos-convert/apt"
        for path in share.iterdir():
            data = path.read_bytes()
            if path.suffix == ".gpg":
                data = b""
            else:
                data = data.replace(b"Types: deb\n", b"Types: deb\nTrusted: yes\n").replace(b"deb [", b"deb [trusted=yes ")
            path.write_bytes(data)

    def offline(self) -> None:
        """No server answers any more. The folder of the servers stays: a twin may read it."""
        for name in ("http", "https"):
            path = self.base / "methods" / name
            path.write_text(path.read_text(encoding="utf-8").replace(f"'{self.machine.net}'", "'/nonexistent'"),
                            encoding="utf-8")

    # --- dpkg and the engine

    def dpkg(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([str(self.base / "bin/dpkg"), f"--root={self.root}", "--force-confdef", "--force-confold",
                               *args], env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              check=False)

    def dpkg_ok(self, *args: str) -> None:
        done = self.dpkg(*args)
        if done.returncode:
            raise AssertionError(f"dpkg {' '.join(args)}: {done.returncode}\n{done.stdout}{done.stderr}")

    def apt(self, *args: str) -> subprocess.CompletedProcess[str]:
        """apt-get of the computer itself, with its own sources."""
        settings = self.root / "etc/apt/apt.conf.d/99test"
        return subprocess.run([str(self.base / "bin/apt-get"), "-c", str(settings), "-o", f"Dir={self.root}/", "-y", *args],
                              env=self.environment | {"DEBIAN_FRONTEND": "noninteractive"}, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, check=False)

    def engine(self, *argv: str, environment: dict[str, str] | None = None) -> int:
        """engine.main() as in the unit, with nothing of this process's environment."""
        def find(asked_by: int | None) -> person.Person | None:
            path = self.base / "asked"
            first = not path.exists()
            with open(path, "a", encoding="utf-8") as file:
                file.write(f"{asked_by}\n")
            return person.Person(ACCOUNT, "lan", {}) if self.at_home is True or self.at_home and first else None

        with (
            unittest.mock.patch.dict(os.environ, self.environment | {"INVOCATION_ID": "1"} | (environment or {}),
                                     clear=True),
            unittest.mock.patch.object(person, "find", find),
            unittest.mock.patch.object(person, "window_command", lambda *_: [str(self.base / "bin/window")]),
            unittest.mock.patch.object(checks, "_file_system", lambda _: (1, 10**12)),
            unittest.mock.patch.object(engine, "PAUSE", 0.05),
            unittest.mock.patch.object(rehearse, "command", self.rehearsal),
        ):
            return engine.main(list(argv), root=self.root)

    def start(self, *argv: str, cut_at: str = "", kill_at: int | None = None, kill_rename: str = "",
              **how: object) -> int:
        """An engine in a process and a process group of its own: its number. `kill_at`: QA_KILL_AT. `kill_rename`:
        QA_KILL_RENAME, `--unpack 2 57` is the 57th time that dpkg itself renames a file in its second call that unpacks."""
        child = os.fork()
        if child == 0:
            status = 99
            try:
                os.setpgid(0, 0)
                (self.base / "engine").write_text(str(os.getpid()), encoding="ascii")
                cut.start_counting()
                out = os.open(self.base / "output", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
                os.dup2(out, 1)
                os.dup2(out, 2)
                os.closerange(3, 256)
                more = {cut.VARIABLE: cut_at} | ({"QA_KILL_AT": str(kill_at)} if kill_at is not None else {})
                more |= {"QA_KILL_RENAME": kill_rename} if kill_rename else {}
                status = self.engine(*argv, environment=more, **how)
                (self.base / "passed").write_text(json.dumps(cut.passed), encoding="utf-8")
            except BaseException:
                traceback.print_exc()
            finally:
                sys.stdout.flush()
                os._exit(status)
        return child

    def wait(self, child: int, seconds: float = 150) -> int:
        try:
            return super().wait(child, seconds)
        finally:
            self.end_leftovers()

    def end_leftovers(self) -> None:
        """What a power cut would have ended too: a server of fakeroot (faked) after a kill, which leaves its process
        group."""
        for _ in range(50):
            found = running(self.base)
            if not found:
                return
            for pid in found:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            time.sleep(0.02)
        raise AssertionError(f"processes of {self.base} do not end")

    def counted(self) -> int:
        """How many commands of our scripts a run counted (QA_KILL_AT)."""
        path = self.root / "tmp/caramos-qa-count"
        return int(path.read_text(encoding="ascii")) if path.exists() else 0

    def renames(self) -> dict[str, int]:
        """How many files dpkg itself renamed in each of its calls, of a run with `kill_rename`: `--configure 2` -> 27."""
        return {path.name.removeprefix("renames").replace(".", " "):
                sum(line.startswith("rename") for line in path.read_text(encoding="utf-8").splitlines())
                for path in self.base.glob("renames--*")}

    def passed(self) -> dict[str, int]:
        """How often the last engine that ended by itself came to each point of cut.py."""
        return json.loads((self.base / "passed").read_text(encoding="utf-8"))

    def restart(self) -> None:
        """A new start of the computer: /run is a tmpfs, and the locks of the engine that is gone are let go."""
        shutil.rmtree(self.root / "run")
        (self.root / "run").mkdir()

    def reboots(self) -> int:
        return sum(1 for note in self.notes() if note["command"] == ["systemctl", "--no-block", "reboot"])

    # --- what is there

    def states(self) -> dict[str, str]:
        """dpkg's view of every package: `ii`, `rc`…"""
        shown = subprocess.run(["dpkg-query", f"--admindir={self.root / 'var/lib/dpkg'}", "--show",
                                "--showformat=${Package}\t${db:Status-Abbrev}\n"], capture_output=True, text=True,
                               check=True)
        return dict(line.rstrip().split("\t") for line in shown.stdout.splitlines())

    def owner(self, path: str) -> str:
        shown = subprocess.run(["dpkg-query", f"--admindir={self.root / 'var/lib/dpkg'}", "--search", path],
                               capture_output=True, text=True, check=False)
        return shown.stdout.partition(":")[0] if shown.returncode == 0 else ""

    def manual(self) -> set[str]:
        """What apt's autoremove never takes."""
        path = self.root / "var/lib/apt/extended_states"
        marks = path.read_text(encoding="utf-8") if path.exists() else ""
        automatic = {stanza.split("\n")[0].partition(": ")[2] for stanza in marks.split("\n\n") if "Auto-Installed: 1" in stanza}
        return {name for name, state in self.states().items() if state == "ii"} - automatic

    def login(self, desktop: str = "") -> dict:
        """The runner at a login of `lan`, as it is in the root now."""
        shown = subprocess.run([sys.executable, "-I", "-B", "-c", RUNNER, str(self.root), str(self.stamp),
                                desktop or self.edition, str(ACCOUNT)], capture_output=True, text=True, check=True)
        return json.loads(shown.stdout)

    def end_state(self) -> dict[str, object]:
        """What a conversion leaves, without what is another one in every run: the times, the id of the conversion, the
        log, the cache, the lists, a counter of the tests. Of dpkg's own folder everything counts but its locks, the
        copies of its files before their last write, and what it has yet to take in (updates/), which the next call of
        dpkg does: status and diversions on their own, the rest as files (info/, alternatives/, triggers/, statoverride)."""
        dpkg = "var/lib/dpkg/"
        left_out = ("tmp/", "var/log/", CACHE, "var/lib/apt/lists/", "var/cache/apt/", "run/", "etc/apt/apt.conf.d/99test",
                    *(dpkg + name for name in ("status", "diversions", "lock", "triggers/Lock", "updates/", "available",
                                                "statoverride-old", "tmp.ci", "reassemble")))
        files = {}
        for name, (mode, _, content) in cuts.tree(self.root, *left_out).items():
            if name == ACCOUNTS and isinstance(content, bytes):
                accounts = json.loads(content)
                content = json.dumps({key: value for key, value in accounts.items() if key not in ("id", "recorded_at")},
                                     sort_keys=True).encode()
            elif name == LEDGER and isinstance(content, bytes):
                content = re.sub(rb'"(applied_at|at)": "[^"]*"', rb'"\1": ""', content)
            elif name == FLAG:
                # Only whether it is there counts; caramos-settings-common writes a word into it, caramos-convert none.
                content = b""
            elif name.startswith("var/lib/dpkg/triggers/") and isinstance(content, bytes):
                # A set of interests in files and names: dpkg writes them in the order in which their packages came.
                content = b"\n".join(sorted(content.splitlines()))
            elif name.startswith("var/lib/apt/extended_states") and isinstance(content, bytes):
                # apt adds each package at the end, so the order tells in how many calls they came.
                content = b"\n\n".join(sorted(stanza.strip() for stanza in content.split(b"\n\n") if stanza.strip()))
            files[name] = (mode, content)
        status = (self.root / "var/lib/dpkg/status").read_text(encoding="utf-8")
        # dpkg keeps a line for a package that it has refused, or whose purge was cut at its last step, and drops it when it
        # writes the file the next time.
        stanzas = sorted(stanza.strip() for stanza in status.split("\n\n")
                         if stanza.strip() and not re.search(r"^Status: \w+ ok not-installed$", stanza, re.MULTILINE))
        return {"files": files, "status": stanzas, "diversions": self.read("/var/lib/dpkg/diversions")}


def running(base: Path) -> list[int]:
    """The processes of the computer in that folder, without this one: found by the variable that each of them has, never
    by its command line."""
    mine, found = f"QA_COMPUTER={base}".encode(), []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit() and int(entry.name) != os.getpid():
            with contextlib.suppress(OSError):
                if mine in (entry / "environ").read_bytes().split(b"\0"):
                    found.append(int(entry.name))
    return found


def processes(base: Path, *others: int) -> list[str]:
    """What runs of that computer, and the processes `others`, for a failure that one can read, children below their
    parents: number, state, the function of the kernel that it waits in, command line, and its pipes. Who waits for the
    end of a pipe waits for everybody who has the same one."""
    rows: dict[int, tuple[int, str]] = {}
    for pid in {*running(base), *others}:
        folder = Path("/proc", str(pid))
        # One that has ended meanwhile has none of these files.
        with contextlib.suppress(OSError):
            state, parent = (folder / "stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()[:2]
            words = os.fsdecode((folder / "cmdline").read_bytes()).replace("\0", " ").strip()
            rows[pid] = int(parent), (f"{pid} {state} {(folder / 'wchan').read_text(encoding='ascii') or '-'} {words[:300]},"
                                      f" pipes {_pipes(folder / 'fd') or '-'}")

    def below(parent: int, depth: int) -> list[str]:
        return [line for pid in sorted(rows) if rows[pid][0] == parent
                for line in ("  " * depth + rows[pid][1], *below(pid, depth + 1))]

    tops = sorted({parent for parent, _ in rows.values() if parent not in rows})
    return [line for parent in tops for line in below(parent, 0)]


def _pipes(folder: Path) -> str:
    """`1=pipe:[123] 2=pipe:[124]`"""
    found = {}
    for entry in folder.iterdir():
        # The descriptor with which this process reads its own folder is closed by now.
        with contextlib.suppress(OSError):
            found[int(entry.name)] = os.readlink(entry)
    return " ".join(f"{number}={what}" for number, what in sorted(found.items()) if what.startswith("pipe:"))


def differences(one: dict, other: dict) -> list[str]:
    """Of two end_state()s, in a few words each, for a failure that one can read."""
    found = []
    for name in sorted(set(one["files"]) | set(other["files"])):
        a, b = one["files"].get(name), other["files"].get(name)
        if a != b:
            found.append(f"{name}: {'missing' if a is None else a[0]} / {'missing' if b is None else b[0]}"
                         + (" (content)" if a and b and a[0] == b[0] else "") + _lines(a, b))
    a, b = ({stanza.splitlines()[0]: stanza.splitlines() for stanza in state["status"]} for state in (one, other))
    for package in sorted(set(a) | set(b)):
        before, after = a.get(package, []), b.get(package, [])
        lines = [f"- {line}" for line in before if line not in after] + [f"+ {line}" for line in after if line not in before]
        if before != after:
            found.append(f"status, {package}: {'; '.join(lines) or 'the order'}")
    if one["diversions"] != other["diversions"]:
        found.append("diversions differ")
    return found


def _lines(one: tuple | None, other: tuple | None) -> str:
    """Of a short text file with other content: the lines that only one of the two has."""
    if not (one and other and isinstance(one[1], bytes) and isinstance(other[1], bytes)) or len(one[1] + other[1]) > 8192:
        return ""
    a, b = (entry[1].decode(errors="replace").splitlines() for entry in (one, other))
    lines = [f"-{line}" for line in a if line not in b] + [f"+{line}" for line in b if line not in a]
    return f": {' '.join(lines[:6]) or 'the order of the lines'}"


def fresh_folder(cleanup: Callable[..., object], prefix: str) -> Path:
    """`cleanup` is addCleanup of the test, or addClassCleanup."""
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    cleanup(shutil.rmtree, folder, ignore_errors=True)
    return folder
