/*
 * CaramOS Control Center for the Xfce panel: tests of the look of CaramOS Looks (cc-look.h) and of what the
 * appearance takes from it.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The records are the JSON files of tests/fixtures/look, the CaramOS Looks folder tests/fixtures/look/customize (a stand-in
 * engine.py and two Control Center modules). No display and no bus: xfconf is unreachable, so the appearance's own
 * theme is unknown and only the look speaks.
 */

#include <glib/gstdio.h>
#include <pango/pango.h>
#include <string.h>

#include "cc-appearance.h"
#include "cc-look.h"
#include "cc-lunar.h"
#include "cc-text.h"

#define LOOKS FIXTURES_DIR "/look/customize"

static char *
fixture (const char *name)
{
  return g_build_filename (FIXTURES_DIR, "look", name, NULL);
}

static CcLook *
look_from (const char *name)
{
  char *path = fixture (name);
  CcLook *look = cc_look_new_with_paths (path, LOOKS);

  g_free (path);
  return look;
}

static void
count_changes (gpointer instance, gpointer counter)
{
  (*(int *) counter)++;
}

static gboolean
wait_for (gboolean (*done) (gpointer), gpointer data, guint seconds)
{
  gint64 end = g_get_monotonic_time () + seconds * G_USEC_PER_SEC;

  while (!done (data) && g_get_monotonic_time () < end)
    g_main_context_iteration (NULL, FALSE), g_usleep (2000);
  return done (data);
}

/* CaramOS's classic look (restore true), a missing record, one that is not an object, an unsafe preset: no look. */
static void
test_classic (void)
{
  const char *names[] = { "restore.json", "missing.json", "not-object.json", "bad-preset.json" };

  for (guint i = 0; i < G_N_ELEMENTS (names); i++)
    {
      CcLook *look = look_from (names[i]);

      g_test_message ("%s", names[i]);
      g_assert_false (cc_look_active (look));
      g_assert_false (cc_look_dark (look));
      g_assert_false (cc_look_quick (look));
      g_assert_false (cc_look_date_lunar (look));
      g_assert_null (cc_look_control_center (look));
      g_assert_null (cc_look_accent (look));
      g_assert_cmpint (cc_look_popup_edge (look), ==, 4);
      g_assert_cmpint (cc_look_popup_gap (look), ==, 0);
      g_assert_false (cc_look_set_dark (look, TRUE));
      g_assert_false (cc_look_pending (look));
      g_object_unref (look);
    }
}

/* The tile that opens CaramOS Looks (in the Taskbar tile's place, as on Cinnamon): there with the engine, named after
 * the look in use in the session's language, as CaramOS Looks' sidebar says it (no "sáng"/"tối", "light"/"dark"). */
static void
test_name (void)
{
  CcLook *look = look_from ("quick-dark.json");
  CcLook *classic = look_from ("restore.json");
  char *path = fixture ("quick-dark.json");
  CcLook *gone = cc_look_new_with_paths (path, "/nonexistent");
  g_autofree char *vi = cc_look_name (look, "vi"), *en = cc_look_name (look, "en"), *other = cc_look_name (look, "fr");
  g_autofree char *none = cc_look_name (classic, "vi");

  g_assert_true (cc_look_installed (look));
  g_assert_true (cc_look_installed (classic));
  g_assert_false (cc_look_installed (gone));
  g_assert_cmpstr (vi, ==, "CaramOS");
  g_assert_cmpstr (en, ==, "CaramOS");
  g_assert_cmpstr (other, ==, "CaramOS"); /* Vietnamese, as CaramOS Looks falls back */
  g_assert_null (none);
  {
    CcLook *win = look_from ("win11.json"); /* no preset file: its id, as Cinnamon's Control Center says it */
    g_autofree char *id = cc_look_name (win, "vi");

    g_assert_cmpstr (id, ==, "win11");
    g_object_unref (win);
  }
  g_object_unref (look);
  g_object_unref (classic);
  g_object_unref (gone);
  g_free (path);
}

