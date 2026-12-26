/*
 * CaramOS launcher for the Xfce panel: tests of the files of the home folder in the search (ln-files.c).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The walk runs over a home folder made in a temporary folder (HOME points at it, so the menus walk it too), in a
 * main loop until it is done. Owner 20/12: an image named "2026…" in the home folder, and "2026" in the Start menu found
 * nothing. The rules and the walk need no display; the menus do (Xvfb in `make check`): without one those tests are
 * skipped. Nothing is opened: a hook records the file.
 */

#include <garcon/garcon.h>
#include <gdk/gdkkeysyms.h>
#include <glib/gstdio.h>
#include <gtk/gtk.h>
#include <string.h>
#include <utime.h>

#include "ln-files.h"
#include "ln-model.h"
#include "ln-pad.h"
#include "ln-window.h"
#include "ln-winstart.h"

#ifndef FIXTURES_DIR
#error "the tests Makefile passes -DFIXTURES_DIR"
#endif

static gboolean have_display;
static char *home;  /* the fixture's home folder */
static char *state; /* XDG folders */

/* ---- the fixture ---- */

static char *
make_file (const char *root, const char *relative, time_t modified)
{
  g_autofree char *path = g_build_filename (root, relative, NULL);
  g_autofree char *dir = g_path_get_dirname (path);
  struct utimbuf times = { modified, modified };

  g_assert_cmpint (g_mkdir_with_parents (dir, 0700), ==, 0);
  g_assert_true (g_file_set_contents (path, "x", 1, NULL));
  if (modified != 0)
    g_assert_cmpint (utime (path, &times), ==, 0);
  return g_filename_to_uri (path, NULL, NULL);
}

static char *
make_dir (const char *root, const char *relative, time_t modified)
{
  g_autofree char *path = g_build_filename (root, relative, NULL);
  struct utimbuf times = { modified, modified };

  g_assert_cmpint (g_mkdir_with_parents (path, 0700), ==, 0);
  g_assert_cmpint (utime (path, &times), ==, 0);
  return g_filename_to_uri (path, NULL, NULL);
}

static char *uri_plan, *uri_deep, *uri_image, *uri_report, *uri_project, *uri_trip, *uri_notes;

static void
make_home (void)
{
  home = g_build_filename (state, "home", NULL);
  /* Found for "2026", in this order: names that start with it (newest first), then the others (newest first). */
  uri_plan = make_file (home, "2026-ke-hoach.txt", 2000);
  uri_deep = make_file (home, "a/b/c/d/e/f/2026-sau.txt", 1500); /* in the 6th folder down: still walked */
  uri_image = make_file (home, "Pictures/2026-anh.png", 1000);
  uri_report = make_file (home, "Documents/bao-cao-2026.odt", 3000);
  uri_project = make_file (home, "Documents/Đề án 2026.docx", 500);
  uri_notes = make_file (home, "Documents/Ghi chú họp.txt", 400);
  /* Never: hidden, a backup, too deep, in the folders skipped. */
  g_free (make_file (home, ".secret/2026.txt", 0));
  g_free (make_file (home, ".2026-an.txt", 0));
  g_free (make_file (home, "2026-cu.txt~", 0));
  g_free (make_file (home, "a/b/c/d/e/f/g/2026-qua-sau.txt", 0)); /* the 7th folder down */
  g_free (make_file (home, "node_modules/2026.js", 0));
  g_free (make_file (home, "Code/__pycache__/2026.pyc", 0));
  g_free (make_file (home, "snap/2026.txt", 0));
  g_free (make_file (home, "lib/site-packages/2026.py", 0));
  /* A folder is found by its name too (last: its time is set once its files are made). */
  uri_trip = make_dir (home, "Du lich 2026", 100);
}

/* A source every 10 ms, so a blocking iteration of the main loop comes back to look at the clock. */
static gboolean
tick (gpointer data)
{
  return G_SOURCE_CONTINUE;
}

/* Runs the main loop until EXPR holds (FALSE after SECONDS). */
#define WAIT_FOR(expr, seconds)                                                                                        \
  ({                                                                                                                   \
    gint64 end_ = g_get_monotonic_time () + (seconds) * G_USEC_PER_SEC;                                                \
    while (!(expr) && g_get_monotonic_time () < end_)                                                                  \
      {                                                                                                                \
        if (have_display)                                                                                              \
          while (gtk_events_pending ())                                                                                \
            gtk_main_iteration ();                                                                                     \
        g_main_context_iteration (NULL, TRUE); /* never long: tick () */                                             \
      }                                                                                                                \
    (expr);                                                                                                            \
  })
#define WAIT(expr) WAIT_FOR (expr, 30)

/* Runs the main loop for MS. */
static void
run_for (int ms)
{
  gint64 end = g_get_monotonic_time () + ms * 1000;

  WAIT_FOR (g_get_monotonic_time () >= end, 10);
}

/* ---- the rules ---- */

static LnFile *
file (const char *name, gint64 modified)
{
  g_autofree char *uri = g_strconcat ("file:///home/u/", name, NULL);

  return ln_file_new (uri, name, "text/plain", modified);
}

