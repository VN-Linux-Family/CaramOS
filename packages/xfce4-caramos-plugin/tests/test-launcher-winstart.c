/*
 * CaramOS launcher for the Xfce panel: tests of the Windows 11 Start (launcher-5, ln-winstart.c).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The apps are fixtures/launcher/test.menu, as in test-launcher-pad.c; nothing is started (a launch hook records the
 * app, a command hook the power menu's command, a URI hook the file). The rules need no display; the menu does (Xvfb
 * in `make check`): without one those tests are skipped.
 */

#include <garcon/garcon.h>
#include <gdk/gdkkeysyms.h>
#include <glib/gstdio.h>
#include <gtk/gtk.h>
#include <string.h>
#include <unistd.h>

#include "ln-desktop.h"
#include "ln-window.h"
#include "test-app-menu.h"
#include "ln-winstart.h"

#ifndef FIXTURES_DIR
#error "the tests Makefile passes -DFIXTURES_DIR"
#endif

static gboolean have_display;
static char *tmp;

static LnModel *
load_model (void)
{
  g_autofree char *path = g_build_filename (FIXTURES_DIR, "launcher", "test.menu", NULL);
  g_autoptr (GError) error = NULL;
  LnModel *model = ln_model_load (path, &error);

  g_assert_no_error (error);
  return model;
}

/* ---- rules ---- */

static void
test_height (void)
{
  /* 1280 x 800 with a 48 px bar: 720, as winstart.js (800 - 48 - 24 = 728). */
  g_assert_cmpint (ln_winstart_height (800, 48, 0), ==, 720);
  /* 1366 x 768: what is left. */
  g_assert_cmpint (ln_winstart_height (768, 48, 0), ==, 696);
  /* Fewer rows: the first view's height and 24 px under it, never above the full height. */
  g_assert_cmpint (ln_winstart_height (800, 48, 300), ==, 324);
  g_assert_cmpint (ln_winstart_height (800, 48, 900), ==, 720);
}

static void
test_pins (void)
{
  g_autoptr (LnModel) model = load_model ();
  g_auto (GStrv) builtin = ln_winstart_pins (model, NULL, 18);
  g_auto (GStrv) own = ln_winstart_pins (model, "thunar.desktop|nemo.desktop,missing.desktop,firefox.desktop,"
                                                "nemo.desktop|thunar.desktop", 18);
  g_auto (GStrv) few = ln_winstart_pins (model, "", 2);
  g_auto (GStrv) none = ln_winstart_pins (NULL, NULL, 18);

  /* Windows 11's pins with CaramOS's apps, in its order: the fixtures have the browser, Nemo (before Thunar), the
   * App Center and Xfce's settings for Cinnamon's. */
  g_assert_cmpstrv (builtin, ((const char *const[]) { "firefox.desktop", "nemo.desktop", "caramos-app-center.desktop",
                                                      "xfce-settings-manager.desktop", NULL }));
  /* An entry's first app the menu has; a missing one skipped; one already pinned not twice. */
  g_assert_cmpstrv (own, ((const char *const[]) { "thunar.desktop", "firefox.desktop", "nemo.desktop", NULL }));
  g_assert_cmpstrv (few, ((const char *const[]) { "firefox.desktop", "nemo.desktop", NULL }));
  g_assert_cmpstrv (none, ((const char *const[]) { NULL }));
}

static void
test_ago (void)
{
  g_autoptr (GDateTime) now = g_date_time_new_local (2026, 12, 20, 15, 0, 0);
  gint64 t = g_date_time_to_unix (now);
  struct
  {
    int y, mo, d, h, mi;
    const char *text;
  } cases[] = {
    { 2026, 12, 20, 13, 0, "2 h ago" },
    { 2026, 12, 19, 15, 20, "Yesterday at 15:20" },
    { 2026, 12, 3, 9, 0, "3 Dec" },
    { 2025, 12, 3, 9, 0, "3 Dec 2025" },
  };
  char *text;

  text = ln_winstart_ago (t - 30, t);
  g_assert_cmpstr (text, ==, "Just now");
  g_free (text);
  text = ln_winstart_ago (t - 300, t);
  g_assert_cmpstr (text, ==, "5 min ago");
  g_free (text);
  for (guint i = 0; i < G_N_ELEMENTS (cases); i++)
    {
      g_autoptr (GDateTime) then = g_date_time_new_local (cases[i].y, cases[i].mo, cases[i].d, cases[i].h, cases[i].mi, 0);

      text = ln_winstart_ago (g_date_time_to_unix (then), t);
      g_assert_cmpstr (text, ==, cases[i].text);
      g_free (text);
    }
}

/* 7 px a character. */
static int
seven (const char *text, gpointer data)
{
  return (int) g_utf8_strlen (text, -1) * 7;
}

static void
test_break (void)
{
  struct
  {
    const char *name, *first, *second;
  } cases[] = {
    { "Lịch", "Lịch", "" },
    /* The most even break that fits both lines (77 + 77 in 86). */
    { "Trình duyệt web Firefox", "Trình duyệt", "web Firefox" },
    { "Cài đặt Hệ thống", "Cài đặt", "Hệ thống" },
    /* No break fits both: the first line full, the rest ellipsized on the second. */
    { "Trung tâm cập nhật CaramOS", "Trung tâm", "cập nhật CaramOS" },
    /* One long word: the first line, ellipsized. */
    { "Supercalifragilistic", "Supercalifragilistic", "" },
    { "", "", "" },
  };

  for (guint i = 0; i < G_N_ELEMENTS (cases); i++)
    {
      g_autofree char *a = NULL, *b = NULL;

      ln_winstart_break (cases[i].name, 86, seven, NULL, &a, &b);
      g_assert_cmpstr (a, ==, cases[i].first);
      g_assert_cmpstr (b, ==, cases[i].second);
    }
}

