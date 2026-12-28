/*
 * CaramOS launcher for the Xfce panel: tests of the icons' size, Ctrl and the mouse wheel (ln-zoom.c), in the launcher,
 * the Windows 11 Start and Launchpad.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The numbers are those of CaramOS Looks' iconsize.js (caramos-ota, tests/test_look_icon_size.py): the two desktops read
 * the same file. The apps are fixtures/launcher/test.menu. The rules need no display; the menus do (Xvfb in `make
 * check`): without one those tests are skipped.
 */

#include <garcon/garcon.h>
#include <gdk/gdkkeysyms.h>
#include <glib/gstdio.h>
#include <gtk/gtk.h>

#include "ln-pad.h"
#include "ln-window.h"
#include "ln-winstart.h"
#include "ln-zoom.h"

#ifndef FIXTURES_DIR
#error "the tests Makefile passes -DFIXTURES_DIR"
#endif

static char *
kept (void)
{
  g_autofree char *path = g_build_filename (g_get_user_config_dir (), "caramos", "menu-icon-size", NULL);
  char *text = NULL;

  g_file_get_contents (path, &text, NULL, NULL);
  return text;
}

static void
keep (const char *text)
{
  g_autofree char *folder = g_build_filename (g_get_user_config_dir (), "caramos", NULL);
  g_autofree char *path = g_build_filename (folder, "menu-icon-size", NULL);

  g_mkdir_with_parents (folder, 0755);
  if (text == NULL)
    g_remove (path);
  else
    g_assert_true (g_file_set_contents (path, text, -1, NULL));
}

/* ---- rules ---- */

static void
test_sizes (void)
{
  static const int sizes[] = { 24, 48, 64, 88, 128 }, launcher[] = { 6, 5, 5, 4, 3 };
  static const int pins[] = { 24, 32, 48, 64, 128 }, start[] = { 6, 6, 6, 5, 3 };
  int level = 0, before = 48;

  /* Every notch is seen, up to 128 and down to 24. */
  for (int next; (next = ln_zoom_step (48, level, 1, &ln_zoom_grid)) != level; before = ln_zoom_size (48, level, &ln_zoom_grid))
    {
      level = next;
      g_assert_cmpint (ln_zoom_size (48, level, &ln_zoom_grid), >, before);
    }
  g_assert_cmpint (before, ==, 128);
  for (int next; (next = ln_zoom_step (48, level, -1, &ln_zoom_grid)) != level;)
    level = next;
  g_assert_cmpint (ln_zoom_size (48, level, &ln_zoom_grid), ==, 24);
  g_assert_cmpint (ln_zoom_size (48, 1, &ln_zoom_grid), ==, 53);
  g_assert_cmpint (ln_zoom_size (24, 20, &ln_zoom_list), ==, 64);
  g_assert_cmpint (ln_zoom_size (24, -20, &ln_zoom_list), ==, 16);
  /* No icons stay none; a look's own size outside the range stays when nobody changed it. */
  g_assert_cmpint (ln_zoom_size (0, 5, &ln_zoom_list), ==, 0);
  g_assert_cmpint (ln_zoom_size (20, 0, &ln_zoom_grid), ==, 20);
  /* A level kept from a look with smaller icons: the first notch down is seen at once. */
  g_assert_cmpint (ln_zoom_size (96, ln_zoom_step (96, 14, -1, &ln_zoom_grid), &ln_zoom_grid), <, 128);
  for (guint i = 0; i < G_N_ELEMENTS (sizes); i++)
    {
      g_assert_cmpint (ln_zoom_cells (585, 5, 48, sizes[i], 44, 88), ==, launcher[i]);
      g_assert_cmpint (ln_zoom_cells (576, 6, 32, pins[i], 44, 88), ==, start[i]);
    }
}

