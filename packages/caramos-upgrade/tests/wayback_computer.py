"""A made-up computer in a folder, for the tests of the way back: files of every kind, the programs of the boot as stand-ins that
write what the real ones write, and rsync as it is."""

from __future__ import annotations

import json
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cuts

from caramos_upgrade import wayback

KERNEL = "6.14.0-1-generic"
CHROOT = """\
#!/bin/sh
root=$1; shift
echo "$*" >> "$root/../calls"
[ "$FAILS" != "$1" ] || { echo "$1 says no"; exit 1; }
case $1 in
mkinitramfs) while [ "$1" != -o ]; do [ "$1" != -d ] || conf=$2; shift; done
  # /run is mounted without the right to run programs, and mkinitramfs then leaves a script out and says nothing.
  cp "$root$conf/scripts/init-premount/caramos-before" "$(dirname "$root")/before-the-disk" 2>/dev/null
  cp "$root$conf/hooks/caramos-before" "$(dirname "$root")/hook" 2>/dev/null
  case $conf$FORGETS in /run/*|*yes) echo nothing > "$root$2";; *) cat "$root$conf/scripts/local-bottom/caramos-before" > "$root$2";; esac;;
unmkinitramfs) mkdir -p "$root$3/main/scripts/local-bottom"
  ! grep -q caramos.before "$root$2" || echo '/scripts/local-bottom/caramos-before "$@"' > "$root$3/main/scripts/local-bottom/ORDER";;
update-grub) echo "timeout=0" > "$root/boot/grub/grub.cfg"
  for one in "$root"/etc/grub.d/*; do [ ! -x "$one" ] || echo "menu $(basename "$one") caramos-before" >> "$root/boot/grub/grub.cfg"; done;;
grub-install) for last; do :; done; echo "$last" >> "$root/../installed"
  mkdir -p "$root/boot/grub/i386-pc"; cp "$root/usr/lib/grub/i386-pc/"* "$root/boot/grub/i386-pc/"; [ -z "$NO_ROOM" ];;
debconf-communicate) echo "0 ${DISKS-/dev/sda}";;
esac
"""
FILES = {
    "usr/bin/program": "old", "usr/bin/goes": "old", "usr/lib/modules/" + KERNEL + "/modules.dep": "x", "etc/fstab": "old",
    "usr/lib/grub/i386-pc/normal.mod": "old", "boot/grub/i386-pc/normal.mod": "old",
    "boot/vmlinuz-" + KERNEL: "kernel", "boot/initrd.img-" + KERNEL: "initrd", "boot/grub/grub.cfg": "timeout=0\n",
    "etc/initramfs-tools/initramfs.conf": "MODULES=most\n", "etc/grub.d/10_linux": "x", "var/lib/dpkg/status": "old",
    "var/lib/dpkg/lock-frontend": "", "var/lib/caramos-ota/lock": "", "var/cache/debconf/config.dat": "old", "var/log/syslog": "one",
    "home/lan/thesis.odt": "years", "srv/photos": "years", "usr/local/bin/mine": "mine",
    "proc/cmdline": "BOOT_IMAGE=/boot/vmlinuz-x root=UUID=id-sda2 ro quiet splash nomodeset vt.handoff=7\n",
    "proc/self/mountinfo": "20 1 8:2 / / rw shared:1 - ext4 /dev/sda2 rw\n", "dev/sda2": "",
    "etc/passwd": "root:x:0:0:root:/root:/bin/bash\ncups:x:110:110::/:/usr/sbin/nologin\nlan:x:1000:1000:Lan:/home/lan:/bin/bash\n",
    "etc/shadow": "root:!:1::::::\ncups:!:1::::::\nlan:old-password:1:0:99999:7:::\n",
    "etc/group": "root:x:0:\nsudo:x:27:lan\ncups:x:110:\nlan:x:1000:\n", "etc/gshadow": "root:*::\nsudo:*::lan\ncups:!::\nlan:!::\n",
    "etc/subuid": "lan:100000:65536\n", "etc/subgid": "lan:100000:65536\n", "bin/bash": "x",
}


class WayBackCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-wayback-")))
        self.root = self.tmp / "computer"
        for name, text in FILES.items():
            self.write(name, text)
        (self.root / "etc/grub.d/10_linux").chmod(0o755)
        (self.root / "usr/bin/link").symlink_to("program")
        (self.root / "dev/disk/by-uuid").mkdir(parents=True)
        (self.root / "dev/disk/by-uuid/id-sda2").symlink_to("../../sda2")
        for name in ("mnt", "run", "tmp", "sys"):
            (self.root / name).mkdir()
        self.program("chroot", CHROOT)
        self.enterContext(mock.patch.dict(os.environ, {"PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}"}))
        cuts.quiet(self.addCleanup)
        logging.getLogger("caramos_upgrade").addHandler(quiet := logging.NullHandler())
        self.addCleanup(logging.getLogger("caramos_upgrade").removeHandler, quiet)
        self.said: list[int] = []

    def program(self, name: str, text: str) -> None:
        path = self.tmp / "bin" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def write(self, name: str, text: str = "x") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def read(self, name: str) -> str:
        return (self.root / name).read_text(encoding="utf-8")

    def make(self) -> None:
        wayback.make(wayback.choose(self.root), lambda done, whole: self.said.append(100 * done // whole))

    @property
    def folder(self) -> Path:
        return self.root / wayback.FOLDER

    @property
    def mark(self) -> dict:
        return json.loads((self.folder / wayback.MARK).read_text(encoding="utf-8"))

    def tree(self, *leave_out: str) -> dict:
        return cuts.tree(self.root, *leave_out)
