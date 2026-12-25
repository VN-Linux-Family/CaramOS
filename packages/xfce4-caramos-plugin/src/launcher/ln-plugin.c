/*
 * CaramOS launcher for the Xfce panel: the panel plugin.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The Start button of the CaramOS look on Xfce: the khế button that opens the launcher (ln-window.h), in place of
 * Whisker. It runs inside the panel. The apps are read in a thread when the plugin starts and again when the menu
 * changes; the launcher is built while it is closed, so the first opening only shows it.
 *
 * Settings, under the plugin's xfconf base (/plugins/plugin-N in xfce4-panel), with the same names as Whisker's so
 * that the button keeps its picture when one takes the other's place:
 *   button-icon  string  an icon name or a picture's path (default: CaramOS's logo);
 *   recent       strings Whisker's recent apps, read once as "Mở gần đây" until the launcher has opened one.
 * And CaramOS Looks' (launcher-1, ln-settings.h, followed by ln-follow.c): view, columns, icon-size, place, size,
 * show-recent, groups, opacity; and launcher-2: select, border, select-color, font (the launcher's look), button-style
 * and button-title (the button's words, ln-button.h); start-hidden-1: button-hidden, a bool: no button on the panel,
 * the plugin kept, so `caramos-launcher` (the Super key) still opens the launcher above the panel.
 * `caramos-launcher` (the command) opens it, as xfce4-popup-whiskermenu opens Whisker: the panel's plugin event
 * caramos-launcher:popup.
 */

#define _GNU_SOURCE /* dladdr */
#include <dlfcn.h>

#include <gmodule.h>
#include <gtk/gtk.h>
#include <libxfce4panel/libxfce4panel.h>
#include <xfconf/xfconf.h>

#include "ln-button.h"
#include "ln-follow.h"
#include "ln-i18n.h"
#include "ln-model.h"
#include "ln-spin.h"
#include "ln-window.h"

#define DEFAULT_ICON "/usr/share/pixmaps/caramos-logo.png"
#define FALLBACK_ICON "start-here"

typedef struct
{
  XfcePanelPlugin *plugin;
  GtkWidget *button;
  GtkWidget *image;
  GtkWidget *label; /* button-title (launcher-2) */
  LnWindow *window;
  LnFollow *follow; /* CaramOS Looks' settings (launcher-1) */
  XfconfChannel *channel;
  char *icon_property;
  char *icon;
  char *style_property;
  char *title_property;
  char *title;
  char *hidden_property;
  gboolean hidden;
  char *spin_property; /* button-spin (start-spin-1): CaramOS Looks' "Khế động" */
  LnSpin *spin;
  LnButtonStyle style;
  int width; /* the panel's size for this plugin: the button's height, and its width with the icon alone */
  GCancellable *cancellable;
  GObject *menu; /* the GarconMenu of the model shown, watched for changes */
  gulong menu_id;
  guint reload_id;
  gboolean xfconf;
} Launcher;

static void construct (XfcePanelPlugin *plugin);

/* As cc-plugin.c: the panel closes an internal plugin's library when no instance is left and loads it again later;
 * libgarcon's GObject types cannot be registered twice, so the library stays loaded for the life of the panel. */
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

/* ---- the button ---- */

static void
update_icon (Launcher *l)
{
  int size = xfce_panel_plugin_get_icon_size (l->plugin);
  const char *icon = l->icon != NULL && l->icon[0] != '\0' ? l->icon : DEFAULT_ICON;

  if (g_path_is_absolute (icon))
    {
      GdkPixbuf *pixbuf;
      int scale = gtk_widget_get_scale_factor (l->image);

      pixbuf = gdk_pixbuf_new_from_file_at_size (icon, size * scale, size * scale, NULL);
      if (pixbuf != NULL)
        {
          cairo_surface_t *surface = gdk_cairo_surface_create_from_pixbuf (pixbuf, scale, NULL);

          gtk_image_set_from_surface (GTK_IMAGE (l->image), surface);
          cairo_surface_destroy (surface);
          g_object_unref (pixbuf);
          return;
        }
      icon = FALLBACK_ICON;
    }
  gtk_image_set_from_icon_name (GTK_IMAGE (l->image), icon, GTK_ICON_SIZE_BUTTON);
  gtk_image_set_pixel_size (GTK_IMAGE (l->image), size);
}

