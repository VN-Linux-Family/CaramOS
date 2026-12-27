/*
 * CaramOS launcher for the Xfce panel: tests of the launcher window (views, keys, search, Vietnamese typing).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The apps are fixtures/launcher/test.menu (names in Vietnamese, see test-launcher-model.c); nothing is started (a
 * launch hook records the app) but in test_start. Keys are sent to the window as the X server would send them while the
 * launcher holds the keyboard. A display is needed (Xvfb in `make check`); without one the program exits 77.
 */

#include <dlfcn.h>
#include <garcon/garcon.h>
#include <gdk/gdkx.h>
#include <gdk/gdkkeysyms.h>
#include <glib/gstdio.h>
#include <math.h>
#include <gtk/gtk.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
#include <unistd.h>

#include "ln-button.h"
#include "ln-desktop.h"
#include "ln-window.h"

#ifndef FIXTURES_DIR
#error "the tests Makefile passes -DFIXTURES_DIR"
#endif

typedef struct
{
  LnWindow *window;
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
setup (Fixture *f, gconstpointer data)
{
  g_autofree char *path = g_build_filename (FIXTURES_DIR, "launcher", "test.menu", NULL);
  g_autoptr (GError) error = NULL;
  const char *seed[] = { "calc.desktop", "gone.desktop", NULL };
  g_autofree char *recent = g_build_filename (g_get_user_state_dir (), "caramos-launcher", "recent", NULL);

  /* Every test starts as a new account: what an earlier test started is forgotten. */
  g_remove (recent);
  f->model = ln_model_load (path, &error);
  g_assert_no_error (error);
  f->window = ln_window_new ();
  ln_window_set_launch_hook (f->window, on_launch, f);
  ln_window_on_open_changed (f->window, on_open_changed, f);
  ln_window_set_recent_seed (f->window, seed);
  ln_window_set_model (f->window, f->model);
}

static void
teardown (Fixture *f, gconstpointer data)
{
  ln_window_free (f->window);
  ln_model_unref (f->model);
  g_free (f->launched);
}

static void
flush (void)
{
  while (gtk_events_pending ())
    gtk_main_iteration ();
}

static void
key (Fixture *f, guint keyval, GdkModifierType state)
{
  GtkWidget *widget = ln_window_get_widget (f->window);
  GdkEvent *event = gdk_event_new (GDK_KEY_PRESS);
  GdkDisplay *display = gtk_widget_get_display (widget);

  event->key.window = g_object_ref (gtk_widget_get_window (widget));
  event->key.keyval = keyval;
  event->key.state = state;
  event->key.time = GDK_CURRENT_TIME;
  gdk_event_set_device (event, gdk_seat_get_keyboard (gdk_display_get_default_seat (display)));
  gtk_widget_event (widget, event);
  gdk_event_free (event);
  flush ();
}

/* A launch saves "Mở gần đây" in the background: waits until the file starts with ID, so that no write is left over
 * for the next test. */
static void
wait_recent (const char *id)
{
  for (int i = 0; i < 3000; i++)
    {
      g_autoptr (GPtrArray) now = NULL;

      flush ();
      now = ln_recent_read ();
      if (now != NULL && now->len > 0 && g_str_equal (((LnUse *) now->pdata[0])->id, id))
        return;
      g_usleep (10000);
    }
  g_assert_not_reached ();
}

static GtkWidget *
tile (Fixture *f, guint index)
{
  GPtrArray *tiles = ln_window_get_tiles (f->window);

  g_assert_cmpuint (index, <, tiles->len);
  return tiles->pdata[index];
}

static const char *
tile_id (Fixture *f, guint index)
{
  LnApp *app = g_object_get_data (G_OBJECT (tile (f, index)), "ln-app");
  LnFolder *folder = g_object_get_data (G_OBJECT (tile (f, index)), "ln-folder");

  return app != NULL ? app->id : folder->id;
}

static void
open_it (Fixture *f)
{
  ln_window_show (f->window, NULL, GDK_CURRENT_TIME);
  flush ();
  g_assert_true (ln_window_is_open (f->window));
}

static void
type (Fixture *f, const char *text)
{
  gtk_entry_set_text (GTK_ENTRY (ln_window_get_entry (f->window)), text);
  ln_window_flush_search (f->window);
}

/* Home: "Mở gần đây" (the seed's apps the menu has, then Files, App Center, the browser and the settings: never
 * empty), then every folder, CaramOS's first; a folder tile has the first four icons of its apps. */
static void
test_home (Fixture *f, gconstpointer data)
{
  GtkWidget *widget = ln_window_get_widget (f->window);
  int width, height;

  g_assert_cmpint (ln_window_get_open_ms (f->window), ==, -1);
  open_it (f);
  g_assert_cmpint (f->opened, ==, 1);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
  /* Its first frame is timed (CARAMOS_LN_TIMING prints it). */
  {
    gint64 end = g_get_monotonic_time () + 30 * G_USEC_PER_SEC;

    while (ln_window_get_open_ms (f->window) < 0 && g_get_monotonic_time () < end)
      {
        flush ();
        g_usleep (5000);
      }
    g_assert_cmpint (ln_window_get_open_ms (f->window), >=, 0);
    g_assert_cmpint (ln_window_get_open_ms (f->window), <, 30000);
  }
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, LN_RECENT + 4);
  g_assert_cmpstr (tile_id (f, 0), ==, "calc.desktop");
  g_assert_cmpstr (tile_id (f, 1), ==, "nemo.desktop");
  g_assert_cmpstr (tile_id (f, 2), ==, "caramos-app-center.desktop");
  /* tile 3: the build machine's default browser, else Firefox */
  g_assert_cmpstr (tile_id (f, 4), ==, "xfce-settings-manager.desktop");
  g_assert_cmpstr (tile_id (f, 5), ==, "caramos");
  g_assert_cmpstr (tile_id (f, 8), ==, "xfce-office");
  g_assert_cmpint (ln_window_get_selected (f->window), ==, -1);
  /* 624 x 656, as on Cinnamon. */
  gtk_window_get_size (GTK_WINDOW (widget), &width, &height);
  g_assert_cmpint (width, ==, LN_WIDTH);
  g_assert_cmpint (height, <=, LN_HEIGHT);
  {
    g_autoptr (GList) children = NULL;
    GtkWidget *box = gtk_bin_get_child (GTK_BIN (tile (f, 5)));
    GtkWidget *plate;

    children = gtk_container_get_children (GTK_CONTAINER (box));
    plate = children->data;
    g_assert_true (GTK_IS_GRID (plate));
    g_assert_true (gtk_style_context_has_class (gtk_widget_get_style_context (plate), "caramos-ln-folder"));
    g_list_free (g_steal_pointer (&children));
    children = gtk_container_get_children (GTK_CONTAINER (plate));
    g_assert_cmpuint (g_list_length (children), ==, 2); /* CaramOS's folder has two apps */
  }
  ln_window_hide (f->window);
  g_assert_false (ln_window_is_open (f->window));
  g_assert_cmpint (f->closed, ==, 1);
}

/* Arrows choose tiles (the first key only the first tile), across "Mở gần đây" and the folders; Enter opens a folder
 * inside the launcher; Esc goes back one level, then closes. */
static void
test_keys_and_folders (Fixture *f, gconstpointer data)
{
  open_it (f);
  key (f, GDK_KEY_Down, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 0);
  key (f, GDK_KEY_Down, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 5);
  g_assert_true (gtk_style_context_has_class (gtk_widget_get_style_context (tile (f, 5)), "selected"));
  key (f, GDK_KEY_Right, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 6);
  key (f, GDK_KEY_Up, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 1);
  key (f, GDK_KEY_Left, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 0);
  key (f, GDK_KEY_Left, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 0);
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Right, 0);
  key (f, GDK_KEY_Right, 0);
  g_assert_cmpstr (tile_id (f, ln_window_get_selected (f->window)), ==, "xfce-accessories");
  key (f, GDK_KEY_Return, 0);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_FOLDER);
  g_assert_cmpstr (ln_window_get_title (f->window), ==, "Phụ kiện");
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 4);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, -1);
  key (f, GDK_KEY_Escape, 0);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
  g_assert_true (ln_window_is_open (f->window));
  key (f, GDK_KEY_Escape, 0);
  g_assert_false (ln_window_is_open (f->window));

  /* Backspace with nothing to delete backs out of a folder too; a one-app folder is a folder. */
  open_it (f);
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Down, 0);
  for (int i = 0; i < 3; i++)
    key (f, GDK_KEY_Right, 0);
  key (f, GDK_KEY_KP_Enter, 0);
  g_assert_cmpstr (ln_window_get_title (f->window), ==, "Văn phòng");
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 1);
  key (f, GDK_KEY_BackSpace, 0);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);

  /* Tab moves between the search box and the grid. */
  key (f, GDK_KEY_Tab, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 0);
  key (f, GDK_KEY_ISO_Left_Tab, GDK_SHIFT_MASK);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, -1);

  /* Enter on an app starts it and closes the launcher; it then comes first in "Mở gần đây". */
  key (f, GDK_KEY_Tab, 0);
  key (f, GDK_KEY_Return, 0);
  g_assert_cmpstr (f->launched, ==, "calc.desktop");
  g_assert_false (ln_window_is_open (f->window));
  wait_recent ("calc.desktop");

  /* The Start menu's shortcut (Alt+F1, which Super sends) closes it. */
  open_it (f);
  key (f, GDK_KEY_F1, GDK_MOD1_MASK);
  g_assert_false (ln_window_is_open (f->window));
}

/* Typing searches every app; Enter starts the first; Esc empties the box, then closes. */
static void
test_search (Fixture *f, gconstpointer data)
{
  open_it (f);
  type (f, "tep");
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_SEARCH);
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 3);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 0);
  /* Left and right move the caret while nothing is chosen with the keys... the first result is chosen already, so
   * the grid takes them. */
  key (f, GDK_KEY_Right, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 1);
  key (f, GDK_KEY_Escape, 0);
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_window_get_entry (f->window))), ==, "");
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
  g_assert_true (ln_window_is_open (f->window));

  type (f, "khong co gi");
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 0);
  key (f, GDK_KEY_Return, 0);
  g_assert_null (f->launched);

  type (f, "đồ họa");
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 1);
  key (f, GDK_KEY_Return, 0);
  g_assert_cmpstr (f->launched, ==, "drawing.desktop");
  g_assert_false (ln_window_is_open (f->window));
  wait_recent ("drawing.desktop");

  /* Closed, it goes back to the home view with an empty box. */
  open_it (f);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_window_get_entry (f->window))), ==, "");
  /* The app just started is first in "Mở gần đây". */
  g_assert_cmpstr (tile_id (f, 0), ==, "drawing.desktop");
  g_assert_cmpstr (tile_id (f, 1), ==, "calc.desktop");
}

/* An app the menu does not have: the App Center's, under "Cài thêm từ App Center" after the apps found (none
 * here); Enter opens the App Center on it (its link), and "Mở gần đây" does not take it. */
static void
test_app_center (Fixture *f, gconstpointer data)
{
  open_it (f);
  type (f, "zalo");
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 1);
  g_assert_cmpstr (tile_id (f, 0), ==, "caramos-app://install/zalo");
  key (f, GDK_KEY_Return, 0);
  g_assert_cmpstr (f->launched, ==, "caramos-app://install/zalo");
  g_assert_false (ln_window_is_open (f->window));
  open_it (f);
  g_assert_cmpstr (tile_id (f, 0), !=, "caramos-app://install/zalo");

  /* A name of one word typed in two. */
  type (f, "any desk");
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 1);
  g_assert_cmpstr (tile_id (f, 0), ==, "caramos-app://install/anydesk");
}

