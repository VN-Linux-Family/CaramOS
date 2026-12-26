/*
 * CaramOS Control Center for the Xfce panel: tests of the xfconf and GSettings backends.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Each test runs in a subprocess with a private session bus (a dbus-daemon the test starts, see start_bus), so that
 * libxfconf's connection and GSettings' schema source start afresh. Tests that need xfconf start the real xfconfd on
 * that bus, with its files in a temporary folder; they write the "other process" side with xfconf-query, as the panel
 * and Xfce's settings dialogs do. They are skipped when xfconfd is not installed. Only the Night Light test needs a display (skipped without one).
 */

#include <gio/gio.h>
#include <glib/gstdio.h>
#include <signal.h>
#include <sys/prctl.h>
#include <stdarg.h>
#include <string.h>
#include <sys/wait.h>
#include <gtk/gtk.h>
#include <xfconf/xfconf.h>

#include "cc-appearance.h"
#include "cc-event-sounds.h"
#include "cc-nightlight.h"
#include "cc-notifications.h"
#include "cc-panelclock.h"
#include "cc-taskbar.h"
#include "cc-text.h"
#include "cc-util.h"
#include "cc-xfconf.h"

/* ---- leak suppressions ---- */

#if defined(__SANITIZE_ADDRESS__)
/* Only this test binary has them, and only for what libxfconf does with the property-changed signals it receives: its
 * handler (a closure the GDBus signal emission calls) allocates variants and structures that it keeps for ever, and
 * the GDBus message they point into. Both frames below are in that path. libxfconf has no symbols here, so a frame of
 * its own cannot be named, and its module as a whole would hide our own leaks: with these two, a result of
 * xfconf_channel_get_string or _arrayv that an object forgets to free is still reported (checked: see the fix
 * report). A leak inside one of our signal handlers has the closure frame too and is not covered. */
const char *
__lsan_default_suppressions (void)
{
  return "leak:g_closure_invoke\nleak:g_dbus_message_new_from_blob\n";
}
#endif

/* ---- environment ---- */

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

static char *tmp_root;
static GPid bus_pid;
static gboolean xfconf_held;

static void
remove_tree (const char *path)
{
  GDir *dir = g_dir_open (path, 0, NULL);
  const char *name;

  if (dir != NULL)
    {
      while ((name = g_dir_read_name (dir)) != NULL)
        {
          char *child = g_build_filename (path, name, NULL);

          remove_tree (child);
          g_free (child);
        }
      g_dir_close (dir);
    }
  g_remove (path);
}

static char *
under_root (const char *name)
{
  return g_build_filename (tmp_root, name, NULL);
}

/* The bus goes away with the test, also when an assertion aborts it. */
static void
die_with_parent (gpointer data)
{
  prctl (PR_SET_PDEATHSIG, SIGTERM);
}

/* A private session bus, and with WITH_XFCONFD the real xfconfd activated on it. Everything the code writes (xfconf
 * files, GSettings) goes under tmp_root. This starts dbus-daemon itself and not GTestDBus: GTestDBus waits for the
 * session connection to be finalized when it stops, and libxfconf keeps its connection for as long as the process
 * lives. Each test runs in its own process, so nothing leaks into the next. */
static void
start_bus (gboolean with_xfconfd)
{
  GError *error = NULL;
  char *config, *data, *cache, *socket, *conf, *address_arg, *services, *text;
  char *argv[] = { (char *) "dbus-daemon", (char *) "--nofork", (char *) "--print-address=1",
                   NULL, NULL };
  int out_fd;
  GIOChannel *channel;
  char *address = NULL;

  tmp_root = g_dir_make_tmp ("cc-backends-XXXXXX", &error);
  g_assert_no_error (error);
  config = under_root ("config");
  data = under_root ("data");
  cache = under_root ("cache");
  g_setenv ("HOME", tmp_root, TRUE);
  g_setenv ("XDG_CONFIG_HOME", config, TRUE);
  g_setenv ("XDG_DATA_HOME", data, TRUE);
  g_setenv ("XDG_DATA_DIRS", data, TRUE);
  g_setenv ("XDG_CACHE_HOME", cache, TRUE);
  g_setenv ("XDG_CONFIG_DIRS", config, TRUE);
  g_setenv ("GSETTINGS_BACKEND", "memory", TRUE);
  services = g_build_filename (data, "dbus-1", "services", NULL);
  g_assert_cmpint (g_mkdir_with_parents (services, 0700), ==, 0);
  if (with_xfconfd)
    {
      char *xfconfd = find_xfconfd ();
      char *file = g_build_filename (services, "org.xfce.Xfconf.service", NULL);
      char *service = g_strdup_printf ("[D-BUS Service]\nName=org.xfce.Xfconf\nExec=%s\n", xfconfd);

      g_assert_nonnull (xfconfd);
      g_file_set_contents (file, service, -1, &error);
      g_assert_no_error (error);
      g_free (service);
      g_free (file);
      g_free (xfconfd);
    }
  /* The configuration names only our service folder: the system's session.conf would also start the installed
   * xfconfd, and the "without xfconfd" test needs none. */
  socket = under_root ("bus");
  conf = under_root ("bus.conf");
  text = g_strdup_printf ("<busconfig><type>session</type><listen>unix:path=%s</listen><auth>EXTERNAL</auth>"
                          "<servicedir>%s</servicedir><policy context=\"default\"><allow send_destination=\"*\" "
                          "eavesdrop=\"true\"/><allow eavesdrop=\"true\"/><allow own=\"*\"/></policy>"
                          "</busconfig>",
                          socket, services);
  g_file_set_contents (conf, text, -1, &error);
  g_assert_no_error (error);
  g_free (text);
  address_arg = g_strdup_printf ("--config-file=%s", conf);
  argv[3] = address_arg;
  g_spawn_async_with_pipes (NULL, argv, NULL,
                            G_SPAWN_SEARCH_PATH | G_SPAWN_DO_NOT_REAP_CHILD | G_SPAWN_STDERR_TO_DEV_NULL,
                            die_with_parent, NULL,
                            &bus_pid, NULL, &out_fd, NULL, &error);
  g_assert_no_error (error);
  channel = g_io_channel_unix_new (out_fd);
  g_assert_cmpint (g_io_channel_read_line (channel, &address, NULL, NULL, &error), ==, G_IO_STATUS_NORMAL);
  g_assert_no_error (error);
  g_io_channel_unref (channel);
  g_setenv ("DBUS_SESSION_BUS_ADDRESS", g_strstrip (address), TRUE);
  g_free (address);
  g_free (address_arg);
  g_free (conf);
  g_free (socket);
  g_free (services);
  g_free (config);
  g_free (data);
  g_free (cache);
  if (with_xfconfd)
    {
      /* The panel has started libxfconf before the Control Center is loaded, and keeps it: hold such a reference,
       * so that an object's own xfconf_shutdown does not destroy the channels and with them any handler it forgot
       * to disconnect. */
      g_assert_true (xfconf_init (NULL));
      xfconf_held = TRUE;
    }
}

