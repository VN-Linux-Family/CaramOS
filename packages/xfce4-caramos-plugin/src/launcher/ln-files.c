/*
 * CaramOS launcher for the Xfce panel: the files of the home folder for the search.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See ln-files.h. Nothing here reads the disk on the main loop: the home folder's device and every folder are read
 * with Gio's async calls (in its thread pool), one folder at a time, LN_FILES_BATCH names at a time.
 */

#include <gdk/gdkkeysyms.h>
#include <string.h>

#include "ln-files.h"
#include "ln-model.h"

#define ATTRS                                                                                                          \
  G_FILE_ATTRIBUTE_STANDARD_NAME "," G_FILE_ATTRIBUTE_STANDARD_DISPLAY_NAME "," G_FILE_ATTRIBUTE_STANDARD_TYPE        \
                                 "," G_FILE_ATTRIBUTE_STANDARD_IS_HIDDEN "," G_FILE_ATTRIBUTE_STANDARD_IS_BACKUP       \
                                 "," G_FILE_ATTRIBUTE_STANDARD_FAST_CONTENT_TYPE "," G_FILE_ATTRIBUTE_TIME_MODIFIED    \
                                 "," G_FILE_ATTRIBUTE_UNIX_DEVICE

/* Folders never walked: they hold thousands of files nobody looks for by name. */
static const char *const SKIP[] = { "node_modules", "__pycache__", "snap", "site-packages", NULL };

/* ---- files ---- */

static void
file_clear (gpointer data)
{
  LnFile *file = data;

  g_free (file->uri);
  g_free (file->name);
  g_free (file->folded);
  g_free (file->type);
}

LnFile *
ln_file_new (const char *uri, const char *name, const char *type, gint64 modified)
{
  LnFile *file = g_rc_box_new0 (LnFile);

  file->uri = g_strdup (uri);
  file->name = g_strdup (name != NULL ? name : "");
  file->folded = ln_fold (file->name);
  file->type = g_strdup (type);
  file->modified = modified;
  return file;
}

LnFile *
ln_file_ref (LnFile *file)
{
  return g_rc_box_acquire (file);
}

void
ln_file_unref (LnFile *file)
{
  g_rc_box_release_full (file, file_clear);
}

GIcon *
ln_file_icon (const LnFile *file)
{
  return g_content_type_get_icon (file->type != NULL && file->type[0] != '\0' ? file->type
                                                                              : "application/octet-stream");
}

/* ---- the rules ---- */

gboolean
ln_files_matches (const char *const *words, const char *folded)
{
  if (words == NULL || words[0] == NULL || folded == NULL)
    return FALSE;
  for (guint i = 0; words[i] != NULL; i++)
    if (strstr (folded, words[i]) == NULL)
      return FALSE;
  return TRUE;
}

static gint
shown_first (gconstpointer pa, gconstpointer pb, gpointer data)
{
  const LnFile *a = *(LnFile *const *) pa, *b = *(LnFile *const *) pb;
  const char *first = data;
  gboolean sa = first != NULL && g_str_has_prefix (a->folded, first);
  gboolean sb = first != NULL && g_str_has_prefix (b->folded, first);

  if (sa != sb)
    return sa ? -1 : 1;
  return a->modified < b->modified ? 1 : a->modified > b->modified ? -1 : 0;
}

void
ln_files_order (GPtrArray *found, const char *first)
{
  g_ptr_array_sort_with_data (found, shown_first, (gpointer) first);
}

GPtrArray *
ln_files_merge (GPtrArray *recent, GPtrArray *found, guint limit)
{
  GPtrArray *out = g_ptr_array_new_with_free_func ((GDestroyNotify) ln_file_unref);
  g_autoptr (GHashTable) seen = g_hash_table_new (g_str_hash, g_str_equal);
  GPtrArray *lists[] = { recent, found };

  for (guint l = 0; l < G_N_ELEMENTS (lists); l++)
    for (guint i = 0; lists[l] != NULL && i < lists[l]->len && out->len < limit; i++)
      {
        LnFile *file = lists[l]->pdata[i];

        if (file->uri == NULL || !g_hash_table_add (seen, file->uri))
          continue;
        g_ptr_array_add (out, ln_file_ref (file));
      }
  return out;
}

