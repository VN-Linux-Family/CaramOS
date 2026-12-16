/*
 * CaramOS launcher for the Xfce panel: CaramOS Looks' settings, read from xfconf (launcher-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See ln-follow.h. The values go through ln_settings_set, which keeps a value out of range at its default; the window
 * builds its views again only when they change (ln_window_set_settings).
 */

#include <string.h>

#include "ln-follow.h"

struct _LnFollow
{
  XfconfChannel *channel;
  char *prefix; /* BASE + "/" */
  LnWindow *window;
  LnSettings settings;
  gulong changed_id;
};

static void
on_property_changed (XfconfChannel *channel, const char *property, const GValue *value, LnFollow *follow)
{
  const char *name;

  if (property == NULL || !g_str_has_prefix (property, follow->prefix))
    return;
  name = property + strlen (follow->prefix);
  /* A removed property comes with no value (G_TYPE_INVALID). */
  if (ln_settings_set (&follow->settings, name, value != NULL && G_IS_VALUE (value) ? value : NULL))
    ln_window_set_settings (follow->window, &follow->settings);
}

LnFollow *
ln_follow_new (XfconfChannel *channel, const char *base, LnWindow *window)
{
  LnFollow *follow = g_new0 (LnFollow, 1);

  follow->channel = g_object_ref (channel);
  follow->prefix = g_strconcat (base, "/", NULL);
  follow->window = window;
  ln_settings_init (&follow->settings);
  for (int i = 0; ln_settings_names[i] != NULL; i++)
    {
      g_autofree char *property = g_strconcat (follow->prefix, ln_settings_names[i], NULL);
      GValue value = G_VALUE_INIT;

      if (xfconf_channel_get_property (channel, property, &value))
        {
          ln_settings_set (&follow->settings, ln_settings_names[i], &value);
          g_value_unset (&value);
        }
    }
  ln_window_set_settings (window, &follow->settings);
  follow->changed_id = g_signal_connect (channel, "property-changed", G_CALLBACK (on_property_changed), follow);
  return follow;
}

void
ln_follow_free (LnFollow *follow)
{
  if (follow == NULL)
    return;
  g_clear_signal_handler (&follow->changed_id, follow->channel);
  g_object_unref (follow->channel);
  g_free (follow->prefix);
  g_free (follow);
}