static void
stop_bus (void)
{
  if (xfconf_held)
    {
      xfconf_held = FALSE;
      xfconf_shutdown ();
    }
  /* xfconfd leaves when its bus does; wait for the bus so that nothing writes to tmp_root after it is removed. */
  kill (bus_pid, SIGTERM);
  waitpid (bus_pid, NULL, 0);
  g_spawn_close_pid (bus_pid);
  g_usleep (200000);
  remove_tree (tmp_root);
  g_clear_pointer (&tmp_root, g_free);
}

/* Compiles the schemas the backends look for (the real accent schema, a stand-in for Mint's portal) into a folder of
 * the temporary root and makes GSettings read it. Call before the first GSettings use. */
static void
install_schemas (void)
{
  char *dir = under_root ("schemas");
  const char *files[] = { "net.vietnamlinuxfamily.caramos.control-center.gschema.xml",
                          "org.x.apps.portal.gschema.xml" };
  char *argv[] = { (char *) "glib-compile-schemas", dir, NULL };
  GError *error = NULL;
  int status;

  g_assert_cmpint (g_mkdir_with_parents (dir, 0700), ==, 0);
  for (guint i = 0; i < G_N_ELEMENTS (files); i++)
    {
      char *from = g_build_filename (FIXTURES_DIR, files[i], NULL);
      char *to = g_build_filename (dir, files[i], NULL);
      char *contents;

      g_file_get_contents (from, &contents, NULL, &error);
      g_assert_no_error (error);
      g_file_set_contents (to, contents, -1, &error);
      g_assert_no_error (error);
      g_free (contents);
      g_free (from);
      g_free (to);
    }
  g_spawn_sync (NULL, argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, NULL, &status, &error);
  g_assert_no_error (error);
  g_assert_true (g_spawn_check_wait_status (status, NULL));
  g_setenv ("GSETTINGS_SCHEMA_DIR", dir, TRUE);
  g_free (dir);
}

/* ---- the other process: xfconf-query ---- */

/* Runs xfconf-query with the NULL-terminated arguments; its output without the line end, or NULL when it failed
 * (a property that is not there makes it fail). */
static char *
xq (const char *first, ...)
{
  GPtrArray *argv = g_ptr_array_new ();
  GError *error = NULL;
  char *out = NULL;
  int status;
  va_list args;

  g_ptr_array_add (argv, (char *) "xfconf-query");
  va_start (args, first);
  for (const char *arg = first; arg != NULL; arg = va_arg (args, const char *))
    g_ptr_array_add (argv, (char *) arg);
  va_end (args);
  g_ptr_array_add (argv, NULL);
  g_spawn_sync (NULL, (char **) argv->pdata, NULL, G_SPAWN_SEARCH_PATH | G_SPAWN_STDERR_TO_DEV_NULL, NULL, NULL, &out,
                NULL, &status, &error);
  g_assert_no_error (error);
  g_ptr_array_free (argv, TRUE);
  if (!g_spawn_check_wait_status (status, NULL))
    {
      g_free (out);
      return NULL;
    }
  return g_strchomp (out);
}

static void
put (const char *channel, const char *property, const char *type, const char *value)
{
  char *out = xq ("-c", channel, "-p", property, "-n", "-t", type, "-s", value, NULL);

  g_assert_nonnull (out);
  g_free (out);
}

/* Sets an array property of integers: the numbers up to the first negative one. */
static void
put_ints (const char *channel, const char *property, ...)
{
  GPtrArray *argv = g_ptr_array_new_with_free_func (g_free);
  GError *error = NULL;
  va_list args;
  int number, status;

  g_ptr_array_add (argv, g_strdup ("xfconf-query"));
  g_ptr_array_add (argv, g_strdup ("-c"));
  g_ptr_array_add (argv, g_strdup (channel));
  g_ptr_array_add (argv, g_strdup ("-p"));
  g_ptr_array_add (argv, g_strdup (property));
  g_ptr_array_add (argv, g_strdup ("-n"));
  g_ptr_array_add (argv, g_strdup ("-a"));
  va_start (args, property);
  while ((number = va_arg (args, int)) >= 0)
    {
      g_ptr_array_add (argv, g_strdup ("-t"));
      g_ptr_array_add (argv, g_strdup ("int"));
      g_ptr_array_add (argv, g_strdup ("-s"));
      g_ptr_array_add (argv, g_strdup_printf ("%d", number));
    }
  va_end (args);
  g_ptr_array_add (argv, NULL);
  g_spawn_sync (NULL, (char **) argv->pdata, NULL, G_SPAWN_SEARCH_PATH | G_SPAWN_STDERR_TO_DEV_NULL, NULL, NULL, NULL,
                NULL, &status, &error);
  g_assert_no_error (error);
  g_assert_true (g_spawn_check_wait_status (status, NULL));
  g_ptr_array_free (argv, TRUE);
}

static void
drop (const char *channel, const char *property)
{
  char *out = xq ("-c", channel, "-p", property, "-r", NULL);

  g_free (out);
}

/* The value of a property as a string, "" when it is not there. Free with g_free. */
static char *
get (const char *channel, const char *property)
{
  char *out = xq ("-c", channel, "-p", property, NULL);

  return out != NULL ? out : g_strdup ("");
}

/* An array of integers as "1,2,3" ("" when it is not there). xfconf-query prints a heading, an empty line and one
 * value per line. */
static char *
get_ints (const char *channel, const char *property)
{
  char *out = xq ("-c", channel, "-p", property, NULL);
  char **lines = out != NULL ? g_strsplit (out, "\n", -1) : NULL;
  GString *joined = g_string_new (NULL);

  for (guint i = 2; lines != NULL && lines[i] != NULL; i++)
    g_string_append_printf (joined, "%s%s", i > 2 ? "," : "", lines[i]);
  g_strfreev (lines);
  g_free (out);
  return g_string_free (joined, FALSE);
}

static void
assert_ints (const char *channel, const char *property, const char *expected)
{
  char *value = get_ints (channel, property);

  g_assert_cmpstr (value, ==, expected);
  g_free (value);
}

/* ---- main loop ---- */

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

/* Runs the main loop until *COUNTER reaches AT_LEAST (FALSE after 5 s). */
static gboolean
pump_until (const int *counter, int at_least)
{
  gint64 end = g_get_monotonic_time () + 30 * G_USEC_PER_SEC;

  while (*counter < at_least && g_get_monotonic_time () < end)
    {
      g_main_context_iteration (NULL, FALSE);
      g_usleep (2000);
    }
  return *counter >= at_least;
}

/* Runs the main loop until the probe of cc-xfconf.c has its answer (FALSE after 10 s). */
static gboolean
pump_probe (void)
{
  gint64 end = g_get_monotonic_time () + 30 * G_USEC_PER_SEC;

  while (!cc_xfconf_probe_done () && g_get_monotonic_time () < end)
    {
      g_main_context_iteration (NULL, FALSE);
      g_usleep (2000);
    }
  return cc_xfconf_probe_done ();
}

