"""What a person met on CaramOS 2.0 and 1.7.0 did not have, in the files of the packages for resolute
(plan-m27/use-xfce-report.md, use-cinnamon-report.md; plan-m27/cures-report.md has each finding)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fakepkg import PACKAGE_DIR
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
        """nm-applet of Mint 27 says "You are now connected" at the first login, over the welcome window's button;
        1.7.0 said nothing. Xfce only: Cinnamon tells it with its own applet, and nm-applet stays there for passwords.
        The fragment is joined into zz_caramos.gschema.override of the build for resolute only."""
        joined = subprocess.run([sys.executable, "-I", str(PACKAGE_DIR / "tools/join_schemas.py"), str(PACKAGE_DIR / "gschema"),
                                 "/dev/stdout"], capture_output=True, text=True, check=True,
                                env=dict(os.environ, CARAMOS_SERIES="resolute")).stdout
        self.assertIn("[org.gnome.nm-applet:XFCE]\ndisable-connected-notifications=true\n", joined)
        noble = subprocess.run([sys.executable, "-I", str(PACKAGE_DIR / "tools/join_schemas.py"), str(PACKAGE_DIR / "gschema"),
                                "/dev/stdout"], capture_output=True, text=True, check=True,
                               env=dict(os.environ, CARAMOS_SERIES="noble")).stdout
        self.assertNotIn("disable-connected-notifications", noble)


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
    # use of 2.0 Xfce saw them (plan-m27/use-xfce-kit/shots/n-apps.jsonl).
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


if __name__ == "__main__":
    unittest.main()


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
