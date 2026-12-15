/*
 * CaramOS Control Center for the Xfce panel: where the taskbar's middle island sits.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Ticket H-1181: in the middle of the screen, or next to the menu, as Windows 11's taskbar alignment. The islands are
 * three panels of xfce4-panel; the layout rules are cc_taskbar_alignment and cc_taskbar_plan (cc-text.h). Left moves
 * the dock into the menu's panel and leaves panel-2 out of /panels, Centre puts it back. xfce4-panel reads which
 * plugins a panel holds only when it starts, so it restarts afterwards (the Control Center goes with it).
 */

#ifndef CC_TASKBAR_H
#define CC_TASKBAR_H

#include <glib-object.h>

#define CC_TYPE_TASKBAR (cc_taskbar_get_type ())
G_DECLARE_FINAL_TYPE (CcTaskbar, cc_taskbar, CC, TASKBAR, GObject)

CcTaskbar *cc_taskbar_new (void);

/* CC_TASKBAR_CENTER or CC_TASKBAR_LEFT; NULL when the panels are laid out some other way or xfconf is out of reach.
 * Static string. */
const char *cc_taskbar_get_alignment (CcTaskbar *self);

/* Moves the dock (WANTED is CC_TASKBAR_CENTER or CC_TASKBAR_LEFT), emits "changed" and starts `xfce4-panel
 * --restart`. TRUE when the dock is there already; FALSE when the panels are not CaramOS's or a value could not be
 * written. */
gboolean cc_taskbar_set_alignment (CcTaskbar *self, const char *wanted);

#endif
