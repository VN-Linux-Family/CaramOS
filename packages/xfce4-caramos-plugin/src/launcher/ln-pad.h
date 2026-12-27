/*
 * CaramOS launcher for the Xfce panel: Launchpad, the full-screen grid of apps (launchpad-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * What caramos-looks look/launchpad.js draws on Cinnamon, for the Start button's layout = launchpad: the whole
 * monitor under a blurred, darkened wallpaper; a search box at the top; the menu's groups as folders (CaramOS's
 * first), or every app by name (groups = flat), pad-columns x pad-rows a page (7 x 5), dots for the pages; a folder
 * opens in the grid under its name. A click on empty space closes it (from a folder, goes back first); the wheel
 * and Page Up/Down turn the pages; Esc clears the search, leaves the folder, closes. A right click on an app offers
 * "Add to the desktop" and "Uninstall".
 *
 * Light for machines without a graphics driver: no blur is computed (the picture is CaramOS Looks' pad-background,
 * already blurred and dimmed, or a <wallpaper>-blur.jpg), it is scaled once for the monitor's size into a surface of
 * the X server, and the only animations are a 150 ms fade in (100 ms out) through the compositor's window opacity
 * and GtkStack's page slide; none without a compositor. The grid of every group is kept between openings.
 *
 * The CSS is launcher.css's, under .caramos-ln-window.caramos-lp.
 */

#ifndef LN_PAD_H
#define LN_PAD_H

#include <gtk/gtk.h>

#include "ln-model.h"
#include "ln-settings.h"

G_BEGIN_DECLS

typedef struct _LnPad LnPad;

/* Where things go on a monitor of WIDTH x HEIGHT, as launchpad.js computes them. */
typedef struct
{
  int columns, rows;
  int cell_width, cell_height;
  int icon;
  int grid_x, grid_y;     /* the grid's top left corner */
  int folder_dy;          /* an open folder's apps sit this much lower, under its name */
  int search_width, search_y;
  int title_y;            /* an open folder's name */
  int dots_y;
} LnPadGeometry;

void ln_pad_geometry (int width, int height, int columns, int rows, LnPadGeometry *geometry);
/* GEOMETRY's icons LEVEL steps bigger or smaller, as the account chose with Ctrl and the wheel (ln-zoom.h): fewer cells
 * on a page for bigger ones, more for smaller ones, in the same room (launchpad.js _measure). */
void ln_pad_zoom (int width, int height, int level, LnPadGeometry *geometry);

/* How dark the layer over a blurred wallpaper of mean LIGHTNESS (0 to 1) is: 0.30 on a dark or middling picture, up
 * to 0.55 on a light one (launchpad.js dimForLightness). */
double ln_pad_dim_for_lightness (double lightness);

/* The blurred picture CaramOS Looks keeps for the wallpaper PATH: blur/<name> in a caramos-wallpapers set, else
 * <path without extension>-blur.jpg; NULL when there is none. A new string. */
char *ln_pad_blur_path (const char *wallpaper);

/* The wallpaper of xfdesktop (its first monitor's, workspace 0 when it keeps one per workspace), or
 * CARAMOS_LN_WALLPAPER when set ("" for none). A new string, NULL when there is none. */
char *ln_pad_wallpaper (void);

/* The blurred picture under the launcher's bubble, its glass (owner, 20/12), for the wallpaper PATH: the one CaramOS Looks
 * made when it put the picture on the desktop (wallimg.glass: glass-<the first 16 hex digits of the SHA-256 of the
 * path>.jpg in <the user's config folder>/caramos/look/build/wall, blurred a little, "Mờ vừa"), when it is not older
 * than the picture; else ln_pad_blur_path's (Launchpad's, 36 px). NULL when there is none. A new string. */
char *ln_pad_glass_path (const char *wallpaper);

/* How many pages N items take, PER_PAGE a page; 1 at least. */
int ln_pad_page_count (guint n, guint per_page);

/* LAUNCH starts an app (the launcher remembers it for "Mở gần đây"); OPEN_CHANGED says it opened or closed. */
LnPad *ln_pad_new (void (*launch) (const LnApp *app, gpointer data), void (*open_changed) (gboolean open, gpointer data),
                   gpointer data);
void ln_pad_free (LnPad *pad);

void ln_pad_set_model (LnPad *pad, LnModel *model);
/* pad-columns, pad-rows, groups (flat or not), pad-background. Closes it if it is open. */
void ln_pad_set_settings (LnPad *pad, const LnSettings *settings);
/* No compositor: no fade. */
void ln_pad_set_opaque (LnPad *pad, gboolean opaque);

/* On the monitor at GEOMETRY. */
void ln_pad_show (LnPad *pad, const GdkRectangle *geometry, guint32 time);
void ln_pad_hide (LnPad *pad);
gboolean ln_pad_is_open (LnPad *pad);
gboolean ln_pad_closed_just_now (LnPad *pad);

/* Runs the uninstaller through HOOK first (the tests): TRUE from it, nothing is run. */
void ln_pad_set_command_hook (LnPad *pad, gboolean (*hook) (const char *const *argv, gpointer data), gpointer data);

/* For the tests. */
GtkWidget *ln_pad_get_widget (LnPad *pad);
/* The open app menu's entries, NULL when none is open. */
GPtrArray *ln_pad_get_menu (LnPad *pad);
GtkWidget *ln_pad_get_entry (LnPad *pad);
/* The items shown (GtkButton, every page), the chosen one (-1: none), the page and the number of pages. */
GPtrArray *ln_pad_get_items (LnPad *pad);
int ln_pad_get_selected (LnPad *pad);
int ln_pad_get_page (LnPad *pad);
int ln_pad_get_pages (LnPad *pad);
/* The open folder's name; NULL when none is open. */
const char *ln_pad_get_folder (LnPad *pad);
/* The picture drawn now: its path (NULL: the plain colour) and the dim put over it. */
const char *ln_pad_get_background (LnPad *pad, double *dim);
const LnPadGeometry *ln_pad_get_geometry (LnPad *pad);
void ln_pad_flush_search (LnPad *pad);
/* A click on empty space, a turn of the wheel (DIRECTION -1 or 1). */
void ln_pad_click_empty (LnPad *pad);
void ln_pad_scroll (LnPad *pad, int direction);
/* Milliseconds from the last ln_pad_show to its first frame drawn; -1 before that. */
int ln_pad_get_open_ms (LnPad *pad);

G_END_DECLS

#endif