/* The icon, the title or both (launcher-2); a square button with the icon alone, wider with words. */
static void
update_button (Launcher *l)
{
  gboolean words = ln_button_show (l->image, l->label, l->style, l->title);

  if (l->width > 0)
    gtk_widget_set_size_request (l->button, words ? -1 : l->width, l->width);
  atk_object_set_name (gtk_widget_get_accessible (l->button), words ? l->title : _("Apps"));
}

static gboolean
on_size_changed (XfcePanelPlugin *plugin, int size, Launcher *l)
{
  l->width = size / xfce_panel_plugin_get_nrows (plugin);
  update_button (l);
  update_icon (l);
  return TRUE;
}

static char *
string_of (const GValue *value)
{
  return value != NULL && G_IS_VALUE (value) && G_VALUE_HOLDS_STRING (value) ? g_value_dup_string (value) : NULL;
}

/* "Nút Start: Ẩn" (button-hidden): the button hidden, so the plugin takes no room on the panel; its remote event still
 * opens the launcher, which is placed by the panel, not by the button. The plugin itself stays shown: the panel shows
 * its plugins again (VM, 17/12: hiding the plugin did nothing). */
static void
update_hidden (Launcher *l)
{
  gtk_widget_set_no_show_all (l->button, l->hidden);
  gtk_widget_set_visible (l->button, !l->hidden);
  gtk_widget_queue_resize (GTK_WIDGET (l->plugin));
}

static void
on_property_changed (XfconfChannel *channel, const char *property, const GValue *value, Launcher *l)
{
  if (g_strcmp0 (property, l->icon_property) == 0)
    {
      g_free (l->icon);
      l->icon = string_of (value);
      update_icon (l);
    }
  else if (g_strcmp0 (property, l->title_property) == 0)
    {
      g_free (l->title);
      l->title = string_of (value);
      update_button (l);
    }
  else if (g_strcmp0 (property, l->hidden_property) == 0)
    {
      l->hidden = value != NULL && G_VALUE_HOLDS_BOOLEAN (value) && g_value_get_boolean (value);
      update_hidden (l);
    }
  else if (g_strcmp0 (property, l->style_property) == 0)
    {
      g_autofree char *word = string_of (value);

      l->style = ln_button_style_parse (word);
      update_button (l);
    }
  else if (g_strcmp0 (property, l->spin_property) == 0)
    ln_spin_set_enabled (l->spin, value != NULL && G_VALUE_HOLDS_BOOLEAN (value) && g_value_get_boolean (value));
}

/* The panel's rectangle on the screen: the launcher goes 8 px above it. */
static gboolean
shelf_rect (Launcher *l, GdkRectangle *rect)
{
  GtkWidget *toplevel = gtk_widget_get_toplevel (GTK_WIDGET (l->plugin));
  GdkWindow *window = toplevel != NULL ? gtk_widget_get_window (toplevel) : NULL;

  if (window == NULL)
    return FALSE;
  gdk_window_get_origin (window, &rect->x, &rect->y);
  rect->width = gdk_window_get_width (window);
  rect->height = gdk_window_get_height (window);
  return TRUE;
}

/* The Start button's left edge on the screen: in the corner, the launcher starts there (-1: not known). */
static int
button_x (Launcher *l)
{
  GdkWindow *window = gtk_widget_get_window (l->button);
  GtkAllocation allocation;
  int x, y;

  if (window == NULL || !gtk_widget_get_realized (l->button))
    return -1;
  gdk_window_get_origin (window, &x, &y);
  gtk_widget_get_allocation (l->button, &allocation);
  /* A button without a window of its own: its allocation is in its parent window. */
  if (!gtk_widget_get_has_window (l->button))
    x += allocation.x;
  return x;
}

