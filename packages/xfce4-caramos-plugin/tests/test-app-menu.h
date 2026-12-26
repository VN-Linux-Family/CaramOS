/*
 * CaramOS launcher for the Xfce panel: what the tests of a right click on an app share (the Windows 11 Start and
 * Launchpad; the launcher's own are in test-launcher-window.c).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef TEST_APP_MENU_H
#define TEST_APP_MENU_H

#include <dlfcn.h>
#include <gdk/gdkx.h>
#include <glib/gstdio.h>
#include <gtk/gtk.h>

/* An account with a desktop folder and Mint's program to uninstall apps, in the test's config folder. */
typedef struct
{
  char *desktop, *path;
} Account;

static inline void
account_init (Account *a)
{
  const char *config = g_get_user_config_dir ();
  g_autofree char *bin = g_build_filename (config, "bin", NULL);
  g_autofree char *program = g_build_filename (bin, "mint-remove-application", NULL);
  g_autofree char *dirs = g_build_filename (config, "user-dirs.dirs", NULL);
  g_autofree char *line = NULL, *with = NULL;

  a->desktop = g_build_filename (config, "Desktop", NULL);
  a->path = g_strdup (g_getenv ("PATH"));
  line = g_strdup_printf ("XDG_DESKTOP_DIR=\"%s\"\n", a->desktop);
  with = g_strdup_printf ("%s:%s", bin, a->path);
  g_assert_cmpint (g_mkdir_with_parents (a->desktop, 0700), ==, 0);
  g_assert_cmpint (g_mkdir_with_parents (bin, 0700), ==, 0);
  g_assert_true (g_file_set_contents (dirs, line, -1, NULL));
  g_assert_true (g_file_set_contents (program, "#!/bin/sh\n", -1, NULL));
  g_assert_cmpint (g_chmod (program, 0755), ==, 0);
  g_reload_user_special_dirs_cache ();
  g_setenv ("PATH", with, TRUE);
}

/* The icon of the app ID is there, runs without a question, and goes again. */
static inline void
account_take_icon (Account *a, const char *id)
{
  g_autofree char *icon = g_build_filename (a->desktop, id, NULL);

  g_assert_true (g_file_test (icon, G_FILE_TEST_IS_EXECUTABLE));
  g_assert_cmpint (g_unlink (icon), ==, 0);
}

static inline void
account_clear (Account *a)
{
  g_setenv ("PATH", a->path, TRUE);
  g_free (a->path);
  g_free (a->desktop);
}

/* The mouse's BUTTON pressed and let go on the button ON at X, half way down, as X11 brings it: through GTK's main loop,
 * so what the window catches before the button counts too. */
static inline void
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
      while (gtk_events_pending ())
        gtk_main_iteration ();
    }
}

static inline gboolean
on_drawn (GtkWidget *widget, cairo_t *cr, gpointer user_data)
{
  GdkRectangle clip;

  if (gdk_cairo_get_clip_rectangle (cr, &clip))
    gdk_rectangle_union (user_data, &clip, user_data);
  return FALSE;
}

/* A press on the tile ON beside the open menu, which closes it: all of FRAME is drawn again, or the menu's shadow, which
 * lies outside its place, stays (VM 24/12). */
static inline void
press_beside (GtkWidget *on, GtkWidget *frame)
{
  GdkRectangle drawn = { 0 };
  const int w = gtk_widget_get_allocated_width (frame), h = gtk_widget_get_allocated_height (frame);
  gulong id;

  for (int t = 0; t < 40; t++) /* what opening the menu draws is over */
    {
      g_usleep (5000);
      while (gtk_events_pending ())
        gtk_main_iteration ();
    }
  id = g_signal_connect (frame, "draw", G_CALLBACK (on_drawn), &drawn);
  mouse (on, GDK_BUTTON_PRIMARY, 5);
  for (int t = 0; t < 6000 && (drawn.width < w || drawn.height < h); t++)
    {
      g_usleep (5000);
      while (gtk_events_pending ())
        gtk_main_iteration ();
    }
  g_signal_handler_disconnect (frame, id);
  g_assert_cmpint (drawn.width, >=, w);
  g_assert_cmpint (drawn.height, >=, h);
}

