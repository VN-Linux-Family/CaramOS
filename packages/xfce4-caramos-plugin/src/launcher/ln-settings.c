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
#include "ln-zoom.h"

const char *const ln_settings_names[] = { "view", "columns", "icon-size", "place", "size", "show-recent", "groups",
                                          "opacity", "select", "border", "select-color", "font", "layout",
                                          "pad-columns", "pad-rows", "pad-background", "group-icons",
                                          "start-group", "power-buttons", "frame", "frame-colors", "pin-rows",
                                          "recommended", "pins", NULL };

void
ln_settings_init (LnSettings *s)
{
  s->style = LN_STYLE_GRID;
  s->columns = 0;
  s->icon_size = -1;
  s->place = LN_PLACE_CORNER;
  s->size = LN_SIZE_NORMAL;
  s->show_recent = TRUE;
  s->groups = LN_GROUPS_FOLDERS;
  s->opacity = LN_SETTINGS_OPACITY_DEFAULT;
  s->select = LN_SELECT_FILL;
  s->border = LN_BORDER_HAIRLINE;
  s->select_color[0] = '\0';
  s->font[0] = '\0';
  s->mode = LN_MODE_PANEL;
  s->pad_columns = LN_SETTINGS_PAD_COLUMNS_DEFAULT;
  s->pad_rows = LN_SETTINGS_PAD_ROWS_DEFAULT;
  s->pad_background[0] = '\0';
  s->group_icons = FALSE;
  s->start_group = LN_START_RECENT;
  s->power_buttons = FALSE;
  s->square = FALSE;
  memset (s->frame_colors, 0, sizeof s->frame_colors);
  s->pin_rows = LN_SETTINGS_PIN_ROWS_DEFAULT;
  s->recommended = LN_SETTINGS_RECOMMENDED_DEFAULT;
  memset (s->pins, 0, sizeof s->pins);
}

/* "#rrggbb" (either case), as CaramOS Looks writes it. */
static gboolean
is_colour (const char *text)
{
  if (text == NULL || strlen (text) != 7 || text[0] != '#')
    return FALSE;
  for (int i = 1; i < 7; i++)
    if (!g_ascii_isxdigit (text[i]))
      return FALSE;
  return TRUE;
}

/* A family name that goes into a CSS string as it is: printable, no quote, backslash or braces, and short. */
static gboolean
is_font (const char *text)
{
  if (text == NULL || text[0] == '\0' || strlen (text) >= LN_SETTINGS_FONT_MAX || !g_utf8_validate (text, -1, NULL))
    return FALSE;
  for (const char *c = text; *c != '\0'; c++)
    if ((guchar) *c < 0x20 || *c == 0x7f || strchr ("\"\\{};", *c) != NULL)
      return FALSE;
  return TRUE;
}

/* An absolute path, short enough, with no control character. */
static gboolean
is_path (const char *text)
{
  if (text == NULL || text[0] != '/' || strlen (text) >= LN_SETTINGS_PATH_MAX || !g_utf8_validate (text, -1, NULL))
    return FALSE;
  for (const char *c = text; *c != '\0'; c++)
    if ((guchar) *c < 0x20 || *c == 0x7f)
      return FALSE;
  return TRUE;
}

/* Desktop ids, comma separated, alternatives split by '|' (pins, launcher-5): letters, digits and "._-,|" only, short
 * enough. */
