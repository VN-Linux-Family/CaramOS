"""The login screen's own style (plan-phase-2c Task 7; TC-DEF-10, the greeter part of TC-MS-18): the package ships
/usr/share/caramos/greeter/gtk.css, and tmpfiles.d links it into the home of lightdm, the account that the login screen
runs as.

The folders and the link there belong to that account, so it can put a link of its own in every place: root code must
never write, move or delete through one (LinksOfTheAccountTests).

GreeterTests and LinksOfTheAccountTests install a package whose scripts tools/maintscripts.py composed from the real
fragments (debian/caramos-branding.d/30-greeter.*) and payload, followed by debhelper's own tmpfiles snippet, as in the
built package. BuiltPackageTests install the built one (`make test`).
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import harness
from fakepkg import PACKAGE_DIR, composed_deb, failpoints, make_deb
from harness import KILLED, FakeRoot, debs, ota_deb, require_tools

PACKAGE = "caramos-branding"
PAYLOAD = PACKAGE_DIR / "payload" / PACKAGE
AREA = PACKAGE_DIR / "debian" / f"{PACKAGE}.d"
MIGRATIONS = "caramos_ota_update.migrations"
OTA_PACKAGES = PACKAGE_DIR.parent / "caramos-ota/usr/lib/python3/dist-packages"
# debhelper's postinst snippet for a package with files in /usr/lib/tmpfiles.d/.
SNIPPET = Path("/usr/share/debhelper/autoscripts/postinst-init-tmpfiles")

SHIPPED = "/usr/share/caramos/greeter/gtk.css"
CONF = "/usr/lib/tmpfiles.d/caramos-greeter.conf"
HOME = "/var/lib/lightdm"
CONFIG = f"{HOME}/.config"
FOLDER = f"{CONFIG}/gtk-3.0"
CSS = f"{FOLDER}/gtk.css"
# The css of each migration that wrote it, oldest first, and its checksum.
FORMS = {
    "20261210190000_login_names_readable": "7dd80a51fb0afa3e192f1a54be9bd81e8cc44f4b2a14048df58ab84bdd00dafe",
    "20261213200100_login_list_readable": "775b85c1285e30002ed77456887a8cdb928e1795cf598c34c67f45e55bf49571",
    "20261215100100_login_back_button_visible": "0f4b79f2f7a2965da770451af2ede0d8961231af32e4289b40fe3bf4eec6627d",
}
OWN = "label { color: red; }\n"
# lightdm's account, with numbers that are not the tester's.
PASSWD = "root:x:0:0:root:/root:/bin/sh\nlightdm:x:64112:64117:Light Display Manager:/var/lib/lightdm:/bin/false\n"
GROUP = "root:x:0:\nlightdm:x:64117:\n"

MINT_CONF = "/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf"
MINT_COPY = f"usr/share/caramos/originals/22.3{MINT_CONF}"
MINT_MD5 = "5de0a42c43a298d15e8805f3b85d4d73"
HOOK_0100 = "4f62beea187b8bd55049dcd955c854e338c0c65a3658e37099695f65d72f3811"


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def migration_css() -> dict[str, str]:
    """The constant CSS of each of the three migrations, read in a process of its own."""
    program = (
        "import importlib, json, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "print(json.dumps({n: importlib.import_module(f'{sys.argv[2]}.{n}.migration').CSS for n in sys.argv[3:]}))\n"
    )
    command = [sys.executable, "-IB", "-c", program, str(OTA_PACKAGES), MIGRATIONS, *FORMS]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


# The selector of the names not selected: their own dark colour in 1.x, a dark box behind them now.
NAMES_OF_1X = ".lightdm > widget > widget > grid > grid > label"
BOXES = ".lightdm > widget > widget > grid"


def rules(css: str) -> dict[str, dict[str, str]]:
    """Every rule of a css file without nested ones: its selector and its declarations."""
    found = re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S))
    parted = {" ".join(selector.split()): [one.partition(":") for one in body.split(";")] for selector, body in found}
    return {
        selector: {name.strip(): value.strip() for name, colon, value in declarations if colon}
        for selector, declarations in parted.items()
    }


def colour(value: str) -> tuple[float, ...]:
    """rgba(…) as three numbers up to 255 and one up to 1."""
    return tuple(float(part) for part in re.fullmatch(r"rgba\((.*)\)", value)[1].split(","))


def over(top: tuple[float, ...], bottom: tuple[float, ...]) -> tuple[float, ...]:
    return tuple(top[3] * one + (1 - top[3]) * other for one, other in zip(top, bottom))


def contrast(one: tuple[float, ...], other: tuple[float, ...]) -> float:
    """WCAG's contrast ratio of two colours."""
    def light(colour: tuple[float, ...]) -> float:
        parts = [part / 255 for part in colour]
        red, green, blue = [part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts]
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class GreeterCase(unittest.TestCase):
    """A root with lightdm's account, and the area as a package of its own."""

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("systemd-tmpfiles", "fakeroot")
        tmp = tempfile.TemporaryDirectory(prefix="caramos-greeter-debs-")
        cls.addClassCleanup(tmp.cleanup)
        cls.debs = Path(tmp.name)
        files = {path: (PAYLOAD / path.lstrip("/")).read_bytes() for path in (SHIPPED, CONF, f"/{MINT_COPY}")}
        areas = {path.name: path.read_text(encoding="utf-8") for path in sorted(AREA.glob("30-greeter.*"))}
        areas["99-debhelper.postinst"] = SNIPPET.read_text(encoding="utf-8").replace("#TMPFILES#", Path(CONF).name)
        cls.deb = composed_deb(cls.debs, PACKAGE, files, areas=areas, checksums={MINT_CONF: [HOOK_0100]})
        cls.forms = migration_css()

    def root(self, *, account: bool = True) -> FakeRoot:
        tmp = tempfile.TemporaryDirectory(prefix="caramos-greeter-")
        self.addCleanup(tmp.cleanup)
        root = FakeRoot(Path(tmp.name))
        self.addCleanup(root.close)
        root.mint()
        if account:
            root.write("/etc/passwd", PASSWD)
            root.write("/etc/group", GROUP)
            self.disk(root, HOME).mkdir(parents=True)
        return root

    def disk(self, root: FakeRoot, path: str) -> Path:
        """The path itself on disk, no link followed."""
        return root.base / path.lstrip("/")

    def assert_link(self, root: FakeRoot) -> None:
        self.assertTrue(self.disk(root, CSS).is_symlink(), "no link")
        self.assertEqual(os.readlink(self.disk(root, CSS)), SHIPPED)

    def remove(self, root: FakeRoot) -> subprocess.CompletedProcess[str]:
        result = root.dpkg("--remove", PACKAGE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        return result


class GreeterTests(GreeterCase):
    def test_link_on_a_new_system(self) -> None:
        root = self.root()
        result = root.install(self.deb)
        self.assertEqual(result.stderr, "")
        self.assert_link(root)
        for folder in (CONFIG, FOLDER):
            self.assertEqual(stat.S_IMODE(self.disk(root, folder).lstat().st_mode), 0o700, folder)
        self.assertEqual(root.read(CSS), (PAYLOAD / SHIPPED.lstrip("/")).read_text(encoding="utf-8"))

    def test_folders_belong_to_the_account(self) -> None:
        # The owners of a fakeroot are gone when it ends, so systemd-tmpfiles runs here by itself, as at every start.
        root = self.root()
        root.write(CONF, (PAYLOAD / CONF.lstrip("/")).read_bytes())
        script = 'systemd-tmpfiles --root="$1" --create "$2" && cd "$1/$3" && stat -c "%u:%g %a %n" .config .config/gtk-3.0'
        command = ["fakeroot", "sh", "-c", script, "sh", str(root.base), Path(CONF).name, HOME.lstrip("/")]
        result = subprocess.run(command, env=root.env(), capture_output=True, text=True, check=False)
        self.assertEqual((result.returncode, result.stderr.replace(harness.FAKEROOT_INTERRUPTED, "")), (0, ""))
        self.assertEqual(result.stdout, "64112:64117 700 .config\n64112:64117 700 .config/gtk-3.0\n")

    def test_old_forms_become_the_link(self) -> None:
        for name, checksum in FORMS.items():
            with self.subTest(form=checksum):
                self.assertEqual(sha256(self.forms[name]), checksum)
                root = self.root()
                root.write(CSS, self.forms[name])
                root.install(self.deb)
                self.assert_link(root)
                self.assertIn(BOXES, rules(root.read(CSS)))

    def test_own_css_stays(self) -> None:
        root = self.root()
        root.write(CSS, OWN, 0o640)
        # A form of ours with a line of one's own is one's own file.
        edited = self.root()
        edited.write(CSS, self.forms["20261215100100_login_back_button_visible"] + OWN)
        before = edited.read(CSS)
        linked = self.root()
        linked.write("/etc/my.css", self.forms["20261215100100_login_back_button_visible"])
        self.disk(linked, FOLDER).mkdir(parents=True)
        self.disk(linked, CSS).symlink_to("/etc/my.css")
        for one in (root, edited, linked):
            one.install(self.deb)
            self.remove(one)
        self.assertEqual(root.read(CSS), OWN)
        self.assertEqual(stat.S_IMODE(self.disk(root, CSS).lstat().st_mode), 0o640)
        self.assertEqual(edited.read(CSS), before)
        self.assertEqual(os.readlink(self.disk(linked, CSS)), "/etc/my.css")
        self.assertTrue(self.disk(linked, "/etc/my.css").is_file())

    def test_css_that_cannot_go_never_stops_dpkg(self) -> None:
        # A full or read-only disk, chattr +i: the login screen keeps the style it had, and the upgrade goes on.
        root = self.root()
        root.write(CSS, self.forms["20261215100100_login_back_button_visible"])
        self.disk(root, FOLDER).chmod(0o500)
        result = root.dpkg("--install", str(self.deb))
        self.disk(root, FOLDER).chmod(0o700)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"greeter: could not remove the old {CSS}\n", result.stdout)
        self.assertEqual(root.status(PACKAGE), "ii")

    def test_link_that_cannot_go_never_stops_dpkg(self) -> None:
        root = self.root()
        root.install(self.deb)
        self.disk(root, FOLDER).chmod(0o500)
        result = root.dpkg("--remove", PACKAGE)
        self.disk(root, FOLDER).chmod(0o700)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"greeter: could not remove the link {CSS}\n", result.stdout)
        self.assert_link(root)

    def test_link_stays_during_an_upgrade(self) -> None:
        # Unpacked and not configured yet: the old postrm has run, the new postinst has not.
        root = self.root()
        root.install(self.deb)
        result = root.dpkg("--unpack", str(self.deb))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(root.status(PACKAGE), "iU")
        self.assert_link(root)

    def test_moved_home(self) -> None:
        # An administrator moved the home to another disk, whose own place can be a link too.
        for home, links in {
            "/data/lightdm": {HOME: "/data/lightdm"},
            "/disk/lightdm": {HOME: "/data/v/lightdm", "/data/v": "../disk"},
        }.items():
            with self.subTest(home=home):
                root = self.root()
                self.disk(root, HOME).rmdir()
                self.disk(root, home).mkdir(parents=True)
                for place, target in links.items():
                    self.disk(root, place).parent.mkdir(parents=True, exist_ok=True)
                    self.disk(root, place).symlink_to(target)
                root.write(CSS, self.forms["20261215100100_login_back_button_visible"])
                root.install(self.deb)
                self.assertTrue(self.disk(root, home + CSS.removeprefix(HOME)).is_symlink(), "the old css stayed")
                self.remove(root)
                self.assertEqual(sorted(self.disk(root, home).iterdir()), [])
                self.assertTrue(self.disk(root, HOME).is_symlink())

    def test_ms18_mints_greeter_file_back(self) -> None:
        mint = (PAYLOAD / MINT_COPY).read_text(encoding="utf-8")
        ours = mint.replace("/usr/share/backgrounds/linuxmint/default_background.jpg",
                            "/usr/share/backgrounds/caramos/default.png")
        self.assertEqual(sha256(ours), HOOK_0100)
        artwork = make_deb(self.debs, "mint-artwork", {MINT_CONF: mint})
        artwork2 = make_deb(self.debs, "mint-artwork", {MINT_CONF: mint + "# new\n"}, version="2")
        root = self.root()
        root.install(artwork)
        root.write(MINT_CONF, ours)
        result = root.install(self.deb)
        self.assertIn(f"original: put back {MINT_CONF}\n", result.stdout)
        self.assertEqual(hashlib.md5(self.disk(root, MINT_CONF).read_bytes()).hexdigest(), MINT_MD5)
        # Mint's next version asks nobody: dpkg's standard input is closed, so a question would fail the call.
        root.install(artwork2)
        self.assertEqual(root.read(MINT_CONF), mint + "# new\n")

        edited = self.root()
        edited.install(artwork)
        edited.write(MINT_CONF, ours + "# mine\n")
        result = edited.install(self.deb)
        self.assertIn(f"original: kept user file {MINT_CONF}\n", result.stdout)
        self.assertEqual(edited.read(MINT_CONF), ours + "# mine\n")

    def test_css_is_the_last_forms_with_a_box_for_every_name(self) -> None:
        # The migrations keep their css for the machines of 1.x; only the colour of the names not selected is another.
        last = rules(self.forms["20261215100100_login_back_button_visible"])
        shipped = rules((PAYLOAD / SHIPPED.lstrip("/")).read_text(encoding="utf-8"))
        self.assertEqual({name for name in last if shipped.get(name) != last[name]}, {NAMES_OF_1X})
        self.assertEqual(set(shipped) - set(last), {BOXES})

    def test_names_stand_out_on_a_light_and_on_a_dark_wallpaper(self) -> None:
        """slick-greeter draws a row, name and box together, with 80, 60, 40 and 20 % of its strength, the further it
        is from the selected one. On a light wallpaper no row reads worse than in 1.x, whose dark names had no box; on
        a dark one, where those disappeared, the three nearest rows read."""
        shipped = rules((PAYLOAD / SHIPPED.lstrip("/")).read_text(encoding="utf-8"))
        old = rules(self.forms["20261215100100_login_back_button_visible"])
        box = colour(shipped[BOXES]["background-color"])
        dark_name = colour(old[NAMES_OF_1X]["color"])
        for wallpaper in ((255, 255, 255), (244, 240, 228), (128, 128, 128), (16, 24, 32), (0, 0, 0)):
            for row, strength in enumerate((0.8, 0.6, 0.4, 0.2)):
                with self.subTest(wallpaper=wallpaper, row=row):
                    now = contrast(over((255, 255, 255, strength), wallpaper),
                                   over((*box[:3], box[3] * strength), wallpaper))
                    before = contrast(over((*dark_name[:3], dark_name[3] * strength), wallpaper), wallpaper)
                    self.assertGreaterEqual(now, before)
                    if max(wallpaper) < 64 and row < 3:
                        self.assertGreaterEqual(now, 3)

    def test_removed(self) -> None:
        root = self.root()
        root.install(self.deb)
        self.remove(root)
        self.assertEqual(sorted(self.disk(root, HOME).iterdir()), [])
        # Whatever else the account has there stays, with its folder.
        kept = self.root()
        kept.install(self.deb)
        kept.write(f"{CONFIG}/dconf/user", "x")
        self.remove(kept)
        self.assertEqual([path.name for path in self.disk(kept, CONFIG).iterdir()], ["dconf"])
        # Installed again, the link is back.
        root.install(self.deb)
        self.assert_link(root)

    def test_removal_killed_anywhere(self) -> None:
        deb = failpoints(self.deb, self.debs)
        killed = 0
        for kill_at in range(1, 20):
            root = self.root()
            root.install(deb)
            result = root.dpkg("--remove", PACKAGE, kill_at=kill_at)
            if result.returncode == KILLED:
                killed += 1
                self.remove(root)
            with self.subTest(kill_at=kill_at):
                self.assertEqual(sorted(self.disk(root, HOME).iterdir()), [])
            if result.returncode != KILLED:
                break
        self.assertGreater(killed, 0, "no call was killed: the sweep tested nothing")

    def test_without_the_account(self) -> None:
        # No lightdm: systemd-tmpfiles makes the link all the same, and every folder above it. They go again.
        root = self.root(account=False)
        root.install(self.deb)
        self.assert_link(root)
        self.remove(root)
        self.assertFalse(self.disk(root, HOME).exists())