static void
open_launcher (Launcher *l)
{
  GdkRectangle shelf;

  if (ln_window_is_open (l->window))
    return;
  xfce_panel_plugin_block_autohide (l->plugin, TRUE);
  ln_window_set_side_bar (l->window, xfce_panel_plugin_get_mode (l->plugin) != XFCE_PANEL_PLUGIN_MODE_HORIZONTAL);
  ln_window_show_at (l->window, shelf_rect (l, &shelf) ? &shelf : NULL, button_x (l), gtk_get_current_event_time ());
}

static void
toggle (Launcher *l)
{
  if (ln_window_is_open (l->window))
    ln_window_hide (l->window);
  else if (!ln_window_closed_just_now (l->window))
    open_launcher (l);
}

static gboolean
spin_on_event (Launcher *l)
{
  ln_spin_start (l->spin);
  return GDK_EVENT_PROPAGATE;
}

static void
on_toggled (GtkToggleButton *button, Launcher *l)
{
  gboolean active = gtk_toggle_button_get_active (button);

  if (active == ln_window_is_open (l->window))
    return;
  if (active && ln_window_closed_just_now (l->window))
    {
      /* The click outside the launcher that closed it was on this button. */
      g_signal_handlers_block_by_func (button, on_toggled, l);
      gtk_toggle_button_set_active (button, FALSE);
      g_signal_handlers_unblock_by_func (button, on_toggled, l);
      return;
    }
  if (active)
    open_launcher (l);
  else
    ln_window_hide (l->window);
}

static void
on_open_changed (gboolean open, gpointer data)
{
  Launcher *l = data;

  if (!open)
    xfce_panel_plugin_block_autohide (l->plugin, FALSE);
  else
    ln_spin_start (l->spin); /* the Super key too, as Cinnamon turns it when its menu opens */
  g_signal_handlers_block_by_func (l->button, on_toggled, l);
  gtk_toggle_button_set_active (GTK_TOGGLE_BUTTON (l->button), open);
  g_signal_handlers_unblock_by_func (l->button, on_toggled, l);
}

/* `caramos-launcher`, the Super key: xfce4-panel --plugin-event=caramos-launcher:popup. */
static gboolean
on_remote_event (XfcePanelPlugin *plugin, const char *name, const GValue *value, Launcher *l)
{
  if (g_strcmp0 (name, "popup") != 0)
    return FALSE;
  toggle (l);
  return TRUE;
}

/* ---- the look ---- */

/* Dark when the GTK theme's background is: the look's theme says it, whatever its name (CaramOS Looks' themes are
 * called caramos-look-a and -b). */
static void
update_look (Launcher *l)
{
  GtkStyleContext *context = gtk_widget_get_style_context (GTK_WIDGET (l->plugin));
  GdkScreen *screen = gtk_widget_get_screen (GTK_WIDGET (l->plugin));
  GdkRGBA bg;
  gboolean dark = FALSE;

  if (gtk_style_context_lookup_color (context, "theme_bg_color", &bg)
      || gtk_style_context_lookup_color (context, "bg_color", &bg))
    dark = 0.2126 * bg.red + 0.7152 * bg.green + 0.0722 * bg.blue < 0.5;
  else
    g_object_get (gtk_settings_get_for_screen (screen), "gtk-application-prefer-dark-theme", &dark, NULL);
  ln_window_set_look (l->window, dark, !gdk_screen_is_composited (screen));
}

static void
on_style_updated (GtkWidget *widget, Launcher *l)
{
  update_look (l);
}

static void
on_composited_changed (GdkScreen *screen, Launcher *l)
{
  update_look (l);
}

/* ---- the apps ---- */

static void load (Launcher *l);

static gboolean
reload_now (gpointer data)
{
  Launcher *l = data;

  l->reload_id = 0;
  load (l);
  return G_SOURCE_REMOVE;
}

/* An app came or went, or a menu file changed: read the menu again once the changes have settled. */
static void
on_reload_required (GObject *menu, Launcher *l)
{
  if (l->reload_id != 0)
    g_source_remove (l->reload_id);
  l->reload_id = g_timeout_add_seconds (2, reload_now, l);
}

