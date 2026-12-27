"""A small CaramOS 1.7 that is the / of its processes, for a rehearsal of the upgrade that goes through everything: the
namespaces, the overlays, the real apt and dpkg, an account of its own, and the verdict (test_rehearsal_whole.py). It is
caramos-convert's small Linux Mint (small_mint.py) with another computer in it.

As a program, as root:  unshare --mount --propagation private small_caramos.py '{"postinst": …}'
It prints one line of JSON: what the rehearsal found, and what is different on the computer afterwards.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

import small_mint

PACKAGE_DIR = Path(__file__).resolve().parents[1]
CACHE = "var/cache/caramos-upgrade"
PROGRAMS = {"update-initramfs": '#!/bin/sh\necho "usr/lib/modules/$3/kernel" > "/boot/initrd.img-$3"\n',
            "lsinitramfs": '#!/bin/sh\ncat "$1"\n'}


def make_world(root: Path, postinst: str, _: bool) -> None:
    from aptrepo import UBUNTU
    from caramos17 import Caramos17
    from fakepkg import make_deb

    # The code under test, with the modules of caramos-convert as files.
    shutil.rmtree(root / small_mint.CODE)
    for name in ("src", "data"):
        shutil.copytree(PACKAGE_DIR / name, root / small_mint.CODE / name, ignore=shutil.ignore_patterns("__pycache__"))
    # Machine keeps its computer in <base>/root. Here that is /, whose own files it writes.
    base = root / "srv/world"
    base.mkdir()
    (base / "root").symlink_to("../..")
    (root / "etc/os-release").unlink(missing_ok=True)

    class Small(Caramos17):
        def write(self, path: str, *how: object) -> Path:
            """What the computer that tests has too, a program, a file or a whole folder, is a link to it here."""
            target = self.root / path.lstrip("/")
            for one in (target, *target.parents):
                if one.is_symlink() and os.readlink(one).startswith(f"/{small_mint.HOST}/"):
                    one.unlink()
            return super().write(path, *how)

    # The cards of the computer that tests are not this one's: GitHub's runner has network cards of Azure (hv_netvsc, mana),
    # whose drivers the small kernel of the copy has not, and the rehearsal said that the network would be lost. The small
    # CaramOS has no network or graphics card of its own; devices.py has its own tests (test_devices.py).
    for folder in ("sys/class/net", "sys/bus/pci/devices"):
        small_mint.mount("-t", "tmpfs", "-o", "mode=755,size=1m", "tmpfs", str(root / folder))
    machine = Small(base).whole()
    machine.installed("app")
    machine.new[UBUNTU].add("app", "2", deb=make_deb(base, "app", version="2", postinst=f"#!/bin/sh\nset -e\n{postinst}\n"))
    machine.publish()
    inside = str(base).removeprefix(str(root))
    settings = root / "etc/apt/apt.conf.d/99test"
    for path in (*(base / "methods").iterdir(), settings):
        if not path.is_symlink():
            path.write_text(path.read_text(encoding="utf-8").replace(str(base), inside), encoding="utf-8")
    settings.write_text(settings.read_text(encoding="utf-8").partition("DPkg::Options")[0], encoding="utf-8")
    for name, text in PROGRAMS.items():
        for folder in ("bin", "sbin"):
            (root / "usr" / folder / name).unlink(missing_ok=True)
        machine.write(f"/usr/bin/{name}", text, 0o755)
    (root / "usr/sbin/policy-rc.d").unlink(missing_ok=True)
    # The programs of the boot loader are those of a package, or the stand-ins of the copy count as files of nobody's.
    for name, paths in small_mint.OWNED.items():
        if name != "base-files":
            machine.installed(name)
            machine.write(f"/var/lib/dpkg/info/{name}.list", "".join(f"/{path}\n" for path in ("usr", "usr/bin", "usr/sbin", *paths)))
    machine.write("/usr/sbin/update-grub", "#!/bin/sh\necho written > /boot/grub.cfg\n", 0o755)
    # The copy has no disk that it could find.
    machine.write("/usr/lib/grub/grub-multi-install", "#!/bin/sh\nexit 1\n", 0o755)
    machine.write("/etc/passwd", "root:x:0:0:root:/root:/bin/bash\n_apt:x:42:65534::/nonexistent:/usr/sbin/nologin\n"
                                 "nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin\nlan:x:1000:1000:Lan:/home/lan:/bin/bash\n")
    machine.write("/usr/share/applications/firefox.desktop", "[Desktop Entry]\nType=Application\nName=x\nExec=x\n")
    machine.write("/home/lan/Documents/thesis.odt", "years")
    machine.write("/srv/family/photos.txt", "years")
    machine.write("/srv/keys/all", "[org/cinnamon]\nfavorite-apps=['firefox.desktop', 'gone.desktop']\n")
    (root / "home/lan/.config/dconf").mkdir(parents=True)
    subprocess.run(["dconf", "compile", str(root / "home/lan/.config/dconf/user"), str(root / "srv/keys")], check=True)
    for path in [root / "home/lan", *(root / "home/lan").rglob("*")]:
        os.chown(path, 1000, 1000)


def rehearse_it() -> dict:
    """In the small CaramOS: `caramos-upgrade --rehearse` after the look."""
    # The modules that are loaded are those of the outside, for aptrepo.py.
    for name in [name for name in sys.modules if name.partition(".")[0] in ("caramos_convert", "caramos_upgrade")]:
        del sys.modules[name]
    sys.path.insert(0, f"/{small_mint.CODE}/src")
    from caramos_upgrade import finish, rehearse
    from caramos_upgrade.view import UpgradeView

    words: list[str] = []
    handler = logging.Handler()
    handler.emit = lambda record: words.append(record.getMessage())
    for name in ("caramos_convert", "caramos_upgrade"):
        logging.getLogger(name).addHandler(handler)
        logging.getLogger(name).setLevel(logging.INFO)
    root = Path("/")
    rehearse.UNTRIED = ()
    view = UpgradeView(root, root / CACHE)
    view.point_at_target()
    view.update()
    names, missing = view.wanted("cinnamon")
    view.bring(names, 1, lambda *_: None)
    task = rehearse.Task(names, [], finish.Before.of(view, "cinnamon", view.plan(names)))
    before, done = tree(root), []
    result = rehearse.run(view, task, say=lambda part, _: done.append(part))
    after = tree(root)
    return {"lines": result.lines, "numbers": result.numbers, "missing": missing, "log": words, "bar": [done[0], done[-1]],
            "changed": sorted(name for name in {*before, *after} if before.get(name) != after.get(name)),
            "left": os.path.lexists(root / rehearse.FOLDER)}


def tree(root: Path) -> dict[str, object]:
    return {name: entry for name, entry in small_mint.tree(root).items() if not f"{name}/".startswith(f"{CACHE}/")}


if __name__ == "__main__":
    small_mint.make_world, small_mint.rehearse_it = make_world, rehearse_it
    small_mint.main(json.loads(sys.argv[1]))
