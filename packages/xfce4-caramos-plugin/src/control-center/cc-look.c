/*
 * CaramOS Control Center for the Xfce panel: the look of CaramOS Looks in use.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-look.h. The record's rules are those of active_look() in the Python Control Center (#131): an id of
 * lowercase letters, digits and dashes, a file of at most 1 MiB.
 */

#include <json-glib/json-glib.h>
#include <string.h>
#include <unistd.h>

#include "cc-appearance.h"
#include "cc-look.h"
#include "cc-lunar.h"

#define MAX_SIZE (1 << 20) /* active.json is a few kB; anything bigger is not one */

struct _CcLook
{
  GObject parent;
  char *active_file;
  char *looks_dir;
  GFileMonitor *monitor;

  gboolean active, dark;
  char *control_center; /* the module's id, NULL when none */
  char *preset;         /* the look's id, NULL when none */
  char *clock_format;
  const char *accent; /* static, from CC_ACCENTS */

  gboolean pending, pending_dark;
};

G_DEFINE_FINAL_TYPE (CcLook, cc_look, G_TYPE_OBJECT)

enum
{
  SIGNAL_CHANGED,
  N_SIGNALS
};
static guint signals[N_SIGNALS];

/* "quick", "caramos-dark": what may name a look or a module (and so a folder under LOOKS_DIR). */
static gboolean
is_id (const char *text)
{
  if (text == NULL || *text == '\0')
    return FALSE;
  for (const char *c = text; *c != '\0'; c++)
    if (!g_ascii_islower (*c) && !g_ascii_isdigit (*c) && *c != '-')
      return FALSE;
  return TRUE;
}

static JsonObject *
object_member (JsonObject *object, const char *member)
{
  JsonNode *node = object != NULL ? json_object_get_member (object, member) : NULL;

  return node != NULL && JSON_NODE_HOLDS_OBJECT (node) ? json_node_get_object (node) : NULL;
}

static const char *
string_member (JsonObject *object, const char *member)
{
  JsonNode *node = object != NULL ? json_object_get_member (object, member) : NULL;

  if (node == NULL || !JSON_NODE_HOLDS_VALUE (node) || json_node_get_value_type (node) != G_TYPE_STRING)
    return NULL;
  return json_node_get_string (node);
}

static gboolean
true_member (JsonObject *object, const char *member)
{
  JsonNode *node = object != NULL ? json_object_get_member (object, member) : NULL;

  return node != NULL && JSON_NODE_HOLDS_VALUE (node) && json_node_get_value_type (node) == G_TYPE_BOOLEAN
         && json_node_get_boolean (node);
}

/* A JSON file's root object, or NULL; PARSER keeps it alive. */
static JsonObject *
read_object (JsonParser *parser, const char *path)
{
  g_autofree char *text = NULL;
  gsize length = 0;
  JsonNode *root;

  if (!g_file_get_contents (path, &text, &length, NULL) || length > MAX_SIZE)
    return NULL;
  if (!json_parser_load_from_data (parser, text, (gssize) length, NULL))
    return NULL;
  root = json_parser_get_root (parser);
  return root != NULL && JSON_NODE_HOLDS_OBJECT (root) ? json_node_get_object (root) : NULL;
}

/* The accent the Control Center module USE brings (its module.json's "accent"), as a CC_ACCENTS name. */
static const char *
module_accent (CcLook *self, const char *use)
{
  g_autoptr (JsonParser) parser = json_parser_new ();
  g_autofree char *path = g_build_filename (self->looks_dir, "modules", "control-center", use, "module.json", NULL);
  const char *accent = string_member (read_object (parser, path), "accent");

  for (guint i = 0; accent != NULL && i < G_N_ELEMENTS (CC_ACCENTS); i++)
    if (strcmp (accent, CC_ACCENTS[i].name) == 0)
      return CC_ACCENTS[i].name;
  return NULL;
}

static char *
engine_path (CcLook *self)
{
  return g_build_filename (self->looks_dir, "engine.py", NULL);
}

