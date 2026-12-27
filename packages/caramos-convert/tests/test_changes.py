"""What a rehearsal may have changed (design 4.6; TC-CONV-18, TC-CONV-19): reading the upper layer of an overlay, and the
judgement about a home and about the system.

The layers are made by hand, as the kernel makes them in the namespace of a user: a file that is gone is a device 0/0, and
a folder that hides the one below has a note. A real overlay is in test_trial.py, where a machine lets us mount one.
"""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path

from caramos_convert import changes
from caramos_convert.changes import ADDED, CHANGED, REMOVED, REPLACED, Layer


class LayerCase(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-convert-changes-")))
        self.addCleanup(os.umask, os.umask(0o022))
        self.lower, self.upper = self.base / "lower", self.base / "upper"
        self.lower.mkdir()
        self.upper.mkdir()

    def on_the_computer(self, path: str, text: str = "old") -> Path:
        return self.put(self.lower, path, text)

    def on_the_copy(self, path: str, text: str = "new") -> Path:
        return self.put(self.upper, path, text)

    def put(self, side: Path, path: str, text: str) -> Path:
        place = side / path
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(text, encoding="utf-8")
        place.chmod(0o644)
        return place

    def gone(self, path: str) -> None:
        place = self.upper / path
        place.parent.mkdir(parents=True, exist_ok=True)
        os.mknod(place, stat.S_IFCHR | 0o600, 0)

    def each(self) -> Iterator[changes.Change]:
        return changes.read(Layer(Path("/"), self.lower, self.upper))

    def read(self, place: str = "/") -> list[changes.Change]:
        return list(changes.read(Layer(Path(place), self.lower, self.upper)))

    def kinds(self, place: str = "/") -> dict[str, str]:
        return {str(change.path): change.kind for change in self.read(place) if change.is_one()}


class ReadTests(LayerCase):
    def test_added_changed_removed(self) -> None:
        self.on_the_computer("etc/a")
        self.on_the_computer("etc/b")
        self.on_the_computer("etc/stays")
        self.on_the_copy("etc/a", "new")
        self.on_the_copy("etc/c/d", "new")
        self.gone("etc/b")
        self.assertEqual({"/etc/a": CHANGED, "/etc/b": REMOVED, "/etc/c": ADDED, "/etc/c/d": ADDED}, self.kinds())

    def test_a_copy_with_the_old_content_is_no_change(self) -> None:
        # Opened for writing, or touched: the kernel brings the whole file up.
        self.on_the_computer("etc/a")
        self.on_the_copy("etc/a", "old")
        self.assertEqual({}, self.kinds())
        (self.upper / "etc/a").chmod(0o600)
        self.assertEqual({"/etc/a": CHANGED}, self.kinds())

    def test_the_same_size_with_other_bytes(self) -> None:
        self.on_the_computer("etc/a", "one")
        self.on_the_copy("etc/a", "two")
        self.assertEqual({"/etc/a": CHANGED}, self.kinds())

    def test_all_below_a_folder_that_is_gone(self) -> None:
        self.on_the_computer("home/a/Documents/x/thesis.odt")
        self.gone("home/a/Documents")
        self.assertEqual({f"/home/a/Documents{more}": REMOVED for more in ("", "/x", "/x/thesis.odt")}, self.kinds())

    def test_the_copy_is_not_looked_for_in_a_folder_that_is_gone(self) -> None:
        """The purge takes the cache away, and the copy of the whole computer stands in it."""
        self.on_the_computer("var/cache/caramos-convert/archives/a.deb")
        self.on_the_computer("var/cache/caramos-convert/rehearsal/stage/copy/usr/bin/a")
        self.gone("var/cache/caramos-convert")
        layer = Layer(Path("/"), self.lower, self.upper, Path("/var/cache/caramos-convert/rehearsal"))
        self.assertEqual({f"/var/cache/caramos-convert{more}": REMOVED for more in ("", "/archives", "/archives/a.deb")},
                         {str(change.path): change.kind for change in changes.read(layer)})

    def test_a_folder_that_was_made_anew_hides_the_old_one(self) -> None:
        self.on_the_computer("home/a/panel/old")
        self.on_the_computer("home/a/panel/both")
        self.on_the_copy("home/a/panel/both", "old")
        os.setxattr(self.upper / "home/a/panel", "user.overlay.opaque", b"y")
        self.assertEqual({"/home/a/panel/old": REMOVED}, self.kinds())

    def test_a_folder_that_came_from_another_place(self) -> None:
        """Renamed in the copy: the kernel notes only where its content is, and nothing of the old one is seen."""
        self.on_the_computer("home/a/panel/old")
        (self.upper / "home/a/panel").mkdir(parents=True)
        os.setxattr(self.upper / "home/a/panel", "user.overlay.redirect", b"/home/a/other")
        self.assertEqual({"/home/a/panel/old": REMOVED}, self.kinds())

    def test_gone_from_the_computer_meanwhile(self) -> None:
        """The person's programs go on: a file that they delete between two looks is lost by nobody's conversion."""
        for name in ("a/one", "b/two", "c/x/three", "d/four", "e/1", "e/2"):
            self.on_the_computer(f"home/{name}")
        self.on_the_copy("home/a/one")
        self.gone("home/b")
        self.gone("home/c")
        self.gone("home/e")
        self.on_the_copy("home/d/five")
        os.setxattr(self.upper / "home/d", "user.overlay.opaque", b"y")
        found = {}
        for change in self.each():
            if str(change.path) == "/home/a/one":
                (self.lower / "home/a/one").unlink()
            if str(change.path) == "/home/b":
                (self.lower / "home/b/two").unlink()
                shutil.rmtree(self.lower / "home/c/x")
                (self.lower / "home/d/four").unlink()
            if str(change.path) == "/home/e/1":
                (self.lower / "home/e/2").unlink()
            if change.is_one():
                found[str(change.path)] = change.kind
        self.assertEqual({"/home/b": REMOVED, "/home/c": REMOVED, "/home/d/five": ADDED, "/home/e": REMOVED, "/home/e/1": REMOVED},
                         found)

    def test_a_folder_is_deleted_while_it_is_read(self) -> None:
        self.on_the_computer("home/b/two")
        self.gone("home/b")
        found = []
        for change in self.each():
            found.append(str(change.path))
            shutil.rmtree(self.lower / "home/b")
        self.assertEqual(["/home/b"], found)

    def test_a_file_that_the_copy_lacks_is_an_error(self) -> None:
        self.on_the_computer("etc/a")
        self.on_the_copy("etc/a")
        [change] = self.read()
        (self.upper / "etc/a").unlink()
        self.assertRaises(FileNotFoundError, change.is_one)

    def test_a_file_in_the_place_of_a_folder(self) -> None:
        self.on_the_computer("etc/x/y")
        self.on_the_copy("etc/x")
        self.on_the_computer("etc/z")
        self.on_the_copy("etc/z/w")
        self.assertEqual({"/etc/x": REMOVED, "/etc/x/y": REMOVED, "/etc/z": REPLACED, "/etc/z/w": ADDED}, self.kinds())

    def test_links_are_never_followed(self) -> None:
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "a").write_text("x", encoding="utf-8")
        (self.upper / "link").symlink_to(outside)
        (self.lower / "same").symlink_to("nowhere")
        (self.upper / "same").symlink_to("nowhere")
        (self.lower / "other").symlink_to("nowhere")
        (self.upper / "other").symlink_to("elsewhere")
        self.assertEqual({"/link": ADDED, "/other": CHANGED}, self.kinds())

    def test_the_folder_of_the_copy_itself(self) -> None:
        self.on_the_computer("var/cache/rehearsal/1/upper/x")
        self.gone("var/cache/rehearsal")
        layer = Layer(Path("/"), self.lower, self.upper, Path("/var/cache/rehearsal"))
        self.assertEqual([], [change for change in changes.read(layer) if change.is_one()])

    def test_the_place_of_the_file_system(self) -> None:
        self.on_the_copy("a/new")
        self.assertEqual({"/home/a": ADDED, "/home/a/new": ADDED}, self.kinds("/home"))


