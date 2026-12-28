/*
 * CaramOS launcher for the Xfce panel: tests of Launchpad (launchpad-1, ln-pad.c).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The apps are fixtures/launcher/test.menu, as in test-launcher-window.c; nothing is started (a launch hook records
 * the app). The rules need no display; the window does (Xvfb in `make check`): without one those tests are skipped.
 */

#include <garcon/garcon.h>
#include <gdk/gdkkeysyms.h>
#include <glib/gstdio.h>
#include <unistd.h>
#include <utime.h>
#include <gtk/gtk.h>
#include <string.h>

#include "ln-desktop.h"
#include "ln-pad.h"
#include "ln-window.h"
#include "test-app-menu.h"

#ifndef FIXTURES_DIR
#error "the tests Makefile passes -DFIXTURES_DIR"
#endif

static gboolean have_display;
static char *tmp;

/* ---- rules ---- */

static void
test_rules (void)
{
  LnPadGeometry g;

  /* 1366 x 768, 7 x 5: launchpad.js's numbers. */
  ln_pad_geometry (1366, 768, 7, 5, &g);
  g_assert_cmpint (g.cell_width, ==, 148);
  g_assert_cmpint (g.cell_height, ==, 107);
  g_assert_cmpint (g.icon, ==, 66);
  g_assert_cmpint (g.grid_x, ==, 165);
  g_assert_cmpint (g.grid_y, ==, 104);
  g_assert_cmpint (g.search_width, ==, 240);
  g_assert_cmpint (g.search_y, ==, 42);
  g_assert_cmpint (g.dots_y, ==, 695);
  /* 1920 x 1080: icons stop at 96 px; the grid at 1500 px on a wider screen. */
  ln_pad_geometry (1920, 1080, 7, 5, &g);
  g_assert_cmpint (g.cell_width, ==, 208);
  g_assert_cmpint (g.icon, ==, 94);
  ln_pad_geometry (3840, 2160, 5, 3, &g);
  g_assert_cmpint (g.cell_width, ==, 300);
  g_assert_cmpint (g.icon, ==, 96);

  g_assert_cmpfloat (ln_pad_dim_for_lightness (0.0), ==, 0.30);
  g_assert_cmpfloat (ln_pad_dim_for_lightness (0.45), ==, 0.30);
  g_assert_cmpfloat (ln_pad_dim_for_lightness (0.9), ==, 0.55);
  g_assert_cmpfloat (ln_pad_dim_for_lightness (1.0), ==, 0.55);

  g_assert_cmpint (ln_pad_page_count (0, 35), ==, 1);
  g_assert_cmpint (ln_pad_page_count (35, 35), ==, 1);
  g_assert_cmpint (ln_pad_page_count (36, 35), ==, 2);
  g_assert_cmpint (ln_pad_page_count (5, 0), ==, 5);
}

static void
touch (const char *path)
{
  g_autofree char *dir = g_path_get_dirname (path);

  g_assert_cmpint (g_mkdir_with_parents (dir, 0700), ==, 0);
  g_assert_true (g_file_set_contents (path, "x", 1, NULL));
}

/* A set of CaramOS Looks' wallpapers keeps its blurred copies in blur/; any other picture may have <name>-blur.jpg. */
static void
test_blur_path (void)
{
  g_autofree char *set = g_build_filename (tmp, "caramos-wallpapers", NULL);
  g_autofree char *wall = g_build_filename (set, "thuy-mac", "nui.jpg", NULL);
  g_autofree char *own = g_build_filename (set, "blur", "nui.jpg", NULL);
  g_autofree char *other = g_build_filename (tmp, "pictures", "sea.png", NULL);
  g_autofree char *other_blur = g_build_filename (tmp, "pictures", "sea-blur.jpg", NULL);
  g_autofree char *lone = g_build_filename (tmp, "pictures", "lone.png", NULL);
  char *found;

  touch (wall);
  touch (other);
  touch (lone);
  g_assert_null (ln_pad_blur_path (wall));
  touch (own);
  touch (other_blur);
  found = ln_pad_blur_path (wall);
  g_assert_cmpstr (found, ==, own);
  g_free (found);
  found = ln_pad_blur_path (other);
  g_assert_cmpstr (found, ==, other_blur);
  g_free (found);
  g_assert_null (ln_pad_blur_path (lone));
  g_assert_null (ln_pad_blur_path (NULL));
  g_assert_null (ln_pad_blur_path (""));
}

/* The launcher's glass: the copy CaramOS Looks made for the picture (glass-<16 hex of the SHA-256 of its path>.jpg in
 * caramos/look/build/wall of the config folder, blurred a little: owner 20/12, "Mờ vừa"), only when it is not older
 * than the picture; else the blurred copy ln_pad_blur_path finds (Launchpad's, 36 px), so a picture put on the desktop
 * without CaramOS Looks still lies on glass. */
