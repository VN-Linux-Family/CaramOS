/*
 * CaramOS: Feedback & Help on the Xfce panel (feedback-1), as the Cinnamon applet (caramos-ota's
 * applets/caramos-help@caramos): the question mark that opens a menu to ask the VNLF community for help, report a bug
 * or send feedback (caramos-help), open Driver Check, and see the requests VNLF accepted.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Until 2.20.0 it was an xfce4-panel launcher (caramos-ota's xfce/caramos-help-panel.desktop): its button is never
 * narrower than a square as wide as the panel is high, so on the Windows look it took 48 px where Cinnamon's takes 36,
 * and it opened the window, not the menu (owner 20/12: Xfce must look and behave like Cinnamon). This button is as
 * wide as its icon and the CSS around it (CaramOS Looks sets it per look).
 *
 * Setting, under the plugin's xfconf base (/plugins/plugin-N in xfce4-panel):
 *   icon-size  uint  the icon's size in px, 16 by default (FB_PANEL_ICON), 8 to 64; CaramOS Looks writes Cinnamon's
 *                    size for the look's bar (its panel's symbolic icons). Followed at once.
 */

#define _GNU_SOURCE /* dladdr */
#include <dlfcn.h>
#include <libintl.h>
#include <locale.h>

#include <gmodule.h>
#include <gtk/gtk.h>
#include <libxfce4panel/libxfce4panel.h>
#include <xfconf/xfconf.h>

#include "fb-menu.h"
#include "fb-requests.h"

/* The look of the menu, as the applet's stylesheet.css and the CaramOS theme on Cinnamon (measured 21/12 at 1280x800):
 * the items 18 px in from the menu's edge (6 of margin, 12 of padding), 47 px high, the highlight a rounded band;
 * a bold title and a smaller line under it, the icon in the middle of the two; the menu 7 px above and below its items
 * (its title 16 px from its top edge), its corners rounded 12 px as the CaramOS theme draws Cinnamon's menus (the
 * applet's 24 px is not what shows), the highlight 10 px (its 14 px neither). The CaramOS theme draws a separator as
 * 38 px of room, not a line (caramos-light's .popup-separator-menu-item). Above the GTK theme (it is the plugin's
 * own), below CaramOS Looks' gtk.css; its window's shadow follows the curve as the round menus' (caramos-ota's
 * .csd.popup). */
static const gchar MENU_CSS[] =
  "menu.caramos-help-popup { border-radius: 12px; padding: 7px 0; }\n"
  "menu.caramos-help-popup > menuitem { margin: 0 6px; padding: 6px 12px; min-height: 0; border-radius: 10px; }\n"
  "menu.caramos-help-popup > menuitem.caramos-help-heading,\n"
  "menu.caramos-help-popup > menuitem.caramos-help-heading:hover { background: none; box-shadow: none; color: inherit; }\n"
  "menu.caramos-help-popup > separator { margin: 0; min-height: 38px; background: none; border: none; }\n"
  ".caramos-help-popup .caramos-help-title { font-weight: bold; }\n"
  ".caramos-help-popup .caramos-help-detail,\n"
  ".caramos-help-popup .caramos-help-note { font-size: 0.85em; }\n"
  ".caramos-help-popup .caramos-help-section { font-size: 0.85em; font-weight: bold; }\n"
  ".csd.popup.caramos-help-window decoration { border-radius: 12px; }\n";

typedef struct
{
  XfcePanelPlugin *plugin;
  GtkWidget       *button;
  GtkWidget       *icon;
  GtkWidget       *menu;
  guint            refresh_id;
  XfconfChannel   *channel;
  gchar           *size_property;
  gboolean         xfconf;
} Feedback;

/* One refresh at a time; the plugin is X-XFCE-Unique, and a refresh may end after it is gone. */
static GPid refreshing;

static void construct (XfcePanelPlugin *plugin);

/* As caramos-workspaces.c: the library stays loaded for the life of the panel, so a refresh that ends after the
 * plugin is gone still has its callback. */