static void
test_rules (void)
{
  g_auto (GStrv) words = ln_files_words ("  Đề   ÁN ");
  g_auto (GStrv) none = ln_files_words ("   ");
  g_autoptr (GPtrArray) found = g_ptr_array_new_with_free_func ((GDestroyNotify) ln_file_unref);
  g_autoptr (GPtrArray) recent = g_ptr_array_new_with_free_func ((GDestroyNotify) ln_file_unref);
  g_autoptr (GPtrArray) merged = NULL;
  g_autoptr (GPtrArray) few = NULL;

  /* Folded (no Vietnamese marks, đ as d, lower case), split on spaces. */
  g_assert_cmpstrv (words, ((const char *const[]) { "de", "an", NULL }));
  g_assert_cmpstrv (none, ((const char *const[]) { NULL }));
  /* Every word is in the folded name, anywhere. */
  g_assert_true (ln_files_matches ((const char *const *) words, "de an 2026.docx"));
  g_assert_true (ln_files_matches ((const char *const *) words, "ban an de"));
  g_assert_false (ln_files_matches ((const char *const *) words, "de 2026.docx"));
  g_assert_false (ln_files_matches ((const char *const *) none, "de an"));

  /* Names that start with the first word first, then the newest. */
  g_ptr_array_add (found, file ("bao-cao-2026.odt", 3000));
  g_ptr_array_add (found, file ("2026-anh.png", 1000));
  g_ptr_array_add (found, file ("de-an-2026.docx", 500));
  g_ptr_array_add (found, file ("2026-ke-hoach.txt", 2000));
  ln_files_order (found, "2026");
  g_assert_cmpstr (((LnFile *) found->pdata[0])->name, ==, "2026-ke-hoach.txt");
  g_assert_cmpstr (((LnFile *) found->pdata[1])->name, ==, "2026-anh.png");
  g_assert_cmpstr (((LnFile *) found->pdata[2])->name, ==, "bao-cao-2026.odt");
  g_assert_cmpstr (((LnFile *) found->pdata[3])->name, ==, "de-an-2026.docx");

  /* The recent ones first, each file once, at most the limit. */
  g_ptr_array_add (recent, file ("2026-anh.png", 9000));
  g_ptr_array_add (recent, file ("lich-2026.pdf", 8000));
  merged = ln_files_merge (recent, found, 6);
  g_assert_cmpuint (merged->len, ==, 5);
  g_assert_cmpstr (((LnFile *) merged->pdata[0])->name, ==, "2026-anh.png");
  g_assert_cmpint (((LnFile *) merged->pdata[0])->modified, ==, 9000);
  g_assert_cmpstr (((LnFile *) merged->pdata[1])->name, ==, "lich-2026.pdf");
  g_assert_cmpstr (((LnFile *) merged->pdata[2])->name, ==, "2026-ke-hoach.txt");
  g_assert_cmpstr (((LnFile *) merged->pdata[3])->name, ==, "bao-cao-2026.odt");
  few = ln_files_merge (recent, found, 3);
  g_assert_cmpuint (few->len, ==, 3);
  {
    g_autoptr (LnFile) named = ln_file_new ("x", "Ảnh Đẹp", NULL, 0);

    g_assert_cmpstr (named->folded, ==, "anh dep");
  }
}

/* ---- the walk ---- */

typedef struct
{
  LnFiles *files;
  GPtrArray *calls; /* Call */
  char *switch_to;  /* searched for from the first report (cancel-on-new-query) */
  gboolean stop_on_first;
  gboolean done;
} Walker;

typedef struct
{
  char *query; /* what was searched for when the report came */
  GPtrArray *items;
  gboolean done;
  gint64 at; /* g_get_monotonic_time () */
} Call;

static void
call_free (gpointer data)
{
  Call *call = data;

  g_free (call->query);
  g_ptr_array_unref (call->items);
  g_free (call);
}

static char *current_query;

static void
on_found (GPtrArray *items, gboolean done, gpointer data)
{
  Walker *w = data;
  Call *call = g_new0 (Call, 1);

  call->query = g_strdup (current_query);
  call->items = g_ptr_array_ref (items);
  call->done = done;
  call->at = g_get_monotonic_time ();
  g_ptr_array_add (w->calls, call);
  if (done)
    w->done = TRUE;
  if (w->switch_to != NULL && w->calls->len == 1)
    {
      g_assert_false (done); /* the first report for "2026" is the home folder's own files */
      g_free (current_query);
      current_query = g_strdup (w->switch_to);
      ln_files_search (w->files, current_query);
    }
  if (w->stop_on_first && w->calls->len == 1)
    ln_files_stop (w->files);
}

static void
walker_init (Walker *w, const char *root)
{
  memset (w, 0, sizeof *w);
  w->files = ln_files_new (on_found, w);
  w->calls = g_ptr_array_new_with_free_func (call_free);
  ln_files_set_root (w->files, root);
}

static void
walker_clear (Walker *w)
{
  ln_files_free (w->files);
  run_for (50); /* the walk stopped frees itself when its call under way comes back */
  g_ptr_array_unref (w->calls);
  g_free (w->switch_to);
}

static void
search (Walker *w, const char *query)
{
  g_free (current_query);
  current_query = g_strdup (query);
  ln_files_search (w->files, query);
}

static Call *
last_call (Walker *w)
{
  g_assert_cmpuint (w->calls->len, >, 0);
  return w->calls->pdata[w->calls->len - 1];
}

static const char *
uri_at (GPtrArray *items, guint i)
{
  g_assert_cmpuint (i, <, items->len);
  return ((LnFile *) items->pdata[i])->uri;
}