/* Lotus keeps the word being typed as preedit, outside the entry's text: the search follows it. */
static void
test_preedit (Fixture *f, gconstpointer data)
{
  GtkWidget *entry = ln_window_get_entry (f->window);
  g_autoptr (GPtrArray) te = ln_model_search (f->model, "te");

  open_it (f);
  g_signal_emit_by_name (entry, "preedit-changed", "tệ");
  ln_window_flush_search (f->window);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_SEARCH);
  g_assert_cmpuint (te->len, >, 3);
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, te->len);
  /* The word committed: the text holds it, the preedit is empty. */
  g_signal_emit_by_name (entry, "preedit-changed", "");
  gtk_entry_set_text (GTK_ENTRY (entry), "tệp");
  ln_window_flush_search (f->window);
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 3);
  /* The same word committed by the arrow key that chose the next app: that app stays chosen. */
  gtk_entry_set_text (GTK_ENTRY (entry), "");
  g_signal_emit_by_name (entry, "preedit-changed", "tệ");
  ln_window_flush_search (f->window);
  key (f, GDK_KEY_Right, 0);
  g_signal_emit_by_name (entry, "preedit-changed", "");
  gtk_entry_set_text (GTK_ENTRY (entry), "tệ");
  ln_window_flush_search (f->window);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 1);
  /* Text and preedit together: "bảng" then "tí" being typed. */
  gtk_entry_set_text (GTK_ENTRY (entry), "bảng ");
  g_signal_emit_by_name (entry, "preedit-changed", "tí");
  ln_window_flush_search (f->window);
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 1);
  g_assert_cmpstr (tile_id (f, 0), ==, "calc.desktop");
  /* Esc drops the preedit too. */
  key (f, GDK_KEY_Escape, 0);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
}

/* Lotus gives the word to the box and only then takes it out of its preedit: a search in between looks for the word twice
 * and finds nothing, and the key that made Lotus let go comes before the next search (the lost Enter of 1.7.0, 4 of
 * 340). The key waits for the search of what the box holds. */
static void
test_key_waits_for_search (Fixture *f, gconstpointer data)
{
  GtkWidget *entry = ln_window_get_entry (f->window);

  open_it (f);
  g_signal_emit_by_name (entry, "preedit-changed", "calc");
  flush ();
  gtk_entry_set_text (GTK_ENTRY (entry), "calc");
  flush (); /* "calccalc" */
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 0);
  g_signal_emit_by_name (entry, "preedit-changed", "");
  key (f, GDK_KEY_Return, 0);
  g_assert_cmpstr (f->launched, ==, "calc.desktop");
  g_assert_false (ln_window_is_open (f->window));
  wait_recent ("calc.desktop");

  /* Typed fast: Enter opens what the box says, not the first app of the search before. */
  g_clear_pointer (&f->launched, g_free);
  open_it (f);
  gtk_entry_set_text (GTK_ENTRY (entry), "calc");
  flush ();
  gtk_entry_set_text (GTK_ENTRY (entry), "khongcoappnaonhuvay");
  key (f, GDK_KEY_Return, 0);
  g_assert_null (f->launched);
  /* An arrow key that hands over the word chooses the second app, as after any other search. */
  gtk_entry_set_text (GTK_ENTRY (entry), "");
  g_signal_emit_by_name (entry, "preedit-changed", "te");
  flush ();
  gtk_entry_set_text (GTK_ENTRY (entry), "te");
  flush ();
  g_signal_emit_by_name (entry, "preedit-changed", "");
  key (f, GDK_KEY_Right, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 1);
}

/* The look: light or dark, translucent or opaque, as classes on the window that launcher.css reads. */
static void
test_look (Fixture *f, gconstpointer data)
{
  GtkStyleContext *context = gtk_widget_get_style_context (ln_window_get_widget (f->window));

  ln_window_set_look (f->window, TRUE, FALSE);
  g_assert_true (gtk_style_context_has_class (context, "dark"));
  g_assert_false (gtk_style_context_has_class (context, "opaque"));
  ln_window_set_look (f->window, FALSE, TRUE);
  g_assert_false (gtk_style_context_has_class (context, "dark"));
  g_assert_true (gtk_style_context_has_class (context, "opaque"));
  open_it (f);
  ln_window_hide (f->window);
}

static void
wait_ms (int ms)
{
  gint64 end = g_get_monotonic_time () + ms * G_GINT64_CONSTANT (1000);

  while (g_get_monotonic_time () < end)
    {
      flush ();
      g_usleep (5000);
    }
}

/* With a compositor it rises and fades in (200 ms) and fades out and sinks (120 ms), as launcher.js; closed, it
 * takes no key at once; opened again while it fades out, it is the list with an empty box. Without one: at once. */
static void
test_animation (Fixture *f, gconstpointer data)
{
  GtkWidget *widget = ln_window_get_widget (f->window);

  ln_window_set_look (f->window, FALSE, FALSE);
  /* Its first frame, before any tick of the frame clock: 96/255 seen. */
  ln_window_show (f->window, NULL, GDK_CURRENT_TIME);
  g_assert_cmpfloat_with_epsilon (ln_window_get_shown_opacity (f->window), LN_OPEN_FROM, 0.01);
  flush ();
  wait_ms (LN_OPEN_MS + 200);
  g_assert_cmpfloat (ln_window_get_shown_opacity (f->window), ==, 1.0);

  type (f, "tep");
  ln_window_hide (f->window);
  g_assert_false (ln_window_is_open (f->window));
  g_assert_cmpint (f->closed, ==, 1);
  g_assert_true (gtk_widget_get_visible (widget));
  open_it (f);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_window_get_entry (f->window))), ==, "");
  wait_ms (LN_OPEN_MS + 200);
  g_assert_cmpfloat (ln_window_get_shown_opacity (f->window), ==, 1.0);
  g_assert_true (ln_window_is_open (f->window));

  type (f, "tep");
  ln_window_hide (f->window);
  wait_ms (LN_CLOSE_MS + 200);
  g_assert_false (gtk_widget_get_visible (widget));
  g_assert_cmpfloat (ln_window_get_shown_opacity (f->window), ==, 1.0);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_window_get_entry (f->window))), ==, "");

  /* No compositor: drawn whole at once, gone at once. */
  ln_window_set_look (f->window, FALSE, TRUE);
  open_it (f);
  g_assert_cmpfloat (ln_window_get_shown_opacity (f->window), ==, 1.0);
  ln_window_hide (f->window);
  g_assert_false (gtk_widget_get_visible (widget));
}

/* A menu read again (an app installed): the launcher shows the new apps, the old tiles are gone. */
static void
test_new_model (Fixture *f, gconstpointer data)
{
  g_autofree char *path = g_build_filename (FIXTURES_DIR, "launcher", "test.menu", NULL);
  g_autoptr (LnModel) again = ln_model_load (path, NULL);

  open_it (f);
  type (f, "tep");
  ln_window_set_model (f->window, again);
  g_assert_false (ln_window_is_open (f->window));
  open_it (f);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, LN_RECENT + 4);
}

/* ---- CaramOS Looks' settings (launcher-1) ---- */

static void
apply (Fixture *f, const char *name, const char *text, int number)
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

static gboolean
has_class (GtkWidget *widget, const char *name)
{
  return gtk_style_context_has_class (gtk_widget_get_style_context (widget), name);
}

/* The view's columns: the highest column of its tiles, plus one. */
static int
columns_shown (Fixture *f)
{
  GPtrArray *tiles = ln_window_get_tiles (f->window);
  int most = 0;

  for (guint i = 0; i < tiles->len; i++)
    most = MAX (most, (GPOINTER_TO_INT (g_object_get_data (G_OBJECT (tiles->pdata[i]), "ln-pos")) & 0xff) + 1);
  return most;
}

static guint
apps_in_folders (Fixture *f)
{
  guint n = 0;

  for (guint i = 0; i < f->model->folders->len; i++)
    n += ((LnFolder *) f->model->folders->pdata[i])->apps->len;
  return n;
}

/* view = list, groups = folders: a line an app (the icon before the name, 24 px), every group's apps under its
 * title, in as many columns as asked; the keys walk through all of them. */
static void
test_list (Fixture *f, gconstpointer data)
{
  int width, height;

  apply (f, "view", "list", 0);
  apply (f, "columns", NULL, 2);
  g_assert_true (has_class (ln_window_get_card (f->window), "caramos-ln-list"));
  open_it (f);
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, LN_RECENT + apps_in_folders (f));
  g_assert_cmpint (columns_shown (f), ==, 2);
  g_assert_cmpstr (tile_id (f, 0), ==, "calc.desktop");
  /* After "Mở gần đây", CaramOS's group: its two apps by name. */
  g_assert_cmpstr (tile_id (f, LN_RECENT), ==, ((LnApp *) ((LnFolder *) f->model->folders->pdata[0])->apps->pdata[0])->id);
  gtk_widget_get_size_request (tile (f, 0), &width, &height);
  g_assert_cmpint (width, ==, (LN_WIDTH - LN_GRID_INSET) / 2);
  g_assert_cmpint (height, ==, 24 + 12);
  {
    g_autoptr (GList) children = gtk_container_get_children (GTK_CONTAINER (gtk_bin_get_child (GTK_BIN (tile (f, 0)))));

    g_assert_cmpuint (g_list_length (children), ==, 2);
    g_assert_true (GTK_IS_IMAGE (children->data));
    g_assert_cmpint (gtk_image_get_pixel_size (GTK_IMAGE (children->data)), ==, 24);
  }
  /* Down from the last line of "Mở gần đây" goes into the groups. */
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Down, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, LN_RECENT);
  key (f, GDK_KEY_Return, 0);
  g_assert_nonnull (f->launched);
  wait_recent (f->launched);

  /* No icons: the names alone. */
  apply (f, "icon-size", NULL, 0);
  open_it (f);
  {
    g_autoptr (GList) children = gtk_container_get_children (GTK_CONTAINER (gtk_bin_get_child (GTK_BIN (tile (f, 0)))));

    g_assert_cmpuint (g_list_length (children), ==, 1);
    g_assert_true (GTK_IS_LABEL (children->data));
  }
  ln_window_hide (f->window);

  /* Back to the grid: the launcher of 2.4.0. */
  apply (f, "view", "grid", 0);
  apply (f, "columns", NULL, 5);
  apply (f, "icon-size", NULL, 48);
  g_assert_false (has_class (ln_window_get_card (f->window), "caramos-ln-list"));
  open_it (f);
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, LN_RECENT + 4);
}

/* groups = sidebar: the groups in a column, "Mở gần đây" first and chosen; a click shows one group's apps; a search
 * hides the column; show-recent = false leaves "Mở gần đây" out. */
