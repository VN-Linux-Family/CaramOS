"""How the ISO is made from the packages (TC-ISO-01, TC-ISO-06): what config/ still has, the four hooks, and the order of
the build's steps.

No test needs root or the network. The scripts run in bash as build.sh sources them, with shell functions in place of
chroot, mount and the package builds.
"""

from __future__ import annotations

import ast
import contextlib
import fnmatch
import hashlib
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import textwrap
import types
import unicodedata
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

import iso_image

from .support import require_tools
from .test_mint_iso import REPO, ScriptTests

HOOKS = REPO / "config/hooks/live"
# The installer of Linux Mint 22.3 (package ubiquity 24.04.3+mint19, GPL-2+, copyright beside them): both editions have the
# same files.
UBIQUITY = Path(__file__).resolve().parent / "data/ubiquity-22.3"


# What config/ has, one file or folder per line, and why: a new file there needs a line, or it belongs into a package.
FILES = REPO / "tools/build/image-files.tsv"


def hook(number: str) -> str:
    """The text of the hook with this number."""
    (path,) = HOOKS.glob(f"{number}-*.hook.chroot")
    return path.read_text(encoding="utf-8")


class ConfigTests(unittest.TestCase):
    def test_every_config_file_has_a_reason(self) -> None:
        # A file that comes with a merge of main and has no line here fails: on 1.7.0 it would only be in new ISOs, not on
        # the computers that are updated or converted.
        rows = [line.split("\t") for line in FILES.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.startswith("#")]
        self.assertEqual([row for row in rows if len(row) != 2 or not all(part.strip() for part in row)], [])
        files = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "config"], cwd=REPO,
                               text=True, capture_output=True, check=True).stdout.split("\0")[:-1]
        files = [name.removeprefix("config/") for name in files if os.path.lexists(REPO / name)]
        used = []
        for name in files:
            matching = [path for path, _ in rows
                        if (name.startswith(path[:-2]) if path.endswith("/**") else fnmatch.fnmatchcase(name, path))]
            self.assertEqual(len(matching), 1, f"config/{name}: {matching or 'no line in ' + FILES.name}")
            used += matching
        self.assertEqual(sorted({path for path, _ in rows} - set(used)), [], "lines without a file")
        self.assertEqual(len(rows), len({path for path, _ in rows}))

    def test_the_overlay_of_one_edition_is_gone(self) -> None:
        self.assertFalse((REPO / "config/includes.chroot.xfce").exists())

    def test_the_live_system_is_called_caramos(self) -> None:
        # hook 0200 used to write the name; the installer writes the one that the person chooses.
        name = (REPO / "config/includes.chroot/etc/hostname").read_text(encoding="utf-8")
        self.assertEqual(name, "caramos\n")

    def test_the_slide_names_the_key_that_switches_typing(self) -> None:
        # The slide said the ` key switches Vietnamese typing on and off: it only types a `. Fcitx switches on the keys
        # of caramos-settings-common, Ctrl+Shift.
        config = REPO / "packages/caramos-desktop/payload/caramos-settings-common/etc/skel/.config/fcitx5/config"
        keys = re.search(r"^\[Hotkey/TriggerKeys\]\n((?:\d+=.*\n)+)", config.read_text(encoding="utf-8"), re.MULTILINE)[1]
        self.assertEqual(keys, "0=Control+Shift_L\n1=Control+Shift_R\n")
        slide = (REPO / "config/includes.chroot/usr/share/ubiquity-slideshow/slides/vietnamese.html").read_text(encoding="utf-8")
        self.assertNotIn("phím `", slide)
        self.assertIn("Ctrl+Shift", slide)


    def test_the_installer_does_not_look_like_app_center(self) -> None:
        # With the logo of CaramOS the installer had nearly the icon of App Center on the desktop of the live session, 25 December
        # 2026. The theme's own icon of the installer: Tela Circle has it, and its light and dark folders link to it.
        entry = (REPO / "config/includes.chroot/usr/share/applications/ubiquity.desktop").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"(?m)^Icon=(.*)$", entry), ["ubiquity"])
        listing = subprocess.run(["tar", "-tvJf", str(REPO / "packages/caramos-artwork/vendor/tela-circle.tar.xz")],
                                 capture_output=True, text=True, check=True).stdout
        self.assertIn(" usr/share/icons/Tela-circle/scalable/apps/ubiquity.svg\n", listing)
        for theme in ("light", "dark"):
            self.assertIn(f" usr/share/icons/Tela-circle-{theme}/scalable -> ../Tela-circle/scalable\n", listing)


class HookTests(unittest.TestCase):
    def test_hooks_only_do_image_work(self) -> None:
        # What CaramOS is comes from its packages, also on a computer that is updated or converted. A hook is for the live
        # medium and the installer only.
        self.assertEqual([path.name.partition("-")[0] for path in sorted(HOOKS.iterdir())], ["0100", "0200", "0250", "0260", "0900"])
        for path in sorted(HOOKS.iterdir()):
            text = path.read_text(encoding="utf-8")
            for word in ("wget", "curl", "apt-get", "dpkg ", "os-release", "lsb-release", "linuxmint/info",
                         "caramos-release", "migrations.json", "caramos-customized"):
                self.assertNotIn(word, text, path.name)
            self.assertRegex(text, r"(?m)^set -e$", path.name)
        self.assertNotRegex(hook("0900"), r"(update-initramfs|lsinitramfs)[^\n]*\|\|\s*true")

    def run_boot_hook(self, *listed: str, status: int = 0) -> subprocess.CompletedProcess[str]:
        """Hook 0900 where each initramfs has the files LISTED for it."""
        with tempfile.TemporaryDirectory(prefix="caramos-boot-") as temporary:
            for number, names in enumerate(listed):
                (Path(temporary) / f"initrd.img-6.{number}").write_text(names, encoding="utf-8")
            tools = f"update-initramfs() {{ return {status}; }}\nlsinitramfs() {{ cat \"$1\"; }}\n"
            return subprocess.run(["bash", "-c", tools + hook("0900").replace("/boot/", f"{temporary}/")], text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, check=False)

    def test_live_system_starts_with_the_boot_screen(self) -> None:
        there = "usr/share/plymouth/themes/caramos-khe/caramos-khe.plymouth\n"
        self.assertEqual(self.run_boot_hook(there, there).returncode, 0)
        for listed, status in ((["usr/share/plymouth/themes/mint-logo/mint-logo.plymouth\n"], 0), ([there, ""], 0), ([], 0),
                               ([there], 1)):
            with self.subTest(listed=listed, status=status):
                self.assertNotEqual(self.run_boot_hook(*listed, status=status).returncode, 0)


