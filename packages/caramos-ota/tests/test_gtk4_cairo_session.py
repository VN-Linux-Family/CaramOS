"""GTK 4 draws with cairo in the whole session on a computer without a graphics card driver.

/etc/X11/Xsession.d/90caramos-gtk4-renderer sets GSK_RENDERER=cairo there (the rule of caramos_ota/gtk_renderer.py);
caramos_ota/opengl_apps.py gives Flathub's video players GTK's own renderer back; caramos_ota/gl_off.py keeps OpenGL
out of the memory of CaramOS's own GTK 4 windows while GTK opens the display.
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import os
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from caramos_ota import gl_off, gtk_renderer, opengl_apps, session_env

ROOT = Path(__file__).resolve().parents[1]
SNIPPET = ROOT / "etc/X11/Xsession.d/90caramos-gtk4-renderer"
SHARE = ROOT / "usr/share/caramos-ota"
LIB = ROOT / "usr/lib/python3/dist-packages"


def sourced(drm: Path, **environ: str) -> str:
    """GSK_RENDERER and CARAMOS_GSK_RENDERER as a program of the session sees them, after Xsession(5) sources the
    snippet with `set -e` and a fake /sys/class/drm; also the snippet's own variables that leaked."""

    text = SNIPPET.read_text(encoding="utf-8").replace("/sys/class/drm", str(drm))
    script = (f"{text}\n"
              'sh -c \'printf "%s|%s" "${GSK_RENDERER-unset}" "${CARAMOS_GSK_RENDERER-unset}"\'; '
              'printf "|%s" "${_caramos_gpu-}${_caramos_card-}${_caramos_driver-}"')
    return subprocess.run(["sh", "-ec", script], env={"PATH": "/usr/bin:/bin", **environ},
                          capture_output=True, text=True, check=True).stdout


def card(drm: Path, name: str, driver: str | None) -> None:
    """A card of sysfs: cardN/device/driver points to the driver's folder."""

    device = drm.parent / "devices" / name
    device.mkdir(parents=True)
    (drm / name).mkdir(parents=True, exist_ok=True)
    (drm / name / "device").symlink_to(device)
    if driver:
        target = drm.parent / "drivers" / driver
        target.mkdir(parents=True, exist_ok=True)
        (device / "driver").symlink_to(target)


class SessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.drm = Path(self.tmp.name) / "class/drm"
        self.drm.mkdir(parents=True)

    def test_no_graphics_card_driver_means_cairo_for_every_program(self) -> None:
        self.assertEqual("cairo|cairo|", sourced(self.drm))   # no card at all
        card(self.drm, "card0", "virtio-pci")                  # a VM's card, llvmpipe
        card(self.drm, "card1", None)
        self.assertEqual("cairo|cairo|", sourced(self.drm))

    def test_a_graphics_card_driver_keeps_gtk_s_choice(self) -> None:
        for driver in sorted(gtk_renderer.GPU_DRIVERS):
            with self.subTest(driver), tempfile.TemporaryDirectory() as tmp:
                drm = Path(tmp) / "class/drm"
                drm.mkdir(parents=True)
                card(drm, "card0", "simple-framebuffer")
                card(drm, "card1", driver)
                self.assertEqual("unset|unset|", sourced(drm))

    def test_outputs_of_a_card_are_not_cards(self) -> None:
        card(self.drm, "card0-HDMI-A-1", "i915")
        self.assertEqual("cairo|cairo|", sourced(self.drm))

    def test_the_drivers_are_gtk_renderer_s(self) -> None:
        line = re.search(r"\n\s*(i915[^)]*)\)", SNIPPET.read_text(encoding="utf-8")).group(1)
        self.assertEqual(gtk_renderer.GPU_DRIVERS, {name.strip() for name in line.split("|")})

    def test_a_value_set_before_stays(self) -> None:
        self.assertEqual("ngl|unset|", sourced(self.drm, GSK_RENDERER="ngl"))
        self.assertEqual("|unset|", sourced(self.drm, GSK_RENDERER=""))

    def test_no_picture_goes_through_a_dmabuf_where_cairo_draws(self) -> None:
        """GTK's cairo renderer keeps the file of every OpenGL frame it gets as a dmabuf: Celluloid was black after
        about 50 seconds, at the limit of 1024 files, and grew to 3.3 GB (GTK 4.22, 26/12)."""
        def dmabuf(**environ: str) -> str:
            text = SNIPPET.read_text(encoding="utf-8").replace("/sys/class/drm", str(self.drm))
            return subprocess.run(["sh", "-ec", text + "\nsh -c 'printf %s \"${GDK_DISABLE-unset}\"'"],
                                  env={"PATH": "/usr/bin:/bin", **environ}, capture_output=True, text=True,
                                  check=True).stdout

        self.assertEqual("dmabuf", dmabuf())
        self.assertEqual("vulkan,dmabuf", dmabuf(GDK_DISABLE="vulkan"))   # a person's own flags stay
        self.assertEqual("unset", dmabuf(GSK_RENDERER="ngl"))
        card(self.drm, "card0", "i915")
        self.assertEqual("unset", dmabuf())   # a graphics card with its driver: nothing changes

    def test_it_runs_before_the_session_variables_go_to_dbus(self) -> None:
        self.assertLess(SNIPPET.name, "95dbus_update-activation-env")

    def test_the_package_ships_it(self) -> None:
        self.assertIn("etc/X11/Xsession.d/90caramos-gtk4-renderer etc/X11/Xsession.d/\n",
                      (ROOT / "debian/install").read_text(encoding="utf-8"))


class OpenGLAppsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.overrides = Path(self.tmp.name)

    def test_what_flatpak_writes_counts_as_set(self) -> None:
        path = self.overrides / "app"
        self.assertFalse(opengl_apps.has_own_setting(path))
        # What `flatpak override --system --unset-env=GSK_RENDERER` wrote on the VM (Flatpak 1.14.6).
        path.write_text("[Environment]\nGSK_RENDERER=\n\n[Context]\nunset-environment=GSK_RENDERER;\n")
        self.assertTrue(opengl_apps.has_own_setting(path))
        path.write_text("[Environment]\nGSK_RENDERER=ngl\n")
        self.assertTrue(opengl_apps.has_own_setting(path))
        path.write_text("[Context]\nunset-environment=FOO;GSK_RENDERER;\n")
        self.assertTrue(opengl_apps.has_own_setting(path))
        path.write_text("[Context]\nshared=network;\n\n[Environment]\nFOO=1\n")
        self.assertFalse(opengl_apps.has_own_setting(path))
        path.write_bytes(b"\xff\xfe broken")
        self.assertTrue(opengl_apps.has_own_setting(path))   # not ours to rewrite

    def test_apply_writes_only_the_missing_ones(self) -> None:
        first = opengl_apps.FLATPAK_IDS[0]
        (self.overrides / first).write_text("[Environment]\nGSK_RENDERER=vulkan\n")
        run = mock.Mock(return_value=subprocess.CompletedProcess([], 0, "", ""))
        done = opengl_apps.apply(self.overrides, which=lambda name: "/usr/bin/flatpak", run=run)
        self.assertEqual(list(opengl_apps.FLATPAK_IDS[1:]), done)
        self.assertEqual(["flatpak", "override", "--system", "--unset-env=GSK_RENDERER", opengl_apps.FLATPAK_IDS[1]],
                         run.call_args_list[0].args[0])
        self.assertNotIn(first, [call.args[0][-1] for call in run.call_args_list])

    def test_without_flatpak_or_when_it_fails_nothing_breaks(self) -> None:
        run = mock.Mock()
        self.assertEqual([], opengl_apps.apply(self.overrides, which=lambda name: None, run=run))
        run.assert_not_called()
        failing = mock.Mock(side_effect=[OSError("gone")] + [subprocess.CompletedProcess([], 1, "", "no")] * 9)
        with mock.patch("sys.stderr"):
            self.assertEqual([], opengl_apps.apply(self.overrides, which=lambda name: "/usr/bin/flatpak", run=failing))

    def test_the_video_players_are_listed(self) -> None:
        self.assertIn("io.github.celluloid_player.Celluloid", opengl_apps.FLATPAK_IDS)
        self.assertIn("com.github.rafostar.Clapper", opengl_apps.FLATPAK_IDS)
        self.assertEqual(len(set(opengl_apps.FLATPAK_IDS)), len(opengl_apps.FLATPAK_IDS))

    def test_postinst_runs_it(self) -> None:
        postinst = (ROOT / "debian/postinst").read_text(encoding="utf-8")
        configure = postinst[postinst.index("configure)"):postinst.index(";;")]
        self.assertIn("python3 -IB -m caramos_ota.opengl_apps || true", configure)