static void
test_sidebar (Fixture *f, gconstpointer data)
{
  GtkWidget *sidebar;
  g_autoptr (GList) buttons = NULL;
  LnFolder *accessories = f->model->folders->pdata[2];

  g_assert_null (ln_window_get_sidebar (f->window));
  apply (f, "groups", "sidebar", 0);
  open_it (f);
  sidebar = ln_window_get_sidebar (f->window);
  g_assert_nonnull (sidebar);
  g_assert_true (has_class (sidebar, "caramos-ln-sidebar"));
  buttons = gtk_container_get_children (GTK_CONTAINER (sidebar));
  g_assert_cmpuint (g_list_length (buttons), ==, 1 + f->model->folders->len);
  g_assert_cmpstr (gtk_button_get_label (GTK_BUTTON (buttons->data)), ==, "Recently opened");
  g_assert_true (has_class (buttons->data, "selected"));
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, LN_RECENT);

  gtk_button_clicked (GTK_BUTTON (g_list_nth_data (buttons, 3)));
  flush ();
  g_assert_cmpstr (gtk_button_get_label (GTK_BUTTON (g_list_nth_data (buttons, 3))), ==, accessories->name);
  g_assert_true (has_class (g_list_nth_data (buttons, 3), "selected"));
  g_assert_false (has_class (buttons->data, "selected"));
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, accessories->apps->len);
  g_assert_cmpstr (tile_id (f, 0), ==, ((LnApp *) accessories->apps->pdata[0])->id);

  /* Another group, then this one again: its tiles whole (they were in the grid that went). */
  gtk_button_clicked (GTK_BUTTON (g_list_nth_data (buttons, 2)));
  flush ();
  gtk_button_clicked (GTK_BUTTON (g_list_nth_data (buttons, 3)));
  flush ();
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, accessories->apps->len);
  for (guint i = 0; i < accessories->apps->len; i++)
    g_assert_nonnull (gtk_bin_get_child (GTK_BIN (tile (f, i))));

  /* A search: every app that matches on the right, no group chosen; then the group again. */
  type (f, "tep");
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 3);
  for (GList *l = buttons; l != NULL; l = l->next)
    g_assert_false (has_class (l->data, "selected"));
  type (f, "");
  g_assert_true (has_class (g_list_nth_data (buttons, 3), "selected"));
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, accessories->apps->len);
  /* A group clicked while searching ends the search. */
  type (f, "tep");
  gtk_button_clicked (GTK_BUTTON (g_list_nth_data (buttons, 1)));
  flush ();
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
  g_assert_cmpstr (gtk_entry_get_text (GTK_ENTRY (ln_window_get_entry (f->window))), ==, "");
  g_assert_true (has_class (g_list_nth_data (buttons, 1), "selected"));
  ln_window_hide (f->window);

  apply (f, "show-recent", NULL, 0); /* not a bool: the default (shown) */
  g_assert_true (ln_window_get_settings (f->window)->show_recent);
  {
    LnSettings s = *ln_window_get_settings (f->window);

    s.show_recent = FALSE;
    ln_window_set_settings (f->window, &s);
  }
  open_it (f);
  g_list_free (g_steal_pointer (&buttons));
  buttons = gtk_container_get_children (GTK_CONTAINER (ln_window_get_sidebar (f->window)));
  g_assert_cmpuint (g_list_length (buttons), ==, f->model->folders->len);
  g_assert_true (has_class (buttons->data, "selected"));
  g_assert_cmpstr (tile_id (f, 0), ==, ((LnApp *) ((LnFolder *) f->model->folders->pdata[0])->apps->pdata[0])->id);
}

/* pins over the folders (launcher-6, owner 22/12: the square groups, and well-known apps pinned over them): two rows at
 * most, the apps the menu has in the pins' order, then the folders; an app may be in "Mở gần đây" too. */
static void
test_pinned (Fixture *f, gconstpointer data)
{
  LnSettings s = *ln_window_get_settings (f->window);

  g_strlcpy (s.pins, "missing.desktop,missing.desktop|nemo.desktop,calc.desktop", sizeof s.pins);
  s.show_recent = FALSE;
  ln_window_set_settings (f->window, &s);
  open_it (f);
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 2 + f->model->folders->len);
  g_assert_cmpstr (tile_id (f, 0), ==, "nemo.desktop");
  g_assert_cmpstr (tile_id (f, 1), ==, "calc.desktop");
  g_assert_cmpstr (tile_id (f, 2), ==, "caramos");
  /* A folder and back, a search and back: the pins are still there. */
  type (f, "tep");
  type (f, "");
  g_assert_cmpstr (tile_id (f, 0), ==, "nemo.desktop");
  g_assert_nonnull (gtk_bin_get_child (GTK_BIN (tile (f, 0))));
  ln_window_hide (f->window);

  s.show_recent = TRUE;
  s.columns = 1;
  ln_window_set_settings (f->window, &s);
  open_it (f);
  g_assert_cmpstr (tile_id (f, 1), ==, "calc.desktop"); /* two rows of one */
  g_assert_cmpstr (tile_id (f, 2), ==, "calc.desktop"); /* "Mở gần đây" */
  ln_window_hide (f->window);

  s.pins[0] = '\0';
  ln_window_set_settings (f->window, &s);
  open_it (f);
  g_assert_cmpstr (tile_id (f, 0), ==, "calc.desktop");
  g_assert_cmpstr (tile_id (f, 1), ==, "nemo.desktop"); /* "Mở gần đây" alone */
}

/* A right click's "Unpin" and "Pin to the top": the account's own list from then on, kept in a file, at the next opening
 * too; every app of it shows, however many rows. */
static void
test_pin_menu (Fixture *f, gconstpointer data)
{
  LnSettings s = *ln_window_get_settings (f->window);
  g_autofree char *path = g_build_filename (g_get_user_config_dir (), "caramos", "menu-pins", NULL);
  g_autofree char *text = NULL;

  g_unlink (path);
  g_strlcpy (s.pins, "nemo.desktop,calc.desktop", sizeof s.pins);
  s.show_recent = FALSE;
  ln_window_set_settings (f->window, &s);
  open_it (f);
  g_assert_true (ln_window_is_pinned (f->window, "calc.desktop"));
  ln_window_toggle_pin (f->window, "calc.desktop");
  flush ();
  g_assert_false (ln_window_is_pinned (f->window, "calc.desktop"));
  g_assert_cmpstr (tile_id (f, 0), ==, "nemo.desktop");
  g_assert_cmpstr (tile_id (f, 1), ==, "caramos");
  ln_window_toggle_pin (f->window, "caramos-app-center.desktop");
  flush ();
  g_assert_cmpstr (tile_id (f, 1), ==, "caramos-app-center.desktop");
  g_assert_true (g_file_get_contents (path, &text, NULL, NULL));
  g_assert_cmpstr (text, ==, "nemo.desktop\ncaramos-app-center.desktop\n");
  ln_window_hide (f->window);

  /* One column: the look's list would stop at two; the account's shows whole. An empty one leaves no section. */
  ln_window_toggle_pin (f->window, "calc.desktop");
  s.columns = 1;
  ln_window_set_settings (f->window, &s);
  open_it (f);
  g_assert_cmpstr (tile_id (f, 2), ==, "calc.desktop");
  ln_window_toggle_pin (f->window, "nemo.desktop");
  ln_window_toggle_pin (f->window, "caramos-app-center.desktop");
  ln_window_toggle_pin (f->window, "calc.desktop");
  flush ();
  g_assert_cmpstr (tile_id (f, 0), ==, "caramos");
  g_assert_cmpint (g_unlink (path), ==, 0);
}

/* pins with groups = sidebar (launcher-6): "Đã ghim" heads the column and is what every opening shows, the
 * apps the menu has in the pins' order, the first alternative it has; the bubble is as tall as that. */
static void
test_sidebar_pinned (Fixture *f, gconstpointer data)
{
  g_autoptr (GList) buttons = NULL;
  int height;

  apply (f, "groups", "sidebar", 0);
  apply (f, "pins", "missing.desktop,missing.desktop|nemo.desktop,calc.desktop", 0);
  open_it (f);
  buttons = gtk_container_get_children (GTK_CONTAINER (ln_window_get_sidebar (f->window)));
  g_assert_cmpuint (g_list_length (buttons), ==, 2 + f->model->folders->len);
  g_assert_cmpstr (gtk_button_get_label (GTK_BUTTON (buttons->data)), ==, "Pinned");
  g_assert_cmpstr (gtk_button_get_label (GTK_BUTTON (buttons->next->data)), ==, "Recently opened");
  g_assert_true (has_class (buttons->data, "selected"));
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, 2);
  g_assert_cmpstr (tile_id (f, 0), ==, "nemo.desktop");
  g_assert_cmpstr (tile_id (f, 1), ==, "calc.desktop");
  gtk_window_get_size (GTK_WINDOW (ln_window_get_widget (f->window)), NULL, &height);
  g_assert_cmpint (height, >=, LN_MIN_HEIGHT);
  g_assert_cmpint (height, <, LN_HEIGHT);

  /* Another group, a search and back; the next opening is on the pins again. */
  gtk_button_clicked (GTK_BUTTON (g_list_nth_data (buttons, 2)));
  flush ();
  g_assert_false (has_class (buttons->data, "selected"));
  type (f, "tep");
  type (f, "");
  g_assert_true (has_class (g_list_nth_data (buttons, 2), "selected"));
  ln_window_hide (f->window);
  open_it (f);
  g_assert_true (has_class (buttons->data, "selected"));
  g_assert_cmpstr (tile_id (f, 0), ==, "nemo.desktop");
  ln_window_hide (f->window);

  /* No pin on the computer, then none given: no such group. */
  apply (f, "pins", "missing.desktop", 0);
  open_it (f);
  g_list_free (g_steal_pointer (&buttons));
  buttons = gtk_container_get_children (GTK_CONTAINER (ln_window_get_sidebar (f->window)));
  g_assert_cmpstr (gtk_button_get_label (GTK_BUTTON (buttons->data)), ==, "Recently opened");
}

/* groups = sidebar with show-recent = false from the start (CaramOS Looks writes both before the first opening): the
 * first group shows its apps, and again when chosen after another group. */
static void
test_sidebar_without_recent (Fixture *f, gconstpointer data)
{
  LnFolder *first = f->model->folders->pdata[0];
  g_autoptr (GList) buttons = NULL;
  LnSettings s = *ln_window_get_settings (f->window);

  s.groups = LN_GROUPS_SIDEBAR;
  s.show_recent = FALSE;
  ln_window_set_settings (f->window, &s);
  open_it (f);
  buttons = gtk_container_get_children (GTK_CONTAINER (ln_window_get_sidebar (f->window)));
  g_assert_cmpstr (gtk_button_get_label (GTK_BUTTON (buttons->data)), ==, first->name);
  g_assert_true (has_class (buttons->data, "selected"));
  for (int round = 0; round < 2; round++)
    {
      g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, first->apps->len);
      for (guint i = 0; i < first->apps->len; i++)
        {
          g_assert_cmpstr (tile_id (f, i), ==, ((LnApp *) first->apps->pdata[i])->id);
          /* A tile destroyed with the grid it was in is an empty button: still listed, nothing drawn. */
          g_assert_true (gtk_widget_is_drawable (tile (f, i)));
          g_assert_nonnull (gtk_bin_get_child (GTK_BIN (tile (f, i))));
        }
      gtk_button_clicked (GTK_BUTTON (g_list_nth_data (buttons, 1)));
      flush ();
      g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==,
                        ((LnFolder *) f->model->folders->pdata[1])->apps->len);
      gtk_button_clicked (GTK_BUTTON (buttons->data));
      flush ();
    }
}

