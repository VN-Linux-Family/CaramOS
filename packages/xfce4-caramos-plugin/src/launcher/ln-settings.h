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
 * docs/xfce-plugin-spec-launcher.md. A missing property, or a value out of its range, is the default: the launcher
 * of 2.4.0. */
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

typedef struct
{
  LnStyle style;
  guint columns;   /* 1-8; 5 */
  int icon_size;   /* 16, 24, 32, 48, 64, or 0 (no icon, list only); -1: the style's own (48 grid, 24 list) */
  LnPlace place;
  LnSize size;
  gboolean show_recent;
  LnGroups groups;
  guint opacity;   /* 60-100 (%): how much of the bubble's background colour shows; 100 */
} LnSettings;

#define LN_SETTINGS_COLUMNS_DEFAULT 5
#define LN_SETTINGS_OPACITY_DEFAULT 100

/* The property names, without the base: "view", "columns", ... NULL-terminated. */
extern const char *const ln_settings_names[];

/* Every setting at its default. */
void ln_settings_init (LnSettings *settings);

/* NAME (a name of ln_settings_names) set to VALUE, or back to its default when VALUE is NULL or out of range.
 * TRUE when the settings changed; FALSE for another name. */
gboolean ln_settings_set (LnSettings *settings, const char *name, const GValue *value);

/* The icon size the launcher draws: the setting, or the style's own (48 grid, 24 list); 0 only in a list. */
int ln_settings_icon_size (const LnSettings *settings);

gboolean ln_settings_equal (const LnSettings *a, const LnSettings *b);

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
} LnLayout;

/* The bubble and its cells for SETTINGS on a monitor GEOMETRY with a shelf (the panel) at SHELF (its top or bottom
 * edge: AT_TOP), the Start button's left edge at BUTTON_X (-1: unknown). Never larger than the screen less the shelf
 * and 8 px around: min (656 x 1.2, height - shelf - 2 x 8) for large on 1366 x 768. In the corner, the bubble's left
 * edge is the button's, kept 8 px inside the screen: 8 px from the edge for a Start button at the left end. */
void ln_layout_compute (const LnSettings *settings, const GdkRectangle *geometry, const GdkRectangle *shelf,
                        gboolean at_top, int button_x, LnLayout *layout);

/* ---- groups ---- */

/* The groups the home view shows, in order: MODEL's folders (CaramOS's first) for folders and sidebar, one group of
 * every app by name (id "all") for flat. A new array of new LnFolder (their apps arrays are new too, the LnApp
 * borrowed from MODEL), which frees them. */
GPtrArray *ln_groups_arrange (LnModel *model, LnGroups groups);

G_END_DECLS

#endif
