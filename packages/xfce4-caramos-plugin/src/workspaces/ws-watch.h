/*
 * CaramOS workspaces for the Xfce panel: the workspaces and their windows, followed with libwnck (workspaces-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef WS_WATCH_H
#define WS_WATCH_H

#define WNCK_I_KNOW_THIS_IS_UNSTABLE
#include <libwnck/libwnck.h>

#include "ws-model.h"

G_BEGIN_DECLS

typedef struct _WsWatch WsWatch;

typedef void (*WsWatchChanged) (gpointer data);

/* Follows SCREEN's workspaces (added, removed, renamed, the one in use) and which have windows, by signals only, and
 * calls FUNC once a burst of changes is over (an idle). */
WsWatch *ws_watch_new (WnckScreen *screen, WsWatchChanged func, gpointer data);
void ws_watch_free (WsWatch *watch);

/* The workspaces now, in order. A new array: free with ws_items_free. */
WsItem *ws_watch_items (WsWatch *watch, guint *n);

/* Switches to the workspace at INDEX (the window manager does it). */
void ws_watch_activate (WsWatch *watch, guint index, guint32 time);

G_END_DECLS

#endif