/* layout = win11; pin-rows 1-3, recommended 0, 2, 4 or 6, pins (ids, commas and bars): anything else the default. */
static void
test_settings (void)
{
  LnSettings s, d;
  GValue v = G_VALUE_INIT;

  ln_settings_init (&s);
  ln_settings_init (&d);
  g_assert_cmpuint (s.pin_rows, ==, 3);
  g_assert_cmpuint (s.recommended, ==, 6);
  g_assert_cmpstr (s.pins, ==, "");

  g_value_init (&v, G_TYPE_STRING);
  g_value_set_string (&v, "win11");
  g_assert_true (ln_settings_set (&s, "layout", &v));
  g_assert_cmpint (s.mode, ==, LN_MODE_WIN11);
  g_value_set_string (&v, "firefox.desktop,nemo.desktop|thunar.desktop,org.x.editor.desktop");
  g_assert_true (ln_settings_set (&s, "pins", &v));
  g_assert_cmpstr (s.pins, ==, "firefox.desktop,nemo.desktop|thunar.desktop,org.x.editor.desktop");
  g_value_set_string (&v, "firefox.desktop; rm -rf");
  g_assert_true (ln_settings_set (&s, "pins", &v));
  g_assert_cmpstr (s.pins, ==, "");
  g_value_set_string (&v, "panel");
  ln_settings_set (&s, "layout", &v);
  g_value_unset (&v);

  g_value_init (&v, G_TYPE_INT);
  g_value_set_int (&v, 1);
  g_assert_true (ln_settings_set (&s, "pin-rows", &v));
  g_assert_cmpuint (s.pin_rows, ==, 1);
  g_value_set_int (&v, 4);
  ln_settings_set (&s, "pin-rows", &v);
  g_assert_cmpuint (s.pin_rows, ==, 3);
  g_value_set_int (&v, 0);
  ln_settings_set (&s, "pin-rows", &v);
  g_assert_cmpuint (s.pin_rows, ==, 3);
  g_value_set_int (&v, 0);
  g_assert_true (ln_settings_set (&s, "recommended", &v));
  g_assert_cmpuint (s.recommended, ==, 0);
  g_value_set_int (&v, 3);
  ln_settings_set (&s, "recommended", &v);
  g_assert_cmpuint (s.recommended, ==, 6);
  g_value_unset (&v);
  g_assert_true (ln_settings_equal (&s, &d));
  {
    gboolean listed[3] = { FALSE };

    for (int i = 0; ln_settings_names[i] != NULL; i++)
      {
        listed[0] |= g_str_equal (ln_settings_names[i], "pin-rows");
        listed[1] |= g_str_equal (ln_settings_names[i], "recommended");
        listed[2] |= g_str_equal (ln_settings_names[i], "pins");
      }
    g_assert_true (listed[0] && listed[1] && listed[2]);
  }
}

/* ---- the menu ---- */

typedef struct
{
  LnWindow *window;
  LnWinStart *ws;
  LnModel *model;
  char *launched;
  char *command;
  char *uri;
} Fixture;

static gboolean
on_launch (const LnApp *app, gpointer data)
{
  Fixture *f = data;

  g_free (f->launched);
  f->launched = g_strdup (app->id);
  return TRUE;
}

static gboolean
on_command (const char *const *argv, gpointer data)
{
  Fixture *f = data;

  g_free (f->command);
  f->command = g_strjoinv (" ", (char **) argv);
  return TRUE;
}