/* view = list without columns: one line an app across the bubble (launcher-3); columns still splits it (test_list). */
static void
test_list_one_column (Fixture *f, gconstpointer data)
{
  int width, height;

  apply (f, "view", "list", 0);
  open_it (f);
  g_assert_cmpint (ln_window_get_columns (f->window), ==, 1);
  g_assert_cmpint (columns_shown (f), ==, 1);
  gtk_widget_get_size_request (tile (f, 0), &width, &height);
  g_assert_cmpint (width, ==, LN_WIDTH - LN_GRID_INSET);
  /* Down goes to the next line, not five lines on. */
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Down, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 1);
  ln_window_hide (f->window);
  /* A grid without columns: five, as before. */
  apply (f, "view", "grid", 0);
  g_assert_cmpint (ln_window_get_columns (f->window), ==, LN_SETTINGS_COLUMNS_DEFAULT);
}

/* A sidebar button's words: its label, or the label after the icon (group-icons). */
static const char *
group_text (GtkWidget *button, const char **icon)
{
  GtkWidget *child = gtk_bin_get_child (GTK_BIN (button));
  g_autoptr (GList) parts = NULL;

  if (icon != NULL)
    *icon = NULL;
  if (GTK_IS_LABEL (child))
    return gtk_label_get_text (GTK_LABEL (child));
  parts = gtk_container_get_children (GTK_CONTAINER (child));
  g_assert_cmpuint (g_list_length (parts), ==, 2);
  g_assert_true (GTK_IS_IMAGE (parts->data));
  g_assert_cmpint (gtk_image_get_pixel_size (GTK_IMAGE (parts->data)), ==, 20);
  if (icon != NULL)
    gtk_image_get_icon_name (GTK_IMAGE (parts->data), icon, NULL);
  return gtk_label_get_text (GTK_LABEL (parts->next->data));
}

static char *ran;

/* NAME when the icon theme has it, else the folder the sidebar shows instead. */
static const char *
themed (const char *name)
{
  return gtk_icon_theme_has_icon (gtk_icon_theme_get_default (), name) ? name : "folder";
}

static gboolean
on_command (const char *const *argv, gpointer data)
{
  g_free (ran);
  ran = g_strjoinv (" ", (char **) argv);
  return TRUE;
}

/* The power row's button of the class NAME, or its Nth button (stack "buttons"). */
static GtkWidget *
power_button (Fixture *f, const char *page, int n, const char *name)
{
  GtkWidget *child = gtk_stack_get_child_by_name (GTK_STACK (ln_window_get_power (f->window)), page);
  g_autoptr (GList) buttons = gtk_container_get_children (GTK_CONTAINER (child));
  int i = 0;

  for (GList *l = buttons; l != NULL; l = l->next)
    if (GTK_IS_BUTTON (l->data) && (name != NULL ? has_class (l->data, name) : i++ == n))
      return l->data;
  g_assert_not_reached ();
}

static const char *
power_page (Fixture *f)
{
  return gtk_stack_get_visible_child_name (GTK_STACK (ln_window_get_power (f->window)));
}

/* The entries of the small menu, one a line. */
static char *
menu_text (Fixture *f)
{
  GString *text = g_string_new (NULL);
  GtkWidget *menu = ln_window_get_menu (f->window);
  g_autoptr (GList) items = menu != NULL ? gtk_container_get_children (GTK_CONTAINER (menu)) : NULL;

  for (GList *l = items; l != NULL; l = l->next)
    {
      const char *label = GTK_IS_LABEL (l->data) ? gtk_label_get_text (l->data) : NULL;

      if (!gtk_widget_get_visible (l->data))
        continue;
      if (label == NULL)
        {
          g_autoptr (GList) row = gtk_container_get_children (GTK_CONTAINER (gtk_bin_get_child (GTK_BIN (l->data))));

          label = gtk_label_get_text (g_list_last (row)->data);
        }
      g_string_append_printf (text, "%s%s", text->len > 0 ? "\n" : "", label);
    }
  return g_string_free (text, FALSE);
}

static void
check_menu (Fixture *f, const char *want)
{
  g_autofree char *text = menu_text (f);

  g_assert_cmpstr (text, ==, want);
}

/* GTK gives the menu its place with the next frame. */
static void
wait_for_menu (GtkWidget *menu)
{
  for (int i = 0; i < 6000 && (!gtk_widget_get_mapped (menu) || gtk_widget_get_allocated_width (menu) <= 1); i++)
    {
      g_usleep (5000);
      flush ();
    }
}

/* The menu is on screen, inside the bubble and 8 px from its sides at least, as launcher.js keeps it. */
static void
check_menu_inside (Fixture *f)
{
  GtkWidget *menu = ln_window_get_menu (f->window), *bubble = ln_window_get_card (f->window);
  int x, y;

  wait_for_menu (menu);
  g_assert_true (gtk_widget_get_mapped (menu));
  g_assert_true (gtk_widget_get_child_visible (gtk_widget_get_parent (menu)));
  gtk_widget_translate_coordinates (menu, bubble, 0, 0, &x, &y);
  g_assert_cmpint (x, >=, 8);
  g_assert_cmpint (y, >=, 8);
  g_assert_cmpint (x + gtk_widget_get_allocated_width (menu), <=, gtk_widget_get_allocated_width (bubble) - 8);
  g_assert_cmpint (y + gtk_widget_get_allocated_height (menu), <=, gtk_widget_get_allocated_height (bubble) - 8);
}

/* The mouse's BUTTON pressed and let go on the button ON at X, half way down, as X11 brings it: through GTK's main loop,
 * so what the window catches before the button counts too. */
static void
mouse (GtkWidget *on, guint button, int x)
{
  for (int i = 0; i < 2; i++)
    {
      GdkEvent *event = gdk_event_new (i == 0 ? GDK_BUTTON_PRESS : GDK_BUTTON_RELEASE);

      event->button.window = g_object_ref (gtk_button_get_event_window (GTK_BUTTON (on)));
      event->button.button = button;
      event->button.x = x;
      event->button.y = gtk_widget_get_allocated_height (on) / 2;
      gdk_event_set_device (event, gdk_seat_get_pointer (gdk_display_get_default_seat (gtk_widget_get_display (on))));
      gtk_main_do_event (event);
      gdk_event_free (event);
      flush ();
    }
}

/* A right click on the app ID, tile INDEX, 5 px from its right side: its menu is inside the bubble. */
static void
check_right_click (Fixture *f, const char *id, guint index)
{
  GtkWidget *on = tile (f, index);

  g_assert_cmpstr (tile_id (f, index), ==, id);
  mouse (on, GDK_BUTTON_SECONDARY, gtk_widget_get_allocated_width (on) - 5);
  check_menu_inside (f);
  key (f, GDK_KEY_Escape, 0);
  g_assert_null (ln_window_get_menu (f->window));
}

/* A press beside the open menu only closes it, as on Cinnamon: on a folder it opened the folder too (VM 24/12). */
static void
check_press_beside_the_menu (Fixture *f)
{
  guint index = 0;
  GtkWidget *folder;

  while (g_object_get_data (G_OBJECT (tile (f, index)), "ln-folder") == NULL)
    index++;
  folder = tile (f, index);
  mouse (tile (f, 0), GDK_BUTTON_SECONDARY, 5);
  g_assert_nonnull (ln_window_get_menu (f->window));
  mouse (folder, GDK_BUTTON_PRIMARY, 20);
  g_assert_null (ln_window_get_menu (f->window));
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
  g_assert_true (ln_window_is_open (f->window));
  mouse (folder, GDK_BUTTON_PRIMARY, 20); /* with no menu it opens */
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_FOLDER);
  key (f, GDK_KEY_Escape, 0);
  g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
}

static char *trusted;

static gboolean
on_trust (GFile *icon, GError **error)
{
  g_free (trusted);
  trusted = g_file_get_path (icon);
  return TRUE;
}

/* Presses the menu's entry N. */
static void
menu_click (Fixture *f, int n)
{
  g_autoptr (GList) items = gtk_container_get_children (GTK_CONTAINER (ln_window_get_menu (f->window)));

  for (GList *l = items; l != NULL; l = l->next)
    if (gtk_widget_get_visible (l->data) && n-- == 0) /* the N-th one that is shown */
      {
        gtk_button_clicked (GTK_BUTTON (l->data));
        break;
      }
  flush ();
}

/* A right click (the Menu key) on an app (H-1290, H-1291): the pin where the look has pins, its icon on the desktop
 * (executable, offered once), and Mint's program to uninstall it, which CaramOS guards. */
static void
test_app_menu (Fixture *f, gconstpointer data)
{
  LnSettings s = *ln_window_get_settings (f->window);
  g_autofree char *desktop = g_build_filename (g_get_user_config_dir (), "Desktop", NULL);
  g_autofree char *bin = g_build_filename (g_get_user_config_dir (), "bin", NULL);
  g_autofree char *program = g_build_filename (bin, "mint-remove-application", NULL);
  g_autofree char *dirs = g_build_filename (g_get_user_config_dir (), "user-dirs.dirs", NULL);
  g_autofree char *line = g_strdup_printf ("XDG_DESKTOP_DIR=\"%s\"\n", desktop);
  g_autofree char *icon = g_build_filename (desktop, "calc.desktop", NULL);
  g_autofree char *path = g_strdup (g_getenv ("PATH")), *with = g_strdup_printf ("%s:%s", bin, path);
  g_autofree char *want = NULL;
  LnApp *app;

  g_assert_cmpint (g_mkdir_with_parents (desktop, 0700), ==, 0);
  g_assert_cmpint (g_mkdir_with_parents (bin, 0700), ==, 0);
  g_assert_true (g_file_set_contents (dirs, line, -1, NULL));
  g_assert_true (g_file_set_contents (program, "#!/bin/sh\n", -1, NULL));
  g_assert_cmpint (g_chmod (program, 0755), ==, 0);
  g_reload_user_special_dirs_cache ();
  ln_window_set_command_hook (f->window, on_command, f);
  g_clear_pointer (&ran, g_free);

  open_it (f);
  key (f, GDK_KEY_Down, 0);
  g_assert_cmpstr (tile_id (f, 0), ==, "calc.desktop");
  key (f, GDK_KEY_Menu, 0);
  check_menu (f, "Add to the desktop"); /* no pins in this look, no program to uninstall with */
  key (f, GDK_KEY_Escape, 0);
  g_assert_null (ln_window_get_menu (f->window));
  g_assert_true (ln_window_is_open (f->window));

  /* An app in the last column, where the menu has no room to its right: GTK showed none there (VM 24/12). */
  check_right_click (f, "calc.desktop", 0);
  check_right_click (f, "xfce-settings-manager.desktop", 4);
  check_press_beside_the_menu (f);

  g_setenv ("PATH", with, TRUE);
  strcpy (s.pins, "nemo.desktop,calc.desktop");
  ln_window_set_settings (f->window, &s);
  open_it (f);
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Right, 0);
  g_assert_cmpstr (tile_id (f, 1), ==, "calc.desktop");
  key (f, GDK_KEY_Menu, 0);
  check_menu (f, "Unpin\nAdd to the desktop\nUninstall");
  /* The keys choose in the menu (Minor 1 of start-menu-review): Down, Down, Up, Down is the second entry. */
  ln_desktop_set_trust_hook (on_trust);
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Up, 0);
  key (f, GDK_KEY_Down, 0);
  g_assert_nonnull (ln_window_get_menu (f->window));
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 1);
  key (f, GDK_KEY_Return, 0);
  g_assert_null (ln_window_get_menu (f->window));
  g_assert_false (ln_window_is_open (f->window)); /* the new icon can be seen */
  g_assert_true (g_file_test (icon, G_FILE_TEST_IS_EXECUTABLE));
  g_assert_cmpstr (trusted, ==, icon);            /* Xfce runs it without asking (Minor 2) */
  ln_desktop_set_trust_hook (NULL);
  open_it (f);
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Right, 0);
  key (f, GDK_KEY_Menu, 0);
  check_menu (f, "Unpin\nUninstall");
  /* Another key only closes the menu: the choice behind it stays. */
  key (f, GDK_KEY_Left, 0);
  g_assert_null (ln_window_get_menu (f->window));
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 1);
  key (f, GDK_KEY_Menu, 0);
  app = ln_model_lookup (f->model, "calc.desktop");
  want = g_strdup_printf ("mint-remove-application %s", app->path);
  menu_click (f, 1);
  g_assert_cmpstr (ran, ==, want);
  g_assert_false (ln_window_is_open (f->window));

  /* An icon that cannot be written is told (Minor 4): a broken link has taken its name after the menu offered it (a
   * link and not a folder without rights, which root could write all the same). */
  g_assert_cmpint (g_unlink (icon), ==, 0);
  open_it (f);
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Right, 0);
  key (f, GDK_KEY_Menu, 0);
  check_menu (f, "Unpin\nAdd to the desktop\nUninstall");
  g_assert_cmpint (symlink ("/nonexistent/caramos-test", icon), ==, 0);
  g_clear_pointer (&ran, g_free);
  menu_click (f, 1);
  g_assert_nonnull (ran);
  g_assert_true (g_str_has_prefix (ran, "notify-send --icon=dialog-error The icon could not be put on the desktop "));
  g_assert_false (ln_window_is_open (f->window));
  g_assert_cmpint (g_unlink (icon), ==, 0);

  /* An account whose desktop is its home folder has none to put it on. */
  g_free (line);
  line = g_strdup_printf ("XDG_DESKTOP_DIR=\"%s\"\n", g_get_home_dir ());
  g_assert_true (g_file_set_contents (dirs, line, -1, NULL));
  g_reload_user_special_dirs_cache ();
  g_assert_null (ln_desktop_icon (app->path));
  g_setenv ("PATH", path, TRUE);
}

