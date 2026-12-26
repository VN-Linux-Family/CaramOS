/*
 * CaramOS Control Center for the Xfce panel: tests of brightness, DDC, drives and tray icons.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The helpers (the backlight helper, pkexec, caramos-ddc) are small shell scripts in a temporary folder that log
 * their arguments; the objects take their paths in a test-only constructor, and pkexec is found through PATH. The
 * drives are fake GDrive objects given through cc_drives_backend_set_source. The tests of the tray icons need a
 * display (they skip without one); the others do not.
 */

#include <gio/gio.h>
#include <glib/gstdio.h>
#include <gtk/gtk.h>
#include <stdarg.h>
#include <string.h>

#include "cc-brightness.h"
#include "cc-ddc.h"
#include "cc-drives.h"
#include "cc-tray-icons.h"
#include "cc-util.h"

static gboolean have_display;

static char *tmp_root;

static char *
under_root (const char *name)
{
  return g_build_filename (tmp_root, name, NULL);
}

static void
remove_tree (const char *path)
{
  GDir *dir = g_dir_open (path, 0, NULL);
  const char *name;

  if (dir != NULL)
    {
      while ((name = g_dir_read_name (dir)) != NULL)
        {
          char *child = g_build_filename (path, name, NULL);

          remove_tree (child);
          g_free (child);
        }
      g_dir_close (dir);
    }
  g_remove (path);
}

static void
make_root (void)
{
  GError *error = NULL;

  tmp_root = g_dir_make_tmp ("cc-hardware-XXXXXX", &error);
  g_assert_no_error (error);
}

static void
drop_root (void)
{
  remove_tree (tmp_root);
  g_clear_pointer (&tmp_root, g_free);
}

/* A script NAME in the temporary root with BODY; its path. */
static char *
make_script (const char *name, const char *body)
{
  char *path = under_root (name);
  char *text = g_strdup_printf ("#!/bin/sh\n%s\n", body);
  GError *error = NULL;

  g_file_set_contents (path, text, -1, &error);
  g_assert_no_error (error);
  g_assert_cmpint (g_chmod (path, 0755), ==, 0);
  g_free (text);
  return path;
}

static char *
read_file (const char *name)
{
  char *path = under_root (name);
  char *text = NULL;

  if (!g_file_get_contents (path, &text, NULL, NULL))
    text = g_strdup ("");
  g_free (path);
  return text;
}

#define PUMP_UNTIL(expr) \
  G_STMT_START \
  { \
    gint64 end_ = g_get_monotonic_time () + 30 * G_USEC_PER_SEC; \
    while (!(expr) && g_get_monotonic_time () < end_) \
      g_main_context_iteration (NULL, FALSE); \
    g_assert_true (expr); \
  } \
  G_STMT_END

static void
pump (int ms)
{
  gint64 end = g_get_monotonic_time () + ms * 1000;

  while (g_get_monotonic_time () < end)
    {
      g_main_context_iteration (NULL, FALSE);
      g_usleep (2000);
    }
}

/* ---- brightness ---- */

static double read_fraction = 99;
static int read_calls;
/* How often a read's DESTROY ran: exactly once for each read, whether FUNC was called or not. */
static int destroy_calls;

static void
count_destroy (gpointer data)
{
  destroy_calls++;
}

static void
on_read (double fraction, gpointer data)
{
  read_fraction = fraction;
  read_calls++;
}

/* Puts the folder of fake programs (pkexec: logs its arguments, takes a moment) first on PATH. */
static void
install_fake_pkexec (void)
{
  char *bin = under_root ("bin");
  char *script = g_strdup_printf ("echo \"$@\" >> %s/pkexec.log; sleep 0.3", tmp_root);
  char *path, *old = g_strdup (g_getenv ("PATH"));

  g_assert_cmpint (g_mkdir_with_parents (bin, 0700), ==, 0);
  g_free (make_script ("bin/pkexec", script));
  path = g_strdup_printf ("%s:%s", bin, old);
  g_setenv ("PATH", path, TRUE);
  g_free (path);
  g_free (old);
  g_free (script);
  g_free (bin);
}

/* A brightness object with a backlight folder (with a device in it when DEVICE) and a helper made from HELPER_BODY
 * (NULL: no helper installed). */
static CcBrightness *
make_brightness (gboolean device, const char *helper_body)
{
  char *backlight = under_root ("backlight");
  char *helper = under_root ("helper");
  CcBrightness *brightness;

  g_assert_cmpint (g_mkdir_with_parents (backlight, 0700), ==, 0);
  if (device)
    {
      char *dir = g_build_filename (backlight, "intel_backlight", NULL);

      g_assert_cmpint (g_mkdir_with_parents (dir, 0700), ==, 0);
      g_free (dir);
    }
  if (helper_body != NULL)
    g_free (make_script ("helper", helper_body));
  read_calls = 0;
  read_fraction = 99;
  brightness = cc_brightness_new_with_paths (helper, backlight);
  g_free (backlight);
  g_free (helper);
  return brightness;
}

#define GOOD_HELPER "case \"$1\" in --get-max-brightness) echo 255;; --get-brightness) echo 100;; esac"

static void
test_brightness_read_and_set (void)
{
  CcBrightness *brightness;
  char *log, *expected;

  make_root ();
  install_fake_pkexec ();
  brightness = make_brightness (TRUE, GOOD_HELPER);
  g_assert_false (cc_brightness_available (brightness));
  cc_brightness_set (brightness, 0.5); /* not available: nothing runs */
  cc_brightness_read_async (brightness, on_read, NULL, NULL);
  g_assert_cmpint (read_calls, ==, 0); /* never before it returns */
  PUMP_UNTIL (read_calls == 1);
  g_assert_cmpfloat_with_epsilon (read_fraction, 100.0 / 255.0, 1e-9);
  g_assert_true (cc_brightness_available (brightness));
  g_assert_cmpint (cc_brightness_maximum (brightness), ==, 255);
  g_assert_cmpint (cc_brightness_level (brightness), ==, 100);

  /* Three values while the first runs: the first goes out, the last one waits and wins, the middle one is dropped.
   * 0.5 of 255 is 127.5, which goes to the even 128 as Python's round does; 0 is raised to 5 % (12.75, 13). */
  cc_brightness_set (brightness, 0.5);
  cc_brightness_set (brightness, 0.9);
  cc_brightness_set (brightness, 0.0);
  PUMP_UNTIL (cc_brightness_level (brightness) == 13);
  log = read_file ("pkexec.log");
  expected = g_strdup_printf ("%s/helper --set-brightness 128\n%s/helper --set-brightness 13\n", tmp_root, tmp_root);
  g_assert_cmpstr (log, ==, expected);
  g_free (log);
  g_free (expected);

  /* Never above the maximum, and at least level 1. */
  cc_brightness_set (brightness, 7.0);
  PUMP_UNTIL (cc_brightness_level (brightness) == 255);
  g_object_unref (brightness);
  drop_root ();
}