class InstallerHookTests(unittest.TestCase):
    """Hooks 0200 and 0250 on the installer of Mint, in a folder of its own."""

    EMPTY_KEY = "# CaramOS: the empty password of a disk without encryption"
    PLACES = {"misc.py": "usr/lib/ubiquity/ubiquity/misc.py", "gtkwidgets.py": "usr/lib/ubiquity/ubiquity/gtkwidgets.py",
              "ubi-partman.py": "usr/lib/ubiquity/plugins/ubi-partman.py", "im_switch.py": "usr/lib/ubiquity/ubiquity/im_switch.py",
              "ubi-timezone.py": "usr/lib/ubiquity/plugins/ubi-timezone.py", "tzsetup": "usr/lib/ubiquity/tzsetup/tzsetup",
              "ubi-usersetup.py": "usr/lib/ubiquity/plugins/ubi-usersetup.py", "validation.py": "usr/lib/ubiquity/ubiquity/validation.py",
              "i18n.py": "usr/lib/ubiquity/ubiquity/i18n.py", "ubi-console-setup.py": "usr/lib/ubiquity/plugins/ubi-console-setup.py",
              "stepPrepare.ui": "usr/share/ubiquity/gtk/stepPrepare.ui", "stepPartCrypto.ui": "usr/share/ubiquity/gtk/stepPartCrypto.ui",
              "ubi-language.py": "usr/lib/ubiquity/plugins/ubi-language.py",
              "07efi": "usr/lib/partman/check.d/07efi", "install.py": "usr/share/ubiquity/install.py",
              "components-install.py": "usr/lib/ubiquity/ubiquity/components/install.py",
              "resize.sh": "usr/lib/partman/lib/resize.sh", "30parted": "usr/lib/partman/init.d/30parted",
              "clock-setup-apply": "usr/share/ubiquity/clock-setup-apply",
              "25replace/choices": "usr/lib/partman/automatically_partition/25replace/choices"}
    # The installer's words, as the package has them and as debconf keeps them: these are what it shows. The files beside
    # ubi-partman.py have the texts whose Vietnamese the hook writes anew, in English and Vietnamese.
    TEMPLATES = {
        "var/lib/dpkg/info/ubiquity.templates":
            "Template: ubiquity/text/label_using_rst\nDescription: Turn off RST to install Linux Mint\n\n"
            "Template: ubiquity/text/other\nDescription: Linux Mint\n\n"
            "Template: ubiquity/text/use_device_desc\nExtended_description-vi.UTF-8:\n"
            ' <span foreground="darkred">Cảnh báo:</span> Việc này sẽ xoá mọi tập tin.\n',
        "var/cache/debconf/templates.dat":
            'Name: ubiquity/text/use_device_desc\nExtended_description: <span foreground="darkred">Warning:</span> This deletes all.\n'
            'Extended_description-vi.utf-8: <span foreground="darkred">Cảnh báo:</span> Việc này sẽ xoá mọi tập tin.\n'}

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="caramos-ubiquity-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name, place in self.PLACES.items():
            (self.root / place).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(UBIQUITY / name, self.root / place)
        for place, text in self.TEMPLATES.items():
            (self.root / place).parent.mkdir(parents=True, exist_ok=True)
            (self.root / place).write_text(f"{text}\n{(UBIQUITY / Path(place).name).read_text(encoding='utf-8')}", encoding="utf-8")
        ntfscat = self.root / "usr/bin/ntfscat"  # the hook asks for it
        ntfscat.parent.mkdir(parents=True, exist_ok=True)
        ntfscat.write_text("#!/bin/sh\n", encoding="utf-8")
        ntfscat.chmod(0o755)

    def run_hook(self, number: str = "0250", **env: str) -> subprocess.CompletedProcess[str]:
        script = re.sub(r"(?<=[\s=])/(?=(usr|etc|var)/)", f"{self.root}/", hook(number))
        return subprocess.run(["bash", "-c", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
                              stdin=subprocess.DEVNULL, env={"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8", **env})

    def files(self) -> dict[str, str]:
        return {name: (self.root / place).read_text(encoding="utf-8") for name, place in self.PLACES.items()}

    def test_every_patch_goes_in_once(self) -> None:
        before = self.files()
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stdout)
        patched = self.files()
        for name, marker in (("misc.py", "# CaramOS H-1040"), ("gtkwidgets.py", "# CaramOS: too little free space"),
                             ("ubi-partman.py", "# CaramOS: too little free space"),
                             ("im_switch.py", "# CaramOS: the session's input method"),
                             ("ubi-timezone.py", "# CaramOS: Bangkok for an address in Vietnam"),
                             ("ubi-timezone.py", "# CaramOS: a word still being typed"),
                             ("ubi-timezone.py", "# CaramOS: the word typed last stands there twice"),
                             ("ubi-timezone.py", "# CaramOS: the list of cities"),
                             ("ubi-timezone.py", "# CaramOS: this city has its Vietnamese marks"),
                             ("ubi-timezone.py", "# CaramOS: English says nothing about the country"),
                             ("ubi-partman.py", "# CaramOS: the page stands on what the person chose"),
                             ("tzsetup", "# CaramOS: Bangkok for an address in Vietnam"),
                             ("validation.py", "# CaramOS: colours that can be read"),
                             ("i18n.py", "# CaramOS: the question whether to stop"),
                             ("ubi-console-setup.py", "# CaramOS: Quit was pressed"),
                             ("ubi-language.py", "# CaramOS: LANGUAGE of the image"),
                             ("ubi-usersetup.py", self.SHOWN), ("ubi-partman.py", self.SHOWN),
                             ("ubi-partman.py", self.EMPTY_KEY), ("ubi-partman.py", "# CaramOS: asked before partman writes"),
                             ("30parted", "# CaramOS: the disk below a stick made with Ventoy"),
                             ("clock-setup-apply", "# CaramOS: the clock that Windows keeps"),
                             ("misc.py", "# CaramOS: the clock that Windows keeps"),
                             ("resize.sh", "# CaramOS: not while the kernel reads")):
            self.assertNotIn("CaramOS", before[name])
            self.assertEqual(patched[name].count(marker), 1)
            if name.endswith(".py"):
                compile(patched[name], name, "exec")
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.files(), patched)

    def test_the_installer_says_caramos(self) -> None:
        templates = self.root / "var/lib/dpkg/info/ubiquity.templates"
        for _ in range(2):  # a tree that is customised again
            for number in ("0200", "0250"):
                result = self.run_hook(number, CARAMOS_VERSION="1.7.0")
                self.assertEqual(result.returncode, 0, result.stdout)
        text = self.files()["misc.py"]
        self.assertEqual(text.count("ReleaseInfo(name='CaramOS', version='1.7.0')"), 1)
        self.assertEqual(iso_image._check_names(self.root, "1.7.0"), [])  # as check-root will look at it
        self.assertEqual(templates.read_text("utf-8").count("to install CaramOS"), 1)
        self.assertEqual(templates.read_text("utf-8").count("Linux Mint"), 1)
        self.assertNotEqual(self.run_hook("0200").returncode, 0)  # not without a version

    def test_a_tree_of_an_older_version_gets_the_new_one(self) -> None:
        trees = []
        for versions in (["1.7.0"], ["1.6.0", "1.7.0"]):
            self.setUp()
            for version in versions:
                for number in ("0200", "0250"):
                    result = self.run_hook(number, CARAMOS_VERSION=version)
                    self.assertEqual(result.returncode, 0, result.stdout)
            trees.append(self.files())
        self.assertEqual(iso_image._check_names(self.root, "1.7.0"), [])
        self.assertEqual(trees[0], trees[1])  # nothing of 1.6.0 is left, not even an empty line

    def test_the_installer_on_ubuntu_26_04(self) -> None:
        # Pictures go through bubblewrap there, and grub-common is an empty package that no computer has. Only the lines of the
        # installer that the hook changes are here.
        def put(place: str, text: str) -> Path:
            path = self.root / place
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            return path

        start = put("usr/lib/ubiquity/bin/ubiquity", "import os\nimport sys\n\nsys.path.insert(0, '/usr/lib/ubiquity')\n")
        grub = put("usr/share/grub-installer/grub-installer", "grub_probe () {\n\tif [ \"$is_grub_common_installed\" != true ]; then\n"
                   "\t\tapt-install grub-common\n\t\tis_grub_common_installed=true\n\tfi\n\techo /dev/vda3\n}\nrootfs=$(grub_probe)\n")
        install = put("usr/lib/ubiquity/compat/apt-install", "\t\tchroot /target apt-get $apt_get_args install $toinstall </dev/null\n")
        self.assertEqual(self.run_hook().returncode, 0)  # Mint 22: nothing of this is needed
        self.assertNotIn("CaramOS", start.read_text("utf-8"))
        self.assertIn("apt-install grub-common\n", grub.read_text("utf-8"))
        (self.root / "usr/libexec/glycin-loaders").mkdir(parents=True)
        put("var/lib/dpkg/info/grub2-common.list", "/.\n/usr/sbin/grub-probe\n")
        self.assertNotEqual(self.run_hook().returncode, 0)  # the hook changes PATH only when our bwrap is there
        ours = REPO / "config/includes.chroot/usr/lib/ubiquity/caramos-bin/bwrap"
        (self.root / "usr/lib/ubiquity/caramos-bin").mkdir()
        shutil.copy(ours, self.root / "usr/lib/ubiquity/caramos-bin/bwrap")
        for _ in range(2):
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
        text = start.read_text("utf-8")
        compile(text, "ubiquity", "exec")
        self.assertEqual(text.count("caramos-bin:"), 1)
        self.assertTrue(install.read_text("utf-8").endswith("$toinstall </dev/null >&2\n"))
        # what apt says stays out of the answer to "which device holds /"
        script = "apt-install() { echo Reading package lists; }\n" + grub.read_text("utf-8") + "echo \"$rootfs\""
        answer = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)
        self.assertEqual(answer.stdout, "/dev/vda3\n")
    def test_who_installs_in_vietnamese_is_not_put_in_bangkok(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        tree = ast.parse(self.files()["ubi-timezone.py"])
        page = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Page")
        page.body = [n for n in page.body if isinstance(n, ast.FunctionDef) and n.name == "run"]
        names = {"plugin": mock.MagicMock(Plugin=type("Plugin", (), {"run": lambda *a: True}))}
        exec(compile(ast.Module([page], []), "ubi-timezone.py", "exec"), names)
        for detected, locale, shown in (("Asia/Bangkok", "vi_VN", "Asia/Ho_Chi_Minh"), ("Asia/Bangkok", "en_US.UTF-8", "Asia/Bangkok"),
                                        ("Asia/Bangkok", "th_TH.UTF-8", "Asia/Bangkok"), ("Europe/Paris", "vi_VN", "Europe/Paris")):
            with self.subTest(detected=detected, locale=locale):
                installer = names["Page"]()
                installer.db = {"time/zone": detected, "debian-installer/locale": locale}
                installer.ui, installer.automatic_page = mock.Mock(), False
                installer.run("high", "tzsetup/detected")
                installer.ui.set_timezone.assert_called_once_with(shown)

    def test_english_without_a_network_is_vietnam(self) -> None:
        """"English" stands for the United States in the installer, so without a network the computer kept New York, 27 December 2026."""
        self.assertEqual(self.run_hook().returncode, 0)
        tree = ast.parse(self.files()["ubi-timezone.py"])
        page = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Page")
        page.body = [n for n in page.body if isinstance(n, ast.FunctionDef) and n.name in ("run", "ok_handler", "set_di_country")]
        names = {"plugin": mock.MagicMock(Plugin=type("Plugin", (), {"run": lambda *a: True, "ok_handler": lambda *a: None}))}
        exec(compile(ast.Module([page], []), "ubi-timezone.py", "exec"), names)  # pylint: disable=exec-used
        first = {"US": "America/New_York", "AU": "Australia/Sydney"}  # countries with several zones, and the first of each
        places = {"Asia/Ho_Chi_Minh": "VN", "America/Chicago": "US", "America/New_York": "US", "Australia/Sydney": "AU", "Europe/Paris": "FR"}
        for locale, country, network, chosen, zone in (
                ("en_US.UTF-8", "US", "", "", "Asia/Ho_Chi_Minh"),
                ("en_US.UTF-8", "US", "", "America/Chicago", "America/Chicago"),  # chosen on the map
                ("en_US.UTF-8", "US", "", "America/New_York", "America/New_York"),
                ("en_US.UTF-8", "US", "America/New_York", "", "America/New_York"),  # the network says so
                ("en_US.UTF-8", "US", "Europe/Paris", "", "Europe/Paris"),
                ("vi_VN", "VN", "", "", "Asia/Ho_Chi_Minh"),
                ("en_AU.UTF-8", "AU", "", "", "Australia/Sydney"),  # a country that somebody named themselves
                ("es_US.UTF-8", "US", "", "", "America/New_York")):
            with self.subTest(locale=locale, network=network, chosen=chosen):
                shown: list[str] = []
                installer = names["Page"]()
                installer.db = mock.MagicMock()
                answers = {"debian-installer/locale": locale, "debian-installer/country": country,
                           "time/zone": network or ("" if country in first else "Asia/Ho_Chi_Minh")}
                installer.db.get.side_effect = answers.get
                installer.db.reset.side_effect = lambda name, answers=answers, country=country: answers.update({name: first[country]})
                installer.preseed = lambda name, value, answers=answers: answers.update({name: value})
                installer.tzdb = mock.Mock(**{"get_loc.side_effect": lambda place: mock.Mock(country=places[place])})
                installer.ui = types.SimpleNamespace(set_timezone=shown.append, get_timezone=lambda shown=shown, chosen=chosen: chosen or shown[-1])
                installer.automatic_page, installer.multiple = False, country in first
                installer.run("high", "tzsetup/detected" if network else "time/zone")
                installer.ok_handler()
                # the formats (date, money, paper) follow the country
                self.assertEqual((answers["time/zone"], answers["debian-installer/country"]), (zone, places[zone]))

    def test_a_click_on_the_map_leaves_only_the_name_of_the_city(self) -> None:
        """The input method hands over the word that is being typed when the page writes the city: "Ho Chi MinhMinh"."""
        self.assertEqual(self.run_hook().returncode, 0)
        tree = ast.parse(self.files()["ubi-timezone.py"])
        page = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PageGtk")
        wanted = ("select_city", "only_the_city", "note_half_typed")
        page.bases, page.body = [], [n for n in page.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
        glib = mock.Mock()
        names = {"GLib": glib}
        exec(compile(ast.Module([page], []), "ubi-timezone.py", "exec"), names)

        class Entry:
            """GtkEntry with an input method that commits `word` once the text was set."""

            text = ""
            set_position = get_toplevel = mock.Mock()

            def set_text(self, text: str) -> None:
                self.text = text

            def get_text(self) -> str:
                return self.text

        city = mock.Mock(**{"get_property.return_value": "Asia/Ho_Chi_Minh"})
        for half_typed, comes, shown in (("Minh", "Minh", "Ho Chi Minh"), ("Minh", "", "Ho Chi Minh"), ("", "", "Ho Chi Minh"),
                                         ("Minh", " City", "Ho Chi Minh City")):
            with self.subTest(half_typed=half_typed, comes=comes):
                glib.reset_mock()
                installer = names["PageGtk"]()
                installer.controller, installer.tzdb, installer.city_entry = mock.Mock(), mock.Mock(), Entry()
                installer.half_typed, installer.city_popover = "", mock.Mock()
                installer.tzdb.get_loc.return_value.human_zone = "Ho Chi Minh"
                if half_typed and hasattr(installer, "note_half_typed"):
                    installer.note_half_typed(installer.city_entry, half_typed)
                installer.select_city(None, city)
                installer.city_entry.text += comes
                for call in glib.timeout_add.call_args_list:
                    self.assertFalse(call.args[1](*call.args[2:]), "once")
                self.assertEqual(installer.city_entry.text, shown)
                self.assertEqual(installer.timezone, "Asia/Ho_Chi_Minh")

    def test_the_city_has_its_marks(self) -> None:
        """The map wrote "Ho Chi Minh": the name comes from that of the time zone."""
        self.assertEqual(self.run_hook().returncode, 0)
        tree = ast.parse(self.files()["ubi-timezone.py"])
        page = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PageGtk")
        page.bases, page.body = [], [n for n in page.body if isinstance(n, ast.FunctionDef) and n.name == "setup_page"]
        places = [mock.Mock(zone="Asia/Ho_Chi_Minh", human_zone="Ho Chi Minh"), mock.Mock(zone="Asia/Tokyo", human_zone="Tokyo")]
        names = {"ubiquity": mock.Mock(**{"tz.Database.return_value.locations": places}), "TimezoneMap": mock.Mock(), "Gtk": mock.Mock(),
                 "GLib": mock.Mock()}
        exec(compile(ast.Module([page], []), "ubi-timezone.py", "exec"), names)
        installer = names["PageGtk"]()
        for name in ("map_window", "city_entry", "select_city", "city_clicked", "enter_pressed", "note_half_typed", "note_twice"):
            setattr(installer, name, mock.Mock())
        installer.setup_page()
        self.assertEqual([place.human_zone for place in places], ["Hồ Chí Minh", "Tokyo"])

    def test_a_word_is_not_there_twice_however_late_it_comes(self) -> None:
        """~test2: "Ho Chi MinhMinh" once more. The word came later than the page looks for it, or the arrow keys had put
        the suggestion in, which the page does not hear of."""
        self.assertEqual(self.run_hook().returncode, 0)
        tree = ast.parse(self.files()["ubi-timezone.py"])
        page = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PageGtk")
        wanted = ("note_half_typed", "note_twice", "not_twice")
        page.bases, page.body = [], [n for n in page.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
        glib = mock.Mock()
        names = {"GLib": glib}
        exec(compile(ast.Module([page], []), "ubi-timezone.py", "exec"), names)
        for typed, text, shown in ((("M", "Minh", ""), "Ho Chi MinhMinh", "Ho Chi Minh"), (("Minh", ""), "Ho Chi Minh", "Ho Chi Minh"),
                                   (("Bora", ""), "Bora Bora", "Bora Bora"), ((), "Praia", "Praia"), (("a", ""), "Faaa", "Faaa")):
            with self.subTest(typed=typed, text=text):
                glib.reset_mock()
                installer = names["PageGtk"]()
                installer.half_typed = installer.last_word = ""
                installer.city_entry = mock.Mock(**{"get_text.return_value": text})
                for word in typed:
                    installer.note_half_typed(installer.city_entry, word)
                installer.city_entry.set_text.side_effect = lambda new: installer.city_entry.get_text.configure_mock(return_value=new)
                installer.note_twice(installer.city_entry)
                installer.city_entry.set_text.assert_not_called()   # not while the entry takes the word in
                for call in glib.idle_add.call_args_list:
                    self.assertFalse(call.args[0](*call.args[1:]), "once")
                self.assertEqual(installer.city_entry.get_text(), shown)

    def test_a_suggestion_leaves_only_its_own_name(self) -> None:
        """The same with a click on a city in the list below the field, whose name the page writes after the map's."""
        self.assertEqual(self.run_hook().returncode, 0)
        tree = ast.parse(self.files()["ubi-timezone.py"])
        page = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PageGtk")
        chosen = next(n for n in ast.walk(page) if isinstance(n, ast.FunctionDef) and n.name == "match_selected")
        only = next(n for n in page.body if isinstance(n, ast.FunctionDef) and n.name == "only_the_city")
        installer, glib = mock.Mock(half_typed="Minh"), mock.Mock()
        names = {"GLib": glib, "self": installer}
        exec(compile(ast.Module([chosen, only], []), "ubi-timezone.py", "exec"), names)
        installer.only_the_city = lambda name, word: names["only_the_city"](installer, name, word)
        installer.tzmap.set_coords.side_effect = lambda *_: setattr(installer, "half_typed", "")  # select_city took it
        self.assertTrue(names["match_selected"](None, {0: ["Hồ Chí Minh", "", "Việt Nam", "10.75", "106.66"]}, 0))
        installer.city_entry.get_text.return_value = "Hồ Chí MinhMinh"
        for call in glib.timeout_add.call_args_list:
            self.assertFalse(call.args[1](*call.args[2:]), "once")
        self.assertEqual("Hồ Chí Minh", installer.city_entry.set_text.call_args.args[0])
        self.assertEqual(2, installer.city_entry.set_text.call_count)

    def city_page(self) -> mock.Mock:
        """The page of the map without its window. What is typed is in `city_entry.text`, the word of the input method in `half_typed`."""

        self.assertEqual(self.run_hook().returncode, 0)
        tree = ast.parse(self.files()["ubi-timezone.py"])
        page = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PageGtk")
        page.bases, page.body = [], [n for n in page.body if isinstance(n, ast.FunctionDef) and n.name not in ("__init__", "setup_page")]
        countries = {"VN": "Việt Nam", "JP": "Nhật Bản", "AU": "Úc"}
        icu = mock.Mock(**{"Locale.side_effect": lambda name: mock.Mock(**{"getDisplayCountry.return_value": countries.get(name[1:])})})
        names = {"GLib": mock.Mock(), "Gtk": mock.Mock(), "icu": icu, "os": mock.Mock(environ={"LANG": "vi_VN.UTF-8"})}
        exec(compile(ast.Module([page], []), "ubi-timezone.py", "exec"), names)
        installer = names["PageGtk"]()
        entry = mock.Mock(text="", selected=())
        entry.has_focus.return_value = True
        entry.get_text.side_effect = lambda: entry.text
        entry.get_selection_bounds.side_effect = lambda: entry.selected
        entry.get_position.side_effect = lambda: len(entry.text)
        entry.set_text.side_effect = lambda text: setattr(entry, "text", text)
        places = [mock.Mock(zone=zone, country=country, human_country="-", human_zone=zone.split("/")[1].replace("_", " "))
                  for zone, country in (("Asia/Ho_Chi_Minh", "VN"), ("Asia/Tokyo", "JP"), ("Australia/Hobart", "AU"))]
        installer.city_entry, installer.controller = entry, mock.Mock()
        installer.city_popover, installer.city_list = mock.Mock(), mock.Mock(**{"get_children.return_value": []})
        installer.tzdb = mock.Mock(locations=places, **{"get_loc.side_effect": lambda zone: next(p for p in places if p.zone == zone)})
        installer.tzmap = mock.Mock(**{"set_timezone.side_effect": lambda zone: installer.select_city(
            None, mock.Mock(**{"get_property.return_value": zone}))})
        installer.half_typed = installer.last_word = installer.city_chosen = ""
        return installer

    def test_the_list_of_cities_comes_and_without_a_network_too(self) -> None:
        """No list ever came: GTK opens its own only after a key press, which an input method hides; the site that was asked
        for cities sends nothing any more, and the installer's own list had countries only."""

        installer = self.city_page()
        for typed, word, cities in (("tok", "", ["Tokyo"]), ("", "tok", ["Tokyo"]), ("hồ ", "chí", ["Ho Chi Minh"]), ("ho", "", ["Ho Chi Minh", "Hobart"]),
                                    ("nhat ", "ban", ["Tokyo"]), ("Hà Nội", "", ["Ho Chi Minh"]), ("đà n", "", ["Ho Chi Minh"]),
                                    ("minh", "", ["Ho Chi Minh"]), ("xyz", "", []), ("", "", [])):
            with self.subTest(typed=typed, word=word):
                installer.city_popover.reset_mock()
                installer.city_entry.text, installer.half_typed = typed, word
                installer.list_cities()
                self.assertEqual([place.human_zone for _country, place in installer.cities_shown], cities)
                (installer.city_popover.popup if cities else installer.city_popover.popdown).assert_called_once_with()
        installer.city_entry.text, installer.half_typed, installer.city_entry.selected = "Ho Chi Minh", "tok", (0, 11)
        self.assertEqual("tok", installer.typed(), "the word takes the place of what is selected")

    def test_enter_or_a_click_takes_a_city(self) -> None:
        installer = self.city_page()
        entry = installer.city_entry
        entry.text = "tokyo"
        installer.enter_pressed(entry)
        self.assertEqual((installer.timezone, entry.text), ("Asia/Tokyo", "Tokyo"))
        entry.stop_emission_by_name.assert_called_once_with("activate")
        installer.city_popover.reset_mock()
        installer.list_cities()   # the page wrote the name itself: no list for it
        installer.city_popover.popup.assert_not_called()
        installer.enter_pressed(entry)   # the city is chosen: Enter does what it always did
        entry.stop_emission_by_name.assert_called_once()
        entry.text = "xyz"
        installer.enter_pressed(entry)
        self.assertEqual(installer.timezone, "Asia/Tokyo")
        entry.text, installer.half_typed = "", "ho"
        installer.list_cities()
        entry.get_toplevel.return_value.set_focus.side_effect = lambda _none: entry.set_text(entry.text + "ho")
        installer.city_clicked(None, mock.Mock(**{"get_index.return_value": 1}))
        entry.get_toplevel.return_value.set_focus.assert_called_once_with(None)
        self.assertEqual((installer.timezone, entry.text), ("Australia/Hobart", "Hobart"))

    def test_a_city_that_the_map_does_not_know(self) -> None:
        """The map has older names (Rangoon, Kiev) and not every place: Enter and a click did nothing for those, and the zone
        chosen before stayed."""

        installer = self.city_page()
        entry = installer.city_entry
        installer.tzdb.locations.append(yangon := mock.Mock(zone="Asia/Yangon", country="MM", human_country="Myanmar", human_zone="Yangon"))
        on_the_map = installer.tzmap.set_timezone.side_effect
        installer.tzmap.set_timezone.side_effect = lambda zone: zone == "Asia/Yangon" or on_the_map(zone)
        installer.tzmap.set_coords.side_effect = lambda *_place: on_the_map("Asia/Tokyo")   # the nearest one it knows
        for choose in (lambda: installer.enter_pressed(entry), lambda: installer.city_clicked(None, mock.Mock(**{"get_index.return_value": 0}))):
            on_the_map("Asia/Ho_Chi_Minh")
            entry.text = "yangon"
            installer.list_cities()
            choose()
            self.assertEqual((installer.timezone, entry.text), ("Asia/Yangon", "Yangon"))
            installer.tzmap.set_coords.assert_called_with(yangon.longitude, yangon.latitude)

    # The parts of debconf that tzsetup uses: what it has set is in the file `zone`.
    CONFMODULE = """db_capb() { :; }; db_register() { :; }; db_subst() { :; }; db_input() { :; }; db_go() { :; }
db_fget() { RET=false; }; db_metaget() { RET=; }
db_get() { case $1 in tzsetup/geoip_server) RET=https://geoip.invalid/lookup;; tzsetup/detected) RET=true;; *) RET=;; esac; }
db_set() { [ "$1" != time/zone ] || printf '%s' "$2" > "$FOLDER/zone"; }
"""

    def test_the_place_of_an_address_in_vietnam_is_vietnam_in_every_language(self) -> None:
        """Ubuntu's service names the country rightly (asked on 24/12/2026: CountryCode VN beside Asia/Bangkok). Who installs
        in English in Vietnam got Thai formats, and everybody elsewhere keeps what the service says."""
        self.assertEqual(self.run_hook().returncode, 0)
        (self.root / "confmodule").write_text(self.CONFMODULE, encoding="utf-8")
        (self.root / "bin").mkdir()
        wget = self.root / "bin/wget"
        wget.write_text('#!/bin/sh\nprintf "%s" "$ANSWER"\n', encoding="utf-8")
        wget.chmod(0o755)
        script = self.files()["tzsetup"].replace("/usr/share/debconf/confmodule", str(self.root / "confmodule"))
        answer = ('<?xml version="1.0" encoding="UTF-8"?><Response><Ip>192.0.2.1</Ip><Status>OK</Status><CountryCode>{}</CountryCode>'
                  "<CountryName>x</CountryName><City>x</City><TimeZone>{}</TimeZone></Response>")
        for country, zone, expected in (
                ("VN", "Asia/Bangkok", "Asia/Ho_Chi_Minh"), ("VN", "Asia/Ho_Chi_Minh", "Asia/Ho_Chi_Minh"),
                ("TH", "Asia/Bangkok", "Asia/Bangkok"), ("KH", "Asia/Bangkok", "Asia/Bangkok"), ("US", "America/Chicago", "America/Chicago"),
                ("FR", "Europe/Paris", "Europe/Paris"), ("VN", "None", None), (None, "", None)):
            with self.subTest(country=country, zone=zone):
                (self.root / "zone").unlink(missing_ok=True)
                done = subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=False, timeout=30, env={
                    "PATH": f"{wget.parent}:/usr/bin:/bin", "FOLDER": str(self.root),
                    "ANSWER": answer.format(country, zone) if country else ""})
                self.assertEqual((done.returncode, done.stderr), (0, ""))
                found = self.root / "zone"
                self.assertEqual(expected or "", found.read_text(encoding="utf-8") if found.exists() else "")

    def test_no_word_is_too_dark_to_read(self) -> None:
        """Ubiquity writes its warnings in dark red and "Good password" in dark green, on any theme. On the dark theme of the
        live session that is as good as invisible (contrast 1.5 and 2)."""
        for _ in range(2):
            self.assertEqual(self.run_hook().returncode, 0)
        for text in [*self.files().values(), *((self.root / place).read_text(encoding="utf-8") for place in self.TEMPLATES)]:
            self.assertNotRegex(text, r"""["']dark(red|green)["']""")
        for place in self.TEMPLATES:  # the word itself, in the colour of the text around it
            self.assertIn('<span weight="bold">Cảnh báo:</span> Việc này', (self.root / place).read_text(encoding="utf-8"))
        self.assertEqual(self.files()["ubi-usersetup.py"].count("m = '<small><b>%s</b></small>' % msg"), 5)
        self.assertIn("'<b>%s</b>'", self.files()["validation.py"])

        def light(colour: str) -> float:
            parts = [int(colour[place:place + 2], 16) / 255 for place in (1, 3, 5)]
            red, green, blue = (part / 12.92 if part <= 0.03928 else ((part + 0.055) / 1.055) ** 2.4 for part in parts)
            return 0.2126 * red + 0.7152 * green + 0.0722 * blue

        colours = re.findall(r"color = '(#\w{6})'", self.files()["validation.py"])
        self.assertEqual(len(colours), 4)  # too short, weak, good, strong; "fair" keeps its orange
        for colour in colours:
            for page in ("#222622", "#f5f6f5"):  # the installer's page on caramos-dark and on caramos-light
                high, low = sorted((light(colour) + 0.05, light(page) + 0.05), reverse=True)
                self.assertGreater(high / low, 3.5, f"{colour} on {page}")

    def test_the_two_answers_to_quitting_mean_two_things(self) -> None:
        """"Thôi cài đặt?" had the answers "Thôi", which stayed, and "Thoát", which left. The same words stand on other pages,
        where they are right: only this question changes, and only in Vietnamese."""
        self.assertEqual(self.run_hook().returncode, 0)
        package = types.ModuleType("ubiquity")
        package.im_switch = package.misc = types.ModuleType("module")
        space: dict = {}
        with mock.patch.dict(sys.modules, {"ubiquity": package}):
            exec(compile(self.files()["i18n.py"], "i18n.py", "exec"), space)
        space["get_translations"] = lambda: {
            "ubiquity/imported/cancel": {"c": "_Cancel", "vi": "_Thôi"}, "ubiquity/imported/quit": {"c": "_Quit", "vi": "T_hoát"},
            "ubiquity/text/warning_dialog": {"c": "Quit the installation?", "vi": "Thôi cài đặt?"},
            "ubiquity/text/warning_dialog_label": {"c": "Do you really want to quit the installation now?", "vi": "Bạn thực sự…"}}
        names = ("warning_dialog", "warning_dialog_label", "cancelbutton", "exitbutton", "cancelbutton1", "quit")
        for language in ("vi", "vi_VN", "vi_VN.UTF-8"):
            self.assertEqual([space["get_string"](name, language) for name in names],
                             ["Dừng cài đặt?", "Bạn có chắc muốn dừng cài đặt không?", "_Cài tiếp", "_Dừng cài đặt", "_Thôi", "T_hoát"])
        for language in ("en_US.UTF-8", "c", None):
            self.assertEqual([space["get_string"](name, language) for name in names],
                             ["Quit the installation?", "Do you really want to quit the installation now?", "_Cancel", "_Quit",
                              "_Cancel", "_Quit"])

    # What ubiquity 24.04 and 26.04 have no Vietnamese for, on pages that a person sees.
    ONLY_ENGLISH = ("wireless_section_label", "no_wireless", "preparing_ud_label", "efi_secureboot_info", "recovery_key_enable",
                    "recovery_key_warning", "recovery_key_label", "verified_recovery_key_label", "show_recovery_key",
                    "recovery_key_location_label", "recovery_key_location_warning", "recovery_key_filename",
                    "save_recovery_key_info")

    def test_the_wifi_page_and_the_recovery_key_are_in_vietnamese(self) -> None:
        """Who installed in Vietnamese on a laptop without a cable read English on the Wi-Fi page."""
        self.assertEqual(self.run_hook().returncode, 0)
        space: dict[str, object] = {}
        with mock.patch.dict(sys.modules, {"ubiquity": mock.MagicMock()}):
            exec(compile(self.files()["i18n.py"], "i18n.py", "exec"), space)
        space["get_translations"] = lambda: {f"ubiquity/text/{name}": {"c": "English"} for name in self.ONLY_ENGLISH}
        for name in self.ONLY_ENGLISH:
            for asked in (name, f"ubiquity/text/{name}"):  # by the name of the widget, and by that of the template
                with self.subTest(asked=asked):
                    word = space["get_string"](asked, "vi_VN.UTF-8")
                    self.assertNotEqual(word, "English")
                    self.assertNotIn("\\", word)
                    self.assertEqual(space["get_string"](asked, "en_US.UTF-8"), "English")
        # The page puts the reason in.
        self.assertIn("${ERRORMSG}", space["get_string"]("ubiquity/text/save_recovery_key_info", "vi"))
        # These have no template: ubiquity leaves such a label as it is, so it would stay Vietnamese for whoever chooses
        # English after it (two labels of the codec page, seen on 26 December 2026). Their English is that of the .ui files.
        for name, ours, theirs in (("recovery_mismatch", "Hai khóa không giống nhau", "Mismatch"),
                                   ("disable_secureboot", "Thiết lập Secure Boot", "Configure Secure Boot"),
                                   ("secureboot_more_label", "<u>Xem thêm</u>", "<u>Learn more...</u>")):
            self.assertEqual([space["get_string"](name, language) for language in ("vi", "en_US.UTF-8", "fr_FR.UTF-8")],
                             [ours, theirs, theirs])
            if name != "recovery_mismatch":
                self.assertIn(theirs.replace("<", "&lt;").replace(">", "&gt;"), self.files()["stepPrepare.ui"])
        self.assertIsNone(space["get_string"]("a_label_of_their_own", "en_US.UTF-8"))
        # The buttons of the box "Các tính năng nâng cao" said Cancel and OK (the first trial of 2.0).
        self.assertEqual([space["get_string"](name, "vi_VN.UTF-8") for name in ("advanced_features_cancelbutton",
                                                                               "advanced_features_okbutton")],
                         ["_Hủy", "_Đồng ý"])
        self.assertEqual([space["get_string"](name, "en_US.UTF-8") for name in ("advanced_features_cancelbutton",
                                                                                 "advanced_features_okbutton")],
                         ["_Cancel", "_OK"])
        # A template of its own, as 26.04 has for the first, stays the one that is asked.
        space["get_translations"] = lambda: {"ubiquity/text/recovery_mismatch": {"c": "The keys differ"}}
        self.assertEqual(space["get_string"]("recovery_mismatch", "en_US.UTF-8"), "The keys differ")

    def test_quitting_on_the_keyboard_page_is_no_crash(self) -> None:
        """The keyboard page asked debconf for the layout after the installer had closed debconf: who pressed Quit there got the
        window "Trình cài đặt đã bị ngắt" with a traceback."""
        self.assertEqual(self.run_hook().returncode, 0)
        tree = ast.parse(self.files()["ubi-console-setup.py"])
        page = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Page")
        page.body = [n for n in page.body if isinstance(n, ast.FunctionDef) and n.name == "cleanup"]
        plugin = type("Plugin", (), {"cleanup": lambda self: self.done("base")})
        names = {"plugin": mock.Mock(Plugin=plugin)}
        exec(compile(ast.Module([page], []), "ubi-console-setup.py", "exec"), names)
        for quitting in (False, True):
            with self.subTest(quitting=quitting), open(os.devnull, "w", encoding="utf-8") as pipe:
                if quitting:
                    pipe.close()
                page = names["Page"]()
                page.db = mock.Mock(write=pipe)
                page.db.get = lambda name: pipe.write(name) and name.rpartition("/")[2]
                page.done = mock.Mock()
                page.set_gnome_keyboard_layout = page.apply_real_keyboard = page.rewrite_xorg_conf = page.done
                page.cleanup()
                self.assertEqual(page.done.call_count, 1 if quitting else 4)
                page.done.assert_any_call("base")

    def test_vietnamese_can_be_typed_in_the_installer(self) -> None:
        # Ubiquity sets the input method anew for each language it shows, and took the session's away when Ubuntu's old
        # configuration folder has nothing for that language. GTK then used what Cinnamon names, ibus, which nobody runs:
        # "Nguyeenx" in the field for the name.
        entry = (REPO / "config/includes.chroot/usr/share/applications/ubiquity.desktop").read_text(encoding="utf-8")
        kept = re.search(r"--preserve-env=(\S+)", entry)[1].split(",")
        names = {"GTK_IM_MODULE": "fcitx", "QT_IM_MODULE": "fcitx", "XMODIFIERS": "@im=fcitx"}
        self.assertEqual(sorted(names.keys() - set(kept)), [])
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stdout)
        # The rest of the installer is not here: only the one module that im_switch.py names.
        probe = ("import os, sys, types; package = types.ModuleType('ubiquity'); package.misc = types.ModuleType('misc')\n"
                 "sys.modules['ubiquity'] = package; space = {}\n"
                 "exec(open(sys.argv[1], encoding='utf-8').read(), space)\n"
                 "space['read_config'] = lambda: eval(sys.argv[2])\n"
                 "space['start_im'](); space['start_im']()\n"
                 "print({name: os.environ.get(name) for name in eval(sys.argv[3])})")
        for config, expected in (({}, names), ({"GTK_IM_MODULE": "xim"}, {"GTK_IM_MODULE": "xim", "QT_IM_MODULE": None,
                                                                          "XMODIFIERS": None})):
            with self.subTest(config=config):
                shown = subprocess.run(["python3", "-I", "-c", probe, str(self.root / self.PLACES["im_switch.py"]), repr(config),
                                        repr(list(names))], capture_output=True, text=True, check=False,
                                       env={"PATH": os.environ["PATH"], "DISPLAY": ":none", **names})
                self.assertEqual((shown.returncode, shown.stdout.strip()), (0, str(expected)), shown.stderr)

    SHOWN = "# CaramOS: a password box stays one when its text is shown"

    def test_a_name_is_filled_in_where_the_translation_has_a_space_too_many(self) -> None:
        """Seen on the page of the encrypted disk, 25 December 2026: "ngoài $ {RELEASE} sẽ không được mã hóa"."""
        script = hook("0200").split("/var/cache/debconf/templates.dat << 'PY'\n", 1)[1].split("\nPY\n", 1)[0]
        templates = self.root / "templates.dat"
        templates.write_text("Name: ubiquity/text/crypto_description\nExtended_description-vi.utf-8: Ngoài $ {RELEASE}, còn $5 {x}.\n\n"
                             "Name: ubiquity/text/label_using_rst\nDescription: Linux Mint ${DEV}\n", encoding="utf-8")
        for said in ("1 mẫu cảnh báo, 1 chỗ điền tên", "0 mẫu cảnh báo, 0 chỗ điền tên"):
            run = subprocess.run(["python3", "-", str(templates)], input=script, capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn(said, run.stdout)
            self.assertEqual(templates.read_text(encoding="utf-8"),
                             "Name: ubiquity/text/crypto_description\nExtended_description-vi.utf-8: Ngoài ${RELEASE}, còn $5 {x}.\n\n"
                             "Name: ubiquity/text/label_using_rst\nDescription: CaramOS ${DEV}\n")

    def test_a_shown_password_is_not_typed_in_vietnamese(self) -> None:
        """The eye beside a password box shows its text, and the input method took the box for an ordinary one: Lotus made
        "dduongw" into "đương" in both boxes, which the computer's start and its login screen, without Vietnamese typing,
        cannot repeat. Every box whose text an eye shows is marked as a password box, once the page has its boxes."""
        self.assertEqual(self.run_hook().returncode, 0)
        for name, extra in (("ubi-usersetup.py", {"domain_passwd", "username", "hostname"}), ("ubi-partman.py", set())):
            with self.subTest(name=name):
                tree = ast.parse(self.files()[name])
                shown = {node.func.value.attr for node in ast.walk(tree) if isinstance(node, ast.Call)
                         and isinstance(node.func, ast.Attribute) and node.func.attr == "set_visibility"
                         and isinstance(node.func.value, ast.Attribute)}
                page = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PageGtk")
                init = next(n for n in page.body if isinstance(n, ast.FunctionDef) and n.name == "__init__")
                [mark] = [i for i, n in enumerate(init.body) if isinstance(n, ast.For) and "set_input_purpose" in ast.unparse(n)]
                # The boxes are there: nothing after the mark gives the page another box of that name.
                later = ast.unparse(ast.Module(init.body[mark + 1:], []))
                self.assertNotIn("setattr(self", later)
                for box in shown | extra:
                    self.assertNotIn(f"self.{box} =", later)
                page_self, gtk = mock.Mock(), mock.Mock()
                exec(compile(ast.Module([init.body[mark]], []), name, "exec"), {"self": page_self, "Gtk": gtk})
                marked = {box for box in shown | extra
                          if getattr(page_self, box).set_input_purpose.call_args == mock.call(gtk.InputPurpose.PASSWORD)}
                self.assertGreaterEqual(len(shown), 2)
                self.assertEqual(marked, shown | extra)
                if name == "ubi-partman.py":  # "/boot" became "/bôt" there, and the installer took it
                    page_self.partition_mount_combo.get_child().set_input_purpose.assert_called_once_with(gtk.InputPurpose.PASSWORD)

    def test_words_that_misled_are_written_anew_in_vietnamese(self) -> None:
        """Seen on 25 December 2026: "Something else" was "Vài thứ khác", and "Turn off RST" said that it was off already."""
        package, kept = (self.root / place for place in self.TEMPLATES)
        for _ in range(2):  # a tree that is customised again
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
            text = package.read_text(encoding="utf-8")
            self.assertIn("\nDescription-vi.UTF-8: Tự chia ổ đĩa\n", text)
            self.assertIn("Máy này chỉ có ${SIZE}.", text)
            # Beside Linux Mint: the one that is installed is CaramOS, and no space before the full stop (26 December 2026).
            self.assertIn("Description: Erase ${CURDISTRO} and install CaramOS\n", text)
            self.assertIn("Description-vi.UTF-8: Xóa ${CURDISTRO} rồi cài CaramOS\n", text)
            self.assertIn(" Máy tính này đang có ${OS}. Bạn muốn làm gì?\n", text)
            self.assertIn(" Máy tính này đang có ${OS1} và ${OS2}. Bạn muốn làm gì?\n", text)
            self.assertIn("là chỗ chứa CaramOS.\n .\n Hãy chọn một phân vùng, bấm Đổi", text)
            text = kept.read_text(encoding="utf-8")
            self.assertIn("Description: Turn off RST\nDescription-vi.utf-8: Hãy tắt RST\n", text)
            self.assertIn("là chỗ chứa CaramOS.\\n\\nHãy chọn một phân vùng", text)
            self.assertIn("Description-vi.utf-8: Điểm gắn:\n", text)
            self.assertIn("Description: Erase ${CURDISTRO} and install CaramOS\nDescription-vi.utf-8: Xóa ${CURDISTRO} rồi cài CaramOS\n", text)
            self.assertIn("-vi.utf-8: Máy tính này đang có ${OS}. Bạn muốn làm gì?\n", text)
            # A partition kept without formatting: the title asks whether to go back to the partitioner, so the text says when.
            self.assertIn("Description-vi.utf-8: Bạn có muốn quay lại trình phân vùng đĩa?\nExtended_description: The file system", text)
            self.assertIn("vẫn giữ nguyên. Muốn định dạng phân vùng này thì bạn quay lại trình phân vùng.\\n\\nĐừng quên", text)

    def test_a_sentence_that_the_translators_changed_stops(self) -> None:
        for place in self.TEMPLATES:
            with self.subTest(place=place):
                self.setUp()
                path = self.root / place
                path.write_text(path.read_text(encoding="utf-8").replace("Đã tắt RST", "Tắt RST đi"), encoding="utf-8")
                result = self.run_hook()
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(f"[LỖI] {path.name} không có câu: Đã tắt RST", result.stdout)

    def test_a_bios_computer_is_not_asked_for_an_efi_partition(self) -> None:
        """Own partitions on a BIOS computer, 25 December 2026: "This system will likely not be able to boot"; it did."""
        for _ in range(2):  # a tree that is customised again
            self.assertEqual(self.run_hook().returncode, 0)
            check = self.root / self.PLACES["07efi"]
            text = check.read_text(encoding="utf-8")
            self.assertEqual(text.count("\nif [ -d /sys/firmware/efi ] && [ -e /var/lib/partman/efi ] && \\\n   [ \"$have_efi\" = no ]; then\n"), 1)
            self.assertEqual(text.count("/sys/firmware/efi"), 1)
            self.assertEqual(subprocess.run(["sh", "-n", str(check)], check=False).returncode, 0)

    def test_the_words_about_secure_boot_fit_a_small_screen(self) -> None:
        """One line without a break made the window 1247 pixels wide in Vietnamese, 25 December 2026."""
        for _ in range(2):  # a tree that is customised again
            self.assertEqual(self.run_hook().returncode, 0)
            labels = {o.get("id"): o for o in ElementTree.parse(self.root / self.PLACES["stepPrepare.ui"]).iter("object")}
            widths = [p.text for p in labels["secureboot_label"].findall("property") if p.get("name") == "max_width_chars"]
            self.assertEqual(widths, ["70"])
            self.assertIn("secureboot_more_label", labels)
        self.assertIn("'secureboot_more_label': '<u>Xem thêm</u>'", self.files()["i18n.py"])

    def test_the_strength_of_a_disk_password_can_be_read_on_dark(self) -> None:
        for _ in range(2):  # a tree that is customised again
            self.assertEqual(self.run_hook().returncode, 0)
            for name in ("stepPartCrypto.ui", "stepPrepare.ui"):
                colours = set(re.findall(r'name="foreground" value="(.*?)"', self.files()[name]))
                self.assertLessEqual({"#e5484d", "#2a8f5c"}, colours)
                self.assertFalse(colours & {"#8b8b00000000", "#000064640000"})

    def test_going_back_from_the_last_question_can_go_on_again(self) -> None:
        """"Go back" in the box about the disk left "Continue" grey for good, 25 December 2026."""
        for _ in range(2):  # a tree that is customised again
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
        source = self.files()["ubi-partman.py"]
        call = "            keystore_key = self.ui.get_crypto_keys()\n"
        self.assertEqual(source.count(call), 1)
        lines = source.partition(call)[2].splitlines()[:3]
        said: list[bool] = []
        exec(textwrap.dedent("\n".join(lines)), {"self": types.SimpleNamespace(  # pylint: disable=exec-used
            frontend=types.SimpleNamespace(allow_go_forward=said.append))})
        self.assertEqual(said, [True])
        self.assertEqual(source.count("self.frontend.allow_go_forward(True)"), 1)

    def test_only_another_size_is_a_resize(self) -> None:
        """The box rounds 42408.6 MB to 42409, and the installer asked to write a resize to the disk, 25 December 2026."""
        for _ in range(2):  # a tree that is customised again
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
        source = self.files()["ubi-partman.py"]
        start = source.index("            if (current_size is not None and size is not None and\n")
        check = textwrap.dedent("\n".join(source[start:].splitlines()[:3]))
        for before, after, wanted in (("42408.607744", "42409.0", None), ("42408.607744", "42408.607744", None),
                                      ("42408.607744", "30000.0", "30000.0"), (None, None, None)):
            names = {"current_size": before, "size": after}
            exec(check, names)  # pylint: disable=exec-used
            self.assertEqual(names["size"], wanted, (before, after))

    def test_an_empty_first_disk_is_not_proposed_for_the_boot_loader(self) -> None:
        """BIOS, empty first disk, CaramOS on the second: the first one was proposed, and grub-install failed there, 25 December 2026."""
        for _ in range(2):  # a tree that is customised again
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
        tree = ast.parse(self.files()["ubi-partman.py"])
        (method,) = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "maybe_update_grub"]

        def offered(disks: dict[str, str], parts: dict[str, tuple[str, str, str | None]], efi: bool = False,
                    choice: str | None = None, before: str | None = None) -> str:
            """What the box proposes: disks are path and partition table, parts are parent disk, file system and mount point."""
            said: list[str] = []
            proposed = before or "/dev/vda"
            box = types.SimpleNamespace(get_grub_choice=lambda: choice or proposed,
                                        set_grub_options=lambda default, installable: said.append(default))
            page = types.SimpleNamespace(
                install_bootloader=True, is_bootdev_preseeded=lambda: False, ui=box, debug=lambda *args: None,
                disk_cache={f"={path}//": {"device": path, "label": label} for path, label in disks.items()},
                partition_cache={name: {"parent": parent, "parted": {"path": name, "fs": fs}, "mountpoint": mountpoint}
                                 for name, (parent, fs, mountpoint) in parts.items()},
                get_current_mountpoint=lambda partition: partition["mountpoint"])
            if before:
                page.caramos_offered_bootdev = before
            names = {"os": types.SimpleNamespace(path=types.SimpleNamespace(isdir=lambda _path: efi, realpath=lambda path: path)),
                     "misc": types.SimpleNamespace(grub_default=lambda: "/dev/vda",
                                                   grub_options=lambda: [[path, ""] for path in [*disks, *parts]]),
                     "FS_RESERVED_FIRST_SECTOR": {"ext4"}}
            exec(compile(ast.Module(body=[method], type_ignores=[]), "ubi-partman.py", "exec"), names)  # pylint: disable=exec-used
            names["maybe_update_grub"](page)
            self.assertEqual(getattr(page, "caramos_offered_bootdev", None), said[0])
            return said[0]

        caramos = {"/dev/vdb1": ("/dev/vdb", "ext4", "/")}
        self.assertEqual(offered({"/dev/vda": "unknown", "/dev/vdb": "msdos"}, caramos), "/dev/vdb")
        self.assertEqual(offered({"/dev/vda": "gpt", "/dev/vdb": "gpt"}, caramos), "/dev/vdb")
        self.assertEqual(offered({  # a /boot of its own wins
"/dev/vda": "unknown", "/dev/vdb": "msdos", "/dev/vdc": "msdos"},
                                 {**caramos, "/dev/vdc1": ("/dev/vdc", "ext4", "/boot")}), "/dev/vdc")
        # Moved once, the box follows / to the next disk, but a disk the person chose stays theirs.
        self.assertEqual(offered({"/dev/vda": "unknown", "/dev/vdb": "msdos"}, caramos, before="/dev/vdb"), "/dev/vdb")
        self.assertEqual(offered({"/dev/vda": "unknown", "/dev/vdb": "msdos"}, caramos, before="/dev/vdb", choice="/dev/vda"),
                         "/dev/vda")
        # What works today stays as it is: a first disk with something on it, UEFI, nothing for / chosen yet, / on LVM.
        self.assertEqual(offered({"/dev/vda": "msdos", "/dev/vdb": "msdos"},
                                 {**caramos, "/dev/vda1": ("/dev/vda", "ntfs", None)}), "/dev/vda")
        self.assertEqual(offered({"/dev/vda": "msdos", "/dev/vdb": "msdos"}, caramos), "/dev/vda")  # a table, no partition
        self.assertEqual(offered({"/dev/vda": "unknown", "/dev/vdb": "msdos"}, caramos, efi=True), "/dev/vda")
        self.assertEqual(offered({"/dev/vda": "unknown", "/dev/vdb": "msdos"}, {"/dev/vdb1": ("/dev/vdb", "ext4", None)}),
                         "/dev/vda")
        self.assertEqual(offered({"/dev/vda": "unknown", "/dev/mapper/vg-root": "loop"},
                                 {"/dev/mapper/vg-root": ("/dev/mapper/vg-root", "ext4", "/")}), "/dev/vda")

    def test_used_is_what_is_used_and_the_second_dialog_has_a_focus(self) -> None:
        """"Used" said the whole size for a nearly empty partition; the second "Create partition" had no box focused, 25 December 2026."""
        resize = self.root / self.PLACES["resize.sh"]
        resize.write_text(resize.read_text(encoding="utf-8").replace("add_margin_to_minsize", "echo"), encoding="utf-8")
        self.assertIn("[BỎ QUA] partman không thêm chỗ dư", self.run_hook().stdout)  # a partman without the margin
        self.assertNotIn("without partman's margin", self.files()["ubi-partman.py"])
        self.setUp()
        for _ in range(2):  # a tree that is customised again
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
        tree = ast.parse(self.files()["ubi-partman.py"])
        methods = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}

        def used(fs: str, size: int, least: int) -> str:
            said: list[str] = []
            page = types.SimpleNamespace(controller=types.SimpleNamespace(get_string=lambda name: name))
            cell = types.SimpleNamespace(set_property=lambda _name, text: said.append(text))
            names: dict = {}
            exec(compile(ast.Module(body=[methods["partman_column_used"]], type_ignores=[]), "ubi-partman.py", "exec"), names)  # pylint: disable=exec-used
            partition = {"id": "1", "parted": {"fs": fs, "size": str(size)}, "resize_min_size": str(least)}
            names["partman_column_used"](page, None, cell, [[None, partition]], 0, None)
            return said[0]

        gib = 1024 ** 3
        self.assertEqual(used("ext4", 40 * gib, 2 * gib + 500 * 10 ** 6), "500 MB")
        self.assertEqual(used("ntfs", 100 * gib, 25 * 10 ** 9), "20000 MB")  # a quarter more above 8 GiB
        self.assertEqual(used("ext4", 3 * gib, 3 * gib), "partition_used_unknown")  # stopped at the size of the partition
        self.assertEqual(used("fat32", 1 * gib, 300 * 10 ** 6), "300 MB")  # no margin there
        source = self.files()["ubi-partman.py"]
        show = "        self.partition_dialog.show()\n"
        lines = source.partition(show)[2].splitlines()[:5]
        for grid, wanted in ((True, "size"), (False, "mount point")):
            focused: list[str] = []
            box = types.SimpleNamespace(grab_focus=lambda: focused.append("mount point"))
            page = types.SimpleNamespace(partition_size_grid=types.SimpleNamespace(get_visible=lambda grid=grid: grid),
                                         partition_size_spinbutton=types.SimpleNamespace(grab_focus=lambda: focused.append("size")),
                                         partition_mount_combo=types.SimpleNamespace(get_child=lambda: box))
            exec(textwrap.dedent("\n".join(lines)), {"self": page})  # pylint: disable=exec-used
            self.assertEqual(focused, [wanted])

    def test_an_error_after_the_copying_does_not_go_back_to_the_partitions(self) -> None:
        """grub-install failed on an empty first disk; choosing the other disk and OK did nothing any more, 25 December 2026."""
        path = self.root / "usr/lib/ubiquity/ubiquity/frontend/gtk_ui.py"
        self.assertIn("[BỎ QUA] không có gtk_ui.py", self.run_hook().stdout)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("class Wizard:\n    pass\n", encoding="utf-8")
        result = self.run_hook()  # Mint changed it: the build stops, or an ISO would go out with the fault back in it
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("[LỖI] gtk_ui.py", result.stdout)
        path.write_text("""class Wizard:
    installing, installing_no_return, went_back = True, False, 0

    def __init__(self):
        self.language_questions = ('live_installer', 'quit', 'back', 'next',
                                   'restart_to_continue')

    def return_to_partitioning(self):
        if self.installing and not self.installing_no_return:
            self.went_back += 1

    def maybe_start_installing(self):
        # Start the actual install
        dbfilter = install.Install(self, db=self.parallel_db)
        dbfilter.start(auto_process=True)

    def disable_screensaver(self):
        gsettings.set('org.gnome.desktop.screensaver', 'idle-activation-enabled', False)
""" + self.UNLOCK, encoding="utf-8")
        for _ in range(2):  # a tree that is customised again
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
        names: dict = {"install": mock.MagicMock()}
        exec(path.read_text(encoding="utf-8"), names)  # pylint: disable=exec-used
        wizard = names["Wizard"]()
        self.assertEqual(wizard.language_questions,  # "Skip" beside the progress speaks the language that was chosen
                         ("live_installer", "progress_cancel_button", "quit", "back", "next", "restart_to_continue"))
        wizard.parallel_db = None
        wizard.return_to_partitioning()
        self.assertEqual(wizard.went_back, 1)  # partitioning itself failed: back is right
        wizard.maybe_start_installing()
        wizard.return_to_partitioning()
        self.assertEqual(wizard.went_back, 1)

        # The screen locked itself in the middle of an installation: Ubiquity only knows GNOME's lock.
        cinnamon, xfce = ("org.cinnamon.desktop.screensaver", "lock-enabled"), ("apps.light-locker", "lock-after-screensaver")
        for before, off in (({cinnamon: True}, {cinnamon: False}), ({xfce: 900}, {xfce: 0}), ({cinnamon: False}, {}), ({}, {})):
            with self.subTest(before=before):
                now, at_exit = dict(before), []
                names["gsettings"] = types.SimpleNamespace(
                    get=lambda schema, key: now.get((schema, key)),   # pylint: disable=cell-var-from-loop
                    set=lambda schema, key, value: now.__setitem__((schema, key), value))   # pylint: disable=cell-var-from-loop
                names["atexit"] = types.SimpleNamespace(
                    register=lambda function, *args: at_exit.append((function, args)))   # pylint: disable=cell-var-from-loop
                wizard.disable_screensaver()
                self.assertFalse(now.pop(("org.gnome.desktop.screensaver", "idle-activation-enabled")))
                self.assertEqual(now, {**before, **off})
                for function, args in at_exit:
                    function(*args)
                self.assertEqual(now, before)

    def test_apt_speaks_the_chosen_language(self) -> None:
        """An English installation showed "Đang chạy dpkg", 25 December 2026: the image's LANGUAGE=vi_VN:vi came back in."""
        for _ in range(2):  # a tree that is customised again
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
        plugin = types.ModuleType("plugin")
        plugin.InstallPlugin = type("InstallPlugin", (), {"install": lambda *_args, **_kwargs: 0})
        ubiquity = types.ModuleType("ubiquity")
        ubiquity.plugin = plugin
        names: dict = {}
        with mock.patch.dict(sys.modules, {"ubiquity": ubiquity, "ubiquity.plugin": plugin}):
            exec(self.files()["ubi-language.py"], names)  # pylint: disable=exec-used
        target = self.root / "target/etc/default/locale"
        target.parent.mkdir(parents=True)
        step = names["Install"]()
        parse = step._pam_env_parse_file
        step._pam_env_parse_file = lambda path: parse(f"{self.root}{path}")
        names["locale"] = mock.Mock(Error=ValueError)
        for text, before, wanted in (
                ('LANG="en_US.UTF-8"\nLANGUAGE=vi_VN:vi\nLC_TIME="vi_VN"\n', "en_US.UTF-8", "en_US.UTF-8"),
                ("LANGUAGE=vi_VN:vi\nLANG=en_US.UTF-8\n", None, None),
                ("LANG=vi_VN\nLANGUAGE=vi_VN:vi\n", "vi_VN", "vi_VN:vi"),
                ("LANG=vi_VN\n", "vi_VN", "vi_VN")):
            with self.subTest(text), mock.patch.dict(os.environ, {"LANGUAGE": before} if before else {}, clear=True):
                target.write_text(text, encoding="utf-8")
                self.assertEqual(step.install(None, mock.Mock()), 0)
                self.assertEqual(os.environ.get("LANGUAGE"), wanted)
                self.assertEqual(os.environ["LANG"], re.search('LANG="?([^"\n]*)', text)[1])
                self.assertEqual(os.environ.get("LC_TIME", ""), "vi_VN" if "LC_TIME" in text else "")

    def test_dev_stays_until_the_account_with_an_encrypted_home_is_made(self) -> None:
        """Without /dev/random ecryptfs asked for a passphrase where nobody could see it: the installation stood still, 25 December 2026."""
        path = self.root / "usr/lib/ubiquity/user-setup/user-setup-apply"
        self.assertIn("[BỎ QUA] không có user-setup-apply", self.run_hook().stdout)
        path.parent.mkdir(parents=True)
        path.write_text("#!/bin/sh\n", encoding="utf-8")
        result = self.run_hook()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("[LỖI] user-setup-apply", result.stdout)
        path.write_text("""\tif [ "$ENCRYPT_HOME" = true ]; then
\t\tumountdev=false
\t\tif [ -z "$DEV" ]; then
\t\t\tmount --bind /dev $ROOT/dev
\t\t\tumountdev=:
\t\tfi
\t\tif $umountdev; then
\t\t\tumount $ROOT/dev
\t\tfi
\tfi
\techo adduser
\tif [ "$HOME_EXISTED" ]; then
\t\ttrue
\tfi
""", encoding="utf-8")
        for _ in range(2):  # a tree that is customised again
            self.assertEqual(self.run_hook().returncode, 0)
        tools = 'mount() { echo "mount $1"; }; umount() { echo "umount $1"; }; ROOT=/t; HOME_EXISTED=; '
        for given, wanted in (("ENCRYPT_HOME=true DEV=", ["mount --bind", "mount --make-private", "adduser", "umount /t/dev"]),
                              ("ENCRYPT_HOME=true DEV=there", ["adduser"]), ("ENCRYPT_HOME=false DEV=", ["adduser"])):
            run = subprocess.run(["sh", "-ec", f"{tools}{given.replace(' ', '; ')}\n{path.read_text(encoding='utf-8')}"], capture_output=True, text=True, check=False)
            self.assertEqual((run.returncode, run.stdout.splitlines()), (0, wanted), run.stderr)

    def test_no_company_login_is_fetched_and_thrown_away(self) -> None:
        """With a network the installer put in adcli, realmd and sssd with some twenty packages, and took them out again."""
        self.assertEqual(self.run_hook().returncode, 0)
        tree = ast.parse(self.files()["install.py"])
        (keep,) = (node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "keep_ad_tools")
        space: dict = {}
        exec(compile(ast.Module([keep], []), "install.py", "exec"), space)  # install_misc is not here: a call to it is a NameError
        self.assertIsNone(space["keep_ad_tools"](None))

    def copied(self, source: Path, target: Path, md5_check: str = "true", *, blacklist: tuple[str, ...] = (),
               damage: list[str] | None = None, link: object = os.link, casper: str = "/nowhere") -> types.SimpleNamespace:
        """copy_all of the patched installer, from one folder to another, with ubiquity's own functions that write a file.
        damage: the md5 of a file with this name is wrong once, and the person presses "Try again"."""
        ubiquity = types.ModuleType("ubiquity")
        ubiquity.misc, ubiquity.osextras = mock.MagicMock(), types.SimpleNamespace(unlink_force=lambda path: Path(path).unlink(missing_ok=True))
        ubiquity.install_misc = types.ModuleType("install_misc")
        fakes = {"ubiquity": ubiquity, "apt_pkg": mock.MagicMock(), "apt": mock.MagicMock(), "apt.cache": mock.MagicMock(), "debconf": mock.MagicMock()}
        asked, percent, written = [], [], []
        with mock.patch.dict(sys.modules, fakes), mock.patch.object(sys, "path", list(sys.path)):
            exec((UBIQUITY / "install_misc-27.py").read_text(encoding="utf-8"), ubiquity.install_misc.__dict__)  # pylint: disable=exec-used
            ubiquity.install_misc.InstallBase = object
            space: dict = {"__name__": "install"}
            exec(self.files()["install.py"], space)  # pylint: disable=exec-used
        copy_file, md5 = ubiquity.install_misc.copy_file, hashlib.md5
        damaged = list(damage or [])

        def one_file(database: object, sourcepath: str, targetpath: str, check: bool) -> None:
            written.append(os.path.relpath(targetpath, target))
            wrong = [Path(sourcepath).name in damaged and (damaged.remove(Path(sourcepath).name) or True), 0]

            def hashed() -> object:
                wrong[1] += 1
                return md5(b"damaged") if wrong[0] and wrong[1] == 2 else md5()  # the second one reads the copy
            with mock.patch.object(hashlib, "md5", hashed):
                copy_file(database, sourcepath, targetpath, check)

        def answer(question: str) -> str:
            if question.endswith("/md5"):
                asked.append(question)
                return "retry"
            return md5_check
        ubiquity.install_misc.copy_file = one_file
        install = object.__new__(space["Install"])
        install.source, install.target, install.casper_path, install.blacklist = str(source), str(target), casper, set(blacklist)
        install.find_cd_kernel = lambda: None
        install.target_file = lambda *names: os.path.join(target, *names)
        install.db = types.SimpleNamespace(
            get=answer, subst=mock.Mock(), input=mock.Mock(), go=mock.Mock(),
            progress=lambda what, *rest: percent.append(rest[0]) if what == "SET" else None)
        exists = os.path.exists
        with mock.patch.object(os.path, "exists", lambda path: not str(path).startswith("/proc/") and exists(path)), \
                mock.patch.object(os, "link", link):
            install.copy_all()
        return types.SimpleNamespace(asked=asked, percent=percent, written=written)

    def test_two_names_of_one_file_stay_one_file(self) -> None:
        """The 115 names of Ubuntu 26.04's coreutils became 115 files of 11.8 MB each on every installed computer."""
        self.assertEqual(self.run_hook().returncode, 0)
        source = self.root / "source"
        (source / "usr/bin").mkdir(parents=True)
        (source / "usr/lib/many").mkdir(parents=True)
        whole = source / "usr/bin/coreutils"
        whole.write_bytes(b"x" * 100_000)
        whole.chmod(0o755)
        os.utime(whole, (1_700_000_000, 1_700_000_000))
        names = ["usr/bin/coreutils", *(f"usr/lib/many/{name}" for name in ("cat", "ls", "sleep"))]
        for name in names[1:]:
            os.link(whole, source / name)
        (source / "usr/bin/alone").write_bytes(b"y" * 10)
        (source / "usr/bin/same").write_bytes(b"y" * 10)  # the same content, but two files: they stay two

        def inodes(target: Path) -> set[int]:
            for name in names:
                found = (target / name).stat()
                self.assertEqual((found.st_size, found.st_mode & 0o7777, int(found.st_mtime)), (100_000, 0o755, 1_700_000_000), name)
                self.assertEqual((target / name).read_bytes(), whole.read_bytes())
            self.assertNotEqual((target / "usr/bin/alone").stat().st_ino, (target / "usr/bin/same").stat().st_ino)
            return {(target / name).stat().st_ino for name in names}

        def new(name: str) -> Path:
            (self.root / name).mkdir()
            return self.root / name

        for check in ("true", "false"):
            target = new(f"target-{check}")
            done = self.copied(source, target, check)
            self.assertEqual((len(inodes(target)), len(done.written)), (1, 3), check)
        # Installed again without formatting: the old names go, and a file of the old system that had two names is not written through.
        os.link(target / "usr/bin/alone", target / "usr/bin/kept-by-the-person")
        (source / "usr/bin/alone").write_bytes(b"new")
        self.copied(source, target)
        self.assertEqual((target / "usr/bin/kept-by-the-person").read_bytes(), b"y" * 10)
        self.assertEqual(len(inodes(target)), 1)
        # A copy that is damaged once: the person is asked once, and all names have the good copy.
        target = new("target-retry")
        done = self.copied(source, target, damage=[Path(name).name for name in names])
        self.assertEqual((len(done.asked), len(inodes(target))), (1, 1))
        # A name that is not copied, and a partition that knows no links: every name is there all the same.
        target = new("target-blacklist")
        self.copied(source, target, blacklist=("/usr/bin/coreutils", "/usr/lib/many/cat"))
        self.assertFalse((target / names[0]).exists() or (target / names[1]).exists())
        self.assertEqual((target / names[2]).stat().st_ino, (target / names[3]).stat().st_ino)
        target = new("target-fat")
        self.copied(source, target, link=mock.Mock(side_effect=PermissionError(1, "no links here")))
        self.assertEqual(len(inodes(target)), 4)

    def test_the_bar_counts_a_file_with_many_names_once(self) -> None:
        """filesystem.size comes from du, which counts it once: counted 115 times, the bar ran past its end."""
        self.assertEqual(self.run_hook().returncode, 0)
        source, target, casper = (self.root / name for name in ("source", "target", "casper"))
        for folder in (source, target, casper):
            folder.mkdir()
        (source / "one").write_bytes(b"x" * 1_000_000)
        for number in range(30):
            os.link(source / "one", source / f"name{number}")
        (casper / "filesystem.size").write_text(str(1_000_000), encoding="ascii")
        self.assertLessEqual(max(self.copied(source, target, casper=str(casper)).percent), 100)

    # A computer in Vietnam at 17:00 UTC. `system` is what its clock says in UTC, `rtc` what the hardware clock holds, both in
    # hours; `writes` is what the kernel puts into the hardware clock every few minutes while it follows a time server.
    CLOCK_TOOLS = {
        "hwclock": """#!/bin/sh
echo "hwclock $*" >> "$C/log"
zone=0; [ "$TZ" != Asia/Ho_Chi_Minh ] || zone=7
case " $* " in *" --localtime "*) ;; *) zone=0;; esac
case " $* " in
*" --hctosys "*) echo $(($(cat "$C/rtc") - zone)) > "$C/system"; echo no > "$C/synced";;
*" --systohc "*) echo $(($(cat "$C/system") + zone)) > "$C/rtc";;
esac
""",
        "timedatectl": """#!/bin/sh
case "$1" in show) cat "$C/synced";; set-ntp) echo "$2" > "$C/ntp";; esac
""",
        "log-output": """#!/bin/sh
shift 2; exec "$@"
""",
        "sleep": f"#!/bin/sh\nexec {shutil.which('sleep')} 0.1\n"}

    def test_windows_finds_its_clock_as_it_was(self) -> None:
        """Without a network Windows' clock was seven hours ahead after an installation: the live session takes the hardware
        clock for UTC, and the installer wrote the wrong time that came of it back."""
        self.assertEqual(self.run_hook().returncode, 0)
        tools, clock = self.root / "tools", self.root / "clock"
        tools.mkdir()
        clock.mkdir()
        for name, text in self.CLOCK_TOOLS.items():
            (tools / name).write_text(text, encoding="utf-8")
            (tools / name).chmod(0o755)
        (self.root / "confmodule").write_text(
            'db_get() { case $1 in clock-setup/utc) RET=$UTC_ANSWER;; time/zone) RET=$ZONE; [ -n "$ZONE" ] || return 10;; esac; }\n', encoding="utf-8")
        script = self.files()["clock-setup-apply"].replace("/usr/share/debconf/confmodule", str(self.root / "confmodule")).replace(
            "roots='/ /target'", f"roots='{self.root}/live {self.root}/target'").replace("/run/", f"{self.root}/run/")
        for name, windows, stays, network, before, after in (
                ("beside Windows, no network", True, True, False, (24, 24), (24, 17)),
                ("beside Windows, network", True, True, True, (17, 17), (24, 17)),
                ("Windows erased, no network", True, False, False, (24, 24), (17, 17)),
                ("Windows erased, network", True, False, True, (17, 17), (17, 17)),
                ("no Windows, no network", False, False, False, (17, 17), (17, 17)),
                ("no Windows, network", False, False, True, (17, 17), (17, 17))):
            with self.subTest(name):
                for root in ("live", "target"):
                    (self.root / root / "etc").mkdir(parents=True, exist_ok=True)
                    (self.root / root / "etc/adjtime").write_text("0.0 0 0.0\n0\nUTC\n", encoding="utf-8")
                (self.root / "run").mkdir(exist_ok=True)
                mark = self.root / "run/caramos-windows"
                mark.unlink(missing_ok=True)
                if windows:
                    mark.touch()
                for file, value in (("rtc", before[0]), ("system", before[1]), ("synced", "yes" if network else "no"), ("ntp", "true"), ("log", "")):
                    (clock / file).write_text(f"{value}\n", encoding="utf-8")
                env = {"PATH": f"{tools}:{os.environ['PATH']}", "C": str(clock), "UTC_ANSWER": "false" if stays else "true", "ZONE": "Asia/Ho_Chi_Minh"}
                for _installation in range(2):   # a second one in the same live session finds the clock as the first one left it
                    run = subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL, env=env)
                    self.assertEqual(run.returncode, 0, run.stderr)
                read = {file: (clock / file).read_text(encoding="utf-8").strip() for file in ("rtc", "system", "synced", "ntp")}
                self.assertEqual((int(read["rtc"]), int(read["system"])), after)
                self.assertEqual((self.root / "target/etc/adjtime").read_text(encoding="utf-8").splitlines()[-1], "LOCAL" if stays else "UTC")
                if stays:   # the kernel would write UTC into the hardware clock again
                    self.assertEqual((read["synced"], read["ntp"]), ("no", "false"))
        # Whatever is wrong with the clock, the installation goes on: the installer takes any other status for a failure.
        run = subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL, env=env | {"ZONE": ""})
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_the_installer_remembers_that_windows_was_there(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        source = self.files()["misc.py"].replace("/run/", f"{self.root}/run/")
        (self.root / "run").mkdir()
        tree = ast.parse(source)
        wanted = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "os_prober")
        wanted.decorator_list = []
        for line, there in (("/dev/sda1@/EFI/Microsoft/Boot/bootmgfw.efi:Windows Boot Manager:Windows:efi", True),
                            ("/dev/sda2:Ubuntu 24.04.3 LTS (24.04):Ubuntu:linux", False)):
            with self.subTest(line):
                (self.root / "run/caramos-windows").unlink(missing_ok=True)
                popen = mock.Mock(**{"return_value.communicate.return_value": (line + "\n", "")})
                names = {"re": re, "subprocess": mock.Mock(Popen=popen), "_os_prober_called": False, "_os_prober_oslist": {}, "_os_prober_osvers": {}}
                exec(compile(ast.Module([wanted], []), "misc.py", "exec"), names)
                self.assertEqual(1, len(names["os_prober"]()[0]))
                self.assertEqual((self.root / "run/caramos-windows").exists(), there)

    def test_windows_is_asked_when_its_partition_is_there_again(self) -> None:
        """"Install alongside" was missing when partman asked while the kernel read the partition table again, 26 December 2026."""
        result = self.run_hook()
        self.assertEqual(result.returncode, 0, result.stdout)
        tools = self.root / "tools"
        tools.mkdir()
        (tools / "udevadm").write_text('#!/bin/sh\necho "udevadm $*" >> "$LOG"\n', encoding="utf-8")
        (tools / "sleep").write_text('#!/bin/sh\necho "sleep $*" >> "$LOG"\n', encoding="utf-8")
        (tools / "logger").write_text("#!/bin/sh\n", encoding="utf-8")
        (tools / "ntfsresize").write_text(
            '#!/bin/sh\necho "ntfsresize $*" >> "$LOG"\n'
            '[ "$(grep -c ^ntfsresize "$LOG")" -gt "$FAILS" ] || { echo "ERROR: Failed to check mount state: No such file" >&2; exit 1; }\n'
            'echo "You might resize at 5000000000 bytes or 5000 MB (freeing 1 MB)."\n', encoding="utf-8")
        for tool in tools.iterdir():
            tool.chmod(0o755)
        script = re.sub(r"^\. /lib/.*$", "", self.files()["resize.sh"], flags=re.M) + """
open_dialog () { :; }
close_dialog () { :; }
read_line () { minsize=1000 cursize=90000000000 maxsize=90000000000; }
longint_le () { [ "$1" -le "$2" ]; }
eval "$(echo 'real () {'; sed '1,/^get_real_device ()/d;/^}/q' "$0")"
get_real_device () { real; bdev=/dev/sda3; }
get_ntfs_resize_range && echo "$minsize $cursize"
"""
        path = self.root / "ask.sh"
        path.write_text(script, encoding="utf-8")
        settle, ask = "udevadm settle --timeout=10", "ntfsresize -f -i /dev/sda3"
        for fails, said, did in ((0, "7147483648 90000000000\n", [settle, ask]),
                                 (1, "7147483648 90000000000\n", [settle, ask, "sleep 1", settle, ask]),
                                 (9, "", [settle, ask, "sleep 1", settle, ask])):  # a drive with a real fault: not offered
            with self.subTest(fails=fails):
                log = self.root / "log"
                log.write_text("", encoding="utf-8")
                run = subprocess.run(["sh", str(path)], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, cwd=self.root,
                                     env={"PATH": f"{tools}:{os.environ['PATH']}", "LOG": str(log), "FAILS": str(fails), "dev": "/x"})
                self.assertEqual((run.stdout, run.returncode), (said, 0 if said else 1), run.stderr)
                self.assertEqual(log.read_text(encoding="utf-8").splitlines(), did)

    def test_no_way_back_while_the_system_is_copied(self) -> None:
        """"Back" on the page after the partitions broke an installation that had begun, 26 December 2026."""
        path = self.root / "usr/lib/ubiquity/ubiquity/frontend/gtk_ui.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.GTK_UI + self.UNLOCK, encoding="utf-8")
        for _ in range(2):  # a tree that is customised again
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
        names: dict = {"os": types.SimpleNamespace(environ={})}
        exec(path.read_text(encoding="utf-8"), names)  # pylint: disable=exec-used
        pages = ["language", "console-setup", "prepare", "partman", "timezone", "usersetup"]
        back = {}
        for index, page in enumerate(pages):
            wizard = types.SimpleNamespace(pagesindex=index, pages=[types.SimpleNamespace(module=types.SimpleNamespace(NAME=name)) for name in pages],
                                           allow_go_backward=lambda allowed, page=page: back.update({page: allowed}))
            names["Wizard"].set_page(wizard)
        self.assertEqual(back, {"language": False, "console-setup": True, "prepare": True, "partman": True,
                                "timezone": False, "usersetup": False})

    # The parts of gtk_ui.py that the hook changes, the same in ubiquity 24.04 and 26.04.
    GTK_UI = """class Wizard:
    def __init__(self):
        self.language_questions = ('live_installer', 'quit')

    def maybe_start_installing(self):
        # Start the actual install
        dbfilter = install.Install(self, db=self.parallel_db)
        # if self.installing and not self.installing_no_return:

    def disable_screensaver(self):
        gsettings.set('org.gnome.desktop.screensaver', 'idle-activation-enabled', False)
"""
    # set_page, and the end of unlock_environment.
    UNLOCK = """
    def set_page(self):
        if self.pagesindex == 0:
            self.allow_go_backward(False)
        elif 'partman' in [page.module.NAME for page in
                           self.pages[:self.pagesindex - 1]]:
            # We're past partitioning.  Unless the install fails, there is no
            # going back.
            self.allow_go_backward(False)
        elif 'UBIQUITY_AUTOMATIC' not in os.environ:
            self.allow_go_backward(True)

    def unlock_environment(self):
        if not self.oem_user_config:
            self.quit.show()
        f = Gdk.WMFunction.RESIZE | Gdk.WMFunction.MAXIMIZE | \\
            Gdk.WMFunction.MOVE | Gdk.WMFunction.CLOSE
        if 'UBIQUITY_ONLY' not in os.environ:
            f |= Gdk.WMFunction.MINIMIZE
        self.refresh()
"""

    @staticmethod
    def journal(version: tuple[int, int] = (1, 1), flags: int = 2, in_use: int = 0, lsn: int = 9,
                older: tuple[tuple[int, int], int] | None = None) -> bytes:
        """The start of $LogFile: two restart pages, the second one with a smaller number when older is its version and flags."""
        def page(number: int, version: tuple[int, int], flags: int) -> bytes:
            head = struct.pack("<4sHHQIIHhhH", b"RSTR", 30, 9, 0, 4096, 4096, 0x30, version[1], version[0], 0)
            return (head.ljust(0x30, b"\0") + struct.pack("<QHHHH", number, 1, 0xffff, in_use, flags)).ljust(4096, b"\0")
        return page(lsn, version, flags) + page(lsn - 1, *(older or (version, flags))) + b"\xff" * 8192

    def windows(self, **files: bytes) -> str:
        """caramos_windows_state of the patched installer, for a partition with this hiberfil.sys and this journal."""
        fake = self.root / "fake"
        shutil.rmtree(fake, ignore_errors=True)
        fake.mkdir()
        for name, content in files.items():
            (fake / name).write_bytes(content)
        tool = fake / "ntfscat"
        tool.write_text(f"""#!/bin/sh
[ "$1 $2" = "-f /dev/sda3" ] || exit 9
case "$3 $4" in
    "/hiberfil.sys ") file=hiberfil ;;
    "-i 2") file=log ;;
    *) exit 9 ;;
esac
[ -e {fake}/$file ] || {{ echo "ERROR: Couldn't open inode" >&2; exit 1; }}
cat {fake}/$file
""", encoding="utf-8")
        tool.chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": f"{fake}:{os.environ['PATH']}"}):
            return self.windows_functions()["caramos_windows_state"]("/dev/sda3")

    def windows_functions(self) -> dict:
        tree = ast.parse(self.files()["ubi-partman.py"])
        wanted = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name.startswith("caramos_")]
        names: dict = {"os": os, "misc": types.SimpleNamespace(raised_privileges=contextlib.nullcontext)}
        exec(compile(ast.Module(body=wanted, type_ignores=[]), "ubi-partman.py", "exec"), names)  # pylint: disable=exec-used
        return names

    def test_whether_windows_is_done_with_its_partition(self) -> None:
        """The installer shrank a Windows 11 that was only asleep, and it woke up with its old map of the disk, 26 December 2026."""
        for _ in range(2):  # a tree that is customised again
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
        big = b"\0" * 3_000_000
        done = self.journal()
        for wanted, files in (
                ("", {"log": done}),  # a drive without hiberfil.sys
                ("", {"hiberfil": big, "log": done}), ("", {"hiberfil": b"wake" + big, "log": done}),
                ("", {"log": b"\xff" * 16384}),  # as ntfsresize and mkntfs leave it
                ("", {"log": self.journal(flags=0, in_use=0xffff)}),
                ("", {"log": self.journal(older=((2, 0), 0))}),  # only the later page counts
                ("asleep", {"hiberfil": b"HIBR" + big, "log": done}), ("asleep", {"hiberfil": b"hibr" + big, "log": done}),
                ("asleep", {"log": self.journal((2, 0))}),  # D: of a Windows that sleeps
                ("asleep", {"log": self.journal(flags=0)}),  # a power cut
                ("asleep", {"log": self.journal((2, 0), older=((1, 1), 2))}),
                ("check", {}), ("check", {"hiberfil": big}), ("check", {"log": done[:4096]}),
                ("check", {"log": b"\0" * 16384}), ("check", {"log": b"BAAD" + b"\xfe" * 16380})):
            with self.subTest(wanted=wanted, files={name: content[:4] for name, content in files.items()}):
                self.assertEqual(self.windows(**files), wanted)
        with mock.patch.dict(os.environ, {"PATH": str(self.root / "nothing")}):  # no tool at all: no crash
            self.assertEqual(self.windows_functions()["caramos_windows_state"]("/dev/sda3"), "check")

    def test_the_page_beside_a_sleeping_windows_does_not_go_on(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        source = self.files()["ubi-partman.py"]
        tree = ast.parse(source)
        (method,) = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "initialize_resize_mode"]
        gb = 10 ** 9

        def page(state: str, locale: str, fs: str = "ntfs", least: int = 20 * gb) -> tuple[str, bool, bool, list[str]]:
            """What the page says, whether the divider is there, whether one can go on, and the partitions looked at."""
            looked: list[str] = []
            said, shown, onward = [""], [], []
            names = self.windows_functions()
            names |= {"re": re, "caramos_windows_state": lambda path: looked.append(path) or state}
            names["misc"] = types.SimpleNamespace(install_size=lambda: 15 * gb, find_in_os_prober=lambda path: "Windows 11",
                                                  format_size=lambda size: f"{size / gb:.1f} GB")
            label = mock.MagicMock(set_text=lambda text: said.__setitem__(0, text), get_text=lambda: said[0])
            controller = types.SimpleNamespace(get_string=lambda name: "Kéo để chia", allow_go_forward=onward.append, dbfilter=None,
                                               _wizard=types.SimpleNamespace(locale=locale))
            box = types.SimpleNamespace(set_current_page=lambda number: None, show=lambda: shown.append(True), hide=lambda: shown.append(False))
            ui = mock.MagicMock(controller=controller, part_auto_allocate_label=label, partition_container=box,
                                extra_options={"resize": {"=dev=sda": ("choice", least, 50 * gb, 30 * gb, "/dev/sda3", 64 * gb, fs)}},
                                get_current_disk_partman_id=lambda: "=dev=sda")
            exec(compile(ast.Module(body=[method], type_ignores=[]), "ubi-partman.py", "exec"), names)  # pylint: disable=exec-used
            names["initialize_resize_mode"](ui)
            return said[0], shown[-1], onward[-1], looked

        self.assertEqual(page("", "vi_VN.UTF-8"), ("Kéo để chia", True, True, ["/dev/sda3"]))
        self.assertEqual(page("asleep", "vi_VN.UTF-8", fs="ext4"), ("Kéo để chia", True, True, []))  # beside another Linux: not looked at
        text, *rest = page("asleep", "vi_VN.UTF-8")
        self.assertEqual(rest, [False, False, ["/dev/sda3"]])
        for words in ("Windows chưa tắt hẳn", "bấm Khởi động lại (Restart), đừng bấm Tắt máy (Shut down)", "Chưa có gì trên ổ đĩa bị thay đổi."):
            self.assertIn(words, text)
        text, *rest = page("asleep", "en_US.UTF-8")
        self.assertEqual(rest[:2], [False, False])
        self.assertIn("choose Restart (not Shut down)", text)
        self.assertIn("Windows cần kiểm tra lại ổ đĩa này", page("check", "vi_VN.UTF-8")[0])
        text, *rest = page("asleep", "vi_VN.UTF-8", least=60 * gb)  # too little space as well: both are done in Windows, so both are said
        self.assertEqual(rest[:2], [False, False])
        self.assertIn("còn quá ít chỗ trống", text)
        self.assertIn("Windows chưa tắt hẳn", text)

    def test_a_sleeping_windows_is_not_made_smaller_by_hand(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        source = self.files()["ubi-partman.py"]
        self.assertIn("allow_go_forward(True)\n        self.controller.go_forward()\n", source)  # the link to the page of own partitions
        start = source.index("            # CaramOS: the same for a partition made smaller by hand\n")
        end = source.index("                self.controller.dbfilter.edit_partition(devpart, **edits)\n", start)
        body = textwrap.dedent(source[start:end] + "                self.controller.dbfilter.edit_partition(devpart, **edits)\n")

        def edited(state: str, size: str | None, fs: str = "ntfs", ask: object = lambda wizard, stay: True) -> tuple[list[dict], list[str]]:
            edits: list[dict] = []
            said: list[str] = []
            wizard = types.SimpleNamespace(locale="vi_VN.UTF-8", error_dialog=lambda title, text, fatal: said.append(f"{fatal} {text}"))
            controller = types.SimpleNamespace(_wizard=wizard, get_string=lambda name: name, allow_change_step=lambda allowed: None,
                                               dbfilter=types.SimpleNamespace(edit_partition=lambda devpart, **new: edits.append(new),
                                                                              partition_cache={"C": {"parted": {"fs": "BitLocker", "path": "/dev/sda4"}}}))
            names = self.windows_functions() | {"caramos_windows_state": lambda path: state, "caramos_go_on_beside": ask}
            exec("def edit(self, devpart, partition, size, method, fmt, mountpoint):\n" + textwrap.indent(body, "    "), names)  # pylint: disable=exec-used
            names["edit"](types.SimpleNamespace(controller=controller), "x", {"parted": {"fs": fs, "path": "/dev/sda3"}}, size, None, None, "/data")
            return edits, said

        self.assertEqual(edited("asleep", "30000.0")[0], [])
        # Another file system: partman writes that at once, with every deletion before it, so a sleeping Windows is asked about here.
        asked: list[object] = []
        self.assertEqual(edited("", "30000.0", "fat32", lambda wizard, stay: asked.append(stay)), ([], []))
        self.assertEqual(asked, [[("/dev/sda4", "BitLocker")]])
        (text,) = edited("asleep", "30000.0")[1]
        self.assertTrue(text.startswith("False Windows chưa tắt hẳn nên chưa đổi cỡ phân vùng /dev/sda3 được."), text)
        for state, size, fs in (("", "30000.0", "ntfs"), ("asleep", None, "ntfs"), ("asleep", "30000.0", "ext4")):
            edits, said = edited(state, size, fs)
            self.assertEqual((len(edits), said), (1, []))

    def test_a_sleeping_windows_that_stays_is_asked_about(self) -> None:
        """It remembers every drive as it was: CaramOS in free space, in place of D: or on another disk is asked about first."""
        self.assertEqual(self.run_hook().returncode, 0)
        tree = ast.parse(self.files()["ubi-partman.py"])
        (method,) = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "plugin_on_next_clicked"]
        go_on, go_back = "ubiquity/text/continue", "ubiquity/text/go_back"

        def installs(choice: str, answer: str | None = go_back, *, disks: int = 1, erased: str = "=dev=sda", free: bool = False,
                     asleep: tuple[str, ...] = ("/dev/sda3",), locale: str = "vi_VN.UTF-8",
                     methods: dict[str, str] | None = None, kind: str = "ntfs") -> tuple[bool, list[str], list[str]]:
            """Whether "Install now" goes on, the partitions looked at, and what was asked."""
            looked: list[str] = []
            asked: list[str] = []
            names = self.windows_functions()

            def sleeps(path: str) -> bool:
                looked.append(path)
                return path in asleep

            names["caramos_windows_sleeps"] = sleeps
            names["caramos_partition_path"] = lambda partition: partition["parted"]["path"]
            wizard = types.SimpleNamespace(locale=locale, question_dialog=lambda title, text, options: asked.append(text) or answer)
            part = types.SimpleNamespace
            layout = {"=dev=sda": [part(device="/dev/sda1", filesystem="fat32"), part(device="/dev/sda3", filesystem=kind),
                                   part(device="free", filesystem="free")], "=dev=sdb": [part(device="/dev/sdb1", filesystem="ntfs")]}
            cache = {path: {"parted": {"path": path, "fs": kind if path == "/dev/sda3" else "ntfs"}} | ({"method": method} if method else {})
                     for path, method in (methods or {"/dev/sda3": "", "/dev/sdb1": ""}).items()}
            cache["new"] = {"parted": {"path": "/dev/sda4", "fs": "ext4"}, "method": "format"}
            cache["free"] = {}
            ui = mock.MagicMock(extra_options={"use_device": ("x", {f"disk {n}": () for n in range(disks)})} | ({"biggest_free": ()} if free else {}),
                                disk_layout=layout, should_show_bitlocker_page=lambda: False, get_current_disk_partman_id=lambda: erased)
            for name in ("reuse_partition", "replace_partition", "resize_use_free", "custom_partitioning", "use_zfs", "use_device", "use_crypto"):
                getattr(ui, name).get_active.return_value = name == choice
            ui.current_page = ui.page_advanced if choice == "custom_partitioning" else ui.page_auto if disks > 1 else ui.page_ask
            ui.recovery_key_location.get_text.return_value = ""
            ui.controller._wizard = wizard
            ui.controller.dbfilter.partition_cache = cache
            exec(compile(ast.Module(body=[method], type_ignores=[]), "ubi-partman.py", "exec"), names)  # pylint: disable=exec-used
            return not names["plugin_on_next_clicked"](ui), looked, asked

        for choice, how in (("custom_partitioning", {}), ("replace_partition", {}), ("resize_use_free", {"free": True}),
                            ("use_device", {"disks": 2, "erased": "=dev=sdb"})):
            with self.subTest(choice=choice):
                for answer, wanted in ((go_back, False), (None, False), (go_on, True)):
                    onward, _looked, asked = installs(choice, answer, **how)
                    self.assertEqual((onward, len(asked)), (wanted, 1))
                    self.assertIn("Windows trên /dev/sda3 chỉ đang ngủ", asked[0])
                self.assertIn("The Windows on /dev/sda3 is only asleep", installs(choice, locale="en_US.UTF-8", **how)[2][0])
                self.assertEqual(installs(choice, asleep=(), **how)[::2], (True, []))  # Windows was restarted: nothing is asked
                # Nobody can look into BitLocker: the person says how Windows was closed.
                for answer, wanted in ((go_back, False), (None, False), (go_on, True)):
                    onward, looked, asked = installs(choice, answer, asleep=(), kind="BitLocker", **how)
                    self.assertEqual((onward, len(asked), "/dev/sda3" in looked), (wanted, 1, False))
                    self.assertIn("Ổ /dev/sda3 được khóa bằng BitLocker", asked[0])
                self.assertIn("/dev/sda3 is locked with BitLocker", installs(choice, asleep=(), kind="BitLocker", locale="en_US.UTF-8", **how)[2][0])
        # The disk of Windows is erased: only the others are looked at. The only disk to choose is not that of Windows: the USB image may lie on it.
        self.assertEqual(installs("use_device"), (True, ["/dev/sdb1"], []))
        self.assertEqual(installs("use_device", kind="BitLocker"), (True, ["/dev/sdb1"], []))
        self.assertEqual([len(part_) for part_ in installs("use_device", erased="=dev=sdb")[1:]], [1, 1])
        self.assertEqual(installs("use_device", disks=2), (True, ["/dev/sdb1"], []))
        # Own partitions: Windows itself is formatted, or used as something else.
        for method_ in ("format", "swap"):
            self.assertEqual(installs("custom_partitioning", methods={"/dev/sda3": method_}), (True, [], []))

    def test_the_partition_is_found_by_its_place(self) -> None:
        """partman counts logical partitions anew after a deletion that is not written yet."""
        self.assertEqual(self.run_hook().returncode, 0)
        find = self.windows_functions()["caramos_partition_path"]
        for name, sectors in (("sda1", 2048), ("sda6", 206848)):
            (self.root / name).mkdir()
            (self.root / name / "start").write_text(f"{sectors}\n", encoding="ascii")
        partition = {"parent": "/dev/sda", "id": f"{206848 * 512}-99999999999", "parted": {"path": "/dev/sda5"}}
        with mock.patch("glob.glob", lambda pattern: [str(self.root / name / "start") for name in ("sda1", "sda6")]):
            self.assertEqual(find(partition), "/dev/sda6")
            self.assertEqual(find(partition | {"id": "1-2"}), "/dev/sda5")
            self.assertEqual(find({"parted": {"path": "/dev/sda5"}}), "/dev/sda5")

    def test_going_back_from_the_last_question_can_quit_again(self) -> None:
        """"Quit" and the window's X were gone for good after "Go back" in the last box, 26 December 2026."""
        path = self.root / "usr/lib/ubiquity/ubiquity/frontend/gtk_ui.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.GTK_UI + self.UNLOCK, encoding="utf-8")
        for _ in range(2):  # a tree that is customised again
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(path.read_text(encoding="utf-8").count("self.live_installer.get_window().set_functions(f)"), 1)
        lines = self.files()["ubi-partman.py"].partition("        # CaramOS: nothing has begun yet, so the person can quit again\n")[2].splitlines()[:4]
        for installing, wanted in ((True, ["unlocked"]), (False, [])):
            did: list[str] = []
            frontend = types.SimpleNamespace(installing=installing, unlock_environment=lambda did=did: did.append("unlocked"))
            exec(textwrap.dedent("\n".join(lines)), {"self": types.SimpleNamespace(frontend=frontend)})  # pylint: disable=exec-used
            self.assertEqual((did, frontend.installing), (wanted, False))

    def test_an_image_without_ntfscat_stops(self) -> None:
        (self.root / "usr/bin/ntfscat").unlink()
        result = self.run_hook()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("[LỖI] thiếu ntfscat", result.stdout)

    def test_our_words_name_the_button_as_it_is_called(self) -> None:
        self.assertEqual(hook("0250").count('chọn "Tự chia ổ đĩa" để'), 2)

    BITLOCKER_UI = """<?xml version="1.0" encoding="UTF-8"?>
<interface>
      <object class="GtkBox" id="using_bitlocker">
        <child>
          <object class="GtkLabel" id="label_using_bitlocker">
            <property name="visible">True</property>
          </object>
          <packing>
            <property name="position">0</property>
          </packing>
        </child>
        <child>
          <object class="GtkImage" id="bitlocker_qrcode">
            <property name="pixbuf">../pixmaps/qr-help-ubuntu-com-bitlocker.png</property>
          </object>
          <packing>
            <property name="position">1</property>
          </packing>
        </child>
      </object>
</interface>
"""

    def test_windows_is_called_windows(self) -> None:
        """os-prober names only the boot loader on UEFI: "Windows Boot Manager" stood on every page."""
        self.assertEqual(self.run_hook().returncode, 0)
        methods = [node for node in ast.parse(self.files()["misc.py"]).body
                   if isinstance(node, ast.FunctionDef) and node.name in ("os_prober", "grub_options")]
        for method in methods:
            method.decorator_list = []
        found = ("/dev/sda1@/EFI/Microsoft/Boot/bootmgfw.efi:Windows Boot Manager:Windows:efi\n/dev/sdb1:Windows 7 (loader):Windows:chain\n"
                 "/dev/sda5:Linux Mint 22.3 (22.3):Linux Mint:linux\n/dev/sda6:CaramOS 1.7.0 Cinnamon (1.7.0):CaramOS:linux\n")
        names: dict = {"re": re, "open": mock.mock_open(), "_os_prober_oslist": {}, "_os_prober_osvers": {},
                       "_os_prober_called": False, "subprocess": types.SimpleNamespace(PIPE=None, Popen=lambda *_a, **_k: types.SimpleNamespace(communicate=lambda: (found, "")))}
        exec(compile(ast.Module(body=methods, type_ignores=[]), "misc.py", "exec"), names)  # pylint: disable=exec-used
        self.assertEqual(names["os_prober"]()[0], {"/dev/sda1": "Windows", "/dev/sdb1": "Windows 7", "/dev/sda5": "Linux Mint 22.3",
                                                    "/dev/sda6": "CaramOS 1.7.0 Cinnamon"})
        # The page of own partitions asks os-prober again, for its column "System".
        parted = mock.MagicMock()
        parted.PartedServer().disks.return_value = ["=dev=sda"]
        parted.PartedServer().partitions.return_value = [("1", "1-2", "3", "primary", "fat32", "/dev/sda1", "")]
        with mock.patch.dict(sys.modules, {"ubiquity": parted, "ubiquity.parted_server": parted}):
            names.update(open=mock.mock_open(read_data="1"), os=mock.MagicMock(), format_size=str)
            names["os"].path.exists.return_value = False
            self.assertEqual(names["grub_options"]()[-1], ["/dev/sda1", "Windows"])

    def words_about(self, function: str, locale: str, *, holds: bool = True, fs: str = "ntfs", esp: str = "Windows", disks: int = 1,
                    erase: bool = True, second: str = "", replaced: tuple[str, ...] = (), **more: bool):
        """What caramos_resize_words or caramos_erase_words says about a disk with this Windows."""
        names = self.windows_functions()
        found = {"/dev/sda1": esp, "/dev/sda4": "Windows Recovery Environment", "/dev/sda5": second}
        names["misc"].os_prober = lambda: (found if esp else {}, {})
        names["misc"].find_in_os_prober = lambda device: found.get(device, "")
        names["misc"].format_size = lambda size: f"{size / 10 ** 9:.1f} GB"
        names["caramos_ntfs_read"] = lambda path, size, *what: b"regf" if holds and path == "/dev/sda3" else b""
        part = types.SimpleNamespace
        layout = [part(device="/dev/sda1", filesystem="fat32"), part(device="/dev/sda3", filesystem=fs),
                  part(device="/dev/sda4", filesystem="ntfs"),
                  part(device="/dev/sda5", filesystem="ext4"), part(device="free", filesystem="free")]
        use_device = {f"disk {n}": (f"/var/lib/partman/devices/=dev=sd{'ab'[n]}", 68719476736) for n in range(disks)}
        ui = part(get_current_disk_partman_id=lambda: "=dev=sda", disk_layout={"=dev=sda": layout, "=dev=sdb": []},
                  extra_options={"use_device": ("x", use_device), "resize": {"=dev=sda": ("key", 1, 3, 2, "/dev/sda3", 9, fs)},
                                 "replace_paths": list(replaced)}, replace_partition=part(get_active=lambda: bool(replaced)),
                  use_device=part(get_active=lambda: erase), use_zfs=part(get_active=lambda: False))
        return names[function](ui, part(locale=locale), **more)

    def test_what_is_said_before_windows_gets_smaller(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        title, text = self.words_about("caramos_resize_words", "vi_VN.UTF-8")
        self.assertEqual(title, "Bắt đầu chia ổ đĩa?")
        self.assertIn("Ổ của Windows sẽ nhỏ lại để có chỗ cho CaramOS.", text)
        self.assertIn("\n\nĐã bắt đầu thì không dừng lại giữa chừng được.", text)
        title, text = self.words_about("caramos_resize_words", "en_US.UTF-8")
        self.assertEqual(title, "Start dividing the disk?")
        self.assertIn("The Windows drive will get smaller", text)
        # No Windows there: the partition by its name. Another language: the words of the installer.
        self.assertIn("Phân vùng /dev/sda3 sẽ nhỏ lại", self.words_about("caramos_resize_words", "vi", holds=False, esp="")[1])
        self.assertIn("/dev/sda3 will get smaller", self.words_about("caramos_resize_words", "C.UTF-8", fs="ext4")[1])
        self.assertIsNone(self.words_about("caramos_resize_words", "de_DE.UTF-8"))

    def test_the_last_question_names_what_is_erased(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        erase = "caramos_erase_words"
        self.assertEqual(self.words_about(erase, "vi_VN"),
                         ("Xóa hết ổ đĩa này?", "Windows cùng mọi tệp trên ổ (68,7 GB) sẽ mất và không lấy lại được."))
        self.assertEqual(self.words_about(erase, "en_US.UTF-8"),
                         ("Erase this whole disk?", "Windows and every file on this disk (68.7 GB) will be gone for good."))
        self.assertIn("trên ổ /dev/sda (68,7 GB)", self.words_about(erase, "vi", disks=2)[1])
        self.assertIn("every file on /dev/sda (68.7 GB)", self.words_about(erase, "en", disks=2)[1])
        # Behind BitLocker there is a Windows too, also where os-prober finds no loader.
        self.assertIn("Windows cùng mọi tệp", self.words_about(erase, "vi", fs="BitLocker", esp="")[1])
        # Asked before partman writes, a disk without a system that is known needs words too: Linux in LVM has no name there.
        self.assertEqual(self.words_about(erase, "vi", esp="", early=True)[1], "Mọi thứ trên ổ (68,7 GB) sẽ mất và không lấy lại được.")
        self.assertEqual(self.words_about(erase, "en", esp="", early=True)[1], "Everything on this disk (68.7 GB) will be gone for good.")
        for how in ({"esp": ""}, {"erase": False}, {"locale": "de_DE.UTF-8"}):  # no system, not the whole disk, another language
            with self.subTest(**how):
                self.assertIsNone(self.words_about(erase, **{"locale": "vi", **how}))

    def test_the_last_question_names_the_system_that_is_replaced(self) -> None:
        """It said only "partition #3 of SCSI1 (0,0,0) (sda) as ext4", 27 December 2026."""
        self.assertEqual(self.run_hook().returncode, 0)
        replace = {"second": "CaramOS 1.5.4 Xfce", "replaced": ("/dev/sda5",), "erase": False}
        self.assertEqual(self.words_about("caramos_erase_words", "vi_VN", **replace),
                         ("Xóa CaramOS 1.5.4 Xfce?", "CaramOS 1.5.4 Xfce cùng mọi tệp trong đó (phân vùng /dev/sda5) sẽ mất và không lấy lại được."))
        self.assertEqual(self.words_about("caramos_erase_words", "en_US.UTF-8", **replace),
                         ("Erase CaramOS 1.5.4 Xfce?", "CaramOS 1.5.4 Xfce and every file in it (partition /dev/sda5) will be gone for good."))
        # No name, another language, or the question before partman writes, which is about LVM: the words of the installer.
        for how in ({"second": ""}, {"locale": "de_DE.UTF-8"}, {"early": True}, {"replaced": ("/dev/sda5", "/dev/sda9")}):
            with self.subTest(**how):
                self.assertIsNone(self.words_about("caramos_erase_words", **{"locale": "vi", **replace, **how}))

    def test_several_systems_are_named_in_one_sentence(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        names = self.windows_functions()["caramos_names"]
        for systems, wanted in ((["Windows"], "Windows"), (["Windows", "Ubuntu"], "Windows và Ubuntu"),
                                (["Windows", "Ubuntu", "CaramOS 1.7.0"], "Windows, Ubuntu và CaramOS 1.7.0")):
            self.assertEqual(names(systems), wanted)
        layout = {"esp": "Windows", "second": "CaramOS 1.7.0"}
        self.assertIn("Windows và CaramOS 1.7.0 cùng mọi tệp", self.words_about("caramos_erase_words", "vi", **layout)[1])
        self.assertIn("Windows, CaramOS 1.7.0 and every file", self.words_about("caramos_erase_words", "en", **layout)[1])

    def test_a_damaged_medium_asks_in_vietnamese(self) -> None:
        """The three buttons were English in every language. What the installer gets as the answer stays."""
        self.assertEqual(self.run_hook().returncode, 0)
        tree = ast.parse(self.files()["components-install.py"])
        run = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "run")
        names: dict = {"FilteredCommand": None}
        exec(compile(ast.Module(body=[run], type_ignores=[]), "install.py", "exec"), names)  # pylint: disable=exec-used
        vietnamese, english = ("Dừng cài đặt", "Thử lại", "Bỏ qua tệp này"), ("Abort", "Retry", "Skip")
        for locale, words in (("vi_VN.UTF-8", vietnamese), ("en_US.UTF-8", english), ("de_DE.UTF-8", english)):
            for pressed, answer in ((0, "abort"), (1, "retry"), (2, "skip"), (None, "abort")):
                with self.subTest(locale=locale, pressed=pressed):
                    dialog = mock.Mock(side_effect=lambda _title, _text, options, use_templates, pressed=pressed:
                                       None if pressed is None else options[pressed])
                    page = mock.Mock(frontend=types.SimpleNamespace(locale=locale, question_dialog=dialog))
                    self.assertTrue(names["run"](page, "critical", "ubiquity/install/copying_error/md5"))
                    self.assertEqual(dialog.call_args.args[2], words)
                    page.preseed.assert_called_once_with("ubiquity/install/copying_error/md5", answer)

    def test_the_words_reach_the_questions(self) -> None:
        """Both questions are asked with our words, and with those of the installer where there are none of ours."""
        self.assertEqual(self.run_hook().returncode, 0)
        source = self.files()["ubi-partman.py"]
        for start, name in (("                    title, text = caramos_resize_words(", "caramos_resize_words"),
                            ("            title = self.description(question)\n            if self.autopartition_question", "caramos_erase_words")):
            self.assertEqual(source.count(start), 1)
            lines = start + source.partition(start)[2].partition("if response ==")[0].rstrip(" ")  # to the answer
            for ours, wanted in ((("T", "X"), ("T", "X")), (None, ("title", "text"))):
                asked: list = []
                question = types.SimpleNamespace(
                    description=lambda _q: "title", extended_description=lambda _q: "text", ui=None, autopartition_question="x", caramos_agreed=False,
                    frontend=types.SimpleNamespace(question_dialog=lambda title, text, _options, asked=asked: asked.append((title, text))))
                exec(textwrap.dedent(lines), {"self": question, "question": "q", "description": "text",  # pylint: disable=exec-used
                                              name: lambda _ui, _wizard, ours=ours: ours})
                self.assertEqual(asked, [wanted])

    def test_the_page_about_bitlocker(self) -> None:
        """It sent the person to a page of Ubuntu, with a picture that cannot be read on dark."""
        page = self.root / "usr/share/ubiquity/gtk/stepPartAsk.ui"
        page.write_text(self.BITLOCKER_UI, encoding="utf-8")
        for _ in range(2):  # a tree that is customised again
            result = self.run_hook()
            self.assertEqual(result.returncode, 0, result.stdout)
        root = ElementTree.parse(page).getroot()
        self.assertEqual([node.get("id") for node in root.iter("object")], ["using_bitlocker", "label_using_bitlocker"])
        space: dict = {}
        with mock.patch.dict(sys.modules, {"ubiquity": mock.MagicMock()}):
            exec(compile(self.files()["i18n.py"], "i18n.py", "exec"), space)  # pylint: disable=exec-used
        space["get_translations"] = lambda: {f"ubiquity/text/{name}": {"c": "old", "de": "alt"} for name in ("bitlocker_header", "label_using_bitlocker")}
        for language, header, words in (("vi_VN.UTF-8", "Tắt BitLocker trước đã", "Nên lưu sẵn khóa khôi phục (48 số)"),
                                        ("en_GB.UTF-8", "Turn off BitLocker first", "Save your 48-digit recovery key first."),
                                        ("c", "Turn off BitLocker first", "Save your 48-digit"), (None, "Turn off BitLocker first", "Save your")):
            self.assertEqual(space["get_string"]("ubiquity/text/bitlocker_header", language), header)
            text = space["get_string"]("label_using_bitlocker", language)
            self.assertIn(f"\n\n{words}", text)
            self.assertNotIn("http", text)
            ElementTree.fromstring(f"<markup>{text}</markup>")  # Pango reads it
        self.assertEqual(space["get_string"]("label_using_bitlocker", "de_DE.UTF-8"), "alt")
        page.write_text(self.BITLOCKER_UI.replace("packing>", "place>"), encoding="utf-8")
        self.assertEqual(self.run_hook().returncode, 1)

    def test_own_partitions_beside_bitlocker(self) -> None:
        """The page says what Windows will ask for later, only on a disk with BitLocker."""
        self.assertEqual(self.run_hook().returncode, 0)
        method = next(node for node in ast.walk(ast.parse(self.files()["ubi-partman.py"])) if isinstance(node, ast.FunctionDef)
                      and node.name == "show_page_advanced" and len(node.body) > 1)
        gtk = mock.MagicMock()
        names = self.windows_functions()
        exec(compile(ast.Module(body=[method], type_ignores=[]), "ubi-partman.py", "exec"), names)  # pylint: disable=exec-used
        part = types.SimpleNamespace
        for locale, words in (("vi_VN.UTF-8", "Ổ Windows đang khóa bằng BitLocker. Bạn nên lưu sẵn khóa khôi phục"),
                              ("en_US.UTF-8", "Your Windows drive is locked with BitLocker. Save its 48-digit recovery key")):
            page = mock.MagicMock()
            ui = part(page_advanced=page, controller=part(_wizard=part(locale=locale)))
            with mock.patch.dict(sys.modules, {"gi": gtk, "gi.repository": gtk}):
                names["show_page_advanced"](ui)  # no layout yet
                ui.disk_layout = {"=dev=sda": [part(filesystem="ntfs")]}
                names["show_page_advanced"](ui)
                self.assertFalse(hasattr(ui, "caramos_bitlocker"))
                ui.disk_layout["=dev=sda"].append(part(filesystem="BitLocker"))
                for _ in range(2):
                    names["show_page_advanced"](ui)
                page.get_child().attach.assert_called_once()
                self.assertTrue(ui.caramos_bitlocker.set_text.call_args[0][0].startswith(words))
                ui.caramos_bitlocker.set_visible.assert_called_with(True)
                ui.disk_layout = {}
                names["show_page_advanced"](ui)
                ui.caramos_bitlocker.set_visible.assert_called_with(False)

    def test_an_older_caramos_is_found_and_named(self) -> None:
        """partman offered to replace Linux Mint only: beside an older CaramOS there was "erase the whole disk"."""
        self.assertEqual(self.run_hook().returncode, 0)
        base = self.root / "base.sh"
        base.write_text('NL="\n"\nTAB="\t"\nDEVICES="$T/devices"\ndb_get () { return 1; }\ndb_subst () { :; }\ndb_metaget () { RET=words; }\n'
                        'open_dialog () { exec 6< "$T/partitions"; }\nclose_dialog () { :; }\nread_line () { read -r "$@" <&6; }\nhumandev () { echo "$1"; }\n'
                        'mount () { cp -r "$3/." "$4/"; }\ngrub-mount () { return 1; }\numount () { :; }\nblockdev () { :; }\n', encoding="utf-8")
        (self.root / "devices/=dev=sda").mkdir(parents=True)
        script = (self.root / self.PLACES["25replace/choices"]).read_text(encoding="utf-8").replace("/lib/partman/lib/base.sh", str(base))
        for system, wanted in (("CaramOS", True), ("LinuxMint", True), ("Ubuntu", False)):
            with self.subTest(system=system):
                disk = self.root / f"disk-{system}"
                (disk / "etc").mkdir(parents=True)
                (disk / "etc/lsb-release").write_text(f"DISTRIB_ID={system}\nDISTRIB_RELEASE=1.7.0\n", encoding="ascii")
                (self.root / "partitions").write_text(f"5 100-200 100 primary ext4 {disk} x\n\n", encoding="utf-8")
                # dash has no function with "-" in its name: grub-mount is not found there, as on an image without it
                run = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL,
                                     env={"PATH": os.environ["PATH"], "T": str(self.root), "TMPDIR": str(self.root)})
                self.assertEqual((run.returncode, run.stdout.strip()),
                                 (0, f"{self.root}/devices/=dev=sda//100-200\twords" if wanted else ""), run.stderr)
        # In LVM or an opened LUKS partman would make a system without /etc/crypttab, which does not start: not offered.
        self.assertIn('\t\t[ -e "$path" ] || continue\n\t\tcase "$path" in /dev/mapper/*|/dev/dm-*) continue ;; esac\n', script)
        inside = script.replace("/dev/mapper/*", f"{self.root}/disk-*")
        (self.root / "partitions").write_text(f"5 100-200 100 primary ext4 {self.root}/disk-CaramOS x\n\n", encoding="utf-8")
        run = subprocess.run(["bash", "-c", inside], capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL,
                             env={"PATH": os.environ["PATH"], "T": str(self.root), "TMPDIR": str(self.root)})
        self.assertEqual((run.returncode, run.stdout), (0, ""), run.stderr)

    def test_what_is_offered_beside_an_older_caramos(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        methods = [node for node in ast.walk(ast.parse(self.files()["ubi-partman.py"])) if isinstance(node, ast.FunctionDef)
                   and node.name in ("calculate_operating_systems", "calculate_autopartitioning_options", "caramos_can_replace")]
        part = types.SimpleNamespace
        old = "CaramOS 1.7.0 Xfce"
        no_replace = {"manual": "advanced", "use_device": "multiple_os_format"}
        for systems, extra, wanted, *paths in (
                (["CaramOS 1.7.0 Cinnamon"], {"resize"}, {"manual": "advanced", "replace": "ubuntu_format CaramOS 1.7.0 Cinnamon",
                                                          "use_device": "multiple_os_format", "resize": "ubuntu_resize CaramOS 1.7.0 Cinnamon"}),
                (["Windows", "CaramOS 1.7.0 Xfce"], {"resize"}, {"manual": "advanced", "replace": "ubuntu_format CaramOS 1.7.0 Xfce",
                                                                 "use_device": "multiple_os_format", "resize": "multiple_os_resize"}),
                (["Windows", "CaramOS 1.7.0 Xfce"], set(), {"manual": "advanced", "replace": "ubuntu_format CaramOS 1.7.0 Xfce",
                                                            "use_device": "multiple_os_format"}),
                (["Windows"], {"resize"}, {"manual": "advanced", "use_device": "multiple_os_format", "resize": "single_os_resize"}),
                # A drive with BitLocker: "beside it" comes first, as it did before CaramOS was known by name.
                ([old], {"bitlocker"}, {**no_replace, "replace": "ubuntu_format " + old, "resize": "ubuntu_resize " + old}),
                # partman found another partition than the one with this name, or a second one: nothing is offered for it.
                ([old], set(), no_replace, "CaramOS 1.6.0 Xfce"),
                (["Windows", old], set(), no_replace, "Windows"),
                (["Windows", old], set(), no_replace, old, "CaramOS 1.6.0 Xfce"),
                ([old, "CaramOS 1.6.0 Xfce"], {"resize"}, {**no_replace, "resize": "multiple_os_resize"}, old, "CaramOS 1.6.0 Xfce")):
            with self.subTest(systems=systems, extra=extra):
                words: dict = {}
                said = lambda q, words=words: (q.rpartition("/")[2] + " " + words.get((q, "CURDISTRO"), "")).strip()  # noqa: E731
                page = part(extra_options={**dict.fromkeys(extra), "use_device": (), "replace": ["key"],
                                           "replace_paths": paths or [x for x in systems if x.startswith("CaramOS")]}, debug=print, description=said,
                            extended_description=said, calculate_reuse_option=lambda: None,
                            db=part(subst=lambda q, key, value, words=words: words.__setitem__((q, key), value)))
                names: dict = {"PartitioningOption": lambda title, _desc: title,
                               "misc": part(get_release=lambda: part(name="CaramOS", version="2.0.0"), find_in_os_prober=lambda device: device)}
                exec(compile(ast.Module(body=methods, type_ignores=[]), "ubi-partman.py", "exec"), names)  # pylint: disable=exec-used
                page.caramos_can_replace = lambda name, names=names, page=page: names["caramos_can_replace"](page, name)
                found = names["calculate_operating_systems"](page, {"=dev=sda": [part(device=system) for system in systems]})
                self.assertEqual(names["calculate_autopartitioning_options"](page, *found), wanted)

    def disk_page(self):
        """The first page about the disk, as the hook leaves it, without its window. page.fill(...): partman asks (again) and offers these."""
        tree = ast.parse(self.files()["ubi-partman.py"])
        page = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PageGtk")
        page.bases = []
        page.body = [n for n in page.body if not isinstance(n, ast.FunctionDef) or n.name in (
            "set_autopartition_options", "plugin_on_next_clicked", "plugin_on_back_clicked", "get_autopartition_choice") or n.name.startswith("caramos_")]
        names = {"os": os, "PartitioningOption": lambda title, desc: types.SimpleNamespace(title=title, desc=desc), "caramos_go_on_beside": lambda *a: True,
                 "misc": types.SimpleNamespace(get_release=lambda: types.SimpleNamespace(name="CaramOS"), utf8=lambda text, errors="": text, format_size=str)}
        exec(compile(ast.Module([page], []), "ubi-partman.py", "exec"), names)  # pylint: disable=exec-used

        class Radio(mock.MagicMock):
            """One of a group: when it goes on, the others go off."""

            def get_active(self) -> bool:
                return self.group[0] is self

            def set_active(self, on: bool) -> None:
                self.group[0] = self if on else self.group[0]

            def get_sensitive(self) -> bool:
                return True

        class Row(list):
            """A row as GTK gives it: its place is row.iter."""

            iter = 0

        class Rows(list):
            """The model below the list of disks."""

            def append(self, values):
                super().append(Row(values))
                self[-1].iter = len(self) - 1

            def get_value(self, place, column):
                return self[place][column]

        class Disks(mock.MagicMock):
            """The list of disks."""

            def get_model(self):
                return self.rows

            def set_active(self, row: int) -> None:
                self.row[0] = row

            def set_active_iter(self, row: int) -> None:
                self.row[0] = row

            def get_active_iter(self):
                return self.row[0] if self.rows else None

        class PageUnderTest(names["PageGtk"]):  # type: ignore[misc]
            def __getattr__(self, name: str) -> mock.MagicMock:  # every other widget and method
                if name.startswith(("caramos_", "__")):
                    raise AttributeError(name)
                self.__dict__[name] = mock.MagicMock()
                return self.__dict__[name]

        ui = PageUnderTest()
        group: list = [None]
        for name in ("resize_use_free", "reuse_partition", "replace_partition", "use_device", "custom_partitioning"):
            setattr(ui, name, Radio(group=group))
        kind, extra = [None], [None]
        ui.use_lvm, ui.use_zfs, ui.advanced_features_radio_none = Radio(group=kind), Radio(group=kind), Radio(group=kind)
        ui.use_crypto = Radio(group=extra)
        kind[0] = ui.advanced_features_radio_none
        group[0] = ui.resize_use_free
        ui.part_auto_select_drive = Disks(rows=Rows(), row=[None])
        ui.recovery_key_location.get_text.return_value = ""
        ui.should_show_bitlocker_page = lambda: False
        ui.get_current_disk_partman_id = lambda: "=sda"
        ui.resizewidget.get_size.return_value = 30
        ui.get_crypto_keys = lambda: "matkhau123"
        ui.show_crypto_page = lambda: setattr(ui, "current_page", ui.page_crypto)

        def fill(*offered: str, disks: tuple[str, ...] = ("sda",)) -> str:
            """partman asks; what the page stands on."""
            extra_options = {"use_device": ("whole", {disk: (f"/x/={disk}", 100) for disk in disks}), "manual": "by hand", "replace": ["old"],
                             "some_device_lvm": "lvm", "some_device_crypto": "crypto", "reuse": [("keep", "x")],
                             "resize": {f"={disk}": ("beside", 1, 2, 3, "p", 50, "ext4") for disk in disks}}
            ui.set_autopartition_options({name: types.SimpleNamespace(title=name, desc=name) for name in offered}, extra_options)
            return next(name for name, widget in ui.radios.items() if widget.get_active())

        ui.radios = {"resize": ui.resize_use_free, "reuse": ui.reuse_partition, "replace": ui.replace_partition, "use_device": ui.use_device,
                     "manual": ui.custom_partitioning}
        ui.fill = fill
        return ui

    ALL = ("resize", "reuse", "replace", "use_device", "manual")

    def test_the_page_stands_on_what_was_chosen_after_going_back(self) -> None:
        """"Quay lại" at the last question left the page on "beside it", whatever had been chosen, 27 December 2026."""
        self.assertEqual(self.run_hook().returncode, 0)
        self.assertEqual(self.disk_page().fill(*self.ALL), "resize")  # at first: what erases nothing
        for chosen in self.ALL:
            for encrypted in (False, True):
                with self.subTest(chosen=chosen, encrypted=encrypted):
                    page = self.disk_page()
                    page.fill(*self.ALL)
                    page.radios[chosen].set_active(True)
                    if encrypted:
                        page.use_lvm.set_active(True)
                        page.use_crypto.set_active(True)
                    answers = []
                    for _ in range(3):  # on to the last question, "Go back", and so again
                        for _press in range(4):
                            if not page.plugin_on_next_clicked():
                                break
                        else:
                            self.fail("the installer does not go on")
                        answers.append(page.get_autopartition_choice())
                        self.assertEqual(page.fill(*self.ALL), chosen)
                        self.assertEqual((page.use_lvm.get_active(), page.use_crypto.get_active()), (encrypted, encrypted))
                    self.assertEqual(answers, answers[:1] * 3)

    def test_the_page_changes_with_the_person_and_with_the_disk(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        page = self.disk_page()
        page.fill(*self.ALL)
        page.radios["replace"].set_active(True)
        page.plugin_on_next_clicked()
        self.assertEqual(page.fill(*self.ALL), "replace")
        page.radios["use_device"].set_active(True)  # another choice, and then to the page before instead of on
        self.assertFalse(page.plugin_on_back_clicked())
        self.assertEqual(page.fill(*self.ALL), "use_device")
        self.assertEqual(page.fill("resize", "manual"), "resize")  # it is no longer offered: what erases nothing
        # Nobody pressed anything while only the whole disk was offered: once there is something beside it, that comes first.
        page = self.disk_page()
        self.assertEqual(page.fill("use_device", "manual"), "use_device")
        self.assertEqual(page.fill(*self.ALL), "resize")

    def test_the_chosen_disk_stays_too(self) -> None:
        """With two disks the page after it names the disk; it stood on the first one again."""
        self.assertEqual(self.run_hook().returncode, 0)
        page, disks = self.disk_page(), ("sda", "sdb")
        page.fill(*self.ALL, disks=disks)
        page.radios["use_device"].set_active(True)
        self.assertTrue(page.plugin_on_next_clicked())
        self.assertEqual(page.get_autopartition_choice()[1], "sda")
        page.part_auto_select_drive.set_active(1)
        for _ in range(2):
            self.assertFalse(page.plugin_on_next_clicked())
            self.assertEqual(page.get_autopartition_choice()[1], "sdb")
            page.fill(*self.ALL, disks=disks)
            self.assertTrue(page.plugin_on_next_clicked())
            self.assertEqual(page.get_autopartition_choice()[1], "sdb")
        page.plugin_on_back_clicked()
        page.radios["resize"].set_active(True)  # the disk to erase says nothing about the disk to share
        self.assertTrue(page.plugin_on_next_clicked())
        self.assertEqual(page.part_auto_select_drive.get_active_iter(), 0)

    def test_the_way_from_the_shared_disk_to_own_partitions_names_no_disk_to_erase(self) -> None:
        """The link below the divider goes on to "Something else"; the disk that stood there was taken for the one to erase."""
        self.assertEqual(self.run_hook().returncode, 0)
        page, disks = self.disk_page(), ("sda", "sdb")
        page.fill(*self.ALL, disks=disks)
        self.assertTrue(page.plugin_on_next_clicked())
        page.part_auto_select_drive.set_active(1)  # the disk with Windows, to share
        page.custom_partitioning.set_active(True)  # part_auto_hidden_label_activate_link
        self.assertFalse(page.plugin_on_next_clicked())
        self.assertEqual(page.fill(*self.ALL, disks=disks), "manual")
        page.radios["use_device"].set_active(True)
        self.assertTrue(page.plugin_on_next_clicked())
        self.assertEqual(page.get_autopartition_choice()[1], "sda")

    def test_another_set_of_disks_is_a_first_visit(self) -> None:
        """The disk that was to be erased is unplugged: "Erase" would mean the one that is left."""
        self.assertEqual(self.run_hook().returncode, 0)
        for before, after in ((("sda", "sdb"), ("sda",)), (("sda",), ("sda", "sdb"))):
            with self.subTest(before=before, after=after):
                page = self.disk_page()
                page.fill(*self.ALL, disks=before)
                page.radios["use_device"].set_active(True)
                page.plugin_on_next_clicked()
                page.part_auto_select_drive.set_active(len(before) - 1)
                page.plugin_on_next_clicked()
                self.assertEqual(page.fill(*self.ALL, disks=before), "use_device")
                self.assertEqual(page.fill(*self.ALL, disks=after), "resize")
                self.assertEqual(page.fill(*self.ALL, disks=before), "resize")
                page.radios["use_device"].set_active(True)
                page.plugin_on_next_clicked()
                self.assertEqual(page.get_autopartition_choice()[1], "sda")

    def test_a_choice_that_was_gone_does_not_come_back_by_itself(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        page = self.disk_page()
        page.fill(*self.ALL)
        page.radios["replace"].set_active(True)
        page.plugin_on_next_clicked()
        self.assertEqual(page.fill("resize", "use_device", "manual"), "resize")
        self.assertEqual(page.fill(*self.ALL), "resize")

    def partman_page(self, answers: list[bool], *, locale: str = "vi_VN.UTF-8", automatic: bool = False, beforehand: tuple[str, ...] = ()):
        """The page of the disk as the hook leaves it, with a person who gives these answers. page.log: what happens, in order."""
        folder = self.root / "partman"
        source = self.files()["ubi-partman.py"].replace("/var/lib/partman", str(folder))
        log: list = []
        part = types.SimpleNamespace

        class Plugin:
            is_automatic = automatic

            def preseed(self, question, value, seen=True):
                log.append((question, value))

            def preseed_bool(self, question, value, seen=True):
                self.preseed(question, "true" if value else "false")

            def preseed_as_c(self, question, value, seen=True):
                self.preseed(question, value)

            def snoop(self):
                return []

            def debug(self, *_args):
                pass

        class Server:
            def disks(self):
                return ["=dev=sda"]

            def select_disk(self, disk):
                self.disk = disk

            def open_dialog(self, *what):
                log.append((self.disk, *what))

            def close_dialog(self):
                pass

        def ask(title, text, _options):
            log.append(("ASKED", title, text))
            return "ubiquity/text/continue" if answers.pop(0) else "ubiquity/text/go_back"

        ubiquity = types.ModuleType("ubiquity")
        ubiquity.misc = part(raised_privileges=contextlib.nullcontext, raise_privileges=lambda f: f, os_prober=lambda: ({}, {}),
                             find_in_os_prober={"/dev/sda1": "Windows"}.get, format_size=lambda size: f"{size / 10 ** 9:.1f} GB")
        ubiquity.osextras = part(unlink_force=lambda path: log.append(("UNLINK", Path(path).name)))
        ubiquity.parted_server = part(PartedServer=Server)
        ubiquity.plugin = part(Plugin=Plugin, PluginUI=object, only_this_page=lambda f: f, InstallPlugin=object)
        ubiquity.validation = ubiquity.telemetry = part()
        archdetect = types.ModuleType("ubiquity.install_misc")
        archdetect.archdetect = lambda: ("amd64", "efi")
        module = types.ModuleType("ubi_partman")
        with mock.patch.dict(sys.modules, {"debconf": types.ModuleType("debconf"), "ubiquity": ubiquity,
                                           "ubiquity.install_misc": archdetect}):
            exec(compile(source, "ubi-partman.py", "exec"), module.__dict__)  # pylint: disable=exec-used
        page = module.Page()
        active = part(get_active=lambda: True)
        page.log, page.done, page.succeeded, page.auto_state, page.extra_choice = log, False, False, None, "the disk"
        page.autopartition_question, page.activating_crypto = "partman-auto/init_automatically_partition", False
        page.caramos_agreed = page.caramos_refused = False
        page._Page__state = []
        page.description = page.extended_description = lambda question: question
        page.frontend = part(question_dialog=ask, locale=locale, installing=True, unlock_environment=lambda: log.append(("UNLOCKED",)))
        page.db = part(set=lambda *what: None, fget=lambda question, _flag: "true" if question in beforehand else "false")
        page.ui = part(use_device=active, use_zfs=part(get_active=lambda: False), replace_partition=part(get_active=lambda: False), get_current_disk_partman_id=lambda: "=dev=sda",
                       disk_layout={"=dev=sda": [part(device="/dev/sda1", filesystem="ntfs")]},
                       extra_options={"use_device": ("x", {"d": ("/var/lib/partman/devices/=dev=sda", 68719476736)})})
        page.snoop_menu = lambda _options: []
        return page

    OURS = ("ASKED", "Xóa hết ổ đĩa này?", "Windows cùng mọi tệp trên ổ (68,7 GB) sẽ mất và không lấy lại được.")

    def test_the_question_comes_before_partman_writes(self) -> None:
        """With LVM or encryption, or on a disk that has LVM, "Go back" in the last box came when Windows was gone, 26 December 2026."""
        self.assertEqual(self.run_hook().returncode, 0)
        early = ["partman-lvm/device_remove_lvm", "partman-lvm/confirm", "partman-lvm/confirm_nooverwrite"]
        for question in early:
            with self.subTest(question=question):
                page = self.partman_page([True])
                self.assertTrue(page.run("critical", question))
                self.assertEqual(page.log, [self.OURS, (question, "true")])
                # yes is said once: not to the volumes that are found afterwards, and not at the end
                for later in ("partman-lvm/device_remove_lvm", "partman-lvm/confirm", "partman/confirm"):
                    self.assertTrue(page.run("critical", later))
                self.assertEqual([entry for entry in page.log if entry[0] == "ASKED"], [self.OURS])
                self.assertEqual(page.log[-1], ("partman/confirm", "true"))
                self.assertTrue(page.done)
        for language, question, again in (("de_DE.UTF-8", early[0], True), ("de_DE.UTF-8", early[1], False)):
            # partman's own words about LVM name only its volumes, so the rest of the disk is asked about at the end
            page = self.partman_page([True, True], locale=language)
            page.run("critical", question)
            page.run("critical", "partman/confirm")
            self.assertEqual([entry[1] for entry in page.log if entry[0] == "ASKED"], [question] + ["partman/confirm"] * again)

    def test_no_before_partman_writes_leads_back_to_the_page(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        for question in ("partman-lvm/device_remove_lvm", "partman-lvm/confirm"):
            with self.subTest(question=question):
                page = self.partman_page([False, True])
                old = "backup/=dev=sda/1048576-2097151"
                for place, method in ((old, "keep"), (old.replace("backup", "devices"), "format")):
                    (self.root / "partman" / place).mkdir(parents=True, exist_ok=True)
                    (self.root / "partman" / place / "method").write_text(method, encoding="utf-8")
                (self.root / "partman/devices/=dev=sda/1048576-2097151/format").touch()
                self.assertTrue(page.run("critical", question))
                self.assertEqual(page.log, [self.OURS, ("UNLOCKED",), ("=dev=sda", "UNDO"), (question, "false")])
                self.assertFalse(page.done)
                left = self.root / "partman/devices/=dev=sda/1048576-2097151"
                self.assertEqual({path.name: path.read_text("utf-8") for path in left.iterdir()}, {"method": "keep"})
                # partman asks for the disk again: not the same one for ever, but back
                self.assertFalse(page.run("critical", "partman-auto/select_disk"))
                self.assertEqual(len(page.log), 4)
                page.choices = lambda _question: []
                with contextlib.suppress(Exception):  # the page itself is not here
                    page.run("critical", "partman-auto/init_automatically_partition")
                self.assertTrue(page.run("critical", "partman-auto/select_disk"))
                page.run("critical", question)  # and the next time it is asked anew
                self.assertEqual([entry[0] for entry in page.log].count("ASKED"), 2)

    def test_the_last_question_leaves_no_plan_behind(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        page = self.partman_page([False])
        self.assertTrue(page.run("critical", "partman/confirm"))
        self.assertEqual(page.log, [self.OURS, ("partman/confirm", "false"), ("UNLOCKED",), ("=dev=sda", "UNDO"), ("UNLINK", "initial_auto")])

    def test_no_to_a_smaller_windows_lets_the_person_quit(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        page = self.partman_page([False, True])
        for answer in ("false", "true"):
            self.assertTrue(page.run("critical", "partman-partitioning/confirm_resize"))
            self.assertIn(("partman-partitioning/confirm_resize", answer), page.log)
        self.assertEqual([entry[0] for entry in page.log].count("UNLOCKED"), 1)

    def test_own_partitions_are_asked_about_before_they_are_written(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        for question, title in (("partman-crypto/confirm", "Mã hóa phân vùng này ngay bây giờ?"),
                                ("partman-crypto/confirm_nochanges", "Mã hóa phân vùng này ngay bây giờ?"),
                                ("partman-lvm/device_remove_lvm", "partman-lvm/device_remove_lvm")):
            with self.subTest(question=question):
                page = self.partman_page([False, True, True])
                page.autopartition_question, page.activating_crypto = None, True
                page.run("critical", question)
                self.assertFalse(page.activating_crypto)  # or partman would be sent there again at once
                self.assertEqual([page.log[0][1], *page.log[1:]], [title, ("UNLOCKED",), (question, "false")])  # the other changes stay
                page.run("critical", question)
                page.run("critical", "partman/confirm")
                self.assertEqual([entry[0] for entry in page.log].count("ASKED"), 3)  # what follows is another thing

    def test_a_partition_can_be_encrypted_after_going_back(self) -> None:
        """It stayed marked as encrypted, so the same choice was no change and OK did nothing, 26 December 2026."""
        self.assertEqual(self.run_hook().returncode, 0)
        source = self.files()["ubi-partman.py"]
        start = "            if method == current_method"
        self.assertEqual(source.count(start), 1)
        lines = start + "\n".join(source.partition(start)[2].splitlines()[:2])
        for method, before, wanted in (("crypto", "crypto", "crypto"), ("ext4", "ext4", None), ("ext4", "crypto", "ext4")):
            names = {"method": method, "current_method": before}
            exec(textwrap.dedent(lines), names)  # pylint: disable=exec-used
            self.assertEqual(names["method"], wanted)

    def test_an_automatic_installation_is_asked_nothing_new(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        for beforehand, asked in ((("partman/confirm",), 0), (("partman/confirm_nooverwrite",), 0), ((), 1)):
            for guided in ("partman-auto/init_automatically_partition", None):
                page = self.partman_page([True], automatic=True, beforehand=beforehand)
                page.autopartition_question = guided
                self.assertTrue(page.run("critical", "partman-lvm/confirm"))
                self.assertEqual([entry[0] for entry in page.log].count("ASKED"), asked)
                self.assertEqual(page.log[-1], ("partman-lvm/confirm", "true"))

    def test_a_stick_made_with_ventoy_is_the_installation_stick(self) -> None:
        """The live system lies on /dev/mapper/ventoy, and the stick below it was offered as a disk to erase, 26 December 2026."""
        self.assertEqual(self.run_hook().returncode, 0)
        source = self.files()["30parted"]
        lines = "installation_medium_block=\n\t\twhile read dev mp rest; do" + source.partition(
            "installation_medium_block=\n\t\twhile read dev mp rest; do")[2].partition("< /proc/mounts")[0]
        fake = self.root / "live"
        tools = fake / "tools"
        for name in ("dev/mapper", "sys/block/sdb/sdb1", "sys/block/sda", "sys/block/sr0", "sys/block/dm-0", "sys/block/loop0/loop", "tools"):
            (fake / name).mkdir(parents=True)
        for name in ("sda", "sdb", "sdb1", "sr0", "dm-0", "loop0", "mapper/ventoy"):
            (fake / "dev" / name).touch()
        (fake / "sys/block/loop0/loop/backing_file").write_text("/isodevice/caramos.iso\n", encoding="utf-8")
        (tools / "lsblk").write_text(f'#!/bin/sh\n[ "$3" = {fake}/dev/sr0 ] || printf "%s\\n" "$3 dm" "{fake}/dev/sdb disk"\n', encoding="utf-8")
        (tools / "findmnt").write_text(f'#!/bin/sh\n[ "$4" = /isodevice/caramos.iso ] && echo {fake}/dev/sdb1\n', encoding="utf-8")
        for tool in tools.iterdir():
            tool.chmod(0o755)
        for mounted, wanted in (("mapper/ventoy", "sdb"), ("dm-0", "sdb"), ("loop0", "sdb"), ("sdb1", "sdb"), ("sdb", "sdb"), ("sr0", "sr0")):
            with self.subTest(mounted=mounted):
                (fake / "mounts").write_text(f"{fake}/dev/sda /media/x ext4 rw 0 0\n{fake}/dev/{mounted} /cdrom iso9660 ro 0 0\n", encoding="utf-8")
                script = "set -e\nmapdevfs () { :; }\nmounts=\n" + re.sub(r"(?<![\w}])/(?=(dev|sys)/)", f"{fake}/", lines) + \
                    f'< {fake}/mounts\necho "$installation_medium_block"\n'
                run = subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=False,
                                     env={"PATH": f"{tools}:{os.environ['PATH']}"})
                self.assertEqual((run.stdout.strip(), run.returncode), (f"{fake}/dev/{wanted}", 0), run.stderr)

    def test_an_older_caramos_in_too_small_a_place_is_not_replaced(self) -> None:
        self.assertEqual(self.run_hook().returncode, 0)
        source = self.files()["ubi-partman.py"]
        start = "                        info = parted.partition_info(p_id)  # one that is too small"
        self.assertEqual(source.count(start), 1)
        lines = start + "\n".join(source.partition(start)[2].splitlines()[:2])
        for size, wanted in ((10 * 10 ** 9, ""), (16 * 10 ** 9, "/dev/sda2")):
            page = types.SimpleNamespace(installation_size=15 * 1024 ** 3 - 10 ** 9, extra_options={"replace_paths": []})
            exec(textwrap.dedent(lines), {"self": page, "p_id": "x",  # pylint: disable=exec-used
                                          "parted": types.SimpleNamespace(partition_info=lambda _id, size=size: ("2", "x", str(size), "primary", "ext4", "/dev/sda2", ""))})
            self.assertEqual(page.extra_options["replace_paths"], [wanted])

    def test_unknown_ubiquity_source_stops(self) -> None:
        # An installer that a newer Mint changed there: without the patch it would close with an error on some computers
        # (ticket H-1040), or let Windows shrink and then fail.
        for name, line, *mine in (("misc.py", '"ActiveState"'), ("gtkwidgets.py", "self.max_size) / self.part_size)"),
                           ("ubi-partman.py", "self.part_auto_allocate_label.set_text(allocate)"),
                           ("im_switch.py", "cfg = read_config()"),
                           ("ubi-timezone.py", "self.city_entry.connect('changed', queue_entry_changed)"),
                           ("tzsetup", "LC_ALL=C sed 's,.*<TimeZone>"),
                           ("validation.py", """'<span foreground="darkred"><b>%s</b></span>'"""),
                           ("ubi-usersetup.py", """<span foreground="darkred"><b>%s</b></span>"""),
                           ("i18n.py", "    question = map_widget_name(prefix, name)"),
                           ("ubi-console-setup.py", "self.db.get('keyboard-configuration/modelcode')"),
                           ("ubi-usersetup.py", "self.domain_passwd = builder.get_object('domain_passwd')", self.SHOWN),
                           ("ubi-partman.py", "self.verified_recovery_key.set_visibility(False)", self.SHOWN),
                           ("ubi-partman.py", "keystore_key = self.ui.get_crypto_keys()", self.EMPTY_KEY),
                           ("install.py", "install_misc.record_installed(['adcli', 'realmd', 'sssd'])"),
                           ("ubi-language.py", "for key, value in self._pam_env_parse_file(locale_file):"),

                           ("install.py", "self.db, sourcepath, targetpath, md5_check)", "# CaramOS: two names of one file"),
                           ("07efi", "if [ -e /var/lib/partman/efi ]", "/sys/firmware/efi"),
                           ("stepPrepare.ui", '<object class="GtkLabel" id="secureboot_label">', "secureboot_more_label"),
                           ("stepPrepare.ui", '<object class="GtkLabel" id="label1">', "secureboot_more_label"),
                           ("stepPartCrypto.ui", '<attribute name="foreground"', "#e5484d"),
                           ("components-install.py", "('Abort', 'Retry', 'Skip'),"),
                           ("resize.sh", "\tlocal backupdev num"), ("resize.sh", "\t\tif ! do_ntfsresize -f -i $bdev; then"),
                           ("ubi-partman.py", "grub_bootdev = self.ui.get_grub_choice()", "# CaramOS: an empty disk"),
                           ("ubi-partman.py", "cell.set_property('text', '%d MB' % size_mb)", "# CaramOS: the dialog is made once"),
                           ("ubi-partman.py", "class PageBase(plugin.PluginUI):", "# CaramOS: a Windows that is not shut down"),
                           ("ubi-partman.py", "mountpoint is not None):", "# CaramOS: a Windows that is not shut down"),
                           ("ubi-partman.py", "self.controller.go_forward()", "# CaramOS: a Windows that is not shut down"),
                           ("ubi-partman.py", "# Return control to partman, which will call", "# CaramOS: a Windows that is not shut down"),
                           ("ubi-partman.py", "# Try autopartitioning again.", "# CaramOS: nothing has begun yet"),
                           ("misc.py", "replace(' (loader)', '')", "# CaramOS: Windows by its name"),
                           ("misc.py", "            oslist[res[0]] = res[1]", "# CaramOS: Windows by its name"),
                           ("ubi-partman.py", "        title = misc.find_in_os_prober(resize_path)", "# CaramOS: Windows by its name"),
                           ("ubi-partman.py", "x.lower().find('linux mint') != -1]", "# CaramOS: an older CaramOS"),
                           ("ubi-partman.py", "self.extra_options['replace'].append(option[2])", "# CaramOS: an older CaramOS"),
                           ("ubi-partman.py", "question == 'partman-lvm/device_remove_lvm'):", "# CaramOS: asked before partman writes"),
                           ("ubi-partman.py", "        ticked = False", "# CaramOS: the page stands on"),
                           ("ubi-timezone.py", "zone = choices_c[0]", "# CaramOS: English says nothing"),
                           ("30parted", "installation_medium_block=/dev/$(basename $(dirname $i))"),
                           ("25replace/choices", '[ -e "$path" ] || continue'),
                           ("25replace/choices", '= "LinuxMint" ]; then')):
            for change in ("changed", "missing"):
                with self.subTest(name=name, change=change):
                    self.setUp()
                    path = self.root / self.PLACES[name]
                    text = path.read_text(encoding="utf-8")
                    self.assertIn(line, text)
                    path.write_text(text.replace(line, line[:-1] + "+" + line[-1]), encoding="utf-8")
                    if change == "missing":
                        path.unlink()
                    result = self.run_hook()
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn(name.replace("components-", "components/"), result.stdout)
                    if change == "changed":
                        # Patches before this one may have gone into the same file.
                        self.assertNotIn(mine[0] if mine else "CaramOS", path.read_text(encoding="utf-8"))

def code(path: Path) -> str:
    """A shell script without its comments."""
    return re.sub(r"(?m)^\s*#.*$", "", path.read_text(encoding="utf-8"))


class CustomizeTests(ScriptTests):
    """step_customize, with every command that needs root or the network replaced by one that writes down its call."""

    # `call` fails at the call number $FAIL_AT. Names in the file `recommends` are what iso_image.py still misses, one round
    # a line, and - for nothing.
    TOOLS = f"""
    SCRIPT_DIR={REPO}
    ISO_SHA256=its-hash
    call() {{ printf '%s\\n' "$*" >> calls; [ "$(wc -l < calls)" != "${{FAIL_AT:-}}" ]; }}
    chroot() {{ shift; call "chroot $*"; }}
    mount() {{ call "mount ${{!#}}"; }}
    umount() {{ :; }}
    sync() {{ :; }}
    mountpoint() {{ return 1; }}
    findmnt() {{ :; }}
    rsync() {{ call overlay; }}
    build_local_debs() {{
      call "build_local_debs $*" && mkdir "$2" && touch "$2/Packages" "$2/caramos-ota_1_all.deb" "$2/caramos-settings-common_1_all.deb" || return
      # xfce4-panel builds two packages for programmers too: they never go into the image.
      [ "$1" != xfce ] || touch "$2/xfce4-caramos-plugin_1_amd64.deb" "$2/libxfce4panel-2.0-dev_1_amd64.deb" \\
        "$2/gir1.2-libxfce4panel-2.0_1_amd64.deb"
    }}
    dpkg-deb() {{
      case "$1 $2" in
        "--fsys-tarfile "*/caramos-ota_*) tar -c --mode=u=rwX,go=rX -C "$SCRIPT_DIR/packages/caramos-ota" ./etc ./usr/share/keyrings ;;
        "--fsys-tarfile "*) tar -c --mode=u=rwX,go=rX -C "$SCRIPT_DIR/packages/caramos-desktop/payload/caramos-settings-common" ./etc ;;
        *) basename "$2" | cut -d_ -f1 ;;
      esac
    }}
    python3() {{
      case "$*" in
        *"iso_image.py recommended"*)
          call recommended || return
          [ -f recommends ] || return 0
          sed -n '1{{s/^-$//;p}}' recommends; sed -i 1d recommends ;;
        *"iso_image.py manual ./build/squashfs --edition"*) call manual && printf '%s\\n' caramos-ota fcitx5-lotus ;;
        *"iso_image.py check-root"*) shift 3; call "$@" ;;
        *) command python3 "$@" ;;
      esac
    }}
    """
    # What Mint has: two apps that go, one language package that stays, and a removed one.
    PACKAGES = {"libreoffice-core": "installed", "rhythmbox": "installed", "thunderbird-locale-vi": "installed",
                "libreoffice-math": "config-files", "bash": "installed", "sysstat": "installed"}

    @classmethod
    def setUpClass(cls) -> None:
        require_tools("dpkg-query")

    def setUp(self) -> None:
        super().setUp()
        self.build = self.folder / "build"
        self.new_tree()

    def new_tree(self, edition: str = "cinnamon") -> None:
        shutil.rmtree(self.build, ignore_errors=True)
        for name in ("squashfs/etc/apt/apt.conf.d", "squashfs/etc/apt/sources.list.d", "squashfs/tmp",
                     "squashfs/var/lib/dpkg", "squashfs/var/lib/apt/lists", "custom/casper"):
            (self.build / name).mkdir(parents=True)
        (self.build / "edition").write_text(f"{edition}\n", encoding="utf-8")
        (self.build / "source-iso").write_text("its-hash\n", encoding="utf-8")
        (self.build / "squashfs/var/lib/dpkg/status").write_text("\n".join(
            f"Package: {name}\nStatus: {'install' if state == 'installed' else 'deinstall'} ok {state}\n"
            f"Maintainer: Nobody <nobody@example.org>\nArchitecture: all\nVersion: 1\nDescription: a test\n"
            for name, state in self.PACKAGES.items()), encoding="utf-8")

    def customize(self, step: str = "step_customize", recommends: str = "", **env: str) -> subprocess.CompletedProcess[str]:
        (self.folder / "calls").unlink(missing_ok=True)
        (self.folder / "recommends").write_text(recommends, encoding="utf-8")
        return self.bash(f"{self.TOOLS}\n{step}", **env)

    def calls(self) -> list[str]:
        """The calls, those of chroot_apt without what it adds to each."""
        text = (self.folder / "calls").read_text(encoding="utf-8")
        return text.replace("/usr/bin/env HOME=/root DEBIAN_FRONTEND=noninteractive ", "").replace("-o DPkg::Lock::Timeout=600 ", "")\
            .splitlines()

    def marker(self) -> bool:
        return (self.build / "customized").exists()

    def index(self, calls: list[str], pattern: str) -> int:
        found = [number for number, call in enumerate(calls) if re.search(pattern, call)]
        self.assertTrue(found, f"no call {pattern!r} in:\n" + "\n".join(calls))
        return found[0]

    def test_order_of_the_build(self) -> None:
        result = self.customize()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(self.marker())
        calls = self.calls()
        hooks = sorted(path.name for path in HOOKS.iterdir())
        order = [self.index(calls, pattern) for pattern in
                 (r"^mount ", r"dpkg --configure -a$", r"^build_local_debs cinnamon ./build/debs$", r"apt-get update --error-on=any$",
                  r"apt-get purge ", r"apt-get autoremove ", r"apt-get install .*--reinstall", r"apt-get install .*--only-upgrade",
                  r"^recommended$", r"^manual$", r"apt-mark manual .* fcitx5-lotus$",
                  r"apt-mark auto caramos-artwork$", r"^overlay$",
                  *(rf"/tmp/{re.escape(name)}$" for name in hooks), r"dconf compile ", r"gtk-update-icon-cache ",
                  r"check-root ", r"apt-get clean$")]
        self.assertEqual(order, sorted(order), "\n".join(calls))
        # Nothing of the build stays in the image, and the check has seen it so.
        self.assertEqual([path.name for path in (self.build / "squashfs").rglob("*caramos-local*")], [])
        self.assertFalse((self.build / "squashfs/etc/apt/apt.conf.d/99caramos-build-retries").exists())
        self.assertFalse((self.build / "squashfs/etc/resolv.conf").exists())
        # 1.x ran caramos-ota's migrations in the image.
        for path in (REPO / "build.sh", *(REPO / "scripts").glob("*.sh"), *HOOKS.iterdir()):
            self.assertNotIn("caramos-ota-update", path.read_text(encoding="utf-8"), path.name)

    def test_sources_are_there_before_apt_reads_them(self) -> None:
        # The image as it is at the first update, and no step after it.
        result = self.customize(before := """
        chroot() { shift; case "$*" in *"apt-get "*update*) exit 0 ;; esac; }
        step_customize
        """)
        self.assertEqual(result.returncode, 0, before + result.stdout)
        root = self.build / "squashfs"
        self.assertEqual((root / "etc/apt/sources.list.d/zz-caramos-local.list").read_text("utf-8"),
                         "deb [trusted=yes] file:/tmp/caramos-local ./\n")
        self.assertIn("Pin-Priority: 1001", (root / "etc/apt/preferences.d/zz-caramos-local.pref").read_text("utf-8"))
        self.assertEqual(sorted(path.name for path in (root / "tmp/caramos-local").iterdir()),
                         ["Packages", "caramos-ota_1_all.deb", "caramos-settings-common_1_all.deb"])
        for name in ("etc/apt/sources.list.d/caramos-ppa.sources", "usr/share/keyrings/caramos-archive-keyring.gpg",
                     "etc/apt/sources.list.d/fcitx5-lotus.list", "etc/apt/keyrings/fcitx5-lotus.gpg"):
            self.assertEqual((root / name).stat().st_mode & 0o777, 0o644, name)
        self.assertIn("Retries", (root / "etc/apt/apt.conf.d/99caramos-build-retries").read_text("utf-8"))

    def test_customize_always_reinstalls(self) -> None:
        runs = []
        for marked in (False, True):
            if marked:
                self.assertTrue(self.marker())  # the first run left it
            result = self.customize()
            self.assertEqual(result.returncode, 0, result.stdout)
            runs.append(self.calls())
        self.assertEqual(runs[0], runs[1])
        self.assertLess(self.index(runs[0], "^mount "), self.index(runs[0], "apt-get"))
        ours = next(call for call in runs[0] if "--reinstall" in call)
        self.assertEqual(ours, "chroot apt-get install -y --no-install-recommends --reinstall --allow-downgrades "
                               "caramos-desktop-cinnamon caramos-settings-cinnamon caramos-settings-common caramos-branding "
                               "caramos-artwork caramos-ota caramos-app-center")

    def test_xfce_takes_its_plugins_and_its_desktop(self) -> None:
        self.new_tree("xfce")
        result = self.customize(edition="xfce")
        self.assertEqual(result.returncode, 0, result.stdout)
        reinstalled = [call.partition("--allow-downgrades ")[2] for call in self.calls() if "--reinstall" in call]
        self.assertEqual(len(reinstalled), 2)
        self.assertIn("caramos-desktop-xfce caramos-settings-xfce ", reinstalled[0])
        self.assertEqual(reinstalled[1], "libxfce4panel-2.0-4 xfce4-caramos-plugin xfce4-panel xfdesktop4 xfdesktop4-data")

    def test_xfce_of_mint_27_takes_its_settings_too(self) -> None:
        self.new_tree("xfce")
        result = self.customize("step_install_packages", MINT_VERSION="27", MINT_EDITION="xfce")
        reinstalled = [call.partition("--allow-downgrades ")[2] for call in self.calls() if "--reinstall" in call]
        self.assertEqual(reinstalled[1:], ["libxfce4panel-2.0-4 xfce4-caramos-plugin xfce4-helpers xfce4-panel "
                                           "xfce4-settings xfce4-taskmanager xfdesktop4 xfdesktop4-data"], result.stdout)

    def test_only_what_is_installed_is_purged(self) -> None:
        self.assertEqual(self.customize().returncode, 0)
        self.assertIn("chroot apt-get purge -y libreoffice-core rhythmbox sysstat", self.calls())
        status = self.build / "squashfs/var/lib/dpkg/status"
        status.write_text(status.read_text("utf-8").replace("Package: libreoffice-core", "Package: dash")
                          .replace("Package: rhythmbox", "Package: sed")
                          .replace("Package: sysstat", "Package: tar"), encoding="utf-8")
        self.assertEqual(self.customize().returncode, 0)
        self.assertNotIn("purge", "\n".join(self.calls()))
        status.write_text("", encoding="utf-8")  # an image that cannot be read is not one without packages
        self.assertNotEqual(self.customize().returncode, 0)

    def test_marker_goes_first(self) -> None:
        # Each step fails in turn. In a condition `set -e` is off, so every command has to look after itself.
        self.assertEqual(self.customize().returncode, 0)
        calls = self.calls()
        for number, call in enumerate(calls, start=1):
            with self.subTest(step=call):
                self.new_tree()
                (self.build / "customized").touch()
                (self.build / "custom/casper/filesystem.squashfs").touch()  # of the build before
                result = self.customize("if step_customize; then echo went on; fi", FAIL_AT=str(number))
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("ERROR", result.stdout)
                self.assertEqual(len(self.calls()), number)
                self.assertFalse(self.marker())
                result = self.customize("mksquashfs() { call mksquashfs; }\nstep_repack_squashfs")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("make customize-only", result.stdout)
                self.assertFalse((self.folder / "calls").exists())
                self.assertFalse((self.build / "custom/casper/filesystem.squashfs").exists())  # for make iso-only

    def test_newer_than_mint(self) -> None:
        # The packages of Mint's image that are too old (plan-phase-2e, the facts table): without them a new computer has
        # root certificates of 2024 and curl without its security fixes. Only a comparison of two ISOs finds a lost name.
        self.assertEqual(self.customize().returncode, 0)
        (call,) = [call for call in self.calls() if "--only-upgrade" in call]
        self.assertLessEqual({"ca-certificates", "curl", "wget", "xz-utils", "power-profiles-daemon", "firefox"},
                             set(call.partition(" --only-upgrade ")[2].split()))

    def test_firefox_speaks_vietnamese(self) -> None:
        # Firefox takes only a language pack with its own main version number: the newer Firefox first, then its pack.
        self.assertEqual(self.customize().returncode, 0)
        calls = self.calls()
        (newer,) = [index for index, call in enumerate(calls) if "--only-upgrade" in call]
        (pack,) = [index for index, call in enumerate(calls) if call.split()[-1:] == ["firefox-locale-vi"]]
        self.assertLess(newer, pack)

    def test_the_image_of_mint_27_has_the_vietnamese_language_packs(self) -> None:
        # Mint's image has the packs of eight languages and not Vietnamese. The installer fetches them, so an installation
        # without a network stayed half in English, and so did the live session (25 December 2026).
        result = self.customize("step_language_packs", MINT_VERSION="27")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.calls(), ["chroot apt-get install -y --no-install-recommends language-pack-vi language-pack-gnome-vi hunspell-vi"])
        self.assertNotEqual(self.customize("step_language_packs", MINT_VERSION="27", FAIL_AT="1").returncode, 0)
        self.assertEqual(self.customize("step_language_packs", MINT_VERSION="22.3").returncode, 0)
        self.assertFalse((self.folder / "calls").exists())  # 1.x stays as it is
        self.assertIn("step_language_packs", (Path(__file__).resolve().parents[3] / "scripts/customize.sh").read_text(encoding="utf-8"))

    def test_what_a_changed_package_no_longer_needs_goes(self) -> None:
        # Only in a tree that had our packages already: a new tree never gets such a package.
        self.assertEqual(self.customize().returncode, 0)
        self.assertEqual(sum("autoremove" in call for call in self.calls()), 1)
        with (self.build / "squashfs/var/lib/dpkg/status").open("a", encoding="utf-8") as status:
            status.write("\nPackage: caramos-ota\nStatus: install ok installed\nMaintainer: Nobody <nobody@example.org>\n"
                         "Architecture: all\nVersion: 1\nDescription: a test\n")
        result = self.customize()
        self.assertEqual(result.returncode, 0, result.stdout)
        calls = self.calls()
        last = max(number for number, call in enumerate(calls) if "apt-get autoremove -y" in call)
        self.assertGreater(last, self.index(calls, "apt-mark auto "))  # fcitx5 is marked by then, so it stays
        self.assertNotEqual(self.customize(FAIL_AT=str(last + 1)).returncode, 0)
        self.assertEqual(len(self.calls()), last + 1)
        self.assertFalse(self.marker())

    def test_overlay_alone_is_finished_and_checked(self) -> None:
        """make overlay, then make repack: the short way after a change in config/includes.chroot."""
        old = self.build / "custom/casper/filesystem.squashfs"
        self.assertEqual(self.customize().returncode, 0)
        old.touch()
        result = self.customize("step_overlay_only")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(self.marker())
        self.assertFalse(old.exists())  # make iso-only would pack it without the change
        calls = self.calls()
        order = [self.index(calls, pattern) for pattern in (r"^overlay$", r"gtk-update-icon-cache ", r"check-root ")]
        self.assertEqual(order, sorted(order))
        self.assertNotRegex("\n".join(calls), r"apt-get|build_local_debs|^mount|hook\.chroot")  # it stays short
        for number, call in enumerate(calls, start=1):
            with self.subTest(step=call):
                (self.build / "customized").touch()
                result = self.customize("if step_overlay_only; then echo went on; fi", FAIL_AT=str(number))
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("ERROR", result.stdout)
                self.assertFalse(self.marker())

    def test_overlay_alone_does_not_finish_a_tree(self) -> None:
        # Mint's system, or one that a cut run left: the files go in, and make repack still refuses.
        result = self.customize("step_overlay_only")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.calls(), ["overlay"])
        self.assertFalse(self.marker())
        self.assertRegex(result.stdout, "WARN.*make quick")

    def test_make_overlay_takes_that_way(self) -> None:
        self.assertRegex(code(REPO / "build.sh"), r"overlay-only\)\s+(ensure_work_tree\s+)?step_overlay_only\s+;;")

    def test_recommended_until_nothing_is_left(self) -> None:
        result = self.customize(recommends="flameshot\nxclip\n-\n")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual([call for call in self.calls() if call.endswith((" flameshot", " xclip"))],
                         ["chroot apt-get install -y --no-install-recommends flameshot",
                          "chroot apt-get install -y --no-install-recommends xclip"])
        self.new_tree()
        result = self.customize(recommends="one\ntwo\nthree\nfour\nfive\n")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("four", result.stdout.splitlines()[-1])
        installed = [call.split()[-1] for call in self.calls() if re.search(r"install-recommends \w+$", call)]
        self.assertEqual(installed, ["one", "two", "three"])
        self.assertFalse(self.marker())

    def test_the_installer_of_mint_27_takes_away_its_own_and_not_ours(self) -> None:
        status = self.build / "squashfs/var/lib/dpkg/status"
        status.write_text("Package: caramos-desktop-cinnamon\nStatus: install ok installed\nMaintainer: Nobody <nobody@example.org>\n"
                          "Architecture: all\nVersion: 1\nRecommends: fdisk\nDescription: a test\n", encoding="utf-8")
        remove = self.build / "custom/casper/filesystem.manifest-remove"
        remove.parent.mkdir(parents=True, exist_ok=True)
        remove.write_text("fdisk\ncasper\n", encoding="utf-8")
        result = self.customize("step_installer", MINT_VERSION="27")
        self.assertEqual(result.returncode, 0, result.stdout)
        names = remove.read_text(encoding="utf-8").split()
        self.assertEqual(names, sorted(names))
        self.assertIn("casper", names)
        self.assertIn("ubiquity", names)
        self.assertNotIn("fdisk", names)

    def test_mint_27_changes_its_kernel_and_keeps_no_second_one(self) -> None:
        """7.0 of Mint's ISO goes with its lists; what is not a kernel stays, and so does all of Mint 22.3."""
        def tree(kernel: str) -> None:
            self.new_tree()
            packages = {"linux-generic": "", "linux-image-generic": "", "linux-headers-generic": "", "linux-headers-7.0.0-48": "",
                        "linux-image-7.0.0-48-generic": "", "linux-main-modules-zfs-7.0.0-48-generic": "", "linux-firmware": "",
                        "linux-libc-dev": "", "linux-sound-base": "", f"linux-{kernel}": "",
                        f"linux-image-{kernel}": "Depends: linux-image-7.3.0-23-generic, linux-firmware\n",
                        f"linux-headers-{kernel}": "", "linux-hwe-7.3-headers-7.3.0-23": "", "linux-image-7.3.0-23-generic": "",
                        "linux-headers-7.3.0-23-generic": "", "linux-modules-7.3.0-23-generic": ""}
            (self.build / "squashfs/var/lib/dpkg/status").write_text("\n".join(
                f"Package: {name}\nStatus: install ok installed\nMaintainer: Nobody <nobody@example.org>\n"
                f"Architecture: all\nVersion: 1\n{more}Description: a test\n" for name, more in packages.items()), encoding="utf-8")

        source = (REPO / "packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/series.py").read_text(encoding="utf-8")
        kernel = re.search(r'ubuntu="resolute".*?kernel="([^"]+)"', source, re.S)[1]
        tree(kernel)
        result = self.customize("step_kernel", MINT_VERSION="27")
        self.assertEqual(result.returncode, 0, result.stdout)
        install, purge = self.calls()
        self.assertEqual(install, f"chroot apt-get install -y --no-install-recommends linux-{kernel}")
        self.assertEqual(sorted(purge.split()[4:]), sorted([
            "linux-generic", "linux-image-generic", "linux-headers-generic", "linux-headers-7.0.0-48",
            "linux-image-7.0.0-48-generic", "linux-main-modules-zfs-7.0.0-48-generic"]))
        for number in ("1", "2"):
            tree(kernel)
            self.assertNotEqual(self.customize("step_kernel", MINT_VERSION="27", FAIL_AT=number).returncode, 0)
        tree(kernel)
        self.assertEqual(self.customize("step_kernel", MINT_VERSION="22.3").returncode, 0)
        self.assertFalse((self.folder / "calls").exists())

    def test_every_apt_call_is_chroot_apt(self) -> None:
        for path in (REPO / "scripts/packages.sh", REPO / "scripts/customize.sh", *HOOKS.iterdir()):
            for line in code(path).splitlines():
                rest = re.sub(r'chroot_apt (apt-get|apt-mark|dpkg)\b|"\$tool" != apt-get|"[^"]*"', "", line)
                self.assertNotRegex(rest, r"apt-get|apt-mark|dpkg --configure|force-conf", path.name)

    def test_apt_asks_nobody_and_does_not_see_the_builders_home(self) -> None:
        """Nothing of the computer that builds gets into the image: `sudo -E` keeps the builder's HOME."""
        result = self.bash("""
        chroot() { shift; "$@"; }
        apt-get() { :; }
        mkdir bin; printf '#!/bin/sh\\necho "$0 $*" "$DEBIAN_FRONTEND" "$HOME"; cat\\n' > bin/apt-get; chmod +x bin/apt-get
        export PATH="$PWD/bin:$PATH"
        echo "an answer" | chroot_apt apt-get install nemo
        """, HOME="/home/somebody")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertRegex(result.stdout, r"^\S+/apt-get -o DPkg::Lock::Timeout=600 install nemo noninteractive /root\n$")
        result = self.bash("""
        chroot() { echo "$HOME $4" >&2; }
        SCRIPT_DIR=$PWD; mkdir -p config/hooks/live build/squashfs/tmp; touch config/hooks/live/0100-one.hook.chroot
        run_hooks
        """, HOME="/home/somebody")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("\n/root ", result.stdout)

    def test_ctrl_c_stops_the_build_also_while_apt_runs(self) -> None:
        """apt and dpkg finish what they do and end with 0 after Ctrl+C. bash then goes on as if nobody had pressed it:
        the first real run went on to the end and made an ISO."""
        shutil.copy(REPO / "build.sh", self.folder)
        (self.folder / "scripts").mkdir()
        for name in re.findall(r'^source "\$SCRIPT_DIR/scripts/(\w+\.sh)"$', (REPO / "build.sh").read_text("utf-8"), re.M):
            (self.folder / "scripts" / name).touch()
        # Every function of the scripts that build.sh calls writes its name; step_customize gets the Ctrl+C.
        (self.folder / "scripts/repack.sh").write_text("""
        for name in info ok check_build_ppa check_root install_deps install_gum resolve_iso print_header ensure_work_tree \\
                    step_boot_config umount_chroot step_repack print_result; do eval "$name() { echo $name; }"; done
        step_customize() { bash -c 'trap "" INT; kill -INT 0; sleep 0.3; echo apt has finished' || echo apt failed; }
        """, encoding="utf-8")
        result = subprocess.run(["bash", "build.sh", "--quick"], cwd=self.folder, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, check=False, start_new_session=True,
                                preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        self.assertIn("apt has finished\n", result.stdout)
        self.assertIn("umount_chroot", result.stdout)
        self.assertNotIn("step_repack", result.stdout)
        self.assertEqual(result.returncode, 130, result.stdout)


if __name__ == "__main__":
    unittest.main()
