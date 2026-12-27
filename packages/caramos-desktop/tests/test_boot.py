"""caramos-branding's boot menu and boot screen (TC-ID-06, TC-MS-18; plan-phase-2c.md, Task 6).

DebTests install the built .deb in a fake root, where the two boot commands are only named (`boot: would run`).
CommandTests run the functions of lib/boot.sh on files in a temp folder with stand-ins for update-grub,
update-initramfs and the others: PATH holds nothing else, so the ones of this machine cannot be reached. The real
postinst and postrm, not in a fake root, run in piuparts (tools/build/piuparts-scripts/*_caramos_boot).
"""

from __future__ import annotations

import hashlib
import itertools
import os
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from collections.abc import Callable
from pathlib import Path

from fakepkg import LIB, failpoints, make_deb, series, write_files
from harness import KILLED, FakeRoot, debs, ota_deb
from test_originals import GRUB_BACK, GRUB_NOW, grub_file

PACKAGE_DIR = Path(__file__).resolve().parents[1]
PAYLOAD = PACKAGE_DIR / "payload/caramos-branding"
AREAS = PACKAGE_DIR / "debian/caramos-branding.d"
MINT_CFG = "/etc/default/grub.d/50_linuxmint.cfg"
HIDDEN_CFG = f"{MINT_CFG}.distrib"
MINT_CFG_COPY = PAYLOAD / "usr/share/caramos/originals/22.3" / MINT_CFG.lstrip("/")
NAME_CFG = "/etc/default/grub.d/60_caramos.cfg"
THEME_CFG = "/etc/default/grub.d/60_caramos-theme.cfg"
GRUB = "/etc/default/grub"
GRUB_CFG = "/boot/grub/grub.cfg"
STATE = "/var/lib/caramos/boot-files"
SPLASH = "/usr/share/plymouth/themes/caramos"
THEMES = "/usr/share/plymouth/themes"
OURS, MINTS = f"{SPLASH}/caramos.plymouth", f"{THEMES}/mint-logo/mint-logo.plymouth"
SCREEN = {
    "caramos.plymouth": "686316b648ba9e8e",
    "animation-0001.png": "71007dfb8990e8e7",
    "throbber-0001.png": "71007dfb8990e8e7",
    "bullet.png": "35a1639fc8d2d770",
    "entry.png": "2496220b2327eaff",
    "lock.png": "2480452ed7c89d74",
}
# What the package puts into the initrd besides: the words of that question (test_passphrase.py).
HOOK = "../../../initramfs-tools/hooks/caramos-passphrase"
MENU = "set theme=($root)/boot/grub/themes/caramos/theme.txt\n"
# "Khế động" of caramos-ota 1.6.0. Its migration 20261210100000, which a package-built system does not run, chose it.
KHE_SCREEN = f"{THEMES}/caramos-khe/caramos-khe.plymouth"
KHE_FILES = {KHE_SCREEN: "khe\n", f"{THEMES}/caramos-khe/throbber-0001.png": "a frame\n"}
# caramos-ota's own file: its helper writes it in our postinst, and only the purge of caramos-ota deletes it.
RELEASE = "etc/caramos-release"
UPDATE_GRUB, UPDATE_INITRAMFS = "update-grub", "update-initramfs -u"


