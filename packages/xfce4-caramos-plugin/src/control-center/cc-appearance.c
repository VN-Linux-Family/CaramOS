/*
 * CaramOS Control Center for the Xfce panel: dark mode and the accent colour.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <gio/gio.h>
#include <json-glib/json-glib.h>
#include <string.h>

#include "cc-appearance.h"
#include "cc-text.h"
#include "cc-xfconf.h"

#define STYLES_FILE "/usr/share/cinnamon/styles.d/30_caramos.styles"
#define PORTAL_SCHEMA "org.x.apps.portal"
#define ACCENT_SCHEMA "net.vietnamlinuxfamily.caramos.control-center"
#define WALLPAPERS "/usr/share/backgrounds/CaramOS"

const CcAccent CC_ACCENTS[8] = {
  { "orange", "#f59f22" }, { "blue", "#3584e4" },   { "teal", "#1a9aa0" }, { "green", "#2e9e57" },
  { "purple", "#8c5dd8" }, { "pink", "#d9488b" },   { "red", "#e0353b" },  { "graphite", "#66707c" },
};

/* A style's variant of one mode: the GTK theme, the icons and the cursor (the last two may be ""). */
typedef struct
{
  char *name;
  char *gtk;
  char *icons;
  char *cursor;
} Variant;

struct _CcAppearance
{
  GObject parent;
  Variant *light, *dark;
  gboolean xfconf_started;
  XfconfChannel *xsettings, *xfwm4, *desktop;
  GSettings *portal, *accent_settings;
  char *wallpapers_dir;
  char **themes_dirs;
  CcLook *look; /* NULL when none was given */
};

G_DEFINE_FINAL_TYPE (CcAppearance, cc_appearance, G_TYPE_OBJECT)

enum
{
  SIGNAL_CHANGED,
  N_SIGNALS
};
static guint signals[N_SIGNALS];

/* ---- the styles file ---- */

static void
variant_free (Variant *variant)
{
  if (variant == NULL)
    return;
  g_free (variant->name);
  g_free (variant->gtk);
  g_free (variant->icons);
  g_free (variant->cursor);
  g_free (variant);
}

static char *
string_member (JsonObject *object, const char *member)
{
  JsonNode *node = json_object_get_member (object, member);

  if (node != NULL && JSON_NODE_HOLDS_VALUE (node) && json_node_get_value_type (node) == G_TYPE_STRING)
    return g_strdup (json_node_get_string (node));
  return g_strdup ("");
}

/* The default entry of a mode (the one whose "default" is the string "true", as the Python compares its str()), else
 * the first with a "gtk"; NULL when there is none. */
static Variant *
pick_variant (JsonObject *style, const char *mode)
{
  JsonNode *list = json_object_get_member (style, mode);
  JsonObject *chosen = NULL;

  if (list == NULL || !JSON_NODE_HOLDS_ARRAY (list))
    return NULL;
  for (guint i = 0, n = json_array_get_length (json_node_get_array (list)); i < n; i++)
    {
      JsonNode *node = json_array_get_element (json_node_get_array (list), i);
      JsonObject *entry;
      char *gtk;
      gboolean usable;

      if (!JSON_NODE_HOLDS_OBJECT (node))
        continue;
      entry = json_node_get_object (node);
      gtk = string_member (entry, "gtk");
      usable = gtk[0] != '\0';
      g_free (gtk);
      if (!usable)
        continue;
      if (chosen == NULL)
        chosen = entry;
      {
        char *flag = string_member (entry, "default");
        gboolean is_default = strcmp (flag, "true") == 0;

        g_free (flag);
        if (is_default)
          {
            chosen = entry;
            break;
          }
      }
    }
  if (chosen == NULL)
    return NULL;

  Variant *variant = g_new0 (Variant, 1);

  variant->name = string_member (chosen, "name");
  variant->gtk = string_member (chosen, "gtk");
  variant->icons = string_member (chosen, "icons");
  variant->cursor = string_member (chosen, "cursor");
  return variant;
}