/* Without CaramOS Looks' engine a record counts for nothing (the package was removed). */
static void
test_no_engine (void)
{
  char *path = fixture ("quick-dark.json");
  CcLook *look = cc_look_new_with_paths (path, "/nonexistent");

  g_assert_false (cc_look_active (look));
  g_assert_false (cc_look_dark (look));
  g_object_unref (look);
  g_free (path);
}

/* "Kính kiểu macOS": the Tahoe layout, not the quick settings. */
static void
test_tahoe (void)
{
  CcLook *look = look_from ("tahoe-dark.json");

  g_assert_true (cc_look_active (look));
  g_assert_true (cc_look_tahoe (look));
  g_assert_false (cc_look_quick (look));
  g_assert_cmpstr (cc_look_control_center (look), ==, "tahoe");
  g_object_unref (look);
  look = look_from ("quick-dark.json");
  g_assert_false (cc_look_tahoe (look));
  g_object_unref (look);
}

static void
test_quick (void)
{
  CcLook *look = look_from ("quick-dark.json");

  g_assert_true (cc_look_active (look));
  g_assert_true (cc_look_dark (look));
  g_assert_true (cc_look_quick (look));
  g_assert_true (cc_look_date_lunar (look));
  g_assert_cmpstr (cc_look_control_center (look), ==, "quick");
  g_assert_cmpstr (cc_look_accent (look), ==, "green");
  g_assert_cmpint (cc_look_popup_edge (look), ==, 8);
  g_assert_cmpint (cc_look_popup_gap (look), ==, 8);
  g_object_unref (look);

  look = look_from ("quick-light.json");
  g_assert_true (cc_look_active (look));
  g_assert_false (cc_look_dark (look));
  g_assert_true (cc_look_quick (look));
  g_object_unref (look);
}

/* Another look's Control Center: its own accent, CaramOS's layout and margins. An accent that is not a name, or a
 * module id that could leave the folder, gives none. */
static void
test_other_modules (void)
{
  CcLook *look = look_from ("win11.json");

  g_assert_true (cc_look_active (look));
  g_assert_false (cc_look_dark (look));
  g_assert_false (cc_look_quick (look));
  g_assert_false (cc_look_date_lunar (look));
  g_assert_cmpstr (cc_look_control_center (look), ==, "win11");
  g_assert_cmpstr (cc_look_accent (look), ==, "blue");
  g_assert_cmpint (cc_look_popup_edge (look), ==, 6); /* Cinnamon opens the Windows look's calendar 7 px from the edge: 6 + the card's border */
  g_assert_cmpint (cc_look_popup_gap (look), ==, 0);
  g_object_unref (look);

  look = look_from ("odd.json");
  g_assert_true (cc_look_active (look));
  g_assert_false (cc_look_dark (look)); /* no variant: light */
  g_assert_cmpstr (cc_look_control_center (look), ==, "odd");
  g_assert_null (cc_look_accent (look));
  g_object_unref (look);

  look = look_from ("bad-module.json");
  g_assert_true (cc_look_active (look));
  g_assert_true (cc_look_dark (look));
  g_assert_null (cc_look_control_center (look));
  g_assert_null (cc_look_accent (look));
  g_assert_false (cc_look_quick (look));
  g_assert_false (cc_look_date_lunar (look)); /* "clock" is not an object */
  g_object_unref (look);
}

static void
test_variant_argv (void)
{
  CcLook *look = look_from ("quick-dark.json");
  char **argv = cc_look_variant_argv (look, TRUE);

  g_assert_cmpuint (g_strv_length (argv), ==, 5);
  g_assert_cmpstr (argv[0], ==, "python3");
  g_assert_cmpstr (argv[1], ==, "-I");
  g_assert_cmpstr (argv[2], ==, LOOKS "/engine.py");
  g_assert_cmpstr (argv[3], ==, "variant");
  g_assert_cmpstr (argv[4], ==, "dark");
  g_strfreev (argv);
  argv = cc_look_variant_argv (look, FALSE);
  g_assert_cmpstr (argv[4], ==, "light");
  g_strfreev (argv);
  g_object_unref (look);
}

