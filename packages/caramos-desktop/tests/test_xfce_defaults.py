"""Xfce's defaults of CaramOS in /usr/share/caramos/xfce (2d Task 7; TC-DEF-06, TC-DEF-02): what caramos-settings-xfce
ships there, the file of Xsession.d that puts the folder in front of Linux Mint's, and the folder that CaramOS 1.x used,
/etc/xdg/caramos-xfce, which stays in front of both while it is there: an administrator's changes are in it.

The files and the values come from the built .deb files ($CARAMOS_DESKTOP_DEBS; `make test` sets it). What a session
gets is asked from the real xfconfd, on a session bus of its own; everything lies in a temporary root.

data/xfce-session/ holds three files of the CaramOS 1.5.4 Xfce ISO: x11-common's 60x11-common_xdg_path, and CaramOS's
own 61caramos-xfce and xfwm4.xml.
"""

from __future__ import annotations

import configparser
import hashlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from fakepkg import SERIES, make_deb
from harness import FakeRoot, debs, require_tools
from test_defaults import DATA, rows

PACKAGE_DIR = Path(__file__).resolve().parents[1]
SESSION_DATA = DATA / "xfce-session"
PACKAGE = "caramos-settings-xfce"

OURS = "/usr/share/caramos/xfce"
OLD = "/etc/xdg/caramos-xfce"
MINT = "/etc/xdg/xdg-xfce"
CHANNELS = "xfce4/xfconf/xfce-perchannel-xml"
SNIPPET = "/etc/X11/Xsession.d/62caramos-xfce-defaults"
FALLBACK = "/etc/xdg/xfce4/panel/whiskermenu-1.rc"

# Path below OURS -> sha256: the files of the ISO overlay of 1.x, below OLD there, and what the migrations of
# caramos-ota wrote on 1.x machines (the 1.5.4 Xfce ISO; mintupdate.desktop: 20261213170000). Two are no longer
# the overlay's: xfce4-keyboard-shortcuts.xml, whose Alt+F1 runs caramos-launcher since 1.7.0 (test_start_menu_shortcut),
# whose Super+Shift+S runs caramos-screenshot-area (test_screenshot_area.py) and whose Ctrl+Shift+Esc opens the task
# manager since 2.0 (test_task_manager_shortcut), and
# xfce4-power-manager.xml, whose monitor sleeps after 15 minutes since 1.7.0
# (test_screen_dark_after_15_and_locked_after_30_minutes).
FROM_OVERLAY = {
    f"{CHANNELS}/xfce4-desktop.xml": "c49b5521a0433d491c1ea425788e6bafd8527e232c3c66af9e365acc1d95580a",
    f"{CHANNELS}/xfce4-keyboard-shortcuts.xml": "8c6e112ae1e302e07e02ced3f8eb77051fa31f81ea2bffa46f6243f79f2897d3",
    f"{CHANNELS}/xfce4-panel.xml": "6b6705b4602ca9af696cb2c34cc0b6d81b4238ee170dfbf91a75949184f99d4b",
    f"{CHANNELS}/xfce4-power-manager.xml": "c41006a034aa979fca68f40319fbc0adc4de134bdbc5f15510aff3adc128bfc3",
    f"{CHANNELS}/xfwm4.xml": "cf5c51d4f5924c1372c3570c2f88b2ec7b4d2062bd944622a183a4d92f01c661",
    f"{CHANNELS}/xsettings.xml": "ca3b74f96b98f44376ba87fa57dd0cea5b537dd61a0e8ee4458097d99f388349",
    "autostart/org.fcitx.Fcitx5.desktop": "7471252d168baf8e8e3b6a6b77e318d337df8543f520fe46cde2592fc979d029",
    "xfce-mimeapps.list": "aee10ebf969be7f562cffe3bebcc213093e0e251c0ec2a56d4ae276b24f16517",
    "xfce4/helpers.rc": "5c4b570770f471f37f0b5eda45f5ae38c8987fb26b3ec5f93733cb99287c236e",
    "xfce4/panel/docklike.rc": "b8660d5d4697bc7b0664f98158f804cb858ea5da0fee02bf0699aee859c1634f",
    "xfce4/panel/whiskermenu-1.rc": "d5843409b2360ece40af9917fca0360e97f59b21d0d99a23e8931c9e556aa91a",
}
FROM_MIGRATIONS = {
    f"{CHANNELS}/xfce4-notifyd.xml": "b361c775fd8eaacea754c40141d04e1c0660a04c1b9d0bcea8ef55eaabffa90a",
    "autostart/mintreport.desktop": "14343710d392d4f9fb88ab6b6707a89275419c91c81560956c9d7053c9a669f4",
    "autostart/mintupdate.desktop": "ee85a0d29321940112772a29fb63a91f632dc43b3f93afe8ffa8df592a5994d0",
    "autostart/print-applet.desktop": "9f7bb7e169619e6bf6b6aec9b87679d73ed36eada56f22ac22a455bb4754fa79",
    "autostart/xiccd.desktop": "c0299212ba33817f79f6e56548402deb3962432c11e7714372f5e43e9fc6db8c",
}
# Xfce 4.20 (series/resolute/): the power manager's settings without the two of the blank screen, and the entry that
# sets the time of the X server in their place, which has to run at login.
SCREEN_BLANK = "autostart/caramos-screen-blank.desktop"
INTO_ARTWORK: dict[str, str] = {}
IN_ETC = {SNIPPET, FALLBACK}
if SERIES == "resolute":
    FROM_OVERLAY |= {
        f"{CHANNELS}/xfce4-power-manager.xml": "68d8cf8adcb8de783e02af8f84d6854b1bbf169af656c9e598e09b2a534a9306",
        SCREEN_BLANK: "18bd05b9c755db1c7d5d96302865fdde172f9a9a640814526b2e88dfb539d2ce",
    }
    # The picture of xfdesktop for a screen without a setting: caramos-artwork's.
    INTO_ARTWORK["default-background.jpg"] = "../../backgrounds/CaramOS/03-sage-mist-2k.jpg"
    IN_ETC |= {"/etc/apt/preferences.d/caramos-xfdesktop4.pref"}