class GLOffTests(unittest.TestCase):
    def test_only_with_cairo_and_only_while_gtk_opens(self) -> None:
        environ = {"GSK_RENDERER": "cairo"}
        with gl_off.while_gtk_opens(environ):
            self.assertEqual("gl-disable", environ["GDK_DEBUG"])
        self.assertNotIn("GDK_DEBUG", environ)
        environ = {}
        with gl_off.while_gtk_opens(environ):
            self.assertNotIn("GDK_DEBUG", environ)

    def test_the_user_s_flags_stay(self) -> None:
        environ = {"GSK_RENDERER": "cairo", "GDK_DEBUG": "events"}
        with gl_off.while_gtk_opens(environ):
            self.assertEqual("events,gl-disable", environ["GDK_DEBUG"])
        self.assertEqual("events", environ["GDK_DEBUG"])
        environ = {"GSK_RENDERER": "cairo", "GDK_DEBUG": "gl-disable"}
        with gl_off.while_gtk_opens(environ):
            self.assertEqual("gl-disable", environ["GDK_DEBUG"])
        self.assertEqual("gl-disable", environ["GDK_DEBUG"])

    def test_the_switch_of_gtk_4_22(self) -> None:
        for before, inside in ((None, "gl"), ("vulkan", "vulkan,gl"), ("gl,vulkan", "gl,vulkan")):
            with self.subTest(before):
                environ = {"GSK_RENDERER": "cairo"} | ({} if before is None else {"GDK_DISABLE": before})
                with gl_off.while_gtk_opens(environ):
                    self.assertEqual(inside, environ["GDK_DISABLE"])
                self.assertEqual(before, environ.get("GDK_DISABLE"))

    def test_restored_after_an_error(self) -> None:
        environ = {"GSK_RENDERER": "cairo"}
        with self.assertRaises(ImportError), gl_off.while_gtk_opens(environ):
            raise ImportError("no GTK")
        self.assertEqual({"GSK_RENDERER": "cairo"}, environ)

    def test_os_environ_by_default(self) -> None:
        with mock.patch.dict(os.environ, {"GSK_RENDERER": "cairo"}, clear=False):
            os.environ.pop("GDK_DEBUG", None)
            with gl_off.while_gtk_opens():
                self.assertEqual("gl-disable", os.environ["GDK_DEBUG"])
            self.assertNotIn("GDK_DEBUG", os.environ)

    def test_every_window_opens_gtk_inside_it(self) -> None:
        """The import that opens the display (Gtk, or Adw, which imports Gtk) is inside while_gtk_opens(), after the
        renderer was chosen."""

        programs = (
            (SHARE / "driver-check/caramos_driver_check/app.py", "def open_window()"),
            (SHARE / "driver-check/caramos_driver_check/help_app.py", "def main("),
            (SHARE / "lab/caramos_lab/app.py", "def open_window()"),
            (SHARE / "unicode/caramos_unicode/app.py", "def open_window("),
            (SHARE / "windows-transfer/caramos_transfer/app.py", "def open_window("),
            (LIB / "caramos_ota_notifier/ui.py", "def import_gtk("),
            (LIB / "caramos_ota/notices_window.py", "def show("),
        )
        for path, function in programs:
            with self.subTest(str(path.relative_to(ROOT))):
                source = path.read_text(encoding="utf-8")
                body = source[source.index(function):]
                end = re.search(r"\n(def |class )", body[1:])
                body = body[:end.start() + 1] if end else body
                opening = re.search(r"\n( *)from gi\.repository import [^\n]*\b(Gtk|Adw)\b", body)
                self.assertIsNotNone(opening)
                guard = body.index("with gl_off.while_gtk_opens():")
                self.assertLess(body.index("session_env.remember()"), body.index("gtk_renderer.apply()"))
                self.assertLess(body.index("gtk_renderer.apply()"), guard)
                self.assertLess(guard, opening.start())
                guard_indent = guard - body.rindex("\n", 0, guard) - 1
                self.assertGreater(len(opening.group(1)), guard_indent)

    def test_the_package_s_copy_matches_the_app_center_s_rule(self) -> None:
        source = (LIB / "caramos_ota/gl_off.py").read_text(encoding="utf-8")
        self.assertIn('"GDK_DEBUG": "gl-disable"', source)
        self.assertIn('environ.get("GSK_RENDERER") != "cairo"', source)


