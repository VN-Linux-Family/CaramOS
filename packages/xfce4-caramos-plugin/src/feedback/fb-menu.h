/*
 * CaramOS Feedback & Help for the Xfce panel (feedback-1): its menu, as the Cinnamon applet's.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef FB_MENU_H
#define FB_MENU_H

#include <gtk/gtk.h>

/* The panel's icon, the icon theme's question mark, as the applet's ICON. */
#define FB_ICON "dialog-question-symbolic"
/* Its size on the panel by default, as the Control Center's icons there (cc-indicator.c). */
#define FB_PANEL_ICON 16

/* The panel icon's size for the plugin's "icon-size": FB_PANEL_ICON for 0, within 8 to 64. */
guint fb_icon_size (guint asked);
/* caramos-ota's icons of the applet (the bug), on both editions. */
#define FB_APPLET_ICONS "/usr/share/caramos-ota/applets/caramos-help@caramos/icons"

/* A new menu (class caramos-help-popup): a title, the four actions, then up to FB_REQUESTS_SHOWN of the requests
 * (fb_requests_parse; NULL for none) still listed at now (microseconds). An item that opens something keeps it as
 * "caramos-fb-command" (a command line) or "caramos-fb-url"; activating it runs it. */
GtkWidget *fb_menu_new (GPtrArray *requests, gint64 now);

#endif
