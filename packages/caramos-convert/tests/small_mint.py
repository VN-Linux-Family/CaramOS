"""A small Linux Mint 22.3 that is the / of its processes, for a rehearsal that goes through everything: the namespaces,
the overlays, the real apt and dpkg, the stages of the engine, the runner of caramos-settings-common as an account of its
own, and the verdict (test_trial_whole.py).

It is a tmpfs of its own in a mount namespace of its own, so nothing on this machine is written. The programs are those of
the machine, by links to its /usr. Its packages are small ones, from the made-up servers of aptrepo.py.

As a program, as root:  unshare --mount --propagation private small_mint.py '{"postinst": …, "real": …}'
It prints one line of JSON: what the rehearsal found, and what is different on the computer afterwards.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aptrepo import Machine

TESTS = Path(__file__).resolve().parent
COMMON = TESTS.parents[1] / "caramos-desktop/payload/caramos-settings-common"
HOST, CODE = "opt/host", "opt/code"
# Of caramos-settings-common, what an account's login and its way back need.
RUNNER = ("usr/lib/caramos", "usr/bin/caramos-restore-mint-look", "usr/share/caramos/user-steps")
# Of the programs and data of this machine, what the small Mint has of its own.
OWN_NAMES = ("os-release", "caramos-convert", "update-grub", "keyrings", "doc", "glib-2.0")
# What a rehearsal or a package of CaramOS changes, and whose it is on a computer.
OWNED = {"base-files": ("usr/lib/os-release",), "grub2-common": ("usr/sbin/update-grub", "usr/sbin/grub-install"),
         "grub-common": ("usr/sbin/grub-probe", "usr/lib/grub/grub-multi-install"), "efibootmgr": ("usr/bin/efibootmgr",)}
# One setting of the desktop, and CaramOS's default for it.
SCHEMAS = "/usr/share/glib-2.0/schemas"
SCHEMA = """\
<schemalist><schema id="org.cinnamon.desktop.interface" path="/org/cinnamon/desktop/interface/">
<key name="icon-theme" type="s"><default>'Mint-Y'</default></key></schema></schemalist>
"""
COMPILE = f"$(dirname $(readlink -f /lib/*/libglib-2.0.so.0))/glib-2.0/glib-compile-schemas {SCHEMAS}"
DEFAULT = "[org.cinnamon.desktop.interface]\nicon-theme='CaramOS'\n"
SEEDS = """\
mkdir -p /var/lib/caramos-ota
echo '{"applied": [], "seeded": {"at": "now", "by": "install", "version": "1.7.0"}}' > /var/lib/caramos-ota/migrations.json
echo 1.7.0 > /etc/caramos-release
"""
NAMES = """\
printf 'NAME="CaramOS"\\nID=caramos\\nID_LIKE="linuxmint ubuntu debian"\\n' > /usr/lib/os-release
update-grub
"""


def make_root(root: Path) -> None:
    """Folders, the programs of this machine, and its /etc without what is only its own."""
    for name in ("usr", "etc", "var/cache", "var/lib", "var/log", "var/tmp", "home", "root", "boot", "srv", "opt/host", "run", "tmp", "dev",
                 "proc", "sys"):
        (root / name).mkdir(parents=True)
    (root / "tmp").chmod(0o1777)
    (root / "var/tmp").chmod(0o1777)
    mount("--bind", "/usr", str(root / HOST))
    mount("-o", "remount,bind,ro", str(root / HOST))
    for name in ("bin", "sbin", "lib", "lib64", "libexec", "share"):
        (root / "usr" / name).mkdir()
        for path in Path("/usr", name).iterdir():
            if path.name not in OWN_NAMES:
                (root / "usr" / name / path.name).symlink_to(f"/{HOST}/{name}/{path.name}")
    # A folder of its own: the stand-in for the program in it would go to where a link points, and count as a lost file.
    grub = root / "usr/lib/grub"
    if grub.is_symlink():
        grub.unlink()
        grub.mkdir()
        for path in Path("/usr/lib/grub").iterdir():
            (grub / path.name).symlink_to(f"/{HOST}/lib/grub/{path.name}")
    for name in ("bin", "sbin", "lib", "lib64"):
        (root / name).symlink_to(f"usr/{name}")
    for name in ("alternatives", "ld.so.conf", "ld.so.conf.d", "ld.so.cache", "nsswitch.conf", "group", "login.defs", "dbus-1",
                 "python3", "python3.12", "perl", "debconf.conf", "fonts", "hostname", "locale.alias"):
        source = Path("/etc", name)
        if source.is_dir():
            shutil.copytree(source, root / "etc" / name, symlinks=True)
        elif source.exists():
            shutil.copy(source, root / "etc" / name)
    # The code under test. The link to the runner becomes a copy, as in the package.
    for name in ("src", "data"):
        shutil.copytree(TESTS.parent / name, root / CODE / name, ignore=shutil.ignore_patterns("__pycache__"))
    mount("--rbind", "/dev", str(root / "dev"))
    mount("--rbind", "/proc", str(root / "proc"))
    mount("-t", "sysfs", "sysfs", str(root / "sys"))


def mount(*arguments: str) -> None:
    subprocess.run(["mount", *arguments], check=True)


def make_world(root: Path, postinst: str, real: bool) -> None:
    """The computer, its servers and its one account."""
    from aptrepo import Machine

    # Machine keeps its computer in <base>/root. Here that is /, whose own files it writes.
    base = root / "srv/world"
    base.mkdir()
    (base / "root").symlink_to("../..")
    machine = Machine(base)
    if real:
        real_packages(machine)
    else:
        small_packages(machine.with_caramos(), postinst)
    # apt runs in the small Mint, as root and without another root.
    inside = str(base).removeprefix(str(root))
    settings = root / "etc/apt/apt.conf.d/99test"
    for path in (*(base / "methods").iterdir(), settings):
        if not path.is_symlink():
            path.write_text(path.read_text(encoding="utf-8").replace(str(base), inside), encoding="utf-8")
    settings.write_text(settings.read_text(encoding="utf-8").partition("DPkg::Options")[0], encoding="utf-8")
    machine.installed("caramos-convert")
    machine.write(f"{SCHEMAS}/org.cinnamon.gschema.xml", SCHEMA)
    for name, paths in OWNED.items():
        if not (real and name == "base-files"):
            machine.installed(name)
            machine.write(f"/var/lib/dpkg/info/{name}.list", "".join(f"/{path}\n" for path in ("usr", "usr/bin", "usr/lib", "usr/sbin", *paths)))
    machine.write("/usr/sbin/update-grub", "#!/bin/sh\necho written > /boot/grub.cfg\n", 0o755)
    machine.write("/etc/passwd", "root:x:0:0:root:/root:/bin/bash\n_apt:x:42:65534::/nonexistent:/usr/sbin/nologin\n"
                                 "nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin\nlan:x:1000:1000:Lan:/home/lan:/bin/bash\n")
    if not real:
        machine.write("/usr/lib/os-release", 'NAME="Linux Mint"\nVERSION_ID="22.3"\nID=linuxmint\nVERSION_CODENAME=zena\nUBUNTU_CODENAME=noble\n')
    (root / "etc/os-release").unlink(missing_ok=True)
    (root / "etc/os-release").symlink_to("../usr/lib/os-release")
    machine.write("/home/lan/Documents/thesis.odt", "years")
    machine.write("/home/lan/.xinputrc", "run_im ibus\n")
    machine.write("/home/lan/.config/xfce4/panel/launcher-1/1.desktop", "[Desktop Entry]\nType=Application\nName=x\nExec=x\n")
    machine.write("/srv/family/photos.txt", "years")
    for path in [root / "home/lan", *(root / "home/lan").rglob("*")]:
        os.chown(path, 1000, 1000)


def small_packages(machine: Machine, postinst: str) -> None:
    """In CaramOS's PPA: the runner as it is, and of all else only what the engine and the verdict look at."""
    from aptrepo import PPA
    from caramos_convert import install
    from fakepkg import make_deb

    runner = {}
    for top in RUNNER:
        for path in [COMMON / top] if (COMMON / top).is_file() else (COMMON / top).rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                runner[f"/{path.relative_to(COMMON)}"] = path.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as made:
        # Each with what the engine looks for at the end: the sources, in the package that brings them.
        packages = {
            "caramos-ota": ("", ":", {}),
            "caramos-settings-common": ("caramos-ota (>= 1.7.0~), dconf-cli",
                                        f"chmod 755 /usr/lib/caramos/user-steps /usr/bin/caramos-restore-mint-look\n{SEEDS}", runner),
            "caramos-settings-cinnamon": ("caramos-settings-common (= 1.7.0)", COMPILE,
                                          {f"{SCHEMAS}/zz_caramos.gschema.override": DEFAULT}),
            "caramos-branding": ("caramos-settings-common (= 1.7.0)", f"{NAMES}{postinst}", {"/usr/share/qa/branding": "x\n"}),
        }
        for path, name in install.OWNERS.items():
            packages[name][2][str(path)] = (machine.root / "usr/share/caramos-convert/apt" / path.name).read_text(encoding="utf-8")
        for name, (depends, script, files) in packages.items():
            settings = "".join(f"{path}\n" for path in files if path.startswith("/etc/"))
            deb = make_deb(Path(made), name, files, version="1.7.0", depends=depends, postinst=f"#!/bin/sh\nset -e\n{script}\n",
                           **{"conffiles": settings} if settings else {})
            machine.repositories[PPA].add(name, "1.7.0", depends=depends, deb=deb)
        machine.publish()


