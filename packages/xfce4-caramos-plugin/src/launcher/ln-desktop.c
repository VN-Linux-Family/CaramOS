/*
 * CaramOS launcher for the Xfce panel: an app's icon on the desktop ("Add to the desktop" of a right click).
 */

#include <glib/gstdio.h>
#include <libxfce4util/libxfce4util.h>

#include "ln-desktop.h"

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
  /* Xfce asks before it runs a launcher unless it is executable and carries its own checksum. Without the checksum
   * (no gvfs) the icon is there all the same, with that question. */
  g_chmod (icon, 0755);
  if (!trust (to, &untrusted))
    g_info ("launcher: %s: %s", icon, untrusted->message);
  return TRUE;
}
