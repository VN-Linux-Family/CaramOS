/*
 * CaramOS workspaces for the Xfce panel: what each workspace's button shows (workspaces-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <string.h>

#include "ws-i18n.h"
#include "ws-model.h"

WsStyle
ws_style_parse (const char *value)
{
  if (g_strcmp0 (value, "numbers") == 0)
    return WS_STYLE_NUMBERS;
  if (g_strcmp0 (value, "names") == 0)
    return WS_STYLE_NAMES;
  return WS_STYLE_DOTS;
}

const char *
ws_style_class (WsStyle style)
{
  switch (style)
    {
    case WS_STYLE_NUMBERS:
      return "caramos-ws-numbers";
    case WS_STYLE_NAMES:
      return "caramos-ws-names";
    case WS_STYLE_DOTS:
    default:
      return "caramos-ws-dots";
    }
}

/* Whether NAME says nothing but the workspace's number (or nothing at all). */
static gboolean
only_number (guint index, const char *name)
{
  g_autofree char *number = g_strdup_printf ("%u", index + 1);
  g_autofree char *stripped = g_strstrip (g_strdup (name != NULL ? name : ""));

  return stripped[0] == '\0' || strcmp (stripped, number) == 0;
}

char *
ws_label (WsStyle style, guint index, const char *name)
{
  switch (style)
    {
    case WS_STYLE_NUMBERS:
      return g_strdup_printf ("%u", index + 1);
    case WS_STYLE_NAMES:
      {
        char *stripped = g_strstrip (g_strdup (name != NULL ? name : ""));

        if (stripped[0] != '\0')
          return stripped;
        g_free (stripped);
        return g_strdup_printf ("%u", index + 1);
      }
    case WS_STYLE_DOTS:
    default:
      return g_strdup ("");
    }
}

char *
ws_tooltip (guint index, const char *name)
{
  if (only_number (index, name))
    /* Translators: the tooltip of a workspace's dot on the panel; %d is its number from 1. */
    return g_strdup_printf (_("Workspace %d"), (int) index + 1);
  return g_strstrip (g_strdup (name));
}

int
ws_step (int active, int count, int direction)
{
  int next;

  if (count <= 0 || direction == 0)
    return -1;
  if (active < 0 || active >= count)
    return direction > 0 ? 0 : count - 1;
  next = active + (direction > 0 ? 1 : -1);
  return next >= 0 && next < count ? next : -1;
}

void
ws_items_free (WsItem *items, guint n)
{
  for (guint i = 0; i < n && items != NULL; i++)
    g_free (items[i].name);
  g_free (items);
}
