/*
 * CaramOS Control Center for the Xfce panel: brightness of external monitors.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <math.h>
#include <unistd.h>

#include "cc-ddc.h"
#include "cc-util.h"

/* What is going on for one monitor. */
typedef struct
{
  gboolean busy;
  int pending; /* the percent that waits, -1 for none */
  int max;     /* the monitor's maximum, from the call that started the chain of writes (as the Python closure) */
} Write;

struct _CcDdc
{
  GObject parent;
  char *helper;
  gboolean listing;
  GHashTable *writes; /* bus -> Write */
};

G_DEFINE_FINAL_TYPE (CcDdc, cc_ddc, G_TYPE_OBJECT)

static void
cc_ddc_finalize (GObject *object)
{
  CcDdc *self = CC_DDC (object);

  g_free (self->helper);
  g_hash_table_unref (self->writes);
  G_OBJECT_CLASS (cc_ddc_parent_class)->finalize (object);
}

static void
cc_ddc_class_init (CcDdcClass *klass)
{
  G_OBJECT_CLASS (klass)->finalize = cc_ddc_finalize;
}

static void
cc_ddc_init (CcDdc *self)
{
  self->writes = g_hash_table_new_full (g_direct_hash, g_direct_equal, NULL, g_free);
}

CcDdc *
cc_ddc_new_with_helper (const char *helper)
{
  CcDdc *self = g_object_new (CC_TYPE_DDC, NULL);

  self->helper = g_strdup (helper);
  return self;
}

CcDdc *
cc_ddc_new (void)
{
  return cc_ddc_new_with_helper (CC_DDC_HELPER);
}

gboolean
cc_ddc_available (CcDdc *self)
{
  return access (self->helper, X_OK) == 0;
}

gboolean
cc_ddc_busy (CcDdc *self, int bus)
{
  Write *write = g_hash_table_lookup (self->writes, GINT_TO_POINTER (bus));

  return write != NULL && (write->busy || write->pending >= 0);
}

/* ---- listing ---- */

typedef struct
{
  GWeakRef weak;
  CcDdcReadFunc func;
  gpointer user_data;
  GDestroyNotify destroy;
} ReadData;

static void
got_list (gboolean ok, const char *out, const char *err, gpointer user_data)
{
  ReadData *data = user_data;
  CcDdc *self = g_weak_ref_get (&data->weak);

  if (self != NULL)
    {
      GPtrArray *shown;

      self->listing = FALSE;
      shown = ok ? cc_ddc_displays (out) : cc_ddc_displays ("[]");
      data->func (shown, data->user_data);
      g_ptr_array_unref (shown);
      g_object_unref (self);
    }
  if (data->destroy != NULL)
    data->destroy (data->user_data);
  g_weak_ref_clear (&data->weak);
  g_free (data);
}

void
cc_ddc_read_async (CcDdc *self, CcDdcReadFunc func, gpointer user_data, GDestroyNotify destroy)
{
  ReadData *data;
  const char *argv[] = { self->helper, "list", NULL };

  if (self->listing || !cc_ddc_available (self))
    {
      if (destroy != NULL)
        destroy (user_data);
      return;
    }
  self->listing = TRUE;
  data = g_new0 (ReadData, 1);
  g_weak_ref_init (&data->weak, self);
  data->func = func;
  data->user_data = user_data;
  data->destroy = destroy;
  cc_run_async (argv, got_list, data);
}

/* ---- writing ---- */

typedef struct
{
  GWeakRef weak;
  int bus;
} SendData;

static void send_next (CcDdc *self, Write *write, int bus);

static void
sent (gboolean ok, const char *out, const char *err, gpointer user_data)
{
  SendData *data = user_data;
  CcDdc *self = g_weak_ref_get (&data->weak);

  if (self != NULL)
    {
      Write *write = g_hash_table_lookup (self->writes, GINT_TO_POINTER (data->bus));

      if (write != NULL)
        send_next (self, write, data->bus);
      g_object_unref (self);
    }
  g_weak_ref_clear (&data->weak);
  g_free (data);
}

/* Sends the value that waits, if there is one; else the monitor is free again. */
static void
send_next (CcDdc *self, Write *write, int bus)
{
  SendData *data;
  char *bus_text, *percent_text, *max_text;

  if (write->pending < 0)
    {
      write->busy = FALSE;
      return;
    }
  bus_text = g_strdup_printf ("%d", bus);
  percent_text = g_strdup_printf ("%d", write->pending);
  max_text = g_strdup_printf ("%d", write->max);
  {
    const char *argv[] = { self->helper, "set", bus_text, percent_text, max_text, NULL };

    data = g_new0 (SendData, 1);
    g_weak_ref_init (&data->weak, self);
    data->bus = bus;
    write->pending = -1;
    write->busy = TRUE;
    cc_run_async (argv, sent, data);
  }
  g_free (bus_text);
  g_free (percent_text);
  g_free (max_text);
}

void
cc_ddc_set (CcDdc *self, const CcDdcDisplay *display, double fraction)
{
  Write *write = g_hash_table_lookup (self->writes, GINT_TO_POINTER (display->bus));

  if (write == NULL)
    {
      write = g_new0 (Write, 1);
      write->pending = -1;
      g_hash_table_insert (self->writes, GINT_TO_POINTER (display->bus), write);
    }
  /* Python's round() goes to the even number at a half, as nearbyint does. */
  write->pending = MAX (0, MIN (100, (int) nearbyint (fraction * 100)));
  if (write->busy)
    return;
  write->max = display->max;
  send_next (self, write, display->bus);
}