static void
test_brightness_unavailable (void)
{
  CcBrightness *brightness;

  make_root ();
  /* No helper. */
  brightness = make_brightness (TRUE, NULL);
  cc_brightness_read_async (brightness, on_read, NULL, NULL);
  PUMP_UNTIL (read_calls == 1);
  g_assert_cmpfloat (read_fraction, <, 0);
  g_assert_false (cc_brightness_available (brightness));
  g_object_unref (brightness);
  drop_root ();

  /* A helper, but no backlight (a desktop). */
  make_root ();
  brightness = make_brightness (FALSE, GOOD_HELPER);
  cc_brightness_read_async (brightness, on_read, NULL, NULL);
  PUMP_UNTIL (read_calls == 1);
  g_assert_cmpfloat (read_fraction, <, 0);
  g_object_unref (brightness);
  drop_root ();

  /* A maximum that is not a number. */
  make_root ();
  brightness = make_brightness (TRUE, "echo none");
  cc_brightness_read_async (brightness, on_read, NULL, NULL);
  PUMP_UNTIL (read_calls == 1);
  g_assert_cmpfloat (read_fraction, <, 0);
  g_assert_false (cc_brightness_available (brightness));
  g_object_unref (brightness);
  drop_root ();
}

/* An object that is gone before the helper answers never calls back (and the answer touches nothing freed). */
static void
test_brightness_disposed_while_running (void)
{
  CcBrightness *brightness;

  make_root ();
  install_fake_pkexec ();
  brightness = make_brightness (TRUE, GOOD_HELPER);
  destroy_calls = 0;
  cc_brightness_read_async (brightness, on_read, NULL, count_destroy);
  g_object_unref (brightness);
  pump (500);
  g_assert_cmpint (read_calls, ==, 0);
  g_assert_cmpint (destroy_calls, ==, 1); /* the caller's data is freed all the same */

  brightness = make_brightness (TRUE, GOOD_HELPER);
  cc_brightness_read_async (brightness, on_read, NULL, NULL);
  PUMP_UNTIL (read_calls == 1);
  cc_brightness_set (brightness, 0.5);
  cc_brightness_set (brightness, 0.6);
  g_object_unref (brightness);
  pump (800);
  drop_root ();
}

/* ---- DDC ---- */

static int ddc_calls;
static guint ddc_shown;
static int ddc_first_bus;
static double ddc_first_fraction;

static void
on_ddc_read (GPtrArray *displays, gpointer data)
{
  ddc_calls++;
  ddc_shown = displays->len;
  if (displays->len > 0)
    {
      CcDdcDisplay *first = g_ptr_array_index (displays, 0);

      ddc_first_bus = first->bus;
      ddc_first_fraction = first->fraction;
    }
}

#define DDC_HELPER \
  "case \"$1\" in list) echo '[{\"bus\":4,\"name\":\"DELL\",\"brightness\":30,\"max\":100}," \
  "{\"bus\":9,\"brightness\":5,\"max\":10}]';;" \
  " set) echo \"start $2 $3 $4\" >> " "%s/ddc.log; sleep 0.3; echo \"end $2\" >> %s/ddc.log;; esac"

static char *
ddc_helper (void)
{
  char *body = g_strdup_printf (DDC_HELPER, tmp_root, tmp_root);
  char *path = make_script ("caramos-ddc", body);

  g_free (body);
  return path;
}

/* The lines of the log that mention BUS (its starts and ends), in order. */
static char *
ddc_log_of (int bus)
{
  char *log = read_file ("ddc.log");
  char **lines = g_strsplit (log, "\n", -1);
  GString *kept = g_string_new ("");
  char *tail = g_strdup_printf (" %d", bus), *end = g_strdup_printf ("end %d", bus);

  for (char **line = lines; *line != NULL; line++)
    if (g_str_has_prefix (*line, "start") ? g_str_has_prefix (*line + 5, tail) : strcmp (*line, end) == 0)
      g_string_append_printf (kept, "%s\n", *line);
  g_strfreev (lines);
  g_free (log);
  g_free (tail);
  g_free (end);
  return g_string_free (kept, FALSE);
}

static void
test_ddc_read_and_last_value_wins (void)
{
  CcDdc *ddc;
  char *helper, *log;
  CcDdcDisplay first = { 4, (char *) "DELL", 0.3, 100 }, second = { 9, (char *) "", 0.5, 10 };

  make_root ();
  helper = ddc_helper ();
  ddc = cc_ddc_new_with_helper (helper);
  g_assert_true (cc_ddc_available (ddc));
  g_assert_false (cc_ddc_busy (ddc, 4));
  ddc_calls = 0;
  cc_ddc_read_async (ddc, on_ddc_read, NULL, NULL);
  cc_ddc_read_async (ddc, on_ddc_read, NULL, NULL); /* a listing runs: ignored */
  PUMP_UNTIL (ddc_calls >= 1);
  pump (100);
  g_assert_cmpint (ddc_calls, ==, 1);
  g_assert_cmpuint (ddc_shown, ==, 2);
  g_assert_cmpint (ddc_first_bus, ==, 4);
  g_assert_cmpfloat_with_epsilon (ddc_first_fraction, 0.3, 1e-9);
  cc_ddc_read_async (ddc, on_ddc_read, NULL, NULL); /* the next listing is welcome */
  PUMP_UNTIL (ddc_calls == 2);

  /* One write at a time for each monitor, the last value wins; another monitor goes on at the same time. */
  cc_ddc_set (ddc, &first, 0.5);
  g_assert_true (cc_ddc_busy (ddc, 4));
  g_assert_false (cc_ddc_busy (ddc, 9));
  cc_ddc_set (ddc, &first, 0.2);
  cc_ddc_set (ddc, &first, 0.9);
  cc_ddc_set (ddc, &second, 0.125);
  g_assert_true (cc_ddc_busy (ddc, 9));
  PUMP_UNTIL (!cc_ddc_busy (ddc, 4) && !cc_ddc_busy (ddc, 9));
  log = ddc_log_of (4);
  g_assert_cmpstr (log, ==, "start 4 50 100\nend 4\nstart 4 90 100\nend 4\n");
  g_free (log);
  log = ddc_log_of (9);
  g_assert_cmpstr (log, ==, "start 9 12 10\nend 9\n"); /* round (12.5), to the even one */
  g_free (log);
  g_object_unref (ddc);
  g_free (helper);
  drop_root ();
}

