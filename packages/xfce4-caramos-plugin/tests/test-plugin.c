/*
 * CaramOS Control Center for the Xfce panel: tests of the whole Control Center, as the panel plugin makes it.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The box comes from cc_control_center_new, the function cc-plugin.c packs into the panel; no panel is needed. Each
 * test runs in a subprocess with a private dbus-daemon that is both the session and the system bus (so the D-Bus
 * name, the actions and every service lookup stay in the test), libpulse pointed at no server or, when pulseaudio is
 * installed, at a private one, and the real xfconfd for the test that needs a panel layout (skipped without it).
 * cc_spawn and the Night Light's X calls are replaced, so nothing real is started or changed. A display is needed
 * (Xvfb in `make check`); without one the program exits 77.
 *
 * The test that needs xfconfd is built from this same file as test-plugin-xfconf (CC_TEST_PLUGIN_XFCONF), the only
 * binary with the leak suppressions libxfconf needs: in this one a leak in any of our signal handlers is reported.
 */

#include <gio/gio.h>
#include <glib/gstdio.h>
#include <gdk/gdkkeysyms.h>
#include <gtk/gtk.h>
#include <signal.h>
#include <stdarg.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <xfconf/xfconf.h>

#include "cc-clockitem.h"
#include "cc-today.h"
#include "cc-control-center.h"
#include "cc-dbus.h"
#include "cc-drives.h"
#include "cc-indicator.h"
#include "cc-nightlight.h"
#include "cc-util.h"
#include "cc-widgets.h"

/* Each of the two binaries registers only its own tests; the others' bodies and helpers stay unused. */
#pragma GCC diagnostic ignored "-Wunused-function"

#if defined(__SANITIZE_ADDRESS__) && defined(CC_TEST_PLUGIN_XFCONF)
/* As in test-backends-dbus.c: what libxfconf keeps of the property-changed signals it receives (it has no symbols to
 * name it more narrowly). These also hide leaks in our own signal handlers, so only test-plugin-xfconf has them. */
const char *
__lsan_default_suppressions (void)
{
  return "leak:g_closure_invoke\nleak:g_dbus_message_new_from_blob\n";
}
#endif

/* ---- environment ---- */

static char *tmp_root;
static char *bus_address;
static GPid bus_pid;
static GPid pulse_pid;
static GPtrArray *spawned;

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

static void
die_with_parent (gpointer data)
{
  prctl (PR_SET_PDEATHSIG, SIGTERM);
}

static void
stop_child (GPid pid)
{
  kill (pid, SIGTERM);
  waitpid (pid, NULL, 0);
  g_spawn_close_pid (pid);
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

static gboolean
have_pulse (void)
{
  static const char *const programs[] = { "pulseaudio", "pactl" };

  for (guint i = 0; i < G_N_ELEMENTS (programs); i++)
    {
      char *path = g_find_program_in_path (programs[i]);

      if (path == NULL)
        return FALSE;
      g_free (path);
    }
  return TRUE;
}

static gboolean
record_spawn (const char *const *argv)
{
  g_ptr_array_add (spawned, g_strjoinv (" ", (char **) argv));
  return TRUE;
}

static gboolean
no_gamma (const double multipliers[3])
{
  return TRUE;
}

static GList *
no_drives (void)
{
  return NULL;
}

/* Compiles the accent schema (and Mint's portal stand-in) into the temporary root, for GSettings. */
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

/* The private bus, as the session and the system bus; with WITH_XFCONFD the real xfconfd is activated on it. */
static void
start_bus (gboolean with_xfconfd)
{
  GError *error = NULL;
  char *data, *services, *socket, *conf, *config_arg, *text, *run, *client;
  char *argv[] = { (char *) "dbus-daemon", (char *) "--nofork", (char *) "--print-address=1", NULL, NULL };
  int out_fd;
  GIOChannel *channel;

  tmp_root = g_dir_make_tmp ("cc-plugin-XXXXXX", &error);
  g_assert_no_error (error);
  data = under_root ("data");
  run = under_root ("run");
  g_mkdir (run, 0700);
  g_setenv ("HOME", tmp_root, TRUE);
  g_setenv ("XDG_RUNTIME_DIR", run, TRUE);
  g_setenv ("XDG_CONFIG_HOME", tmp_root, TRUE);
  g_setenv ("XDG_DATA_HOME", data, TRUE);
  {
    /* The system's folders stay after ours: GTK finds its hicolor icon theme there. */
    char *dirs = g_strdup_printf ("%s:/usr/local/share:/usr/share", data);

    g_setenv ("XDG_DATA_DIRS", dirs, TRUE);
    g_free (dirs);
  }
  g_setenv ("XDG_CACHE_HOME", tmp_root, TRUE);
  g_setenv ("XDG_CONFIG_DIRS", tmp_root, TRUE);
  g_setenv ("GSETTINGS_BACKEND", "memory", TRUE);
  /* No CaramOS Looks unless a test brings one: the machine's own (/usr/share/caramos-ota/customize) would turn the
   * Taskbar tile into CaramOS Looks' (cc_look_installed). */
  g_setenv ("CARAMOS_CC_LOOKS_DIR", "/nonexistent", FALSE);
  /* libpulse must not start a server of its own, and finds none unless a test starts one. */
  client = under_root ("client.conf");
  g_file_set_contents (client, "autospawn = no\n", -1, &error);
  g_assert_no_error (error);
  g_setenv ("PULSE_CLIENTCONFIG", client, TRUE);
  g_setenv ("PULSE_SERVER", "unix:/nonexistent", TRUE);
  install_schemas ();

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
  socket = under_root ("bus");
  conf = under_root ("bus.conf");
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
  g_assert_cmpint (g_io_channel_read_line (channel, &bus_address, NULL, NULL, &error), ==, G_IO_STATUS_NORMAL);
  g_assert_no_error (error);
  g_io_channel_unref (channel);
  g_strstrip (bus_address);
  g_setenv ("DBUS_SESSION_BUS_ADDRESS", bus_address, TRUE);
  g_setenv ("DBUS_SYSTEM_BUS_ADDRESS", bus_address, TRUE);
  g_free (text);
  g_free (config_arg);
  g_free (conf);
  g_free (socket);
  g_free (services);
  g_free (client);
  g_free (run);
  g_free (data);

  spawned = g_ptr_array_new_with_free_func (g_free);
  cc_spawn_set_hook (record_spawn);
  cc_nightlight_set_gamma_hook (no_gamma);
  cc_drives_backend_set_source (no_drives);
}

static void
stop_bus (void)
{
  cc_spawn_set_hook (NULL);
  g_clear_pointer (&spawned, g_ptr_array_unref);
  if (pulse_pid != 0)
    {
      stop_child (pulse_pid);
      pulse_pid = 0;
    }
  stop_child (bus_pid);
  g_usleep (200000); /* xfconfd leaves with its bus; nothing may write to tmp_root after it is removed */
  remove_tree (tmp_root);
  g_clear_pointer (&tmp_root, g_free);
  g_clear_pointer (&bus_address, g_free);
}

/* Runs the main loop until EXPR holds (FALSE after 8 s). */
#define WAIT(expr) \
  ({ \
    gint64 end_ = g_get_monotonic_time () + 30 * G_USEC_PER_SEC; \
    while (!(expr) && g_get_monotonic_time () < end_) \
      { \
        while (g_main_context_iteration (NULL, FALSE)) \
          ; \
        g_usleep (2000); \
      } \
    (expr) ? TRUE : FALSE; \
  })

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

/* A private pulseaudio with one null sink (Alpha at 40 %); libpulse finds it. */
static void
start_pulse (void)
{
  GError *error = NULL;
  /* Not "pulse": the server keeps its state in $XDG_CONFIG_HOME/pulse. */
  char *socket = under_root ("pulse-socket");
  char *protocol = g_strdup_printf ("--load=module-native-protocol-unix socket=%s auth-anonymous=1", socket);
  char *argv[] = { (char *) "pulseaudio", (char *) "-n", (char *) "--daemonize=no", (char *) "--exit-idle-time=-1",
                   (char *) "--use-pid-file=no", (char *) "--realtime=no", (char *) "--high-priority=no",
                   (char *) "--log-target=stderr", (char *) "--log-level=error",
                   (char *) "--load=module-null-sink sink_name=a sink_properties=device.description=Alpha",
                   protocol, NULL };
  char *server;
  gboolean ready;
  int status;

  g_spawn_async (NULL, argv, NULL,
                 G_SPAWN_SEARCH_PATH | G_SPAWN_DO_NOT_REAP_CHILD | G_SPAWN_STDOUT_TO_DEV_NULL
                     | G_SPAWN_STDERR_TO_DEV_NULL,
                 die_with_parent, NULL, &pulse_pid, &error);
  g_assert_no_error (error);
  ready = WAIT (g_file_test (socket, G_FILE_TEST_EXISTS));
  g_assert_true (ready);
  server = g_strdup_printf ("unix:%s", socket);
  g_setenv ("PULSE_SERVER", server, TRUE);
  /* The socket file comes a moment before the server takes connections. */
  ready = WAIT (g_spawn_command_line_sync ("pactl set-sink-volume a 40%", NULL, NULL, &status, &error)
                && g_spawn_check_wait_status (status, NULL));
  g_assert_no_error (error);
  g_assert_true (ready);
  g_free (server);
  g_free (protocol);
  g_free (socket);
}

/* ---- xfconf, written as another process (xfconf-query) ---- */

static void
xq (const char *first, ...)
{
  GPtrArray *argv = g_ptr_array_new ();
  GError *error = NULL;
  int status;
  va_list args;

  g_ptr_array_add (argv, (char *) "xfconf-query");
  va_start (args, first);
  for (const char *arg = first; arg != NULL; arg = va_arg (args, const char *))
    g_ptr_array_add (argv, (char *) arg);
  va_end (args);
  g_ptr_array_add (argv, NULL);
  g_spawn_sync (NULL, (char **) argv->pdata, NULL, G_SPAWN_SEARCH_PATH | G_SPAWN_STDERR_TO_DEV_NULL, NULL, NULL, NULL,
                NULL, &status, &error);
  g_assert_no_error (error);
  g_assert_true (g_spawn_check_wait_status (status, NULL));
  g_ptr_array_free (argv, TRUE);
}

/* The panels of CaramOS Xfce: menu, dock, right island; with XFCE_CLOCK Xfce's clock in the island. */
static void
seed_panels (gboolean xfce_clock)
{
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-1", "-n", "-t", "string", "-s", "whiskermenu", NULL);
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-2", "-n", "-t", "string", "-s", "docklike", NULL);
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-3", "-n", "-t", "string", "-s", "systray", NULL);
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-4", "-n", "-t", "string", "-s", "clock", NULL);
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-5", "-n", "-t", "string", "-s", "caramos-control-center", NULL);
  xq ("-c", "xfce4-panel", "-p", "/panels", "-n", "-a", "-t", "int", "-s", "1", "-t", "int", "-s", "2", "-t", "int",
      "-s", "3", NULL);
  xq ("-c", "xfce4-panel", "-p", "/panels/panel-1/plugin-ids", "-n", "-a", "-t", "int", "-s", "1", NULL);
  xq ("-c", "xfce4-panel", "-p", "/panels/panel-2/plugin-ids", "-n", "-a", "-t", "int", "-s", "2", NULL);
  if (xfce_clock)
    xq ("-c", "xfce4-panel", "-p", "/panels/panel-3/plugin-ids", "-n", "-a", "-t", "int", "-s", "3", "-t", "int",
        "-s", "4", "-t", "int", "-s", "5", NULL);
  else
    xq ("-c", "xfce4-panel", "-p", "/panels/panel-3/plugin-ids", "-n", "-a", "-t", "int", "-s", "3", "-t", "int",
        "-s", "5", NULL);
}

/* ---- the Control Center, as the plugin makes it ---- */

/* The box in a window of its own, as the plugin is in the panel. */
static GtkWidget *
make_control_center (GtkWidget **box)
{
  GtkWidget *window = gtk_window_new (GTK_WINDOW_TOPLEVEL);

  *box = cc_control_center_new ();
  gtk_container_add (GTK_CONTAINER (window), *box);
  gtk_widget_show (window);
  return window;
}

/* A connection of the test's own, to call the Control Center as caramos-volume does from another process. */
static GDBusConnection *
other_process (void)
{
  GError *error = NULL;
  GDBusConnection *connection = g_dbus_connection_new_for_address_sync (
      bus_address, G_DBUS_CONNECTION_FLAGS_AUTHENTICATION_CLIENT | G_DBUS_CONNECTION_FLAGS_MESSAGE_BUS_CONNECTION,
      NULL, NULL, &error);

  g_assert_no_error (error);
  return connection;
}

/* The unique name of the owner of the Control Center's name, or NULL. Free with g_free. */
static char *
name_owner (GDBusConnection *connection)
{
  GVariant *reply = g_dbus_connection_call_sync (connection, "org.freedesktop.DBus", "/org/freedesktop/DBus",
                                                 "org.freedesktop.DBus", "GetNameOwner",
                                                 g_variant_new ("(s)", CC_DBUS_NAME), G_VARIANT_TYPE ("(s)"),
                                                 G_DBUS_CALL_FLAGS_NONE, -1, NULL, NULL);
  char *owner = NULL;

  if (reply != NULL)
    {
      g_variant_get (reply, "(s)", &owner);
      g_variant_unref (reply);
    }
  return owner;
}

/* TRUE when the name has an owner other than CONNECTION. */
static gboolean
owned_by_other (GDBusConnection *connection)
{
  char *owner = name_owner (connection);
  gboolean other = owner != NULL && g_strcmp0 (owner, g_dbus_connection_get_unique_name (connection)) != 0;

  g_free (owner);
  return other;
}

static guint32
bus_name_call (GDBusConnection *connection, const char *method, GVariant *parameters)
{
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_sync (connection, "org.freedesktop.DBus", "/org/freedesktop/DBus",
                                                 "org.freedesktop.DBus", method, parameters, G_VARIANT_TYPE ("(u)"),
                                                 G_DBUS_CALL_FLAGS_NONE, -1, NULL, &error);
  guint32 result;

  g_assert_no_error (error);
  g_variant_get (reply, "(u)", &result);
  g_variant_unref (reply);
  return result;
}

static gboolean
name_has_owner (GDBusConnection *connection)
{
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_sync (connection, "org.freedesktop.DBus", "/org/freedesktop/DBus",
                                                 "org.freedesktop.DBus", "NameHasOwner",
                                                 g_variant_new ("(s)", CC_DBUS_NAME), G_VARIANT_TYPE ("(b)"),
                                                 G_DBUS_CALL_FLAGS_NONE, -1, NULL, &error);
  gboolean owned;

  g_assert_no_error (error);
  g_variant_get (reply, "(b)", &owned);
  g_variant_unref (reply);
  return owned;
}

static void
activated (GObject *source, GAsyncResult *result, gpointer user_data)
{
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_finish (G_DBUS_CONNECTION (source), result, &error);

  g_assert_no_error (error);
  g_variant_unref (reply);
  *(gboolean *) user_data = TRUE;
}

/* What caramos-volume runs: gdbus call ... --method org.gtk.Actions.Activate "'osd'" "[<'output'>]" '{}'. The
 * answer comes once the action ran: the main loop runs meanwhile, since this process answers. */
static void
activate (GDBusConnection *connection, const char *action, GVariant *parameter)
{
  GVariantBuilder parameters;
  gboolean done = FALSE;

  g_variant_builder_init (&parameters, G_VARIANT_TYPE ("av"));
  if (parameter != NULL)
    g_variant_builder_add (&parameters, "v", parameter);
  g_dbus_connection_call (connection, CC_DBUS_NAME, CC_DBUS_PATH, "org.gtk.Actions", "Activate",
                          g_variant_new ("(sava{sv})", action, &parameters, NULL), NULL, G_DBUS_CALL_FLAGS_NONE, 20000,
                          NULL, activated, &done);
  /* The call arrives while the panel's main loop stands still: GDBus's own thread says at once when there is no object. */
  g_usleep (200 * 1000);
  g_assert_true (WAIT (done));
}

static void
watch_finalized (gpointer object, GPtrArray *watched)
{
  gpointer *slot = g_new (gpointer, 1);

  *slot = object;
  g_object_add_weak_pointer (object, slot);
  g_ptr_array_add (watched, slot);
}

static gboolean
all_finalized (GPtrArray *watched)
{
  for (guint i = 0; i < watched->len; i++)
    if (*(gpointer *) g_ptr_array_index (watched, i) != NULL)
      return FALSE;
  return TRUE;
}


/* The first widget under ROOT (ROOT included) for which MATCH says yes. */
static GtkWidget *
find (GtkWidget *root, gboolean (*match) (GtkWidget *widget, const char *text), const char *text)
{
  GtkWidget *found = NULL;
  GList *children;

  if (match (root, text))
    return root;
  if (!GTK_IS_CONTAINER (root))
    return NULL;
  children = gtk_container_get_children (GTK_CONTAINER (root));
  for (GList *child = children; child != NULL && found == NULL; child = child->next)
    found = find (child->data, match, text);
  g_list_free (children);
  return found;
}

static gboolean
has_tooltip (GtkWidget *widget, const char *text)
{
  char *tooltip = gtk_widget_get_tooltip_text (widget);
  gboolean same = GTK_IS_BUTTON (widget) && g_strcmp0 (tooltip, text) == 0;

  g_free (tooltip);
  return same;
}

static gboolean
is_label (GtkWidget *widget, const char *text)
{
  return GTK_IS_LABEL (widget) && g_strcmp0 (gtk_label_get_text (GTK_LABEL (widget)), text) == 0;
}

/* The button that holds the label TEXT. */
static GtkWidget *
button_with_label (GtkWidget *root, const char *text)
{
  GtkWidget *label = find (root, is_label, text);
  GtkWidget *button = label != NULL ? gtk_widget_get_ancestor (label, GTK_TYPE_BUTTON) : NULL;

  g_assert_nonnull (button);
  return button;
}

static gboolean
press_key (GtkWidget *window, guint keyval)
{
  GdkEvent *event = gdk_event_new (GDK_KEY_PRESS);
  gboolean handled = FALSE;

  event->key.keyval = keyval;
  g_signal_emit_by_name (window, "key-press-event", event, &handled);
  gdk_event_free (event);
  return handled;
}

static void
release_on (GtkWidget *widget)
{
  GdkEvent *event = gdk_event_new (GDK_BUTTON_RELEASE);
  gboolean handled = FALSE;

  event->button.button = 1;
  event->button.time = GDK_CURRENT_TIME;
  g_signal_emit_by_name (widget, "button-release-event", event, &handled);
  gdk_event_free (event);
}

/* A press of BUTTON with PRESS_STATE held, then its release with RELEASE_STATE held (Ctrl can change in between).
 * Returns whether the press was handled (stopped the panel's own menu). */
static gboolean
click_on (GtkWidget *widget, guint button, GdkModifierType press_state, GdkModifierType release_state)
{
  gboolean handled = FALSE, ignored = FALSE;
  GdkEvent *event = gdk_event_new (GDK_BUTTON_PRESS);

  event->button.button = button;
  event->button.state = press_state;
  event->button.time = GDK_CURRENT_TIME;
  g_signal_emit_by_name (widget, "button-press-event", event, &handled);
  gdk_event_free (event);
  event = gdk_event_new (GDK_BUTTON_RELEASE);
  event->button.button = button;
  event->button.state = release_state;
  event->button.time = GDK_CURRENT_TIME;
  g_signal_emit_by_name (widget, "button-release-event", event, &ignored);
  gdk_event_free (event);
  /* Let the popup map, then grab, before the next click. */
  pump (100);
  return handled;
}

/* The pointer moves over WIDGET at X (WIDGET's own coordinates). */
static void
move_over (GtkWidget *widget, int x)
{
  gboolean ignored = FALSE;
  GdkEvent *event = gdk_event_new (GDK_MOTION_NOTIFY);

  event->motion.x = x;
  event->motion.y = gtk_widget_get_allocated_height (widget) / 2;
  g_signal_emit_by_name (widget, "motion-notify-event", event, &ignored);
  gdk_event_free (event);
}

/* The pointer moves over WIDGET at X, Y (WIDGET's own coordinates). */
static void
move_over_at (GtkWidget *widget, int x, int y)
{
  gboolean ignored = FALSE;
  GdkEvent *event = gdk_event_new (GDK_MOTION_NOTIFY);

  event->motion.x = x;
  event->motion.y = y;
  g_signal_emit_by_name (widget, "motion-notify-event", event, &ignored);
  gdk_event_free (event);
}

/* The middle of PART from top to bottom, in the coordinates of WIDGET it is in. */
static int
middle_y_of (GtkWidget *part, GtkWidget *widget)
{
  int x = -1, y = -1;

  g_assert_true (
      gtk_widget_translate_coordinates (part, widget, 0, gtk_widget_get_allocated_height (part) / 2, &x, &y));
  return y;
}

/* The middle of PART, in the coordinates of WIDGET it is in. */
static int
middle_of (GtkWidget *part, GtkWidget *widget)
{
  int x = -1, y = -1;

  g_assert_true (gtk_widget_translate_coordinates (part, widget, gtk_widget_get_allocated_width (part) / 2, 0, &x, &y));
  return x;
}

/* ---- the tests ---- */

static void
body_construct_twice_frees_all (void)
{
  GDBusConnection *bus;

  start_bus (FALSE);
  if (have_pulse ())
    start_pulse (); /* so that the OSD is made, and freed */
  bus = other_process ();
  for (int round = 0; round < 2; round++)
    {
      GPtrArray *watched = g_ptr_array_new_with_free_func (g_free);
      GtkWidget *box, *window = make_control_center (&box);
      CcBackends *b = cc_control_center_backends (box);
      gpointer objects[] = { b->audio,        b->network,       b->vpn,     b->bluetooth,   b->battery,
                             b->profiles,     b->appearance,    b->night_light, b->notifications, b->taskbar,
                             b->panel_clock,  b->brightness,    b->ddc,     b->drives,      b->look,
                             cc_control_center_popup (box), cc_control_center_clock (box),
                             cc_control_center_indicator (box), cc_control_center_actions (box) };

      /* The name is the Control Center's (each round: the first one gave it back), and the box shows the clock and
       * the indicator, in that order. */
      g_assert_true (WAIT (name_has_owner (bus)));
      {
        GList *children = gtk_container_get_children (GTK_CONTAINER (box));

        g_assert_cmpuint (g_list_length (children), ==, 2);
        g_assert_true (children->data == cc_control_center_clock (box));
        g_assert_cmpstr (gtk_widget_get_name (children->data), ==, "clock-button");
        g_assert_cmpstr (gtk_widget_get_name (children->next->data), ==, "caramos-cc-indicator");
        g_list_free (children);
      }
      g_assert_true (gtk_widget_get_visible (cc_control_center_clock (box))); /* no xfconfd: no Xfce clock */
      for (guint i = 0; i < G_N_ELEMENTS (objects); i++)
        watch_finalized (objects[i], watched);
      pump (300);

      /* The windows made on demand go too: the OSD after a sound key (only with a sound server), the calendar after a
       * click on the clock. */
      if (pulse_pid != 0)
        g_assert_true (WAIT (cc_audio_backend_state (b->audio)->available
                             && cc_audio_state_device (cc_audio_backend_state (b->audio), "output") != NULL));
      activate (bus, "osd", g_variant_new_string ("output"));
      if (pulse_pid != 0)
        {
          g_assert_true (WAIT (cc_control_center_osd (box) != NULL));
          watch_finalized (cc_control_center_osd (box), watched);
        }
      release_on (cc_control_center_clock (box));
      g_assert_nonnull (cc_control_center_calendar (box));
      watch_finalized (cc_control_center_calendar (box), watched);
      pump (100);

      gtk_widget_destroy (window);
      /* Every service, window and widget is finalized, and the name is free again. */
      g_assert_true (WAIT (all_finalized (watched)));
      g_assert_true (WAIT (!name_has_owner (bus)));
      g_ptr_array_unref (watched);
    }
  g_object_unref (bus);
  pump (200);
  stop_bus ();
}

static void
body_osd_action_shows_osd (void)
{
  GDBusConnection *bus;
  GtkWidget *box, *window;
  CcBackends *b;
  CcOsd *osd;
  gint64 shown_at;

  start_bus (FALSE);
  start_pulse ();
  bus = other_process ();
  window = make_control_center (&box);
  b = cc_control_center_backends (box);
  g_assert_true (WAIT (name_has_owner (bus)));
  g_assert_true (WAIT (cc_audio_backend_state (b->audio)->available
                       && cc_audio_state_device (cc_audio_backend_state (b->audio), "output") != NULL));
  g_assert_null (cc_control_center_osd (box));

  activate (bus, "osd", g_variant_new_string ("output"));
  g_assert_true (WAIT ((osd = cc_control_center_osd (box)) != NULL && gtk_widget_get_visible (GTK_WIDGET (osd))));
  shown_at = g_get_monotonic_time ();
  {
    GtkWidget *card = gtk_bin_get_child (GTK_BIN (osd));
    GList *parts = gtk_container_get_children (GTK_CONTAINER (card));

    /* The slim bar: icon, level and its percentage. */
    g_assert_cmpuint (g_list_length (parts), ==, 3);
    g_assert_true (gtk_style_context_has_class (gtk_widget_get_style_context (card), "caramos-cc-osd"));
    g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (g_list_nth_data (parts, 2))), ==, "40%");
    g_assert_cmpfloat_with_epsilon (gtk_level_bar_get_value (GTK_LEVEL_BAR (g_list_nth_data (parts, 1))), 0.4, 0.01);
    g_list_free (parts);
  }
  /* It hides by itself, CC_OSD_SHOW_MS after it showed; a busy computer may see it later than it showed. */
  g_assert_true (WAIT (!gtk_widget_get_visible (GTK_WIDGET (osd))));
  g_assert_cmpint (g_get_monotonic_time () - shown_at, >=, CC_OSD_SHOW_MS * 1000 / 2);
  g_assert_cmpint (g_get_monotonic_time () - shown_at, <, (CC_OSD_SHOW_MS + 20000) * 1000);

  gtk_widget_destroy (window);
  g_object_unref (bus);
  pump (200);
  stop_bus ();
}

