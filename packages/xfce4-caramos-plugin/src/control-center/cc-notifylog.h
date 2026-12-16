/*
 * CaramOS Control Center for the Xfce panel: how many notifications are unread.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * xfce4-notifyd 0.9 (Ubuntu 24.04) keeps its log in $XDG_CACHE_HOME/xfce4/notifyd/log.sqlite, with an is_read column,
 * and offers it on the session bus: org.xfce.Notifyd.Log at /org/xfce/Notifyd of the name org.xfce.Notifyd, with
 * List (only_unread), MarkAllRead and the signals RowAdded, RowChanged, RowDeleted, Truncated and Cleared. The object
 * asks the daemon, not the file: no SQLite in the panel, no polling, and no call blocks the panel (every call is
 * asynchronous and never starts the daemon). It logs only while its settings say so (/notification-log of the
 * xfce4-notifyd channel; CaramOS Looks turns it on).
 *
 * Nothing happens until cc_notify_log_set_active (TRUE): most looks never show the count. "changed" is emitted when
 * the count changes.
 */

#ifndef CC_NOTIFYLOG_H
#define CC_NOTIFYLOG_H

#include <gio/gio.h>

#define CC_NOTIFY_LOG_NAME "org.xfce.Notifyd"
#define CC_NOTIFY_LOG_PATH "/org/xfce/Notifyd"
#define CC_NOTIFY_LOG_INTERFACE "org.xfce.Notifyd.Log"
/* Counted up to this many; the button shows "99+" past 99 anyway. */
#define CC_NOTIFY_LOG_LIMIT 1000

#define CC_TYPE_NOTIFY_LOG (cc_notify_log_get_type ())
G_DECLARE_FINAL_TYPE (CcNotifyLog, cc_notify_log, CC, NOTIFY_LOG, GObject)

CcNotifyLog *cc_notify_log_new (void);

/* Starts (or stops) following the daemon. Stopped, the count is 0. */
void cc_notify_log_set_active (CcNotifyLog *self, gboolean active);
gboolean cc_notify_log_active (CcNotifyLog *self);

guint cc_notify_log_unread (CcNotifyLog *self);

/* Marks every entry read (the daemon then says so, and the count follows). */
void cc_notify_log_mark_all_read (CcNotifyLog *self);

#endif
