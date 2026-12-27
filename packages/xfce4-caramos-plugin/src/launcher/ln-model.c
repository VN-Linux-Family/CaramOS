/*
 * CaramOS launcher for the Xfce panel: the apps and their folders.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See ln-model.h.
 */

#include <garcon/garcon.h>
#include <glib/gstdio.h>
#include <string.h>

#include "ln-model.h"
#include "ln-names.h"

/* ---- text ---- */

/* TEXT without its spaces and tabs, a new string ("" for NULL). */
static char *
no_spaces (const char *text)
{
  g_auto (GStrv) parts = g_strsplit_set (text != NULL ? text : "", " \t", -1);

  return g_strjoinv ("", parts);
}

char *
ln_fold (const char *text)
{
  char *nfd = g_utf8_normalize (text != NULL ? text : "", -1, G_NORMALIZE_NFD);
  GString *out = g_string_new (NULL);
  char *folded;

  if (nfd == NULL) /* not UTF-8: as it is */
    nfd = g_strdup (text);
  for (const char *p = nfd; p != NULL && *p != '\0'; p = g_utf8_next_char (p))
    {
      gunichar c = g_utf8_get_char (p);

      if (g_unichar_type (c) == G_UNICODE_NON_SPACING_MARK)
        continue;
      if (c == 0x0111 || c == 0x0110) /* đ Đ: a letter of its own, not d with a mark */
        c = 'd';
      g_string_append_unichar (out, c);
    }
  folded = g_utf8_strdown (out->str, -1);
  g_string_free (out, TRUE);
  g_free (nfd);
  return folded;
}

/* ---- the model ---- */

static void
app_free (gpointer data)
{
  LnApp *app = data;

  g_free (app->id);
  g_free (app->name);
  g_free (app->icon);
  g_free (app->path);
  g_free (app->hay);
  g_free (app->tight);
  g_free (app->folded);
  g_free (app->folded_own);
  g_free (app->sort_key);
  g_free (app);
}

static void
folder_free (gpointer data)
{
  LnFolder *folder = data;

  g_free (folder->id);
  g_free (folder->name);
  g_free (folder->icon);
  g_ptr_array_unref (folder->apps);
  g_free (folder);
}

LnModel *
ln_model_ref (LnModel *model)
{
  g_atomic_ref_count_inc (&model->ref);
  return model;
}

void
ln_model_unref (LnModel *model)
{
  if (model == NULL || !g_atomic_ref_count_dec (&model->ref))
    return;
  g_ptr_array_unref (model->folders);
  g_hash_table_unref (model->by_id);
  g_ptr_array_unref (model->apps);
  g_clear_object (&model->menu);
  g_free (model);
}

LnApp *
ln_model_lookup (LnModel *model, const char *id)
{
  return id != NULL ? g_hash_table_lookup (model->by_id, id) : NULL;
}

static gboolean
is_settings (GarconMenuItem *item)
{
  return garcon_menu_item_has_category (item, "X-XFCE-SettingsDialog")
         || garcon_menu_item_has_category (item, "X-XFCE-HardwareSettings")
         || garcon_menu_item_has_category (item, "X-XFCE-PersonalSettings")
         || garcon_menu_item_has_category (item, "X-XFCE-SystemSettings")
         || garcon_menu_item_has_category (item, "DesktopSettings");
}