static void
on_sentinel (XfconfChannel *channel, const char *property, const GValue *value, int *seen)
{
  if (g_strcmp0 (property, "/sentinel") == 0)
    (*seen)++;
}

/* Returns when everything another process wrote to CHANNEL so far has reached this process: the daemon sends its
 * signals in order, so the one for a sentinel property comes after the ones before it. Use it instead of a fixed wait
 * before an assertion that nothing happened. */
static void
sync_events (const char *channel)
{
  static int round;
  XfconfChannel *xfconf = xfconf_channel_get (channel);
  char *value = g_strdup_printf ("%d", ++round);
  int seen = 0;
  gulong id = g_signal_connect (xfconf, "property-changed", G_CALLBACK (on_sentinel), &seen);

  put (channel, "/sentinel", "string", value);
  g_assert_true (pump_until (&seen, 1));
  g_signal_handler_disconnect (xfconf, id);
  g_free (value);
}

/* Waits (up to 10 s) until PROPERTY reads EXPECTED, for a change a backend makes in answer to an event. */
static void
wait_get (const char *channel, const char *property, const char *expected)
{
  gint64 end = g_get_monotonic_time () + 30 * G_USEC_PER_SEC;
  char *value = get (channel, property);

  while (strcmp (value, expected) != 0 && g_get_monotonic_time () < end)
    {
      g_free (value);
      pump (50);
      value = get (channel, property);
    }
  g_assert_cmpstr (value, ==, expected);
  g_free (value);
}

static void
count_changes (gpointer object, int *counter)
{
  (*counter)++;
}

/* ---- subprocess wrapper ---- */

typedef void (*Body) (void);

static void
in_subprocess (gconstpointer data)
{
  if (g_test_subprocess ())
    {
      ((Body) data) ();
      return;
    }
  g_test_trap_subprocess (NULL, 60 * G_USEC_PER_SEC, 0);
  g_test_trap_assert_passed ();
}

/* The same for a test that needs xfconfd. */
static void
in_subprocess_with_xfconfd (gconstpointer data)
{
  char *xfconfd = find_xfconfd ();

  if (xfconfd == NULL && !g_test_subprocess ())
    {
      g_test_skip ("xfconfd is not installed");
      return;
    }
  g_free (xfconfd);
  in_subprocess (data);
}

/* The same for a test that also needs a display. */
static void
in_subprocess_with_display (gconstpointer data)
{
  if (!g_test_subprocess () && g_getenv ("DISPLAY") == NULL)
    {
      g_test_skip ("no display");
      return;
    }
  in_subprocess_with_xfconfd (data);
}

/* ---- without xfconfd ---- */

static void
body_without_xfconfd (void)
{
  const char *dirs[] = { "/nonexistent", NULL };
  char *styles = g_build_filename (FIXTURES_DIR, "30_caramos.styles", NULL);
  CcAppearance *appearance;
  CcNotifications *notifications, *late;
  CcTaskbar *taskbar;
  CcPanelClock *clock;
  CcEventSounds *sounds;
  int appearance_changes = 0, notifications_changes = 0, taskbar_changes = 0, clock_changes = 0;
  char *text;

  start_bus (FALSE);
  /* No xfconfd on the bus, and none of our schemas installed. */
  appearance = cc_appearance_new_with_paths (styles, dirs, "/nonexistent");
  notifications = cc_notifications_new ();
  taskbar = cc_taskbar_new ();
  clock = cc_panel_clock_new ();
  sounds = cc_event_sounds_new ();
  g_signal_connect (appearance, "changed", G_CALLBACK (count_changes), &appearance_changes);
  g_signal_connect (notifications, "changed", G_CALLBACK (count_changes), &notifications_changes);
  g_signal_connect (taskbar, "changed", G_CALLBACK (count_changes), &taskbar_changes);
  g_signal_connect (clock, "changed", G_CALLBACK (count_changes), &clock_changes);

  /* While the probe is pending, as the Python did, they count as available. */
  g_assert_true (cc_appearance_available (appearance));
  g_assert_true (cc_notifications_available (notifications));

  /* The bus daemon answers in the main loop: no xfconfd, and none to start. */
  g_assert_true (pump_probe ());
  g_assert_false (cc_appearance_available (appearance));
  g_assert_false (cc_notifications_available (notifications));
  g_assert_cmpint (appearance_changes, ==, 1);
  g_assert_cmpint (notifications_changes, ==, 1);
  g_assert_cmpint (taskbar_changes, ==, 1);
  g_assert_cmpint (clock_changes, ==, 0); /* it showed nothing, and shows nothing */
  /* An object made later is unavailable at once. */
  late = cc_notifications_new ();
  g_assert_false (cc_notifications_available (late));
  g_object_unref (late);

  g_assert_false (cc_appearance_is_dark (appearance));
  text = cc_appearance_gtk_theme (appearance);
  g_assert_cmpstr (text, ==, "");
  g_free (text);
  cc_appearance_set_dark (appearance, TRUE);
  g_assert_false (cc_notifications_quiet (notifications));
  cc_notifications_set_quiet (notifications, TRUE);
  g_assert_null (cc_taskbar_get_alignment (taskbar));
  g_assert_false (cc_taskbar_set_alignment (taskbar, CC_TASKBAR_LEFT));
  g_assert_false (cc_panel_clock_shown (clock));
  cc_event_sounds_apply (sounds);

  /* The accent settings without their schema: the defaults of the Python code. */
  g_assert_false (cc_appearance_has_volume_step (appearance));
  g_assert_cmpint (cc_appearance_volume_step (appearance), ==, 5);
  cc_appearance_set_volume_step (appearance, 10);
  g_assert_cmpint (cc_appearance_volume_step (appearance), ==, 5);
  text = cc_appearance_accent_choice (appearance);
  g_assert_cmpstr (text, ==, "orange");
  g_free (text);
  text = cc_appearance_accent_color (appearance);
  g_assert_cmpstr (text, ==, "#f59f22");
  g_free (text);
  cc_appearance_set_accent (appearance, "blue");

  g_object_unref (appearance);
  g_object_unref (notifications);
  g_object_unref (taskbar);
  g_object_unref (clock);
  g_object_unref (sounds);
  g_free (styles);
  stop_bus ();
}

static void
test_panel_clock_watches (void)
{
  int plugin;

  g_assert_true (cc_panel_clock_watches ("/panels", &plugin));
  g_assert_cmpint (plugin, ==, -1);
  g_assert_true (cc_panel_clock_watches ("/panels/panel-3/plugin-ids", &plugin));
  g_assert_cmpint (plugin, ==, -1);
  g_assert_true (cc_panel_clock_watches ("/plugins/plugin-4", &plugin));
  g_assert_cmpint (plugin, ==, 4);
  g_assert_false (cc_panel_clock_watches ("/plugins/plugin-4/digital-time-format", NULL));
  g_assert_false (cc_panel_clock_watches ("/plugins/plugin-", NULL));
  g_assert_false (cc_panel_clock_watches ("/plugins/plugin-x", NULL));
  g_assert_false (cc_panel_clock_watches ("/panels/panel-/plugin-ids", NULL));
  g_assert_false (cc_panel_clock_watches ("/panels/panel-2", NULL));
  g_assert_false (cc_panel_clock_watches ("/panels/panel-2/position", NULL));
  g_assert_false (cc_panel_clock_watches ("/panels/panel-99999999999/plugin-ids", NULL));
}