/* The power button at the search box's right end (H-1290): its menu, a question before the session ends, none beside
 * the bottom row of "Menu CaramOS" or in the Hyprland look. */
static void
test_power_menu (Fixture *f, gconstpointer data)
{
  LnSettings s = *ln_window_get_settings (f->window);
  GtkButton *power;

  ln_window_set_command_hook (f->window, on_command, f);
  g_clear_pointer (&ran, g_free);
  open_it (f);
  power = GTK_BUTTON (ln_window_get_power_button (f->window));
  gtk_button_clicked (power);
  flush ();
  check_menu (f, "Sleep\nRestart\nShut down\nLog out");
  /* While a menu is open no tile lights up under the pointer (the "ghost box" beside the question). */
  g_assert_true (gtk_style_context_has_class (gtk_widget_get_style_context (ln_window_get_widget (f->window)),
                                              "menu-open"));
  {
    GtkWidget *menu = ln_window_get_menu (f->window), *top = ln_window_get_widget (f->window);
    int x, y, bx, by;

    gint64 end = g_get_monotonic_time () + 30 * G_USEC_PER_SEC;

    /* Its right side on the button's, 4 px under it, as on Cinnamon. GTK lays a popover out at its next frame, which
     * flush() does not wait for: read before that, the menu was 607 px away. */
    for (;;)
      {
        gtk_widget_translate_coordinates (menu, top, gtk_widget_get_allocated_width (menu), 0, &x, &y);
        gtk_widget_translate_coordinates (GTK_WIDGET (power), top, gtk_widget_get_allocated_width (GTK_WIDGET (power)),
                                          gtk_widget_get_allocated_height (GTK_WIDGET (power)), &bx, &by);
        if ((ABS (x - bx) <= 1 && ABS (y - by - 4) <= 1) || g_get_monotonic_time () > end)
          break;
        g_usleep (5000);
        flush ();
      }
    g_assert_cmpint (ABS (x - bx), <=, 1);
    g_assert_cmpint (ABS (y - by - 4), <=, 1);
  }
  gtk_button_clicked (power);
  flush ();
  g_assert_null (ln_window_get_menu (f->window));
  g_assert_false (gtk_style_context_has_class (gtk_widget_get_style_context (ln_window_get_widget (f->window)),
                                               "menu-open"));

  for (int i = 1; i < 4; i++)
    {
      static const char *const asks[] = { NULL, "Restart now?\nRestart\nCancel", "Shut down now?\nShut down\nCancel",
                                          "Log out now?\nLog out\nCancel" };
      static const char *const runs[] = { NULL, "xfce4-session-logout --reboot", "xfce4-session-logout --halt",
                                          "xfce4-session-logout --logout" };

      gtk_button_clicked (power);
      flush ();
      menu_click (f, i);
      check_menu (f, asks[i]);
      if (i == 1)
        {
          /* The session manager's answer that a program has something unsaved: a line more, and still all inside. */
          g_autoptr (GList) items = gtk_container_get_children (GTK_CONTAINER (ln_window_get_menu (f->window)));

          gtk_widget_show (g_list_nth_data (items, 1));
          check_menu (f, "Restart now?\nAn app is busy or has unsaved work. What is not saved will be lost.\nRestart\nCancel");
          check_menu_inside (f);
          gtk_widget_hide (g_list_nth_data (items, 1));
        }
      g_assert_true (gtk_style_context_has_class (gtk_widget_get_style_context (ln_window_get_widget (f->window)),
                                                  "menu-open"));
      g_assert_null (ran);
      key (f, GDK_KEY_Escape, 0); /* back to the entries, then out of the menu; the launcher stays */
      flush ();
      check_menu (f, "Sleep\nRestart\nShut down\nLog out");
      key (f, GDK_KEY_Escape, 0);
      g_assert_null (ln_window_get_menu (f->window));
      g_assert_true (ln_window_is_open (f->window));
      gtk_button_clicked (power);
      flush ();
      menu_click (f, i);
      menu_click (f, 2);
      g_assert_null (ln_window_get_menu (f->window));
      g_assert_null (ran);
      g_assert_true (ln_window_is_open (f->window));
      for (int tries = 0; tries < 20; tries++)
        {
          gint64 asked = g_get_monotonic_time ();

          gtk_button_clicked (power);
          flush ();
          menu_click (f, i);
          menu_click (f, 1); /* a double click on "Restart" reaches the question's button too */
          if (ran == NULL || g_get_monotonic_time () - asked < 400 * 1000)
            break;
          g_clear_pointer (&ran, g_free); /* a busy computer: too slow for a double click, so once more */
          open_it (f);
        }
      g_assert_null (ran);
      g_usleep (450 * 1000);
      menu_click (f, 1);
      g_assert_cmpstr (ran, ==, runs[i]);
      g_assert_false (ln_window_is_open (f->window));
      g_clear_pointer (&ran, g_free);
      open_it (f);
    }
  gtk_button_clicked (power);
  flush ();
  menu_click (f, 0);
  g_assert_cmpstr (ran, ==, "xfce4-session-logout --suspend");

  s.square = TRUE;
  ln_window_set_settings (f->window, &s);
  open_it (f);
  g_assert_null (ln_window_get_power_button (f->window));
  s.square = FALSE;
  s.power_buttons = TRUE;
  ln_window_set_settings (f->window, &s);
  open_it (f);
  g_assert_null (ln_window_get_power_button (f->window));
}

/* Cinnamon's menu on Xfce (launcher-3): groups = sidebar, a grid of 4, the groups' icons, "Tất cả ứng dụng" first
 * and chosen at every opening, and Tắt máy, Đăng xuất, Khóa under the apps; the first two ask first. */
static void
test_cinnamenu (Fixture *f, gconstpointer data)
{
  LnSettings s = *ln_window_get_settings (f->window);
  g_autoptr (GList) buttons = NULL;
  const char *icon;
  LnFolder *office = NULL;
  guint office_at = 0;

  g_assert_false (s.group_icons);
  g_assert_cmpint (s.start_group, ==, LN_START_RECENT);
  g_assert_false (s.power_buttons);
  open_it (f);
  g_assert_null (ln_window_get_power (f->window));
  ln_window_hide (f->window);

  s.groups = LN_GROUPS_SIDEBAR;
  s.columns = 4;
  s.group_icons = TRUE;
  s.start_group = LN_START_ALL;
  s.power_buttons = TRUE;
  ln_window_set_settings (f->window, &s);
  ln_window_set_command_hook (f->window, on_command, f);
  open_it (f);
  buttons = gtk_container_get_children (GTK_CONTAINER (ln_window_get_sidebar (f->window)));
  g_assert_cmpuint (g_list_length (buttons), ==, 2 + f->model->folders->len);
  g_assert_cmpstr (group_text (buttons->data, &icon), ==, "All applications");
  g_assert_cmpstr (icon, ==, themed ("applications-other"));
  g_assert_true (has_class (buttons->data, "selected"));
  g_assert_cmpstr (group_text (buttons->next->data, &icon), ==, "Recently opened");
  g_assert_cmpstr (icon, ==, themed ("document-open-recent"));
  for (guint i = 0; i < f->model->folders->len; i++)
    if (g_strcmp0 (((LnFolder *) f->model->folders->pdata[i])->id, "xfce-office") == 0)
      {
        office = f->model->folders->pdata[i];
        office_at = 2 + i;
      }
  g_assert_nonnull (office);
  g_assert_cmpstr (group_text (g_list_nth_data (buttons, office_at), &icon), ==, office->name);
  g_assert_cmpstr (icon, ==, themed ("applications-office"));
  /* Every app by name, four to a row, no "Mở gần đây". */
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, f->model->apps->len);
  g_assert_cmpint (columns_shown (f), ==, 4);
  for (guint i = 0; i < f->model->apps->len; i++)
    g_assert_cmpstr (tile_id (f, i), ==, ((LnApp *) f->model->apps->pdata[i])->id);

  /* Another group; the next opening is on every app again. */
  gtk_button_clicked (GTK_BUTTON (buttons->next->data));
  flush ();
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, LN_RECENT);
  ln_window_hide (f->window);
  open_it (f);
  g_assert_true (has_class (buttons->data, "selected"));
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, f->model->apps->len);
  /* Opened again on the same group: its grid is not built again (an opening took 100-200 ms without a GPU); after a
   * search, which borrows the tiles, every tile is back in it. */
  {
    GtkWidget *grid = gtk_widget_get_parent (ln_window_get_tiles (f->window)->pdata[0]);

    ln_window_hide (f->window);
    open_it (f);
    g_assert_true (gtk_widget_get_parent (ln_window_get_tiles (f->window)->pdata[0]) == grid);
    g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, f->model->apps->len);
    type (f, "a");
    g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_SEARCH);
    type (f, "");
    g_assert_cmpint (ln_window_get_view (f->window), ==, LN_VIEW_HOME);
    g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, f->model->apps->len);
    for (guint i = 0; i < f->model->apps->len; i++)
      {
        GtkWidget *parent = gtk_widget_get_parent (ln_window_get_tiles (f->window)->pdata[i]);

        g_assert_nonnull (parent);
        g_assert_true (gtk_widget_is_ancestor (parent, ln_window_get_widget (f->window)));
        g_assert_cmpstr (tile_id (f, i), ==, ((LnApp *) f->model->apps->pdata[i])->id);
      }
  }

  /* Khóa: at once. */
  g_assert_cmpstr (power_page (f), ==, "buttons");
  gtk_button_clicked (GTK_BUTTON (power_button (f, "buttons", 2, NULL)));
  flush ();
  g_assert_cmpstr (ran, ==, "xflock4");
  g_assert_false (ln_window_is_open (f->window));

  /* Tắt máy: a question first; Esc takes it back and the launcher stays. */
  g_clear_pointer (&ran, g_free);
  open_it (f);
  gtk_button_clicked (GTK_BUTTON (power_button (f, "buttons", 0, NULL)));
  flush ();
  g_assert_cmpstr (power_page (f), ==, "question");
  g_assert_null (ran);
  key (f, GDK_KEY_Escape, 0);
  g_assert_cmpstr (power_page (f), ==, "buttons");
  g_assert_true (ln_window_is_open (f->window));
  gtk_button_clicked (GTK_BUTTON (power_button (f, "buttons", 0, NULL)));
  flush ();
  gtk_button_clicked (GTK_BUTTON (power_button (f, "question", 0, "caramos-ln-power-yes")));
  flush ();
  g_assert_cmpstr (ran, ==, "xfce4-session-logout --halt");
  g_assert_false (ln_window_is_open (f->window));

  /* Đăng xuất, asked and then not wanted (Hủy); then wanted. A question left open is gone at the next opening. */
  g_clear_pointer (&ran, g_free);
  open_it (f);
  g_assert_cmpstr (power_page (f), ==, "buttons");
  gtk_button_clicked (GTK_BUTTON (power_button (f, "buttons", 1, NULL)));
  flush ();
  g_assert_cmpstr (power_page (f), ==, "question");
  gtk_button_clicked (GTK_BUTTON (power_button (f, "question", 0, NULL)));
  flush ();
  g_assert_cmpstr (power_page (f), ==, "buttons");
  gtk_button_clicked (GTK_BUTTON (power_button (f, "buttons", 1, NULL)));
  flush ();
  ln_window_hide (f->window);
  flush ();
  g_assert_null (ran);
  open_it (f);
  /* The fall may still run: the question goes when the window is gone, or at the latest when it opens again. */
  gtk_button_clicked (GTK_BUTTON (power_button (f, "buttons", 1, NULL)));
  flush ();
  gtk_button_clicked (GTK_BUTTON (power_button (f, "question", 0, "caramos-ln-power-yes")));
  flush ();
  g_assert_cmpstr (ran, ==, "xfce4-session-logout --logout");
  g_clear_pointer (&ran, g_free);

  /* Back to the defaults: no row, no icons, "Mở gần đây" first. */
  ln_settings_init (&s);
  s.groups = LN_GROUPS_SIDEBAR;
  ln_window_set_settings (f->window, &s);
  open_it (f);
  g_assert_null (ln_window_get_power (f->window));
  g_list_free (g_steal_pointer (&buttons));
  buttons = gtk_container_get_children (GTK_CONTAINER (ln_window_get_sidebar (f->window)));
  g_assert_cmpuint (g_list_length (buttons), ==, 1 + f->model->folders->len);
  g_assert_cmpstr (gtk_button_get_label (GTK_BUTTON (buttons->data)), ==, "Recently opened");
}

