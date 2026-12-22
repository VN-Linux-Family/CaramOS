/*
 * CaramOS hot corner for Xfce (hot-corner-1): which corner, what it does, and when the pointer sets it off, as
 * Cinnamon's hot corner (org.cinnamon hotcorner-layout, "action:true:0": on hover, no delay).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef HC_CORNER_H
#define HC_CORNER_H

#include <glib.h>

/* The pointer leaves the corner (and may set it off again) once it is this many pixels away from both edges. */
#define HC_REARM 4

typedef enum
{
  HC_TOP_LEFT,
  HC_TOP_RIGHT,
  HC_BOTTOM_LEFT,
  HC_BOTTOM_RIGHT
} HcPlace;

typedef enum
{
  HC_DESKTOP,  /* "Hiện màn hình nền": every window hidden, or back */
  HC_SCALE,    /* "Xem mọi cửa sổ": xfdashboard, its windows */
  HC_EXPO      /* "Xem mọi không gian làm việc": xfdashboard, its windows with the workspaces beside them */
} HcAction;

typedef struct
{
  HcPlace  place;
  gboolean inside;  /* set off already: not again until the pointer leaves */
} HcCorner;

/* The names CaramOS Looks writes (engine.HOT_CORNERS, the actions of its "Góc nóng"). FALSE for another name. */
gboolean hc_place_parse  (const gchar *name, HcPlace *place);
gboolean hc_action_parse (const gchar *name, HcAction *action);

void     hc_corner_init   (HcCorner *corner, HcPlace place);

/* The pointer is at x, y of a screen width x height: TRUE when it has just come into the corner's pixel. */
gboolean hc_corner_update (HcCorner *corner, gint x, gint y, gint width, gint height);

/* The command a scale or expo corner runs: NULL-ended, static. NULL for the desktop, which needs none. */
const gchar *const *hc_action_argv (HcAction action);

#endif