/* "2026": the image the owner looked for, and every other match, in the order shown; nothing hidden, backed up, too
 * deep or in node_modules, __pycache__, snap or site-packages. */
static void
test_walk (void)
{
  Walker w;
  Call *call;

  walker_init (&w, home);
  search (&w, "2026");
  g_assert_true (WAIT (w.done));
  call = last_call (&w);
  g_assert_true (call->done);
  g_assert_cmpuint (call->items->len, ==, 6);
  g_assert_cmpstr (uri_at (call->items, 0), ==, uri_plan);
  g_assert_cmpstr (uri_at (call->items, 1), ==, uri_deep);
  g_assert_cmpstr (uri_at (call->items, 2), ==, uri_image);
  g_assert_cmpstr (uri_at (call->items, 3), ==, uri_report);
  g_assert_cmpstr (uri_at (call->items, 4), ==, uri_project);
  g_assert_cmpstr (uri_at (call->items, 5), ==, uri_trip);
  g_assert_cmpstr (((LnFile *) call->items->pdata[2])->name, ==, "2026-anh.png");
  /* Its type from its name (image/png with shared-mime-info; a build without it guesses less). */
  g_assert_nonnull (((LnFile *) call->items->pdata[2])->type);
  g_assert_cmpstr (((LnFile *) call->items->pdata[5])->type, ==, "inode/directory");
  g_assert_cmpint (((LnFile *) call->items->pdata[0])->modified, ==, 2000);
  /* Exactly these six: nothing skipped came in (the found list is not cut here). */
  g_assert_cmpuint (ln_files_get_kept (w.files), ==, 6);
  /* Folders walked: home, a..f, Pictures, Documents, Code, lib, Du lich 2026 (not .secret, g, node_modules,
   * __pycache__, snap, site-packages). */
  g_assert_cmpuint (ln_files_get_folders (w.files), ==, 12);
  /* Reports came a folder at a time, each in the order shown; one at the end. */
  for (guint i = 0; i < w.calls->len; i++)
    {
      Call *c = w.calls->pdata[i];

      g_assert_cmpstr (c->query, ==, "2026");
      g_assert_true (c->done == (i == w.calls->len - 1));
      g_assert_cmpuint (c->items->len, <=, LN_FILES_SHOW);
    }
  g_assert_true (ln_files_is_for (w.files, "2026"));
  g_assert_true (ln_files_is_for (w.files, " 2026 "));
  g_assert_false (ln_files_is_for (w.files, "2025"));
  g_assert_cmpuint (ln_files_get_found (w.files)->len, ==, 6);

  /* The same query again keeps what was found: no new walk. */
  search (&w, "2026");
  run_for (400);
  g_assert_false (ln_files_is_walking (w.files));
  g_assert_cmpuint (ln_files_get_found (w.files)->len, ==, 6);
  walker_clear (&w);
}

/* Vietnamese without its marks: "ghi chu" finds "Ghi chú họp.txt", "de an" "Đề án 2026.docx". */
static void
test_words (void)
{
  Walker w;

  walker_init (&w, home);
  search (&w, "ghi chu");
  g_assert_true (WAIT (w.done));
  g_assert_cmpuint (last_call (&w)->items->len, ==, 1);
  g_assert_cmpstr (uri_at (last_call (&w)->items, 0), ==, uri_notes);
  w.done = FALSE;
  search (&w, "ĐỀ ÁN");
  g_assert_true (WAIT (w.done));
  g_assert_cmpuint (last_call (&w)->items->len, ==, 1);
  g_assert_cmpstr (uri_at (last_call (&w)->items, 0), ==, uri_project);
  walker_clear (&w);
}

/* The walk starts 250 ms after the last key, from 2 letters typed. */
static void
test_delay (void)
{
  Walker w;
  gint64 start, last, over;

again:
  walker_init (&w, home);
  search (&w, "2");
  run_for (400);
  g_assert_false (ln_files_is_walking (w.files));
  g_assert_cmpuint (w.calls->len, ==, 0);

  start = g_get_monotonic_time ();
  search (&w, "20");
  run_for (150);
  over = g_get_monotonic_time ();
  search (&w, "202"); /* a key before the 250 ms: the timer starts again */
  last = g_get_monotonic_time ();
  run_for (150);
  if (over - start > 240 * 1000 || g_get_monotonic_time () - last > 240 * 1000)
    {
      walker_clear (&w); /* a busy computer let the 250 ms pass meanwhile: typed anew */
      goto again;
    }
  g_assert_false (ln_files_is_walking (w.files));
  g_assert_cmpuint (w.calls->len, ==, 0);
  g_assert_true (WAIT (w.done));
  g_assert_cmpint (g_get_monotonic_time () - start, >=, 400 * 1000);
  for (guint i = 0; i < w.calls->len; i++)
    g_assert_cmpstr (((Call *) w.calls->pdata[i])->query, ==, "202");
  walker_clear (&w);
}

