/*
 * CaramOS Control Center for the Xfce panel: tests of the status settings of CaramOS Looks (cc-status.h).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * caramos-looks' docs/xfce-plugin-spec-status.md, section 5: the battery part for 100 %, 15 % (low), 8 % (under half
 * the low level), 50 % charging and no battery, under each setting; and unknown values give the defaults.
 * docs/xfce-plugin-spec-clock.md, section 3: the clock's text (cc_clock_texts). No display.
 */

#include <string.h>

#include "cc-lunar.h"
#include "cc-status.h"

static CcBattery
battery (gboolean present, double percentage, gboolean charging, const char *icon)
{
  CcBattery b = { 0 };

  b.present = present;
  b.percentage = percentage;
  b.charging = charging;
  b.icon = (char *) icon;
  return b;
}

typedef struct
{
  gboolean box, icon, label, bolt, charging, low, critical;
  const char *icon_name;
} Expected;

static void
check (const CcBattery *b, const char *percent, const char *charging, const char *low, gint64 low_at,
       const Expected *expected)
{
  CcBatteryView view;

  cc_battery_view (b, cc_status_word (CC_STATUS_BATTERY_PERCENT_WORDS, percent),
                   cc_status_word (CC_STATUS_BATTERY_CHARGING_WORDS, charging),
                   cc_status_word (CC_STATUS_BATTERY_LOW_WORDS, low), cc_status_low_at (low_at), &view);
  g_assert_cmpint (view.box, ==, expected->box);
  g_assert_cmpint (view.icon, ==, expected->icon);
  g_assert_cmpint (view.label, ==, expected->label);
  g_assert_cmpint (view.bolt, ==, expected->bolt);
  g_assert_cmpint (view.charging, ==, expected->charging);
  g_assert_cmpint (view.low, ==, expected->low);
  g_assert_cmpint (view.critical, ==, expected->critical);
  g_assert_cmpstr (view.icon_name, ==, expected->icon_name);
  cc_battery_view_clear (&view);
  g_assert_null (view.icon_name);
}

