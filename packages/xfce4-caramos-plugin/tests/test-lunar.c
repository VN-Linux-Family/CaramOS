/*
 * CaramOS Control Center for the Xfce panel: tests of the lunar calendar and the month grid.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <gio/gio.h>
#include <json-glib/json-glib.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "cc-lunar.h"
#include "cc-month.h"
#include "cc-today.h"
#include "test-helpers.h"

static GDate *
date_from_iso (const char *iso)
{
  int y, m, d;

  g_assert_cmpint (sscanf (iso, "%d-%d-%d", &y, &m, &d), ==, 3);
  return g_date_new_dmy (d, m, y);
}

/* The lunar date of DATE is DAY of the month of a line of lunar-months.tsv. */
static void
check_day (const char *line, const GDate *date, int day, int month, int year, int leap)
{
  CcLunarDate got = cc_lunar_date (g_date_get_day (date), g_date_get_month (date), g_date_get_year (date));

  if (got.day != day || got.month != month || got.year != year || got.leap != (leap != 0))
    g_error ("%s: day %d is %d/%d/%d leap %d", line, day, got.day, got.month, got.year, got.leap);
}

/* fixtures/lunar-months.tsv has the first day of every lunar month 1900-2199. The table that cc-lunar-table.c holds is
 * written by the same program (tools/lunar/lunar_table.py), and so are the copies of the Cinnamon edition and of the
 * Control Center in Python, whose tests read the same list: with each day right here, all of them agree. */
static void
test_lunar_months (void)
{
  char *path = g_build_filename (FIXTURES_DIR, "lunar-months.tsv", NULL);
  char *text = NULL, **lines;
  GError *error = NULL;
  GDate next;
  int count = 0;

  g_file_get_contents (path, &text, NULL, &error);
  g_assert_no_error (error);
  lines = g_strsplit (text, "\n", -1);
  g_date_clear (&next, 1);
  for (char **line = lines; *line != NULL; line++)
    {
      int y, m, d, year, month, leap, length;
      GDate date;

      if (**line == '#' || **line == '\0')
        continue;
      g_assert_cmpint (sscanf (*line, "%d-%d-%d\t%d\t%d\t%d\t%d", &y, &m, &d, &year, &month, &leap, &length), ==, 7);
      g_date_clear (&date, 1);
      g_date_set_dmy (&date, d, m, y);
      if (count > 0)
        g_assert_cmpint (g_date_compare (&date, &next), ==, 0); /* no day is left out */
      for (int day = 1; day <= length; day++)
        {
          check_day (*line, &date, day, month, year, leap);
          g_date_add_days (&date, 1);
        }
      next = date;
      count++;
    }
  /* 1900-01-01 .. the end of the lunar year 2199 */
  g_assert_cmpint (count, ==, 3712);
  g_strfreev (lines);
  g_free (text);
  g_free (path);
}

/* A person can page the calendar past the table: such a day has no lunar date and no text, and nothing is marked. */
static void
test_outside_the_table (void)
{
  static const int outside[][3] = { { 24, 1, 1800 }, { 31, 12, 1799 }, { 1, 1, 1 },    { 1, 1, 2201 },
                                    { 31, 12, 9999 }, { 29, 2, 2023 },  { 0, 1, 2026 }, { 1, 13, 2026 } };
  CcLunarDate first = cc_lunar_date (25, 1, 1800);

  g_assert_cmpint (first.day, ==, 1);
  g_assert_cmpint (first.month, ==, 1);
  g_assert_cmpint (first.year, ==, 1800);
  for (guint i = 0; i < G_N_ELEMENTS (outside); i++)
    {
      CcLunarDate got = cc_lunar_date (outside[i][0], outside[i][1], outside[i][2]);
      char *cell = cc_lunar_cell_text (got);
      char *name = cc_lunar_year_name (got.year); /* the header asks for the name of whatever year it gets */

      g_assert_cmpint (got.day, ==, 0);
      g_assert_cmpstr (cell, ==, "");
      g_assert_false (cc_lunar_marked (got));
      g_assert_nonnull (name);
      g_free (name);
      g_free (cell);
      if (g_date_valid_dmy (outside[i][0], outside[i][1], outside[i][2]))
        {
          GDate *date = g_date_new_dmy (outside[i][0], outside[i][1], outside[i][2]);
          char *vi = cc_lunar_text (date, "vi_VN.UTF-8"), *en = cc_lunar_text (date, "C");

          g_assert_cmpstr (vi, ==, "");
          g_assert_cmpstr (en, ==, "");
          g_free (vi);
          g_free (en);
          g_date_free (date);
        }
    }
}