char **
ln_files_words (const char *query)
{
  g_autofree char *folded = ln_fold (query);
  g_auto (GStrv) parts = g_strsplit_set (folded, " \t\n\r", -1);
  GPtrArray *words = g_ptr_array_new ();

  for (guint i = 0; parts[i] != NULL; i++)
    if (parts[i][0] != '\0')
      g_ptr_array_add (words, g_strdup (parts[i]));
  g_ptr_array_add (words, NULL);
  return (char **) g_ptr_array_free (words, FALSE);
}

/* ---- the walk ---- */

typedef struct
{
  GFile *dir;
  int depth;
} Folder;

typedef struct
{
  LnFiles *owner; /* NULL once its query was replaced or stopped */
  GCancellable *cancel;
  char **words;
  GFile *root;
  GQueue todo; /* Folder */
  gboolean have_device;
  guint32 device;
  guint folders;
  guint names; /* read from the folders */
  GPtrArray *found; /* LnFile, as found */
  guint shown;      /* found->len at the last report */
  GFileEnumerator *en;
  int depth; /* the open folder's */
} Walk;

struct _LnFiles
{
  LnFilesFunc func;
  gpointer data;
  char *root;  /* NULL: the home folder */
  char *query; /* folded; "" when none */
  GPtrArray *found;
  guint timer;
  guint held;         /* a report that waits for the mouse button (tell) */
  gboolean held_done;
  gboolean up;        /* the button was up at the last look */
  gboolean hold;      /* the menu asked to wait (ln_files_hold) */
  guint later;        /* a report that waits for LN_FILES_GAP since the last one (tell) */
  gint64 told_at;     /* g_get_monotonic_time () of the last report; 0 before the first */
  Walk *walk;
  guint kept, folders, names; /* what the last walk did, for the tests */
};

static void
folder_free (gpointer data)
{
  Folder *folder = data;

  g_object_unref (folder->dir);
  g_free (folder);
}

static void
walk_free (Walk *w)
{
  if (w->owner != NULL && w->owner->walk == w)
    w->owner->walk = NULL;
  g_object_unref (w->cancel);
  g_strfreev (w->words);
  g_object_unref (w->root);
  g_queue_clear_full (&w->todo, folder_free);
  g_ptr_array_unref (w->found);
  g_clear_object (&w->en);
  g_free (w);
}

static gboolean
walk_over (Walk *w)
{
  return w->owner == NULL || g_cancellable_is_cancelled (w->cancel);
}

static gboolean (*button_hook) (void);

void
ln_files_set_button_hook (gboolean (*down) (void))
{
  button_hook = down;
}

static gboolean
button_down (void)
{
  GdkDisplay *display = gdk_display_get_default ();
  GdkModifierType state = 0;

  if (button_hook != NULL)
    return button_hook ();
  if (display == NULL)
    return FALSE;
  gdk_window_get_device_position (gdk_screen_get_root_window (gdk_display_get_default_screen (display)),
                                  gdk_seat_get_pointer (gdk_display_get_default_seat (display)), NULL, NULL, &state);
  return (state & GDK_BUTTON1_MASK) != 0;
}

/* What was found, to the menu. It may search again from here: the array stays alive while it looks at it. */
static void
report_now (LnFiles *f, gboolean done)
{
  g_autoptr (GPtrArray) items = g_ptr_array_ref (f->found);

  f->told_at = g_get_monotonic_time ();
  f->func (items, done, f->data);
}

static gboolean
on_held (gpointer data)
{
  LnFiles *f = data;
  gboolean was_up = f->up;

  f->up = !f->hold && !button_down ();
  if (!f->up || !was_up)
    return G_SOURCE_CONTINUE;
  f->held = 0;
  report_now (f, f->held_done);
  return G_SOURCE_REMOVE;
}

static void tell (LnFiles *f, gboolean done);

static gboolean
on_later (gpointer data)
{
  LnFiles *f = data;

  f->later = 0;
  tell (f, f->held_done);
  return G_SOURCE_REMOVE;
}

/* Tells the menu, once the button is up and its release has reached the tile (one LN_FILES_HOLD later), and at most
 * once in LN_FILES_GAP ms: a tile drawn again just before a press lost the click too. What comes meanwhile waits and is
 * told together. */