void
cc_look_reload (CcLook *self)
{
  g_autoptr (JsonParser) parser = json_parser_new ();
  g_autofree char *engine = engine_path (self);
  JsonObject *look = NULL, *modules;
  gboolean active, dark = FALSE;
  const char *control_center = NULL, *clock_format = NULL, *accent = NULL, *preset = NULL;

  if (g_file_test (engine, G_FILE_TEST_EXISTS))
    look = read_object (parser, self->active_file);
  active = look != NULL && !true_member (look, "restore") && is_id (string_member (look, "preset"));
  if (active)
    {
      dark = g_strcmp0 (string_member (look, "variant"), "dark") == 0;
      modules = object_member (look, "modules");
      control_center = string_member (object_member (modules, "control-center"), "use");
      if (!is_id (control_center))
        control_center = NULL;
      clock_format = string_member (object_member (modules, "clock"), "format");
      preset = string_member (look, "preset");
      if (control_center != NULL)
        accent = module_accent (self, control_center);
    }
  if (active == self->active && dark == self->dark && g_strcmp0 (control_center, self->control_center) == 0
      && g_strcmp0 (clock_format, self->clock_format) == 0 && accent == self->accent
      && g_strcmp0 (preset, self->preset) == 0)
    return;
  self->active = active;
  self->dark = dark;
  g_free (self->control_center);
  self->control_center = g_strdup (control_center);
  g_free (self->clock_format);
  self->clock_format = g_strdup (clock_format);
  self->accent = accent;
  g_free (self->preset);
  self->preset = g_strdup (preset);
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
}

static void
on_file_changed (GFileMonitor *monitor, GFile *file, GFile *other, GFileMonitorEvent event, gpointer user_data)
{
  if (event == G_FILE_MONITOR_EVENT_CHANGES_DONE_HINT || event == G_FILE_MONITOR_EVENT_CREATED
      || event == G_FILE_MONITOR_EVENT_DELETED || event == G_FILE_MONITOR_EVENT_MOVED_IN
      || event == G_FILE_MONITOR_EVENT_RENAMED || event == G_FILE_MONITOR_EVENT_ATTRIBUTE_CHANGED)
    cc_look_reload (user_data);
}

static void
cc_look_dispose (GObject *object)
{
  CcLook *self = CC_LOOK (object);

  if (self->monitor != NULL)
    {
      g_file_monitor_cancel (self->monitor);
      g_signal_handlers_disconnect_by_data (self->monitor, self);
      g_clear_object (&self->monitor);
    }
  G_OBJECT_CLASS (cc_look_parent_class)->dispose (object);
}

static void
cc_look_finalize (GObject *object)
{
  CcLook *self = CC_LOOK (object);

  g_free (self->active_file);
  g_free (self->looks_dir);
  g_free (self->control_center);
  g_free (self->clock_format);
  g_free (self->preset);
  G_OBJECT_CLASS (cc_look_parent_class)->finalize (object);
}

static void
cc_look_class_init (CcLookClass *klass)
{
  GObjectClass *object_class = G_OBJECT_CLASS (klass);

  object_class->dispose = cc_look_dispose;
  object_class->finalize = cc_look_finalize;
  signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 0);
}

static void
cc_look_init (CcLook *self)
{
}

CcLook *
cc_look_new_with_paths (const char *active_file, const char *looks_dir)
{
  CcLook *self = g_object_new (CC_TYPE_LOOK, NULL);
  g_autoptr (GFile) file = g_file_new_for_path (active_file);

  self->active_file = g_strdup (active_file);
  self->looks_dir = g_strdup (looks_dir);
  /* GLib watches a file whose folder is not there yet too (no look applied so far): it looks again every few seconds
   * until the folder comes. */
  self->monitor = g_file_monitor_file (file, G_FILE_MONITOR_WATCH_MOVES, NULL, NULL);
  if (self->monitor != NULL)
    g_signal_connect (self->monitor, "changed", G_CALLBACK (on_file_changed), self);
  cc_look_reload (self);
  return self;
}

CcLook *
cc_look_new (void)
{
  g_autofree char *active = g_build_filename (g_get_user_config_dir (), "caramos", "look", "active.json", NULL);
  const char *dir = g_getenv ("CARAMOS_CC_LOOKS_DIR"); /* tests, as CARAMOS_CC_DATADIR */

  return cc_look_new_with_paths (active, dir != NULL && dir[0] != '\0' ? dir : CC_LOOK_DIR);
}

gboolean
cc_look_active (CcLook *self)
{
  return self->active;
}

gboolean
cc_look_dark (CcLook *self)
{
  if (self->pending)
    return self->pending_dark;
  return self->active && self->dark;
}

gboolean
cc_look_installed (CcLook *self)
{
  g_autofree char *engine = engine_path (self);

  return g_file_test (engine, G_FILE_TEST_EXISTS);
}

char *
cc_look_name (CcLook *self, const char *language)
{
  g_autoptr (JsonParser) parser = json_parser_new ();
  g_autofree char *file = NULL, *path = NULL;
  JsonObject *names;
  const char *name = NULL;
  const char *const suffixes[] = { " sáng", " tối", ", light", ", dark" };
  char *result;

  if (!self->active || self->preset == NULL)
    return NULL;
  file = g_strconcat (self->preset, ".json", NULL);
  path = g_build_filename (self->looks_dir, "presets", file, NULL);
  names = object_member (read_object (parser, path), "name");
  if (g_strcmp0 (language, "vi") != 0)
    name = string_member (names, "en");
  if (name == NULL || *name == '\0')
    name = string_member (names, "vi");
  if (name == NULL || *name == '\0')
    name = self->preset;
  result = g_strdup (name);
  for (guint i = 0; i < G_N_ELEMENTS (suffixes); i++)
    if (g_str_has_suffix (result, suffixes[i]) && strlen (result) > strlen (suffixes[i]))
      {
        result[strlen (result) - strlen (suffixes[i])] = '\0';
        break;
      }
  return result;
}

