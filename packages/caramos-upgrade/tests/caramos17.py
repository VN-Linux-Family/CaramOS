"""A made-up computer with CaramOS 1.7, and the servers of both releases, for the tests: caramos-convert's Machine
(aptrepo.py), whose apt and dpkg are the real ones, with what CaramOS and the new release have more."""

from __future__ import annotations

import copy
import functools
import io
import json
import logging
import shutil
import subprocess
import sys
from pathlib import Path

from aptrepo import FOREIGN, LOTUS, MINT, PPA, UBUNTU, Machine, Repository, workshop
from fakepkg import make_deb
from harness import PATH

from caramos_convert.rehearse import PYTHON
from caramos_upgrade import cli, finish, kernel, rehearse
from caramos_upgrade.view import WORK, UpgradeView

PACKAGE_DIR = Path(__file__).resolve().parents[1]
NEW_LOTUS = "https://fcitx5-lotus.pages.dev/apt/resolute"
OLD_BASE, NEW_BASE = "13ubuntu10mint22.3.0", "14ubuntu6mint27.0.2"
KERNEL = "7.3.0-3-generic"
# What the packages of the new release bring that finish.py looks at, by package. In /etc there are links to these.
IDENTITY = {
    "/usr/lib/os-release": 'NAME="CaramOS"\nID=caramos\nVERSION_CODENAME=adrien\nUBUNTU_CODENAME=resolute\n',
    "/usr/share/caramos/lsb-release": "DISTRIB_ID=CaramOS\nDISTRIB_CODENAME=adrien\n",
    "/usr/share/caramos/info": "RELEASE=27\nCODENAME=adrien\n",
}
FILES = {
    "caramos-branding": IDENTITY,
    f"linux-image-{KERNEL}": {f"/boot/vmlinuz-{KERNEL}": "kernel", f"/usr/lib/modules/{KERNEL}/modules.dep": "x",
                              f"/usr/lib/modules/{KERNEL}/kernel/net/wifi.ko.zst": "x"},
}
# In the place of the programs that work on the boot of a whole computer. $BOOT_FAILS has the name of one that fails.
PROGRAMS = {
    "chroot": """\
#!/bin/sh
root=$1; shift
case "$BOOT_FAILS" in "$1") echo "$1 says no"; exit 1;; "full") echo "No space left on device"; exit 1;; esac
if [ "$1" = debconf-communicate ]; then
    read -r order name value; file="$root/var/cache/debconf/${name%/*}"
    case $name in *_empty) file=$file.empty; mkdir -p "${file%/*}";; esac
    case $order in GET) [ -e "$file" ] && echo "0 $(cat "$file")" || echo "10 $name doesn't exist";; RESET) echo 0; : > "$file";;
        SET) echo "0 value set"; echo "$value" > "$file";; FSET) echo "0 ${value#seen }"; echo "$value" >> "$file";; esac
    exit
fi
case "$4" in *.postinst) call=$3; script=$4; shift 4; DPKG_ROOT="$root" DPKG_ADMINDIR="$root$DPKG_ADMINDIR" exec sh -c "$call" "$root$script" "$@";; esac
[ "$1" = update-grub ] || { echo "usr/lib/modules/$4/kernel" > "$root/boot/initrd.img-$4"; }
""",
    "lsinitramfs": '#!/bin/sh\ncat "$1"\n',
}
OURS = ("caramos-settings-common", "caramos-settings-{}", "caramos-desktop-{}", "caramos-branding", "caramos-ota")
__all__ = ["FOREIGN", "LOTUS", "MINT", "NEW_BASE", "NEW_LOTUS", "OLD_BASE", "PPA", "Repository", "UBUNTU", "Caramos17"]

# The small servers lack most additions of Mint's, and a warning about them is not for the output of the tests.
logging.getLogger("caramos_upgrade").addHandler(logging.NullHandler())


