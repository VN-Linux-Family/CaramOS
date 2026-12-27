#!/usr/bin/env python3
"""Checks of the launcher that need nothing built: its style sheet, its words, its command and its .desktop file.

- Every selector of launcher.css starts with .caramos-ln-window (or window.caramos-ln-window): GTK applies the sheet to the whole panel process
  (the Whisker menu and every other plugin too).
- Every _() string of src/launcher/, src/appname/ (the app name of the top bar) and src/workspaces/, and every P_() string of src/control-center/ (the Control Center's own words, cc-i18n.h), is in po/caramos-launcher.pot and translated in po/vi.po; nothing says "máy này" (nor the Vietnamese names of ln-names.c).
- caramos-launcher is valid sh and answers --help without a session.
"""

import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from importlib import import_module  # noqa: E402

selectors = import_module("test-css-scope").selectors


def po_entries(text):
    """msgid -> msgstr of a .po/.pot file, the header and obsolete entries left out."""
    entries = {}
    for block in re.split(r"\n\s*\n", text):
        if block.lstrip().startswith("#~"):
            continue
        fields = {}
        key = None
        for line in block.splitlines():
            match = re.match(r'(msgid|msgstr)\s+"(.*)"$', line)
            if match:
                key = match.group(1)
                fields[key] = match.group(2)
            elif key and re.match(r'\s*".*"$', line):
                fields[key] += line.strip()[1:-1]
        if fields.get("msgid"):
            entries[fields["msgid"]] = fields.get("msgstr", "")
    return entries


LITERAL = r'"(?:[^"\\]|\\.)*"'


def marked(name, text):
    """The strings inside name("..."), also one that is written as several literals on more than one line."""
    for literals in re.findall(rf"\b{name}\s*\(\s*({LITERAL}(?:\s*{LITERAL})*)\s*\)", text):
        yield "".join(part[1:-1] for part in re.findall(LITERAL, literals))


def source_strings():
    found = set()
    for path in sorted((ROOT / "src" / "launcher").glob("*.[ch]")) + sorted((ROOT / "src" / "appname").glob("*.c")) + \
            sorted((ROOT / "src" / "workspaces").glob("*.c")):
        found.update(marked("_", path.read_text(encoding="utf-8")))
    for path in sorted((ROOT / "src" / "control-center").glob("*.c")):
        found.update(marked("P_", path.read_text(encoding="utf-8")))
    return found


class LauncherCssTests(unittest.TestCase):
    def test_every_selector_is_the_launchers(self):
        found = selectors((ROOT / "data" / "launcher.css").read_text(encoding="utf-8"))
        self.assertTrue(found)
        for selector in found:
            first = re.split(r"\s*[\s>+~]\s*", selector)[0]
            self.assertRegex(first, r"^[a-z]*\.caramos-ln-window(?![\w-])", selector)


class WinStartCssTests(unittest.TestCase):
    """The Windows 11 Start (launcher-5, ln-winstart.c): its two sheets touch only its window; winstart.css (above the
    theme) holds no colour, so the colours CaramOS Looks writes in the theme win over winstart-colors.css (under it)."""

    def test_every_selector_is_the_menus(self):
        for name in ("winstart.css", "winstart-colors.css"):
            found = selectors((ROOT / "data" / name).read_text(encoding="utf-8"))
            self.assertTrue(found, name)
            for selector in found:
                first = re.split(r"\s*[\s>+~]\s*", selector)[0]
                self.assertRegex(first, r"^[a-z]*\.caramos-ws-window(?![\w-])", selector)

    def test_no_colour_above_the_theme(self):
        css = re.sub(r"/\*.*?\*/", "", (ROOT / "data" / "winstart.css").read_text(encoding="utf-8"), flags=re.S)
        for value in re.findall(r"(?:^|;|\{)\s*[\w-]*colou?r[\w-]*\s*:\s*([^;]+);", css):
            self.assertEqual(value.strip(), "transparent", value)
        self.assertNotRegex(css, r"#[0-9a-fA-F]{3,8}\b|rgba?\(")

    def test_loaded_and_installed(self):
        window = (ROOT / "src" / "launcher" / "ln-window.c").read_text(encoding="utf-8")
        self.assertRegex(window, r'"winstart\.css", GTK_STYLE_PROVIDER_PRIORITY_USER \+ 1')
        self.assertRegex(window, r'"winstart-colors\.css", GTK_STYLE_PROVIDER_PRIORITY_FALLBACK')
        makefile = (ROOT / "src" / "Makefile").read_text(encoding="utf-8")
        for name in ("winstart.css", "winstart-colors.css"):
            self.assertIn(f"../data/{name} $(DESTDIR)$(DATADIR)/{name}", makefile)
        self.assertIn("launcher-5", (ROOT / "data" / "features").read_text(encoding="utf-8").split())


