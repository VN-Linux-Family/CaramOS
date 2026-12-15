/*
 * CaramOS Control Center for the Xfce panel: screen brightness of a laptop.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <gio/gio.h>
#include <math.h>
#include <string.h>
#include <unistd.h>

#include "cc-brightness.h"
#include "cc-util.h"

struct _CcBrightness
{
  GObject parent;
  char *helper;
  char *backlight_dir;
  int maximum;
  int level;
  gboolean busy;
  int pending; /* the level that waits for the helper, -1 for none */
};

G_DEFINE_FINAL_TYPE (CcBrightness, cc_brightness, G_TYPE_OBJECT)

static void
cc_brightness_finalize (GObject *object)
{
  CcBrightness *self = CC_BRIGHTNESS (object);

  g_free (self->helper);
  g_free (self->backlight_dir);
  G_OBJECT_CLASS (cc_brightness_parent_class)->finalize (object);
}

static void
cc_brightness_class_init (CcBrightnessClass *klass)
{
  G_OBJECT_CLASS (klass)->finalize = cc_brightness_finalize;
}

static void
cc_brightness_init (CcBrightness *self)
{
  self->pending = -1;
}

CcBrightness *
cc_brightness_new_with_paths (const char *helper, const char *backlight_dir)
{
  CcBrightness *self = g_object_new (CC_TYPE_BRIGHTNESS, NULL);

  self->helper = g_strdup (helper);
  self->backlight_dir = g_strdup (backlight_dir);
  return self;
}

CcBrightness *
cc_brightness_new (void)
{
  return cc_brightness_new_with_paths (CC_BRIGHTNESS_HELPER, "/sys/class/backlight");
}

gboolean
cc_brightness_available (CcBrightness *self)
{
  return self->maximum > 0;
}

int
cc_brightness_maximum (CcBrightness *self)
{
  return self->maximum;
}

int
cc_brightness_level (CcBrightness *self)
{
  return self->level;
}

/* ---- reading ---- */

typedef struct
{
  GWeakRef weak;
  CcBrightnessReadFunc func;
  gpointer user_data;
  GDestroyNotify destroy;
} ReadData;

/* The helper prints a number: the first line, digits only (the Python code's isdigit). -1 when it is not one. */
static int
parse_number (const char *out)
{
  char *line = cc_first_line (out);
  int number = -1;

  if (*line != '\0' && strspn (line, "0123456789") == strlen (line))
    number = (int) MIN (g_ascii_strtoull (line, NULL, 10), (guint64) G_MAXINT);
  g_free (line);
  return number;
}

static void
free_read (ReadData *data)
{
  if (data->destroy != NULL)
    data->destroy (data->user_data);
  g_weak_ref_clear (&data->weak);
  g_free (data);
}

static void
got_level (gboolean ok, const char *out, const char *err, gpointer user_data)
{
  ReadData *data = user_data;
  CcBrightness *self = g_weak_ref_get (&data->weak);

  if (self != NULL)
    {
      int level = ok ? parse_number (out) : -1;

      self->level = MAX (level, 0);
      /* Two reads can overlap, and the other one may have found no maximum meanwhile. */
      data->func (self->maximum > 0 ? (double) self->level / self->maximum : -1.0, data->user_data);
      g_object_unref (self);
    }
  free_read (data);
}

static void
got_maximum (gboolean ok, const char *out, const char *err, gpointer user_data)
{
  ReadData *data = user_data;
  CcBrightness *self = g_weak_ref_get (&data->weak);

  if (self == NULL)
    {
      free_read (data);
      return;
    }
  self->maximum = ok ? MAX (parse_number (out), 0) : 0;
  if (self->maximum == 0)
    {
      data->func (-1.0, data->user_data);
      free_read (data);
    }
  else
    {
      const char *argv[] = { self->helper, "--get-brightness", NULL };

      cc_run_async (argv, got_level, data);
    }
  g_object_unref (self);
}

static gboolean
no_backlight (const char *dir)
{
  GDir *handle = g_dir_open (dir, 0, NULL);
  gboolean empty;

  if (handle == NULL)
    return TRUE;
  empty = g_dir_read_name (handle) == NULL;
  g_dir_close (handle);
  return empty;
}

static gboolean
read_nothing (gpointer user_data)
{
  ReadData *data = user_data;
  CcBrightness *self = g_weak_ref_get (&data->weak);

  if (self != NULL)
    {
      data->func (-1.0, data->user_data);
      g_object_unref (self);
    }
  free_read (data);
  return G_SOURCE_REMOVE;
}

void
cc_brightness_read_async (CcBrightness *self, CcBrightnessReadFunc func, gpointer user_data, GDestroyNotify destroy)
{
  ReadData *data = g_new0 (ReadData, 1);

  g_weak_ref_init (&data->weak, self);
  data->func = func;
  data->user_data = user_data;
  data->destroy = destroy;
  if (access (self->helper, X_OK) != 0 || no_backlight (self->backlight_dir))
    g_idle_add (read_nothing, data);
  else
    {
      const char *argv[] = { self->helper, "--get-max-brightness", NULL };

      cc_run_async (argv, got_maximum, data);
    }
}

/* ---- setting ---- */

typedef struct
{
  GWeakRef weak;
  int level;
} SendData;

static void send_level (CcBrightness *self);

static void
level_sent (gboolean ok, const char *out, const char *err, gpointer user_data)
{
  SendData *data = user_data;
  CcBrightness *self = g_weak_ref_get (&data->weak);

  if (self != NULL)
    {
      self->busy = FALSE;
      self->level = data->level; /* kept once the helper ended, whether it worked or not */
      if (self->pending >= 0)
        send_level (self);
      g_object_unref (self);
    }
  g_weak_ref_clear (&data->weak);
  g_free (data);
}

static void
send_level (CcBrightness *self)
{
  SendData *data = g_new0 (SendData, 1);
  char *text = g_strdup_printf ("%d", self->pending);
  const char *argv[] = { "pkexec", self->helper, "--set-brightness", text, NULL };

  g_weak_ref_init (&data->weak, self);
  data->level = self->pending;
  self->pending = -1;
  self->busy = TRUE;
  cc_run_async (argv, level_sent, data);
  g_free (text);
}

void
cc_brightness_set (CcBrightness *self, double fraction)
{
  if (!cc_brightness_available (self))
    return;
  /* Never all the way down to black: the user could not see the slider any more. Python's round() goes to the even
   * number at a half, as nearbyint does. */
  self->pending = MAX (1, (int) nearbyint (MAX (0.05, MIN (fraction, 1.0)) * self->maximum));
  if (!self->busy)
    send_level (self);
}