# New, no file of 1.x: the password window of Xfce (polkit-gnome) types plain letters, whatever the input method (lab-20,
# test_mint_27_cures.PasswordWindowTests). It starts the agent, so it is no entry that is turned off.
PASSWORD_AGENT = "autostart/polkit-gnome-authentication-agent-1.desktop"
FROM_OVERLAY[PASSWORD_AGENT] = "865b648cf4544db8b6a59ab5f880cf390a05cb8211e88566b625e5af8e4d4ff4"
# The 1.x entry with only the wrapper's folder changed: entry -> (its wrapper, sha256 of the 1.x entry).
OLD_WRAPPERS, WRAPPERS = "/usr/local/libexec/", "/usr/libexec/caramos/"
WRAPPED = {
    "autostart/blueman.desktop": (
        "caramos-blueman-applet", "a4681aa0dd4ac647c958a4263b46fdc0b28c9e842dbbc5a6120d9db536f4792e"),
    "autostart/org.gnome.Evolution-alarm-notify.desktop": (
        "caramos-evolution-alarm-notify", "0fd587fd07d2c33b93e657a4d0f810bacd019833242008b62cb0f7aa22aaeb6d"),
}
LINKS = {"xfce4/panel/default.xml": "../xfconf/xfce-perchannel-xml/xfce4-panel.xml"}
# The overlay's other files, by their path in the package (thunar.desktop was in /usr/local/share/applications).
ELSEWHERE = {
    FALLBACK: "6536cc47a2c2910e07ea10584d4e855efbadc668f244aea9bafcaf95d01187c1",
    "/usr/share/xfce4/helpers/nemo.desktop": "f8b50eeb8db958575e2742f296f42974f2622d60206acfbd8e21117461f6390b",
    "/usr/share/xfce4/applications/thunar.desktop": "1a4f70dd3f82e92b9cf75ebb07835b17e4e9f1d16d6fd6cc0829f05f164a0265",
}

NEMO_ACTION = "/usr/share/nemo/actions/change-background.nemo_action"


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def files_below(folder: Path) -> dict[str, Path]:
    """Every file and link below the folder, by its path from there."""
    return {
        path.relative_to(folder).as_posix(): path
        for path in folder.rglob("*")
        if path.is_symlink() or not path.is_dir()
    }


class XfceCase(unittest.TestCase):
    """The files of the built packages, each unpacked once into `trees`, and a folder for each test."""

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg-deb", "fakeroot")
        cls.debs = {deb.name.split("_", 1)[0]: deb for deb in debs()}
        shared = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="caramos-xfce-")))
        cls.trees = {}
        for package, deb in cls.debs.items():
            cls.trees[package] = shared / package
            subprocess.run(["dpkg-deb", "-x", str(deb), str(cls.trees[package])], check=True)
        cls.tree = cls.trees[PACKAGE]

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="caramos-xfce-test-")))

    def fake_root(self) -> FakeRoot:
        base = Path(tempfile.mkdtemp(prefix="root-", dir=self.tmp))
        root = FakeRoot(base)
        self.addCleanup(root.close)
        root.mint("Xfce")
        return root

    def unattended(self, root: FakeRoot, deb: Path) -> str:
        result = root.dpkg(*FakeRoot.UNATTENDED, "--install", str(deb))
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        return output


