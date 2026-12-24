/* caramos-trim: a GTK 3 module that gives back to the system the memory a program freed after a look change.
 *
 * Changing the look (theme, icons, cursor, font) makes every running GTK program parse a new theme and load new
 * icons; the old ones are freed, but glibc keeps the freed pages in the program's heap (it gives back only the top of
 * the heap). After a dozen looks an Xfce session held about 80 MiB of such pages (VM, 21/12: xfdesktop 24 MiB,
 * fcitx5 7, xdg-desktop-portal 9, nm-applet 6...). malloc_trim(0) gives them back.
 *
 * This module calls it once, 5 s after the last change of those GTK settings, and once 30 s after the program
 * starts (what it built while starting and no longer needs). Nothing runs otherwise.
 */
#include <gtk/gtk.h>
#include <malloc.h>

static guint timer;

static gboolean
trim (gpointer data)
{
  timer = 0;
  malloc_trim (0);
  return G_SOURCE_REMOVE;
}

static void
later (guint seconds)
{
  if (timer)
    g_source_remove (timer);
  timer = g_timeout_add_seconds (seconds, trim, NULL);
}

static void
changed (GObject *settings, GParamSpec *pspec, gpointer data)
{
  later (5);
}

G_MODULE_EXPORT void
gtk_module_init (gint *argc, gchar ***argv)
{
  static const gchar *const props[] = { "gtk-theme-name", "gtk-icon-theme-name", "gtk-cursor-theme-name",
                                        "gtk-font-name", "gtk-application-prefer-dark-theme" };
  GtkSettings *settings = gtk_settings_get_default ();
  guint i;

  if (settings == NULL)
    return;
  for (i = 0; i < G_N_ELEMENTS (props); i++)
    {
      gchar *signal = g_strconcat ("notify::", props[i], NULL);
      g_signal_connect (settings, signal, G_CALLBACK (changed), NULL);
      g_free (signal);
    }
  later (30);
}
