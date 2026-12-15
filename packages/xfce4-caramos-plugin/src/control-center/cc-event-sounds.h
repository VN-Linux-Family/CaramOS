/*
 * CaramOS Control Center for the Xfce panel: event sounds.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Ticket H-1206: Settings Manager > Appearance > Settings > Enable event sounds. GTK applications play event sounds
 * only through canberra-gtk-module, and they load it from the Gtk/Modules XSETTING, which Xfce's xfsettingsd does not
 * fill. While "Enable event sounds" or "Enable input feedback sounds" is on, /Gtk/Modules of the xsettings channel
 * lists canberra-gtk-module and running applications load it at once; while both are off it leaves the list.
 */

#ifndef CC_EVENT_SOUNDS_H
#define CC_EVENT_SOUNDS_H

#include <glib-object.h>

#define CC_TYPE_EVENT_SOUNDS (cc_event_sounds_get_type ())
G_DECLARE_FINAL_TYPE (CcEventSounds, cc_event_sounds, CC, EVENT_SOUNDS, GObject)

/* Applies /Gtk/Modules once, and again whenever one of the two switches changes. Without xfconf it does nothing. */
CcEventSounds *cc_event_sounds_new (void);

/* Makes /Gtk/Modules agree with the switches now. */
void cc_event_sounds_apply (CcEventSounds *self);

#endif
