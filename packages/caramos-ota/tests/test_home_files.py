"""Files that a migration writes in an account's home: as before for an ordinary home, and not at all where a link leads
out of it (caramos_ota_update.home_files). The tests with owners need root; everything else runs as anybody."""

from __future__ import annotations

import importlib
import json
import os
import pwd
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from caramos_ota_update import context, home_files

MIGRATIONS = "caramos_ota_update.migrations."
ROOT = os.geteuid() == 0


def migration(name: str):
    return importlib.import_module(f"{MIGRATIONS}{name}.migration" if name[0] == "2" else MIGRATIONS + name)


PINS = migration("20260805111120_update_taskbar_pins_cleanup_desktop")
FLAMESHOT = migration("20261010120100_lighten_desktop_session")
COPYQ = migration("20261014120000_stop_copyq_autostart")
LOTUS = migration("20261105120000_keep_lotus_settings")
LAUNCHER = migration("20261009120000_add_app_center_launcher")
ICON = migration("20261218100000_app_center_desktop_icon")
DATES = migration("20261210180000_vietnamese_dates_and_files_icon")
GREETER = migration("20261210190000_login_names_readable")
SOFTWARE = migration("v1_0_8.pin_software_manager")
FCITX = migration("v1_0_9.configure_fcitx5")
SPICES = f".config/cinnamon/spices/{PINS.GROUPED_WINDOW_LIST_UUID}"


def tree(folder: Path) -> dict[str, tuple]:
    """Every name below a folder with what it is, whose it is and what it holds."""

    found = {}
    for path in sorted(folder.rglob("*")):
        info = path.lstat()
        what = os.readlink(path) if path.is_symlink() else path.read_bytes() if path.is_file() else ""
        found[str(path.relative_to(folder))] = (oct(info.st_mode), info.st_uid, info.st_gid, what)
    return found