/* What Lotus does with the word it held as preedit when the next key is an arrow or Menu: into the text of ENTRY. */
static inline void
commit (GtkWidget *entry, const char *word)
{
  g_signal_emit_by_name (entry, "preedit-changed", "");
  gtk_entry_set_text (GTK_ENTRY (entry), word);
}

static inline const char *
label_of (GtkWidget *widget)
{
  g_autoptr (GList) children = NULL;

  if (GTK_IS_LABEL (widget))
    return gtk_label_get_text (GTK_LABEL (widget));
  children = GTK_IS_CONTAINER (widget) ? gtk_container_get_children (GTK_CONTAINER (widget)) : NULL;
  return children != NULL ? label_of (g_list_last (children)->data) : NULL;
}

/* The open menu's entries ITEMS (NULL: none open) are WANT, one a line, and lie inside FRAME, 8 px from its sides. */
static inline void
check_app_menu (GPtrArray *items, const char *want, GtkWidget *frame)
{
  g_autoptr (GString) text = g_string_new (NULL);

  g_assert_nonnull (items);
  for (guint i = 0; i < items->len; i++)
    {
      GtkWidget *item = items->pdata[i];
      int x = 0, y = 0;

      g_string_append_printf (text, "%s%s", i > 0 ? "\n" : "", label_of (item));
      /* GTK gives it its place with the next frame. */
      for (int t = 0; t < 6000 && gtk_widget_get_allocated_width (item) <= 1; t++)
        {
          g_usleep (5000);
          while (gtk_events_pending ())
            gtk_main_iteration ();
        }
      g_assert_true (gtk_widget_get_mapped (item));
      gtk_widget_translate_coordinates (item, frame, 0, 0, &x, &y);
      g_assert_cmpint (x, >=, 8);
      g_assert_cmpint (y, >=, 8);
      g_assert_cmpint (x + gtk_widget_get_allocated_width (item), <=, gtk_widget_get_allocated_width (frame) - 8);
      g_assert_cmpint (y + gtk_widget_get_allocated_height (item), <=, gtk_widget_get_allocated_height (frame) - 8);
    }
  g_assert_cmpstr (text->str, ==, want);
}

/* For a menu opened with the Windows key under a pointer that rests: the pointer put on ON, and the first mouse button
 * pressed and let go through the X server (XTest, loaded at run time), with no move before. */
static inline void
wait_a_little (int ms)
{
  for (int t = 0; t < ms; t += 10)
    {
      while (gtk_events_pending ())
        gtk_main_iteration ();
      g_usleep (10000);
    }
}

static inline void
rest_on (GtkWidget *on)
{
  GtkWidget *top = gtk_widget_get_toplevel (on);
  GdkDisplay *display = gtk_widget_get_display (on);
  int x, y, wx, wy;

  gtk_widget_translate_coordinates (on, top, 20, 20, &x, &y);
  gdk_window_get_origin (gtk_widget_get_window (top), &wx, &wy);
  gdk_device_warp (gdk_seat_get_pointer (gdk_display_get_default_seat (display)), gtk_widget_get_screen (on), wx + x,
                   wy + y);
}

static inline gboolean
x_click (void)
{
  int (*fake) (Display *, unsigned int, int, unsigned long) = NULL;
  GdkDisplay *display = gdk_display_get_default ();
  void *library = dlopen ("libXtst.so.6", RTLD_NOW);

  if (library != NULL)
    fake = (int (*) (Display *, unsigned int, int, unsigned long)) dlsym (library, "XTestFakeButtonEvent");
  if (fake == NULL)
    return FALSE;
  for (int down = 1; down >= 0; down--)
    {
      fake (GDK_DISPLAY_XDISPLAY (display), 1, down, 0);
      gdk_display_flush (display);
      wait_a_little (100);
    }
  return TRUE;
}

#endif