static void
test_ddc_without_helper_and_disposed (void)
{
  CcDdc *ddc;
  char *helper, *missing;

  make_root ();
  missing = under_root ("not-there");
  ddc = cc_ddc_new_with_helper (missing);
  g_assert_false (cc_ddc_available (ddc));
  ddc_calls = 0;
  destroy_calls = 0;
  cc_ddc_read_async (ddc, on_ddc_read, NULL, count_destroy);
  g_assert_cmpint (destroy_calls, ==, 1); /* nothing started: freed at once */
  pump (200);
  g_assert_cmpint (ddc_calls, ==, 0);
  g_object_unref (ddc);

  /* Gone before the helper answers, with a write running. */
  helper = ddc_helper ();
  ddc = cc_ddc_new_with_helper (helper);
  destroy_calls = 0;
  cc_ddc_read_async (ddc, on_ddc_read, NULL, count_destroy);
  g_object_unref (ddc);
  pump (500);
  g_assert_cmpint (ddc_calls, ==, 0);
  g_assert_cmpint (destroy_calls, ==, 1);
  ddc = cc_ddc_new_with_helper (helper);
  {
    CcDdcDisplay display = { 4, (char *) "", 0.3, 100 };

    cc_ddc_set (ddc, &display, 0.5);
    cc_ddc_set (ddc, &display, 0.6);
  }
  g_object_unref (ddc);
  pump (900);
  g_free (helper);
  g_free (missing);
  drop_root ();
}

/* ---- drives ---- */

static gpointer
copy_ref (gconstpointer object, gpointer data)
{
  return g_object_ref ((gpointer) object);
}

/* A mount, a volume and a drive that are just enough for the backend. */
typedef struct
{
  GObject parent;
  GFile *root;
} FakeMount;
typedef struct
{
  GObjectClass parent_class;
} FakeMountClass;

static GFile *
fake_mount_get_root (GMount *mount)
{
  return g_object_ref (((FakeMount *) mount)->root);
}

static void
fake_mount_iface_init (GMountIface *iface)
{
  iface->get_root = fake_mount_get_root;
}

G_DEFINE_TYPE_WITH_CODE (FakeMount, fake_mount, G_TYPE_OBJECT, G_IMPLEMENT_INTERFACE (G_TYPE_MOUNT, fake_mount_iface_init))

static void
fake_mount_finalize (GObject *object)
{
  g_clear_object (&((FakeMount *) object)->root);
  G_OBJECT_CLASS (fake_mount_parent_class)->finalize (object);
}

static void
fake_mount_class_init (FakeMountClass *klass)
{
  G_OBJECT_CLASS (klass)->finalize = fake_mount_finalize;
}

static void
fake_mount_init (FakeMount *self)
{
}

typedef struct
{
  GObject parent;
  char *name;
  FakeMount *mount; /* NULL: not mounted */
  int mount_calls;
} FakeVolume;
typedef struct
{
  GObjectClass parent_class;
} FakeVolumeClass;

static char *
fake_volume_get_name (GVolume *volume)
{
  return g_strdup (((FakeVolume *) volume)->name);
}

static GMount *
fake_volume_get_mount (GVolume *volume)
{
  FakeVolume *self = (FakeVolume *) volume;

  return self->mount != NULL ? g_object_ref (G_MOUNT (self->mount)) : NULL;
}

static gboolean
fake_volume_can_mount (GVolume *volume)
{
  return TRUE;
}

static void
fake_volume_mount (GVolume *volume, GMountMountFlags flags, GMountOperation *operation, GCancellable *cancellable,
                   GAsyncReadyCallback callback, gpointer user_data)
{
  FakeVolume *self = (FakeVolume *) volume;
  GTask *task = g_task_new (volume, cancellable, callback, user_data);

  self->mount_calls++;
  self->mount = g_object_new (fake_mount_get_type (), NULL);
  self->mount->root = g_file_new_for_uri ("file:///media/fake/MOUNTED");
  g_task_return_boolean (task, TRUE);
  g_object_unref (task);
}

static gboolean
fake_volume_mount_finish (GVolume *volume, GAsyncResult *result, GError **error)
{
  return g_task_propagate_boolean (G_TASK (result), error);
}

static void
fake_volume_iface_init (GVolumeIface *iface)
{
  iface->get_name = fake_volume_get_name;
  iface->get_mount = fake_volume_get_mount;
  iface->can_mount = fake_volume_can_mount;
  iface->mount_fn = fake_volume_mount;
  iface->mount_finish = fake_volume_mount_finish;
}

G_DEFINE_TYPE_WITH_CODE (FakeVolume, fake_volume, G_TYPE_OBJECT, G_IMPLEMENT_INTERFACE (G_TYPE_VOLUME, fake_volume_iface_init))

static void
fake_volume_finalize (GObject *object)
{
  g_free (((FakeVolume *) object)->name);
  g_clear_object (&((FakeVolume *) object)->mount);
  G_OBJECT_CLASS (fake_volume_parent_class)->finalize (object);
}