def strongest_alpha(png: bytes) -> int:
    """The least transparent pixel of a PNG with 8 bits for each of red, green, blue and alpha: 0 is an empty picture."""
    chunks, at = {}, 8
    while at < len(png):
        size, kind = struct.unpack(">I4s", png[at:at + 8])
        chunks[kind] = chunks.get(kind, b"") + png[at + 8:at + 8 + size]
        at += size + 12
    width, _height, *form = struct.unpack(">IIBBBBB", chunks[b"IHDR"])
    if form != [8, 6, 0, 0, 0]:
        raise AssertionError(f"not a plain RGBA picture: {form}")
    data, line, strongest = zlib.decompress(chunks[b"IDAT"]), bytearray(width * 4), 0
    for start in range(0, len(data), width * 4 + 1):
        how, above, line = data[start], line, bytearray(data[start + 1:start + 1 + width * 4])
        for i in range(len(line)):
            left, up, corner = (line[i - 4], above[i], above[i - 4]) if i > 3 else (0, above[i], 0)
            paeth = min((left, up, corner), key=lambda value: abs(left + up - corner - value))
            line[i] = (line[i] + (0, left, up, (left + up) // 2, paeth)[how]) % 256
        strongest = max(strongest, *line[3::4])
    return strongest


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def md5(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()


def commands(result: subprocess.CompletedProcess[str]) -> list[str]:
    """The boot commands a dpkg call in a fake root would have run, in their order."""
    return re.findall(r"^boot: would run (.*)$", result.stdout, re.MULTILINE)


class BootCase(unittest.TestCase):
    def folder(self, name: str) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix=f"caramos-boot-{name}-")
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)


class DebCase(BootCase):
    """Machines with the built caramos-branding, for this file and test_boot_name.py."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.branding = next(deb for deb in debs() if deb.name.startswith("caramos-branding_"))
        tmp = tempfile.TemporaryDirectory(prefix="caramos-boot-debs-")
        cls.addClassCleanup(tmp.cleanup)
        cls.debs = Path(tmp.name)
        # Its postinst registers Mint's boot screen, as the real one does.
        cls.mint = make_deb(
            cls.debs, "ubuntu-system-adjustments", {MINT_CFG: MINT_CFG_COPY.read_bytes(), MINTS: "mint\n"},
            postinst="#!/bin/sh\nset -e\n[ \"$1\" != configure ] || update-alternatives --install "
                     f"{THEMES}/default.plymouth default.plymouth {MINTS} 200\n")

    def repacked(self, version: str, files: dict[str, bytes | str] | None = None, **scripts: str) -> Path:
        """caramos-branding with another version, other files, and lines at the end of its scripts."""
        folder = self.folder("repacked")
        tree = folder / "tree"
        subprocess.run(["dpkg-deb", "-R", str(self.branding), str(tree)], check=True)
        control = tree / "DEBIAN/control"
        control.write_text(re.sub(r"^Version: .*$", f"Version: {version}", control.read_text(encoding="utf-8"),
                                  flags=re.MULTILINE), encoding="utf-8")
        write_files(tree, files)
        for name, line in scripts.items():
            script = tree / "DEBIAN" / name
            script.write_text(f"{script.read_text(encoding='utf-8')}\n{line}\n", encoding="utf-8")
        deb = folder / f"caramos-branding_{version}.deb"
        subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(tree), str(deb)], check=True, capture_output=True)
        return deb

    def mint_root(self, *, menu: str | None = "# Mint's menu\n") -> FakeRoot:
        root = FakeRoot(self.folder("root"))
        self.addCleanup(root.close)
        # caramos-branding's postinst writes the name of the system with caramos-ota's helper. Its moving boot screen
        # goes away again: each test says itself whether the machine has one.
        root.extract(ota_deb())
        shutil.rmtree(root.base / KHE_SCREEN.lstrip("/").rsplit("/", 1)[0])
        root.mint()
        root.install(self.mint)
        if menu is not None:
            root.write(GRUB_CFG, menu)
        return root

    def caramos_1x(self, *, menu: str = MENU, value: str | None = OURS) -> FakeRoot:
        """A 1.5.4 machine: hook 0900's boot screen (66 frames, a dangling default.png, its own link in the place of
        the alternative's), hook 0200's names and migration 20261005190000's theme."""
        root = self.mint_root(menu=menu)
        root.write(MINT_CFG, re.sub("GRUB_DISTRIBUTOR=.*", GRUB_NOW, root.read(MINT_CFG)))
        root.write(GRUB, grub_file(GRUB_NOW))
        root.write(THEME_CFG, (PAYLOAD / THEME_CFG.lstrip("/")).read_bytes())
        for name in ("theme.txt", "background.png"):
            root.write(f"/boot/grub/themes/caramos/{name}",
                       (PAYLOAD / "boot/grub/themes/caramos" / name).read_bytes())
        for kind, count in (("animation", 36), ("throbber", 30)):
            for number in range(1, count + 1):
                root.write(f"{SPLASH}/{kind}-{number:04}.png", "an old frame\n")
        root.write(OURS, "the old theme\n")
        (root.base / SPLASH.lstrip("/") / "default.png").symlink_to("03-sage-mist-2k.jpg")
        link = root.base / THEMES.lstrip("/") / "default.plymouth"
        link.unlink()
        link.symlink_to(OURS)
        self.alternatives(root, "--install", f"{THEMES}/default.plymouth", "default.plymouth", OURS, "300")
        if value:
            self.alternatives(root, "--set", "default.plymouth", value)
        return root

    def alternatives(self, root: FakeRoot, *args: str) -> str:
        command = ["update-alternatives", "--root", str(root.base), *args]
        result = subprocess.run(command, env=root.env(), capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def screen(self, root: FakeRoot) -> tuple[str, str]:
        """auto or manual, and the boot screen in use."""
        fields = dict(line.split(": ", 1) for line in
                      self.alternatives(root, "--query", "default.plymouth").split("\n\n")[0].splitlines()
                      if ": " in line)
        self.assertEqual(os.readlink(root.base / "etc/alternatives/default.plymouth"), fields["Value"])
        self.assertEqual(os.readlink(root.base / THEMES.lstrip("/") / "default.plymouth"),
                         "/etc/alternatives/default.plymouth")
        return fields["Status"], fields["Value"]

    def call(self, root: FakeRoot, *args: str | Path) -> subprocess.CompletedProcess[str]:
        result = root.dpkg(*map(str, args))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def settings(self, root: FakeRoot, name: str) -> str:
        """The value of a GRUB_ variable after GRUB's own files are read as grub-mkconfig reads them."""
        script = f'cd "$1/etc/default" && for x in ./grub ./grub.d/*.cfg; do [ ! -e "$x" ] || . "$x"; done; echo "${name}"'
        return subprocess.run(["sh", "-c", script, "sh", str(root.base)], env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                              capture_output=True, text=True, check=True).stdout.strip()

    def beside(self, root: FakeRoot) -> set[str]:
        """The files of grub.d that GRUB does not read."""
        return {path.name for path in (root.base / "etc/default/grub.d").iterdir() if path.suffix != ".cfg"}

    def names(self, root: FakeRoot) -> set[str]:
        """Every name grub-install can take: it reads /etc/default/grub, then the *.cfg of grub.d in an order that has
        nothing to do with their names (test_boot_name.py shows it), so here in every order. update-grub sorts them."""
        script = ('cd "$1/etc/default"; shift; unset GRUB_DISTRIBUTOR; for x in ./grub "$@"; do [ ! -e "$x" ] || . "$x"; '
                  'done; echo "$GRUB_DISTRIBUTOR"')
        files = [f"./grub.d/{path.name}" for path in (root.base / "etc/default/grub.d").glob("*.cfg")]
        return {subprocess.run(["sh", "-c", script, "sh", str(root.base), *order], capture_output=True, text=True,
                               env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}, check=True).stdout.strip()
                for order in itertools.permutations(files)}

    def sweep(self, start: Callable[[], FakeRoot], call: tuple[str, ...], check: Callable[[FakeRoot], None],
              at_cut: Callable[[FakeRoot], None]) -> None:
        """A power cut at each command of the call. What caramos-ota does then, dpkg --configure -a and the same call
        again, ends in the same state, and an initrd that was not built is built then. `at_cut` looks at the machine before
        anything has gone on."""
        killed = 0
        for kill_at in range(1, 120):
            root = start()
            result = root.dpkg(*call, kill_at=kill_at)
            if result.returncode != KILLED:
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                break
            killed += 1
            with self.subTest(kill_at=kill_at):
                at_cut(root)
                built = [*commands(result), *commands(self.call(root, "--configure", "-a")),
                         *commands(self.call(root, *call))]
                self.assertIn(UPDATE_INITRAMFS, built)
                check(root)
                self.assertEqual(list(root.base.glob("var/lib/caramos/*.caramos-new")), [])
        else:
            self.fail("the call has more commands than the sweep has cuts: raise the range")
        self.assertGreater(killed, 0, "no call was killed: the sweep tested nothing")


class DebTests(DebCase):
    # --- the boot menu

    def test_id06_name_and_original(self) -> None:
        root = self.caramos_1x()
        self.assertTrue(sha256(root.read(MINT_CFG).encode()).startswith("dfe11a6d2e7c"))
        result = self.call(root, "--install", self.branding)
        self.assertIn(f"original: put back {MINT_CFG}", result.stdout)
        self.assertEqual(md5(root.read(HIDDEN_CFG)), "3dacba813a3683e93835ec737e72ba05")
        for machine in (root, self.mint_root()):
            self.call(machine, "--install", self.branding)
            self.assertEqual(self.names(machine), {"CaramOS"})
            self.assertFalse((machine.base / MINT_CFG.lstrip("/")).exists())
            self.assertEqual(self.settings(machine, "GRUB_DISTRIBUTOR"), "CaramOS")
            self.assertEqual(self.settings(machine, "GRUB_DISABLE_OS_PROBER"), "false")
            self.assertEqual(self.settings(machine, "GRUB_THEME"), "/boot/grub/themes/caramos/theme.txt")

    def test_the_menu_after_a_start_that_did_not_end_waits_10_seconds(self) -> None:
        """A shutdown at the login screen leaves GRUB's recordfail mark (caramos-boot-success clears it after a minute
        of desktop): Ubuntu's menu then waited 30 seconds. A value of the person's own stays, also 0."""
        root = self.mint_root()
        self.call(root, "--install", self.branding)
        self.assertEqual(self.settings(root, "GRUB_RECORDFAIL_TIMEOUT"), "10")
        for own in ("30", "0", ""):
            with self.subTest(own=own):
                root.write(GRUB, f'GRUB_RECORDFAIL_TIMEOUT="{own}"\n')
                self.assertEqual(self.settings(root, "GRUB_RECORDFAIL_TIMEOUT"), own)
        # A menu that a person gave more time, as beside Windows, is not cut to 10 seconds after such a start.
        for menu, wait in (("0", "10"), ("5", "10"), ("10", "10"), ("30", "30"), ("120", "120"), ("-1", "-1"),
                           ("", "10"), ("abc", "10")):
            with self.subTest(menu=menu):
                root.write(GRUB, f'GRUB_TIMEOUT="{menu}"\n')
                self.assertEqual(self.settings(root, "GRUB_RECORDFAIL_TIMEOUT"), wait)

    def test_a_name_of_the_persons_own(self) -> None:
        # The advice in 60_caramos.cfg: the name is changed there. In a file of its own it would be a second one, and
        # grub-install would take either.
        root = self.mint_root()
        root.write(GRUB, 'GRUB_THEME=""\n')
        self.call(root, "--install", self.branding)
        root.write(NAME_CFG, root.read(NAME_CFG).replace('"CaramOS"', '"Lan"'))
        self.call(root, *FakeRoot.UNATTENDED, "--install", self.repacked("9"))
        self.assertEqual((self.names(root), self.settings(root, "GRUB_THEME")), ({"Lan"}, ""))
        root.write("/etc/default/grub.d/99_lan.cfg", 'GRUB_DISTRIBUTOR="Other"\n')
        self.assertEqual(self.names(root), {"Lan", "Other"})

    def test_only_our_grub_line_changes(self) -> None:
        today = grub_file(GRUB_NOW)
        dual_boot = today.replace("GRUB_TIMEOUT=0", "GRUB_TIMEOUT=10")
        nomodeset = today.replace('GRUB_CMDLINE_LINUX=""', 'GRUB_CMDLINE_LINUX="nomodeset"')
        lans = grub_file('GRUB_DISTRIBUTOR="Lan"')
        # The checksums are of Mint 22.3's file. Mint 27's has another line there: that of the package's series.
        self.assertEqual([md5(text.replace(GRUB_NOW, GRUB_BACK)) for text in (today, dual_boot)],
                         ["2dd326fda84206926add7d39ebbf6c24", "b5a62cb14febe19b7194cbadb196d14e"])
        line = series.source(PACKAGE_DIR, "debian/caramos-branding.d/20-boot.line-back").read_text(encoding="utf-8")
        back = line.rstrip("\n").split("\t")[2]
        for content, expected in (
            *((text, md5(text.replace(GRUB_NOW, back))) for text in (today, dual_boot, nomodeset)),
            (lans, md5(lans)),
        ):
            with self.subTest(expected=expected):
                root = self.caramos_1x()
                root.write(GRUB, content)
                self.call(root, "--install", self.branding)
                self.assertEqual(md5(root.read(GRUB)), expected)

    def test_menu_theme_kept_as_it_is(self) -> None:
        shipped = (PAYLOAD / THEME_CFG.lstrip("/")).read_text(encoding="utf-8")
        edited = shipped + "GRUB_GFXMODE=800x600\n"
        # Like every file of ours in /etc: over an edited one nobody is asked, and ours stays next to it (TC-MS-03).
        # GRUB reads *.cfg only.
        for content, options, beside in (
            (shipped, (), set()),
            (edited, FakeRoot.UNATTENDED, {"60_caramos-theme.cfg.dpkg-dist"}),
        ):
            with self.subTest(edited=content != shipped):
                root = self.caramos_1x()
                root.write(THEME_CFG, content)
                self.call(root, *options, "--install", self.branding)  # a question would fail: stdin is closed
                self.assertEqual(root.read(THEME_CFG), content)
                self.assertEqual(self.beside(root), beside | {"50_linuxmint.cfg.distrib"})

    # --- the boot screen

    def test_boot_screen_is_registered(self) -> None:
        for name, root, expected in (
            ("Mint", self.mint_root(), ("auto", OURS)),
            ("1.x", self.caramos_1x(), ("manual", OURS)),
            ("1.x in auto mode", self.caramos_1x(value=None), ("auto", OURS)),
            ("a person's choice", self.caramos_1x(value=MINTS), ("manual", MINTS)),
        ):
            with self.subTest(machine=name):
                self.call(root, "--install", self.branding)
                self.assertEqual(self.screen(root), expected)
                # Again, without a word: the link is already there. (Other fragments may have something to say.)
                self.assertNotIn("update-alternatives", self.call(root, "--install", self.branding).stderr)
                self.assertEqual(self.screen(root), expected)

    def test_the_moving_boot_screen_of_caramos_ota(self) -> None:
        def machine(start: Callable[[], FakeRoot], **options: str | None) -> FakeRoot:
            root = start(**options)
            for path, content in KHE_FILES.items():
                root.write(path, content)
            return root

        chosen = machine(self.caramos_1x)  # as 1.6.0 left it
        self.alternatives(chosen, "--install", f"{THEMES}/default.plymouth", "default.plymouth", KHE_SCREEN, "100")
        self.alternatives(chosen, "--set", "default.plymouth", KHE_SCREEN)
        for name, root, expected in (
            ("Mint, and a new installation", machine(self.mint_root), ("auto", KHE_SCREEN)),
            ("1.6.0", chosen, ("manual", KHE_SCREEN)),
            ("Khế tĩnh, chosen", machine(self.caramos_1x), ("manual", OURS)),
            ("a person's choice", machine(self.caramos_1x, value=MINTS), ("manual", MINTS)),
        ):
            with self.subTest(machine=name):
                self.call(root, "--install", self.branding)
                self.assertEqual(self.screen(root), expected)
                self.assertIn(f"Alternative: {KHE_SCREEN}\nPriority: 310\n",
                              self.alternatives(root, "--query", "default.plymouth"))
        # Its pictures are in the initrd too: a new one when they change, none when they do not.
        root.write(GRUB_CFG, MENU)
        self.assertEqual(commands(self.call(root, "--install", self.repacked("9.1"))), [])
        root.write(f"{THEMES}/caramos-khe/throbber-0001.png", "another frame\n")
        self.assertEqual(commands(self.call(root, "--install", self.repacked("9.2"))), [UPDATE_INITRAMFS])
        self.assertEqual(commands(self.call(root, "--install", self.repacked("9.3"))), [])
        # The files stay, caramos-ota has them, but the choice goes with the package.
        self.call(chosen, "--remove", "caramos-branding")
        self.assertEqual(self.screen(chosen), ("auto", MINTS))
        self.assertNotIn("caramos", self.alternatives(chosen, "--query", "default.plymouth"))

    def test_the_moving_boot_screen_is_caramos_otas(self) -> None:
        # The path the fragments name is the one that caramos-ota ships and CaramOS Looks chooses.
        self.assertTrue((PACKAGE_DIR.parent / "caramos-ota" / KHE_SCREEN.lstrip("/")).is_file())
        for script in ("postinst", "prerm"):
            self.assertIn(KHE_SCREEN, (AREAS / f"20-boot.{script}").read_text(encoding="utf-8"))

    def test_theme_is_complete(self) -> None:
        folder = PAYLOAD / SPLASH.lstrip("/")
        contents = {path.name: path.read_bytes() for path in folder.iterdir()}
        self.assertEqual({name: sha256(content)[:16] for name, content in contents.items()}, SCREEN)
        self.assertLess(sum(map(len, contents.values())), 45_000)
        text = contents["caramos.plymouth"].decode()
        self.assertEqual(re.findall("^(?:ImageDir|ModuleName)=(.*)$", text, re.MULTILINE), ["two-step", SPLASH])
        # What two-step loads from ImageDir without a fallback: the dialog's three pictures and the frames.
        self.assertLessEqual({"lock.png", "entry.png", "bullet.png", "throbber-0001.png"}, set(contents))
        named = re.search(r"sha256sum ([^)\n]*)\)", (AREAS / "20-boot.postinst").read_text(encoding="utf-8"))[1].split()
        self.assertEqual(sorted(named), sorted([*SCREEN, HOOK]))

    # --- the two slow commands

    def test_boot_commands(self) -> None:
        for name, root, expected in (
            ("Mint", self.mint_root(), [UPDATE_GRUB, UPDATE_INITRAMFS]),
            ("1.x", self.caramos_1x(), [UPDATE_INITRAMFS]),
            ("1.x without the theme in its menu", self.caramos_1x(menu="#\n"), [UPDATE_GRUB, UPDATE_INITRAMFS]),
            ("no menu, as in the ISO build", self.mint_root(menu=None), [UPDATE_INITRAMFS]),
        ):
            with self.subTest(machine=name):
                self.assertEqual(commands(self.call(root, "--install", self.branding)), expected)
                self.assertEqual(sorted(root.read(STATE).split()[1::2]), sorted([*SCREEN, HOOK]))
        # The real update-grub would have named the theme.
        root.write(GRUB_CFG, MENU)
        self.assertEqual(commands(self.call(root, "--install", self.repacked("9.1"))), [])
        picture = {f"{SPLASH}/lock.png": b"another picture"}
        self.assertEqual(commands(self.call(root, "--install", self.repacked("9.2", picture))), [UPDATE_INITRAMFS])
        self.assertEqual(commands(self.call(root, "--install", self.repacked("9.3", picture))), [])
        words = {**picture, "/usr/share/initramfs-tools/hooks/caramos-passphrase": "#!/bin/sh\n"}
        self.assertEqual(commands(self.call(root, "--install", self.repacked("9.4", words))), [UPDATE_INITRAMFS])
        self.assertEqual(commands(self.call(root, "--remove", "caramos-branding")), [UPDATE_GRUB, UPDATE_INITRAMFS])
        self.assertFalse((root.base / STATE.lstrip("/")).parent.exists())
        root.write(GRUB_CFG, "#\n")
        result = self.call(root, "--install", self.branding)
        self.assertEqual(commands(result), [UPDATE_GRUB, UPDATE_INITRAMFS])
        self.call(root, "--remove", "caramos-branding")
        self.assertEqual(commands(self.call(root, "--purge", "caramos-branding")), [UPDATE_GRUB])

    def test_a_purge_runs_each_command_once(self) -> None:
        # dpkg --purge of an installed package runs `postrm remove` and `postrm purge` in one call.
        root = self.caramos_1x()
        self.call(root, "--install", self.branding)
        self.assertEqual(commands(self.call(root, "--purge", "caramos-branding")), [UPDATE_INITRAMFS, UPDATE_GRUB])

    def test_a_menu_without_our_theme_waits_for_the_purge(self) -> None:
        root = self.mint_root()
        self.call(root, "--install", self.branding)
        self.assertEqual(commands(self.call(root, "--remove", "caramos-branding")), [UPDATE_INITRAMFS])

    def test_the_package_asks_for_no_initrd_by_a_trigger(self) -> None:
        # debhelper writes one for a package with a hook in it: a new initrd with every version, and a full /boot would stop dpkg.
        said = subprocess.run(["dpkg-deb", "--info", str(self.branding), "triggers"], capture_output=True, text=True, check=False).stdout
        self.assertNotIn("update-initramfs", said)

    def test_initramfs_tools_builds_it_anyway(self) -> None:
        # Another package of the same call has asked initramfs-tools for a new initrd (plymouth-theme-spinner does): one
        # is enough, and its trigger runs after our postinst.
        tools = make_deb(self.folder("tools"), "initramfs-tools", {"/usr/share/x": "x"},
                         triggers="interest-await update-initramfs\n",
                         postinst='#!/bin/sh\n[ "$1" != triggered ] || echo "initramfs-tools: built"\n')
        other = make_deb(self.folder("other"), "a-package", {"/usr/share/y": "y"},
                         triggers="activate-noawait update-initramfs\n")
        root = self.mint_root()
        self.call(root, "--install", tools)
        self.call(root, "--install", other)  # its trigger is through
        result = self.call(root, "--install", other, self.branding)
        self.assertEqual(commands(result), [UPDATE_GRUB])
        self.assertIn("initramfs-tools: built", result.stdout.partition("boot: initramfs-tools ")[2])
        self.assertTrue(root.read(STATE))
        # On its own, the package does not wait for a trigger that nobody fired.
        self.assertEqual(commands(self.call(root, "--install", self.repacked("9", {f"{SPLASH}/lock.png": "2"}))),
                         [UPDATE_GRUB, UPDATE_INITRAMFS])

    def test_abort_remove(self) -> None:
        root = self.caramos_1x(value=None)
        self.call(root, "--install", self.repacked("9", prerm="exit 1"))
        result = root.dpkg("--remove", "caramos-branding")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(root.status("caramos-branding"), "ri", result.stdout + result.stderr)  # installed
        self.assertEqual(self.screen(root), ("auto", OURS))
        self.assertEqual(commands(result), [])
        self.assertTrue(root.read(STATE))

    def test_a_broken_branding_step_never_stops_dpkg(self) -> None:
        # The database of the alternatives, or our state file's folder, is no longer what it was.
        for path in ("var/lib/dpkg/alternatives/default.plymouth", "var/lib/caramos"):
            with self.subTest(path=path):
                root = self.mint_root()
                broken = root.base / path
                broken.write_text("nonsense\n", encoding="utf-8")
                result = self.call(root, "--install", self.branding)
                self.assertEqual(root.status("caramos-branding"), "ii")
                self.assertRegex(result.stdout, r"(?m)^boot: .*(not registered|not written down)")
                self.call(root, "--remove", "caramos-branding")
                self.call(root, "--purge", "caramos-branding")

    def test_read_only_boot(self) -> None:
        # The folder without its w bit stands for a read-only mount; test -w asks the kernel in both cases.
        root = self.mint_root()
        boot = root.base / "boot"
        self.addCleanup(boot.chmod, 0o755)

        def refused(status: str, repair: str, *args: str) -> None:
            boot.chmod(0o555)
            result = root.dpkg(*args)
            boot.chmod(0o755)
            self.assertNotEqual(result.returncode, 0)
            self.assertRegex(result.stdout, f"(?m)^boot: /boot is read-only.* /boot\\), then run {repair}$")
            self.assertEqual(root.status("caramos-branding"), status, result.stdout + result.stderr)
            audit = subprocess.run(["dpkg", f"--admindir={root.admindir}", "--audit"], capture_output=True, text=True,
                                   check=True, env=root.env())
            self.assertNotIn("caramos-branding", audit.stdout)

        before = root.leftovers()
        again, fix_broken = "the same command again", "sudo apt --fix-broken install, and the same command again"
        refused("in", again, "--install", str(self.branding))
        self.assertEqual(root.leftovers(), before)
        self.call(root, "--install", self.branding)
        # apt goes on with caramos-settings-common, whose new version the old caramos-branding does not accept.
        refused("ii", fix_broken, "--install", str(self.repacked("9")))
        refused("ri", again, "--remove", "caramos-branding")
        self.assertEqual(self.screen(root), ("auto", OURS))
        self.call(root, "--install", self.repacked("9"))
        self.call(root, "--purge", "caramos-branding")
        self.assertEqual(root.leftovers(), sorted([*before, RELEASE]))

    def test_install_killed_anywhere(self) -> None:
        def check(root: FakeRoot) -> None:
            self.assertEqual(self.screen(root)[1], OURS)
            self.assertTrue(root.read(STATE))
            self.assertEqual(root.read(HIDDEN_CFG), MINT_CFG_COPY.read_text(encoding="utf-8"))
            self.assertEqual(self.beside(root), {"50_linuxmint.cfg.distrib"})

        def at_cut(root: FakeRoot) -> None:
            # A GRUB update may come next: not for one moment does a 1.x machine have another name.
            self.assertEqual(self.names(root), {"CaramOS"})

        deb = failpoints(self.branding, self.folder("failpoints"))
        self.sweep(self.caramos_1x, ("--install", str(deb)), check, at_cut)

    def test_removal_killed_anywhere(self) -> None:
        deb = failpoints(self.branding, self.folder("failpoints"))

        def installed() -> FakeRoot:
            root = self.caramos_1x()
            self.call(root, "--install", deb)
            return root

        def check(root: FakeRoot) -> None:
            self.assertEqual(self.screen(root), ("auto", MINTS))
            self.assertFalse((root.base / STATE.lstrip("/")).exists())
            self.assertEqual(root.read(MINT_CFG), MINT_CFG_COPY.read_text(encoding="utf-8"))
            self.assertEqual(self.beside(root), set())

        def at_cut(root: FakeRoot) -> None:
            whole = [root.read(path) for path in (MINT_CFG, HIDDEN_CFG) if (root.base / path.lstrip("/")).exists()]
            self.assertIn(MINT_CFG_COPY.read_text(encoding="utf-8"), whole)

        self.sweep(installed, ("--remove", "caramos-branding"), check, at_cut)

    def test_removed(self) -> None:
        root = self.mint_root()
        before = root.leftovers()
        self.call(root, "--install", self.branding)
        self.call(root, "--purge", "caramos-branding")
        self.assertEqual(self.screen(root), ("auto", MINTS))
        # etc/alternatives and its log are dpkg's own, and Mint's boot screen made them before.
        self.assertIn("var/log/alternatives.log", before)
        self.assertEqual(root.leftovers(), sorted([*before, RELEASE]))


class FragmentTests(BootCase):
    """What the postinst and postrm fragments do when a boot command fails: caramos_boot_menu and caramos_boot_initrd are
    stand-ins, which a fake root cannot make fail."""

    def run_fragment(self, root: Path, script: str, event: str, failing: str = "") -> list[str]:
        # A function of sh cannot be called update-alternatives.
        stubs = "".join(f'{name}() {{ echo {name}; case "{failing}" in {name} | both) return 1 ;; esac; }}\n'
                        for name in ("caramos_boot_menu", "caramos_boot_initrd", "alternatives"))
        text = (AREAS / f"20-boot.{script}").read_text(encoding="utf-8")
        text = text.replace("update-alternatives --install", "alternatives --install")
        # No state of the package: the database of this machine is not asked.
        text = text.replace("dpkg-query -W", "false")
        result = subprocess.run(
            ["/bin/sh", "-c", f'set -e\n. "{LIB}/common.sh"\n{stubs}(\n{text})\necho end\n', "sh", event],
            capture_output=True, text=True, check=False, env={"PATH": "/usr/bin:/bin", "DPKG_ROOT": str(root)})
        self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
        self.assertEqual(result.stdout.splitlines()[-1], "end")
        return re.findall("^caramos_boot_.*$", result.stdout, re.MULTILINE)

    def machine(self) -> Path:
        root = self.folder("fragment")
        shutil.copytree(PAYLOAD / SPLASH.lstrip("/"), root / SPLASH.lstrip("/"))
        shutil.copytree(PAYLOAD / "usr/share/initramfs-tools", root / "usr/share/initramfs-tools")
        write_files(root, {GRUB_CFG: "#\n"})
        (root / "var/lib").mkdir(parents=True)
        return root

    def test_the_question_for_the_disks_passphrase_can_be_seen(self) -> None:
        # Wholly transparent until 1.7.0.1: on a computer with an encrypted disk nobody saw a field, or that it took keys.
        for folder in (PAYLOAD / SPLASH.lstrip("/"), (PACKAGE_DIR.parent / "caramos-ota" / KHE_SCREEN.lstrip("/")).parent):
            for name in ("entry.png", "bullet.png", "lock.png"):
                with self.subTest(folder.name, name=name):
                    self.assertGreater(strongest_alpha((folder / name).read_bytes()), 200)

    def test_a_failed_command_is_tried_again(self) -> None:
        both = ["caramos_boot_menu", "caramos_boot_initrd"]
        for failing in both:
            with self.subTest(failing=failing):
                root = self.machine()
                state = root / STATE.lstrip("/")
                self.assertEqual(self.run_fragment(root, "postinst", "configure", failing), both)
                self.assertFalse(state.exists())
                self.assertEqual(self.run_fragment(root, "postinst", "configure"), both)
                self.assertTrue(state.exists())
                self.assertEqual(self.run_fragment(root, "postinst", "configure"), [])

    def test_the_state_never_names_an_older_initrd(self) -> None:
        # Another picture comes, its initrd is built, but the menu fails; then the first picture comes back. The initrd
        # holds the other one, so the state file must not say that nothing is to do.
        both = ["caramos_boot_menu", "caramos_boot_initrd"]
        root = self.machine()
        self.run_fragment(root, "postinst", "configure")
        picture = root / SPLASH.lstrip("/") / "lock.png"
        first = picture.read_bytes()
        picture.write_bytes(b"another picture")
        self.assertEqual(self.run_fragment(root, "postinst", "configure", "caramos_boot_menu"), both)
        self.assertFalse((root / STATE.lstrip("/")).exists())
        picture.write_bytes(first)
        self.assertEqual(self.run_fragment(root, "postinst", "configure"), both)

    def test_no_initrd_without_the_boot_screen(self) -> None:
        root = self.machine()
        self.assertEqual(self.run_fragment(root, "postinst", "configure", "alternatives"), [])
        shutil.rmtree(root / SPLASH.lstrip("/"))
        self.assertEqual(self.run_fragment(root, "postinst", "configure"), [])
        self.assertFalse((root / STATE.lstrip("/")).exists())

    def test_removal_goes_on(self) -> None:
        root = self.machine()
        self.run_fragment(root, "postinst", "configure")
        (root / GRUB_CFG.lstrip("/")).write_text(MENU, encoding="utf-8")
        self.assertEqual(self.run_fragment(root, "postrm", "remove", "both"),
                         ["caramos_boot_menu", "caramos_boot_initrd"])
        self.assertFalse((root / STATE.lstrip("/")).parent.exists())
        self.assertEqual(self.run_fragment(root, "postrm", "purge", "both"), ["caramos_boot_menu"])

    def test_nothing_for_other_events(self) -> None:
        for script, events in (("postinst", ("abort-remove", "abort-upgrade", "abort-deconfigure", "triggered")),
                               ("postrm", ("upgrade", "failed-upgrade", "abort-install", "abort-upgrade", "disappear"))):
            for event in events:
                with self.subTest(script=script, event=event):
                    self.assertEqual(self.run_fragment(self.machine(), script, event), [])


class CommandTests(BootCase):
    """lib/boot.sh with stand-ins, on files of a temp folder: DPKG_ROOT is empty, as on a machine."""

    TOOLS = ("sh", "cat", "cp", "dirname", "grep", "mv", "printf", "readlink", "realpath", "rm", "sync", "tail", "tr")
    OLD_MENU = "# the old menu\n"

    def setUp(self) -> None:
        self.top = self.folder("commands")
        self.bin = self.top / "bin"
        self.bin.mkdir()
        for tool in self.TOOLS:
            (self.bin / tool).symlink_to(shutil.which(tool, path="/usr/bin:/bin"))
        self.calls = self.top / "calls"
        self.calls.touch()
        self.menu = self.top / "grub.cfg"
        self.menu.write_text(self.OLD_MENU, encoding="utf-8")
        self.menu.chmod(0o640)
        self.stand_in("logger", "exit 0")
        self.stand_in("dpkg-query", 'printf "%s" "${INITRAMFS_TOOLS:-installed}"')
        self.stand_in("findmnt", "exit 1")
        self.stand_in("mountpoint", "exit 1")

    def stand_in(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(f'#!/bin/sh\necho "{name} $* [${{DPKG_MAINTSCRIPT_PACKAGE-unset}}]" >> "{self.calls}"\n{body}\n',
                        encoding="utf-8")
        path.chmod(0o755)

    def sh(self, call: str, **env: str) -> subprocess.CompletedProcess[str]:
        script = f'set -e\n. "{LIB}/common.sh"\n. "{LIB}/boot.sh"\ncode=0\n{call} || code=$?\necho "exit $code"\n'
        result = subprocess.run(
            ["/bin/sh", "-c", script], cwd=self.top, capture_output=True, text=True, check=False,
            env={"PATH": str(self.bin), "LC_ALL": "C.UTF-8", "DPKG_ROOT": "", "DPKG_MAINTSCRIPT_PACKAGE": "p", **env})
        self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
        return result

    def ran(self, name: str) -> list[str]:
        return [line for line in self.calls.read_text(encoding="utf-8").splitlines() if line.startswith(f"{name} ")]

    def write_menu(self) -> subprocess.CompletedProcess[str]:
        return self.sh(f'caramos_boot_menu_at "{self.menu}"')

    def assert_old_menu(self, result: subprocess.CompletedProcess[str], reason: str) -> None:
        self.assertIn("exit 1\n", result.stdout)
        self.assertRegex(result.stdout, f"(?m)^boot: update-grub failed: .*{reason}")
        self.assertEqual(self.menu.read_text(encoding="utf-8"), self.OLD_MENU)
        self.assertEqual([path.name for path in self.top.glob("grub.cfg*")], ["grub.cfg"])

    # grub-mkconfig's own way with -o FILE: it writes FILE.new, then copies that over FILE.
    MKCONFIG = 'while [ $# -gt 1 ]; do shift; done\necho "# new" > "$1.new"\n'

    def test_no_menu_while_a_kernel_is_not_finished(self) -> None:
        """A driver did not build for it: no initrd yet, and update-grub would make it the first entry."""

        states = {
            "unpacked": True, "half-installed": True, "half-configured": True,
            # what dpkg says in the handover's own call of apt, seen on a computer with evdi and the 7.0 kernel
            "triggers-pending": True, "triggers-awaited": True,
            "installed": False, "config-files": False, "not-installed": False,
        }
        for state, waits in states.items():
            self.stand_in("dpkg-query", f"case \"$*\" in *linux-image-*) printf 'installed\\n{state}\\n' ;; esac")
            with self.subTest(state=state):
                result = self.sh(f'caramos_real() {{ echo "{self.menu}"; }}; caramos_boot_menu')
                self.assertEqual("a kernel is not finished" in result.stdout, waits, result.stdout)
                self.assertIn("exit 0\n", result.stdout)

    def test_menu_is_replaced_whole(self) -> None:
        self.stand_in("update-grub", f'{self.MKCONFIG}cat "$1.new" > "$1"; rm "$1.new"; cat "{self.menu}"')
        inode = self.menu.stat().st_ino
        result = self.write_menu()
        self.assertIn("exit 0\n", result.stdout)
        self.assertIn(self.OLD_MENU, result.stdout, "update-grub wrote over the menu in use")
        self.assertEqual(self.menu.read_text(encoding="utf-8"), "# new\n")
        self.assertNotEqual(self.menu.stat().st_ino, inode, "not a rename: a power cut can leave half a menu")
        self.assertEqual(self.menu.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.ran("update-grub"), [f"update-grub -o {self.menu}.caramos-new []"])
        self.assertEqual([path.name for path in self.top.glob("grub.cfg*")], ["grub.cfg"])

    def test_menu_stays_when_update_grub_fails(self) -> None:
        # /boot is full while the new menu is written, or while it is copied: the second leaves half a file.
        for half in ("", 'printf "#" > "$1"; '):
            self.stand_in("update-grub", f"{self.MKCONFIG}{half}echo 'No space left on device' >&2; exit 1")
            with self.subTest(half=bool(half)):
                self.assert_old_menu(self.write_menu(), "No space left on device")

    def test_an_empty_menu_is_none(self) -> None:
        self.stand_in("update-grub", f'{self.MKCONFIG}rm "$1.new"; : > "$1"')
        self.assert_old_menu(self.write_menu(), "empty")

    def test_menu_that_cannot_be_put_in_place(self) -> None:
        self.stand_in("update-grub", f'{self.MKCONFIG}mv "$1.new" "$1"')
        for tool in ("cp", "sync", "mv"):
            with self.subTest(tool=tool):
                (self.bin / tool).unlink()
                real = shutil.which(tool, path="/usr/bin:/bin")
                self.stand_in(tool, f'case "$*" in *grub.cfg.caramos-new.new*) exec {real} "$@" ;; esac\nexit 1')
                self.assert_old_menu(self.write_menu(), "not replaced")
                (self.bin / tool).unlink()
                (self.bin / tool).symlink_to(real)

    def test_an_update_grub_that_writes_the_menu_itself(self) -> None:
        self.stand_in("update-grub", f'echo "# its own" > "{self.menu}"')
        self.assertIn("exit 0\n", self.write_menu().stdout)
        self.assertEqual(self.menu.read_text(encoding="utf-8"), "# its own\n")

    def test_without_the_commands(self) -> None:
        # A container, or a machine that boots another way.
        self.assertIn("exit 0\n", self.write_menu().stdout)
        self.assertEqual(self.menu.read_text(encoding="utf-8"), self.OLD_MENU)
        self.assertEqual(self.sh("caramos_boot_initrd").stdout, "exit 0\n")

    def test_initrd(self) -> None:
        self.stand_in("update-initramfs", "echo update-initramfs: Generating /boot/initrd.img-x")
        self.assertIn("exit 0\n", self.sh("caramos_boot_initrd").stdout)
        # An empty variable: with a name in it update-initramfs leaves the work to a trigger.
        self.assertEqual(self.ran("update-initramfs"), ["update-initramfs -u []"])

    def test_initrd_fails(self) -> None:
        self.stand_in("update-initramfs", "echo 'gzip: stdout: No space left on device' >&2; echo; "
                                          "echo 'update-initramfs: failed for /boot/initrd.img-x with 1.' >&2; exit 1")
        result = self.sh("caramos_boot_initrd")
        self.assertIn("boot: update-initramfs failed: gzip: stdout: No space left on device "
                      "update-initramfs: failed for /boot/initrd.img-x with 1.", result.stdout)
        self.assertIn("exit 1\n", result.stdout)

    def test_initrd_not_updated_is_a_failure(self) -> None:
        # With a read-only /boot update-initramfs says so and ends with 0 (0.142ubuntu25.8, ro_boot_check).
        self.stand_in("update-initramfs", "echo 'W: /boot is ro mounted.' >&2; "
                                          "echo 'W: update-initramfs: Not updating /boot/initrd.img-x' >&2; exit 0")
        result = self.sh("caramos_boot_initrd")
        self.assertIn("boot: update-initramfs failed: W: /boot is ro mounted. ", result.stdout)
        self.assertIn("exit 1\n", result.stdout)

    def test_boot_that_is_not_mounted(self) -> None:
        # The initrd would land in the folder under the mount point, where no boot loader reads it.
        self.stand_in("update-initramfs", "exit 0")
        self.stand_in("findmnt", "exit 0")
        result = self.sh("caramos_boot_initrd")
        self.assertRegex(result.stdout, r"(?m)^boot: /boot is not mounted")
        self.assertIn("exit 1\n", result.stdout)
        self.assertEqual(self.ran("update-initramfs"), [])
        self.stand_in("mountpoint", "exit 0")
        self.assertIn("exit 0\n", self.sh("caramos_boot_initrd").stdout)
        self.assertEqual(self.ran("update-initramfs"), ["update-initramfs -u []"])

    def test_initramfs_tools_will_do_it(self) -> None:
        self.stand_in("update-initramfs", "exit 0")
        for state, calls in (("triggers-pending", 0), ("unpacked", 0), ("half-configured", 0), ("installed", 1),
                             ("config-files", 2)):
            with self.subTest(state=state):
                self.assertIn("exit 0\n", self.sh("caramos_boot_initrd", INITRAMFS_TOOLS=state).stdout)
                self.assertEqual(len(self.ran("update-initramfs")), calls)


if __name__ == "__main__":
    unittest.main()