static gboolean
on_uri (const char *uri, gpointer data)
{
  Fixture *f = data;

  g_free (f->uri);
  f->uri = g_strdup (uri);
  return TRUE;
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
forget_files (void)
{
  gtk_recent_manager_purge_items (gtk_recent_manager_get_default (), NULL);
  flush ();
}

static void
setup (Fixture *f, gconstpointer data)
{
  forget_files ();
  f->model = load_model ();
  f->window = ln_window_new ();
  f->ws = ln_window_get_winstart (f->window);
  ln_window_set_launch_hook (f->window, on_launch, f);
  ln_window_set_command_hook (f->window, on_command, f);
  ln_winstart_set_uri_hook (f->ws, on_uri, f);
  ln_window_set_model (f->window, f->model);
  set (f, "layout", "win11", 0);
}

static void
teardown (Fixture *f, gconstpointer data)
{
  ln_window_free (f->window);
  ln_model_unref (f->model);
  g_free (f->launched);
  g_free (f->command);
  g_free (f->uri);
}

static void
open_it_on (Fixture *f, const GdkRectangle *bar)
{
  ln_window_show (f->window, bar, GDK_CURRENT_TIME);
  flush ();
  g_assert_true (ln_window_is_open (f->window));
  g_assert_true (ln_winstart_is_open (f->ws));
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
  g_assert_true (ln_winstart_is_open (f->ws));
}

static gboolean
has_class (GtkWidget *widget, const char *name)
{
  return gtk_style_context_has_class (gtk_widget_get_style_context (widget), name);
}

static const char *
label_text (GtkWidget *widget)
{
  return gtk_label_get_text (GTK_LABEL (widget));
}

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

/* layout = win11: the Start button opens the Windows 11 Start, not the bubble: 640 px wide, 720 high over a 48 px bar
 * on 800 px and less elsewhere, in the middle; "Pinned" with the pinned apps, "Recommended" saying it is empty. */
static void
test_open (Fixture *f, gconstpointer data)
{
  GtkWidget *window = ln_winstart_get_widget (f->ws), *card = ln_winstart_get_card (f->ws);
  GPtrArray *rows;
  gint64 hidden_at;

  open_it (f);
  g_assert_true (gtk_widget_get_visible (window));
  g_assert_false (gtk_widget_get_visible (ln_window_get_widget (f->window)));
  g_assert_true (has_class (window, "caramos-ws-window"));
  g_assert_false (has_class (window, "caramos-ln-window")); /* launcher.css's plain buttons are not its */
  g_assert_true (has_class (card, "caramos-ws"));
  g_assert_true (WAIT (gtk_widget_get_allocated_width (card) == LN_WS_WIDTH));
  g_assert_cmpstr (ln_winstart_get_view (f->ws), ==, "home");
  rows = ln_winstart_get_rows (f->ws);
  g_assert_cmpuint (rows->len, ==, 4);
  g_assert_cmpstr (((LnApp *) g_object_get_data (G_OBJECT (rows->pdata[0]), "ln-app"))->id, ==, "firefox.desktop");
  for (guint i = 0; i < rows->len; i++)
    {
      g_assert_true (has_class (rows->pdata[i], "caramos-ws-tile"));
      g_assert_cmpint (gtk_widget_get_allocated_width (rows->pdata[i]), ==, LN_WS_CELL_W);
    }
  g_assert_cmpuint (ln_winstart_get_recs (f->ws)->len, ==, 0);
  g_assert_nonnull (ln_winstart_get_header_button (f->ws, 1)); /* "More >" */
  /* The Start button again closes it. */
  hidden_at = g_get_monotonic_time ();
  ln_window_hide (f->window);
  g_assert_false (ln_window_is_open (f->window));
  g_assert_true (ln_window_closed_just_now (f->window) || g_get_monotonic_time () - hidden_at >= 300 * 1000);
  g_assert_true (WAIT (!gtk_widget_get_visible (window)));

  /* layout = panel: the bubble again. */
  set (f, "layout", "panel", 0);
  ln_window_show (f->window, NULL, GDK_CURRENT_TIME);
  flush ();
  g_assert_true (gtk_widget_get_visible (ln_window_get_widget (f->window)));
  g_assert_false (ln_winstart_is_open (f->ws));
}

/* Where the card's bottom edge is on the screen now (the rise moves it while it opens). */
static int
card_bottom (Fixture *f)
{
  GtkWidget *card = ln_winstart_get_card (f->ws), *window = ln_winstart_get_widget (f->ws);
  int x = 0, y = 0, card_y = 0;

  gtk_window_get_position (GTK_WINDOW (window), &x, &y);
  g_assert_true (gtk_widget_translate_coordinates (card, window, 0, 0, NULL, &card_y));
  return y + card_y + gtk_widget_get_allocated_height (card);
}

/* A panel at the left (its mode not horizontal), as tall as the screen: the menu is its full height above the bottom
 * of the work area, on the screen. A horizontal panel narrower than it is thick (a short one with one button,
 * test_narrow_bar) is still the bar the menu sits above. */
static void
test_side_bar (Fixture *f, gconstpointer data)
{
  GtkWidget *card = ln_winstart_get_card (f->ws), *window = ln_winstart_get_widget (f->ws);
  GdkMonitor *monitor = gdk_display_get_primary_monitor (gdk_display_get_default ());
  GdkRectangle geometry, area, bar;
  int x = 0, y = 0, card_y = 0, below, full;

  if (monitor == NULL)
    monitor = gdk_display_get_monitor (gdk_display_get_default (), 0);
  gdk_monitor_get_geometry (monitor, &geometry);
  gdk_monitor_get_workarea (monitor, &area);
  below = geometry.y + geometry.height - MIN (area.y + area.height, geometry.y + geometry.height);
  full = ln_winstart_height (geometry.height, below, 0);
  bar = (GdkRectangle) { geometry.x, geometry.y, 48, geometry.height };
  ln_window_set_side_bar (f->window, TRUE);
  ln_window_show (f->window, &bar, GDK_CURRENT_TIME);
  flush ();
  g_assert_true (ln_winstart_is_open (f->ws));
  g_assert_true (WAIT (gtk_widget_get_allocated_height (card) == full));
  g_assert_cmpint (full, >, 1);
  gtk_window_get_position (GTK_WINDOW (window), &x, &y);
  g_assert_true (gtk_widget_translate_coordinates (card, window, 0, 0, NULL, &card_y));
  g_assert_cmpint (y + card_y, >=, geometry.y);
  g_assert_true (WAIT (card_bottom (f) == geometry.y + geometry.height - below - LN_WS_GAP));
}

static void
test_narrow_bar (Fixture *f, gconstpointer data)
{
  GtkWidget *card = ln_winstart_get_card (f->ws);
  GdkMonitor *monitor = gdk_display_get_primary_monitor (gdk_display_get_default ());
  GdkRectangle geometry, bar;

  if (monitor == NULL)
    monitor = gdk_display_get_monitor (gdk_display_get_default (), 0);
  gdk_monitor_get_geometry (monitor, &geometry);
  /* At the bottom, 40 px wide and 48 thick: above it, not over it. */
  bar = (GdkRectangle) { geometry.x, geometry.y + geometry.height - 48, 40, 48 };
  open_it_on (f, &bar);
  g_assert_true (WAIT (gtk_widget_get_allocated_height (card) == ln_winstart_height (geometry.height, 48, 0)));
  g_assert_true (WAIT (card_bottom (f) == bar.y - LN_WS_GAP));
}

/* A short screen (1024 x 600 and a 48 px bar) with 2 rows of pins and 6 files: the menu no taller than what is left,
 * its home scrolls. */
static void
test_short_screen (Fixture *f, gconstpointer data)
{
  GtkWidget *card = ln_winstart_get_card (f->ws), *window = ln_winstart_get_widget (f->ws);
  GdkRectangle monitor = { 0, 0, 1024, 600 }, bar = { 0, 552, 1024, 48 };
  GtkRecentData recent = { NULL, NULL, (char *) "text/plain", (char *) "test", (char *) "test %u", NULL, FALSE };
  g_autoptr (GPtrArray) paths = g_ptr_array_new_with_free_func (g_free);
  int full = ln_winstart_height (600, 48, 0);

  for (int i = 0; i < 6; i++)
    {
      char *path = g_strdup_printf ("%s/tep-%d.txt", tmp, i);
      g_autofree char *uri = g_filename_to_uri (path, NULL, NULL);

      g_assert_true (g_file_set_contents (path, "x", 1, NULL));
      g_assert_true (gtk_recent_manager_add_full (gtk_recent_manager_get_default (), uri, &recent));
      g_ptr_array_add (paths, path);
    }
  flush ();
  set (f, "pins", "firefox.desktop,nemo.desktop,thunar.desktop,caramos-app-center.desktop,"
                  "xfce-settings-manager.desktop,appearance.desktop,calc.desktop,editor.desktop", 0);
  ln_winstart_show (f->ws, &monitor, &bar, FALSE, GDK_CURRENT_TIME);
  flush ();
  g_assert_true (ln_winstart_is_open (f->ws));
  g_assert_true (WAIT (gtk_widget_get_allocated_height (card) > 1));
  g_assert_cmpuint (ln_winstart_get_recs (f->ws)->len, ==, 6);
  g_assert_cmpint (gtk_widget_get_allocated_height (card), <=, full);
  g_assert_cmpint (gtk_widget_get_allocated_height (window), <=,
                   full + LN_WS_SHADOW_TOP + LN_WS_SHADOW_BOTTOM);
  ln_winstart_hide (f->ws);
  flush ();
  forget_files ();
  for (guint i = 0; i < paths->len; i++)
    g_remove (paths->pdata[i]);
}

/* Down through "All" on a short screen: each row chosen is scrolled fully into sight (each scroll after the first fell
 * short by the scroll before it, so rows ended under the edge). */
static void
test_scroll_keys (Fixture *f, gconstpointer data)
{
  GtkWidget *card = ln_winstart_get_card (f->ws);
  GdkRectangle monitor = { 0, 0, 1024, 400 }, bar = { 0, 352, 1024, 48 };
  GtkAdjustment *adj = NULL;
  guint n;

  ln_winstart_show (f->ws, &monitor, &bar, FALSE, GDK_CURRENT_TIME);
  flush ();
  g_assert_true (WAIT (gtk_widget_get_allocated_height (card) > 1));
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_header_button (f->ws, 0)));
  flush ();
  g_assert_cmpstr (ln_winstart_get_view (f->ws), ==, "all");
  n = ln_winstart_get_rows (f->ws)->len;
  /* The rows of "All" are new: wait until GTK has laid them out (one run in ten looked at the first row while it was
   * still 1 px tall at y = -1, and found it 2 px above the list, 21/12). */
  g_assert_cmpuint (n, >, 0);
  g_assert_true (WAIT (gtk_widget_get_allocated_height (ln_winstart_get_rows (f->ws)->pdata[0]) > 1));
  for (guint i = 0; i < n; i++)
    {
      GtkWidget *row, *scroll;
      int y = 0;

      ln_winstart_key (f->ws, GDK_KEY_Down, 0);
      flush ();
      g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, (int) i);
      row = ln_winstart_get_rows (f->ws)->pdata[i];
      scroll = gtk_widget_get_ancestor (row, GTK_TYPE_SCROLLED_WINDOW);
      adj = gtk_scrolled_window_get_vadjustment (GTK_SCROLLED_WINDOW (scroll));
      g_assert_true (gtk_widget_translate_coordinates (row, scroll, 0, 0, NULL, &y));
      g_assert_cmpint (y, >=, 0);
      g_assert_cmpint (y + gtk_widget_get_allocated_height (row), <=, gtk_widget_get_allocated_height (scroll));
    }
  /* It did scroll, by more than a page: the test went through a list longer than two pages. */
  g_assert_nonnull (adj);
  g_assert_cmpfloat (gtk_adjustment_get_upper (adj), >, 2 * gtk_adjustment_get_page_size (adj));
  g_assert_cmpfloat (gtk_adjustment_get_value (adj), >, gtk_adjustment_get_page_size (adj));
  ln_winstart_hide (f->ws);
  flush ();
}