/* Launchpad's grid keeps its room on every screen, and nothing in a cell is cut off. */
static void
test_pad_geometry (void)
{
  static const int screens[][2] = { { 1024, 600 }, { 1366, 768 }, { 1920, 1080 }, { 2560, 1440 } };

  for (guint i = 0; i < G_N_ELEMENTS (screens); i++)
    for (int level = -20; level <= 20; level++)
      {
        LnPadGeometry g;
        int width = screens[i][0], height = screens[i][1];

        ln_pad_geometry (width, height, 7, 5, &g);
        ln_pad_zoom (width, height, level, &g);
        g_assert_cmpint (g.icon, >=, 24);
        g_assert_cmpint (g.icon, <=, 128);
        g_assert_cmpint (g.columns * g.cell_width, <=, MIN (width * 76 / 100 + 1, 1500));
        g_assert_cmpint (g.rows * g.cell_height, <=, height * 70 / 100 + 1);
        g_assert_cmpint (g.cell_width, >=, g.icon + 16);
        g_assert_cmpint (g.cell_height, >=, g.icon + 30); /* the icon and its name */
      }
}

/* ---- the wheel and the keys ---- */

typedef struct
{
  int usual, drawn;
} Menu;

static int
menu_shown (const LnZoomRange **range, gpointer data)
{
  *range = &ln_zoom_grid;
  return ((Menu *) data)->usual;
}

static void
menu_draw (gpointer data)
{
  ((Menu *) data)->drawn++;
}

static gboolean
turn (LnZoom *zoom, GdkScrollDirection direction, double delta, GdkModifierType state)
{
  GdkEventScroll event = { .type = GDK_SCROLL, .direction = direction, .delta_y = delta, .state = state };

  return ln_zoom_scroll (zoom, &event);
}

static gboolean
press (LnZoom *zoom, guint keyval, GdkModifierType state)
{
  GdkEventKey event = { .type = GDK_KEY_PRESS, .keyval = keyval, .state = state };

  return ln_zoom_key (zoom, &event);
}

static void
test_wheel (void)
{
  Menu menu = { 48, 0 };
  LnZoom *zoom, *other;
  g_autofree char *text = NULL;

  keep (NULL);
  zoom = ln_zoom_new (menu_shown, menu_draw, &menu);
  other = ln_zoom_new (menu_shown, menu_draw, &menu);
  g_assert_false (turn (zoom, GDK_SCROLL_UP, 0, 0));
  g_assert_false (press (zoom, GDK_KEY_plus, 0));
  g_assert_false (press (zoom, GDK_KEY_a, GDK_CONTROL_MASK));
  g_assert_cmpint (ln_zoom_level (zoom), ==, 0);
  g_assert_true (turn (zoom, GDK_SCROLL_UP, 0, GDK_CONTROL_MASK));
  g_assert_true (turn (zoom, GDK_SCROLL_UP, 0, GDK_CONTROL_MASK));
  g_assert_cmpint (ln_zoom_level (zoom), ==, 2);
  g_assert_cmpint (menu.drawn, ==, 0);
  g_assert_null (kept ());
  /* The menu closes: drawn once, written, and read by the next menu that opens. */
  ln_zoom_rest (zoom);
  g_assert_cmpint (menu.drawn, ==, 1);
  text = kept ();
  g_assert_cmpstr (text, ==, "2\n");
  g_assert_true (ln_zoom_read (other));
  g_assert_cmpint (ln_zoom_level (other), ==, 2);
  g_assert_false (ln_zoom_read (other));
  /* A touchpad's small steps add up to a notch: they do not jump. */
  for (int i = 0; i < 9; i++)
    turn (zoom, GDK_SCROLL_SMOOTH, 0.25, GDK_CONTROL_MASK);
  g_assert_cmpint (ln_zoom_level (zoom), ==, 0);
  press (zoom, GDK_KEY_equal, GDK_CONTROL_MASK);
  press (zoom, GDK_KEY_KP_Add, GDK_CONTROL_MASK);
  press (zoom, GDK_KEY_minus, GDK_CONTROL_MASK);
  g_assert_cmpint (ln_zoom_level (zoom), ==, 1);
  press (zoom, GDK_KEY_0, GDK_CONTROL_MASK);
  ln_zoom_rest (zoom);
  g_assert_null (kept ());
  /* No icons to size: nothing is kept. */
  menu.usual = 0;
  turn (zoom, GDK_SCROLL_UP, 0, GDK_CONTROL_MASK);
  g_assert_cmpint (ln_zoom_level (zoom), ==, 0);
  ln_zoom_free (zoom);
  ln_zoom_free (other);
  /* A file cut off or written by hand. */
  keep ("99999999999");
  zoom = ln_zoom_new (menu_shown, menu_draw, &menu);
  g_assert_cmpint (ln_zoom_level (zoom), ==, 0);
  keep ("-300");
  ln_zoom_read (zoom);
  g_assert_cmpint (ln_zoom_level (zoom), ==, -20);
  keep ("x\n");
  ln_zoom_read (zoom);
  g_assert_cmpint (ln_zoom_level (zoom), ==, 0);
  keep (NULL);
  ln_zoom_free (zoom);
}