class HomeTests(LayerCase):
    PLACES = ("/home/a/.config/dconf", "/home/a/.config/xfce4/panel", "/home/a/.xinputrc", "/home/a/.local/share/caramos")

    def not_allowed(self) -> list[str]:
        return [str(path) for path in changes.of_a_home(self.read(), self.PLACES)]

    def test_the_places_of_the_runner(self) -> None:
        for name in (".config/dconf/user", ".config/xfce4/panel/launcher-3/1.desktop", ".xinputrc"):
            self.on_the_computer(f"home/a/{name}")
        self.on_the_copy("home/a/.config/dconf/user")
        self.gone("home/a/.config/xfce4/panel")
        self.on_the_copy("home/a/.xinputrc")
        self.on_the_copy("home/a/.local/share/caramos/before-caramos/info.json")
        self.assertEqual([], self.not_allowed())

    def test_a_document_is_named(self) -> None:
        self.on_the_computer("home/a/Documents/thesis.odt")
        self.on_the_computer("home/a/.mozilla/logins.json")
        self.on_the_computer("home/a/.config/dconf/user")
        self.on_the_copy("home/a/Documents/thesis.odt", "")
        self.gone("home/a/.mozilla/logins.json")
        self.assertEqual(["/home/a/.mozilla/logins.json", "/home/a/Documents/thesis.odt"], self.not_allowed())

    def test_a_new_file_beside_a_place(self) -> None:
        self.on_the_computer("home/a/.config/dconf/user")
        self.on_the_copy("home/a/.config/other")
        self.on_the_copy("home/a/.config/dconf-not/user")
        self.assertEqual(["/home/a/.config/dconf-not", "/home/a/.config/dconf-not/user", "/home/a/.config/other"],
                         self.not_allowed())

    def test_the_rights_of_the_home(self) -> None:
        self.on_the_computer("home/a/.config/dconf/user")
        self.on_the_copy("home/a/.config/dconf/user")
        (self.upper / "home/a").chmod(0o700)
        self.assertEqual(["/home/a"], self.not_allowed())


