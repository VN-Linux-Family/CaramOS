/*
 * CaramOS launcher for the Xfce panel: tests of the apps, their folders, the search and "Mở gần đây".
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The menu is fixtures/launcher/test.menu. Its names are written in Vietnamese without a [vi] translation, so the
 * tests need no Vietnamese locale (Launchpad has none). No display is needed.
 */

#include <garcon/garcon.h>
#include <glib/gstdio.h>
#include <string.h>

#include "ln-desktop.h"
#include "ln-model.h"
#include "ln-names.h"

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
  g_assert_nonnull (model);
  return model;
}

static gboolean
has_app (GPtrArray *apps, const char *id)
{
  for (guint i = 0; i < apps->len; i++)
    if (g_str_equal (((LnApp *) apps->pdata[i])->id, id))
      return TRUE;
  return FALSE;
}

static void
test_fold (void)
{
  const char *cases[][2] = {
    { "Tệp", "tep" },           { "Đồ họa", "do hoa" },     { "ĐƯỜNG", "duong" }, { "Trình soạn thảo", "trinh soan thao" },
    { "Bảng tính", "bang tinh" }, { "café", "cafe" },        { "", "" },           { "ABC", "abc" },
  };

  for (guint i = 0; i < G_N_ELEMENTS (cases); i++)
    {
      g_autofree char *folded = ln_fold (cases[i][0]);

      g_assert_cmpstr (folded, ==, cases[i][1]);
    }
  /* Text written without NFC (e + combining marks) folds the same. */
  {
    g_autofree char *folded = ln_fold ("Te\xcc\x82\xcc\xa3p");

    g_assert_cmpstr (folded, ==, "tep");
  }
}

/* Every menu category is a folder, even with one app; CaramOS's first, the others as the <Layout> says (Settings by
 * name, then the merged ones by name); an empty one is left out. */
static void
test_folders (void)
{
  g_autoptr (LnModel) model = load ();
  const char *order[] = { "caramos", "xfce-settings", "xfce-accessories", "xfce-office" };

  g_assert_cmpuint (model->folders->len, ==, G_N_ELEMENTS (order));
  for (guint i = 0; i < G_N_ELEMENTS (order); i++)
    g_assert_cmpstr (((LnFolder *) model->folders->pdata[i])->id, ==, order[i]);
  g_assert_cmpstr (((LnFolder *) model->folders->pdata[1])->name, ==, "Cài đặt");
  /* Office holds one app and is still a folder. */
  g_assert_cmpuint (((LnFolder *) model->folders->pdata[3])->apps->len, ==, 1);
  /* A folder's sub-folders are part of it; hidden apps are not shown. */
  {
    GPtrArray *apps = ((LnFolder *) model->folders->pdata[2])->apps;

    g_assert_true (has_app (apps, "deep.desktop"));
    g_assert_true (has_app (apps, "files.desktop"));
    g_assert_false (has_app (apps, "hidden.desktop"));
    g_assert_cmpuint (apps->len, ==, 4);
  }
  /* CaramOS's own apps. */
  g_assert_true (has_app (((LnFolder *) model->folders->pdata[0])->apps, "center.desktop"));
  g_assert_true (has_app (((LnFolder *) model->folders->pdata[0])->apps, "drawing.desktop"));
}

static void
test_apps (void)
{
  g_autoptr (LnModel) model = load ();
  LnApp *files = ln_model_lookup (model, "files.desktop");
  LnApp *appearance = ln_model_lookup (model, "appearance.desktop");

  /* Every app once, the root's own items (Run Program) too; never a hidden one. */
  g_assert_cmpuint (model->apps->len, ==, 15);
  g_assert_nonnull (ln_model_lookup (model, "run.desktop"));
  g_assert_null (ln_model_lookup (model, "hidden.desktop"));
  g_assert_nonnull (files);
  g_assert_cmpstr (files->name, ==, "Tệp");
  g_assert_true (g_str_has_suffix (files->path, "/launcher/share/applications/files.desktop"));
  g_assert_cmpstr (files->icon, ==, "files");
  g_assert_false (files->settings);
  g_assert_true (appearance->settings);
  /* The search text: name, generic name, keywords (in Vietnamese here) and id, folded. */
  g_assert_nonnull (strstr (files->hay, "tep"));
  g_assert_nonnull (strstr (files->hay, "thu muc"));
  g_assert_nonnull (strstr (files->hay, " files"));
  g_assert_null (strstr (files->hay, "desktop")); /* "desktop" found every app */
}

static GPtrArray *
search (LnModel *model, const char *query)
{
  return ln_model_search (model, query);
}