/* The app of ITEM, made once per desktop id. */
static LnApp *
intern (LnModel *model, GarconMenuItem *item)
{
  const char *id = garcon_menu_item_get_desktop_id (item);
  GFile *file = garcon_menu_item_get_file (item);
  const LnName *vi, *words;
  const char *own;
  GString *hay;
  LnApp *app;

  if (id == NULL || file == NULL)
    return NULL;
  app = g_hash_table_lookup (model->by_id, id);
  if (app != NULL)
    return app;

  app = g_new0 (LnApp, 1);
  app->id = g_strdup (id);
  app->path = g_file_get_path (file);
  own = garcon_menu_item_get_name (item) != NULL ? garcon_menu_item_get_name (item) : id;
  /* No Vietnamese name of its own in a Vietnamese session: CaramOS's (ln-names.c); the search finds both. */
  vi = ln_names_for (id, app->path);
  app->name = g_strdup (vi != NULL && vi->name != NULL ? vi->name : own);
  app->icon = g_strdup (garcon_menu_item_get_icon_name (item));
  app->settings = is_settings (item);
  hay = g_string_new (app->name);
  if (vi != NULL && vi->name != NULL)
    {
      g_string_append_printf (hay, " %s", own);
      app->folded_own = ln_fold (own);
    }
  /* CaramOS's words also for an app with a Vietnamese name of its own ("giới thiệu" finds "Thông tin hệ thống"). */
  words = ln_names_wanted () ? ln_names_lookup (id) : NULL;
  if (words != NULL && words->keywords != NULL)
    g_string_append_printf (hay, " %s", words->keywords);
  if (garcon_menu_item_get_generic_name (item) != NULL)
    g_string_append_printf (hay, " %s", garcon_menu_item_get_generic_name (item));
  for (GList *k = garcon_menu_item_get_keywords (item); k != NULL; k = k->next)
    g_string_append_printf (hay, " %s", (const char *) k->data);
  /* Without ".desktop": with it "desktop" found every app there is. */
  g_string_append_printf (hay, " %.*s", (int) (strlen (id) - (g_str_has_suffix (id, ".desktop") ? strlen (".desktop") : 0)), id);
  app->hay = ln_fold (hay->str);
  g_string_free (hay, TRUE);
  app->folded = ln_fold (app->name);
  /* The names typed without their spaces ("maytinh" for "Máy tính"), each whole, one space between the two. */
  {
    g_autofree char *name = no_spaces (app->folded), *own = no_spaces (app->folded_own);

    app->tight = g_strconcat (name, " ", own, NULL);
  }
  app->sort_key = g_utf8_collate_key (app->name, -1);

  g_hash_table_insert (model->by_id, app->id, app);
  g_ptr_array_add (model->apps, app);
  return app;
}

static int
by_name (gconstpointer a, gconstpointer b)
{
  const LnApp *x = *(LnApp *const *) a, *y = *(LnApp *const *) b;
  int c = strcmp (x->sort_key, y->sort_key);

  return c != 0 ? c : strcmp (x->id, y->id);
}

/* Every visible app of MENU and of the menus in it, once (SEEN: ids already in the folder). */
static void
collect (LnModel *model, GarconMenu *menu, GPtrArray *into, GHashTable *seen)
{
  GList *elements = garcon_menu_get_elements (menu);

  for (GList *l = elements; l != NULL; l = l->next)
    {
      if (GARCON_IS_MENU_ITEM (l->data))
        {
          LnApp *app;

          if (!garcon_menu_element_get_visible (l->data))
            continue;
          app = intern (model, l->data);
          if (app != NULL && into != NULL && g_hash_table_add (seen, app->id))
            g_ptr_array_add (into, app);
        }
      else if (GARCON_IS_MENU (l->data))
        {
          if (garcon_menu_element_get_visible (l->data))
            collect (model, l->data, into, seen);
        }
    }
  g_list_free (elements);
}

static char *
folder_id (GarconMenu *menu)
{
  GarconMenuDirectory *directory = garcon_menu_get_directory (menu);
  GFile *file = directory != NULL ? garcon_menu_directory_get_file (directory) : NULL;
  char *base, *dot;

  if (file == NULL)
    return g_strdup (garcon_menu_element_get_name (GARCON_MENU_ELEMENT (menu)));
  base = g_file_get_basename (file);
  dot = g_str_has_suffix (base, ".directory") ? strrchr (base, '.') : NULL;
  if (dot != NULL)
    *dot = '\0';
  return base;
}

