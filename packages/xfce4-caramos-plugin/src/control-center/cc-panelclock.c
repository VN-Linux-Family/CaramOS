/*
 * CaramOS Control Center for the Xfce panel: whether Xfce's own clock is on the taskbar.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <stdlib.h>
#include <string.h>

#include "cc-panelclock.h"
#include "cc-text.h"
#include "cc-xfconf.h"

#define CHANNEL "xfce4-panel"
#define CLOCK "clock"
#define CARAMOS_CLOCK "caramos-clock"

/* What a plugin number of the table is. */
enum
{
  KIND_XFCE = 1,
  KIND_CARAMOS
};

struct _CcPanelClock
{
  GObject parent;
  gboolean xfconf_started;
  XfconfChannel *channel;
  GHashTable *clocks; /* plugin numbers of the clocks on the taskbar now, as far as known -> KIND_ (GINT_TO_POINTER) */
  gboolean shown;
  gboolean caramos;
};

G_DEFINE_FINAL_TYPE (CcPanelClock, cc_panel_clock, G_TYPE_OBJECT)

enum
{
  SIGNAL_CHANGED,
  N_SIGNALS
};
static guint signals[N_SIGNALS];

/* A run of digits, at least one, that ends the text; its value in NUMBER (FALSE when it does not fit an int). */
static gboolean
parse_number (const char *text, int *number)
{
  char *end;
  long long value;

  if (!g_ascii_isdigit (*text))
    return FALSE;
  value = g_ascii_strtoll (text, &end, 10);
  if (*end != '\0' || value > G_MAXINT)
    return FALSE;
  *number = (int) value;
  return TRUE;
}

gboolean
cc_panel_clock_watches (const char *property, int *plugin)
{
  int number;

  if (plugin != NULL)
    *plugin = -1;
  if (strcmp (property, "/panels") == 0)
    return TRUE;
  if (g_str_has_prefix (property, "/plugins/plugin-"))
    {
      if (!parse_number (property + strlen ("/plugins/plugin-"), &number))
        return FALSE;
      if (plugin != NULL)
        *plugin = number;
      return TRUE;
    }
  if (g_str_has_prefix (property, "/panels/panel-") && g_str_has_suffix (property, "/plugin-ids"))
    {
      char *middle = g_strndup (property + strlen ("/panels/panel-"),
                                strlen (property) - strlen ("/panels/panel-") - strlen ("/plugin-ids"));
      gboolean ok = parse_number (middle, &number);

      g_free (middle);
      return ok;
    }
  return FALSE;
}

/* The Xfce clocks of the panels in use, as plugin numbers added to CLOCKS. */
static void
read_clocks (CcPanelClock *self, GHashTable *clocks)
{
  CcPanelLayout *layout;

  if (self->channel == NULL)
    return;
  layout = cc_xfconf_read_layout (self->channel, NULL);
  for (guint i = 0; i < layout->panels->len; i++)
    {
      GArray *ids = g_hash_table_lookup (layout->plugin_ids, GINT_TO_POINTER (g_array_index (layout->panels, int, i)));

      for (guint j = 0; ids != NULL && j < ids->len; j++)
        {
          int plugin = g_array_index (ids, int, j);
          const char *name = g_hash_table_lookup (layout->names, GINT_TO_POINTER (plugin));

          if (g_strcmp0 (name, CLOCK) == 0)
            g_hash_table_insert (clocks, GINT_TO_POINTER (plugin), GINT_TO_POINTER (KIND_XFCE));
          else if (g_strcmp0 (name, CARAMOS_CLOCK) == 0)
            g_hash_table_insert (clocks, GINT_TO_POINTER (plugin), GINT_TO_POINTER (KIND_CARAMOS));
        }
    }
  cc_panel_layout_free (layout);
}

