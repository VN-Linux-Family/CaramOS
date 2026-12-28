"""Small apt repositories, and a computer that reads them: what the tests of caramos_convert.view, checks and offer run
the real apt-get, apt-cache and dpkg against.

Nothing here reaches a server, and the apt of this computer is never read. The computer is a folder with its own dpkg
status, sources and apt settings, and that is apt's `Dir`. Its sources have the addresses that they have on a real one
(https://ppa.launchpadcontent.net/...), because those addresses are what caramos_convert decides by. They are served by
METHOD, which stands in for apt's http and https and reads a folder instead of the network. A server without a folder is
one that does not answer. As with a `copy:` source, and unlike a `file:` one, apt copies what it installs into its cache.
"""

from __future__ import annotations

import atexit
import functools
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import machines
from fakepkg import make_deb
from harness import PATH

PACKAGE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_DIR / "src"))

from caramos_convert.view import View  # noqa: E402 (src/ is on no path by itself)

# The text files of Mint's mint-upgrade-info 1.3.0 for 22, 22.1 and 22.2.
UPGRADE_INFO = PACKAGE_DIR / "tests/data/mint-upgrade-info"
APT_METHODS = Path("/usr/lib/apt/methods")
MINT = "http://packages.linuxmint.com"
UBUNTU = "http://archive.ubuntu.com/ubuntu"
PPA = "https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu"
LOTUS = "https://fcitx5-lotus.pages.dev/apt/noble"
LOTUS_27 = "https://fcitx5-lotus.pages.dev/apt/resolute"
FOREIGN = "https://apps.example.org/deb"
# The key in Machine.repositories of the release that an older Mint has.
OLD_MINT = f"{MINT} older"
# Versions of 22.1 and of 22.3; base-files has its own for each release.
OLDER = {"base-files": ("", machines.BASE_FILES["22.3"]), "mint-info-cinnamon": ("2024.11.20", "2025.11.11"),
         "cinnamon": ("6.4.14+xia", "6.6.9+zena")}
# Ubuntu 26.04's, with a solver of its own. Linux Mint 22, the only one that this program converts, has apt 2.
APT_3 = int(subprocess.run(["apt-get", "--version"], capture_output=True, text=True, check=True).stdout.split()[1].split(".")[0]) >= 3
# Where Mint's own program for software sources writes; people choose a mirror there.
OFFICIAL = "official-package-repositories.list"

# apt starts each method in every simulation too, only to ask what it can do. A shell answers that in no time; python
# takes over when apt wants a file.
METHOD = """\
#!/bin/sh
printf '100 Capabilities\\nVersion: 1.0\\nSingle-Instance: true\\n\\n'
IFS= read -r line || exit 0
exec /usr/bin/python3 -IS '{server}' '{net}' '{log}' "$line"
"""
SERVER = """\
import hashlib, os, signal, sys

signal.signal(signal.SIGINT, signal.SIG_DFL)
net, log, head = sys.argv[1:]

def say(head, **fields):
    lines = [f"{name.replace('_', '-')}: {value}\\n" for name, value in fields.items()]
    sys.stdout.write("".join([head, "\\n", *lines, "\\n"]))
    sys.stdout.flush()

def answer(uri, target):
    with open(log, "a") as file:
        file.write(uri + "\\n")
    path = uri.partition("://")[2]
    host = path.partition("/")[0].rpartition("@")[2]
    path = os.path.join(net, host, path.partition("/")[2])
    if not os.path.isdir(os.path.join(net, host)):
        say("400 URI Failure", URI=uri, Message="Could not resolve host", Transient_Failure="true", FailReason="ResolveFailure")
    elif not os.path.isfile(path):
        say("400 URI Failure", URI=uri, Message="404  Not Found", FailReason="HttpError404")
    else:
        with open(path, "rb") as file:
            data = file.read()
        say("200 URI Start", URI=uri, Size=len(data))
        with open(target, "wb") as file:
            file.write(data)
        say("201 URI Done", URI=uri, Filename=target, Size=len(data), Checksum_FileSize_Hash=len(data),
            SHA256_Hash=hashlib.sha256(data).hexdigest())

fields = {}
for line in sys.stdin:
    name, _, value = line.rstrip("\\n").partition(": ")
    if value:
        fields.setdefault(name, value)
    elif name:
        head = name
    else:
        if head.startswith("600"):
            answer(fields["URI"], fields["Filename"])
        fields = {}
"""


