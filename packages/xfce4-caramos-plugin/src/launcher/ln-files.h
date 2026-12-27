/*
 * CaramOS launcher for the Xfce panel: the files of the home folder for the search.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * CaramOS Looks' homesearch.js on Cinnamon, in C: owner 20/12, an image named "2026…" in the home folder, and "2026"
 * in the Start menu ("Tìm ứng dụng, cài đặt và tệp") found nothing.
 *
 * The panel draws on the thread that walks the folders, so the walk never holds a key: it starts LN_FILES_DELAY ms
 * after the last key, from LN_FILES_MIN_LENGTH letters, reads the folders with Gio's async calls at low priority,
 * LN_FILES_BATCH names at a time, and stops as soon as another query comes (one GCancellable, cancelled) or the menu
 * closes (ln_files_stop). It stays on the home folder's file system (no network drive or disk mounted in it), out of
 * hidden and backup entries and of node_modules, __pycache__, snap and site-packages, at most LN_FILES_MAX_DEPTH
 * folders deep and LN_FILES_MAX_FOLDERS folders, and keeps at most LN_FILES_KEEP names found. The apps do not wait
 * for it: the menus show them at once, the files come after.
 */

#ifndef LN_FILES_H
#define LN_FILES_H

#include <gtk/gtk.h>

G_BEGIN_DECLS

#define LN_FILES_DELAY 250       /* ms after the last key */
#define LN_FILES_MIN_LENGTH 2    /* letters typed before the files are searched */
#define LN_FILES_MAX_DEPTH 6     /* folders under the home folder */
#define LN_FILES_MAX_FOLDERS 4000
#define LN_FILES_KEEP 200        /* names found before the walk stops */
#define LN_FILES_SHOW 6          /* shown */
#define LN_FILES_BATCH 64        /* names read at a time */
#define LN_FILES_HOLD 50         /* ms between two looks at a mouse button that is down */
#define LN_FILES_GAP 200         /* ms at least between two reports: the tiles are drawn again at each */

/* A file found (or a recent file): what the menus draw and open. Reference counted. */
typedef struct
{
  char *uri;
  char *name;     /* its display name */
  char *folded;   /* ln_fold of the name */
  char *type;     /* its content type: its icon */
  gint64 modified; /* seconds since the epoch */
} LnFile;

LnFile *ln_file_new (const char *uri, const char *name, const char *type, gint64 modified);
LnFile *ln_file_ref (LnFile *file);
void ln_file_unref (LnFile *file);
/* The icon of FILE's type (a new reference). */
GIcon *ln_file_icon (const LnFile *file);
G_DEFINE_AUTOPTR_CLEANUP_FUNC (LnFile, ln_file_unref)

/* The rules, without the disk. WORDS: the folded words typed (NULL-terminated, no empty one). */
/* Every word is in FOLDED (a folded name); FALSE without words. */
gboolean ln_files_matches (const char *const *words, const char *folded);
/* FOUND (LnFile) sorted as shown: names that start with FIRST (a folded word) first, then the newest. */
void ln_files_order (GPtrArray *found, const char *first);
/* RECENT then FOUND (LnFile), each URI once, at most LIMIT: a new array holding a reference to each. */
GPtrArray *ln_files_merge (GPtrArray *recent, GPtrArray *found, guint limit);
/* QUERY's words, folded and split on spaces. */
char **ln_files_words (const char *query);

typedef struct _LnFiles LnFiles;

/* ITEMS (LnFile, at most LN_FILES_SHOW, in the order to show; the walk's: take a reference to keep them) found so
 * far for the search under way, each time they change; DONE once the walk is over. Never called for a query that was
 * replaced or stopped, nor while a mouse button is down: a tile drawn again between the press and the release of the
 * button loses the click. */
typedef void (*LnFilesFunc) (GPtrArray *items, gboolean done, gpointer data);

LnFiles *ln_files_new (LnFilesFunc func, gpointer data);
void ln_files_free (LnFiles *files);
/* QUERY as typed. The walk starts LN_FILES_DELAY ms later unless another query comes first. The same query again
 * (the menu drawing what was found) keeps the walk and what it found. */
void ln_files_search (LnFiles *files, const char *query);
/* The walk and the timer stop; the next search starts again. */
void ln_files_stop (LnFiles *files);
/* HOLD: a report waits as while a button is down, since a menu that draws its tiles again would close the small menu
 * open on one of them. It comes once HOLD is FALSE. */
void ln_files_hold (LnFiles *files, gboolean hold);
/* What was found for the query under way (LnFile, at most LN_FILES_SHOW; empty before the first report). */
GPtrArray *ln_files_get_found (LnFiles *files);
/* Whether QUERY (as typed) is the one searched for. */
gboolean ln_files_is_for (LnFiles *files, const char *query);

/* For the tests: the folder walked instead of the home folder (NULL: the home folder), and what the last walk did. */
void ln_files_set_root (LnFiles *files, const char *path);
guint ln_files_get_kept (LnFiles *files);
guint ln_files_get_folders (LnFiles *files);
guint ln_files_get_names (LnFiles *files);
gboolean ln_files_is_walking (LnFiles *files);
/* For the tests: DOWN says whether the mouse button is down (NULL: the display's pointer says). */
void ln_files_set_button_hook (gboolean (*down) (void));

/* Whether KEYVAL opens or chooses one of the results: Enter, the arrows, Tab, Menu. The menus search in an idle, after
 * the keys that wait, so such a key first runs the search that is due. Lotus gives the word to the box and then takes it
 * out of its preedit: searched for in between, the word stands there twice and nothing is found, and Enter, which made
 * Lotus let go, opened nothing (4 of 340 searches, soak of 1.7.0). */
gboolean ln_files_key_chooses (guint keyval);

/* Opens URI with the program the account opens it with, on WIDGET's display (may be NULL). */
void ln_files_open (GtkWidget *widget, const char *uri);
/* For the tests: HOOK gets the URI instead (returns TRUE when it took it). */
void ln_files_set_open_hook (gboolean (*hook) (const char *uri, gpointer data), gpointer data);

G_END_DECLS

#endif