/* A new query cancels the walk under way: no report for the old one after it; stopping (the menu closed) too. */
static void
test_cancel (void)
{
  Walker w;
  guint first = 0;

  walker_init (&w, home);
  w.switch_to = g_strdup ("ghi chu");
  search (&w, "2026");
  g_assert_true (WAIT (w.done));
  for (guint i = 0; i < w.calls->len; i++)
    {
      Call *c = w.calls->pdata[i];

      if (g_str_equal (c->query, "2026"))
        first++;
      else
        g_assert_cmpstr (c->query, ==, "ghi chu");
    }
  g_assert_cmpuint (first, ==, 1); /* the one that searched again */
  g_assert_cmpstr (last_call (&w)->query, ==, "ghi chu");
  g_assert_cmpstr (uri_at (last_call (&w)->items, 0), ==, uri_notes);
  /* The new walk ran on its own: the "2026" walk was not counted in it. */
  g_assert_cmpuint (ln_files_get_kept (w.files), ==, 1);
  walker_clear (&w);

  walker_init (&w, home);
  w.stop_on_first = TRUE;
  search (&w, "2026");
  g_assert_true (WAIT (w.calls->len > 0));
  run_for (500);
  g_assert_cmpuint (w.calls->len, ==, 1);
  g_assert_false (w.done);
  g_assert_false (ln_files_is_walking (w.files));
  g_assert_cmpuint (ln_files_get_found (w.files)->len, ==, 0);
  walker_clear (&w);

  /* Freed while it walks: nothing comes after (ASan sees the walk freed). */
  walker_init (&w, home);
  search (&w, "2026");
  g_assert_true (WAIT (ln_files_is_walking (w.files)));
  ln_files_free (w.files);
  w.files = NULL;
  run_for (300);
  g_assert_false (w.done);
  g_ptr_array_unref (w.calls);
}

static gboolean button;

static gboolean
button_down (void)
{
  return button;
}

/* The menus draw the files' tiles again at each report, and a tile drawn again between the press and the release of
 * the mouse button loses the click: what comes meanwhile is told once, after the release, and never when the click
 * closed the menu. */
static void
test_button (void)
{
  Walker w;

  ln_files_set_button_hook (button_down);
  button = TRUE;
  walker_init (&w, home);
  search (&w, "2026");
  g_assert_true (WAIT (ln_files_is_walking (w.files)));
  g_assert_true (WAIT (!ln_files_is_walking (w.files)));
  run_for (200);
  g_assert_cmpuint (w.calls->len, ==, 0);
  button = FALSE;
  g_assert_true (WAIT (w.done));
  run_for (200);
  g_assert_cmpuint (w.calls->len, ==, 1);
  g_assert_cmpuint (last_call (&w)->items->len, ==, 6);
  walker_clear (&w);

  button = TRUE;
  walker_init (&w, home);
  search (&w, "2026");
  g_assert_true (WAIT (ln_files_is_walking (w.files)));
  g_assert_true (WAIT (!ln_files_is_walking (w.files)));
  ln_files_stop (w.files); /* the click opened a file: the menu closes */
  button = FALSE;
  run_for (200);
  g_assert_cmpuint (w.calls->len, ==, 0);
  walker_clear (&w);

  /* The same while an app's small menu is open (ln_files_hold): it would go with the tile drawn again under it. */
  walker_init (&w, home);
  ln_files_hold (w.files, TRUE);
  search (&w, "2026");
  g_assert_true (WAIT (ln_files_is_walking (w.files)));
  g_assert_true (WAIT (!ln_files_is_walking (w.files)));
  run_for (200);
  g_assert_cmpuint (w.calls->len, ==, 0);
  ln_files_hold (w.files, FALSE);
  g_assert_true (WAIT (w.done));
  g_assert_cmpuint (w.calls->len, ==, 1);
  walker_clear (&w);
  ln_files_set_button_hook (NULL);
}

/* The tiles are drawn again at most every LN_FILES_GAP ms (xfce-final-report, 1 click of 11 lost on a slow disk): a
 * click that comes between two drawings finds its tile; what is found meanwhile comes together, the end too. */
static void
test_pace (void)
{
  Walker w;

  walker_init (&w, home);
  search (&w, "2026");
  g_assert_true (WAIT (w.done));
  run_for (LN_FILES_GAP + 50);
  g_assert_cmpuint (w.calls->len, >=, 1);
  for (guint i = 1; i < w.calls->len; i++)
    g_assert_cmpint (((Call *) w.calls->pdata[i])->at - ((Call *) w.calls->pdata[i - 1])->at, >=,
                     (LN_FILES_GAP - 5) * 1000);
  g_assert_true (last_call (&w)->done);
  g_assert_cmpuint (last_call (&w)->items->len, ==, 6);
  for (guint i = 0; i + 1 < w.calls->len; i++)
    g_assert_false (((Call *) w.calls->pdata[i])->done);
  walker_clear (&w);
}

