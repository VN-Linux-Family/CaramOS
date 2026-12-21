/*
 * CaramOS Control Center for the Xfce panel: the panel's tooltips, drawn and placed as Cinnamon's.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-tooltips.h.
 */

#include "cc-tooltips.h"

/* Under CaramOS Looks' values (the fallback priority): the CaramOS look's Cinnamon #Tooltip, 6 px past the panel
 * window. Measured on Cinnamon at 1920x1080 (21/12): its tooltip ends 6 px above where the Xfce panel window starts,
 * on the CaramOS shelf (56 px window) and on the Windows bar (48 px) alike. */
static const char DEFAULTS[] = "@define-color caramos_tooltip_bg rgba(30, 35, 32, 0.92);\n"
                               "@define-color caramos_tooltip_fg #ffffff;\n"
                               "#caramos-panel-tooltip { margin-top: 6px; }\n";

gboolean
cc_tooltip_top (const GdkRectangle *panel, const GdkRectangle *monitor, int height, int gap, int *top)
{
  int y;

  if (panel->width <= panel->height)
    return FALSE;
  if (panel->y + panel->height / 2 > monitor->y + monitor->height / 2)
    y = panel->y - gap - height;
  else
    y = panel->y + panel->height + gap;
  *top = MAX (monitor->y, MIN (y, monitor->y + monitor->height - height));
  return TRUE;
}

/* #caramos-panel-tooltip's margin-top, as the style sheets of the screen give it. */
static int
tooltip_gap (void)
{
  static GtkWidget *probe;
  GtkStyleContext *context;
  GtkBorder margin;

  if (probe == NULL)
    {
      probe = g_object_ref_sink (gtk_label_new (NULL));
      gtk_widget_set_name (probe, "caramos-panel-tooltip");
    }
  context = gtk_widget_get_style_context (probe);
  gtk_style_context_get_margin (context, gtk_style_context_get_state (context), &margin);
  return margin.top;
}

/* GtkTooltip has just put its window by the pointer (gdk_window_move_to_rect, before it shows the window): when the
 * tooltip belongs to the panel, move it to Cinnamon's place. */
static gboolean
tooltip_placed (GSignalInvocationHint *hint, guint n_params, const GValue *params, gpointer data)
{
  GdkWindow *window = g_value_get_object (&params[0]);
  GtkWidget *widget = NULL;
  GtkWindow *panel;
  GdkWindow *panel_window;
  GdkMonitor *monitor;
  GdkRectangle panel_area, monitor_area;
  int x, y, top;

  gdk_window_get_user_data (window, (gpointer *) &widget);
  if (!GTK_IS_WINDOW (widget) || g_strcmp0 (gtk_widget_class_get_css_name (GTK_WIDGET_GET_CLASS (widget)), "tooltip") != 0)
    return TRUE;
  panel = gtk_window_get_transient_for (GTK_WINDOW (widget));
  if (panel == NULL || g_strcmp0 (gtk_widget_get_name (GTK_WIDGET (panel)), "XfcePanelWindow") != 0)
    return TRUE;
  panel_window = gtk_widget_get_window (GTK_WIDGET (panel));
  if (panel_window == NULL)
    return TRUE;
  gdk_window_get_origin (panel_window, &panel_area.x, &panel_area.y);
  panel_area.width = gdk_window_get_width (panel_window);
  panel_area.height = gdk_window_get_height (panel_window);
  monitor = gdk_display_get_monitor_at_window (gdk_window_get_display (panel_window), panel_window);
  if (monitor == NULL)
    return TRUE;
  gdk_monitor_get_geometry (monitor, &monitor_area);
  gdk_window_get_position (window, &x, &y);
  if (cc_tooltip_top (&panel_area, &monitor_area, gdk_window_get_height (window), tooltip_gap (), &top) && top != y)
    gdk_window_move (window, x, top);
  return TRUE;
}

void
cc_tooltips_install (const char *css_path)
{
  static gboolean installed;
  GdkScreen *screen = gdk_screen_get_default ();
  GtkCssProvider *defaults, *style;
  GError *error = NULL;
  guint signal;

  if (installed || screen == NULL)
    return;
  installed = TRUE;
  defaults = gtk_css_provider_new ();
  gtk_css_provider_load_from_data (defaults, DEFAULTS, -1, NULL);
  gtk_style_context_add_provider_for_screen (screen, GTK_STYLE_PROVIDER (defaults), GTK_STYLE_PROVIDER_PRIORITY_FALLBACK);
  g_object_unref (defaults);
  /* Above the GTK theme, whose tooltip is another look (a grey pill on CaramOS's theme). */
  style = gtk_css_provider_new ();
  if (!gtk_css_provider_load_from_path (style, css_path, &error))
    {
      g_warning ("tooltips: %s", error->message);
      g_clear_error (&error);
    }
  gtk_style_context_add_provider_for_screen (screen, GTK_STYLE_PROVIDER (style), GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
  g_object_unref (style);
  signal = g_signal_lookup ("moved-to-rect", GDK_TYPE_WINDOW);
  if (signal != 0)
    g_signal_add_emission_hook (signal, 0, tooltip_placed, NULL, NULL);
}