/* pin-rows and recommended: fewer pins; no "Recommended" at 0, and the menu only as tall as what it shows. */
static void
test_rows (Fixture *f, gconstpointer data)
{
  GtkWidget *card = ln_winstart_get_card (f->ws);

  set (f, "pins", "firefox.desktop,nemo.desktop,thunar.desktop,caramos-app-center.desktop,"
                  "xfce-settings-manager.desktop,appearance.desktop,calc.desktop,editor.desktop", 0);
  set (f, "pin-rows", NULL, 1);
  open_it (f);
  g_assert_cmpuint (ln_winstart_get_rows (f->ws)->len, ==, 6);
  ln_window_hide (f->window);
  flush ();
  set (f, "pin-rows", NULL, 3);
  set (f, "recommended", NULL, 0);
  open_it (f);
  g_assert_cmpuint (ln_winstart_get_rows (f->ws)->len, >, 6);
  g_assert_null (ln_winstart_get_header_button (f->ws, 1));
  g_assert_true (WAIT (gtk_widget_get_allocated_height (card) > 1));
  g_assert_cmpint (gtk_widget_get_allocated_height (card), <, 600);
  /* Tall enough for all of it: the last pin is in the menu, not under its edge in the scrolled box. */
  {
    GPtrArray *rows = ln_winstart_get_rows (f->ws);
    GtkWidget *last = rows->pdata[rows->len - 1];
    int y = 0;

    g_assert_true (gtk_widget_translate_coordinates (last, card, 0, 0, NULL, &y));
    g_assert_cmpint (y + gtk_widget_get_allocated_height (last), <=, gtk_widget_get_allocated_height (card));
  }
}

/* "All >": every app under its group's title, CaramOS's first; Esc goes home, then closes. */
static void
test_all (Fixture *f, gconstpointer data)
{
  GPtrArray *titles;
  guint apps = 0;

  open_it (f);
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_header_button (f->ws, 0)));
  g_assert_cmpstr (ln_winstart_get_view (f->ws), ==, "all");
  titles = ln_winstart_get_titles (f->ws);
  g_assert_cmpuint (titles->len, ==, f->model->folders->len);
  for (guint i = 0; i < titles->len; i++)
    {
      LnFolder *folder = f->model->folders->pdata[i];

      g_assert_cmpstr (label_text (titles->pdata[i]), ==, folder->name);
      apps += folder->apps->len;
    }
  g_assert_cmpuint (ln_winstart_get_rows (f->ws)->len, ==, apps);
  g_assert_true (ln_winstart_key (f->ws, GDK_KEY_Escape, 0));
  g_assert_cmpstr (ln_winstart_get_view (f->ws), ==, "home");
  ln_winstart_key (f->ws, GDK_KEY_Escape, 0);
  g_assert_false (ln_winstart_is_open (f->ws));
}