/* At most 200 kept, 6 shown, 4000 folders walked; a big folder is not read to its end once 200 are kept. */
static void
test_caps (void)
{
  g_autofree char *many = g_build_filename (state, "many", NULL);
  g_autofree char *big = g_build_filename (state, "big", NULL);
  g_autofree char *wide = g_build_filename (state, "wide", NULL);
  Walker w;

  for (int i = 0; i < 250; i++)
    {
      g_autofree char *name = g_strdup_printf ("2026-%03d.txt", i);

      g_free (make_file (many, name, 1000 + i));
    }
  walker_init (&w, many);
  search (&w, "2026");
  g_assert_true (WAIT (w.done));
  g_assert_cmpuint (ln_files_get_kept (w.files), ==, LN_FILES_KEEP);
  g_assert_cmpuint (LN_FILES_KEEP, ==, 200);
  g_assert_cmpuint (last_call (&w)->items->len, ==, LN_FILES_SHOW);
  g_assert_cmpuint (LN_FILES_SHOW, ==, 6);
  walker_clear (&w);

  for (int i = 0; i < 600; i++)
    {
      g_autofree char *name = g_strdup_printf ("2026-%03d.txt", i);

      g_free (make_file (big, name, 1000 + i));
    }
  walker_init (&w, big);
  search (&w, "2026");
  g_assert_true (WAIT (w.done));
  g_assert_cmpuint (ln_files_get_kept (w.files), ==, LN_FILES_KEEP);
  g_assert_cmpuint (ln_files_get_names (w.files), <, 600);
  g_assert_cmpuint (last_call (&w)->items->len, ==, LN_FILES_SHOW);
  walker_clear (&w);

  for (int i = 0; i < LN_FILES_MAX_FOLDERS + 20; i++)
    {
      g_autofree char *name = g_strdup_printf ("%s/d%04d", wide, i);

      g_assert_cmpint (g_mkdir_with_parents (name, 0700), ==, 0);
    }
  walker_init (&w, wide);
  search (&w, "khong co"); /* no folder's name has it: d2026 would */
  g_assert_true (WAIT_FOR (w.done, 60));
  g_assert_cmpuint (ln_files_get_folders (w.files), ==, LN_FILES_MAX_FOLDERS);
  g_assert_cmpuint (LN_FILES_MAX_FOLDERS, ==, 4000);
  g_assert_cmpuint (last_call (&w)->items->len, ==, 0);
  walker_clear (&w);
  g_assert_cmpint (LN_FILES_MAX_DEPTH, ==, 6);
  g_assert_cmpint (LN_FILES_DELAY, ==, 250);
  g_assert_cmpint (LN_FILES_BATCH, ==, 64);
}

/* ---- the menus ---- */

typedef struct
{
  LnWindow *window;
  LnModel *model;
  char *opened;
} Fixture;

static gboolean
on_open (const char *uri, gpointer data)
{
  Fixture *f = data;

  g_free (f->opened);
  f->opened = g_strdup (uri);
  return TRUE;
}

static gboolean
on_ws_uri (const char *uri, gpointer data)
{
  return on_open (uri, data);
}

static gboolean
on_launch (const LnApp *app, gpointer data)
{
  return TRUE;
}

static void
flush (void)
{
  while (gtk_events_pending ())
    gtk_main_iteration ();
}

static void
set (Fixture *f, const char *name, const char *text)
{
  LnSettings s = *ln_window_get_settings (f->window);
  GValue value = G_VALUE_INIT;

  g_value_init (&value, G_TYPE_STRING);
  g_value_set_string (&value, text);
  ln_settings_set (&s, name, &value);
  g_value_unset (&value);
  ln_window_set_settings (f->window, &s);
  flush ();
}

static void
setup (Fixture *f, gconstpointer data)
{
  g_autofree char *path = g_build_filename (FIXTURES_DIR, "launcher", "test.menu", NULL);
  g_autoptr (GError) error = NULL;

  gtk_recent_manager_purge_items (gtk_recent_manager_get_default (), NULL);
  flush ();
  f->model = ln_model_load (path, &error);
  g_assert_no_error (error);
  f->window = ln_window_new ();
  ln_window_set_launch_hook (f->window, on_launch, f);
  ln_winstart_set_uri_hook (ln_window_get_winstart (f->window), on_ws_uri, f);
  ln_files_set_open_hook (on_open, f);
  ln_window_set_model (f->window, f->model);
  if (data != NULL)
    set (f, "layout", data);
}

static void
teardown (Fixture *f, gconstpointer data)
{
  ln_files_set_open_hook (NULL, NULL);
  ln_window_free (f->window);
  ln_model_unref (f->model);
  g_free (f->opened);
  run_for (50);
}

static void
open_it (Fixture *f)
{
  GdkRectangle bar = { 0, 0, 1, 48 };
  GdkMonitor *monitor = gdk_display_get_primary_monitor (gdk_display_get_default ());
  GdkRectangle geometry;

  if (monitor == NULL)
    monitor = gdk_display_get_monitor (gdk_display_get_default (), 0);
  gdk_monitor_get_geometry (monitor, &geometry);
  bar.x = geometry.x;
  bar.width = geometry.width;
  bar.y = geometry.y + geometry.height - 48;
  ln_window_show (f->window, &bar, GDK_CURRENT_TIME);
  flush ();
  g_assert_true (ln_window_is_open (f->window));
}

/* The items of a view (tiles, rows) that are files: their URIs, in order. */
static GPtrArray *
file_uris (GPtrArray *items)
{
  GPtrArray *uris = g_ptr_array_new ();

  for (guint i = 0; i < items->len; i++)
    {
      const char *uri = g_object_get_data (G_OBJECT (items->pdata[i]), "ln-uri");

      if (uri != NULL)
        g_ptr_array_add (uris, (gpointer) uri);
    }
  return uris;
}

static guint
file_count (GPtrArray *items)
{
  g_autoptr (GPtrArray) uris = file_uris (items);

  return uris->len;
}

static guint
app_count (GPtrArray *items)
{
  guint n = 0;

  for (guint i = 0; i < items->len; i++)
    n += g_object_get_data (G_OBJECT (items->pdata[i]), "ln-app") != NULL;
  return n;
}