static void
body_osd_without_sound_server (void)
{
  GDBusConnection *bus;
  GtkWidget *box, *window;

  /* No sound server: the refresh asks nothing, and there is no level to show. Nothing waits for an answer that never
   * comes, and nothing shows. */
  start_bus (FALSE);
  bus = other_process ();
  window = make_control_center (&box);
  g_assert_true (WAIT (name_has_owner (bus)));
  activate (bus, "osd", g_variant_new_string ("input"));
  pump (CC_OSD_FOLLOW_US / 1000 + 300);
  g_assert_null (cc_control_center_osd (box));
  gtk_widget_destroy (window);
  g_object_unref (bus);
  pump (200);
  stop_bus ();
}

static void
body_toggle_action_opens_popup (void)
{
  GDBusConnection *bus;
  GtkWidget *box, *window;
  CcPopup *popup;

  start_bus (FALSE);
  bus = other_process ();
  window = make_control_center (&box);
  popup = cc_control_center_popup (box);
  g_assert_true (WAIT (name_has_owner (bus)));
  g_assert_false (gtk_widget_get_visible (GTK_WIDGET (popup)));

  activate (bus, "toggle", NULL);
  g_assert_true (gtk_widget_get_visible (GTK_WIDGET (popup)));
  {
    GtkWidget *card = cc_card_popup_card (CC_CARD_POPUP (popup));
    int width;

    /* The card of the Cinnamon applet, above the indicator, with no inline card open. */
    gtk_widget_get_size_request (card, &width, NULL);
    g_assert_cmpint (width, ==, CC_POPUP_CARD_WIDTH);
    g_assert_cmpstr (cc_popup_inline_kind (popup), ==, "");
  }
  pump (100);
  activate (bus, "toggle", NULL);
  g_assert_false (gtk_widget_get_visible (GTK_WIDGET (popup)));

  gtk_widget_destroy (window);
  g_object_unref (bus);
  pump (200);
  stop_bus ();
}

/* The first widget under WIDGET (itself included) with the style class CSS_CLASS, or NULL. */
static GtkWidget *
find_class (GtkWidget *widget, const char *css_class)
{
  GtkWidget *found = NULL;

  if (gtk_style_context_has_class (gtk_widget_get_style_context (widget), css_class))
    return widget;
  if (GTK_IS_CONTAINER (widget))
    {
      GList *children = gtk_container_get_children (GTK_CONTAINER (widget));

      for (GList *l = children; l != NULL && found == NULL; l = l->next)
        found = find_class (l->data, css_class);
      g_list_free (children);
    }
  return found;
}

/* The place of the card's child that is or holds a widget of CSS_CLASS, -1 when none. */
static int
card_index (GtkWidget *card, const char *css_class)
{
  GList *children = gtk_container_get_children (GTK_CONTAINER (card));
  int index = -1, i = 0;

  for (GList *l = children; l != NULL; l = l->next, i++)
    if (find_class (l->data, css_class) != NULL)
      {
        index = i;
        break;
      }
  g_list_free (children);
  return index;
}

static void
write_look (const char *fixture)
{
  char *from = g_build_filename (FIXTURES_DIR, "look", fixture, NULL);
  char *dir = under_root ("caramos/look");
  char *to = g_build_filename (dir, "active.json", NULL);
  char *text = NULL;

  g_assert_cmpint (g_mkdir_with_parents (dir, 0700), ==, 0);
  g_assert_true (g_file_get_contents (from, &text, NULL, NULL));
  g_assert_true (g_file_set_contents (to, text, -1, NULL));
  g_free (text);
  g_free (to);
  g_free (dir);
  g_free (from);
}

/* The weight of LABEL's font now. */
static int
label_weight (GtkWidget *label)
{
  PangoFontDescription *font = NULL;
  int weight;

  gtk_style_context_get (gtk_widget_get_style_context (label), GTK_STATE_FLAG_NORMAL, "font", &font, NULL);
  weight = pango_font_description_get_weight (font);
  pango_font_description_free (font);
  return weight;
}