/* Typing searches: apps under "Apps", Enter opens the first; nothing found says so. */
static void
test_search (Fixture *f, gconstpointer data)
{
  GPtrArray *rows;

  open_it (f);
  gtk_entry_set_text (GTK_ENTRY (ln_winstart_get_entry (f->ws)), "firef");
  ln_winstart_flush_search (f->ws);
  g_assert_cmpstr (ln_winstart_get_view (f->ws), ==, "search");
  g_assert_cmpstr (label_text (ln_winstart_get_titles (f->ws)->pdata[0]), ==, "Apps");
  rows = ln_winstart_get_rows (f->ws);
  g_assert_cmpuint (rows->len, >=, 1);
  g_assert_cmpstr (((LnApp *) g_object_get_data (G_OBJECT (rows->pdata[0]), "ln-app"))->id, ==, "firefox.desktop");
  g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, 0);
  g_assert_true (has_class (rows->pdata[0], "selected"));
  ln_winstart_key (f->ws, GDK_KEY_Return, 0);
  g_assert_cmpstr (f->launched, ==, "firefox.desktop");
  g_assert_false (ln_winstart_is_open (f->ws));

  open_it (f);
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_winstart_get_entry (f->ws))), ==, "");
  gtk_entry_set_text (GTK_ENTRY (ln_winstart_get_entry (f->ws)), "zzzqqq");
  ln_winstart_flush_search (f->ws);
  g_assert_cmpuint (ln_winstart_get_rows (f->ws)->len, ==, 0);
  /* Esc empties the box first, and home is back. */
  ln_winstart_key (f->ws, GDK_KEY_Escape, 0);
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_winstart_get_entry (f->ws))), ==, "");
  g_assert_cmpstr (ln_winstart_get_view (f->ws), ==, "home");
  g_assert_true (ln_winstart_is_open (f->ws));
}

/* The group of the first row, and that row: Enter opens it. */
static void
test_search_settings_first (Fixture *f, gconstpointer data)
{
  LnApp *editor = ln_model_lookup (f->model, "editor.desktop");

  /* "giao diện" among the words of an app, for this test only. */
  g_free (editor->hay);
  editor->hay = g_strdup ("trinh soan thao giao dien");
  open_it (f);
  gtk_entry_set_text (GTK_ENTRY (ln_winstart_get_entry (f->ws)), "giao diện");
  ln_winstart_flush_search (f->ws);
  g_assert_cmpuint (ln_winstart_get_rows (f->ws)->len, >=, 2);
  g_assert_cmpstr (label_text (ln_winstart_get_titles (f->ws)->pdata[0]), ==, "Settings");
  ln_winstart_key (f->ws, GDK_KEY_Return, 0);
  g_assert_cmpstr (f->launched, ==, "appearance.desktop");

  /* No name fits: the apps first, as before. */
  open_it (f);
  gtk_entry_set_text (GTK_ENTRY (ln_winstart_get_entry (f->ws)), "dien");
  ln_winstart_flush_search (f->ws);
  g_assert_cmpstr (label_text (ln_winstart_get_titles (f->ws)->pdata[0]), ==, "Apps");
}

/* Arrows move through the pinned tiles: right one, down a row of 6 (none when there is no tile there); with nothing
 * chosen, Down picks the first tile and Up the last. */
static void
test_keys (Fixture *f, gconstpointer data)
{
  open_it (f);
  ln_winstart_key (f->ws, GDK_KEY_Down, 0);
  g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, 0);
  ln_window_hide (f->window);
  flush ();
  open_it (f);
  ln_winstart_key (f->ws, GDK_KEY_Up, 0);
  g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, (int) ln_winstart_get_rows (f->ws)->len - 1);
  ln_window_hide (f->window);
  flush ();
  open_it (f);
  ln_winstart_key (f->ws, GDK_KEY_Right, 0);
  g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, 0);
  ln_winstart_key (f->ws, GDK_KEY_Right, 0);
  g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, 1);
  ln_winstart_key (f->ws, GDK_KEY_Down, 0);
  g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, 1);
  ln_winstart_key (f->ws, GDK_KEY_Return, 0);
  g_assert_cmpstr (f->launched, ==, "nemo.desktop");
  /* Super alone (Alt+F1 from caramos-super-key) closes it. */
  open_it (f);
  g_assert_true (ln_winstart_key (f->ws, GDK_KEY_F1, GDK_MOD1_MASK));
  g_assert_false (ln_winstart_is_open (f->ws));
}

/* The recent files: under "Recommended" with when, opened on a click; "More >" lists them; one deleted since is not
 * there. */
