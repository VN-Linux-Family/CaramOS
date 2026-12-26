/*
 * CaramOS launcher for the Xfce panel: CaramOS Looks' settings followed in xfconf (launcher-1, ln-follow.c).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * A private D-Bus session bus with the real xfconfd on it; the settings are written as CaramOS Looks writes them
 * (xfconf-query's types: string, uint, bool). Needs a display (Xvfb in `make check`) and xfconfd; without either it
 * exits 77.
 */

#include <garcon/garcon.h>
#include <glib/gstdio.h>
#include <gtk/gtk.h>
#include <signal.h>
#include <sys/prctl.h>
#include <sys/wait.h>

#include "ln-follow.h"

#ifndef FIXTURES_DIR
#error "the tests Makefile passes -DFIXTURES_DIR"
#endif

#ifdef __SANITIZE_ADDRESS__
/* What libxfconf keeps of the property-changed signals it receives, as in test-plugin.c, and of the values the test
 * writes (its own cache of the channel's properties, which xfconf_shutdown does not free). */
const char *
__lsan_default_suppressions (void)
{
  return "leak:g_closure_invoke\nleak:g_dbus_message_new_from_blob\nleak:xfconf_channel_set_\n";
}
#endif

#define BASE "/plugins/plugin-1"

static char *tmp_root;
static GPid bus_pid;

static void
remove_tree (const char *path)
{
  GDir *dir = g_dir_open (path, 0, NULL);
  const char *name;

  if (dir != NULL)
    {
      while ((name = g_dir_read_name (dir)) != NULL)
        {
          g_autofree char *child = g_build_filename (path, name, NULL);

          remove_tree (child);
        }
      g_dir_close (dir);
    }
  g_remove (path);
}

static void
die_with_parent (gpointer data)
{
  prctl (PR_SET_PDEATHSIG, SIGTERM);
}

static char *
find_xfconfd (void)
{
  const char *candidates[] = { "/usr/lib/" MULTIARCH "/xfce4/xfconf/xfconfd", "/usr/lib/xfce4/xfconf/xfconfd",
                               "/usr/libexec/xfce4/xfconf/xfconfd", "/usr/libexec/xfconfd" };

  for (guint i = 0; i < G_N_ELEMENTS (candidates); i++)
    if (g_file_test (candidates[i], G_FILE_TEST_IS_EXECUTABLE))
      return g_strdup (candidates[i]);
  return NULL;
}

/* The private session bus, xfconfd activated on it. */
static void
start_bus (const char *xfconfd)
{
  g_autoptr (GError) error = NULL;
  g_autofree char *services = g_build_filename (tmp_root, "services", NULL);
  g_autofree char *service_file = g_build_filename (services, "org.xfce.Xfconf.service", NULL);
  g_autofree char *service = g_strdup_printf ("[D-BUS Service]\nName=org.xfce.Xfconf\nExec=%s\n", xfconfd);
  g_autofree char *socket = g_build_filename (tmp_root, "bus", NULL);
  g_autofree char *conf = g_build_filename (tmp_root, "bus.conf", NULL);
  g_autofree char *text = NULL;
  g_autofree char *config_arg = NULL;
  g_autofree char *address = NULL;
  char *argv[] = { (char *) "dbus-daemon", (char *) "--nofork", (char *) "--print-address=1", NULL, NULL };
  GIOChannel *channel;
  int out_fd;

  g_assert_cmpint (g_mkdir_with_parents (services, 0700), ==, 0);
  g_file_set_contents (service_file, service, -1, &error);
  g_assert_no_error (error);
  text = g_strdup_printf ("<busconfig><type>session</type><listen>unix:path=%s</listen><auth>EXTERNAL</auth>"
                          "<servicedir>%s</servicedir><policy context=\"default\"><allow send_destination=\"*\" "
                          "eavesdrop=\"true\"/><allow eavesdrop=\"true\"/><allow own=\"*\"/></policy></busconfig>",
                          socket, services);
  g_file_set_contents (conf, text, -1, &error);
  g_assert_no_error (error);
  config_arg = g_strdup_printf ("--config-file=%s", conf);
  argv[3] = config_arg;
  g_spawn_async_with_pipes (NULL, argv, NULL,
                            G_SPAWN_SEARCH_PATH | G_SPAWN_DO_NOT_REAP_CHILD | G_SPAWN_STDERR_TO_DEV_NULL,
                            die_with_parent, NULL, &bus_pid, NULL, &out_fd, NULL, &error);
  g_assert_no_error (error);
  channel = g_io_channel_unix_new (out_fd);
  g_assert_cmpint (g_io_channel_read_line (channel, &address, NULL, NULL, &error), ==, G_IO_STATUS_NORMAL);
  g_assert_no_error (error);
  /* The pipe stays open: xfconfd, started by the bus, writes to the same stdout. */
  g_io_channel_unref (channel);
  g_strstrip (address);
  g_setenv ("DBUS_SESSION_BUS_ADDRESS", address, TRUE);
}

static void
stop_bus (void)
{
  kill (bus_pid, SIGTERM);
  waitpid (bus_pid, NULL, 0);
  g_spawn_close_pid (bus_pid);
  g_usleep (200000); /* xfconfd leaves with its bus; nothing may write to tmp_root after it is removed */
}