class FilesTests(XfceCase):
    def test_files_by_checksum(self) -> None:
        wanted = {**FROM_OVERLAY, **FROM_MIGRATIONS}
        found = files_below(self.tree / OURS[1:])
        self.assertEqual(sorted(found), sorted([*wanted, *WRAPPED, *LINKS, *INTO_ARTWORK]))
        for name, target in LINKS.items():
            self.assertEqual(os.readlink(found[name]), target)
            self.assertTrue(found[name].is_file())
        for name, target in INTO_ARTWORK.items():
            self.assertEqual(os.readlink(found[name]), target)
            # caramos-artwork's file: the one that the channel gives a screen, too.
            self.assertIn(f'value="{os.path.normpath(f"{OURS}/{target}")}"',
                          found[f"{CHANNELS}/xfce4-desktop.xml"].read_text(encoding="utf-8"))
        for name, expected in wanted.items():
            with self.subTest(name):
                self.assertEqual(sha256(found[name].read_bytes()), expected,
                                 f"{OURS}/{name} is no longer what 1.x had. A default changed on purpose: write its new "
                                 f"checksum above. It reaches new accounts; an account that exists keeps its own copy "
                                 f"unless a user step changes it, and on a computer installed from 1.x {OLD} stands in "
                                 f"front of it while it is there (README.md).")
        for name, expected in ELSEWHERE.items():
            with self.subTest(name):
                self.assertEqual(sha256((self.tree / name[1:]).read_bytes()), expected)
        for path in files_below(self.tree).values():
            if not path.is_symlink():
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644, path)

    def test_settings_manager_has_a_vietnamese_name(self) -> None:
        """The classic menu (Whisker) and the taskbar show the entry itself, and Ubuntu gives it no Vietnamese name."""
        entry = configparser.ConfigParser(interpolation=None, strict=True)
        entry.optionxform = str
        entry.read(self.tree / "usr/share/xfce4/applications/xfce-settings-manager.desktop", encoding="utf-8")
        entry = entry["Desktop Entry"]
        names = (Path(__file__).parents[2] / "xfce4-caramos-plugin/src/launcher/ln-names.c").read_text(encoding="utf-8")
        ours = re.search(r'"xfce-settings-manager\.desktop", "([^"]+)"', names)[1]
        self.assertEqual(ours, entry["Name[vi]"])
        self.assertEqual("Settings Manager", entry["Name"])
        self.assertEqual("xfce4-settings-manager", entry["Exec"])
        self.assertNotIn("NoDisplay", entry)

    def test_wrapped_login_entries(self) -> None:
        for name, (wrapper, expected) in WRAPPED.items():
            with self.subTest(name):
                content = (self.tree / OURS[1:] / name).read_bytes()
                self.assertNotIn(OLD_WRAPPERS.encode(), content)
                path = WRAPPERS + wrapper
                self.assertEqual(sha256(content.replace(path.encode(), (OLD_WRAPPERS + wrapper).encode())), expected)
                self.assertIn(f"\nExec={path}\n", content.decode())
                # 2c Task 12 ships the wrappers.
                self.assertTrue(os.access(self.trees["caramos-settings-common"] / path[1:], os.X_OK), path)

    def test_the_other_login_entries_are_off(self) -> None:
        entries = {name for name in files_below(self.tree / OURS[1:]) if name.startswith("autostart/")}
        for name in sorted(entries - WRAPPED.keys() - {SCREEN_BLANK, PASSWORD_AGENT}):
            with self.subTest(name):
                parser = configparser.RawConfigParser(strict=True, delimiters=("=",), comment_prefixes=("#",))
                parser.optionxform = str
                parser.read(self.tree / OURS[1:] / name, encoding="utf-8")
                self.assertEqual(parser["Desktop Entry"].get("Hidden"), "true")

    def test_files_in_etc(self) -> None:
        # dpkg puts a conffile that somebody deleted on a 1.x machine back at the first installation. For these two that
        # is right: the first is new, and nothing reads the second while a folder of CaramOS's is in front. The pin of
        # Mint 27 is no file of 1.x. Another one has to be thought about.
        self.assertEqual({f"/etc/{name}" for name in files_below(self.tree / "etc")}, IN_ETC)

    def test_no_old_folder_shipped(self) -> None:
        for package, tree in self.trees.items():
            with self.subTest(package):
                self.assertFalse(os.path.lexists(tree / OLD[1:]))
                self.assertFalse(os.path.lexists(tree / "etc/X11/Xsession.d/61caramos-xfce"))
                self.assertFalse(os.path.lexists(tree / "usr/local"))

    def test_panel_contract(self) -> None:
        # caramos-ota's panel-islands.css names these ids, and draws for this size and background.
        channel = ElementTree.parse(self.tree / OURS[1:] / CHANNELS / "xfce4-panel.xml").getroot()
        self.assertEqual(channel.get("name"), "xfce4-panel")
        panels = channel.findall("property[@name='panels']/property[@type='empty']")
        self.assertEqual([panel.get("name") for panel in panels], ["panel-1", "panel-2", "panel-3"])
        ids = []
        for panel in panels:
            values = {item.get("name"): item.get("value") for item in panel}
            self.assertEqual((values["size"], values["background-style"]), ("48", "1"))
            colour = [float(value.get("value")) for value in panel.findall("property[@name='background-rgba']/value")]
            self.assertEqual(colour[3], 0)
            ids += [value.get("value") for value in panel.findall("property[@name='plugin-ids']/value")]
        self.assertEqual(ids, ["1", "2", "3", "5", "6", "15"])
        plugins = {item.get("name"): item.get("value") for item in channel.findall("property[@name='plugins']/*")}
        self.assertEqual(plugins, {
            "plugin-1": "whiskermenu", "plugin-2": "docklike", "plugin-3": "systray",
            "plugin-5": "caramos-control-center", "plugin-6": "launcher", "plugin-15": "caramos-show-desktop",
        })

    def test_network_quiet_on_xfce_only(self) -> None:
        # test_defaults.py compiles the fragment, and wants Mint's value for each desktop without a row.
        table = rows(DATA / "effective-defaults/60-xfce.tsv")
        self.assertEqual(table, [("XFCE", "org.gnome.nm-applet", "show-applet", "false"),
                                 ("XFCE", "org.gnome.nm-applet", "disable-connected-notifications", "true")])


