/*
 * CaramOS Control Center for the Xfce panel: a warning before the disk is full.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-low-disk.h.
 */

#include "cc-i18n.h"
#include "cc-low-disk.h"
#include "cc-util.h"

#define LOOK_SECONDS 60
#define PAUSE (G_GINT64_CONSTANT (600) * G_USEC_PER_SEC)
#define ROOM (G_GUINT64_CONSTANT (1) << 30)
#define NOTICE_MS 30000
#define NOTIFICATIONS "org.freedesktop.Notifications"
#define NOTIFICATIONS_PATH "/org/freedesktop/Notifications"
#define ATTRIBUTES G_FILE_ATTRIBUTE_FILESYSTEM_SIZE "," G_FILE_ATTRIBUTE_FILESYSTEM_FREE "," G_FILE_ATTRIBUTE_FILESYSTEM_READONLY

gboolean
cc_low_disk_should_tell (CcLowDiskState *state, guint64 size, guint64 free, gint64 now)
{
  if (size == 0)
    return FALSE;
  if (free >= ROOM || free >= size / 20)
    {
      state->told_free = G_MAXUINT64;
      return FALSE;
    }
  if (state->told_at != 0
      && (now - state->told_at < PAUSE || free >= state->told_free || state->told_free - free < size / 100))
    return FALSE;
  state->told_at = now;
  state->told_free = free;
  return TRUE;
}

char *
cc_low_disk_text (guint64 free, gboolean home)
{
  char *room = g_format_size (free);
  char *text = g_strdup_printf (home ? P_("Only %s is free on the drive with your files. Empty the Trash or delete large "
                                          "files you no longer need.")
                                     : P_("Only %s is free on the system drive. Empty the Trash or delete large files you "
                                          "no longer need."),
                                room);

  g_free (room);
  return text;
}

void
cc_low_disk_action (const char *action)
{
  const char *const usage[] = { "baobab", NULL };
  const char *const trash[] = { "gio", "open", "trash:///", NULL };

  if (g_strcmp0 (action, "usage") == 0)
    cc_spawn (usage);
  else if (g_strcmp0 (action, "trash") == 0)
    cc_spawn (trash);
}

/* ---- the watch ---- */

#define CC_TYPE_LOW_DISK (cc_low_disk_get_type ())
G_DECLARE_FINAL_TYPE (CcLowDisk, cc_low_disk, CC, LOW_DISK, GObject)

struct _CcLowDisk
{
  GObject parent;
  guint timer;
  GCancellable *cancellable;
  GDBusConnection *bus;
  guint subscription;
  guint32 notice; /* the last one, 0 for none */
  CcLowDiskState system;
  CcLowDiskState home;
  gboolean home_asked; /* no answer about the home folder yet */
};

G_DEFINE_FINAL_TYPE (CcLowDisk, cc_low_disk, G_TYPE_OBJECT)

static void
on_action (GDBusConnection *bus, const char *sender, const char *path, const char *interface, const char *signal,
           GVariant *parameters, gpointer user_data)
{
  CcLowDisk *self = user_data;
  guint32 id;
  const char *action;

  if (!g_variant_is_of_type (parameters, G_VARIANT_TYPE ("(us)")))
    return;
  g_variant_get (parameters, "(u&s)", &id, &action);
  if (id != 0 && id == self->notice)
    cc_low_disk_action (action);
}

static void
on_told (GObject *source, GAsyncResult *result, gpointer user_data)
{
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_finish (G_DBUS_CONNECTION (source), result, &error);

  if (reply != NULL)
    {
      g_variant_get (reply, "(u)", &CC_LOW_DISK (user_data)->notice);
      g_variant_unref (reply);
      return;
    }
  /* Cancelled: the object is gone. */
  g_debug ("low disk: %s", error->message);
  g_error_free (error);
}

static void
tell (CcLowDisk *self, guint64 free, gboolean home)
{
  GVariantBuilder actions, hints;
  char *text;
  char *program;

  if (self->bus == NULL)
    return;
  text = cc_low_disk_text (free, home);
  g_variant_builder_init (&actions, G_VARIANT_TYPE ("as"));
  program = g_find_program_in_path ("baobab");
  if (program != NULL)
    {
      g_variant_builder_add (&actions, "s", "usage");
      g_variant_builder_add (&actions, "s", P_("See What Takes Space"));
    }
  g_free (program);
  g_variant_builder_add (&actions, "s", "trash");
  g_variant_builder_add (&actions, "s", P_("Open Trash"));
  g_variant_builder_init (&hints, G_VARIANT_TYPE ("a{sv}"));
  g_dbus_connection_call (self->bus, NOTIFICATIONS, NOTIFICATIONS_PATH, NOTIFICATIONS, "Notify",
                          g_variant_new ("(susssasa{sv}i)", "CaramOS", self->notice, "drive-harddisk",
                                         P_("The drive is almost full"), text, &actions, &hints, NOTICE_MS),
                          G_VARIANT_TYPE ("(u)"), G_DBUS_CALL_FLAGS_NONE, -1, self->cancellable, on_told, self);
  g_free (text);
}

