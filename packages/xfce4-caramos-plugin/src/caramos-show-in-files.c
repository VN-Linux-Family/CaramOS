/*
 * CaramOS: "Show in folder" of the browsers and other programs opens Files on Xfce too.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Programs ask whoever has the name org.freedesktop.FileManager1 on the session bus. Xfce starts "Thunar --daemon" in
 * every session (it mounts USB sticks), and Thunar takes that name and gives it to nobody, so the person met Thunar
 * there and Files (Nemo) everywhere else. This program takes the name before Xfce starts (62caramos-xfce-defaults of
 * caramos-settings-xfce runs it) and hands each call on: to Files, or to Thunar where the person opens folders with
 * Thunar or Files does not start. Without this program Thunar has the name, as before.
 *
 * It ends with the session: the shell that starts it becomes the session (exec), and the kernel tells us its end.
 */

#include <signal.h>
#include <string.h>
#include <sys/prctl.h>
#include <unistd.h>

#include <gio/gio.h>
#include <gio/gdesktopappinfo.h>

#define NAME "org.freedesktop.FileManager1"
#define PATH "/org/freedesktop/FileManager1"
#define FILES "org.Nemo"             /* what Nemo offers at PATH it offers under this name too, which starts it */
#define THUNAR "org.xfce.FileManager"
#define TRY_AGAIN 100                /* ms: Nemo has its name a moment before it has the object */
#define TRIES 50

static const gchar XML[] =
  "<node><interface name='" NAME "'>"
  "<method name='ShowFolders'><arg type='as' name='URIs' direction='in'/>"
  "<arg type='s' name='StartupId' direction='in'/></method>"
  "<method name='ShowItems'><arg type='as' name='URIs' direction='in'/>"
  "<arg type='s' name='StartupId' direction='in'/></method>"
  "<method name='ShowItemProperties'><arg type='as' name='URIs' direction='in'/>"
  "<arg type='s' name='StartupId' direction='in'/></method>"
  "</interface></node>";

typedef struct
{
  GDBusMethodInvocation *call;
  const gchar *target;
  guint tries;
} Handed;

static void hand_on (Handed *h);

/* Thunar only for a person who opens folders with it. */
static const gchar *
file_manager (void)
{
  GAppInfo *app = g_app_info_get_default_for_type ("inode/directory", FALSE);
  const gchar *id = app != NULL ? g_app_info_get_id (app) : NULL;
  gboolean thunar = id != NULL && g_ascii_strncasecmp (id, "thunar", 6) == 0;

  g_clear_object (&app);
  return thunar ? THUNAR : FILES;
}

static gboolean
again (gpointer data)
{
  hand_on (data);
  return G_SOURCE_REMOVE;
}

/* Files is not installed, or it ended before it could answer. */
static gboolean
not_started (GError *error)
{
  gchar *name = g_dbus_error_get_remote_error (error);
  gboolean so = name != NULL && (g_str_has_suffix (name, ".Error.ServiceUnknown") || strstr (name, ".Error.Spawn.") != NULL);

  g_free (name);
  return so;
}

static void
handed (GObject *source, GAsyncResult *result, gpointer data)
{
  Handed *h = data;
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_finish (G_DBUS_CONNECTION (source), result, &error);

  if (reply != NULL)
    {
      g_dbus_method_invocation_return_value (h->call, NULL);
      g_variant_unref (reply);
      g_free (h);
      return;
    }
  if (h->tries < TRIES && (g_error_matches (error, G_DBUS_ERROR, G_DBUS_ERROR_UNKNOWN_METHOD)
                           || g_error_matches (error, G_DBUS_ERROR, G_DBUS_ERROR_UNKNOWN_OBJECT)))
    {
      h->tries++;
      g_timeout_add (TRY_AGAIN, again, h);
      g_error_free (error);
      return;
    }
  if (strcmp (h->target, FILES) == 0 && not_started (error))
    {
      h->target = THUNAR;
      hand_on (h);
      g_error_free (error);
      return;
    }
  g_dbus_method_invocation_take_error (h->call, error);
  g_free (h);
}

static void
hand_on (Handed *h)
{
  g_dbus_connection_call (g_dbus_method_invocation_get_connection (h->call), h->target, PATH, NAME,
                          g_dbus_method_invocation_get_method_name (h->call),
                          g_dbus_method_invocation_get_parameters (h->call), NULL, G_DBUS_CALL_FLAGS_NONE, -1, NULL,
                          handed, h);
}

static void
on_call (GDBusConnection *bus, const gchar *sender, const gchar *path, const gchar *interface, const gchar *method,
         GVariant *arguments, GDBusMethodInvocation *call, gpointer data)
{
  Handed *h = g_new0 (Handed, 1);

  h->call = call;
  h->target = file_manager ();
  hand_on (h);
}

static const GDBusInterfaceVTable CALLS = { .method_call = on_call };

static void
on_lost (GDBusConnection *bus, const gchar *name, gpointer loop)
{
  g_main_loop_quit (loop); /* somebody has it already, or the bus went away */
}

int
main (void)
{
  gchar *socket = g_build_filename (g_get_user_runtime_dir (), "bus", NULL);
  gboolean no_bus = g_getenv ("DBUS_SESSION_BUS_ADDRESS") == NULL && !g_file_test (socket, G_FILE_TEST_EXISTS);
  GDBusConnection *bus;
  GDBusNodeInfo *node;
  GMainLoop *loop;
  pid_t session = getppid ();

  g_free (socket);
  if (no_bus)
    return 0; /* GDBus would start a bus of its own */
  prctl (PR_SET_PDEATHSIG, SIGTERM);
  if (getppid () != session)
    return 0;
  bus = g_bus_get_sync (G_BUS_TYPE_SESSION, NULL, NULL);
  if (bus == NULL)
    return 0;
  node = g_dbus_node_info_new_for_xml (XML, NULL);
  g_dbus_connection_register_object (bus, PATH, node->interfaces[0], &CALLS, NULL, NULL, NULL);
  loop = g_main_loop_new (NULL, FALSE);
  g_bus_own_name_on_connection (bus, NAME, G_BUS_NAME_OWNER_FLAGS_DO_NOT_QUEUE, NULL, on_lost, loop, NULL);
  g_main_loop_run (loop);
  return 0;
}