static void
test_recommended (Fixture *f, gconstpointer data)
{
  g_autofree char *path = g_build_filename (tmp, "Báo cáo.txt", NULL);
  g_autofree char *uri = g_filename_to_uri (path, NULL, NULL);
  g_autofree char *gone_path = g_build_filename (tmp, "Đã xóa.txt", NULL);
  g_autofree char *gone_uri = g_filename_to_uri (gone_path, NULL, NULL);
  GtkRecentData recent = { NULL, NULL, (char *) "text/plain", (char *) "test", (char *) "test %u", NULL, FALSE };
  GPtrArray *recs;

  g_assert_true (g_file_set_contents (path, "x", 1, NULL));
  g_assert_true (gtk_recent_manager_add_full (gtk_recent_manager_get_default (), uri, &recent));
  g_assert_true (gtk_recent_manager_add_full (gtk_recent_manager_get_default (), gone_uri, &recent));
  g_assert_true (gtk_recent_manager_has_item (gtk_recent_manager_get_default (), uri));
  open_it (f);
  recs = ln_winstart_get_recs (f->ws);
  g_assert_cmpuint (recs->len, ==, 1);
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_header_button (f->ws, 1)));
  g_assert_cmpstr (ln_winstart_get_view (f->ws), ==, "more");
  g_assert_cmpuint (ln_winstart_get_rows (f->ws)->len, ==, 1);
  ln_winstart_key (f->ws, GDK_KEY_Escape, 0);
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_recs (f->ws)->pdata[0]));
  g_assert_cmpstr (f->uri, ==, uri);
  g_assert_false (ln_winstart_is_open (f->ws));
  /* Enter on a file under "More" without the slide: closing destroys the row at once, the file still opens (its URI
   * was the row's; check-asan saw it read after it was freed). */
  g_clear_pointer (&f->uri, g_free);
  g_object_set (gtk_settings_get_default (), "gtk-enable-animations", FALSE, NULL);
  open_it (f);
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_header_button (f->ws, 1)));
  ln_winstart_key (f->ws, GDK_KEY_Down, 0);
  g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, 0);
  ln_winstart_key (f->ws, GDK_KEY_Return, 0);
  g_assert_false (ln_winstart_is_open (f->ws));
  g_assert_cmpstr (f->uri, ==, uri);
  g_object_set (gtk_settings_get_default (), "gtk-enable-animations", TRUE, NULL);
  forget_files ();
  g_remove (path);
}

/* The power button and the user open their menus above them; an item runs its command and closes the Start; the
 * button again, or Esc, closes the menu only. */
static void
test_flyouts (Fixture *f, gconstpointer data)
{
  GPtrArray *items;

  open_it (f);
  g_assert_null (ln_winstart_get_flyout (f->ws));
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_power (f->ws)));
  items = ln_winstart_get_flyout (f->ws);
  g_assert_nonnull (items);
  g_assert_cmpuint (items->len, ==, 3);
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_power (f->ws)));
  g_assert_null (ln_winstart_get_flyout (f->ws));
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_user (f->ws)));
  g_assert_cmpuint (ln_winstart_get_flyout (f->ws)->len, ==, 3);
  ln_winstart_key (f->ws, GDK_KEY_Escape, 0);
  g_assert_null (ln_winstart_get_flyout (f->ws));
  g_assert_true (ln_winstart_is_open (f->ws));
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_power (f->ws)));
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_flyout (f->ws)->pdata[1]));
  g_assert_cmpstr (f->command, ==, "xfce4-session-logout --halt");
  g_assert_false (ln_winstart_is_open (f->ws));
  open_it (f);
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_user (f->ws)));
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_flyout (f->ws)->pdata[1]));
  g_assert_cmpstr (f->command, ==, "xflock4");
}

/* The line over the entries of both menus, for when a program has something unsaved: not there otherwise, and with it
 * the menu is still inside the card and acts at one click. */
static void
test_flyout_tells_of_unsaved_work (Fixture *f, gconstpointer data)
{
  open_it (f);
  for (int i = 0; i < 2; i++)
    {
      GtkWidget *card = ln_winstart_get_card (f->ws), *fly, *line;
      GPtrArray *items;
      g_autoptr (GList) children = NULL;
      int y = -1;

      gtk_button_clicked (GTK_BUTTON (i == 0 ? ln_winstart_get_user (f->ws) : ln_winstart_get_power (f->ws)));
      items = ln_winstart_get_flyout (f->ws);
      g_assert_cmpuint (items->len, ==, 3);
      fly = gtk_widget_get_parent (items->pdata[0]);
      children = gtk_container_get_children (GTK_CONTAINER (fly));
      line = children->data;
      g_assert_true (GTK_IS_LABEL (line));
      g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (line)), ==,
                       "An app is busy or has unsaved work. What is not saved will be lost.");
      g_assert_false (gtk_widget_get_visible (line));
      gtk_widget_show (line); /* the session manager's answer (test-plugin has a whole one) */
      for (int n = 0; n < 20; n++)
        {
          flush ();
          g_usleep (5000);
        }
      g_assert_true (gtk_widget_translate_coordinates (line, card, 0, 0, NULL, &y));
      g_assert_cmpint (y, >=, 0);
      g_assert_true (gtk_widget_translate_coordinates (items->pdata[2], card, 0, 0, NULL, &y));
      g_assert_cmpint (y + gtk_widget_get_allocated_height (items->pdata[2]), <=, gtk_widget_get_allocated_height (card));
      if (i == 1)
        gtk_button_clicked (GTK_BUTTON (items->pdata[2]));
    }
  g_assert_cmpstr (f->command, ==, "xfce4-session-logout --reboot");
}

/* The menu's shadow is gone where its window ends (24/12/2026: a faint straight edge 32 px from the menu). GTK 3 blurs
 * twice as wide as CSS and Cinnamon for the same number, so the numbers here are half of Cinnamon's. */
static void
test_shadow (Fixture *f, gconstpointer data)
{
  GtkWidget *card = ln_winstart_get_card (f->ws);

  open_it (f);
  for (int dark = 0; dark < 2; dark++)
    {
      cairo_surface_t *surface = cairo_image_surface_create (CAIRO_FORMAT_ARGB32, 400, 400);
      cairo_t *cr = cairo_create (surface);
      const guint32 *pixels;
      int stride = cairo_image_surface_get_stride (surface) / 4;

      ln_winstart_set_look (f->ws, dark, FALSE);
      gtk_render_background (gtk_widget_get_style_context (card), cr, 100, 100, 200, 200);
      cairo_surface_flush (surface);
      pixels = (const guint32 *) (gpointer) cairo_image_surface_get_data (surface);
#define ALPHA(x, y) (pixels[(y) * stride + (x)] >> 24)
      g_assert_cmpuint (ALPHA (98, 200), >, 8); /* there is one */
      g_assert_cmpuint (ALPHA (100 - LN_WS_SHADOW_X, 200), <=, 2);
      g_assert_cmpuint (ALPHA (299 + LN_WS_SHADOW_X, 200), <=, 2);
      g_assert_cmpuint (ALPHA (200, 100 - LN_WS_SHADOW_TOP), <=, 2);
      g_assert_cmpuint (ALPHA (200, 299 + LN_WS_SHADOW_BOTTOM), <=, 2);
#undef ALPHA
      cairo_destroy (cr);
      cairo_surface_destroy (surface);
    }
}