static void
test_strip_width_argv (void)
{
  CcLook *look = look_from ("quick-dark.json");
  char **argv = cc_look_strip_width_argv (look);

  g_assert_cmpuint (g_strv_length (argv), ==, 4);
  g_assert_cmpstr (argv[0], ==, "python3");
  g_assert_cmpstr (argv[1], ==, "-I");
  g_assert_cmpstr (argv[2], ==, LOOKS "/session.py");
  g_assert_cmpstr (argv[3], ==, "strip-width");
  g_strfreev (argv);
  g_object_unref (look);
  look = look_from ("restore.json"); /* CaramOS's classic look: no strip of a look */
  g_assert_null (cc_look_strip_width_argv (look));
  g_object_unref (look);
}

/* A copy of the record in a folder of its own, which the stand-in engine rewrites. */
static char *
copy_record (const char *name, char **dir)
{
  char *source = fixture (name), *text = NULL, *target;
  gsize length;

  *dir = g_dir_make_tmp ("cc-look-XXXXXX", NULL);
  g_assert_nonnull (*dir);
  g_assert_true (g_file_get_contents (source, &text, &length, NULL));
  target = g_build_filename (*dir, "active.json", NULL);
  g_assert_true (g_file_set_contents (target, text, (gssize) length, NULL));
  g_free (text);
  g_free (source);
  return target;
}

static void
remove_dir (char *dir)
{
  const char *names[] = { "active.json", "record", NULL };

  for (guint i = 0; names[i] != NULL; i++)
    {
      char *path = g_build_filename (dir, names[i], NULL);

      g_remove (path);
      g_free (path);
    }
  g_rmdir (dir);
  g_free (dir);
}

static void set_dark_runs_engine (void);

static gboolean
not_pending (gpointer look)
{
  return !cc_look_pending (look);
}

/* Dark mode under a look asks the engine for the other half and writes nothing else; while it runs the tile shows the
 * half asked for and waits, then the record is read again. */
static void
test_set_dark_runs_engine (void)
{
  char *python = g_find_program_in_path ("python3");

  if (python == NULL)
    {
      g_test_skip ("no python3");
      return;
    }
  g_free (python);
  set_dark_runs_engine ();
}

static void
set_dark_runs_engine (void)
{
  char *dir, *active = copy_record ("quick-light.json", &dir);
  char *record = g_build_filename (dir, "record", NULL);
  char *styles = g_build_filename (FIXTURES_DIR, "30_caramos.styles", NULL);
  const char *themes[] = { "/nonexistent", NULL };
  CcLook *look;
  CcAppearance *appearance;
  char *text = NULL;
  int changes = 0;

  g_setenv ("CARAMOS_TEST_LOOK_RECORD", record, TRUE);
  look = cc_look_new_with_paths (active, LOOKS);
  appearance = cc_appearance_new_with_paths (styles, themes, "/nonexistent");
  cc_appearance_set_look (appearance, look);
  g_signal_connect (appearance, "changed", G_CALLBACK (count_changes), &changes);
  g_assert_true (cc_appearance_available (appearance));
  g_assert_false (cc_appearance_is_dark (appearance));

  cc_appearance_set_dark (appearance, TRUE);
  g_assert_true (cc_look_pending (look));
  g_assert_true (cc_appearance_dark_pending (appearance));
  g_assert_true (cc_appearance_is_dark (appearance));
  g_assert_cmpint (changes, ==, 1);
  g_assert_false (cc_look_set_dark (look, FALSE)); /* one at a time */

  g_assert_true (wait_for (not_pending, look, 20));
  g_assert_false (cc_appearance_dark_pending (appearance));
  g_assert_true (cc_look_dark (look));
  g_assert_true (cc_appearance_is_dark (appearance));
  g_assert_cmpint (changes, >=, 2);
  g_assert_true (g_file_get_contents (record, &text, NULL, NULL));
  g_assert_cmpstr (text, ==, "variant dark");

  g_object_unref (appearance);
  g_object_unref (look);
  g_unsetenv ("CARAMOS_TEST_LOOK_RECORD");
  g_free (text);
  g_free (styles);
  g_free (record);
  g_free (active);
  remove_dir (dir);
}

