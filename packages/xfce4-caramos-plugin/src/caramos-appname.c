/*
 * CaramOS: the active app's name on the top bar of Xfce (appname-1), as caramos-appname@caramos on Cinnamon.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The macOS look of CaramOS Looks has a top bar with the name of the app in use next to the Start button (caramos-looks
 * docs/xfce-plugin-spec-appname.md). This plugin runs inside the panel and follows the active window with libwnck
 * (appname/an-watch.c): the app's name from its .desktop file, "Màn hình nền" on the desktop, cut at 32 characters
 * with "…". No tooltip. A click opens the plugin's menu, as a right click does.
 *
 * Setting, under the plugin's xfconf base (/plugins/plugin-N in xfce4-panel):
 *   bold  bool  the name in bold (class caramos-appname-bold); default true.
 * Colours and font are CaramOS Looks' CSS: #caramos-appname label.
 */

#define _GNU_SOURCE /* dladdr */
#include <dlfcn.h>

#include <gmodule.h>
#include <gtk/gtk.h>
#include <libxfce4panel/libxfce4panel.h>
#include <xfconf/xfconf.h>

#include "appname/an-i18n.h"
#include "appname/an-watch.h"

typedef struct
{
  XfcePanelPlugin *plugin;
  GtkWidget *box;
  GtkWidget *label;
  AnWatch *watch;
  WnckHandle *wnck;
  XfconfChannel *channel;
  char *bold_property;
  gboolean xfconf;
} AppName;

static void construct (XfcePanelPlugin *plugin);

/* As ln-plugin.c: the library stays loaded for the life of the panel (libwnck's types cannot be registered twice). */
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

/* The weight only (bold is the default of the macOS look), at the application's priority: themes made from Mint-Y make
 * every panel label normal (`.xfce4-panel.panel label`), which a rule below them could not undo. The weight is the
 * `bold` setting's: with bold = false there is no rule, and CaramOS Looks' CSS (in the theme) sets any weight. */
static void
style_load (GtkWidget *widget)
{
  static gboolean loaded;
  GtkCssProvider *provider;

  if (loaded)
    return;
  loaded = TRUE;
  provider = gtk_css_provider_new ();
  gtk_css_provider_load_from_data (provider, "#caramos-appname.caramos-appname-bold label { font-weight: bold; }", -1,
                                   NULL);
  gtk_style_context_add_provider_for_screen (gtk_widget_get_screen (widget), GTK_STYLE_PROVIDER (provider),
                                             GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
  g_object_unref (provider);
}

static void
set_bold (AppName *a, const GValue *value)
{
  gboolean bold = value != NULL && G_VALUE_HOLDS_BOOLEAN (value) ? g_value_get_boolean (value) : TRUE;
  GtkStyleContext *context = gtk_widget_get_style_context (a->box);

  if (bold)
    gtk_style_context_add_class (context, "caramos-appname-bold");
  else
    gtk_style_context_remove_class (context, "caramos-appname-bold");
}

/* Written or removed (no value: back to bold). */
static void
on_property_changed (XfconfChannel *channel, const char *property, const GValue *value, AppName *a)
{
  if (g_strcmp0 (property, a->bold_property) == 0)
    set_bold (a, value != NULL && G_IS_VALUE (value) ? value : NULL);
}

static void
on_text (const char *text, gpointer data)
{
  AppName *a = data;

  gtk_label_set_text (GTK_LABEL (a->label), text);
}

/* A left click opens the plugin's menu too: Xfce has no menu of the app's own, as macOS has. The panel's own handler
 * (XfcePanelPlugin's button-press-event, which runs after this one) opens it for the right button: the click is
 * passed on as one. */
static gboolean
on_button_press (GtkWidget *widget, GdkEventButton *event, AppName *a)
{
  if (event->type == GDK_BUTTON_PRESS && event->button == 1 && (event->state & gtk_accelerator_get_default_mod_mask ()) == 0)
    event->button = 3;
  return FALSE;
}

static void
free_data (XfcePanelPlugin *plugin, AppName *a)
{
  an_watch_free (a->watch);
  g_clear_object (&a->wnck);
  if (a->channel != NULL)
    g_signal_handlers_disconnect_by_data (a->channel, a);
  g_free (a->bold_property);
  if (a->xfconf)
    xfconf_shutdown ();
  g_free (a);
}

static void
construct (XfcePanelPlugin *plugin)
{
  AppName *a = g_new0 (AppName, 1);
  g_autoptr (GError) error = NULL;

  stay_loaded ();
  an_i18n_init ();
  a->plugin = plugin;
  a->box = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);
  gtk_widget_set_name (a->box, "caramos-appname");
  a->label = gtk_label_new (NULL);
  gtk_label_set_single_line_mode (GTK_LABEL (a->label), TRUE);
  gtk_label_set_ellipsize (GTK_LABEL (a->label), PANGO_ELLIPSIZE_END);
  gtk_label_set_max_width_chars (GTK_LABEL (a->label), AN_MAX_CHARS);
  gtk_widget_set_valign (a->label, GTK_ALIGN_CENTER);
  gtk_box_pack_start (GTK_BOX (a->box), a->label, FALSE, FALSE, 0);
  gtk_container_add (GTK_CONTAINER (plugin), a->box);
  gtk_widget_set_tooltip_text (GTK_WIDGET (plugin), NULL);
  style_load (a->box);
  set_bold (a, NULL);

  a->xfconf = xfconf_init (&error);
  if (a->xfconf)
    {
      GValue value = G_VALUE_INIT;

      a->channel = xfconf_channel_get ("xfce4-panel");
      a->bold_property = g_strconcat (xfce_panel_plugin_get_property_base (plugin), "/bold", NULL);
      if (xfconf_channel_get_property (a->channel, a->bold_property, &value))
        {
          set_bold (a, &value);
          g_value_unset (&value);
        }
      g_signal_connect (a->channel, "property-changed", G_CALLBACK (on_property_changed), a);
    }
  else
    g_warning ("appname: xfconf: %s", error->message);

  a->wnck = wnck_handle_new (WNCK_CLIENT_TYPE_PAGER);
  a->watch = an_watch_new (wnck_handle_get_default_screen (a->wnck), on_text, a);
  gtk_label_set_text (GTK_LABEL (a->label), an_watch_get_text (a->watch));

  g_signal_connect (plugin, "button-press-event", G_CALLBACK (on_button_press), a);
  g_signal_connect (plugin, "free-data", G_CALLBACK (free_data), a);
  gtk_widget_show_all (GTK_WIDGET (plugin));
}

XFCE_PANEL_PLUGIN_REGISTER (construct);
