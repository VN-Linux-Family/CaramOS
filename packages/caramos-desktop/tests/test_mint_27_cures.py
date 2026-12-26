"""What a person met on CaramOS 2.0 and 1.7.0 did not have, in the files of the packages for resolute: what the use of
both editions of 2.0 found."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import types
import unittest
import unittest.mock
import xml.etree.ElementTree
from pathlib import Path

import harness
from fakepkg import PACKAGE_DIR, composed_deb, make_deb
from harness import FakeRoot
from realfiles import PRISTINE_27, apply_patch

sys.path.insert(0, str(PACKAGE_DIR / "tools"))
import series  # noqa: E402


def lines(binary: str, kind: str) -> list[str]:
    """The lines of every <NN>-<area>.<kind> of debian/<binary>.d/ in a build for resolute."""
    found = series.entries(PACKAGE_DIR, f"debian/{binary}.d", "resolute")
    return [line.strip() for name, path in sorted(found.items()) if name.endswith(f".{kind}")
            for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]


def hidden(binary: str) -> dict[str, str]:
    """Target -> owner of the .hide lines."""
    return {line.split()[0]: line.split()[1] for line in lines(binary, "hide")}


class FirstLoginTests(unittest.TestCase):
    def test_no_network_notice_over_the_welcome_window(self) -> None:
        """nm-applet of Mint 27 says "You are now connected" at the first login, over the welcome window's button. The
        fragment that both series have (gschema/60-xfce.override) keeps it still, and nothing of resolute says it
        again: tools/join_schemas.py refuses that. Xfce only: on Cinnamon nm-applet stays there for passwords."""
        for name in ("noble", "resolute"):
            with self.subTest(series=name):
                joined = subprocess.run([sys.executable, "-I", str(PACKAGE_DIR / "tools/join_schemas.py"),
                                         str(PACKAGE_DIR / "gschema"), "/dev/stdout"], capture_output=True, text=True,
                                        check=True, env=dict(os.environ, CARAMOS_SERIES=name)).stdout
                self.assertIn("[org.gnome.nm-applet:XFCE]\nshow-applet=false\ndisable-connected-notifications=true\n",
                              joined)


class FirefoxFirstStartTests(unittest.TestCase):
    def test_no_tab_with_an_english_page(self) -> None:
        """At Firefox's first start Mozilla's privacy notice, an English page, opened in a tab behind the welcome page.
        With an empty address Firefox says it in its own bar, in the session's language."""
        name = "payload/caramos-settings-common/usr/lib/firefox/defaults/pref/caramos.js"
        text = (PACKAGE_DIR / "series/resolute" / name).read_text(encoding="utf-8")
        prefs = [line for line in text.splitlines() if line and not line.startswith("//")]
        self.assertEqual(['pref("datareporting.policy.firstRunURL", "");'], prefs)


class FixedWidthFontTests(unittest.TestCase):
    def test_the_fixed_width_font_has_the_letters_of_vietnamese(self) -> None:
        """Ubuntu 26.04 draws DejaVu Sans Mono, the default of Mint 27, with the hook of "ể", "ổ" and "ử" beside the letter
        (terminal, text editor). Noto Sans Mono comes first for "monospace", so its file stands before DejaVu's 57-."""
        name = "payload/caramos-settings-common/etc/fonts/conf.d/56-caramos-monospace.conf"
        self.assertFalse((PACKAGE_DIR / name).exists(), "1.x draws DejaVu right and keeps it")
        alias = xml.etree.ElementTree.parse(PACKAGE_DIR / "series/resolute" / name).getroot().find("alias")
        assert alias is not None
        self.assertEqual((alias.findtext("family"), alias.findtext("prefer/family")), ("monospace", "Noto Sans Mono"))
        self.assertIn("fonts-noto-mono", lines("caramos-settings-common", "recommends"))


def in_use(path: str) -> str:
    """A file of Mint 27 as a computer with CaramOS 2.0 has it."""
    item = next(item for item in PRISTINE_27 if item.path == path)
    if item.patch is None:
        return item.file.read_text(encoding="utf-8")
    content = apply_patch(item.patch_file, item.file.read_bytes())
    assert content is not None, item.patch_file
    return content.decode()