/* The folder's name: CaramOS's in a Vietnamese session when its .directory file has none (ln-names.c). */
static char *
folder_name (GarconMenu *menu, const char *id)
{
  GarconMenuDirectory *directory = garcon_menu_get_directory (menu);
  GFile *file = directory != NULL ? garcon_menu_directory_get_file (directory) : NULL;
  g_autofree char *path = file != NULL ? g_file_get_path (file) : NULL;
  const LnName *vi = path != NULL ? ln_names_for (id, path) : NULL;

  if (vi != NULL && vi->name != NULL)
    return g_strdup (vi->name);
  return g_strdup (garcon_menu_element_get_name (GARCON_MENU_ELEMENT (menu)));
}

LnModel *
ln_model_load (const char *menu_file, GError **error)
{
  GarconMenu *menu;
  LnModel *model;
  GList *elements;
  LnFolder *caramos = NULL;

  menu = menu_file != NULL ? garcon_menu_new_for_path (menu_file) : garcon_menu_new_applications ();
  if (!garcon_menu_load (menu, NULL, error))
    {
      g_object_unref (menu);
      return NULL;
    }

  model = g_new0 (LnModel, 1);
  g_atomic_ref_count_init (&model->ref);
  model->apps = g_ptr_array_new_with_free_func (app_free);
  model->folders = g_ptr_array_new_with_free_func (folder_free);
  model->by_id = g_hash_table_new (g_str_hash, g_str_equal);

  /* The root's own items (Run Program, Log Out...) are searched, never shown as a folder. */
  elements = garcon_menu_get_elements (menu);
  for (GList *l = elements; l != NULL; l = l->next)
    {
      g_autoptr (GHashTable) seen = NULL;
      LnFolder *folder;

      if (GARCON_IS_MENU_ITEM (l->data))
        {
          if (garcon_menu_element_get_visible (l->data))
            intern (model, l->data);
          continue;
        }
      if (!GARCON_IS_MENU (l->data) || !garcon_menu_element_get_visible (l->data))
        continue;
      folder = g_new0 (LnFolder, 1);
      folder->id = folder_id (l->data);
      folder->name = folder_name (l->data, folder->id);
      folder->icon = g_strdup (garcon_menu_element_get_icon_name (GARCON_MENU_ELEMENT (l->data)));
      folder->apps = g_ptr_array_new ();
      seen = g_hash_table_new (g_str_hash, g_str_equal);
      collect (model, l->data, folder->apps, seen);
      if (folder->apps->len == 0 || folder->name == NULL)
        {
          folder_free (folder);
          continue;
        }
      g_ptr_array_sort (folder->apps, by_name);
      /* CaramOS's own folder first; the others as the menu's <Layout> puts them. */
      if (caramos == NULL && g_strcmp0 (folder->id, LN_CARAMOS_FOLDER) == 0)
        {
          caramos = folder;
          g_ptr_array_insert (model->folders, 0, folder);
        }
      else
        g_ptr_array_add (model->folders, folder);
    }
  g_list_free (elements);
  g_ptr_array_sort (model->apps, by_name);
  model->menu = G_OBJECT (menu);
  return model;
}

static void
load_thread (GTask *task, gpointer source, gpointer task_data, GCancellable *cancellable)
{
  GError *error = NULL;
  LnModel *model = ln_model_load (task_data, &error);

  if (model != NULL)
    g_task_return_pointer (task, model, (GDestroyNotify) ln_model_unref);
  else
    g_task_return_error (task, error);
}

void
ln_model_load_async (const char *menu_file, GCancellable *cancellable, GAsyncReadyCallback callback,
                     gpointer user_data)
{
  GTask *task = g_task_new (NULL, cancellable, callback, user_data);

  /* Which desktop's entries show (OnlyShowIn, NotShowIn): set here, in the main thread, before any thread reads it. */
  if (garcon_get_environment () == NULL)
    garcon_set_environment_xdg (GARCON_ENVIRONMENT_XFCE);
  g_task_set_task_data (task, g_strdup (menu_file), g_free);
  g_task_run_in_thread (task, load_thread);
  g_object_unref (task);
}

LnModel *
ln_model_load_finish (GAsyncResult *result, GError **error)
{
  return g_task_propagate_pointer (G_TASK (result), error);
}

/* ---- search ---- */