static void
test_glass_path (void)
{
  g_autofree char *wall = g_build_filename (tmp, "glass", "own.png", NULL);
  g_autofree char *sum = g_compute_checksum_for_string (G_CHECKSUM_SHA256, wall, -1);
  g_autofree char *name = g_strdup_printf ("glass-%.16s.jpg", sum);
  g_autofree char *made = g_build_filename (tmp, "caramos", "look", "build", "wall", name, NULL);
  g_autofree char *blur = g_build_filename (tmp, "glass", "own-blur.jpg", NULL);
  struct utimbuf old_time = { 1000000000, 1000000000 }, new_time = { 1000000100, 1000000100 };
  char *found;

  touch (wall);
  g_assert_null (ln_pad_glass_path (wall));
  touch (blur);
  found = ln_pad_glass_path (wall);
  g_assert_cmpstr (found, ==, blur); /* no copy of CaramOS Looks: Launchpad's */
  g_free (found);
  touch (made);
  g_assert_cmpint (g_utime (wall, &new_time), ==, 0);
  g_assert_cmpint (g_utime (made, &old_time), ==, 0);
  found = ln_pad_glass_path (wall);
  g_assert_cmpstr (found, ==, blur); /* older than the picture: made for another one */
  g_free (found);
  g_assert_cmpint (g_utime (made, &new_time), ==, 0);
  found = ln_pad_glass_path (wall);
  g_assert_cmpstr (found, ==, made); /* CaramOS Looks' own, even next to Launchpad's */
  g_free (found);
  g_assert_null (ln_pad_glass_path (NULL));
  g_assert_null (ln_pad_glass_path (""));
}

/* layout, pad-columns (5-9), pad-rows (3-6), pad-background (an absolute path); anything else is the default. */
static void
test_settings (void)
{
  LnSettings s, d;
  GValue v = G_VALUE_INIT;

  ln_settings_init (&s);
  ln_settings_init (&d);
  g_assert_cmpint (s.mode, ==, LN_MODE_PANEL);
  g_assert_cmpuint (s.pad_columns, ==, 7);
  g_assert_cmpuint (s.pad_rows, ==, 5);
  g_assert_cmpstr (s.pad_background, ==, "");

  g_value_init (&v, G_TYPE_STRING);
  g_value_set_string (&v, "launchpad");
  g_assert_true (ln_settings_set (&s, "layout", &v));
  g_assert_cmpint (s.mode, ==, LN_MODE_LAUNCHPAD);
  g_value_set_string (&v, "dock");
  g_assert_true (ln_settings_set (&s, "layout", &v));
  g_assert_cmpint (s.mode, ==, LN_MODE_PANEL);
  g_value_set_string (&v, "/home/a/.config/caramos/look/build/wall/pad.jpg");
  g_assert_true (ln_settings_set (&s, "pad-background", &v));
  g_assert_cmpstr (s.pad_background, ==, "/home/a/.config/caramos/look/build/wall/pad.jpg");
  g_value_set_string (&v, "relative.jpg");
  g_assert_true (ln_settings_set (&s, "pad-background", &v));
  g_assert_cmpstr (s.pad_background, ==, "");
  g_value_set_string (&v, "/a\nb");
  g_assert_false (ln_settings_set (&s, "pad-background", &v));
  g_value_unset (&v);

  g_value_init (&v, G_TYPE_INT);
  g_value_set_int (&v, 9);
  g_assert_true (ln_settings_set (&s, "pad-columns", &v));
  g_assert_cmpuint (s.pad_columns, ==, 9);
  g_value_set_int (&v, 10);
  ln_settings_set (&s, "pad-columns", &v);
  g_assert_cmpuint (s.pad_columns, ==, 7);
  g_value_set_int (&v, 4);
  ln_settings_set (&s, "pad-columns", &v);
  g_assert_cmpuint (s.pad_columns, ==, 7);
  g_value_set_int (&v, 3);
  g_assert_true (ln_settings_set (&s, "pad-rows", &v));
  g_assert_cmpuint (s.pad_rows, ==, 3);
  g_value_set_int (&v, 7);
  ln_settings_set (&s, "pad-rows", &v);
  g_assert_cmpuint (s.pad_rows, ==, 5);
  g_value_unset (&v);
  g_assert_true (ln_settings_equal (&s, &d));
  g_assert_true (ln_settings_set (&s, "pad-rows", NULL) == FALSE);
  {
    gboolean listed[4] = { FALSE };

    for (int i = 0; ln_settings_names[i] != NULL; i++)
      {
        listed[0] |= g_str_equal (ln_settings_names[i], "layout");
        listed[1] |= g_str_equal (ln_settings_names[i], "pad-columns");
        listed[2] |= g_str_equal (ln_settings_names[i], "pad-rows");
        listed[3] |= g_str_equal (ln_settings_names[i], "pad-background");
      }
    g_assert_true (listed[0] && listed[1] && listed[2] && listed[3]);
  }
}

/* ---- the window ---- */

typedef struct
{
  LnWindow *window;
  LnPad *pad;
  LnModel *model;
  char *launched;
  int opened, closed;
} Fixture;

