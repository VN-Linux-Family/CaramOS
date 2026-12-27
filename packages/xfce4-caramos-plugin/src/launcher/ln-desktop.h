/*
 * CaramOS launcher for the Xfce panel: an app's icon on the desktop ("Add to the desktop" of a right click).
 */

#ifndef LN_DESKTOP_H
#define LN_DESKTOP_H

#include <gtk/gtk.h>

G_BEGIN_DECLS

/* "Uninstall" of a right click: Mint's program, with the app's .desktop file. CaramOS guards it (caramos-ota). */
#define LN_REMOVE_APPLICATION "mint-remove-application"
/* The notification of an icon that could not be written (a full disk, a folder that cannot be written), up to the
 * reason, which follows it (ln-i18n.h). */
#define LN_DESKTOP_FAILED "notify-send", "--icon=dialog-error", _("The icon could not be put on the desktop")

/* That reason, in the language of the session: GLib's own text is English in a Vietnamese one. Never NULL. */
const char *ln_desktop_failed_reason (const GError *error);

/* Where the icon of the app in PATH (its .desktop file) goes on the desktop: a new string, or NULL when it is there
 * already, PATH is NULL or the account has no desktop folder. */
char *ln_desktop_icon (const char *path);

/* Puts it there, as a launcher the desktop runs without asking. */
gboolean ln_desktop_add (const char *path, GError **error);

/* The keys while a small menu of ITEMS (GtkButton, borrowed) is open, its entry *CHOSEN (-1: none): Up and Down
 * choose, Enter runs the chosen one. LN_MENU_KEY_NONE: not the menu's (Esc, or a modifier alone, such as the Ctrl+Shift
 * that switches the input method); LN_MENU_KEY_CLOSE: any other key, the caller closes the menu so that the key never
 * acts on what is behind it. */
typedef enum
{
  LN_MENU_KEY_NONE,
  LN_MENU_KEY_DONE,
  LN_MENU_KEY_CLOSE,
} LnMenuKey;
LnMenuKey ln_menu_key (GPtrArray *items, int *chosen, guint keyval);

/* The first click on BUTTON of a menu opened with the Windows key counts, though the pointer has not moved since. */
void ln_button_first_click (GtkWidget *button);

/* The word the input method still holds (*PREEDIT, searched for already) becomes ENTRY's text and *PREEDIT is NULL: for
 * a small menu opened by the mouse. Lotus would else drop the word at the next key, the search would be drawn again and
 * the menu gone, and the key would act behind it. */
void ln_entry_take_word (GtkEntry *entry, char **preedit);

/* What is selected goes with the first letter the input method shows, as it does without one: GTK leaves it there until
 * the word is handed over, and the search looked for the old and the new text together (Ctrl+A, then another word). */
void ln_entry_replaces_selection (GtkEntry *entry);

/* For the tests: what marks the icon as trusted (xfce_g_file_set_trusted, which needs gvfs); NULL: that again. */
void ln_desktop_set_trust_hook (gboolean (*trust) (GFile *icon, GError **error));

G_END_DECLS

#endif