@functools.cache
def workshop() -> Path:
    """One folder for all tests of this process, for what is slow to make and always the same."""
    folder = Path(tempfile.mkdtemp(prefix="caramos-convert-repo-"))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    return folder


@functools.cache
def _deb(name: str, version: str, depends: str) -> Path:
    # A folder for each: the name of the file does not say what it depends on, so one test would change the package of another.
    folder = Path(tempfile.mkdtemp(dir=workshop()))
    return make_deb(folder, name, {f"/usr/share/qa/{name}": f"{name} {version}\n"}, version=version, depends=depends)


@functools.cache
def _size(deb: Path) -> str:
    """The installed size that the file says, in KiB. Empty when it says none."""
    return subprocess.run(["dpkg-deb", "--field", str(deb), "Installed-Size"], capture_output=True, text=True,
                          check=True).stdout.strip()


@functools.cache
def upgrade_data(sources: str, target: str = "zena") -> Path:
    """Mint's package mint-upgrade-info as 1.3.0 is: one folder for three releases, with this text as the new list."""
    names = {name: (UPGRADE_INFO / name).read_text(encoding="utf-8") for name in ("info", "additions", "removals", "blacklist")}
    names["info"] = names["info"].replace("target_codename = zena", f"target_codename = {target}")
    folder = "/usr/share/mint-upgrade-info"
    files = {f"{folder}/wilma/{name}": text for name, text in names.items()}
    files |= {f"{folder}/wilma/{OFFICIAL}": sources, f"{folder}/xia": ("wilma",), f"{folder}/zara": ("wilma",)}
    return make_deb(Path(tempfile.mkdtemp(dir=workshop())), "mint-upgrade-info", files, version="1.3.0")


@functools.cache
def signing_key() -> Path:
    """The public key that signs the repositories of CaramOS and Lotus; its folder is a GNUPGHOME with the secret one."""
    home = workshop() / "gpg"
    home.mkdir(mode=0o700)
    atexit.register(subprocess.run, ["gpgconf", "--homedir", str(home), "--kill", "all"], capture_output=True)
    _gpg(home, "--passphrase", "", "--quick-gen-key", "Test <test@example.org>", "ed25519", "sign", "never")
    _gpg(home, "--output", str(home / "key.gpg"), "--export")
    return home / "key.gpg"


def _gpg(home: Path, *args: str) -> None:
    subprocess.run(["gpg", "--homedir", str(home), "--batch", "--yes", "--pinentry-mode", "loopback", *args],
                   capture_output=True, check=True)


