/*
 * CaramOS Control Center for the Xfce panel: where the taskbar's middle island sits.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include "cc-taskbar.h"
#include "cc-text.h"
#include "cc-util.h"
#include "cc-xfconf.h"

#define CHANNEL "xfce4-panel"
/* The panels whose plugins the alignment looks at: the menu's and the dock's. */
static const int PANELS[] = { 1, 2, -1 };

struct _CcTaskbar
{
  GObject parent;
  gboolean xfconf_started;
  XfconfChannel *channel;
};

G_DEFINE_FINAL_TYPE (CcTaskbar, cc_taskbar, G_TYPE_OBJECT)

enum
{
  SIGNAL_CHANGED,
  N_SIGNALS
};
static guint signals[N_SIGNALS];

/* The probe found no xfconfd: the object is not available after all. */
static void
on_xfconf_gone (gpointer data)
{
  CcTaskbar *self = data;

  self->channel = NULL;
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
}

static void
cc_taskbar_dispose (GObject *object)
{
  CcTaskbar *self = CC_TASKBAR (object);

  cc_xfconf_unwatch (on_xfconf_gone, self);
  self->channel = NULL;
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
  G_OBJECT_CLASS (cc_taskbar_parent_class)->dispose (object);
}

static void
cc_taskbar_class_init (CcTaskbarClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_taskbar_dispose;
  signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 0);
}

static void
cc_taskbar_init (CcTaskbar *self)
{
  if (!cc_xfconf_start (CHANNEL))
    return;
  self->xfconf_started = TRUE;
  self->channel = xfconf_channel_get (CHANNEL);
  cc_xfconf_watch (on_xfconf_gone, self);
}

CcTaskbar *
cc_taskbar_new (void)
{
  return g_object_new (CC_TYPE_TASKBAR, NULL);
}

const char *
cc_taskbar_get_alignment (CcTaskbar *self)
{
  CcPanelLayout *layout;
  const char *alignment;

  if (self->channel == NULL)
    return NULL;
  layout = cc_xfconf_read_layout (self->channel, PANELS);
  alignment = cc_taskbar_alignment (layout);
  cc_panel_layout_free (layout);
  return alignment;
}

gboolean
cc_taskbar_set_alignment (CcTaskbar *self, const char *wanted)
{
  CcPanelLayout *layout;
  GPtrArray *plan;
  gboolean ok = TRUE;

  if (self->channel == NULL)
    return FALSE;
  layout = cc_xfconf_read_layout (self->channel, PANELS);
  plan = cc_taskbar_plan (layout, wanted);
  cc_panel_layout_free (layout);
  if (plan == NULL)
    return FALSE;
  if (plan->len == 0)
    {
      g_ptr_array_unref (plan);
      return TRUE;
    }
  for (guint i = 0; ok && i < plan->len; i++)
    {
      const CcPanelValue *value = g_ptr_array_index (plan, i);
      GPtrArray *values = g_ptr_array_new ();

      for (guint j = 0; j < value->ints->len; j++)
        {
          GValue *item = g_new0 (GValue, 1);

          g_value_init (item, G_TYPE_INT);
          g_value_set_int (item, g_array_index (value->ints, int, j));
          g_ptr_array_add (values, item);
        }
      if (!xfconf_channel_set_arrayv (self->channel, value->property, values))
        {
          g_message ("xfconf %s: could not write %s", CHANNEL, value->property);
          ok = FALSE;
        }
      xfconf_array_free (values);
    }
  g_ptr_array_unref (plan);
  if (!ok)
    return FALSE;
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
  {
    const char *const restart[] = { "xfce4-panel", "--restart", NULL };

    if (!cc_spawn (restart))
      g_message ("xfce4-panel --restart: could not start");
  }
  return TRUE;
}