class Caramos17(Machine):
    """`new[<address>]` are the repositories of the new release. publish() after a change."""

    def __init__(self, base: Path, edition: str = "cinnamon") -> None:
        super().__init__(base)
        self.edition = edition
        self.with_caramos()
        self.new = {uri: self._new(uri, suite, origin) for uri, suite, origin in (
            (MINT, "adrien", "linuxmint"), (UBUNTU, "resolute", "Ubuntu"), (PPA, "resolute", "LP-PPA-vietnamlinuxfamily-caram-os"),
            (NEW_LOTUS, "resolute", ""))}
        mint, ubuntu, ppa, lotus = self.new.values()
        desktop = {"cinnamon": "cinnamon", "xfce": "xfce4-session"}
        for name, program in desktop.items():
            mint.add(program, "27")
            mint.add(f"mint-meta-{name}", "27", depends=program)
            mint.add(f"mint-info-{name}", "27")
            self.repositories[MINT].add(f"mint-info-{name}")
        mint.add("base-files", NEW_BASE)
        for name in ("mint-meta-codecs", "velocitty", "superlight", "unfold", "labwc", "clockenstein-calendar"):
            mint.add(name, "27", kib=1024)
        ubuntu.add(kernel.META, "7.3", kib=2048)
        ubuntu.add("linux-generic", "7.0")
        ubuntu.add("fcitx5", "5.1.19")
        ubuntu.add("dconf-cli", "2")
        ubuntu.add("os-prober", "2")
        lotus.add("fcitx5-lotus", "7.2", depends="fcitx5 (>= 5.1.19)")
        for name in OURS:
            for one in dict.fromkeys(name.format(each) for each in desktop):
                last = one.rpartition("-")[2]
                ppa.add(one, "2.0.0", depends=f"mint-meta-{last} (>= 27), caramos-settings-{last}, fcitx5-lotus"
                        if one.startswith("caramos-desktop") else "")
        self.publish()
        self._install_old(desktop[edition])

    def _new(self, uri: str, suite: str, origin: str) -> Repository:
        self.repositories[f"{uri} new"] = Repository(self.net, uri, suite, origin=origin)
        return self.repositories[f"{uri} new"]

    def _install_old(self, program: str) -> None:
        (self.root / "var/lib/dpkg/status").write_text("", encoding="utf-8")
        for name in (program, f"mint-meta-{self.edition}", f"mint-info-{self.edition}", "fcitx5", "fcitx5-lotus", "dconf-cli"):
            self.installed(name)
        self.installed("base-files", OLD_BASE)
        for name in OURS:
            self.installed(name.format(self.edition), "1.7.0")
        # caramos-ota brings it from its own releases, and no source has it.
        self.installed("caramos-app-center", "1.4.5")
        # As the two packages bring them; the key is not asked for (Trusted).
        for name in ("caramos-ppa.sources", "fcitx5-lotus.list"):
            for folder, share in ((PACKAGE_DIR.parent / "caramos-convert/apt", "/etc/apt/sources.list.d"),
                                  (PACKAGE_DIR / "apt", "/usr/share/caramos-upgrade/apt")):
                text = (folder / name).read_text(encoding="utf-8")
                text = text.replace("Types: deb\n", "Types: deb\nTrusted: yes\n").replace("deb [", "deb [trusted=yes ")
                self.write(f"{share}/{name}", text)
        for pref in (PACKAGE_DIR / "apt").glob("*.pref"):
            self.write(f"/usr/share/caramos-upgrade/apt/{pref.name}", pref.read_text(encoding="utf-8"))
        for key in ("/usr/share/keyrings/caramos-archive-keyring.gpg", "/etc/apt/keyrings/fcitx5-lotus.gpg"):
            self.write(key, "")

    def read_own_lists(self) -> None:
        """`apt update` of the person, with the computer's own settings."""
        view = self.view()
        view._configure()
        done = view._run(["apt-get", "update"])
        assert done.returncode == 0, done.stdout + done.stderr

    def on_a_disk(self, name: str) -> None:
        """An installed package, and its next version in a source of the person's on a disk of this computer."""
        folder = self.net.parent / "disk"
        self.repositories["disk"] = Repository(folder, "file://mine", "stable")
        self.repositories["disk"].add(name, "2")
        self.source("disk.list", f"deb [trusted=yes] file:{folder}/mine stable main\n")
        self.installed(name)
        self.publish()

    def view(self) -> UpgradeView:
        return UpgradeView(self.root, self.root / WORK.relative_to("/"))

    def check(self, *more: str, lang: str = "en_US.UTF-8", euid: int = 0, arch: str = "amd64") -> tuple[int, str]:
        """`caramos-upgrade --check` here."""
        said = io.StringIO()
        code = cli.main(["--check", *more], root=self.root, env={"LANG": lang}, stdout=said, euid=euid, arch=arch)
        return code, said.getvalue()

    # -- a whole upgrade
    def whole(self) -> Caramos17:
        """With all that an upgrade needs to come to a good end: a kernel, the names of the release, a login. publish()
        is done."""
        ubuntu, ppa = self.new[UBUNTU], self.new[PPA]
        image = f"linux-image-{kernel.LIST}"
        ubuntu.add(kernel.META, "7.3", depends=image)
        ubuntu.add(image, "7.3", depends=f"linux-image-{KERNEL}")
        ubuntu.add(f"linux-image-{KERNEL}", "7.3", deb=_with_files(f"linux-image-{KERNEL}", "7.3"))
        ppa.add("caramos-branding", "2.0.0", deb=_with_files("caramos-branding", "2.0.0"))
        self.publish()
        self.write("/etc/X11/default-display-manager", "/usr/sbin/lightdm\n")
        self.write("/usr/sbin/lightdm", "", 0o755)
        for name, program in (("cinnamon", "cinnamon-session-cinnamon"), ("xfce", "startxfce4")):
            self.write(f"/usr/share/xsessions/{name}.desktop", f"[Desktop Entry]\nName=x\nExec={program}\n")
            self.write(f"/usr/bin/{program}", "", 0o755)
        for place, name in (("etc/lsb-release", "lsb-release"), ("etc/linuxmint/info", "info")):
            (self.root / place).unlink(missing_ok=True)
            (self.root / place).symlink_to(f"{'../' * place.count('/')}usr/share/caramos/{name}")
            self.write(f"/usr/share/caramos/{name}", "CODENAME=zena\nDISTRIB_CODENAME=zena\n")
        # As on every computer, the files of the release's name are of packages.
        self.write("/var/lib/dpkg/info/names-of-the-release.list", "/.\n/usr/lib/os-release\n"
                   "/usr/share/caramos/lsb-release\n/usr/share/caramos/info\n")
        for name, text in PROGRAMS.items():
            self.program(name, text)
        return self

    def program(self, name: str, text: str) -> None:
        path = self.root.parent / "bin" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def environment(self) -> dict[str, str]:
        return {"PATH": f"{self.root.parent}/bin:{PATH}", "TMPDIR": str(self.root / "tmp"), "LC_ALL": "C.UTF-8"}

    def task(self, view: UpgradeView | None = None, more: tuple[str, ...] = ()) -> rehearse.Task:
        """What the look finds here, with every file in the cache. `more`: names that the upgrade is asked for as well."""
        view = view or self.view()
        view.point_at_target()
        view.update()
        names, missing = view.wanted(self.edition)
        assert not missing, missing
        names = [*names, *more]
        view.bring(names, 1, lambda *_: None)
        return rehearse.Task(names, [], finish.Before.of(view, self.edition, view.plan(names)))

    def forget(self, name: str) -> None:
        """dpkg has taken it away already when the power goes."""
        status = self.root / "var/lib/dpkg/status"
        status.write_text("\n\n".join(one for one in status.read_text(encoding="utf-8").split("\n\n") if not one.startswith(f"Package: {name}\n")),
                          encoding="utf-8")

    def wants_what_goes(self) -> rehearse.Task:
        """The next version of `app` recommends a driver that the plan takes away, so nobody downloads the driver's own."""
        self.installed("app")
        self.installed("driver")
        self.new[UBUNTU].add("app", "2", recommends="driver")
        self.new[UBUNTU].add("driver", "2")
        self.publish()
        task = self.task(more=("driver-",))
        assert task.before.removals == ["driver"], task.before
        assert not list(self.view().archives.glob("driver_*"))
        return task

    def twin(self, base: Path) -> Caramos17:
        """A second computer that is the same, with servers of its own."""
        shutil.copytree(self.root.parent, base, symlinks=True)
        other = object.__new__(Caramos17)
        other.__dict__.update(self.__dict__)
        other.root, other.net, other.log = base / "root", base / "net", base / "requests"
        other.repositories = {}
        for key, one in self.repositories.items():
            other.repositories[key] = copy.copy(one)
            other.repositories[key].folder = other.net / one.folder.relative_to(self.net)
            other.repositories[key].stanzas, other.repositories[key].components = dict(one.stanzas), dict(one.components)
        other.new = {uri: other.repositories[f"{uri} new"] for uri in self.new}
        for path in (other.root / "etc/apt/apt.conf.d/99test", *(base / "methods").iterdir()):
            if not path.is_symlink():
                path.write_text(path.read_text(encoding="utf-8").replace(str(self.root.parent), str(base)), encoding="utf-8")
        return other

    def upgrade(self, task: rehearse.Task, *, repair: bool = False, **variables: str) -> dict:
        """The program of the rehearsal that upgrades, on this computer itself."""
        spec = {"root": str(self.root), "names": task.names, "off": task.off, "moved": task.moved, "before": task.before.words(),
                "repair": repair}
        done = subprocess.run(["fakeroot", sys.executable, *PYTHON[1:], rehearse.PROGRAM, "", "packages"], text=True,
                              input=json.dumps(spec) + "\n", env=self.environment() | variables, capture_output=True, check=False)
        said = [json.loads(line) for line in done.stdout.splitlines()]
        assert said and "said" in said[-1], done.stderr
        return said[-1]["said"] | {"log": "\n".join(one["log"] for one in said if "log" in one)}


@functools.cache
def _with_files(name: str, version: str) -> Path:
    folder = workshop() / f"files-{name}"
    folder.mkdir()
    return make_deb(folder, name, FILES[name], version=version)