/* groups = flat: every app by name after "Mở gần đây", no folders; show-recent = false: the apps alone. */
static void
test_flat (Fixture *f, gconstpointer data)
{
  apply (f, "groups", "flat", 0);
  open_it (f);
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, LN_RECENT + f->model->apps->len);
  for (guint i = LN_RECENT; i < ln_window_get_tiles (f->window)->len; i++)
    g_assert_nonnull (g_object_get_data (G_OBJECT (tile (f, i)), "ln-app"));
  g_assert_cmpstr (tile_id (f, LN_RECENT), ==, ((LnApp *) f->model->apps->pdata[0])->id);
  ln_window_hide (f->window);
  {
    LnSettings s = *ln_window_get_settings (f->window);

    s.show_recent = FALSE;
    ln_window_set_settings (f->window, &s);
  }
  open_it (f);
  g_assert_cmpuint (ln_window_get_tiles (f->window)->len, ==, f->model->apps->len);
}

/* A change while it is open closes it at once and builds it again: the next opening has the new columns. The place
 * and the opacity change nothing inside. */
static void
test_change_while_open (Fixture *f, gconstpointer data)
{
  GPtrArray *before;

  open_it (f);
  apply (f, "columns", NULL, 3);
  g_assert_false (ln_window_is_open (f->window));
  g_assert_false (gtk_widget_get_visible (ln_window_get_widget (f->window)));
  open_it (f);
  g_assert_cmpint (ln_window_get_columns (f->window), ==, 3);
  g_assert_cmpint (columns_shown (f), ==, 3);
  before = ln_window_get_tiles (f->window);
  {
    GtkWidget *first = tile (f, 0);

    g_object_ref (first);
    apply (f, "place", "center", 0);
    open_it (f);
    g_assert_true (ln_window_get_tiles (f->window) == before);
    g_assert_true (tile (f, 0) == first); /* not built again */
    g_object_unref (first);
  }
}

/* The bubble's glass (owner, 20/12), as launcher.js on Cinnamon: the blurred picture over the monitor as a zoomed
 * wallpaper, the part under the bubble; the colour over it at opacity %. The numbers are Cinnamon's for the same
 * screen (1280 x 800, a 1280 x 720 picture, the bubble at 8, 80: 1423 x 800 at -79, -80). At opacity 100, or with
 * no picture, the colour alone. */
static void
test_glass_css (void)
{
  GdkRectangle screen = { 0, 0, 1280, 800 }, right = { 1280, 0, 1920, 1080 };
  g_autofree char *css = ln_window_glass_css ("file:///w/glass.jpg", 1280, 720, &screen, 8, 80, 70, NULL);
  g_autofree char *second = ln_window_glass_css ("file:///w/glass.jpg", 1280, 720, &right, 1288, 300, 90, NULL);
  g_autofree char *none = ln_window_glass_css (NULL, 0, 0, &screen, 8, 80, 70, NULL);
  g_autofree char *solid = ln_window_glass_css ("file:///w/glass.jpg", 1280, 720, &screen, 8, 80, 100, NULL);

  g_assert_nonnull (strstr (css, ".caramos-ln-window .caramos-ln { background-color: rgb(247, 249, 247); "
                                 "background-image: linear-gradient(rgba(247, 249, 247, 0.700), "
                                 "rgba(247, 249, 247, 0.700)), url(\"file:///w/glass.jpg\"); "
                                 "background-size: auto, 1423px 800px; background-position: 0 0, -79px -80px;"));
  g_assert_nonnull (strstr (css, ".caramos-ln-window.dark .caramos-ln { background-color: rgb(30, 35, 32); "
                                 "background-image: linear-gradient(rgba(30, 35, 32, 0.700)"));
  g_assert_nonnull (strstr (second, "rgba(247, 249, 247, 0.900)"));
  g_assert_nonnull (strstr (second, "background-size: auto, 1920px 1080px; background-position: 0 0, -8px -300px;"));
  for (guint i = 0; i < 2; i++)
    {
      const char *alone = i == 0 ? none : solid;

      g_assert_null (strstr (alone, "url("));
      g_assert_nonnull (strstr (alone, ".caramos-ln-window .caramos-ln { background-color: rgb(247, 249, 247); "
                                       "background-image: none; }"));
      g_assert_nonnull (strstr (alone, ".caramos-ln-window.dark .caramos-ln { background-color: rgb(30, 35, 32); "
                                       "background-image: none; }"));
    }
}

/* Without a blurred picture the bubble is solid at any opacity, light and dark: nothing behind it shows through.
 * With one, the opened bubble lies on it. */
static void
test_glass (Fixture *f, gconstpointer data)
{
  GtkStyleContext *context = gtk_widget_get_style_context (ln_window_get_card (f->window));
  g_autofree char *dir = g_build_filename (g_get_user_config_dir (), "glass-test", NULL);
  g_autofree char *wall = g_build_filename (dir, "wall.png", NULL);
  g_autofree char *blur = g_build_filename (dir, "wall-blur.jpg", NULL);
  g_autoptr (GdkPixbuf) picture = gdk_pixbuf_new (GDK_COLORSPACE_RGB, FALSE, 8, 64, 36);
  g_autofree char *css = NULL;
  GdkRGBA *rgba = NULL;

  apply (f, "opacity", NULL, 80);
  ln_window_set_look (f->window, FALSE, FALSE);
  gtk_style_context_get (context, gtk_style_context_get_state (context), "background-color", &rgba, NULL);
  g_assert_cmpfloat_with_epsilon (rgba->alpha, 1.0, 0.002);
  g_assert_cmpfloat_with_epsilon (rgba->red, 247.0 / 255.0, 0.002);
  gdk_rgba_free (rgba);
  ln_window_set_look (f->window, TRUE, FALSE);
  gtk_style_context_get (context, gtk_style_context_get_state (context), "background-color", &rgba, NULL);
  g_assert_cmpfloat_with_epsilon (rgba->alpha, 1.0, 0.002);
  g_assert_cmpfloat_with_epsilon (rgba->red, 30.0 / 255.0, 0.002);
  gdk_rgba_free (rgba);
  ln_window_set_look (f->window, FALSE, FALSE);

  g_assert_cmpint (g_mkdir_with_parents (dir, 0700), ==, 0);
  gdk_pixbuf_fill (picture, 0x336699ff);
  g_assert_true (gdk_pixbuf_save (picture, wall, "png", NULL, NULL));
  g_assert_true (gdk_pixbuf_save (picture, blur, "jpeg", NULL, NULL));
  g_setenv ("CARAMOS_LN_WALLPAPER", wall, TRUE);
  open_it (f);
  css = ln_window_get_glass_css (f->window);
  g_setenv ("CARAMOS_LN_WALLPAPER", "", TRUE);
  g_assert_nonnull (css);
  /* GTK keeps the picture it read (as data:), under the colour at 80 %, light and dark. */
  g_assert_nonnull (strstr (css, "background-image: linear-gradient(rgba(247,249,247,0.8), "
                                 "rgba(247,249,247,0.8)), url("));
  g_assert_nonnull (strstr (css, "background-image: linear-gradient(rgba(30,35,32,0.8), "
                                 "rgba(30,35,32,0.8)), url("));
  g_assert_nonnull (strstr (css, "background-origin: border-box;"));
  gtk_style_context_get (context, gtk_style_context_get_state (context), "background-color", &rgba, NULL);
  g_assert_cmpfloat_with_epsilon (rgba->alpha, 1.0, 0.002);
  gdk_rgba_free (rgba);
  g_remove (wall);
  g_remove (blur);
  g_rmdir (dir);
}

/* "Khung bảng: Vuông, viền tím" (the Hyprland look, launcher-4): the bubble is the look's own ground, as on Cinnamon
 * (style.css: .caramos-ln-glass in HYBG), not CaramOS's green-grey; light and dark, with or without a picture.
 * Before 21/12 the glass's colour won and the Hyprland panel was #1e2320, Cinnamon's #1e1e2e. */
