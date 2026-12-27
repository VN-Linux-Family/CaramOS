/*
 * CaramOS Control Center for the Xfce panel: the panel plugin.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The Control Center is drawn by this plugin inside the panel's process: no child process, no XEmbed. All of it is in
 * cc-control-center.h; this file only puts its box into the plugin and destroys it when the plugin goes.
 *
 * The same library is the CaramOS clock (caramos-clock.desktop names this module, clock-2): the panel gives the
 * plugin the name of its .desktop file, and that plugin gets the clock alone (cc-clockitem.h). So is "Hôm nay"
 * (caramos-today.desktop, today-1): the date, the lunar date and the moon (cc-today.h).
 */

#define _GNU_SOURCE /* dladdr */
#include <dlfcn.h>

#include <gmodule.h>
#include <gtk/gtk.h>
#include <libxfce4panel/libxfce4panel.h>

#include "cc-clockitem.h"
#include "cc-control-center.h"
#include "cc-order.h"
#include "cc-today.h"

#define CLOCK_PLUGIN "caramos-clock"
#define TODAY_PLUGIN "caramos-today"

static void construct (XfcePanelPlugin *plugin);

/* The panel closes an internal plugin's library once no instance of it is left, and loads it again when the plugin
 * is added back. The Control Center registers GObject types, which GLib can never unregister: a library loaded a
 * second time would find its type names taken by code that is no longer mapped, and crash the panel. So the library
 * stays loaded for the life of the panel, as GObject plugins ask with XFCE_PANEL_DEFINE_PLUGIN_RESIDENT. */
static void
stay_loaded (void)
{
  static gboolean done;
  Dl_info info;

  if (done)
    return;
  done = TRUE;
  if (dladdr ((void *) construct, &info) != 0 && info.dli_fname != NULL)
    {
      GModule *module = g_module_open (info.dli_fname, G_MODULE_BIND_LOCAL);

      if (module != NULL)
        g_module_make_resident (module);
      else
        g_warning ("control center: %s stays unloadable: %s", info.dli_fname, g_module_error ());
    }
  else
    g_warning ("control center: the plugin's own library was not found; removing the plugin may crash the panel");
}

static void
free_data (XfcePanelPlugin *plugin, GtkWidget *box)
{
  gtk_widget_destroy (box);
}

/* On a taskbar down the side of the screen (vertical or deskbar mode) the Control Center and the clock stand one line
 * under another, inside the bar's width ("Thanh dọc Unity"); in a row along an edge. Today keeps its own layout. */
static void
on_mode_changed (XfcePanelPlugin *plugin, XfcePanelPluginMode mode, GtkWidget *box)
{
  GtkOrientation orientation = mode == XFCE_PANEL_PLUGIN_MODE_HORIZONTAL ? GTK_ORIENTATION_HORIZONTAL
                                                                         : GTK_ORIENTATION_VERTICAL;

  if (g_strcmp0 (xfce_panel_plugin_get_name (plugin), CLOCK_PLUGIN) == 0)
    cc_clock_item_set_orientation (box, orientation);
  else if (g_strcmp0 (xfce_panel_plugin_get_name (plugin), TODAY_PLUGIN) != 0)
    cc_control_center_set_orientation (box, orientation);
}

static void
construct (XfcePanelPlugin *plugin)
{
  GtkWidget *box;

  stay_loaded ();
  cc_order_install ();
  if (g_strcmp0 (xfce_panel_plugin_get_name (plugin), CLOCK_PLUGIN) == 0)
    {
      box = cc_clock_item_new ();
      cc_clock_item_follow_settings (box, xfce_panel_plugin_get_property_base (plugin));
    }
  else if (g_strcmp0 (xfce_panel_plugin_get_name (plugin), TODAY_PLUGIN) == 0)
    {
      box = cc_today_new ();
      cc_today_follow_settings (CC_TODAY (box), xfce_panel_plugin_get_property_base (plugin));
    }
  else
    {
      box = cc_control_center_new ();
      cc_control_center_follow_settings (box, xfce_panel_plugin_get_property_base (plugin));
    }

  gtk_container_add (GTK_CONTAINER (plugin), box);
  g_signal_connect (plugin, "free-data", G_CALLBACK (free_data), box);
  on_mode_changed (plugin, xfce_panel_plugin_get_mode (plugin), box);
  g_signal_connect (plugin, "mode-changed", G_CALLBACK (on_mode_changed), box);
  /* Not gtk_widget_show_all: the indicator keeps its hidden icons (VPN, microphone...) hidden, and the clock decides
   * by itself whether it shows. */
  gtk_widget_show (GTK_WIDGET (plugin));
}

XFCE_PANEL_PLUGIN_REGISTER (construct);
