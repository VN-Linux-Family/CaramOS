/*
 * CaramOS launcher for the Xfce panel: tests of CaramOS Looks' settings (launcher-1, ln-settings.c): the values, the
 * bubble's and the cells' sizes, the groups.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * No display is needed.
 */

#include <garcon/garcon.h>

#include "ln-window.h"

#ifndef FIXTURES_DIR
#error "the tests Makefile passes -DFIXTURES_DIR"
#endif

static gboolean
set_string (LnSettings *s, const char *name, const char *text)
{
  GValue value = G_VALUE_INIT;
  gboolean changed;

  g_value_init (&value, G_TYPE_STRING);
  g_value_set_string (&value, text);
  changed = ln_settings_set (s, name, &value);
  g_value_unset (&value);
  return changed;
}

static gboolean
set_uint (LnSettings *s, const char *name, guint n)
{
  GValue value = G_VALUE_INIT;
  gboolean changed;

  g_value_init (&value, G_TYPE_UINT);
  g_value_set_uint (&value, n);
  changed = ln_settings_set (s, name, &value);
  g_value_unset (&value);
  return changed;
}

static gboolean
set_int (LnSettings *s, const char *name, int n)
{
  GValue value = G_VALUE_INIT;
  gboolean changed;

  g_value_init (&value, G_TYPE_INT);
  g_value_set_int (&value, n);
  changed = ln_settings_set (s, name, &value);
  g_value_unset (&value);
  return changed;
}

static gboolean
set_bool (LnSettings *s, const char *name, gboolean on)
{
  GValue value = G_VALUE_INIT;
  gboolean changed;

  g_value_init (&value, G_TYPE_BOOLEAN);
  g_value_set_boolean (&value, on);
  changed = ln_settings_set (s, name, &value);
  g_value_unset (&value);
  return changed;
}