static void
tell (LnFiles *f, gboolean done)
{
  gint64 since = g_get_monotonic_time () - f->told_at;

  if (f->held != 0 || f->later != 0)
    {
      f->held_done = done;
      return;
    }
  if (f->told_at != 0 && since < LN_FILES_GAP * 1000)
    {
      f->held_done = done;
      f->later = g_timeout_add (LN_FILES_GAP - since / 1000, on_later, f);
      return;
    }
  if (!f->hold && !button_down ())
    {
      report_now (f, done);
      return;
    }
  f->held_done = done;
  f->up = FALSE;
  f->held = g_timeout_add (LN_FILES_HOLD, on_held, f);
}

static gboolean
same_files (GPtrArray *a, GPtrArray *b)
{
  if (a->len != b->len)
    return FALSE;
  for (guint i = 0; i < a->len; i++)
    if (!g_str_equal (((LnFile *) a->pdata[i])->uri, ((LnFile *) b->pdata[i])->uri))
      return FALSE;
  return TRUE;
}

/* What was found so far, in the order shown, to the menu: when the files shown change, and once at the end. */
static void
walk_report (Walk *w, gboolean done)
{
  LnFiles *f = w->owner;
  GPtrArray *items;

  if (walk_over (w))
    return;
  f->kept = w->found->len;
  f->folders = w->folders;
  f->names = w->names;
  if (!done && w->found->len == w->shown)
    return;
  w->shown = w->found->len;
  if (done)
    {
      f->walk = NULL;
      w->owner = NULL;
    }
  items = g_ptr_array_new_full (w->found->len, (GDestroyNotify) ln_file_unref);
  for (guint i = 0; i < w->found->len; i++)
    g_ptr_array_add (items, ln_file_ref (w->found->pdata[i]));
  ln_files_order (items, w->words[0]);
  if (items->len > LN_FILES_SHOW)
    g_ptr_array_set_size (items, LN_FILES_SHOW);
  if (!done && same_files (items, f->found))
    {
      g_ptr_array_unref (items);
      return;
    }
  g_ptr_array_unref (f->found);
  f->found = items;
  tell (f, done);
}

static void walk_next (Walk *w);

static gboolean
skipped (const char *name)
{
  return g_strv_contains (SKIP, name);
}

/* The open folder read (or no longer needed): what it found on the screen, then the next one. */
static void
folder_over (Walk *w)
{
  g_file_enumerator_close_async (w->en, G_PRIORITY_LOW, NULL, NULL, NULL);
  g_clear_object (&w->en);
  walk_report (w, FALSE); /* a folder at a time on the screen */
  walk_next (w);
}

static void
on_files (GObject *source, GAsyncResult *result, gpointer data)
{
  Walk *w = data;
  GList *infos = g_file_enumerator_next_files_finish (G_FILE_ENUMERATOR (source), result, NULL);

  if (infos == NULL || walk_over (w))
    {
      g_list_free_full (infos, g_object_unref);
      folder_over (w);
      return;
    }
  for (GList *l = infos; l != NULL; l = l->next)
    {
      GFileInfo *info = l->data;
      const char *name = g_file_info_get_display_name (info);
      gboolean folder;
      g_autoptr (GFile) child = NULL;
      g_autofree char *folded = NULL;

      w->names++;
      if (name == NULL || g_file_info_get_is_hidden (info) || g_file_info_get_is_backup (info) || name[0] == '.')
        continue;
      folder = g_file_info_get_file_type (info) == G_FILE_TYPE_DIRECTORY;
      child = g_file_enumerator_get_child (w->en, info);
      if (folder && w->depth < LN_FILES_MAX_DEPTH && !skipped (name)
          && (!w->have_device || g_file_info_get_attribute_uint32 (info, G_FILE_ATTRIBUTE_UNIX_DEVICE) == w->device))
        {
          Folder *next = g_new0 (Folder, 1);

          next->dir = g_object_ref (child);
          next->depth = w->depth + 1;
          g_queue_push_tail (&w->todo, next);
        }
      folded = ln_fold (name);
      if (w->found->len < LN_FILES_KEEP && ln_files_matches ((const char *const *) w->words, folded))
        {
          g_autofree char *uri = g_file_get_uri (child);
          const char *type = folder ? "inode/directory"
                                    : g_file_info_get_attribute_string (info,
                                                                        G_FILE_ATTRIBUTE_STANDARD_FAST_CONTENT_TYPE);

          g_ptr_array_add (w->found,
                           ln_file_new (uri, name, type,
                                        (gint64) g_file_info_get_attribute_uint64 (info,
                                                                                   G_FILE_ATTRIBUTE_TIME_MODIFIED)));
        }
    }
  g_list_free_full (infos, g_object_unref);
  /* Enough kept: the rest of a big folder is not read (walk_next ends the walk). */
  if (w->found->len >= LN_FILES_KEEP)
    {
      folder_over (w);
      return;
    }
  g_file_enumerator_next_files_async (w->en, LN_FILES_BATCH, G_PRIORITY_LOW, w->cancel, on_files, w);
}

