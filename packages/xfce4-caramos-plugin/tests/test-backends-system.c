/*
 * CaramOS Control Center for the Xfce panel: tests of the system bus backends (battery, power mode, Bluetooth,
 * session).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Each test runs in a subprocess with a private dbus-daemon as the SYSTEM bus (DBUS_SYSTEM_BUS_ADDRESS), started by
 * the test itself and not with GTestDBus: GTestDBus sets the session address only, and a daemon of our own on a
 * second connection also lets the test play the services (UPower, power-profiles-daemon, BlueZ, logind) from the test
 * process, through a connection of its own. The services are small objects exported with g_dbus_connection_register_
 * object; the code under test reaches them through the daemon as it would reach the real ones. No display is needed.
 */

#include <gio/gio.h>
#include <glib/gstdio.h>
#include <signal.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/wait.h>

#include "cc-bluetooth.h"
#include "cc-notifylog.h"
#include "cc-power.h"
#include "cc-session.h"
#include "cc-text.h"
#include "cc-util.h"

/* ---- environment ---- */

static char *tmp_root;
static char *bus_address;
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
          char *child = g_build_filename (path, name, NULL);

          remove_tree (child);
          g_free (child);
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

/* A private bus that the code under test finds as the system bus. */
static void
start_bus (void)
{
  GError *error = NULL;
  char *socket, *conf, *config_arg, *text;
  char *argv[] = { (char *) "dbus-daemon", (char *) "--nofork", (char *) "--print-address=1", NULL, NULL };
  int out_fd;
  GIOChannel *channel;

  tmp_root = g_dir_make_tmp ("cc-system-XXXXXX", &error);
  g_assert_no_error (error);
  g_setenv ("HOME", tmp_root, TRUE);
  socket = g_build_filename (tmp_root, "bus", NULL);
  conf = g_build_filename (tmp_root, "bus.conf", NULL);
  /* A session-type daemon: the system type wants the messagebus user. No service folder: nothing is activated. */
  text = g_strdup_printf ("<busconfig><type>session</type><listen>unix:path=%s</listen><auth>EXTERNAL</auth>"
                          "<policy context=\"default\"><allow send_destination=\"*\" eavesdrop=\"true\"/>"
                          "<allow eavesdrop=\"true\"/><allow own=\"*\"/></policy></busconfig>",
                          socket);
  g_file_set_contents (conf, text, -1, &error);
  g_assert_no_error (error);
  g_free (text);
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
  g_setenv ("DBUS_SYSTEM_BUS_ADDRESS", bus_address, TRUE);
  g_unsetenv ("DBUS_SESSION_BUS_ADDRESS");
  g_free (config_arg);
  g_free (conf);
  g_free (socket);
}

static void
stop_bus (void)
{
  kill (bus_pid, SIGTERM);
  waitpid (bus_pid, NULL, 0);
  g_spawn_close_pid (bus_pid);
  remove_tree (tmp_root);
  g_clear_pointer (&tmp_root, g_free);
}

