/*
 * CaramOS launcher for the Xfce panel: apps to get from the App Center.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See ln-appcenter.h. A port of the matching of caramosSearch.js (words, wordScore, fieldScore, suggest,
 * makeInstalled, appCenterLink): keep the two the same.
 */

#include "ln-appcenter.h"

#include <gio/gdesktopappinfo.h>
#include <json-glib/json-glib.h>
#include <string.h>

/* CARAMOS_LN_APP_CENTER, for the tests: the folder of the App Center's catalog.json, alternatives.json and icons. */
#define APP_CENTER_DIR "/usr/share/caramos-app-center"
#define DATA_SECONDS 600
#define SUGGEST_THRESHOLD 0.75
#define TYPO_LENGTH 5
#define LINK_PREFIX "caramos-app://install/"
#define STRONG_SUGGESTION 1.0
#define WEAK_APP 0.85

/* ---- words ---- */

static gboolean
has_word (GPtrArray *words, const char *word)
{
  for (guint i = 0; i < words->len; i++)
    if (g_str_equal (words->pdata[i], word))
      return TRUE;
  return FALSE;
}

/* The folded words of TEXT, split at anything but a letter or a digit, into OUT; only new ones when UNIQUE. */
static void
split_into (GPtrArray *out, const char *text, gboolean unique)
{
  g_autofree char *folded = ln_fold (text);
  GString *word = g_string_new (NULL);

  for (const char *p = folded;; p = g_utf8_next_char (p))
    {
      gunichar c = *p != '\0' ? g_utf8_get_char (p) : 0;

      if (c != 0 && g_unichar_isalnum (c))
        g_string_append_unichar (word, c);
      else if (word->len > 0)
        {
          if (!unique || !has_word (out, word->str))
            g_ptr_array_add (out, g_strdup (word->str));
          g_string_truncate (word, 0);
        }
      if (c == 0)
        break;
    }
  g_string_free (word, TRUE);
}

/* The words of a text, folded; a name written in camel case ("AnyDesk", "OBSStudio") also gives its parts. */
static GPtrArray *
words_of (const char *text)
{
  GPtrArray *out = g_ptr_array_new_with_free_func (g_free);
  glong n = 0;
  gunichar *u;
  GString *camel;

  if (text == NULL || *text == '\0')
    return out;
  split_into (out, text, FALSE);
  u = g_utf8_to_ucs4_fast (text, -1, &n);
  camel = g_string_new (NULL);
  for (glong i = 0; i < n; i++)
    {
      if (i > 0 && g_unichar_isupper (u[i])
          && (g_unichar_islower (u[i - 1])
              || (g_unichar_isupper (u[i - 1]) && i + 1 < n && g_unichar_islower (u[i + 1]))))
        g_string_append_c (camel, ' ');
      g_string_append_unichar (camel, u[i]);
    }
  if (!g_str_equal (camel->str, text))
    split_into (out, camel->str, TRUE);
  g_string_free (camel, TRUE);
  g_free (u);
  return out;
}

/* Whether A and B differ by at most one letter: one changed, added, dropped, or two neighbours swapped. */
static gboolean
within_one (const char *a8, const char *b8)
{
  glong al = 0, bl = 0, i = 0;
  g_autofree gunichar *a = g_utf8_to_ucs4_fast (a8, -1, &al);
  g_autofree gunichar *b = g_utf8_to_ucs4_fast (b8, -1, &bl);

  if (al == bl && memcmp (a, b, al * sizeof (gunichar)) == 0)
    return TRUE;
  if (ABS (al - bl) > 1)
    return FALSE;
  while (i < al && i < bl && a[i] == b[i])
    i++;
  if (al == bl)
    {
      /* One changed (the rest after it the same), or two neighbours swapped. */
      if (i + 1 >= al || memcmp (a + i + 1, b + i + 1, (al - i - 1) * sizeof (gunichar)) == 0)
        return TRUE;
      return i + 1 < al && a[i] == b[i + 1] && a[i + 1] == b[i]
             && (i + 2 >= al || memcmp (a + i + 2, b + i + 2, (al - i - 2) * sizeof (gunichar)) == 0);
    }
  {
    gunichar *longer = al > bl ? a : b, *shorter = al > bl ? b : a;
    glong ll = MAX (al, bl);

    /* longer.slice(i + 1) === shorter.slice(i) */
    return i + 1 >= ll || memcmp (longer + i + 1, shorter + i, (ll - i - 1) * sizeof (gunichar)) == 0;
  }
}