static void
test_backends_without_xfconfd (void)
{
  in_subprocess (body_without_xfconfd);
}

/* ---- appearance ---- */

static char *themes_dir, *wallpapers;

static void
touch (const char *dir, const char *name)
{
  char *path = g_build_filename (dir, name, NULL);

  g_assert_cmpint (g_mkdir_with_parents (dir, 0700), ==, 0);
  g_file_set_contents (path, "x", -1, NULL);
  g_free (path);
}

static void
assert_get (const char *channel, const char *property, const char *expected)
{
  char *value = get (channel, property);

  g_assert_cmpstr (value, ==, expected);
  g_free (value);
}

static gboolean
holds_string (XfconfChannel *channel, const char *property)
{
  GValue value = G_VALUE_INIT;
  gboolean ok = xfconf_channel_get_property (channel, property, &value) && G_VALUE_HOLDS_STRING (&value);

  g_value_unset (&value);
  return ok;
}

/* Which xsettings properties the daemon told us about, in order. */
static void
on_xsettings (XfconfChannel *channel, const char *property, const GValue *value, GPtrArray *seen)
{
  if (g_strcmp0 (property, "/sentinel") != 0)
    g_ptr_array_add (seen, g_strdup (property));
}

static void
body_appearance_set_dark_writes (void)
{
  const char *wall_light, *wall_dark;
  char *styles = g_build_filename (FIXTURES_DIR, "30_caramos.styles", NULL);
  char *light_file, *dark_file, *portal;
  const char *dirs[2];
  GSettings *settings;
  CcAppearance *appearance;
  XfconfChannel *xsettings;
  GPtrArray *seen = g_ptr_array_new_with_free_func (g_free);
  int changes = 0;
  char *text;

  start_bus (TRUE);
  install_schemas ();
  themes_dir = under_root ("themes");
  wallpapers = under_root ("wallpapers");
  touch (wallpapers, "03-sage-mist-2k.jpg");
  touch (wallpapers, "02-indigo-night-2k.jpg");
  light_file = g_build_filename (wallpapers, "03-sage-mist-2k.jpg", NULL);
  dark_file = g_build_filename (wallpapers, "02-indigo-night-2k.jpg", NULL);
  wall_light = light_file;
  wall_dark = dark_file;
  /* The dark theme has window borders, the light one has none. */
  portal = g_build_filename (themes_dir, "Cinnamon-Delight-Dark", "xfwm4", NULL);
  g_assert_cmpint (g_mkdir_with_parents (portal, 0700), ==, 0);
  g_free (portal);
  dirs[0] = themes_dir;
  dirs[1] = NULL;

  put ("xsettings", "/Net/ThemeName", "string", "Cinnamon-Delight");
  put ("xsettings", "/Net/IconThemeName", "string", "Tela-circle-light");
  put ("xfwm4", "/general/theme", "string", "Default");
  put ("xfce4-desktop", "/backdrop/screen0/monitor0/workspace0/last-image", "string", wall_light);
  put ("xfce4-desktop", "/backdrop/screen0/monitor1/workspace0/last-image", "string", "/home/u/cat.jpg");
  put ("xfce4-desktop", "/backdrop/screen0/monitor2/workspace0/last-image", "string",
       "/usr/share/backgrounds/caramos/default.png");
  /* Not a wallpaper: only keys named last-image are looked at. */
  put ("xfce4-desktop", "/backdrop/screen0/monitor0/workspace0/image-style", "string", wall_light);

  appearance = cc_appearance_new_with_paths (styles, (const char *const *) dirs, wallpapers);
  g_signal_connect (appearance, "changed", G_CALLBACK (count_changes), &changes);
  xsettings = xfconf_channel_get ("xsettings");
  g_signal_connect (xsettings, "property-changed", G_CALLBACK (on_xsettings), seen);
  g_assert_true (cc_appearance_available (appearance));
  /* The probe finds xfconfd: it stays available. */
  g_assert_true (pump_probe ());
  g_assert_true (cc_appearance_available (appearance));
  g_assert_false (cc_appearance_is_dark (appearance));
  text = cc_appearance_gtk_theme (appearance);
  g_assert_cmpstr (text, ==, "Cinnamon-Delight");
  g_free (text);
  g_assert_cmpstr (cc_appearance_accent_for_mode (appearance), ==, "#f59f22");

  settings = g_settings_new ("org.x.apps.portal");

  cc_appearance_set_dark (appearance, TRUE);
  g_assert_true (cc_appearance_is_dark (appearance));
  g_assert_cmpstr ((text = g_settings_get_string (settings, "color-scheme")), ==, "prefer-dark");
  g_free (text);
  assert_get ("xsettings", "/Net/ThemeName", "Cinnamon-Delight-Dark");
  assert_get ("xsettings", "/Net/IconThemeName", "Tela-circle-dark");
  assert_get ("xsettings", "/Gtk/CursorThemeName", "Bibata-Modern-Classic");
  assert_get ("xfwm4", "/general/theme", "Cinnamon-Delight-Dark");
  assert_get ("xfce4-desktop", "/backdrop/screen0/monitor0/workspace0/last-image", wall_dark);
  assert_get ("xfce4-desktop", "/backdrop/screen0/monitor1/workspace0/last-image", "/home/u/cat.jpg");
  assert_get ("xfce4-desktop", "/backdrop/screen0/monitor2/workspace0/last-image", wall_dark);
  assert_get ("xfce4-desktop", "/backdrop/screen0/monitor0/workspace0/image-style", wall_light);
  /* The values are strings. */
  g_assert_true (holds_string (xsettings, "/Net/ThemeName"));
  g_assert_true (holds_string (xsettings, "/Net/IconThemeName"));
  g_assert_true (holds_string (xsettings, "/Gtk/CursorThemeName"));
  g_assert_true (holds_string (xfconf_channel_get ("xfwm4"), "/general/theme"));
  g_assert_true (holds_string (xfconf_channel_get ("xfce4-desktop"),
                               "/backdrop/screen0/monitor0/workspace0/last-image"));
  /* xsettings is written theme, icons, cursor, and the object reports the change. */
  g_assert_true (pump_until (&changes, 1));
  sync_events ("xsettings");
  g_assert_cmpuint (seen->len, ==, 3);
  g_assert_cmpstr (g_ptr_array_index (seen, 0), ==, "/Net/ThemeName");
  g_assert_cmpstr (g_ptr_array_index (seen, 1), ==, "/Net/IconThemeName");
  g_assert_cmpstr (g_ptr_array_index (seen, 2), ==, "/Gtk/CursorThemeName");
  g_assert_cmpint (changes, >=, 1);

  /* Back to light: the light theme has no window borders, so xfwm4 stays; the wallpapers of the dark mode go back. */
  cc_appearance_set_dark (appearance, FALSE);
  g_assert_false (cc_appearance_is_dark (appearance));
  g_assert_cmpstr ((text = g_settings_get_string (settings, "color-scheme")), ==, "default");
  g_free (text);
  assert_get ("xsettings", "/Net/ThemeName", "Cinnamon-Delight");
  assert_get ("xsettings", "/Net/IconThemeName", "Tela-circle-light");
  assert_get ("xfwm4", "/general/theme", "Cinnamon-Delight-Dark");
  assert_get ("xfce4-desktop", "/backdrop/screen0/monitor0/workspace0/last-image", wall_light);
  assert_get ("xfce4-desktop", "/backdrop/screen0/monitor1/workspace0/last-image", "/home/u/cat.jpg");

  /* Icons and a cursor the user picked stay, a wallpaper that is not ours too. */
  put ("xsettings", "/Net/IconThemeName", "string", "Mint-Y");
  sync_events ("xsettings"); /* the daemon tells our channel */
  xfconf_channel_set_string (xsettings, "/Gtk/CursorThemeName", "Adwaita");
  cc_appearance_set_dark (appearance, TRUE);
  assert_get ("xsettings", "/Net/IconThemeName", "Mint-Y");
  assert_get ("xsettings", "/Gtk/CursorThemeName", "Adwaita");
  assert_get ("xsettings", "/Net/ThemeName", "Cinnamon-Delight-Dark");
  assert_get ("xfce4-desktop", "/backdrop/screen0/monitor1/workspace0/last-image", "/home/u/cat.jpg");

  /* A wallpaper file that is missing is not set. */
  sync_events ("xsettings"); /* the writes of the click before are done (libxfconf cancels one still pending) */
  g_assert_cmpint (g_unlink (light_file), ==, 0);
  cc_appearance_set_dark (appearance, FALSE);
  assert_get ("xfce4-desktop", "/backdrop/screen0/monitor0/workspace0/last-image", wall_dark);

  /* Accent and volume step: the real schema. */
  changes = 0;
  g_assert_true (cc_appearance_has_volume_step (appearance));
  g_assert_cmpint (cc_appearance_volume_step (appearance), ==, 5);
  cc_appearance_set_volume_step (appearance, 10);
  g_assert_cmpint (cc_appearance_volume_step (appearance), ==, 10);
  g_assert_cmpint (changes, ==, 1);
  text = cc_appearance_accent_choice (appearance);
  g_assert_cmpstr (text, ==, "auto");
  g_free (text);
  text = cc_appearance_accent_color (appearance);
  g_assert_cmpstr (text, ==, "#f59f22");
  g_free (text);
  cc_appearance_set_accent (appearance, "blue");
  text = cc_appearance_accent_color (appearance);
  g_assert_cmpstr (text, ==, "#3584e4");
  g_free (text);
  {
    GSettings *accent = g_settings_new ("net.vietnamlinuxfamily.caramos.control-center");

    g_settings_set_string (accent, "accent-color", "custom");
    g_settings_set_string (accent, "custom-accent", "#123456");
    text = cc_appearance_accent_color (appearance);
    g_assert_cmpstr (text, ==, "#123456");
    g_free (text);
    g_settings_set_string (accent, "custom-accent", "red");
    text = cc_appearance_accent_color (appearance);
    g_assert_cmpstr (text, ==, "#f59f22"); /* not #rrggbb: follows the theme, Cinnamon-Delight-Dark */
    g_free (text);
    g_settings_set_int (accent, "volume-step", 20);
    g_assert_cmpint (cc_appearance_volume_step (appearance), ==, 20);
    g_object_unref (accent);
  }
  g_assert_cmpint (changes, >=, 5);

  /* Disposed: no handler is left on the xsettings channel or on the accent settings. */
  g_object_unref (appearance);
  changes = 0;
  put ("xsettings", "/Net/ThemeName", "string", "Adwaita");
  put ("xsettings", "/Net/IconThemeName", "string", "Adwaita");
  sync_events ("xsettings");
  {
    GSettings *accent = g_settings_new ("net.vietnamlinuxfamily.caramos.control-center");

    g_settings_set_string (accent, "accent-color", "teal");
    pump (200);
    g_object_unref (accent);
  }
  g_assert_cmpint (changes, ==, 0);
  g_object_unref (settings);
  g_ptr_array_unref (seen);
  g_free (styles);
  g_free (light_file);
  g_free (dark_file);
  g_free (themes_dir);
  g_free (wallpapers);
  stop_bus ();
}

