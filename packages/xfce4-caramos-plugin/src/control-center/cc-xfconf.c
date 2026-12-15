/*
 * CaramOS Control Center for the Xfce panel: helpers for the xfconf backends.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <gio/gio.h>
#include <string.h>

#include "cc-xfconf.h"

#define XFCONF_NAME "org.xfce.Xfconf"

/* TRUE when xfconfd runs on the session bus or the bus can start it. libxfconf connects lazily, so xfconf_init
 * succeeds without a daemon and every later call then fails quietly. Both questions go to the bus daemon only: nothing
 * is started and no process is waited for. */
static gboolean
xfconfd_reachable (void)
{
  GDBusConnection *connection = g_bus_get_sync (G_BUS_TYPE_SESSION, NULL, NULL);
  GVariant *answer;
  gboolean found = FALSE;

  if (connection == NULL)
    return FALSE;
  answer = g_dbus_connection_call_sync (connection, "org.freedesktop.DBus", "/org/freedesktop/DBus",
                                        "org.freedesktop.DBus", "NameHasOwner", g_variant_new ("(s)", XFCONF_NAME),
                                        G_VARIANT_TYPE ("(b)"), G_DBUS_CALL_FLAGS_NONE, 1000, NULL, NULL);
  if (answer != NULL)
    {
      g_variant_get (answer, "(b)", &found);
      g_variant_unref (answer);
    }
  if (!found)
    {
      answer = g_dbus_connection_call_sync (connection, "org.freedesktop.DBus", "/org/freedesktop/DBus",
                                            "org.freedesktop.DBus", "ListActivatableNames", NULL,
                                            G_VARIANT_TYPE ("(as)"), G_DBUS_CALL_FLAGS_NONE, 1000, NULL, NULL);
      if (answer != NULL)
        {
          GVariantIter *names;
          const char *name;

          g_variant_get (answer, "(as)", &names);
          while (!found && g_variant_iter_next (names, "&s", &name))
            found = strcmp (name, XFCONF_NAME) == 0;
          g_variant_iter_free (names);
          g_variant_unref (answer);
        }
    }
  g_object_unref (connection);
  return found;
}

gboolean
cc_xfconf_start (const char *what)
{
  GError *error = NULL;

  if (xfconf_init (&error))
    {
      if (xfconfd_reachable ())
        return TRUE;
      xfconf_shutdown ();
      g_message ("xfconf (%s): xfconfd is not on the session bus", what);
      return FALSE;
    }
  /* Only a message, not a warning: a missing xfconfd is a state the backends handle. */
  g_message ("xfconf (%s): %s", what, error != NULL ? error->message : "failed");
  g_clear_error (&error);
  return FALSE;
}

void
cc_xfconf_stop (void)
{
  xfconf_shutdown ();
}

GArray *
cc_xfconf_ints (XfconfChannel *channel, const char *property)
{
  GArray *ints = g_array_new (FALSE, FALSE, sizeof (int));
  GPtrArray *values = channel != NULL ? xfconf_channel_get_arrayv (channel, property) : NULL;

  for (guint i = 0; values != NULL && i < values->len; i++)
    {
      const GValue *value = g_ptr_array_index (values, i);
      int number;

      /* Python took every integer; xfce4-panel writes int, other writers may use the wider types. */
      if (G_VALUE_HOLDS_INT (value))
        number = g_value_get_int (value);
      else if (G_VALUE_HOLDS_UINT (value))
        number = (int) g_value_get_uint (value);
      else if (G_VALUE_HOLDS_INT64 (value))
        number = (int) g_value_get_int64 (value);
      else if (G_VALUE_HOLDS_UINT64 (value))
        number = (int) g_value_get_uint64 (value);
      else
        continue;
      g_array_append_val (ints, number);
    }
  if (values != NULL)
    xfconf_array_free (values);
  return ints;
}

static void
read_plugins (XfconfChannel *channel, CcPanelLayout *layout, int panel)
{
  char *property = g_strdup_printf ("/panels/panel-%d/plugin-ids", panel);
  GArray *ids = cc_xfconf_ints (channel, property);

  g_free (property);
  for (guint i = 0; i < ids->len; i++)
    {
      int plugin = g_array_index (ids, int, i);
      char *name_property = g_strdup_printf ("/plugins/plugin-%d", plugin);

      g_hash_table_replace (layout->names, GINT_TO_POINTER (plugin),
                            xfconf_channel_get_string (channel, name_property, ""));
      g_free (name_property);
    }
  g_hash_table_replace (layout->plugin_ids, GINT_TO_POINTER (panel), ids);
}

CcPanelLayout *
cc_xfconf_read_layout (XfconfChannel *channel, const int *extra)
{
  CcPanelLayout *layout = cc_panel_layout_new ();
  GArray *panels = cc_xfconf_ints (channel, "/panels");

  g_array_append_vals (layout->panels, panels->data, panels->len);
  for (guint i = 0; i < panels->len; i++)
    read_plugins (channel, layout, g_array_index (panels, int, i));
  for (; extra != NULL && *extra >= 0; extra++)
    if (g_hash_table_lookup (layout->plugin_ids, GINT_TO_POINTER (*extra)) == NULL)
      read_plugins (channel, layout, *extra);
  g_array_unref (panels);
  return layout;
}
