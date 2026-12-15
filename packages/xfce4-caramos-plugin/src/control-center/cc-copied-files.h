/*
 * CaramOS Control Center for the Xfce panel: files copied on the Xfce Desktop paste in Files (Nemo), ticket H-1204.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The Desktop of the Xfce edition is xfdesktop 4.18, and Files is Nemo. They pass copied files through the clipboard
 * as x-special/gnome-copied-files: "copy" or "cut", then the files' URIs, one per line. xfdesktop ends each URI with
 * "\r\n", while Nemo splits the list at "\n" only, so each file keeps a "\r" in its name and the paste fails.
 * CcCopiedFilesFix watches the clipboard and, when its owner offers such a list, offers the same files again with
 * plain line ends. Any other clipboard content is left alone.
 */

#ifndef CC_COPIED_FILES_H
#define CC_COPIED_FILES_H

#include <glib-object.h>

/* TRUE when DATA (LEN bytes) is a copied-files list written with "\r" in it: then *ACTION is "copy" or "cut" and *URIS
 * the NULL-terminated URIs (free both with g_free and g_strfreev). FALSE, and nothing set, when DATA has no "\r"
 * (nothing to fix), is not such a list, is not UTF-8 or has a NUL byte, or is NULL. */
gboolean cc_copied_files_fixed_list (const guchar *data, gsize len, char **action, char ***uris);

/* The list as Nemo and Thunar write it: ACTION, then the URIs, joined by "\n", with no line end after the last. */
GBytes *cc_copied_files_bytes (const char *action, char **uris);

/* The files as text: their paths (or what GIO shows for a place that has none), one per line. Free with g_free. */
char *cc_copied_files_paths (char **uris);

/* A watcher of the CLIPBOARD of the default display, as an object: it connects to "owner-change" when created and
 * disconnects, and lets go of the clipboard if it owns it, when the object is finalized. It never waits. */
GObject *cc_copied_files_fix_new (void);

#endif
