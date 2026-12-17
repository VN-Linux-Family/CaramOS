/*
 * CaramOS workspaces for the Xfce panel: what each workspace's button shows (workspaces-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * No GTK and no libwnck here: the rules alone, for the tests.
 */

#ifndef WS_MODEL_H
#define WS_MODEL_H

#include <glib.h>

G_BEGIN_DECLS

typedef enum
{
  WS_STYLE_DOTS,    /* style = dots: a dot a workspace, the one in use longer (as Cinnamon's switcher) */
  WS_STYLE_NUMBERS, /* style = numbers: 1, 2, 3... in small pills */
  WS_STYLE_NAMES,   /* style = names: the workspaces' names (xfwm4 /general/workspace_names) in pills */
} WsStyle;

/* The longest name shown (style = names); a longer one ends in "…". */
#define WS_NAME_MAX_CHARS 16

typedef struct
{
  char *name;       /* the window manager's name of the workspace; may be "" */
  gboolean active;  /* the workspace in use */
  gboolean empty;   /* no window of its own on it (windows on every workspace do not count) */
} WsItem;

/* "dots", "numbers", "names"; anything else (NULL too) is dots. */
WsStyle ws_style_parse (const char *value);

/* The class of the item for STYLE: caramos-ws-dots, caramos-ws-numbers, caramos-ws-names. */
const char *ws_style_class (WsStyle style);

/* The words on the button of the workspace at INDEX (from 0) called NAME: "" for a dot, "1"... for numbers, the name
 * for names (the number when the name is empty). A new string. */
char *ws_label (WsStyle style, guint index, const char *name);

/* The tooltip (and the name a screen reader says): NAME, or "Workspace N" when NAME is empty or only the number
 * (CaramOS Looks once named them "1", "2"... for Xfce's pager). A new string. */
char *ws_tooltip (guint index, const char *name);

/* The workspace a scroll leads to from ACTIVE among COUNT: DIRECTION < 0 the one before, > 0 the one after; no
 * wrapping. -1 when there is none to go to. */
int ws_step (int active, int count, int direction);

void ws_items_free (WsItem *items, guint n);

G_END_DECLS

#endif
