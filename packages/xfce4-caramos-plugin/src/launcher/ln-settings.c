/*
 * CaramOS launcher for the Xfce panel: the settings CaramOS Looks writes (launcher-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See ln-settings.h. Nothing here draws: the window (ln-window.c) and the tests use it.
 */

#include <math.h>
#include <string.h>

#include "ln-settings.h"
#include "ln-window.h"

const char *const ln_settings_names[] = { "view", "columns", "icon-size", "place", "size", "show-recent", "groups",
                                          "opacity", NULL };

void
ln_settings_init (LnSettings *s)
{
  s->style = LN_STYLE_GRID;
  s->columns = LN_SETTINGS_COLUMNS_DEFAULT;
  s->icon_size = -1;
  s->place = LN_PLACE_CORNER;
  s->size = LN_SIZE_NORMAL;
  s->show_recent = TRUE;
  s->groups = LN_GROUPS_FOLDERS;
  s->opacity = LN_SETTINGS_OPACITY_DEFAULT;
}

/* VALUE's word: its index in WORDS, or 0 (the default) for another word, another type or none. */
static int
word (const GValue *value, const char *const *words)
{
  const char *text = value != NULL && G_VALUE_HOLDS_STRING (value) ? g_value_get_string (value) : NULL;

  for (int i = 0; text != NULL && words[i] != NULL; i++)
    if (g_str_equal (text, words[i]))
      return i;
  return 0;
}

/* VALUE as a number (xfconf has int, uint, int64 and uint64 alike), or FALLBACK. */
static gint64
number (const GValue *value, gint64 fallback)
{
  GValue n = G_VALUE_INIT;
  gint64 result = fallback;

  if (value == NULL || G_VALUE_HOLDS_STRING (value) || G_VALUE_HOLDS_BOOLEAN (value)
      || !g_value_type_transformable (G_VALUE_TYPE (value), G_TYPE_INT64))
    return fallback;
  g_value_init (&n, G_TYPE_INT64);
  if (g_value_transform (value, &n))
    result = g_value_get_int64 (&n);
  g_value_unset (&n);
  return result;
}

gboolean
ln_settings_set (LnSettings *s, const char *name, const GValue *value)
{
  static const char *const styles[] = { "grid", "list", NULL };
  static const char *const places[] = { "corner", "center", NULL };
  static const char *const sizes[] = { "normal", "small", "large", NULL };
  static const char *const groups[] = { "folders", "sidebar", "flat", NULL };
  LnSettings before = *s;

  if (g_strcmp0 (name, "view") == 0)
    s->style = word (value, styles);
  else if (g_strcmp0 (name, "columns") == 0)
    {
      gint64 n = number (value, LN_SETTINGS_COLUMNS_DEFAULT);

      s->columns = n >= 1 && n <= 8 ? (guint) n : LN_SETTINGS_COLUMNS_DEFAULT;
    }
  else if (g_strcmp0 (name, "icon-size") == 0)
    {
      gint64 n = number (value, -1);

      s->icon_size = n == 0 || n == 16 || n == 24 || n == 32 || n == 48 || n == 64 ? (int) n : -1;
    }
  else if (g_strcmp0 (name, "place") == 0)
    s->place = word (value, places);
  else if (g_strcmp0 (name, "size") == 0)
    s->size = word (value, sizes);
  else if (g_strcmp0 (name, "show-recent") == 0)
    s->show_recent = value != NULL && G_VALUE_HOLDS_BOOLEAN (value) ? g_value_get_boolean (value) : TRUE;
  else if (g_strcmp0 (name, "groups") == 0)
    s->groups = word (value, groups);
  else if (g_strcmp0 (name, "opacity") == 0)
    {
      gint64 n = number (value, LN_SETTINGS_OPACITY_DEFAULT);

      s->opacity = n >= 60 && n <= 100 ? (guint) n : LN_SETTINGS_OPACITY_DEFAULT;
    }
  else
    return FALSE;
  return !ln_settings_equal (&before, s);
}

int
ln_settings_icon_size (const LnSettings *s)
{
  if (s->icon_size < 0 || (s->icon_size == 0 && s->style != LN_STYLE_LIST))
    return s->style == LN_STYLE_LIST ? 24 : LN_ICON;
  return s->icon_size;
}

