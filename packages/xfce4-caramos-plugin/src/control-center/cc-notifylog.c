/*
 * CaramOS Control Center for the Xfce panel: how many notifications are unread.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-notifylog.h.
 */

#include "cc-notifylog.h"

#define CALL_TIMEOUT_MS 5000

struct _CcNotifyLog
{
  GObject parent;
  gboolean active;
  guint watch_id;
  GDBusConnection *connection; /* while the daemon has the name */
  char *owner;
  guint subscription;
  GCancellable *cancellable; /* of the List call in flight */
  gboolean again;            /* something changed while it ran */
  guint unread;
};

G_DEFINE_FINAL_TYPE (CcNotifyLog, cc_notify_log, G_TYPE_OBJECT)

enum
{
  SIGNAL_CHANGED,
  N_SIGNALS
};
static guint signals[N_SIGNALS];

static void refresh (CcNotifyLog *self);

static void
set_unread (CcNotifyLog *self, guint unread)
{
  if (self->unread == unread)
    return;
  self->unread = unread;
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
}

static void
on_listed (GObject *source, GAsyncResult *result, gpointer user_data)
{
  CcNotifyLog *self;
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_finish (G_DBUS_CONNECTION (source), result, &error);

  if (g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
    {
      g_error_free (error);
      return; /* the object is gone or stopped: user_data may be freed */
    }
  self = user_data;
  g_clear_object (&self->cancellable);
  if (reply != NULL)
    {
      GVariant *entries = g_variant_get_child_value (reply, 0);

      set_unread (self, (guint) g_variant_n_children (entries));
      g_variant_unref (entries);
      g_variant_unref (reply);
    }
  else
    {
      g_debug ("control center: the notification log is not readable: %s", error->message);
      g_error_free (error);
      set_unread (self, 0);
    }
  if (self->again)
    {
      self->again = FALSE;
      refresh (self);
    }
}

/* One List call at a time: changes that come while it runs ask for one more after it. */
static void
refresh (CcNotifyLog *self)
{
  if (self->connection == NULL)
    return;
  if (self->cancellable != NULL)
    {
      self->again = TRUE;
      return;
    }
  self->cancellable = g_cancellable_new ();
  g_dbus_connection_call (self->connection, self->owner, CC_NOTIFY_LOG_PATH, CC_NOTIFY_LOG_INTERFACE, "List",
                          g_variant_new ("(sub)", "", (guint32) CC_NOTIFY_LOG_LIMIT, TRUE),
                          G_VARIANT_TYPE ("(a(sxssssssa(ss)ib))"), G_DBUS_CALL_FLAGS_NO_AUTO_START, CALL_TIMEOUT_MS,
                          self->cancellable, on_listed, self);
}

static void
on_signal (GDBusConnection *connection, const char *sender, const char *path, const char *interface,
           const char *signal, GVariant *parameters, gpointer user_data)
{
  refresh (user_data);
}

static void
forget_daemon (CcNotifyLog *self)
{
  if (self->cancellable != NULL)
    {
      g_cancellable_cancel (self->cancellable);
      g_clear_object (&self->cancellable);
    }
  self->again = FALSE;
  if (self->subscription != 0)
    {
      g_dbus_connection_signal_unsubscribe (self->connection, self->subscription);
      self->subscription = 0;
    }
  g_clear_object (&self->connection);
  g_clear_pointer (&self->owner, g_free);
}

static void
on_appeared (GDBusConnection *connection, const char *name, const char *owner, gpointer user_data)
{
  CcNotifyLog *self = user_data;

  forget_daemon (self);
  self->connection = g_object_ref (connection);
  self->owner = g_strdup (owner);
  self->subscription = g_dbus_connection_signal_subscribe (connection, owner, CC_NOTIFY_LOG_INTERFACE, NULL,
                                                           CC_NOTIFY_LOG_PATH, NULL, G_DBUS_SIGNAL_FLAGS_NONE,
                                                           on_signal, self, NULL);
  refresh (self);
}

static void
on_vanished (GDBusConnection *connection, const char *name, gpointer user_data)
{
  CcNotifyLog *self = user_data;

  forget_daemon (self);
  set_unread (self, 0);
}

void
cc_notify_log_set_active (CcNotifyLog *self, gboolean active)
{
  if (self->active == active)
    return;
  self->active = active;
  if (active)
    {
      /* Without G_BUS_NAME_WATCHER_FLAGS_AUTO_START: the daemon starts with the first notification, not for us. */
      self->watch_id = g_bus_watch_name (G_BUS_TYPE_SESSION, CC_NOTIFY_LOG_NAME, G_BUS_NAME_WATCHER_FLAGS_NONE,
                                         on_appeared, on_vanished, self, NULL);
      return;
    }
  if (self->watch_id != 0)
    {
      g_bus_unwatch_name (self->watch_id);
      self->watch_id = 0;
    }
  forget_daemon (self);
  set_unread (self, 0);
}

gboolean
cc_notify_log_active (CcNotifyLog *self)
{
  return self->active;
}

guint
cc_notify_log_unread (CcNotifyLog *self)
{
  return self->unread;
}

void
cc_notify_log_mark_all_read (CcNotifyLog *self)
{
  if (self->connection == NULL || self->unread == 0)
    return;
  g_dbus_connection_call (self->connection, self->owner, CC_NOTIFY_LOG_PATH, CC_NOTIFY_LOG_INTERFACE, "MarkAllRead",
                          NULL, NULL, G_DBUS_CALL_FLAGS_NO_AUTO_START, CALL_TIMEOUT_MS, NULL, NULL, NULL);
}

static void
cc_notify_log_dispose (GObject *object)
{
  cc_notify_log_set_active (CC_NOTIFY_LOG (object), FALSE);
  G_OBJECT_CLASS (cc_notify_log_parent_class)->dispose (object);
}

static void
cc_notify_log_class_init (CcNotifyLogClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_notify_log_dispose;
  signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 0);
}

static void
cc_notify_log_init (CcNotifyLog *self)
{
}

CcNotifyLog *
cc_notify_log_new (void)
{
  return g_object_new (CC_TYPE_NOTIFY_LOG, NULL);
}
