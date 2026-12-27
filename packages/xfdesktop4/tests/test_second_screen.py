"""The picture for a screen that is plugged in for the first time (caramos-second-screen-wallpaper.patch, Mint 27): the
function of the patch, compiled with GLib alone. Without a compiler only the place where it is called is looked at."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PATCHES = Path(__file__).resolve().parents[1] / "series/resolute/patches"
PATCH = PATCHES / "caramos-second-screen-wallpaper.patch"
RECIPE = PATCHES.parent / "recipe.mk"
PROGRAM = """
#include <glib-object.h>
#include <string.h>
%s
static void set(GHashTable *table, const char *name, const char *picture) {
    GValue *value = g_new0(GValue, 1);
    g_value_init(value, G_TYPE_STRING);
    g_value_set_string(value, picture);
    g_hash_table_insert(table, (gpointer)name, value);
}
#define PREFIX(name, space) "/backdrop/screen0/monitor" name "/workspace" space
#define ASK(name, space) caramos_picture_of_another_screen(table, PREFIX(name, space))
int main(void) {
    GHashTable *table = g_hash_table_new(g_str_hash, g_str_equal);
    g_assert_null(caramos_picture_of_another_screen(NULL, PREFIX("HDMI-1", "0")));
    set(table, "/backdrop/screen0/monitor0/last-image", "/system.jpg");
    set(table, PREFIX("1", "0") "/last-image", "/system.jpg");
    g_assert_null(ASK("HDMI-1", "0"));
    set(table, PREFIX("eDP-1", "0") "/last-image", "/mine.jpg");
    set(table, PREFIX("eDP-1", "1") "/last-image", "/second-workspace.jpg");
    set(table, PREFIX("eDP-1", "10") "/last-image", "/tenth-workspace.jpg");
    g_assert_cmpstr(ASK("HDMI-1", "0"), ==, "/mine.jpg");
    g_assert_cmpstr(ASK("HDMI-1", "1"), ==, "/second-workspace.jpg");
    g_assert_null(ASK("HDMI-1", "3"));
    set(table, PREFIX("DP-2", "0") "/last-image", "");
    g_assert_cmpstr(ASK("HDMI-1", "0"), ==, "/mine.jpg");
    set(table, PREFIX("DP-3", "0") "/last-image", "/third.jpg");
    g_assert_cmpstr(ASK("HDMI-1", "0"), ==, "/third.jpg");
    return 0;
}
"""


class SecondScreenTests(unittest.TestCase):
    def test_the_package_has_it_where_the_screen_has_no_picture(self) -> None:
        self.assertIn(f"series/resolute/patches/{PATCH.name}", RECIPE.read_text(encoding="utf-8"))
        added = "\n".join(line[1:] for line in PATCH.read_text(encoding="utf-8").splitlines() if line.startswith("+"))
        self.assertRegex(added, r"if \(image_filename == NULL\) \{\n[^}]*image_filename = caramos_picture_of_another_screen\(")

    @unittest.skipUnless(shutil.which("gcc") and shutil.which("pkg-config")
                         and not subprocess.run(["pkg-config", "--exists", "gobject-2.0"]).returncode, "needs gcc and GLib")
    def test_the_picture(self) -> None:
        added = "\n".join(line[1:] for line in PATCH.read_text(encoding="utf-8").splitlines() if line.startswith("+"))
        function = re.search(r"^static gchar \*\ncaramos_picture_of_another_screen.*?^}$", added, re.S | re.M)[0]
        with tempfile.TemporaryDirectory() as folder:
            source, program = Path(folder, "test.c"), Path(folder, "test")
            source.write_text(PROGRAM % function, encoding="utf-8")
            flags = subprocess.run(["pkg-config", "--cflags", "--libs", "gobject-2.0"], capture_output=True, text=True,
                                   check=True).stdout.split()
            subprocess.run(["gcc", "-Wall", "-Werror", "-o", str(program), str(source), *flags], check=True)
            subprocess.run([str(program)], check=True)


if __name__ == "__main__":
    unittest.main()
