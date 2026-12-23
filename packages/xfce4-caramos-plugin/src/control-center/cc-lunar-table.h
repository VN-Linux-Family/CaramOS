/* SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright (C) 2026 Vietnam Linux Family
 *
 * The Vietnamese lunar date of a Gregorian day, for the lunar years 1800-2199. Plain C: cc-lunar.c has the words.
 */

#ifndef CC_LUNAR_TABLE_H
#define CC_LUNAR_TABLE_H

#include <stdbool.h>

struct cc_lunar_day
{
  int day, month, year;
  bool leap; /* a leap month has the number of the month before it */
};

/* Months count from 1. Returns false, and leaves *RESULT alone, for no such day or one outside the table. */
bool cc_lunar_table_find (int year, int month, int day, struct cc_lunar_day *result);

#endif
