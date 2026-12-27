/*
 * CaramOS Control Center for the Xfce panel: tests of the warning before the disk is full.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <locale.h>

#include "cc-low-disk.h"
#include "cc-util.h"

#define MB (G_GUINT64_CONSTANT (1) << 20)
#define GB (G_GUINT64_CONSTANT (1) << 30)
#define MINUTE (G_GINT64_CONSTANT (60) * G_USEC_PER_SEC)

static char *started;

/* The watch asks GIO; these two stand in for it, as symbols of the program come before those of a library: a home folder
 * on a network that hangs, whose question is only counted, and the look that the timer does once a minute. */
static guint home_asked;
static GAsyncReadyCallback home_answer;
static GSourceFunc timer_look;

void
g_file_query_info_async (GFile *file, const char *attributes, GFileQueryInfoFlags flags, int priority,
                         GCancellable *cancellable, GAsyncReadyCallback callback, gpointer user_data)
{
  home_asked++;
  home_answer = callback;
}

guint
g_timeout_add_seconds (guint interval, GSourceFunc function, gpointer data)
{
  timer_look = function;
  return g_timeout_add (interval * 1000, function, data);
}

static gboolean
note_command (const char *const *argv)
{
  g_free (started);
  started = g_strjoinv (" ", (char **) argv);
  return TRUE;
}

static void
test_limits (void)
{
  CcLowDiskState state = { 0 };

  /* The limits of Cinnamon: both 5 % and 1 GB. */
  g_assert_false (cc_low_disk_should_tell (&state, 0, 0, 1));
  g_assert_false (cc_low_disk_should_tell (&state, 100 * GB, 2 * GB, 1));
  g_assert_false (cc_low_disk_should_tell (&state, 8 * GB, 800 * MB, 1));
  g_assert_true (cc_low_disk_should_tell (&state, 100 * GB, 870 * MB, 1));
  state = (CcLowDiskState){ 0 };
  g_assert_true (cc_low_disk_should_tell (&state, 8 * GB, 0, 1));
}

static void
test_not_again_and_again (void)
{
  CcLowDiskState state = { 0 };
  gint64 now = 5;

  g_assert_true (cc_low_disk_should_tell (&state, 20 * GB, 900 * MB, now));
  g_assert_false (cc_low_disk_should_tell (&state, 20 * GB, 100 * MB, now + MINUTE));
  g_assert_false (cc_low_disk_should_tell (&state, 20 * GB, 890 * MB, now + 60 * MINUTE));
  g_assert_false (cc_low_disk_should_tell (&state, 20 * GB, 950 * MB, now + 60 * MINUTE));
  now += 60 * MINUTE;
  g_assert_true (cc_low_disk_should_tell (&state, 20 * GB, 600 * MB, now));
  /* Room again, then too little again: told anew, but not while a file comes and goes. */
  g_assert_false (cc_low_disk_should_tell (&state, 20 * GB, 3 * GB, now + MINUTE));
  g_assert_false (cc_low_disk_should_tell (&state, 20 * GB, 900 * MB, now + 2 * MINUTE));
  g_assert_true (cc_low_disk_should_tell (&state, 20 * GB, 900 * MB, now + 11 * MINUTE));
}

static void
test_words_and_buttons (void)
{
  char *system = cc_low_disk_text (870000000, FALSE);
  char *home = cc_low_disk_text (870000000, TRUE);

  g_assert_nonnull (strstr (system, "870"));
  g_assert_nonnull (strstr (system, "system drive"));
  g_assert_nonnull (strstr (home, "your files"));
  g_free (system);
  g_free (home);

  cc_spawn_set_hook (note_command);
  cc_low_disk_action ("usage");
  g_assert_cmpstr (started, ==, "baobab");
  cc_low_disk_action ("trash");
  g_assert_cmpstr (started, ==, "gio open trash:///");
  g_clear_pointer (&started, g_free);
  cc_low_disk_action ("default");
  g_assert_null (started);
  cc_spawn_set_hook (NULL);
}

static void
test_home_that_hangs (void)
{
  GObject *watch = cc_low_disk_new ();
  GFile *home = g_file_new_for_path (g_get_home_dir ());
  GTask *task;

  g_assert_nonnull (timer_look);
  for (guint minute = 0; minute < 5; minute++)
    timer_look (watch);
  g_assert_cmpuint (home_asked, ==, 1); /* each question holds a thread */
  /* The network is back, with an error or not: asked again. */
  task = g_task_new (home, NULL, home_answer, watch);
  g_task_return_new_error (task, G_IO_ERROR, G_IO_ERROR_TIMED_OUT, "for this test");
  g_object_unref (task);
  while (g_main_context_iteration (NULL, FALSE))
    ;
  timer_look (watch);
  g_assert_cmpuint (home_asked, ==, 2);
  g_object_unref (home);
  g_object_unref (watch);
}

int
main (int argc, char **argv)
{
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/low-disk/limits", test_limits);
  g_test_add_func ("/low-disk/not-again-and-again", test_not_again_and_again);
  g_test_add_func ("/low-disk/words-and-buttons", test_words_and_buttons);
  g_test_add_func ("/low-disk/home-that-hangs", test_home_that_hangs);
  return g_test_run ();
}