static void
on_enumerated (GObject *source, GAsyncResult *result, gpointer data)
{
  Walk *w = data;

  w->en = g_file_enumerate_children_finish (G_FILE (source), result, NULL);
  if (w->en == NULL || walk_over (w))
    {
      walk_next (w); /* unreadable, or cancelled (walk_next sees it) */
      return;
    }
  g_file_enumerator_next_files_async (w->en, LN_FILES_BATCH, G_PRIORITY_LOW, w->cancel, on_files, w);
}

static void
walk_next (Walk *w)
{
  Folder *folder;

  if (walk_over (w))
    {
      walk_free (w);
      return;
    }
  if (g_queue_is_empty (&w->todo) || w->folders >= LN_FILES_MAX_FOLDERS || w->found->len >= LN_FILES_KEEP)
    {
      walk_report (w, TRUE);
      walk_free (w);
      return;
    }
  folder = g_queue_pop_head (&w->todo);
  w->folders++;
  w->depth = folder->depth;
  g_file_enumerate_children_async (folder->dir, ATTRS, G_FILE_QUERY_INFO_NOFOLLOW_SYMLINKS, G_PRIORITY_LOW, w->cancel,
                                   on_enumerated, w);
  folder_free (folder);
}

static void
on_device (GObject *source, GAsyncResult *result, gpointer data)
{
  Walk *w = data;
  g_autoptr (GFileInfo) info = g_file_query_info_finish (G_FILE (source), result, NULL);

  if (info != NULL && g_file_info_has_attribute (info, G_FILE_ATTRIBUTE_UNIX_DEVICE))
    {
      w->have_device = TRUE;
      w->device = g_file_info_get_attribute_uint32 (info, G_FILE_ATTRIBUTE_UNIX_DEVICE);
    }
  walk_next (w);
}

static gboolean
start_walk (gpointer data)
{
  LnFiles *f = data;
  Walk *w = g_new0 (Walk, 1);
  Folder *top = g_new0 (Folder, 1);

  f->timer = 0;
  w->owner = f;
  w->cancel = g_cancellable_new ();
  w->words = ln_files_words (f->query);
  w->root = g_file_new_for_path (f->root != NULL ? f->root : g_get_home_dir ());
  g_queue_init (&w->todo);
  w->found = g_ptr_array_new_with_free_func ((GDestroyNotify) ln_file_unref);
  top->dir = g_object_ref (w->root);
  top->depth = 0;
  g_queue_push_tail (&w->todo, top);
  f->walk = w;
  f->kept = f->folders = f->names = 0;
  g_file_query_info_async (w->root, G_FILE_ATTRIBUTE_UNIX_DEVICE, G_FILE_QUERY_INFO_NONE, G_PRIORITY_LOW, w->cancel,
                           on_device, w);
  return G_SOURCE_REMOVE;
}

/* ---- the search ---- */

LnFiles *
ln_files_new (LnFilesFunc func, gpointer data)
{
  LnFiles *f = g_new0 (LnFiles, 1);

  f->func = func;
  f->data = data;
  f->query = g_strdup ("");
  f->found = g_ptr_array_new_with_free_func ((GDestroyNotify) ln_file_unref);
  return f;
}