/* A right click (or the Menu key) on an app (a teacher, 24/12/2026: how to get an app onto the desktop here): its icon on
 * the desktop, offered once, and Mint's program to uninstall it. The Start stays open but for the latter; a press
 * beside the menu, Esc and a scrolled list only close the menu. */
static void
test_app_menu (Fixture *f, gconstpointer data)
{
  GtkWidget *card = ln_winstart_get_card (f->ws), *tile;
  g_autofree char *want = g_strdup_printf ("mint-remove-application %s", ln_model_lookup (f->model, "firefox.desktop")->path);
  g_autofree char *icon = NULL;
  Account a;

  account_init (&a);
  set (f, "pins", "firefox.desktop,nemo.desktop,thunar.desktop,caramos-app-center.desktop,"
                  "xfce-settings-manager.desktop,calc.desktop", 0);
  open_it (f);
  /* On the first tile, and on the last of the row, where the menu has no room to its right. */
  tile = ln_winstart_get_rows (f->ws)->pdata[ln_winstart_get_rows (f->ws)->len - 1];
  mouse (tile, GDK_BUTTON_SECONDARY, gtk_widget_get_allocated_width (tile) - 3);
  check_app_menu (ln_winstart_get_flyout (f->ws), "Add to the desktop\nUninstall", card);
  ln_winstart_key (f->ws, GDK_KEY_Escape, 0);
  g_assert_null (ln_winstart_get_flyout (f->ws));
  tile = ln_winstart_get_rows (f->ws)->pdata[0];
  mouse (tile, GDK_BUTTON_SECONDARY, 5);
  check_app_menu (ln_winstart_get_flyout (f->ws), "Add to the desktop\nUninstall", card);
  press_beside (tile, card); /* the app does not start */
  g_assert_null (ln_winstart_get_flyout (f->ws));
  g_assert_null (f->launched);
  g_assert_true (ln_winstart_is_open (f->ws));

  ln_winstart_key (f->ws, GDK_KEY_Right, 0);
  g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, 0);
  ln_winstart_key (f->ws, GDK_KEY_Menu, 0);
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_flyout (f->ws)->pdata[0]));
  g_assert_null (ln_winstart_get_flyout (f->ws));
  g_assert_true (ln_winstart_is_open (f->ws));
  ln_winstart_key (f->ws, GDK_KEY_Menu, 0);
  flush ();
  check_app_menu (ln_winstart_get_flyout (f->ws), "Uninstall", card);
  account_take_icon (&a, "firefox.desktop");
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_flyout (f->ws)->pdata[0]));
  g_assert_cmpstr (f->command, ==, want);
  g_assert_false (ln_winstart_is_open (f->ws));

  /* A line of "All" and of a search too; an app still in the App Center has none. */
  open_it (f);
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_header_button (f->ws, 0)));
  flush ();
  mouse (ln_winstart_get_rows (f->ws)->pdata[0], GDK_BUTTON_SECONDARY, 40);
  check_app_menu (ln_winstart_get_flyout (f->ws), "Add to the desktop\nUninstall", card);
  gtk_entry_set_text (GTK_ENTRY (ln_winstart_get_entry (f->ws)), "calc"); /* typing closes it with the list */
  ln_winstart_flush_search (f->ws);
  flush ();
  g_assert_null (ln_winstart_get_flyout (f->ws));
  mouse (ln_winstart_get_rows (f->ws)->pdata[0], GDK_BUTTON_SECONDARY, 40);
  check_app_menu (ln_winstart_get_flyout (f->ws), "Add to the desktop\nUninstall", card);
  ln_winstart_hide (f->ws);
  g_assert_null (ln_winstart_get_flyout (f->ws));

  /* An icon that cannot be written is told, and the Start closes: a broken link has taken its name after the menu
   * offered it (as in test-launcher-window). */
  open_it (f);
  ln_winstart_key (f->ws, GDK_KEY_Right, 0);
  ln_winstart_key (f->ws, GDK_KEY_Menu, 0);
  check_app_menu (ln_winstart_get_flyout (f->ws), "Add to the desktop\nUninstall", card);
  icon = ln_desktop_icon (ln_model_lookup (f->model, "firefox.desktop")->path);
  g_assert_cmpint (symlink ("/nonexistent/caramos-test", icon), ==, 0);
  g_clear_pointer (&f->command, g_free);
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_flyout (f->ws)->pdata[0]));
  g_assert_nonnull (f->command);
  g_assert_true (g_str_has_prefix (f->command,
                                   "notify-send --icon=dialog-error The icon could not be put on the desktop "));
  g_assert_false (ln_winstart_is_open (f->ws));
  g_assert_cmpint (g_unlink (icon), ==, 0);
  account_clear (&a);
}

/* Lotus holds the word typed until the next key: the first arrow key and the Menu key count, though they also bring the
 * word into the box. */
static void
test_commit (Fixture *f, gconstpointer data)
{
  GtkWidget *entry = ln_winstart_get_entry (f->ws);
  Account a;

  account_init (&a);
  open_it (f);
  g_signal_emit_by_name (entry, "preedit-changed", "te");
  ln_winstart_flush_search (f->ws);
  flush ();
  g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, 0);
  ln_winstart_key (f->ws, GDK_KEY_Down, 0);
  commit (entry, "te");
  ln_winstart_flush_search (f->ws);
  g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, 1);

  g_signal_emit_by_name (entry, "preedit-changed", "m"); /* "tem": another search */
  ln_winstart_flush_search (f->ws);
  g_signal_emit_by_name (entry, "preedit-changed", "");
  ln_winstart_flush_search (f->ws);
  flush ();
  g_assert_cmpint (ln_winstart_get_selected (f->ws), ==, 0);
  g_signal_emit_by_name (entry, "preedit-changed", " ");
  ln_winstart_key (f->ws, GDK_KEY_Menu, 0);
  g_assert_nonnull (ln_winstart_get_flyout (f->ws));
  commit (entry, "te ");
  ln_winstart_flush_search (f->ws);
  g_assert_nonnull (ln_winstart_get_flyout (f->ws));
  account_clear (&a);
}

