/*
 * CaramOS launcher for the Xfce panel: an app's icon on the desktop ("Add to the desktop" of a right click).
 */

#include <gdk/gdkkeysyms.h>
#include <glib/gstdio.h>
#include <gtk/gtk.h>
#include <string.h>
#include <libxfce4util/libxfce4util.h>

#include "ln-desktop.h"
#undef _ /* libxfce4util has one for its own domain */
#include "ln-i18n.h"
#include "ln-names.h"

char *
ln_desktop_icon (const char *path)
{
  const char *folder = g_get_user_special_dir (G_USER_DIRECTORY_DESKTOP);
  g_autofree char *name = NULL, *icon = NULL;

  /* Without a desktop folder it is the home folder, or one that does not exist. */
  if (path == NULL || folder == NULL || g_strcmp0 (folder, g_get_home_dir ()) == 0
      || !g_file_test (folder, G_FILE_TEST_IS_DIR))
    return NULL;
  name = g_path_get_basename (path);
  icon = g_build_filename (folder, name, NULL);
  return g_file_test (icon, G_FILE_TEST_EXISTS) ? NULL : g_steal_pointer (&icon);
}

static gboolean (*trust_hook) (GFile *icon, GError **error);

void
ln_desktop_set_trust_hook (gboolean (*trust) (GFile *icon, GError **error))
{
  trust_hook = trust;
}

static gboolean
trust (GFile *icon, GError **error)
{
  if (trust_hook != NULL)
    return trust_hook (icon, error);
  return xfce_g_file_set_trusted (icon, TRUE, NULL, error);
}

/* The icon's name as the menu shows it: an app without a Vietnamese name takes CaramOS's in a Vietnamese session
 * (ln-names.c), and the desktop only knows what the file says. What cannot be written leaves the app's own name. */
static void
name_as_in_the_menu (const char *icon, const char *path)
{
  g_autofree char *id = g_path_get_basename (path);
  const LnName *vi = ln_names_for (id, path);
  g_autoptr (GKeyFile) file = g_key_file_new ();
  g_autoptr (GError) error = NULL;

  if (vi == NULL || vi->name == NULL)
    return;
  if (g_key_file_load_from_file (file, icon, G_KEY_FILE_KEEP_COMMENTS | G_KEY_FILE_KEEP_TRANSLATIONS, &error))
    {
      g_key_file_set_string (file, "Desktop Entry", "Name[vi]", vi->name);
      g_key_file_save_to_file (file, icon, &error);
    }
  if (error != NULL)
    g_info ("launcher: %s: %s", icon, error->message);
}

gboolean
ln_desktop_add (const char *path, GError **error)
{
  g_autofree char *icon = ln_desktop_icon (path);
  g_autoptr (GFile) from = NULL, to = NULL;
  g_autoptr (GError) untrusted = NULL;

  if (icon == NULL)
    return TRUE;
  from = g_file_new_for_path (path);
  to = g_file_new_for_path (icon);
  if (!g_file_copy (from, to, G_FILE_COPY_NONE, NULL, NULL, NULL, error))
    return FALSE;
  name_as_in_the_menu (icon, path);
  /* Xfce asks before it runs a launcher unless it is executable and carries its own checksum. Without the checksum
   * (no gvfs) the icon is there all the same, with that question. */
  g_chmod (icon, 0755);
  if (!trust (to, &untrusted))
    g_info ("launcher: %s: %s", icon, untrusted->message);
  return TRUE;
}

const char *
ln_desktop_failed_reason (const GError *error)
{
  if (g_error_matches (error, G_IO_ERROR, G_IO_ERROR_NO_SPACE))
    return _("The drive is full.");
  if (g_error_matches (error, G_IO_ERROR, G_IO_ERROR_PERMISSION_DENIED)
      || g_error_matches (error, G_IO_ERROR, G_IO_ERROR_READ_ONLY))
    return _("Your Desktop folder does not allow new files.");
  return _("The icon could not be written.");
}

LnMenuKey
ln_menu_key (GPtrArray *items, int *chosen, guint keyval)
{
  int n = (int) items->len, step = 0;

  if (keyval == GDK_KEY_Escape || (keyval >= GDK_KEY_Shift_L && keyval <= GDK_KEY_Hyper_R)
      || keyval == GDK_KEY_ISO_Level3_Shift || keyval == GDK_KEY_ISO_Next_Group || keyval == GDK_KEY_ISO_Prev_Group)
    return LN_MENU_KEY_NONE;
  switch (keyval)
    {
    case GDK_KEY_Down:
    case GDK_KEY_KP_Down:
      step = 1;
      break;
    case GDK_KEY_Up:
    case GDK_KEY_KP_Up:
      step = -1;
      break;
    case GDK_KEY_Return:
    case GDK_KEY_KP_Enter:
    case GDK_KEY_ISO_Enter:
      if (*chosen >= 0 && *chosen < n)
        {
          gtk_button_clicked (items->pdata[*chosen]); /* may close the menu: ITEMS is not looked at again */
          return LN_MENU_KEY_DONE;
        }
      return LN_MENU_KEY_CLOSE;
    default:
      return LN_MENU_KEY_CLOSE;
    }
  if (n == 0)
    return LN_MENU_KEY_DONE;
  if (*chosen >= 0 && *chosen < n)
    gtk_widget_unset_state_flags (items->pdata[*chosen], GTK_STATE_FLAG_PRELIGHT);
  *chosen = *chosen < 0 || *chosen >= n ? (step > 0 ? 0 : n - 1) : (*chosen + step + n) % n;
  gtk_widget_set_state_flags (items->pdata[*chosen], GTK_STATE_FLAG_PRELIGHT, FALSE);
  return LN_MENU_KEY_DONE;
}