/* With Vietnamese typing on, a word that is not Vietnamese loses the letters Telex takes for marks: "term" comes as "tẻm",
 * "word" as "ửod" or "wỏd". Which key made which mark is known, where it was typed is not: after its letter, anywhere up
 * to the end of the word. So each place is tried, and a word stands for all of them. */
#define TELEX_MARKS 3     /* a word with more marks is no foreign word */
#define TELEX_LENGTH 16   /* letters; a longer word is searched as it is */

typedef struct
{
  char key;
  guint at; /* the first place in the word where it may have been typed */
} TelexKey;

/* Every word that BASE becomes with the keys from I on put back, into WORDS. */
static void
telex_put_back (const char *base, const TelexKey *keys, guint n, guint i, guint moved, GPtrArray *words)
{
  gsize length = strlen (base);

  if (i == n)
    {
      g_ptr_array_add (words, g_strdup (base));
      return;
    }
  for (gsize at = keys[i].at + moved; at <= length; at++)
    {
      g_autofree char *word = g_strdup_printf ("%.*s%c%s", (int) at, base, keys[i].key, base + at);

      /* The keys of later letters only move when this one came before them; one place too many finds nothing. */
      telex_put_back (word, keys, n, i + 1, i + 1 < n && at <= keys[i + 1].at + moved ? moved + 1 : moved, words);
    }
}

/* WORD as the search compares it, and what it may have been before Telex changed it. */
static GPtrArray *
spellings (const char *word)
{
  GPtrArray *words = g_ptr_array_new_with_free_func (g_free);
  g_autofree char *nfd = g_utf8_normalize (word, -1, G_NORMALIZE_NFD);
  g_autoptr (GString) base = g_string_new (NULL);
  TelexKey keys[TELEX_MARKS];
  guint n = 0;
  gboolean horn = FALSE;

  g_ptr_array_add (words, ln_fold (word));
  for (const char *p = nfd; p != NULL && *p != '\0'; p = g_utf8_next_char (p))
    {
      gunichar c = g_unichar_tolower (g_utf8_get_char (p));
      char key = '\0';

      if (c < 0x80)
        {
          g_string_append_c (base, (char) c);
          continue;
        }
      switch (c)
        {
        case 0x0301: key = 's'; break;
        case 0x0300: key = 'f'; break;
        case 0x0309: key = 'r'; break;
        case 0x0303: key = 'x'; break;
        case 0x0323: key = 'j'; break;
        case 0x0302: key = base->len > 0 ? base->str[base->len - 1] : '\0'; break;
        case 0x0306: key = 'w'; break;
        case 0x031b: /* "ươ" takes one w */
          if (horn)
            continue;
          horn = TRUE;
          key = 'w';
          break;
        case 0x0111:
          g_string_append_c (base, 'd');
          key = 'd';
          break;
        default: return words;
        }
      if (key == '\0' || n == TELEX_MARKS)
        return words;
      keys[n].key = key;
      keys[n++].at = base->len;
    }
  if (n > 0 && base->len <= TELEX_LENGTH)
    {
      telex_put_back (base->str, keys, n, 0, 0, words);
      /* A w by itself is typed as "ư": "word" begins with it. */
      for (guint i = words->len; horn && i-- > 1;)
        {
          g_auto (GStrv) parts = g_strsplit (words->pdata[i], "uw", 2);

          if (parts[0] != NULL && parts[1] != NULL)
            g_ptr_array_add (words, g_strconcat (parts[0], "w", parts[1], NULL));
        }
    }
  return words;
}

static gboolean
has_word (const LnApp *app, const GPtrArray *word)
{
  for (guint i = 0; i < word->len; i++)
    if (strstr (app->hay, word->pdata[i]) != NULL || strstr (app->tight, word->pdata[i]) != NULL)
      return TRUE;
  return FALSE;
}

static gboolean
name_begins (const LnApp *app, const GPtrArray *word)
{
  for (guint i = 0; i < word->len; i++)
    if (g_str_has_prefix (app->folded, word->pdata[i])
        || (app->folded_own != NULL && g_str_has_prefix (app->folded_own, word->pdata[i]))
        || g_str_has_prefix (app->tight, word->pdata[i]))
      return TRUE;
  return FALSE;
}