static gboolean
on_launch (const LnApp *app, gpointer data)
{
  Fixture *f = data;

  g_free (f->launched);
  f->launched = g_strdup (app->id);
  return TRUE;
}

static void
on_open_changed (gboolean open, gpointer data)
{
  Fixture *f = data;

  if (open)
    f->opened++;
  else
    f->closed++;
}

static void
flush (void)
{
  while (gtk_events_pending ())
    gtk_main_iteration ();
}

static void
set (Fixture *f, const char *name, const char *text, int number)
{
  LnSettings s = *ln_window_get_settings (f->window);
  GValue value = G_VALUE_INIT;

  if (text != NULL)
    {
      g_value_init (&value, G_TYPE_STRING);
      g_value_set_string (&value, text);
    }
  else
    {
      g_value_init (&value, G_TYPE_UINT);
      g_value_set_uint (&value, (guint) number);
    }
  ln_settings_set (&s, name, &value);
  g_value_unset (&value);
  ln_window_set_settings (f->window, &s);
  flush ();
}

static void
setup (Fixture *f, gconstpointer data)
{
  g_autofree char *path = g_build_filename (FIXTURES_DIR, "launcher", "test.menu", NULL);
  g_autofree char *recent = g_build_filename (g_get_user_state_dir (), "caramos-launcher", "recent", NULL);
  g_autoptr (GError) error = NULL;

  g_remove (recent);
  g_setenv ("CARAMOS_LN_WALLPAPER", "", TRUE);
  f->model = ln_model_load (path, &error);
  g_assert_no_error (error);
  f->window = ln_window_new ();
  f->pad = ln_window_get_pad (f->window);
  ln_window_set_launch_hook (f->window, on_launch, f);
  ln_window_on_open_changed (f->window, on_open_changed, f);
  ln_window_set_model (f->window, f->model);
  set (f, "layout", "launchpad", 0);
}

static void
teardown (Fixture *f, gconstpointer data)
{
  ln_window_free (f->window);
  ln_model_unref (f->model);
  g_free (f->launched);
}

static void
open_it (Fixture *f)
{
  ln_window_show (f->window, NULL, GDK_CURRENT_TIME);
  flush ();
  g_assert_true (ln_window_is_open (f->window));
  g_assert_true (ln_pad_is_open (f->pad));
}

static void
key (Fixture *f, guint keyval, GdkModifierType state)
{
  GtkWidget *widget = ln_pad_get_widget (f->pad);
  GdkEvent *event = gdk_event_new (GDK_KEY_PRESS);

  event->key.window = g_object_ref (gtk_widget_get_window (widget));
  event->key.keyval = keyval;
  event->key.state = state;
  event->key.time = GDK_CURRENT_TIME;
  gdk_event_set_device (event, gdk_seat_get_keyboard (gdk_display_get_default_seat (gtk_widget_get_display (widget))));
  gtk_widget_event (widget, event);
  gdk_event_free (event);
  flush ();
}

static GtkWidget *
item (Fixture *f, guint index)
{
  GPtrArray *items = ln_pad_get_items (f->pad);

  g_assert_cmpuint (index, <, items->len);
  return items->pdata[index];
}

static gboolean
has_class (GtkWidget *widget, const char *name)
{
  return gtk_style_context_has_class (gtk_widget_get_style_context (widget), name);
}

/* Runs the main loop until EXPR holds (FALSE after 5 s). */
#define WAIT(expr) \
  ({ \
    gint64 end_ = g_get_monotonic_time () + 30 * G_USEC_PER_SEC; \
    while (!(expr) && g_get_monotonic_time () < end_) \
      { \
        flush (); \
        g_usleep (5000); \
      } \
    (expr); \
  })

/* layout = launchpad: the Start button opens the full-screen grid, not the bubble: the menu's folders (CaramOS's
 * first) as folders over the whole monitor, its first frame drawn. */