/* How well one typed word matches the best word of a field: 1 the whole word, up to 0.95 its beginning, 0.5 inside
 * it (not when STRICT), 0.45 with one letter wrong (only when TYPOS, for words of 5 letters or more). */
static double
word_score (const char *typed, GPtrArray *field, gboolean strict, gboolean typos)
{
  glong tl = g_utf8_strlen (typed, -1);
  double best = 0;

  for (guint i = 0; i < field->len; i++)
    {
      const char *word = field->pdata[i];
      double score = 0;

      if (g_str_equal (word, typed))
        score = 1;
      else if (g_str_has_prefix (word, typed))
        score = 0.75 + 0.2 * tl / g_utf8_strlen (word, -1);
      else if (!strict && tl >= 3 && strstr (word, typed) != NULL)
        score = 0.5;
      else if (typos && tl >= TYPO_LENGTH)
        {
          glong wl = g_utf8_strlen (word, -1);
          g_autofree char *start = g_strndup (word, g_utf8_offset_to_pointer (word, MIN (tl, wl)) - word);

          if (within_one (typed, start) || within_one (typed, word))
            score = 0.45;
        }
      if (score > best)
        {
          best = score;
          if (best == 1)
            break;
        }
    }
  return best;
}

static double
words_score (GPtrArray *typed, GPtrArray *field, gboolean strict, gboolean typos)
{
  double total = 0, score;

  if (typed->len == 0 || field->len == 0)
    return 0;
  for (guint i = 0; i < typed->len; i++)
    {
      double one = word_score (typed->pdata[i], field, strict, typos);

      if (one == 0)
        {
          total = 0;
          break;
        }
      total += one;
    }
  if (total == 0)
    {
      const char *joined = typed->pdata[0];

      /* The words of a name typed without spaces ("caidat"). */
      if (typed->len != 1 || g_utf8_strlen (joined, -1) < 4)
        return 0;
      for (guint start = 0; start + 1 < field->len; start++)
        {
          GString *rest = g_string_new (NULL);
          gboolean found;

          for (guint i = start; i < field->len; i++)
            g_string_append (rest, field->pdata[i]);
          found = g_str_has_prefix (rest->str, joined);
          g_string_free (rest, TRUE);
          if (found)
            return start == 0 ? 0.85 : 0.7;
        }
      return 0;
    }
  score = total / typed->len;
  if (g_str_has_prefix (field->pdata[0], typed->pdata[0]))
    score += 0.1; /* what was typed is how the name starts */
  return score;
}

/* A field matches when every typed word does, or the words typed run together ("any desk" for AnyDesk), a little
 * less than typed as the name is. */
static double
field_score (GPtrArray *typed, GPtrArray *field, gboolean strict, gboolean typos)
{
  double score = words_score (typed, field, strict, typos);

  if (typed->len > 1)
    {
      g_autoptr (GPtrArray) joined = g_ptr_array_new_with_free_func (g_free);
      GString *all = g_string_new (NULL);

      for (guint i = 0; i < typed->len; i++)
        g_string_append (all, typed->pdata[i]);
      g_ptr_array_add (joined, g_string_free (all, FALSE));
      score = MAX (score, words_score (joined, field, strict, typos) * 0.95);
    }
  return score;
}

static double
text_score (GPtrArray *typed, const char *text, gboolean strict)
{
  g_autoptr (GPtrArray) field = words_of (text);

  return field_score (typed, field, strict, !strict);
}

double
ln_appcenter_name_score (const char *query, const char *text)
{
  g_autoptr (GPtrArray) typed = words_of (query);

  return text_score (typed, text, FALSE);
}

/* ---- the App Center's files ---- */

static JsonNode *catalog;
static JsonNode *alternatives;
static gint64 read_at;
static gboolean read_once;

static const char *
app_center_dir (void)
{
  const char *dir = g_getenv ("CARAMOS_LN_APP_CENTER");

  return dir != NULL && *dir != '\0' ? dir : APP_CENTER_DIR;
}

static JsonNode *
read_json (const char *path)
{
  g_autoptr (JsonParser) parser = json_parser_new ();
  JsonNode *root;

  if (!json_parser_load_from_file (parser, path, NULL))
    return NULL;
  root = json_parser_get_root (parser);
  return root != NULL && JSON_NODE_HOLDS_OBJECT (root) ? json_node_copy (root) : NULL;
}

