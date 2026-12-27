"""Windows with BitLocker in the boot menu of CaramOS 2.x (series/resolute/payload/caramos-branding): which one is
started by the firmware itself, what the menu says for it, and what the program in front of the kernel's start does.

Everything runs on files in a temp folder: a firmware's list, a drive's header and `lsblk` made here. The real start,
with a real Windows and its TPM, was looked at on a machine (the pull request has the pictures).
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
PAYLOAD = PACKAGE_DIR / "series/resolute/payload/caramos-branding"
START = PAYLOAD / "boot/grub/caramos-windows"
FINDER = PAYLOAD / "usr/libexec/caramos/windows-with-bitlocker"
SETTINGS = PAYLOAD / "etc/default/grub.d/61_caramos-windows.cfg"
ENTRY = PAYLOAD / "etc/grub.d/30_caramos-windows"
GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
TRIES = "CaramosWindows-cfc8fc79-be2e-4ddc-97f0-9f98bfe298a0"
LOADER = "\\EFI\\Microsoft\\Boot\\bootmgfw.efi"
EFI, DATA = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7"
# With a zero byte, a line end, and bytes that a regular expression or printf would take for more than themselves.
WINDOWS, OTHER = "2a0a005c-255b-4e0a-9200-0a25002e5b0a", "2a0a005c-255b-4e0a-9200-0a25002e5b0b"
FIRMWARE_KEY, MENU_KEY = 0x0880, 0x0815  # PCR 7 and 11; 0, 2, 4 and 11: as read from the header of a real Windows 11
SHELLS = [["sh"]] + ([["busybox", "sh"]] if shutil.which("busybox") else [])  # the initrd's is busybox


def entry(partition: str, loader: str = LOADER, active: bool = True, name: str = "Windows Boot Manager") -> bytes:
    """A Boot#### variable as efivarfs shows it: four bytes of its own, then the firmware's."""
    drive = struct.pack("<BBHIQQ16sBB", 4, 1, 42, 1, 2048, 204800, uuid.UUID(partition).bytes_le, 2, 2)
    text = loader.encode("utf-16-le") + b"\0\0"
    path = drive + struct.pack("<BBH", 4, 4, 4 + len(text)) + text + b"\x7f\xff\x04\0"
    return struct.pack("<IIH", 7, int(active), len(path)) + name.encode("utf-16-le") + b"\0\0" + path + b"WINDOWS\0\x01"


def header(pcrs: int | None) -> bytes:
    """The start of a drive locked with BitLocker, its key bound to these PCRs (None: no TPM, a password alone)."""
    def record(what: int, kind: int, content: bytes) -> bytes:
        return struct.pack("<4H", 8 + len(content), what, kind, 1) + content

    def key(protection: int, inner: bytes) -> bytes:
        return record(2, 8, bytes(26) + struct.pack("<H", protection) + inner)

    records = record(7, 2, "TEST C:".encode("utf-16-le")) + key(0x0800, record(0, 3, bytes(20)))
    if pcrs is not None:
        records += key(0x0100, record(0, 2, b"T\0") + record(0, 6, struct.pack("<I", pcrs) + bytes(40)))
    block = b"-FVE-FS-" + bytes(56) + struct.pack("<4I", 48 + len(records), 1, 48, 48 + len(records)) + bytes(32) + records
    first = b"\xeb\x58\x90-FVE-FS-" + bytes(0xB0 - 11) + struct.pack("<3Q", 4096, 8192, 12288)
    return first + bytes(4096 - len(first)) + block


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-windows-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vars, self.bin = self.root / "efivars", self.root / "bin"
        self.vars.mkdir()
        self.bin.mkdir()
        # Whatever happens, nothing here reaches the machine it runs on.
        self.env = {"PATH": f"{self.bin}:{os.environ['PATH']}", "LC_ALL": "C.UTF-8", "CARAMOS_EFIVARS": str(self.vars),
                    "CARAMOS_RTC": str(self.root / "rtc"), "CARAMOS_SYSRQ": str(self.root / "sysrq"),
                    "CARAMOS_WINDOWS_START": str(START), "CARAMOS_GRUB_CFG": str(self.root / "grub.cfg")}

    def command(self, name: str, script: str) -> None:
        (self.bin / name).write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
        (self.bin / name).chmod(0o755)

    def firmware(self, number: str, content: bytes) -> None:
        (self.vars / f"Boot{number}-{GLOBAL}").write_bytes(content)