/* Under the new CaramOS look (quick settings, the date pill) the popup has the tiles first and today at the end, 8 px
 * from the edges; the clock shows the date and the indicator the time. When CaramOS Looks puts the classic look back,
 * everything is as before, without a restart. */
static void
body_look_quick_settings (void)
{
  GtkWidget *box, *window, *card, *clock_label, *time;
  CcPopup *popup;
  const char *text;

  start_bus (FALSE);
  g_setenv ("CARAMOS_CC_LOOKS_DIR", FIXTURES_DIR "/look/customize", TRUE);
  write_look ("quick-dark.json");
  window = make_control_center (&box);
  popup = cc_control_center_popup (box);
  card = cc_card_popup_card (CC_CARD_POPUP (popup));
  {
    /* The time's label, the first of the clock's box (then the lunar date of clock-1). */
    GtkWidget *inner = gtk_bin_get_child (GTK_BIN (cc_control_center_clock (box)));
    GList *children = gtk_container_get_children (GTK_CONTAINER (inner));

    clock_label = children->data;
    g_list_free (children);
  }
  time = find_class (GTK_WIDGET (cc_control_center_indicator (box)), "caramos-cc-panel-time");
  g_assert_nonnull (time);

  g_assert_true (gtk_style_context_has_class (gtk_widget_get_style_context (GTK_WIDGET (popup)), "caramos-cc-quick"));
  /* With CaramOS Looks the Taskbar tile's place opens it and names the look, as on Cinnamon (QA 20/12). */
  {
    GtkWidget *tile = cc_popup_tile (popup, "taskbar");

    g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (find_class (tile, "caramos-cc-tile-title"))), ==, "CaramOS Looks");
    g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (find_class (tile, "caramos-cc-tile-subtitle"))), ==, "CaramOS");
  }
  g_assert_cmpint (card_index (card, "caramos-cc-header"), ==, 0);
  g_assert_cmpint (card_index (card, "caramos-cc-tile-title"), ==, 1);
  g_assert_cmpint (card_index (card, "caramos-cc-slider-row"), ==, 6);
  g_assert_cmpint (card_index (card, "caramos-cc-drives"), ==, 10);
  g_assert_cmpint (card_index (card, "caramos-cc-quick-date"), ==, 11);
  g_assert_cmpint (card_index (card, "caramos-cc-quick-lunar"), ==, 12);
  g_assert_true (gtk_widget_get_visible (find_class (card, "caramos-cc-quick-date")));
  g_assert_cmpint (cc_card_popup_edge (CC_CARD_POPUP (popup)), ==, 8);
  /* cc-icons-1: the quick settings' icons at the Cinnamon copy's sizes (quick/style.css: 20 and 16). */
  g_assert_cmpint (gtk_image_get_pixel_size (GTK_IMAGE (find_class (card, "caramos-cc-tile-icon"))), ==, 20);
  g_assert_cmpint (gtk_image_get_pixel_size (GTK_IMAGE (find_class (card, "caramos-cc-round-icon"))), ==, 16);
  /* The C locale: "16/12  7/11", no "âm", no time. */
  text = gtk_label_get_text (GTK_LABEL (clock_label));
  g_assert_nonnull (strchr (text, '/'));
  g_assert_null (strchr (text, ':'));
  g_assert_true (gtk_widget_get_visible (time));
  g_assert_nonnull (strchr (gtk_label_get_text (GTK_LABEL (time)), ':'));
  /* Dark mode is the look's. */
  g_assert_true (cc_appearance_is_dark (cc_control_center_backends (box)->appearance));
  /* cc-date-css: the date pill has its own class and is bold only at the fallback priority, so a rule at the theme's
   * priority (CaramOS Looks', as Cinnamon's pill: not bold) decides its weight. */
  g_assert_true (gtk_style_context_has_class (gtk_widget_get_style_context (clock_label), "caramos-cc-date"));
  g_assert_cmpint (label_weight (clock_label), ==, PANGO_WEIGHT_BOLD);
  {
    GtkCssProvider *theme = gtk_css_provider_new ();

    gtk_css_provider_load_from_data (theme, "#clock-button label { font-weight: normal; }", -1, NULL);
    gtk_style_context_add_provider_for_screen (gdk_screen_get_default (), GTK_STYLE_PROVIDER (theme),
                                               GTK_STYLE_PROVIDER_PRIORITY_THEME);
    g_assert_cmpint (label_weight (clock_label), ==, PANGO_WEIGHT_NORMAL);
    g_object_set_data_full (G_OBJECT (window), "theme", theme, g_object_unref);
  }

  /* "Kính kiểu macOS": the popup on the screen's edge, as the Cinnamon applet's; its padding is the gap (21/12). */
  write_look ("tahoe-dark.json");
  g_assert_true (WAIT (gtk_style_context_has_class (gtk_widget_get_style_context (GTK_WIDGET (popup)), "caramos-cc-tahoe")));
  g_assert_cmpint (cc_card_popup_edge (CC_CARD_POPUP (popup)), ==, 0);
  /* cc-icons-1: its icons drawn at Cinnamon's sizes (tahoe.css), not scaled: an icon theme draws another picture at
   * 22 px (the settings button's switches, a gear at 16). */
  g_assert_cmpint (gtk_image_get_pixel_size (GTK_IMAGE (find_class (card, "caramos-cc-round-icon"))), ==, 22);
  g_assert_cmpint (gtk_image_get_pixel_size (GTK_IMAGE (find_class (card, "caramos-cc-tile-icon"))), ==, 18);

  write_look ("restore.json");
  g_assert_true (WAIT (!cc_look_active (cc_control_center_backends (box)->look)));
  g_assert_false (gtk_style_context_has_class (gtk_widget_get_style_context (GTK_WIDGET (popup)), "caramos-cc-quick"));
  g_assert_cmpint (card_index (card, "caramos-cc-header"), ==, 0);
  g_assert_cmpint (card_index (card, "caramos-cc-drives"), ==, 1);
  g_assert_cmpint (card_index (card, "caramos-cc-slider-row"), ==, 2);
  g_assert_cmpint (card_index (card, "caramos-cc-tile-title"), ==, 6);
  g_assert_false (gtk_widget_get_visible (find_class (card, "caramos-cc-quick-date")));
  /* CaramOS's card on the screen's edge too, as the Cinnamon applet's (POPUP_EDGE_MARGIN 0; it was 4 px off). */
  g_assert_cmpint (cc_card_popup_edge (CC_CARD_POPUP (popup)), ==, 0);
  g_assert_cmpint (gtk_image_get_pixel_size (GTK_IMAGE (find_class (card, "caramos-cc-round-icon"))), ==, 15);
  g_assert_cmpint (gtk_image_get_pixel_size (GTK_IMAGE (find_class (card, "caramos-cc-tile-icon"))), ==, 16);
  g_assert_nonnull (strchr (gtk_label_get_text (GTK_LABEL (clock_label)), ':'));
  g_assert_false (gtk_widget_get_visible (time));
  /* The classic clock: no date class, bold above that theme rule, as before. */
  g_assert_false (gtk_style_context_has_class (gtk_widget_get_style_context (clock_label), "caramos-cc-date"));
  g_assert_cmpint (label_weight (clock_label), ==, PANGO_WEIGHT_BOLD);
  gtk_style_context_remove_provider_for_screen (gdk_screen_get_default (),
                                                GTK_STYLE_PROVIDER (g_object_get_data (G_OBJECT (window), "theme")));

  gtk_widget_destroy (window);
  pump (200);
  g_unsetenv ("CARAMOS_CC_LOOKS_DIR");
  stop_bus ();
}

static void
body_clock_hidden_when_xfce_clock (void)
{
  GtkWidget *box, *window;

  /* Xfce's clock is on the right island (ticket H-1230): the lunar clock stays hidden; it shows once Xfce's clock is
   * taken out of the island. */
  start_bus (TRUE);
  g_assert_true (xfconf_init (NULL)); /* the panel holds libxfconf before it loads the plugin */
  seed_panels (TRUE);
  window = make_control_center (&box);
  pump (300);
  g_assert_false (gtk_widget_get_visible (cc_control_center_clock (box)));
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-4", "-r", NULL);
  xq ("-c", "xfce4-panel", "-p", "/panels/panel-3/plugin-ids", "-n", "-a", "-t", "int", "-s", "3", "-t", "int", "-s",
      "5", NULL);
  g_assert_true (WAIT (gtk_widget_get_visible (cc_control_center_clock (box))));
  gtk_widget_destroy (window);
  pump (300);
  xfconf_shutdown ();
  stop_bus ();
}

/* ---- the status settings of CaramOS Looks (cc-status.h) ---- */

#define STATUS_BASE "/plugins/plugin-5"

/* The first widget under WIDGET (itself included) with CSS_CLASS, or whose image shows ICON_PREFIX... */
static GtkWidget *
find_widget (GtkWidget *widget, const char *css_class, const char *icon_prefix)
{
  GtkWidget *found = NULL;

  if (css_class != NULL && gtk_style_context_has_class (gtk_widget_get_style_context (widget), css_class))
    return widget;
  if (icon_prefix != NULL && GTK_IS_IMAGE (widget) && gtk_image_get_storage_type (GTK_IMAGE (widget)) == GTK_IMAGE_ICON_NAME)
    {
      const char *name = NULL;

      gtk_image_get_icon_name (GTK_IMAGE (widget), &name, NULL);
      if (name != NULL && g_str_has_prefix (name, icon_prefix))
        return widget;
    }
  if (GTK_IS_CONTAINER (widget))
    {
      GList *children = gtk_container_get_children (GTK_CONTAINER (widget));

      for (GList *l = children; l != NULL && found == NULL; l = l->next)
        found = find_widget (l->data, css_class, icon_prefix);
      g_list_free (children);
    }
  return found;
}

static void
status_set (const char *name, const char *type, const char *value)
{
  char *property = g_strdup_printf ("%s/%s", STATUS_BASE, name);

  xq ("-c", "xfce4-panel", "-p", property, "-n", "-t", type, "-s", value, NULL);
  g_free (property);
}

static void
status_remove (const char *name)
{
  char *property = g_strdup_printf ("%s/%s", STATUS_BASE, name);

  xq ("-c", "xfce4-panel", "-p", property, "-r", NULL);
  g_free (property);
}

/* What xfconfd holds for NAME (xfconf-query's output, without the newline). */
static char *
status_get (const char *name)
{
  char *property = g_strdup_printf ("%s/%s", STATUS_BASE, name);
  char *argv[] = { (char *) "xfconf-query", (char *) "-c", (char *) "xfce4-panel", (char *) "-p", property, NULL };
  char *out = NULL;
  GError *error = NULL;

  g_spawn_sync (NULL, argv, NULL, G_SPAWN_SEARCH_PATH | G_SPAWN_STDERR_TO_DEV_NULL, NULL, NULL, &out, NULL, NULL,
                &error);
  g_assert_no_error (error);
  g_free (property);
  return g_strstrip (out);
}

static gboolean
has_class (GtkWidget *widget, const char *css_class)
{
  return gtk_style_context_has_class (gtk_widget_get_style_context (widget), css_class);
}

/* UPower's display device on the private bus (it is the system bus too): a battery at 15 %, discharging. */
static GVariant *
upower_property (GDBusConnection *conn, const char *sender, const char *path, const char *iface, const char *name,
                 GError **error, gpointer data)
{
  if (g_strcmp0 (name, "Type") == 0)
    return g_variant_new_uint32 (2);
  if (g_strcmp0 (name, "State") == 0)
    return g_variant_new_uint32 (2);
  if (g_strcmp0 (name, "IsPresent") == 0)
    return g_variant_new_boolean (TRUE);
  if (g_strcmp0 (name, "Percentage") == 0)
    return g_variant_new_double (15.0);
  if (g_strcmp0 (name, "TimeToFull") == 0 || g_strcmp0 (name, "TimeToEmpty") == 0)
    return g_variant_new_int64 (0);
  if (g_strcmp0 (name, "IconName") == 0)
    return g_variant_new_string ("battery-low-symbolic");
  g_set_error (error, G_IO_ERROR, G_IO_ERROR_FAILED, "no property %s", name);
  return NULL;
}

/* xfce4-notifyd's log with LOG_UNREAD unread entries; MarkAllRead reads them and says so. */
static guint log_unread, log_mark_calls;

static void
notifyd_call (GDBusConnection *conn, const char *sender, const char *path, const char *iface, const char *method,
              GVariant *parameters, GDBusMethodInvocation *invocation, gpointer data)
{
  if (g_strcmp0 (method, "List") == 0)
    {
      GVariantBuilder builder;

      g_variant_builder_init (&builder, G_VARIANT_TYPE ("a(sxssssssa(ss)ib)"));
      for (guint i = 0; i < log_unread; i++)
        g_variant_builder_add (&builder, "(sxssssss@a(ss)ib)", "id", (gint64) i, "UTC", "app", "App", "", "Hello",
                               "", g_variant_new_array (G_VARIANT_TYPE ("(ss)"), NULL, 0), -1, FALSE);
      g_dbus_method_invocation_return_value (invocation, g_variant_new ("(a(sxssssssa(ss)ib))", &builder));
      return;
    }
  log_unread = 0;
  log_mark_calls++;
  g_dbus_method_invocation_return_value (invocation, NULL);
  g_dbus_connection_emit_signal (conn, NULL, path, iface, "RowChanged", g_variant_new ("(s)", "id"), NULL);
}

static GDBusConnection *
serve (const char *name, const char *path, const char *xml, const GDBusInterfaceVTable *vtable)
{
  GError *error = NULL;
  GDBusConnection *conn = other_process ();
  GDBusNodeInfo *node = g_dbus_node_info_new_for_xml (xml, &error);
  GVariant *reply;

  g_assert_no_error (error);
  g_dbus_connection_register_object (conn, path, node->interfaces[0], vtable, NULL, NULL, &error);
  g_assert_no_error (error);
  g_dbus_node_info_unref (node);
  reply = g_dbus_connection_call_sync (conn, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                       "RequestName", g_variant_new ("(su)", name, 0), G_VARIANT_TYPE ("(u)"),
                                       G_DBUS_CALL_FLAGS_NONE, -1, NULL, &error);
  g_assert_no_error (error);
  g_variant_unref (reply);
  return conn;
}

