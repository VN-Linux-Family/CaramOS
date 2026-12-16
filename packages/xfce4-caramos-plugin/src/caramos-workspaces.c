/*
 * CaramOS: the workspaces as dots, numbers or names on the Xfce panel (workspaces-1), as Cinnamon's workspace switcher
 * in the looks of CaramOS Looks.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Xfce's pager lays its buttons out all as wide as the widest, so the dot in use cannot be longer (caramos-looks
 * docs/building-blocks-gap.md, 3.3). This item draws a button a workspace (workspaces/ws-bar.c) and follows the
 * workspaces with libwnck (workspaces/ws-watch.c). A click switches to the workspace, the wheel to the one before or
 * after it.
 *
 * Setting, under the plugin's xfconf base (/plugins/plugin-N in xfce4-panel):
 *   style  string  dots (default) | numbers | names; another value is dots. Followed at once.
 * The look is CSS (ws-bar.h has the widgets): the item's own at GTK's fallback priority (ws_bar_style_load), so the
 * theme, and CaramOS Looks' gtk.css in it, override any of it.
 */

#define _GNU_SOURCE /* dladdr */
#include <dlfcn.h>

#include <gmodule.h>
#include <gtk/gtk.h>
#include <libxfce4panel/libxfce4panel.h>
#include <xfconf/xfconf.h>

#include "workspaces/ws-bar.h"
#include "workspaces/ws-i18n.h"
#include "workspaces/ws-watch.h"

typedef struct
{
  XfcePanelPlugin *plugin;
  WsBar *bar;
  WsWatch *watch;
  WnckHandle *wnck;
  XfconfChannel *channel;
  char *style_property;
  gboolean xfconf;
} Workspaces;

static void construct (XfcePanelPlugin *plugin);

/* As caramos-appname.c: the library stays loaded for the life of the panel (libwnck's types cannot be registered
 * twice). */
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
    }
}

static void
set_style (Workspaces *w, const GValue *value)
{
  ws_bar_set_style (w->bar, ws_style_parse (value != NULL && G_VALUE_HOLDS_STRING (value) ? g_value_get_string (value)
                                                                                            : NULL));
}

/* Written or removed (no value: dots). */
static void
on_property_changed (XfconfChannel *channel, const char *property, const GValue *value, Workspaces *w)
{
  if (g_strcmp0 (property, w->style_property) == 0)
    set_style (w, value != NULL && G_IS_VALUE (value) ? value : NULL);
}

static void
on_workspaces_changed (gpointer data)
{
  Workspaces *w = data;
  guint n;
  WsItem *items = ws_watch_items (w->watch, &n);

  ws_bar_set_items (w->bar, items, n);
  ws_items_free (items, n);
}

static void
on_activate (guint index, guint32 time, gpointer data)
{
  Workspaces *w = data;

  ws_watch_activate (w->watch, index, time);
}

static void
on_mode_changed (XfcePanelPlugin *plugin, XfcePanelPluginMode mode, Workspaces *w)
{
  ws_bar_set_orientation (w->bar, mode == XFCE_PANEL_PLUGIN_MODE_HORIZONTAL ? GTK_ORIENTATION_HORIZONTAL
                                                                            : GTK_ORIENTATION_VERTICAL);
}

static void
free_data (XfcePanelPlugin *plugin, Workspaces *w)
{
  ws_watch_free (w->watch);
  ws_bar_free (w->bar);
  g_clear_object (&w->wnck);
  if (w->channel != NULL)
    g_signal_handlers_disconnect_by_data (w->channel, w);
  g_free (w->style_property);
  if (w->xfconf)
    xfconf_shutdown ();
  g_free (w);
}

static void
construct (XfcePanelPlugin *plugin)
{
  Workspaces *w = g_new0 (Workspaces, 1);
  g_autoptr (GError) error = NULL;

  stay_loaded ();
  ws_i18n_init ();
  w->plugin = plugin;
  w->bar = ws_bar_new (on_activate, w);
  gtk_container_add (GTK_CONTAINER (plugin), ws_bar_widget (w->bar));
  xfce_panel_plugin_add_action_widget (plugin, ws_bar_widget (w->bar));
  ws_bar_style_load (gtk_widget_get_screen (ws_bar_widget (w->bar)));
  on_mode_changed (plugin, xfce_panel_plugin_get_mode (plugin), w);

  w->xfconf = xfconf_init (&error);
  if (w->xfconf)
    {
      GValue value = G_VALUE_INIT;

      w->channel = xfconf_channel_get ("xfce4-panel");
      w->style_property = g_strconcat (xfce_panel_plugin_get_property_base (plugin), "/style", NULL);
      if (xfconf_channel_get_property (w->channel, w->style_property, &value))
        {
          set_style (w, &value);
          g_value_unset (&value);
        }
      g_signal_connect (w->channel, "property-changed", G_CALLBACK (on_property_changed), w);
    }
  else
    g_warning ("workspaces: xfconf: %s", error->message);

  w->wnck = wnck_handle_new (WNCK_CLIENT_TYPE_PAGER);
  w->watch = ws_watch_new (wnck_handle_get_default_screen (w->wnck), on_workspaces_changed, w);
  wnck_screen_force_update (wnck_handle_get_default_screen (w->wnck));
  on_workspaces_changed (w);

  g_signal_connect (plugin, "mode-changed", G_CALLBACK (on_mode_changed), w);
  g_signal_connect (plugin, "free-data", G_CALLBACK (free_data), w);
  gtk_widget_show_all (GTK_WIDGET (plugin));
}

XFCE_PANEL_PLUGIN_REGISTER (construct);