static gboolean
is_pins (const char *text)
{
  if (text == NULL || text[0] == '\0' || strlen (text) >= LN_SETTINGS_PATH_MAX)
    return FALSE;
  for (const char *c = text; *c != '\0'; c++)
    if (!g_ascii_isalnum (*c) && strchr ("._-,|", *c) == NULL)
      return FALSE;
  return TRUE;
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
  static const char *const selects[] = { "fill", "outline", NULL };
  static const char *const borders[] = { "hairline", "none", "accent", NULL };
  static const char *const modes[] = { "panel", "launchpad", "win11", NULL };
  static const char *const starts[] = { "recent", "all", NULL };
  LnSettings before = *s;

  if (g_strcmp0 (name, "view") == 0)
    s->style = word (value, styles);
  else if (g_strcmp0 (name, "columns") == 0)
    {
      gint64 n = number (value, 0);

      s->columns = n >= 1 && n <= 8 ? (guint) n : 0;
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
  else if (g_strcmp0 (name, "select") == 0)
    s->select = word (value, selects);
  else if (g_strcmp0 (name, "border") == 0)
    s->border = word (value, borders);
  else if (g_strcmp0 (name, "select-color") == 0)
    {
      const char *text = value != NULL && G_VALUE_HOLDS_STRING (value) ? g_value_get_string (value) : NULL;

      g_strlcpy (s->select_color, is_colour (text) ? text : "", sizeof s->select_color);
    }
  else if (g_strcmp0 (name, "font") == 0)
    {
      const char *text = value != NULL && G_VALUE_HOLDS_STRING (value) ? g_value_get_string (value) : NULL;

      g_strlcpy (s->font, is_font (text) ? text : "", sizeof s->font);
    }
  else if (g_strcmp0 (name, "layout") == 0)
    s->mode = word (value, modes);
  else if (g_strcmp0 (name, "pad-columns") == 0)
    {
      gint64 n = number (value, LN_SETTINGS_PAD_COLUMNS_DEFAULT);

      s->pad_columns = n >= 5 && n <= 9 ? (guint) n : LN_SETTINGS_PAD_COLUMNS_DEFAULT;
    }
  else if (g_strcmp0 (name, "pad-rows") == 0)
    {
      gint64 n = number (value, LN_SETTINGS_PAD_ROWS_DEFAULT);

      s->pad_rows = n >= 3 && n <= 6 ? (guint) n : LN_SETTINGS_PAD_ROWS_DEFAULT;
    }
  else if (g_strcmp0 (name, "pad-background") == 0)
    {
      const char *text = value != NULL && G_VALUE_HOLDS_STRING (value) ? g_value_get_string (value) : NULL;

      g_strlcpy (s->pad_background, is_path (text) ? text : "", sizeof s->pad_background);
    }
  else if (g_strcmp0 (name, "group-icons") == 0)
    s->group_icons = value != NULL && G_VALUE_HOLDS_BOOLEAN (value) && g_value_get_boolean (value);
  else if (g_strcmp0 (name, "start-group") == 0)
    s->start_group = word (value, starts);
  else if (g_strcmp0 (name, "power-buttons") == 0)
    s->power_buttons = value != NULL && G_VALUE_HOLDS_BOOLEAN (value) && g_value_get_boolean (value);
  else if (g_strcmp0 (name, "frame") == 0)
    s->square = value != NULL && G_VALUE_HOLDS_STRING (value) && g_strcmp0 (g_value_get_string (value), "square") == 0;
  else if (g_strcmp0 (name, "frame-colors") == 0)
    {
      const char *text = value != NULL && G_VALUE_HOLDS_STRING (value) ? g_value_get_string (value) : NULL;
      g_auto (GStrv) parts = text != NULL ? g_strsplit (text, ",", -1) : NULL;
      gboolean good = parts != NULL && g_strv_length (parts) == 7;

      for (int i = 0; good && i < 7; i++)
        good = is_colour (parts[i]);
      memset (s->frame_colors, 0, sizeof s->frame_colors); /* whole: ln_settings_equal compares the bytes */
      for (int i = 0; good && i < 7; i++)
        g_strlcpy (s->frame_colors[i], parts[i], sizeof s->frame_colors[i]);
    }
  else if (g_strcmp0 (name, "pin-rows") == 0)
    {
      gint64 n = number (value, LN_SETTINGS_PIN_ROWS_DEFAULT);

      s->pin_rows = n >= 1 && n <= 3 ? (guint) n : LN_SETTINGS_PIN_ROWS_DEFAULT;
    }
  else if (g_strcmp0 (name, "recommended") == 0)
    {
      gint64 n = number (value, LN_SETTINGS_RECOMMENDED_DEFAULT);

      s->recommended = n == 0 || n == 2 || n == 4 || n == 6 ? (guint) n : LN_SETTINGS_RECOMMENDED_DEFAULT;
    }
  else if (g_strcmp0 (name, "pins") == 0)
    {
      const char *text = value != NULL && G_VALUE_HOLDS_STRING (value) ? g_value_get_string (value) : NULL;

      memset (s->pins, 0, sizeof s->pins); /* whole: ln_settings_equal compares the bytes */
      if (is_pins (text))
        g_strlcpy (s->pins, text, sizeof s->pins);
    }
  else
    return FALSE;
  return !ln_settings_equal (&before, s);
}

guint
ln_settings_columns (const LnSettings *s)
{
  if (s->columns != 0)
    return s->columns;
  return s->style == LN_STYLE_LIST ? LN_SETTINGS_LIST_COLUMNS_DEFAULT : LN_SETTINGS_COLUMNS_DEFAULT;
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
         && a->opacity == b->opacity && a->select == b->select && a->border == b->border
         && strcmp (a->select_color, b->select_color) == 0 && strcmp (a->font, b->font) == 0 && a->mode == b->mode
         && a->pad_columns == b->pad_columns && a->pad_rows == b->pad_rows
         && strcmp (a->pad_background, b->pad_background) == 0 && !a->group_icons == !b->group_icons
         && a->start_group == b->start_group && !a->power_buttons == !b->power_buttons && !a->square == !b->square
         && memcmp (a->frame_colors, b->frame_colors, sizeof a->frame_colors) == 0 && a->pin_rows == b->pin_rows
         && a->recommended == b->recommended && memcmp (a->pins, b->pins, sizeof a->pins) == 0;
}

/* frame = square (launcher-4): the Hyprland look's panel, as caramos-looks draws it on Cinnamon (start-menu/launcher
 * style.css, frame == 'square'): square corners everywhere, a 2 px line round the bubble and the search box, the
 * chosen tile outlined 2 px. With frame-colors, Catppuccin's ground, lines and words; without, the corners only. */
static void
square_css (const LnSettings *s, GString *css)
{
  const char *bg = s->frame_colors[0], *line = s->frame_colors[1], *search = s->frame_colors[2];
  const char *text = s->frame_colors[3], *sub = s->frame_colors[4], *icon = s->frame_colors[5];
  const char *hover = s->frame_colors[6];

  g_string_append (css, ".caramos-ln-window .caramos-ln,\n"
                        ".caramos-ln-window .caramos-ln-search,\n"
                        ".caramos-ln-window button.caramos-ln-tile,\n"
                        ".caramos-ln-window button.caramos-ln-group,\n"
                        ".caramos-ln-window button.caramos-ln-back,\n"
                        ".caramos-ln-window button.caramos-ln-power-button,\n"
                        ".caramos-ln-window .caramos-ln-folder {\n  border-radius: 0;\n}\n");
  if (bg[0] == '\0')
    return;
  g_string_append_printf (css, ".caramos-ln-window .caramos-ln {\n  background-color: %s;\n"
                               "  border: 2px solid %s;\n  border-radius: 0;\n  color: %s;\n}\n", bg, line, text);
  g_string_append (css, ".caramos-ln-window .caramos-ln-top {\n  min-height: 72px;\n  padding: 0 20px;\n}\n");
  g_string_append_printf (css, ".caramos-ln-window .caramos-ln-search {\n  min-height: 48px;\n"
                               "  border-radius: 0;\n  background-color: transparent;\n"
                               "  border: 2px solid %s;\n}\n", search);
  g_string_append_printf (css, ".caramos-ln-window .caramos-ln-search-icon {\n  color: %s;\n}\n", icon);
  g_string_append_printf (css, ".caramos-ln-window entry.caramos-ln-entry {\n  caret-color: %s;\n}\n", text);
  g_string_append_printf (css, ".caramos-ln-window .caramos-ln-hint,\n.caramos-ln-window .caramos-ln-title {\n"
                               "  color: %s;\n}\n", sub);
  g_string_append_printf (css, ".caramos-ln-window .caramos-ln-line {\n  background-color: %s;\n}\n", search);
  g_string_append (css, ".caramos-ln-window .caramos-ln-top-line {\n  background-color: transparent;\n}\n");
  g_string_append_printf (css, ".caramos-ln-window .caramos-ln-menu-box {\n  background-color: %s;\n"
                               "  border: 2px solid %s;\n  border-radius: 0;\n}\n", bg, line);
  g_string_append_printf (css, ".caramos-ln-window button.caramos-ln-menu-item {\n  border-radius: 0;\n"
                               "  color: %s;\n}\n", text);
  g_string_append_printf (css, ".caramos-ln-window button.caramos-ln-menu-item:hover {\n  background-color: %s;\n}\n",
                          hover);
  g_string_append (css, ".caramos-ln-window .caramos-ln-body {\n  padding: 12px 12px 20px 12px;\n}\n");
  g_string_append_printf (css, ".caramos-ln-window button.caramos-ln-tile:hover,\n"
                               ".caramos-ln-window button.caramos-ln-group:hover {\n  background-color: %s;\n}\n",
                          hover);
  g_string_append_printf (css, ".caramos-ln-window button.caramos-ln-tile.selected,\n"
                               ".caramos-ln-window button.caramos-ln-tile.selected:hover,\n"
                               ".caramos-ln-window button.caramos-ln-group.selected,\n"
                               ".caramos-ln-window button.caramos-ln-group.selected:hover {\n"
                               "  background-color: transparent;\n  box-shadow: inset 0 0 0 2px %s;\n}\n", line);
}

char *
ln_settings_css (const LnSettings *s)
{
  GString *css = g_string_new ("");
  /* The theme's selection colour is its accent: Mint-Y and Cinnamon-Delight define it, and so does GTK's own. */
  const char *colour = s->select_color[0] != '\0' ? s->select_color : "@theme_selected_bg_color";

  /* The tiles (a grid's or a list's lines) and the sidebar's groups: launcher.css tints the chosen one. A line drawn
   * inside (an inset shadow), not a border: the tile keeps its size. */
  if (s->select == LN_SELECT_OUTLINE)
    g_string_append_printf (css,
                            ".caramos-ln-window button.caramos-ln-tile.selected,\n"
                            ".caramos-ln-window button.caramos-ln-tile.selected:hover,\n"
                            ".caramos-ln-window button.caramos-ln-group.selected,\n"
                            ".caramos-ln-window button.caramos-ln-group.selected:hover {\n"
                            "  background-color: transparent;\n"
                            "  box-shadow: inset 0 0 0 1px %s;\n"
                            "}\n",
                            colour);
  /* The bubble's line: launcher.css draws it 1 px, faint. */
  if (s->border != LN_BORDER_HAIRLINE)
    g_string_append_printf (css, ".caramos-ln-window .caramos-ln {\n  border-color: %s;\n}\n",
                            s->border == LN_BORDER_NONE ? "transparent" : colour);
  if (s->font[0] != '\0')
    g_string_append_printf (css, ".caramos-ln-window,\n.caramos-ln-window * {\n  font-family: \"%s\";\n}\n", s->font);
  if (s->square)
    square_css (s, css);
  return g_string_free (css, FALSE);
}

/* ---- sizes ---- */

/* The cells for LAYOUT's icons and columns. */
static void
cells (const LnSettings *s, LnLayout *layout)
{
  layout->cell_width = MAX (layout->content / layout->columns, 1);
  if (s->style == LN_STYLE_LIST)
    /* A line: the icon (or a line of text) and 6 px above and below. */
    layout->cell_height = MAX (layout->icon, 20) + 12;
  else
    /* An icon above two lines of its name: 112 for 48 px icons. */
    layout->cell_height = layout->icon + (LN_CELL_H - LN_ICON);
  /* 20 on a 48 px plate, as the launcher of 2.1.0. */
  layout->folder_icon = MAX ((int) lround (layout->icon * (double) LN_FOLDER_ICON / LN_ICON), 4);
}

void
ln_layout_zoom (const LnSettings *s, int level, LnLayout *layout)
{
  gboolean list = s->style == LN_STYLE_LIST;
  int usual = layout->icon;

  layout->icon = ln_zoom_size (usual, level, list ? &ln_zoom_list : &ln_zoom_grid);
  if (!list)
    layout->columns = ln_zoom_cells (layout->content, layout->columns, usual, layout->icon, 44, 88);
  cells (s, layout);
}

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

  layout->columns = (int) ln_settings_columns (s);
  layout->icon = ln_settings_icon_size (s);
  /* The cells follow the setting, not the screen: a bubble cut down to a small screen scrolls, as in 2.1.0. */
  layout->content = (int) lround (LN_WIDTH * scale)
                    - (s->groups == LN_GROUPS_SIDEBAR ? LN_SIDEBAR_WIDTH : 0) - LN_GRID_INSET;
  cells (s, layout);
}