static gboolean
text_begins (const char *text, const char *word)
{
  for (const char *p = strstr (text, word); p != NULL; p = strstr (p + 1, word))
    if (p == text || !g_ascii_isalnum (p[-1]))
      return TRUE;
  return FALSE;
}

/* A word of the app's text begins with WORD: "term" in "xfce4-terminal", not "tem" in "system". With Vietnamese typing
 * on the word as typed ("tẻm" is "tem") may be found inside an unrelated word, the one that was meant at the start of
 * one. */
static gboolean
word_begins (const LnApp *app, const GPtrArray *word)
{
  for (guint i = 0; i < word->len; i++)
    if (text_begins (app->hay, word->pdata[i]))
      return TRUE;
  return FALSE;
}

/* WORD is a whole word of TEXT: "co" in "kich thuoc co icon", not in "thanh cong cu". */
static gboolean
text_has (const char *text, const char *word)
{
  gsize length = strlen (word);

  for (const char *p = strstr (text, word); length > 0 && p != NULL; p = strstr (p + 1, word))
    if ((p == text || !g_ascii_isalnum (p[-1])) && !g_ascii_isalnum (p[length]))
      return TRUE;
  return FALSE;
}

/* Every one of WORDS is a whole word of the app's text. */
static gboolean
whole_words (const LnApp *app, const GPtrArray *words)
{
  for (guint w = 0; w < words->len; w++)
    {
      const GPtrArray *word = words->pdata[w];
      gboolean found = FALSE;

      for (guint i = 0; i < word->len && !found; i++)
        found = text_has (app->hay, word->pdata[i]);
      if (!found)
        return FALSE;
    }
  return TRUE;
}

/* The app's file is called so: "terminal" in "xfce4-terminal.desktop", whose Vietnamese name does not say it. */
static gboolean
id_begins (const LnApp *app, const GPtrArray *word)
{
  g_autofree char *id = ln_fold (app->id);

  for (guint i = 0; i < word->len; i++)
    if (text_begins (id, word->pdata[i]))
      return TRUE;
  return FALSE;
}

/* The words of QUERY, each with its spellings. */
static GPtrArray *
query_words (const char *query)
{
  g_auto (GStrv) parts = g_strsplit_set (query != NULL ? query : "", " \t\n", -1);
  GPtrArray *words = g_ptr_array_new_with_free_func ((GDestroyNotify) g_ptr_array_unref);

  for (guint i = 0; parts[i] != NULL; i++)
    if (parts[i][0] != '\0')
      g_ptr_array_add (words, spellings (parts[i]));
  return words;
}

/* TEXT, a name without its spaces, from the word I on: 2 it is these words, 1 it begins with them, 0 neither. */
static int
text_match (const char *text, const GPtrArray *words, guint i)
{
  const GPtrArray *word;
  int best = 0;

  if (i == words->len)
    return text[0] == '\0' ? 2 : 1;
  word = words->pdata[i];
  for (guint s = 0; s < word->len; s++)
    if (g_str_has_prefix (text, word->pdata[s]))
      best = MAX (best, text_match (text + strlen (word->pdata[s]), words, i + 1));
  return best;
}

static int
name_match (const LnApp *app, const GPtrArray *words)
{
  g_autofree char *name = no_spaces (app->folded), *own = no_spaces (app->folded_own);

  if (words->len == 0)
    return 0;
  return MAX (text_match (name, words, 0), app->folded_own != NULL ? text_match (own, words, 0) : 0);
}

int
ln_model_name_match (const LnApp *app, const char *query)
{
  g_autoptr (GPtrArray) words = query_words (query);

  return name_match (app, words);
}