/* A styles file that cannot be used: the object is not available and set_dark writes nothing. */
static void
body_appearance_without_styles (void)
{
  const char *dirs[] = { "/nonexistent", NULL };
  CcAppearance *appearance;

  start_bus (TRUE);
  put ("xsettings", "/Net/ThemeName", "string", "Mint-Y-Dark-Aqua");
  appearance = cc_appearance_new_with_paths ("/nonexistent", dirs, "/nonexistent");
  g_assert_false (cc_appearance_available (appearance));
  /* The theme still tells the mode, by its name. */
  g_assert_true (cc_appearance_is_dark (appearance));
  cc_appearance_set_dark (appearance, FALSE);
  assert_get ("xsettings", "/Net/ThemeName", "Mint-Y-Dark-Aqua");
  g_object_unref (appearance);
  stop_bus ();
}

/* ---- notifications ---- */

static void
body_notifications (void)
{
  CcNotifications *notifications;
  int changes = 0;

  start_bus (TRUE);
  notifications = cc_notifications_new ();
  g_signal_connect (notifications, "changed", G_CALLBACK (count_changes), &changes);
  g_assert_true (cc_notifications_available (notifications));
  g_assert_true (pump_probe ());
  g_assert_true (cc_notifications_available (notifications)); /* xfconfd is there */
  g_assert_false (cc_notifications_quiet (notifications));

  cc_notifications_set_quiet (notifications, TRUE);
  assert_get ("xfce4-notifyd", "/do-not-disturb", "true");
  {
    GValue value = G_VALUE_INIT;

    g_assert_true (xfconf_channel_get_property (xfconf_channel_get ("xfce4-notifyd"), "/do-not-disturb", &value));
    g_assert_true (G_VALUE_HOLDS_BOOLEAN (&value));
    g_value_unset (&value);
  }
  g_assert_true (cc_notifications_quiet (notifications));
  g_assert_true (pump_until (&changes, 1));

  /* Another process turns it off, as the notification plugin does. */
  g_free (xq ("-c", "xfce4-notifyd", "-p", "/do-not-disturb", "-s", "false", NULL));
  g_assert_true (pump_until (&changes, 2));
  g_assert_false (cc_notifications_quiet (notifications));

  /* Another property of the channel is not ours. */
  put ("xfce4-notifyd", "/theme", "string", "Default");
  sync_events ("xfce4-notifyd");
  g_assert_cmpint (changes, ==, 2);
  g_object_unref (notifications);
  /* No handler is left: the channel outlives the object (the panel keeps libxfconf), and a change after dispose must
   * not reach it. A handler left behind would call a freed object. */
  g_free (xq ("-c", "xfce4-notifyd", "-p", "/do-not-disturb", "-s", "true", NULL));
  sync_events ("xfce4-notifyd");
  g_assert_cmpint (changes, ==, 2);
  stop_bus ();
}

