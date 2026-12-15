/*
 * CaramOS Control Center for the Xfce panel: do not disturb.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Xfce's own switch: /do-not-disturb of xfce4-notifyd's xfconf channel (ticket H-1179). While it is on,
 * xfce4-notifyd keeps notifications in its log without showing them. The object emits "changed" when the switch
 * changes.
 */

#ifndef CC_NOTIFICATIONS_H
#define CC_NOTIFICATIONS_H

#include <glib-object.h>

#define CC_TYPE_NOTIFICATIONS (cc_notifications_get_type ())
G_DECLARE_FINAL_TYPE (CcNotifications, cc_notifications, CC, NOTIFICATIONS, GObject)

CcNotifications *cc_notifications_new (void);

/* FALSE when xfconf cannot be reached. */
gboolean cc_notifications_available (CcNotifications *self);
gboolean cc_notifications_quiet (CcNotifications *self);
void cc_notifications_set_quiet (CcNotifications *self, gboolean quiet);

#endif