class Repository:
    """`<uri> <suite> main`, and other components when a package is in one, on a made-up server. A signed one is signed with
    signing_key()."""

    def __init__(self, net: Path, uri: str, suite: str, *, signed: bool = False, origin: str = "") -> None:
        self.folder = net / uri.partition("://")[2]
        self.uri, self.suite, self.signed, self.origin = uri, suite, signed, origin or uri.split("/")[2]
        self.stanzas: dict[tuple[str, str], str] = {}
        self.components: dict[tuple[str, str], str] = {}

    def add(self, name: str, version: str = "1", *, depends: str = "", recommends: str = "", kib: int = 0,
            fields: str = "", deb: Path | None = None, component: str = "main") -> None:
        """A package, also a newer version of one that is there. `kib` is the installed size that apt is told instead of
        the one in the file. apt takes the installed package for another build of the version then, and installs it again
        each time: dpkg unpacks it over itself, and calls its postrm. `deb` is a file that somebody else made, with the
        same name, version and depends."""
        deb = deb or _deb(name, version, depends)
        size = kib or _size(deb)
        pool = self.folder / "pool"
        pool.mkdir(parents=True, exist_ok=True)
        shutil.copy(deb, pool / f"{name}_{version}_all.deb")
        data = deb.read_bytes()
        self.components[name, version] = component
        self.stanzas[name, version] = "".join((
            f"Package: {name}\nVersion: {version}\nArchitecture: all\nMaintainer: test <test@example.org>\n",
            f"Installed-Size: {size}\n" if size else "",
            f"Depends: {depends}\n" if depends else "",
            f"Recommends: {recommends}\n" if recommends else "",
            fields,
            f"Filename: pool/{name}_{version}_all.deb\nSize: {len(data)}\nSHA256: {hashlib.sha256(data).hexdigest()}\n",
            "Description: fake\n",
        ))

    def publish(self) -> Repository:
        dists = self.folder / "dists" / self.suite
        components = sorted({"main", *(self.components[key] for key in self.stanzas)})
        sums = ""
        for component in components:
            packages = dists / component / "binary-amd64/Packages"
            packages.parent.mkdir(parents=True, exist_ok=True)
            stanzas = [stanza for key, stanza in self.stanzas.items() if self.components[key] == component]
            packages.write_text("\n".join(stanzas), encoding="utf-8")
            data = packages.read_bytes()
            sums += f" {hashlib.sha256(data).hexdigest()} {len(data)} {component}/binary-amd64/Packages\n"
        (dists / "Release").write_text(
            f"Origin: {self.origin}\nLabel: {self.origin}\nSuite: {self.suite}\nCodename: {self.suite}\n"
            f"Date: Tue, 22 Dec 2026 10:00:00 UTC\nArchitectures: amd64\nComponents: {' '.join(components)}\nSHA256:\n{sums}",
            encoding="utf-8",
        )
        if self.signed:
            _gpg(signing_key().parent, "--output", str(dists / "InRelease"), "--clearsign", str(dists / "Release"))
        return self