/* No setting at all (NULL: the property is missing): the button as before status-1, whatever the battery. */
static void
test_defaults (void)
{
  CcBattery full = battery (TRUE, 100, FALSE, "battery-full-symbolic");
  CcBattery low = battery (TRUE, 15, FALSE, "battery-low-symbolic");
  CcBattery empty = battery (TRUE, 8, FALSE, "battery-caution-symbolic");
  CcBattery charging = battery (TRUE, 50, TRUE, "battery-good-charging-symbolic");
  CcBattery none = battery (FALSE, 0, FALSE, "battery-missing-symbolic");

  check (&full, NULL, NULL, NULL, 0, &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
  check (&low, NULL, NULL, NULL, 0, &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-low-symbolic" });
  check (&empty, NULL, NULL, NULL, 0,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-caution-symbolic" });
  check (&charging, NULL, NULL, NULL, 0,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-good-charging-symbolic" });
  check (&none, NULL, NULL, NULL, 0,
         &(Expected){ FALSE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-missing-symbolic" });
}

/* The look the spec's VM test uses: battery-low = red, battery-charging = green_bolt. */
static void
test_red_green_bolt (void)
{
  CcBattery full = battery (TRUE, 100, FALSE, "battery-full-symbolic");
  CcBattery low = battery (TRUE, 15, FALSE, "battery-low-symbolic");
  CcBattery empty = battery (TRUE, 8, FALSE, "battery-caution-symbolic");
  CcBattery charging = battery (TRUE, 50, TRUE, "battery-good-charging-symbolic");
  CcBattery charging_low = battery (TRUE, 5, TRUE, "battery-caution-charging-symbolic");
  CcBattery none = battery (FALSE, 0, FALSE, NULL);

  check (&full, "always", "green_bolt", "red", 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
  check (&low, "always", "green_bolt", "red", 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, TRUE, FALSE, "battery-low-symbolic" });
  check (&empty, "always", "green_bolt", "red", 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, TRUE, "battery-caution-symbolic" });
  /* Charging: green and the small bolt; the icon without its own bolt. */
  check (&charging, "always", "green_bolt", "red", 20,
         &(Expected){ TRUE, TRUE, TRUE, TRUE, TRUE, FALSE, FALSE, "battery-good-symbolic" });
  /* Charging is never low. */
  check (&charging_low, "always", "green_bolt", "red", 20,
         &(Expected){ TRUE, TRUE, TRUE, TRUE, TRUE, FALSE, FALSE, "battery-caution-symbolic" });
  check (&none, "always", "green_bolt", "red", 20,
         &(Expected){ FALSE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
}

static void
test_each_setting (void)
{
  CcBattery full = battery (TRUE, 100, FALSE, "battery-full-symbolic");
  CcBattery low = battery (TRUE, 15, FALSE, "battery-low-symbolic");
  CcBattery empty = battery (TRUE, 8, FALSE, "battery-caution-symbolic");
  CcBattery charging = battery (TRUE, 50, TRUE, "battery-good-charging-symbolic");

  /* battery-percent = low: the number only when low or charging. */
  check (&full, "low", NULL, NULL, 20, &(Expected){ TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
  check (&low, "low", NULL, NULL, 20, &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-low-symbolic" });
  check (&charging, "low", NULL, NULL, 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-good-charging-symbolic" });
  /* never: the icon alone; only: the number alone. */
  check (&low, "never", NULL, NULL, 20, &(Expected){ TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, FALSE, "battery-low-symbolic" });
  check (&full, "only", NULL, NULL, 20, &(Expected){ TRUE, FALSE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
  /* green: the class, the icon keeps its bolt; bolt: the small bolt, no class. */
  check (&charging, NULL, "green", NULL, 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, TRUE, FALSE, FALSE, "battery-good-charging-symbolic" });
  check (&charging, NULL, "bolt", NULL, 20,
         &(Expected){ TRUE, TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, "battery-good-symbolic" });
  check (&full, NULL, "bolt", NULL, 20, &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
  /* orange: low, never critical. */
  check (&empty, NULL, NULL, "orange", 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, TRUE, FALSE, "battery-caution-symbolic" });
  /* battery-low-at moves the levels: 15 % is not low under 10, 8 % is low but not critical. */
  check (&low, NULL, NULL, "red", 10, &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-low-symbolic" });
  check (&empty, NULL, NULL, "red", 10,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, TRUE, FALSE, "battery-caution-symbolic" });
  check (&low, NULL, NULL, "red", 40,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, TRUE, "battery-low-symbolic" });
}

/* Unknown words and numbers out of range: the defaults, as if the property were missing. */
static void
test_unknown_values (void)
{
  CcBattery low = battery (TRUE, 15, FALSE, "battery-low-symbolic");

  g_assert_cmpuint (cc_status_word (CC_STATUS_BATTERY_PERCENT_WORDS, "sometimes"), ==, 0);
  g_assert_cmpuint (cc_status_word (CC_STATUS_BATTERY_PERCENT_WORDS, "ALWAYS"), ==, 0);
  g_assert_cmpuint (cc_status_word (CC_STATUS_BATTERY_PERCENT_WORDS, ""), ==, 0);
  g_assert_cmpuint (cc_status_word (CC_STATUS_BATTERY_PERCENT_WORDS, "only"), ==, CC_STATUS_BATTERY_PERCENT_ONLY);
  g_assert_cmpuint (cc_status_word (CC_STATUS_BLUETOOTH_WORDS, "always"), ==, CC_STATUS_BLUETOOTH_NEVER);
  g_assert_cmpuint (cc_status_word (CC_STATUS_ACTIVE_WORDS, "never"), ==, 1);
  g_assert_cmpuint (cc_status_word (CC_STATUS_ACTIVE_WORDS, "on"), ==, 0);
  g_assert_cmpuint (cc_status_word (CC_STATUS_NOTIFY_COUNT_WORDS, "pills"), ==, CC_STATUS_NOTIFY_NONE);
  g_assert_cmpuint (cc_status_word (CC_STATUS_NOTIFY_COUNT_WORDS, "bell"), ==, CC_STATUS_NOTIFY_BELL);
  g_assert_cmpuint (cc_status_low_at (9), ==, 20);
  g_assert_cmpuint (cc_status_low_at (41), ==, 20);
  g_assert_cmpuint (cc_status_low_at (-15), ==, 20);
  g_assert_cmpuint (cc_status_low_at (10), ==, 10);
  g_assert_cmpuint (cc_status_low_at (40), ==, 40);
  check (&low, "sometimes", "rainbow", "purple", 99,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-low-symbolic" });
}

static void
test_bluetooth (void)
{
  g_assert_false (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_NEVER, TRUE, TRUE));
  g_assert_true (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_ON, TRUE, FALSE));
  g_assert_false (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_ON, FALSE, FALSE));
  g_assert_false (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_CONNECTED, TRUE, FALSE));
  g_assert_true (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_CONNECTED, TRUE, TRUE));
  g_assert_false (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_CONNECTED, FALSE, TRUE));
}

/* status-2: status-time. */
static void
test_status_time (void)
{
  guint auto_word = cc_status_word (CC_STATUS_TIME_WORDS, "auto");

  g_assert_cmpuint (cc_status_word (CC_STATUS_TIME_WORDS, NULL), ==, CC_STATUS_TIME_AUTO);
  g_assert_cmpuint (cc_status_word (CC_STATUS_TIME_WORDS, "always"), ==, CC_STATUS_TIME_AUTO);
  g_assert_cmpuint (cc_status_word (CC_STATUS_TIME_WORDS, "keep"), ==, CC_STATUS_TIME_KEEP);
  g_assert_cmpuint (cc_status_word (CC_STATUS_TIME_WORDS, "hide"), ==, CC_STATUS_TIME_HIDE);
  /* auto: as before status-2. */
  g_assert_true (cc_status_time_shown (auto_word, TRUE, FALSE));
  g_assert_false (cc_status_time_shown (auto_word, TRUE, TRUE));
  g_assert_false (cc_status_time_shown (auto_word, FALSE, FALSE));
  /* keep: with a CaramOS clock too, and under any look. */
  g_assert_true (cc_status_time_shown (CC_STATUS_TIME_KEEP, TRUE, TRUE));
  g_assert_true (cc_status_time_shown (CC_STATUS_TIME_KEEP, FALSE, FALSE));
  g_assert_false (cc_status_time_shown (CC_STATUS_TIME_HIDE, TRUE, FALSE));
}

/* ---- the clock (clock-1) ---- */

static void
check_clock (GDateTime *now, const char *format, const char *lunar, const char *language, const char *time,
             const char *lunar_text, gboolean mark)
{
  char *got_time, *got_lunar;
  gboolean got_mark;

  cc_clock_texts (now, format, cc_status_word (CC_CLOCK_LUNAR_WORDS, lunar), language, language, &got_time,
                  &got_lunar, &got_mark);
  g_assert_cmpstr (got_time, ==, time);
  g_assert_cmpstr (got_lunar, ==, lunar_text);
  g_assert_cmpint (got_mark, ==, mark);
  g_free (got_time);
  g_free (got_lunar);
}

static void
test_clock_format (void)
{
  /* 16/12/2026 09:05:07, lunar 8/11 (a plain day). */
  GDateTime *now = g_date_time_new_local (2026, 12, 16, 9, 5, 7);
  char *plain = cc_time_label (now, "vi_VN.UTF-8");
  char *english = cc_time_label (now, "C");
  char *long41 = g_strnfill (41, 'H');
  char *long40 = g_strnfill (40, 'x');

  /* No format: the text of today (cc_time_label). */
  check_clock (now, "", NULL, "vi_VN.UTF-8", plain, NULL, FALSE);
  check_clock (now, NULL, NULL, "vi_VN.UTF-8", plain, NULL, FALSE);
  check_clock (now, "%H:%M:%S", NULL, "vi_VN.UTF-8", "09:05:07", NULL, FALSE);
  check_clock (now, "%I:%M %p", NULL, "C", "09:05 AM", NULL, FALSE);
  check_clock (now, "%d/%m  %H:%M", NULL, "C", "16/12  09:05", NULL, FALSE);
  /* Line breaks are left out; too long, or a format g_date_time_format refuses, is the default. */
  check_clock (now, "%H:%M\n%S", NULL, "C", "09:0507", NULL, FALSE);
  check_clock (now, "\n", NULL, "C", english, NULL, FALSE);
  check_clock (now, long41, NULL, "C", english, NULL, FALSE);
  check_clock (now, long40, NULL, "C", long40, NULL, FALSE);
  check_clock (now, "%Q", NULL, "C", english, NULL, FALSE);
  /* An unknown clock-lunar is none. */
  check_clock (now, "%H:%M", "full", "vi_VN.UTF-8", "09:05", NULL, FALSE);
  g_free (long40);
  g_free (long41);
  g_free (english);
  g_free (plain);
  g_date_time_unref (now);
}

/* A bar down the side ("Thanh dọc Unity"): no line wider than the bar. Each word of the time on its own line, the day
 * and month under it when the format shows a date, as CaramOS Looks' vertical_clock does for Cinnamon. */
static void
check_vertical (const char *format, const char *expected)
{
  char *got = cc_clock_vertical_format (format);

  g_assert_cmpstr (got, ==, expected);
  g_free (got);
}

static void
test_clock_vertical (void)
{
  GDateTime *now = g_date_time_new_local (2026, 12, 16, 9, 5, 7);
  char *got_time, *got_lunar;
  gboolean got_mark;

  /* No format (cc_time_label's "Wednesday 09:05, 16 December" in a row): the time over the day and month. */
  check_vertical (NULL, "%H:%M%n%d/%m");
  check_vertical ("", "%H:%M%n%d/%m");
  check_vertical ("\n", "%H:%M%n%d/%m");
  check_vertical ("%H:%M", "%H:%M");
  check_vertical ("%a %d/%m  %H:%M", "%H:%M%n%d/%m");
  check_vertical ("%a %e thg %m  %H:%M", "%H:%M%n%d/%m");
  check_vertical ("%H:%M  %d/%m/%Y", "%H:%M%n%d/%m");
  check_vertical ("%-I:%M %p", "%-I:%M%n%p");
  check_vertical ("%H:%M:%S", "%H:%M:%S");
  /* A date alone stays a date; a format already in lines (Looks' own) stays as it is. */
  check_vertical ("%d/%m", "%d/%m");
  check_vertical ("%a %d/%m", "%d/%m");
  check_vertical ("%H:%M%n%d/%m", "%H:%M%n%d/%m");
  /* "%%" is a percent sign, not a conversion. */
  check_vertical ("%%H %H:%M", "%H:%M");

  /* The clock's text from it: two short lines. */
  cc_clock_texts (now, "%H:%M%n%d/%m", CC_CLOCK_LUNAR_NONE, "C", "C", &got_time, &got_lunar, &got_mark);
  g_assert_cmpstr (got_time, ==, "09:05\n16/12");
  g_free (got_time);
  g_free (got_lunar);
  g_date_time_unref (now);
}

static void
test_clock_lunar (void)
{
  GDateTime *plain = g_date_time_new_local (2026, 12, 16, 9, 5, 0); /* lunar 8/11 */
  GDateTime *first = g_date_time_new_local (2026, 12, 9, 9, 5, 0);  /* lunar 1/11 */
  GDateTime *full = g_date_time_new_local (2026, 12, 23, 9, 5, 0);  /* lunar 15/11 */
  GDateTime *chap = g_date_time_new_local (2027, 1, 22, 9, 5, 0);   /* lunar 15/12 (tháng Chạp) */
  GDateTime *far = g_date_time_new_local (2300, 1, 1, 9, 5, 0);
  CcLunarDate check;

  check = cc_lunar_date (16, 12, 2026);
  g_assert_cmpint (check.day, ==, 8);
  check = cc_lunar_date (9, 12, 2026);
  g_assert_cmpint (check.day, ==, 1);
  check = cc_lunar_date (23, 12, 2026);
  g_assert_cmpint (check.day, ==, 15);
  check = cc_lunar_date (22, 1, 2027);
  g_assert_cmpint (check.day, ==, 15);
  g_assert_cmpint (check.month, ==, 12);

  check_clock (plain, "%H:%M", "short", "vi_VN.UTF-8", "09:05", "8/11 âm", FALSE);
  check_clock (plain, "%H:%M", "long", "vi_VN.UTF-8", "09:05", "mùng 8 tháng 11", FALSE);
  check_clock (first, "%H:%M", "short", "vi_VN.UTF-8", "09:05", "1/11 âm", TRUE);
  check_clock (first, "%H:%M", "long", "vi", "09:05", "mùng 1 tháng 11", TRUE);
  check_clock (full, "%H:%M", "short", "vi_VN.UTF-8", "09:05", "15/11 âm", TRUE);
  check_clock (chap, "%H:%M", "long", "vi_VN.UTF-8", "09:05", "15 tháng Chạp", TRUE);
  /* Other languages. */
  check_clock (plain, "%H:%M", "short", "en_US.UTF-8", "09:05", "8/11", FALSE);
  check_clock (plain, "%H:%M", "long", "en_US.UTF-8", "09:05", "day 8 of month 11", FALSE);
  check_clock (full, "%H:%M", "long", "C", "09:05", "day 15 of month 11", TRUE);
  /* Past the lunar table: the time alone. */
  check_clock (far, "%H:%M", "short", "vi_VN.UTF-8", "09:05", NULL, FALSE);
  check_clock (far, "%H:%M", "long", "C", "09:05", NULL, FALSE);
  g_date_time_unref (far);
  g_date_time_unref (plain);
  g_date_time_unref (first);
  g_date_time_unref (full);
  g_date_time_unref (chap);
}

int
main (int argc, char **argv)
{
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/status/defaults", test_defaults);
  g_test_add_func ("/status/red-green-bolt", test_red_green_bolt);
  g_test_add_func ("/status/each-setting", test_each_setting);
  g_test_add_func ("/status/unknown-values", test_unknown_values);
  g_test_add_func ("/status/bluetooth", test_bluetooth);
  g_test_add_func ("/status/status-time", test_status_time);
  g_test_add_func ("/clock/format", test_clock_format);
  g_test_add_func ("/clock/lunar", test_clock_lunar);
  g_test_add_func ("/clock/vertical", test_clock_vertical);
  return g_test_run ();
}
