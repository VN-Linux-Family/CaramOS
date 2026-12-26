/* trim-test: run with the module (GTK_MODULES=caramos-trim). Frees every other block of 96 MiB: 48 MiB in the middle
 * of the heap, between blocks still in use, where glibc keeps it. Then changes the theme as a new look does, and
 * checks that the program gives most of it back within a minute (on a computer that is not busy within 7 s). */
#include <gtk/gtk.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define BLOCKS 1536
#define SIZE (64 * 1024)  /* under the 128 KiB that glibc gives to mmap(): in the heap */

static long
rss_kib (void)
{
  long kib = -1;
  char line[256];
  FILE *f = fopen ("/proc/self/status", "r");
  while (f && fgets (line, sizeof line, f))
    if (strncmp (line, "VmRSS:", 6) == 0)
      kib = strtol (line + 6, NULL, 10);
  if (f)
    fclose (f);
  return kib;
}

static gboolean
wake (gpointer data)
{
  return G_SOURCE_CONTINUE;
}

int
main (int argc, char **argv)
{
  static char *block[BLOCKS];
  long before, freed, after;
  gint64 end;
  int i;

  gtk_init (&argc, &argv);
  for (i = 0; i < BLOCKS; i++)
    {
      block[i] = malloc (SIZE);
      memset (block[i], 1, SIZE);
    }
  before = rss_kib ();
  for (i = 0; i < BLOCKS; i += 2)  /* the odd ones stay, so the freed ones cannot join the top of the heap */
    free (block[i]);
  freed = rss_kib ();
  g_object_set (gtk_settings_get_default (), "gtk-theme-name", "HighContrast", NULL);
  g_timeout_add (100, wake, NULL);
  end = g_get_monotonic_time () + 60 * G_USEC_PER_SEC;
  do
    {
      g_main_context_iteration (NULL, TRUE);
      after = rss_kib ();
    }
  while (freed - after < 36 * 1024 && g_get_monotonic_time () < end);
  printf ("RSS %ld KiB with the blocks, %ld after free(), %ld after the module's trim\n", before, freed, after);
  if (freed - after < 36 * 1024)
    {
      printf ("FAIL: the module gave back %ld KiB of 48 MiB\n", freed - after);
      return 1;
    }
  printf ("PASS\n");
  return block[1] == NULL;
}
