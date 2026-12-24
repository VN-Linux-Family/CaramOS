"""CaramOS Looks ships with the OTA package: the build of caramos-looks in
/usr/share/caramos-ota/customize (tools/sync-customize.sh), its command, its menu entry and the applet its top bar
uses. Its icon sets, themes and wallpapers are not in the package: it downloads them from the caramos-looks release."""

from __future__ import annotations

import configparser
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree
from pathlib import Path

ROOT = Path(__file__).parents[1]
APP = ROOT / "usr/share/caramos-ota/customize"
MIGRATIONS = ROOT / "usr/lib/python3/dist-packages/caramos_ota_update/migrations"


def desktop_entry(path: Path) -> configparser.SectionProxy:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read(path, encoding="utf-8")
    return parser["Desktop Entry"]


# caramos-look-login and 97caramos-look-refresh ask for it: CaramOS's own Xfce is on the computer (test_xfce_beside.py).
CARAMOS_XFCE = "/usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"


def vendored(name: str):
    """A module of the shipped app, imported from usr/share (it reads no Cinnamon state on import), leaving no
    bytecode in the tree: dh_install would ship it."""
    sys.path.insert(0, str(APP))
    write, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        return __import__(name)
    finally:
        sys.dont_write_bytecode = write
        sys.path.remove(str(APP))