static void
stay_loaded (void)
{
  static gboolean done;
  Dl_info         info;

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

/* Written or removed (no value: FB_PANEL_ICON). */
static void
set_icon_size (Feedback *fb, const GValue *value)
{
  guint size = FB_PANEL_ICON;

  if (value != NULL && G_IS_VALUE (value) && G_VALUE_HOLDS_UINT (value))
    size = g_value_get_uint (value);
  else if (value != NULL && G_IS_VALUE (value) && G_VALUE_HOLDS_INT (value) && g_value_get_int (value) > 0)
    size = (guint) g_value_get_int (value);
  gtk_image_set_pixel_size (GTK_IMAGE (fb->icon), fb_icon_size (size));
}

static void
property_changed (XfconfChannel *channel, const gchar *property, const GValue *value, gpointer data)
{
  Feedback *fb = data;

  if (g_strcmp0 (property, fb->size_property) == 0)
    set_icon_size (fb, value);
}

static GPtrArray *
load_requests (void)
{
  gchar     *path = fb_requests_file (), *text = NULL;
  gsize      length = 0;
  GPtrArray *requests;

  if (!g_file_get_contents (path, &text, &length, NULL))
    text = NULL;  /* nothing sent yet: no list */
  requests = fb_requests_parse (text, (gssize) length);
  g_free (text);
  g_free (path);
  return requests;
}

static void
refreshed (GPid pid, gint status, gpointer data)
{
  g_spawn_close_pid (pid);
  refreshing = 0;
}

/* caramos-help --refresh asks VNLF about the unfinished requests and notifies a new answer itself. */
static gboolean
refresh (gpointer data)
{
  Feedback  *fb = data;
  GPtrArray *requests;
  gchar     *argv[] = { "caramos-help", "--refresh", NULL };
  GPid       pid;

  if (fb->refresh_id != 0 && refreshing == 0)
    {
      requests = load_requests ();
      if (requests->len > 0
          && g_spawn_async (NULL, argv, NULL, G_SPAWN_SEARCH_PATH | G_SPAWN_DO_NOT_REAP_CHILD, NULL, NULL, &pid, NULL))
        {
          refreshing = pid;
          g_child_watch_add (pid, refreshed, NULL);
        }
      g_ptr_array_unref (requests);
    }
  return G_SOURCE_CONTINUE;
}

static gboolean
refresh_first (gpointer data)
{
  Feedback *fb = data;

  fb->refresh_id = g_timeout_add_seconds_full (G_PRIORITY_LOW, FB_REFRESH_EVERY_SECONDS, refresh, fb, NULL);
  refresh (fb);
  return G_SOURCE_REMOVE;
}

static gboolean
destroy_menu (gpointer data)
{
  gtk_widget_destroy (GTK_WIDGET (data));
  return G_SOURCE_REMOVE;
}

static void
menu_closed (GtkMenuShell *menu, gpointer data)
{
  Feedback *fb = data;

  if (fb->menu == GTK_WIDGET (menu))
    fb->menu = NULL;
  gtk_toggle_button_set_active (GTK_TOGGLE_BUTTON (fb->button), FALSE);
  /* After the item's "activate", which runs once the menu is gone. */
  g_idle_add (destroy_menu, menu);
}

static gboolean
pressed (GtkWidget *button, GdkEventButton *event, gpointer data)
{
  Feedback  *fb = data;
  GPtrArray *requests;
  GtkWidget *top;

  if (event->button != 1 || event->type != GDK_BUTTON_PRESS)
    return FALSE;
  if (fb->menu != NULL)
    {
      gtk_menu_shell_deactivate (GTK_MENU_SHELL (fb->menu));
      return TRUE;
    }
  /* Read now: a request sent a minute ago is listed, and nothing waits on the file in between. */
  requests = load_requests ();
  fb->menu = fb_menu_new (requests, g_get_real_time ());
  g_ptr_array_unref (requests);
  gtk_menu_attach_to_widget (GTK_MENU (fb->menu), button, NULL);
  top = gtk_widget_get_toplevel (fb->menu);
  if (GTK_IS_WINDOW (top))
    {
      GdkScreen *screen = gtk_widget_get_screen (button);

      gtk_style_context_add_class (gtk_widget_get_style_context (top), "caramos-help-window");
      /* See-through round the curve when there is a compositor; GTK gives a menu's window no alpha of its own. */
      if (gdk_screen_is_composited (screen) && gdk_screen_get_rgba_visual (screen) != NULL && !gtk_widget_get_realized (top))
        gtk_widget_set_visual (top, gdk_screen_get_rgba_visual (screen));
    }
  g_signal_connect (fb->menu, "deactivate", G_CALLBACK (menu_closed), fb);
  gtk_toggle_button_set_active (GTK_TOGGLE_BUTTON (button), TRUE);
  xfce_panel_plugin_popup_menu (fb->plugin, GTK_MENU (fb->menu), button, (GdkEvent *) event);
  return TRUE;
}

/* Handled, so xfce4-panel does not make the plugin a square as wide as the panel is high: the button is as wide as
 * its icon and the CSS around it. */
static gboolean
size_changed (XfcePanelPlugin *plugin, gint size, gpointer data)
{
  return TRUE;
}

static void
free_data (XfcePanelPlugin *plugin, gpointer data)
{
  Feedback *fb = data;

  if (fb->refresh_id != 0)
    g_source_remove (fb->refresh_id);
  fb->refresh_id = 0;
  if (fb->menu != NULL)
    gtk_widget_destroy (fb->menu);
  if (fb->channel != NULL)
    g_signal_handlers_disconnect_by_data (fb->channel, fb);
  g_free (fb->size_property);
  if (fb->xfconf)
    xfconf_shutdown ();
  g_free (fb);
}

static void
construct (XfcePanelPlugin *plugin)
{
  Feedback       *fb = g_new0 (Feedback, 1);
  GtkCssProvider *css = gtk_css_provider_new ();
  GError         *error = NULL;

  stay_loaded ();
  bindtextdomain (FB_GETTEXT_DOMAIN, "/usr/share/locale");
  bind_textdomain_codeset (FB_GETTEXT_DOMAIN, "UTF-8");
  gtk_css_provider_load_from_data (css, MENU_CSS, -1, NULL);
  gtk_style_context_add_provider_for_screen (gtk_widget_get_screen (GTK_WIDGET (plugin)), GTK_STYLE_PROVIDER (css),
                                             GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
  g_object_unref (css);

  fb->plugin = plugin;
  fb->button = gtk_toggle_button_new ();
  fb->icon = gtk_image_new_from_icon_name (FB_ICON, GTK_ICON_SIZE_BUTTON);
  gtk_image_set_pixel_size (GTK_IMAGE (fb->icon), FB_PANEL_ICON);
  gtk_widget_set_name (fb->button, "caramos-feedback-button");
  gtk_button_set_relief (GTK_BUTTON (fb->button), GTK_RELIEF_NONE);
  gtk_widget_set_can_focus (fb->button, FALSE);
  gtk_widget_set_tooltip_text (fb->button, fb_text ("Feedback & Help"));
  atk_object_set_name (gtk_widget_get_accessible (fb->button), fb_text ("Feedback & Help"));
  gtk_container_add (GTK_CONTAINER (fb->button), fb->icon);
  g_signal_connect (fb->button, "button-press-event", G_CALLBACK (pressed), fb);
  g_signal_connect (plugin, "size-changed", G_CALLBACK (size_changed), fb);
  g_signal_connect (plugin, "free-data", G_CALLBACK (free_data), fb);

  xfce_panel_plugin_set_small (plugin, TRUE);
  gtk_container_add (GTK_CONTAINER (plugin), fb->button);
  xfce_panel_plugin_add_action_widget (plugin, fb->button);
  gtk_widget_show_all (GTK_WIDGET (plugin));
  size_changed (plugin, xfce_panel_plugin_get_size (plugin), fb);

  fb->xfconf = xfconf_init (&error);
  if (fb->xfconf)
    {
      GValue value = G_VALUE_INIT;

      fb->channel = xfconf_channel_get ("xfce4-panel");
      fb->size_property = g_strconcat (xfce_panel_plugin_get_property_base (plugin), "/icon-size", NULL);
      if (xfconf_channel_get_property (fb->channel, fb->size_property, &value))
        {
          set_icon_size (fb, &value);
          g_value_unset (&value);
        }
      g_signal_connect (fb->channel, "property-changed", G_CALLBACK (property_changed), fb);
    }
  else
    {
      g_warning ("caramos-feedback: xfconf: %s", error->message);
      g_error_free (error);
    }

  /* After login, once the network is up; then every half hour, as the applet. */
  fb->refresh_id = g_timeout_add_seconds_full (G_PRIORITY_LOW, FB_REFRESH_FIRST_SECONDS, refresh_first, fb, NULL);
}

XFCE_PANEL_PLUGIN_REGISTER (construct);