class SystemInformationTests(unittest.TestCase):
    """mintreport 1.6.10 draws CaramOS's symbolic logo, a disc with a star cut out, as one white disc on green; 1.7.0
    shows the coloured logo on grey. Two of its rows are English: Mint has no Vietnamese for them yet."""

    def test_the_logo_of_1_7_0(self) -> None:
        self.assertIn('<property name="icon-name">caramos</property>', in_use("/usr/share/linuxmint/mintreport/mintreport.ui"))
        self.assertIn("background-color: shade(@theme_bg_color, 0.96);", in_use("/usr/lib/linuxmint/mintreport/app.py"))

    def test_every_row_in_vietnamese(self) -> None:
        code = in_use("/usr/lib/linuxmint/mintreport/app.py")
        start = code.index("# CARAMOS_VIETNAMESE_START")
        block = code[start:code.index("# CARAMOS_VIETNAMESE_END")]
        for language, mint, wanted in (("vi_VN.UTF-8", {}, {"Storage": "Ổ cứng", "Desktop Environment": "Môi trường đồ họa",
                                                           "Memory": "Bộ nhớ"}),
                                       ("vi_VN.UTF-8", {"Storage": "Dung lượng"}, {"Storage": "Dung lượng"}),
                                       ("en_US.UTF-8", {}, {"Storage": "Storage"})):
            names = {"_": lambda text, mint=mint: {"Memory": "Bộ nhớ", **mint}.get(text, text),
                     "GLib": type("GLib", (), {"get_language_names": staticmethod(lambda language=language: [language])})}
            exec(block, names)
            with self.subTest(language=language, mint=mint):
                self.assertEqual({text: names["_"](text) for text in wanted}, wanted)


class ArchivesTests(unittest.TestCase):
    def test_one_archive_manager(self) -> None:
        """Mint 27's is Unfold. A computer from 1.x, or an image with nemo-fileroller, also has File Roller: two entries
        in the menu ("Trình nén tập tin" and "Archive Manager") and two "Compress" in Files' right-click menu."""
        self.assertEqual(hidden("caramos-settings-common"), {
            "/usr/share/applications/org.gnome.FileRoller.desktop": "file-roller",
            "/usr/lib/x86_64-linux-gnu/nemo/extensions-3.0/libnemo-fileroller.so": "nemo-fileroller",
        } | {path: owner for path, owner in hidden("caramos-settings-common").items() if "roller" not in path})
        self.assertNotIn("nemo-fileroller", lines("caramos-desktop-xfce", "recommends"))


class HiddenWhileTests(unittest.TestCase):
    """A program that CaramOS hides for another one is back when that one goes: else a person who removes Unfold, or a
    computer without polkit-gnome (it is only recommended), has no program for it at all."""

    CASES = (("caramos-settings-common", "70-archives.hide", "/usr/share/applications/org.gnome.FileRoller.desktop",
              "file-roller", "/usr/bin/unfold"),
             ("caramos-settings-common", "70-archives.hide",
              "/usr/lib/x86_64-linux-gnu/nemo/extensions-3.0/libnemo-fileroller.so", "nemo-fileroller", "/usr/bin/unfold"),
             ("caramos-settings-xfce", "30-password.hide", "/etc/xdg/autostart/xfce-polkit.desktop", "xfce-polkit",
              "/usr/lib/policykit-1-gnome/polkit-gnome-authentication-agent-1"))

    def test_hidden_only_while_the_other_one_is_there(self) -> None:
        for binary, area, path, owner, instead in self.CASES:
            with self.subTest(path), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                text = (PACKAGE_DIR / f"series/resolute/debian/{binary}.d/{area}").read_text(encoding="utf-8")
                ours = composed_deb(folder, "ours", areas={area: text})
                control = {"conffiles": f"{path}\n"} if path.startswith("/etc/") else {}
                hidden_one = make_deb(folder, owner, {path: "one\n"}, **control)
                newer = make_deb(folder, owner, {path: "two\n"}, version="2", **control)
                other = make_deb(folder, "other", {instead: "x\n"})
                root = FakeRoot(folder / "root")
                self.addCleanup(root.close)
                root.mint()
                there, away = root.base / path.lstrip("/"), root.base / f"{path.lstrip('/')}.distrib"
                root.install(hidden_one, ours)
                self.assertTrue(there.exists(), "nothing does its work: it stays")
                root.install(other)
                self.assertEqual((there.exists(), away.exists()), (False, True))
                root.install(newer)
                self.assertFalse(there.exists(), "after an update of its package")
                root.dpkg("--remove", "other")
                self.assertEqual((there.read_text(), away.exists()), ("two\n", False))
                root.install(other)
                self.assertFalse(there.exists())
                root.purge("ours")
                self.assertEqual((there.read_text(), away.exists()), ("two\n", False))
                self.assertEqual(root.diversions(), {})