/* Every value of the spec; anything else, and a removed property (NULL), is the default. */
static void
test_values (void)
{
  LnSettings s, defaults;

  ln_settings_init (&s);
  ln_settings_init (&defaults);
  g_assert_cmpint (s.style, ==, LN_STYLE_GRID);
  g_assert_cmpuint (s.columns, ==, 0); /* not set */
  g_assert_cmpuint (ln_settings_columns (&s), ==, 5);
  g_assert_cmpint (ln_settings_icon_size (&s), ==, 48);
  g_assert_cmpint (s.place, ==, LN_PLACE_CORNER);
  g_assert_cmpint (s.size, ==, LN_SIZE_NORMAL);
  g_assert_true (s.show_recent);
  g_assert_cmpint (s.groups, ==, LN_GROUPS_FOLDERS);
  g_assert_cmpuint (s.opacity, ==, 100);

  g_assert_true (set_string (&s, "view", "list"));
  g_assert_false (set_string (&s, "view", "list")); /* no change */
  g_assert_cmpint (s.style, ==, LN_STYLE_LIST);
  g_assert_cmpuint (ln_settings_columns (&s), ==, 1); /* a list's own columns (launcher-3) */
  g_assert_cmpint (ln_settings_icon_size (&s), ==, 24); /* a list's own size */
  g_assert_true (set_uint (&s, "icon-size", 0));
  g_assert_cmpint (ln_settings_icon_size (&s), ==, 0); /* no icon, in a list */
  g_assert_true (set_string (&s, "view", "grid"));
  g_assert_cmpint (ln_settings_icon_size (&s), ==, 48); /* a grid always has icons */
  g_assert_true (set_int (&s, "icon-size", 32)); /* xfconf-query -t int as well */
  g_assert_cmpint (ln_settings_icon_size (&s), ==, 32);
  g_assert_true (set_uint (&s, "icon-size", 40));
  g_assert_cmpint (ln_settings_icon_size (&s), ==, 48);

  g_assert_true (set_uint (&s, "columns", 8));
  g_assert_cmpuint (ln_settings_columns (&s), ==, 8);
  g_assert_true (set_uint (&s, "columns", 9));
  g_assert_cmpuint (ln_settings_columns (&s), ==, 5);
  g_assert_true (set_int (&s, "columns", 1));
  g_assert_false (set_int (&s, "columns", 1));
  g_assert_true (set_int (&s, "columns", -3));
  g_assert_cmpuint (ln_settings_columns (&s), ==, 5);
  /* A list: one column when it is not set, as many as it says when it is (launcher-3). */
  g_assert_true (set_string (&s, "view", "list"));
  g_assert_cmpuint (ln_settings_columns (&s), ==, 1);
  g_assert_true (set_uint (&s, "columns", 3));
  g_assert_cmpuint (ln_settings_columns (&s), ==, 3);
  g_assert_true (ln_settings_set (&s, "columns", NULL));
  g_assert_cmpuint (ln_settings_columns (&s), ==, 1);
  g_assert_true (set_string (&s, "view", "grid"));
  g_assert_false (set_string (&s, "columns", "7")); /* a string is not a number */

  g_assert_true (set_string (&s, "place", "center"));
  g_assert_cmpint (s.place, ==, LN_PLACE_CENTER);
  g_assert_true (set_string (&s, "place", "Center"));
  g_assert_cmpint (s.place, ==, LN_PLACE_CORNER);
  g_assert_true (set_string (&s, "size", "small"));
  g_assert_true (set_string (&s, "size", "large"));
  g_assert_cmpint (s.size, ==, LN_SIZE_LARGE);
  g_assert_true (set_string (&s, "size", "huge"));
  g_assert_cmpint (s.size, ==, LN_SIZE_NORMAL);
  g_assert_true (set_bool (&s, "show-recent", FALSE));
  g_assert_true (ln_settings_set (&s, "show-recent", NULL));
  g_assert_true (s.show_recent);
  g_assert_true (set_string (&s, "groups", "sidebar"));
  g_assert_true (set_string (&s, "groups", "flat"));
  g_assert_cmpint (s.groups, ==, LN_GROUPS_FLAT);
  g_assert_true (set_uint (&s, "opacity", 80));
  g_assert_cmpuint (s.opacity, ==, 80);
  g_assert_true (set_uint (&s, "opacity", 59));
  g_assert_cmpuint (s.opacity, ==, 100);
  g_assert_false (set_string (&s, "button-icon", "x")); /* not one of these */

  /* launcher-2. */
  g_assert_cmpint (s.select, ==, LN_SELECT_FILL);
  g_assert_cmpint (s.border, ==, LN_BORDER_HAIRLINE);
  g_assert_cmpstr (s.select_color, ==, "");
  g_assert_cmpstr (s.font, ==, "");
  g_assert_true (set_string (&s, "select", "outline"));
  g_assert_cmpint (s.select, ==, LN_SELECT_OUTLINE);
  g_assert_true (set_string (&s, "select", "dotted"));
  g_assert_cmpint (s.select, ==, LN_SELECT_FILL);
  g_assert_true (set_string (&s, "border", "none"));
  g_assert_cmpint (s.border, ==, LN_BORDER_NONE);
  g_assert_true (set_string (&s, "border", "accent"));
  g_assert_cmpint (s.border, ==, LN_BORDER_ACCENT);
  g_assert_true (set_string (&s, "border", "thick"));
  g_assert_cmpint (s.border, ==, LN_BORDER_HAIRLINE);
  g_assert_true (set_string (&s, "select-color", "#2b6a44"));
  g_assert_cmpstr (s.select_color, ==, "#2b6a44");
  g_assert_true (set_string (&s, "select-color", "#4F9A6C"));
  g_assert_cmpstr (s.select_color, ==, "#4F9A6C");
  g_assert_true (set_string (&s, "select-color", "green"));
  g_assert_cmpstr (s.select_color, ==, "");
  g_assert_true (set_string (&s, "select-color", "#2b6a44"));
  g_assert_true (set_string (&s, "select-color", "#2b6a4")); /* too short: back to "" */
  g_assert_cmpstr (s.select_color, ==, "");
  g_assert_false (set_string (&s, "select-color", "#2b6a4g"));
  g_assert_false (set_uint (&s, "select-color", 3));
  g_assert_true (set_string (&s, "font", "Noto Sans Mono"));
  g_assert_cmpstr (s.font, ==, "Noto Sans Mono");
  g_assert_true (set_string (&s, "font", "Bad\"; } * { color: red"));
  g_assert_cmpstr (s.font, ==, "");
  g_assert_false (set_string (&s, "font", "A{b}"));
  g_assert_false (set_string (&s, "font", "0123456789012345678901234567890123456789012345678901234567890123"));
  g_assert_true (set_string (&s, "font", "JetBrains Mono"));
  g_assert_true (set_string (&s, "font", ""));
  g_assert_cmpstr (s.font, ==, "");

  /* launcher-3. */
  g_assert_false (s.group_icons);
  g_assert_cmpint (s.start_group, ==, LN_START_RECENT);
  g_assert_false (s.power_buttons);
  g_assert_true (set_bool (&s, "group-icons", TRUE));
  g_assert_true (s.group_icons);
  g_assert_true (set_string (&s, "group-icons", "true")); /* not a bool: off */
  g_assert_false (s.group_icons);
  g_assert_true (set_string (&s, "start-group", "all"));
  g_assert_cmpint (s.start_group, ==, LN_START_ALL);
  g_assert_true (set_string (&s, "start-group", "favorites"));
  g_assert_cmpint (s.start_group, ==, LN_START_RECENT);
  g_assert_true (set_bool (&s, "power-buttons", TRUE));
  g_assert_false (set_bool (&s, "power-buttons", TRUE));
  g_assert_true (s.power_buttons);
  g_assert_true (ln_settings_set (&s, "power-buttons", NULL));
  g_assert_false (s.power_buttons);
  set_bool (&s, "group-icons", TRUE);
  set_string (&s, "start-group", "all");
  set_bool (&s, "power-buttons", TRUE);

  /* launcher-4: the Hyprland look's square frame (owner 20/12, as Cinnamon's). */
  g_assert_false (s.square);
  g_assert_cmpstr (s.frame_colors[0], ==, "");
  g_assert_true (set_string (&s, "frame", "square"));
  g_assert_true (s.square);
  g_assert_true (set_string (&s, "frame", "oval"));
  g_assert_false (s.square);
  g_assert_true (set_string (&s, "frame-colors", "#eff1f5,#7287fd,#8c7ae6,#4c4f69,#6c6f85,#d20f39,#e6e9ef"));
  g_assert_cmpstr (s.frame_colors[0], ==, "#eff1f5");
  g_assert_cmpstr (s.frame_colors[6], ==, "#e6e9ef");
  g_assert_true (set_string (&s, "frame-colors", "#eff1f5,#7287fd")); /* not 7: none */
  g_assert_cmpstr (s.frame_colors[0], ==, "");
  g_assert_false (set_string (&s, "frame-colors", "#eff1f5,#7287fd,#8c7ae6,#4c4f69,#6c6f85,#d20f39,red"));
  g_assert_cmpstr (s.frame_colors[0], ==, "");
  set_string (&s, "frame", "square");
  set_string (&s, "frame-colors", "#eff1f5,#7287fd,#8c7ae6,#4c4f69,#6c6f85,#d20f39,#e6e9ef");

  for (int i = 0; ln_settings_names[i] != NULL; i++)
    ln_settings_set (&s, ln_settings_names[i], NULL);
  g_assert_true (ln_settings_equal (&s, &defaults));
}