const char *
cc_look_control_center (CcLook *self)
{
  return self->active ? self->control_center : NULL;
}

gboolean
cc_look_quick (CcLook *self)
{
  return self->active && g_strcmp0 (self->control_center, "quick") == 0;
}

gboolean
cc_look_tahoe (CcLook *self)
{
  return self->active && g_strcmp0 (self->control_center, "tahoe") == 0;
}

gboolean
cc_look_date_lunar (CcLook *self)
{
  return self->active && g_strcmp0 (self->clock_format, "date-lunar") == 0;
}

const char *
cc_look_accent (CcLook *self)
{
  return self->active ? self->accent : NULL;
}

/* Cinnamon keeps the menus of a look's panel 7 px from the screen's edge (the Windows look's calendar, measured at
 * 1920x1080 on 21/12): 6 px here, plus the card's 1 px border. CaramOS cổ điển (no look) keeps 4 px. */
int
cc_look_popup_edge (CcLook *self)
{
  if (cc_look_quick (self))
    return CC_LOOK_QUICK_EDGE;
  return self->active ? 6 : 4;
}

int
cc_look_popup_gap (CcLook *self)
{
  return cc_look_quick (self) ? CC_LOOK_QUICK_GAP : 0;
}

char **
cc_look_variant_argv (CcLook *self, gboolean dark)
{
  char **argv = g_new0 (char *, 6);

  argv[0] = g_strdup ("python3");
  argv[1] = g_strdup ("-I");
  argv[2] = engine_path (self);
  argv[3] = g_strdup ("variant");
  argv[4] = g_strdup (dark ? "dark" : "light");
  return argv;
}

char **
cc_look_strip_width_argv (CcLook *self)
{
  char **argv;

  if (!self->active)
    return NULL;
  argv = g_new0 (char *, 5);
  argv[0] = g_strdup ("python3");
  argv[1] = g_strdup ("-I");
  argv[2] = g_build_filename (self->looks_dir, "session.py", NULL);
  argv[3] = g_strdup ("strip-width");
  return argv;
}

static void
child_setup (gpointer data)
{
  setsid ();
}

static void
on_engine_done (GPid pid, gint status, gpointer user_data)
{
  CcLook *self = user_data;

  g_spawn_close_pid (pid);
  self->pending = FALSE;
  cc_look_reload (self);
  /* The half asked for may already be what the record says (the file changed while it ran): the tile still waits for
   * this to stop waiting. */
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
  g_object_unref (self);
}

gboolean
cc_look_set_dark (CcLook *self, gboolean dark)
{
  g_auto (GStrv) argv = NULL;
  GPid pid;

  if (!self->active || self->pending)
    return FALSE;
  argv = cc_look_variant_argv (self, dark);
  if (!g_spawn_async (NULL, argv, NULL,
                      G_SPAWN_DO_NOT_REAP_CHILD | G_SPAWN_SEARCH_PATH | G_SPAWN_STDOUT_TO_DEV_NULL
                          | G_SPAWN_STDERR_TO_DEV_NULL,
                      child_setup, NULL, &pid, NULL))
    return FALSE;
  self->pending = TRUE;
  self->pending_dark = dark;
  /* The watch keeps the object until the engine ends. */
  g_child_watch_add (pid, on_engine_done, g_object_ref (self));
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
  return TRUE;
}

gboolean
cc_look_pending (CcLook *self)
{
  return self->pending;
}

char *
cc_look_date_pill_markup (GDateTime *now, const char *language, gboolean vertical)
{
  CcLunarDate lunar = cc_lunar_date (g_date_time_get_day_of_month (now), g_date_time_get_month (now),
                                     g_date_time_get_year (now));
  g_autofree char *date = g_date_time_format (now, "%-d/%-m");
  gboolean marked = cc_lunar_marked (lunar);

  if (lunar.day == 0)
    return g_strdup (date != NULL ? date : "");
  return g_strdup_printf ("%s%s<span weight=\"normal\" %s=\"%s\">%d/%d%s</span>", date != NULL ? date : "",
                          vertical ? "\n" : "  ", marked ? "foreground" : "alpha", marked ? CC_LOOK_LUNAR_MARK : "62%",
                          lunar.day, lunar.month, cc_lunar_is_vietnamese (language) && !vertical ? " âm" : "");
}
