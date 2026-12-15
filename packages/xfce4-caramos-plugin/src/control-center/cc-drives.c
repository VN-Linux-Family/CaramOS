/*
 * CaramOS Control Center for the Xfce panel: USB drives and memory cards.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <string.h>

#include "cc-drives.h"
#include "cc-text.h"
#include "cc-weak.h"

enum
{
  SIGNAL_CHANGED,
  SIGNAL_REMOVED,
  SIGNAL_WRITING,
  N_SIGNALS
};
static guint signals[N_SIGNALS];

/* Tests give the drives. */
static GList *(*drive_source) (void);

void
cc_drives_backend_set_source (GList *(*source) (void))
{
  drive_source = source;
}

void
cc_removable_free (CcRemovable *removable)
{
  if (removable == NULL)
    return;
  g_free (removable->key);
  g_free (removable->name);
  g_free (removable->icon);
  g_strfreev (removable->mounts);
  g_free (removable);
}

struct _CcDrivesBackend
{
  GObject parent;
  GHashTable *busy; /* keys of the drives being removed */
  GVolumeMonitor *monitor; /* NULL until the idle has run (or for good when a test gives the drives) */
  GCancellable *cancellable;
  guint idle_id;
  gboolean ready; /* the first list can be made */
};

G_DEFINE_FINAL_TYPE (CcDrivesBackend, cc_drives_backend, G_TYPE_OBJECT)

gboolean
cc_drive_listed (GDrive *drive)
{
  char *device = g_drive_get_identifier (drive, G_DRIVE_IDENTIFIER_KIND_UNIX_DEVICE);
  gboolean listed = g_drive_is_removable (drive) && g_drive_has_volumes (drive)
                    && (g_drive_can_stop (drive) || g_drive_can_eject (drive))
                    && !(device != NULL && g_str_has_prefix (device, "/dev/sr"));

  g_free (device);
  return listed;
}

static char *
drive_key (GDrive *drive)
{
  char *device = g_drive_get_identifier (drive, G_DRIVE_IDENTIFIER_KIND_UNIX_DEVICE);

  if (device != NULL && *device != '\0')
    return device;
  g_free (device);
  device = g_drive_get_name (drive);
  return device != NULL ? device : g_strdup ("");
}

/* The first symbolic name of the drive's icon, else a generic one. */
static char *
symbolic_icon (GDrive *drive)
{
  GIcon *icon = g_drive_get_symbolic_icon (drive);
  char *name = NULL;

  if (G_IS_THEMED_ICON (icon))
    {
      const char *const *names = g_themed_icon_get_names (G_THEMED_ICON (icon));

      for (; names != NULL && *names != NULL && name == NULL; names++)
        if (g_str_has_suffix (*names, "-symbolic"))
          name = g_strdup (*names);
    }
  g_clear_object (&icon);
  return name != NULL ? name : g_strdup ("drive-removable-media-symbolic");
}

/* The drives the user can unplug: a list of references. */
static GList *
listed_drives (CcDrivesBackend *self)
{
  GList *all, *kept = NULL;

  /* Nothing is listed before the monitor is started: see start_monitor. */
  if (!self->ready)
    return NULL;
  all = drive_source != NULL ? drive_source () : g_volume_monitor_get_connected_drives (self->monitor);

  for (GList *item = all; item != NULL; item = item->next)
    if (cc_drive_listed (item->data))
      kept = g_list_prepend (kept, g_object_ref (item->data));
  g_list_free_full (all, g_object_unref);
  return g_list_reverse (kept);
}

/* The listed drive with KEY (a new reference), or NULL. */
static GDrive *
find_drive (CcDrivesBackend *self, const char *key)
{
  GList *drives = listed_drives (self);
  GDrive *found = NULL;

  for (GList *item = drives; item != NULL && found == NULL; item = item->next)
    {
      char *other = drive_key (item->data);

      if (strcmp (other, key) == 0)
        found = g_object_ref (item->data);
      g_free (other);
    }
  g_list_free_full (drives, g_object_unref);
  return found;
}

static CcRemovable *
removable_of (CcDrivesBackend *self, GDrive *drive)
{
  GList *volumes = g_drive_get_volumes (drive);
  CcRemovable *removable = g_new0 (CcRemovable, 1);
  GPtrArray *names = g_ptr_array_new_with_free_func (g_free);
  GPtrArray *mounts = g_ptr_array_new_with_free_func (g_free);
  char *label = g_drive_get_name (drive);

  for (GList *item = volumes; item != NULL; item = item->next)
    {
      GMount *mount = g_volume_get_mount (item->data);

      g_ptr_array_add (names, g_volume_get_name (item->data));
      if (mount != NULL)
        {
          GFile *root = g_mount_get_root (mount);

          g_ptr_array_add (mounts, g_file_get_uri (root));
          g_object_unref (root);
          g_object_unref (mount);
        }
    }
  g_ptr_array_add (names, NULL);
  g_ptr_array_add (mounts, NULL);
  removable->key = drive_key (drive);
  removable->name = cc_drive_name (label, (char **) names->pdata);
  removable->icon = symbolic_icon (drive);
  removable->mounts = (char **) g_ptr_array_free (mounts, FALSE);
  removable->busy = g_hash_table_contains (self->busy, removable->key);
  g_ptr_array_free (names, TRUE);
  g_free (label);
  g_list_free_full (volumes, g_object_unref);
  return removable;
}