def real_packages(machine: Machine) -> None:
    """In CaramOS's PPA: the .deb files that `make test` built, caramos-ota's too, for its scripts have a / of their own here
    (whole.py says how to give them). Mint, Ubuntu and Lotus as there."""
    import whole

    debs = {name: next(whole.given(whole.DESKTOP_DEBS).glob(f"{name}_*_all.deb")) for name in whole.OURS}
    debs[whole.OTA] = whole.given(whole.OTA_DEB)
    whole.ours = lambda: debs
    computer = object.__new__(whole.Whole)
    computer.machine, computer.root, computer.edition = machine, machine.root, "cinnamon"
    computer._servers()
    computer._mint("cinnamon")
    for path in (TESTS.parent / "apt").iterdir():
        machine.write(f"/usr/share/caramos-convert/apt/{path.name}", path.read_bytes())
    computer.trusted()
    # The library compiles the schemas of every package that comes.
    machine.installed("libglib2.0-0t64", "2.80.0")
    machine.write("/var/lib/dpkg/info/libglib2.0-0t64.triggers", f"interest-noawait {SCHEMAS}\n")
    machine.write("/var/lib/dpkg/info/libglib2.0-0t64.postinst", f"#!/bin/sh\nset -e\n{COMPILE}\n", 0o755)
    machine.write("/var/lib/dpkg/triggers/File", f"{SCHEMAS} libglib2.0-0t64/noawait\n")