static void
test_open (Fixture *f, gconstpointer data)
{
  GdkRectangle monitor;
  GtkWidget *window = ln_pad_get_widget (f->pad);
  gint64 hidden_at;

  open_it (f);
  g_assert_cmpint (f->opened, ==, 1);
  g_assert_true (gtk_widget_get_visible (window));
  g_assert_false (gtk_widget_get_visible (ln_window_get_widget (f->window)));
  gdk_monitor_get_geometry (gdk_display_get_primary_monitor (gdk_display_get_default ()) != NULL
                              ? gdk_display_get_primary_monitor (gdk_display_get_default ())
                              : gdk_display_get_monitor (gdk_display_get_default (), 0),
                            &monitor);
  g_assert_true (WAIT (gtk_widget_get_allocated_width (window) == monitor.width));
  g_assert_cmpint (gtk_widget_get_allocated_height (window), ==, monitor.height);
  g_assert_true (has_class (window, "caramos-lp"));
  g_assert_cmpuint (ln_pad_get_items (f->pad)->len, ==, f->model->folders->len);
  for (guint i = 0; i < f->model->folders->len; i++)
    {
      LnFolder *folder = g_object_get_data (G_OBJECT (item (f, i)), "ln-folder");

      g_assert_nonnull (folder);
      g_assert_cmpstr (folder->id, ==, ((LnFolder *) f->model->folders->pdata[i])->id);
    }
  g_assert_cmpstr (((LnFolder *) g_object_get_data (G_OBJECT (item (f, 0)), "ln-folder"))->id, ==, LN_CARAMOS_FOLDER);
  g_assert_cmpint (ln_pad_get_pages (f->pad), ==, 1);
  g_assert_true (WAIT (ln_pad_get_open_ms (f->pad) >= 0));
  g_assert_cmpint (ln_pad_get_open_ms (f->pad), <, 30000);
  /* The Start button again closes it. */
  hidden_at = g_get_monotonic_time ();
  ln_window_hide (f->window);
  g_assert_false (ln_window_is_open (f->window));
  g_assert_true (ln_window_closed_just_now (f->window) || g_get_monotonic_time () - hidden_at >= 300 * 1000);
  g_assert_cmpint (f->closed, ==, 1);
  g_assert_true (WAIT (!gtk_widget_get_visible (window)));

  /* layout = panel: the bubble again. */
  set (f, "layout", "panel", 0);
  ln_window_show (f->window, NULL, GDK_CURRENT_TIME);
  flush ();
  g_assert_true (gtk_widget_get_visible (ln_window_get_widget (f->window)));
  g_assert_false (ln_pad_is_open (f->pad));
}

/* A folder opens in the grid under its name; Esc, Backspace or a click on empty space go back; then Esc and a click
 * on empty space close it. */
static void
test_folders (Fixture *f, gconstpointer data)
{
  LnFolder *folder;

  open_it (f);
  folder = g_object_get_data (G_OBJECT (item (f, 0)), "ln-folder");
  gtk_button_clicked (GTK_BUTTON (item (f, 0)));
  g_assert_cmpstr (ln_pad_get_folder (f->pad), ==, folder->name);
  g_assert_cmpuint (ln_pad_get_items (f->pad)->len, ==, folder->apps->len);
  g_assert_true (g_object_get_data (G_OBJECT (item (f, 0)), "ln-app") == folder->apps->pdata[0]);
  key (f, GDK_KEY_Escape, 0);
  g_assert_null (ln_pad_get_folder (f->pad));
  g_assert_true (ln_pad_is_open (f->pad));
  gtk_button_clicked (GTK_BUTTON (item (f, 0)));
  key (f, GDK_KEY_BackSpace, 0);
  g_assert_null (ln_pad_get_folder (f->pad));
  gtk_button_clicked (GTK_BUTTON (item (f, 0)));
  ln_pad_click_empty (f->pad);
  g_assert_null (ln_pad_get_folder (f->pad));
  g_assert_true (ln_pad_is_open (f->pad));
  ln_pad_click_empty (f->pad);
  g_assert_false (ln_pad_is_open (f->pad));

  /* An app of a folder starts and closes it; the next opening shows the folders again. */
  open_it (f);
  gtk_button_clicked (GTK_BUTTON (item (f, 0)));
  gtk_button_clicked (GTK_BUTTON (item (f, 0)));
  g_assert_cmpstr (f->launched, ==, ((LnApp *) folder->apps->pdata[0])->id);
  g_assert_false (ln_window_is_open (f->window));
  open_it (f);
  g_assert_null (ln_pad_get_folder (f->pad));
  g_assert_cmpuint (ln_pad_get_items (f->pad)->len, ==, f->model->folders->len);
  key (f, GDK_KEY_Escape, 0);
  g_assert_false (ln_pad_is_open (f->pad));
}

/* groups = flat: every app by name, settings dialogs aside. A small grid (2 x 2, as only the tests can set) has pages: the wheel turns one
 * page per 350 ms, Page Down and the arrows move on, and the dots follow. */