static void
body_status_settings (void)
{
  static const GDBusInterfaceVTable upower_vtable = { NULL, upower_property, NULL, { 0 } };
  static const GDBusInterfaceVTable notifyd_vtable = { notifyd_call, NULL, NULL, { 0 } };
  GDBusConnection *upower, *notifyd;
  GtkWidget *box, *window, *indicator, *battery_box, *battery_label, *battery_icon, *network, *volume_label;
  GtkWidget *count, *pill;
  char *value;

  start_bus (TRUE);
  g_assert_true (xfconf_init (NULL));
  seed_panels (FALSE);
  upower = serve ("org.freedesktop.UPower", "/org/freedesktop/UPower/devices/DisplayDevice",
                  "<node><interface name='org.freedesktop.UPower.Device'>"
                  "<property name='Type' type='u' access='read'/><property name='State' type='u' access='read'/>"
                  "<property name='IsPresent' type='b' access='read'/>"
                  "<property name='Percentage' type='d' access='read'/>"
                  "<property name='TimeToFull' type='x' access='read'/>"
                  "<property name='TimeToEmpty' type='x' access='read'/>"
                  "<property name='IconName' type='s' access='read'/></interface></node>",
                  &upower_vtable);
  log_unread = 3;
  notifyd = serve ("org.xfce.Notifyd", "/org/xfce/Notifyd",
                   "<node><interface name='org.xfce.Notifyd.Log'>"
                   "<method name='List'><arg type='s' direction='in'/><arg type='u' direction='in'/>"
                   "<arg type='b' direction='in'/><arg type='a(sxssssssa(ss)ib)' direction='out'/></method>"
                   "<method name='MarkAllRead'/><signal name='RowChanged'><arg type='s'/></signal>"
                   "</interface></node>",
                   &notifyd_vtable);
  /* A look already set one property before the panel started. */
  status_set ("volume-percent", "bool", "true");
  window = make_control_center (&box);
  cc_control_center_follow_settings (box, STATUS_BASE);
  indicator = cc_control_center_indicator (box);
  battery_box = find_widget (indicator, "caramos-cc-panel-battery", NULL);
  g_assert_nonnull (battery_box);
  battery_label = battery_box;
  battery_box = gtk_widget_get_parent (battery_label);
  battery_icon = find_widget (battery_box, NULL, "battery-");
  network = find_widget (indicator, NULL, "network-offline");
  volume_label = find_widget (indicator, "caramos-cc-panel-volume", NULL);
  count = find_widget (indicator, "caramos-cc-notify-count", NULL);
  pill = find_widget (indicator, "caramos-cc-notify-pill", NULL);
  g_assert_nonnull (battery_icon);
  g_assert_nonnull (network);
  g_assert_nonnull (volume_label);
  g_assert_true (WAIT (gtk_widget_get_visible (battery_box)));
  g_assert_true (gtk_widget_get_visible (battery_label));
  g_assert_true (gtk_widget_get_visible (network));
  /* The property written before: the volume's percentage (no sound server: 0 %). */
  g_assert_true (gtk_widget_get_visible (volume_label));
  g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (volume_label)), ==, "0%");

  /* battery-percent = never hides the number at once, in the same button. */
  status_set ("battery-percent", "string", "never");
  g_assert_true (WAIT (!gtk_widget_get_visible (battery_label)));
  g_assert_true (cc_control_center_indicator (box) == indicator);
  g_assert_true (find_widget (indicator, "caramos-cc-panel-battery", NULL) == battery_label);
  g_assert_true (gtk_widget_get_visible (battery_icon));
  {
    char *percent = NULL;

    g_object_get (indicator, "battery-percent", &percent, NULL);
    g_assert_cmpstr (percent, ==, "never");
    g_free (percent);
  }

  /* An unknown word is the default, and stays as written (the indicator never writes back). */
  status_set ("battery-percent", "string", "sometimes");
  g_assert_true (WAIT (gtk_widget_get_visible (battery_label)));
  pump (200);
  value = status_get ("battery-percent");
  g_assert_cmpstr (value, ==, "sometimes");
  g_free (value);

  /* Low at 15 %: orange under 20, not under 10; an int is read as well as a uint. */
  status_set ("battery-low", "string", "orange");
  g_assert_true (WAIT (has_class (battery_box, "caramos-cc-battery-low")));
  status_set ("battery-low-at", "int", "10");
  g_assert_true (WAIT (!has_class (battery_box, "caramos-cc-battery-low")));
  status_set ("battery-low-at", "uint", "40");
  g_assert_true (WAIT (has_class (battery_box, "caramos-cc-battery-low")));
  status_set ("battery-low", "string", "red");
  g_assert_true (WAIT (has_class (battery_box, "caramos-cc-battery-critical")));
  g_assert_false (has_class (battery_box, "caramos-cc-battery-low"));
  status_set ("battery-low-at", "uint", "99"); /* out of range: 20 */
  g_assert_true (WAIT (has_class (battery_box, "caramos-cc-battery-low")));

  /* show-network = false; taken away, the default again. */
  status_set ("show-network", "bool", "false");
  g_assert_true (WAIT (!gtk_widget_get_visible (network)));
  status_remove ("show-network");
  g_assert_true (WAIT (gtk_widget_get_visible (network)));
  value = status_get ("show-network");
  g_assert_cmpstr (value, ==, "");
  g_free (value);

  /* Unread notifications: the bell and the count, then the words; opening the card reads them. */
  g_assert_false (gtk_widget_get_visible (gtk_widget_get_parent (count)));
  status_set ("notify-count", "string", "number");
  g_assert_true (WAIT (gtk_widget_get_visible (gtk_widget_get_parent (count))));
  g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (count)), ==, "3");
  status_set ("notify-count", "string", "pill");
  g_assert_true (WAIT (gtk_widget_get_visible (pill)));
  g_assert_false (gtk_widget_get_visible (gtk_widget_get_parent (count)));
  g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (pill)), ==, "3 new notifications");
  g_assert_false (click_on (indicator, 1, 0, 0));
  g_assert_true (WAIT (log_mark_calls == 1 && !gtk_widget_get_visible (pill)));
  cc_card_popup_hide (CC_CARD_POPUP (cc_control_center_popup (box)));

  /* status-2, chunks: the same parts in a pill per group, then each a pill. */
  {
    GtkWidget *top = gtk_bin_get_child (GTK_BIN (indicator));
    GtkWidget *battery_pill;

    g_assert_true (gtk_widget_get_parent (battery_box) == top);
    g_assert_false (has_class (battery_box, "caramos-cc-chunk"));
    status_set ("chunks", "string", "groups");
    g_assert_true (WAIT (has_class (indicator, "caramos-cc-chunks-groups")));
    battery_pill = gtk_widget_get_parent (battery_box);
    g_assert_true (gtk_widget_get_parent (battery_pill) == top);
    g_assert_true (has_class (battery_pill, "caramos-cc-chunk"));
    g_assert_true (has_class (battery_pill, "caramos-cc-chunk-battery"));
    g_assert_true (has_class (gtk_widget_get_parent (network), "caramos-cc-chunk-status"));
    g_assert_true (has_class (gtk_widget_get_parent (volume_label), "caramos-cc-chunk-status") == FALSE);
    g_assert_true (has_class (gtk_widget_get_parent (gtk_widget_get_parent (volume_label)), "caramos-cc-chunk-status"));
    g_assert_true (find_widget (indicator, "caramos-cc-panel-battery", NULL) == battery_label);
    g_assert_true (gtk_widget_get_visible (battery_label));
    /* The time's pill has nothing shown (no date pill in the tests): it is hidden, not an empty pill. */
    g_assert_false (gtk_widget_get_visible (gtk_widget_get_parent (find_widget (indicator, "caramos-cc-panel-time",
                                                                                NULL))));
    /* Only the pill under the pointer lights up. */
    g_assert_true (WAIT (gtk_widget_get_allocated_width (battery_pill) > 1));
    move_over (indicator, middle_of (battery_pill, indicator));
    g_assert_true (has_class (battery_pill, "caramos-cc-chunk-hover"));
    g_assert_false (has_class (gtk_widget_get_parent (network), "caramos-cc-chunk-hover"));
    move_over (indicator, middle_of (gtk_widget_get_parent (network), indicator));
    g_assert_false (has_class (battery_pill, "caramos-cc-chunk-hover"));
    g_assert_true (has_class (gtk_widget_get_parent (network), "caramos-cc-chunk-hover"));
    /* Any pill opens the card (after the card's 300 ms guard against the click that closed it). */
    pump (400);
    g_assert_false (click_on (indicator, 1, 0, 0));
    g_assert_true (WAIT (gtk_widget_get_visible (GTK_WIDGET (cc_control_center_popup (box)))));
    cc_card_popup_hide (CC_CARD_POPUP (cc_control_center_popup (box)));

    status_set ("chunks", "string", "each");
    g_assert_true (WAIT (has_class (indicator, "caramos-cc-chunks-each")));
    g_assert_false (has_class (indicator, "caramos-cc-chunks-groups"));
    g_assert_true (gtk_widget_get_parent (battery_box) == top);
    g_assert_true (has_class (battery_box, "caramos-cc-chunk"));
    g_assert_true (has_class (battery_box, "caramos-cc-chunk-battery"));
    g_assert_true (has_class (network, "caramos-cc-chunk-network"));
    g_assert_true (has_class (gtk_widget_get_parent (volume_label), "caramos-cc-chunk-volume"));
    g_assert_true (has_class (gtk_widget_get_parent (count), "caramos-cc-chunk-notify"));
    g_assert_true (WAIT (gtk_widget_get_allocated_width (battery_box) > 1));
    move_over (indicator, middle_of (battery_box, indicator));
    g_assert_true (has_class (battery_box, "caramos-cc-chunk-hover"));

    /* An unknown word, then taken away: one button again, without a chunk class left behind. */
    status_set ("chunks", "string", "many");
    g_assert_true (WAIT (!has_class (indicator, "caramos-cc-chunks-each")));
    g_assert_true (gtk_widget_get_parent (battery_box) == top);
    g_assert_false (has_class (battery_box, "caramos-cc-chunk"));
    g_assert_false (has_class (battery_box, "caramos-cc-chunk-hover"));
    status_set ("chunks", "string", "groups");
    g_assert_true (WAIT (has_class (indicator, "caramos-cc-chunks-groups")));
    /* On a bar down the side the pills stand one under another, and the one under the pointer is found by its
     * height. */
    cc_control_center_set_orientation (box, GTK_ORIENTATION_VERTICAL);
    battery_pill = gtk_widget_get_parent (battery_box);
    g_assert_cmpint (gtk_orientable_get_orientation (GTK_ORIENTABLE (battery_pill)), ==, GTK_ORIENTATION_VERTICAL);
    pump (200);
    move_over_at (indicator, gtk_widget_get_allocated_width (indicator) / 2, middle_y_of (battery_pill, indicator));
    g_assert_true (has_class (battery_pill, "caramos-cc-chunk-hover"));
    move_over_at (indicator, gtk_widget_get_allocated_width (indicator) / 2,
                  middle_y_of (gtk_widget_get_parent (network), indicator));
    g_assert_false (has_class (battery_pill, "caramos-cc-chunk-hover"));
    g_assert_true (has_class (gtk_widget_get_parent (network), "caramos-cc-chunk-hover"));
    cc_control_center_set_orientation (box, GTK_ORIENTATION_HORIZONTAL);
    status_remove ("chunks");
    g_assert_true (WAIT (!has_class (indicator, "caramos-cc-chunks-groups")));
    g_assert_true (gtk_widget_get_parent (battery_box) == top);
    g_assert_true (gtk_widget_get_parent (network) == top);
  }

  /* status-2, status-time: keep shows the time in the button under any look (none in the tests), hide and auto
   * (taken away) do not here. */
  {
    GtkWidget *time = find_widget (indicator, "caramos-cc-panel-time", NULL);

    g_assert_false (gtk_widget_get_visible (time));
    status_set ("status-time", "string", "keep");
    g_assert_true (WAIT (gtk_widget_get_visible (time)));
    g_assert_cmpuint (strlen (gtk_label_get_text (GTK_LABEL (time))), ==, 5); /* "%H:%M" */
    status_set ("chunks", "string", "groups");
    g_assert_true (WAIT (has_class (gtk_widget_get_parent (time), "caramos-cc-chunk-time")));
    g_assert_true (gtk_widget_get_visible (gtk_widget_get_parent (time)));
    status_remove ("chunks");
    g_assert_true (WAIT (!has_class (indicator, "caramos-cc-chunks-groups")));
    status_set ("status-time", "string", "hide");
    g_assert_true (WAIT (!gtk_widget_get_visible (time)));
    status_set ("status-time", "string", "keep");
    g_assert_true (WAIT (gtk_widget_get_visible (time)));
    status_remove ("status-time");
    g_assert_true (WAIT (!gtk_widget_get_visible (time)));
  }

  /* Every property taken away: the button as before. */
  status_remove ("volume-percent");
  status_remove ("battery-percent");
  status_remove ("battery-low");
  status_remove ("battery-low-at");
  status_remove ("notify-count");
  g_assert_true (WAIT (!gtk_widget_get_visible (volume_label) && !has_class (battery_box, "caramos-cc-battery-low")));
  g_assert_true (gtk_widget_get_visible (battery_label));
  g_assert_false (has_class (battery_box, "caramos-cc-battery-critical"));

  gtk_widget_destroy (window);
  pump (300);
  g_dbus_connection_close_sync (upower, NULL, NULL);
  g_dbus_connection_close_sync (notifyd, NULL, NULL);
  g_object_unref (upower);
  g_object_unref (notifyd);
  xfconf_shutdown ();
  stop_bus ();
}

/* Where child is among container's children, -1 when not there. */
static int
child_index (GtkWidget *container, GtkWidget *child)
{
  GList *children = gtk_container_get_children (GTK_CONTAINER (container));
  int at = g_list_index (children, child);

  g_list_free (children);
  return at;
}

