/*
 * CaramOS Control Center for the Xfce panel: the settings CaramOS Looks writes for the plugin.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-settings.h.
 */

#include <string.h>
#include <xfconf/xfconf.h>

#include "cc-settings.h"
#include "cc-xfconf.h"

struct _CcSettings
{
  GObject *object;
  XfconfChannel *channel; /* NULL once xfconfd turned out not to be there */
  char *property_base;
  GParamSpec **props;
  guint n_props;
  CcSettingsReset reset;
};

static void
on_property_changed (XfconfChannel *channel, const char *property, const GValue *value, gpointer user_data)
{
  CcSettings *settings = user_data;
  size_t length = strlen (settings->property_base);

  if (G_VALUE_TYPE (value) != G_TYPE_INVALID || strncmp (property, settings->property_base, length) != 0
      || property[length] != '/')
    return;
  for (guint prop = 1; prop < settings->n_props; prop++)
    if (strcmp (property + length + 1, g_param_spec_get_name (settings->props[prop])) == 0)
      {
        settings->reset (settings->object, prop);
        return;
      }
}

static void
stop (CcSettings *settings)
{
  if (settings->channel == NULL)
    return;
  xfconf_g_property_unbind_all (settings->object);
  g_signal_handlers_disconnect_by_data (settings->channel, settings);
  settings->channel = NULL;
  cc_xfconf_stop ();
}

/* The probe found no xfconfd: the settings keep the values they have. */
static void
on_xfconf_gone (gpointer data)
{
  stop (data);
}

CcSettings *
cc_settings_follow (GObject *object, const char *property_base, GParamSpec **props, guint n_props,
                    CcSettingsReset reset)
{
  CcSettings *settings;

  if (property_base == NULL || *property_base != '/' || !cc_xfconf_start ("xfce4-panel"))
    return NULL;
  settings = g_new0 (CcSettings, 1);
  settings->object = object;
  settings->channel = xfconf_channel_get ("xfce4-panel");
  settings->property_base = g_strdup (property_base);
  settings->props = props;
  settings->n_props = n_props;
  settings->reset = reset;
  for (guint prop = 1; prop < n_props; prop++)
    {
      const char *name = g_param_spec_get_name (props[prop]);
      char *path = g_strdup_printf ("%s/%s", property_base, name);

      xfconf_g_property_bind (settings->channel, path, G_PARAM_SPEC_VALUE_TYPE (props[prop]), object, name);
      g_free (path);
    }
  g_signal_connect (settings->channel, "property-changed", G_CALLBACK (on_property_changed), settings);
  cc_xfconf_watch (on_xfconf_gone, settings);
  return settings;
}

void
cc_settings_free (CcSettings *settings)
{
  if (settings == NULL)
    return;
  cc_xfconf_unwatch (on_xfconf_gone, settings);
  stop (settings);
  g_free (settings->property_base);
  g_free (settings);
}

void
cc_settings_init_values (GValue *values, GParamSpec **props, guint n_props)
{
  for (guint prop = 1; prop < n_props; prop++)
    {
      g_value_init (&values[prop], G_PARAM_SPEC_VALUE_TYPE (props[prop]));
      g_param_value_set_default (props[prop], &values[prop]);
    }
}
