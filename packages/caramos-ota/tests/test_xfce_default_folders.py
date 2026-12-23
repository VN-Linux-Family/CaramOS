"""CaramOS's Xfce defaults (the panels, the dock's pins, the menu's favourites) are in two folders since 1.7.0:
/etc/xdg/caramos-xfce, where 1.x wrote them, and /usr/share/caramos/xfce of the package caramos-settings-xfce. A session
reads the first one first where it exists (/etc/X11/Xsession.d/62caramos-xfce-defaults).

Two programs of this package do not leave that to the session: CaramOS Looks (customize/xfce.py) and Settings >
"Restore CaramOS Look" start the panel again, also from a terminal or over ssh, and CaramOS Looks reads the dock's
defaults itself. Here they do it on the three kinds of computers there are:

- 1.x: everything is in the first folder, there is no second one;
- converted from 1.x: the package has everything, the first folder what the administrator of the computer changed (here
  the dock's pins) and caramos-ota's order of the menu;
- new: the package has everything, the first folder only caramos-ota's order of the menu.
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_customize_packaging import vendored
from test_xfce_restore_look import load_script

REPO = Path(__file__).resolve().parents[3]
OLD, NEW = "/etc/xdg/caramos-xfce", "/usr/share/caramos/xfce"
MINT = "/etc/xdg/xdg-xfce:/etc/xdg"  # what 60x11-common_xdg_path sets before CaramOS's snippets
SNIPPET_1X = REPO / "config/includes.chroot.xfce/etc/X11/Xsession.d/61caramos-xfce"
PAYLOAD = REPO / "packages/caramos-desktop/payload/caramos-settings-xfce"
SNIPPET = PAYLOAD / "etc/X11/Xsession.d/62caramos-xfce-defaults"
DOCK = "xfce4/panel/docklike.rc"
MENU = "menus/applications-merged/caramos-order.menu"

# What is in the two folders: file -> the dock's pins it has ("" for the menu's order).
COMPUTERS: dict[str, tuple[dict[str, str], dict[str, str]]] = {
    "1.x": ({DOCK: "from-1x;", MENU: ""}, {}),
    "converted": ({DOCK: "edited;", MENU: ""}, {DOCK: "package;"}),
    "new": ({MENU: ""}, {DOCK: "package;"}),
}
PINS = {"1.x": "from-1x;", "converted": "edited;", "new": "package;"}


class DefaultFoldersTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="caramos-xfce-folders-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.looks, self.restore = vendored("xfce"), load_script()

    def computer(self, kind: str) -> tuple[Path, Path]:
        """The two folders of such a computer; both programs look at them until the test ends."""
        folders = []
        for path, files in zip((OLD, NEW), COMPUTERS[kind], strict=True):
            folder = self.root / kind / path.lstrip("/")
            folders.append(folder)
            for name, pins in files.items():
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_text(f"[user]\npinned={pins}\niconSize=32\n" if pins else "<Menu/>\n")
        for module in (self.looks, self.restore):
            patcher = mock.patch.object(module, "CARAMOS_XDG", tuple(str(folder) for folder in folders))
            patcher.start()
            self.addCleanup(patcher.stop)
        # An account that never touched its dock has no file of its own.
        patcher = mock.patch.object(self.looks, "DOCKLIKE", self.root / kind / "home/docklike-2.rc")
        patcher.start()
        self.addCleanup(patcher.stop)
        return folders[0], folders[1]

    def ordered(self, kind: str, rest: str = MINT) -> str:
        """XDG_CONFIG_DIRS as a session on this computer has it."""
        old, new = self.computer(kind)
        return ":".join([*(str(folder) for folder in (old, new) if folder.is_dir()), rest])

    def test_the_folders_of_a_real_computer(self) -> None:
        self.assertEqual((OLD, NEW), self.looks.CARAMOS_XDG)
        self.assertEqual((OLD, NEW), self.restore.CARAMOS_XDG)

    def test_the_dock_gets_the_defaults_of_the_first_folder_that_has_them(self) -> None:
        engine = vendored("engine")
        apps = self.root / "applications"
        apps.mkdir()
        for name in PINS.values():
            (apps / f"{name.rstrip(';')}.desktop").write_text("[Desktop Entry]\n")
        for kind, pins in PINS.items():
            with self.subTest(computer=kind):
                self.computer(kind)
                self.assertEqual(pins, self.looks.docklike_values(None).get("pinned"))
                self.assertEqual("32", self.looks.docklike_values(None).get("iconSize"))
                # With "Hiện tên cửa sổ" the pins are small icons beside the window list.
                with mock.patch.object(engine, "APP_DIRS", (apps,)):
                    self.assertEqual([str(apps / f"{pins.rstrip(';')}.desktop")], engine.xfce_quick(None))

    def test_no_defaults_at_all(self) -> None:
        self.computer("new")[1].joinpath(DOCK).unlink()
        self.assertEqual({}, self.looks.docklike_values(None))

    def test_the_panel_started_outside_a_session(self) -> None:
        """From a terminal without the session's environment, over ssh, by a service."""
        for kind in COMPUTERS:
            for program in ("looks", "restore"):
                module = getattr(self, program)
                with self.subTest(computer=kind, program=program):
                    expected = self.ordered(kind)
                    self.assertEqual(expected, module.panel_env({"XDG_CONFIG_DIRS": MINT})["XDG_CONFIG_DIRS"])
                    self.assertEqual({"LANG": "C.UTF-8", "XDG_CONFIG_DIRS": self.ordered(kind, "/etc/xdg")},
                                     module.panel_env({"LANG": "C.UTF-8"}))
                    self.assertEqual(self.ordered(kind, "/etc/xdg"),
                                     module.panel_env({"XDG_CONFIG_DIRS": ""})["XDG_CONFIG_DIRS"])

    def test_a_session_keeps_its_own_order(self) -> None:
        """Also with a folder of the administrator's in front."""
        for kind in COMPUTERS:
            for module in (self.looks, self.restore):
                with self.subTest(computer=kind, program=module.__name__):
                    ordered = self.ordered(kind)
                    for value in (ordered, f"/srv/lab/xdg:{ordered}"):
                        session = {"XDG_CONFIG_DIRS": value, "LANG": "vi_VN.UTF-8"}
                        self.assertEqual(session, module.panel_env(session))

    def test_a_session_from_before_the_package_came(self) -> None:
        """The person logged in on 1.x, and the packages came while the session was open."""
        old, new = self.computer("converted")
        for module in (self.looks, self.restore):
            with self.subTest(program=module.__name__):
                self.assertEqual(f"{old}:{new}:{MINT}",
                                 module.panel_env({"XDG_CONFIG_DIRS": f"{old}:{MINT}"})["XDG_CONFIG_DIRS"])

    def test_nothing_is_set_on_a_system_without_them(self) -> None:
        missing = (str(self.root / "gone"), str(self.root / "gone too"))
        for module in (self.looks, self.restore):
            with self.subTest(program=module.__name__), mock.patch.object(module, "CARAMOS_XDG", missing):
                self.assertEqual({"LANG": "C.UTF-8"}, module.panel_env({"LANG": "C.UTF-8"}))
                self.assertEqual({"XDG_CONFIG_DIRS": MINT}, module.panel_env({"XDG_CONFIG_DIRS": MINT}))

    def test_the_panel_really_gets_it(self) -> None:
        for kind in COMPUTERS:
            with self.subTest(computer=kind), mock.patch.dict("os.environ", {"XDG_CONFIG_DIRS": MINT}):
                expected = self.ordered(kind)
                with mock.patch.object(self.looks.subprocess, "Popen") as started, \
                        mock.patch.object(self.looks, "panel_above_soon"):
                    self.looks.start_panel()
                self.assertEqual(expected, started.call_args.kwargs["env"]["XDG_CONFIG_DIRS"])
                spawned = []
                quiet = subprocess.CompletedProcess([], 1, "", "")
                self.restore.restore(self.root / "home", run=lambda *_args, **_kwargs: quiet,
                                     spawn=lambda command, **options: spawned.append(options), sleep=lambda _: None)
                self.assertEqual([expected], [options["env"]["XDG_CONFIG_DIRS"] for options in spawned])

    def test_the_same_order_as_a_session_has(self) -> None:
        """The two snippets of the real session, on the same folders: who changes the order there changes it here."""
        if not (SNIPPET_1X.is_file() and SNIPPET.is_file()):
            self.skipTest("the source package has no config/ and no caramos-desktop")
        for kind in COMPUTERS:
            with self.subTest(computer=kind):
                old, new = self.computer(kind)
                # 1.x's snippet stays on a converted computer until the handover deletes it; a new one never had it.
                snippets = {"1.x": [SNIPPET_1X], "converted": [SNIPPET_1X, SNIPPET], "new": [SNIPPET]}[kind]
                script = "".join(path.read_text(encoding="utf-8") for path in snippets)
                self.assertIn(OLD, script)
                script = script.replace(OLD, str(old)).replace(NEW, str(new)) + 'printf %s "$XDG_CONFIG_DIRS"\n'
                session = subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=True,
                                         env={"DESKTOP_SESSION": "xfce", "XDG_CONFIG_DIRS": MINT}).stdout
                for module in (self.looks, self.restore):
                    self.assertEqual(session, module.panel_env({"XDG_CONFIG_DIRS": MINT})["XDG_CONFIG_DIRS"])

    def test_the_package_has_what_1x_had(self) -> None:
        """The names these programs and the panel look for are there in the package's folder too."""
        overlay = REPO / "config/includes.chroot.xfce" / OLD.lstrip("/")
        if not (overlay.is_dir() and PAYLOAD.is_dir()):
            self.skipTest("the source package has no config/ and no caramos-desktop")
        for name in (DOCK, "xfce4/panel/default.xml", "xfce4/panel/whiskermenu-1.rc",
                     "xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"):
            with self.subTest(file=name):
                self.assertTrue((overlay / name).is_file())
                self.assertTrue((PAYLOAD / NEW.lstrip("/") / name).is_file())
        with mock.patch.object(self.looks, "CARAMOS_XDG", ("/nowhere", str(PAYLOAD / NEW.lstrip("/")))), \
                mock.patch.object(self.looks, "DOCKLIKE", self.root / "docklike-2.rc"):
            self.assertIn("firefox;", self.looks.docklike_values(None)["pinned"])


if __name__ == "__main__":
    unittest.main()
