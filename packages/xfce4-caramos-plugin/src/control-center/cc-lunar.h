/*
 * CaramOS Control Center for the Xfce panel: the Vietnamese lunar calendar.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * A port of lunar.py (itself the Cinnamon edition's calendar, after Ho Ngoc Duc's algorithm and Jean Meeus's
 * Astronomical Algorithms), computed for Vietnam's time zone (UTC+7). The floating point expressions keep the
 * order of the Python ones, so the results match bit for bit (the tests compare every day 1900-2100).
 * Nothing here needs GTK or a display.
  */

#ifndef CC_LUNAR_H
#define CC_LUNAR_H

#include <glib.h>

typedef struct
{
  int day, month, year;
  gboolean leap;
} CcLunarDate;

/* The lunar date of a Gregorian day (month 1-12). */
CcLunarDate cc_lunar_date (int day, int month, int year);

/* The year's name in the sixty-year cycle, such as "Giáp Thìn" for 2024. Free with g_free. */
char *cc_lunar_year_name (int year);

/* LANGUAGE starts with "vi" (NULL is not Vietnamese). */
gboolean cc_lunar_is_vietnamese (const char *language);

/* The language dates are written in: LC_ALL, else LC_TIME, else LANG (the first one that is not empty), else "C". */
char *cc_lunar_time_language (void);

/* "Âm lịch: mùng 5 tháng Giêng năm Bính Ngọ" in Vietnamese, else "Lunar calendar: day 5 of month 1, Bính Ngọ year". */
char *cc_lunar_text (GDate *date, const char *language);

/* The lunar day in the month grid: "1/10" on the first day of a lunar month, else the day. */
char *cc_lunar_cell_text (CcLunarDate lunar);

/* Mùng 1 and rằm, which are marked in red. */
gboolean cc_lunar_marked (CcLunarDate lunar);

/* "20 tháng 11 năm 2026" and "10 tháng 12". */
char *cc_vietnamese_date (GDate *date);
char *cc_vietnamese_day_and_month (GDate *date);

#endif