static void
test_pages (Fixture *f, gconstpointer data)
{
  LnSettings s;
  g_autoptr (GPtrArray) apps = g_ptr_array_new ();
  guint n, settings = 0;
  int pages;

  /* Every app by name but the settings dialogs (the Settings Manager has them). */
  for (guint i = 0; i < f->model->apps->len; i++)
    if (!((LnApp *) f->model->apps->pdata[i])->settings)
      g_ptr_array_add (apps, f->model->apps->pdata[i]);
    else
      settings++;
  g_assert_cmpuint (settings, >, 0);
  n = apps->len;
  pages = (int) ((n + 3) / 4);
  set (f, "groups", "flat", 0);
  open_it (f);
  g_assert_cmpuint (ln_pad_get_items (f->pad)->len, ==, n);
  for (guint i = 0; i < n; i++)
    g_assert_true (g_object_get_data (G_OBJECT (item (f, i)), "ln-app") == apps->pdata[i]);
  g_assert_cmpint (ln_pad_get_pages (f->pad), ==, 1);
  ln_window_hide (f->window);

  s = *ln_window_get_settings (f->window);
  s.pad_columns = 2;
  s.pad_rows = 2;
  ln_window_set_settings (f->window, &s);
  open_it (f);
  g_assert_cmpint (ln_pad_get_pages (f->pad), ==, pages);
  g_assert_cmpint (pages, >=, 3);
  g_assert_cmpint (ln_pad_get_page (f->pad), ==, 0);
  ln_pad_scroll (f->pad, 1);
  g_assert_cmpint (ln_pad_get_page (f->pad), ==, 1);
  ln_pad_scroll (f->pad, 1); /* too soon */
  g_assert_cmpint (ln_pad_get_page (f->pad), ==, 1);
  key (f, GDK_KEY_Page_Down, 0);
  g_assert_cmpint (ln_pad_get_page (f->pad), ==, 2);
  key (f, GDK_KEY_Page_Up, 0);
  g_assert_cmpint (ln_pad_get_page (f->pad), ==, 1);
  /* The first arrow chooses the page's first item; Down goes a row (2) on; past the page, the next page. */
  key (f, GDK_KEY_Right, 0);
  g_assert_cmpint (ln_pad_get_selected (f->pad), ==, 4);
  g_assert_true (has_class (item (f, 4), "selected"));
  key (f, GDK_KEY_Down, 0);
  g_assert_cmpint (ln_pad_get_selected (f->pad), ==, 6);
  key (f, GDK_KEY_Down, 0);
  g_assert_cmpint (ln_pad_get_selected (f->pad), ==, 8);
  g_assert_cmpint (ln_pad_get_page (f->pad), ==, 2);
  g_assert_false (has_class (item (f, 4), "selected"));
  key (f, GDK_KEY_Return, 0);
  g_assert_cmpstr (f->launched, ==, ((LnApp *) apps->pdata[8])->id);
  g_assert_false (ln_pad_is_open (f->pad));
  /* The next opening is back on the first page, nothing chosen. */
  open_it (f);
  g_assert_cmpint (ln_pad_get_page (f->pad), ==, 0);
  g_assert_cmpint (ln_pad_get_selected (f->pad), ==, -1);
}

/* The search looks through every app, from a folder too, and chooses the first; Enter starts it; Esc clears, then
 * closes. Nothing found: no item. */
static void
test_search (Fixture *f, gconstpointer data)
{
  g_autoptr (GPtrArray) expected = ln_model_search (f->model, "calc");

  g_assert_cmpuint (expected->len, >, 0);
  open_it (f);
  gtk_button_clicked (GTK_BUTTON (item (f, 0)));
  g_assert_nonnull (ln_pad_get_folder (f->pad));
  gtk_entry_set_text (GTK_ENTRY (ln_pad_get_entry (f->pad)), "calc");
  ln_pad_flush_search (f->pad);
  g_assert_null (ln_pad_get_folder (f->pad));
  g_assert_cmpuint (ln_pad_get_items (f->pad)->len, ==, expected->len);
  g_assert_cmpint (ln_pad_get_selected (f->pad), ==, 0);
  gtk_entry_set_text (GTK_ENTRY (ln_pad_get_entry (f->pad)), "khongcoappnaonhuvay");
  ln_pad_flush_search (f->pad);
  g_assert_cmpuint (ln_pad_get_items (f->pad)->len, ==, 0);
  key (f, GDK_KEY_Return, 0);
  g_assert_true (ln_pad_is_open (f->pad));
  key (f, GDK_KEY_Escape, 0);
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_pad_get_entry (f->pad))), ==, "");
  g_assert_cmpuint (ln_pad_get_items (f->pad)->len, ==, f->model->folders->len);
  g_assert_true (ln_pad_is_open (f->pad));
  gtk_entry_set_text (GTK_ENTRY (ln_pad_get_entry (f->pad)), "calc");
  ln_pad_flush_search (f->pad);
  key (f, GDK_KEY_Return, 0);
  g_assert_cmpstr (f->launched, ==, ((LnApp *) expected->pdata[0])->id);
  g_assert_false (ln_pad_is_open (f->pad));
  /* Remembered for the bubble's "Mở gần đây". */
  g_assert_true (WAIT (({
    g_autoptr (GPtrArray) now = ln_recent_read ();
    now != NULL && now->len > 0 && g_str_equal (((LnUse *) now->pdata[0])->id, ((LnApp *) expected->pdata[0])->id);
  })));
  /* The next opening starts with an empty box. */
  open_it (f);
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_pad_get_entry (f->pad))), ==, "");
}

static char *
picture (const char *name, guint32 rgb)
{
  char *path = g_build_filename (tmp, name, NULL);
  g_autoptr (GdkPixbuf) pixbuf = gdk_pixbuf_new (GDK_COLORSPACE_RGB, FALSE, 8, 64, 48);

  gdk_pixbuf_fill (pixbuf, rgb << 8 | 0xff);
  g_assert_true (gdk_pixbuf_save (pixbuf, path, g_str_has_suffix (name, ".png") ? "png" : "jpeg", NULL, NULL));
  return path;
}

/* The picture: none, a plain colour under a 30 % dim; the wallpaper's blurred copy, dimmed by its lightness (55 % on
 * white); CaramOS Looks' pad-background, as it is. */