/* A button counts a release as a click only while it knows the pointer is in. The menu opened with the Windows key
 * under a pointer that rests gives it no crossing, and the menu's grab, which GDK turns on at the press, tells it the
 * pointer left: the first click was lost (for-1.7.md, "cú bấm đầu không ăn"). A release inside the button tells it the
 * pointer is in, just before the button looks. */
static gboolean
on_release_enter (GtkWidget *button, GdkEventButton *event, gpointer user_data)
{
  GdkEvent *enter;

  if (event->button != GDK_BUTTON_PRIMARY || event->x < 0 || event->y < 0
      || event->x >= gdk_window_get_width (event->window) || event->y >= gdk_window_get_height (event->window))
    return FALSE;
  enter = gdk_event_new (GDK_ENTER_NOTIFY);
  enter->crossing.window = g_object_ref (event->window);
  enter->crossing.send_event = TRUE;
  enter->crossing.time = event->time;
  enter->crossing.x = event->x;
  enter->crossing.y = event->y;
  enter->crossing.x_root = event->x_root;
  enter->crossing.y_root = event->y_root;
  enter->crossing.mode = GDK_CROSSING_NORMAL;
  enter->crossing.detail = GDK_NOTIFY_ANCESTOR;
  gdk_event_set_device (enter, gdk_event_get_device ((GdkEvent *) event));
  gtk_widget_event (button, enter);
  gdk_event_free (enter);
  return FALSE;
}

void
ln_button_first_click (GtkWidget *button)
{
  g_signal_connect (button, "button-release-event", G_CALLBACK (on_release_enter), NULL);
}

/* The input method hands the word it held over once more after its reset, a moment later, as it runs in a process of its
 * own: "tinhtinh". That one is left out; what is typed is not touched. */
#define TAKEN_WORD "ln-taken-word"
#define TAKEN_UNTIL "ln-taken-until"

static void
on_insert_after_take (GtkEditable *entry, const char *text, int length, int *position, gpointer user_data)
{
  const char *word = g_object_get_data (G_OBJECT (entry), TAKEN_WORD);
  gint64 *until = g_object_get_data (G_OBJECT (entry), TAKEN_UNTIL);
  gsize size = length < 0 ? strlen (text) : (gsize) length;

  if (word == NULL || until == NULL)
    return;
  if (g_get_monotonic_time () < *until && strlen (word) == size && strncmp (word, text, size) == 0)
    g_signal_stop_emission_by_name (entry, "insert-text");
  g_object_set_data (G_OBJECT (entry), TAKEN_WORD, NULL);
}

void
ln_entry_take_word (GtkEntry *entry, char **preedit)
{
  g_autofree char *text = NULL;
  g_autofree char *word = NULL;
  gint64 *until;

  if (*preedit == NULL || (*preedit)[0] == '\0')
    return;
  text = g_strconcat (gtk_entry_get_text (entry), *preedit, NULL);
  gtk_entry_reset_im_context (entry);
  word = g_steal_pointer (preedit);
  g_object_set_data (G_OBJECT (entry), TAKEN_WORD, NULL);
  gtk_entry_set_text (entry, text);
  gtk_editable_set_position (GTK_EDITABLE (entry), -1);
  if (g_object_get_data (G_OBJECT (entry), TAKEN_UNTIL) == NULL)
    g_signal_connect (entry, "insert-text", G_CALLBACK (on_insert_after_take), NULL);
  until = g_new (gint64, 1);
  *until = g_get_monotonic_time () + G_USEC_PER_SEC / 2;
  g_object_set_data_full (G_OBJECT (entry), TAKEN_UNTIL, until, g_free);
  g_object_set_data_full (G_OBJECT (entry), TAKEN_WORD, g_steal_pointer (&word), g_free);
}

static void
on_preedit_replaces (GtkEntry *entry, const char *preedit, gpointer user_data)
{
  if (preedit != NULL && preedit[0] != '\0')
    gtk_editable_delete_selection (GTK_EDITABLE (entry));
}

void
ln_entry_replaces_selection (GtkEntry *entry)
{
  g_signal_connect (entry, "preedit-changed", G_CALLBACK (on_preedit_replaces), NULL);
}
