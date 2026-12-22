/*
 * CaramOS Control Center for the Xfce panel: tests of where the panel's tooltips go.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <gtk/gtk.h>

#include "cc-tooltips.h"

static const GdkRectangle MONITOR = { 0, 0, 1920, 1080 };

/* The CaramOS shelf: a 56 px panel window at the bottom. The tooltip ends ABOVE px over the panel window. */
static void
test_bottom_panel (void)
{
  GdkRectangle panel = { 0, 1024, 1920, 56 };
  int top = -1;

  g_assert_true (cc_tooltip_top (&panel, &MONITOR, 28, 2, 9, &top));
  g_assert_cmpint (top, ==, 1024 - 2 - 28);
  g_assert_true (cc_tooltip_top (&panel, &MONITOR, 28, -4, 9, &top));
  g_assert_cmpint (top, ==, 1024 + 4 - 28);
}

/* A top bar (macOS, Unity, Hyprland): the tooltip starts BELOW px under it. */
static void
test_top_panel (void)
{
  GdkRectangle panel = { 0, 0, 1920, 32 };
  int top = -1;

  g_assert_true (cc_tooltip_top (&panel, &MONITOR, 28, 9, 1, &top));
  g_assert_cmpint (top, ==, 32 + 1);
}

/* A panel on a second monitor below the first one: the monitor's own edges count. */
static void
test_second_monitor (void)
{
  GdkRectangle monitor = { 0, 1080, 1366, 768 };
  GdkRectangle panel = { 0, 1080 + 768 - 48, 1366, 48 };
  int top = -1;

  g_assert_true (cc_tooltip_top (&panel, &monitor, 28, 6, 9, &top));
  g_assert_cmpint (top, ==, 1080 + 768 - 48 - 6 - 28);
}

/* A vertical panel (Unity's launcher): GTK already puts the tooltip beside it, so nothing moves. */
static void
test_vertical_panel (void)
{
  GdkRectangle panel = { 0, 0, 56, 1080 };
  int top = 123;

  g_assert_false (cc_tooltip_top (&panel, &MONITOR, 28, 6, 0, &top));
  g_assert_cmpint (top, ==, 123);
}

/* A tooltip never leaves the monitor, even a tall one over a high panel. */
static void
test_stays_on_the_monitor (void)
{
  GdkRectangle bottom = { 0, 1020, 1920, 60 };
  GdkRectangle top_panel = { 0, 0, 1920, 32 };
  int top = -1;

  g_assert_true (cc_tooltip_top (&bottom, &MONITOR, 2000, 6, 0, &top));
  g_assert_cmpint (top, ==, 0);
  g_assert_true (cc_tooltip_top (&top_panel, &MONITOR, 1060, 6, 0, &top));
  g_assert_cmpint (top, ==, 1080 - 1060);
}

int
main (int argc, char **argv)
{
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/tooltips/bottom-panel", test_bottom_panel);
  g_test_add_func ("/tooltips/top-panel", test_top_panel);
  g_test_add_func ("/tooltips/second-monitor", test_second_monitor);
  g_test_add_func ("/tooltips/vertical-panel", test_vertical_panel);
  g_test_add_func ("/tooltips/stays-on-the-monitor", test_stays_on_the_monitor);
  return g_test_run ();
}
