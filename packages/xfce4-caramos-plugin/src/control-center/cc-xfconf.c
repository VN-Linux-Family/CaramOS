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
#define DBUS_NAME "org.freedesktop.DBus"
#define DBUS_PATH "/org/freedesktop/DBus"
#define CALL_TIMEOUT_MS 10000

/* What the one process-wide probe found. While it is pending the backends treat xfconf as available, as the Python
 * did. Only a definite "no such service, and none to start" makes them unavailable; a bus that is slow or an error
 * leaves them available. */
typedef enum
{
  PROBE_IDLE,
  PROBE_PENDING,
  PROBE_AVAILABLE,
  PROBE_ABSENT
} ProbeState;

static ProbeState probe_state = PROBE_IDLE;

typedef struct
{
  CcXfconfGone func;
  gpointer data;
} Watcher;

static GSList *watchers;

static void
probe_done (gboolean absent)
{
  GSList *copy = watchers;

  probe_state = absent ? PROBE_ABSENT : PROBE_AVAILABLE;
  watchers = NULL;
  for (GSList *l = copy; l != NULL; l = l->next)
    {
      Watcher *watcher = l->data;

      if (absent)
        watcher->func (watcher->data);
      g_free (watcher);
    }
  g_slist_free (copy);
}

static void
on_activatable (GObject *source, GAsyncResult *result, gpointer user_data)
{
  GVariant *answer = g_dbus_connection_call_finish (G_DBUS_CONNECTION (source), result, NULL);
  gboolean found = TRUE; /* an error is not an answer */

  if (answer != NULL)
    {
      GVariantIter *names;
      const char *name;

      found = FALSE;
      g_variant_get (answer, "(as)", &names);
      while (!found && g_variant_iter_next (names, "&s", &name))
        found = strcmp (name, XFCONF_NAME) == 0;
      g_variant_iter_free (names);
      g_variant_unref (answer);
    }
  probe_done (!found);
}

static void
on_has_owner (GObject *source, GAsyncResult *result, gpointer user_data)
{
  GDBusConnection *connection = G_DBUS_CONNECTION (source);
  GVariant *answer = g_dbus_connection_call_finish (connection, result, NULL);
  gboolean owned = TRUE; /* an error is not an answer */

  if (answer != NULL)
    {
      g_variant_get (answer, "(b)", &owned);
      g_variant_unref (answer);
    }
  if (owned)
    {
      probe_done (FALSE);
      return;
    }
  /* Not running now: it is fine when the bus can start it, as it does on the first use. */
  g_dbus_connection_call (connection, DBUS_NAME, DBUS_PATH, DBUS_NAME, "ListActivatableNames", NULL,
                          G_VARIANT_TYPE ("(as)"), G_DBUS_CALL_FLAGS_NONE, CALL_TIMEOUT_MS, NULL, on_activatable,
                          NULL);
}

static void
on_bus (GObject *source, GAsyncResult *result, gpointer user_data)
{
  GDBusConnection *connection = g_bus_get_finish (result, NULL);

  if (connection == NULL)
    {
      /* No session bus at all: nothing to ask xfconfd on. */
      probe_done (TRUE);
      return;
    }
  g_dbus_connection_call (connection, DBUS_NAME, DBUS_PATH, DBUS_NAME, "NameHasOwner",
                          g_variant_new ("(s)", XFCONF_NAME), G_VARIANT_TYPE ("(b)"), G_DBUS_CALL_FLAGS_NONE,
                          CALL_TIMEOUT_MS, NULL, on_has_owner, NULL);
  g_object_unref (connection);
}

gboolean
cc_xfconf_start (const char *what)
{
  GError *error = NULL;

  if (probe_state == PROBE_ABSENT)
    return FALSE;
  if (!xfconf_init (&error))
    {
      /* Only a message, not a warning: a missing xfconfd is a state the backends handle. */
      g_message ("xfconf (%s): %s", what, error != NULL ? error->message : "failed");
      g_clear_error (&error);
      return FALSE;
    }
  /* libxfconf connects lazily, so xfconf_init succeeds without a daemon and later calls fail quietly: ask the bus
   * daemon, once, in the background. */
  if (probe_state == PROBE_IDLE)
    {
      probe_state = PROBE_PENDING;
      g_bus_get (G_BUS_TYPE_SESSION, NULL, on_bus, NULL);
    }
  return TRUE;
}

gboolean
cc_xfconf_probe_done (void)
{
  return probe_state == PROBE_AVAILABLE || probe_state == PROBE_ABSENT;
}

void
cc_xfconf_watch (CcXfconfGone func, gpointer data)
{
  Watcher *watcher;

  if (probe_state != PROBE_PENDING)
    return;
  watcher = g_new0 (Watcher, 1);
  watcher->func = func;
  watcher->data = data;
  watchers = g_slist_prepend (watchers, watcher);
}

void
cc_xfconf_unwatch (CcXfconfGone func, gpointer data)
{
  for (GSList *l = watchers; l != NULL; l = l->next)
    {
      Watcher *watcher = l->data;

      if (watcher->func == func && watcher->data == data)
        {
          g_free (watcher);
          watchers = g_slist_delete_link (watchers, l);
          return;
        }
    }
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
      else if (G_VALUE_HOLDS_INT64 (value) && g_value_get_int64 (value) >= G_MININT
               && g_value_get_int64 (value) <= G_MAXINT)
        number = (int) g_value_get_int64 (value);
      else if (G_VALUE_HOLDS_UINT64 (value) && g_value_get_uint64 (value) <= G_MAXINT)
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
