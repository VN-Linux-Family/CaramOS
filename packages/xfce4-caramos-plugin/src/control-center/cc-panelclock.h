/*
 * CaramOS Control Center for the Xfce panel: whether another clock is on the taskbar (Xfce's, or caramos-clock).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * On CaramOS Xfce the clock is the Control Center's, beside its button, with the lunar calendar (ticket H-1178). It
 * shows only where no panel holds Xfce's clock plugin, so that there are never two clocks. A panel reads which plugins
 * it holds when it starts, and then follows what is added or removed in it, so "shown" turns TRUE as soon as Xfce's
 * clock is added and FALSE as soon as the panel removes it (it then deletes that clock's /plugins/plugin-N, ticket
 * H-1230). A clock only left out of /panels/panel-N/plugin-ids, as migration 20261120100400 does while the panel
 * runs, is still on the taskbar until the panel starts again, so "shown" waits for that. "changed" is emitted when
 * "shown" changes.
 *
 * The CaramOS clock (caramos-clock, cc-clockitem.h, clock-2) is a clock of the same kind: it hides the Control
 * Center's clock, and "caramos" tells it is there (the status button then leaves out its time too). "changed" is
 * emitted when either changes.
 */

#ifndef CC_PANELCLOCK_H
#define CC_PANELCLOCK_H

#include <glib-object.h>

#define CC_TYPE_PANEL_CLOCK (cc_panel_clock_get_type ())
G_DECLARE_FINAL_TYPE (CcPanelClock, cc_panel_clock, CC, PANEL_CLOCK, GObject)

CcPanelClock *cc_panel_clock_new (void);

/* TRUE while Xfce's clock plugin or the CaramOS clock is on the taskbar (FALSE without xfconf). */
gboolean cc_panel_clock_shown (CcPanelClock *self);

/* TRUE while the CaramOS clock (caramos-clock) is on the taskbar. */
gboolean cc_panel_clock_caramos (CcPanelClock *self);

/* Whether PROPERTY of xfce4-panel's channel is one the object watches: /panels, /panels/panel-N/plugin-ids or
 * /plugins/plugin-N, and nothing longer. PLUGIN gets N of the last form (-1 for the others). */
gboolean cc_panel_clock_watches (const char *property, int *plugin);

#endif
