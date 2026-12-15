/*
 * CaramOS Control Center for the Xfce panel: do not disturb.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include "cc-notifications.h"
#include "cc-xfconf.h"

#define CHANNEL "xfce4-notifyd"
#define PROPERTY "/do-not-disturb"

struct _CcNotifications
{
  GObject parent;
  gboolean xfconf_started;
  XfconfChannel *channel;
};

G_DEFINE_FINAL_TYPE (CcNotifications, cc_notifications, G_TYPE_OBJECT)

enum
{
  SIGNAL_CHANGED,
  N_SIGNALS
};
static guint signals[N_SIGNALS];

static void
on_property_changed (XfconfChannel *channel, const char *property, const GValue *value, gpointer user_data)
{
  if (g_strcmp0 (property, PROPERTY) == 0)
    g_signal_emit (user_data, signals[SIGNAL_CHANGED], 0);
}

/* The probe found no xfconfd: the object is not available after all. */
static void
on_xfconf_gone (gpointer data)
{
  CcNotifications *self = data;

  g_signal_handlers_disconnect_by_data (self->channel, self);
  self->channel = NULL;
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
}

static void
cc_notifications_dispose (GObject *object)
{
  CcNotifications *self = CC_NOTIFICATIONS (object);

  cc_xfconf_unwatch (on_xfconf_gone, self);
  if (self->channel != NULL)
    g_signal_handlers_disconnect_by_data (self->channel, self);
  self->channel = NULL;
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
  G_OBJECT_CLASS (cc_notifications_parent_class)->dispose (object);
}

static void
cc_notifications_class_init (CcNotificationsClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_notifications_dispose;
  signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 0);
}

static void
cc_notifications_init (CcNotifications *self)
{
  if (!cc_xfconf_start (CHANNEL))
    return;
  self->xfconf_started = TRUE;
  self->channel = xfconf_channel_get (CHANNEL);
  g_signal_connect (self->channel, "property-changed", G_CALLBACK (on_property_changed), self);
  cc_xfconf_watch (on_xfconf_gone, self);
}

CcNotifications *
cc_notifications_new (void)
{
  return g_object_new (CC_TYPE_NOTIFICATIONS, NULL);
}

gboolean
cc_notifications_available (CcNotifications *self)
{
  return self->channel != NULL;
}

gboolean
cc_notifications_quiet (CcNotifications *self)
{
  return self->channel != NULL && xfconf_channel_get_bool (self->channel, PROPERTY, FALSE);
}

void
cc_notifications_set_quiet (CcNotifications *self, gboolean quiet)
{
  if (self->channel != NULL)
    xfconf_channel_set_bool (self->channel, PROPERTY, quiet);
}
