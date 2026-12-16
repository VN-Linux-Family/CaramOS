/*
 * CaramOS launcher for the Xfce panel: CaramOS Looks' settings, read from xfconf (launcher-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef LN_FOLLOW_H
#define LN_FOLLOW_H

#include <xfconf/xfconf.h>

#include "ln-window.h"

G_BEGIN_DECLS

typedef struct _LnFollow LnFollow;

/* The settings of ln-settings.h under BASE (/plugins/plugin-N) of CHANNEL (xfce4-panel) given to WINDOW now and at
 * every change: a property written, or removed (back to its default). */
LnFollow *ln_follow_new (XfconfChannel *channel, const char *base, LnWindow *window);
void ln_follow_free (LnFollow *follow);

G_END_DECLS

#endif
