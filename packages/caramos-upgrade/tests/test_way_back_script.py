"""data/way-back.sh: what it mounts, in which order, and what it does when something is not there. The programs that need a
real computer are small ones of the test; a mount is a link to a folder that plays the drive."""

from __future__ import annotations

import gzip
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "data/way-back.sh"
FOLDER = "var/lib/caramos-upgrade/before-2.0"
MOUNT = """#!/bin/sh
echo "mount $*" >> "$LOG"
for one in "$@"; do from=$to to=$one; done
case " $* " in *" remount,rw "*) exit 0;; *" -t efivarfs "*) exit 1;; *" -t tmpfs "*) from=$(mktemp -d);; *" bind "*) from=$from;; *) from=$(readlink -f "$from");; esac
# A link shows what is mounted below it as well, which a real mount does not.
[ "$(readlink -f "$from")" != "$(readlink -f "$to")" ] || exit 0
[ -d "$from" ] && { [ -L "$to" ] && rm "$to" || rmdir "$to"; } && ln -s "$from" "$to"
"""
CHROOT = """#!/bin/sh
echo "chroot $*" >> "$LOG"
case "$*" in
*back.py*) [ -e "$1/usr/bin/python3" ] && [ -e "$1$4" ] || exit 9
  for name in $PLACES; do [ -e "$1/mnt$name" ] || { echo "no $name" >> "$LOG"; exit 9; }; done
  exit "${STATUS:-0}";;
esac
"""


class ScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-upgrade-script-")))
        self.log = self.tmp / "log"
        self.places = ""
        (self.tmp / "bin").mkdir()
        for name, text in (("mount", MOUNT), ("chroot", CHROOT), ("reboot", '#!/bin/sh\necho reboot >> "$LOG"\n'),
                           ("umount", '#!/bin/sh\necho "umount $*" >> "$LOG"\n'), ("sleep", "#!/bin/sh\n"), ("sync", "#!/bin/sh\n")):
            (self.tmp / "bin" / name).write_text(text)
            (self.tmp / "bin" / name).chmod(0o755)

    def drive(self, uuid: str, *files: str) -> Path:
        """A drive with these files and, for each name that ends in /, folders."""
        drive = self.tmp / f"drive-{uuid}"
        for name in files:
            path = drive / name
            (path if name.endswith("/") else path.parent).mkdir(parents=True, exist_ok=True)
            if not name.endswith("/"):
                path.write_text("")
        link = self.tmp / "by-uuid" / uuid
        link.parent.mkdir(exist_ok=True)
        link.symlink_to(drive)
        return drive

    def copy(self, inside: str = FOLDER) -> list[str]:
        return [f"{inside}/back.py", f"{inside}/root/usr/bin/python3", *(f"{inside}/root/{name}/" for name in ("dev", "proc", "sys", "mnt", "run", "tmp"))]

    def start(self, root: Path, drives: str = "", source: str = "", answer: str = "", status: int = 0) -> str:
        text = SCRIPT.read_text(encoding="utf-8")
        for old, new in (("'@ROOT@'", "'aaaa||ext4'"), ("'@SOURCE@'", f"'{source}'"), ("'@DRIVES@'", f"'{drives}'"),
                         ("/proc/cmdline", f"{self.tmp}/cmdline"), ("/dev/disk/by-uuid", f"{self.tmp}/by-uuid"),
                         ("/run/caramos-before", f"{self.tmp}/run")):
            self.assertIn(old, text)
            text = text.replace(old, new)
        (self.tmp / "cmdline").write_text("root=UUID=aaaa ro loglevel=3 caramos.before\n")
        done = subprocess.run(["sh", "-c", text], input=answer, capture_output=True, text=True, timeout=30, check=False,
                              env={"PATH": f"{self.tmp}/bin:{os.environ['PATH']}", "LOG": str(self.log), "rootmnt": str(root),
                                   "PLACES": self.places, "STATUS": str(status),
                                   "COLUMNS_THERE": os.environ.get("COLUMNS_THERE", "")})
        self.said = done.stdout + done.stderr
        return self.log.read_text(encoding="utf-8")

    def went(self, log: str) -> bool:
        """back.py ran with all in its place, and nobody had to look at an error."""
        return "back.py /mnt" in log and "Xong." in self.said

    def test_one_drive(self) -> None:
        root = self.drive("aaaa", "boot/caramos-before/go", *self.copy())
        log = self.start(root)
        self.assertTrue(self.went(log), self.said)
        self.assertIn("reboot", log)

    def test_the_question_fits_the_console(self) -> None:
        """Seen on a machine: "phú" and "t." in two lines, and nothing round the word that is to be typed. A screen of 1024 pixels
        has 64 of the large letters in a line."""
        text = SCRIPT.read_text(encoding="utf-8")
        said = [match for match in re.findall(r'say "((?:[^"\\]|\\.)*)"[^"]*"((?:[^"\\]|\\.)*)"', text)
                if match[0].startswith(("Bạn muốn đưa máy", "Đang quay về"))]
        self.assertEqual(len(said), 2)
        lines = [line.replace('\\"', '"') for both in said for part in both for line in part.splitlines()]
        self.assertEqual([line for line in lines if len(line) > 64], [])
        # And all others that the console shows: what somebody reads from a live USB first may be longer, a terminal has more room.
        started = text[text.index("\ngive_up() {"):text.index('\nif [ -z "$START" ]; then')] + text[text.index("\ndrives others\n"):]
        words = re.findall(r'(say|give_up) "((?:[^"\\]|\\.)*)"\s*(?:\\\n\s*)?"((?:[^"\\]|\\.)*)"', started)
        self.assertGreater(len(words), 12)
        before = {"say": ("", ""), "give_up": ("Chưa làm tiếp được: ", "Could not go back: ")}
        said = [first + part for name, *both in words for first, part in zip(before[name], both)]
        self.assertEqual([line for part in said for line in part.splitlines() if len(line) > 64], [])
        self.assertTrue(any('"co"' in line for line in lines) and any('"yes"' in line for line in lines), lines)

    def test_the_letters_of_the_console(self) -> None:
        """Seen on a machine: black diamonds in the place of ạ, ế and ộ. The font of before had none of them."""
        log = self.start(self.drive("aaaa", "boot/caramos-before/go", *self.copy()))
        named = set(re.findall(r"Vietnamese-\w+", SCRIPT.read_text(encoding="utf-8")))
        self.assertIn("setfont Vietnamese-Fixed16", log)
        self.assertEqual({name for name in named if not name.startswith("Vietnamese-Fixed")}, set())
        said = {letter for letter in SCRIPT.read_text(encoding="utf-8") if ord(letter) > 126}
        for name in sorted(named):
            font = Path("/usr/share/consolefonts") / f"{name}.psf.gz"
            if not font.exists():
                self.skipTest("no fonts of console-setup here")
            # PSF 1 (all of Fixed): four bytes, 512 letters of `height` bytes, and then the characters of each in two bytes.
            data = gzip.decompress(font.read_bytes())
            self.assertEqual((data[:2], data[2] & 1), (b"\x36\x04", 1))
            table = data[4 + 512 * data[3]:]
            there = {chr(int.from_bytes(table[place:place + 2], "little")) for place in range(0, len(table), 2)}
            self.assertEqual(said - there, set(), name)

    def test_large_letters_where_there_is_room(self) -> None:
        root = self.drive("aaaa", "boot/caramos-before/go", *self.copy())
        (self.tmp / "bin/chroot").write_text(CHROOT + 'case "$*" in *"stty size") echo "48 $COLUMNS_THERE";; esac\n')
        for columns, large in ((80, False), (100, False), (128, True), (240, True)):
            with self.subTest(columns), mock.patch.dict(os.environ, {"COLUMNS_THERE": str(columns)}):
                self.log.unlink(missing_ok=True)
                (root / "boot/caramos-before/go").touch()
                self.assertEqual("setfont -d Vietnamese-Fixed13" in self.start(root), large)

    def test_nothing_is_written_into_the_copy(self) -> None:
        """back.py counts what is in it. vgchange alone leaves a folder in /run."""
        log = self.start(self.drive("aaaa", "boot/caramos-before/go", *self.copy()))
        for name in ("run", "tmp"):
            self.assertIn(f"/root/{name}\n", log)
            self.assertLess(log.index(f"/root/{name}\n"), log.index("chroot "))

    def test_another_start_is_none_of_its_business(self) -> None:
        root = self.drive("aaaa", "boot/caramos-before/go", *self.copy())
        with self.assertRaises(FileNotFoundError):
            text = SCRIPT.read_text(encoding="utf-8").replace("/proc/cmdline", "/dev/null")
            subprocess.run(["sh", "-c", text], env={"PATH": f"{self.tmp}/bin:{os.environ['PATH']}", "LOG": str(self.log),
                                                    "rootmnt": str(root)}, check=True)
            self.log.read_text(encoding="utf-8")

    def test_drives_of_their_own(self) -> None:
        """The copy itself is on that of /var, and the flag on that of /boot."""
        root = self.drive("aaaa", "boot/", "var/", "usr/")
        self.drive("bbbb", "caramos-before/go", "efi/")
        self.drive("cccc", "EFI/")
        inside = FOLDER.removeprefix("var/")
        self.drive("dddd", f"{inside}/back.py", *(f"{inside}/root/{name}/" for name in ("dev", "proc", "sys", "mnt", "run", "tmp", "usr")),
                   f"{inside}/drives/usr/bin/python3")
        self.drive("eeee", "bin/")
        self.places = "/boot/efi/EFI /usr/bin /var/lib"
        log = self.start(root, "bbbb|/boot|ext4||drives/boot\ncccc|/boot/efi|vfat||drives/boot-efi\n"
                               "eeee|/usr|ext4||drives/usr\ndddd|/var|ext4||drives/var")
        self.assertTrue(self.went(log), f"{self.said}\n{log}")
        # The module for vfat comes out of the copy.
        self.assertLess(log.index("modprobe"), log.index("mount -t vfat"))

    def test_timeshift_on_another_drive(self) -> None:
        root = self.drive("aaaa", "boot/caramos-before/go", f"{FOLDER}/back.py")
        there = "timeshift/snapshots/2026/localhost"
        self.drive("ffff", "timeshift/snapshots/2026/exclude.list", f"{there}/usr/bin/python3",
                   *(f"{there}/{name}/" for name in ("dev", "proc", "sys", "mnt", "run", "tmp")))
        log = self.start(root, source=f"ffff||{there}")
        self.assertTrue(self.went(log), self.said)
        self.assertIn("back.py /mnt /\n", log)
        self.assertTrue((root / FOLDER / "exclude.list").exists())

    def test_no_copy(self) -> None:
        """The computer starts as it did: it must not come here again and again."""
        root = self.drive("aaaa", "boot/", "var/")
        boot = self.drive("bbbb", "caramos-before/go")
        self.drive("dddd", "lib/")
        log = self.start(root, "bbbb|/boot|ext4||drives/boot\ndddd|/var|ext4||drives/var")
        self.assertFalse((boot / "caramos-before/go").exists())
        self.assertNotIn("back.py", log)
        self.assertIn("chưa có gì thay đổi", self.said)
        self.assertIn("reboot", log)

    def test_a_copy_that_is_not_whole(self) -> None:
        root = self.drive("aaaa", "boot/caramos-before/go", *self.copy())
        self.start(root, status=3)
        self.assertFalse((root / "boot/caramos-before/go").exists())
        self.assertIn("không còn nguyên vẹn", self.said)

    def test_a_drive_is_gone_in_the_middle_of_it(self) -> None:
        """The power went while the files were put back, and at the next start Timeshift's drive is not plugged in. The computer
        is neither release now: nobody may be told that nothing has changed, and the next start has to come here again."""
        there = "timeshift/snapshots/2026/localhost"
        for where in ("flag", "mark"):
            with self.subTest(where=where):
                name = f"half{where}"
                root = self.drive(name, "boot/caramos-before/go", f"{FOLDER}/way.json")
                if where == "flag":
                    (root / "boot/caramos-before/go").write_text("restoring\n")
                else:
                    (root / FOLDER / "way.json").write_text('{\n "schema": 1,\n "state": "restoring"\n}')
                log = self.start(root, source=f"ffff||{there}")
                self.assertTrue((root / "boot/caramos-before/go").exists())
                self.assertNotIn("chưa có gì thay đổi", self.said)
                self.assertNotIn("Nothing on the computer was changed", self.said)
                self.assertIn("dở", self.said)
                self.assertIn("reboot", log)

    def test_a_disk_without_room(self) -> None:
        root = self.drive("aaaa", "boot/caramos-before/go", *self.copy())
        self.start(root, status=4)
        self.assertFalse((root / "boot/caramos-before/go").exists())
        self.assertIn("không đủ chỗ", self.said)
        self.assertIn("chưa có gì thay đổi", self.said)

    def test_chosen_in_the_menu(self) -> None:
        for answer, goes in (("\n", False), ("khong\n", False), ("co\n", True), ("yes\n", True),
                             ('"co"\n', True), ("'YES'\n", True), ('"khong"\n', False)):
            with self.subTest(answer=answer):
                self.log.unlink(missing_ok=True)
                name = "r" + answer.strip().encode().hex()
                root = self.drive(name, "boot/caramos-before/vmlinuz", *self.copy())
                log = self.start(root, answer=answer)
                self.assertEqual("back.py /mnt" in log, goes, self.said)
                self.assertIn("reboot", log)


if __name__ == "__main__":
    unittest.main()