/* ---- taskbar ---- */

static GPtrArray *spawned;

static gboolean
spawn_hook (const char *const *argv)
{
  char *joined = g_strjoinv (" ", (char **) argv);

  g_ptr_array_add (spawned, joined);
  return TRUE;
}

/* CaramOS's layout: the menu (1), the dock (2) and the tray and clock (3), each on its own panel; CENTRE has the dock
 * on panel-2, otherwise it sits in the menu's panel. */
static void
seed_panels (gboolean centre)
{
  put ("xfce4-panel", "/plugins/plugin-1", "string", "whiskermenu");
  put ("xfce4-panel", "/plugins/plugin-2", "string", "docklike");
  put ("xfce4-panel", "/plugins/plugin-3", "string", "systray");
  put ("xfce4-panel", "/plugins/plugin-4", "string", "clock");
  if (centre)
    {
      put_ints ("xfce4-panel", "/panels", 1, 2, 3, -1);
      put_ints ("xfce4-panel", "/panels/panel-1/plugin-ids", 1, -1);
      put_ints ("xfce4-panel", "/panels/panel-2/plugin-ids", 2, -1);
    }
  else
    {
      put_ints ("xfce4-panel", "/panels", 1, 3, -1);
      put_ints ("xfce4-panel", "/panels/panel-1/plugin-ids", 1, 2, -1);
      put_ints ("xfce4-panel", "/panels/panel-2/plugin-ids", 2, -1);
    }
  put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 4, -1);
}

static void
body_taskbar (void)
{
  CcTaskbar *taskbar;
  int changes = 0;

  start_bus (TRUE);
  spawned = g_ptr_array_new_with_free_func (g_free);
  cc_spawn_set_hook (spawn_hook);
  seed_panels (TRUE);
  taskbar = cc_taskbar_new ();
  g_signal_connect (taskbar, "changed", G_CALLBACK (count_changes), &changes);
  g_assert_cmpstr (cc_taskbar_get_alignment (taskbar), ==, CC_TASKBAR_CENTER);

  /* Already there: nothing is written, nothing restarts. */
  g_assert_true (cc_taskbar_set_alignment (taskbar, CC_TASKBAR_CENTER));
  g_assert_cmpint (changes, ==, 0);
  g_assert_cmpuint (spawned->len, ==, 0);
  g_assert_false (cc_taskbar_set_alignment (taskbar, "right"));

  g_assert_true (cc_taskbar_set_alignment (taskbar, CC_TASKBAR_LEFT));
  g_assert_cmpint (changes, ==, 1);
  g_assert_cmpuint (spawned->len, ==, 1);
  g_assert_cmpstr (g_ptr_array_index (spawned, 0), ==, "xfce4-panel --restart");
  g_assert_cmpstr (cc_taskbar_get_alignment (taskbar), ==, CC_TASKBAR_LEFT);
  /* The values are integers (as the panel writes them), and panel-2's own settings stay. */
  {
    GPtrArray *items = xfconf_channel_get_arrayv (xfconf_channel_get ("xfce4-panel"), "/panels");

    g_assert_nonnull (items);
    g_assert_cmpuint (items->len, ==, 2);
    for (guint i = 0; i < items->len; i++)
      g_assert_true (G_VALUE_HOLDS_INT (g_ptr_array_index (items, i)));
    xfconf_array_free (items);
  }
  assert_ints ("xfce4-panel", "/panels", "1,3");
  assert_ints ("xfce4-panel", "/panels/panel-1/plugin-ids", "1,2");
  assert_ints ("xfce4-panel", "/panels/panel-2/plugin-ids", "2");

  /* libxfconf sends a write in the background and cancels one still pending for the same property: the panel's main
   * loop has run long before the next click, so this one runs too. */
  pump (300);
  g_assert_true (cc_taskbar_set_alignment (taskbar, CC_TASKBAR_CENTER));
  g_assert_cmpint (changes, ==, 2);
  g_assert_cmpuint (spawned->len, ==, 2);
  g_assert_cmpstr (cc_taskbar_get_alignment (taskbar), ==, CC_TASKBAR_CENTER);
  assert_ints ("xfce4-panel", "/panels", "1,2,3");
  assert_ints ("xfce4-panel", "/panels/panel-1/plugin-ids", "1");
  assert_ints ("xfce4-panel", "/panels/panel-2/plugin-ids", "2");

  /* Another layout: unknown, and left alone. */
  put_ints ("xfce4-panel", "/panels", 1, 3, -1);
  sync_events ("xfce4-panel");
  g_assert_null (cc_taskbar_get_alignment (taskbar));
  g_assert_false (cc_taskbar_set_alignment (taskbar, CC_TASKBAR_LEFT));
  g_assert_cmpint (changes, ==, 2);
  g_assert_cmpuint (spawned->len, ==, 2);

  pump (300); /* the last write is done before the channel goes */
  g_object_unref (taskbar);
  cc_spawn_set_hook (NULL);
  g_ptr_array_unref (spawned);
  stop_bus ();
}

/* ---- panel clock ---- */

static void
seed_clock_panels (gboolean xfce_clock)
{
  put ("xfce4-panel", "/plugins/plugin-1", "string", "whiskermenu");
  put ("xfce4-panel", "/plugins/plugin-2", "string", "docklike");
  put ("xfce4-panel", "/plugins/plugin-3", "string", "systray");
  put ("xfce4-panel", "/plugins/plugin-4", "string", "clock");
  put ("xfce4-panel", "/plugins/plugin-5", "string", "pulseaudio");
  put ("xfce4-panel", "/plugins/plugin-6", "string", "separator");
  put_ints ("xfce4-panel", "/panels", 1, 2, 3, -1);
  put_ints ("xfce4-panel", "/panels/panel-1/plugin-ids", 1, -1);
  put_ints ("xfce4-panel", "/panels/panel-2/plugin-ids", 2, -1);
  if (xfce_clock)
    put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 4, 5, 6, -1);
  else
    put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 5, 6, -1);
}

/* What "changed" said about "shown", in order. */
typedef struct
{
  int count;
  gboolean shown[8];
} Record;

static void
record_shown (CcPanelClock *clock, Record *record)
{
  if (record->count < 8)
    record->shown[record->count] = cc_panel_clock_shown (clock);
  record->count++;
}

static CcPanelClock *
watch (gboolean xfce_clock, Record *record)
{
  CcPanelClock *clock;

  seed_clock_panels (xfce_clock);
  clock = cc_panel_clock_new ();
  g_signal_connect (clock, "changed", G_CALLBACK (record_shown), record);
  return clock;
}

/* What xfce4-panel does: adding a plugin writes its type, then the panel's list; removing it deletes its settings,
 * then writes the list. What migration 20261120100400 does while the panel runs: a new list, the plugin's settings
 * stay. */