class GtkForBothTests(unittest.TestCase):
    """Wine or Steam bring GTK 3 for i386, and Linux Mint 27 builds GTK 3 for amd64 alone: caramos-upgrade took Ubuntu's
    for both, and without a pin apt kept all of GTK 3 back on CaramOS 2 for ever."""

    PIN = "etc/apt/preferences.d/caramos-gtk3-i386.pref"
    LIBRARY = "/usr/lib/i386-linux-gnu/libgtk-3.so.0"

    def i386_deb(self, folder: Path) -> Path:
        deb = make_deb(folder, "libgtk-3-0t64", {self.LIBRARY: "gtk\n"})
        tree = folder / "gtk-i386"
        subprocess.run(["dpkg-deb", "-R", str(deb), str(tree)], check=True)
        control = tree / "DEBIAN/control"
        control.write_text(control.read_text(encoding="utf-8").replace("Architecture: all", "Architecture: i386"),
                           encoding="utf-8")
        built = folder / "libgtk-3-0t64_1_i386.deb"
        subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(tree), str(built)], check=True, capture_output=True)
        return built

    def test_the_pin_is_there_while_gtk_for_i386_is(self) -> None:
        areas = {name: (PACKAGE_DIR / "series/resolute/debian/caramos-settings-common.d" / name).read_text(encoding="utf-8")
                 for name in ("75-gtk3-i386.postinst", "75-gtk3-i386.postrm", "75-gtk3-i386.triggers")}
        # Synced before the rename: zeros in this file after a power cut would stop apt for good.
        self.assertIn('caramos_settle "$new" "$pin"', areas["75-gtk3-i386.postinst"])
        self.assertNotIn("mv ", areas["75-gtk3-i386.postinst"])
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ours = composed_deb(folder, "ours", areas=areas)
            gtk = self.i386_deb(folder)
            root = FakeRoot(folder / "root")
            self.addCleanup(root.close)
            root.mint()
            pin = root.base / self.PIN
            root.install(ours)
            self.assertFalse(pin.exists(), "a computer without programs for i386 keeps Mint's GTK 3")
            root.dpkg("--add-architecture", "i386")
            root.install(gtk)
            self.assertIn("Package: src:gtk+3.0\nPin: release o=Ubuntu\nPin-Priority: 701\n", pin.read_text(encoding="utf-8"))
            root.install(ours)
            self.assertTrue(pin.exists(), "a new version of ours keeps it")
            root.dpkg("--remove", "libgtk-3-0t64:i386")
            self.assertFalse(pin.exists(), "Wine and Steam are gone: Mint's GTK 3 again")
            root.install(gtk)
            self.assertTrue(pin.exists())
            root.purge("ours")
            self.assertFalse(pin.exists())
            self.assertEqual(sorted(path.name for path in (root.base / "etc/apt").iterdir() if path.is_file()), [])


