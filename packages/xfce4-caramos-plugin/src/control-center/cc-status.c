/*
 * CaramOS Control Center for the Xfce panel: what the status button shows, as CaramOS Looks sets it.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-status.h.
 */

#include <string.h>

#include "cc-lunar.h"
#include "cc-status.h"

const char *const CC_STATUS_BLUETOOTH_WORDS[] = { "never", "on", "connected", NULL };
const char *const CC_STATUS_ACTIVE_WORDS[] = { "active", "never", NULL };
const char *const CC_STATUS_BATTERY_PERCENT_WORDS[] = { "always", "low", "never", "only", NULL };
const char *const CC_STATUS_BATTERY_CHARGING_WORDS[] = { "icon", "green", "bolt", "green_bolt", NULL };
const char *const CC_STATUS_BATTERY_LOW_WORDS[] = { "none", "orange", "red", NULL };
const char *const CC_STATUS_NOTIFY_COUNT_WORDS[] = { "none", "number", "pill", "bell", NULL };
const char *const CC_STATUS_CHUNKS_WORDS[] = { "one", "groups", "each", NULL };
const char *const CC_STATUS_TIME_WORDS[] = { "auto", "keep", "hide", NULL };

gboolean
cc_status_time_shown (guint mode, gboolean date_pill, gboolean caramos_clock)
{
  switch (mode)
    {
    case CC_STATUS_TIME_KEEP:
      return TRUE;
    case CC_STATUS_TIME_HIDE:
      return FALSE;
    default:
      return date_pill && !caramos_clock;
    }
}
const char *const CC_CLOCK_LUNAR_WORDS[] = { "none", "short", "long", NULL };

guint
cc_status_word (const char *const *words, const char *value)
{
  for (guint i = 0; value != NULL && words[i] != NULL; i++)
    if (strcmp (words[i], value) == 0)
      return i;
  return 0;
}

guint
cc_status_low_at (gint64 value)
{
  return value >= CC_STATUS_LOW_AT_MIN && value <= CC_STATUS_LOW_AT_MAX ? (guint) value : CC_STATUS_LOW_AT_DEFAULT;
}

void
cc_battery_view (const CcBattery *battery, CcStatusBatteryPercent percent, CcStatusCharging charging,
                 CcStatusLow low, guint low_at, CcBatteryView *view)
{
  const char *icon = battery->icon != NULL && *battery->icon != '\0' ? battery->icon : "battery-full-symbolic";
  gboolean weak = battery->present && battery->percentage < low_at && !battery->charging;
  gboolean green = charging == CC_STATUS_CHARGING_GREEN || charging == CC_STATUS_CHARGING_GREEN_BOLT;
  gboolean bolt = charging == CC_STATUS_CHARGING_BOLT || charging == CC_STATUS_CHARGING_GREEN_BOLT;

  memset (view, 0, sizeof (*view));
  view->box = battery->present;
  view->icon = percent != CC_STATUS_BATTERY_PERCENT_ONLY;
  switch (percent)
    {
    case CC_STATUS_BATTERY_PERCENT_LOW:
      view->label = battery->percentage < low_at || battery->charging;
      break;
    case CC_STATUS_BATTERY_PERCENT_NEVER:
      view->label = FALSE;
      break;
    default:
      view->label = TRUE;
      break;
    }
  view->bolt = bolt && battery->charging;
  view->charging = green && battery->charging;
  if (view->bolt)
    {
      /* "battery-good-charging-symbolic" -> "battery-good-symbolic": the bolt is the small one after the number. */
      const char *dash = strstr (icon, "-charging");

      if (dash != NULL)
        {
          char *head = g_strndup (icon, dash - icon);

          view->icon_name = g_strconcat (head, dash + strlen ("-charging"), NULL);
          g_free (head);
        }
    }
  if (view->icon_name == NULL)
    view->icon_name = g_strdup (icon);
  if (low == CC_STATUS_LOW_RED && weak && battery->percentage < low_at / 2.0)
    view->critical = TRUE;
  else if (low != CC_STATUS_LOW_NONE && weak)
    view->low = TRUE;
}

/* FORMAT without line breaks; NULL when it is no clock-format (empty, too long). */
static char *
clean_format (const char *format)
{
  GString *clean;

  if (format == NULL || !g_utf8_validate (format, -1, NULL) || g_utf8_strlen (format, -1) > CC_CLOCK_FORMAT_MAX)
    return NULL;
  clean = g_string_new (NULL);
  for (const char *c = format; *c != '\0'; c++)
    if (*c != '\n' && *c != '\r')
      g_string_append_c (clean, *c);
  if (clean->len == 0)
    {
      g_string_free (clean, TRUE);
      return NULL;
    }
  return g_string_free (clean, FALSE);
}