class CustomizePackagingTests(unittest.TestCase):
    def test_package_installs_every_part(self) -> None:
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        for line in (
            "usr/bin/caramos-customize usr/bin/",
            "usr/share/caramos-ota/customize usr/share/caramos-ota/",
            "usr/share/applications/caramos-customize.desktop usr/share/applications/",
            "usr/share/nemo/actions/caramos-customize.nemo_action usr/share/nemo/actions/",
            "usr/share/mime/packages/caramos-look.xml usr/share/mime/packages/",
            "etc/xdg/autostart/caramos-customize-first-run.desktop etc/xdg/autostart/",
            "etc/skel/.config/caramos/look/first-run etc/skel/.config/caramos/look/",
            # The top bar of the macOS and Unity looks shows the active app's name with it.
            "usr/share/caramos-ota/applets/caramos-appname@caramos usr/share/cinnamon/applets/",
        ):
            self.assertIn(line + "\n", install)
            self.assertTrue((ROOT / line.split()[0]).exists(), line)
        self.assertTrue((ROOT / "usr/bin/caramos-customize").stat().st_mode & 0o111)
        for name in ("customize.py", "engine.py", "apply.py", "download.py", "caramos-looks-release.gpg",
                     "presets/caramos.json", "extension/caramos-look@caramos/extension.js"):
            self.assertTrue((APP / name).is_file(), name)
        self.assertTrue((ROOT / "usr/share/caramos-ota/applets/caramos-appname@caramos/applet.js").is_file())

    def test_built_from_a_known_caramos_looks_commit(self) -> None:
        source = dict(line.split(" ", 1) for line in (APP / "SOURCE").read_text(encoding="utf-8").splitlines())
        self.assertEqual("https://github.com/VN-Linux-Family/caramos-looks", source["repository"])
        self.assertRegex(source["commit"], r"^[0-9a-f]{40}$")
        self.assertTrue(source["version"])

    def test_the_wallpapers_and_sets_stay_out_of_the_package(self) -> None:
        """Every OTA update carries the whole package: the look keeps only small pictures (the wallpapers, 4 MB,
        and the icon sets come from the release when a look needs them)."""
        files = [f for f in APP.rglob("*") if f.is_file()]
        # 2.1 MB at 18/12, 2.76 MB at 21/12 (Xfce made like Cinnamon: its Start menus, Control Center styles, lock
        # screen): code and modules, no picture over 300 kB.
        self.assertLess(sum(f.stat().st_size for f in files), 3_000_000)
        # engine.py passed 300 kB on 21/12 (302 kB): the limit is for pictures, code is counted in the total above.
        pictures = [f for f in files if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".svg", ".webp", ".gif"}]
        self.assertTrue(pictures)
        self.assertTrue(all(f.stat().st_size < 300_000 for f in pictures), "a big picture in the look")
        self.assertFalse(list(APP.rglob("__pycache__")))
        self.assertFalse((APP / "blur").exists())

    def test_a_new_account_gets_caramos_s_own_look_offline(self) -> None:
        """Since 1.6.0 a new account's first login puts on CaramOS's look in its dark half (firstrun.first_pick). Its
        window theme is in the package (usr/share/themes, from tools/sync-customize.sh), so that works on a fresh
        install with no network; marked "packaged", CaramOS Looks never downloads it again."""
        firstrun = (APP / "firstrun.py").read_text(encoding="utf-8")
        self.assertIn('return CLASSIC, "caramos", "dark"', firstrun)
        download, engine = vendored("download"), vendored("engine")
        mods = engine.load_modules()
        preset = engine.load_preset("caramos-dark")
        wanted = download.wanted_by_part(mods, engine.resolve(mods, preset["modules"], preset["variant"]))
        keys = sorted({k for ks in wanted.values() for k in ks})
        # Since caramos-looks #341 (21/12) the CaramOS look uses the Windows look's cursors.
        self.assertEqual(["icons/caramos-windows-cursors", "themes/caramos-dark", "themes/caramos-light"], keys)
        install = (ROOT / "debian/install").read_text(encoding="utf-8")
        parts = {"themes": ("index.theme", "gtk-3.0/gtk.css", "gtk-4.0/gtk.css", "cinnamon/cinnamon.css",
                            "xfwm4/themerc", "metacity-1/metacity-theme-2.xml", "CREDITS"),
                 "icons": ("index.theme", "cursors/left_ptr")}
        for key in keys:
            with self.subTest(set=key):
                kind = key.split("/", 1)[0]
                folder = ROOT / "usr/share" / key
                self.assertIn(f"usr/share/{key} usr/share/{kind}/\n", install)
                self.assertEqual(download.PACKAGED, (folder / download.MARK).read_text(encoding="utf-8").strip())
                for part in parts[kind]:
                    self.assertTrue((folder / part).exists(), part)
        self.assertEqual(download.SYSTEM_FOLDERS["themes"], Path("/usr/share/themes"))
        sync = (ROOT / "tools/sync-customize.sh").read_text(encoding="utf-8")
        self.assertIn('engine.load_preset("caramos-dark")', sync)
        self.assertIn("download.PACKAGED", sync)

    def test_the_packaged_themes_are_the_light_ones(self) -> None:
        """Without the rules for apps CaramOS does not ship (caramos-looks tools/packs.py, lean_gtk): a sync that forgets
        that step makes every GTK 3 app read 9,000 more lines (22/12/2026)."""

        for css in sorted((ROOT / "usr/share/themes").glob("caramos-*/gtk-3.0/*.css")):
            with self.subTest(css.parent.parent.name + "/" + css.name):
                self.assertNotIn(".gedit-search-slider", css.read_text(encoding="utf-8"))

    def test_command_loads_the_app_from_usr_share(self) -> None:
        text = (ROOT / "usr/bin/caramos-customize").read_text(encoding="utf-8")
        self.assertIn('sys.path.insert(0, "/usr/share/caramos-ota/customize")', text)
        self.assertIn("App().run(sys.argv)", text)  # GLib names the program (and the window class) after argv[0]

    def test_menu_entry(self) -> None:
        entry = desktop_entry(ROOT / "usr/share/applications/caramos-customize.desktop")
        self.assertEqual("caramos-customize %f", entry["Exec"])  # a saved look, double-clicked
        self.assertEqual("application/x-caramos-look;", entry["MimeType"])
        self.assertEqual("CaramOS Looks", entry["Name"])
        self.assertEqual("CaramOS Looks", entry["Name[vi]"])  # one name in both languages (owner 15/12)
        keywords = entry["Keywords"].split(";")
        for word in ("CaramOS Looks", "looks", "tùy biến"):  # "tùy biến", the old name, still finds it
            self.assertIn(word, keywords)
        self.assertEqual("caramos-customize", entry["StartupWMClass"])
        self.assertEqual("X-Cinnamon;XFCE;", entry["OnlyShowIn"])
        self.assertIn("DesktopSettings", entry["Categories"])
        self.assertIn("X-XFCE-PersonalSettings", entry["Categories"])  # Xfce's Settings, next to Appearance
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", str(ROOT / "usr/share/applications/caramos-customize.desktop")],
                           check=True)

    def test_a_saved_look_is_a_file_type_of_its_own(self) -> None:
        """CaramOS Looks saves looks as NAME.caramos-look (a zip); the file manager knows them by that ending."""
        import xml.etree.ElementTree as ET
        ns = {"m": "http://www.freedesktop.org/standards/shared-mime-info"}
        root = ET.parse(ROOT / "usr/share/mime/packages/caramos-look.xml").getroot()
        (kind,) = root.findall("m:mime-type", ns)
        self.assertEqual("application/x-caramos-look", kind.get("type"))
        self.assertEqual(["*.caramos-look"], [g.get("pattern") for g in kind.findall("m:glob", ns)])
        self.assertEqual("application/zip", kind.find("m:sub-class-of", ns).get("type"))
        customize = (APP / "customize.py").read_text(encoding="utf-8")
        self.assertIn('LOOK_FILE = ".caramos-look"', customize)
        self.assertIn("Gio.ApplicationFlags.HANDLES_OPEN", customize)

    def test_new_accounts_are_asked_once_at_their_first_login(self) -> None:
        """ "Bạn quen dùng máy nào?" (firstrun.py, design 7.5): the mark comes from /etc/skel, so accounts made before
        this update never see it; CaramOS Looks takes the mark away once the chooser closes."""
        engine = (APP / "engine.py").read_text(encoding="utf-8")
        self.assertIn('CONF = HOME / ".config/caramos/look"', engine)
        self.assertIn('FIRST_RUN = CONF / "first-run"', engine)
        self.assertTrue((ROOT / "etc/skel/.config/caramos/look/first-run").is_file())
        entry = desktop_entry(ROOT / "etc/xdg/autostart/caramos-customize-first-run.desktop")
        self.assertEqual("caramos-customize --first-run", entry["Exec"])
        self.assertEqual("X-Cinnamon;XFCE;", entry["OnlyShowIn"])
        self.assertTrue((APP / "previews/xfce/win-light.jpg").is_file())  # the Xfce edition's pictures
        self.assertEqual("true", entry["NoDisplay"])
        # Before the App Center's first-run window (8 s), which waits while this one is open.
        self.assertLess(int(entry["X-GNOME-Autostart-Delay"]), 8)
        self.assertIn('/ "caramos-look-first-run"', engine)
        customize = (APP / "customize.py").read_text(encoding="utf-8")
        self.assertIn('self.add_main_option("first-run"', customize)
        self.assertIn("if not engine.first_run_wanted():", customize)
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", str(ROOT / "etc/xdg/autostart/caramos-customize-first-run.desktop")],
                           check=True)

    def test_an_admin_sets_one_look_for_every_account(self) -> None:
        """CaramOS Looks' "Mọi tài khoản" (design 7.18): its root helper through pkexec, and the step at each login."""
        helper = ROOT / "usr/share/caramos-ota/look-system/caramos-look-system-helper"
        login = ROOT / "usr/share/caramos-ota/look-system/caramos-look-login"
        for f in (helper, login):
            self.assertTrue(f.stat().st_mode & 0o111, f)
        self.assertIn(f'SYSTEM_HELPER = pathlib.Path("/{helper.relative_to(ROOT)}")',
                      (APP / "customize.py").read_text(encoding="utf-8"))
        tree = ElementTree.parse(ROOT / "usr/share/polkit-1/actions/net.vietnamlinuxfamily.caramos-ota.policy")
        action = tree.find("action[@id='net.vietnamlinuxfamily.caramos-ota.look-system']")
        annotations = {a.get("key"): a.text for a in action.findall("annotate")}
        self.assertEqual(f"/{helper.relative_to(ROOT)}", annotations["org.freedesktop.policykit.exec.path"])
        self.assertEqual(("no", "no", "auth_admin_keep"), tuple(action.find(f"defaults/allow_{k}").text
                                                                 for k in ("any", "inactive", "active")))
        # Only set, clear and boot khe|still reach the engine as root; anything else stops before it is imported.
        for args in ([], ["login"], ["set", "--lock", "x"], ["clear", "--lock"], ["set", "/etc/shadow"], ["boot"],
                     ["boot", "bgrt"], ["boot", "khe", "--lock"], ["boot", "../../etc/shadow"]):
            done = subprocess.run([sys.executable, "-I", str(helper), *args], capture_output=True, text=True)
            self.assertEqual(2, done.returncode, args)
        engine = (APP / "engine.py").read_text(encoding="utf-8")
        self.assertIn('SYSTEM_LOOK = SYSTEM_DIR / "system.json"', engine)
        self.assertIn('SYSTEM_DIR = pathlib.Path("/etc/caramos/look")', engine)
        # Without a look for every account, a login costs one test of a file in the shell; Cinnamon only.
        script = login.read_text(encoding="utf-8")
        self.assertIn("*:X-Cinnamon:*) [ -e /etc/caramos/look/system.json ] && exec /usr/bin/python3 -I "
                      '"$look/engine.py" system login ;;', script)
        entry = desktop_entry(ROOT / "etc/xdg/autostart/caramos-look-login.desktop")
        self.assertEqual(f"/{login.relative_to(ROOT)}", entry["Exec"])
        self.assertEqual("X-Cinnamon;XFCE;", entry["OnlyShowIn"])
        install = (ROOT / "debian/install").read_text(encoding="utf-8").splitlines()
        self.assertIn("usr/share/caramos-ota/look-system usr/share/caramos-ota/", install)
        self.assertIn("etc/xdg/autostart/caramos-look-login.desktop etc/xdg/autostart/", install)
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", str(ROOT / "etc/xdg/autostart/caramos-look-login.desktop")],
                           check=True)

    def test_the_motion_level_fits_the_machine_at_login(self) -> None:
        """Hiệu ứng chuyển động (design 7.21): motion.py runs when the machine's mark changed, before the look for
        every account (which removes the mark of a new account that motion.py reads); other logins only compare."""
        login = ROOT / "usr/share/caramos-ota/look-system/caramos-look-login"
        script = login.read_text(encoding="utf-8")
        self.assertLess(script.index('"$look/motion.py" login'), script.index('"$look/engine.py" system login'))
        self.assertIn("\nlook=/usr/share/caramos-ota/customize\n", script)
        with tempfile.TemporaryDirectory() as home:
            copy = Path(home) / "login"
            # -B: python3 -I ignores PYTHONDONTWRITEBYTECODE, and motion.py's import of words.py would leave a
            # __pycache__ in the package's tree (test_the_wallpapers_and_sets_stay_out_of_the_package).
            copy.write_text(script.replace("look=/usr/share/caramos-ota/customize", f"look={APP}", 1)
                            .replace("/usr/bin/python3", f"{sys.executable} -B"), encoding="utf-8")
            env = {"HOME": home, "PATH": "/usr/bin:/bin", "XDG_CURRENT_DESKTOP": "", "PYTHONDONTWRITEBYTECODE": "1"}
            conf = Path(home) / ".config/caramos/look"

            def login_now() -> None:
                subprocess.run(["sh", str(copy)], env=env, check=True)

            login_now()
            mark = (conf / "motion-machine").read_text(encoding="utf-8")
            self.assertRegex(mark, r"^([a-z0-9_-]+ )*[0-9]+ [0-9]+ $")  # drivers, threads, memory in 256 MB
            self.assertEqual("auto", json.loads((conf / "motion.json").read_text(encoding="utf-8"))["choice"])
            (conf / "motion.json").unlink()
            login_now()  # the same machine: nothing runs
            self.assertFalse((conf / "motion.json").exists())
            (conf / "motion-machine").write_text("i915 2 16 ", encoding="utf-8")
            login_now()  # another machine: Tự động again
            self.assertTrue((conf / "motion.json").exists())
            self.assertEqual(mark, (conf / "motion-machine").read_text(encoding="utf-8"))

    def test_nothing_before_the_restart_of_a_converted_computer(self) -> None:
        """Seen on Mint 22.0: "CaramOS đã tắt hiệu ứng" at a login between the conversion and the restart."""
        script = (ROOT / "usr/share/caramos-ota/look-system/caramos-look-login").read_text(encoding="utf-8")
        for mark in ("/var/lib/caramos/converting", "/run/caramos-convert/converted"):
            with self.subTest(mark=mark), tempfile.TemporaryDirectory() as home:
                (Path(home) / "motion.py").write_text(f"open({str(Path(home) / 'ran')!r}, 'w')", encoding="utf-8")
                file = Path(home) / "mark"
                copy = Path(home) / "login"
                self.assertIn(f" {mark} ", script)
                copy.write_text(script.replace("look=/usr/share/caramos-ota/customize", f"look={home}", 1)
                                .replace(mark, str(file)).replace("/usr/bin/python3", sys.executable), encoding="utf-8")
                env = {"HOME": home, "PATH": "/usr/bin:/bin", "XDG_CURRENT_DESKTOP": ""}
                for there in (True, False):
                    file.touch() if there else file.unlink()
                    subprocess.run(["sh", str(copy)], env=env, check=True)
                    self.assertEqual(not there, (Path(home) / "ran").exists())

    def test_xfce_repairs_a_look_at_login(self) -> None:
        """On Xfce, session.py does what CaramOS Looks' extension does as Cinnamon starts (design 7.16), and only for an
        account with a look of CaramOS Looks or a change waiting for "Giữ"; the look for every account comes first."""
        script = (ROOT / "usr/share/caramos-ota/look-system/caramos-look-login").read_text(encoding="utf-8")
        self.assertTrue((APP / "session.py").is_file())
        with tempfile.TemporaryDirectory() as home:
            look = Path(home) / "look"
            look.mkdir()
            ran = Path(home) / "ran"
            (look / "session.py").write_text(f"open({str(ran)!r}, 'a').write('session\\n')\n", encoding="utf-8")
            (look / "engine.py").write_text(f"import sys; open({str(ran)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')"
                                            f"; sys.exit(1)\n", encoding="utf-8")  # a failure does not stop the rest
            (look / "motion.py").write_text("", encoding="utf-8")
            copy = Path(home) / "login"
            copy.write_text(script.replace("look=/usr/share/caramos-ota/customize", f"look={look}", 1)
                            .replace("/usr/bin/python3", sys.executable).replace(CARAMOS_XFCE, home), encoding="utf-8")
            conf = Path(home) / ".config/caramos/look"
            conf.mkdir(parents=True)

            def login(desktop: str) -> list[str]:
                ran.unlink(missing_ok=True)
                env = {"HOME": home, "PATH": "/usr/bin:/bin", "XDG_CURRENT_DESKTOP": desktop}
                subprocess.run(["sh", str(copy)], env=env, check=False)  # Cinnamon execs the engine: its exit code
                return ran.read_text(encoding="utf-8").split() if ran.exists() else []

            self.assertEqual([], login("XFCE"))  # never used CaramOS Looks
            (conf / "pending").write_text("", encoding="utf-8")
            self.assertEqual(["session"], login("XFCE"))
            (conf / "pending").unlink()
            (conf / "active.json").write_text("{}", encoding="utf-8")
            self.assertEqual(["session"], login("XFCE"))
            self.assertEqual([], login("X-Cinnamon"))  # Cinnamon's extension does it there
            system = Path(home) / "system.json"  # /etc/caramos/look/system.json: a look for every account (Mọi tài khoản)
            copy.write_text(copy.read_text(encoding="utf-8").replace("/etc/caramos/look/system.json", str(system)),
                            encoding="utf-8")
            system.write_text("{}", encoding="utf-8")
            self.assertEqual(["system", "login", "session"], login("XFCE"))
            self.assertEqual(["system", "login"], login("X-Cinnamon"))

    def test_a_weak_machine_is_the_same_for_caramos_looks_and_caramos(self) -> None:
        from caramos_ota import gtk_renderer

        motion = vendored("motion")
        self.assertEqual(gtk_renderer.GPU_DRIVERS, motion.GPU_DRIVERS)
        self.assertEqual(gtk_renderer.LOW_MEMORY_KIB, motion.LOW_MEMORY_KIB)

    def test_the_desktop_menu_opens_it(self) -> None:
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        parser.optionxform = str
        parser.read(ROOT / "usr/share/nemo/actions/caramos-customize.nemo_action", encoding="utf-8")
        action = parser["Nemo Action"]
        self.assertEqual("CaramOS Looks…", action["Name"])
        self.assertEqual("CaramOS Looks…", action["Name[vi]"])  # the owner's choice (15/12): the name, no verb
        self.assertEqual("caramos-customize", action["Exec"])
        # The desktop's own menu (right-click on nothing), not every folder's.
        self.assertEqual(("None", "any;", "desktop;"), (action["Selection"], action["Extensions"], action["Conditions"]))

    def test_control_center_opens_it_and_follows_the_look(self) -> None:
        applet = (ROOT / "usr/share/caramos-ota/applets/caramos-control-center@caramos/applet.js").read_text(
            encoding="utf-8")
        self.assertIn("customize: 'caramos-customize',", applet)
        self.assertIn("const LOOK_ENGINE = '/usr/share/caramos-ota/customize/engine.py';", applet)
        self.assertIn("'variant', wantDark ? 'dark' : 'light'", applet)
        # The Taskbar tile went away (owner 10/12): CaramOS Looks' tile has its place, and CaramOS Looks moves the apps.
        self.assertNotIn("taskbar.align", applet)
        self.assertIn("const LOOK_MODULES = '/usr/share/caramos-ota/customize/modules';", applet)
        self.assertTrue((APP / "presets").is_dir())
        # The engine has the command Control Center's dark mode runs, and CaramOS Looks' taskbars have the Centre/Left the
        # Taskbar tile used to give (ticket H-1181): the Windows bar and CaramOS's own islands.
        engine = (APP / "engine.py").read_text(encoding="utf-8")
        self.assertTrue("engine.py variant light|dark" in engine)
        self.assertTrue("engine.py set SLOT.KEY=VALUE" in engine)
        # "auto" accent under a look: the look's Control Center part names one of the Control Center's colours.
        accents = set(re.findall(r"\{ key: '([a-z]+)', color: '#[0-9a-f]{6}' \}", applet))
        self.assertIn("blue", accents)
        for part in sorted((APP / "modules/control-center").glob("*/module.json")):
            accent = json.loads(part.read_text(encoding="utf-8")).get("accent")
            self.assertIn(accent, accents | {None}, part.parent.name)
        self.assertIn("if (look && look.accent) return look.accent;", applet)
        for taskbar in ("bar", "islands"):
            module = json.loads((APP / f"modules/taskbar/{taskbar}/module.json").read_text(encoding="utf-8"))
            align = next(o for o in module["options"] if o["key"] == "align")
            self.assertEqual(["center", "left"], [c["value"] for c in align["choices"]], taskbar)

    def test_the_macos_control_center_still_fits_this_control_center(self) -> None:
        """The macOS look runs a patched copy of this package's Control Center (apply.cc_copy): every piece it
        replaces must be in the applet exactly once, or that look stops half applied. Change the Control Center,
        then update caramos-looks and sync it."""
        apply = vendored("apply")
        applet = (ROOT / "usr/share/caramos-ota/applets/caramos-control-center@caramos/applet.js").read_text(
            encoding="utf-8")
        for old, _new in apply.CC_APPLET:
            self.assertEqual(1, applet.count(old), old[:80])

    def test_the_today_tile_finds_the_lunar_calendar(self) -> None:
        """The Windows look's "Hôm nay" tile copies the lunar calendar that migration 20261120100200 puts into
        Cinnamon's clock, between these marks."""
        migration = (MIGRATIONS / "20261120100200_lunar_calendar/migration.py").read_text(encoding="utf-8")
        today = (APP / "apply.py").read_text(encoding="utf-8")
        for mark in ("// CARAMOS_LUNAR_START", "// CARAMOS_LUNAR_END"):
            self.assertIn(mark, migration)
            self.assertIn(mark, today)

    def test_the_engine_lists_its_looks(self) -> None:
        out = subprocess.run([sys.executable, "-I", "-B", str(APP / "engine.py"), "list"], capture_output=True, text=True,
                             check=True).stdout
        looks = {p["id"] for p in json.loads(out)["presets"]}
        self.assertTrue({"caramos", "win-light", "mac-light", "unity-light"} <= looks, looks)

    def test_the_release_key_is_the_caramos_looks_one(self) -> None:
        if not shutil.which("gpg"):
            self.skipTest("no gpg")
        # A home of its own: gpg makes ~/.gnupg first, and Launchpad builds with a HOME that does not exist.
        with tempfile.TemporaryDirectory() as home:
            shown = subprocess.run(["gpg", "--homedir", home, "--show-keys", "--with-colons",
                                    str(APP / "caramos-looks-release.gpg")], capture_output=True, text=True).stdout
        fpr = [line.split(":")[9] for line in shown.splitlines() if line.startswith("fpr")]
        self.assertEqual(["1DDC6F35C3303CA826E5CD7D4AC2F8D289108178"], fpr)

    def test_the_extension_is_installed_for_everyone(self) -> None:
        """Cinnamon loads the looks' stylesheet loader from its system folder; CaramOS Looks only switches it on (and copies
        it into the user's folder only when run from another tree)."""
        self.assertIn("usr/share/caramos-ota/customize/extension/caramos-look@caramos usr/share/cinnamon/extensions/\n",
                      (ROOT / "debian/install").read_text(encoding="utf-8"))
        self.assertEqual('EXT_SYS = pathlib.Path("/usr/share/cinnamon/extensions") / EXT_UUID',
                         re.search(r"^EXT_SYS = .*?(?=  #|$)", (APP / "engine.py").read_text(encoding="utf-8"),
                                   re.M).group(0))


    def test_dependencies(self) -> None:
        control = (ROOT / "debian/control").read_text(encoding="utf-8")
        depends = control.split("\nDepends:", 1)[1].split("\nRecommends:", 1)[0]
        # The window (GTK 4 + libadwaita), the pictures of the sets (GdkPixbuf), and gpgv for the signed release.
        for package in ("gir1.2-gtk-4.0", "gir1.2-adw-1", "gpgv"):
            self.assertRegex(depends, rf"(^|[\s,]){re.escape(package)}([\s,(]|$)")