static void
fake_volume_class_init (FakeVolumeClass *klass)
{
  G_OBJECT_CLASS (klass)->finalize = fake_volume_finalize;
}

static void
fake_volume_init (FakeVolume *self)
{
}

typedef enum
{
  STOP_OK,
  STOP_FAILS,
  STOP_HANDLED, /* GTK's dialog already told the user */
  STOP_WRITES   /* the last files take a while, then it works */
} StopMode;

typedef struct
{
  GObject parent;
  char *label;
  char *device;
  gboolean removable, can_stop, can_eject;
  GList *volumes;
  StopMode mode;
  int stops, ejects;
} FakeDrive;
typedef struct
{
  GObjectClass parent_class;
} FakeDriveClass;

static char *
fake_drive_get_name (GDrive *drive)
{
  return g_strdup (((FakeDrive *) drive)->label);
}

static gboolean
fake_drive_is_removable (GDrive *drive)
{
  return ((FakeDrive *) drive)->removable;
}

static gboolean
fake_drive_has_volumes (GDrive *drive)
{
  return ((FakeDrive *) drive)->volumes != NULL;
}

static GList *
fake_drive_get_volumes (GDrive *drive)
{
  return g_list_copy_deep (((FakeDrive *) drive)->volumes, copy_ref, NULL);
}

static gboolean
fake_drive_can_stop (GDrive *drive)
{
  return ((FakeDrive *) drive)->can_stop;
}

static gboolean
fake_drive_can_eject (GDrive *drive)
{
  return ((FakeDrive *) drive)->can_eject;
}

static char *
fake_drive_get_identifier (GDrive *drive, const char *kind)
{
  FakeDrive *self = (FakeDrive *) drive;

  return strcmp (kind, G_DRIVE_IDENTIFIER_KIND_UNIX_DEVICE) == 0 && self->device != NULL ? g_strdup (self->device) : NULL;
}

static char **
fake_drive_enumerate_identifiers (GDrive *drive)
{
  return g_new0 (char *, 1);
}

static void
fake_drive_finish_task (GDrive *drive, GMountOperation *operation, GAsyncReadyCallback callback, gpointer user_data,
                        GCancellable *cancellable)
{
  FakeDrive *self = (FakeDrive *) drive;
  GTask *task = g_task_new (drive, cancellable, callback, user_data);

  if (self->mode == STOP_WRITES)
    {
      g_signal_emit_by_name (operation, "show-unmount-progress", "Writing", (gint64) 0, (gint64) 4096);
      g_signal_emit_by_name (operation, "show-unmount-progress", "Writing", (gint64) 0, (gint64) 0);
    }
  if (self->mode == STOP_FAILS)
    g_task_return_new_error (task, G_IO_ERROR, G_IO_ERROR_BUSY, "Device is busy");
  else if (self->mode == STOP_HANDLED)
    g_task_return_new_error (task, G_IO_ERROR, G_IO_ERROR_FAILED_HANDLED, "Shown already");
  else
    g_task_return_boolean (task, TRUE);
  g_object_unref (task);
}

static void
fake_drive_stop (GDrive *drive, GMountUnmountFlags flags, GMountOperation *operation, GCancellable *cancellable,
                 GAsyncReadyCallback callback, gpointer user_data)
{
  ((FakeDrive *) drive)->stops++;
  fake_drive_finish_task (drive, operation, callback, user_data, cancellable);
}

static gboolean
fake_drive_stop_finish (GDrive *drive, GAsyncResult *result, GError **error)
{
  return g_task_propagate_boolean (G_TASK (result), error);
}

static void
fake_drive_eject (GDrive *drive, GMountUnmountFlags flags, GMountOperation *operation, GCancellable *cancellable,
                  GAsyncReadyCallback callback, gpointer user_data)
{
  ((FakeDrive *) drive)->ejects++;
  fake_drive_finish_task (drive, operation, callback, user_data, cancellable);
}

static void
fake_drive_iface_init (GDriveIface *iface)
{
  iface->get_name = fake_drive_get_name;
  iface->is_removable = fake_drive_is_removable;
  iface->has_volumes = fake_drive_has_volumes;
  iface->get_volumes = fake_drive_get_volumes;
  iface->can_stop = fake_drive_can_stop;
  iface->can_eject = fake_drive_can_eject;
  iface->get_identifier = fake_drive_get_identifier;
  iface->enumerate_identifiers = fake_drive_enumerate_identifiers;
  iface->stop = fake_drive_stop;
  iface->stop_finish = fake_drive_stop_finish;
  iface->eject_with_operation = fake_drive_eject;
  iface->eject_finish = fake_drive_stop_finish;
}

G_DEFINE_TYPE_WITH_CODE (FakeDrive, fake_drive, G_TYPE_OBJECT, G_IMPLEMENT_INTERFACE (G_TYPE_DRIVE, fake_drive_iface_init))

static void
fake_drive_finalize (GObject *object)
{
  FakeDrive *self = (FakeDrive *) object;

  g_free (self->label);
  g_free (self->device);
  g_list_free_full (self->volumes, g_object_unref);
  G_OBJECT_CLASS (fake_drive_parent_class)->finalize (object);
}

static void
fake_drive_class_init (FakeDriveClass *klass)
{
  G_OBJECT_CLASS (klass)->finalize = fake_drive_finalize;
}

static void
fake_drive_init (FakeDrive *self)
{
}

static FakeVolume *
new_volume (const char *name, gboolean mounted)
{
  FakeVolume *volume = g_object_new (fake_volume_get_type (), NULL);

  volume->name = g_strdup (name);
  if (mounted)
    {
      volume->mount = g_object_new (fake_mount_get_type (), NULL);
      volume->mount->root = g_file_new_for_uri ("file:///media/fake/KINGSTON");
    }
  return volume;
}

static FakeDrive *
new_drive (const char *label, const char *device, gboolean removable, gboolean can_stop, gboolean can_eject)
{
  FakeDrive *drive = g_object_new (fake_drive_get_type (), NULL);

  drive->label = g_strdup (label);
  drive->device = g_strdup (device);
  drive->removable = removable;
  drive->can_stop = can_stop;
  drive->can_eject = can_eject;
  return drive;
}