static void
test_search (void)
{
  g_autoptr (LnModel) model = load ();
  g_autoptr (GPtrArray) tep = search (model, "tep");
  g_autoptr (GPtrArray) accented = search (model, "tệp");
  g_autoptr (GPtrArray) words = search (model, "  đồ   HOA ");
  g_autoptr (GPtrArray) none = search (model, "khongco");
  g_autoptr (GPtrArray) blank = search (model, "   ");
  g_autoptr (GPtrArray) run = search (model, "chay");
  g_autoptr (GPtrArray) generic = search (model, "kitchen");
  g_autoptr (GPtrArray) settings = search (model, "giao");
  g_autoptr (GPtrArray) tight = search (model, "giaodien");
  g_autoptr (GPtrArray) tight_words = search (model, "dohoa ve");

  /* Names that start with the word first (Tệp, Tepper), then the others (notepad is a keyword of the editor). */
  g_assert_cmpuint (tep->len, ==, 3);
  g_assert_true (has_app (tep, "files.desktop") && has_app (tep, "tepper.desktop"));
  g_assert_cmpstr (((LnApp *) tep->pdata[2])->id, ==, "editor.desktop");
  /* "tệp" with its tone marks finds the same, and so does a Vietnamese name typed without them. */
  g_assert_cmpuint (accented->len, ==, 3);
  g_assert_cmpuint (words->len, ==, 1);
  g_assert_cmpstr (((LnApp *) words->pdata[0])->id, ==, "drawing.desktop");
  g_assert_cmpuint (none->len, ==, 0);
  g_assert_cmpuint (blank->len, ==, 0);
  g_assert_cmpuint (run->len, ==, 1);
  g_assert_cmpuint (generic->len, ==, 1);
  g_assert_cmpuint (settings->len, ==, 1);
  g_assert_true (((LnApp *) settings->pdata[0])->settings);
  /* A name typed without its spaces ("giaodien" for "Giao diện"), alone or beside another word. */
  g_assert_cmpuint (tight->len, ==, 1);
  g_assert_cmpstr (((LnApp *) tight->pdata[0])->id, ==, "appearance.desktop");
  g_assert_cmpuint (tight_words->len, ==, 1);
  g_assert_cmpstr (((LnApp *) tight_words->pdata[0])->id, ==, "drawing.desktop");
}

/* An app and a settings dialog whose names start with the word: the app first. */
static void
test_search_settings_last (void)
{
  g_autoptr (LnModel) model = load ();
  g_autoptr (GPtrArray) found = NULL;
  LnApp *appearance = ln_model_lookup (model, "appearance.desktop");
  char *name = appearance->folded;

  /* Make "Giao diện" and "Tệp" start alike for this test only. */
  appearance->folded = g_strdup ("tep giao dien");
  g_free (appearance->hay);
  appearance->hay = g_strdup ("tep giao dien");
  found = search (model, "tep");
  g_assert_cmpstr (((LnApp *) found->pdata[found->len - 2])->id, ==, "appearance.desktop");
  g_free (appearance->folded);
  appearance->folded = name;
}

/* What is typed is the name of a settings dialog: it comes before the apps that have the words elsewhere, or only begin
 * so. Then the names that begin with all that was typed, before those that begin with its first word. */
static void
test_search_name_first (void)
{
  g_autoptr (LnModel) model = load ();
  const char *const typed[] = { "giao diện", "giao dien", "giaodien", "giao  DIỆN " };
  LnApp *files = ln_model_lookup (model, "files.desktop");
  LnApp *editor = ln_model_lookup (model, "editor.desktop");
  LnApp *appearance = ln_model_lookup (model, "appearance.desktop");

  /* For this test only: an app called "Giao diện mới" and one called "Giao" with "diện" among its keywords. */
  g_free (files->folded);
  files->folded = g_strdup ("giao dien moi");
  g_free (files->tight);
  files->tight = g_strdup ("giaodienmoi ");
  g_free (files->hay);
  files->hay = g_strdup ("giao dien moi");
  g_free (editor->folded);
  editor->folded = g_strdup ("giao");
  g_free (editor->hay);
  editor->hay = g_strdup ("giao dien giaodien");
  for (guint i = 0; i < G_N_ELEMENTS (typed); i++)
    {
      g_autoptr (GPtrArray) found = search (model, typed[i]);

      g_assert_cmpuint (found->len, ==, 3);
      g_assert_true (found->pdata[0] == appearance);
      g_assert_true (found->pdata[1] == files);
      g_assert_true (found->pdata[2] == editor);
      g_assert_cmpint (ln_model_name_match (appearance, typed[i]), ==, 2);
      g_assert_cmpint (ln_model_name_match (files, typed[i]), ==, 1);
      g_assert_cmpint (ln_model_name_match (editor, typed[i]), ==, 0);
    }
}