class SessionCase(XfceCase):
    """Folders of a system below a root, and what the files of Xsession.d make of them."""

    def moved(self, text: str, root: Path) -> str:
        """A file of Xsession.d that looks in `root` instead of /."""
        for folder in ("/usr/share/caramos/", "/etc/xdg", "/usr/libexec/caramos/"):
            text = text.replace(folder, f"{root}{folder}")
        return text

    def session_files(self, root: Path, *, old_snippet: bool) -> list[Path]:
        """Xsession.d of `root` in the order of run-parts, which Xsession(5) asks, and which leaves out a file whose
        name it does not like."""
        folder = root / "etc/X11/Xsession.d"
        folder.mkdir(parents=True, exist_ok=True)
        files = [SESSION_DATA / "60x11-common_xdg_path", self.tree / SNIPPET[1:]]
        if old_snippet:
            files.append(SESSION_DATA / "61caramos-xfce")
        for path in files:
            (folder / path.name).write_text(self.moved(path.read_text(encoding="utf-8"), root), encoding="utf-8")
        listed = subprocess.run(["run-parts", "--list", str(folder)], capture_output=True, text=True, check=True)
        found = [Path(line) for line in listed.stdout.splitlines()]
        self.assertEqual([path.name for path in found], sorted(path.name for path in files))
        return found

    def source(
        self, files: list[Path], *shell: str, before: str = "", **variables: str
    ) -> subprocess.CompletedProcess[str]:
        """Source the files as Xsession does, in a shell with these variables only, and print what a program of the
        session gets, then what is left of the caller's arguments."""
        lines = [before, "set -- 'first one' second", *(f". '{path}'" for path in files),
                 "sh -c 'printf \"%s\\n\" \"${XDG_CONFIG_DIRS-unset}\"'", 'printf "%s\\n" "$#" "$1" "$2"']
        shell = shell or ("sh", "-e")
        if shell[0] == "bash":  # no /etc/bash.bashrc, which may print or wait on the computer that runs the tests
            shell = ("bash", "--norc", "--noprofile", *shell[1:])
        return subprocess.run(
            [*shell, "-c", "\n".join(lines)],
            env={"PATH": "/usr/bin:/bin", **variables}, capture_output=True, text=True, check=False,
        )

    def config_dirs(self, files: list[Path], root: Path, *shell: str, **variables: str) -> str:
        """$XDG_CONFIG_DIRS after the files, with the paths of an installed system."""
        result = self.source(files, *shell, **variables)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        dirs, *arguments = result.stdout.splitlines()
        self.assertEqual(arguments, ["2", "first one", "second"])
        return dirs.replace(str(root), "")