/* launcher-2's style sheet: nothing at the defaults, a rule for each setting that is not. */
static void
test_css (void)
{
  LnSettings s;
  g_autofree char *none = NULL, *outline = NULL, *accent = NULL, *coloured = NULL, *font = NULL, *border = NULL;

  ln_settings_init (&s);
  none = ln_settings_css (&s);
  g_assert_cmpstr (none, ==, "");
  set_string (&s, "select-color", "#2b6a44"); /* a colour alone changes nothing */
  g_clear_pointer (&none, g_free);
  none = ln_settings_css (&s);
  g_assert_cmpstr (none, ==, "");

  set_string (&s, "select", "outline");
  outline = ln_settings_css (&s);
  g_assert_nonnull (strstr (outline, "button.caramos-ln-tile.selected,"));
  g_assert_nonnull (strstr (outline, "button.caramos-ln-group.selected:hover {"));
  g_assert_nonnull (strstr (outline, "background-color: transparent;"));
  g_assert_nonnull (strstr (outline, "box-shadow: inset 0 0 0 1px #2b6a44;"));
  g_assert_null (strstr (outline, ".caramos-ln {"));

  set_string (&s, "select", "fill");
  set_string (&s, "border", "accent");
  coloured = ln_settings_css (&s);
  g_assert_cmpstr (coloured, ==, ".caramos-ln-window .caramos-ln {\n  border-color: #2b6a44;\n}\n");
  ln_settings_set (&s, "select-color", NULL);
  accent = ln_settings_css (&s);
  g_assert_cmpstr (accent, ==, ".caramos-ln-window .caramos-ln {\n  border-color: @theme_selected_bg_color;\n}\n");
  set_string (&s, "border", "none");
  border = ln_settings_css (&s);
  g_assert_cmpstr (border, ==, ".caramos-ln-window .caramos-ln {\n  border-color: transparent;\n}\n");

  ln_settings_init (&s);
  set_string (&s, "font", "Noto Sans Mono");
  font = ln_settings_css (&s);
  g_assert_cmpstr (font, ==, ".caramos-ln-window,\n.caramos-ln-window * {\n  font-family: \"Noto Sans Mono\";\n}\n");
}