/* Lotus gives the word to the box and only then takes it out of its preedit: a search in between looks for the word twice
 * and finds nothing, and the key that made Lotus let go comes before the next search (the lost Enter of 1.7.0, 4 of
 * 340). The key waits for the search of what the box holds. */
static void
test_key_waits_for_search (Fixture *f, gconstpointer data)
{
  GtkWidget *entry = ln_winstart_get_entry (f->ws);

  open_it (f);
  g_signal_emit_by_name (entry, "preedit-changed", "firef");
  flush ();
  gtk_entry_set_text (GTK_ENTRY (entry), "firef");
  flush (); /* "fireffiref" */
  g_assert_cmpuint (ln_winstart_get_rows (f->ws)->len, ==, 0);
  g_signal_emit_by_name (entry, "preedit-changed", "");
  ln_winstart_key (f->ws, GDK_KEY_Return, 0);
  g_assert_cmpstr (f->launched, ==, "firefox.desktop");
  g_assert_false (ln_winstart_is_open (f->ws));
}

/* REVIEW: the menu the Menu key opened, used with the keys: Return should not start the app behind it. */
static void
test_review_menu_keys (Fixture *f, gconstpointer data)
{
  Account a;

  account_init (&a);
  open_it (f);
  ln_winstart_key (f->ws, GDK_KEY_Right, 0);
  ln_winstart_key (f->ws, GDK_KEY_Menu, 0);
  g_assert_nonnull (ln_winstart_get_flyout (f->ws));
  ln_winstart_key (f->ws, GDK_KEY_Down, 0);
  ln_winstart_key (f->ws, GDK_KEY_Return, 0);
  flush ();
  g_test_message ("launched: %s", f->launched);
  g_assert_null (f->launched);
  account_clear (&a);
}

/* REVIEW: the Start freed with an app's menu open (the panel restarts, the plugin goes). */
static void
test_review_free_with_menu (Fixture *f, gconstpointer data)
{
  Account a;

  account_init (&a);
  open_it (f);
  ln_winstart_key (f->ws, GDK_KEY_Right, 0);
  ln_winstart_key (f->ws, GDK_KEY_Menu, 0);
  g_assert_nonnull (ln_winstart_get_flyout (f->ws));
  account_clear (&a);
}

/* Opened with the Windows key while the pointer rests where an app comes: the first click counts. */
static void
test_first_click (Fixture *f, gconstpointer data)
{
  set (f, "pins", "calc.desktop,firefox.desktop", 0);
  open_it (f);
  rest_on (ln_winstart_get_rows (f->ws)->pdata[0]);
  ln_window_hide (f->window);
  wait_a_little (200);
  open_it (f);
  wait_a_little (400);
  if (!x_click ())
    {
      g_test_skip ("no XTest");
      return;
    }
  g_assert_cmpstr (f->launched, ==, "calc.desktop");
}

/* A right click by mouse while Lotus still holds the word: the box has the word, and the menu stays. */
static void
test_menu_takes_word (Fixture *f, gconstpointer data)
{
  Account a;

  account_init (&a);
  open_it (f);
  g_signal_emit_by_name (ln_winstart_get_entry (f->ws), "preedit-changed", "calc");
  ln_winstart_flush_search (f->ws);
  flush ();
  mouse (ln_winstart_get_rows (f->ws)->pdata[0], GDK_BUTTON_SECONDARY, 5);
  g_assert_nonnull (ln_winstart_get_flyout (f->ws));
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_winstart_get_entry (f->ws))), ==, "calc");
  wait_a_little (400);
  g_assert_nonnull (ln_winstart_get_flyout (f->ws));
  account_clear (&a);
}

int
main (int argc, char **argv)
{
  g_autofree char *state = g_dir_make_tmp ("ln-ws-test-XXXXXX", NULL);
  int status;

  tmp = state;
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
  have_display = g_getenv ("DISPLAY") != NULL && gtk_init_check (&argc, &argv);
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/launcher-winstart/height", test_height);
  g_test_add_func ("/launcher-winstart/pins", test_pins);
  g_test_add_func ("/launcher-winstart/ago", test_ago);
  g_test_add_func ("/launcher-winstart/break", test_break);
  g_test_add_func ("/launcher-winstart/settings", test_settings);
  if (have_display)
    {
      garcon_set_environment ("XFCE");
      ln_style_load ();
#define ADD(path, func) g_test_add ("/launcher-winstart/" path, Fixture, NULL, setup, func, teardown)
      ADD ("open", test_open);
      ADD ("rows", test_rows);
      ADD ("side-bar", test_side_bar);
      ADD ("narrow-bar", test_narrow_bar);
      ADD ("short-screen", test_short_screen);
      ADD ("scroll-keys", test_scroll_keys);
      ADD ("all", test_all);
      ADD ("search", test_search);
      ADD ("search-settings-first", test_search_settings_first);
      ADD ("keys", test_keys);
      ADD ("recommended", test_recommended);
      ADD ("flyouts", test_flyouts);
      ADD ("flyout-tells-of-unsaved-work", test_flyout_tells_of_unsaved_work);
      ADD ("shadow", test_shadow);
      ADD ("app-menu", test_app_menu);
      ADD ("commit", test_commit);
      ADD ("key-waits-for-search", test_key_waits_for_search);
      ADD ("review-menu-keys", test_review_menu_keys);
      ADD ("review-free-with-menu", test_review_free_with_menu);
      ADD ("first-click", test_first_click);
      ADD ("menu-takes-word", test_menu_takes_word);
    }
  status = g_test_run ();
  return status;
}