static GList *the_drives; /* owned by the test */

static GList *
fake_source (void)
{
  return g_list_copy_deep (the_drives, copy_ref, NULL);
}

static void
add_volume (FakeDrive *drive, FakeVolume *volume)
{
  drive->volumes = g_list_append (drive->volumes, volume);
}

static void
test_drives_listed (void)
{
  FakeDrive *usb = new_drive ("Kingston", "/dev/sdb", TRUE, TRUE, FALSE);
  FakeDrive *internal = new_drive ("Disk", "/dev/sda", FALSE, FALSE, FALSE);
  FakeDrive *cd = new_drive ("DVD", "/dev/sr0", TRUE, FALSE, TRUE);
  FakeDrive *empty = new_drive ("Empty", "/dev/sdc", TRUE, TRUE, FALSE);
  FakeDrive *stuck = new_drive ("Stuck", "/dev/sdd", TRUE, FALSE, FALSE);
  FakeDrive *card = new_drive ("Reader", NULL, TRUE, FALSE, TRUE);

  add_volume (usb, new_volume ("KINGSTON", TRUE));
  add_volume (internal, new_volume ("data", TRUE));
  add_volume (cd, new_volume ("disc", TRUE));
  add_volume (stuck, new_volume ("x", TRUE));
  add_volume (card, new_volume ("", FALSE));
  add_volume (card, new_volume ("", FALSE));
  g_assert_true (cc_drive_listed (G_DRIVE (usb)));
  g_assert_false (cc_drive_listed (G_DRIVE (internal))); /* inside the computer */
  g_assert_false (cc_drive_listed (G_DRIVE (cd)));       /* ejects from Files */
  g_assert_false (cc_drive_listed (G_DRIVE (empty)));    /* no partitions */
  g_assert_false (cc_drive_listed (G_DRIVE (stuck)));    /* cannot be powered off or ejected */
  g_assert_true (cc_drive_listed (G_DRIVE (card)));      /* ejected; no device name: the name is the key */
  g_object_unref (usb);
  g_object_unref (internal);
  g_object_unref (cd);
  g_object_unref (empty);
  g_object_unref (stuck);
  g_object_unref (card);
}

typedef struct
{
  int changed, writing, removed;
  char *name, *error;
  gboolean ok;
} Seen;

static void
on_changed (gpointer object, Seen *seen)
{
  seen->changed++;
}

static void
on_writing (gpointer object, const char *name, Seen *seen)
{
  seen->writing++;
  g_free (seen->name);
  seen->name = g_strdup (name);
}

static void
on_removed (gpointer object, const char *name, gboolean ok, const char *error, Seen *seen)
{
  seen->removed++;
  g_free (seen->name);
  g_free (seen->error);
  seen->name = g_strdup (name);
  seen->error = g_strdup (error);
  seen->ok = ok;
}

static CcDrivesBackend *
backend_for (Seen *seen)
{
  CcDrivesBackend *backend = cc_drives_backend_new ();

  memset (seen, 0, sizeof *seen);
  g_signal_connect (backend, "changed", G_CALLBACK (on_changed), seen);
  g_signal_connect (backend, "writing", G_CALLBACK (on_writing), seen);
  g_signal_connect (backend, "removed", G_CALLBACK (on_removed), seen);
  /* The list is ready once the low-priority idle has run; the tests count from there. */
  PUMP_UNTIL (seen->changed == 1);
  seen->changed = 0;
  return backend;
}

static void
set_drives (FakeDrive *first, ...)
{
  va_list args;

  g_list_free_full (the_drives, g_object_unref);
  the_drives = NULL;
  va_start (args, first);
  for (FakeDrive *drive = first; drive != NULL; drive = va_arg (args, FakeDrive *))
    the_drives = g_list_append (the_drives, g_object_ref (drive));
  va_end (args);
  cc_drives_backend_set_source (fake_source);
}

static void
test_drives_list (void)
{
  FakeDrive *usb = new_drive ("Kingston DataTraveler", "/dev/sdb", TRUE, TRUE, FALSE);
  FakeDrive *internal = new_drive ("Disk", "/dev/sda", FALSE, FALSE, FALSE);
  FakeDrive *card = new_drive ("Reader", "/dev/mmcblk0", TRUE, FALSE, TRUE);
  GPtrArray *list;
  CcRemovable *item;
  Seen seen;
  CcDrivesBackend *backend;

  add_volume (usb, new_volume ("KINGSTON", TRUE));
  add_volume (internal, new_volume ("data", TRUE));
  add_volume (card, new_volume ("A", FALSE));
  add_volume (card, new_volume ("B", FALSE));
  set_drives (usb, internal, card, NULL);
  backend = backend_for (&seen);
  list = cc_drives_backend_drives (backend);
  g_assert_cmpuint (list->len, ==, 2);
  item = g_ptr_array_index (list, 0);
  g_assert_cmpstr (item->key, ==, "/dev/sdb");
  g_assert_cmpstr (item->name, ==, "KINGSTON"); /* the only partition's name */
  g_assert_cmpstr (item->icon, ==, "drive-removable-media-symbolic");
  g_assert_cmpuint (g_strv_length (item->mounts), ==, 1);
  g_assert_cmpstr (item->mounts[0], ==, "file:///media/fake/KINGSTON");
  g_assert_false (item->busy);
  item = g_ptr_array_index (list, 1);
  g_assert_cmpstr (item->name, ==, "Reader"); /* two partitions: the drive's name */
  g_assert_cmpuint (g_strv_length (item->mounts), ==, 0);
  g_ptr_array_unref (list);
  g_object_unref (backend);
  cc_drives_backend_set_source (NULL);
  g_list_free_full (the_drives, g_object_unref);
  the_drives = NULL;
  g_object_unref (usb);
  g_object_unref (internal);
  g_object_unref (card);
}

/* The volume monitor is not made by the constructor (its first start makes synchronous D-Bus calls): the list is
 * empty and no monitor exists right after construction; the idle then starts it and says "changed". */