/* "cỡ icon" is "co icon" to the search: the app that has both words comes before the settings of Xfce's panel, whose
 * words "thanh công cụ" only begin with "co" ("Bảng" comes first by its name). A word not typed to its end changes
 * nothing, and the panel is still found by all of its own. */
static void
test_search_whole_words (void)
{
  g_autoptr (LnModel) model = load ();
  const char *const typed[] = { "cỡ icon", "co icon", "cỡ  ICON " };
  LnApp *looks = ln_model_lookup (model, "tepper.desktop");
  LnApp *panel = ln_model_lookup (model, "appearance.desktop");
  g_autoptr (GPtrArray) begun = NULL;
  g_autoptr (GPtrArray) tool = NULL;

  /* For this test only: the two with the words of CaramOS Looks and of "Bảng", both settings, in the order of their
   * names. */
  g_free (panel->hay);
  panel->hay = g_strdup ("bang panel thanh cong cu status icons plugins bieu tuong panel-preferences");
  g_free (looks->hay);
  looks->hay = g_strdup ("caramos looks giao dien kich thuoc co icon size bieu tuong to nho caramos-customize");
  looks->settings = TRUE;
  g_free (looks->folded);
  looks->folded = g_strdup ("caramos looks");
  g_free (panel->folded);
  panel->folded = g_strdup ("bang");
  for (guint i = 0; i < G_N_ELEMENTS (typed); i++)
    {
      g_autoptr (GPtrArray) found = search (model, typed[i]);

      g_assert_cmpuint (found->len, ==, 2);
      g_assert_true (found->pdata[0] == looks);
      g_assert_true (found->pdata[1] == panel);
    }
  begun = search (model, "co ico");
  g_assert_cmpuint (begun->len, ==, 2);
  g_assert_true (begun->pdata[0] == panel);
  tool = search (model, "thanh công cụ");
  g_assert_cmpuint (tool->len, ==, 1);
  g_assert_true (tool->pdata[0] == panel);
}

/* The ids of a list of uses, in its order, and their uses as "3,1,1". */
static char *
uses_text (GPtrArray *list)
{
  GString *text = g_string_new (NULL);

  for (guint i = 0; list != NULL && i < list->len; i++)
    g_string_append_printf (text, "%s%s=%u", i > 0 ? "," : "", ((LnUse *) list->pdata[i])->id,
                            ((LnUse *) list->pdata[i])->uses);
  return g_string_free (text, FALSE);
}

