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

#ifndef FIXTURES_DIR
#error "the tests Makefile passes -DFIXTURES_DIR"
#endif

static JsonParser *
load_json (const char *name)
{
  char *path = g_build_filename (FIXTURES_DIR, name, NULL);
  GError *error = NULL;
  JsonParser *parser = json_parser_new ();

  if (!json_parser_load_from_file (parser, path, &error))
    g_error ("%s: %s", path, error->message);
  g_free (path);
  return parser;
}

#define ROOT(parser) json_node_get_object (json_parser_get_root (parser))

static GDate *
date_from_iso (const char *iso)
{
  int y, m, d;

  g_assert_cmpint (sscanf (iso, "%d-%d-%d", &y, &m, &d), ==, 3);
  return g_date_new_dmy (d, m, y);
}

static void
test_lunar_all_days (void)
{
  char *path = g_build_filename (FIXTURES_DIR, "lunar.csv.gz", NULL);
  GFile *file = g_file_new_for_path (path);
  GError *error = NULL;
  GFileInputStream *raw = g_file_read (file, NULL, &error);
  GZlibDecompressor *gunzip = g_zlib_decompressor_new (G_ZLIB_COMPRESSOR_FORMAT_GZIP);
  GInputStream *plain;
  GDataInputStream *lines;
  char *line;
  int count = 0;

  g_assert_no_error (error);
  plain = g_converter_input_stream_new (G_INPUT_STREAM (raw), G_CONVERTER (gunzip));
  lines = g_data_input_stream_new (plain);
  while ((line = g_data_input_stream_read_line_utf8 (lines, NULL, NULL, &error)) != NULL)
    {
      int y, m, d, ld, lm, ly, leap;
      CcLunarDate got;

      g_assert_cmpint (sscanf (line, "%d-%d-%d,%d,%d,%d,%d", &y, &m, &d, &ld, &lm, &ly, &leap), ==, 7);
      got = cc_lunar_date (d, m, y);
      if (got.day != ld || got.month != lm || got.year != ly || got.leap != (leap != 0))
        g_error ("%s: got %d/%d/%d leap %d, want %d/%d/%d leap %d", line, got.day, got.month, got.year, got.leap, ld,
                 lm, ly, leap);
      count++;
      g_free (line);
    }
  g_assert_no_error (error);
  /* 1900-01-01 .. 2100-12-31 */
  g_assert_cmpint (count, ==, 73414);
  g_object_unref (lines);
  g_object_unref (plain);
  g_object_unref (gunzip);
  g_object_unref (raw);
  g_object_unref (file);
  g_free (path);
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

int
main (int argc, char **argv)
{
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/lunar/all-days", test_lunar_all_days);
  g_test_add_func ("/lunar/year-names", test_year_names);
  g_test_add_func ("/lunar/texts-vi-en", test_texts_vi_en);
  g_test_add_func ("/lunar/language", test_language);
  g_test_add_func ("/month/days", test_month_days);
  g_test_add_func ("/month/shifted-wraps", test_shifted_wraps);
  g_test_add_func ("/month/week-start", test_week_start);
  return g_test_run ();
}