static void
test_year_names (void)
{
  JsonParser *parser = load_json ("lunar.json");
  JsonObject *names = json_object_get_object_member (ROOT (parser), "year_names");
  int year;

  for (year = 1900; year <= 2100; year++)
    {
      char key[16];
      char *got;

      g_snprintf (key, sizeof key, "%d", year);
      got = cc_lunar_year_name (year);
      g_assert_cmpstr (got, ==, json_object_get_string_member (names, key));
      g_free (got);
    }
  {
    char *got = cc_lunar_year_name (2024);

    g_assert_cmpstr (got, ==, "Giáp Thìn");
    g_free (got);
  }
  g_object_unref (parser);
}

static void
check_text (const char *what, char *got, const char *want)
{
  if (g_strcmp0 (got, want) != 0)
    g_error ("%s: got '%s', want '%s'", what, got, want);
  g_free (got);
}

static void
test_texts_vi_en (void)
{
  JsonParser *parser = load_json ("lunar.json");
  JsonArray *texts = json_object_get_array_member (ROOT (parser), "texts");
  guint i;

  g_assert_cmpuint (json_array_get_length (texts), ==, 400);
  for (i = 0; i < json_array_get_length (texts); i++)
    {
      JsonObject *row = json_array_get_object_element (texts, i);
      const char *iso = json_object_get_string_member (row, "date");
      JsonObject *lt = json_object_get_object_member (row, "lunar_text");
      GDate *date = date_from_iso (iso);
      CcLunarDate l = cc_lunar_date (g_date_get_day (date), g_date_get_month (date), g_date_get_year (date));

      check_text (iso, cc_lunar_text (date, "vi_VN.UTF-8"), json_object_get_string_member (lt, "vi"));
      check_text (iso, cc_lunar_text (date, "en_US.UTF-8"), json_object_get_string_member (lt, "en"));
      check_text (iso, cc_lunar_cell_text (l), json_object_get_string_member (row, "cell_text"));
      g_assert_cmpint (cc_lunar_marked (l), ==, json_object_get_boolean_member (row, "marked"));
      check_text (iso, cc_vietnamese_date (date), json_object_get_string_member (row, "vietnamese_date"));
      check_text (iso, cc_vietnamese_day_and_month (date), json_object_get_string_member (row, "vietnamese_day_and_month"));
      g_date_free (date);
    }
  g_object_unref (parser);
}

static void
test_language (void)
{
  char *got;

  g_assert_true (cc_lunar_is_vietnamese ("vi"));
  g_assert_true (cc_lunar_is_vietnamese ("vi_VN.UTF-8"));
  g_assert_false (cc_lunar_is_vietnamese ("en_US.UTF-8"));
  g_assert_false (cc_lunar_is_vietnamese (""));
  g_assert_false (cc_lunar_is_vietnamese (NULL));

  /* LC_ALL beats LC_TIME beats LANG; an empty one is skipped; nothing set is "C". */
  g_setenv ("LANG", "en_US.UTF-8", TRUE);
  g_setenv ("LC_TIME", "vi_VN.UTF-8", TRUE);
  g_setenv ("LC_ALL", "fr_FR.UTF-8", TRUE);
  got = cc_lunar_time_language ();
  g_assert_cmpstr (got, ==, "fr_FR.UTF-8");
  g_free (got);
  g_setenv ("LC_ALL", "", TRUE);
  got = cc_lunar_time_language ();
  g_assert_cmpstr (got, ==, "vi_VN.UTF-8");
  g_free (got);
  g_unsetenv ("LC_TIME");
  got = cc_lunar_time_language ();
  g_assert_cmpstr (got, ==, "en_US.UTF-8");
  g_free (got);
  g_unsetenv ("LANG");
  g_unsetenv ("LC_ALL");
  got = cc_lunar_time_language ();
  g_assert_cmpstr (got, ==, "C");
  g_free (got);
}