static void
watch_menu (Launcher *l, GObject *menu)
{
  if (l->menu != NULL)
    {
      g_signal_handler_disconnect (l->menu, l->menu_id);
      g_clear_object (&l->menu);
    }
  if (menu != NULL && g_signal_lookup ("reload-required", G_OBJECT_TYPE (menu)) != 0)
    {
      l->menu = g_object_ref (menu);
      l->menu_id = g_signal_connect (menu, "reload-required", G_CALLBACK (on_reload_required), l);
    }
}

static void
loaded (GObject *source, GAsyncResult *result, gpointer data)
{
  g_autoptr (GError) error = NULL;
  g_autoptr (LnModel) model = ln_model_load_finish (result, &error);
  Launcher *l = data;

  if (model == NULL)
    {
      if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
        g_warning ("launcher: the menu could not be read: %s", error->message);
      return;
    }
  ln_window_set_model (l->window, model);
  watch_menu (l, model->menu);
}

static void
load (Launcher *l)
{
  ln_model_load_async (NULL, l->cancellable, loaded, l);
}

/* ---- the plugin ---- */

static void
free_data (XfcePanelPlugin *plugin, Launcher *l)
{
  g_cancellable_cancel (l->cancellable);
  g_clear_object (&l->cancellable);
  g_clear_handle_id (&l->reload_id, g_source_remove);
  watch_menu (l, NULL);
  g_signal_handlers_disconnect_by_data (gtk_widget_get_screen (GTK_WIDGET (plugin)), l);
  if (l->channel != NULL)
    g_signal_handlers_disconnect_by_data (l->channel, l);
  g_clear_pointer (&l->follow, ln_follow_free);
  g_clear_pointer (&l->spin, ln_spin_free);
  ln_window_free (l->window);
  g_free (l->icon_property);
  g_free (l->icon);
  g_free (l->title_property);
  g_free (l->style_property);
  g_free (l->hidden_property);
  g_free (l->spin_property);
  g_free (l->title);
  if (l->xfconf)
    xfconf_shutdown ();
  g_free (l);
}

/* The Start button's own shape, so it is never the theme's square box: flat, and a round patch 4 px inside the
 * button when pointed at or open, off the screen's edge (the whole button, up to the screen's corner, still takes the
 * click). In the panel's process the panel's own styles beat a theme's, and a look's (part of the theme), for the
 * colour and the corners, so this sits at the application's priority. The patch is the button's text colour, faint:
 * a look tints it with `color` on #caramos-launcher-1 button. button-title's words (launcher-2) have room on both sides,
 * in the round patch. */
static const char BUTTON_CSS[] =
  "#caramos-launcher-button {"
  "  padding: 4px;"
  "  border: none;"
  "  border-radius: 999px;"
  "  background-image: none;"
  "  background-color: transparent;"
  "  background-clip: content-box;"
  "  box-shadow: none;"
  "  outline: none;"
  "}"
  "#caramos-launcher-button:hover {"
  "  background-color: alpha(currentColor, 0.10);"
  "}"
  "#caramos-launcher-button:active,"
  "#caramos-launcher-button:checked {"
  "  background-color: alpha(currentColor, 0.16);"
  "}"
  "#caramos-launcher-button .caramos-launcher-label {"
  "  padding: 0 6px;"
  "}";

