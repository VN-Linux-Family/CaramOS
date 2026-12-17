/*
 * CaramOS launcher for the Xfce panel: tests of the apps to get from the App Center (ln-appcenter.h).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The App Center's files are fixtures/launcher/app-center, the menu fixtures/launcher/test.menu. No display is needed.
 */

#include <garcon/garcon.h>
#include <string.h>

#include "ln-appcenter.h"
#include "ln-model.h"

#ifndef FIXTURES_DIR
#error "the tests Makefile passes -DFIXTURES_DIR"
#endif

static LnModel *
load (void)
{
  g_autofree char *path = g_build_filename (FIXTURES_DIR, "launcher", "test.menu", NULL);
  g_autoptr (GError) error = NULL;
  LnModel *model = ln_model_load (path, &error);

  g_assert_no_error (error);
  return model;
}

/* The links of the suggestions for QUERY, joined with spaces. */
static char *
links (LnModel *model, const char *query)
{
  g_autoptr (GPtrArray) found = ln_appcenter_suggest (model, query, NULL);
  GString *out = g_string_new (NULL);

  for (guint i = 0; i < found->len; i++)
    {
      LnApp *app = found->pdata[i];

      g_assert_true (ln_app_is_suggestion (app));
      g_assert_null (app->path);
      g_string_append_printf (out, "%s%s", i > 0 ? " " : "", app->id);
    }
  return g_string_free (out, FALSE);
}

/* The Start Menu's matching of names (caramosSearch.js fieldScore): a name of one word typed in two. */
static void
test_name_score (void)
{
  g_assert_cmpfloat (ln_appcenter_name_score ("anydesk", "AnyDesk"), >=, 1.0);
  g_assert_cmpfloat (ln_appcenter_name_score ("any desk", "AnyDesk"), >, 0.9);
  g_assert_cmpfloat (ln_appcenter_name_score ("Any Desk", "Anydesk"), >, 0.9);
  g_assert_cmpfloat (ln_appcenter_name_score ("team viewer", "TeamViewer"), >, 0.9);
  g_assert_cmpfloat (ln_appcenter_name_score ("cai dat", "Cài đặt"), >, 1.0);
  g_assert_cmpfloat (ln_appcenter_name_score ("caidat", "Cài đặt"), >=, 0.85);
  g_assert_cmpfloat (ln_appcenter_name_score ("libreofice", "LibreOffice"), >, 0); /* one letter dropped */
  g_assert_cmpfloat (ln_appcenter_name_score ("xyz", "AnyDesk"), ==, 0);
}

static void
test_suggest (void)
{
  g_autoptr (LnModel) model = load ();
  g_autofree char *anydesk = links (model, "any desk");
  g_autofree char *zalo = links (model, "zalo");
  g_autofree char *short_one = links (model, "an");
  g_autofree char *firefox = links (model, "firefox");
  g_autofree char *word = links (model, "word");
  g_autofree char *unikey = links (model, "unikey");
  g_autofree char *pinta = links (model, "pinta");
  g_autoptr (GPtrArray) again = ln_appcenter_suggest (model, "anydesk", NULL);
  g_autoptr (GPtrArray) first = ln_appcenter_suggest (model, "AnyDesk", NULL);

  /* By its catalog id when the App Center installs it its own way; by its Flathub id when from Flathub. */
  g_assert_cmpstr (anydesk, ==, "caramos-app://install/anydesk");
  g_assert_cmpstr (pinta, ==, "caramos-app://install/com.github.PintaProject.Pinta");
  /* The preinstalled "Zalo Files" is never offered. */
  g_assert_cmpstr (zalo, ==, "caramos-app://install/zalo");
  g_assert_cmpstr (short_one, ==, "");
  /* The menu has Firefox already. */
  g_assert_cmpstr (firefox, ==, "");
  /* A Windows program: its stand-ins, the community's favourite first. */
  g_assert_cmpstr (word, ==, "caramos-app://install/org.onlyoffice.desktopeditors "
                             "caramos-app://install/org.libreoffice.LibreOffice");
  /* CaramOS types Vietnamese already. */
  g_assert_cmpstr (unikey, ==, "");
  /* The same app each time, with the catalog's icon file. */
  g_assert_true (again->pdata[0] == first->pdata[0]);
  g_assert_cmpstr (((LnApp *) first->pdata[0])->name, ==, "AnyDesk");
  g_assert_true (g_str_has_suffix (((LnApp *) first->pdata[0])->icon, "/icons/anydesk.svg"));
}

/* An app asked for by its name, or a Windows program, is strong: the menu's apps found only by a keyword or inside
 * a word give way to it. */
static void
test_weak (void)
{
  g_autoptr (LnModel) model = load ();
  gboolean strong = FALSE;
  g_autoptr (GPtrArray) zalo = ln_appcenter_suggest (model, "zalo", &strong);
  g_autoptr (GPtrArray) found = ln_model_search (model, "tep");
  guint before = found->len;

  g_assert_true (strong);
  g_ptr_array_unref (ln_appcenter_suggest (model, "word", &strong));
  g_assert_true (strong);
  g_ptr_array_unref (ln_appcenter_suggest (model, "remote", &strong)); /* only in a summary: nothing offered */
  g_assert_false (strong);
  /* "tep": Tệp and Tepper by their names stay, an app with "tep" inside a word goes. */
  ln_appcenter_drop_weak (found, "tep");
  g_assert_cmpuint (found->len, >=, 2);
  g_assert_cmpuint (found->len, <=, before);
  for (guint i = 0; i < found->len; i++)
    g_assert_cmpfloat (ln_appcenter_name_score ("tep", ((LnApp *) found->pdata[i])->name), >=, 0.85);
}

/* No App Center: nothing to offer. */
static void
test_no_catalog (void)
{
  g_autoptr (LnModel) model = load ();
  g_autoptr (GPtrArray) found = NULL;

  g_setenv ("CARAMOS_LN_APP_CENTER", "/nonexistent", TRUE);
  ln_appcenter_reset ();
  found = ln_appcenter_suggest (model, "zalo", NULL);
  g_assert_cmpuint (found->len, ==, 0);
  g_setenv ("CARAMOS_LN_APP_CENTER", FIXTURES_DIR "/launcher/app-center", TRUE);
  ln_appcenter_reset ();
}

int
main (int argc, char **argv)
{
  g_autofree char *cache = g_dir_make_tmp ("ln-test-XXXXXX", NULL);

  /* No copy of the alternatives in the user's cache: the App Center's own. */
  g_setenv ("XDG_CACHE_HOME", cache, TRUE);
  g_setenv ("XDG_DATA_HOME", cache, TRUE);
  g_setenv ("XDG_DATA_DIRS", FIXTURES_DIR "/launcher/share", TRUE);
  g_setenv ("XDG_CONFIG_DIRS", FIXTURES_DIR "/launcher", TRUE);
  g_setenv ("CARAMOS_LN_APP_CENTER", FIXTURES_DIR "/launcher/app-center", TRUE);
  g_setenv ("LANGUAGE", "C", TRUE);
  garcon_set_environment ("XFCE");
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/launcher-appcenter/name-score", test_name_score);
  g_test_add_func ("/launcher-appcenter/suggest", test_suggest);
  g_test_add_func ("/launcher-appcenter/weak", test_weak);
  g_test_add_func ("/launcher-appcenter/no-catalog", test_no_catalog);
  return g_test_run ();
}
