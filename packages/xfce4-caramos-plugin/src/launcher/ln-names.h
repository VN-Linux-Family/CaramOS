/* Vietnamese names for the Xfce apps and menu folders that ship none: no Name[vi] in their .desktop or .directory
 * file, so a Vietnamese session showed "Display", "Keyboard", "Settings"... A small table in the launcher rather than
 * copies of the files, which would drift from their packages (Exec, Actions). */
#pragma once

#include <glib.h>

G_BEGIN_DECLS

typedef struct
{
  const char *id;       /* desktop file id (xfce-display-settings.desktop) or .directory name (xfce-settings) */
  const char *name;     /* the Vietnamese name; NULL keeps the app's own (a brand: Timeshift) */
  const char *keywords; /* more Vietnamese words for the search, space separated; may be NULL */
} LnName;

/* TRUE when the session's first language is Vietnamese (LANGUAGE, LC_ALL, LC_MESSAGES, LANG). */
gboolean ln_names_wanted (void);

/* The whole table, sorted by id; N gets its length. */
const LnName *ln_names_all (guint *n);

/* The entry of ID; NULL when the table has none. */
const LnName *ln_names_lookup (const char *id);

/* The entry of ID for the file PATH (.desktop or .directory) when the session is Vietnamese and the file has no
 * Vietnamese name of its own (a Name[vi] that repeats Name is none); NULL otherwise. Reads PATH only for the ids in
 * the table. */
const LnName *ln_names_for (const char *id, const char *path);

G_END_DECLS