typedef struct
{
  CcLook *look;
  gboolean want;
} WantQuick;

static gboolean
quick_is (gpointer data)
{
  WantQuick *want = data;

  return cc_look_quick (want->look) == want->want;
}

/* CaramOS Looks applies another look, or the classic one: the object follows the file by itself. */
static void
test_follows_file (void)
{
  char *dir, *active = copy_record ("quick-dark.json", &dir);
  char *classic = fixture ("restore.json"), *text = NULL;
  WantQuick want = { cc_look_new_with_paths (active, LOOKS), FALSE };
  int changes = 0;

  g_signal_connect (want.look, "changed", G_CALLBACK (count_changes), &changes);
  g_assert_true (cc_look_quick (want.look));
  g_assert_true (g_file_get_contents (classic, &text, NULL, NULL));
  g_assert_true (g_file_set_contents (active, text, -1, NULL));
  g_assert_true (wait_for (quick_is, &want, 10));
  g_assert_false (cc_look_active (want.look));
  g_assert_cmpint (changes, ==, 1);
  /* Read again with nothing new: no signal. */
  cc_look_reload (want.look);
  g_assert_cmpint (changes, ==, 1);

  g_object_unref (want.look);
  g_free (text);
  g_free (classic);
  g_free (active);
  remove_dir (dir);
}

/* "Follow the theme" under a look is its Control Center's accent; the theme set's otherwise. */
static void
test_appearance_accent (void)
{
  char *styles = g_build_filename (FIXTURES_DIR, "30_caramos.styles", NULL);
  const char *themes[] = { "/nonexistent", NULL };
  CcAppearance *appearance = cc_appearance_new_with_paths (styles, themes, "/nonexistent");
  const char *classic = cc_appearance_accent_for_mode (appearance);
  CcLook *look;
  gboolean dark = cc_appearance_is_dark (appearance);
  gboolean available = cc_appearance_available (appearance);

  look = look_from ("restore.json");
  cc_appearance_set_look (appearance, look);
  g_assert_cmpstr (cc_appearance_accent_for_mode (appearance), ==, classic);
  g_assert_cmpint (cc_appearance_is_dark (appearance), ==, dark);
  g_assert_cmpint (cc_appearance_available (appearance), ==, available);
  g_object_unref (look);

  look = look_from ("quick-dark.json");
  cc_appearance_set_look (appearance, look);
  g_assert_cmpstr (cc_appearance_accent_for_mode (appearance), ==, "#2e9e57");
  g_assert_true (cc_appearance_is_dark (appearance));
  g_assert_true (cc_appearance_available (appearance));
  g_object_unref (look);

  look = look_from ("win11.json");
  cc_appearance_set_look (appearance, look);
  g_assert_cmpstr (cc_appearance_accent_for_mode (appearance), ==, "#3584e4");
  g_assert_false (cc_appearance_is_dark (appearance));
  g_object_unref (look);

  look = look_from ("odd.json");
  cc_appearance_set_look (appearance, look);
  g_assert_cmpstr (cc_appearance_accent_for_mode (appearance), ==, classic);
  g_object_unref (look);

  cc_appearance_set_look (appearance, NULL);
  g_assert_cmpstr (cc_appearance_accent_for_mode (appearance), ==, classic);
  g_object_unref (appearance);
  g_free (styles);
}

/* The new CaramOS look's GTK themes are green; CaramOS's own stay as they were. */
static void
test_accent_for_theme (void)
{
  g_assert_cmpstr (cc_accent_for_theme ("caramos-light"), ==, "#2e9e57");
  g_assert_cmpstr (cc_accent_for_theme ("caramos-dark"), ==, "#2e9e57");
  g_assert_cmpstr (cc_accent_for_theme ("caramos-light-sage"), ==, "#2e9e57");
  g_assert_cmpstr (cc_accent_for_theme ("Cinnamon-Delight"), ==, "#f59f22");
}