static void
test_background (Fixture *f, gconstpointer data)
{
  g_autofree char *wall = picture ("white.png", 0xffffff);
  g_autofree char *blur = picture ("white-blur.jpg", 0xffffff);
  g_autofree char *looks = picture ("looks.png", 0x204030);
  double dim = 0;

  open_it (f);
  g_assert_null (ln_pad_get_background (f->pad, &dim));
  g_assert_cmpfloat (dim, ==, 0.30);
  ln_window_hide (f->window);

  g_setenv ("CARAMOS_LN_WALLPAPER", wall, TRUE);
  open_it (f);
  g_assert_cmpstr (ln_pad_get_background (f->pad, &dim), ==, blur);
  g_assert_cmpfloat (dim, ==, 0.55);
  ln_window_hide (f->window);

  set (f, "pad-background", looks, 0);
  open_it (f);
  g_assert_cmpstr (ln_pad_get_background (f->pad, &dim), ==, looks);
  g_assert_cmpfloat (dim, ==, 0.0);
  ln_window_hide (f->window);
  /* A picture that is gone: the fallback. */
  g_remove (looks);
  open_it (f);
  g_assert_cmpstr (ln_pad_get_background (f->pad, &dim), ==, blur);
  ln_window_hide (f->window);
  g_remove (wall);
  g_remove (blur);
}

/* A change of its settings while it is open closes it; the next opening has the new grid. */
static void
test_change_while_open (Fixture *f, gconstpointer data)
{
  open_it (f);
  set (f, "pad-columns", NULL, 9);
  g_assert_false (ln_pad_is_open (f->pad));
  open_it (f);
  g_assert_cmpint (ln_pad_get_geometry (f->pad)->columns, ==, 9);
  g_assert_cmpint (ln_pad_get_geometry (f->pad)->rows, ==, 5);
}

static char *ran;

static gboolean
on_command (const char *const *argv, gpointer data)
{
  g_free (ran);
  ran = g_strjoinv (" ", (char **) argv);
  return TRUE;
}

/* A right click (or the Menu key) on an app: its icon on the desktop, offered once, and Mint's program to uninstall it.
 * None on a folder; a press beside the menu and Esc only close the menu. */
static void
test_app_menu (Fixture *f, gconstpointer data)
{
  GtkWidget *frame = gtk_bin_get_child (GTK_BIN (ln_pad_get_widget (f->pad)));
  g_autofree char *want = g_strdup_printf ("mint-remove-application %s", ln_model_lookup (f->model, "calc.desktop")->path);
  g_autofree char *icon = NULL;
  Account a;

  account_init (&a);
  ln_window_set_command_hook (f->window, on_command, f);
  open_it (f);
  mouse (item (f, 0), GDK_BUTTON_SECONDARY, 5);
  g_assert_null (ln_pad_get_menu (f->pad)); /* a folder */
  g_assert_true (ln_pad_is_open (f->pad));

  gtk_entry_set_text (GTK_ENTRY (ln_pad_get_entry (f->pad)), "calc");
  ln_pad_flush_search (f->pad);
  flush ();
  g_assert_cmpstr (((LnApp *) g_object_get_data (G_OBJECT (item (f, 0)), "ln-app"))->id, ==, "calc.desktop");
  mouse (item (f, 0), GDK_BUTTON_SECONDARY, 5);
  check_app_menu (ln_pad_get_menu (f->pad), "Add to the desktop\nUninstall", frame);
  press_beside (item (f, 0), frame);
  g_assert_null (ln_pad_get_menu (f->pad));
  g_assert_null (f->launched);
  g_assert_true (ln_pad_is_open (f->pad));
  mouse (item (f, 0), GDK_BUTTON_SECONDARY, 5);
  key (f, GDK_KEY_Escape, 0);
  g_assert_null (ln_pad_get_menu (f->pad));
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_pad_get_entry (f->pad))), ==, "calc");

  key (f, GDK_KEY_Menu, 0); /* the search chose it */
  gtk_button_clicked (GTK_BUTTON (ln_pad_get_menu (f->pad)->pdata[0]));
  g_assert_null (ln_pad_get_menu (f->pad));
  g_assert_true (ln_pad_is_open (f->pad));
  key (f, GDK_KEY_Menu, 0);
  check_app_menu (ln_pad_get_menu (f->pad), "Uninstall", frame);
  account_take_icon (&a, "calc.desktop");
  gtk_button_clicked (GTK_BUTTON (ln_pad_get_menu (f->pad)->pdata[0]));
  g_assert_cmpstr (ran, ==, want);
  g_assert_false (ln_pad_is_open (f->pad));
  g_clear_pointer (&ran, g_free);

  /* An icon that cannot be written is told, and Launchpad closes, or it would hide the notification: a broken link has
   * taken its name after the menu offered it (as in test-launcher-window). */
  open_it (f);
  gtk_entry_set_text (GTK_ENTRY (ln_pad_get_entry (f->pad)), "calc");
  ln_pad_flush_search (f->pad);
  key (f, GDK_KEY_Menu, 0);
  check_app_menu (ln_pad_get_menu (f->pad), "Add to the desktop\nUninstall", frame);
  icon = ln_desktop_icon (ln_model_lookup (f->model, "calc.desktop")->path);
  g_assert_cmpint (symlink ("/nonexistent/caramos-test", icon), ==, 0);
  gtk_button_clicked (GTK_BUTTON (ln_pad_get_menu (f->pad)->pdata[0]));
  g_assert_nonnull (ran);
  g_assert_cmpstr (ran, ==, "notify-send --icon=dialog-error The icon could not be put on the desktop "
                            "The icon could not be written.");
  g_assert_false (ln_pad_is_open (f->pad));
  g_assert_cmpint (g_unlink (icon), ==, 0);
  g_clear_pointer (&ran, g_free);
  account_clear (&a);
}