/* The CaramOS light and dark variants (the default of each mode); both NULL when the file cannot be read. */
static void
load_styles (const char *path, Variant **light, Variant **dark)
{
  JsonParser *parser = json_parser_new ();
  JsonNode *root;
  JsonNode *styles;
  JsonObject *style = NULL;

  *light = *dark = NULL;
  if (!json_parser_load_from_file (parser, path, NULL))
    {
      g_object_unref (parser);
      return;
    }
  root = json_parser_get_root (parser);
  if (root == NULL || !JSON_NODE_HOLDS_OBJECT (root))
    {
      g_object_unref (parser);
      return;
    }
  styles = json_object_get_member (json_node_get_object (root), "styles");
  if (styles != NULL && JSON_NODE_HOLDS_ARRAY (styles))
    {
      JsonArray *array = json_node_get_array (styles);

      for (guint i = 0; i < json_array_get_length (array); i++)
        {
          JsonNode *node = json_array_get_element (array, i);

          if (!JSON_NODE_HOLDS_OBJECT (node))
            continue;
          if (style == NULL && i == 0)
            style = json_node_get_object (node);
          {
            char *name = string_member (json_node_get_object (node), "name");
            gboolean ours = strcmp (name, "CaramOS") == 0;

            g_free (name);
            if (ours)
              {
                style = json_node_get_object (node);
                break;
              }
          }
        }
    }
  if (style != NULL)
    {
      *light = pick_variant (style, "light");
      *dark = pick_variant (style, "dark");
    }
  g_object_unref (parser);
}

static gboolean
theme_is_dark (const char *gtk_theme, const Variant *dark)
{
  char *lower;
  gboolean result;

  if (gtk_theme[0] == '\0')
    return FALSE;
  lower = g_ascii_strdown (gtk_theme, -1);
  result = (dark != NULL && strcmp (gtk_theme, dark->gtk) == 0) || strstr (lower, "-dark") != NULL;
  g_free (lower);
  return result;
}

/* ---- wallpapers and xfwm4 themes ---- */

static gboolean
has_xfwm4_theme (CcAppearance *self, const char *name)
{
  for (char **dir = self->themes_dirs; *dir != NULL; dir++)
    {
      char *path = g_build_filename (*dir, name, "xfwm4", NULL);
      gboolean found = g_file_test (path, G_FILE_TEST_IS_DIR);

      g_free (path);
      if (found)
        return TRUE;
    }
  return FALSE;
}

/* The default wallpaper of the other mode (a new string), or NULL to leave a wallpaper the user chose. */
static char *
wallpaper_for (CcAppearance *self, const char *current, gboolean dark)
{
  char *light = g_build_filename (self->wallpapers_dir, "03-sage-mist-2k.jpg", NULL);
  char *night = g_build_filename (self->wallpapers_dir, "02-indigo-night-2k.jpg", NULL);
  char *target = NULL;

  if (dark && (strcmp (current, light) == 0 || strcmp (current, "/usr/share/backgrounds/caramos/default.png") == 0
               || strcmp (current, "/usr/share/backgrounds/caramos/03-sage-mist-2k.jpg") == 0))
    target = g_strdup (night);
  else if (!dark && strcmp (current, night) == 0)
    target = g_strdup (light);
  g_free (light);
  g_free (night);
  return target;
}

static void
switch_wallpaper (CcAppearance *self, gboolean dark)
{
  GHashTable *properties;
  GList *names, *l;

  if (self->desktop == NULL)
    return;
  properties = xfconf_channel_get_properties (self->desktop, "/backdrop");
  if (properties == NULL)
    return;
  names = g_hash_table_get_keys (properties);
  for (l = names; l != NULL; l = l->next)
    {
      const char *property = l->data;
      char *current, *target;

      if (!g_str_has_suffix (property, "/last-image"))
        continue;
      current = xfconf_channel_get_string (self->desktop, property, "");
      target = wallpaper_for (self, current, dark);
      if (target != NULL && g_file_test (target, G_FILE_TEST_EXISTS))
        xfconf_channel_set_string (self->desktop, property, target);
      g_free (target);
      g_free (current);
    }
  g_list_free (names);
  g_hash_table_destroy (properties);
}