static void
test_recent (void)
{
  g_autoptr (LnModel) model = load ();
  const char *seed_ids[] = { "calc.desktop", "gone.desktop", "files.desktop", NULL };
  const char *starters[] = { "files.desktop", "center.desktop", "editor.desktop", NULL };
  g_autoptr (GPtrArray) seed = ln_recent_from_ids (seed_ids);
  g_autoptr (GPtrArray) one = NULL;
  g_autoptr (GPtrArray) two = NULL;
  g_autoptr (GPtrArray) three = NULL;
  g_autoptr (GPtrArray) four = NULL;
  g_autoptr (GPtrArray) read = NULL;
  g_auto (GStrv) ranked = NULL;
  g_autoptr (GPtrArray) apps = NULL;
  g_autoptr (GMainContext) context = g_main_context_ref_thread_default ();
  g_autofree char *file = NULL;
  g_autofree char *text = NULL;

  /* Pushing puts an id first with one use more, and keeps the last opened, MAX at most. */
  one = ln_recent_push (seed, "files.desktop", 3);
  text = uses_text (one);
  g_assert_cmpstr (text, ==, "files.desktop=2,calc.desktop=1,gone.desktop=1");
  g_free (g_steal_pointer (&text));
  two = ln_recent_push (one, "new.desktop", 2);
  text = uses_text (two);
  g_assert_cmpstr (text, ==, "new.desktop=1,files.desktop=2");
  g_free (g_steal_pointer (&text));
  three = ln_recent_push (NULL, "calc.desktop", 5);
  text = uses_text (three);
  g_assert_cmpstr (text, ==, "calc.desktop=1");
  g_free (g_steal_pointer (&text));

  /* Shown most used first, as Cinnamon's AppUsage; among equal uses, the last opened first. */
  four = ln_recent_push (one, "gone.desktop", 5); /* gone=2, files=2, calc=1 */
  ranked = ln_recent_ranked (four);
  g_assert_cmpstrv (ranked, ((const char *const[]){ "gone.desktop", "files.desktop", "calc.desktop", NULL }));
  g_strfreev (g_steal_pointer (&ranked));
  ranked = ln_recent_ranked (two);
  g_assert_cmpstrv (ranked, ((const char *const[]){ "files.desktop", "new.desktop", NULL }));
  g_strfreev (g_steal_pointer (&ranked));
  ranked = ln_recent_ranked (NULL);
  g_assert_cmpuint (g_strv_length (ranked), ==, 0);
  g_strfreev (g_steal_pointer (&ranked));

  /* Shown: the recent apps the model has, then the starters, five at most, each once. */
  apps = ln_recent_apps (model, seed_ids, starters, 5);
  g_assert_cmpuint (apps->len, ==, 4);
  g_assert_cmpstr (((LnApp *) apps->pdata[0])->id, ==, "calc.desktop");
  g_assert_cmpstr (((LnApp *) apps->pdata[1])->id, ==, "files.desktop");
  g_assert_cmpstr (((LnApp *) apps->pdata[2])->id, ==, "center.desktop");
  g_ptr_array_unref (g_steal_pointer (&apps));
  apps = ln_recent_apps (model, NULL, starters, 2);
  g_assert_cmpuint (apps->len, ==, 2);

  /* The state file (XDG_STATE_HOME was set before anything read it: see main): "USES ID" a line. */
  g_assert_null (ln_recent_read ());
  ln_recent_write_async (four);
  file = g_build_filename (g_get_user_state_dir (), "caramos-launcher", "recent", NULL);
  /* Written in the background: the file may exist and still be empty for a moment. */
  for (int i = 0; i < 3000; i++)
    {
      g_autoptr (GPtrArray) now = NULL;

      while (g_main_context_iteration (context, FALSE))
        ;
      now = ln_recent_read ();
      if (now != NULL && now->len == four->len)
        break;
      g_usleep (10000);
    }
  {
    g_autofree char *saved = NULL;

    g_assert_true (g_file_get_contents (file, &saved, NULL, NULL));
    g_assert_cmpstr (saved, ==, "2 gone.desktop\n2 files.desktop\n1 calc.desktop\n");
  }
  read = ln_recent_read ();
  text = uses_text (read);
  g_assert_cmpstr (text, ==, "gone.desktop=2,files.desktop=2,calc.desktop=1");
  g_free (g_steal_pointer (&text));
  g_ptr_array_unref (g_steal_pointer (&read));

  /* The file of launcher 2.1.0 (ids alone) counts each once; a line that is not one is left out. */
  g_assert_true (g_file_set_contents (file, "firefox.desktop\n\n 7 nemo.desktop \n0 zero.desktop\nx y\n", -1, NULL));
  read = ln_recent_read ();
  text = uses_text (read);
  g_assert_cmpstr (text, ==, "firefox.desktop=1,nemo.desktop=7");
  g_remove (file);
}

/* "Mở gần đây" is never empty: the file manager, App Center, the web browser and the settings fill the slots the
 * apps opened leave, those that are installed and shown, each once (as the Cinnamon launcher). */
static void
test_defaults (void)
{
  g_autoptr (LnModel) model = load ();
  g_auto (GStrv) plain = ln_default_apps (model, NULL, NULL);
  g_auto (GStrv) chromium = ln_default_apps (model, NULL, "chromium.desktop");
  g_auto (GStrv) gone = ln_default_apps (model, "gone.desktop", "gone.desktop");
  g_auto (GStrv) twice = ln_default_apps (model, NULL, "nemo.desktop");
  g_auto (GStrv) thunar = ln_default_apps (model, "thunar.desktop", NULL);
  g_auto (GStrv) hidden = ln_default_apps (model, "hidden.desktop", NULL);
  g_auto (GStrv) missing = NULL;
  const char *one[] = { "calc.desktop", "firefox.desktop", NULL };
  const char *five[] = { "calc.desktop", "editor.desktop", "files.desktop", "drawing.desktop", "run.desktop", NULL };
  g_autoptr (GPtrArray) fresh = NULL;
  g_autoptr (GPtrArray) some = NULL;
  g_autoptr (GPtrArray) full = NULL;

  g_assert_cmpstrv (plain, ((const char *const[]){ "nemo.desktop", "caramos-app-center.desktop", "firefox.desktop",
                                                   "xfce-settings-manager.desktop", NULL }));
  /* The default browser, else Firefox. */
  g_assert_cmpstr (chromium[2], ==, "chromium.desktop");
  g_assert_cmpstr (gone[2], ==, "firefox.desktop");
  g_assert_cmpstr (twice[2], ==, "firefox.desktop");
  g_assert_cmpuint (g_strv_length (twice), ==, 4);
  /* The default file manager, else Nemo; one the menu does not show (NoDisplay) is passed over. */
  g_assert_cmpstr (thunar[0], ==, "thunar.desktop");
  g_assert_cmpstr (gone[0], ==, "nemo.desktop");
  g_assert_cmpstr (hidden[0], ==, "nemo.desktop");

  /* A new account: the four; some apps opened: those first, then the rest, no app twice; a full row: no default. */
  fresh = ln_recent_apps (model, NULL, (const char *const *) plain, 5);
  g_assert_cmpuint (fresh->len, ==, 4);
  g_assert_cmpstr (((LnApp *) fresh->pdata[0])->id, ==, "nemo.desktop");
  some = ln_recent_apps (model, one, (const char *const *) plain, 5);
  g_assert_cmpuint (some->len, ==, 5);
  g_assert_cmpstr (((LnApp *) some->pdata[0])->id, ==, "calc.desktop");
  g_assert_cmpstr (((LnApp *) some->pdata[1])->id, ==, "firefox.desktop");
  g_assert_cmpstr (((LnApp *) some->pdata[2])->id, ==, "nemo.desktop");
  g_assert_cmpstr (((LnApp *) some->pdata[4])->id, ==, "xfce-settings-manager.desktop");
  full = ln_recent_apps (model, five, (const char *const *) plain, 5);
  g_assert_cmpuint (full->len, ==, 5);
  for (guint i = 0; i < full->len; i++)
    g_assert_cmpstr (((LnApp *) full->pdata[i])->id, ==, five[i]);

  /* An app that is not installed is left out. */
  g_hash_table_remove (model->by_id, "caramos-app-center.desktop");
  missing = ln_default_apps (model, NULL, NULL);
  g_assert_cmpstrv (missing, ((const char *const[]){ "nemo.desktop", "firefox.desktop", "xfce-settings-manager.desktop",
                                                     NULL }));
}