class Homes(unittest.TestCase):
    """Two accounts, an and binh, and a folder outside their homes with files that are not theirs."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name).resolve()
        os.chmod(self.top, 0o755)
        self.outside = self.top / "outside"
        self.outside.mkdir()
        self.uids = {"an": 2001, "binh": 2002} if ROOT else {"an": os.getuid(), "binh": os.getuid()}
        self.home = self.make_home("an")
        self.messages: list[str] = []
        self.context = SimpleNamespace(dry_run=False, log=self.messages.append)

    def make_home(self, name: str) -> Path:
        home = self.top / "home" / name
        home.mkdir(parents=True)
        self.give(home, name)
        return home

    def give(self, path: Path, name: str = "an") -> None:
        if ROOT:
            os.chown(path, self.uids[name], self.uids[name], follow_symlinks=False)

    def owner(self, name: str = "an") -> tuple[int, int]:
        return self.uids[name], self.uids[name] if ROOT else os.getgid()

    def put(self, relative: str, content: str | bytes = "", name: str = "an", mode: int = 0o644) -> Path:
        home = self.top / "home" / name
        path = home / relative
        for folder in reversed([one for one in path.parents if home in one.parents]):
            if not folder.exists():
                folder.mkdir()
                self.give(folder, name)
        path.write_bytes(content.encode() if isinstance(content, str) else content)
        path.chmod(mode)
        self.give(path, name)
        return path

    def account(self, name: str = "an") -> pwd.struct_passwd:
        uid, gid = self.owner(name)
        return pwd.struct_passwd((name, "x", uid, gid, "", str(self.top / "home" / name), "/bin/bash"))

    def lead_out(self, relative: str) -> dict[str, tuple]:
        """home/relative, a folder, becomes a link to a folder outside that holds the same: what is outside then."""

        place = self.home / relative
        if place.is_dir():
            target = self.outside / "there"
            shutil.move(place, target)
        else:
            place.parent.mkdir(parents=True, exist_ok=True)
            target = self.outside / "there"
            target.mkdir()
        (target / "own").write_text("not theirs", encoding="utf-8")
        for path in (target, *target.rglob("*")):
            if ROOT:
                os.chown(path, 0, 0)
        place.symlink_to(target)
        return tree(self.outside)


class FileTests(Homes):
    def test_folders_are_made_and_the_file_put_in_place(self) -> None:
        home_files.write(self.home, ".config/a/b.conf", "một", 0o640, self.owner(), make=True)
        path = self.home / ".config/a/b.conf"
        self.assertEqual("một", path.read_text(encoding="utf-8"))
        self.assertEqual(0o640, path.stat().st_mode & 0o777)
        for one in (path, path.parent, path.parent.parent):
            self.assertEqual(self.owner(), (one.stat().st_uid, one.stat().st_gid), one)
        home_files.write(self.home, ".config/a/b.conf", b"two", 0o644, self.owner())
        self.assertEqual(["b.conf"], os.listdir(path.parent), "nothing else is left beside it")
        self.assertEqual("two", path.read_text(encoding="utf-8"))

    def test_a_missing_folder_is_not_made_unasked(self) -> None:
        with self.assertRaises(FileNotFoundError):
            home_files.write(self.home, ".config/a.conf", "", 0o644, self.owner())
        self.assertEqual([], os.listdir(self.home))

    def test_links_inside_the_home_are_followed(self) -> None:
        self.put("dotfiles/config/app/x.conf", "old")
        self.put("dotfiles/real.conf", "old")
        absolute, relative = self.home / ".config", self.home / "dotfiles/config/app/link.conf"
        absolute.symlink_to(self.home / "dotfiles/config")
        relative.symlink_to("../../real.conf")
        home_files.write(self.home, ".config/app/x.conf", "new", 0o644, self.owner())
        home_files.write(self.home, ".config/app/link.conf", "new", 0o644, self.owner())
        self.assertEqual("new", (self.home / "dotfiles/config/app/x.conf").read_text())
        self.assertEqual("new", (self.home / "dotfiles/real.conf").read_text())
        self.assertTrue(relative.is_symlink())

    def test_the_home_itself_may_be_a_link(self) -> None:
        self.put("a/x", "old")
        other = self.top / "an-link"
        other.symlink_to(self.home)
        (self.home / "b").symlink_to(other / "a")
        home_files.write(other, "b/x", "new", 0o644, self.owner())
        self.assertEqual("new", (self.home / "a/x").read_text())

    def test_what_leads_out_is_refused_at_every_level(self) -> None:
        for relative, link, target in (
                ("a/b/x", "a", self.outside), ("a/b/x", "a/b", self.outside), ("a/b/x", "a/b/x", self.outside / "x"),
                ("a/b/x", "a", "../../outside"), ("a/b/x", "a/b", "../../../outside"), ("a/x", "a", "/"),
                ("a/x", "a", str(self.home) + "-other"), ("a/x", "a", "a"), ("a/x", "a", "."), ("../binh/x", None, None),
                ("a/../../x", None, None)):
            with self.subTest(relative=relative, link=link, target=str(target)):
                for made in (True, False):
                    shutil.rmtree(self.home)
                    self.home.mkdir()
                    (self.home / "a").mkdir()
                    if link:
                        place = self.home / link
                        if place == self.home / "a":
                            place.rmdir()
                        place.parent.mkdir(exist_ok=True)
                        place.symlink_to(target)
                    if target in ("a", "."):      # inside, but no way to a file
                        try:
                            home_files.write(self.home, relative, "new", 0o644, None, make=made)
                        except home_files.NotUsable:
                            pass
                    else:
                        with self.assertRaises(home_files.NotUsable):
                            home_files.write(self.home, relative, "new", 0o644, None, make=made)
                    self.assertEqual({}, tree(self.outside))
                    self.assertFalse((self.top / "home/binh").exists())

    def test_a_folder_that_changes_after_it_was_opened(self) -> None:
        self.put("a/x", "old")
        with home_files.file_in(self.home, "a/x") as file:
            (self.home / "a").rename(self.home / "b")
            (self.home / "a").symlink_to(self.outside)
            file.write("new", 0o644, self.owner())
        self.assertEqual({}, tree(self.outside))
        self.assertEqual("new", (self.home / "b/x").read_text())

    def test_only_a_regular_file_is_read(self) -> None:
        self.put("a/x", "text")
        os.mkfifo(self.home / "a/pipe")
        (self.home / "a/link").symlink_to("x")
        with home_files.file_in(self.home, "a/x") as file:
            self.assertEqual(b"text", file.read())
            for name in ("pipe", "link", "none"):
                self.assertIsNone(home_files.File(file.folder, name, Path(name)).read(), name)

    @unittest.skipUnless(ROOT, "owners need root")
    def test_a_folder_of_another_account_is_not_written_in(self) -> None:
        self.put("a/x", "old")
        os.chown(self.home / "a", 0, 0)
        with self.assertRaises(home_files.NotUsable):
            home_files.write(self.home, "a/x", "new", 0o644, self.owner())

    @unittest.skipUnless(ROOT, "owners need root")
    def test_a_tree_gets_its_owner_and_links_lead_nowhere(self) -> None:
        mine = self.put("a/b/x", "")
        other = self.outside / "secret"
        other.write_text("not theirs")
        (self.home / "a/b/link").symlink_to(other)
        (self.home / "a/folder").symlink_to(self.outside)
        os.link(other, self.home / "a/second-name")
        for path in (self.home / "a", self.home / "a/b", mine):
            os.chown(path, 0, 0)
        home_files.own_tree(self.home, "a", self.owner())
        for path in (self.home / "a", self.home / "a/b", mine, self.home / "a/b/link"):
            self.assertEqual(self.owner(), (path.lstat().st_uid, path.lstat().st_gid), path)
        self.assertEqual((0, 0), (other.stat().st_uid, self.outside.stat().st_uid))


class MigrationTests(Homes):
    """Each migration that writes in homes, for an ordinary home and for one that a link leads out of."""

    def spice(self) -> None:
        with mock.patch.object(PINS.pwd, "getpwuid", return_value=self.account()):
            PINS._update_spice_config(self.context, "an", self.owner()[0], self.home, self.instance, ["zalo.desktop"])

    def software(self) -> None:
        launcher = self.top / "mintinstall.desktop"
        launcher.write_text("[Desktop Entry]\n")
        os.utime(launcher, (1_000_000_000, 1_000_000_000))
        with mock.patch.object(SOFTWARE.pwd, "getpwuid", return_value=self.account()), \
                mock.patch.object(SOFTWARE, "MINTINSTALL_DESKTOP", launcher), \
                mock.patch.object(SOFTWARE, "_session_environment", return_value={}), \
                mock.patch.object(SOFTWARE, "_find_grouped_window_list_instances", return_value=[self.instance]), \
                mock.patch.object(SOFTWARE, "_run_as_user"), mock.patch.object(SOFTWARE, "_reload_cinnamon_applets"), \
                mock.patch.object(SOFTWARE, "_restore_nemo_desktop"):
            SOFTWARE._pin_for_live_user(self.context, "an", self.owner()[0], self.home, ["zalo.desktop"])

    def fcitx(self) -> None:
        with mock.patch.object(FCITX.pwd, "getpwuid", return_value=self.account()), \
                mock.patch.object(FCITX, "_refresh_live_session"):
            FCITX._apply_to_user(self.context, self.owner()[0])

    def setUp(self) -> None:
        super().setUp()
        self.instance = "12"

    def test_the_pins(self) -> None:
        before = json.dumps({"other": 1, "pinned-apps": {"value": ["a.desktop"]}})
        self.put(f"{SPICES}/12.json", before)
        self.spice()
        data = {"other": 1, "pinned-apps": {"value": ["a.desktop", "zalo.desktop"]}}
        self.assertEqual(json.dumps(data, indent=4) + "\n", (self.home / SPICES / "12.json").read_text())
        self.assertEqual({self.owner()}, {found[1:3] for found in tree(self.home).values()})

    def test_the_pins_of_an_account_without_settings(self) -> None:
        self.spice()
        self.assertEqual({"pinned-apps": {"value": ["zalo.desktop"]}},
                         json.loads((self.home / SPICES / "12.json").read_text()))
        self.assertEqual({self.owner()}, {found[1:3] for found in tree(self.home).values()})

    def test_pins_stay_where_a_link_leads_out(self) -> None:
        for number, level in enumerate((".config", ".config/cinnamon", ".config/cinnamon/spices", SPICES)):
            for filled in (True, False):
                for change in (self.spice, self.software):
                    with self.subTest(level=level, filled=filled, change=change.__name__):
                        shutil.rmtree(self.home)
                        shutil.rmtree(self.outside)
                        self.outside.mkdir()
                        self.home.mkdir()
                        if filled:
                            self.put(f"{SPICES}/12.json", "{}")
                        before = self.lead_out(level)
                        self.messages.clear()
                        change()
                        self.assertEqual(before, tree(self.outside))
                        self.assertIn("leads out of", "\n".join(self.messages))

    def test_an_applets_number_is_no_path(self) -> None:
        self.put(f"{SPICES}/12.json", "{}")
        (self.outside / "x.json").write_text("{}")
        before = tree(self.outside)
        for self.instance in ("../../../../../../outside/x", str(self.outside / "x")):
            self.spice()
            self.software()
            self.assertEqual(before, tree(self.outside), self.instance)

    def test_a_file_that_was_there_keeps_its_mode(self) -> None:
        path = self.put(f"{SPICES}/12.json", "{}", mode=0o600)
        self.software()
        self.assertEqual(0o600, path.stat().st_mode & 0o777)
        self.assertEqual(["zalo.desktop"], json.loads(path.read_text())["pinned-apps"]["value"])

    def test_the_software_manager_on_the_desktop(self) -> None:
        self.software()
        path = self.home / "Desktop/mintinstall.desktop"
        self.assertEqual("[Desktop Entry]\n", path.read_text())
        self.assertEqual((0o755, 1_000_000_000), (path.stat().st_mode & 0o777, path.stat().st_mtime))
        self.assertEqual({self.owner()}, {found[1:3] for found in tree(self.home).values()})
        shutil.rmtree(self.home / "Desktop")
        before = self.lead_out("Desktop")
        self.software()
        self.assertEqual(before, tree(self.outside))

    def test_fcitx(self) -> None:
        self.put(".config/fcitx5/conf/own.conf", "x")
        self.put(".config/environment.d/own.conf", "x")
        self.fcitx()
        for relative, content in (("fcitx5/config", FCITX.FCITX5_CONFIG), ("fcitx5/profile", FCITX.FCITX5_PROFILE_CONFIG),
                                  ("fcitx5/conf/lotus.conf", FCITX.LOTUS_CONFIG), ("fcitx5/conf/own.conf", "x"),
                                  ("environment.d/90-fcitx5-lotus.conf", FCITX.ENVIRONMENT_CONFIG)):
            path = self.home / ".config" / relative
            self.assertEqual((content, 0o644), (path.read_text(encoding="utf-8"), path.stat().st_mode & 0o777), relative)
        self.assertEqual({self.owner()}, {found[1:3] for found in tree(self.home).values()})

    def test_fcitx_stays_where_a_link_leads_out(self) -> None:
        for level in (".config", ".config/fcitx5", ".config/fcitx5/conf", ".config/environment.d"):
            with self.subTest(level=level):
                shutil.rmtree(self.home)
                shutil.rmtree(self.outside)
                self.outside.mkdir()
                self.home.mkdir()
                before = self.lead_out(level)
                self.messages.clear()
                self.fcitx()
                self.assertEqual(before, tree(self.outside))
                self.assertIn("leads out of", "\n".join(self.messages))

    def test_the_other_accounts_go_on(self) -> None:
        self.make_home("binh")
        self.lead_out(".config")
        accounts = [self.account("an"), self.account("binh")]
        with mock.patch.object(FCITX, "_local_desktop_uids", return_value=[0, 1]), \
                mock.patch.object(FCITX.pwd, "getpwuid", side_effect=lambda number: accounts[number]), \
                mock.patch.object(FCITX, "_refresh_live_session"), mock.patch.object(FCITX, "_write_file"), \
                mock.patch.object(FCITX, "EXPERIMENTAL_FILES", ()):
            FCITX.run(self.context)
        self.assertTrue((self.top / "home/binh/.config/fcitx5/config").is_file())

    def test_a_shortcut_goes_only_from_the_accounts_own_desktop(self) -> None:
        stock = "\n".join(PINS.DESKTOP_SHORTCUT_FINGERPRINTS["mintinstall.desktop"])
        path = self.put("Desktop/mintinstall.desktop", stock)
        self.assertTrue(PINS._remove_stock_desktop_shortcut(self.context, self.home, path.name))
        self.assertFalse(path.exists())
        self.put("Desktop/mintinstall.desktop", stock)
        before = self.lead_out("Desktop")
        self.assertFalse(PINS._remove_stock_desktop_shortcut(self.context, self.home, path.name))
        self.assertEqual(before, tree(self.outside))

    def writes(self) -> dict[str, tuple]:
        """(a file in the home, what it holds before, the write) of the migrations that check the folder first."""

        flameshot = "\n".join(["[Desktop Entry]", FLAMESHOT.FLAMESHOT_EXEC]) + "\n"
        profile = FCITX.FCITX5_PROFILE_CONFIG
        launcher = f"[Desktop Entry]\n{ICON.EXEC}\n{ICON.OLD_ICON}\n"
        desktop = self.home / "Desktop"
        owner = self.owner()
        return {
            "flameshot": (str(FLAMESHOT.FLAMESHOT_AUTOSTART), flameshot,
                          lambda: FLAMESHOT._flameshot_without_gl(self.context, self.home, owner)),
            "copyq": (str(COPYQ.AUTOSTART), COPYQ.SHIPPED,
                      lambda: COPYQ._turn_off(self.context, self.home, owner)),
            "lotus": (str(LOTUS.PROFILE), profile,
                      lambda: LOTUS._write_profile(self.home, LOTUS.reordered_profile(profile), owner)),
            "launcher": ("Desktop/other", "", lambda: LAUNCHER._place(self.context, launcher, desktop, owner, self.home)),
            "icon": (f"Desktop/{ICON.LAUNCHER_NAME}", launcher,
                     lambda: ICON._refresh(self.context, desktop / ICON.LAUNCHER_NAME, "Icon=new", owner, self.home)),
        }

    def test_what_changes_between_the_look_and_the_write(self) -> None:
        """The folder is the account's when it is looked at, and a link when the file is written."""

        for name in self.writes():
            with self.subTest(name):
                shutil.rmtree(self.home)
                shutil.rmtree(self.outside)
                self.outside.mkdir()
                self.make_home_again()
                relative, content, write = self.writes()[name]
                self.put(relative, content)
                real, state = home_files.write, {}

                def swapped(*args, **more):
                    state["before"] = self.lead_out(str(Path(relative).parent))
                    return real(*args, **more)

                with mock.patch.object(home_files, "write", swapped):
                    try:
                        write()
                    except home_files.NotUsable:
                        pass
                self.assertEqual(state["before"], tree(self.outside))

    def make_home_again(self) -> None:
        self.home.mkdir()
        self.give(self.home)

    def test_what_they_write_in_an_ordinary_home(self) -> None:
        for name in self.writes():
            with self.subTest(name):
                shutil.rmtree(self.home)
                self.make_home_again()
                relative, content, write = self.writes()[name]
                path = self.put(relative, content, mode=0o600)
                write()
                self.assertEqual({self.owner()}, {found[1:3] for found in tree(self.home).values()})
                if name != "launcher":
                    self.assertNotEqual(content, path.read_text(encoding="utf-8"))
                    self.assertEqual(0o755 if name == "icon" else 0o600, path.stat().st_mode & 0o777)
                else:
                    self.assertEqual(0o755, (self.home / "Desktop" / LAUNCHER.LAUNCHER_NAME).stat().st_mode & 0o777)

    def test_no_other_migration_writes_in_a_home_by_its_path(self) -> None:
        """Whoever writes the next one looks here: a home is written in through home_files, or as its account."""

        folder = Path(home_files.__file__).with_name("migrations")
        found = set()
        for path in folder.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "chown(" in text and "home_files" not in text:
                found.add(path.relative_to(folder).parts[0])
        self.assertEqual({"20261003210000_fix_system_file_ownership",     # /etc and /usr
                          "20261016220000_translate_cinnamon_spices", "20261119100000_open_office_documents",
                          "20261119100200_lighten_xfce_session", "20261215210000_lighten_cinnamon_session",
                          "20261216100000_invite_to_new_look"}, found, "these five open each folder themselves")

    def test_a_command_of_an_account_gets_a_session_of_its_own(self) -> None:
        with (mock.patch.object(context.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run,
              mock.patch.object(context.MigrationContext, "log")):
            for command in (["runuser", "-u", "an", "--", "true"], ["systemctl", "daemon-reload"]):
                context.MigrationContext().run_command(command)
        self.assertEqual([True, False], [call.kwargs["start_new_session"] for call in run.call_args_list])


if __name__ == "__main__":
    unittest.main()