GPtrArray *
cc_drives_backend_drives (CcDrivesBackend *self)
{
  GPtrArray *result = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_removable_free);
  GList *drives = listed_drives (self);

  for (GList *item = drives; item != NULL; item = item->next)
    g_ptr_array_add (result, removable_of (self, item->data));
  g_list_free_full (drives, g_object_unref);
  return result;
}

/* ---- opening ---- */

typedef struct
{
  GWeakRef weak;
  CcDrivesOpenFunc func;
  gpointer user_data;
} OpenData;

static void
mounted (GObject *source, GAsyncResult *result, gpointer user_data)
{
  OpenData *data = user_data;
  CcDrivesBackend *self = g_weak_ref_get (&data->weak);
  GError *error = NULL;

  if (!g_volume_mount_finish (G_VOLUME (source), result, &error))
    {
      if (self != NULL)
        {
          char *name = g_volume_get_name (G_VOLUME (source));

          g_info ("could not mount %s: %s", name, error->message);
          g_free (name);
        }
      g_error_free (error);
    }
  else if (self != NULL)
    {
      GMount *mount = g_volume_get_mount (G_VOLUME (source));

      if (mount != NULL)
        {
          GFile *root = g_mount_get_root (mount);
          char *uri = g_file_get_uri (root);

          data->func (uri, data->user_data);
          g_free (uri);
          g_object_unref (root);
          g_object_unref (mount);
        }
    }
  g_clear_object (&self);
  g_weak_ref_clear (&data->weak);
  g_free (data);
}

void
cc_drives_backend_open (CcDrivesBackend *self, const char *key, CcDrivesOpenFunc func, gpointer user_data,
                        GtkWindow *parent)
{
  GDrive *drive = find_drive (self, key);
  GList *volumes;
  GVolume *to_mount = NULL;
  char *uri = NULL;

  if (drive == NULL)
    return;
  volumes = g_drive_get_volumes (drive);
  for (GList *item = volumes; item != NULL && uri == NULL; item = item->next)
    {
      GMount *mount = g_volume_get_mount (item->data);

      if (mount != NULL)
        {
          GFile *root = g_mount_get_root (mount);

          uri = g_file_get_uri (root);
          g_object_unref (root);
          g_object_unref (mount);
        }
    }
  if (uri != NULL)
    func (uri, user_data);
  else
    {
      for (GList *item = volumes; item != NULL && to_mount == NULL; item = item->next)
        if (g_volume_can_mount (item->data))
          to_mount = item->data;
      if (to_mount != NULL)
        {
          OpenData *data = g_new0 (OpenData, 1);
          GMountOperation *operation = gtk_mount_operation_new (parent);

          g_weak_ref_init (&data->weak, self);
          data->func = func;
          data->user_data = user_data;
          g_volume_mount (to_mount, G_MOUNT_MOUNT_NONE, operation, self->cancellable, mounted, data);
          g_object_unref (operation);
        }
    }
  g_free (uri);
  g_list_free_full (volumes, g_object_unref);
  g_object_unref (drive);
}

/* ---- removing ---- */

typedef struct
{
  GWeakRef weak;
  char *name;
} ProgressData;

static void
free_progress (gpointer user_data, GClosure *closure)
{
  ProgressData *data = user_data;

  g_weak_ref_clear (&data->weak);
  g_free (data->name);
  g_free (data);
}

/* GIO says so when the last files take longer than a moment to write, and again (0 bytes left) when done. */
static void
on_progress (GMountOperation *operation, const char *message, gint64 time_left, gint64 bytes_left, gpointer user_data)
{
  ProgressData *data = user_data;
  CcDrivesBackend *self;

  if (bytes_left <= 0)
    return;
  self = g_weak_ref_get (&data->weak);
  if (self != NULL)
    {
      g_signal_emit (self, signals[SIGNAL_WRITING], 0, data->name);
      g_object_unref (self);
    }
}

typedef struct
{
  GWeakRef weak;
  char *key;
  char *name;
  gboolean stop;
} RemoveData;

static void
removed (GObject *source, GAsyncResult *result, gpointer user_data)
{
  RemoveData *data = user_data;
  CcDrivesBackend *self = g_weak_ref_get (&data->weak);
  GError *error = NULL;
  gboolean ok = data->stop ? g_drive_stop_finish (G_DRIVE (source), result, &error)
                           : g_drive_eject_with_operation_finish (G_DRIVE (source), result, &error);

  if (self != NULL)
    {
      g_hash_table_remove (self->busy, data->key);
      if (!ok)
        {
          g_info ("could not remove %s: %s", data->name, error->message);
          if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_FAILED_HANDLED))
            g_signal_emit (self, signals[SIGNAL_REMOVED], 0, data->name, FALSE, error->message);
        }
      else
        g_signal_emit (self, signals[SIGNAL_REMOVED], 0, data->name, TRUE, "");
      g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
      g_object_unref (self);
    }
  g_clear_error (&error);
  g_weak_ref_clear (&data->weak);
  g_free (data->key);
  g_free (data->name);
  g_free (data);
}