static void
loaded (GObject *source, GAsyncResult *result, gpointer data)
{
  g_autoptr (GError) error = NULL;
  LnModel **out = data;

  *out = ln_model_load_finish (result, &error);
  g_assert_no_error (error);
}

/* The panel reads the menu in a thread. */
static void
test_load_async (void)
{
  g_autofree char *path = g_build_filename (FIXTURES_DIR, "launcher", "test.menu", NULL);
  LnModel *model = NULL;

  ln_model_load_async (path, NULL, loaded, &model);
  while (model == NULL)
    g_main_context_iteration (NULL, TRUE);
  g_assert_cmpuint (model->folders->len, ==, 4);
  g_assert_nonnull (model->menu);
  ln_model_unref (model);
}

static LnModel *
load_vi (void)
{
  g_autofree char *path = g_build_filename (FIXTURES_DIR, "launcher-vi", "vi.menu", NULL);
  g_autoptr (GError) error = NULL;
  LnModel *model = ln_model_load (path, &error);

  g_assert_no_error (error);
  g_assert_nonnull (model);
  return model;
}

static LnFolder *
folder_of (LnModel *model, const char *id)
{
  for (guint i = 0; i < model->folders->len; i++)
    if (g_str_equal (((LnFolder *) model->folders->pdata[i])->id, id))
      return model->folders->pdata[i];
  g_assert_not_reached ();
}

static gboolean
finds (LnModel *model, const char *query, const char *id)
{
  g_autoptr (GPtrArray) found = ln_model_search (model, query);

  return has_app (found, id);
}

static void
test_names_table (void)
{
  guint n;
  const LnName *names = ln_names_all (&n);

  g_assert_cmpuint (n, >, 38);
  for (guint i = 0; i < n; i++)
    {
      /* Sorted for bsearch, and each one found. */
      if (i > 0)
        g_assert_cmpint (strcmp (names[i - 1].id, names[i].id), <, 0);
      g_assert_true (ln_names_lookup (names[i].id) == &names[i]);
      g_assert_true (names[i].name != NULL || names[i].keywords != NULL);
      g_assert_true (names[i].name == NULL || g_utf8_validate (names[i].name, -1, NULL));
    }
  g_assert_null (ln_names_lookup ("firefox.desktop"));
  g_assert_cmpstr (ln_names_lookup ("xfce-display-settings.desktop")->name, ==, "Màn hình");
  g_assert_cmpstr (ln_names_lookup ("xfce-settings")->name, ==, "Cài đặt");
  /* What Linux Mint 27 calls differently, or has another program for: found by the same words. */
  g_assert_cmpstr (ln_names_lookup ("org.pulseaudio.pavucontrol.desktop")->keywords, ==,
                   ln_names_lookup ("pavucontrol.desktop")->keywords);
  g_assert_cmpstr (ln_names_lookup ("org.x.clockenstein.Calendar.desktop")->keywords, ==,
                   ln_names_lookup ("org.gnome.Calendar.desktop")->keywords);
  g_assert_cmpstr (ln_names_lookup ("org.x.unfold.desktop")->keywords, ==,
                   ln_names_lookup ("org.gnome.FileRoller.desktop")->keywords);
}