class SnippetTests(SessionCase):
    # LightDM's lightdm-session is bash without -e and sources the files itself; Xsession (other display managers) runs
    # them under the shell of its #! line. A good file survives all of them.
    SHELLS = (("sh", "-e"), ("bash", "-e"), ("bash",))

    def system(self, *folders: str) -> Path:
        root = Path(tempfile.mkdtemp(prefix="system-", dir=self.tmp))
        for folder in folders:
            (root / folder[1:]).mkdir(parents=True)
        return root

    def test_show_in_folder_answers_from_the_start(self) -> None:
        """caramos-show-in-files runs before Xfce starts Thunar, with the defaults that name the file manager, and
        nothing waits for it. Not where Linux Mint's look is back."""
        for shell in self.SHELLS:
            for look, runs in (("", True), (".config/caramos/mint-look", False)):
                with self.subTest(shell=shell, look=look):
                    root = self.system(OURS, "/usr/libexec/caramos", "/home/.config/caramos")
                    if look:
                        (root / "home" / look).touch()
                    program, ran = root / "usr/libexec/caramos/caramos-show-in-files", root / "ran"
                    program.write_text(f"#!/bin/sh\necho \"$XDG_CONFIG_DIRS\" >'{ran}.new' && mv '{ran}.new' '{ran}'\nexec sleep 1\n")
                    program.chmod(0o755)
                    files = self.session_files(root, old_snippet=False)
                    dirs = self.config_dirs(files, root, *shell, DESKTOP_SESSION="xfce", HOME=str(root / "home"))
                    until = time.monotonic() + (10 if runs else 0.3)
                    while not ran.exists() and time.monotonic() < until:
                        time.sleep(0.02)
                    self.assertEqual(ran.exists(), runs)
                    if runs:
                        self.assertEqual(ran.read_text().strip().replace(str(root), ""), dirs)

    def test_order_of_folders(self) -> None:
        both = f"{OLD}:{OURS}:{MINT}:/etc/xdg"
        for shell in self.SHELLS:
            for name, folders, old_snippet, expected in (
                ("new machine", (OURS,), False, f"{OURS}:{MINT}:/etc/xdg"),
                ("the administrator's folder", (OURS, OLD), False, both),
                ("the same, with 1.x's file", (OURS, OLD), True, both),
                ("1.x's file without its folder", (OURS,), True, f"{OURS}:{MINT}:/etc/xdg"),
                # Removed, not purged: the file of Xsession.d is a conffile and stays, the folder is gone.
                ("package removed", (), False, f"{MINT}:/etc/xdg"),
                ("package removed, 1.x's file", (OLD,), True, f"{OLD}:{MINT}:/etc/xdg"),
            ):
                with self.subTest(name, shell=shell[0]):
                    root = self.system(*folders)
                    files = self.session_files(root, old_snippet=old_snippet)
                    for session in ("xfce", "xubuntu", "default"):
                        self.assertEqual(self.config_dirs(files, root, *shell, DESKTOP_SESSION=session),
                                         expected.replace("xdg-xfce", f"xdg-{session}"))

    def test_other_sessions_unchanged(self) -> None:
        root = self.system(OURS, OLD)
        files = self.session_files(root, old_snippet=True)
        for session in ("cinnamon", "cinnamon2d", "xfce-other", "gnome"):
            with self.subTest(session):
                self.assertEqual(self.config_dirs(files, root, DESKTOP_SESSION=session),
                                 f"/etc/xdg/xdg-{session}:/etc/xdg")
        self.assertEqual(self.config_dirs(files, root), "unset")
        self.assertEqual(self.config_dirs(files, root, DESKTOP_SESSION=""), "unset")

    def test_folders_that_are_there_already_stay(self) -> None:
        root = self.system(OURS, OLD)
        files = self.session_files(root, old_snippet=False)
        self.assertEqual(self.config_dirs(files, root, DESKTOP_SESSION="xfce", XDG_CONFIG_DIRS="/lab/x y:/lab/*"),
                         f"{OLD}:{OURS}:{MINT}:/lab/x y:/lab/*")

    def test_never_ends_a_session(self) -> None:
        # LightDM sources it in bash without -e, Xsession in a shell that may have -e: a command that fails under -e
        # would end the session there, so none may. Alone, so with variables that nobody set, and with -u, which
        # 60x11-common_xdg_path itself does not survive.
        name = SNIPPET.rpartition("/")[2]
        for shell in (*self.SHELLS, ("sh", "-eu"), ("bash", "-eu"), ("bash", "--posix", "-euo", "pipefail")):
            for folders in ((), (OLD,), (OURS,), (OLD, OURS)):
                root = self.system(*folders)
                file = [path for path in self.session_files(root, old_snippet=False) if path.name == name]
                ours = ":".join([*(folder for folder in folders), "/etc/xdg"])
                for variables in ({}, {"DESKTOP_SESSION": ""}, {"DESKTOP_SESSION": "xfce"},
                                  {"DESKTOP_SESSION": "xfce", "XDG_CONFIG_DIRS": ""}, {"DESKTOP_SESSION": "cinnamon"}):
                    with self.subTest(shell=shell, folders=folders, variables=variables):
                        inherited = variables.get("XDG_CONFIG_DIRS", "unset")
                        changed = OURS in folders and variables.get("DESKTOP_SESSION") == "xfce"
                        self.assertEqual(self.config_dirs(file, root, *shell, **variables),
                                         ours if changed else inherited)

    def test_leaves_no_variable_behind(self) -> None:
        root = self.system(OLD, OURS)
        files = self.session_files(root, old_snippet=False)
        script = "\n".join([f". '{files[0]}'", "set > \"$OUT/before\"", f". '{files[1]}'", "set > \"$OUT/after\""])
        result = subprocess.run(["sh", "-e", "-c", script], capture_output=True, text=True, check=False,
                                env={"PATH": "/usr/bin:/bin", "OUT": str(self.tmp), "DESKTOP_SESSION": "xfce"})
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        before, after = ((self.tmp / name).read_text(encoding="utf-8").splitlines() for name in ("before", "after"))
        self.assertEqual({line.partition("=")[0] for line in set(before) ^ set(after)}, {"XDG_CONFIG_DIRS"})

    def test_folder_that_nobody_may_read(self) -> None:
        for closed, expected in (
            (OLD, f"{OLD}:{OURS}:{MINT}:/etc/xdg"),
            (OURS, f"{OLD}:{OURS}:{MINT}:/etc/xdg"),
            # What is in /usr/share/caramos cannot be seen: as if it were not there.
            ("/usr/share/caramos", f"{MINT}:/etc/xdg"),
        ):
            for shell in self.SHELLS:
                with self.subTest(closed=closed, shell=shell[0]):
                    root = self.system(OLD, OURS)
                    files = self.session_files(root, old_snippet=False)
                    folder = root / closed[1:]
                    folder.chmod(0)
                    try:
                        self.assertEqual(self.config_dirs(files, root, *shell, DESKTOP_SESSION="xfce"), expected)
                    finally:
                        folder.chmod(0o755)