/* Runs the main loop until EXPR holds (FALSE after 8 s). */
#define WAIT(expr) \
  ({ \
    gint64 end_ = g_get_monotonic_time () + 30 * G_USEC_PER_SEC; \
    while (!(expr) && g_get_monotonic_time () < end_) \
      { \
        g_main_context_iteration (NULL, FALSE); \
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

static void
count_changes (gpointer instance, int *counter)
{
  (*counter)++;
}

/* ---- fake services ---- */

typedef struct _Fake Fake;
struct _Fake
{
  GDBusConnection *conn;
  char *path;
  char *iface;
  GHashTable *props; /* name -> GVariant */
  GPtrArray *calls;  /* the methods called, in order; "Set:Name" for a property written */
  /* The answer of a method (a tuple, or NULL for none); NULL with ERROR set to fail. */
  GVariant *(*on_call) (Fake *fake, const char *method, GError **error);
  /* NULL to accept a write of NAME, else the message to fail with. */
  const char *(*on_set) (Fake *fake, const char *name, GVariant *value);
};

static void
fake_changed (Fake *fake, const char *name, GVariant *value)
{
  static const char *const none[] = { NULL };
  GVariantBuilder builder;

  g_variant_builder_init (&builder, G_VARIANT_TYPE ("a{sv}"));
  g_variant_builder_add (&builder, "{sv}", name, value);
  g_dbus_connection_emit_signal (fake->conn, NULL, fake->path, "org.freedesktop.DBus.Properties",
                                 "PropertiesChanged", g_variant_new ("(sa{sv}^as)", fake->iface, &builder, none),
                                 NULL);
}

/* Sets a property and tells the clients. The table takes VALUE's floating reference, or a new one of its own. */
static void
fake_set (Fake *fake, const char *name, GVariant *value)
{
  g_variant_ref_sink (value);
  g_hash_table_insert (fake->props, g_strdup (name), value);
  fake_changed (fake, name, value);
}

static void
fake_method_call (GDBusConnection *conn, const char *sender, const char *path, const char *iface,
                  const char *method, GVariant *parameters, GDBusMethodInvocation *invocation, gpointer data)
{
  Fake *fake = data;
  GError *error = NULL;
  GVariant *result = NULL;

  g_ptr_array_add (fake->calls, g_strdup (method));
  if (fake->on_call != NULL)
    result = fake->on_call (fake, method, &error);
  if (error != NULL)
    {
      g_dbus_method_invocation_return_gerror (invocation, error);
      g_error_free (error);
    }
  else
    g_dbus_method_invocation_return_value (invocation, result);
}

static GVariant *
fake_get_property (GDBusConnection *conn, const char *sender, const char *path, const char *iface,
                   const char *name, GError **error, gpointer data)
{
  Fake *fake = data;
  GVariant *value = g_hash_table_lookup (fake->props, name);

  if (value == NULL)
    {
      g_set_error (error, G_IO_ERROR, G_IO_ERROR_FAILED, "no property %s", name);
      return NULL;
    }
  return g_variant_ref (value);
}

static gboolean
fake_set_property (GDBusConnection *conn, const char *sender, const char *path, const char *iface,
                   const char *name, GVariant *value, GError **error, gpointer data)
{
  Fake *fake = data;
  const char *message = fake->on_set != NULL ? fake->on_set (fake, name, value) : NULL;

  g_ptr_array_add (fake->calls, g_strdup_printf ("Set:%s", name));
  if (message != NULL)
    {
      g_set_error_literal (error, G_IO_ERROR, G_IO_ERROR_FAILED, message);
      return FALSE;
    }
  fake_set (fake, name, value);
  return TRUE;
}

static const GDBusInterfaceVTable fake_vtable = { fake_method_call, fake_get_property, fake_set_property, { 0 } };

static void
own_name (GDBusConnection *conn, const char *name)
{
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_sync (conn, "org.freedesktop.DBus", "/org/freedesktop/DBus",
                                                 "org.freedesktop.DBus", "RequestName",
                                                 g_variant_new ("(su)", name, 0), G_VARIANT_TYPE ("(u)"),
                                                 G_DBUS_CALL_FLAGS_NONE, -1, NULL, &error);

  g_assert_no_error (error);
  g_variant_unref (reply);
}

/* A connection to the private bus that owns NAME (NULL: none). */
static GDBusConnection *
fake_connection (const char *name)
{
  GError *error = NULL;
  GDBusConnection *conn = g_dbus_connection_new_for_address_sync (
      bus_address, G_DBUS_CONNECTION_FLAGS_AUTHENTICATION_CLIENT | G_DBUS_CONNECTION_FLAGS_MESSAGE_BUS_CONNECTION,
      NULL, NULL, &error);

  g_assert_no_error (error);
  if (name != NULL)
    own_name (conn, name);
  return conn;
}

static GPtrArray *all_fakes;

/* Exports an object. XML holds one interface (its name is IFACE). */
static Fake *
fake_new (GDBusConnection *conn, const char *path, const char *iface, const char *xml)
{
  GError *error = NULL;
  GDBusNodeInfo *node = g_dbus_node_info_new_for_xml (xml, &error);
  Fake *fake = g_new0 (Fake, 1);

  g_assert_no_error (error);
  fake->conn = conn;
  fake->path = g_strdup (path);
  fake->iface = g_strdup (iface);
  fake->props = g_hash_table_new_full (g_str_hash, g_str_equal, g_free, (GDestroyNotify) g_variant_unref);
  fake->calls = g_ptr_array_new_with_free_func (g_free);
  g_dbus_connection_register_object (conn, path, node->interfaces[0], &fake_vtable, fake, NULL, &error);
  g_assert_no_error (error);
  g_dbus_node_info_unref (node);
  /* The connection keeps a pointer to it; this one keeps it reachable for the leak check. */
  if (all_fakes == NULL)
    all_fakes = g_ptr_array_new ();
  g_ptr_array_add (all_fakes, fake);
  return fake;
}

static void
fake_prop (Fake *fake, const char *name, GVariant *value)
{
  g_hash_table_insert (fake->props, g_strdup (name), g_variant_ref_sink (value));
}

static guint
calls_named (Fake *fake, const char *method)
{
  guint count = 0;

  for (guint i = 0; i < fake->calls->len; i++)
    if (g_strcmp0 (g_ptr_array_index (fake->calls, i), method) == 0)
      count++;
  return count;
}

/* ---- fake UPower ---- */

#define UPOWER_PATH "/org/freedesktop/UPower/devices/DisplayDevice"

static Fake *
start_upower (GDBusConnection *conn)
{
  Fake *fake = fake_new (conn, UPOWER_PATH, "org.freedesktop.UPower.Device",
                         "<node><interface name='org.freedesktop.UPower.Device'>"
                         "<property name='Type' type='u' access='read'/>"
                         "<property name='State' type='u' access='read'/>"
                         "<property name='IsPresent' type='b' access='read'/>"
                         "<property name='Percentage' type='d' access='read'/>"
                         "<property name='TimeToFull' type='x' access='read'/>"
                         "<property name='TimeToEmpty' type='x' access='read'/>"
                         "<property name='IconName' type='s' access='read'/></interface></node>");

  /* A laptop battery at 42 %, discharging, 3900 s (1 h 5 min) to empty. */
  fake_prop (fake, "Type", g_variant_new_uint32 (2));
  fake_prop (fake, "State", g_variant_new_uint32 (2));
  fake_prop (fake, "IsPresent", g_variant_new_boolean (TRUE));
  fake_prop (fake, "Percentage", g_variant_new_double (42.0));
  fake_prop (fake, "TimeToFull", g_variant_new_int64 (0));
  fake_prop (fake, "TimeToEmpty", g_variant_new_int64 (3900));
  fake_prop (fake, "IconName", g_variant_new_string ("battery-good-symbolic"));
  return fake;
}

/* The same device, but every property has a type UPower never uses. */
static Fake *
start_upower_wrong_types (GDBusConnection *conn)
{
  Fake *fake = fake_new (conn, UPOWER_PATH, "org.freedesktop.UPower.Device",
                         "<node><interface name='org.freedesktop.UPower.Device'>"
                         "<property name='Type' type='s' access='read'/>"
                         "<property name='State' type='s' access='read'/>"
                         "<property name='IsPresent' type='s' access='read'/>"
                         "<property name='Percentage' type='s' access='read'/>"
                         "<property name='TimeToFull' type='s' access='read'/>"
                         "<property name='TimeToEmpty' type='s' access='read'/>"
                         "<property name='IconName' type='i' access='read'/></interface></node>");

  fake_prop (fake, "Type", g_variant_new_string ("battery"));
  fake_prop (fake, "State", g_variant_new_string ("charging"));
  fake_prop (fake, "IsPresent", g_variant_new_string ("yes"));
  fake_prop (fake, "Percentage", g_variant_new_string ("42"));
  fake_prop (fake, "TimeToFull", g_variant_new_string ("0"));
  fake_prop (fake, "TimeToEmpty", g_variant_new_string ("3900"));
  fake_prop (fake, "IconName", g_variant_new_int32 (7));
  return fake;
}

static char *
battery_text_of (CcBatteryBackend *backend)
{
  return cc_battery_text (cc_battery_backend_battery (backend));
}

static gboolean
battery_text_is (CcBatteryBackend *backend, const char *expected)
{
  char *text = battery_text_of (backend);
  gboolean same = g_strcmp0 (text, expected) == 0;

  g_free (text);
  return same;
}

static void
body_battery (void)
{
  GDBusConnection *conn;
  Fake *upower;
  CcBatteryBackend *backend;
  const CcBattery *battery;
  int changes = 0;

  start_bus ();
  conn = fake_connection ("org.freedesktop.UPower");
  upower = start_upower (conn);
  backend = cc_battery_backend_new ();
  g_signal_connect (backend, "changed", G_CALLBACK (count_changes), &changes);

  g_assert_false (cc_battery_backend_battery (backend)->present);
  g_assert_true (WAIT (cc_battery_backend_available (backend)));
  battery = cc_battery_backend_battery (backend);
  g_assert_true (battery->present);
  g_assert_false (battery->charging);
  g_assert_false (battery->ups);
  g_assert_cmpfloat (battery->percentage, ==, 42.0);
  g_assert_cmpint (battery->seconds, ==, 3900);
  g_assert_cmpstr (battery->icon, ==, "battery-good-symbolic");
  /* The Python battery_text of Battery(percentage=42, seconds=3900) is "42% · 1h 5m". */
  g_assert_true (battery_text_is (backend, "42% \xc2\xb7 1h 5m"));
  g_assert_cmpint (changes, >, 0);

  /* Charging: the estimate is the time to full. */
  fake_set (upower, "TimeToFull", g_variant_new_int64 (7200));
  fake_set (upower, "Percentage", g_variant_new_double (50.0));
  fake_set (upower, "State", g_variant_new_uint32 (1));
  g_assert_true (WAIT (battery_text_is (backend, "50% \xc2\xb7 2h 0m")));
  g_assert_true (cc_battery_backend_battery (backend)->charging);

  /* Pending charge counts as charging, pending discharge does not. */
  fake_set (upower, "State", g_variant_new_uint32 (5));
  g_assert_true (WAIT (cc_battery_backend_battery (backend)->charging));
  fake_set (upower, "State", g_variant_new_uint32 (6));
  g_assert_true (WAIT (!cc_battery_backend_battery (backend)->charging));

  /* A UPS is a battery too; a device that is not present is not. */
  fake_set (upower, "Type", g_variant_new_uint32 (3));
  g_assert_true (WAIT (cc_battery_backend_battery (backend)->ups));
  g_assert_true (cc_battery_backend_battery (backend)->present);
  fake_set (upower, "Type", g_variant_new_uint32 (1)); /* a line power device */
  g_assert_true (WAIT (!cc_battery_backend_battery (backend)->present));
  fake_set (upower, "Type", g_variant_new_uint32 (2));
  fake_set (upower, "IsPresent", g_variant_new_boolean (FALSE));
  g_assert_true (WAIT (!cc_battery_backend_battery (backend)->present && !cc_battery_backend_battery (backend)->ups));
  fake_set (upower, "IsPresent", g_variant_new_boolean (TRUE));
  g_assert_true (WAIT (cc_battery_backend_battery (backend)->present));
  /* Rounds to a whole percent. */
  fake_set (upower, "Percentage", g_variant_new_double (80.6));
  g_assert_true (WAIT (cc_battery_backend_battery (backend)->percentage > 80.5));
  g_assert_true (battery_text_is (backend, "81% \xc2\xb7 1h 5m"));

  /* UPower leaves: not present any more. */
  g_dbus_connection_close_sync (conn, NULL, NULL);
  g_assert_true (WAIT (!cc_battery_backend_battery (backend)->present));
  g_assert_false (cc_battery_backend_available (backend));

  g_object_unref (backend);
  g_object_unref (conn);
  stop_bus ();
}

/* ---- fake xfce4-notifyd log ---- */

static guint log_unread;

static void
log_signal (Fake *fake, const char *signal)
{
  g_dbus_connection_emit_signal (fake->conn, NULL, fake->path, fake->iface, signal,
                                 g_variant_new ("(s)", "id"), NULL);
}

/* xfce4-notifyd 0.9's answers: List gives LOG_UNREAD entries (only_unread), MarkAllRead reads them all. */
static GVariant *
log_call (Fake *fake, const char *method, GError **error)
{
  if (g_strcmp0 (method, "List") == 0)
    {
      GVariantBuilder builder;

      g_variant_builder_init (&builder, G_VARIANT_TYPE ("a(sxssssssa(ss)ib)"));
      for (guint i = 0; i < log_unread; i++)
        {
          char *id = g_strdup_printf ("id-%u", i);

          g_variant_builder_add (&builder, "(sxssssss@a(ss)ib)", id, (gint64) i, "Asia/Ho_Chi_Minh", "app", "App",
                                 "", "Summary", "Body", g_variant_new_array (G_VARIANT_TYPE ("(ss)"), NULL, 0), -1,
                                 FALSE);
          g_free (id);
        }
      return g_variant_new ("(a(sxssssssa(ss)ib))", &builder);
    }
  if (g_strcmp0 (method, "MarkAllRead") == 0)
    {
      log_unread = 0;
      log_signal (fake, "RowChanged");
    }
  return NULL;
}

static void
body_notify_log (void)
{
  GDBusConnection *conn;
  Fake *daemon;
  CcNotifyLog *log;
  int changes = 0;

  start_bus ();
  /* xfce4-notifyd is on the session bus: here the same private bus. */
  g_setenv ("DBUS_SESSION_BUS_ADDRESS", bus_address, TRUE);
  log = cc_notify_log_new ();
  g_signal_connect (log, "changed", G_CALLBACK (count_changes), &changes);

  /* The daemon has three unread; idle, the object does not ask. */
  log_unread = 3;
  conn = fake_connection (NULL);
  daemon = fake_new (conn, CC_NOTIFY_LOG_PATH, CC_NOTIFY_LOG_INTERFACE,
                     "<node><interface name='org.xfce.Notifyd.Log'>"
                     "<method name='List'><arg name='start_after_id' type='s' direction='in'/>"
                     "<arg name='count' type='u' direction='in'/><arg name='only_unread' type='b' direction='in'/>"
                     "<arg name='entries' type='a(sxssssssa(ss)ib)' direction='out'/></method>"
                     "<method name='MarkAllRead'/><signal name='RowAdded'><arg type='s'/></signal>"
                     "<signal name='RowChanged'><arg type='s'/></signal></interface></node>");
  daemon->on_call = log_call;
  own_name (conn, CC_NOTIFY_LOG_NAME);
  g_assert_false (cc_notify_log_active (log));
  pump (200);
  g_assert_cmpuint (cc_notify_log_unread (log), ==, 0);
  g_assert_cmpuint (daemon->calls->len, ==, 0);

  /* Active: it counts, and follows each new entry. */
  cc_notify_log_set_active (log, TRUE);
  g_assert_true (WAIT (cc_notify_log_unread (log) == 3));
  g_assert_cmpint (changes, ==, 1);
  log_unread = 4;
  log_signal (daemon, "RowAdded");
  g_assert_true (WAIT (cc_notify_log_unread (log) == 4));

  /* Read all: the daemon says so, the count follows. */
  cc_notify_log_mark_all_read (log);
  g_assert_true (WAIT (cc_notify_log_unread (log) == 0));
  g_assert_cmpuint (calls_named (daemon, "MarkAllRead"), ==, 1);

  /* Stopped: 0 and no more calls. */
  log_unread = 2;
  log_signal (daemon, "RowAdded");
  g_assert_true (WAIT (cc_notify_log_unread (log) == 2));
  cc_notify_log_set_active (log, FALSE);
  g_assert_cmpuint (cc_notify_log_unread (log), ==, 0);
  {
    guint lists = calls_named (daemon, "List");

    log_signal (daemon, "RowAdded");
    pump (200);
    g_assert_cmpuint (calls_named (daemon, "List"), ==, lists);
  }

  /* The daemon leaves: nothing unread. */
  cc_notify_log_set_active (log, TRUE);
  g_assert_true (WAIT (cc_notify_log_unread (log) == 2));
  g_dbus_connection_close_sync (conn, NULL, NULL);
  g_assert_true (WAIT (cc_notify_log_unread (log) == 0));

  g_object_unref (log);
  g_object_unref (conn);
  stop_bus ();
}

/* A device that sends wrong types must not crash the panel or log a critical (they are fatal here): it reads as no
 * battery, with the defaults. */
static void
body_battery_wrong_types (void)
{
  GDBusConnection *conn;
  CcBatteryBackend *backend;
  const CcBattery *battery;

  start_bus ();
  conn = fake_connection ("org.freedesktop.UPower");
  start_upower_wrong_types (conn);
  backend = cc_battery_backend_new ();

  g_assert_true (WAIT (cc_battery_backend_available (backend)));
  battery = cc_battery_backend_battery (backend);
  g_assert_false (battery->present);
  g_assert_false (battery->charging);
  g_assert_false (battery->ups);
  g_assert_cmpfloat (battery->percentage, ==, 0.0);
  g_assert_cmpint (battery->seconds, ==, 0);
  g_assert_nonnull (battery->icon);
  g_assert_cmpstr (battery->icon, !=, "");

  g_object_unref (backend);
  g_object_unref (conn);
  stop_bus ();
}

/* ---- fake power-profiles-daemon ---- */

static const char *ppd_name, *ppd_path, *ppd_iface;
static gboolean ppd_refuse_performance;

static const char *
ppd_on_set (Fake *fake, const char *name, GVariant *value)
{
  if (ppd_refuse_performance && g_strcmp0 (g_variant_get_string (value, NULL), "performance") == 0)
    return "Not allowed";
  return NULL;
}

static Fake *
start_ppd (GDBusConnection *conn)
{
  char *xml = g_strdup_printf ("<node><interface name='%s'>"
                               "<property name='ActiveProfile' type='s' access='readwrite'/>"
                               "<property name='PerformanceDegraded' type='s' access='read'/>"
                               "<property name='Profiles' type='aa{sv}' access='read'/></interface></node>",
                               ppd_iface);
  Fake *fake = fake_new (conn, ppd_path, ppd_iface, xml);
  GVariantBuilder list, entry;
  const char *names[] = { "power-saver", "turbo", "performance", "balanced" };

  g_free (xml);
  g_variant_builder_init (&list, G_VARIANT_TYPE ("aa{sv}"));
  for (guint i = 0; i < G_N_ELEMENTS (names); i++)
    {
      g_variant_builder_init (&entry, G_VARIANT_TYPE ("a{sv}"));
      g_variant_builder_add (&entry, "{sv}", "Profile", g_variant_new_string (names[i]));
      g_variant_builder_add (&entry, "{sv}", "Driver", g_variant_new_string ("test"));
      g_variant_builder_add_value (&list, g_variant_builder_end (&entry));
    }
  fake_prop (fake, "Profiles", g_variant_builder_end (&list));
  fake_prop (fake, "ActiveProfile", g_variant_new_string ("balanced"));
  fake_prop (fake, "PerformanceDegraded", g_variant_new_string ("lap-detected"));
  fake->on_set = ppd_on_set;
  return fake;
}

static gboolean
profiles_active_is (CcProfilesBackend *backend, const char *active)
{
  const CcProfilesState *state = cc_profiles_backend_state (backend);

  return g_strcmp0 (state->active, active) == 0 && state->pending[0] == '\0';
}

static void
body_profiles (void)
{
  GDBusConnection *conn;
  Fake *ppd;
  CcProfilesBackend *backend;
  const CcProfilesState *state;
  int changes = 0;
  gint64 failed_at;

  start_bus ();
  conn = fake_connection (ppd_name);
  ppd = start_ppd (conn);
  backend = cc_profiles_backend_new ();
  g_signal_connect (backend, "changed", G_CALLBACK (count_changes), &changes);
  state = cc_profiles_backend_state (backend);
  g_assert_true (state->loading);
  g_assert_false (state->available);

  g_assert_true (WAIT (cc_profiles_backend_state (backend)->available));
  state = cc_profiles_backend_state (backend);
  g_assert_false (state->loading);
  g_assert_cmpstr (state->active, ==, "balanced");
  g_assert_cmpstr (state->degraded, ==, "lap-detected");
  g_assert_cmpstr (state->pending, ==, "");
  g_assert_false (state->error);
  /* In the fixed order, and "turbo" is not one of ours. */
  g_assert_cmpuint (g_strv_length (state->profiles), ==, 3);
  g_assert_cmpstr (state->profiles[0], ==, "performance");
  g_assert_cmpstr (state->profiles[1], ==, "balanced");
  g_assert_cmpstr (state->profiles[2], ==, "power-saver");

  /* The change is pending at once, and the daemon's answer settles it. */
  changes = 0;
  cc_profiles_backend_set_profile (backend, "power-saver");
  g_assert_cmpint (changes, ==, 1);
  g_assert_cmpstr (cc_profiles_backend_state (backend)->pending, ==, "power-saver");
  g_assert_true (WAIT (profiles_active_is (backend, "power-saver")));
  g_assert_false (cc_profiles_backend_state (backend)->error);
  g_assert_cmpuint (calls_named (ppd, "Set:ActiveProfile"), ==, 1);

  /* The active profile again: nothing is asked. */
  changes = 0;
  cc_profiles_backend_set_profile (backend, "power-saver");
  pump (150);
  g_assert_cmpint (changes, ==, 0);
  g_assert_cmpuint (calls_named (ppd, "Set:ActiveProfile"), ==, 1);

  /* Somebody else changes it. */
  fake_set (ppd, "ActiveProfile", g_variant_new_string ("balanced"));
  g_assert_true (WAIT (profiles_active_is (backend, "balanced")));

  /* A refusal shows for ERROR_SECONDS and the profile stays. */
  ppd_refuse_performance = TRUE;
  cc_profiles_backend_set_profile (backend, "performance");
  g_assert_true (WAIT (cc_profiles_backend_state (backend)->error));
  failed_at = g_get_monotonic_time ();
  g_assert_cmpstr (cc_profiles_backend_state (backend)->pending, ==, "");
  g_assert_cmpstr (cc_profiles_backend_state (backend)->active, ==, "balanced");
  g_assert_true (WAIT (!cc_profiles_backend_state (backend)->error));
  g_assert_cmpint (g_get_monotonic_time () - failed_at, >=, (CC_PROFILES_ERROR_SECONDS - 1) * G_USEC_PER_SEC);
  g_assert_cmpint (g_get_monotonic_time () - failed_at, <, (CC_PROFILES_ERROR_SECONDS + 20) * G_USEC_PER_SEC);

  /* The daemon leaves: the profiles are gone with it. */
  g_dbus_connection_close_sync (conn, NULL, NULL);
  g_assert_true (WAIT (!cc_profiles_backend_state (backend)->available));

  g_object_unref (backend);
  g_object_unref (conn);
  stop_bus ();
}

static void
body_profiles_freedesktop (void)
{
  ppd_name = ppd_iface = "org.freedesktop.UPower.PowerProfiles";
  ppd_path = "/org/freedesktop/UPower/PowerProfiles";
  body_profiles ();
}

static void
body_profiles_hadess (void)
{
  ppd_name = ppd_iface = "net.hadess.PowerProfiles";
  ppd_path = "/net/hadess/PowerProfiles";
  body_profiles ();
}

/* ---- fake logind ---- */

static const char *logind_fail_from;

static GVariant *
logind_on_call (Fake *fake, const char *method, GError **error)
{
  if (logind_fail_from != NULL && g_strcmp0 (method, logind_fail_from) == 0)
    {
      g_set_error_literal (error, G_IO_ERROR, G_IO_ERROR_FAILED, "no");
      return NULL;
    }
  if (g_strcmp0 (method, "CanSuspend") == 0)
    return g_variant_new ("(s)", "yes");
  if (g_strcmp0 (method, "CanHibernate") == 0)
    return g_variant_new ("(s)", "na");
  if (g_strcmp0 (method, "CanReboot") == 0)
    return g_variant_new ("(s)", "challenge");
  return g_variant_new ("(s)", "no"); /* CanPowerOff */
}

static void
start_logind (GDBusConnection *conn)
{
  Fake *fake = fake_new (conn, "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
                         "<node><interface name='org.freedesktop.login1.Manager'>"
                         "<method name='CanSuspend'><arg type='s' direction='out'/></method>"
                         "<method name='CanHibernate'><arg type='s' direction='out'/></method>"
                         "<method name='CanReboot'><arg type='s' direction='out'/></method>"
                         "<method name='CanPowerOff'><arg type='s' direction='out'/></method>"
                         "</interface></node>");

  fake->on_call = logind_on_call;
}

typedef struct
{
  int calls;
  CcSessionState state;
} SessionAnswer;

static void
session_answer (const CcSessionState *state, gpointer user_data)
{
  SessionAnswer *answer = user_data;

  answer->calls++;
  answer->state = *state;
}

/* A folder on PATH with the Xfce session programs (empty files that can run), or with none. */
static void
set_path (gboolean with_programs)
{
  char *dir = g_build_filename (tmp_root, with_programs ? "bin" : "empty", NULL);
  const char *programs[] = { "xfce4-session-logout", "dm-tool" };

  g_assert_cmpint (g_mkdir_with_parents (dir, 0700), ==, 0);
  for (guint i = 0; with_programs && i < G_N_ELEMENTS (programs); i++)
    {
      char *file = g_build_filename (dir, programs[i], NULL);

      g_file_set_contents (file, "#!/bin/sh\n", -1, NULL);
      g_assert_cmpint (g_chmod (file, 0700), ==, 0);
      g_free (file);
    }
  g_setenv ("PATH", dir, TRUE);
  g_free (dir);
}

static void
body_session_state (void)
{
  GDBusConnection *conn;
  SessionAnswer answer = { 0 };

  start_bus ();
  conn = fake_connection ("org.freedesktop.login1");
  start_logind (conn);
  set_path (TRUE);

  cc_session_read_state_async (NULL, session_answer, &answer);
  g_assert_cmpint (answer.calls, ==, 0); /* never before the function returns */
  g_assert_true (WAIT (answer.calls > 0));
  g_assert_true (answer.state.available);
  g_assert_true (answer.state.can_switch_user);
  g_assert_true (answer.state.can_suspend);   /* yes */
  g_assert_false (answer.state.can_hibernate); /* na */
  g_assert_true (answer.state.can_restart);   /* challenge */
  g_assert_false (answer.state.can_shutdown); /* no */
  g_assert_true (answer.state.can_logout);

  /* logind stops answering at CanHibernate: what was read stays, the rest keeps its defaults (yes). */
  logind_fail_from = "CanHibernate";
  memset (&answer, 0, sizeof answer);
  cc_session_read_state_async (NULL, session_answer, &answer);
  g_assert_true (WAIT (answer.calls > 0));
  g_assert_true (answer.state.can_suspend);
  g_assert_false (answer.state.can_hibernate);
  g_assert_true (answer.state.can_restart);
  g_assert_true (answer.state.can_shutdown);

  /* Without the Xfce programs. */
  set_path (FALSE);
  memset (&answer, 0, sizeof answer);
  cc_session_read_state_async (NULL, session_answer, &answer);
  g_assert_true (WAIT (answer.calls > 0));
  g_assert_false (answer.state.available);
  g_assert_false (answer.state.can_switch_user);

  g_object_unref (conn);
  stop_bus ();
}

static const char *ran;

static gboolean
record_spawn (const char *const *argv)
{
  g_free ((char *) ran);
  ran = g_strjoinv (" ", (char **) argv);
  return TRUE;
}

static void
test_session_run (void)
{
  const struct
  {
    const char *action, *command;
    gboolean confirm;
  } rows[] = {
    { "suspend", "xfce4-session-logout --suspend", FALSE },
    { "hibernate", "xfce4-session-logout --hibernate", FALSE },
    { "restart", "xfce4-session-logout --reboot", TRUE },
    { "shutdown", "xfce4-session-logout --halt", TRUE },
    { "logout", "xfce4-session-logout --logout", TRUE },
    { "switchUser", "dm-tool switch-to-greeter", FALSE },
  };

  cc_spawn_set_hook (record_spawn);
  for (guint i = 0; i < G_N_ELEMENTS (rows); i++)
    {
      g_assert_true (cc_session_run (rows[i].action));
      g_assert_cmpstr (ran, ==, rows[i].command);
      g_assert_cmpint (cc_session_needs_confirm (rows[i].action), ==, rows[i].confirm);
    }
  g_free ((char *) ran);
  ran = NULL;
  g_assert_false (cc_session_run ("nonsense"));
  g_assert_false (cc_session_run (NULL));
  g_assert_null (ran);
  g_assert_false (cc_session_needs_confirm ("nonsense"));
  g_assert_false (cc_session_needs_confirm (NULL));
  cc_spawn_set_hook (NULL);
}

/* ---- fake BlueZ ---- */

static GPtrArray *bluez_fakes;
static GDBusConnection *bluez_conn;
static Fake *adapter;

static GVariantBuilder *
props_dict_of (const char *path, const char *iface)
{
  GVariantBuilder *dict = g_variant_builder_new (G_VARIANT_TYPE ("a{sv}"));
  GHashTableIter it;
  gpointer key, value;

  for (guint i = 0; i < bluez_fakes->len; i++)
    {
      Fake *fake = g_ptr_array_index (bluez_fakes, i);

      if (g_strcmp0 (fake->path, path) != 0 || g_strcmp0 (fake->iface, iface) != 0)
        continue;
      g_hash_table_iter_init (&it, fake->props);
      while (g_hash_table_iter_next (&it, &key, &value))
        g_variant_builder_add (dict, "{sv}", key, value);
    }
  return dict;
}

/* The interfaces of PATH as a{sa{sv}}. */
static GVariant *
interfaces_of (const char *path)
{
  GVariantBuilder ifaces;

  g_variant_builder_init (&ifaces, G_VARIANT_TYPE ("a{sa{sv}}"));
  for (guint i = 0; i < bluez_fakes->len; i++)
    {
      Fake *fake = g_ptr_array_index (bluez_fakes, i);
      GVariantBuilder *dict;

      if (g_strcmp0 (fake->path, path) != 0)
        continue;
      dict = props_dict_of (path, fake->iface);
      g_variant_builder_add (&ifaces, "{sa{sv}}", fake->iface, dict);
      g_variant_builder_unref (dict);
    }
  return g_variant_builder_end (&ifaces);
}

static void
manager_method_call (GDBusConnection *conn, const char *sender, const char *path, const char *iface,
                     const char *method, GVariant *parameters, GDBusMethodInvocation *invocation, gpointer data)
{
  GVariantBuilder objects;
  GPtrArray *seen = g_ptr_array_new ();

  g_variant_builder_init (&objects, G_VARIANT_TYPE ("a{oa{sa{sv}}}"));
  for (guint i = 0; i < bluez_fakes->len; i++)
    {
      Fake *fake = g_ptr_array_index (bluez_fakes, i);
      gboolean known = FALSE;

      for (guint k = 0; k < seen->len; k++)
        known |= g_strcmp0 (g_ptr_array_index (seen, k), fake->path) == 0;
      if (known)
        continue;
      g_ptr_array_add (seen, fake->path);
      g_variant_builder_add (&objects, "{o@a{sa{sv}}}", fake->path, interfaces_of (fake->path));
    }
  g_ptr_array_free (seen, TRUE);
  g_dbus_method_invocation_return_value (invocation, g_variant_new ("(a{oa{sa{sv}}})", &objects));
}

static const GDBusInterfaceVTable manager_vtable = { manager_method_call, NULL, NULL, { 0 } };

static const char *
adapter_on_set (Fake *fake, const char *name, GVariant *value)
{
  return NULL;
}

static GVariant *
adapter_on_call (Fake *fake, const char *method, GError **error)
{
  fake_set (fake, "Discovering", g_variant_new_boolean (g_strcmp0 (method, "StartDiscovery") == 0));
  return NULL;
}

static GVariant *
device_on_call (Fake *fake, const char *method, GError **error)
{
  fake_set (fake, "Connected", g_variant_new_boolean (g_strcmp0 (method, "Connect") == 0));
  return NULL;
}

static Fake *
bluez_add (const char *path, const char *iface, const char *xml)
{
  Fake *fake = fake_new (bluez_conn, path, iface, xml);

  g_ptr_array_add (bluez_fakes, fake);
  return fake;
}

#define DEVICE_XML "<node><interface name='org.bluez.Device1'>" \
  "<property name='Alias' type='s' access='read'/><property name='Name' type='s' access='read'/>" \
  "<property name='Connected' type='b' access='read'/><property name='Paired' type='b' access='read'/>" \
  "<method name='Connect'/><method name='Disconnect'/></interface></node>"

/* Adds a device (ALIAS and NAME may be NULL) and, with ANNOUNCE, tells the clients; the Battery1 interface when
 * BATTERY is not negative. */
static Fake *
bluez_device (const char *id, const char *alias, const char *name, gboolean connected, gboolean paired, int battery,
              gboolean announce)
{
  char *path = g_strdup_printf ("/org/bluez/hci0/dev_%s", id);
  Fake *device = bluez_add (path, "org.bluez.Device1", DEVICE_XML);

  if (alias != NULL)
    fake_prop (device, "Alias", g_variant_new_string (alias));
  if (name != NULL)
    fake_prop (device, "Name", g_variant_new_string (name));
  fake_prop (device, "Connected", g_variant_new_boolean (connected));
  fake_prop (device, "Paired", g_variant_new_boolean (paired));
  device->on_call = device_on_call;
  if (battery >= 0)
    {
      Fake *power = bluez_add (path, "org.bluez.Battery1",
                               "<node><interface name='org.bluez.Battery1'>"
                               "<property name='Percentage' type='y' access='read'/></interface></node>");

      fake_prop (power, "Percentage", g_variant_new_byte (battery));
    }
  if (announce)
    g_dbus_connection_emit_signal (bluez_conn, NULL, "/", "org.freedesktop.DBus.ObjectManager", "InterfacesAdded",
                                   g_variant_new ("(o@a{sa{sv}})", path, interfaces_of (path)), NULL);
  g_free (path);
  return device;
}

static Fake *
start_bluez (void)
{
  GError *error = NULL;
  GDBusNodeInfo *node = g_dbus_node_info_new_for_xml (
      "<node><interface name='org.freedesktop.DBus.ObjectManager'>"
      "<method name='GetManagedObjects'><arg type='a{oa{sa{sv}}}' direction='out'/></method>"
      "<signal name='InterfacesAdded'><arg type='o'/><arg type='a{sa{sv}}'/></signal>"
      "</interface></node>", &error);

  g_assert_no_error (error);
  bluez_fakes = g_ptr_array_new ();
  bluez_conn = fake_connection ("org.bluez");
  g_dbus_connection_register_object (bluez_conn, "/", node->interfaces[0], &manager_vtable, NULL, NULL, &error);
  g_assert_no_error (error);
  g_dbus_node_info_unref (node);
  adapter = bluez_add ("/org/bluez/hci0", "org.bluez.Adapter1",
                       "<node><interface name='org.bluez.Adapter1'>"
                       "<property name='Powered' type='b' access='readwrite'/>"
                       "<property name='Discovering' type='b' access='read'/>"
                       "<method name='StartDiscovery'/><method name='StopDiscovery'/></interface></node>");
  fake_prop (adapter, "Powered", g_variant_new_boolean (FALSE));
  fake_prop (adapter, "Discovering", g_variant_new_boolean (FALSE));
  adapter->on_set = adapter_on_set;
  adapter->on_call = adapter_on_call;
  bluez_device ("Z", NULL, "Zeta", FALSE, TRUE, -1, FALSE);
  bluez_device ("B", "alpha", "ignored", TRUE, TRUE, 80, FALSE);
  bluez_device ("C", NULL, "Stranger", FALSE, FALSE, -1, FALSE);
  bluez_device ("D", "", NULL, FALSE, TRUE, -1, FALSE); /* no name at all: left out */
  bluez_device ("F", "", "Fallback", FALSE, TRUE, -1, FALSE); /* the Name stands in for an empty Alias */
  return adapter;
}

static const CcBluetoothDevice *
device_at (CcBluetoothBackend *backend, guint index)
{
  const CcBluetoothState *state = cc_bluetooth_backend_state (backend);

  return index < state->devices->len ? g_ptr_array_index (state->devices, index) : NULL;
}

static gboolean
bluetooth_shows (CcBluetoothBackend *backend, guint count)
{
  return cc_bluetooth_backend_state (backend)->devices->len == count;
}

static gboolean
bluetooth_powered (CcBluetoothBackend *backend)
{
  return cc_bluetooth_backend_state (backend)->powered;
}

static gboolean
first_device_connected (CcBluetoothBackend *backend)
{
  return device_at (backend, 0) != NULL && device_at (backend, 0)->connected;
}

static void
body_bluetooth (void)
{
  CcBluetoothBackend *backend;
  const CcBluetoothState *state;
  Fake *added;
  CcBluetoothDevice toggled = { (char *) "/org/bluez/hci0/dev_B", (char *) "alpha", TRUE, TRUE, 80 };
  int changes = 0;

  start_bus ();
  start_bluez ();
  backend = cc_bluetooth_backend_new ();
  g_signal_connect (backend, "changed", G_CALLBACK (count_changes), &changes);
  g_assert_false (cc_bluetooth_backend_state (backend)->available);

  g_assert_true (WAIT (cc_bluetooth_backend_state (backend)->available));
  state = cc_bluetooth_backend_state (backend);
  g_assert_false (state->powered);
  g_assert_false (state->discovering);
  /* Connected first, then paired by name; the stranger and the nameless device stay out. */
  g_assert_cmpuint (state->devices->len, ==, 3);
  g_assert_cmpstr (device_at (backend, 0)->name, ==, "alpha");
  g_assert_true (device_at (backend, 0)->connected);
  g_assert_cmpint (device_at (backend, 0)->battery, ==, 80);
  g_assert_cmpstr (device_at (backend, 0)->path, ==, "/org/bluez/hci0/dev_B");
  g_assert_cmpstr (device_at (backend, 1)->name, ==, "Fallback");
  g_assert_cmpint (device_at (backend, 1)->battery, ==, -1);
  g_assert_cmpstr (device_at (backend, 2)->name, ==, "Zeta");
  g_assert_false (device_at (backend, 2)->connected);
  g_assert_true (device_at (backend, 2)->paired);

  /* Power on: BlueZ reports it, and the state follows after the change delay. */
  g_assert_true (cc_bluetooth_backend_set_powered (backend, TRUE));
  g_assert_true (WAIT (bluetooth_powered (backend)));
  g_assert_cmpuint (calls_named (adapter, "Set:Powered"), ==, 1);

  /* Searching shows the stranger too. */
  cc_bluetooth_backend_set_discovering (backend, TRUE);
  g_assert_true (WAIT (bluetooth_shows (backend, 4)));
  g_assert_true (cc_bluetooth_backend_state (backend)->discovering);
  g_assert_cmpstr (device_at (backend, 3)->name, ==, "Stranger");
  g_assert_cmpuint (calls_named (adapter, "StartDiscovery"), ==, 1);
  cc_bluetooth_backend_set_discovering (backend, FALSE);
  g_assert_true (WAIT (bluetooth_shows (backend, 3)));
  g_assert_cmpuint (calls_named (adapter, "StopDiscovery"), ==, 1);

  /* A connected device is disconnected, then connected again. */
  cc_bluetooth_backend_toggle_device (backend, &toggled);
  g_assert_true (WAIT (!first_device_connected (backend)));
  g_assert_cmpstr (device_at (backend, 0)->name, ==, "alpha"); /* paired, so first by name */
  toggled.connected = FALSE;
  cc_bluetooth_backend_toggle_device (backend, &toggled);
  g_assert_true (WAIT (first_device_connected (backend)));
  g_assert_cmpstr (device_at (backend, 0)->name, ==, "alpha");

  /* A device that appears later; a burst of changes makes one refresh, after the delay. */
  changes = 0;
  added = bluez_device ("N", "Newcomer", NULL, FALSE, TRUE, 55, TRUE);
  g_assert_true (WAIT (bluetooth_shows (backend, 4)));
  g_assert_cmpint (changes, ==, 1);
  g_assert_cmpint (device_at (backend, 2)->battery, ==, 55);
  fake_set (added, "Paired", g_variant_new_boolean (FALSE));
  g_assert_true (WAIT (bluetooth_shows (backend, 3)));

  /* BlueZ leaves. */
  g_dbus_connection_close_sync (bluez_conn, NULL, NULL);
  g_assert_true (WAIT (!cc_bluetooth_backend_state (backend)->available));
  g_assert_cmpuint (cc_bluetooth_backend_state (backend)->devices->len, ==, 0);
  g_assert_false (cc_bluetooth_backend_set_powered (backend, FALSE));
  cc_bluetooth_backend_set_discovering (backend, TRUE); /* nothing to ask */
  cc_bluetooth_backend_toggle_device (backend, &toggled);
  pump (100);

  g_object_unref (backend);
  g_object_unref (bluez_conn);
  stop_bus ();
}

/* ---- no services at all ---- */

static gboolean
profiles_loaded (CcProfilesBackend *backend)
{
  return !cc_profiles_backend_state (backend)->loading;
}

static void
body_no_services (void)
{
  CcBatteryBackend *battery;
  CcProfilesBackend *profiles;
  CcBluetoothBackend *bluetooth;
  const CcProfilesState *state;
  CcBluetoothDevice device = { (char *) "/org/bluez/hci0/dev_X", (char *) "x", FALSE, TRUE, -1 };
  SessionAnswer answer = { 0 };

  start_bus ();
  battery = cc_battery_backend_new ();
  profiles = cc_profiles_backend_new ();
  bluetooth = cc_bluetooth_backend_new ();
  cc_session_read_state_async (NULL, session_answer, &answer);

  g_assert_true (WAIT (profiles_loaded (profiles) && answer.calls > 0));
  pump (300);
  g_assert_false (cc_battery_backend_available (battery));
  g_assert_false (cc_battery_backend_battery (battery)->present);
  g_assert_cmpfloat (cc_battery_backend_battery (battery)->percentage, ==, 0.0);
  g_assert_cmpstr (cc_battery_backend_battery (battery)->icon, ==, "battery-full-symbolic");

  state = cc_profiles_backend_state (profiles);
  g_assert_false (state->available);
  g_assert_false (state->loading);
  g_assert_cmpstr (state->active, ==, "");
  g_assert_cmpuint (g_strv_length (state->profiles), ==, 0);
  cc_profiles_backend_set_profile (profiles, "performance"); /* nobody to ask */
  g_assert_cmpstr (cc_profiles_backend_state (profiles)->pending, ==, "");

  g_assert_false (cc_bluetooth_backend_state (bluetooth)->available);
  g_assert_cmpuint (cc_bluetooth_backend_state (bluetooth)->devices->len, ==, 0);
  g_assert_false (cc_bluetooth_backend_set_powered (bluetooth, TRUE));
  cc_bluetooth_backend_set_discovering (bluetooth, TRUE);
  cc_bluetooth_backend_toggle_device (bluetooth, &device);

  /* logind does not answer: the defaults. */
  g_assert_false (answer.state.can_suspend);
  g_assert_false (answer.state.can_hibernate);
  g_assert_true (answer.state.can_restart);
  g_assert_true (answer.state.can_shutdown);
  g_assert_true (answer.state.can_logout);
  pump (100);

  g_object_unref (battery);
  g_object_unref (profiles);
  g_object_unref (bluetooth);
  stop_bus ();
}

/* ---- disposed while a call is pending ---- */

static void
never_called (const CcSessionState *state, gpointer user_data)
{
  (*(int *) user_data)++;
}

static void
create_all (CcBatteryBackend **battery, CcProfilesBackend **profiles, CcBluetoothBackend **bluetooth)
{
  *battery = cc_battery_backend_new ();
  *profiles = cc_profiles_backend_new ();
  *bluetooth = cc_bluetooth_backend_new ();
}

static void
unref_all (CcBatteryBackend *battery, CcProfilesBackend *profiles, CcBluetoothBackend *bluetooth)
{
  g_object_unref (battery);
  g_object_unref (profiles);
  g_object_unref (bluetooth);
}

static void
body_dispose_pending (void)
{
  GDBusConnection *conn;
  CcBatteryBackend *battery;
  CcProfilesBackend *profiles;
  CcBluetoothBackend *bluetooth;
  GCancellable *cancellable = g_cancellable_new ();
  CcBluetoothDevice toggled = { (char *) "/org/bluez/hci0/dev_B", (char *) "alpha", TRUE, TRUE, 80 };
  Fake *ppd;
  int answers = 0;

  start_bus ();
  conn = fake_connection ("org.freedesktop.UPower");
  start_upower (conn);
  own_name (conn, "net.hadess.PowerProfiles");
  own_name (conn, "org.freedesktop.login1");
  ppd_iface = "net.hadess.PowerProfiles";
  ppd_path = "/net/hadess/PowerProfiles";
  ppd = start_ppd (conn);
  start_logind (conn);
  start_bluez ();
  g_assert_nonnull (ppd);

  /* 1. Every object, and the session read, disposed before its first answer. */
  create_all (&battery, &profiles, &bluetooth);
  cc_session_read_state_async (cancellable, never_called, &answers);
  unref_all (battery, profiles, bluetooth);
  g_cancellable_cancel (cancellable);
  pump (600);
  g_assert_cmpint (answers, ==, 0);

  /* 2. Calls in flight: a power mode, a Bluetooth action, a gathered change. */
  create_all (&battery, &profiles, &bluetooth);
  g_assert_true (WAIT (cc_profiles_backend_state (profiles)->available && cc_bluetooth_backend_state (bluetooth)->available));
  cc_profiles_backend_set_profile (profiles, "power-saver");
  g_assert_true (cc_bluetooth_backend_set_powered (bluetooth, TRUE));
  cc_bluetooth_backend_toggle_device (bluetooth, &toggled);
  fake_set (adapter, "Discovering", g_variant_new_boolean (TRUE));
  pump (30); /* the signal is in, the 250 ms delay is running */
  unref_all (battery, profiles, bluetooth);
  pump (600);

  /* 3. A refused change disposed while its error timer runs. */
  ppd_refuse_performance = TRUE;
  create_all (&battery, &profiles, &bluetooth);
  g_assert_true (WAIT (cc_profiles_backend_state (profiles)->available));
  cc_profiles_backend_set_profile (profiles, "performance");
  g_assert_true (WAIT (cc_profiles_backend_state (profiles)->error));
  unref_all (battery, profiles, bluetooth);
  pump (CC_PROFILES_ERROR_SECONDS * 1000 + 500);

  g_object_unref (cancellable);
  stop_bus ();
}

/* ---- the tests ---- */

typedef void (*Body) (void);

static void
in_subprocess (gconstpointer data)
{
  if (g_test_subprocess ())
    {
      ((Body) data) ();
      return;
    }
  g_test_trap_subprocess (NULL, 90 * G_USEC_PER_SEC, 0);
  g_test_trap_assert_passed ();
}

int
main (int argc, char **argv)
{
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/system/session-run", test_session_run);
  g_test_add_data_func ("/system/no-services", body_no_services, in_subprocess);
  g_test_add_data_func ("/system/battery", body_battery, in_subprocess);
  g_test_add_data_func ("/system/battery-wrong-types", body_battery_wrong_types, in_subprocess);
  g_test_add_data_func ("/system/notify-log", body_notify_log, in_subprocess);
  g_test_add_data_func ("/system/profiles-freedesktop", body_profiles_freedesktop, in_subprocess);
  g_test_add_data_func ("/system/profiles-hadess", body_profiles_hadess, in_subprocess);
  g_test_add_data_func ("/system/bluetooth", body_bluetooth, in_subprocess);
  g_test_add_data_func ("/system/session-state", body_session_state, in_subprocess);
  g_test_add_data_func ("/system/dispose-pending", body_dispose_pending, in_subprocess);
  return g_test_run ();
}