/* launcher-4's square frame: Cinnamon's "Khung bảng: Vuông, viền tím" (caramos-looks start-menu/launcher style.css). */
static void
test_css_square (void)
{
  LnSettings s;
  g_autofree char *square = NULL, *plain = NULL;

  ln_settings_init (&s);
  set_string (&s, "frame-colors", "#eff1f5,#7287fd,#8c7ae6,#4c4f69,#6c6f85,#d20f39,#e6e9ef");
  plain = ln_settings_css (&s);
  g_assert_cmpstr (plain, ==, ""); /* colours alone change nothing */
  set_string (&s, "frame", "square");
  square = ln_settings_css (&s);
  g_assert_nonnull (strstr (square, ".caramos-ln-window .caramos-ln {\n  background-color: #eff1f5;\n"
                                    "  border: 2px solid #7287fd;\n  border-radius: 0;\n  color: #4c4f69;\n}\n"));
  g_assert_nonnull (strstr (square, ".caramos-ln-window .caramos-ln-search {\n  min-height: 48px;\n"
                                    "  border-radius: 0;\n  background-color: transparent;\n"
                                    "  border: 2px solid #8c7ae6;\n}\n"));
  g_assert_nonnull (strstr (square, ".caramos-ln-window .caramos-ln-search-icon {\n  color: #d20f39;\n}\n"));
  g_assert_nonnull (strstr (square, "  color: #6c6f85;\n")); /* hint and titles */
  g_assert_nonnull (strstr (square, "button.caramos-ln-tile:hover,\n.caramos-ln-window button.caramos-ln-group:hover "
                                    "{\n  background-color: #e6e9ef;\n}\n"));
  g_assert_nonnull (strstr (square, "  box-shadow: inset 0 0 0 2px #7287fd;\n"));
  g_assert_nonnull (strstr (square, ".caramos-ln-window .caramos-ln-folder {\n  border-radius: 0;\n}\n"));
  /* The small menu of a right click is of the frame too: it was the CaramOS look's green box there (VM 24/12). */
  g_assert_nonnull (strstr (square, ".caramos-ln-window .caramos-ln-menu-box {\n  background-color: #eff1f5;\n"
                                    "  border: 2px solid #7287fd;\n  border-radius: 0;\n}\n"));
  g_assert_nonnull (strstr (square, ".caramos-ln-window button.caramos-ln-menu-item {\n  border-radius: 0;\n"
                                    "  color: #4c4f69;\n}\n"));
  g_assert_nonnull (strstr (square, ".caramos-ln-window button.caramos-ln-menu-item:hover {\n"
                                    "  background-color: #e6e9ef;\n}\n"));
  ln_settings_set (&s, "frame-colors", NULL); /* square, no colours: the corners only */
  g_clear_pointer (&square, g_free);
  square = ln_settings_css (&s);
  g_assert_null (strstr (square, "#"));
  g_assert_nonnull (strstr (square, "border-radius: 0;"));
}

static void
layout (const char *size, guint columns, int width, int height, LnLayout *out)
{
  LnSettings s;
  GdkRectangle screen = { 0, 0, width, height };
  GdkRectangle shelf = { 0, height - 48, width, 48 };

  ln_settings_init (&s);
  set_string (&s, "size", size);
  set_uint (&s, "columns", columns);
  ln_layout_compute (&s, &screen, &shelf, FALSE, 4, out);
}

/* The bubble and the cells: 624 x 656 and 117 x 112 by default; 0.85 and 1.2 times; never past the screen less the
 * shelf and 8 px around; the cells follow the columns. */