static JsonArray *
array_member (JsonNode *node, const char *name)
{
  JsonObject *object = node != NULL ? json_node_get_object (node) : NULL;
  JsonNode *member = object != NULL ? json_object_get_member (object, name) : NULL;

  return member != NULL && JSON_NODE_HOLDS_ARRAY (member) ? json_node_get_array (member) : NULL;
}

/* The catalog the App Center comes with, and the community's alternatives: the copy the App Center keeps fresh in
 * the user's cache when there is one, else the one it comes with. Read again every 10 minutes at most. */
static void
read_files (void)
{
  gint64 now = g_get_monotonic_time () / G_USEC_PER_SEC;
  g_autofree char *path = NULL;

  if (read_once && now - read_at < DATA_SECONDS)
    return;
  read_once = TRUE;
  read_at = now;
  g_clear_pointer (&catalog, json_node_unref);
  g_clear_pointer (&alternatives, json_node_unref);
  path = g_build_filename (app_center_dir (), "catalog.json", NULL);
  catalog = read_json (path);
  g_free (path);
  path = g_build_filename (g_get_user_cache_dir (), "caramos-app-center", "alternatives.json", NULL);
  alternatives = read_json (path);
  if (array_member (alternatives, "software") == NULL)
    {
      g_clear_pointer (&alternatives, json_node_unref);
      g_free (path);
      path = g_build_filename (app_center_dir (), "alternatives.json", NULL);
      alternatives = read_json (path);
    }
}

void
ln_appcenter_reset (void)
{
  read_once = FALSE;
}

/* ---- on this computer ---- */

static const char *
string_member (JsonObject *object, const char *name)
{
  JsonNode *member = object != NULL ? json_object_get_member (object, name) : NULL;

  return member != NULL && JSON_NODE_HOLDS_VALUE (member) && json_node_get_value_type (member) == G_TYPE_STRING
             ? json_node_get_string (member)
             : NULL;
}

static JsonObject *
object_member (JsonObject *object, const char *name)
{
  JsonNode *member = object != NULL ? json_object_get_member (object, name) : NULL;

  return member != NULL && JSON_NODE_HOLDS_OBJECT (member) ? json_node_get_object (member) : NULL;
}

static gboolean
true_member (JsonObject *object, const char *name)
{
  JsonNode *member = object != NULL ? json_object_get_member (object, name) : NULL;

  return member != NULL && JSON_NODE_HOLDS_VALUE (member) && json_node_get_value_type (member) == G_TYPE_BOOLEAN
         && json_node_get_boolean (member);
}

/* A number (the community's votes on an alternative), 0 when there is none. */
static double
number_member (JsonObject *object, const char *name)
{
  JsonNode *member = object != NULL ? json_object_get_member (object, name) : NULL;
  GType type = member != NULL && JSON_NODE_HOLDS_VALUE (member) ? json_node_get_value_type (member) : G_TYPE_INVALID;

  return type == G_TYPE_INT64 || type == G_TYPE_DOUBLE ? json_node_get_double (member) : 0;
}

static gboolean
exists (const char *path)
{
  return g_file_test (path, G_FILE_TEST_EXISTS);
}

static gboolean
deb_installed (const char *name)
{
  g_autofree char *list = g_strdup_printf ("/var/lib/dpkg/info/%s.list", name);
  g_autofree char *arch = g_strdup_printf ("/var/lib/dpkg/info/%s:amd64.list", name);

  return exists (list) || exists (arch);
}

static gboolean
desktop_file_exists (const char *flatpak)
{
  g_autofree char *id = g_strconcat (flatpak, ".desktop", NULL);
  g_autoptr (GDesktopAppInfo) info = g_desktop_app_info_new (id);

  return info != NULL;
}

/* Whether a catalog app (INSTALL, DETECT; or only a Flathub id for an app from Flathub alone) is on this computer,
 * the way the App Center's detect.py tells, or by an app of the same NAME in the menu (MENU_NAMES, folded). */
