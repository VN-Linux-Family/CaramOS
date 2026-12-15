/*
 * CaramOS Control Center for the Xfce panel: the month grid.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#define _GNU_SOURCE
#include <langinfo.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "cc-month.h"

#define SUNDAY 0
#define MONDAY 1
#define WEEKS 6 /* always six rows, as GtkCalendar and Cinnamon's calendar */

/* _NL_TIME_WEEK_1STDAY: the date of a day that starts a week, 30 November 1997 a Sunday, 1 December a Monday. */
static int
week_origin (unsigned int date)
{
  if (date == 19971130)
    return SUNDAY;
  if (date == 19971201)
    return MONDAY;
  return -1;
}

/* The value of KEY in a `locale -k` text: a line "KEY=VALUE" with no blanks in VALUE (month.py's regex). The result
 * is a newly allocated string, NULL when there is no such line. */
static char *
keyword_value (const char *text, const char *key)
{
  gchar **lines = g_strsplit (text, "\n", -1);
  char *found = NULL;
  gsize length = strlen (key);
  int i;

  for (i = 0; lines[i] != NULL && found == NULL; i++)
    {
      const char *line = lines[i];
      const char *value;
      const char *p;

      if (strncmp (line, key, length) != 0 || line[length] != '=')
        continue;
      value = line + length + 1;
      if (*value == '\0')
        continue;
      for (p = value; *p != '\0'; p++)
        if (g_ascii_isspace (*p))
          break;
      if (*p == '\0')
        found = g_strdup (value);
    }
  g_strfreev (lines);
  return found;
}

static int
start_from (const char *first_text, int origin)
{
  const char *p;
  long first;

  if (origin < 0 || first_text == NULL || *first_text == '\0')
    return -1;
  for (p = first_text; *p != '\0'; p++)
    if (!g_ascii_isdigit (*p))
      return -1;
  first = strtol (first_text, NULL, 10);
  if (first < 1 || first > 7)
    return -1;
  return (origin + (int) first - 1) % 7;
}

int
cc_month_week_start (const char *locale_keywords)
{
  char *week = keyword_value (locale_keywords, "week-1stday");
  char *first = keyword_value (locale_keywords, "first_weekday");
  int origin = -1;
  int result;

  if (week != NULL && strlen (week) == 8 && strspn (week, "0123456789") == 8)
    origin = week_origin ((unsigned int) strtoul (week, NULL, 10));
  result = start_from (first, origin);
  g_free (week);
  g_free (first);
  return result;
}

int
cc_month_locale_week_start (gboolean vietnamese)
{
  /* The same two values `locale -k first_weekday week-1stday` prints, from the locale the process has set up: the
   * panel must not spawn `locale` and wait for it. first_weekday is a byte, week-1stday a 32-bit word that
   * nl_langinfo returns as if it were a pointer. */
  const char *first = nl_langinfo (_NL_TIME_FIRST_WEEKDAY);
  unsigned int week = (unsigned int) (uintptr_t) nl_langinfo (_NL_TIME_WEEK_1STDAY);
  int origin = week_origin (week);
  int found = -1;

  if (first != NULL && origin >= 0 && (unsigned char) first[0] >= 1 && (unsigned char) first[0] <= 7)
    found = (origin + (unsigned char) first[0] - 1) % 7;
  if (found >= 0)
    return found;
  return vietnamese ? MONDAY : SUNDAY;
}

void
cc_month_days (int year, int month, int first_day, GDate out[42])
{
  GDate first;
  int weekday, offset;
  guint32 start;

  g_date_clear (&first, 1);
  g_date_set_dmy (&first, 1, month, year);
  weekday = g_date_get_weekday (&first) % 7; /* GLib: Monday 1 .. Sunday 7 */
  start = g_date_get_julian (&first) - (guint32) (((weekday - first_day) % 7 + 7) % 7);
  for (offset = 0; offset < 7 * WEEKS; offset++)
    {
      g_date_clear (&out[offset], 1);
      g_date_set_julian (&out[offset], start + offset);
    }
}

void
cc_month_shifted (int *year, int *month, int months)
{
  long index = (long) *year * 12 + (*month - 1) + months;
  long q = index / 12;
  long r = index % 12;

  if (r < 0)
    {
      r += 12;
      q -= 1;
    }
  *year = (int) q;
  *month = (int) r + 1;
}

gboolean
cc_month_weekend (int weekday)
{
  return weekday == SUNDAY || weekday == 6;
}
