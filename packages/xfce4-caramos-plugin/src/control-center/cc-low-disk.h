/*
 * CaramOS Control Center for the Xfce panel: a warning before the disk is full.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Cinnamon's settings daemon warns when the disk is nearly full; nothing on Xfce did, and work was lost when a program
 * could not save. Once a minute this looks at the drive of the system, and at the one of the home folder when that is
 * another, with the limits Cinnamon has: less than 5 % and less than 1 GB free. The notice has a button for the program
 * that shows what takes the room, and one for the trash.
 */

#ifndef CC_LOW_DISK_H
#define CC_LOW_DISK_H

#include <gio/gio.h>

/* What was told about one drive; all zero at first. */
typedef struct
{
  gint64 told_at;    /* monotonic time, 0 before the first notice */
  guint64 told_free; /* what was free then; G_MAXUINT64 once there was room again */
} CcLowDiskState;

/* Whether to warn now, NOW being a monotonic time: at the first look with too little room, then at most every ten
 * minutes, and only when another hundredth of the drive is gone or when there was room again in between. */
gboolean cc_low_disk_should_tell (CcLowDiskState *state, guint64 size, guint64 free, gint64 now);

/* The text of the notice, for the caller to free. */
char *cc_low_disk_text (guint64 free, gboolean home);

/* Does what a button of the notice says: "usage" or "trash". */
void cc_low_disk_action (const char *action);

/* The watch goes on until the object is gone. */
GObject *cc_low_disk_new (void);

#endif