static char *
lunar_words (CcLunarDate date, CcClockLunar lunar, const char *language)
{
  gboolean vietnamese = cc_lunar_is_vietnamese (language);
  char *day, *month, *text;

  if (lunar == CC_CLOCK_LUNAR_SHORT)
    return vietnamese ? g_strdup_printf ("%d/%d âm", date.day, date.month)
                      : g_strdup_printf ("%d/%d", date.day, date.month);
  if (!vietnamese)
    return g_strdup_printf ("day %d of month %d%s", date.day, date.month, date.leap ? " (leap)" : "");
  /* The lunar line of the tooltip without its year (cc_lunar_text). */
  day = date.day <= 10 ? g_strdup_printf ("mùng %d", date.day) : g_strdup_printf ("%d", date.day);
  month = date.month == 1 ? g_strdup ("Giêng") : date.month == 12 ? g_strdup ("Chạp") : g_strdup_printf ("%d", date.month);
  text = g_strdup_printf ("%s tháng %s%s", day, month, date.leap ? " nhuận" : "");
  g_free (day);
  g_free (month);
  return text;
}

void
cc_clock_texts (GDateTime *now, const char *format, CcClockLunar lunar, const char *language,
                const char *time_language, char **time, char **lunar_text, gboolean *mark)
{
  char *clean = clean_format (format);
  CcLunarDate date = cc_lunar_date (g_date_time_get_day_of_month (now), g_date_time_get_month (now),
                                    g_date_time_get_year (now));

  *time = clean != NULL ? g_date_time_format (now, clean) : NULL;
  if (*time == NULL || **time == '\0')
    {
      g_free (*time);
      *time = cc_time_label (now, time_language);
    }
  g_free (clean);
  *lunar_text = lunar == CC_CLOCK_LUNAR_NONE || date.day == 0 ? NULL : lunar_words (date, lunar, language);
  *mark = lunar != CC_CLOCK_LUNAR_NONE && cc_lunar_marked (date);
}

/* WORD has a conversion with one of LETTERS ("%H", "%-d", "%OH"...); "%%" is a percent sign. */
static gboolean
has_conversion (const char *word, const char *letters)
{
  for (const char *c = strchr (word, '%'); c != NULL; c = strchr (c, '%'))
    {
      c++;
      if (*c == '%')
        {
          c++;
          continue;
        }
      while (*c != '\0' && strchr ("-_0^#", *c) != NULL)
        c++;
      if (*c == 'O' || *c == 'E')
        c++;
      if (*c != '\0' && strchr (letters, *c) != NULL)
        return TRUE;
    }
  return FALSE;
}

#define TIME_LETTERS "HIklMSpPrRTX"
#define DATE_LETTERS "aAbBcdeFhjmuwxyYD"

char *
cc_clock_vertical_format (const char *format)
{
  char *clean = clean_format (format);
  GPtrArray *lines;
  gboolean date = FALSE;
  char **words;
  char *vertical;

  if (clean == NULL)
    return g_strdup ("%H:%M%n%d/%m");
  lines = g_ptr_array_new ();
  words = g_strsplit_set (clean, " \t", -1);
  for (char **word = words; *word != NULL; word++)
    if (**word == '\0')
      continue;
    else if (has_conversion (*word, TIME_LETTERS))
      g_ptr_array_add (lines, *word);
    else
      date = date || has_conversion (*word, DATE_LETTERS);
  if (date)
    g_ptr_array_add (lines, (gpointer) "%d/%m");
  g_ptr_array_add (lines, NULL);
  vertical = lines->len > 1 ? g_strjoinv ("%n", (char **) lines->pdata) : g_strdup (clean);
  g_ptr_array_free (lines, TRUE);
  g_strfreev (words);
  g_free (clean);
  return vertical;
}

void
cc_battery_view_clear (CcBatteryView *view)
{
  g_clear_pointer (&view->icon_name, g_free);
}

gboolean
cc_status_bluetooth_shown (CcStatusBluetooth setting, gboolean powered, gboolean any_connected)
{
  switch (setting)
    {
    case CC_STATUS_BLUETOOTH_ON:
      return powered;
    case CC_STATUS_BLUETOOTH_CONNECTED:
      return powered && any_connected;
    default:
      return FALSE;
    }
}