class SystemTests(LayerCase):
    def setUp(self) -> None:
        super().setUp()
        self.copy = self.base / "copy"
        for root in (self.lower, self.copy):
            for folder in ("info", "alternatives"):
                (root / "var/lib/dpkg" / folder).mkdir(parents=True)
        self.listed(self.lower, "vim", "/.", "/usr", "/usr/bin", "/usr/bin/vim.basic")
        self.listed(self.copy, "caramos-settings-common", "/.", "/etc", "/etc/caramos.conf", "/var/lib/caramos-look")

    def listed(self, root: Path, name: str, *paths: str) -> None:
        (root / f"var/lib/dpkg/info/{name}.list").write_text("".join(f"{path}\n" for path in paths), encoding="utf-8")

    def not_allowed(self, *moved: str) -> list[str]:
        known = changes.owners(self.lower, self.copy, ["caramos-settings-common"])
        return [str(path) for path in changes.of_the_system(self.read(), known, moved)[0]]

    def test_a_file_of_nobody_that_is_lost(self) -> None:
        for name in ("etc/mine.conf", "opt/tool/data", "usr/local/bin/mine", "etc/cron.d/mine"):
            self.on_the_computer(name)
        self.gone("etc/mine.conf")
        self.gone("opt/tool")
        self.on_the_copy("usr/local/bin/mine")
        self.on_the_copy("etc/cron.d/new")
        self.assertEqual(["/etc/mine.conf", "/opt/tool/data", "/usr/local/bin/mine"], self.not_allowed())

    def test_a_folder_in_the_place_of_a_file(self) -> None:
        self.on_the_computer("etc/mine")
        self.on_the_copy("etc/mine/new")
        self.assertEqual(["/etc/mine"], self.not_allowed())

    def test_what_belongs_to_a_package(self) -> None:
        self.on_the_computer("usr/bin/vim.basic")
        self.gone("usr/bin/vim.basic")
        self.on_the_computer("etc/caramos.conf")
        self.on_the_copy("etc/caramos.conf")
        self.on_the_computer("var/lib/caramos-look/state")
        self.on_the_copy("var/lib/caramos-look/state")
        self.assertEqual([], self.not_allowed())
        self.on_the_computer("var/lib/somebody/state")
        self.gone("var/lib/somebody")
        self.assertEqual(["/var/lib/somebody/state"], self.not_allowed())

    def test_a_package_has_the_file_in_bin(self) -> None:
        self.listed(self.lower, "old", "/bin", "/bin/old", "/lib/x86_64-linux-gnu/a.so")
        for name in ("usr/bin/old", "usr/lib/x86_64-linux-gnu/a.so"):
            self.on_the_computer(name)
            self.gone(name)
        self.assertEqual([], self.not_allowed())

    def test_diversions_alternatives_and_ucf(self) -> None:
        folder = self.lower / "var/lib/dpkg"
        (folder / "diversions").write_text("/etc/a\n/etc/a.distrib\ncaramos-branding\n", encoding="utf-8")
        (folder / "alternatives/editor").write_text(
            "auto\n/usr/bin/editor\neditor.1.gz\n/usr/share/man/man1/editor.1.gz\n\n/usr/bin/vim\n30\n/usr/share/x\n",
            encoding="utf-8")
        (self.lower / "var/lib/ucf").mkdir()
        (self.lower / "var/lib/ucf/registry").write_text("grub-pc /etc/default/grub\n", encoding="utf-8")
        for name in ("etc/a.distrib", "usr/bin/editor", "usr/share/man/man1/editor.1.gz", "etc/default/grub", "usr/share/x"):
            self.on_the_computer(name)
            self.on_the_copy(name)
        self.assertEqual(["/usr/share/x"], self.not_allowed())

    def test_the_link_in_the_place_of_a_diverted_file(self) -> None:
        """CaramOS 1.7.0.2 has one at /usr/bin/mintupgrade, which goes with the version that needs it no more."""
        names = ("usr/bin/ours", "usr/bin/theirs", "usr/bin/elsewhere")
        (self.lower / "var/lib/dpkg/diversions").write_text("".join(f"/{name}\n/{name}.distrib\ncommon\n" for name in names), encoding="utf-8")
        self.listed(self.lower, "common", "/usr/libexec/caramos/ours")
        self.on_the_computer(names[1])
        for name, target in ((names[0], "../libexec/caramos/ours"), (names[2], "/srv/mine")):
            (self.lower / name).symlink_to(target)
        for name in names:
            self.gone(name)
        self.assertEqual(["/usr/bin/elsewhere", "/usr/bin/theirs"], sorted(self.not_allowed()))

    def test_what_the_conversion_puts_aside(self) -> None:
        self.on_the_computer("etc/apt/sources.list.d/lotus-of-mine.list")
        self.gone("etc/apt/sources.list.d/lotus-of-mine.list")
        self.assertEqual(["/etc/apt/sources.list.d/lotus-of-mine.list"], self.not_allowed())
        self.assertEqual([], self.not_allowed("/etc/apt/sources.list.d/lotus-of-mine.list"))

    def test_what_programs_write_by_themselves(self) -> None:
        for name in ("etc/ld.so.cache", "etc/passwd", "etc/passwd-", "boot/initrd.img-6.8.0-51-generic", "boot/grub/grub.cfg",
                     "usr/share/icons/Mint-Y/icon-theme.cache", "var/log/dpkg.log", "var/cache/ldconfig/aux-cache",
                     "etc/systemd/system/multi-user.target.wants/a.service", "etc/dconf/db/local",
                     "var/lib/dkms/nvidia/580/6.8.0/x86_64/log/make.log", "usr/lib/python3/dist-packages/a/__pycache__/b.pyc",
                     "usr/libexec/warpinator/google/__pycache__/c.pyc", "usr/share/applications/mimeapps.list",
                     "usr/share/plymouth/themes/ubuntu-text/ubuntu-text.plymouth", "etc/locale.conf", "etc/default/locale"):
            self.on_the_computer(name)
            self.on_the_copy(name)
        self.assertEqual([], self.not_allowed())
        for name in ("etc/passwd.mine", "etc/fstab", "etc/dconf/db/local.d/10-lab", "etc/crypttab", "etc/hosts",
                     "boot/mine", "etc/default/grub", "etc/locale.gen", "etc/locale.conf.mine", "usr/share/applications/mine.desktop",
                     "usr/share/plymouth/themes/mine/a.plymouth", "usr/libexec/mine/tool"):
            with self.subTest(name=name):
                self.on_the_computer(name)
                self.on_the_copy(name)
                self.assertEqual([f"/{name}"], self.not_allowed())
                (self.upper / name).unlink()

    def test_the_logo_in_an_icon_theme_of_nobody(self) -> None:
        # mint-adjust.py keeps Mint's logo there on the computer, and writes CaramOS's on the copy.
        for name in ("48x48/places/start-here.png", "16x16/places/distributor-logo.png", "scalable/places/start-here.svg"):
            self.on_the_computer(f"usr/share/icons/Mine/{name}")
            self.on_the_copy(f"usr/share/icons/Mine/{name}")
        self.assertEqual([], self.not_allowed())
        for name in ("48x48/places/folder.png", "scalable/apps/start-here.svg"):
            self.on_the_computer(f"usr/share/icons/Mine/{name}")
            self.on_the_copy(f"usr/share/icons/Mine/{name}")
        self.assertEqual(["/usr/share/icons/Mine/48x48/places/folder.png", "/usr/share/icons/Mine/scalable/apps/start-here.svg"],
                         self.not_allowed())

    def test_python_caches_of_a_program_in_libexec(self) -> None:
        # Warpinator's postinst runs `py3compile -p warpinator /usr/libexec/warpinator`, its prerm py3clean: every Mint has
        # these caches, no package lists them, and Mint's upgrade from 22.2 to 22.3 takes them away (seen 23/12).
        for name in ("usr/libexec/warpinator/__pycache__/auth.cpython-312.pyc",
                     "usr/libexec/warpinator/google/protobuf/__pycache__/__init__.cpython-312.pyc"):
            self.on_the_computer(name)
            self.gone(name)
        self.assertEqual([], self.not_allowed())
        for name in ("usr/libexec/warpinator/mine.py", "usr/libexec/__pycache__.txt"):
            with self.subTest(name=name):
                self.on_the_computer(name)
                self.gone(name)
                self.assertEqual([f"/{name}"], self.not_allowed())
                (self.upper / name).unlink()

    def test_the_plymouth_theme_that_a_postinst_writes(self) -> None:
        # plymouth-theme-ubuntu-text's postinst writes it from ubuntu-text.plymouth.in with `lsb_release -rs`: Mint's upgrade
        # to 22.3 writes it again (seen 23/12 on 22.2 Cinnamon).
        self.on_the_computer("usr/share/plymouth/themes/ubuntu-text/ubuntu-text.plymouth")
        self.on_the_copy("usr/share/plymouth/themes/ubuntu-text/ubuntu-text.plymouth")
        self.assertEqual([], self.not_allowed())
        self.on_the_computer("usr/share/plymouth/themes/mine/mine.plymouth")
        self.on_the_copy("usr/share/plymouth/themes/mine/mine.plymouth")
        self.assertEqual(["/usr/share/plymouth/themes/mine/mine.plymouth"], self.not_allowed())

    def test_the_data_of_a_database_server(self) -> None:
        """MySQL's script makes /var/lib/mysql, and no package lists it: a computer with a MySQL that gets a new version was refused,
        with the advice to move those files away. Without a new version of the server nothing may touch them."""
        paths = ["etc/mysql/debian.cnf", "var/lib/mysql/debian-10.11.flag", "var/lib/mysql/ibdata1"]
        for path in (*paths, "etc/mysql/conf.d/mine.cnf"):
            self.on_the_computer(path)
        for path in ("etc/mysql/debian.cnf", "var/lib/mysql/ibdata1", "etc/mysql/conf.d/mine.cnf"):
            self.on_the_copy(path, "new")
        self.gone("var/lib/mysql/debian-10.11.flag")
        for came, stays in ((["mysql-server-8.0"], []), (["mysql-server"], []), (["mariadb-server"], []), (["mysql-client"], paths)):
            with self.subTest(came=came):
                known = changes.owners(self.lower, self.copy, came)
                found = changes.of_the_system(self.read(), known, [])[0]
                self.assertEqual(sorted(map(str, found)), sorted(f"/{path}" for path in ("etc/mysql/conf.d/mine.cnf", *stays)))

    def test_every_change_is_counted(self) -> None:
        self.on_the_computer("usr/bin/vim.basic")
        self.gone("usr/bin/vim.basic")
        self.on_the_computer("etc/hosts")
        self.on_the_copy("etc/hosts", "old")
        self.on_the_copy("etc/new")
        known = changes.owners(self.lower, self.copy, [])
        self.assertEqual({REMOVED: 1, ADDED: 1}, dict(changes.of_the_system(self.read(), known, [])[1]))


if __name__ == "__main__":
    unittest.main()