class CoreutilsLinksTests(unittest.TestCase):
    """The installer made a file of its own of each of the 115 names of coreutils: 1.3 GB on every computer that has
    been installed with one of the first images of 2.0."""

    FOLDER = "usr/lib/cargo/bin/coreutils"

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        area = PACKAGE_DIR / "series/resolute/debian/caramos-settings-common.d"
        self.areas = {name: (area / name).read_text(encoding="utf-8")
                      for name in ("76-coreutils-links.postinst", "76-coreutils-links.triggers")}
        self.root = FakeRoot(self.folder / "root")
        self.addCleanup(self.root.close)
        self.root.mint()
        self.commands = self.root.base / self.FOLDER

    def coreutils(self, version: str) -> Path:
        return make_deb(self.folder, "rust-coreutils", {f"/{self.FOLDER}/{name}": f"program {version}\n" for name in ("cat", "ls", "sleep")},
                        version=version)

    def alone(self) -> None:
        """What the installer left: the same names, each with a file of its own, of the same time."""
        for path in self.commands.iterdir():
            content = path.read_bytes()
            path.unlink()
            path.write_bytes(content)
            path.chmod(0o644)
            os.utime(path, (1_700_000_000, 1_700_000_000))

    def inodes(self) -> int:
        self.assertEqual({path.name for path in self.commands.iterdir()}, {"cat", "ls", "sleep"})
        self.assertEqual(len({path.read_text() for path in self.commands.iterdir()}), 1)
        return len({path.stat().st_ino for path in self.commands.iterdir()})

    def test_the_names_are_one_file_again(self) -> None:
        self.root.install(composed_deb(self.folder, "ours", areas=self.areas))  # a computer without them: nothing to do
        self.root.install(self.coreutils("1"))
        self.alone()
        self.assertEqual(self.inodes(), 3)
        (self.commands / "ls.hardlink-temporary").write_text("a power cut came in between\n")
        self.root.install(composed_deb(self.folder, "ours", areas=self.areas, version="2"))
        self.assertEqual(self.inodes(), 1)
        self.root.install(self.coreutils("2"))  # an update: the trigger looks again
        self.assertEqual(self.inodes(), 1)
        self.assertEqual((self.commands / "ls").read_text(), "program 2\n")

    def test_it_never_fails_a_package(self) -> None:
        self.root.install(self.coreutils("1"))
        self.alone()
        tools = self.folder / "bin"
        tools.mkdir()
        (tools / "hardlink").write_text("#!/bin/sh\nexit 1\n")
        (tools / "hardlink").chmod(0o755)
        with unittest.mock.patch.object(harness, "PATH", f"{tools}:{harness.PATH}"):
            self.root.install(composed_deb(self.folder, "ours", areas=self.areas))
        self.assertEqual(self.inodes(), 3)


class TerminalTests(unittest.TestCase):
    def test_xfce_calls_the_terminal_as_cinnamon_does(self) -> None:
        """xfce4-terminal has no Vietnamese name of its own, so the Start menu took "Dòng lệnh" from xfce4-caramos-plugin,
        which 1.x shares; on 2.0 both editions say "Trình dòng lệnh", and the plugin leaves a name of its own alone."""
        entry = in_use("/usr/share/applications/xfce4-terminal.desktop")
        self.assertIn("\nName[vi]=Trình dòng lệnh\n", entry)
        self.assertNotRegex("\n".join(line for line in entry.splitlines() if "[vi]=" in line and "Keywords" not in line),
                            r"(?i)\bterminal\b")


class TaskbarTests(unittest.TestCase):
    # The window class each of Mint 27's new Python programs gives itself (the name of its script, not its id), as the
    # use of 2.0 Xfce saw them.
    CLASSES = {
        "/usr/share/applications/org.x.clockenstein.Calendar.desktop": "Calendar_app.py",
        "/usr/share/applications/org.x.clockenstein.Clocks.desktop": "Clocks_app.py",
        "/usr/share/applications/org.x.Xepub.desktop": "Main.py",
        "/usr/share/applications/mintsysadm-settings-user.desktop": "Settings_user.py",
    }

    def test_the_taskbar_of_xfce_finds_their_icons(self) -> None:
        """xfce4-docklike-plugin finds a window's entry by its class, then by the entry's id, name or command; without
        a match it draws application-x-executable, a blank sheet. StartupWMClass gives the match."""
        for path, window_class in self.CLASSES.items():
            with self.subTest(path=path):
                entry = in_use(path)
                self.assertEqual([line for line in entry.splitlines() if line.startswith("StartupWMClass=")],
                                 [f"StartupWMClass={window_class}"])

    def test_account_details_in_vietnamese(self) -> None:
        entry = in_use("/usr/share/applications/mintsysadm-settings-user.desktop")
        self.assertIn("\nName[vi]=Thông tin tài khoản\n", entry)


class PasswordWindowTests(unittest.TestCase):
    def test_xfce_asks_for_the_password_as_1_7_0_did(self) -> None:
        """Mint 27 Xfce asks with xfce-polkit, in English and without a margin; 1.7.0 asked with polkit-gnome, whose
        Vietnamese comes with language-pack-gnome-vi-base, as on 26.04. Only one agent may start."""
        self.assertIn("policykit-1-gnome", lines("caramos-desktop-xfce", "recommends"))
        self.assertEqual(hidden("caramos-settings-xfce").get("/etc/xdg/autostart/xfce-polkit.desktop"), "xfce-polkit")

    def test_cinnamon_keeps_its_own(self) -> None:
        self.assertNotIn("policykit-1-gnome", lines("caramos-desktop-cinnamon", "recommends"))