static void
test_names_wanted (void)
{
  const char *vi[] = { "vi", "vi_VN", "vi_VN.UTF-8", "vi_VN@x", "vi:en" };
  const char *other[] = { "en", "en_US.UTF-8", "C", "vix", "fr_FR" };

  for (guint i = 0; i < G_N_ELEMENTS (vi); i++)
    {
      g_setenv ("LANGUAGE", vi[i], TRUE);
      g_assert_true (ln_names_wanted ());
    }
  for (guint i = 0; i < G_N_ELEMENTS (other); i++)
    {
      g_setenv ("LANGUAGE", other[i], TRUE);
      g_assert_false (ln_names_wanted ());
    }
  g_setenv ("LANGUAGE", "C", TRUE);
}

static gboolean
one_of (const char *name, const char *first, const char *second)
{
  return g_str_equal (name, first) || g_str_equal (name, second);
}

/* In a Vietnamese session an app or a folder without a Name[vi] takes CaramOS's name, and the search finds it by
 * either name; one with its own Name[vi] keeps it; outside Vietnamese nothing changes. */
static void
test_names_vietnamese (void)
{
  LnModel *model;

  g_setenv ("LANGUAGE", "C", TRUE);
  model = load_vi ();
  g_assert_cmpstr (ln_model_lookup (model, "xfce-display-settings.desktop")->name, ==, "Display");
  g_assert_cmpstr (folder_of (model, "xfce-settings")->name, ==, "Settings");
  g_assert_false (finds (model, "man hinh", "xfce-display-settings.desktop"));
  ln_model_unref (model);

  g_setenv ("LANGUAGE", "vi_VN:en", TRUE);
  model = load_vi ();
  g_assert_cmpstr (ln_model_lookup (model, "xfce-display-settings.desktop")->name, ==, "Màn hình");
  g_assert_cmpstr (folder_of (model, "xfce-settings")->name, ==, "Cài đặt");
  /* Its own Name[vi] wins. garcon 4.18 shows it in a Vietnamese locale only, and the tests have none, so the English;
   * garcon 4.20 goes by LANGUAGE. */
  g_assert_true (one_of (ln_model_lookup (model, "xfce-keyboard-settings.desktop")->name, "Keyboard", "Phím và phím tắt"));
  /* The words for the search stay, for people do not know what it calls itself. */
  g_assert_true (finds (model, "phim tat ban phim", "xfce-keyboard-settings.desktop"));
  g_assert_true (one_of (folder_of (model, "xfce-office")->name, "Office", "Văn phòng của CaramOS"));
  /* A Name[vi] that only repeats the English one is none. */
  g_assert_cmpstr (ln_model_lookup (model, "xfce-backdrop-settings.desktop")->name, ==, "Màn hình nền");
  /* A brand keeps its name and gains Vietnamese words. */
  g_assert_cmpstr (ln_model_lookup (model, "timeshift-gtk.desktop")->name, ==, "Timeshift");
  g_assert_true (finds (model, "sao luu", "timeshift-gtk.desktop"));
  g_assert_true (finds (model, "timeshift", "timeshift-gtk.desktop"));
  /* An app with a Vietnamese name of its own gains them too. */
  g_assert_true (finds (model, "thong tin", "mintreport.desktop"));
  g_assert_true (finds (model, "giới thiệu", "mintreport.desktop"));
  g_assert_true (finds (model, "gioi thieu", "mintreport.desktop"));
  /* Both names, with or without tone marks, and the app's own keywords. */
  g_assert_true (finds (model, "màn hình", "xfce-display-settings.desktop"));
  g_assert_true (finds (model, "man hinh", "xfce-display-settings.desktop"));
  g_assert_true (finds (model, "display", "xfce-display-settings.desktop"));
  /* The English name ranks as a name: the Display settings before Notes, an app (apps come before settings) that
   * only has "display" in its keywords. */
  {
    g_autoptr (GPtrArray) found = ln_model_search (model, "displ");

    g_assert_cmpuint (found->len, >=, 2);
    g_assert_cmpstr (((LnApp *) found->pdata[0])->id, ==, "xfce-display-settings.desktop");
  }
  g_assert_true (finds (model, "monitor", "xfce-display-settings.desktop"));
  g_assert_true (finds (model, "do phan giai", "xfce-display-settings.desktop"));
  g_assert_cmpstr (ln_model_lookup (model, "notes.desktop")->name, ==, "Notes");
  ln_model_unref (model);
  g_setenv ("LANGUAGE", "C", TRUE);
}

