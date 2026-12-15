/*
 * CaramOS Control Center for the Xfce panel: the Control Center's button in the taskbar.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Port of indicator.py. As on Cinnamon: the network, a VPN while one is connected, the microphone while an
 * application records, the volume, the battery with its percentage when the computer has one, and a crossed bell
 * while Do not disturb is on. On Xfce also a USB drive while one is plugged in (ticket H-1195). It draws its own
 * piece of the right island (#caramos-cc-indicator in caramos-ota's panel-islands.css). Scrolling over it changes the
 * volume by the volume step (ticket H-1180) through caramos-volume, which also shows the level.
 */

#ifndef CC_INDICATOR_H
#define CC_INDICATOR_H

#include <gtk/gtk.h>

#include "cc-backends.h"

G_BEGIN_DECLS

/* The sound keys' command: it changes the volume by the volume step and shows the level. */
#define CC_VOLUME_COMMAND "/usr/share/caramos-ota/xfce/caramos-volume"

#define CC_TYPE_INDICATOR (cc_indicator_get_type ())
G_DECLARE_FINAL_TYPE (CcIndicator, cc_indicator, CC, INDICATOR, GtkButton)

typedef void (*CcIndicatorClicked) (CcIndicator *indicator, guint32 time, gpointer user_data);

/* ON_CLICK is called on each button release (TIME is the event's). The indicator keeps references to the backends
 * it follows. */
GtkWidget *cc_indicator_new (CcBackends *backends, CcIndicatorClicked on_click, gpointer user_data);

/* Shows the state of the backends now (done by itself on each of their changes). Under the new CaramOS look's date
 * pill (cc_look_date_lunar) the time comes first: the clock calls this every minute. */
void cc_indicator_update (CcIndicator *indicator);

/* The button's rectangle on the screen; FALSE while it has no window. */
gboolean cc_indicator_anchor (CcIndicator *indicator, GdkRectangle *rect);

/* The volume icon, whose colour the tray icons follow (cc-tray-icons.h). */
GtkWidget *cc_indicator_volume_image (CcIndicator *indicator);

G_END_DECLS

#endif