/* Sets shown and caramos from the table; TRUE when either changed. */
static gboolean
count (CcPanelClock *self)
{
  gboolean shown = g_hash_table_size (self->clocks) > 0, caramos = FALSE, changed;
  GHashTableIter iter;
  gpointer kind;

  g_hash_table_iter_init (&iter, self->clocks);
  while (g_hash_table_iter_next (&iter, NULL, &kind))
    caramos = caramos || GPOINTER_TO_INT (kind) == KIND_CARAMOS;
  changed = shown != self->shown || caramos != self->caramos;
  self->shown = shown;
  self->caramos = caramos;
  return changed;
}

static void
on_property_changed (XfconfChannel *channel, const char *property, const GValue *value, gpointer user_data)
{
  CcPanelClock *self = user_data;
  GHashTable *clocks;
  int plugin;

  if (!cc_panel_clock_watches (property, &plugin))
    return;
  clocks = g_hash_table_new (g_direct_hash, g_direct_equal);
  {
    GHashTableIter iter;
    gpointer key, kind;

    g_hash_table_iter_init (&iter, self->clocks);
    while (g_hash_table_iter_next (&iter, &key, &kind))
      g_hash_table_insert (clocks, key, kind);
  }
  read_clocks (self, clocks);
  if (plugin >= 0)
    {
      char *type = xfconf_channel_get_string (channel, property, "");

      /* The panel removed this plugin: it deleted its settings. A clock only left out of plugin-ids stays. */
      if (strcmp (type, CLOCK) != 0 && strcmp (type, CARAMOS_CLOCK) != 0)
        g_hash_table_remove (clocks, GINT_TO_POINTER (plugin));
      g_free (type);
    }
  g_hash_table_unref (self->clocks);
  self->clocks = clocks;
  if (count (self))
    g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
}

/* The probe found no xfconfd: no clock is known, and the object is not available after all. */
static void
on_xfconf_gone (gpointer data)
{
  CcPanelClock *self = data;
  gboolean was_shown = self->shown || self->caramos;

  g_signal_handlers_disconnect_by_data (self->channel, self);
  self->channel = NULL;
  g_hash_table_remove_all (self->clocks);
  self->shown = FALSE;
  self->caramos = FALSE;
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
  if (was_shown)
    g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
}

static void
cc_panel_clock_dispose (GObject *object)
{
  CcPanelClock *self = CC_PANEL_CLOCK (object);

  cc_xfconf_unwatch (on_xfconf_gone, self);
  if (self->channel != NULL)
    g_signal_handlers_disconnect_by_data (self->channel, self);
  self->channel = NULL;
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
  G_OBJECT_CLASS (cc_panel_clock_parent_class)->dispose (object);
}

static void
cc_panel_clock_finalize (GObject *object)
{
  g_clear_pointer (&CC_PANEL_CLOCK (object)->clocks, g_hash_table_unref);
  G_OBJECT_CLASS (cc_panel_clock_parent_class)->finalize (object);
}

static void
cc_panel_clock_class_init (CcPanelClockClass *klass)
{
  GObjectClass *object_class = G_OBJECT_CLASS (klass);

  object_class->dispose = cc_panel_clock_dispose;
  object_class->finalize = cc_panel_clock_finalize;
  signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 0);
}

static void
cc_panel_clock_init (CcPanelClock *self)
{
  self->clocks = g_hash_table_new (g_direct_hash, g_direct_equal);
  if (!cc_xfconf_start (CHANNEL))
    return;
  self->xfconf_started = TRUE;
  self->channel = xfconf_channel_get (CHANNEL);
  g_signal_connect (self->channel, "property-changed", G_CALLBACK (on_property_changed), self);
  cc_xfconf_watch (on_xfconf_gone, self);
  /* The Xfce clocks on the taskbar now, as far as the settings tell: the panel shows those it held when it started
   * and those added since, until it removes them. */
  read_clocks (self, self->clocks);
  count (self);
}

CcPanelClock *
cc_panel_clock_new (void)
{
  return g_object_new (CC_TYPE_PANEL_CLOCK, NULL);
}

gboolean
cc_panel_clock_shown (CcPanelClock *self)
{
  return self->shown;
}

gboolean
cc_panel_clock_caramos (CcPanelClock *self)
{
  return self->caramos;
}
