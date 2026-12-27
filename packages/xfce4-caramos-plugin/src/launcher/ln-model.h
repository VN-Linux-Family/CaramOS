/*
 * CaramOS launcher for the Xfce panel: the apps and their folders.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The system menu as garcon reads it (xfce-applications.menu with every file merged into it, CaramOS's caramos.menu
 * among them), in plain structs: the launcher's folders in the menu's <Layout> order with CaramOS's first, and every
 * app once for the search. Loading reads every .desktop file, so it runs in a thread (ln_model_load_async); the
 * model is never changed after it is made and is shared by reference.
 */

#ifndef LN_MODEL_H
#define LN_MODEL_H

#include <gio/gio.h>

G_BEGIN_DECLS

typedef struct
{
  char *id;       /* desktop file id: firefox.desktop */
  char *name;     /* as the menu shows it, in the session's language */
  char *icon;     /* icon name or absolute path; may be NULL */
  char *path;     /* the .desktop file, for launching */
  char *hay;      /* ln_fold of the name, generic name, keywords and id: what the search looks in */
  char *tight;    /* the folded names without spaces: "maytinh" finds "Máy tính" */
  char *folded;   /* ln_fold of the name alone */
  char *folded_own; /* ln_fold of the app's own name when a Vietnamese one of CaramOS's replaces it (ln-names.c), so
                     * that name ranks as a name too; NULL otherwise */
  char *sort_key; /* g_utf8_collate_key of the name */
  gboolean settings; /* a settings dialog: listed after the apps in a search */
} LnApp;

typedef struct
{
  char *id;         /* the .directory file's name without .directory: caramos, xfce-accessories */
  char *name;
  GPtrArray *apps;  /* LnApp, borrowed from the model's apps; sorted by name */
  char *icon;       /* the .directory file's icon name (or path); may be NULL */
} LnFolder;

typedef struct
{
  gatomicrefcount ref;
  GPtrArray *apps;    /* LnApp, owned; every app of the menu once, sorted by name */
  GPtrArray *folders; /* LnFolder, owned; the menu's folders, CaramOS's first; none is empty */
  GHashTable *by_id;  /* id -> LnApp, borrowed */
  GObject *menu;      /* the GarconMenu it was read from: its "reload-required" signal says when to read it again */
} LnModel;

/* The folder CaramOS's own apps are in (caramos-ota's caramos.menu, Directory caramos.directory). */
#define LN_CARAMOS_FOLDER "caramos"

LnModel *ln_model_ref (LnModel *model);
void ln_model_unref (LnModel *model);
G_DEFINE_AUTOPTR_CLEANUP_FUNC (LnModel, ln_model_unref)

/* Reads MENU_FILE (NULL: the session's applications menu, XDG_MENU_PREFIX + applications.menu) in a thread and
 * calls back with the model, or NULL and an error. ln_model_load_finish returns a new reference. */
void ln_model_load_async (const char *menu_file, GCancellable *cancellable, GAsyncReadyCallback callback,
                          gpointer user_data);
LnModel *ln_model_load_finish (GAsyncResult *result, GError **error);

/* The same, without a thread (the tests). */
LnModel *ln_model_load (const char *menu_file, GError **error);

LnApp *ln_model_lookup (LnModel *model, const char *id);

/* Text as the search compares it: no Vietnamese tone marks or other diacritics, đ as d, lower case. "Tệp" -> "tep",
 * "Đồ họa" -> "do hoa". Free with g_free. */
char *ln_fold (const char *text);

/* The apps whose search text holds every word of QUERY (folded and split at spaces): the name that is QUERY first, then
 * those that begin with it, then those that begin with its first word; apps before settings dialogs, otherwise by name. A new array of borrowed LnApp; empty when
 * nothing matches or QUERY is blank. */
GPtrArray *ln_model_search (LnModel *model, const char *query);

/* How the name of APP, or its own one that a Vietnamese one replaces, stands to QUERY: 2 it is exactly that, 1 it begins
 * with it, 0 neither. Spaces do not count. */
int ln_model_name_match (const LnApp *app, const char *query);

/* ---- "Mở gần đây": the apps the launcher opened, the last one first ---- */

/* An app opened from the launcher and how many times. "Mở gần đây" lists the apps by uses, as Cinnamon's AppUsage,
 * the last opened first among equals. */
typedef struct
{
  char *id;
  guint uses;
} LnUse;

/* The uses in the state file (g_get_user_state_dir ()/caramos-launcher/recent: "USES ID" a line, the last opened
 * first; a line of an id alone, from launcher 2.1.0, counts once); NULL when the file is missing. A GPtrArray of
 * LnUse, the last opened first, that frees them. */
GPtrArray *ln_recent_read (void);

/* IDS (Whisker's recent apps, the last first) as uses of once each. */
GPtrArray *ln_recent_from_ids (const char *const *ids);

/* LIST (may be NULL) with ID opened once more and first: a new list of at most MAX apps, the last opened kept. */
GPtrArray *ln_recent_push (GPtrArray *list, const char *id, guint max);

/* Writes LIST to the state file without waiting. */
void ln_recent_write_async (GPtrArray *list);

/* LIST's ids, the most used first, the last opened first among equals. Free with g_strfreev. */
char **ln_recent_ranked (GPtrArray *list);

/* The apps "Mở gần đây" falls back on, so that it is never empty, as on Cinnamon: the file manager (FILES, the
 * default app of folders, else Nemo or Thunar), App Center, the web browser (BROWSER, the default handler of http,
 * else Firefox) and the system settings; those the model shows (not missing, not NoDisplay or Hidden), each once, in
 * that order. FILES and BROWSER may be NULL. Free with g_strfreev. */
char **ln_default_apps (LnModel *model, const char *files, const char *browser);

/* The apps to show: those of RECENT that the model has, then those of STARTERS, MAX in all, each once. A new array of
 * borrowed LnApp. */
GPtrArray *ln_recent_apps (LnModel *model, const char *const *recent, const char *const *starters, guint max);

G_END_DECLS

#endif
