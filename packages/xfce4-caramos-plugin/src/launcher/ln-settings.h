/*
 * CaramOS launcher for the Xfce panel: the settings CaramOS Looks writes (launcher-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef LN_SETTINGS_H
#define LN_SETTINGS_H

#include <gdk/gdk.h>

#include "ln-model.h"

G_BEGIN_DECLS

/* xfconf properties under the plugin's base (/plugins/plugin-N of xfce4-panel), caramos-looks
 * docs/xfce-plugin-spec-launcher.md (launcher-1) and docs/building-blocks-gap.md section 7 (launcher-2). A missing
 * property, or a value out of its range, is the default: the launcher of 2.4.0. */
typedef enum
{
  LN_STYLE_GRID, /* view = grid: icons above their names */
  LN_STYLE_LIST, /* view = list: a line an app, the icon before the name */
} LnStyle;

typedef enum
{
  LN_PLACE_CORNER, /* place = corner: by the Start button, 8 px from the screen's edge and from the shelf */
  LN_PLACE_CENTER, /* place = center: in the middle of the screen */
} LnPlace;

typedef enum
{
  LN_SIZE_NORMAL, /* 624 x 656 */
  LN_SIZE_SMALL,  /* 0.85 times */
  LN_SIZE_LARGE,  /* 1.2 times */
} LnSize;

typedef enum
{
  LN_GROUPS_FOLDERS, /* groups = folders: a folder a group (grid), or a title and its apps (list) */
  LN_GROUPS_SIDEBAR, /* groups = sidebar: the groups in a column on the left, the chosen one's apps on the right */
  LN_GROUPS_FLAT,    /* groups = flat: every app by name, no folders */
} LnGroups;

typedef enum
{
  LN_SELECT_FILL,    /* select = fill: the chosen tile, line or group on a tinted background (launcher.css) */
  LN_SELECT_OUTLINE, /* select = outline: no background, a 1 px line in the select colour (launcher-2) */
} LnSelect;

typedef enum
{
  LN_BORDER_HAIRLINE, /* border = hairline: the bubble's faint 1 px line of launcher.css */
  LN_BORDER_NONE,     /* border = none: no line (the 1 px stays, see-through: the same size) */
  LN_BORDER_ACCENT,   /* border = accent: the line in the select colour */
} LnBorder;

typedef enum
{
  LN_MODE_PANEL,     /* layout = panel: the bubble by the Start button (or in the middle) */
  LN_MODE_LAUNCHPAD, /* layout = launchpad: the full-screen grid of Cinnamon's Launchpad (launchpad-1, ln-pad.c) */
  LN_MODE_WIN11,     /* layout = win11: CaramOS Looks' Windows 11 Start, as Cinnamon's (launcher-5, ln-winstart.c) */
} LnMode;

typedef enum
{
  LN_START_RECENT, /* start-group = recent: the sidebar opens on "Mở gần đây" (or its first group without it) */
  LN_START_ALL,    /* start-group = all: an "All applications" group heads the sidebar and is the one it opens on */
} LnStart;

#define LN_SETTINGS_FONT_MAX 64
#define LN_SETTINGS_PATH_MAX 1024

typedef struct
{
  LnStyle style;
  guint columns;   /* 1-8; 0: not set, 5 in a grid and 1 in a list (ln_settings_columns) */
  int icon_size;   /* 16, 24, 32, 48, 64, or 0 (no icon, list only); -1: the style's own (48 grid, 24 list) */
  LnPlace place;
  LnSize size;
  gboolean show_recent;
  LnGroups groups;
  guint opacity;   /* 60-100 (%): how much of the bubble's background colour shows; 100 */
  /* launcher-2 */
  LnSelect select;
  LnBorder border;
  char select_color[8];              /* "#rrggbb", or "": the GTK theme's selection colour (its accent) */
  char font[LN_SETTINGS_FONT_MAX];   /* a font family, or "": the system's */
  /* launchpad-1 */
  LnMode mode;
  guint pad_columns; /* 5-9; 7, as Cinnamon's Launchpad */
  guint pad_rows;    /* 3-6; 5 */
  char pad_background[LN_SETTINGS_PATH_MAX]; /* an absolute path: CaramOS Looks' blurred and dimmed wallpaper; "": the
                                              * launchpad finds one (ln-pad.c) */
  /* launcher-3 (groups = sidebar, as Cinnamon's Cinnamenu) */
  gboolean group_icons;   /* the groups' icons (their .directory files') before their names; FALSE */
  LnStart start_group;
  gboolean power_buttons; /* a row of Shut down, Log out and Lock under the apps; FALSE */
  /* launcher-4: the Hyprland look's square frame, as Cinnamon's ("Khung bảng: Vuông, viền tím") */
  gboolean square;        /* frame = square: no rounded corners, a 2 px line; FALSE (rounded) */
  char frame_colors[7][8]; /* frame-colors, "#rrggbb" each: ground, line, search line, words, faint words, search
                            * icon, pointed tile; all "" when not given (the square corners only) */
  /* launcher-5: layout = win11 */
  guint pin_rows;    /* pin-rows: rows of pinned apps, 1-3; 3 */
  guint recommended; /* recommended: recent files under "Recommended", 0, 2, 4 or 6; 6 */
  char pins[LN_SETTINGS_PATH_MAX]; /* pins: the pinned apps' ids, comma separated, alternatives split by '|'; "": the
                                    * built-in list (ln_winstart_pins). In the bubble (launcher-6): "Đã ghim", two
                                    * rows over the folders, or the first group of the sidebar and what it opens on;
                                    * "": none */
} LnSettings;