/* Runs the main loop until EXPR holds (FALSE after 8 s). */
#define WAIT(expr) \
  ({ \
    gint64 end_ = g_get_monotonic_time () + 30 * G_USEC_PER_SEC; \
    while (!(expr) && g_get_monotonic_time () < end_) \
      { \
        while (gtk_events_pending ()) \
          gtk_main_iteration (); \
        g_main_context_iteration (NULL, FALSE); \
        g_usleep (5000); \
      } \
    (expr); \
  })

/* The highest column of the home view's tiles, plus one: how many columns its grids have. */
static int
columns_shown (LnWindow *window)
{
  GPtrArray *tiles = ln_window_get_tiles (window);
  int most = 0;

  for (guint i = 0; i < tiles->len; i++)
    {
      int col = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (tiles->pdata[i]), "ln-pos")) & 0xff;

      most = MAX (most, col + 1);
    }
  return most;
}

static gboolean
is_list (LnWindow *window)
{
  return gtk_style_context_has_class (gtk_widget_get_style_context (ln_window_get_card (window)), "caramos-ln-list");
}

/* Written as CaramOS Looks writes them (view = list, columns = 3): the same window builds its views again; removed,
 * they go back to their defaults; a value out of range is the default. */
static void
test_follow (void)
{
  g_autofree char *path = g_build_filename (FIXTURES_DIR, "launcher", "test.menu", NULL);
  g_autoptr (GError) error = NULL;
  g_autoptr (LnModel) model = ln_model_load (path, &error);
  XfconfChannel *channel;
  LnWindow *window;
  LnFollow *follow;

  g_assert_no_error (error);
  if (!xfconf_init (&error))
    g_error ("xfconf: %s", error->message);
  channel = xfconf_channel_get ("xfce4-panel");
  /* One setting already there when the plugin starts. */
  g_assert_true (xfconf_channel_set_bool (channel, BASE "/show-recent", FALSE));

  window = ln_window_new ();
  ln_window_set_model (window, model);
  follow = ln_follow_new (channel, BASE, window);
  g_assert_false (ln_window_get_settings (window)->show_recent);
  g_assert_cmpint (columns_shown (window), ==, 4); /* the four folders of the menu, no "Mở gần đây" */
  g_assert_false (is_list (window));

  g_assert_true (xfconf_channel_set_string (channel, BASE "/view", "list"));
  g_assert_true (xfconf_channel_set_uint (channel, BASE "/columns", 3));
  g_assert_true (WAIT (ln_window_get_columns (window) == 3 && is_list (window)));
  g_assert_cmpint (columns_shown (window), ==, 3);
  g_assert_cmpint (ln_window_get_settings (window)->style, ==, LN_STYLE_LIST);

  /* Out of range: the default, a list's one column (launcher-3). */
  g_assert_true (xfconf_channel_set_uint (channel, BASE "/columns", 12));
  g_assert_true (WAIT (ln_window_get_columns (window) == LN_SETTINGS_LIST_COLUMNS_DEFAULT));
  g_assert_cmpint (columns_shown (window), ==, 1);

  /* Removed: the launcher of 2.4.0 again. */
  xfconf_channel_reset_property (channel, BASE "/view", FALSE);
  xfconf_channel_reset_property (channel, BASE "/columns", FALSE);
  xfconf_channel_reset_property (channel, BASE "/show-recent", FALSE);
  g_assert_true (WAIT (!is_list (window) && ln_window_get_settings (window)->show_recent));
  g_assert_cmpint (ln_window_get_columns (window), ==, LN_SETTINGS_COLUMNS_DEFAULT);

  /* Another plugin's settings change nothing. */
  g_assert_true (xfconf_channel_set_string (channel, "/plugins/plugin-2/view", "list"));
  WAIT (FALSE == TRUE);
  g_assert_false (is_list (window));

  ln_follow_free (follow);
  ln_window_free (window);
  xfconf_shutdown ();
}

int
main (int argc, char **argv)
{
  g_autofree char *xfconfd = find_xfconfd ();
  g_autofree char *data = NULL;
  int status;

  if (g_getenv ("DISPLAY") == NULL || xfconfd == NULL)
    {
      g_print ("no display or no xfconfd: skipped\n");
      return 77;
    }
  tmp_root = g_dir_make_tmp ("ln-follow-XXXXXX", NULL);
  data = g_build_filename (tmp_root, "data", NULL);
  g_setenv ("HOME", tmp_root, TRUE);
  g_setenv ("XDG_STATE_HOME", tmp_root, TRUE);
  g_setenv ("XDG_CONFIG_HOME", tmp_root, TRUE);
  g_setenv ("XDG_CACHE_HOME", tmp_root, TRUE);
  g_setenv ("XDG_DATA_HOME", data, TRUE);
  g_setenv ("XDG_CONFIG_DIRS", FIXTURES_DIR "/launcher", TRUE);
  g_setenv ("CARAMOS_LN_DATADIR", DATA_DIR, TRUE);
  g_setenv ("LANGUAGE", "C", TRUE);
  g_setenv ("GSETTINGS_BACKEND", "memory", TRUE);
  g_setenv ("NO_AT_BRIDGE", "1", TRUE);
  /* The bus before GTK, which would connect to the machine's session bus. */
  start_bus (xfconfd);
  if (!gtk_init_check (&argc, &argv))
    {
      g_print ("no display: skipped\n");
      stop_bus ();
      remove_tree (tmp_root);
      return 77;
    }
  garcon_set_environment ("XFCE");
  ln_style_load ();
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/launcher-follow/follow", test_follow);
  status = g_test_run ();
  stop_bus ();
  remove_tree (tmp_root);
  g_free (tmp_root);
  return status;
}