static void
test_month_days (void)
{
  JsonParser *parser = load_json ("month.json");
  JsonArray *grids = json_object_get_array_member (ROOT (parser), "grids");
  guint i;

  g_assert_cmpuint (json_array_get_length (grids), ==, 264);
  for (i = 0; i < json_array_get_length (grids); i++)
    {
      JsonObject *grid = json_array_get_object_element (grids, i);
      JsonArray *want = json_object_get_array_member (grid, "days");
      GDate got[42];
      int n;

      cc_month_days (json_object_get_int_member (grid, "year"), json_object_get_int_member (grid, "month"),
                     json_object_get_int_member (grid, "first"), got);
      g_assert_cmpuint (json_array_get_length (want), ==, 42);
      for (n = 0; n < 42; n++)
        {
          JsonArray *ymd = json_array_get_array_element (want, n);

          g_assert_true (g_date_valid (&got[n]));
          g_assert_cmpint (g_date_get_year (&got[n]), ==, json_array_get_int_element (ymd, 0));
          g_assert_cmpint (g_date_get_month (&got[n]), ==, json_array_get_int_element (ymd, 1));
          g_assert_cmpint (g_date_get_day (&got[n]), ==, json_array_get_int_element (ymd, 2));
        }
    }
  g_object_unref (parser);
}

static void
test_shifted_wraps (void)
{
  JsonParser *parser = load_json ("month.json");
  JsonArray *shifts = json_object_get_array_member (ROOT (parser), "shifts");
  guint i;
  int y = 2026, m = 1;

  cc_month_shifted (&y, &m, -1);
  g_assert_cmpint (y, ==, 2025);
  g_assert_cmpint (m, ==, 12);
  y = 2026;
  m = 1;
  cc_month_shifted (&y, &m, 13);
  g_assert_cmpint (y, ==, 2027);
  g_assert_cmpint (m, ==, 2);
  for (i = 0; i < json_array_get_length (shifts); i++)
    {
      JsonObject *row = json_array_get_object_element (shifts, i);
      JsonArray *result = json_object_get_array_member (row, "result");

      y = json_object_get_int_member (row, "year");
      m = json_object_get_int_member (row, "month");
      cc_month_shifted (&y, &m, json_object_get_int_member (row, "by"));
      g_assert_cmpint (y, ==, json_array_get_int_element (result, 0));
      g_assert_cmpint (m, ==, json_array_get_int_element (result, 1));
    }
  g_object_unref (parser);
}

static void
test_week_start (void)
{
  JsonParser *parser = load_json ("month.json");
  JsonArray *rows = json_object_get_array_member (ROOT (parser), "week_start");
  guint i;
  int first;

  for (i = 0; i < json_array_get_length (rows); i++)
    {
      JsonObject *row = json_array_get_object_element (rows, i);
      JsonNode *result = json_object_get_member (row, "result");
      int want = JSON_NODE_HOLDS_NULL (result) ? -1 : (int) json_node_get_int (result);

      g_assert_cmpint (cc_month_week_start (json_object_get_string_member (row, "keywords")), ==, want);
    }
  g_assert_true (cc_month_weekend (0));
  g_assert_true (cc_month_weekend (6));
  g_assert_false (cc_month_weekend (3));

  /* Without a locale set up the process is in the C locale: Sunday first (glibc's C locale says 1 and 19971130). */
  first = cc_month_locale_week_start (FALSE);
  g_assert_true (first == 0 || first == 1);
  g_assert_cmpint (first, ==, 0);
  g_object_unref (parser);
}