#define LN_SETTINGS_COLUMNS_DEFAULT 5      /* a grid's */
#define LN_SETTINGS_LIST_COLUMNS_DEFAULT 1 /* a list's: one line an app across the bubble (launcher-3) */
#define LN_SETTINGS_OPACITY_DEFAULT 100
#define LN_SETTINGS_PAD_COLUMNS_DEFAULT 7
#define LN_SETTINGS_PAD_ROWS_DEFAULT 5
#define LN_SETTINGS_PIN_ROWS_DEFAULT 3
#define LN_SETTINGS_RECOMMENDED_DEFAULT 6

/* The property names, without the base: "view", "columns", ... NULL-terminated. */
extern const char *const ln_settings_names[];

/* Every setting at its default. */
void ln_settings_init (LnSettings *settings);

/* NAME (a name of ln_settings_names) set to VALUE, or back to its default when VALUE is NULL or out of range.
 * TRUE when the settings changed; FALSE for another name. */
gboolean ln_settings_set (LnSettings *settings, const char *name, const GValue *value);

/* The columns of the launcher's grids: the setting, or 5 in a grid and 1 in a list when it is not set. */
guint ln_settings_columns (const LnSettings *settings);

/* The icon size the launcher draws: the setting, or the style's own (48 grid, 24 list); 0 only in a list. */
int ln_settings_icon_size (const LnSettings *settings);

gboolean ln_settings_equal (const LnSettings *a, const LnSettings *b);

/* The style sheet of the launcher-2 settings (select, border, select-color, font), loaded above launcher.css: rules
 * for what differs from launcher.css only, so "" (a new string) when every one is at its default. Free with g_free. */
char *ln_settings_css (const LnSettings *settings);

/* ---- sizes ---- */

#define LN_SIDEBAR_WIDTH 176 /* the groups' column of groups = sidebar */
#define LN_GRID_INSET 36     /* 2 x 12 around the grid and 12 for the scroll bar: (624 - 36) / 5 = 117 */

typedef struct
{
  int width, height; /* the bubble */
  int x, y;          /* where it rests */
  int columns;
  int cell_width;    /* a tile (grid) or a line (list) */
  int cell_height;
  int icon;          /* the apps' icons; 0: none (list) */
  int folder_icon;   /* the four small icons of a folder's plate, which is as big as an app's icon */
  int content;       /* the width the columns share */
} LnLayout;

/* The bubble and its cells for SETTINGS on a monitor GEOMETRY with a shelf (the panel) at SHELF (its top or bottom
 * edge: AT_TOP), the Start button's left edge at BUTTON_X (-1: unknown). Never larger than the screen less the shelf
 * and 8 px around: min (656 x 1.2, height - shelf - 2 x 8) for large on 1366 x 768. In the corner, the bubble's left
 * edge is the button's, kept 8 px inside the screen: 8 px from the edge for a Start button at the left end. */
void ln_layout_compute (const LnSettings *settings, const GdkRectangle *geometry, const GdkRectangle *shelf,
                        gboolean at_top, int button_x, LnLayout *layout);

/* LAYOUT's icons LEVEL steps bigger or smaller, as the account chose with Ctrl and the wheel (ln-zoom.h), and the cells
 * that fit with them: a grid has fewer columns for bigger icons, more for smaller ones; a list keeps its own. */
void ln_layout_zoom (const LnSettings *settings, int level, LnLayout *layout);

#define LN_MIN_HEIGHT 320 /* the bubble as its home view sets it is never lower */

/* LAYOUT as tall as its home view needs, NATURAL px: never more than it was, LN_MIN_HEIGHT at least, as launcher.js
 * (_fitHeight). It stays against the shelf (under a top bar: AT_TOP), or in the middle. */
void ln_layout_fit (const LnSettings *settings, gboolean at_top, int natural, LnLayout *layout);

/* ---- groups ---- */

/* The groups the home view shows, in order: MODEL's folders (CaramOS's first) for folders and sidebar, one group of
 * every app by name (id "all") for flat. A new array of new LnFolder (their apps arrays are new too, the LnApp
 * borrowed from MODEL), which frees them. */
GPtrArray *ln_groups_arrange (LnModel *model, LnGroups groups);

/* "Đã ghim" (launcher-6): one group without a name, the apps of IDS (NULL-terminated) that MODEL has, in their order.
 * Freed as those of ln_groups_arrange. */
GPtrArray *ln_groups_pinned (LnModel *model, const char *const *ids);

/* "Đã ghim" edited by a right click on an app: ~/.config/caramos/menu-pins, an app's id on each line, the same file as
 * launcher.js on Cinnamon (recent.js, parsePins). NULL when there is none: CaramOS Looks' list (pins). */
char **ln_pins_read (void);
/* IDS with ID at its end, or without it when it is there; a new array. */
char **ln_pins_toggle (const char *const *ids, const char *id);
gboolean ln_pins_write (const char *const *ids, GError **error);

G_END_DECLS

#endif
