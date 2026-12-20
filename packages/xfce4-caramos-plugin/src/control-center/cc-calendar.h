/*
 * CaramOS Control Center for the Xfce panel: the clock's calendar.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Port of calendar_popup.py: the calendar with lunar dates (ticket H-1178), as CaramOS Cinnamon shows it. Today at
 * the top with its lunar date, then the month, where every day has its lunar day under it, smaller and lighter; "1/10"
 * on the first day of a lunar month; the 1st and the 15th of a lunar month in red. A card like the Control Center's,
 * above the clock. The arrows, the mouse wheel and the Page Up/Down keys change the month; today at the top shows
 * this month again.
 */

#ifndef CC_CALENDAR_H
#define CC_CALENDAR_H

#include "cc-appearance.h"
#include "cc-popupbase.h"

G_BEGIN_DECLS

#define CC_CALENDAR_CARD_WIDTH 296 /* style.css: seven 38 px days in the 12 px sides of the Control Center's card */
#define CC_CALENDAR_TIME_SETTINGS "time-admin" /* Date and Time of gnome-system-tools, in Mint's Xfce edition */

#define CC_TYPE_CALENDAR (cc_calendar_get_type ())
G_DECLARE_FINAL_TYPE (CcCalendar, cc_calendar, CC, CALENDAR, CcCardPopup)

/* The calendar keeps a reference to APPEARANCE (it asks it for the dark look each time it opens). */
CcCalendar *cc_calendar_new (CcAppearance *appearance);

/* Shows the month MONTH (1-12) of YEAR. */
void cc_calendar_show_month (CcCalendar *calendar, int year, int month);

/* The month shown now (for tests). */
void cc_calendar_shown (CcCalendar *calendar, int *year, int *month);

G_END_DECLS

#endif