gboolean
ln_settings_equal (const LnSettings *a, const LnSettings *b)
{
  return a->style == b->style && a->columns == b->columns && a->icon_size == b->icon_size && a->place == b->place
         && a->size == b->size && !a->show_recent == !b->show_recent && a->groups == b->groups
         && a->opacity == b->opacity;
}

/* ---- sizes ---- */

void
ln_layout_compute (const LnSettings *s, const GdkRectangle *geometry, const GdkRectangle *shelf, gboolean at_top,
                   int button_x, LnLayout *layout)
{
  double scale = s->size == LN_SIZE_SMALL ? 0.85 : s->size == LN_SIZE_LARGE ? 1.2 : 1.0;
  int bar = shelf != NULL ? shelf->height : 48;
  /* The screen less the shelf: where the bubble may go. */
  int free_top = at_top && shelf != NULL ? shelf->y + shelf->height : geometry->y;
  int free_bottom = !at_top ? (shelf != NULL ? shelf->y : geometry->y + geometry->height - bar)
                            : geometry->y + geometry->height;
  int content;

  layout->width = MIN ((int) lround (LN_WIDTH * scale), geometry->width - 2 * LN_GAP);
  layout->height = MIN ((int) lround (LN_HEIGHT * scale), free_bottom - free_top - 2 * LN_GAP);
  if (s->place == LN_PLACE_CENTER)
    {
      layout->x = geometry->x + (geometry->width - layout->width) / 2;
      layout->y = free_top + (free_bottom - free_top - layout->height) / 2;
    }
  else
    {
      int left = geometry->x + LN_GAP, right = geometry->x + geometry->width - LN_GAP - layout->width;

      layout->x = button_x >= 0 ? CLAMP (button_x, left, MAX (left, right)) : left;
      layout->y = at_top ? free_top + LN_GAP : free_bottom - LN_GAP - layout->height;
    }

  layout->columns = (int) s->columns;
  layout->icon = ln_settings_icon_size (s);
  /* The cells follow the setting, not the screen: a bubble cut down to a small screen scrolls, as in 2.1.0. */
  content = (int) lround (LN_WIDTH * scale) - (s->groups == LN_GROUPS_SIDEBAR ? LN_SIDEBAR_WIDTH : 0) - LN_GRID_INSET;
  layout->cell_width = MAX (content / layout->columns, 1);
  if (s->style == LN_STYLE_LIST)
    /* A line: the icon (or a line of text) and 6 px above and below. */
    layout->cell_height = MAX (layout->icon, 20) + 12;
  else
    /* An icon above two lines of its name: 112 for 48 px icons. */
    layout->cell_height = layout->icon + (LN_CELL_H - LN_ICON);
  /* 20 on a 48 px plate, as the launcher of 2.1.0. */
  layout->folder_icon = MAX ((int) lround (layout->icon * (double) LN_FOLDER_ICON / LN_ICON), 4);
}

/* ---- groups ---- */

static void
group_free (gpointer data)
{
  LnFolder *folder = data;

  g_free (folder->id);
  g_free (folder->name);
  g_ptr_array_unref (folder->apps);
  g_free (folder);
}

static LnFolder *
group_new (const char *id, const char *name, GPtrArray *apps)
{
  LnFolder *group = g_new0 (LnFolder, 1);

  group->id = g_strdup (id);
  group->name = g_strdup (name);
  group->apps = g_ptr_array_new ();
  g_ptr_array_extend (group->apps, apps, NULL, NULL);
  return group;
}

GPtrArray *
ln_groups_arrange (LnModel *model, LnGroups groups)
{
  GPtrArray *result = g_ptr_array_new_with_free_func (group_free);

  if (model == NULL)
    return result;
  if (groups == LN_GROUPS_FLAT)
    {
      if (model->apps->len > 0)
        g_ptr_array_add (result, group_new ("all", "", model->apps));
      return result;
    }
  for (guint i = 0; i < model->folders->len; i++)
    {
      LnFolder *folder = model->folders->pdata[i];

      g_ptr_array_add (result, group_new (folder->id, folder->name, folder->apps));
    }
  return result;
}