static gboolean
installed (JsonObject *install, JsonObject *detect, const char *flatpak, const char *name, GPtrArray *menu_names)
{
  const char *deb = string_member (detect, "deb");
  g_autofree char *folded = NULL;

  if (true_member (install, "preinstalled"))
    return TRUE;
  if (flatpak == NULL)
    flatpak = string_member (install, "flatpak");
  if (flatpak != NULL)
    {
      g_autofree char *dir = g_build_filename ("/var/lib/flatpak/app", flatpak, NULL);

      if (desktop_file_exists (flatpak) || exists (dir))
        return TRUE;
    }
  if (deb != NULL)
    {
      const char *file = string_member (detect, "file"), *not_file = string_member (detect, "not_file");

      if (deb_installed (deb) && (file == NULL || exists (file)) && (not_file == NULL || !exists (not_file)))
        return TRUE;
    }
  else
    {
      JsonNode *apt = install != NULL ? json_object_get_member (install, "apt") : NULL;

      if (apt != NULL && JSON_NODE_HOLDS_ARRAY (apt) && json_array_get_length (json_node_get_array (apt)) > 0)
        {
          const char *first = json_array_get_string_element (json_node_get_array (apt), 0);

          if (first != NULL && deb_installed (first))
            return TRUE;
        }
    }
  folded = ln_fold (name);
  if (folded[0] == '\0')
    return FALSE;
  {
    g_autofree char *spaced = g_strconcat (" ", folded, " ", NULL);

    for (guint i = 0; i < menu_names->len; i++)
      {
        g_autofree char *menu = g_strconcat (" ", (const char *) menu_names->pdata[i], " ", NULL);

        if (strstr (menu, spaced) != NULL)
          return TRUE;
      }
  }
  return FALSE;
}

/* ---- the suggestions ---- */

/* The LnApps of the suggestions, by link: made once, kept for the life of the process, as the launcher's tiles
 * hold them. */
static GHashTable *made;

static LnApp *
suggestion_for (const char *link, const char *name, const char *icon)
{
  LnApp *app;

  if (made == NULL)
    made = g_hash_table_new (g_str_hash, g_str_equal);
  app = g_hash_table_lookup (made, link);
  if (app == NULL)
    {
      app = g_new0 (LnApp, 1);
      app->id = g_strdup (link);
      app->name = g_strdup (name);
      app->icon = g_strdup (icon);
      app->hay = g_strdup ("");
      app->folded = ln_fold (name);
      app->sort_key = g_utf8_collate_key (name, -1);
      g_hash_table_insert (made, app->id, app);
    }
  return app;
}

gboolean
ln_app_is_suggestion (const LnApp *app)
{
  return app != NULL && app->path == NULL && app->id != NULL && g_str_has_prefix (app->id, LINK_PREFIX);
}

void
ln_appcenter_open (const LnApp *app)
{
  const char *argv[] = { "caramos-app-center", app->id, NULL };
  g_autoptr (GError) error = NULL;

  if (!g_spawn_async (NULL, (char **) argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, &error))
    g_warning ("launcher: caramos-app-center: %s", error->message);
}

typedef struct
{
  double score;
  char *key;  /* the catalog's id, or the Flathub id of an app from Flathub only: each once */
  char *link;
  char *name;
  char *icon;
} Found;

static void
found_free (gpointer data)
{
  Found *f = data;

  g_free (f->key);
  g_free (f->link);
  g_free (f->name);
  g_free (f->icon);
  g_free (f);
}

static gint
by_score (gconstpointer a, gconstpointer b)
{
  const Found *fa = *(Found *const *) a, *fb = *(Found *const *) b;

  return fa->score < fb->score ? 1 : fa->score > fb->score ? -1 : 0;
}

/* The link that opens a suggestion in the App Center: a catalog app installed from Flathub by its Flathub id, one
 * it installs its own way (Zalo, Chrome) by its catalog id, an app from Flathub only by its Flathub id. */
static void
add_found (GPtrArray *results, double score, JsonObject *app, const char *flatpak, const char *name)
{
  const char *key = app != NULL ? string_member (app, "id") : flatpak;
  const char *app_flatpak = app != NULL ? string_member (object_member (app, "install"), "flatpak") : NULL;
  const char *icon = app != NULL ? string_member (app, "icon") : NULL;
  const char *icon_name = app != NULL ? string_member (app, "icon_name") : NULL;
  Found *f;

  for (guint i = 0; i < results->len; i++)
    if (g_str_equal (((Found *) results->pdata[i])->key, key))
      return;
  f = g_new0 (Found, 1);
  f->score = score;
  f->key = g_strdup (key);
  f->link = g_strconcat (LINK_PREFIX, app_flatpak != NULL ? app_flatpak : key, NULL);
  f->name = g_strdup (name);
  if (icon != NULL && strchr (icon, '/') == NULL)
    {
      g_autofree char *path = g_build_filename (app_center_dir (), "icons", icon, NULL);

      if (exists (path))
        f->icon = g_steal_pointer (&path);
    }
  if (f->icon == NULL)
    f->icon = g_strdup (icon_name != NULL ? icon_name : "system-software-install");
  g_ptr_array_add (results, f);
}