class VideoRendererTests(unittest.TestCase):
    """Mint 27's /etc/X11/Xsession.d/01mint (ubuntu-system-adjustments) sets GSK_RENDERER=ngl when the CPU draws OpenGL,
    and caramos-ota's 90caramos-gtk4-renderer leaves a value that is already set: on a computer without a graphics
    card driver an enlarged video got black lines and went almost black in full screen; 1.7.0 draws it with cairo."""

    MINT = "export GSK_RENDERER\nif [ -z \"$GSK_RENDERER\" ]; then GSK_RENDERER=ngl; fi\n"  # 01mint where eglinfo says llvmpipe

    def session(self, tmp: Path, before: str = "") -> str:
        """GSK_RENDERER after the files of Xsession.d ran in run-parts order, on a computer without a graphics card."""
        folder, cards = tmp / "Xsession.d", tmp / "drm"
        folder.mkdir()
        cards.mkdir()
        (folder / "01mint").write_text(self.MINT, encoding="utf-8")
        ours = (PACKAGE_DIR.parent / "caramos-ota/etc/X11/Xsession.d/90caramos-gtk4-renderer").read_text(encoding="utf-8")
        (folder / "90caramos-gtk4-renderer").write_text(ours.replace("/sys/class/drm", str(cards)), encoding="utf-8")
        for path in series.entries(PACKAGE_DIR, "payload/caramos-settings-common/etc/X11/Xsession.d", "resolute").values():
            text = path.read_text(encoding="utf-8")
            if "GSK_RENDERER" not in text:  # the others of the package have nothing to do with it
                continue
            text = text.replace("/etc/X11/Xsession.d", str(folder))
            (folder / path.name).write_text(text, encoding="utf-8")
        script = before + "".join(f". '{path}'\n" for path in sorted(folder.iterdir())) + 'printf %s "$GSK_RENDERER"'
        env = {key: value for key, value in os.environ.items() if not key.startswith(("GSK_", "CARAMOS_GSK"))}
        return subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=True, env=env).stdout

    def test_cairo_comes_before_mint_s_choice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.session(Path(tmp)), "cairo")

    def test_a_value_set_before_stays(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.session(Path(tmp), "GSK_RENDERER=gl; export GSK_RENDERER\n"), "gl")


class _Stub(types.ModuleType):
    """A module of stand-ins: a capitalised name is a class, anything else does nothing."""

    def __getattr__(self, name: str):
        if name.startswith("__"):
            raise AttributeError(name)
        value = type(name, (), {"__init__": lambda self, *a, **k: None}) if name[:1].isupper() else (lambda *a, **k: (lambda f: f) if not a else a[0])
        setattr(self, name, value)
        return value