/* today-1 (docs/xfce-plugin-spec-today.md, section 4): the two lines of "Hôm nay", as the Cinnamon applet writes them. */
static void
expect_today (const char *iso, const char *weekday, const char *language, const char *want_day, const char *want_lunar)
{
  int y, m, d;
  GDateTime *now;
  char *day, *lunar;

  g_assert_cmpint (sscanf (iso, "%d-%d-%d", &y, &m, &d), ==, 3);
  now = g_date_time_new_local (y, m, d, 10, 0, 0);
  cc_today_texts (now, weekday, language, &day, &lunar, NULL);
  g_assert_cmpstr (day, ==, want_day);
  g_assert_cmpstr (lunar, ==, want_lunar);
  g_free (day);
  g_free (lunar);
  g_date_time_unref (now);
}

static void
test_today_texts (void)
{
  int lunar_day = 0;
  GDateTime *now = g_date_time_new_local (2026, 12, 16, 0, 1, 0);
  char *day, *lunar;

  expect_today ("2026-12-16", NULL, "vi_VN", "Thứ Tư, 16/12", "8/11 âm lịch");
  expect_today ("2026-12-16", "full", "vi", "Thứ Tư, 16/12", "8/11 âm lịch");
  expect_today ("2026-12-16", "short", "vi_VN.UTF-8", "T4, 16/12", "8/11 âm lịch");
  expect_today ("2026-12-16", "abc", "vi_VN", "Thứ Tư, 16/12", "8/11 âm lịch"); /* unknown: full */
  expect_today ("2026-12-13", "full", "vi_VN", "Chủ nhật, 13/12", "5/11 âm lịch");
  expect_today ("2026-12-13", "short", "vi_VN", "CN, 13/12", "5/11 âm lịch");
  /* Mùng 1 and rằm by name; tháng Giêng and tháng Chạp. */
  expect_today ("2027-02-06", "full", "vi_VN", "Thứ Bảy, 6/2", "Mùng 1 tháng Giêng");
  expect_today ("2027-02-20", "full", "vi_VN", "Thứ Bảy, 20/2", "Rằm tháng Giêng");
  expect_today ("2027-01-08", "full", "vi_VN", "Thứ Sáu, 8/1", "Mùng 1 tháng Chạp");
  expect_today ("2027-01-22", "short", "vi_VN", "T6, 22/1", "Rằm tháng Chạp");
  /* The leap sixth month of 2025. */
  expect_today ("2025-07-25", "full", "vi_VN", "Thứ Sáu, 25/7", "Mùng 1 tháng 6 nhuận");
  expect_today ("2025-07-29", "full", "vi_VN", "Thứ Ba, 29/7", "5/6 nhuận âm lịch");
  /* Any other language: English, the month by name. */
  expect_today ("2026-12-16", "full", "en_US", "Wednesday, 16 Dec", "Lunar month 11, day 8");
  expect_today ("2026-12-16", "short", "C", "Wed, 16 Dec", "Lunar month 11, day 8");
  expect_today ("2026-12-13", "short", NULL, "Sun, 13 Dec", "Lunar month 11, day 5");
  expect_today ("2027-02-06", "full", "en_GB", "Saturday, 6 Feb", "Lunar month 1 begins");
  expect_today ("2027-01-22", "full", "en_GB", "Friday, 22 Jan", "Full moon, lunar month 12");
  expect_today ("2025-07-25", "full", "de_DE", "Friday, 25 Jul", "Lunar month 6 (leap) begins");
  expect_today ("2025-07-29", "full", "en_US", "Tuesday, 29 Jul", "Lunar month 6 (leap), day 5");

  /* Past the lunar table: the date alone, no lunar line. */
  expect_today ("2300-01-01", "full", "vi_VN", "Thứ Hai, 1/1", "");
  expect_today ("2300-01-01", "short", "en_US", "Mon, 1 Jan", "");

  cc_today_texts (now, "full", "vi_VN", &day, &lunar, &lunar_day);
  g_assert_cmpint (lunar_day, ==, 8);
  g_free (day);
  g_free (lunar);
  g_date_time_unref (now);
}