static void
body_panel_clock_added_then_removed (void)
{
  Record record = { 0 };
  CcPanelClock *clock;

  /* Ticket H-1230: adding Xfce's clock to the right island hid the lunar one, and taking it out again left no clock
   * until the next login. The panel shows and removes what is added in it at once, and so does this. */
  start_bus (TRUE);
  clock = watch (FALSE, &record);
  g_assert_false (cc_panel_clock_shown (clock));
  put ("xfce4-panel", "/plugins/plugin-9", "string", "clock");
  put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 5, 6, 9, -1);
  g_assert_true (pump_until (&record.count, 1));
  g_assert_true (cc_panel_clock_shown (clock));
  drop ("xfce4-panel", "/plugins/plugin-9");
  put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 5, 6, -1);
  g_assert_true (pump_until (&record.count, 2));
  g_assert_false (cc_panel_clock_shown (clock));
  sync_events ("xfce4-panel");
  g_assert_cmpint (record.count, ==, 2);
  g_assert_true (record.shown[0]);
  g_assert_false (record.shown[1]);
  g_object_unref (clock);
  /* Disposed: later changes do not reach it (a handler left behind would call a freed object). */
  put ("xfce4-panel", "/plugins/plugin-9", "string", "clock");
  put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 5, 6, 9, -1);
  sync_events ("xfce4-panel");
  g_assert_cmpint (record.count, ==, 2);
  stop_bus ();
}

static void
body_panel_clock_of_the_last_login_removed (void)
{
  Record record = { 0 };
  CcPanelClock *clock;

  start_bus (TRUE);
  clock = watch (TRUE, &record);
  g_assert_true (cc_panel_clock_shown (clock));
  drop ("xfce4-panel", "/plugins/plugin-4");
  put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 5, 6, -1);
  g_assert_true (pump_until (&record.count, 1));
  g_assert_false (cc_panel_clock_shown (clock));
  sync_events ("xfce4-panel");
  g_assert_cmpint (record.count, ==, 1);
  g_assert_false (record.shown[0]);
  g_object_unref (clock);
  stop_bus ();
}

static void
body_panel_clock_waits_for_the_panel (void)
{
  Record record = { 0 };
  CcPanelClock *clock;

  /* A clock only left out of the list is on the taskbar until the panel starts again: never two clocks. */
  start_bus (TRUE);
  clock = watch (TRUE, &record);
  put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 5, 6, -1);
  sync_events ("xfce4-panel");
  g_assert_true (cc_panel_clock_shown (clock));
  g_assert_cmpint (record.count, ==, 0);
  g_object_unref (clock);
  stop_bus ();
}

static void
body_panel_clock_other_plugins_change_nothing (void)
{
  Record record = { 0 };
  CcPanelClock *clock;

  start_bus (TRUE);
  clock = watch (TRUE, &record);
  drop ("xfce4-panel", "/plugins/plugin-6");
  put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 4, 5, -1);
  put ("xfce4-panel", "/plugins/plugin-10", "string", "separator");
  put_ints ("xfce4-panel", "/panels/panel-2/plugin-ids", 2, 10, -1);
  sync_events ("xfce4-panel");
  g_assert_true (cc_panel_clock_shown (clock));
  drop ("xfce4-panel", "/plugins/plugin-4");
  put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 5, -1);
  put ("xfce4-panel", "/plugins/plugin-11", "string", "launcher");
  put_ints ("xfce4-panel", "/panels/panel-1/plugin-ids", 1, 11, -1);
  g_assert_true (pump_until (&record.count, 1));
  sync_events ("xfce4-panel");
  g_assert_false (cc_panel_clock_shown (clock));
  g_assert_cmpint (record.count, ==, 1);
  g_assert_false (record.shown[0]);
  g_object_unref (clock);
  stop_bus ();
}

static void
body_panel_clock_one_of_two_removed (void)
{
  Record record = { 0 };
  CcPanelClock *clock;

  start_bus (TRUE);
  seed_clock_panels (TRUE);
  put ("xfce4-panel", "/plugins/plugin-8", "string", "clock");
  put_ints ("xfce4-panel", "/panels/panel-1/plugin-ids", 1, 8, -1);
  clock = cc_panel_clock_new ();
  g_signal_connect (clock, "changed", G_CALLBACK (record_shown), &record);
  g_assert_true (cc_panel_clock_shown (clock));
  drop ("xfce4-panel", "/plugins/plugin-4");
  put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 5, 6, -1);
  sync_events ("xfce4-panel");
  g_assert_true (cc_panel_clock_shown (clock)); /* the clock of panel 1 is still there */
  drop ("xfce4-panel", "/plugins/plugin-8");
  put_ints ("xfce4-panel", "/panels/panel-1/plugin-ids", 1, -1);
  g_assert_true (pump_until (&record.count, 1));
  g_assert_false (cc_panel_clock_shown (clock));
  sync_events ("xfce4-panel");
  g_assert_cmpint (record.count, ==, 1);
  g_object_unref (clock);
  stop_bus ();
}

static void
body_panel_clock_only_panels_in_use (void)
{
  Record record = { 0 };
  CcPanelClock *clock;

  start_bus (TRUE);
  seed_clock_panels (FALSE);
  /* A panel that is not in /panels is not on the screen. */
  put ("xfce4-panel", "/plugins/plugin-7", "string", "clock");
  put_ints ("xfce4-panel", "/panels/panel-4/plugin-ids", 7, -1);
  clock = cc_panel_clock_new ();
  g_signal_connect (clock, "changed", G_CALLBACK (record_shown), &record);
  g_assert_false (cc_panel_clock_shown (clock));
  /* A panel of its own, once it is in the list. */
  put_ints ("xfce4-panel", "/panels", 1, 2, 3, 4, -1);
  g_assert_true (pump_until (&record.count, 1));
  g_assert_true (cc_panel_clock_shown (clock));
  g_object_unref (clock);
  stop_bus ();
}

/* The CaramOS clock (clock-2): it hides the Control Center's clock as Xfce's does, and "caramos" tells it apart;
 * an Xfce clock beside it leaves "caramos" alone. */
static void
body_panel_clock_caramos (void)
{
  Record record = { 0 };
  CcPanelClock *clock;

  start_bus (TRUE);
  clock = watch (FALSE, &record);
  g_assert_false (cc_panel_clock_shown (clock));
  g_assert_false (cc_panel_clock_caramos (clock));
  put ("xfce4-panel", "/plugins/plugin-9", "string", "caramos-clock");
  put_ints ("xfce4-panel", "/panels/panel-1/plugin-ids", 1, 9, -1);
  g_assert_true (pump_until (&record.count, 1));
  g_assert_true (cc_panel_clock_shown (clock));
  g_assert_true (cc_panel_clock_caramos (clock));
  put ("xfce4-panel", "/plugins/plugin-10", "string", "clock");
  put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 5, 6, 10, -1);
  sync_events ("xfce4-panel");
  g_assert_cmpint (record.count, ==, 1);
  drop ("xfce4-panel", "/plugins/plugin-9");
  put_ints ("xfce4-panel", "/panels/panel-1/plugin-ids", 1, -1);
  g_assert_true (pump_until (&record.count, 2));
  g_assert_true (cc_panel_clock_shown (clock)); /* Xfce's is still there */
  g_assert_false (cc_panel_clock_caramos (clock));
  drop ("xfce4-panel", "/plugins/plugin-10");
  put_ints ("xfce4-panel", "/panels/panel-3/plugin-ids", 3, 5, 6, -1);
  g_assert_true (pump_until (&record.count, 3));
  g_assert_false (cc_panel_clock_shown (clock));
  g_object_unref (clock);
  stop_bus ();
}