/* clock-1: clock-seconds changes the beat in the same button; clock-lunar adds the lunar label. */
static void
body_clock_settings (void)
{
  GtkWidget *box, *window, *clock, *label, *lunar;
  char *before, *mid;

  start_bus (TRUE);
  g_assert_true (xfconf_init (NULL));
  seed_panels (FALSE);
  window = make_control_center (&box);
  cc_control_center_follow_settings (box, STATUS_BASE);
  clock = cc_control_center_clock (box);
  label = find_widget (clock, "caramos-cc-clock-label", NULL);
  lunar = find_widget (clock, "caramos-cc-clock-lunar", NULL);
  g_assert_nonnull (label);
  g_assert_nonnull (lunar);
  g_assert_true (WAIT (gtk_widget_get_visible (clock)));
  g_assert_false (gtk_widget_get_visible (lunar));

  /* Seconds: the text changes every second. */
  status_set ("clock-format", "string", "%H:%M:%S");
  status_set ("clock-seconds", "bool", "true");
  g_assert_true (WAIT (strlen (gtk_label_get_text (GTK_LABEL (label))) == 8));
  before = g_strdup (gtk_label_get_text (GTK_LABEL (label)));
  g_assert_true (WAIT (g_strcmp0 (gtk_label_get_text (GTK_LABEL (label)), before) != 0));
  mid = g_strdup (gtk_label_get_text (GTK_LABEL (label)));
  g_assert_true (WAIT (g_strcmp0 (gtk_label_get_text (GTK_LABEL (label)), mid) != 0));
  g_assert_true (cc_control_center_clock (box) == clock);
  g_assert_true (find_widget (clock, "caramos-cc-clock-label", NULL) == label);
  g_free (before);
  g_free (mid);

  /* The lunar date after the time (the tests run in C: "8/11", without "âm"). */
  status_set ("clock-lunar", "string", "short");
  g_assert_true (WAIT (gtk_widget_get_visible (lunar)));
  g_assert_nonnull (strchr (gtk_label_get_text (GTK_LABEL (lunar)), '/'));
  status_set ("clock-lunar", "string", "long");
  g_assert_true (WAIT (g_str_has_prefix (gtk_label_get_text (GTK_LABEL (lunar)), "day ")));

  /* Taken away: the text of before. */
  status_remove ("clock-format");
  status_remove ("clock-lunar");
  status_remove ("clock-seconds");
  g_assert_true (WAIT (!gtk_widget_get_visible (lunar) && strlen (gtk_label_get_text (GTK_LABEL (label))) > 8));

  /* clock-bold (cc-clock-bold): bold by default, whatever the theme says; false drops the class style.css makes bold
   * and a rule at the theme's priority (as CaramOS Looks') sets the weight; back when removed. */
  {
    PangoFontDescription *font = NULL;
    GtkCssProvider *theme = gtk_css_provider_new ();

    gtk_css_provider_load_from_data (theme, "#clock-button label { font-weight: 300; }", -1, NULL);
    gtk_style_context_add_provider_for_screen (gdk_screen_get_default (), GTK_STYLE_PROVIDER (theme),
                                               GTK_STYLE_PROVIDER_PRIORITY_THEME);

    g_assert_true (gtk_style_context_has_class (gtk_widget_get_style_context (clock), "caramos-cc-clock-bold"));
    gtk_style_context_get (gtk_widget_get_style_context (label), GTK_STATE_FLAG_NORMAL, "font", &font, NULL);
    g_assert_cmpint (pango_font_description_get_weight (font), ==, PANGO_WEIGHT_BOLD);
    pango_font_description_free (font);
    status_set ("clock-bold", "bool", "false");
    g_assert_true (WAIT (!gtk_style_context_has_class (gtk_widget_get_style_context (clock), "caramos-cc-clock-bold")));
    gtk_style_context_get (gtk_widget_get_style_context (label), GTK_STATE_FLAG_NORMAL, "font", &font, NULL);
    g_assert_cmpint (pango_font_description_get_weight (font), ==, PANGO_WEIGHT_LIGHT);
    pango_font_description_free (font);
    status_remove ("clock-bold");
    g_assert_true (WAIT (gtk_style_context_has_class (gtk_widget_get_style_context (clock), "caramos-cc-clock-bold")));
    gtk_style_context_get (gtk_widget_get_style_context (label), GTK_STATE_FLAG_NORMAL, "font", &font, NULL);
    g_assert_cmpint (pango_font_description_get_weight (font), ==, PANGO_WEIGHT_BOLD);
    pango_font_description_free (font);
    gtk_style_context_remove_provider_for_screen (gdk_screen_get_default (), GTK_STYLE_PROVIDER (theme));
    g_object_unref (theme);
  }

  /* clock-last: the clock after the status icons ("net sound 23:59", as Cinnamon's Windows bar), first again when
   * removed. */
  g_assert_cmpint (child_index (box, clock), ==, 0);
  status_set ("clock-last", "bool", "true");
  g_assert_true (WAIT (child_index (box, clock) == 1));
  status_remove ("clock-last");
  g_assert_true (WAIT (child_index (box, clock) == 0));

  gtk_widget_destroy (window);
  pump (300);
  xfconf_shutdown ();
  stop_bus ();
}

/* clock-2: the CaramOS clock, a plugin of its own. Once it is on the taskbar, the Control Center's clock and the time of
 * its status button hide; it shows the time (not the new look's date pill), follows its own clock-1 settings and opens
 * the calendar. Taken away, the Control Center's come back. */
static void
body_clock_item (void)
{
  GtkWidget *box, *window, *item, *item_window, *clock, *label, *lunar, *time;

  start_bus (TRUE);
  g_assert_true (xfconf_init (NULL));
  g_setenv ("CARAMOS_CC_LOOKS_DIR", FIXTURES_DIR "/look/customize", TRUE);
  write_look ("quick-dark.json");
  seed_panels (FALSE);
  window = make_control_center (&box);
  cc_control_center_follow_settings (box, STATUS_BASE);
  item_window = gtk_window_new (GTK_WINDOW_TOPLEVEL);
  item = cc_clock_item_new ();
  cc_clock_item_follow_settings (item, "/plugins/plugin-9");
  gtk_container_add (GTK_CONTAINER (item_window), item);
  gtk_widget_show (item_window);
  pump (300);
  g_assert_cmpstr (gtk_widget_get_name (item), ==, "caramos-clock");
  clock = cc_clock_item_clock (item);
  g_assert_cmpstr (gtk_widget_get_name (clock), ==, "clock-button");
  label = find_widget (clock, "caramos-cc-clock-label", NULL);
  lunar = find_widget (clock, "caramos-cc-clock-lunar", NULL);
  time = find_class (GTK_WIDGET (cc_control_center_indicator (box)), "caramos-cc-panel-time");
  g_assert_true (gtk_widget_get_visible (clock));
  g_assert_nonnull (strchr (gtk_label_get_text (GTK_LABEL (label)), ':'));
  /* Not on the taskbar yet (a plugin is, once the panel lists it): the Control Center keeps its clock and time. */
  g_assert_true (gtk_widget_get_visible (cc_control_center_clock (box)));
  g_assert_true (gtk_widget_get_visible (time));

  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-9", "-n", "-t", "string", "-s", "caramos-clock", NULL);
  xq ("-c", "xfce4-panel", "-p", "/panels/panel-2/plugin-ids", "-n", "-a", "-t", "int", "-s", "2", "-t", "int", "-s",
      "9", NULL);
  g_assert_true (WAIT (!gtk_widget_get_visible (cc_control_center_clock (box)) && !gtk_widget_get_visible (time)));
  g_assert_true (gtk_widget_get_visible (clock));
  /* status-time = keep (status-2): the time stays in the status button, as Cinnamon's centre clock; taken away, it
   * goes again. */
  status_set ("status-time", "string", "keep");
  g_assert_true (WAIT (gtk_widget_get_visible (time)));
  g_assert_false (gtk_widget_get_visible (cc_control_center_clock (box)));
  status_remove ("status-time");
  g_assert_true (WAIT (!gtk_widget_get_visible (time)));

  /* Its own settings, not the Control Center's. */
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-9/clock-lunar", "-n", "-t", "string", "-s", "short", NULL);
  g_assert_true (WAIT (gtk_widget_get_visible (lunar)));
  g_assert_false (gtk_widget_get_visible (find_widget (cc_control_center_clock (box), "caramos-cc-clock-lunar", NULL)));
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-9/clock-format", "-n", "-t", "string", "-s", "%H.%M", NULL);
  g_assert_true (WAIT (strchr (gtk_label_get_text (GTK_LABEL (label)), '.') != NULL));

  /* A click opens the calendar under it; a second closes it. */
  g_assert_null (cc_clock_item_calendar (item));
  release_on (clock);
  g_assert_nonnull (cc_clock_item_calendar (item));
  g_assert_true (gtk_widget_get_visible (cc_clock_item_calendar (item)));
  g_assert_true (gtk_widget_get_state_flags (clock) & GTK_STATE_FLAG_CHECKED);
  g_assert_false (gtk_widget_get_has_tooltip (clock)); /* it would cover the calendar */
  pump (350);
  release_on (clock);
  g_assert_false (gtk_widget_get_visible (cc_clock_item_calendar (item)));
  g_assert_true (gtk_widget_get_has_tooltip (clock));

  /* Removed by the panel: the Control Center's clock and time come back. */
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-9", "-r", "-R", NULL);
  xq ("-c", "xfce4-panel", "-p", "/panels/panel-2/plugin-ids", "-n", "-a", "-t", "int", "-s", "2", NULL);
  g_assert_true (WAIT (gtk_widget_get_visible (cc_control_center_clock (box)) && gtk_widget_get_visible (time)));

  gtk_widget_destroy (item_window);
  gtk_widget_destroy (window);
  pump (300);
  g_unsetenv ("CARAMOS_CC_LOOKS_DIR");
  xfconf_shutdown ();
  stop_bus ();
}

/* The tiles of the popup in rows, as "wired wifi|vpn bluetooth|...", and the number of rows shown. */
static char *
tile_layout (CcPopup *popup, guint *rows_shown)
{
  GString *text = g_string_new ("");
  GList *rows = NULL;

  *rows_shown = 0;
  for (guint i = 0; CC_POPUP_TILE_IDS[i] != NULL; i++)
    {
      GtkWidget *row = gtk_widget_get_parent (cc_popup_tile (popup, CC_POPUP_TILE_IDS[i]));

      if (row != NULL && g_list_find (rows, row) == NULL)
        rows = g_list_append (rows, row);
    }
  for (GList *l = rows; l != NULL; l = l->next)
    {
      GList *children = gtk_container_get_children (GTK_CONTAINER (l->data));

      if (text->len > 0)
        g_string_append_c (text, '|');
      for (GList *c = children; c != NULL; c = c->next)
        {
          const char *id = "-";

          for (guint i = 0; CC_POPUP_TILE_IDS[i] != NULL; i++)
            if (cc_popup_tile (popup, CC_POPUP_TILE_IDS[i]) == c->data)
              id = CC_POPUP_TILE_IDS[i];
          g_string_append_printf (text, "%s%s", c == children ? "" : " ", id);
        }
      g_list_free (children);
      if (gtk_widget_get_visible (l->data))
        (*rows_shown)++;
    }
  g_list_free (rows);
  return g_string_free (text, FALSE);
}

static gboolean
layout_is (CcPopup *popup, const char *expected, guint rows)
{
  guint shown;
  char *text = tile_layout (popup, &shown);
  gboolean same = g_strcmp0 (text, expected) == 0 && shown == rows;

  if (!same)
    g_test_message ("tiles: %s (%u rows shown)", text, shown);
  g_free (text);
  return same;
}

/* cc-tiles: /plugins/plugin-<id>/tiles is a filter; each tile stays in its own row, as on Cinnamon (the Control
 * Center's _caramosTiles hides a tile where it is, owner 21/12: Xfce must look like Cinnamon). A lone tile takes its
 * row's whole width; a row with none hides. */
static void
body_tiles_settings (void)
{
  GtkWidget *box, *window;
  CcPopup *popup;
  const char *all = "wired wifi|vpn bluetooth|dark night-light|power-mode accent|dnd taskbar";

  start_bus (TRUE);
  g_assert_true (xfconf_init (NULL));
  seed_panels (FALSE);
  window = make_control_center (&box);
  cc_control_center_follow_settings (box, STATUS_BASE);
  popup = cc_control_center_popup (box);
  g_assert_true (layout_is (popup, all, 5));

  /* Some ids, out of order and with one unknown: each in its own row. */
  xq ("-c", "xfce4-panel", "-p", STATUS_BASE "/tiles", "-n", "-a", "-t", "string", "-s", "dnd", "-t", "string", "-s",
      "wifi", "-t", "string", "-s", "screenshot", "-t", "string", "-s", "night-light", NULL);
  g_assert_true (WAIT (layout_is (popup, "wifi|night-light|dnd", 3)));
  g_assert_null (gtk_widget_get_parent (cc_popup_tile (popup, "wired")));
  /* The inline card of a tile opens under the tile's row now. */
  {
    GtkWidget *card = cc_card_popup_card (CC_CARD_POPUP (popup));
    GList *children;
    GtkWidget *below;
    int row;

    cc_card_popup_show (CC_CARD_POPUP (popup), NULL, GDK_CURRENT_TIME);
    pump (100);
    xq ("-c", "xfce4-panel", "-p", STATUS_BASE "/tiles", "-r", NULL);
    g_assert_true (WAIT (layout_is (popup, all, 5)));
    xq ("-c", "xfce4-panel", "-p", STATUS_BASE "/tiles", "-n", "-a", "-t", "string", "-s", "taskbar", "-t", "string",
        "-s", "dark", NULL);
    g_assert_true (WAIT (layout_is (popup, "dark|taskbar", 2)));
    gtk_button_clicked (GTK_BUTTON (find_class (cc_popup_tile (popup, "taskbar"), "caramos-cc-simple-tile")));
    g_assert_cmpstr (cc_popup_inline_kind (popup), ==, "taskbar");
    children = gtk_container_get_children (GTK_CONTAINER (card));
    row = g_list_index (children, gtk_widget_get_parent (cc_popup_tile (popup, "taskbar")));
    below = g_list_nth_data (children, (guint) row + 1);
    g_list_free (children);
    g_assert_true (row >= 0 && below != NULL);
    g_assert_true (gtk_style_context_has_class (gtk_widget_get_style_context (below), "caramos-cc-inline-card"));
    g_assert_false (gtk_style_context_has_class (gtk_widget_get_style_context (below), "caramos-cc-drives"));
    /* A new list closes it: its row may move. */
    xq ("-c", "xfce4-panel", "-p", STATUS_BASE "/tiles", "-r", NULL);
    g_assert_true (WAIT (layout_is (popup, all, 5)));
    g_assert_cmpstr (cc_popup_inline_kind (popup), ==, "");
    cc_card_popup_hide (CC_CARD_POPUP (popup));
  }

  /* One string: a list of one. An empty one (xfconf-query cannot write an empty array): no tiles, the sliders stay. */
  status_set ("tiles", "string", "bluetooth");
  g_assert_true (WAIT (layout_is (popup, "bluetooth", 1)));
  status_remove ("tiles");
  status_set ("tiles", "string", "");
  g_assert_true (WAIT (layout_is (popup, "", 0)));
  g_assert_nonnull (find_class (cc_card_popup_card (CC_CARD_POPUP (popup)), "caramos-cc-slider-row"));
  /* Another type: every tile. */
  status_remove ("tiles");
  status_set ("tiles", "int", "3");
  g_assert_true (WAIT (layout_is (popup, all, 5)));
  status_remove ("tiles");
  pump (200);
  g_assert_true (layout_is (popup, all, 5));

  gtk_widget_destroy (window);
  pump (300);
  xfconf_shutdown ();
  stop_bus ();
}

/* today-1: "Hôm nay" follows its lunar and weekday settings under its own plugin id, on the same widgets; a click
 * opens the calendar on it and a second closes it. */
