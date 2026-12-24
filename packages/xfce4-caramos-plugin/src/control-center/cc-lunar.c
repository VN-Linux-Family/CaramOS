/*
 * CaramOS Control Center for the Xfce panel: the Vietnamese lunar calendar.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <string.h>

#include "cc-lunar.h"
#include "cc-lunar-table.h"

CcLunarDate
cc_lunar_date (int day, int month, int year)
{
  struct cc_lunar_day found = { 0, 0, 0, false };

  cc_lunar_table_find (year, month, day, &found);
  return (CcLunarDate) { found.day, found.month, found.year, found.leap };
}

char *
cc_lunar_year_name (int year)
{
  static const char *const stems[10] = { "Giáp", "Ất", "Bính", "Đinh", "Mậu", "Kỷ", "Canh", "Tân", "Nhâm", "Quý" };
  static const char *const branches[12] = { "Tý", "Sửu", "Dần", "Mão", "Thìn", "Tỵ",
                                            "Ngọ", "Mùi", "Thân", "Dậu", "Tuất", "Hợi" };
  int place = (year - 4) % 60; /* in the cycle of sixty years: the year 4 is Giáp Tý */

  if (place < 0)
    place += 60;
  return g_strconcat (stems[place % 10], " ", branches[place % 12], NULL);
}

gboolean
cc_lunar_is_vietnamese (const char *language)
{
  return language != NULL && g_str_has_prefix (language, "vi");
}

char *
cc_lunar_time_language (void)
{
  static const char *const keys[] = { "LC_ALL", "LC_TIME", "LANG" };
  guint i;

  for (i = 0; i < G_N_ELEMENTS (keys); i++)
    {
      const char *value = g_getenv (keys[i]);

      if (value != NULL && *value != '\0')
        return g_strdup (value);
    }
  return g_strdup ("C");
}

char *
cc_lunar_text (GDate *date, const char *language)
{
  CcLunarDate lunar = cc_lunar_date (g_date_get_day (date), g_date_get_month (date), g_date_get_year (date));
  char *year, *text;

  if (lunar.day == 0)
    return g_strdup ("");
  year = cc_lunar_year_name (lunar.year);
  if (cc_lunar_is_vietnamese (language))
    {
      char *day = lunar.day <= 10 ? g_strdup_printf ("mùng %d", lunar.day) : g_strdup_printf ("%d", lunar.day);
      char *month = lunar.month == 1 ? g_strdup ("Giêng")
                    : lunar.month == 12 ? g_strdup ("Chạp") : g_strdup_printf ("%d", lunar.month);

      text = g_strdup_printf ("Âm lịch: %s tháng %s%s năm %s", day, month, lunar.leap ? " nhuận" : "", year);
      g_free (day);
      g_free (month);
    }
  else
    text = g_strdup_printf ("Lunar calendar: day %d of month %d%s, %s year", lunar.day, lunar.month,
                            lunar.leap ? " (leap)" : "", year);
  g_free (year);
  return text;
}

char *
cc_lunar_cell_text (CcLunarDate lunar)
{
  if (lunar.day == 0)
    return g_strdup ("");
  return lunar.day == 1 ? g_strdup_printf ("1/%d", lunar.month) : g_strdup_printf ("%d", lunar.day);
}

gboolean
cc_lunar_marked (CcLunarDate lunar)
{
  return lunar.day == 1 || lunar.day == 15;
}

char *
cc_vietnamese_day_and_month (GDate *date)
{
  return g_strdup_printf ("%d tháng %d", g_date_get_day (date), g_date_get_month (date));
}

char *
cc_vietnamese_date (GDate *date)
{
  return g_strdup_printf ("%d tháng %d năm %d", g_date_get_day (date), g_date_get_month (date),
                          g_date_get_year (date));
}