/* A foreign word typed with Vietnamese typing on: Telex took some of its letters for marks. */
static void
test_search_telex (void)
{
  g_autoptr (LnModel) model = load_vi ();

  g_assert_true (finds (model, "display", "xfce-display-settings.desktop"));
  g_assert_true (finds (model, "díplay", "xfce-display-settings.desktop"));
  g_assert_true (finds (model, "keyboảd", "xfce-keyboard-settings.desktop"));
  g_assert_true (finds (model, "KEYBOẢD", "xfce-keyboard-settings.desktop"));
  g_assert_true (finds (model, "nóte", "notes.desktop")); /* the s was typed last */
  g_assert_true (finds (model, "timéhift", "timeshift-gtk.desktop"));
  g_assert_true (finds (model, "timéhìt", "timeshift-gtk.desktop")); /* two marks */
  g_assert_true (finds (model, "ưindow", "notes.desktop")); /* "window": a w by itself is ư */
  g_assert_false (finds (model, "đíplay", "xfce-display-settings.desktop"));
  g_assert_false (finds (model, "dìplay", "xfce-display-settings.desktop"));
  /* It ranks as the word that was meant: the name before a keyword. */
  {
    g_autoptr (GPtrArray) found = ln_model_search (model, "dípl");

    g_assert_cmpuint (found->len, >=, 2);
    g_assert_cmpstr (((LnApp *) found->pdata[0])->id, ==, "xfce-display-settings.desktop");
  }
  /* "term" comes as "tẻm": as typed it is "tem", which "system" of the Task Manager's words has inside. The terminal,
   * where a word begins with "term", comes first (it was fifth on Xfce, in the first trial of CaramOS 2.0). */
  {
    g_autoptr (GPtrArray) found = ln_model_search (model, "tẻm");

    g_assert_true (has_app (found, "xfce4-taskmanager.desktop"));
    g_assert_cmpstr (((LnApp *) found->pdata[0])->id, ==, "xfce4-terminal.desktop");
  }
  /* Its Vietnamese name does not say "terminal", its file does: before a game that only has the word among its keywords
   * (Freesweep, by the alphabet). */
  {
    const char *const typed[] = { "term", "tẻm", "terminal" };

    for (guint i = 0; i < G_N_ELEMENTS (typed); i++)
      {
        g_autoptr (GPtrArray) found = ln_model_search (model, typed[i]);

        g_assert_true (has_app (found, "freesweep.desktop"));
        g_assert_cmpstr (((LnApp *) found->pdata[0])->id, ==, "xfce4-terminal.desktop");
      }
  }
}

/* What the file said when it was marked: Xfce's mark is a checksum, a change after it brings its question back. */
static char *at_the_mark;

static gboolean
trusted (GFile *icon, GError **error)
{
  g_clear_pointer (&at_the_mark, g_free);
  return g_file_load_contents (icon, NULL, &at_the_mark, NULL, NULL, error);
}

/* The Name[vi] of the icon that ID's app gets on the desktop, NULL without one. */
static char *
name_on_the_desktop (LnModel *model, const char *id)
{
  g_autofree char *icon = ln_desktop_icon (ln_model_lookup (model, id)->path);
  g_autofree char *text = NULL;
  g_autoptr (GKeyFile) file = g_key_file_new ();
  g_autoptr (GError) error = NULL;

  g_assert_nonnull (icon);
  g_assert_true (ln_desktop_add (ln_model_lookup (model, id)->path, &error));
  g_assert_no_error (error);
  g_assert_true (g_file_test (icon, G_FILE_TEST_IS_EXECUTABLE));
  g_assert_true (g_file_get_contents (icon, &text, NULL, NULL));
  g_assert_cmpstr (at_the_mark, ==, text);
  g_assert_true (g_key_file_load_from_file (file, icon, G_KEY_FILE_KEEP_TRANSLATIONS, NULL));
  g_assert_cmpint (g_remove (icon), ==, 0);
  return g_key_file_get_string (file, "Desktop Entry", "Name[vi]", NULL);
}

/* "Add to the desktop" in a Vietnamese session: the icon has the menu's name, not the English one of an app without a
 * Vietnamese name of its own. */
static void
test_desktop_icon_name (void)
{
  g_autofree char *desktop = g_build_filename (g_get_user_config_dir (), "Desktop", NULL);
  g_autofree char *dirs = g_build_filename (g_get_user_config_dir (), "user-dirs.dirs", NULL);
  g_autofree char *line = g_strdup_printf ("XDG_DESKTOP_DIR=\"%s\"\n", desktop);
  g_autoptr (LnModel) model = NULL;
  g_autofree char *display = NULL, *report = NULL, *english = NULL;

  g_assert_cmpint (g_mkdir_with_parents (desktop, 0700), ==, 0);
  g_assert_true (g_file_set_contents (dirs, line, -1, NULL));
  g_reload_user_special_dirs_cache ();
  ln_desktop_set_trust_hook (trusted);
  g_setenv ("LANGUAGE", "vi_VN:en", TRUE);
  model = load_vi ();
  display = name_on_the_desktop (model, "xfce-display-settings.desktop");
  g_assert_cmpstr (display, ==, "Màn hình");
  report = name_on_the_desktop (model, "mintreport.desktop");
  g_assert_cmpstr (report, ==, "Thông tin hệ thống");
  g_setenv ("LANGUAGE", "C", TRUE);
  english = name_on_the_desktop (model, "xfce-display-settings.desktop");
  g_assert_null (english);
  ln_desktop_set_trust_hook (NULL);
  g_clear_pointer (&at_the_mark, g_free);
}