static void
body_today_item (void)
{
  GtkWidget *window, *today, *day, *lunar, *moon;
  char *full;

  start_bus (TRUE);
  g_assert_true (xfconf_init (NULL));
  window = gtk_window_new (GTK_WINDOW_TOPLEVEL);
  today = cc_today_new ();
  cc_today_follow_settings (CC_TODAY (today), "/plugins/plugin-31");
  gtk_container_add (GTK_CONTAINER (window), today);
  gtk_widget_show (window);
  pump (300);
  g_assert_cmpstr (gtk_widget_get_name (today), ==, "caramos-today");
  day = cc_today_day_label (CC_TODAY (today));
  lunar = cc_today_lunar_label (CC_TODAY (today));
  moon = cc_today_moon (CC_TODAY (today));
  g_assert_cmpstr (gtk_widget_get_name (day), ==, "caramos-today-day");
  g_assert_cmpstr (gtk_widget_get_name (lunar), ==, "caramos-today-lunar");
  g_assert_cmpstr (gtk_widget_get_name (moon), ==, "caramos-today-moon");
  g_assert_true (gtk_widget_get_mapped (moon));
  g_assert_cmpint (gtk_widget_get_allocated_width (moon), ==, 22);
  /* Its look (panel.css) is below the theme: a rule at the theme's priority, as CaramOS Looks' gtk.css, wins over
   * every part of it, and the theme's button rules never reach it. */
  {
    GtkCssProvider *theme = gtk_css_provider_new ();
    PangoFontDescription *font = NULL;
    GdkRGBA *background = NULL;

    g_assert_cmpstr (gtk_widget_get_name (today), ==, "caramos-today");
    g_assert_cmpstr (gtk_widget_path_iter_get_object_name (gtk_widget_get_path (today), -1), ==, "caramos-today-button");
    gtk_css_provider_load_from_data (theme,
                                     "button { background-color: #0000ff; padding: 30px; }"
                                     "#caramos-today-moon { min-width: 16px; min-height: 16px; }"
                                     "#caramos-today:hover { background-color: #ff0000; }"
                                     "#caramos-today-day { font-weight: bold; font-size: 12pt; }",
                                     -1, NULL);
    gtk_style_context_add_provider_for_screen (gdk_screen_get_default (), GTK_STYLE_PROVIDER (theme),
                                               GTK_STYLE_PROVIDER_PRIORITY_THEME);
    g_assert_true (WAIT (gtk_widget_get_allocated_width (moon) == 16));
    gtk_style_context_get (gtk_widget_get_style_context (day), GTK_STATE_FLAG_NORMAL, "font", &font, NULL);
    g_assert_cmpint (pango_font_description_get_weight (font), ==, PANGO_WEIGHT_BOLD);
    g_assert_cmpint (pango_font_description_get_size (font), ==, 12 * PANGO_SCALE);
    pango_font_description_free (font);
    gtk_style_context_get (gtk_widget_get_style_context (today), GTK_STATE_FLAG_NORMAL, "background-color",
                           &background, NULL);
    g_assert_cmpfloat (background->blue, ==, 0); /* not the theme's button colour */
    gdk_rgba_free (background);
    gtk_style_context_get (gtk_widget_get_style_context (today), GTK_STATE_FLAG_PRELIGHT, "background-color",
                           &background, NULL);
    g_assert_cmpfloat (background->red, ==, 1);
    gdk_rgba_free (background);
    gtk_style_context_remove_provider_for_screen (gdk_screen_get_default (), GTK_STYLE_PROVIDER (theme));
    g_object_unref (theme);
    g_assert_true (WAIT (gtk_widget_get_allocated_width (moon) == 22));
  }
  /* Defaults: the weekday in full, the lunar line shown; the full lunar date as the tooltip. */
  g_assert_true (gtk_widget_get_visible (lunar));
  g_assert_cmpint (strlen (gtk_label_get_text (GTK_LABEL (lunar))), >, 3);
  full = g_strdup (gtk_label_get_text (GTK_LABEL (day)));
  g_assert_nonnull (strchr (full, ','));
  {
    char *tip = gtk_widget_get_tooltip_text (today);

    g_assert_nonnull (strstr (tip, ":")); /* "Âm lịch: ..." / "Lunar calendar: ..." */
    g_free (tip);
  }

  /* lunar = false: the line hides, the moon and the same widgets stay. */
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-31/lunar", "-n", "-t", "bool", "-s", "false", NULL);
  g_assert_true (WAIT (!gtk_widget_get_visible (lunar)));
  g_assert_true (cc_today_lunar_label (CC_TODAY (today)) == lunar);
  g_assert_true (gtk_widget_get_mapped (moon));
  /* moon = false (today-2): the moon hides, the lines stay; true again: it is back, the same widget. */
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-31/moon", "-n", "-t", "bool", "-s", "false", NULL);
  g_assert_true (WAIT (!gtk_widget_get_visible (moon)));
  g_assert_true (cc_today_moon (CC_TODAY (today)) == moon);
  g_assert_true (gtk_widget_get_mapped (day));
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-31/moon", "-r", NULL);
  g_assert_true (WAIT (gtk_widget_get_mapped (moon)));
  /* weekday = short: a shorter weekday, the same date after the comma. */
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-31/weekday", "-n", "-t", "string", "-s", "short", NULL);
  g_assert_true (WAIT (strlen (gtk_label_get_text (GTK_LABEL (day))) < strlen (full)));
  g_assert_cmpstr (strchr (gtk_label_get_text (GTK_LABEL (day)), ','), ==, strchr (full, ','));
  /* An unknown word: full. */
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-31/weekday", "-n", "-t", "string", "-s", "abc", NULL);
  g_assert_true (WAIT (g_strcmp0 (gtk_label_get_text (GTK_LABEL (day)), full) == 0));
  /* Taken away: back to the defaults. */
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-31/lunar", "-r", NULL);
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-31/weekday", "-r", NULL);
  g_assert_true (WAIT (gtk_widget_get_visible (lunar)));
  g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (day)), ==, full);
  g_assert_true (cc_today_day_label (CC_TODAY (today)) == day);

  /* Waking up (logind's PrepareForSleep false, here on the test bus, which is the system bus too): the date again at
   * once, not at the next minute. */
  {
    GDBusConnection *bus = g_bus_get_sync (G_BUS_TYPE_SYSTEM, NULL, NULL);
    guint owner = g_bus_own_name_on_connection (bus, "org.freedesktop.login1", G_BUS_NAME_OWNER_FLAGS_NONE, NULL,
                                                NULL, NULL, NULL);
    gboolean redone = FALSE;

    pump (200);
    gtk_label_set_text (GTK_LABEL (day), "x");
    for (int i = 0; i < 50 && !redone; i++)
      {
        g_dbus_connection_emit_signal (bus, NULL, "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
                                       "PrepareForSleep", g_variant_new ("(b)", FALSE), NULL);
        pump (100);
        redone = g_strcmp0 (gtk_label_get_text (GTK_LABEL (day)), full) == 0;
      }
    g_assert_true (redone);
    /* Going to sleep changes nothing. */
    gtk_label_set_text (GTK_LABEL (day), "x");
    g_dbus_connection_emit_signal (bus, NULL, "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
                                   "PrepareForSleep", g_variant_new ("(b)", TRUE), NULL);
    pump (300);
    g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (day)), ==, "x");
    g_bus_unown_name (owner);
    g_object_unref (bus);
  }
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-31/lunar", "-n", "-t", "bool", "-s", "true", NULL);
  g_assert_true (WAIT (g_strcmp0 (gtk_label_get_text (GTK_LABEL (day)), full) == 0));
  xq ("-c", "xfce4-panel", "-p", "/plugins/plugin-31/lunar", "-r", NULL);

  /* A click opens the calendar on it; a second closes it. */
  g_assert_null (cc_today_calendar (CC_TODAY (today)));
  release_on (today);
  g_assert_nonnull (cc_today_calendar (CC_TODAY (today)));
  g_assert_true (gtk_widget_get_visible (cc_today_calendar (CC_TODAY (today))));
  g_assert_true (gtk_widget_get_state_flags (today) & GTK_STATE_FLAG_CHECKED);
  g_assert_false (gtk_widget_get_has_tooltip (today));
  pump (350);
  release_on (today);
  g_assert_false (gtk_widget_get_visible (cc_today_calendar (CC_TODAY (today))));
  g_assert_false (gtk_widget_get_state_flags (today) & GTK_STATE_FLAG_CHECKED);
  g_assert_true (gtk_widget_get_has_tooltip (today));

  g_free (full);
  gtk_widget_destroy (window);
  pump (300);
  xfconf_shutdown ();
  stop_bus ();
}

/* Whether the calendar (CLOCK) or the Control Center's popup is shown. */
static gboolean
card_shown (GtkWidget *box, gboolean clock)
{
  GtkWidget *card = clock ? GTK_WIDGET (cc_control_center_calendar (box)) : GTK_WIDGET (cc_control_center_popup (box));

  return card != NULL && gtk_widget_get_visible (card);
}

/* The clicks of one taskbar button, starting with its card closed and ending closed. A click just after the card hid
 * does not open it again (cc_card_popup_toggle), hence the pauses. */
static void
check_clicks (GtkWidget *box, GtkWidget *button, gboolean clock)
{
  g_assert_false (card_shown (box, clock));
  /* Left opens. */
  g_assert_false (click_on (button, 1, 0, 0));
  g_assert_true (card_shown (box, clock));
  /* Right, no Ctrl, does the same as left (here it closes) and its press is stopped. */
  g_assert_true (click_on (button, 3, 0, 0));
  g_assert_false (card_shown (box, clock));
  pump (350);
  g_assert_true (click_on (button, 3, 0, 0));
  g_assert_true (card_shown (box, clock));
  /* Ctrl+right goes to Xfce's plugin menu and opens or closes nothing. */
  g_assert_false (click_on (button, 3, GDK_CONTROL_MASK, GDK_CONTROL_MASK));
  g_assert_true (card_shown (box, clock));
  /* Ctrl held on the press only: still the menu, still nothing. */
  g_assert_false (click_on (button, 3, GDK_CONTROL_MASK, 0));
  g_assert_true (card_shown (box, clock));
  /* Ctrl held on the release only: a plain right-click, it closes. */
  g_assert_true (click_on (button, 3, 0, GDK_CONTROL_MASK));
  g_assert_false (card_shown (box, clock));
  pump (350);
  /* Middle-click toggles like left-click (as in the Python Control Center). */
  g_assert_false (click_on (button, 2, 0, 0));
  g_assert_true (card_shown (box, clock));
  g_assert_false (click_on (button, 2, 0, 0));
  g_assert_false (card_shown (box, clock));
}

static void
body_right_click_like_left_click (void)
{
  GtkWidget *box, *window;

  start_bus (FALSE);
  window = make_control_center (&box);
  pump (300);
  check_clicks (box, cc_control_center_clock (box), TRUE);
  pump (350);
  check_clicks (box, cc_control_center_indicator (box), FALSE);

  gtk_widget_destroy (window);
  pump (200);
  stop_bus ();
}

/* While the Control Center's popup is open its button stays :checked (CaramOS Looks lights it, as Cinnamon lights
 * the applet while its menu is open) and has no tooltip, which would cover the popup (owner 21/12: Xfce must look
 * like Cinnamon). */
static void
body_indicator_checked_while_open (void)
{
  GtkWidget *box, *window, *indicator;
  CcPopup *popup;

  start_bus (FALSE);
  window = make_control_center (&box);
  indicator = GTK_WIDGET (cc_control_center_indicator (box));
  popup = cc_control_center_popup (box);
  pump (300);
  g_assert_false (gtk_widget_get_state_flags (indicator) & GTK_STATE_FLAG_CHECKED);
  cc_card_popup_show (CC_CARD_POPUP (popup), NULL, GDK_CURRENT_TIME);
  pump (100);
  g_assert_true (gtk_widget_get_state_flags (indicator) & GTK_STATE_FLAG_CHECKED);
  g_assert_false (gtk_widget_get_has_tooltip (indicator));
  cc_card_popup_hide (CC_CARD_POPUP (popup));
  pump (100);
  g_assert_false (gtk_widget_get_state_flags (indicator) & GTK_STATE_FLAG_CHECKED);
  g_assert_true (gtk_widget_get_has_tooltip (indicator));

  gtk_widget_destroy (window);
  pump (200);
  stop_bus ();
}

static void
body_clock_opens_calendar (void)
{
  GtkWidget *box, *window, *clock, *card, *cell, *day_lunar;
  CcCalendar *calendar;
  GdkRectangle anchor = { 0 };
  int year, month, width, next_year, next_month;

  start_bus (FALSE);
  window = make_control_center (&box);
  clock = cc_control_center_clock (box);
  pump (300);
  g_assert_null (cc_control_center_calendar (box));

  /* A click on the clock opens the calendar above it (made the first time), never with the Control Center's popup,
   * and the clock keeps its round patch while it is open. */
  cc_card_popup_show (CC_CARD_POPUP (cc_control_center_popup (box)), NULL, GDK_CURRENT_TIME);
  release_on (clock);
  calendar = cc_control_center_calendar (box);
  g_assert_nonnull (calendar);
  g_assert_true (gtk_widget_get_visible (GTK_WIDGET (calendar)));
  g_assert_false (gtk_widget_get_visible (GTK_WIDGET (cc_control_center_popup (box))));
  g_assert_true (gtk_widget_get_state_flags (clock) & GTK_STATE_FLAG_CHECKED);
  card = cc_card_popup_card (CC_CARD_POPUP (calendar));
  g_assert_true (gtk_style_context_has_class (gtk_widget_get_style_context (card), "caramos-cc-calendar"));
  /* Its width from style.css, not a size request: CaramOS Looks narrows it to Cinnamon's calendar. The days need a
   * little more than the min-width (298 px, as with the size request before). */
  gtk_widget_get_size_request (card, &width, NULL);
  g_assert_cmpint (width, ==, -1);
  gtk_widget_get_preferred_width (card, &width, NULL);
  g_assert_cmpint (width, >=, CC_CALENDAR_CARD_WIDTH);
  g_assert_cmpint (width, <=, CC_CALENDAR_CARD_WIDTH + 4);
  g_assert_true (cc_card_popup_get_anchor (CC_CARD_POPUP (calendar), &anchor));
  /* Centred on the clock, on a screen wide enough not to push it inside. */
  g_assert_cmpint (cc_card_popup_left (CC_CARD_POPUP (calendar),
                                       &(GdkRectangle){ anchor.x + anchor.width / 2 - 2000, 0, 4000, 1000 }, 296),
                   ==, anchor.x + anchor.width / 2 - 148);
  /* Not dark: the light theme is in use (no xsettings). The dark look is the calendar window's own class. */
  g_assert_false (gtk_style_context_has_class (gtk_widget_get_style_context (GTK_WIDGET (calendar)), "dark"));

  /* Page Down shows the next month; Home shows this month again; Escape closes it. */
  cc_calendar_shown (calendar, &year, &month);
  g_assert_true (press_key (GTK_WIDGET (calendar), GDK_KEY_Page_Down));
  cc_calendar_shown (calendar, &next_year, &next_month);
  g_assert_cmpint (next_year * 12 + next_month, ==, year * 12 + month + 1);
  g_assert_true (press_key (GTK_WIDGET (calendar), GDK_KEY_Home));
  cc_calendar_shown (calendar, &next_year, &next_month);
  g_assert_cmpint (next_year * 12 + next_month, ==, year * 12 + month);

  /* The lunar day under the first day of the grid, and what a screen reader says of it; paged past the lunar table
   * (1800-2199) the days have none, and nothing is said about it. The grid starts on Monday or Sunday. */
  cell = find_class (GTK_WIDGET (calendar), "caramos-cc-cal-day");
  day_lunar = find_class (cell, "caramos-cc-cal-day-lunar");
  cc_calendar_show_month (calendar, 2026, 12);
  g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (day_lunar)), !=, "");
  g_assert_nonnull (strstr (atk_object_get_name (gtk_widget_get_accessible (cell)), ", Lunar calendar: day "));
  cc_calendar_show_month (calendar, 2300, 1);
  g_assert_cmpstr (gtk_label_get_text (GTK_LABEL (day_lunar)), ==, "");
  g_assert_null (strstr (atk_object_get_name (gtk_widget_get_accessible (cell)), "Lunar"));
  g_assert_false (g_str_has_suffix (atk_object_get_name (gtk_widget_get_accessible (cell)), ", "));
  g_assert_false (gtk_style_context_has_class (gtk_widget_get_style_context (day_lunar), "caramos-cc-cal-mark"));
  g_assert_true (press_key (GTK_WIDGET (calendar), GDK_KEY_Home));
  g_assert_true (press_key (GTK_WIDGET (calendar), GDK_KEY_Escape));
  g_assert_false (gtk_widget_get_visible (GTK_WIDGET (calendar)));
  g_assert_false (gtk_widget_get_state_flags (clock) & GTK_STATE_FLAG_CHECKED);

  gtk_widget_destroy (window);
  pump (200);
  stop_bus ();
}