class StartTests(Case):
    """/boot/grub/caramos-windows, the first program of the kernel."""

    def find(self, partition: str) -> str:
        found = {subprocess.run([*shell, str(START), "find", partition], env=self.env, capture_output=True, text=True).stdout
                 for shell in SHELLS}
        self.assertEqual(len(found), 1, "the shells do not agree")
        return found.pop().strip()

    def start(self, partition: str, again: str = "") -> str:
        """What it says; `restart` when the computer would restart."""
        functions = START.read_text(encoding="utf-8").partition('\nif [ "$1" = find ]; then')[0]
        # Functions and not files in PATH: busybox' shell takes its own `reboot` before one of those.
        functions += "\nreboot() { echo restart; exit 0; }\nsleep() { :; }\nmount() { :; }\n"
        result = subprocess.run([*SHELLS[-1], "-c", f'{functions}\nstart_windows "$1" "$2"; echo "$why"', "sh", partition, again],
                                env=self.env, capture_output=True, text=True, timeout=30)
        self.assertFalse((self.root / "sysrq").exists())
        return result.stdout.strip()

    def test_finds_the_entry_by_its_loader_and_its_partition(self) -> None:
        self.firmware("0000", entry(WINDOWS, "\\EFI\\caramos\\shimx64.efi", name="CaramOS"))
        self.firmware("0002", entry(OTHER))
        self.firmware("000A", entry(WINDOWS, LOADER.upper()))
        self.assertEqual((self.find(WINDOWS), self.find(OTHER)), ("000A", "0002"))
        self.assertEqual(self.find("11111111-2222-3333-4444-555555555555"), "")
        self.assertEqual((self.find(""), self.find("gone")), ("", ""))

    def test_an_entry_that_is_switched_off_does_not_count(self) -> None:
        self.firmware("0002", entry(WINDOWS, active=False))
        self.assertEqual(self.find(WINDOWS), "")
        self.firmware("0003", entry(WINDOWS))
        self.assertEqual(self.find(WINDOWS), "0003")

    def test_sets_bootnext_alone_and_restarts(self) -> None:
        self.firmware("01A2", entry(WINDOWS))
        before = {path.name for path in self.vars.iterdir()}
        self.assertEqual(self.start(WINDOWS), "restart")
        self.assertEqual((self.vars / f"BootNext-{GLOBAL}").read_bytes(), b"\x07\0\0\0\xa2\x01")
        self.assertEqual({path.name for path in self.vars.iterdir()} - before, {f"BootNext-{GLOBAL}"})

    def test_what_is_missing_is_said_and_nothing_restarts(self) -> None:
        self.assertIn("|This computer's boot list has no Windows.", self.start(WINDOWS))
        self.assertIn("|Windows is no longer on the drive.", self.start("gone"))
        self.assertEqual(list(self.vars.iterdir()), [])

    def test_a_firmware_that_ignores_bootnext_is_asked_once(self) -> None:
        self.firmware("0003", entry(WINDOWS))
        self.start(WINDOWS)
        self.assertIn("|This computer cannot start it directly.", self.start(WINDOWS))
        self.assertFalse((self.vars / f"BootNext-{GLOBAL}").exists())
        self.assertEqual((self.vars / TRIES).read_bytes(), b"\x07\0\0\0never")

    @unittest.skipIf(os.geteuid() == 0, "root writes everywhere")
    def test_a_firmware_that_takes_no_new_variable(self) -> None:
        self.firmware("0003", entry(WINDOWS))
        self.vars.chmod(0o555)  # full, or read-only
        self.addCleanup(self.vars.chmod, 0o755)
        for again in ("", "1"):
            self.assertIn("|This computer cannot start it directly.", self.start(WINDOWS, again))

    def said(self, partition: str) -> str:
        """The words on the screen when Windows did not start."""
        text = START.read_text(encoding="utf-8")
        functions = text.partition('\nif [ "$1" = find ]; then')[0]
        words = "{\n" + text.partition("/caramos-windows.psf 2>/dev/null\n{\n")[2].partition("} > /dev/tty1")[0] + "}\n"
        script = f'{functions}\nreboot() {{ exit 0; }}\nsleep() {{ :; }}\nmount() {{ :; }}\npartition=$1\nstart_windows "$1" ""\n{words}'
        return subprocess.run([*SHELLS[-1], "-c", script, "sh", partition], env=self.env, capture_output=True, text=True, timeout=30).stdout

    def test_what_a_person_can_do_is_what_helps(self) -> None:
        # Where CaramOS mends its menu by itself a minute after its start, waiting helps; the firmware's own list would not.
        again, list_ = ("chờ một phút", "wait a minute"), ("F12", "Windows Boot Manager")
        missing = self.said(WINDOWS)  # the firmware's list has no Windows
        self.firmware("0003", entry(WINDOWS))
        self.start(WINDOWS)
        ignored = self.said(WINDOWS)
        for words in (missing, ignored):
            self.assertTrue(all(word in words for word in again), words)
            self.assertFalse(any(word in words for word in list_), words)
        gone = self.said("gone")
        self.assertFalse(any(word in gone for word in again + list_), gone)

    def test_the_minute_that_the_message_promises_is_enough(self) -> None:
        timer = (START.parents[2] / "usr/lib/systemd/system/caramos-windows-menu.timer").read_text(encoding="utf-8")
        self.assertIn("\nOnBootSec=45s\n", timer)
        self.assertIn("\nAccuracySec=1s\n", timer)  # else systemd may add a whole minute

    @unittest.skipIf(os.geteuid() == 0, "root writes everywhere")
    def test_a_full_memory_of_the_firmware_is_not_mended_by_waiting(self) -> None:
        self.firmware("0003", entry(WINDOWS))
        self.vars.chmod(0o555)
        self.addCleanup(self.vars.chmod, 0o755)
        self.assertIn("F12", self.said(WINDOWS))

    def test_the_message_is_gone_before_caramos_starts(self) -> None:
        last = START.read_text(encoding="utf-8").rpartition("\nsleep 9\n")[2]
        self.assertTrue(last.startswith("printf '\\033[2J\\033[H' > /dev/tty1"))

    def test_no_endless_restarts_when_the_menu_remembers_windows(self) -> None:
        self.firmware("0003", entry(WINDOWS))
        said = []
        for now in (1000, 1060, 1120, 1180, 1240):
            (self.root / "rtc").write_text(f"{now}\n", encoding="ascii")
            said.append(self.start(WINDOWS, "1"))
            (self.vars / f"BootNext-{GLOBAL}").unlink(missing_ok=True)  # the firmware takes it
        self.assertEqual(said[:3] + said[4:], ["restart"] * 4)
        self.assertIn("|Windows did not start, after three tries.", said[3])

    def test_days_with_windows_alone_are_no_endless_restart(self) -> None:
        self.firmware("0003", entry(WINDOWS))
        for now in range(1000, 6000, 500):
            (self.root / "rtc").write_text(f"{now}\n", encoding="ascii")
            self.assertEqual(self.start(WINDOWS, "1"), "restart")
            (self.vars / f"BootNext-{GLOBAL}").unlink()

    def test_only_the_kernel_starts_it(self) -> None:
        result = subprocess.run(["sh", str(START)], env=self.env, capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout), (2, ""))


