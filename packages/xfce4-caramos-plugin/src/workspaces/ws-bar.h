/*
 * CaramOS workspaces for the Xfce panel: the row of buttons (workspaces-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The widgets, for CaramOS Looks' CSS:
 *   #caramos-workspaces            the item (a GtkEventBox), with the class of the style (ws_style_class)
 *     box
 *       caramos-ws-button.caramos-ws  one a workspace (a GtkButton, but no button node: the theme's button rules
 *                                  do not reach it), as tall as the panel; :checked and .caramos-ws-active for the
 *                                  one in use, .caramos-ws-empty for one with no window
 *         label.caramos-ws-mark    the dot or the pill: empty for a dot, the number or the name otherwise
 * The buttons are not all as wide (unlike Xfce's pager): the dot in use can be longer. The item's own CSS is at
 * GTK's fallback priority (ws_bar_style_load): CaramOS Looks' rules, in the theme, override any of it but the padding.
 */

#ifndef WS_BAR_H
#define WS_BAR_H

#include <gtk/gtk.h>

#include "ws-model.h"

G_BEGIN_DECLS

/* INDEX was clicked, or a scroll leads to it; TIME is the event's. */
typedef void (*WsBarActivate) (guint index, guint32 time, gpointer data);

typedef struct _WsBar WsBar;

WsBar *ws_bar_new (WsBarActivate activate, gpointer data);
/* Destroys the widget too, unless it was destroyed already. */
void ws_bar_free (WsBar *bar);

GtkWidget *ws_bar_widget (WsBar *bar);

/* The item's default look for SCREEN, once: at GTK_STYLE_PROVIDER_PRIORITY_FALLBACK, but the padding at the application's
 * priority (themes reset it on every node). */
void ws_bar_style_load (GdkScreen *screen);

void ws_bar_set_style (WsBar *bar, WsStyle style);
void ws_bar_set_orientation (WsBar *bar, GtkOrientation orientation);

/* One button an item, buttons kept when their number stays. */
void ws_bar_set_items (WsBar *bar, const WsItem *items, guint n);

/* For the tests: the button of INDEX (NULL past the end), and a scroll. */
GtkWidget *ws_bar_button (WsBar *bar, guint index);
void ws_bar_scroll (WsBar *bar, int direction, guint32 time);

G_END_DECLS

#endif