static void
button_style_load (GtkWidget *button)
{
  static gboolean loaded = FALSE;
  g_autoptr (GtkCssProvider) provider = NULL;

  if (loaded)
    return;
  loaded = TRUE;
  provider = gtk_css_provider_new ();
  gtk_css_provider_load_from_data (provider, BUTTON_CSS, -1, NULL);
  gtk_style_context_add_provider_for_screen (gtk_widget_get_screen (button), GTK_STYLE_PROVIDER (provider),
                                             GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
}

static void
construct (XfcePanelPlugin *plugin)
{
  Launcher *l = g_new0 (Launcher, 1);
  g_autoptr (GError) error = NULL;

  stay_loaded ();
  ln_i18n_init ();
  ln_style_load ();
  l->plugin = plugin;
  l->cancellable = g_cancellable_new ();
  l->window = ln_window_new ();
  ln_window_on_open_changed (l->window, on_open_changed, l);

  l->xfconf = xfconf_init (&error);
  if (l->xfconf)
    {
      const char *base = xfce_panel_plugin_get_property_base (plugin);
      g_autofree char *recent_property = g_strconcat (base, "/recent", NULL);
      g_auto (GStrv) recent = NULL;

      l->channel = xfconf_channel_get ("xfce4-panel");
      l->icon_property = g_strconcat (base, "/button-icon", NULL);
      l->icon = xfconf_channel_get_string (l->channel, l->icon_property, NULL);
      l->title_property = g_strconcat (base, "/button-title", NULL);
      l->title = xfconf_channel_get_string (l->channel, l->title_property, NULL);
      l->style_property = g_strconcat (base, "/button-style", NULL);
      l->hidden_property = g_strconcat (base, "/button-hidden", NULL);
      l->hidden = xfconf_channel_get_bool (l->channel, l->hidden_property, FALSE);
      {
        g_autofree char *style = xfconf_channel_get_string (l->channel, l->style_property, NULL);

        l->style = ln_button_style_parse (style);
      }
      recent = xfconf_channel_get_string_list (l->channel, recent_property);
      ln_window_set_recent_seed (l->window, (const char *const *) recent);
      g_signal_connect (l->channel, "property-changed", G_CALLBACK (on_property_changed), l);
      l->follow = ln_follow_new (l->channel, base, l->window);
    }
  else
    g_warning ("launcher: xfconf: %s", error->message);

  l->button = xfce_panel_create_toggle_button ();
  gtk_widget_set_name (l->button, "caramos-launcher-button");
  button_style_load (l->button);
  atk_object_set_name (gtk_widget_get_accessible (l->button), _("Apps"));
  gtk_widget_set_tooltip_text (l->button, NULL);
  gtk_container_add (GTK_CONTAINER (l->button), ln_button_box_new (&l->image, &l->label));
  {
    g_autofree char *motion = g_build_filename (g_get_user_config_dir (), "caramos", "look", "motion.json", NULL);

    l->spin = ln_spin_new (l->image, motion);
  }
  if (l->channel != NULL)
    {
      l->spin_property = g_strconcat (xfce_panel_plugin_get_property_base (plugin), "/button-spin", NULL);
      ln_spin_set_enabled (l->spin, xfconf_channel_get_bool (l->channel, l->spin_property, FALSE));
    }
  /* "Khế động": the pointer coming onto the button and a press turn it too. */
  g_signal_connect_swapped (l->button, "enter-notify-event", G_CALLBACK (spin_on_event), l);
  g_signal_connect_swapped (l->button, "button-press-event", G_CALLBACK (spin_on_event), l);
  gtk_container_add (GTK_CONTAINER (plugin), l->button);
  xfce_panel_plugin_add_action_widget (plugin, l->button);
  xfce_panel_plugin_set_small (plugin, TRUE);
  g_signal_connect (l->button, "toggled", G_CALLBACK (on_toggled), l);
  g_signal_connect (plugin, "size-changed", G_CALLBACK (on_size_changed), l);
  g_signal_connect (plugin, "remote-event", G_CALLBACK (on_remote_event), l);
  g_signal_connect (plugin, "free-data", G_CALLBACK (free_data), l);
  g_signal_connect (plugin, "style-updated", G_CALLBACK (on_style_updated), l);
  g_signal_connect (gtk_widget_get_screen (GTK_WIDGET (plugin)), "composited-changed",
                    G_CALLBACK (on_composited_changed), l);
  update_icon (l);
  update_button (l);
  update_look (l);
  gtk_widget_show_all (GTK_WIDGET (plugin));
  update_hidden (l);

  load (l);
}

XFCE_PANEL_PLUGIN_REGISTER (construct);
