/*
 * CaramOS Control Center for the Xfce panel: tray icons in the colours of the theme.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <math.h>
#include <string.h>

#include "cc-tray-icons.h"
#include "cc-util.h"

#define SEEN_FILE "caramos-control-center-tray-themes" /* in XDG_RUNTIME_DIR: the theme and icon theme, a line each */

char *
cc_tray_to_hex (double red, double green, double blue)
{
  double channels[3] = { red, green, blue };
  unsigned int value[3];

  /* Python's round() goes to the even number at a half, as nearbyint does. */
  for (int i = 0; i < 3; i++)
    value[i] = (unsigned int) nearbyint (MAX (0.0, MIN (1.0, channels[i])) * 255);
  return g_strdup_printf ("#%02x%02x%02x", value[0], value[1], value[2]);
}

char **
cc_tray_refresh_args (const char *theme_before, const char *icons_before, const char *theme_after,
                      const char *icons_after, const char *colour)
{
  GPtrArray *args = g_ptr_array_new ();
  gboolean theme = g_strcmp0 (theme_before, theme_after) != 0;
  gboolean icons = g_strcmp0 (icons_before, icons_after) != 0;

  if (!theme && !icons)
    {
      g_ptr_array_free (args, TRUE);
      return NULL;
    }
  if (colour != NULL && *colour != '\0')
    {
      g_ptr_array_add (args, g_strdup ("--tray-colour"));
      g_ptr_array_add (args, g_strdup (colour));
    }
  if (theme)
    g_ptr_array_add (args, g_strdup ("--theme"));
  if (icons)
    g_ptr_array_add (args, g_strdup ("--icons"));
  g_ptr_array_add (args, NULL);
  return (char **) g_ptr_array_free (args, FALSE);
}

char *
cc_tray_widget_colour (GtkWidget *widget)
{
  GtkStyleContext *context;
  GdkRGBA colour;

  if (widget == NULL)
    return NULL;
  context = gtk_widget_get_style_context (widget);
  gtk_style_context_save (context);
  gtk_style_context_set_state (context, GTK_STATE_FLAG_NORMAL);
  gtk_style_context_get_color (context, GTK_STATE_FLAG_NORMAL, &colour);
  gtk_style_context_restore (context);
  return cc_tray_to_hex (colour.red, colour.green, colour.blue);
}

struct _CcTrayIcons
{
  GObject parent;
  CcTrayColourFunc colour;
  gpointer user_data;
  GtkSettings *settings;
  char *theme, *icons; /* seen last */
  char *path;          /* the file that keeps them for the session, NULL without XDG_RUNTIME_DIR */
  guint timeout;
};

G_DEFINE_FINAL_TYPE (CcTrayIcons, cc_tray_icons, G_TYPE_OBJECT)

/* The theme and icon theme kept by an earlier object of this session: THEME and ICONS to free, or FALSE. */
static gboolean
load_seen (const char *path, char **theme, char **icons)
{
  char *text = NULL;
  char **lines;
  gboolean found;

  if (path == NULL || !g_file_get_contents (path, &text, NULL, NULL))
    return FALSE;
  if (!g_utf8_validate (text, -1, NULL))
    {
      g_free (text);
      return FALSE;
    }
  lines = g_strsplit (text, "\n", -1);
  found = g_strv_length (lines) >= 2 && lines[0][0] != '\0';
  if (found)
    {
      *theme = g_strdup (lines[0]);
      *icons = g_strdup (lines[1]);
    }
  g_strfreev (lines);
  g_free (text);
  return found;
}

static void
save_seen (const char *path, const char *theme, const char *icons)
{
  char *text;
  GError *error = NULL;

  if (path == NULL)
    return;
  text = g_strdup_printf ("%s\n%s\n", theme, icons);
  if (!g_file_set_contents (path, text, -1, &error))
    {
      g_warning ("tray icons: %s not written: %s", path, error->message);
      g_error_free (error);
    }
  g_free (text);
}

/* The theme and icon theme the session's programs get; "" when unknown. */
static void
current_themes (CcTrayIcons *self, char **theme, char **icons)
{
  g_object_get (self->settings, "gtk-theme-name", theme, "gtk-icon-theme-name", icons, NULL);
  if (*theme == NULL)
    *theme = g_strdup ("");
  if (*icons == NULL)
    *icons = g_strdup ("");
}