static void
test_date_pill (void)
{
  GDateTime *now = g_date_time_new_local (2026, 12, 16, 9, 41, 0);
  char *text = cc_look_date_pill_markup (now, "vi_VN", FALSE);

  /* 16/12/2026 is the 8th of the 11th lunar month. */
  g_assert_cmpstr (text, ==, "16/12  <span weight=\"normal\" alpha=\"62%\">8/11 âm</span>");
  g_free (text);
  text = cc_look_date_pill_markup (now, "en_US", FALSE);
  g_assert_cmpstr (text, ==, "16/12  <span weight=\"normal\" alpha=\"62%\">8/11</span>");
  g_free (text);
  /* On a bar down the side the lunar date goes under the date, without "âm" (Cinnamon's date pill does the same). */
  text = cc_look_date_pill_markup (now, "vi_VN", TRUE);
  g_assert_cmpstr (text, ==, "16/12\n<span weight=\"normal\" alpha=\"62%\">8/11</span>");
  g_free (text);
  g_date_time_unref (now);

  /* Past the lunar table: the date alone. */
  now = g_date_time_new_local (2300, 1, 1, 12, 0, 0);
  text = cc_look_date_pill_markup (now, "vi", FALSE);
  g_assert_cmpstr (text, ==, "1/1");
  g_free (text);
  g_date_time_unref (now);

  /* No leading zeros; mùng 1 and rằm are orange. */
  for (int day = 1; day <= 31; day++)
    {
      CcLunarDate lunar = cc_lunar_date (day, 1, 2027);
      char *expected;

      now = g_date_time_new_local (2027, 1, day, 12, 0, 0);
      text = cc_look_date_pill_markup (now, "vi", FALSE);
      if (lunar.day == 1 || lunar.day == 15)
        expected = g_strdup_printf ("%d/1  <span weight=\"normal\" foreground=\"#e8930c\">%d/%d âm</span>", day,
                                    lunar.day, lunar.month);
      else
        expected = g_strdup_printf ("%d/1  <span weight=\"normal\" alpha=\"62%%\">%d/%d âm</span>", day, lunar.day,
                                    lunar.month);
      g_assert_cmpstr (text, ==, expected);
      g_assert_true (pango_parse_markup (text, -1, 0, NULL, NULL, NULL, NULL));
      g_free (expected);
      g_free (text);
      g_date_time_unref (now);
    }
}

int
main (int argc, char **argv)
{
  g_setenv ("LC_ALL", "C", TRUE);
  g_setenv ("TZ", "Asia/Ho_Chi_Minh", TRUE);
  g_setenv ("GSETTINGS_BACKEND", "memory", TRUE);
  g_setenv ("DBUS_SESSION_BUS_ADDRESS", "unix:path=/nonexistent", TRUE);
  g_unsetenv ("CARAMOS_CC_LOOKS_DIR");
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/look/classic", test_classic);
  g_test_add_func ("/look/no-engine", test_no_engine);
  g_test_add_func ("/look/name", test_name);
  g_test_add_func ("/look/quick", test_quick);
  g_test_add_func ("/look/tahoe", test_tahoe);
  g_test_add_func ("/look/other-modules", test_other_modules);
  g_test_add_func ("/look/variant-argv", test_variant_argv);
  g_test_add_func ("/look/strip-width-argv", test_strip_width_argv);
  g_test_add_func ("/look/set-dark-runs-engine", test_set_dark_runs_engine);
  g_test_add_func ("/look/follows-file", test_follows_file);
  g_test_add_func ("/look/appearance-accent", test_appearance_accent);
  g_test_add_func ("/look/accent-for-theme", test_accent_for_theme);
  g_test_add_func ("/look/date-pill", test_date_pill);
  return g_test_run ();
}