void
ln_files_free (LnFiles *f)
{
  if (f == NULL)
    return;
  ln_files_stop (f); /* the walk frees itself when its call under way comes back, cancelled */
  g_ptr_array_unref (f->found);
  g_free (f->query);
  g_free (f->root);
  g_free (f);
}

/* QUERY folded, its words joined by one space: what "the same query" means. */
static char *
fold_query (const char *query)
{
  g_auto (GStrv) words = ln_files_words (query != NULL ? query : "");

  return g_strjoinv (" ", words);
}

void
ln_files_search (LnFiles *f, const char *query)
{
  g_autofree char *folded = fold_query (query);

  if (g_str_equal (folded, f->query))
    return;
  ln_files_stop (f);
  g_free (f->query);
  f->query = g_steal_pointer (&folded);
  if (g_utf8_strlen (f->query, -1) < LN_FILES_MIN_LENGTH)
    return;
  f->timer = g_timeout_add (LN_FILES_DELAY, start_walk, f);
}

void
ln_files_hold (LnFiles *f, gboolean hold)
{
  f->hold = hold;
}

void
ln_files_stop (LnFiles *f)
{
  if (f == NULL)
    return;
  g_clear_handle_id (&f->timer, g_source_remove);
  g_clear_handle_id (&f->held, g_source_remove);
  g_clear_handle_id (&f->later, g_source_remove);
  if (f->walk != NULL)
    {
      g_cancellable_cancel (f->walk->cancel);
      f->walk->owner = NULL;
      f->walk = NULL;
    }
  g_free (f->query);
  f->query = g_strdup ("");
  g_ptr_array_set_size (f->found, 0);
}

GPtrArray *
ln_files_get_found (LnFiles *f)
{
  return f->found;
}

gboolean
ln_files_is_for (LnFiles *f, const char *query)
{
  g_autofree char *folded = fold_query (query);

  return f->query[0] != '\0' && g_str_equal (folded, f->query);
}

gboolean
ln_files_key_chooses (guint keyval)
{
  switch (keyval)
    {
    case GDK_KEY_Return:
    case GDK_KEY_KP_Enter:
    case GDK_KEY_ISO_Enter:
    case GDK_KEY_Up:
    case GDK_KEY_KP_Up:
    case GDK_KEY_Down:
    case GDK_KEY_KP_Down:
    case GDK_KEY_Left:
    case GDK_KEY_KP_Left:
    case GDK_KEY_Right:
    case GDK_KEY_KP_Right:
    case GDK_KEY_Tab:
    case GDK_KEY_ISO_Left_Tab:
    case GDK_KEY_KP_Tab:
    case GDK_KEY_Menu:
      return TRUE;
    default:
      return FALSE;
    }
}

void
ln_files_set_root (LnFiles *f, const char *path)
{
  g_free (f->root);
  f->root = g_strdup (path);
}

guint
ln_files_get_kept (LnFiles *f)
{
  return f->kept;
}

guint
ln_files_get_folders (LnFiles *f)
{
  return f->folders;
}

guint
ln_files_get_names (LnFiles *f)
{
  return f->names;
}

gboolean
ln_files_is_walking (LnFiles *f)
{
  return f->walk != NULL;
}

/* ---- opening ---- */

static gboolean (*open_hook) (const char *uri, gpointer data);
static gpointer open_hook_data;

void
ln_files_set_open_hook (gboolean (*hook) (const char *uri, gpointer data), gpointer data)
{
  open_hook = hook;
  open_hook_data = data;
}

void
ln_files_open (GtkWidget *widget, const char *uri)
{
  g_autoptr (GError) error = NULL;
  g_autoptr (GdkAppLaunchContext) context = NULL;

  if (open_hook != NULL && open_hook (uri, open_hook_data))
    return;
  if (widget != NULL)
    {
      context = gdk_display_get_app_launch_context (gtk_widget_get_display (widget));
      gdk_app_launch_context_set_timestamp (context, gtk_get_current_event_time ());
    }
  if (!g_app_info_launch_default_for_uri (uri, context != NULL ? G_APP_LAUNCH_CONTEXT (context) : NULL, &error))
    {
      const char *argv[] = { "xdg-open", uri, NULL };

      g_warning ("launcher: cannot open %s: %s", uri, error->message);
      g_spawn_async (NULL, (char **) argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, NULL);
    }
}