class NewAccountTests(unittest.TestCase):
    """Mint 27's users page (mintsysadm) made a new account without a password unless its home was encrypted, and said
    nothing: anybody then got in from the login screen (tester of m20-use-c, picture new-user-no-password-20)."""

    def page(self, language: str) -> types.ModuleType:
        stubs = {name: _Stub(name) for name in ("gi", "gi.repository", "xapp", "xapp.SettingsWidgets", "xapp.threading",
                                                 "xapp.util", "common", "common.user", "common.widgets")}
        stubs["xapp.util"].l10n = lambda domain: (lambda text: text)
        for name, stub in stubs.items():  # import a.b binds a, and reads b from it
            if "." in name:
                parent, _, child = name.rpartition(".")
                setattr(stubs[parent], child, stub)
        modes = types.SimpleNamespace(REGULAR="REGULAR", NONE="NONE")
        stubs["gi.repository"].AccountsService = types.SimpleNamespace(
            UserPasswordMode=modes, UserAccountType=types.SimpleNamespace(ADMINISTRATOR="admin", STANDARD="standard"),
            UserManager=types.SimpleNamespace(get_default=lambda: None))
        stubs["gi.repository"].Gtk, stubs["gi.repository"].Gdk = _Stub("Gtk"), _Stub("Gdk")
        stubs["gi.repository"].GLib = types.SimpleNamespace(
            get_language_names=lambda: [*os.environ.get("LANGUAGE", "").split(":"), "C"])
        stubs["gi.repository"].Gtk.ResponseType = types.SimpleNamespace(OK="ok", CANCEL="cancel", NONE="none")
        module = types.ModuleType("page_users")
        saved = {name: sys.modules.get(name) for name in stubs}
        sys.modules.update(stubs)
        old = os.environ.get("LANGUAGE")
        os.environ["LANGUAGE"] = language
        try:
            exec(compile(in_use("/usr/lib/linuxmint/mintsysadm/page_users.py"), "page_users.py", "exec"), module.__dict__)
        finally:
            for name, value in saved.items():
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value
            if old is None:
                os.environ.pop("LANGUAGE", None)
            else:
                os.environ["LANGUAGE"] = old
        return module

    def add(self, encrypted: bool) -> list[tuple]:
        """What the page asks of AccountsService when "Add" is pressed in its form."""
        page, done = self.page("en"), []

        class Entry:
            def __init__(self, text): self.text = text
            def get_text(self): return self.text

        class Switch:
            def __init__(self, on): self.on = on
            def get_active(self): return self.on

        class Form:
            def __init__(self, parent):
                self.administrator_switch, self.encrypt_home_switch = Switch(False), Switch(encrypted)
                self.realname_entry, self.username_entry = Entry("An"), Entry("an")
                self.password_entry = Entry("xin-chao-123")
            def run(self): return "ok"
            def destroy(self): pass

        class User:
            def set_password(self, password, hint): done.append(("password", password))
            def set_password_mode(self, mode): done.append(("mode", mode))
            def get_uid(self): return 1001

        class Accounts:
            def create_user(self, *args): done.append(("create",) + args); return User()

        page.NewUserDialog = Form
        widget = object.__new__(page.UsersWidget)
        widget.window, widget.accountService, widget.load_users = None, Accounts(), lambda: None
        with unittest.mock.patch.object(page.subprocess, "Popen"), unittest.mock.patch.object(page.subprocess, "call"):
            widget.on_user_addition(None)
        return done

    def test_every_new_account_has_its_password(self) -> None:
        for encrypted in (False, True):
            with self.subTest(encrypted=encrypted):
                done = self.add(encrypted)
                self.assertIn(("password", "xin-chao-123"), done)
                self.assertIn(("mode", "REGULAR"), done)
                self.assertNotIn(("mode", "NONE"), done)

    def test_the_form_says_it_in_vietnamese(self) -> None:
        page = self.page("vi_VN:vi")
        with unittest.mock.patch.dict(os.environ, {"LANGUAGE": "vi_VN:vi"}):
            self.assertEqual(page._("Password"), "Mật khẩu")
            self.assertTrue(page._("The new account signs in with this password. Write it down and give it to the person "
                                   "who will use it; they can change it later.").startswith("Tài khoản mới đăng nhập"))
        with unittest.mock.patch.dict(os.environ, {"LANGUAGE": "en_US:en"}):
            self.assertEqual(page._("Password"), "Password")


class MovedLinesTests(unittest.TestCase):
    """An update of Mint's program moves its lines. A patch then fits where its lines went, or not at all and Mint's
    file stays. An added block without a line around it lands on the old line number: with ten more lines above it, the
    password was asked for in the form and never set, or the page did not start."""

    PATHS = ("/usr/lib/linuxmint/mintsysadm/page_users.py", "/usr/lib/linuxmint/mintreport/app.py")

    def test_the_patch_follows_or_stays_away(self) -> None:
        for path in self.PATHS:
            item = next(item for item in PRISTINE_27 if item.path == path)
            old = item.file.read_text(encoding="utf-8").splitlines(keepends=True)
            wanted = [line for line in in_use(path).splitlines(keepends=True)]
            # Between two top-level lines, where a comment changes nothing.
            places = [number for number, line in enumerate(old) if line.startswith(("import ", "class ", "def ", "_ = "))]
            for number in places:
                moved = "".join(old[:number] + ["# moved\n"] * 10 + old[number:])
                with self.subTest(path=path, line=number + 1):
                    result = apply_patch(item.patch_file, moved.encode())
                    if result is not None:
                        self.assertEqual([line for line in result.decode().splitlines(keepends=True) if line != "# moved\n"],
                                         wanted)


if __name__ == "__main__":
    unittest.main()
