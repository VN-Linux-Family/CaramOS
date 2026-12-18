/*
 * CaramOS Control Center for the Xfce panel: what the plugin shows, and the Control Center behind it.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Port of app.py: the style sheet, the services, the popup, the D-Bus actions ("osd" for the sound keys, "toggle"),
 * the background jobs of the session (Night Light at login, the copied-files fix H-1204, event sounds H-1206, tray
 * icons following the theme H-1211), and the box the taskbar shows in its right island: the clock, which opens the
 * calendar, then the Control Center's button, as on Cinnamon. cc-plugin.c packs the box into the panel plugin; the
 * tests make it the same way, without a panel.
 */

#ifndef CC_CONTROL_CENTER_H
#define CC_CONTROL_CENTER_H

#include <gtk/gtk.h>

#include "cc-backends.h"
#include "cc-calendar.h"
#include "cc-osd.h"
#include "cc-popup.h"

G_BEGIN_DECLS

#define CC_OSD_FOLLOW_US 1000000 /* after a sound key, the level shown follows the sound server for this long */

/* The box (clock, then indicator). Destroying it frees the whole Control Center. */
GtkWidget *cc_control_center_new (void);

/* The settings CaramOS Looks writes for this plugin (cc_indicator_follow_settings): the panel passes its
 * xfce_panel_plugin_get_property_base. */
void cc_control_center_follow_settings (GtkWidget *box, const char *property_base);

/* The panel's orientation (the plugin's mode: vertical or deskbar is GTK_ORIENTATION_VERTICAL). On a taskbar down the
 * side of the screen the clock and the status icons stand one under another, the clock's time over its date
 * (cc_clock_set_orientation, cc_indicator_set_orientation); in a row again when the bar goes back to an edge. */
void cc_control_center_set_orientation (GtkWidget *box, GtkOrientation orientation);

/* For tests: the parts of the Control Center of BOX. The OSD and the calendar are NULL until first shown. */
CcBackends *cc_control_center_backends (GtkWidget *box);
CcPopup *cc_control_center_popup (GtkWidget *box);
CcOsd *cc_control_center_osd (GtkWidget *box);
CcCalendar *cc_control_center_calendar (GtkWidget *box);
GtkWidget *cc_control_center_clock (GtkWidget *box);
GtkWidget *cc_control_center_indicator (GtkWidget *box);
GActionGroup *cc_control_center_actions (GtkWidget *box);

G_END_DECLS

#endif