/* "Thanh dọc Unity": on a taskbar down the side of the screen (the panel's mode is vertical or deskbar) the time and
 * the status icons were in a row wider than the bar, over the window beside it. The plugin then stacks them one under
 * another and the clock shows the time over the date; back on a bar along an edge, they are in a row again. */
static void
body_vertical_panel (void)
{
  GtkWidget *box, *window, *indicator, *top, *clock, *label, *network, *volume, *time, *item, *item_window;
  GtkWidget *item_label;
  int narrow;

  start_bus (FALSE);
  window = make_control_center (&box);
  indicator = cc_control_center_indicator (box);
  clock = cc_control_center_clock (box);
  top = gtk_bin_get_child (GTK_BIN (indicator));
  label = find_widget (clock, "caramos-cc-clock-label", NULL);
  network = find_widget (indicator, NULL, "network-");
  volume = cc_indicator_volume_image (CC_INDICATOR (indicator));
  time = find_widget (indicator, "caramos-cc-panel-time", NULL);
  pump (300);
  g_assert_cmpint (gtk_orientable_get_orientation (GTK_ORIENTABLE (box)), ==, GTK_ORIENTATION_HORIZONTAL);
  g_assert_null (strchr (gtk_label_get_text (GTK_LABEL (label)), '\n'));
  g_assert_false (has_class (indicator, "caramos-cc-vertical"));

  cc_control_center_set_orientation (box, GTK_ORIENTATION_VERTICAL);
  pump (300);
  g_assert_cmpint (gtk_orientable_get_orientation (GTK_ORIENTABLE (box)), ==, GTK_ORIENTATION_VERTICAL);
  g_assert_cmpint (gtk_orientable_get_orientation (GTK_ORIENTABLE (top)), ==, GTK_ORIENTATION_VERTICAL);
  g_assert_true (has_class (indicator, "caramos-cc-vertical"));
  g_assert_true (has_class (clock, "caramos-cc-vertical"));
  /* The volume over its percentage, the network over the volume. */
  g_assert_cmpint (gtk_orientable_get_orientation (GTK_ORIENTABLE (gtk_widget_get_parent (volume))), ==,
                   GTK_ORIENTATION_VERTICAL);
  g_assert_cmpint (middle_y_of (network, indicator), <, middle_y_of (volume, indicator));
  /* The time centred over the icons, not at the bar's left edge. */
  g_assert_cmpfloat (gtk_label_get_xalign (GTK_LABEL (time)), ==, 0.5);
  /* The clock: its time over its day and month ("Wednesday 09:05, 16 December" in a row). */
  g_assert_nonnull (strchr (gtk_label_get_text (GTK_LABEL (label)), '\n'));
  g_assert_cmpint (gtk_label_get_justify (GTK_LABEL (label)), ==, GTK_JUSTIFY_CENTER);
  g_assert_true (WAIT (gtk_widget_get_allocated_width (clock) > 1));
  /* Narrow: no wider than its widest line, far less than the row it was. */
  gtk_widget_get_preferred_width (box, NULL, &narrow);
  g_assert_cmpint (narrow, <, 80);

  /* Back along an edge: one row again. */
  cc_control_center_set_orientation (box, GTK_ORIENTATION_HORIZONTAL);
  pump (100);
  g_assert_cmpint (gtk_orientable_get_orientation (GTK_ORIENTABLE (box)), ==, GTK_ORIENTATION_HORIZONTAL);
  g_assert_cmpint (gtk_orientable_get_orientation (GTK_ORIENTABLE (top)), ==, GTK_ORIENTATION_HORIZONTAL);
  g_assert_cmpint (gtk_orientable_get_orientation (GTK_ORIENTABLE (gtk_widget_get_parent (volume))), ==,
                   GTK_ORIENTATION_HORIZONTAL);
  g_assert_false (has_class (indicator, "caramos-cc-vertical"));
  g_assert_false (has_class (clock, "caramos-cc-vertical"));
  g_assert_cmpfloat (gtk_label_get_xalign (GTK_LABEL (time)), ==, 0);
  g_assert_null (strchr (gtk_label_get_text (GTK_LABEL (label)), '\n'));

  /* The CaramOS clock on its own (clock-2) does the same. */
  item_window = gtk_window_new (GTK_WINDOW_TOPLEVEL);
  item = cc_clock_item_new ();
  gtk_container_add (GTK_CONTAINER (item_window), item);
  gtk_widget_show (item_window);
  item_label = find_widget (cc_clock_item_clock (item), "caramos-cc-clock-label", NULL);
  g_assert_null (strchr (gtk_label_get_text (GTK_LABEL (item_label)), '\n'));
  cc_clock_item_set_orientation (item, GTK_ORIENTATION_VERTICAL);
  g_assert_nonnull (strchr (gtk_label_get_text (GTK_LABEL (item_label)), '\n'));
  cc_clock_item_set_orientation (item, GTK_ORIENTATION_HORIZONTAL);
  g_assert_null (strchr (gtk_label_get_text (GTK_LABEL (item_label)), '\n'));

  gtk_widget_destroy (item_window);
  gtk_widget_destroy (window);
  pump (200);
  stop_bus ();
}

/* The Bluetooth list while Bluetooth is off says so and offers no search and no device; switched on, both are there. */
static void
body_bluetooth_off_offers_no_search (void)
{
  GtkWidget *box, *window, *card;
  CcBluetoothDevice *device;
  CcBluetoothState *state;
  CcPopup *popup;

  start_bus (FALSE);
  window = make_control_center (&box);
  popup = cc_control_center_popup (box);
  state = (CcBluetoothState *) cc_bluetooth_backend_state (cc_control_center_backends (box)->bluetooth);
  pump (500); /* BlueZ (none here) has answered; then a computer with Bluetooth and one paired device */
  state->available = TRUE;
  state->powered = FALSE;
  device = cc_bluetooth_device_new ();
  g_free (device->name);
  device->name = g_strdup ("Headphones");
  device->paired = TRUE;
  g_ptr_array_add (state->devices, device);
  cc_card_popup_show (CC_CARD_POPUP (popup), NULL, GDK_CURRENT_TIME);
  card = cc_card_popup_card (CC_CARD_POPUP (popup));

  gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open details for Bluetooth")));
  g_assert_cmpstr (cc_popup_inline_kind (popup), ==, "bluetooth");
  g_assert_nonnull (find (card, is_label, "Bluetooth is off"));
  g_assert_nonnull (find (card, is_label, "Bluetooth settings"));
  g_assert_null (find (card, is_label, "Search for new devices"));
  g_assert_null (find (card, is_label, "Headphones"));

  gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open details for Bluetooth")));
  state->powered = TRUE;
  gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open details for Bluetooth")));
  g_assert_null (find (card, is_label, "Bluetooth is off"));
  g_assert_nonnull (find (card, is_label, "Search for new devices"));
  g_assert_nonnull (find (card, is_label, "Headphones"));

  gtk_widget_destroy (window);
  pump (200);
  stop_bus ();
}

#define UNSAVED "An app is busy or has unsaved work. What is not saved will be lost."
static gboolean has_unsaved;

static void
session_manager_call (GDBusConnection *conn, const char *sender, const char *path, const char *iface, const char *method,
                      GVariant *args, GDBusMethodInvocation *invocation, gpointer data)
{
  guint flags = 0;

  g_variant_get (args, "(u)", &flags);
  g_dbus_method_invocation_return_value (invocation, g_variant_new ("(b)", has_unsaved && flags == 1));
}

/* xfce4-session-logout --reboot does not ask the programs: Xed's unsaved text was lost (Xfce 4.20, second trial of 2.0). */
static void
body_power_menu_tells_of_unsaved_work (void)
{
  static const GDBusInterfaceVTable vtable = { session_manager_call, NULL, NULL, { 0 } };
  GtkWidget *box, *window, *card;
  GDBusConnection *manager;
  CcPopup *popup;
  CcBackends *b;

  start_bus (FALSE);
  manager = serve ("org.xfce.SessionManager", "/org/xfce/SessionManager",
                   "<node><interface name='org.xfce.Session.Manager'><method name='IsInhibited'>"
                   "<arg type='u' direction='in'/><arg type='b' direction='out'/></method></interface></node>", &vtable);
  window = make_control_center (&box);
  popup = cc_control_center_popup (box);
  b = cc_control_center_backends (box);
  pump (500);
  b->session_state.available = TRUE;
  b->session_state.can_restart = TRUE;
  cc_card_popup_show (CC_CARD_POPUP (popup), NULL, GDK_CURRENT_TIME);
  card = cc_card_popup_card (CC_CARD_POPUP (popup));
  gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open power menu")));
  for (int i = 0; i < 2; i++)
    {
      has_unsaved = i == 1;
      gtk_button_clicked (GTK_BUTTON (button_with_label (card, "Restart…")));
      g_assert_false (gtk_widget_get_visible (find (card, is_label, UNSAVED)));
      pump (300);
      g_assert_cmpint (gtk_widget_get_visible (find (card, is_label, UNSAVED)), ==, has_unsaved);
      {
        /* The card grew with the line: its buttons are not below what is shown of it. */
        GtkWidget *cancel = button_with_label (card, "Cancel");
        GtkWidget *shown = gtk_widget_get_ancestor (cancel, GTK_TYPE_SCROLLED_WINDOW);
        int y = -1;

        g_assert_true (gtk_widget_translate_coordinates (cancel, shown, 0, 0, NULL, &y));
        g_assert_cmpint (y + gtk_widget_get_allocated_height (cancel), <=, gtk_widget_get_allocated_height (shown));
      }
      gtk_button_clicked (GTK_BUTTON (button_with_label (card, "Cancel")));
    }
  /* The question goes before the answer comes: nothing happens. */
  gtk_button_clicked (GTK_BUTTON (button_with_label (card, "Restart…")));
  gtk_button_clicked (GTK_BUTTON (button_with_label (card, "Cancel")));
  pump (300);

  gtk_widget_destroy (window);
  pump (200);
  g_dbus_connection_close_sync (manager, NULL, NULL);
  g_object_unref (manager);
  stop_bus ();
}

static void
body_power_menu_asks_before_restart (void)
{
  GtkWidget *box, *window, *card;
  CcPopup *popup;
  CcBackends *b;

  start_bus (FALSE);
  window = make_control_center (&box);
  popup = cc_control_center_popup (box);
  b = cc_control_center_backends (box);
  pump (500); /* logind (none here) has answered; then the session tools are said to be there */
  b->session_state.available = TRUE;
  b->session_state.can_restart = TRUE;
  cc_card_popup_show (CC_CARD_POPUP (popup), NULL, GDK_CURRENT_TIME);
  card = cc_card_popup_card (CC_CARD_POPUP (popup));

  /* The power button opens the power menu under the header; Restart asks first, and Cancel goes back to the menu. */
  gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open power menu")));
  g_assert_cmpstr (cc_popup_inline_kind (popup), ==, "power");
  gtk_button_clicked (GTK_BUTTON (button_with_label (card, "Restart…")));
  g_assert_nonnull (find (card, is_label, "Restart the computer?"));
  g_assert_cmpuint (spawned->len, ==, 0);
  gtk_button_clicked (GTK_BUTTON (button_with_label (card, "Cancel")));
  g_assert_null (find (card, is_label, "Restart the computer?"));
  /* Escape at the question is its Cancel: the power menu stays (it closed the whole card on Xfce, first trial of 2.0). */
  gtk_button_clicked (GTK_BUTTON (button_with_label (card, "Restart…")));
  g_assert_true (press_key (GTK_WIDGET (popup), GDK_KEY_Escape));
  g_assert_null (find (card, is_label, "Restart the computer?"));
  g_assert_cmpstr (cc_popup_inline_kind (popup), ==, "power");
  g_assert_true (gtk_widget_get_visible (GTK_WIDGET (popup)));

  /* The second click of a double click on "Restart…" is no answer; the question stays. */
  for (int tries = 0; tries < 20; tries++)
    {
      gint64 asked = g_get_monotonic_time ();

      gtk_button_clicked (GTK_BUTTON (button_with_label (card, "Restart…")));
      gtk_button_clicked (GTK_BUTTON (button_with_label (card, "Restart")));
      if (spawned->len == 0 || g_get_monotonic_time () - asked < 400 * 1000)
        break;
      g_ptr_array_set_size (spawned, 0); /* a busy computer: too slow for a double click, so once more */
      cc_card_popup_show (CC_CARD_POPUP (popup), NULL, GDK_CURRENT_TIME);
      gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open power menu")));
    }
  g_assert_cmpuint (spawned->len, ==, 0);
  g_assert_nonnull (find (card, is_label, "Restart the computer?"));

  /* The confirmation's Restart after that: the popup closes and the session restarts. */
  pump (450);
  gtk_button_clicked (GTK_BUTTON (button_with_label (card, "Restart")));
  g_assert_false (gtk_widget_get_visible (GTK_WIDGET (popup)));
  g_assert_cmpuint (spawned->len, ==, 1);
  g_assert_cmpstr (g_ptr_array_index (spawned, 0), ==, "xfce4-session-logout --reboot");

  /* Escape closes an open inline card before the popup. */
  cc_card_popup_show (CC_CARD_POPUP (popup), NULL, GDK_CURRENT_TIME);
  g_assert_cmpstr (cc_popup_inline_kind (popup), ==, "");
  gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open power menu")));
  g_assert_true (press_key (GTK_WIDGET (popup), GDK_KEY_Escape));
  g_assert_cmpstr (cc_popup_inline_kind (popup), ==, "");
  g_assert_true (gtk_widget_get_visible (GTK_WIDGET (popup)));
  g_assert_true (press_key (GTK_WIDGET (popup), GDK_KEY_Escape));
  g_assert_false (gtk_widget_get_visible (GTK_WIDGET (popup)));

  gtk_widget_destroy (window);
  pump (200);
  stop_bus ();
}

/* The screenshot button runs what Super+Shift+S runs, which knows the Flameshot from Flathub too (first trial of 2.0). */
static void
body_screenshot_runs_what_the_shortcut_runs (void)
{
  GtkWidget *box, *window, *card;
  CcPopup *popup;
  g_autofree char *folder = g_dir_make_tmp ("cc-screenshot-XXXXXX", NULL);
  g_autofree char *area = g_build_filename (folder, "caramos-screenshot-area", NULL);
  g_autofree char *path = g_strdup (g_getenv ("PATH"));
  g_autofree char *with = g_strconcat (folder, ":", path, NULL);

  g_assert_true (g_file_set_contents (area, "#!/bin/sh\n", -1, NULL));
  g_assert_cmpint (g_chmod (area, 0755), ==, 0);
  g_setenv ("PATH", with, TRUE);
  start_bus (FALSE);
  window = make_control_center (&box);
  popup = cc_control_center_popup (box);
  pump (500);
  cc_card_popup_show (CC_CARD_POPUP (popup), NULL, GDK_CURRENT_TIME);
  card = cc_card_popup_card (CC_CARD_POPUP (popup));
  pump (300); /* the card is up and holds the pointer before the click hides it */
  gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Take a screenshot")));
  pump (600);
  g_assert_cmpuint (spawned->len, ==, 1);
  g_assert_cmpstr (g_ptr_array_index (spawned, 0), ==, area);

  gtk_widget_destroy (window);
  pump (200);
  stop_bus ();
  g_setenv ("PATH", path, TRUE);
  g_unlink (area);
  g_rmdir (folder);
}