class FinderTests(Case):
    """/usr/libexec/caramos/windows-with-bitlocker."""

    def drive(self, name: str, content: bytes) -> str:
        (self.root / name).write_bytes(content)
        return str(self.root / name)

    def disk(self, name: str, *parts: tuple[str, str, str, str, str], rm: bool = False) -> dict:
        return {"name": f"{self.root}/{name}", "parttype": None, "fstype": None, "uuid": None, "partuuid": None, "rm": rm, "children": [
            dict(zip(("name", "parttype", "fstype", "uuid", "partuuid"), part), rm=rm) for part in parts]}

    def finder(self, *disks: dict, skip: str = "", quiet: bool = True) -> list[str]:
        (self.root / "disks").write_text(json.dumps({"blockdevices": disks}), encoding="utf-8")
        self.command("lsblk", f"cat '{self.root}/disks'")
        result = subprocess.run(["python3", "-IB", str(FINDER)], env={**self.env, "GRUB_OS_PROBER_SKIP_LIST": skip},
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        if quiet:
            self.assertEqual(result.stderr, "")
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout.split()

    def computer(self, pcrs: int | None = FIRMWARE_KEY, name: str = "sda", loader: str = WINDOWS, ident: str = "1E9B-D545") -> dict:
        self.firmware("0003" if loader == WINDOWS else "0004", entry(loader))
        return self.disk(name, (f"/dev/{name}1", EFI, "vfat", ident, loader),
                         (self.drive(f"{name}3", header(pcrs)), DATA, "BitLocker", "", OTHER))

    def test_a_key_that_only_the_firmware_opens(self) -> None:
        self.assertEqual(self.finder(self.computer()), [f"1E9B-D545|{WINDOWS}|/dev/sda1|one"])

    def test_a_key_that_opens_behind_our_menu_stays_there(self) -> None:
        self.assertEqual(self.finder(self.computer(MENU_KEY)), [])
        self.assertEqual(self.finder(self.computer(None)), [])

    def test_a_key_bound_anew_while_the_firmware_started_it_stays_there(self) -> None:
        (self.root / "grub.cfg").write_text(f"\t# caramos-windows: {WINDOWS}\n", encoding="utf-8")
        self.assertEqual(self.finder(self.computer(MENU_KEY)), [f"1E9B-D545|{WINDOWS}|/dev/sda1|one"])
        self.assertEqual(self.finder(self.computer(None)), [])
        (self.root / "grub.cfg").write_text(f"\t# caramos-windows: {OTHER}\n", encoding="utf-8")
        self.assertEqual(self.finder(self.computer(MENU_KEY)), [])

    def test_a_firmware_that_ignored_bootnext_is_left_alone(self) -> None:
        computer = self.computer()
        (self.vars / TRIES).write_bytes(b"\x07\0\0\x001 1000")
        self.assertEqual(len(self.finder(computer)), 1)
        (self.vars / TRIES).write_bytes(b"\x07\0\0\0never")
        self.assertEqual(self.finder(computer), [])

    def test_a_damaged_drive_beside_a_good_one(self) -> None:
        good = header(FIRMWARE_KEY)
        damaged = {"far away": good[:0xB0] + b"\xff" * 24 + good[0xC8:], "cut off": good[:4096 + 70], "one sector": good[:100],
                   "endless records": good[:4096 + 112] + bytes(400), "short key": good[:4096 + 112] + struct.pack("<4H", 12, 2, 8, 1) + bytes(400)}
        for name, content in damaged.items():
            with self.subTest(name):
                computer = self.computer()
                self.drive("sda2", content)
                bad = dict(computer["children"][1], name=str(self.root / "sda2"))
                gone = dict(bad, name=str(self.root / "not there"))
                computer["children"][1:1] = [bad, gone]
                result = self.finder(computer, quiet=False)
                self.assertEqual(result, [f"1E9B-D545|{WINDOWS}|/dev/sda1|one"])

    def test_no_bitlocker_no_entry_no_uefi(self) -> None:
        plain = self.disk("sda", ("/dev/sda1", EFI, "vfat", "1E9B-D545", WINDOWS), ("/dev/sda3", DATA, "ntfs", "X", OTHER))
        self.firmware("0003", entry(WINDOWS))
        self.assertEqual(self.finder(plain), [])
        locked = self.computer()
        (self.vars / f"Boot0003-{GLOBAL}").unlink()
        self.assertEqual(self.finder(locked), [])
        self.vars.rmdir()
        self.assertEqual(self.finder(locked), [])

    def test_a_locked_stick_beside_an_open_windows(self) -> None:
        plain = self.disk("sda", ("/dev/sda1", EFI, "vfat", "1E9B-D545", WINDOWS), ("/dev/sda3", DATA, "ntfs", "X", OTHER))
        self.firmware("0003", entry(WINDOWS))
        stick = self.disk("sdb", (self.drive("sdb1", header(FIRMWARE_KEY)), DATA, "BitLocker", "", OTHER), rm=True)
        self.assertEqual(self.finder(plain, stick), [])

    def test_the_loader_on_another_disk_than_windows(self) -> None:
        self.firmware("0003", entry(WINDOWS))
        first = self.disk("sda", ("/dev/sda1", EFI, "vfat", "1E9B-D545", WINDOWS))
        second = self.disk("nvme0n1", (self.drive("nvme0n1p1", header(FIRMWARE_KEY)), DATA, "BitLocker", "", OTHER))
        self.assertEqual(self.finder(first, second), [f"1E9B-D545|{WINDOWS}|/dev/sda1|one"])

    def test_two_windows_and_one_that_the_person_hid(self) -> None:
        disks = [self.computer(), self.computer(MENU_KEY, "sdb", OTHER, "AAAA-0001")]
        self.assertEqual(self.finder(*disks), [f"1E9B-D545|{WINDOWS}|/dev/sda1|more"])
        self.assertEqual(self.finder(*disks, skip="AAAA-0001@/x 1e9b-d545@/EFI/Microsoft/Boot/bootmgfw.efi"), [])


LINUX = """function gfxmode {
	set gfxpayload="${1}"
}
menuentry 'CaramOS 2.0.0 Cinnamon' --class caramos $menuentry_id_option 'gnulinux-simple-1' {
	recordfail
	savedefault
	insmod part_gpt
	search --no-floppy --fs-uuid --set=root 1111-boot
	linux	/vmlinuz-7.3.0-23-generic root=/dev/mapper/sda5_crypt ro  quiet splash $vt_handoff
	initrd	/initrd.img-7.3.0-23-generic
}
submenu 'Advanced options' {
	menuentry 'an older one' {
		linux	/vmlinuz-7.0.0-1-generic
		initrd	/initrd.img-7.0.0-1-generic
	}
}
"""
LIB = """gettext_printf() { printf "$@"; }
grub_quote() { sed "s/'/'\\\\\\\\''/g"; }
grub_add_tab() { sed 's/^/\\t/'; }
save_default_entry() { [ "$GRUB_SAVEDEFAULT" != true ] || echo savedefault; }
prepare_grub_to_access_device() { echo "search --fs-uuid --set=root loader-of-$1"; }
make_system_path_relative_to_its_root() { echo "${1#/boot}"; }
"""


class MenuTests(Case):
    """/etc/grub.d/30_caramos-windows and its settings."""

    def setUp(self) -> None:
        super().setUp()
        self.folder = self.root / "grub.d"
        self.folder.mkdir()
        shutil.copy(ENTRY, self.folder)
        (self.root / "grub-mkconfig_lib").write_text(LIB, encoding="utf-8")
        self.linux(LINUX)

    def linux(self, text: str) -> None:
        (self.folder / "10_linux").write_text(f"#!/bin/sh\ncat <<'END'\n{text}END\n", encoding="utf-8")
        (self.folder / "10_linux").chmod(0o755)

    def menu(self, *windows: str, **settings: str) -> str:
        result = subprocess.run([str(self.folder / ENTRY.name)], capture_output=True, text=True, env={
            **self.env, **settings, "pkgdatadir": str(self.root), "CARAMOS_WINDOWS": "\n".join(windows)})
        self.assertEqual(result.returncode, 0, result.stderr)
        if result.stdout and shutil.which("grub-script-check"):
            subprocess.run(["grub-script-check"], input=result.stdout, text=True, check=True)
        return result.stdout

    def test_without_such_a_windows_the_menu_gets_nothing(self) -> None:
        self.assertEqual(self.menu(), "")

    def test_the_entry(self) -> None:
        menu = self.menu(f"1E9B-D545|{WINDOWS}|/dev/sda1|one")
        self.assertIn("menuentry 'Windows' --class windows --class os $menuentry_id_option 'osprober-efi-1E9B-D545' {", menu)
        self.assertIn("\t\t$caramos_linux\t/vmlinuz-7.3.0-23-generic root=/dev/mapper/sda5_crypt ro  quiet splash $vt_handoff "
                      "rdinit=/caramos-windows caramos.windows=$caramos_windows\n", menu)
        self.assertIn("\t\t$caramos_initrd\t/initrd.img-7.3.0-23-generic newc:caramos-windows:/grub/caramos-windows "
                      "newc:caramos-windows.psf:/grub/caramos-windows.psf\n", menu)
        self.assertIn(f"\t# caramos-windows: {WINDOWS}\n", menu)
        self.assertEqual(menu.count("menuentry '"), 1)
        for word in ("recordfail", "savedefault", "caramos.windows_again", "7.0.0-1"):
            self.assertNotIn(word, menu)
        self.assertIn("set timeout_style=menu", menu)
        # A menu that outlives the package: without our file Windows starts behind GRUB, as before.
        self.assertLess(menu.index("\telse\n"), menu.index("chainloader /EFI/Microsoft/Boot/bootmgfw.efi"))

    def test_no_system_for_the_os_prober_of_another_linux(self) -> None:
        """os-prober reads "linux" and "initrd" at the start of a line in the menus of other systems."""
        first = [line.split()[0] for line in self.menu(f"1E9B-D545|{WINDOWS}|/dev/sda1|one").splitlines() if line.strip()]
        self.assertEqual({"linux", "initrd"} & set(first), set())
        self.assertLessEqual({"$caramos_linux", "$caramos_initrd"}, set(first))

    def test_a_menu_that_remembers_the_last_choice(self) -> None:
        menu = self.menu(f"1E9B-D545|{WINDOWS}|/dev/sda1|one", GRUB_SAVEDEFAULT="true", GRUB_DEFAULT="saved")
        self.assertEqual(menu.count("\tsavedefault\n"), 1)
        self.assertIn(" caramos.windows=$caramos_windows caramos.windows_again\n", menu)

    def test_two_windows_have_their_drives_in_the_name(self) -> None:
        menu = self.menu(f"1E9B-D545|{WINDOWS}|/dev/sda1|more", f"AAAA-0001|{OTHER}|/dev/sdb1|more")
        self.assertIn("menuentry 'Windows (on /dev/sda1)'", menu)
        self.assertIn("menuentry 'Windows (on /dev/sdb1)'", menu)

    def test_without_a_kernel_entry_windows_is_still_there(self) -> None:
        self.linux("")
        menu = self.menu(f"1E9B-D545|{WINDOWS}|/dev/sda1|one")
        self.assertIn("chainloader /EFI/Microsoft/Boot/bootmgfw.efi\n}", menu)
        self.assertNotIn("rdinit", menu)

    def test_the_settings_do_nothing_without_the_programs(self) -> None:
        text = SETTINGS.read_text(encoding="utf-8")
        for before, now, skipped in (
                ("/etc/grub.d/30_caramos-windows", self.folder / ENTRY.name, True), ("/etc/grub.d/30_caramos-windows", "/nowhere", False)):
            self.command("finder", f"echo '1E9B-D545|{WINDOWS}|/dev/sda1|one'")
            script = text.replace(before, str(now)).replace("/usr/libexec/caramos/windows-with-bitlocker", str(self.bin / "finder"))
            result = subprocess.run(["sh", "-eu", "-c", f'GRUB_DISABLE_OS_PROBER=false\n{script}\necho "$CARAMOS_WINDOWS/${{GRUB_OS_PROBER_SKIP_LIST-}}"'],
                                    capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout, f"1E9B-D545|{WINDOWS}|/dev/sda1|one/ 1E9B-D545@/EFI/Microsoft/Boot/bootmgfw.efi\n" if skipped else "/\n")


class PackageTests(unittest.TestCase):
    def test_the_package_asks_for_the_program_s_python(self) -> None:
        self.assertTrue(FINDER.read_text(encoding="utf-8").startswith("#!/usr/bin/python3 "))
        depends = PACKAGE_DIR / "series/resolute/debian/caramos-branding.d/25-windows.depends"
        self.assertIn("python3", depends.read_text(encoding="utf-8").splitlines())


class RefreshTests(Case):
    """windows-with-bitlocker --refresh, once after each start."""

    def refresh(self, menu: str, want: str, update_grub: str) -> tuple[int, str]:
        (self.root / "grub.cfg").write_text(menu, encoding="utf-8")
        (self.root / "grub").write_text(f"CARAMOS_WINDOWS='{want}'\n", encoding="utf-8")
        self.command("dpkg-query", "echo installed")
        self.command("update-grub", update_grub)
        result = subprocess.run(["python3", "-IB", str(FINDER), "--refresh"], capture_output=True, text=True, env={
            **self.env, "CARAMOS_GRUB_CFG": str(self.root / "grub.cfg"), "CARAMOS_GRUB_DEFAULT": str(self.root / "grub")})
        left = sorted(path.name for path in self.root.glob("grub.cfg?*"))
        self.assertEqual(left, [])
        return result.returncode, (self.root / "grub.cfg").read_text(encoding="utf-8")

    def test_writes_the_menu_only_when_it_does_not_fit(self) -> None:
        line, has = f"1E9B-D545|{WINDOWS}|/dev/sda1|one", f"\t# caramos-windows: {WINDOWS}\n"
        for menu, want, after in (("plain\n", "", "plain\n"), (has, line, has), ("plain\n", line, "new\n"), (has, "", "new\n")):
            self.assertEqual(self.refresh(menu, want, 'echo new > "$2"'), (0, after))

    def test_a_menu_that_cannot_be_written_stays(self) -> None:
        for update_grub in ('echo half > "$2"; exit 1', ': > "$2"'):
            self.assertEqual(self.refresh("old\n", f"1E9B-D545|{WINDOWS}|/dev/sda1|one", update_grub), (1, "old\n"))

    def test_a_menu_that_somebody_else_writes_meanwhile_stays(self) -> None:
        # apt with a new kernel; and the package's own script, which has its half menu under the name .caramos-new
        other = f'echo half > "{self.root}/grub.cfg.caramos-new"; echo kernel > "{self.root}/x"; mv "{self.root}/x" "{self.root}/grub.cfg"'
        line = f"1E9B-D545|{WINDOWS}|/dev/sda1|one"
        self.assertEqual(self.refresh("old\n", line, f'{other}; echo new > "$2"; rm "{self.root}/grub.cfg.caramos-new"'), (0, "kernel\n"))


if __name__ == "__main__":
    unittest.main()