static void
looked_at (GObject *source, GAsyncResult *result, gpointer user_data, gboolean home)
{
  GError *error = NULL;
  GFileInfo *info = g_file_query_filesystem_info_finish (G_FILE (source), result, &error);
  CcLowDisk *self = user_data;

  if (home && !g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
    self->home_asked = FALSE;
  if (info == NULL)
    {
      g_debug ("low disk: %s", error->message);
      g_error_free (error);
      return;
    }
  if (!g_file_info_get_attribute_boolean (info, G_FILE_ATTRIBUTE_FILESYSTEM_READONLY))
    {
      guint64 size = g_file_info_get_attribute_uint64 (info, G_FILE_ATTRIBUTE_FILESYSTEM_SIZE);
      guint64 free = g_file_info_get_attribute_uint64 (info, G_FILE_ATTRIBUTE_FILESYSTEM_FREE);

      if (cc_low_disk_should_tell (home ? &self->home : &self->system, size, free, g_get_monotonic_time ()))
        tell (self, free, home);
    }
  g_object_unref (info);
}

static void
on_system (GObject *source, GAsyncResult *result, gpointer user_data)
{
  looked_at (source, result, user_data, FALSE);
}

static void
on_home (GObject *source, GAsyncResult *result, gpointer user_data)
{
  looked_at (source, result, user_data, TRUE);
}

static void
on_home_drive (GObject *source, GAsyncResult *result, gpointer user_data)
{
  CcLowDisk *self = user_data;
  GError *error = NULL;
  GFileInfo *info = g_file_query_info_finish (G_FILE (source), result, &error);
  GFileInfo *system;
  GFile *root;

  if (info == NULL)
    {
      /* Cancelled: the object is gone. */
      if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
        self->home_asked = FALSE;
      g_error_free (error);
      return;
    }
  /* The system's own drive never waits for a network. */
  root = g_file_new_for_path ("/");
  system = g_file_query_info (root, G_FILE_ATTRIBUTE_ID_FILESYSTEM, G_FILE_QUERY_INFO_NONE, NULL, NULL);
  if (system != NULL
      && g_strcmp0 (g_file_info_get_attribute_string (info, G_FILE_ATTRIBUTE_ID_FILESYSTEM),
                    g_file_info_get_attribute_string (system, G_FILE_ATTRIBUTE_ID_FILESYSTEM)) != 0)
    g_file_query_filesystem_info_async (G_FILE (source), ATTRIBUTES, G_PRIORITY_LOW, self->cancellable, on_home, self);
  else
    self->home_asked = FALSE;
  g_clear_object (&system);
  g_object_unref (root);
  g_object_unref (info);
}

/* Each question goes to a thread of GIO: a home folder on a network that hangs must not hold the panel. Its thread waits
 * then, so it is not asked again before it answered: one more thread a minute would take them all. */
static gboolean
look (gpointer user_data)
{
  CcLowDisk *self = user_data;
  GFile *root = g_file_new_for_path ("/");
  GFile *home = g_file_new_for_path (g_get_home_dir ());

  g_file_query_filesystem_info_async (root, ATTRIBUTES, G_PRIORITY_LOW, self->cancellable, on_system, self);
  if (!self->home_asked)
    {
      self->home_asked = TRUE;
      g_file_query_info_async (home, G_FILE_ATTRIBUTE_ID_FILESYSTEM, G_FILE_QUERY_INFO_NONE, G_PRIORITY_LOW,
                               self->cancellable, on_home_drive, self);
    }
  g_object_unref (root);
  g_object_unref (home);
  return G_SOURCE_CONTINUE;
}

static void
on_bus (GObject *source, GAsyncResult *result, gpointer user_data)
{
  CcLowDisk *self;
  GDBusConnection *bus = g_bus_get_finish (result, NULL);

  if (bus == NULL)
    return; /* also when cancelled */
  self = user_data;
  self->bus = bus;
  self->subscription = g_dbus_connection_signal_subscribe (bus, NOTIFICATIONS, NOTIFICATIONS, "ActionInvoked",
                                                           NOTIFICATIONS_PATH, NULL, G_DBUS_SIGNAL_FLAGS_NONE, on_action,
                                                           self, NULL);
}

static void
cc_low_disk_dispose (GObject *object)
{
  CcLowDisk *self = CC_LOW_DISK (object);

  g_clear_handle_id (&self->timer, g_source_remove);
  if (self->cancellable != NULL)
    g_cancellable_cancel (self->cancellable);
  g_clear_object (&self->cancellable);
  if (self->subscription != 0)
    g_dbus_connection_signal_unsubscribe (self->bus, self->subscription);
  self->subscription = 0;
  g_clear_object (&self->bus);
  G_OBJECT_CLASS (cc_low_disk_parent_class)->dispose (object);
}

static void
cc_low_disk_class_init (CcLowDiskClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_low_disk_dispose;
}

static void
cc_low_disk_init (CcLowDisk *self)
{
  self->cancellable = g_cancellable_new ();
  self->timer = g_timeout_add_seconds (LOOK_SECONDS, look, self);
  g_bus_get (G_BUS_TYPE_SESSION, self->cancellable, on_bus, self);
}

GObject *
cc_low_disk_new (void)
{
  return g_object_new (CC_TYPE_LOW_DISK, NULL);
}