static void
test_sizes (void)
{
  LnLayout l;

  layout ("normal", 5, 1366, 768, &l);
  g_assert_cmpint (l.width, ==, 624);
  g_assert_cmpint (l.height, ==, 656);
  g_assert_cmpint (l.x, ==, 8); /* the Start button at 4: 8 px from the edge, as 2.1.0 */
  g_assert_cmpint (l.y, ==, 768 - 48 - 8 - 656);
  g_assert_cmpint (l.cell_width, ==, LN_CELL_W);
  g_assert_cmpint (l.cell_height, ==, LN_CELL_H);
  g_assert_cmpint (l.icon, ==, LN_ICON);
  g_assert_cmpint (l.folder_icon, ==, LN_FOLDER_ICON);

  layout ("small", 5, 1366, 768, &l);
  g_assert_cmpint (l.width, ==, 530);
  g_assert_cmpint (l.height, ==, 558);
  g_assert_cmpint (l.cell_width, ==, (530 - 36) / 5);

  /* Large on 1366 x 768: 749 wide, as high as the screen allows (768 - 48 - 16). */
  layout ("large", 5, 1366, 768, &l);
  g_assert_cmpint (l.width, ==, 749);
  g_assert_cmpint (l.height, ==, 768 - 48 - 16);
  g_assert_cmpint (l.y, ==, 8);
  layout ("large", 5, 1920, 1080, &l);
  g_assert_cmpint (l.width, ==, 749);
  g_assert_cmpint (l.height, ==, 787);
  g_assert_cmpint (l.y, ==, 1080 - 48 - 8 - 787);

  layout ("normal", 1, 1920, 1080, &l);
  g_assert_cmpint (l.cell_width, ==, 624 - 36);
  layout ("normal", 8, 1920, 1080, &l);
  g_assert_cmpint (l.cell_width, ==, (624 - 36) / 8);
  layout ("small", 8, 1366, 768, &l);
  g_assert_cmpint (l.cell_width, ==, (530 - 36) / 8);
  layout ("large", 1, 1366, 768, &l);
  g_assert_cmpint (l.cell_width, ==, 749 - 36);

  /* The sidebar takes its column from the cells; a list's line is as high as its icon and 12 px. */
  {
    LnSettings s;
    GdkRectangle screen = { 0, 0, 1920, 1080 };

    ln_settings_init (&s);
    set_string (&s, "groups", "sidebar");
    ln_layout_compute (&s, &screen, NULL, FALSE, -1, &l);
    g_assert_cmpint (l.cell_width, ==, (624 - LN_SIDEBAR_WIDTH - 36) / 5);
    set_string (&s, "view", "list");
    set_uint (&s, "icon-size", 32);
    ln_layout_compute (&s, &screen, NULL, FALSE, -1, &l);
    g_assert_cmpint (l.cell_height, ==, 44);
    set_uint (&s, "icon-size", 0);
    ln_layout_compute (&s, &screen, NULL, FALSE, -1, &l);
    g_assert_cmpint (l.icon, ==, 0);
    g_assert_cmpint (l.cell_height, ==, 32);
  }
}

/* Where it opens: by the Start button (kept inside the screen), under a top bar, or in the middle of the screen less
 * the shelf. */
static void
test_place (void)
{
  LnSettings s;
  LnLayout l;
  GdkRectangle screen = { 1366, 0, 1920, 1080 }; /* a second monitor */
  GdkRectangle bottom = { 1366, 1032, 1920, 48 };
  GdkRectangle top = { 1366, 0, 1920, 32 };

  ln_settings_init (&s);
  ln_layout_compute (&s, &screen, &bottom, FALSE, 1366 + 900, &l);
  g_assert_cmpint (l.x, ==, 1366 + 900);
  ln_layout_compute (&s, &screen, &bottom, FALSE, 1366 + 1800, &l);
  g_assert_cmpint (l.x, ==, 1366 + 1920 - 8 - 624);
  ln_layout_compute (&s, &screen, &bottom, FALSE, -1, &l);
  g_assert_cmpint (l.x, ==, 1366 + 8);
  ln_layout_compute (&s, &screen, &top, TRUE, 1366, &l);
  g_assert_cmpint (l.y, ==, 32 + 8);

  set_string (&s, "place", "center");
  ln_layout_compute (&s, &screen, &bottom, FALSE, 1366 + 900, &l);
  g_assert_cmpint (l.x, ==, 1366 + (1920 - 624) / 2);
  g_assert_cmpint (l.y, ==, (1032 - 656) / 2);
  ln_layout_compute (&s, &screen, &top, TRUE, 1366, &l);
  g_assert_cmpint (l.y, ==, 32 + (1080 - 32 - 656) / 2);
}

/* As tall as the home view, between LN_MIN_HEIGHT and what the screen gives; against the shelf, under a top bar or in
 * the middle. */
