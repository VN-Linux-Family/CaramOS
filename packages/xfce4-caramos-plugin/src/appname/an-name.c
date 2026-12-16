/*
 * CaramOS app name for the Xfce panel: which name a window's app has (appname-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See an-name.h. The .desktop files are read once into two tables (by StartupWMClass, by file name), not at each
 * change of window: switching windows only looks a name up.
 */

#include <gio/gdesktopappinfo.h>
#include <string.h>

#include "an-i18n.h"
#include "an-name.h"
#include "ln-names.h"

struct _AnIndex
{
  GHashTable *by_class; /* folded StartupWMClass -> name */
  GHashTable *by_file;  /* folded file name without .desktop, and its last dotted part -> name */
  GHashTable *by_exec;  /* folded name of the program (gnome-calculator for org.gnome.Calculator.desktop) -> name */
};

/* The name the menus show: the launcher's Vietnamese name when the file has none (ln-names.c: Calculator is
 * "Máy tính"), else the app's own. */
static const char *
menu_name (GDesktopAppInfo *info, const char *id)
{
  const LnName *entry = ln_names_for (id, g_desktop_app_info_get_filename (info));

  return entry != NULL && entry->name != NULL ? entry->name : g_app_info_get_name (G_APP_INFO (info));
}

static char *
fold (const char *text)
{
  return g_utf8_casefold (text, -1);
}

/* KEY -> NAME, unless a shown app has KEY already (a hidden one gives way). */
static void
put (GHashTable *table, GHashTable *shown_keys, const char *key, const char *name, gboolean shown)
{
  char *folded = fold (key);

  if (g_hash_table_contains (table, folded) && (!shown || g_hash_table_contains (shown_keys, folded)))
    {
      g_free (folded);
      return;
    }
  if (shown)
    g_hash_table_add (shown_keys, g_strdup (folded));
  g_hash_table_replace (table, folded, g_strdup (name));
}

AnIndex *
an_index_new (void)
{
  AnIndex *index = g_new0 (AnIndex, 1);
  GList *apps = g_app_info_get_all ();
  g_autoptr (GHashTable) shown_class = g_hash_table_new_full (g_str_hash, g_str_equal, g_free, NULL);
  g_autoptr (GHashTable) shown_file = g_hash_table_new_full (g_str_hash, g_str_equal, g_free, NULL);
  g_autoptr (GHashTable) shown_exec = g_hash_table_new_full (g_str_hash, g_str_equal, g_free, NULL);

  index->by_class = g_hash_table_new_full (g_str_hash, g_str_equal, g_free, g_free);
  index->by_file = g_hash_table_new_full (g_str_hash, g_str_equal, g_free, g_free);
  index->by_exec = g_hash_table_new_full (g_str_hash, g_str_equal, g_free, g_free);
  for (GList *l = apps; l != NULL; l = l->next)
    {
      GDesktopAppInfo *info = G_IS_DESKTOP_APP_INFO (l->data) ? l->data : NULL;
      const char *id = info != NULL ? g_app_info_get_id (G_APP_INFO (info)) : NULL;
      const char *name = info != NULL && id != NULL ? menu_name (info, id) : NULL;
      const char *executable = info != NULL ? g_app_info_get_executable (G_APP_INFO (info)) : NULL;
      const char *wm_class;
      gboolean shown;

      if (id == NULL || name == NULL || name[0] == '\0')
        continue;
      shown = g_app_info_should_show (G_APP_INFO (info));
      wm_class = g_desktop_app_info_get_startup_wm_class (info);
      if (wm_class != NULL && wm_class[0] != '\0')
        put (index->by_class, shown_class, wm_class, name, shown);
      {
        g_autofree char *base = g_str_has_suffix (id, ".desktop") ? g_strndup (id, strlen (id) - 8) : g_strdup (id);
        const char *last = strrchr (base, '.');

        put (index->by_file, shown_file, base, name, shown);
        /* org.xfce.mousepad: mousepad too, after the whole name (put keeps the first shown). */
        if (last != NULL && last[1] != '\0')
          put (index->by_file, shown_file, last + 1, name, shown);
      }
      /* Not "env", "sh", "flatpak"...: the program of those is further on. */
      if (executable != NULL && executable[0] != '\0')
        {
          g_autofree char *program = g_path_get_basename (executable);

          if (!g_str_equal (program, "env") && !g_str_equal (program, "sh") && !g_str_equal (program, "bash")
              && !g_str_equal (program, "flatpak") && !g_str_equal (program, "snap"))
            put (index->by_exec, shown_exec, program, name, shown);
        }
    }
  g_list_free_full (apps, g_object_unref);
  return index;
}

void
an_index_free (AnIndex *index)
{
  if (index == NULL)
    return;
  g_hash_table_unref (index->by_class);
  g_hash_table_unref (index->by_file);
  g_hash_table_unref (index->by_exec);
  g_free (index);
}

static const char *
lookup (GHashTable *table, const char *key)
{
  g_autofree char *folded = NULL;

  if (key == NULL || key[0] == '\0')
    return NULL;
  folded = fold (key);
  return g_hash_table_lookup (table, folded);
}

char *
an_index_name (AnIndex *index, const char *res_class, const char *res_name, const char *fallback)
{
  const char *name = NULL;

  if (index != NULL)
    {
      name = lookup (index->by_class, res_class);
      if (name == NULL)
        name = lookup (index->by_class, res_name);
      if (name == NULL)
        name = lookup (index->by_file, res_class);
      if (name == NULL)
        name = lookup (index->by_file, res_name);
      if (name == NULL)
        name = lookup (index->by_exec, res_name);
      if (name == NULL)
        name = lookup (index->by_exec, res_class);
    }
  if (name == NULL && fallback != NULL && fallback[0] != '\0')
    name = fallback;
  if (name == NULL && res_class != NULL && res_class[0] != '\0')
    name = res_class;
  return g_strdup (name);
}

char *
an_text (AnIndex *index, gboolean desktop, const char *res_class, const char *res_name, const char *fallback)
{
  char *name = desktop ? NULL : an_index_name (index, res_class, res_name, fallback);

  return name != NULL ? name : g_strdup (_("Desktop"));
}