class StartSpinTests(unittest.TestCase):
    """CaramOS Looks' "Khế động" (start-spin-1): button-spin turns the star fruit on the pointer, a press and the
    launcher opening (the Super key too), as the Cinnamon extension does (ln-spin.c, test-launcher-spin.c)."""

    def test_wired(self):
        plugin = (ROOT / "src" / "launcher" / "ln-plugin.c").read_text(encoding="utf-8")
        self.assertIn('"/button-spin"', plugin)
        for signal in ("enter-notify-event", "button-press-event"):
            self.assertIn(f'g_signal_connect_swapped (l->button, "{signal}", G_CALLBACK (spin_on_event), l);', plugin)
        self.assertRegex(plugin, r"else\n\s+ln_spin_start \(l->spin\);")
        self.assertIn("start-spin-1", (ROOT / "data" / "features").read_text(encoding="utf-8").split())
        self.assertIn("spin", (ROOT / "tests" / "Makefile").read_text(encoding="utf-8").split("LN_TESTS :=")[1].split("\n")[0].split())


class LauncherButtonCssTests(unittest.TestCase):
    """The Start button's own CSS (ln-plugin.c) applies to the whole panel at the application's priority: it may only
    touch the launcher's button (and the words in it, launcher-2), and it must keep it round."""

    def test_only_the_launchers_button(self):
        source = (ROOT / "src" / "launcher" / "ln-plugin.c").read_text(encoding="utf-8")
        block = re.search(r"BUTTON_CSS\[\] =\s*((?:\s*\"[^\n]*\"\n?)+);", source)
        self.assertIsNotNone(block)
        css = "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', block.group(1)))
        found = selectors(css)
        self.assertTrue(found)
        for selector in found:
            self.assertRegex(selector, r"^#caramos-launcher-button(:[a-z]+| \.caramos-launcher-label)?$", selector)
        self.assertIn("border-radius: 999px", css)
        self.assertIn("background-image: none", css)


class WorkspacesCssTests(unittest.TestCase):
    """The workspaces' CSS (workspaces/ws-bar.c) applies to the whole panel: it may only touch the workspaces item, and
    sits at GTK's fallback priority, below the theme (CaramOS Looks overrides it)."""

    def test_only_the_workspaces(self):
        source = (ROOT / "src" / "workspaces" / "ws-bar.c").read_text(encoding="utf-8")
        self.assertIn("GTK_STYLE_PROVIDER_PRIORITY_FALLBACK", source)
        found = []
        for name in ("WS_CSS", "WS_LAYOUT_CSS"):
            block = re.search(name + r"\[\] =\s*((?:\s*\"[^\n]*\"\n?)+);", source)
            self.assertIsNotNone(block, name)
            css = "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', block.group(1)))
            found += selectors(css)
            if name == "WS_LAYOUT_CSS":  # above the theme: the padding only, the rest is Looks'
                for prop in re.findall(r"([\w-]+)\s*:", re.sub(r"[^{]*\{([^}]*)\}", r"\1;", css)):
                    self.assertIn(prop, ("padding", "outline-style"), prop)
        self.assertTrue(found)
        for selector in found:
            self.assertRegex(selector, r"^#caramos-workspaces(\.caramos-ws-[a-z]+)?( |$)", selector)
            self.assertNotRegex(selector, r"(^| )button", selector)  # the buttons are caramos-ws-button nodes

    def test_desktop_file(self):
        text = (ROOT / "src" / "caramos-workspaces.desktop").read_text(encoding="utf-8")
        self.assertIn("X-XFCE-Module=caramos-workspaces\n", text)
        self.assertIn("X-XFCE-Internal=true\n", text)


class LauncherWordsTests(unittest.TestCase):
    def test_template_matches_the_code(self):
        template = po_entries((ROOT / "po" / "caramos-launcher.pot").read_text(encoding="utf-8"))
        self.assertEqual(set(template), source_strings())

    def test_every_word_is_translated(self):
        vi = po_entries((ROOT / "po" / "vi.po").read_text(encoding="utf-8"))
        for msgid in source_strings():
            self.assertIn(msgid, vi)
            self.assertTrue(vi[msgid], msgid)

    def test_no_may_nay(self):
        for path in [ROOT / "po" / "vi.po", ROOT / "src" / "caramos-launcher.desktop", ROOT / "src" / "caramos-launcher",
                     ROOT / "src" / "launcher" / "ln-names.c"]:
            self.assertNotIn("máy này", path.read_text(encoding="utf-8").lower(), path.name)

    @unittest.skipUnless(shutil.which("msgfmt"), "no msgfmt")
    def test_vi_po_compiles(self):
        subprocess.run(["msgfmt", "--check", "-o", "/dev/null", str(ROOT / "po" / "vi.po")], check=True)


class LauncherCommandTests(unittest.TestCase):
    COMMAND = ROOT / "src" / "caramos-launcher"

    def test_valid_sh(self):
        subprocess.run(["sh", "-n", str(self.COMMAND)], check=True)

    def test_help(self):
        out = subprocess.run(["sh", str(self.COMMAND), "--help"], check=True, capture_output=True, text=True).stdout
        for word in ("--use launcher", "--use whisker", "--status"):
            self.assertIn(word, out)

    def test_unknown_option_fails(self):
        result = subprocess.run(["sh", str(self.COMMAND), "--nope"], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)

    def test_desktop_file(self):
        text = (ROOT / "src" / "caramos-launcher.desktop").read_text(encoding="utf-8")
        self.assertIn("X-XFCE-Module=caramos-launcher\n", text)
        self.assertIn("X-XFCE-Internal=true\n", text)


if __name__ == "__main__":
    sys.exit(unittest.main())