/* ---- object ---- */

static void
on_xsettings_changed (XfconfChannel *channel, const char *property, const GValue *value, gpointer user_data)
{
  if (g_strcmp0 (property, "/Net/ThemeName") == 0 || g_strcmp0 (property, "/Net/IconThemeName") == 0)
    g_signal_emit (user_data, signals[SIGNAL_CHANGED], 0);
}

static void
on_accent_changed (GSettings *settings, const char *key, gpointer user_data)
{
  g_signal_emit (user_data, signals[SIGNAL_CHANGED], 0);
}

static GSettings *
settings_if_installed (GSettingsSchemaSource *source, const char *schema)
{
  GSettingsSchema *found = source != NULL ? g_settings_schema_source_lookup (source, schema, TRUE) : NULL;
  GSettings *settings;

  if (found == NULL)
    return NULL;
  g_settings_schema_unref (found);
  settings = g_settings_new (schema);
  return settings;
}

/* The probe found no xfconfd: the theme is not ours to switch after all. */
static void
on_xfconf_gone (gpointer data)
{
  CcAppearance *self = data;

  g_signal_handlers_disconnect_by_data (self->xsettings, self);
  self->xsettings = self->xfwm4 = self->desktop = NULL;
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
}

static void
on_look_changed (CcLook *look, gpointer user_data)
{
  g_signal_emit (user_data, signals[SIGNAL_CHANGED], 0);
}

static void
cc_appearance_dispose (GObject *object)
{
  CcAppearance *self = CC_APPEARANCE (object);

  if (self->look != NULL)
    {
      g_signal_handlers_disconnect_by_data (self->look, self);
      g_clear_object (&self->look);
    }
  cc_xfconf_unwatch (on_xfconf_gone, self);
  if (self->xsettings != NULL)
    g_signal_handlers_disconnect_by_data (self->xsettings, self);
  if (self->accent_settings != NULL)
    g_signal_handlers_disconnect_by_data (self->accent_settings, self);
  self->xsettings = self->xfwm4 = self->desktop = NULL;
  g_clear_object (&self->portal);
  g_clear_object (&self->accent_settings);
  if (self->xfconf_started)
    {
      self->xfconf_started = FALSE;
      cc_xfconf_stop ();
    }
  G_OBJECT_CLASS (cc_appearance_parent_class)->dispose (object);
}

static void
cc_appearance_finalize (GObject *object)
{
  CcAppearance *self = CC_APPEARANCE (object);

  variant_free (self->light);
  variant_free (self->dark);
  g_free (self->wallpapers_dir);
  g_strfreev (self->themes_dirs);
  G_OBJECT_CLASS (cc_appearance_parent_class)->finalize (object);
}

static void
cc_appearance_class_init (CcAppearanceClass *klass)
{
  GObjectClass *object_class = G_OBJECT_CLASS (klass);

  object_class->dispose = cc_appearance_dispose;
  object_class->finalize = cc_appearance_finalize;
  signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 0);
}

static void
cc_appearance_init (CcAppearance *self)
{
}