static void
test_drives_start_deferred (void)
{
  FakeDrive *usb = new_drive ("Kingston", "/dev/sdb", TRUE, TRUE, FALSE);
  CcDrivesBackend *backend;
  GPtrArray *list;
  Seen seen;

  add_volume (usb, new_volume ("KINGSTON", TRUE));
  set_drives (usb, NULL);
  backend = cc_drives_backend_new ();
  memset (&seen, 0, sizeof seen);
  g_signal_connect (backend, "changed", G_CALLBACK (on_changed), &seen);
  g_assert_false (cc_drives_backend_ready (backend));
  g_assert_false (cc_drives_backend_has_monitor (backend));
  list = cc_drives_backend_drives (backend);
  g_assert_cmpuint (list->len, ==, 0);
  g_ptr_array_unref (list);
  PUMP_UNTIL (seen.changed == 1);
  g_assert_true (cc_drives_backend_ready (backend));
  g_assert_false (cc_drives_backend_has_monitor (backend)); /* the given drives won: no real monitor */
  list = cc_drives_backend_drives (backend);
  g_assert_cmpuint (list->len, ==, 1);
  g_ptr_array_unref (list);
  g_object_unref (backend);

  /* Gone before the idle runs: it is removed, nothing fires. */
  backend = cc_drives_backend_new ();
  g_object_unref (backend);
  pump (50);

  /* No drives given: the real monitor starts from the idle. */
  cc_drives_backend_set_source (NULL);
  backend = cc_drives_backend_new ();
  g_assert_false (cc_drives_backend_has_monitor (backend));
  PUMP_UNTIL (cc_drives_backend_ready (backend));
  g_assert_true (cc_drives_backend_has_monitor (backend));
  g_object_unref (backend);
  g_list_free_full (the_drives, g_object_unref);
  the_drives = NULL;
  g_object_unref (usb);
}

/* Runs the removal of the drive with MODE and waits for the answer; the drive stays for the test to look at. */
static FakeDrive *
remove_with (StopMode mode, gboolean can_stop, Seen *seen, CcDrivesBackend **backend_out)
{
  FakeDrive *drive = new_drive ("Kingston", "/dev/sdb", TRUE, can_stop, !can_stop);
  GPtrArray *list;

  drive->mode = mode;
  add_volume (drive, new_volume ("KINGSTON", TRUE));
  set_drives (drive, NULL);
  *backend_out = backend_for (seen);
  cc_drives_backend_remove (*backend_out, "/dev/sdb", NULL);
  /* "changed" at once, and the drive is busy until the answer. */
  g_assert_cmpint (seen->changed, ==, 1);
  list = cc_drives_backend_drives (*backend_out);
  g_assert_true (((CcRemovable *) g_ptr_array_index (list, 0))->busy);
  g_ptr_array_unref (list);
  cc_drives_backend_remove (*backend_out, "/dev/sdb", NULL); /* being removed: ignored */
  cc_drives_backend_remove (*backend_out, "/dev/nothing", NULL);
  PUMP_UNTIL (seen->removed == 1 || (mode == STOP_HANDLED && seen->changed == 2));
  return drive;
}

static void
finish_drives (FakeDrive *drive, CcDrivesBackend *backend, Seen *seen)
{
  g_object_unref (backend);
  cc_drives_backend_set_source (NULL);
  g_list_free_full (the_drives, g_object_unref);
  the_drives = NULL;
  g_object_unref (drive);
  g_free (seen->name);
  g_free (seen->error);
}

static void
test_drives_remove_ok (void)
{
  Seen seen;
  CcDrivesBackend *backend;
  FakeDrive *drive = remove_with (STOP_OK, TRUE, &seen, &backend);
  GPtrArray *list;

  g_assert_true (seen.ok);
  g_assert_cmpstr (seen.name, ==, "KINGSTON");
  g_assert_cmpstr (seen.error, ==, "");
  g_assert_cmpint (drive->stops, ==, 1);
  g_assert_cmpint (drive->ejects, ==, 0);
  g_assert_cmpint (seen.writing, ==, 0);
  g_assert_cmpint (seen.changed, ==, 2);
  list = cc_drives_backend_drives (backend);
  g_assert_false (((CcRemovable *) g_ptr_array_index (list, 0))->busy);
  g_ptr_array_unref (list);
  finish_drives (drive, backend, &seen);
}

static void
test_drives_remove_ejects_when_it_cannot_stop (void)
{
  Seen seen;
  CcDrivesBackend *backend;
  FakeDrive *drive = remove_with (STOP_OK, FALSE, &seen, &backend);

  g_assert_true (seen.ok);
  g_assert_cmpint (drive->stops, ==, 0);
  g_assert_cmpint (drive->ejects, ==, 1);
  finish_drives (drive, backend, &seen);
}

static void
test_drives_remove_failed_says_why (void)
{
  Seen seen;
  CcDrivesBackend *backend;
  FakeDrive *drive = remove_with (STOP_FAILS, TRUE, &seen, &backend);

  g_assert_false (seen.ok);
  g_assert_cmpstr (seen.name, ==, "KINGSTON");
  g_assert_cmpstr (seen.error, ==, "Device is busy");
  finish_drives (drive, backend, &seen);
}

/* GTK's own dialog told the user already: no "removed" signal, but the drive is free again. */
static void
test_drives_remove_handled_is_quiet (void)
{
  Seen seen;
  CcDrivesBackend *backend;
  FakeDrive *drive = remove_with (STOP_HANDLED, TRUE, &seen, &backend);
  GPtrArray *list;

  pump (100);
  g_assert_cmpint (seen.removed, ==, 0);
  g_assert_cmpint (seen.changed, ==, 2);
  list = cc_drives_backend_drives (backend);
  g_assert_false (((CcRemovable *) g_ptr_array_index (list, 0))->busy);
  g_ptr_array_unref (list);
  finish_drives (drive, backend, &seen);
}

static void
test_drives_writing_signal (void)
{
  Seen seen;
  CcDrivesBackend *backend;
  FakeDrive *drive = remove_with (STOP_WRITES, TRUE, &seen, &backend);

  /* Told once for the 4096 bytes left, not for the 0 that ends it. */
  g_assert_cmpint (seen.writing, ==, 1);
  g_assert_true (seen.ok);
  finish_drives (drive, backend, &seen);
}