/* ---- the menus ---- */

static void
flush (void)
{
  while (gtk_events_pending ())
    gtk_main_iteration ();
}

static LnWindow *
window_new (const LnSettings *settings)
{
  g_autofree char *path = g_build_filename (FIXTURES_DIR, "launcher", "test.menu", NULL);
  g_autoptr (GError) error = NULL;
  LnModel *model = ln_model_load (path, &error);
  LnWindow *w = ln_window_new ();

  g_assert_no_error (error);
  if (settings != NULL)
    ln_window_set_settings (w, settings);
  ln_window_set_model (w, model);
  ln_model_unref (model);
  return w;
}

static void
show (LnWindow *w)
{
  GdkRectangle shelf = { 0, 672, 1280, 48 };

  ln_window_show (w, &shelf, GDK_CURRENT_TIME);
  flush ();
}

static gboolean
set_true (gpointer data)
{
  *(gboolean *) data = TRUE;
  return G_SOURCE_REMOVE;
}

/* Ctrl and KEYVAL in WIDGET's window, N times, drawn. */
static void
ctrl (GtkWidget *widget, guint keyval, int n)
{
  gboolean drawn = FALSE;

  for (int i = 0; i < n; i++)
    {
      GdkEvent *event = gdk_event_new (GDK_KEY_PRESS);

      event->key.window = g_object_ref (gtk_widget_get_window (widget));
      event->key.keyval = keyval;
      event->key.state = GDK_CONTROL_MASK;
      gdk_event_set_device (event, gdk_seat_get_keyboard (gdk_display_get_default_seat (gtk_widget_get_display (widget))));
      gtk_widget_event (widget, event);
      gdk_event_free (event);
    }
  /* The launcher draws with a timer of its own, which is due earlier and goes first: on a busy computer 100 ms by the
   * clock could be over before the main loop had run at all. */
  g_timeout_add_full (G_PRIORITY_LOW, 100, set_true, &drawn, NULL);
  while (!drawn)
    gtk_main_iteration ();
}

static void
first_image (GtkWidget *widget, gpointer data)
{
  GtkWidget **found = data;

  if (*found != NULL)
    return;
  if (GTK_IS_IMAGE (widget))
    *found = widget;
  else if (GTK_IS_CONTAINER (widget))
    gtk_container_foreach (GTK_CONTAINER (widget), first_image, data);
}

static int
icon_of (GtkWidget *tile)
{
  GtkWidget *image = NULL;

  first_image (tile, &image);
  return gtk_image_get_pixel_size (GTK_IMAGE (image));
}

/* The tiles follow each other in rows: COLUMNS in the first. */
static void
check_rows (GPtrArray *tiles, int columns)
{
  int first = -1, n = 0;

  for (guint i = 0; i < tiles->len; i++)
    {
      GtkAllocation a;

      gtk_widget_get_allocation (tiles->pdata[i], &a);
      if (i == 0)
        first = a.y;
      if (a.y == first)
        g_assert_cmpint ((int) i, ==, n++);
    }
  g_assert_cmpint (n, ==, columns);
}