class ValuesTests(SessionCase):
    """What a new account gets, from the real xfconfd, in the order that the files of Xsession.d give."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        require_tools("dbus-run-session", "xfconf-query")

    def channel(self, root: FakeRoot, name: str) -> dict[str, str]:
        """Property -> value of a channel, as xfconf-query lists them."""
        files = self.session_files(root.base, old_snippet=False)
        dirs = self.source(files, DESKTOP_SESSION="xfce").stdout.splitlines()[0]
        home = Path(tempfile.mkdtemp(prefix="home-", dir=self.tmp))
        result = subprocess.run(
            ["dbus-run-session", "--", "xfconf-query", "-c", name, "-l", "-v"],
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "HOME": str(home), "XDG_RUNTIME_DIR": str(home),
                 "XDG_CONFIG_DIRS": dirs, "XDG_CONFIG_HOME": str(home / ".config"),
                 "DBUS_SYSTEM_BUS_ADDRESS": f"unix:path={home}/no-bus"},
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        found = dict(re.split(r"\s+", line, maxsplit=1) for line in result.stdout.splitlines() if line.strip())
        self.assertTrue(found, result.stderr)
        return found

    def next_version(self) -> Path:
        """The package after a later update of CaramOS, which changes two values of xfwm4 and one of the panel."""
        tree = self.tmp / "next"
        subprocess.run(["dpkg-deb", "-R", str(self.debs[PACKAGE]), str(tree)], check=True)
        control = tree / "DEBIAN/control"
        text, count = re.subn(r"^(Version: .*)$", r"\1+next", control.read_text(encoding="utf-8"), flags=re.MULTILINE)
        self.assertEqual(count, 1)
        control.write_text(text, encoding="utf-8")
        for name, old, new in (
            ("xfwm4.xml", 'name="snap_width" type="int" value="10"', 'name="snap_width" type="int" value="33"'),
            ("xfwm4.xml", 'name="focus_delay" type="int" value="250"', 'name="focus_delay" type="int" value="99"'),
            ("xfce4-panel.xml", 'name="icon-size" type="int" value="20"', 'name="icon-size" type="int" value="21"'),
        ):
            path = tree / OURS[1:] / CHANNELS / name
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count(old), 1)
            path.write_text(text.replace(old, new), encoding="utf-8")
        deb = self.tmp / f"{PACKAGE}_next.deb"
        subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(tree), str(deb)], check=True, capture_output=True)
        return deb

    def file_values(self, text: str) -> dict[str, str]:
        """Property -> value of a channel file, as `channel` gives them, without the lists."""
        found = {}

        def walk(element: ElementTree.Element, path: str) -> None:
            for item in element.findall("property"):
                name = f"{path}/{item.get('name')}"
                if item.get("value") is not None:
                    found[name] = item.get("value")
                walk(item, name)

        walk(ElementTree.fromstring(text.encode()), "")
        return found

    def assert_holds(self, values: dict[str, str], wanted: dict[str, str]) -> None:
        self.assertTrue(wanted)
        self.assertEqual({name: values.get(name) for name in wanted}, wanted)

    def test_new_account(self) -> None:
        root = self.fake_root()
        # Mint's folder: a value that CaramOS has too, and one that it leaves to Mint.
        root.write(f"{MINT}/{CHANNELS}/xfwm4.xml", '<?xml version="1.0"?>\n<channel name="xfwm4" version="1.0">\n'
                   '<property name="general" type="empty"><property name="theme" type="string" value="Mint-Y"/>'
                   '<property name="only_mint" type="int" value="7"/></property></channel>\n')
        root.install(self.debs[PACKAGE])
        for path in sorted((self.tree / OURS[1:] / CHANNELS).iterdir()):
            with self.subTest(path.name):
                values = self.channel(root, path.stem)
                self.assert_holds(values, self.file_values(path.read_text(encoding="utf-8")))
                if path.stem == "xfwm4":
                    self.assertEqual(values["/general/only_mint"], "7")

    def test_start_menu_shortcut(self) -> None:
        """Alt+F1, and Super through it, open the Start menu that the panel has. Up to 1.6.0 the default was Whisker's
        command, which opens nothing with the launcher of a CaramOS look on the panel: a new account's keys were dead
        (23/12), and "Reset to Defaults" in Xfce's keyboard settings would bring that back."""
        root = self.fake_root()
        root.install(self.debs[PACKAGE])
        self.assertEqual(self.channel(root, "xfce4-keyboard-shortcuts")["/commands/default/<Alt>F1"], "caramos-launcher")

    def test_task_manager_shortcut(self) -> None:
        """Ctrl+Shift+Esc opened nothing, and people from Windows know it as the task manager's."""
        root = self.fake_root()
        root.install(self.debs[PACKAGE])
        self.assertEqual(self.channel(root, "xfce4-keyboard-shortcuts")["/commands/default/<Primary><Shift>Escape"],
                         "xfce4-taskmanager")

    def test_screen_dark_after_15_and_locked_after_30_minutes(self) -> None:
        """REG-10, migration 20261125130000: dark after 15 minutes, locked after half an hour. light-locker counts its
        900 s from the moment the monitor goes to sleep, and the power manager's own display sleep was 10 minutes:
        dark after 10 and locked after 25 on an installed Xfce machine (the gate of phase 2, 24/12). The four display
        times are the blank's 15 minutes, on mains power and on battery."""
        root = self.fake_root()
        root.install(self.debs[PACKAGE])
        values = self.channel(root, "xfce4-power-manager")
        keys = ["dpms-on-ac-sleep", "dpms-on-ac-off", "dpms-on-battery-sleep", "dpms-on-battery-off"]
        if SERIES == "noble":
            keys += ["blank-on-ac", "blank-on-battery"]
        else:  # Xfce 4.20 has no such settings: SCREEN_BLANK sets the same 15 minutes at login
            self.assertRegex(root.read(f"{OURS}/{SCREEN_BLANK}"), r"\nExec=.*\b900\b")
        self.assert_holds(values, {f"/xfce4-power-manager/{key}": "15" for key in keys})

    def test_edited_values_keep_winning(self) -> None:
        whole = (SESSION_DATA / "xfwm4-1.5.4.xml").read_text(encoding="utf-8")
        edited = whole.replace('name="workspace_count" type="int" value="4"', 'name="workspace_count" type="int" value="2"')
        self.assertNotEqual(edited, whole)
        one = ('<?xml version="1.0" encoding="UTF-8"?>\n<channel name="xfwm4" version="1.0">\n  <property name="general" '
               'type="empty">\n    <property name="workspace_count" type="int" value="2"/>\n  </property>\n</channel>\n')
        path = f"{OLD}/{CHANNELS}/xfwm4.xml"
        next_version = self.next_version()
        shipped = self.file_values((self.tree / OURS[1:] / CHANNELS / "xfwm4.xml").read_text(encoding="utf-8"))
        # All that the file holds stays, also what CaramOS changes later: 1.5.4 has 20 where the package has 100.
        self.assertEqual((self.file_values(edited)["/general/placement_ratio"], shipped["/general/placement_ratio"]),
                         ("20", "100"))
        for name, text in (("the whole file, one value edited", edited), ("one value alone", one)):
            root = self.fake_root()
            root.write(path, text)
            for version, deb, changed, icon_size in (
                ("first", self.debs[PACKAGE], {}, "20"),
                ("next", next_version, {"/general/snap_width": "33", "/general/focus_delay": "99"}, "21"),
            ):
                with self.subTest(name, version=version):
                    self.unattended(root, deb)
                    self.assertEqual(root.read(path), text)
                    values = self.channel(root, "xfwm4")
                    self.assert_holds(values, {**shipped, **changed, **self.file_values(text)})
                    self.assertEqual(values["/general/workspace_count"], "2")
                    self.assertEqual(values["/general/snap_width"], "10" if text == edited or not changed else "33")
                    panel = self.channel(root, "xfce4-panel")
                    self.assertEqual(panel["/plugins/plugin-3/icon-size"], icon_size)
                    self.assertEqual(panel["/plugins/plugin-1"], "whiskermenu")

    def test_removed_line_comes_back(self) -> None:
        """What a person who took a line out of a 1.x file gets: the line of the next file, here CaramOS's own. xfconfd
        merges the files of one name value by value, and a file that lacks a property has no say about it. A property
        that the old file names with `type="empty"` does hold: it hides the value of the next file. Phase 4b's handover
        can write that for a line that somebody took out."""
        shortcuts = f"{CHANNELS}/xfce4-keyboard-shortcuts.xml"
        mint = ('<?xml version="1.0" encoding="UTF-8"?>\n<channel name="xfce4-keyboard-shortcuts" version="1.0">\n'
                '  <property name="commands" type="empty"><property name="default" type="empty">\n'
                '    <property name="Print" type="string" value="xfce4-screenshooter"/>\n'
                '  </property></property>\n</channel>\n')
        # 1.x's file as an administrator may have left it: without <Super>l and without Print, with a value of their own.
        shipped = (self.tree / OURS[1:] / shortcuts).read_text(encoding="utf-8")
        kept = [line for line in shipped.splitlines(keepends=True)
                if 'name="&lt;Super&gt;l"' not in line and 'name="Print"' not in line]
        self.assertEqual(len(kept), len(shipped.splitlines()) - 2)
        old = "".join(kept)
        marked = old.replace('<property name="XF86Mail" type="string" value="exo-open --launch MailReader"/>',
                             '<property name="XF86Mail" type="string" value="own-mail-reader"/>')
        self.assertNotEqual(marked, old)
        emptied = marked.replace('<property name="&lt;Primary&gt;&lt;Alt&gt;l" type="string" value="xflock4"/>',
                                 '<property name="&lt;Primary&gt;&lt;Alt&gt;l" type="empty"/>')
        self.assertNotEqual(emptied, marked)
        for name, text, wanted in (
            ("removed lines", marked, {"/commands/default/<Super>l": "xflock4",
                                       "/commands/default/Print": "caramos-print-screen",
                                       "/commands/default/XF86Mail": "own-mail-reader"}),
            ("an empty property", emptied, {"/commands/default/<Primary><Alt>l": None}),
        ):
            with self.subTest(name):
                root = self.fake_root()
                root.write(f"{MINT}/{shortcuts}", mint)
                root.write(f"{OLD}/{shortcuts}", text)
                root.install(self.debs[PACKAGE])
                self.assert_holds(self.channel(root, "xfce4-keyboard-shortcuts"), wanted)

    def test_removed_hidden_line_comes_back(self) -> None:
        """A login entry in /etc/xdg/caramos-xfce/autostart: xfce4-session takes each key from the first file that has
        it (seen in a real session; modelled here), so an own file without `Hidden` leaves our `Hidden=true` in force,
        and only `Hidden=false` in the own file switches the entry on."""
        ours = (self.tree / OURS[1:] / "autostart/mintupdate.desktop").read_text(encoding="utf-8")

        def hidden(*files: str) -> str:
            for text in (*files, ours):
                parser = configparser.ConfigParser(interpolation=None)
                parser.read_string(text)
                if "Hidden" in parser["Desktop Entry"]:
                    return parser["Desktop Entry"]["Hidden"]
            return "false"

        mint = "[Desktop Entry]\nType=Application\nName=Update Manager\nExec=mintupdate-launcher\n"
        self.assertEqual(hidden(), "true")
        self.assertEqual(hidden(mint), "true")  # a copy of Mint's entry: no Hidden line, so ours holds
        self.assertEqual(hidden(mint + "Hidden=false\n"), "false")

    def test_folder_that_nobody_may_read(self) -> None:
        # A closed old folder costs its own values, not CaramOS's.
        root = self.fake_root()
        root.write(f"{OLD}/{CHANNELS}/xfwm4.xml", "<channel/>\n")
        root.install(self.debs[PACKAGE])
        folder = root.base / OLD[1:]
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o755)
        self.assertEqual(self.channel(root, "xfwm4")["/general/theme"], "Cinnamon-Delight")


