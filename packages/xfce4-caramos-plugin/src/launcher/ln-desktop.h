/*
 * CaramOS launcher for the Xfce panel: an app's icon on the desktop ("Add to the desktop" of a right click).
 */

#ifndef LN_DESKTOP_H
#define LN_DESKTOP_H

#include <glib.h>

G_BEGIN_DECLS

/* "Uninstall" of a right click: Mint's program, with the app's .desktop file. CaramOS guards it (caramos-ota). */
#define LN_REMOVE_APPLICATION "mint-remove-application"

/* Where the icon of the app in PATH (its .desktop file) goes on the desktop: a new string, or NULL when it is there
 * already, PATH is NULL or the account has no desktop folder. */
char *ln_desktop_icon (const char *path);

/* Puts it there, as a launcher the desktop runs without asking. */
gboolean ln_desktop_add (const char *path, GError **error);

G_END_DECLS

#endif
