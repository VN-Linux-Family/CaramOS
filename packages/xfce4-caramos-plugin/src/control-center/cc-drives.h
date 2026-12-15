/*
 * CaramOS Control Center for the Xfce panel: USB drives and memory cards.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * What is plugged in, and Safely remove (ticket H-1195). Safely remove does what Files' "Safely Remove Drive" does:
 * it finishes writing, unmounts every partition of the drive and powers it off (else ejects it), through GIO and
 * udisks2; a notification then says it can be unplugged. A drive something still uses is not removed: GTK's own
 * dialog names the programs, and offers to remove it anyway.
 *
 * Listed: the drives the user can unplug (GIO's removable drives that can be powered off or ejected), with at least
 * one partition. Disk drives inside the computer, and CD/DVD drives, which eject from Files, are not.
 *
 * Signals: "changed" (the list or a mount changed), "removed" (name, ok, error: a drive was removed, or could not
 * be), "writing" (name: the last files take a while to write, do not unplug it yet).
 */

#ifndef CC_DRIVES_H
#define CC_DRIVES_H

#include <gio/gio.h>
#include <gtk/gtk.h>

typedef struct
{
  char *key;      /* the same for as long as the drive is plugged in */
  char *name;     /* what Files calls it: the partition's name, else the drive's */
  char *icon;     /* a symbolic icon name */
  char **mounts;  /* NULL-terminated: the URIs of its mounted partitions */
  gboolean busy;  /* being removed */
} CcRemovable;

void cc_removable_free (CcRemovable *removable);

#define CC_TYPE_DRIVES_BACKEND (cc_drives_backend_get_type ())
G_DECLARE_FINAL_TYPE (CcDrivesBackend, cc_drives_backend, CC, DRIVES_BACKEND, GObject)

CcDrivesBackend *cc_drives_backend_new (void);

/* Whether the user can unplug this drive: removable, with partitions, and it can be powered off or ejected; not a
 * CD/DVD drive. */
gboolean cc_drive_listed (GDrive *drive);

/* The volume monitor starts from a low-priority idle after the object is made (its first start in a process makes
 * synchronous D-Bus calls): until then the list is empty, and "changed" is emitted once it is ready. */
gboolean cc_drives_backend_ready (CcDrivesBackend *self);
/* TRUE once a real volume monitor was created (never when a test gives the drives). */
gboolean cc_drives_backend_has_monitor (CcDrivesBackend *self);

/* The drives to list now, a GPtrArray of CcRemovable (new on each call). */
GPtrArray *cc_drives_backend_drives (CcDrivesBackend *self);

typedef void (*CcDrivesOpenFunc) (const char *uri, gpointer user_data);

/* Gives FUNC the URI of the drive's first partition, mounting it first when it is not mounted (CaramOS Xfce does not
 * mount drives by itself: Files does, when it is open). PARENT (may be NULL) is the window of a password dialog.
 * FUNC is not called when the drive is gone or cannot be mounted, or when the object is gone by then. */
void cc_drives_backend_open (CcDrivesBackend *self, const char *key, CcDrivesOpenFunc func, gpointer user_data,
                             GtkWindow *parent);

/* Safely removes the drive: unmounts its partitions, then powers it off (or ejects it). Does nothing for an unknown
 * drive or one being removed. */
void cc_drives_backend_remove (CcDrivesBackend *self, const char *key, GtkWindow *parent);

/* Tests give the drives instead of the volume monitor's: SOURCE returns a list of references (g_list_free_full with
 * g_object_unref); NULL puts the monitor back. */
void cc_drives_backend_set_source (GList *(*source) (void));

#endif