/* Lotus holds the word typed until the next key: the first arrow key and the Menu key count, though they also bring the
 * word into the box. */
static void
test_commit (Fixture *f, gconstpointer data)
{
  GtkWidget *entry = ln_pad_get_entry (f->pad);
  Account a;

  account_init (&a);
  open_it (f);
  g_signal_emit_by_name (entry, "preedit-changed", "te");
  ln_pad_flush_search (f->pad);
  flush ();
  g_assert_cmpint (ln_pad_get_selected (f->pad), ==, 0);
  key (f, GDK_KEY_Right, 0);
  commit (entry, "te");
  ln_pad_flush_search (f->pad);
  g_assert_cmpint (ln_pad_get_selected (f->pad), ==, 1);

  g_signal_emit_by_name (entry, "preedit-changed", "m"); /* "tem": another search */
  ln_pad_flush_search (f->pad);
  g_signal_emit_by_name (entry, "preedit-changed", "");
  ln_pad_flush_search (f->pad);
  flush ();
  g_assert_cmpint (ln_pad_get_selected (f->pad), ==, 0);
  g_signal_emit_by_name (entry, "preedit-changed", " ");
  key (f, GDK_KEY_Menu, 0);
  g_assert_nonnull (ln_pad_get_menu (f->pad));
  commit (entry, "te ");
  ln_pad_flush_search (f->pad);
  g_assert_nonnull (ln_pad_get_menu (f->pad));
  account_clear (&a);
}

/* Lotus gives the word to the box and only then takes it out of its preedit: a search in between looks for the word twice
 * and finds nothing, and the key that made Lotus let go comes before the next search (the lost Enter of 1.7.0, 4 of
 * 340). The key waits for the search of what the box holds. */
static void
test_key_waits_for_search (Fixture *f, gconstpointer data)
{
  GtkWidget *entry = ln_pad_get_entry (f->pad);
  g_autoptr (GPtrArray) expected = ln_model_search (f->model, "calc");

  open_it (f);
  g_signal_emit_by_name (entry, "preedit-changed", "calc");
  flush ();
  gtk_entry_set_text (GTK_ENTRY (entry), "calc");
  flush (); /* "calccalc" */
  g_assert_cmpuint (ln_pad_get_items (f->pad)->len, ==, 0);
  g_signal_emit_by_name (entry, "preedit-changed", "");
  key (f, GDK_KEY_Return, 0);
  g_assert_cmpstr (f->launched, ==, ((LnApp *) expected->pdata[0])->id);
  g_assert_false (ln_pad_is_open (f->pad));
}

/* REVIEW: the menu the Menu key opened, used with the keys: Return should not start the app behind it. */
static void
test_review_menu_keys (Fixture *f, gconstpointer data)
{
  Account a;

  account_init (&a);
  open_it (f);
  gtk_entry_set_text (GTK_ENTRY (ln_pad_get_entry (f->pad)), "calc");
  ln_pad_flush_search (f->pad);
  flush ();
  key (f, GDK_KEY_Menu, 0);
  g_assert_nonnull (ln_pad_get_menu (f->pad));
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Return, 0);
  g_test_message ("launched: %s, menu open: %d", f->launched, ln_pad_get_menu (f->pad) != NULL);
  g_assert_null (f->launched);
  account_clear (&a);
}

/* Opened with the Windows key while the pointer rests where a folder comes: the first click counts. */
static void
test_first_click (Fixture *f, gconstpointer data)
{
  open_it (f);
  rest_on (item (f, 0));
  ln_window_hide (f->window);
  wait_a_little (200);
  open_it (f);
  wait_a_little (400);
  g_assert_null (ln_pad_get_folder (f->pad));
  if (!x_click ())
    {
      g_test_skip ("no XTest");
      return;
    }
  g_assert_nonnull (ln_pad_get_folder (f->pad));
}

/* As an input method does it: at the cursor. */
static void
insert (GtkWidget *entry, const char *text)
{
  int position = gtk_editable_get_position (GTK_EDITABLE (entry));

  gtk_editable_insert_text (GTK_EDITABLE (entry), text, -1, &position);
}