class LookRefreshTests(unittest.TestCase):
    """After an update of Cinnamon's applets or of this package, the looks' patched applet copies (in the user's
    folder, where they shadow the system ones) are made again at the next login, before Cinnamon starts."""

    HOOK = ROOT / "etc/X11/Xsession.d/97caramos-look-refresh"
    MARK = "/var/lib/caramos-ota/look-sources-changed"
    ENGINE = "/usr/share/caramos-ota/customize/engine.py"

    def test_an_update_leaves_the_mark(self) -> None:
        postinst = (ROOT / "debian/postinst").read_text(encoding="utf-8")
        configure = postinst.split("    configure)", 1)[1].split("    triggered)", 1)[0]
        triggered = postinst.split("    triggered)", 1)[1].split("esac", 1)[0]
        for part in (configure, triggered):
            self.assertIn(f"touch {self.MARK} || true", part)
        # In the triggered part, after the CaramOS changes to Cinnamon's taskbar and calendar: the copies come from those.
        self.assertLess(triggered.index("cinnamon_patches"), triggered.index(self.MARK))
        triggers = (ROOT / "debian/triggers").read_text(encoding="utf-8")
        # Cinnamenu@json is caramos-settings-cinnamon's since 1.7.0: an update of that package brings a new Start menu.
        for applet in ("grouped-window-list@cinnamon.org", "calendar@cinnamon.org", "Cinnamenu@json"):
            self.assertIn(f"interest-noawait /usr/share/cinnamon/applets/{applet}\n", triggers)
        self.assertIn("etc/X11/Xsession.d/97caramos-look-refresh etc/X11/Xsession.d/\n",
                      (ROOT / "debian/install").read_text(encoding="utf-8"))
        self.assertEqual(self.ENGINE, str(Path("/usr/share/caramos-ota/customize/engine.py")))
        self.assertTrue('elif cmd == "refresh":' in (APP / "engine.py").read_text(encoding="utf-8"), "no refresh")

    def test_migrations_leave_the_mark(self) -> None:
        """Migrations patch the system Start menu and taskbar (the copies come from those)."""
        import tempfile
        from unittest import mock

        from caramos_ota_update import runner

        self.assertEqual(Path(self.MARK), runner.LOOK_SOURCES_CHANGED)
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(runner, "LOOK_SOURCES_CHANGED", Path(tmp) / "mark"):
                runner.look_sources_changed()
                self.assertTrue((Path(tmp) / "mark").exists())
            with mock.patch.object(runner, "LOOK_SOURCES_CHANGED", Path(tmp) / "missing" / "mark"):
                runner.look_sources_changed()  # never fails the update

    def test_the_refresh_comes_after_the_session_environment_reaches_d_bus(self) -> None:
        """Before Cinnamon starts (99x11-common_start) but after 95dbus_update-activation-env: an xfconfd that the
        refresh started earlier would lack XDG_CONFIG_DIRS, and Xfce's panel would drop its plugins."""
        order = int(self.HOOK.name[:2])
        self.assertGreater(order, 95)
        self.assertLess(order, 99)

    def login(self, home: Path, mark: Path, engine: Path) -> subprocess.CompletedProcess:
        hook = self.HOOK.read_text(encoding="utf-8")
        self.assertEqual(1, hook.count(self.MARK))
        self.assertEqual(1, hook.count(self.ENGINE))
        script = home.parent / "hook"
        script.write_text(hook.replace(self.MARK, str(mark)).replace(self.ENGINE, str(engine)), encoding="utf-8")
        return subprocess.run(["sh", "-c", 'set -e; . "$1"; echo "login goes on"', "sh", str(script)],
                              capture_output=True, text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})

    def refresh_with(self, wallpaper: str, start_menu: str = "launcher", had: tuple[str, ...] = ()) -> list[str]:
        """engine.py refresh for a person whose look put `wallpaper` on the desktop ("": it left the picture that was
        there, as "Xong" in the first-run window does), with a glass (the blurred wallpaper under the Start menu) of
        the pictures `had` -> the names of the pictures whose glass it asks wallimg for."""
        script = """
import json, pathlib, sys
sys.path.insert(0, sys.argv[1])
import engine, wallimg
walls = pathlib.Path.home() / "walls"
walls.mkdir()
for name in ("own.jpg", engine.OWN_DAY[0], engine.OWN_NIGHT):
    (walls / name).touch()
engine.OWN_WALLPAPER_DIRS = (str(walls),)
asked = []
wallimg.glass = lambda path: asked.append(pathlib.Path(path).name)
glasses = engine.BUILD / "wall"
glasses.mkdir(parents=True)
for name in json.loads(sys.argv[4]):
    (glasses / wallimg.glass_name(walls / name)).touch()
modules = engine.load_preset("caramos-dark")["modules"]
modules["start-menu"] = {"use": sys.argv[3]}
engine.ACTIVE.write_text(json.dumps({"schema": 1, "restore": False, "variant": "dark", "modules": modules,
                                     "set": {"wallpaper": (walls / sys.argv[2]).as_uri() if sys.argv[2] else None}}))
engine.refresh()
print(json.dumps(asked))
"""
        with tempfile.TemporaryDirectory() as home:
            out = subprocess.run([sys.executable, "-B", "-c", script, str(APP), wallpaper, start_menu,
                                  json.dumps(had)],
                                 capture_output=True, text=True,
                                 env={"HOME": home, "PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "TMPDIR": home,
                                      "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent",
                                      "XDG_CURRENT_DESKTOP": "X-Cinnamon"})
        self.assertEqual(0, out.returncode, out.stderr)
        return json.loads(out.stdout.splitlines()[-1])

    def test_the_start_menu_keeps_its_glass(self) -> None:
        """The launchers take no blurred copy older than the picture, and a package brings CaramOS's wallpapers with a
        new time: after the handover the Start menu was solid until the look was chosen again."""
        night, day = "02-indigo-night-2k.jpg", "03-sage-mist-2k.jpg"
        self.assertEqual([night, day], self.refresh_with(night), "both halves: the Control Center swaps them")
        self.assertEqual(["own.jpg"], self.refresh_with("own.jpg"))
        self.assertEqual([], self.refresh_with(night, "cinnamenu"), "no launcher, no glass")

    def test_the_glass_of_a_look_that_left_the_wallpaper(self) -> None:
        """"Xong" in the first-run window of 1.6.0 changes no wallpaper and notes none: the pictures of CaramOS that had
        a glass get it again (seen on a handed-over 1.6.0 computer), the others cost the login nothing."""
        night, day = "02-indigo-night-2k.jpg", "03-sage-mist-2k.jpg"
        self.assertEqual([night, day], sorted(self.refresh_with("", had=(night, day))))
        self.assertEqual([night], self.refresh_with("", had=(night,)))
        self.assertEqual([], self.refresh_with(""))
        self.assertEqual([], self.refresh_with("", "cinnamenu", had=(night, day)), "no launcher, no glass")

    def test_new_wallpapers_leave_the_mark(self) -> None:
        """caramos-branding can be upgraded after caramos-ota, and a login may come between the two."""
        triggers = (ROOT / "debian/triggers").read_text(encoding="utf-8")
        self.assertIn("interest-noawait /usr/share/backgrounds/CaramOS\n", triggers)

    def test_the_login_refreshes_only_after_an_update(self) -> None:
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            home, mark = Path(tmp) / "home", Path(tmp) / "mark"
            engine = Path(tmp) / "engine.py"
            ran = Path(tmp) / "ran"
            engine.write_text(f"import pathlib, sys\npathlib.Path({str(ran)!r}).write_text(' '.join(sys.argv[1:]))\n")
            refreshed = home / ".local/share/caramos/look/refreshed"
            active = home / ".config/caramos/look/active.json"

            def login() -> bool:
                ran.unlink(missing_ok=True)
                out = self.login(home, mark, engine)
                self.assertEqual("login goes on", out.stdout.strip(), out.stderr)
                return ran.exists()

            home.mkdir()
            mark.touch()
            self.assertFalse(login(), "nobody here uses a look")
            active.parent.mkdir(parents=True)
            active.write_text("{}")
            self.assertTrue(login(), "a look, never refreshed")
            self.assertEqual("refresh", ran.read_text())
            refreshed.parent.mkdir(parents=True)
            refreshed.touch()
            os.utime(mark, (1_000_000, 1_000_000))
            self.assertFalse(login(), "made after the last update")
            os.utime(mark, None)
            os.utime(refreshed, (1_000_000, 1_000_000))
            self.assertTrue(login(), "an update since")
            mark.unlink()
            self.assertFalse(login(), "no update ever")

    def test_a_failing_refresh_does_not_stop_the_login(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            home, mark, engine = Path(tmp) / "home", Path(tmp) / "mark", Path(tmp) / "engine.py"
            (home / ".config/caramos/look").mkdir(parents=True)
            (home / ".config/caramos/look/active.json").write_text("{}")
            mark.touch()
            engine.write_text("raise SystemExit(3)\n")
            self.assertEqual("login goes on", self.login(home, mark, engine).stdout.strip())



class LookFirstLoginTests(unittest.TestCase):
    """A new account's first session opens in CaramOS's look: CaramOS Looks sets it before Cinnamon or xfce4-panel
    start (engine.py first-login), offline, instead of the classic desktop changing a few seconds in (VM, 16/12)."""

    HOOK = ROOT / "etc/X11/Xsession.d/97caramos-look-first-login"
    ENGINE = "/usr/share/caramos-ota/customize/engine.py"
    THEME = "/usr/bin/caramos-theme-apply"

    def test_it_is_packaged_and_runs_before_the_desktop(self) -> None:
        self.assertIn("etc/X11/Xsession.d/97caramos-look-first-login etc/X11/Xsession.d/\n",
                      (ROOT / "debian/install").read_text(encoding="utf-8"))
        self.assertTrue('elif cmd == "first-login":' in (APP / "engine.py").read_text(encoding="utf-8"))
        # After 95dbus_update-activation-env (xfconfd gets the session's XDG_CONFIG_DIRS), before the desktop
        # (99x11-common_start), and before the refresh, which the look just made needless.
        self.assertGreater(int(self.HOOK.name[:2]), 95)
        self.assertLess(int(self.HOOK.name[:2]), 99)
        self.assertLess(self.HOOK.name, LookRefreshTests.HOOK.name)

    def login(self, home: Path, engine: Path, theme: Path, desktop: str, session: str = "") -> subprocess.CompletedProcess:
        hook = self.HOOK.read_text(encoding="utf-8")
        self.assertEqual(2, hook.count(self.ENGINE))
        self.assertEqual(2, hook.count(self.THEME))
        script = home.parent / "hook"
        script.write_text(hook.replace(self.ENGINE, str(engine)).replace(self.THEME, str(theme)), encoding="utf-8")
        return subprocess.run(["sh", "-c", 'set -e; . "$1"; echo "login goes on"', "sh", str(script)],
                              capture_output=True, text=True,
                              env={"HOME": str(home), "PATH": "/usr/bin:/bin", "XDG_CURRENT_DESKTOP": desktop,
                                   "DESKTOP_SESSION": session})

    def test_only_a_new_accounts_first_login_and_classic_settings_first(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            home, ran = Path(tmp) / "home", Path(tmp) / "ran"
            engine, theme = Path(tmp) / "engine.py", Path(tmp) / "theme-apply"
            engine.write_text(f"import os, sys\nwith open({str(ran)!r}, 'a') as f: "
                              f"f.write(' '.join(sys.argv[1:]) + '@' + os.environ['XDG_CURRENT_DESKTOP'] + '\\n')\n")
            theme.write_text(f"#!/bin/sh\necho theme >> {ran}\n")
            theme.chmod(0o755)
            look = home / ".config/caramos/look"

            def login(desktop: str, session: str = "") -> list:
                ran.unlink(missing_ok=True)
                out = self.login(home, engine, theme, desktop, session)
                self.assertEqual("login goes on", out.stdout.strip(), out.stderr)
                return ran.read_text().split() if ran.exists() else []

            home.mkdir()
            self.assertEqual([], login("X-Cinnamon"), "an account from before CaramOS Looks")
            look.mkdir(parents=True)
            (look / "first-run").write_text("# a new account\n")
            self.assertEqual(["theme", "first-login@X-Cinnamon"], login("X-Cinnamon"))
            # LightDM leaves XDG_CURRENT_DESKTOP unset for Cinnamon at this point (VM, 16/12): the session's name.
            self.assertEqual(["theme", "first-login@X-Cinnamon"], login("", "cinnamon"))
            self.assertEqual(["first-login@XFCE"], login("XFCE"), "Xfce has its classic settings in /etc/xdg")
            self.assertEqual(["first-login@XFCE"], login("", "xfce"))
            (look / "active.json").write_text("{}")
            self.assertEqual([], login("X-Cinnamon"), "a look in use already")
            (look / "active.json").unlink()
            engine.write_text("raise SystemExit(3)\n")
            self.assertEqual(["theme"], login("X-Cinnamon"), "a failing look does not stop the login")


if __name__ == "__main__":
    unittest.main()