static gboolean
settled (gpointer data)
{
  CcTrayIcons *self = data;
  char *theme, *icons, *colour;
  char **args;

  self->timeout = 0;
  current_themes (self, &theme, &icons);
  colour = self->colour != NULL ? self->colour (self->user_data) : NULL;
  args = cc_tray_refresh_args (self->theme, self->icons, theme, icons, colour);
  g_free (self->theme);
  g_free (self->icons);
  self->theme = theme;
  self->icons = icons;
  save_seen (self->path, theme, icons);
  if (args != NULL)
    {
      GPtrArray *argv = g_ptr_array_new ();

      g_info ("theme %s, icons %s: tray icons drawn again", theme, icons);
      g_ptr_array_add (argv, (char *) CC_TRAY_REFRESH);
      for (char **arg = args; *arg != NULL; arg++)
        g_ptr_array_add (argv, *arg);
      g_ptr_array_add (argv, NULL);
      cc_spawn ((const char *const *) argv->pdata);
      g_ptr_array_free (argv, TRUE);
      g_strfreev (args);
    }
  g_free (colour);
  return G_SOURCE_REMOVE;
}

/* The tile writes the theme, the icon theme and the cursor one after the other: wait until it is done, and start the
 * wait again at each change. */
static void
on_changed (GObject *settings, GParamSpec *pspec, gpointer data)
{
  CcTrayIcons *self = data;

  if (self->timeout != 0)
    g_source_remove (self->timeout);
  self->timeout = g_timeout_add (CC_TRAY_SETTLE_MS, settled, self);
}

static void
cc_tray_icons_dispose (GObject *object)
{
  CcTrayIcons *self = CC_TRAY_ICONS (object);

  if (self->timeout != 0)
    g_source_remove (self->timeout);
  self->timeout = 0;
  if (self->settings != NULL)
    g_signal_handlers_disconnect_by_data (self->settings, self);
  g_clear_object (&self->settings);
  G_OBJECT_CLASS (cc_tray_icons_parent_class)->dispose (object);
}

static void
cc_tray_icons_finalize (GObject *object)
{
  CcTrayIcons *self = CC_TRAY_ICONS (object);

  g_free (self->theme);
  g_free (self->icons);
  g_free (self->path);
  G_OBJECT_CLASS (cc_tray_icons_parent_class)->finalize (object);
}

static void
cc_tray_icons_class_init (CcTrayIconsClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_tray_icons_dispose;
  G_OBJECT_CLASS (klass)->finalize = cc_tray_icons_finalize;
}

static void
cc_tray_icons_init (CcTrayIcons *self)
{
}

CcTrayIcons *
cc_tray_icons_new (CcTrayColourFunc colour, gpointer user_data)
{
  CcTrayIcons *self = g_object_new (CC_TYPE_TRAY_ICONS, NULL);
  const char *runtime = g_getenv ("XDG_RUNTIME_DIR");
  char *kept_theme = NULL, *kept_icons = NULL;

  self->colour = colour;
  self->user_data = user_data;
  self->path = runtime != NULL && *runtime != '\0' ? g_build_filename (runtime, SEEN_FILE, NULL) : NULL;
  self->settings = g_object_ref (gtk_settings_get_default ());
  current_themes (self, &self->theme, &self->icons);
  g_signal_connect (self->settings, "notify::gtk-theme-name", G_CALLBACK (on_changed), self);
  g_signal_connect (self->settings, "notify::gtk-icon-theme-name", G_CALLBACK (on_changed), self);
  if (load_seen (self->path, &kept_theme, &kept_icons)
      && (strcmp (kept_theme, self->theme) != 0 || strcmp (kept_icons, self->icons) != 0))
    {
      /* Started again in another theme (the panel, by Tùy biến): draw them again. */
      g_free (self->theme);
      g_free (self->icons);
      self->theme = kept_theme;
      self->icons = kept_icons;
      on_changed (NULL, NULL, self);
    }
  else
    {
      g_free (kept_theme);
      g_free (kept_icons);
      save_seen (self->path, self->theme, self->icons);
    }
  return self;
}
