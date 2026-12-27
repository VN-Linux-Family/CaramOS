/*
 * CaramOS Control Center for the Xfce panel: the panel in the middle of a bar stays in front of that bar.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The CaramOS and the Windows looks have a bar along the whole edge and the apps in a see-through panel of their own in
 * its middle. xfwm4 raises the panel that is clicked, so after a click on the bar the apps lay behind it, pale, and took
 * no click. It raises a window that belongs to another one (WM_TRANSIENT_FOR) together with it: the panel in the middle
 * belongs to its bar. Both stay below a window in full screen, which _NET_WM_STATE_ABOVE does not.
 *
 * CaramOS Looks does the same from outside (customize/xfce.py, keep_middle_above) at a login and after a change of look.
 * Here it also holds for a panel that anything else started again: xfce4-session after a crash, xfce4-panel --restart.
 */

#ifndef CC_ORDER_H
#define CC_ORDER_H

#include <gtk/gtk.h>

/* Whether the panel window MIDDLE lies over BAR: narrower than it, between its ends, half its height or more in it. A
 * panel along the side of the screen only touches the bar's end. */
gboolean cc_order_over (const GdkRectangle *middle, const GdkRectangle *bar);

/* Only on X11. A Wayland session (xfce4-panel 4.20) gives no window its place, so every panel seems to lie over every
 * wider one, and GTK keeps the owner's address there after the owner is gone. */
gboolean cc_order_works_on (GdkDisplay *display);

/* Once per process: every window of the panel that lies over a bar belongs to it, now and after each move. */
void cc_order_install (void);

#endif