class CaramOSLooksTests(unittest.TestCase):
    """CaramOS Looks (customize.py and the first-login chooser, from caramos-looks) loads GTK 4 as it is imported:
    its command, usr/bin/caramos-customize, which every way in starts, picks the renderer first, as CaramOS's own
    programs do."""

    COMMAND = ROOT / "usr/bin/caramos-customize"

    def test_the_command_opens_gtk_inside_it(self) -> None:
        source = self.COMMAND.read_text(encoding="utf-8")
        guard = source.index("with gl_off.while_gtk_opens():")
        opening = re.search(r"\n( +)from customize import App\b", source)
        self.assertIsNotNone(opening, "the app is imported inside the guard")
        self.assertLess(source.index("session_env.remember()"), source.index("gtk_renderer.apply()"))
        self.assertLess(source.index("gtk_renderer.apply()"), guard)
        self.assertLess(guard, opening.start())

    def start(self, drivers: set[str], memory: int, **environ: str) -> dict[str, str | None]:
        """Runs the command, not as __main__, with a stand-in customize.py: what the app saw in the environment as it
        was imported, and what stays afterwards."""

        seen: dict[str, str | None] = {}

        class Loader(importlib.abc.Loader):
            def create_module(self, spec):  # noqa: ANN001, ANN201
                return None

            def exec_module(self, module) -> None:  # noqa: ANN001
                seen.update({name: os.environ.get(name) for name in ("GSK_RENDERER", "GDK_DEBUG")})
                module.App = object

        class Finder(importlib.abc.MetaPathFinder):
            def find_spec(self, name, path=None, target=None):  # noqa: ANN001, ANN201
                return importlib.machinery.ModuleSpec(name, Loader()) if name == "customize" else None

        finder = Finder()
        sys.meta_path.insert(0, finder)
        self.addCleanup(sys.meta_path.remove, finder)
        self.addCleanup(sys.modules.pop, "customize", None)
        self.addCleanup(setattr, sys, "path", list(sys.path))
        session_env.forget()
        self.addCleanup(session_env.forget)
        clean = {key: value for key, value in os.environ.items() if key not in ("GSK_RENDERER", "GDK_DEBUG")}
        with mock.patch.dict(os.environ, {**clean, **environ}, clear=True), \
                mock.patch.object(gtk_renderer, "gpu_drivers", return_value=drivers), \
                mock.patch.object(gtk_renderer, "memory_kib", return_value=memory), \
                mock.patch.object(session_env, "give_back_when_shown") as give_back:
            runpy.run_path(str(self.COMMAND), run_name="caramos_customize_test")
            seen["GDK_DEBUG afterwards"] = os.environ.get("GDK_DEBUG")
            seen["given back when shown"] = "yes" if give_back.called else "no"
        return seen

    def test_cairo_and_no_opengl_without_a_graphics_card_driver(self) -> None:
        seen = self.start(set(), 16 * 1024 * 1024)
        self.assertEqual("cairo", seen["GSK_RENDERER"])
        self.assertEqual("gl-disable", seen["GDK_DEBUG"])
        self.assertIsNone(seen["GDK_DEBUG afterwards"])
        self.assertEqual("yes", seen["given back when shown"], "the programs it starts get the session's renderer")

    def test_cairo_with_8_gb_of_memory_or_less(self) -> None:
        seen = self.start({"i915"}, 8 * 1024 * 1024)
        self.assertEqual(("cairo", "gl-disable"), (seen["GSK_RENDERER"], seen["GDK_DEBUG"]))

    def test_gtk_s_own_choice_with_a_graphics_card_and_much_memory(self) -> None:
        seen = self.start({"amdgpu"}, 16 * 1024 * 1024)
        self.assertEqual((None, None), (seen["GSK_RENDERER"], seen["GDK_DEBUG"]))

    def test_the_user_s_renderer_and_flags_stay(self) -> None:
        seen = self.start(set(), 2 * 1024 * 1024, GSK_RENDERER="ngl", GDK_DEBUG="misc")
        self.assertEqual(("ngl", "misc"), (seen["GSK_RENDERER"], seen["GDK_DEBUG"]))
        self.assertEqual("misc", seen["GDK_DEBUG afterwards"])


if __name__ == "__main__":
    unittest.main()