/* A low screen (1280x800, 1366x768): with the power menu open every entry of it can be seen, the card is as high as before, so
 * the button stays under the pointer, and the rows that stood aside for it come back when it closes. On a high screen no row
 * goes. */
static void
body_power_menu_fits_a_low_screen (void)
{
  GtkWidget *box, *window, *card;
  GtkRequisition before, open;
  GdkRectangle anchor = { 1100, 0, 60, 48 };
  GList *children;
  GArray *shown = g_array_new (FALSE, FALSE, sizeof (gboolean));
  GtkWidget *shut_down;
  CcPopup *popup;
  CcBackends *b;
  guint i, gone;
  int x, y;

  start_bus (FALSE);
  window = make_control_center (&box);
  popup = cc_control_center_popup (box);
  b = cc_control_center_backends (box);
  pump (500);
  b->session_state.available = TRUE;
  b->session_state.can_suspend = b->session_state.can_restart = b->session_state.can_shutdown = TRUE;
  b->session_state.can_logout = b->session_state.can_switch_user = TRUE;
  card = cc_card_popup_card (CC_CARD_POPUP (popup));
  anchor.y = 976;
  cc_card_popup_show (CC_CARD_POPUP (popup), &anchor, GDK_CURRENT_TIME);
  pump (300);
  gtk_widget_get_preferred_size (GTK_WIDGET (popup), &before, NULL);
  children = gtk_container_get_children (GTK_CONTAINER (card));
  for (GList *l = children; l != NULL; l = l->next)
    {
      gboolean visible = gtk_widget_get_visible (l->data);

      g_array_append_val (shown, visible);
    }

  /* High: the card grows, all its rows stay. */
  gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open power menu")));
  gtk_widget_get_preferred_size (GTK_WIDGET (popup), &open, NULL);
  g_assert_cmpint (open.height, >, before.height + 150);
  g_assert_cmpint (open.height, <=, cc_card_popup_room (CC_CARD_POPUP (popup)));
  gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open power menu")));

  /* Low: 60 px more than the card needs. */
  anchor.y = before.height + 60;
  cc_card_popup_show (CC_CARD_POPUP (popup), &anchor, GDK_CURRENT_TIME);
  for (int round = 0; round < 2; round++)
    {
      gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open power menu")));
      pump (300);
      g_assert_cmpint (gtk_widget_get_allocated_height (GTK_WIDGET (popup)), ==, before.height);
      shut_down = button_with_label (card, "Shut down…");
      g_assert_true (gtk_widget_get_mapped (shut_down));
      g_assert_true (gtk_widget_get_mapped (button_with_label (card, "Suspend")));
      g_assert_true (gtk_widget_translate_coordinates (shut_down, GTK_WIDGET (popup), 0, 0, &x, &y));
      g_assert_cmpint (y + gtk_widget_get_allocated_height (shut_down), <, before.height);
      for (i = 0, gone = 0; i < shown->len; i++)
        gone += g_array_index (shown, gboolean, i) && !gtk_widget_get_visible (g_list_nth_data (children, i));
      g_assert_cmpuint (gone, >, 0);
      gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open power menu")));
      pump (100);
      for (i = 0; i < shown->len; i++)
        g_assert_cmpint (gtk_widget_get_visible (g_list_nth_data (children, i)), ==, g_array_index (shown, gboolean, i));
      g_assert_cmpint (gtk_widget_get_allocated_height (GTK_WIDGET (popup)), ==, before.height);
    }

  g_list_free (children);
  g_array_free (shown, TRUE);
  gtk_widget_destroy (window);
  pump (200);
  stop_bus ();
}

static void
count_unmap (GtkWidget *widget, int *unmapped)
{
  (*unmapped)++;
}

/* The power menu open on a low screen while the battery, the network or the sound says something: the card is fitted again, and
 * the entry with the keyboard's focus keeps it. An entry that is unmapped meanwhile also loses the click whose button is
 * down. */
static void
body_power_menu_keeps_its_place_on_a_low_screen (void)
{
  GtkWidget *box, *window, *card, *shut_down;
  GtkRequisition before;
  GdkRectangle anchor = { 1100, 976, 60, 48 };
  CcPopup *popup;
  CcBackends *b;
  int unmapped = 0;

  start_bus (FALSE);
  window = make_control_center (&box);
  popup = cc_control_center_popup (box);
  b = cc_control_center_backends (box);
  pump (500);
  b->session_state.available = TRUE;
  b->session_state.can_suspend = b->session_state.can_restart = b->session_state.can_shutdown = TRUE;
  b->session_state.can_logout = b->session_state.can_switch_user = TRUE;
  card = cc_card_popup_card (CC_CARD_POPUP (popup));
  cc_card_popup_show (CC_CARD_POPUP (popup), &anchor, GDK_CURRENT_TIME);
  pump (300);
  gtk_widget_get_preferred_size (GTK_WIDGET (popup), &before, NULL);
  anchor.y = before.height + 60;
  cc_card_popup_show (CC_CARD_POPUP (popup), &anchor, GDK_CURRENT_TIME);
  gtk_button_clicked (GTK_BUTTON (find (card, has_tooltip, "Open power menu")));
  pump (300);
  g_assert_cmpint (gtk_widget_get_allocated_height (GTK_WIDGET (popup)), ==, before.height);

  shut_down = button_with_label (card, "Shut down…");
  g_signal_connect (shut_down, "unmap", G_CALLBACK (count_unmap), &unmapped);
  gtk_widget_grab_focus (shut_down);
  g_assert_true (gtk_window_get_focus (GTK_WINDOW (popup)) == shut_down);
  g_signal_emit_by_name (b->battery, "changed");
  g_signal_emit_by_name (b->network, "changed");
  pump (100);
  g_assert_cmpint (unmapped, ==, 0);
  g_assert_true (gtk_window_get_focus (GTK_WINDOW (popup)) == shut_down);
  g_assert_cmpint (gtk_widget_get_allocated_height (GTK_WIDGET (popup)), ==, before.height);

  gtk_widget_destroy (window);
  pump (200);
  stop_bus ();
}

static void
waits_for_old_owner (gboolean with_pulse)
{
  GDBusConnection *bus;
  GtkWidget *box, *window;
  CcOsd *osd;

  /* The Python Control Center of the old plugin still has the name when the new plugin starts (it leaves on its own,
   * a moment after the panel restarted). The new one waits in the queue and takes the name when the old one lets
   * go: the sound keys keep their OSD. */
  start_bus (FALSE);
  if (with_pulse)
    start_pulse ();
  bus = other_process ();
  g_assert_cmpuint (bus_name_call (bus, "RequestName", g_variant_new ("(su)", CC_DBUS_NAME, 4 /* do not queue */)),
                    ==, 1 /* primary owner */);
  window = make_control_center (&box);
  pump (500);
  g_assert_false (owned_by_other (bus));
  g_assert_cmpuint (bus_name_call (bus, "ReleaseName", g_variant_new ("(s)", CC_DBUS_NAME)), ==, 1 /* released */);
  /* The bus gave the name on at once. The main loop has not run since, so the plugin does not know it yet, and a call in
   * this very moment has to be answered too. */
  g_assert_true (owned_by_other (bus));

  if (with_pulse)
    {
      g_assert_true (WAIT (cc_audio_backend_state (cc_control_center_backends (box)->audio)->available));
      activate (bus, "osd", g_variant_new_string ("output"));
      g_assert_true (WAIT ((osd = cc_control_center_osd (box)) != NULL && gtk_widget_get_visible (GTK_WIDGET (osd))));
    }
  else
    {
      /* Without a sound server the action still answers, the name stays with the C side and no bar shows. */
      activate (bus, "osd", g_variant_new_string ("output"));
      pump (CC_OSD_FOLLOW_US / 1000 + 300);
      g_assert_true (name_has_owner (bus));
      g_assert_true (owned_by_other (bus));
      g_assert_null (cc_control_center_osd (box));
    }

  gtk_widget_destroy (window);
  g_assert_true (WAIT (!name_has_owner (bus)));
  g_object_unref (bus);
  pump (200);
  stop_bus ();
}

static void
body_waits_for_old_owner (void)
{
  waits_for_old_owner (FALSE);
}

static void
body_waits_for_old_owner_then_osd (void)
{
  waits_for_old_owner (TRUE);
}

static gboolean
provider_has (GtkCssProvider *provider, const char *text)
{
  char *css = gtk_css_provider_to_string (provider);
  gboolean found = strstr (css, text) != NULL;

  g_free (css);
  return found;
}

static void
body_style_reloads_on_new_colours_only (void)
{
  GtkWidget *box, *window;
  CcBackends *b;
  GtkCssProvider *provider;

  /* A reload restyles the whole panel. The appearance changes for many reasons; only a new accent reloads. A marker
   * rule loaded by hand stays until the style sheet is really loaded again. */
  start_bus (FALSE);
  window = make_control_center (&box);
  b = cc_control_center_backends (box);
  pump (300);
  provider = cc_style_provider ();
  g_assert_nonnull (provider);
  g_assert_true (gtk_css_provider_load_from_data (provider, ".caramos-cc-marker { opacity: 0.5; }", -1, NULL));
  g_signal_emit_by_name (b->appearance, "changed");
  pump (100);
  g_assert_true (provider_has (provider, "caramos-cc-marker"));

  /* Teal, #1a9aa0: the style sheet is loaded again, with the new colour. */
  cc_appearance_set_accent (b->appearance, "teal");
  g_assert_true (WAIT (provider_has (provider, "rgb(26,154,160)")));
  g_assert_false (provider_has (provider, "caramos-cc-marker"));

  gtk_widget_destroy (window);
  pump (200);
  stop_bus ();
}

typedef void (*Body) (void);

static void
in_subprocess (gconstpointer data)
{
  if (g_test_subprocess ())
    {
      ((Body) data) ();
      return;
    }
  g_test_trap_subprocess (NULL, 90 * G_USEC_PER_SEC, G_TEST_SUBPROCESS_INHERIT_STDERR);
  g_test_trap_assert_passed ();
}

static void
in_subprocess_with_pulse (gconstpointer data)
{
  if (!g_test_subprocess () && !have_pulse ())
    {
      g_test_skip ("pulseaudio is not installed");
      return;
    }
  in_subprocess (data);
}

static void
in_subprocess_with_xfconfd (gconstpointer data)
{
  char *xfconfd = find_xfconfd ();
  char *query = g_find_program_in_path ("xfconf-query");
  gboolean missing = xfconfd == NULL || query == NULL;

  g_free (xfconfd);
  g_free (query);
  if (missing && !g_test_subprocess ())
    {
      g_test_skip ("xfconfd or xfconf-query is not installed");
      return;
    }
  in_subprocess (data);
}

int
main (int argc, char **argv)
{
  g_setenv ("LC_ALL", "C", TRUE);
  g_setenv ("NO_AT_BRIDGE", "1", TRUE);
  g_setenv ("CARAMOS_CC_DATADIR", DATA_DIR, TRUE);
  g_setenv ("GIO_USE_VFS", "local", TRUE);
  if (g_getenv ("DISPLAY") == NULL || !gtk_init_check (&argc, &argv))
    {
      g_print ("no display: skipped\n");
      return 77;
    }
  g_test_init (&argc, &argv, NULL);
#if defined(CC_TEST_PLUGIN_XFCONF)
  g_test_add_data_func ("/plugin/clock-hidden-when-xfce-clock", body_clock_hidden_when_xfce_clock,
                        in_subprocess_with_xfconfd);
  g_test_add_data_func ("/plugin/status-settings", body_status_settings, in_subprocess_with_xfconfd);
  g_test_add_data_func ("/plugin/clock-settings", body_clock_settings, in_subprocess_with_xfconfd);
  g_test_add_data_func ("/plugin/clock-item", body_clock_item, in_subprocess_with_xfconfd);
  g_test_add_data_func ("/plugin/tiles-settings", body_tiles_settings, in_subprocess_with_xfconfd);
  g_test_add_data_func ("/plugin/today-item", body_today_item, in_subprocess_with_xfconfd);
#else
  g_test_add_data_func ("/plugin/construct-twice-frees-all", body_construct_twice_frees_all, in_subprocess);
  g_test_add_data_func ("/plugin/waits-for-old-owner", body_waits_for_old_owner, in_subprocess);
  g_test_add_data_func ("/plugin/waits-for-old-owner-then-osd", body_waits_for_old_owner_then_osd,
                        in_subprocess_with_pulse);
  g_test_add_data_func ("/plugin/style-reloads-on-new-colours-only", body_style_reloads_on_new_colours_only,
                        in_subprocess);
  g_test_add_data_func ("/plugin/osd-action-shows-osd", body_osd_action_shows_osd, in_subprocess_with_pulse);
  g_test_add_data_func ("/plugin/osd-without-sound-server", body_osd_without_sound_server, in_subprocess);
  g_test_add_data_func ("/plugin/toggle-action-opens-popup", body_toggle_action_opens_popup, in_subprocess);
  g_test_add_data_func ("/plugin/look-quick-settings", body_look_quick_settings, in_subprocess);
  g_test_add_data_func ("/plugin/right-click-like-left-click", body_right_click_like_left_click, in_subprocess);
  g_test_add_data_func ("/plugin/clock-opens-calendar", body_clock_opens_calendar, in_subprocess);
  g_test_add_data_func ("/plugin/indicator-checked-while-open", body_indicator_checked_while_open, in_subprocess);
  g_test_add_data_func ("/plugin/vertical-panel", body_vertical_panel, in_subprocess);
  g_test_add_data_func ("/plugin/bluetooth-off-offers-no-search", body_bluetooth_off_offers_no_search, in_subprocess);
  g_test_add_data_func ("/plugin/power-menu-fits-a-low-screen", body_power_menu_fits_a_low_screen,
                        in_subprocess);
  g_test_add_data_func ("/plugin/power-menu-keeps-its-place-on-a-low-screen",
                        body_power_menu_keeps_its_place_on_a_low_screen, in_subprocess);
  g_test_add_data_func ("/plugin/power-menu-tells-of-unsaved-work", body_power_menu_tells_of_unsaved_work,
                        in_subprocess);
  g_test_add_data_func ("/plugin/power-menu-asks-before-restart", body_power_menu_asks_before_restart,
                        in_subprocess);
  g_test_add_data_func ("/plugin/screenshot-runs-what-the-shortcut-runs", body_screenshot_runs_what_the_shortcut_runs,
                        in_subprocess);
#endif
  return g_test_run ();
}