static gboolean
vietnamese (void)
{
  const char *const *names = g_get_language_names ();

  for (guint i = 0; names[i] != NULL; i++)
    if (g_str_equal (names[i], "vi") || g_str_has_prefix (names[i], "vi_"))
      return TRUE;
  return FALSE;
}

/* The App Center's VIETNAMESE_INPUT: CaramOS types Vietnamese already (Lotus). */
static gboolean
vietnamese_input (const char *slug)
{
  static const char *const input[] = { "unikey", "evkey", "openkey", "vietkey", "gotiengviet" };

  for (guint i = 0; slug != NULL && i < G_N_ELEMENTS (input); i++)
    if (g_str_equal (slug, input[i]))
      return TRUE;
  return FALSE;
}

static JsonObject *
catalog_app_for (JsonArray *apps, const char *flatpak, const char *name)
{
  g_autofree char *folded = ln_fold (name);

  for (guint i = 0; apps != NULL && i < json_array_get_length (apps); i++)
    {
      JsonObject *app = json_array_get_object_element (apps, i);
      const char *own = string_member (object_member (app, "install"), "flatpak");

      if (app != NULL && flatpak != NULL && own != NULL && g_str_equal (own, flatpak))
        return app;
    }
  for (guint i = 0; apps != NULL && i < json_array_get_length (apps); i++)
    {
      JsonObject *app = json_array_get_object_element (apps, i);
      const char *names[] = { string_member (app, "name"), string_member (app, "name_en") };

      for (guint n = 0; n < G_N_ELEMENTS (names); n++)
        if (names[n] != NULL)
          {
            g_autofree char *other = ln_fold (names[n]);

            if (g_str_equal (other, folded))
              return app;
          }
    }
  return NULL;
}

typedef struct
{
  JsonObject *choice;
  JsonObject *app;
} Choice;

static gint
by_choice (gconstpointer a, gconstpointer b)
{
  const Choice *ca = a, *cb = b;
  gboolean same_a = true_member (ca->choice, "is_same"), same_b = true_member (cb->choice, "is_same");
  double score_a = number_member (ca->choice, "score"), score_b = number_member (cb->choice, "score");

  if (same_a != same_b)
    return same_b - same_a;
  if ((ca->app != NULL) != (cb->app != NULL))
    return (cb->app != NULL) - (ca->app != NULL);
  return score_a < score_b ? 1 : score_a > score_b ? -1 : 0;
}

