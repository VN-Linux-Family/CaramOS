/*
 * CaramOS Control Center for the Xfce panel: tests of the panel that lies over a bar.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <gdk/gdkx.h>
#include <gtk/gtk.h>

#include "cc-order.h"

static const GdkRectangle BAR = { 0, 1024, 1920, 56 };

static void
test_over (void)
{
  const GdkRectangle apps = { 818, 1024, 283, 56 }, side = { 0, 0, 64, 1080 }, top = { 900, 0, 120, 26 };
  const GdkRectangle second_bar = { 1920, 1024, 1366, 56 }, second_apps = { 2500, 1024, 200, 56 };

  g_assert_true (cc_order_over (&apps, &BAR));
  g_assert_false (cc_order_over (&BAR, &apps));
  g_assert_false (cc_order_over (&BAR, &BAR));
  g_assert_false (cc_order_over (&side, &BAR)); /* Unity's launcher touches the bar's end */
  g_assert_false (cc_order_over (&top, &BAR));
  g_assert_true (cc_order_over (&second_apps, &second_bar));
  g_assert_false (cc_order_over (&second_apps, &BAR));
}

/* Panels that hide themselves all wait at one place outside the screen: none of them lies over another there. */
static void
test_hidden (void)
{
  const GdkRectangle bar = { -9999, -9999, 1920, 40 }, dock = { -9999, -9999, 300, 48 };

  g_assert_false (cc_order_over (&dock, &bar));
}

static void
test_wayland (void)
{
  GdkDisplay *other = g_object_new (GDK_TYPE_DISPLAY, NULL); /* no X11 one, as Wayland's */

  g_assert_false (cc_order_works_on (NULL));
  g_assert_false (cc_order_works_on (other));
  g_object_unref (other);
}

/* A window as the panel makes its own. */
static GtkWidget *
panel (const char *name, int x, int y, int width, int height)
{
  GtkWidget *window = gtk_window_new (GTK_WINDOW_TOPLEVEL);

  gtk_widget_set_name (window, name);
  gtk_window_set_type_hint (GTK_WINDOW (window), GDK_WINDOW_TYPE_HINT_DOCK);
  gtk_window_set_default_size (GTK_WINDOW (window), width, height);
  gtk_window_move (GTK_WINDOW (window), x, y);
  gtk_widget_show (window);
  return window;
}

static Window
owner (GtkWidget *window)
{
  Window found = None;

  XGetTransientForHint (GDK_DISPLAY_XDISPLAY (gdk_display_get_default ()), GDK_WINDOW_XID (gtk_widget_get_window (window)),
                        &found);
  return found;
}

static Window
xid (GtkWidget *window)
{
  return GDK_WINDOW_XID (gtk_widget_get_window (window));
}

static void
pump (guint ms)
{
  gint64 end = g_get_monotonic_time () + ms * 1000;

  while (g_get_monotonic_time () < end)
    {
      while (g_main_context_iteration (NULL, FALSE))
        ;
      g_usleep (2000);
    }
}

/* Runs the main loop until EXPR holds (FALSE after 30 s). */
#define WAIT(expr) \
  ({ \
    gint64 end_ = g_get_monotonic_time () + 30 * G_USEC_PER_SEC; \
    while (!(expr) && g_get_monotonic_time () < end_) \
      pump (10); \
    (expr) ? TRUE : FALSE; \
  })

static void
test_windows (void)
{
  GtkWidget *bar, *apps, *other, *top;

  cc_order_install ();
  bar = panel ("XfcePanelWindow", 0, 400, 600, 40);
  other = panel ("something-else", 250, 400, 80, 40);
  apps = panel ("XfcePanelWindow", 200, 400, 200, 40); /* later than its bar, as the panel makes them */
  g_assert_true (WAIT (owner (apps) == xid (bar)));
  g_assert_cmpuint (owner (bar), ==, None);
  g_assert_cmpuint (owner (other), ==, None);

  /* Another place, over a bar that comes later. */
  gtk_window_move (GTK_WINDOW (apps), 200, 10);
  top = panel ("XfcePanelWindow", 0, 10, 600, 40);
  g_assert_true (WAIT (owner (apps) == xid (top)));

  /* That bar is removed and another one made in its place, which can get the address of the one before. */
  for (int i = 0; i < 20; i++)
    {
      gtk_widget_destroy (top);
      pump (20);
      top = panel ("XfcePanelWindow", 0, 10, 600, 40);
      g_assert_true (WAIT (owner (apps) == xid (top)));
    }

  gtk_widget_destroy (apps);
  gtk_widget_destroy (other);
  gtk_widget_destroy (top);
  gtk_widget_destroy (bar);
  pump (100);
}

int
main (int argc, char **argv)
{
  gboolean display = gtk_init_check (&argc, &argv);

  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/order/over", test_over);
  g_test_add_func ("/order/hidden", test_hidden);
  g_test_add_func ("/order/wayland", test_wayland);
  if (display)
    g_test_add_func ("/order/windows", test_windows);
  return g_test_run ();
}