GPtrArray *
ln_model_search (LnModel *model, const char *query)
{
  g_autoptr (GPtrArray) words = query_words (query);
  GPtrArray *rank[14];
  GPtrArray *found = g_ptr_array_new ();

  if (words->len == 0)
    return found;
  for (guint r = 0; r < G_N_ELEMENTS (rank); r++)
    rank[r] = g_ptr_array_new ();
  for (guint i = 0; i < model->apps->len; i++)
    {
      LnApp *app = model->apps->pdata[i];
      gboolean all = TRUE;

      for (guint w = 0; w < words->len && all; w++)
        all = has_word (app, words->pdata[w]);
      if (all)
        {
          /* The name typed, then those that begin with all of it, then with its first word, then the file's, then
           * those that have every word as typed, then a word that begins so, then the rest; apps before settings in
           * each. */
          int name = name_match (app, words);
          guint r = name == 2                            ? 0
                    : name == 1                          ? 2
                    : name_begins (app, words->pdata[0]) ? 4
                    : id_begins (app, words->pdata[0])   ? 6
                    : whole_words (app, words)           ? 8
                    : word_begins (app, words->pdata[0]) ? 10
                                                         : 12;

          g_ptr_array_add (rank[r + (app->settings ? 1 : 0)], app);
        }
    }
  for (guint r = 0; r < G_N_ELEMENTS (rank); r++)
    {
      g_ptr_array_extend (found, rank[r], NULL, NULL);
      g_ptr_array_unref (rank[r]);
    }
  return found;
}

/* ---- "Mở gần đây" ---- */

static char *
recent_path (void)
{
  return g_build_filename (g_get_user_state_dir (), "caramos-launcher", "recent", NULL);
}

static void
use_free (gpointer data)
{
  LnUse *use = data;

  g_free (use->id);
  g_free (use);
}

static LnUse *
use_new (const char *id, guint uses)
{
  LnUse *use = g_new (LnUse, 1);

  use->id = g_strdup (id);
  use->uses = uses;
  return use;
}

GPtrArray *
ln_recent_read (void)
{
  g_autofree char *path = recent_path ();
  g_autofree char *text = NULL;
  g_auto (GStrv) lines = NULL;
  GPtrArray *list;

  if (!g_file_get_contents (path, &text, NULL, NULL))
    return NULL;
  lines = g_strsplit (text, "\n", -1);
  list = g_ptr_array_new_with_free_func (use_free);
  for (guint i = 0; lines[i] != NULL; i++)
    {
      char *line = g_strstrip (lines[i]);
      char *space = strchr (line, ' ');
      guint64 uses = 1;

      if (line[0] == '\0')
        continue;
      /* "3 firefox.desktop"; a desktop id has no space. */
      if (space != NULL)
        {
          *space = '\0';
          if (g_ascii_string_to_unsigned (line, 10, 1, G_MAXUINT, &uses, NULL))
            line = g_strchug (space + 1);
          else
            *space = ' ';
        }
      /* Anything else (a count of 0, words) is not a line of ours. */
      if (line[0] != '\0' && strchr (line, ' ') == NULL)
        g_ptr_array_add (list, use_new (line, (guint) uses));
    }
  return list;
}

GPtrArray *
ln_recent_from_ids (const char *const *ids)
{
  GPtrArray *list = g_ptr_array_new_with_free_func (use_free);

  for (guint i = 0; ids != NULL && ids[i] != NULL; i++)
    g_ptr_array_add (list, use_new (ids[i], 1));
  return list;
}

GPtrArray *
ln_recent_push (GPtrArray *list, const char *id, guint max)
{
  GPtrArray *next = g_ptr_array_new_with_free_func (use_free);
  guint uses = 0;

  for (guint i = 0; list != NULL && i < list->len; i++)
    if (g_str_equal (((LnUse *) list->pdata[i])->id, id))
      uses = ((LnUse *) list->pdata[i])->uses;
  g_ptr_array_add (next, use_new (id, uses < G_MAXUINT ? uses + 1 : uses));
  for (guint i = 0; list != NULL && i < list->len && next->len < max; i++)
    {
      LnUse *use = list->pdata[i];

      if (!g_str_equal (use->id, id))
        g_ptr_array_add (next, use_new (use->id, use->uses));
    }
  return next;
}

