/*
 * CaramOS Control Center for the Xfce panel: the month grid.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * A port of month.py: the six weeks of the month the calendar shows, and the first day of the week of the locale.
 * Days of the week are numbered as GLib and JavaScript do: 0 Sunday to 6 Saturday.
  */

#ifndef CC_MONTH_H
#define CC_MONTH_H

#include <glib.h>

/* The first day of the week from the text of `locale -k first_weekday week-1stday`, as GtkCalendar computes it;
 * -1 when the text does not say. */
int cc_month_week_start (const char *locale_keywords);

/* The first day of the week of the process's locale (LC_TIME), read with nl_langinfo, which does not block; Monday
 * for VIETNAMESE and Sunday otherwise when the locale does not say. */
int cc_month_locale_week_start (gboolean vietnamese);

/* The 42 days of the grid: the weeks of the month, from the week of its 1st, FIRST_DAY being 0 Sunday or 1 Monday. */
void cc_month_days (int year, int month, int first_day, GDate out[42]);

/* YEAR and MONTH (1-12) moved by MONTHS (earlier when negative). */
void cc_month_shifted (int *year, int *month, int months);

/* Saturday and Sunday, which are written in bold. */
gboolean cc_month_weekend (int weekday);

#endif