static void
test_launcher (void)
{
  LnSettings flat;
  LnWindow *w;
  GtkWidget *widget;
  g_autoptr (GPtrArray) before = NULL;
  int width, height, taller;

  keep (NULL);
  ln_settings_init (&flat);
  flat.groups = LN_GROUPS_FLAT;
  flat.show_recent = FALSE;
  w = window_new (&flat);
  widget = ln_window_get_widget (w);
  show (w);
  before = g_ptr_array_copy (ln_window_get_tiles (w), NULL, NULL);
  g_assert_cmpint ((int) before->len, >=, 6);
  g_assert_cmpint (icon_of (before->pdata[0]), ==, 48);
  check_rows (before, 5);
  gtk_widget_get_size_request (ln_window_get_card (w), &width, &height);
  ctrl (widget, GDK_KEY_plus, 20);
  g_assert_cmpint (icon_of (before->pdata[0]), ==, 128);
  g_assert_cmpint (ln_window_get_columns (w), ==, 3);
  check_rows (ln_window_get_tiles (w), 3);
  gtk_widget_get_size_request (ln_window_get_card (w), NULL, &taller);
  g_assert_cmpint (taller, >, height);
  ctrl (widget, GDK_KEY_minus, 40);
  g_assert_cmpint (icon_of (before->pdata[0]), ==, 24);
  check_rows (ln_window_get_tiles (w), 6);
  /* The same tiles all the time, in their order; the open bubble does not shrink. */
  for (guint i = 0; i < before->len; i++)
    g_assert_true (ln_window_get_tiles (w)->pdata[i] == before->pdata[i]);
  gtk_widget_get_size_request (ln_window_get_card (w), NULL, &height);
  g_assert_cmpint (height, ==, taller);
  /* Down moves by a row of what is shown now. */
  ctrl (widget, GDK_KEY_0, 1);
  check_rows (ln_window_get_tiles (w), 5);
  g_assert_null (kept ());
  /* Kept for the next launcher, in every look: a list counts from its own size and keeps its column. */
  ctrl (widget, GDK_KEY_plus, 3);
  ln_window_free (w);
  flat.style = LN_STYLE_LIST;
  w = window_new (&flat);
  show (w);
  g_assert_cmpint (icon_of (ln_window_get_tiles (w)->pdata[0]), ==, 32);
  g_assert_cmpint (ln_window_get_columns (w), ==, 1);
  ln_window_free (w);
  flush ();
  keep (NULL);
}

/* The folders' plates grow with the icons, their four small ones too. */
static void
test_folders (void)
{
  LnWindow *w;
  GtkWidget *folder;

  keep ("5\n");
  w = window_new (NULL);
  show (w);
  folder = ln_window_get_tiles (w)->pdata[ln_window_get_tiles (w)->len - 1];
  g_assert_nonnull (g_object_get_data (G_OBJECT (folder), "ln-folder"));
  g_assert_cmpint (icon_of (folder), ==, 32); /* 20 on a plate of 48: 32 on one of 77 */
  ctrl (ln_window_get_widget (w), GDK_KEY_0, 1);
  g_assert_cmpint (icon_of (folder), ==, 20);
  g_assert_cmpint (icon_of (ln_window_get_tiles (w)->pdata[0]), ==, 48);
  ln_window_free (w);
  flush ();
}

static void
test_winstart (void)
{
  LnSettings settings;
  LnWindow *w;
  LnWinStart *ws;
  GtkWidget *widget, *first;

  keep (NULL);
  ln_settings_init (&settings);
  settings.mode = LN_MODE_WIN11;
  w = window_new (&settings);
  ws = ln_window_get_winstart (w);
  widget = ln_winstart_get_widget (ws);
  show (w);
  first = ln_winstart_get_rows (ws)->pdata[0];
  g_assert_cmpint (icon_of (first), ==, 32);
  check_rows (ln_winstart_get_rows (ws), 4); /* the fixtures have four of the pins */
  ctrl (widget, GDK_KEY_plus, 20);
  g_assert_true (first == ln_winstart_get_rows (ws)->pdata[0]);
  g_assert_cmpint (icon_of (first), ==, 128);
  check_rows (ln_winstart_get_rows (ws), 3);
  /* "All" and its lines, from their own size. */
  gtk_button_clicked (GTK_BUTTON (ln_winstart_get_header_button (ws, 0)));
  flush ();
  g_assert_cmpstr (ln_winstart_get_view (ws), ==, "all");
  g_assert_cmpint (icon_of (ln_winstart_get_rows (ws)->pdata[0]), ==, 64);
  ctrl (widget, GDK_KEY_0, 1);
  g_assert_cmpint (icon_of (ln_winstart_get_rows (ws)->pdata[0]), ==, 24);
  ln_window_free (w);
  flush ();
  keep (NULL);
}