class Machine:
    """A Linux Mint 22.3 with an apt of its own, and the servers that it knows. `with_caramos` fills them: Mint and Ubuntu,
    CaramOS's PPA and Lotus."""

    def __init__(self, base: Path) -> None:
        base = base.resolve()
        self.root, self.net, self.log = base / "root", base / "net", base / "requests"
        self.net.mkdir(parents=True)
        self.repositories: dict[str, Repository] = {}
        for folder in ("var/lib/dpkg/info", "var/lib/dpkg/updates", "var/lib/dpkg/triggers", "var/lib/apt/lists/partial",
                       "var/cache/apt/archives/partial", "var/log/apt", "etc/apt/sources.list.d", "etc/apt/apt.conf.d",
                       "etc/apt/preferences.d", "etc/apt/keyrings", "etc/apt/trusted.gpg.d", "usr/share/keyrings",
                       "usr/share/caramos-convert/apt", "boot", "tmp"):
            (self.root / folder).mkdir(parents=True, exist_ok=True)
        for name in ("status", "available", "lock", "lock-frontend"):
            (self.root / "var/lib/dpkg" / name).touch()
        (self.root / "var/lib/dpkg/info/format").write_text("1\n", encoding="utf-8")
        machines.mint(self.root)
        methods = base / "methods"
        methods.mkdir()
        for method in APT_METHODS.iterdir():
            if method.name not in ("http", "https"):
                (methods / method.name).symlink_to(method)
        server = base / "server.py"
        server.write_text(SERVER, encoding="utf-8")
        for name in ("http", "https"):
            (methods / name).write_text(METHOD.format(server=server, net=self.net, log=self.log), encoding="utf-8")
            (methods / name).chmod(0o755)
        self.write("/etc/passwd", "root:x:0:0:root:/root:/bin/bash\n")
        # What a computer sets in /etc/apt/apt.conf.d, and what lets dpkg work in a folder without root.
        self.write("/etc/apt/apt.conf.d/99test", f"""\
Dir::Bin::methods "{methods}";
APT::Architecture "amd64";
APT::Architectures {{ "amd64"; }};
Acquire::Retries::Delay "false";
DPkg::Options {{ "--root={self.root}"; "--force-not-root"; "--force-script-chrootless"; "--path-include=*";
    "--log={self.root}/var/log/dpkg.log"; }};
""")

    def with_caramos(self, *, signed: bool = False, release: str = "22.3") -> Machine:
        """The servers as they are for a conversion, and Mint Cinnamon of that release (22.3 or 27) installed. publish() once more after a change.
        Without `signed` CaramOS's and Lotus's sources are trusted as they are, which takes half the time to read."""
        codename, base = machines.RELEASES[release]
        lotus_address = LOTUS if base == "noble" else LOTUS_27
        mint = self.repository(MINT, codename, origin="linuxmint")
        ubuntu = self.repository(UBUNTU, base, origin="Ubuntu")
        ppa = self.repository(PPA, base, signed=signed, origin="LP-PPA-vietnamlinuxfamily-caram-os")
        lotus = self.repository(lotus_address, base, signed=signed)
        for name in ("cinnamon", "xfce4-session"):
            mint.add(name)
        mint.add("mint-meta-cinnamon", depends="cinnamon")
        mint.add("mint-meta-xfce", depends="xfce4-session")
        for name in ("vlc", "flameshot", "copyq", "earlyoom", "dconf-cli"):
            ubuntu.add(name, kib=2048)
        ubuntu.add("fcitx5", kib=10240)
        lotus.add("fcitx5-lotus", depends="fcitx5")
        ppa.add("caramos-ota", "1.7.0", recommends="earlyoom")
        ppa.add("caramos-settings-common", "1.7.0", depends="caramos-ota (>= 1.7.0~), dconf-cli")
        ppa.add("caramos-branding", "1.7.0", depends="caramos-settings-common (= 1.7.0)")
        for name in ("cinnamon", "xfce"):
            ppa.add(f"caramos-settings-{name}", "1.7.0", depends="caramos-settings-common (= 1.7.0)")
            ppa.add(f"caramos-desktop-{name}", "1.7.0", recommends="vlc, copyq | flameshot", kib=20480, depends=(
                f"mint-meta-{name}, caramos-settings-common (= 1.7.0), caramos-settings-{name} (= 1.7.0),"
                " caramos-branding (= 1.7.0), caramos-ota (>= 1.7.0~), fcitx5, fcitx5-lotus"))
        self.publish()
        self.write(f"/etc/apt/sources.list.d/{OFFICIAL}",
                   f"deb [trusted=yes] {MINT} {codename} main\n\ndeb [trusted=yes] {UBUNTU} {base} main\n")
        self.write("/etc/apt/sources.list", f"#deb cdrom:[Linux Mint {release}]/ {base} main\n")
        machines.mint(self.root, release)
        self.installed("cinnamon")
        self.installed("mint-meta-cinnamon", depends="cinnamon")
        for file in (*(PACKAGE_DIR / "apt").iterdir(), *(PACKAGE_DIR / "apt-resolute").iterdir()):
            data = file.read_bytes()
            if file.suffix == ".gpg":
                data = signing_key().read_bytes() if signed else b""
            elif not signed:
                data = data.replace(b"Types: deb\n", b"Types: deb\nTrusted: yes\n").replace(b"deb [", b"deb [trusted=yes ")
            self.write(f"/usr/share/caramos-convert/{file.parent.name}/{file.name}", data)
        return self

    def with_older_mint(self, release: str = "22.1", *, romeo: bool = False) -> Machine:
        """After with_caramos(): Linux Mint Cinnamon of that release instead, with its own list. Mint's server has that
        release beside 22.3, and in both the data for the way there. The new list has 22.3 and Ubuntu."""
        codename = machines.RELEASES[release][0]
        old = self.repositories[OLD_MINT] = Repository(self.net, MINT, codename, origin="linuxmint")
        new = self.repositories[MINT]
        more = " romeo" if romeo else ""
        data = upgrade_data(f"deb [trusted=yes] {MINT} zena main{more}\n\ndeb [trusted=yes] {UBUNTU} noble main\n")
        for repository in (old, new):
            repository.add("mint-upgrade-info", "1.3.0", deb=data)
        for name in ("xapp-ora-thumbnailer", "power-profiles-daemon", "mint-backgrounds-wallpapers", "captain", "fingwit"):
            new.add(name)
        for name, (before, after) in OLDER.items():
            before = machines.BASE_FILES[release] if name == "base-files" else before
            old.add(name, before)
            new.add(name, after)
            self.installed(name, before)
        self.publish()
        machines.mint(self.root, release)
        self.source(OFFICIAL, f"deb [trusted=yes] {MINT} {codename} main\n\ndeb [trusted=yes] {UBUNTU} noble main\n")
        return self

    def repository(self, uri: str, suite: str, *, signed: bool = False, origin: str = "") -> Repository:
        self.repositories[uri] = Repository(self.net, uri, suite, signed=signed, origin=origin)
        return self.repositories[uri]

    def publish(self) -> None:
        for repository in self.repositories.values():
            repository.publish()

    def release_halfway_out(self, version: str = "1.7.0.1", *, old: str = "1.7.0", key: str = PPA) -> None:
        """For some hours at every release: Launchpad has published its caramos-desktop, one version of each package, and
        still has the caramos-ota before it. Publishes it."""
        stanzas = self.repositories[key].stanzas
        for name in [name for name, _ in stanzas if name.startswith("caramos-") and name != "caramos-ota"]:
            text = stanzas.pop((name, old)).replace(f"= {old}~)", f"= {version}~)").replace(f"(= {old})", f"(= {version})")
            stanzas[name, old] = text.replace(f"Version: {old}\n", f"Version: {version}\n")
        self.publish()

    def server_gone(self, uri: str) -> None:
        shutil.rmtree(self.net / uri.split("/")[2])

    def view(self) -> View:
        return View(self.root, self.root / "var/cache/caramos-convert")

    def write(self, path: str, content: str | bytes, mode: int = 0o644) -> Path:
        target = self.root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode())
        target.chmod(mode)
        return target

    def source(self, name: str, text: str) -> Path:
        return self.write(f"/etc/apt/sources.list.d/{name}", text)

    def installed(self, name: str, version: str = "1", *, status: str = "install ok installed", depends: str = "",
                  fields: str = "", architecture: str = "all") -> None:
        """Put a package into dpkg's status, instead of what was said of it there."""
        path = self.root / "var/lib/dpkg/status"
        stanzas = [stanza for stanza in path.read_text(encoding="utf-8").split("\n\n")
                   if stanza.strip() and not stanza.startswith(f"Package: {name}\n")]
        config = f"Conffiles:\n /etc/{name} 00000000000000000000000000000000\n" if "config-files" in status else ""
        fields += f"Depends: {depends}\n" if depends else ""
        stanzas.append(f"Package: {name}\nStatus: {status}\nMaintainer: x <x@example.org>\n"
                       f"Architecture: {architecture}\nVersion: {version}\n{fields}{config}Description: x")
        path.write_text("\n\n".join(stanza.strip("\n") for stanza in stanzas) + "\n\n", encoding="utf-8")
        (self.root / f"var/lib/dpkg/info/{name}.list").write_text("/.\n", encoding="utf-8")
        (self.root / f"var/lib/dpkg/info/{name}.md5sums").write_text("", encoding="utf-8")

    def requests(self) -> list[str]:
        """The addresses that apt asked for since the last call."""
        found = self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []
        self.log.unlink(missing_ok=True)
        return found

    def install(self, view: View, names: list[str]) -> subprocess.CompletedProcess[str]:
        """The install of the view, for real, into the folder. fakeroot: dpkg asks for root.

        It takes seconds. fakeroot stood still once on GitHub, until the whole file was cut off: 124 is timeout's end."""
        env = view.environment() | {"DEBIAN_FRONTEND": "noninteractive", "PATH": PATH, "TMPDIR": str(self.root / "tmp")}
        return subprocess.run(["timeout", "--kill-after=10", "300", "fakeroot", *view.install_command(names)], env=env,
                              capture_output=True, text=True, check=False)

    def snapshot(self, *leave_out: str) -> dict[str, tuple[int, int, str]]:
        """Every path of the computer outside the private view, with size, time of the last change and sha256."""
        found = {}
        for path in sorted(self.root.rglob("*")):
            name = path.relative_to(self.root).as_posix()
            if name.startswith("var/cache/caramos-convert") or name in leave_out:
                continue
            state = path.lstat()
            data = os.readlink(path).encode() if path.is_symlink() else path.read_bytes() if path.is_file() else b""
            found[name] = (state.st_size, state.st_mtime_ns, hashlib.sha256(data).hexdigest())
        return found