class LinksOfTheAccountTests(GreeterCase):
    """What a taken-over lightdm account could put in its home before root's code runs there."""

    VICTIM = "/home/an"

    def victim(self, root: FakeRoot) -> dict[str, tuple[int, bytes | str]]:
        """Another account's folder with a gtk.css of our own old bytes in it; what is there."""
        root.write(f"{self.VICTIM}/gtk-3.0/gtk.css", self.forms["20261215100100_login_back_button_visible"])
        (self.disk(root, self.VICTIM) / "empty").mkdir()
        return self.state(root)

    def state(self, root: FakeRoot) -> dict[str, tuple[int, bytes | str]]:
        """Not the modes of folders: systemd-tmpfiles follows a link from one account's folder to another of the same
        account, and here all belong to the tester. Between two accounts it refuses ("unsafe path transition")."""
        found = {}
        for path in sorted(self.disk(root, self.VICTIM).rglob("*")):
            mode = 0 if path.is_dir() else path.lstat().st_mode
            content = os.readlink(path) if path.is_symlink() else path.read_bytes() if path.is_file() else ""
            found[path.name] = (mode, content)
        return found

    def link(self, root: FakeRoot, path: str, target: str) -> None:
        """path becomes the account's link to target, inside the root: an absolute one would lead to the host here."""
        place = self.disk(root, path)
        if place.is_dir() and not place.is_symlink():
            shutil.rmtree(place)
        else:
            place.unlink(missing_ok=True)
        place.parent.mkdir(parents=True, exist_ok=True)
        place.symlink_to(os.path.relpath(self.disk(root, target), place.parent))

    # The folder that each linked name leads to, so that <name>/.../gtk.css is the victim's file.
    PLACES = {CONFIG: VICTIM, FOLDER: f"{VICTIM}/gtk-3.0"}

    def test_install_deletes_nothing_behind_a_linked_folder(self) -> None:
        for place, target in self.PLACES.items():
            with self.subTest(place=place):
                root = self.root()
                before = self.victim(root)
                self.link(root, place, target)
                root.install(self.deb)
                self.assertEqual(self.state(root), before)
                self.assertTrue(self.disk(root, place).is_symlink())

    def test_install_leaves_a_linked_css(self) -> None:
        root = self.root()
        before = self.victim(root)
        self.link(root, CSS, f"{self.VICTIM}/gtk-3.0/gtk.css")
        link = os.readlink(self.disk(root, CSS))
        root.install(self.deb)
        self.assertEqual(self.state(root), before)
        self.assertEqual(os.readlink(self.disk(root, CSS)), link)

    def test_removal_deletes_nothing_behind_a_linked_folder(self) -> None:
        # The victim has a link that looks like ours, and then empty folders under the names we take away.
        for place, target in self.PLACES.items():
            for full in (True, False):
                with self.subTest(place=place, full=full):
                    root = self.root()
                    root.install(self.deb)
                    folder = self.disk(root, self.VICTIM) / "gtk-3.0"
                    folder.mkdir(parents=True)
                    if full:
                        (folder / "gtk.css").symlink_to(SHIPPED)
                    before = self.state(root)
                    self.link(root, place, target)
                    self.remove(root)
                    self.assertEqual(self.state(root), before)

    def test_removal_leaves_a_linked_css(self) -> None:
        root = self.root()
        root.install(self.deb)
        before = self.victim(root)
        self.link(root, CSS, f"{self.VICTIM}/gtk-3.0/gtk.css")
        self.remove(root)
        self.assertEqual(self.state(root), before)
        self.assertTrue(self.disk(root, CSS).is_symlink())


    def stand_in(self, root: FakeRoot, name: str, argument: str, commands: str, run: str = 'exec "$real" "$@"') -> Path:
        """Put a program before /usr/bin/<name> in the scripts' PATH: what lightdm does while root's script runs. At the
        first call with the argument it runs the commands, then `run`. The file returned is there once it has."""
        folder = root.base.parent / f"{root.base.name}-bin"
        folder.mkdir()
        self.addCleanup(shutil.rmtree, folder)
        done = folder / "done"
        script = f"""#!/bin/sh
real=/usr/bin/{name}
for last; do :; done
if [ "$last" = '{argument}' ] && [ ! -e '{done}' ]; then
    ( set -e; {commands}; : > '{done}' ) && {run}
fi
exec "$real" "$@"
"""
        (folder / name).write_text(script, encoding="utf-8")
        (folder / name).chmod(0o755)
        patch = mock.patch.object(harness, "PATH", f"{folder}:{harness.PATH}")
        patch.start()
        self.addCleanup(patch.stop)
        return done

    def swap(self, root: FakeRoot, place: str, target: str) -> str:
        """Commands that put a link to target in the place of a folder, which goes aside as <place>.aside."""
        path = self.disk(root, place)
        link = os.path.relpath(self.disk(root, target), path.parent)
        return f"mv '{path}' '{path}.aside'; ln -s '{link}' '{path}'"

    def test_folder_swapped_while_the_css_is_read(self) -> None:
        for place, target in self.PLACES.items():
            with self.subTest(place=place):
                root = self.root()
                before = self.victim(root)
                root.write(CSS, self.forms["20261215100100_login_back_button_visible"])
                done = self.stand_in(root, "sha256sum", "gtk.css", self.swap(root, place, target))
                root.install(self.deb)
                self.assertTrue(done.exists(), "nothing was swapped")
                self.assertEqual(self.state(root), before)
                # The old css of the folder that the script stood in went.
                self.assertFalse(self.disk(root, CSS.replace(place, f"{place}.aside")).exists())

    def test_folder_swapped_during_the_removal(self) -> None:
        # While the link is read, and while the empty gtk-3.0 goes.
        for name, argument, place in (
            ("readlink", "gtk.css", FOLDER),
            ("readlink", "gtk.css", CONFIG),
            ("rmdir", "gtk-3.0", CONFIG),
        ):
            with self.subTest(command=name, place=place):
                root = self.root()
                root.install(self.deb)
                folder = self.disk(root, self.VICTIM) / "gtk-3.0"
                folder.mkdir(parents=True)
                if name == "readlink":
                    (folder / "gtk.css").symlink_to(SHIPPED)
                before = self.state(root)
                done = self.stand_in(root, name, argument, self.swap(root, place, self.PLACES[place]))
                self.remove(root)
                self.assertTrue(done.exists(), "nothing was swapped")
                self.assertEqual(self.state(root), before)
                self.assertFalse(os.path.lexists(self.disk(root, CSS.replace(place, f"{place}.aside"))))

    # What the log says of a css that takes too long, and a limit for a call that has none: far above ours of 10 s.
    UNREAD = f"greeter: could not read {CSS} within 10 seconds, left as it is\n"
    HANGS = 60

    def test_endless_css_never_holds_dpkg(self) -> None:
        # A regular file, terabytes long and without content: reading it takes hours. As long as the disk allows.
        root = self.root()
        root.write(CSS, "")
        for power in range(43, 34, -1):
            try:
                os.truncate(self.disk(root, CSS), 2**power)
                break
            except OSError as error:
                if error.errno != errno.EFBIG:
                    raise
        size = self.disk(root, CSS).stat().st_size
        self.assertGreaterEqual(size, 2**40, "this disk allows no file that takes long enough")
        with mock.patch.object(harness, "CALL_LIMIT", self.HANGS):
            result = root.install(self.deb)
        self.assertIn(self.UNREAD, result.stdout)
        self.assertEqual(self.disk(root, CSS).stat().st_size, size)
        self.assertFalse(self.disk(root, CSS).is_symlink())

    def test_fifo_never_holds_dpkg(self) -> None:
        # There from the start it is no css of ours, and nobody opens it.
        root = self.root()
        self.disk(root, FOLDER).mkdir(parents=True)
        os.mkfifo(self.disk(root, CSS))
        with mock.patch.object(harness, "CALL_LIMIT", self.HANGS):
            self.assertNotIn("greeter:", root.install(self.deb).stdout)
        self.assertTrue(self.disk(root, CSS).is_fifo())
        # In the place of the css after the checks, just before it is opened. One second of the real limit is enough.
        root = self.root()
        root.write(CSS, self.forms["20261215100100_login_back_button_visible"])
        # (The fakeroot of 26.04 makes a plain file when it is asked for a pipe.)
        shorter = '{ shift; exec "$real" 1 "$@"; }'
        done = self.stand_in(root, "timeout", "gtk.css", "rm gtk.css; env -u LD_PRELOAD mkfifo gtk.css", shorter)
        with mock.patch.object(harness, "CALL_LIMIT", self.HANGS):
            result = root.install(self.deb)
        self.assertTrue(done.exists(), "nothing was swapped")
        self.assertIn(self.UNREAD, result.stdout)
        self.assertTrue(self.disk(root, CSS).is_fifo())


class BuiltPackageTests(unittest.TestCase):
    def test_built_package_makes_the_link_after_the_old_form_goes(self) -> None:
        require_tools("systemd-tmpfiles")
        built = {deb.name.split("_", 1)[0]: deb for deb in debs()}
        tmp = tempfile.TemporaryDirectory(prefix="caramos-greeter-built-")
        self.addCleanup(tmp.cleanup)
        root = FakeRoot(Path(tmp.name), traced=True)
        self.addCleanup(root.close)
        root.extract(ota_deb())
        root.mint()
        root.write("/etc/passwd", PASSWD)
        root.write("/etc/group", GROUP)
        root.write(CSS, migration_css()["20261215100100_login_back_button_visible"])
        root.install(built["caramos-settings-common"], built[PACKAGE])
        self.assertTrue((root.base / CSS.lstrip("/")).is_symlink())
        self.assertEqual(os.readlink(root.base / CSS.lstrip("/")), SHIPPED)
        root.purge(PACKAGE, "caramos-settings-common")
        self.assertEqual(sorted((root.base / HOME.lstrip("/")).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