static void
test_glass_frame (Fixture *f, gconstpointer data)
{
  GtkStyleContext *context = gtk_widget_get_style_context (ln_window_get_card (f->window));
  g_autofree char *css = NULL;
  GdkRGBA *rgba = NULL;

  apply (f, "frame", "square", 0);
  apply (f, "frame-colors", "#1e1e2e,#b4befe,#5b4a8a,#cdd6f4,#a6adc8,#f38ba8,#28283b", 0);
  for (guint dark = 0; dark < 2; dark++)
    {
      ln_window_set_look (f->window, dark, FALSE);
      open_it (f);
      gtk_style_context_get (context, gtk_style_context_get_state (context), "background-color", &rgba, NULL);
      g_assert_cmpfloat_with_epsilon (rgba->alpha, 1.0, 0.002);
      g_assert_cmpfloat_with_epsilon (rgba->red, 30.0 / 255.0, 0.002);
      g_assert_cmpfloat_with_epsilon (rgba->green, 30.0 / 255.0, 0.002);
      g_assert_cmpfloat_with_epsilon (rgba->blue, 46.0 / 255.0, 0.002);
      gdk_rgba_free (rgba);
      ln_window_hide (f->window);
      flush ();
    }
  css = ln_window_glass_css ("file:///w/glass.jpg", 1280, 720, &(GdkRectangle){ 0, 0, 1280, 800 }, 8, 80, 70,
                             "#1e1e2e");
  g_assert_nonnull (strstr (css, ".caramos-ln-window .caramos-ln { background-color: rgb(30, 30, 46); "
                                 "background-image: linear-gradient(rgba(30, 30, 46, 0.700)"));
  g_assert_nonnull (strstr (css, ".caramos-ln-window.dark .caramos-ln { background-color: rgb(30, 30, 46); "));
  ln_window_set_look (f->window, FALSE, FALSE);
}

static GdkRGBA
colour_of (GtkWidget *widget, const char *property)
{
  GtkStyleContext *context = gtk_widget_get_style_context (widget);
  GdkRGBA *rgba = NULL, copy;

  gtk_style_context_get (context, gtk_style_context_get_state (context), property, &rgba, NULL);
  copy = *rgba;
  gdk_rgba_free (rgba);
  return copy;
}

static char *
family_of (GtkWidget *widget)
{
  GtkStyleContext *context = gtk_widget_get_style_context (widget);
  PangoFontDescription *font = NULL;
  char *family;

  gtk_style_context_get (context, gtk_style_context_get_state (context), "font", &font, NULL);
  family = g_strdup (pango_font_description_get_family (font));
  pango_font_description_free (font);
  return family;
}

/* launcher-2: the chosen tile outlined, the bubble's line, the font; all back as before when taken away. */
static void
test_looks (Fixture *f, gconstpointer data)
{
  GtkWidget *card = ln_window_get_card (f->window);
  GdkRGBA rgba;
  g_autofree char *family = NULL, *mono = NULL;

  open_it (f);
  key (f, GDK_KEY_Down, 0);
  g_assert_cmpint (ln_window_get_selected (f->window), ==, 0);
  rgba = colour_of (tile (f, 0), "background-color");
  g_assert_cmpfloat_with_epsilon (rgba.red, 214.0 / 255.0, 0.002); /* #d6eadc */
  g_assert_cmpfloat_with_epsilon (rgba.alpha, 1, 0.002);
  rgba = colour_of (card, "border-top-color");
  g_assert_cmpfloat_with_epsilon (rgba.alpha, 0.08, 0.002);
  family = family_of (tile (f, 0));

  apply (f, "select-color", "#2b6a44", 0);
  apply (f, "select", "outline", 0);
  g_assert_false (ln_window_is_open (f->window)); /* a change closes it */
  open_it (f);
  key (f, GDK_KEY_Down, 0);
  rgba = colour_of (tile (f, 0), "background-color");
  g_assert_cmpfloat_with_epsilon (rgba.alpha, 0, 0.002);
  rgba = colour_of (card, "border-top-color");
  g_assert_cmpfloat_with_epsilon (rgba.alpha, 0.08, 0.002); /* the border keeps its line */

  apply (f, "border", "accent", 0);
  rgba = colour_of (card, "border-top-color");
  g_assert_cmpfloat_with_epsilon (rgba.red, 0x2b / 255.0, 0.002);
  g_assert_cmpfloat_with_epsilon (rgba.green, 0x6a / 255.0, 0.002);
  g_assert_cmpfloat_with_epsilon (rgba.alpha, 1, 0.002);
  apply (f, "select-color", "", 0); /* the theme's accent */
  rgba = colour_of (card, "border-top-color");
  g_assert_cmpfloat_with_epsilon (rgba.alpha, 1, 0.002);
  g_assert_false (fabs (rgba.red - 0x2b / 255.0) < 0.002 && fabs (rgba.green - 0x6a / 255.0) < 0.002);
  apply (f, "border", "none", 0);
  rgba = colour_of (card, "border-top-color");
  g_assert_cmpfloat_with_epsilon (rgba.alpha, 0, 0.002);
  {
    GtkStyleContext *context = gtk_widget_get_style_context (card);
    GtkBorder border;

    gtk_style_context_get_border (context, gtk_style_context_get_state (context), &border);
    g_assert_cmpint (border.top, ==, 1); /* still 1 px, see-through: the same size */
  }

  apply (f, "font", "Noto Sans Mono", 0);
  mono = family_of (tile (f, 0));
  g_assert_cmpstr (mono, ==, "Noto Sans Mono");

  /* Every launcher-2 setting taken away: the launcher of before. */
  for (const char *const *name = (const char *const[]) { "select", "border", "select-color", "font", NULL }; *name; name++)
    {
      LnSettings s = *ln_window_get_settings (f->window);

      ln_settings_set (&s, *name, NULL);
      ln_window_set_settings (f->window, &s);
      flush ();
    }
  open_it (f);
  key (f, GDK_KEY_Down, 0);
  rgba = colour_of (tile (f, 0), "background-color");
  g_assert_cmpfloat_with_epsilon (rgba.red, 214.0 / 255.0, 0.002);
  rgba = colour_of (card, "border-top-color");
  g_assert_cmpfloat_with_epsilon (rgba.alpha, 0.08, 0.002);
  g_clear_pointer (&mono, g_free);
  mono = family_of (tile (f, 0));
  g_assert_cmpstr (mono, ==, family);
}

/* launcher-2: what the Start button shows. */
static void
test_button (void)
{
  GtkWidget *image, *label;
  GtkWidget *box = g_object_ref_sink (ln_button_box_new (&image, &label));

  g_assert_cmpint (ln_button_style_parse (NULL), ==, LN_BUTTON_ICON);
  g_assert_cmpint (ln_button_style_parse ("icon"), ==, LN_BUTTON_ICON);
  g_assert_cmpint (ln_button_style_parse ("text"), ==, LN_BUTTON_TEXT);
  g_assert_cmpint (ln_button_style_parse ("icon-text"), ==, LN_BUTTON_ICON_TEXT);
  g_assert_cmpint (ln_button_style_parse ("Text"), ==, LN_BUTTON_ICON);
  g_assert_cmpstr (gtk_widget_get_name (label), ==, "caramos-launcher-label");
  g_assert_true (has_class (label, "caramos-launcher-label"));
  /* As it is built: the icon alone. */
  g_assert_true (gtk_widget_get_visible (image));
  g_assert_false (gtk_widget_get_visible (label));

  g_assert_false (ln_button_show (image, label, LN_BUTTON_ICON, "Bắt đầu")); /* icon: the title is not shown */
  g_assert_true (gtk_widget_get_visible (image));
  g_assert_false (gtk_widget_get_visible (label));
  g_assert_true (ln_button_show (image, label, LN_BUTTON_TEXT, "Bắt đầu"));
  g_assert_false (gtk_widget_get_visible (image));
  g_assert_true (gtk_widget_get_visible (label));
  g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (label)), ==, "Bắt đầu");
  g_assert_true (ln_button_show (image, label, LN_BUTTON_ICON_TEXT, "Ứng dụng"));
  g_assert_true (gtk_widget_get_visible (image));
  g_assert_true (gtk_widget_get_visible (label));
  g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (label)), ==, "Ứng dụng");
  /* No words: the icon alone, whatever the style. */
  g_assert_false (ln_button_show (image, label, LN_BUTTON_TEXT, ""));
  g_assert_true (gtk_widget_get_visible (image));
  g_assert_false (gtk_widget_get_visible (label));
  g_assert_false (ln_button_show (image, label, LN_BUTTON_ICON_TEXT, NULL));
  g_assert_true (gtk_widget_get_visible (image));
  g_assert_false (gtk_widget_get_visible (label));
  g_object_unref (box);
}

/* A square picture of one colour, written over the file that is there: the icon theme sees no change of its folder. */
static void
write_icon (const char *path, guint32 rgba)
{
  g_autoptr (GdkPixbuf) pixbuf = gdk_pixbuf_new (GDK_COLORSPACE_RGB, TRUE, 8, 64, 64);
  g_autofree char *data = NULL;
  gsize size;
  FILE *file;

  gdk_pixbuf_fill (pixbuf, rgba);
  g_assert_true (gdk_pixbuf_save_to_buffer (pixbuf, &data, &size, "png", NULL, NULL));
  file = g_fopen (path, "wb");
  g_assert_nonnull (file);
  g_assert_cmpuint (fwrite (data, 1, size, file), ==, size);
  fclose (file);
}

/* Red minus blue in the middle of a tile's icon, as the tile draws it. */
static int
redness (GtkWidget *tile, GtkWidget *image)
{
  cairo_surface_t *surface = cairo_image_surface_create (CAIRO_FORMAT_ARGB32, gtk_widget_get_allocated_width (tile),
                                                         gtk_widget_get_allocated_height (tile));
  cairo_t *cr = cairo_create (surface);
  const guchar *pixel;
  int x, y, red;

  gtk_widget_draw (tile, cr);
  cairo_surface_flush (surface);
  g_assert_true (gtk_widget_translate_coordinates (image, tile, gtk_widget_get_allocated_width (image) / 2,
                                                   gtk_widget_get_allocated_height (image) / 2, &x, &y));
  pixel = cairo_image_surface_get_data (surface) + y * cairo_image_surface_get_stride (surface) + x * 4;
  red = pixel[2] - pixel[0];
  cairo_destroy (cr);
  cairo_surface_destroy (surface);
  return red;
}

static void
find_image (GtkWidget *widget, gpointer data)
{
  GtkWidget **image = data;

  if (GTK_IS_IMAGE (widget) && *image == NULL)
    *image = widget;
  else if (GTK_IS_CONTAINER (widget))
    gtk_container_forall (GTK_CONTAINER (widget), find_image, data);
}

/* The icons are read a few seconds after the apps, not by the first opening, which held its first frame for all of
 * them (23/12: 260 of 617 ms on a 2-CPU VM). The icon's file turns blue after that; the opening still shows red. */
static void
test_icons_before_opening (Fixture *f, gconstpointer data)
{
  GtkIconTheme *theme = gtk_icon_theme_get_default ();
  g_autofree char *dir = g_dir_make_tmp ("ln-icons-XXXXXX", NULL);
  g_autofree char *apps = g_build_filename (dir, "hicolor/48x48/apps", NULL);
  g_autofree char *path = g_build_filename (apps, "calc.png", NULL);
  gint64 end;
  GtkWidget *image = NULL;

  g_assert_cmpint (g_mkdir_with_parents (apps, 0700), ==, 0);
  write_icon (path, 0xff0000ff);
  gtk_icon_theme_append_search_path (theme, dir);
  g_assert_true (gtk_icon_theme_has_icon (theme, "calc"));
  ln_window_set_model (f->window, f->model);
  for (end = g_get_monotonic_time () + 5 * G_USEC_PER_SEC; g_get_monotonic_time () < end; g_usleep (5000))
    flush ();
  write_icon (path, 0x0000ffff);
  open_it (f);
  for (end = g_get_monotonic_time () + 30 * G_USEC_PER_SEC;
       ln_window_get_open_ms (f->window) < 0 && g_get_monotonic_time () < end; g_usleep (5000))
    flush ();
  g_assert_cmpstr (tile_id (f, 0), ==, "calc.desktop");
  find_image (tile (f, 0), &image);
  g_assert_nonnull (image);
  g_assert_cmpint (redness (tile (f, 0), image), >, 200);
  /* The folders are taken away from the inside out. */
  g_remove (path);
  for (int up = 0; up < 4; up++)
    {
      g_autofree char *parent = g_path_get_dirname (apps);

      g_rmdir (apps);
      g_free (apps);
      apps = g_steal_pointer (&parent);
    }
}