/* The object is gone while the drive is being removed: the answer touches nothing. */
static void
test_drives_disposed_while_removing (void)
{
  FakeDrive *drive = new_drive ("Kingston", "/dev/sdb", TRUE, TRUE, FALSE);
  CcDrivesBackend *backend;
  Seen seen;

  add_volume (drive, new_volume ("KINGSTON", TRUE));
  set_drives (drive, NULL);
  backend = backend_for (&seen);
  cc_drives_backend_remove (backend, "/dev/sdb", NULL);
  g_object_unref (backend);
  pump (200);
  g_assert_cmpint (seen.removed, ==, 0);
  cc_drives_backend_set_source (NULL);
  g_list_free_full (the_drives, g_object_unref);
  the_drives = NULL;
  g_object_unref (drive);
}

static const char *opened_uri;
static int opened_calls;

static void
on_opened (const char *uri, gpointer data)
{
  g_free ((char *) opened_uri);
  opened_uri = g_strdup (uri);
  opened_calls++;
}

static void
test_drives_open_mounts_first (void)
{
  FakeDrive *mounted = new_drive ("A", "/dev/sdb", TRUE, TRUE, FALSE);
  FakeDrive *plain = new_drive ("B", "/dev/sdc", TRUE, TRUE, FALSE);
  FakeVolume *volume = new_volume ("PLAIN", FALSE);
  CcDrivesBackend *backend;
  Seen seen;

  add_volume (mounted, new_volume ("KINGSTON", TRUE));
  add_volume (plain, volume);
  set_drives (mounted, plain, NULL);
  backend = backend_for (&seen);
  opened_calls = 0;
  cc_drives_backend_open (backend, "/dev/sdb", on_opened, NULL, NULL);
  g_assert_cmpint (opened_calls, ==, 1);
  g_assert_cmpstr (opened_uri, ==, "file:///media/fake/KINGSTON");
  cc_drives_backend_open (backend, "/dev/sdc", on_opened, NULL, NULL);
  PUMP_UNTIL (opened_calls == 2);
  g_assert_cmpint (volume->mount_calls, ==, 1);
  g_assert_cmpstr (opened_uri, ==, "file:///media/fake/MOUNTED");
  cc_drives_backend_open (backend, "/dev/nothing", on_opened, NULL, NULL);
  pump (50);
  g_assert_cmpint (opened_calls, ==, 2);
  g_free ((char *) opened_uri);
  opened_uri = NULL;
  g_object_unref (backend);
  cc_drives_backend_set_source (NULL);
  g_list_free_full (the_drives, g_object_unref);
  the_drives = NULL;
  g_object_unref (mounted);
  g_object_unref (plain);
}

/* ---- tray icons ---- */

static int refresh_runs;
static char *refresh_args_seen;

static gboolean
refresh_hook (const char *const *argv)
{
  char *joined = g_strjoinv (" ", (char **) argv);

  refresh_runs++;
  g_free (refresh_args_seen);
  refresh_args_seen = joined;
  return TRUE;
}

static char *
test_colour (gpointer data)
{
  return g_strdup ("#aabbcc");
}

static char *
no_colour (gpointer data)
{
  return NULL;
}

/* Checks the arguments joined with spaces and frees them. */
static void
assert_args (char **args, const char *expected)
{
  char *joined = g_strjoinv (" ", args);

  g_assert_cmpstr (joined, ==, expected);
  g_free (joined);
  g_strfreev (args);
}

static void
test_tray_to_hex_and_args (void)
{
  char *hex = cc_tray_to_hex (1.0, 0.5, 0.0);
  char **args;

  g_assert_cmpstr (hex, ==, "#ff8000"); /* 127.5 goes to the even 128 */
  g_free (hex);
  hex = cc_tray_to_hex (-1.0, 2.0, 0.2);
  g_assert_cmpstr (hex, ==, "#00ff33");
  g_free (hex);

  g_assert_null (cc_tray_refresh_args ("a", "i", "a", "i", "#000000"));
  args = cc_tray_refresh_args ("a", "i", "b", "i", "#112233");
  assert_args (args, "--tray-colour #112233 --theme");
  args = cc_tray_refresh_args ("a", "i", "a", "j", NULL);
  assert_args (args, "--icons");
  args = cc_tray_refresh_args ("a", "i", "b", "j", "");
  assert_args (args, "--theme --icons");
}

static void
tray_env (void)
{
  make_root ();
  g_setenv ("XDG_RUNTIME_DIR", tmp_root, TRUE);
  cc_spawn_set_hook (refresh_hook);
  refresh_runs = 0;
  g_clear_pointer (&refresh_args_seen, g_free);
}

static void
tray_done (void)
{
  cc_spawn_set_hook (NULL);
  drop_root ();
}

/* Two theme changes within the settle time: one run, with the theme as it ended. */
static void
test_tray_refresh_debounced (void)
{
  GtkSettings *settings = gtk_settings_get_default ();
  CcTrayIcons *tray;

  tray_env ();
  g_object_set (settings, "gtk-theme-name", "Adwaita", "gtk-icon-theme-name", "Adwaita", NULL);
  tray = cc_tray_icons_new (test_colour, NULL);
  g_object_set (settings, "gtk-theme-name", "CaramOS-Dark", NULL);
  pump (400);
  g_object_set (settings, "gtk-theme-name", "CaramOS-Black", NULL);
  pump (CC_TRAY_SETTLE_MS - 400 + 300); /* 1.5 s after the first change but not after the second */
  g_assert_cmpint (refresh_runs, ==, 0);
  pump (CC_TRAY_SETTLE_MS);
  g_assert_cmpint (refresh_runs, ==, 1);
  g_assert_cmpstr (refresh_args_seen, ==, CC_TRAY_REFRESH " --tray-colour #aabbcc --theme");

  /* The icon theme, with no colour known. */
  g_object_unref (tray);
  tray = cc_tray_icons_new (no_colour, NULL);
  g_object_set (settings, "gtk-icon-theme-name", "Papirus", NULL);
  pump (CC_TRAY_SETTLE_MS + 400);
  g_assert_cmpint (refresh_runs, ==, 2);
  g_assert_cmpstr (refresh_args_seen, ==, CC_TRAY_REFRESH " --icons");

  /* A change that is undone before it settles runs nothing. */
  g_object_set (settings, "gtk-icon-theme-name", "Adwaita", NULL);
  g_object_set (settings, "gtk-icon-theme-name", "Papirus", NULL);
  pump (CC_TRAY_SETTLE_MS + 400);
  g_assert_cmpint (refresh_runs, ==, 2);

  /* Gone: the timer does not fire into a freed object. */
  g_object_set (settings, "gtk-icon-theme-name", "Adwaita", NULL);
  g_object_unref (tray);
  pump (CC_TRAY_SETTLE_MS + 300);
  g_assert_cmpint (refresh_runs, ==, 2);
  tray_done ();
}

