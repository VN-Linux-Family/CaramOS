/*
 * CaramOS Control Center for the Xfce panel: the CaramOS clock, a panel item of its own (clock-2).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The Control Center's clock, where CaramOS Looks wants it on the taskbar (the clock in the middle of the bar), in
 * place of Xfce's clock plugin: the same button (#clock-button, cc-clock.h), the same settings (clock-format,
 * clock-lunar, clock-seconds under its own /plugins/plugin-<id>), the same calendar with lunar dates on a click. It
 * is the plugin caramos-clock, in the Control Center's library (cc-plugin.c). While one is on the taskbar the Control
 * Center's own clock hides, and so does the time of its status button (cc-panelclock.h).
 */

#ifndef CC_CLOCKITEM_H
#define CC_CLOCKITEM_H

#include <gtk/gtk.h>

G_BEGIN_DECLS

/* A box named caramos-clock holding the clock button; destroying it frees everything. */
GtkWidget *cc_clock_item_new (void);

/* Follows the clock settings under PROPERTY_BASE ("/plugins/plugin-<id>"), as cc_clock_follow_settings. Once only. */
void cc_clock_item_follow_settings (GtkWidget *item, const char *property_base);

/* The panel's orientation, as cc_clock_set_orientation: the time over the date on a taskbar down the side. */
void cc_clock_item_set_orientation (GtkWidget *item, GtkOrientation orientation);

/* The clock button and its calendar (NULL until the first click), for the tests. */
GtkWidget *cc_clock_item_clock (GtkWidget *item);
GtkWidget *cc_clock_item_calendar (GtkWidget *item);

G_END_DECLS

#endif