GPtrArray *
ln_appcenter_suggest (LnModel *model, const char *query, gboolean *strong)
{
  g_autoptr (GPtrArray) typed = words_of (query);
  g_autoptr (GPtrArray) results = g_ptr_array_new_with_free_func (found_free);
  g_autoptr (GPtrArray) menu_names = g_ptr_array_new ();
  GPtrArray *out = g_ptr_array_new ();
  const char *lang = vietnamese () ? "vi" : "en";
  JsonArray *apps, *software;
  guint letters = 0;

  if (strong != NULL)
    *strong = FALSE;
  for (guint i = 0; i < typed->len; i++)
    letters += g_utf8_strlen (typed->pdata[i], -1);
  if (letters < 3)
    return out;
  read_files ();
  apps = array_member (catalog, "apps");
  if (apps == NULL)
    return out;
  for (guint i = 0; model != NULL && i < model->apps->len; i++)
    g_ptr_array_add (menu_names, ((LnApp *) model->apps->pdata[i])->folded);

  for (guint i = 0; i < json_array_get_length (apps); i++)
    {
      JsonObject *app = json_array_get_object_element (apps, i);
      JsonObject *install = object_member (app, "install"), *summary = object_member (app, "summary");
      const char *name = string_member (app, "name");
      const char *name_en = string_member (app, "name_en");
      const char *said = string_member (summary, lang), *said_en = string_member (summary, "en");
      double score;

      if (app == NULL || string_member (app, "id") == NULL || name == NULL || true_member (install, "preinstalled"))
        continue;
      score = MAX (MAX (text_score (typed, name, FALSE), name_en != NULL ? text_score (typed, name_en, FALSE) * 0.95 : 0),
                   MAX (said != NULL ? text_score (typed, said, TRUE) * 0.6 : 0,
                        said_en != NULL ? text_score (typed, said_en, TRUE) * 0.55 : 0));
      if (score >= SUGGEST_THRESHOLD && !installed (install, object_member (app, "detect"), NULL, name, menu_names))
        add_found (results, score + 0.15, app, NULL, name); /* asked for by its name: before the stand-ins */
    }

  software = array_member (alternatives, "software");
  for (guint i = 0; software != NULL && i < json_array_get_length (software); i++)
    {
      JsonObject *program = json_array_get_object_element (software, i);
      const char *name = string_member (program, "name");
      JsonNode *keys = program != NULL ? json_object_get_member (program, "keys") : NULL;
      JsonNode *list = program != NULL ? json_object_get_member (program, "alternatives") : NULL;
      g_autoptr (GArray) choices = NULL;
      double score = name != NULL ? text_score (typed, name, FALSE) : 0;

      if (keys != NULL && JSON_NODE_HOLDS_ARRAY (keys))
        for (guint k = 0; k < json_array_get_length (json_node_get_array (keys)); k++)
          {
            const char *key = json_array_get_string_element (json_node_get_array (keys), k);

            if (key != NULL)
              score = MAX (score, text_score (typed, key, FALSE) * 0.95);
          }
      if (score < SUGGEST_THRESHOLD || vietnamese_input (string_member (program, "slug")) || list == NULL
          || !JSON_NODE_HOLDS_ARRAY (list))
        continue;
      /* The same program for Linux first, then the catalog's apps (they install the CaramOS way), then the others. */
      choices = g_array_new (FALSE, FALSE, sizeof (Choice));
      for (guint c = 0; c < json_array_get_length (json_node_get_array (list)); c++)
        {
          JsonNode *node = json_array_get_element (json_node_get_array (list), c);
          JsonObject *choice = node != NULL && JSON_NODE_HOLDS_OBJECT (node) ? json_node_get_object (node) : NULL;
          const char *flatpak = string_member (choice, "flatpak_id");
          Choice one;

          if (flatpak == NULL)
            continue;
          one.choice = choice;
          one.app = catalog_app_for (apps, flatpak, string_member (choice, "name"));
          g_array_append_val (choices, one);
        }
      g_array_sort (choices, by_choice);
      for (guint c = 0; c < choices->len; c++)
        {
          Choice *one = &g_array_index (choices, Choice, c);
          const char *flatpak = string_member (one->choice, "flatpak_id");
          const char *choice_name = string_member (one->choice, "name");

          if (one->app != NULL)
            {
              JsonObject *install = object_member (one->app, "install");

              if (true_member (install, "preinstalled")
                  || installed (install, object_member (one->app, "detect"), NULL, string_member (one->app, "name"),
                                menu_names))
                continue;
              add_found (results, score - 0.01 * results->len, one->app, NULL, string_member (one->app, "name"));
            }
          else
            {
              if (choice_name == NULL || installed (NULL, NULL, flatpak, choice_name, menu_names))
                continue;
              add_found (results, score - 0.01 * results->len, NULL, flatpak, choice_name);
            }
        }
    }

  g_ptr_array_sort (results, by_score);
  if (strong != NULL && results->len > 0)
    *strong = ((Found *) results->pdata[0])->score >= STRONG_SUGGESTION;
  for (guint i = 0; i < results->len && i < LN_APPCENTER_MAX; i++)
    {
      Found *f = results->pdata[i];

      if (f->name != NULL)
        g_ptr_array_add (out, suggestion_for (f->link, f->name, f->icon));
    }
  return out;
}

void
ln_appcenter_drop_weak (GPtrArray *found, const char *query)
{
  for (guint i = found->len; i > 0; i--)
    {
      LnApp *app = found->pdata[i - 1];
      double score = ln_appcenter_name_score (query, app->name);

      if (app->folded_own != NULL)
        score = MAX (score, ln_appcenter_name_score (query, app->folded_own));
      if (score < WEAK_APP)
        g_ptr_array_remove_index (found, i - 1);
    }
}
