/*
 * CaramOS hot corner for Xfce (hot-corner-1): see hc-corner.h.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include "hc-corner.h"

gboolean
hc_place_parse (const gchar *name,
                HcPlace     *place)
{
  static const gchar *const names[] = { "top-left", "top-right", "bottom-left", "bottom-right" };

  for (guint i = 0; name != NULL && i < G_N_ELEMENTS (names); i++)
    if (g_strcmp0 (name, names[i]) == 0)
      {
        *place = (HcPlace) i;
        return TRUE;
      }
  return FALSE;
}

gboolean
hc_action_parse (const gchar *name,
                 HcAction    *action)
{
  static const gchar *const names[] = { "desktop", "scale", "expo" };

  for (guint i = 0; name != NULL && i < G_N_ELEMENTS (names); i++)
    if (g_strcmp0 (name, names[i]) == 0)
      {
        *action = (HcAction) i;
        return TRUE;
      }
  return FALSE;
}

void
hc_corner_init (HcCorner *corner,
                HcPlace   place)
{
  corner->place = place;
  corner->inside = FALSE;
}

gboolean
hc_corner_update (HcCorner *corner,
                  gint      x,
                  gint      y,
                  gint      width,
                  gint      height)
{
  gboolean right = corner->place == HC_TOP_RIGHT || corner->place == HC_BOTTOM_RIGHT;
  gboolean bottom = corner->place == HC_BOTTOM_LEFT || corner->place == HC_BOTTOM_RIGHT;
  gint     from_side = right ? width - 1 - x : x;
  gint     from_top = bottom ? height - 1 - y : y;

  if (from_side <= 0 && from_top <= 0)
    {
      if (corner->inside)
        return FALSE;
      corner->inside = TRUE;
      return TRUE;
    }
  /* Out of the corner once away from both edges: a pointer sliding along an edge from it stays in. */
  if (from_side >= HC_REARM && from_top >= HC_REARM)
    corner->inside = FALSE;
  return FALSE;
}

const gchar *const *
hc_action_argv (HcAction action)
{
  /* xfdashboard shows its windows; a second call while it is open closes it (--toggle). Started without
     --daemonize it quits once it is closed: nothing stays running. Its windows view has the workspaces beside it, as
     close to Cinnamon's Expo as it has. */
  static const gchar *const dashboard[] = { "xfdashboard", "--toggle", "--view=builtin.windows", NULL };

  return action == HC_DESKTOP ? NULL : dashboard;
}
