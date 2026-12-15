/*
 * CaramOS Control Center for the Xfce panel: the Vietnamese lunar calendar.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <math.h>
#include <string.h>

#include "cc-lunar.h"

#define TIME_ZONE 7 /* Vietnam, hours east of UTC */

static const char *const CAN[] = { "Giáp", "Ất", "Bính", "Đinh", "Mậu", "Kỷ", "Canh", "Tân", "Nhâm", "Quý" };
static const char *const CHI[] = { "Tý", "Sửu", "Dần", "Mão", "Thìn", "Tỵ", "Ngọ", "Mùi", "Thân", "Dậu", "Tuất", "Hợi" };

/* Python's // on integers rounds toward minus infinity, C's / toward zero. */
static long
floor_div (long a, long b)
{
  long q = a / b;

  return (a % b != 0 && ((a < 0) != (b < 0))) ? q - 1 : q;
}

static long
floor_mod (long a, long b)
{
  return a - floor_div (a, b) * b;
}

static long
julian_day (long day, long month, long year)
{
  long a = floor_div (14 - month, 12);
  long y = year + 4800 - a;
  long m = month + 12 * a - 3;
  long jd = day + floor_div (153 * m + 2, 5) + 365 * y + floor_div (y, 4) - floor_div (y, 100) + floor_div (y, 400)
            - 32045;

  if (jd < 2299161)
    jd = day + floor_div (153 * m + 2, 5) + 365 * y + floor_div (y, 4) - 32083;
  return jd;
}

/* The Julian day of the k-th new moon after 1 January 1900. */
static double
new_moon (long k)
{
  double t = k / 1236.85;
  double t2 = t * t;
  double t3 = t2 * t;
  double dr = M_PI / 180;
  double jd1 = 2415020.75933 + 29.53058868 * k + 0.0001178 * t2 - 0.000000155 * t3;
  double m, mpr, f, c1, deltat;

  jd1 += 0.00033 * sin ((166.56 + 132.87 * t - 0.009173 * t2) * dr);
  m = 359.2242 + 29.10535608 * k - 0.0000333 * t2 - 0.00000347 * t3;
  mpr = 306.0253 + 385.81691806 * k + 0.0107306 * t2 + 0.00001236 * t3;
  f = 21.2964 + 390.67050646 * k - 0.0016528 * t2 - 0.00000239 * t3;
  c1 = (0.1734 - 0.000393 * t) * sin (m * dr) + 0.0021 * sin (2 * dr * m);
  c1 = c1 - 0.4068 * sin (mpr * dr) + 0.0161 * sin (dr * 2 * mpr);
  c1 = c1 - 0.0004 * sin (dr * 3 * mpr);
  c1 = c1 + 0.0104 * sin (dr * 2 * f) - 0.0051 * sin (dr * (m + mpr));
  c1 = c1 - 0.0074 * sin (dr * (m - mpr)) + 0.0004 * sin (dr * (2 * f + m));
  c1 = c1 - 0.0004 * sin (dr * (2 * f - m)) - 0.0006 * sin (dr * (2 * f + mpr));
  c1 = c1 + 0.0010 * sin (dr * (2 * f - mpr)) + 0.0005 * sin (dr * (2 * mpr + m));
  if (t < -11)
    deltat = 0.001 + 0.000839 * t + 0.0002261 * t2 - 0.00000845 * t3 - 0.000000081 * t * t3;
  else
    deltat = -0.000278 + 0.000265 * t + 0.000262 * t2;
  return jd1 + c1 - deltat;
}

/* The sun's longitude in radians, 0 to 2 pi. */
static double
sun_longitude (double jdn)
{
  double t = (jdn - 2451545.0) / 36525;
  double t2 = t * t;
  double dr = M_PI / 180;
  double m = 357.52910 + 35999.05030 * t - 0.0001559 * t2 - 0.00000048 * t * t2;
  double l0 = 280.46645 + 36000.76983 * t + 0.0003032 * t2;
  double dl = (1.914600 - 0.004817 * t - 0.000014 * t2) * sin (dr * m);
  double longitude;

  dl += (0.019993 - 0.000101 * t) * sin (dr * 2 * m) + 0.000290 * sin (dr * 3 * m);
  longitude = (l0 + dl) * dr;
  longitude -= M_PI * 2 * floor (longitude / (M_PI * 2));
  return longitude;
}

/* The major solar term (0-11) of the day, in Vietnam's time zone. */
static long
solar_term (long day_number)
{
  return (long) floor (sun_longitude (day_number - 0.5 - TIME_ZONE / 24.0) / M_PI * 6);
}

/* The day (Julian day number) of the k-th new moon, in Vietnam's time zone. */
static long
new_moon_day (long k)
{
  return (long) floor (new_moon (k) + 0.5 + TIME_ZONE / 24.0);
}

/* The first day of the 11th lunar month, the one with the winter solstice, around the end of YEAR. */
static long
lunar_month_11 (long year)
{
  long k = (long) floor ((julian_day (31, 12, year) - 2415021) / 29.530588853);
  long day = new_moon_day (k);

  return solar_term (day) >= 9 ? new_moon_day (k - 1) : day;
}

static long
leap_month_offset (long a11)
{
  long k = (long) floor ((a11 - 2415021.076998695) / 29.530588853 + 0.5);
  long i = 1;
  long arc = solar_term (new_moon_day (k + i));

  for (;;)
    {
      long last = arc;

      i++;
      arc = solar_term (new_moon_day (k + i));
      if (arc == last || i >= 14)
        return i - 1;
    }
}

CcLunarDate
cc_lunar_date (int day, int month, int year)
{
  long day_number = julian_day (day, month, year);
  long k = (long) floor ((day_number - 2415021.076998695) / 29.530588853);
  long month_start = new_moon_day (k + 1);
  long a11, b11, diff, lunar_month, lunar_year;
  gboolean leap = FALSE;
  CcLunarDate out;

  if (month_start > day_number)
    month_start = new_moon_day (k);
  a11 = lunar_month_11 (year);
  b11 = a11;
  if (a11 >= month_start)
    {
      lunar_year = year;
      a11 = lunar_month_11 (year - 1);
    }
  else
    {
      lunar_year = year + 1;
      b11 = lunar_month_11 (year + 1);
    }
  diff = (long) floor ((month_start - a11) / 29.0);
  lunar_month = diff + 11;
  if (b11 - a11 > 365)
    {
      long leap_diff = leap_month_offset (a11);

      if (diff >= leap_diff)
        {
          lunar_month = diff + 10;
          leap = diff == leap_diff;
        }
    }
  if (lunar_month > 12)
    lunar_month -= 12;
  if (lunar_month >= 11 && diff < 4)
    lunar_year -= 1;
  out.day = (int) (day_number - month_start + 1);
  out.month = (int) lunar_month;
  out.year = (int) lunar_year;
  out.leap = leap;
  return out;
}

char *
cc_lunar_year_name (int year)
{
  return g_strdup_printf ("%s %s", CAN[floor_mod (year + 6, 10)], CHI[floor_mod (year + 8, 12)]);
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
  char *year = cc_lunar_year_name (lunar.year);
  char *text;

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