/* The grid launcher: the apps at once, "Tệp" after them once typing pauses; a file's tile opens it. */
static void
test_window (Fixture *f, gconstpointer data)
{
  GtkWidget *entry;
  GPtrArray *tiles;
  g_autoptr (GPtrArray) uris = NULL;
  guint apps;

  open_it (f);
  entry = ln_window_get_entry (f->window);
  gtk_entry_set_text (GTK_ENTRY (entry), "fire");
  ln_window_flush_search (f->window);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_SEARCH);
  apps = app_count (ln_window_get_tiles (f->window));
  g_assert_cmpuint (apps, >=, 1); /* at once */
  run_for (600);
  /* No file has "fire" in its name: the apps as they were. */
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, apps);

  gtk_entry_set_text (GTK_ENTRY (entry), "2026");
  ln_window_flush_search (f->window);
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 0); /* no app: the files come later */
  g_assert_true (WAIT (ln_window_get_tiles (f->window)->len == 6));
  tiles = ln_window_get_tiles (f->window);
  uris = file_uris (tiles);
  g_assert_cmpuint (uris->len, ==, 6);
  g_assert_cmpstr (uris->pdata[0], ==, uri_plan);
  g_assert_cmpstr (uris->pdata[2], ==, uri_image);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 0);
  /* A file's tile opens the file and closes the launcher. */
  gtk_button_clicked (GTK_BUTTON (tiles->pdata[2]));
  g_assert_cmpstr (f->opened, ==, uri_image);
  g_assert_false (ln_window_is_open (f->window));
}

/* Another key before the files come: the old query's files never show. */
static void
test_window_new_query (Fixture *f, gconstpointer data)
{
  GtkWidget *entry;

  open_it (f);
  entry = ln_window_get_entry (f->window);
  gtk_entry_set_text (GTK_ENTRY (entry), "2026");
  ln_window_flush_search (f->window);
  run_for (100);
  gtk_entry_set_text (GTK_ENTRY (entry), "ghi chu");
  ln_window_flush_search (f->window);
  g_assert_true (WAIT (ln_window_get_tiles (f->window)->len > 0));
  run_for (400);
  {
    g_autoptr (GPtrArray) uris = file_uris (ln_window_get_tiles (f->window));

    g_assert_cmpuint (uris->len, ==, 1);
    g_assert_cmpstr (uris->pdata[0], ==, uri_notes);
  }
  /* Closed while walking: nothing after. */
  gtk_entry_set_text (GTK_ENTRY (entry), "2026");
  ln_window_flush_search (f->window);
  ln_window_hide (f->window);
  run_for (600);
  g_assert_cmpuint (file_count (ln_window_get_tiles (f->window)), ==, 0);
}

/* Launchpad: the files after the apps (no title, as on Cinnamon). */
static void
test_pad (Fixture *f, gconstpointer data)
{
  LnPad *pad = ln_window_get_pad (f->window);
  GPtrArray *items;

  ln_window_show (f->window, NULL, GDK_CURRENT_TIME);
  flush ();
  g_assert_true (ln_pad_is_open (pad));
  gtk_entry_set_text (GTK_ENTRY (ln_pad_get_entry (pad)), "2026");
  ln_pad_flush_search (pad);
  g_assert_true (WAIT (ln_pad_get_items (pad)->len == 6));
  items = ln_pad_get_items (pad);
  {
    g_autoptr (GPtrArray) uris = file_uris (items);

    g_assert_cmpuint (uris->len, ==, 6);
    g_assert_cmpstr (uris->pdata[2], ==, uri_image);
  }
  g_assert_cmpint (ln_pad_get_selected (pad), ==, 0);
  gtk_button_clicked (GTK_BUTTON (items->pdata[2]));
  g_assert_cmpstr (f->opened, ==, uri_image);
  g_assert_false (ln_pad_is_open (pad));
}

/* A key pressed in WIDGET's window, as test-launcher-window.c sends them. */
static void
send_key (GtkWidget *widget, guint keyval)
{
  GdkEvent *event = gdk_event_new (GDK_KEY_PRESS);

  event->key.window = g_object_ref (gtk_widget_get_window (widget));
  event->key.keyval = keyval;
  event->key.time = GDK_CURRENT_TIME;
  gdk_event_set_device (event, gdk_seat_get_keyboard (gdk_display_get_default_seat (gtk_widget_get_display (widget))));
  gtk_widget_event (widget, event);
  gdk_event_free (event);
  flush ();
}

/* The URI of the item chosen (NULL: none, or not a file). */
static const char *
chosen_uri (GPtrArray *items, int selected)
{
  return selected >= 0 && selected < (int) items->len ? g_object_get_data (G_OBJECT (items->pdata[selected]), "ln-uri")
                                                      : NULL;
}

/* The files are sorted again as the walk finds more: the file chosen stays chosen, not the one now in its place. The
 * home folder comes first with 2026-ke-hoach.txt and "Du lich 2026"; the folder ends up last of six. In each layout. */
