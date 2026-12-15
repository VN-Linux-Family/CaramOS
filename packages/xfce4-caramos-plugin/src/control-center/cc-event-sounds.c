/*
 * CaramOS Control Center for the Xfce panel: event sounds.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <string.h>

#include "cc-event-sounds.h"
#include "cc-text.h"
#include "cc-xfconf.h"

#define MODULES "/Gtk/Modules"

static const char *const SWITCHES[] = { "/Net/EnableEventSounds", "/Net/EnableInputFeedbackSounds" };

struct _CcEventSounds
{
  GObject parent;
  gboolean xfconf_started;
  XfconfChannel *channel;
};

G_DEFINE_FINAL_TYPE (CcEventSounds, cc_event_sounds, G_TYPE_OBJECT)

void
cc_event_sounds_apply (CcEventSounds *self)
{
  gboolean sounds = FALSE;
  char *current, *wanted;

  if (self->channel == NULL)
    return;
  for (guint i = 0; i < G_N_ELEMENTS (SWITCHES); i++)
    if (xfconf_channel_get_bool (self->channel, SWITCHES[i], FALSE))
      sounds = TRUE;
  current = xfconf_channel_get_string (self->channel, MODULES, "");
  wanted = cc_modules_for (current, sounds);
  if (strcmp (wanted, current) != 0)
    {
      g_debug ("event sounds %s: Gtk/Modules '%s'", sounds ? "on" : "off", wanted);
      if (wanted[0] != '\0')
        xfconf_channel_set_string (self->channel, MODULES, wanted);
      else
        xfconf_channel_reset_property (self->channel, MODULES, FALSE);
    }
  g_free (current);
  g_free (wanted);
}

static void
on_property_changed (XfconfChannel *channel, const char *property, const GValue *value, gpointer user_data)
{
  for (guint i = 0; i < G_N_ELEMENTS (SWITCHES); i++)
    if (g_strcmp0 (property, SWITCHES[i]) == 0)
      {
        cc_event_sounds_apply (user_data);
        return;
      }
}

/* The probe found no xfconfd: there is nothing to apply to. */
static void
on_xfconf_gone (gpointer data)
{
  CcEventSounds *self = data;

  g_signal_handlers_disconnect_by_data (self->channel, self);
  self->channel = NULL;
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
}

static void
cc_event_sounds_dispose (GObject *object)
{
  CcEventSounds *self = CC_EVENT_SOUNDS (object);

  cc_xfconf_unwatch (on_xfconf_gone, self);
  if (self->channel != NULL)
    g_signal_handlers_disconnect_by_data (self->channel, self);
  self->channel = NULL;
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
  G_OBJECT_CLASS (cc_event_sounds_parent_class)->dispose (object);
}

static void
cc_event_sounds_class_init (CcEventSoundsClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_event_sounds_dispose;
}

static void
cc_event_sounds_init (CcEventSounds *self)
{
  if (!cc_xfconf_start ("xsettings"))
    return;
  self->xfconf_started = TRUE;
  self->channel = xfconf_channel_get ("xsettings");
  g_signal_connect (self->channel, "property-changed", G_CALLBACK (on_property_changed), self);
  cc_xfconf_watch (on_xfconf_gone, self);
  cc_event_sounds_apply (self);
}

CcEventSounds *
cc_event_sounds_new (void)
{
  return g_object_new (CC_TYPE_EVENT_SOUNDS, NULL);
}