void
ln_layout_fit (const LnSettings *s, gboolean at_top, int natural, LnLayout *layout)
{
  int height = MIN (MAX (natural, LN_MIN_HEIGHT), layout->height);
  int less = layout->height - height;

  layout->height = height;
  if (s->place == LN_PLACE_CENTER)
    layout->y += less / 2;
  else if (!at_top)
    layout->y += less;
}

/* ---- groups ---- */

static void
group_free (gpointer data)
{
  LnFolder *folder = data;

  g_free (folder->id);
  g_free (folder->name);
  g_free (folder->icon);
  g_ptr_array_unref (folder->apps);
  g_free (folder);
}

static LnFolder *
group_new (const char *id, const char *name, const char *icon, GPtrArray *apps)
{
  LnFolder *group = g_new0 (LnFolder, 1);

  group->id = g_strdup (id);
  group->name = g_strdup (name);
  group->icon = g_strdup (icon);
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
        g_ptr_array_add (result, group_new ("all", "", NULL, model->apps));
      return result;
    }
  for (guint i = 0; i < model->folders->len; i++)
    {
      LnFolder *folder = model->folders->pdata[i];

      g_ptr_array_add (result, group_new (folder->id, folder->name, folder->icon, folder->apps));
    }
  return result;
}

GPtrArray *
ln_groups_pinned (LnModel *model, const char *const *ids)
{
  GPtrArray *result = g_ptr_array_new_with_free_func (group_free);
  g_autoptr (GPtrArray) apps = g_ptr_array_new ();

  for (guint i = 0; model != NULL && ids != NULL && ids[i] != NULL; i++)
    {
      LnApp *app = ln_model_lookup (model, ids[i]);

      if (app != NULL)
        g_ptr_array_add (apps, app);
    }
  if (apps->len > 0)
    g_ptr_array_add (result, group_new ("pinned", "", NULL, apps));
  return result;
}