/* ---- event sounds ---- */

static void
body_event_sounds (void)
{
  CcEventSounds *sounds;

  start_bus (TRUE);
  put ("xsettings", "/Net/EnableEventSounds", "bool", "true");
  sounds = cc_event_sounds_new ();
  assert_get ("xsettings", "/Gtk/Modules", "canberra-gtk-module");

  /* The switch goes off in another process (Settings Manager): the module leaves the list, which is a reset and not
   * an empty string. */
  g_free (xq ("-c", "xsettings", "-p", "/Net/EnableEventSounds", "-s", "false", NULL));
  wait_get ("xsettings", "/Gtk/Modules", "");
  {
    XfconfChannel *channel = xfconf_channel_get ("xsettings");

    sync_events ("xsettings");
    g_assert_false (xfconf_channel_has_property (channel, "/Gtk/Modules"));
  }

  /* The other switch, with a module of someone else's in the list. */
  put ("xsettings", "/Gtk/Modules", "string", "gail");
  put ("xsettings", "/Net/EnableInputFeedbackSounds", "bool", "true");
  wait_get ("xsettings", "/Gtk/Modules", "gail:canberra-gtk-module");
  put ("xsettings", "/Gtk/Modules", "string", "gail:canberra-gtk-module:atk-bridge");
  g_free (xq ("-c", "xsettings", "-p", "/Net/EnableInputFeedbackSounds", "-s", "false", NULL));
  wait_get ("xsettings", "/Gtk/Modules", "gail:atk-bridge");

  /* Disposed: later changes are not applied (and no handler is left to call a freed object). */
  g_object_unref (sounds);
  g_free (xq ("-c", "xsettings", "-p", "/Net/EnableEventSounds", "-s", "true", NULL));
  sync_events ("xsettings");
  assert_get ("xsettings", "/Gtk/Modules", "gail:atk-bridge");
  stop_bus ();
}

static void
body_event_sounds_on_start (void)
{
  CcEventSounds *sounds;

  start_bus (TRUE);
  put ("xsettings", "/Net/EnableInputFeedbackSounds", "bool", "true");
  put ("xsettings", "/Gtk/Modules", "string", "canberra-gtk-module:gail");
  sounds = cc_event_sounds_new ();
  assert_get ("xsettings", "/Gtk/Modules", "gail:canberra-gtk-module");
  g_object_unref (sounds);
  stop_bus ();
}

/* ---- night light ---- */

static int gamma_calls;
static double gamma_last[3];

static gboolean
gamma_hook (const double multipliers[3])
{
  gamma_calls++;
  for (int i = 0; i < 3; i++)
    gamma_last[i] = multipliers[i];
  return TRUE;
}

static void
assert_gamma (int calls, const double expected[3])
{
  g_assert_cmpint (gamma_calls, ==, calls);
  for (int i = 0; i < 3; i++)
    g_assert_cmpfloat (gamma_last[i], ==, expected[i]);
}

/* On with the choice kept, the ramps are set again each time the screens change; off, they are left alone. */
static void
body_night_light (void)
{
  const double white[3] = { 1.0, 1.0, 1.0 };
  double warm[3];
  CcNightLight *light;
  GdkScreen *screen;

  g_setenv ("NO_AT_BRIDGE", "1", TRUE);
  g_assert_true (gtk_init_check (NULL, NULL)); /* the wrapper skipped the test without a display */
  screen = gdk_screen_get_default ();
  cc_white_point (CC_NIGHT_LIGHT_TEMPERATURE, warm);
  start_bus (TRUE);
  cc_nightlight_set_gamma_hook (gamma_hook);
  light = cc_night_light_new ();
  g_assert_false (cc_night_light_enabled (light));
  cc_night_light_apply (light);
  g_signal_emit_by_name (screen, "monitors-changed");
  g_assert_cmpint (gamma_calls, ==, 0);

  /* Turned on by another process: every change of the screens sets the warm ramps again. */
  put ("caramos-control-center", "/night-light", "bool", "true");
  for (gint64 end = g_get_monotonic_time () + 30 * G_USEC_PER_SEC;
       !cc_night_light_enabled (light) && g_get_monotonic_time () < end;)
    pump (20);
  g_assert_true (cc_night_light_enabled (light));
  g_signal_emit_by_name (screen, "monitors-changed");
  assert_gamma (1, warm);
  g_signal_emit_by_name (screen, "monitors-changed");
  assert_gamma (2, warm);

  /* Turned off: the ramps go back to linear once; later changes of the screens leave them alone. */
  cc_night_light_set_enabled (light, FALSE);
  assert_gamma (3, white);
  g_assert_false (cc_night_light_enabled (light));
  g_signal_emit_by_name (screen, "monitors-changed");
  g_assert_cmpint (gamma_calls, ==, 3);
  cc_night_light_set_enabled (light, TRUE);
  assert_gamma (4, warm);
  g_assert_true (cc_night_light_enabled (light));

  /* Gone: the screen's signal does not reach a freed object. */
  g_object_unref (light);
  g_signal_emit_by_name (screen, "monitors-changed");
  g_assert_cmpint (gamma_calls, ==, 4);
  assert_get ("caramos-control-center", "/night-light", "true"); /* the choice was kept */
  cc_nightlight_set_gamma_hook (NULL);
  stop_bus ();
}

int
main (int argc, char **argv)
{
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/backends/without-xfconfd", test_backends_without_xfconfd);
  g_test_add_func ("/backends/panel-clock-watches", test_panel_clock_watches);
  g_test_add_data_func ("/backends/appearance-set-dark-writes", body_appearance_set_dark_writes,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/appearance-without-styles", body_appearance_without_styles,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/notifications", body_notifications,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/taskbar", body_taskbar,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/clock-added-then-removed", body_panel_clock_added_then_removed,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/clock-last-login-removed", body_panel_clock_of_the_last_login_removed,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/clock-waits-for-the-panel", body_panel_clock_waits_for_the_panel,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/clock-other-plugins", body_panel_clock_other_plugins_change_nothing,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/clock-one-of-two", body_panel_clock_one_of_two_removed,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/clock-panels-in-use", body_panel_clock_only_panels_in_use,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/clock-caramos", body_panel_clock_caramos, in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/sounds-follow-the-switches", body_event_sounds,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/sounds-on-start", body_event_sounds_on_start,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/backends/night-light-follows-the-screens", body_night_light,
                        in_subprocess_with_display);
  return g_test_run ();
}