CcAppearance *
cc_appearance_new_with_paths (const char *styles_file, const char *const *themes_dirs, const char *wallpapers_dir)
{
  CcAppearance *self = g_object_new (CC_TYPE_APPEARANCE, NULL);
  GSettingsSchemaSource *source = g_settings_schema_source_get_default ();

  load_styles (styles_file, &self->light, &self->dark);
  self->themes_dirs = g_strdupv ((char **) themes_dirs);
  self->wallpapers_dir = g_strdup (wallpapers_dir);
  if (cc_xfconf_start ("appearance"))
    {
      self->xfconf_started = TRUE;
      self->xsettings = xfconf_channel_get ("xsettings");
      self->xfwm4 = xfconf_channel_get ("xfwm4");
      self->desktop = xfconf_channel_get ("xfce4-desktop");
      g_signal_connect (self->xsettings, "property-changed", G_CALLBACK (on_xsettings_changed), self);
      cc_xfconf_watch (on_xfconf_gone, self);
    }
  self->portal = settings_if_installed (source, PORTAL_SCHEMA);
  self->accent_settings = settings_if_installed (source, ACCENT_SCHEMA);
  if (self->accent_settings != NULL)
    g_signal_connect (self->accent_settings, "changed", G_CALLBACK (on_accent_changed), self);
  return self;
}

CcAppearance *
cc_appearance_new (void)
{
  char *home_themes = g_build_filename (g_get_home_dir (), ".themes", NULL);
  char *local_themes = g_build_filename (g_get_home_dir (), ".local", "share", "themes", NULL);
  const char *const dirs[] = { "/usr/share/themes", home_themes, local_themes, NULL };
  CcAppearance *self = cc_appearance_new_with_paths (STYLES_FILE, dirs, WALLPAPERS);

  g_free (home_themes);
  g_free (local_themes);
  return self;
}

void
cc_appearance_set_look (CcAppearance *self, CcLook *look)
{
  if (self->look != NULL)
    {
      g_signal_handlers_disconnect_by_data (self->look, self);
      g_clear_object (&self->look);
    }
  if (look != NULL)
    {
      self->look = g_object_ref (look);
      g_signal_connect (look, "changed", G_CALLBACK (on_look_changed), self);
    }
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
}

static gboolean
look_active (CcAppearance *self)
{
  return self->look != NULL && cc_look_active (self->look);
}

gboolean
cc_appearance_available (CcAppearance *self)
{
  return look_active (self) || (self->xsettings != NULL && self->light != NULL && self->dark != NULL);
}

gboolean
cc_appearance_dark_pending (CcAppearance *self)
{
  return self->look != NULL && cc_look_pending (self->look);
}

char *
cc_appearance_gtk_theme (CcAppearance *self)
{
  return self->xsettings != NULL ? xfconf_channel_get_string (self->xsettings, "/Net/ThemeName", "") : g_strdup ("");
}

gboolean
cc_appearance_is_dark (CcAppearance *self)
{
  char *theme;
  gboolean dark;

  /* A look's theme layer (caramos-look-a, -b) says nothing of its half: the look's record does. */
  if (look_active (self) || cc_appearance_dark_pending (self))
    return cc_look_dark (self->look);
  theme = cc_appearance_gtk_theme (self);
  dark = theme_is_dark (theme, self->dark);

  g_free (theme);
  return dark;
}

/* Icons or a cursor the user picked in Appearance (square Mint-Y icons, say) stay: only CaramOS's own light and dark
 * sets are swapped for each other. */
static void
swap_ours (CcAppearance *self, const char *property, const char *wanted, const char *light, const char *dark)
{
  char *current = xfconf_channel_get_string (self->xsettings, property, "");

  if (wanted[0] != '\0'
      && (current[0] == '\0' || (light[0] != '\0' && strcmp (current, light) == 0)
          || (dark[0] != '\0' && strcmp (current, dark) == 0)))
    xfconf_channel_set_string (self->xsettings, property, wanted);
  g_free (current);
}

