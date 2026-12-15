/*
 * CaramOS Control Center for the Xfce panel: the sound level OSD.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Port of osd.py: the sound level shown for a moment when a sound key is pressed, a slim bar at the bottom of the
 * screen, above the dock, with the speaker (or microphone), the level and its percentage (ticket H-1216). It lets
 * clicks through and hides by itself after CC_OSD_SHOW_MS.
 */

#ifndef CC_OSD_H
#define CC_OSD_H

#include <gtk/gtk.h>

G_BEGIN_DECLS

#define CC_OSD_SHOW_MS 1500
#define CC_OSD_ICON_SIZE 20
#define CC_OSD_ABOVE_DOCK (48 + 24) /* the bar's bottom edge: 24 px above the 48 px dock */

#define CC_TYPE_OSD (cc_osd_get_type ())
G_DECLARE_FINAL_TYPE (CcOsd, cc_osd, CC, OSD, GtkWindow)

CcOsd *cc_osd_new (void);

/* Shows ICON_NAME, the level FRACTION (0 to 1; an empty bar when MUTED, the number greyed) and DARK's look, and hides
 * again CC_OSD_SHOW_MS after the last call. */
void cc_osd_show_level (CcOsd *osd, const char *icon_name, double fraction, gboolean muted, gboolean dark);

G_END_DECLS

#endif
