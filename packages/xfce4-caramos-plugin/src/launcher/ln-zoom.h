/*
 * CaramOS launcher for the Xfce panel: bigger and smaller icons with Ctrl and the mouse wheel.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * As the Start menus of CaramOS Looks on Cinnamon (look/iconsize.js), number for number: Ctrl and the wheel, or Ctrl
 * and + or -, about 10 % a step; Ctrl+0 goes back to the look's own size. What is kept is how many steps the account is
 * away from that size, in ~/.config/caramos/menu-icon-size, the same file as on Cinnamon: the launcher, the Windows 11
 * Start and Launchpad each count from their own size. No file: the look's.
 */

#ifndef LN_ZOOM_H
#define LN_ZOOM_H

#include <gtk/gtk.h>

G_BEGIN_DECLS

/* The smallest and the biggest icon. */
typedef struct
{
  int least, most;
} LnZoomRange;

extern const LnZoomRange ln_zoom_grid; /* 24-128, in a grid */
extern const LnZoomRange ln_zoom_list; /* 16-64, in a line */

/* The icon's size: USUAL, the look's own, LEVEL steps bigger or smaller, inside RANGE (never forced away from USUAL). */
int ln_zoom_size (int usual, int level, const LnZoomRange *range);
/* The level one step on (BY: 1 or -1) from what is seen; LEVEL where there is nothing further. */
int ln_zoom_step (int usual, int level, int by, const LnZoomRange *range);
/* How many cells of a grid fit in TOTAL px, where the look has N of them for its USUAL size: fewer for bigger icons,
 * each keeping up to ROOM px beside its icon, more for smaller ones, none under LEAST px. */
int ln_zoom_cells (int total, int n, int usual, int size, int room, int least);

typedef struct _LnZoom LnZoom;

/* SHOWN: the look's size of what the menu shows now and its range; 0 where there are no icons. DRAW: the menu at the
 * level now, once for all the steps that came meanwhile. */
LnZoom *ln_zoom_new (int (*shown) (const LnZoomRange **range, gpointer data), void (*draw) (gpointer data),
                     gpointer data);
void ln_zoom_free (LnZoom *zoom);

/* At each opening: the level kept in the file. TRUE when it is another than before. */
gboolean ln_zoom_read (LnZoom *zoom);
int ln_zoom_level (const LnZoom *zoom);

/* Ctrl and the wheel over WIDGET, before the widget itself has the event. */
void ln_zoom_watch (LnZoom *zoom, GtkWidget *widget);
/* TRUE when the event was for the icons: Ctrl and the wheel; Ctrl and +, - or 0. */
gboolean ln_zoom_scroll (LnZoom *zoom, const GdkEventScroll *event);
gboolean ln_zoom_key (LnZoom *zoom, const GdkEventKey *event);
/* The menu closes: what waits is drawn and written now. */
void ln_zoom_rest (LnZoom *zoom);

G_END_DECLS

#endif