static char *
pins_path (void)
{
  return g_build_filename (g_get_user_config_dir (), "caramos", "menu-pins", NULL);
}

/* An app's id as launcher.js takes it: letters, digits and "_.@+-", ending in .desktop. */
static gboolean
is_app_id (const char *id)
{
  if (!g_str_has_suffix (id, ".desktop") || strlen (id) == strlen (".desktop"))
    return FALSE;
  for (const char *c = id; *c != '\0'; c++)
    if (!g_ascii_isalnum (*c) && strchr ("_.@+-", *c) == NULL)
      return FALSE;
  return TRUE;
}

char **
ln_pins_read (void)
{
  g_autofree char *path = pins_path ();
  g_autofree char *text = NULL;
  g_auto (GStrv) lines = NULL;
  GPtrArray *ids;

  if (!g_file_get_contents (path, &text, NULL, NULL))
    return NULL;
  ids = g_ptr_array_new ();
  lines = g_strsplit (text, "\n", -1);
  for (guint i = 0; lines[i] != NULL; i++)
    {
      const char *id = g_strstrip (lines[i]);

      if (is_app_id (id) && !g_ptr_array_find_with_equal_func (ids, id, g_str_equal, NULL))
        g_ptr_array_add (ids, g_strdup (id));
    }
  g_ptr_array_add (ids, NULL);
  return (char **) g_ptr_array_free (ids, FALSE);
}

char **
ln_pins_toggle (const char *const *ids, const char *id)
{
  GPtrArray *out = g_ptr_array_new ();
  gboolean there = FALSE;

  for (guint i = 0; ids != NULL && ids[i] != NULL; i++)
    {
      if (g_str_equal (ids[i], id))
        there = TRUE;
      else
        g_ptr_array_add (out, g_strdup (ids[i]));
    }
  if (!there)
    g_ptr_array_add (out, g_strdup (id));
  g_ptr_array_add (out, NULL);
  return (char **) g_ptr_array_free (out, FALSE);
}

gboolean
ln_pins_write (const char *const *ids, GError **error)
{
  g_autofree char *path = pins_path ();
  g_autofree char *folder = g_path_get_dirname (path);
  g_autoptr (GString) text = g_string_new (NULL);

  for (guint i = 0; ids[i] != NULL; i++)
    g_string_append_printf (text, "%s\n", ids[i]);
  g_mkdir_with_parents (folder, 0755);
  return g_file_set_contents (path, text->str, (gssize) text->len, error);
}
