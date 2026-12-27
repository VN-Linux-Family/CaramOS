/*
 * CaramOS Control Center for the Xfce panel: the panel in the middle of a bar stays in front of that bar.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-order.h.
 */

#include <gdk/gdkx.h>

#include "cc-order.h"

/* On a panel's GdkWindow: the X window of the bar it belongs to. Not the bar's GdkWindow: a bar that is made after
 * another one was removed can get the same address. */
#define OWNER "caramos-order-bar"

static guint waiting; /* order_panels() comes in this idle source */

gboolean
cc_order_over (const GdkRectangle *middle, const GdkRectangle *bar)
{
  int center = middle->y + middle->height / 2;

  /* A panel that hides itself waits outside the screen, every one at the same place (-9999). */
  if (bar->x + bar->width <= 0 || bar->y + bar->height <= 0)
    return FALSE;
  return middle->width < bar->width && middle->x >= bar->x && middle->x + middle->width <= bar->x + bar->width
         && center >= bar->y && center < bar->y + bar->height;
}

/* The window of a panel that is on the screen, and where it is; NULL for any other window of the process. */
static GdkWindow *
panel_window (gpointer widget, GdkRectangle *area)
{
  GdkWindow *window;

  if (!GTK_IS_WINDOW (widget) || g_strcmp0 (gtk_widget_get_name (widget), "XfcePanelWindow") != 0
      || !gtk_widget_get_mapped (widget))
    return NULL;
  window = gtk_widget_get_window (widget);
  gdk_window_get_origin (window, &area->x, &area->y);
  area->width = gdk_window_get_width (window);
  area->height = gdk_window_get_height (window);
  return window;
}

static gboolean
order_panels (gpointer data)
{
  GList *windows = gtk_window_list_toplevels ();

  waiting = 0;
  for (GList *m = windows; m != NULL; m = m->next)
    {
      GdkRectangle middle_area, bar_area;
      GdkWindow *middle = panel_window (m->data, &middle_area);

      for (GList *b = middle != NULL ? windows : NULL; b != NULL; b = b->next)
        {
          GdkWindow *bar = panel_window (b->data, &bar_area);

          if (bar == NULL || !cc_order_over (&middle_area, &bar_area))
            continue;
          if (g_object_get_data (G_OBJECT (middle), OWNER) != GSIZE_TO_POINTER (GDK_WINDOW_XID (bar)))
            {
              g_object_set_data (G_OBJECT (middle), OWNER, GSIZE_TO_POINTER (GDK_WINDOW_XID (bar)));
              gdk_window_set_transient_for (middle, bar);
              gdk_window_raise (middle); /* the bar may have been clicked before */
            }
          break;
        }
    }
  g_list_free (windows);
  return G_SOURCE_REMOVE;
}

/* A window of the process has a new place or size, or has just come. Looked at once they all have theirs. */
static gboolean
window_placed (GSignalInvocationHint *hint, guint n_params, const GValue *params, gpointer data)
{
  if (waiting == 0 && g_strcmp0 (gtk_widget_get_name (g_value_get_object (&params[0])), "XfcePanelWindow") == 0)
    waiting = g_idle_add (order_panels, NULL);
  return TRUE;
}

gboolean
cc_order_works_on (GdkDisplay *display)
{
  return GDK_IS_X11_DISPLAY (display);
}

void
cc_order_install (void)
{
  static gboolean installed;

  if (installed || !cc_order_works_on (gdk_display_get_default ()))
    return;
  installed = TRUE;
  g_type_ensure (GTK_TYPE_WIDGET);
  g_signal_add_emission_hook (g_signal_lookup ("configure-event", GTK_TYPE_WIDGET), 0, window_placed, NULL, NULL);
  g_signal_add_emission_hook (g_signal_lookup ("map-event", GTK_TYPE_WIDGET), 0, window_placed, NULL, NULL);
  waiting = g_idle_add (order_panels, NULL); /* the plugin was added to a panel that is there already */
}