/* A name the person gave an app, in the menu editor ("Sửa menu" writes Name and Name[vi_VN] alike) or by hand (Name alone):
 * CaramOS's does not replace it, in the menu or on the desktop. A copy with the package's name is no renamed app. */
static void
test_names_of_the_person (void)
{
  const char *id = "xfce-settings-manager.desktop";
  const char *names[] = { "Name=Tủ đồ nghề\nName[vi_VN]=Tủ đồ nghề\n", "Name=Tủ đồ nghề\n", "Name=%s\nIcon=other\n" };
  g_autofree char *folder = g_build_filename (g_get_user_data_dir (), "applications", NULL);
  g_autofree char *path = g_build_filename (folder, id, NULL);
  g_autofree char *packaged = g_build_filename (FIXTURES_DIR, "launcher/share/applications", id, NULL);
  g_autoptr (GKeyFile) file = g_key_file_new ();
  g_autofree char *name = NULL;

  g_assert_true (g_key_file_load_from_file (file, packaged, G_KEY_FILE_NONE, NULL));
  name = g_key_file_get_string (file, "Desktop Entry", "Name", NULL);
  g_assert_cmpint (g_mkdir_with_parents (folder, 0700), ==, 0);
  g_setenv ("LANGUAGE", "vi_VN:en", TRUE);
  for (guint i = 0; i < G_N_ELEMENTS (names); i++)
    {
      g_auto (GStrv) parts = g_strsplit (names[i], "%s", 2);
      g_autofree char *lines = g_strjoinv (name, parts);
      g_autofree char *text = g_strconcat ("[Desktop Entry]\nType=Application\nExec=true\n", lines, NULL);

      g_assert_true (g_file_set_contents (path, text, -1, NULL));
      if (i < 2)
        g_assert_null (ln_names_for (id, path));
      else
        g_assert_nonnull (ln_names_for (id, path));
    }
  g_assert_cmpint (g_remove (path), ==, 0);
  g_setenv ("LANGUAGE", "C", TRUE);
}

int
main (int argc, char **argv)
{
  g_autofree char *state = g_dir_make_tmp ("ln-test-XXXXXX", NULL);

  /* Before GLib reads them: the menu in Vietnamese, the state file in a folder of the test's own. */
  g_setenv ("XDG_STATE_HOME", state, TRUE);
  g_setenv ("XDG_CONFIG_HOME", state, TRUE);
  g_setenv ("XDG_DATA_HOME", state, TRUE);
  g_setenv ("XDG_DATA_DIRS", FIXTURES_DIR "/launcher/share", TRUE);
  g_setenv ("XDG_CONFIG_DIRS", FIXTURES_DIR "/launcher", TRUE);
  /* Not Vietnamese, whatever the machine's: the menu's names are already (ln-names.c stays out of the way). */
  g_setenv ("LANGUAGE", "C", TRUE);
  garcon_set_environment ("XFCE");
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/launcher/fold", test_fold);
  g_test_add_func ("/launcher/folders", test_folders);
  g_test_add_func ("/launcher/apps", test_apps);
  g_test_add_func ("/launcher/search", test_search);
  g_test_add_func ("/launcher/search-telex", test_search_telex);
  g_test_add_func ("/launcher/search-settings-last", test_search_settings_last);
  g_test_add_func ("/launcher/search-name-first", test_search_name_first);
  g_test_add_func ("/launcher/search-whole-words", test_search_whole_words);
  g_test_add_func ("/launcher/recent", test_recent);
  g_test_add_func ("/launcher/defaults", test_defaults);
  g_test_add_func ("/launcher/load-async", test_load_async);
  g_test_add_func ("/launcher/names-table", test_names_table);
  g_test_add_func ("/launcher/names-wanted", test_names_wanted);
  g_test_add_func ("/launcher/names-vietnamese", test_names_vietnamese);
  g_test_add_func ("/launcher/names-of-the-person", test_names_of_the_person);
  g_test_add_func ("/launcher/desktop-icon-name", test_desktop_icon_name);
  return g_test_run ();
}