/* The panel was started again in another theme (by Tùy biến): the theme kept for the session differs, so the icons
 * are drawn again. */
static void
test_tray_started_in_another_theme (void)
{
  GtkSettings *settings = gtk_settings_get_default ();
  CcTrayIcons *tray;
  char *file, *text;

  tray_env ();
  file = under_root ("caramos-control-center-tray-themes");
  g_object_set (settings, "gtk-theme-name", "CaramOS-Black", "gtk-icon-theme-name", "Papirus", NULL);
  tray = cc_tray_icons_new (test_colour, NULL);
  g_assert_true (g_file_get_contents (file, &text, NULL, NULL)); /* first start: the theme is kept */
  g_assert_cmpstr (text, ==, "CaramOS-Black\nPapirus\n");
  g_free (text);
  pump (CC_TRAY_SETTLE_MS + 300);
  g_assert_cmpint (refresh_runs, ==, 0);
  g_object_unref (tray);

  /* The same theme again: nothing. */
  tray = cc_tray_icons_new (test_colour, NULL);
  pump (CC_TRAY_SETTLE_MS + 300);
  g_assert_cmpint (refresh_runs, ==, 0);
  g_object_unref (tray);

  g_assert_true (g_file_set_contents (file, "CaramOS-Light\nPapirus\n", -1, NULL));
  tray = cc_tray_icons_new (test_colour, NULL);
  pump (CC_TRAY_SETTLE_MS + 300);
  g_assert_cmpint (refresh_runs, ==, 1);
  g_assert_cmpstr (refresh_args_seen, ==, CC_TRAY_REFRESH " --tray-colour #aabbcc --theme");
  g_assert_true (g_file_get_contents (file, &text, NULL, NULL));
  g_assert_cmpstr (text, ==, "CaramOS-Black\nPapirus\n");
  g_free (text);
  g_object_unref (tray);
  g_free (file);
  tray_done ();
}

static void
test_tray_widget_colour (void)
{
  GtkWidget *label = gtk_label_new ("x");
  char *colour;

  g_object_ref_sink (label);
  colour = cc_tray_widget_colour (label);
  g_assert_nonnull (colour);
  g_assert_cmpint (strlen (colour), ==, 7);
  g_assert_true (colour[0] == '#');
  g_free (colour);
  g_assert_null (cc_tray_widget_colour (NULL));
  g_object_unref (label);
}

static void
skip_without_display (gconstpointer test)
{
  if (!have_display)
    {
      g_test_skip ("no display");
      return;
    }
  ((GTestFunc) test) ();
}

int
main (int argc, char **argv)
{
  GTestDBus *bus;
  int status;

  g_setenv ("NO_AT_BRIDGE", "1", TRUE); /* no accessibility bus: its init leaks, and the test needs none */
  have_display = gtk_init_check (&argc, &argv);
  /* GTK's mount operation (made by the drive removal) asks the session bus for the session manager and asserts when
   * there is no bus at all, as on Launchpad (HOME=/sbuild-nonexistent: nothing starts a bus). A private bus of
   * its own, with no services, gives it an answer. */
  bus = g_test_dbus_new (G_TEST_DBUS_NONE);
  g_test_dbus_up (bus);
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/hardware/brightness-read-and-set", test_brightness_read_and_set);
  g_test_add_func ("/hardware/brightness-unavailable", test_brightness_unavailable);
  g_test_add_func ("/hardware/brightness-disposed", test_brightness_disposed_while_running);
  g_test_add_func ("/hardware/ddc-read-and-last-value-wins", test_ddc_read_and_last_value_wins);
  g_test_add_func ("/hardware/ddc-without-helper-and-disposed", test_ddc_without_helper_and_disposed);
  g_test_add_func ("/hardware/tray-to-hex-and-args", test_tray_to_hex_and_args);
  g_test_add_data_func ("/hardware/drives-listed", test_drives_listed, skip_without_display);
  g_test_add_data_func ("/hardware/drives-start-deferred", test_drives_start_deferred, skip_without_display);
  g_test_add_data_func ("/hardware/drives-list", test_drives_list, skip_without_display);
  g_test_add_data_func ("/hardware/drives-remove-ok", test_drives_remove_ok, skip_without_display);
  g_test_add_data_func ("/hardware/drives-eject", test_drives_remove_ejects_when_it_cannot_stop, skip_without_display);
  g_test_add_data_func ("/hardware/drives-remove-failed", test_drives_remove_failed_says_why, skip_without_display);
  g_test_add_data_func ("/hardware/drives-remove-handled", test_drives_remove_handled_is_quiet, skip_without_display);
  g_test_add_data_func ("/hardware/drives-writing", test_drives_writing_signal, skip_without_display);
  g_test_add_data_func ("/hardware/drives-disposed", test_drives_disposed_while_removing, skip_without_display);
  g_test_add_data_func ("/hardware/drives-open", test_drives_open_mounts_first, skip_without_display);
  g_test_add_data_func ("/hardware/tray-refresh-debounced", test_tray_refresh_debounced, skip_without_display);
  g_test_add_data_func ("/hardware/tray-started-in-another-theme", test_tray_started_in_another_theme,
                        skip_without_display);
  g_test_add_data_func ("/hardware/tray-widget-colour", test_tray_widget_colour, skip_without_display);
  status = g_test_run ();
  g_test_dbus_down (bus);
  g_object_unref (bus);
  return status;
}