void
cc_appearance_set_dark (CcAppearance *self, gboolean dark)
{
  const Variant *variant = dark ? self->dark : self->light;

  /* A look has its own halves (theme, icons, wallpaper, its bars): its engine switches them, and CaramOS Looks' Undo
   * can take it back. Nothing of CaramOS's own style is written. */
  if (look_active (self))
    {
      cc_look_set_dark (self->look, dark);
      return;
    }
  if (!cc_appearance_available (self) || variant == NULL)
    return;
  if (self->portal != NULL)
    g_settings_set_string (self->portal, "color-scheme", dark ? "prefer-dark" : "default");
  xfconf_channel_set_string (self->xsettings, "/Net/ThemeName", variant->gtk);
  swap_ours (self, "/Net/IconThemeName", variant->icons, self->light->icons, self->dark->icons);
  swap_ours (self, "/Gtk/CursorThemeName", variant->cursor, self->light->cursor, self->dark->cursor);
  if (has_xfwm4_theme (self, variant->gtk))
    xfconf_channel_set_string (self->xfwm4, "/general/theme", variant->gtk);
  switch_wallpaper (self, dark);
}

/* ---- accent and volume step ---- */

/* A schema of another version may lack a key; GSettings would abort on it. */
static gboolean
has_key (CcAppearance *self, const char *key)
{
  GSettingsSchema *schema;
  gboolean has;

  if (self->accent_settings == NULL)
    return FALSE;
  g_object_get (self->accent_settings, "settings-schema", &schema, NULL);
  has = g_settings_schema_has_key (schema, key);
  g_settings_schema_unref (schema);
  return has;
}

gboolean
cc_appearance_has_volume_step (CcAppearance *self)
{
  return has_key (self, "volume-step");
}

int
cc_appearance_volume_step (CcAppearance *self)
{
  int step = cc_appearance_has_volume_step (self) ? g_settings_get_int (self->accent_settings, "volume-step") : 5;

  if (step == 0)
    step = 5;
  return CLAMP (step, 1, 20);
}

void
cc_appearance_set_volume_step (CcAppearance *self, int step)
{
  if (cc_appearance_has_volume_step (self))
    g_settings_set_int (self->accent_settings, "volume-step", step);
}

char *
cc_appearance_accent_choice (CcAppearance *self)
{
  return has_key (self, "accent-color") ? g_settings_get_string (self->accent_settings, "accent-color")
                                        : g_strdup ("orange");
}

const char *
cc_appearance_accent_for_mode (CcAppearance *self)
{
  const char *look_accent = self->look != NULL ? cc_look_accent (self->look) : NULL;
  char *theme;
  const char *accent;

  /* "Follow the theme" under a look: its Control Center's accent (green for the quick settings, blue for the Windows
   * and macOS ones); a look's theme layer name (caramos-look-a) would give orange. */
  for (guint i = 0; look_accent != NULL && i < G_N_ELEMENTS (CC_ACCENTS); i++)
    if (strcmp (look_accent, CC_ACCENTS[i].name) == 0)
      return CC_ACCENTS[i].color;
  theme = cc_appearance_gtk_theme (self);
  accent = cc_accent_for_theme (theme);

  g_free (theme);
  return accent;
}

char *
cc_appearance_accent_color (CcAppearance *self)
{
  char *choice = cc_appearance_accent_choice (self);
  char *result = NULL;

  if (strcmp (choice, "custom") == 0 && has_key (self, "custom-accent"))
    {
      char *custom = g_settings_get_string (self->accent_settings, "custom-accent");

      if (strlen (custom) == 7 && custom[0] == '#')
        result = custom;
      else
        g_free (custom);
    }
  for (guint i = 0; result == NULL && i < G_N_ELEMENTS (CC_ACCENTS); i++)
    if (strcmp (choice, CC_ACCENTS[i].name) == 0)
      result = g_strdup (CC_ACCENTS[i].color);
  if (result == NULL)
    result = g_strdup (cc_appearance_accent_for_mode (self));
  g_free (choice);
  return result;
}

char *
cc_appearance_custom_accent (CcAppearance *self)
{
  return has_key (self, "custom-accent") ? g_settings_get_string (self->accent_settings, "custom-accent")
                                         : g_strdup ("");
}

void
cc_appearance_set_accent (CcAppearance *self, const char *choice)
{
  if (has_key (self, "accent-color"))
    g_settings_set_string (self->accent_settings, "accent-color", choice);
}