class AdoptionTests(XfceCase):
    def test_whisker_fallback_adopted(self) -> None:
        ours = (self.tree / FALLBACK[1:]).read_text(encoding="utf-8")
        own = "favorites=firefox.desktop\n"
        for before in (None, ours, own):  # `ours` is what 1.5.4.12 has there
            with self.subTest(before=before and before[:20]):
                root = self.fake_root()
                if before is not None:
                    root.write(FALLBACK, before)
                output = self.unattended(root, self.debs[PACKAGE])
                self.assertEqual(root.read(FALLBACK), before or ours)
                beside = sorted(path.name for path in (root.base / FALLBACK[1:]).parent.iterdir())
                name = FALLBACK.rpartition("/")[2]
                self.assertEqual(beside, [name, f"{name}.dpkg-dist"] if before == own else [name])
                self.assertEqual(f"adopt: kept user file {FALLBACK}" in output, before == own)
                owner = subprocess.run(["dpkg-query", f"--admindir={root.admindir}", "-S", FALLBACK], env=root.env(),
                                       capture_output=True, text=True, check=True)
                self.assertEqual(owner.stdout, f"{PACKAGE}: {FALLBACK}\n")

    def test_old_folder_untouched(self) -> None:
        # caramos-ota deletes what CaramOS wrote there, after the handover (data/leftovers/40-xfce-defaults.txt).
        root = self.fake_root()
        root.write(f"{OLD}/xfce4/helpers.rc", "FileManager=thunar\n")
        self.unattended(root, self.debs[PACKAGE])
        self.assertEqual(list(files_below(root.base / OLD[1:])), ["xfce4/helpers.rc"])
        root.purge(PACKAGE)
        self.assertEqual(root.read(f"{OLD}/xfce4/helpers.rc"), "FileManager=thunar\n")
        self.assertFalse(os.path.lexists(root.base / SNIPPET[1:]))
        self.assertFalse(os.path.lexists(root.base / OURS[1:]))

    def test_nemo_action_put_back(self) -> None:
        # caramos-ota 1.5.4.11 and later changed Nemo's entry on Xfce too, where nobody ever sees it.
        mints = (DATA / "mint-22.3/nemo-data" / NEMO_ACTION[1:]).read_bytes()
        patch = PACKAGE_DIR / "patches/nemo-menu-spaces/6.6/change-background.nemo_action.patch"
        file = self.tmp / "action"
        file.write_bytes(mints)
        subprocess.run(["patch", "--silent", str(file), str(patch)], check=True)
        changed = file.read_bytes()
        self.assertNotEqual(changed, mints)
        own = changed + b"# mine\n"
        nemo = make_deb(self.tmp, "nemo-data", {NEMO_ACTION: mints})
        for before, after in ((changed, mints), (mints, mints), (own, own)):
            with self.subTest(before=sha256(before)[:8]):
                root = self.fake_root()
                root.install(nemo)
                root.write(NEMO_ACTION, before)
                self.unattended(root, self.debs[PACKAGE])
                self.assertEqual((root.base / NEMO_ACTION[1:]).read_bytes(), after)