static void
test_choice_kept (Fixture *f, gconstpointer data)
{
  const char *layout = data;
  LnWinStart *ws = ln_window_get_winstart (f->window);
  LnPad *pad = ln_window_get_pad (f->window);

  if (g_strcmp0 (layout, "launchpad") == 0)
    {
      ln_window_show (f->window, NULL, GDK_CURRENT_TIME);
      flush ();
      gtk_entry_set_text (GTK_ENTRY (ln_pad_get_entry (pad)), "2026");
      ln_pad_flush_search (pad);
      g_assert_true (WAIT (file_count (ln_pad_get_items (pad)) == 2));
      send_key (ln_pad_get_widget (pad), GDK_KEY_Right);
      g_assert_cmpstr (chosen_uri (ln_pad_get_items (pad), ln_pad_get_selected (pad)), ==, uri_trip);
      g_assert_true (WAIT (file_count (ln_pad_get_items (pad)) == 6));
      run_for (300);
      g_assert_cmpstr (chosen_uri (ln_pad_get_items (pad), ln_pad_get_selected (pad)), ==, uri_trip);
    }
  else if (g_strcmp0 (layout, "win11") == 0)
    {
      open_it (f);
      gtk_entry_set_text (GTK_ENTRY (ln_winstart_get_entry (ws)), "2026");
      ln_winstart_flush_search (ws);
      g_assert_true (WAIT (file_count (ln_winstart_get_rows (ws)) == 2));
      ln_winstart_key (ws, GDK_KEY_Down, 0);
      g_assert_cmpstr (chosen_uri (ln_winstart_get_rows (ws), ln_winstart_get_selected (ws)), ==, uri_trip);
      g_assert_true (WAIT (file_count (ln_winstart_get_rows (ws)) == LN_WS_SEARCH_OTHER));
      run_for (300);
      g_assert_cmpstr (chosen_uri (ln_winstart_get_rows (ws), ln_winstart_get_selected (ws)), ==, uri_trip);
    }
  else
    {
      open_it (f);
      gtk_entry_set_text (GTK_ENTRY (ln_window_get_entry (f->window)), "2026");
      ln_window_flush_search (f->window);
      g_assert_true (WAIT (file_count (ln_window_get_tiles (f->window)) == 2));
      send_key (ln_window_get_widget (f->window), GDK_KEY_Right);
      g_assert_cmpstr (chosen_uri (ln_window_get_tiles (f->window), ln_window_get_selected (f->window)), ==, uri_trip);
      g_assert_true (WAIT (file_count (ln_window_get_tiles (f->window)) == 6));
      run_for (300);
      g_assert_cmpstr (chosen_uri (ln_window_get_tiles (f->window), ln_window_get_selected (f->window)), ==, uri_trip);
    }
}

/* Nothing chosen with the keys: the first item the search chose by itself stays the first, the best match, when a
 * better file comes ("kehoach-moi.txt" starts with the word, so it goes before "xkehoach.txt", found first). Enter
 * then opens the best match, not the file that was first a moment ago. In each layout. */
static void
test_first_stays_first (Fixture *f, gconstpointer data)
{
  const char *layout = data;
  LnWinStart *ws = ln_window_get_winstart (f->window);
  LnPad *pad = ln_window_get_pad (f->window);
  g_autofree char *older = make_file (home, "xkehoach.txt", 5000);
  g_autofree char *best = make_file (home, "Documents/kehoach-moi.txt", 100);
  g_autofree char *older_path = g_filename_from_uri (older, NULL, NULL);
  g_autofree char *best_path = g_filename_from_uri (best, NULL, NULL);
  GPtrArray *items;
  int selected;

  if (g_strcmp0 (layout, "launchpad") == 0)
    {
      ln_window_show (f->window, NULL, GDK_CURRENT_TIME);
      flush ();
      gtk_entry_set_text (GTK_ENTRY (ln_pad_get_entry (pad)), "kehoach");
      ln_pad_flush_search (pad);
      g_assert_true (WAIT (file_count (ln_pad_get_items (pad)) == 1));
      g_assert_true (WAIT (file_count (ln_pad_get_items (pad)) == 2));
      run_for (300);
      items = ln_pad_get_items (pad);
      selected = ln_pad_get_selected (pad);
    }
  else if (g_strcmp0 (layout, "win11") == 0)
    {
      open_it (f);
      gtk_entry_set_text (GTK_ENTRY (ln_winstart_get_entry (ws)), "kehoach");
      ln_winstart_flush_search (ws);
      g_assert_true (WAIT (file_count (ln_winstart_get_rows (ws)) == 1));
      g_assert_true (WAIT (file_count (ln_winstart_get_rows (ws)) == 2));
      run_for (300);
      items = ln_winstart_get_rows (ws);
      selected = ln_winstart_get_selected (ws);
    }
  else
    {
      open_it (f);
      gtk_entry_set_text (GTK_ENTRY (ln_window_get_entry (f->window)), "kehoach");
      ln_window_flush_search (f->window);
      g_assert_true (WAIT (file_count (ln_window_get_tiles (f->window)) == 1));
      g_assert_true (WAIT (file_count (ln_window_get_tiles (f->window)) == 2));
      run_for (300);
      items = ln_window_get_tiles (f->window);
      selected = ln_window_get_selected (f->window);
    }
  g_assert_cmpint (selected, ==, 0);
  g_assert_cmpstr (chosen_uri (items, selected), ==, best);
  g_unlink (older_path);
  g_unlink (best_path);
}

static const char *
label_text (GtkWidget *widget)
{
  return gtk_label_get_text (GTK_LABEL (widget));
}