static void
test_pad (void)
{
  LnSettings settings;
  LnWindow *w;
  LnPad *pad;
  GtkWidget *widget, *last;
  guint n;

  keep (NULL);
  ln_settings_init (&settings);
  settings.mode = LN_MODE_LAUNCHPAD;
  settings.groups = LN_GROUPS_FLAT;
  settings.pad_columns = 5;
  settings.pad_rows = 3;
  w = window_new (&settings);
  pad = ln_window_get_pad (w);
  widget = ln_pad_get_widget (pad);
  show (w);
  n = ln_pad_get_items (pad)->len;
  last = ln_pad_get_items (pad)->pdata[n - 1];
  g_assert_cmpint (icon_of (last), ==, ln_pad_get_geometry (pad)->icon);
  ctrl (widget, GDK_KEY_plus, 20);
  g_assert_cmpint (icon_of (last), ==, 128);
  g_assert_cmpint (ln_pad_get_pages (pad), ==,
                   ln_pad_page_count (n, ln_pad_get_geometry (pad)->columns * ln_pad_get_geometry (pad)->rows));
  ctrl (widget, GDK_KEY_minus, 40);
  g_assert_cmpint (icon_of (last), ==, 24);
  g_assert_cmpint (ln_pad_get_pages (pad), ==, 1);
  g_assert_true (last == ln_pad_get_items (pad)->pdata[n - 1]);
  g_assert_true (gtk_widget_get_mapped (last));
  ln_window_hide (w);
  flush ();
  /* The launcher of another look changed it meanwhile. */
  keep ("2\n");
  show (w);
  g_assert_cmpint (icon_of (ln_pad_get_items (pad)->pdata[0]), ==, ln_pad_get_geometry (pad)->icon);
  g_assert_cmpint (ln_pad_get_geometry (pad)->icon, >, 60);
  ln_window_free (w);
  flush ();
  keep (NULL);
}

int
main (int argc, char **argv)
{
  g_autofree char *state = g_dir_make_tmp ("ln-zoom-test-XXXXXX", NULL);
  gboolean display;

  /* As test-launcher-window.c: an account of its own, the system's icons, the words as they are, no wallpaper. */
  g_setenv ("XDG_STATE_HOME", state, TRUE);
  g_setenv ("XDG_CONFIG_HOME", state, TRUE);
  g_setenv ("XDG_DATA_HOME", state, TRUE);
  g_setenv ("XDG_CACHE_HOME", state, TRUE);
  g_setenv ("XDG_CONFIG_DIRS", FIXTURES_DIR "/launcher", TRUE);
  g_setenv ("CARAMOS_LN_DATADIR", DATA_DIR, TRUE);
  g_setenv ("CARAMOS_LN_APP_CENTER", FIXTURES_DIR "/launcher/app-center", TRUE);
  g_setenv ("LANGUAGE", "C", TRUE);
  g_setenv ("CARAMOS_LN_WALLPAPER", "", TRUE);
  display = g_getenv ("DISPLAY") != NULL && gtk_init_check (&argc, &argv);
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/launcher-zoom/sizes", test_sizes);
  g_test_add_func ("/launcher-zoom/pad-geometry", test_pad_geometry);
  g_test_add_func ("/launcher-zoom/wheel", test_wheel);
  if (!display)
    {
      g_print ("no display: only the rules are tested\n");
      return g_test_run ();
    }
  garcon_set_environment ("XFCE");
  ln_style_load ();
  g_test_add_func ("/launcher-zoom/launcher", test_launcher);
  g_test_add_func ("/launcher-zoom/folders", test_folders);
  g_test_add_func ("/launcher-zoom/winstart", test_winstart);
  g_test_add_func ("/launcher-zoom/launchpad", test_pad);
  return g_test_run ();
}