static void
test_fit (void)
{
  LnSettings s;
  LnLayout l;
  GdkRectangle screen = { 0, 0, 1920, 1080 };
  GdkRectangle bottom = { 0, 1032, 1920, 48 };
  GdkRectangle top = { 0, 0, 1920, 32 };

  ln_settings_init (&s);
  ln_layout_compute (&s, &screen, &bottom, FALSE, -1, &l);
  ln_layout_fit (&s, FALSE, 540, &l);
  g_assert_cmpint (l.height, ==, 540);
  g_assert_cmpint (l.y + l.height, ==, 1032 - 8);
  ln_layout_fit (&s, FALSE, 100, &l);
  g_assert_cmpint (l.height, ==, LN_MIN_HEIGHT);
  g_assert_cmpint (l.y + l.height, ==, 1032 - 8);
  ln_layout_compute (&s, &screen, &bottom, FALSE, -1, &l);
  ln_layout_fit (&s, FALSE, 3000, &l);
  g_assert_cmpint (l.height, ==, 656);
  ln_layout_compute (&s, &screen, &top, TRUE, -1, &l);
  ln_layout_fit (&s, TRUE, 540, &l);
  g_assert_cmpint (l.y, ==, 32 + 8);
  set_string (&s, "place", "center");
  ln_layout_compute (&s, &screen, &bottom, FALSE, -1, &l);
  ln_layout_fit (&s, FALSE, 540, &l);
  g_assert_cmpint (l.y, ==, (1032 - 540) / 2);
}

/* folders and sidebar: the menu's folders, CaramOS's first; flat: one group of every app by name. */
static void
test_groups (void)
{
  g_autofree char *path = g_build_filename (FIXTURES_DIR, "launcher", "test.menu", NULL);
  g_autoptr (GError) error = NULL;
  g_autoptr (LnModel) model = ln_model_load (path, &error);
  const char *order[] = { "caramos", "xfce-settings", "xfce-accessories", "xfce-office" };

  g_assert_no_error (error);
  for (LnGroups mode = LN_GROUPS_FOLDERS; mode <= LN_GROUPS_SIDEBAR; mode++)
    {
      g_autoptr (GPtrArray) groups = ln_groups_arrange (model, mode);

      g_assert_cmpuint (groups->len, ==, G_N_ELEMENTS (order));
      for (guint i = 0; i < groups->len; i++)
        {
          LnFolder *group = groups->pdata[i], *folder = model->folders->pdata[i];

          g_assert_cmpstr (group->id, ==, order[i]);
          g_assert_cmpstr (group->name, ==, folder->name);
          g_assert_cmpuint (group->apps->len, ==, folder->apps->len);
          for (guint j = 0; j < group->apps->len; j++)
            g_assert_true (group->apps->pdata[j] == folder->apps->pdata[j]);
        }
    }
  {
    g_autoptr (GPtrArray) groups = ln_groups_arrange (model, LN_GROUPS_FLAT);
    LnFolder *all;

    g_assert_cmpuint (groups->len, ==, 1);
    all = groups->pdata[0];
    g_assert_cmpstr (all->id, ==, "all");
    g_assert_cmpuint (all->apps->len, ==, model->apps->len);
    for (guint j = 1; j < all->apps->len; j++)
      g_assert_cmpstr (((LnApp *) all->apps->pdata[j - 1])->sort_key, <=, ((LnApp *) all->apps->pdata[j])->sort_key);
  }
  {
    g_autoptr (GPtrArray) none = ln_groups_arrange (NULL, LN_GROUPS_FLAT);

    g_assert_cmpuint (none->len, ==, 0);
  }
}

int
main (int argc, char **argv)
{
  g_autofree char *state = g_dir_make_tmp ("ln-test-XXXXXX", NULL);

  g_setenv ("XDG_STATE_HOME", state, TRUE);
  g_setenv ("XDG_CONFIG_HOME", state, TRUE);
  g_setenv ("XDG_DATA_HOME", state, TRUE);
  g_setenv ("XDG_DATA_DIRS", FIXTURES_DIR "/launcher/share", TRUE);
  g_setenv ("XDG_CONFIG_DIRS", FIXTURES_DIR "/launcher", TRUE);
  g_setenv ("LANGUAGE", "C", TRUE);
  garcon_set_environment ("XFCE");
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/launcher-settings/values", test_values);
  g_test_add_func ("/launcher-settings/css", test_css);
  g_test_add_func ("/launcher-settings/css-square", test_css_square);
  g_test_add_func ("/launcher-settings/sizes", test_sizes);
  g_test_add_func ("/launcher-settings/place", test_place);
  g_test_add_func ("/launcher-settings/fit", test_fit);
  g_test_add_func ("/launcher-settings/groups", test_groups);
  return g_test_run ();
}