/* The Windows 11 Start: its "Tệp" group has the recent files that match first, then the home folder's, each once. */
static void
test_winstart (Fixture *f, gconstpointer data)
{
  LnWinStart *ws = ln_window_get_winstart (f->window);
  g_autofree char *other = NULL;
  GtkRecentData recent = { NULL, NULL, (char *) "text/plain", (char *) "test", (char *) "test %u", NULL, FALSE };
  GPtrArray *titles, *rows;

  other = make_file (state, "outside/lich 2026.txt", 0);
  g_assert_true (gtk_recent_manager_add_full (gtk_recent_manager_get_default (), other, &recent));
  recent.mime_type = (char *) "image/png";
  g_assert_true (gtk_recent_manager_add_full (gtk_recent_manager_get_default (), uri_image, &recent));
  flush ();
  open_it (f);
  g_assert_true (ln_winstart_is_open (ws));
  gtk_entry_set_text (GTK_ENTRY (ln_winstart_get_entry (ws)), "2026");
  ln_winstart_flush_search (ws);
  /* At once: the recent files that match. */
  g_assert_cmpuint (file_count (ln_winstart_get_rows (ws)), ==, 2);
  g_assert_true (WAIT (file_count (ln_winstart_get_rows (ws)) == LN_WS_SEARCH_OTHER));
  run_for (300);
  rows = ln_winstart_get_rows (ws);
  titles = ln_winstart_get_titles (ws);
  g_assert_cmpstr (label_text (titles->pdata[titles->len - 1]), ==, "Files");
  {
    g_autoptr (GPtrArray) uris = file_uris (rows);
    guint images = 0;

    g_assert_cmpuint (uris->len, ==, 6);
    /* The recent ones first (in the order they were opened: the same second here), then the home folder's, 2026-anh.png
     * not twice. */
    g_assert_true ((g_str_equal (uris->pdata[0], uri_image) && g_str_equal (uris->pdata[1], other))
                   || (g_str_equal (uris->pdata[0], other) && g_str_equal (uris->pdata[1], uri_image)));
    g_assert_cmpstr (uris->pdata[2], ==, uri_plan);
    g_assert_cmpstr (uris->pdata[3], ==, uri_deep);
    for (guint i = 0; i < uris->len; i++)
      images += g_str_equal (uris->pdata[i], uri_image);
    g_assert_cmpuint (images, ==, 1);
  }
  gtk_button_clicked (GTK_BUTTON (rows->pdata[rows->len - 1]));
  g_assert_nonnull (f->opened);
  g_assert_false (ln_winstart_is_open (ws));
  gtk_recent_manager_purge_items (gtk_recent_manager_get_default (), NULL);
  flush ();
}

int
main (int argc, char **argv)
{
  int status;

  state = g_dir_make_tmp ("ln-files-test-XXXXXX", NULL);
  make_home ();
  /* Before anything asks for it: the menus walk the fixture, not the account's home. */
  g_setenv ("HOME", home, TRUE);
  g_setenv ("XDG_STATE_HOME", state, TRUE);
  g_setenv ("XDG_CONFIG_HOME", state, TRUE);
  g_setenv ("XDG_DATA_HOME", state, TRUE);
  g_setenv ("XDG_CACHE_HOME", state, TRUE);
  g_setenv ("XDG_CONFIG_DIRS", FIXTURES_DIR "/launcher", TRUE);
  g_setenv ("CARAMOS_LN_DATADIR", DATA_DIR, TRUE);
  g_setenv ("CARAMOS_LN_APP_CENTER", FIXTURES_DIR "/launcher/app-center", TRUE);
  g_setenv ("CARAMOS_LN_WALLPAPER", "", TRUE);
  g_setenv ("LANGUAGE", "C", TRUE);
  g_setenv ("NO_AT_BRIDGE", "1", TRUE);
  g_assert_cmpstr (g_get_home_dir (), ==, home);
  g_timeout_add (10, tick, NULL);
  have_display = g_getenv ("DISPLAY") != NULL && gtk_init_check (&argc, &argv);
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/launcher-files/rules", test_rules);
  g_test_add_func ("/launcher-files/walk", test_walk);
  g_test_add_func ("/launcher-files/words", test_words);
  g_test_add_func ("/launcher-files/delay", test_delay);
  g_test_add_func ("/launcher-files/cancel", test_cancel);
  g_test_add_func ("/launcher-files/button", test_button);
  g_test_add_func ("/launcher-files/pace", test_pace);
  g_test_add_func ("/launcher-files/caps", test_caps);
  if (have_display)
    {
      garcon_set_environment ("XFCE");
      ln_style_load ();
#define ADD(path, layout, func) g_test_add ("/launcher-files/" path, Fixture, layout, setup, func, teardown)
      ADD ("window", NULL, test_window);
      ADD ("window-new-query", NULL, test_window_new_query);
      ADD ("pad", "launchpad", test_pad);
      ADD ("winstart", "win11", test_winstart);
      ADD ("choice-kept-window", NULL, test_choice_kept);
      ADD ("choice-kept-pad", "launchpad", test_choice_kept);
      ADD ("choice-kept-winstart", "win11", test_choice_kept);
      ADD ("first-stays-first-window", NULL, test_first_stays_first);
      ADD ("first-stays-first-pad", "launchpad", test_first_stays_first);
      ADD ("first-stays-first-winstart", "win11", test_first_stays_first);
    }
  status = g_test_run ();
  g_free (current_query);
  return status;
}