def tree(root: Path) -> dict[str, object]:
    """The small Mint without the package's own cache and what is only mounted there."""
    found = {}
    for top, folders, files in os.walk(root):
        folders[:] = [name for name in folders if Path(top, name).relative_to(root).as_posix() not in
                      (HOST, CODE, "dev", "proc", "sys", "run", "tmp", "var/cache/caramos-convert", "srv/world")]
        for path in [Path(top, name) for name in (*folders, *files)]:
            state = path.lstat()
            text = os.readlink(path) if path.is_symlink() else path.read_bytes().hex() if path.is_file() else ""
            found[path.relative_to(root).as_posix()] = (state.st_mode, state.st_uid, text)
    return found


def rehearse_it() -> dict:
    """In the small Mint: what the engine does between the download and the journal."""
    # The modules that are loaded are those of the outside, for aptrepo.py.
    for name in [name for name in sys.modules if name.partition(".")[0] == "caramos_convert"]:
        del sys.modules[name]
    sys.path.insert(0, f"/{CODE}/src")
    from caramos_convert import rehearse
    from caramos_convert.engine import Found
    from caramos_convert.view import View

    words: list[str] = []
    handler = logging.Handler()
    handler.emit = lambda record: words.append(record.getMessage())
    logging.getLogger("caramos_convert").addHandler(handler)
    logging.getLogger("caramos_convert").setLevel(logging.INFO)
    root = Path("/")
    view = View(root, root / "var/cache/caramos-convert")
    view.prepare(release="22.3")
    view.update()
    names = ["caramos-desktop-cinnamon", "flameshot"]
    view.fetch(["caramos-settings-common", "caramos-settings-cinnamon", "caramos-branding", "caramos-ota", *names], lambda *_: None)
    before, done = tree(root), []
    result = rehearse.run(view, Found({}, names, "cinnamon", None), say=lambda part, _: done.append(part))
    after = tree(root)
    return {"result": result, "changed": sorted(name for name in {*before, *after} if before.get(name) != after.get(name)),
            "log": words, "bar": [done[0], done[-1]], "left": os.path.lexists(root / "var/cache/caramos-convert/rehearsal")}


def main(how: dict) -> None:
    with tempfile.TemporaryDirectory(prefix="caramos-convert-mint-", dir="/var/tmp") as folder:
        root = Path(folder)
        mount("-t", "tmpfs", "-o", "mode=755,size=1g", "tmpfs", str(root))
        try:
            make_root(root)
            make_world(root, how.get("postinst", ""), how.get("real", False))
            print(in_there(root), flush=True)
        finally:
            subprocess.run(["umount", "--recursive", "--lazy", str(root)], check=True)


def in_there(root: Path) -> str:
    """The line of rehearse_it(), or an empty one."""
    reader, writer = os.pipe()
    child = os.fork()
    if child == 0:
        status = 1
        try:
            os.close(reader)
            os.chroot(root)
            os.chdir("/")
            os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", HOME="/root", TMPDIR="/tmp", LC_ALL="C.UTF-8")
            with open(writer, "w", encoding="utf-8") as file:
                json.dump(rehearse_it(), file)
            status = 0
        except BaseException:
            logging.exception("in the small Mint")
        finally:
            os._exit(status)
    os.close(writer)
    with open(reader, encoding="utf-8") as file:
        text = file.read()
    os.waitpid(child, 0)
    return text


if __name__ == "__main__":
    main(json.loads(sys.argv[1]))
