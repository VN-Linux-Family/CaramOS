/*
 * CaramOS Control Center for the Xfce panel: the Control Center on the session bus.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-dbus.h.
 */

#include "cc-dbus.h"

typedef struct
{
  GActionGroup *actions;
  GDBusConnection *connection;
  guint export_id;
} Owner;

static void
unexport (Owner *owner)
{
  if (owner->export_id != 0 && owner->connection != NULL)
    g_dbus_connection_unexport_action_group (owner->connection, owner->export_id);
  owner->export_id = 0;
  g_clear_object (&owner->connection);
}

/* The objects go on the connection before the name is asked for, as GDBus advises, so that no call to the new owner
 * finds nothing. Two instances in one panel share the session connection: the second export fails, and the name is
 * not the second one's anyway. */
static void
export (Owner *owner, GDBusConnection *connection)
{
  GError *error = NULL;

  if (owner->export_id != 0)
    return;
  g_set_object (&owner->connection, connection);
  owner->export_id = g_dbus_connection_export_action_group (connection, CC_DBUS_PATH, owner->actions, &error);
  if (owner->export_id == 0)
    {
      g_debug ("control center: actions not exported: %s", error->message);
      g_error_free (error);
    }
}

static void
on_bus_acquired (GDBusConnection *connection, const char *name, gpointer user_data)
{
  export (user_data, connection);
}

/* Normally the actions are on the bus already (on_bus_acquired). They are not after a lost connection, or when another
 * instance in this panel had them there. */
static void
on_name_acquired (GDBusConnection *connection, const char *name, gpointer user_data)
{
  g_debug ("control center: %s is ours", name);
  export (user_data, connection);
}

/* GLib also says "lost" when the name has another owner and this one waits in the queue. The actions stay on the bus
 * then: calls go to the owner of the name, and when that is this process, the first call can come before GLib has told us.
 * No connection: it is gone, and the actions with it. */
static void
on_name_lost (GDBusConnection *connection, const char *name, gpointer user_data)
{
  g_info ("control center: %s belongs to another process or instance, or the session bus is gone", name);
  if (connection == NULL)
    unexport (user_data);
}

static void
owner_free (gpointer user_data)
{
  Owner *owner = user_data;

  unexport (owner);
  g_object_unref (owner->actions);
  g_free (owner);
}

guint
cc_dbus_own (GActionGroup *actions)
{
  Owner *owner = g_new0 (Owner, 1);

  owner->actions = g_object_ref (actions);
  return g_bus_own_name (G_BUS_TYPE_SESSION, CC_DBUS_NAME, G_BUS_NAME_OWNER_FLAGS_NONE, on_bus_acquired,
                         on_name_acquired, on_name_lost, owner, owner_free);
}

void
cc_dbus_unown (guint owner_id)
{
  if (owner_id != 0)
    g_bus_unown_name (owner_id);
}