class SettingsManagerOf27Tests(unittest.TestCase):
    """On Linux Mint 27 the entry of xfce4-settings is replaced by a copy in series/resolute. The copy must keep the
    Vietnamese of the patched xfce4-settings, also the search words: the Start menu finds the settings by them."""

    def test_the_copy_keeps_the_vietnamese_of_xfce4_settings(self) -> None:
        entry = configparser.ConfigParser(interpolation=None, strict=True)
        entry.optionxform = str
        entry.read(PACKAGE_DIR / "series/resolute/payload/caramos-settings-xfce/usr/share/xfce4/applications"
                   / "xfce-settings-manager.desktop", encoding="utf-8")
        entry = entry["Desktop Entry"]
        patch = (PACKAGE_DIR.parent / "xfce4-settings/debian/patches/caramos-vietnamese-entries.patch").read_text(
            encoding="utf-8")
        ours = dict(re.findall(r'^\+#: xfce4-settings-manager/xfce-settings-manager\.desktop\.in\n'
                               r'\+msgid "([^"]*)"\n\+msgstr "([^"]*)"$', patch, re.MULTILINE))
        for key in ("Name", "Comment", "Keywords"):
            with self.subTest(key):
                self.assertIn(entry[key], ours)
                self.assertEqual(ours[entry[key]], entry[f"{key}[vi]"])


if __name__ == "__main__":
    unittest.main()