/* A right click by mouse while Lotus still holds the word: the box has the word, and the menu stays. */
static void
test_menu_takes_word (Fixture *f, gconstpointer data)
{
  Account a;

  account_init (&a);
  open_it (f);
  g_signal_emit_by_name (ln_pad_get_entry (f->pad), "preedit-changed", "calc");
  ln_pad_flush_search (f->pad);
  flush ();
  mouse (item (f, 0), GDK_BUTTON_SECONDARY, 5);
  g_assert_nonnull (ln_pad_get_menu (f->pad));
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_pad_get_entry (f->pad))), ==, "calc");
  /* Lotus hands the same word over after the reset: it is there once. What is typed next goes in, that word too. */
  insert (ln_pad_get_entry (f->pad), "calc");
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_pad_get_entry (f->pad))), ==, "calc");
  g_assert_nonnull (ln_pad_get_menu (f->pad));
  wait_a_little (400);
  g_assert_nonnull (ln_pad_get_menu (f->pad));
  insert (ln_pad_get_entry (f->pad), "calc");
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_pad_get_entry (f->pad))), ==, "calccalc");
  account_clear (&a);
}

/* Ctrl+A and another word with Lotus: only the new word is looked for, though Lotus still holds it. */
static void
test_selection_replaced (Fixture *f, gconstpointer data)
{
  GtkWidget *entry = ln_pad_get_entry (f->pad);

  open_it (f);
  gtk_entry_set_text (GTK_ENTRY (entry), "zzz");
  ln_pad_flush_search (f->pad);
  gtk_editable_select_region (GTK_EDITABLE (entry), 0, -1);
  g_signal_emit_by_name (entry, "preedit-changed", "calc");
  ln_pad_flush_search (f->pad);
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (entry)), ==, "");
  g_assert_nonnull (item (f, 0));
  /* An empty preedit, which comes when a word was handed over, takes nothing away. */
  gtk_entry_set_text (GTK_ENTRY (entry), "calc");
  gtk_editable_select_region (GTK_EDITABLE (entry), 0, -1);
  g_signal_emit_by_name (entry, "preedit-changed", "");
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (entry)), ==, "calc");
}

/* The reason of the notice is ours, never GLib's English text with a path in it. */
static void
test_reason (void)
{
  const struct { int code; const char *text; } reasons[] = {
    { G_IO_ERROR_NO_SPACE, "The drive is full." },
    { G_IO_ERROR_PERMISSION_DENIED, "Your Desktop folder does not allow new files." },
    { G_IO_ERROR_READ_ONLY, "Your Desktop folder does not allow new files." },
    { G_IO_ERROR_EXISTS, "The icon could not be written." },
  };

  for (guint i = 0; i < G_N_ELEMENTS (reasons); i++)
    {
      g_autoptr (GError) error = g_error_new (G_IO_ERROR, reasons[i].code, "Error opening file “/home/an/x”");

      g_assert_cmpstr (ln_desktop_failed_reason (error), ==, reasons[i].text);
    }
}

int
main (int argc, char **argv)
{
  g_autofree char *state = g_dir_make_tmp ("ln-pad-test-XXXXXX", NULL);
  int status;

  tmp = state;
  g_setenv ("XDG_STATE_HOME", state, TRUE);
  g_setenv ("XDG_CONFIG_HOME", state, TRUE);
  g_setenv ("XDG_DATA_HOME", state, TRUE);
  g_setenv ("XDG_CONFIG_DIRS", FIXTURES_DIR "/launcher", TRUE);
  g_setenv ("CARAMOS_LN_DATADIR", DATA_DIR, TRUE);
  g_setenv ("CARAMOS_LN_WALLPAPER", "", TRUE);
  g_setenv ("LANGUAGE", "C", TRUE);
  g_setenv ("NO_AT_BRIDGE", "1", TRUE);
  have_display = g_getenv ("DISPLAY") != NULL && gtk_init_check (&argc, &argv);
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/launcher-pad/reason", test_reason);
  g_test_add_func ("/launcher-pad/rules", test_rules);
  g_test_add_func ("/launcher-pad/blur-path", test_blur_path);
  g_test_add_func ("/launcher-pad/glass-path", test_glass_path);
  g_test_add_func ("/launcher-pad/settings", test_settings);
  if (have_display)
    {
      garcon_set_environment ("XFCE");
      ln_style_load ();
#define ADD(path, func) g_test_add ("/launcher-pad/" path, Fixture, NULL, setup, func, teardown)
      ADD ("open", test_open);
      ADD ("folders", test_folders);
      ADD ("pages", test_pages);
      ADD ("search", test_search);
      ADD ("background", test_background);
      ADD ("change-while-open", test_change_while_open);
      ADD ("app-menu", test_app_menu);
      ADD ("commit", test_commit);
      ADD ("key-waits-for-search", test_key_waits_for_search);
      ADD ("review-menu-keys", test_review_menu_keys);
      ADD ("first-click", test_first_click);
      ADD ("menu-takes-word", test_menu_takes_word);
      ADD ("selection-replaced", test_selection_replaced);
    }
  status = g_test_run ();
  return status;
}
