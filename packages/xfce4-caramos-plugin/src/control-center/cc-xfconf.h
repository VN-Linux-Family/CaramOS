/*
 * CaramOS Control Center for the Xfce panel: helpers for the xfconf backends.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef CC_XFCONF_H
#define CC_XFCONF_H

#include <xfconf/xfconf.h>

#include "cc-text.h"

/* Starts libxfconf (it counts its users, and the panel has started it already) and checks with the bus daemon that
 * xfconfd runs or can be started. FALSE, with a message saying why, when it cannot be reached: the backends then
 * report themselves as not available. Each TRUE needs a cc_xfconf_stop. */
gboolean cc_xfconf_start (const char *what);
void cc_xfconf_stop (void);

/* The integers of an array property; never NULL, empty when the property is missing or is not an array. Free with
 * g_array_unref. */
GArray *cc_xfconf_ints (XfconfChannel *channel, const char *property);

/* What xfce4-panel's settings say: /panels, the plugins of each panel in /panels (and of the panels listed in EXTRA,
 * ended by -1, even when they are not in /panels; EXTRA may be NULL) and the type of each of those plugins. */
CcPanelLayout *cc_xfconf_read_layout (XfconfChannel *channel, const int *extra);

#endif