static void
test_today_moon_phase (void)
{
  g_assert_cmpfloat (cc_today_moon_phase (1), ==, 0);
  g_assert_cmpfloat_with_epsilon (cc_today_moon_phase (15), 0.474, 0.001);
  g_assert_cmpfloat_with_epsilon (cc_today_moon_phase (30), 0.982, 0.001);
  g_assert_cmpfloat (cc_today_moon_phase (0), ==, 0); /* no day yet: the new moon */
}

/* The pixel at X, Y of a 22 x 22 moon drawn on white: 'L' lit (warm yellow), 'D' dark (night blue), 'W' the white
 * left as it was. */
static char
moon_pixel (int lunar_day, int x, int y)
{
  cairo_surface_t *surface = cairo_image_surface_create (CAIRO_FORMAT_RGB24, 22, 22);
  cairo_t *cr = cairo_create (surface);
  guint32 pixel;
  int r, g, b;

  cairo_set_source_rgb (cr, 1, 1, 1);
  cairo_paint (cr);
  cc_today_draw_moon (cr, 22, 22, lunar_day);
  cairo_destroy (cr);
  cairo_surface_flush (surface);
  pixel = ((guint32 *) (gpointer) cairo_image_surface_get_data (surface))[y * cairo_image_surface_get_stride (surface) / 4 + x];
  cairo_surface_destroy (surface);
  r = (pixel >> 16) & 0xff;
  g = (pixel >> 8) & 0xff;
  b = pixel & 0xff;
  if (r > 240 && g > 240 && b > 240)
    return 'W';
  if (r > 200 && g > 160 && b < 140)
    return 'L';
  if (r < 100 && g < 110 && b < 140)
    return 'D';
  return '?';
}

static void
test_today_moon_drawing (void)
{
  /* Mùng 1: all dark; rằm: all lit. */
  g_assert_cmpint (moon_pixel (1, 11, 11), ==, 'D');
  g_assert_cmpint (moon_pixel (1, 6, 11), ==, 'D');
  g_assert_cmpint (moon_pixel (1, 16, 11), ==, 'D');
  g_assert_cmpint (moon_pixel (15, 11, 11), ==, 'L');
  g_assert_cmpint (moon_pixel (15, 6, 11), ==, 'L');
  g_assert_cmpint (moon_pixel (15, 16, 11), ==, 'L');
  /* Waxing (day 5, a crescent): lit on the right only; waning (day 25): on the left only. */
  g_assert_cmpint (moon_pixel (5, 18, 11), ==, 'L');
  g_assert_cmpint (moon_pixel (5, 11, 11), ==, 'D');
  g_assert_cmpint (moon_pixel (5, 4, 11), ==, 'D');
  g_assert_cmpint (moon_pixel (25, 4, 11), ==, 'L');
  g_assert_cmpint (moon_pixel (25, 18, 11), ==, 'D');
  /* Past the first quarter (day 11, gibbous): the middle lit, the left edge dark. */
  g_assert_cmpint (moon_pixel (11, 11, 11), ==, 'L');
  g_assert_cmpint (moon_pixel (11, 4, 11), ==, 'D');
  /* The crescent's SOURCE stays inside the moon: the corners keep what was under it. */
  for (int day = 1; day <= 30; day++)
    {
      g_assert_cmpint (moon_pixel (day, 0, 0), ==, 'W');
      g_assert_cmpint (moon_pixel (day, 21, 21), ==, 'W');
    }
}

int
main (int argc, char **argv)
{
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/lunar/months", test_lunar_months);
  g_test_add_func ("/lunar/outside-the-table", test_outside_the_table);
  g_test_add_func ("/lunar/year-names", test_year_names);
  g_test_add_func ("/lunar/texts-vi-en", test_texts_vi_en);
  g_test_add_func ("/lunar/language", test_language);
  g_test_add_func ("/today/texts", test_today_texts);
  g_test_add_func ("/today/moon-phase", test_today_moon_phase);
  g_test_add_func ("/today/moon-drawing", test_today_moon_drawing);
  g_test_add_func ("/month/days", test_month_days);
  g_test_add_func ("/month/shifted-wraps", test_shifted_wraps);
  g_test_add_func ("/month/week-start", test_week_start);
  return g_test_run ();
}