static int
by_uses (gconstpointer a, gconstpointer b)
{
  const LnUse *x = *(LnUse *const *) a, *y = *(LnUse *const *) b;

  return x->uses == y->uses ? 0 : x->uses > y->uses ? -1 : 1;
}

char **
ln_recent_ranked (GPtrArray *list)
{
  g_autoptr (GPtrArray) order = g_ptr_array_new ();
  GPtrArray *ids = g_ptr_array_new ();

  for (guint i = 0; list != NULL && i < list->len; i++)
    g_ptr_array_add (order, list->pdata[i]);
  /* A stable sort (GLib 2.32 and later): among equal uses, the order of the list, the last opened first. */
  g_ptr_array_sort (order, by_uses);
  for (guint i = 0; i < order->len; i++)
    g_ptr_array_add (ids, g_strdup (((LnUse *) order->pdata[i])->id));
  g_ptr_array_add (ids, NULL);
  return (char **) g_ptr_array_free (ids, FALSE);
}

static void
written (GObject *source, GAsyncResult *result, gpointer user_data)
{
  g_autoptr (GError) error = NULL;

  if (!g_file_replace_contents_finish (G_FILE (source), result, NULL, &error))
    g_warning ("launcher: the recent apps were not saved: %s", error->message);
}

void
ln_recent_write_async (GPtrArray *list)
{
  g_autofree char *path = recent_path ();
  g_autofree char *dir = g_path_get_dirname (path);
  g_autoptr (GFile) file = g_file_new_for_path (path);
  GString *text = g_string_new (NULL);
  GBytes *bytes;

  for (guint i = 0; list != NULL && i < list->len; i++)
    g_string_append_printf (text, "%u %s\n", ((LnUse *) list->pdata[i])->uses, ((LnUse *) list->pdata[i])->id);
  g_mkdir_with_parents (dir, 0700);
  bytes = g_string_free_to_bytes (text);
  g_file_replace_contents_bytes_async (file, bytes, NULL, FALSE, G_FILE_CREATE_REPLACE_DESTINATION, NULL, written,
                                       NULL);
  g_bytes_unref (bytes);
}

char **
ln_default_apps (LnModel *model, const char *files, const char *browser)
{
  /* Each slot: the first of its ids that the model shows and that is not in an earlier slot. NULL ids (no default
   * app) are passed over. The Xfce edition's settings first, then Cinnamon's and GNOME's. */
  const char *const slots[][4] = {
    { files, "nemo.desktop", "thunar.desktop", "org.gnome.Nautilus.desktop" },
    { "caramos-app-center.desktop" },
    { browser, "firefox.desktop" },
    { "xfce-settings-manager.desktop", "cinnamon-settings.desktop", "org.gnome.Settings.desktop" },
  };
  GPtrArray *ids = g_ptr_array_new ();

  for (guint i = 0; i < G_N_ELEMENTS (slots); i++)
    for (guint k = 0; k < G_N_ELEMENTS (slots[i]); k++)
      {
        const char *id = slots[i][k];
        gboolean seen = FALSE;

        if (id == NULL)
          continue;
        for (guint j = 0; j < ids->len && !seen; j++)
          seen = g_str_equal (ids->pdata[j], id);
        if (!seen && ln_model_lookup (model, id) != NULL)
          {
            g_ptr_array_add (ids, g_strdup (id));
            break;
          }
      }
  g_ptr_array_add (ids, NULL);
  return (char **) g_ptr_array_free (ids, FALSE);
}

GPtrArray *
ln_recent_apps (LnModel *model, const char *const *recent, const char *const *starters, guint max)
{
  GPtrArray *apps = g_ptr_array_new ();
  const char *const *lists[] = { recent, starters };

  for (guint l = 0; l < G_N_ELEMENTS (lists); l++)
    for (guint i = 0; lists[l] != NULL && lists[l][i] != NULL && apps->len < max; i++)
      {
        LnApp *app = ln_model_lookup (model, lists[l][i]);

        if (app != NULL && !g_ptr_array_find (apps, app, NULL))
          g_ptr_array_add (apps, app);
      }
  return apps;
}