void
cc_drives_backend_remove (CcDrivesBackend *self, const char *key, GtkWindow *parent)
{
  GDrive *drive = find_drive (self, key);
  GMountOperation *operation;
  ProgressData *progress;
  RemoveData *data;
  CcRemovable *item;

  if (drive == NULL)
    return;
  if (g_hash_table_contains (self->busy, key))
    {
      g_object_unref (drive);
      return;
    }
  item = removable_of (self, drive);
  operation = gtk_mount_operation_new (parent);
  progress = g_new0 (ProgressData, 1);
  g_weak_ref_init (&progress->weak, self);
  progress->name = g_strdup (item->name);
  g_signal_connect_data (operation, "show-unmount-progress", G_CALLBACK (on_progress), progress,
                         free_progress, 0);
  data = g_new0 (RemoveData, 1);
  g_weak_ref_init (&data->weak, self);
  data->key = g_strdup (key);
  data->name = g_strdup (item->name);
  data->stop = g_drive_can_stop (drive);
  cc_removable_free (item);
  g_hash_table_add (self->busy, g_strdup (key));
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
  if (data->stop)
    g_drive_stop (drive, G_MOUNT_UNMOUNT_NONE, operation, self->cancellable, removed, data);
  else
    g_drive_eject_with_operation (drive, G_MOUNT_UNMOUNT_NONE, operation, self->cancellable, removed, data);
  g_object_unref (operation);
  g_object_unref (drive);
}

/* ---- the object ---- */

static void
on_monitor_event (CcDrivesBackend *self, gpointer thing, GVolumeMonitor *monitor)
{
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
}

static const char *const MONITOR_SIGNALS[] = { "drive-connected", "drive-disconnected", "drive-changed",
                                               "volume-added",    "volume-removed",     "volume-changed",
                                               "mount-added",     "mount-removed",      "mount-changed" };

/* The first g_volume_monitor_get of a process loads gvfs's remote monitors (udisks2, MTP, gphoto2, AFC, GOA), which
 * make synchronous D-Bus calls, and so it must not run while the panel starts: it runs from a low-priority idle, after
 * the panel has painted. Tests that give the drives need no monitor. */
static gboolean
start_monitor (gpointer data)
{
  CcDrivesBackend *self = data;

  self->idle_id = 0;
  if (drive_source == NULL)
    {
      self->monitor = g_volume_monitor_get ();
      for (guint i = 0; i < G_N_ELEMENTS (MONITOR_SIGNALS); i++)
        g_signal_connect_swapped (self->monitor, MONITOR_SIGNALS[i], G_CALLBACK (on_monitor_event), self);
    }
  self->ready = TRUE;
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
  return G_SOURCE_REMOVE;
}

gboolean
cc_drives_backend_ready (CcDrivesBackend *self)
{
  return self->ready;
}

gboolean
cc_drives_backend_has_monitor (CcDrivesBackend *self)
{
  return self->monitor != NULL;
}

static void
cc_drives_backend_dispose (GObject *object)
{
  CcDrivesBackend *self = CC_DRIVES_BACKEND (object);

  if (self->idle_id != 0)
    g_source_remove (self->idle_id);
  self->idle_id = 0;
  /* A removal that still runs is cancelled; its answer finds no object any more. */
  g_cancellable_cancel (self->cancellable);
  if (self->monitor != NULL)
    g_signal_handlers_disconnect_by_data (self->monitor, self);
  g_clear_object (&self->monitor);
  G_OBJECT_CLASS (cc_drives_backend_parent_class)->dispose (object);
}

static void
cc_drives_backend_finalize (GObject *object)
{
  CcDrivesBackend *self = CC_DRIVES_BACKEND (object);

  g_hash_table_unref (self->busy);
  g_clear_object (&self->cancellable);
  G_OBJECT_CLASS (cc_drives_backend_parent_class)->finalize (object);
}

static void
cc_drives_backend_class_init (CcDrivesBackendClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_drives_backend_dispose;
  G_OBJECT_CLASS (klass)->finalize = cc_drives_backend_finalize;
  signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 0);
  signals[SIGNAL_REMOVED] = g_signal_new ("removed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 3, G_TYPE_STRING, G_TYPE_BOOLEAN, G_TYPE_STRING);
  signals[SIGNAL_WRITING] = g_signal_new ("writing", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 1, G_TYPE_STRING);
}

static void
cc_drives_backend_init (CcDrivesBackend *self)
{
  self->busy = g_hash_table_new_full (g_str_hash, g_str_equal, g_free, NULL);
  self->cancellable = g_cancellable_new ();
  self->idle_id = g_idle_add_full (G_PRIORITY_LOW, start_monitor, self, NULL);
}

CcDrivesBackend *
cc_drives_backend_new (void)
{
  return g_object_new (CC_TYPE_DRIVES_BACKEND, NULL);
}