/* An app whose icon lies in /usr/share/pixmaps alone, as programs from outside the archive often have it: a folder of
 * the search path, no part of a theme. gtk_icon_theme_has_icon() does not look there, and the app had the generic
 * icon. */
static void
test_icon_in_pixmaps (Fixture *f, gconstpointer data)
{
  GtkIconTheme *theme = gtk_icon_theme_get_default ();
  g_autofree char *dir = g_dir_make_tmp ("ln-pixmaps-XXXXXX", NULL);
  g_autofree char *path = g_build_filename (dir, "calc.png", NULL);
  GtkWidget *image = NULL;
  const char *name = NULL;

  write_icon (path, 0xff0000ff);
  gtk_icon_theme_append_search_path (theme, dir);
  ln_window_set_model (f->window, f->model);
  open_it (f);
  g_assert_cmpstr (tile_id (f, 0), ==, "calc.desktop");
  find_image (tile (f, 0), &image);
  g_assert_nonnull (image);
  gtk_image_get_icon_name (GTK_IMAGE (image), &name, NULL);
  g_assert_cmpstr (name, ==, "calc");
  g_remove (path);
  g_rmdir (dir);
}

/* An app that is really started is a child of the panel for as long as it runs: pkexec asks nobody for a password and
 * ends with "Refusing to render service to dead parents" when the program that started it is gone, and so Software
 * Sources (Exec=pkexec mintsources) never opened from the launcher. A child that has ended is collected. */
static void
test_start (Fixture *f, gconstpointer data)
{
  g_autofree char *dir = g_dir_make_tmp ("ln-start-XXXXXX", NULL);
  g_autofree char *desktop = g_build_filename (dir, "start.desktop", NULL);
  g_autofree char *script = g_build_filename (dir, "start.sh", NULL);
  g_autofree char *said = g_build_filename (dir, "parent", NULL);
  g_autofree char *entry = g_strdup_printf ("[Desktop Entry]\nType=Application\nName=Start\nExec=sh %s\n", script);
  /* A little later, so that a program in between has ended if there is one. */
  g_autofree char *lines = g_strdup_printf ("sleep 0.3; cut -d' ' -f1,4 /proc/$$/stat > %s.new; mv %s.new %s\n",
                                            said, said, said);
  g_autofree char *parent = NULL;
  LnApp *app;
  int pid = 0, ppid = 0, left = -1;

  g_assert_true (g_file_set_contents (desktop, entry, -1, NULL));
  g_assert_true (g_file_set_contents (script, lines, -1, NULL));
  ln_window_set_launch_hook (f->window, NULL, NULL);
  ln_window_show (f->window, NULL, GDK_CURRENT_TIME);
  flush ();
  app = g_object_get_data (G_OBJECT (tile (f, 0)), "ln-app");
  g_assert_nonnull (app);
  g_free (app->path);
  app->path = g_strdup (desktop);
  gtk_button_clicked (GTK_BUTTON (tile (f, 0)));
  for (int i = 0; i < 3000 && !g_file_get_contents (said, &parent, NULL, NULL); i++)
    {
      flush ();
      g_usleep (10000);
    }
  g_assert_nonnull (parent);
  g_assert_cmpint (sscanf (parent, "%d %d", &pid, &ppid), ==, 2);
  g_assert_cmpint (ppid, ==, getpid ());
  /* This one only: GTK of Ubuntu 26.04 has a child of its own that stays, the program that reads pictures. */
  for (int i = 0; i < 3000 && left != 0; i++)
    {
      siginfo_t info = { 0 };

      flush ();
      g_usleep (10000);
      left = waitid (P_PID, pid, &info, WEXITED | WNOHANG | WNOWAIT) == 0 ? 1 : 0;
    }
  g_assert_cmpint (left, ==, 0);
  g_remove (said);
  g_remove (script);
  g_remove (desktop);
  g_rmdir (dir);
}

/* A press and a release of the first mouse button through the X server (XTest, loaded at run time: the tests need no
 * library for it at build time); FALSE where the server or the library has none. */
static gboolean
x_click (void)
{
  static int (*fake) (Display *, unsigned int, int, unsigned long);
  Display *display = GDK_DISPLAY_XDISPLAY (gdk_display_get_default ());
  void *library;

  if (fake == NULL && (library = dlopen ("libXtst.so.6", RTLD_NOW)) != NULL)
    fake = (int (*) (Display *, unsigned int, int, unsigned long)) dlsym (library, "XTestFakeButtonEvent");
  if (fake == NULL)
    return FALSE;
  fake (display, 1, True, 0);
  gdk_display_flush (gdk_display_get_default ());
  for (int i = 0; i < 10; i++)
    {
      flush ();
      g_usleep (10000);
    }
  fake (display, 1, False, 0);
  gdk_display_flush (gdk_display_get_default ());
  return TRUE;
}

/* The menu opened with the Windows key while the pointer rests where a tile comes: the first click starts it, with no
 * move of the mouse before (for-1.7.md: "cú bấm đầu không ăn"). */
static void
test_click_without_moving (Fixture *f, gconstpointer data)
{
  GdkSeat *seat = gdk_display_get_default_seat (gdk_display_get_default ());
  int x, y, wx, wy;

  open_it (f);
  gtk_widget_translate_coordinates (tile (f, 0), ln_window_get_widget (f->window), 20, 20, &x, &y);
  gdk_window_get_origin (gtk_widget_get_window (ln_window_get_widget (f->window)), &wx, &wy);
  ln_window_hide (f->window);
  flush ();
  gdk_device_warp (gdk_seat_get_pointer (seat), gdk_display_get_default_screen (gdk_display_get_default ()), wx + x,
                   wy + y);
  flush ();
  g_usleep (100000);
  open_it (f);
  for (int i = 0; i < 20; i++)
    {
      flush ();
      g_usleep (10000);
    }
  g_clear_pointer (&f->launched, g_free);
  if (!x_click ())
    {
      g_test_skip ("no XTest");
      return;
    }
  for (int i = 0; i < 3000 && f->launched == NULL; i++)
    {
      flush ();
      g_usleep (10000);
    }
  g_assert_cmpstr (f->launched, ==, "calc.desktop");
}

/* REVIEW: Shift or Ctrl alone (Ctrl+Shift switches Lotus) with the small menu open: the menu should stay. */
static void
test_review_modifier_keeps_menu (Fixture *f, gconstpointer data)
{
  g_autofree char *desktop = g_build_filename (g_get_user_config_dir (), "Desktop", NULL);
  g_autofree char *dirs = g_build_filename (g_get_user_config_dir (), "user-dirs.dirs", NULL);
  g_autofree char *line = g_strdup_printf ("XDG_DESKTOP_DIR=\"%s\"\n", desktop);

  g_assert_cmpint (g_mkdir_with_parents (desktop, 0700), ==, 0);
  g_assert_true (g_file_set_contents (dirs, line, -1, NULL));
  g_reload_user_special_dirs_cache ();
  open_it (f);
  key (f, GDK_KEY_Down, 0);
  key (f, GDK_KEY_Menu, 0);
  g_assert_nonnull (ln_window_get_menu (f->window));
  key (f, GDK_KEY_Shift_L, 0);
  g_test_message ("menu after Shift alone: %s", ln_window_get_menu (f->window) != NULL ? "open" : "closed");
  g_assert_nonnull (ln_window_get_menu (f->window));
}

int
main (int argc, char **argv)
{
  g_autofree char *state = g_dir_make_tmp ("ln-test-XXXXXX", NULL);

  g_setenv ("XDG_STATE_HOME", state, TRUE);
  g_setenv ("XDG_CONFIG_HOME", state, TRUE);
  g_setenv ("XDG_DATA_HOME", state, TRUE);
  /* The icons, pixbuf loaders and MIME data of the system; the menu has its apps from its own folder. */
  g_setenv ("XDG_CONFIG_DIRS", FIXTURES_DIR "/launcher", TRUE);
  g_setenv ("CARAMOS_LN_DATADIR", DATA_DIR, TRUE);
  /* The App Center's files of the tests, and no copy of its alternatives in the user's cache. */
  g_setenv ("CARAMOS_LN_APP_CENTER", FIXTURES_DIR "/launcher/app-center", TRUE);
  g_setenv ("XDG_CACHE_HOME", state, TRUE);
  /* Not Vietnamese, whatever the machine's: the menu's names are already (ln-names.c stays out of the way). */
  g_setenv ("LANGUAGE", "C", TRUE);
  /* No wallpaper (xfconf is not asked): the bubble's glass is the colour alone, but in test_glass. */
  g_setenv ("CARAMOS_LN_WALLPAPER", "", TRUE);
  if (g_getenv ("DISPLAY") == NULL || !gtk_init_check (&argc, &argv))
    {
      g_print ("no display: skipped\n");
      return 77;
    }
  garcon_set_environment ("XFCE");
  ln_style_load ();
  g_test_init (&argc, &argv, NULL);
#define ADD(path, func) g_test_add ("/launcher-window/" path, Fixture, NULL, setup, func, teardown)
  ADD ("home", test_home);
  ADD ("start", test_start);
  ADD ("keys-and-folders", test_keys_and_folders);
  ADD ("search", test_search);
  ADD ("app-center", test_app_center);
  ADD ("preedit", test_preedit);
  ADD ("key-waits-for-search", test_key_waits_for_search);
  ADD ("look", test_look);
  ADD ("animation", test_animation);
  ADD ("new-model", test_new_model);
  ADD ("list", test_list);
  ADD ("sidebar", test_sidebar);
  ADD ("sidebar-without-recent", test_sidebar_without_recent);
  ADD ("sidebar-pinned", test_sidebar_pinned);
  ADD ("pinned", test_pinned);
  ADD ("pin-menu", test_pin_menu);
  ADD ("list-one-column", test_list_one_column);
  ADD ("cinnamenu", test_cinnamenu);
  ADD ("app-menu", test_app_menu);
  ADD ("power-menu", test_power_menu);
  ADD ("flat", test_flat);
  ADD ("change-while-open", test_change_while_open);
  ADD ("glass", test_glass);
  ADD ("glass-frame", test_glass_frame);
  g_test_add_func ("/launcher-window/glass-css", test_glass_css);
  ADD ("looks", test_looks);
  ADD ("icon-in-pixmaps", test_icon_in_pixmaps);
  ADD ("icons-before-opening", test_icons_before_opening);
  ADD ("click-without-moving", test_click_without_moving);
  ADD ("review-modifier-keeps-menu", test_review_modifier_keeps_menu);
  g_test_add_func ("/launcher-window/button", test_button);
  return g_test_run ();
}
