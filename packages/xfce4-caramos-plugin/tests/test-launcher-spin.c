/*
 * Tests for the Start button's turning star fruit (ln-spin.c, start-spin-1): CaramOS Looks' "Khế động", as the
 * Cinnamon extension turns it (caramos-look@caramos, spin()).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <glib/gstdio.h>
#include <gtk/gtk.h>

#include "ln-spin.h"

/* Cinnamon's turn: 72 degrees in 300 ms, easing out (cubic), the icon 8 % bigger at half way (quadratic out, then in);
 * the star fruit has five arms, so 72 degrees looks as it started and the turn ends where it began. */
static void
test_curve (void)
{
  double angle, scale;

  ln_spin_at (0, &angle, &scale);
  g_assert_cmpfloat_with_epsilon (angle, 0, 1e-9);
  g_assert_cmpfloat_with_epsilon (scale, 1, 1e-9);
  ln_spin_at (150, &angle, &scale);
  g_assert_cmpfloat_with_epsilon (angle, 63, 1e-6); /* 72 x (1 - 0.5^3) */
  g_assert_cmpfloat_with_epsilon (scale, 1.08, 1e-9);
  ln_spin_at (75, &angle, &scale);
  g_assert_cmpfloat_with_epsilon (scale, 1.06, 1e-9); /* 1 + 0.08 x (1 - 0.5^2) */
  ln_spin_at (225, &angle, &scale);
  g_assert_cmpfloat_with_epsilon (scale, 1.06, 1e-9); /* 1.08 - 0.08 x 0.5^2 */
  ln_spin_at (300, &angle, &scale);
  g_assert_cmpfloat_with_epsilon (angle, 72, 1e-9);
  g_assert_cmpfloat_with_epsilon (scale, 1, 1e-9);
  ln_spin_at (900, &angle, &scale);
  g_assert_cmpfloat_with_epsilon (angle, 72, 1e-9);
  g_assert_cmpfloat_with_epsilon (scale, 1, 1e-9);
  g_assert_cmpint (LN_SPIN_MS, ==, 300);
}

/* "Chuyển động: Tắt" picked by the person stops it; "Tự động" does not, even where it means no animations (a machine
 * drawing with its CPU): the turn is the button's answer to the pointer, as on Cinnamon (owner 20/12, a VM). */
static void
test_motion_off (void)
{
  g_autofree char *dir = g_dir_make_tmp ("spin-XXXXXX", NULL);
  g_autofree char *path = g_build_filename (dir, "motion.json", NULL);

  g_assert_false (ln_spin_motion_off (path)); /* no file */
  g_file_set_contents (path, "{\"choice\": \"off\"}", -1, NULL);
  g_assert_true (ln_spin_motion_off (path));
  g_file_set_contents (path, "{\"choice\": \"auto\", \"level\": \"off\"}", -1, NULL);
  g_assert_false (ln_spin_motion_off (path));
  g_file_set_contents (path, "not json", -1, NULL);
  g_assert_false (ln_spin_motion_off (path));
  g_unlink (path);
  g_rmdir (dir);
}

static gboolean
quit_soon (gpointer loop)
{
  g_main_loop_quit (loop);
  return G_SOURCE_REMOVE;
}

/* On only while asked; one turn at a time; it ends by itself and leaves the icon as it was. */
static void
test_turns_once (void)
{
  GtkWidget *window = gtk_window_new (GTK_WINDOW_TOPLEVEL);
  GtkWidget *image = gtk_image_new_from_icon_name ("start-here", GTK_ICON_SIZE_BUTTON);
  LnSpin *spin;
  GMainLoop *loop = g_main_loop_new (NULL, FALSE);
  g_autofree char *dir = g_dir_make_tmp ("spin-XXXXXX", NULL);
  g_autofree char *motion = g_build_filename (dir, "motion.json", NULL);

  gtk_container_add (GTK_CONTAINER (window), image);
  gtk_widget_show_all (window);
  spin = ln_spin_new (image, motion);
  g_assert_false (ln_spin_start (spin)); /* off until the look asks */
  ln_spin_set_enabled (spin, TRUE);
  g_assert_true (ln_spin_start (spin));
  g_assert_true (ln_spin_running (spin));
  g_assert_false (ln_spin_start (spin)); /* already turning */
  g_timeout_add (600, quit_soon, loop);
  g_main_loop_run (loop);
  g_assert_false (ln_spin_running (spin));
  g_file_set_contents (motion, "{\"choice\": \"off\"}", -1, NULL);
  g_assert_false (ln_spin_start (spin));
  ln_spin_set_enabled (spin, FALSE);
  g_file_set_contents (motion, "{}", -1, NULL);
  g_assert_false (ln_spin_start (spin));
  ln_spin_free (spin);
  gtk_widget_destroy (window);
  g_main_loop_unref (loop);
  g_unlink (motion);
  g_rmdir (dir);
}

int
main (int argc, char **argv)
{
  gboolean have_display;

  g_setenv ("NO_AT_BRIDGE", "1", TRUE);
  have_display = g_getenv ("DISPLAY") != NULL && gtk_init_check (&argc, &argv);
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/launcher-spin/curve", test_curve);
  g_test_add_func ("/launcher-spin/motion-off", test_motion_off);
  if (have_display)
    g_test_add_func ("/launcher-spin/turns-once", test_turns_once);
  return g_test_run ();
}
